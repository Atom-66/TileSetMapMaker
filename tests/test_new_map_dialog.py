# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QDialog, QMessageBox

from tileset_map_maker.ui.dialogs.map_settings_dialog import (
    NewMapDialog,
    _parse_tile_size_data,
)


class TestNewMapDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication(sys.argv[:1])

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()

    def tearDown(self) -> None:
        self._tmpdir.cleanup()

    def test_create_map_button_adds_map_with_spaces_and_unicode_tile_size(self) -> None:
        from tileset_map_maker.ui.main_window import MainWindow

        prev_env = os.environ.get("TILESET_CONFIG_DIR")
        os.environ["TILESET_CONFIG_DIR"] = self._tmpdir.name
        try:
            win = MainWindow()
            try:
                with (
                    patch.object(
                        NewMapDialog,
                        "exec",
                        return_value=QDialog.DialogCode.Accepted,
                    ),
                    patch.object(
                        NewMapDialog,
                        "get_values",
                        return_value=("Map 2", 30, 20, 32, 32),
                    ),
                ):
                    win._on_new_map_requested()

                self.assertEqual(len(win.project.maps), 2)
                created = win.project.get_active_map()
                self.assertEqual(created.name, "Map 2")
                self.assertEqual(
                    (
                        created.map_width,
                        created.map_height,
                        created.tile_width,
                        created.tile_height,
                    ),
                    (30, 20, 32, 32),
                )
            finally:
                win.close()
        finally:
            if prev_env is None:
                os.environ.pop("TILESET_CONFIG_DIR", None)
            else:
                os.environ["TILESET_CONFIG_DIR"] = prev_env

    def test_new_map_failure_shows_message_instead_of_crashing(self) -> None:
        from tileset_map_maker.ui.main_window import MainWindow

        prev_env = os.environ.get("TILESET_CONFIG_DIR")
        os.environ["TILESET_CONFIG_DIR"] = self._tmpdir.name
        try:
            win = MainWindow()
            try:
                with (
                    patch.object(
                        NewMapDialog,
                        "exec",
                        return_value=QDialog.DialogCode.Accepted,
                    ),
                    patch.object(
                        NewMapDialog,
                        "get_values",
                        side_effect=RuntimeError("simulated failure"),
                    ),
                    patch.object(QMessageBox, "critical") as critical,
                ):
                    win._on_new_map_requested()
                critical.assert_called_once()
            finally:
                win.close()
        finally:
            if prev_env is None:
                os.environ.pop("TILESET_CONFIG_DIR", None)
            else:
                os.environ["TILESET_CONFIG_DIR"] = prev_env

    def test_tile_size_payload_parsing_supports_unicode_and_falls_back(self) -> None:
        self.assertEqual(_parse_tile_size_data("32x32"), (32, 32))
        self.assertEqual(_parse_tile_size_data(" 32 × 48 "), (32, 48))
        self.assertEqual(_parse_tile_size_data([64, 64]), (64, 64))
        self.assertIsNone(_parse_tile_size_data("custom"))
        self.assertIsNone(_parse_tile_size_data("bad-data"))
        self.assertIsNone(_parse_tile_size_data(None))

        dlg = NewMapDialog(
            default_name="Map 2",
            default_width=30,
            default_height=20,
            default_tile_width=32,
            default_tile_height=32,
        )
        try:
            dlg.combo_tile_size.addItem("broken", "not-a-size")
            dlg.combo_tile_size.setCurrentIndex(dlg.combo_tile_size.count() - 1)
            dlg.spin_tile_w.setValue(24)
            dlg.spin_tile_h.setValue(48)
            name, w, h, tw, th = dlg.get_values()
            self.assertEqual((name, w, h, tw, th), ("Map 2", 30, 20, 24, 48))
        finally:
            dlg.close()


if __name__ == "__main__":
    unittest.main()
