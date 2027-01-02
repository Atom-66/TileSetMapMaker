# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
import shutil
import tempfile
import unittest
import zipfile

from PIL import Image
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.autosave_manager import AutosaveManager
from tileset_map_maker.core.project_io import ProjectIO
from tileset_map_maker.models.asset import AssetType, TilesetConfig
from tileset_map_maker.models.layer import MapItem
from tileset_map_maker.models.project import Project

_APP = QApplication.instance() or QApplication([])


def _make_png(path: str, width: int, height: int) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = Image.new("RGBA", (width, height), (30, 140, 200, 255))
    px = img.load()
    for y in range(min(8, height)):
        for x in range(min(8, width)):
            px[x, y] = ((x * 29) % 256, (y * 41) % 256, 120, 255)
    img.save(path, "PNG")


class TestAutosaveIsolation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="tmm_autosave_")
        self.config_dir = os.path.join(self.tmp, "config")
        self._prev_config_env = os.environ.get("TILESET_CONFIG_DIR")
        os.environ["TILESET_CONFIG_DIR"] = self.config_dir
        self.managers = []

    def tearDown(self):
        for manager in self.managers:
            manager.timer.stop()
            manager.deleteLater()
        if self._prev_config_env is None:
            os.environ.pop("TILESET_CONFIG_DIR", None)
        else:
            os.environ["TILESET_CONFIG_DIR"] = self._prev_config_env
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_saved_project_with_embedded_asset(self):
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

        project = Project(name="Autosave", map_width=4, map_height=4, tile_size=32)
        project.layers[0].set_tile(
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

        project_path = os.path.join(self.tmp, "project.tmmap")
        self.assertTrue(ProjectIO.save_project(project, am, project_path))
        original_bytes = am.read_asset_bytes(asset.id)
        self.assertIsNotNone(original_bytes)
        self.assertIsNotNone(am.get_pixmap(asset.id))

        # Remove the external source file: only the embedded container remains.
        shutil.rmtree(src_dir)
        self.assertFalse(os.path.exists(source_png))
        return project, am, asset, project_path, original_bytes

    def test_autosave_preserves_live_provider_and_embedded_resources(self):
        project, am, asset, project_path, original_bytes = (
            self._make_saved_project_with_embedded_asset()
        )
        provider_before = am.get_embedded_provider()
        self.assertIsNotNone(provider_before)
        self.assertEqual(
            os.path.abspath(provider_before.container_path),
            os.path.abspath(project_path),
        )

        with open(project_path, "rb") as handle:
            project_file_bytes_before = handle.read()
        project_file_mtime_before = os.stat(project_path).st_mtime_ns

        project.is_modified = True
        manager = AutosaveManager(project, am, interval_ms=0)
        self.managers.append(manager)
        emitted = []
        manager.autosaved.connect(emitted.append)

        auto_path = manager.perform_autosave()
        self.assertIsNotNone(auto_path)
        self.assertEqual(auto_path, f"{project_path}.autosave")
        self.assertTrue(os.path.exists(auto_path))
        self.assertEqual(emitted, [auto_path])

        # Live application state must be untouched by autosave.
        self.assertIs(am.get_embedded_provider(), provider_before)
        self.assertEqual(
            os.path.abspath(am.get_embedded_provider().container_path),
            os.path.abspath(project_path),
        )
        self.assertEqual(project.file_path, project_path)
        self.assertTrue(project.is_modified)
        self.assertEqual(os.stat(project_path).st_mtime_ns, project_file_mtime_before)
        with open(project_path, "rb") as handle:
            self.assertEqual(handle.read(), project_file_bytes_before)

        # The autosave snapshot itself carries the embedded resource.
        with zipfile.ZipFile(auto_path, "r") as zf:
            self.assertTrue(
                any(name.startswith("resources/") for name in zf.namelist())
            )

        self.assertEqual(am.read_asset_bytes(asset.id), original_bytes)
        self.assertIsNotNone(am.get_pixmap(asset.id))

        # Normal save cleans up the autosave; embedded resources stay readable.
        manager.cleanup_autosave()
        self.assertFalse(os.path.exists(auto_path))
        self.assertIs(am.get_embedded_provider(), provider_before)
        self.assertEqual(am.read_asset_bytes(asset.id), original_bytes)
        pixmap = am.get_pixmap(asset.id)
        self.assertIsNotNone(pixmap)
        self.assertFalse(pixmap.isNull())
        self.assertEqual((pixmap.width(), pixmap.height()), (64, 64))

    def test_unsaved_projects_use_distinct_autosave_paths(self):
        am1 = AssetManager()
        am2 = AssetManager()
        project1 = Project(name="Unsaved A")
        project2 = Project(name="Unsaved B")
        self.assertIsNone(project1.file_path)
        self.assertIsNone(project2.file_path)
        self.assertNotEqual(project1.id, project2.id)

        manager1 = AutosaveManager(project1, am1, interval_ms=0)
        manager2 = AutosaveManager(project2, am2, interval_ms=0)
        self.managers.extend([manager1, manager2])

        path1 = manager1.get_autosave_path()
        path2 = manager2.get_autosave_path()
        self.assertNotEqual(path1, path2)
        self.assertNotEqual(
            path1,
            os.path.join(
                tempfile.gettempdir(), "tileset_map_maker_backup.tmmap.autosave"
            ),
        )
        self.assertNotEqual(
            os.path.dirname(path1), os.path.abspath(tempfile.gettempdir())
        )
        self.assertTrue(path1.endswith(f"{project1.id}.tmmap.autosave"))
        self.assertTrue(path2.endswith(f"{project2.id}.tmmap.autosave"))
        self.assertEqual(
            os.path.dirname(path1),
            os.path.join(self.config_dir, "autosaves"),
        )
        self.assertEqual(os.path.dirname(path1), os.path.dirname(path2))

        project1.is_modified = True
        project2.is_modified = True
        saved1 = manager1.perform_autosave()
        saved2 = manager2.perform_autosave()
        self.assertEqual(saved1, path1)
        self.assertEqual(saved2, path2)
        self.assertTrue(os.path.exists(path1))
        self.assertTrue(os.path.exists(path2))

        # Each unsaved project keeps its own snapshot; cleanup does not touch the other.
        loaded1 = ProjectIO.load_project(path1, AssetManager())
        loaded2 = ProjectIO.load_project(path2, AssetManager())
        self.assertIsNotNone(loaded1)
        self.assertIsNotNone(loaded2)
        self.assertEqual(loaded1.name, "Unsaved A")
        self.assertEqual(loaded2.name, "Unsaved B")

        manager1.cleanup_autosave()
        self.assertFalse(os.path.exists(path1))
        self.assertTrue(os.path.exists(path2))
        manager2.cleanup_autosave()
        self.assertFalse(os.path.exists(path2))

    def test_cleanup_after_saving_unsaved_project_removes_snapshot(self):
        am = AssetManager()
        project = Project(name="Draft")
        manager = AutosaveManager(project, am, interval_ms=0)
        self.managers.append(manager)
        project.is_modified = True
        autosave_path = manager.perform_autosave()
        self.assertIsNotNone(autosave_path)
        self.assertTrue(os.path.exists(autosave_path))

        saved_path = os.path.join(self.tmp, "draft.tmmap")
        self.assertTrue(ProjectIO.save_project(project, am, saved_path))
        manager.cleanup_autosave(project.file_path)
        self.assertFalse(os.path.exists(autosave_path))
        self.assertIsNone(manager.check_recovery_available(saved_path))


if __name__ == "__main__":
    unittest.main()
