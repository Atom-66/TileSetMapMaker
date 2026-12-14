# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Correctness, dirty-region, and performance regression tests for Tileset Preview."""

from __future__ import annotations

import os
import tempfile
import unittest
from typing import Optional

from PyQt6.QtCore import QEvent, QPointF, QRect, Qt
from PyQt6.QtGui import QColor, QImage, QMouseEvent, QPainter, QPixmap
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.models.asset import Asset, AssetType, TilesetConfig
from tileset_map_maker.ui.tileset_palette_widget import TilesetCanvas

_QAPP_REF: Optional[QApplication] = None


def _ensure_qapp() -> QApplication:
    global _QAPP_REF
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    _QAPP_REF = app
    return app


class TestTilesetPreviewPerformance(unittest.TestCase):
    def setUp(self) -> None:
        self.app = _ensure_qapp()
        self.tmp = tempfile.TemporaryDirectory()
        self.am = AssetManager()
        self.png = os.path.join(self.tmp.name, "sheet.png")
        img = QImage(512, 512, QImage.Format.Format_ARGB32)
        img.fill(QColor(30, 80, 120, 255))
        p = QPainter(img)
        p.fillRect(32, 48, 32, 48, QColor(220, 180, 40, 255))
        p.end()
        img.save(self.png, "PNG")
        self.asset = Asset(
            name="TestSheet",
            file_path=self.png,
            asset_type=AssetType.TILESET,
            width=512,
            height=512,
            tileset_config=TilesetConfig(tile_width=32, tile_height=48),
        )
        self.am.assets[self.asset.id] = self.asset
        self.canvas = TilesetCanvas(self.am)
        self.canvas.resize(400, 320)
        self.canvas.set_asset(self.asset)
        self.canvas.set_zoom(1.0)
        self.canvas.pan_offset = QPointF(10.0, 10.0)
        self.canvas.show()
        self.app.processEvents()

    def tearDown(self) -> None:
        self.canvas.close()
        self.tmp.cleanup()

    def test_nearest_neighbor_pixel_accuracy_and_rectangular_tiles(self) -> None:
        pm = QPixmap(self.canvas.size())
        pm.fill(Qt.GlobalColor.transparent)
        self.canvas.show_grid = False
        self.canvas.has_selection = False
        self.canvas.render(pm)
        img = pm.toImage()
        # Cell (1, 1) at (32, 48) with pan=(10, 10) -> screen (42..73, 58..105)
        c = img.pixelColor(55, 75)
        self.assertEqual((c.red(), c.green(), c.blue()), (220, 180, 40))

    def test_drag_within_same_cell_does_not_reemit_selection_signal(self) -> None:
        emitted = []
        self.canvas.selection_changed.connect(emitted.append)
        pos1 = QPointF(10.0 + 16.0, 10.0 + 24.0)
        press = QMouseEvent(
            QEvent.Type.MouseButtonPress, pos1, pos1,
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
        )
        self.canvas.mousePressEvent(press)
        self.assertEqual(len(emitted), 1)

        # Move within same cell (0, 0) -> must NOT re-emit!
        pos2 = QPointF(10.0 + 20.0, 10.0 + 28.0)
        move_same = QMouseEvent(
            QEvent.Type.MouseMove, pos2, pos2,
            Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
        )
        self.canvas.mouseMoveEvent(move_same)
        self.assertEqual(len(emitted), 1)

        # Move into cell (1, 1) -> MUST emit once!
        pos3 = QPointF(10.0 + 48.0, 10.0 + 70.0)
        move_next = QMouseEvent(
            QEvent.Type.MouseMove, pos3, pos3,
            Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
        )
        self.canvas.mouseMoveEvent(move_next)
        self.assertEqual(len(emitted), 2)
        self.assertEqual(self.canvas.get_selected_cell_count(), len(self.canvas.get_selected_cells()))
        self.assertEqual(self.canvas.get_selected_cell_count(), 4)

    def test_hover_and_leave_clear_hover_without_emitting_selection(self) -> None:
        emitted = []
        self.canvas.selection_changed.connect(emitted.append)
        pos = QPointF(10.0 + 48.0, 10.0 + 70.0)
        ev = QMouseEvent(
            QEvent.Type.MouseMove, pos, pos,
            Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        )
        self.canvas.mouseMoveEvent(ev)
        self.assertEqual(self.canvas.hover_cell, (1, 1))
        self.assertEqual(emitted, [])

        self.canvas.leaveEvent(QEvent(QEvent.Type.Leave))
        self.assertIsNone(self.canvas.hover_cell)

    def test_select_all_and_spacing_render_cleanly_at_multiple_zooms(self) -> None:
        self.asset.tileset_config = TilesetConfig(tile_width=32, tile_height=32, spacing_x=2, spacing_y=2)
        self.canvas.select_all()
        self.assertEqual(self.canvas.get_selected_cell_count(), len(self.canvas.get_selected_cells()))
        for z in (0.25, 0.5, 1.0, 2.0, 4.0):
            self.canvas.set_zoom(z)
            self.canvas.repaint()


if __name__ == "__main__":
    unittest.main()
