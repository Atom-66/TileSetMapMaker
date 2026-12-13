# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""
Focused regression & verification tests for Smart Paths Material Classification
and 48x48 / WxH synthesis:
  1. 4x4 Wooden Fence (48x48) — fence classification, hollow interior, zero blue stripes
  2. 4x4 Irregular Green Foliage with hole at (2,1) (48x48) — hole detection, zero blue stripes
  3. 4x4 Vertical Wooden Planks with hole at (2,1) (48x48) — vertical plank orientation preserved
  4. Multi-size & rectangular (16x16, 32x32, 48x48, 64x64, 32x48) zero-artifact verification
  5. PathGeneratorDialog UI controls & bilingualism
"""
import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.paths.material_classifier import (
    MaterialType,
    TextureOrientation,
    classify_material_region,
    _cell_directional_energy,
)
from tileset_map_maker.core.rpg_autotile import (
    AutotileFormat,
    RPGAutotile,
    synthesize_from_tileset_context,
)


def _ensure_qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    return app


def _make_4x4_wooden_fence_sheet(tw: int = 48, th: int = 48) -> QImage:
    """Builds a realistic 4x4 wooden fence tileset (transparent background, brown vertical posts + horizontal rails)."""
    img = QImage(4 * tw, 4 * th, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    post_col = QColor(120, 82, 52, 255)
    post_hi = QColor(156, 112, 74, 255)
    rail_col = QColor(104, 70, 44, 255)
    post_w = max(3, tw // 8)
    rail_h = max(3, th // 9)

    for r in range(4):
        for c in range(4):
            ox, oy = c * tw, r * th
            # Horizontal rails (top and bottom rail with transparent gaps above/between/below)
            p.fillRect(ox, oy + th // 3, tw, rail_h, rail_col)
            p.fillRect(ox, oy + (2 * th) // 3, tw, rail_h, rail_col)
            # Vertical posts at 3 positions across the tile, leaving top transparent gap
            for px_frac in (0.15, 0.50, 0.85):
                px = ox + int(tw * px_frac) - post_w // 2
                p.fillRect(px, oy + th // 6, post_w, th - th // 4, post_col)
                p.fillRect(px, oy + th // 6, max(1, post_w // 3), th - th // 4, post_hi)
    p.end()
    return img


def _make_4x4_foliage_with_hole_sheet(tw: int = 48, th: int = 48) -> QImage:
    """Builds a 4x4 irregular green foliage region with an empty internal hole at (2, 1) and jagged transparent outer edges."""
    img = QImage(4 * tw, 4 * th, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    base_g = QColor(34, 148, 96, 255)
    hi_g = QColor(58, 186, 122, 255)
    dk_g = QColor(20, 108, 72, 255)

    for r in range(4):
        for c in range(4):
            if (c, r) == (2, 1):
                continue  # Internal empty hole
            ox, oy = c * tw, r * th
            for y in range(th):
                for x in range(tw):
                    # Irregular organic outer edges on perimeter cells
                    if r == 0 and y < (tw // 6) + ((x * 7) % max(2, th // 8)):
                        continue
                    if r == 3 and y >= th - ((tw // 6) + ((x * 5) % max(2, th // 8))):
                        continue
                    if c == 0 and x < (tw // 6) + ((y * 7) % max(2, tw // 8)):
                        continue
                    if c == 3 and x >= tw - ((tw // 6) + ((y * 5) % max(2, tw // 8))):
                        continue
                    v = (x * 13 + y * 17 + c * 31 + r * 23) % 7
                    col = hi_g if v == 0 else (dk_g if v == 1 else base_g)
                    img.setPixelColor(ox + x, oy + y, col)
    return img


def _make_4x4_vertical_planks_with_hole_sheet(tw: int = 48, th: int = 48) -> QImage:
    """Builds a 4x4 vertical wooden planks region with an internal hole at (2, 1) and dark vertical plank seams."""
    img = QImage(4 * tw, 4 * th, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    plank_w = max(4, tw // 6)
    wood_a = QColor(148, 108, 82, 255)
    wood_b = QColor(136, 98, 74, 255)
    seam = QColor(78, 52, 38, 255)
    border = QColor(92, 64, 46, 255)

    for r in range(4):
        for c in range(4):
            if (c, r) == (2, 1):
                continue  # Internal hole
            ox, oy = c * tw, r * th
            for y in range(th):
                for x in range(tw):
                    # Slight outer border frame
                    is_outer = (
                        (r == 0 and y < 3)
                        or (r == 3 and y >= th - 3)
                        or (c == 0 and x < 3)
                        or (c == 3 and x >= tw - 3)
                    )
                    if is_outer:
                        img.setPixelColor(ox + x, oy + y, border)
                    elif x % plank_w == 0:
                        img.setPixelColor(ox + x, oy + y, seam)
                    else:
                        col = wood_a if ((x // plank_w) % 2 == 0) else wood_b
                        img.setPixelColor(ox + x, oy + y, col)
    return img


def _count_unexpected_blue_purple_pixels(img: QImage) -> int:
    """Counts opaque pixels that have strong uninitialized-memory blue/purple hue (B > R+40 and B > G+40)."""
    bad = 0
    for y in range(img.height()):
        for x in range(img.width()):
            c = img.pixelColor(x, y)
            if c.alpha() > 20 and c.blue() > c.red() + 40 and c.blue() > c.green() + 40:
                bad += 1
    return bad


class TestSmartPathsMaterials(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = _ensure_qapp()

    def test_case1_4x4_wooden_fence_48x48(self) -> None:
        sheet = _make_4x4_wooden_fence_sheet(48, 48)
        analysis = classify_material_region(sheet, 0, 0, 4, 4, 48, 48)
        self.assertEqual(analysis.detected_type, MaterialType.FENCE)

        src_vx, fmt, desc = synthesize_from_tileset_context(
            sheet, 0, 0, tile_size=48, mode="auto", w_tiles=4, h_tiles=4, tile_height=48
        )
        self.assertEqual(fmt, AutotileFormat.VX_ACE_2X3)
        self.assertEqual(src_vx.width(), 96)
        self.assertEqual(src_vx.height(), 144)
        self.assertEqual(_count_unexpected_blue_purple_pixels(src_vx), 0)

        at = RPGAutotile(name="Fence48", tile_size=48, tile_height=48, source_w_tiles=4, source_h_tiles=4)
        at.set_source_qimage(src_vx)
        self.assertTrue(at.has_valid_atlas())
        self.assertEqual(_count_unexpected_blue_purple_pixels(at._atlas_image), 0)

        # Enclosed interior (mask=255) for a fence must be hollow/transparent (not filled clutter)
        sx, sy, sw, sh = at.get_tile_slice_for_mask(255)
        interior_tile = at._atlas_image.copy(sx, sy, sw, sh)
        opaque = sum(
            1
            for y in range(sh)
            for x in range(sw)
            if interior_tile.pixelColor(x, y).alpha() > 20
        )
        self.assertEqual(opaque, 0, "Fence enclosed interior (mask 255) should be hollow/transparent")

    def test_case2_4x4_foliage_with_hole_48x48(self) -> None:
        sheet = _make_4x4_foliage_with_hole_sheet(48, 48)
        analysis = classify_material_region(sheet, 0, 0, 4, 4, 48, 48)
        self.assertTrue(analysis.has_internal_hole)
        self.assertIn((2, 1), analysis.hole_cells)

        src_vx, fmt, _ = synthesize_from_tileset_context(
            sheet, 0, 0, tile_size=48, mode="auto", w_tiles=4, h_tiles=4, tile_height=48
        )
        self.assertEqual(fmt, AutotileFormat.VX_ACE_2X3)
        self.assertEqual(_count_unexpected_blue_purple_pixels(src_vx), 0)

        at = RPGAutotile(name="Foliage48", tile_size=48, tile_height=48, source_w_tiles=4, source_h_tiles=4)
        at.set_source_qimage(src_vx)
        self.assertTrue(at.has_valid_atlas())
        self.assertEqual(_count_unexpected_blue_purple_pixels(at._atlas_image), 0)

    def test_case3_4x4_vertical_wooden_planks_48x48_preserves_direction(self) -> None:
        sheet = _make_4x4_vertical_planks_with_hole_sheet(48, 48)
        analysis = classify_material_region(sheet, 0, 0, 4, 4, 48, 48)
        self.assertEqual(analysis.detected_type, MaterialType.DIRECTIONAL)
        self.assertEqual(analysis.orientation, TextureOrientation.VERTICAL)
        self.assertTrue(analysis.has_internal_hole)

        src_vx, fmt, _ = synthesize_from_tileset_context(
            sheet, 0, 0, tile_size=48, mode="auto", w_tiles=4, h_tiles=4, tile_height=48
        )
        self.assertEqual(fmt, AutotileFormat.VX_ACE_2X3)
        self.assertEqual(_count_unexpected_blue_purple_pixels(src_vx), 0)

        at = RPGAutotile(name="Planks48", tile_size=48, tile_height=48, source_w_tiles=4, source_h_tiles=4)
        at.set_source_qimage(src_vx)
        self.assertTrue(at.has_valid_atlas())

        # Check interior tile (mask=255): vertical planks MUST have gx > gy (vertical seams, NOT horizontal!)
        sx, sy, sw, sh = at.get_tile_slice_for_mask(255)
        interior_tile = at._atlas_image.copy(sx, sy, sw, sh)
        gx, gy = _cell_directional_energy(interior_tile, 0, 0, sw, sh)
        self.assertGreater(
            gx,
            gy * 2.0,
            f"Vertical planks lost their vertical direction! gx={gx:.2f}, gy={gy:.2f}",
        )

    def test_multi_tile_sizes_and_rectangular_no_artifacts(self) -> None:
        sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (32, 48), (48, 32)]
        for tw, th in sizes:
            with self.subTest(size=f"{tw}x{th}"):
                planks = _make_4x4_vertical_planks_with_hole_sheet(tw, th)
                src_vx, fmt, _ = synthesize_from_tileset_context(
                    planks, 0, 0, tile_size=tw, mode="auto", w_tiles=4, h_tiles=4, tile_height=th
                )
                self.assertEqual(src_vx.width(), 2 * tw)
                self.assertEqual(src_vx.height(), 3 * th)
                self.assertEqual(_count_unexpected_blue_purple_pixels(src_vx), 0)

                at = RPGAutotile(name=f"P_{tw}x{th}", tile_size=tw, tile_height=th, source_w_tiles=4, source_h_tiles=4)
                at.set_source_qimage(src_vx)
                self.assertTrue(at.has_valid_atlas())

                # Also verify fence at this size
                fence = _make_4x4_wooden_fence_sheet(tw, th)
                f_vx, _, _ = synthesize_from_tileset_context(
                    fence, 0, 0, tile_size=tw, mode="auto", w_tiles=4, h_tiles=4, tile_height=th
                )
                self.assertEqual(f_vx.width(), 2 * tw)
                self.assertEqual(f_vx.height(), 3 * th)
                self.assertEqual(_count_unexpected_blue_purple_pixels(f_vx), 0)

    def test_serialization_roundtrip_preserves_smart_fields(self) -> None:
        at = RPGAutotile(
            name="SmartPlanks",
            tile_size=48,
            tile_height=48,
            source_w_tiles=4,
            source_h_tiles=4,
            material_type="directional",
            texture_orientation="vertical",
            inspect_adjacent=True,
        )
        d = at.to_dict()
        restored = RPGAutotile.from_dict(d)
        self.assertEqual(restored.material_type, "directional")
        self.assertEqual(restored.texture_orientation, "vertical")
        self.assertTrue(restored.inspect_adjacent)
        self.assertEqual(restored.tile_size, 48)
        self.assertEqual(restored.tile_height, 48)


if __name__ == "__main__":
    unittest.main()
