# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Regression tests for readable checked/toggle icons in menus across themes."""

from __future__ import annotations

import os
import tempfile
import unittest

from PyQt6.QtCore import QCoreApplication, QSize
from PyQt6.QtGui import QColor, QIcon
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.config_manager import ConfigManager
from tileset_map_maker.core.localization import get_localization
from tileset_map_maker.ui.main_window import MainWindow
from tileset_map_maker.ui.theme_manager import contrast_ratio, get_theme_manager


def _opaque_avg_color(icon: QIcon, mode: QIcon.Mode, state: QIcon.State) -> QColor:
    pixmap = icon.pixmap(QSize(16, 16), mode, state)
    img = pixmap.toImage()
    r = g = b = count = 0
    for y in range(img.height()):
        for x in range(img.width()):
            c = img.pixelColor(x, y)
            if c.alpha() > 128:
                r += c.red()
                g += c.green()
                b += c.blue()
                count += 1
    if count == 0:
        raise AssertionError("Icon rendered no opaque pixels")
    return QColor(r // count, g // count, b // count)


class TestMenuToggleIconContrast(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.theme_mgr = get_theme_manager()
        cls._orig_state = cls.theme_mgr.snapshot_state()
        cls._orig_lang = get_localization().get_language()
        cls._tmp = tempfile.TemporaryDirectory()
        cfg = ConfigManager(config_path=os.path.join(cls._tmp.name, "cfg.json"))
        cls.win = MainWindow(config_manager=cfg)
        cls.win.show()
        QCoreApplication.processEvents()
        cls.view_menu = next(
            action.menu()
            for action in cls.win.menuBar().actions()
            if action.menu() is not None
            and cls.win.act_grid_menu in action.menu().actions()
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.win.close()
        cls.win.deleteLater()
        cls._tmp.cleanup()
        cls.theme_mgr.restore_state(cls._orig_state, persist=False)
        get_localization().set_language(cls._orig_lang, persist=False)

    def tearDown(self) -> None:
        self.theme_mgr.restore_state(self._orig_state, persist=False)
        get_localization().set_language(self._orig_lang, persist=False)
        QCoreApplication.processEvents()

    def _checkable_menu_actions(self):
        actions = [
            action
            for action in self.view_menu.actions()
            if action.isCheckable() and not action.icon().isNull()
        ]
        self.assertGreaterEqual(len(actions), 5)
        self.assertIn(self.win.act_grid_menu, actions)
        self.assertIn(self.win.act_animation_preview, actions)
        self.assertIn(self.win.act_toolbar_edit, actions)
        self.assertIn(self.win.act_hud, actions)
        self.assertIn(self.win.act_perf_hud, actions)
        return actions

    def test_checked_menu_icons_stay_readable_on_all_themes_and_custom_accents(self) -> None:
        cases = [
            ("dark", "theme", None),
            ("light", "theme", None),
            ("high_contrast", "theme", None),
            ("forest_adventure", "theme", None),
            # Light custom accent on the dark theme used to turn checked menu icons black.
            ("dark", "custom", "#9be36a"),
            ("dark", "custom", "#ffff00"),
            ("light", "custom", "#111111"),
        ]
        for theme_id, accent_mode, accent_hex in cases:
            self.theme_mgr.set_accent_override(accent_mode, accent_hex, persist=False)
            self.theme_mgr.set_active_theme(theme_id, persist=False)
            QCoreApplication.processEvents()
            tokens = self.theme_mgr.get_active_theme().tokens
            menu_bg = tokens["menu_bg"]
            active_bg = tokens["active_tool_bg"]
            for action in self._checkable_menu_actions():
                label = f"{theme_id}/{accent_mode}/{accent_hex} '{action.text()}'"
                idle = _opaque_avg_color(action.icon(), QIcon.Mode.Normal, QIcon.State.On)
                idle_ratio = contrast_ratio(idle.name(), menu_bg)
                self.assertGreaterEqual(
                    idle_ratio,
                    3.0,
                    f"{label}: checked menu icon {idle.name()} lacks contrast against menu background {menu_bg}",
                )
                highlighted = _opaque_avg_color(action.icon(), QIcon.Mode.Active, QIcon.State.On)
                active_ratio = contrast_ratio(highlighted.name(), active_bg)
                self.assertGreaterEqual(
                    active_ratio,
                    3.0,
                    f"{label}: highlighted menu icon {highlighted.name()} lacks contrast on accent {active_bg}",
                )

    def test_toolbar_grid_icon_keeps_accent_contrast_while_menu_variant_does_not(self) -> None:
        self.theme_mgr.set_accent_override("custom", "#9be36a", persist=False)
        self.theme_mgr.set_active_theme("dark", persist=False)
        QCoreApplication.processEvents()
        tokens = self.theme_mgr.get_active_theme().tokens
        toolbar_icon = self.win.act_grid.icon()
        menu_icon = self.win.act_grid_menu.icon()
        toolbar_checked = _opaque_avg_color(toolbar_icon, QIcon.Mode.Normal, QIcon.State.On)
        menu_checked = _opaque_avg_color(menu_icon, QIcon.Mode.Normal, QIcon.State.On)
        self.assertGreaterEqual(contrast_ratio(toolbar_checked.name(), tokens["active_tool_bg"]), 3.0)
        self.assertGreaterEqual(contrast_ratio(menu_checked.name(), tokens["menu_bg"]), 3.0)
        self.assertNotEqual(toolbar_checked.name(), menu_checked.name())

    def test_view_grid_menu_action_mirrors_toolbar_state_and_toggle(self) -> None:
        self.win.act_grid.setChecked(True)
        self.assertTrue(self.win.act_grid_menu.isChecked())
        before = self.win.act_grid.isChecked()
        self.win.act_grid_menu.trigger()
        self.assertEqual(self.win.act_grid.isChecked(), not before)
        self.assertEqual(self.win.act_grid_menu.isChecked(), not before)
        self.win.act_grid.setChecked(before)
        self.assertEqual(self.win.act_grid_menu.isChecked(), before)

    def test_customize_toolbars_label_has_no_mnemonic_underscore(self) -> None:
        labels = [action.text() for action in self.view_menu.actions()]
        for label in labels:
            self.assertNotIn("_Drop", label)
        self.assertTrue(any("Customize Toolbars (Drag Drop)..." == label for label in labels))


if __name__ == "__main__":
    unittest.main()
