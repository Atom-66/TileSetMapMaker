# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
import sys
import tempfile
import unittest

from PyQt6.QtCore import QRect, QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap, QRegion
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication(sys.argv)

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.history import HistoryManager
from tileset_map_maker.core.project_io import ProjectIO
from tileset_map_maker.core.render_engine import RenderEngine, RenderOptions
from tileset_map_maker.core.tools import (
    EraserTool,
    EyedropperTool,
    ObjectTool,
    SelectTool,
    ToolContext,
)
from tileset_map_maker.models.layer import ItemType, MapItem
from tileset_map_maker.models.project import Project


TW = 32
TH = 48


class TestRectangularTileGrid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = app

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.assets = AssetManager()
        self.red_id = self._import_solid("red.png", QColor(220, 40, 40), TW, TH)
        self.green_id = self._import_solid("green.png", QColor(40, 180, 60), TW, TH)
        self.raster_id = self._import_solid("raster.png", QColor(40, 90, 200), 96, 144)
        self.project = self._new_project()
        self.engine = RenderEngine(self.assets)
        self.history = HistoryManager()

    def _import_solid(self, name, color, w, h):
        path = os.path.join(self.tmp.name, name)
        pm = QPixmap(w, h)
        pm.fill(color)
        self.assertTrue(pm.save(path))
        asset, _, err = self.assets.import_single_file(path)
        self.assertIsNotNone(asset, err)
        return asset.id

    def _new_project(self, width=8, height=6):
        project = Project(
            map_width=width,
            map_height=height,
            tile_size=TW,
            tile_width=TW,
            tile_height=TH,
        )
        project.is_bg_transparent = True
        return project

    def _tile(self, asset_id, col, row, **kwargs):
        return MapItem(
            asset_id,
            col,
            row,
            item_type=ItemType.TILE,
            source_w=TW,
            source_h=TH,
            dest_w=TW,
            dest_h=TH,
            **kwargs,
        )

    def _object(self, asset_id, col, row, **kwargs):
        return MapItem(
            asset_id,
            col,
            row,
            item_type=ItemType.OBJECT,
            source_w=TW,
            source_h=TH,
            dest_w=TW,
            dest_h=TH,
            **kwargs,
        )

    def _context(self, project=None):
        project = project or self.project
        return ToolContext(
            project,
            self.assets,
            self.history,
            project.get_active_layer(),
            None,
        )

    def _render_overlays(self, options, width=256, height=288, project=None):
        project = project or self.project
        img = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(Qt.GlobalColor.transparent)
        painter = QPainter(img)
        self.engine.render_overlays(painter, project, options)
        painter.end()
        return img

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------
    def test_tile_drawn_at_rectangular_grid_position(self):
        layer = self.project.get_active_layer()
        layer.set_tile(2, 1, self._tile(self.red_id, 2, 1))

        img = self.engine.export_to_image(self.project)
        self.assertEqual((img.width(), img.height()), (8 * TW, 6 * TH))
        self.assertGreater(img.pixelColor(2 * TW + 16, 1 * TH + 24).red(), 200)
        # Old square-Y position (y = 32..80) must stay empty above the new rect.
        self.assertEqual(img.pixelColor(2 * TW + 16, 1 * TW + 8).alpha(), 0)

    def test_preview_items_use_tile_height(self):
        opts = RenderOptions(
            show_grid=False,
            show_selection=False,
            preview_items=[self._tile(self.green_id, 3, 2)],
            preview_opacity=1.0,
            render_checkerboard=False,
        )
        img = self._render_overlays(opts)
        self.assertTrue(img.pixelColor(3 * TW + 16, 2 * TH + 40).alpha() > 0)
        self.assertEqual(img.pixelColor(3 * TW + 16, 2 * TW + 8).alpha(), 0)

    def test_selection_rect_uses_tile_height(self):
        opts = RenderOptions(
            show_grid=False,
            show_selection=True,
            selection_rect=QRect(1, 1, 2, 1),
            render_checkerboard=False,
        )
        img = self._render_overlays(opts)
        self.assertGreater(img.pixelColor(1 * TW + 16, 1 * TH + 40).alpha(), 0)
        self.assertEqual(img.pixelColor(1 * TW + 16, 1 * TW + 8).alpha(), 0)

    def test_selection_cells_use_tile_height(self):
        opts = RenderOptions(
            show_grid=False,
            show_selection=True,
            selection_cells=[(0, 2)],
            render_checkerboard=False,
        )
        img = self._render_overlays(opts)
        self.assertGreater(img.pixelColor(16, 2 * TH + 30).alpha(), 0)
        self.assertEqual(img.pixelColor(16, 2 * TW + 16).alpha(), 0)

    def test_selection_region_scales_by_tile_width_and_height(self):
        opts = RenderOptions(
            show_grid=False,
            show_selection=True,
            selection_region=QRegion(QRect(0, 2, 1, 1)),
            render_checkerboard=False,
        )
        img = self._render_overlays(opts)
        self.assertGreater(img.pixelColor(16, 2 * TH + 34).alpha(), 0)
        self.assertEqual(img.pixelColor(16, 2 * TW + 16).alpha(), 0)

    def test_selected_object_handles_use_tile_height(self):
        layer = self.project.get_active_layer()
        obj = self._object(self.green_id, 2, 2)
        layer.add_object(obj)
        opts = RenderOptions(
            show_grid=False,
            show_selection=False,
            selected_object_ids=[obj.id],
            render_checkerboard=False,
        )
        img = self._render_overlays(opts)
        # Top border at y = 2 * 48 = 96 (old square position 64 must be empty).
        self.assertGreater(img.pixelColor(2 * TW + 16, 2 * TH).alpha(), 0)
        self.assertEqual(img.pixelColor(2 * TW + 16, 2 * TW).alpha(), 0)
        # Bottom-right corner scale handle at (96, 144).
        self.assertGreater(img.pixelColor(2 * TW + TW, 2 * TH + TH).alpha(), 0)

    # ------------------------------------------------------------------
    # Bounding box / export
    # ------------------------------------------------------------------
    def test_content_bounding_box_and_crop_export(self):
        layer = self.project.get_active_layer()
        layer.set_tile(1, 2, self._tile(self.red_id, 1, 2))
        layer.add_object(self._object(self.green_id, 3, 4))

        bbox = self.engine.calculate_content_bounding_box(self.project)
        self.assertEqual(bbox, QRect(32, 96, 96, 144))

        out_path = os.path.join(self.tmp.name, "crop.png")
        self.assertTrue(
            ProjectIO.export_png(
                self.project,
                self.engine,
                out_path,
                transparent_bg=True,
                crop_to_content=True,
            )
        )
        img = QImage(out_path)
        self.assertEqual((img.width(), img.height()), (96, 144))
        self.assertGreater(img.pixelColor(16, 24).red(), 200)
        self.assertGreater(img.pixelColor(64 + 16, 96 + 24).green(), 120)

    # ------------------------------------------------------------------
    # Chunk cache
    # ------------------------------------------------------------------
    def test_chunk_cache_rectangular_parity_and_hits(self):
        project = self._new_project(width=40, height=40)
        engine = RenderEngine(self.assets)
        layer = project.get_active_layer()
        for r in range(40):
            for c in range(40):
                asset_id = self.red_id if (c + r) % 2 == 0 else self.green_id
                layer.set_tile(
                    c,
                    r,
                    self._tile(
                        asset_id,
                        c,
                        r,
                        source_x=0,
                        source_y=0,
                        flip_x=((c + r) % 7 == 0),
                    ),
                )

        opts = RenderOptions(show_grid=False, render_checkerboard=False)
        clip = QRectF(0, 0, 10 * TW, 10 * TH)

        def render(chunked):
            engine.chunk_caching_enabled = chunked
            out = QImage(10 * TW, 10 * TH, QImage.Format.Format_ARGB32_Premultiplied)
            out.fill(QColor(0, 0, 0, 255))
            painter = QPainter(out)
            engine.render(painter, project, opts, clip_rect=clip)
            painter.end()
            return out

        uncached = render(False)
        cached_1 = render(True)
        cached_2 = render(True)
        self.assertEqual(cached_1, uncached)
        self.assertEqual(cached_2, uncached)
        self.assertGreater(engine.get_cache_stats()["chunk_hits"], 0)
        self.assertGreater(engine.get_cache_stats()["chunk_misses"], 0)

        # Single-cell edit must produce identical pixels through patch path.
        layer.set_tile(2, 2, self._tile(self.green_id, 2, 2))
        self.assertEqual(render(False), render(True))
        self.assertEqual(render(True), render(False))

    # ------------------------------------------------------------------
    # Tools
    # ------------------------------------------------------------------
    def test_position_item_shifts_free_y_by_tile_height(self):
        item = MapItem(self.red_id, 1, 1, free_x=32.0, free_y=48.0)
        SelectTool._position_item(item, 3, 4, TW, TH)
        self.assertEqual((item.col, item.row), (3, 4))
        self.assertEqual(item.free_x, 96.0)
        self.assertEqual(item.free_y, 192.0)

        # Square fallback keeps backwards compatibility.
        square = MapItem(self.red_id, 1, 1, free_x=32.0, free_y=32.0)
        SelectTool._position_item(square, 3, 4, 32)
        self.assertEqual(square.free_x, 96.0)
        self.assertEqual(square.free_y, 128.0)

    def test_move_selection_moves_free_y_by_tile_height(self):
        layer = self.project.get_active_layer()
        layer.set_tile(1, 1, self._tile(self.red_id, 1, 1, free_x=32.0, free_y=48.0))
        ctx = self._context()
        tool = SelectTool()
        tool._set_region(QRegion(QRect(1, 1, 1, 1)), ctx)
        self.assertTrue(tool.move_selection(2, 2, ctx))
        moved = layer.get_tile(3, 3)
        self.assertIsNotNone(moved)
        self.assertEqual(moved.free_x, 96.0)
        self.assertEqual(moved.free_y, 144.0)

    def test_eraser_objects_on_rectangular_grid(self):
        layer = self.project.get_active_layer()
        obj = self._object(self.green_id, 2, 2)
        layer.add_object(obj)
        ctx = self._context()
        ctx.cursor_pixel_x = 2 * TW + 16
        ctx.cursor_pixel_y = 2 * TH + 30
        eraser = EraserTool()
        eraser.on_press(2, 2, ctx)
        self.assertEqual(layer.objects, [])
        self.assertEqual(len(eraser.removed_objects), 1)
        eraser.on_release(2, 2, ctx)

        # Multi-cell eraser uses rectangular cell centers.
        obj2 = self._object(self.green_id, 4, 3)
        layer.add_object(obj2)
        ctx.brush_settings.eraser_size = 2
        ctx.cursor_pixel_x = 4 * TW + 10
        ctx.cursor_pixel_y = 3 * TH + 10
        eraser2 = EraserTool()
        eraser2.on_press(4, 3, ctx)
        self.assertEqual(layer.objects, [])
        self.assertEqual(len(eraser2.removed_objects), 1)
        eraser2.on_release(4, 3, ctx)

    def test_eraser_tile_hit_on_rectangular_grid(self):
        layer = self.project.get_active_layer()
        layer.set_tile(2, 3, self._tile(self.red_id, 2, 3))
        ctx = self._context()
        ctx.cursor_pixel_x = 2 * TW + 4
        ctx.cursor_pixel_y = 3 * TH + 4
        eraser = EraserTool()
        eraser.on_press(2, 3, ctx)
        eraser.on_release(2, 3, ctx)
        self.assertIsNone(layer.get_tile(2, 3))

    def test_eyedropper_objects_and_png_raster_cells(self):
        # Object hit test uses the rectangular cell Y.
        obj_layer = self.project.get_active_map().add_layer("Objects", layer_type="object")
        obj = self._object(self.green_id, 2, 2)
        obj_layer.add_object(obj)
        ctx = self._context()
        ctx.cursor_pixel_x = 2 * TW + 10
        ctx.cursor_pixel_y = 2 * TH + 30
        EyedropperTool().on_press(2, 2, ctx)
        self.assertIsNotNone(self.assets.selected_item)
        self.assertEqual(self.assets.selected_item.id, self.green_id)

        # PNG raster slicing uses tw x th cells.
        project = self._new_project()
        raster_layer = project.get_active_map().add_layer("Raster", layer_type="object")
        raster = MapItem(
            self.raster_id,
            0,
            0,
            item_type=ItemType.OBJECT,
            source_x=0,
            source_y=0,
            source_w=96,
            source_h=144,
            dest_w=96,
            dest_h=144,
            object_type="png_map_raster",
        )
        raster_layer.add_object(raster)
        ctx2 = self._context(project)
        ctx2.cursor_pixel_x = 40
        ctx2.cursor_pixel_y = 90
        EyedropperTool().on_press(1, 1, ctx2)
        selected = self.assets.selected_item
        self.assertIsNotNone(selected)
        self.assertEqual(selected.sub_x, 32)
        self.assertEqual(selected.sub_y, 48)
        self.assertEqual(selected.sub_w, TW)
        self.assertEqual(selected.sub_h, TH)

    def test_object_tool_hit_drag_gizmo_and_align(self):
        layer = self.project.get_active_layer()
        obj = self._object(self.green_id, 2, 2)
        layer.add_object(obj)
        ctx = self._context()
        ctx.cursor_pixel_x = 2 * TW + 16
        ctx.cursor_pixel_y = 2 * TH + 24
        tool = ObjectTool()
        tool.on_press(2, 2, ctx)
        self.assertEqual(tool.selected_ids, [obj.id])

        ctx.cursor_pixel_x += TW
        ctx.cursor_pixel_y += TH
        tool.on_drag(3, 3, ctx)
        self.assertEqual((obj.col, obj.row), (3, 3))
        self.assertEqual((obj.free_x, obj.free_y), (96.0, 144.0))
        self.assertEqual((obj.offset_x, obj.offset_y), (0, 0))
        tool.on_release(3, 3, ctx)

        # Gizmo bottom-right handle at rectangular pixel position.
        obj2 = self._object(self.green_id, 2, 2)
        layer.add_object(obj2)
        tool2 = ObjectTool()
        tool2.selected_ids = [obj2.id]
        ctx.cursor_pixel_x = 2 * TW + TW
        ctx.cursor_pixel_y = 2 * TH + TH
        tool2.on_press(3, 3, ctx)
        self.assertEqual(tool2.drag_mode, "scale")
        self.assertEqual(tool2.active_handle, "br")
        tool2.on_release(3, 3, ctx)

        # Vertical alignment uses tile_height.
        layer.objects.clear()
        a = self._object(self.green_id, 0, 0)
        b = self._object(self.green_id, 0, 2)
        layer.add_object(a)
        layer.add_object(b)
        tool3 = ObjectTool()
        tool3.selected_ids = [a.id, b.id]
        tool3.align_selected("bottom", self._context())
        self.assertEqual(a.free_y, 96.0)
        self.assertEqual(b.free_y, 96.0)


if __name__ == "__main__":
    unittest.main()
