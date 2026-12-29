# AI Images Generator 3 — integracja ComfyUI MCP

## Uruchomienie
W katalogu `generator_3` uruchom `start.bat` (lub `gui.bat`). Interfejs pozostaje oparty na oryginalnym GUI Generatora 2. W dolnym pasku wybierz transport `mcp` (domyślny) lub `api`. Modele, presety, tłumaczenie i ustawienia obrazu pozostają takie jak w bazie v2. Wersje 1 i 2 nie zostały zmodyfikowane.

## Architektura
`gui.py` → `generate.py` → wybrany transport → lokalne ComfyUI.
MCP korzysta z zainstalowanego `comfy-mcp` w `../mcp_integration/.venv`, przez stdio. Ustawienia są w `mcp_settings.json`. Komunikacja z ComfyUI odbywa się na `127.0.0.1:8188`. MCP sprawdza poprawność workflow i brak płatnych operacji przed jednorazowym przesłaniem zadania. Odczyt historii i wyników nadal korzysta z lokalnego HTTP. W przypadku utraty odpowiedzi nie następuje automatyczne ponowienie ani przełączenie na API. Zanim ręcznie ponowisz zadanie, sprawdź kolejkę ComfyUI.

Przełączenie na API zachowuje dotychczasową metodę pracy. W obu trybach używa się tego samego grafu, modelu, promptu i seeda. MCP nie zastępuje silnika generowania, więc sam z siebie nie zwiększa jakości ani szybkości generowania GPU. Jest dodatkową warstwą integracji, diagnostyki i kontroli.

## Edycja obrazu
- Tryb Rekonstrukcja: odtwarza obraz z małą siłą zmian.
- Tryb Edycja instrukcyjna (Qwen): polecenie modyfikuje obraz referencyjny. Opcjonalnie przyciskiem `Obszar: caly obraz` wskaż prostokąt wokół zmienianego obiektu. Po wybraniu zmiany zaznaczenie pozostaje aktywne do jego usunięcia lub wymiany referencji. Zmieniana jest kompozycja obszaru; reszta pochodzi z obrazu wejściowego. Miękka krawędź pozwala płynnie połączyć oba fragmenty. Jest to kompozycja wyniku Qwen, nie dedykowany model inpaintingu. Jej cel to zachowanie pozostałej części zdjęcia. Nie gwarantuje idealnego dopasowania krawędzi ani identyczności pikselowej dla wszystkich formatów. Zaznaczenie obowiązuje wyłącznie w trybie instrukcyjnym Qwen.
- Seed nie jest obrazem. Powtarzalność zależy od seeda, grafu, wersji modeli, parametrów i obrazu bazowego.

## Dane i diagnostyka
Nowe dane są zapisywane lokalnie w `generator_3/output`, `prompty`, `wejscie` (nie kopiowano historii ani prywatnych obrazów z v2). W `jobs/<id>/` są graf workflow, `execution.json` z identyfikatorem i statusem zadania oraz log procesu MCP. Graf może zawierać treść promptu i nazwę referencji; katalog pozostaje lokalny w projekcie. W metadanych wyniku jest pole `execution` z transportem i identyfikatorem zadania. `source_manifest.json` dokumentuje 29 plików bazowych i sumy SHA256. Usługi oraz pliki modeli pozostają współdzielone; podczas zamykania można zamknąć sam generator, bez zatrzymywania ComfyUI i LM Studio.

## Testy (29.12.2026)
`C:\work\comfyui-venv\Scripts\python.exe -B -m unittest discover`: 31/31 testów poprawnych (23 regresyjne i 8 nowych). Sprawdzono rzeczywistą inicjalizację GUI oraz brak zmian we wszystkich 29 bazowych plikach v2. Test lokalnego MCP oraz API wygenerował neutralny obraz 512×512 (latarnia morska, Z-Image Turbo, seed 427). Obrazy miały identyczny SHA256 pikseli RGB. Czas MCP 21,28 s; API 1,62 s, ale API zostało wykonane po MCP i mogło używać cache, więc wynik nie jest porównaniem szybkości silników. Szczegóły: `benchmark_transport_result.json`. Wykonanie `benchmark_transport.py` powtarza ten test na pustej kolejce. Do dalszej weryfikacji pozostaje pełny test wydajności z rozgrzanym modelem i naprzemienną kolejnością oraz wizualna kontrola wszystkich ekranów i lokalnej edycji Qwen.

Dodatkowo rzeczywisty MCP zweryfikował graf lokalnej edycji Qwen wraz z maską (valid=true, bez błędów i ostrzeżeń). Nie uruchomiono tej edycji na GPU w tym teście.
