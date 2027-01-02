**[English](README.md)** | **[Polski](README.pl.md)**

# TileSet Map Maker

**TileSet Map Maker** to otwartoźródłowy desktopowy edytor map kafelkowych 2D zbudowany w Pythonie 3 z wykorzystaniem PyQt6, przeznaczony do tworzenia map do gier RPG, MMORPG oraz innych gier 2D na podstawie tilesetów i grafik PNG.

Interfejs łączy ergonomiczne rozwiązania inspirowane profesjonalnymi narzędziami graficznymi (swobodne dokowanie paneli, przestrzenie robocze, system motywów, wybór dowolnego koloru akcentu, pojedynczy dynamiczny pasek narzędzi), pozostając niezależnym, wyspecjalizowanym edytorem.

Edytor obsługuje animowane autotile i kafelki stempli ze wspólnym zegarem klatek, sterowaniem odtwarzania w sandboxie Paths, wbudowany Edytor pikselowy (edycja źródłowych tilesetów oraz niedestrukcyjna edycja pikseli na mapie), eksport zaznaczonych kafelków PNG/ZIP z łączeniem warstw, zapis projektów oraz eksport PNG/TMX/GIF/APNG.

## Szybkie odnośniki

- [Strona projektu](https://tsmm.atomcode.pl/pl/) | [Project website (EN)](https://tsmm.atomcode.pl/)
- [Lista zmian (Changelog)](CHANGELOG.pl.md) | [Changelog (EN)](CHANGELOG.md)
- [Współtworzenie projektu](CONTRIBUTING.pl.md) | [Contributing (EN)](CONTRIBUTING.md)
- [Wersjonowanie i wydania](RELEASING.pl.md) | [Releasing & Versioning (EN)](RELEASING.md)
- [Polityka bezpieczeństwa](SECURITY.pl.md) | [Security Policy (EN)](SECURITY.md)
- [Objaśnienie licencji (PL)](LICENSE.pl.md) | [Licencja GPL-2.0-or-later (EN)](LICENSE)
- [Informacje o bibliotekach zewnętrznych](THIRD_PARTY_NOTICES.md)

## Pobieranie i instalacja

Gotowe, samodzielne paczki (bez konieczności instalowania Pythona) są publikowane automatycznie w [GitHub Releases](https://github.com/Atom-66/TileSetMapMaker/releases):

- **Instalator Linux jedną komendą (zalecany):**
  ```bash
  curl -fsSL https://tsmm.atomcode.pl/install.sh | bash
  ```
  Wykrywa dystrybucję/architekturę, weryfikuje podpisany Ed25519 plik `SHA256SUMS.txt` oraz sumę SHA-256 pakietu, a następnie instaluje natywny pakiet `.pkg.tar.zst` przez `pacman -U` na Arch/Garuda/CachyOS/EndeavourOS/Manjaro albo AppImage w `/opt/tileset-map-maker` z wpisem `.desktop` i ikoną na pozostałych dystrybucjach. Ponowne uruchomienie aktualizuje aplikację. Deinstalacja: `... | bash -s -- --uninstall` (zachowuje dane) lub `--uninstall --purge`; czytelny skrypt: <https://tsmm.atomcode.pl/install.sh> oraz [`install.sh`](install.sh).
- **Windows Instalator (x86_64 — zalecany):** Pobierz i uruchom `TileSetMapMaker-<wersja>-Windows-x86_64-Setup.exe`. Domyślnie instaluje się dla bieżącego użytkownika (bez uprawnień administratora/UAC), tworzy skróty w Menu Start i opcjonalnie na Pulpicie, rejestruje się w *Aplikacjach i funkcjach* Windows, aktualizuje się w miejscu i zachowuje wszystkie projekty oraz ustawienia użytkownika podczas odinstalowania.
- **Windows Portable (x86_64):** Pobierz `TileSetMapMaker-<wersja>-Windows-x86_64-Portable.exe` i uruchom bezpośrednio bez instalacji.
- **Linux ręczny AppImage (x86_64 — Fedora, Ubuntu, Debian, Arch, openSUSE):**
  ```bash
  chmod +x TileSetMapMaker-<wersja>-Linux-x86_64.AppImage
  ./TileSetMapMaker-<wersja>-Linux-x86_64.AppImage
  ```
- **Weryfikacja integralności:** Porównaj sumy kontrolne z plikiem `SHA256SUMS.txt` oraz jego podpisem Ed25519 `SHA256SUMS.txt.sig` dołączanymi do każdego wydania. Uwaga: wbudowany podpis Ed25519 manifestu weryfikuje integralność paczek w aktualizatorze, ale nie zastępuje certyfikatu Windows Authenticode (Windows SmartScreen może nadal wyświetlać ostrzeżenie dla niepodpisanych certyfikatem wydań społecznościowych).
- **Automatyczne aktualizacje:** Wbudowany system aktualizacji z GitHub Releases z weryfikacją podpisu Ed25519 i sum kontrolnych SHA-256, ścisłym dopasowaniem wariantu dystrybucji (`Windows (zainstalowany)` aktualizuje się przez `Setup.exe`, `Windows Portable` przez `Portable.exe` z synchronizacją nazwy pliku, `Linux AppImage` atomowo z synchronizacją nazwy pliku), rollbackiem oraz konfiguracją trybów w **Edycja → Preferencje → Aktualizacje** (lub **Pomoc → Sprawdź aktualizacje...**).

Wszystkie warianty wydania zawierają identyczną funkcjonalność (w tym skompilowany Rust Core) oraz pełne tłumaczenie **English** i **Polski** — język można przełączyć w dowolnym momencie w **Edycja → Preferencje → Ogólne**.

## Uruchamianie ze źródeł

Wymagania:
- Python 3.10 lub nowszy
- PyQt6
- Pillow

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-build.txt
./run_app.py
```

Alternatywnie uruchomienie modułowe lub szybki smoke test:

```bash
python3 -m tileset_map_maker.main
QT_QPA_PLATFORM=offscreen python3 run_app.py --smoke-test
```

## Główne możliwości

### Edytor map i narzędzia rysowania
- Wielomapowe projekty z niezależnymi zakładkami, wymiarami, rozmiarem kafelków, tłem oraz osobnymi stosami Cofnij/Ponów dla każdej mapy.
- Wektorowy panel narzędzi (`Narzędzia`): Pędzel (`B`), Gumka (`E`), Wypełnienie (`G`), Linia (`L`), Prostokąt (`U`), Zaznaczenie (`S`), Różdżka (`W`), Narzędzie obiektów (`V`), Narzędzie kolizji (`C`), Pipeta (`I`) oraz Stempel (`T`).
- Transformacje kafelków (obrót co 90°, odbicie poziome/pionowe), rozmiar pędzla, losowe warianty (Randomizer) z trybem bez powtórzeń oraz własne stemple.
- Zarządzanie warstwami z grupami, widocznością, blokowaniem, kryciem, trybami mieszania oraz warstwami kolizji i obiektów.
- Edycja kolizji na warstwach kolizji: dedykowane narzędzie do rysowania prostokątów i elips z przyciąganiem do siatki kafelków (opcjonalnie swobodnie), zaznaczanie, przesuwanie, zmiana rozmiaru i usuwanie kształtów, przełączniki blokująca/trigger, etykiety interakcji i własne właściwości, pełne Undo/Redo oraz eksport kolizji do JSON/TMX.
- Generator ścieżek (Paths) oraz generator terenu (Terrain Generator) do szybkiego prototypowania poziomów 2D.
- Interaktywna Minimapa, inspektor Właściwości ze zwijanymi sekcjami oraz panel Historii operacji.
- Automatyczne migawki autozapisu z odzyskiwaniem po awarii przy starcie.

Zaznacz kafelek lub obszar w **Generatorze ścieżek**. Tryb **Automatyczny** najpierw wykorzystuje rozpoznane oryginały i może uzupełnić brakujące połączenia przez syntezę. Tryb **Gotowe kafelki** pozostawia braki do ręcznego przypisania. **Synteza tekstury** tworzy warianty z zaznaczenia. Dla znanego układu RPG Maker VX 2×3 wybierz jego dedykowany tryb.

### Podgląd tilesetu, Biblioteka i Stemple
- Dedykowany panel **Podgląd tilesetu** z powiększaniem, dopasowaniem do widoku / 1:1, siatką, wyborem pod-kafelków oraz opcją PPM **Utwórz stempel z zaznaczenia**.
- **Biblioteka tilesetów** z hierarchią folderów, wyszukiwaniem, filtrowaniem, sortowaniem, ulubionymi, ostatnio używanymi oraz trybami widoku **Lista / Kompaktowy / Siatka**.
- Pełnoprawny system **Stemple (prefabrykaty)** dokowany jako zakładka obok Biblioteki tilesetów: stemple wielowarstwowe, mapowanie warstw, cache'owane miniatury pixel art, zakres Globalny i Projektowy, foldery, ulubione/ostatnie, widoki Siatka/Lista/Kompaktowy, tryby umieszczania Przezroczysty/Zastąp/Tylko puste, tryb pojedynczy i ciągły, punkt zaczepienia, niedestrukcyjne obroty i odbicia, Randomizer stempli, wbudowany Edytor stempli oraz wersjonowany import/eksport JSON i ZIP.

### Interfejs, dokowanie i motywy
- Pełny system swobodnego dokowania paneli (jak w Photoshopie): przenoszenie, zmiana rozmiaru, dokowanie, odłączanie, łączenie w zakładki, ukrywanie/przywracanie oraz zapisywanie własnych układów.
- Wbudowane **Przestrzenie robocze**: *Standardowa*, *Malowanie* oraz *Zarządzanie zasobami*.
- Kompaktowy, adaptacyjny panel **Narzędzia** (automatyczna orientacja pionowa po lewej/prawej, pozioma na górze/dole, zawijanie w wąskich kolumnach i dokładne dopasowanie szerokości do przycisków).
- Jeden dynamiczny, konfigurowalny **Główny pasek narzędzi** z automatycznym zawijaniem do kolejnych rzędów i przestawianiem kategorii metodą przeciągnij i upuść.
- Centralny **System motywów** z 4 motywami wbudowanymi (*Dark*, *Studio Light*, *High Contrast*, *Forest Adventure*), edytorem własnych motywów, importem/eksportem JSON, wyborem dowolnego koloru akcentu (HEX/RGB + skróty), sprawdzaniem kontrastu WCAG oraz skalowaniem czcionki interfejsu (8–20 pt).
- Konfigurowalne **Skróty klawiszowe** z wykrywaniem konfliktów i bieżącym oknem podglądu, szybka **Paleta poleceń** (`Ctrl+K`) oraz pełna obsługa języków **English / Polski**.

### Import i eksport
- Przenośny, samowystarczalny format projektu `.tmmap` v2 (osadza zdeduplikowane tilesety, Ścieżki, animowane sprite'y, stemple oraz `pixel_edits` dla bezproblemowego przenoszenia Windows ↔ Linux, z pełną kompatybilnością wsteczną wobec starszych plików `.tmmap` v1 JSON oraz wbudowanym oknem odzyskiwania brakujących zasobów).
- Eksport mapy do obrazu PNG w wysokiej rozdzielczości.
- Eksport animowanej mapy do **GIF / APNG** na podstawie animacji kafelków i obiektów (`Plik → Eksport animowanego GIF...` / `Eksport animowanego APNG...`) z liczbą klatek, prędkością odtwarzania, skalą (nearest-neighbor), przezroczystym tłem i przycięciem do zawartości; czytelny błąd, gdy aktywna mapa nie ma widocznych animowanych kafelków.
- Import i eksport formatu **TMX / TSX** (Tiled).
- Eksport gotowego pakietu zasobów (bundle).

## Architektura hybrydowa (Python + PyQt6 + Rust Core)

Od wersji **v9.0.0** TileSet Map Maker wykorzystuje architekturę hybrydową:
- **Python + PyQt6** do interfejsu, dokowania na wielu monitorach, motywów i zarządzania projektami, w połączeniu z **renderowaniem kafelkowym z podziałem Static/Dynamic Chunk Cache (16×16)** (`ChunkCache` + częściowa aktualizacja brudnych kafelków in-place + viewport culling).
- **Kompilowany silnik Rust Core (`native/` → `tmm_native`, PyO3 + Rayon)** do obliczeniowo wymagających operacji: Flood Fill i diff RGBA w Edytorze pikselowym, wielowątkowej analizy cech i zgodności krawędzi w generatorze Paths, zero-copy Flood Fill i Różdżki (`grid_flood_fill_u8`) oraz skanowania przezroczystości — z automatycznym mechanizmem awaryjnym w czystym Pythonie.
- **Brak wymagań dla użytkownika końcowego:** Oficjalne wydania Windows `.exe` i Linux (AppImage oraz pakiet Arch `.pkg.tar.zst`) zawierają gotowy, skompilowany moduł Rust Core — użytkownik nie musi instalować Rusta ani Pythona.
- **Powtarzalne benchmarki:** Uruchom `QT_QPA_PLATFORM=offscreen python3 benchmarks/run_benchmarks_v3.py` (wyniki w katalogu `benchmarks/`).

## Budowanie lokalne

- **Rust Core (dla deweloperów uruchamiających ze źródeł, wymaga Rust/Cargo):** `python3 build.py --target native`
- **Linux AppImage:** `./build-linux.sh` (lub `python3 build.py --target appimage`)
- **Windows Portable EXE i Instalator (na Windowsie, wymaga Inno Setup 6 dla Setup):** `python build.py --target windows-all` (lub `--target exe` / `--target installer`)
- **Windows EXE (z Linuxa przez Wine):** `bash build-windows.sh`
- **Archiwum źródłowe GPL:** `python3 build.py --target source`

Instrukcja automatycznego budowania i publikowania wydań przez GitHub Actions znajduje się w [RELEASING.pl.md](RELEASING.pl.md).

## Testy i kontrola jakości

```bash
# Szybka kontrola kompletności tłumaczeń (< 1 s)
python3 scripts/check_i18n.py

# Pełny zestaw testów jednostkowych
QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests -p "test_*.py" -q

# Kontrola zgodności licencji i SBOM
python3 scripts/check_licenses.py
```

## Licencja

Kod źródłowy TileSet Map Maker jest udostępniany na licencji **GNU General Public License v2.0 or later (`GPL-2.0-or-later`)**. Zobacz [LICENSE](LICENSE) (wiążący tekst angielski), [LICENSE.pl.md](LICENSE.pl.md) (niewiążące polskie objaśnienie) oraz [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
