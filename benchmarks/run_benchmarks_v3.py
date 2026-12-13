#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Rigorous v3 Performance, Memory Isolation & Animation Stress Benchmark Suite.

Features:
- True isolated-subprocess RSS/PSS measurements (zero cross-scenario accumulation).
- Project open -> render -> close -> reopen 3x memory leak verification.
- Animated objects stress scaling: 50, 100, 250, 500, 1000 animated objects.
- Cold vs Warm vs In-Place Dirty 1-tile rendering on identical CHUNK_SIZE=16 config.
- Detailed Map Flood Fill 128x128 end-to-end + Undo/Redo breakdown.
"""

import argparse
import gc
import json
import os
import platform
import statistics
import subprocess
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
from tileset_map_maker.core.tools.base import ToolContext
from tileset_map_maker.core.tools.fill import FillTool
from tileset_map_maker.core.tools.wand import WandTool
from tileset_map_maker.models.asset import TilesetConfig
from tileset_map_maker.models.layer import ItemType, Layer, MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.version import APP_VERSION


def _measure(fn: Callable[[], Any], runs: int = 7, warmup: int = 1) -> Dict[str, float]:
    for _ in range(warmup):
        fn()
    gc.collect()
    times_ms: List[float] = []
    tracemalloc.start()
    for _ in range(runs):
        t0 = time.perf_counter()
        fn()
        times_ms.append((time.perf_counter() - t0) * 1000.0)
    _, py_peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    times_ms.sort()
    return {
        "median_ms": round(statistics.median(times_ms), 3),
        "p95_ms": round(times_ms[min(len(times_ms) - 1, int(len(times_ms) * 0.95))], 3),
        "py_peak_mb": round(py_peak / (1024 * 1024), 3),
        "rss_mb": PerformanceMetrics.process_memory_mb(),
        "pss_mb": PerformanceMetrics.process_pss_mb(),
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


def _populate_project(asset_id: str, width: int, height: int, layers: int, ts: int = 32, step: int = 1) -> Project:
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


def _render_once(re: RenderEngine, vp: QImage, proj: Project, opts: RenderOptions, clip: QRectF) -> None:
    p = QPainter(vp)
    re.render(p, proj, opts, clip_rect=clip)
    p.end()


def _run_isolated_memory_scenario(scenario: str) -> Dict[str, Any]:
    _app = QApplication.instance() or QApplication(sys.argv)
    if scenario == "idle_startup":
        am = AssetManager()
        _re = RenderEngine(am)
        gc.collect()
        return {
            "rss_mb": PerformanceMetrics.process_memory_mb(),
            "pss_mb": PerformanceMetrics.process_pss_mb(),
        }

    with tempfile.TemporaryDirectory() as tmpdir:
        am = AssetManager()
        ts_path = _make_tileset(tmpdir, 12, 4, 32)
        asset, _, _ = am.import_single_file(ts_path, default_tileset_config=TilesetConfig(32, 32))
        re = RenderEngine(am)
        vp = QImage(1280, 720, QImage.Format.Format_ARGB32_Premultiplied)
        clip = QRectF(0, 0, 1280, 720)
        opts = RenderOptions(show_grid=True, render_checkerboard=False)

        if scenario == "project_lifecycle_3x":
            snapshots = []
            for cycle in range(3):
                proj = _populate_project(asset.id, 128, 128, 5, 32)
                _render_once(re, vp, proj, opts, clip)
                open_rss = PerformanceMetrics.process_memory_mb()
                open_pss = PerformanceMetrics.process_pss_mb()
                del proj
                re.clear_caches()
                gc.collect()
                closed_rss = PerformanceMetrics.process_memory_mb()
                closed_pss = PerformanceMetrics.process_pss_mb()
                snapshots.append(
                    {
                        "cycle": cycle + 1,
                        "open_rss_mb": open_rss,
                        "open_pss_mb": open_pss,
                        "closed_rss_mb": closed_rss,
                        "closed_pss_mb": closed_pss,
                    }
                )
            return {"cycles": snapshots}

        if scenario == "large_512x512_2L":
            proj = _populate_project(asset.id, 512, 512, 2, 32)
            _render_once(re, vp, proj, opts, clip)
            open_rss = PerformanceMetrics.process_memory_mb()
            open_pss = PerformanceMetrics.process_pss_mb()
            del proj
            re.clear_caches()
            gc.collect()
            return {
                "open_rss_mb": open_rss,
                "open_pss_mb": open_pss,
                "after_close_rss_mb": PerformanceMetrics.process_memory_mb(),
                "after_close_pss_mb": PerformanceMetrics.process_pss_mb(),
            }

    raise ValueError(f"Unknown scenario: {scenario}")


def _run_main_benchmarks() -> Dict[str, Any]:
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

        # 1. Cold vs Warm vs In-Place Dirty 1-tile Rendering
        for dim, layers in ((128, 5), (256, 10)):
            proj = _populate_project(asset.id, dim, dim, layers, 32)
            tag = f"{dim}x{dim}_{layers}L"

            results[f"render_cold_{tag}"] = _measure(
                lambda pr=proj: (re.clear_caches(), _render_once(re, vp, pr, opts, clip)),
                runs=5,
                warmup=1,
            )
            re.clear_caches()
            _render_once(re, vp, proj, opts, clip)
            results[f"render_warm_{tag}"] = _measure(
                lambda pr=proj: _render_once(re, vp, pr, opts, clip), runs=9, warmup=2
            )

            toggle = [0]
            def _dirty_1tile(pr=proj):
                toggle[0] += 1
                pr.layers[0].set_tile(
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
                _render_once(re, vp, pr, opts, clip)

            results[f"render_dirty_1tile_{tag}"] = _measure(_dirty_1tile, runs=9, warmup=2)
            del proj
            re.clear_caches()
            gc.collect()

        # 2. Animated Objects Stress Scaling: 50, 100, 250, 500, 1000 visible animated objects
        door_anim = AnimationDefinition(
            enabled=True,
            frames=[
                AnimationFrame(asset_id=asset.id, source_x=i * 32, source_y=0, source_w=32, source_h=32, duration_ms=150)
                for i in range(4)
            ],
        ).to_dict()
        for anim_count in (50, 100, 250, 500, 1000):
            p_anim = _populate_project(asset.id, 256, 256, 2, 32)
            anim_layer = p_anim.layers[1]
            # Place all `anim_count` animated tiles inside the 40x23 viewport so ALL are rendered!
            for i in range(anim_count):
                c = i % 40
                r = (i // 40) % 23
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
                        group_id=f"anim_{i}",
                        animation=door_anim,
                    ),
                )
            re.clear_caches()
            _render_once(re, vp, p_anim, opts, clip)
            results[f"render_256x256_{anim_count}_animated"] = _measure(
                lambda pr=p_anim: _render_once(re, vp, pr, opts, clip), runs=9, warmup=2
            )
            del p_anim
            re.clear_caches()
            gc.collect()

        # 3. Map Flood Fill 128x128 End-to-End + Undo/Redo (TileFillCommand)
        def _bench_fill_e2e():
            p = Project(map_width=128, map_height=128, tile_size=32)
            hm = HistoryManager()
            ctx = ToolContext(p, am, hm, active_layer=p.get_active_layer(), selected_asset=asset)
            FillTool().on_press(0, 0, ctx)
            return hm, p

        results["map_flood_fill_128x128_e2e"] = _measure(_bench_fill_e2e, runs=5, warmup=1)
        hm_u, p_u = _bench_fill_e2e()
        results["map_flood_fill_128x128_undo_redo"] = _measure(
            lambda: (hm_u.undo(), hm_u.redo()), runs=5, warmup=1
        )
        del hm_u, p_u

        # 4. Magic Wand 256x256
        p_wand = Project(map_width=256, map_height=256, tile_size=32)
        ctx_w = ToolContext(p_wand, am, HistoryManager(), active_layer=p_wand.get_active_layer())
        results["wand_select_256x256"] = _measure(lambda: WandTool().on_press(0, 0, ctx_w), runs=5, warmup=1)
        del p_wand

        # 5. Pixel Flood Fill, Pixel Diff, Paths 48-tile Analysis, Single-Image Export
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
        sheet_qimg = am.get_image(asset.id)
        cells_48 = [(c, r) for r in range(4) for c in range(12)]
        results["paths_analyze_48_tiles"] = _measure(
            lambda: (_FEATURE_CACHE.clear(), extract_tile_features_batch(sheet_qimg, cells_48, 32, 32, compute_compat=True)),
            runs=5,
            warmup=1,
        )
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

    # 6. True isolated-subprocess memory profiles (zero cross-scenario accumulation)
    isolated_mem: Dict[str, Any] = {}
    for sc in ("idle_startup", "project_lifecycle_3x", "large_512x512_2L"):
        proc = subprocess.run(
            [sys.executable, __file__, "--scenario", sc],
            capture_output=True,
            text=True,
            check=True,
        )
        isolated_mem[sc] = json.loads(proc.stdout)

    return {
        "app_version": APP_VERSION,
        "python_version": platform.python_version(),
        "os": platform.platform(),
        "cpu_count": os.cpu_count(),
        "chunk_size_tiles": RenderEngine.CHUNK_SIZE,
        "native_status": nst,
        "benchmarks": results,
        "isolated_memory": isolated_mem,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", default=None)
    args = parser.parse_args()
    if args.scenario:
        print(json.dumps(_run_isolated_memory_scenario(args.scenario), indent=2))
    else:
        print(json.dumps(_run_main_benchmarks(), indent=2))


if __name__ == "__main__":
    main()
