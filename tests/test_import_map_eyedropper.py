import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.project_io import ProjectIO
from tileset_map_maker.core.tools.base import BaseTool, ToolContext
from tileset_map_maker.core.tools.eyedropper import EyedropperTool


class TestImportMapEyedropper(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_png_picks_partial_edge_cell_and_paints_only_its_pixels(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "raster.png")
            image = QImage(21, 16, QImage.Format.Format_ARGB32)
            image.fill(QColor("red"))
            image.setPixelColor(20, 5, QColor("blue"))
            self.assertTrue(image.save(path))
            assets = AssetManager()
            for mode in ("reference", "raster"):
                with self.subTest(mode=mode):
                    project = ProjectIO.import_png_as_map(path, assets, mode=mode, tile_size=16)
                    self.assertIsNotNone(project, ProjectIO.get_last_error())
                    context = ToolContext(project, assets, active_layer=project.get_active_layer())
                    EyedropperTool().on_press(1, 0, context)
                    tile = BaseTool.create_item_from_selection(0, 0, context)
                    self.assertEqual((tile.source_x, tile.source_y, tile.source_w, tile.source_h), (16, 0, 5, 16))
                    self.assertEqual((tile.dest_w, tile.dest_h), (5, 16))
                    self.assertEqual(assets.get_image(tile.asset_id).pixelColor(20, 5), QColor("blue"))

    def test_tmx_picks_transformed_tile_in_offset_group_using_external_tileset(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "sets").mkdir()
            atlas = QImage(34, 16, QImage.Format.Format_ARGB32)
            atlas.fill(QColor("blue"))
            self.assertTrue(atlas.save(str(root / "atlas.png")))
            (root / "sets" / "atlas.tsx").write_text(
                '<tileset name="Atlas" tilewidth="16" tileheight="16" spacing="2" columns="2" tilecount="2">'
                '<image source="../atlas.png" width="34" height="16"/></tileset>',
                encoding="utf-8",
            )
            path = root / "map.tmx"
            path.write_text(
                '<map orientation="orthogonal" width="3" height="1" tilewidth="16" tileheight="16">'
                '<tileset firstgid="10" source="sets/atlas.tsx"/>'
                '<group name="Parent" offsetx="16"><group name="Child" opacity="0.5">'
                '<layer name="Tiles" width="3" height="1"><data encoding="csv">2415919115,0,0</data></layer>'
                '</group></group><layer name="Empty" width="3" height="1"><data encoding="csv">0,0,0</data></layer>'
                '</map>',
                encoding="utf-8",
            )
            assets = AssetManager()
            project = ProjectIO.import_tmx(str(path), assets)
            self.assertIsNotNone(project, ProjectIO.get_last_error())
            self.assertEqual(ProjectIO.get_last_warnings(), [])
            layer = next(layer for layer in project.layers if layer.name == "Tiles")
            self.assertEqual(project.get_effective_opacity(layer), 0.5)
            self.assertEqual(layer.offset_x, 16)
            context = ToolContext(project, assets, active_layer=project.get_active_layer())
            EyedropperTool().on_press(1, 0, context)
            tile = BaseTool.create_item_from_selection(0, 0, context)
            self.assertEqual((tile.source_x, tile.source_y, tile.source_w, tile.source_h), (18, 0, 16, 16))
            self.assertTrue(tile.flip_x)

    def test_tmx_recovers_local_atlas_for_broken_relative_and_windows_references(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            atlas = QImage(32, 17, QImage.Format.Format_ARGB32)
            atlas.fill(QColor("blue"))
            self.assertTrue(atlas.save(str(root / "Fusion_Tileset.png")))
            path = root / "map.tmx"
            path.write_text(
                '<map orientation="orthogonal" width="2" height="1" tilewidth="16" tileheight="16">'
                '<tileset firstgid="1" source="../Fusion Tileset.tsx"/>'
                '<tileset firstgid="3" source="F:/MAPY_GRY/Fusion Tileset.tsx"/>'
                '<tileset firstgid="5" source="unused.tsx"/>'
                '<layer name="Tiles" width="2" height="1"><data encoding="csv">2,4</data></layer>'
                '</map>',
                encoding="utf-8",
            )
            assets = AssetManager()
            project = ProjectIO.import_tmx(str(path), assets)
            self.assertIsNotNone(project, ProjectIO.get_last_error())
            layer = project.get_active_layer()
            context = ToolContext(project, assets, active_layer=layer)
            for col in range(2):
                self.assertEqual(layer.get_tile(col, 0).source_x, 16)
                EyedropperTool().on_press(col, 0, context)
                tile = BaseTool.create_item_from_selection(0, 0, context)
                self.assertEqual((tile.source_x, tile.source_y, tile.source_w, tile.source_h), (16, 0, 16, 16))
            self.assertEqual(sum("Fusion_Tileset.png" in warning for warning in ProjectIO.get_last_warnings()), 2)
