#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Cross-platform (Linux & Windows) MapCanvas interactive benchmark across DPI scales and high-rate mouse input."""

from __future__ import annotations

import os
import platform
import statistics
import sys
import tempfile
import time
from typing import Dict, List, Tuple
from unittest.mock import patch

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PyQt6.QtCore import QEvent, QPointF, Qt, QT_VERSION_STR, PYQT_VERSION_STR
from PyQt6.QtGui import QColor, QGuiApplication, QImage, QMouseEvent, QPainter
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.history import HistoryManager
from tileset_map_maker.core.native_bridge import get_native_status
from tileset_map_maker.core.render_engine import RenderEngine
from tileset_map_maker.core.tools.brush import BrushTool
from tileset_map_maker.models.asset import Asset, AssetType, SelectedSubTile, TilesetConfig
from tileset_map_maker.models.layer import ItemType, MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui.map_canvas import MapCanvas


def _stats(samples: List[float]) -> Dict[str, float]:
    s = sorted(samples)
    n = len(s)
    return {
        "med": statistics.median(s),
        "p95": s[min(n - 1, int(round(0.95 * (n - 1))))],
        "p99": s[min(n - 1, int(round(0.99 * (n - 1))))],
    }


def _populate_map(project: Project, asset: Asset) -> None:
    layer = project.get_active_layer()
    ts = project.tile_size
    for r in range(min(project.map_height, 128)):
        for c in range(min(project.map_width, 128)):
            layer.set_tile(
                c,
                r,
                MapItem(
                    asset_id=asset.id,
                    col=c,
                    row=r,
                    item_type=ItemType.TILE,
                    source_x=((c % 8) * ts),
                    source_y=((r % 8) * ts),
                    source_w=ts,
                    source_h=ts,
                    dest_w=ts,
                    dest_h=ts,
                ),
            )


def run_benchmark() -> None:
    app = QApplication.instance() or QApplication([])
    nst = get_native_status()
    print(
        f"Platform: {platform.platform()} | Qt: {QT_VERSION_STR} | PyQt6: {PYQT_VERSION_STR} "
        f"| QPA: {QGuiApplication.platformName()} | Native: {nst}"
    )

    with tempfile.TemporaryDirectory() as tmp:
        png = os.path.join(tmp, "tiles.png")
        img = QImage(256, 256, QImage.Format.Format_ARGB32)
        img.fill(QColor(60, 120, 75, 255))
        p = QPainter(img)
        for i in range(8):
            p.fillRect(i * 32, (i % 4) * 32, 30, 30, QColor(80 + i * 15, 110, 70 + i * 10, 255))
        p.end()
        img.save(png, "PNG")

        am = AssetManager()
        asset = Asset(
            name="BenchTiles",
            file_path=png,
            asset_type=AssetType.TILESET,
            width=256,
            height=256,
            tileset_config=TilesetConfig(tile_width=32, tile_height=32),
        )
        am.assets[asset.id] = asset
        sub = SelectedSubTile(
            asset_id=asset.id, col=0, row=0, cols_count=1, rows_count=1,
            sub_x=0, sub_y=0, sub_w=32, sub_h=32, tile_width=32, tile_height=32,
        )
        am.select_asset(asset, sub)

        proj = Project(name="BenchMap", map_width=256, map_height=256, tile_size=32)
        _populate_map(proj, asset)
        re = RenderEngine(am)
        hm = HistoryManager()
        canvas = MapCanvas(proj, re, am, hm)
        canvas.resize(1280, 760)
        canvas.zoom = 1.0
        canvas.pan_offset = QPointF(20.0, 20.0)
        brush = BrushTool()
        canvas.set_tool(brush)
        canvas.show()
        app.processEvents()

        print("\n=== DPI Scaling Matrix (1280x760 logical viewport, 256x256 map, 32x32 tiles) ===")
        for dpr in (1.0, 1.25, 1.5, 1.75, 2.0):
            with patch.object(canvas, "devicePixelRatioF", return_value=dpr):
                canvas._viewport_cache = None
                canvas._viewport_cache_key = None
                canvas.repaint()

                # 1. Hover across tiles (25 events)
                hover_ms: List[float] = []
                for i in range(25):
                    pos = QPointF(40.0 + (i % 15) * 32.0, 40.0 + ((i // 15) % 8) * 32.0)
                    ev = QMouseEvent(
                        QEvent.Type.MouseMove, pos, pos,
                        Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                    )
                    t0 = time.perf_counter()
                    canvas.mouseMoveEvent(ev)
                    app.processEvents()
                    hover_ms.append((time.perf_counter() - t0) * 1000.0)

                # 2. High-polling-rate (1000 Hz) intra-cell hover (40 sub-tile events in same cell)
                intra_hover_ms: List[float] = []
                for i in range(40):
                    pos = QPointF(100.0 + (i % 10) * 0.5, 100.0 + (i // 10) * 0.5)
                    ev = QMouseEvent(
                        QEvent.Type.MouseMove, pos, pos,
                        Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                    )
                    t0 = time.perf_counter()
                    canvas.mouseMoveEvent(ev)
                    app.processEvents()
                    intra_hover_ms.append((time.perf_counter() - t0) * 1000.0)

                # 3. 1x1 Paint stroke (20 cells) + 1000 Hz intra-cell drag bursts
                canvas.tool_context.brush_settings.brush_size = 1
                paint1_ms: List[float] = []
                p0 = QPointF(60.0, 60.0)
                canvas.mousePressEvent(QMouseEvent(
                    QEvent.Type.MouseButtonPress, p0, p0,
                    Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                ))
                app.processEvents()
                for i in range(1, 21):
                    # 4 sub-cell moves + 1 cell transition (simulating 1000 Hz mouse)
                    for sub_step in range(4):
                        pos = QPointF(60.0 + i * 32.0 + sub_step * 2.0, 60.0)
                        ev = QMouseEvent(
                            QEvent.Type.MouseMove, pos, pos,
                            Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                        )
                        t0 = time.perf_counter()
                        canvas.mouseMoveEvent(ev)
                        app.processEvents()
                        paint1_ms.append((time.perf_counter() - t0) * 1000.0)
                canvas.mouseReleaseEvent(QMouseEvent(
                    QEvent.Type.MouseButtonRelease, QPointF(60.0 + 20 * 32.0, 60.0), QPointF(60.0 + 20 * 32.0, 60.0),
                    Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                ))
                app.processEvents()

                # 4. 5x5 Paint stroke (15 cells)
                canvas.tool_context.brush_settings.brush_size = 5
                paint5_ms: List[float] = []
                p0 = QPointF(160.0, 220.0)
                canvas.mousePressEvent(QMouseEvent(
                    QEvent.Type.MouseButtonPress, p0, p0,
                    Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                ))
                app.processEvents()
                for i in range(1, 16):
                    pos = QPointF(160.0 + i * 32.0, 220.0)
                    ev = QMouseEvent(
                        QEvent.Type.MouseMove, pos, pos,
                        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                    )
                    t0 = time.perf_counter()
                    canvas.mouseMoveEvent(ev)
                    app.processEvents()
                    paint5_ms.append((time.perf_counter() - t0) * 1000.0)
                canvas.mouseReleaseEvent(QMouseEvent(
                    QEvent.Type.MouseButtonRelease, QPointF(160.0 + 15 * 32.0, 220.0), QPointF(160.0 + 15 * 32.0, 220.0),
                    Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                ))
                app.processEvents()

                # 5. Pan (20 steps)
                pan_ms: List[float] = []
                for i in range(20):
                    t0 = time.perf_counter()
                    canvas.pan_offset = QPointF(20.0 - i * 16.0, 20.0 - i * 12.0)
                    canvas.update()
                    app.processEvents()
                    pan_ms.append((time.perf_counter() - t0) * 1000.0)

                # 6. Zoom cycle (25% -> 400%)
                zoom_ms: List[float] = []
                for z in (0.25, 0.5, 1.0, 2.0, 4.0, 2.0, 1.0, 0.5, 0.25, 1.0):
                    t0 = time.perf_counter()
                    canvas.set_zoom(z)
                    app.processEvents()
                    zoom_ms.append((time.perf_counter() - t0) * 1000.0)

                hs, ihs, p1s, p5s, pans, zs = (
                    _stats(hover_ms), _stats(intra_hover_ms), _stats(paint1_ms),
                    _stats(paint5_ms), _stats(pan_ms), _stats(zoom_ms),
                )
                print(
                    f"  DPR {int(dpr*100):3d}% | "
                    f"hover={hs['med']:5.2f}/{hs['p95']:5.2f} | "
                    f"1kHz_hover={ihs['med']:5.2f}/{ihs['p95']:5.2f} | "
                    f"paint1={p1s['med']:5.2f}/{p1s['p95']:5.2f} | "
                    f"paint5={p5s['med']:5.2f}/{p5s['p95']:5.2f} | "
                    f"pan={pans['med']:5.2f}/{pans['p95']:5.2f} | "
                    f"zoom={zs['med']:5.2f}/{zs['p95']:5.2f} ms"
                )
        canvas.close()


if __name__ == "__main__":
    run_benchmark()
