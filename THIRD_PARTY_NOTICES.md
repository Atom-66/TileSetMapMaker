# Third-Party Notices / Informacje o komponentach zewnętrznych

TileSet Map Maker wykorzystuje poniższe komponenty i zasoby zewnętrzne.
Każdy z nich pozostaje własnością swoich autorów i podlega własnej licencji.

---

## 1. Zależności uruchomieniowe (Runtime)

### PyQt6
- **Autor / Właściciel:** Riverbank Computing Limited
- **Strona:** https://www.riverbankcomputing.com/software/pyqt/
- **Licencja:** `GPL-3.0-only` (GNU General Public License v3.0)
- **Uwaga dot. zgodności z GPL-2.0-or-later:** Własny kod źródłowy TileSet Map Maker jest udostępniany na licencji `GPL-2.0-or-later`. Zgodnie z klauzulą „lub dowolnej późniejszej wersji” (*or any later version*), dystrybucje binarne połączone z PyQt6 podlegają łącznym warunkom licencji **GPL-3.0**.

### Qt 6 (dostarczane przez `PyQt6-Qt6`)
- **Autor / Właściciel:** The Qt Company Ltd. oraz współtwórcy Qt Project
- **Strona:** https://www.qt.io/
- **Licencja:** `LGPL-3.0-only` / `GPL-3.0-only`

### PyQt6-sip
- **Autor / Właściciel:** Riverbank Computing Limited
- **Licencja:** `BSD-2-Clause`

### Pillow (PIL Fork)
- **Autor / Właściciel:** Jeffrey A. Clark (Alex) oraz współtwórcy; wcześniej Fredrik Lundh / Secret Labs AB
- **Strona:** https://python-pillow.org/
- **Licencja:** `MIT-CMU` (Historic Permission Notice and Disclaimer — kompatybilna z GPL)

### zstandard *(opcjonalna zależność do kompresji TMX `zstd`)*
- **Autor / Właściciel:** Gregory Szorc oraz współtwórcy
- **Licencja:** `BSD-3-Clause`

### PyO3 *(Rust Core Python bindings — `native/`)*
- **Autor / Właściciel:** PyO3 Project and Contributors
- **Strona:** https://pyo3.rs / https://github.com/PyO3/pyo3
- **Licencja:** `MIT` OR `Apache-2.0` (kompatybilna z `GPL-3.0`)

### Rayon *(Rust data-parallelism library — `native/`)*
- **Autor / Właściciel:** Rayon Developers
- **Strona:** https://github.com/rayon-rs/rayon
- **Licencja:** `MIT` OR `Apache-2.0` (kompatybilna z `GPL-3.0`)

---

## 2. Ikony interfejsu

### Tabler Icons (`icons/filled/`, `icons/outline/`)
- **Autor:** Paweł Kuna oraz współtwórcy Tabler Icons
- **Strona:** https://tabler.io/icons / https://github.com/tabler/tabler-icons
- **Licencja:** `MIT`

```text
MIT License

Copyright (c) 2020-2024 Paweł Kuna

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

---

## 3. Narzędzia budowania i dystrybucji

### PyInstaller
- **Strona:** https://pyinstaller.org/
- **Licencja:** `GPL-2.0-or-later` z wyjątkiem Bootloader Exception

### AppImageKit / `appimagetool` (Linux AppImage)
- **Strona:** https://github.com/AppImage/AppImageKit
- **Licencja:** `MIT`

---

## 4. Zasoby wymagające weryfikacji przed publiczną publikacją

### `sample_assets/terrain_summer.png`
- **Status:** **WYMAGA WERYFIKACJI PRAW AUTORSKICH PRZED PUBLIKACJĄ**
- **Uwaga:** Plik znajduje się wyłącznie w katalogu deweloperskim `sample_assets/` i **nie jest dołączany** do paczek binarnych (AppImage / EXE). Przed publicznym udostępnieniem repozytorium należy potwierdzić jego dokładne pochodzenie i licencję (np. Liberated Pixel Cup / OpenGameArt — zazwyczaj `CC-BY-SA 3.0` / `GPL-3.0` z wymaganym uznaniem autorstwa) albo usunąć plik / zastąpić go zasobem o udokumentowanej licencji.
