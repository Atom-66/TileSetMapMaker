# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.history import HistoryManager
from tileset_map_maker.core.render_engine import RenderEngine
from tileset_map_maker.core.tools.base import ToolContext
from tileset_map_maker.core.tools.eraser import EraserTool
from tileset_map_maker.models.brush_preset import BrushSettings
from tileset_map_maker.models.layer import ItemType, MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui.map_canvas import MapCanvas


class TestEraserPreviewAccuracy(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def _make_filled_project(self, width: int = 12, height: int = 10, tile_size: int = 32) -> Project:
        project = Project(map_width=width, map_height=height, tile_size=tile_size)
        layer = project.get_active_layer()
        for r in range(height):
            for c in range(width):
                layer.set_tile(
                    c,
                    r,
                    MapItem(
                        asset_id="dummy",
                        col=c,
                        row=r,
                        item_type=ItemType.TILE,
                        source_x=0,
                        source_y=0,
                        source_w=tile_size,
                        source_h=tile_size,
                        dest_w=tile_size,
                        dest_h=tile_size,
                    ),
                )
        project.is_modified = False
        return project

    def test_preview_footprint_matches_actual_erase_across_all_sizes_and_edges(self) -> None:
        test_positions = [(0, 0), (1, 1), (5, 4), (11, 9), (0, 9), (11, 0)]
        for size in range(1, 11):
            for col, row in test_positions:
                project = self._make_filled_project(12, 10, 32)
                layer = project.get_active_layer()
                history = HistoryManager()
                bs = BrushSettings(eraser_size=size)
                ctx = ToolContext(
                    project=project,
                    asset_manager=AssetManager(),
                    history_manager=history,
                    brush_settings=bs,
                )
                ctx.active_layer = layer
                ctx.cursor_col = col
                ctx.cursor_row = row
                ctx.cursor_pixel_x = (col + 0.5) * 32
                ctx.cursor_pixel_y = (row + 0.5) * 32

                eraser = EraserTool()
                preview_cells = set(eraser.get_footprint_cells(col, row, ctx))
                self.assertGreater(len(preview_cells), 0, f"Empty footprint for size={size} at {(col, row)}")

                before_tiles = set(layer.tiles.keys())
                eraser.on_press(col, row, ctx)
                eraser.on_release(col, row, ctx)
                after_tiles = set(layer.tiles.keys())
                erased_cells = before_tiles - after_tiles

                self.assertEqual(
                    preview_cells,
                    erased_cells,
                    f"Preview/erase mismatch for size={size} at {(col, row)}",
                )

                # Undo/Redo integrity
                history.undo()
                self.assertEqual(set(layer.tiles.keys()), before_tiles)
                history.redo()
                self.assertEqual(set(layer.tiles.keys()), after_tiles)

    def test_locked_and_hidden_layers_return_empty_preview_and_never_erase(self) -> None:
        project = self._make_filled_project(8, 8, 32)
        layer = project.get_active_layer()
        ctx = ToolContext(
            project=project,
            asset_manager=AssetManager(),
            history_manager=HistoryManager(),
            brush_settings=BrushSettings(eraser_size=3),
        )
        ctx.active_layer = layer
        eraser = EraserTool()

        layer.locked = True
        self.assertEqual(eraser.get_footprint_cells(4, 4, ctx), [])
        eraser.on_press(4, 4, ctx)
        eraser.on_release(4, 4, ctx)
        self.assertEqual(len(layer.tiles), 64)

        layer.locked = False
        layer.visible = False
        self.assertEqual(eraser.get_footprint_cells(4, 4, ctx), [])
        eraser.on_press(4, 4, ctx)
        eraser.on_release(4, 4, ctx)
        self.assertEqual(len(layer.tiles), 64)

    def test_canvas_renders_eraser_overlay_without_modifying_project(self) -> None:
        project = self._make_filled_project(10, 10, 48)
        asset_mgr = AssetManager()
        canvas = MapCanvas(project, RenderEngine(asset_mgr), asset_mgr, HistoryManager())
        canvas.resize(640, 480)
        canvas.tool_context.brush_settings.eraser_size = 4
        canvas.tool_context.cursor_col = 4
        canvas.tool_context.cursor_row = 4
        canvas.set_tool(EraserTool())

        for show_grid in (True, False):
            for zoom in (0.5, 1.0, 2.5):
                canvas.show_grid = show_grid
                canvas.zoom = zoom
                canvas.grab()  # Triggers real paintEvent offscreen
        self.assertFalse(project.is_modified)


if __name__ == "__main__":
    unittest.main()
