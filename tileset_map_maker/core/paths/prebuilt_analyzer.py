# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""
Prebuilt Tile Analysis Engine for TileSet Map Maker Paths Generator.

Non-destructively analyzes prebuilt PNG tilesets of any tile size (16x16,
24x24, 32x32, 48x48, 64x64, rectangular, custom) to:
  1. Fast-index per-tile edge bands, alpha masks, corners, and texture direction.
  2. Automatically group independent materials using connected grid components
     and visual profiles (avoiding O(N^2) all-pairs comparisons).
  3. Deterministically recognize standard 47-blob 12x4 / 24x8 layouts as well
     as 4x4 hole sub-blocks (cols 8..11) so original tiles are used 1:1.
  4. Compute multi-band edge compatibility with pixel-art color tolerance for
     arbitrary custom WxH selections.
"""
import sys
import math
import time
from threading import Lock
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

from PyQt6.QtGui import QImage

from ...models.autotile import (
    MASK_N,
    MASK_NE,
    MASK_E,
    MASK_SE,
    MASK_S,
    MASK_SW,
    MASK_W,
    MASK_NW,
    canonicalize_blob_mask,
)
from .material_classifier import (
    MaterialType,
    TextureOrientation,
    _cell_directional_energy,
    analyze_material_properties,
)
from .models import CustomPathVariant, EDGE_DIRECTIONS, EdgeSignature, OPPOSITE_EDGE
from ..native_bridge import OperationTimer, get_native_module, qimage_to_rgba_bytes


# 4-way cardinal mask -> all canonical 8-way blob masks sharing those cardinal bits
def _build_cardinal_expansion() -> Dict[int, List[int]]:
    out: Dict[int, List[int]] = {}
    for raw in range(256):
        c = canonicalize_blob_mask(raw)
        card = c & (MASK_N | MASK_E | MASK_S | MASK_W)
        lst = out.setdefault(card, [])
        if c not in lst:
            lst.append(c)
    return out


CARDINAL_TO_BLOB_MASKS = _build_cardinal_expansion()
ALL_CANONICAL_47 = sorted({canonicalize_blob_mask(m) for m in range(256)})

# Standard 47-blob 12x4 autotile layout (empty hole at col=10, row=1).
TILESETTER_12X4_GRID: List[List[Optional[int]]] = [
    [16, 20, 84, 80, 213, 92, 116, 87, 28, 125, 124, 112],
    [17, 21, 85, 81, 29, 127, 253, 113, 31, 119, None, 245],
    [1, 5, 69, 65, 23, 223, 247, 209, 95, 255, 221, 241],
    [0, 4, 68, 64, 117, 71, 197, 93, 7, 199, 215, 193],
]

# Right 4x4 sub-block of the 47-blob layout (cols 8..11, empty hole at (2, 1)):
# contains solid center (255), outer edges/corners & inner corners.
SUBBLOCK_4X4_HOLE_GRID: List[List[Optional[int]]] = [
    [28, 125, 124, 112],
    [31, 119, None, 245],
    [95, 255, 221, 241],
    [7, 199, 215, 193],
]


def _cell_is_empty(
    sheet: QImage, x0: int, y0: int, cell_w: int, cell_h: int
) -> bool:
    """Full-cell opacity check that accurately detects thin borders, fences, and corner tiles."""
    sw = sheet.width()
    sh = sheet.height()
    if x0 < 0 or y0 < 0 or x0 + cell_w > sw or y0 + cell_h > sh or cell_w <= 0 or cell_h <= 0:
        return True
    if sheet.format() not in (QImage.Format.Format_ARGB32, QImage.Format.Format_ARGB32_Premultiplied):
        return all(sheet.pixelColor(x, y).alpha() == 0 for y in range(y0, y0 + cell_h) for x in range(x0, x0 + cell_w))
    stride = sheet.bytesPerLine()
    pixels = memoryview(sheet.constBits().asarray(sheet.sizeInBytes()))
    alpha = 3 if sys.byteorder == "little" else 0
    for y in range(y0, y0 + cell_h):
        start = y * stride + 4 * x0 + alpha
        if any(pixels[start:start + 4 * cell_w:4]):
            return False
    return True


def _empty_variant(sheet, x, y, w, h, mask):
    if not _cell_is_empty(sheet, x, y, w, h):
        return False
    # In a known blob layout a hollow enclosure has a transparent center
    # and transparent interiors in the surrounding wall sprites.
    if mask == 255:
        centers = [(x + dx * w + w // 2, y + dy * h + h // 2)
                   for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))]
        return any(not sheet.rect().contains(cx, cy) or sheet.pixelColor(cx, cy).alpha()
                   for cx, cy in centers)
    return True


def _separate_palettes(sheet, col, row, width, height, tw, th):
    """Detect substantial disjoint palettes, allowing intermediate transition colors."""
    buckets = {}
    for y in range(row, row + height):
        for x in range(col, col + width):
            feature = extract_tile_feature(sheet, x, y, tw, th)
            if not feature.is_empty:
                color = tuple(int(channel) // 32 for channel in feature.mean_rgb)
                buckets[color] = buckets.get(color, 0) + 1
    substantial = 0
    while buckets:
        color, size = buckets.popitem()
        stack = [color]
        while stack:
            current = stack.pop()
            neighbors = [other for other in buckets if sum(abs(a - b) for a, b in zip(current, other)) <= 4]
            for other in neighbors:
                size += buckets.pop(other)
                stack.append(other)
        if size >= 2:
            substantial += 1
            if substantial == 2:
                return True
    return False


def detect_tilesetter_12x4_layout(
    sheet: QImage,
    col: int,
    row: int,
    w_tiles: int,
    h_tiles: int,
    tw: int,
    th: int,
) -> Optional[int]:
    """
    Detects whether the selected PNG region matches the standard 47-blob 12x4
    layout (returns scale=1 for 12x4, or scale=2 for 24x8 sheets where each
    logical tile is 2x2 sub-tiles). Returns None if it does not match.
    """
    scale = 0
    if w_tiles == 12 and h_tiles == 4:
        scale = 1
    elif w_tiles == 24 and h_tiles == 8:
        scale = 2
    else:
        return None

    cell_w = tw * scale
    cell_h = th * scale
    bx = col * tw
    by = row * th
    if bx + 12 * cell_w > sheet.width() or by + 4 * cell_h > sheet.height():
        return None

    # Signature check: slot (10, 1) is empty/transparent, while >= 28 of the other 47 slots are non-empty.
    # Uses full-cell scanning so hollow walls, thin fences, and tiny inner-corner tiles are never missed.
    if not _cell_is_empty(sheet, bx + 10 * cell_w, by + 1 * cell_h, cell_w, cell_h):
        return None

    # Critical coherence guard for 24x8 (scale=2):
    # A genuine 24x8 sub-tiled 47-blob NEVER contains an empty separator row/column splitting it
    # into independent 12x4 blocks, nor does it span two unrelated materials (e.g., flowers + stone).
    if scale == 2:
        # Reject if an internal row or column is almost entirely empty (separator between 12x4 blocks)
        for sep_r in (3, 4, 5):
            empty_cnt = sum(
                1 for cc in range(24)
                if _cell_is_empty(sheet, bx + cc * tw, by + sep_r * th, tw, th)
            )
            if empty_cnt >= 20:
                return None
        for sep_c in (11, 12, 13):
            empty_cnt = sum(
                1 for rr in range(8)
                if _cell_is_empty(sheet, bx + sep_c * tw, by + rr * th, tw, th)
            )
            if empty_cnt >= 7:
                return None
        # Reject if any quadrant is itself an independent 12x4 47-blob block
        for sub_c, sub_r in ((0, 0), (12, 0), (0, 4), (12, 4)):
            if detect_tilesetter_12x4_layout(sheet, col + sub_c, row + sub_r, 12, 4, tw, th) == 1:
                return None
        # Cross-half palette coherence check (top 4 rows vs bottom 4 rows)
        def _half_mean_rgb(r_start: int, r_end: int) -> Optional[Tuple[float, float, float]]:
            rs = gs = bs = cnt = 0.0
            for rr in range(r_start, r_end):
                for cc in range(0, 24, 2):
                    f = extract_tile_feature(sheet, col + cc, row + rr, tw, th)
                    if not f.is_empty:
                        rs += f.mean_rgb[0]
                        gs += f.mean_rgb[1]
                        bs += f.mean_rgb[2]
                        cnt += 1.0
            return (rs / cnt, gs / cnt, bs / cnt) if cnt > 0 else None

        top_rgb = _half_mean_rgb(0, 4)
        bot_rgb = _half_mean_rgb(4, 8)
        if top_rgb and bot_rgb:
            rgb_diff = (
                abs(top_rgb[0] - bot_rgb[0])
                + abs(top_rgb[1] - bot_rgb[1])
                + abs(top_rgb[2] - bot_rgb[2])
            )
            if rgb_diff > 110.0:
                return None

    non_empty = 0
    for lr in range(4):
        for lc in range(12):
            if (lc, lr) == (10, 1):
                continue
            if not _cell_is_empty(sheet, bx + lc * cell_w, by + lr * cell_h, cell_w, cell_h):
                non_empty += 1
    return scale if non_empty >= 28 and not _separate_palettes(sheet, col, row, w_tiles, h_tiles, tw, th) else None


def detect_tilesetter_4x12_layout(
    sheet: QImage,
    col: int,
    row: int,
    w_tiles: int,
    h_tiles: int,
    tw: int,
    th: int,
) -> bool:
    """Detects a transposed 47-blob 4x12 layout (empty hole at (1, 10))."""
    if w_tiles != 4 or h_tiles != 12:
        return False
    bx = col * tw
    by = row * th
    if bx + 4 * tw > sheet.width() or by + 12 * th > sheet.height():
        return False
    if not _cell_is_empty(sheet, bx + 1 * tw, by + 10 * th, tw, th):
        return False
    non_empty = 0
    for lr in range(12):
        for lc in range(4):
            if (lc, lr) == (1, 10):
                continue
            if not _cell_is_empty(sheet, bx + lc * tw, by + lr * th, tw, th):
                non_empty += 1
    return non_empty >= 28 and not _separate_palettes(sheet, col, row, w_tiles, h_tiles, tw, th)


def detect_tilesetter_blocks_in_sheet(
    sheet: QImage,
    tw: int,
    th: int,
) -> List[Tuple[int, int, int, int, int]]:
    """
    Fast scanner finding all 12x4 (scale=1) or 24x8 (scale=2) 47-blob
    material blocks in a PNG sheet.
    Returns list of (col, row, w_tiles, h_tiles, scale).
    """
    if sheet.isNull() or tw <= 0 or th <= 0:
        return []
    if sheet.format() != QImage.Format.Format_ARGB32:
        sheet = sheet.convertToFormat(QImage.Format.Format_ARGB32)

    cols = sheet.width() // tw
    rows = sheet.height() // th
    found: List[Tuple[int, int, int, int, int]] = []
    used: Set[Tuple[int, int]] = set()

    # Precompute full-cell emptiness map once for O(1) scanning
    empty_grid = [
        [_cell_is_empty(sheet, c * tw, r * th, tw, th) for c in range(cols)]
        for r in range(rows)
    ]

    # Check scale=1 (12x4 full-tile PNG) FIRST so separator rows between 12x4 blocks
    # are never misread as 24x8 holes; fall back to scale=2 (24x8 sub-tiled PNG) if none found.
    for scale, bw, bh in ((1, 12, 4), (2, 24, 8)):
        if cols < bw or rows < bh:
            continue
        for r in range(0, rows - bh + 1):
            for c in range(0, cols - bw + 1):
                if (c, r) in used:
                    continue
                # Quick reject: hole (10, 1) must be completely empty
                hole_empty = True
                for dr in range(scale):
                    for dc in range(scale):
                        if not empty_grid[r + scale + dr][c + 10 * scale + dc]:
                            hole_empty = False
                            break
                    if not hole_empty:
                        break
                if not hole_empty:
                    continue
                # Ensure true block origin (row immediately above & col immediately left are empty or OOB)
                if r > 0:
                    above_non_empty = sum(
                        1 for cc in range(c, c + bw) if not empty_grid[r - 1][cc]
                    )
                    if above_non_empty > bw // 4:
                        continue
                if c > 0:
                    left_non_empty = sum(
                        1 for rr in range(r, r + bh) if not empty_grid[rr][c - 1]
                    )
                    if left_non_empty > bh // 4:
                        continue

                det = detect_tilesetter_12x4_layout(sheet, c, r, bw, bh, tw, th)
                if det == scale:
                    found.append((c, r, bw, bh, scale))
                    for rr in range(r, r + bh):
                        for cc in range(c, c + bw):
                            used.add((cc, rr))
    found.sort(key=lambda b: (b[1], b[0]))
    return found


@dataclass
class PrebuiltLayoutInfo:
    """Detected structural organization of a selected tileset region (independent of material type)."""
    layout_kind: str = "single_or_surface"  # blob_47_12x4, blob_47_24x8, blob_47_4x12, subblock_4x4_hole, rpg_vx_2x3, prebuilt_grid, single_or_surface
    is_prebuilt: bool = False
    scale: int = 1
    distinct_signatures: int = 0
    non_empty_tiles: int = 0
    w_tiles: int = 1
    h_tiles: int = 1


def _matches_hole_block(sheet, col, row, tw, th):
    if col >= 8 and detect_tilesetter_12x4_layout(sheet, col - 8, row, 12, 4, tw, th):
        return True
    compared = agreements = open_edges = closed_edges = 0
    for ry, masks in enumerate(SUBBLOCK_4X4_HOLE_GRID):
        for rx, mask in enumerate(masks):
            if mask is None:
                continue
            feature = extract_tile_feature(sheet, col + rx, row + ry, tw, th)
            if feature.is_empty:
                continue
            for side, bit in (("N", MASK_N), ("E", MASK_E), ("S", MASK_S), ("W", MASK_W)):
                reaches_edge = feature.edge_alpha[side] >= 0.25
                agreements += reaches_edge == bool(mask & bit)
                open_edges += reaches_edge
                closed_edges += not reaches_edge
                compared += 1
    return min(open_edges, closed_edges) >= 4 and agreements >= 0.85 * compared


def _vx_crop_pixel_list(crop: QImage) -> List[Tuple[int, int, int, int]]:
    w, h = crop.width(), crop.height()
    pix: List[Tuple[int, int, int, int]] = [(0, 0, 0, 0)] * (w * h)
    for y in range(h):
        base = y * w
        for x in range(w):
            p = crop.pixel(x, y)
            pix[base + x] = ((p >> 16) & 0xFF, (p >> 8) & 0xFF, p & 0xFF, (p >> 24) & 0xFF)
    return pix


def _vx_normalized_pixel_list(
    pix: List[Tuple[int, int, int, int]],
) -> Optional[List[Tuple[int, int, int, int]]]:
    lows = [255, 255, 255]
    highs = [0, 0, 0]
    has_opaque = False
    for r, g, b, a in pix:
        if a <= 0:
            continue
        has_opaque = True
        if r < lows[0]:
            lows[0] = r
        if g < lows[1]:
            lows[1] = g
        if b < lows[2]:
            lows[2] = b
        if r > highs[0]:
            highs[0] = r
        if g > highs[1]:
            highs[1] = g
        if b > highs[2]:
            highs[2] = b
    if not has_opaque:
        return None
    spans = [max(1, highs[i] - lows[i]) for i in range(3)]
    out: List[Tuple[int, int, int, int]] = []
    for r, g, b, a in pix:
        out.append(
            (
                max(0, min(255, round((r - lows[0]) * 255.0 / spans[0]))),
                max(0, min(255, round((g - lows[1]) * 255.0 / spans[1]))),
                max(0, min(255, round((b - lows[2]) * 255.0 / spans[2]))),
                a,
            )
        )
    return out


def _vx_color_diff(a: Tuple[int, int, int, int], b: Tuple[int, int, int, int]) -> float:
    return (
        abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2]) + abs(a[3] - b[3])
    ) * 0.25


def _vx_compose_map(
    tw: int, th: int, state: int, sub_map: Dict[int, Dict[int, Tuple[int, int]]],
    quad_rect_fn,
) -> List[int]:
    """Maps each pixel of a 32x32-style composed tile to its source index in the 2x3 crop."""
    w2 = 2 * tw
    ht = tw // 2
    hh = th // 2
    rects = [quad_rect_fn(sub_map, q, state, tw, th, True) for q in range(4)]
    mapping: List[int] = [0] * (tw * th)
    for y in range(th):
        qrow = 0 if y < hh else 1
        qoy = 0 if qrow == 0 else hh
        for x in range(tw):
            qcol = 0 if x < ht else 1
            qox = 0 if qcol == 0 else ht
            q = qcol + qrow * 2
            r = rects[q]
            sx = r.x() + (x - qox)
            sy = r.y() + (y - qoy)
            mapping[y * tw + x] = sy * w2 + sx
    return mapping


def _vx_edge_band_diff(
    tile_a: List[Tuple[int, int, int, int]],
    tile_b: List[Tuple[int, int, int, int]],
    side: str,
    tw: int,
    th: int,
    band: int,
) -> float:
    total = 0.0
    count = 0
    if side in ("N", "S"):
        ys = range(band) if side == "N" else range(th - band, th)
        for y in ys:
            row = y * tw
            for x in range(tw):
                total += _vx_color_diff(tile_a[row + x], tile_b[row + x])
                count += 1
    else:
        xs = range(band) if side == "W" else range(tw - band, tw)
        for y in range(th):
            row = y * tw
            for x in xs:
                total += _vx_color_diff(tile_a[row + x], tile_b[row + x])
                count += 1
    return total / max(1, count)


def _vx_seam_diff(
    tile: List[Tuple[int, int, int, int]], tw: int, th: int, band: int
) -> float:
    ht = tw // 2
    hh = th // 2
    total = 0.0
    count = 0
    if band <= ht - 1 and ht <= tw - band:
        for y in range(band, th - band):
            row = y * tw
            total += _vx_color_diff(tile[row + ht - 1], tile[row + ht])
            count += 1
    if band <= hh - 1 and hh <= th - band:
        for x in range(band, tw - band):
            total += _vx_color_diff(tile[(hh - 1) * tw + x], tile[hh * tw + x])
            count += 1
    return total / max(1, count)


def _vx_piece_pixels(
    pix: List[Tuple[int, int, int, int]],
    w2: int,
    rect,
    fx: float,
    fy: float,
) -> Tuple[int, int, int, int]:
    ix = min(rect.width() - 1, max(0, int(fx * rect.width())))
    iy = min(rect.height() - 1, max(0, int(fy * rect.height())))
    return pix[(rect.y() + iy) * w2 + (rect.x() + ix)]


def _is_vx_ace_2x3_layout(sheet: QImage, col: int, row: int, tw: int, th: int) -> bool:
    """Content-based check for a native RPG Maker VX/Ace 2x3 autotile block.

    Verifies the fixed 2x3 quadrant/sub-tile table semantics (outer corners,
    horizontal/vertical edges, inner corners and center) without depending on
    material colors or file names. Ordinary 2x3 crops of texture sheets fail
    the outer-edge contrast, directional edge, seam-continuity or symmetry
    requirements and keep texture synthesis.
    """
    if tw < 8 or th < 8:
        return False
    try:
        from ..rpg_autotile import (
            QUAD_CENTER,
            QUAD_EDGE_H,
            QUAD_EDGE_V,
            QUAD_OUTER_CORNER,
            SUBTILES_VX_ACE,
            _quad_src_rect,
        )
    except Exception:
        return False

    crop = sheet.copy(col * tw, row * th, 2 * tw, 3 * th)
    if crop.isNull():
        return False
    if crop.format() != QImage.Format.Format_ARGB32:
        crop = crop.convertToFormat(QImage.Format.Format_ARGB32)
    raw = _vx_crop_pixel_list(crop)
    w2 = 2 * tw
    maps = {
        state: _vx_compose_map(tw, th, state, SUBTILES_VX_ACE, _quad_src_rect)
        for state in (QUAD_OUTER_CORNER, QUAD_EDGE_H, QUAD_EDGE_V, QUAD_CENTER)
    }
    raw_tiles = {
        state: [raw[idx] for idx in mapping] for state, mapping in maps.items()
    }
    center = raw_tiles[QUAD_CENTER]
    outer = raw_tiles[QUAD_OUTER_CORNER]
    edge_h = raw_tiles[QUAD_EDGE_H]
    edge_v = raw_tiles[QUAD_EDGE_V]
    band = max(1, min(tw, th) // 8)

    outer_edges = [
        _vx_edge_band_diff(outer, center, side, tw, th, band) for side in "NESW"
    ]
    eh_h = (
        _vx_edge_band_diff(edge_h, center, "N", tw, th, band)
        + _vx_edge_band_diff(edge_h, center, "S", tw, th, band)
    ) * 0.5
    eh_v = (
        _vx_edge_band_diff(edge_h, center, "W", tw, th, band)
        + _vx_edge_band_diff(edge_h, center, "E", tw, th, band)
    ) * 0.5
    ev_h = (
        _vx_edge_band_diff(edge_v, center, "N", tw, th, band)
        + _vx_edge_band_diff(edge_v, center, "S", tw, th, band)
    ) * 0.5
    ev_v = (
        _vx_edge_band_diff(edge_v, center, "W", tw, th, band)
        + _vx_edge_band_diff(edge_v, center, "E", tw, th, band)
    ) * 0.5

    # 1) Outer-corner composition must carry real borders on all four sides and
    #    an edge_h / edge_v orientation signature (rejects flat tiles and noise).
    if len(set(outer)) < 2:
        return False
    if min(outer_edges) < 18.0:
        return False
    if eh_h < 18.0 or ev_v < 18.0:
        return False
    if eh_h < 1.08 * eh_v or ev_v < 1.08 * ev_h:
        return False

    norm = _vx_normalized_pixel_list(raw)
    if norm is None:
        return False
    norm_tiles = {
        state: [norm[idx] for idx in mapping] for state, mapping in maps.items()
    }
    n_outer = norm_tiles[QUAD_OUTER_CORNER]
    n_center = norm_tiles[QUAD_CENTER]
    n_eh = norm_tiles[QUAD_EDGE_H]
    n_ev = norm_tiles[QUAD_EDGE_V]
    seams = max(
        _vx_seam_diff(n_outer, tw, th, band),
        _vx_seam_diff(n_eh, tw, th, band),
        _vx_seam_diff(n_ev, tw, th, band),
    )
    if seams > 56.0:
        return False

    # 2) Quadrant pieces must mirror/rotate consistently across the 5 states.
    rects = {
        (q, s): _quad_src_rect(SUBTILES_VX_ACE, q, s, tw, th, True)
        for q in range(4)
        for s in range(5)
    }
    sample_n = 8
    sym_total = 0.0
    sym_count = 0
    for state in range(5):
        for qa, qb, mode in (
            (0, 1, "h"),
            (0, 2, "v"),
            (0, 3, "r"),
            (1, 2, "r"),
            (1, 3, "v"),
            (2, 3, "h"),
        ):
            ra = rects[(qa, state)]
            rb = rects[(qb, state)]
            for iy in range(sample_n):
                fy = (iy + 0.5) / sample_n
                for ix in range(sample_n):
                    fx = (ix + 0.5) / sample_n
                    bx = 1.0 - fx if mode in ("h", "r") else fx
                    by = 1.0 - fy if mode in ("v", "r") else fy
                    pa = _vx_piece_pixels(norm, w2, ra, fx, fy)
                    pb = _vx_piece_pixels(norm, w2, rb, bx, by)
                    sym_total += _vx_color_diff(pa, pb)
                    sym_count += 1
    if sym_total / max(1, sym_count) > 56.0:
        return False

    # 3) For each quadrant, every state piece shares the same interior fill in
    #    its center-facing half (rejects decorative/ordinary texture crops).
    inner_total_max = 0.0
    sample_i = 4
    pieces = {
        (q, s): [
            _vx_piece_pixels(
                norm,
                w2,
                rects[(q, s)],
                0.5 + (ix + 0.5) / (2 * sample_i) if q in (0, 2) else (ix + 0.5) / (2 * sample_i),
                0.5 + (iy + 0.5) / (2 * sample_i) if q in (0, 1) else (iy + 0.5) / (2 * sample_i),
            )
            for iy in range(sample_i)
            for ix in range(sample_i)
        ]
        for q in range(4)
        for s in range(5)
    }
    for q in range(4):
        total = 0.0
        count = 0
        for s1 in range(5):
            for s2 in range(s1 + 1, 5):
                p1 = pieces[(q, s1)]
                p2 = pieces[(q, s2)]
                for a, b in zip(p1, p2):
                    total += _vx_color_diff(a, b)
                    count += 1
        inner_total_max = max(inner_total_max, total / max(1, count))
    if inner_total_max > 90.0:
        return False
    return True


def detect_prebuilt_layout_organization(
    sheet: QImage,
    col: int,
    row: int,
    w_tiles: int,
    h_tiles: int,
    tw: int,
    th: int,
) -> PrebuiltLayoutInfo:
    """
    Determines whether a selected WxH region is organized as a prebuilt autotile
    layout (separate from its visual material type such as Organic/Structured/Fence).

    Priority order:
      1. Standard 47-blob 12x4 / 24x8 / 4x12 (deterministic 47-mask mapping)
      2. 4x4 prebuilt sub-block with empty hole at (2, 1)
      3. Standard 2x3 RPG Maker VX Ace (delegated to deterministic VX composer)
      4. Content-driven prebuilt autotile detection for ANY WxH >= 6 tiles
         (e.g. non-standard 12x4, 3x3, 4x4, 6x4, 4x6, 8x4, 4x8, 16x4)
      5. Single tile or uniform surface texture -> material-based synthesis
    """
    if sheet.isNull() or tw <= 0 or th <= 0 or w_tiles <= 0 or h_tiles <= 0:
        return PrebuiltLayoutInfo(w_tiles=w_tiles, h_tiles=h_tiles)
    if sheet.format() != QImage.Format.Format_ARGB32:
        sheet = sheet.convertToFormat(QImage.Format.Format_ARGB32)

    if col < 0 or row < 0 or (col + w_tiles) * tw > sheet.width() or (row + h_tiles) * th > sheet.height():
        return PrebuiltLayoutInfo(w_tiles=w_tiles, h_tiles=h_tiles)
    if w_tiles * h_tiles >= 4 and _separate_palettes(sheet, col, row, w_tiles, h_tiles, tw, th):
        return PrebuiltLayoutInfo(layout_kind="mixed_groups", w_tiles=w_tiles, h_tiles=h_tiles)

    # 1. Exact 47-blob 12x4 / 24x8
    ts_scale = detect_tilesetter_12x4_layout(sheet, col, row, w_tiles, h_tiles, tw, th)
    if ts_scale is not None:
        kind = "blob_47_24x8" if ts_scale == 2 else "blob_47_12x4"
        return PrebuiltLayoutInfo(
            layout_kind=kind,
            is_prebuilt=True,
            scale=ts_scale,
            distinct_signatures=47,
            non_empty_tiles=47,
            w_tiles=w_tiles,
            h_tiles=h_tiles,
        )

    # 1b. Transposed 47-blob 4x12
    if detect_tilesetter_4x12_layout(sheet, col, row, w_tiles, h_tiles, tw, th):
        return PrebuiltLayoutInfo(
            layout_kind="blob_47_4x12",
            is_prebuilt=True,
            scale=1,
            distinct_signatures=47,
            non_empty_tiles=47,
            w_tiles=w_tiles,
            h_tiles=h_tiles,
        )

    # 2. 4x4 sub-block with empty hole at (2, 1) (right section of 47-blob, works for hollow walls too)
    if w_tiles == 4 and h_tiles == 4:
        bx, by = col * tw, row * th
        if _cell_is_empty(sheet, bx + 2 * tw, by + 1 * th, tw, th):
            non_empty = sum(
                1
                for lr in range(4)
                for lc in range(4)
                if (lc, lr) != (2, 1)
                and not _cell_is_empty(sheet, bx + lc * tw, by + lr * th, tw, th)
            )
            if non_empty >= 10 and _matches_hole_block(sheet, col, row, tw, th):
                return PrebuiltLayoutInfo(
                    layout_kind="subblock_4x4_hole",
                    is_prebuilt=True,
                    scale=1,
                    distinct_signatures=non_empty,
                    non_empty_tiles=non_empty,
                    w_tiles=w_tiles,
                    h_tiles=h_tiles,
                )

    # 3. Standard 2x3 RPG Maker VX/Ace native autotile block
    if w_tiles == 2 and h_tiles == 3 and _is_vx_ace_2x3_layout(sheet, col, row, tw, th):
        return PrebuiltLayoutInfo(
            layout_kind="rpg_vx_2x3",
            is_prebuilt=False,
            scale=1,
            distinct_signatures=47,
            non_empty_tiles=sum(
                1
                for lr in range(h_tiles)
                for lc in range(w_tiles)
                if not _cell_is_empty(sheet, (col + lc) * tw, (row + lr) * th, tw, th)
            ),
            w_tiles=w_tiles,
            h_tiles=h_tiles,
        )

    # 4. Content-driven prebuilt autotile detection for ANY multi-tile WxH >= 6
    #    (non-standard 12x4 order, 3x3 9-slice, 4x4 16-mask, 6x4, 4x6, 8x4, 4x8, 16x4, etc.)
    total_cells = w_tiles * h_tiles
    if total_cells >= 4:
        max_cols = sheet.width() // tw
        max_rows = sheet.height() // th
        feats: List[TileEdgeFeature] = []
        non_empty_cells: List[Tuple[int, int]] = []
        for lr in range(h_tiles):
            rr = row + lr
            if rr < 0 or rr >= max_rows:
                continue
            for lc in range(w_tiles):
                cc = col + lc
                if cc < 0 or cc >= max_cols:
                    continue
                if not _cell_is_empty(sheet, cc * tw, rr * th, tw, th):
                    non_empty_cells.append((cc, rr))
        if non_empty_cells:
            feats, _ = extract_tile_features_batch(sheet, non_empty_cells, tw, th, compute_compat=False)

        if len(feats) >= 4:
            def _q_edge(val: float) -> int:
                if val < 0.12:
                    return 0
                if val < 0.75:
                    return 1
                return 2

            sigs: Set[Tuple[int, int, int, int]] = set()
            partial_tiles = 0
            for f in feats:
                sig = (
                    _q_edge(f.edge_alpha["N"]),
                    _q_edge(f.edge_alpha["E"]),
                    _q_edge(f.edge_alpha["S"]),
                    _q_edge(f.edge_alpha["W"]),
                )
                sigs.add(sig)
                if f.alpha_ratio < 0.92:
                    partial_tiles += 1

            # A genuine prebuilt autotile grid has multiple distinct edge-connectivity patterns
            # (edges, corners, straights, junctions, caps) — unlike a uniform seamless texture
            # where every tile has the same (2, 2, 2, 2) connectivity.
            if len(sigs) >= min(5, len(feats)) and partial_tiles >= max(3, len(feats) // 3):
                return PrebuiltLayoutInfo(
                    layout_kind="prebuilt_grid",
                    is_prebuilt=True,
                    scale=1,
                    distinct_signatures=len(sigs),
                    non_empty_tiles=len(feats),
                    w_tiles=w_tiles,
                    h_tiles=h_tiles,
                )

    return PrebuiltLayoutInfo(
        layout_kind="single_or_surface",
        is_prebuilt=False,
        scale=1,
        w_tiles=w_tiles,
        h_tiles=h_tiles,
    )


@dataclass
class TileEdgeFeature:
    """Cached multi-band visual signature for a single tile cell."""
    col: int
    row: int
    tw: int
    th: int
    alpha_ratio: float
    mean_rgb: Tuple[float, float, float]
    # Per-direction ("N","E","S","W"): list of (r, g, b, a) bins along edge band
    edge_bins: Dict[str, List[Tuple[float, float, float, float]]]
    edge_alpha: Dict[str, float]
    # Corner alpha ratios ("NW","NE","SE","SW") for inner/outer corner detection
    corner_alpha: Dict[str, float]
    gx: float
    gy: float
    is_empty: bool


@dataclass
class MaterialGroupInfo:
    """Detected coherent material group within a large tileset."""
    group_id: int
    col: int
    row: int
    w_tiles: int
    h_tiles: int
    tile_count: int
    material_type: MaterialType
    orientation: TextureOrientation
    mean_rgb: Tuple[int, int, int]
    label: str
    layout_kind: str = "single_or_surface"
    confidence: float = 0.0
    missing_count: int = 47
    scale: int = 1
    cells: frozenset = frozenset()


@dataclass
class PrebuiltAnalysisResult:
    """Structured result of Prebuilt Tile Analysis on a region or group."""
    variants: List[CustomPathVariant] = field(default_factory=list)
    detected_masks: Set[int] = field(default_factory=set)
    missing_masks: List[int] = field(default_factory=list)
    auto_count: int = 0
    manual_count: int = 0
    locked_count: int = 0
    low_confidence_count: int = 0
    rejected_count: int = 0
    compatibility_links: int = 0
    material_type: MaterialType = MaterialType.ORGANIC
    orientation: TextureOrientation = TextureOrientation.AUTO
    groups: List[MaterialGroupInfo] = field(default_factory=list)
    elapsed_ms: float = 0.0
    cancelled: bool = False


# Bounded LRU cache for tile feature extraction keyed by (cacheKey, tw, th, col, row)
_FEATURE_CACHE: "OrderedDict[Tuple[int, int, int, int, int], TileEdgeFeature]" = OrderedDict()
_FEATURE_CACHE_MAX = 16384
_FEATURE_CACHE_LOCK = Lock()


def _sample_rgba(img: QImage, x: int, y: int) -> Tuple[int, int, int, int]:
    p = img.pixel(x, y)
    return (p >> 16) & 0xFF, (p >> 8) & 0xFF, p & 0xFF, (p >> 24) & 0xFF


def extract_tile_feature(sheet: QImage, col: int, row: int, tw: int, th: int) -> TileEdgeFeature:
    """Extracts and caches a multi-band visual feature for tile (col, row)."""
    ckey = (int(sheet.cacheKey()), tw, th, col, row)
    with _FEATURE_CACHE_LOCK:
        cached = _FEATURE_CACHE.get(ckey)
        if cached is not None:
            _FEATURE_CACHE.move_to_end(ckey)
            return cached

    x0 = col * tw
    y0 = row * th
    step_x = max(1, tw // 12)
    step_y = max(1, th // 12)

    r_sum = g_sum = b_sum = 0.0
    opaque = 0
    total = 0
    for y in range(y0, y0 + th, step_y):
        for x in range(x0, x0 + tw, step_x):
            r, g, b, a = _sample_rgba(sheet, x, y)
            total += 1
            if a > 25:
                opaque += 1
                r_sum += r
                g_sum += g
                b_sum += b

    alpha_ratio = opaque / float(max(1, total))
    is_empty = alpha_ratio < 0.02
    mean_rgb = (
        (r_sum / opaque, g_sum / opaque, b_sum / opaque)
        if opaque > 0
        else (0.0, 0.0, 0.0)
    )

    band = max(2, min(4, min(tw, th) // 6))
    bins_h = max(4, min(8, tw // 3))
    bins_v = max(4, min(8, th // 3))

    def _edge_strip(direction: str) -> Tuple[List[Tuple[float, float, float, float]], float]:
        if is_empty:
            nb = bins_h if direction in ("N", "S") else bins_v
            return [(0.0, 0.0, 0.0, 0.0)] * nb, 0.0
        nb = bins_h if direction in ("N", "S") else bins_v
        out_bins: List[Tuple[float, float, float, float]] = []
        a_total = 0.0
        for bi in range(nb):
            br = bg = bb = ba = 0.0
            cnt = 0
            if direction in ("N", "S"):
                bx0 = x0 + (bi * tw) // nb
                bx1 = max(bx0 + 1, x0 + ((bi + 1) * tw) // nb)
                by0 = y0 if direction == "N" else max(y0, y0 + th - band)
                by1 = min(y0 + th, y0 + band) if direction == "N" else y0 + th
                sx = max(1, (bx1 - bx0) // 3)
                for py in range(by0, by1):
                    for px in range(bx0, bx1, sx):
                        rr, gg, bb_c, aa = _sample_rgba(sheet, px, py)
                        br += rr
                        bg += gg
                        bb += bb_c
                        ba += aa
                        cnt += 1
            else:
                by0 = y0 + (bi * th) // nb
                by1 = max(by0 + 1, y0 + ((bi + 1) * th) // nb)
                bx0 = x0 if direction == "W" else max(x0, x0 + tw - band)
                bx1 = min(x0 + tw, x0 + band) if direction == "W" else x0 + tw
                sy = max(1, (by1 - by0) // 3)
                for py in range(by0, by1, sy):
                    for px in range(bx0, bx1):
                        rr, gg, bb_c, aa = _sample_rgba(sheet, px, py)
                        br += rr
                        bg += gg
                        bb += bb_c
                        ba += aa
                        cnt += 1
            if cnt > 0:
                out_bins.append((br / cnt, bg / cnt, bb / cnt, ba / cnt))
                a_total += (ba / cnt) / 255.0
            else:
                out_bins.append((0.0, 0.0, 0.0, 0.0))
        return out_bins, a_total / float(max(1, nb))

    edge_bins: Dict[str, List[Tuple[float, float, float, float]]] = {}
    edge_alpha: Dict[str, float] = {}
    for d in EDGE_DIRECTIONS:
        eb, ea = _edge_strip(d)
        edge_bins[d] = eb
        edge_alpha[d] = ea

    # Corner alpha ratios (quarter-tile corner patch)
    cw = max(2, tw // 4)
    ch = max(2, th // 4)

    def _patch_alpha(px0: int, py0: int) -> float:
        if is_empty:
            return 0.0
        op = tot = 0
        for py in range(py0, min(y0 + th, py0 + ch), max(1, ch // 4)):
            for px in range(px0, min(x0 + tw, px0 + cw), max(1, cw // 4)):
                tot += 1
                if ((sheet.pixel(px, py) >> 24) & 0xFF) > 25:
                    op += 1
        return op / float(max(1, tot))

    corner_alpha = {
        "NW": _patch_alpha(x0, y0),
        "NE": _patch_alpha(x0 + tw - cw, y0),
        "SE": _patch_alpha(x0 + tw - cw, y0 + th - ch),
        "SW": _patch_alpha(x0, y0 + th - ch),
    }

    gx, gy = (0.0, 0.0) if is_empty else _cell_directional_energy(sheet, x0, y0, tw, th)

    feat = TileEdgeFeature(
        col=col,
        row=row,
        tw=tw,
        th=th,
        alpha_ratio=alpha_ratio,
        mean_rgb=mean_rgb,
        edge_bins=edge_bins,
        edge_alpha=edge_alpha,
        corner_alpha=corner_alpha,
        gx=gx,
        gy=gy,
        is_empty=is_empty,
    )
    with _FEATURE_CACHE_LOCK:
        _FEATURE_CACHE[ckey] = feat
        while len(_FEATURE_CACHE) > _FEATURE_CACHE_MAX:
            _FEATURE_CACHE.popitem(last=False)
    return feat


def extract_tile_features_batch(
    sheet: QImage,
    cells: Sequence[Tuple[int, int]],
    tw: int,
    th: int,
    *,
    compute_compat: bool = False,
) -> Tuple[List[TileEdgeFeature], List[Tuple[int, int, str, float]]]:
    """
    Batch-extracts TileEdgeFeature for all `cells` (using Rust + Rayon when active),
    populating `_FEATURE_CACHE` and optionally computing the all-pairs compatibility
    list `[(i, j, direction, score), ...]` in parallel.
    """
    cell_list = [(int(c), int(r)) for c, r in cells]
    if not cell_list or sheet.isNull() or tw <= 0 or th <= 0:
        return [], []

    native = get_native_module()
    if native is not None and len(cell_list) >= 4:
        ckey_sheet = int(sheet.cacheKey())
        # Check if everything is already cached (only skip native when compute_compat is False)
        if not compute_compat:
            cached_all: List[Optional[TileEdgeFeature]] = []
            missing = False
            with _FEATURE_CACHE_LOCK:
                for c, r in cell_list:
                    hit = _FEATURE_CACHE.get((ckey_sheet, tw, th, c, r))
                    if hit is None:
                        missing = True
                        break
                    cached_all.append(hit)
            if not missing:
                return [f for f in cached_all if f is not None], []

        with OperationTimer("paths_analyze_batch"):
            min_c = min(c for c, _ in cell_list)
            max_c = max(c for c, _ in cell_list)
            min_r = min(r for _, r in cell_list)
            max_r = max(r for _, r in cell_list)
            span_c = max_c - min_c + 1
            span_r = max_r - min_r + 1
            rgba = qimage_to_rgba_bytes(sheet)
            raw_feats, compat_vec = native.analyze_tileset_features_rgba(
                rgba,
                sheet.width(),
                sheet.height(),
                min_c,
                min_r,
                span_c,
                span_r,
                int(tw),
                int(th),
                1 if compute_compat else None,
            )
            by_pos: Dict[Tuple[int, int], TileEdgeFeature] = {}
            with _FEATURE_CACHE_LOCK:
                for rf in raw_feats:
                    col = int(rf["col"])
                    row = int(rf["row"])
                    mrgb = rf["mean_rgb"]
                    feat = TileEdgeFeature(
                        col=col,
                        row=row,
                        tw=int(tw),
                        th=int(th),
                        alpha_ratio=float(rf["alpha_ratio"]),
                        mean_rgb=(float(mrgb[0]), float(mrgb[1]), float(mrgb[2])),
                        edge_bins=dict(rf["edge_bins"]),
                        edge_alpha=dict(rf["edge_alpha"]),
                        corner_alpha=dict(rf["corner_alpha"]),
                        gx=0.0,
                        gy=0.0,
                        is_empty=bool(rf["is_empty"]),
                    )
                    by_pos[(col, row)] = feat
                    _FEATURE_CACHE[(ckey_sheet, tw, th, col, row)] = feat
                while len(_FEATURE_CACHE) > _FEATURE_CACHE_MAX:
                    _FEATURE_CACHE.popitem(last=False)
            feats = [by_pos[pos] for pos in cell_list if pos in by_pos]
            compat_out: List[Tuple[int, int, str, float]] = []
            if compute_compat and compat_vec is not None:
                n = len(raw_feats)
                if n > 0 and len(compat_vec) == n * n:
                    compat_out = [(i // n, i % n, "E", float(v)) for i, v in enumerate(compat_vec)]
            return feats, compat_out

    # Python fallback
    feats = [extract_tile_feature(sheet, c, r, tw, th) for c, r in cell_list]
    compat_out: List[Tuple[int, int, str, float]] = []
    if compute_compat:
        n = len(feats)
        for i in range(n):
            if feats[i].is_empty:
                continue
            for j in range(n):
                if feats[j].is_empty:
                    continue
                for d in ("N", "E", "S", "W"):
                    compat_out.append((i, j, d, compute_edge_compatibility(feats[i], d, feats[j])))
    return feats, compat_out


def compute_edge_compatibility(
    feat_a: TileEdgeFeature,
    direction: str,
    feat_b: TileEdgeFeature,
) -> float:
    """
    Computes multi-band edge compatibility (0.0..1.0) between tile A's `direction`
    edge and tile B's opposite edge with natural pixel-art color tolerance.
    """
    if feat_a.is_empty or feat_b.is_empty:
        return 0.0
    opp = OPPOSITE_EDGE[direction]
    bins_a = feat_a.edge_bins.get(direction, [])
    bins_b = feat_b.edge_bins.get(opp, [])
    if not bins_a or not bins_b or len(bins_a) != len(bins_b):
        return 0.0

    # Alpha continuity across the shared boundary
    alpha_diff_sum = 0.0
    color_diff_sum = 0.0
    opaque_bins = 0
    for (r1, g1, b1, a1), (r2, g2, b2, a2) in zip(bins_a, bins_b):
        alpha_diff_sum += abs(a1 - a2) / 255.0
        if a1 > 40 and a2 > 40:
            opaque_bins += 1
            # Perceptual RGB distance normalized to 0..1 with pixel-art tolerance
            dr = (r1 - r2) / 255.0
            dg = (g1 - g2) / 255.0
            db = (b1 - b2) / 255.0
            dist = math.sqrt(0.30 * dr * dr + 0.59 * dg * dg + 0.11 * db * db)
            color_diff_sum += dist

    n = float(len(bins_a))
    alpha_score = max(0.0, 1.0 - (alpha_diff_sum / n) * 1.35)
    if opaque_bins == 0:
        # Both edges are transparent -> compatible empty border, NOT a material connection
        return 0.25 * alpha_score

    mean_color_dist = color_diff_sum / float(opaque_bins)
    # Natural pixel-art tolerance: dist <= 0.12 is nearly seamless
    color_score = max(0.0, 1.0 - max(0.0, mean_color_dist - 0.04) * 2.4)
    coverage_bonus = min(1.0, opaque_bins / max(1.0, n * 0.6))
    return round(max(0.0, min(1.0, (0.45 * alpha_score + 0.55 * color_score) * (0.65 + 0.35 * coverage_bonus))), 3)


def count_unmatched_connections(tiles: Sequence[Tuple[int, TileEdgeFeature]]) -> int:
    """Count open variant edges for which no opposite opening matches graphically."""
    directions = (("N", MASK_N, MASK_S), ("E", MASK_E, MASK_W),
                  ("S", MASK_S, MASK_N), ("W", MASK_W, MASK_E))
    unmatched = 0
    for side, bit, opposite in directions:
        neighbors = [feature for mask, feature in tiles if mask & opposite]
        for mask, feature in tiles:
            if mask & bit and not any(compute_edge_compatibility(feature, side, other) >= 0.48
                                      for other in neighbors):
                unmatched += 1
    return unmatched


def detect_material_groups(
    sheet: QImage,
    tw: int,
    th: int,
    max_groups: int = 128,
    progress_callback: Optional[Callable[[int, int], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> List[MaterialGroupInfo]:
    """
    Fast O(W*H) automatic material grouping via grid connected components.
    Isolates independent materials in large PNG tilesets without
    merging unrelated materials that merely share a similar color.
    """
    if sheet.isNull() or tw <= 0 or th <= 0:
        return []
    if sheet.format() != QImage.Format.Format_ARGB32:
        sheet = sheet.convertToFormat(QImage.Format.Format_ARGB32)

    cols = sheet.width() // tw
    rows = sheet.height() // th
    if cols <= 0 or rows <= 0:
        return []

    # Step 1: fast occupancy scan (center + 4 sample points per cell)
    occupied: Set[Tuple[int, int]] = set()
    sx_pts = (tw // 4, tw // 2, (3 * tw) // 4)
    sy_pts = (th // 4, th // 2, (3 * th) // 4)
    for r in range(rows):
        if cancel_check and cancel_check():
            return []
        if progress_callback and (r % 8 == 0):
            progress_callback(r, rows)
        y0 = r * th
        for c in range(cols):
            x0 = c * tw
            found = False
            for py in sy_pts:
                for px in sx_pts:
                    if ((sheet.pixel(x0 + px, y0 + py) >> 24) & 0xFF) > 25:
                        found = True
                        break
                if found:
                    break
            if found:
                occupied.add((c, r))

    # Step 2: 4-connected components on grid (with bridge tolerance of 1 tile only inside same bbox? No — strict 4-conn keeps separate blocks cleanly isolated, then merge tiny 1-col detached caps adjacent within 1 empty col if same row span!)
    visited: Set[Tuple[int, int]] = set()
    raw_comps: List[List[Tuple[int, int]]] = []
    for cell in sorted(occupied):
        if cell in visited:
            continue
        q = deque([cell])
        visited.add(cell)
        comp: List[Tuple[int, int]] = []
        while q:
            cx, cy = q.popleft()
            comp.append((cx, cy))
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nb = (cx + dx, cy + dy)
                if nb in occupied and nb not in visited:
                    visited.add(nb)
                    q.append(nb)
        raw_comps.append(comp)

    # Sort components top-to-bottom, left-to-right and build MaterialGroupInfo
    raw_comps.sort(key=lambda pts: (min(p[1] for p in pts), min(p[0] for p in pts)))
    groups: List[MaterialGroupInfo] = []
    for idx, comp in enumerate(raw_comps[:max_groups]):
        if cancel_check and cancel_check():
            break
        min_c = min(p[0] for p in comp)
        max_c = max(p[0] for p in comp)
        min_r = min(p[1] for p in comp)
        max_r = max(p[1] for p in comp)
        gw = max_c - min_c + 1
        gh = max_r - min_r + 1
        # Fast O(1) material preview using a bounded 4x4 sub-sample (keeps 5941-tile sheets < 150ms)
        sample_w = min(gw, 4)
        sample_h = min(gh, 4)
        mat = analyze_material_properties(sheet, min_c, min_r, sample_w, sample_h, tw, th)
        sample_feat = extract_tile_feature(sheet, comp[len(comp) // 2][0], comp[len(comp) // 2][1], tw, th)
        rgb = tuple(int(round(v)) for v in sample_feat.mean_rgb)
        groups.append(
            MaterialGroupInfo(
                group_id=idx + 1,
                col=min_c,
                row=min_r,
                w_tiles=gw,
                h_tiles=gh,
                tile_count=len(comp),
                cells=frozenset(comp),
                material_type=MaterialType.AUTO,
                orientation=mat.orientation,
                mean_rgb=(rgb[0], rgb[1], rgb[2]),
                label=f"#{idx + 1} [{min_c},{min_r}] {gw}×{gh} ({len(comp)})",
            )
        )

    if progress_callback:
        progress_callback(rows, rows)
    return groups


def _classify_mask_role(mask: int) -> str:
    c = canonicalize_blob_mask(mask)
    if c == 255:
        return "center"
    if c == 0:
        return "isolated"
    card = c & (MASK_N | MASK_E | MASK_S | MASK_W)
    if card == (MASK_N | MASK_E | MASK_S | MASK_W):
        return "cross"
    if card in (MASK_W | MASK_E,):
        return "straight_h"
    if card in (MASK_N | MASK_S,):
        return "straight_v"
    if card in (MASK_N, MASK_E, MASK_S, MASK_W):
        return "cap"
    if card in (MASK_E | MASK_S, MASK_W | MASK_S, MASK_N | MASK_E, MASK_N | MASK_W):
        return "corner"
    if card in (
        MASK_W | MASK_E | MASK_S,
        MASK_W | MASK_E | MASK_N,
        MASK_N | MASK_S | MASK_E,
        MASK_N | MASK_S | MASK_W,
    ):
        return "t_junction"
    return "edge"


def analyze_prebuilt_region(
    sheet: QImage,
    source_asset_id: str,
    col: int,
    row: int,
    w_tiles: int,
    h_tiles: int,
    tw: int,
    th: int,
    existing_variants: Optional[Sequence[CustomPathVariant]] = None,
    reanalyze_unassigned_only: bool = False,
    material_override: Optional[MaterialType] = None,
    max_variants_per_mask: int = 4,
    progress_callback: Optional[Callable[[int, int], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
    allowed_cells: Optional[frozenset] = None,
) -> PrebuiltAnalysisResult:
    """
    Analyzes a selected WxH region (or entire detected material group) of
    prebuilt tiles and maps original untouched tiles to 4-way/8-way autotile
    masks with weighted randomization and locked-variant preservation.
    """
    t0 = time.perf_counter()
    if sheet.isNull() or tw <= 0 or th <= 0:
        return PrebuiltAnalysisResult()
    if sheet.format() != QImage.Format.Format_ARGB32:
        sheet = sheet.convertToFormat(QImage.Format.Format_ARGB32)

    max_cols = sheet.width() // tw
    max_rows = sheet.height() // th
    c0 = max(0, min(col, max_cols - 1))
    r0 = max(0, min(row, max_rows - 1))
    w_t = max(1, min(w_tiles, max_cols - c0))
    h_t = max(1, min(h_tiles, max_rows - r0))

    # Preserve locked or manual variants
    preserved: List[CustomPathVariant] = []
    locked_masks: Set[int] = set()
    assigned_masks: Set[int] = set()
    for v in (existing_variants or []):
        if v.locked or v.origin == "manual" or reanalyze_unassigned_only:
            preserved.append(v.clone())
            assigned_masks.add(v.mask)
            if v.locked or v.origin == "manual":
                locked_masks.add(v.mask)

    # Fast material classification (bounded to 6x6 sample for large selections)
    mat_info = analyze_material_properties(sheet, c0, r0, min(w_t, 6), min(h_t, 6), tw, th)
    mat_type = (
        material_override
        if material_override is not None and material_override != MaterialType.AUTO
        else MaterialType.AUTO
    )
    use_4way_linear = (mat_info.has_linear_connections if material_override in (None, MaterialType.AUTO)
                       else material_override == MaterialType.FENCE)

    # Fast path: exact deterministic 47-blob Tilesetter 12x4 (scale=1) or 24x8 (scale=2) layout!
    ts_scale = detect_tilesetter_12x4_layout(sheet, c0, r0, w_t, h_t, tw, th)
    if ts_scale is not None and allowed_cells is None:
        cell_w = tw * ts_scale
        cell_h = th * ts_scale
        auto_variants: List[CustomPathVariant] = []
        for lr in range(4):
            for lc in range(12):
                mask_val = TILESETTER_12X4_GRID[lr][lc]
                if mask_val is None:
                    continue
                if mask_val in locked_masks:
                    continue
                if reanalyze_unassigned_only and mask_val in assigned_masks:
                    continue
                src_c = c0 + lc * ts_scale
                src_r = r0 + lr * ts_scale
                if _empty_variant(sheet, src_c * tw, src_r * th, cell_w, cell_h, mask_val):
                    continue
                role = _classify_mask_role(mask_val)
                auto_variants.append(
                    CustomPathVariant(
                        mask=mask_val,
                        source_asset_id=source_asset_id,
                        source_col=src_c,
                        source_row=src_r,
                        width_tiles=1,
                        height_tiles=1,
                        priority=30,
                        weight=1.0,
                        name=f"47-Blob [{role}] ({src_c},{src_r})",
                        source_rect=(src_c * tw, src_r * th, cell_w, cell_h),
                        role=role,
                        surface_width_px=cell_w,
                        surface_width_tiles=1,
                        edge_type="prebuilt_47",
                        allow_connections=True,
                        locked=False,
                        origin="auto",
                    )
                )
        final_variants = preserved + auto_variants
        detected_masks = {v.mask for v in final_variants if v.mask >= 0}
        missing_masks = [m for m in ALL_CANONICAL_47 if m not in detected_masks]
        return PrebuiltAnalysisResult(
            variants=final_variants,
            detected_masks=detected_masks,
            missing_masks=missing_masks,
            auto_count=sum(1 for v in final_variants if v.origin == "auto"),
            manual_count=sum(1 for v in final_variants if v.origin != "auto"),
            locked_count=sum(1 for v in final_variants if v.locked),
            compatibility_links=len(auto_variants) * 4,
            material_type=mat_type,
            orientation=mat_info.orientation,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            cancelled=False,
        )

    # Fast path 1b: transposed 47-blob 4x12 layout
    if allowed_cells is None and detect_tilesetter_4x12_layout(sheet, c0, r0, w_t, h_t, tw, th):
        auto_variants_4x12: List[CustomPathVariant] = []
        for lr in range(12):
            for lc in range(4):
                mask_val = TILESETTER_12X4_GRID[lc][lr]
                if mask_val is None:
                    continue
                if mask_val in locked_masks:
                    continue
                if reanalyze_unassigned_only and mask_val in assigned_masks:
                    continue
                src_c, src_r = c0 + lc, r0 + lr
                if _empty_variant(sheet, src_c * tw, src_r * th, tw, th, mask_val):
                    continue
                role = _classify_mask_role(mask_val)
                auto_variants_4x12.append(
                    CustomPathVariant(
                        mask=mask_val,
                        source_asset_id=source_asset_id,
                        source_col=src_c,
                        source_row=src_r,
                        width_tiles=1,
                        height_tiles=1,
                        priority=30,
                        weight=1.0,
                        name=f"47-Blob 4×12 [{role}] ({src_c},{src_r})",
                        source_rect=(src_c * tw, src_r * th, tw, th),
                        role=role,
                        surface_width_px=tw,
                        surface_width_tiles=1,
                        edge_type="prebuilt_47",
                        allow_connections=True,
                        locked=False,
                        origin="auto",
                    )
                )
        final_variants = preserved + auto_variants_4x12
        detected_masks = {v.mask for v in final_variants if v.mask >= 0}
        missing_masks = [m for m in ALL_CANONICAL_47 if m not in detected_masks]
        return PrebuiltAnalysisResult(
            variants=final_variants,
            detected_masks=detected_masks,
            missing_masks=missing_masks,
            auto_count=sum(1 for v in final_variants if v.origin == "auto"),
            manual_count=sum(1 for v in final_variants if v.origin != "auto"),
            locked_count=sum(1 for v in final_variants if v.locked),
            compatibility_links=len(auto_variants_4x12) * 4,
            material_type=mat_type,
            orientation=mat_info.orientation,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            cancelled=False,
        )

    # Fast path 2: 4x4 sub-block with empty hole at (2, 1) (right section of 47-blob PNG)
    if allowed_cells is None and w_t == 4 and h_t == 4 and not _separate_palettes(sheet, c0, r0, w_t, h_t, tw, th):
        bx, by = c0 * tw, r0 * th
        if _cell_is_empty(sheet, bx + 2 * tw, by + 1 * th, tw, th):
            non_empty_4x4 = sum(
                1
                for lr in range(4)
                for lc in range(4)
                if (lc, lr) != (2, 1)
                and not _cell_is_empty(sheet, bx + lc * tw, by + lr * th, tw, th)
            )
            if non_empty_4x4 >= 10 and _matches_hole_block(sheet, c0, r0, tw, th):
                auto_variants_4x4: List[CustomPathVariant] = []
                for lr in range(4):
                    for lc in range(4):
                        mask_val = SUBBLOCK_4X4_HOLE_GRID[lr][lc]
                        if mask_val is None:
                            continue
                        if mask_val in locked_masks:
                            continue
                        if reanalyze_unassigned_only and mask_val in assigned_masks:
                            continue
                        src_c, src_r = c0 + lc, r0 + lr
                        if _empty_variant(sheet, src_c * tw, src_r * th, tw, th, mask_val):
                            continue
                        role = _classify_mask_role(mask_val)
                        auto_variants_4x4.append(
                            CustomPathVariant(
                                mask=mask_val,
                                source_asset_id=source_asset_id,
                                source_col=src_c,
                                source_row=src_r,
                                width_tiles=1,
                                height_tiles=1,
                                priority=30,
                                weight=1.0,
                                name=f"4x4-Prebuilt [{role}] ({src_c},{src_r})",
                                source_rect=(src_c * tw, src_r * th, tw, th),
                                role=role,
                                surface_width_px=tw,
                                surface_width_tiles=1,
                                edge_type="prebuilt_4x4",
                                allow_connections=True,
                                locked=False,
                                origin="auto",
                            )
                        )
                if auto_variants_4x4:
                    final_variants = preserved + auto_variants_4x4
                    detected_masks = {v.mask for v in final_variants if v.mask >= 0}
                    missing_masks = [m for m in ALL_CANONICAL_47 if m not in detected_masks]
                    return PrebuiltAnalysisResult(
                        variants=final_variants,
                        detected_masks=detected_masks,
                        missing_masks=missing_masks,
                        auto_count=sum(1 for v in final_variants if v.origin == "auto"),
                        manual_count=sum(1 for v in final_variants if v.origin != "auto"),
                        locked_count=sum(1 for v in final_variants if v.locked),
                        compatibility_links=len(auto_variants_4x4) * 4,
                        material_type=mat_type,
                        orientation=mat_info.orientation,
                        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                        cancelled=False,
                    )

    # Step 1: Extract features for all non-empty tiles in the region (batch-accelerated in Rust+Rayon)
    features: Dict[Tuple[int, int], TileEdgeFeature] = {}
    region_cells: List[Tuple[int, int]] = []
    for dr in range(h_t):
        for dc in range(w_t):
            tc, tr_r = c0 + dc, r0 + dr
            if allowed_cells is not None and (tc, tr_r) not in allowed_cells:
                continue
            region_cells.append((tc, tr_r))
    if cancel_check and cancel_check():
        return PrebuiltAnalysisResult(variants=preserved, cancelled=True)
    batch_feats, _ = extract_tile_features_batch(sheet, region_cells, tw, th, compute_compat=False)
    for feat in batch_feats:
        if not feat.is_empty:
            features[(feat.col, feat.row)] = feat
    if progress_callback:
        progress_callback(len(region_cells), max(1, w_t * h_t))

    if not features:
        return PrebuiltAnalysisResult(
            variants=preserved,
            detected_masks=assigned_masks,
            missing_masks=[m for m in ALL_CANONICAL_47 if m not in assigned_masks],
            material_type=mat_type,
            orientation=mat_info.orientation,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        )

    # Step 1b: Material coherence clustering inside the selected region.
    # If the selection accidentally spans multiple independent materials (e.g. flowers + stone),
    # isolate the primary coherent material cluster and reject foreign tiles instead of mixing them.
    rejected_count = 0
    if len(features) > 1:
        dir_step = {"N": (0, -1), "E": (1, 0), "S": (0, 1), "W": (-1, 0)}
        seen_c: Set[Tuple[int, int]] = set()
        clusters: List[List[Tuple[int, int]]] = []
        for start_pt in sorted(features.keys()):
            if start_pt in seen_c:
                continue
            comp: List[Tuple[int, int]] = []
            stack = [start_pt]
            seen_c.add(start_pt)
            while stack:
                px, py = stack.pop()
                comp.append((px, py))
                f_cur = features[(px, py)]
                for d_name, (dx, dy) in dir_step.items():
                    nb_pt = (px + dx, py + dy)
                    if nb_pt in seen_c or nb_pt not in features:
                        continue
                    f_nb = features[nb_pt]
                    rgb_dist = (
                        abs(f_cur.mean_rgb[0] - f_nb.mean_rgb[0])
                        + abs(f_cur.mean_rgb[1] - f_nb.mean_rgb[1])
                        + abs(f_cur.mean_rgb[2] - f_nb.mean_rgb[2])
                    )
                    edge_c = compute_edge_compatibility(f_cur, d_name, f_nb)
                    if rgb_dist <= 115.0 and (edge_c >= 0.38 or (f_cur.alpha_ratio < 0.45 and f_nb.alpha_ratio < 0.45)):
                        seen_c.add(nb_pt)
                        stack.append(nb_pt)
            clusters.append(comp)

        if len(clusters) > 1:
            # Prefer cluster anchored at top-left selection origin if substantial; otherwise largest cluster
            clusters.sort(key=lambda cl: (-len(cl), min(p[1] for p in cl), min(p[0] for p in cl)))
            anchor_cluster = next(
                (cl for cl in clusters if (c0, r0) in cl and len(cl) >= max(4, len(clusters[0]) // 2)),
                clusters[0],
            )
            keep_set = set(anchor_cluster)
            rejected_count = len(features) - len(keep_set)
            features = {pt: f for pt, f in features.items() if pt in keep_set}

    # Determine whether this material uses alpha-bordered edges or opaque borders
    avg_alpha = sum(f.alpha_ratio for f in features.values()) / float(len(features))
    has_transparent_edges = avg_alpha < 0.94

    # Step 2: Determine open edges & canonical mask for each non-empty tile
    dir_deltas = {
        "N": (0, -1, MASK_N),
        "E": (1, 0, MASK_E),
        "S": (0, 1, MASK_S),
        "W": (-1, 0, MASK_W),
    }
    diag_deltas = {
        "NW": (-1, -1, MASK_NW, MASK_N | MASK_W),
        "NE": (1, -1, MASK_NE, MASK_N | MASK_E),
        "SE": (1, 1, MASK_SE, MASK_S | MASK_E),
        "SW": (-1, 1, MASK_SW, MASK_S | MASK_W),
    }

    # Precompute neighbor compatibility links inside the region
    compat_links = 0
    tile_candidates: Dict[int, List[Tuple[float, TileEdgeFeature]]] = {}

    # For transparent, unordered Wang pieces, match an exposed opening
    # against an opposite edge from the same coherent group.
    opposite_edges = {
        side: [candidate for candidate in features.values()
               if candidate.edge_alpha[OPPOSITE_EDGE[side]] >= 0.25]
        for side in dir_deltas
    } if has_transparent_edges else {}

    for (tc, tr_r), feat in features.items():
        if cancel_check and cancel_check():
            return PrebuiltAnalysisResult(variants=preserved, cancelled=True)

        mask = 0
        edge_scores: List[float] = []

        unordered_edges = False
        for d, (dx, dy, bit) in dir_deltas.items():
            neighbor = features.get((tc + dx, tr_r + dy))
            if has_transparent_edges and feat.edge_alpha[d] < 0.25:
                continue
            score = compute_edge_compatibility(feat, d, neighbor) if neighbor is not None else 0
            if score < 0.48 and has_transparent_edges:
                for other in opposite_edges[d]:
                    if other is feat:
                        continue
                    candidate_score = compute_edge_compatibility(feat, d, other)
                    if candidate_score >= 0.80:
                        score = candidate_score
                        unordered_edges = True
                        break
            if score >= 0.48:
                mask |= bit
                edge_scores.append(score)
                compat_links += 1

        # Diagonal corners (only for non-fence surfaces)
        if not use_4way_linear:
            for dk, (dx, dy, dbit, req_cards) in diag_deltas.items():
                if (mask & req_cards) == req_cards:
                    dnb = features.get((tc + dx, tr_r + dy))
                    ca = feat.corner_alpha[dk]
                    if (dnb is not None or unordered_edges) and (not has_transparent_edges or ca >= 0.35):
                        mask |= dbit
                    elif dnb is None and not has_transparent_edges and ca >= 0.70:
                        # Opaque sheet without empty hole cell on diagonal
                        pass

        if not edge_scores and any(alpha >= 0.25 for alpha in feat.edge_alpha.values()):
            rejected_count += 1
            continue
        c_mask = canonicalize_blob_mask(mask)
        score = (
            (sum(edge_scores) / len(edge_scores))
            if edge_scores
            else (0.65 + 0.35 * feat.alpha_ratio)
        )

        # For 4-way linear/fence structures, expand cardinal mask to matching 8-way canonical masks
        target_masks = (
            CARDINAL_TO_BLOB_MASKS.get(c_mask & (MASK_N | MASK_E | MASK_S | MASK_W), [c_mask])
            if use_4way_linear
            else [c_mask]
        )
        for tm in target_masks:
            tile_candidates.setdefault(tm, []).append((score, feat))

    # Step 3: Build CustomPathVariants (preserving locked/manual overrides!)
    auto_variants: List[CustomPathVariant] = []
    min_accept_score = 0.45
    for mask, cands in sorted(tile_candidates.items()):
        if mask in locked_masks:
            continue
        if reanalyze_unassigned_only and mask in assigned_masks:
            continue

        # Filter out low-compatibility candidates rather than forcing wrong tiles into masks
        valid_cands = [(sc, ft) for (sc, ft) in cands if sc >= min_accept_score]
        if not valid_cands:
            rejected_count += len(cands)
            continue

        # Sort highest-compatibility tiles first and keep up to max_variants_per_mask
        valid_cands.sort(key=lambda item: (-item[0], item[1].row, item[1].col))
        role = _classify_mask_role(mask)
        for rank, (score, feat) in enumerate(valid_cands[:max_variants_per_mask]):
            weight = round(max(0.25, score * (1.0 - 0.1 * rank)), 2)
            conf = round(max(0.0, min(1.0, score)), 2)
            v = CustomPathVariant(
                mask=mask,
                source_asset_id=source_asset_id,
                source_col=feat.col,
                source_row=feat.row,
                width_tiles=1,
                height_tiles=1,
                priority=20,  # Overrides synthesized fallback non-destructively
                weight=weight,
                name=f"Auto [{role}] ({feat.col},{feat.row})",
                source_rect=(feat.col * tw, feat.row * th, tw, th),
                role=role,
                surface_width_px=tw,
                surface_width_tiles=1,
                edge_type="prebuilt",
                allow_connections=True,
                locked=False,
                origin="auto",
                confidence=conf,
            )
            auto_variants.append(v)

    final_variants = preserved + auto_variants
    detected_masks = {v.mask for v in final_variants if v.mask >= 0}
    missing_masks = [m for m in ALL_CANONICAL_47 if m not in detected_masks]
    low_conf = sum(1 for v in final_variants if v.origin == "auto" and v.confidence < 0.65)

    return PrebuiltAnalysisResult(
        variants=final_variants,
        detected_masks=detected_masks,
        missing_masks=missing_masks,
        auto_count=sum(1 for v in final_variants if v.origin == "auto"),
        manual_count=sum(1 for v in final_variants if v.origin != "auto"),
        locked_count=sum(1 for v in final_variants if v.locked),
        low_confidence_count=low_conf,
        rejected_count=rejected_count,
        compatibility_links=compat_links,
        material_type=mat_type,
        orientation=mat_info.orientation,
        elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        cancelled=False,
    )


def detect_sheet_material_groups(
    sheet: QImage,
    tw: int,
    th: int,
    max_groups: int = 64,
    progress_callback: Optional[Callable[[int, int], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> List[MaterialGroupInfo]:
    """
    Staged sheet-wide Auto-Analyze pipeline:
      1. Analyze sheet structure (full-cell emptiness map).
      2. Detect exact 47-blob 12x4 / 24x8 blocks (coherence-verified).
      3. Cluster remaining non-empty tiles into independent material groups using
         spatial gaps, palette similarity, AND edge-compatibility (splitting even
         touching incompatible materials).
      4. Detect layout organization, material type, confidence, and missing-mask count
         for each independent group without mixing them.
    """
    if sheet.isNull() or tw <= 0 or th <= 0:
        return []
    if sheet.format() != QImage.Format.Format_ARGB32:
        sheet = sheet.convertToFormat(QImage.Format.Format_ARGB32)

    cols = sheet.width() // tw
    rows = sheet.height() // th
    if cols <= 0 or rows <= 0:
        return []

    groups: List[MaterialGroupInfo] = []
    claimed: Set[Tuple[int, int]] = set()

    # Stage 1 & 2a: Exact coherence-verified 47-blob blocks (12x4 or 24x8)
    ts_blocks = detect_tilesetter_blocks_in_sheet(sheet, tw, th)
    for bc, br, bw, bh, bscale in ts_blocks:
        if cancel_check and cancel_check():
            return groups
        for rr in range(br, br + bh):
            for cc in range(bc, bc + bw):
                claimed.add((cc, rr))
        mat = analyze_material_properties(sheet, bc, br, min(bw, 6), min(bh, 4), tw, th)
        # Sample representative non-empty tile for RGB
        sample_rgb = (128, 128, 128)
        for lr in range(bh):
            found_rgb = False
            for lc in range(bw):
                if not _cell_is_empty(sheet, (bc + lc) * tw, (br + lr) * th, tw, th):
                    f = extract_tile_feature(sheet, bc + lc, br + lr, tw, th)
                    sample_rgb = (int(round(f.mean_rgb[0])), int(round(f.mean_rgb[1])), int(round(f.mean_rgb[2])))
                    found_rgb = True
                    break
            if found_rgb:
                break
        layout_kind = "blob_47_24x8" if bscale == 2 else "blob_47_12x4"
        cw, ch = tw * bscale, th * bscale
        count = sum(mask is not None and not _empty_variant(sheet, bc * tw + x * cw, br * th + y * ch, cw, ch, mask)
                    for y, masks in enumerate(TILESETTER_12X4_GRID) for x, mask in enumerate(masks))
        groups.append(
            MaterialGroupInfo(
                group_id=0,
                col=bc,
                row=br,
                w_tiles=bw,
                h_tiles=bh,
                tile_count=count,
                material_type=MaterialType.AUTO,
                orientation=mat.orientation,
                mean_rgb=sample_rgb,
                label="",
                layout_kind=layout_kind,
                confidence=0.98,
                missing_count=47 - count,
                scale=bscale,
            )
        )

    # Stage 2b: Remaining non-empty tiles clustered by spatial + palette + edge compatibility
    rem_feats: Dict[Tuple[int, int], TileEdgeFeature] = {}
    for r in range(rows):
        if cancel_check and cancel_check():
            return groups
        for c in range(cols):
            if (c, r) in claimed:
                continue
            if not _cell_is_empty(sheet, c * tw, r * th, tw, th):
                rem_feats[(c, r)] = extract_tile_feature(sheet, c, r, tw, th)
        if progress_callback:
            progress_callback(r + 1, rows)

    dir_step = {"N": (0, -1), "E": (1, 0), "S": (0, 1), "W": (-1, 0)}
    visited: Set[Tuple[int, int]] = set()
    for pt in sorted(rem_feats.keys()):
        if pt in visited:
            continue
        if cancel_check and cancel_check():
            return groups
        comp: List[Tuple[int, int]] = []
        queue = [pt]
        visited.add(pt)
        while queue:
            cx, cy = queue.pop()
            comp.append((cx, cy))
            f1 = rem_feats[(cx, cy)]
            for d_name, (dx, dy) in dir_step.items():
                nb = (cx + dx, cy + dy)
                if nb in visited or nb not in rem_feats:
                    continue
                f2 = rem_feats[nb]
                rgb_dist = (
                    abs(f1.mean_rgb[0] - f2.mean_rgb[0])
                    + abs(f1.mean_rgb[1] - f2.mean_rgb[1])
                    + abs(f1.mean_rgb[2] - f2.mean_rgb[2])
                )
                edge_c = compute_edge_compatibility(f1, d_name, f2)
                if rgb_dist <= 110.0 and (edge_c >= 0.42 or (f1.alpha_ratio < 0.45 and f2.alpha_ratio < 0.45)):
                    visited.add(nb)
                    queue.append(nb)

        if len(comp) < 2:
            continue
        min_c = min(p[0] for p in comp)
        max_c = max(p[0] for p in comp)
        min_r = min(p[1] for p in comp)
        max_r = max(p[1] for p in comp)
        gw = max_c - min_c + 1
        gh = max_r - min_r + 1
        lo = detect_prebuilt_layout_organization(sheet, min_c, min_r, gw, gh, tw, th)
        mat = analyze_material_properties(sheet, min_c, min_r, min(gw, 6), min(gh, 6), tw, th)
        mid_f = rem_feats[comp[len(comp) // 2]]
        rgb = (int(round(mid_f.mean_rgb[0])), int(round(mid_f.mean_rgb[1])), int(round(mid_f.mean_rgb[2])))

        if lo.layout_kind in ("blob_47_12x4", "blob_47_24x8", "blob_47_4x12"):
            conf, missing = 0.96, 0
        elif lo.layout_kind == "subblock_4x4_hole":
            conf, missing = 0.90, 32
        elif lo.layout_kind == "rpg_vx_2x3":
            conf, missing = 0.92, 0
        elif lo.layout_kind == "prebuilt_grid":
            conf = round(min(0.88, 0.55 + 0.03 * lo.distinct_signatures), 2)
            missing = max(0, 47 - min(47, len(comp)))
        else:
            conf, missing = 0.65, max(0, 47 - min(47, len(comp)))

        groups.append(
            MaterialGroupInfo(
                group_id=0,
                col=min_c,
                row=min_r,
                w_tiles=gw,
                h_tiles=gh,
                tile_count=len(comp),
                cells=frozenset(comp),
                material_type=MaterialType.AUTO,
                orientation=mat.orientation,
                mean_rgb=rgb,
                label="",
                layout_kind=lo.layout_kind,
                confidence=conf,
                missing_count=missing,
                scale=lo.scale,
            )
        )

    groups.sort(key=lambda g: (g.row, g.col))
    groups = groups[:max_groups]
    for idx, g in enumerate(groups, 1):
        g.group_id = idx
        g.label = (
            f"#{idx} [{g.col},{g.row}] {g.w_tiles}×{g.h_tiles} "
            f"({g.layout_kind})"
        )
    return groups
