**[English](CHANGELOG.md)** | **[Polski](CHANGELOG.pl.md)**

# Lista zmian (Changelog)

Wszystkie istotne zmiany w projekcie **TileSet Map Maker** są dokumentowane w tym pliku.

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
