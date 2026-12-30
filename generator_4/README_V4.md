# AI Images Generator 4 - szybka edycja Qwen ze wzorca

v4 to v3 (GUI, transport MCP/API, edycja obszarowa) z przyspieszoną edycją instrukcyjną Qwen-Image 2.1 oraz trybem „edytuj wzorzec z jego seedem”. Katalogi v1, v2 i v3 nie zostały zmienione.

## Co przyspieszono (przyczyny zmierzone na obrazie testowym 800x960, czaszka)
Czas edycji dominowało kodowanie promptu razem z obrazem referencyjnym (ok. 70-85 s na nową instrukcję), a nie sampler (ok. 30-35 s). Profil jednego przebiegu enkodera VL (Qwen3-VL 8B) pokazał trzy wąskie gardła na ROCm/Windows:

1. `Conv3d` osadzania łatek obrazu: 21 s na przebieg (macierzowo to jedno mnożenie, `F.linear` trwa ułamek sekundy).
2. Aktywacje enkodera liczone w fp32 przy wagach bf16 (fp32 ma ok. 10x mniejszą przepustowość na tej karcie). Teraz fp16.
3. Dwa przebiegi VL na instrukcję (pozytyw i pusty negatyw, który przy cfg=1 nie jest używany). Nowy węzeł `AIGQwenImage21EditEncode` robi jeden.

Dodatkowo szybsza reguła delta (drobny zysk). Wszystko w jednym pliku `comfy_nodes/aig_fast_qwen.py`.

### Wyniki (czaszka, ten sam sprzęt, transport api)
| Scenariusz | v3 / ComfyUI 0.49.2 | v4 |
|---|---|---|
| Pierwsze uruchomienie (ładowanie modeli) | 146,6 s | 81,4 s |
| Nowa instrukcja, ten sam wzorzec | 103,8 s | 54,7 s (stały węzeł), 44-47 s (węzeł 1-przebiegowy, CLI `--edytuj`) |
| Nowy seed, ta sama instrukcja (cache kodowania) | 102,0 s* | 37-38 s |

\* v3 z nowym promptem; z tym samym promptem v3 miał ok. 60 s.
Sam enkoder, jeden przebieg: 41,5 s -> ok. 8 s (fp16).

### Jakość
Przy identycznym seedzie obraz fp16 vs fp32: PSNR 31,9 dB, średnia różnica 2,8/255 (oba równie bliskie wzorcowi). Wersja bf16 została **odrzucona**: psuje kondycjonowanie (cosinus 0,957, czarne obrazy). Dlatego domyślnie fp16; `AIG_FAST_DTYPE=0` wraca do fp32 (wolniej), `AIG_FAST_QWEN=0` wyłącza wszystkie poprawki.

### Sprawdzone i niewdrożone
- Cache `QwenImage21Cache` w int8: bez zysku (sampler 35 s vs 34 s).
- `TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL=1`: bez zysku.
- Domyślne ustawienia jakości (8 kroków, cfg 1, pełna rozdzielczość referencji) nie zostały zmienione. Opcja `v4.vl_resolution` w `config.json` (obniżenie rozdzielczości wizji) jest nieprzetestowana pod kątem jakości i domyślnie wyłączona (0).

## Instalacja szybkiego węzła
`zainstaluj_szybki_wezel.bat` kopiuje plik do `C:\work\ComfyUI\custom_nodes` (już zainstalowany na tym komputerze). Po restarcie ComfyUI generator sam wykrywa węzeł (`has_comfy_node`); bez niego używa standardowego węzła. `config.json` -> `v4.fast_encode` = false wyłącza używanie węzła 1-przebiegowego.

## Edycja wzorca z jego seedem
Wzorzec to obraz wygenerowany w programie (plik PNG z `.json` obok: prompt, seed, parametry).
- GUI: wybierz obraz w podglądzie i kliknij **Edytuj wzorzec (ten sam seed)**. Program ustawia model Qwen, tryb edycji instrukcyjnej, seed wzorca i obraz bazowy; wpisujesz instrukcję zmiany (sekcja 3). Dotyczy wzorców z dowolnego modelu.
- CLI: `gen.bat --edytuj wzorzec.png "replace all gold ornaments with polished aged silver"` (opcjonalnie `--seed`, `--backend api|mcp`). Instrukcja po polsku jest tłumaczona.
- Wynik zawiera w `.json` pole `reference` (obraz, model, seed i prompt wzorca).
- Edycja obszarowa z v3 działa jak wcześniej.
Seed nie jest obrazem: powtarzalność zależy od seeda, modeli, parametrów i obrazu bazowego. Edycja zachowuje większość wzorca dzięki obrazowi referencyjnemu, a ten sam seed daje porównywalny szum początkowy.

## Poprawki
- Transport MCP: ponawianie zapisu `execution.json`, gdy Dropbox/antywirus chwilowo blokuje plik (wcześniej błąd WinError 5, mimo że zadanie szło do ComfyUI).

## Testy (30.12.2026)
`python -B -m unittest test_mcp_transport test_reproducibility test_runtime test_fast_delta`: 35/35 poprawnych (w tym nowe: węzeł szybki/standardowy, konfiguracja, metadane wzorca z BOM, zapis powiązania ze wzorcem, równoważność reguły delta). Rzeczywiste uruchomienia GPU na czaszce: transport api (47 s) i mcp (44 s), wynik wizualnie poprawny (srebrne ozdoby, kompozycja zachowana). `output/test_wzorzec/` to testowy wzorzec z syntetycznymi metadanymi.

## Narzędzia deweloperskie
`dev/` (profil enkodera, porównanie fp32/fp16, eksperymenty), `bench_skull.py` (pomiar edycji czaszki: `--runs warm,newinstr,newseed`, `--wf-patch`).
