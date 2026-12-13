#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Rigorous v2 Performance & Scalability Benchmark Suite for TileSet Map Maker.

Measures:
- Cold-cache vs Warm-cache vs Dirty-chunk (1-tile edit + re-render) viewport rendering.
- End-to-end user operations (including Python<->Rust conversion, Undo push, re-render).
- Real whole-process memory (Linux VmRSS + PSS, Windows WorkingSetSize) alongside tracemalloc.
- Large-map scalability (256x256, 512x512, 1024x1024, sparse 2048x2048) & animated objects.
"""

import gc
import json
import os
import platform
import statistics
import sys
import tempfile
import time
import tracemalloc
from typing import Any, Callable, Dict, List

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.animation import AnimationDefinition, AnimationFrame
from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.history import HistoryManager
from tileset_map_maker.core.native_bridge import get_native_status
from tileset_map_maker.core.paths.prebuilt_analyzer import (
    _FEATURE_CACHE,
    extract_tile_features_batch,
)
from tileset_map_maker.core.performance_metrics import PerformanceMetrics
from tileset_map_maker.core.pixel_editor import (
    PixelEditorEngine,
    build_pixel_edits_from_diff,
)
from tileset_map_maker.core.render_engine import RenderEngine, RenderOptions
from tileset_map_maker.core.tileset_exporter import (
    EXPORT_MODE_SINGLE_IMAGE,
    export_map_selected_tiles,
)
from tileset_map_maker.core.tools.base import BrushSettings, ToolContext
from tileset_map_maker.core.tools.fill import FillTool
from tileset_map_maker.core.tools.wand import WandTool
from tileset_map_maker.models.asset import TilesetConfig
from tileset_map_maker.models.layer import ItemType, Layer, MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.version import APP_VERSION


def _measure(fn: Callable[[], Any], runs: int = 5, warmup: int = 1) -> Dict[str, float]:
    for _ in range(warmup):
        fn()
    gc.collect()
    rss_before = PerformanceMetrics.process_memory_mb()
    pss_before = PerformanceMetrics.process_pss_mb()
    times_ms: List[float] = []
    tracemalloc.start()
    for _ in range(runs):
        t0 = time.perf_counter()
        fn()
        times_ms.append((time.perf_counter() - t0) * 1000.0)
    _, py_peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    rss_after = PerformanceMetrics.process_memory_mb()
    pss_after = PerformanceMetrics.process_pss_mb()
    times_ms.sort()
    return {
        "median_ms": round(statistics.median(times_ms), 3),
        "p95_ms": round(times_ms[min(len(times_ms) - 1, int(len(times_ms) * 0.95))], 3),
        "py_peak_mb": round(py_peak / (1024 * 1024), 3),
        "rss_mb": rss_after,
        "rss_delta_mb": round(rss_after - rss_before, 2),
        "pss_mb": pss_after,
        "pss_delta_mb": round(pss_after - pss_before, 2),
    }


def _make_tileset(tmpdir: str, cols: int = 12, rows: int = 4, ts: int = 32) -> str:
    path = os.path.join(tmpdir, f"bench_{cols}x{rows}_{ts}.png")
    img = Image.new("RGBA", (cols * ts, rows * ts), (0, 0, 0, 0))
    for r in range(rows):
        for c in range(cols):
            rgb = ((c * 29 + 40) % 255, (r * 57 + 60) % 255, ((c + r) * 37 + 80) % 255, 255)
            for y in range(r * ts + 1, (r + 1) * ts - 1):
                for x in range(c * ts + 1, (c + 1) * ts - 1):
                    img.putpixel((x, y), rgb)
    img.save(path)
    return path


def _populate_project(
    asset_id: str,
    width: int,
    height: int,
    layers: int,
    ts: int = 32,
    step: int = 1,
) -> Project:
    proj = Project(name=f"Bench_{width}x{height}", map_width=width, map_height=height, tile_size=ts)
    proj.layers.clear()
    for li in range(layers):
        layer = Layer(name=f"Layer {li + 1}")
        proj.layers.append(layer)
        tiles = layer.tiles
        for r in range(0, height, step):
            for c in range(0, width, step):
                tiles[(c, r)] = MapItem(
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
                )
    return proj


def run_v2_benchmarks() -> Dict[str, Any]:
    _app = QApplication.instance() or QApplication(sys.argv)
    nst = get_native_status()
    results: Dict[str, Dict[str, float]] = {}

    with tempfile.TemporaryDirectory() as tmpdir:
        am = AssetManager()
        ts_path = _make_tileset(tmpdir, 12, 4, 32)
        asset, _, _ = am.import_single_file(ts_path, default_tileset_config=TilesetConfig(32, 32))
        re = RenderEngine(am)
        vp = QImage(1280, 720, QImage.Format.Format_ARGB32_Premultiplied)
        clip = QRectF(0, 0, 1280, 720)
        opts = RenderOptions(show_grid=True, render_checkerboard=False)

        # 1. Cold vs Warm vs Dirty-1-chunk Rendering (128x128 5L & 256x256 10L)
        for dim, layers in ((128, 5), (256, 10)):
            proj = _populate_project(asset.id, dim, dim, layers, 32)
            tag = f"{dim}x{dim}_{layers}L"

            def _cold(pr=proj):
                re.clear_caches()
                p = QPainter(vp)
                re.render(p, pr, opts, clip_rect=clip)
                p.end()

            def _warm(pr=proj):
                p = QPainter(vp)
                re.render(p, pr, opts, clip_rect=clip)
                p.end()

            # Prime warm cache once before measuring dirty 1-tile edit + re-render
            _cold()
            toggle = [0]

            def _dirty_1tile(pr=proj):
                toggle[0] += 1
                lyr = pr.layers[0]
                lyr.set_tile(
                    5,
                    5,
                    MapItem(
                        asset_id=asset.id,
                        col=5,
                        row=5,
                        source_x=(toggle[0] % 12) * 32,
                        source_y=0,
                        source_w=32,
                        source_h=32,
                        dest_w=32,
                        dest_h=32,
                    ),
                )
                p = QPainter(vp)
                re.render(p, pr, opts, clip_rect=clip)
                p.end()

            results[f"render_cold_{tag}"] = _measure(_cold, runs=5, warmup=1)
            _cold()
            results[f"render_warm_{tag}"] = _measure(_warm, runs=9, warmup=2)
            results[f"render_dirty_1tile_{tag}"] = _measure(_dirty_1tile, runs=7, warmup=1)
            del proj
            re.clear_caches()
            gc.collect()

        # 2. End-to-End Map Flood Fill (128x128) + Undo/Redo
        def _bench_fill_e2e():
            p = Project(map_width=128, map_height=128, tile_size=32)
            hm = HistoryManager()
            ctx = ToolContext(p, am, hm, active_layer=p.get_active_layer(), selected_asset=asset)
            FillTool().on_press(0, 0, ctx)
            return hm, p

        results["map_flood_fill_128x128_e2e"] = _measure(_bench_fill_e2e, runs=5, warmup=1)

        hm_u, p_u = _bench_fill_e2e()
        def _bench_undo_redo():
            hm_u.undo()
            hm_u.redo()
        results["map_flood_fill_128x128_undo_redo"] = _measure(_bench_undo_redo, runs=5, warmup=1)
        del hm_u, p_u

        # 3. Magic Wand Large Area Selection (256x256)
        p_wand = Project(map_width=256, map_height=256, tile_size=32)
        ctx_w = ToolContext(p_wand, am, HistoryManager(), active_layer=p_wand.get_active_layer())
        results["wand_select_256x256"] = _measure(lambda: WandTool().on_press(0, 0, ctx_w), runs=5, warmup=1)
        del p_wand

        # 4. Pixel Flood Fill & Diff (256x256)
        base_img = QImage(256, 256, QImage.Format.Format_ARGB32)
        base_img.fill(QColor(30, 80, 140, 255))
        results["pixel_flood_fill_256x256"] = _measure(
            lambda: PixelEditorEngine(base_img.copy()).flood_fill(0, 0, QColor(200, 40, 40, 255), tolerance=8),
            runs=5,
            warmup=1,
        )
        edit_img = base_img.copy()
        for y in range(64, 192):
            for x in range(64, 192):
                edit_img.setPixelColor(x, y, QColor(200, 60, 40, 255))
        results["pixel_diff_256x256"] = _measure(
            lambda: build_pixel_edits_from_diff(base_img, edit_img), runs=5, warmup=1
        )

        # 5. Paths 48-tile Analysis (Rayon parallel)
        sheet_qimg = am.get_image(asset.id)
        cells_48 = [(c, r) for r in range(4) for c in range(12)]
        def _bench_paths():
            _FEATURE_CACHE.clear()
            return extract_tile_features_batch(sheet_qimg, cells_48, 32, 32, compute_compat=True)
        results["paths_analyze_48_tiles"] = _measure(_bench_paths, runs=5, warmup=1)

        # 6. Scalability Tests: 512x512 (2L dense), 1024x1024 (1L 25% density), 2048x2048 (1L sparse)
        for dim, layers, step, label in (
            (512, 2, 1, "scale_512x512_2L_dense"),
            (1024, 1, 2, "scale_1024x1024_1L_25pct"),
            (2048, 1, 4, "scale_2048x2048_1L_sparse"),
        ):
            t_build = time.perf_counter()
            sp = _populate_project(asset.id, dim, dim, layers, 32, step=step)
            build_ms = round((time.perf_counter() - t_build) * 1000.0, 2)
            re.clear_caches()
            cold = _measure(lambda pr=sp: (re.clear_caches(), _render_once(re, vp, pr, opts, clip)), runs=3, warmup=0)
            warm = _measure(lambda pr=sp: _render_once(re, vp, pr, opts, clip), runs=7, warmup=1)
            results[f"{label}_cold"] = {**cold, "populate_ms": build_ms}
            results[f"{label}_warm"] = warm
            del sp
            re.clear_caches()
            gc.collect()

        # 7. Animated Objects Stress Test (50 animated 1x2 doors visible in viewport on 256x256 map)
        p_anim = _populate_project(asset.id, 256, 256, 2, 32)
        anim_layer = p_anim.layers[1]
        door_anim = AnimationDefinition(
            enabled=True,
            frames=[
                AnimationFrame(asset_id=asset.id, source_x=i * 32, source_y=0, source_w=32, source_h=32, duration_ms=150)
                for i in range(4)
            ],
        ).to_dict()
        for i in range(50):
            c = (i * 2) % 36
            r = (i // 18) * 3 + 1
            anim_layer.set_tile(
                c,
                r,
                MapItem(
                    asset_id=asset.id,
                    col=c,
                    row=r,
                    source_x=0,
                    source_y=0,
                    source_w=32,
                    source_h=32,
                    dest_w=32,
                    dest_h=32,
                    group_id=f"anim_door_{i}",
                    animation=door_anim,
                ),
            )
        re.clear_caches()
        _render_once(re, vp, p_anim, opts, clip)
        results["render_256x256_50_animated_objects"] = _measure(
            lambda: _render_once(re, vp, p_anim, opts, clip), runs=9, warmup=2
        )

        # 8. Single-Image Multi-Layer Overlay Export (4x3, 5 layers)
        p_exp = _populate_project(asset.id, 32, 32, 5, 32)
        out_png = os.path.join(tmpdir, "overlay_4x3.png")
        cells_12 = [(c, r) for r in range(3) for c in range(4)]
        results["export_single_image_4x3_5L"] = _measure(
            lambda: export_map_selected_tiles(
                p_exp, re, cells_12, out_png, export_mode=EXPORT_MODE_SINGLE_IMAGE, layer_mode="all_visible"
            ),
            runs=5,
            warmup=1,
        )

    return {
        "app_version": APP_VERSION,
        "python_version": platform.python_version(),
        "os": platform.platform(),
        "cpu_count": os.cpu_count(),
        "native_status": nst,
        "process_rss_mb_end": PerformanceMetrics.process_memory_mb(),
        "process_pss_mb_end": PerformanceMetrics.process_pss_mb(),
        "benchmarks": results,
    }


def _render_once(re: RenderEngine, vp: QImage, proj: Project, opts: RenderOptions, clip: QRectF) -> None:
    p = QPainter(vp)
    re.render(p, proj, opts, clip_rect=clip)
    p.end()


if __name__ == "__main__":
    print(json.dumps(run_v2_benchmarks(), indent=2))
