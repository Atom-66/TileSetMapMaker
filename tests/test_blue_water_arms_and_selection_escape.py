import os
import sys
import unittest

from PyQt6.QtCore import QPoint, QPointF, QRect, Qt
from PyQt6.QtGui import QColor, QFocusEvent, QImage, QMouseEvent, QPainter
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

APP = QApplication.instance() or QApplication(sys.argv)

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.autotile_engine import AutoTileEngine
from tileset_map_maker.core.history import HistoryManager
from tileset_map_maker.core.render_engine import RenderEngine, RenderOptions
from tileset_map_maker.core.rpg_autotile import create_rpg_autotile_from_tile
from tileset_map_maker.core.tools.select_tool import SelectTool
from tileset_map_maker.models.asset import AssetType, TilesetConfig
from tileset_map_maker.models.layer import MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui.map_canvas import MapCanvas

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
TERRAIN_SUMMER_PATH = os.path.join(REPO_ROOT, "sample_assets", "terrain_summer.png")


class BlueWaterArmWidthRegressionTests(unittest.TestCase):
    """Locks the blue_water crossroad arm width, symmetry and shoreline corners."""

    def setUp(self):
        self.tmp = None
        self.am = AssetManager()
        self.engine = AutoTileEngine(asset_manager=self.am)
        asset, _, err = self.am.import_single_file(
            TERRAIN_SUMMER_PATH, force_asset_type=AssetType.TILESET
        )
        self.assertIsNotNone(asset, f"Failed to load terrain_summer.png: {err}")
        asset.tileset_config = TilesetConfig(tile_width=32, tile_height=32)
        self.sheet = self.am.get_pixmap(asset.id).toImage()
        self.asset = asset

    def _render_cross(self):
        at = create_rpg_autotile_from_tile(
            name="BlueWaterRegression",
            source_asset_id=self.asset.id,
            sheet=self.sheet,
            col=1,
            row=11,
            tile_size=32,
            mode="auto",
            terrain_type="blue_water",
        )
        self.engine.register_rpg_autotile(at, self.am)
        project = Project(map_width=7, map_height=7, tile_size=32)
        layer = project.get_active_layer()
        cells = [(2, 1), (1, 2), (2, 2), (3, 2), (2, 3)]
        self.engine.apply_rpg_autotile_stroke(layer, cells, at, project, self.am)
        img = QImage(7 * 32, 7 * 32, QImage.Format.Format_ARGB32)
        img.fill(QColor(20, 20, 24, 255))
        painter = QPainter(img)
        RenderEngine(self.am, autotile_engine=self.engine).render(
            painter,
            project,
            RenderOptions(
                show_grid=False,
                show_selection=False,
                transparent_bg=False,
                render_checkerboard=False,
            ),
        )
        painter.end()
        return img

    @staticmethod
    def _is_blue_water(color):
        return (
            color.alpha() > 200
            and color.blue() > color.red() + 30
            and color.blue() > 100
        )

    @staticmethod
    def _is_cliff_or_grass(color):
        return color.alpha() > 200 and not (
            color.blue() > color.red() + 40
        )

    def test_blue_water_cross_arms_are_unpinched_and_symmetric(self):
        img = self._render_cross()
        cx, cy = 2 * 32, 2 * 32

        def col(x):
            return sum(
                1 for y in range(cy, cy + 32) if self._is_blue_water(img.pixelColor(x, y))
            )

        left_arm, center_left = col(cx - 1), col(cx)
        center_right, right_arm = col(cx + 31), col(cx + 32)
        self.assertGreaterEqual(
            min(left_arm, center_left, center_right, right_arm),
            18,
            f"Pinched blue_water arms: {(left_arm, center_left, center_right, right_arm)}",
        )
        self.assertLessEqual(abs(left_arm - center_left), 2)
        self.assertLessEqual(abs(center_right - right_arm), 2)
        self.assertLessEqual(abs(center_left - center_right), 2)

    def test_blue_water_inner_corners_keep_shoreline_bank(self):
        img = self._render_cross()
        cx, cy = 2 * 32, 2 * 32
        corners = {
            "TL": (cx, cy),
            "TR": (cx + 24, cy),
            "BL": (cx, cy + 24),
            "BR": (cx + 24, cy + 24),
        }
        for name, (x0, y0) in corners.items():
            bank = sum(
                1
                for y in range(y0, y0 + 8)
                for x in range(x0, x0 + 8)
                if self._is_cliff_or_grass(img.pixelColor(x, y))
            )
            self.assertGreaterEqual(
                bank, 10, f"Blue water inner corner {name} lost its shoreline bank: {bank}px"
            )


class SelectionEscapeBehaviourTests(unittest.TestCase):
    """Escape/FocusOut during a selection gesture must not wipe the committed selection."""

    def setUp(self):
        self.project = Project(map_width=12, map_height=12)
        self.layer = self.project.get_active_layer()
        self.assets = AssetManager()
        self.history = HistoryManager()
        self.tool = SelectTool()

    def _make_canvas(self):
        canvas = MapCanvas(self.project, RenderEngine(self.assets), self.assets, self.history)
        canvas.resize(500, 500)
        canvas.pan_offset = QPointF(20, 20)
        canvas.zoom = 1.0
        canvas.set_tool(self.tool)
        canvas.show()
        canvas.setFocus()
        self.app.processEvents()
        self.addCleanup(canvas.close)
        return canvas

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    @staticmethod
    def _point(col, row):
        return QPoint(20 + col * 32 + 10, 20 + row * 32 + 10)

    def _drag(self, canvas, a, b):
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=self._point(*a))
        move = QMouseEvent(
            QMouseEvent.Type.MouseMove,
            QPointF(self._point(*b)),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(canvas, move)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=self._point(*b))

    def test_escape_and_focus_out_preserve_selection_for_next_move_drag(self):
        canvas = self._make_canvas()
        self.layer.set_tile(1, 1, MapItem("asset", 1, 1))
        self._drag(canvas, (1, 1), (2, 2))
        self.assertEqual(self.tool.selection_rect.width(), 2)

        def move_event(col, row):
            return QMouseEvent(
                QMouseEvent.Type.MouseMove,
                QPointF(self._point(col, row)),
                Qt.MouseButton.NoButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )

        # Escape during a move gesture cancels only the gesture.
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=self._point(1, 1))
        QApplication.sendEvent(canvas, move_event(4, 3))
        self.assertTrue(self.tool.moving_selection)
        QTest.keyClick(canvas, Qt.Key.Key_Escape)
        self.assertFalse(self.tool.moving_selection)
        self.assertEqual(self.tool.selection_rect, QRect(1, 1, 2, 2))
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=self._point(4, 3))
        self.assertIsNotNone(self.layer.get_tile(1, 1))

        # FocusOut during a move gesture behaves the same way.
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=self._point(1, 1))
        QApplication.sendEvent(canvas, move_event(4, 3))
        QApplication.sendEvent(canvas, QFocusEvent(QFocusEvent.Type.FocusOut))
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=self._point(4, 3))
        self.assertIsNotNone(self.layer.get_tile(1, 1))
        self.assertEqual(self.tool.selection_rect.width(), 2)

        # The next drag from inside the preserved selection moves the tile.
        canvas.setFocus()
        self._drag(canvas, (1, 1), (4, 3))
        self.assertIsNone(self.layer.get_tile(1, 1))
        self.assertIsNotNone(self.layer.get_tile(4, 3))

        # Escape with no active gesture clears the selection.
        QTest.keyClick(canvas, Qt.Key.Key_Escape)
        self.assertIsNone(self.tool.selection_rect)


if __name__ == "__main__":
    unittest.main()
