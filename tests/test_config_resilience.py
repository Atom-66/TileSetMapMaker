# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import glob
import json
import os
import shutil
import tempfile
import unittest

from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QApplication
from PIL import Image

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.config_manager import ConfigManager, get_default_config
from tileset_map_maker.core.localization import get_localization
from tileset_map_maker.models.asset import AssetType, TilesetConfig
from tileset_map_maker.ui.main_window import MainWindow


def _write_png(path, size=(64, 64), color=(20, 120, 60, 255)):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new("RGBA", size, color=color).save(path)


class ConfigCorruptionRecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="tmm_cfg_resilience_")
        self.config_path = os.path.join(self.temp_dir, "app_config.json")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _backups(self):
        return sorted(glob.glob(self.config_path + ".corrupt-*.bak"))

    def test_corrupt_json_creates_backup_and_falls_back_to_defaults(self):
        corrupt_payload = '{"app_settings": {"language": "pl", "show_grid": false}, "tileset_library": {'
        with open(self.config_path, "w", encoding="utf-8") as f:
            f.write(corrupt_payload)

        with self.assertLogs("ConfigManager", level="ERROR") as logs:
            cfg = ConfigManager(config_path=self.config_path)

        self.assertTrue(cfg.config_load_recovered)
        self.assertTrue(cfg.config_load_error)
        self.assertTrue(any("corrupt" in line.lower() or "error" in line.lower() for line in logs.output))

        backups = self._backups()
        self.assertEqual(len(backups), 1)
        self.assertEqual(cfg.corrupt_backup_path, backups[0])
        with open(backups[0], "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), corrupt_payload)

        defaults = get_default_config()
        self.assertEqual(cfg.get_app_setting("language"), defaults["app_settings"]["language"])
        self.assertEqual(cfg.get_app_setting("show_grid"), defaults["app_settings"]["show_grid"])

        # The next save writes a valid config and must keep the corrupt backup intact.
        self.assertTrue(cfg.save())
        with open(self.config_path, "r", encoding="utf-8") as f:
            saved = json.load(f)
        self.assertIsInstance(saved, dict)
        with open(backups[0], "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), corrupt_payload)

        # Reloading the repaired file is clean (no new backup, no recovery flag).
        cfg2 = ConfigManager(config_path=self.config_path)
        self.assertFalse(cfg2.config_load_recovered)
        self.assertEqual(len(self._backups()), 1)

    def test_non_dict_root_is_backed_up_and_replaced_with_defaults(self):
        payload = "[1, 2, 3]"
        with open(self.config_path, "w", encoding="utf-8") as f:
            f.write(payload)

        cfg = ConfigManager(config_path=self.config_path)
        self.assertTrue(cfg.config_load_recovered)
        self.assertIn("list", cfg.config_load_error)
        backups = self._backups()
        self.assertEqual(len(backups), 1)
        with open(backups[0], "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), payload)
        self.assertEqual(cfg.get_app_settings(), get_default_config()["app_settings"])

    def test_save_never_overwrites_corrupt_file_without_backup(self):
        # Manager is created when no config exists, then the file becomes corrupt externally.
        cfg = ConfigManager(config_path=self.config_path)
        self.assertFalse(cfg.config_load_recovered)
        corrupt_payload = "{not valid json"
        with open(self.config_path, "w", encoding="utf-8") as f:
            f.write(corrupt_payload)

        self.assertTrue(cfg.save())
        backups = self._backups()
        self.assertEqual(len(backups), 1)
        with open(backups[0], "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), corrupt_payload)
        with open(self.config_path, "r", encoding="utf-8") as f:
            json.load(f)

    def test_valid_config_loads_unchanged_without_backup(self):
        valid = {
            "version": 2,
            "app_settings": {"language": "pl", "show_grid": False},
            "import_settings": {"default_tile_width": 48},
        }
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(valid, f)

        cfg = ConfigManager(config_path=self.config_path)
        self.assertFalse(cfg.config_load_recovered)
        self.assertEqual(cfg.corrupt_backup_path, None)
        self.assertEqual(self._backups(), [])
        self.assertEqual(cfg.get_app_setting("language"), "pl")
        self.assertFalse(cfg.get_app_setting("show_grid"))
        self.assertEqual(cfg.get_import_settings()["default_tile_width"], 48)
        self.assertTrue(cfg.save())
        self.assertEqual(self._backups(), [])

    def test_main_window_shows_recovery_banner(self):
        with open(self.config_path, "w", encoding="utf-8") as f:
            f.write('{"app_settings": ')
        localization = get_localization()
        original_language = localization.get_language()
        localization.set_language("en", persist=False)
        try:
            cfg = ConfigManager(config_path=self.config_path)
            settings = QSettings(
                os.path.join(self.temp_dir, "settings.ini"),
                QSettings.Format.IniFormat,
            )
            settings.setValue("onboarding_completed", True)
            window = MainWindow(config_manager=cfg, settings=settings)
            try:
                self.assertFalse(window.notification_banner.isHidden())
                self.assertIn(os.path.basename(cfg.corrupt_backup_path),
                              window.notification_banner.label.text())
            finally:
                window.close()
        finally:
            localization.set_language(original_language, persist=False)


class TilesetLibraryMissingFileResilienceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="tmm_lib_resilience_")
        self.config_path = os.path.join(self.temp_dir, "app_config.json")
        self.sample_png = os.path.join(self.temp_dir, "sheet.png")
        _write_png(self.sample_png, size=(64, 32))

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _make_manager_with_asset(self):
        cfg = ConfigManager(config_path=self.config_path)
        mgr = AssetManager()
        mgr.category_tree.add_category_path("Swiat/Lasy")
        asset, _, err = mgr.import_single_file(
            self.sample_png,
            target_category_path="Swiat/Lasy",
            force_asset_type=AssetType.TILESET,
        )
        self.assertIsNotNone(asset, err)
        asset.tileset_config = TilesetConfig(tile_width=16, tile_height=16, margin_x=2)
        self.assertTrue(cfg.save_tileset_library(mgr, active_asset_id=asset.id,
                                                expanded_folders=["Swiat", "Swiat/Lasy"]))
        return cfg, mgr, asset

    def test_missing_file_entry_survives_restore_save_and_reload(self):
        cfg, mgr, asset = self._make_manager_with_asset()
        asset_id = asset.id
        os.remove(self.sample_png)
        self.assertFalse(os.path.exists(self.sample_png))

        # First restart: entry stays registered as missing with metadata and folder preserved.
        fresh = AssetManager()
        active_id, expanded = cfg.restore_tileset_library(fresh)
        self.assertEqual(active_id, asset_id)
        self.assertIn("Swiat/Lasy", expanded)
        restored = fresh.get_asset(asset_id)
        self.assertIsNotNone(restored)
        self.assertTrue(restored.file_info.get("missing"))
        self.assertEqual(restored.category_path, "Swiat/Lasy")
        self.assertEqual(restored.tileset_config.tile_width, 16)
        self.assertEqual(restored.tileset_config.margin_x, 2)
        self.assertEqual(restored.width, 64)
        self.assertEqual(restored.height, 32)
        self.assertIn(restored, fresh.get_missing_assets())
        node = fresh.category_tree.get_node("Swiat/Lasy")
        self.assertIsNotNone(node)
        self.assertIn(asset_id, node.asset_ids)

        # Saving the restored library must not drop the missing entry.
        self.assertTrue(cfg.save_tileset_library(fresh, active_asset_id=asset_id,
                                                expanded_folders=expanded))

        # Reload from disk with a new ConfigManager: still present as missing.
        cfg2 = ConfigManager(config_path=self.config_path)
        second = AssetManager()
        active_id2, _ = cfg2.restore_tileset_library(second)
        self.assertEqual(active_id2, asset_id)
        restored2 = second.get_asset(asset_id)
        self.assertIsNotNone(restored2)
        self.assertTrue(restored2.file_info.get("missing"))
        self.assertEqual(restored2.name, "sheet")
        self.assertEqual(len(second.get_missing_assets()), 1)

        # Relinking works and clears the missing state.
        new_png = os.path.join(self.temp_dir, "relocated", "sheet.png")
        _write_png(new_png, size=(64, 32))
        self.assertTrue(second.relink_asset(asset_id, new_png))
        relinked = second.get_asset(asset_id)
        self.assertEqual(relinked.file_path, os.path.abspath(new_png))
        self.assertFalse(relinked.file_info.get("missing"))
        self.assertEqual(second.get_missing_assets(), [])
        self.assertIn(asset_id, second.category_tree.get_node("Swiat/Lasy").asset_ids)

        # Library with the relinked file persists normally.
        self.assertTrue(cfg2.save_tileset_library(second, active_asset_id=asset_id,
                                                 expanded_folders=["Swiat/Lasy"]))
        cfg3 = ConfigManager(config_path=self.config_path)
        third = AssetManager()
        third_active, _ = cfg3.restore_tileset_library(third)
        self.assertEqual(third_active, asset_id)
        self.assertEqual(third.get_missing_assets(), [])
        self.assertEqual(third.get_asset(asset_id).tileset_config.tile_width, 16)

    def test_existing_file_entry_is_not_marked_missing(self):
        cfg, mgr, asset = self._make_manager_with_asset()
        fresh = AssetManager()
        cfg.restore_tileset_library(fresh)
        restored = fresh.get_asset(asset.id)
        self.assertIsNotNone(restored)
        self.assertFalse(restored.file_info.get("missing"))
        self.assertEqual(fresh.get_missing_assets(), [])


if __name__ == "__main__":
    unittest.main()
