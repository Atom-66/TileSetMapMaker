# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import unittest

from PyQt6.QtCore import QPointF
from PyQt6.QtGui import QColor, QPixmap
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.history import HistoryManager, TileBatchCommand
from tileset_map_maker.core.render_engine import RenderEngine
from tileset_map_maker.models.layer import MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui.map_canvas import MapCanvas
from tileset_map_maker.ui.minimap_widget import MinimapWidget


class TestMinimapCache(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.project = Project(map_width=64, map_height=32, tile_size=32)
        self.assets = AssetManager()
        for color in ("red", "blue"):
            pixmap = QPixmap(32, 32)
            pixmap.fill(QColor(color))
            self.assets._pixmap_cache[color] = pixmap
        self.engine = RenderEngine(self.assets)
        self.history = HistoryManager()
        self.canvas = MapCanvas(self.project, self.engine, self.assets, self.history)
        self.widget = MinimapWidget(self.project, self.engine, self.canvas)
        self.widget.resize(272, 144)
        self.widget.show()
        self.addCleanup(self.widget.close)
        self.addCleanup(self.canvas.close)

    def refresh(self):
        self.widget._refresh()
        while self.widget._pending:
            self.widget._refresh()

    def color(self):
        return self.widget._image.pixelColor(130, 66)

    def test_edit_history_layers_and_camera(self):
        bottom = self.project.get_active_layer()
        tile = MapItem("red", 32, 16)
        bottom.set_tile(32, 16, tile)
        self.history.push(TileBatchCommand(self.project, bottom.id, {(32, 16): (None, tile)}))
        self.refresh()
        self.assertEqual(self.color(), QColor("red"))
        self.history.undo()
        self.refresh()
        self.assertNotEqual(self.color(), QColor("red"))
        self.history.redo()
        top = self.project.add_layer("top")
        top.set_tile(32, 16, MapItem("blue", 32, 16))
        self.refresh()
        self.assertEqual(self.color(), QColor("blue"))
        top.opacity = 0.5
        self.refresh()
        self.assertAlmostEqual(self.color().red(), 128, delta=1)
        top.visible = False
        self.refresh()
        self.assertEqual(self.color(), QColor("red"))
        key = self.widget._image.cacheKey()
        self.canvas.set_zoom(2)
        self.widget._navigate_to_pos(QPointF(136, 72))
        self.widget.grab()
        self.refresh()
        self.assertEqual(self.widget._image.cacheKey(), key)
        self.assertEqual(self.canvas.screen_to_world(QPointF(self.canvas.width()/2, self.canvas.height()/2)),
                         QPointF(1024, 512))
        self.assertFalse(self.engine._chunk_cache)

    def test_hidden_and_switched_map(self):
        self.widget.hide()
        key = self.widget._image.cacheKey()
        self.project.get_active_layer().set_tile(32, 16, MapItem("red", 32, 16))
        self.widget._refresh()
        self.assertEqual(self.widget._image.cacheKey(), key)
        self.widget.show()
        self.refresh()
        self.assertEqual(self.color(), QColor("red"))
        self.project.add_map("second", 64, 32, 32)
        self.widget.set_project(self.project)
        self.refresh()
        self.assertNotEqual(self.color(), QColor("red"))
        self.project.resize_map(32, 64)
        self.refresh()
        self.assertEqual(self.widget._image.width() * 2, self.widget._image.height())

    def test_overhanging_tile_replaced_and_erased_across_chunk_boundary(self):
        layer = self.project.get_active_layer()
        for x in range(64):
            for y in range(3):
                layer.set_tile(x, y, MapItem("blue", x, y))
        self.refresh()
        layer.set_tile(15, 16, MapItem("red", 15, 16, dest_w=128))
        self.refresh()
        self.assertEqual(self.widget._image.pixelColor(70, 66), QColor("red"))
        layer.remove_tile(15, 16)
        self.refresh()
        self.assertNotEqual(self.widget._image.pixelColor(70, 66), QColor("red"))

    def test_import_and_drop_portable_project(self):
        import tempfile
        from pathlib import Path
        from tileset_map_maker.core.project_io import ProjectIO
        from tileset_map_maker.ui.main_window import MainWindow

        with tempfile.TemporaryDirectory() as directory:
            texture = Path(directory) / "blue.png"
            self.assets._pixmap_cache["blue"].save(str(texture))
            asset, _, _ = self.assets.import_single_file(str(texture))
            self.project.get_active_layer().set_tile(32, 16, MapItem(asset.id, 32, 16))
            path = str(Path(directory) / "map.tmmap")
            self.assertTrue(ProjectIO.save_project(self.project, self.assets, path))
            texture.unlink()
            window = MainWindow()
            self.addCleanup(window.deleteLater)
            for load in (lambda: window._on_files_dropped([path]), lambda: window.import_map_dialog(path)):
                load()
                overview = window.minimap_widget
                self.assertIs(overview.project, window.canvas.project)
                self.assertEqual(overview.project.map_width, 64)
                window.show()
                window.minimap_dock.show()
                window.minimap_dock.raise_()
                self.app.processEvents()
                overview._refresh()
                while overview._pending:
                    overview._refresh()
                image = overview._image
                self.assertEqual(image.pixelColor(int(32.5 * image.width() / 64),
                                                  int(16.5 * image.height() / 32)), QColor("blue"))
            window.hide()

    def test_pixel_edited_stamp_and_animated_object(self):
        from tileset_map_maker.core.history import StampPlacementCommand
        from tileset_map_maker.core.pixel_editor import build_pixel_edits_from_diff

        bottom = self.project.get_active_layer()
        source = self.assets.get_pixmap("red").toImage()
        edited = source.copy()
        edited.fill(QColor("green"))
        tile = MapItem("red", 32, 16, pixel_edits=build_pixel_edits_from_diff(source, edited))
        stamp = StampPlacementCommand(self.project, {bottom.id: {(32, 16): (None, tile)}})
        stamp.execute()
        self.history.push(stamp)
        self.refresh()
        self.assertEqual(self.color(), QColor("green"))
        self.history.undo()
        self.refresh()
        self.assertNotEqual(self.color(), QColor("green"))
        self.history.redo()
        obj = MapItem("red", 32, 17)
        frame = QPixmap(32, 64)
        frame.fill(QColor("blue"))
        self.assets._pixmap_cache["frame"] = frame
        obj.animation = {"enabled": True, "frames": [
            {"asset_id": "frame", "source_w": 32, "source_h": 64},
            {"asset_id": "red", "source_w": 32, "source_h": 32}]}
        bottom.add_object(obj)
        self.refresh()
        self.assertEqual(self.color(), QColor("blue"))
        self.assertFalse(self.widget.render_engine.animation_scheduler.enabled)

    def test_drag_navigation(self):
        from PyQt6.QtCore import QPoint, Qt
        from PyQt6.QtTest import QTest

        QTest.mousePress(self.widget, Qt.MouseButton.LeftButton, pos=QPoint(72, 40))
        QTest.mouseMove(self.widget, QPoint(200, 104))
        QTest.mouseRelease(self.widget, Qt.MouseButton.LeftButton, pos=QPoint(200, 104))
        center = QPointF(self.canvas.width() / 2, self.canvas.height() / 2)
        self.assertEqual(self.canvas.screen_to_world(center), QPointF(1536, 768))

    def test_edit_moves_only_one_chunk_through_the_overview_renderer(self):
        from unittest.mock import patch
        layer = self.project.get_active_layer()
        for x in range(64):
            for y in range(3):
                layer.set_tile(x, y, MapItem("blue", x, y))
        self.refresh()
        renderer = self.widget.render_engine
        with patch.object(renderer, "render", wraps=renderer.render) as render:
            for x in range(1, 13):
                layer.set_tile(x, 2, MapItem("red", x, 2))
            self.refresh()
            self.assertEqual(render.call_count, 1)
            clip = render.call_args.args[-1]
            self.assertEqual(clip.width(), 16 * self.project.tile_size)
            self.assertEqual(clip.height(), 16 * self.project.tile_size)
            self.assertIn((0, 0), layer._dirty_cells)

    def test_canvas_uses_animation_state_from_its_own_paint(self):
        from unittest.mock import patch
        layer = self.project.get_active_layer()
        tile = MapItem("red", 0, 0)
        tile.animation = {"enabled": True, "frames": [{"asset_id": "blue"}]}
        layer.set_tile(0, 0, tile)
        self.canvas.show()
        self.canvas.repaint()
        self.app.processEvents()
        self.assertTrue(self.canvas._has_visible_animation)
        with patch.object(self.canvas, "update") as update:
            self.canvas._on_animation_tick()
            update.assert_called_once()
        layer.remove_tile(0, 0)
        self.canvas.repaint()
        with patch.object(self.canvas, "update") as update:
            self.canvas._on_animation_tick()
            update.assert_not_called()

    def test_texture_at_far_map_corner(self):
        for size in (128, 256, 512, 1024):
            with self.subTest(size=size):
                project = Project(map_width=size, map_height=size, tile_size=64)
                # Several cells cover the corner pixel even at the lowest overview scale.
                layer = project.get_active_layer()
                for y in range(size - 8, size):
                    for x in range(size - 8, size):
                        layer.set_tile(x, y, MapItem("red", x, y, dest_w=64, dest_h=64))
                self.widget.set_project(project)
                self.refresh()
                image = self.widget._image
                self.assertEqual(image.pixelColor(image.width() - 1, image.height() - 1), QColor("red"))

    def test_layer_group_visibility_and_opacity_refresh(self):
        group = self.project.add_group("Environment")
        layer = self.project.add_layer("Decor", group_id=group.id)
        layer.set_tile(32, 16, MapItem("blue", 32, 16))
        self.refresh()
        self.assertEqual(self.color(), QColor("blue"))

        # Hiding parent group must immediately hide child layer on minimap
        group.visible = False
        self.refresh()
        self.assertNotEqual(self.color(), QColor("blue"))

        # Restoring parent group restores child layer on minimap
        group.visible = True
        self.refresh()
        self.assertEqual(self.color(), QColor("blue"))

    def test_continuous_large_brush_paint_erase_and_floating_dock(self):
        from PyQt6.QtWidgets import QDockWidget

        floating_mm = MinimapWidget(self.project, self.engine, self.canvas)
        dock = QDockWidget("Minimap")
        dock.setWidget(floating_mm)
        dock.setFloating(True)
        dock.resize(280, 180)
        dock.show()
        self.addCleanup(dock.close)
        dock.visibilityChanged.connect(floating_mm.set_panel_visible)

        def refresh_floating():
            floating_mm._refresh()
            while floating_mm._pending:
                floating_mm._refresh()

        layer = self.project.get_active_layer()
        # Continuous 5x5 brush stroke across multiple chunks
        for step in range(4):
            cx = 14 + step * 4
            for dy in range(5):
                for dx in range(5):
                    layer.set_tile(cx + dx, 14 + dy, MapItem("red", cx + dx, 14 + dy))
        refresh_floating()
        img = floating_mm._image
        px_x = int(20.5 * img.width() / 64)
        px_y = int(16.5 * img.height() / 32)
        self.assertEqual(img.pixelColor(px_x, px_y), QColor("red"))

        # Erase painted region
        for step in range(4):
            cx = 14 + step * 4
            for dy in range(5):
                for dx in range(5):
                    layer.remove_tile(cx + dx, 14 + dy)
        refresh_floating()
        self.assertNotEqual(floating_mm._image.pixelColor(px_x, px_y), QColor("red"))

        # Hide and re-show floating dock (simulating detach / 2nd monitor toggle)
        dock.hide()
        self.assertFalse(floating_mm._timer.isActive())
        layer.set_tile(32, 16, MapItem("blue", 32, 16))
        dock.show()
        refresh_floating()
        img2 = floating_mm._image
        self.assertEqual(
            img2.pixelColor(int(32.5 * img2.width() / 64), int(16.5 * img2.height() / 32)),
            QColor("blue"),
        )

    def test_zero_minimap_renders_during_brush_stroke_and_single_refresh_on_release(self):
        from unittest.mock import patch
        from PyQt6.QtCore import QPoint, Qt
        from PyQt6.QtTest import QTest
        from tileset_map_maker.core.tools.brush import BrushTool
        from tileset_map_maker.models.asset import Asset

        # Prepare a real brush tool and warm initial minimap overview
        self.refresh()
        brush = BrushTool()
        self.canvas.set_tool(brush)
        dummy_asset = Asset(file_path="", name="red", asset_id="red", width=32, height=32)
        self.assets.assets["red"] = dummy_asset
        self.canvas.tool_context.selected_asset = dummy_asset
        self.canvas.zoom = 1.0
        self.canvas.pan_offset = QPointF(0.0, 0.0)
        self.canvas.resize(512, 512)
        self.canvas.show()

        renderer = self.widget.render_engine
        with patch.object(renderer, "render", wraps=renderer.render) as render_mock:
            # Mouse Press: starts stroke and suspends minimap rendering
            QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, pos=QPoint(32, 32))
            self.assertTrue(self.widget._painting_suspended)
            self.assertFalse(self.widget._timer.isActive())

            # 12 continuous drag moves across chunk (0, 0): ZERO minimap renders allowed!
            for i in range(1, 13):
                QTest.mouseMove(self.canvas, QPoint(32 + i * 32, 32))
                self.widget._refresh()
            self.assertEqual(render_mock.call_count, 0)

            # Mouse Release: ends stroke and performs a single coalesced dirty-region refresh
            QTest.mouseRelease(self.canvas, Qt.MouseButton.LeftButton, pos=QPoint(32 + 12 * 32, 32))
            self.assertFalse(self.widget._painting_suspended)
            self.assertEqual(render_mock.call_count, 1)

        # Verify painted tiles actually appeared on minimap
        img = self.widget._image
        self.assertEqual(
            img.pixelColor(int(4.5 * img.width() / 64), int(1.5 * img.height() / 32)),
            QColor("red"),
        )

        # Verify exceptional exits never leave minimap stuck suspended:
        # 1. Tool switch mid-stroke
        QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, pos=QPoint(64, 64))
        self.assertTrue(self.widget._painting_suspended)
        self.canvas.set_tool(BrushTool())
        self.assertFalse(self.widget._painting_suspended)

        # 2. Escape key mid-stroke
        QTest.mousePress(self.canvas, Qt.MouseButton.LeftButton, pos=QPoint(64, 64))
        self.assertTrue(self.widget._painting_suspended)
        QTest.keyPress(self.canvas, Qt.Key.Key_Escape)
        self.assertFalse(self.widget._painting_suspended)

        # 3. Right-click erase release
        QTest.mousePress(self.canvas, Qt.MouseButton.RightButton, pos=QPoint(64, 64))
        self.assertTrue(self.widget._painting_suspended)
        QTest.mouseRelease(self.canvas, Qt.MouseButton.RightButton, pos=QPoint(64, 64))
        self.assertFalse(self.widget._painting_suspended)

    def test_2048x2048_single_tile_and_distant_edits_incremental_parity(self):
        """Placing/erasing single tiles on a 2048x2048 map must NEVER trigger a full
        minimap rebuild, must NOT merge distant dirty regions, and must match a full
        reference rebuild pixel-for-pixel."""
        proj = Project(map_width=2048, map_height=2048, tile_size=32)
        bottom = proj.layers[0]
        top = proj.add_layer("Top")
        # Seed a few distant tiles so initial layout is established
        bottom.set_tile(10, 10, MapItem("blue", 10, 10))
        bottom.set_tile(2000, 2000, MapItem("blue", 2000, 2000))
        self.widget.set_project(proj)
        self.refresh()
        rebuilds_after_init = self.widget.full_rebuilds
        self.assertGreaterEqual(rebuilds_after_init, 1)

        # 1. Single-tile edit on 2048x2048: 0 full rebuilds, <= 2 tiny blocks updated!
        top.set_tile(10, 10, MapItem("red", 10, 10))
        self.widget.request_incremental_refresh()
        self.assertEqual(self.widget.full_rebuilds, rebuilds_after_init)
        self.assertGreaterEqual(self.widget.partial_updates, 1)
        self.assertLessEqual(self.widget.last_updated_blocks, 2)

        # 2. Two distant edits (top-left + bottom-right): must NOT merge into full map!
        top.set_tile(20, 20, MapItem("red", 20, 20))
        top.set_tile(2000, 2000, MapItem("red", 2000, 2000))
        self.widget.request_incremental_refresh()
        while self.widget._pending:
            self.widget._refresh()
        self.assertEqual(self.widget.full_rebuilds, rebuilds_after_init)
        self.assertLessEqual(self.widget.last_updated_blocks, 4)

        # 3. Erase top tile -> lower blue layer must be revealed incrementally
        top.remove_tile(2000, 2000)
        self.widget.request_incremental_refresh()
        while self.widget._pending:
            self.widget._refresh()
        self.assertEqual(self.widget.full_rebuilds, rebuilds_after_init)

        # 4. Compare incremental QImage pixel-for-pixel against a fresh full rebuild
        inc_img = self.widget._image.copy()
        self.widget.invalidate()
        self.refresh()
        self.assertEqual(self.widget.full_rebuilds, rebuilds_after_init + 1)
        self.assertEqual(inc_img, self.widget._image)
