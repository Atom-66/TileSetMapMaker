# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Regressions for:
1. Automatic mode recognizing native RPG Maker VX/Ace 2x3 layout blocks.
2. Clean button/action labels (no Qt mnemonic underline rendered as "_").
3. Bottom action bar reserving space for the QSizeGrip so Save buttons are not clipped.
"""

import math
import os
import re
import tempfile
import unittest

from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager, AssetType, TilesetConfig
from tileset_map_maker.core.autotile_engine import AutoTileEngine
from tileset_map_maker.core.localization import (
    _get_retranslate_mapping,
    get_localization,
    TRANSLATIONS,
)
from tileset_map_maker.core.paths.prebuilt_analyzer import (
    _is_vx_ace_2x3_layout,
    detect_prebuilt_layout_organization,
)
from tileset_map_maker.core.rpg_autotile import SUBTILES_VX_ACE, synthesize_from_tileset_context
from tileset_map_maker.ui.dialogs.path_generator_dialog import PathGeneratorDialog

_APP = QApplication.instance() or QApplication([])

_TS = 32
_HALF = _TS // 2
_GRASS = QColor(118, 150, 70, 255)
_RIM = QColor(120, 85, 55, 255)
_FLOOR = QColor(52, 76, 82, 255)
_HIGHLIGHT = QColor(235, 235, 240, 255)
_RIM_LEFT, _RIM_RIGHT = 10, 11
_RIM_TOP, _RIM_BOTTOM = 13, 14


def _build_vx_2x3_sheet(block_cols: int = 4, block_rows: int = 2) -> QImage:
    """Multi-block sheet of native VX/Ace 2x3 blocks with thick rim bands."""
    sheet = QImage(block_cols * 2 * _TS, block_rows * 3 * _TS, QImage.Format.Format_ARGB32)
    sheet.fill(QColor(0, 0, 0, 0))
    for br in range(block_rows):
        for bc in range(block_cols):
            bx = bc * 2 * _TS
            by = br * 3 * _TS
            highlight = br % 2 == 0
            for quadrant in range(4):
                is_left = quadrant in (0, 2)
                is_top = quadrant in (0, 1)
                rim_x = _RIM_LEFT if is_left else _RIM_RIGHT
                rim_y = _RIM_TOP if is_top else _RIM_BOTTOM
                for state in range(5):
                    hx, hy = SUBTILES_VX_ACE[quadrant][state]
                    for ly in range(_HALF):
                        for lx in range(_HALF):
                            u = lx if is_left else _HALF - 1 - lx
                            v = ly if is_top else _HALF - 1 - ly
                            if state == 0:
                                color = _RIM if (u < rim_x or v < rim_y) else _FLOOR
                            elif state == 1:
                                color = _RIM if v < rim_y else _FLOOR
                            elif state == 2:
                                color = _RIM if u < rim_x else _FLOOR
                            elif state == 3:
                                dist = math.hypot(u, v)
                                if dist < 9:
                                    color = _GRASS
                                elif dist < 12:
                                    color = _RIM
                                else:
                                    color = _FLOOR
                            else:
                                color = _FLOOR
                            sheet.setPixelColor(
                                bx + hx * _HALF + lx, by + hy * _HALF + ly, color
                            )
            if highlight:
                hx, hy = SUBTILES_VX_ACE[0][0]
                for dy in range(2):
                    for dx in range(2):
                        sheet.setPixelColor(
                            bx + hx * _HALF + dx, by + hy * _HALF + dy, _HIGHLIGHT
                        )
            sheet.setPixelColor(bx + _TS, by + 2 * _TS, QColor(7, 19 + br * 10, 33, 255))
    return sheet


def _import_tileset(am: AssetManager, png_path: str):
    asset, _dup, err = am.import_single_file(
        png_path,
        force_asset_type=AssetType.TILESET,
        default_tileset_config=TilesetConfig(tile_width=_TS, tile_height=_TS),
    )
    if err or asset is None:
        raise AssertionError(f"Failed to import tileset {png_path}: {err}")
    return asset


class TestAutomaticNativeVX2x3AndLabels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._orig_lang = get_localization().get_language()

    @classmethod
    def tearDownClass(cls):
        get_localization().set_language(cls._orig_lang, persist=False)

    def _make_dialog(self, sheet: QImage):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = os.path.join(tmp.name, "sheet.png")
        self.assertTrue(sheet.save(path, "PNG"))
        am = AssetManager()
        asset = _import_tileset(am, path)
        engine = AutoTileEngine(am)
        dlg = PathGeneratorDialog(engine, am, initial_asset_id=asset.id)
        dlg.resize(1160, 740)
        dlg.show()
        _APP.processEvents()
        self.addCleanup(lambda: (dlg.close(), dlg.deleteLater()))
        return dlg

    def test_detector_recognizes_native_vx_2x3_blocks(self):
        sheet = _build_vx_2x3_sheet()
        for row in (0, 3):
            for col in (0, 2, 4, 6):
                with self.subTest(block=(col, row)):
                    info = detect_prebuilt_layout_organization(sheet, col, row, 2, 3, _TS, _TS)
                    self.assertEqual(info.layout_kind, "rpg_vx_2x3")
                    self.assertFalse(info.is_prebuilt)

    def test_automatic_mode_selects_rpg_maker_layout_for_native_2x3(self):
        sheet = _build_vx_2x3_sheet()
        dlg = self._make_dialog(sheet)
        get_localization().set_language("en", persist=False)
        dlg._apply_language()
        dlg._on_region_selected(0, 0, 2, 3)
        _APP.processEvents()
        self.assertEqual(dlg.cmb_mode.currentData(), "auto")
        self.assertEqual(dlg._layout_info.layout_kind, "rpg_vx_2x3")
        summary = dlg.lbl_analysis_summary.text()
        self.assertIn("Source: RPG Maker layout", summary)
        self.assertIn("2×3 RPG Maker VX", summary)
        self.assertNotIn("Texture synthesis", summary)
        self.assertLessEqual(
            dlg.lbl_analysis_summary.sizeHint().width(),
            dlg.lbl_analysis_summary.width(),
            "Native VX summary must fit inside the analysis badge without clipping",
        )
        self.assertIsNotNone(dlg.current_autotile)
        self.assertEqual(dlg.current_autotile.generation_mode, "automatic")
        src = dlg.current_autotile.load_source_image()
        self.assertIsNotNone(src)
        self.assertEqual((src.width(), src.height()), (2 * _TS, 3 * _TS))
        self.assertTrue(bool(src.text("tmm_native_vx_layout")))
        expected = sheet.copy(0, 0, 2 * _TS, 3 * _TS)
        self.assertEqual(src, expected)

    def test_automatic_mode_keeps_texture_synthesis_for_ordinary_2x3(self):
        sheet_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "sample_assets", "terrain_summer.png"
        )
        sheet = QImage(sheet_path)
        self.assertFalse(sheet.isNull())
        self.assertFalse(_is_vx_ace_2x3_layout(sheet, 9, 1, _TS, _TS))
        dlg = self._make_dialog(sheet)
        get_localization().set_language("en", persist=False)
        dlg._apply_language()
        dlg._on_region_selected(9, 1, 2, 3)
        _APP.processEvents()
        summary = dlg.lbl_analysis_summary.text()
        self.assertIn("Source: Texture synthesis", summary)
        self.assertNotIn("RPG Maker layout", summary)
        self.assertEqual(dlg.current_autotile.generation_mode, "automatic")
        src = dlg.current_autotile.load_source_image()
        self.assertFalse(bool(src.text("tmm_native_vx_layout")))

    def test_manual_2x3_vx_mode_still_uses_native_layout(self):
        sheet = _build_vx_2x3_sheet()
        dlg = self._make_dialog(sheet)
        get_localization().set_language("en", persist=False)
        dlg._apply_language()
        dlg._on_region_selected(0, 0, 2, 3)
        idx = dlg.cmb_mode.findData("rpg_vx_2x3")
        self.assertGreaterEqual(idx, 0)
        dlg.cmb_mode.setCurrentIndex(idx)
        _APP.processEvents()
        self.assertIn("Source: RPG Maker layout", dlg.lbl_analysis_summary.text())
        self.assertEqual(dlg.current_autotile.generation_mode, "block_2x3_vx")
        src = dlg.current_autotile.load_source_image()
        self.assertEqual(src, sheet.copy(0, 0, 2 * _TS, 3 * _TS))

    def test_button_labels_have_no_qt_mnemonic_ampersand_or_underscores(self):
        get_localization().set_language("en", persist=False)
        self.assertEqual(TRANSLATIONS["en"]["path_gen.btn_save_paint"], "Save Paint")
        self.assertEqual(TRANSLATIONS["en"]["updater.btn_restart_update"], "Restart and Update")
        self.assertEqual(TRANSLATIONS["en"]["updater.toast.btn_restart_install"], "Restart and Install")
        self.assertEqual(TRANSLATIONS["en"]["updater.btn_download_install"], "Download and Install")
        self.assertEqual(TRANSLATIONS["en"]["dialog.shortcuts.save_apply"], "Save and Apply")
        for lang in ("en", "pl"):
            for key, value in TRANSLATIONS[lang].items():
                if not isinstance(value, str):
                    continue
                self.assertIsNone(
                    re.search(r"&\s|\s&(?:\s|$)", value.replace("&&", "")),
                    f"Unescaped mid-text mnemonic ampersand in [{lang}] {key}: {value!r}",
                )
                self.assertNotIn("_Paint", value)
        for lang in ("en", "pl"):
            for src_text, dst_text in _get_retranslate_mapping(lang).items():
                if isinstance(src_text, str) and isinstance(dst_text, str):
                    self.assertIsNone(
                        re.search(r"&\s|\s&(?:\s|$)", dst_text.replace("&&", "")),
                        f"Unescaped mnemonic ampersand in [{lang}] retranslate mapping: {dst_text!r}",
                    )

        sheet = _build_vx_2x3_sheet()
        dlg = self._make_dialog(sheet)
        dlg._apply_language()
        self.assertEqual(dlg.btn_accept.text(), "Save Paint")
        self.assertNotIn("_", dlg.btn_accept.text())

    def test_bottom_bar_reserves_space_for_size_grip(self):
        sheet = _build_vx_2x3_sheet()
        dlg = self._make_dialog(sheet)
        dlg._on_region_selected(0, 0, 2, 3)
        _APP.processEvents()
        bar = dlg.btn_accept.parentWidget()
        margins = bar.layout().contentsMargins()
        self.assertGreaterEqual(margins.right(), 26)
        self.assertFalse(dlg.btn_accept.geometry().intersects(
            dlg.rect().adjusted(dlg.width() - 17, dlg.height() - 17, 0, 0)
        ))

    def test_synthesize_automatic_returns_native_crop_for_vx_block(self):
        sheet = _build_vx_2x3_sheet()
        src, _fmt, _desc = synthesize_from_tileset_context(
            sheet, 0, 0, _TS, mode="automatic", w_tiles=2, h_tiles=3
        )
        self.assertEqual((src.width(), src.height()), (2 * _TS, 3 * _TS))
        self.assertEqual(src, sheet.copy(0, 0, 2 * _TS, 3 * _TS))
        self.assertTrue(bool(src.text("tmm_native_vx_layout")))


if __name__ == "__main__":
    unittest.main()
