# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import json
import os
import subprocess
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.config_manager import ConfigManager
from tileset_map_maker.core.localization import get_localization, init_localization
from tileset_map_maker.ui.dialogs.preferences_dialog import PreferencesDialog


def _spawn_check_language(config_dir: str, os_lang: str) -> str:
    """Starts a fresh Python subprocess to verify language loaded on cold app startup."""
    env = dict(os.environ)
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["TILESET_CONFIG_DIR"] = config_dir
    env["LANG"] = os_lang
    env["LC_ALL"] = os_lang
    code = (
        "import sys; "
        "from PyQt6.QtWidgets import QApplication; "
        "from tileset_map_maker.ui.main_window import MainWindow; "
        "app = QApplication(sys.argv[:1]); "
        "win = MainWindow(); "
        "lang = win.localization.get_language(); "
        "win.close(); "
        "print('LOADED_LANG=' + lang)"
    )
    res = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if res.returncode != 0:
        raise AssertionError(f"Subprocess failed ({res.returncode}): {res.stderr}")
    for line in res.stdout.splitlines():
        if line.startswith("LOADED_LANG="):
            return line.split("=", 1)[1].strip()
    raise AssertionError(f"LOADED_LANG not found in stdout: {res.stdout}\nstderr: {res.stderr}")


class TestLanguagePersistence(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication(sys.argv[:1])

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.config_dir = self._tmpdir.name
        self.config_path = os.path.join(self.config_dir, "app_config.json")

    def tearDown(self) -> None:
        init_localization(ConfigManager(config_path=self.config_path))
        get_localization().set_language("en", persist=False)
        self._tmpdir.cleanup()

    def test_fresh_install_defaults_to_english_even_on_polish_os(self) -> None:
        self.assertFalse(os.path.exists(self.config_path))
        loaded = _spawn_check_language(self.config_dir, "pl_PL.UTF-8")
        self.assertEqual(loaded, "en")

    def test_switch_pl_to_en_persists_across_full_process_restarts_on_polish_os(self) -> None:
        # Start with Polish saved in app_config.json (exact regression scenario)
        cfg = ConfigManager(config_path=self.config_path)
        cfg.update_app_settings({"language": "pl", "default_map_tile_width": 48, "default_map_tile_height": 48})
        loc = init_localization(cfg)
        self.assertEqual(loc.get_language(), "pl")

        # User opens PreferencesDialog, switches to English (triggers live preview), clicks Save
        dlg = PreferencesDialog(config_manager=cfg)
        try:
            self.assertTrue(dlg.tab_general.isAncestorOf(dlg.combo_language))
            self.assertFalse(dlg.tab_appearance.isAncestorOf(dlg.combo_language))
            self.assertEqual(dlg.combo_language.itemText(0), "English")
            self.assertEqual(dlg.combo_language.itemText(1), "Polski")

            idx_en = dlg.combo_language.findData("en")
            dlg.combo_language.setCurrentIndex(idx_en)
            # Live preview updated UI without corrupting persistence
            self.assertEqual(get_localization().get_language(), "en")
            dlg._save_and_accept()
        finally:
            dlg.close()

        # Verify on-disk config AND two consecutive fresh process restarts under pl_PL.UTF-8!
        reloaded = ConfigManager(config_path=self.config_path)
        self.assertEqual(reloaded.get_app_setting("language"), "en")
        self.assertEqual(reloaded.get_default_map_tile_size(), (48, 48))

        self.assertEqual(_spawn_check_language(self.config_dir, "pl_PL.UTF-8"), "en")
        self.assertEqual(_spawn_check_language(self.config_dir, "pl_PL.UTF-8"), "en")

    def test_switch_en_to_pl_persists_across_restart_on_english_os(self) -> None:
        cfg = ConfigManager(config_path=self.config_path)
        cfg.update_app_settings({"language": "en"})
        init_localization(cfg)

        dlg = PreferencesDialog(config_manager=cfg)
        try:
            dlg.combo_language.setCurrentIndex(dlg.combo_language.findData("pl"))
            dlg._save_and_accept()
        finally:
            dlg.close()

        self.assertEqual(_spawn_check_language(self.config_dir, "en_US.UTF-8"), "pl")

    def test_cancel_reverts_language_and_appearance_reset_preserves_language(self) -> None:
        cfg = ConfigManager(config_path=self.config_path)
        cfg.update_app_settings({"language": "pl"})
        loc = init_localization(cfg)
        self.assertEqual(loc.get_language(), "pl")

        # 1. Change language to English, then Cancel -> reverts both runtime & disk to Polish
        dlg = PreferencesDialog(config_manager=cfg)
        try:
            dlg.combo_language.setCurrentIndex(dlg.combo_language.findData("en"))
            self.assertEqual(loc.get_language(), "en")
            dlg.reject()
        finally:
            dlg.close()

        self.assertEqual(loc.get_language(), "pl")
        self.assertEqual(ConfigManager(config_path=self.config_path).get_app_setting("language"), "pl")

        # 2. Change font/theme & reset Appearance category -> language MUST remain Polish
        dlg2 = PreferencesDialog(config_manager=cfg)
        try:
            dlg2.spin_font_size.setValue(14)
            dlg2.tab_widget.setCurrentIndex(1)  # Appearance
            dlg2._on_reset_current_category()
            dlg2._save_and_accept()
        finally:
            dlg2.close()

        self.assertEqual(loc.get_language(), "pl")
        self.assertEqual(ConfigManager(config_path=self.config_path).get_app_setting("language"), "pl")

    def test_legacy_v1_config_migration_preserves_language(self) -> None:
        with open(self.config_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "version": 1,
                    "app_settings": {
                        "language": "pl",
                        "tile_size": "48x48",
                        "brush_size": 3,
                    },
                },
                f,
            )
        cfg = ConfigManager(config_path=self.config_path)
        self.assertEqual(cfg.get_app_setting("language"), "pl")
        self.assertEqual(cfg.get_app_setting("brush_size"), 3)


if __name__ == "__main__":
    unittest.main()
