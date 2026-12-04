# Audyt licencyjny projektu (License Audit)

**Data audytu:** 2026-12-04  
**Docelowa licencja własnego kodu:** `GPL-2.0-or-later` (GNU General Public License v2.0 or later)  
**Repozytorium:** https://github.com/Atom-66/TileSetMapMaker  

> **Zastrzeżenie:** Niniejszy audyt ma charakter techniczny i porządkujący. Nie stanowi formalnej porady prawnej.

---

## 1. Podsumowanie audytu

| Obszar | Komponent / Zasób | Licencja | Zgodność z `GPL-2.0-or-later` | Status |
|---|---|---|---|---|
| Kod własny | `tileset_map_maker/**/*.py`, `run_app.py`, `build.py`, skrypty `build-*` | `GPL-2.0-or-later` | Zgodny (kod własny) | Oznaczone nagłówkami SPDX |
| Framework GUI | **PyQt6** (`>=6.7,<7`) | `GPL-3.0-only` | **Zgodny** (poprzez klauzulę *or later* → binaria pod GPL-3.0) | Udokumentowano w `THIRD_PARTY_NOTICES.md` |
| Biblioteki Qt | **Qt 6** (`PyQt6-Qt6`) | `LGPL-3.0-only` / `GPL-3.0-only` | **Zgodny** | Udokumentowano |
| Binding SIP | **PyQt6-sip** | `BSD-2-Clause` | **Zgodny** | Udokumentowano |
| Grafika rastrowa | **Pillow** (`>=10,<14`) | `MIT-CMU` | **Zgodny** | Udokumentowano |
| Kompresja TMX (opc.) | **zstandard** | `BSD-3-Clause` | **Zgodny** | Udokumentowano |
| Ikony UI | **Tabler Icons** (`icons/filled/`, `icons/outline/`) | `MIT` | **Zgodny** (wymagane zachowanie noty MIT) | Zachowano notę MIT w `THIRD_PARTY_NOTICES.md` i paczkach |
| Czcionki | Brak własnych plików czcionek w repozytorium (czcionki systemowe) | — | **Zgodny** | Brak dołączanych czcionek |
| Narzędzia budowania | **PyInstaller** (`>=6.10,<7`) | `GPL-2.0-or-later` + Bootloader Exception | **Zgodny** | Udokumentowano |
| Narzędzia pakowania | **appimagetool / AppImageKit** | `MIT` | **Zgodny** | Udokumentowano |
| Zasoby przykładowe (kod) | `sample_assets/generate_samples.py` + wygenerowane proste PNG | `GPL-2.0-or-later` | **Zgodny** (wygenerowane programowo) | Oznaczone SPDX |
| Zasób przykładowy | `sample_assets/terrain_summer.png` | **Niezweryfikowana** (prawdopodobnie LPC / OpenGameArt `CC-BY-SA 3.0` / `GPL-3.0`) | **WYMAGA WERYFIKACJI** | Nie jest pakowany do binariów; wymaga decyzji przed publikacją repozytorium |

---

## 2. Kluczowe ustalenia techniczno-prawne

### 2.1. PyQt6 (`GPL-3.0-only`) a `GPL-2.0-or-later`
- Własny kod projektu jest licencjonowany na **GPL-2.0-or-later** (identycznie jak Tiled Map Editor).
- Ponieważ biblioteka **PyQt6** jest udostępniana przez Riverbank Computing na licencji **GPL-3.0-only** (nie GPL-2.0), wybór `GPL-2.0-or-later` (z klauzulą *or any later version*) jest **kluczowy i w pełni zgodny**: pozwala on na legalne łączenie kodu z PyQt6 i dystrybucję wynikowych paczek binarnych (AppImage, EXE) na łącznych warunkach **GPL-3.0**.
- *Uwaga dla przyszłych decyzji:* gdyby kiedykolwiek wymagana była dystrybucja binariów wyłącznie na warunkach GPL-2.0-only (bez przejścia na GPL-3.0), możliwym zamiennikiem byłby **PySide6** (`LGPL-3.0-only`), jednak w obecnym modelu `GPL-2.0-or-later` nie ma takiej konieczności.

### 2.2. Zasób wymagający weryfikacji: `sample_assets/terrain_summer.png`
- W katalogu `sample_assets/` znajduje się plik `terrain_summer.png` (105 KB), który nie jest tworzony przez `sample_assets/generate_samples.py` i nie ma w repozytorium pliku licencyjnego ani informacji o autorze.
- **Zalecenie przed publicznym otwarciem repozytorium:**
  1. Potwierdzić źródło i licencję pliku oraz dopisać wymagane uznanie autorstwa w `THIRD_PARTY_NOTICES.md`, **albo**
  2. Usunąć `sample_assets/terrain_summer.png` z publicznego repozytorium (lub zastąpić go własnym/CC0 arkuszem testowym).
- Plik ten **nie jest dołączany** do paczek binarnych budowanych przez `build.py`.

### 2.3. Prawa użytkowników do tworzonych map i grafik
- Zweryfikowano `tileset_map_maker/core/project_io.py`, `tileset_map_maker/core/external_formats.py` oraz `tileset_map_maker/core/tileset_exporter.py`.
- Aplikacja **nie wstrzykuje** do eksportowanych map (`.tmmap`, `.tmx`, `.json`), grafik `.png` ani archiwów `.zip` żadnych nagłówków GPL, znaków wodnych ani ograniczeń wykorzystania komercyjnego.
- Pliki tworzone przez użytkownika za pomocą edytora **nie podlegają automatycznie licencji GPL**.

### 2.4. Dystrybucja binariów i kodu źródłowego (wymóg GPL)
- Skrypt `build.py` oraz `TileSetMapMaker.spec` zostały zaktualizowane tak, aby każda paczka binarna (Linux AppImage i Windows EXE) zawierała:
  - `LICENSE`,
  - `THIRD_PARTY_NOTICES.md`,
  - `AUTHORS.md`.
- Dodano cel `python build.py --target source` (oraz krok w `.github/workflows/build.yml`), który generuje kompletne archiwum kodu źródłowego `dist/TileSetMapMaker-<wersja>-src.tar.gz` odpowiadające budowanym binariom, wraz ze skryptami budowania, dokumentacją licencyjną i plikiem SBOM (`dist/sbom.spdx.json`).

---

## 3. Automatyczna kontrola licencji i SBOM

Skrypt `scripts/check_licenses.py` umożliwia automatyczne sprawdzanie:
1. Licencji zainstalowanych zależności Pythona (wykrywanie nieznanych lub niekompatybilnych licencji oraz zmian względem listy zatwierdzonej w `scripts/license_policy.json`).
2. Obecności nagłówków `SPDX-License-Identifier` i `Copyright` we własnych plikach źródłowych.
3. Obecności wymaganych plików licencyjnych (`LICENSE`, `THIRD_PARTY_NOTICES.md`, `AUTHORS.md`) w repozytorium oraz w zbudowanych paczkach dystrybucyjnych.
4. Generowania raportu **SBOM** w formacie **SPDX 2.3 JSON** (`--sbom dist/sbom.spdx.json`).
