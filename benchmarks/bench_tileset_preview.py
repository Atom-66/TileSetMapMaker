#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Reproducible performance & memory benchmark for Tileset Preview (TilesetCanvas)."""

from __future__ import annotations

import gc
import os
import statistics
import sys
import tempfile
import time
from typing import Dict, List, Tuple

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from PyQt6.QtCore import QEvent, QPointF, QRect, Qt
from PyQt6.QtGui import QColor, QImage, QMouseEvent, QPaintEvent, QPainter, QPixmap, QWheelEvent
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.models.asset import Asset, AssetType, TilesetConfig
from tileset_map_maker.ui.tileset_palette_widget import TilesetCanvas


def _rss_pss_mb() -> Tuple[float, float]:
    rss_kb = 0
    pss_kb = 0
    try:
        with open("/proc/self/smaps_rollup", "r", encoding="utf-8") as f:
            for line in f:
                if line.startswith("Rss:"):
                    rss_kb = int(line.split()[1])
                elif line.startswith("Pss:"):
                    pss_kb = int(line.split()[1])
    except OSError:
        pass
    return rss_kb / 1024.0, pss_kb / 1024.0


def _stats(samples_ms: List[float]) -> Dict[str, float]:
    s = sorted(samples_ms)
    n = len(s)
    med = statistics.median(s)
    p95 = s[min(n - 1, int(round(0.95 * (n - 1))))]
    p99 = s[min(n - 1, int(round(0.99 * (n - 1))))]
    return {"med": med, "p95": p95, "p99": p99}


def _make_tileset_png(path: str, w: int, h: int) -> None:
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(QColor(48, 96, 64, 255))
    p = QPainter(img)
    p.fillRect(0, 0, w // 2, h // 2, QColor(90, 120, 80, 200))
    p.fillRect(w // 2, h // 2, w // 2, h // 2, QColor(60, 80, 130, 220))
    p.end()
    img.save(path, "PNG")


def _render_canvas(canvas: TilesetCanvas, clip_rect: QRect | None = None) -> float:
    target = QPixmap(canvas.size())
    target.fill(Qt.GlobalColor.transparent)
    region_rect = clip_rect if clip_rect is not None else canvas.rect()
    t0 = time.perf_counter()
    canvas.render(target, targetOffset=region_rect.topLeft(), sourceRegion=region_rect)
    return (time.perf_counter() - t0) * 1000.0


def _time_paint_after_action(canvas: TilesetCanvas, fn, iters: int) -> Dict[str, float]:
    """Runs an interactive action and flushes the exact dirty-region paint queued by Qt."""
    app = QApplication.instance()
    samples: List[float] = []
    for i in range(iters):
        t0 = time.perf_counter()
        fn(i)
        app.processEvents()
        samples.append((time.perf_counter() - t0) * 1000.0)
    return _stats(samples)


def run_benchmark() -> None:
    app = QApplication.instance() or QApplication([])
    am = AssetManager()
    canvas = TilesetCanvas(am)
    canvas.resize(640, 520)
    canvas.show()
    app.processEvents()

    rss0, pss0 = _rss_pss_mb()
    print(f"Initial memory: RSS={rss0:.1f} MB, PSS={pss0:.1f} MB")

    with tempfile.TemporaryDirectory() as tmp:
        sizes = [(512, 512), (1024, 1024), (2048, 2048), (4096, 4096), (8192, 8192)]
        assets: Dict[int, Asset] = {}

        print("\n=== 1. First Load vs Cached Load (PNG -> AssetManager -> TilesetCanvas) ===")
        for w, h in sizes:
            png = os.path.join(tmp, f"ts_{w}x{h}.png")
            _make_tileset_png(png, w, h)
            asset = Asset(
                name=f"TS_{w}x{h}",
                file_path=png,
                asset_type=AssetType.TILESET,
                width=w,
                height=h,
                tileset_config=TilesetConfig(tile_width=32, tile_height=32),
            )
            am.assets[asset.id] = asset
            assets[w] = asset

            t0 = time.perf_counter()
            canvas.set_asset(asset)
            canvas.set_zoom(1.0)
            canvas.repaint()
            first_ms = (time.perf_counter() - t0) * 1000.0

            # Switch away and back (cached)
            canvas.set_asset(None)
            t1 = time.perf_counter()
            canvas.set_asset(asset)
            canvas.repaint()
            cached_ms = (time.perf_counter() - t1) * 1000.0
            print(f"  {w}x{h:4d}: first_load={first_ms:7.2f} ms | cached_reload={cached_ms:7.2f} ms")

        print("\n=== 2. Interactive Operations by Resolution (32x32 tiles, 100% zoom, 640x520 viewport) ===")
        for w in (512, 1024, 2048, 4096, 8192):
            asset = assets[w]
            canvas.set_asset(asset)
            canvas.set_zoom(1.0)
            canvas.pan_offset = QPointF(10.0, 10.0)
            canvas.show_grid = True
            canvas.repaint()
            iters = 25 if w <= 2048 else (12 if w == 4096 else 6)

            # Hover (moving across adjacent cells)
            def do_hover(i: int) -> None:
                c = (i % 10) + 1
                r = ((i // 10) % 10) + 1
                pos = QPointF(canvas.pan_offset.x() + c * 32 + 16, canvas.pan_offset.y() + r * 32 + 16)
                ev = QMouseEvent(
                    QEvent.Type.MouseMove, pos, pos,
                    Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                )
                canvas.mouseMoveEvent(ev)

            hover_s = _time_paint_after_action(canvas, do_hover, iters)

            # Single selection click
            def do_select(i: int) -> None:
                c = (i % 8) + 1
                r = ((i // 8) % 8) + 1
                pos = QPointF(canvas.pan_offset.x() + c * 32 + 16, canvas.pan_offset.y() + r * 32 + 16)
                ev = QMouseEvent(
                    QEvent.Type.MouseButtonPress, pos, pos,
                    Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                )
                canvas.mousePressEvent(ev)
                canvas.is_selecting = False

            sel_s = _time_paint_after_action(canvas, do_select, iters)

            # Drag selection (expanding 1x1 -> 6x6)
            canvas.sel_start_col, canvas.sel_start_row = 1, 1
            canvas.is_selecting = True

            def do_drag(i: int) -> None:
                c = 2 + (i % 6)
                r = 2 + ((i // 6) % 6)
                pos = QPointF(canvas.pan_offset.x() + c * 32 + 16, canvas.pan_offset.y() + r * 32 + 16)
                ev = QMouseEvent(
                    QEvent.Type.MouseMove, pos, pos,
                    Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                )
                canvas.mouseMoveEvent(ev)

            drag_s = _time_paint_after_action(canvas, do_drag, iters)
            canvas.is_selecting = False

            # Scroll / Pan
            def do_pan(i: int) -> None:
                canvas.pan_offset = QPointF(10.0 - (i % 10) * 24.0, 10.0 - (i % 10) * 24.0)
                canvas.update()

            pan_s = _time_paint_after_action(canvas, do_pan, iters)

            # Zoom (25% -> 400%)
            zoom_levels = [0.25, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0]

            def do_zoom(i: int) -> None:
                canvas.set_zoom(zoom_levels[i % len(zoom_levels)])

            zoom_s = _time_paint_after_action(canvas, do_zoom, iters)

            # Resize
            def do_resize(i: int) -> None:
                canvas.resize(600 + (i % 4) * 30, 480 + (i % 4) * 20)

            res_s = _time_paint_after_action(canvas, do_resize, min(10, iters))
            canvas.resize(640, 520)

            print(
                f"  {w}x{w:4d} | "
                f"hover med={hover_s['med']:6.2f} p95={hover_s['p95']:6.2f} | "
                f"sel med={sel_s['med']:6.2f} p95={sel_s['p95']:6.2f} | "
                f"drag med={drag_s['med']:6.2f} p95={drag_s['p95']:6.2f} | "
                f"pan med={pan_s['med']:6.2f} p95={pan_s['p95']:6.2f} | "
                f"zoom med={zoom_s['med']:6.2f} p95={zoom_s['p95']:6.2f} | "
                f"resize med={res_s['med']:6.2f}"
            )

        print("\n=== 3. Tile Sizes Matrix (2048x2048, 100% zoom) ===")
        asset_2k = assets[2048]
        canvas.set_asset(asset_2k)
        canvas.set_zoom(1.0)
        canvas.pan_offset = QPointF(10.0, 10.0)
        for tw, th in ((16, 16), (24, 24), (32, 32), (32, 48), (48, 48), (64, 64)):
            asset_2k.tileset_config = TilesetConfig(tile_width=tw, tile_height=th)
            canvas.repaint()

            def do_h(i: int) -> None:
                pos = QPointF(20.0 + ((i % 8) + 1) * tw, 20.0 + (((i // 8) % 8) + 1) * th)
                ev = QMouseEvent(
                    QEvent.Type.MouseMove, pos, pos,
                    Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                )
                canvas.mouseMoveEvent(ev)

            hs = _time_paint_after_action(canvas, do_h, 20)
            print(f"  tile {tw}x{th:2d}: hover med={hs['med']:6.2f} ms, p95={hs['p95']:6.2f} ms, p99={hs['p99']:6.2f} ms")

        print("\n=== 4. Repeated Tileset Switching (30 switches across 512..4096) ===")
        switch_list = [assets[512], assets[1024], assets[2048], assets[4096]]
        sw_times: List[float] = []
        for i in range(30):
            a = switch_list[i % len(switch_list)]
            t0 = time.perf_counter()
            canvas.set_asset(a)
            canvas.repaint()
            sw_times.append((time.perf_counter() - t0) * 1000.0)
        sw_s = _stats(sw_times)
        gc.collect()
        rss1, pss1 = _rss_pss_mb()
        print(f"  switch med={sw_s['med']:.2f} ms, p95={sw_s['p95']:.2f} ms, p99={sw_s['p99']:.2f} ms")
        print(f"  Final memory: RSS={rss1:.1f} MB (delta {rss1-rss0:+.1f} MB), PSS={pss1:.1f} MB (delta {pss1-pss0:+.1f} MB)")

    canvas.close()


if __name__ == "__main__":
    run_benchmark()
