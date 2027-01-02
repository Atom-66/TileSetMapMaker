import os
import tempfile
import unittest
import xml.etree.ElementTree as ET

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.external_formats import ExternalFormatError, TiledTMX
from tileset_map_maker.core.project_io import ProjectIO
from tileset_map_maker.core.render_engine import RenderEngine, RenderOptions
from tileset_map_maker.models.asset import AssetType, TilesetConfig
from tileset_map_maker.models.layer import CollisionObject, MapItem
from tileset_map_maker.models.project import Project


class TestTmxExportGroupVisibility(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sheet_path = os.path.join(self.tmp.name, "sheet.png")
        image = QImage(64, 64, QImage.Format.Format_ARGB32)
        image.fill(QColor(40, 180, 60))
        image.setPixelColor(36, 4, QColor(60, 100, 220))
        self.assertTrue(image.save(self.sheet_path))
        self.manager = AssetManager()
        self.asset, _, error = self.manager.import_single_file(
            self.sheet_path, force_asset_type=AssetType.TILESET
        )
        self.assertIsNotNone(self.asset, error)
        self.asset.tileset_config = TilesetConfig(tile_width=32, tile_height=32)
        self.project = Project(name="TMX", map_width=2, map_height=2, tile_size=32)

    def tearDown(self):
        self.tmp.cleanup()

    def _tile(self, asset_id=None, source_x=0, source_y=0):
        return MapItem(
            asset_id or self.asset.id,
            0,
            0,
            source_x=source_x,
            source_y=source_y,
            source_w=32,
            source_h=32,
            dest_w=32,
            dest_h=32,
        )

    def test_hidden_group_round_trip_keeps_effective_visibility_and_opacity(self):
        group = self.project.add_group("Hidden Group")
        group.visible = False
        group.opacity = 0.5
        group.offset_x = 8.0
        group.properties = {"folder_note": "keep"}
        child = self.project.add_layer("Child Tiles", group_id=group.id)
        child.opacity = 0.8
        child.set_tile(0, 0, self._tile())
        visible = self.project.add_layer("Visible")
        visible.set_tile(1, 0, self._tile())

        tmx_path = os.path.join(self.tmp.name, "hidden_group.tmx")
        TiledTMX.export_project(self.project, self.manager, tmx_path)
        root = ET.parse(tmx_path).getroot()
        group_node = root.find("group")
        self.assertIsNotNone(group_node)
        self.assertEqual(group_node.get("name"), "Hidden Group")
        self.assertEqual(group_node.get("visible"), "0")
        self.assertAlmostEqual(float(group_node.get("opacity")), 0.5, places=2)
        self.assertAlmostEqual(float(group_node.get("offsetx")), 8.0, places=2)
        child_node = group_node.find("layer")
        self.assertIsNotNone(child_node)
        self.assertEqual(child_node.get("name"), "Child Tiles")

        imported_assets = AssetManager()
        imported = ProjectIO.import_tmx(tmx_path, imported_assets)
        self.assertIsNotNone(imported, ProjectIO.get_last_error())
        imported_group = next(
            layer for layer in imported.layers if layer.name == "Hidden Group"
        )
        self.assertTrue(imported_group.is_group)
        self.assertEqual(imported_group.id, group.id)
        self.assertFalse(imported_group.visible)
        self.assertAlmostEqual(imported_group.opacity, 0.5, places=2)
        self.assertEqual(imported_group.properties, {"folder_note": "keep"})
        imported_child = next(
            layer for layer in imported.layers if layer.name == "Child Tiles"
        )
        self.assertEqual(imported_child.group_id, imported_group.id)
        self.assertAlmostEqual(imported_child.offset_x, 8.0, places=2)
        self.assertFalse(imported.get_effective_visible(imported_child))
        self.assertAlmostEqual(imported.get_effective_opacity(imported_child), 0.4, places=2)

        rendered = QImage(64, 64, QImage.Format.Format_ARGB32)
        rendered.fill(QColor(0, 0, 0, 0))
        painter = QPainter(rendered)
        RenderEngine(imported_assets).render(
            painter,
            imported,
            RenderOptions(
                show_grid=False,
                show_selection=False,
                transparent_bg=True,
                render_checkerboard=False,
            ),
        )
        painter.end()
        self.assertEqual(rendered.pixelColor(16, 16).alpha(), 0)
        self.assertEqual(rendered.pixelColor(48, 16).green(), 180)

    def test_empty_tile_and_object_layers_keep_metadata(self):
        empty_tiles = self.project.get_active_layer()
        empty_tiles.name = "Empty Tiles"
        empty_tiles.visible = False
        empty_tiles.opacity = 0.35
        empty_tiles.offset_x = 5.0
        empty_tiles.offset_y = -3.0
        empty_tiles.properties = {"note": "keep", "count": 2}
        original_tile_id = empty_tiles.id
        empty_objects = self.project.add_layer(
            "Empty Collisions", layer_type="collision"
        )
        empty_objects.visible = False
        empty_objects.opacity = 0.6
        empty_objects.offset_x = 2.0
        empty_objects.offset_y = 4.0
        empty_objects.properties = {"tag": "col"}
        original_object_id = empty_objects.id

        tmx_path = os.path.join(self.tmp.name, "empty_layers.tmx")
        TiledTMX.export_project(self.project, self.manager, tmx_path)
        root = ET.parse(tmx_path).getroot()
        layer_node = next(
            node for node in root.findall("layer") if node.get("name") == "Empty Tiles"
        )
        self.assertEqual(layer_node.get("visible"), "0")
        self.assertAlmostEqual(float(layer_node.get("opacity")), 0.35, places=2)
        self.assertAlmostEqual(float(layer_node.get("offsetx")), 5.0, places=2)
        self.assertAlmostEqual(float(layer_node.get("offsety")), -3.0, places=2)
        self.assertEqual(layer_node.find("data").text, "0,0,0,0")
        self.assertEqual(
            layer_node.find("./properties/property[@name='note']").get("value"), "keep"
        )
        object_node = next(
            node
            for node in root.findall("objectgroup")
            if node.get("name") == "Empty Collisions"
        )
        self.assertEqual(object_node.get("visible"), "0")
        self.assertAlmostEqual(float(object_node.get("opacity")), 0.6, places=2)
        self.assertEqual(
            object_node.find("./properties/property[@name='tag']").get("value"), "col"
        )

        imported = ProjectIO.import_tmx(tmx_path, AssetManager())
        self.assertIsNotNone(imported, ProjectIO.get_last_error())
        restored_tiles = next(
            layer for layer in imported.layers if layer.name == "Empty Tiles"
        )
        self.assertEqual(restored_tiles.id, original_tile_id)
        self.assertEqual(restored_tiles.layer_type, "tile")
        self.assertFalse(restored_tiles.visible)
        self.assertAlmostEqual(restored_tiles.opacity, 0.35, places=2)
        self.assertEqual((restored_tiles.offset_x, restored_tiles.offset_y), (5.0, -3.0))
        self.assertEqual(restored_tiles.properties, {"note": "keep", "count": 2})
        self.assertEqual(restored_tiles.tiles, {})
        restored_objects = next(
            layer for layer in imported.layers if layer.name == "Empty Collisions"
        )
        self.assertEqual(restored_objects.id, original_object_id)
        self.assertEqual(restored_objects.layer_type, "collision")
        self.assertFalse(restored_objects.visible)
        self.assertAlmostEqual(restored_objects.opacity, 0.6, places=2)
        self.assertEqual((restored_objects.offset_x, restored_objects.offset_y), (2.0, 4.0))
        self.assertEqual(restored_objects.properties, {"tag": "col"})

    def test_tile_without_gid_mapping_raises_with_layer_and_asset(self):
        layer = self.project.get_active_layer()
        layer.name = "Broken Layer"
        layer.set_tile(0, 0, self._tile(source_x=999, source_y=999))
        tmx_path = os.path.join(self.tmp.name, "broken_source.tmx")
        with self.assertRaises(ExternalFormatError) as context:
            TiledTMX.export_project(self.project, self.manager, tmx_path)
        message = str(context.exception)
        self.assertIn("Broken Layer", message)
        self.assertIn(self.asset.name, message)
        layer.set_tile(0, 0, None)

        missing_layer = self.project.add_layer("Missing Asset Layer")
        missing_layer.set_tile(0, 0, self._tile(asset_id="missing-asset"))
        tmx_path_2 = os.path.join(self.tmp.name, "broken_asset.tmx")
        with self.assertRaises(ExternalFormatError) as context_2:
            TiledTMX.export_project(self.project, self.manager, tmx_path_2)
        message_2 = str(context_2.exception)
        self.assertIn("Missing Asset Layer", message_2)
        self.assertIn("missing-asset", message_2)

    def test_objectgroup_does_not_override_paired_layer_properties(self):
        layer = self.project.get_active_layer()
        layer.name = "Paired"
        layer.visible = True
        layer.opacity = 0.9
        layer.offset_x = 3.0
        layer.offset_y = 4.0
        layer.properties = {"custom": "v"}
        layer.set_tile(0, 0, self._tile())
        layer.add_object(
            MapItem(
                self.asset.id,
                1,
                1,
                item_type="object",
                object_type="portal",
                free_x=40,
                free_y=40,
                properties={"target": "world"},
            )
        )
        layer.add_collision(CollisionObject(4, 4, 16, 16))

        tmx_path = os.path.join(self.tmp.name, "paired.tmx")
        TiledTMX.export_project(self.project, self.manager, tmx_path)
        tree = ET.parse(tmx_path)
        root = tree.getroot()
        object_group = root.find("objectgroup")
        self.assertIsNotNone(object_group)
        object_group.set("visible", "0")
        object_group.set("opacity", "0.2")
        object_group.set("offsetx", "99")
        object_group.set("offsety", "99")
        tree.write(tmx_path, encoding="utf-8", xml_declaration=True)

        imported = ProjectIO.import_tmx(tmx_path, AssetManager())
        self.assertIsNotNone(imported, ProjectIO.get_last_error())
        paired = [layer for layer in imported.layers if layer.name == "Paired"]
        self.assertEqual(len(paired), 1)
        layer_restored = paired[0]
        self.assertEqual(layer_restored.id, layer.id)
        self.assertEqual(layer_restored.layer_type, "tile")
        self.assertTrue(layer_restored.visible)
        self.assertAlmostEqual(layer_restored.opacity, 0.9, places=2)
        self.assertEqual((layer_restored.offset_x, layer_restored.offset_y), (3.0, 4.0))
        self.assertEqual(layer_restored.properties, {"custom": "v"})
        self.assertEqual(len(layer_restored.tiles), 1)
        self.assertEqual(len(layer_restored.objects), 1)
        self.assertEqual(len(layer_restored.collisions), 1)


if __name__ == "__main__":
    unittest.main()
