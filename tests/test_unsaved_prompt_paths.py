# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Regression tests for unsaved-change prompts on every project-replacement path."""

import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QApplication, QMessageBox

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.localization import get_localization
from tileset_map_maker.core.project_io import ProjectIO
from tileset_map_maker.models.project import Project

_APP = QApplication.instance() or QApplication([])
_QUESTION = "tileset_map_maker.ui.main_window.QMessageBox.question"


class TestUnsavedPromptPaths(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="tmm_unsaved_paths_")
        self.config_dir = os.path.join(self.tmp, "config")
        self._prev_config_env = os.environ.get("TILESET_CONFIG_DIR")
        os.environ["TILESET_CONFIG_DIR"] = self.config_dir
        self._original_language = get_localization().get_language()
        get_localization().set_language("en", persist=False)

        self.current_path = os.path.join(self.tmp, "current.tmmap")
        self.target_path = os.path.join(self.tmp, "dropped.tmmap")
        self.target_path_2 = os.path.join(self.tmp, "dropped2.tmmap")
        self.target_tmx = os.path.join(self.tmp, "imported.tmx")
        self.asset_path = os.path.join(self.tmp, "drop_tiles.png")
        self._write_tmmap(self.current_path, "Current Original")
        self._write_tmmap(
            self.target_path, "Dropped Target", width=7, height=5, extra_layer="Target Layer"
        )
        self._write_tmmap(
            self.target_path_2, "Dropped Target 2", width=4, height=6, extra_layer="Second Layer"
        )
        self._write_tmx(self.target_tmx, width=5, height=3)
        Image.new("RGBA", (64, 64), (30, 140, 200, 255)).save(self.asset_path, "PNG")

        settings_path = os.path.join(self.tmp, "settings.ini")
        from tileset_map_maker.ui.main_window import MainWindow

        self.window = MainWindow(settings=QSettings(settings_path, QSettings.Format.IniFormat))
        self.window.open_project(self.current_path)
        self.assertFalse(self.window.project.is_modified)
        # Create unsaved project edits (dirty name, data and modification flag).
        self.window.project.name = "Current Unsaved"
        self.window.project.add_layer("Unsaved Layer")
        self.window.project.is_modified = True
        self.window._update_title()

    def tearDown(self):
        window = getattr(self, "window", None)
        if window is not None:
            window.hide()
            if hasattr(window, "autosave_manager"):
                window.autosave_manager.timer.stop()
            window.close()
            window.deleteLater()
            self.app.processEvents()
        get_localization().set_language(self._original_language, persist=False)
        if self._prev_config_env is None:
            os.environ.pop("TILESET_CONFIG_DIR", None)
        else:
            os.environ["TILESET_CONFIG_DIR"] = self._prev_config_env
        shutil.rmtree(self.tmp, ignore_errors=True)

    @staticmethod
    def _write_tmmap(path, name, width=6, height=4, extra_layer=None):
        project = Project(name=name, map_width=width, map_height=height, tile_size=32)
        if extra_layer:
            project.add_layer(extra_layer)
        if not ProjectIO.save_project(project, AssetManager(), path):
            raise AssertionError(ProjectIO.get_last_error())

    @staticmethod
    def _write_tmx(path, width=4, height=3):
        cells = ",".join(["0"] * (width * height))
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<map version="1.10" orientation="orthogonal" renderorder="right-down" '
                f'width="{width}" height="{height}" tilewidth="32" tileheight="32">'
                f'<layer id="1" name="Ground" width="{width}" height="{height}">'
                f'<data encoding="csv">{cells}</data></layer></map>'
            )

    def _snapshot(self):
        project = self.window.project
        return {
            "project": project,
            "data": project.to_dict(),
            "file_path": project.file_path,
            "is_modified": project.is_modified,
            "last_path": self.window.config_manager.get_last_project_path(),
        }

    def _assert_project_unchanged(self, before):
        project = self.window.project
        self.assertIs(project, before["project"])
        self.assertEqual(project.file_path, before["file_path"])
        self.assertEqual(project.is_modified, before["is_modified"])
        self.assertEqual(project.to_dict(), before["data"])
        self.assertEqual(
            self.window.config_manager.get_last_project_path(), before["last_path"]
        )

    def _read_bytes(self, path):
        with open(path, "rb") as handle:
            return handle.read()

    def _assert_current_saved_with_unsaved_edits(self):
        saved = ProjectIO.load_project(self.current_path, AssetManager())
        self.assertIsNotNone(saved, ProjectIO.get_last_error())
        self.assertEqual(saved.name, "Current Unsaved")
        self.assertIn("Unsaved Layer", [layer.name for layer in saved.get_active_map().layers])

    def _import_settings(self):
        return {
            "default_tile_width": 32,
            "default_tile_height": 32,
            "default_margin_x": 0,
            "default_margin_y": 0,
            "default_spacing_x": 0,
            "default_spacing_y": 0,
            "default_start_x": 0,
            "default_start_y": 0,
            "skip_dialog_on_single": True,
        }

    def test_drop_tmmap_cancel_leaves_current_project_untouched(self):
        before = self._snapshot()
        file_bytes = self._read_bytes(self.current_path)

        with patch(_QUESTION, return_value=QMessageBox.StandardButton.Cancel) as question, patch(
            "tileset_map_maker.ui.main_window.ProjectIO.load_project",
            wraps=ProjectIO.load_project,
        ) as load:
            self.window._on_files_dropped([self.target_path])

        question.assert_called_once()
        load.assert_not_called()
        self._assert_project_unchanged(before)
        self.assertEqual(self._read_bytes(self.current_path), file_bytes)
        self.assertNotEqual(self.window.project.name, "Dropped Target")

    def test_drop_tmmap_save_saves_before_opening_target(self):
        events = []
        real_save = self.window.save_project
        real_load = ProjectIO.load_project

        def tracking_save():
            events.append("save")
            return real_save()

        def tracking_load(*args, **kwargs):
            events.append("load")
            return real_load(*args, **kwargs)

        with patch(_QUESTION, return_value=QMessageBox.StandardButton.Save) as question, patch.object(
            self.window, "save_project", side_effect=tracking_save
        ), patch(
            "tileset_map_maker.ui.main_window.ProjectIO.load_project",
            side_effect=tracking_load,
        ):
            self.window._on_files_dropped([self.target_path])

        question.assert_called_once()
        self.assertEqual(events, ["save", "load"])
        self._assert_current_saved_with_unsaved_edits()
        self.assertEqual(self.window.project.name, "Dropped Target")
        self.assertEqual(self.window.project.file_path, self.target_path)
        self.assertEqual(self.window.project.map_width, 7)
        self.assertEqual(self.window.project.map_height, 5)
        self.assertIn(
            "Target Layer", [layer.name for layer in self.window.project.get_active_map().layers]
        )

    def test_drop_tmmap_discard_opens_target_without_saving(self):
        file_bytes = self._read_bytes(self.current_path)

        with patch(_QUESTION, return_value=QMessageBox.StandardButton.Discard) as question:
            self.window._on_files_dropped([self.target_path])

        question.assert_called_once()
        self.assertEqual(self._read_bytes(self.current_path), file_bytes)
        self.assertEqual(self.window.project.name, "Dropped Target")
        self.assertEqual(self.window.project.file_path, self.target_path)

    def test_drop_tmmap_yes_opens_target_without_saving(self):
        file_bytes = self._read_bytes(self.current_path)

        with patch(_QUESTION, return_value=QMessageBox.StandardButton.Yes) as question:
            self.window._on_files_dropped([self.target_path])

        question.assert_called_once()
        self.assertEqual(self._read_bytes(self.current_path), file_bytes)
        self.assertEqual(self.window.project.name, "Dropped Target")
        self.assertEqual(self.window.project.file_path, self.target_path)

    def test_import_map_prompts_for_tmmap_and_tmx_cancel_keeps_project(self):
        before = self._snapshot()
        file_bytes = self._read_bytes(self.current_path)

        with patch(_QUESTION, return_value=QMessageBox.StandardButton.Cancel) as question, patch(
            "tileset_map_maker.ui.main_window.ProjectIO.import_tmx",
            wraps=ProjectIO.import_tmx,
        ) as import_tmx, patch(
            "tileset_map_maker.ui.main_window.ProjectIO.load_project",
            wraps=ProjectIO.load_project,
        ) as load:
            self.window.import_map_dialog(self.target_path)
            self.window.import_map_dialog(self.target_tmx)

        self.assertEqual(question.call_count, 2)
        import_tmx.assert_not_called()
        load.assert_not_called()
        self._assert_project_unchanged(before)
        self.assertEqual(self._read_bytes(self.current_path), file_bytes)

    def test_import_map_tmx_save_saves_before_import(self):
        events = []
        real_save = self.window.save_project
        real_import = ProjectIO.import_tmx

        def tracking_save():
            events.append("save")
            return real_save()

        def tracking_import(*args, **kwargs):
            events.append("import_tmx")
            return real_import(*args, **kwargs)

        with patch(_QUESTION, return_value=QMessageBox.StandardButton.Save) as question, patch.object(
            self.window, "save_project", side_effect=tracking_save
        ), patch(
            "tileset_map_maker.ui.main_window.ProjectIO.import_tmx",
            side_effect=tracking_import,
        ):
            self.window.import_map_dialog(self.target_tmx)

        question.assert_called_once()
        self.assertEqual(events, ["save", "import_tmx"])
        self._assert_current_saved_with_unsaved_edits()
        self.assertEqual(self.window.project.name, "imported")
        self.assertEqual(self.window.project.map_width, 5)
        self.assertEqual(self.window.project.map_height, 3)

    def test_open_last_session_prompts_once_and_honours_cancel(self):
        self.window.config_manager.set_last_project_path(self.target_path)
        before = self._snapshot()

        with patch(_QUESTION, return_value=QMessageBox.StandardButton.Cancel) as question:
            self.window.open_last_session()
        question.assert_called_once()
        self._assert_project_unchanged(before)

        with patch(_QUESTION, return_value=QMessageBox.StandardButton.Discard) as question:
            self.window.open_last_session()
        question.assert_called_once()
        self.assertEqual(self.window.project.name, "Dropped Target")
        self.assertEqual(self.window.project.file_path, self.target_path)

    def test_open_project_confirm_unsaved_false_skips_extra_prompt(self):
        with patch(_QUESTION, return_value=QMessageBox.StandardButton.Cancel) as question:
            self.window.open_project(self.target_path, confirm_unsaved=False)

        question.assert_not_called()
        self.assertEqual(self.window.project.name, "Dropped Target")
        self.assertEqual(self.window.project.file_path, self.target_path)

    def test_drop_multiple_files_cancel_prompts_once_and_imports_assets(self):
        before = self._snapshot()
        before_asset_ids = set(self.window.asset_manager.assets)

        with patch.object(
            self.window.config_manager, "get_import_settings", return_value=self._import_settings()
        ), patch(_QUESTION, return_value=QMessageBox.StandardButton.Cancel) as question:
            self.window._on_files_dropped(
                [self.target_path, self.target_path_2, self.asset_path]
            )

        question.assert_called_once()
        self._assert_project_unchanged(before)
        self.assertGreater(len(self.window.asset_manager.assets), len(before_asset_ids))
        self.assertTrue(
            any(
                asset.original_filename == "drop_tiles.png"
                for asset in self.window.asset_manager.assets.values()
            )
        )

    def test_drop_multiple_files_confirmed_prompts_once_and_imports_assets(self):
        with patch.object(
            self.window.config_manager, "get_import_settings", return_value=self._import_settings()
        ), patch(_QUESTION, return_value=QMessageBox.StandardButton.Discard) as question:
            self.window._on_files_dropped(
                [self.target_path, self.target_path_2, self.asset_path]
            )

        question.assert_called_once()
        self.assertEqual(self.window.project.name, "Dropped Target 2")
        self.assertEqual(self.window.project.file_path, self.target_path_2)
        self.assertTrue(
            any(
                asset.original_filename == "drop_tiles.png"
                for asset in self.window.asset_manager.assets.values()
            )
        )


if __name__ == "__main__":
    unittest.main()
