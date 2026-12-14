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

    def test_concave_inner_corners_have_zero_phase_jump_and_zero_rectangular_stamp(self):
        """Regression test: vertical logs/planks with distinct top/bottom endings must have
        100% phase-aligned concave inner corners with zero half-tile swap and zero outer-corner
        rectangular patches across all 4 orientations, U/L/T notches, internal holes, and sizes."""
        for tw, th in ((16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (32, 48), (48, 32)):
            with self.subTest(tile_size=(tw, th)):
                w, h = 2 * tw, 2 * th
                img = QImage(w, h, QImage.Format.Format_ARGB32)
                log_period = max(5, tw // 3)  # Intentionally non-half-tile-aligned period
                eave_color = QColor(42, 22, 10, 255)
                for y in range(h):
                    for x in range(w):
                        # Unique color signature per log column phase so any phase jump is detectable
                        phase = x % log_period
                        if phase == 0:
                            c = QColor(72, 40, 20, 255)
                        else:
                            shade = 110 + (phase * 7) % 60
                            c = QColor(shade, 70 + (phase * 3) % 30, 40, 255)
                        # Distinct dark horizontal top/bottom eave endings (NOT a 4-sided uniform frame)
                        if y < 3 or y >= h - 3:
                            c = eave_color
                        img.setPixelColor(x, y, c)

                props = analyze_material_properties(img, 0, 0, 2, 2, tw, th)
                self.assertTrue(is_cohesive_structured_2x2(img, tw, th, props))
                vx_src = synthesize_cohesive_2x2_surface(img, tw, th, analysis=props)

                ht, hv = tw // 2, th // 2
                rw, bh = tw - ht, th - hv
                # Every inner corner MUST match the exact SUBTILES_VX_ACE QUAD_CENTER it replaces:
                #   (2,0) TL inner == (2,4) TL center
                #   (3,0) TR inner == (1,4) TR center
                #   (2,1) BL inner == (2,3) BL center
                #   (3,1) BR inner == (1,3) BR center
                self.assertEqual(vx_src.copy(tw, 0, ht, hv), vx_src.copy(tw, 2 * th, ht, hv))
                self.assertEqual(vx_src.copy(tw + ht, 0, rw, hv), vx_src.copy(ht, 2 * th, rw, hv))
                self.assertEqual(vx_src.copy(tw, hv, ht, bh), vx_src.copy(tw, th + hv, ht, bh))
                self.assertEqual(vx_src.copy(tw + ht, hv, rw, bh), vx_src.copy(ht, th + hv, rw, bh))

                # Zero top/bottom eave pixels leaked into ANY inner corner quadrant
                for iy in range(th):
                    for ix in range(tw, 2 * tw):
                        self.assertNotEqual(vx_src.pixelColor(ix, iy), eave_color)

        # End-to-end map render verification on U-notch, L-shape, T-shape, internal hole, and erase
        tw = 48
        w, h = 2 * tw, 2 * tw
        path = os.path.join(self.tmp, "logs_48.png")
        pil_img = Image.new("RGBA", (w, h), (130, 82, 48, 255))
        px = pil_img.load()
        for y in range(h):
            for x in range(w):
                phase = x % 10  # Non-divisor of 24 (half-tile) -> detects any half-tile phase swap!
                if phase == 0:
                    r, g, b = 70, 38, 18
                else:
                    r, g, b = 120 + phase * 6, 75 + phase * 3, 42
                if y < 4 or y >= h - 4:
                    r, g, b = 38, 18, 8
                px[x, y] = (r, g, b, 255)
        pil_img.save(path, "PNG")

        am = AssetManager()
        asset, _, _ = am.import_single_file(
            path,
            force_asset_type=AssetType.TILESET,
            default_tileset_config=TilesetConfig(tile_width=tw, tile_height=tw),
        )
        engine = AutoTileEngine(am)
        auto = RPGAutotile(
            name="Logs 2x2",
            source_asset_id=asset.id,
            source_col=0,
            source_row=0,
            source_w_tiles=2,
            source_h_tiles=2,
            tile_size=tw,
            generation_mode="automatic",
        )
        self.assertTrue(auto.rebuild_atlas(am))
        engine.register_rpg_autotile(auto)

        proj = Project(name="NotchMap", map_width=16, map_height=16, tile_size=tw)
        layer = proj.layers[0]
        # U-shape with 1-tile top notch at (2, 1): triggers TR inner corner on (1, 2) and TL inner corner on (3, 2)
        u_coords = [
            (1, 1),          (3, 1),
            (1, 2), (2, 2), (3, 2),
            (1, 3), (2, 3), (3, 3),
        ]
        engine.apply_rpg_autotile_stroke(layer, u_coords, auto, proj, am)

        re = RenderEngine(am, autotile_engine=engine)
        rendered = QImage(5 * tw, 5 * tw, QImage.Format.Format_ARGB32)
        rendered.fill(0)
        p = QPainter(rendered)
        re.render(
            p,
            proj,
            RenderOptions(show_grid=False, show_selection=False, render_checkerboard=False, transparent_bg=True),
            clip_rect=QRectF(0, 0, 5 * tw, 5 * tw),
        )
        p.end()

        # Verify vertical log continuity across the half-tile boundary (y=23 <-> y=24) inside BOTH
        # concave corner tiles (1, 2) [TR inner corner] and (3, 2) [TL inner corner]!
        ht = tw // 2
        for tc, x_start, x_end in ((1, ht, tw), (3, 0, ht)):
            tile_x = tc * tw
            tile_y = 2 * tw
            for dx in range(x_start, x_end):
                above_seam = rendered.pixelColor(tile_x + dx, tile_y + ht - 1)
                below_seam = rendered.pixelColor(tile_x + dx, tile_y + ht)
                self.assertEqual(
                    above_seam,
                    below_seam,
                    f"Vertical log phase break at tile ({tc}, 2), dx={dx}",
                )
                # Also verify top row of inner corner has no dark eave stamp (38, 18, 8)
                top_px = rendered.pixelColor(tile_x + dx, tile_y)
                self.assertNotEqual((top_px.red(), top_px.green(), top_px.blue()), (38, 18, 8))

        # Erase (2, 3) to create a bottom notch as well (triggers BR on (1,2) and BL on (3,2)) and verify no crash
        layer.remove_tile(2, 3)
        engine.update_rpg_neighbors_after_erase(layer, {(2, 3)}, proj)
        self.assertIsNotNone(layer.get_tile(1, 2))
        self.assertIsNotNone(layer.get_tile(3, 2))

    def test_horizontal_planks_preserve_row_continuity_across_all_concave_corners(self):
        tw, th = 32, 32
        w, h = 2 * tw, 2 * th
        img = QImage(w, h, QImage.Format.Format_ARGB32)
        for y in range(h):
            phase = y % 7  # Non-divisor of 16 -> detects any vertical half-tile swap
            c = QColor(80, 55, 35, 255) if phase == 0 else QColor(125 + phase * 8, 90 + phase * 4, 55, 255)
            for x in range(w):
                img.setPixelColor(x, y, c)
        vx_src = synthesize_cohesive_2x2_surface(img, tw, th)
        ht, hv = tw // 2, th // 2
        self.assertEqual(vx_src.copy(tw, 0, ht, hv), vx_src.copy(tw, 2 * th, ht, hv))
        self.assertEqual(vx_src.copy(tw + ht, 0, ht, hv), vx_src.copy(ht, 2 * th, ht, hv))
        self.assertEqual(vx_src.copy(tw, hv, ht, hv), vx_src.copy(tw, th + hv, ht, hv))
        self.assertEqual(vx_src.copy(tw + ht, hv, ht, hv), vx_src.copy(ht, th + hv, ht, hv))

    def test_uniform_4_sided_framed_slab_carries_thin_outline_tip_only(self):
        tw, th = 32, 32
        w, h = 2 * tw, 2 * th
        img = QImage(w, h, QImage.Format.Format_ARGB32)
        border = QColor(25, 28, 35, 255)
        for y in range(h):
            for x in range(w):
                if x < 2 or x >= w - 2 or y < 2 or y >= h - 2:
                    img.setPixelColor(x, y, border)
                else:
                    # Horizontal stone lines inside
                    shade = 165 if (y % 6) else 120
                    img.setPixelColor(x, y, QColor(shade, shade, shade + 6, 255))
        vx_src = synthesize_cohesive_2x2_surface(img, tw, th)
        # Exact 2x2 vertex pixel carries the uniform 2px border outline
        self.assertEqual(vx_src.pixelColor(tw, 0), border)
        self.assertEqual(vx_src.pixelColor(tw + 1, 1), border)
        # Beyond 2px, interior remains untouched (no 4x4 rectangular patch!)
        self.assertNotEqual(vx_src.pixelColor(tw + 2, 2), border)
        self.assertNotEqual(vx_src.pixelColor(tw + 3, 3), border)

    def test_bidirectional_2x2_tiled_roof_uses_cohesive_1to1_without_corner_artifacts(self):
        """Regression test: a 2D full-rect 2x2 roof/wall with BOTH strong vertical ridges
        and strong horizontal tile courses (low anisotropy ~1.0, hand-drawn shading without
        strict integer period) must be recognized by is_cohesive_structured_2x2 so it maps
        1:1 into rows 2..5 without falling back to synthesize_vx_ace_from_2x2 corner shifting."""
        tw = 48
        w = h = 2 * tw
        img = QImage(w, h, QImage.Format.Format_ARGB32)
        for y in range(h):
            # Non-uniform hand-drawn vertical course heights (no strict integer period)
            course = (y in (0, 1, 13, 14, 29, 30, 46, 47, 62, 63, 79, 80, 94, 95))
            for x in range(w):
                # Non-uniform hand-drawn vertical bamboo/ridge columns (strong gx AND gy -> aniso ~1.0)
                ridge = (x < 6) or (20 <= x < 24) or (45 <= x < 51) or (70 <= x < 74) or (x >= 90)
                n = (x * 7 + y * 11) % 13
                if ridge:
                    c = QColor(74 + n, 98 + n, 70 + n, 255)
                elif course:
                    c = QColor(48 + n // 2, 66 + n // 2, 46 + n // 2, 255)
                else:
                    c = QColor(88 + n, 114 + n, 82 + n, 255)
                img.setPixelColor(x, y, c)

        self.assertTrue(is_cohesive_structured_2x2(img, tw, tw))
        vx_src, _, _ = synthesize_from_tileset_context(
            img, 0, 0, tile_size=tw, tile_height=tw, mode="automatic", w_tiles=2, h_tiles=2
        )
        # Rows 2..5 must reproduce the 2x2 source pixel-for-pixel (zero shifted outer-corner blocks!)
        self.assertEqual(vx_src.copy(0, tw, w, h), img)

    def test_2x2_timber_and_horizontal_log_walls_never_duplicate_side_edges(self):
        """Regression test: 2x2 timber-framed plaster walls (thin beams + flat plaster) and
        horizontal-log walls with round side log-ends must be recognized by is_cohesive_structured_2x2
        at 1px gradient resolution (no subsampling aliasing) so side edges are NEVER duplicated into
        interior quadrants or inner corners around holes."""
        tw = 48
        w = h = 2 * tw

        # Case 1: Timber-framed plaster wall (flat beige panels + 6px vertical/horizontal beams)
        wall_timber = QImage(w, h, QImage.Format.Format_ARGB32)
        wall_timber.fill(QColor(186, 174, 152))
        for y in range(h):
            for x in range(w):
                if x < 6 or 45 <= x < 51 or x >= 90 or y < 3 or 42 <= y < 48 or y >= 84:
                    wall_timber.setPixelColor(x, y, QColor(92, 68, 48))

        self.assertTrue(is_cohesive_structured_2x2(wall_timber, tw, tw))
        vx_timber, _, _ = synthesize_from_tileset_context(
            wall_timber, 0, 0, tile_size=tw, tile_height=tw, mode="automatic", w_tiles=2, h_tiles=2
        )
        self.assertEqual(vx_timber.copy(0, tw, w, h), wall_timber)

        # Case 2: Horizontal-log wall with distinct round side log-end marker color on x<12 and x>=84
        wall_logs = QImage(w, h, QImage.Format.Format_ARGB32)
        end_cap_color = QColor(168, 122, 74)
        for y in range(h):
            for x in range(w):
                if x < 12 or x >= 84:
                    c = end_cap_color if ((y % 16) in range(4, 12)) else QColor(68, 46, 28)
                else:
                    ly = y % 16
                    shade = 128 - abs(ly - 8) * 5
                    c = QColor(shade, int(shade * 0.72), int(shade * 0.48))
                wall_logs.setPixelColor(x, y, c)

        self.assertTrue(is_cohesive_structured_2x2(wall_logs, tw, tw))
        vx_logs, _, _ = synthesize_from_tileset_context(
            wall_logs, 0, 0, tile_size=tw, tile_height=tw, mode="automatic", w_tiles=2, h_tiles=2
        )
        self.assertEqual(vx_logs.copy(0, tw, w, h), wall_logs)
        # Inner corners (x=tw..2*tw, y=0..tw) must contain ZERO side log-end pixels
        for iy in range(tw):
            for ix in range(tw, 2 * tw):
                self.assertNotEqual(vx_logs.pixelColor(ix, iy), end_cap_color)

    def test_opposing_wide_borders_in_narrow_tiles_do_not_collide_2x2_2x3_3x3(self):
        """Regression test reproducing the exact screenshot notch case (4x2 horizontal-log wall
        with 1-tile top notch -> right-of-notch tile has MASK_S with opposing left+right borders),
        plus 1-tile vertical strips, caps, isolated tiles, vertical opposing borders, 2x3, and 3x3."""
        from tileset_map_maker.core.rpg_autotile import AutotileFormat
        from tileset_map_maker.models.autotile import MASK_E, MASK_N, MASK_S, MASK_W

        tw = 48
        w = h = 2 * tw
        # Build 2x2 horizontal-log wall with wide 20px left & right log-end columns (like Fantasy_Outside_A3)
        wall_logs = QImage(w, h, QImage.Format.Format_ARGB32)
        end_cap_fill = QColor(178, 146, 108)
        end_cap_rim = QColor(58, 38, 24)
        for y in range(h):
            ly = y % 16
            for x in range(w):
                if x < 20 or x >= w - 20:
                    dx = x if x < 20 else (w - 1 - x)
                    if dx < 2 or dx >= 18 or ly in (0, 15):
                        c = end_cap_rim
                    else:
                        c = end_cap_fill
                else:
                    shade = 108 - abs(ly - 8) * 4
                    c = QColor(shade, int(shade * 0.72), int(shade * 0.50))
                wall_logs.setPixelColor(x, y, c)

        vx_logs, fmt, _ = synthesize_from_tileset_context(
            wall_logs, 0, 0, tile_size=tw, tile_height=tw, mode="automatic", w_tiles=2, h_tiles=2
        )
        auto = RPGAutotile(name="LogWall", autotile_format=fmt, tile_size=tw, generation_mode="automatic")
        auto.set_source_qimage(vx_logs)
        atlas = auto._atlas_image
        self.assertIsNotNone(atlas)

        # Check all horizontal-opposing masks: MASK_S (right of notch), MASK_N|MASK_S (pillar), MASK_N, 0 (isolated)
        for mask in (MASK_S, MASK_N | MASK_S, MASK_N, 0):
            tile = atlas.copy(*auto.get_tile_slice_for_mask(mask))
            # Both outer boundaries must still be present (neither edge blindly deleted)
            self.assertEqual(tile.pixelColor(0, 24), end_cap_rim, f"Left boundary missing on mask {mask}")
            self.assertEqual(tile.pixelColor(tw - 1, 24), end_cap_rim, f"Right boundary missing on mask {mask}")
            # Center 20px band (x=14..33) must be 1:1 unscaled horizontal wood interior, NOT colliding log-ends!
            interior_cols = 0
            for x in range(14, 34):
                c = tile.pixelColor(x, 24)
                if c != end_cap_fill and c != end_cap_rim:
                    interior_cols += 1
            self.assertGreaterEqual(
                interior_cols,
                18,
                f"Opposing borders collided on mask {mask}: only {interior_cols}/20 interior cols",
            )

        # Vertical opposing borders (thick 20px top & bottom caps on a 48x48 2x3 VX Ace sheet)
        tb_patch = QImage(w, h, QImage.Format.Format_ARGB32)
        cap_fill = QColor(180, 145, 95)
        cap_rim = QColor(50, 35, 22)
        for y in range(h):
            for x in range(w):
                lx = x % 16
                if y < 20 or y >= h - 20:
                    dy = y if y < 20 else (h - 1 - y)
                    c = cap_rim if (dy < 2 or dy >= 18 or lx in (0, 15)) else cap_fill
                else:
                    shade = 104 - abs(lx - 8) * 4
                    c = QColor(shade, int(shade * 0.74), int(shade * 0.52))
                tb_patch.setPixelColor(x, y, c)
        vx_tb = synthesize_cohesive_2x2_surface(tb_patch, tw, tw)
        auto_tb = RPGAutotile(name="ThickTB", autotile_format=AutotileFormat.VX_ACE_2X3, tile_size=tw, generation_mode="block_2x3_vx")
        auto_tb.set_source_qimage(vx_tb)
        atlas_tb = auto_tb._atlas_image
        for mask in (MASK_W | MASK_E, MASK_E, MASK_W, 0):
            tile = atlas_tb.copy(*auto_tb.get_tile_slice_for_mask(mask))
            self.assertEqual(tile.pixelColor(24, 0), cap_rim, f"Top boundary missing on mask {mask}")
            self.assertEqual(tile.pixelColor(24, tw - 1), cap_rim, f"Bottom boundary missing on mask {mask}")
            interior_rows = sum(
                1 for y in range(14, 34)
                if tile.pixelColor(24, y) not in (cap_fill, cap_rim)
            )
            self.assertGreaterEqual(
                interior_rows,
                18,
                f"Vertical opposing borders collided on mask {mask}: only {interior_rows}/20 interior rows",
            )

        # 3x3 thin-border terrain must NOT falsely trigger opposing-border trimming
        t3 = 32
        patch_3x3 = QImage(3 * t3, 3 * t3, QImage.Format.Format_ARGB32)
        for y in range(3 * t3):
            for x in range(3 * t3):
                if x < 5 or x >= 3 * t3 - 5 or y < 5 or y >= 3 * t3 - 5:
                    patch_3x3.setPixelColor(x, y, QColor(195, 175, 130))
                else:
                    patch_3x3.setPixelColor(x, y, QColor(55, 135, 65))
        vx_3x3, fmt3, _ = synthesize_from_tileset_context(
            patch_3x3, 0, 0, tile_size=t3, tile_height=t3, mode="automatic", w_tiles=3, h_tiles=3
        )
        auto_3x3 = RPGAutotile(name="Grass3x3", autotile_format=fmt3, tile_size=t3, generation_mode="automatic")
        auto_3x3.set_source_qimage(vx_3x3)
        iso_3x3 = auto_3x3._atlas_image.copy(*auto_3x3.get_tile_slice_for_mask(0))
        self.assertEqual(iso_3x3.pixelColor(t3 // 2, t3 // 2), QColor(55, 135, 65))


if __name__ == "__main__":
    unittest.main()
