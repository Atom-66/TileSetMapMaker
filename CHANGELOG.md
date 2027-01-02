**[English](CHANGELOG.md)** | **[Polski](CHANGELOG.pl.md)**

# Changelog

All notable changes to **TileSet Map Maker** are documented in this file.

## [9.20.7] - 2027-01-02

### Fixed — Up-to-date documentation, export dialog accuracy and web/docs alignment

- **Documentation matches the code (`README.md`, `README.pl.md`, `RELEASING.md`, `RELEASING.pl.md`, `SECURITY.md`, `SECURITY.pl.md`):** README describes the actual autosave snapshots with startup crash recovery, remappable keyboard shortcuts with conflict detection, and all shipped package formats including the Arch `.pkg.tar.zst` package (instead of a fixed "three packages" wording). RELEASING documents the `packaging/arch/PKGBUILD` version bump, the Arch package asset, `SHA256SUMS.txt.sig` and `update-manifest.json`/`.sig` assets and current 9.x examples; SECURITY lists the current supported 9.x series.
- **Website feature copy (`web/src/content/en.ts`, `web/src/content/pl.ts`):** tool list now includes the Collision tool (`C`) — eleven tools instead of ten — and the export feature chip describes autosave with crash recovery.
- **PNG export dialog (`ui/dialogs/export_dialog.py`, `core/localization.py`):** the info label shows real tile dimensions (`tile_width×tile_height`, e.g. `32×48`) instead of a square; switching export scope to **All maps** now turns the destination into an output folder (label, directory browse dialog, folder used by `export_maps_png`), switching back restores a `.png` file path, and the success message for **All maps** reports the output folder instead of a file path. New EN/PL keys: `dialog.export.path_directory`, `dialog.export.browse_dir_title`, `dialog.export.success_all`.
- **Verification:** `scripts/check_i18n.py` passes (2031 EN/PL keys, 6 bilingual doc pairs), `tests.test_phase1_integrity` + `tests.test_preferences_system` pass (8 tests), `run_app.py --smoke-test` exits 0, `scripts/run_tests_parallel.py --workers 6` passes all 119 test modules, and `web/scripts/check-locales.mjs` reports EN/PL content in sync.

## [9.20.6] - 2027-01-02

### Fixed — Outdated tests updated to the v2 `.tmmap` ZIP format, current translations and test-mode startup

- **v2 `.tmmap` ZIP container tests (`tests/test_phase10_release.py`, `tests/test_paths_tmx_png_and_tools.py`, `tests/test_licensing_and_about.py`):** save/load cycle checks now read `manifest.json` from the ZIP archive instead of decrypting the binary container as UTF-8 JSON; PNG map save/reload tests verify embedded `resources/sha256_*` blobs, `resource_index`/`embedded_resource` manifest entries and portability after deleting the source image and moving the project directory (no sibling `assets/` directory); licensing export checks inspect the UTF-8 manifest and TMX text for GPL/watermark absence.
- **Current bilingual labels (`tests/test_stage2_palette_verification.py`):** Properties panel label assertions now compare against the current `properties.single_tile`, `properties.tileset_block`, `properties.cell` and `properties.tiles` translations in both Polish and English, including verification that switching language updates the displayed type label.
- **HUD and subprocess startup (`tests/test_roadmap_completion.py`, `tests/test_map_selection_system.py`, `tests/test_library_move_selection.py`, `tests/test_language_persistence.py`, `ui/main_window.py`):** the HUD render test asserts the opt-in `show_hud` default is `False` and enables the overlay explicitly before rendering; `MainWindow` recognizes `TILESET_MM_TESTING=1` (in addition to `unittest`/`--smoke-test`) to skip startup recovery/onboarding and background update scheduling, and subprocess shortcut/library/language tests set it so modal onboarding cannot block or timeout the test scenario.
- **Verification:** targeted 68 tests pass, `scripts/run_tests_parallel.py --workers 6` passes 119/119 modules, `scripts/check_i18n.py` passes (2028 keys) and `run_app.py --smoke-test` exits 0.

## [9.20.5] - 2027-01-02

### Fixed — Complete UI localization (file filters, tooltips, placeholders) and View/minimap retranslation

- **Localized dialog filters and action tooltips (`ui/dialogs/export_selected_tiles_dialog.py`, `ui/dialogs/missing_resources_dialog.py`, `ui/dialogs/pixel_editor_dialog.py`):** PNG/ZIP/image file-dialog filters and the pixel editor undo/redo tooltips now come from EN/PL translation keys (`dialog.export_selected_tiles.png_filter` / `zip_filter`, `dialog.missing_resources.images_filter`, `pixel_editor.png_filter`, `tooltip.with_shortcut`), so language switching updates every label in both directions.
- **Translated placeholders and defaults (`ui/dialogs/preferences_dialog.py`, `ui/properties_panel.py`):** the accent-color placeholder is built from `appearance.accent.placeholder` with named parameters, the default export filename prefix uses `settings.export_default_prefix_value` (`tile` / `kafelek`) and the collision properties placeholder uses `properties.collision_properties_placeholder`. Native language endonyms (`English`, `Polski`) remain untranslated and are documented as explicit audit exceptions in `core/localization_audit.py`.
- **View menu and minimap retranslation (`ui/main_window.py`):** restored a dedicated `Minimap` / `Minimapa` visibility toggle in the View menu synced with the minimap dock visibility; all View menu items (Layout, Dockable Panels, Minimap, Map Tabs, Workspace, Customize Toolbars) and dock submenu labels now retranslate correctly between Polish and English.
- **Regression tests (`tests/test_i18n_hardcoded_strings_regression.py`):** verify new EN/PL keys and shortcut formatting, native language names and accent placeholder in Preferences, and both-way View/minimap/dock menu retranslation on a real MainWindow; the localization audit and `scripts/check_i18n.py` pass with zero hardcoded UI strings.

## [9.20.4] - 2027-01-02

### Fixed — Unpinched blue_water path arms and predictable selection cancellation

- **Symmetric `blue_water` path arms (`core/rpg_autotile.py`):** 3×3 block synthesis now selects balanced strip phases against an upper-quartile navigable width instead of the median (which often landed tile seams on narrowed curved-bank dips), anchors inner-corner radii to the adjacent arm seam bank depth (with a wider outlier tolerance), and repairs eroded inner-corner bank wedges in artist-drawn 2×2 companion strips from the radial bank without moving seam rows/columns. Result: the blue water crossroad keeps ≥18 px water on every arm seam, center left/right water widths within 2 px, continuous left-arm/center seams (≤2 px step) and ≥10 shoreline bank pixels in all four 8×8 inner corners.
- **Escape/FocusOut during selection (`ui/map_canvas.py`):** a single `Escape` (or `FocusOut`) while a selection drag or move gesture is in progress now cancels only that gesture and keeps the previously committed selection intact; `Escape` with no active gesture still clears the selection. The next drag inside the preserved selection therefore moves tiles predictably instead of starting a new selection.
- **Regression tests (`tests/test_blue_water_arms_and_selection_escape.py`):** locks blue_water crossroad arm widths/symmetry and inner-corner shoreline coverage, plus Escape/FocusOut cancellation during move gestures followed by a predictable selection move and final Escape clear.

## [9.20.3] - 2027-01-02

### Fixed — Configuration and tileset library resilience to corrupt/missing files

- **Tileset library keeps entries with missing files (`core/config_manager.py`, `ui/tileset_palette_widget.py`):** `ConfigManager.restore_tileset_library()` no longer skips saved assets whose file is missing on disk. Such entries stay registered with their metadata, tileset configuration and folder membership, are flagged as missing (`file_info["missing"]`) and reported by `AssetManager.get_missing_assets()`, so the library shows them with a localized “missing file” marker/tooltip and they can be relinked via Missing Resources or removed deliberately. Saving the library no longer drops them.
- **Corrupt `app_config.json` preserved before overwrite (`core/config_manager.py`, `ui/main_window.py`):** `ConfigManager.load()` backs up unreadable or non-object configuration files to `<config>.corrupt-<timestamp>.bak` before falling back to defaults, logs the error and exposes `config_load_recovered` / `config_load_error` / `corrupt_backup_path`. `ConfigManager.save()` verifies the existing file and refuses to overwrite a corrupt file unless a backup was created successfully. `MainWindow` shows a warning banner in the UI naming the preserved backup file. New EN/PL notification and palette strings.
- **Regression tests (`tests/test_config_resilience.py`):** corrupt JSON and non-object roots create a `.corrupt-*.bak` copy with original bytes and fall back to defaults; `save()` preserves externally corrupted files before writing; valid configs load and save unchanged without backups; missing-file library entries survive restore → save → reload as missing with folder/metadata intact and relink clears the missing state; corrupted config shows the UI recovery banner.

## [9.20.2] - 2027-01-02

### Fixed — Theme-token styling for Layers panel and dialogs (Studio Light / High Contrast / custom accent)

- **Layers panel (`ui/layer_panel.py`, `ui/theme_manager.py`, `ui/styles.py`):** removed hardcoded dark-theme inline styles from the opacity/blend labels, blend-mode combo box and action tool buttons. They now use global theme QSS rules (`#LayerPanel QLabel[layerInfo="true"]`, `#LayerPanel QComboBox`, `#LayerPanel QToolButton`) built from theme tokens, with hover/pressed states driven by the user accent (`palette(highlight)` / `palette(link)` / `palette(link-visited)`). Accent-only live updates re-polish these controls and primary buttons, and the application `HighlightedText` palette role now picks the contrast-optimal on-accent color so Studio Light, High Contrast and custom accents stay readable.
- **Dialogs and widgets (`ui/dialogs/export_dialog.py`, `ui/dialogs/shortcuts_dialog.py`, `ui/paths_panel.py`, `ui/widgets/update_toast.py`, `ui/dialogs/tile_randomizer_dialog.py`, `ui/dialogs/about_dialog.py`, `ui/dialogs/preferences_dialog.py`, `ui/dialogs/update_dialog.py`):** informational/muted labels use theme-token properties (`infoText`, `sectionLabel`, `emptyHint`) instead of `#a1a1aa/#71717a/#94a3b8`; the About overview footer follows `text_secondary` and refreshes on theme changes; Preferences Save and Export/TMX primary buttons use the `primary` accent style instead of `#2563eb/#1d4ed8`; the Tile Randomizer table and Update Toast frame/progress/badge use global QSS `surface_alt`, `success` and token colors instead of hardcoded `#18181b/#22c55e/#16a34a`; custom color preview buttons pick a contrast-optimal text color. Update Toast now uses real theme token keys (`panel_bg`, `text_primary`, `text_secondary`, `success`).
- **Regression tests (`tests/test_theme_hardcoded_colors.py`):** source scan forbids the legacy dark/blue literals in the themed widgets, and offscreen renders verify Dark, Studio Light, High Contrast and custom accent `#e85d04` colors for the Layers panel, Export/Shortcuts/Preferences/About/Randomizer/Update dialogs, Paths empty hint and Update Toast, including rendered label contrast ≥ 4.5:1, accent hover/button colors, live accent refresh and saved screenshots.

## [9.20.1] - 2027-01-02

### Fixed — Shortcut conflicts, live Shortcuts dialog and unified shortcut registration

- **Shortcut `V` conflict resolved (`ui/map_canvas.py`, `core/shortcuts.py`, `ui/main_window.py`):** `V` now selects only the **Object** tool. Vertical flip is available on **`Shift+V`** and horizontal flip on **`H` / `Shift+H`**, consistently for the brush, selection, stamp and object tool (previously `V` was intercepted by the Object tool QAction and vertical flip was unreachable). Fixed the selection flip paths that referenced a non-existent `has_selection` attribute; `SelectTool` selection state is now checked through `_selected_cells()`, so `R`, `H` and `Shift+V` work on selections.
- **Truthful Shortcuts dialog (`ui/dialogs/shortcuts_dialog.py`):** the dialog is now built from the live `ShortcutManager` plus the shared `CANVAS_SHORTCUTS` description used by `MapCanvas`, so it shows the real, working shortcuts (including `Ctrl+Shift+S`, `Ctrl+K`, `Ctrl+,`, `Q`, `F11`, `Ctrl+X`, `Ctrl+A`, `Ctrl+C/V`, `Delete / Backspace`, `R / Shift+R`, `H / Shift+H`, `Shift+V`, `+ / -`, `Ctrl+D`) with no duplicated `V` row and no stale entries. Rows rebuild on language change in EN/PL.
- **Unified shortcut registration (`core/shortcuts.py`, `ui/main_window.py`, `ui/dialogs/preferences_dialog.py`):** every key in `DEFAULT_SHORTCUTS` is now registered on a real `QAction` through `ShortcutManager`, including `copy`, `cut`, `paste`, `delete` (supports alternative sequences separated by `;`, e.g. `Delete; Backspace`), `select_all`, `save_as`, `command_search`, `preferences`, `zoom_in/out/reset`, `exit` and `fullscreen`; dead `radial`/`paste_stamp` entries were removed. Hardcoded per-action `setShortcut()` calls were removed, the grid menu mirror stays in sync with the live action, and Preferences uses the same order and normalized conflict detection.
- **Text input safety:** tool and editing shortcuts remain widget-scoped to the canvas, `Q` ignores modifier combinations, and typing letters/Delete/Backspace in search fields no longer changes the active tool or map contents.
- **Regression tests (`tests/test_shortcut_conflicts.py`):** QTest on a real `MainWindow` verifies unique registered shortcuts with no dead mappings, plain `V` selecting Object without flipping, `Shift+V`/`H`/`Shift+H` flipping brush, selection, object and stamp, text field typing leaving tool and map untouched, Shortcuts dialog rows matching live actions and localizing in EN/PL, shortcut customization via `ShortcutManager` with conflict rejection, and canvas-scoped tool action contexts.

## [9.20.0] - 2027-01-02

### Added — Collision layer management and collision shape editing UI

- **Collision layers in the Layers panel (`ui/layer_panel.py`, `ui/main_window.py`):** new **New Collision Layer** toolbar button, context-menu entry and Layer menu action create a `layer_type="collision"` layer through `LayerAddCommand` (major Undo/Redo and dirty tracking). The context menu gains a **Layer Type** submenu (`Tile` / `Object` / `Collision`) backed by the new `LayerTypeChangeCommand`; switching a layer that contains tiles (or collision shapes) away from its type asks for confirmation first so data is never hidden silently. Collision layers show a dedicated icon, type tooltip and collision count in the tree. All texts are localized in EN/PL.
- **Collision drawing/editing tool (`core/tools/collision_tool.py`, `core/tools/__init__.py`, `ui/tool_panel.py`, `ui/map_canvas.py`, `ui/main_window.py`):** new **Collision** tool (`C` shortcut, tool panel button, Tools menu entry, context toolbar) works on the active collision layer. Draw rectangle or ellipse shapes by dragging (tile-grid snapping on by default, optional free placement via the **Snap to Grid** toggle), select shapes, move them, resize them with corner handles, delete them (Delete key, context toolbar button) and cancel in-progress drags with Esc; every operation goes through Undo/Redo (`CollisionAddCommand`, `CollisionUpdateCommand`, `CollisionRemoveCommand`).
- **Collision properties and canvas preview (`ui/properties_panel.py`, `core/render_engine.py`):** the Properties panel shows `blocking`, `trigger`, `interaction_label` and custom `properties` for the selected collision shape with undoable commits. The canvas/renderer draws a dashed creation preview and accent selection handles for the edited shape, keeping the existing red = blocking / blue = trigger-walkable collision visualization (renderer still draws collisions only for `layer_type == "collision"`).
- **Save/export consistency (`core/external_formats.py`):** TMX export writes the collision interaction label as `tileset_map_maker.interaction_label` and import restores it (instead of falling back to the object name), so `.tmmap`, TMX round-trips and `ProjectIO.export_collision_json()` preserve shape, `blocking`, `trigger`, label and properties for `walkable` / `get_interactions_at` gameplay data.
- **Docs and new icon:** README.md / README.pl.md document the collision tool and layer workflow; new `icons/outline/collision.svg` icon registered in `IconFactory`, shortcut described in the Shortcuts dialog and Preferences list.
- **Regression tests (`tests/test_collision_ui.py`):** collision layer creation + Undo/Redo and panel display, layer type switching with tile/collision confirmation, rectangle and ellipse drawing with grid snap and free mode (tool API and real canvas mouse events), selection/move/resize/delete/cancel with Undo/Redo, Properties panel fields + Undo/Redo, renderer colors and collision-layer-only drawing, selection/preview overlays, `.tmmap` + JSON + TMX export/import round-trips, `walkable`, offscreen canvas PNG screenshot with pixel checks, and MainWindow tool/context-toolbar/shortcut/EN-PL integration.

## [9.19.0] - 2027-01-02

### Added — Working animated GIF/APNG map export with UI access

- **Pillow animation backend (`core/project_io.py`):** `ProjectIO.export_animated_map()` no longer relies on `QImageWriter` (which failed with `Unsupported image format` and could not write multi-frame animations). Frames are rendered from the active map's `MapItem` animations via `manual_frame` into RGBA images and written with Pillow: multi-frame GIF (`save_all`, palette + reserved transparency index, per-frame durations, `loop=0`, `disposal=1`) and APNG (`format="PNG"`, `save_all`, per-frame durations, `loop=0`). `scale` uses nearest-neighbor (`Image.Resampling.NEAREST`), `transparent_bg` preserves alpha, `crop_to_content` and `frame_count` work as before, and the new `speed` option scales frame durations. `export_gif()` / `export_apng()` keep their signatures.
- **Safe errors and atomic writes:** `export_animated_map()` reports a localized EN/PL error (`error.animated.no_animation`, `error.animated.unsupported_format`, `error.animated.write_failed`) when the active map has no visible animated tiles or writing fails; files are written to a temporary file in the destination directory and moved with `os.replace`, so a failed export never leaves a partial file or overwrites an existing one.
- **UI integration (`ui/dialogs/animated_export_dialog.py`, `ui/main_window.py`):** new File menu actions **Export Animated GIF...** and **Export Animated APNG...** (also registered in the `import_export` toolbar category) open `AnimatedExportDialog` with file path, scale (1×/2×/4×/8×), frame count (Auto or fixed), playback speed (0.25×–4×), export area (full map / crop to content) and transparent background, plus a summary of animated tiles/frames/map size. The dialog calls `ProjectIO.export_gif()` / `export_apng()` and shows the concrete error on failure. All new interface texts have EN/PL translations and are refreshed on language change.
- **Docs:** README.md and README.pl.md describe the actual animated GIF/APNG export workflow.
- **Regression tests (`tests/test_animated_export.py`):** multi-frame GIF and APNG export (PIL and Qt read the files, `n_frames == 3`, expected dimensions, pixel colors per frame, transparent corners, per-frame durations), no-animation error leaves no partial file and does not overwrite an existing file, EN/PL error messages, nearest-neighbor scaling with opaque background, frame count/speed/crop options, dialog export flow for GIF and APNG and localized dialog titles, plus MainWindow actions/menu/toolbar entries and language switching.

## [9.18.1] - 2027-01-02

### Fixed — TMX import preserves non-square tiles (tilewidth != tileheight)

- **Rectangular map grid on import (`core/external_formats.py`):** `TiledTMX.import_project()` now creates the project with `tile_size=tile_width`, `tile_width=tile_width` and `tile_height=tile_height` instead of flattening the map to `tile_width × tile_width`. A 32×48 TMX map keeps `map.tile_width == 32`, `map.tile_height == 48`, and imported tiles keep `source_w == 32`, `source_h == 48`, `dest_w == 32`, `dest_h == 48`.
- **Consistent Y math:** tile objects convert pixel positions to rows with `tile_height` (`int(y // tile_height)`) instead of `tile_width`, so objects land in the correct Y cell; layer offsets, free objects, image layers and collision coordinates already use `tile_height` for Y and keep working with the real map height.
- **No false warning:** the importer no longer adds the "Niekwadratowe kafelki TMX … użyto rozmiaru siatki tile_width px" warning for tall maps. Non-positive `tilewidth`/`tileheight`/map dimensions still raise `ExternalFormatError`.
- **Regression tests (`tests/test_tmx_rectangular_tiles.py`):** 32×48 TMX imported from CSV and base64 keeps map/tile dimensions, tile grid rows, layer X/Y offsets, tile object placement, free objects, collisions, image layers and tile offsets; export → import round-trip preserves the rectangular geometry; invalid tile sizes are rejected.

## [9.18.0] - 2027-01-02

### Added — Scoped TMX export for multi-map projects (active map or all maps)

- **TMX export scope dialog (`ui/dialogs/export_dialog.py`, `ui/main_window.py`):** when a project contains more than one map, `MainWindow.export_tmx_dialog()` now opens `TmxExportScopeDialog` instead of silently exporting only the active map. The dialog shows the project name, map count and explains both scopes, with localized EN/PL texts for `Active map only ('<name>')` and `All maps (separate .tmx files)`. Single-map projects keep the previous save-file flow.
- **Explicit warning for active-only export:** choosing only the active map in a multi-map project shows a warning naming the active map and the number of other maps that will NOT be saved to TMX, with an `Export Active Map Only` confirmation button and a Cancel option.
- **Export all maps (`core/project_io.py`):** new `ProjectIO.export_maps_tmx(project, asset_manager, output_dir)` writes one `<safe map name>.tmx` per project map (same safe-name rules as `export_maps_png`, Unicode preserved, invalid characters replaced with `_`, empty names fall back to the map id, duplicate names get `_2`, `_3`, … suffixes so no map is overwritten), temporarily switches `project.active_map_id` per map and always restores the original active map in a `finally` block. `ProjectIO.export_tmx(project, asset_manager, file_path)` keeps its existing signature and active-map behavior for compatibility.
- **Atomic TMX write (`core/external_formats.py`):** `TiledTMX.export_project()` now writes the TMX to a temporary file in the target directory, fsyncs it and atomically replaces the destination, cleaning up the temp file on failure.
- **Regression tests (`tests/test_tmx_multimap_export.py`):** 3-map project exports 3 safely named `.tmx` files with matching map ids, dimensions and tile contents, active map id unchanged, active-only export keeps its signature, duplicate names stay unique, failed export restores the active map without leaving partial TMX/temp files, scope dialog options, MainWindow all-maps flow and active-only warning flow.

## [9.17.11] - 2027-01-02

### Fixed — TMX export: layer groups, empty layers and unmapped tiles

- **Layer groups in TMX export (`core/external_formats.py`):** layer groups are exported as `<group>` elements preserving hierarchy, group id, visibility, opacity, offsets, lock state and custom properties, with child layers nested inside instead of being skipped. `TiledTMX.import_project()` restores saved group ids and strips internal `tileset_map_maker.*` properties from group properties, so a hidden group survives the round-trip and its children stay effectively hidden with the correct effective opacity and offsets.
- **Empty layers are no longer dropped:** every tile layer (including layers without tiles) is written as `<layer>` with all-zero data plus name, visibility, opacity, offsets, lock state and properties; empty object/collision layers are written as `<objectgroup>` with the same metadata. Round-trip import preserves their names, types, properties and ids.
- **Missing GID mapping raises instead of silently writing 0:** a tile whose `(asset_id, source_x, source_y)` has no TMX GID mapping (custom sub-rect, unknown or missing asset) now raises `ExternalFormatError` naming the layer and the asset instead of disappearing from the exported map.
- **Paired `<layer>`/`<objectgroup>` metadata (`core/external_formats.py`):** when an `<objectgroup>` references an already imported layer through `tileset_map_maker.layer_id` (a layer with both tiles and objects), its metadata no longer overwrites the `<layer>` values.
- **Regression tests (`tests/test_tmx_export_group_visibility.py`):** hidden group round-trip with effective visibility/opacity/offset and rendering check, empty tile and collision layer metadata, unmapped tile/asset exceptions with layer and asset names, and objectgroup not overriding paired layer metadata.

## [9.17.10] - 2027-01-02

### Fixed — Undoable object property edits and values containing commas

- **Undoable command (`core/history.py`):** new `ObjectPropertyChangeCommand` stores the exact before/after `object_type`, `interaction_label`, `interaction_radius`, `properties` and `property_types` for an object identified by map/layer/object id. Undo restores the previous values, Redo reapplies them in one history step, the layer revision is bumped, the map and project are marked modified, and a missing map/layer/object is handled safely.
- **Properties panel commit flow (`ui/properties_panel.py`, `ui/main_window.py`):** editing fields still commits on `editingFinished`, but only when the field values actually changed compared to the loaded state; a commit executes the command and pushes it into the active map's history (resolved per map through `MainWindow.get_map_history`). No empty history entries are produced for unchanged fields or formatting-only input, the panel reloads fields after edits, Undo/Redo and external model changes, and changing selection or removing the selected object mid-edit never writes into the wrong object or raises.
- **Comma-safe property codec (`ui/properties_panel.py`):** property values are backslash-escaped for `,` and `\` when formatted (`note=Hello\, world:string`) and split only on unescaped commas that begin a new `key=` entry, while still accepting legacy `key=value:type` input and plain commas inside values (`note=Hello, world:string`). Empty property names are ignored, unknown type suffixes stay part of the value instead of being truncated, and integer/float/boolean/string values round-trip without data loss.
- **Regression tests (`tests/test_object_properties_undo.py`):** cover edit → Undo restoring exact values and panel fields, Redo reapplying, no history entry for unchanged/formatting-only input, comma value round-trip and legacy format, empty-name validation, per-map histories for objects from different maps, selection change/removal during editing, and MainWindow wiring of Undo/Redo with panel refresh.

## [9.17.9] - 2027-01-02

### Fixed — Rectangular tile maps (e.g. 32×48): overlays, selection, object handles, tool hit-testing and chunk cache

- **Rendering overlays (`core/render_engine.py`):** introduced a shared `_tile_dims(project)` helper (`tile_width`, `tile_height`) used across previews, selection rectangle/cells/region, selected-object bounding boxes/handles and `calculate_content_bounding_box()`. On non-square maps previews and selection no longer render square `tile_size × tile_size` cells shifted upward, so `crop_to_content` PNG export crops the exact content area and object handles sit on the object.
- **Rectangular chunk cache (`core/render_engine.py`, `ui/minimap_widget.py`):** chunk caching is enabled for `tile_width != tile_height` again. Chunk keys now include both tile dimensions, chunk pixel geometry uses `CHUNK_SIZE * tile_width` × `CHUNK_SIZE * tile_height`, and the fast static draw path, dirty-cell in-place patching, LOD scaling and minimap overview all use rectangular coordinates. Cached rendering produces pixel-identical output to the uncached path with cache hits on repeated draws.
- **Tools on rectangular grids (`core/tools/select_tool.py`, `eraser.py`, `object_tool.py`, `eyedropper.py`, `base.py`):** added `tile_dims()` and used it for selection move/paste/preview `free_y` offsets, eraser object hit-testing and multi-cell footprints, object hit-testing, dragging/snapping, gizmo handles and align/distribute, plus eyedropper cell and PNG raster slicing.
- **Other Y-dependent paths (`models/map_model.py`, `models/project.py`, `core/project_io.py`, `core/external_formats.py`, `ui/properties_panel.py`, `ui/map_canvas.py`):** map resize, interaction lookup, project validation/collision export, TMX object coordinates/pixel-edit atlases, dirty-rect estimation and the properties panel tile-size label now respect `tile_height`/`tile_width`.
- **Regression tests (`tests/test_rectangular_tile_grid.py`):** cover 32×48 tile placement pixels, previews, selection rect/cells/region, object handles, content bounding box and cropped PNG export, cached vs uncached pixel parity and cache hits, selection item moves, eraser/eyedropper/object tools and vertical alignment.

## [9.17.8] - 2027-01-02

### Fixed — Layer edits mark the project as modified and refresh the window title

- **Layer panel dirty tracking (`ui/layer_panel.py`, `models/project.py`):** toggling visibility, lock or auto-tiling, renaming a layer, changing opacity or blend mode, moving a layer up/down, changing a layer's group and drag-reordering the tree now mark both the active map and the project as modified through a shared `_mark_dirty()` helper, so the window title shows `*`, the map tab shows its dirty indicator and closing the window asks to save unsaved changes. `Project` layer mutators (`add_layer`, `add_group`, `remove_layer`, `duplicate_layer`, `duplicate_group`, `move_layer`) also mark the project modified.
- **History commands (`core/history.py`, `ui/layer_panel.py`):** `LayerMoveCommand.execute()/undo()` mark map/project dirty (when the move succeeds) and accept an `on_change` callback so the layer tree refreshes after Undo/Redo; `LayerAddCommand` marks map/project dirty, keeps the active layer unchanged when adding a group instead of pointing it at a group, and supports `on_change`. Adding a group in the layer panel now goes through `LayerAddCommand` so it is undoable/redoable and refreshes the panel.
- **Regression tests (`tests/test_layer_property_dirty_state.py`):** cover visibility, lock, auto-tile toggle, rename, opacity, blend, move up/down with Undo/Redo dirty state, add group with Undo/Redo, `.tmmap` save→reload persistence, `*` in the window title after every edit and the unsaved-changes close prompt.

## [9.17.7] - 2027-01-02

### Fixed — Undoable map closing and per-map unsaved-changes indicator

- **Per-map dirty tracking (`ui/main_window.py`, `ui/map_tab_bar.py`, `models/map_model.py`):** `MainWindow` now tracks unsaved work for every map (modified `MapModel` or per-map undo history ahead of its last-save marker) and feeds it to `MapTabBar.set_dirty_maps()`/`set_map_dirty()`. Inactive (and active) dirty maps show a `●` dot in the tab label plus an “unsaved changes” tooltip, updated live on edits, undo/redo, map switches, renames and saves; clean maps have no dot. Fresh maps created implicitly or via `MapModel.from_dict()` start clean because the implicit default layer is not a user edit.
- **Undoable map removal (`core/history.py`, `ui/main_window.py`, `ui/map_tab_bar.py`):** closing a map now runs through the new `RemoveMapCommand`, which snapshots the whole `MapModel` (layers, tiles, objects, properties, ids), its position in `project.maps` and the active map id; Undo restores the exact map (tab, layers and tiles) while Redo removes it again. The command lives in the remaining active map's history so Ctrl+Z/Ctrl+Y keep toggling; the map's old history is dropped on close and a fresh isolated history is created after undo, so no per-map history leaks. The minimum-one-map rule is enforced in the UI, the command and `Project.remove_map()`.
- **Dirty close confirmation (`ui/map_tab_bar.py`, `core/localization.py`):** closing a map with unsaved changes asks with a dedicated warning explaining that the map's layers and tiles are removed from the project and can only be restored via Undo (Ctrl+Z), defaulting to No; clean maps keep the regular confirmation. A status-bar hint after closing reminds the user about Ctrl+Z. New EN/PL keys: `map.delete_dirty_confirm`, `map.close_dirty_title`, `map.delete_command`, `map.closed_undo_hint`, `map.tab_unsaved`.
- **Regression tests (`tests/test_map_close_dirty_undo.py`):** cover dynamic dirty dots (edit, switch, save, undo back to save point, tooltip), dirty/clean/Polish prompts, undo restoring layers/tiles at the original position, redo removing the map again, blocked close of the last map, standalone `MapTabBar` fallback and no leaked map histories.

## [9.17.6] - 2027-01-02

### Fixed — Corrupt images are rejected on import and resources load without `embedded_resource`

- **Import validation (`models/asset.py`, `core/asset_manager.py`):** `Asset.analyze_file_path()` now verifies and decodes images with PIL and returns zeroed metadata plus an `error` field instead of fabricated `32×32 RGBA` dimensions. `AssetManager.import_single_file()` validates the file before creating a library entry and returns `(None, False, "Nieprawidłowy/uszkodzony obraz: ...")` without touching `assets`, `hash_to_id` or the category tree, so text files renamed to `.png` and truncated images never enter the library.
- **Safe embedded-resource access (`core/asset_manager.py`, `models/asset.py`):** `get_pixmap()`, `get_image()`, `read_asset_bytes()`, `has_asset_source()` and `Asset.to_dict()` read `embedded_resource` through `getattr(asset, "embedded_resource", None)`, preventing `AttributeError` for legacy/pickled/`Asset.__new__` objects while preserving disk and embedded-container loading.
- **User feedback (`ui/tileset_palette_widget.py`, `ui/main_window.py`, `core/localization.py`):** Corrupt file imports now show a localized warning dialog in the library import dialog/drop path and a localized status-bar message on main-window drop; valid files import unchanged. Missing files keep the asset registered as `missing`.
- **Regression tests (`tests/test_corrupt_image_import.py`):** Cover text-as-PNG and truncated PNG rejection with empty library, no fabricated dimensions, assets without `embedded_resource`, valid PNG/JPG/WEBP imports, multi-file/folder error reporting and missing-file preservation.

## [9.17.5] - 2027-01-02

### Fixed — Unsaved changes are confirmed before drag&drop and Import Map replace the project
- **Central unsaved-changes guard (`ui/main_window.py`):** `MainWindow.open_project()` now accepts `confirm_unsaved: bool = True` and asks Save / Discard / Cancel whenever the current project is modified and an explicit `.tmmap` or `.tmx` path is about to replace it. The prompt is shown after choosing a file and before autosave recovery, TMX import or project loading; `open_last_session()` passes `confirm_unsaved=False` after its existing prompt so it asks exactly once.
- **Drag&drop and Import Map (`ui/main_window.py`):** Dropping `.tmmap` files or choosing `.tmmap`/`.tmx` in Import Map now uses the same confirmation. A multi-file drop prompts once for the first project file, skips remaining project files on Cancel, and still imports dropped image assets into the library while leaving the current project, its data and `file_path` untouched. Save writes the current project before opening; Discard opens without saving; Cancel performs no load or state change.
- **Regression tests (`tests/test_unsaved_prompt_paths.py`):** Cover `.tmmap` drag&drop with Cancel/Save/Discard/Yes, `.tmx`/`.tmmap` Import Map Cancel and Save-before-import, single-prompt Open Last Session, `confirm_unsaved=False`, and multi-file drops combining project files with image assets.

## [9.17.4] - 2027-01-02

### Fixed — Failed project loads no longer corrupt the open project's resource library
- **Transactional project loading (`core/project_io.py`):** `ProjectIO.load_project()` now works in two phases. The container/manifest is parsed and validated, assets are staged in a temporary `AssetManager` (with its own embedded-resource provider), autotiles are staged in a temporary `AutoTileEngine`, and the `Project` is built before any live state is touched. Only after every step succeeds is the staged library committed in place into the live `asset_manager`/`autotile_engine` and project stamp folder metadata merged into `stamp_manager`.
- **Failure isolation:** If a `.tmmap` manifest is corrupt, incomplete or has invalid field types (for example `project.maps[0].layers` is a string), `load_project()` returns `None` with a diagnostic in `ProjectIO.get_last_error()` while the currently open project keeps its previous embedded provider, assets, autotiles, stamps and working `read_asset_bytes()`/`get_pixmap()`. Legacy JSON files with errors behave the same way instead of clearing the live provider.
- **In-place state adoption (`core/asset_manager.py`, `core/autotile_engine.py`):** New `replace_state_from()` methods adopt staged state while preserving the live object identity, signal connections, cache budget and `AutoTileEngine.asset_manager` binding, so widgets bound to the managers keep working after a successful open.
- **Regression tests (`tests/test_project_io_transactional.py`):** Cover corrupt `.tmmap` (wrong `layers` type), missing `project` section, corrupt legacy JSON and successful reloads after deleting the external tileset: failed loads preserve provider identity/path, assets, bytes, pixmaps, autotiles and stamp folders, while successful loads replace stale state and restore assets, autotiles, project stamps and folder metadata.

## [9.17.3] - 2027-01-02

### Fixed — Crash recovery now actually prompts and restores unsaved autosaves
- **Startup & open recovery (`ui/main_window.py`):** `MainWindow` now checks `AutosaveManager.check_recovery_available()` at application start (after UI setup, skipped for `--smoke-test`/unittest) and inside `open_project(path)`. When a newer `.autosave` exists, a localized dialog shows the snapshot timestamp and offers **Open Recovered Project** / **Discard** / **Keep File**.
- **Recovery restores full state:** Choosing recovery loads the snapshot through `ProjectIO.load_project(...)`, keeps embedded resources readable, sets `is_modified=True`, targets the original `.tmmap` path so the next Save overwrites the proper project file, and refreshes maps, layers, tabs, properties, minimap, tilesets and the canvas through a shared `_apply_opened_project()` helper.
- **Discard / keep / stale handling:** Discard removes the autosave without touching the project file, Keep leaves the snapshot on disk and opens the original project, and no dialog appears when the autosave is missing, older than or equal to the project file. Startup also finds orphan snapshots for unsaved projects in `<config_dir>/autosaves`.
- **i18n:** New `dialog.autosave_recovery.*` and `notify.autosave_recovered` keys in EN and PL.
- **Regression tests (`tests/test_crash_recovery.py`):** Covers startup and `open_project` recovery of maps, layers, embedded resources and `is_modified`, overwriting the original project on save plus autosave cleanup, discard/keep paths, no prompt for missing/older/equal snapshots, unsaved-project snapshots, and EN/PL dialog texts.

## [9.17.2] - 2027-01-02

### Fixed — Autosave no longer mutates the open project or corrupts embedded resources
- **Detached snapshot save (`core/project_io.py`):** `ProjectIO.save_project()` gains `bind_live_state: bool = True`. With `bind_live_state=False` the portable container is written atomically as a snapshot without touching the live `AssetManager` embedded provider, `project.file_path`, `project.is_modified` or per-asset `embedded_resource` metadata.
- **Autosave isolation (`core/autosave_manager.py`):** `AutosaveManager.perform_autosave()` saves through `bind_live_state=False` instead of rebinding the live asset provider to `<project>.autosave`. After a later normal save, `cleanup_autosave()` removes the snapshot file while embedded tilesets stay readable from the real project container (`read_asset_bytes()`/`get_pixmap()` keep working). Throttling, atomic writes and the `autosaved(path)` signal are preserved.
- **Unique per-project autosave paths (`core/autosave_manager.py`):** Saved projects still use `<file>.tmmap.autosave`; unsaved projects now use `<config_dir>/autosaves/<project.id>.tmmap.autosave` instead of one shared `tileset_map_maker_backup.tmmap.autosave` in the system temp directory, so multiple unsaved projects/windows never overwrite each other. `cleanup_autosave()` also removes a leftover unsaved-project snapshot after the first normal Save As.
- **Regression tests (`tests/test_autosave_isolation.py`):** Covers embedded-resource readability after autosave and cleanup, unchanged provider/`file_path`/`is_modified`/project file bytes, distinct unsaved-project autosave paths, snapshot contents, and cleanup of pre-save snapshots.

## [9.17.1] - 2027-01-02

### Fixed — Group layer deletion and Undo/Redo no longer lose descendant layers
- **Recursive group deletion (`models/map_model.py`):** `MapModel.remove_layer()` now removes a group together with its entire subtree at any nesting depth via `collect_group_subtree()` (groups, child layers, nested subgroups and their grandchildren) instead of only direct children. No orphaned layer keeps a `group_id` pointing at a removed group; removing the active or isolated layer from inside the subtree picks a valid fallback and clears isolate state.
- **Atomic subtree snapshot Undo/Redo (`core/history.py`):** `LayerRemoveCommand` snapshots every layer in the removed subtree (flat-list index, `id`, `group_id`, order, tiles, objects, collisions, animations, pixel edits, properties, visibility, lock, opacity and blend mode) and the active layer before/after. Execute removes the whole subtree, Undo restores it as one history step with the exact original order and active layer, and Redo removes it again. When deletion empties the map and the minimum-one-layer rule creates a placeholder layer, Undo removes that placeholder before restoring the original subtree.
- **Layer panel workflow (`ui/layer_panel.py`):** Group deletion keeps the existing confirmation dialog and now routes refresh through the command callback, so the layer tree updates automatically after Undo and Redo, including nested groups and layer counts.
- **Regression tests (`tests/test_layer_group_delete_undo.py`):** Covers recursive removal without orphans, empty groups, nested subgroups with tiles/objects/collisions and layer properties, exact order and active-layer restoration after Undo, Redo re-removal, a group that is the only root with descendants (empty-map placeholder handling), single-layer deletion, and the LayerPanel confirmation/cancel/Undo tree refresh path.

## [9.17.0] - 2027-01-01

### Added — Layer group duplication/copy-paste and “Create Stamp from Group”
- **Deep group duplication (`models/layer_group.py`, `ui/layer_panel.py`, `core/history.py`):** **Duplicate Group** (`Ctrl+D`, toolbar duplicate button, layer context menu, Layer menu) clones the selected group with all nested subgroups, layers, tiles, objects, collisions, animations, pixel edits and properties. Every copied group and layer receives a fresh unique ID, animation groups are remapped, hierarchy/order/visibility/lock/opacity/blend mode/auto-tiling flags are preserved, and the root group name gets a localized ` (Copy)` / ` (Kopia)` suffix. The whole operation is one atomic `LayerSubtreeAddCommand` with full Undo/Redo.
- **Copy Group → Paste Group (`Ctrl+C` / `Ctrl+V`, context menu, Layer menu):** Copies a group subtree into a reusable panel clipboard and pastes it as a child of a selected group, as a sibling of a selected layer, or at the top level (right-click empty tree area / Layer menu). Works across open maps in the same project when tile size matches and referenced assets are available; incompatible tile sizes or missing tilesets are rejected with a localized warning.
- **Create Stamp from Group… (`core/layer_group_stamp.py`, `ui/dialogs/stamp_dialogs.py`, `main_window.py`):** New context-menu action and Layer menu entry opens a dialog with stamp name (defaults to group name), target Stamps folder, library scope (Global/Project), capture area (tight content bounds by default, or whole map), options to include hidden layers and keep empty layers (hidden layers are ignored by default), and save mode (multi-layer preserving layer structure or flattened). Includes a live composited thumbnail preview from all visible layers.
- **Multi-layer stamp format extended backward-compatibly (`models/stamp.py`, `core/stamp_manager.py`, `core/tools/select_tool.py`):** `StampLayerData` gains optional `visible`, `blend_mode` and `group_path` fields saved in v2 JSON and `.tmmap` while legacy single-layer stamps load unchanged. Nested group paths are recreated as real layer groups when placing with “create layer”, new layers preserve opacity/blend mode/visibility, hidden stamp layers are excluded from thumbnails and previews, and animations/pixel edits are copied. Placement remains one atomic Undo/Redo step.
- **Persistence & i18n:** Global stamp JSON, project-scoped stamps inside `.tmmap`, Stamps folders and manual ordering integrate with the existing v9.15.x systems; all new UI strings have EN/PL translations.
- **Tests (`tests/test_layer_group_stamp_features.py`):** Covers nested group duplication (unique IDs, deep-copy isolation, preserved metadata, single-step Undo/Redo), cross-map copy/paste and compatibility validation, tight/whole-map bounds, hidden/empty layer options, flattened mode, thumbnail compositing, dialog options/preview, stamp placement with group hierarchy/opacity/animations and Undo/Redo, and save/load of duplicated groups plus project/global stamps in `.tmmap` and stamp JSON.

## [9.16.1] - 2026-12-31

### Fixed — Cleaner "Restore the default panel layout" icon
- **New vector icon (`icons/outline/layout-reset.svg`):** Replaced the unreadable distorted `R`-like glyph with a clean 24×24 Tabler-style outline icon: a simplified panel layout frame (header bar and sidebar split) with a clear counter-clockwise circular reset arrow inside the lower-right panel. The SVG uses `currentColor` only, so it is colored by the central `IconFactory` theme palette (normal, hover/active and disabled states in dark and light themes). The shared `reset_ui` key is used by the main toolbar reset button, View → Layout → Restore Default Layout and Workspace → Restore Default Workspace.

## [9.16.0] - 2026-12-31

### Added — Manual drag & drop ordering in Tileset Library, Stamps and Paths
- **New Custom (Manual Order) sort mode (`tileset_palette_widget.py`, `stamps_panel.py`, `paths_panel.py`, `localization.py`):** The Sort control in all three libraries now includes `Sort: Custom (Manual Order)` / `Sortuj: Ręcznie (kolejność ręczna)`. Dragging an item or folder between two siblings automatically switches the panel to this mode instead of silently ignoring the drop, and the selected sort mode is persisted between sessions alongside existing automatic sorts (name, tile size, recent, created, source, generation mode, stamp size/layers).
- **Tree/list and grid reordering (`drag_drop_helpers.py`, `grid_folder_view.py`, `core/manual_order.py`):** Shared ordering helpers move single or multi-selected entries before/after a target while preserving relative order. Tree/list views distinguish dropping **into** a folder (existing full-row theme-accent highlight) from dropping **between** items (thin accent insertion line from the central `ThemeManager`); grid views use the same accent insertion bar/line while folder tiles keep their centered drop-into-folder zone. Multi-selection, self/descendant guards and existing folder moves remain intact.
- **Per-folder manual order persistence:**
  - **Tileset Library:** Asset order is stored in each category node's `asset_ids` and folder order in a new `child_order` list, serialized in both the app library config and `.tmmap` `category_tree`; new assets/folders append at the end and removed entries are sanitized safely.
  - **Stamps:** `StampPreset` gains a persisted `sort_order` saved in global stamp JSON, project stamps and `.tmmap`; `StampManager` stores per-parent `folder_order` in global library JSON and project `.tmmap` stamps metadata, appending new/moved stamps and folders at the end while removing stale entries.
  - **Paths:** `RPGAutotile.sort_order` is assigned per folder and restored from autotile config / `.tmmap`; per-parent folder order is stored in app settings and remapped on folder rename/move. New paths/moved paths append at the end, and archived/deleted paths do not break saved order.
- **Focused regression tests (`tests/test_manual_order_drag_drop.py`):** Covers root and subfolder reordering (single and multi-select), folder reordering in tree and grid, auto-switch to Custom mode, theme-accent insertion indicators verified offscreen with a custom accent, persistence across config/JSON/`.tmmap` save-load and restart, filter/view-mode changes, safely appended new items/removed items, and untouched automatic sort modes.

## [9.15.2] - 2026-12-31

### Fixed — Readable checked/toggle icons in View and other menus
- **Root cause (`icons.py`, `theme_manager.py`):** Checkable menu actions are painted by Qt with `QIcon::State::On` on the plain menu background, but `IconFactory` used the `icon_active` palette for that state. `icon_active` is designed for accent-filled controls (checked tool buttons, highlighted menu rows), so it can be dark on dark surfaces: `high_contrast` uses `#000000` on a `#0b0b0b` menu and a light custom accent (e.g. `#9be36a` on Modern Dark) flips `icon_active` to black, making **Grid** (`Ctrl+G`) and **Animation preview** blend into the dark menu; **Studio Light** rendered checked icons white-on-white for the same reason.
- **Central menu-safe icon variant (`icons.py`):** Added `IconFactory.get_menu_icon()` / `IconFactory.menu_icon_from()` (and `get_icon(..., for_menu=True)`) which keep `State::On` icons in the theme's normal/disabled icon color for the menu surface while still using `icon_active` for highlighted (`Active`/`Selected`) menu rows. `View` now uses the menu-safe variant for **Grid** (toolbar button keeps the accent-safe icon via a synced `act_grid_menu` mirror), **Animation preview**, **HUD**, **Performance HUD**, and the toolbar-edit action; **Dockable Panels** / **Toolbar** visibility menus and the contextual toolbar overflow menu use it for their checkable entries as well.
- **Live accent icon refresh (`styles.py`):** Accent-only theme updates now refresh widget/action icons when the icon palette signature changes, so contrast-derived colors (`icon_active`, `icon_active_secondary`) update immediately on live theme/accent changes instead of staying stale.
- **Cleaner label (`localization.py`):** Normalized the View menu entry to `Customize Toolbars (Drag Drop)...` / `Personalizuj paski narzędzi (Drag Drop)...` (and `toolbar.edit_mode_start`) plus legacy text maps, removing the `Drag _Drop` mnemonic artifact.
- **Tests (`tests/test_menu_toggle_icon_contrast.py`):** Verifies checked menu icons meet contrast against the menu surface across all four built-in themes and custom accents, highlighted rows meet contrast on the accent, the toolbar Grid button keeps accent contrast, Grid menu/toolbar states stay in sync, and the menu label contains no mnemonic underscore.

## [9.15.1] - 2026-12-31

### Fixed — Folders remain visible and usable in Grid View across Tileset Library, Paths and Stamps
- **Root cause (`tileset_palette_widget.py`, `paths_panel.py`, `stamps_panel.py`):** Switching to Grid View used a separate flat `QListWidget` populated only from the filtered item list (`_sorted_filtered_tilesets()` / `_rebuild_grid()` / `query_stamps()`), so folder nodes were never emitted as tiles; the grid click/double-click handlers also only understood asset/path/stamp rows, so there was no way to enter a folder or go back up. Stamps listed folder tiles nowhere in the grid either, even though its folder tree remained above.
- **Shared grid folder navigation (`ui/grid_folder_view.py`):** Added shared `FolderGridList`, `GridBreadcrumb` and folder-tile helpers. Grid views now render explicit, theme-accented folder tiles with a folder icon, folder name and recursive item count (with correct singular/plural labels), plus a `..` parent tile and clickable `All/root › …` breadcrumb for returning up the hierarchy.
- **Tileset Library grid:** Grid navigation keeps the current folder (`_grid_folder`), shows direct child folders and direct items, supports recursive search/favorites/recent filters across collapsed/nested folders (flat filtered results while filtering), preserves selection and expands the matching tree path when switching back to list/compact, and keeps sort and thumbnail-size controls working.
- **Paths grid:** Folders and nested subfolders now appear as folder tiles with counts; double-click navigates in, `..`/breadcrumb goes up, search/filter searches recursively across all folders, active path selection and expansion are preserved when switching views, and folder moves/renames remap the active grid folder path.
- **Stamps grid:** Top-level and child folders are shown as folder tiles above the current folder's stamps (keeping "All Folders" showing every stamp alongside folder tiles), double-click enters subfolders, `..` returns to the parent/All Folders, breadcrumb follows the folder filter, search/favorites/recent filter across nested folders, and the folder filter plus stamp selection survive Grid ↔ List ↔ Compact switching.
- **Drag & drop into folders in grid:** Folder tiles in all three grids are accent-highlighted drop targets (`FolderGridList`), accept the panel's existing item/folder MIME payloads, prevent moving a folder into itself/descendant, and persist changes through the existing library move paths. Grid items can also be dragged out with accurate previews and multi-item counts.
- **Grid sizing and labels (`grid_folder_view.py`):** Consistent two-line icon-grid metrics keep folder counts and long names readable without clipping, and folder/parent icons use the active theme accent color.
- **Tests (`tests/test_grid_folder_navigation.py`):** Added focused regression coverage for nested folder visibility/navigation, `..`/breadcrumb traversal, recursive search and filters, accent-highlighted grid folder drops, selection and expansion transfer across view modes, and stamp folder navigation with synthetic data; verified offscreen renders of all three panels in Grid View with folders and items.

## [9.15.0] - 2026-12-31

### Added — Redesigned Terrain Generator with one-sheet resource mapping, nature scatter and layer routing
- **Single-tileset resource mapping (`models/terrain.py`, `ui/dialogs/terrain_generator_dialog.py`):** Replaced the per-terrain "whole tileset / autotile" dropdowns with a weighted resource mapping system. Every category (Grass, Dirt, Sand, Water, Lake, Mountains, River, Road, Bridge, Trees, Bushes, Rocks, Decorations) can use multiple tiles or rectangular multi-tile selections from **any loaded tileset** (with editable probability weights), existing **Paths/autotiles** (rivers, lakes, roads, water edges), existing **Stamps** (trees, bushes, rocks, multi-tile props) or be left empty to skip it. A built-in picker dialog shows the full tileset grid (click toggles a tile, drag selects a rectangle, optional "add as one multi-tile object" mode), plus Paths and Stamps tabs with thumbnails and a shared weighted selection table. One sheet can now supply grass, water, mountains, trees and decorations without slicing it into separate tilesets.
- **Richer terrain and nature generation (`models/terrain.py`):** Added shallow/deep water separation (lake vs. water), beach bands around water, dirt clearings (polany), configurable river and road meander, edge-to-edge rivers/roads, and bridges where roads cross rivers (`TerrainType.BRIDGE`, mapped by the Bridge category or falling back to Road). Added deterministic weighted variant selection per cell so the same seed always yields the same tiles and objects.
- **Object scatter (`TerrainObject`, `TerrainGenerator._scatter_objects`):** Separate Trees, Bushes, Rocks and Decorations categories with density, minimum spacing, cluster controls, forest/grass affinity, avoidance of water/roads/mountains, footprint checks, safe anchoring for multi-tile Stamps/tiles and weighted variant selection. Multi-tile objects are stored as footprints and placed as a whole.
- **Layer routing and Undo/Redo (`core/terrain_generator.py`):** Ground, water/roads and objects can each target the active layer, any existing layer or a new dedicated layer (objects never overwrite the grass under a tree trunk). `TerrainApplyCommand` applies batched tile changes per layer, creates/removes the new layers, recalculates autotiles and integrates with Undo/Redo and `Restore Previous`; legacy `tile_mappings`/`ruleset_ids` configs and saved presets remain compatible.
- **Redesigned 2-column UI (`ui/dialogs/terrain_generator_dialog.py`):** Scrollable left panel with five tabs (Terrain, Rivers and Roads, Objects and Nature, Mapping, Layers), preset save/delete, seed dice roll, and compact controls; large right preview with mouse-wheel zoom and drag panning, Fit, Schematic (biomes) vs. Actual (tiles and objects) modes, per-group visibility toggles (Ground / Water and Roads / Objects), grid toggle and a readable zoom badge. Footer holds `Generate Preview`, `Randomize Seed`, `Restore Previous`, `Apply to Active Layer` and `Close`. All colors come from theme tokens, including a custom-accent primary action button; full EN/PL translations added for every new label, tab, tooltip and picker string.
- **Tests (`tests/test_terrain_generator_v2.py`):** Covers single-sheet weighted tile mapping, stamp/tree scatter validation and spacing, determinism, layer routing with new layers plus Undo/Redo, legacy preset/config compatibility, beach/shallow/bridge rules, offscreen dialog/picker flow and custom-accent rendering.

## [9.14.1] - 2026-12-31

### Fixed — Automatic VX 2×3 detection and clean button labels
- **Automatic mode selects the native `RPG Maker layout` for VX/Ace 2×3 blocks (`prebuilt_analyzer.py`, `path_generator_dialog.py`):** `Generation mode: Automatic` no longer falls back to `Texture synthesis` for native 2×3 autotile blocks such as `XP_to_Ace_A1` `(0,0)`. Added content-based `_is_vx_ace_2x3_layout()` validation of the fixed `SUBTILES_VX_ACE` quadrant semantics (outer-corner border contrast on all four sides, edge_h/edge_v orientation signature, normalized seam continuity, quadrant mirror/rotation symmetry and shared interior fill per quadrant) — independent of material colors or file names. `detect_prebuilt_layout_organization()` now reports `rpg_vx_2x3` with 47 variants, and the dialog shows `Source: RPG Maker layout` while passing the exact native 2×3 crop. Ordinary/irregular 2×3 regions still use `Texture synthesis`, and the manual `2×3 RPG Maker VX layout from sheet` mode keeps its native marked crop path.
- **Qt mnemonic artifacts removed from labels (`localization.py`):** Mid-text `&` in button, action, tab, checkbox and group labels is interpreted by Qt as a keyboard mnemonic: the `&` disappears and the following space is underlined, rendering as `Save _Paint`, `Restart _Update` or `Drag _Drop`. Replaced these strings with clean wording across EN/PL translations and legacy text maps (`Save Paint`, `Save and Apply`, `Download and Install`, `Restart and Update`, `Restart and Install`, `Create and Paint`, `Apply and Reload`, `Drag/Drop`, and similar labels).
- **Bottom action bar reserves space for the size grip (`path_generator_dialog.py`):** The `PathGeneratorDialog` bottom bar now adds `QSizeGrip` width to its right margin so the grip no longer overlaps and clips the bottom-right corner of the green `Save Paint` button; accent color still comes from the central theme manager tokens.
- **Regression tests (`tests/test_vx_2x3_automatic_mode_and_labels.py`):** Covers detector recognition, Automatic dialog source/summary/crop identity, ordinary-sheet `Texture synthesis` fallback, manual VX mode, clean label strings across EN/PL, and bottom-bar size-grip clearance.

## [9.14.0] - 2026-12-31

### Added — Unified, theme-aware drag & drop into folders across Tilesets, Stamps and Paths
- **Accurate drop target highlight (`drag_drop_helpers.py`, `tileset_palette_widget.py`, `stamps_panel.py`, `paths_panel.py`):** Dragging over any folder tree now highlights the actual destination row with the current accent color pulled from the central theme system (including custom accent colors), instead of hardcoded colors. Dropping onto empty tree space clearly marks the root destination; hovering a child item highlights its parent folder; folder drops highlight the whole row as an "into folder" target while the shared helper also supports a distinct between-items insertion line. Highlights clear on `dragLeaveEvent`, Escape / application deactivation and `dropEvent`.
- **Drag preview with real grabbed item and multi-count:** Tilesets, Stamps and Paths now render a theme-styled drag pixmap showing the grabbed item's thumbnail/icon, name and an `N items` badge for multi-selection. The preview and moved payload are built from the item actually pressed at drag start, not a stale or previously selected item.
- **Full folder drag & drop for Stamps and Paths:** Added nested folder trees and drop targets to the Stamps panel (replacing the flat folder combo) and unified Paths folder trees with nested paths, folder rename/move, root drops and multi-item selection. Tilesets, Stamps and Paths now all support moving items and folders into folders, rejecting drops of a folder into itself or its own descendant and name conflicts.
- **Persistence and expansion hygiene:** Stamp folder changes persist to global storage or project stamps/.tmmap state (marking the project modified); Path folder changes persist to `.tmmap`/autotile rules and app settings, with paths folder moves updating custom folders and remapped expansion state. Folder moves remap existing expanded-folder state instead of expanding previously collapsed folders.
- **Regression coverage:** Added `tests/test_drag_drop_folder_unification.py` covering preview payload/title/count, accent-colored folder/root highlights, Escape/leave/drop cleanup, nested-folder guards, root drops, collapsed-folder preservation and `.tmmap`/state persistence across all three panels.

## [9.13.2] - 2026-12-31

### Fixed — Inconsistent `2×3 RPG Maker VX layout from sheet` output for thick-rimmed blocks
- **Native VX/Ace 2×3 blocks are protected from the opposing-border synthesis heuristic (`rpg_autotile.py`):** Blocks cropped directly from a tileset sheet (e.g. `XP_to_Ace_A1` at `(0,0)`) could be rewritten by `_analyze_opposing_borders` because their authored rim widths (10/11 px horizontal, 13/14 px vertical) exceeded the synthesized-layout collision threshold while corner highlights on the same art pushed the uniform-surround check over its noise threshold. The heuristic trimmed borders to 8 px and shifted inner rim columns on 7 of the 47 atlas masks (caps, straight strips and isolated tiles), producing jagged/misaligned edges and corners, while structurally identical blocks such as `(0,3)` escaped trimming. Raw native 2×3 crops are now marked in `synthesize_from_tileset_context` and excluded from opposing-border trimming, so every native block keeps the canonical `SUBTILES_VX_ACE` quadrant mapping and exact 16×16 quadrant coordinates relative to `(start_col, start_row)`. Synthesized VX layouts from 2×2/3×3/cohesive sources continue to use the opposing-border repair unchanged.
- **Regression coverage (`tests/test_vx_2x3_native_block_layout_regression.py`):** Verifies exact block-bounded crops, canonical quadrant composition against all 47 masks across multiple 2×3 blocks (including `(0,0)` and `(0,3)` positions), the thick-rim collision trigger precondition, and the preserved preview tile. Output is identical with the Rust core enabled and with `TMM_DISABLE_NATIVE=1` (this path is pure Python).

## [9.13.1] - 2026-12-26

### Fixed — New Map dialog crash on Create Map
- **Missing `QDialog` import (`main_window.py`):** Imported `QDialog` in `MainWindow`; previously clicking **Create Map** raised `NameError: name 'QDialog' is not defined` after the dialog closed, which PyQt aborted as an unhandled exception.
- **Robust error handling (`main_window.py`, `localization.py`):** Wrapped the New Map dialog and map creation in exception guards that log the failure and show a localized `QMessageBox.critical` message instead of crashing the application.
- **Tile size payload parsing (`map_settings_dialog.py`):** Added safe parsing for preset payloads (`32x32`, Unicode `32×32`, tuples) with spin-box fallback for malformed data in both **New Map** and **Map Settings** dialogs.

## [9.13.0] - 2026-12-22

### Added — Official one-command Linux installer
- **Public installer (`install.sh`, https://tsmm.atomcode.pl/install.sh):** one command (`curl -fsSL https://tsmm.atomcode.pl/install.sh | bash`) detects the distribution and architecture, downloads the latest stable GitHub Release, verifies the Ed25519 signature over `SHA256SUMS.txt` and the SHA-256 checksum of the selected package before installation, then installs the native package: Arch/Garuda/CachyOS/EndeavourOS/Manjaro get `tileset-map-maker-<version>-1-x86_64.pkg.tar.zst` via `pacman -U`, other distributions use the published AppImage fallback with desktop entry, icon and licenses installed under `/opt/tileset-map-maker`. Re-running is idempotent and preserves user configuration; `--uninstall` keeps user data and `--purge` removes it.
- **Release pipeline:** every new stable release now automatically builds and attaches the Arch `.pkg.tar.zst` package and signs `SHA256SUMS.txt` with the shared Atom-66 Ed25519 release key; the website shows the installation command with a copy button and links the readable script, and README/README.pl document installation, updates, manual packages and uninstall.
- **Website:** added the install command block with copy button, native package information and script preview link while keeping Windows installers, Windows Portable and manual AppImage downloads available.

## [9.12.0] - 2026-12-21

### Changed — Tile-Green Default Accent & New Application Logo
- **Green Default Accent (`theme_manager.py`, `styles.py`, `switch_toggle.py`):** Replaced the blue default accents in the built-in Modern Dark and Studio Light themes with a green palette matched to `tsmm.atomcode.pl` (lime `#9be36a` accent, darker `#3f8f35` active-tool surfaces for legible white icons, green selection borders, focus rings, sliders, tabs, buttons, switches and docking previews). Custom themes, accent personalization, quick accent presets, High Contrast and Forest Adventure themes, stored user accent settings and functional error/warning/info colors are unchanged.
- **New Logo (`icons/app_icon.png`, `main.py`, `build.py`, `web/`):** Applied the new pixel-map logo as the desktop application icon, the website header/footer logo, favicon, touch/PWA icons, Open Graph cards and the Portfolio project card.

## [9.11.9] - 2026-12-14

### Fixed — Eliminate Mixed-Language Dialog Buttons & Align Qt Standard Buttons with App Language
- **Whitespace-Preserving Live Retranslation (`localization.py`):**
  - Added `_translate_preserving_whitespace()` in `retranslate_application()` so buttons with leading icon spacing (e.g. `f" {tr('button.cancel')}"`, `f" {tr('dialog.shortcuts.save_apply')}"` across 27 buttons in Settings, Map Settings, Export, Tileset Import, Slicer, Randomizer, and Brush Bar) are always translated live instead of staying in the previous language.
  - Standardized `dialog.shortcuts.save_apply` to `Save & Apply` (EN) / `Zapisz i zastosuj` (PL) and synchronized `QLocale.setDefault()` with the active app language.
- **Explicit Footer Retranslation & Reused Dialog Sync (`preferences_dialog.py`):**
  - Stored `self.btn_cancel` and `self.btn_save` on `PreferencesDialog`, retranslated all footer/settings buttons in `_retranslate_controls()`, and synchronized `prepare_for_open()` when the language changed while the reused dialog was hidden (preserving **6.0 ms** re-open time).
- **OS-Independent Qt Standard Dialog Buttons (`localization.py`):**
  - Added `localize_dialog_button_box()` and `localize_message_box()` applied live and on `Show` events (replacing the expensive full-app retranslate on every widget `Show`), guaranteeing `QDialogButtonBox` and `QMessageBox` buttons (`OK`, `Cancel`, `Apply`, `Save`, `Close`, `Yes`, `No`, `Retry`, `Reset`, `Discard`) always follow the selected app language even when the OS locale differs.

## [9.11.8] - 2026-12-14

### Fixed — Live Language Switching Completeness, Terminology Consistency & AST i18n Checks
- **Complete Live Retranslation Without Mixed-Language Leftovers (`localization.py`, `terrain_generator_dialog.py`):**
  - Cached the live `retranslate_application()` translation table (`_RETRANSLATE_MAP_CACHE`), preserved canonical translations for shared short labels (`Reset`, `Thumbnail size`, `Choose Color`) instead of dropping them on collisions, added symmetric `LEGACY_TEXT` reverse pairs (including Qt standard dialog buttons `Close`/`Cancel`/`Apply`/`Yes`/`No`), and extended live retranslation to cover `QAction.toolTip()`, `QAction.statusTip()`, and `QMenu.title()`.
  - Removed the obsolete hardcoded 5-tab `QTabWidget` branch in `retranslate_application()` that conflicted with the 9-tab `PreferencesDialog`, and limited `widget.update()` calls to visible widgets (live switch median: **53.4 ms**, p95: **65.0 ms**, **0 KB** RSS growth across 100 switches, preserving active project state, custom accent color, and `ChunkCache`).
  - Unified Polish thumbnail-size terminology (`palette.thumb_size_tooltip` → `Rozmiar miniatur`) and localized custom Terrain Generator preset labels (`terrain.custom_preset_name`).
- **Automated AST Duplicate-Key & Completeness Verification (`scripts/check_i18n.py`, `tests/test_language_persistence.py`):**
  - Added AST duplicate-key detection (`check_duplicate_keys_ast()`) to `scripts/check_i18n.py` and added an end-to-end live `EN ↔ PL` regression test verifying 0 English/Polish leftovers across `MainWindow`, `PreferencesDialog`, `AboutDialog`, and `UpdateDialog`.

## [9.11.7] - 2026-12-14

### Fixed — Apply Custom Accent Colors to Dock Separators, Splitter Handles & Docking Previews
- **Fast-Path Accent Re-Polish for Separators & Handles (`styles.py`):**
  - Updated the v9.11.2 palette-backed accent fast path (`apply_theme_definition` / `_apply_accent_only_fast`) to re-polish top-level `QMainWindow` windows alongside `QSplitter`, `QSplitterHandle`, and `QRubberBand`, immediately updating `QMainWindow::separator:hover/:pressed` and `QSplitter::handle:hover/:pressed` without reparsing the full QSS stylesheet (accent change median remains **36.2 ms**).
- **Palette-Backed Docking Preview & Splitter Rules (`theme_manager.py`, `tileset_palette_widget.py`):**
  - Mapped `drag_drop_indicator` (`QRubberBand`) to translucent `QPalette.ColorRole.Accent` (`palette(accent)`) and Light theme `tab_active_text` to `palette(highlight)` in palette-accent QSS mode, added `:pressed` styling for dock/splitter handles, and replaced the hardcoded `#3b82f6` hover color on `TilesetPaletteWidget`'s vertical splitter with `palette(highlight)` / `palette(link-visited)`.

## [9.11.6] - 2026-12-14

### Fixed — Definitively Resolve Windows Update Installation & Application Restart Failures
- **PyInstaller `--onefile` Environment Isolation & Detached Job-Safe Handoff (`installer.py`, `manager.py`, `main_window.py`):**
  - Added `build_clean_subprocess_env()` and `Clear-PyInstallerEnv` in both PowerShell helpers so detached updater processes and relaunched `TileSetMapMaker.exe` instances never inherit the exiting process's ephemeral `_MEIPASS2` / `_PYI_*` / `QT_PLUGIN_PATH` / `_MEI*` PATH entries (which PyInstaller deletes on exit).
  - Replaced the conflicting `DETACHED_PROCESS | CREATE_NO_WINDOW` flags in `launch_windows_update_helper()` with `CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW | CREATE_BREAKAWAY_FROM_JOB` (with graceful fallback), explicit `stdin/stdout/stderr=DEVNULL`, `cwd=updates_dir` (never locking the install folder or `_MEIPASS`), full `%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe` resolution, and a `helper_ready.flag` readiness handshake before closing the main application.
  - Prevented `MainWindow.closeEvent()` from closing the application (`event.ignore()`) if launching the independent update helper fails.
- **Inno Setup & Portable Binary Version Verification (`installer.py`, `main.py`):**
  - Switched Inno Setup upgrade flags to `/NORESTARTAPPLICATIONS` so Windows Restart Manager never spawns duplicate or elevated instances, letting the un-elevated helper verify both `ExitCode == 0` and the actual `ProductVersion` of the installed `TileSetMapMaker.exe` before relaunching cleanly.
  - Added handling for Inno Setup exit code `3010` (`reboot_required`) with a clear localized notice instead of rebooting automatically, and cleared `install_on_next_launch` on failure to prevent infinite update loops.
  - Added `--version` CLI flag in `main.py` for fast, reliable version verification of packaged binaries.
- **Persistent Update Diagnostic Log & Settings Viewer (`installer.py`, `preferences_dialog.py`, `localization.py`):**
  - Unified Python updater and detached PowerShell helper logging into a persistent `update.log` file in the user updates directory, accessible directly via **Settings → Updates → View Update Log...** with one-click copy.
- **Windows CI Detached Helper E2E Verification (`.github/workflows/build.yml`):**
  - Upgraded the `windows-latest` CI workflow to launch `run_installer_update.ps1` and `apply_portable_update.ps1` through the real `launch_windows_update_helper()` with handshake and simulated stale `_MEIPASS2`, verifying `update.log`, `update_result.json`, `ProductVersion`, and `--version` on both Windows Setup and Windows Portable binaries.

## [9.11.5] - 2026-12-14

### Fixed — Preserve Custom Accent Colors During Toolbar Customization & Dynamic Widget Creation
- **Palette-Backed Toolbar Button Styles (`toolbar_manager.py`):**
  - Replaced hardcoded blue accent hex literals (`#2563eb`, `#1d4ed8`, `#60a5fa`, `#93c5fd`, `#bfdbfe`, `#3b82f6`) in `TOOLBAR_BUTTON_STYLE` and `CustomizableToolBar.set_edit_mode()` with Qt palette accent roles (`palette(highlight)`, `palette(link)`, `palette(link-visited)`, `palette(bright-text)`, `palette(highlighted-text)`), ensuring recreated toolbar buttons immediately inherit the active custom accent color without restarting.
  - Added scoped `sync_widget_theme(target_root, recursive=True)` after `ToolbarManager.build_toolbar()` so newly created toolbar categories and buttons match all 4 built-in themes and custom themes without rebuilding the global application theme or invalidating canvas/tileset/minimap caches.
- **Dynamic Child Widget Theme Filter (`styles.py`):**
  - Fixed `_ThemeStyleFilter.eventFilter()` skipping dynamically created or previously hidden child widgets that carry an inline stylesheet or custom `_apply_application_theme` hook when their parent top-level window already matched `_tmm_widget_theme_sig`, while preserving the fast-path skip for plain widgets and all v9.11.2 theme/settings performance gains (accent change median: 36.4 ms).

## [9.11.4] - 2026-12-14

### Fixed — Windows Setup & Windows Portable Automatic Updates
- **Repaired Windows Setup (`windows_installed`) Automatic Upgrades (`installer.py`, `manager.py`, `TileSetMapMaker.iss`, `build.py`):**
  - Replaced fragile `cmd.exe` `.cmd` update helpers (which corrupted Unicode/Polish paths under OEM codepages, misparsed quoted `/DIR=` arguments, and used substring `tasklist | find` PID checks) with UTF-8-with-BOM PowerShell helpers (`run_installer_update.ps1`) using exact `Wait-Process`, PyInstaller parent bootloader detection, and file-unlock waiting.
  - Enabled `PrivilegesRequiredOverridesAllowed=dialog commandline` in `packaging/windows/TileSetMapMaker.iss` and passed explicit `/CURRENTUSER` or `/ALLUSERS` matching the existing install scope alongside `/DIR=` and `/LOG=`, preventing duplicate installations and respecting standard Windows UAC without bypassing it.
  - Recorded real installer exit codes (including UAC cancellation `1223`) in `update_result.json` + `last_update_helper.log`, relaunching `TileSetMapMaker.exe` only when `ExitCode == 0` and preserving `staged_file` until healthy startup confirms `APP_VERSION == target_version`.
- **Hardened Windows Portable (`windows_portable`) Updates & Variant Coexistence (`installer.py`, `manager.py`, `main_window.py`):**
  - Added UTF-8-with-BOM PowerShell helper (`apply_portable_update.ps1`) with Defender-resilient retry copy to `.new.tmp`, atomic `Move-Item -Force` to the official versioned filename, intact rollback of the previous EXE on launch failure, and automatic cleanup of old portable copies only after `confirm_healthy_startup()`.
  - Added `"executable": "TileSetMapMaker.exe"` to `distribution.json` so Windows Portable and Windows Setup never misclassify each other even when coexisting on the same machine or directory.
  - Handled `(ok, err)` failures in `MainWindow.closeEvent()` with localized error dialogs instead of silently discarding failed update launches.
- **Automated Real Windows CI Verification (`.github/workflows/build.yml`, `tests/test_auto_updater.py`):**
  - Added real `windows-latest` CI tests exercising actual built `Setup.exe` (install to path with spaces & Polish characters, in-place silent upgrade via helper script, config preservation, uninstall) and `Portable.exe` (versioned upgrade via helper script + healthy startup pruning).

## [9.11.3] - 2026-12-14

### Fixed — Unclipped, Balanced Size Preset Buttons Across the Application
- **Unified `ResponsivePresetButtonGroup` (`responsive_flow_layout.py`, `preferences_dialog.py`, `tileset_slicer_dialog.py`, `tileset_import_dialog.py`, `tileset_palette_widget.py`):**
  - Fixed horizontal text clipping on `16×16`..`64×64` size preset buttons caused by `setFixedSize(max_text_w + 18, ...)` being narrower than the global QSS `QPushButton` padding + border chrome (26 px) and bold font metrics.
  - Replaced the narrow flow sizing and removed the duplicate `_BalancedPresetGrid` in `TilesetSlicerDialog` with one shared balanced grid (`6×1 → 3×2 → 2×3 → 1×6`) that measures bold `QFontMetrics` + full QSS chrome + `sizeHint()`, enforces exact row height inside `QFormLayout`, highlights the active preset via `palette(highlight)`, and caches metrics so Settings performance from v9.11.2 is completely preserved.

## [9.11.2] - 2026-12-14

### Performance — Palette-Backed Accent Fast Path, Bounded Theme Caches & Live Color Coalescing
- **12× Faster Accent Color Updates (`styles.py`, `theme_manager.py`, `main_window.py`):**
  - Migrated dynamic accent QSS rules (`accent`, `selection_bg`, `selection_text`, `accent_hover`, `accent_pressed`, `button_pressed_bg`, `active_tool_bg`, `active_tool_border`) to Qt palette roles (`palette(highlight)`, `palette(link)`, `palette(link-visited)`, `palette(highlighted-text)`, `palette(bright-text)`).
  - Changing only the accent color now updates `QApplication.setPalette()`, selectively re-polishes only visible accent-bearing widgets, and repaints canvases without reparsing the 15 KB QSS stylesheet or regenerating icons — cutting live accent updates from **516.5 ms → 42.2 ms** (p95: 45.1 ms) and Cancel after live accent preview from **561.8 ms → 42.6 ms**.
- **Coalesced Live Color Preview (`preferences_dialog.py`):**
  - Added a 16 ms single-shot coalescing timer (`schedule_live_accent_preview()`) for continuous color-picker drags and HEX/RGB input, dropping stale intermediate frames while guaranteeing the final selected color is always applied on flush, Apply, or Save.
- **Bounded QSS, Icon & Thumbnail Caches (`theme_manager.py`, `icons.py`):**
  - Added bounded LRU caches for generated QSS (`_QSS_LRU_CACHE`), theme preview thumbnails (`_THUMBNAIL_LRU_CACHE`), and theme-keyed icons/pixmaps (`IconFactory._cache` & `_pixmap_cache`), eliminating full icon cache clears on custom themes/accents and reducing return-to-previous-theme time from **544.0 ms → 355.1 ms** with minimal memory growth (+1.5 MB over 100 accent changes).

## [9.11.1] - 2026-12-14

### Fixed — Theme Accent Consistency & Settings Performance Optimization
- **Centralized Theme Accent Across Canvases & UI (`render_engine.py`, `theme_manager.py`, `map_canvas.py`, `tileset_palette_widget.py`, `toolbar_manager.py`, `pixel_editor_dialog.py`, `animated_tile_dialog.py`, `stamp_dialogs.py`, `styles.py`):**
  - Replaced the hardcoded blue map canvas border (`QColor(80, 130, 255, 120)`) and hardcoded blue selection/object/marquee colors in `RenderEngine` with live theme accent tokens (`selection_border`, `accent_hover`), updating purely at paint time without clearing `ChunkCache` or re-rendering map tiles.
  - Added `"accent"`, `"accent_hover"`, `"accent_pressed"`, and `"canvas_border"` to `ThemeManager.get_canvas_colors()`, fixing Paths Generator and sandbox previews that previously fell back to `#3b82f6`.
  - Replaced remaining hardcoded blue accents in valid stamp footprints, Tileset Preview border/selection/thumbnail, toolbar drag-and-drop indicators, Pixel Editor tile grid/selection overlay, Animation Editor selection, and Stamp Editor anchor highlight, while preserving semantic warning/error/eraser colors.
- **Settings Dialog & Theme Engine Performance (`preferences_dialog.py`, `theme_manager.py`, `styles.py`, `main_window.py`):**
  - Eliminated quadruple back-to-back full-application stylesheet rebuilds during Save/Apply via atomic `ThemeManager.apply_appearance_settings()` and no-op visual signature guards.
  - Added diff-based preference saving and subsystem updates (`MainWindow.apply_app_preferences(changed_keys=...)`), removed duplicate `_on_preferences_applied()` calls on Save, and eliminated unnecessary theme/language restores on Cancel/X when nothing changed.
  - Reused the `PreferencesDialog` instance across opens (`prepare_for_open()`), cleanly disconnected external signals on close, blocked redundant radio signals on accent selection, skipped unchanged icon cache clears and hidden transient windows during theme application, and used window-scoped QSS updates when `MainWindow` is active.

## [9.11.0] - 2026-12-14

### Added — Windows Installer (Inno Setup), 3 Official Distribution Variants & Variant-Aware Updates
- **Windows Inno Setup Installer (`packaging/windows/TileSetMapMaker.iss`, `build.py`):**
  - Added a professional Inno Setup 6 installer (`TileSetMapMaker-{version}-Windows-x86_64-Setup.exe`) built directly from the same PyInstaller + Rust Core executable as Windows Portable (zero duplicate app builds).
  - Features per-user default installation (`PrivilegesRequired=lowest`, optional all-users dialog), stable `AppId` for clean in-place upgrades, fixed installed executable name `TileSetMapMaker.exe`, bilingual English/Polish installer UI, GPL-2.0-or-later license display, Start Menu & optional Desktop shortcuts, app icon, Windows Apps & Features registration, and clean uninstallation that strictly preserves user projects and settings.
  - Writes a `distribution.json` marker next to `TileSetMapMaker.exe` so the app and auto-updater reliably detect `Windows Installed`.
- **Variant-Aware Automatic Updates (`manifest.py`, `installer.py`, `manager.py`, `generate_update_manifest.py`):**
  - Standardized all three official release packages: `TileSetMapMaker-{version}-Windows-x86_64-Portable.exe`, `TileSetMapMaker-{version}-Windows-x86_64-Setup.exe`, and `TileSetMapMaker-{version}-Linux-x86_64.AppImage`, while preserving full backward compatibility with legacy Windows `.exe` filenames.
  - Added strict variant matching (`windows_installed`, `windows_portable`, `linux_appimage`) so Portable never cross-updates with Setup and Installed never cross-updates with Portable.
  - Added silent Inno Setup upgrade execution for `Windows Installed` (preserving install directory, shortcuts, and user configuration without bypassing UAC) and synchronized versioned filename updates for `Windows Portable` and `Linux AppImage`.
  - Extended `update-manifest.json` with per-artifact `"variant"` metadata and `--require-variants` verification in `.github/workflows/build.yml`.
- **UI Distribution Indicator (`about_dialog.py`, `preferences_dialog.py`, `update_dialog.py`, `localization.py`):**
  - Displayed the active distribution variant (`Windows Installed` / `Windows Portable` / `Linux AppImage` / `Source`) in the About dialog, Preferences → Updates tab, and Software Update dialog in both English and Polish.

## [9.10.6] - 2026-12-14

### Fixed — Synchronized Executable Filenames After Automatic Updates
- **Versioned AppImage & Portable Windows EXE Naming (`installer.py`, `manager.py`):**
  - Added `resolve_update_target_path()` so Linux AppImage updates install using the official versioned GitHub Release filename (e.g. `TileSetMapMaker-9.10.6-Linux-x86_64.AppImage`) in the same folder with executable `0755` permissions, and relaunch directly from the new file.
  - Preserved the previous AppImage intact on disk as the rollback fallback until `confirm_healthy_startup()` confirms the new version launched cleanly, then automatically prunes the previous file (never leaving old version copies behind).
  - Updated any user symlink used to launch the AppImage and any user `.desktop` file whose `Exec=` explicitly references the previous AppImage path (without modifying any other app's entries), and restored them on rollback.
  - On Windows, versioned portable EXEs (`TileSetMapMaker-<ver>-Windows-x86_64.exe`) synchronize their filename to the new version while fixed-name installed EXEs (`TileSetMapMaker.exe`) preserve their stable filename so system shortcuts stay intact.

## [9.10.5] - 2026-12-14

### Fixed — Language Persistence Regression & Relocation to General Settings
- **Reliable Language Persistence Across Restarts (`localization.py`, `preferences_dialog.py`):**
  - Fixed a regression where switching language in Settings (e.g. Polish → English) updated the live UI immediately via `currentIndexChanged`, causing `set_language()` to return early on Save while `PreferencesDialog._persist_preferences()` overwrote `app_config.json` with the stale in-memory `"language"` value.
  - `PreferencesDialog._persist_preferences()` now writes `"language"` directly into `ConfigManager.update_app_settings()`, `LocalizationManager.set_language()` always persists when `persist=True`, and `init_localization()` reloads the persisted language when rebinding `ConfigManager`.
  - Live language preview now uses `persist=False`, so clicking **Cancel** cleanly reverts the UI and preserves the previously saved language on disk.
- **Moved Language Selector to General (`preferences_dialog.py`):**
  - Relocated the language selector from **Appearance** to the top of **General** (removing the old control so only one language setting exists), displaying native language names (`English`, `Polski`) regardless of active locale and ensuring resetting Appearance never affects language.

## [9.10.4] - 2026-12-14

### Fixed — Complete Tileset Settings Layout Rebuild
- **Balanced 3×2 Preset Grid & Shared Form Alignment (`tileset_slicer_dialog.py`):**
  - Replaced 5+1 preset wrapping in `TilesetSlicerDialog` with `_BalancedPresetGrid`, rendering 3 equal columns × 2 rows (`16×16 | 24×24 | 32×32`, `32×48 | 48×48 | 64×64`, reflowing cleanly to 2×3 only on ultra-narrow widths) with active accent highlighting synced to the current cell size.
  - Unified **Cell Size** and **Additional Grid Parameters** onto a shared, font-metrics-aligned 2-column grid so all 8 numeric `QSpinBox` inputs align to the exact same left and right edges with uniform height, `" px"` suffix, and full arrow visibility.
  - Rebuilt **File and Grid Information** with a structured theme-aware key/value grid and full-width wrapped status/warning label (eliminating dark-only hardcoded colors and text clipping across all 4 themes, EN/PL locales, and 9–18 pt font sizes).
  - Reserved vertical scrollbar width dynamically so controls never overlap the scrollbar at larger font sizes while keeping **Cancel** and **Apply and Select** pinned cleanly at the bottom.

## [9.10.3] - 2026-12-14

### Fixed — Tileset Settings Text Wrapping & Scrollable Left Panel
- **No Text Clipping in `TilesetSlicerDialog` (`tileset_slicer_dialog.py`):**
  - Enabled rich-text word-wrapping and dynamic vertical sizing (`setWordWrap(True)`, `QSizePolicy.Policy.Ignored` horizontally) on the **File and Grid Information** label so long remainder warnings are always readable in full across EN and PL.
  - Wrapped the left settings sections in a vertical-only `QScrollArea` while keeping **Cancel** and **Apply and Select** pinned at the bottom of the column, preserving maximum width for the tileset preview canvas and preventing spinbox or button clipping at smaller window heights or higher DPI/font scales.

## [9.10.2] - 2026-12-14

### Fixed — Responsive Wrapping for Grid Size Preset Buttons
- **Shared `ResponsivePresetButtonGroup` Widget (`responsive_flow_layout.py`):**
  - Added a reusable flow-layout preset button group powered by `ResponsiveFlowLayout` that sizes buttons uniformly from live `QFontMetrics`, wraps automatically onto multiple rows in narrow panels, adapts vertical height dynamically without horizontal scrollbars, and updates cleanly on font/DPI/theme changes.
  - Applied across **Quick Grid Size Presets** in `TilesetSlicerDialog` (removing cramped `44 px` fixed widths and adding `px` suffixes to Cell Size inputs), `TilesetImportDialog`, `TilesetPaletteWidget` import settings, and `PreferencesDialog` Tileset Import presets, with clear pixel tooltips (`32×32 px`, `48×48 px`, etc.).

## [9.10.1] - 2026-12-14

### Fixed — Signed Update Manifest Generation, Release Verification & Updater Error Handling
- **Enforced Signed Manifest Generation & Verification in CI (`scripts/generate_update_manifest.py`, `.github/workflows/build.yml`):**
  - Added `--require-signature`, `--require-public-key`, `--verify`, `--require-platforms windows,linux`, and `--sign-existing` modes to `generate_update_manifest.py`.
  - Updated the GitHub Actions release job so it refuses to publish unsigned or incomplete releases, verifies the Ed25519 signature against the embedded `UPDATE_PUBLIC_KEY_HEX` before upload, attaches `update-manifest.json.sig` unconditionally, and verifies all required release assets after creation.
- **Distinct Updater Error Classification, Retry & Manual Fallback (`manifest.py`, `manager.py`, `update_dialog.py`, `update_toast.py`, `localization.py`):**
  - Separated error reporting for missing `update-manifest.json`, missing `update-manifest.json.sig`, invalid signature, unconfigured public key, SHA-256 checksum mismatch, missing OS package, incompatible CPU architecture, download failure, and install failure (full EN/PL translations).
  - Added a safe **Open Release Page** fallback button in `UpdateDialog` and `UpdateToastWidget` for older unsigned releases without ever allowing unverified installations.
  - Updated Retry to re-run the exact failed operation (`check` or `download`).

## [9.10.0] - 2026-12-14

### Fixed — Comprehensive Settings Audit & Broken/Unwired Preferences
- **Single Source of Truth & Migration (`config_manager.py`, `preferences_dialog.py`, `main_window.py`):**
  - Unified application preferences under `ConfigManager` (`CONFIG_VERSION = 2`) with a declarative `APP_SETTING_SCHEMA` for type coercion, range/choice validation, corrupt-value sanitization, and automatic one-time migration from legacy `QSettings` keys.
  - Fixed previously non-functional or unwired settings: **Default Brush Size** (now saved, loaded, and applied to `BrushSettings` and toolbar), **Grid Opacity** (now loaded on startup and applied live), **Render Checkerboard** (now wired to `MapCanvas` & `RenderOptions`), **Show Grid / Show HUD** (now loaded consistently on startup), **Object Rotation Step** & **Snap Objects to Grid** (now wired to `ToolContext`), and **Autosave Interval** (now applied on startup).

### Added — Expanded Preferences, Searchable Categories & Safe Reset/Backup
- **Searchable Category Sidebar & Full Action Bar (`preferences_dialog.py`, `localization.py`):**
  - Reorganized Settings into 9 scrollable categories (*Canvas & Grid*, *Appearance*, *Tools*, *Tileset Import*, *Keyboard Shortcuts*, *Updates*, *General*, *Paths & Export*, *Workspace & Performance*) with unique icons, live cross-category search, **Apply** (without closing), **Reset Category**, **Reset All Settings** (with confirmation; preserves projects, tilesets, Paths, and stamps), per-shortcut / all-shortcut reset, and portable JSON **Export / Import Settings**.
- **New Wired Preferences (`main_window.py`, `map_canvas.py`, `render_engine.py`, `history.py`, `export_selected_tiles_dialog.py`, `update_toast.py`):**
  - **General & Startup:** startup behavior (*Create new empty map* / *Reopen last project*), default projects directory, recent projects history limit.
  - **Maps & Projects:** default map width/height, default layer count, default map background color & transparency, default canvas zoom, rotating `.bak` project backups with configurable max backup count.
  - **Tilesets & Preview:** default tileset import directory, Tileset Preview grid visibility and default zoom (strictly independent from map tile size).
  - **Tools & Editing:** default eraser size, live brush/eraser preview toggles and opacity, configurable right-click action (*Quick Erase* / *Eyedropper* / *Pan*), mouse wheel mode (*Zoom* / *Scroll*), zoom speed, configurable Undo/Redo history limit.
  - **Paths & Export:** default Paths mode/width/grid, default export folder, export mode (*Individual Tiles* / *Single Image*), skip empty tiles, and filename prefix.
  - **Workspace, Performance & Notifications:** remember workspace layout toggle, status bar diagnostics toggle, tile pixmap cache limit (`MiB`), pause animations when window is inactive, read-only active engine backend info (`Rust Core` / `Python Fallback`), quick *Restore Default Workspace Layout* button, and update notification toggle (never suppresses error alerts).

## [9.9.0] - 2026-12-14

### Added — Configurable Default Map Tile Size
- **Default Map Tile Size Setting (`preferences_dialog.py`, `config_manager.py`, `localization.py`):**
  - Upgraded the `Canvas & Grid` tab in Settings with **Default Map Tile Size** (`EN`) / **Domyślny rozmiar kafelków mapy** (`PL`), offering presets `16×16`, `24×24`, `32×32` (factory default), `32×48`, `48×48`, `64×64`, `96×96`, `128×128`, plus a **Custom** mode with independent width and height spinboxes (`8–512 px`).
  - Persisted in `ConfigManager` (`default_map_tile_width`, `default_map_tile_height`) completely independently from **Default Tileset Tile Size** in the Tileset Import tab.
- **Startup, New Project & New Map Integration (`main_window.py`, `map_settings_dialog.py`):**
  - Replaced hardcoded `32×32` initialization in `MainWindow.__init__` and `MainWindow.new_project()` with the persisted user default.
  - Added `NewMapDialog` pre-filled with the global default map tile size while allowing per-map manual overrides without modifying the global default.
  - Changing the global default never alters already open maps or saved `.tmmap` projects; loading existing projects always preserves their stored tile dimensions.
- **Rectangular Map Tile Grid Compatibility (`map_model.py`, `project.py`, `render_engine.py`, `map_canvas.py`, `external_formats.py`):**
  - Added backward-compatible `tile_width` / `tile_height` support on `MapModel` and `Project` (keeping `tile_size` synchronized for square maps and older `.tmmap` files) across grid rendering, coordinate mapping, status bar display, and TMX export.

## [9.8.0] - 2026-12-14

### Fixed — Responsive Software Update Dialog & Automatic Download Lifecycle
- **Unfrozen `UpdateDialog` Opened from Preferences (`main_window.py`, `preferences_dialog.py`):**
  - Fixed a modality conflict where opening `Software Update` from the application-modal `PreferencesDialog` parented the non-modal `UpdateDialog` to `MainWindow`, causing Qt to block all mouse/keyboard clicks on `UpdateDialog` while `PreferencesDialog.exec()` held the modal grab. `UpdateDialog` now parents to the invoking modal dialog when opened from Preferences and stays non-modal when opened from `MainWindow`.
- **Safe Formatted Markdown Release Notes (`update_dialog.py`):**
  - Replaced raw `QPlainTextEdit` release notes with a sandboxed `QTextBrowser` (`setMarkdown()`, `openExternalLinks=False`, `openLinks=False`), rendering headings, lists, bold text, and code blocks cleanly without executing scripts or loading external resources.
- **Unified 8-State Updater & Staged Package Reuse (`manager.py`):**
  - Completed explicit `verifying` and `installing` states (`idle`, `checking`, `available`, `downloading`, `verifying`, `ready`, `installing`, `error`), persisted live `last_progress` across dialog reopens, supported both list and dict manifest artifact maps, and reused already-verified staged packages on disk so the same version is never re-downloaded.

### Added — Non-Blocking Bottom-Right Update Toast Notifications
- **In-Window Overlay Toast (`tileset_map_maker/ui/widgets/update_toast.py`, `main_window.py`):**
  - Added a theme-aware, bilingual (`EN`/`PL`), non-focus-stealing (`NoFocus`, `WA_ShowWithoutActivating`) toast anchored to the bottom-right corner of `MainWindow` that never blocks map painting, floating docks, or `MapCanvas` caches.
  - Displays live background download progress (green progress bar, `%`, downloaded/total, speed, ETA, indeterminate mode when server omits size), available update prompts (*Download* / *Later* with per-session nag suppression), ready-to-install confirmation with green check icon (*Restart & Install* with unsaved-project protection / *Later*), and error retry notices.
  - Clicking `X` during an active download hides only the toast while keeping the background download running seamlessly.

## [9.7.6] - 2026-12-14

### Improved — Cross-Platform Map Canvas Performance (High-DPI & High-Polling-Rate Mice)
- **In-Place Dirty-Patch `_viewport_cache` & Dirty-Rect Blits (`tileset_map_maker/ui/map_canvas.py`):**
  - Enabled `WA_OpaquePaintEvent` on `MapCanvas` and clipped `_viewport_cache` blits to `event.rect()` (scaled by `devicePixelRatioF()`), avoiding full-window backing-store flushes on hover and partial edits at 125%–200% DPI scaling.
  - Split viewport cache keys into `(view_sig, layers_sig)` and added in-place dirty-region patching of `_viewport_cache` during `BrushTool` and `EraserTool` strokes, eliminating full-viewport cache rebuilds on every painted tile (7.0×–16.2× faster painting across 100%–200% DPI).
  - Added intra-cell drag deduplication for 500–1000 Hz mice and dirty-region hover invalidation (`QRegion` covering only previous/new preview and HUD rect) without skipping tiles or delaying cursor response.
- **Native Backend & DPI Diagnostics (`tileset_map_maker/core/app_services.py`, `tileset_map_maker/main.py`, `benchmarks/bench_map_canvas_crossplatform.py`):**
  - Extended `DiagnosticService.build_report()` with active native backend (`Rust Core` vs `Python Fallback`), Qt/PyQt6 versions, QPA platform, and per-screen DPI/DPR metadata, and added `--diag-backend` CLI flag for direct EXE diagnostics on Windows.
  - Added cross-platform DPI & 1000 Hz mouse MapCanvas benchmark (`benchmarks/bench_map_canvas_crossplatform.py`).

## [9.7.5] - 2026-12-14

### Improved — Tileset Preview Rendering Performance & Dirty-Region Optimization
- **Viewport-Clipped & Dirty-Region Rendering (`tileset_map_maker/ui/tileset_palette_widget.py`):**
  - Replaced the per-cell Python checkerboard `fillRect` loop (which executed up to 262,144 calls/frame on large sheets) with a single cached 2×2 tiled `QBrush` filled only over the visible dirty intersection.
  - Added source-subrect viewport/dirty clipping for nearest-neighbor `drawPixmap` blits, eliminating full-sheet scaling on hover, selection, pan, and zoom while keeping zero extra full-sheet RAM copies.
  - Replaced full-sheet `O(cols × rows)` grid and selection `drawRect` loops with viewport/dirty-culled batched `painter.drawLines()` / `painter.drawRects()` calls.
  - Added dirty-region invalidation (`QRegion`) on hover, `leaveEvent`, click, and drag selection, deduplicated intra-cell drag `selection_changed` emissions, cached grid metadata, and added `O(1)` `get_selected_cell_count()`.
- **Benchmarks & Regression Tests (`benchmarks/bench_tileset_preview.py`, `tests/test_tileset_preview_performance.py`):**
  - Cut `4096×4096` cached paint from `276.7 ms` to `0.48 ms` (576×) and `8192×8192` from `1110.3 ms` to `0.42 ms` (2,643×), with hover at `0.13–0.14 ms` median and pan/zoom at `0.32–0.48 ms` median across `512×512`–`8192×8192`.

## [9.7.4] - 2026-12-14

### Fixed — Action Icon Deduplication & Visual Consistency Audit
- **Central Action Icon Registry & New Tabler-Style SVGs (`icons/outline/`, `tileset_map_maker/ui/icons.py`):**
  - Added `IconFactory.ACTION_ICON_REGISTRY`, `resolve_svg_name()`, `resolve_action_svg_name()`, and `get_action_icon()` as the single source of truth for action-to-icon mappings.
  - Added 5 consistent 24×24 Tabler-style outline SVGs: `toolbar-customize.svg`, `pixel-editor.svg`, `export-tmx.svg`, `perf-hud.svg`, and `update.svg`.
- **Eliminated Duplicate Icons Across Toolbars, Menus & Panels (`main_window.py`, `toolbar_manager.py`, `brush_options_bar.py`, `tileset_palette_widget.py`, `paths_panel.py`, `map_canvas.py`, `preferences_dialog.py`, `update_dialog.py`):**
  - Resolved the duplicate gear icon conflict: Application Preferences keeps `settings` (gear), Map Settings now uses `map-edit`, Customize Toolbar uses `toolbar-customize`, Toolbar Visibility uses `eye`, Tileset Slicer Config uses `slicer`, and Import/Display/Randomizer Options use `adjustments`.
  - Disambiguated Export actions (`export` PNG, `export-tmx` TMX, `file-zip` Game Bundle & Tileset ZIP), View/Project actions (`zoom_reset` vs `fit`, `open_last` `history` vs `open`), Generators/Brush actions (`terrain` vs `sparkles`, `dice` for Seed, `pixel-editor` vs `pencil` Rename, `move` for Toolbar Drag-Reorder), HUD toggles (`hud` vs `perf-hud`), New Tileset Folder (`folder-plus`), and Software Updates (`update`).
- **Automated Regression Guard (`tests/test_icon_consistency.py`):**
  - Added automated tests verifying zero byte-identical SVG files, rendering across all 4 built-in themes, zero unintended duplicate SVG icons across all 42 toolbar items, distinct settings/map/toolbar icons, and valid translated labels/tooltips.

## [9.7.3] - 2026-12-14

### Fixed — Headless `--smoke-test` CI Timeout
- **Headless `--smoke-test` Startup (`tileset_map_maker/ui/main_window.py`):**
  - Prevented the first-run onboarding modal dialog (`show_onboarding`) from firing during `--smoke-test` runs on clean environments, eliminating intermittent 60 s AppImage CI timeouts (exit code `124`).

## [9.7.2] - 2026-12-14

### Fixed — Linux AppImage TLS CA Bundle Resolution in Auto-Updater
- **Cross-Distro System CA Certificates (`tileset_map_maker/core/updater/manager.py`):**
  - Fixed `"Unable to reach GitHub. Check your internet connection."` inside Linux AppImages built on Ubuntu and run on Arch/Garuda/Fedora/openSUSE, where Ubuntu's compiled-in OpenSSL CA path does not exist and `ssl.create_default_context()` loaded 0 CA certificates.
  - Updated `_make_ssl_context()` to detect an empty CA store and load the host system's CA certificate bundle (`/etc/ssl/certs/ca-certificates.crt`, `/etc/ssl/cert.pem`, `/etc/pki/tls/certs/ca-bundle.crt`, etc.) while keeping strict `CERT_REQUIRED` and hostname verification, and separated TLS errors from offline errors.
  - Added regression test `test_ssl_context_resolves_system_ca_bundle_in_appimage_env` in `tests/test_auto_updater.py`.

## [9.7.1] - 2026-12-14

### Fixed — Opposing Border Collision in Narrow 1-Tile Paths Variants
- **Geometry-Aware Opposing-Border Composition (`rpg_autotile.py`):**
  - Fixed colliding opposing borders (such as two full parallel log-end columns jammed side by side on the 1-tile-wide pillar right of a wall notch) when a single tile exposes both opposing sides (`not W and not E`, `not N and not S`, 3-sided end-caps, or 4-sided isolated tiles).
  - Added universal border-depth & similarity analysis (`_analyze_opposing_borders()`) and 1:1 unscaled proportional narrow-tile composition (`_compose_opposing_borders_tile()`) in `RPGAutotile.rebuild_atlas()`, prioritizing compatible prebuilt/custom narrow variants first, preserving both outer boundaries and inner transition rims without stretching/blurring, and maintaining a clean unscaled interior band while leaving thin-border and 4-sided terrain-surround materials (`rim_balance`) untouched.
  - Added regression test `test_opposing_wide_borders_in_narrow_tiles_do_not_collide_2x2_2x3_3x3` in `tests/test_paths_2x2_cohesive_synthesis.py` covering 2×2, 2×3, and 3×3 sources across horizontal/vertical strips, end-caps, notches, and isolated tiles.
- **Release CI Manifest Generator (`tileset_map_maker/core/updater/__init__.py`):**
  - Switched `installer` and `manager` exports in `tileset_map_maker/core/updater/__init__.py` to lazy PEP 562 `__getattr__` loading so `scripts/generate_update_manifest.py` runs in bare Python 3.12 CI environments without `PyQt6` installed.

## [9.7.0] - 2026-12-14

### Added — Automatic Updates via GitHub Releases
- **Core Updater Engine (`tileset_map_maker/core/updater/`):**
  - Asynchronous GitHub Releases API checks on startup, periodically (every 6 hours), and on demand, using Semantic Versioning 2.0.0 comparison with stable-only default and opt-in pre-release support.
  - Automatic OS/architecture/distribution selection (`Windows-x86_64.exe`, `Linux-x86_64.AppImage`; never installs source archives) with trusted HTTPS host allowlisting, TLS certificate validation, offline/timeout/rate-limit handling, disk-space pre-checks, and PID lockfile concurrency protection.
  - Zero-dependency RFC 8032 **Ed25519** signature verification of `update-manifest.json` + `update-manifest.json.sig` combined with **SHA-256** integrity verification before any installation can proceed.
  - Streaming background downloader with HTTP `Range` resume, live speed/ETA reporting, cancel, and retry.
  - Platform-aware atomic installation & rollback: Linux AppImage atomic replacement (`os.replace`, `chmod 0o755`, single rolling `.bak`, read-only directory protection without `sudo`), Windows EXE `.cmd` updater helper waiting for PID exit with `.bak` rollback and relaunch, plus healthy-startup confirmation pruning old backups.
- **UI & Unsaved-Project Protection (`UpdateDialog`, `PreferencesDialog`, `MainWindow`):**
  - Added **Edit → Preferences → Updates** tab with 4 configurable modes (*Download & install on next launch* [default], *Download & ask*, *Notify only*, *Manual*), pre-release opt-in, version/last-check status, and manual controls.
  - Added **Help → Check for Updates...**, a non-intrusive status bar update badge, and the bilingual **UpdateDialog** with localized EN/PL release notes, progress bar, speed/ETA, and action buttons.
  - Immediate *Restart & Update* routes through `MainWindow.close()`, ensuring unsaved-project save prompts are respected and cancelling close aborts the restart/update.
- **Release Pipeline & Verification:**
  - Added `scripts/generate_update_manifest.py` (`--keygen` & CI manifest/signature generator) and integrated signed manifest publishing into `.github/workflows/build.yml`.
  - Added comprehensive unit and local-HTTP-server end-to-end tests in `tests/test_auto_updater.py` covering RFC 8032 Ed25519, SemVer, Range resume, signature/checksum rejections, rate limiting, read-only dirs, atomic Linux AppImage update/rollback/confirmation, Windows script generation, bilingual dialogs, and unsaved-project cancellation.

## [9.6.19] - 2026-12-14

### Fixed — Horizontal Cliff Cuts on Top End-Caps & Bends in 3×3 Paths
- **Nearest-Neighbor Outer-Corner Arch Seam Tapering (`rpg_autotile.py`):**
  - Fixed razor-sharp horizontal cliff cuts across `y = ht-1 | ht` on top end-caps (`CAP_N`) and bends (`BEND_SE`, `BEND_SW`) for tall asymmetric 3×3 corner arches (such as `terrain_summer (32×32)` water with a 9 px top perspective cliff), where a rigid `ht`-row crop at `y = cy_t..cy_t+ht-1` truncated the lower arch rows before reaching `y = ts - 1`, causing water width to jump abruptly from `10 px` to `24 px`.
  - Added `_taper_corner_v()` in `synthesize_vx_ace_from_3x3()` to smoothly map the final seam rows of truncated outer-corner arches down to the source corner's true boundary row (`ts - 1` / `2*ts`) using 100% original artist pixels (zero blur, zero interpolation), closing the arch naturally into the side banks without affecting already-aligned corners.
  - Added `test_tall_asymmetric_top_cap_tapers_smoothly_without_horizontal_cut` to `tests/test_centered_path_sources.py`.

## [9.6.18] - 2026-12-14

### Fixed — Duplicated Side Edges on 2×2 Timber & Horizontal-Log Walls
- **Eliminated Subsampling Aliasing in `is_cohesive_structured_2x2()` (`material_classifier.py`):**
  - Fixed a subsampling aliasing bug where `is_cohesive_structured_2x2()` called `_cell_directional_energy()` with `step_x = w // 16` (`3 px` on `48×48`), which stepped cleanly over thin 1–6 px vertical/horizontal architectural beams on plaster walls (`gx = 0.00, gy = 0.00`), causing full-rect 2×2 walls to fall back to `synthesize_vx_ace_from_2x2()` → `synthesize_vx_ace_from_3x3()` and duplicate side beams/log-ends into inner corners and edges around holes.
  - Replaced the subsampled check with exact 1 px core gradient measurement and lowered the non-medallion full-rect threshold (`max_g >= 1.5`), ensuring timber-framed plaster walls and horizontal-log walls stay on distortion-free 1:1 `synthesize_cohesive_2x2_surface()` with zero side-edge duplication.
  - Added `test_2x2_timber_and_horizontal_log_walls_never_duplicate_side_edges` to `tests/test_paths_2x2_cohesive_synthesis.py`.

## [9.6.17] - 2026-12-14

### Fixed — Shared End-Cap / Outer-Corner Frame & Unbroken Inner-Corner Banks in 3×3 Paths
- **Coupled `(cx_l, cx_r, cy_t, cy_b)` Outer-Corner Alignment (`rpg_autotile.py`):**
  - Replaced independent per-corner crop shifts in `synthesize_vx_ace_from_3x3()` with joint coordinate optimization sharing `cx_l` (TL+BL), `cx_r` (TR+BR), `cy_t` (TL+TR), and `cy_b` (BL+BR). Previously, independent shifts caused 4–5 px horizontal/vertical steps across the middle of end-caps (`CAP_W`, `CAP_E`, `CAP_N`, `CAP_S`) and islands.
- **Unbroken Inner-Corner Bank Layer (`rpg_autotile.py`):**
  - Hardened `_build_radial_inner_quads()` so stray interior pixels on wavy edge rows cannot punch holes through the intermediate bank zone (`r_outer > 1.0`, `r_norm <= 0.95`) on concave inner corners and bends.
- **Automated Variant Boundary-Compatibility Validation (`test_centered_path_sources.py`):**
  - Added `test_variant_boundary_compatibility_across_caps_bends_and_junctions` validating boundary continuity across all 4 end-caps, bends, straight segments, and T-junctions.

## [9.6.16] - 2026-12-14

### Fixed — Bi-Directional 2D 2×2 Surface Recognition & Corner Artifact Elimination
- **Bi-Directional Full-Rect 2×2 Detection (`material_classifier.py`):**
  - Fixed `is_cohesive_structured_2x2()` wrongly rejecting full-rect 2D structured 2×2 surfaces that have strong texture energy along BOTH X and Y axes (such as RPG Maker A3 tiled roofs with vertical ridges + horizontal curved tiles, brick masonry, or timber walls where `anisotropy < 1.65` and hand-drawn shading lacks a strict integer period). Previously these fell back to `synthesize_vx_ace_from_2x2()`, which shifted all 4 outer corners and produced rectangular shifted blocks even on simple rectangles.
  - Added a universal bi-directional full-rect check (`min_g >= 3.5 and max_g >= 4.5 and not outer_collar_uniform and not _is_closed_2x2_patch(...)`) so all full-rect 2D structured 2×2 surfaces use distortion-free 1:1 `synthesize_cohesive_2x2_surface()` while organic circular/ring 2×2 medallions remain untouched.
  - Added `test_bidirectional_2x2_tiled_roof_uses_cohesive_1to1_without_corner_artifacts` to `tests/test_paths_2x2_cohesive_synthesis.py`.

## [9.6.15] - 2026-12-14

### Fixed — Two-Layer Inner-Corner Bank Continuity in 3×3 Paths
- **Smooth Asymmetric Two-Layer Radial Inner Corners (`rpg_autotile.py`):**
  - Fixed diagonal shearing and abruptly cut intermediate banks on concave inner corners in `_build_radial_inner_quads()` when adjacent horizontal and vertical edges have different outer-to-bank ratios (e.g., `2 px` outer + `9 px` cliff on top vs `2 px` outer + `3 px` bank on sides).
  - Replaced single-radius sector sampling on multi-layer edges with exact two-layer ellipse mapping (`r_outer` for outer terrain, `band_t` across `[ox..rx]` / `[oy..ry]` for intermediate banks) plus a stray outer-pixel guard, ensuring seamless outer → bank → interior transitions across all 4 concave inner-corner orientations while preserving natural edge asymmetry and zero regressions on single-layer textures.
  - Extended `test_asymmetric_multilayer_3x3_preserves_full_intermediate_banks` in `tests/test_centered_path_sources.py` to verify all 4 concave inner corners.

## [9.6.14] - 2026-12-14

### Fixed — Asymmetric Multi-Layer Edge & Bank Preservation in 3×3 Paths
- **Per-Side Strict Outer-Rim Detection & Shift Clamping (`rpg_autotile.py`):**
  - Fixed excessive clipping of multi-layer top/bottom/side banks in `synthesize_vx_ace_from_3x3()` (such as water with cliff or seafoam shores in `terrain_summer (32×32)`), where `_calc_shift()` shifted past the outer terrain boundary and sliced through intermediate banks, and `is_outer()` misclassified contrasting brown cliffs as outer grass.
  - Added `is_strict_outer` in `_analyze_patch_materials()` (RGB + chroma distance to true outer terrain) and independent per-side shift clamping for top, bottom, left, and right edges: sides with an intermediate bank (`>= 3 px`) now retain their full bank structure plus a proportional outer-terrain margin while preserving navigable interior width, without forcing symmetric margins or affecting single-layer organic textures.
  - Added `test_asymmetric_multilayer_3x3_preserves_full_intermediate_banks` to `tests/test_centered_path_sources.py`.

## [9.6.13] - 2026-12-14

### Fixed — Clipped Rounded Outer Corners on 3×3 Organic Paths
- **Seam-Aligned Outer-Corner Extraction (`rpg_autotile.py`):**
  - Fixed stepped clipping on rounded/irregular 3×3 outer corners (such as `terrain_summer (32×32)` grass on dark and light sand) where `synthesize_vx_ace_from_3x3()` cropped outer corners rigidly at `(sl, st)` while the curved corner contour lay further inward toward `(ts - ht, ts - ht)`, leaving 4–9 px vertical/horizontal cliffs at corner-to-edge joins.
  - Added universal silhouette-based outer-corner crop alignment (`_align_outer_corner`) that aligns all 4 outer corners (`q_tl`, `q_tr`, `q_bl`, `q_br`) inside their source 3×3 corner tiles directly against their adjacent horizontal and vertical edges without blurring, interpolation, or synthetic pixels — reducing corner seam mismatches on `terrain_summer.png` grass on dark sand from `~48 px` to **`1 px` total across all 4 corners** (`TL=0, TR=1, BL=0, BR=0`).
  - Added `test_rounded_3x3_outer_corners_align_without_stepped_clipping` to `tests/test_centered_path_sources.py`.

## [9.6.12] - 2026-12-14

### Fixed — Empty-Center 3×3 Paths Detail Preservation on High-Contrast Backgrounds
- **Eliminated False `_sweep_path_cap` Flattening on Bright Backgrounds (`rpg_autotile.py`):**
  - Diagnosed why identical 3×3 empty-center organic grass patches in `terrain_summer (32×32)` produced rich natural foliage on dark sand (`contrast = 0.175`) but mechanically striped, flattened surfaces on bright light sand (`contrast = 0.482`): `synthesize_vx_ace_from_3x3()` unconditionally routed any `empty_center` patch with `contrast >= 0.35` into `_sweep_path_cap()`, wiping out organic pixel-art grain and irregular contours.
  - Added universal geometric gating `_is_flat_concentric_ring()` so `_sweep_path_cap()` is only used for genuinely smooth, flat-band concentric rings (`< 5%` tangential pixel variation and outer-only corners), keeping textured 3×3 rings on the full detail-preserving synthesis pipeline regardless of background brightness.
  - Verified on `terrain_summer.png` that light-sand grass now matches dark-sand grass in detail (`5` interior shades, `181` vs `171` horizontal pixel transitions, up from `2` shades / `28` transitions) with zero regressions across all 51 Paths tests, and added `test_empty_3x3_organic_ring_is_invariant_to_background_brightness` to `tests/test_centered_path_sources.py`.

## [9.6.11] - 2026-12-14

### Fixed — Concave Inner-Corner Alignment & Rectangular Artifacts in 2×2 Paths
- **Phase-Aligned VX Ace Inner Corners (`material_classifier.py`):**
  - Fixed a diagonal half-tile quadrant swap in `synthesize_cohesive_2x2_surface()` where VX Ace inner corners `(2,0)`, `(3,0)`, `(2,1)`, `(3,1)` were populated from `q11/q21/q12/q22` instead of the exact native-phase `QUAD_CENTER` quadrants they replace in `SUBTILES_VX_ACE` (`q22/q12/q21/q11`), which had caused visible rectangular shifted blocks on both sides of concave notches.
  - Replaced the unconditional `4×4` outer-corner stamp on inner corners with `_measure_uniform_perimeter_outline()`, so directional/periodic textures without a uniform 4-sided solid frame (such as wooden logs, roofs, planks, and shingles) keep 100% continuous, unmodified interior texture across all 4 concave corner orientations, U/L/T notches, and internal holes, while framed 4-sided slabs still carry their exact thin `1–2 px` outline tip.
  - Expanded pixel-level graphical verification in `tests/test_paths_2x2_cohesive_synthesis.py` across 7 square/rectangular tile sizes (`16×16` through `64×64`, `32×48`, `48×32`), non-divisor texture periods, U-notches, and erase updates.

## [9.6.10] - 2026-12-14

### Fixed — Paths Generator UI, Selection Sync & Global Numeric Spinbox Arrows
- **Global `QSpinBox` / `QDoubleSpinBox` Up/Down Arrows (`theme_manager.py`):**
  - Replaced the broken CSS border-triangle hack (`width: 0px; border-left/right: transparent`) in `build_qss()` — which Qt QSS rendered as small solid squares across Brush Size, Path Width, Animation controls, and Settings — with cached 24×24 antialiased PNG triangle icons rendered via `QPainter` and colored from active theme tokens (`text_primary`, `text_disabled`, `icon_active`), preserving Windows 10/11 step-button sizing and HiDPI clarity without external SVG plugin dependencies.
- **Paths Generator Dialog Responsiveness, Placeholders & Contrast (`path_generator_dialog.py`):**
  - Fixed unformatted `{w}`, `{h}`, `{tw}`, `{th}`, `{cols}`, `{rows}`, `{count}` placeholders in `lbl_tileset_info` caused by passing `total=` instead of `count=` to `tr("path_gen.tileset_info", ...)`.
  - Eliminated left-pane label/control clipping by moving `lbl_tileset_info` onto its own word-wrapped row, enforcing `minimumWidth(380)` on the left scroll pane and non-collapsible splitter panes, left-aligning `QFormLayout` labels with `ExpandingFieldsGrow`, setting `AdjustToMinimumContentsLengthWithIcon` on all left-pane `QComboBox` controls, and hiding inactive animation sub-controls when animation is unchecked.
  - Improved diagnostic readability across dark and light themes by using `text_primary` + accent left border on `detectedBadge` and theme-luminance-aware semantic colors on animation validation labels.
- **Paths Generator Selection Synchronization (`path_generator_dialog.py`):**
  - Cleared stale analysis/synthesis/variant caches and reset the detected-group selector whenever switching tilesets or selecting a new tile/region, ensuring the generator always synthesizes from the currently selected graphic.
  - Added regression tests in `tests/test_paths_ui_and_spinbox_arrows.py`.

## [9.6.9] - 2026-12-14

### Fixed — Universal Paths Generator 2×2 Cohesive Directional/Periodic Synthesis
- **Cohesive 2×2 → 2×3 VX Ace Surface Synthesis (`material_classifier.py`, `rpg_autotile.py`):**
  - Extended `_axis_pattern()` with approximate RGB SAD periodicity detection (handling hand-drawn pixel art with subtle shading variation) and added universal pixel-based `is_cohesive_structured_2x2()` + `synthesize_cohesive_2x2_surface()` without adding any material categories or extra UI settings.
  - Directional and periodic 2×2 selections (such as wooden roofs, planks, shingles, bricks, or rectangular `32×48` / `48×48` blocks) now map directly onto the 4×4 VX Ace body with zero half-tile phase shift, zero tri-wave mirroring distortion, zero blurring, and clean interior-aligned inner corners — reproducing the original 2×2 block pixel-for-pixel while tiling smoothly across larger surfaces and holes.
  - Preserved organic circular 2×2 medallion synthesis (`synthesize_vx_ace_from_2x2`) without regression and added `tests/test_paths_2x2_cohesive_synthesis.py`.

## [9.6.8] - 2026-12-14

### Performance — Incremental Dirty-Region Minimap Updates for Undo/Redo & Pixel Editor
- **Eliminated Redundant Full Minimap Invalidations (`MainWindow` & `MinimapWidget`):**
  - Added `MinimapWidget.request_incremental_refresh()` plus `full_rebuilds` / `partial_updates` / `last_updated_blocks` counters, and routed tile Undo/Redo (`_on_history_changed`) and map Pixel Editor edits (`open_pixel_editor_for_map`) through incremental dirty-chunk updates instead of full `invalidate()` rebuilds.
  - Verified on a `2048×2048` map that single-tile and distant multi-tile edits trigger `0` full rebuilds and complete in **`0.29 ms` median** (vs `1013.35 ms` full rebuild — **~3500× faster**), with pixel-exact parity against a full reference rebuild.
  - Added `test_2048x2048_single_tile_and_distant_edits_incremental_parity` to `tests/test_minimap_cache.py`.

## [9.6.7] - 2026-12-14

### Performance — Deferred Post-Stroke Minimap Updates
- **Suspend Minimap Rendering During Active Edit Strokes (`MapCanvas` & `MinimapWidget`):**
  - Added `edit_stroke_started` / `edit_stroke_finished` lifecycle signals on `MapCanvas` covering all continuous editing tools (Brush, Eraser, Paths, Stamps, Randomizer, Animated Tiles, right-click erasing) and one-shot tools (Flood Fill, Wand), with automatic cleanup on `mouseReleaseEvent`, `focusOutEvent`, `leaveEvent`, `set_tool`, `set_project`, and `Escape`.
  - `MinimapWidget` now suspends overview image rendering during active strokes (`0` mid-stroke renders) while keeping camera viewport navigation live, and performs a **single coalesced dirty-region refresh** upon stroke release — cutting 256×256 (5L) continuous 5×5 stroke time with visible minimap from `4.18 ms` to **`1.58 ms` (`p95 = 2.08 ms`, 2.6× faster)** plus a single `3.24 ms` post-release update.
  - Added regression test in `tests/test_minimap_cache.py` asserting zero mid-stroke overview renders, a single post-release refresh, and safe recovery across all cancellation paths.

## [9.6.6] - 2026-12-14

### Fixed — Paths Neighbor Dirty-Tracking & Incremental ChunkCache Refresh
- **Missing `layer.bump_revision()` on In-Place Path Neighbor Updates (`paths/renderer.py`, `autotile_engine.py`, `object_tool.py`):**
  - Fixed a regression where `PathMapRenderer.commit_placements()`, `AutoTileEngine.update_rpg_tile_at()`, and `AutoTileEngine.apply_rpg_autotile_stroke()` mutated existing neighboring Path tiles in-place (`source_x`/`source_y`/`asset_id`) without calling `layer.bump_revision(col, row)`, leaving stale disconnected variants in `ChunkCache` (especially across 16×16 chunk boundaries) until a later full rebuild.
  - Also bumped `layer._revision` in `ObjectTransformCommand` and `MultiObjectTransformCommand` so `MapCanvas._viewport_cache` refreshes immediately on object Undo/Redo.
  - Added pixel-exact incremental-vs-reference regression tests in `tests/test_paths_incremental_render_regression.py` covering cross-chunk Path painting, T-junctions/crossroads, erasing, Undo/Redo, zoom cycles (`100%→50%→25%→100%`), `32×32`/`48×48` tilesets, portable `.tmmap` round-trip, and Rust Core vs Python Fallback parity.

## [9.6.5] - 2026-12-14

### Performance & Stability — Nearest-Neighbor LOD ChunkCache, Memory & Leak Verification
- **Nearest-Neighbor LOD `ChunkCache` (`RenderEngine`):**
  - Added automatic `2×` (`zoom ≤ 0.55`) and `4×` (`zoom ≤ 0.28`) nearest-neighbor LOD chunks derived directly from cached full-res chunks (`FastTransformation`) — eliminating zoomed-out cache thrashing and per-tile fallback stalls across all tile sizes (`16×16`–`64×64`):
    - `Zoom 25–200%` (256×256 5L): `p95` dropped from `130.30 ms` to **`4.61 ms`** (`p99 = 4.66 ms`, **28× faster**).
    - `Pan 50%` (256×256 5L, 32 px): `p95 = 3.46 ms`, `p99 = 3.47 ms` (**4.2× faster** vs `14.55 ms`).
    - `Pan 50%` (128×128 5L, 48 px): `p95 = 3.73 ms`, `p99 = 3.78 ms` (**5.4× faster** vs `20.36 ms`).
- **Viewport Cache Cleanup & Isolated Memory/Leak Verification:**
  - Cleared `MapCanvas._viewport_cache` on `set_project()` to release previous project backing pixmaps immediately.
  - Verified zero memory leaks over 30 consecutive open→render→close cycles (`119.10 → 119.57 MB` RSS open; `30.46 → 29.38 MB` USS after close) and confirmed `512×512` (2L) isolated footprint at **`283.59 MB` RSS / `256.74 MB` PSS / `254.64 MB` USS** (`-64%` vs `v9.4.0`).

## [9.6.4] - 2026-12-14

### Performance — Smooth Interactive Map Canvas & Zero-Thrash ChunkCache
- **Composite Viewport Backing Cache (`MapCanvas`):**
  - Separated static map + grid rendering from interactive overlays (brush/eraser/stamp previews, selection marquee, HUD) using a device-pixel-aware `_viewport_cache` `QPixmap` — reducing cursor hover latency on 256×256 (5L) from `3.06–232.68 ms` down to **`0.22 ms` (>4000 FPS, zero lag on 144/165 Hz displays)**.
- **Non-Thrashing `ChunkCache` (`RenderEngine`):**
  - Increased `ChunkCache` budget from `96 MB` to `256 MB` and added a multi-layer thrash guard that draws directly when zoomed-out multi-layer working sets exceed the cache budget — eliminating 4–11 FPS panning/zooming stalls on 5-layer `32×32` and `48×48` maps (`89.80 ms → 4.92 ms`, **203 FPS** at 0.5× pan; `4.43 ms`, **226 FPS** on 48×48 tilesets).
- **Tiled Checkerboard Brush & Batched Cosmetic Grid (`RenderEngine`):**
  - Replaced the per-frame nested Python `draw_checkerboard` loop (7,200–28,800 `QRectF` calls when zoomed out) with a cached `QPixmap` tiled `QBrush`, batched `draw_grid` into a single `painter.drawLines()` call with sub-pixel culling below `4 px/tile`, and deduplicated `MapCanvas.cursor_moved` emissions to tile boundaries.

## [9.6.3] - 2026-12-14

### Fixed
- **Minimap Layer Groups, Floating/Tabbed Lifecycle & Empty-Damage Safety (`MinimapWidget`):**
  - Tracked effective layer group visibility and opacity (`project.get_effective_visible` / `get_effective_opacity`) in the minimap layout key so toggling a parent group immediately updates the overview.
  - Eliminated blank flashes on `invalidate()` while visible, resolved Qt dock `visibilityChanged` / `isVisible()` timer startup races on tabbed and floating/multi-monitor panels (`set_panel_visible`, `resizeEvent`, `paintEvent` self-heal), and guarded empty damage rects in `_queue_damage()`.
  - Expanded `tests/test_minimap_cache.py` with layer group visibility/opacity, continuous 5×5 brush paint/erase, and floating dock tests verified under both Rust Core and Python Fallback.

## [9.6.2] - 2026-12-14

### Fixed

- Refresh the Minimap after painting, erasing, undoing edits and switching maps. Opening, importing or dropping a portable `.tmmap` project now connects the panel to the loaded map and its textures.

### Performance

- Keep a reduced-resolution overview and redraw edited regions in batches. Panning and zooming update the camera overlay independently. Hiding the panel pauses overview rendering.
- The canvas tracks animations encountered while drawing, avoiding a full map scan on every animation tick.

## [9.6.1] - 2026-12-14

### Final Performance Optimizations, Regression Fixes & Repository Cleanup
- **Zero-Copy Rust Flood Fill & Magic Wand (`grid_flood_fill_u8`):**
  - Added zero-copy `grid_flood_fill_u8(&[u8], w, h, col, row) -> (coords, min_c, min_r, max_c, max_r)` to Rust Core (`tmm_native`), replacing 65,536-element `Vec<i32>` PyO3 conversions and 4 Python bounding-box generator passes — recovering and beating v9.4.0 on `wand_select_256x256` (`98.39 ms → 76.50 ms`, `-22%` vs v9.5.0).
- **Lazy `MapItem` Slots (`_id`, `_properties`, `_property_types`) & Compact `TileFillCommand`:**
  - Eliminated 32,768 empty-dict and 16,384 string allocations per 128×128 fill and skipped throwaway `before_non_empty` capture on Redo + O(1) bounds chunk dirtying — cutting `map_flood_fill_128x128_e2e` from `113.60 ms` to **`73.39 ms` (`-35%`)**, `map_flood_fill_128x128_undo_redo` from `92.18 ms` to **`48.78 ms` (`-47%`)**, `256×256` (10L) peak memory from `554.5 MB` to **`418.4 MB` RSS (`391.4 MB` PSS, `-25%`)**, and isolated `512×512` (2L) memory from `389.3 MB` to **`292.7 MB` RSS (`262.6 MB` PSS)**.
- **Repository & Documentation Cleanup:**
  - Completed the Rust migration and removed completed/obsolete roadmaps (`PERFORMANCE_ROADMAP.md`, `PERFORMANCE_ROADMAP.pl.md`) and superseded benchmark scripts/snapshots (`benchmarks/run_benchmarks.py`, `benchmarks/run_benchmarks_v2.py`, `after_v9.0.0.json`, `v2_python_fallback.json`, `v3_python_v9.5.0.json`), updating `README.md`, `README.pl.md`, and `build.py`.

## [9.6.0] - 2026-12-14

### Portable `.tmmap` v2 Project Format, Cross-Platform Paths & Missing Resources Recovery
- **Self-Contained Portable `.tmmap` v2 Container (`ProjectIO`):**
  - `.tmmap` files now save as an atomic ZIP container (`manifest.json` + deduplicated SHA-256 `resources/sha256_<digest><ext>` entries) embedding all tilesets, Paths (`RPGAutotile`), animated sprites, project stamps, `pixel_edits`, and multi-map data in a single portable file that opens identically after moving between Windows and Linux or deleting external tileset folders.
- **Lazy Embedded Resource Streaming (`EmbeddedResourceProvider` & `AssetManager`):**
  - Embedded PNGs are streamed on demand when rendered (`QPixmap.loadFromData` + PIL fallback) instead of decoding the entire archive into RAM on open, with strict ZIP validation against path traversal, symlinks, and oversized entries.
- **Cross-Platform Path Resolution (`external_formats.py` & `models/asset.py`):**
  - Fixed Windows drive/UNC paths (`C:\...`, `\\server\...`) and backslash relative paths (`assets\tile.png`) being misinterpreted as literal filenames on Linux, with case-insensitive fallback resolution.
- **Legacy `.tmmap` v1 Backward Compatibility:**
  - Automatically detects and opens plain-JSON `.tmmap` v1 projects without mutating the original file on disk.
- **Missing Resources Recovery Dialog (`MissingResourcesDialog`):**
  - Added bilingual (`EN`/`PL`) Missing Resources recovery dialog with single-file locate, recursive folder scan (SHA-256 exact match → filename + pixel dimensions match → ambiguous manual confirmation), immediate cache/map/Paths/Minimap refresh, and save-time warning when assets are missing.
- **Project Open Initialization & Cache Refresh (`MainWindow.open_project`):**
  - Fixed stale `RenderEngine` chunk caches, unrefreshed `PathsPanel` thumbnails, and stale `rpg_autotiles` registries when switching projects.

## [9.5.0] - 2026-12-14

### Performance Optimizations — Static/Dynamic Chunk Split, In-Place Dirty Patching & Fast Cold Build
- **Static/Dynamic Split in `ChunkCache`:**
  - Separated static tiles from animated/overflowing items per 16×16 chunk so animated objects never force static tiles to be redrawn — cutting 50 visible animated objects on 256×256 from `42.95 ms` to **`6.78 ms` (147 FPS)** and 100 animated objects to **`11.69 ms` (85 FPS)**.
- **In-Place Partial Dirty-Cell Patching (`Layer._dirty_cells`):**
  - Small edits (≤ 24 cells per chunk) now patch only the modified tile rects directly on the cached chunk `QPixmap` — cutting dirty 1-tile edit+render latency from `16.44–19.06 ms` down to **`3.06–4.98 ms` (>200 FPS while painting)**.
- **Zero-Allocation Fast Static Chunk Painter (`_draw_static_item_fast`):**
  - Added per-chunk local asset pixmap caching and integer `drawPixmap` fast path — cutting cold rendering by **~2.5×** (`406 ms → 173.1 ms` on 128×128 5L; `874 ms → 344.4 ms` on 256×256 10L).
- **Compact `TileFillCommand` & `Layer.fill_uniform_coords()`:**
  - Eliminated intermediate 16,384-entry dicts and double cloning on uniform bucket fills — cutting `map_flood_fill_128x128_e2e` to **`113.6 ms`** and **`9.38 MB`** Python heap (**9.8× faster & -81% Python heap vs `v8.0.2`**).
- **Isolated-Process Memory & v3 Benchmark Suite (`benchmarks/run_benchmarks_v3.py`):**
  - Verified zero memory leaks across 3× project open/close cycles (`140.1 MB → 70.0 MB` RSS), true `512×512` (2L) footprint (`389.3 MB` open → `76.1 MB` after close), and 50–1,000 animated object scaling.

## [9.4.0] - 2026-12-14

### Performance Optimizations & Rigorous Benchmark Suite v2
- **`MapItem.__slots__`, Fast Monotonic IDs & Batch Chunk Dirtying:**
  - Added `__slots__` and fast process-unique `_next_item_id()` to `MapItem`, plus `Layer.set_tiles_batch()` wired into `FillTool` and `TileBatchCommand` — cutting `map_flood_fill_128x128` Python heap from `26.7 MB` to **`14.5 MB`** (`-70%` vs `v8.0.2`) and time to **`245 ms`** (`4.5×` faster vs `v8.0.2`), with 16,384-tile Undo+Redo in **`83.9 ms`**.
- **Rust-Accelerated Magic Wand (`WandTool`):**
  - Wired `tmm_native.grid_flood_fill_i32` into `WandTool`, accelerating 256×256 contiguous selection by **4.4×** (`372.5 ms` → `84.7 ms`).
- **Tuned `ChunkCache` Granularity (`16×16` tiles/chunk):**
  - Tuned `CHUNK_SIZE` from `32×32` to **`16×16`**, reducing dirty 1-tile edit+render latency from `58.2 ms` to **`16.44 ms` (60+ FPS while painting)** and 50 animated objects on 256×256 from `114.2 ms` to **`42.95 ms`**.
- **Rigorous Benchmark Suite v2 (`benchmarks/run_benchmarks_v2.py`) & PSS Memory Metrics:**
  - Added cold-cache vs warm-cache vs dirty-chunk rendering tests, whole-process Linux **VmRSS & PSS** (`PerformanceMetrics.process_pss_mb()`), side-by-side Rust vs Python fallback runs, and large-map scalability tests (`512×512`, `1024×1024`, `2048×2048`), documented in `PERFORMANCE_ROADMAP.md` / `PERFORMANCE_ROADMAP.pl.md`.

## [9.3.0] - 2026-12-14

### New Features — Multi-Layer Selection for Tile & Overlay Exports
- **Arbitrary Multi-Layer Export Selection (`layer_mode='selected_layers'`):**
  - Added `_resolve_layers_to_render()` in `tileset_exporter.py` supporting `All Visible Layers`, `Active / Single Layer`, and `Selected Layers` (any arbitrary combination of map layers, including non-adjacent and manually checked hidden layers) composited strictly in original ascending map order with full opacity, alpha, transforms, `pixel_edits`, and current animation frames — without modifying project layer visibility or state.
  - Works seamlessly with both **Individual Tiles** (e.g., 12 tiles × 3 layers → 12 composited PNGs) and **Single Image** (12 tiles × 3 layers → 1 combined overlay PNG).
- **Organized 4-Section Export Dialog (`ExportSelectedTilesDialog`):**
  - Structured into **Export Mode**, **Layers to Export**, **Output Settings**, and **Export Preview** (with debounced live thumbnail rendering only the selected layers).
  - Added checkable layer list with visibility tags, selected-layer counter, quick-action buttons (**Select All**, **Deselect All**, **Select Visible**, **Invert**), empty-selection guard disabling export when 0 layers are chosen, and stable per-project layer ID persistence.

## [9.2.0] - 2026-12-14

### New Features — Tile Export Modes (`Individual Tiles` / `Single Image`)
- **Combined Single-Image PNG Export (`export_mode='single_image'`):**
  - Extended the shared tile exporter (`tileset_exporter.py`: `export_map_selected_tiles`, `export_tileset_single_image`, `render_map_selection_image`) with an **Export Mode** selector offering both **Individual Tiles** (existing folder/ZIP behavior) and **Single Image** (one combined lossless RGBA PNG preserving exact spatial tile placement without grid, margins, or spacing).
  - Supports rectangular tiles, irregular selections (unselected gaps remain 100% transparent), single-layer and composited all-visible-layers map exports, rotations/flips, non-destructive `pixel_edits`, and current animation frames — rendering only the selected region without rendering the full map.
- **Unified Export Dialog Across Map & Tileset Preview (`ExportSelectedTilesDialog`):**
  - Added **Export Mode** (`Individual Tiles` / `Single Image`), live output file count & pixel dimensions summary, compact checkerboard thumbnail preview, direct PNG save in `Single Image` mode (no ZIP required), and automatic persistence of the last chosen export mode.
  - Wired `ExportSelectedTilesDialog.for_tileset()` into `Tileset Preview` (including a new right-click **Export Selected Tiles...** action) and `Tileset Library` export flows.

## [9.1.1] - 2026-12-13

### Bug fixes
- **Fixed Multi-Tile Animated Sprites Rendering as Single-Tile Crops on the Map:**
  - Added `RPGAutotile.is_animated_multi_tile_object` and updated `BaseTool.create_items_from_selection()` so selecting any multi-tile animated sprite (e.g., `1×2` `48×96 px` doors, `2×2`, `2×3`, `W×H`) from the Paths panel places all synchronized sub-tile cells in one click anchored at the bottom-left tile (`col, row`) — with a full `W×H` cursor preview and zero Wang autotiling corner interference.
  - Updated `AutoTileSandboxWidget` to preview complete multi-tile animated sprites centered with a fixed anchor instead of tiling them into 1×1 path cells.
  - Added proportional bottom-left multi-tile frame scaling in `RenderEngine.draw_item()` so single-item multi-tile animations are never squashed into 1×1 cells, and ensured animated objects crossing 32×32 chunk boundaries render seamlessly in lockstep.
  - Updated `EraserTool` to cascade-erase all sibling cells sharing a multi-tile animated object's `group_id` (with atomic Undo/Redo), eliminating orphaned fragments.

## [9.1.0] - 2026-12-13

### New Features & Fixes — Animated Spritesheets, Timeline & Multi-Tile Animated Objects
- **Multi-Tile Spritesheet Slicing & Validation (`slice_spritesheet_frames`):**
  - Replaced the hardcoded 1×1 single-tile frame extractor with a deterministic, validated spritesheet slicer supporting arbitrary frame sizes (`1×1`, `1×2`, `2×1`, `2×2`, `2×3`, `W×H`) and rectangular tiles across `Automatic`, `Horizontal`, `Vertical`, `Grid`, and `Manual` layouts.
  - Mismatched layouts no longer silently slice invalid or clipped frames — the UI displays a clear warning and offers a one-click **Apply Suggested** button.
- **Visual Frame Overlay & Compact Animation Timeline (`AnimationTimelineWidget`):**
  - Added live numbered frame boundaries (`1`, `2`, `3`, ...), playback direction arrows, and active-frame highlighting directly on the tileset picker.
  - Added a compact horizontal filmstrip timeline with complete frame thumbnails, drag-and-drop reordering, frame click-to-preview, Add/Duplicate/Delete/Reverse actions, per-frame duration editing (`ms`), and a live `Frame X/Y` counter.
- **Dedicated `Create Animated Tile / Object...` Workflow (`Tileset Preview`):**
  - Separated **Animated Tiles / Objects** (doors, gates, chests, torches, flags, fountains) from **Animated Paths** (water, lava, rivers): right-clicking any selection in `Tileset Preview` now opens `AnimatedTileDialog` with a fixed-anchor live preview (`AnimatedSpritePreviewWidget`) and creates a synchronized multi-tile animated stamp ready to paint on any map layer without autotiling masks.
- **Fixed Playback Engine, Sandbox Preview & Live Map Rendering:**
  - Fixed inverted `speed` calculation in `AnimationScheduler` (`2.0×` is now 2× faster instead of 2× slower), fixed `Play`/`Pause`/`Stop`/`Previous`/`Next` state handling, added `Reverse` mode, fixed `Ping-Pong` endpoint bounce, and separated `Preview Speed` so it never mutates saved project timing.
  - Fixed `AutoTileSandboxWidget` and `RenderEngine` so **Animated Paths** actually animate every Wang 47-blob variant via cached per-frame atlases (`RPGAutotile.get_frame_atlas_pixmap`) on both the sandbox and live maps, while multi-tile animated objects share a per-placement sync `group_id` to prevent tearing.
  - Optimized `MapCanvas` animation ticks to skip idle repaints when no visible animated tiles exist on the active map.

## [9.0.0] - 2026-12-13

### Major Architecture Upgrade — Hybrid Python + Rust Core & Chunk-Cached Rendering
- **Compiled Rust Core (`native/` → `tmm_native`, PyO3 `abi3-py310` + Rayon):**
  - Added a compiled Rust acceleration engine (`native/src/{lib,pixels,map,paths}.rs`) with explicit runtime loader & status reporting (`tileset_map_maker/core/native_bridge.py`).
  - Accelerated **Pixel Editor** flood fill (`pixel_flood_fill_rgba`, up to **1,592× faster** on 256×256 RGBA) and non-destructive pixel diffing (`diff_rgba_buffers`, up to **13.9× faster**) with bit-exact parity.
  - Accelerated **Paths Generator** prebuilt tile feature extraction & edge compatibility scoring across all CPU threads via Rayon (`analyze_tileset_features_rgba`, **32.4× faster** on 48-tile sets).
  - Accelerated **Map Flood Fill** (`grid_flood_fill_i32`) + eliminated redundant `MapItem.clone()` allocations (**3.5× faster**, **-45% peak RAM** on 128×128 maps).
  - Accelerated empty-tile alpha detection in `TilesetExporter` (`is_rgba_completely_transparent`, contributing to **8.0× faster** selected-tile ZIP export).
- **Chunk-Cached Rendering (`ChunkCache` 32×32 tiles/layer + Dirty Regions):**
  - Added per-layer 32×32-tile `QPixmap` chunk caching with bounded 96 MB LRU eviction, O(1) dirty-chunk tracking (`Layer._chunk_revisions` + `AssetManager.cache_generation`), and automatic live bypass for animated or overflowing tiles.
  - Reduced viewport frame time from **221–437 ms** down to **1.99–2.78 ms** (**111×–157× faster**) while maintaining exact nearest-neighbor pixel-art fidelity.
- **Performance Diagnostics & Optional Performance Monitor HUD:**
  - Extended `Help → Export Diagnostics...` with `performance_diagnostics` (Rust Core status/version/Rayon threads, render backend, frame time/FPS, cross-platform RAM usage, bounded cache stats, recent operation timings).
  - Added an off-by-default `View → Performance Monitor (HUD)` toggle displaying live frame time, FPS, RAM, chunk cache hit rate, and Rust Core status.
- **Zero-Setup Distribution & Documentation:**
  - Integrated Rust Core release compilation into `build.py` (`--target native`, `exe`, `appimage`, `source`), `TileSetMapMaker.spec`, and `.github/workflows/build.yml` (with Cargo caching) so end users of Windows EXE and Linux AppImage need zero Rust/Python setup.
  - Added repeatable benchmark suite (`benchmarks/run_benchmarks.py`), parity tests (`tests/test_rust_core_and_performance.py`), and bilingual `PERFORMANCE_ROADMAP.md` / `PERFORMANCE_ROADMAP.pl.md`.

## [8.0.2] - 2026-12-13

### Bug fixes
- **Fixed Crushed / Blank `Brush Size` SpinBox on Windows (`QSpinBox` / `QDoubleSpinBox` Cross-Platform Styling):**
  - Added unified `QSpinBox` and `QDoubleSpinBox` `::up-button`, `::down-button`, `::up-arrow`, and `::down-arrow` QSS rules in `ThemeManager` so Windows 11 (`QWindows11Style`) renders crisp stacked vertical step buttons with high-contrast arrows instead of blank side-by-side beveled boxes that consumed ~40 px of width.
  - Replaced the hardcoded `setFixedWidth(44)` on `BrushOptionsBar.spin_size` (and fixed widths on spinboxes in `PathGeneratorDialog` and `TileRandomizerDialog`) with font-metric- and DPI-aware `setMinimumWidth()` / `setMinimumHeight()` sizing that scales cleanly across 100%–200% DPI and all font sizes without ever clipping the value.

## [8.0.1] - 2026-12-13

### Bug fixes
- **Hardened Windows Multi-Monitor Window, Dock & Modal Dialog Visibility Guards:**
  - Added `DockManager.ensure_main_window_visible()` on startup, profile reload, and screen topology changes so `MainWindow` can never restore off-screen after a secondary monitor is disconnected or DPI changes.
  - Added a lightweight `QDialog` `Show` visibility guard (`DockManager.ensure_dialog_visible()`) preventing any modal or non-modal dialog (including dialogs opened from floating panels or restored from stale geometry) from appearing invisible off-screen and blocking the application.
  - Handled `Show`, `Hide`, and `Close` on floating `QDockWidget`s and `WindowStateChange` on `MainWindow` so re-opened floating panels are always clamped onto an active monitor (with 32 px top title-bar clearance for Win32 frames), un-minimized on taskbar restore, and never leave stale mouse/keyboard grabs behind when hidden or closed.
  - Extended `Export Diagnostics` (`multi_monitor_workspace_diagnostics`) with `os_platform`, `input_state` (mouse/keyboard grabbers, active modal/popup widgets), `open_dialogs`, `safety_interventions`, and per-dock `minimized`/`window_modality`/`frame_geometry`/`reachable` telemetry.

## [8.0.0] - 2026-12-13

### Major New Features
- **Integrated Pixel Art Editor & Non-Destructive Map Pixel Editing:**
  - Added a unified pixel editor (`PixelEditorEngine` + `PixelEditorDialog`) with two modes sharing one toolset:
    - **Edit Map Pixels** (`Map Selection → Edit Pixels...` / `Tools → Pixel Editor...`): edit individual pixels across single or multi-tile map selections (rectangular or irregular) on any unlocked layer while viewing the live multi-layer composition (with layer switching, temporary preview visibility, isolate mode, and reference-layer dimming).
    - **Edit Source Tiles** (`Tileset Preview → Edit Selected Tiles... / Edit Entire Tileset...`, `Tileset Library → Edit Tileset...`): edit source tileset PNGs directly (with explicit overwrite confirmation) or save modified graphics as new tilesets directly into `Tileset Library`.
  - **Non-Destructive Per-Tile Pixel Storage (`MapItem.pixel_edits`):** Stores compact per-instance alpha masks (`mask_png`) and RGBA overrides (`paint_png`) only on modified `MapItem`s — never mutating source tilesets or other instances of the same tile, with zero overhead for unmodified tiles and full backward compatibility with older `.tmmap` projects.
  - **Full Pixel Toolset & Exact Shared-Footprint Preview:** Pixel Pencil, Pixel Eraser (1–32 px, square/circle, gap-free Bresenham strokes, alpha-erasing to reveal lower layers), Restore Original Pixels, Eyedropper (active layer or composited), Flood Fill (with tolerance & selection clipping), Rectangular & Lasso Selection, Move/Copy/Cut/Paste/Delete Selection, Pixel Line, Pan, Flip H/V, Rotate 90°, Dual Pixel & Tile Grids, 1:1 Live Preview, and stroke-level Undo/Redo (committed as a single atomic `TileBatchCommand` in main project history).
  - **Full Pipeline Integration:** `RenderEngine` composites `pixel_edits` with pixmap caching across MapCanvas, Minimap, Export PNG, and `Export Selected Tiles` (both Selected Layer & All Visible Layers). `TiledTMX.export_project()` automatically generates an auxiliary `<map>_pixel_edits.png` tileset for Tiled compatibility when modified tiles are present.

## [7.2.0] - 2026-12-13

### New Features
- **Export Selected Map Tiles with Layer Compositing (`Export Selected Tiles...`):** Added `Export Selected Tiles...` to the map selection right-click context menu (enabled whenever a valid rectangular, irregular, inverted, layer-contents, or full-map selection exists). Each selected map cell is exported as its own lossless PNG file (to a folder or atomic ZIP archive) using the shared `tileset_exporter.py` PNG/ZIP infrastructure and `RenderEngine` single-tile clipping (zero full-map rendering, zero UI/grid/selection bleed, zero project mutation).
  - **Selected Layer mode:** Choose any layer (defaults to the active layer) to export graphics solely from that layer.
  - **All Visible Layers mode:** Composites all visible layers in true rendering order with opacity, alpha transparency, tile rotations/flips, Paths autotiles, stamps, multi-tileset items, and current animation frames into 1 PNG per selected tile (e.g. a 2×2 selection across 5 layers produces 4 combined PNGs).
  - Includes customizable filename prefix (`tile_001.png`, ...), empty-tile skipping toggle, tile count & dimensions summary, overwrite confirmation, and cancellable progress dialog for large selections.

## [7.1.3] - 2026-12-13

### Improvements & Bug fixes
- **Opt-In Linux XWayland (`xcb`) Multi-Monitor Compatibility Mode:** Added an optional, off-by-default switch in `Preferences → Appearance → Linux Multi-Monitor Compatibility` (`workspace/linux_prefer_xwayland`) for Wayland desktops (e.g. Garuda Linux KDE Plasma / KWin) where standard Wayland `xdg-shell` forbids apps from restoring floating panel coordinates across monitors. When explicitly enabled by the user (and `QT_QPA_PLATFORM` is not overridden), TileSet Map Maker launches on XWayland (`xcb`) so all detached panels restore pixel-exact across all monitors.
- **Extended `Export Diagnostics` with `Multi-Monitor Workspace Diagnostics`:** Added Qt/PyQt/KDE Plasma/KWin versions, pre-close `last_shutdown_workspace_snapshot` persistence, startup `restore_sequence`, and per-dock `monitor_mismatch` flags so before-and-after restart states can be compared directly.

## [7.1.2] - 2026-12-13

### Bug fixes
- **Added Dynamic Eraser Footprint Preview on Map Canvas:** `EraserTool` now exposes a shared footprint calculation (`compute_footprint_cells()` / `get_footprint_cells()`) used identically by both actual erasing and `MapCanvas` hover rendering, guaranteeing zero-offset accuracy across all eraser sizes (1×1, even, odd, up to 10×10), map edges, zoom levels, layer offsets, and right-click erasing. The live overlay renders a soft semi-transparent red fill, optional inner cell dividers for multi-tile erasers, and a high-contrast dual border readable on both light and dark surfaces even when the map grid is hidden, clearing immediately on cursor leave.

## [7.1.1] - 2026-12-13

### Improvements & Bug fixes
- **Unified Icon System & Zero Missing SVGs:** Audited all 71 `IconFactory` keys across menus, toolbars, docks, and dialogs; added 10 matching Tabler-style 24×24 outline SVG icons (`panels`, `dock-all`, `bring-back`, `workspace`, `layout-reset`, `zoom-reset`, `import`, `move`, `play`, `terrain`) and mapped `center` → `target` so every action renders a crisp, consistent vector icon.
- **Fixed `Tileset Preview` Checkmark in `View → Dockable Panels`:** Decoupled the optional toolbar toggle action (`act_palette`) from `tileset_preview_dock.toggleViewAction()` so all 9 dockable panel entries in `View → Dockable Panels` display uniform native visibility checkmarks without an icon replacing the checkmark, while keeping toolbar and menu states bidirectionally synchronized.
- **Disambiguated View / Layout / Workspace Menu Icons:** Assigned distinct, purpose-matched icons to `Layout` (`layout`), `Dockable Panels` (`panels`), `Workspace` (`workspace`), `Restore Default Layout` (`layout-reset`), `Dock All Panels` (`dock-all`), `Bring All Panels Back` (`bring-back`), `Customize Toolbar` (`adjustments`), `Zoom 100%` (`zoom-reset`), and `Minimalist` preset (`map`), and fixed `History` initial-state and Path Generator `Zoom 100%` icons.
- **Extended `Export Diagnostics` with Multi-Monitor & Restoration Telemetry:** `DiagnosticService.build_report()` now includes a `workspace_and_monitors` section with Qt platform backend, session/desktop environment, detected monitors (descriptors + DPI), restoration sequence trace, and per-dock saved/target/actual monitor & geometry data (including Wayland `xdg-shell` positioning restriction reporting).

## [7.1.0] - 2026-12-13

### New Features & Improvements
- **Multi-Monitor Workspace & Floating Panel Persistence:** `DockManager` now records stable hardware monitor fingerprints (`name`, `manufacturer`, `model`, `serial_number`, `geometry`, `available_geometry`, `dpi`, `dpr`), relative-to-monitor positions (`relative_pos`), normal geometry, maximized state, visibility, and tab group / active tab membership for both `MainWindow` and all floating `QDockWidget`s. Panels restore onto their matched physical monitor even when the OS reorders displays, preserve their preferred monitor while a display is temporarily disconnected, and automatically clamp onto available screens so no panel is ever lost off-screen.
- **Interface Profiles Multi-Monitor Support:** `InterfaceProfileService` (`Save Interface Profile` / `Load Interface Profile`) now stores and restores multi-monitor `dock_metadata` and `main_window_metadata` while maintaining full backward compatibility with older saved profiles.
- **Consistent Panel Naming & Cleaner View Menu:** Replaced legacy `Palette` / `Paleta` user-facing labels with `Tileset Preview` / `Podgląd tilesetu` across menus, tooltips, toolbar customizer, command search, and dialogs without breaking internal IDs or saved layouts. Removed the duplicated direct panel toggle list from the `View` menu so all 9 dockable panels are managed cleanly in `View → Dockable Panels`.
- **Clarified Panel Recovery Actions:** `Bring All Panels Back` now moves all floating panels onto the main monitor while keeping them floating, `Dock All Panels` re-docks all floating panels into the main window, `Restore Default Layout` resets to the single-window standard workspace, and `Restore Default Toolbar Layout` resets only the toolbar without moving panels.

### Bug fixes
- **Fixed Multi-Monitor Input Lockup on Qt6 Wayland (`QDockWidget` Stale Mouse Grab):** Fixed a critical P0 bug on Qt 6.12 + `qtwayland` where dragging any `QDockWidget` onto another monitor left Qt's internal `QWidget.mouseGrabber()` permanently stuck on the floating dock even after `MouseButtonRelease`, hijacking every click in `MainWindow` until re-docked. `DockManager` now releases the stale widget-level grab strictly on `MouseButtonRelease`, `NonClientAreaMouseButtonRelease`, `WindowDeactivate`, and idle `GrabMouse` events (no polling timers).
- **Opt-In Dock Diagnostics (`--dock-debug`):** Added an opt-in diagnostic logger (`--dock-debug` / `TMM_DOCK_DEBUG=1`) writing GUI heartbeat, grabber, focus, and mouse/screen events to `~/.tileset_map_maker_dock_diag.log` with zero overhead during normal usage.

## [7.0.5] - 2026-12-13

### Bug fixes
- **Fixed Floating Panels Blocking Main Window Interaction (Wayland / X11 / Windows):** Removed `DockManager`'s `dock.setWindowFlags(Qt.WindowType.Window | ...)` override on floating `QDockWidget`s, which produced invalid `Window | FramelessWindowHint | WindowMinMaxButtonsHint` (`51201`) flags and destroyed native `xdg_toplevel`/OS window handles during Wayland `startSystemMove()` (blocking clicks across the entire application until re-docked). Floating panels now use Qt6's native non-modal `QDockWidget` window management (`NonModal`, `WA_DeleteOnClose=False`, `WA_QuitOnClose=False`) while preserving full multi-monitor geometry tracking, recovery, and workspace persistence.

## [7.0.4] - 2026-12-13

### Bug fixes
- **Fixed Application Freezing / Input Lockup When Dragging Panels Across Monitors:** Deferred `DockManager`'s floating-window `setWindowFlags()` upgrade and visibility clamping until active dock drags finish (`QApplication.mouseButtons() == NoButton` and `QWidget.mouseGrabber() is None`) instead of recreating native OS window handles synchronously inside `topLevelChanged(True)` or `WinIdChange`. Dragging `Tileset Preview` or any other dockable panel onto a secondary monitor (including mixed-DPI setups on Windows, X11, and Wayland) now keeps both the main editor and floating panels fully responsive to clicks, painting, resizing, and re-docking.

## [7.0.3] - 2026-12-13

### Improvements
- Made docked library controls responsive: action buttons and filters wrap at narrow widths, search fields use available space, and tileset/path/stamp lists no longer force horizontal scrolling. Applied the same layout behavior to Layers and kept the Tileset Preview's graphic scrolling intact.

## [7.0.2] - 2026-12-13

### Bug fixes
- Fixed Paths painting the wrong preset when multiple paths share a tileset and terrain type. Brush and neighbor updates now preserve each tile's explicit preset identity, preventing independent paths from being mixed; identity is retained through erase, undo/redo, and project reload.

## [7.0.1] - 2026-12-13

### Bug fixes
- Fixed Paths Generator source switching: detected groups resolve by tileset-scoped identity and source coordinates, stale variants outside the selected material are discarded, and outdated analysis results are rejected so another material's pixels are not painted.
- Fixed packaged application startup by importing the `Any` type used by a `MainWindow` method annotation.

## [7.0.0] - 2026-12-13

### What's new
- Paths generation now routes by independently measured image structure rather than required material categories; analysis reports layout, variant coverage, texture direction, and source strategy.
- Added a shared tile animation system for Paths, RPG Maker-style autotiles, ordinary tiles, stamps, sandbox previews, project persistence, TMX/Tiled import/export, and GIF/APNG export.
- Paths Generator now selects synthesis from measured texture and contour properties. Prebuilt Tiles preserves original graphics and reports missing masks. Existing presets retain their generation mode.
- **Complete Studio Redesign of Paths Generator UI:** Rebuilt `PathGeneratorDialog` into a clean, theme-native three-zone studio workspace (`Left`: searchable tileset selector, prominent tileset sheet preview with unified zoom/grid bar, promoted `Auto-Analyze Sheet` + `Analyze Selection` row, contextual core generation settings, and collapsible `Advanced Settings`; `Right`: hero `AutoTileSandboxWidget` upgraded with zoom, pan, fit, center, grid toggle, sharp pixel-art aspect-ratio scaling, and custom geometric vector pattern icons without emoji, plus compact `Analysis Results` and a redesigned visual `Variants & Exceptions` studio with graphical 3×3 mask shapes, tile thumbnails, and status filter pills; `Bottom`: pinned action bar with quick preset loader, Path Name, `Cancel`, `Save Path`, and accent-highlighted `Save & Paint`).
- **Independent Dockable Paths Library Panel:** Extracted **Paths** out of `Tileset Preview` (removing the cramped horizontal strip and freeing space for the tileset canvas) into a dedicated dockable **Paths** panel (`tileset_map_maker/ui/paths_panel.py`, tabbed alongside `Tileset Library` and `Stamps` by default, floatable onto secondary monitors via `DockManager`) with composite path-connection thumbnails, **List View** and **Grid View** (with adjustable thumbnail size), search, filtering (All, Current Tileset, Favorites, Tile Size, Material Type), sorting (Name, Created, Last Used, Tile Size, Source Tileset, Material Type), persistent folder organization, context menu (Activate, Edit, Rename, Duplicate, Favorites, Move to Folder, Show Source Tileset, safe Delete), and preservation of active path when switching tilesets.
- **Prebuilt Tile Analysis Mode & 1-Click 47-Blob PNG Batch Creation:** Added the **Prebuilt Tile Analysis** strategy (`tileset_map_maker/core/paths/prebuilt_analyzer.py`) for PNG tilesets of any square or rectangular tile size: deterministic 47/47-mask recognition for standard `12×4` / `24×8` 47-blob blocks and `4×4` hole sub-blocks, multi-band edge compatibility with pixel-art color tolerance for custom `W×H` selections, automatic connected-component material grouping, deterministic weighted randomization, variant locking (`Lock`), **Re-analyze Missing**, and a 1-click **Batch-Create Paths from PNG Tileset** button in `PathsPanel`.
- **Intelligent Paths Material Classification & W×H Synthesis:** Added local, deterministic material analysis (`tileset_map_maker/core/paths/material_classifier.py`) supporting **Organic**, **Directional Surface** (wooden planks, parquet, bridges, bricks), **Structured Surface**, **Fence & Linear Structure** (upright posts/rails with hollow interiors), and **Complex Autotile** with internal-hole inner-corner extraction for arbitrary `W×H` selections (`4×4`, `4×6`, `6×4`, `8×8`, etc.) across all square and rectangular tile sizes.
- **Paths Generator Material Controls & Diagnostic Presets:** Added Material Type selector, live Detected Material badge, Texture Direction selector (`Automatic`, `Horizontal`, `Vertical`, `Preserve source orientation`, `Follow path direction`), opt-in **Use adjacent tiles** toggle, contextual disabling of `Edge style` for fences/directional/multi-tile sheets, and `Lines` + `Hole` preview presets in `PathGeneratorDialog`.

### Improvements
- **Multi-Monitor Docking & Floating Panels (`DockManager`):** Added a unified `DockManager` covering all 8 dockable panels (`Tools`, `Tileset Preview`, `Tileset Library`, `Stamps`, `Layers`, `Properties`, `History`, `Minimap`) with full multi-monitor support (negative coordinates, vertical displays, mixed DPI, dynamic monitor connect/disconnect), floating metadata persistence alongside saved layouts, crisp DPI repainting in `TilesetCanvas`, and two new **View** actions: **Bring All Panels Back** and **Dock All Panels**.

### Bug fixes
- **Eliminated Blue/Purple Vertical Stripe Artifacts on 48×48 & W×H Transparent Materials:** Fixed uninitialized `QImage` buffer allocations in `rpg_autotile.py` (`representative`, `region`, `fill`, `out`, and inner-corner buffers) that leaked raw heap memory through transparent/semi-transparent pixels on fences, foliage, and stone walls; bumped `RPGAutotile.ATLAS_SCHEMA_VERSION` to `3` to invalidate stale atlases.
- **Fixed Directional Plank Rotation Distortion on 4×4 Selections:** Stopped `custom_region` from discarding interior/edge tiles into a 2×2 patch, preserving vertical/horizontal plank orientation, width, and phase across the entire generated path.
- **Floating Panels Disappearing on Undock / Multi-Monitor Move:** Upgraded floating `QDockWidget` windows from fragile `Qt.WindowType.Tool` popups (which Linux WMs/Wayland/multi-monitor setups frequently hide or lose on focus change) into full independent application windows (`Qt.WindowType.Window`, `WA_DeleteOnClose=False`), deferred `setWindowFlags()` and visibility clamping until active dock drags finish (`QApplication.mouseButtons() == NoButton` & `QWidget.mouseGrabber() is None`) so dragging panels like `Tileset Preview` across monitors never destroys native window handles mid-drag or freezes input, guarded `DragSafetyManager` against cancelling interactions when switching focus between `MainWindow` and floating panels, and added `Stamps` to the status-bar quick-restore strip.
- **Restore Default Toolbar & Dock State Persistence:** Fixed excessive 64px minimum width gaps on narrow single-button toolbar categories in `FlowLayout`, unified first-launch and `Restore Default Toolbar` (including `ToolbarCustomizerDialog` and `reset_visibility_to_default`) onto a single canonical default definition without touching dock layouts, bumped `LAYOUT_VERSION` to `5` with safe migration, ensured `DockManager.apply_metadata` honors both docked (`floating=False`) and floating (`floating=True`) states so panels never unexpectedly detach on startup, and isolated test `QSettings` from user configuration.
- **Paths Generator Zoom Buttons, Windows Maximize & Bilingual Status:** Replaced clipped text zoom buttons (`−`, `1:1`, `+`) and emoji trash button under Tileset Preview with crisp `IconFactory` vector icon buttons (`zoom-out`, `fit`, `zoom-in`, `trash`), enabled `WindowMaximizeButtonHint`/`WindowMinimizeButtonHint` and size grips across `PathGeneratorDialog` and other large dialogs via shared `configure_resizable_dialog` (with persisted geometry, maximized state, splitter sizes, and responsive sandbox scaling), and localized remaining hardcoded Polish analysis status strings to EN/PL.
- **Tileset Library Search Fix:** Fixed a stale empty search index after `ConfigManager.restore_tileset_library()` prevented searching restored tilesets by filename, indexed original filenames (with and without extension), display names, and nested folder paths with case-insensitive multi-token matching (including Polish characters, underscores, hyphens, and digits), added live result counts, an empty-results state with quick clear, and preserved exact pre-search folder expand/collapse state across List, Compact, and Grid views.
- **Paths Generator 12×4 & Custom Prebuilt Autotile Detection Fix:** Replaced the sparse 9-point cell emptiness check in `detect_tilesetter_12x4_layout` with full-cell opacity scanning so hollow stone walls, thin fences, and sparse corner tiles are detected 32/32 reliably, fixed `detect_tilesetter_blocks_in_sheet` scan priority (`12×4` before `24×8`), separated structural autotile organization detection (`detect_prebuilt_layout_organization` covering `12×4`, `24×8`, `4×12`, `4×4` hole blocks, and content-driven `W×H` grids) from material texture classification, prioritized prebuilt original tiles over synthetic generation in `Automatic` mode, and displayed the detected layout alongside the material type in the live badge.
- **Auto-Analyze Sheet Staged Material Separation & Variant Validation:** Rebuilt `Auto-Analyze Sheet` around a staged, off-UI-thread `detect_sheet_material_groups()` pipeline with `24×8` separator-row/cross-material coherence guards (preventing unrelated materials such as stone pavement and flowers from ever being mixed into one 47-blob), added interactive dashed group overlays and clickable `#1..#N` badges on the tileset preview (with thumbnails, layout, material, confidence %, and missing counts in the selector without overwriting the user's current selection), added material-cluster isolation and low-compatibility candidate rejection in `analyze_prebuilt_region()`, and added amber source-tile highlighting + `[LOW?]` confidence tags when inspecting variants.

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
- **Complete Studio Redesign of Paths Generator UI:** Rebuilt `PathGeneratorDialog` into a clean, theme-native three-zone studio workspace (`Left`: searchable tileset selector, prominent tileset sheet preview with unified zoom/grid bar, promoted `Auto-Analyze Sheet` + `Analyze Selection` row, contextual core generation settings, and collapsible `Advanced Settings`; `Right`: hero `AutoTileSandboxWidget` upgraded with zoom, pan, fit, center, grid toggle, sharp pixel-art aspect-ratio scaling, and custom geometric vector pattern icons without emoji, plus compact `Analysis Results` and a redesigned visual `Variants & Exceptions` studio with graphical 3×3 mask shapes, tile thumbnails, and status filter pills; `Bottom`: pinned action bar with quick preset loader, Path Name, `Cancel`, `Save Path`, and accent-highlighted `Save & Paint`).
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
- **Complete Studio Redesign of Paths Generator UI:** Rebuilt `PathGeneratorDialog` into a clean, theme-native three-zone studio workspace (`Left`: searchable tileset selector, prominent tileset sheet preview with unified zoom/grid bar, promoted `Auto-Analyze Sheet` + `Analyze Selection` row, contextual core generation settings, and collapsible `Advanced Settings`; `Right`: hero `AutoTileSandboxWidget` upgraded with zoom, pan, fit, center, grid toggle, sharp pixel-art aspect-ratio scaling, and custom geometric vector pattern icons without emoji, plus compact `Analysis Results` and a redesigned visual `Variants & Exceptions` studio with graphical 3×3 mask shapes, tile thumbnails, and status filter pills; `Bottom`: pinned action bar with quick preset loader, Path Name, `Cancel`, `Save Path`, and accent-highlighted `Save & Paint`).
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
- **Complete Studio Redesign of Paths Generator UI:** Rebuilt `PathGeneratorDialog` into a clean, theme-native three-zone studio workspace (`Left`: searchable tileset selector, prominent tileset sheet preview with unified zoom/grid bar, promoted `Auto-Analyze Sheet` + `Analyze Selection` row, contextual core generation settings, and collapsible `Advanced Settings`; `Right`: hero `AutoTileSandboxWidget` upgraded with zoom, pan, fit, center, grid toggle, sharp pixel-art aspect-ratio scaling, and custom geometric vector pattern icons without emoji, plus compact `Analysis Results` and a redesigned visual `Variants & Exceptions` studio with graphical 3×3 mask shapes, tile thumbnails, and status filter pills; `Bottom`: pinned action bar with quick preset loader, Path Name, `Cancel`, `Save Path`, and accent-highlighted `Save & Paint`).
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
- **Complete Studio Redesign of Paths Generator UI:** Rebuilt `PathGeneratorDialog` into a clean, theme-native three-zone studio workspace (`Left`: searchable tileset selector, prominent tileset sheet preview with unified zoom/grid bar, promoted `Auto-Analyze Sheet` + `Analyze Selection` row, contextual core generation settings, and collapsible `Advanced Settings`; `Right`: hero `AutoTileSandboxWidget` upgraded with zoom, pan, fit, center, grid toggle, sharp pixel-art aspect-ratio scaling, and custom geometric vector pattern icons without emoji, plus compact `Analysis Results` and a redesigned visual `Variants & Exceptions` studio with graphical 3×3 mask shapes, tile thumbnails, and status filter pills; `Bottom`: pinned action bar with quick preset loader, Path Name, `Cancel`, `Save Path`, and accent-highlighted `Save & Paint`).
- Comprehensive codebase cleanup removing dead legacy code, unused imports, and 6,445 unused SVG icon assets.
- GPL-2.0-or-later compliance packaging, `THIRD_PARTY_NOTICES.md`, `AUTHORS.md`, and automated license/SBOM verification (`scripts/check_licenses.py`).

### Improvements
- Improved Paths Generator, TMX/TSX import/export compatibility, and Linux AppImage packaging.

### Bug fixes
- Stabilized dock drag-and-drop safety and session recovery.
