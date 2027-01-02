import base64
import os
import struct
import tempfile
import unittest
import xml.etree.ElementTree as ET

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.external_formats import ExternalFormatError, TiledTMX
from tileset_map_maker.core.project_io import ProjectIO


class TestTmxRectangularTiles(unittest.TestCase):
    """TMX import must preserve non-square tile sizes (tilewidth != tileheight)."""

    TILE_W = 32
    TILE_H = 48

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sheet_path = os.path.join(self.tmp.name, "sheet.png")
        # 2 columns x 2 rows of 32x48 tiles.
        sheet = QImage(64, 96, QImage.Format.Format_ARGB32)
        sheet.fill(QColor(30, 140, 60))
        sheet.setPixelColor(4, 4, QColor(200, 60, 40))
        self.assertTrue(sheet.save(self.sheet_path))

    def tearDown(self):
        self.tmp.cleanup()

    def _layers_xml(self, data_encoding: str) -> str:
        gids = [1, 0, 2, 0, 3, 0, 4, 0, 0]
        if data_encoding == "csv":
            data = (
                '<data encoding="csv">'
                + ",".join(str(g) for g in gids)
                + "</data>"
            )
        elif data_encoding == "base64":
            encoded = base64.b64encode(struct.pack("<9I", *gids)).decode("ascii")
            data = f'<data encoding="base64">{encoded}</data>'
        else:
            raise AssertionError(data_encoding)
        return (
            f'<layer name="Ground" width="3" height="3" x="1" y="2" offsetx="4" offsety="6">'
            f"{data}</layer>\n"
            '<objectgroup name="Objects">\n'
            '  <object id="1" name="Chest" type="chest" x="64" y="96" width="20" height="10"/>\n'
            '  <object id="2" name="Tall Stamp" gid="2" x="128" y="144" width="32" height="48"/>\n'
            '  <object id="3" name="Wall" type="collision" x="32" y="48" width="32" height="48"/>\n'
            "</objectgroup>\n"
            '<imagelayer name="Backdrop" x="1" y="2" offsetx="0" offsety="0">\n'
            '  <image source="sheet.png" width="64" height="96"/>\n'
            "</imagelayer>\n"
        )

    def _write_tmx(self, filename: str, data_encoding: str = "csv",
                   tilewidth: int = TILE_W, tileheight: int = TILE_H) -> str:
        path = os.path.join(self.tmp.name, filename)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                f'<map version="1.10" orientation="orthogonal" renderorder="right-down" '
                f'width="3" height="3" tilewidth="{tilewidth}" tileheight="{tileheight}">\n'
                f'  <tileset firstgid="1" name="Tall" tilewidth="{self.TILE_W}" '
                f'tileheight="{self.TILE_H}" tilecount="4" columns="2">\n'
                '    <tileoffset x="2" y="3"/>\n'
                '    <image source="sheet.png" width="64" height="96"/>\n'
                "  </tileset>\n"
                f"{self._layers_xml(data_encoding)}"
                "</map>\n"
            )
        return path

    def _assert_imported_geometry(self, project, manager):
        active_map = project.get_active_map()
        self.assertEqual((active_map.map_width, active_map.map_height), (3, 3))
        self.assertEqual(active_map.tile_width, self.TILE_W)
        self.assertEqual(active_map.tile_height, self.TILE_H)
        self.assertEqual(active_map.tile_size, self.TILE_W)
        self.assertEqual((project.tile_width, project.tile_height), (self.TILE_W, self.TILE_H))

        warnings = ProjectIO.get_last_warnings()
        self.assertFalse(
            any("kafelki" in warning.lower() and "32" in warning for warning in warnings),
            warnings,
        )

        ground = next(layer for layer in project.layers if layer.name == "Ground")
        self.assertEqual((ground.offset_x, ground.offset_y), (1 * 32.0 + 4.0, 2 * 48.0 + 6.0))

        expected = {
            (0, 0): (0, 0),
            (2, 0): (32, 0),
            (1, 1): (0, 48),
            (0, 2): (32, 48),
        }
        self.assertEqual(set(ground.tiles.keys()), set(expected.keys()))
        for (col, row), (sx, sy) in expected.items():
            item = ground.get_tile(col, row)
            self.assertIsNotNone(item)
            self.assertEqual((item.source_x, item.source_y), (sx, sy))
            self.assertEqual((item.source_w, item.source_h), (32, 48))
            self.assertEqual((item.dest_w, item.dest_h), (32, 48))
            self.assertEqual((item.offset_x, item.offset_y), (2, 3))
            self.assertEqual((item.col, item.row), (col, row))

        objects_layer = next(layer for layer in project.layers if layer.name == "Objects")
        objects = {obj.object_type or obj.interaction_label: obj for obj in objects_layer.objects}
        chest = objects["chest"]
        self.assertEqual((chest.free_x, chest.free_y), (64.0, 96.0))
        self.assertEqual((chest.col, chest.row), (2, 2))
        self.assertEqual((chest.dest_w, chest.dest_h), (20.0, 10.0))

        # Tile object: gid 2 (32x48) at tileoffset (2, 3) -> top-left (130, 99).
        tile_object = objects_layer.objects[1]
        self.assertTrue(tile_object.asset_id)
        self.assertEqual((tile_object.source_w, tile_object.source_h), (32, 48))
        self.assertEqual((tile_object.dest_w, tile_object.dest_h), (32.0, 48.0))
        self.assertAlmostEqual(tile_object.free_x, 130.0, places=2)
        self.assertAlmostEqual(tile_object.free_y, 99.0, places=2)
        self.assertEqual((tile_object.col, tile_object.row), (4, 2))

        self.assertEqual(len(objects_layer.collisions), 1)
        collision = objects_layer.collisions[0]
        self.assertEqual((collision.x, collision.y, collision.width, collision.height),
                         (32.0, 48.0, 32.0, 48.0))

        backdrop = next(layer for layer in project.layers if layer.name == "Backdrop")
        self.assertEqual(len(backdrop.objects), 1)
        image_item = backdrop.objects[0]
        self.assertEqual((image_item.free_x, image_item.free_y), (32.0, 96.0))
        self.assertEqual((image_item.col, image_item.row), (1, 2))
        self.assertEqual((image_item.dest_w, image_item.dest_h), (64.0, 96.0))
        self.assertIsNotNone(manager.get_pixmap(image_item.asset_id))

    def test_01_csv_import_preserves_rectangular_geometry(self):
        tmx_path = self._write_tmx("tall_csv.tmx", "csv")
        manager = AssetManager()
        project = ProjectIO.import_tmx(tmx_path, manager)
        self.assertIsNotNone(project, ProjectIO.get_last_error())
        self._assert_imported_geometry(project, manager)

    def test_02_base64_import_preserves_rectangular_geometry(self):
        tmx_path = self._write_tmx("tall_base64.tmx", "base64")
        manager = AssetManager()
        project = ProjectIO.import_tmx(tmx_path, manager)
        self.assertIsNotNone(project, ProjectIO.get_last_error())
        self._assert_imported_geometry(project, manager)

    def test_03_round_trip_export_import_preserves_geometry(self):
        source_tmx = self._write_tmx("tall_source.tmx", "csv")
        manager = AssetManager()
        project = ProjectIO.import_tmx(source_tmx, manager)
        self.assertIsNotNone(project, ProjectIO.get_last_error())

        exported = os.path.join(self.tmp.name, "tall_exported.tmx")
        TiledTMX.export_project(project, manager, exported)
        root = ET.parse(exported).getroot()
        self.assertEqual(root.get("tilewidth"), "32")
        self.assertEqual(root.get("tileheight"), "48")
        tileset = root.find("tileset")
        self.assertEqual(tileset.get("tilewidth"), "32")
        self.assertEqual(tileset.get("tileheight"), "48")

        reimport_manager = AssetManager()
        reloaded = ProjectIO.import_tmx(exported, reimport_manager)
        self.assertIsNotNone(reloaded, ProjectIO.get_last_error())
        active_map = reloaded.get_active_map()
        self.assertEqual((active_map.tile_width, active_map.tile_height), (32, 48))

        original_ground = next(layer for layer in project.layers if layer.name == "Ground")
        restored_ground = next(layer for layer in reloaded.layers if layer.name == "Ground")
        self.assertEqual(
            (restored_ground.offset_x, restored_ground.offset_y),
            (original_ground.offset_x, original_ground.offset_y),
        )
        self.assertEqual(set(restored_ground.tiles.keys()), set(original_ground.tiles.keys()))
        for key, original_item in original_ground.tiles.items():
            restored_item = restored_ground.get_tile(*key)
            self.assertEqual(
                (restored_item.source_x, restored_item.source_y,
                 restored_item.source_w, restored_item.source_h,
                 restored_item.dest_w, restored_item.dest_h),
                (original_item.source_x, original_item.source_y,
                 original_item.source_w, original_item.source_h,
                 original_item.dest_w, original_item.dest_h),
            )

        original_objects = next(layer for layer in project.layers if layer.name == "Objects")
        restored_objects = next(
            layer for layer in reloaded.layers if layer.name == "Objects Objects"
        )
        self.assertEqual(restored_objects.layer_type, "object")
        original_chest = next(o for o in original_objects.objects if o.object_type == "chest")
        restored_chest = next(o for o in restored_objects.objects if o.object_type == "chest")
        self.assertEqual(
            (restored_chest.col, restored_chest.row, restored_chest.free_x, restored_chest.free_y),
            (original_chest.col, original_chest.row, original_chest.free_x, original_chest.free_y),
        )
        self.assertEqual(
            (restored_chest.dest_w, restored_chest.dest_h),
            (original_chest.dest_w, original_chest.dest_h),
        )
        original_stamp = original_objects.objects[1]
        restored_stamp = restored_objects.objects[1]
        self.assertEqual(
            (restored_stamp.col, restored_stamp.row),
            (original_stamp.col, original_stamp.row),
        )
        self.assertEqual(
            (restored_stamp.dest_w, restored_stamp.dest_h),
            (original_stamp.dest_w, original_stamp.dest_h),
        )

        restored_backdrop = next(
            layer for layer in reloaded.layers if layer.name == "Backdrop Objects"
        )
        image_item = restored_backdrop.objects[0]
        self.assertEqual((image_item.col, image_item.row), (1, 2))
        self.assertEqual((image_item.free_x, image_item.free_y), (32.0, 96.0))

    def test_04_non_positive_tile_dimensions_are_rejected(self):
        for filename, tw, th in (
            ("zero_width.tmx", 0, 48),
            ("zero_height.tmx", 32, 0),
            ("negative_height.tmx", 32, -48),
        ):
            tmx_path = self._write_tmx(filename, "csv", tilewidth=tw, tileheight=th)
            with self.assertRaises(ExternalFormatError):
                TiledTMX.import_project(tmx_path, AssetManager())
            self.assertIsNone(ProjectIO.import_tmx(tmx_path, AssetManager()))


if __name__ == "__main__":
    unittest.main()
