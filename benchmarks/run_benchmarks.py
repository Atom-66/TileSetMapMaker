#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""
Repeatable benchmark suite for TileSet Map Maker (before & after optimization).
Reports hardware info, median (ms), p95 (ms), and peak tracemalloc RAM (MB).
"""
import json
import os
import platform
import statistics
import sys
from pathlib import Path
_ROOT = str(Path(__file__).resolve().parent.parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
import tempfile
import time
import tracemalloc
from typing import Callable, Dict, List

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.history import HistoryManager
from tileset_map_maker.core.pixel_editor import (
    PixelEditorEngine,
    build_pixel_edits_from_diff,
)
from tileset_map_maker.core.render_engine import RenderEngine, RenderOptions
from tileset_map_maker.core.tileset_exporter import export_map_selected_tiles
from tileset_map_maker.core.tools.base import ToolContext
from tileset_map_maker.core.tools.fill import FillTool
from tileset_map_maker.models.asset import TilesetConfig
from tileset_map_maker.models.brush_preset import BrushSettings
from tileset_map_maker.models.layer import ItemType, MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.version import APP_VERSION


def _measure(fn: Callable[[], None], runs: int = 7, warmup: int = 1) -> Dict[str, float]:
    for _ in range(warmup):
        fn()
    times_ms: List[float] = []
    tracemalloc.start()
    tracemalloc.reset_peak()
    for _ in range(runs):
        t0 = time.perf_counter()
        fn()
        times_ms.append((time.perf_counter() - t0) * 1000.0)
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    times_sorted = sorted(times_ms)
    p95_idx = min(len(times_sorted) - 1, int(round(0.95 * (len(times_sorted) - 1))))
    return {
        "median_ms": round(statistics.median(times_sorted), 3),
        "p95_ms": round(times_sorted[p95_idx], 3),
        "peak_ram_mb": round(peak_bytes / (1024 * 1024), 3),
    }


def _make_tileset(tmpdir: str, cols: int = 12, rows: int = 4, ts: int = 32) -> str:
    path = os.path.join(tmpdir, f"ts_{cols}x{rows}_{ts}.png")
    img = Image.new("RGBA", (cols * ts, rows * ts), (0, 0, 0, 0))
    px = img.load()
    for r in range(rows):
        for c in range(cols):
            base_r = (c * 21 + 40) % 256
            base_g = (r * 55 + 60) % 256
            base_b = ((c + r) * 33 + 80) % 256
            for y in range(ts):
                for x in range(ts):
                    px[c * ts + x, r * ts + y] = (base_r, base_g, base_b, 255)
    img.save(path)
    return path


def _populate_project(
    am: AssetManager,
    asset_id: str,
    width: int,
    height: int,
    num_layers: int,
    ts: int = 32,
    density: float = 1.0,
) -> Project:
    proj = Project(map_width=width, map_height=height, tile_size=ts)
    while len(proj.layers) < num_layers:
        proj.add_layer(f"Layer {len(proj.layers) + 1}")
    step = 1 if density >= 1.0 else max(1, int(round(1.0 / density)))
    for li, lyr in enumerate(proj.layers):
        for r in range(0, height, step):
            for c in range(0, width, step):
                lyr.set_tile(
                    c,
                    r,
                    MapItem(
                        asset_id=asset_id,
                        col=c,
                        row=r,
                        item_type=ItemType.TILE,
                        source_x=((c + li) % 12) * ts,
                        source_y=((r + li) % 4) * ts,
                        source_w=ts,
                        source_h=ts,
                        dest_w=ts,
                        dest_h=ts,
                    ),
                )
    return proj


def run_all_benchmarks() -> Dict[str, object]:
    app = QApplication.instance() or QApplication(sys.argv)
    results: Dict[str, Dict[str, float]] = {}

    try:
        from tileset_map_maker.core.native_bridge import get_native_status
        nst = get_native_status()
        rust_active = bool(nst["active"])
        rust_ver = nst["version"]
    except Exception:
        rust_active = False
        rust_ver = None

    with tempfile.TemporaryDirectory() as tmpdir:
        am = AssetManager()
        ts_path = _make_tileset(tmpdir, 12, 4, 32)
        asset, _, _ = am.import_single_file(ts_path, default_tileset_config=TilesetConfig(32, 32))
        re = RenderEngine(am)

        # 1. Map Flood Fill (64x64, 128x128)
        for dim in (64, 128):
            def _bench_fill(d=dim):
                p = Project(map_width=d, map_height=d, tile_size=32)
                ctx = ToolContext(p, am, HistoryManager(), BrushSettings())
                ctx.active_layer = p.get_active_layer()
                ctx.selected_asset = asset
                FillTool().on_press(0, 0, ctx)
            results[f"map_flood_fill_{dim}x{dim}"] = _measure(_bench_fill, runs=5, warmup=1)

        # 2. Pixel Diff (build_pixel_edits_from_diff) 64x64 and 256x256
        for dim in (64, 256):
            orig = QImage(dim, dim, QImage.Format.Format_RGBA8888)
            orig.fill(QColor(40, 120, 80, 255))
            edit = orig.copy()
            for y in range(0, dim, 2):
                for x in range(0, dim, 2):
                    edit.setPixelColor(x, y, QColor(0, 0, 0, 0))
            results[f"pixel_diff_{dim}x{dim}"] = _measure(
                lambda o=orig, e=edit: build_pixel_edits_from_diff(o, e), runs=7, warmup=1
            )

        # 3. Pixel Editor Flood Fill (128x128 and 256x256)
        for dim in (128, 256):
            base_img = QImage(dim, dim, QImage.Format.Format_ARGB32)
            base_img.fill(QColor(30, 80, 140, 255))
            def _bench_px_fill(bi=base_img):
                eng = PixelEditorEngine(bi.copy())
                eng.flood_fill(0, 0, QColor(200, 40, 40, 255), tolerance=8)
            results[f"pixel_flood_fill_{dim}x{dim}"] = _measure(_bench_px_fill, runs=5, warmup=1)

        # 4. Viewport Rendering (1280x720) on 128x128 (5 layers) & 256x256 (10 layers)
        vp = QImage(1280, 720, QImage.Format.Format_ARGB32_Premultiplied)
        clip = QRectF(0, 0, 1280, 720)
        opts = RenderOptions(show_grid=True, render_checkerboard=False)
        for dim, layers in ((128, 5), (256, 10)):
            proj = _populate_project(am, asset.id, dim, dim, layers, 32, density=1.0)
            def _bench_render(pr=proj):
                p = QPainter(vp)
                re.render(p, pr, opts, clip_rect=clip)
                p.end()
            results[f"render_viewport_{dim}x{dim}_{layers}L"] = _measure(_bench_render, runs=9, warmup=2)

        # 5. Paths Prebuilt Tile Feature Extraction + Compatibility Scoring (12x4 = 48 tiles)
        from tileset_map_maker.core.paths.prebuilt_analyzer import (
            _FEATURE_CACHE,
            extract_tile_features_batch,
        )
        sheet_qimg = am.get_image(asset.id)
        cells_48 = [(c, r) for r in range(4) for c in range(12)]
        def _bench_paths_features():
            _FEATURE_CACHE.clear()
            return extract_tile_features_batch(sheet_qimg, cells_48, 32, 32, compute_compat=True)
        results["paths_analyze_48_tiles"] = _measure(_bench_paths_features, runs=5, warmup=1)

        # 6. Export Selected Map Tiles (8x8 = 64 tiles, 5 visible layers)
        proj_exp = _populate_project(am, asset.id, 32, 32, 5, 32, density=1.0)
        sel_64 = [(c, r) for r in range(8) for c in range(8)]
        out_zip = os.path.join(tmpdir, "bench_tiles.zip")
        results["export_selected_64_tiles_5L_zip"] = _measure(
            lambda: export_map_selected_tiles(
                proj_exp, re, sel_64, out_zip, output_format="zip", layer_mode="all_visible"
            ),
            runs=5,
            warmup=1,
        )

    return {
        "app_version": APP_VERSION,
        "python_version": platform.python_version(),
        "os": platform.platform(),
        "cpu_count": os.cpu_count(),
        "rust_active": rust_active,
        "rust_version": rust_ver,
        "benchmarks": results,
    }


if __name__ == "__main__":
    data = run_all_benchmarks()
    print(json.dumps(data, indent=2))
