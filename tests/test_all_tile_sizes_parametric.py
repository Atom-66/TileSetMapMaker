import os
import shutil
import tempfile
import unittest
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QColor

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.rpg_autotile import (
    AutotileFormat,
    RPGAutotile,
    SUBTILES_VX_ACE,
    detect_autotile_format,
    extract_packed_tileset_image,
    mask_to_quadrant_states,
    synthesize_from_single_tile,
    synthesize_from_tileset_context,
)
from tileset_map_maker.models.brush_preset import can_rotate_selection_90
from tileset_map_maker.models.asset import AssetType, SelectedSubTile, TilesetConfig
from tileset_map_maker.models.autotile import MASK_NW


ALL_TEST_SIZES = [
    # Square sizes
    (8, 8), (16, 16), (24, 24), (32, 32), (40, 40),
    (48, 48), (64, 64), (96, 96), (128, 128), (256, 256),
    # Non-square rectangular sizes
    (16, 32), (32, 16), (32, 48), (48, 32), (32, 64),
    (64, 32), (48, 64), (64, 48), (64, 128), (128, 64),
    # Non-power-of-two / unaligned memory-stride stress sizes
    (18, 18), (20, 30),
]


def _quarter_color(hx: int, hy: int) -> QColor:
    """Deterministic unique RGBA color per (hx, hy) quarter, including semi-transparent alpha."""
    r = 30 + hx * 55
    g = 25 + hy * 36
    b = 40 + ((hx * 7 + hy * 13) % 180)
    a = 180 if (hx == 0 and hy == 2) else 255
    return QColor(r, g, b, a)


def _make_distinct_quarter_vx_sheet(tw: int, th: int) -> QImage:
    """Creates a 2*tw x 3*th VX sheet where each of the 24 (hw x hh) quarters has a unique color + 1px corner marker."""
    hw, hh = tw // 2, th // 2
    img = QImage(2 * tw, 3 * th, QImage.Format.Format_ARGB32)
    img.fill(QColor(0, 0, 0, 0))
    for hy in range(6):
        for hx in range(4):
            c = _quarter_color(hx, hy)
            x0, y0 = hx * hw, hy * hh
            for ly in range(hh):
                for lx in range(hw):
                    img.setPixelColor(x0 + lx, y0 + ly, c)
            # 1-pixel detail marker at top-left of each quarter
            img.setPixelColor(x0, y0, QColor(min(255, c.red() + 15), c.green(), c.blue(), c.alpha()))
    return img


class TestAllTileSizesParametric(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_vx_2x3_pixel_exact_assembly_all_22_sizes(self):
        """Pixel-exact verification of quarter slicing & atlas assembly across all 22 tile sizes."""
        check_masks = (0, 255, 255 & ~MASK_NW)
        for tw, th in ALL_TEST_SIZES:
            with self.subTest(tile_size=f"{tw}x{th}"):
                hw, hh = tw // 2, th // 2
                self.assertEqual(
                    detect_autotile_format(2 * tw, 3 * th, tw, th),
                    AutotileFormat.VX_ACE_2X3,
                )
                sheet = _make_distinct_quarter_vx_sheet(tw, th)
                cfg = TilesetConfig(tile_width=tw, tile_height=th)
                packed, r_tw, r_th = extract_packed_tileset_image(sheet, cfg)
                self.assertEqual((r_tw, r_th), (tw, th))
                self.assertEqual(packed.format(), QImage.Format.Format_ARGB32)

                src_img, fmt, _ = synthesize_from_tileset_context(
                    packed, 0, 0, tw, mode="block_2x3_vx", w_tiles=2, h_tiles=3, tile_height=th
                )
                self.assertEqual(fmt, AutotileFormat.VX_ACE_2X3)
                self.assertEqual((src_img.width(), src_img.height()), (2 * tw, 3 * th))

                at = RPGAutotile(
                    name=f"vx_{tw}x{th}",
                    autotile_format=fmt,
                    tile_size=tw,
                    tile_height=th,
                    generation_mode="block_2x3_vx",
                    source_w_tiles=2,
                    source_h_tiles=3,
                )
                at.set_source_qimage(src_img)
                raw_atlas = at._atlas_image
                self.assertEqual((raw_atlas.width(), raw_atlas.height()), (8 * tw, 6 * th))
                pm_atlas = at.get_atlas_pixmap().toImage().convertToFormat(QImage.Format.Format_ARGB32)
                self.assertEqual((pm_atlas.width(), pm_atlas.height()), (8 * tw, 6 * th))

                quad_offsets = [(0, 0), (hw, 0), (0, hh), (hw, hh)]
                for mask in check_masks:
                    sx, sy, sw, sh = at.get_tile_slice_for_mask(mask)
                    self.assertEqual((sw, sh), (tw, th))
                    states = mask_to_quadrant_states(mask)
                    for q_idx, (ox, oy) in enumerate(quad_offsets):
                        hx, hy = SUBTILES_VX_ACE[q_idx][states[q_idx]]
                        # Raw atlas must be bit-for-bit exact (0 error even on semi-transparent alpha=180)
                        exp_corner = sheet.pixelColor(hx * hw, hy * hh).getRgb()
                        self.assertEqual(raw_atlas.pixelColor(sx + ox, sy + oy).getRgb(), exp_corner)

                        exp_mid = sheet.pixelColor(hx * hw + hw // 2, hy * hh + hh // 2).getRgb()
                        self.assertEqual(raw_atlas.pixelColor(sx + ox + hw // 2, sy + oy + hh // 2).getRgb(), exp_mid)

                        # QPixmap upload round-trip must be exact for alpha=255 and within <=1 premul rounding for alpha<255
                        got_pm = pm_atlas.pixelColor(sx + ox, sy + oy).getRgb()
                        tol = 0 if exp_corner[3] == 255 else 1
                        for ch_i in range(4):
                            self.assertLessEqual(abs(got_pm[ch_i] - exp_corner[ch_i]), tol)

    def test_single_tile_synthesis_rectangular_and_square_sizes(self):
        """Single-tile synthesis supports arbitrary square & non-square sizes without distortion."""
        for tw, th in [(8, 8), (24, 24), (48, 48), (32, 48), (48, 32), (64, 128), (20, 30)]:
            with self.subTest(tile_size=f"{tw}x{th}"):
                tile = QImage(tw, th, QImage.Format.Format_ARGB32)
                tile.fill(QColor(80, 145, 75, 255))
                vx_src = synthesize_from_single_tile(tile, tw, edge_style="organic", tile_height=th)
                self.assertEqual((vx_src.width(), vx_src.height()), (2 * tw, 3 * th))

    def test_nonsquare_rotation_guard_and_dimension_cache_isolation(self):
        """90-degree rotation is blocked cleanly for non-square tiles; tile cache isolates config dimensions."""
        sel_rect = SelectedSubTile(
            asset_id="a1", col=0, row=0, sub_x=0, sub_y=0, sub_w=32, sub_h=48, tile_width=32, tile_height=48
        )
        ok, w, h = can_rotate_selection_90(sel_rect)
        self.assertFalse(ok)
        self.assertEqual((w, h), (32, 48))

        sel_sq = SelectedSubTile(
            asset_id="a1", col=0, row=0, sub_x=0, sub_y=0, sub_w=48, sub_h=48, tile_width=48, tile_height=48
        )
        self.assertTrue(can_rotate_selection_90(sel_sq)[0])

        # Verify AssetManager tile cache isolates 32x32 vs 48x48 and invalidates cleanly
        tmp = tempfile.mkdtemp(prefix="tsmm_cache_dim_")
        try:
            png = os.path.join(tmp, "grid.png")
            img = QImage(96, 96, QImage.Format.Format_ARGB32)
            img.fill(QColor(60, 120, 90, 255))
            img.save(png)
            am = AssetManager()
            asset, _, _ = am.import_single_file(png, force_asset_type=AssetType.TILESET)
            asset.tileset_config = TilesetConfig(tile_width=32, tile_height=32)
            p32 = am.get_tile_pixmap(asset.id, 0, 0, 32, 32)
            self.assertEqual((p32.width(), p32.height()), (32, 32))

            asset.tileset_config = TilesetConfig(tile_width=48, tile_height=48)
            am.invalidate_asset_caches(asset.id)
            p48 = am.get_tile_pixmap(asset.id, 0, 0, 48, 48)
            self.assertEqual((p48.width(), p48.height()), (48, 48))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
