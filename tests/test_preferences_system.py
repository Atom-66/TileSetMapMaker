# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import json
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.config_manager import (
    APP_SETTING_SCHEMA,
    ConfigManager,
    validate_app_setting,
)
from tileset_map_maker.ui.dialogs.preferences_dialog import PreferencesDialog
from tileset_map_maker.ui.main_window import MainWindow


class _FakeQSettings:
    def __init__(self, values: dict):
        self._values = dict(values)

    def contains(self, key: str) -> bool:
        return key in self._values

    def value(self, key: str, default=None, type=None):
        val = self._values.get(key, default)
        if type is bool:
            return bool(val)
        if type is int:
            return int(val)
        return val


class TestPreferencesSystem(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication(sys.argv[:1])

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.config_path = os.path.join(self._tmpdir.name, "app_config.json")

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_schema_validation_sanitizes_corrupt_and_legacy_values(self) -> None:
        self.assertEqual(validate_app_setting("rotation_step", "45°"), 45)
        self.assertEqual(validate_app_setting("rotation_step", "invalid"), 90)
        self.assertEqual(validate_app_setting("brush_size", 999), 10)
        self.assertEqual(validate_app_setting("brush_size", -5), 1)
        self.assertEqual(validate_app_setting("default_map_bg_color", "not-a-color"), "#22242a")
        self.assertEqual(validate_app_setting("default_map_bg_color", "#112233"), "#112233")
        self.assertEqual(validate_app_setting("right_click_action", "unknown"), "erase")
        self.assertEqual(validate_app_setting("mouse_wheel_mode", "scroll"), "scroll")
        self.assertEqual(validate_app_setting("undo_history_limit", 5), 10)
        self.assertEqual(validate_app_setting("tile_cache_limit_mb", 4096), 1024)

        # Corrupt JSON values on disk are safely sanitized on load
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "version": 1,
                    "app_settings": {
                        "brush_size": "broken",
                        "grid_opacity": 999,
                        "autosave_interval": 77,
                        "default_layer_count": 0,
                    },
                },
                f,
            )
        cfg = ConfigManager(config_path=self.config_path)
        self.assertEqual(cfg.get_app_setting("brush_size"), 1)
        self.assertEqual(cfg.get_app_setting("grid_opacity"), 100)
        self.assertEqual(cfg.get_app_setting("autosave_interval"), 3)
        self.assertEqual(cfg.get_app_setting("default_layer_count"), 1)

    def test_legacy_qsettings_migration_runs_once(self) -> None:
        cfg = ConfigManager(config_path=self.config_path)
        fake_qs = _FakeQSettings(
            {
                "grid_opacity": 65,
                "show_grid": False,
                "show_hud": True,
                "render_checkerboard": False,
                "rot_step_idx": 1,
                "snap_default": True,
                "autosave_interval_idx": 2,
            }
        )
        self.assertTrue(cfg.migrate_from_qsettings(fake_qs))
        self.assertEqual(cfg.get_app_setting("grid_opacity"), 65)
        self.assertFalse(cfg.get_app_setting("show_grid"))
        self.assertTrue(cfg.get_app_setting("show_hud"))
        self.assertFalse(cfg.get_app_setting("checkerboard"))
        self.assertEqual(cfg.get_app_setting("rotation_step"), 45)
        self.assertTrue(cfg.get_app_setting("snap_default"))
        self.assertEqual(cfg.get_app_setting("autosave_interval"), 5)

        # Second call is a no-op
        self.assertFalse(cfg.migrate_from_qsettings(fake_qs))

    def test_preferences_dialog_full_roundtrip_search_and_reset(self) -> None:
        cfg = ConfigManager(config_path=self.config_path)
        # Seed a user library entry to ensure reset NEVER deletes user assets
        cfg.config_data["tileset_library"]["assets"] = [{"id": "keep-me", "name": "HeroTiles"}]
        cfg.save()

        dlg = PreferencesDialog(config_manager=cfg)
        try:
            # Verify cross-category search filters sidebar cleanly
            dlg.edit_settings_search.setText("Undo/Redo")
            visible_rows = [
                i for i in range(dlg.category_list.count())
                if not dlg.category_list.item(i).isHidden()
            ]
            self.assertIn(2, visible_rows)  # Tools category
            dlg.edit_settings_search.clear()

            # Modify settings across multiple categories (including previously broken ones!)
            dlg.spin_brush_size.setValue(4)
            dlg.spin_eraser_size.setValue(3)
            dlg.slider_grid_opacity.setValue(70)
            dlg.chk_show_grid.setChecked(False)
            dlg.chk_show_hud.setChecked(True)
            dlg.chk_checkerboard.setChecked(False)
            dlg.chk_snap_default.setChecked(True)
            dlg.combo_rot_step.setCurrentIndex(dlg.combo_rot_step.findData(45))
            dlg.combo_rmb_action.setCurrentIndex(dlg.combo_rmb_action.findData("pan"))
            dlg.combo_wheel_mode.setCurrentIndex(dlg.combo_wheel_mode.findData("scroll"))
            dlg.spin_zoom_speed.setValue(25)
            dlg.spin_undo_limit.setValue(200)
            dlg.spin_default_map_width.setValue(64)
            dlg.spin_default_map_height.setValue(48)
            dlg.spin_default_layer_count.setValue(3)
            dlg.spin_tile_cache_mb.setValue(256)
            dlg.chk_project_backup.setChecked(True)
            dlg.spin_project_backup_max.setValue(7)
            dlg.chk_update_show_notifications.setChecked(False)

            applied_signals = []
            dlg.preferences_applied.connect(lambda d: applied_signals.append(d))
            dlg._apply_without_closing()
            self.assertEqual(len(applied_signals), 1)
        finally:
            dlg.close()

        # Reload from disk and verify persistence
        cfg2 = ConfigManager(config_path=self.config_path)
        self.assertEqual(cfg2.get_app_setting("brush_size"), 4)
        self.assertEqual(cfg2.get_app_setting("eraser_size"), 3)
        self.assertEqual(cfg2.get_app_setting("grid_opacity"), 70)
        self.assertFalse(cfg2.get_app_setting("show_grid"))
        self.assertTrue(cfg2.get_app_setting("show_hud"))
        self.assertFalse(cfg2.get_app_setting("checkerboard"))
        self.assertTrue(cfg2.get_app_setting("snap_default"))
        self.assertEqual(cfg2.get_app_setting("rotation_step"), 45)
        self.assertEqual(cfg2.get_app_setting("right_click_action"), "pan")
        self.assertEqual(cfg2.get_app_setting("mouse_wheel_mode"), "scroll")
        self.assertEqual(cfg2.get_app_setting("zoom_speed"), 25)
        self.assertEqual(cfg2.get_app_setting("undo_history_limit"), 200)
        self.assertEqual(cfg2.get_app_setting("default_map_width"), 64)
        self.assertEqual(cfg2.get_app_setting("default_map_height"), 48)
        self.assertEqual(cfg2.get_app_setting("default_layer_count"), 3)
        self.assertEqual(cfg2.get_app_setting("tile_cache_limit_mb"), 256)
        self.assertTrue(cfg2.get_app_setting("project_backup_enabled"))
        self.assertEqual(cfg2.get_app_setting("project_backup_max_count"), 7)
        self.assertFalse(cfg2.get_app_setting("update_show_notifications"))

        # Export & import preferences into a fresh config
        export_path = os.path.join(self._tmpdir.name, "exported_prefs.json")
        self.assertTrue(cfg2.export_preferences(export_path))
        cfg3 = ConfigManager(config_path=os.path.join(self._tmpdir.name, "fresh.json"))
        self.assertTrue(cfg3.import_preferences(export_path))
        self.assertEqual(cfg3.get_app_setting("brush_size"), 4)
        self.assertEqual(cfg3.get_app_setting("default_map_width"), 64)

        # Reset category ("tools") resets tools only, keeps maps_projects & user assets!
        cfg2.reset_category("tools")
        self.assertEqual(cfg2.get_app_setting("brush_size"), 1)
        self.assertEqual(cfg2.get_app_setting("rotation_step"), 90)
        self.assertEqual(cfg2.get_app_setting("default_map_width"), 64)
        self.assertEqual(len(cfg2.config_data["tileset_library"]["assets"]), 1)

        # Reset all restores factory defaults while STILL preserving tileset library!
        cfg2.reset_all_app_settings()
        self.assertEqual(cfg2.get_app_setting("default_map_width"), 30)
        self.assertEqual(cfg2.get_app_setting("grid_opacity"), 35)
        self.assertEqual(len(cfg2.config_data["tileset_library"]["assets"]), 1)

    def test_main_window_wires_all_fixed_and_new_preferences(self) -> None:
        prev_env = os.environ.get("TILESET_CONFIG_DIR")
        os.environ["TILESET_CONFIG_DIR"] = self._tmpdir.name
        try:
            pre_cfg = ConfigManager()
            pre_cfg.update_app_settings(
                {
                    "default_map_tile_width": 48,
                    "default_map_tile_height": 48,
                    "default_map_width": 40,
                    "default_map_height": 25,
                    "default_layer_count": 3,
                    "show_grid": False,
                    "grid_opacity": 80,
                    "show_hud": True,
                    "checkerboard": False,
                    "brush_size": 5,
                    "rotation_step": 45,
                    "snap_default": True,
                    "right_click_action": "eyedropper",
                    "mouse_wheel_mode": "scroll",
                    "zoom_speed": 30,
                    "undo_history_limit": 150,
                    "autosave_interval": 5,
                    "tile_cache_limit_mb": 256,
                    "default_canvas_zoom": 150,
                    "_qsettings_migrated": True,
                }
            )

            win = MainWindow()
            try:
                self.assertEqual((win.project.tile_width, win.project.tile_height), (48, 48))
                self.assertEqual((win.project.map_width, win.project.map_height), (40, 25))
                self.assertEqual(len(win.project.layers), 3)
                self.assertFalse(win.canvas.show_grid)
                self.assertTrue(win.canvas.show_hud)
                self.assertFalse(win.canvas.show_checkerboard)
                self.assertEqual(win.canvas.grid_color.alpha(), int(80 * 255 / 100))
                self.assertEqual(win.canvas.tool_context.brush_settings.brush_size, 5)
                self.assertEqual(win.canvas.tool_context.rotation_step, 45)
                self.assertTrue(win.canvas.tool_context.snap_to_grid)
                self.assertEqual(win.canvas.right_click_action, "eyedropper")
                self.assertEqual(win.canvas.mouse_wheel_mode, "scroll")
                self.assertEqual(win.canvas.zoom_speed, 30)
                self.assertEqual(win.history_manager.max_history, 150)
                self.assertEqual(win.autosave_manager.interval_ms, 5 * 60 * 1000)
                self.assertEqual(win.render_engine._tile_cache_limit_bytes, 256 * 1024 * 1024)
                self.assertAlmostEqual(win.canvas.zoom, 1.5, places=2)
            finally:
                win.close()
        finally:
            if prev_env is None:
                os.environ.pop("TILESET_CONFIG_DIR", None)
            else:
                os.environ["TILESET_CONFIG_DIR"] = prev_env


if __name__ == "__main__":
    unittest.main()
