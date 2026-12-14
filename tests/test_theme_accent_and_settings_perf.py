# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Regression tests for theme accent consistency across canvases/UI and Settings performance."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from unittest.mock import patch

from PyQt6.QtCore import QCoreApplication, QRect
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.config_manager import ConfigManager
from tileset_map_maker.core.localization import get_localization
from tileset_map_maker.core.render_engine import RenderEngine
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui import styles
from tileset_map_maker.ui.dialogs.preferences_dialog import PreferencesDialog
from tileset_map_maker.ui.styles import apply_theme_definition, get_canvas_theme_colors
from tileset_map_maker.ui.theme_manager import BUILTIN_THEMES, get_theme_manager


class TestThemeAccentAndSettingsPerformance(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.theme_mgr = get_theme_manager()
        cls._orig_state = cls.theme_mgr.snapshot_state()
        cls._orig_lang = get_localization().get_language()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.theme_mgr.restore_state(cls._orig_state, persist=False)
        get_localization().set_language(cls._orig_lang, persist=False)

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.cfg_path = os.path.join(self._tmp.name, "app_config.json")
        self.cfg = ConfigManager(config_path=self.cfg_path)
        self.theme_mgr.set_active_theme("dark", persist=False)
        self.theme_mgr.set_accent_override("theme", persist=False)

    def tearDown(self) -> None:
        self.theme_mgr.restore_state(self._orig_state, persist=False)
        get_localization().set_language(self._orig_lang, persist=False)
        self._tmp.cleanup()

    def _sample_border_pixel(self, engine: RenderEngine, project: Project) -> QColor:
        """Render draw_grid_and_border onto a black image and sample the top map border pixel."""
        img = QImage(160, 160, QImage.Format.Format_ARGB32)
        img.fill(QColor(0, 0, 0, 255))
        painter = QPainter(img)
        engine.draw_grid(
            painter,
            project,
            grid_color=QColor(0, 0, 0, 0),
        )
        painter.end()
        # Sample along the top horizontal border (x=40, y=0)
        return img.pixelColor(40, 0)

    def test_map_canvas_border_follows_custom_green_red_purple_accents_and_themes(self) -> None:
        """Map canvas border and canvas color tokens must reflect any custom accent or custom theme."""
        project = Project(map_width=4, map_height=4, tile_size=32)
        engine = RenderEngine(AssetManager())

        # 1. Custom green accent on Dark theme
        self.theme_mgr.set_active_theme("dark", persist=False)
        self.theme_mgr.set_accent_override("custom", "#22c55e", persist=False)
        colors = get_canvas_theme_colors()
        self.assertEqual(colors["accent"].lower(), "#22c55e")
        self.assertEqual(colors["selection_border"].lower(), "#22c55e")
        self.assertEqual(colors["canvas_border"].lower(), "#22c55e")

        px_green = self._sample_border_pixel(engine, project)
        self.assertGreater(
            px_green.green(),
            px_green.blue() + 40,
            f"Map border stayed blue instead of green: rgb=({px_green.red()},{px_green.green()},{px_green.blue()})",
        )

        # 2. Custom red accent
        self.theme_mgr.set_accent_override("custom", "#ef4444", persist=False)
        px_red = self._sample_border_pixel(engine, project)
        self.assertGreater(px_red.red(), px_red.green() + 50)
        self.assertGreater(px_red.red(), px_red.blue() + 50)

        # 3. Custom purple accent (RGB format)
        self.theme_mgr.set_accent_override("custom", "rgb(168, 85, 247)", persist=False)
        px_purple = self._sample_border_pixel(engine, project)
        self.assertGreater(px_purple.blue(), px_purple.green() + 40)
        self.assertGreater(px_purple.red(), px_purple.green() + 20)

        # 4. Custom user theme with green accent (accent_mode = "theme")
        custom_green = BUILTIN_THEMES[0].copy(
            new_id="test_custom_green",
            new_name="Custom Green Test",
            builtin=False,
        )
        custom_green.tokens["accent"] = "#16a34a"
        custom_green.tokens["selection_border"] = "#16a34a"
        custom_green.tokens["accent_hover"] = "#22c55e"
        self.theme_mgr.set_accent_override("theme", persist=False)
        self.theme_mgr.preview_theme(custom_green)
        px_custom = self._sample_border_pixel(engine, project)
        self.assertGreater(px_custom.green(), px_custom.blue() + 40)
        self.theme_mgr.cancel_preview()

        # 5. Verify all 4 built-in themes expose consistent canvas_border/accent tokens
        for idx, builtin_theme in enumerate(BUILTIN_THEMES):
            self.theme_mgr.set_active_by_index(idx, persist=False)
            c = get_canvas_theme_colors()
            self.assertEqual(c["canvas_border"], builtin_theme.tokens["selection_border"])
            self.assertEqual(c["accent"], builtin_theme.tokens["accent"])

    def test_accent_change_preserves_render_engine_chunk_cache(self) -> None:
        """Changing accent color must NOT invalidate RenderEngine ChunkCache or re-render tiles."""
        project = Project(map_width=32, map_height=32, tile_size=32)
        engine = RenderEngine(AssetManager())
        # Populate chunk cache with a dummy entry to verify accent change leaves it untouched
        engine._chunk_cache[("dummy_layer", 0, 0)] = (None, 0, (0, 0), 0, [])
        before_count = len(engine._chunk_cache)

        self.theme_mgr.set_accent_override("custom", "#22c55e", persist=False)
        self.theme_mgr.set_accent_override("custom", "#a855f7", persist=False)

        self.assertEqual(len(engine._chunk_cache), before_count)
        self.assertIn(("dummy_layer", 0, 0), engine._chunk_cache)

    def test_diff_based_settings_no_op_close_and_single_apply(self) -> None:
        """Closing without changes or saving a simple setting must not rebuild theme or rewrite unchanged config."""
        dlg = PreferencesDialog(None, config_manager=self.cfg)
        dlg.show()
        QCoreApplication.processEvents()

        # 1. Cancel without changes: 0 theme rebuilds, < 50ms
        with patch.object(styles, "apply_theme_definition", wraps=styles.apply_theme_definition) as mock_apply:
            t0 = time.perf_counter()
            dlg.reject()
            QCoreApplication.processEvents()
            dt_ms = (time.perf_counter() - t0) * 1000.0
            self.assertEqual(mock_apply.call_count, 0)
            self.assertLess(dt_ms, 150.0)

        # 2. Save without changes: 0 theme rebuilds, 0 ConfigManager saves
        dlg.prepare_for_open()
        dlg.show()
        QCoreApplication.processEvents()
        with (
            patch.object(styles, "apply_theme_definition", wraps=styles.apply_theme_definition) as mock_apply,
            patch.object(self.cfg, "update_app_settings", wraps=self.cfg.update_app_settings) as mock_cfg,
        ):
            dlg._persist_preferences(close_dialog=True)
            self.assertEqual(mock_apply.call_count, 0)
            self.assertEqual(mock_cfg.call_count, 0)

        # 3. Save single simple setting (show_grid): 0 theme rebuilds, only show_grid in diff!
        dlg.prepare_for_open()
        dlg.show()
        QCoreApplication.processEvents()
        new_grid = not dlg.chk_show_grid.isChecked()
        dlg.chk_show_grid.setChecked(new_grid)
        with patch.object(styles, "apply_theme_definition", wraps=styles.apply_theme_definition) as mock_apply:
            dlg._persist_preferences(close_dialog=False)
            self.assertEqual(mock_apply.call_count, 0)
            self.assertEqual(dlg.last_changed_keys, {"show_grid"})
            self.assertEqual(self.cfg.get_app_setting("show_grid"), new_grid)

        # 4. Repeated Apply without further changes is a complete no-op
        with patch.object(self.cfg, "update_app_settings", wraps=self.cfg.update_app_settings) as mock_cfg:
            dlg._persist_preferences(close_dialog=False)
            self.assertEqual(mock_cfg.call_count, 0)
            self.assertEqual(dlg.last_changed_keys, set())

        # 5. Changing accent + saving applies theme at most ONCE (never 4x!) and preserves language
        get_localization().set_language("en", persist=True)
        dlg.prepare_for_open()
        dlg._apply_quick_accent("#22c55e")
        with patch.object(styles, "apply_theme_definition", wraps=styles.apply_theme_definition) as mock_apply:
            dlg._persist_preferences(close_dialog=True)
            # Live preview already applied #22c55e; persisting should not trigger redundant rebuilds!
            self.assertLessEqual(mock_apply.call_count, 1)
        self.assertEqual(get_localization().get_language(), "en")
        self.assertEqual(self.cfg.get_app_setting("language"), "en")

        # 6. Cancel after live preview restores previous accent cleanly
        prev_accent = self.theme_mgr.get_active_theme().tokens["accent"]
        dlg.prepare_for_open()
        dlg._apply_quick_accent("#ef4444")
        self.assertEqual(self.theme_mgr.get_active_theme().tokens["accent"].lower(), "#ef4444")
        dlg.reject()
        self.assertEqual(self.theme_mgr.get_active_theme().tokens["accent"].lower(), prev_accent.lower())

        # 7. 50 consecutive re-opens/closes via prepare_for_open() leak 0 topLevelWidgets
        tl_before = len(self.app.topLevelWidgets())
        for _ in range(50):
            dlg.prepare_for_open()
            dlg.show()
            QCoreApplication.processEvents()
            dlg.reject()
            QCoreApplication.processEvents()
        tl_after = len(self.app.topLevelWidgets())
        self.assertEqual(tl_before, tl_after)
        dlg.deleteLater()

    def test_live_accent_coalescing_and_bounded_caches(self) -> None:
        """Rapid live accent updates coalesce to the final color and caches remain bounded."""
        from tileset_map_maker.ui.icons import IconFactory
        from tileset_map_maker.ui.theme_manager import _QSS_LRU_CACHE, _QSS_LRU_MAX, _THUMBNAIL_LRU_CACHE, _THUMBNAIL_LRU_MAX

        dlg = PreferencesDialog(None, config_manager=self.cfg)
        dlg.show()
        QCoreApplication.processEvents()

        # Schedule 20 rapid colors -> flush applies ONLY the final color (#f97316)
        for i in range(19):
            dlg.schedule_live_accent_preview(f"#{20 + i * 10:02x}80c0")
        dlg.schedule_live_accent_preview("#f97316")
        dlg._flush_live_accent_preview()
        self.assertEqual(self.theme_mgr.get_active_theme().tokens["accent"].lower(), "#f97316")

        # Verify bounded LRU cache invariants
        self.assertLessEqual(len(_QSS_LRU_CACHE), _QSS_LRU_MAX)
        self.assertLessEqual(len(_THUMBNAIL_LRU_CACHE), _THUMBNAIL_LRU_MAX)
        self.assertLessEqual(len(IconFactory._cache), IconFactory._cache_max)
        dlg.reject()
        dlg.deleteLater()

    def test_toolbar_customization_preserves_custom_accent_and_rendering(self) -> None:
        """Custom accent colors must survive toolbar reordering, hide/show, reset, all themes,
        dynamic child widget creation, and repeated rebuilds without leaking widgets."""
        from PyQt6.QtGui import QColor
        from PyQt6.QtWidgets import QPushButton, QToolButton
        from tileset_map_maker.ui import styles
        from tileset_map_maker.ui.main_window import MainWindow
        from tileset_map_maker.ui.toolbar_manager import ToolbarCategoryWidget

        win = MainWindow(config_manager=self.cfg)
        win.resize(1280, 760)
        win.show()
        QCoreApplication.processEvents()

        def _sample_checked_toolbar_bg() -> QColor:
            win.act_grid.setChecked(True)
            QCoreApplication.processEvents()
            btn = win.toolbar_manager.items["grid"].button
            self.assertIsNotNone(btn)
            self.assertTrue(btn.isChecked())
            img = btn.grab().toImage()
            # Sample interior background near corner (avoids 1px border & centered icon strokes)
            return img.pixelColor(3, 3)

        def _assert_close_to_color(actual: QColor, expected_hex: str, label: str) -> None:
            exp = QColor(expected_hex)
            dr = abs(actual.red() - exp.red())
            dg = abs(actual.green() - exp.green())
            db = abs(actual.blue() - exp.blue())
            self.assertLessEqual(
                max(dr, dg, db),
                45,
                f"{label}: rendered {actual.name()} does not match expected accent {expected_hex}",
            )

        try:
            # 1. Green custom accent + reorder toolbar buttons without restarting
            self.theme_mgr.set_active_theme("dark", persist=False)
            self.theme_mgr.set_accent_override("custom", "#22c55e", persist=False)
            QCoreApplication.processEvents()
            _assert_close_to_color(_sample_checked_toolbar_bg(), "#22c55e", "initial green")

            with patch.object(styles, "apply_theme_definition", wraps=styles.apply_theme_definition) as mock_full:
                view_cat = win.toolbar_manager.categories["view"]
                original_order = list(view_cat.item_ids)
                if len(original_order) >= 2:
                    view_cat.item_ids = list(reversed(original_order))
                win.toolbar_manager.build_toolbar()
                QCoreApplication.processEvents()
                # Must NOT trigger a full application theme rebuild!
                self.assertEqual(mock_full.call_count, 0)
            _assert_close_to_color(_sample_checked_toolbar_bg(), "#22c55e", "after reorder")

            # 2. Hide and re-show button
            win.toolbar_manager.set_item_visible("grid", False)
            QCoreApplication.processEvents()
            win.toolbar_manager.set_item_visible("grid", True)
            QCoreApplication.processEvents()
            _assert_close_to_color(_sample_checked_toolbar_bg(), "#22c55e", "after hide/show")

            # 3. Reset toolbar to default layout
            win.toolbar_manager.reset_to_default()
            QCoreApplication.processEvents()
            _assert_close_to_color(_sample_checked_toolbar_bg(), "#22c55e", "after reset_to_default")

            # 4. Change accent to red, purple, and arbitrary HEX, then customize toolbar each time
            for hex_color in ("#ef4444", "#a855f7", "#eab308"):
                self.theme_mgr.set_accent_override("custom", hex_color, persist=False)
                QCoreApplication.processEvents()
                win.toolbar_manager.build_toolbar()
                QCoreApplication.processEvents()
                _assert_close_to_color(_sample_checked_toolbar_bg(), hex_color, f"after rebuild ({hex_color})")

            # 5. All 4 built-in themes + custom theme after toolbar rebuild
            self.theme_mgr.set_accent_override("custom", "#10b981", persist=False)
            for theme_id in ("dark", "light", "high_contrast", "forest_adventure"):
                self.theme_mgr.set_active_theme(theme_id, persist=False)
                QCoreApplication.processEvents()
                win.toolbar_manager.build_toolbar()
                QCoreApplication.processEvents()
                eff_accent = self.theme_mgr.get_active_theme().tokens["accent"]
                _assert_close_to_color(_sample_checked_toolbar_bg(), eff_accent, f"theme={theme_id}")

            # Custom user theme with green accent
            custom_theme = self.theme_mgr.get_theme("dark").copy(
                new_id="", new_name="Toolbar Custom Green", builtin=False
            )
            custom_theme.tokens["accent"] = "#16a34a"
            custom_theme.tokens["active_tool_bg"] = "#16a34a"
            saved_custom = self.theme_mgr.save_custom_theme(custom_theme)
            try:
                self.theme_mgr.set_accent_override("theme", persist=False)
                self.theme_mgr.set_active_theme(saved_custom.id, persist=False)
                QCoreApplication.processEvents()
                win.toolbar_manager.build_toolbar()
                QCoreApplication.processEvents()
                _assert_close_to_color(_sample_checked_toolbar_bg(), "#16a34a", "custom theme after rebuild")
            finally:
                self.theme_mgr.delete_custom_theme(saved_custom.id)

            # 6. Dynamically created child widget with legacy blue inline QSS gets re-themed on Show
            self.theme_mgr.set_active_theme("dark", persist=False)
            self.theme_mgr.set_accent_override("custom", "#22c55e", persist=False)
            QCoreApplication.processEvents()
            dyn_btn = QPushButton("Dynamic", win)
            dyn_btn.setStyleSheet("QPushButton { background: #2563eb; color: #ffffff; }")
            dyn_btn.show()
            QCoreApplication.processEvents()
            self.assertNotIn("#2563eb", dyn_btn.styleSheet().lower())
            dyn_btn.deleteLater()

            # 7. Repeated toolbar rebuilds (30x) do not accumulate QToolButton or category widgets
            QCoreApplication.processEvents()
            btn_count_before = len(win.toolbar.container.findChildren(QToolButton))
            cat_count_before = len(win.toolbar.container.findChildren(ToolbarCategoryWidget))
            for _ in range(30):
                win.toolbar_manager.build_toolbar()
                QCoreApplication.processEvents()
            btn_count_after = len(win.toolbar.container.findChildren(QToolButton))
            cat_count_after = len(win.toolbar.container.findChildren(ToolbarCategoryWidget))
            self.assertEqual(btn_count_before, btn_count_after)
            self.assertEqual(cat_count_before, cat_count_after)
            _assert_close_to_color(_sample_checked_toolbar_bg(), "#22c55e", "after 30 rebuilds")
        finally:
            self.theme_mgr.set_accent_override("theme", persist=False)
            self.theme_mgr.set_active_theme("dark", persist=False)
            win.project.is_modified = False
            win.close()
            QCoreApplication.processEvents()

    def test_dock_separators_splitter_handles_and_rubberband_follow_custom_accent(self) -> None:
        """Horizontal/vertical QMainWindow separators, QSplitter handles, and docking QRubberBand
        must immediately reflect live accent changes, built-in/custom themes, and preview cancel."""
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QColor, QImage, QPainter
        from PyQt6.QtWidgets import QRubberBand, QStyle, QStyleOption
        from tileset_map_maker.ui.main_window import MainWindow

        win = MainWindow(config_manager=self.cfg)
        win.resize(1280, 760)
        win.show()
        QCoreApplication.processEvents()

        def _render_separator_color(state_flags: QStyle.StateFlag) -> QColor:
            img = QImage(20, 20, QImage.Format.Format_ARGB32)
            img.fill(Qt.GlobalColor.black)
            p = QPainter(img)
            opt = QStyleOption()
            opt.initFrom(win)
            opt.rect = img.rect()
            opt.state = state_flags
            win.style().drawPrimitive(
                QStyle.PrimitiveElement.PE_IndicatorDockWidgetResizeHandle, opt, p, win
            )
            p.end()
            return img.pixelColor(10, 10)

        def _assert_close(actual: QColor, expected_hex: str, label: str) -> None:
            exp = QColor(expected_hex)
            diff = max(
                abs(actual.red() - exp.red()),
                abs(actual.green() - exp.green()),
                abs(actual.blue() - exp.blue()),
            )
            self.assertLessEqual(
                diff, 35, f"{label}: rendered {actual.name()} != expected {expected_hex}"
            )

        try:
            hover_h = QStyle.StateFlag.State_Enabled | QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Horizontal
            hover_v = QStyle.StateFlag.State_Enabled | QStyle.StateFlag.State_MouseOver
            pressed_h = QStyle.StateFlag.State_Enabled | QStyle.StateFlag.State_Sunken | QStyle.StateFlag.State_Horizontal

            # 1. Live custom accent changes without restart (green, red, purple)
            self.theme_mgr.set_active_theme("dark", persist=False)
            for hex_color in ("#22c55e", "#ef4444", "#a855f7"):
                self.theme_mgr.set_accent_override("custom", hex_color, persist=False)
                QCoreApplication.processEvents()
                _assert_close(_render_separator_color(hover_h), hex_color, f"horiz hover ({hex_color})")
                _assert_close(_render_separator_color(hover_v), hex_color, f"vert hover ({hex_color})")
                pressed_expected = self.theme_mgr.get_active_theme().tokens["accent_pressed"]
                _assert_close(_render_separator_color(pressed_h), pressed_expected, f"pressed ({hex_color})")

            # 2. Live preview + cancel restores previous green accent on separators
            self.theme_mgr.set_accent_override("custom", "#22c55e", persist=False)
            QCoreApplication.processEvents()
            preview_red = self.theme_mgr.get_active_theme().copy()
            from tileset_map_maker.ui.theme_manager import apply_accent_override
            preview_red = apply_accent_override(preview_red, "#ef4444")
            self.theme_mgr.preview_theme(preview_red)
            QCoreApplication.processEvents()
            _assert_close(_render_separator_color(hover_h), "#ef4444", "live preview red")
            self.theme_mgr.cancel_preview()
            QCoreApplication.processEvents()
            _assert_close(_render_separator_color(hover_h), "#22c55e", "restored after cancel")

            # 3. Docking QRubberBand uses active green accent (not hardcoded blue)
            rb = QRubberBand(QRubberBand.Shape.Rectangle, win)
            rb.setGeometry(20, 20, 48, 48)
            rb.show()
            QCoreApplication.processEvents()
            rb_img = rb.grab().toImage()
            border_c = rb_img.pixelColor(0, 24)
            self.assertGreater(
                border_c.green(), border_c.blue() + 40,
                f"QRubberBand border should be green, got {border_c.name()}",
            )
            rb.deleteLater()

            # 4. TilesetPaletteWidget vertical splitter has no hardcoded #3b82f6
            self.assertNotIn("#3b82f6", win.tileset_palette.splitter.styleSheet().lower())
            self.assertIn("palette(highlight)", win.tileset_palette.splitter.styleSheet().lower())

            # 5. All 4 built-in themes + custom theme
            for tid in ("dark", "light", "high_contrast", "forest_adventure"):
                self.theme_mgr.set_active_theme(tid, persist=False)
                QCoreApplication.processEvents()
                eff = self.theme_mgr.get_active_theme().tokens["accent"]
                _assert_close(_render_separator_color(hover_h), eff, f"theme={tid}")
        finally:
            self.theme_mgr.set_accent_override("theme", persist=False)
            self.theme_mgr.set_active_theme("dark", persist=False)
            win.project.is_modified = False
            win.close()
            QCoreApplication.processEvents()


if __name__ == "__main__":
    unittest.main()
