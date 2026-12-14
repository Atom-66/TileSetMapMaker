# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.config_manager import (
    ConfigManager,
    DEFAULT_MAP_TILE_HEIGHT,
    DEFAULT_MAP_TILE_PRESETS,
    DEFAULT_MAP_TILE_SIZE_MAX,
    DEFAULT_MAP_TILE_SIZE_MIN,
    DEFAULT_MAP_TILE_WIDTH,
)
from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.project_io import ProjectIO
from tileset_map_maker.core.render_engine import RenderEngine
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui.dialogs.map_settings_dialog import MapSettingsDialog, NewMapDialog
from tileset_map_maker.ui.dialogs.preferences_dialog import PreferencesDialog


class TestDefaultMapTileSize(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication(sys.argv[:1])

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.config_path = os.path.join(self._tmpdir.name, "app_config.json")

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_factory_default_is_32x32(self) -> None:
        cfg = ConfigManager(config_path=self.config_path)
        self.assertEqual(
            cfg.get_default_map_tile_size(),
            (DEFAULT_MAP_TILE_WIDTH, DEFAULT_MAP_TILE_HEIGHT),
        )
        self.assertEqual(cfg.get_default_map_tile_size(), (32, 32))

    def test_persistence_across_restart_and_clamping(self) -> None:
        cfg1 = ConfigManager(config_path=self.config_path)
        self.assertTrue(cfg1.set_default_map_tile_size(48, 48))

        # Re-open from disk (simulated restart)
        cfg2 = ConfigManager(config_path=self.config_path)
        self.assertEqual(cfg2.get_default_map_tile_size(), (48, 48))

        # Rectangular preset 32x48
        cfg2.set_default_map_tile_size(32, 48)
        cfg3 = ConfigManager(config_path=self.config_path)
        self.assertEqual(cfg3.get_default_map_tile_size(), (32, 48))

        # Clamping out-of-range values
        cfg3.set_default_map_tile_size(1, 9999)
        self.assertEqual(
            cfg3.get_default_map_tile_size(),
            (DEFAULT_MAP_TILE_SIZE_MIN, DEFAULT_MAP_TILE_SIZE_MAX),
        )

    def test_independent_from_tileset_import_defaults(self) -> None:
        cfg = ConfigManager(config_path=self.config_path)
        cfg.set_default_map_tile_size(48, 48)
        cfg.set_import_settings(tile_width=16, tile_height=24)

        reloaded = ConfigManager(config_path=self.config_path)
        self.assertEqual(reloaded.get_default_map_tile_size(), (48, 48))
        imp = reloaded.get_import_settings()
        self.assertEqual((imp["default_tile_width"], imp["default_tile_height"]), (16, 24))

    def test_preferences_dialog_presets_and_custom_roundtrip(self) -> None:
        cfg = ConfigManager(config_path=self.config_path)
        dlg = PreferencesDialog(config_manager=cfg)
        try:
            # Verify all required presets + Custom are present
            preset_values = [
                dlg.combo_tile_size.itemData(i)
                for i in range(dlg.combo_tile_size.count())
            ]
            for pw, ph in DEFAULT_MAP_TILE_PRESETS:
                self.assertIn(f"{pw}x{ph}", preset_values)
            self.assertIn("custom", preset_values)

            # Select 48x48 and accept
            idx_48 = dlg.combo_tile_size.findData("48x48")
            self.assertGreaterEqual(idx_48, 0)
            dlg.combo_tile_size.setCurrentIndex(idx_48)
            self.assertFalse(dlg.custom_tile_size_widget.isVisible())
            dlg._save_and_accept()
        finally:
            dlg.close()

        cfg_after = ConfigManager(config_path=self.config_path)
        self.assertEqual(cfg_after.get_default_map_tile_size(), (48, 48))

        # Now pick Custom 40x56 and verify reload shows Custom
        dlg2 = PreferencesDialog(config_manager=cfg_after)
        try:
            idx_custom = dlg2.combo_tile_size.findData("custom")
            dlg2.combo_tile_size.setCurrentIndex(idx_custom)
            dlg2.spin_default_map_tile_w.setValue(40)
            dlg2.spin_default_map_tile_h.setValue(56)
            dlg2._save_and_accept()
        finally:
            dlg2.close()

        cfg_custom = ConfigManager(config_path=self.config_path)
        self.assertEqual(cfg_custom.get_default_map_tile_size(), (40, 56))

        dlg3 = PreferencesDialog(config_manager=cfg_custom)
        try:
            self.assertEqual(dlg3.combo_tile_size.currentData(), "custom")
            self.assertEqual(dlg3.get_selected_default_map_tile_size(), (40, 56))
        finally:
            dlg3.close()

    def test_existing_open_map_and_saved_tmmap_not_mutated_by_global_default(self) -> None:
        cfg = ConfigManager(config_path=self.config_path)
        cfg.set_default_map_tile_size(32, 32)

        # Create and save a 16x16 project
        am = AssetManager()
        proj_16 = Project(name="Old16", map_width=10, map_height=8, tile_size=16)
        tmmap_path = os.path.join(self._tmpdir.name, "old16.tmmap")
        self.assertTrue(ProjectIO.save_project(proj_16, am, tmmap_path))

        # Change global default to 48x48
        cfg.set_default_map_tile_size(48, 48)

        # Open map in memory must remain 16x16
        self.assertEqual((proj_16.tile_width, proj_16.tile_height), (16, 16))

        # Re-loading saved .tmmap must keep 16x16 despite 48x48 global default
        am2 = AssetManager()
        loaded = ProjectIO.load_project(tmmap_path, am2)
        self.assertIsNotNone(loaded)
        self.assertEqual((loaded.tile_width, loaded.tile_height), (16, 16))
        self.assertEqual(loaded.tile_size, 16)

        # Legacy dict without tile_width/tile_height also loads cleanly
        legacy_dict = {
            "version": "2.0",
            "name": "Legacy",
            "map_width": 12,
            "map_height": 10,
            "tile_size": 24,
            "layers": [],
        }
        legacy_proj = Project.from_dict(legacy_dict)
        self.assertEqual((legacy_proj.tile_width, legacy_proj.tile_height), (24, 24))

    def test_manual_override_in_new_map_and_map_settings_keeps_global_default(self) -> None:
        cfg = ConfigManager(config_path=self.config_path)
        cfg.set_default_map_tile_size(48, 48)

        def_tw, def_th = cfg.get_default_map_tile_size()
        new_dlg = NewMapDialog(
            default_name="Dungeon",
            default_tile_width=def_tw,
            default_tile_height=def_th,
        )
        try:
            # Pre-filled with global default 48x48
            self.assertEqual(new_dlg.get_values()[3:], (48, 48))
            # User overrides to 32x48 for this map only
            idx_rect = new_dlg.combo_tile_size.findData("32x48")
            new_dlg.combo_tile_size.setCurrentIndex(idx_rect)
            name, w, h, tw, th = new_dlg.get_values()
            self.assertEqual((name, w, h, tw, th), ("Dungeon", 30, 20, 32, 48))
        finally:
            new_dlg.close()

        # Global default must remain untouched (48x48)
        self.assertEqual(cfg.get_default_map_tile_size(), (48, 48))

        # MapSettingsDialog edits map without mutating global default
        proj = Project(map_width=10, map_height=10, tile_size=32, tile_width=32, tile_height=48)
        re = RenderEngine(AssetManager())
        self.assertEqual(re.get_map_dimensions_px(proj), (320, 480))

        ms_dlg = MapSettingsDialog(proj)
        try:
            self.assertEqual(ms_dlg._selected_tile_dimensions(), (32, 48))
            idx_64 = ms_dlg.combo_tile_size.findData("64x64")
            ms_dlg.combo_tile_size.setCurrentIndex(idx_64)
            ms_dlg._save_settings()
        finally:
            ms_dlg.close()

        self.assertEqual((proj.tile_width, proj.tile_height), (64, 64))
        self.assertEqual(cfg.get_default_map_tile_size(), (48, 48))

    def test_main_window_startup_and_new_project_use_default_map_tile_size(self) -> None:
        from tileset_map_maker.ui.main_window import MainWindow

        prev_env = os.environ.get("TILESET_CONFIG_DIR")
        os.environ["TILESET_CONFIG_DIR"] = self._tmpdir.name
        try:
            # Persist 48x48 before launching MainWindow
            pre_cfg = ConfigManager()
            pre_cfg.set_default_map_tile_size(48, 48)

            win = MainWindow()
            try:
                self.assertEqual((win.project.tile_width, win.project.tile_height), (48, 48))
                self.assertEqual(win.project.tile_size, 48)

                # Changing global default must NOT mutate already open map
                win.config_manager.set_default_map_tile_size(64, 64)
                self.assertEqual((win.project.tile_width, win.project.tile_height), (48, 48))

                # New project picks up the updated 64x64 global default
                win.project.is_modified = False
                win.new_project()
                self.assertEqual((win.project.tile_width, win.project.tile_height), (64, 64))
            finally:
                win.close()
        finally:
            if prev_env is None:
                os.environ.pop("TILESET_CONFIG_DIR", None)
            else:
                os.environ["TILESET_CONFIG_DIR"] = prev_env


if __name__ == "__main__":
    unittest.main()
