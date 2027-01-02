**[English](CHANGELOG.md)** | **[Polski](CHANGELOG.pl.md)**

# Lista zmian (Changelog)

Wszystkie istotne zmiany w projekcie **TileSet Map Maker** są dokumentowane w tym pliku.

## [9.20.7] - 2027-01-02

### Naprawiono — Aktualna dokumentacja, poprawność dialogu eksportu i spójność strony/dokumentów

- **Dokumentacja zgodna z kodem (`README.md`, `README.pl.md`, `RELEASING.md`, `RELEASING.pl.md`, `SECURITY.md`, `SECURITY.pl.md`):** README opisuje faktyczne migawki autozapisu z odzyskiwaniem po awarii przy starcie, konfigurowalne skróty klawiszowe z wykrywaniem konfliktów oraz wszystkie publikowane formaty paczek, w tym pakiet Arch `.pkg.tar.zst` (zamiast sztywnego „trzy paczki”). RELEASING dokumentuje zmianę `pkgver` w `packaging/arch/PKGBUILD`, zasób pakietu Arch, pliki `SHA256SUMS.txt.sig` oraz `update-manifest.json`/`.sig` i aktualne przykłady 9.x; SECURITY wskazuje bieżącą wspieraną serię 9.x.
- **Treści funkcji na stronie (`web/src/content/en.ts`, `web/src/content/pl.ts`):** lista narzędzi zawiera teraz narzędzie kolizji (`C`) — jedenaście zamiast dziesięciu narzędzi — a chip eksportu opisuje autozapis z odzyskiwaniem po awarii.
- **Dialog eksportu PNG (`ui/dialogs/export_dialog.py`, `core/localization.py`):** etykieta informacyjna pokazuje rzeczywiste wymiary kafelka (`tile_width×tile_height`, np. `32×48`) zamiast kwadratu; przełączenie zakresu na **Wszystkie mapy** zmienia ścieżkę docelową w katalog wyjściowy (etykieta, dialog wyboru katalogu, katalog używany przez `export_maps_png`), powrót przywraca ścieżkę pliku `.png`, a komunikat sukcesu dla **Wszystkie mapy** podaje katalog docelowy zamiast ścieżki pliku. Nowe klucze EN/PL: `dialog.export.path_directory`, `dialog.export.browse_dir_title`, `dialog.export.success_all`.
- **Weryfikacja:** `scripts/check_i18n.py` przechodzi (2031 kluczy EN/PL, 6 par dokumentów), `tests.test_phase1_integrity` + `tests.test_preferences_system` przechodzą (8 testów), `run_app.py --smoke-test` kończy się kodem 0, `scripts/run_tests_parallel.py --workers 6` zalicza wszystkie 119 modułów testów, a `web/scripts/check-locales.mjs` potwierdza zgodność treści EN/PL.

## [9.20.6] - 2027-01-02

### Naprawiono — Aktualizacja nieaktualnych testów do formatu `.tmmap` v2 (ZIP), bieżących tłumaczeń i trybu testowego

- **Testy kontenera `.tmmap` v2 ZIP (`tests/test_phase10_release.py`, `tests/test_paths_tmx_png_and_tools.py`, `tests/test_licensing_and_about.py`):** testy cykli zapisu/odczytu czytają teraz `manifest.json` z archiwum ZIP zamiast dekodować binarny kontener jako JSON UTF-8; test zapisu/odczytu mapy PNG weryfikuje osadzone zasoby `resources/sha256_*`, wpisy `resource_index`/`embedded_resource` w manifeście oraz przenośność po usunięciu źródłowego obrazu i przeniesieniu katalogu projektu (bez katalogu `assets/` obok); test eksportu licencyjnego sprawdza tekst manifestu i TMX pod kątem braku GPL/znaku wodnego.
- **Bieżące etykiety dwujęzyczne (`tests/test_stage2_palette_verification.py`):** asercje etykiet panelu właściwości porównują teraz aktualne tłumaczenia `properties.single_tile`, `properties.tileset_block`, `properties.cell` i `properties.tiles` po polsku i angielsku, z weryfikacją aktualizacji etykiety typu po zmianie języka.
- **HUD i uruchamianie w subprocessie (`tests/test_roadmap_completion.py`, `tests/test_map_selection_system.py`, `tests/test_library_move_selection.py`, `tests/test_language_persistence.py`, `ui/main_window.py`):** test renderowania HUD sprawdza domyślne wyłączenie preferencji `show_hud` i jawnie włącza nakładkę przed rysowaniem; `MainWindow` rozpoznaje `TILESET_MM_TESTING=1` (obok `unittest`/`--smoke-test`), pomijając odzyskiwanie/onboarding przy starcie i harmonogram aktualizacji w tle, a testy subprocessowe skrótów/biblioteki/języka ustawiają tę zmienną, aby modalny onboarding nie blokował ani nie powodował przekroczenia czasu scenariusza.
- **Weryfikacja:** 68 wskazanych testów przechodzi, `scripts/run_tests_parallel.py --workers 6` zalicza 119/119 modułów, `scripts/check_i18n.py` przechodzi (2028 kluczy), a `run_app.py --smoke-test` kończy się kodem 0.

## [9.20.5] - 2027-01-02

### Naprawiono — Kompletna lokalizacja UI (filtry plików, podpowiedzi, placeholdery) i retranslacja menu View/minimapy

- **Przetłumaczone filtry dialogów i podpowiedzi akcji (`ui/dialogs/export_selected_tiles_dialog.py`, `ui/dialogs/missing_resources_dialog.py`, `ui/dialogs/pixel_editor_dialog.py`):** filtry plików PNG/ZIP/obrazów oraz podpowiedzi Cofnij/Ponów w edytorze pikselowym pochodzą teraz z kluczy EN/PL (`dialog.export_selected_tiles.png_filter` / `zip_filter`, `dialog.missing_resources.images_filter`, `pixel_editor.png_filter`, `tooltip.with_shortcut`), więc przełączanie języka aktualizuje wszystkie etykiety w obie strony.
- **Przetłumaczone placeholdery i wartości domyślne (`ui/dialogs/preferences_dialog.py`, `ui/properties_panel.py`):** placeholder koloru akcentu jest budowany z `appearance.accent.placeholder` z nazwanymi parametrami, domyślny prefiks nazw eksportu korzysta z `settings.export_default_prefix_value` (`tile` / `kafelek`), a placeholder właściwości kolizji z `properties.collision_properties_placeholder`. Natywne nazwy języków (`English`, `Polski`) pozostają nieprzetłumaczone i są udokumentowanym wyjątkiem audytu w `core/localization_audit.py`.
- **Retranslacja menu View i minimapy (`ui/main_window.py`):** przywrócono dedykowany przełącznik widoczności `Minimapa` / `Minimap` w menu Widok zsynchronizowany z widocznością docku minimapy; wszystkie pozycje menu View (Układ, Panele dokowalne, Minimapa, Pasek zakładek map, Przestrzeń robocza, Dostosuj paski narzędzi) oraz etykiety podmenu paneli poprawnie przełączają się między polskim a angielskim.
- **Testy regresyjne (`tests/test_i18n_hardcoded_strings_regression.py`):** weryfikują nowe klucze EN/PL i formatowanie skrótów, natywne nazwy języków oraz placeholder akcentu w Preferencjach, a także dwukierunkową retranslację menu View/minimapy/paneli na prawdziwym MainWindow; audyt lokalizacji i `scripts/check_i18n.py` przechodzą z zerem twardych stringów UI.

## [9.20.4] - 2027-01-02

### Naprawiono — Równe ramiona ścieżek blue_water i przewidywalne anulowanie zaznaczania

- **Symetryczne ramiona ścieżek `blue_water` (`core/rpg_autotile.py`):** synteza bloków 3×3 wybiera teraz fazę pasm względem górnego kwartyla szerokości powierzchni zamiast mediany (która często trafiała szwem kafelków w zwężenia krzywizny brzegu), zakotwicza promienie wewnętrznych narożników w głębokości brzegu sąsiedniego szwu ramienia (z szerszą tolerancją odstających wartości) oraz uzupełnia erodowany klin brzegu wewnętrznych narożników w rysowanych 2×2 blokach towarzyszących z banku promieniowego bez zmiany rzędów/kolumn szwu. Efekt: skrzyżowanie niebieskiej wody zachowuje ≥18 px wody na każdym szwie ramienia, różnicę szerokości lewo/prawo w centrum ≤2 px, ciągłość szwu lewe ramię/centrum (≤2 px) oraz ≥10 pikseli brzegu w każdym z czterech wewnętrznych narożników 8×8.
- **Anulowanie zaznaczania przez Escape/FocusOut (`ui/map_canvas.py`):** pojedynczy `Escape` (lub `FocusOut`) w trakcie przeciągania lub przesuwania zaznaczenia anuluje teraz wyłącznie bieżący gest, zachowując wcześniej zatwierdzone zaznaczenie; `Escape` bez aktywnego gestu nadal czyści zaznaczenie. Kolejne przeciągnięcie wewnątrz zachowanego zaznaczenia przewidywalnie przesuwa kafelki zamiast tworzyć nowe zaznaczenie.
- **Testy regresyjne (`tests/test_blue_water_arms_and_selection_escape.py`):** utrwalają szerokości/symetrię ramion skrzyżowania blue_water i pokrycie brzegu w wewnętrznych narożnikach oraz anulowanie gestu przesuwania przez Escape/FocusOut, późniejsze przesunięcie zaznaczenia i finalne czyszczenie przez Escape.

## [9.20.3] - 2027-01-02

### Naprawiono — Odporność konfiguracji i biblioteki tilesetów na uszkodzone/brakujące pliki

- **Biblioteka tilesetów zachowuje wpisy z brakującymi plikami (`core/config_manager.py`, `ui/tileset_palette_widget.py`):** `ConfigManager.restore_tileset_library()` nie pomija już zapisanych zasobów, których plik zniknął z dysku. Takie wpisy pozostają zarejestrowane z metadanymi, konfiguracją tilesetu i przypisaniem do folderu, są oznaczone jako brakujące (`file_info["missing"]`) i zwracane przez `AssetManager.get_missing_assets()`, dzięki czemu biblioteka pokazuje je z przetłumaczonym znacznikiem/podpowiedzią „brak pliku”, a użytkownik może je relinkować przez Brakujące zasoby lub świadomie usunąć. Zapis biblioteki nie gubi tych wpisów.
- **Uszkodzony `app_config.json` zachowywany przed nadpisaniem (`core/config_manager.py`, `ui/main_window.py`):** `ConfigManager.load()` kopiuje nieczytelne lub niebędące obiektem pliki konfiguracji do `<config>.corrupt-<timestamp>.bak` przed powrotem do ustawień domyślnych, loguje błąd i udostępnia `config_load_recovered` / `config_load_error` / `corrupt_backup_path`. `ConfigManager.save()` sprawdza istniejący plik i odmawia nadpisania uszkodzonego pliku, jeśli kopia nie została utworzona. `MainWindow` pokazuje ostrzegawczy baner z nazwą zachowanej kopii. Nowe teksty EN/PL dla powiadomienia i biblioteki.
- **Testy regresyjne (`tests/test_config_resilience.py`):** uszkodzony JSON i nieobiektowy korzeń tworzą kopię `.corrupt-*.bak` z oryginalną treścią i wracają do domyślnych ustawień; `save()` zachowuje plik uszkodzony z zewnątrz przed zapisem; poprawne konfiguracje ładują się i zapisują bez zmian i bez kopii; wpisy biblioteki z brakującym plikiem przetrwają restore → save → reload jako brakujące z zachowanym folderem/metadanymi, a relink czyści stan brakującego pliku; uszkodzona konfiguracja pokazuje baner odzyskania w UI.

## [9.20.2] - 2027-01-02

### Naprawiono — Kolory motywu w panelu warstw i dialogach (Studio Light / High Contrast / własny akcent)

- **Panel warstw (`ui/layer_panel.py`, `ui/theme_manager.py`, `ui/styles.py`):** usunięto sztywne ciemne style inline z etykiet krycia/trybu mieszania, pola wyboru trybu i przycisków akcji. Korzystają one z globalnych reguł motywu QSS (`#LayerPanel QLabel[layerInfo="true"]`, `#LayerPanel QComboBox`, `#LayerPanel QToolButton`) budowanych z tokenów motywu, a stany hover/pressed wynikają z akcentu użytkownika (`palette(highlight)` / `palette(link)` / `palette(link-visited)`). Aktualizacje samego akcentu odświeżają te kontrolki oraz przyciski `primary`, a rola palety `HighlightedText` dobiera teraz kontrastowy kolor tekstu na akcencie, dzięki czemu Studio Light, High Contrast i własne akcenty pozostają czytelne.
- **Dialogi i widżety (`ui/dialogs/export_dialog.py`, `ui/dialogs/shortcuts_dialog.py`, `ui/paths_panel.py`, `ui/widgets/update_toast.py`, `ui/dialogs/tile_randomizer_dialog.py`, `ui/dialogs/about_dialog.py`, `ui/dialogs/preferences_dialog.py`, `ui/dialogs/update_dialog.py`):** etykiety informacyjne/przygaszone używają właściwości opartych na tokenach motywu (`infoText`, `sectionLabel`, `emptyHint`) zamiast `#a1a1aa/#71717a/#94a3b8`; stopka przeglądu w oknach O programie podąża za tokenem `text_secondary` i odświeża się przy zmianie motywu; przyciski Zapisz w Preferencjach oraz główne przyciski eksportu PNG/TMX używają akcentowego stylu `primary` zamiast `#2563eb/#1d4ed8`; tabela losera kafelków oraz ramka/pasek postępu/odznaka toastu aktualizacji korzystają z globalnego QSS `surface_alt`, `success` i kolorów z tokenów zamiast sztywnych `#18181b/#22c55e/#16a34a`; przyciski podglądu własnego koloru dobierają kontrastowy kolor tekstu. Toast aktualizacji używa rzeczywistych kluczy tokenów motywu (`panel_bg`, `text_primary`, `text_secondary`, `success`).
- **Testy regresyjne (`tests/test_theme_hardcoded_colors.py`):** skan źródeł blokuje stare ciemne/niebieskie literały w otymatyzowanych widżetach, a rendery offscreen weryfikują kolory w Dark, Studio Light, High Contrast i własnym akcencie `#e85d04` dla panelu warstw, dialogów Eksport/Skróty/Preferencje/O programie/Loser/Update, podpowiedzi pustej listy Ścieżek i toastu aktualizacji, w tym kontrast etykiet z renderu ≥ 4,5:1, kolory akcentu hover/przycisków, odświeżanie akcentu na żywo oraz zapisane zrzuty ekranu.

## [9.20.1] - 2027-01-02

### Naprawiono — Konflikty skrótów, aktualny dialog skrótów i ujednolicona rejestracja skrótów

- **Rozstrzygnięty konflikt skrótu `V` (`ui/map_canvas.py`, `core/shortcuts.py`, `ui/main_window.py`):** `V` wybiera teraz wyłącznie narzędzie **Obiekt**. Odbicie pionowe jest dostępne pod **`Shift+V`**, a odbicie poziome pod **`H` / `Shift+H`** — spójnie dla pędzla, zaznaczenia, stempla i narzędzia obiektu (wcześniej `V` był przechwytywany przez akcję QAction narzędzia Obiekt i odbicie pionowe było nieosiągalne). Naprawiono ścieżki odbicia zaznaczenia odwołujące się do nieistniejącego atrybutu `has_selection`; stan zaznaczenia `SelectTool` jest teraz sprawdzany przez `_selected_cells()`, więc `R`, `H` i `Shift+V` działają na zaznaczeniu.
- **Aktualny dialog skrótów (`ui/dialogs/shortcuts_dialog.py`):** dialog jest budowany z bieżącego `ShortcutManager` oraz współdzielonego opisu `CANVAS_SHORTCUTS` używanego przez `MapCanvas`, dzięki czemu pokazuje rzeczywiste, działające skróty (m.in. `Ctrl+Shift+S`, `Ctrl+K`, `Ctrl+,`, `Q`, `F11`, `Ctrl+X`, `Ctrl+A`, `Ctrl+C/V`, `Delete / Backspace`, `R / Shift+R`, `H / Shift+H`, `Shift+V`, `+ / -`, `Ctrl+D`) bez zduplikowanego wiersza `V` i bez nieaktualnych pozycji. Wiersze odświeżają się przy zmianie języka EN/PL.
- **Ujednolicona rejestracja skrótów (`core/shortcuts.py`, `ui/main_window.py`, `ui/dialogs/preferences_dialog.py`):** każdy klucz z `DEFAULT_SHORTCUTS` jest rejestrowany na rzeczywistej akcji `QAction` przez `ShortcutManager`, w tym `copy`, `cut`, `paste`, `delete` (obsługa alternatywnych sekwencji rozdzielanych `;`, np. `Delete; Backspace`), `select_all`, `save_as`, `command_search`, `preferences`, `zoom_in/out/reset`, `exit` i `fullscreen`; usunięto martwe wpisy `radial`/`paste_stamp`. Usunięto sztywne wywołania `setShortcut()` na akcjach, menu Siatka pozostaje zsynchronizowane z akcją, a Preferencje korzystają z tej samej kolejności i znormalizowanego wykrywania konfliktów.
- **Bezpieczeństwo pól tekstowych:** skróty narzędzi i edycji pozostają ograniczone do canvasu, `Q` ignoruje modyfikatory, a wpisywanie liter/Delete/Backspace w polach wyszukiwania nie zmienia aktywnego narzędzia ani zawartości mapy.
- **Testy regresyjne (`tests/test_shortcut_conflicts.py`):** testy QTest na prawdziwym `MainWindow` weryfikują unikalne, zarejestrowane skróty bez martwych mapowań, `V` wybierające Obiekt bez odbicia, `Shift+V`/`H`/`Shift+H` odbijające pędzel, zaznaczenie, obiekt i stempel, wpisywanie w polu tekstowym bez zmiany narzędzia/mapy, zgodność wierszy dialogu skrótów z akcjami i tłumaczenia EN/PL, personalizację przez `ShortcutManager` z odrzucaniem konfliktów oraz kontekst akcji narzędzi ograniczony do canvasu.

## [9.20.0] - 2027-01-02

### Dodano — Zarządzanie warstwami kolizji i edycja kształtów kolizji w UI

- **Warstwy kolizji w panelu Warstwy (`ui/layer_panel.py`, `ui/main_window.py`):** nowy przycisk **Nowa warstwa kolizji**, pozycja w menu kontekstowym i akcja menu Warstwa tworzą warstwę `layer_type="collision"` przez `LayerAddCommand` (pełne Undo/Redo i oznaczanie zmian). Menu kontekstowe zyskuje podmenu **Typ warstwy** (`Kafelki` / `Obiekty` / `Kolizje`) oparte na nowym `LayerTypeChangeCommand`; zmiana typu warstwy z kafelkami (lub kształtami kolizji) wymaga najpierw potwierdzenia, żeby dane nie zostały ukryte po cichu. Warstwy kolizji pokazują dedykowaną ikonę, podpowiedź typu i liczbę kolizji w drzewie. Wszystkie teksty w EN/PL.
- **Narzędzie rysowania/edycji kolizji (`core/tools/collision_tool.py`, `core/tools/__init__.py`, `ui/tool_panel.py`, `ui/map_canvas.py`, `ui/main_window.py`):** nowe narzędzie **Kolizje** (skrót `C`, przycisk w panelu Narzędzia, pozycja w menu Narzędzia, pasek kontekstowy) działa na aktywnej warstwie kolizji. Rysowanie prostokątów i elips przez przeciąganie (przyciąganie do siatki kafelków domyślnie włączone, opcjonalnie swobodnie przełącznikiem **Przyciągaj do siatki**), zaznaczanie kształtów, przesuwanie, zmiana rozmiaru uchwytami narożników, usuwanie (klawisz Delete, przycisk na pasku kontekstowym) i anulowanie przeciągania klawiszem Esc; każda operacja przez Undo/Redo (`CollisionAddCommand`, `CollisionUpdateCommand`, `CollisionRemoveCommand`).
- **Właściwości kolizji i podgląd na canvasie (`ui/properties_panel.py`, `core/render_engine.py`):** panel Właściwości pokazuje `blocking`, `trigger`, `interaction_label` i własne `properties` zaznaczonego kształtu kolizji z cofalnym zatwierdzaniem. Canvas/renderer rysuje przerywany podgląd tworzenia oraz wyróżnione uchwyty zaznaczenia, zachowując dotychczasową wizualizację czerwony = blokująca / niebieski = przechodnia (renderer nadal rysuje kolizje tylko dla `layer_type == "collision"`).
- **Spójność zapisu/eksportu (`core/external_formats.py`):** eksport TMX zapisuje etykietę interakcji kolizji jako `tileset_map_maker.interaction_label`, a import ją odtwarza (zamiast zastępować nazwą obiektu), więc `.tmmap`, round-trip TMX i `ProjectIO.export_collision_json()` zachowują kształt, `blocking`, `trigger`, etykietę i właściwości dla danych `walkable` / `get_interactions_at`.
- **Dokumentacja i nowa ikona:** README.md / README.pl.md opisują narzędzie kolizji i przepływ pracy z warstwami; nowa ikona `icons/outline/collision.svg` zarejestrowana w `IconFactory`, skrót opisany w dialogu Skróty i liście Preferencji.
- **Testy regresyjne (`tests/test_collision_ui.py`):** tworzenie warstwy kolizji + Undo/Redo i wyświetlanie w panelu, zmiana typu warstwy z potwierdzeniem kafelków/kolizji, rysowanie prostokąta i elipsy z przyciąganiem i swobodnie (API narzędzia i prawdziwe zdarzenia myszy na canvasie), zaznaczanie/przesuwanie/zmiana rozmiaru/usuwanie/anulowanie z Undo/Redo, pola panelu Właściwości + Undo/Redo, kolory renderera i rysowanie tylko na warstwie kolizji, nakładki zaznaczenia/podglądu, round-trip `.tmmap` + JSON + TMX, `walkable`, zrzut offscreen canvasu PNG z weryfikacją pikseli oraz integracja MainWindow (narzędzie/pasek kontekstowy/skrót/EN-PL).

## [9.19.0] - 2027-01-02

### Dodano — Działający eksport animowanych map GIF/APNG z dostępem w UI

- **Backend animacji na Pillow (`core/project_io.py`):** `ProjectIO.export_animated_map()` nie korzysta już z `QImageWriter` (który zwracał `Unsupported image format` i nie potrafił zapisać animacji wieloklatkowej). Klatki aktywnej mapy są renderowane z animacji `MapItem` przez `manual_frame` do obrazów RGBA i zapisywane przez Pillow: wieloklatkowy GIF (`save_all`, paleta z zarezerwowanym indeksem przezroczystości, czasy trwania klatek, `loop=0`, `disposal=1`) oraz APNG (`format="PNG"`, `save_all`, czasy trwania klatek, `loop=0`). `scale` używa skalowania nearest-neighbor (`Image.Resampling.NEAREST`), `transparent_bg` zachowuje kanał alfa, `crop_to_content` i `frame_count` działają jak dotychczas, a nowa opcja `speed` skaluje czasy trwania klatek. `export_gif()` / `export_apng()` zachowują dotychczasowe sygnatury.
- **Bezpieczne błędy i atomowy zapis:** `export_animated_map()` zwraca przetłumaczony błąd EN/PL (`error.animated.no_animation`, `error.animated.unsupported_format`, `error.animated.write_failed`), gdy aktywna mapa nie ma widocznych animowanych kafelków lub zapis się nie powiedzie; plik jest zapisywany do pliku tymczasowego w katalogu docelowym i przenoszony przez `os.replace`, więc nieudany eksport nie zostawia częściowego pliku ani nie nadpisuje istniejącego.
- **Integracja z UI (`ui/dialogs/animated_export_dialog.py`, `ui/main_window.py`):** nowe akcje menu Plik **Eksport animowanego GIF...** i **Eksport animowanego APNG...** (zarejestrowane także w kategorii paska narzędzi `import_export`) otwierają `AnimatedExportDialog` ze ścieżką pliku, skalą (1×/2×/4×/8×), liczbą klatek (Auto lub stała), prędkością odtwarzania (0,25×–4×), obszarem eksportu (cała mapa / przycięcie do zawartości) i przezroczystym tłem oraz podsumowaniem animowanych kafelków/klatek/wymiarów mapy. Dialog wywołuje `ProjectIO.export_gif()` / `export_apng()` i pokazuje konkretny błąd przy niepowodzeniu. Wszystkie nowe teksty interfejsu mają tłumaczenia EN/PL i są odświeżane przy zmianie języka.
- **Dokumentacja:** README.md i README.pl.md opisują rzeczywisty przepływ eksportu animowanego GIF/APNG.
- **Testy regresyjne (`tests/test_animated_export.py`):** eksport wieloklatkowego GIF i APNG (PIL i Qt odczytują pliki, `n_frames == 3`, poprawne wymiary, kolory pikseli każdej klatki, przezroczyste narożniki, czasy trwania klatek), błąd braku animacji nie zostawia częściowego pliku i nie nadpisuje istniejącego, komunikaty błędów EN/PL, skalowanie nearest-neighbor z nieprzezroczystym tłem, opcje liczby klatek/prędkości/przycięcia, przepływ eksportu dialogu dla GIF i APNG oraz tłumaczenia tytułów dialogu, a także akcje/menu/pasek narzędzi w MainWindow i zmianę języka.

## [9.18.1] - 2027-01-02

### Naprawiono — Import TMX zachowuje niekwadratowe kafelki (tilewidth != tileheight)

- **Prostokątna siatka mapy przy imporcie (`core/external_formats.py`):** `TiledTMX.import_project()` tworzy teraz projekt z `tile_size=tile_width`, `tile_width=tile_width` i `tile_height=tile_height` zamiast spłaszczać mapę do `tile_width × tile_width`. Mapa TMX 32×48 zachowuje `map.tile_width == 32`, `map.tile_height == 48`, a zaimportowane kafelki mają `source_w == 32`, `source_h == 48`, `dest_w == 32`, `dest_h == 48`.
- **Spójna matematyka Y:** obiekty-kafelki przeliczają pozycję pikselową na wiersz przez `tile_height` (`int(y // tile_height)`) zamiast `tile_width`, więc obiekty trafiają do właściwej komórki Y; offset warstw, wolne obiekty, warstwy obrazu i współrzędne kolizji nadal używają `tile_height` dla Y i działają z rzeczywistą wysokością mapy.
- **Brak fałszywego ostrzeżenia:** importer nie dodaje już ostrzeżenia „Niekwadratowe kafelki TMX … użyto rozmiaru siatki tile_width px” dla wysokich map. Niedodatnie `tilewidth`/`tileheight`/wymiary mapy nadal podnoszą `ExternalFormatError`.
- **Testy regresyjne (`tests/test_tmx_rectangular_tiles.py`):** mapa TMX 32×48 importowana z CSV i base64 zachowuje wymiary mapy/kafelków, wiersze siatki, offsety X/Y warstw, pozycję obiektu-kafelka, wolne obiekty, kolizje, warstwy obrazu i tileoffset; round-trip eksport → import zachowuje prostokątną geometrię; nieprawidłowe rozmiary kafelków są odrzucane.

## [9.18.0] - 2027-01-02

### Dodano — Wybór zakresu eksportu TMX w projektach wielomapowych (aktywna mapa lub wszystkie mapy)

- **Dialog zakresu eksportu TMX (`ui/dialogs/export_dialog.py`, `ui/main_window.py`):** gdy projekt zawiera więcej niż jedną mapę, `MainWindow.export_tmx_dialog()` otwiera teraz `TmxExportScopeDialog` zamiast po cichu eksportować tylko aktywną mapę. Dialog pokazuje nazwę projektu, liczbę map i opisuje oba zakresy, z przetłumaczonymi tekstami EN/PL dla `Tylko aktywna mapa ('<nazwa>')` i `Wszystkie mapy (osobne pliki .tmx)`. Projekty z jedną mapą zachowują dotychczasowy przepływ zapisu pliku.
- **Jawne ostrzeżenie przy eksporcie tylko aktywnej mapy:** wybór samej aktywnej mapy w projekcie wielomapowym pokazuje ostrzeżenie z nazwą aktywnej mapy i liczbą pozostałych map, które NIE zostaną zapisane do TMX, z przyciskiem potwierdzenia `Eksportuj tylko aktywną mapę` i opcją anulowania.
- **Eksport wszystkich map (`core/project_io.py`):** nowa metoda `ProjectIO.export_maps_tmx(project, asset_manager, output_dir)` zapisuje po jednym pliku `<bezpieczna nazwa mapy>.tmx` dla każdej mapy projektu (te same zasady bezpiecznych nazw co `export_maps_png`: znaki Unicode są zachowywane, nieprawidłowe znaki zastępowane przez `_`, pusta nazwa używa id mapy, duplikaty nazw dostają sufiksy `_2`, `_3`, … dzięki czemu żadna mapa nie jest nadpisywana), tymczasowo przełącza `project.active_map_id` dla każdej mapy i zawsze przywraca pierwotną aktywną mapę w bloku `finally`. `ProjectIO.export_tmx(project, asset_manager, file_path)` zachowuje dotychczasową sygnaturę i eksport aktywnej mapy dla kompatybilności.
- **Atomowy zapis TMX (`core/external_formats.py`):** `TiledTMX.export_project()` zapisuje teraz plik TMX do pliku tymczasowego w katalogu docelowym, wykonuje fsync i atomowo zastępuje plik docelowy, usuwając plik tymczasowy przy błędzie.
- **Testy regresyjne (`tests/test_tmx_multimap_export.py`):** projekt z 3 mapami eksportuje 3 bezpiecznie nazwane pliki `.tmx` ze zgodnymi id map, wymiarami i zawartością kafelków, id aktywnej mapy pozostaje bez zmian, eksport tylko aktywnej mapy zachowuje sygnaturę, duplikaty nazw pozostają unikalne, nieudany eksport przywraca aktywną mapę bez częściowego TMX/plików tymczasowych, opcje dialogu zakresu, przepływ eksportu wszystkich map w MainWindow oraz przepływ ostrzeżenia przy eksporcie aktywnej mapy.

## [9.17.11] - 2027-01-02

### Naprawiono — Eksport TMX: grupy warstw, puste warstwy i kafelki bez GID

- **Grupy warstw w eksporcie TMX (`core/external_formats.py`):** grupy warstw są eksportowane jako elementy `<group>` z zachowaniem hierarchii, id grupy, widoczności, przezroczystości, przesunięć, blokady i właściwości, a warstwy potomne są zagnieżdżane w grupie zamiast być pomijane. `TiledTMX.import_project()` odtwarza zapisane id grup i usuwa wewnętrzne właściwości `tileset_map_maker.*` z właściwości grupy, więc ukryta grupa przetrwa round-trip, a jej dzieci pozostają efektywnie ukryte z poprawną efektywną przezroczystością i przesunięciem.
- **Puste warstwy nie są już gubione:** każda warstwa kafelków (także bez kafelków) jest zapisywana jako `<layer>` z danymi złożonymi z zer oraz nazwą, widocznością, przezroczystością, przesunięciami, blokadą i właściwościami; puste warstwy obiektów/kolizji są zapisywane jako `<objectgroup>` z tymi samymi metadanymi. Ponowny import zachowuje ich nazwy, typy, właściwości i id.
- **Brak mapowania na GID kończy się wyjątkiem zamiast cichego 0:** kafelek, którego `(asset_id, source_x, source_y)` nie ma mapowania GID TMX (niestandardowy sub-rect, nieznany lub brakujący asset), podnosi teraz `ExternalFormatError` z nazwą warstwy i assetu zamiast znikać z wyeksportowanej mapy.
- **Metadane pary `<layer>`/`<objectgroup>` (`core/external_formats.py`):** gdy `<objectgroup>` wskazuje przez `tileset_map_maker.layer_id` już zaimportowaną warstwę (warstwa z kafelkami i obiektami), jego metadane nie nadpisują już wartości `<layer>`.
- **Testy regresyjne (`tests/test_tmx_export_group_visibility.py`):** round-trip ukrytej grupy z efektywną widocznością/przezroczystością/przesunięciem i sprawdzeniem renderowania, metadane pustych warstw kafelków i kolizji, wyjątki dla nieznanego kafelka/assetu z nazwami, oraz brak nadpisywania metadanych warstwy przez sparowany objectgroup.

## [9.17.10] - 2027-01-02

### Naprawiono — Odwracalna edycja właściwości obiektu i wartości z przecinkami

- **Odwracalna komenda (`core/history.py`):** nowa `ObjectPropertyChangeCommand` zapisuje dokładny stan przed/po dla `object_type`, `interaction_label`, `interaction_radius`, `properties` i `property_types` obiektu wskazanego przez id mapy/warstwy/obiektu. Cofnij przywraca poprzednie wartości, Ponów stosuje je ponownie jednym krokiem historii, rewizja warstwy jest podbijana, mapa i projekt oznaczane jako zmodyfikowane, a brakująca mapa/warstwa/obiekt jest obsługiwany bezpiecznie.
- **Zatwierdzanie w panelu Properties (`ui/properties_panel.py`, `ui/main_window.py`):** pola nadal zatwierdzają się na `editingFinished`, ale tylko gdy wartości rzeczywiście się zmieniły względem stanu wczytanego; zatwierdzenie wykonuje komendę i trafia do historii aktywnej mapy (rozwiązywanej per mapa przez `MainWindow.get_map_history`). Brak zmian lub zmiana samego formatowania nie tworzy pustych wpisów historii, panel odświeża pola po edycji, Cofnij/Ponów i zmianach modelu z zewnątrz, a zmiana zaznaczenia lub usunięcie zaznaczonego obiektu w trakcie edycji nie zapisuje do złego obiektu i nie rzuca wyjątków.
- **Kodek właściwości odporny na przecinki (`ui/properties_panel.py`):** wartości są escapowane backslashem dla `,` i `\` przy formatowaniu (`note=Hello\, world:string`), a wpisy dzielone są tylko po nieescapowanych przecinkach rozpoczynających nowy `key=`, przy zachowaniu zgodności ze starym formatem `key=value:type` i zwykłymi przecinkami w wartościach (`note=Hello, world:string`). Puste nazwy są pomijane, nierozpoznany sufiks typu pozostaje częścią wartości zamiast być ucinany, a wartości integer/float/boolean/string przechodzą bez utraty danych.
- **Testy regresyjne (`tests/test_object_properties_undo.py`):** obejmują edycję → Cofnij przywracające dokładne wartości i pola panelu, Ponów stosujące ponownie, brak wpisu historii bez zmian/tylko ze zmianą formatowania, wartości z przecinkiem i stary format, walidację pustych nazw, osobne historie map dla obiektów z różnych map, zmianę/usunięcie zaznaczenia w trakcie edycji oraz podpięcie Cofnij/Ponów w MainWindow z odświeżeniem panelu.

## [9.17.9] - 2027-01-02

### Naprawiono — Mapy z prostokątnymi kafelkami (np. 32×48): nakładki, zaznaczenie, uchwyty obiektów, hit-testy narzędzi i cache chunków

- **Nakładki renderowania (`core/render_engine.py`):** wprowadzono wspólny helper `_tile_dims(project)` (`tile_width`, `tile_height`) używany w podglądach, zaznaczeniu (prostokąt, komórki, region), bounding boxach/uchwytach zaznaczonych obiektów oraz `calculate_content_bounding_box()`. Na niekwadratowych mapach podglądy i zaznaczenie nie rysują już kwadratów `tile_size × tile_size` przesuniętych w górę, więc eksport PNG z `crop_to_content` przycina dokładny obszar treści, a uchwyty obiektów pokrywają się z obiektem.
- **Cache chunków dla prostokątnych kafelków (`core/render_engine.py`, `ui/minimap_widget.py`):** cache chunków działa ponownie dla `tile_width != tile_height`. Klucze chunków zawierają oba wymiary kafelka, geometria chunka to `CHUNK_SIZE * tile_width` × `CHUNK_SIZE * tile_height`, a szybka ścieżka rysowania statycznego, patchowanie brudnych komórek w miejscu, LOD i podgląd minimapy używają prostokątnych współrzędnych. Renderowanie z cache daje piksele identyczne ze ścieżką bez cache i odnotowuje trafienia cache przy powtarzalnym rysowaniu.
- **Narzędzia na prostokątnej siatce (`core/tools/select_tool.py`, `eraser.py`, `object_tool.py`, `eyedropper.py`, `base.py`):** dodano `tile_dims()` i użyto go w przesuwaniu/wklejaniu/podglądzie zaznaczenia (`free_y`), hit-testach obiektów i wielokomórkowych footprintach gumki, przesuwaniu i przyciąganiu obiektów, uchwytach gizmo oraz wyrównywaniu/rozkładaniu, a także w komórkach pipety i cięciu rastrów PNG.
- **Pozostałe ścieżki zależne od Y (`models/map_model.py`, `models/project.py`, `core/project_io.py`, `core/external_formats.py`, `ui/properties_panel.py`, `ui/map_canvas.py`):** zmiana rozmiaru mapy, wyszukiwanie interakcji, walidacja projektu/eksport kolizji, współrzędne obiektów i atlasy pixel-edits w TMX, szacowanie brudnego prostokąta oraz etykieta rozmiaru kafelka w panelu właściwości uwzględniają teraz `tile_height`/`tile_width`.
- **Testy regresyjne (`tests/test_rectangular_tile_grid.py`):** obejmują piksele kafelków 32×48, podglądy, zaznaczenie prostokątne/komórkowe/region, uchwyty obiektów, bounding box treści i przycięty eksport PNG, zgodność pikseli cache/bez cache i trafienia cache, przesuwanie zaznaczenia, gumkę/pipetę/narzędzie obiektów oraz pionowe wyrównywanie.

## [9.17.8] - 2027-01-02

### Naprawiono — Edycje warstw oznaczają projekt jako zmodyfikowany i odświeżają tytuł okna

- **Śledzenie zmian w panelu warstw (`ui/layer_panel.py`, `models/project.py`):** przełączanie widoczności, blokady i auto-tilingu, zmiana nazwy warstwy, opacity lub trybu mieszania, przenoszenie warstwy w górę/w dół, zmiana grupy warstwy oraz zmiana kolejności przez drag&drop oznaczają teraz aktywną mapę i projekt jako zmodyfikowane przez wspólny helper `_mark_dirty()`, dzięki czemu tytuł okna pokazuje `*`, karta mapy pokazuje wskaźnik niezapisanych zmian, a zamknięcie okna pyta o zapis. Mutatory warstw w `Project` (`add_layer`, `add_group`, `remove_layer`, `duplicate_layer`, `duplicate_group`, `move_layer`) również oznaczają projekt jako zmodyfikowany.
- **Komendy historii (`core/history.py`, `ui/layer_panel.py`):** `LayerMoveCommand.execute()/undo()` oznaczają mapę/projekt jako zmodyfikowane (gdy przeniesienie się powiedzie) i przyjmują callback `on_change`, więc drzewo warstw odświeża się po Cofnij/Ponów; `LayerAddCommand` oznacza mapę/projekt jako zmodyfikowane, przy dodawaniu grupy nie wskazuje na nią aktywnej warstwy i obsługuje `on_change`. Dodawanie grupy w panelu warstw przechodzi teraz przez `LayerAddCommand`, więc jest odwracalne i odświeża panel.
- **Testy regresyjne (`tests/test_layer_property_dirty_state.py`):** obejmują widoczność, blokadę, auto-tiling, zmianę nazwy, opacity, blend, przenoszenie w górę/w dół wraz z Cofnij/Ponów, dodawanie grupy z Cofnij/Ponów, zapis→wczytanie `.tmmap`, gwiazdkę `*` w tytule po każdej edycji oraz dialog niezapisanych zmian przy zamykaniu okna.

## [9.17.7] - 2027-01-02

### Naprawiono — Odwracalne zamykanie mapy i wskaźnik niezapisanych zmian per mapa

- **Śledzenie „brudności” per mapa (`ui/main_window.py`, `ui/map_tab_bar.py`, `models/map_model.py`):** `MainWindow` śledzi teraz niezapisaną pracę każdej mapy (zmodyfikowany `MapModel` lub historia cofania tej mapy poza punktem ostatniego zapisu) i przekazuje ją do `MapTabBar.set_dirty_maps()`/`set_map_dirty()`. Nieaktywne (i aktywne) brudne mapy pokazują kropkę `●` w etykiecie karty oraz podpowiedź „niezapisane zmiany”, aktualizowaną na żywo przy edycjach, cofaniu/ponowieniu, przełączaniu map, zmianie nazwy i zapisie; czyste mapy nie mają kropki. Świeże mapy (utworzone domyślnie lub przez `MapModel.from_dict()`) zaczynają jako czyste, bo domyślna warstwa nie jest edycją użytkownika.
- **Odwracalne usuwanie mapy (`core/history.py`, `ui/main_window.py`, `ui/map_tab_bar.py`):** zamknięcie mapy przechodzi teraz przez nową komendę `RemoveMapCommand`, która zapisuje całą `MapModel` (warstwy, kafelki, obiekty, właściwości, identyfikatory), jej pozycję w `project.maps` oraz identyfikator aktywnej mapy. Cofnij przywraca dokładnie tę mapę (kartę, warstwy i kafelki), a Ponów usuwa ją ponownie. Komenda trafia do historii pozostającej aktywnej mapy, więc Ctrl+Z/Ctrl+Y działają naprzemiennie; stara historia mapy jest usuwana przy zamknięciu, a po cofnięciu tworzona jest nowa, izolowana historia, bez wycieków historii per mapa. Limit „min. 1 mapa” jest wymuszany w UI, w komendzie i w `Project.remove_map()`.
- **Potwierdzenie zamknięcia brudnej mapy (`ui/map_tab_bar.py`, `core/localization.py`):** zamknięcie mapy z niezapisanymi zmianami pokazuje osobne ostrzeżenie, że warstwy i kafelki zostaną usunięte z projektu i można je odzyskać tylko przez Cofnij (Ctrl+Z), z domyślnym przyciskiem Nie; czyste mapy zachowują zwykłe potwierdzenie. Po zamknięciu pasek stanu przypomina o Ctrl+Z. Nowe klucze EN/PL: `map.delete_dirty_confirm`, `map.close_dirty_title`, `map.delete_command`, `map.closed_undo_hint`, `map.tab_unsaved`.
- **Testy regresyjne (`tests/test_map_close_dirty_undo.py`):** dynamiczne kropki dirty (edycja, przełączenie, zapis, cofnięcie do punktu zapisu, podpowiedź), dialogi brudny/czysty/polski, undo przywracające warstwy i kafelki na pierwotnej pozycji, redo ponownie usuwające mapę, blokada zamknięcia ostatniej mapy, awaryjna ścieżka samodzielnego `MapTabBar` oraz brak wycieków historii map.

## [9.17.6] - 2027-01-02

### Naprawiono — Uszkodzone obrazy są odrzucane przy imporcie, a zasoby ładują się bez `embedded_resource`

- **Walidacja importu (`models/asset.py`, `core/asset_manager.py`):** `Asset.analyze_file_path()` weryfikuje i dekoduje obraz przez PIL, a przy błędzie zwraca wyzerowane metadane z polem `error` zamiast wymyślonych wymiarów `32×32 RGBA`. `AssetManager.import_single_file()` waliduje plik przed utworzeniem wpisu i zwraca `(None, False, "Nieprawidłowy/uszkodzony obraz: ...")` bez dodawania do `assets`, `hash_to_id` ani drzewa kategorii, więc plik tekstowy z rozszerzeniem `.png` i ucięty obraz nigdy nie trafiają do biblioteki.
- **Bezpieczny odczyt osadzonych zasobów (`core/asset_manager.py`, `models/asset.py`):** `get_pixmap()`, `get_image()`, `read_asset_bytes()`, `has_asset_source()` oraz `Asset.to_dict()` czytają `embedded_resource` przez `getattr(asset, "embedded_resource", None)`, co eliminuje `AttributeError` dla starych/picklowanych obiektów i `Asset.__new__`, zachowując ładowanie z dysku i kontenera.
- **Komunikat dla użytkownika (`ui/tileset_palette_widget.py`, `ui/main_window.py`, `core/localization.py`):** Import uszkodzonego pliku pokazuje teraz zlokalizowane ostrzeżenie w dialogu importu/upuszczaniu do biblioteki oraz zlokalizowany komunikat na pasku stanu po upuszczeniu na okno główne; poprawne pliki importują się bez zmian. Brakujące pliki nadal pozostają w bibliotece jako `missing`.
- **Testy regresyjne (`tests/test_corrupt_image_import.py`):** Obejmują odrzucenie pliku tekstowego jako `.png` i uciętego PNG przy pustej bibliotece, brak wymyślanych wymiarów, assety bez `embedded_resource`, import poprawnych PNG/JPG/WEBP, raportowanie błędów przy imporcie wielu plików/folderu oraz zachowanie braku pliku.

## [9.17.5] - 2027-01-02

### Naprawiono — Niezapisane zmiany są potwierdzane przed zastąpieniem projektu przez drag&drop i Import Map
- **Centralna ochrona niezapisanych zmian (`ui/main_window.py`):** `MainWindow.open_project()` przyjmuje teraz `confirm_unsaved: bool = True` i pyta Zapisz / Odrzuć / Anuluj, gdy bieżący projekt jest zmodyfikowany, a jawna ścieżka `.tmmap` lub `.tmx` ma go zastąpić. Pytanie pojawia się po wybraniu pliku i przed odzyskiwaniem autozapisu, importem TMX lub wczytaniem projektu; `open_last_session()` przekazuje `confirm_unsaved=False` po swoim dotychczasowym pytaniu, więc pyta dokładnie raz.
- **Drag&drop i Import Map (`ui/main_window.py`):** Upuszczenie plików `.tmmap` oraz wybór `.tmmap`/`.tmx` w Import Map korzystają z tego samego potwierdzenia. Upuszczenie wielu plików pyta raz o pierwszy plik projektu, pomija pozostałe pliki projektów po Anuluj i nadal importuje upuszczone obrazy do biblioteki, pozostawiając bieżący projekt, jego dane i `file_path` bez zmian. Zapisz zapisuje bieżący projekt przed otwarciem; Odrzuć otwiera bez zapisu; Anuluj nie wykonuje wczytania ani zmiany stanu.
- **Testy regresyjne (`tests/test_unsaved_prompt_paths.py`):** Obejmują drag&drop `.tmmap` z Anuluj/Zapisz/Odrzuć/Tak, Import Map `.tmx`/`.tmmap` z Anuluj i zapisem przed importem, pojedyncze pytanie przy Otwórz ostatnią sesję, `confirm_unsaved=False` oraz upuszczanie wielu plików łączące projekty z obrazami.

## [9.17.4] - 2027-01-02

### Naprawiono — Nieudane wczytanie projektu nie psuje już biblioteki zasobów otwartego projektu
- **Transakcyjne wczytywanie projektu (`core/project_io.py`):** `ProjectIO.load_project()` działa teraz dwufazowo. Kontener/manifest jest parsowany i walidowany, zasoby są przygotowywane w tymczasowym `AssetManager` (z własnym providerem osadzonych zasobów), autotile w tymczasowym `AutoTileEngine`, a `Project` jest budowany zanim jakikolwiek żywy stan zostanie zmieniony. Dopiero po powodzeniu wszystkich kroków przygotowana biblioteka jest podmieniana w miejscu w żywych `asset_manager`/`autotile_engine`, a metadane folderów stempli są scalane z `stamp_manager`.
- **Izolacja błędów:** Gdy manifest `.tmmap` jest uszkodzony, niepełny lub ma nieprawidłowe typy pól (np. `project.maps[0].layers` jest tekstem), `load_project()` zwraca `None` z diagnostyką w `ProjectIO.get_last_error()`, a bieżący projekt zachowuje wcześniejszy provider osadzonych zasobów, assety, autotile, stemple oraz działające `read_asset_bytes()`/`get_pixmap()`. Błędne pliki legacy JSON działają tak samo i nie czyszczą już żywego providera.
- **Podmiana stanu w miejscu (`core/asset_manager.py`, `core/autotile_engine.py`):** Nowe metody `replace_state_from()` przyjmują przygotowany stan, zachowując tożsamość żywych obiektów, połączenia sygnałów, limit cache i powiązanie `AutoTileEngine.asset_manager`, więc widżety powiązane z menedżerami działają po udanym otwarciu.
- **Testy regresyjne (`tests/test_project_io_transactional.py`):** Obejmują uszkodzony `.tmmap` (zły typ `layers`), brak sekcji `project`, uszkodzony legacy JSON oraz udane wczytanie po usunięciu zewnętrznego tilesetu: nieudane otwarcia zachowują tożsamość/ścieżkę providera, assety, bajty, pixmapy, autotile i foldery stempli, a udane zastępują stary stan i przywracają assety, autotile, stemple projektu i metadane folderów.

## [9.17.3] - 2027-01-02

### Naprawiono — Odtwarzanie po awarii faktycznie proponuje i przywraca niezapisany autozapis
- **Odczyt przy starcie i otwarciu projektu (`ui/main_window.py`):** `MainWindow` sprawdza teraz `AutosaveManager.check_recovery_available()` przy starcie aplikacji (po budowie UI, z pominięciem `--smoke-test`/unittest) oraz w `open_project(path)`. Gdy istnieje nowszy plik `.autosave`, zlokalizowany dialog pokazuje czas snapshotu i oferuje **Otwórz odzyskany projekt** / **Odrzuć** / **Zachowaj plik**.
- **Odzyskanie przywraca pełny stan:** Wybór odzyskania wczytuje snapshot przez `ProjectIO.load_project(...)`, utrzymuje czytelność osadzonych zasobów, ustawia `is_modified=True`, celuje w oryginalny plik `.tmmap` (kolejny zapis nadpisuje właściwy plik projektu) i odświeża mapy, warstwy, zakładki, właściwości, minimapę, tilesety oraz kanwę przez wspólny helper `_apply_opened_project()`.
- **Odrzucenie / zachowanie / nieaktualny autozapis:** Odrzucenie usuwa autozapis bez ruszania pliku projektu, Zachowanie zostawia snapshot na dysku i otwiera oryginalny projekt, a dialog nie pokazuje się, gdy autozapis brakuje lub jest starszy/równy plikowi projektu. Startup odnajduje także osierocone snapshoty niezapisanych projektów w `<config_dir>/autosaves`.
- **i18n:** Nowe klucze `dialog.autosave_recovery.*` oraz `notify.autosave_recovered` w EN i PL.
- **Testy regresyjne (`tests/test_crash_recovery.py`):** Obejmują odzyskanie map, warstw, osadzonych zasobów i `is_modified` przy starcie oraz w `open_project`, nadpisanie oryginalnego projektu przy zapisie z czyszczeniem autozapisu, ścieżki odrzucenia/zachowania, brak dialogu dla brakującego/starszego/równego snapshotu, snapshoty niezapisanych projektów oraz teksty dialogu EN/PL.

## [9.17.2] - 2027-01-02

### Naprawiono — Autozapis nie zmienia już otwartego projektu ani nie psuje osadzonych zasobów
- **Zapis snapshotu bez wiązania stanu (`core/project_io.py`):** `ProjectIO.save_project()` ma nowy parametr `bind_live_state: bool = True`. Przy `bind_live_state=False` kontener przenośny jest zapisywany atomowo jako snapshot bez zmiany aktywnego providera zasobów `AssetManager`, `project.file_path`, `project.is_modified` ani metadanych `embedded_resource` poszczególnych zasobów.
- **Izolacja autozapisu (`core/autosave_manager.py`):** `AutosaveManager.perform_autosave()` zapisuje przez `bind_live_state=False`, zamiast przełączać aktywny provider zasobów na plik `<projekt>.autosave`. Po późniejszym normalnym zapisie `cleanup_autosave()` usuwa plik snapshotu, a osadzone tilesety pozostają czytelne z właściwego kontenera projektu (`read_asset_bytes()`/`get_pixmap()` nadal działają). Throttling, atomowość zapisu i sygnał `autosaved(path)` są zachowane.
- **Unikalne ścieżki autozapisu per projekt (`core/autosave_manager.py`):** Zapisane projekty nadal używają `<plik>.tmmap.autosave`; niezapisane projekty używają teraz `<katalog_konfiguracji>/autosaves/<project.id>.tmmap.autosave` zamiast jednego wspólnego pliku `tileset_map_maker_backup.tmmap.autosave` w katalogu tymczasowym systemu, więc wiele niezapisanych projektów/okien nie nadpisuje się nawzajem. `cleanup_autosave()` usuwa również pozostały snapshot niezapisanego projektu po pierwszym normalnym zapisie (Save As).
- **Testy regresyjne (`tests/test_autosave_isolation.py`):** Obejmują czytelność osadzonych zasobów po autozapisie i cleanupie, niezmieniony provider/`file_path`/`is_modified`/bajty pliku projektu, różne ścieżki autozapisu dwóch niezapisanych projektów, zawartość snapshotu oraz czyszczenie snapshotu sprzed pierwszego zapisu.

## [9.17.1] - 2027-01-02

### Naprawiono — Usuwanie grup warstw i Undo/Redo nie gubi już potomnych warstw
- **Rekurencyjne usuwanie grup (`models/map_model.py`):** `MapModel.remove_layer()` usuwa teraz grupę wraz z całym poddrzewem na dowolnej głębokości przez `collect_group_subtree()` (grupy, warstwy potomne, zagnieżdżone podgrupy i ich wnuki), a nie tylko bezpośrednie dzieci. Żadna pozostała warstwa nie zachowuje `group_id` wskazującego usuniętą grupę; gdy usunięta zostaje aktywna lub izolowana warstwa z poddrzewa, wybierana jest poprawna warstwa zastępcza, a izolacja jest czyszczona.
- **Atomowy snapshot poddrzewa w Undo/Redo (`core/history.py`):** `LayerRemoveCommand` zapisuje wszystkie warstwy usuwanego poddrzewa (pozycję na liście, `id`, `group_id`, kolejność, kafelki, obiekty, kolizje, animacje, edycje pikseli, właściwości, widoczność, blokadę, krycie i tryb mieszania) oraz aktywną warstwę przed i po operacji. Execute usuwa całe poddrzewo, Undo przywraca je jako jeden krok historii z dokładną oryginalną kolejnością i aktywną warstwą, a Redo usuwa je ponownie. Gdy usunięcie opróżnia mapę i reguła minimum jednej warstwy tworzy warstwę zastępczą, Undo usuwa tę warstwę przed przywróceniem oryginalnego poddrzewa.
- **Przepływ w panelu warstw (`ui/layer_panel.py`):** Usuwanie grupy zachowuje dotychczasowe okno potwierdzenia, a odświeżanie idzie teraz przez callback komendy, więc drzewo warstw aktualizuje się automatycznie po Undo i Redo, łącznie z zagnieżdżonymi grupami i licznikami warstw.
- **Testy regresyjne (`tests/test_layer_group_delete_undo.py`):** Obejmują rekurencyjne usuwanie bez osieroconych wpisów, puste grupy, zagnieżdżone podgrupy z kafelkami/obiektami/kolizjami i właściwościami warstw, przywrócenie dokładnej kolejności i aktywnej warstwy po Undo, ponowne usunięcie po Redo, grupę będącą jedyną warstwą główną z potomkami (obsługa warstwy zastępczej po opróżnieniu mapy), usuwanie pojedynczej warstwy oraz ścieżkę potwierdzenia/anulowania/Undo z odświeżeniem drzewa w `LayerPanel`.

## [9.17.0] - 2027-01-01

### Dodano — Duplikowanie/kopiowanie grup warstw oraz „Utwórz stempel z grupy”
- **Głębokie duplikowanie grup (`models/layer_group.py`, `ui/layer_panel.py`, `core/history.py`):** **Duplikuj grupę** (`Ctrl+D`, przycisk duplikowania na pasku panelu, menu kontekstowe warstwy, menu Warstwa) kopiuje zaznaczoną grupę wraz ze wszystkimi zagnieżdżonymi podgrupami, warstwami, kafelkami, obiektami, kolizjami, animacjami, lokalnymi edycjami pikseli i właściwościami. Każda skopiowana grupa i warstwa otrzymuje nowe unikalne ID, grupy animacji są przemapowywane, a hierarchia/kolejność/widoczność/blokada/krycie/tryb mieszania/auto-tiling są zachowane; nazwa głównej grupy otrzymuje zlokalizowany sufiks ` (Copy)` / ` (Kopia)`. Cała operacja jest pojedynczym krokiem `LayerSubtreeAddCommand` z pełnym Undo/Redo.
- **Kopiuj grupę → Wklej grupę (`Ctrl+C` / `Ctrl+V`, menu kontekstowe, menu Warstwa):** Kopiuje poddrzewo grupy do schowka panelu i wkleja je jako dziecko zaznaczonej grupy, obok zaznaczonej warstwy lub na najwyższym poziomie (menu kontekstowe pustego obszaru drzewa / menu Warstwa). Działa na innych otwartych mapach w projekcie, gdy rozmiar kafelków jest zgodny i zasoby są dostępne; niezgodny rozmiar kafelków lub brakujące tilesety są odrzucane z zlokalizowanym ostrzeżeniem.
- **Utwórz stempel z grupy… (`core/layer_group_stamp.py`, `ui/dialogs/stamp_dialogs.py`, `main_window.py`):** Nowa akcja w menu kontekstowym i menu Warstwa otwiera dialog z nazwą stempla (domyślnie nazwa grupy), folderem docelowym biblioteki Stamps, zakresem biblioteki (Globalny/Projekt), obszarem zapisu (domyślnie przycięcie do zawartości / tight bounds albo cała mapa), opcjami uwzględnienia ukrytych warstw i zachowania pustych warstw (domyślnie ukryte warstwy są pomijane) oraz trybem zapisu (wielowarstwowy z zachowaniem struktury warstw lub spłaszczony). Dialog pokazuje na żywo złożony podgląd ze wszystkich widocznych warstw.
- **Rozszerzenie formatu stempla wielowarstwowego wstecznie kompatybilne (`models/stamp.py`, `core/stamp_manager.py`, `core/tools/select_tool.py`):** `StampLayerData` otrzymuje opcjonalne pola `visible`, `blend_mode` i `group_path` zapisywane w JSON v2 i `.tmmap`, a stare jednowarstwowe stemple ładują się bez zmian. Zagnieżdżone ścieżki grup są odtwarzane jako prawdziwe grupy warstw przy stawianiu z opcją „utwórz warstwę”, nowe warstwy zachowują krycie/tryb mieszania/widoczność, ukryte warstwy stempla są pomijane w miniaturach i podglądzie, a animacje i edycje pikseli są kopiowane. Stawianie nadal jest jednym krokiem Undo/Redo.
- **Trwałość i i18n:** Globalny JSON stempli, stemple projektu w `.tmmap`, foldery i ręczna kolejność Stamps współpracują z istniejącym systemem z v9.15.x; wszystkie nowe teksty UI mają tłumaczenia EN/PL.
- **Testy (`tests/test_layer_group_stamp_features.py`):** Obejmują duplikowanie zagnieżdżonej grupy (unikalne ID, izolacja głębokiej kopii, zachowane metadane, Undo/Redo jako jeden krok), kopiowanie/wklejanie między mapami i walidację zgodności, tight bounds/całą mapę, opcje ukrytych/pustych warstw, tryb spłaszczony, kompozycję miniatury, opcje/podgląd dialogu, stawianie stempla z hierarchią grup/kryciem/animacjami i Undo/Redo oraz zapis/odczyt skopiowanych grup i stempli projektu/globalnych w `.tmmap` i JSON.

## [9.16.1] - 2026-12-31

### Naprawiono — Czytelniejsza ikona „Przywróć domyślny układ paneli”
- **Nowa ikona wektorowa (`icons/outline/layout-reset.svg`):** Zastąpiono nieczytelny, zniekształcony symbol przypominający `R` czystą ikoną konturową SVG 24×24 w stylu Tabler: uproszczoną ramką układu paneli (pasek górny i podział na panel boczny) z wyraźną okrągłą strzałką resetu/cofania obracającą się przeciwnie do ruchu wskazówek zegara w prawym dolnym panelu. Ikona używa wyłącznie `currentColor`, więc jest kolorowana przez centralny `IconFactory` (stany normalny, hover/active i wyłączony w ciemnym i jasnym motywie). Wspólny klucz `reset_ui` jest używany przez przycisk resetowania na głównym pasku narzędzi, Widok → Układ → Przywróć domyślny układ oraz Przestrzeń robocza → Przywróć domyślną przestrzeń roboczą.

## [9.16.0] - 2026-12-31

### Dodano — Ręczne sortowanie metodą przeciągania w Tileset Library, Stamps i Paths
- **Nowy tryb sortowania Custom (kolejność ręczna) (`tileset_palette_widget.py`, `stamps_panel.py`, `paths_panel.py`, `localization.py`):** Kontrolka Sort we wszystkich trzech bibliotekach zawiera teraz `Sort: Custom (Manual Order)` / `Sortuj: Ręcznie (kolejność ręczna)`. Przeciągnięcie elementu lub folderu pomiędzy dwa elementy automatycznie przełącza panel na ten tryb, zamiast po cichu ignorować upuszczenie, a wybrany tryb sortowania jest zapamiętywany między sesjami obok dotychczasowych sortowań automatycznych (nazwa, rozmiar kafelka, ostatnie, data utworzenia, źródło, tryb generowania, rozmiar/warstwy stempla).
- **Zmiana kolejności w drzewie/liście i siatce (`drag_drop_helpers.py`, `grid_folder_view.py`, `core/manual_order.py`):** Wspólne helpery przenoszą pojedyncze i wielokrotnie zaznaczone elementy przed/po celu, zachowując ich względną kolejność. Widoki drzewa/listy rozróżniają upuszczenie **do środka folderu** (dotychczasowe podświetlenie całego wiersza akcentem motywu) od upuszczenia **pomiędzy elementami** (cienka linia wstawienia w kolorze akcentu z centralnego `ThemeManager`); widoki siatki używają analogicznego akcentowego wskaźnika, a kafelki folderów zachowują środkową strefę upuszczania do folderu. Multi-selekcja, zabezpieczenia przed upuszczeniem folderu do siebie/podfolderu oraz dotychczasowe przenoszenie do folderów działają bez zmian.
- **Trwałość ręcznej kolejności per folder:**
  - **Tileset Library:** Kolejność elementów jest zapisywana w `asset_ids` węzła kategorii, a folderów w nowej liście `child_order`, serializowanej zarówno w konfiguracji biblioteki aplikacji, jak i w `category_tree` pliku `.tmmap`; nowe elementy/foldery trafiają na koniec, a usunięte są bezpiecznie pomijane.
  - **Stamps:** `StampPreset` otrzymuje zapisywane `sort_order` w globalnym JSON stempli, stemplach projektu i `.tmmap`; `StampManager` przechowuje `folder_order` per rodzic w globalnym JSON oraz metadanych stempli projektu w `.tmmap`, dodając nowe/przenoszone stemple i foldery na koniec i usuwając nieaktualne wpisy.
  - **Paths:** `RPGAutotile.sort_order` jest nadawane per folder i odtwarzane z konfiguracji autotile / `.tmmap`; kolejność folderów per rodzic jest zapisywana w ustawieniach aplikacji i przemapowywana przy zmianie nazwy/przenoszeniu folderu. Nowe/przenoszone ścieżki trafiają na koniec, a zarchiwizowane/usunięte nie psują zapisanej kolejności.
- **Skupione testy regresyjne (`tests/test_manual_order_drag_drop.py`):** Obejmują zmianę kolejności w root i podfolderach (pojedynczo i z multi-selekcją), zmianę kolejności folderów w drzewie i siatce, automatyczne przełączenie na tryb Custom, wskaźniki wstawienia w kolorze akcentu zweryfikowane offscreen z własnym akcentem, trwałość po zapisie/odczycie konfiguracji/JSON/`.tmmap` i restarcie, zmiany filtrów/widoków, bezpieczne dodawanie nowych/usuwanie istniejących elementów oraz nienaruszone sortowania automatyczne.

## [9.15.2] - 2026-12-31

### Naprawiono — Czytelne ikony zaznaczonych/przełączalnych pozycji w menu Widok i pozostałych menu
- **Przyczyna (`icons.py`, `theme_manager.py`):** Qt rysuje zaznaczone pozycje menu za pomocą `QIcon::State::On` na zwykłym tle menu, a `IconFactory` używał dla tego stanu palety `icon_active`. `icon_active` jest przeznaczone dla kontrolek wypełnionych akcentem (zaznaczone przyciski paska narzędzi, podświetlone wiersze menu), więc może być ciemne na ciemnym tle: motyw `high_contrast` używa `#000000` na tle menu `#0b0b0b`, a jasny własny akcent (np. `#9be36a` w Modern Dark) przełącza `icon_active` na czerń, przez co **Siatka** (`Ctrl+G`) i **Podgląd animacji** zlewają się z ciemnym menu; **Studio Light** rysował zaznaczone ikony na biało na białym z tego samego powodu.
- **Centralny wariant ikon bezpieczny dla menu (`icons.py`):** Dodano `IconFactory.get_menu_icon()` / `IconFactory.menu_icon_from()` (oraz `get_icon(..., for_menu=True)`) zachowujące dla stanu `State::On` normalny kolor ikony dopasowany do motywu i powierzchni menu, a nadal używające `icon_active` dla podświetlonych (`Active`/`Selected`) wierszy menu. Menu **Widok** używa teraz wariantu bezpiecznego dla menu dla **Siatki** (przycisk paska narzędzi zachowuje ikonę czytelną na akcencie dzięki zsynchronizowanemu `act_grid_menu`), **Podglądu animacji**, **HUD**, **Monitora wydajności (HUD)** oraz akcji edycji paska narzędzi; menu widoczności **Panelów dokowalnych** / **Paska narzędzi** i menu wysuwane paska kontekstowego również korzystają z tego wariantu dla swoich przełączalnych pozycji.
- **Odświeżanie ikon przy zmianie akcentu na żywo (`styles.py`):** Aktualizacje samego akcentu odświeżają teraz ikony widżetów/akcji, gdy zmienia się sygnatura palety ikon, więc kolory wyliczane z kontrastu (`icon_active`, `icon_active_secondary`) zmieniają się natychmiast przy zmianie motywu/akcentu na żywo, zamiast pozostawać nieaktualne.
- **Czystsza etykieta (`localization.py`):** Ujednolicono pozycję menu Widok do `Customize Toolbars (Drag Drop)...` / `Personalizuj paski narzędzi (Drag Drop)...` (oraz `toolbar.edit_mode_start`) i map tekstów legacy, usuwając artefakt mnemoniczny `Drag _Drop`.
- **Testy (`tests/test_menu_toggle_icon_contrast.py`):** Sprawdzają kontrast zaznaczonych ikon menu względem tła menu we wszystkich czterech wbudowanych motywach i własnych akcentach, kontrast podświetlonych wierszy na akcencie, zachowanie kontrastu ikony Siatki na pasku narzędzi, synchronizację stanu menu/paska narzędzi Siatki oraz brak podkreślenia mnemonicznego w etykiecie menu.

## [9.15.1] - 2026-12-31

### Naprawiono — Foldery pozostają widoczne i używalne w widoku siatki w Tileset Library, Paths i Stamps
- **Przyczyna (`tileset_palette_widget.py`, `paths_panel.py`, `stamps_panel.py`):** Widok siatki korzystał z osobnego płaskiego `QListWidget` wypełnianego wyłącznie przefiltrowaną listą elementów (`_sorted_filtered_tilesets()` / `_rebuild_grid()` / `query_stamps()`), więc węzły folderów nigdy nie trafiały jako kafelki; obsługa kliknięcia/podwójnego kliknięcia w siatce znała tylko wiersze assets/ścieżek/stampów, bez wejścia do folderu i powrotu wyżej. Panel Stamps również nie pokazywał kafelków folderów w siatce, mimo że drzewo folderów pozostawało nad nią.
- **Wspólna nawigacja folderów w siatce (`ui/grid_folder_view.py`):** Dodano wspólne `FolderGridList`, `GridBreadcrumb` i helpery kafelków folderów. Siatki renderują teraz wyraźne kafelki folderów w kolorze akcentu motywu z ikoną folderu, nazwą i rekurencyjnym licznikiem elementów (z poprawną liczbą pojedynczą/liczbą mnogą), kafelek `..` rodzica oraz klikalny breadcrumb `All/root › …` do powrotu w hierarchii.
- **Siatka Tileset Library:** Nawigacja w siatce pamięta bieżący folder (`_grid_folder`), pokazuje bezpośrednie podfoldery i elementy bieżącego folderu, obsługuje rekurencyjne wyszukiwanie/filtry ulubionych/ostatnich w zwiniętych i zagnieżdżonych folderach (płaskie wyniki podczas filtrowania), zachowuje zaznaczenie i rozwija odpowiednią ścieżkę drzewa po powrocie do listy/kompakta, a sortowanie i rozmiar miniatur nadal działają.
- **Siatka Paths:** Foldery i zagnieżdżone podfoldery pojawiają się jako kafelki z licznikami; podwójne kliknięcie wchodzi do folderu, `..`/breadcrumb wraca wyżej, wyszukiwanie/filtrowanie działa rekurencyjnie we wszystkich folderach, aktywne zaznaczenie ścieżki i rozwinięcia są zachowane przy zmianie widoku, a przenoszenie/zmiana nazwy folderu mapuje ścieżkę aktywnego folderu siatki.
- **Siatka Stamps:** Foldery najwyższego poziomu i podfoldery są pokazywane jako kafelki nad elementami bieżącego folderu („Wszystkie foldery” nadal pokazuje wszystkie stemple obok kafelków folderów), podwójne kliknięcie wchodzi do podfolderu, `..` wraca do rodzica/Wszystkich folderów, breadcrumb podąża za filtrem folderu, wyszukiwanie/ulubione/ostatnie filtrują przez zagnieżdżone foldery, a filtr folderu i zaznaczenie stempla przetrwają przełączanie Siatka ↔ Lista ↔ Kompakt.
- **Przeciąganie i upuszczanie do folderów w siatce:** Kafelki folderów we wszystkich trzech siatkach są celami upuszczenia podświetlanymi akcentem (`FolderGridList`), przyjmują dotychczasowe payloady MIME elementów/folderów paneli, blokują przeniesienie folderu do samego siebie lub podfolderu i zapisują zmiany przez istniejące ścieżki przenoszenia bibliotek. Elementy z siatki można też przeciągać z poprawnym podglądem i licznikiem wielu elementów.
- **Rozmiary i etykiety siatki (`grid_folder_view.py`):** Spójne dwuwierszowe metryki siatki ikon zapewniają czytelne liczniki folderów i długie nazwy bez ucinania, a ikony folderów i rodzica korzystają z aktywnego koloru akcentu motywu.
- **Testy (`tests/test_grid_folder_navigation.py`):** Dodano skupione testy regresyjne widoczności/nawigacji zagnieżdżonych folderów, przechodzenia `..`/breadcrumb, rekurencyjnego wyszukiwania i filtrów, upuszczania na kafelki folderów z podświetleniem akcentu, przenoszenia zaznaczenia i rozwinięć między widokami oraz nawigacji folderów Stamps na danych syntetycznych; zweryfikowano offscreen render wszystkich trzech paneli w widoku siatki z folderami i elementami.

## [9.15.0] - 2026-12-31

### Dodano — Przeprojektowany Generator terenu z mapowaniem zasobów z jednego arkusza, rozsiewaniem natury i podziałem na warstwy
- **Mapowanie zasobów z jednego tilesetu (`models/terrain.py`, `ui/dialogs/terrain_generator_dialog.py`):** Zastąpiono dropdowny „cały tileset / autotile” systemem ważonych zasobów. Każda kategoria (Trawa, Ziemia, Piasek, Woda, Jezioro, Góry, Rzeka, Droga, Mostek, Drzewa, Krzewy, Skały, Dekoracje) może korzystać z wielu kafelków lub prostokątnego zaznaczenia wielokafelkowego z **dowolnego załadowanego tilesetu** (z edytowalnymi wagami prawdopodobieństwa), istniejących **ścieżek/autotile** (rzeki, jeziora, drogi, brzegi wody), istniejących **Stamps** (drzewa, krzewy, skały, obiekty wielokafelkowe) albo zostać pusta, co pomija kategorię. Wbudowany selektor pokazuje pełną siatkę tilesetu (kliknięcie przełącza kafelek, przeciągnięcie zaznacza prostokąt, opcjonalny tryb „dodaj jako jeden obiekt wielokafelkowy”) oraz zakładki Paths i Stamps z miniaturami i wspólną tabelą ważonych zasobów. Jeden arkusz może teraz dostarczać trawę, wodę, góry, drzewa i dekoracje bez cięcia go na osobne pliki.
- **Bogatsze generowanie terenu i natury (`models/terrain.py`):** Dodano podział na płytką i głęboką wodę (woda vs. jezioro), plaże wokół wody, polany ziemi, regulowaną krętość rzek i dróg, rzeki/drogi łączące się z krawędziami mapy oraz mostki tam, gdzie droga przecina rzekę (`TerrainType.BRIDGE`, mapowany przez kategorię Mostek lub awaryjnie przez Drogę). Dodano deterministyczny wybór ważonych wariantów na komórkę, więc ten sam seed zawsze daje te same kafelki i obiekty.
- **Rozsiewanie obiektów (`TerrainObject`, `TerrainGenerator._scatter_objects`):** Osobne kategorie Drzewa, Krzewy, Skały i Dekoracje z kontrolą gęstości, minimalnego odstępu, klastrowania, preferencji lasu/trawy, unikaniem wody/dróg/gór, sprawdzaniem zajętości oraz bezpiecznym kotwiczeniem wielokafelkowych Stampów/kafelków i ważonym wyborem wariantów.
- **Podział na warstwy i Undo/Redo (`core/terrain_generator.py`):** Podłoże, woda/drogi i obiekty mogą trafiać na aktywną warstwę, dowolną istniejącą warstwę lub nową osobną warstwę (obiekty nie nadpisują trawy pod pniem drzewa). `TerrainApplyCommand` stosuje wsadowe zmiany kafelków na warstwy, tworzy/usuwa nowe warstwy, przelicza autotile i współpracuje z Undo/Redo oraz `Restore Previous`; stare konfiguracje `tile_mappings`/`ruleset_ids` i zapisane presety pozostają kompatybilne.
- **Przeprojektowany interfejs dwukolumnowy (`ui/dialogs/terrain_generator_dialog.py`):** Przewijany lewy panel z pięcioma zakładkami (Teren, Rzeki i drogi, Obiekty i natura, Mapowanie, Warstwy), zapis/usuwanie presetów, losowanie seeda i kompaktowe kontrolki; duży prawy podgląd z zoomem kółkiem myszy i przesuwaniem przeciąganiem, Dopasuj, trybami Schematyczny (biomy) vs. Rzeczywisty (kafelki i obiekty), przełącznikami widoczności grup (Podłoże / Woda i drogi / Obiekty), siatką i czytelną plakietką zoomu. Stopka zawiera `Generuj podgląd`, `Losuj seed`, `Przywróć poprzedni`, `Zastosuj na aktywnej warstwie` i `Zamknij`. Wszystkie kolory pochodzą z tokenów motywu, w tym przycisk głównej akcji w kolorze akcentu; dodano pełne tłumaczenia EN/PL wszystkich nowych etykiet, zakładek, tooltipów i tekstów selektora.
- **Testy (`tests/test_terrain_generator_v2.py`):** Obejmują mapowanie ważonych kafelków z jednego arkusza, rozsiewanie drzew/stampów i odstępy, deterministyczność, podział na warstwy z nowymi warstwami i Undo/Redo, kompatybilność starych presetów/konfiguracji, reguły plaż/płytkiej wody/mostków, przebieg okna i selektora offscreen oraz renderowanie własnego akcentu.

## [9.14.1] - 2026-12-31

### Naprawiono — Automatyczne rozpoznawanie VX 2×3 i czyste etykiety przycisków
- **Tryb Automatic wybiera natywny `RPG Maker layout` dla bloków VX/Ace 2×3 (`prebuilt_analyzer.py`, `path_generator_dialog.py`):** `Generation mode: Automatic` nie wybiera już `Texture synthesis` dla natywnych bloków 2×3, takich jak `XP_to_Ace_A1` `(0,0)`. Dodano opartą na treści walidację `_is_vx_ace_2x3_layout()`, sprawdzającą stałą semantykę kwadrantów `SUBTILES_VX_ACE` (kontrast krawędzi zewnętrznych z każdej strony, sygnaturę kierunkową `edge_h`/`edge_v`, ciągłość szwów po normalizacji, symetrię lustrzaną/obrotową kwadrantów oraz wspólne wnętrze w każdym kwadrancie) — niezależnie od kolorów materiału i nazw plików. `detect_prebuilt_layout_organization()` zwraca teraz `rpg_vx_2x3` z 47 wariantami, a okno pokazuje `Source: RPG Maker layout` i przekazuje dokładny natywny wycinek 2×3. Zwykłe/nieregularne obszary 2×3 nadal korzystają z `Texture synthesis`, a ręczny tryb `2×3 RPG Maker VX layout from sheet` zachowuje natywną ścieżkę oznaczonego wycinka.
- **Usunięto artefakty mnemoniczne Qt z etykiet (`localization.py`):** Znak `&` w środku etykiet przycisków, akcji, zakładek, checkboxów i grup jest interpretowany przez Qt jako skrót klawiszowy: `&` znika, a następująca po nim spacja zostaje podkreślona, co wygląda jak `Save _Paint`, `Restart _Update` lub `Drag _Drop`. Zastąpiono te napisy czystym brzmieniem w tłumaczeniach EN/PL i mapach tekstów legacy (`Save Paint`, `Save and Apply`, `Download and Install`, `Restart and Update`, `Restart and Install`, `Create and Paint`, `Apply and Reload`, `Drag/Drop` i podobne).
- **Dolny pasek rezerwuje miejsce na uchwyt zmiany rozmiaru (`path_generator_dialog.py`):** Dolny pasek `PathGeneratorDialog` dodaje szerokość `QSizeGrip` do prawego marginesu, dzięki czemu uchwyt nie nakłada się już i nie ucina prawego dolnego rogu zielonego przycisku `Save Paint`; kolor akcentu nadal pochodzi z centralnych tokenów menedżera motywów.
- **Testy regresyjne (`tests/test_vx_2x3_automatic_mode_and_labels.py`):** Obejmują rozpoznawanie bloków, wybór źródła/podsumowanie/dokładność wycinka w trybie Automatic, powrót do `Texture synthesis` dla zwykłych arkuszy, tryb ręczny VX, czystość etykiet EN/PL oraz odstęp od uchwytu zmiany rozmiaru.

## [9.14.0] - 2026-12-31

### Dodano — Ujednolicone, zależne od motywu przeciąganie i upuszczanie do folderów w panelach Tilesets, Stamps i Paths
- **Trafne podświetlanie celu upuszczenia (`drag_drop_helpers.py`, `tileset_palette_widget.py`, `stamps_panel.py`, `paths_panel.py`):** Przeciąganie nad drzewem folderów podświetla teraz właściwy wiersz docelowy aktualnym kolorem akcentu z centralnego systemu motywów (również przy własnym kolorze akcentu), bez hardkodowanych kolorów. Upuszczenie na puste pole drzewa wyraźnie oznacza poziom główny; najechanie na element podrzędny podświetla jego folder nadrzędny; upuszczenie do folderu podświetla cały wiersz, a wspólny helper obsługuje też odrębną linię wstawienia pomiędzy elementami. Podświetlenie znika po `dragLeaveEvent`, Escape / dezaktywacji aplikacji oraz `dropEvent`.
- **Podgląd przeciągania z faktycznie złapanym elementem i licznikiem:** Panele Tilesets, Stamps i Paths renderują teraz stylizowany motywem podgląd przeciągania z miniaturą/ikoną złapanego elementu, jego nazwą oraz plakietką `N items` przy zaznaczeniu wielu elementów. Podgląd i przenoszone dane budowane są z elementu faktycznie klikniętego na początku przeciągania, a nie z nieaktualnego lub wcześniej zaznaczonego elementu.
- **Pełne przeciąganie do folderów w Stamps i Paths:** Dodano zagnieżdżone drzewa folderów i cele upuszczania w panelu Stamps (zastępując płaską listę rozwijaną folderów) oraz ujednolicono drzewa folderów w Paths o zagnieżdżone ścieżki, zmianę nazwy/przenoszenie folderów, upuszczanie na poziom główny i zaznaczanie wielu elementów. Wszystkie trzy panele obsługują teraz przenoszenie elementów i folderów do folderów, odrzucając upuszczenie folderu do samego siebie lub własnego podfolderu oraz konflikty nazw.
- **Trwałość i porządek rozwijania:** Zmiany folderów stempli zapisują się w pamięci globalnej lub w stemplach projektu/.tmmap (oznaczając projekt jako zmieniony); zmiany folderów ścieżek zapisują się w `.tmmap`/regułach autotile oraz w ustawieniach aplikacji, a przenoszenie folderów ścieżek aktualizuje własne foldery i przemapowany stan rozwinięcia. Przenoszenie folderów przemapowuje istniejący stan rozwiniętych folderów zamiast rozwijać wcześniej zwinięte foldery.
- **Testy regresyjne:** Dodano `tests/test_drag_drop_folder_unification.py` sprawdzający dane/nazwę/licznik podglądu, podświetlanie folderu i poziomu głównego kolorem akcentu, czyszczenie po Escape/opuszczeniu/upuszczeniu, zabezpieczenia zagnieżdżonych folderów, upuszczanie na poziom główny, zachowanie zwiniętych folderów oraz trwałość w `.tmmap`/stanie aplikacji we wszystkich trzech panelach.

## [9.13.2] - 2026-12-31

### Naprawiono — Niespójne działanie trybu `2×3 RPG Maker VX layout from sheet` dla bloków z grubą ramką
- **Natywne bloki VX/Ace 2×3 są chronione przed heurystyką przeciwległych krawędzi (`rpg_autotile.py`):** Bloki wycinane bezpośrednio z arkusza (np. `XP_to_Ace_A1` w `(0,0)`) mogły być przekształcane przez `_analyze_opposing_borders`, ponieważ ich autorskie szerokości ramki (10/11 px w poziomie, 13/14 px w pionie) przekraczały próg kolizji dla syntezowanych układów, a jasne akcenty narożników w tym samym materiale wypychały test jednorodnego otoczenia ponad próg szumu. Heurystyka przycinała ramki do 8 px i przesuwała wewnętrzne kolumny obramowania w 7 z 47 masek atlasu (końcówki, proste odcinki i pojedyncze kafelki), powodując postrzępione/przesunięte krawędzie i narożniki, podczas gdy strukturalnie identyczne bloki, jak `(0,3)`, nie były przycinane. Surowe natywne wycinki 2×3 są teraz oznaczane w `synthesize_from_tileset_context` i wyłączone z przycinania przeciwległych krawędzi, dzięki czemu każdy natywny blok zachowuje kanoniczne mapowanie kwadrantów `SUBTILES_VX_ACE` oraz dokładne współrzędne kwadrantów 16×16 względem `(start_col, start_row)`. Syntezowane układy VX z materiałów 2×2/3×3/kohezyjnych nadal korzystają z naprawy przeciwległych krawędzi bez zmian.
- **Test regresyjny (`tests/test_vx_2x3_native_block_layout_regression.py`):** Sprawdza dokładne wycinanie w granicach bloku, kanoniczną kompozycję kwadrantów dla wszystkich 47 masek na wielu blokach 2×3 (w tym pozycje `(0,0)` i `(0,3)`), warunek wstępny wyzwalający kolizję grubych ramek oraz zachowanie kafelka podglądu. Wynik jest identyczny z włączonym Rust Core i z `TMM_DISABLE_NATIVE=1` (ta ścieżka jest czysto pythonowa).

## [9.13.1] - 2026-12-26

### Naprawiono — Crash okna Nowa mapa po kliknięciu Utwórz mapę
- **Brakujący import `QDialog` (`main_window.py`):** Zaimportowano `QDialog` w `MainWindow`; wcześniej kliknięcie **Utwórz mapę** powodowało `NameError: name 'QDialog' is not defined` po zamknięciu okna dialogowego, co PyQt przerywało jako nieobsłużony wyjątek.
- **Bezpieczna obsługa błędów (`main_window.py`, `localization.py`):** Otoczono okno Nowa mapa i tworzenie mapy obsługą wyjątków, która zapisuje błąd w logu i wyświetla zlokalizowany komunikat `QMessageBox.critical` zamiast zamykać aplikację.
- **Parsowanie rozmiaru kafelków (`map_settings_dialog.py`):** Dodano bezpieczne parsowanie danych presetów (`32x32`, Unicode `32×32`, krotki) z awaryjnym użyciem pól liczbowych dla uszkodzonych danych w oknach **Nowa mapa** i **Ustawienia mapy**.

## [9.13.0] - 2026-12-22

### Dodano — Oficjalny instalator jedną komendą dla Linuksa
- **Publiczny instalator (`install.sh`, https://tsmm.atomcode.pl/install.sh):** jedna komenda (`curl -fsSL https://tsmm.atomcode.pl/install.sh | bash`) wykrywa dystrybucję i architekturę, pobiera najnowsze stabilne wydanie z GitHub Releases, weryfikuje podpis Ed25519 pliku `SHA256SUMS.txt` oraz sumę SHA-256 wybranego pakietu przed instalacją, a następnie instaluje natywny pakiet: Arch/Garuda/CachyOS/EndeavourOS/Manjaro otrzymują `tileset-map-maker-<wersja>-1-x86_64.pkg.tar.zst` przez `pacman -U`, a pozostałe dystrybucje korzystają z opublikowanego AppImage z wpisem `.desktop`, ikoną i licencjami w `/opt/tileset-map-maker`. Ponowne uruchomienie jest idempotentne i zachowuje konfigurację użytkownika; `--uninstall` zachowuje dane użytkownika, a `--purge` je usuwa.
- **Pipeline wydań:** każde nowe stabilne wydanie automatycznie buduje i dołącza pakiet Arch `.pkg.tar.zst` oraz podpisuje `SHA256SUMS.txt` wspólnym kluczem Ed25519 Atom-66; strona pokazuje komendę instalacyjną z przyciskiem kopiowania i link do czytelnego skryptu, a README/README.pl opisują instalację, aktualizację, ręczne pakiety i deinstalację.
- **Strona:** dodano blok komendy instalacyjnej z przyciskiem kopiowania, informacje o natywnym pakiecie i podglądzie skryptu, pozostawiając instalator Windows, Windows Portable oraz ręczne pobieranie AppImage.

## [9.12.0] - 2026-12-21

### Zmieniono — Domyślny zielony akcent i nowe logo aplikacji
- **Zielony domyślny akcent (`theme_manager.py`, `styles.py`, `switch_toggle.py`):** Zastąpiono niebieskie akcenty wbudowanych motywów Modern Dark i Studio Light zieloną paletą dopasowaną do `tsmm.atomcode.pl` (akcent limonkowy `#9be36a`, ciemniejsze tła aktywnych narzędzi `#3f8f35` dla czytelnych białych ikon, zielone obramowania zaznaczeń, pierścienie fokusu, suwaki, zakładki, przyciski, przełączniki i podglądy dokowania). Motywy własne, personalizacja kolorów, szybkie presety, motywy High Contrast i Forest Adventure, zapisane ustawienia kolorów użytkowników oraz kolory funkcjonalne błędów/ostrzeżeń/informacji pozostają bez zmian.
- **Nowe logo (`icons/app_icon.png`, `main.py`, `build.py`, `web/`):** Zastosowano nowe logo z pikselową mapą jako ikonę aplikacji desktopowej, logo nagłówka i stopki strony projektu, favicon, ikony dotykowe/PWA, karty Open Graph oraz kartę projektu w Portfolio.

## [9.11.9] - 2026-12-14

### Naprawiono — Usunięcie mieszanych języków na przyciskach dialogowych i spójność standardowych przycisków Qt
- **Retranslacja zachowująca spacje wiodące przy ikonach (`localization.py`):**
  - Dodano `_translate_preserving_whitespace()` w `retranslate_application()`, dzięki czemu wszystkie 27 przycisków ze spacją przed etykietą (m.in. `f" {tr('button.cancel')}"`, `f" {tr('dialog.shortcuts.save_apply')}"` w Ustawieniach, Ustawieniach mapy, Eksporcie, Imporcie tilesetów, Slicerze, Losowych wariantach i Pasku pędzla) są poprawnie tłumaczone na żywo.
  - Ujednolicono `dialog.shortcuts.save_apply` na `Save & Apply` (EN) / `Zapisz i zastosuj` (PL) oraz zsynchronizowano `QLocale.setDefault()` z wybranym językiem aplikacji.
- **Jawna retranslacja stopki i reużywanego `PreferencesDialog` (`preferences_dialog.py`):**
  - Zapisano `self.btn_cancel` i `self.btn_save` jako pola instancji, dodano ich jawną retranslację w `_retranslate_controls()` oraz synchronizację języka w `prepare_for_open()` po zmianie języka przy zamkniętym oknie (czas ponownego otwarcia: **6,0 ms**).
- **Niezależne od języka OS przyciski `QDialogButtonBox` i `QMessageBox` (`localization.py`):**
  - Dodano `localize_dialog_button_box()` i `localize_message_box()` stosowane na żywo oraz przy zdarzeniu `Show` (zastępując kosztowne pełne skanowanie wszystkich widgetów przy każdym `Show`), dzięki czemu przyciski Qt (`OK`, `Cancel`/`Anuluj`, `Apply`/`Zastosuj`, `Save`/`Zapisz`, `Close`/`Zamknij`, `Yes`/`Tak`, `No`/`Nie` itd.) zawsze odpowiadają językowi aplikacji niezależnie od języka systemu operacyjnego.

## [9.11.8] - 2026-12-14

### Naprawiono — Kompletna zmiana języka na żywo, spójność terminologii i automatyczna kontrola AST i18n
- **Pełna retranslacja na żywo bez mieszania języków (`localization.py`, `terrain_generator_dialog.py`):**
  - Dodano buforowanie tabeli mapowania w `retranslate_application()` (`_RETRANSLATE_MAP_CACHE`), zachowano kanoniczne tłumaczenia wspólnych krótkich etykiet (`Reset`, `Thumbnail size`, `Choose Color`) zamiast usuwania ich przy kolizjach, dodano symetryczne pary `LEGACY_TEXT` (w tym standardowe przyciski Qt `Close`/`Cancel`/`Apply`/`Yes`/`No`) oraz rozszerzono retranslację na żywo o `QAction.toolTip()`, `QAction.statusTip()` i `QMenu.title()`.
  - Usunięto przestarzałą, sztywną gałąź 5 zakładek `QTabWidget` kolidującą z 9-zakładkowym oknem `PreferencesDialog` oraz ograniczono `widget.update()` do widocznych kontrolek (mediana zmiany języka: **53,4 ms**, p95: **65,0 ms**, wzrost RSS po 100 zmianach: **0 KB**, bez resetu projektu, akcentu ani `ChunkCache`).
  - Ujednolicono polską terminologię rozmiaru miniatur (`palette.thumb_size_tooltip` → `Rozmiar miniatur`) i przetłumaczono etykiety własnych presetów generatora terenu (`terrain.custom_preset_name`).
- **Automatyczna kontrola duplikatów AST i testy regresyjne (`scripts/check_i18n.py`, `tests/test_language_persistence.py`):**
  - Dodano sprawdzanie duplikatów kluczy przez AST (`check_duplicate_keys_ast()`) w `scripts/check_i18n.py` oraz test E2E żywego przełączania `EN ↔ PL` potwierdzający 0 pozostałości obcojęzycznych w `MainWindow`, `PreferencesDialog`, `AboutDialog` i `UpdateDialog`.

## [9.11.7] - 2026-12-14

### Naprawiono — Kolor akcentu separatorów dokowania, uchwytów zmiany rozmiaru i podglądu dokowania
- **Szybkie odświeżanie akcentu dla separatorów i uchwytów (`styles.py`):**
  - Rozszerzono szybką ścieżkę zmiany akcentu z v9.11.2 (`apply_theme_definition` / `_apply_accent_only_fast`) o lekkie ponowne stylowanie (`unpolish`/`polish`) głównego okna `QMainWindow` oraz kontrolek `QSplitter`, `QSplitterHandle` i `QRubberBand`, dzięki czemu `QMainWindow::separator:hover/:pressed` oraz `QSplitter::handle:hover/:pressed` natychmiast przyjmują aktualny kolor akcentu bez ponownego parsowania arkusza QSS (mediana zmiany akcentu: **36,2 ms**).
- **Podgląd dokowania i uchwyty splitterów oparte na palecie (`theme_manager.py`, `tileset_palette_widget.py`):**
  - Powiązano `drag_drop_indicator` (`QRubberBand`) z półprzezroczystą rolą `QPalette.ColorRole.Accent` (`palette(accent)`), a `tab_active_text` w motywie jasnym z `palette(highlight)`, dodano stan `:pressed` dla separatorów i zastąpiono zapisany na sztywno niebieski kolor `#3b82f6` w pionowym splitterze `TilesetPaletteWidget` rolami `palette(highlight)` / `palette(link-visited)`.

## [9.11.6] - 2026-12-14

### Naprawiono — Definitywna naprawa instalacji aktualizacji i ponownego uruchamiania na Windows
- **Izolacja środowiska PyInstaller `--onefile` i niezależny proces aktualizacyjny (`installer.py`, `manager.py`, `main_window.py`):**
  - Dodano `build_clean_subprocess_env()` oraz `Clear-PyInstallerEnv` w obu skryptach PowerShell, dzięki czemu niezależny proces aktualizacyjny ani ponownie uruchamiany `TileSetMapMaker.exe` nigdy nie dziedziczą zmiennych tymczasowych `_MEIPASS2` / `_PYI_*` / `QT_PLUGIN_PATH` ani katalogu `_MEI*` w `PATH` (usuwanego przez PyInstaller przy zamykaniu starej wersji).
  - Zastąpiono konfliktujące flagi `DETACHED_PROCESS | CREATE_NO_WINDOW` w `launch_windows_update_helper()` poprawnym zestawem `CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW | CREATE_BREAKAWAY_FROM_JOB` (z bezpiecznym fallbackiem), przekierowaniem `stdin/stdout/stderr=DEVNULL`, katalogiem roboczym `cwd=updates_dir` (bez blokowania folderu instalacji ani `_MEIPASS`), pełną ścieżką do `powershell.exe` oraz potwierdzeniem gotowości `helper_ready.flag` przed zamknięciem aplikacji.
  - Zabezpieczono `MainWindow.closeEvent()` wywołaniem `event.ignore()`, aby aplikacja nie zamykała się w razie niepowodzenia uruchomienia pomocnika aktualizacji.
- **Weryfikacja rzeczywistej wersji pliku EXE dla Windows Setup i Portable (`installer.py`, `main.py`):**
  - Przełączono argument Inno Setup na `/NORESTARTAPPLICATIONS`, eliminując podwójny lub podniesiony restart przez Windows Restart Manager; niepodniesiony pomocnik weryfikuje teraz zarówno `ExitCode == 0`, jak i rzeczywistą wersję `ProductVersion` zainstalowanego pliku `TileSetMapMaker.exe` przed jego ponownym uruchomieniem.
  - Dodano obsługę kodu `3010` (`reboot_required`) z czytelnym komunikatem dla użytkownika zamiast wymuszonego restartu systemu oraz ochronę przed pętlą nieudanych aktualizacji.
  - Dodano flagę CLI `--version` w `main.py` do szybkiej weryfikacji rzeczywistej wersji spakowanych plików wykonywalnych.
- **Trwały log diagnostyczny aktualizacji w Ustawieniach (`installer.py`, `preferences_dialog.py`, `localization.py`):**
  - Zunifikowano trwałe logowanie aplikacji i niezależnych skryptów PowerShell w pliku `update.log` z możliwością podglądu i kopiowania w **Ustawienia → Aktualizacje → Pokaż log aktualizacji...**.
- **Testy E2E niezależnego pomocnika na Windows CI (`.github/workflows/build.yml`):**
  - Rozszerzono testy na `windows-latest` o uruchamianie `run_installer_update.ps1` i `apply_portable_update.ps1` przez rzeczywiste `launch_windows_update_helper()` z handshake i symulacją starego `_MEIPASS2` oraz weryfikacją `update.log`, `update_result.json`, `ProductVersion` i `--version`.

## [9.11.5] - 2026-12-14

### Naprawiono — Zachowywanie własnego koloru akcentu podczas personalizacji toolbaru i dynamicznego tworzenia kontrolek
- **Style przycisków toolbaru oparte na palecie Qt (`toolbar_manager.py`):**
  - Zastąpiono wpisane na sztywno niebieskie kolory akcentu (`#2563eb`, `#1d4ed8`, `#60a5fa`, `#93c5fd`, `#bfdbfe`, `#3b82f6`) w `TOOLBAR_BUTTON_STYLE` i `CustomizableToolBar.set_edit_mode()` rolami palety Qt (`palette(highlight)`, `palette(link)`, `palette(link-visited)`, `palette(bright-text)`, `palette(highlighted-text)`), dzięki czemu nowo tworzone przyciski toolbaru od razu korzystają z aktywnego koloru akcentu bez ponownego uruchamiania aplikacji.
  - Dodano lokalne `sync_widget_theme(target_root, recursive=True)` po `ToolbarManager.build_toolbar()`, dzięki czemu nowo utworzone kategorie i przyciski toolbaru dopasowują się do wszystkich 4 wbudowanych motywów i motywów własnych bez przebudowy motywu całej aplikacji ani unieważniania cache płótna, tilesetów czy minimapy.
- **Filtr motywów dla dynamicznie tworzonych widgetów potomnych (`styles.py`):**
  - Naprawiono pomijanie w `_ThemeStyleFilter.eventFilter()` nowo utworzonych lub wcześniej ukrytych widgetów potomnych z lokalnym inline QSS lub metodą `_apply_application_theme`, gdy ich okno główne miało już zapisaną sygnaturę `_tmm_widget_theme_sig`, zachowując jednocześnie szybką ścieżkę dla zwykłych kontrolek i całą wydajność z wersji 9.11.2 (mediana zmiany akcentu: 36,4 ms).

## [9.11.4] - 2026-12-14

### Naprawiono — Automatyczne aktualizacje Windows Setup i Windows Portable
- **Naprawa automatycznych aktualizacji Windows Setup (`windows_installed`) (`installer.py`, `manager.py`, `TileSetMapMaker.iss`, `build.py`):**
  - Zastąpiono zawodne skrypty `cmd.exe` `.cmd` (psujące ścieżki ze znakami Unicode/polskimi przy stronie kodowej OEM, błędnie parsujące argument `/DIR=` ze spacjami oraz dopasowujące PID podciągiem przez `tasklist | find`) skryptami PowerShell UTF-8 z BOM (`run_installer_update.ps1`) wykorzystującymi dokładne `Wait-Process`, wykrywanie procesu rodzica bootloadera PyInstaller oraz oczekiwanie na zwolnienie blokady pliku EXE.
  - Włączono `PrivilegesRequiredOverridesAllowed=dialog commandline` w `packaging/windows/TileSetMapMaker.iss` i dodano jawne przekazywanie `/CURRENTUSER` lub `/ALLUSERS` zgodnie z trybem bieżącej instalacji wraz z `/DIR=` i `/LOG=`, eliminując duplikowanie instalacji i zachowując standardową obsługę UAC bez jej omijania.
  - Dodano rejestrowanie rzeczywistych kodów zakończenia instalatora (w tym odrzucenia UAC `1223`) w `update_result.json` i `last_update_helper.log`, ponowne uruchamianie `TileSetMapMaker.exe` wyłącznie przy `ExitCode == 0` oraz zachowanie pakietu do momentu potwierdzenia poprawnego startu nowej wersji.
- **Wzmocnienie aktualizacji Windows Portable (`windows_portable`) i współistnienia wariantów (`installer.py`, `manager.py`, `main_window.py`):**
  - Dodano skrypt PowerShell UTF-8 z BOM (`apply_portable_update.ps1`) z odpornym na Windows Defender kopiowaniem z ponowieniami do `.new.tmp`, atomowym przeniesieniem `Move-Item -Force` pod oficjalną nazwę z wersją, automatycznym rollbackiem przy błędzie uruchomienia oraz usuwaniem poprzedniego pliku EXE dopiero po `confirm_healthy_startup()`.
  - Dodano pole `"executable": "TileSetMapMaker.exe"` do `distribution.json`, dzięki czemu Windows Portable i Windows Setup nie mylą wariantu nawet przy wspólnym katalogu na tym samym komputerze.
  - Obsłużono wynik `(ok, err)` w `MainWindow.closeEvent()`, wyświetlając zlokalizowany komunikat błędu zamiast cichego zamykania aplikacji.
- **Rzeczywiste testy aktualizacji Windows w CI (`.github/workflows/build.yml`, `tests/test_auto_updater.py`):**
  - Dodano w GitHub Actions (`windows-latest`) testy rzeczywistych paczek `Setup.exe` (instalacja w ścieżce ze spacjami i polskimi znakami, cicha aktualizacja w miejscu przez skrypt helpera, zachowanie konfiguracji, deinstalacja) oraz `Portable.exe` (aktualizacja do nowej nazwy z wersją i sprzątanie starego pliku po zdrowym starcie).

## [9.11.3] - 2026-12-14

### Naprawiono — Brak ucinania napisów na przyciskach presetów rozmiaru w całej aplikacji
- **Wspólny komponent `ResponsivePresetButtonGroup` (`responsive_flow_layout.py`, `preferences_dialog.py`, `tileset_slicer_dialog.py`, `tileset_import_dialog.py`, `tileset_palette_widget.py`):**
  - Naprawiono ucinanie cyfr na przyciskach presetów `16×16`..`64×64`, wynikające ze sztywnego `setFixedSize(max_text_w + 18, ...)`, które było mniejsze niż padding i obramowanie QSS `QPushButton` (26 px) oraz metryki pogrubionej czcionki.
  - Usunięto zduplikowaną klasę `_BalancedPresetGrid` z `TilesetSlicerDialog` i zastąpiono wszystkie grupy presetów jednym wspólnym, zbalansowanym układem siatki (`6×1 → 3×2 → 2×3 → 1×6`) obliczającym realną szerokość z `QFontMetrics` + paddingu/obramowania QSS + `sizeHint()`, ustawiającym dokładną wysokość wierszy w `QFormLayout`, podświetlającym aktywny preset przez `palette(highlight)` i buforującym metryki bez naruszania wydajności z v9.11.2.

## [9.11.2] - 2026-12-14

### Wydajność — Szybka ścieżka akcentu przez QPalette, ograniczone cache motywów i grupowanie podglądu kolorów
- **12× szybsza zmiana koloru akcentu (`styles.py`, `theme_manager.py`, `main_window.py`):**
  - Przeniesiono dynamiczne reguły koloru akcentu w QSS (`accent`, `selection_bg`, `selection_text`, `accent_hover`, `accent_pressed`, `button_pressed_bg`, `active_tool_bg`, `active_tool_border`) na role palety Qt (`palette(highlight)`, `palette(link)`, `palette(link-visited)`, `palette(highlighted-text)`, `palette(bright-text)`).
  - Zmiana samego akcentu aktualizuje `QApplication.setPalette()`, selektywnie odświeża wyłącznie widoczne kontrolki zależne od akcentu i przemalowuje płótna bez ponownego parsowania 15 KB arkusza QSS i bez regeneracji ikon — skracając czas zmiany akcentu z **516,5 ms → 42,2 ms** (p95: 45,1 ms), a anulowania po podglądzie akcentu z **561,8 ms → 42,6 ms**.
- **Grupowanie podglądu koloru na żywo (`preferences_dialog.py`):**
  - Dodano 16-milisekundowy timer grupujący (`schedule_live_accent_preview()`) podczas ciągłego przeciągania w próbniku kolorów i wpisywania HEX/RGB, pomijający nieaktualne wartości pośrednie z gwarancją zastosowania ostatniego koloru przy Zastosuj/Zapisz.
- **Ograniczone bufory LRU dla QSS, ikon i miniatur (`theme_manager.py`, `icons.py`):**
  - Dodano ograniczone bufory LRU dla wygenerowanego QSS (`_QSS_LRU_CACHE`), miniatur motywów (`_THUMBNAIL_LRU_CACHE`) oraz ikon/pixmap zależnych od palety (`IconFactory._cache` i `_pixmap_cache`), eliminując czyszczenie całego cache ikon przy własnych motywach i skracając powrót do używanego motywu z **544,0 ms → 355,1 ms** przy minimalnym narzucie pamięci (+1,5 MB po 100 zmianach akcentu).

## [9.11.1] - 2026-12-14

### Naprawiono — Spójność koloru akcentu motywów i optymalizacja wydajności Ustawień
- **Centralny kolor akcentu motywu na płótnie mapy i w interfejsie (`render_engine.py`, `theme_manager.py`, `map_canvas.py`, `tileset_palette_widget.py`, `toolbar_manager.py`, `pixel_editor_dialog.py`, `animated_tile_dialog.py`, `stamp_dialogs.py`, `styles.py`):**
  - Zastąpiono zakodowane na sztywno niebieskie obramowanie głównego płótna mapy (`QColor(80, 130, 255, 120)`) oraz niebieskie obrysy zaznaczeń i obiektów w `RenderEngine` kolorami z centralnego systemu motywów (`selection_border`, `accent_hover`), aktualizując wyłącznie warstwę wizualną bez czyszczenia `ChunkCache` i bez ponownego renderowania kafelków.
  - Dodano klucze `"accent"`, `"accent_hover"`, `"accent_pressed"` i `"canvas_border"` do `ThemeManager.get_canvas_colors()`, naprawiając podglądy w Generatorze Paths i sandboxie, które wcześniej zawsze spadały do `#3b82f6`.
  - Usunięto pozostałe sztywne niebieskie akcenty w poprawnym obrysie stempli, obramowaniu i zaznaczeniu Tileset Preview, wskaźniku przeciągania paska narzędzi, siatce/zaznaczeniu Edytora pikselowego, zaznaczeniu Edytora animacji i punkcie zaczepienia Edytora stempli, przy zachowaniu kolorów semantycznych (błędy, ostrzeżenia, gumka).
- **Wydajność okna Ustawień i silnika motywów (`preferences_dialog.py`, `theme_manager.py`, `styles.py`, `main_window.py`):**
  - Wyeliminowano czterokrotne, następujące po sobie pełne przebudowy arkuszy stylów podczas Zapisz/Zastosuj dzięki atomowej metodzie `ThemeManager.apply_appearance_settings()` i wykrywaniu braku zmian wizualnych.
  - Wprowadzono różnicowe zapisywanie ustawień i selektywną aktualizację podsystemów (`MainWindow.apply_app_preferences(changed_keys=...)`), usunięto podwójne wywołanie `_on_preferences_applied()` przy zapisie oraz zbędne przywracanie motywu/języka przy Anuluj/X bez zmian.
  - Wprowadzono ponowne wykorzystanie instancji `PreferencesDialog` (`prepare_for_open()`), poprawne odłączanie sygnałów zewnętrznych, blokowanie nadmiarowych sygnałów przy wyborze akcentu, pomijanie niepotrzebnego czyszczenia cache ikon oraz ukrytych okien przejściowych, a także zakresową aktualizację QSS na aktywnych oknach.

## [9.11.0] - 2026-12-14

### Dodano — Instalator Windows (Inno Setup), 3 oficjalne warianty dystrybucji i aktualizacje świadome wariantu
- **Instalator Windows Inno Setup (`packaging/windows/TileSetMapMaker.iss`, `build.py`):**
  - Dodano pełnoprawny instalator Inno Setup 6 (`TileSetMapMaker-{wersja}-Windows-x86_64-Setup.exe`) budowany bezpośrednio z tego samego pliku wykonywalnego PyInstaller + Rust Core co wersja przenośna (bez duplikowania budowania aplikacji).
  - Obsługuje domyślną instalację dla bieżącego użytkownika (`PrivilegesRequired=lowest`, z opcją instalacji dla wszystkich użytkowników), stabilny `AppId` dla aktualizacji w miejscu, stałą nazwę `TileSetMapMaker.exe`, dwujęzyczny interfejs EN/PL instalatora, wyświetlanie licencji GPL-2.0-or-later, skróty w Menu Start i opcjonalnie na Pulpicie, ikonę aplikacji, wpis w *Aplikacjach i funkcjach* Windows oraz czyste odinstalowanie zachowujące projekty i ustawienia użytkownika.
  - Zapisuje plik znacznika `distribution.json` obok `TileSetMapMaker.exe`, umożliwiając jednoznaczne rozpoznanie wariantu `Windows (zainstalowany)`.
- **Automatyczne aktualizacje świadome wariantu (`manifest.py`, `installer.py`, `manager.py`, `generate_update_manifest.py`):**
  - Ujednolicono trzy oficjalne paczki wydania: `TileSetMapMaker-{wersja}-Windows-x86_64-Portable.exe`, `TileSetMapMaker-{wersja}-Windows-x86_64-Setup.exe` oraz `TileSetMapMaker-{wersja}-Linux-x86_64.AppImage`, zachowując pełną kompatybilność wsteczną ze starszymi nazwami plików Windows `.exe`.
  - Dodano ścisłe dopasowanie wariantu (`windows_installed`, `windows_portable`, `linux_appimage`) — wersja Portable nigdy nie aktualizuje się instalatorem Setup, a wersja zainstalowana nigdy nie aktualizuje się plikiem Portable.
  - Dodano cichą aktualizację przez zweryfikowany instalator Inno Setup dla `Windows (zainstalowany)` (z zachowaniem katalogu instalacji, skrótów i konfiguracji bez omijania UAC) oraz synchronizację wersjonowanych nazw plików dla `Windows Portable` i `Linux AppImage`.
  - Rozszerzono `update-manifest.json` o pole `"variant"` dla każdego artefaktu oraz weryfikację `--require-variants` w `.github/workflows/build.yml`.
- **Wskaźnik wariantu dystrybucji w interfejsie (`about_dialog.py`, `preferences_dialog.py`, `update_dialog.py`, `localization.py`):**
  - Dodano wyświetlanie aktywnego wariantu dystrybucji (`Windows (zainstalowany)` / `Windows Portable` / `Linux AppImage` / `Kod źródłowy`) w oknie *O programie*, zakładce *Preferencje → Aktualizacje* oraz w oknie *Aktualizacja oprogramowania* w języku angielskim i polskim.

## [9.10.6] - 2026-12-14

### Naprawiono — Synchronizacja nazw plików wykonywalnych po aktualizacji
- **Wersjonowane nazwy AppImage i przenośnych plików Windows EXE (`installer.py`, `manager.py`):**
  - Dodano `resolve_update_target_path()`, dzięki czemu aktualizacja Linux AppImage zapisuje nowy plik pod oficjalną nazwą wydania z GitHub Releases (np. `TileSetMapMaker-9.10.6-Linux-x86_64.AppImage`) w tym samym katalogu z uprawnieniami `0755` i uruchamia aplikację z nowego pliku.
  - Poprzedni plik AppImage pozostaje nienaruszony jako bezpieczna kopia zapasowa do momentu potwierdzenia poprawnego startu nowej wersji przez `confirm_healthy_startup()`, po czym jest automatycznie usuwany (bez pozostawiania starych kopii).
  - Dodano bezpieczną aktualizację dowiązań symbolicznych oraz plików `.desktop` użytkownika, których `Exec=` wskazuje bezpośrednio na poprzedni plik AppImage (bez ingerowania w inne aplikacje), wraz z przywracaniem przy rollbacku.
  - Na Windowsie przenośne pliki EXE z numerem wersji w nazwie (`TileSetMapMaker-<wersja>-Windows-x86_64.exe`) aktualizują swoją nazwę, natomiast instalacje o stałej nazwie (`TileSetMapMaker.exe`) zachowują dotychczasową nazwę, aby nie uszkadzać skrótów systemowych.

## [9.10.5] - 2026-12-14

### Naprawiono — Regresja zapisywania języka i przeniesienie do zakładki Ogólne
- **Niezawodne zapisywanie języka po ponownym uruchomieniu (`localization.py`, `preferences_dialog.py`):**
  - Naprawiono regresję, przez którą zmiana języka w Ustawieniach (np. Polski → English) natychmiast zmieniała język w pamięci podczas podglądu, a przy kliknięciu *Zapisz* `set_language()` kończyło działanie bez zapisu na dysk, podczas gdy `_persist_preferences()` nadpisywało `app_config.json` starą wartością `"language"` z pamięci.
  - `_persist_preferences()` zapisuje teraz `"language"` bezpośrednio w `ConfigManager.update_app_settings()`, `LocalizationManager.set_language()` zawsze zapisuje przy `persist=True`, a `init_localization()` odświeża język z `ConfigManager`.
  - Podgląd języka na żywo działa z `persist=False`, więc kliknięcie **Anuluj** przywraca poprzedni język bez modyfikacji konfiguracji.
- **Przeniesienie wyboru języka do zakładki Ogólne (`preferences_dialog.py`):**
  - Przeniesiono wybór języka z zakładki **Wygląd** na samą górę zakładki **Ogólne** (usunięto starą kontrolkę, bez duplikatów), z oryginalnymi nazwami języków (`English`, `Polski`) niezależnie od aktywnego języka oraz gwarancją, że resetowanie *Wyglądu* nie zmienia języka.

## [9.10.4] - 2026-12-14

### Naprawiono — Kompletna przebudowa układu okna Tileset Settings
- **Równomierna siatka presetów 3×2 i wspólne wyrównanie pól (`tileset_slicer_dialog.py`):**
  - Zastąpiono zawijanie 5+1 w `TilesetSlicerDialog` komponentem `_BalancedPresetGrid` z 3 równymi kolumnami i 2 rzędami (`16×16 | 24×24 | 32×32`, `32×48 | 48×48 | 64×64`, przechodzącym w 2×3 wyłącznie przy bardzo małej szerokości) oraz wyraźnym podświetleniem aktywnego rozmiaru kolorem akcentu.
  - Ujednolicono sekcje **Rozmiar komórki** i **Dodatkowe parametry siatki** na wspólnym, wyznaczanym z `QFontMetrics` układzie dwukolumnowym — wszystkie 8 pól numerycznych zaczyna się i kończy w tym samym miejscu, ma jednakową wysokość, sufiks ` px` i pełną widoczność strzałek.
  - Przebudowano sekcję **Informacje o pliku i podziale** jako uporządkowaną siatkę klucz–wartość z pełnym zawijaniem komunikatów ostrzegawczych, bez sztywnych kolorów ciemnego motywu (pełna czytelność we wszystkich 4 motywach, EN/PL i rozmiarach czcionki 9–18 pt).
  - Dynamicznie zarezerwowano szerokość pionowego paska przewijania, eliminując nakładanie się suwaka na kontrolki przy większych czcionkach i utrzymując przypięte przyciski **Anuluj** oraz **Zastosuj i wybierz**.

## [9.10.3] - 2026-12-14

### Naprawiono — Zawijanie tekstu i przewijana kolumna w oknie Tileset Settings
- **Brak ucinania tekstu w `TilesetSlicerDialog` (`tileset_slicer_dialog.py`):**
  - Włączono automatyczne zawijanie tekstu i dynamiczne dopasowywanie wysokości (`setWordWrap(True)`, `QSizePolicy.Policy.Ignored` w poziomie) w sekcji **Informacje o pliku i siatce**, dzięki czemu pełne komunikaty ostrzegawcze są zawsze w pełni czytelne w EN i PL.
  - Umieszczono sekcje ustawień w lewej kolumnie w przewijanym pionowo `QScrollArea`, pozostawiając przyciski **Anuluj** oraz **Zastosuj i wybierz** przypięte na dole kolumny, z zachowaniem maksymalnej przestrzeni dla podglądu tilesetu oraz pełnej czytelności pól numerycznych przy mniejszej wysokości okna i większym DPI/czcionce.

## [9.10.2] - 2026-12-14

### Naprawiono — Responsywne zawijanie przycisków presetów rozmiaru siatki
- **Wspólny komponent `ResponsivePresetButtonGroup` (`responsive_flow_layout.py`):**
  - Dodano wielokrotnego użytku grupę przycisków presetów opartą o `ResponsiveFlowLayout`, która wyznacza jednolity rozmiar przycisków z `QFontMetrics`, automatycznie przenosi przyciski do kolejnych wierszy w wąskich panelach, dopasowuje wysokość bez poziomego przewijania oraz reaguje na zmiany czcionki, DPI i motywu.
  - Zastosowano we wszystkich grupach presetów rozmiaru komórek: **Szybkie presety rozmiaru siatki** w `TilesetSlicerDialog` (usunięcie ciasnych przycisków `44 px` i dodanie sufiksu `px` w polach *Rozmiar komórki*), `TilesetImportDialog`, ustawieniach importu w `TilesetPaletteWidget` oraz w `PreferencesDialog` (*Import tilesetów*), wraz z czytelnymi tooltipami w pikselach (`32×32 px`, `48×48 px` itd.).

## [9.10.1] - 2026-12-14

### Naprawiono — Podpisywanie manifestów aktualizacji, weryfikacja wydań i obsługa błędów updatera
- **Wymuszone podpisywanie i weryfikacja manifestów w CI (`scripts/generate_update_manifest.py`, `.github/workflows/build.yml`):**
  - Dodano flagi `--require-signature`, `--require-public-key`, `--verify`, `--require-platforms windows,linux` oraz `--sign-existing` w `generate_update_manifest.py`.
  - Zaktualizowano workflow GitHub Actions tak, aby blokował publikację niepodpisanych lub niekompletnych wydań, weryfikował podpis Ed25519 względem wbudowanego `UPDATE_PUBLIC_KEY_HEX` przed publikacją, zawsze dołączał `update-manifest.json.sig` oraz sprawdzał kompletność zasobów opublikowanego wydania.
- **Rozróżnianie błędów updatera, poprawne Ponów i ręczne pobieranie (`manifest.py`, `manager.py`, `update_dialog.py`, `update_toast.py`, `localization.py`):**
  - Rozdzielono komunikaty błędów dla braku `update-manifest.json`, braku `update-manifest.json.sig`, nieprawidłowego podpisu, nieskonfigurowanego klucza, niezgodnej sumy SHA-256, braku pakietu dla systemu, niezgodnej architektury CPU, błędu pobierania i błędu instalacji (pełne tłumaczenia EN/PL).
  - Dodano bezpieczny przycisk **Otwórz stronę wydania** w `UpdateDialog` i `UpdateToastWidget` dla starszych, niepodpisanych wydań — bez omijania weryfikacji kryptograficznej.
  - Przycisk *Ponów* ponawia dokładnie tę operację, która zakończyła się błędem (`check` lub `download`).

## [9.10.0] - 2026-12-14

### Naprawiono — Kompleksowy audyt ustawień i naprawa niedziałających opcji
- **Jedno źródło prawdy i migracja (`config_manager.py`, `preferences_dialog.py`, `main_window.py`):**
  - Ujednolicono preferencje aplikacji w `ConfigManager` (`CONFIG_VERSION = 2`) z deklaratywnym schematem `APP_SETTING_SCHEMA` zapewniającym walidację typów, zakresów i wartości, bezpieczną obsługę uszkodzonych wpisów oraz jednorazową migrację starszych kluczy z `QSettings`.
  - Naprawiono wcześniej niedziałające lub niepodpięte ustawienia: **Domyślny rozmiar pędzla** (zapis, odczyt i zastosowanie w `BrushSettings` oraz na pasku narzędzi), **Krycie siatki** (odczyt przy starcie i aktualizacja na żywo), **Szachownica przezroczystości** (podpięta do `MapCanvas` i `RenderOptions`), **Siatka i HUD przy starcie** (spójne ładowanie), **Krok obrotu obiektów** i **Przyciąganie obiektów do siatki** (podpięte do `ToolContext`) oraz **Interwał automatycznego zapisu** (stosowany już przy uruchomieniu).

### Dodano — Rozbudowane ustawienia, wyszukiwarka kategorii i bezpieczny reset
- **Panel kategorii z wyszukiwarką i pełnym paskiem akcji (`preferences_dialog.py`, `localization.py`):**
  - Uporządkowano Ustawienia w 9 przewijanych kategoriach (*Siatka i płótno*, *Wygląd*, *Narzędzia*, *Import tilesetów*, *Skróty klawiszowe*, *Aktualizacje*, *Ogólne*, *Ścieżki i eksport*, *Przestrzeń robocza i wydajność*) z unikalnymi ikonami, wyszukiwarką działającą we wszystkich kategoriach, przyciskiem **Zastosuj** (bez zamykania), **Przywróć kategorię**, **Przywróć wszystkie...** (z potwierdzeniem, bez usuwania projektów, tilesetów, ścieżek i stempli), przywracaniem pojedynczego i wszystkich skrótów oraz **Eksportem / Importem ustawień (JSON)**.
- **Nowe, działające preferencje (`main_window.py`, `map_canvas.py`, `render_engine.py`, `history.py`, `export_selected_tiles_dialog.py`, `update_toast.py`):**
  - **Ogólne i uruchamianie:** zachowanie przy starcie (*Nowa pusta mapa* / *Otwórz ostatni projekt*), domyślny katalog projektów, limit historii ostatnich projektów.
  - **Mapy i projekty:** domyślna szerokość/wysokość mapy, domyślna liczba warstw, domyślny kolor i przezroczystość tła, domyślne przybliżenie mapy, rotowane kopie zapasowe `.bak` z limitem liczby kopii.
  - **Tilesety i podgląd:** domyślny katalog importu tilesetów, widoczność siatki i domyślne przybliżenie Podglądu tilesetu (niezależnie od rozmiaru kafelków mapy).
  - **Narzędzia i edycja:** domyślny rozmiar gumki, widoczność i krycie podglądu pędzla oraz obrysu gumki, konfigurowalne działanie prawego przycisku myszy (*Szybka gumka* / *Kroplomierz* / *Przesuwanie mapy*), tryb kółka myszy (*Przybliżanie* / *Przewijanie*), szybkość zoomowania, limit historii Cofnij/Ponów.
  - **Ścieżki i eksport:** domyślny tryb/szerokość/siatka generatora Ścieżek, domyślny katalog eksportu, tryb eksportu (*Oddzielne kafelki* / *Jeden obraz*), pomijanie pustych kafelków i prefiks nazw plików.
  - **Przestrzeń robocza, wydajność i powiadomienia:** zapamiętywanie układu paneli, wskaźnik diagnostyki na pasku stanu, limit pamięci cache kafelków (`MiB`), wstrzymywanie animacji przy nieaktywnym oknie, informacja o aktywnym backendzie (`Rust Core` / `Python Fallback`), przycisk *Przywróć domyślny układ przestrzeni roboczej* oraz przełącznik powiadomień aktualizacji (bez ukrywania błędów).

## [9.9.0] - 2026-12-14

### Dodano — Konfigurowalny domyślny rozmiar kafelków mapy
- **Ustawienie domyślnego rozmiaru kafelków mapy (`preferences_dialog.py`, `config_manager.py`, `localization.py`):**
  - Rozbudowano zakładkę `Płótno i Siatka` w Ustawieniach o opcję **Domyślny rozmiar kafelków mapy** (`PL`) / **Default Map Tile Size** (`EN`) z gotowymi rozmiarami `16×16`, `24×24`, `32×32` (domyślny fabryczny), `32×48`, `48×48`, `64×64`, `96×96`, `128×128` oraz trybem **Własny** z niezależnymi polami szerokości i wysokości (`8–512 px`).
  - Zapisywanie ustawienia w `ConfigManager` (`default_map_tile_width`, `default_map_tile_height`) w pełni niezależnie od domyślnego rozmiaru kafelków tilesetu w zakładce Import tilesetów.
- **Obsługa przy uruchomieniu, nowym projekcie i nowej mapie (`main_window.py`, `map_settings_dialog.py`):**
  - Usunięto sztywno zakodowane wartości `32×32` w `MainWindow.__init__` oraz `MainWindow.new_project()`, zastępując je odczytem zapisanego domyślnego rozmiaru kafelków mapy.
  - Dodano okno `NewMapDialog` wstępnie wypełnione globalnym domyślnym rozmiarem kafelków, pozwalające ręcznie zmienić rozmiar dla konkretnej mapy bez nadpisywania ustawienia globalnego.
  - Zmiana ustawienia globalnego nigdy nie modyfikuje już otwartych map ani zapisanych projektów `.tmmap`; wczytywanie istniejących projektów zawsze zachowuje zapisany w nich rozmiar kafelków.
- **Zgodność z prostokątnymi kafelkami siatki (`map_model.py`, `project.py`, `render_engine.py`, `map_canvas.py`, `external_formats.py`):**
  - Dodano wstecznie kompatybilną obsługę `tile_width` i `tile_height` w `MapModel` i `Project` (z zachowaniem zgodności `tile_size` dla map kwadratowych i starszych plików `.tmmap`) w renderowaniu siatki, przeliczaniu współrzędnych, pasku stanu i eksporcie TMX.

## [9.8.0] - 2026-12-14

### Naprawiono — Responsywność okna Software Update i cykl automatycznego pobierania
- **Odblokowanie okna `UpdateDialog` otwieranego z Ustawień (`main_window.py`, `preferences_dialog.py`):**
  - Naprawiono konflikt modalności, przez który otwarcie okna `Software Update` z modalnego `PreferencesDialog` przypinało niemodalne okno aktualizacji do `MainWindow`, wskutek czego Qt blokowało wszystkie kliknięcia i zdarzenia w `UpdateDialog`. Okno aktualizacji jest teraz prawidłowo wiązane z oknem wywołującym z Ustawień i pozostaje niemodalne przy otwarciu z głównego okna.
- **Bezpieczne formatowanie Markdown w Release Notes (`update_dialog.py`):**
  - Zastąpiono surowe `QPlainTextEdit` bezpiecznym `QTextBrowser` (`setMarkdown()`, `openExternalLinks=False`, `openLinks=False`), renderującym nagłówki, listy, pogrubienia i fragmenty kodu bez wykonywania skryptów i bez ładowania zewnętrznych zasobów.
- **Spójna 8-stanowa maszyna i ponowne użycie pobranej paczki (`manager.py`):**
  - Uzupełniono stany `verifying` i `installing` (`idle`, `checking`, `available`, `downloading`, `verifying`, `ready`, `installing`, `error`), zapamiętywanie postępu `last_progress` przy ponownym otwieraniu okna oraz ponowne używanie już pobranej i zweryfikowanej paczki bez jej wielokrotnego pobierania.

### Dodano — Nieblokujące powiadomienia toast o aktualizacjach w prawym dolnym rogu
- **Nakładka toast w głównym oknie (`tileset_map_maker/ui/widgets/update_toast.py`, `main_window.py`):**
  - Dodano dwujęzyczne (`EN`/`PL`), dopasowane do motywów i nieprzejmujące fokusu (`NoFocus`, `WA_ShowWithoutActivating`) powiadomienie w prawym dolnym rogu `MainWindow`, które nie blokuje malowania mapy, odłączonych paneli ani cache renderera.
  - Obsługuje stany: pobieranie w tle (zielony pasek postępu, `%`, pobrane/całkowite dane, prędkość, ETA oraz tryb nieokreślony przy braku rozmiaru z serwera), dostępna aktualizacja (*Pobierz* / *Później* bez ponownego powiadamiania w tej samej sesji), gotowość do instalacji z zieloną ikoną potwierdzenia (*Uruchom ponownie i zainstaluj* z ochroną niezapisanych projektów / *Później*) oraz błędy z opcją *Ponów*.
  - Zamknięcie powiadomienia przyciskiem `X` podczas pobierania jedynie ukrywa powiadomienie, pozostawiając pobieranie aktywne w tle.

## [9.7.6] - 2026-12-14

### Ulepszono — Wydajność Map Canvas na Windows (skalowanie DPI i myszy 500–1000 Hz)
- **Przyrostowe łatanie `_viewport_cache` i dirty-rect blit (`tileset_map_maker/ui/map_canvas.py`):**
  - Włączono `WA_OpaquePaintEvent` dla `MapCanvas` i ograniczono kopiowanie `_viewport_cache` wyłącznie do `event.rect()` (z uwzględnieniem `devicePixelRatioF()`), eliminując pełnoekranowe odświeżanie bufora przy najeżdżaniu i lokalnych edycjach na skalowaniu DPI 125%–200%.
  - Rozdzielono klucz cache widoku na `(view_sig, layers_sig)` i dodano przyrostowe łatanie `_viewport_cache` in-place podczas pociągnięć `BrushTool` i `EraserTool`, usuwając pełną przebudowę cache widoku po każdym namalowanym kafelku (przyspieszenie 7,0×–16,2× dla DPI 100%–200%).
  - Dodano deduplikację zdarzeń przeciągania w obrębie tej samej komórki dla myszy 500–1000 Hz oraz częściowe unieważnianie hover (`QRegion` obejmujący wyłącznie stary/nowy podgląd i HUD) bez pomijania kafelków i bez opóźnienia kursora.
- **Diagnostyka backendu natywnego i DPI (`tileset_map_maker/core/app_services.py`, `tileset_map_maker/main.py`, `benchmarks/bench_map_canvas_crossplatform.py`):**
  - Rozszerzono `DiagnosticService.build_report()` o aktywny backend natywny (`Rust Core` vs `Python Fallback`), wersje Qt/PyQt6, platformę QPA oraz parametry DPI/DPR ekranów, a także dodano flagę CLI `--diag-backend` do weryfikacji bezpośrednio z paczki EXE.
  - Dodano międzyplatformowy benchmark MapCanvas dla skal DPI 100%–200% i myszy 1000 Hz (`benchmarks/bench_map_canvas_crossplatform.py`).

## [9.7.5] - 2026-12-14

### Ulepszono — Optymalizacja wydajności panelu Podgląd tilesetu (Tileset Preview)
- **Renderowanie widocznego obszaru i brudnych regionów (`tileset_map_maker/ui/tileset_palette_widget.py`):**
  - Zastąpiono pętlę rysowania szachownicy w Pythonie (wykonującą nawet do 262 144 wywołań `fillRect` na klatkę dla dużych arkuszy) pojedynczym cache'owanym kafelkowym `QBrush` rysowanym wyłącznie na widocznym brudnym obszarze.
  - Dodano przycinanie źródłowego prostokąta `drawPixmap` (nearest-neighbor) do `event.rect()`, eliminując skalowanie całego tilesetu przy najeżdżaniu, zaznaczaniu, przewijaniu i zoomowaniu bez tworzenia dodatkowych kopii w RAM.
  - Zastąpiono pełnoarkuszowe pętle `O(cols × rows)` dla siatki i podkafelków zaznaczenia zgrupowanym rysowaniem `painter.drawLines()` / `painter.drawRects()` ograniczonym do widocznego obszaru.
  - Dodano częściowe unieważnianie (`QRegion`) dla hover, `leaveEvent`, kliknięcia i przeciągania zaznaczenia, usunięto nadmiarowe emisje `selection_changed` w obrębie tej samej komórki, dodano cache siatki oraz `O(1)` `get_selected_cell_count()`.
- **Benchmarki i testy regresji (`benchmarks/bench_tileset_preview.py`, `tests/test_tileset_preview_performance.py`):**
  - Skrócono czas renderowania z cache dla `4096×4096` z `276,7 ms` do `0,48 ms` (576×) oraz dla `8192×8192` z `1110,3 ms` do `0,42 ms` (2643×), przy medianie hover `0,13–0,14 ms` i pan/zoom `0,32–0,48 ms` w całym zakresie `512×512`–`8192×8192`.

## [9.7.4] - 2026-12-14

### Naprawiono — Audyt spójności i deduplikacja ikon interfejsu
- **Centralny rejestr ikon akcji i nowe ikony SVG (`icons/outline/`, `tileset_map_maker/ui/icons.py`):**
  - Dodano `IconFactory.ACTION_ICON_REGISTRY`, `resolve_svg_name()`, `resolve_action_svg_name()` oraz `get_action_icon()` jako jedno źródło prawdy dla przypisań ikon akcji.
  - Dodano 5 spójnych ikon wektorowych SVG 24×24 w stylu Tabler: `toolbar-customize.svg`, `pixel-editor.svg`, `export-tmx.svg`, `perf-hud.svg` oraz `update.svg`.
- **Usunięcie powtarzających się ikon na paskach, w menu i panelach (`main_window.py`, `toolbar_manager.py`, `brush_options_bar.py`, `tileset_palette_widget.py`, `paths_panel.py`, `map_canvas.py`, `preferences_dialog.py`, `update_dialog.py`):**
  - Usunięto konflikt powtarzających się kół zębatych: Preferencje aplikacji zachowują `settings` (koło zębate), Ustawienia mapy używają `map-edit`, Personalizacja paska `toolbar-customize`, Widoczność paska `eye`, Konfiguracja siatki tilesetu `slicer`, a opcje importu / wyświetlania / losowych wariantów `adjustments`.
  - Rozróżniono akcje eksportu (`export` PNG, `export-tmx` TMX, `file-zip` pakiet gry i ZIP tilesetu), nawigacji/projektu (`zoom_reset` vs `fit`, `open_last` `history` vs `open`), generatorów i pędzla (`terrain` vs `sparkles`, `dice` dla ziarna losowania, `pixel-editor` vs `pencil` dla zmiany nazwy, `move` dla trybu przeciągania paska), wskaźników HUD (`hud` vs `perf-hud`), nowego folderu tilesetów (`folder-plus`) oraz systemu aktualizacji (`update`).
- **Automatyczne testy spójności ikon (`tests/test_icon_consistency.py`):**
  - Dodano testy wykrywające identyczne pliki SVG, weryfikujące renderowanie we wszystkich 4 motywach wbudowanych, pilnujące braku niezamierzonych duplikatów ikon wśród wszystkich 42 elementów paska narzędzi oraz sprawdzające poprawność przetłumaczonych etykiet i tooltipów.

## [9.7.3] - 2026-12-14

### Naprawiono — Zawieszanie się `--smoke-test` w CI
- **Tryb `--smoke-test` w czystym środowisku CI (`tileset_map_maker/ui/main_window.py`):**
  - Wyłączono planowanie modalnego okna pierwszego uruchomienia (`show_onboarding`) podczas `--smoke-test`, eliminując zawieszanie się testu AppImage w GitHub Actions po 60 s (kod wyjścia `124`).

## [9.7.2] - 2026-12-14

### Naprawiono — Wykrywanie certyfikatów CA TLS w Linux AppImage (Auto-Updater)
- **Systemowe pakiety certyfikatów CA między dystrybucjami (`tileset_map_maker/core/updater/manager.py`):**
  - Naprawiono komunikat „Unable to reach GitHub. Check your internet connection.” w paczkach Linux AppImage zbudowanych na Ubuntu i uruchamianych na Arch/Garuda/Fedora/openSUSE, gdzie skompilowana ścieżka CA OpenSSL z Ubuntu nie istnieje i `ssl.create_default_context()` ładowało 0 certyfikatów CA.
  - Rozszerzono `_make_ssl_context()` o wykrywanie pustego magazynu CA i ładowanie systemowego pakietu certyfikatów hosta (`/etc/ssl/certs/ca-certificates.crt`, `/etc/ssl/cert.pem`, `/etc/pki/tls/certs/ca-bundle.crt` itd.) przy zachowaniu ścisłej weryfikacji `CERT_REQUIRED` i nazwy hosta oraz rozróżnianiu błędów TLS od trybu offline.
  - Dodano test regresji `test_ssl_context_resolves_system_ca_bundle_in_appimage_env` w `tests/test_auto_updater.py`.

## [9.7.1] - 2026-12-14

### Naprawiono — Kolizja przeciwległych krawędzi w wąskich kafelkach Paths
- **Geometryczna kompozycja przeciwległych krawędzi (`rpg_autotile.py`):**
  - Naprawiono kolizję szerokich przeciwległych krawędzi (np. dwóch pełnych równoległych kolumn zakończeń bali umieszczonych bezpośrednio obok siebie na jedno-kafelkowym słupku po prawej stronie wcięcia w ścianie), gdy pojedynczy kafelek odsłania obie przeciwległe strony (`not W i not E`, `not N i not S`, zakończenia z 3 odsłoniętymi stronami oraz izolowane kafelki z 4 stronami).
  - Dodano uniwersalną analizę rzeczywistej szerokości i podobieństwa krawędzi (`_analyze_opposing_borders()`) oraz bezskalową kompozycję 1:1 wąskich wariantów (`_compose_opposing_borders_tile()`) w `RPGAutotile.rebuild_atlas()`, która w pierwszej kolejności wykorzystuje kompatybilny wariant wąskiego kafelka (jeśli istnieje), zachowuje oba zewnętrzne kontury i wewnętrzne krawędzie przejścia bez rozciągania/rozmywania oraz utrzymuje czysty pas tekstury wewnętrznej, nie ingerując w materiały z cienkimi brzegami ani 4-stronne tereny z otoczeniem (`rim_balance`).
  - Dodano test regresji `test_opposing_wide_borders_in_narrow_tiles_do_not_collide_2x2_2x3_3x3` w `tests/test_paths_2x2_cohesive_synthesis.py` obejmujący źródła 2×2, 2×3 i 3×3 dla pasów poziomych/pionowych, zakończeń, wcięć i izolowanych kafelków.
- **Generator manifestu wydań w CI (`tileset_map_maker/core/updater/__init__.py`):**
  - Przełączono eksporty `installer` i `manager` w `tileset_map_maker/core/updater/__init__.py` na leniwe ładowanie (PEP 562 `__getattr__`), dzięki czemu `scripts/generate_update_manifest.py` działa w czystym środowisku Python 3.12 w GitHub Actions bez zainstalowanego `PyQt6`.

## [9.7.0] - 2026-12-14

### Dodano — Automatyczne aktualizacje przez GitHub Releases
- **Silnik automatycznych aktualizacji (`tileset_map_maker/core/updater/`):**
  - Asynchroniczne sprawdzanie wydań przez GitHub Releases API przy uruchomieniu, cyklicznie (co 6 godzin) oraz ręcznie, z porównywaniem wersji zgodnym z Semantic Versioning 2.0.0, domyślnie tylko stabilne wydania z opcjonalnym włączeniem wersji testowych (pre-release).
  - Automatyczny dobór pakietu pod system operacyjny i architekturę (`Windows-x86_64.exe`, `Linux-x86_64.AppImage`; pomijanie archiwów źródłowych) z białą listą zaufanych hostów HTTPS, weryfikacją certyfikatów TLS, obsługą trybu offline/timeoutów/limitów API, kontrolą wolnego miejsca na dysku i blokadą PID zapobiegającą równoległym aktualizacjom.
  - Wbudowana bez zewnętrznych zależności kryptograficzna weryfikacja podpisów **Ed25519** (RFC 8032) dla manifestu `update-manifest.json` + `update-manifest.json.sig` oraz weryfikacja sum kontrolnych **SHA-256** przed każdą instalacją.
  - Strumieniowe pobieranie w tle z obsługą wznawiania HTTP `Range`, obliczaniem prędkości i ETA, anulowaniem oraz ponawianiem.
  - Bezpieczna instalacja i rollback zależnie od platformy: na Linuksie atomowa podmiana AppImage (`os.replace`, `chmod 0o755`, jedna kopia `.bak`, komunikat dla katalogów tylko do odczytu bez `sudo`), na Windowsie skrypt pomocniczy `.cmd` czekający na zakończenie PID procesu z kopią `.bak`, rollbackiem i ponownym uruchomieniem, oraz potwierdzanie poprawnego startu czyszczące starą kopię `.bak`.
- **Interfejs i ochrona niezapisanych projektów (`UpdateDialog`, `PreferencesDialog`, `MainWindow`):**
  - Dodano zakładkę **Edycja → Preferencje → Aktualizacje** z 4 trybami pracy (*Pobieraj automatycznie i instaluj przy następnym uruchomieniu* [domyślny], *Pobieraj automatycznie i pytaj*, *Tylko powiadamiaj*, *Wyłącznie ręczne*), przełącznikiem wersji pre-release, statusem wersji/ostatniego sprawdzenia oraz ręcznymi akcjami.
  - Dodano pozycję **Pomoc → Sprawdź aktualizacje...**, nienachalny wskaźnik aktualizacji na pasku stanu oraz dwujęzyczne okno **UpdateDialog** ze zlokalizowaną listą zmian (EN/PL), paskiem postępu, prędkością/ETA i przyciskami akcji.
  - Natychmiastowe *Uruchom ponownie i zaktualizuj* przechodzi przez `MainWindow.close()`, dzięki czemu chroni niezapisane zmiany w projekcie (anulowanie zamknięcia przerywa restart i aktualizację).
- **Pipeline wydawniczy i weryfikacja:**
  - Dodano narzędzie `scripts/generate_update_manifest.py` (`--keygen` oraz generowanie i podpisywanie manifestu w CI) i zintegrowano publikację `update-manifest.json` (+ `.sig`) z `.github/workflows/build.yml`.
  - Dodano kompleksowe testy jednostkowe i end-to-end z lokalnym serwerem HTTP w `tests/test_auto_updater.py` (wektor RFC 8032 Ed25519, SemVer, wznawianie Range, odrzucanie niepoprawnych podpisów/sum, rate-limit, katalog tylko do odczytu, atomowa aktualizacja/rollback/potwierdzenie AppImage, generowanie skryptu Windows, dwujęzyczne okna dialogowe i ochrona niezapisanego projektu).

## [9.6.19] - 2026-12-14

### Naprawiono — Poziome ucięcia brzegów na górnych zakończeniach i zakrętach w Paths 3×3
- **Płynne domknięcie łuku narożnika zewnętrznego bez rozmycia (`rpg_autotile.py`):**
  - Naprawiono ostre poziome ucięcia brzegów na linii `y = ht-1 | ht` na górnych zakończeniach (`CAP_N`) i zakrętach (`BEND_SE`, `BEND_SW`) dla wysokich asymetrycznych łuków narożnych 3×3 (np. woda z 9 px górnym brzegiem w `terrain_summer (32×32)`), gdzie sztywne wycięcie `ht` wierszy ucinało dolną część łuku przed `y = ts - 1`, powodując nagły skok szerokości wody z `10 px` do `24 px`.
  - Dodano `_taper_corner_v()` w `synthesize_vx_ace_from_3x3()`, które dla uciętych łuków mapuje końcowe wiersze styku za pomocą oryginalnych wierszy źródłowych aż do właściwej krawędzi kafelka (`ts - 1` / `2*ts`) bez rozmywania i interpolacji kolorów, płynnie łącząc górną krawędź z bocznymi bez wpływu na już wyrównane narożniki.
  - Dodano test regresji `test_tall_asymmetric_top_cap_tapers_smoothly_without_horizontal_cut` w `tests/test_centered_path_sources.py`.

## [9.6.18] - 2026-12-14

### Naprawiono — Powielanie bocznych krawędzi na ścianach z belek i poziomych bali 2×2
- **Usunięcie aliasingu próbkowania w `is_cohesive_structured_2x2()` (`material_classifier.py`):**
  - Naprawiono błąd podpróbkowania w `is_cohesive_structured_2x2()`, gdzie `_cell_directional_energy()` z krokiem `step_x = w // 16` (`3 px` dla `48×48`) potrafiło przeskoczyć cienkie pionowe/poziome belki `1–6 px` na gładkim tynku (`gx = 0,00, gy = 0,00`), kierując pełne ściany 2×2 do awaryjnego `synthesize_vx_ace_from_2x2()` → `synthesize_vx_ace_from_3x3()` i powielając boczne belki/zakończenia bali w narożnikach wewnętrznych przy otworach.
  - Zastąpiono próbkowanie z krokiem dokładnym pomiarem gradientu co `1 px` w rdzeniu `2×2` oraz obniżono próg dla pełnych struktur 2D niebędących medalionami (`max_g >= 1,5`), dzięki czemu ściany z belek i poziomych bali korzystają z bezstratnej syntezy 1:1 `synthesize_cohesive_2x2_surface()` bez powielania bocznych krawędzi.
  - Dodano test regresji `test_2x2_timber_and_horizontal_log_walls_never_duplicate_side_edges` w `tests/test_paths_2x2_cohesive_synthesis.py`.

## [9.6.17] - 2026-12-14

### Naprawiono — Wspólny układ współrzędnych zakończeń/narożników oraz ciągłość brzegów na zakrętach w Paths 3×3
- **Sprzężone wyrównanie narożników `(cx_l, cx_r, cy_t, cy_b)` (`rpg_autotile.py`):**
  - Zastąpiono niezależne przesuwanie każdego narożnika w `synthesize_vx_ace_from_3x3()` wspólną optymalizacją współrzędnych `cx_l` (TL+BL), `cx_r` (TR+BR), `cy_t` (TL+TR) i `cy_b` (BL+BR), eliminując uskoki `4–5 px` w połowie zakończeń (`CAP_W`, `CAP_E`, `CAP_N`, `CAP_S`) oraz wyspy `1×1`.
- **Ciągłość warstwy brzegu na narożnikach wewnętrznych (`rpg_autotile.py`):**
  - Zabezpieczono `_build_radial_inner_quads()` przed przebijaniem pikseli wnętrza przez strefę brzegu pośredniego (`r_outer > 1.0`, `r_norm <= 0.95`) na zakrętach i narożnikach wewnętrznych.
- **Automatyczna walidacja kompatybilności granic wariantów (`test_centered_path_sources.py`):**
  - Dodano test `test_variant_boundary_compatibility_across_caps_bends_and_junctions` sprawdzający ciągłość granic między wszystkimi 4 zakończeniami, zakrętami, prostymi odcinkami i rozgałęzieniami T.

## [9.6.16] - 2026-12-14

### Naprawiono — Rozpoznawanie dwukierunkowych powierzchni 2×2 i eliminacja artefaktów na narożnikach
- **Wykrywanie pełnych dwukierunkowych powierzchni 2×2 (`material_classifier.py`):**
  - Naprawiono błędne odrzucanie przez `is_cohesive_structured_2x2()` pełnych dwukierunkowych powierzchni 2×2 z wyraźną strukturą w obu osiach X i Y (np. dachy z pionowymi grzbietami i poziomymi dachówkami z arkuszy A3, ściany z belkami czy cegły, gdzie `anisotropy < 1,65`, a ręczne cieniowanie nie ma ścisłego całkowitego okresu). Dotychczas takie grafiki trafiały do awaryjnego `synthesize_vx_ace_from_2x2()`, które przesuwało wszystkie 4 narożniki i tworzyło prostokątne przesunięte bloki nawet na zwykłym prostokącie.
  - Dodano uniwersalny warunek dla pełnych struktur 2D (`min_g >= 3,5`, `max_g >= 4,5`, brak jednolitego kołnierza tła i nie-zamknięty pierścień `_is_closed_2x2_patch`), kierując je bezpośrednio do bezstratnej syntezy 1:1 `synthesize_cohesive_2x2_surface()` przy pełnym zachowaniu organicznych medalionów 2×2.
  - Dodano test regresji `test_bidirectional_2x2_tiled_roof_uses_cohesive_1to1_without_corner_artifacts` w `tests/test_paths_2x2_cohesive_synthesis.py`.

## [9.6.15] - 2026-12-14

### Naprawiono — Ciągłość dwuwarstwowych narożników wewnętrznych w Paths 3×3
- **Płynne asymetryczne narożniki wewnętrzne dla wielowarstwowych brzegów (`rpg_autotile.py`):**
  - Naprawiono ukośne załamania i nagłe ucinanie brzegów pośrednich na narożnikach wewnętrznych w `_build_radial_inner_quads()`, gdy sąsiadujące krawędzie pozioma i pionowa mają różne proporcje otoczenia do brzegu (np. `2 px` trawy + `9 px` brzegu na górze wobec `2 px` trawy + `3 px` brzegu po bokach).
  - Zastąpiono jednopromieniowe próbkowanie na krawędziach wielowarstwowych dokładnym dwuwarstwowym mapowaniem eliptycznym (`r_outer` dla otoczenia, `band_t` w zakresie `[ox..rx]` / `[oy..ry]` dla warstwy pośredniej) wraz z zabezpieczeniem przed przenikaniem pojedynczych pikseli tła do strefy brzegu — zapewniając ciągłe przejście otoczenie → brzeg → wnętrze na wszystkich 4 orientacjach narożników wewnętrznych bez wpływu na tekstury jednowarstwowe.
  - Rozszerzono `test_asymmetric_multilayer_3x3_preserves_full_intermediate_banks` w `tests/test_centered_path_sources.py` o weryfikację wszystkich 4 narożników wewnętrznych.

## [9.6.14] - 2026-12-14

### Naprawiono — Zachowanie asymetrycznych wielowarstwowych krawędzi i brzegów w Paths 3×3
- **Niezależne dla każdej strony wykrywanie zewnętrznego tła i ograniczenie przycinania (`rpg_autotile.py`):**
  - Naprawiono nadmierne przycinanie wielowarstwowych krawędzi i brzegów w `synthesize_vx_ace_from_3x3()` (widoczne m.in. na wodzie z brzegiem ziemnym lub pianą w `terrain_summer (32×32)`), gdzie `_calc_shift()` przesuwało wycinek w głąb krawędzi pośredniej, a `is_outer()` błędnie zaliczało brązowy brzeg do zewnętrznej trawy.
  - Dodano `is_strict_outer` w `_analyze_patch_materials()` (odległość RGB + chromatyczności do właściwego tła) oraz niezależne dla każdej z 4 stron ograniczanie przesunięcia (`st`, `sb`, `sl`, `sr`): strony z warstwą pośrednią (`>= 3 px`) zachowują teraz pełną strukturę brzegu i proporcjonalny margines otoczenia przy zachowaniu szerokości wnętrza, bez wymuszania symetrii i bez wpływu na jednowarstwowe tekstury.
  - Dodano test regresji `test_asymmetric_multilayer_3x3_preserves_full_intermediate_banks` w `tests/test_centered_path_sources.py`.

## [9.6.13] - 2026-12-14

### Naprawiono — Ucięte zaokrąglone narożniki zewnętrzne w ścieżkach 3×3
- **Dopasowanie wycinania narożników zewnętrznych do sąsiadujących krawędzi (`rpg_autotile.py`):**
  - Naprawiono schodkowe przycinanie zaokrąglonych/nieregularnych narożników zewnętrznych w `synthesize_vx_ace_from_3x3()` (widoczne m.in. w `terrain_summer (32×32)` dla trawy na ciemnym i jasnym piasku), gdzie sztywne wycinanie w punkcie `(sl, st)` ucinało łuk narożnika względem przesuniętych krawędzi o `4–9 px`.
  - Dodano uniwersalne dopasowanie sylwetki wycinanego narożnika (`_align_outer_corner`) dla wszystkich 4 narożników (`q_tl`, `q_tr`, `q_bl`, `q_br`) wewnątrz źródłowych kafelków narożnych 3×3 względem sąsiadujących krawędzi poziomych i pionowych — bez rozmywania, interpolacji ani sztucznych pikseli, zmniejszając niezgodność krawędzi na trawie w `terrain_summer.png` z `~48 px` do **`1 px` łącznie na wszystkich 4 narożnikach** (`TL=0, TR=1, BL=0, BR=0`).
  - Dodano test regresji `test_rounded_3x3_outer_corners_align_without_stepped_clipping` w `tests/test_centered_path_sources.py`.

## [9.6.12] - 2026-12-14

### Naprawiono — Zachowanie szczegółowości 3×3 z pustym środkiem na jasnych tłach w Paths
- **Wyeliminowanie błędnego spłaszczania `_sweep_path_cap` na jasnych tłach (`rpg_autotile.py`):**
  - Zdiagnozowano przyczynę rozbieżności między identycznymi zestawami trawy 3×3 z pustym środkiem w `terrain_summer (32×32)` — trawa na ciemnym piasku (`contrast = 0,175`) przechodziła przez pełny potok syntezy 3×3, natomiast trawa na jasnym piasku (`contrast = 0,482 >= 0,35`) była bezwarunkowo kierowana do `_sweep_path_cap()`, co powodowało utratę detali, sztuczne poziome pasy i zbyt jednolitą powierzchnię.
  - Dodano uniwersalny warunek geometryczny `_is_flat_concentric_ring()`, dzięki któremu `_sweep_path_cap()` uruchamia się wyłącznie dla gładkich, jednolitych koncentrycznych pierścieni (`< 5%` zmienności stycznej i jednolitych zewnętrznych narożników), a wszystkie szczegółowe tekstury 3×3 zachowują pełną szczegółowość niezależnie od jasności i kontrastu tła.
  - Zweryfikowano na `terrain_summer.png` pełną zgodność szczegółowości trawy na jasnym i ciemnym piasku (`5` odcieni i `181` przejść pikseli vs `171` na ciemnym piasku, zamiast wcześniejszych `2` odcieni i `28` przejść) przy `51/51` przechodzących testach Paths oraz dodano test regresji `test_empty_3x3_organic_ring_is_invariant_to_background_brightness` w `tests/test_centered_path_sources.py`.

## [9.6.11] - 2026-12-14

### Naprawiono — Wewnętrzne narożniki i prostokątne artefakty w generatorze Paths 2×2
- **Wyrównanie fazy narożników wewnętrznych VX Ace (`material_classifier.py`):**
  - Naprawiono diagonalną zamianę ćwiartek o pół kafelka w `synthesize_cohesive_2x2_surface()`, przez którą narożniki wewnętrzne `(2,0)`, `(3,0)`, `(2,1)`, `(3,1)` pobierały fragmenty `q11/q21/q12/q22` zamiast odpowiadających im fazą ćwiartek `QUAD_CENTER` z `SUBTILES_VX_ACE` (`q22/q12/q21/q11`), co powodowało widoczne prostokątne przesunięte wstawki po obu stronach wcięć.
  - Zastąpiono bezwarunkowe stemplowanie prostokąta `4×4` z zewnętrznych narożników funkcją `_measure_uniform_perimeter_outline()`, dzięki czemu tekstury kierunkowe i okresowe bez jednolitego czterostronnego obramowania (np. drewniane bale, dachy, deski, dachówki) zachowują w 100% ciągły, niezmodyfikowany wzór na wszystkich 4 orientacjach narożników wewnętrznych, wcięciach U/L/T i otworach, a kafelki z jednolitą ramką zachowują dokładny cienki narożnik `1–2 px`.
  - Rozszerzono pikselowe testy graficzne w `tests/test_paths_2x2_cohesive_synthesis.py` dla 7 rozmiarów kafelków (`16×16`–`64×64`, `32×48`, `48×32`), okresów niepodzielnych przez rozmiar kafelka, wcięć U oraz usuwania kafelków.

## [9.6.10] - 2026-12-14

### Naprawiono — Interfejs generatora Paths, synchronizacja zaznaczenia i strzałki kontrolek numerycznych
- **Globalne strzałki `QSpinBox` / `QDoubleSpinBox` (`theme_manager.py`):**
  - Zastąpiono nieobsługiwany przez Qt QSS trik z obramowaniami CSS (`width: 0px; border-left/right: transparent`) — który powodował wyświetlanie małych kwadratów zamiast strzałek góra/dół w kontrolkach Brush Size, Path Width, ustawieniach animacji i oknie Ustawień — cache'owanymi, wygładzonymi ikonami trójkątów PNG 24×24 renderowanymi przez `QPainter` w kolorach aktywnego motywu (`text_primary`, `text_disabled`, `icon_active`), z zachowaniem poprawnych wymiarów na Windowsie 10/11 i ostrości HiDPI bez zależności od wtyczki QtSvg.
- **Responsywność, placeholdery i kontrast okna Paths Generator (`path_generator_dialog.py`):**
  - Naprawiono nieuzupełnione zmienne `{w}`, `{h}`, `{tw}`, `{th}`, `{cols}`, `{rows}`, `{count}` w `lbl_tileset_info` (przekazywano `total=` zamiast `count=` do `tr("path_gen.tileset_info", ...)`).
  - Wyeliminowano ucinanie etykiet i kontrolek po lewej stronie poprzez przeniesienie `lbl_tileset_info` do osobnego zawijanego wiersza, ustawienie minimalnej szerokości lewego panelu (`380 px`) i zablokowanie zwijania paneli splittera, wyrównanie etykiet `QFormLayout` do lewej z `ExpandingFieldsGrow`, ustawienie `AdjustToMinimumContentsLengthWithIcon` na wszystkich listach `QComboBox` w lewym panelu oraz ukrywanie szczegółów animacji, gdy animacja jest wyłączona.
  - Poprawiono kontrast tekstów diagnostycznych w ciemnych i jasnych motywach (`text_primary` + akcentowa lewa krawędź w `detectedBadge` oraz kolory semantyczne dostosowane do jasności motywu w etykietach walidacji animacji).
- **Synchronizacja zaznaczenia w generatorze Paths (`path_generator_dialog.py`):**
  - Zapewniono pełne czyszczenie nieaktualnego cache analizy/syntezy/wariantów i reset wyboru wykrytej grupy przy zmianie tilesetu lub zaznaczenia, dzięki czemu generator zawsze pracuje na aktualnie zaznaczonej grafice.
  - Dodano testy regresji w `tests/test_paths_ui_and_spinbox_arrows.py`.

## [9.6.9] - 2026-12-14

### Naprawiono — Uniwersalny generator Paths dla spójnych obszarów 2×2
- **Spójna synteza 2×2 → 2×3 VX Ace dla wzorów kierunkowych i okresowych (`material_classifier.py`, `rpg_autotile.py`):**
  - Rozszerzono `_axis_pattern()` o wykrywanie przybliżonej okresowości RGB SAD (dla ręcznie rysowanego pixel artu z subtelnym cieniowaniem) oraz dodano uniwersalne, oparte wyłącznie na pikselach `is_cohesive_structured_2x2()` i `synthesize_cohesive_2x2_surface()` bez dodawania nowych kategorii materiałów ani dodatkowych ustawień.
  - Zaznaczenia 2×2 o wyraźnym kierunku lub okresowym wzorze (np. drewniane dachy, deski, dachówki, cegły, także prostokątne `32×48` i `48×48`) mapują się teraz bezpośrednio 1:1 na blok 4×4 VX Ace — bez przesunięcia fazy o pół kafelka, bez zniekształceń `_tri_wave`, bez rozmycia i bez powielania zakończeń wewnątrz powierzchni, z czystymi narożnikami wewnętrznymi.
  - Zachowano pełną zgodność z organicznymi kompozycjami 2×2 (`synthesize_vx_ace_from_2x2`) oraz dodano testy regresji `tests/test_paths_2x2_cohesive_synthesis.py`.

## [9.6.8] - 2026-12-14

### Wydajność — Przyrostowe odświeżanie minimapy dla Undo/Redo i Edytora pikselowego
- **Wyeliminowanie zbędnych pełnych przebudów minimapy (`MainWindow` i `MinimapWidget`):**
  - Dodano `MinimapWidget.request_incremental_refresh()` oraz liczniki `full_rebuilds` / `partial_updates` / `last_updated_blocks`, a następnie skierowano Undo/Redo kafelków (`_on_history_changed`) oraz lokalne edycje mapy z Edytora pikselowego (`open_pixel_editor_for_map`) na przyrostowe aktualizacje brudnych chunków zamiast pełnego `invalidate()`.
  - Zweryfikowano na mapie `2048×2048`, że edycja pojedynczego kafelka oraz odległych kafelków powoduje `0` pełnych przebudów i trwa **`0,29 ms` (mediana)** względem `1013,35 ms` dla pełnej przebudowy (**~3500× szybciej**), z 100% zgodnością pikseli względem pełnego renderowania referencyjnego.
  - Dodano test `test_2048x2048_single_tile_and_distant_edits_incremental_parity` w `tests/test_minimap_cache.py`.

## [9.6.7] - 2026-12-14

### Wydajność — Odroczone odświeżanie minimapy po zakończeniu pociągnięcia
- **Wstrzymanie renderowania minimapy podczas ciągłego malowania (`MapCanvas` i `MinimapWidget`):**
  - Dodano sygnały cyklu życia edycji `edit_stroke_started` / `edit_stroke_finished` w `MapCanvas` obejmujące wszystkie narzędzia ciągłe (Pędzel, Gumka, Paths, Stemple, Randomizer, Animowane kafelki, usuwanie PPM) oraz jednorazowe (Flood Fill, Różdżka), z pełnym zabezpieczeniem przy `mouseReleaseEvent`, `focusOutEvent`, `leaveEvent`, `set_tool`, `set_project` i `Escape`.
  - `MinimapWidget` wstrzymuje renderowanie obrazu mapy na czas pociągnięcia (`0` renderów w trakcie malowania) przy zachowaniu płynnej aktualizacji prostokąta widoku kamery, a po puszczeniu przycisku myszy wykonuje **jedną zbiorczą aktualizację zmienionych regionów** — skracając czas klatki ciągłego malowania 5×5 na mapie 256×256 (5L) z widoczną minimapą z `4,18 ms` do **`1,58 ms` (`p95 = 2,08 ms`, 2,6× szybciej)** + pojedyncze odświeżenie `3,24 ms` po zakończeniu ruchu.
  - Dodano test w `tests/test_minimap_cache.py` weryfikujący `0` wywołań renderowania minimapy w trakcie pociągnięcia, `1` wywołanie po puszczeniu przycisku oraz bezpieczeństwo anulowania operacji.

## [9.6.6] - 2026-12-14

### Naprawiono — Odświeżanie sąsiedztwa Paths w przyrostowym ChunkCache
- **Brak `layer.bump_revision()` przy aktualizacji istniejących sąsiadów Paths (`paths/renderer.py`, `autotile_engine.py`, `object_tool.py`):**
  - Naprawiono regresję, w której `PathMapRenderer.commit_placements()`, `AutoTileEngine.update_rpg_tile_at()` oraz `AutoTileEngine.apply_rpg_autotile_stroke()` modyfikowały istniejące sąsiednie kafelki ścieżek w miejscu (`source_x`/`source_y`/`asset_id`) bez wywołania `layer.bump_revision(col, row)` — powodowało to pozostawanie nieaktualnych, rozłączonych wariantów w `ChunkCache` (szczególnie na granicach chunków 16×16) aż do późniejszej przebudowy.
  - Dodano inkrementację `layer._revision` w `ObjectTransformCommand` i `MultiObjectTransformCommand`, aby `MapCanvas._viewport_cache` natychmiast odświeżał się przy Undo/Redo obiektów.
  - Dodano testy regresji `tests/test_paths_incremental_render_regression.py` weryfikujące zgodność pikseli 1:1 między renderowaniem przyrostowym a pełnym referencyjnym na granicach chunków 16×16, podczas malowania, usuwania, Undo/Redo, zoomowania, dla `32×32`/`48×48`, `.tmmap` oraz Rust Core i Python Fallback.

## [9.6.5] - 2026-12-14

### Wydajność i stabilność — LOD ChunkCache (nearest-neighbor), weryfikacja pamięci i wycieków
- **Wielopoziomowy LOD `ChunkCache` (`RenderEngine`):**
  - Dodano automatyczne chunki LOD `2×` (`zoom ≤ 0.55`) i `4×` (`zoom ≤ 0.28`) z ostrym skalowaniem nearest-neighbor (`FastTransformation`), wyprowadzane z gotowych chunków 1× — wyeliminowano przycięcia podczas oddalania i przesuwania dla wszystkich rozmiarów kafelków (`16×16`–`64×64`):
    - `Zoom 25–200%` (256×256 5L): `p95` spadło ze `130,30 ms` do **`4,61 ms`** (`p99 = 4,66 ms`, **28× szybciej**).
    - `Pan 50%` (256×256 5L, 32 px): `p95 = 3,46 ms`, `p99 = 3,47 ms` (**4,2× szybciej** vs `14,55 ms`).
    - `Pan 50%` (128×128 5L, 48 px): `p95 = 3,73 ms`, `p99 = 3,78 ms` (**5,4× szybciej** vs `20,36 ms`).
- **Zwalnianie bufora widoku i audyt pamięci/wycieków:**
  - Dodano natychmiastowe zwalnianie `MapCanvas._viewport_cache` w `set_project()`.
  - Zweryfikowano brak wycieków pamięci w 30 kolejnych cyklach otwierania/zamykania projektu (`119,10 → 119,57 MB` RSS otwarty; `30,46 → 29,38 MB` USS po zamknięciu) oraz potwierdzono koszt izolowanej mapy `512×512` (2L) na poziomie **`283,59 MB` RSS / `256,74 MB` PSS / `254,64 MB` USS** (`-64%` względem `v9.4.0`).

## [9.6.4] - 2026-12-14

### Wydajność — Płynność głównego obszaru edycji (Map Canvas) i eliminacja thrashingu ChunkCache
- **Złożony bufor widoku (`MapCanvas._viewport_cache`):**
  - Oddzielono statyczną zawartość mapy i siatki od elementów interaktywnych (podgląd pędzla, gumki, stempla, zaznaczenie, HUD) za pomocą bufora `QPixmap` z obsługą DPI — skrócono czas klatki podczas poruszania kursorem na mapie 256×256 (5L) z `3,06–232,68 ms` do **`0,22 ms` (>4000 FPS, brak opóźnień na monitorach 144/165 Hz)**.
- **Ochrona przed thrashingiem `ChunkCache` (`RenderEngine`):**
  - Zwiększono limit `ChunkCache` z `96 MB` do `256 MB` i dodano wielowarstwową ochronę przed wywłaszczaniem chunków w obrębie jednej klatki — wyeliminowano spadki do 4–11 FPS podczas przesuwania i zoomowania 5-warstwowych map `32×32` i `48×48` (`89,80 ms → 4,92 ms`, **203 FPS** przy pan `0.5×`; `4,43 ms`, **226 FPS** dla tilesetów `48×48`).
- **Kafelkowany pędzel szachownicy i wsadowa siatka (`RenderEngine`):**
  - Zastąpiono zagnieżdżoną pętlę Pythona w `draw_checkerboard` (7200–28 800 wywołań `drawRect` przy oddaleniu) jednym wywołaniem `fillRect` z kafelkowanym `QBrush(QPixmap)`, zgrupowano linie siatki w pojedyncze `painter.drawLines()` z pomijaniem gęstej siatki poniżej `4 px/kafelek` oraz ograniczono emisję sygnału `cursor_moved` do zmian kafelka.

## [9.6.3] - 2026-12-14

### Naprawiono
- **Minimapa: grupy warstw, cykl życia panelu pływającego/zakładkowego i puste regiony (`MinimapWidget`):**
  - Uwzględniono efektywną widoczność i krycie grup warstw (`project.get_effective_visible` / `get_effective_opacity`) w kluczu układu minimapy, dzięki czemu przełączanie widoczności grupy natychmiast odświeża podgląd.
  - Wyeliminowano mignięcie pustego obrazu po `invalidate()` na widocznym panelu, naprawiono wyścigi uruchamiania timera `visibilityChanged` / `isVisible()` przy przełączaniu zakładek i odłączaniu panelu na drugi monitor (`set_panel_visible`, `resizeEvent`, zabezpieczenie w `paintEvent`) oraz dodano ochronę przed pustymi prostokątami w `_queue_damage()`.
  - Rozszerzono `tests/test_minimap_cache.py` o testy grup warstw, ciągłego malowania/usuwania pędzlem 5×5 i odłączonego panelu `QDockWidget` zweryfikowane na Rust Core i Python Fallback.

## [9.6.2] - 2026-12-14

### Naprawiono

- Minimapa odświeża się po malowaniu, usuwaniu kafelków, cofnięciu edycji i przełączeniu mapy. Otwarcie, zaimportowanie lub przeciągnięcie przenośnego projektu `.tmmap` do edytora podłącza panel do wczytanej mapy i jej tekstur.

### Wydajność

- Minimapa przechowuje podgląd w zmniejszonej rozdzielczości i grupuje odświeżanie zmienionych regionów. Przesuwanie mapy i zmiana powiększenia aktualizują prostokąt kamery niezależnie od obrazu. Ukrycie panelu wstrzymuje renderowanie podglądu.
- Płótno zapamiętuje animacje napotkane podczas rysowania, dzięki czemu zegar animacji pomija skanowanie całej mapy.

## [9.6.1] - 2026-12-14

### Końcowe optymalizacje wydajności, usunięcie regresji i uporządkowanie repozytorium
- **Zero-copy Flood Fill i Różdżka w Rust (`grid_flood_fill_u8`):**
  - Dodano zero-copy `grid_flood_fill_u8(&[u8], w, h, col, row) -> (coords, min_c, min_r, max_c, max_r)` w Rust Core (`tmm_native`), eliminując konwersję `Vec<i32>` dla 65 536 elementów oraz 4 przebiegi generatorów Pythona dla bounding-boxa — `wand_select_256x256` przyspieszyło z `98,39 ms` do **`76,50 ms`** (`-22%` względem v9.5.0, szybciej niż v9.4.0).
- **Leniwe sloty `MapItem` (`_id`, `_properties`, `_property_types`) oraz szybki `TileFillCommand`:**
  - Wyeliminowano 32 768 pustych słowników i 16 384 alokacji stringów na każde wypełnienie 128×128 oraz zbędne budowanie `before_non_empty` przy Redo i przeliczanie chunków po bounding-boxie — `map_flood_fill_128x128_e2e` spadło ze `113,60 ms` do **`73,39 ms` (`-35%`)**, `map_flood_fill_128x128_undo_redo` z `92,18 ms` do **`48,78 ms` (`-47%`)**, szczytowy RSS/PSS dla `256×256` (10L) z `554,5 MB` do **`418,4 MB` RSS (`391,4 MB` PSS, `-25%`)**, a izolowany `512×512` (2L) z `389,3 MB` do **`292,7 MB` RSS (`262,6 MB` PSS)**.
- **Uporządkowanie repozytorium i dokumentacji:**
  - Zakończono zasadniczą migrację do Rust oraz usunięto zakończoną mapę drogową (`PERFORMANCE_ROADMAP.md`, `PERFORMANCE_ROADMAP.pl.md`) i przestarzałe skrypty/zrzuty benchmarków (`benchmarks/run_benchmarks.py`, `benchmarks/run_benchmarks_v2.py`, `after_v9.0.0.json`, `v2_python_fallback.json`, `v3_python_v9.5.0.json`), aktualizując `README.md`, `README.pl.md` i `build.py`.

## [9.6.0] - 2026-12-14

### Przenośny format projektu `.tmmap` v2, ścieżki wieloplatformowe i odzyskiwanie brakujących zasobów
- **Samowystarczalny przenośny kontener `.tmmap` v2 (`ProjectIO`):**
  - Projekty `.tmmap` są teraz zapisywane atomowo jako archiwum ZIP (`manifest.json` + zdeduplikowane po SHA-256 zasoby `resources/sha256_<digest><ext>`), osadzając wszystkie tilesety, ścieżki (`RPGAutotile`), animowane sprite'y, stemple projektu, `pixel_edits` oraz wiele map w jednym przenośnym pliku, który otwiera się identycznie po przeniesieniu między Windowsem i Linuksem lub usunięciu oryginalnego folderu z grafikami.
- **Leniwe strumieniowanie zasobów osadzonych (`EmbeddedResourceProvider` i `AssetManager`):**
  - Osadzone obrazy PNG są dekodowane dopiero na żądanie podczas renderowania (`QPixmap.loadFromData` + fallback PIL) bez ładowania całego archiwum do RAM przy otwieraniu, z pełną walidacją ZIP przed path traversal, symlinkami i przekroczeniem limitów rozmiaru.
- **Wieloplatformowe rozwiązywanie ścieżek (`external_formats.py` i `models/asset.py`):**
  - Naprawiono błędne traktowanie ścieżek Windows (`C:\...`, `\\serwer\...`) oraz względnych separatorów `\` jako dosłownych nazw plików pod Linuksem, dodając również wyszukiwanie niewrażliwe na wielkość liter.
- **Kompatybilność wsteczna ze starszym formatem `.tmmap` v1:**
  - Aplikacja automatycznie wykrywa i otwiera starsze projekty `.tmmap` v1 w czystym formacie JSON bez nadpisywania oryginalnego pliku.
- **Okno odzyskiwania brakujących zasobów (`MissingResourcesDialog`):**
  - Dodano dwujęzyczne (`EN`/`PL`) okno brakujących zasobów z ręcznym wskazywaniem plików, rekurencyjnym skanowaniem folderów (dopasowanie po SHA-256 → nazwa + wymiary pikseli → ręczne potwierdzenie przypadków niejednoznacznych), natychmiastowym odświeżeniem mapy/Ścieżek/Minimapy oraz ostrzeżeniem przed zapisem projektu z brakującymi zasobami.
- **Kolejność inicjalizacji i odświeżania po otwarciu projektu (`MainWindow.open_project`):**
  - Naprawiono nieczyszczony cache chunków `RenderEngine`, nieodświeżany panel `PathsPanel` oraz pozostałości `rpg_autotiles` z poprzedniego projektu.

## [9.5.0] - 2026-12-14

### Optymalizacje wydajności — Podział static/dynamic w ChunkCache, częściowy patch in-place i szybki cold build
- **Rozdzielenie kafelków statycznych i animowanych w `ChunkCache`:**
  - Kafelki statyczne w chunku 16×16 pozostają w cache `QPixmap` nawet obok animowanych obiektów — skrócono renderowanie 50 widocznych animowanych obiektów na 256×256 z `42,95 ms` do **`6,78 ms` (147 FPS)** oraz 100 animowanych obiektów do **`11,69 ms` (85 FPS)**.
- **Częściowa aktualizacja brudnych kafelków in-place (`Layer._dirty_cells`):**
  - Edycje ≤ 24 kafelków w chunku aktualizują wyłącznie zmienione kratki bezpośrednio na istniejącym `QPixmap` — skrócono czas aktualizacji 1 kafelka z `16,44–19,06 ms` do **`3,06–4,98 ms` (>200 FPS podczas malowania)**.
- **Szybka ścieżka budowania statycznych chunków (`_draw_static_item_fast`):**
  - Dodano lokalny cache `QPixmap` i całkowitoliczbowe `drawPixmap` — przyspieszono cold rendering **~2,5×** (`406 ms → 173,1 ms` dla 128×128 5L; `874 ms → 344,4 ms` dla 256×256 10L).
- **Zwarty `TileFillCommand` i `Layer.fill_uniform_coords()`:**
  - Wyeliminowano pośrednie słowniki 16 384 wpisów przy wypełnianiu wiadrem — `map_flood_fill_128x128_e2e` spadło do **`113,6 ms`** i **`9,38 MB`** sterty Pythona (**9,8× szybciej i -81% sterty Pythona vs `v8.0.2`**).
- **Izolowane testy pamięci i benchmarki v3 (`benchmarks/run_benchmarks_v3.py`):**
  - Potwierdzono brak wycieków pamięci w 3 cyklach otwierania/zamykania projektu (`140,1 MB → 70,0 MB` RSS), realny koszt `512×512` (2L: `389,3 MB` → `76,1 MB` po zamknięciu) oraz skalowanie 50–1000 animowanych obiektów.

## [9.4.0] - 2026-12-14

### Optymalizacje wydajności i rygorystyczny zestaw benchmarków v2
- **`MapItem.__slots__`, szybkie monotoniczne ID i wsadowe oznaczanie brudnych chunków:**
  - Dodano `__slots__` oraz szybki generator `_next_item_id()` w `MapItem`, a także `Layer.set_tiles_batch()` wpięte w `FillTool` i `TileBatchCommand` — zmniejszając stertę Pythona w `map_flood_fill_128x128` z `26,7 MB` do **`14,5 MB`** (`-70%` względem `v8.0.2`) i czas do **`245 ms`** (`4,5×` szybciej niż `v8.0.2`), przy Undo+Redo 16 384 kafelków w **`83,9 ms`**.
- **Przyspieszona Różdżka (`WandTool`) w Rust:**
  - Podpięto `tmm_native.grid_flood_fill_i32` do `WandTool`, przyspieszając zaznaczanie obszaru 256×256 **4,4×** (`372,5 ms` → `84,7 ms`).
- **Dostrojenie rozmiaru chunka `ChunkCache` (`16×16` kafelków/chunk):**
  - Zmieniono `CHUNK_SIZE` z `32×32` na **`16×16`**, skracając czas przebudowy po edycji 1 kafelka z `58,2 ms` do **`16,44 ms` (60+ FPS podczas malowania)** oraz 50 animowanych obiektów na 256×256 z `114,2 ms` do **`42,95 ms`**.
- **Rygorystyczny zestaw benchmarków v2 (`benchmarks/run_benchmarks_v2.py`) i pomiar PSS:**
  - Dodano oddzielne pomiary cold/warm/dirty, pamięć całego procesu **VmRSS i PSS** (`PerformanceMetrics.process_pss_mb()`), porównanie Rust vs Python fallback oraz testy skalowalności (`512×512`, `1024×1024`, `2048×2048`), udokumentowane w `PERFORMANCE_ROADMAP.md` / `PERFORMANCE_ROADMAP.pl.md`.

## [9.3.0] - 2026-12-14

### Nowości — Wybór wielu warstw przy eksporcie kafelków i nakładek
- **Dowolny wybór wielu warstw (`layer_mode='selected_layers'`):**
  - Dodano `_resolve_layers_to_render()` w `tileset_exporter.py` obsługujące tryby `Wszystkie widoczne warstwy`, `Aktywna / pojedyncza warstwa` oraz `Wybrane warstwy` (dowolna kombinacja warstw, w tym niesąsiadujących oraz ręcznie zaznaczonych warstw ukrytych) łączone ściśle w oryginalnej kolejności mapy z zachowaniem krycia, kanału alfa, transformacji, `pixel_edits` i bieżącej klatki animacji — bez modyfikowania stanu warstw w projekcie.
  - Pełna współpraca z trybami **Oddzielne kafelki** (np. 12 kafelków × 3 warstwy → 12 połączonych plików PNG) oraz **Jeden obraz** (12 kafelków × 3 warstwy → 1 gotowa nakładka PNG).
- **Uporządkowane 4-sekcyjne okno eksportowania (`ExportSelectedTilesDialog`):**
  - Podzielono okno na sekcje: **Tryb eksportowania**, **Warstwy do eksportu**, **Miejsce zapisu i nazewnictwo** oraz **Podgląd eksportu** (z odświeżanym z debouncingiem podglądem uwzględniającym wyłącznie wybrane warstwy).
  - Dodano listę warstw z checkboxami i statusem widoczności, licznik wybranych warstw, przyciski **Zaznacz wszystko**, **Odznacz wszystko**, **Zaznacz widoczne**, **Odwróć**, blokadę eksportu przy 0 wybranych warstw oraz zapamiętywanie wybranych warstw po stabilnym ID w obrębie projektu.

## [9.2.0] - 2026-12-14

### Nowości — Tryby eksportowania kafelków (`Oddzielne kafelki` / `Jeden obraz`)
- **Eksport jako jeden połączony obraz PNG (`export_mode='single_image'`):**
  - Rozbudowano wspólny eksporter kafelków (`tileset_exporter.py`: `export_map_selected_tiles`, `export_tileset_single_image`, `render_map_selection_image`) o wybór **Trybu eksportowania**: **Oddzielne kafelki** (dotychczasowy eksport do folderu lub ZIP) oraz **Jeden obraz** (jeden bezstratny plik PNG zachowujący oryginalne rozmieszczenie przestrzenne kafelków bez siatki, marginesów i odstępów).
  - Obsługuje prostokątne kafelki, nieregularne zaznaczenia (niezaznaczone miejsca pozostają przezroczyste), eksport wybranej warstwy oraz wszystkich widocznych warstw połączonych, obroty/odbicia, lokalne modyfikacje `pixel_edits` oraz bieżącą klatkę animacji — bez renderowania całej mapy.
- **Wspólne okno eksportowania dla mapy i Podglądu tilesetu (`ExportSelectedTilesDialog`):**
  - Dodano wybór trybu (`Oddzielne kafelki` / `Jeden obraz`), automatycznie aktualizowane informacje o liczbie plików i wymiarach grafiki, kompaktowy podgląd eksportowanego obrazu, bezpośredni zapis pojedynczego pliku PNG (bez ZIP) oraz zapamiętywanie ostatnio wybranego trybu.
  - Podpięto `ExportSelectedTilesDialog.for_tileset()` do eksportu z `Podglądu tilesetu` (w tym nowej akcji **Eksportuj zaznaczone kafelki...** w menu kontekstowym) oraz z `Biblioteki tilesetów`.

## [9.1.1] - 2026-12-13

### Poprawki błędów
- **Naprawa przycinania wielokafelkowych animowanych sprite'ów do pojedynczego kafelka na mapie:**
  - Dodano `RPGAutotile.is_animated_multi_tile_object` i zaktualizowano `BaseTool.create_items_from_selection()`, dzięki czemu wybranie wielokafelkowego animowanego sprite'a (np. drzwi `1×2` `48×96 px`, `2×2`, `2×3`, `W×H`) z panelu Ścieżki umieszcza wszystkie zsynchronizowane fragmenty jednym kliknięciem z punktem zakotwiczenia w dolnym lewym kafelku — z pełnym podglądem `W×H` pod kursorem i bez ingerencji masek autotilingu.
  - Zaktualizowano `AutoTileSandboxWidget`, aby wyświetlał kompletny wielokafelkowy animowany sprite ze stałym punktem zakotwiczenia zamiast układać go jako ścieżkę 1×1.
  - Dodano proporcjonalne skalowanie wielokafelkowych klatek w `RenderEngine.draw_item()` oraz potwierdzono płynne renderowanie obiektów przekraczających granice chunków 32×32 bez rozrywania animacji.
  - Zaktualizowano `EraserTool`, aby usunięcie dowolnego fragmentu wielokafelkowego animowanego obiektu usuwało cały obiekt (z atomowym Undo/Redo), eliminując osierocone połowy.

## [9.1.0] - 2026-12-13

### Nowości i poprawki — Animowane spritesheety, oś czasu i wielokafelkowe animowane obiekty
- **Wielokafelkowe dzielenie spritesheetów i walidacja (`slice_spritesheet_frames`):**
  - Zastąpiono sztywne wycinanie klatek 1×1 deterministycznym mechanizmem dzielenia spritesheetów obsługującym dowolne rozmiary klatek (`1×1`, `1×2`, `2×1`, `2×2`, `2×3`, `W×H`) oraz prostokątne kafelki w układach `Automatyczny`, `Poziomy`, `Pionowy`, `Siatka` i `Ręczny`.
  - Niezgodne układy nie generują już po cichu uciętych klatek — interfejs wyświetla czytelny komunikat i przycisk **Zastosuj propozycję**.
- **Wizualny podział klatek i kompaktowy pasek osi czasu (`AnimationTimelineWidget`):**
  - Dodano rysowane na żywo granice klatek z numerami (`1`, `2`, `3`, ...), strzałkami kierunku odtwarzania oraz wyróżnieniem aktywnej klatki bezpośrednio na podglądzie tilesetu.
  - Dodano kompaktowy pasek miniaturek klatek z obsługą zmiany kolejności (Drag & Drop), kliknięcia klatki, dodawania/duplikowania/usuwania/odwracania kolejności, indywidualnego czasu każdej klatki (`ms`) oraz licznika `Klatka X/Y`.
- **Dedykowana funkcja `Utwórz animowany kafelek / obiekt...` (`Podgląd tilesetu`):**
  - Rozdzielono **Animowane kafelki / obiekty** (drzwi, bramy, skrzynie, pochodnie, flagi, fontanny) od **Animowanych ścieżek** (woda, lawa, rzeki): menu kontekstowe zaznaczenia w `Podglądzie tilesetu` otwiera `AnimatedTileDialog` z podglądem o stałym punkcie zakotwiczenia (`AnimatedSpritePreviewWidget`) i tworzy zsynchronizowany stempel gotowy do malowania na mapie bez generowania masek autotilingu.
- **Naprawa silnika odtwarzania, podglądu i renderowania animacji na mapie:**
  - Naprawiono odwrócone działanie `speed` w `AnimationScheduler` (`2.0×` przyspiesza teraz 2× zamiast spowalniać), naprawiono przyciski `Play`/`Pause`/`Stop`/`Poprzednia`/`Następna`, dodano tryb `Reverse`, naprawiono podwójne odbicie na krańcach w `Ping-Pong` oraz rozdzielono `Prędkość podglądu` od czasu zapisywanego w projekcie.
  - Naprawiono `AutoTileSandboxWidget` i `RenderEngine`, dzięki czemu **Animowane ścieżki** prawidłowo animują wszystkie warianty Wang 47-blob z użyciem cache'owanych atlasów klatek (`RPGAutotile.get_frame_atlas_pixmap`) zarówno w podglądzie, jak i na mapie, a wielokafelkowe obiekty dzielą wspólny `group_id` bez rozrywania animacji.
  - Zoptymalizowano tyknięcia timera w `MapCanvas`, aby nie odrysowywać statycznych map bez widocznych animacji.

## [9.0.0] - 2026-12-13

### Duża modernizacja architektury — Hybrydowy silnik Python + Rust Core i Chunk Rendering
- **Kompilowany silnik Rust Core (`native/` → `tmm_native`, PyO3 `abi3-py310` + Rayon):**
  - Dodano natywny moduł obliczeniowy w języku Rust (`native/src/{lib,pixels,map,paths}.rs`) z jawnym loaderem i raportowaniem statusu (`tileset_map_maker/core/native_bridge.py`).
  - Przyspieszono **Edytor pikselowy**: Flood Fill (`pixel_flood_fill_rgba`, do **1 592× szybciej** na 256×256 RGBA) oraz niedestrukcyjny diff pikseli (`diff_rgba_buffers`, do **13,9× szybciej**) z pełną zgodnością pikselową.
  - Przyspieszono **Generator Paths**: równoległą ekstrakcję cech kafelków i macierz zgodności krawędzi na wszystkich rdzeniach CPU przez Rayon (`analyze_tileset_features_rgba`, **32,4× szybciej** na zestawie 48 kafelków).
  - Przyspieszono **Wypełnianie mapy (Flood Fill)** (`grid_flood_fill_i32`) i wyeliminowano zbędne klonowanie `MapItem.clone()` (**3,5× szybciej**, **-45% szczytowego RAM** na mapie 128×128).
  - Przyspieszono wykrywanie pustych kafelków w `TilesetExporter` (`is_rgba_completely_transparent`, łącznie **8,0× szybszy** eksport zaznaczonych kafelków do ZIP).
- **Renderowanie kafelkowe z Chunk Cache (`ChunkCache` 32×32 kafelków/warstwę + Dirty Regions):**
  - Dodano buforowanie warstw w chunkach `QPixmap` 32×32 z limitem pamięci LRU 96 MB, śledzeniem zmian O(1) (`Layer._chunk_revisions` + `AssetManager.cache_generation`) oraz automatycznym renderowaniem na żywo dla kafelków animowanych i wystających poza kratkę.
  - Skrócono czas renderowania widoku z **221–437 ms** do **1,99–2,78 ms** (**111×–157× szybciej**) przy zachowaniu idealnej ostrości pixel artu.
- **Diagnostyka wydajności i opcjonalny Monitor wydajności (HUD):**
  - Rozszerzono `Pomoc → Eksportuj diagnostykę...` o sekcję `performance_diagnostics` (status/wersja Rust Core, liczba wątków Rayon, backend renderowania, czas klatki/FPS, zużycie RAM na Linux/Windows, statystyki cache, czasy ostatnich operacji).
  - Dodano domyślnie wyłączony przełącznik `Widok → Monitor wydajności (HUD)` wyświetlający czas klatki, FPS, RAM, trafienia chunk cache oraz status Rust Core.
- **Dystrybucja bez instalacji Rust po stronie użytkownika i dokumentacja:**
  - Zintegrowano kompilację release Rust Core z `build.py` (`--target native`, `exe`, `appimage`, `source`), `TileSetMapMaker.spec` oraz `.github/workflows/build.yml` (z cache Cargo), dzięki czemu paczki Windows EXE i Linux AppImage działają od razu bez instalowania Rust czy Pythona.
  - Dodano powtarzalny zestaw benchmarków (`benchmarks/run_benchmarks.py`), testy zgodności (`tests/test_rust_core_and_performance.py`) oraz dwujęzyczną mapę drogową `PERFORMANCE_ROADMAP.md` / `PERFORMANCE_ROADMAP.pl.md`.

## [8.0.2] - 2026-12-13

### Poprawki błędów
- **Naprawa ściśniętej / pustej kontrolki `Brush Size` na Windowsie (wspólny styl `QSpinBox` / `QDoubleSpinBox`):**
  - Dodano centralne reguły QSS `::up-button`, `::down-button`, `::up-arrow` i `::down-arrow` dla wszystkich `QSpinBox` i `QDoubleSpinBox` w `ThemeManager`, dzięki czemu Windows 11 (`QWindows11Style`) renderuje wyraźne, ułożone pionowo przyciski strzałek zamiast pustych sąsiadujących pól zajmujących ~40 px szerokości.
  - Zastąpiono sztywne `setFixedWidth(44)` w `BrushOptionsBar.spin_size` (oraz sztywne szerokości pól numerycznych w `PathGeneratorDialog` i `TileRandomizerDialog`) dynamicznymi wymiarami minimalnymi opartymi o `QFontMetrics` i DPI, zapewniając pełną czytelność wartości przy skalowaniu 100%–200% i wszystkich rozmiarach czcionki.

## [8.0.1] - 2026-12-13

### Poprawki błędów
- **Wzmocnienie zabezpieczeń przed znikającymi oknami, panelami i oknami dialogowymi (Windows / wielomonitorowe):**
  - Dodano `DockManager.ensure_main_window_visible()` przy uruchamianiu, wczytywaniu profili interfejsu i zmianie konfiguracji monitorów, dzięki czemu `MainWindow` nigdy nie otworzy się poza ekranem po odłączeniu drugiego monitora lub zmianie DPI.
  - Dodano lekkie zabezpieczenie dla wszystkich okien `QDialog` przy zdarzeniu `Show` (`DockManager.ensure_dialog_visible()`), uniemożliwiające otwarcie niewidocznego okna modalnego poza ekranem (np. wywołanego z odłączonego panelu) i zablokowanie aplikacji.
  - Dodano obsługę zdarzeń `Show`/`Hide`/`Close` dla odłączonych `QDockWidget` oraz `WindowStateChange` dla `MainWindow`, dzięki czemu ponownie otwierane panele zawsze mieszczą się na aktywnym monitorze (z 32 px zapasem na systemowy pasek tytułowy Windows), przywracają się z paska zadań i zwalniają wszelkie przechwycenia myszy/klawiatury przy zamykaniu lub ukrywaniu.
  - Rozszerzono `Eksportuj diagnostykę` (`multi_monitor_workspace_diagnostics`) o `os_platform`, `input_state` (przechwycenia myszy/klawiatury, aktywne okna modalne/popup), `open_dialogs`, `safety_interventions` oraz stan `minimized`/`window_modality`/`frame_geometry`/`reachable` dla każdego panelu.

## [8.0.0] - 2026-12-13

### Główne nowości
- **Wbudowany edytor pikselowy i niedestrukcyjna edycja pikseli na mapie:**
  - Dodano zintegrowany edytor pixel art (`PixelEditorEngine` + `PixelEditorDialog`) działający w dwóch trybach opartych na jednym silniku:
    - **Edycja pikseli na mapie** (`Menu zaznaczenia → Edytuj piksele...` / `Narzędzia → Edytor pikselowy...`): precyzyjne edytowanie pikseli na pojedynczych lub wielu zaznaczonych kafelkach (prostokątnych i nieregularnych) na dowolnej odblokowanej warstwie z podglądem kompozycji wszystkich warstw (przełączanie warstw, tymczasowa widoczność, izolowanie warstwy, przyciemnianie warstw pomocniczych).
    - **Edycja źródłowych kafelków** (`Podgląd tilesetu → Edytuj zaznaczone kafelki... / Edytuj cały tileset...`, `Biblioteka tilesetów → Edytuj tileset...`): bezpośrednia edycja plików PNG tilesetów (z jawnym ostrzeżeniem przed nadpisaniem) lub zapis jako nowy tileset dodawany prosto do `Biblioteki tilesetów`.
  - **Niedestrukcyjne lokalne modyfikacje (`MapItem.pixel_edits`):** Kompaktowe maski przezroczystości (`mask_png`) i nadpisania RGBA (`paint_png`) przypisywane wyłącznie do zmodyfikowanych wystąpień `MapItem` — bez modyfikowania źródłowego tilesetu i pozostałych wystąpień tego samego kafelka, bez narzutu dla niezmienionych kafelków i z pełną kompatybilnością ze starszymi projektami `.tmmap`.
  - **Pełny zestaw narzędzi pikselowych z dokładnym podglądem:** Ołówek pikselowy, Gumka pikselowa (1–32 px, kwadrat/okrąg, ciągłe rysowanie Bresenhamem bez przerw, usuwanie kanału alfa odsłaniające dolne warstwy), Przywracanie oryginalnych pikseli, Pipeta (aktywna warstwa lub kompozycja), Wypełnienie (z tolerancją i przycinaniem do zaznaczenia), Zaznaczenie prostokątne i odręczne (Lasso), Przesuwanie/Kopiowanie/Wycinanie/Wklejanie/Usuwanie zaznaczenia, Linia, Przesuwanie widoku, Odbicia H/V, Obrót 90°, Siatka pikselowa i kafelkowa, Podgląd 1:1 oraz historia Undo/Redo (zatwierdzana jako jedna atomowa operacja `TileBatchCommand` w głównym Undo/Redo).
  - **Pełna integracja z renderowaniem i eksportem:** `RenderEngine` renderuje `pixel_edits` z cache'owaniem na MapCanvas, Minimapie, w eksporcie PNG oraz w `Eksportuj zaznaczone kafelki` (Wybrana warstwa i Wszystkie widoczne warstwy). `TiledTMX.export_project()` automatycznie generuje pomocniczy tileset `<mapa>_pixel_edits.png` kompatybilny z Tiled.

## [7.2.0] - 2026-12-13

### Nowości
- **Eksport zaznaczonych kafelków z mapy z łączeniem warstw (`Eksportuj zaznaczone kafelki...`):** Dodano opcję `Eksportuj zaznaczone kafelki...` w menu kontekstowym zaznaczenia na mapie (aktywną wyłącznie przy prawidłowym zaznaczeniu prostokątnym, nieregularnym, odwróconym, zawartości warstwy lub całej mapy). Każda zaznaczona kratka jest eksportowana jako osobny bezstratny plik PNG (do folderu lub atomowego archiwum ZIP) z wykorzystaniem wspólnej infrastruktury `tileset_exporter.py` oraz jednokafelkowego przycinania w `RenderEngine` (bez renderowania całej mapy, bez siatki/zaznaczenia/tła i bez modyfikacji projektu).
  - **Tryb Wybrana warstwa:** Pozwala wybrać dowolną warstwę (domyślnie aktywną) i wyeksportować wyłącznie jej zawartość.
  - **Tryb Wszystkie widoczne warstwy:** Łączy grafikę wszystkich widocznych warstw zgodnie z kolejnością renderowania, kryciem, przezroczystością, obrotami/odbiciami, ścieżkami Paths, stemplami, różnymi tilesetami i aktualną klatką animacji w 1 plik PNG na każdą zaznaczoną kratkę (np. zaznaczenie 2×2 na 5 warstwach daje 4 połączone pliki PNG).
  - Obsługuje prefiks nazw plików (`tile_001.png`, ...), pomijanie pustych kafelków, podgląd liczby i wymiarów kafelków, potwierdzanie nadpisywania oraz okno postępu z możliwością anulowania dla dużych zaznaczeń.

## [7.1.3] - 2026-12-13

### Ulepszenia i poprawki błędów
- **Opcjonalny tryb zgodności wielomonitorowej XWayland (`xcb`) na Linuksie:** Dodano domyślnie wyłączony przełącznik w `Preferencje → Wygląd → Kompatybilność wielomonitorowa (Linux)` (`workspace/linux_prefer_xwayland`) dla środowisk Wayland (np. Garuda Linux KDE Plasma / KWin), w których standardowy protokół `xdg-shell` zabrania aplikacjom przywracania współrzędnych odłączonych paneli na innych monitorach. Po świadomym włączeniu przez użytkownika aplikacja uruchamia się na XWayland (`xcb`), przywracając każdy panel dokładnie na zapisany monitor.
- **Rozszerzenie `Eksportuj diagnostykę` o `Multi-Monitor Workspace Diagnostics`:** Dodano wersje Qt/PyQt/KDE Plasma/KWin, zapis migawki stanu sprzed zamknięcia (`last_shutdown_workspace_snapshot`), kolejność przywracania (`restore_sequence`) oraz flagę `monitor_mismatch` dla każdego panelu, umożliwiając bezpośrednie porównanie stanu przed i po restarcie.

## [7.1.2] - 2026-12-13

### Poprawki błędów
- **Dynamiczny podgląd obszaru działania gumki na mapie:** `EraserTool` udostępnia teraz wspólną funkcję wyznaczania kafelków (`compute_footprint_cells()` / `get_footprint_cells()`) wykorzystywaną jednocześnie przez usuwanie oraz podgląd na `MapCanvas`, co gwarantuje idealną zgodność co do kafelka dla wszystkich rozmiarów gumki (1×1, parzyste, nieparzyste, do 10×10), krawędzi mapy, przybliżeń, przesunięć warstw i gumki pod prawym przyciskiem myszy. Podgląd renderuje delikatne półprzezroczyste czerwone wypełnienie, wewnętrzne linie podziału przy większych rozmiarach oraz kontrastowy podwójny obrys czytelny na jasnych i ciemnych mapach także przy wyłączonej siatce, znikając natychmiast po opuszczeniu mapy.

## [7.1.1] - 2026-12-13

### Ulepszenia i poprawki błędów
- **Jednolity system ikon i brak brakujących zasobów SVG:** Przeprowadzono pełny audyt 71 kluczy `IconFactory` w menu, paskach narzędzi, panelach i oknach dialogowych; dodano 10 spójnych wektorowych ikon SVG 24×24 w stylu Tabler (`panels`, `dock-all`, `bring-back`, `workspace`, `layout-reset`, `zoom-reset`, `import`, `move`, `play`, `terrain`) oraz zmapowano `center` → `target`.
- **Naprawa znacznika widoczności `Podglądu tilesetu` w `Widok → Panele dokowalne`:** Rozdzielono opcjonalną akcję paska narzędzi (`act_palette`) od `tileset_preview_dock.toggleViewAction()`, dzięki czemu wszystkie 9 pozycji w `Widok → Panele dokowalne` wyświetla jednolity znacznik widoczności (bez ikony zasłaniającej zaznaczenie) przy zachowaniu pełnej dwukierunkowej synchronizacji stanu.
- **Rozróżnienie powtarzających się ikon w menu `Widok / Układ / Przestrzeń robocza`:** Przypisano odrębne, czytelne ikony dla `Układ` (`layout`), `Panele dokowalne` (`panels`), `Przestrzeń robocza` (`workspace`), `Przywróć domyślny układ` (`layout-reset`), `Zadokuj wszystkie panele` (`dock-all`), `Przywróć wszystkie panele` (`bring-back`), `Dostosuj pasek narzędzi` (`adjustments`), `Powiększenie 100%` (`zoom-reset`) oraz presetu `Minimalistyczny` (`map`), a także poprawiono ikony stanu początkowego w `Historii` i `100%` w generatorze Paths.
- **Rozszerzenie `Eksportuj diagnostykę` o dane monitorów i kolejność przywracania:** `DiagnosticService.build_report()` zawiera teraz sekcję `workspace_and_monitors` z backendem Qt, środowiskiem graficznym, listą monitorów (odciski + DPI), śladem kolejności przywracania oraz zapisanym/docelowym/rzeczywistym monitorem i geometrią każdego panelu (w tym jawną informacją o ograniczeniach Wayland `xdg-shell`).

## [7.1.0] - 2026-12-13

### Nowości i ulepszenia
- **Zapamiętywanie rozmieszczenia paneli na wielu monitorach:** `DockManager` zapisuje teraz stabilne odciski monitorów (`name`, `manufacturer`, `model`, `serial_number`, `geometry`, `available_geometry`, `dpi`, `dpr`), pozycję względem monitora (`relative_pos`), normalną geometrię, stan maksymalizacji, widoczność oraz grupy zakładek i aktywną zakładkę zarówno dla `MainWindow`, jak i wszystkich odłączonych paneli `QDockWidget`. Panele wracają na właściwy monitor fizyczny nawet po zmianie kolejności ekranów przez system, zachowują pierwotny preferowany monitor przy chwilowym odłączeniu ekranu i zawsze mieszczą się w dostępnym obszarze roboczym.
- **Obsługa wielu monitorów w profilach interfejsu:** `InterfaceProfileService` (`Zapisz profil interfejsu` / `Wczytaj profil interfejsu`) zapisuje i przywraca metadane `dock_metadata` oraz `main_window_metadata`, zachowując pełną kompatybilność wsteczną ze starszymi profilami.
- **Spójne nazewnictwo paneli i uporządkowane menu Widok:** Zastąpiono przestarzałe etykiety `Palette` / `Paleta` spójną nazwą `Tileset Preview` / `Podgląd tilesetu` w menu, tooltipach, edytorze paska narzędzi, wyszukiwarce poleceń i oknach dialogowych bez naruszania wewnętrznych identyfikatorów. Usunięto powieloną listę paneli z głównego menu `Widok`, pozostawiając wszystkie 9 paneli w jednym miejscu (`Widok → Panele dokowalne`).
- **Jednoznaczne funkcje odzyskiwania paneli:** `Przywróć wszystkie panele` przenosi wszystkie odłączone panele na monitor główny (zachowując ich stan odłączenia), `Zadokuj wszystkie panele` dokuje je w głównym oknie, `Przywróć domyślny układ` przywraca standardowy układ jednego okna, a `Przywróć domyślny układ paska narzędzi` resetuje wyłącznie pasek narzędzi bez ruszania paneli.

### Poprawki błędów
- **Naprawa całkowitej blokady kliknięć na wielu monitorach w Qt6 Wayland (zawieszony `mouseGrabber` w `QDockWidget`):** Naprawiono krytyczny błąd P0 w Qt 6.12 + `qtwayland`, w którym przeniesienie dowolnego `QDockWidget` na drugi monitor pozostawiało wewnętrzny wskaźnik `QWidget.mouseGrabber()` na stałe przypisany do pływającego panelu nawet po puszczeniu przycisku myszy (`MouseButtonRelease`), przechwytując wszystkie kliknięcia w `MainWindow` aż do ponownego zadokowania. `DockManager` zwalnia teraz zawieszone przechwycenie wyłącznie zdarzeniowo (`MouseButtonRelease`, `NonClientAreaMouseButtonRelease`, `WindowDeactivate`, bezczynny `GrabMouse` — bez żadnych timerów odpytujących).
- **Opcjonalna diagnostyka dokowania (`--dock-debug`):** Dodano opcjonalny tryb diagnostyczny (`--dock-debug` / `TMM_DOCK_DEBUG=1`) zapisujący heartbeat pętli GUI, stan przechwyceń myszy, fokusu i zdarzeń ekranów do `~/.tileset_map_maker_dock_diag.log` bez żadnego narzutu przy normalnym uruchamianiu.

## [7.0.5] - 2026-12-13

### Poprawki błędów
- **Naprawa blokowania całej aplikacji przez odłączony panel (Wayland / X11 / Windows):** Usunięto nadpisywanie `dock.setWindowFlags(Qt.WindowType.Window | ...)` w `DockManager` dla pływających `QDockWidget`, które ustawiało wadliwą kombinację flag `Window | FramelessWindowHint | WindowMinMaxButtonsHint` (`51201`) oraz niszczyło natywny uchwyt okna (`xdg_toplevel`) podczas systemowego przenoszenia na Wayland (`startSystemMove()`), blokując kliknięcia w całej aplikacji aż do ponownego zadokowania. Odłączone panele korzystają teraz z natywnego, niemodalnego zarządzania oknami `QDockWidget` w Qt6 (`NonModal`, `WA_DeleteOnClose=False`, `WA_QuitOnClose=False`) przy zachowaniu pełnej obsługi wielu monitorów, odzyskiwania okien i zapisu przestrzeni roboczej.

## [7.0.4] - 2026-12-13

### Poprawki błędów
- **Naprawa zawieszania i blokowania kliknięć podczas przenoszenia paneli między monitorami:** Odroczono wywołania `setWindowFlags()` oraz korygowanie geometrii w `DockManager` do pełnego zakończenia przeciągania (`QApplication.mouseButtons() == NoButton` oraz `QWidget.mouseGrabber() is None`), zamiast niszczyć i odtwarzać natywne uchwyty okien synchronicznie podczas `topLevelChanged(True)` lub `WinIdChange`. Przeciąganie `Podglądu tilesetu` i wszystkich pozostałych paneli dokowalnych na drugi monitor (również przy różnych DPI na Windows, X11 i Wayland) zachowuje pełną responsywność głównego okna i paneli na kliknięcia, malowanie, zmianę rozmiaru oraz ponowne dokowanie.

## [7.0.3] - 2026-12-13

### Ulepszenia
- Dostosowano kontrolki dokowalnych bibliotek do szerokości panelu: przyciski i filtry zawijają się w węższych panelach, wyszukiwarki wykorzystują dostępne miejsce, a listy tilesetów, ścieżek i stempli nie wymuszają przewijania poziomego. Ten sam układ zastosowano w panelu Warstwy, zachowując przewijanie grafiki w Podglądzie tilesetu.

## [7.0.2] - 2026-12-13

### Poprawki błędów
- Naprawiono malowanie niewłaściwym presetem Paths, gdy kilka ścieżek korzysta z tego samego tilesetu i rodzaju terenu. Pędzel i aktualizacja sąsiedztwa zachowują teraz jawne ID presetu kafelka, nie mieszając niezależnych ścieżek; tożsamość jest zachowywana także po usuwaniu, Undo/Redo oraz ponownym otwarciu projektu.

## [7.0.1] - 2026-12-13

### Poprawki błędów
- Naprawiono przełączanie materiałów w generatorze Paths: wykryte grupy są identyfikowane w kontekście tilesetu i współrzędnych źródłowych, nieaktualne warianty spoza wybranego materiału są odrzucane, a spóźnione wyniki analizy ignorowane, aby nie malować pikseli innego materiału.
- Naprawiono uruchamianie spakowanej aplikacji przez dodanie importu typu `Any` używanego w adnotacji metody `MainWindow`.

## [7.0.0] - 2026-12-13

### Nowości
- Generator Paths dobiera mechanizmy na podstawie niezależnie analizowanej struktury grafiki zamiast wymaganych kategorii materiału; wyniki pokazują układ, pokrycie wariantów, kierunek tekstury i strategię źródła.
- Dodano wspólny system animacji kafelków dla ścieżek, autotiles w stylu RPG Maker, zwykłych kafelków, stempli, podglądów sandbox, zapisanych projektów, importu/eksportu TMX/Tiled oraz eksportu GIF/APNG.
- Generator ścieżek dobiera syntezę na podstawie pomiarów tekstury i konturów. Tryb Gotowe kafelki zachowuje oryginalną grafikę i wskazuje brakujące maski. Istniejące presety zachowują swój tryb generowania.
- **Całkowity redesign interfejsu Generatora Ścieżek (Paths Generator):** Przebudowano `PathGeneratorDialog` do nowoczesnego, w pełni zintegrowanego z motywami układu trójstrefowego (`Lewa strona`: wyszukiwalny wybór tilesetu, duży podgląd arkusza ze zunifikowanym paskiem zoomu/siatki, przeniesione `Auto-Analyze Sheet` + `Analizuj zaznaczenie`, kontekstowe podstawowe ustawienia i zwijane `Ustawienia zaawansowane`; `Prawa strona`: rozbudowany `AutoTileSandboxWidget` z zoomem, przesuwaniem, dopasowaniem, centrowaniem, siatką, ostrym skalowaniem pixel artu i geometrycznymi ikonami wektorowymi bez emoji, kompaktowe `Wyniki analizy` oraz przebudowana sekcja `Warianty i wyjątki` z graficznymi kształtami masek 3×3, miniaturami kafelków i filtrami stanu; `Dolny pasek`: szybkie wczytanie presetu, nazwa ścieżki, `Anuluj`, `Zapisz ścieżkę` oraz wyróżnione `Zapisz i maluj`).
- **Niezależny dokowalny panel Biblioteki Ścieżek (`PathsPanel`):** Całkowicie wydzielono **Ścieżki** z panelu `Podgląd tilesetu` (usuwając ciasny poziomy pasek i odzyskując przestrzeń na podgląd arkusza) do niezależnego dokowalnego panelu **Ścieżki** (`tileset_map_maker/ui/paths_panel.py`, domyślnie jako zakładka obok `Biblioteki tilesetów` i `Stempli`, z pełną obsługą odłączania na drugi monitor przez `DockManager`) z miniaturami połączeń, widokiem **Listy** i **Siatki** (z regulowanym rozmiarem miniatur), wyszukiwarką, filtrowaniem (Wszystkie, Aktualny tileset, Ulubione, Rozmiar kafelka, Rodzaj materiału), sortowaniem (Nazwa, Data utworzenia, Ostatnie użycie, Rozmiar, Tileset źródłowy, Materiał), folderami z pamięcią rozwinięcia, menu kontekstowym (Aktywuj, Edytuj, Zmień nazwę, Duplikuj, Ulubione, Przenieś do folderu, Pokaż tileset źródłowy, bezpieczne Usuń) oraz zachowaniem aktywnej ścieżki przy zmianie tilesetu.
- **Tryb Analiza gotowych wariantów i 1-klikowe masowe tworzenie ścieżek z PNG:** Dodano strategię **Analiza gotowych wariantów** (`tileset_map_maker/core/paths/prebuilt_analyzer.py`) dla tilesetów PNG w dowolnych rozmiarach kwadratowych i prostokątnych: deterministyczne rozpoznawanie 47/47 masek dla standardowych bloków 47-blob `12×4` / `24×8` oraz pod-bloków `4×4` z otworem, wielopasmową analizę kompatybilności krawędzi z tolerancją dla pixel artu w niestandardowych zaznaczeniach `W×H`, automatyczne grupowanie materiałów, deterministyczną randomizację ważoną, blokowanie wariantów (`Lock`), **Analizuj brakujące** oraz 1-klikowy przycisk **Masowe tworzenie ścieżek z tilesetu PNG** w `PathsPanel`.
- **Inteligentna klasyfikacja materiałów i synteza W×H w generatorze Paths:** Dodano lokalną, deterministyczną analizę materiału (`tileset_map_maker/core/paths/material_classifier.py`) obsługującą tryby **Organiczny**, **Powierzchnia kierunkowa** (drewniane deski, parkiet, pomosty, cegły), **Powierzchnia strukturalna**, **Płoty i konstrukcje liniowe** (pionowe słupki i przęsła z pustym wnętrzem zamkniętych ogrodzeń) oraz **Złożony autotile** z wykrywaniem wewnętrznych otworów i ekstrakcją narożników wewnętrznych dla dowolnych zaznaczeń `W×H` (`4×4`, `4×6`, `6×4`, `8×8` itd.) we wszystkich kwadratowych i prostokątnych rozmiarach kafelków.
- **Kontrolki materiałów i presety diagnostyczne w generatorze Paths:** Dodano wybór rodzaju materiału, etykietę wykrytego materiału, wybór kierunku tekstury (`Automatyczny`, `Poziomy`, `Pionowy`, `Zachowaj orientację źródłową`, `Dopasuj do kierunku ścieżki`), opcjonalny przełącznik **Użyj sąsiednich kafelków**, automatyczne wyłączanie `Stylu krawędzi` dla płotów/desek/układów wielokafelkowych oraz presety podglądu `Linie` i `Otwór` w `PathGeneratorDialog`.

### Ulepszenia
- **System dokowania i obsługa wielu monitorów (`DockManager`):** Dodano centralny `DockManager` obejmujący wszystkie 8 dokowalnych paneli (`Narzędzia`, `Podgląd tilesetu`, `Biblioteka tilesetów`, `Stemple`, `Warstwy`, `Właściwości`, `Historia`, `Minimapa`) z pełną obsługą wielu monitorów (ujemne współrzędne, ekrany pionowe, różne DPI, dynamiczne podłączanie/odłączanie monitorów), zapisywaniem metadanych odłączonych paneli w układach, ostrym odświeżaniem DPI w `TilesetCanvas` oraz dwiema nowymi funkcjami w menu **Widok**: **Przywróć wszystkie panele na dostępne ekrany** i **Zadokuj wszystkie panele**.

### Poprawki błędów
- **Usunięcie niebieskich/fioletowych pionowych pasków na materiałach 48×48 i W×H z przezroczystością:** Naprawiono brak inicjalizacji (`fill(transparent)`) nowo alokowanych buforów `QImage` w `rpg_autotile.py` (`representative`, `region`, `fill`, `out` oraz bufory narożników wewnętrznych), przez które nieoczyszczona pamięć prześwitywała przez piksele przezroczyste płotów, roślinności i murów; podbito `RPGAutotile.ATLAS_SCHEMA_VERSION` do `3`, aby unieważnić nieaktualne atlasy.
- **Naprawa utraty kierunku drewnianych desek w zaznaczeniach 4×4:** Usunięto redukcję zaznaczeń `custom_region` do samych 4 narożników w układzie 2×2, dzięki czemu kierunek desek (pionowy/poziomy), ich szerokość oraz faza są zachowane na całej wygenerowanej powierzchni.
- **Znikanie odłączonych paneli i zawieszanie przy przenoszeniu między monitorami:** Zastąpiono domyślny tryb `Qt.WindowType.Tool` pływających `QDockWidget`ów (który menedżery okien Linux X11/Wayland i konfiguracje wielomonitorowe często ukrywają lub gubią przy zmianie fokusu) pełnoprawnymi niezależnymi oknami aplikacji (`Qt.WindowType.Window`, `WA_DeleteOnClose=False`), odroczono wywołania `setWindowFlags()` i korygowania geometrii do pełnego zakończenia przeciągania (`QApplication.mouseButtons() == NoButton` oraz `QWidget.mouseGrabber() is None`) — dzięki czemu przeciąganie paneli (np. `Podglądu tilesetu`) na drugi monitor nie niszczy natywnego uchwytu okna w trakcie przeciągania i nie blokuje kliknięć w całej aplikacji — zabezpieczono `DragSafetyManager` przed przerywaniem interakcji przy przełączaniu fokusu między oknami oraz dodano `Stemple` do paska szybkiego przywracania.
- **Przywracanie domyślnego paska narzędzi i zapisywanie stanu paneli:** Usunięto nadmierną minimalną szerokość 64 px w `FlowLayout` dla jednoprzyciskowych kategorii paska, ujednolicono pierwsze uruchomienie i `Przywróć domyślny pasek` (w tym `ToolbarCustomizerDialog` i `reset_visibility_to_default`) do jednego źródła prawdy bez ingerencji w układ paneli, podbito `LAYOUT_VERSION` do `5` z bezpieczną migracją, naprawiono `DockManager.apply_metadata` tak aby respektował zarówno stan zadokowany (`floating=False`), jak i odłączony (`floating=True`) oraz odizolowano `QSettings` w testach od konfiguracji użytkownika.
- **Przyciski zoomu, maksymalizacja na Windowsie i spójność językowa generatora Paths:** Zastąpiono obcięte przyciski zoomu (`−`, `1:1`, `+`) oraz przycisk emoji pod podglądem tilesetu czytelnymi ikonami wektorowymi `IconFactory` (`zoom-out`, `fit`, `zoom-in`, `trash`), dodano `WindowMaximizeButtonHint`/`WindowMinimizeButtonHint` i uchwyt rozmiaru dla `PathGeneratorDialog` oraz pozostałych dużych okien dialogowych poprzez wspólny `configure_resizable_dialog` (z zapamiętywaniem rozmiaru, stanu maksymalizacji, pozycji splittera i responsywnym skalowaniem sandboksa) oraz przetłumaczono pozostałe zakodowane po polsku komunikaty analizy na EN/PL.
- **Naprawa wyszukiwania w Bibliotece tilesetów:** Naprawiono brak unieważniania pustego indeksu wyszukiwania po `ConfigManager.restore_tileset_library()` (który blokował wyszukiwanie przywróconych tilesetów po nazwach plików), rozszerzono indeks o oryginalne nazwy plików (z rozszerzeniem i bez), nazwy wyświetlane oraz pełne ścieżki folderów/podfolderów z obsługą zapytań niezależnych od wielkości liter, polskich znaków, podkreśleń, myślników i cyfr, dodano licznik znalezionych wyników, czytelny komunikat braku wyników z szybkim czyszczeniem oraz pełne zachowanie stanu rozwinięcia folderów sprzed wyszukiwania w trybach Listy, Kompaktowym i Siatki.
- **Naprawa wykrywania układów 12×4 i niestandardowych autotile w generatorze Paths:** Zastąpiono 9-punktowy test pustości kafelka w `detect_tilesetter_12x4_layout` pełnym skanowaniem kafelka (dzięki czemu puste w środku kamienne mury, cienkie płoty i narożniki wewnętrzne są wykrywane w 32/32 blokach), naprawiono kolejność skanowania w `detect_tilesetter_blocks_in_sheet` (`12×4` przed `24×8`), rozdzielono wykrywanie organizacji układu (`detect_prebuilt_layout_organization` dla `12×4`, `24×8`, `4×12`, bloków `4×4` z otworem i niestandardowych siatek `W×H`) od klasyfikacji rodzaju materiału, nadano gotowym wariantom priorytet nad sztuczną syntezą w trybie `Automatyczny` oraz wyświetlono wykrytą organizację obok typu materiału na etykiecie.
- **Przebudowa Auto-Analyze Sheet i walidacji wariantów:** Przebudowano `Auto-Analyze Sheet` na wieloetapowy potok `detect_sheet_material_groups()` działający w wątku roboczym poza głównym wątkiem UI, dodano strażniki spójności dla zaznaczeń `24×8` (wykluczające łączenie niezależnych materiałów, np. bruku i kwiatów, w jeden 47-blob), dodano interaktywne zaznaczenia wykrytych grup z klikalnymi etykietami `#1..#N` na podglądzie tilesetu (wraz z miniaturą, układem, materiałem, pewnością % i liczbą brakujących wariantów bez nadpisywania bieżącego wyboru użytkownika), dodano izolację spójnego klastra materiału i odrzucanie niekompatybilnych kandydatów w `analyze_prebuilt_region()` oraz podświetlanie źródłowego kafelka i oznaczenie `[LOW?]` przy podglądzie wariantów.

## [6.2.0] - 2026-12-12

### Ulepszenia
- **Uniwersalna obsługa wszystkich rozmiarów kafelków (kwadratowych i prostokątnych):** Ujednolicono wszystkie etapy przetwarzania `QImage` (`extract_packed_tileset_image`, `synthesize_from_tileset_context`, `synthesize_vx_ace_from_2x2`, `synthesize_from_single_tile`, `RPGAutotile.load_source_image`, `rebuild_atlas` oraz fallback PIL) do `Format_ARGB32`, dodano pełną obsługę wymiarów `tile_width × tile_height` w `detect_autotile_format`, `synthesize_from_single_tile`, `PathGeneratorDialog` i `RPGAutotile` (zweryfikowaną piksel po pikselu dla 22 rozmiarów od `8×8` do `256×256`, w tym `16×32`, `32×48`, `48×64`, `64×128`, `18×18`, `20×30`) oraz dodano wymiary konfiguracji i `cacheKey()` do klucza cache `AssetManager.get_tile_pixmap` z automatyczną invalidacją w `TilesetSlicerDialog`.

### Poprawki błędów
- **Stan rozwinięcia folderów w Bibliotece tilesetów:** Usunięto automatyczne rozwijanie wszystkich folderów podczas importu folderu lub plików; stan rozwinięcia istniejących folderów oraz pozycja przewijania są zachowywane, nowo zaimportowane foldery są domyślnie zwinięte, a tymczasowe rozwijanie podczas wyszukiwania nie nadpisuje zapisanego stanu drzewa.
- **Zapisywanie i respektowanie domyślnego rozmiaru importu tilesetów:** Naprawiono tworzenie osobnej instancji `ConfigManager` w `PreferencesDialog` (przez co zmiana np. na 48×48 nie działała od razu i była nadpisywana przy zapisie), podpięto `AssetManager` do wspólnych ustawień importu dla wszystkich ścieżek importu (pojedynczy plik, wiele plików, folder, podfoldery, Drag & Drop) oraz dodano obsługę osobnych `default_tile_width`/`default_tile_height` w `TilesetImportDialog`.

## [6.1.2] - 2026-12-07

### Poprawki błędów
- Dodano przewijanie paneli w małych oknach, umożliwiając zmianę rozmiaru okna bez utraty dostępu do kontrolek.
- Naprawiono nieaktualne miniatury stempli i mylące ostrzeżenia przy uruchamianiu, gdy powiązany tileset nie został jeszcze przywrócony; brakujące tilesety nadal można ponownie przypisać.
- Zachowano szczegółowe obwódki ścieżek 2×2, gdy wnętrze i otaczający teren mają podobne kolory, również dla śnieżnego terenu.
- Zachowano oryginalne szczegóły obrzeży ścieżek 3×3 z brakującym środkiem oraz zewnętrzny teren wokół zwartych, wielowarstwowych ścieżek 2×2.

## [6.1.1] - 2026-12-07

### Poprawki błędów
- Naprawiono błąd uruchamiania aplikacji spowodowany nierozpoznaną adnotacją typu narzędzia stempla.
- Poprawiono ścieżki 2×2: zachowują szczegółowy obrys i fakturę oryginału, także dla ziemi, kamienia, piasku i przezroczystych otworów w trawie. Proste odcinki i zakręty nie powtarzają już obwódki motywu jako pasów wewnątrz ścieżki. Zakończenia trawy zwężają się teraz wokół środka ścieżki. Przy brakującym środku zaznaczenia 3×3 generator odtwarza wnętrze z otaczającego terenu i zachowuje sąsiednie warstwy.

## [6.1.0] - 2026-12-07

### Nowości
- **Całkowity redesign interfejsu Generatora Ścieżek (Paths Generator):** Przebudowano `PathGeneratorDialog` do nowoczesnego, w pełni zintegrowanego z motywami układu trójstrefowego (`Lewa strona`: wyszukiwalny wybór tilesetu, duży podgląd arkusza ze zunifikowanym paskiem zoomu/siatki, przeniesione `Auto-Analyze Sheet` + `Analizuj zaznaczenie`, kontekstowe podstawowe ustawienia i zwijane `Ustawienia zaawansowane`; `Prawa strona`: rozbudowany `AutoTileSandboxWidget` z zoomem, przesuwaniem, dopasowaniem, centrowaniem, siatką, ostrym skalowaniem pixel artu i geometrycznymi ikonami wektorowymi bez emoji, kompaktowe `Wyniki analizy` oraz przebudowana sekcja `Warianty i wyjątki` z graficznymi kształtami masek 3×3, miniaturami kafelków i filtrami stanu; `Dolny pasek`: szybkie wczytanie presetu, nazwa ścieżki, `Anuluj`, `Zapisz ścieżkę` oraz wyróżnione `Zapisz i maluj`).
- **Pełnoprawny system Stemple (prefabrykaty):** Dodano dedykowany dokowalny panel **Stemple** (domyślnie jako zakładka obok Biblioteki tilesetów) z obsługą stempli wielowarstwowych, mapowania warstw (`LayerMappingDialog`), cache'owanych miniatur pixel art, bibliotek Globalnej i Projektowej, folderów, ulubionych/ostatnich, widoków Siatka/Lista/Kompaktowy, trybów Przezroczysty/Zastąp/Tylko puste, umieszczania pojedynczego i ciągłego, punktu zaczepienia, niedestrukcyjnych transformacji, Randomizera stempli, wbudowanego edytora `StampEditorDialog`, tworzenia stempli prosto z zaznaczenia tilesetu oraz bezpiecznego importu/eksportu JSON/ZIP z ochroną przed zip-slip.
- **Kontekstowy pasek opcji narzędzia i kontrolki powiększenia na pasku statusu:** Dodano kompaktowy pasek kontekstowy bezpośrednio nad płótnem mapy (dopasowujący się do aktywnego narzędzia: Pędzel, Gumka, Zaznaczenie/Różdżka, Stempel, Wypełnienie/Linia/Prostokąt, i ukrywający się dla Obiektu/Pipety) oraz kompaktowe kontrolki powiększenia (`−`, `%`, `+`) po prawej stronie paska statusu.
- **Logiczny podział kategorii paska narzędzi i 8-elementowe górne menu:** Uporządkowano główny pasek narzędzi w 13 czytelnych kategorii (*Projekt*, *Historia*, *Zaznaczenie*, *Widok*, *Generatory*, *Transformacje*, *Losowe warianty*, *Pędzel*, *Stemple*, *Mapa*, *Import i eksport*, *Przestrzeń robocza*, *Aplikacja*) oraz ułożono górne menu w 8 spójnych sekcji (*Plik*, *Edycja*, *Widok*, *Mapa*, *Warstwa*, *Zestawy kafelków*, *Narzędzia*, *Pomoc*).

### Ulepszenia
- **Ujednolicony kontekstowy pasek narzędzi:** Zastąpiono dotychczasowy przezroczysty pasek kontekstowy dedykowanym komponentem `ContextToolBar` korzystającym ze wspólnych tokenów `ThemeManager` (spójnym z głównym paskiem narzędzi we wszystkich wbudowanych i własnych motywach, kolorach akcentu, skalowaniu czcionki i DPI). Dodano ikony z `IconFactory` do wszystkich akcji (m.in. Wytnij, Kopiuj, Wklej, Wyczyść zawartość, Zapisz stempel, Obrót, Odbicie poziome/pionowe, Ciągłe umieszczanie, Losowe warianty, Losuj ponownie, Resetuj), subtelne pionowe separatory grup, spójny z motywem przełącznik `SwitchToggle` dla opcji Zezwalaj na częściowe, kontrolkę rozmiaru pędzla/gumki i wyboru aktywnego stempla, stałą wysokość paska bez przesuwania obszaru mapy przy zmianie narzędzia oraz adaptacyjne menu nadmiarowe przy wąskim oknie.
- **Panel Narzędzia spójny z systemem motywów:** Pogrupowano `ToolPanel` w 3 czytelne sekcje (*Rysowanie* | *Zaznaczanie* | *Pozostałe*) i przeniesiono styl przycisków do tokenów `ThemeManager`, dzięki czemu aktywne narzędzie zawsze korzysta z bieżącego motywu i koloru akcentu.
- **Niedestrukcyjne zapisywanie stempli z mapy:** Zapis zaznaczenia jako stempel obsługuje wiele warstw bez modyfikacji mapy i bez nadpisywania schowka kopiowania/wklejania.

### Poprawki błędów
- **Generator Ścieżek (2×3 RPG Maker VX):** Dopasowano tablicę `SUBTILES_VX_ACE` do oficjalnej specyfikacji `FLOOR_AUTOTILE_TABLE` RPG Maker VX/Ace/MV/MZ (zweryfikowanej dla wszystkich 256 masek 8-kierunkowych i 47 kształtów kanonicznych), wymuszono kopiowanie 1:1 bez wygładzania (`CompositionMode_Source`, `FastTransformation`) podczas składania atlasu, naprawiono pozostawanie nieaktualnych wycinków w cache `AssetManager` i `RenderEngine` po ponownym wygenerowaniu ścieżki oraz usunięto fragmenty ścian powtarzające się we wnętrzu zagłębień o grubym obrzeżu.
- **Etykieta zaznaczenia w generatorze Ścieżek:** Naprawiono wyświetlanie współrzędnych początkowych (`384×0 px`) zamiast rzeczywistych wymiarów zaznaczonego obszaru w pikselach (`64×96 px`).
- Naprawiono czyszczenie poprzednich kontrolek w `ContextToolBar`, eliminując nakładanie się elementów po zmianie narzędzia.
- **Gładsze ścieżki z generatora.** W wyśrodkowanych motywach terenu 2×2 i 3×3 proste odcinki i zakręty mają teraz spójny obrys. Otwory w trawie zachowują przezroczysty środek, a na prostych odcinkach wody i ziemi nie powtarzają się już zaokrąglone zakończenia.
- **Roślinne i kamienne obrzeża RPG Maker VX 2×3.** Liście wystające z obwódki nie powtarzają się już wewnątrz zamalowanego obszaru o jednolitym tle. Przy nagłym uskoku półprzezroczystej obwódki generator koryguje tylko jej wewnętrzny brzeg, do trzech pikseli po każdej stronie szwu dla kafelka 32 px. Nieprzezroczysty kamień zachowuje oryginalne kolory i fakturę.
- Usunięto półprzezroczysty ślad przy wklęsłych narożnikach zagłębień VX. Korekty VX dotyczą teraz wyłącznie źródeł w tym formacie. Zaznaczenia 2×2 i 3×3 korzystają z własnych reguł składania dla środków z teksturą i dla środków pustych.

## [6.0.1] - 2026-12-07

### Nowości
- **Całkowity redesign interfejsu Generatora Ścieżek (Paths Generator):** Przebudowano `PathGeneratorDialog` do nowoczesnego, w pełni zintegrowanego z motywami układu trójstrefowego (`Lewa strona`: wyszukiwalny wybór tilesetu, duży podgląd arkusza ze zunifikowanym paskiem zoomu/siatki, przeniesione `Auto-Analyze Sheet` + `Analizuj zaznaczenie`, kontekstowe podstawowe ustawienia i zwijane `Ustawienia zaawansowane`; `Prawa strona`: rozbudowany `AutoTileSandboxWidget` z zoomem, przesuwaniem, dopasowaniem, centrowaniem, siatką, ostrym skalowaniem pixel artu i geometrycznymi ikonami wektorowymi bez emoji, kompaktowe `Wyniki analizy` oraz przebudowana sekcja `Warianty i wyjątki` z graficznymi kształtami masek 3×3, miniaturami kafelków i filtrami stanu; `Dolny pasek`: szybkie wczytanie presetu, nazwa ścieżki, `Anuluj`, `Zapisz ścieżkę` oraz wyróżnione `Zapisz i maluj`).
- **Pełna dwujęzyczność repozytorium i dokumentacji (English / Polski):** Dodano kompletne pary dokumentów po angielsku (domyślny) i po polsku (`README`, `CHANGELOG`, `CONTRIBUTING`, `RELEASING`, `SECURITY` oraz niewiążące objaśnienie `LICENSE.pl.md`) z przełącznikiem języka na górze każdego pliku.
- **Automatyczne dwujęzyczne GitHub Releases:** Dodano `scripts/generate_release_notes.py` zintegrowany z `.github/workflows/build.yml`, aby każde wydanie automatycznie publikowało kompletny opis po angielsku i po polsku.
- **Dwujęzyczne szablony GitHub:** Dodano formularze zgłoszeń (błędy, funkcje, wydajność, kompatybilność, tłumaczenia) oraz szablon Pull Request po angielsku i po polsku.
- **Szybki kontroler i18n i zasady rozwoju:** Dodano `scripts/check_i18n.py` (zintegrowany z `.github/workflows/ci-quality.yml`) oraz plik `AGENTS.md` z zasadą obowiązkowej dwujęzyczności.

### Ulepszenia
- Dodano natywną lokalizację wpisu Linux `.desktop` (`GenericName[pl]`, `Comment[pl]`) w paczce AppImage oraz dołączono dwujęzyczną dokumentację do archiwum źródłowego GPL.

### Poprawki błędów
- Naprawiono ostatnie zahardkodowane polskie podpowiedzi (tooltipy Cofnij/Ponów oraz potwierdzenie zamknięcia karty mapy).

## [6.0.0] - 2026-12-07

### Nowości
- **Całkowity redesign interfejsu Generatora Ścieżek (Paths Generator):** Przebudowano `PathGeneratorDialog` do nowoczesnego, w pełni zintegrowanego z motywami układu trójstrefowego (`Lewa strona`: wyszukiwalny wybór tilesetu, duży podgląd arkusza ze zunifikowanym paskiem zoomu/siatki, przeniesione `Auto-Analyze Sheet` + `Analizuj zaznaczenie`, kontekstowe podstawowe ustawienia i zwijane `Ustawienia zaawansowane`; `Prawa strona`: rozbudowany `AutoTileSandboxWidget` z zoomem, przesuwaniem, dopasowaniem, centrowaniem, siatką, ostrym skalowaniem pixel artu i geometrycznymi ikonami wektorowymi bez emoji, kompaktowe `Wyniki analizy` oraz przebudowana sekcja `Warianty i wyjątki` z graficznymi kształtami masek 3×3, miniaturami kafelków i filtrami stanu; `Dolny pasek`: szybkie wczytanie presetu, nazwa ścieżki, `Anuluj`, `Zapisz ścieżkę` oraz wyróżnione `Zapisz i maluj`).
- **Centralny system motywów i Edytor motywów:** Dodano `ThemeManager` z 59 tokenami stylistycznymi, 4 wbudowanymi motywami (*Dark*, *Studio Light*, *High Contrast*, *Forest Adventure*), zarządzaniem własnymi motywami, sprawdzaniem kontrastu WCAG oraz importem/eksportem JSON.
- **Pełna personalizacja zakładki Wygląd:** Dodano wybór dowolnego koloru akcentu na żywo (`QColorDialog`, wpis HEX/RGB, szybkie skróty, automatyczne stany Hover/Pressed i dobór kontrastu) oraz globalne skalowanie rozmiaru czcionki interfejsu (8–20 pt) z atomowym cofaniem zmian po kliknięciu Anuluj.
- **Przestrzenie robocze i Paleta poleceń:** Dodano wbudowane przestrzenie robocze (*Standardowa*, *Malowanie*, *Zarządzanie zasobami*), pasek szybkiego przywracania zwiniętych paneli oraz Paletę poleceń (`Ctrl+K`).
- **Tryby widoku Biblioteki tilesetów:** Dodano widoki Lista, Kompaktowy i Siatka oraz sortowanie, ulubione i ostatnio używane tilesety.
- **Automatyczne GitHub Releases:** Dodano automatyczne wykrywanie nowej wersji na gałęzi `main`, równoległe budowanie Windows EXE i Linux AppImage oraz minimalną weryfikację paczek.

### Ulepszenia
- **Jeden górny pasek narzędzi:** Połączono wszystkie kategorie w jeden dynamiczny `MainToolBar` z poziomym zawijaniem do kolejnych rzędów oraz automatyczną migracją starszych konfiguracji dwupaskowych.
- **Kompaktowy, adaptacyjny panel Narzędzia:** Dodano `CompactToolDockTitleBar` i dynamiczne dopasowanie rozmiaru, dzięki czemu pionowy pasek `Narzędzia` ma dokładną szerokość przycisków (44 px z symetrycznymi marginesami 4 px), poprawnie zawija się w wąskich kolumnach i nie marnuje przestrzeni roboczej.
- **Ergonomia paneli:** Ulepszono wąskie kolumny ikon w `LayerPanel`, zwijane sekcje w `PropertiesPanel`, semantyczne ikony w `HistoryPanel`, obsługę motywów w `MinimapWidget` oraz centrowanie podglądu w `TilesetPreview`.
- **Ikona pliku Windows EXE:** `build.py` automatycznie generuje i osadza wielorozdzielczą ikonę `.ico` z `icons/outline/map.svg`.

### Poprawki błędów
- Naprawiono zbędne wewnętrzne zawijanie kategorii w `FlowLayout._do_layout`, gdy kategoria otrzymuje pełną szerokość.
- Naprawiono przenikanie stanu `ThemeManager` między testami i zaktualizowano testy pasków narzędzi oraz dokowania.

## [5.1.0] - 2026-12-04

### Nowości
- **Całkowity redesign interfejsu Generatora Ścieżek (Paths Generator):** Przebudowano `PathGeneratorDialog` do nowoczesnego, w pełni zintegrowanego z motywami układu trójstrefowego (`Lewa strona`: wyszukiwalny wybór tilesetu, duży podgląd arkusza ze zunifikowanym paskiem zoomu/siatki, przeniesione `Auto-Analyze Sheet` + `Analizuj zaznaczenie`, kontekstowe podstawowe ustawienia i zwijane `Ustawienia zaawansowane`; `Prawa strona`: rozbudowany `AutoTileSandboxWidget` z zoomem, przesuwaniem, dopasowaniem, centrowaniem, siatką, ostrym skalowaniem pixel artu i geometrycznymi ikonami wektorowymi bez emoji, kompaktowe `Wyniki analizy` oraz przebudowana sekcja `Warianty i wyjątki` z graficznymi kształtami masek 3×3, miniaturami kafelków i filtrami stanu; `Dolny pasek`: szybkie wczytanie presetu, nazwa ścieżki, `Anuluj`, `Zapisz ścieżkę` oraz wyróżnione `Zapisz i maluj`).
- Kompleksowe czyszczenie kodu źródłowego: usunięcie martwego kodu, nieużywanych importów oraz 6 445 nieużywanych plików ikon SVG.
- Pakowanie zgodne z GPL-2.0-or-later, pliki `THIRD_PARTY_NOTICES.md`, `AUTHORS.md` oraz automatyczna weryfikacja licencji i SBOM (`scripts/check_licenses.py`).

### Ulepszenia
- Usprawnienia generatora ścieżek (Paths), kompatybilności importu/eksportu TMX/TSX oraz budowania Linux AppImage.

### Poprawki błędów
- Poprawiono bezpieczeństwo operacji drag & drop paneli oraz odzyskiwanie sesji.
