**[English](README.md)** | **[Polski](README.pl.md)**

# TileSet Map Maker

**TileSet Map Maker** is an open-source desktop 2D tile-based map editor built with Python 3 and PyQt6, designed for creating RPG, MMORPG, and 2D game maps from PNG tilesets and spritesheets.

The interface combines ergonomic workflows inspired by professional creative tools (freely dockable panels, workspaces, custom themes, live accent picker, single adaptive top toolbar) while remaining an independent, purpose-built editor.

It includes animated autotiles and stamped tiles with shared frame timing, Paths sandbox playback controls, an integrated Pixel Editor (for both source tilesets and non-destructive per-tile map pixel editing), per-tile PNG/ZIP selection export with layer compositing, project persistence, and PNG/TMX/GIF/APNG export.

## Quick Links

- [Project website](https://tsmm.atomcode.pl) | [Strona projektu (PL)](https://tsmm.atomcode.pl/pl/)
- [Changelog](CHANGELOG.md) | [Lista zmian (PL)](CHANGELOG.pl.md)
- [Contributing](CONTRIBUTING.md) | [Współtworzenie (PL)](CONTRIBUTING.pl.md)
- [Releasing & Versioning](RELEASING.md) | [Wersjonowanie i wydania (PL)](RELEASING.pl.md)
- [Security Policy](SECURITY.md) | [Polityka bezpieczeństwa (PL)](SECURITY.pl.md)
- [License (GPL-2.0-or-later)](LICENSE) | [Objaśnienie licencji (PL)](LICENSE.pl.md)
- [Third-Party Notices](THIRD_PARTY_NOTICES.md)

## Download & Installation

Pre-built standalone binaries (no Python installation required) are published automatically on [GitHub Releases](https://github.com/Atom-66/TileSetMapMaker/releases):

- **Linux one-command installer (recommended):**
  ```bash
  curl -fsSL https://tsmm.atomcode.pl/install.sh | bash
  ```
  Detects the distribution/architecture, verifies the Ed25519-signed `SHA256SUMS.txt` and package SHA-256, then installs the native `.pkg.tar.zst` package with `pacman -U` on Arch/Garuda/CachyOS/EndeavourOS/Manjaro, or installs the AppImage payload to `/opt/tileset-map-maker` with desktop entry and icon on other distributions. Re-run the same command to update. Uninstall with `... | bash -s -- --uninstall` (keeps user data) or `--uninstall --purge`; inspect the readable script at <https://tsmm.atomcode.pl/install.sh> or [`install.sh`](install.sh).
- **Windows Installer (x86_64 — Recommended):** Download and run `TileSetMapMaker-<version>-Windows-x86_64-Setup.exe`. Installs per-user by default (no admin/UAC required), creates Start Menu and optional Desktop shortcuts, registers in Windows Apps & Features, upgrades cleanly in-place, and preserves all user projects and settings on uninstall.
- **Windows Portable (x86_64):** Download `TileSetMapMaker-<version>-Windows-x86_64-Portable.exe` and run it directly without installation.
- **Linux manual AppImage (x86_64 — Fedora, Ubuntu, Debian, Arch, openSUSE):**
  ```bash
  chmod +x TileSetMapMaker-<version>-Linux-x86_64.AppImage
  ./TileSetMapMaker-<version>-Linux-x86_64.AppImage
  ```
- **Integrity verification:** Compare checksums against `SHA256SUMS.txt` and its Ed25519 signature `SHA256SUMS.txt.sig` attached to every release. Note: the built-in Ed25519 manifest signature verifies release integrity for the updater and does not replace a Windows Authenticode code-signing certificate (Windows SmartScreen may still prompt for unsigned community builds).
- **Automatic updates:** Built-in GitHub Releases updater with Ed25519 signature & SHA-256 verification, strict distribution-variant matching (`Windows Installed` updates via `Setup.exe`, `Windows Portable` updates via `Portable.exe` with synchronized versioned filename, `Linux AppImage` updates atomically with synchronized versioned filename), rollback, and configurable update modes in **Edit → Preferences → Updates** (or **Help → Check for Updates...**).

All release packages include identical functionality (including compiled Rust Core) and full **English** and **Polski** interface translations — switch languages anytime in **Edit → Preferences → General**.

## Running from Source

Requirements:
- Python 3.10 or newer
- PyQt6
- Pillow

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-build.txt
./run_app.py
```

Or run via module / offscreen smoke test:

```bash
python3 -m tileset_map_maker.main
QT_QPA_PLATFORM=offscreen python3 run_app.py --smoke-test
```

## Key Features

### Map Editor & Drawing Tools
- Multi-map projects with independent tabs, dimensions, tile sizes, backgrounds, and per-map Undo/Redo stacks.
- Vector tool strip (`Tools` panel): Brush (`B`), Eraser (`E`), Flood Fill (`G`), Line (`L`), Rectangle (`U`), Selection (`S`), Magic Wand (`W`), Object Tool (`V`), Collision Tool (`C`), Eyedropper (`I`), and Stamp (`T`).
- Tile transformations (90° rotation, horizontal/vertical flip), brush size, randomizer variants with no-repeat mode, and custom stamps.
- Layer management with groups, visibility, locking, opacity, blend modes, and collision/object layers.
- Collision editing on collision layers: dedicated tool for drawing rectangle/ellipse shapes with tile-grid snapping (optional free placement), selecting, moving, resizing and deleting shapes, blocking/trigger toggles, interaction labels and custom properties, full Undo/Redo, and collision-aware JSON/TMX export.
- Paths Generator & Terrain Generator for rapid 2D level prototyping.
- Interactive Minimap, Properties inspector with collapsible sections, and Operation History panel.
- Automatic autosave snapshots with crash recovery on startup.

Select a tile or a region in **Paths Generator**. **Automatic** uses recognized original variants first and can synthesize missing connections. **Prebuilt Tiles** keeps missing connections empty for manual assignment. **Texture Synthesis** builds variants from the selection. For a known RPG Maker VX 2×3 source, choose its dedicated mode.

### Tileset Preview, Library & Stamps
- Dedicated **Tileset Preview** canvas with zoom, 1:1 / Fit-to-View, grid overlay, sub-tile selection, and right-click **Create Stamp from Selection**.
- **Tileset Library** with folder hierarchy, search, filtering, sorting, favorites, recent items, and **List / Compact / Grid** view modes.
- Full **Stamps (Prefab) System** docked alongside Tileset Library: multi-layer stamps, layer mapping, cached pixel-art thumbnails, Global & Project scopes, folders, favorites/recents, Grid/List/Compact views, Transparent/Replace/Empty Only placement modes, Single/Continuous drag placement, anchor point editor, non-destructive rotation & flips, Stamp Randomizer, in-place Stamp Editor, and versioned JSON/ZIP import & export.

### Interface, Docking & Themes
- Full Photoshop-style dockable workspace: move, resize, dock, float, tabify, hide/restore panels, and save/load custom layouts.
- Built-in **Workspaces**: *Standard*, *Painting*, and *Asset Management*.
- Compact, adaptive **Tools** dock (auto-orients vertically on Left/Right, horizontally on Top/Bottom, wraps cleanly in narrow columns, and snaps to compact button width).
- Unified, customizable **Main Toolbar** with dynamic multi-row wrapping and drag-and-drop category reordering.
- Central **Theme System** with 4 built-in themes (*Dark*, *Studio Light*, *High Contrast*, *Forest Adventure*), custom Theme Editor, JSON theme import/export, live custom Accent Color picker (HEX/RGB + swatches), WCAG contrast checks, and global UI font scaling (8–20 pt).
- Remappable **Keyboard Shortcuts** with conflict detection and a live reference dialog, quick **Command Palette** (`Ctrl+K`), and full **English / Polish** localization.

### Import & Export
- Portable self-contained `.tmmap` v2 project container (embeds deduplicated tilesets, Paths, animated sprites, stamps, and `pixel_edits` for seamless Windows ↔ Linux sharing, with full backward compatibility for legacy `.tmmap` v1 JSON files and a built-in Missing Resources recovery dialog).
- High-resolution PNG export.
- Animated **GIF / APNG** export of the active map using tile and object animations (`File → Export Animated GIF...` / `Export Animated APNG...`) with frame count, playback speed, nearest-neighbor scale, transparent background and crop-to-content options; a clear error is shown when the active map has no visible animated tiles.
- Tiled **TMX / TSX** import and export.
- Game-ready bundle export.

## Hybrid Architecture (Python + PyQt6 + Rust Core)

Since **v9.0.0**, TileSet Map Maker uses a hybrid architecture:
- **Python + PyQt6** for UI, multi-monitor docking, themes, and project management, paired with **16×16 Static/Dynamic Chunk-Cached Rendering** (`ChunkCache` + in-place dirty-cell patching + viewport culling).
- **Compiled Rust Core (`native/` → `tmm_native`, PyO3 + Rayon)** for compute-heavy pixel flood fill, non-destructive RGBA diffing, multi-core Paths tile feature & edge compatibility analysis, zero-copy map flood fill & magic wand selection (`grid_flood_fill_u8`), and alpha scanning, with an automatic pure-Python fallback.
- **Zero-setup for end users:** Official Windows `.exe` and Linux releases (AppImage and Arch `.pkg.tar.zst`) bundle the compiled Rust Core binary automatically — end users do not need Rust or Python installed.
- **Reproducible benchmarks:** Run `QT_QPA_PLATFORM=offscreen python3 benchmarks/run_benchmarks_v3.py` (results stored in `benchmarks/`).

## Building Locally

- **Rust Core (developers running from source, requires Rust/Cargo):** `python3 build.py --target native`
- **Linux AppImage:** `./build-linux.sh` (or `python3 build.py --target appimage`)
- **Windows Portable EXE & Installer (on Windows, requires Inno Setup 6 for Setup):** `python build.py --target windows-all` (or `--target exe` / `--target installer`)
- **Windows EXE (from Linux via Wine):** `bash build-windows.sh`
- **GPL Source Archive:** `python3 build.py --target source`

For automated GitHub Actions builds and releases, see [RELEASING.md](RELEASING.md).

## Tests & Quality Checks

```bash
# Fast i18n completeness check (< 1s)
python3 scripts/check_i18n.py

# Full unittest suite
QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests -p "test_*.py" -q

# License compliance & SBOM check
python3 scripts/check_licenses.py
```

## License

TileSet Map Maker source code is licensed under the **GNU General Public License v2.0 or later (`GPL-2.0-or-later`)**. See [LICENSE](LICENSE) (binding English text), [LICENSE.pl.md](LICENSE.pl.md) (non-binding Polish summary), and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Website source lives in the `web/` Astro project (managed together with the desktop application in this repository).
