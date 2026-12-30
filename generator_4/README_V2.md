# AI Images Generator 2

## Uruchamianie

`gui.bat` lub `start.bat` w katalogu `generator_2`. Oryginalny `generator` nie został zmieniony. Wyniki, prompty i dane wejściowe nowej wersji znajdują się w `generator_2/output`, `generator_2/prompty`, `generator_2/wejscie`. ComfyUI i LM Studio pozostają współdzielone; nie kończ pracy jednego generatora, jeśli drugi korzysta z tych usług.

## Tryb referencji

W sekcji 4 dodano listę **Tryb referencji**. Tryby są zestawami ustawień, które użytkownik może następnie zmienić ręcznie.

- **Rekonstrukcja (domyślnie)**: przy wczytaniu zdjęcia ustawia img2img, proporcje obrazu z dokładnością do siatki 16 px (w zakresie 512–2560 px), siłę zmian 0,10 i brak powiększania.
- **Edycja**: analogicznie, siła zmian 0,40.
- **Edycja instrukcyjna**: wybiera Qwen-Image 2.1 Turbo. Po dodaniu zdjęcia wpisz pojedynczą instrukcję w sekcji 3 i kliknij „Zastosuj zmianę do promptu”. Pole 2 będzie zawierało instrukcję, nie cały opis sceny; automatyczne tłumaczenie i generowanie działają zgodnie z zaznaczeniami. Suwak siły zmian jest w tym trybie nieaktywny, a rozmiar wyjścia wynika z obrazu referencyjnego (wielokrotność 32 px). Natywny workflow został potwierdzony na neutralnym przykładzie czaszki.
- **Inspiracja**: wyłącza img2img; opis może posłużyć jako interpretacja tekstowa.
- **Ręczny**: nie modyfikuje parametrów.

Qwen-Image 2.1 korzysta z osobnego natywnego workflow w trybie Edycja instrukcyjna, nie z klasycznego img2img. W trybach Rekonstrukcja/Edycja aplikacja przełącza Qwen na Z-Image, jeśli jest dostępny. Po wczytaniu wcześniej wygenerowanego wyniku zachowane jest dotychczasowe przywracanie jego parametrów. Seed kontroluje losowość, nie jest kodem obrazu. Podobieństwo wynika głównie z właściwego przekazania referencji i ustawień, nie z seeda.

## Testy i ograniczenia

18 testów jednostkowych sprawdza istniejące workflow, bezpieczeństwo zapisu, obsługę połączeń, proporcje i ustawienia trybów referencyjnych, w tym Qwen. `benchmark_skull_reference.py` i `benchmark_skull_qwen_edit.py` są kontrolowanymi testami konkretnego neutralnego zdjęcia czaszki, bez otwierania podglądu; wyniki i metadane zapisują w `output/benchmark_skull/<id>/` oraz `output/benchmark_skull_edit/<id>/`. Workflow w aplikacji jest identyczny z workflow z udanego benchmarku Qwen. Pierwsza próba trwała 248,84 sekundy; nie jest to gwarancja czasu kolejnych zadań. Raport ilościowy ma charakter pomocniczy, nie potwierdza identyczności pikselowej ani jakości wszystkich szczegółów. Wrażliwe pliki pozostają poza raportem. Wartości trybu Edycja są wyjściowe, nie uniwersalne dla wszystkich modeli.

`runtime.json` ustawia timeouty oraz TTL katalogu modeli. Cykliczna kontrola usług jest zabezpieczona przed nakładaniem się, a wysyłka zadania czeka na gotowość websocket zamiast stałego opóźnienia. Zmiany ustawień wymagają ponownego uruchomienia GUI.

## Wydajność Qwen — 24.12.2026

Test enchmark_skull_qwen_speed.py: przy powtórzeniu tej samej neutralnej referencji i instrukcji z innym seedem ComfyUI wykorzystał cache. Czas wyniósł 60,56 s wobec wcześniejszych 248,84 s (4,11 razy szybciej). Parametry jakości nie zostały obniżone. Wysłanie identycznego pliku referencyjnego korzysta obecnie ze stabilnej nazwy SHA-256, aby niepotrzebnie nie unieważniać cache. Wynik dotyczy rozgrzanego workflow; zmiana instrukcji, referencji lub modelu może wymagać ponownego kodowania lub ładowania. Raport: output/benchmark_skull_speed/20261224_153757_eb6034/report.json.


## Adaptacyjny opis referencji (27.12.2026)

W GUI funkcja opisu zdjęcia korzysta z nowego `system_prompts.vision_detailed`: krótkie konkretne opisy, długość zależna od rodzaju sceny, pozycje i światło, granica wieku 18 lat i neutralny nieseksualny opis osób. Nie wymusza już minimalnej liczby 350 słów ani dodatkowych wywołań tylko z powodu długości. Odpowiedź `PROMPT` / `NEGATIVE` jest rozdzielana na dwa istniejące pola GUI; niepoprawny format lub odmowa przerywają operację. Użycie pola negatywnego przez silnik jest zależne od modelu (dotychczasowe workflow Z-Image Turbo i Qwen Turbo nie zostały zmienione). Krótki tryb CLI pozostał bez zmian; negatyw po opisie dotyczy referencji, nie jest automatycznie przeliczany przy każdej późniejszej zmianie tekstu.

18 testów jednostkowych zaliczonych, bez uruchamiania generacji. Kopia sprzed zmian: `backup_prompt_20261227_125608/`. Wymagany restart GUI.


## Stabilny format odpowiedzi modelu wizji (27.12.2026)

GUI zachowuje dwa pola, ale szczegółowy opis korzysta teraz z wymuszonego schematu JSON (`status`, `prompt`, `negative`) zamiast nagłówków tekstowych. Odmowa lub nieprawidłowy JSON zatrzymuje operację. Nie zmieniono granicy wieku 18 lat ani zasad neutralnego opisu. Pliki inne niż PNG/JPEG są dekodowane i przesyłane jako PNG w pamięci, z zachowaniem oryginalnego pliku. Limit odpowiedzi: 3000 tokenów. Test integracyjny z neutralnym WebP zakończył się pomyślnie po 7,6 s (112 słów opisu, 25 terminów negatywnych). 22 testy jednostkowe zaliczone. Kopia przed zmianą: `backup_structured_20261227_132038/`. Wymagany restart GUI.


## Porównawczy prompt v2.3 (27.12.2026)

Dodano `system_prompts.vision_detailed_v2_3` i osobne polecenie wysyłane z obrazem, przystosowane do JSON oraz neutralnego nieseksualnego opisu i granicy 18 lat. Dotychczasowy `vision_detailed` pozostaje domyślny i nie został nadpisany. `benchmark_vision_ab.py --smoke --repetitions 1` porównał obie wersje na jednym neutralnym obrazie kontrolnym (5,906 s i 9,031 s; oba JSON poprawne). Raport: `output/benchmark_vision_ab/20261227_133932_33e2f8/report.json`. Pełny test wymaga manifestu zatwierdzonych neutralnych zdjęć (`--manifest <plik.json> --repetitions 3`), np. wpis z `path`, `category` (`clothed_adult`, `landscape`, `object`, `interior`, `neutral_scene`) i `confirmed_nonsexual: true`. Dziennik testowy zapisuje oba pola udanych odpowiedzi; nie zapisuje surowych odmów. Brak automatycznych ponowień w benchmarku, by nie maskować błędów; ocena merytoryczna wymaga osobnego przeglądu, pola jakości zostają puste do czasu recenzji. 23 testy jednostkowe zaliczone.
