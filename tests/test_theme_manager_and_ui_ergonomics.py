# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import json
import os
import tempfile
import unittest

from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.ui.main_window import MainWindow
from tileset_map_maker.ui.theme_manager import (
    ALL_TOKEN_KEYS,
    BUILTIN_THEMES,
    ThemeManager,
    build_qss,
    check_theme_contrast,
    derive_basic_tokens,
    render_theme_thumbnail,
)
from tileset_map_maker.ui.dialogs.theme_editor_dialog import ThemeEditorDialog


class TestThemeManagerAndUIErgonomics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._storage = os.path.join(self._tmp.name, "themes.json")
        self.mgr = ThemeManager(storage_path=self._storage)

    def tearDown(self):
        from tileset_map_maker.ui.theme_manager import get_theme_manager
        self.mgr.cancel_preview()
        global_tm = get_theme_manager()
        global_tm.set_accent_override("theme_default", None, persist=False)
        global_tm.set_ui_font_size(10, persist=False)
        global_tm.set_active_theme("dark", persist=False)
        self._tmp.cleanup()

    def test_all_four_builtins_have_complete_tokens_and_valid_qss(self):
        self.assertEqual(len(BUILTIN_THEMES), 4)
        for theme in BUILTIN_THEMES:
            for key in ALL_TOKEN_KEYS:
                self.assertIn(key, theme.tokens, f"Missing token {key} in {theme.id}")
            qss = build_qss(theme)
            self.assertIn("QMainWindow", qss)
            self.assertIn("QDockWidget::title", qss)
            pm = render_theme_thumbnail(theme)
            self.assertFalse(pm.isNull())

    def test_custom_theme_crud_and_persistence(self):
        dark = self.mgr.get_theme("dark")
        derived = derive_basic_tokens(dark, "#101418", "#182028", "#e8f0f8", "#10b981")
        custom = dark.copy(new_id="", new_name="Emerald Night", builtin=False)
        custom.tokens = derived
        saved = self.mgr.save_custom_theme(custom)
        self.assertFalse(saved.builtin)
        self.assertEqual(saved.name, "Emerald Night")

        # Duplicate
        dup = self.mgr.duplicate_theme(saved.id)
        self.assertNotEqual(dup.id, saved.id)
        self.assertIn("Emerald Night", dup.name)

        # Persistence reload
        reloaded = ThemeManager(storage_path=self._storage)
        self.assertIsNotNone(reloaded.get_theme(saved.id))
        self.assertIsNotNone(reloaded.get_theme(dup.id))

        # Built-in cannot be deleted; custom can
        self.assertFalse(self.mgr.delete_custom_theme("dark"))
        self.assertTrue(self.mgr.delete_custom_theme(dup.id))
        self.assertIsNone(self.mgr.get_theme(dup.id))

    def test_json_export_import_validation_and_conflict_handling(self):
        export_path = os.path.join(self._tmp.name, "exported_forest.json")
        self.mgr.export_theme_to_file("forest_adventure", export_path)
        imported = self.mgr.import_theme_from_file(export_path)
        self.assertFalse(imported.builtin)
        self.assertNotEqual(imported.id, "forest_adventure")
        self.assertIn("Forest Adventure", imported.name)

        # Partial tokens should safely fall back to base_theme
        partial_path = os.path.join(self._tmp.name, "partial.json")
        with open(partial_path, "w", encoding="utf-8") as f:
            json.dump({"format_version": 1, "name": "Minimal", "base_theme": "dark", "tokens": {"accent": "#ff5500"}}, f)
        partial = self.mgr.import_theme_from_file(partial_path)
        self.assertEqual(partial.tokens["accent"], "#ff5500")
        self.assertEqual(partial.tokens["panel_bg"], self.mgr.get_theme("dark").tokens["panel_bg"])

        # Invalid color value must be rejected
        bad_path = os.path.join(self._tmp.name, "bad.json")
        with open(bad_path, "w", encoding="utf-8") as f:
            json.dump({"format_version": 1, "name": "Bad", "tokens": {"accent": "javascript:alert(1)"}}, f)
        with self.assertRaises(ValueError):
            self.mgr.import_theme_from_file(bad_path)

    def test_contrast_checker_detects_low_contrast_non_blocking(self):
        bad = self.mgr.get_theme("dark").copy(new_id="low_c", new_name="Low Contrast", builtin=False)
        bad.tokens["text_primary"] = "#1a1b1e"
        bad.tokens["panel_bg"] = "#18191d"
        warnings = check_theme_contrast(bad)
        self.assertTrue(any(w.code == "text_bg" for w in warnings))

    def test_theme_editor_live_preview_and_cancel_restores_previous(self):
        self.mgr.set_active_theme("light", persist=False)
        dlg = ThemeEditorDialog(self.mgr.get_theme("dark"), theme_manager=self.mgr)
        dlg._on_basic_color_changed("accent", "#ff00aa")
        self.assertEqual(self.mgr.get_active_theme().tokens["accent"], "#ff00aa")
        dlg.reject()
        self.assertEqual(self.mgr.get_active_theme_id(), "light")
        dlg.deleteLater()

    def test_workspaces_quick_collapse_library_modes_and_theme_independence(self):
        settings = QSettings("TileSetMapMaker", "TileSetMapMaker")
        settings.clear()
        win = MainWindow()
        try:
            win.resize(1600, 900)
            win.show()
            self.app.processEvents()

            # Built-in Workspaces
            win.apply_layout_preset("painting")
            self.app.processEvents()
            self.assertTrue(win.layer_dock.isHidden())
            self.assertTrue(win.tileset_preview_dock.isVisible())
            self.assertTrue(win._collapsed_dock_bar.isVisible())

            win.apply_layout_preset("asset_management")
            self.app.processEvents()
            self.assertEqual(win.tileset_palette._library_view_mode, "grid")
            self.assertTrue(win.properties_dock.isVisible())

            win.apply_layout_preset("standard")
            self.app.processEvents()
            self.assertTrue(win.layer_dock.isVisible())
            self.assertTrue(win.minimap_dock.isVisible())

            # Theme switching must NOT reset layout, window size, or canvas zoom
            zoom_before = win.canvas.zoom
            size_before = win.size()
            for tid in ("light", "high_contrast", "forest_adventure", "dark"):
                win._theme_manager.set_active_theme(tid, persist=False)
                self.app.processEvents()
            self.assertEqual(win.canvas.zoom, zoom_before)
            self.assertEqual(win.size(), size_before)

            # Status diagnostics toggle
            win._toggle_status_diagnostics(True)
            self.assertTrue(win.lbl_status_performance.isVisible())
            win._toggle_status_diagnostics(False)
            self.assertFalse(win.lbl_status_performance.isVisible())

            # Multi-resolution stability + edit mode must not expand window
            for w, h in ((1280, 720), (1366, 768), (1920, 1080)):
                win.resize(w, h)
                self.app.processEvents()
                win.toolbar_manager.set_edit_mode(True)
                self.app.processEvents()
                self.assertLessEqual(win.width(), w)
                win.toolbar_manager.set_edit_mode(False)
                self.app.processEvents()

            # Geometry regression assertions (single unified dynamic toolbar):
            self.assertFalse(hasattr(win, "secondary_toolbar"))
            win.resize(1920, 1080)
            for _ in range(10):
                self.app.processEvents()
            self.assertLessEqual(win.toolbar.height(), 42)

            win.resize(1280, 720)
            for _ in range(10):
                self.app.processEvents()
            self.assertGreater(win.toolbar.height(), 42)
            self.assertLessEqual(win.toolbar.height(), 84)

            # Legacy 2-toolbar config migrates all categories into single main toolbar
            legacy_cfg = {
                "secondary_toolbar_visible": True,
                "categories": [
                    {"id": "project", "toolbar_id": "main", "visible": True, "items": ["new", "open", "save", "export"]},
                    {"id": "paths", "toolbar_id": "secondary", "visible": True, "items": ["path_gen_dialog"]},
                ],
            }
            win.toolbar_manager.apply_layout(legacy_cfg)
            self.assertEqual(win.toolbar_manager.categories["paths"].toolbar_id, "main")
            self.assertIn("paths", win.toolbar.category_widgets)

            # 2. Layers panel has no horizontal scrollbar at standard width
            self.assertFalse(win.layer_panel.tree_widget.horizontalScrollBar().isVisible())

            # 3. Floating HUD is off by default (no duplication with status bar)
            self.assertFalse(win.canvas.show_hud)

            # 4. Tileset Preview centers & fits, and preserves manual zoom on resize
            from PIL import Image
            from tileset_map_maker.models.asset import AssetType, TilesetConfig
            ts_path = os.path.join(self._tmp.name, "geom_sheet.png")
            Image.new("RGBA", (256, 192), (80, 160, 80, 255)).save(ts_path)
            asset, _, _ = win.asset_manager.import_single_file(
                ts_path, target_category_path="Terrain", force_asset_type=AssetType.TILESET
            )
            asset.tileset_config = TilesetConfig(tile_width=32, tile_height=32)
            win.tileset_palette.set_active_asset(asset)
            for _ in range(5):
                self.app.processEvents()
            tc = win.tileset_palette.canvas
            self.assertGreater(tc.zoom, 0.05)
            self.assertGreaterEqual(tc.pan_offset.x(), 0.0)
            self.assertGreaterEqual(tc.pan_offset.y(), 0.0)
            tc.set_zoom(2.0)
            win.resize(1440, 860)
            for _ in range(5):
                self.app.processEvents()
            self.assertAlmostEqual(tc.zoom, 2.0, places=2)
        finally:
            win.close()
            win.deleteLater()
            settings.clear()

    def test_custom_accent_hex_rgb_contrast_and_theme_preservation(self):
        from tileset_map_maker.ui.theme_manager import parse_user_color, apply_accent_override
        self.assertEqual(parse_user_color("#FF5500"), "#ff5500")
        self.assertEqual(parse_user_color("#0f8"), "#00ff88")
        self.assertEqual(parse_user_color("rgb(16, 185, 129)"), "#10b981")
        self.assertEqual(parse_user_color("244, 63, 94"), "#f43f5e")
        self.assertIsNone(parse_user_color("not-a-color"))

        # Very bright yellow accent -> black icon/text contrast automatically
        bright = apply_accent_override(self.mgr.get_theme("dark"), "#ffff00")
        self.assertEqual(bright.tokens["accent"], "#ffff00")
        self.assertEqual(bright.tokens["icon_active"], "#000000")
        # Built-in dark theme must NOT be mutated
        self.assertEqual(self.mgr.get_theme("dark").tokens["accent"], "#3b82f6")

        # Very dark accent -> white icon/text contrast automatically
        dark_acc = apply_accent_override(self.mgr.get_theme("light"), "#111111")
        self.assertEqual(dark_acc.tokens["icon_active"], "#ffffff")

        # Switching themes preserves custom accent
        self.mgr.set_accent_override("custom", "#e11d48", persist=False)
        for tid in ("dark", "light", "high_contrast", "forest_adventure"):
            eff = self.mgr.set_active_theme(tid, persist=False)
            self.assertEqual(eff.tokens["accent"], "#e11d48")
        # Reset back to theme accent
        eff = self.mgr.set_accent_override("theme", persist=False)
        self.assertEqual(eff.tokens["accent"], self.mgr.get_theme("forest_adventure").tokens["accent"])

    def test_ui_font_size_scaling_and_preferences_cancel_rollback(self):
        from tileset_map_maker.ui.dialogs.preferences_dialog import PreferencesDialog
        from tileset_map_maker.ui.theme_manager import get_theme_manager

        settings = QSettings("TileSetMapMaker", "TileSetMapMaker")
        settings.clear()
        gm = get_theme_manager()
        gm.set_active_theme("dark", persist=True)
        gm.set_accent_override("theme", persist=True)
        gm.set_ui_font_size(10, persist=True)

        dlg = PreferencesDialog()
        try:
            # Live preview changes accent + font size + theme
            dlg._apply_quick_accent("#10b981")
            dlg.spin_font_size.setValue(16)
            self.app.processEvents()

            self.assertEqual(gm.get_accent_mode(), "custom")
            self.assertEqual(gm.get_custom_accent(), "#10b981")
            self.assertEqual(gm.get_ui_font_size(), 16)
            self.assertEqual(self.app.font().pointSize(), 16)
            self.assertIn("font-size: 19px;", self.app.styleSheet())
            self.assertIn("#10b981", self.app.styleSheet())

            # Cancel MUST roll back ALL changes cleanly
            dlg.reject()
            self.app.processEvents()
            self.assertEqual(gm.get_accent_mode(), "theme")
            self.assertEqual(gm.get_ui_font_size(), 10)
            self.assertEqual(self.app.font().pointSize(), 10)
            self.assertIn("font-size: 12px;", self.app.styleSheet())
        finally:
            dlg.deleteLater()

        # Now verify Save & Apply persists across settings reload
        dlg2 = PreferencesDialog()
        try:
            dlg2._apply_quick_accent("#8b5cf6")
            dlg2.spin_font_size.setValue(13)
            dlg2._save_and_accept()
            self.app.processEvents()
            self.assertEqual(gm.get_accent_mode(), "custom")
            self.assertEqual(gm.get_custom_accent(), "#8b5cf6")
            self.assertEqual(gm.get_ui_font_size(), 13)
            # Reload fresh ThemeManager from QSettings
            fresh = ThemeManager(storage_path=self._storage)
            self.assertEqual(fresh.get_accent_mode(), "custom")
            self.assertEqual(fresh.get_custom_accent(), "#8b5cf6")
            self.assertEqual(fresh.get_ui_font_size(), 13)
        finally:
            dlg2.deleteLater()
            gm.set_accent_override("theme", persist=True)
            gm.set_ui_font_size(10, persist=True)
            settings.clear()


if __name__ == "__main__":
    unittest.main()
