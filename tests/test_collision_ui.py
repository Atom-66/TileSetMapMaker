# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""UI and integration tests for collision layers and collision shape editing."""

import json
import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QColor, QImage, QMouseEvent, QPainter
from PyQt6.QtWidgets import QApplication, QMessageBox

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.config_manager import ConfigManager
from tileset_map_maker.core.history import HistoryManager, LayerTypeChangeCommand
from tileset_map_maker.core.localization import get_localization, tr
from tileset_map_maker.core.project_io import ProjectIO
from tileset_map_maker.core.render_engine import RenderEngine, RenderOptions
from tileset_map_maker.core.tools.base import ToolContext
from tileset_map_maker.core.tools.collision_tool import CollisionTool
from tileset_map_maker.models.layer import (
    CollisionObject,
    CollisionShape,
    MapItem,
)
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui.layer_panel import LayerPanel
from tileset_map_maker.ui.map_canvas import MapCanvas
from tileset_map_maker.ui.properties_panel import PropertiesPanel

_QAPP = None


def _ensure_app():
    global _QAPP
    _QAPP = QApplication.instance() or QApplication([])
    return _QAPP


class TestCollisionLayerPanelAndTool(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _ensure_app()
        cls.tmp = tempfile.TemporaryDirectory()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.localization = get_localization()
        self._orig_language = self.localization.get_language()
        self.localization.set_language("en", persist=False)
        self.project = Project(map_width=10, map_height=10, tile_size=32)
        self.history = HistoryManager()
        self.panel = LayerPanel(self.project, self.history)

    def tearDown(self):
        self.panel.deleteLater()
        self.localization.set_language(self._orig_language, persist=False)

    def _collision_layer(self, name="Collisions", tool_snap=True):
        layer = self.panel.create_collision_layer(name)
        tool = CollisionTool()
        tool.snap_to_grid = tool_snap
        context = ToolContext(
            self.project,
            AssetManager(),
            self.history,
            self.project.get_active_layer(),
        )
        return layer, tool, context

    # ------------------------------------------------------------------
    # Layer panel
    # ------------------------------------------------------------------
    def test_collision_layer_created_from_panel_button_and_undo_redo(self):
        self.assertTrue(hasattr(self.panel, "btn_add_collision"))
        self.assertEqual(
            self.panel.btn_add_collision.objectName(), "btn_add_collision_layer"
        )
        self.assertEqual(
            self.panel.btn_add_collision.toolTip(),
            tr("layers.add_collision_tooltip"),
        )
        with patch(
            "tileset_map_maker.ui.layer_panel.QInputDialog.getText",
            return_value=("Collisions", True),
        ) as prompt:
            self.panel._add_collision_layer()
        prompt.assert_called_once()
        layer = self.project.get_active_layer()
        self.assertEqual(layer.name, "Collisions")
        self.assertEqual(layer.layer_type, "collision")
        self.assertIs(self.project.get_layer(layer.id), layer)
        self.assertEqual(len(self.project.layers), 2)
        self.assertTrue(self.history.can_undo())
        self.assertIn("Collision", self.history.undo_description())

        item = self.panel.tree_widget.topLevelItem(0)
        self.assertEqual(item.data(0, Qt.ItemDataRole.UserRole), layer.id)
        self.assertEqual(
            item.data(0, Qt.ItemDataRole.UserRole + 1), "collision"
        )
        self.assertEqual(item.text(0), "Collisions (0)")
        self.assertIn(tr("layer.type_collision"), item.toolTip(0))
        self.assertFalse(item.icon(0).isNull())
        self.assertFalse(item.icon(3).isNull())

        # Panel language switch updates the type tooltip (EN/PL parity).
        self.localization.set_language("pl", persist=False)
        pl_item = self.panel.tree_widget.topLevelItem(0)
        self.assertIn("Kolizje", pl_item.toolTip(0))
        self.localization.set_language("en", persist=False)

        self.history.undo()
        self.assertIsNone(self.project.get_layer(layer.id))
        self.assertEqual(len(self.project.layers), 1)
        self.history.redo()
        restored = self.project.get_layer(layer.id)
        self.assertIsNotNone(restored)
        self.assertEqual(restored.layer_type, "collision")
        self.assertEqual(self.panel.tree_widget.topLevelItemCount(), 2)

    def test_layer_type_change_requires_confirmation_for_tile_layers(self):
        base = self.project.get_active_layer()
        base.set_tile(0, 0, MapItem("tile", 0, 0))
        with patch(
            "tileset_map_maker.ui.layer_panel.QMessageBox.question",
            return_value=QMessageBox.StandardButton.No,
        ) as question:
            self.assertFalse(self.panel.set_layer_type(base.id, "collision"))
        question.assert_called_once()
        self.assertEqual(base.layer_type, "tile")
        self.assertFalse(self.history.can_undo())

        with patch(
            "tileset_map_maker.ui.layer_panel.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ) as question:
            self.assertTrue(self.panel.set_layer_type(base.id, "collision"))
        question.assert_called_once()
        self.assertEqual(base.layer_type, "collision")
        self.assertTrue(self.history.can_undo())
        self.assertIn("Collision", self.history.undo_description())
        self.assertIn((0, 0), base.tiles)

        self.history.undo()
        self.assertEqual(base.layer_type, "tile")
        self.history.redo()
        self.assertEqual(base.layer_type, "collision")

        # Empty layer switches type without any confirmation dialog.
        empty = self.project.add_layer("Empty")
        with patch(
            "tileset_map_maker.ui.layer_panel.QMessageBox.question"
        ) as question:
            self.assertTrue(self.panel.set_layer_type(empty.id, "object"))
        question.assert_not_called()
        self.assertEqual(empty.layer_type, "object")

        # Collision layer with shapes asks before switching away from collision.
        collisions = self.project.add_layer("Shapes", layer_type="collision")
        collisions.add_collision(CollisionObject(0, 0, 32, 32))
        with patch(
            "tileset_map_maker.ui.layer_panel.QMessageBox.question",
            return_value=QMessageBox.StandardButton.No,
        ) as question:
            self.assertFalse(self.panel.set_layer_type(collisions.id, "tile"))
        question.assert_called_once()
        self.assertEqual(collisions.layer_type, "collision")
        with patch(
            "tileset_map_maker.ui.layer_panel.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            self.assertTrue(self.panel.set_layer_type(collisions.id, "tile"))
        self.assertEqual(collisions.layer_type, "tile")
        self.history.undo()
        self.assertEqual(collisions.layer_type, "collision")

        self.assertFalse(self.panel.set_layer_type(collisions.id, "bogus"))
        with self.assertRaises(ValueError):
            LayerTypeChangeCommand(self.project, base.id, "bogus")

    # ------------------------------------------------------------------
    # Collision drawing tool
    # ------------------------------------------------------------------
    def test_tool_draws_rectangle_and_ellipse_snapped_and_free(self):
        layer, tool, context = self._collision_layer("Collisions")

        # Rectangle drawn with mouse-style press/drag/release, snapped to grid.
        context.cursor_pixel_x, context.cursor_pixel_y = 32, 32
        tool.on_press(1, 1, context)
        self.assertTrue(tool.is_active)
        context.cursor_pixel_x, context.cursor_pixel_y = 96, 64
        tool.on_drag(2, 2, context)
        preview = tool.preview_rect()
        self.assertIsNotNone(preview)
        self.assertEqual((preview.x(), preview.y(), preview.width(), preview.height()),
                         (32.0, 32.0, 64.0, 32.0))
        tool.on_release(2, 2, context)
        self.assertIsNone(tool.preview_rect())
        self.assertEqual(len(layer.collisions), 1)
        rect = layer.collisions[0]
        self.assertEqual(
            (rect.x, rect.y, rect.width, rect.height), (32.0, 32.0, 64.0, 32.0)
        )
        self.assertEqual(rect.shape, CollisionShape.RECTANGLE)
        self.assertTrue(rect.blocking)
        self.assertFalse(rect.trigger)
        self.assertEqual(tool.selected_ids, [rect.id])
        self.assertTrue(self.history.can_undo())
        self.assertIn("collision", self.history.undo_description().lower())

        # Ellipse drawn in free (non-snapping) mode keeps exact coordinates.
        tool.set_shape(CollisionShape.ELLIPSE)
        tool.set_shape("ellipse")
        tool.snap_to_grid = False
        context.cursor_pixel_x, context.cursor_pixel_y = 10, 20
        tool.on_press(0, 0, context)
        context.cursor_pixel_x, context.cursor_pixel_y = 50, 70
        tool.on_drag(1, 2, context)
        tool.on_release(1, 2, context)
        self.assertEqual(len(layer.collisions), 2)
        ellipse = layer.collisions[1]
        self.assertEqual(
            (ellipse.x, ellipse.y, ellipse.width, ellipse.height),
            (10.0, 20.0, 40.0, 50.0),
        )
        self.assertEqual(ellipse.shape, CollisionShape.ELLIPSE)
        self.assertEqual(ellipse.shape.value, "ellipse")

        # Undo removes new ellipse, redo restores it.
        self.history.undo()
        self.assertEqual(len(layer.collisions), 1)
        self.history.redo()
        self.assertEqual(len(layer.collisions), 2)
        self.assertEqual(layer.collisions[1].shape, CollisionShape.ELLIPSE)

    def test_tool_requires_active_unlocked_collision_layer(self):
        tile_layer = self.project.get_active_layer()
        context = ToolContext(self.project, AssetManager(), None, tile_layer)
        tool = CollisionTool()
        context.cursor_pixel_x, context.cursor_pixel_y = 0, 0
        tool.on_press(0, 0, context)
        context.cursor_pixel_x, context.cursor_pixel_y = 64, 64
        tool.on_drag(2, 2, context)
        tool.on_release(2, 2, context)
        self.assertEqual(tile_layer.collisions, [])
        self.assertTrue(tool.last_error)

        collision_layer, tool, context = self._collision_layer("Locked")
        collision_layer.locked = True
        context.cursor_pixel_x, context.cursor_pixel_y = 0, 0
        tool.on_press(0, 0, context)
        context.cursor_pixel_x, context.cursor_pixel_y = 64, 64
        tool.on_drag(2, 2, context)
        tool.on_release(2, 2, context)
        self.assertEqual(collision_layer.collisions, [])
        self.assertTrue(tool.last_error)
        self.assertIsNone(tool.create_collision(context, 0, 0, 32, 32))

    def test_tool_select_move_resize_delete_undo_redo(self):
        layer, tool, context = self._collision_layer("Collisions")
        created = tool.create_collision(context, 32, 32, 32, 32)
        self.assertIsNotNone(created)
        self.assertEqual(tool.selected_ids, [created.id])

        # Click inside the shape and drag it +32/+32 (snaps to 64/64).
        context.cursor_pixel_x, context.cursor_pixel_y = 48, 48
        tool.on_press(1, 1, context)
        self.assertEqual(tool.drag_mode, "move")
        context.cursor_pixel_x, context.cursor_pixel_y = 72, 72
        tool.on_drag(2, 2, context)
        tool.on_release(2, 2, context)
        self.assertEqual((created.x, created.y), (64.0, 64.0))
        self.history.undo()
        self.assertEqual((created.x, created.y), (32.0, 32.0))
        self.history.redo()
        self.assertEqual((created.x, created.y), (64.0, 64.0))

        # Click the bottom-right handle (96, 96) and resize to (128, 128).
        context.cursor_pixel_x, context.cursor_pixel_y = 96, 96
        tool.on_press(3, 3, context)
        self.assertEqual(tool.drag_mode, "resize")
        self.assertEqual(tool.active_handle, "br")
        context.cursor_pixel_x, context.cursor_pixel_y = 128, 128
        tool.on_drag(4, 4, context)
        tool.on_release(4, 4, context)
        self.assertEqual(
            (created.x, created.y, created.width, created.height),
            (64.0, 64.0, 64.0, 64.0),
        )
        self.history.undo()
        self.assertEqual((created.width, created.height), (32.0, 32.0))
        self.history.redo()
        self.assertEqual((created.width, created.height), (64.0, 64.0))

        # Cancel during a move restores the original geometry, no history step.
        undo_desc = self.history.undo_description()
        context.cursor_pixel_x, context.cursor_pixel_y = 70, 70
        tool.on_press(2, 2, context)
        context.cursor_pixel_x, context.cursor_pixel_y = 100, 100
        tool.on_drag(3, 3, context)
        tool.cancel(context)
        self.assertEqual((created.x, created.y), (64.0, 64.0))
        self.assertFalse(tool.is_active)
        self.assertEqual(self.history.undo_description(), undo_desc)

        # Delete selected, undo restores, redo removes again.
        tool.selected_ids = [created.id]
        self.assertEqual(tool.delete_selected(context), 1)
        self.assertEqual(layer.collisions, [])
        self.assertEqual(tool.selected_ids, [])
        self.history.undo()
        self.assertEqual([c.id for c in layer.collisions], [created.id])
        self.history.redo()
        self.assertEqual(layer.collisions, [])
        self.history.undo()
        self.assertEqual(len(layer.collisions), 1)

        # Updating properties through the tool API is undoable too.
        tool.selected_ids = [created.id]
        self.assertEqual(
            tool.update_selected(
                context,
                blocking=False,
                trigger=True,
                interaction_label="Door",
                properties={"to": "dungeon"},
            ),
            1,
        )
        collision = layer.get_collision(created.id)
        self.assertFalse(collision.blocking)
        self.assertTrue(collision.trigger)
        self.assertEqual(collision.interaction_label, "Door")
        self.assertEqual(collision.properties, {"to": "dungeon"})
        self.history.undo()
        self.assertTrue(collision.blocking)
        self.assertFalse(collision.trigger)
        self.assertEqual(collision.interaction_label, "")
        self.assertEqual(collision.properties, {})

    # ------------------------------------------------------------------
    # Properties panel
    # ------------------------------------------------------------------
    def test_collision_properties_panel_edit_and_undo(self):
        layer = self.project.add_layer("Shapes", layer_type="collision")
        collision = CollisionObject(64, 64, 32, 32)
        layer.add_collision(collision)
        panel = PropertiesPanel(self.project, None)
        panel.set_history_manager(self.history)
        self.assertFalse(panel.chk_collision_trigger.isEnabled())
        panel.set_selected_item(collision)
        self.assertTrue(panel.chk_collision_trigger.isEnabled())
        self.assertTrue(panel.chk_collision_blocking.isChecked())
        self.assertFalse(panel.chk_collision_trigger.isChecked())
        self.assertEqual(panel.lbl_sel_pos.text(), "X: 64, Y: 64")

        panel.chk_collision_trigger.setChecked(True)
        self.assertTrue(collision.trigger)
        self.assertTrue(self.history.can_undo())
        self.history.undo()
        self.assertFalse(collision.trigger)
        self.assertFalse(panel.chk_collision_trigger.isChecked())

        panel.chk_collision_blocking.setChecked(False)
        self.assertFalse(collision.blocking)
        self.history.undo()
        self.assertTrue(collision.blocking)

        panel.txt_collision_label.setText("Secret Door")
        panel.txt_collision_label.editingFinished.emit()
        self.assertEqual(collision.interaction_label, "Secret Door")
        self.history.undo()
        self.assertEqual(collision.interaction_label, "")

        panel.txt_collision_properties.setText('hp=10:integer, note=a\\,b:string')
        panel.txt_collision_properties.editingFinished.emit()
        self.assertEqual(collision.properties, {"hp": 10, "note": "a,b"})
        self.assertEqual(
            panel.txt_collision_properties.text(), 'hp=10:integer, note=a\\,b:string'
        )
        self.history.undo()
        self.assertEqual(collision.properties, {})
        self.history.redo()
        self.assertEqual(collision.properties, {"hp": 10, "note": "a,b"})
        panel.deleteLater()

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------
    def _render_image(self, project, **options):
        engine = RenderEngine(AssetManager())
        w_px = project.map_width * project.tile_width
        h_px = project.map_height * project.tile_height
        image = QImage(w_px, h_px, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(QColor(0, 0, 0))
        painter = QPainter(image)
        opts = RenderOptions(
            show_grid=False,
            show_selection=False,
            preview_items=[],
            render_checkerboard=False,
            ignore_hidden_layers=True,
            **options,
        )
        engine.render(painter, project, opts)
        painter.end()
        return image, engine

    def test_renderer_draws_collisions_only_on_collision_layers(self):
        project = Project(map_width=6, map_height=4, tile_size=32)
        project.get_active_map().background_color = "#000000"
        ground = project.get_active_layer()
        # A collision stored on a tile layer must NOT be rendered.
        ground.add_collision(CollisionObject(128, 0, 32, 32, blocking=True))
        collision_layer = project.add_layer("Collisions", layer_type="collision")
        blocking = CollisionObject(0, 0, 32, 32, blocking=True)
        trigger = CollisionObject(
            64, 0, 32, 32, shape=CollisionShape.ELLIPSE, blocking=False, trigger=True
        )
        collision_layer.add_collision(blocking)
        collision_layer.add_collision(trigger)

        image, _engine = self._render_image(project)
        red = image.pixelColor(16, 16)
        self.assertGreater(red.red(), red.blue() + 20, f"expected red fill, got {red.name()}")
        ellipse_center = image.pixelColor(80, 16)
        self.assertGreater(
            ellipse_center.blue(),
            ellipse_center.red() + 10,
            f"expected blue trigger fill, got {ellipse_center.name()}",
        )
        hidden = image.pixelColor(144, 16)
        self.assertLess(hidden.red(), 20)
        self.assertLess(hidden.blue(), 20)

        base = image.copy()
        # Selected collision draws accent handles (image changes at the corner).
        selected_image, _ = self._render_image(
            project, selected_collision_ids=[blocking.id]
        )
        self.assertNotEqual(base, selected_image)
        handle_pixel = selected_image.pixelColor(0, 0)
        self.assertGreater(handle_pixel.red() + handle_pixel.green() + handle_pixel.blue(), 60)

        # Creation preview draws a dashed translucent rectangle at the target spot.
        preview = {
            "x": 128.0,
            "y": 64.0,
            "width": 64.0,
            "height": 32.0,
            "shape": "rectangle",
            "blocking": True,
            "trigger": False,
        }
        preview_image, _ = self._render_image(project, collision_preview=preview)
        self.assertNotEqual(base, preview_image)
        preview_px = preview_image.pixelColor(160, 80)
        self.assertGreater(preview_px.red(), preview_px.blue())

    # ------------------------------------------------------------------
    # Persistence and exports
    # ------------------------------------------------------------------
    def test_save_load_and_exports_contain_collisions(self):
        project = Project(map_width=5, map_height=5, tile_size=32)
        layer = project.add_layer("Collisions", layer_type="collision")
        blocking = CollisionObject(0, 0, 32, 32, blocking=True)
        trigger = CollisionObject(
            64,
            64,
            32,
            32,
            shape=CollisionShape.ELLIPSE,
            blocking=False,
            trigger=True,
            interaction_label="Gate",
            properties={"lock": "gold", "cost": 5},
        )
        layer.add_collision(blocking)
        layer.add_collision(trigger)
        self.assertFalse(project.is_walkable(16, 16))
        self.assertTrue(project.is_walkable(80, 80))
        self.assertTrue(layer.is_walkable(80, 80))
        self.assertEqual(len(project.get_interactions_at(80, 80)), 0)

        with tempfile.TemporaryDirectory() as directory:
            # .tmmap round-trip
            tmmap = os.path.join(directory, "collisions.tmmap")
            self.assertTrue(ProjectIO.save_project(project, AssetManager(), tmmap))
            loaded = ProjectIO.load_project(tmmap, AssetManager())
            self.assertIsNotNone(loaded)
            loaded_layer = next(
                l for l in loaded.layers if l.layer_type == "collision"
            )
            self.assertEqual(loaded_layer.name, "Collisions")
            self.assertEqual(len(loaded_layer.collisions), 2)
            loaded_trigger = next(
                c for c in loaded_layer.collisions if c.shape == CollisionShape.ELLIPSE
            )
            self.assertFalse(loaded_trigger.blocking)
            self.assertTrue(loaded_trigger.trigger)
            self.assertEqual(loaded_trigger.interaction_label, "Gate")
            self.assertEqual(loaded_trigger.properties, {"lock": "gold", "cost": 5})
            self.assertFalse(loaded.is_walkable(16, 16))

            # Collision gameplay JSON export
            json_path = os.path.join(directory, "gameplay.json")
            self.assertTrue(ProjectIO.export_collision_json(project, json_path))
            with open(json_path, encoding="utf-8") as handle:
                payload = json.load(handle)
            exported_layer = next(
                l
                for l in payload["maps"][0]["layers"]
                if l["type"] == "collision"
            )
            self.assertEqual(len(exported_layer["collisions"]), 2)
            exported_trigger = next(
                c for c in exported_layer["collisions"] if c["shape"] == "ellipse"
            )
            self.assertTrue(exported_trigger["trigger"])
            self.assertFalse(exported_trigger["blocking"])
            self.assertEqual(exported_trigger["interaction_label"], "Gate")
            self.assertEqual(
                exported_trigger["properties"], {"lock": "gold", "cost": 5}
            )

            # TMX export + import round-trip
            tmx_path = os.path.join(directory, "collisions.tmx")
            self.assertTrue(ProjectIO.export_tmx(project, AssetManager(), tmx_path))
            tree = ET.parse(tmx_path)
            collision_nodes = [
                node
                for node in tree.getroot().iter("object")
                if node.get("type") == "collision"
            ]
            self.assertEqual(len(collision_nodes), 2)
            ellipse_nodes = [
                node for node in collision_nodes if node.find("ellipse") is not None
            ]
            self.assertEqual(len(ellipse_nodes), 1)
            imported = ProjectIO.import_tmx(tmx_path, AssetManager())
            self.assertIsNotNone(imported)
            imported_layer = next(
                l for l in imported.layers if l.layer_type == "collision"
            )
            self.assertEqual(len(imported_layer.collisions), 2)
            imported_trigger = next(
                c for c in imported_layer.collisions if c.shape == CollisionShape.ELLIPSE
            )
            self.assertFalse(imported_trigger.blocking)
            self.assertTrue(imported_trigger.trigger)
            self.assertEqual(imported_trigger.interaction_label, "Gate")
            self.assertEqual(
                imported_trigger.properties, {"lock": "gold", "cost": 5}
            )


class TestCollisionCanvasAndMainWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _ensure_app()

    def setUp(self):
        self.localization = get_localization()
        self._orig_language = self.localization.get_language()
        self.localization.set_language("en", persist=False)

    def tearDown(self):
        self.localization.set_language(self._orig_language, persist=False)

    @staticmethod
    def _send_mouse(canvas, kind, world_x, world_y, button=Qt.MouseButton.LeftButton,
                    buttons=Qt.MouseButton.NoButton):
        local = QPointF(
            canvas.pan_offset.x() + world_x * canvas.zoom,
            canvas.pan_offset.y() + world_y * canvas.zoom,
        )
        global_pos = canvas.mapToGlobal(local.toPoint())
        event = QMouseEvent(
            kind,
            local,
            QPointF(global_pos),
            button,
            buttons,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(canvas, event)

    def test_canvas_offscreen_drawing_and_screenshot(self):
        project = Project(map_width=8, map_height=6, tile_size=32)
        layer = project.add_layer("Collisions", layer_type="collision")
        layer.add_collision(CollisionObject(0, 0, 64, 32, blocking=True))
        layer.add_collision(
            CollisionObject(
                128, 64, 64, 64, shape=CollisionShape.ELLIPSE, blocking=False, trigger=True
            )
        )
        render_engine = RenderEngine(AssetManager())
        canvas = MapCanvas(project, render_engine, AssetManager(), HistoryManager())
        canvas.resize(720, 520)
        canvas.show()
        canvas.zoom = 2.0
        canvas.pan_offset = QPointF(24.0, 24.0)
        tool = CollisionTool()
        canvas.set_tool(tool)
        self.app.processEvents()

        # Draw a new rectangle through real canvas mouse events.
        self._send_mouse(
            canvas, QEvent.Type.MouseButtonPress, 32, 128,
            buttons=Qt.MouseButton.LeftButton,
        )
        self._send_mouse(
            canvas, QEvent.Type.MouseMove, 96, 160,
            button=Qt.MouseButton.NoButton, buttons=Qt.MouseButton.LeftButton,
        )
        self._send_mouse(canvas, QEvent.Type.MouseButtonRelease, 96, 160)
        self.app.processEvents()
        self.assertEqual(len(layer.collisions), 3)
        drawn = layer.collisions[2]
        self.assertEqual(
            (drawn.x, drawn.y, drawn.width, drawn.height), (32.0, 128.0, 64.0, 32.0)
        )

        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "collision_canvas.png")
            pixmap = canvas.grab()
            self.assertFalse(pixmap.isNull())
            self.assertTrue(pixmap.save(path))
            self.assertGreater(os.path.getsize(path), 1000)
            image = pixmap.toImage()
            red_pixels = 0
            blue_pixels = 0
            for y in range(0, image.height(), 4):
                for x in range(0, image.width(), 4):
                    color = image.pixelColor(x, y)
                    if color.red() > color.blue() + 25 and color.red() > 60:
                        red_pixels += 1
                    if color.blue() > color.red() + 20 and color.blue() > 50:
                        blue_pixels += 1
            self.assertGreater(red_pixels, 0, "blocking collision not visible on canvas")
            self.assertGreater(blue_pixels, 0, "trigger collision not visible on canvas")

        canvas.close()
        canvas.deleteLater()

    def test_main_window_collision_tool_layer_and_properties(self):
        from tileset_map_maker.ui.main_window import MainWindow

        tmp = tempfile.TemporaryDirectory()
        config = ConfigManager(config_path=os.path.join(tmp.name, "cfg.json"))
        window = MainWindow(config_manager=config)
        window.resize(1400, 900)
        window.show()
        self.app.processEvents()
        try:
            panel = window.layer_panel
            with patch(
                "tileset_map_maker.ui.layer_panel.QInputDialog.getText",
                return_value=("Collisions", True),
            ):
                panel._add_collision_layer()
            layer = window.project.get_active_layer()
            self.assertEqual(layer.layer_type, "collision")
            self.assertEqual(panel.tree_widget.topLevelItem(0).text(0), "Collisions (0)")

            self.assertIsNotNone(window.act_layer_add_collision)
            self.assertEqual(
                window.act_layer_add_collision.text(),
                tr("action.layer_add_collision"),
            )
            self.assertEqual(window.shortcut_manager.shortcuts.get("collision"), "C")
            window.tool_panel.select_tool_by_key("collision")
            self.app.processEvents()
            self.assertIsInstance(window.canvas.active_tool, CollisionTool)
            self.assertEqual(window.context_tool_bar._tool_label.text(), tr("tool.collision"))
            self.assertIsNone(
                window.context_tool_bar.findChild(
                    type(window.context_tool_bar._tool_label), "CollisionLayerHint"
                )
            )
            # Context toolbar shape selector drives the active tool shape.
            from PyQt6.QtWidgets import QComboBox

            combo = window.context_tool_bar.findChild(QComboBox)
            self.assertIsNotNone(combo)
            self.assertEqual(combo.currentData(), "rectangle")
            combo.setCurrentIndex(combo.findData("ellipse"))

            canvas = window.canvas
            canvas.zoom = 2.0
            canvas.pan_offset = QPointF(20.0, 20.0)
            tool = canvas.active_tool
            # Rectangle via mouse
            combo.setCurrentIndex(combo.findData("rectangle"))
            self.assertEqual(tool.shape, CollisionShape.RECTANGLE)
            self._send_mouse(
                canvas, QEvent.Type.MouseButtonPress, 32, 32,
                buttons=Qt.MouseButton.LeftButton,
            )
            self._send_mouse(
                canvas, QEvent.Type.MouseMove, 96, 64,
                button=Qt.MouseButton.NoButton, buttons=Qt.MouseButton.LeftButton,
            )
            self._send_mouse(canvas, QEvent.Type.MouseButtonRelease, 96, 64)
            # Ellipse via mouse
            combo.setCurrentIndex(combo.findData("ellipse"))
            self.assertEqual(tool.shape, CollisionShape.ELLIPSE)
            self._send_mouse(
                canvas, QEvent.Type.MouseButtonPress, 128, 96,
                buttons=Qt.MouseButton.LeftButton,
            )
            self._send_mouse(
                canvas, QEvent.Type.MouseMove, 192, 128,
                button=Qt.MouseButton.NoButton, buttons=Qt.MouseButton.LeftButton,
            )
            self._send_mouse(canvas, QEvent.Type.MouseButtonRelease, 192, 128)
            self.app.processEvents()
            self.assertEqual(len(layer.collisions), 2)
            self.assertEqual(layer.collisions[0].shape, CollisionShape.RECTANGLE)
            self.assertEqual(layer.collisions[1].shape, CollisionShape.ELLIPSE)
            self.assertEqual(
                (layer.collisions[1].x, layer.collisions[1].y,
                 layer.collisions[1].width, layer.collisions[1].height),
                (128.0, 96.0, 64.0, 32.0),
            )
            self.assertIsInstance(
                window.properties_panel.selected_item, CollisionObject
            )
            self.assertTrue(window.properties_panel.chk_collision_blocking.isChecked())

            # Toggle trigger in the properties panel (undoable).
            window.properties_panel.chk_collision_trigger.setChecked(True)
            self.assertTrue(layer.collisions[1].trigger)

            # Context toolbar shape selector reflects tool state and switches it.
            self.assertEqual(tool.shape, CollisionShape.ELLIPSE)
            combo.setCurrentIndex(combo.findData("rectangle"))
            self.assertEqual(tool.shape, CollisionShape.RECTANGLE)

            # Delete via the window action, then undo restores the shapes.
            window.act_del.trigger()
            self.assertEqual(len(layer.collisions), 1)
            window.history_manager.undo()
            self.assertEqual(len(layer.collisions), 2)

            # Switching to a tile layer shows the hint in the context toolbar.
            window.project.set_active_layer(
                next(l for l in window.project.layers if l.layer_type == "tile").id
            )
            window._on_layers_modified()
            self.app.processEvents()
            hint = window.context_tool_bar.findChild(
                type(window.context_tool_bar._tool_label), "CollisionLayerHint"
            )
            self.assertIsNotNone(hint)
            self.assertEqual(hint.text(), tr("collision.requires_layer"))

            # Polish localization of new UI texts.
            self.localization.set_language("pl", persist=False)
            self.app.processEvents()
            self.assertEqual(window.act_layer_add_collision.text(), "Dodaj warstwę kolizji")
            self.assertIn("Kolizje", panel.tree_widget.topLevelItem(0).toolTip(0))
            self.localization.set_language("en", persist=False)
        finally:
            window.project.is_modified = False
            for map_model in window.project.maps.values():
                map_model.is_modified = False
            window.history_manager.clear()
            window.close()
            window.deleteLater()
            self.app.processEvents()
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
