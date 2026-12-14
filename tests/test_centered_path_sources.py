from pathlib import Path
import unittest

from PyQt6.QtGui import QColor, QImage

from PyQt6.QtWidgets import QApplication
from tileset_map_maker.core.rpg_autotile import (
    RPGAutotile, synthesize_from_tileset_context, synthesize_vx_ace_from_2x2,
)
from tileset_map_maker.models.autotile import MASK_S, MASK_E, MASK_N, MASK_W


class CenteredPathSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def rendered_tile(self, source, mask):
        autotile = RPGAutotile(tile_size=32)
        autotile.set_source_qimage(source)
        autotile.get_atlas_pixmap()
        return autotile._atlas_image.copy(*autotile.get_tile_slice_for_mask(mask))

    @staticmethod
    def detailed_blocks(image):
        blocks = set()
        for y in range(image.height() - 3):
            for x in range(image.width() - 3):
                block = tuple(image.pixel(x + dx, y + dy) for dy in range(4) for dx in range(4))
                if len(set(block)) >= 5:
                    blocks.add(block)
        return blocks

    def test_summer_grass_openings_connect_across_the_whole_arm(self):
        path = Path(__file__).resolve().parents[1] / "sample_assets/terrain_summer.png"
        sheet = QImage(str(path))
        for row in (6, 8):
            with self.subTest(row=row):
                source, _, _ = synthesize_from_tileset_context(
                    sheet, 0, row, 32, w_tiles=2, h_tiles=2
                )
                for x in range(16, 48):
                    self.assertLess(source.pixelColor(x, 47).alpha(), 20)
                    self.assertGreater(source.pixelColor(x, 32).alpha(), 180)

    def test_compact_source_retains_its_motif_and_width_in_the_island(self):
        patch = QImage(64, 64, QImage.Format.Format_ARGB32)
        patch.fill(QColor("ivory"))
        for y in range(64):
            for x in range(64):
                radius = ((x - 31.5) ** 2 + (y - 31.5) ** 2) ** 0.5
                if radius < 13:
                    patch.setPixelColor(x, y, QColor("navy") if radius < 9 else QColor("brown"))
        source, _, _ = synthesize_from_tileset_context(patch, 0, 0, 32, w_tiles=2, h_tiles=2)
        island = self.rendered_tile(source, 0)
        self.assertEqual(island.pixelColor(15, 15), QColor("navy"))
        for points in (
            [(15, y) for y in range(16)],
            [(15, y) for y in range(16, 32)],
            [(x, 15) for x in range(16)],
            [(x, 15) for x in range(16, 32)],
        ):
            self.assertTrue(any(island.pixelColor(x, y) == QColor("brown") for x, y in points))
        for x, y in ((0, 0), (31, 0), (0, 31), (31, 31)):
            self.assertEqual(island.pixelColor(x, y), QColor("ivory"))
        wider, _, _ = synthesize_from_tileset_context(
            patch, 0, 0, 32, w_tiles=2, h_tiles=2, rim_balance=0.65
        )
        wider_island = self.rendered_tile(wider, 0)
        default_island = self.rendered_tile(source, 0)
        self.assertGreater(
            sum(wider_island.pixelColor(x, 16) != QColor("ivory") for x in range(32)),
            sum(default_island.pixelColor(x, 16) != QColor("ivory") for x in range(32)),
        )

    def test_ring_with_matching_interior_and_surround_keeps_both_path_edges(self):
        for background, rim in ((QColor(224, 242, 243), QColor(35, 101, 140)),
                                (QColor(55, 55, 55), QColor(190, 185, 175))):
            with self.subTest(background=background.name()):
                patch = QImage(64, 64, QImage.Format.Format_ARGB32)
                patch.fill(background)
                for y in range(64):
                    for x in range(64):
                        radius = ((x - 31.5) ** 2 + (y - 31.5) ** 2) ** 0.5
                        if 11 <= radius < 15:
                            patch.setPixelColor(x, y, rim)

                for balance in (0.18, 0.4, 0.65):
                    with self.subTest(balance=balance):
                        source, _, _ = synthesize_from_tileset_context(
                            patch, 0, 0, 32, w_tiles=2, h_tiles=2, rim_balance=balance
                        )
                        horizontal = self.rendered_tile(source, MASK_E | MASK_W)
                        vertical = self.rendered_tile(source, MASK_N | MASK_S)
                        for tile, horizontal_axis in ((horizontal, True), (vertical, False)):
                            for along in (0, 8, 16, 24, 31):
                                profile = [tile.pixelColor(along, across) if horizontal_axis
                                           else tile.pixelColor(across, along)
                                           for across in range(32)]
                                self.assertTrue(any(c == rim for c in profile[:14]))
                                self.assertTrue(any(c == rim for c in profile[18:]))
                                self.assertTrue(all(c == background for c in profile[14:18]))
                        for north, east in ((True, True), (True, False),
                                            (False, True), (False, False)):
                            bend = self.rendered_tile(source, (MASK_N if north else MASK_S)
                                                      | (MASK_E if east else MASK_W))
                            for i in range(32):
                                self.assertEqual(bend.pixel(i, 0 if north else 31),
                                                 vertical.pixel(i, 31 if north else 0))
                                self.assertEqual(bend.pixel(31 if east else 0, i),
                                                 horizontal.pixel(0 if east else 31, i))
                        for mask in (MASK_E, MASK_W, MASK_N, MASK_S):
                            cap = self.rendered_tile(source, mask)
                            for i in range(32):
                                if mask == MASK_E:
                                    self.assertEqual(cap.pixel(31, i), horizontal.pixel(0, i))
                                elif mask == MASK_W:
                                    self.assertEqual(cap.pixel(0, i), horizontal.pixel(31, i))
                                elif mask == MASK_S:
                                    self.assertEqual(cap.pixel(i, 31), vertical.pixel(i, 0))
                                else:
                                    self.assertEqual(cap.pixel(i, 0), vertical.pixel(i, 31))

    def test_matching_background_with_straight_stripes_is_not_a_closed_outline(self):
        from tileset_map_maker.core.rpg_autotile import _outlined_2x2_bounds

        patch = QImage(64, 64, QImage.Format.Format_ARGB32)
        patch.fill(QColor("ivory"))
        for y in range(64):
            for x in range(64):
                if 19 <= x <= 21 or 43 <= x <= 45 or 19 <= y <= 21 or 43 <= y <= 45:
                    patch.setPixelColor(x, y, QColor("navy"))
        self.assertIsNone(_outlined_2x2_bounds(patch, 32))
        patch.fill(QColor("ivory"))
        for y in range(64):
            for x in range(64):
                if ((19 <= x <= 21 or 43 <= x <= 45) and 27 <= y <= 37
                        or (19 <= y <= 21 or 43 <= y <= 45) and 27 <= x <= 37):
                    patch.setPixelColor(x, y, QColor("navy"))
        self.assertIsNone(_outlined_2x2_bounds(patch, 32))

    def test_textured_matching_background_ring_preserves_detail_and_width_control(self):
        patch = QImage(64, 64, QImage.Format.Format_ARGB32)
        patch.fill(QColor(224, 242, 243))
        for y in range(64):
            for x in range(64):
                radius = ((x - 31.5) ** 2 + (y - 31.5) ** 2) ** 0.5
                if 11 <= radius < 16:
                    patch.setPixelColor(
                        x, y, QColor(25 + (x * 13 + y * 7) % 45,
                                     75 + (x * 3 + y * 17) % 40,
                                     120 + (x * 11 + y * 3) % 45)
                    )
        original = self.detailed_blocks(patch)
        widths = []
        for balance in (0.28, 0.4, 0.52):
            source, _, _ = synthesize_from_tileset_context(
                patch, 0, 0, 32, w_tiles=2, h_tiles=2, rim_balance=balance
            )
            for mask in (MASK_E | MASK_W, MASK_N | MASK_S):
                with self.subTest(balance=balance, mask=mask):
                    tile = self.rendered_tile(source, mask)
                    self.assertGreaterEqual(len(original & self.detailed_blocks(tile)), 10)
            tile = self.rendered_tile(source, MASK_E | MASK_W)
            rim = [y for y in range(32) if tile.pixelColor(16, y).red() < 100]
            widths.append(min(y for y in rim if y > 16) - max(y for y in rim if y < 16) - 1)
        self.assertLess(widths[0], widths[1])
        self.assertLess(widths[1], widths[2])

    def test_empty_3x3_center_preserves_detailed_snow_outline(self):
        patch = QImage(96, 96, QImage.Format.Format_ARGB32)
        patch.fill(QColor(224, 242, 243))
        for y in range(96):
            for x in range(96):
                radius = ((x - 47.5) ** 2 + (y - 47.5) ** 2) ** 0.5
                if 28 <= radius < 34 + (x * 7 + y * 11) % 4:
                    patch.setPixelColor(
                        x, y, QColor(35 + (x * 13 + y * 7) % 50,
                                     85 + (x * 3 + y * 17) % 50,
                                     140 + (x * 11 + y * 3) % 50)
                    )
                if 32 <= x < 64 and 32 <= y < 64:
                    patch.setPixelColor(x, y, QColor(0, 0, 0, 0))
        for size in (32, 64):
            with self.subTest(size=size):
                image = patch.scaled(3 * size, 3 * size)
                original = self.detailed_blocks(image)
                source, _, _ = synthesize_from_tileset_context(
                    image, 0, 0, size, w_tiles=3, h_tiles=3
                )
                autotile = RPGAutotile(tile_size=size)
                autotile.set_source_qimage(source)
                autotile.get_atlas_pixmap()

                def tile(mask):
                    return autotile._atlas_image.copy(*autotile.get_tile_slice_for_mask(mask))

                for mask in (MASK_E | MASK_W, MASK_N | MASK_S):
                    rendered = tile(mask)
                    self.assertGreaterEqual(len(original & self.detailed_blocks(rendered)), 10)
                    for y in range(3 * size // 8, 5 * size // 8):
                        for x in range(3 * size // 8, 5 * size // 8):
                            self.assertGreater(rendered.pixelColor(x, y).alpha(), 180)
                horizontal = tile(MASK_E | MASK_W)
                vertical = tile(MASK_N | MASK_S)
                for north, east in ((True, True), (True, False),
                                    (False, True), (False, False)):
                    bend = tile((MASK_N if north else MASK_S) | (MASK_E if east else MASK_W))
                    for i in range(1, size - 1):
                        self.assertEqual(bend.pixel(i, 0 if north else size - 1),
                                         vertical.pixel(i, size - 1 if north else 0))
                        self.assertEqual(bend.pixel(size - 1 if east else 0, i),
                                         horizontal.pixel(0 if east else size - 1, i))

    def test_multilayer_compact_ring_keeps_outer_terrain_and_rock_rim(self):
        patch = QImage(64, 64, QImage.Format.Format_ARGB32)
        outer = QColor(79, 137, 157)
        rock = QColor(107, 60, 46)
        interior = QColor(189, 230, 229)
        patch.fill(outer)
        for y in range(64):
            for x in range(64):
                radius = ((x - 31.5) ** 2 + (y - 31.5) ** 2) ** 0.5
                if radius < 17:
                    patch.setPixelColor(x, y, rock)
                if radius < 7:
                    patch.setPixelColor(x, y, interior)
        widths = []
        for balance in (0.28, 0.4, 0.52):
            source, _, _ = synthesize_from_tileset_context(
                patch, 0, 0, 32, w_tiles=2, h_tiles=2, rim_balance=balance
            )
            for mask in (MASK_E | MASK_W, MASK_N | MASK_S):
                with self.subTest(balance=balance, mask=mask):
                    tile = self.rendered_tile(source, mask)
                    profile = [tile.pixelColor(16, i) if mask == MASK_E | MASK_W
                               else tile.pixelColor(i, 16) for i in range(32)]
                    self.assertIn(outer, profile[:5])
                    self.assertIn(rock, profile[5:16])
                    self.assertEqual(profile[16], interior)
                    self.assertIn(rock, profile[17:27])
                    self.assertIn(outer, profile[27:])
                    if mask == MASK_E | MASK_W:
                        widths.append(profile.count(interior))
            horizontal = self.rendered_tile(source, MASK_E | MASK_W)
            vertical = self.rendered_tile(source, MASK_N | MASK_S)
            for north, east in ((True, True), (True, False), (False, True), (False, False)):
                bend = self.rendered_tile(source, (MASK_N if north else MASK_S)
                                          | (MASK_E if east else MASK_W))
                for i in range(1, 31):
                    self.assertEqual(bend.pixel(i, 0 if north else 31),
                                     vertical.pixel(i, 31 if north else 0))
                    self.assertEqual(bend.pixel(31 if east else 0, i),
                                     horizontal.pixel(0 if east else 31, i))
        self.assertLess(widths[0], widths[1])
        self.assertLess(widths[1], widths[2])

    def test_detailed_grass_surface_width_setting(self):
        sheet = QImage(str(Path(__file__).resolve().parents[1] / "sample_assets/terrain_summer.png"))
        for row in (13, 18):
            with self.subTest(row=row):
                widths = []
                for balance in (0.28, 0.40, 0.52):
                    source, _, _ = synthesize_from_tileset_context(
                        sheet, 0, row, 32, w_tiles=2, h_tiles=2, rim_balance=balance
                    )
                    tile = self.rendered_tile(source, MASK_E | MASK_W)
                    colors = [tile.pixelColor(16, y) for y in range(32)]
                    widths.append(sum(c.green() > c.red() + 15 and c.green() > c.blue() + 15
                                      for c in colors))
                self.assertLess(widths[0], widths[1])
                self.assertLess(widths[1], widths[2])

    def test_high_contrast_ring_keeps_its_bands_without_striping(self):
        patch = QImage(96, 96, QImage.Format.Format_ARGB32)
        patch.fill(QColor("ivory"))
        water_edge = QColor(29, 96, 123)
        water_center = QColor(23, 58, 85)
        for y in range(96):
            for x in range(96):
                radius = ((x - 47.5) ** 2 + (y - 47.5) ** 2) ** 0.5
                if radius < 40:
                    patch.setPixelColor(x, y, water_edge)
                if radius < 22:
                    patch.setPixelColor(x, y, water_center)
                if 32 <= x < 64 and 32 <= y < 64:
                    patch.setPixelColor(x, y, QColor(0, 0, 0, 0))
        source, _, _ = synthesize_from_tileset_context(patch, 0, 0, 32, w_tiles=3, h_tiles=3)
        island = self.rendered_tile(source, 0)
        self.assertEqual(island.pixelColor(15, 15), water_center)
        self.assertEqual(island.pixelColor(15, 5), water_edge)
        self.assertEqual(island.pixelColor(15, 1), QColor("ivory"))
        for mask in (MASK_E | MASK_W, MASK_N | MASK_S, 255):
            self.assertEqual(self.rendered_tile(source, mask).pixelColor(15, 15), water_center)

    def test_empty_ring_center_is_reconstructed_in_paths_and_crossroads(self):
        patch = QImage(96, 96, QImage.Format.Format_ARGB32)
        patch.fill(QColor("ivory"))
        for y in range(96):
            for x in range(96):
                radius = max(abs(x - 47.5), abs(y - 47.5))
                if radius < 30:
                    patch.setPixelColor(x, y, QColor("brown"))
                if radius < 22:
                    patch.setPixelColor(x, y, QColor("ivory"))
                if radius < 16:
                    patch.setPixelColor(x, y, QColor(0, 0, 0, 0))
        source, _, _ = synthesize_from_tileset_context(patch, 0, 0, 32, w_tiles=3, h_tiles=3)
        for mask in (MASK_E | MASK_W, MASK_N | MASK_S, MASK_N | MASK_E | MASK_S | MASK_W, 255):
            with self.subTest(mask=mask):
                tile = self.rendered_tile(source, mask)
                self.assertEqual(tile.pixelColor(15, 15), QColor("ivory"))
        self.assertGreater(self.rendered_tile(source, MASK_E | MASK_W).pixelColor(16, 5).alpha(), 0)

    def test_summer_grass_end_caps_are_centered(self):
        sheet = QImage(str(Path(__file__).resolve().parents[1] / "sample_assets/terrain_summer.png"))
        source, _, _ = synthesize_from_tileset_context(sheet, 0, 0, 32, w_tiles=3, h_tiles=3)
        for mask, x in ((MASK_E, 8), (MASK_W, 23)):
            with self.subTest(mask=mask):
                tile = self.rendered_tile(source, mask)
                visible = [y for y in range(32) if tile.pixelColor(x, y).alpha() > 180]
                self.assertTrue(visible)
                self.assertLessEqual(abs((min(visible) + max(visible)) / 2 - 15.5), 2)
        for mask, y in ((MASK_S, 10), (MASK_N, 24)):
            with self.subTest(mask=mask):
                tile = self.rendered_tile(source, mask)
                visible = [x for x in range(32) if tile.pixelColor(x, y).alpha() > 180]
                self.assertTrue(visible)
                self.assertLessEqual(abs((min(visible) + max(visible)) / 2 - 15.5), 2)

    def test_summer_grass_caps_taper_about_the_path_center(self):
        sheet = QImage(str(Path(__file__).resolve().parents[1] / "sample_assets/terrain_summer.png"))
        source, _, _ = synthesize_from_tileset_context(sheet, 0, 0, 32, w_tiles=3, h_tiles=3)
        for mask, columns in ((MASK_E, range(3, 16)), (MASK_W, range(16, 29))):
            tile = self.rendered_tile(source, mask)
            for x in columns:
                visible = [y for y in range(32) if tile.pixelColor(x, y).alpha() > 180]
                if len(visible) >= 6:
                    with self.subTest(mask=mask, x=x):
                        self.assertLessEqual(abs(min(visible) + max(visible) - 31), 5)
        for mask, rows in ((MASK_S, range(3, 16)), (MASK_N, range(16, 29))):
            tile = self.rendered_tile(source, mask)
            for y in rows:
                visible = [x for x in range(32) if tile.pixelColor(x, y).alpha() > 180]
                if len(visible) >= 6:
                    with self.subTest(mask=mask, y=y):
                        self.assertLessEqual(abs(min(visible) + max(visible) - 31), 5)

    def test_compact_paths_preserve_texture_along_both_axes(self):
        patch = QImage(64, 64, QImage.Format.Format_ARGB32)
        patch.fill(QColor("ivory"))
        for y in range(64):
            for x in range(64):
                radius = ((x - 31.5) ** 2 + (y - 31.5) ** 2) ** 0.5
                if radius < 15:
                    patch.setPixelColor(
                        x, y, QColor(30 + x % 9 * 6, 60 + y % 9 * 6, 100)
                    )
                    if radius >= 11:
                        patch.setPixelColor(x, y, QColor(120 + x % 7 * 8, 50 + y % 7 * 6, 20))
        source, _, _ = synthesize_from_tileset_context(patch, 0, 0, 32, w_tiles=2, h_tiles=2)
        horizontal = self.rendered_tile(source, MASK_E | MASK_W)
        vertical = self.rendered_tile(source, MASK_N | MASK_S)
        self.assertGreaterEqual(len({horizontal.pixel(x, 15) for x in range(32)}), 4)
        self.assertGreaterEqual(len({vertical.pixel(15, y) for y in range(32)}), 4)
        self.assertGreaterEqual(max(
            len({horizontal.pixel(x, y) for x in range(32)
                 if horizontal.pixelColor(x, y).red() > 110 and horizontal.pixelColor(x, y).blue() < 30})
            for y in range(32)
        ), 3)
        self.assertGreaterEqual(max(
            len({vertical.pixel(x, y) for y in range(32)
                 if vertical.pixelColor(x, y).red() > 110 and vertical.pixelColor(x, y).blue() < 30})
            for x in range(32)
        ), 3)
        widths = [
            sum(horizontal.pixelColor(x, y).blue() >= 90
                and horizontal.pixelColor(x, y).red() < 110 for y in range(32))
            for x in range(32)
        ]
        self.assertLessEqual(max(widths) - min(widths), 4)

        left = self.rendered_tile(source, MASK_E)
        right = self.rendered_tile(source, MASK_W)
        top = self.rendered_tile(source, MASK_S)
        bottom = self.rendered_tile(source, MASK_N)
        bend = self.rendered_tile(source, MASK_N | MASK_E)
        for i in range(32):
            self.assertEqual(left.pixel(31, i), horizontal.pixel(0, i))
            self.assertEqual(horizontal.pixel(31, i), right.pixel(0, i))
            self.assertEqual(top.pixel(i, 31), vertical.pixel(i, 0))
            self.assertEqual(vertical.pixel(i, 31), bottom.pixel(i, 0))
            self.assertEqual(top.pixel(i, 31), bend.pixel(i, 0))
            self.assertEqual(bend.pixel(31, i), right.pixel(0, i))

    def test_summer_compact_motifs_keep_edge_detail(self):
        sheet = QImage(str(Path(__file__).resolve().parents[1] / "sample_assets/terrain_summer.png"))
        for col, row in ((6, 3), (6, 13), (9, 18)):
            with self.subTest(col=col, row=row):
                source, _, _ = synthesize_from_tileset_context(
                    sheet, col, row, 32, w_tiles=2, h_tiles=2
                )
                horizontal = self.rendered_tile(source, MASK_E | MASK_W)
                vertical = self.rendered_tile(source, MASK_N | MASK_S)
                self.assertGreaterEqual(
                    max(len({horizontal.pixel(x, y) for x in range(32)}) for y in range(32)), 4
                )
                self.assertGreaterEqual(
                    max(len({vertical.pixel(x, y) for y in range(32)}) for x in range(32)), 4
                )

    def test_screenshot_grass_motifs_preserve_original_pixel_detail(self):
        sheet = QImage(str(Path(__file__).resolve().parents[1] / "sample_assets/terrain_summer.png"))
        for row in (13, 18):
            patch = sheet.copy(0, row * 32, 64, 64)
            original = self.detailed_blocks(patch)
            source, _, _ = synthesize_from_tileset_context(sheet, 0, row, 32, w_tiles=2, h_tiles=2)
            for mask in (MASK_E | MASK_W, MASK_N | MASK_S):
                with self.subTest(row=row, mask=mask):
                    self.assertGreaterEqual(len(original & self.detailed_blocks(self.rendered_tile(source, mask))), 10)

    def test_screenshot_dirt_and_opening_preserve_original_pixel_detail(self):
        sheet = QImage(str(Path(__file__).resolve().parents[1] / "sample_assets/terrain_summer.png"))
        for col, row in ((6, 3), (0, 6), (0, 8)):
            patch = sheet.copy(col * 32, row * 32, 64, 64)
            original = self.detailed_blocks(patch)
            source, _, _ = synthesize_from_tileset_context(sheet, col, row, 32, w_tiles=2, h_tiles=2)
            for offset in range(16):
                self.assertEqual(source.pixel(32, 32 + offset), source.pixel(15, offset))
                self.assertEqual(source.pixel(offset, 64), source.pixel(offset, 15))
            horizontal = self.rendered_tile(source, MASK_E | MASK_W)
            vertical = self.rendered_tile(source, MASK_N | MASK_S)
            left = self.rendered_tile(source, MASK_E)
            right = self.rendered_tile(source, MASK_W)
            top = self.rendered_tile(source, MASK_S)
            bottom = self.rendered_tile(source, MASK_N)
            for i in range(32):
                self.assertEqual(left.pixel(31, i), horizontal.pixel(0, i))
                self.assertEqual(horizontal.pixel(31, i), right.pixel(0, i))
                self.assertEqual(top.pixel(i, 31), vertical.pixel(i, 0))
                self.assertEqual(vertical.pixel(i, 31), bottom.pixel(i, 0))
            for mask in (MASK_E | MASK_W, MASK_N | MASK_S):
                with self.subTest(col=col, row=row, mask=mask):
                    tile = self.rendered_tile(source, mask)
                    self.assertGreaterEqual(len(original & self.detailed_blocks(tile)), 10)
                    if col == 0:
                        self.assertEqual(tile.pixelColor(16, 16).alpha(), 0)

    def test_detailed_opening_width_can_be_adjusted(self):
        sheet = QImage(str(Path(__file__).resolve().parents[1] / "sample_assets/terrain_summer.png"))
        for row in (6, 8):
            with self.subTest(row=row):
                widths = [[], []]
                for balance in (0.28, 0.40, 0.52):
                    source, _, _ = synthesize_from_tileset_context(
                        sheet, 0, row, 32, w_tiles=2, h_tiles=2, rim_balance=balance
                    )
                    horizontal = self.rendered_tile(source, MASK_E | MASK_W)
                    vertical = self.rendered_tile(source, MASK_N | MASK_S)
                    widths[0].append(sum(horizontal.pixelColor(16, i).alpha() < 20 for i in range(32)))
                    widths[1].append(sum(vertical.pixelColor(i, 16).alpha() < 20 for i in range(32)))
                for axis_widths in widths:
                    self.assertLess(axis_widths[0], axis_widths[1])
                    self.assertLess(axis_widths[1], axis_widths[2])

    def test_screenshot_motifs_have_continuous_interiors_without_stripes(self):
        sheet = QImage(str(Path(__file__).resolve().parents[1] / "sample_assets/terrain_summer.png"))
        for col, row in ((0, 6), (6, 8), (9, 18)):
            source, _, _ = synthesize_from_tileset_context(
                sheet, col, row, 32, w_tiles=2, h_tiles=2
            )
            for mask in (MASK_E | MASK_W, MASK_N | MASK_S):
                with self.subTest(col=col, row=row, mask=mask):
                    tile = self.rendered_tile(source, mask)
                    for along in range(32):
                        for across in range(12, 20):
                            color = (tile.pixelColor(along, across) if mask == MASK_E | MASK_W
                                     else tile.pixelColor(across, along))
                            if col == 0:
                                self.assertLess(color.alpha(), 20)
                            elif col == 6:
                                self.assertTrue(color.red() > 220 and color.green() > 180)
                            else:
                                self.assertTrue(color.red() > 130 and color.green() > 90
                                                and color.blue() < 100)

    def test_screenshot_motifs_connect_at_all_four_bends(self):
        sheet = QImage(str(Path(__file__).resolve().parents[1] / "sample_assets/terrain_summer.png"))
        for col, row in ((0, 6), (6, 8), (9, 18)):
            source, _, _ = synthesize_from_tileset_context(
                sheet, col, row, 32, w_tiles=2, h_tiles=2
            )
            horizontal = self.rendered_tile(source, MASK_E | MASK_W)
            vertical = self.rendered_tile(source, MASK_N | MASK_S)
            for north, east in ((True, True), (True, False), (False, True), (False, False)):
                with self.subTest(col=col, row=row, north=north, east=east):
                    bend = self.rendered_tile(source, (MASK_N if north else MASK_S)
                                              | (MASK_E if east else MASK_W))
                    vertical_mismatch = [
                        i for i in range(32)
                        if bend.pixel(i, 0 if north else 31)
                        != vertical.pixel(i, 31 if north else 0)
                    ]
                    horizontal_mismatch = [
                        i for i in range(32)
                        if bend.pixel(31 if east else 0, i)
                        != horizontal.pixel(0 if east else 31, i)
                    ]
                    self.assertLessEqual(len(vertical_mismatch), 1)
                    self.assertLessEqual(len(horizontal_mismatch), 1)
                    self.assertTrue(all(i in (0, 31) for i in vertical_mismatch + horizontal_mismatch))

    def test_detailed_rock_at_larger_tile_size_has_no_inner_rim(self):
        sheet = QImage(str(Path(__file__).resolve().parents[1] / "sample_assets/terrain_summer.png"))
        patch = sheet.copy(9 * 32, 18 * 32, 64, 64).scaled(128, 128)
        autotile = RPGAutotile(tile_size=64)
        autotile.set_source_qimage(synthesize_vx_ace_from_2x2(patch, 64))
        autotile.get_atlas_pixmap()
        for mask in (MASK_E | MASK_W, MASK_N | MASK_S):
            tile = autotile._atlas_image.copy(*autotile.get_tile_slice_for_mask(mask))
            for along in range(64):
                for across in range(26, 38):
                    color = (tile.pixelColor(along, across) if mask == MASK_E | MASK_W
                             else tile.pixelColor(across, along))
                    self.assertTrue(color.red() > 130 and color.green() > 90 and color.blue() < 100)

    def test_swept_texture_has_no_quarter_seam_at_small_tile_sizes(self):
        from tileset_map_maker.core.rpg_autotile import _sweep_path_cap
        for size in (8, 10, 16, 32):
            with self.subTest(size=size):
                cap = QImage(size, size, QImage.Format.Format_ARGB32)
                for y in range(size):
                    for x in range(size):
                        cap.setPixelColor(x, y, QColor(30 + x * 4, 60 + y * 4, 100))
                autotile = RPGAutotile(tile_size=size)
                autotile.set_source_qimage(_sweep_path_cap(cap, size))
                autotile.get_atlas_pixmap()
                horizontal = autotile._atlas_image.copy(
                    *autotile.get_tile_slice_for_mask(MASK_E | MASK_W)
                )
                vertical = autotile._atlas_image.copy(
                    *autotile.get_tile_slice_for_mask(MASK_N | MASK_S)
                )
                for i in range(size):
                    self.assertEqual(horizontal.pixel(size // 2 - 1, i),
                                     horizontal.pixel(size // 2, i))
                    self.assertEqual(vertical.pixel(i, size // 2 - 1),
                                     vertical.pixel(i, size // 2))

    def test_summer_motifs_meet_the_cap_on_both_axes(self):
        path = Path(__file__).resolve().parents[1] / "sample_assets/terrain_summer.png"
        sheet = QImage(str(path))
        for col, row, size in ((6, 13, 2), (9, 18, 2), (8, 23, 2)):
            with self.subTest(col=col, row=row):
                source, _, _ = synthesize_from_tileset_context(
                    sheet, col, row, 32, w_tiles=size, h_tiles=size
                )
                for offset in range(16):
                    self.assertEqual(source.pixel(32, 32 + offset), source.pixel(15, offset))
                    self.assertEqual(source.pixel(offset, 64), source.pixel(offset, 15))

    def test_vx_perspective_rim_preserves_the_authored_inner_boundary(self):
        source = QImage(64, 96, QImage.Format.Format_ARGB32)
        source.fill(0)
        for x in range(64):
            for y in range(3 + x % 4):
                source.setPixelColor(x, 32 + y, QColor("ivory"))
            for y in range(10 + x % 4):
                source.setPixelColor(x, 95 - y, QColor("brown"))
        result, _, _ = synthesize_from_tileset_context(
            source, 0, 0, 32, w_tiles=2, h_tiles=3
        )
        for start, base in ((32, 3), (80, 10)):
            for x in range(16, 48):
                depth = sum(result.pixelColor(x, y).alpha() > 0
                            for y in range(start, start + 16))
                self.assertEqual(depth, base + x % 4)

    def test_vx_sparse_foliage_is_removed_only_when_connected_to_the_rim(self):
        floor = QColor(48, 69, 69)
        leaf = QColor(61, 87, 87)
        source = QImage(64, 96, QImage.Format.Format_ARGB32)
        source.fill(floor)
        for y in range(44, 56):
            source.setPixelColor(18, y, leaf)
        source.setPixelColor(21, 60, leaf)
        result, _, _ = synthesize_from_tileset_context(
            source, 0, 0, 32, w_tiles=2, h_tiles=3
        )
        result = self.rendered_tile(result, 255)
        for x in range(32):
            for y in range(32):
                expected = leaf if (x, y) == (21, 28) else floor
                self.assertEqual(result.pixelColor(x, y), expected)

    def test_vx_bottom_and_right_highlights_survive_half_tile_boundary(self):
        source = QImage(64, 96, QImage.Format.Format_ARGB32)
        source.fill(0)
        stone = QColor(110, 85, 65)
        for point in (lambda u, d: (16 + u, 95 - d), lambda u, d: (63 - d, 48 + u)):
            for u in range(32):
                depth = 16 + u % 3
                for d in range(depth):
                    color = stone if d < depth - 3 else QColor(235, 215, 187, (depth - d) * 70)
                    source.setPixelColor(*point(u, d), color)
        result, _, _ = synthesize_from_tileset_context(
            source, 0, 0, 32, w_tiles=2, h_tiles=3
        )
        self.assertEqual(source, result)
        for side, point in ((MASK_S, lambda u, d: (u, 31 - d)),
                            (MASK_E, lambda u, d: (31 - d, u))):
            tile = self.rendered_tile(result, 255 ^ side)
            for left, right in ((15, 16), (31, 0)):
                steps = [abs(tile.pixelColor(*point(left, d)).alpha()
                             - tile.pixelColor(*point(right, d)).alpha()) for d in range(24)]
                self.assertLessEqual(max(steps), 70)
            for u in (5, 10, 21, 26):
                profile = [tile.pixelColor(*point(u, d)) for d in range(24)]
                self.assertTrue(any(0 < c.alpha() < 255 and c.red() > 200 for c in profile))
                self.assertEqual(profile[5], stone)
                self.assertEqual(profile[-1].alpha(), 0)

    def test_vx_top_lip_keeps_the_stone_grain_at_both_joins(self):
        source = QImage(64, 96, QImage.Format.Format_ARGB32)
        source.fill(0)
        for x in range(64):
            for d in range(5):
                source.setPixelColor(x, 32 + d, QColor(100 + x, 70 + d, 50))
            depth = 11 if (x // 16) % 2 else 8
            for d in range(5, depth):
                source.setPixelColor(x, 32 + d, QColor(230, 214, 180, min(250, (depth - d) * 55)))
            for d in range(18):
                source.setPixelColor(x, 95 - d, QColor("brown"))
        tile = self.rendered_tile(source, 255 ^ MASK_N)
        for x in range(32):
            sx = 16 + (x + 16) % 32
            for d in range(5):
                self.assertEqual(tile.pixelColor(x, d), source.pixelColor(sx, 32 + d))
            if x % 16 in range(3, 13):
                for d in range(5, 16):
                    self.assertEqual(tile.pixelColor(x, d), source.pixelColor(sx, 32 + d))
        for left, right in ((15, 16), (31, 0)):
            for d in range(5, 16):
                self.assertLessEqual(abs(tile.pixelColor(left, d).alpha()
                                         - tile.pixelColor(right, d).alpha()), 25)

    def test_square_selections_keep_their_synthesized_quarters(self):
        from tileset_map_maker.core.rpg_autotile import (
            create_rpg_autotile_from_tile, SUBTILES_VX_ACE, mask_to_quadrant_states,
        )
        for size in (2, 3):
            for empty in (False, True):
                with self.subTest(size=size, empty=empty):
                    sheet = QImage(size * 32, size * 32, QImage.Format.Format_ARGB32)
                    sheet.fill(QColor("tan"))
                    mid = size * 16
                    for y in range(mid - 16, mid + 16):
                        for x in range(mid - 16, mid + 16):
                            sheet.setPixelColor(x, y, QColor(0, 0, 0, 0) if empty else
                                                QColor(40 + x, 80 + y, 100))
                    at = create_rpg_autotile_from_tile("Square", "sheet", sheet, 0, 0, 32,
                                                       w_tiles=size, h_tiles=size)
                    source = at.load_source_image()
                    for mask in (0, 17, 68, 127, 255):
                        tile = at._atlas_image.copy(*at.get_tile_slice_for_mask(mask))
                        for q, state in enumerate(mask_to_quadrant_states(mask)):
                            hx, hy = SUBTILES_VX_ACE[q][state]
                            expected = source.copy(16 * hx, 16 * hy, 16, 16)
                            self.assertEqual(tile.copy(16 * (q % 2), 16 * (q // 2), 16, 16),
                                             expected)

    def test_three_by_three_selection_matches_center_selection_for_both_summer_rings(self):
        path = Path(__file__).resolve().parents[1] / "sample_assets/terrain_summer.png"
        sheet = QImage(str(path))
        for col, row in ((5, 23), (9, 0)):
            region, _, _ = synthesize_from_tileset_context(sheet, col, row, 32, w_tiles=3, h_tiles=3)
            center, _, _ = synthesize_from_tileset_context(sheet, col + 1, row + 1, 32,
                                                          mode="block_3x3_center")
            self.assertEqual(region, center)

    def test_native_inner_corner_keeps_soft_lip_and_clears_distant_haze(self):
        from tileset_map_maker.models.autotile import MASK_NE
        source = QImage(64, 96, QImage.Format.Format_ARGB32)
        source.fill(0)
        for x in range(64):
            for d in range(18):
                source.setPixelColor(x, 95 - d, QColor("brown"))
        for x in range(52, 64):
            source.setPixelColor(x, 4, QColor("ivory"))
            source.setPixelColor(x, 5, QColor(235, 220, 202, 48))
            source.setPixelColor(x, 13, QColor(92, 85, 76, 30))
        tile = self.rendered_tile(source, 255 ^ MASK_NE)
        self.assertEqual(tile.pixelColor(26, 5).alpha(), 48)
        self.assertEqual(tile.pixelColor(26, 13).alpha(), 0)

    def test_empty_3x3_organic_ring_is_invariant_to_background_brightness(self):
        """An organic textured 3x3 ring with empty center must preserve its pixel-art detail
        on bright high-contrast backgrounds just as well as on dark/medium backgrounds
        (never collapsing into flat _sweep_path_cap stripes)."""
        palette = (
            QColor(70, 130, 50),
            QColor(58, 114, 42),
            QColor(88, 148, 62),
            QColor(46, 94, 34),
        )
        results = {}
        for label, bg in (("dark_sand", QColor(173, 132, 79)), ("light_sand", QColor(244, 215, 160))):
            patch = QImage(96, 96, QImage.Format.Format_ARGB32)
            patch.fill(bg)
            for y in range(96):
                for x in range(96):
                    if 32 <= x < 64 and 32 <= y < 64:
                        patch.setPixelColor(x, y, QColor(0, 0, 0, 0))
                        continue
                    # Irregular organic jagged contour with multi-shade grass grain
                    jitter = ((x * 7 + y * 13) % 5) - 2
                    dist = max(abs(x - 47.5), abs(y - 47.5)) + jitter
                    if dist < 34:
                        c = palette[(x * 3 + y * 5) % len(palette)]
                        patch.setPixelColor(x, y, c)
            source, _, _ = synthesize_from_tileset_context(patch, 0, 0, 32, mode="automatic", w_tiles=3, h_tiles=3)
            hw = self.rendered_tile(source, MASK_E | MASK_W)
            colors = len({hw.pixel(x, y) & 0xFFFFFF for y in range(8, 24) for x in range(32)})
            hdiffs = sum(hw.pixel(x, y) != hw.pixel(x + 1, y) for y in range(8, 24) for x in range(31))
            results[label] = (colors, hdiffs)

        self.assertGreaterEqual(results["dark_sand"][0], 4)
        self.assertGreaterEqual(results["light_sand"][0], 4)
        # Light-sand horizontal pixel variation must stay comparable to dark-sand (no mechanical flattening)
        self.assertGreaterEqual(results["light_sand"][1], int(results["dark_sand"][1] * 0.75))

    def test_rounded_3x3_outer_corners_align_without_stepped_clipping(self):
        """Rounded/irregular 3x3 corners must align seamlessly with their shifted adjacent
        edges instead of getting sliced off when bank shifts (sl, st, sr, sb) are applied."""
        from tileset_map_maker.core.rpg_autotile import _analyze_patch_materials

        patch = QImage(96, 96, QImage.Format.Format_ARGB32)
        bg = QColor(173, 132, 79)
        patch.fill(bg)
        palette = (QColor(70, 130, 50), QColor(58, 114, 42), QColor(88, 148, 62))
        for y in range(96):
            for x in range(96):
                if 32 <= x < 64 and 32 <= y < 64:
                    patch.setPixelColor(x, y, QColor(0, 0, 0, 0))
                    continue
                # Rounded squircle/circle with irregular organic grass boundary
                dx = max(0.0, abs(x - 47.5) - 18.0)
                dy = max(0.0, abs(y - 47.5) - 18.0)
                jitter = ((x * 5 + y * 11) % 3) - 1
                if (dx * dx + dy * dy) ** 0.5 + jitter <= 15.5:
                    patch.setPixelColor(x, y, palette[(x + y * 3) % len(palette)])

        src, _, _ = synthesize_from_tileset_context(patch, 0, 0, 32, mode="automatic", w_tiles=3, h_tiles=3)
        is_out = _analyze_patch_materials(patch, 32)["is_outer"]
        # Check all 4 outer-corner seams in the 2x3 VX Ace body (y=32..95)
        e_tl = (
            sum(is_out(src.pixel(15, 32 + y)) != is_out(src.pixel(16, 32 + y)) for y in range(16))
            + sum(is_out(src.pixel(x, 47)) != is_out(src.pixel(x, 48)) for x in range(16))
        )
        e_tr = (
            sum(is_out(src.pixel(47, 32 + y)) != is_out(src.pixel(48, 32 + y)) for y in range(16))
            + sum(is_out(src.pixel(48 + x, 47)) != is_out(src.pixel(48 + x, 48)) for x in range(16))
        )
        e_bl = (
            sum(is_out(src.pixel(15, 80 + y)) != is_out(src.pixel(16, 80 + y)) for y in range(16))
            + sum(is_out(src.pixel(x, 79)) != is_out(src.pixel(x, 80)) for x in range(16))
        )
        e_br = (
            sum(is_out(src.pixel(47, 80 + y)) != is_out(src.pixel(48, 80 + y)) for y in range(16))
            + sum(is_out(src.pixel(48 + x, 79)) != is_out(src.pixel(48 + x, 80)) for x in range(16))
        )
        for name, err in (("TL", e_tl), ("TR", e_tr), ("BL", e_bl), ("BR", e_br)):
            self.assertLessEqual(err, 3, f"Stepped clipping detected on outer corner {name}: {err} mismatched seam px")

    def test_asymmetric_multilayer_3x3_preserves_full_intermediate_banks(self):
        """A 3x3 material with asymmetric multi-layer banks (e.g. thick 9px top cliff + thin 3px
        bottom lip between outer grass and inner water) must preserve each side's full bank and
        outer margin independently without slicing through the cliff."""
        patch = QImage(96, 96, QImage.Format.Format_ARGB32)
        grass = QColor(70, 130, 50)
        cliff = QColor(96, 52, 41)
        water = QColor(42, 133, 152)
        patch.fill(grass)
        for y in range(96):
            for x in range(96):
                if 32 <= x < 64 and 32 <= y < 64:
                    patch.setPixelColor(x, y, QColor(0, 0, 0, 0))
                    continue
                # Asymmetric box: top outer=10px + 9px cliff -> water at y=19;
                # bottom outer=15px + 3px cliff -> water ends at y=77; left/right outer=14px + 4px cliff
                if 10 <= y <= 80 and 14 <= x <= 81:
                    patch.setPixelColor(x, y, cliff)
                if 19 <= y <= 77 and 18 <= x <= 77:
                    patch.setPixelColor(x, y, water)

        src, _, _ = synthesize_from_tileset_context(patch, 0, 0, 32, mode="automatic", w_tiles=3, h_tiles=3)
        hw = self.rendered_tile(src, MASK_E | MASK_W)
        # Top of horizontal path must retain outer grass margin AND the full 9px cliff AND navigable water
        top_grass = sum(hw.pixelColor(16, y) == grass for y in range(6))
        top_cliff = sum(hw.pixelColor(16, y) == cliff for y in range(16))
        mid_water = sum(hw.pixelColor(16, y) == water for y in range(32))
        self.assertGreaterEqual(top_grass, 1, "Top outer grass margin was clipped off")
        self.assertGreaterEqual(top_cliff, 8, f"Top cliff was clipped to {top_cliff}px")
        self.assertGreaterEqual(mid_water, 12, f"Navigable interior water narrowed too much: {mid_water}px")

        # All 4 concave inner corners must smoothly transition outer -> cliff -> water
        # with zero outer-grass pixels leaking past the outer-rim zone (y >= 4 on top inner corners)
        for ix in range(32, 64):
            for iy in range(4, 12):
                self.assertNotEqual(
                    src.pixelColor(ix, iy),
                    grass,
                    f"Outer grass leaked into asymmetric cliff inner corner at ({ix}, {iy})",
                )

    def test_variant_boundary_compatibility_across_caps_bends_and_junctions(self):
        """Automated geometric boundary-compatibility check: all 4 end-caps, all 4 bends,
        and T-junctions must align smoothly with straight segments in a shared coordinate
        frame without mid-cap steps or interior holes punching through inner-corner banks."""
        patch = QImage(96, 96, QImage.Format.Format_ARGB32)
        grass = QColor(70, 130, 50)
        bank = QColor(96, 52, 41)
        water = QColor(42, 133, 152)
        patch.fill(grass)
        for y in range(96):
            for x in range(96):
                if 32 <= x < 64 and 32 <= y < 64:
                    patch.setPixelColor(x, y, QColor(0, 0, 0, 0))
                    continue
                dx = max(0.0, abs(x - 47.5) - 20.0)
                dy = max(0.0, abs(y - 47.5) - 18.0)
                if (dx * dx + dy * dy) ** 0.5 <= 16.0:
                    patch.setPixelColor(x, y, bank)
                if (dx * dx + dy * dy) ** 0.5 <= 10.0:
                    patch.setPixelColor(x, y, water)

        src, _, _ = synthesize_from_tileset_context(patch, 0, 0, 32, mode="automatic", w_tiles=3, h_tiles=3)

        def edge_sig(tile: QImage, side: str) -> str:
            pts = (
                [(x, 0) for x in range(32)] if side == "N"
                else [(x, 31) for x in range(32)] if side == "S"
                else [(0, y) for y in range(32)] if side == "W"
                else [(31, y) for y in range(32)]
            )
            return "".join(
                "O" if tile.pixelColor(x, y) == grass else ("#" if tile.pixelColor(x, y) == water else "B")
                for x, y in pts
            )

        pairs = (
            ("CAP_W->H", MASK_E, "E", MASK_E | MASK_W, "W"),
            ("H->CAP_E", MASK_E | MASK_W, "E", MASK_W, "W"),
            ("CAP_N->V", MASK_S, "S", MASK_N | MASK_S, "N"),
            ("V->CAP_S", MASK_N | MASK_S, "S", MASK_N, "N"),
            ("BEND_SE->H", MASK_E | MASK_S, "E", MASK_E | MASK_W, "W"),
            ("BEND_SE->V", MASK_E | MASK_S, "S", MASK_N | MASK_S, "N"),
            ("BEND_NW->H", MASK_N | MASK_W, "W", MASK_E | MASK_W, "E"),
            ("BEND_NW->V", MASK_N | MASK_W, "N", MASK_N | MASK_S, "S"),
            ("H->T_N", MASK_E | MASK_W, "E", MASK_N | MASK_E | MASK_W, "W"),
            ("V->T_E", MASK_N | MASK_S, "S", MASK_N | MASK_E | MASK_S, "N"),
        )
        for label, m1, s1, m2, s2 in pairs:
            sig1 = edge_sig(self.rendered_tile(src, m1), s1)
            sig2 = edge_sig(self.rendered_tile(src, m2), s2)
            diff = sum(a != b for a, b in zip(sig1, sig2))
            self.assertLessEqual(diff, 2, f"Boundary mismatch ({diff}px) on {label}: {sig1} vs {sig2}")

    def test_tall_asymmetric_top_cap_tapers_smoothly_without_horizontal_cut(self):
        """A tall asymmetric rounded 3x3 top cliff arch (spanning > ht vertically) must taper
        smoothly into the side banks across y=ht-1|ht on CAP_N without a sharp horizontal cut."""
        patch = QImage(96, 96, QImage.Format.Format_ARGB32)
        grass = QColor(70, 130, 50)
        cliff = QColor(96, 52, 41)
        water = QColor(42, 133, 152)
        patch.fill(grass)
        for y in range(96):
            for x in range(96):
                if 32 <= x < 64 and 32 <= y < 64:
                    patch.setPixelColor(x, y, QColor(0, 0, 0, 0))
                    continue
                # Tall top cliff (outer=8px + cliff=11px -> water at y=19) with rounded corners
                dx = max(0.0, abs(x - 47.5) - 18.0)
                dy_top = max(0.0, (47.5 - y) - 16.0)
                dy_bot = max(0.0, (y - 47.5) - 24.0)
                dy = dy_top if y < 48 else dy_bot
                d_cliff = (dx * dx + dy * dy) ** 0.5
                if d_cliff <= 22.0 and y >= 8 and y <= 82 and 14 <= x <= 81:
                    patch.setPixelColor(x, y, cliff)
                if d_cliff <= 13.0 and y >= 19 and y <= 78 and 18 <= x <= 77:
                    patch.setPixelColor(x, y, water)

        src, _, _ = synthesize_from_tileset_context(patch, 0, 0, 32, mode="automatic", w_tiles=3, h_tiles=3)
        cap_n = self.rendered_tile(src, MASK_S)
        w15 = sum(cap_n.pixelColor(x, 15) == water for x in range(32))
        w16 = sum(cap_n.pixelColor(x, 16) == water for x in range(32))
        # Water width across y=15|16 on CAP_N must transition smoothly (no >6px razor-sharp jump)
        self.assertGreater(w15, 0)
        self.assertLessEqual(abs(w16 - w15), 6, f"Sharp horizontal cliff cut on CAP_N: y=15 width={w15}, y=16 width={w16}")
