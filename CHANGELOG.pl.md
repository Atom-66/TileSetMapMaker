**[English](CHANGELOG.md)** | **[Polski](CHANGELOG.pl.md)**

# Lista zmian (Changelog)

Wszystkie istotne zmiany w projekcie **TileSet Map Maker** są dokumentowane w tym pliku.

## [Unreleased]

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
- Kompleksowe czyszczenie kodu źródłowego: usunięcie martwego kodu, nieużywanych importów oraz 6 445 nieużywanych plików ikon SVG.
- Pakowanie zgodne z GPL-2.0-or-later, pliki `THIRD_PARTY_NOTICES.md`, `AUTHORS.md` oraz automatyczna weryfikacja licencji i SBOM (`scripts/check_licenses.py`).

### Ulepszenia
- Usprawnienia generatora ścieżek (Paths), kompatybilności importu/eksportu TMX/TSX oraz budowania Linux AppImage.

### Poprawki błędów
- Poprawiono bezpieczeństwo operacji drag & drop paneli oraz odzyskiwanie sesji.
