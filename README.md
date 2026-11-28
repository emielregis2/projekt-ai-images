# Projekt AI Images – instrukcja krok po kroku

> **Uklad katalogow (od 2026-11-21):** kod programu jest w generator\ (szczegolowy opis funkcji: generator\README.md). Dane (output\, prompty\, wejscie\) i dokumentacja (docs\) zostaja tutaj. Polecenia gen.bat, gui.bat, start_*.bat w tym katalogu przekierowuja do generator\.

ASUS ProArt PX13 (Ryzen AI Max+ 395, 128 GB, Radeon 8060S)

## Jak to działa (mapa)
Twój opis po polsku -> **LM Studio** (model językowy pisze prompt po angielsku)
-> **ComfyUI** (model obrazów rysuje) -> plik PNG w folderze `output\`.
Spina to `generate.py` (skrót: `gen.bat`). Wszystko działa lokalnie.

## Stan sprawdzenia
- Zweryfikowane: pelny tor (polski opis -> Qwen 27B -> Z-Image Turbo), ok. 35-50 s / obraz.
- Domyslny model jezykowy: **huihui-qwen3.6-35b-a3b-abliterated-i1** (config.json) - Huihui Qwen3.6 35B-A3B abliterated (MoE, Q4_K_M, 19,7 GB), ok. 46-49 tok/s; prompt powstaje w kilka sekund. Poprzedni domyslny (qwen3.8-27b-unleashed, ok. 13 tok/s) i gemma-4-31b zostaja jako zapasowe. 'Myslenie' modeli jest wylaczone (reasoning_effort = none).
- Maly Qwen 9B zostal usuniety (mylil polskie slowa, np. slon -> czlowiek).
- Modele obrazow w oknie: **zimage** (domyslny, ok. 35-50 s), **sdxl** (RealVisXL V5.0, ok. 51 s po rozgrzaniu) i **chroma** (Chroma1-HD, 435-568 s - bardzo wolna, tylko gdy zalezy na mniejszej cenzurze).
- Pomiar z 2026-11-22: gemma-4-31b-it-uncensored generuje tylko ok. 6-7 tokenow/s (model gesty 31B; limit przepustowosci pamieci), wiec prompt ok. 500 tokenow to ok. 75 s. Dlatego domyslnym modelem jest teraz MoE (zmierzone ok. 7x szybciej).

## Krok 1 – uruchom ComfyUI (silnik obrazów)
1. Dwuklik `start_comfyui.bat`. Otworzy się czarne okno – ZOSTAW je otwarte.
2. Gotowe, gdy w oknie pojawi się adres `http://127.0.0.1:8188`.
3. Zamknięcie okna = wyłączenie silnika.

## Krok 2 – pierwszy obraz BEZ modelu językowego (najprostszy test)
W PowerShell, w tym folderze:
    .\gen.bat "elderly fisherman on a wooden pier at golden hour, 85mm, film grain" --no-llm
Obraz pojawi się w `output\` (obok pliku .txt z promptem). Pierwszy raz trwa dłużej
(wczytywanie modelu do pamięci), kolejne są szybsze.

## Krok 3 – uruchom LM Studio (model językowy)
1. Dwuklik `start_lmstudio_server.bat` (lub: `lms server start`).
2. Sprawdź, jakie modele masz: `lms ls`. Skopiuj nazwę modelu.
3. Zaladuj model: `lms load qwen3.8-27b-unleashed --gpu max` (mozesz pominac - LM Studio wczyta go sam przy pierwszym zapytaniu).
4. Kontrola: w przeglądarce otwórz http://127.0.0.1:1234/v1/models – powinna być lista z Twoim modelem.

## Krok 4 – pełny tor (opis po polsku)
    .\gen.bat "rybak na drewnianym molo o złotej godzinie"
Skrypt zapyta LM Studio o angielski prompt, wypisze go na ekranie i wygeneruje obraz.
Prompt zawsze możesz podejrzeć w pliku .txt obok obrazu.

## Krok 5 – opcje
- `--n 4`            4 obrazy z rzędu (każdy z innym seedem)
- `--seed 123`       powtarzalny wynik (ten sam seed + prompt = ten sam obraz)
- `--model sdxl`     inny model obrazow (`zimage` domyslnie, `sdxl`, `chroma`)
- zmienna `LLM_MODEL`  tymczasowo inny model jezykowy, np. w PowerShell: `$env:LLM_MODEL="gemma-4-31b-it-uncensored"`
- `--no-llm`         pomiń LM Studio, użyj własnego promptu po angielsku
Rozmiar obrazu i domyślny model zmienisz w `config.json` (width/height, "model").

## Który model kiedy
- **zimage** – codzienny wybór: fotorealizm, ~1 min. Nie używa negatywnych promptów.
- **sdxl** - RealVisXL V5.0: fotorealizm, ok. 51 s, szybko reaguje na zmiany promptu; uzywa negatywnych promptow.
- **chroma** - Chroma1-HD: mniej cenzury, ale 435-568 s / obraz (26 krokow) - tylko do wyjatkowych zastosowan.

## Ktory model jezykowy (LLM) kiedy
- **huihui-qwen3.6-35b-a3b-abliterated-i1** - domyslny (MoE: tylko ok. 3 mld parametrow aktywnych na token): 46-49 tok/s, prompt 500 tokenow w ok. 10 s, dobry polski. Sprawdzone: zmiany promptu z priorytetem polecenia (pojedyncze i kolejne), tlumaczenie dlugiego promptu na polski, rozbudowa pomyslu. Przy kilku zmianach z rzedu moze zgubic wczesniejszy dodany szczegol (np. deszcz) - wtedy przelacz na Qwen 27B. Zrodlo: https://hf.co/mradermacher/Huihui-Qwen3.6-35B-A3B-abliterated-i1-GGUF
- **qwen3.8-27b-unleashed** - zapasowy (gesty 27B): dobrze rozumie polski, ok. 9 s na prompt (13 tok/s).
- **gemma-4-31b-it-uncensored** - alternatywa, wyraznie wolniejsza (zmierzone 6-7 tok/s, prompt ok. 500 tokenow = ok. 75 s); uzyj, gdy Qwen odmowi lub da slaby prompt.
- Wersja 9B jest usunieta - gubila tresc opisu.
- Zmiana domyslnego: `config.json` -> `lmstudio.model`.

## Lokalizacje
- Silnik: `C:\work\ComfyUI`, środowisko Pythona: `C:\work\comfyui-venv` (Python 3.12).
- Modele obrazów: `C:\work\ComfyUI\models\...`; modele językowe: `%USERPROFILE%\.lmstudio\models`.
- Ten folder: skrypty, `config.json`, `output\`.

## Gdy coś nie działa
- "Connection refused" na :8188 -> ComfyUI nie jest uruchomiony (Krok 1).
- "Connection refused" na :1234 lub "brak zaladowanego modelu" -> Krok 3.
- Błąd pamięci przy obrazie -> zamknij inne ciężkie programy lub zmniejsz rozmiar w `config.json`.
- Nie instaluj `torch` z PyPI w środowisku `comfyui-venv` – nadpisze wersję AMD ROCm.

## Uwaga: LM Studio a Bionic
Bionic (agent AI od zespołu LM Studio, lipiec 2026) to OSOBNA aplikacja – nie zastępuje LM Studio.
Do tego projektu używamy wyłącznie LM Studio: lokalny serwer API (:1234) i polecenie `lms`.
Bionic oferuje też modele w chmurze (wymaga konta) – do śmiałych promptów używaj tylko modeli lokalnych.

## Krok 6 - z obrazu do opisu (i modyfikacja)
Model z wizja (Qwen3-VL 8B abliterated, `qwen3-vl-8b-instruct-abliterated-v2.0`) opisuje obraz po angielsku, a Ty zmieniasz opis.
Tylko Twoje wlasne / wygenerowane obrazy i sceny - bez odtwarzania wizerunku prawdziwych osob.
- Tylko opis (zapis do `prompty\NAZWA.txt`, edytujesz recznie):
      .\gen.bat --opisz "output\obraz.png"
      .\gen.bat --z-pliku "prompty\obraz.txt"
- Opis + zmiana jednym poleceniem (zmiana po polsku):
      .\gen.bat --z-obrazu "output\obraz.png" "zmien kurtke na czerwona i dodaj deszcz"
- Bez zmiany (podobna scena): `.\gen.bat --z-obrazu "obraz.png"`
Uwaga: to odtwarza PODOBNA scene, nie ten sam obraz. Do zachowania kompozycji potrzebne bylyby img2img/ControlNet (nie dodane).
Model wizji wybiera sie samo (pierwszy `vlm` w LM Studio) albo w `config.json` -> `lmstudio.vision_model`.

## Okienko (gui.bat) - najprostszy sposob pracy
Dwuklik `gui.bat`. Okno ma 4 pola: (1) zdjecie do opracowania promptu - przeciagnij plik, "Wybierz..." albo "Wklej ze schowka";
(2) prompt po angielsku - edytujesz recznie; (3) polecenie po polsku - nowy pomysl albo zmiana promptu; (4) generowanie.
- "Opisz zdjecie -> prompt" - model wizji wpisuje opis bazowy do pola 2 (kopia w `prompty\`).
- "Pomysl -> nowy prompt" - tlumaczy i rozbudowuje polski pomysl. "Zastosuj zmiane do promptu" - nanosi polska zmiane na biezacy prompt.
- GENERUJ uzywa dokladnie tego, co jest w polu 2. Wyniki widac po prawej (strzalki, usuwanie, ponowne uzycie jako zdjecie).
- Kropki na dole: zielona = ComfyUI / LM Studio dziala; przyciski "Start" uruchamiaja je.
- Zdjecia wejsciowe trzymaj w folderze `wejscie\` (np. obrazy z Groka). Tylko fikcyjne dorosle postacie, bez prawdziwych osob.
- Podglad wyniku: kolko myszy = zoom (wzgledem kursora), przeciaganie lewym przyciskiem = przesuwanie, dwuklik lub 'Dopasuj do okna' = caly obraz w oknie, '100%' = piksel do piksela.
- **Tryb dyskretny**: czerwony kwadracik w naglowku panelu wyniku ukrywa wszystkie obrazy (wynik, miniatura zdjecia, historia); przycisk "Pokaz" odslania je tylko na czas przytrzymania. Pola 2 i 3 maja wtedy ciemnoszara, slabo czytelna czcionke. Szczegoly: `generator\README.md`.
- **Enter w polu 3** (polecenie po polsku) = "Zastosuj zmiane do promptu" (+ automatyczne generowanie, jesli zaznaczone). Nowe zdjecie przy pustych polach 2 i 3 samo uruchamia opis i generowanie.
- **Ustawienia w sekcji 4**: rozmiar obrazu, kroki, CFG, shift, sampler, scheduler, powiekszanie (x1.25 / x1.5 / x2), img2img z sila zmian oraz negatyw - domyslne wartosci zalezne od modelu.
- **Potokowanie**: generowanie obrazu dziala na osobnym torze. Gdy ComfyUI rysuje, mozna juz zmieniac prompt (pola 2 i 3, polecenia dla LLM); przycisk GENERUJ czeka do konca biezacego obrazu, a przy wlaczonym auto-generowaniu nastepny obraz ruszy sam po nim. LLM i ComfyUI dziela GPU, wiec w trakcie rownoleglej pracy oba dzialaja nieco wolniej - zysk to czas pracy uzytkownika, nie czas pojedynczego obrazu.
- **Zakoncz prace** (prawy dolny rog): po potwierdzeniu zamyka ComfyUI, wyladowuje modele LM Studio, zatrzymuje jego serwer i zamyka okno.
- Szczegolowy opis wszystkich funkcji: `generator\README.md`.
