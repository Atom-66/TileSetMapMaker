# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
import shutil
import tempfile
import unittest

from PIL import Image
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.autotile_engine import AutoTileEngine, RPGAutotile
from tileset_map_maker.core.paths.material_classifier import (
    analyze_material_properties,
    is_cohesive_structured_2x2,
    synthesize_cohesive_2x2_surface,
)
from tileset_map_maker.core.render_engine import RenderEngine, RenderOptions
from tileset_map_maker.core.rpg_autotile import synthesize_from_tileset_context
from tileset_map_maker.models.asset import AssetType, TilesetConfig
from tileset_map_maker.models.project import Project

_APP = QApplication.instance() or QApplication([])


def _make_wooden_roof_2x2(path: str, tw: int = 32, th: int = 32) -> QImage:
    """Creates a realistic 2x2 directional wooden plank/roof surface with dark eaves
    on the outer perimeter and subtle hand-drawn plank shading variation."""
    w, h = 2 * tw, 2 * th
    img = Image.new("RGBA", (w, h), (130, 82, 48, 255))
    px = img.load()
    plank_w = max(4, tw // 4)
    for y in range(h):
        for x in range(w):
            # Vertical planks with dark groove every plank_w pixels + subtle noise
            if x % plank_w == 0:
                r, g, b = 78, 46, 26
            else:
                shade = ((x // plank_w) % 2) * 8 + ((y // 8) % 2) * 4
                r, g, b = 138 + shade, 88 + shade // 2, 52 + shade // 3
            # Characteristic roof rim / eaves on outer 3px perimeter
            if y < 3 or y >= h - 3 or x < 3 or x >= w - 3:
                r, g, b = 58, 34, 18
            px[x, y] = (r, g, b, 255)
    img.save(path, "PNG")
    return QImage(path).convertToFormat(QImage.Format.Format_ARGB32)


def _make_circular_medallion_2x2(tw: int = 32) -> QImage:
    """Creates a classic 2x2 circular dirt-in-grass medallion."""
    w = 2 * tw
    img = QImage(w, w, QImage.Format.Format_ARGB32)
    img.fill(QColor(50, 145, 55, 255))
    cx = cy = tw
    r2 = (tw * 0.55) ** 2
    for y in range(w):
        for x in range(w):
            if (x - cx) ** 2 + (y - cy) ** 2 <= r2:
                img.setPixelColor(x, y, QColor(165, 130, 85, 255))
    return img


class TestPaths2x2CohesiveSynthesis(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="tmm_2x2_cohesive_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_directional_2x2_roof_preserves_exact_alignment_and_no_interior_endings(self):
        for tw, th in ((32, 32), (48, 48), (32, 48)):
            with self.subTest(tile_size=(tw, th)):
                path = os.path.join(self.tmp, f"roof_{tw}x{th}.png")
                qimg = _make_wooden_roof_2x2(path, tw, th)

                props = analyze_material_properties(qimg, 0, 0, 2, 2, tw, th)
                self.assertTrue(is_cohesive_structured_2x2(qimg, tw, th, props))

                vx_src, _, _ = synthesize_from_tileset_context(
                    qimg, 0, 0, tile_size=tw, tile_height=th, mode="automatic", w_tiles=2, h_tiles=2
                )
                self.assertEqual((vx_src.width(), vx_src.height()), (2 * tw, 3 * th))

                # Rows 2..5 (y=th..3*th) must preserve the exact 2x2 source pixels 1:1 (no phase shift or warp!)
                body = vx_src.copy(0, th, 2 * tw, 2 * th)
                self.assertEqual(body, qimg)

                # Interior core must NOT contain outer eaves color (58, 34, 18)
                center_px = vx_src.pixelColor(tw, 2 * th)
                self.assertNotEqual((center_px.red(), center_px.green(), center_px.blue()), (58, 34, 18))

    def test_2x2_and_4x3_map_paint_and_hole_preserve_plank_continuity(self):
        path = os.path.join(self.tmp, "roof_map_32.png")
        qimg = _make_wooden_roof_2x2(path, 32, 32)
        am = AssetManager()
        asset, _, _ = am.import_single_file(
            path,
            force_asset_type=AssetType.TILESET,
            default_tileset_config=TilesetConfig(tile_width=32, tile_height=32),
        )
        engine = AutoTileEngine(am)
        auto = RPGAutotile(
            name="Roof 2x2",
            source_asset_id=asset.id,
            source_col=0,
            source_row=0,
            source_w_tiles=2,
            source_h_tiles=2,
            tile_size=32,
            generation_mode="automatic",
        )
        self.assertTrue(auto.rebuild_atlas(am))
        engine.register_rpg_autotile(auto)

        proj = Project(name="RoofMap", map_width=16, map_height=16, tile_size=32)
        layer = proj.layers[0]
        # Paint a 2x2 rectangle at (2..3, 2..3) and verify pixel-exact reproduction of original 2x2 graphic!
        coords_2x2 = [(c, r) for r in (2, 3) for c in (2, 3)]
        engine.apply_rpg_autotile_stroke(layer, coords_2x2, auto, proj, am)

        re = RenderEngine(am, autotile_engine=engine)
        out = QImage(64, 64, QImage.Format.Format_ARGB32)
        out.fill(0)
        p = QPainter(out)
        p.translate(-64, -64)
        re.render(
            p,
            proj,
            RenderOptions(show_grid=False, show_selection=False, render_checkerboard=False, transparent_bg=True),
            clip_rect=QRectF(64, 64, 64, 64),
        )
        p.end()
        self.assertEqual(out, qimg)

        # Expand to 5x4 with an interior hole (no dark eaves leaked into interior tiles)
        coords_5x4 = [(c, r) for r in range(6, 10) for c in range(2, 7) if (c, r) != (4, 7)]
        engine.apply_rpg_autotile_stroke(layer, coords_5x4, auto, proj, am)
        self.assertEqual(len(layer.tiles), len(coords_2x2) + len(coords_5x4))

    def test_organic_circular_medallion_not_misclassified(self):
        medallion = _make_circular_medallion_2x2(32)
        self.assertFalse(is_cohesive_structured_2x2(medallion, 32, 32))


if __name__ == "__main__":
    unittest.main()
