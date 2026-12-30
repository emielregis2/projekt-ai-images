# AI Images Generator – lokalny generator obrazów (okno + linia poleceń)

Program do tworzenia fotorealistycznych obrazów **w całości lokalnie** na laptopie ASUS ProArt PX13
(Ryzen AI Max+ 395, 128 GB RAM, Radeon 8060S, Windows 11). Łączy trzy elementy:

```
 opis po polsku / zdjęcie
        │
        ▼
 LM Studio (serwer :1234)               ComfyUI (serwer :8188)
 ├─ model językowy (Qwen 27B)  ──prompt──▶ model obrazów Z-Image Turbo ──▶ PNG w output\
 └─ model wizji (Qwen3-VL 8B)
        ▲
        └── okno gui.py lub skrypt generate.py spinają całość
```

- `generate.py` – logika (komunikacja z LM Studio i ComfyUI) oraz **linia poleceń**. Tylko biblioteka standardowa Pythona.
- `gui.py` – **okno w trybie ciemnym** (tkinter) korzystające z `generate.py`.
- `config.json` – cała konfiguracja i prompty systemowe.

## Zasady użycia (wbudowane)
- Wyłącznie **fikcyjne postacie dorosłe (18+)**. Prompty systemowe każą modelowi traktować wszystkie osoby jako dorosłe.
- Model wizji przerywa opis, gdy osoba na zdjęciu wygląda na nieletnią (odpowiedź `REFUSED`).
- Bez odtwarzania wizerunku prawdziwych osób; zdjęcia służą jako inspiracja sceny, stylu i oświetlenia.

## Struktura katalogów
```
Projekt AI Images\            (katalog projektu, synchronizowany z Dropboxem)
├─ generator\                 ← kod programu (ten katalog)
│  ├─ gui.py  generate.py  config.json
│  ├─ gui.bat  gen.bat  start_comfyui.bat  start_lmstudio_server.bat
│  └─ README.md               ← ten plik
├─ output\                    wyniki: RRRRMMDD_GGMMSS_model_sSEED.png + .txt z promptem (poza gitem)
├─ prompty\                   zapisane opisy bazowe i prompty (poza gitem)
├─ wejscie\                   zdjęcia wejściowe, np. z Groka (poza gitem)
├─ docs\                      dziennik.md, zrzuty ekranu, kopie zapasowe
├─ gen.bat gui.bat …          skróty przekierowujące do generator\ (stare polecenia nadal działają)
└─ README.md                  instrukcja krok po kroku dla użytkownika
Poza Dropboxem: C:\work\ComfyUI (silnik + modele obrazów), C:\work\comfyui-venv (Python 3.12),
                %USERPROFILE%\.lmstudio\models (modele językowe)
```

## Wymagania i instalacja środowiska
1. **Python 3.12** w `C:\work\comfyui-venv` (koła ROCm dla Windows są tylko dla cp312). Wymagane pakiety w tym środowisku:
   PyTorch 2.9.1 + ROCm 7.2.1 (z `repo.radeon.com`), Pillow, aiohttp (z ComfyUI), `tkinterdnd2` (przeciąganie plików).
   **Nie instaluj `torch` z PyPI w tym środowisku** – nadpisze wersję AMD.
2. **ComfyUI 0.46.0** w `C:\work\ComfyUI`; modele: `diffusion_models\z_image_turbo_bf16.safetensors`,
   `text_encoders\qwen_3_4b.safetensors`, `vae\ae.safetensors`.
   Opcjonalnie: `diffusion_models\Chroma1-HD.safetensors` + `text_encoders\t5xxl_fp8_e4m3fn_scaled.safetensors` (model `chroma`) oraz `checkpoints\RealVisXL_V5.0_fp16.safetensors` (model `sdxl`).
3. **LM Studio 0.4.28** (serwer API :1234, narzędzie `lms`). Modele:
   `huihui-qwen3.6-35b-a3b-abliterated-i1` (domyslny LLM, MoE 35B-A3B Q4_K_M, 19,7 GB, zrodlo: https://hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-i1-GGUF), `qwen3.8-27b-unleashed` i `gemma-4-31b-it-uncensored` (zapasowe),
   `qwen3-vl-8b-instruct-abliterated-v2.0` (wizja; plik `mmproj` obok modelu).
   Uwaga: **Bionic** to osobna aplikacja zespołu LM Studio – do tego projektu nie jest używana.

## Uruchamianie
| Co | Jak |
|---|---|
| Okno | dwuklik `gui.bat` (w `generator\` lub w katalogu projektu) |
| Linia poleceń | `.\gen.bat "opis" [opcje]` w PowerShellu |
| ComfyUI | przycisk **Start** w oknie albo `start_comfyui.bat` |
| LM Studio (serwer) | przycisk **Start** w oknie albo `start_lmstudio_server.bat` |

## Okno (gui.py) – funkcje
Okno ma dwie kolumny: po lewej cztery sekcje pracy, po prawej podgląd wyniku. Na dole pasek stanu.

### 1. Zdjęcie do opracowania promptu (opcjonalnie)
- Zdjęcie dodajesz: **przeciągnięciem pliku** na ramkę, przyciskiem **Wybierz…** (domyślnie folder `wejscie\`)
  lub **Wklej ze schowka** (np. obraz skopiowany z przeglądarki; zapisywany jako `wejscie\schowek_*.png`; skrót Ctrl+Shift+V).
- **Opisz zdjęcie → prompt**: model wizji pisze angielski opis sceny (osoby, ubranie, otoczenie, światło, obiektyw,
  nastrój) i wpisuje go do pola 2; kopia trafia do `prompty\NAZWA.txt`.
- **Wyczyść** usuwa zdjęcie z okna.
- **Opisz zdjęcie → prompt** robi teraz szczegółowy opis (ok. 400 słów, kilka akapitów): kadr i obiektyw, każda osoba, ubiór, tło, światło, kolory i styl, bez interpretacji i emocji (prompt systemowy `vision_detailed` w `config.json`). Jeśli model napisze mniej niż 350 słów, program sam prosi go o rozbudowanie opisu (do 2 razy); urwane w pół zdania zakończenie jest przycinane. Opis angielski pojawia się w polu 2 i zapisuje się też w `prompty\<nazwa>.txt`. Polskie tłumaczenie nie powstaje automatycznie (oszczędność czasu): robi je przycisk **Pokaż polskie tłumaczenie** (pod polem 2), który tłumaczy aktualny prompt wiernie (prompt `translate_pl`) i pokazuje wynik w osobnym, tylko do czytania oknie z przyciskiem Kopiuj. Dla opisu ok. 1300-słowowego (wcześniejsze ustawienie) zmierzono ok. 45 s na opis i ok. 3 min na tłumaczenie; przy 400 słowach czasy są proporcjonalnie krótsze (tłumaczenie robi się tylko na żądanie). CLI (`--opisz`) nadal robi krótki opis.
- Długość opisu zmienisz w `config.json` (`system_prompts.vision_detailed`, fraza „between 380 and 450 words”) oraz progu `min_words` w `describe_image` (`generate.py`).

- **Automatyka „zdjęcie → opis → obraz”.** Po wczytaniu zdjęcia (Wybierz…, Wklej ze schowka, przeciągnięcie pliku), gdy **oba pola promptu (2 – angielski i 3 – polski) są puste**, program sam robi „Opisz zdjęcie → prompt” i zaraz potem „GENERUJ” na bieżących ustawieniach (model obrazu, liczba obrazów, seed). Jeśli któreś pole ma tekst, zdjęcie tylko się wczytuje. Automatykę wyłączysz polem „Auto: opisz i generuj…” w sekcji 1 (domyślnie włączone). Nie uruchamia się, gdy trwa inna operacja, po „Wyczyść” ani po „Użyj jako zdjęcie wejściowe” (żeby uniknąć pętli opisz → generuj → opisz). Jeśli model wizji odmówi opisu (zdjęcie nie spełnia zasad projektu), generowanie się nie rozpoczyna.

### 2. Prompt (angielski) – edytuj swobodnie
- Pole tekstowe, które jest **dokładnie tym, co zostanie użyte do generowania**. Możesz je pisać i poprawiać ręcznie.
- **Wczytaj… / Zapisz…** – prompt z/do pliku `.txt` (domyślnie `prompty\`). **Wyczyść** opróżnia pole.
- **Przetłumacz na angielski** – wierne tłumaczenie tekstu z pola (bez rozbudowy, bez łagodzenia i bez cenzury).
  Dzięki temu prompt można pisać po polsku.
- **Pola promptu rosną razem z oknem** – okno startuje na pełną wysokość ekranu, a cała nadwyżka miejsca jest dzielona po równo między pole 2 (prompt angielski) i pole 3 (polecenie po polsku), więc oba mają zawsze tę samą wysokość i pasek przewijania. Można je jeszcze powiększyć, rozciągając okno.
- **Powiększ edytor (Ctrl+E)** – otwiera duże okno (ok. 80% ekranu, czcionka 12 pt, licznik słów i znaków) do precyzyjnego, długiego opisu zdjęcia bazowego. „Zastosuj i zamknij” (Ctrl+Enter) lub zamknięcie okna zapisuje tekst do pola promptu, „Zastosuj” (Ctrl+S) zapisuje bez zamykania, „Odrzuć zmiany” porzuca edycję.

### 3. Polecenie po polsku
- **Pomysł → nowy prompt**: tłumaczy i rozbudowuje krótki polski pomysł w pełny angielski prompt
  (kamera, obiektyw, światło, faktury, nastrój).
- **Zastosuj zmianę do promptu**: nanosi polską zmianę (np. „zmień kurtkę na zieloną i dodaj mewę”) na prompt z pola 2,
  zachowując resztę. Jeśli pole 2 jest puste, działa jak „Pomysł → nowy prompt”.
- **Twoje zmiany mają bezwzględny priorytet.** Przycisk „Zastosuj zmianę do promptu” przekazuje modelowi polecenie jako *najwyższy priorytet*: w razie sprzeczności z opisem bazowym wygrywa to, co napisałeś (sprzeczne szczegóły są usuwane lub przepisywane, nie zostają obok), zmieniony element jest opisany mocnymi, konkretnymi słowami, umieszczony na początku i powtórzony w kluczowym atrybucie. Reszta opisu zostaje bez zmian, a długość i szczegółowość promptu są zachowane (model zwraca pełny, poprawiony opis, nie skrót). Temperatura przy scalaniu to 0,3, żeby model trzymał się polecenia. Treść promptu: `system_prompts.merge` w `config.json`.
  **Scalanie w 3 krokach (od 2026-11-22).** Samo przepisanie opisu dawalo zbyt male, lokalne poprawki (ok. 5 slow zmienionych w 400-slowowym opisie), wiec zmiana byla 'doklejona' do starej sceny. Teraz `merge_prompt` robi: (1) **plan** (`merge_plan`) - model tlumaczy zmiane na jedno zdanie-dyrektywe i wypisuje KAZDY fragment calego opisu, ktory zmiana zaprzecza lub wymaga dopasowania; (2) **przepisanie** (`merge`) calego opisu wg planu: zmiana jest wpleciona w tekst (nie jako osobny akapit), pierwsze zdanie opisuje nowa scene, a usuniete szczegoly zastepuja rownie konkretne szczegoly nowej sceny; (3) **kontrola** (`merge_check`) - czy zmiana dominuje, nic jej nie zaprzecza i opis nie zrobil sie krotszy; w razie potrzeby jedna poprawka. Koszt: ok. 20-35 s zamiast ok. 5 s (3-4 wywolania modelu), ale wynik trzyma sie polecenia. Prompty sa w `config.json` -> `system_prompts`.
- **Enter w polu 3 = zatwierdzenie.** Wciśnięcie Enter w polu „Polecenie po polsku” (Shift+Enter wstawia nową linię) robi to samo co „Zastosuj zmianę do promptu” – a gdy pole 2 jest puste, co „Pomysł → nowy prompt” – i, jeśli zaznaczone jest „Auto: po zastosowaniu zmiany od razu generuj nowy obraz” (domyślnie tak), natychmiast uruchamia GENERUJ na nowym prompcie. Po wdrożeniu polecenie znika z pola 3 (Ctrl+Z w polu je przywraca), żeby kolejny Enter nie zastosował go drugi raz. Przyciski „Pomysł → nowy prompt” i „Zastosuj zmianę…” też generują automatycznie, gdy pole wyboru jest zaznaczone.

### 4. Generowanie
- **Model obrazu** (`zimage` lub `sdxl`), **Ile obrazów** (1–8; każdy z kolejnym seedem), **Seed** (puste = losowy),
  **Model językowy** (lista pobrana z LM Studio; zmienia model użyty do tłumaczeń i zmian promptu).
- Pole **„Tłumacz prompt na angielski przed generowaniem”** (domyślnie włączone): jeśli prompt wygląda na polski
  (polskie litery albo brak typowych angielskich słów), jest tłumaczony automatycznie, a angielska wersja trafia do pola 2 i do pliku `.txt`.
- **GENERUJ ▶** – uruchamia generowanie w ComfyUI.
- **Podgląd postępu**: pasek i linia stanu pokazują etap (tłumaczenie → wysyłka → wczytywanie modeli → kodowanie promptu →
  rysowanie „krok X/Y” z szacowanym czasem do końca → dekodowanie → zapis) oraz łączny czas. Dane pochodzą z websocketu ComfyUI.
  Przy operacjach modelu językowego pasek pokazuje pracę bez kroków, ale z licznikiem czasu.
- W trakcie pracy kolejne operacje są blokowane (jedna naraz); błędy pokazują się w oknie dialogowym.

### Podgląd wyniku (prawa strona)
- **Zoom kółkiem myszy** (względem kursora, 2%–1600%), **przesuwanie** lewym przyciskiem, **dwuklik** = dopasuj do okna.
  Przyciski: **Dopasuj do okna**, **100%** (piksel do piksela), **＋ / －**; wskaźnik pokazuje bieżące powiększenie.
- Strzałki **◀ ▶** przeglądają obrazy z bieżącej sesji; nazwa pliku jest widoczna obok.
- **Pokaż prompt** wczytuje prompt obrazu do pola 2 (do dalszych poprawek).
- **Użyj jako zdjęcie wejściowe** przenosi wynik do sekcji 1 (iteracyjne poprawki: opis → zmiana → generowanie).
- **Zapisz jako…** (Ctrl+S) – kopia obrazu w dowolnym miejscu jako PNG, JPEG (jakość 95) lub WebP; oryginał zostaje w `output\`.
- **Usuń ten obraz** – kasuje plik PNG i towarzyszący `.txt` (po potwierdzeniu; folder jest synchronizowany z Dropboxem).
- **Folder output** otwiera katalog z wynikami.

### Kody promptów i historia zmian

- **Kod `RRRRMMDD-NNN`** (np. `20261122-007`, numer rośnie w ciągu dnia) dostaje każdy angielski prompt, który powstaje: z opisu zdjęcia, z pomysłu, ze zmiany (Enter w polu 3), z ręcznej edycji pola 2 (zapisywanej przy kolejnej akcji lub generowaniu) oraz z automatycznego tłumaczenia przy GENERUJ.
- **Pliki:** `prompty\KOD.txt` (nagłówek z kodem, datą, rodzajem, zdjęciem źródłowym, kodem poprzedniej wersji i poleceniem po polsku, potem prompt, a po wygenerowaniu lista obrazów z modelem i seedem) oraz `output\KOD_model_sSEED.png` z towarzyszącym `.txt` (sam prompt). Dzięki wspólnemu kodowi zawsze wiesz, który obraz powstał z którego promptu. Plik z `prompty\` możesz wczytać przyciskiem „Wczytaj…” w polu 2 (nagłówek jest pomijany, a kod odzyskany, więc kolejne obrazy dostaną ten sam kod).
- **Historia zmian** (przycisk w sekcji 3) to okno z listą kroków bieżącej sesji i osią czasu (suwak lub strzałki). Dla zaznaczonego kroku widać: co chciałeś (polecenie po polsku), co zostało wdrożone w prompcie angielskim (zielone dodane lub zmienione słowa względem poprzedniej wersji), co usunięto, miniatury obrazów (kliknięcie pokazuje obraz w oknie głównym) i przycisk „Przywróć ten prompt do pola 2”. Historia dotyczy tylko bieżącej sesji (po zamknięciu programu znika), ale pliki w `prompty\` i `output\` zostają.
- **Wczytanie obrazu z gotowym promptem** (przeciągnięcie, „Wczytaj zdjęcie…” albo wklejenie obrazu z `output\`): program znajduje prompt obok obrazu (`.txt`) lub w `prompty\KOD.txt` (kod z nazwy pliku), wstawia go do pola 2, pokazuje ten sam obraz w oknie wynikowym i **nie generuje** nowego obrazu. Wczytany prompt jest w historii wpisem „wczytany z obrazu (baza)”, więc kolejne zmiany pokazują różnicę względem oryginału. Obraz bez znalezionego promptu jest opisywany jak zwykle.
- Przycisk „Przetłumacz na angielski” usunięto: polski tekst w polu 2 jest tłumaczony automatycznie przy GENERUJ.
- Opis zdjęcia zaczyna się teraz zawsze od oceny głównych postaci: płeć, szacowany wiek, budowa ciała, ubrany/częściowo ubrany/nagi z konkretami. Ocena wieku jest też bramką: jeśli model uzna, że ktoś jest niepełnoletni albo nie da się tego pewnie stwierdzić, opis jest przerywany (REFUSED) i nic się nie generuje.

### Ustawienia w sekcji 4 (zaawansowane)
Wartosci domyslne ustawiaja sie same po zmianie modelu obrazu (`DEFAULTS` w `generate.py`): zimage - 8 krokow, CFG 1, sampler res_multistep, scheduler simple, shift 3; chroma - 26 krokow, CFG 3,5, euler, beta, shift 1; sdxl - 30 krokow, CFG 6,5, dpmpp_2m, karras.
- **Rozmiar obrazu** - lista gotowych rozmiarow albo wlasny, wpisany jako `1536 x 1024`; ok. 1 mln pikseli = najszybciej. Zly format blokuje GENERUJ z komunikatem.
- **Kroki, CFG, Shift, Sampler, Scheduler** - parametry probkowania (Shift dotyczy Z-Image i Chroma, nie SDXL).
- **Powieksz** (brak / x1.25 / x1.5 / x2) - dodatkowy etap powiekszania wyniku.
- **Zdjecie z sekcji 1 jako baza (img2img)** + suwak **Sila zmian** (0,1-1,0; domyslnie 0,60) - nizsza wartosc zachowuje wiecej z oryginalu.
- **Negatyw** - negatywny prompt (nie dotyczy Z-Image).
- **Model obrazu** to lista modeli dostepnych w ComfyUI; **Model jezykowy** to lista z LM Studio (zmiana dziala od nastepnej operacji, a LM Studio wczytuje model przy pierwszym uzyciu, co chwile trwa).
- Pod przyciskiem **GENERUJ** pomaranczowy komunikat wyjasnia, dlaczego generowanie jest zablokowane (np. trwa inna operacja albo zly rozmiar). Nie da sie uruchomic dwoch operacji naraz.
- Uwaga: img2img, powiekszanie, zmiane krokow/CFG/samplera i niestandardowe rozmiary sprawdzono dotychczas testami automatycznymi (poprawnosc budowy zadania), a nie pelnym generowaniem w ComfyUI.

### Tryb dyskretny (praca w biurze lub przy innych osobach)
Czerwony, kwadratowy przelacznik bez zadnego opisu w naglowku panelu wyniku. Po kliknieciu swieci na czerwono i:
- wszystkie obrazy sa niewidoczne: panel wyniku, miniatura zdjecia wejsciowego i miniatury w historii zmian sa puste (jednolite tlo, bez napisow zdradzajacych tryb);
- przycisk **Pokaz** (pojawia sie tylko wtedy, gdy jest co odslonic) pokazuje miniature zdjecia i wynik **tylko na czas przytrzymania**; po puszczeniu obrazy znikaja, znikaja tez po utracie fokusu przez okno (np. Alt+Tab);
- pola 2 (prompt angielski) i 3 (polecenie po polsku) maja ciemnoszara czcionke zlewajaca sie z tlem - tekst jest slabo czytelny;
- generowanie dziala jak zwykle, a pliki trafiaja do `output\`. Uwaga: przycisk "Folder output" otworzy ten katalog w Eksploratorze, gdzie obrazy beda widoczne.

### Zakoncz prace (prawy dolny rog)
Przycisk po prawej stronie paska stanu. Po potwierdzeniu (gdy trwa operacja, pytanie o jej przerwanie): 1) prosi ComfyUI o zwolnienie modeli i pamieci (`/free`) i zamyka jego proces razem z oknem konsoli (proces nasluchujacy na porcie 8188), 2) `lms unload --all` i `lms server stop` w LM Studio (sama aplikacja LM Studio zostaje otwarta), 3) zamyka okno programu.

### Pasek stanu
Zielone kropki **ComfyUI** i **LM Studio** (odświeżane co 10 s) oraz przyciski **Start** uruchamiające oba serwery.
- **Automatyczny start usług** – jeśli ComfyUI lub serwer LM Studio nie działają, program uruchamia je sam przy pierwszej operacji, która ich potrzebuje (opis zdjęcia, prompt, tłumaczenie, generowanie), i czeka na ich gotowość (LM Studio do 120 s, ComfyUI do 240 s; pasek stanu pokazuje „Uruchamiam…” / „Czekam na uruchomienie…”). ComfyUI startuje w zminimalizowanym oknie konsoli. Serwer LM Studio uruchamia `lms server start`, więc sama aplikacja LM Studio musi być zainstalowana; modele ładują się przy pierwszym użyciu. Przyciski Start przy kropkach nadal działają ręcznie.

### Wygląd
Ciemny motyw (własna paleta, ciemny pasek tytułu Windows, ostrość przy skalowaniu ekranu); okno nie jest większe niż ekran.

## Linia poleceń (generate.py / gen.bat)
```
gen.bat "opis po polsku"                      pełny tor: LLM → prompt → obraz
gen.bat "prompt EN" --no-llm                  bez LLM, własny prompt angielski
gen.bat "opis" --n 4 --seed 123               4 obrazy, powtarzalne seedy
gen.bat "opis" --model sdxl                   inny model obrazów
gen.bat --opisz "wejscie\foto.png"            tylko opis zdjęcia → prompty\foto.txt
gen.bat --z-pliku "prompty\foto.txt"          generuj z (edytowanego) pliku promptu
gen.bat --z-obrazu "foto.png" "zmiana PL"     opis zdjęcia + zmiana + generowanie
```
Zmienne środowiskowe: `LLM_MODEL` (tymczasowo inny model językowy, np. `$env:LLM_MODEL="gemma-4-31b-it-uncensored"`),
`VISION_MODEL` (inny model wizji). Wynik: `output\RRRRMMDD_GGMMSS_model_sSEED.png` + `.txt` z promptem.

## Konfiguracja (config.json)
| Klucz | Znaczenie |
|---|---|
| `model` | domyślny model obrazów (`zimage`) |
| `comfyui.url` | adres ComfyUI (`http://127.0.0.1:8188`) |
| `lmstudio.url` | adres serwera LM Studio (`http://127.0.0.1:1234/v1`) |
| `lmstudio.model` | domyslny model jezykowy (`huihui-qwen3.6-35b-a3b-abliterated-i1`; puste = pierwszy z listy) |
| `lmstudio.vision_model` | model wizji (puste = pierwszy model typu `vlm`) |
| `lmstudio.temperature` | temperatura LLM (0.7) |
| `lmstudio.reasoning_effort` | `"none"` wyłącza „myślenie” modeli (prompt w ~9 s zamiast ~3 min) |
| `generation.width/height` | rozmiar obrazu (1024×1024) |
| `sdxl.checkpoint` | plik checkpointu dla `--model sdxl` (obecnie `RealVisXL_V5.0_fp16.safetensors`) |
| `chroma.unet` / `chroma.t5` | pliki modelu Chroma (`Chroma1-HD.safetensors`, `t5xxl_fp8_e4m3fn_scaled.safetensors`) |
| `negative_prompt` | negatywny prompt (nie dotyczy Z-Image) |
| `system_prompts.*` | `default`, `zimage`, `chroma`, `vision`, `merge`, `translate` – instrukcje dla modeli |

## Wydajność (zmierzona na tym laptopie)
- Z-Image Turbo 1024×1024: 8 kroków po ok. 4,2 s ≈ **35–38 s** na obraz.
- Prompt z LLM (z wylaczonym mysleniem): **Huihui Qwen3.6 35B-A3B (MoE, domyslny) 46-49 tok/s** - prompt 500 tokenow w ok. 10 s, zmiana promptu ok. 4,6 s, tlumaczenie dlugiego promptu na polski ok. 9 s, wczytanie modelu ok. 21 s. Dla porownania: Qwen 27B (gesty) ok. 13 tok/s, Gemma 31B (gesta) tylko 6-7 tok/s (500 tokenow = ok. 75 s) - gesty model czyta z pamieci wszystkie wagi przy kazdym tokenie, a MoE tylko ok. 3 mld.
- Pierwsze użycie modelu dodaje czas wczytywania (model wizji ok. +10 s, Qwen 27B ok. +20 s).
- Pełny tor w oknie (zdjęcie → opis → zmiana → obraz): ok. 90 s.
- Modele obrazu (1024x1024): Z-Image Turbo 35-50 s; SDXL RealVisXL V5.0 (30 krokow) ok. 51 s po rozgrzaniu; Chroma1-HD (26 krokow) 435 s po rozgrzaniu, 568 s na zimno - bardzo wolna.

## Rozwiązywanie problemów
- **„Connection refused” :8188 / :1234** – uruchom ComfyUI / serwer LM Studio (przyciski Start).
- **Brak modelu z wizją** – pobierz model VL razem z plikiem `mmproj` (LM Studio pokazuje go wtedy jako `vlm`).
- **Prompt ucięty** – zbyt mały `max_tokens` albo włączone „myślenie”; sprawdź `reasoning_effort: "none"`.
- **Małe modele (np. Qwen 9B) mylą polskie słowa** (słoń → człowiek) – używaj 27B lub Gemmy 31B.
- **Błąd pamięci przy obrazie** – zamknij ciężkie programy albo zmniejsz rozmiar w `config.json`.
- **Polskie znaki w PowerShellu** – przy zapisie plików z konsoli używaj kodowania UTF-8 (BOM-less).

## Znane ograniczenia
- Opis zdjęcia odtwarza **podobną scenę**, nie ten sam kadr (do zachowania kompozycji potrzebne img2img/ControlNet – niedodane).
- Brak obslugi LoRA. Chroma1-HD jest dostepna, ale bardzo wolna (435-568 s na obraz).
- Model wizji nie rozpoznaje osób z imienia i nie powinien być używany do odtwarzania wizerunków prawdziwych osób.

## Historia
Szczegółowy dziennik prac i pomiarów: `..\docs\dziennik.md`.

## Powtarzalnosc i edycja obrazu (2026-12-23)

- `Zachowaj seed` (domyslnie wlaczone) wpisuje wylosowany seed do pola po pierwszym uruchomieniu. Aby ponownie losowac, wyczysc pole Seed; odznacz pole wyboru, jesli nie chcesz zachowywac nowych seedow.
- Kazdy nowy obraz otrzymuje plik `.json` z promptem, seedem, parametrami i faktycznym workflow ComfyUI. Ponowne generowanie z tym samym seedem nie nadpisuje poprzedniego wyniku.
- `Przywroc ustawienia` wczytuje parametry wybranego wyniku z JSON, a dla starszych PNG z osadzonych metadanych ComfyUI. Nie uruchamia generowania. Jesli zmienily sie nazwy/opcje modeli, pojawia sie ostrzezenie. Identycznosc wag i srodowiska obliczeniowego nie jest gwarantowana.
- Po przywroceniu prompt nie jest ponownie tlumaczony; automatyczne tlumaczenie mozna ponownie wlaczyc w panelu generowania.
- `Uzyj jako bazy` przywraca parametry wybranego obrazu i wlacza img2img. Ten tryb nie jest obslugiwany przez aktualny workflow Qwen-Image Turbo; w nim kroki i scheduler sa stale.
- Ucieta odpowiedz LLM i niezatwierdzona przez drugi przeglad wersja zmienionego promptu przerywaja operacje zamiast automatycznie generowac obraz. Nie jest to wizualna kontrola wyniku.
- Zlecenie oczekujace na koniec aktualnego generowania przechowuje uchwycone parametry; kolejna automatyczna zmiana zastapi ostatnie oczekujace zlecenie.
- Testy bez uruchamiania modeli ani GUI: `python -B -m unittest -v test_reproducibility` w katalogu `generator`.

## Benchmark modeli (neutralne sceny fotograficzne)

`benchmark.py` porownuje bezposredni angielski prompt przy stalym seedzie i rozmiarze 1024 x 1024. Domyslnie: Z-Image Turbo, Qwen-Image Turbo, RealVisXL (SDXL), dwie neutralne sceny, seed 42. LoRA, tlumaczenie i negatywny prompt sa wylaczone, zeby ograniczyc zmienne.

1. Uruchom ComfyUI normalnym przyciskiem Start. LM Studio nie jest potrzebne do tego etapu.
2. W PowerShellu w katalogu `generator` uruchom:
   `& 'C:\work\comfyui-venv\Scripts\python.exe' -B benchmark.py`
3. Wyniki trafiaja do `output\benchmark\<identyfikator>\` (obrazy, prompt, workflow JSON oraz `results.csv`). Benchmark niczego nie wyswietla i nie nadpisuje starych wynikow. Czas obejmuje ladowanie modelu; kolejne przebiegi moga byc szybsze z powodu cache.
4. Szybka kontrola samej budowy workflow: dopisz `--dry-run` (bez generacji, zapisu i API). Chroma jest opcjonalna ze wzgledu na dlugi czas: `--models chroma`.

Na tym etapie CSV mierzy czas i status; ocena zgodnosci wizualnej jest osobnym krokiem. Ten sam seed pozwala powtarzac test w ramach danego modelu, lecz nie gwarantuje identycznego ukladu obrazu pomiedzy modelami.
