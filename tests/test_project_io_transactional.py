# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import copy
import json
import os
import shutil
import tempfile
import unittest
import zipfile

from PIL import Image
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.autotile_engine import AutoTileEngine, RPGAutotile
from tileset_map_maker.core.project_io import ProjectIO
from tileset_map_maker.core.stamp_manager import StampManager
from tileset_map_maker.models.asset import AssetType, TilesetConfig
from tileset_map_maker.models.layer import MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.models.stamp import StampPreset

_APP = QApplication.instance() or QApplication([])


def _make_png(path: str, width: int, height: int, color: tuple) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = Image.new("RGBA", (width, height), color)
    img.save(path, "PNG")


def _rewrite_manifest(source_zip: str, dest_path: str, mutate) -> None:
    with zipfile.ZipFile(source_zip, "r") as src:
        entries = {name: src.read(name) for name in src.namelist()}
    manifest = json.loads(entries["manifest.json"].decode("utf-8"))
    mutate(manifest)
    entries["manifest.json"] = json.dumps(manifest, ensure_ascii=False).encode("utf-8")
    with zipfile.ZipFile(dest_path, "w") as dst:
        for name, blob in entries.items():
            dst.writestr(name, blob)


class TestProjectIOTransactional(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="tmm_transactional_")
        self.source_dir = os.path.join(self.tmp, "tiles")
        self.tileset_path = os.path.join(self.source_dir, "grass.png")
        _make_png(self.tileset_path, 64, 64, (40, 170, 80, 255))

        self.am = AssetManager()
        self.asset, _, _ = self.am.import_single_file(
            self.tileset_path,
            force_asset_type=AssetType.TILESET,
            default_tileset_config=TilesetConfig(tile_width=32, tile_height=32),
        )
        self.assertIsNotNone(self.asset)

        self.engine = AutoTileEngine(self.am)
        self.autotile = RPGAutotile(
            name="Trawa",
            source_asset_id=self.asset.id,
            source_col=0,
            source_row=0,
            tile_size=32,
            generation_mode="rpgmaker_vx",
        )
        self.autotile.rebuild_atlas(self.am)
        self.engine.register_rpg_autotile(self.autotile)

        self.project = Project(name="Transakcja", map_width=6, map_height=6, tile_size=32)
        self.project.get_active_layer().set_tile(
            1, 1, MapItem(self.asset.id, 1, 1, source_w=32, source_h=32)
        )

        self.stamp_manager = StampManager(
            storage_path=os.path.join(self.tmp, "global_stamps.json"),
            project=self.project,
        )
        self.project_stamp = StampPreset(
            name="Domek",
            folder="Budynki/Domki",
            scope="project",
            items={(0, 0): MapItem(self.asset.id, 0, 0, source_w=32, source_h=32)},
        )
        self.stamp_manager.add_stamp(self.project_stamp, asset_manager=self.am)
        self.assertEqual(len(self.project.project_stamps), 1)

        self.good_path = os.path.join(self.tmp, "good.tmmap")
        self.assertTrue(
            ProjectIO.save_project(
                self.project,
                self.am,
                self.good_path,
                autotile_engine=self.engine,
                stamp_manager=self.stamp_manager,
            )
        )

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _load_good_into(self, am, engine, stamps):
        project = ProjectIO.load_project(
            self.good_path, am, autotile_engine=engine, stamp_manager=stamps
        )
        self.assertIsNotNone(project)
        return project

    def _snapshot_live_state(self, am, engine, stamps):
        provider = am.get_embedded_provider()
        asset = am.get_asset(self.asset.id)
        return {
            "provider": provider,
            "provider_path": getattr(provider, "container_path", None),
            "asset_ids": sorted(am.assets.keys()),
            "asset_paths": {a.id: a.file_path for a in am.assets.values()},
            "asset_embedded": {a.id: a.embedded_resource for a in am.assets.values()},
            "asset_bytes": am.read_asset_bytes(self.asset.id),
            "pixmap_size": (
                am.get_pixmap(self.asset.id).width(),
                am.get_pixmap(self.asset.id).height(),
            ),
            "autotile_ids": sorted(engine.rpg_autotiles.keys()),
            "active_autotile": engine.active_rpg_autotile_id,
            "am_autotile_ids": sorted(am.rpg_autotiles.keys()),
            "stamp_folders": sorted(stamps.folders),
            "stamp_folder_order": copy.deepcopy(stamps.folder_order),
            "asset_snapshot": {a.id: copy.deepcopy(a.to_dict()) for a in am.assets.values()},
            "asset_exists": asset is not None,
        }

    def _assert_live_state_unchanged(self, before, am, engine, stamps):
        after = self._snapshot_live_state(am, engine, stamps)
        self.assertIs(after["provider"], before["provider"])
        self.assertEqual(after["provider_path"], before["provider_path"])
        self.assertEqual(after["provider_path"], self.good_path)
        self.assertTrue(after["asset_exists"])
        self.assertEqual(after["asset_ids"], before["asset_ids"])
        self.assertEqual(after["asset_paths"], before["asset_paths"])
        self.assertEqual(after["asset_embedded"], before["asset_embedded"])
        self.assertEqual(after["asset_snapshot"], before["asset_snapshot"])
        self.assertEqual(after["asset_bytes"], before["asset_bytes"])
        self.assertIsNotNone(after["asset_bytes"])
        self.assertEqual(after["pixmap_size"], before["pixmap_size"])
        self.assertEqual(after["autotile_ids"], before["autotile_ids"])
        self.assertEqual(after["active_autotile"], before["active_autotile"])
        self.assertEqual(after["am_autotile_ids"], before["am_autotile_ids"])
        self.assertEqual(after["stamp_folders"], before["stamp_folders"])
        self.assertEqual(after["stamp_folder_order"], before["stamp_folder_order"])

    def test_failed_load_preserves_live_assets_provider_and_services(self):
        # Delete the external tileset so embedded resources are the only source.
        os.remove(self.tileset_path)

        live_am = AssetManager()
        live_engine = AutoTileEngine(live_am)
        live_stamps = StampManager(storage_path=os.path.join(self.tmp, "live_stamps.json"))
        self._load_good_into(live_am, live_engine, live_stamps)

        before = self._snapshot_live_state(live_am, live_engine, live_stamps)
        self.assertEqual(before["provider_path"], self.good_path)
        self.assertIsNotNone(before["asset_bytes"])
        self.assertIsNotNone(before["pixmap_size"])

        corrupt_path = os.path.join(self.tmp, "corrupt.tmmap")

        def break_layers(manifest):
            manifest["project"]["maps"][0]["layers"] = "notalist"

        _rewrite_manifest(self.good_path, corrupt_path, break_layers)

        result = ProjectIO.load_project(
            corrupt_path,
            live_am,
            autotile_engine=live_engine,
            stamp_manager=live_stamps,
        )
        self.assertIsNone(result)
        self.assertTrue(ProjectIO.get_last_error())
        self._assert_live_state_unchanged(before, live_am, live_engine, live_stamps)

        # The previously loaded project resources remain fully usable.
        self.assertIsNotNone(live_am.read_asset_bytes(self.asset.id))
        pixmap = live_am.get_pixmap(self.asset.id)
        self.assertIsNotNone(pixmap)
        self.assertFalse(pixmap.isNull())

    def test_failed_load_missing_fields_and_legacy_json_preserve_live_state(self):
        os.remove(self.tileset_path)

        live_am = AssetManager()
        live_engine = AutoTileEngine(live_am)
        live_stamps = StampManager(storage_path=os.path.join(self.tmp, "live_stamps2.json"))
        self._load_good_into(live_am, live_engine, live_stamps)
        before = self._snapshot_live_state(live_am, live_engine, live_stamps)

        corrupt_path = os.path.join(self.tmp, "corrupt_missing.tmmap")

        def break_maps(manifest):
            manifest.pop("project")

        _rewrite_manifest(self.good_path, corrupt_path, break_maps)
        self.assertIsNone(
            ProjectIO.load_project(
                corrupt_path,
                live_am,
                autotile_engine=live_engine,
                stamp_manager=live_stamps,
            )
        )
        self.assertTrue(ProjectIO.get_last_error())
        self._assert_live_state_unchanged(before, live_am, live_engine, live_stamps)

        # A corrupt legacy JSON manifest must not clear the live embedded provider either.
        legacy_bad = os.path.join(self.tmp, "legacy_bad.tmmap")
        with open(legacy_bad, "w", encoding="utf-8") as handle:
            json.dump(
                {
                    "version": "1.0",
                    "project": {
                        "name": "LegacyCorrupt",
                        "maps": [{"id": "m1", "name": "Map", "layers": "notalist"}],
                    },
                    "assets": [],
                },
                handle,
            )
        self.assertIsNone(
            ProjectIO.load_project(
                legacy_bad,
                live_am,
                autotile_engine=live_engine,
                stamp_manager=live_stamps,
            )
        )
        self._assert_live_state_unchanged(before, live_am, live_engine, live_stamps)

        legacy_missing = os.path.join(self.tmp, "legacy_missing.tmmap")
        with open(legacy_missing, "w", encoding="utf-8") as handle:
            handle.write('{"version": "1.0", "project": {"name": "OnlyName"}}')
        self.assertIsNone(ProjectIO.load_project(legacy_missing, live_am))
        self._assert_live_state_unchanged(before, live_am, live_engine, live_stamps)

    def test_successful_load_replaces_live_state_and_restores_all_data(self):
        os.remove(self.tileset_path)

        live_am = AssetManager()
        # Pre-existing state must be replaced by the loaded project's library.
        stale_dir = os.path.join(self.tmp, "stale")
        stale_png = os.path.join(stale_dir, "stale.png")
        _make_png(stale_png, 32, 32, (200, 20, 20, 255))
        stale_asset, _, _ = live_am.import_single_file(
            stale_png, force_asset_type=AssetType.TILESET
        )
        self.assertIn(stale_asset.id, live_am.assets)

        live_engine = AutoTileEngine(live_am)
        live_stamps = StampManager(storage_path=os.path.join(self.tmp, "live_stamps3.json"))

        project = self._load_good_into(live_am, live_engine, live_stamps)

        self.assertNotIn(stale_asset.id, live_am.assets)
        self.assertEqual(sorted(live_am.assets.keys()), [self.asset.id])
        provider = live_am.get_embedded_provider()
        self.assertIsNotNone(provider)
        self.assertEqual(provider.container_path, self.good_path)
        raw_bytes = live_am.read_asset_bytes(self.asset.id)
        self.assertIsNotNone(raw_bytes)
        self.assertTrue(raw_bytes.startswith(b"\x89PNG"))
        pixmap = live_am.get_pixmap(self.asset.id)
        self.assertIsNotNone(pixmap)
        self.assertEqual((pixmap.width(), pixmap.height()), (64, 64))

        # Autotile state is committed into the live engine and asset manager.
        self.assertIs(live_engine.asset_manager, live_am)
        self.assertIn(self.autotile.id, live_engine.rpg_autotiles)
        self.assertEqual(live_engine.active_rpg_autotile_id, self.autotile.id)
        self.assertIn(self.autotile.id, live_am.rpg_autotiles)
        self.assertIsNotNone(live_am.get_pixmap(self.autotile.id))

        # Project stamps and folder metadata are restored.
        self.assertEqual(len(project.project_stamps), 1)
        self.assertEqual(project.project_stamps[0]["name"], "Domek")
        self.assertIn("Budynki/Domki", live_stamps.folders)
        live_stamps.bind_project(project)
        restored_stamp = live_stamps.stamps.get(self.project_stamp.id)
        self.assertIsNotNone(restored_stamp)
        self.assertEqual(restored_stamp.scope, "project")
        self.assertEqual(restored_stamp.folder, "Budynki/Domki")

        # Project model content survives the round-trip.
        self.assertEqual(project.name, "Transakcja")
        tile = project.get_active_layer().get_tile(1, 1)
        self.assertIsNotNone(tile)
        self.assertEqual(tile.asset_id, self.asset.id)


if __name__ == "__main__":
    unittest.main()
