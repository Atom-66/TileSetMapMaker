import unittest
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QColor, QPainter

from tileset_map_maker.core.localization import TRANSLATIONS
from tileset_map_maker.core.rpg_autotile import (
    AutotileFormat,
    QUAD_CENTER,
    QUAD_EDGE_H,
    QUAD_EDGE_V,
    QUAD_INNER_CORNER,
    QUAD_OUTER_CORNER,
    RPGAutotile,
    SUBTILES_VX_ACE,
    synthesize_from_tileset_context,
)
from tileset_map_maker.core.autotile_engine import AutoTileEngine
from tileset_map_maker.models.project import Project


def _make_vx_2x3_sheet(
    ts: int = 32,
    interior: QColor = QColor(18, 18, 20, 255),
    rim: QColor = QColor(140, 117, 100, 255),
    bevel: QColor = QColor(210, 196, 172, 255),
    top_thick: int = 10,
    bottom_thick: int = 18,
    left_thick: int = 10,
    right_thick: int = 10,
) -> QImage:
    """Builds a 2x3 RPG Maker VX autotile patch with configurable rim thicknesses."""
    img = QImage(2 * ts, 3 * ts, QImage.Format.Format_ARGB32)
    img.fill(interior)
    for ly in range(2 * ts):
        for lx in range(2 * ts):
            y = ts + ly
            in_top = ly < top_thick
            in_bot = (2 * ts - 1 - ly) < bottom_thick
            in_left = lx < left_thick
            in_right = (2 * ts - 1 - lx) < right_thick
            if in_top or in_bot or in_left or in_right:
                # Innermost 2px of any rim uses bright bevel
                near_inner = (
                    (in_top and ly >= top_thick - 2)
                    or (in_bot and (2 * ts - 1 - ly) >= bottom_thick - 2)
                    or (in_left and lx >= left_thick - 2)
                    or (in_right and (2 * ts - 1 - lx) >= right_thick - 2)
                )
                img.setPixelColor(lx, y, bevel if near_inner else rim)
    return img


class TestVX2x3BleedRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_stone_pit_bottom_rim_bleed_eliminated_in_interior(self):
        """Thick south rim (18px on 32px tiles) must not produce bright seams in center tiles."""
        sheet = QImage(14 * 32, 4 * 32, QImage.Format.Format_ARGB32)
        sheet.fill(QColor(0, 0, 0, 0))
        pit = _make_vx_2x3_sheet(32, bottom_thick=18)
        p = QPainter(sheet)
        p.drawImage(12 * 32, 0, pit)
        p.end()

        src_img, fmt, _ = synthesize_from_tileset_context(
            sheet, 12, 0, 32, mode="block_2x3_vx", w_tiles=2, h_tiles=3
        )
        self.assertEqual(fmt, AutotileFormat.VX_ACE_2X3)

        at = RPGAutotile(name="StonePit", autotile_format=fmt, tile_size=32)
        at.set_source_qimage(src_img)
        sx, sy, sw, sh = at.get_tile_slice_for_mask(255)
        atlas_img = at.get_atlas_pixmap().toImage()

        # Every pixel of the full interior tile (mask 255) must be clean dark interior
        for ly in range(sh):
            for lx in range(sw):
                c = atlas_img.pixelColor(sx + lx, sy + ly)
                luma = (c.red() + c.green() + c.blue()) / 3.0
                self.assertLess(
                    luma, 40.0,
                    f"Unexpected bright rim artifact at interior ({lx},{ly}): rgb=({c.red()},{c.green()},{c.blue()})"
                )

    def test_transparent_interior_rim_bleed_preserves_alpha(self):
        """Thick opaque rim around a transparent interior must leave mask-255 interior 100% transparent."""
        patch = _make_vx_2x3_sheet(
            32,
            interior=QColor(0, 0, 0, 0),
            rim=QColor(160, 140, 110, 255),
            bevel=QColor(210, 195, 165, 255),
            bottom_thick=18,
            top_thick=18,
        )
        src_img, fmt, _ = synthesize_from_tileset_context(
            patch, 0, 0, 32, mode="block_2x3_vx", w_tiles=2, h_tiles=3
        )
        at = RPGAutotile(name="TransPit", autotile_format=fmt, tile_size=32)
        at.set_source_qimage(src_img)
        sx, sy, sw, sh = at.get_tile_slice_for_mask(255)
        atlas_img = at.get_atlas_pixmap().toImage()

        for ly in range(sh):
            for lx in range(sw):
                self.assertEqual(atlas_img.pixelColor(sx + lx, sy + ly).alpha(), 0)

    def test_clean_thin_rimmed_vx_2x3_is_untouched(self):
        """Standard VX 2x3 tileset with rim <= 16px must not be modified at all."""
        clean = _make_vx_2x3_sheet(
            32,
            interior=QColor(35, 115, 165, 255),
            rim=QColor(180, 210, 220, 255),
            bevel=QColor(210, 230, 240, 255),
            top_thick=8,
            bottom_thick=10,
            left_thick=8,
            right_thick=8,
        )
        sanitized, _, _ = synthesize_from_tileset_context(clean, 0, 0, 32, w_tiles=2, h_tiles=3)
        self.assertEqual(sanitized.size(), clean.size())
        for y in range(clean.height()):
            for x in range(clean.width()):
                self.assertEqual(sanitized.pixel(x, y), clean.pixel(x, y))

    def test_map_painting_engine_with_sanitized_vx_2x3(self):
        """Painting a 4x4 filled area onto a real Project layer produces clean interior masks."""
        patch = _make_vx_2x3_sheet(32, bottom_thick=18)
        src_img, fmt, _ = synthesize_from_tileset_context(
            patch, 0, 0, 32, mode="block_2x3_vx", w_tiles=2, h_tiles=3
        )
        at = RPGAutotile(name="PitMap", terrain_type="Pit", autotile_format=fmt, tile_size=32)
        at.set_source_qimage(src_img)

        project = Project(name="Test", tile_size=32, map_width=10, map_height=10)
        layer = project.get_active_layer()
        engine = AutoTileEngine()
        engine.register_rpg_autotile(at)

        coords = [(x, y) for y in range(2, 6) for x in range(2, 6)]
        engine.apply_rpg_autotile_stroke(layer, coords, at, project)

        center_tile = layer.get_tile(3, 3)
        self.assertIsNotNone(center_tile)
        self.assertEqual(center_tile.terrain_type, "Pit")
        atlas_img = at.get_atlas_pixmap().toImage()
        for ly in range(32):
            for lx in range(32):
                c = atlas_img.pixelColor(center_tile.source_x + lx, center_tile.source_y + ly)
                self.assertLess((c.red() + c.green() + c.blue()) / 3.0, 40.0)

    def test_official_vx_ace_subtile_table_continuity(self):
        """SUBTILES_VX_ACE must match all 256 8-neighbor masks of official RPG Maker VX/MV/MZ FLOOR_AUTOTILE_TABLE."""
        from tileset_map_maker.core.rpg_autotile import mask_to_quadrant_states
        from tileset_map_maker.models.autotile import (
            MASK_N, MASK_NE, MASK_E, MASK_SE, MASK_S, MASK_SW, MASK_W, MASK_NW,
        )

        expected = {
            0: {QUAD_OUTER_CORNER: (0, 2), QUAD_EDGE_H: (2, 2), QUAD_EDGE_V: (0, 4), QUAD_INNER_CORNER: (2, 0), QUAD_CENTER: (2, 4)},
            1: {QUAD_OUTER_CORNER: (3, 2), QUAD_EDGE_H: (1, 2), QUAD_EDGE_V: (3, 4), QUAD_INNER_CORNER: (3, 0), QUAD_CENTER: (1, 4)},
            2: {QUAD_OUTER_CORNER: (0, 5), QUAD_EDGE_H: (2, 5), QUAD_EDGE_V: (0, 3), QUAD_INNER_CORNER: (2, 1), QUAD_CENTER: (2, 3)},
            3: {QUAD_OUTER_CORNER: (3, 5), QUAD_EDGE_H: (1, 5), QUAD_EDGE_V: (3, 3), QUAD_INNER_CORNER: (3, 1), QUAD_CENTER: (1, 3)},
        }
        self.assertEqual(SUBTILES_VX_ACE, expected)

        for mask in range(256):
            n, e, s, w = bool(mask & MASK_N), bool(mask & MASK_E), bool(mask & MASK_S), bool(mask & MASK_W)
            nw, ne, sw, se = bool(mask & MASK_NW), bool(mask & MASK_NE), bool(mask & MASK_SW), bool(mask & MASK_SE)
            ref = (
                (0, 2) if (not w and not n) else ((2, 2) if (w and not n) else ((0, 4) if (not w and n) else ((2, 0) if not nw else (2, 4)))),
                (3, 2) if (not e and not n) else ((1, 2) if (e and not n) else ((3, 4) if (not e and n) else ((3, 0) if not ne else (1, 4)))),
                (0, 5) if (not w and not s) else ((2, 5) if (w and not s) else ((0, 3) if (not w and s) else ((2, 1) if not sw else (2, 3)))),
                (3, 5) if (not e and not s) else ((1, 5) if (e and not s) else ((3, 3) if (not e and s) else ((3, 1) if not se else (1, 3)))),
            )
            st = mask_to_quadrant_states(mask)
            ours = tuple(SUBTILES_VX_ACE[q][st[q]] for q in range(4))
            self.assertEqual(ours, ref, f"Mismatch at 8-neighbor mask={mask}")

    def test_asset_manager_evicts_autotile_region_cache_on_reregister(self):
        """Re-registering a regenerated autotile must evict stale tile region & thumbnail caches."""
        from tileset_map_maker.core.asset_manager import AssetManager

        am = AssetManager()
        patch = _make_vx_2x3_sheet(32, bottom_thick=10)
        at = RPGAutotile(name="CacheTest", autotile_format=AutotileFormat.VX_ACE_2X3, tile_size=32)
        at.set_source_qimage(patch)
        am.register_rpg_autotile(at)

        # Populate tile region cache
        _ = am.get_tile_pixmap(at.id, 0, 0, 32, 32)
        self.assertTrue(any(k[0] == at.id for k in am._tile_region_cache))

        # Re-registering must evict all cached slices for this autotile
        am.register_rpg_autotile(at)
        self.assertFalse(any(k[0] == at.id for k in am._tile_region_cache))

    def test_selected_region_label_dimensions_en_and_pl(self):
        """Selected area label formats pixel width x height (64x96 px), never 384x0 px."""
        for lang, expected_sub in [
            ("en", "[column: 12, row: 0] 2×3 (64×96 px)"),
            ("pl", "[kolumna: 12, wiersz: 0] 2×3 (64×96 px)"),
        ]:
            text = TRANSLATIONS[lang]["path_gen.selected_region"].format(
                col=12, row=0, w=2, h=3, px=2 * 32, py=3 * 32
            )
            self.assertIn(expected_sub, text)


if __name__ == "__main__":
    unittest.main()
