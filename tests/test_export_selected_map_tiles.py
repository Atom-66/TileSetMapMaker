# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
import sys
import tempfile
import unittest
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.render_engine import RenderEngine
from tileset_map_maker.core.tileset_exporter import (
    export_map_selected_tiles,
    export_tileset_to_zip,
    find_existing_map_tile_files,
)
from tileset_map_maker.models.asset import TilesetConfig
from tileset_map_maker.models.layer import ItemType, MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui.dialogs.export_selected_tiles_dialog import ExportSelectedTilesDialog


class TestExportSelectedMapTiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def _build_three_layer_fixture(self, tmpdir: str, tile_size: int = 32):
        """
        Creates a 3-tile RGBA sheet:
          - tile (0,0): solid green grass (0, 200, 0, 255)
          - tile (1,0): brown fence stripe at x=10..20 on transparent bg (150, 75, 0, 255)
          - tile (2,0): red decor square at x=0..6, y=0..6 on transparent bg (255, 0, 0, 255)
        and places them on 3 layers of a 6x6 map.
        """
        sheet_path = os.path.join(tmpdir, "sheet.png")
        sheet = Image.new("RGBA", (tile_size * 3, tile_size), (0, 0, 0, 0))
        # Tile 0: grass
        for y in range(tile_size):
            for x in range(tile_size):
                sheet.putpixel((x, y), (0, 200, 0, 255))
        # Tile 1: fence (vertical bar in middle)
        for y in range(tile_size):
            for x in range(10, 20):
                sheet.putpixel((tile_size + x, y), (150, 75, 0, 255))
        # Tile 2: decor (top-left corner 6x6 red square — asymmetric for flip/rotate test)
        for y in range(6):
            for x in range(6):
                sheet.putpixel((tile_size * 2 + x, y), (255, 0, 0, 255))
        sheet.save(sheet_path)

        am = AssetManager()
        asset, _, _ = am.import_single_file(
            sheet_path,
            default_tileset_config=TilesetConfig(tile_width=tile_size, tile_height=tile_size),
        )
        project = Project(map_width=6, map_height=6, tile_size=tile_size)
        l1 = project.get_active_layer()
        l1.name = "Grass"
        l2 = project.add_layer("Fence")
        l3 = project.add_layer("Decor")

        def _tile(col: int, row: int, src_col: int, **kwargs) -> MapItem:
            return MapItem(
                asset_id=asset.id,
                col=col,
                row=row,
                item_type=ItemType.TILE,
                source_x=src_col * tile_size,
                source_y=0,
                source_w=tile_size,
                source_h=tile_size,
                dest_w=tile_size,
                dest_h=tile_size,
                **kwargs,
            )

        # Fill 2x2 area (1,1)..(2,2) on L1 (grass)
        for r in (1, 2):
            for c in (1, 2):
                l1.set_tile(c, r, _tile(c, r, 0))

        # Place fence on only 2 cells of L2 ((1,1) and (2,1)) so (1,2),(2,2) are empty on L2
        l2.set_tile(1, 1, _tile(1, 1, 1))
        l2.set_tile(2, 1, _tile(2, 1, 1))

        # Place decor on L3: normal at (1,1), horizontally flipped at (2,1), rotated 90 deg at (1,2)
        l3.set_tile(1, 1, _tile(1, 1, 2))
        l3.set_tile(2, 1, _tile(2, 1, 2, flip_x=True))
        l3.set_tile(1, 2, _tile(1, 2, 2, rotation=90.0))

        project.is_modified = False
        re = RenderEngine(am)
        return project, re, asset, sheet_path, (l1, l2, l3)

    def test_all_acceptance_criteria(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            project, re, asset, sheet_path, (l1, l2, l3) = self._build_three_layer_fixture(tmpdir, 32)
            sel_2x2 = [(1, 1), (2, 1), (1, 2), (2, 2)]

            # 1. Selected Layer = L1 (Grass) -> 4 PNGs, pure green, no fence/decor
            dir_l1 = os.path.join(tmpdir, "out_l1")
            res1 = export_map_selected_tiles(
                project, re, sel_2x2, dir_l1,
                output_format="folder", layer_mode="selected_layer", layer_id=l1.id,
                filename_prefix="grass", include_empty=False,
            )
            self.assertEqual(res1.exported_count, 4)
            self.assertEqual(res1.skipped_empty_count, 0)
            self.assertEqual(sorted(os.listdir(dir_l1)), ["grass_001.png", "grass_002.png", "grass_003.png", "grass_004.png"])
            with Image.open(os.path.join(dir_l1, "grass_001.png")) as im:
                self.assertEqual(im.size, (32, 32))
                self.assertEqual(im.getpixel((2, 2)), (0, 200, 0, 255))
                self.assertEqual(im.getpixel((15, 15)), (0, 200, 0, 255))

            # 2. Selected Layer = L2 (Fence) with include_empty=True -> 4 PNGs (2 fence + 2 transparent)
            dir_l2_all = os.path.join(tmpdir, "out_l2_all")
            res2_all = export_map_selected_tiles(
                project, re, sel_2x2, dir_l2_all,
                output_format="folder", layer_mode="selected_layer", layer_id=l2.id,
                filename_prefix="fence", include_empty=True,
            )
            self.assertEqual(res2_all.exported_count, 4)
            with Image.open(os.path.join(dir_l2_all, "fence_001.png")) as im:
                self.assertEqual(im.getpixel((2, 2))[3], 0)  # transparent outside fence
                self.assertEqual(im.getpixel((15, 15)), (150, 75, 0, 255))
            with Image.open(os.path.join(dir_l2_all, "fence_003.png")) as im:
                self.assertEqual(im.getpixel((15, 15))[3], 0)  # empty cell exported as transparent PNG

            # L2 with include_empty=False -> skips 2 empty cells
            dir_l2_skip = os.path.join(tmpdir, "out_l2_skip")
            res2_skip = export_map_selected_tiles(
                project, re, sel_2x2, dir_l2_skip,
                output_format="folder", layer_mode="selected_layer", layer_id=l2.id,
                filename_prefix="fence", include_empty=False,
            )
            self.assertEqual(res2_skip.exported_count, 2)
            self.assertEqual(res2_skip.skipped_empty_count, 2)

            # 3. All Visible Layers -> 4 combined PNGs (NOT 12!), grass + fence + decor
            dir_all = os.path.join(tmpdir, "out_all")
            res_all = export_map_selected_tiles(
                project, re, sel_2x2, dir_all,
                output_format="folder", layer_mode="all_visible",
                filename_prefix="tile", include_empty=False,
            )
            self.assertEqual(res_all.exported_count, 4)
            # tile_001 = (1,1): red decor at (2,2), brown fence at (15,15), green grass at (28,28)
            with Image.open(os.path.join(dir_all, "tile_001.png")) as im:
                self.assertEqual(im.getpixel((2, 2)), (255, 0, 0, 255))
                self.assertEqual(im.getpixel((15, 15)), (150, 75, 0, 255))
                self.assertEqual(im.getpixel((28, 28)), (0, 200, 0, 255))

            # 6. Flipped (2,1 -> tile_002) and rotated 90° (1,2 -> tile_003) decor pixels
            with Image.open(os.path.join(dir_all, "tile_002.png")) as im:
                self.assertEqual(im.getpixel((29, 2)), (255, 0, 0, 255))  # flip_x moves top-left -> top-right
                self.assertEqual(im.getpixel((2, 2)), (0, 200, 0, 255))   # top-left is now grass
            with Image.open(os.path.join(dir_all, "tile_003.png")) as im:
                self.assertEqual(im.getpixel((29, 2)), (255, 0, 0, 255))  # 90° CW moves top-left -> top-right

            # 4. Hide Layer 3 -> decor omitted in combined export
            l3.visible = False
            dir_no_l3 = os.path.join(tmpdir, "out_no_l3")
            export_map_selected_tiles(
                project, re, sel_2x2, dir_no_l3,
                output_format="folder", layer_mode="all_visible",
                filename_prefix="tile", include_empty=False,
            )
            with Image.open(os.path.join(dir_no_l3, "tile_001.png")) as im:
                self.assertEqual(im.getpixel((2, 2)), (0, 200, 0, 255))  # grass instead of hidden red decor
            l3.visible = True

            # 8. ZIP export produces exact 4 PNG files
            zip_path = os.path.join(tmpdir, "map_tiles.zip")
            res_zip = export_map_selected_tiles(
                project, re, sel_2x2, zip_path,
                output_format="zip", layer_mode="all_visible",
                filename_prefix="tile", include_empty=False,
            )
            self.assertEqual(res_zip.exported_count, 4)
            with zipfile.ZipFile(zip_path, "r") as zf:
                self.assertEqual(sorted(zf.namelist()), ["tile_001.png", "tile_002.png", "tile_003.png", "tile_004.png"])

            # 9. Irregular L-shaped selection (3 cells) exports ONLY those 3 cells
            irregular = [(1, 1), (2, 1), (1, 2)]
            dir_irreg = os.path.join(tmpdir, "out_irreg")
            res_irreg = export_map_selected_tiles(
                project, re, irregular, dir_irreg,
                output_format="folder", layer_mode="all_visible",
                filename_prefix="tile", include_empty=True,
            )
            self.assertEqual(res_irreg.exported_count, 3)
            self.assertEqual(len(os.listdir(dir_irreg)), 3)

            # Overwrite detection helper works
            existing = find_existing_map_tile_files(dir_irreg, 3, "tile")
            self.assertEqual(len(existing), 3)

            # 10. Project never modified by any export
            self.assertFalse(project.is_modified)

            # 11. Existing Tileset Preview export_tileset_to_zip still works identically
            ts_zip = os.path.join(tmpdir, "tileset_preview.zip")
            ts_res = export_tileset_to_zip(sheet_path, "sheet", asset.tileset_config, ts_zip)
            self.assertEqual(ts_res.exported_count, 3)

            # Dialog constructs cleanly with active layer preselected
            dlg = ExportSelectedTilesDialog(project, re, sel_2x2)
            self.assertEqual(dlg.combo_layer.count(), 3)
            self.assertTrue(dlg.radio_all_visible.isChecked())
            dlg.close()

    def test_non_default_tile_size_48x48(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            project, re, _, _, _ = self._build_three_layer_fixture(tmpdir, 48)
            out_dir = os.path.join(tmpdir, "out_48")
            res = export_map_selected_tiles(
                project, re, [(1, 1)], out_dir,
                output_format="folder", layer_mode="all_visible",
            )
            self.assertEqual(res.tile_width, 48)
            self.assertEqual(res.tile_height, 48)
            with Image.open(os.path.join(out_dir, "tile_001.png")) as im:
                self.assertEqual(im.size, (48, 48))


if __name__ == "__main__":
    unittest.main()
