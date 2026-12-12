**[English](CHANGELOG.md)** | **[Polski](CHANGELOG.pl.md)**

# Changelog

All notable changes to **TileSet Map Maker** are documented in this file.

## [Unreleased]

## [6.2.0] - 2026-12-12

### Improvements
- **Universal Tile-Size Support (Square & Rectangular):** Normalized all tileset/autotile `QImage` pipelines (`extract_packed_tileset_image`, `synthesize_from_tileset_context`, `synthesize_vx_ace_from_2x2`, `synthesize_from_single_tile`, `RPGAutotile.load_source_image`, `rebuild_atlas`, and PIL fallback) to `Format_ARGB32`, added full `tile_width × tile_height` support across `detect_autotile_format`, `synthesize_from_single_tile`, `PathGeneratorDialog`, and `RPGAutotile` (verified pixel-exact across 22 sizes from `8×8` to `256×256` including `16×32`, `32×48`, `48×64`, `64×128`, `18×18`, `20×30`), and included config dimensions + `cacheKey()` in `AssetManager.get_tile_pixmap` with automatic cache invalidation in `TilesetSlicerDialog`.

### Bug fixes
- **Tileset Library Folder Expansion State:** Stopped `import_folder_from_path` and file imports from expanding every folder in the library; existing expanded/collapsed folders and scroll position are preserved, newly imported folders start collapsed by default, and search filtering no longer overwrites saved expansion state.
- **Default Tileset Import Size Persistence:** Fixed `PreferencesDialog` creating a separate `ConfigManager` instance (which prevented changes from taking effect immediately and overwrote them on exit), bound `AssetManager` to the live `ConfigManager` import defaults for all import paths (single, multi, folder, subfolder, Drag & Drop), and added independent `default_tile_width`/`default_tile_height` support to `TilesetImportDialog`.

## [6.1.2] - 2026-12-07

### Bug fixes
- Made dock panels scrollable in small windows, allowing the main window to be resized without losing access to panel controls.
- Fixed stale stamp thumbnails and misleading startup warnings when a referenced tileset has not yet been restored; missing tilesets can still be remapped.
- Preserved detailed 2×2 path outlines when the interior and surrounding terrain have similar colors, including snowy terrain.
- Retained the original detailed borders of 3×3 paths with a missing center and the outer terrain around compact, multilayer 2×2 paths.

## [6.1.1] - 2026-12-07

### Bug fixes
- Fixed an application startup crash caused by an unresolved stamp tool type annotation.
- Improved 2×2 paths by preserving detailed source contours and textures, including dirt, stone, sand, and transparent grass openings. Straight sections and bends no longer repeat the motif's rim as stripes inside the path. Grass end caps now taper around the center of the path. For 3×3 selections with a missing center, the generator reconstructs the interior from the surrounding terrain and preserves the surrounding bands.

## [6.1.0] - 2026-12-07

### What's new
- **Complete Stamps (Prefab) System:** Added a dedicated dockable **Stamps** library panel (tabbed alongside Tileset Library) with multi-layer stamps, layer mapping (`LayerMappingDialog`), cached multi-layer pixel-art thumbnails, Global & Project scopes, folders, favorites/recents, Grid/List/Compact views, Transparent/Replace/Empty Only placement modes, Single & Continuous placement, anchor points, non-destructive transforms, Stamp Randomizer, in-place `StampEditorDialog`, direct **Create Stamp from Tileset Selection**, and safe versioned JSON/ZIP import & export with zip-slip protection.
- **Contextual Tool Options Strip & Status Bar Zoom Controls:** Added a compact contextual bar directly above the map canvas (auto-adapting to Brush, Eraser, Selection/Wand, Stamp, Fill/Line/Rect, and auto-hiding for Object/Eyedropper) plus right-aligned compact zoom controls (`−`, `%`, `+`) in the status bar.
- **Logical MainToolBar & 8-Menu Hierarchy:** Reorganized the single adaptive top toolbar into 13 clear functional categories (*Project*, *History*, *Selection*, *View*, *Generators*, *Transform*, *Randomizer*, *Brush*, *Stamps*, *Map*, *Import & Export*, *Workspace*, *Application*) and restructured the top menu bar into 8 focused menus (*File*, *Edit*, *View*, *Map*, *Layer*, *Tileset*, *Tools*, *Help*).

### Improvements
- **Unified Contextual Tool Bar:** Replaced the unstyled transparent contextual strip with a dedicated `ContextToolBar` widget styled via shared `ThemeManager` tokens matching `MainToolBar` across all built-in and custom themes, accent colors, font scales, and DPI settings. Added `IconFactory` icons to all contextual actions (including Cut, Copy, Paste, Clear Contents, Save Stamp, Rotate, Flip H/V, Continuous Placement, Randomizer, Reroll, Reset), subtle vertical group separators, a theme-aware `SwitchToggle` pill for Allow Partial, inline Brush/Eraser size and Stamp selectors, constant content-derived bar height (zero canvas jump when switching tools), and an adaptive overflow menu on narrow windows.
- **Theme-Aware Tools Panel:** Updated `ToolPanel` to 3 clean logical groups (*Drawing* | *Selection* | *Other*) and migrated active-tool styling to `ThemeManager` tokens so active tools automatically match every theme and custom accent color.
- **Non-Destructive Stamp Capture:** Saving a map selection as a stamp now captures multiple layers without modifying the map or overwriting the Copy/Paste clipboard.

### Bug fixes
- **Paths Generator (2×3 RPG Maker VX):** Aligned `SUBTILES_VX_ACE` to the official RPG Maker VX/Ace/MV/MZ `FLOOR_AUTOTILE_TABLE` (verified across all 256 8-neighbor masks and 47 canonical shapes), enforced pixel-exact nearest-neighbor `CompositionMode_Source` atlas assembly, fixed stale tile-region cache retention in `AssetManager` and `RenderEngine` when regenerating autotiles, and fixed wall details repeating across the open interior of thick-rimmed pits.
- **Paths Generator Selection Label:** Fixed the selected area label displaying pixel coordinates (`384×0 px`) instead of actual pixel dimensions (`64×96 px`).
- Fixed `ContextToolBar` widget teardown so previous tool controls never overlap after switching tools.
- **Smoother generated paths.** Straight sections and bends now follow the same contour for centered 2×2 and 3×3 terrain motifs. Grass openings keep their transparent centers, and water and earth paths no longer repeat a rounded cap along each straight section.
- **RPG Maker VX 2×3 foliage and stone borders.** Leaves extending into a flat center no longer repeat inside painted areas. At abrupt joins in a translucent stone bevel, the generator adjusts only the inner lip within three pixels of the seam on 32 px tiles. Opaque stone retains its original colors and texture.
- Fixed a faint shadow inside concave VX pit corners. The native VX corrections now run only for native VX sources. Square 2×2 and 3×3 selections use their own synthesis rules for textured and empty centers.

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
