# Dziennik projektu AI Images

## 2026-11-21 – start na ASUS ProArt PX13
**Sprzęt:** Ryzen AI Max+ 395, 128 GB RAM, Radeon 8060S (PyTorch widzi ok. 84 GB), Windows 11 Pro.

**Zainstalowane**
- Python 3.12.10 (obok systemowego 3.15, który nie nadaje się do PyTorch ROCm).
- PyTorch 2.9.1 + ROCm 7.2.1 (koła AMD, `repo.radeon.com/rocm/windows/rocm-rel-7.2.1/`).
- ComfyUI 0.46.0 w `C:\work\ComfyUI`, środowisko `C:\work\comfyui-venv`.

**Modele obrazów** (`C:\work\ComfyUI\models`)
- Z-Image Turbo bf16 + enkoder qwen_3_4b + VAE ae  -> 48 s / obraz 1024x1024 (z wczytaniem).
- Chroma1-HD fp8mixed + enkoder t5xxl fp8  -> 548 s / obraz (26 kroków, ~21 s/krok).

**Modele językowe** (`%USERPROFILE%\.lmstudio\models`)
- Gemma 4 31B it uncensored (TrevorJS, Q4_K_M, ok. 18,7 GB) – pobieranie.
- Qwen3.8-27B Unleashed (outsourc-e, UD-Q4_K_M, ok. 16 GB) – pobieranie.
  Wersja orcarouter jest zamknięta (wymaga logowania HF) – pominięta.

**Decyzje**
- Domyślny model obrazów: Z-Image Turbo (fotorealizm + szybkość). Chroma jako alternatywa.
- Cel: wyłącznie fikcyjne dorosłe postacie; bez wizerunku prawdziwych osób.
- LLM tłumaczy i rozbudowuje polski opis na angielski prompt.

**Do zrobienia**
- Zweryfikować ładowanie Gemmy i Qwena w LM Studio, porównać jakość promptów.
- Zmienić instrukcje systemowe w `config.json` na wierne tłumaczenie bez łagodzenia.
- Dopisać obsługę LoRA, jeśli pojawią się braki w wynikach.

## 2026-11-21 – LM Studio vs Bionic
- Na laptopie są dwie aplikacje: LM Studio 0.4.28 (runtime, serwer API, CLI `lms`) i Bionic 1.2.2 (agent, osobna aplikacja).
- Decyzja: pipeline używa LM Studio (serwer :1234 + `lms`); Bionic pomijamy. Modele chmurowe Bionic nie są używane.
- Serwer :1234 w chwili sprawdzenia nie nasłuchiwał – trzeba go uruchomić (`lms server start`).

## 2026-11-21 – pierwszy pełny tor (polski opis -> LLM -> Z-Image)
Opis testowy: rybak na molo o złotej godzinie, seed 7, Z-Image Turbo 1024x1024.
- Gemma 4 31B uncensored: 9,9 tok/s (generowanie), 70 tok/s (prompt); obraz 53 s (pierwszy raz, z ładowaniem modelu); prompt ucięty limitem 500 tokenów.
- Qwen3.8-27B Unleashed: 14,3 tok/s, 56 tok/s (prompt); obraz 35 s; prompt kompletny.
- Przyczyna ucięcia: oba modele "myślą" ukrytymi tokenami przed odpowiedzią. Poprawka: max_tokens 2500 + ostrzeżenie o ucięciu (finish_reason=length) w generate.py.
- Pliki: output\20261121_215204_zimage_s7.png (Gemma), output\20261121_215346_zimage_s7.png (Qwen).
- Do decyzji: który LLM jako domyślny (config.json -> lmstudio.model).
- Pomysł: model MoE (np. Gemma 4 26B-A4B) może pisać prompty znacznie szybciej.

## 2026-11-21 - decyzja: Chroma odlozona
- Chroma1-HD (548 s / obraz) odpada z codziennej pracy; zostaje Z-Image Turbo.
- Pliki Chromy zostaly na dysku (C:\work\ComfyUI\models: Chroma1-HD-fp8mixed.safetensors ok. 8,6 GB, t5xxl_fp8_e4m3fn_scaled.safetensors ok. 4,8 GB); obsluga w generate.py (--model chroma) pozostaje nieuzywana.

## 2026-11-21 - wylaczenie myslenia LLM, test 9B, wybor modelu
- Wylaczenie "myslenia": dziala parametr API reasoning_effort "none" (config.json -> lmstudio.reasoning_effort). Dziala na Qwen 9B, Qwen 27B i Gemma 31B (reasoning=False, finish=stop). chat_template_kwargs, "/no_think" i instrukcje w prompcie systemowym nie dzialaly.
- Czasy promptu po wylaczeniu myslenia (drugi przebieg, model w pamieci): Qwen 9B 4,5 s (34,5 tok/s), Qwen 27B 9,0 s (13,3 tok/s), Gemma 31B 11,1 s (9,4 tok/s). Wczesniej do ok. 177 s.
- Test "latajacy slon w okularach" (seed 11): Qwen 9B zamienil slonia w czlowieka (output\20261121_221248_zimage_s11.png) - slabe rozumienie polskiego; Qwen 27B oddal opis poprawnie (output\20261121_221508_zimage_s11.png, 35 s).
- Decyzja: domyslny LLM = qwen3.8-27b-unleashed (config.json -> lmstudio.model). Qwen 9B usuniety z dysku; pliki Chromy usuniete wczesniej. Zostaja: Qwen 27B, Gemma 31B.
- Nie testowane: zachowanie 27B przy najbardziej smialych opisach dla doroslych.
## 2026-11-21 - opcje z obrazu (wizja)
- Pobrano mradermacher/Qwen3-VL-8B-Instruct-abliterated-v2.0-GGUF (Q4_K_M 4,7 GB + mmproj-f16 1,1 GB); LM Studio widzi go jako type=vlm.
- generate.py: nowe opcje --opisz OBRAZ (zapis opisu do prompty\), --z-obrazu OBRAZ [zmiany], --z-pliku PLIK. Prompty systemowe "vision" i "merge" w config.json.
- Wizja przerywa przy osobach wygladajacych na nieletnie (odpowiedz REFUSED).
- Test: rybak (output\20261121_215204_zimage_s7.png) -> opis -> zmiana "czerwona kurtka + deszcz" -> output\20261121_223027_zimage_s5.png (36 s). Kopia generate.py.bak sprzed zmian.
## 2026-11-21 - okienko gui.py
- gui.py (tkinter + Pillow + tkinterdnd2 w comfyui-venv, torch bez zmian) + gui.bat. Korzysta z generate.py. Funkcje: zdjecie (drag&drop/schowek) -> opis bazowy, edycja promptu, polskie polecenie (pomysl/zmiana), generowanie 1-8 obrazow, podglad wynikow, usuwanie, wskazniki ComfyUI/LM Studio z przyciskami Start. Folder wejscie\ na zdjecia wejsciowe.
- gui.py: tryb ciemny (paleta, ciemny pasek tytulu Windows, DPI-aware), okno dopasowuje rozmiar do zawartosci. Zrzut: docs\okno_gui.png. Kopie: gui.py.bak3-.bak5.

- Test end-to-end okna (zdjecie -> opis VLM -> zmiana PL -> generowanie): OK, 90 s lacznie (opis ok. 20 s z ladowaniem modelu wizji, zmiana promptu ok. 30 s z ladowaniem Qwena 27B, generowanie 38 s). Wynik: output\20261121_224801_zimage_s77.png; zrzuty: docs\test_postep.png, docs\test_final.png. Poprawki: okno nie wiekszse niz ekran i wycentrowane, pasek postepu czyszczony po zakonczeniu, pole promptu 8 wierszy. Kopia: gui.py.bak6.

- gui.py: przegladarka wyniku (klasa ImageViewer): zoom kolkiem 0,02-16x, przesuwanie, fit/100%, dwuklik wykrywany recznie. Test automatyczny: dopasowanie 97%, 4x kolko -> 238%, przeciagniecie -100/-60 px dokladne, 10x kolko w dol -> 26%, fit i 100% OK. Kopie: gui.py.bak8, .bak9.

## 2026-11-21 - porzadki i repozytorium git
- Kod przeniesiony do generator\ (generate.py, gui.py, config.json, *.bat); DATA = katalog projektu (output\, prompty\, wejscie\). W katalogu glownym zostaly skroty .bat. Test: gen.bat z katalogu glownego zapisuje do output\ (37 s). Dodano generator\README.md (pelny opis funkcji).
- git init (galaz main) w katalogu projektu; .gitignore pomija output\, prompty\, wejscie\, docs\kopie_zapasowe\. Kopie .bak przeniesione do docs\kopie_zapasowe\.

## 2026-12-17 - modernizacja projektu
- Backup przed zmianami: tag git ComfyUI `przed-aktualizacja-20261217` (v0.46.0), `C:\work\backup_przed_aktualizacja\` (pip freeze, config.json).
- ComfyUI zaktualizowany do v0.49.2; torch 2.9.1+rocm7.2.1 bez zmian (torch-pin.txt).
- Pobrane (hashe SHA256 zgodne z HF): qwen3-4b-heretic (enkoder), Qwen-Image 2.1 (turbo bf16, base bf16, qwen3vl_8b bf16, VAE), OpenUncensored Qwen4-35B-A3B Q4_K_M + mmproj.
- generate.py: nowe modele zimageh i qwenimg (workflow wg oficjalnego szablonu Qwen-Image 2.1 Turbo), lancuch LoRA (`--lora`), config.json: klucze zimage/zimageh/qwenimg/loras i prompty systemowe. gui.py: nowe modele na liscie, gdy pliki sa obecne. start_comfyui.bat: `--disable-mmap`.
- Testy (seed 7, prompt rybaka, --no-llm): zimageh 142 s (z ladowaniem modeli), qwenimg 70 s; oba poprawne. Do zrobienia: porownanie zimage vs zimageh vs qwenimg, test Qwen4 vs Qwen3.6 w LM Studio, pomiar --disable-mmap, wybor LoRA.
