# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Regression tests for:
1. Global QSpinBox / QDoubleSpinBox vector-rendered PNG arrow icons in ThemeManager.
2. PathGeneratorDialog responsiveness, placeholder formatting, contrast, and animation folding.
3. PathGeneratorDialog selection synchronization and universal synthesis quality.
"""

from __future__ import annotations

import os
import re
import tempfile
import unittest

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication, QComboBox, QDoubleSpinBox, QSpinBox

from tileset_map_maker.core.asset_manager import AssetManager, AssetType, TilesetConfig
from tileset_map_maker.core.autotile_engine import AutoTileEngine
from tileset_map_maker.core.localization import get_localization
from tileset_map_maker.core.rpg_autotile import synthesize_from_tileset_context
from tileset_map_maker.ui.dialogs.path_generator_dialog import PathGeneratorDialog
from tileset_map_maker.ui.theme_manager import BUILTIN_THEMES, build_qss


def _ensure_app() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_distinct_tileset_png(path: str, tw: int = 32, th: int = 32, cols: int = 6, rows: int = 4) -> None:
    """Create a PNG tileset where distinct regions have distinct solid/patterned colors."""
    img = QImage(cols * tw, rows * th, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    # Tile (0, 0): red stone
    p.fillRect(0, 0, tw, th, QColor("#b91c1c"))
    # Tile (1, 0): blue water
    p.fillRect(tw, 0, tw, th, QColor("#1d4ed8"))
    # 2x2 directional roof at (2, 0)
    for ry in range(2 * th):
        shade = 160 if (ry // 6) % 2 == 0 else 110
        p.fillRect(2 * tw, ry, 2 * tw, 1, QColor(shade, 75, 45))
    # 3x3 hollow frame (transparent center) at (0, 1)
    for r in range(3):
        for c in range(3):
            if r == 1 and c == 1:
                continue
            p.fillRect(c * tw, (1 + r) * th, tw, th, QColor("#64748b"))
    p.end()
    img.save(path, "PNG")


class TestSpinboxArrowsAndPathsUI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = _ensure_app()
        cls._orig_lang = get_localization().get_language()

    @classmethod
    def tearDownClass(cls) -> None:
        get_localization().set_language(cls._orig_lang, persist=False)

    def test_01_spinbox_arrows_use_rendered_png_not_css_border_hack(self) -> None:
        url_re = re.compile(r'image:\s*url\("([^"]+)"\)')
        for theme in BUILTIN_THEMES:
            qss = build_qss(theme, 10)
            self.assertNotIn("border-left: 4px solid transparent;", qss)
            spin_block = qss[qss.index("QSpinBox::up-arrow"):qss.index("QComboBox QAbstractItemView")]
            self.assertNotIn("width: 0px;", spin_block)

            urls = url_re.findall(qss)
            self.assertGreaterEqual(len(urls), 4, f"Expected up/down arrow URLs for theme {theme.id}")
            for u in urls:
                self.assertTrue(os.path.isfile(u), f"Missing generated spinbox arrow icon: {u}")
                img = QImage(u)
                self.assertFalse(img.isNull())
                self.assertEqual(img.width(), 24)
                self.assertEqual(img.height(), 24)
                # Ensure actual non-transparent pixels exist (drawn triangle)
                opaque_px = sum(
                    1
                    for y in range(24)
                    for x in range(24)
                    if (img.pixel(x, y) >> 24) > 128
                )
                self.assertGreater(opaque_px, 40)

        # Verify widgets accept the generated stylesheet without error
        spin = QSpinBox()
        dspin = QDoubleSpinBox()
        qss = build_qss(BUILTIN_THEMES[0], 10)
        spin.setStyleSheet(qss)
        dspin.setStyleSheet(qss)
        spin.deleteLater()
        dspin.deleteLater()

    def test_02_paths_dialog_placeholders_responsiveness_and_contrast(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            png_path = os.path.join(tmpdir, "sheet.png")
            _make_distinct_tileset_png(png_path, tw=32, th=32, cols=6, rows=4)

            am = AssetManager()
            asset, _is_dup, err = am.import_single_file(
                png_path,
                force_asset_type=AssetType.TILESET,
                default_tileset_config=TilesetConfig(tile_width=32, tile_height=32),
            )
            self.assertFalse(err)
            self.assertIsNotNone(asset)

            engine = AutoTileEngine(am)
            for lang in ("en", "pl"):
                get_localization().set_language(lang, persist=False)
                dlg = PathGeneratorDialog(engine, am)
                try:
                    info_text = dlg.lbl_tileset_info.text()
                    for placeholder in ("{w}", "{h}", "{tw}", "{th}", "{cols}", "{rows}", "{count}"):
                        self.assertNotIn(placeholder, info_text, f"Unformatted placeholder {placeholder} in {lang}: {info_text}")
                    self.assertIn("192", info_text)
                    self.assertIn("128", info_text)
                    self.assertIn("32", info_text)
                    self.assertIn("24", info_text)

                    # Responsiveness & anti-clipping checks
                    self.assertTrue(dlg.lbl_tileset_info.wordWrap())
                    self.assertTrue(dlg.lbl_tile_coords.wordWrap())
                    self.assertGreaterEqual(dlg._left_scroll.minimumWidth(), 380)
                    self.assertFalse(dlg._main_splitter.isCollapsible(0))
                    self.assertFalse(dlg._main_splitter.isCollapsible(1))

                    for cmb in (
                        dlg.cmb_tileset,
                        dlg.cmb_mode,
                        dlg.cmb_orientation,
                        dlg.cmb_rim_balance,
                        dlg.cmb_style,
                    ):
                        self.assertEqual(
                            cmb.sizeAdjustPolicy(),
                            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon,
                        )

                    # Animation sub-controls hidden when disabled, visible when enabled
                    self.assertFalse(dlg.chk_animation.isChecked())
                    self.assertTrue(dlg._anim_details_widget.isHidden())
                    dlg.chk_animation.setChecked(True)
                    self.assertFalse(dlg._anim_details_widget.isHidden())

                    # Contrast: detectedBadge uses readable text_primary + accent left border
                    self.assertIn("border-left: 3px solid ", dlg.styleSheet())
                    self.assertTrue(hasattr(dlg, "_semantic_ok_color"))
                    self.assertTrue(hasattr(dlg, "_semantic_warn_color"))
                finally:
                    dlg.close()
                    dlg.deleteLater()

    def test_03_paths_dialog_selection_sync_and_no_stale_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            png_path = os.path.join(tmpdir, "sheet.png")
            _make_distinct_tileset_png(png_path, tw=32, th=32, cols=6, rows=4)

            am = AssetManager()
            asset, _is_dup, err = am.import_single_file(
                png_path,
                force_asset_type=AssetType.TILESET,
                default_tileset_config=TilesetConfig(tile_width=32, tile_height=32),
            )
            self.assertFalse(err)
            engine = AutoTileEngine(am)
            get_localization().set_language("en", persist=False)
            dlg = PathGeneratorDialog(engine, am)
            try:
                # Select red tile (0, 0)
                dlg._on_tile_clicked(0, 0)
                self.assertIsNotNone(dlg.current_autotile)
                img_red = dlg.current_autotile.load_source_image()
                self.assertIsNotNone(img_red)
                c_red = img_red.pixelColor(img_red.width() // 2, img_red.height() // 2)
                self.assertGreater(c_red.red(), c_red.blue() + 40)

                # Switch to blue tile (1, 0) — must immediately update without stale red pixels
                dlg._on_tile_clicked(1, 0)
                self.assertIsNotNone(dlg.current_autotile)
                img_blue = dlg.current_autotile.load_source_image()
                self.assertIsNotNone(img_blue)
                c_blue = img_blue.pixelColor(img_blue.width() // 2, img_blue.height() // 2)
                self.assertGreater(c_blue.blue(), c_blue.red() + 40)

                # Select 2x2 directional roof at (2, 0)
                dlg._on_region_selected(2, 0, 2, 2)
                self.assertEqual((dlg.selected_col, dlg.selected_row, dlg.selected_w_tiles, dlg.selected_h_tiles), (2, 0, 2, 2))
                self.assertIsNotNone(dlg.current_autotile)

                # Select 3x3 hollow frame at (0, 1)
                dlg._on_region_selected(0, 1, 3, 3)
                self.assertEqual((dlg.selected_col, dlg.selected_row, dlg.selected_w_tiles, dlg.selected_h_tiles), (0, 1, 3, 3))
                self.assertIsNotNone(dlg.current_autotile)
            finally:
                dlg.close()
                dlg.deleteLater()

    def test_04_rectangular_32x48_automatic_synthesis(self) -> None:
        sheet = QImage(32 * 4, 48 * 3, QImage.Format.Format_ARGB32)
        sheet.fill(QColor("#8b5a2b"))
        src, fmt, _desc = synthesize_from_tileset_context(
            sheet, 0, 0, tile_size=32, tile_height=48, mode="automatic", w_tiles=2, h_tiles=2
        )
        self.assertFalse(src.isNull())
        self.assertEqual(src.width(), 64)
        self.assertEqual(src.height(), 144)


if __name__ == "__main__":
    unittest.main()
