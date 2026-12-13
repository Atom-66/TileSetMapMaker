# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""
Focused verification tests for Prebuilt Tile Analysis on standard PNG tilesets
across all tile sizes (16x16, 24x24, 32x32, 48x48, 64x64, 32x48), confirming:
  - .tset files are NOT imported by AssetManager
  - 12x4 (47-blob) PNG layouts resolve all 47/47 canonical masks using original tiles
  - 4x4 hole sub-blocks (cols 8..11) resolve 15/15 original variants + clean fallback
  - Variant locking, re-analyze missing, preset serialization & batch PNG creation work
"""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.autotile_engine import AutoTileEngine
from tileset_map_maker.core.paths.models import CustomPathVariant
from tileset_map_maker.core.paths.prebuilt_analyzer import (
    TILESETTER_12X4_GRID,
    analyze_prebuilt_region,
    detect_tilesetter_12x4_layout,
    detect_tilesetter_blocks_in_sheet,
)
from tileset_map_maker.core.rpg_autotile import RPGAutotile, synthesize_from_tileset_context
from tileset_map_maker.models.asset import TilesetConfig
from tileset_map_maker.ui.dialogs.path_generator_dialog import PathGeneratorDialog
from tileset_map_maker.ui.paths_panel import PathsPanel


def _ensure_qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    return app


def _make_12x4_blob_png(path: str, tw: int, th: int) -> QImage:
    """Creates a synthetic 12x4 (47-blob) PNG tileset with empty hole at (10, 1)."""
    img = QImage(12 * tw, 4 * th, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    for r in range(4):
        for c in range(12):
            if (c, r) == (10, 1):
                continue
            col = QColor(40 + c * 15, 130 + r * 20, 90, 255)
            for y in range(th):
                for x in range(tw):
                    img.setPixelColor(c * tw + x, r * th + y, col)
    img.save(path, "PNG")
    return img


class TestPrebuiltPngPaths(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = _ensure_qapp()

    def test_01_tset_extension_is_not_supported(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            fake_tset = os.path.join(tmpdir, "sample.tset")
            with open(fake_tset, "w", encoding="utf-8") as f:
                f.write("{}")
            am = AssetManager()
            asset, is_dup, err = am.import_single_file(fake_tset)
            self.assertIsNone(asset)
            self.assertFalse(is_dup)
            self.assertTrue(bool(err))

    def test_02_prebuilt_png_12x4_and_4x4_all_sizes(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            for tw, th in ((16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (32, 48)):
                with self.subTest(size=f"{tw}x{th}"):
                    png_path = os.path.join(tmpdir, f"blob_{tw}x{th}.png")
                    _make_12x4_blob_png(png_path, tw, th)
                    am = AssetManager()
                    asset, _, err = am.import_single_file(
                        png_path,
                        default_tileset_config=TilesetConfig(tile_width=tw, tile_height=th),
                    )
                    self.assertIsNotNone(asset, err)
                    sheet = am.get_image(asset.id)

                    # Full 12x4 block -> 47/47 canonical masks
                    self.assertEqual(detect_tilesetter_12x4_layout(sheet, 0, 0, 12, 4, tw, th), 1)
                    blocks = detect_tilesetter_blocks_in_sheet(sheet, tw, th)
                    self.assertEqual(len(blocks), 1)

                    res = analyze_prebuilt_region(sheet, asset.id, 0, 0, 12, 4, tw, th)
                    self.assertEqual(len(res.detected_masks), 47)
                    self.assertEqual(len(res.missing_masks), 0)

                    # Right 4x4 sub-block (cols 8..11, hole at (2, 1)) -> 15 original variants including 255
                    res_4x4 = analyze_prebuilt_region(sheet, asset.id, 8, 0, 4, 4, tw, th)
                    self.assertEqual(len(res_4x4.detected_masks), 15)
                    self.assertIn(255, res_4x4.detected_masks)

                    # Locked variant preservation
                    locked_v = CustomPathVariant(
                        mask=255, source_asset_id=asset.id, source_col=0, source_row=0,
                        priority=50, weight=2.0, locked=True, origin="manual",
                    )
                    res_locked = analyze_prebuilt_region(
                        sheet, asset.id, 0, 0, 12, 4, tw, th,
                        existing_variants=[locked_v], reanalyze_unassigned_only=True,
                    )
                    self.assertEqual(res_locked.locked_count, 1)
                    m255 = [v for v in res_locked.variants if v.mask == 255]
                    self.assertEqual(len(m255), 1)
                    self.assertTrue(m255[0].locked)

    def test_03_png_batch_import_and_dialog_sandbox_integration(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            png_path = os.path.join(tmpdir, "blob48.png")
            _make_12x4_blob_png(png_path, 48, 48)
            am = AssetManager()
            asset, _, _ = am.import_single_file(
                png_path, default_tileset_config=TilesetConfig(tile_width=48, tile_height=48)
            )
            engine = AutoTileEngine(asset_manager=am)

            # 1-click batch creation from PNG asset directly in PathsPanel
            panel = PathsPanel(engine, am)
            created = panel.import_paths_from_asset(asset, interactive=False, folder_override="TestPNG")
            self.assertEqual(len(created), 1)
            self.assertEqual(created[0].folder, "TestPNG")
            self.assertEqual(len(created[0].custom_variants), 47)

            # PathGeneratorDialog with 12x4 selection produces 47 original variants & deterministic sandbox
            dlg = PathGeneratorDialog(engine, am, initial_asset_id=asset.id)
            try:
                dlg.selected_col, dlg.selected_row = 0, 0
                dlg.selected_w_tiles, dlg.selected_h_tiles = 12, 4
                idx_prebuilt = dlg.cmb_mode.findData("prebuilt_analysis")
                dlg.cmb_mode.setCurrentIndex(idx_prebuilt)
                self.app.processEvents()
                self.assertIsNotNone(dlg.current_autotile)
                self.assertEqual(len(dlg.current_autotile.custom_variants), 47)

                cells = {(2, 2), (3, 2), (4, 2), (3, 3), (3, 1)}
                ev1 = engine.evaluate_rpg_sandbox_grid(cells, dlg.current_autotile, 11, 8, asset_manager=am)
                ev2 = engine.evaluate_rpg_sandbox_grid(cells, dlg.current_autotile, 11, 8, asset_manager=am)
                self.assertEqual(ev1, ev2)
                self.assertEqual(len(ev1), len(cells))
            finally:
                dlg.close()
                self.app.processEvents()

    def test_missing_original_is_empty_and_automatic_fallback_survives_reload(self):
        tw, th = 16, 24
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "partial.png")
            sheet = _make_12x4_blob_png(path, tw, th)
            from PyQt6.QtGui import QPainter
            painter = QPainter(sheet)
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
            painter.fillRect(tw, 0, tw, th, Qt.GlobalColor.transparent)
            painter.end()
            sheet.save(path)
            am = AssetManager()
            asset, _, _ = am.import_single_file(path, default_tileset_config=TilesetConfig(tw, th))
            dialog = PathGeneratorDialog(AutoTileEngine(asset_manager=am), am, initial_asset_id=asset.id)
            try:
                dialog._on_region_selected(0, 0, 12, 4)
                missing = TILESETTER_12X4_GRID[0][1]
                for mode in ("auto", "prebuilt_analysis"):
                    dialog.cmb_mode.setCurrentIndex(dialog.cmb_mode.findData(mode))
                    at = dialog.current_autotile
                    self.assertEqual(dialog._last_missing_masks, [missing])
                    atlas = at.atlas_pixmap.toImage()
                    x, y, _, _ = at.get_tile_slice_for_mask(missing)
                    self.assertEqual(atlas.pixelColor(x + tw // 2, y + th // 2).alpha() == 0,
                                     mode == "prebuilt_analysis")
                    restored = RPGAutotile.from_dict(at.to_dict())
                    self.assertEqual(restored.get_atlas_pixmap(am).toImage(), atlas)
                for variant in at.custom_variants:
                    rect = at.get_tile_slice_for_mask(variant.mask)
                    self.assertEqual(atlas.copy(*rect).convertToFormat(sheet.format()), sheet.copy(*variant.source_rect))
                for pattern in ("curve", "cross", "loop", "area", "lines", "hole"):
                    getattr(dialog, "_load_sample_" + pattern)()
                    self.assertTrue(dialog.sandbox.active_cells)
                    self.assertFalse(dialog.sandbox.grab().isNull())
            finally:
                dialog.close()

    def test_04_hollow_wall_12x4_4x12_and_content_driven_layouts(self) -> None:
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QPainter
        from tileset_map_maker.core.paths.prebuilt_analyzer import (
            detect_prebuilt_layout_organization,
            detect_tilesetter_4x12_layout,
        )

        # 1. Hollow stone wall 12x4 (thin outer border + transparent center (9,2) + tiny 4% corners)
        for ts in (24, 32, 48, 64):
            img = QImage(12 * ts, 4 * ts, QImage.Format.Format_ARGB32)
            img.fill(Qt.GlobalColor.transparent)
            p = QPainter(img)
            rim = max(2, ts // 8)
            for lr in range(4):
                for lc in range(12):
                    if (lc, lr) in ((10, 1), (9, 2)):
                        continue  # (10,1) hole and (9,2) hollow transparent interior
                    x0, y0 = lc * ts, lr * ts
                    if (lc, lr) in ((5, 1), (6, 1), (5, 2), (6, 2)):
                        # Tiny inner-corner pixel patch (~4% area, misses center sample points!)
                        p.fillRect(x0, y0, rim, rim, QColor(145, 140, 120))
                    else:
                        # Thin outer stone border leaving center completely transparent
                        p.fillRect(x0, y0, ts, rim, QColor(145, 140, 120))
                        p.fillRect(x0, y0 + ts - rim, ts, rim, QColor(145, 140, 120))
                        p.fillRect(x0, y0, rim, ts, QColor(145, 140, 120))
                        p.fillRect(x0 + ts - rim, y0, rim, ts, QColor(145, 140, 120))
            p.end()

            lo = detect_prebuilt_layout_organization(img, 0, 0, 12, 4, ts, ts)
            self.assertEqual(lo.layout_kind, "blob_47_12x4", f"Failed hollow 12x4 at {ts}x{ts}")
            self.assertTrue(lo.is_prebuilt)
            res = analyze_prebuilt_region(img, "hollow", 0, 0, 12, 4, ts, ts)
            self.assertEqual(res.auto_count, 47)
            self.assertEqual(len(res.missing_masks), 0)

        # 2. Transposed 4x12 47-blob layout (empty slot at (1, 10))
        img_4x12 = QImage(4 * 32, 12 * 32, QImage.Format.Format_ARGB32)
        img_4x12.fill(Qt.GlobalColor.transparent)
        p = QPainter(img_4x12)
        for lr in range(12):
            for lc in range(4):
                if (lc, lr) == (1, 10):
                    continue
                p.fillRect(lc * 32 + 2, lr * 32 + 2, 28, 28, QColor(110, 130, 115))
        p.end()
        self.assertTrue(detect_tilesetter_4x12_layout(img_4x12, 0, 0, 4, 12, 32, 32))
        lo_4x12 = detect_prebuilt_layout_organization(img_4x12, 0, 0, 4, 12, 32, 32)
        self.assertEqual(lo_4x12.layout_kind, "blob_47_4x12")
        res_4x12 = analyze_prebuilt_region(img_4x12, "t4x12", 0, 0, 4, 12, 32, 32)
        self.assertEqual(res_4x12.auto_count, 47)

        # 3. Uniform flat 4x4 seamless texture must NOT be misclassified as prebuilt_grid
        img_flat = QImage(4 * 32, 4 * 32, QImage.Format.Format_ARGB32)
        img_flat.fill(QColor(80, 140, 70))
        lo_flat = detect_prebuilt_layout_organization(img_flat, 0, 0, 4, 4, 32, 32)
        self.assertEqual(lo_flat.layout_kind, "single_or_surface")
        self.assertFalse(lo_flat.is_prebuilt)

        # 4. Content-driven 3x3 9-slice prebuilt grid MUST be detected as prebuilt_grid
        img_3x3 = QImage(3 * 32, 3 * 32, QImage.Format.Format_ARGB32)
        img_3x3.fill(Qt.GlobalColor.transparent)
        p = QPainter(img_3x3)
        # Draw a clean 9-slice with transparent outer margins on boundary tiles
        p.fillRect(8, 8, 3 * 32 - 16, 3 * 32 - 16, QColor(130, 120, 100))
        p.end()
        lo_3x3 = detect_prebuilt_layout_organization(img_3x3, 0, 0, 3, 3, 32, 32)
        self.assertEqual(lo_3x3.layout_kind, "prebuilt_grid")
        self.assertTrue(lo_3x3.is_prebuilt)

    def test_05_auto_analyze_sheet_material_separation_and_24x8_guard(self) -> None:
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QPainter
        from tileset_map_maker.core.paths.prebuilt_analyzer import (
            detect_sheet_material_groups,
            detect_tilesetter_12x4_layout,
        )

        # Build a 25x9 sheet containing 4 independent 12x4 blocks with 1-tile separators
        # (top-left: flowers/green, top-right: brown fence, bottom-left: grey stone, bottom-right: blue water)
        ts = 32
        img = QImage(25 * ts, 9 * ts, QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        p = QPainter(img)
        palette_blocks = [
            (0, 0, QColor(70, 175, 75)),    # green flowers
            (13, 0, QColor(150, 95, 50)),   # brown wood
            (0, 5, QColor(135, 138, 142)),  # grey stone
            (13, 5, QColor(45, 125, 210)),  # blue water
        ]
        for bx, by, col_c in palette_blocks:
            for lr in range(4):
                for lc in range(12):
                    if (lc, lr) == (10, 1):
                        continue
                    p.fillRect((bx + lc) * ts + 2, (by + lr) * ts + 2, ts - 4, ts - 4, col_c)
        p.end()

        # 1. A 24x8 selection spanning multiple 12x4 blocks MUST NOT be accepted as one 24x8 47-blob
        self.assertIsNone(detect_tilesetter_12x4_layout(img, 0, 0, 24, 8, ts, ts))

        # 2. Staged Auto-Analyze detects 4 separate 12x4 groups with zero mixing
        groups = detect_sheet_material_groups(img, ts, ts)
        self.assertEqual(len(groups), 4)
        self.assertTrue(all(g.w_tiles == 12 and g.h_tiles == 4 for g in groups))
        self.assertTrue(all(g.layout_kind == "blob_47_12x4" for g in groups))

        # 3. Manual 24x8 prebuilt analysis isolates a single coherent cluster and rejects foreign tiles
        res = analyze_prebuilt_region(img, "mixed24x8", 0, 0, 24, 8, ts, ts)
        self.assertGreater(res.rejected_count, 0)
        used_rows = {v.source_row for v in res.variants}
        self.assertFalse(any(r <= 3 for r in used_rows) and any(r >= 5 for r in used_rows))

        # 4. Touching materials with ZERO empty gap between them are still split into 2 groups
        img_touch = QImage(8 * ts, 3 * ts, QImage.Format.Format_ARGB32)
        img_touch.fill(Qt.GlobalColor.transparent)
        p2 = QPainter(img_touch)
        p2.fillRect(0, 0, 4 * ts, 3 * ts, QColor(200, 50, 50))       # red brick block
        p2.fillRect(4 * ts, 0, 4 * ts, 3 * ts, QColor(40, 180, 200)) # cyan water block touching directly
        p2.end()
        touch_groups = detect_sheet_material_groups(img_touch, ts, ts)
        self.assertEqual(len(touch_groups), 2)


if __name__ == "__main__":
    unittest.main()
