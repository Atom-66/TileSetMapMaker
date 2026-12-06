**[English](CHANGELOG.md)** | **[Polski](CHANGELOG.pl.md)**

# Changelog

All notable changes to **TileSet Map Maker** are documented in this file.

## [6.0.1] - 2026-12-07

### What's new
- **Full Bilingual Repository & Documentation (English / Polski):** Added paired English (default) and Polish documentation (`README`, `CHANGELOG`, `CONTRIBUTING`, `RELEASING`, `SECURITY`, plus non-binding `LICENSE.pl.md`) with top language switchers.
- **Automated Bilingual GitHub Releases:** Added `scripts/generate_release_notes.py` integrated with `.github/workflows/build.yml` so every release automatically publishes complete English and Polish release notes.
- **Bilingual GitHub Templates:** Added English/Polish Issue Forms (`bug`, `feature`, `performance`, `compatibility`, `translation`) and Pull Request template.
- **Fast i18n Completeness Checker & Rules:** Added `scripts/check_i18n.py` (integrated into `.github/workflows/ci-quality.yml`) and `AGENTS.md` mandatory bilingualism guidelines.

### Improvements
- Added native Polish localization fields (`GenericName[pl]`, `Comment[pl]`) to the Linux AppImage `.desktop` entry and included bilingual documentation in the GPL source archive.

### Bug fixes
- Fixed remaining hardcoded Polish tooltips in Undo/Redo actions and the map tab close confirmation dialog.

## [6.0.0] - 2026-12-07

### What's new
- **Central Theme System & Theme Editor:** Added `ThemeManager` with 59 design tokens, 4 built-in themes (*Dark*, *Studio Light*, *High Contrast*, *Forest Adventure*), custom theme CRUD, WCAG contrast checks, and JSON import/export.
- **Full Appearance Customization:** Added live custom Accent Color picker (`QColorDialog`, HEX/RGB input, quick swatches, automatic hover/pressed/contrast derivation) and global UI font size scaling (8–20 pt) with atomic Cancel rollback.
- **Workspaces & Command Palette:** Added built-in Workspace presets (*Standard*, *Painting*, *Asset Management*), quick-restore bar for collapsed docks, and `Ctrl+K` Command Palette.
- **Tileset Library View Modes:** Added List, Compact, and Grid views along with sorting, favorites, and recent tilesets.
- **Automated GitHub Releases:** Added automatic version detection on `main`, parallel Windows EXE and Linux AppImage builds, and minimal package verification.

### Improvements
- **Unified Top Toolbar:** Consolidated all categories into a single dynamic `MainToolBar` with horizontal multi-row wrapping and automatic migration from legacy 2-toolbar layouts.
- **Compact Adaptive Tools Panel:** Added `CompactToolDockTitleBar` and content-driven sizing so the vertical `Tools` strip matches exact button width (44 px with symmetrical 4 px margins), wraps cleanly in narrow columns, and resists unnecessary stretching.
- **Panel Ergonomics:** Improved narrow icon-only columns in `LayerPanel`, collapsible sections in `PropertiesPanel`, semantic icons in `HistoryPanel`, theme-aware `MinimapWidget`, and centered `TilesetPreview` canvas.
- **Windows EXE Icon:** `build.py` now automatically generates and embeds a multi-resolution `.ico` icon from `icons/outline/map.svg`.

### Bug fixes
- Fixed `FlowLayout._do_layout` false internal wrapping when a toolbar category receives its full unwrapped width.
- Fixed cross-test `ThemeManager` state leakage and updated toolbar/docking test suites.

## [5.1.0] - 2026-12-04

### What's new
- Comprehensive codebase cleanup removing dead legacy code, unused imports, and 6,445 unused SVG icon assets.
- GPL-2.0-or-later compliance packaging, `THIRD_PARTY_NOTICES.md`, `AUTHORS.md`, and automated license/SBOM verification (`scripts/check_licenses.py`).

### Improvements
- Improved Paths Generator, TMX/TSX import/export compatibility, and Linux AppImage packaging.

### Bug fixes
- Stabilized dock drag-and-drop safety and session recovery.
