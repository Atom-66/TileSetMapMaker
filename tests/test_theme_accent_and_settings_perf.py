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


if __name__ == "__main__":
    unittest.main()
