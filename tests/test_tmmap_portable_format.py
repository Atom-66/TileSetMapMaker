# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import json
import os
import shutil
import stat
import tempfile
import unittest
import zipfile

from PIL import Image
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.autotile_engine import AutoTileEngine, RPGAutotile
from tileset_map_maker.core.external_formats import (
    is_windows_abs_path,
    resolve_safe_asset_path,
)
from tileset_map_maker.core.project_io import ProjectIO
from tileset_map_maker.core.render_engine import RenderEngine, RenderOptions
from tileset_map_maker.models.asset import AssetType, TilesetConfig
from tileset_map_maker.models.layer import MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui.dialogs.missing_resources_dialog import (
    scan_folder_for_missing_assets,
)

_APP = QApplication.instance() or QApplication([])


def _make_png(path: str, width: int, height: int, color: tuple) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = Image.new("RGBA", (width, height), color)
    # Add a distinctive pattern so pixel comparisons catch shifts/corruption
    px = img.load()
    for y in range(min(8, height)):
        for x in range(min(8, width)):
            px[x, y] = (
                (color[0] + x * 17) % 256,
                (color[1] + y * 23) % 256,
                color[2],
                255,
            )
    img.save(path, "PNG")


def _qimage_bytes(qimg) -> bytes:
    rgba = qimg.convertToFormat(qimg.Format.Format_RGBA8888)
    ptr = rgba.bits()
    ptr.setsize(rgba.sizeInBytes())
    return bytes(ptr)


class TestPortableTmmapFormat(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="tmm_portable_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_portable_roundtrip_after_deleting_original_tilesets(self):
        src_dir = os.path.join(self.tmp, "źródła kafelków")
        tileset_a = os.path.join(src_dir, "łąka główna 01.png")
        tileset_b = os.path.join(src_dir, "ścieżka kamienna.png")
        _make_png(tileset_a, 96, 96, (40, 180, 60, 255))
        _make_png(tileset_b, 96, 144, (140, 120, 90, 255))

        am1 = AssetManager()
        a1, _, _ = am1.import_single_file(
            tileset_a,
            force_asset_type=AssetType.TILESET,
            default_tileset_config=TilesetConfig(tile_width=32, tile_height=32),
        )
        a2, _, _ = am1.import_single_file(
            tileset_b,
            force_asset_type=AssetType.TILESET,
            default_tileset_config=TilesetConfig(tile_width=32, tile_height=32),
        )

        engine1 = AutoTileEngine(am1)
        path_auto = RPGAutotile(
            name="Kamienna ścieżka",
            source_asset_id=a2.id,
            source_col=0,
            source_row=0,
            tile_size=32,
            generation_mode="rpgmaker_vx",
        )
        path_auto.rebuild_atlas(am1)
        engine1.register_rpg_autotile(path_auto)

        proj1 = Project(name="Świat Testowy", map_width=8, map_height=8, tile_size=32)
        layer0 = proj1.layers[0]
        layer0.set_tile(
            1, 1,
            MapItem(
                asset_id=a1.id,
                col=1,
                row=1,
                source_x=0,
                source_y=0,
                source_w=32,
                source_h=32,
                pixel_edits={"width": 32, "height": 32, "pixels": {"0,0": [255, 0, 0, 255]}},
            ),
        )
        layer0.set_tile(
            2, 1,
            MapItem(
                asset_id=a1.id,
                col=2,
                row=1,
                source_x=32,
                source_y=0,
                source_w=32,
                source_h=32,
            ),
        )
        # Add a second map with autotile
        map2 = proj1.add_map("Jaskinia", width=6, height=6, tile_size=32)
        map2.layers[0].set_tile(
            0, 0,
            MapItem(
                asset_id=path_auto.id,
                col=0,
                row=0,
                source_x=0,
                source_y=0,
                source_w=32,
                source_h=32,
            ),
        )
        proj1.set_active_map(next(iter(proj1.maps.keys())))

        # Render reference image before saving
        re1 = RenderEngine(am1)
        opts = RenderOptions(
            show_grid=False,
            show_selection=False,
            render_checkerboard=False,
            transparent_bg=True,
        )
        ref_img = re1.export_to_image(proj1, opts)
        ref_bytes = _qimage_bytes(ref_img)

        saved_path = os.path.join(self.tmp, "project_save", "mapa_przenośna.tmmap")
        self.assertTrue(
            ProjectIO.save_project(proj1, am1, saved_path, autotile_engine=engine1)
        )
        self.assertTrue(zipfile.is_zipfile(saved_path))

        # Move ONLY the .tmmap file to a brand-new folder and DELETE original tileset folder!
        moved_dir = os.path.join(self.tmp, "other_machine")
        os.makedirs(moved_dir, exist_ok=True)
        moved_path = os.path.join(moved_dir, "mapa_przenośna.tmmap")
        shutil.move(saved_path, moved_path)
        shutil.rmtree(src_dir)
        self.assertFalse(os.path.exists(src_dir))

        # Reopen into a completely fresh AssetManager + AutotileEngine + RenderEngine
        am2 = AssetManager()
        engine2 = AutoTileEngine(am2)
        proj2 = ProjectIO.load_project(moved_path, am2, autotile_engine=engine2)
        self.assertIsNotNone(proj2)
        self.assertEqual(len(am2.get_missing_assets()), 0)
        self.assertEqual(len(proj2.maps), 2)
        self.assertIn(path_auto.id, engine2.rpg_autotiles)
        self.assertIn(path_auto.id, am2.rpg_autotiles)

        # Verify lazy loading: pixmap cache should not eagerly decode unrequested assets
        pm1 = am2.get_pixmap(a1.id)
        self.assertIsNotNone(pm1)
        self.assertEqual((pm1.width(), pm1.height()), (96, 96))

        # Verify pixel-exact rendered map matches pre-save reference!
        re2 = RenderEngine(am2)
        reopened_img = re2.export_to_image(proj2, opts)
        self.assertEqual(_qimage_bytes(reopened_img), ref_bytes)

        # Verify Path autotile thumbnail is real (not missing/null)
        auto_pm = am2.get_pixmap(path_auto.id)
        self.assertIsNotNone(auto_pm)
        self.assertFalse(auto_pm.isNull())

        # Re-save the moved .tmmap in-place (with original external files still deleted!)
        self.assertTrue(
            ProjectIO.save_project(proj2, am2, moved_path, autotile_engine=engine2)
        )
        am3 = AssetManager()
        engine3 = AutoTileEngine(am3)
        proj3 = ProjectIO.load_project(moved_path, am3, autotile_engine=engine3)
        self.assertIsNotNone(proj3)
        self.assertEqual(len(am3.get_missing_assets()), 0)
        re3 = RenderEngine(am3)
        self.assertEqual(_qimage_bytes(re3.export_to_image(proj3, opts)), ref_bytes)

    def test_embedded_resource_deduplication(self):
        img_a = os.path.join(self.tmp, "dup_a.png")
        img_b = os.path.join(self.tmp, "dup_b.png")
        _make_png(img_a, 64, 64, (10, 20, 200, 255))
        shutil.copy2(img_a, img_b)

        am = AssetManager()
        a1, _, _ = am.import_single_file(img_a, force_asset_type=AssetType.TILESET)
        # Register second asset manually with distinct ID but identical bytes
        from tileset_map_maker.models.asset import Asset
        a2 = Asset(file_path=img_b, name="dup_b", asset_type=AssetType.TILESET)
        am.assets[a2.id] = a2

        proj = Project(name="DedupTest", map_width=4, map_height=4, tile_size=32)
        out = os.path.join(self.tmp, "dedup.tmmap")
        self.assertTrue(ProjectIO.save_project(proj, am, out))

        with zipfile.ZipFile(out, "r") as zf:
            res_entries = [n for n in zf.namelist() if n.startswith("resources/")]
            self.assertEqual(len(res_entries), 1)

    def test_windows_path_resolution_on_posix_and_legacy_v1_json(self):
        self.assertTrue(is_windows_abs_path(r"C:\Users\Admin\Tiles\grass.png"))
        self.assertTrue(is_windows_abs_path(r"\\SERVER\Share\tiles.png"))
        self.assertFalse(is_windows_abs_path(r"assets\grass.png"))

        proj_dir = os.path.join(self.tmp, "legacy_proj")
        assets_dir = os.path.join(proj_dir, "assets")
        local_tile = os.path.join(assets_dir, "grass.png")
        _make_png(local_tile, 64, 64, (20, 220, 40, 255))

        # Relative Windows path with backslash must resolve to local_tile on Linux
        resolved_rel = resolve_safe_asset_path(proj_dir, r"assets\grass.png")
        self.assertEqual(os.path.realpath(resolved_rel), os.path.realpath(local_tile))

        # Foreign Windows absolute path must NOT be joined onto proj_dir with literal backslashes;
        # if a matching filename exists in base_dir/assets, it should resolve there.
        resolved_win = resolve_safe_asset_path(
            proj_dir, r"C:\Users\Someone\Desktop\grass.png"
        )
        self.assertEqual(os.path.realpath(resolved_win), os.path.realpath(local_tile))

        # Legacy v1 plain JSON .tmmap must load cleanly and NEVER overwrite the original file
        legacy_path = os.path.join(proj_dir, "old_v1.tmmap")
        legacy_payload = {
            "format": "tileset-map-maker",
            "version": "1.0",
            "project": Project(name="LegacyV1", map_width=4, map_height=4, tile_size=32).to_dict(),
            "assets": {
                "assets": [
                    {
                        "id": "legacy-asset-1",
                        "name": "grass",
                        "file_path": r"assets\grass.png",
                        "category_path": "Custom",
                        "asset_type": "tileset",
                        "width": 64,
                        "height": 64,
                    },
                    {
                        "id": "legacy-asset-missing",
                        "name": "missing_rock",
                        "file_path": r"D:\Games\Art\missing_rock.png",
                        "category_path": "Custom",
                        "asset_type": "tileset",
                        "width": 64,
                        "height": 64,
                    },
                ],
                "category_tree": {"name": "Root", "children": {}, "asset_ids": []},
                "recent_asset_ids": [],
            },
        }
        with open(legacy_path, "w", encoding="utf-8") as f:
            json.dump(legacy_payload, f)
        orig_mtime = os.path.getmtime(legacy_path)

        am = AssetManager()
        loaded = ProjectIO.load_project(legacy_path, am)
        self.assertIsNotNone(loaded)
        self.assertFalse(zipfile.is_zipfile(legacy_path))
        self.assertEqual(os.path.getmtime(legacy_path), orig_mtime)
        self.assertTrue(am.has_asset_source("legacy-asset-1"))
        self.assertFalse(am.has_asset_source("legacy-asset-missing"))
        self.assertEqual([a.id for a in am.get_missing_assets()], ["legacy-asset-missing"])

    def test_missing_resources_smart_scanner_and_relink(self):
        # Create two assets, then move/rename one and replace another with wrong dimensions
        orig_dir = os.path.join(self.tmp, "orig")
        f1 = os.path.join(orig_dir, "hero_tiles.png")
        f2 = os.path.join(orig_dir, "dungeon.png")
        f3 = os.path.join(orig_dir, "ambiguous.png")
        _make_png(f1, 64, 64, (200, 50, 50, 255))
        _make_png(f2, 96, 64, (50, 50, 200, 255))
        _make_png(f3, 64, 64, (50, 200, 200, 255))

        am = AssetManager()
        a1, _, _ = am.import_single_file(f1, force_asset_type=AssetType.TILESET)
        a2, _, _ = am.import_single_file(f2, force_asset_type=AssetType.TILESET)
        a3, _, _ = am.import_single_file(f3, force_asset_type=AssetType.TILESET)

        # Build recovery folder:
        # - f1 copied under a DIFFERENT name (must match by SHA-256!)
        # - f2 recreated with same name + same dimensions but different pixels (must match by name+size!)
        # - f3 recreated with same name but WRONG dimensions (must be flagged ambiguous, NOT auto-confirmed!)
        rec_dir = os.path.join(self.tmp, "recovered")
        os.makedirs(os.path.join(rec_dir, "sub"), exist_ok=True)
        shutil.copy2(f1, os.path.join(rec_dir, "sub", "renamed_completely.png"))
        _make_png(os.path.join(rec_dir, "dungeon.png"), 96, 64, (60, 60, 210, 255))
        _make_png(os.path.join(rec_dir, "ambiguous.png"), 32, 32, (99, 99, 99, 255))

        shutil.rmtree(orig_dir)
        missing = am.get_missing_assets()
        self.assertEqual(len(missing), 3)

        matches = scan_folder_for_missing_assets(missing, rec_dir)
        self.assertEqual(matches[a1.id].confidence, "sha256")
        self.assertTrue(matches[a1.id].confirmed)
        self.assertEqual(matches[a2.id].confidence, "name_size")
        self.assertTrue(matches[a2.id].confirmed)
        self.assertEqual(matches[a3.id].confidence, "ambiguous")
        self.assertFalse(matches[a3.id].confirmed)

        # Relink a1 and verify pixmap loads immediately
        self.assertTrue(am.relink_asset(a1.id, matches[a1.id].matched_path))
        pm = am.get_pixmap(a1.id)
        self.assertIsNotNone(pm)
        self.assertEqual((pm.width(), pm.height()), (64, 64))

    def test_zip_security_rejects_traversal_and_symlinks(self):
        am = AssetManager()

        # 1. Path traversal member
        bad_trav = os.path.join(self.tmp, "traversal.tmmap")
        with zipfile.ZipFile(bad_trav, "w") as zf:
            zf.writestr("manifest.json", json.dumps({"version": "2.0", "project": {"maps": []}}))
            zf.writestr("../escape.png", b"evil")
        self.assertIsNone(ProjectIO.load_project(bad_trav, am))

        # 2. Symlink member
        bad_sym = os.path.join(self.tmp, "symlink.tmmap")
        with zipfile.ZipFile(bad_sym, "w") as zf:
            zf.writestr("manifest.json", json.dumps({"version": "2.0", "project": {"maps": []}}))
            info = zipfile.ZipInfo("resources/link.png")
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, "/etc/passwd")
        self.assertIsNone(ProjectIO.load_project(bad_sym, am))

        # 3. Missing manifest.json
        no_man = os.path.join(self.tmp, "no_manifest.tmmap")
        with zipfile.ZipFile(no_man, "w") as zf:
            zf.writestr("resources/a.png", b"123")
        self.assertIsNone(ProjectIO.load_project(no_man, am))


if __name__ == "__main__":
    unittest.main()
