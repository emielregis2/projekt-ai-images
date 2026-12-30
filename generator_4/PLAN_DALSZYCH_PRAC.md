# AI Images Generator 2 — plan kontynuacji

Punkt kontrolny: 24.12.2026. Testy wstrzymane na prośbę użytkownika.

## Stan prac

- Katalog roboczy: `generator_2`; oryginalny `generator` pozostaje bez zmian.
- Zachowano dotychczasowe GUI z dodatkowym wyborem trybu referencji.
- Rekonstrukcja: img2img Z-Image, domyślna siła zmian 0,10, proporcje referencji. Dobre podobieństwo nie oznacza odtworzenia wyłącznie z promptu.
- Edycja: img2img Z-Image, siła 0,40; w teście czaszki zmiana złota na srebro była niedostateczna i pojawiły się uboczne zmiany.
- Edycja instrukcyjna: natywny workflow Qwen-Image 2.1 Turbo BF16 z bezpośrednim poleceniem. Użytkownik potwierdził oczekiwaną zmianę złota na srebro przy zachowaniu kompozycji.
- Optymalizacja: stabilna nazwa pliku referencyjnego oparta na SHA-256, umożliwiająca ponowne wykorzystanie cache ComfyUI. Zmienione pliki: `generate.py`, `test_runtime.py`, `README_V2.md`. Wszystkie 15 testów jednostkowych zaliczone. Wymagany restart GUI.

## Ostatni pomiar

| Test | Czas |
|---|---:|
| Pierwsza udana edycja instrukcyjna Qwen | 248,84 s |
| Rozgrzany workflow, ta sama referencja i instrukcja, inny seed | 60,56 s |

Przyspieszenie w tym porównaniu: 4,11×, redukcja czasu 75,7%. Parametry jakości nie zostały obniżone. Drugi pomiar wykorzystuje cache; nie stanowi pomiaru wydajności po zmianie instrukcji ani gwarancji czasu zimnego startu. Stabilna nazwa referencji jest objęta testem jednostkowym, lecz jej wpływ w pełnym GUI wymaga jeszcze potwierdzenia po restarcie.

Raporty:
- `output/benchmark_skull_edit/20261224_152405_4f21e2/`
- `output/benchmark_skull_speed/20261224_153757_eb6034/report.json`
- skrypt: `benchmark_skull_qwen_speed.py`

## Kolejność dalszych działań

- [ ] 1. Uruchomić ponownie Generator 2 przez `gui.bat` i sprawdzić dostępność ComfyUI oraz LM Studio. Zweryfikować nową wersję i pustą kolejkę; nie uruchamiać jednocześnie kilku benchmarków.
- [ ] 2. Potwierdzić stabilną referencję na neutralnym obrazie czaszki. Porównać: zimny start, powtórzenie z innym seedem, zmiana instrukcji przy tej samej referencji, oraz powrót do Qwen po użyciu innego modelu. Po 3 pomiary w każdej kategorii, jeżeli czas pozwoli. Raportować medianę oraz zakres.
- [ ] 3. Zmierzyć osobno czas kolejki, ładowania modeli, kodowania tekstu/referencji, samplingu, dekodowania VAE i zapisu. Oddzielić czas LM Studio od czasu ComfyUI i całkowitego czasu GUI.
- [ ] 4. Sprawdzić zarządzanie współdzieloną pamięcią GPU. Podczas testu widocznych było około 6 GiB wolnej pamięci i załadowany model LM Studio. Po zgodzie użytkownika porównać test z załadowanym i czasowo zwolnionym modelem językowym; nie zatrzymywać usług samodzielnie. Ocenić wpływ przełączania modeli i powtórnego ładowania.
- [ ] 5. Zbadać utrzymywanie modelu Qwen oraz cache kodowania referencji w pamięci, z osobną obsługą zmiany instrukcji. Sprawdzić faktyczne zachowanie zainstalowanej wersji ComfyUI przed modyfikacją. Nie zwiększać zajętości pamięci kosztem stabilności.
- [ ] 6. Zweryfikować jakość na neutralnych zadaniach: zmiana koloru ornamentów czaszki, zmiana koloru jednego obiektu, zmiana tła. Ocenić wykonanie polecenia, zachowanie reszty obrazu, proporcje, artefakty i powtarzalność. Jeśli potrzebna jest precyzyjna edycja obszarowa, rozważyć maskę. Nie wyświetlać prywatnych obrazów w rozmowie.
- [ ] 7. Dopiero po pomiarach rozważyć dalsze zmiany techniczne (np. ustawienia cache lub obciążenia pamięci). Ewentualna zmiana precyzji, liczby kroków lub rozdzielczości wyłącznie jako osobny eksperyment z pomiarem jakości, nie jako domyślne obniżenie jakości.
- [ ] 8. Zaktualizować raport, testy i README. Zachować ścieżkę powrotu do działającej konfiguracji. Nie nadpisywać oryginalnego generatora.

## Kryteria sukcesu

- Przyspieszenie powtarzalnych edycji instrukcyjnych, również przy zmianie instrukcji (cel badawczy 30–60 s dla rozgrzanego workflow, nie obietnica).
- Zachowanie zgodności z instrukcją i pozostałych elementów obrazu; wyniki nie mogą być oceniane wyłącznie po szybkości.
- Powtarzalność przy identycznym modelu, workflow, seedzie i wejściu w granicach determinizmu środowiska.
- Brak regresji GUI, stabilności i zapisu wyników.

Po wznowieniu zacząć od punktu 1, nie od instalacji nowych modeli. Nie uruchamiać testów bez wznowienia pracy przez użytkownika.