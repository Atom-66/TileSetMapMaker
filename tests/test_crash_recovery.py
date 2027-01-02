# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PyQt6.QtWidgets import QApplication, QMessageBox

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.autosave_manager import AutosaveManager
from tileset_map_maker.core.localization import (
    TRANSLATIONS,
    get_localization,
)
from tileset_map_maker.core.project_io import ProjectIO
from tileset_map_maker.models.asset import AssetType, TilesetConfig
from tileset_map_maker.models.layer import MapItem
from tileset_map_maker.models.project import Project

_APP = QApplication.instance() or QApplication([])


def _make_png(path: str, width: int = 64, height: int = 64) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = Image.new("RGBA", (width, height), (30, 140, 200, 255))
    px = img.load()
    for y in range(min(8, height)):
        for x in range(min(8, width)):
            px[x, y] = ((x * 29) % 256, (y * 41) % 256, 120, 255)
    img.save(path, "PNG")


class TestCrashRecovery(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="tmm_crash_recovery_")
        self.config_dir = os.path.join(self.tmp, "config")
        self._prev_config_env = os.environ.get("TILESET_CONFIG_DIR")
        os.environ["TILESET_CONFIG_DIR"] = self.config_dir
        self.windows = []
        self.managers = []
        self._original_language = get_localization().get_language()

    def tearDown(self) -> None:
        get_localization().set_language(self._original_language, persist=False)
        for manager in self.managers:
            manager.timer.stop()
            manager.deleteLater()
        for window in self.windows:
            window.close()
            window.deleteLater()
        if self._prev_config_env is None:
            os.environ.pop("TILESET_CONFIG_DIR", None)
        else:
            os.environ["TILESET_CONFIG_DIR"] = self._prev_config_env
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _create_window(self):
        from tileset_map_maker.ui.main_window import MainWindow

        window = MainWindow()
        self.windows.append(window)
        return window

    def _prepare_crashed_project(self):
        """Creates a saved project, a newer edited autosave snapshot and drops sources."""
        src_dir = os.path.join(self.tmp, "sources")
        source_png = os.path.join(src_dir, "tileset.png")
        _make_png(source_png, 64, 64)

        am = AssetManager()
        asset, _, error = am.import_single_file(
            source_png,
            force_asset_type=AssetType.TILESET,
            default_tileset_config=TilesetConfig(tile_width=32, tile_height=32),
        )
        self.assertIsNotNone(asset, error)

        project = Project(name="Crash Original", map_width=6, map_height=6, tile_size=32)
        original_layer = project.get_active_layer()
        original_layer.set_tile(
            0,
            0,
            MapItem(
                asset_id=asset.id,
                col=0,
                row=0,
                source_x=0,
                source_y=0,
                source_w=32,
                source_h=32,
            ),
        )
        project_path = os.path.join(self.tmp, "crash.tmmap")
        self.assertTrue(ProjectIO.save_project(project, am, project_path))

        # Simulate unsaved edits after the last real save.
        project.name = "Crash Recovered"
        project.is_modified = True
        original_layer.set_tile(
            2,
            3,
            MapItem(
                asset_id=asset.id,
                col=2,
                row=3,
                source_x=32,
                source_y=0,
                source_w=32,
                source_h=32,
            ),
        )
        project.add_layer("Crash Layer")
        project.add_map("Crash Map", width=5, height=5, tile_size=32)

        manager = AutosaveManager(project, am, interval_ms=0)
        self.managers.append(manager)
        autosave_path = manager.perform_autosave()
        self.assertIsNotNone(autosave_path)
        self.assertEqual(autosave_path, f"{project_path}.autosave")

        # Make the autosave strictly newer than the project file.
        now = time.time()
        os.utime(project_path, (now - 60, now - 60))
        os.utime(autosave_path, (now, now))

        # Remove the external sources so recovered resources must come from the
        # autosave container's embedded resources.
        shutil.rmtree(src_dir)

        return {
            "project_path": project_path,
            "autosave_path": autosave_path,
            "asset_id": asset.id,
            "asset_bytes": am.read_asset_bytes(asset.id),
        }

    def _assert_recovered_state(self, window, data) -> None:
        project = window.project
        self.assertEqual(project.name, "Crash Recovered")
        self.assertEqual(project.file_path, data["project_path"])
        self.assertTrue(project.is_modified)
        self.assertEqual(len(project.maps), 2)
        self.assertIn("Crash Map", [m.name for m in project.maps.values()])
        self.assertEqual(project.get_active_map().name, "Crash Map")
        original_map = next(m for m in project.maps.values() if m.name != "Crash Map")
        layer_names = [layer.name for layer in original_map.layers]
        self.assertIn("Crash Layer", layer_names)
        base_layer = next(layer for layer in original_map.layers if layer.name != "Crash Layer")
        recovered_tile = base_layer.get_tile(2, 3)
        self.assertIsNotNone(recovered_tile)
        self.assertEqual(recovered_tile.asset_id, data["asset_id"])
        self.assertIsNotNone(base_layer.get_tile(0, 0))

        # Asset resource must be readable from the autosave embedded provider.
        self.assertEqual(
            window.asset_manager.read_asset_bytes(data["asset_id"]),
            data["asset_bytes"],
        )
        pixmap = window.asset_manager.get_pixmap(data["asset_id"])
        self.assertIsNotNone(pixmap)
        self.assertFalse(pixmap.isNull())

        # Panels and window state reflect the recovered project.
        self.assertIs(window.canvas.project, project)
        self.assertIs(window.autosave_manager.project, project)
        self.assertEqual(window.map_tab_bar.tab_bar.count(), 2)
        self.assertGreaterEqual(window.layer_panel.tree_widget.topLevelItemCount(), 1)
        self.assertTrue(window.windowTitle().startswith("*"))

    def test_open_project_recovers_newer_autosave_and_saves_to_original(self) -> None:
        data = self._prepare_crashed_project()
        window = self._create_window()

        with patch.object(
            window, "_ask_autosave_recovery", return_value="recover"
        ) as ask:
            window.open_project(data["project_path"])

        ask.assert_called_once_with(
            data["autosave_path"], data["project_path"]
        )
        self._assert_recovered_state(window, data)
        # Snapshot stays until the user actually saves the recovered project.
        self.assertTrue(os.path.exists(data["autosave_path"]))

        # Next save must overwrite the original .tmmap and clean the autosave up.
        window.save_project()
        self.assertFalse(window.project.is_modified)
        self.assertFalse(window.windowTitle().startswith("*"))
        self.assertFalse(os.path.exists(data["autosave_path"]))

        reloaded = ProjectIO.load_project(data["project_path"], AssetManager())
        self.assertIsNotNone(reloaded)
        self.assertEqual(reloaded.name, "Crash Recovered")
        self.assertEqual(len(reloaded.maps), 2)

    def test_open_project_discard_removes_autosave_and_loads_original(self) -> None:
        data = self._prepare_crashed_project()
        with open(data["project_path"], "rb") as handle:
            original_bytes = handle.read()
        window = self._create_window()

        with patch.object(
            window, "_ask_autosave_recovery", return_value="discard"
        ) as ask:
            window.open_project(data["project_path"])

        ask.assert_called_once()
        self.assertFalse(os.path.exists(data["autosave_path"]))
        with open(data["project_path"], "rb") as handle:
            self.assertEqual(handle.read(), original_bytes)
        self.assertEqual(window.project.name, "Crash Original")
        self.assertEqual(window.project.file_path, data["project_path"])
        self.assertFalse(window.project.is_modified)
        self.assertEqual(len(window.project.maps), 1)
        self.assertNotIn("Crash Layer", [l.name for l in window.project.layers])

    def test_open_project_keep_keeps_autosave_and_loads_original(self) -> None:
        data = self._prepare_crashed_project()
        window = self._create_window()

        with patch.object(
            window, "_ask_autosave_recovery", return_value="keep"
        ) as ask:
            window.open_project(data["project_path"])

        ask.assert_called_once()
        self.assertTrue(os.path.exists(data["autosave_path"]))
        self.assertEqual(window.project.name, "Crash Original")
        self.assertFalse(window.project.is_modified)

    def test_no_dialog_when_autosave_is_missing_or_not_newer(self) -> None:
        data = self._prepare_crashed_project()

        # Older autosave: no prompt, original project is loaded.
        old = time.time() - 120
        os.utime(data["autosave_path"], (old, old))
        window = self._create_window()
        with patch.object(
            window, "_ask_autosave_recovery", return_value="recover"
        ) as ask:
            window.open_project(data["project_path"])
        ask.assert_not_called()
        self.assertEqual(window.project.name, "Crash Original")
        self.assertFalse(window.project.is_modified)
        self.assertTrue(os.path.exists(data["autosave_path"]))

        # Equal mtime: still no prompt.
        project_mtime = os.path.getmtime(data["project_path"])
        os.utime(data["autosave_path"], (project_mtime, project_mtime))
        with patch.object(
            window, "_ask_autosave_recovery", return_value="recover"
        ) as ask:
            window.open_project(data["project_path"])
        ask.assert_not_called()

        # Missing autosave: no prompt at all.
        os.remove(data["autosave_path"])
        with patch.object(
            window, "_ask_autosave_recovery", return_value="recover"
        ) as ask:
            window.open_project(data["project_path"])
        ask.assert_not_called()
        self.assertEqual(window.project.name, "Crash Original")

    def test_startup_recovery_offers_last_project_autosave(self) -> None:
        data = self._prepare_crashed_project()
        window = self._create_window()
        window.config_manager.set_last_project_path(data["project_path"])

        target, auto_path = window._find_startup_autosave(data["project_path"])
        self.assertEqual(target, data["project_path"])
        self.assertEqual(auto_path, data["autosave_path"])

        with patch.object(
            window, "_ask_autosave_recovery", return_value="recover"
        ) as ask:
            recovered = window._check_startup_autosave_recovery()

        self.assertTrue(recovered)
        ask.assert_called_once_with(data["autosave_path"], data["project_path"])
        self._assert_recovered_state(window, data)

    def test_startup_recovery_discard_leaves_project_untouched(self) -> None:
        data = self._prepare_crashed_project()
        window = self._create_window()
        window.config_manager.set_last_project_path(data["project_path"])

        with patch.object(
            window, "_ask_autosave_recovery", return_value="discard"
        ):
            recovered = window._check_startup_autosave_recovery()

        self.assertFalse(recovered)
        self.assertFalse(os.path.exists(data["autosave_path"]))
        self.assertTrue(os.path.exists(data["project_path"]))
        # Startup discard keeps the initial default project; restore opens the file.
        self.assertEqual(window.project.file_path, None)

    def test_startup_recovery_finds_unsaved_project_snapshot(self) -> None:
        am = AssetManager()
        project = Project(name="Unsaved Crash Draft", map_width=4, map_height=4, tile_size=32)
        manager = AutosaveManager(project, am, interval_ms=0)
        self.managers.append(manager)
        project.is_modified = True
        autosave_path = manager.perform_autosave()
        self.assertIsNotNone(autosave_path)
        self.assertTrue(autosave_path.startswith(os.path.join(self.config_dir, "autosaves")))

        window = self._create_window()
        target, found = window._find_startup_autosave(None)
        self.assertIsNone(target)
        self.assertEqual(found, autosave_path)

        with patch.object(
            window, "_ask_autosave_recovery", return_value="recover"
        ) as ask:
            recovered = window._check_startup_autosave_recovery()

        self.assertTrue(recovered)
        ask.assert_called_once_with(autosave_path, None)
        self.assertEqual(window.project.name, "Unsaved Crash Draft")
        self.assertIsNone(window.project.file_path)
        self.assertTrue(window.project.is_modified)
        self.assertEqual(window.autosave_manager.project, window.project)
        # The snapshot id matches the loaded project so cleanup can remove it later.
        self.assertEqual(
            autosave_path,
            os.path.join(
                os.path.dirname(autosave_path), f"{window.project.id}.tmmap.autosave"
            ),
        )

    def test_recovery_dialog_texts_in_english_and_polish(self) -> None:
        data = self._prepare_crashed_project()
        window = self._create_window()
        localization = get_localization()
        expected = {
            "en": {
                "title": "Recover Unsaved Work",
                "recover": "Open Recovered Project",
                "discard": "Discard",
                "keep": "Keep File",
            },
            "pl": {
                "title": "Odzyskaj niezapisane zmiany",
                "recover": "Otwórz odzyskany projekt",
                "discard": "Odrzuć",
                "keep": "Zachowaj plik",
            },
        }
        for language, labels in expected.items():
            localization.set_language(language, persist=False)
            captured = {}

            def _fake_exec(msg):
                captured["title"] = msg.windowTitle()
                captured["text"] = msg.text()
                captured["info"] = msg.informativeText()
                captured["buttons"] = [b.text() for b in msg.buttons()]
                return 0

            with patch.object(QMessageBox, "exec", _fake_exec):
                result = window._ask_autosave_recovery(
                    data["autosave_path"], data["project_path"]
                )
            self.assertEqual(result, "keep")
            self.assertEqual(captured["title"], labels["title"])
            self.assertIn(labels["recover"], captured["buttons"])
            self.assertIn(labels["discard"], captured["buttons"])
            self.assertIn(labels["keep"], captured["buttons"])
            self.assertIn(data["project_path"], captured["info"])
            self.assertEqual(captured["title"], TRANSLATIONS[language]["dialog.autosave_recovery.title"])
            body_prefix, body_suffix = TRANSLATIONS[language][
                "dialog.autosave_recovery.body"
            ].split("{time}")
            self.assertTrue(captured["text"].startswith(body_prefix))
            self.assertTrue(captured["text"].endswith(body_suffix))
            self.assertNotIn("{time}", captured["text"])


if __name__ == "__main__":
    unittest.main()
