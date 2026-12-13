# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.external_formats import TiledTMX
from tileset_map_maker.core.history import HistoryManager
from tileset_map_maker.core.pixel_editor import (
    PixelEditorEngine,
    compute_brush_pixels,
    has_pixel_edits,
)
from tileset_map_maker.core.project_io import ProjectIO
from tileset_map_maker.core.render_engine import RenderEngine
from tileset_map_maker.core.tileset_exporter import export_map_selected_tiles
from tileset_map_maker.models.asset import TilesetConfig
from tileset_map_maker.models.layer import ItemType, MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui.dialogs.pixel_editor_dialog import PixelEditorDialog


class TestIntegratedPixelEditor(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def _build_diagonal_wall_fixture(self, tmpdir: str, tile_size: int = 32):
        """
        3-tile RGBA sheet:
          - tile 0: grass (0, 180, 0, 255)
          - tile 1: stone floor (130, 130, 130, 255)
          - tile 2: diagonal wall (90, 55, 30, 255) along bottom-right diagonal (x + y >= tile_size)
        """
        sheet_path = os.path.join(tmpdir, "world.png")
        sheet = Image.new("RGBA", (tile_size * 3, tile_size), (0, 0, 0, 0))
        for y in range(tile_size):
            for x in range(tile_size):
                sheet.putpixel((x, y), (0, 180, 0, 255))
                sheet.putpixel((tile_size + x, y), (130, 130, 130, 255))
                if x + y >= tile_size:
                    sheet.putpixel((tile_size * 2 + x, y), (90, 55, 30, 255))
        sheet.save(sheet_path)

        am = AssetManager()
        asset, _, _ = am.import_single_file(
            sheet_path,
            default_tileset_config=TilesetConfig(tile_width=tile_size, tile_height=tile_size),
        )
        project = Project(map_width=6, map_height=6, tile_size=tile_size)
        l_grass = project.get_active_layer()
        l_grass.name = "Grass"
        l_stone = project.add_layer("Stone Floor")
        l_wall = project.add_layer("Diagonal Wall")

        def _t(c: int, r: int, idx: int) -> MapItem:
            return MapItem(
                asset_id=asset.id, col=c, row=r, item_type=ItemType.TILE,
                source_x=idx * tile_size, source_y=0,
                source_w=tile_size, source_h=tile_size,
                dest_w=tile_size, dest_h=tile_size,
            )

        for r in range(6):
            for c in range(6):
                l_grass.set_tile(c, r, _t(c, r, 0))

        # Protruding stone floor at (1,1) + unmodified control instance at (4,4)
        l_stone.set_tile(1, 1, _t(1, 1, 1))
        l_stone.set_tile(2, 1, _t(2, 1, 1))
        l_stone.set_tile(4, 4, _t(4, 4, 1))
        l_wall.set_tile(1, 1, _t(1, 1, 2))

        history = HistoryManager()
        re = RenderEngine(am)
        return project, re, am, history, asset, sheet_path, (l_grass, l_stone, l_wall)

    def test_mandatory_three_layer_non_destructive_workflow(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            project, re, am, history, asset, sheet_path, (l_grass, l_stone, l_wall) = (
                self._build_diagonal_wall_fixture(tmpdir, 32)
            )
            sel = [(1, 1), (2, 1), (1, 2), (2, 2)]

            # 1-4. Open Edit Map Pixels for 2x2 area, select Stone Floor layer, all layers visible
            dlg = PixelEditorDialog.for_map_selection(project, re, am, history, sel)
            self.assertIsNotNone(dlg)
            dlg.active_layer_id = l_stone.id

            # 5-6. Erase protruding top-left stone pixels (0..7, 0..7) with 1px Pixel Eraser
            eng = dlg.active_engine()
            eng.begin_stroke()
            for y in range(8):
                for x in range(8):
                    eng.apply_brush_at(x, y, "eraser", size=1, shape="square")
            self.assertTrue(eng.end_stroke())

            # 7-8. Under erased pixels -> green grass visible; diagonal wall intact at (28, 28)
            comp = dlg.compose_display_image(ignore_preview_dim=True)
            self.assertEqual(comp.pixelColor(2, 2), QColor(0, 180, 0, 255))
            self.assertEqual(comp.pixelColor(28, 28), QColor(90, 55, 30, 255))

            # 9. Apply changes (1 atomic Undo command)
            modified_count = dlg.apply_map_changes_programmatic()
            self.assertEqual(modified_count, 1)
            dlg.close()

            # 10. Control instance at (4,4) and source tileset PNG remain 100% untouched
            self.assertTrue(has_pixel_edits(l_stone.get_tile(1, 1).pixel_edits))
            self.assertIsNone(l_stone.get_tile(4, 4).pixel_edits)
            with Image.open(sheet_path) as src_im:
                self.assertEqual(src_im.getpixel((32 + 2, 2)), (130, 130, 130, 255))

            # 11-12. Save project & reload -> pixel_edits preserved
            proj_path = os.path.join(tmpdir, "test_proj.tmmap")
            self.assertTrue(ProjectIO.save_project(project, am, proj_path))
            am2 = AssetManager()
            reloaded = ProjectIO.load_project(proj_path, am2)
            self.assertIsNotNone(reloaded)
            reloaded_stone = [l for l in reloaded.layers if l.name == "Stone Floor"][0]
            self.assertTrue(has_pixel_edits(reloaded_stone.get_tile(1, 1).pixel_edits))
            self.assertIsNone(reloaded_stone.get_tile(4, 4).pixel_edits)

            # 13. Export Selected Layer (Stone Floor) -> erased pixel at (2,2) is transparent
            out_stone = os.path.join(tmpdir, "exp_stone")
            export_map_selected_tiles(
                project, re, [(1, 1)], out_stone,
                output_format="folder", layer_mode="selected_layer", layer_id=l_stone.id,
            )
            with Image.open(os.path.join(out_stone, "tile_001.png")) as im:
                self.assertEqual(im.getpixel((2, 2))[3], 0)
                self.assertEqual(im.getpixel((15, 15)), (130, 130, 130, 255))

            # 14-15. Export All Visible Layers -> green grass at (2,2), stone at (12,12), wall at (28,28)
            out_all = os.path.join(tmpdir, "exp_all")
            export_map_selected_tiles(
                project, re, [(1, 1)], out_all,
                output_format="folder", layer_mode="all_visible",
            )
            with Image.open(os.path.join(out_all, "tile_001.png")) as im:
                self.assertEqual(im.getpixel((2, 2)), (0, 180, 0, 255))
                self.assertEqual(im.getpixel((12, 12)), (130, 130, 130, 255))
                self.assertEqual(im.getpixel((28, 28)), (90, 55, 30, 255))

            # TMX Export generates auxiliary _pixel_edits.png tileset
            tmx_path = os.path.join(tmpdir, "map.tmx")
            TiledTMX.export_project(project, am, tmx_path)
            self.assertTrue(os.path.isfile(os.path.join(tmpdir, "assets", "map_pixel_edits.png")))
            tree = ET.parse(tmx_path)
            ts_names = [el.get("name") for el in tree.getroot().findall("tileset")]
            self.assertIn("map_pixel_edits", ts_names)

            # 16. Restore part of erased pixels -> stone color returns at (2,2)
            dlg2 = PixelEditorDialog.for_map_selection(project, re, am, history, [(1, 1)])
            dlg2.active_layer_id = l_stone.id
            eng2 = dlg2.active_engine()
            eng2.begin_stroke()
            eng2.apply_brush_at(2, 2, "restore", size=1, shape="square")
            eng2.end_stroke()
            dlg2.apply_map_changes_programmatic()
            dlg2.close()
            out_restored = os.path.join(tmpdir, "exp_restored")
            export_map_selected_tiles(
                project, re, [(1, 1)], out_restored,
                output_format="folder", layer_mode="selected_layer", layer_id=l_stone.id,
            )
            with Image.open(os.path.join(out_restored, "tile_001.png")) as im:
                self.assertEqual(im.getpixel((2, 2)), (130, 130, 130, 255))
                self.assertEqual(im.getpixel((5, 5))[3], 0)

            # 17. Main Undo & Redo cleanly reverts/reapplies pixel edits
            history.undo()  # undo restore
            history.undo()  # undo initial erase
            self.assertIsNone(l_stone.get_tile(1, 1).pixel_edits)
            history.redo()
            self.assertTrue(has_pixel_edits(l_stone.get_tile(1, 1).pixel_edits))

    def test_pixel_engine_tools_and_backward_compatibility(self) -> None:
        # Engine tools: pencil, continuous stroke, flood fill, selection, copy/paste, flip/rot, undo/redo
        img = QImage(16, 12, QImage.Format.Format_ARGB32)
        img.fill(QColor(0, 0, 0, 0))
        eng = PixelEditorEngine(img)

        # Continuous diagonal stroke (no gaps)
        eng.begin_stroke()
        eng.apply_stroke_line(0, 0, 10, 10, "pencil", size=1, shape="square", color=QColor(255, 0, 0, 255))
        self.assertTrue(eng.end_stroke())
        for i in range(11):
            self.assertEqual(eng.image.pixelColor(i, i), QColor(255, 0, 0, 255))

        # Shared footprint matches square & circle
        sq = compute_brush_pixels(5, 5, 3, "square", 16, 12)
        self.assertEqual(len(sq), 9)
        circ = compute_brush_pixels(5, 5, 5, "circle", 16, 12)
        self.assertGreater(len(circ), 9)
        self.assertLess(len(circ), 25)

        # Flood fill inside selection
        eng.selection = {(x, y) for y in range(4) for x in range(4)}
        filled = eng.flood_fill(3, 0, QColor(0, 255, 0, 255), tolerance=0)
        self.assertGreater(filled, 0)
        self.assertEqual(eng.image.pixelColor(3, 0), QColor(0, 255, 0, 255))

        # Transform flip_h & undo
        self.assertTrue(eng.transform_region("flip_h"))
        self.assertTrue(eng.undo())
        self.assertTrue(eng.redo())

        # Backward compatibility: MapItem.from_dict without pixel_edits
        legacy = MapItem.from_dict({"asset_id": "a1", "col": 0, "row": 0})
        self.assertIsNone(legacy.pixel_edits)
        self.assertNotIn("pixel_edits", legacy.to_dict())


if __name__ == "__main__":
    unittest.main()
