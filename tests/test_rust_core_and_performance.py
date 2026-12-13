# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Parity, stability, and regression tests for Rust Core (`tmm_native`),
Chunk-Cached Rendering (`RenderEngine`), and Performance Diagnostics."""

import os
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.native_bridge import (
    get_native_module,
    get_native_status,
    qimage_to_rgba_bytes,
)
from tileset_map_maker.core.paths.prebuilt_analyzer import (
    _FEATURE_CACHE,
    compute_edge_compatibility,
    extract_tile_feature,
    extract_tile_features_batch,
)
from tileset_map_maker.core.performance_metrics import build_performance_diagnostics
from tileset_map_maker.core.pixel_editor import (
    PixelEditorEngine,
    build_pixel_edits_from_diff,
)
from tileset_map_maker.core.render_engine import RenderEngine, RenderOptions
from tileset_map_maker.core.tileset_exporter import is_qimage_completely_transparent
from tileset_map_maker.models.layer import ItemType, Layer, MapItem
from tileset_map_maker.models.project import Project


class TestRustCoreAndPerformance(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_native_core_is_active_and_reports_status(self) -> None:
        status = get_native_status()
        self.assertTrue(status["active"], f"Expected Rust Core active, got: {status}")
        self.assertEqual(status["engine"], "rust")
        self.assertIsNotNone(status["version"])
        self.assertGreaterEqual(status["rayon_threads"], 1)
        self.assertIsNone(status["error"])

    def test_pixel_diff_parity_rust_vs_python(self) -> None:
        orig = QImage(32, 32, QImage.Format.Format_ARGB32)
        orig.fill(QColor(40, 120, 60, 255))
        edit = orig.copy()
        # Erase a block and paint a block
        for y in range(4, 12):
            for x in range(4, 12):
                edit.setPixelColor(x, y, QColor(0, 0, 0, 0))
        for y in range(16, 24):
            for x in range(16, 24):
                edit.setPixelColor(x, y, QColor(220, 80, 30, 255))

        rust_res = build_pixel_edits_from_diff(orig, edit)
        with patch("tileset_map_maker.core.pixel_editor.get_native_module", return_value=None):
            py_res = build_pixel_edits_from_diff(orig, edit)

        self.assertIsNotNone(rust_res)
        self.assertEqual(rust_res, py_res)

        # Identical images -> None in both
        self.assertIsNone(build_pixel_edits_from_diff(orig, orig.copy()))

    def test_pixel_flood_fill_parity_rust_vs_python(self) -> None:
        img = QImage(32, 32, QImage.Format.Format_ARGB32)
        img.fill(QColor(20, 40, 80, 255))
        # Draw a dividing wall
        for y in range(32):
            img.setPixelColor(16, y, QColor(255, 255, 255, 255))

        eng_rust = PixelEditorEngine(img.copy())
        eng_rust.selection = {(x, y) for y in range(2, 28) for x in range(2, 30)}
        changed_rust = eng_rust.flood_fill(4, 4, QColor(200, 30, 30, 255), tolerance=5)

        eng_py = PixelEditorEngine(img.copy())
        eng_py.selection = set(eng_rust.selection)
        with patch("tileset_map_maker.core.pixel_editor.get_native_module", return_value=None):
            changed_py = eng_py.flood_fill(4, 4, QColor(200, 30, 30, 255), tolerance=5)

        self.assertEqual(changed_rust, changed_py)
        self.assertEqual(eng_rust.image, eng_py.image)

    def test_transparent_check_parity(self) -> None:
        empty = QImage(32, 32, QImage.Format.Format_ARGB32)
        empty.fill(QColor(0, 0, 0, 0))
        self.assertTrue(is_qimage_completely_transparent(empty))

        non_empty = empty.copy()
        non_empty.setPixelColor(31, 31, QColor(10, 20, 30, 1))
        self.assertFalse(is_qimage_completely_transparent(non_empty))

    def test_grid_flood_fill_i32_correctness(self) -> None:
        native = get_native_module()
        self.assertIsNotNone(native)
        # 5x5 grid with a vertical barrier at col=2
        grid = [0] * 25
        for r in range(5):
            grid[r * 5 + 2] = 1
        coords = set(native.grid_flood_fill_i32(grid, 5, 5, 0, 0))
        expected = {(c, r) for r in range(5) for c in (0, 1)}
        self.assertEqual(coords, expected)

    def test_paths_batch_feature_extraction_parity(self) -> None:
        sheet = QImage(4 * 32, 2 * 32, QImage.Format.Format_ARGB32)
        sheet.fill(QColor(0, 0, 0, 0))
        p = QPainter(sheet)
        for r in range(2):
            for c in range(4):
                p.fillRect(c * 32 + 2, r * 32 + 2, 28, 28, QColor(40 + c * 40, 80 + r * 60, 120, 255))
        p.end()

        cells = [(c, r) for r in range(2) for c in range(4)]
        _FEATURE_CACHE.clear()
        rust_feats, rust_compat = extract_tile_features_batch(
            sheet, cells, 32, 32, compute_compat=True
        )
        _FEATURE_CACHE.clear()
        py_feats = [extract_tile_feature(sheet, c, r, 32, 32) for c, r in cells]

        self.assertEqual(len(rust_feats), len(py_feats))
        for rf, pf in zip(rust_feats, py_feats):
            self.assertEqual((rf.col, rf.row), (pf.col, pf.row))
            self.assertEqual(rf.is_empty, pf.is_empty)
            self.assertAlmostEqual(rf.alpha_ratio, pf.alpha_ratio, places=2)
            for ch in range(3):
                self.assertAlmostEqual(rf.mean_rgb[ch], pf.mean_rgb[ch], delta=2.0)

        # Verify compatibility matrix values match Python formula
        self.assertEqual(len(rust_compat), len(cells) * len(cells))
        for i, j, d, score in rust_compat:
            py_score = compute_edge_compatibility(rust_feats[i], d, rust_feats[j])
            self.assertAlmostEqual(score, py_score, delta=0.01)

    def test_chunk_cached_rendering_pixel_exact_parity_and_invalidation(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            sheet_path = os.path.join(tmpdir, "tiles.png")
            img = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
            for r in range(4):
                for c in range(4):
                    for y in range(r * 32, (r + 1) * 32):
                        for x in range(c * 32, (c + 1) * 32):
                            img.putpixel((x, y), ((c * 60 + 20) % 255, (r * 55 + 40) % 255, 110, 255))
            img.save(sheet_path)

            am = AssetManager()
            asset, _, _ = am.import_single_file(sheet_path)
            proj = Project(name="ChunkTest", map_width=40, map_height=40, tile_size=32)
            proj.layers.clear()
            layer = Layer(name="Ground")
            proj.layers.append(layer)
            for r in range(40):
                for c in range(40):
                    layer.set_tile(
                        c,
                        r,
                        MapItem(
                            asset_id=asset.id,
                            col=c,
                            row=r,
                            item_type=ItemType.TILE,
                            source_x=(c % 4) * 32,
                            source_y=(r % 4) * 32,
                            source_w=32,
                            source_h=32,
                            dest_w=32,
                            dest_h=32,
                            flip_x=((c + r) % 5 == 0),
                        ),
                    )

            re = RenderEngine(am)
            opts = RenderOptions(show_grid=False, render_checkerboard=False)
            clip = QRectF(0, 0, 640, 480)

            def _render_to_img(chunked: bool) -> QImage:
                re.chunk_caching_enabled = chunked
                out = QImage(640, 480, QImage.Format.Format_ARGB32_Premultiplied)
                out.fill(QColor(0, 0, 0, 255))
                p = QPainter(out)
                re.render(p, proj, opts, clip_rect=clip)
                p.end()
                return out

            img_uncached = _render_to_img(False)
            img_cached_1 = _render_to_img(True)
            img_cached_2 = _render_to_img(True)
            self.assertEqual(img_uncached, img_cached_1)
            self.assertEqual(img_uncached, img_cached_2)
            self.assertGreater(re.get_cache_stats()["chunk_hits"], 0)

            # Mutate a single tile -> chunk must invalidate and match uncached
            layer.set_tile(
                2,
                2,
                MapItem(
                    asset_id=asset.id,
                    col=2,
                    row=2,
                    item_type=ItemType.TILE,
                    source_x=96,
                    source_y=96,
                    source_w=32,
                    source_h=32,
                    dest_w=32,
                    dest_h=32,
                ),
            )
            self.assertEqual(_render_to_img(False), _render_to_img(True))

            # Clear layer -> chunks must invalidate completely
            layer.clear()
            self.assertEqual(_render_to_img(False), _render_to_img(True))

            # Verify diagnostics payload
            diag = build_performance_diagnostics(re)
            self.assertIn("native_engine", diag)
            self.assertTrue(diag["native_engine"]["active"])
            self.assertIn("cache_stats", diag)
            self.assertIn("render_metrics", diag)


if __name__ == "__main__":
    unittest.main()
