# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont, QImage
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.config_manager import ConfigManager
from tileset_map_maker.core.localization import get_localization
from tileset_map_maker.ui.dialogs.preferences_dialog import PreferencesDialog
from tileset_map_maker.ui.tileset_slicer_dialog import TilesetSlicerDialog
from tileset_map_maker.ui.widgets.responsive_flow_layout import ResponsivePresetButtonGroup


class TestResponsivePresetButtons(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication(sys.argv[:1])

    def test_wrapping_uniform_size_and_font_scaling(self) -> None:
        clicked = []
        presets = [(16, 16), (24, 24), (32, 32), (32, 48), (48, 48), (64, 64)]
        group = ResponsivePresetButtonGroup(
            presets,
            lambda w, h: clicked.append((w, h)),
            unit_suffix="px",
        )
        try:
            self.assertEqual(len(group.buttons), 6)
            # Uniform dimensions and clear pixel tooltips
            widths = {b.width() for b in group.buttons}
            heights = {b.height() for b in group.buttons}
            self.assertEqual(len(widths), 1)
            self.assertEqual(len(heights), 1)
            self.assertEqual(group.buttons[4].text(), "48×48")
            self.assertEqual(group.buttons[4].toolTip(), "48×48 px")

            group.show()
            # Narrow width wraps into multiple rows without any button clipping outside width
            for test_w in (150, 220, 280, 600):
                h = group.heightForWidth(test_w)
                group.resize(test_w, h)
                QApplication.processEvents()
                group.layout().activate()
                for btn in group.buttons:
                    g = btn.geometry()
                    self.assertGreaterEqual(g.left(), 0)
                    self.assertLessEqual(g.right(), test_w)
                    self.assertLessEqual(g.bottom(), h)

            h_narrow = group.heightForWidth(180)
            h_wide = group.heightForWidth(600)
            self.assertGreater(h_narrow, h_wide)

            # Larger font scales button width/height dynamically
            base_w = group.buttons[0].width()
            big_font = QFont(group.font())
            big_font.setPointSize(16)
            group.setFont(big_font)
            self.assertGreater(group.buttons[0].width(), base_w)

            # Clicking preset triggers callback with exact (w, h)
            group.buttons[3].click()
            group.buttons[4].click()
            self.assertEqual(clicked, [(32, 48), (48, 48)])
        finally:
            group.close()

    def test_slicer_and_preferences_presets_no_clipping_and_functional(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            img_path = os.path.join(tmp, "sheet.png")
            img = QImage(192, 192, QImage.Format.Format_RGBA8888)
            img.fill(0xFF4488AA)
            self.assertTrue(img.save(img_path))

            am = AssetManager()
            asset = am.import_single_file(img_path)[0]
            self.assertIsNotNone(asset)

            loc = get_localization()
            for lang in ("en", "pl"):
                loc.set_language(lang)
                dlg = TilesetSlicerDialog(asset, am)
                try:
                    dlg.show()
                    QApplication.processEvents()
                    pg = dlg.preset_button_group
                    self.assertEqual(len(pg.buttons), 6)
                    for btn in pg.buttons:
                        self.assertGreaterEqual(btn.geometry().left(), 0)
                        self.assertLessEqual(btn.geometry().right(), pg.width())

                    # Click 48x48 and 32x48 presets
                    pg.buttons[4].click()
                    self.assertEqual((dlg.spin_w.value(), dlg.spin_h.value()), (48, 48))
                    pg.buttons[3].click()
                    self.assertEqual((dlg.spin_w.value(), dlg.spin_h.value()), (32, 48))
                finally:
                    dlg.close()

            loc.set_language("en")

            # Verify File & Grid Info word-wrapping, vertical scroll, and pinned footer on short window
            rem_img_path = os.path.join(tmp, "remainder_sheet.png")
            rem_img = QImage(140, 140, QImage.Format.Format_RGBA8888)
            rem_img.fill(0xFF44AA88)
            self.assertTrue(rem_img.save(rem_img_path))
            rem_asset = am.import_single_file(rem_img_path)[0]
            self.assertIsNotNone(rem_asset)

            for lang in ("en", "pl"):
                loc.set_language(lang)
                dlg = TilesetSlicerDialog(rem_asset, am)
                try:
                    dlg.spin_w.setValue(48)
                    dlg.spin_h.setValue(48)
                    dlg.resize(960, 460)
                    dlg.show()
                    QApplication.processEvents()
                    QApplication.processEvents()

                    # 1. Balanced 3x2 preset grid (2 rows, 3 equal-width columns, active 48x48 checked)
                    btns = dlg.preset_button_group.buttons
                    row_ys = sorted({b.geometry().y() for b in btns})
                    self.assertEqual(len(row_ys), 2)
                    self.assertEqual(len({b.width() for b in btns}), 1)
                    self.assertTrue(btns[4].isChecked())
                    self.assertFalse(btns[0].isChecked())

                    # 2. All 8 spinboxes across Cell Size & Additional Grid Parameters align left & right
                    spin_lefts = {s.mapTo(dlg, s.rect().topLeft()).x() for s in dlg._form_spins}
                    spin_rights = {s.mapTo(dlg, s.rect().topRight()).x() for s in dlg._form_spins}
                    spin_heights = {s.height() for s in dlg._form_spins}
                    self.assertEqual(len(spin_lefts), 1)
                    self.assertEqual(len(spin_rights), 1)
                    self.assertEqual(len(spin_heights), 1)

                    # 3. File & Grid Info word-wrapping & scroll area
                    self.assertTrue(dlg.lbl_info.wordWrap())
                    self.assertEqual(
                        dlg.ctrl_scroll.horizontalScrollBarPolicy(),
                        Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
                    )
                    info_w = max(1, dlg.lbl_info.width())
                    self.assertGreaterEqual(dlg.lbl_info.height(), dlg.lbl_info.heightForWidth(info_w))

                    # 4. Cancel & Apply buttons stay pinned, visible, and equal height
                    self.assertTrue(dlg.btn_cancel.isVisibleTo(dlg))
                    self.assertTrue(dlg.btn_ok.isVisibleTo(dlg))
                    self.assertEqual(dlg.btn_cancel.height(), dlg.btn_ok.height())
                    self.assertLessEqual(
                        dlg.btn_ok.mapTo(dlg, dlg.btn_ok.rect().bottomRight()).y(),
                        dlg.height(),
                    )
                    # 5. Preview keeps majority of dialog width
                    self.assertGreater(dlg.canvas.width(), dlg.ctrl_scroll.width())
                finally:
                    dlg.close()

            loc.set_language("en")

            cfg = ConfigManager(config_path=os.path.join(tmp, "cfg.json"))
            prefs = PreferencesDialog(config_manager=cfg)
            try:
                prefs.import_preset_group.buttons[4].click()
                self.assertEqual(
                    (prefs.spin_imp_width.value(), prefs.spin_imp_height.value()),
                    (48, 48),
                )
            finally:
                prefs.close()


if __name__ == "__main__":
    unittest.main()
