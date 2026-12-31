# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import math
import unittest

from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.rpg_autotile import (
    AutotileFormat,
    CANONICAL_47_MASKS,
    QUAD_CENTER,
    QUAD_EDGE_H,
    QUAD_EDGE_V,
    QUAD_INNER_CORNER,
    QUAD_OUTER_CORNER,
    RPGAutotile,
    SUBTILES_VX_ACE,
    _analyze_opposing_borders,
    _compose_quad_tile,
    mask_to_quadrant_states,
    synthesize_from_tileset_context,
)

_APP = QApplication.instance() or QApplication([])

_TS = 32
_HALF = _TS // 2
_GRASS = QColor(118, 150, 70, 255)
_RIM = QColor(120, 85, 55, 255)
_FLOOR = QColor(52, 76, 82, 255)
_HIGHLIGHT = QColor(235, 235, 240, 255)
_RIM_LEFT, _RIM_RIGHT = 10, 11
_RIM_TOP, _RIM_BOTTOM = 13, 14


def _build_vx_2x3_sheet(block_cols: int = 4, block_rows: int = 2) -> QImage:
    """Builds a multi-block tileset sheet with native VX/Ace 2x3 blocks whose rim
    bands are thick enough (10/11px horizontal, 13/14px vertical) to look like
    "colliding" opposing borders to the synthesis heuristic. Blocks in even block
    rows carry a bright corner highlight that defeats uniform-surround detection,
    reproducing the exact trigger observed on real thick-rimmed A1 sheets."""
    sheet = QImage(block_cols * 2 * _TS, block_rows * 3 * _TS, QImage.Format.Format_ARGB32)
    sheet.fill(QColor(0, 0, 0, 0))
    for br in range(block_rows):
        for bc in range(block_cols):
            bx = bc * 2 * _TS
            by = br * 3 * _TS
            highlight = br % 2 == 0
            for quadrant in range(4):
                is_left = quadrant in (0, 2)
                is_top = quadrant in (0, 1)
                rim_x = _RIM_LEFT if is_left else _RIM_RIGHT
                rim_y = _RIM_TOP if is_top else _RIM_BOTTOM
                for state in range(5):
                    hx, hy = SUBTILES_VX_ACE[quadrant][state]
                    for ly in range(_HALF):
                        for lx in range(_HALF):
                            u = lx if is_left else _HALF - 1 - lx
                            v = ly if is_top else _HALF - 1 - ly
                            if state == QUAD_OUTER_CORNER:
                                color = _RIM if (u < rim_x or v < rim_y) else _FLOOR
                            elif state == QUAD_EDGE_H:
                                color = _RIM if v < rim_y else _FLOOR
                            elif state == QUAD_EDGE_V:
                                color = _RIM if u < rim_x else _FLOOR
                            elif state == QUAD_INNER_CORNER:
                                dist = math.hypot(u, v)
                                if dist < 9:
                                    color = _GRASS
                                elif dist < 12:
                                    color = _RIM
                                else:
                                    color = _FLOOR
                            else:
                                color = _FLOOR
                            sheet.setPixelColor(
                                bx + hx * _HALF + lx, by + hy * _HALF + ly, color
                            )
            if highlight:
                hx, hy = SUBTILES_VX_ACE[0][QUAD_OUTER_CORNER]
                for dy in range(2):
                    for dx in range(2):
                        sheet.setPixelColor(
                            bx + hx * _HALF + dx, by + hy * _HALF + dy, _HIGHLIGHT
                        )
            # Unique center pixel keeps _vx_center_overhangs from engaging so this
            # test isolates the opposing-border trim heuristic.
            sheet.setPixelColor(bx + _TS, by + 2 * _TS, QColor(7, 19 + br * 10, 33, 255))
    return sheet


def _expected_canonical_tile(src: QImage, mask: int) -> QImage:
    states = mask_to_quadrant_states(mask)
    return _compose_quad_tile(src, SUBTILES_VX_ACE, states, _TS, _TS, True)


class TestVXNative2x3LayoutRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sheet = _build_vx_2x3_sheet()
        cls.blocks = [
            (bc * 2, br * 3)
            for br in range(2)
            for bc in range(4)
        ]

    def _make_autotile(self, col: int, row: int):
        src, fmt, _ = synthesize_from_tileset_context(
            self.sheet, col, row, _TS, mode="block_2x3_vx", w_tiles=2, h_tiles=3
        )
        self.assertEqual(fmt, AutotileFormat.VX_ACE_2X3)
        at = RPGAutotile(
            name=f"native_{col}_{row}",
            autotile_format=fmt,
            tile_size=_TS,
            tile_height=_TS,
            source_w_tiles=2,
            source_h_tiles=3,
            generation_mode="block_2x3_vx",
        )
        at.set_source_qimage(src)
        return at, src

    def test_native_2x3_crop_matches_exact_block_bounds_for_all_blocks(self):
        for col, row in self.blocks:
            with self.subTest(block=(col, row)):
                src, fmt, _ = synthesize_from_tileset_context(
                    self.sheet, col, row, _TS, mode="block_2x3_vx", w_tiles=2, h_tiles=3
                )
                self.assertEqual(fmt, AutotileFormat.VX_ACE_2X3)
                self.assertEqual((src.width(), src.height()), (2 * _TS, 3 * _TS))
                expected = self.sheet.copy(col * _TS, row * _TS, 2 * _TS, 3 * _TS)
                self.assertEqual(src, expected)

    def test_native_2x3_blocks_never_trim_opposing_borders(self):
        """Regression for inconsistent RPG Maker 2x3 layout from sheet: thick-rimmed
        native blocks (e.g. (0,0)) must keep the canonical VX quadrant mapping
        instead of being rewritten by the synthesized-layout opposing-border fix."""
        trimmed_candidates = 0
        for col, row in self.blocks:
            with self.subTest(block=(col, row)):
                at, src = self._make_autotile(col, row)
                # Confirm the synthetic fixture exercises the problematic condition on
                # highlight blocks (colliding border analysis reports True there).
                info = _analyze_opposing_borders(src, SUBTILES_VX_ACE, _TS, _TS, True)
                if info["collide_h"] or info["collide_v"]:
                    trimmed_candidates += 1
                atlas = at.get_atlas_pixmap().toImage()
                self.assertFalse(atlas.isNull())
                for mask in CANONICAL_47_MASKS:
                    sx, sy, sw, sh = at.get_tile_slice_for_mask(mask)
                    actual = atlas.copy(sx, sy, sw, sh).convertToFormat(
                        QImage.Format.Format_ARGB32
                    )
                    expected = _expected_canonical_tile(src, mask)
                    self.assertEqual(
                        actual,
                        expected,
                        f"Atlas tile for mask {mask} at block ({col}, {row}) was modified by synthesis heuristics",
                    )
        self.assertGreaterEqual(
            trimmed_candidates, 4,
            "Fixture must include blocks whose thick borders trigger opposing-border analysis",
        )

    def test_native_block_preview_preserves_first_tile(self):
        at, src = self._make_autotile(0, 0)
        atlas = at.get_atlas_pixmap().toImage()
        preview = atlas.copy(7 * _TS, 5 * _TS, _TS, _TS).convertToFormat(
            QImage.Format.Format_ARGB32
        )
        for y in range(_TS):
            for x in range(_TS):
                self.assertEqual(
                    preview.pixel(x, y),
                    src.pixel(x, y),
                    f"Preview pixel mismatch at ({x}, {y})",
                )


if __name__ == "__main__":
    unittest.main()
