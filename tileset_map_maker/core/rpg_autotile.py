# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
import time
import uuid
from enum import Enum
from typing import Dict, List, Optional, Tuple, Any

from PyQt6.QtCore import Qt, QRect
from PyQt6.QtGui import QImage, QPixmap, QPainter, QColor

from ..models.autotile import (
    MASK_N,
    MASK_NE,
    MASK_E,
    MASK_SE,
    MASK_S,
    MASK_SW,
    MASK_W,
    MASK_NW,
    canonicalize_blob_mask,
    deterministic_cell_hash,
)
from .paths.models import (
    VARIANT_ROLES,
    CustomPathVariant,
)
from .localization import tr as _tr


class AutotileFormat(str, Enum):
    VX_ACE_2X3  = "vx_ace_2x3"   # Standard RPG Maker VX / VX Ace / MV / MZ ground autotile (2x3 full tiles = 4x6 half-tiles)
    XP_3X4      = "xp_3x4"       # RPG Maker XP autotile (3x4 full tiles = 6x8 half-tiles)
    WANG_47     = "wang_47"      # Pre-assembled 47-blob Wang tilesheet
    SIMPLE_3X3  = "simple_3x3"   # 3x3 tilesheet (9 full tiles)
    BLOCK_2X2   = "block_2x2"    # 2x2 tilesheet (4 full tiles: corners/edges/center)


# ==============================================================================
# SUB-TILE (QUADRANT) STATES
# ==============================================================================
# Each quadrant (TL, TR, BL, BR) has only 5 possible geometric states:
QUAD_OUTER_CORNER = 0   # Neither cardinal neighbor is present
QUAD_EDGE_H       = 1   # Horizontal neighbor is present, vertical is not
QUAD_EDGE_V       = 2   # Vertical neighbor is present, horizontal is not
QUAD_INNER_CORNER = 3   # Both cardinal neighbors are present, but diagonal is NOT
QUAD_CENTER       = 4   # Both cardinal neighbors and the diagonal are present


def resolve_quadrant_states(
    has_n: bool, has_s: bool, has_w: bool, has_e: bool,
    has_nw: bool, has_ne: bool, has_sw: bool, has_se: bool,
) -> Tuple[int, int, int, int]:
    """
    Computes the 5-state representation for each of the 4 quadrants (TL, TR, BL, BR).
    This is the core mathematical engine of RPG Maker Autotiles.
    """
    # 1. Top-Left (TL)
    if not has_n and not has_w:
        tl = QUAD_OUTER_CORNER
    elif has_w and not has_n:
        tl = QUAD_EDGE_H
    elif has_n and not has_w:
        tl = QUAD_EDGE_V
    elif not has_nw:
        tl = QUAD_INNER_CORNER
    else:
        tl = QUAD_CENTER

    # 2. Top-Right (TR)
    if not has_n and not has_e:
        tr = QUAD_OUTER_CORNER
    elif has_e and not has_n:
        tr = QUAD_EDGE_H
    elif has_n and not has_e:
        tr = QUAD_EDGE_V
    elif not has_ne:
        tr = QUAD_INNER_CORNER
    else:
        tr = QUAD_CENTER

    # 3. Bottom-Left (BL)
    if not has_s and not has_w:
        bl = QUAD_OUTER_CORNER
    elif has_w and not has_s:
        bl = QUAD_EDGE_H
    elif has_s and not has_w:
        bl = QUAD_EDGE_V
    elif not has_sw:
        bl = QUAD_INNER_CORNER
    else:
        bl = QUAD_CENTER

    # 4. Bottom-Right (BR)
    if not has_s and not has_e:
        br = QUAD_OUTER_CORNER
    elif has_e and not has_s:
        br = QUAD_EDGE_H
    elif has_s and not has_e:
        br = QUAD_EDGE_V
    elif not has_se:
        br = QUAD_INNER_CORNER
    else:
        br = QUAD_CENTER

    return (tl, tr, bl, br)


def mask_to_quadrant_states(mask: int) -> Tuple[int, int, int, int]:
    """Converts an 8-neighbor bitmask (0..255) to 4 quadrant states."""
    c_mask = canonicalize_blob_mask(mask)
    return resolve_quadrant_states(
        has_n=bool(c_mask & MASK_N),
        has_s=bool(c_mask & MASK_S),
        has_w=bool(c_mask & MASK_W),
        has_e=bool(c_mask & MASK_E),
        has_nw=bool(c_mask & MASK_NW),
        has_ne=bool(c_mask & MASK_NE),
        has_sw=bool(c_mask & MASK_SW),
        has_se=bool(c_mask & MASK_SE),
    )


# ==============================================================================
# SUB-TILE COORDINATE MAPPINGS PER FORMAT
# ==============================================================================
# Sub-tile coordinates (hx, hy) in half-tile grid units (H = T // 2):

# RPG Maker VX / VX Ace / MV / MZ (2x3 tiles = 4x6 half-tiles):
# Official FLOOR_AUTOTILE_TABLE mapping so adjacent edges, inner corners, outer corners,
# and interior quadrants connect seamlessly with pixel-exact continuity.
SUBTILES_VX_ACE: Dict[int, Dict[int, Tuple[int, int]]] = {
    # Quadrant 0: TL
    0: {
        QUAD_OUTER_CORNER: (0, 2),
        QUAD_EDGE_H:       (2, 2),
        QUAD_EDGE_V:       (0, 4),
        QUAD_INNER_CORNER: (2, 0),
        QUAD_CENTER:       (2, 4),
    },
    # Quadrant 1: TR
    1: {
        QUAD_OUTER_CORNER: (3, 2),
        QUAD_EDGE_H:       (1, 2),
        QUAD_EDGE_V:       (3, 4),
        QUAD_INNER_CORNER: (3, 0),
        QUAD_CENTER:       (1, 4),
    },
    # Quadrant 2: BL
    2: {
        QUAD_OUTER_CORNER: (0, 5),
        QUAD_EDGE_H:       (2, 5),
        QUAD_EDGE_V:       (0, 3),
        QUAD_INNER_CORNER: (2, 1),
        QUAD_CENTER:       (2, 3),
    },
    # Quadrant 3: BR
    3: {
        QUAD_OUTER_CORNER: (3, 5),
        QUAD_EDGE_H:       (1, 5),
        QUAD_EDGE_V:       (3, 3),
        QUAD_INNER_CORNER: (3, 1),
        QUAD_CENTER:       (1, 3),
    },
}

# RPG Maker XP (3x4 tiles = 6x8 half-tiles):
SUBTILES_XP: Dict[int, Dict[int, Tuple[int, int]]] = {
    # Quadrant 0: TL
    0: {
        QUAD_OUTER_CORNER: (0, 2),
        QUAD_EDGE_H:       (2, 2),
        QUAD_EDGE_V:       (0, 4),
        QUAD_INNER_CORNER: (4, 0),
        QUAD_CENTER:       (2, 4),
    },
    # Quadrant 1: TR
    1: {
        QUAD_OUTER_CORNER: (5, 2),
        QUAD_EDGE_H:       (3, 2),
        QUAD_EDGE_V:       (5, 4),
        QUAD_INNER_CORNER: (5, 0),
        QUAD_CENTER:       (3, 4),
    },
    # Quadrant 2: BL
    2: {
        QUAD_OUTER_CORNER: (0, 7),
        QUAD_EDGE_H:       (2, 7),
        QUAD_EDGE_V:       (0, 5),
        QUAD_INNER_CORNER: (4, 1),
        QUAD_CENTER:       (2, 5),
    },
    # Quadrant 3: BR
    3: {
        QUAD_OUTER_CORNER: (5, 7),
        QUAD_EDGE_H:       (3, 7),
        QUAD_EDGE_V:       (5, 5),
        QUAD_INNER_CORNER: (5, 1),
        QUAD_CENTER:       (3, 5),
    },
}

# Simple 3x3 (3x3 tiles = 6x6 half-tiles):
SUBTILES_SIMPLE_3X3: Dict[int, Dict[int, Tuple[int, int]]] = {
    0: {
        QUAD_OUTER_CORNER: (0, 0),
        QUAD_EDGE_H:       (2, 0),
        QUAD_EDGE_V:       (0, 2),
        QUAD_INNER_CORNER: (2, 2),
        QUAD_CENTER:       (2, 2),
    },
    1: {
        QUAD_OUTER_CORNER: (5, 0),
        QUAD_EDGE_H:       (3, 0),
        QUAD_EDGE_V:       (5, 2),
        QUAD_INNER_CORNER: (3, 2),
        QUAD_CENTER:       (3, 2),
    },
    2: {
        QUAD_OUTER_CORNER: (0, 5),
        QUAD_EDGE_H:       (2, 5),
        QUAD_EDGE_V:       (0, 3),
        QUAD_INNER_CORNER: (2, 3),
        QUAD_CENTER:       (2, 3),
    },
    3: {
        QUAD_OUTER_CORNER: (5, 5),
        QUAD_EDGE_H:       (3, 5),
        QUAD_EDGE_V:       (5, 3),
        QUAD_INNER_CORNER: (3, 3),
        QUAD_CENTER:       (3, 3),
    },
}


def detect_autotile_format(
    width: int, height: int, tile_size: int = 32, tile_height: Optional[int] = None
) -> AutotileFormat:
    """
    Automatically detects the Autotile format based on image dimensions and tile dimensions
    (supporting both square and non-square tiles such as 32x48, 48x64, 64x32).
    """
    tw = max(8, int(tile_size))
    th = max(8, int(tile_height)) if tile_height is not None else tw
    if width == 2 * tw and height == 3 * th:
        return AutotileFormat.VX_ACE_2X3
    if width == 3 * tw and height == 4 * th:
        return AutotileFormat.XP_3X4
    if width == 3 * tw and height == 3 * th:
        return AutotileFormat.SIMPLE_3X3
    if width >= 8 * tw and height >= 6 * th:
        return AutotileFormat.WANG_47

    # Ratio heuristics (normalized by tile aspect ratio)
    norm_w = float(width) / float(tw)
    norm_h = float(height) / float(th)
    ratio = norm_w / norm_h if norm_h > 0 else 1.0
    if abs(ratio - (2.0 / 3.0)) < 0.1:
        return AutotileFormat.VX_ACE_2X3
    if abs(ratio - (3.0 / 4.0)) < 0.1:
        return AutotileFormat.XP_3X4
    if abs(ratio - 1.0) < 0.1:
        return AutotileFormat.SIMPLE_3X3

    return AutotileFormat.VX_ACE_2X3


# ==============================================================================
# SINGLE-TILE & TILESET CONTEXT SYNTHESIZERS
# ==============================================================================
def _fill_enclosed_transparency(tile: QImage) -> QImage:
    """Fills transparent holes inside a sprite while preserving transparent exterior."""
    from collections import deque

    image = tile.convertToFormat(QImage.Format.Format_ARGB32)
    width, height = image.width(), image.height()
    if width <= 0 or height <= 0:
        return image

    radius = max(2, min(6, min(width, height) // 8))
    opaque = bytearray(width * height)
    closed = bytearray(width * height)
    for y in range(height):
        for x in range(width):
            opaque[y * width + x] = (
                (image.pixel(x, y) >> 24) & 0xFF
            ) > 20
    for y in range(height):
        for x in range(width):
            if opaque[y * width + x]:
                closed[y * width + x] = 1
                continue
            for dy in range(-radius, radius + 1):
                ny = y + dy
                if ny < 0 or ny >= height:
                    continue
                remaining = int((radius * radius - dy * dy) ** 0.5)
                for nx in range(max(0, x - remaining), min(width, x + remaining + 1)):
                    if opaque[ny * width + nx]:
                        closed[y * width + x] = 1
                        break
                if closed[y * width + x]:
                    break

    exterior = bytearray(width * height)
    queue = deque()

    def add_exterior(x: int, y: int) -> None:
        index = y * width + x
        if exterior[index] or closed[index]:
            return
        exterior[index] = 1
        queue.append((x, y))

    for x in range(width):
        add_exterior(x, 0)
        add_exterior(x, height - 1)
    for y in range(height):
        add_exterior(0, y)
        add_exterior(width - 1, y)

    while queue:
        x, y = queue.popleft()
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= nx < width and 0 <= ny < height:
                add_exterior(nx, ny)

    opaque_pixels = [
        (x, y, image.pixel(x, y))
        for y in range(height)
        for x in range(width)
        if ((image.pixel(x, y) >> 24) & 0xFF) > 20
    ]
    if not opaque_pixels:
        return image

    for y in range(height):
        for x in range(width):
            index = y * width + x
            if exterior[index] or opaque[index]:
                continue
            _, _, nearest = min(
                opaque_pixels,
                key=lambda sample: (
                    (sample[0] - x) ** 2 + (sample[1] - y) ** 2
                ),
            )
            image.setPixel(x, y, nearest)
    return image


def synthesize_from_single_tile(
    tile: QImage,
    tile_size: int = 32,
    edge_style: str = "organic",
    tile_height: Optional[int] = None,
    preserve_transparency: bool = False,
) -> QImage:
    """
    Synthesizes a complete RPG Maker VX Ace (2x3 tiles = 4x6 half-tiles)
    source image from a single material/texture tile of any size (tw x th).
    
    Generates all 5 canonical quadrant states:
    - Center (interior)
    - Outer edges (Top, Bottom, Left, Right)
    - Outer corners (TL, TR, BL, BR)
    - Inner corners (diagonal cutouts)
    - 1x1 Island (single isolated tile)
    """
    tw = max(8, int(tile_size))
    th = max(8, int(tile_height)) if tile_height is not None else tw
    hw = tw // 2
    hh = th // 2
    ts_min = min(tw, th)
    if not preserve_transparency:
        tile = _fill_enclosed_transparency(tile)
    res = QImage(2 * tw, 3 * th, QImage.Format.Format_ARGB32)
    res.fill(QColor(0, 0, 0, 0))

    # Calculate average color
    r_sum, g_sum, b_sum, count = 0, 0, 0, 0
    for y in range(min(th, tile.height())):
        for x in range(min(tw, tile.width())):
            c = tile.pixel(x, y)
            a = (c >> 24) & 0xFF
            if a > 20:
                r_sum += (c >> 16) & 0xFF
                g_sum += (c >> 8) & 0xFF
                b_sum += c & 0xFF
                count += 1
    if count == 0:
        count = 1
    ar, ag, ab = r_sum // count, g_sum // count, b_sum // count

    shadow_r = max(0, int(ar * 0.65))
    shadow_g = max(0, int(ag * 0.65))
    shadow_b = max(0, int(ab * 0.65))

    highlight_r = min(255, int(ar * 1.25) + 15)
    highlight_g = min(255, int(ag * 1.25) + 15)
    highlight_b = min(255, int(ab * 1.25) + 15)

    p = QPainter(res)
    for cy in range(3):
        for cx in range(2):
            p.drawImage(cx * tw, cy * th, tile, 0, 0, tw, th)
    p.end()

    depth = max(2, ts_min // 9)

    organic_depth = max(1, min(3, ts_min // 16))

    def mask_edge(img: QImage, ox: int, oy: int, w: int, h: int,
                  top: bool = False, bottom: bool = False,
                  left: bool = False, right: bool = False,
                  inner_corner_dir: Optional[str] = None):
        if preserve_transparency:
            qx, qy = ox // hw, oy // hh
            ox, oy = qx * tw // 2, qy * th // 2
            w, h = (qx + 1) * tw // 2 - ox, (qy + 1) * th // 2 - oy
        for y in range(h):
            for x in range(w):
                px = ox + x
                py = oy + y
                orig = img.pixel(px, py)
                orig_a = (orig >> 24) & 0xFF
                if orig_a == 0:
                    continue

                if edge_style == "organic" and not inner_corner_dir:
                    cut = (
                        top and y < organic_depth
                        or bottom and h - 1 - y < organic_depth
                        or left and x < organic_depth
                        or right and w - 1 - x < organic_depth
                    )
                    if cut:
                        img.setPixel(px, py, 0)
                    continue

                d_t = y if top else 999
                d_b = (h - 1 - y) if bottom else 999
                d_l = x if left else 999
                d_r = (w - 1 - x) if right else 999
                min_d = min(d_t, d_b, d_l, d_r)

                if inner_corner_dir:
                    cx = x if inner_corner_dir in ("tl", "bl") else (w - 1 - x)
                    cy = y if inner_corner_dir in ("tl", "tr") else (h - 1 - y)
                    ic_radial = (cx * cx + cy * cy) ** 0.5
                    if edge_style == "organic":
                        # Match exact straight-edge organic_depth so intersection never pinches
                        if ic_radial < organic_depth:
                            img.setPixel(px, py, 0)
                    elif edge_style == "alpha_fade":
                        if ic_radial < 1.0:
                            fade_a = int(orig_a * 0.25)
                            img.setPixel(px, py, (fade_a << 24) | (orig & 0x00FFFFFF))
                        elif ic_radial < 2.0:
                            fade_a = int(orig_a * 0.65)
                            img.setPixel(px, py, (fade_a << 24) | (orig & 0x00FFFFFF))
                    elif edge_style == "dark_outline":
                        if cx == 0 and cy == 0:
                            img.setPixel(px, py, (orig_a << 24) | (shadow_r << 16) | (shadow_g << 8) | shadow_b)
                    else:
                        if ic_radial < organic_depth:
                            img.setPixel(px, py, 0)
                    continue

                if min_d == 0:
                    if edge_style == "alpha_fade":
                        fade_a = int(orig_a * 0.25)
                        img.setPixel(px, py, (fade_a << 24) | (orig & 0x00FFFFFF))
                    elif edge_style == "dark_outline":
                        img.setPixel(px, py, (orig_a << 24) | (shadow_r << 16) | (shadow_g << 8) | shadow_b)
                    else:
                        # Keep straight edges continuous; only trim the actual outer corner.
                        corner_x = x if left else (w - 1 - x if right else None)
                        corner_y = y if top else (h - 1 - y if bottom else None)
                        if (
                            corner_x is not None
                            and corner_y is not None
                            and corner_x + corner_y < depth
                        ):
                            img.setPixel(px, py, 0)
                elif min_d == 1:
                    if edge_style == "alpha_fade":
                        fade_a = int(orig_a * 0.65)
                        img.setPixel(px, py, (fade_a << 24) | (orig & 0x00FFFFFF))

    # 1. 1x1 Island at (0, 0) (half-tiles (0,0), (1,0), (0,1), (1,1))
    mask_edge(res, 0, 0, hw, hh, top=True, left=True)
    mask_edge(res, hw, 0, hw, hh, top=True, right=True)
    mask_edge(res, 0, hh, hw, hh, bottom=True, left=True)
    mask_edge(res, hw, hh, hw, hh, bottom=True, right=True)

    # 2. 4 Inner corners at (2, 0) to (3, 1)
    mask_edge(res, 2 * hw, 0, hw, hh, inner_corner_dir="tl")
    mask_edge(res, 3 * hw, 0, hw, hh, inner_corner_dir="tr")
    mask_edge(res, 2 * hw, hh, hw, hh, inner_corner_dir="bl")
    mask_edge(res, 3 * hw, hh, hw, hh, inner_corner_dir="br")

    # 3. Outer perimeter of the 2x2 block from (0, 2*hh) to (4*hw, 6*hh)
    # Row 2: Top edge
    mask_edge(res, 0, 2 * hh, hw, hh, top=True, left=True)
    mask_edge(res, hw, 2 * hh, hw, hh, top=True)
    mask_edge(res, 2 * hw, 2 * hh, hw, hh, top=True)
    mask_edge(res, 3 * hw, 2 * hh, hw, hh, top=True, right=True)

    # Row 3: Left and Right edges (center untouched)
    mask_edge(res, 0, 3 * hh, hw, hh, left=True)
    mask_edge(res, 3 * hw, 3 * hh, hw, hh, right=True)

    # Row 4: Left and Right edges (center untouched)
    mask_edge(res, 0, 4 * hh, hw, hh, left=True)
    mask_edge(res, 3 * hw, 4 * hh, hw, hh, right=True)

    # Row 5: Bottom edge
    mask_edge(res, 0, 5 * hh, hw, hh, bottom=True, left=True)
    mask_edge(res, hw, 5 * hh, hw, hh, bottom=True)
    mask_edge(res, 2 * hw, 5 * hh, hw, hh, bottom=True)
    mask_edge(res, 3 * hw, 5 * hh, hw, hh, bottom=True, right=True)

    return res


def _tile_alpha_ratio(img: QImage) -> float:
    """Returns fraction of non-transparent pixels (alpha > 20) in an image."""
    w, h = img.width(), img.height()
    if w <= 0 or h <= 0:
        return 0.0
    step = max(1, min(w, h) // 16)
    opaque = 0
    total = 0
    for y in range(0, h, step):
        for x in range(0, w, step):
            total += 1
            if ((img.pixel(x, y) >> 24) & 0xFF) > 20:
                opaque += 1
    return opaque / float(max(1, total))


def _border_continuity(tile_a: QImage, tile_b: QImage, direction: str) -> float:
    """
    Computes visual color continuity (0.0..1.0) across the shared border
    between two adjacent tiles ('right' means tile_b is right of tile_a,
    'bottom' means tile_b is below tile_a).
    """
    w = min(tile_a.width(), tile_b.width())
    h = min(tile_a.height(), tile_b.height())
    if w <= 0 or h <= 0:
        return 0.0
    diff_sum = 0.0
    samples = 0
    if direction == "right":
        for y in range(0, h, max(1, h // 12)):
            pa = tile_a.pixel(w - 1, y)
            pb = tile_b.pixel(0, y)
            alpha_a, alpha_b = (pa >> 24) & 0xFF, (pb >> 24) & 0xFF
            if alpha_a > 20 and alpha_b > 20:
                dr = abs(((pa >> 16) & 0xFF) - ((pb >> 16) & 0xFF))
                dg = abs(((pa >> 8) & 0xFF) - ((pb >> 8) & 0xFF))
                db = abs((pa & 0xFF) - (pb & 0xFF))
                diff_sum += (dr + dg + db) / (3.0 * 255.0)
            else:
                diff_sum += 1.0
            samples += 1
    else:
        for x in range(0, w, max(1, w // 12)):
            pa = tile_a.pixel(x, h - 1)
            pb = tile_b.pixel(x, 0)
            alpha_a, alpha_b = (pa >> 24) & 0xFF, (pb >> 24) & 0xFF
            if alpha_a > 20 and alpha_b > 20:
                dr = abs(((pa >> 16) & 0xFF) - ((pb >> 16) & 0xFF))
                dg = abs(((pa >> 8) & 0xFF) - ((pb >> 8) & 0xFF))
                db = abs((pa & 0xFF) - (pb & 0xFF))
                diff_sum += (dr + dg + db) / (3.0 * 255.0)
            else:
                diff_sum += 1.0
            samples += 1
    return max(0.0, 1.0 - (diff_sum / float(max(1, samples))))


def _tri_wave(idx: int, period: int) -> int:
    """Mirror-reflects an index smoothly within [0, period - 1] to avoid tiling seams."""
    if period <= 1:
        return 0
    span = 2 * (period - 1)
    m = idx % span
    return m if m < period else span - m


def extract_packed_tileset_image(
    sheet: QImage,
    tileset_config: Optional[Any] = None,
) -> Tuple[QImage, int, int]:
    """
    Returns a tightly packed 1:1 tileset QImage respecting TilesetConfig
    (tile_width, tile_height, margin_x/y, spacing_x/y, start_x/y) without
    scaling or blurring any original pixels. When margin/spacing/start are all 0,
    returns the original sheet directly with zero copy overhead.
    """
    if tileset_config is None:
        return (
            sheet if sheet.format() == QImage.Format.Format_ARGB32
            else sheet.convertToFormat(QImage.Format.Format_ARGB32),
            32,
            32,
        )
    tw = max(8, int(getattr(tileset_config, "tile_width", 32)))
    th = max(8, int(getattr(tileset_config, "tile_height", tw)))
    mx = max(0, int(getattr(tileset_config, "margin_x", 0)))
    my = max(0, int(getattr(tileset_config, "margin_y", 0)))
    sx = max(0, int(getattr(tileset_config, "spacing_x", 0)))
    sy = max(0, int(getattr(tileset_config, "spacing_y", 0)))
    ox = max(0, int(getattr(tileset_config, "start_x", 0)))
    oy = max(0, int(getattr(tileset_config, "start_y", 0)))
    if mx == 0 and my == 0 and sx == 0 and sy == 0 and ox == 0 and oy == 0:
        norm = (
            sheet if sheet.format() == QImage.Format.Format_ARGB32
            else sheet.convertToFormat(QImage.Format.Format_ARGB32)
        )
        return norm, tw, th

    grid = tileset_config.compute_grid(sheet.width(), sheet.height())
    cols = max(0, int(grid.get("cols", 0)))
    rows = max(0, int(grid.get("rows", 0)))
    if cols <= 0 or rows <= 0:
        return sheet, tw, th

    packed = QImage(cols * tw, rows * th, QImage.Format.Format_ARGB32)
    packed.fill(QColor(0, 0, 0, 0))
    painter = QPainter(packed)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
    for r in range(rows):
        for c in range(cols):
            rx, ry, rw, rh = tileset_config.get_tile_rect(c, r)
            painter.drawImage(c * tw, r * th, sheet, rx, ry, rw, rh)
    painter.end()
    return packed, tw, th


def _median_rgb(pixels: List[int]) -> Tuple[int, int, int]:
    if not pixels:
        return (128, 128, 128)
    rs = sorted((p >> 16) & 0xFF for p in pixels)
    gs = sorted((p >> 8) & 0xFF for p in pixels)
    bs = sorted(p & 0xFF for p in pixels)
    mid = len(rs) // 2
    return (rs[mid], gs[mid], bs[mid])


def _analyze_patch_materials(patch_3x3: QImage, ts: int) -> Dict[str, Any]:
    """
    Two-prototype material classifier for a 3x3 autotile block.
    Samples BOTH the inner core material (from center tile or immediate inner ring)
    and the outer rim material (from the outermost 2px of the 4 cardinal edge tiles).
    Accurately separates outer border pixels from interior highlights/tufts and outlines.
    """
    pw, ph = patch_3x3.width(), patch_3x3.height()
    center_px: List[int] = []
    for y in range(ts, min(2 * ts, ph)):
        for x in range(ts, min(2 * ts, pw)):
            p = patch_3x3.pixel(x, y)
            if ((p >> 24) & 0xFF) > 180:
                center_px.append(p)

    center_opaque_ratio = len(center_px) / float(max(1, ts * ts))
    if center_opaque_ratio >= 0.5:
        cr, cg, cb = _median_rgb(center_px)
    else:
        ring_px: List[int] = []
        for k in range(ts):
            for sx, sy in (
                (ts + k, ts - 1),
                (ts + k, 2 * ts),
                (ts - 1, ts + k),
                (2 * ts, ts + k),
            ):
                if 0 <= sx < pw and 0 <= sy < ph:
                    p = patch_3x3.pixel(sx, sy)
                    if ((p >> 24) & 0xFF) > 180:
                        ring_px.append(p)
        cr, cg, cb = _median_rgb(ring_px) if ring_px else (128, 128, 128)

    center_luma = 0.299 * cr + 0.587 * cg + 0.114 * cb

    outer_total = 0
    outer_opaque: List[int] = []
    for k in range(ts):
        for sx, sy in (
            (ts + k, 0),
            (ts + k, 1),
            (ts + k, 3 * ts - 1),
            (ts + k, 3 * ts - 2),
            (0, ts + k),
            (1, ts + k),
            (3 * ts - 1, ts + k),
            (3 * ts - 2, ts + k),
        ):
            if 0 <= sx < pw and 0 <= sy < ph:
                outer_total += 1
                p = patch_3x3.pixel(sx, sy)
                if ((p >> 24) & 0xFF) > 20:
                    outer_opaque.append(p)

    outer_is_transparent = len(outer_opaque) < outer_total * 0.5
    if outer_is_transparent:
        orr, org, orb = 0, 0, 0
        contrast = 1.0
    else:
        orr, org, orb = _median_rgb(outer_opaque)
        contrast = (abs(orr - cr) + abs(org - cg) + abs(orb - cb)) / (3.0 * 255.0)

    in_mean = (cr + cg + cb) / 3.0
    in_c = (cr - in_mean, cg - in_mean, cb - in_mean)
    in_chroma_mag = (abs(in_c[0]) + abs(in_c[1]) + abs(in_c[2])) / (3.0 * 255.0)
    out_mean = (orr + org + orb) / 3.0
    out_c = (orr - out_mean, org - out_mean, orb - out_mean)
    chroma_contrast = (
        abs(out_c[0] - in_c[0]) + abs(out_c[1] - in_c[1]) + abs(out_c[2] - in_c[2])
    ) / (3.0 * 255.0)

    def _chroma_dist(pixel: int, ref_c: Tuple[float, float, float]) -> float:
        r = (pixel >> 16) & 0xFF
        g = (pixel >> 8) & 0xFF
        b = pixel & 0xFF
        m = (r + g + b) / 3.0
        return (abs((r - m) - ref_c[0]) + abs((g - m) - ref_c[1]) + abs((b - m) - ref_c[2])) / (3.0 * 255.0)

    def is_outer(pixel: int) -> bool:
        a = (pixel >> 24) & 0xFF
        if outer_is_transparent:
            return a <= 20
        if a <= 20:
            return True
        if contrast < 0.08:
            return _pixel_dist_from_rgb(pixel, cr, cg, cb) > 0.08
        d_out = _pixel_dist_from_rgb(pixel, orr, org, orb)
        d_in = _pixel_dist_from_rgb(pixel, cr, cg, cb)
        if d_out < d_in * 0.85 and d_out < max(0.22, contrast * 0.65):
            return True
        # Catch shadowed/highlighted outer material (e.g. dark brown dirt shadow) via chroma
        if chroma_contrast >= 0.06:
            cd_out = _chroma_dist(pixel, out_c)
            cd_in = _chroma_dist(pixel, in_c)
            if cd_out < cd_in * 0.65 and cd_out < max(0.08, chroma_contrast * 0.50):
                return True
        return False

    def is_dark_outline(pixel: int) -> bool:
        if ((pixel >> 24) & 0xFF) <= 180:
            return False
        luma = (
            0.299 * ((pixel >> 16) & 0xFF)
            + 0.587 * ((pixel >> 8) & 0xFF)
            + 0.114 * (pixel & 0xFF)
        )
        return luma < center_luma * 0.70

    def is_pure_interior(pixel: int) -> bool:
        if ((pixel >> 24) & 0xFF) <= 180:
            return False
        if is_outer(pixel) or is_dark_outline(pixel):
            return False
        if contrast < 0.08:
            return _pixel_dist_from_rgb(pixel, cr, cg, cb) <= 0.14
        # Reject intermediate multi-layer bank/cliff/curb materials (e.g. brown cliff between grass and water!)
        if _pixel_dist_from_rgb(pixel, cr, cg, cb) > 0.22:
            return False
        if in_chroma_mag >= 0.04 and _chroma_dist(pixel, in_c) > 0.11:
            return False
        return True

    def is_strict_outer(pixel: int) -> bool:
        a = (pixel >> 24) & 0xFF
        if outer_is_transparent:
            return a <= 20
        if a <= 20:
            return True
        if _pixel_dist_from_rgb(pixel, orr, org, orb) > 0.14:
            return False
        return _chroma_dist(pixel, out_c) <= 0.08

    return {
        "cr": cr,
        "cg": cg,
        "cb": cb,
        "center_luma": center_luma,
        "center_opaque_ratio": center_opaque_ratio,
        "outer_is_transparent": outer_is_transparent,
        "orr": orr,
        "org": org,
        "orb": orb,
        "contrast": contrast,
        "is_outer": is_outer,
        "is_strict_outer": is_strict_outer,
        "is_dark_outline": is_dark_outline,
        "is_pure_interior": is_pure_interior,
    }


def _tile_texture_activity(
    img: QImage,
    cr: int,
    cg: int,
    cb: int,
    x0: int = 0,
    y0: int = 0,
    w: Optional[int] = None,
    h: Optional[int] = None,
) -> float:
    """Measures mean pixel color variation relative to median interior color."""
    rw = min(img.width() - x0, w if w is not None else img.width())
    rh = min(img.height() - y0, h if h is not None else img.height())
    if rw <= 0 or rh <= 0:
        return 0.0
    diff_sum = 0.0
    cnt = 0
    for y in range(y0, y0 + rh):
        for x in range(x0, x0 + rw):
            p = img.pixel(x, y)
            if ((p >> 24) & 0xFF) > 180:
                diff_sum += _pixel_dist_from_rgb(p, cr, cg, cb)
                cnt += 1
    return diff_sum / float(max(1, cnt))


def _detailed_ring_shifts(
    patch: QImage, ts: int, cr: int, cg: int, cb: int, rim_balance: float
) -> Optional[Tuple[int, int, int, int]]:
    strips = (
        (patch.copy(ts, 0, ts, ts), "y", True),
        (patch.copy(ts, 2 * ts, ts, ts), "y", False),
        (patch.copy(0, ts, ts, ts), "x", True),
        (patch.copy(2 * ts, ts, ts, ts), "x", False),
    )
    depths = []
    step = max(1, ts // 32)
    for strip, axis, from_start in strips:
        detail = 0
        for y in range(0, ts - 2 * step, 2 * step):
            for x in range(0, ts - 2 * step, 2 * step):
                pixels = [strip.pixel(x + dx * step, y + dy * step)
                          for dy in range(3) for dx in range(3)]
                detail += (len(set(pixels)) >= 5 and
                           sum(_pixel_dist_from_rgb(p, cr, cg, cb) > 0.12 for p in pixels) >= 2)
        if detail < 2:
            return None
        depth = _measure_outer_rim(
            strip, lambda p: _pixel_dist_from_rgb(p, cr, cg, cb) <= 0.12, axis, from_start
        )
        if depth < 3:
            return None
        depths.append(depth)
    margin = max(1, round(ts / 16 + (0.4 - rim_balance) * ts / 2))
    shifts = [max(0, min(ts // 2, depth - margin)) for depth in depths]
    return shifts[0], shifts[1], shifts[2], shifts[3]


def _measure_bank_depth(
    strip: QImage, is_inner_fn: Any, axis: str, from_start: bool
) -> int:
    """
    Measures median full bank/rim depth (outer background + any intermediate cliff,
    curb, or dark outline) from one edge until pixels reach the navigable inner surface.
    """
    return _measure_outer_rim(strip, lambda px: not is_inner_fn(px), axis, from_start)


def _measure_outer_rim(
    strip: QImage, is_outer_fn: Any, axis: str, from_start: bool
) -> int:
    """
    Measures median outer-material rim thickness (in pixels) from one edge of a
    tile or half-tile using the two-prototype outer-material classifier.
    """
    w, h = strip.width(), strip.height()
    limit = w if axis == "x" else h
    span = h if axis == "x" else w
    if limit <= 0 or span <= 0:
        return 0
    depths: List[int] = []
    for u in range(span):
        depth = 0
        for step in range(limit):
            if axis == "x":
                x = step if from_start else (w - 1 - step)
                y = u
            else:
                x = u
                y = step if from_start else (h - 1 - step)
            if is_outer_fn(strip.pixel(x, y)):
                depth = step + 1
            else:
                break
        depths.append(depth)
    depths.sort()
    return depths[len(depths) // 2]


def _find_companion_inner_corners(
    sheet: QImage,
    tl_col: int,
    tl_row: int,
    ts: int,
    mat: Dict[str, Any],
) -> Optional[QImage]:
    """
    Universally detects an artist-drawn 2x2 inner-corner companion block adjacent
    to a 3x3 terrain block (below, to the right, or above — e.g. LPC and custom
    sheets). Validated strictly by pixel material signature:
    - Outer perimeter of the 2x2 matches the 3x3 INNER material
    - Central junction around (ts, ts) matches the 3x3 OUTER material
    - All 4 quadrants contain both outer material near (ts, ts) and inner material away from it
    """
    if mat["contrast"] < 0.08:
        return None
    cr, cg, cb = mat["cr"], mat["cg"], mat["cb"]
    is_outer = mat["is_outer"]
    inner_tol = max(0.11, mat["contrast"] * 0.45)

    sw, sh = sheet.width(), sheet.height()
    candidates = (
        (tl_col, tl_row + 3),
        (tl_col + 3, tl_row),
        (tl_col, tl_row - 2),
        (tl_col + 1, tl_row + 3),
        (tl_col + 3, tl_row + 1),
    )

    for ic_col, ic_row in candidates:
        px_x = ic_col * ts
        px_y = ic_row * ts
        if px_x < 0 or px_y < 0 or px_x + 2 * ts > sw or px_y + 2 * ts > sh:
            continue
        cand = sheet.copy(px_x, px_y, 2 * ts, 2 * ts)

        # 1. Check outer perimeter matches inner material
        perim_pts = []
        step = max(2, ts // 4)
        for k in range(2, 2 * ts - 2, step):
            perim_pts.append((k, 1))
            perim_pts.append((k, 2 * ts - 2))
            perim_pts.append((1, k))
            perim_pts.append((2 * ts - 2, k))
        perim_ok = 0
        for x, y in perim_pts:
            p = cand.pixel(x, y)
            if (
                ((p >> 24) & 0xFF) > 180
                and not is_outer(p)
                and _pixel_dist_from_rgb(p, cr, cg, cb) <= inner_tol
            ):
                perim_ok += 1
        if perim_ok < len(perim_pts) * 0.80:
            continue

        # 2. Check central junction (ts-2..ts+1, ts-2..ts+1) matches outer material
        center_ok = 0
        center_tot = 0
        for dy in range(-2, 2):
            for dx in range(-2, 2):
                center_tot += 1
                if is_outer(cand.pixel(ts + dx, ts + dy)):
                    center_ok += 1
        if center_ok < center_tot * 0.80:
            continue

        # 3. Verify outer-material cutout extends reasonably in all 4 cardinal directions from (ts, ts)
        cardinal_radii = []
        for dx_dir, dy_dir in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            rad = 0
            for d in range(1, ts):
                sx = ts + dx_dir * d - (1 if dx_dir < 0 else 0)
                sy = ts + dy_dir * d - (1 if dy_dir < 0 else 0)
                if is_outer(cand.pixel(sx, sy)):
                    rad = d
                else:
                    break
            cardinal_radii.append(rad)
        if min(cardinal_radii) < 2 or max(cardinal_radii) >= ts - 2:
            continue

        return cand

    return None


def _synthesize_interior_fill_from_ring(
    patch: QImage,
    ts: int,
    mat: Optional[Dict[str, Any]] = None,
    st: int = 0,
    sb: int = 0,
    target_rim: Optional[int] = None,
    prefer_inner_boundary: bool = False,
) -> QImage:
    """
    Reconstructs a clean, seamless ts x ts interior tile for a 3x3 ring whose
    center has a transparent gap. Uses ONLY original pixels (zero blurring or
    interpolation) from the pure interior rows bordering the shifted arm strips
    so the center texture matches the incoming arms continuously without
    chopped half-features or dead flat bands.
    """
    fill = QImage(ts, ts, QImage.Format.Format_ARGB32)
    fill.fill(Qt.GlobalColor.transparent)
    pw, ph = patch.width(), patch.height()
    ht = ts // 2
    cx = (pw - ts) // 2
    cy = (ph - ts) // 2

    if mat is None:
        mat = _analyze_patch_materials(patch, ts)
    cr, cg, cb = mat["cr"], mat["cg"], mat["cb"]
    is_pure_inner = mat["is_pure_interior"]
    fallback_pixel = QColor(cr, cg, cb, 255).rgba()

    def _row_is_pure(sy: int) -> bool:
        if not (0 <= sy < ph):
            return False
        pure = 0
        for x in range(ts):
            if is_pure_inner(patch.pixel(cx + x, sy)):
                pure += 1
        return pure >= ts

    def _row_texture_activity(sy: int) -> float:
        diff_sum = 0.0
        for x in range(ts):
            diff_sum += _pixel_dist_from_rgb(patch.pixel(cx + x, sy), cr, cg, cb)
        return diff_sum / float(max(1, ts))

    t_rim = target_rim if target_rim is not None else max(3, int(round(ht * 0.40)))
    top_start = max(0, st + t_rim - 1)
    bot_end = min(ph, 3 * ts - sb - t_rim + 1)

    # Collect contiguous pure interior rows on Top and Bottom (zero outer/cliff/outline pixels)
    top_clean: List[int] = []
    for sy in range(cy - 1, top_start - 1, -1):
        if _row_is_pure(sy):
            top_clean.append(sy)
        else:
            break
    top_clean.reverse()

    bot_clean: List[int] = []
    for sy in range(cy + ts, bot_end):
        if _row_is_pure(sy):
            bot_clean.append(sy)
        else:
            break

    # Align to the texture zone actually visible at the inner edges of q_top / q_bot
    arm_top_edge = min(cy - 1, st + ht - 1)
    arm_bot_edge = max(cy + ts, 3 * ts - ht - sb)
    top_near = [sy for sy in top_clean if sy <= arm_top_edge + 2]
    bot_near = [sy for sy in bot_clean if sy >= arm_bot_edge - 2]

    def _filter_textured_rows(rows: List[int]) -> List[int]:
        if len(rows) <= 4:
            return rows
        acts = [_row_texture_activity(r) for r in rows]
        max_a = max(acts)
        if max_a < 0.015:
            return rows
        active = [r for r, a in zip(rows, acts) if a >= max_a * 0.25]
        return active if len(active) >= 4 else rows

    if prefer_inner_boundary:
        top_f = top_clean[-4:]
        bot_f = bot_clean[:4]
    else:
        top_f = _filter_textured_rows(top_near) if top_near else _filter_textured_rows(top_clean)
        bot_f = _filter_textured_rows(bot_near) if bot_near else _filter_textured_rows(bot_clean)

    # Pick the single cleanest coherent band (prevents mosaicing disparate sides!)
    if top_f and bot_f:
        top_act = sum(_row_texture_activity(sy) for sy in top_f) / len(top_f)
        bot_act = sum(_row_texture_activity(sy) for sy in bot_f) / len(bot_f)
        if len(top_f) >= len(bot_f) and top_act >= bot_act * 0.85:
            band = top_f
        elif len(bot_f) > len(top_f) + 1:
            band = bot_f
        else:
            band = top_f if top_act >= bot_act else bot_f
    elif top_f:
        band = top_f
    elif bot_f:
        band = bot_f
    else:
        band = top_clean if len(top_clean) >= len(bot_clean) else bot_clean

    # Check if band has real pixel-art texture variation (stagger x-shift per cycle only when textured!)
    is_textured = bool(band) and (
        sum(_row_texture_activity(sy) for sy in band) / len(band) > 0.015
    )

    n_b = len(band)
    for y in range(ts):
        cycle = (y // n_b) if n_b > 0 else 0
        x_shift = ((cycle * ht) % ts) if is_textured and not prefer_inner_boundary else 0
        for x in range(ts):
            chosen: Optional[int] = None
            if n_b > 0:
                sy = band[y % n_b]
                cand = patch.pixel(cx + ((x + x_shift) % ts), sy)
                if is_pure_inner(cand):
                    chosen = cand

            if chosen is None:
                for sx, sy in (
                    (cx + x, cy - 1),
                    (cx + x, cy + ts),
                    (cx - 1, cy + y),
                    (cx + ts, cy + y),
                ):
                    if 0 <= sx < pw and 0 <= sy < ph:
                        cand = patch.pixel(sx, sy)
                        if is_pure_inner(cand):
                            chosen = cand
                            break

            fill.setPixel(x, y, chosen if chosen is not None else fallback_pixel)
    return fill


def _pixel_dist_from_rgb(pixel: int, ref_r: int, ref_g: int, ref_b: int) -> float:
    a = (pixel >> 24) & 0xFF
    if a <= 20:
        return 1.5  # Transparent counts as strongly outside opaque interior
    r = (pixel >> 16) & 0xFF
    g = (pixel >> 8) & 0xFF
    b = pixel & 0xFF
    return (abs(r - ref_r) + abs(g - ref_g) + abs(b - ref_b)) / (3.0 * 255.0)


def _rgba_dist(p1: int, p2: int) -> float:
    """Alpha-aware normalized pixel distance (0.0 for transparent==transparent)."""
    a1 = (p1 >> 24) & 0xFF
    a2 = (p2 >> 24) & 0xFF
    if a1 <= 20 and a2 <= 20:
        return 0.0
    if (a1 <= 20) != (a2 <= 20):
        return 1.0
    r1, g1, b1 = (p1 >> 16) & 0xFF, (p1 >> 8) & 0xFF, p1 & 0xFF
    r2, g2, b2 = (p2 >> 16) & 0xFF, (p2 >> 8) & 0xFF, p2 & 0xFF
    return (abs(r1 - r2) + abs(g1 - g2) + abs(b1 - b2)) / (3.0 * 255.0)


def _choose_balanced_strip_phase(
    tile_a: QImage,
    tile_b: QImage,
    is_inner: Any,
    axis: str,
    shift_a: int,
    shift_b: int,
    ts: int,
) -> int:
    """
    For a periodic, symmetric 3x3 edge strip pair (top+bottom for axis='h',
    left+right for axis='v'), selects a cyclic pixel phase offset in [0..ts-1]
    so that BOTH tile boundaries (pixel 0 meeting the center's right/bottom edge
    and pixel ts-1 meeting the center's left/top edge) preserve the strip's true
    median navigable surface width without landing on an asymmetric deep notch.

    Strictly preserves phase 0 when:
    - the strip is non-periodic (wrap seam error > 0.16), OR
    - the source strip is intentionally asymmetric (|half0_avg - half1_avg| > 3px), OR
    - phase 0 is already balanced and unpinched.
    Uses ONLY original unmodified pixels (zero scaling, stretching, or blurring).
    """
    ht = ts // 2
    if axis == "h":
        err_a = sum(
            _rgba_dist(tile_a.pixel(0, shift_a + y), tile_a.pixel(ts - 1, shift_a + y))
            for y in range(ht)
        ) / float(max(1, ht))
        err_b = sum(
            _rgba_dist(
                tile_b.pixel(0, ts - ht - shift_b + y),
                tile_b.pixel(ts - 1, ts - ht - shift_b + y),
            )
            for y in range(ht)
        ) / float(max(1, ht))
        wrap_err = 0.5 * (err_a + err_b)

        prof: List[Tuple[int, int, int]] = []
        for x in range(ts):
            da = next((y for y in range(ht) if is_inner(tile_a.pixel(x, shift_a + y))), ht)
            db = next(
                (y for y in range(ht) if is_inner(tile_b.pixel(x, ts - 1 - shift_b - y))),
                ht,
            )
            prof.append((da, db, ts - da - db))
    else:
        err_a = sum(
            _rgba_dist(tile_a.pixel(shift_a + x, 0), tile_a.pixel(shift_a + x, ts - 1))
            for x in range(ht)
        ) / float(max(1, ht))
        err_b = sum(
            _rgba_dist(
                tile_b.pixel(ts - ht - shift_b + x, 0),
                tile_b.pixel(ts - ht - shift_b + x, ts - 1),
            )
            for x in range(ht)
        ) / float(max(1, ht))
        wrap_err = 0.5 * (err_a + err_b)

        prof = []
        for y in range(ts):
            da = next((x for x in range(ht) if is_inner(tile_a.pixel(shift_a + x, y))), ht)
            db = next(
                (x for x in range(ht) if is_inner(tile_b.pixel(ts - 1 - shift_b - x, y))),
                ht,
            )
            prof.append((da, db, ts - da - db))

    # Prefer a wide, smooth navigable band (upper quartile) instead of the median:
    # curved hand-drawn banks include narrow dip columns, and choosing the seam at the
    # median consistently lands the arm junctions on those narrowed spots.
    med_w = sorted(w for _, _, w in prof)[min(ts - 1, max(0, int(round(ts * 0.75))))]
    half0_avg = sum(w for _, _, w in prof[:ht]) / float(max(1, ht))
    half1_avg = sum(w for _, _, w in prof[ht:]) / float(max(1, ts - ht))

    # Never alter non-periodic or intentionally asymmetric/tapered tilesets
    if wrap_err > 0.16 or abs(half0_avg - half1_avg) > 3.0 or med_w <= 4 or med_w >= ts - 1:
        return 0

    def _eval_phase(ph: int) -> Tuple[float, int, float, float]:
        w_r0 = prof[ph % ts][2]
        w_r1 = prof[(ph + 1) % ts][2]
        w_r2 = prof[(ph + 2) % ts][2]
        w_l0 = prof[(ph - 1) % ts][2]
        w_l1 = prof[(ph - 2) % ts][2]
        w_l2 = prof[(ph - 3) % ts][2]
        band_r = (w_r0 + w_r1 + w_r2) / 3.0
        band_l = (w_l0 + w_l1 + w_l2) / 3.0
        min_edge = min(w_r0, w_r1, w_l0, w_l1)
        pinch = (
            max(0.0, med_w - min_edge) * 2.5
            + max(0.0, med_w - min(band_r, band_l)) * 3.0
        )
        overshoot = (
            max(0.0, max(w_r0, w_l0) - (med_w + 3)) * 1.2
            + max(0.0, max(band_r, band_l) - (med_w + 2.5)) * 1.5
        )
        asym = (
            abs(band_r - band_l) * 1.5
            + abs(w_r0 - w_l0) * 0.8
            + abs(w_r1 - w_l1) * 0.4
        )
        da_r, db_r, _ = prof[ph % ts]
        da_l, db_l, _ = prof[(ph - 1) % ts]
        bank_skew = abs(da_r - da_l) * 0.4 + abs(db_r - db_l) * 0.4
        return pinch + overshoot + asym + bank_skew, min_edge, band_l, band_r

    sc0, mn0, bl0, br0 = _eval_phase(0)
    if mn0 >= med_w - 1 and abs(bl0 - br0) <= 1.5:
        return 0

    best_sc, best_ph = sc0, 0
    for ph in range(1, ts):
        sc, _, _, _ = _eval_phase(ph)
        if sc + 0.05 < best_sc:
            best_sc, best_ph = sc, ph
    return best_ph


def _copy_cyclic_strip(
    tile: QImage, x_start: int, y_start: int, w: int, h: int, axis: str, ts: int
) -> QImage:
    """Copies a (w x h) half-tile wrapping cyclically along 'h' (x) or 'v' (y)."""
    if (axis == "h" and x_start % ts == 0 and x_start + w <= ts) or (
        axis == "v" and y_start % ts == 0 and y_start + h <= ts
    ):
        return tile.copy(x_start % ts, y_start % ts, w, h)
    out = QImage(w, h, QImage.Format.Format_ARGB32)
    out.fill(Qt.GlobalColor.transparent)
    if axis == "h":
        for y in range(h):
            for x in range(w):
                out.setPixel(x, y, tile.pixel((x_start + x) % ts, y_start + y))
    else:
        for y in range(h):
            for x in range(w):
                out.setPixel(x, y, tile.pixel(x_start + x, (y_start + y) % ts))
    return out


def _evaluate_crossroad_coherence(
    inner_quads: List[QImage],
    q_top_l: QImage,
    q_top_r: QImage,
    q_bot_l: QImage,
    q_bot_r: QImage,
    q_left_t: QImage,
    q_left_b: QImage,
    q_right_t: QImage,
    q_right_b: QImage,
    is_inner: Any,
    ts: int,
) -> Dict[str, Any]:
    """
    Evaluates the ENTIRE 4-way crossroad (Left, Right, Top, Bottom arms + Center)
    simultaneously as ONE logical composition. Measures actual visible navigable
    surface width on both sides of all 4 junctions, contour step alignment across
    each seam, total pinch deficit, and opposite-arm symmetry (only enforced when
    the source arms themselves are symmetric).
    """
    ht = ts // 2
    itl, itr, ibl, ibr = inner_quads

    def _col_span(top_q: QImage, bot_q: QImage, x: int) -> Tuple[int, int, int]:
        dt = next((y for y in range(ht) if is_inner(top_q.pixel(x, y))), ht)
        db = next((y for y in range(ht) if is_inner(bot_q.pixel(x, ht - 1 - y))), ht)
        return max(0, ts - dt - db), dt, db

    def _row_span(left_q: QImage, right_q: QImage, y: int) -> Tuple[int, int, int]:
        dl = next((x for x in range(ht) if is_inner(left_q.pixel(x, y))), ht)
        dr = next((x for x in range(ht) if is_inner(right_q.pixel(ht - 1 - x, y))), ht)
        return max(0, ts - dl - dr), dl, dr

    # Physical seams:
    # Left arm (q_top_r/q_bot_r @ x=ht-1) <-> Center left (itl/ibl @ x=0)
    # Center right (itr/ibr @ x=ht-1)     <-> Right arm (q_top_l/q_bot_l @ x=0)
    # Top arm (q_left_b/q_right_b @ y=ht-1) <-> Center top (itl/itr @ y=0)
    # Center bottom (ibl/ibr @ y=ht-1)    <-> Bottom arm (q_left_t/q_right_t @ y=0)
    c_l = _col_span(itl, ibl, 0)
    a_l = _col_span(q_top_r, q_bot_r, ht - 1)
    c_r = _col_span(itr, ibr, ht - 1)
    a_r = _col_span(q_top_l, q_bot_l, 0)
    c_t = _row_span(itl, itr, 0)
    a_t = _row_span(q_left_b, q_right_b, ht - 1)
    c_b = _row_span(ibl, ibr, ht - 1)
    a_b = _row_span(q_left_t, q_right_t, 0)

    # Also inspect 1px inside center on all 4 sides to catch immediate sub-seam narrowing
    c_l1 = _col_span(itl, ibl, min(1, ht - 1))
    c_r1 = _col_span(itr, ibr, max(0, ht - 2))
    c_t1 = _row_span(itl, itr, min(1, ht - 1))
    c_b1 = _row_span(ibl, ibr, max(0, ht - 2))

    steps = (
        abs(c_l[1] - a_l[1]) + abs(c_l[2] - a_l[2])
        + abs(c_r[1] - a_r[1]) + abs(c_r[2] - a_r[2])
        + abs(c_t[1] - a_t[1]) + abs(c_t[2] - a_t[2])
        + abs(c_b[1] - a_b[1]) + abs(c_b[2] - a_b[2])
    )
    pinch_l = max(0, a_l[0] - min(c_l[0], c_l1[0]))
    pinch_r = max(0, a_r[0] - min(c_r[0], c_r1[0]))
    pinch_t = max(0, a_t[0] - min(c_t[0], c_t1[0]))
    pinch_b = max(0, a_b[0] - min(c_b[0], c_b1[0]))
    max_single_pinch = max(pinch_l, pinch_r, pinch_t, pinch_b)
    total_pinch = pinch_l + pinch_r + pinch_t + pinch_b

    lr_asym = abs(c_l[0] - c_r[0])
    tb_asym = abs(c_t[0] - c_b[0])
    arm_lr_sym = abs(a_l[0] - a_r[0]) <= 2
    arm_tb_sym = abs(a_t[0] - a_b[0]) <= 2

    coherent = (
        max_single_pinch <= 2
        and total_pinch <= 3
        and steps <= 8
        and (not arm_lr_sym or lr_asym <= 2)
        and (not arm_tb_sym or tb_asym <= 2)
    )
    return {
        "c_l": c_l[0], "a_l": a_l[0],
        "c_r": c_r[0], "a_r": a_r[0],
        "c_t": c_t[0], "a_t": a_t[0],
        "c_b": c_b[0], "a_b": a_b[0],
        "steps": steps,
        "pinch_l": pinch_l, "pinch_r": pinch_r, "pinch_t": pinch_t, "pinch_b": pinch_b,
        "max_single_pinch": max_single_pinch,
        "total_pinch": total_pinch,
        "lr_asym": lr_asym, "tb_asym": tb_asym,
        "arm_lr_sym": arm_lr_sym, "arm_tb_sym": arm_tb_sym,
        "coherent": coherent,
    }


def _is_flat_concentric_ring(src: QImage, ts: int, mat: dict) -> bool:
    """Return True only when an empty-center 3x3 patch consists of smooth,
    flat-colored concentric radial bands with outer-only corner quadrants
    (not a textured pixel-art ring with organic foliage/grain along its arms)."""
    ht = ts // 2
    if ht < 2:
        return False
    is_out = mat["is_outer"]
    for ox, oy in (
        (0, 0),
        (3 * ts - ht, 0),
        (0, 3 * ts - ht),
        (3 * ts - ht, 3 * ts - ht),
    ):
        if not all(is_out(src.pixel(ox + x, oy + y)) for y in range(ht) for x in range(ht)):
            return False
    denom = max(1, 2 * ts * (ts - 1))
    diffs = 0
    for oy in (0, 2 * ts):
        for y in range(oy, oy + ts):
            for x in range(ts, 2 * ts - 1):
                if src.pixel(x, y) != src.pixel(x + 1, y):
                    diffs += 1
    return (diffs / denom) < 0.05


def synthesize_vx_ace_from_3x3(
    patch_3x3: QImage,
    tile_size: int = 32,
    companion_2x2: Optional[QImage] = None,
    rim_balance: float = 0.40,
    preserve_transparent_center: bool = False,
    bank_shifts: Optional[Tuple[int, int, int, int]] = None,
    preserve_outer_rim: bool = False,
) -> QImage:
    """
    Converts a 3x3 tilesheet block into a full RPG Maker VX Ace (2x3 tiles = 4x6 half-tiles)
    source image with:
    - Three-zone material classification (outer background / intermediate bank, cliff or outline /
      navigable inner surface) — handles grass+dirt, grass+transparent, AND multi-layer water+cliff+grass!
    - Equalized full bank depth AND balanced periodic seam phase across all 4 cardinal directions so
      horizontal and vertical arms keep consistent, symmetric surface widths without pinching on any arm
      (while preserving intentionally asymmetric or non-periodic tilesets untouched!)
    - Texture-continuity check on the center tile: synthesizes a crisp pixel-art interior from the
      arms both when the 3x3 center is transparent AND when an opaque center tile is flat/featureless
      compared to richly textured incoming arms
      (unless the transparent center is an intentional opening in a 2x2 motif)
    - Whole-intersection inner-corner composition: matches every inner corner against its TRUE
      physically adjacent arm half-tile seam and validates ALL 4 arms (L, R, T, B) + center
      simultaneously via _evaluate_crossroad_coherence so 3 good sides + 1 pinched side is never accepted!
    """
    import math

    ts = max(8, int(tile_size))
    ht = ts // 2
    src = patch_3x3.copy()
    mat = _analyze_patch_materials(src, ts)
    empty_center = (
        not preserve_transparent_center
        and ts % 2 == 0
        and mat["center_opaque_ratio"] == 0
        and not mat["outer_is_transparent"]
        and all(src.pixel(x, y) >> 24 == 0
                for y in range(ts, 2 * ts) for x in range(ts, 2 * ts))
    )
    detailed_shifts = None
    if empty_center and (
        mat["contrast"] < 0.08
        or (mat["contrast"] >= 0.35 and _is_flat_concentric_ring(src, ts, mat))
    ):
        balance = max(0.18, min(0.65, float(rim_balance)))
        if mat["contrast"] < 0.08:
            detailed_shifts = _detailed_ring_shifts(
                src, ts, mat["cr"], mat["cg"], mat["cb"], balance
            )
        fill = _synthesize_interior_fill_from_ring(
            src, ts, mat=mat, st=ht, sb=ht, prefer_inner_boundary=True
        )
        painter = QPainter(src)
        painter.drawImage(ts, ts, fill)
        painter.end()
        if detailed_shifts is None:
            extent = max(1, round(3 * ts / 2 * (1 - balance) / 0.60))
            return _sweep_path_cap(_scale_path_cap(src, ts, extent), ts)
        bank_shifts = detailed_shifts
    is_inner = (lambda pixel: pixel >> 24 <= 20) if preserve_transparent_center else mat["is_pure_interior"]
    cr, cg, cb = mat["cr"], mat["cg"], mat["cb"]

    # Measure full bank/rim depth (outer + intermediate cliff/curb/outline) up to navigable inner surface
    top_tile = src.copy(ts, 0, ts, ts)
    bot_tile = src.copy(ts, 2 * ts, ts, ts)
    left_tile = src.copy(0, ts, ts, ts)
    right_tile = src.copy(2 * ts, ts, ts, ts)

    bank_t = _measure_bank_depth(top_tile, is_inner, "y", True)
    bank_b = _measure_bank_depth(bot_tile, is_inner, "y", False)
    bank_l = _measure_bank_depth(left_tile, is_inner, "x", True)
    bank_r = _measure_bank_depth(right_tile, is_inner, "x", False)

    # Target bank depth inside each half-tile (default ~40% of ht -> ~6px bank, ~20px uniform path width!)
    clamped_balance = max(0.18, min(0.65, float(rim_balance)))
    target_bank = max(3, int(round(ht * clamped_balance)))
    max_shift = max(0, ts - ht)

    def _calc_shift(bank_px: int) -> int:
        if target_bank < bank_px < ts - 2:
            return min(max_shift, bank_px - target_bank)
        return 0

    st = _calc_shift(bank_t)
    sb = _calc_shift(bank_b)
    sl = _calc_shift(bank_l)
    sr = _calc_shift(bank_r)
    if bank_shifts is not None:
        st, sb, sl, sr = bank_shifts
    elif preserve_outer_rim and not mat["outer_is_transparent"]:
        outer_depths = (
            _measure_outer_rim(top_tile, mat["is_outer"], "y", True),
            _measure_outer_rim(bot_tile, mat["is_outer"], "y", False),
            _measure_outer_rim(left_tile, mat["is_outer"], "x", True),
            _measure_outer_rim(right_tile, mat["is_outer"], "x", False),
        )
        banks = (bank_t, bank_b, bank_l, bank_r)
        if all(depth >= max(3, ts // 10) and bank >= ts * 0.7
               and bank - depth >= max(4, ts // 8)
               for depth, bank in zip(outer_depths, banks)):
            margin = max(1, round(ts / 16 + (clamped_balance - 0.4) * ht))
            st, sb, sl, sr = (
                min(shift, max(0, depth - margin))
                for shift, depth in zip((st, sb, sl, sr), outer_depths)
            )
    elif not mat["outer_is_transparent"] and not preserve_transparent_center:
        # Independently preserve multi-layer intermediate edges (cliffs, shores, foam, curbs)
        # on each side without forcing symmetric margins or slicing through characteristic rims.
        strict_outer = mat["is_strict_outer"]
        strict_depths = (
            _measure_outer_rim(top_tile, strict_outer, "y", True),
            _measure_outer_rim(bot_tile, strict_outer, "y", False),
            _measure_outer_rim(left_tile, strict_outer, "x", True),
            _measure_outer_rim(right_tile, strict_outer, "x", False),
        )
        banks = (bank_t, bank_b, bank_l, bank_r)
        adjusted_shifts: List[int] = []
        for bank_px, outer_px, shift in zip(banks, strict_depths, (st, sb, sl, sr)):
            if bank_px - outer_px >= 3 and shift > 0:
                margin = min(outer_px, max(1, round(ts / 16)))
                min_shift_for_interior = max(0, bank_px - max(2, ht - 2))
                safe_shift = max(min_shift_for_interior, min(shift, max(0, outer_px - margin)))
                adjusted_shifts.append(min(max_shift, safe_shift))
            else:
                adjusted_shifts.append(shift)
        st, sb, sl, sr = adjusted_shifts

    # Extract shifted outer corner half-tiles
    q_tl = src.copy(sl, st, ht, ht)
    q_tr = src.copy(3 * ts - ht - sr, st, ht, ht)
    q_bl = src.copy(sl, 3 * ts - ht - sb, ht, ht)
    q_br = src.copy(3 * ts - ht - sr, 3 * ts - ht - sb, ht, ht)

    if mat["outer_is_transparent"] and mat["center_opaque_ratio"] >= 0.99:
        def center_end(
            first: QImage, second: QImage, vertical: bool = False
        ) -> Tuple[QImage, QImage]:
            cap = QImage(ts if vertical else ht, ht if vertical else ts, QImage.Format.Format_ARGB32)
            cap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(cap)
            painter.drawImage(0, 0, first)
            painter.drawImage(ht if vertical else 0, 0 if vertical else ht, second)
            painter.end()
            adjusted = QImage(cap.size(), QImage.Format.Format_ARGB32)
            adjusted.fill(Qt.GlobalColor.transparent)
            for along in range(ht):
                visible = [across for across in range(ts)
                           if (cap.pixel(across, along) if vertical else
                               cap.pixel(along, across)) >> 24 > 180]
                offset = round((ts - 1 - min(visible) - max(visible)) / 2) if len(visible) >= 3 else 0
                if abs(offset) > ht // 2:
                    offset = 0
                for across in range(ts):
                    source = across - offset
                    if 0 <= source < ts:
                        if vertical:
                            adjusted.setPixel(across, along, cap.pixel(source, along))
                        else:
                            adjusted.setPixel(along, across, cap.pixel(along, source))
            second_x, second_y = (ht, 0) if vertical else (0, ht)
            return adjusted.copy(0, 0, ht, ht), adjusted.copy(second_x, second_y, ht, ht)

        q_tl, q_bl = center_end(q_tl, q_bl)
        q_tr, q_br = center_end(q_tr, q_br)
        q_tl, q_tr = center_end(q_tl, q_tr, vertical=True)
        q_bl, q_br = center_end(q_bl, q_br, vertical=True)

    # Align periodic symmetric edge strips so neither seam boundary lands on a deep tuft pinch
    dx_h = _choose_balanced_strip_phase(top_tile, bot_tile, is_inner, "h", st, sb, ts)
    dy_v = _choose_balanced_strip_phase(left_tile, right_tile, is_inner, "v", sl, sr, ts)

    q_top_l = _copy_cyclic_strip(top_tile, dx_h, st, ht, ht, "h", ts)
    q_top_r = _copy_cyclic_strip(top_tile, dx_h + ht, st, ht, ht, "h", ts)
    q_bot_l = _copy_cyclic_strip(bot_tile, dx_h, ts - ht - sb, ht, ht, "h", ts)
    q_bot_r = _copy_cyclic_strip(bot_tile, dx_h + ht, ts - ht - sb, ht, ht, "h", ts)

    q_left_t = _copy_cyclic_strip(left_tile, sl, dy_v, ht, ht, "v", ts)
    q_left_b = _copy_cyclic_strip(left_tile, sl, dy_v + ht, ht, ht, "v", ts)
    q_right_t = _copy_cyclic_strip(right_tile, ts - ht - sr, dy_v, ht, ht, "v", ts)
    q_right_b = _copy_cyclic_strip(right_tile, ts - ht - sr, dy_v + ht, ht, ht, "v", ts)

    # Align all 4 rounded/irregular outer corners in a SINGLE shared (cx_l, cx_r, cy_t, cy_b)
    # coordinate frame so that:
    # - Every outer corner meets its adjacent horizontal & vertical straight edges cleanly
    # - End-caps (CAP_W = TL+BL, CAP_E = TR+BR, CAP_N = TL+TR, CAP_S = BL+BR) and ISLAND
    #   share exact X/Y alignment with zero mid-cap horizontal or vertical steps!
    if not mat["outer_is_transparent"] and bank_shifts is None and not preserve_transparent_center:
        is_out = mat["is_outer"]
        cx_l, cx_r = sl, 3 * ts - ht - sr
        cy_t, cy_b = st, 3 * ts - ht - sb
        tl_tip_out = is_out(src.pixel(cx_l, cy_t))
        tr_tip_out = is_out(src.pixel(cx_r + ht - 1, cy_t))
        bl_tip_out = is_out(src.pixel(cx_l, cy_b + ht - 1))
        br_tip_out = is_out(src.pixel(cx_r + ht - 1, cy_b + ht - 1))

        def _tl_err(x: int, y: int) -> int:
            return (
                sum(is_out(src.pixel(x + ht - 1, y + k)) != is_out(q_top_r.pixel(0, k)) for k in range(ht))
                + sum(is_out(src.pixel(x + k, y + ht - 1)) != is_out(q_left_b.pixel(k, 0)) for k in range(ht))
            )

        def _tr_err(x: int, y: int) -> int:
            return (
                sum(is_out(src.pixel(x, y + k)) != is_out(q_top_l.pixel(ht - 1, k)) for k in range(ht))
                + sum(is_out(src.pixel(x + k, y + ht - 1)) != is_out(q_right_b.pixel(k, 0)) for k in range(ht))
            )

        def _bl_err(x: int, y: int) -> int:
            return (
                sum(is_out(src.pixel(x + ht - 1, y + k)) != is_out(q_bot_r.pixel(0, k)) for k in range(ht))
                + sum(is_out(src.pixel(x + k, y)) != is_out(q_left_t.pixel(k, ht - 1)) for k in range(ht))
            )

        def _br_err(x: int, y: int) -> int:
            return (
                sum(is_out(src.pixel(x, y + k)) != is_out(q_bot_l.pixel(ht - 1, k)) for k in range(ht))
                + sum(is_out(src.pixel(x + k, y)) != is_out(q_right_t.pixel(k, ht - 1)) for k in range(ht))
            )

        init_total = _tl_err(cx_l, cy_t) + _tr_err(cx_r, cy_t) + _bl_err(cx_l, cy_b) + _br_err(cx_r, cy_b)
        if init_total > 4:
            for _ in range(2):
                # Optimize shared left-column X (TL + BL together -> zero step in CAP_W!)
                best_xl = (_tl_err(cx_l, cy_t) + _bl_err(cx_l, cy_b), abs(cx_l - sl), cx_l)
                for x in range(sl, ts - ht + 1):
                    if (tl_tip_out and not is_out(src.pixel(x, cy_t))) or (bl_tip_out and not is_out(src.pixel(x, cy_b + ht - 1))):
                        continue
                    cand = (_tl_err(x, cy_t) + _bl_err(x, cy_b), abs(x - sl), x)
                    if cand < best_xl:
                        best_xl = cand
                cx_l = best_xl[2]

                # Optimize shared right-column X (TR + BR together -> zero step in CAP_E!)
                def_xr = 3 * ts - ht - sr
                best_xr = (_tr_err(cx_r, cy_t) + _br_err(cx_r, cy_b), abs(cx_r - def_xr), cx_r)
                for x in range(2 * ts, def_xr + 1):
                    if (tr_tip_out and not is_out(src.pixel(x + ht - 1, cy_t))) or (br_tip_out and not is_out(src.pixel(x + ht - 1, cy_b + ht - 1))):
                        continue
                    cand = (_tr_err(x, cy_t) + _br_err(x, cy_b), abs(x - def_xr), x)
                    if cand < best_xr:
                        best_xr = cand
                cx_r = best_xr[2]

                # Optimize shared top-row Y (TL + TR together -> zero step in CAP_N!)
                best_yt = (_tl_err(cx_l, cy_t) + _tr_err(cx_r, cy_t), abs(cy_t - st), cy_t)
                for y in range(st, ts - ht + 1):
                    if (tl_tip_out and not is_out(src.pixel(cx_l, y))) or (tr_tip_out and not is_out(src.pixel(cx_r + ht - 1, y))):
                        continue
                    cand = (_tl_err(cx_l, y) + _tr_err(cx_r, y), abs(y - st), y)
                    if cand < best_yt:
                        best_yt = cand
                cy_t = best_yt[2]

                # Optimize shared bottom-row Y (BL + BR together -> zero step in CAP_S!)
                def_yb = 3 * ts - ht - sb
                best_yb = (_bl_err(cx_l, cy_b) + _br_err(cx_r, cy_b), abs(cy_b - def_yb), cy_b)
                for y in range(2 * ts, def_yb + 1):
                    if (bl_tip_out and not is_out(src.pixel(cx_l, y + ht - 1))) or (br_tip_out and not is_out(src.pixel(cx_r + ht - 1, y + ht - 1))):
                        continue
                    cand = (_bl_err(cx_l, y) + _br_err(cx_r, y), abs(y - def_yb), y)
                    if cand < best_yb:
                        best_yb = cand
                cy_b = best_yb[2]

        q_tl = src.copy(cx_l, cy_t, ht, ht)
        q_tr = src.copy(cx_r, cy_t, ht, ht)
        q_bl = src.copy(cx_l, cy_b, ht, ht)
        q_br = src.copy(cx_r, cy_b, ht, ht)

        # When a tall asymmetric outer corner arch (e.g. perspective top cliff) spans more
        # than one half-tile vertically (cy_t + ht < ts), a rigid ht-row crop cuts off the
        # lower arch rows before they meet q_left_b / q_right_b, creating a sharp horizontal
        # step across top end-caps and bends. Map the final seam rows using nearest-neighbor
        # integer source rows down to (ts - 1) so the arch closes smoothly with 100% original
        # pixels and zero blur/interpolation.
        def _taper_corner_v(
            corner: QImage, cx: int, cy: int, v_edge: QImage, v_row: int, from_bottom: bool
        ) -> QImage:
            c_row = (ht - 1) if from_bottom else 0
            seam_err = sum(
                is_inner(corner.pixel(x, c_row)) != is_inner(v_edge.pixel(x, v_row))
                for x in range(ht)
            )
            if seam_err < 3:
                return corner
            gap = (ts - (cy + ht)) if from_bottom else (cy - 2 * ts)
            if gap <= 0:
                return corner
            out_c = corner.copy()
            span = max(3, min(ht // 2, 5))
            if from_bottom:
                start_y = ht - span
                src_start = cy + start_y
                src_end = ts - 1
                for i in range(span):
                    sy = src_start + int(round(i * (src_end - src_start) / max(1, span - 1)))
                    for x in range(ht):
                        out_c.setPixel(x, start_y + i, src.pixel(cx + x, sy))
            else:
                src_start = 2 * ts
                src_end = cy + span - 1
                for i in range(span):
                    sy = src_start + int(round(i * (src_end - src_start) / max(1, span - 1)))
                    for x in range(ht):
                        out_c.setPixel(x, i, src.pixel(cx + x, sy))
            return out_c

        q_tl = _taper_corner_v(q_tl, cx_l, cy_t, q_left_b, 0, from_bottom=True)
        q_tr = _taper_corner_v(q_tr, cx_r, cy_t, q_right_b, 0, from_bottom=True)
        q_bl = _taper_corner_v(q_bl, cx_l, cy_b, q_left_t, ht - 1, from_bottom=False)
        q_br = _taper_corner_v(q_br, cx_r, cy_b, q_right_t, ht - 1, from_bottom=False)

    # Check center tile: synthesize if transparent OR if flat/featureless while arm interiors are richly textured!
    center_tile = src.copy(ts, ts, ts, ts)
    c_alpha = _tile_alpha_ratio(center_tile)
    c_act = _tile_texture_activity(center_tile, cr, cg, cb) if c_alpha >= 0.999 else 0.0
    arm_inner_act = max(
        _tile_texture_activity(q_top_l, cr, cg, cb, 0, min(ht - 1, target_bank), ht, max(1, ht - target_bank)),
        _tile_texture_activity(q_bot_l, cr, cg, cb, 0, 0, ht, max(1, ht - target_bank)),
    )
    need_synth_center = not preserve_transparent_center and (
        (c_alpha < 0.999) or (c_act < 0.010 and arm_inner_act > 0.020)
    )
    if need_synth_center:
        filled = _synthesize_interior_fill_from_ring(
            src, ts, mat=mat, st=st, sb=sb, target_rim=target_bank
        )
        if c_alpha < 0.999:
            for y in range(ts):
                for x in range(ts):
                    if ((center_tile.pixel(x, y) >> 24) & 0xFF) <= 20:
                        center_tile.setPixel(x, y, filled.pixel(x, y))
        else:
            center_tile = filled
        p_fix = QPainter(src)
        p_fix.drawImage(ts, ts, center_tile)
        p_fix.end()

    res = QImage(2 * ts, 3 * ts, QImage.Format.Format_ARGB32)
    res.fill(QColor(0, 0, 0, 0))
    p = QPainter(res)

    # Row 0-1 (cols 0..1): 1x1 Island composed from the balanced outer corners
    p.drawImage(0, 0, q_tl)
    p.drawImage(ht, 0, q_tr)
    p.drawImage(0, ht, q_bl)
    p.drawImage(ht, ht, q_br)

    # Row 2-5 (cols 0..3): Official RPG Maker VX Ace 2x2 perimeter + center layout
    p.drawImage(0, 2 * ht, q_tl)
    p.drawImage(ht, 2 * ht, q_top_r)
    p.drawImage(2 * ht, 2 * ht, q_top_l)
    p.drawImage(3 * ht, 2 * ht, q_tr)

    p.drawImage(0, 3 * ht, q_left_b)
    p.drawImage(ht, 3 * ht, center_tile, ht, ht, ht, ht)
    p.drawImage(2 * ht, 3 * ht, center_tile, 0, ht, ht, ht)
    p.drawImage(3 * ht, 3 * ht, q_right_b)

    p.drawImage(0, 4 * ht, q_left_t)
    p.drawImage(ht, 4 * ht, center_tile, ht, 0, ht, ht)
    p.drawImage(2 * ht, 4 * ht, center_tile, 0, 0, ht, ht)
    p.drawImage(3 * ht, 4 * ht, q_right_t)

    p.drawImage(0, 5 * ht, q_bl)
    p.drawImage(ht, 5 * ht, q_bot_r)
    p.drawImage(2 * ht, 5 * ht, q_bot_l)
    p.drawImage(3 * ht, 5 * ht, q_br)
    p.end()

    # Row 0-1 (cols 2..3): Build ALL 4 Inner Corners anchored to their TRUE physically adjacent arm seams!
    # Tuple: (dest_x, dest_y, v_adj_quad, v_adj_row, h_adj_quad, h_adj_col, c_quad, cut_left, cut_top)
    inner_specs = (
        (2 * ht, 0,  q_left_b,  ht - 1, q_top_r, ht - 1, center_tile.copy(0, 0, ht, ht),  True,  True),
        (3 * ht, 0,  q_right_b, ht - 1, q_top_l, 0,      center_tile.copy(ht, 0, ht, ht), False, True),
        (2 * ht, ht, q_left_t,  0,      q_bot_r, ht - 1, center_tile.copy(0, ht, ht, ht), True,  False),
        (3 * ht, ht, q_right_t, 0,      q_bot_l, 0,      center_tile.copy(ht, ht, ht, ht), False, False),
    )

    def _seam_depth_x(quad: QImage, row_y: int, from_left: bool) -> int:
        d = 0
        for step in range(ht):
            x = step if from_left else (ht - 1 - step)
            if not is_inner(quad.pixel(x, row_y)):
                d = step + 1
            else:
                break
        return d

    def _seam_depth_y(quad: QImage, col_x: int, from_top: bool) -> int:
        d = 0
        for step in range(ht):
            y = step if from_top else (ht - 1 - step)
            if not is_inner(quad.pixel(col_x, y)):
                d = step + 1
            else:
                break
        return d

    def _target_seam_radii(
        v_quad: QImage, v_row: int, h_quad: QImage, h_col: int, cut_left: bool, cut_top: bool
    ) -> Tuple[int, int]:
        rx_med = _measure_bank_depth(v_quad, is_inner, "x", cut_left)
        ry_med = _measure_bank_depth(h_quad, is_inner, "y", cut_top)
        rx_seam = _seam_depth_x(v_quad, v_row, cut_left)
        ry_seam = _seam_depth_y(h_quad, h_col, cut_top)
        # Anchor inner corners to the adjacent arm seam bank depth so the center
        # crossroads surface matches the incoming arm width with zero seam step/pinch;
        # fall back to the median only when the seam profile deviates by 4px or more.
        rx = max(0, min(ht - 2, rx_seam if abs(rx_seam - rx_med) <= 3 else rx_med))
        ry = max(0, min(ht - 2, ry_seam if abs(ry_seam - ry_med) <= 3 else ry_med))
        return rx, ry

    def _build_radial_inner_quads() -> List[QImage]:
        quads: List[QImage] = []
        seam_band = max(2, min(4, ht // 4))
        strict_outer = mat["is_strict_outer"]
        for _, _, v_quad, v_row, h_quad, h_col, c_quad, cut_left, cut_top in inner_specs:
            rx, ry = _target_seam_radii(v_quad, v_row, h_quad, h_col, cut_left, cut_top)
            if rx == 0 and ry == 0:
                quads.append(c_quad.copy())
                continue
            q = QImage(ht, ht, QImage.Format.Format_ARGB32)
            q.fill(Qt.GlobalColor.transparent)
            rx_f = float(max(1, rx))
            ry_f = float(max(1, ry))
            ox = min(rx, _measure_outer_rim(v_quad, strict_outer, "x", cut_left))
            oy = min(ry, _measure_outer_rim(h_quad, strict_outer, "y", cut_top))
            has_two_layer = (
                not mat["outer_is_transparent"]
                and rx >= 3
                and ry >= 3
                and ((rx - ox >= 2) or (ry - oy >= 2))
                and (ox > 0 or oy > 0)
            )
            ox_f = float(max(0.5, ox))
            oy_f = float(max(0.5, oy))
            for y in range(ht):
                for x in range(ht):
                    dx = x if cut_left else (ht - 1 - x)
                    dy = y if cut_top else (ht - 1 - y)
                    v_sy = (ht - 1 - dy) if v_row == ht - 1 else dy
                    h_sx = (ht - 1 - dx) if h_col == ht - 1 else dx
                    nx = dx / rx_f
                    ny = dy / ry_f
                    r_norm = math.sqrt(nx * nx + ny * ny)
                    if r_norm <= 1.25:
                        if has_two_layer:
                            r_outer = math.sqrt((dx / ox_f) ** 2 + (dy / oy_f) ** 2)
                            if r_outer <= 1.0 and (ox > 0 or oy > 0):
                                use_v = (nx >= ny and ox > 0) or (oy == 0)
                                if use_v:
                                    sample_d = min(max(0, ox - 1), int(round(r_outer * ox_f)))
                                    sx = sample_d if cut_left else (ht - 1 - sample_d)
                                    cand = v_quad.pixel(sx, v_sy)
                                else:
                                    sample_d = min(max(0, oy - 1), int(round(r_outer * oy_f)))
                                    sy = sample_d if cut_top else (ht - 1 - sample_d)
                                    cand = h_quad.pixel(h_sx, sy)
                            else:
                                r_o_b = r_norm / max(1e-4, r_outer)
                                band_t = max(0.0, min(1.25, (r_norm - r_o_b) / max(1e-4, 1.0 - r_o_b)))
                                use_v = (nx >= ny and rx > ox) or (ry <= oy)
                                v_d = min(ht - 1, int(round(ox + band_t * max(1, rx - ox))))
                                h_d = min(ht - 1, int(round(oy + band_t * max(1, ry - oy))))
                                v_cand = v_quad.pixel(v_d if cut_left else (ht - 1 - v_d), v_sy)
                                h_cand = h_quad.pixel(h_sx, h_d if cut_top else (ht - 1 - h_d))
                                cand = v_cand if use_v else h_cand
                                if strict_outer(cand) or (r_norm <= 0.95 and is_inner(cand)):
                                    alt = h_cand if use_v else v_cand
                                    if not strict_outer(alt) and not is_inner(alt):
                                        cand = alt
                        elif nx >= ny:
                            sample_d = min(ht - 1, int(round(r_norm * rx_f)))
                            sx = sample_d if cut_left else (ht - 1 - sample_d)
                            cand = v_quad.pixel(sx, v_sy)
                        else:
                            sample_d = min(ht - 1, int(round(r_norm * ry_f)))
                            sy = sample_d if cut_top else (ht - 1 - sample_d)
                            cand = h_quad.pixel(h_sx, sy)
                        if r_norm <= 1.0 or not is_inner(cand):
                            q.setPixel(x, y, cand)
                        else:
                            if nx >= ny and is_inner(v_quad.pixel(x, v_sy)):
                                q.setPixel(x, y, v_quad.pixel(x, v_sy))
                            elif is_inner(h_quad.pixel(h_sx, y)):
                                q.setPixel(x, y, h_quad.pixel(h_sx, y))
                            else:
                                q.setPixel(x, y, c_quad.pixel(x, y))
                    else:
                        if dy < seam_band and is_inner(v_quad.pixel(x, v_sy)):
                            q.setPixel(x, y, v_quad.pixel(x, v_sy))
                        elif dx < seam_band and is_inner(h_quad.pixel(h_sx, y)):
                            q.setPixel(x, y, h_quad.pixel(h_sx, y))
                        else:
                            q.setPixel(x, y, c_quad.pixel(x, y))
            quads.append(q)
        return quads

    def _build_companion_inner_quads() -> Optional[List[QImage]]:
        if (
            companion_2x2 is None
            or companion_2x2.width() < 2 * ts
            or companion_2x2.height() < 2 * ts
        ):
            return None
        quads: List[QImage] = []
        max_ic_shift = max(0, ts - ht)
        for _, _, v_quad, v_row, h_quad, h_col, _, cut_left, cut_top in inner_specs:
            rx, ry = _target_seam_radii(v_quad, v_row, h_quad, h_col, cut_left, cut_top)
            best_off: Optional[Tuple[int, int, float]] = None
            best_score = 1e9
            for sy_off in range(max_ic_shift + 1):
                for sx_off in range(max_ic_shift + 1):
                    d_x = 0
                    for step in range(ht):
                        px_c = (ts + sx_off + step) if cut_left else (ts - 1 - sx_off - step)
                        py_c = (ts + sy_off) if cut_top else (ts - 1 - sy_off)
                        if not is_inner(companion_2x2.pixel(px_c, py_c)):
                            d_x = step + 1
                        else:
                            break
                    d_y = 0
                    for step in range(ht):
                        px_c = (ts + sx_off) if cut_left else (ts - 1 - sx_off)
                        py_c = (ts + sy_off + step) if cut_top else (ts - 1 - sy_off - step)
                        if not is_inner(companion_2x2.pixel(px_c, py_c)):
                            d_y = step + 1
                        else:
                            break
                    # Reject any offset that cuts significantly deeper than the arm's seam (prevents pinching!)
                    if d_x > rx + 1 or d_x < rx - 2 or d_y > ry + 1 or d_y < ry - 2:
                        continue
                    rgb_err = 0.0
                    for u in range(ht):
                        cx_v = (ts + sx_off + u) if cut_left else (ts - sx_off - ht + u)
                        cy_v = (ts + sy_off) if cut_top else (ts - 1 - sy_off)
                        rgb_err += _rgba_dist(
                            companion_2x2.pixel(cx_v, cy_v), v_quad.pixel(u, v_row)
                        )
                        cx_h = (ts + sx_off) if cut_left else (ts - 1 - sx_off)
                        cy_h = (ts + sy_off + u) if cut_top else (ts - sy_off - ht + u)
                        rgb_err += _rgba_dist(
                            companion_2x2.pixel(cx_h, cy_h), h_quad.pixel(h_col, u)
                        )
                    mean_err = rgb_err / float(2 * ht)
                    pinch_pen = max(0, d_x - rx) * 0.06 + max(0, d_y - ry) * 0.06
                    score = mean_err + (abs(d_x - rx) + abs(d_y - ry)) * 0.03 + pinch_pen
                    if score < best_score:
                        best_score = score
                        best_off = (sx_off, sy_off, mean_err)
            if best_off is None or best_off[2] > 0.12:
                return None
            sx_off, sy_off, _ = best_off
            q = QImage(ht, ht, QImage.Format.Format_ARGB32)
            q.fill(Qt.GlobalColor.transparent)
            for y in range(ht):
                for x in range(ht):
                    src_x = (ts + sx_off + x) if cut_left else (ts - sx_off - ht + x)
                    src_y = (ts + sy_off + y) if cut_top else (ts - sy_off - ht + y)
                    q.setPixel(x, y, companion_2x2.pixel(src_x, src_y))
            quads.append(q)
        return quads

    # Validate ALL 4 inner corners jointly as ONE coherent crossroad (never 3 good + 1 pinched!)
    rad_quads = _build_radial_inner_quads()
    comp_quads = _build_companion_inner_quads()
    chosen_quads = rad_quads
    if comp_quads is not None:
        comp_eval = _evaluate_crossroad_coherence(
            comp_quads,
            q_top_l, q_top_r, q_bot_l, q_bot_r,
            q_left_t, q_left_b, q_right_t, q_right_b,
            is_inner, ts,
        )
        if comp_eval["coherent"]:
            # Companion crops can erode the inner corner's bank wedge (leaking inner
            # surface water right up to the outer tile corner) while keeping the seam
            # edges intact. Refill those interior wedge cells from the radial bank
            # without touching seam rows/columns so every corner keeps its shoreline.
            repaired: List[QImage] = []
            for (_, _, v_quad, v_row, h_quad, h_col, _, cut_left, cut_top), cq, rq in zip(
                inner_specs, comp_quads, rad_quads
            ):
                rx, ry = _target_seam_radii(v_quad, v_row, h_quad, h_col, cut_left, cut_top)
                rx_f = float(max(1, rx))
                ry_f = float(max(1, ry))
                q2 = cq.copy()
                for y in range(ht):
                    for x in range(ht):
                        dx = x if cut_left else (ht - 1 - x)
                        dy = y if cut_top else (ht - 1 - y)
                        if dx < 1 or dy < 1:
                            continue
                        if (dx / rx_f) ** 2 + (dy / ry_f) ** 2 > 1.0:
                            continue
                        if is_inner(q2.pixel(x, y)) and not is_inner(rq.pixel(x, y)):
                            q2.setPixel(x, y, rq.pixel(x, y))
                repaired.append(q2)
            chosen_quads = repaired

    p_inner = QPainter(res)
    for (dest_x, dest_y, *_), quad in zip(inner_specs, chosen_quads):
        p_inner.drawImage(dest_x, dest_y, quad)
    p_inner.end()

    if detailed_shifts is not None:
        _anchor_path_seams(res, ts)
    return res


def _is_closed_2x2_patch(patch_2x2: QImage, ts: int) -> Tuple[bool, Tuple[int, int, int, int]]:
    """
    Detects whether a 2x2 tilesheet block (2*ts x 2*ts) is a closed circular/tight
    central patch surrounded by a different outer background material (e.g. LPC 2x2
    dirt-in-grass or island-in-water inner-corner blocks), where naive half-tile
    duplication would leave outer-material walls on the horizontal/vertical edges.
    Returns (is_closed_tight_patch, (ix0, ix1, iy0, iy1)) of the central interior span.
    """
    ht = ts // 2
    if all(patch_2x2.pixel(ts + dx, ts + dy) >> 24 <= 20
           for dy in range(-2, 2) for dx in range(-2, 2)):
        if all(patch_2x2.pixel(ts + dx, ts + dy) >> 24 <= 20
               for dx in (-ht, ht - 1) for dy in (-ht, ht - 1)):
            return False, (ht, 3 * ht - 1, ht, 3 * ht - 1)
        opaque_border = sum(
            patch_2x2.pixel(x, y) >> 24 > 180
            for k in range(2 * ts)
            for x, y in ((k, 0), (k, 2 * ts - 1), (0, k), (2 * ts - 1, k))
        )
        if opaque_border < 4 * ts:
            return False, (ht, 3 * ht - 1, ht, 3 * ht - 1)
        ix0 = ix1 = iy0 = iy1 = ts
        while ix0 > 0 and patch_2x2.pixel(ix0 - 1, ts) >> 24 <= 20:
            ix0 -= 1
        while ix1 < 2 * ts - 1 and patch_2x2.pixel(ix1 + 1, ts) >> 24 <= 20:
            ix1 += 1
        while iy0 > 0 and patch_2x2.pixel(ts, iy0 - 1) >> 24 <= 20:
            iy0 -= 1
        while iy1 < 2 * ts - 1 and patch_2x2.pixel(ts, iy1 + 1) >> 24 <= 20:
            iy1 += 1
        is_tight = (ix0 > ht - 2) or (ix1 < 3 * ht + 1) or (iy0 > ht - 2) or (iy1 < 3 * ht + 1)
        return (is_tight and ix1 - ix0 >= 6 and iy1 - iy0 >= 6), (ix0, ix1, iy0, iy1)
    inner_px = [
        patch_2x2.pixel(ts + dx, ts + dy)
        for dy in range(-3, 3)
        for dx in range(-3, 3)
        if ((patch_2x2.pixel(ts + dx, ts + dy) >> 24) & 0xFF) > 180
    ]
    if len(inner_px) < 18:
        return False, (ht, 3 * ht - 1, ht, 3 * ht - 1)

    cr, cg, cb = _median_rgb(inner_px)
    in_m = (cr + cg + cb) / 3.0
    in_c = (cr - in_m, cg - in_m, cb - in_m)
    in_chroma_mag = (abs(in_c[0]) + abs(in_c[1]) + abs(in_c[2])) / (3.0 * 255.0)
    center_luma = 0.299 * cr + 0.587 * cg + 0.114 * cb

    outer_px: List[int] = []
    for k in range(2 * ts):
        for sx, sy in ((k, 0), (k, 2 * ts - 1), (0, k), (2 * ts - 1, k)):
            p = patch_2x2.pixel(sx, sy)
            if ((p >> 24) & 0xFF) > 20:
                outer_px.append(p)
    if not outer_px:
        return False, (ht, 3 * ht - 1, ht, 3 * ht - 1)
    orr, org, orb = _median_rgb(outer_px)
    contrast = (abs(orr - cr) + abs(org - cg) + abs(orb - cb)) / (3.0 * 255.0)
    if contrast < 0.08:
        return False, (ht, 3 * ht - 1, ht, 3 * ht - 1)

    def _is_in(p: int) -> bool:
        if ((p >> 24) & 0xFF) <= 180:
            return False
        luma = 0.299 * ((p >> 16) & 0xFF) + 0.587 * ((p >> 8) & 0xFF) + 0.114 * (p & 0xFF)
        if luma < center_luma * 0.65:
            return False
        if _pixel_dist_from_rgb(p, orr, org, orb) < _pixel_dist_from_rgb(p, cr, cg, cb) * 0.90:
            return False
        if in_chroma_mag >= 0.04:
            r, g, b = (p >> 16) & 0xFF, (p >> 8) & 0xFF, p & 0xFF
            m = (r + g + b) / 3.0
            cd = (abs((r - m) - in_c[0]) + abs((g - m) - in_c[1]) + abs((b - m) - in_c[2])) / (3.0 * 255.0)
            if cd > 0.11:
                return False
        return True

    ix0 = ts
    while ix0 > 0 and _is_in(patch_2x2.pixel(ix0 - 1, ts)):
        ix0 -= 1
    ix1 = ts
    while ix1 < 2 * ts - 1 and _is_in(patch_2x2.pixel(ix1 + 1, ts)):
        ix1 += 1
    iy0 = ts
    while iy0 > 0 and _is_in(patch_2x2.pixel(ts, iy0 - 1)):
        iy0 -= 1
    iy1 = ts
    while iy1 < 2 * ts - 1 and _is_in(patch_2x2.pixel(ts, iy1 + 1)):
        iy1 += 1

    # Tight/closed patch: interior does not extend past the half-tile boundaries (ht .. 3*ht-1)
    is_tight = (ix0 > ht - 2) or (ix1 < 3 * ht + 1) or (iy0 > ht - 2) or (iy1 < 3 * ht + 1)
    has_valid_core = (ix1 - ix0 >= 6) and (iy1 - iy0 >= 6)
    return (is_tight and has_valid_core), (ix0, ix1, iy0, iy1)


def _has_detailed_2x2_contour(patch: QImage, ts: int) -> bool:
    """Detect pixel-scale irregularities that would be lost by downscaling."""
    center = [
        patch.pixel(x, y)
        for y in range(ts - 3, ts + 3)
        for x in range(ts - 3, ts + 3)
        if patch.pixel(x, y) >> 24 > 180
    ]
    if not center:
        return False
    core = QColor(*_median_rgb(center)).rgba()
    radius = max(2, 5 * ts // 16)
    curvature = 0
    samples = 0
    for horizontal in (True, False):
        for direction in (-1, 1):
            depths = []
            for along in range(ts - radius, ts + radius):
                depth = 0
                for step in range(1, ts):
                    x = along if horizontal else ts + direction * step
                    y = ts + direction * step if horizontal else along
                    if _rgba_dist(patch.pixel(x, y), core) > 0.12:
                        break
                    depth = step
                depths.append(depth)
            for i in range(1, len(depths) - 1):
                curvature += abs(depths[i - 1] - 2 * depths[i] + depths[i + 1])
                samples += 1
    return samples > 0 and curvature / samples > 2.5 * max(1.0, ts / 32.0)


def _sweep_path_cap(cap: QImage, ts: int) -> QImage:
    """Extend a complete, tile-sized motif into connected path quadrants."""
    from math import hypot, pi, sin

    half = ts // 2
    result = QImage(2 * ts, 3 * ts, QImage.Format.Format_ARGB32)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.drawImage(0, 0, cap)
    painter.end()
    # Keep the sampled chord within the central material, including transparent openings.
    core = cap.pixel(half - 1, half - 1)

    def chord_span(horizontal: bool) -> int:
        limit = max(2, half // 4)
        for step in range(1, limit + 1):
            for sign in (-1, 1):
                x = half - 1 + sign * step if horizontal else half - 1
                y = half - 1 if horizontal else half - 1 + sign * step
                if _rgba_dist(cap.pixel(x, y), core) > 0.22:
                    return step - 1
        return limit

    span_x, span_y = chord_span(True), chord_span(False)

    def tangent(i: int, span: int) -> int:
        position = i if i < half else ts - 1 - i
        direction = 1 if i < half else -1
        return half - 1 - direction * round(span * sin(pi * position / (half - 1)))

    for quadrant, mapping in SUBTILES_VX_ACE.items():
        right, bottom = quadrant % 2, quadrant // 2
        for state, (hx, hy) in mapping.items():
            for y in range(half):
                for x in range(half):
                    u, v = right * half + x, bottom * half + y
                    sx, sy = u, v
                    if state == QUAD_EDGE_H:
                        sx = tangent(u, span_x)
                    elif state == QUAD_EDGE_V:
                        sy = tangent(v, span_y)
                    elif state == QUAD_CENTER:
                        sx, sy = tangent(u, span_x), tangent(v, span_y)
                    elif state == QUAD_INNER_CORNER:
                        dx = ts - 1 - u if right else u
                        dy = ts - 1 - v if bottom else v
                        depth = min(half - 1, round(hypot(dx, dy)))
                        if dx >= dy:
                            sx = ts - 1 - depth if right else depth
                            sy = tangent(v, span_y)
                        else:
                            sx = tangent(u, span_x)
                            sy = ts - 1 - depth if bottom else depth
                    result.setPixel(hx * half + x, hy * half + y, cap.pixel(sx, sy))
    return result


def _anchor_path_seams(result: QImage, ts: int) -> None:
    ht = ts // 2
    for i in range(ht):
        result.setPixel(2 * ht, 2 * ht + i, result.pixel(ht - 1, i))
        result.setPixel(2 * ht - 1, 2 * ht + i, result.pixel(ht - 1, i))
        result.setPixel(2 * ht, 5 * ht + i, result.pixel(ht - 1, ht + i))
        result.setPixel(2 * ht - 1, 5 * ht + i, result.pixel(ht - 1, ht + i))
        result.setPixel(i, 4 * ht, result.pixel(i, ht - 1))
        result.setPixel(i, 4 * ht - 1, result.pixel(i, ht - 1))
        result.setPixel(3 * ht + i, 4 * ht, result.pixel(ht + i, ht - 1))
        result.setPixel(3 * ht + i, 4 * ht - 1, result.pixel(ht + i, ht - 1))
    for i in range(ht):
        result.setPixel(2 * ht + i, 0, result.pixel(i, 4 * ht - 1))
        result.setPixel(3 * ht + i, 0, result.pixel(3 * ht + i, 4 * ht - 1))
        result.setPixel(2 * ht + i, 2 * ht - 1, result.pixel(i, 4 * ht))
        result.setPixel(3 * ht + i, 2 * ht - 1, result.pixel(3 * ht + i, 4 * ht))
        result.setPixel(2 * ht, i, result.pixel(2 * ht - 1, 2 * ht + i))
        result.setPixel(4 * ht - 1, i, result.pixel(2 * ht, 2 * ht + i))
        result.setPixel(2 * ht, ht + i, result.pixel(2 * ht - 1, 5 * ht + i))
        result.setPixel(4 * ht - 1, ht + i, result.pixel(2 * ht, 5 * ht + i))


def _scale_path_cap(patch: QImage, ts: int, extent: int) -> QImage:
    mid = patch.width() // 2
    if extent == mid:
        return patch.scaled(ts, ts)
    last = patch.width() - 1
    region = QImage(2 * extent, 2 * extent, QImage.Format.Format_ARGB32)
    region.fill(Qt.GlobalColor.transparent)
    for y in range(2 * extent):
        sy = max(0, min(last, mid - extent + y))
        for x in range(2 * extent):
            sx = max(0, min(last, mid - extent + x))
            region.setPixel(x, y, patch.pixel(sx, sy))
    return region.scaled(ts, ts)


def _has_compact_pixel_detail(patch: QImage, ts: int) -> bool:
    step = max(1, ts // 32)
    center = {patch.pixel(ts + x * step, ts + y * step)
              for y in range(-3, 3) for x in range(-3, 3)}
    if len(center) > 4:
        return False
    half = ts // 2
    detailed = total = 0
    for y in range(ts - half, ts + half - 2 * step, 2 * step):
        for x in range(ts - half, ts + half - 2 * step, 2 * step):
            colors = {patch.pixel(x + dx * step, y + dy * step)
                      for dy in range(3) for dx in range(3)}
            detailed += len(colors) >= 5
            total += 1
    return detailed > 0 and detailed * 25 >= total


def _has_compact_intermediate_rim(patch: QImage, ts: int) -> bool:
    center = [patch.pixel(x, y) for y in range(ts - 3, ts + 3)
              for x in range(ts - 3, ts + 3) if patch.pixel(x, y) >> 24 > 180]
    border = [patch.pixel(x, y) for k in range(2 * ts)
              for x, y in ((k, 0), (k, 2 * ts - 1), (0, k), (2 * ts - 1, k))
              if patch.pixel(x, y) >> 24 > 180]
    if len(center) < 18 or len(border) < 4 * ts:
        return False
    core, outer = _median_rgb(center), _median_rgb(border)
    if sum(abs(a - b) for a, b in zip(core, outer)) < 60:
        return False
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        pixels = [patch.pixel(ts + dx * r, ts + dy * r) for r in range(2, ts)]
        count = sum(p >> 24 > 180 and _pixel_dist_from_rgb(p, *core) > 0.13
                    and _pixel_dist_from_rgb(p, *outer) > 0.13 for p in pixels)
        if count < max(3, ts // 8):
            return False
    return True


def _outlined_2x2_bounds(patch: QImage, ts: int) -> Optional[Tuple[int, int, int, int]]:
    """Recognize a compact outline even when its interior matches the background."""
    if ts % 2:
        return None
    center = [patch.pixel(x, y) for y in range(ts - 3, ts + 3)
              for x in range(ts - 3, ts + 3)]
    if any(p >> 24 <= 180 for p in center):
        return None
    cr, cg, cb = _median_rgb(center)
    border = [patch.pixel(x, y) for k in range(2 * ts)
              for x, y in ((k, 0), (k, 2 * ts - 1), (0, k), (2 * ts - 1, k))]
    if any(p >> 24 <= 180 for p in border):
        return None
    outside = _median_rgb(border)
    if sum(abs(a - b) for a, b in zip((cr, cg, cb), outside)) >= 30:
        return None
    if sum(_pixel_dist_from_rgb(p, cr, cg, cb) > 0.12 for p in border) > len(border) // 20:
        return None

    def contour_radius(dx: int, dy: int) -> Optional[int]:
        hits = []
        for offset in range(-2, 3):
            samples = [
                _pixel_dist_from_rgb(patch.pixel(ts + dx * r + dy * offset,
                                                ts + dy * r - dx * offset), cr, cg, cb)
                for r in range(2, ts - 2)
            ]
            edge = next((r + 2 for r, value in enumerate(samples) if value > 0.12), None)
            if edge is not None and any(value < 0.08 for value in samples[edge:]):
                hits.append(edge)
        if len(hits) < 4:
            return None
        return sorted(hits)[len(hits) // 2]

    radii = [contour_radius(dx, dy) for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))]
    if any(radius is None for radius in radii):
        return None
    radii = [radius for radius in radii if radius is not None]
    if min(radii) < max(3, ts // 4) or max(radii) > ts * 0.65:
        return None
    diagonals = [contour_radius(dx, dy) for dx, dy in ((-1, -1), (1, -1), (-1, 1), (1, 1))]
    if sum(radius is not None and radius >= max(2, ts // 6) for radius in diagonals) < 3:
        return None
    left, right, top, bottom = radii
    return ts - left, ts + right - 1, ts - top, ts + bottom - 1


def _centered_path_source(patch: QImage, ts: int, rim_balance: float) -> Optional[QImage]:
    """Sweep a centered terrain motif along each arm of a blob tile."""
    mid = patch.width() // 2
    if patch.width() != patch.height() or ts % 2:
        return None
    # Compare against the actual surround, including its alpha channel.
    def channels(x: int, y: int) -> Tuple[int, int, int, int]:
        return patch.pixelColor(x, y).getRgb()

    def median(points):
        samples = [channels(x, y) for x, y in points]
        return tuple(sorted(values)[len(samples) // 2] for values in zip(*samples))

    core = median((mid + x, mid + y) for x in range(-2, 2) for y in range(-2, 2))
    last = patch.width() - 1
    outside = median((x, y) for k in range(0, last + 1, 2)
                     for x, y in ((k, 0), (k, last), (0, k), (last, k)))

    def distance(a, b):
        return sum(abs(u - v) for u, v in zip(a, b))

    if distance(core, outside) < 30:
        return None
    radii = []
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        for r in range(2, mid):
            sample = channels(mid + dx * r, mid + dy * r)
            if distance(sample, outside) < distance(sample, core):
                radii.append(r)
                break
    if len(radii) != 4 or min(radii) < 4:
        return None
    # A missing rectangular center tile belongs to the ring-fill workflow.
    if core[3] == 0 and all(channels(mid + x, mid + y)[3] == 0
                            for x in (-ts // 2, ts // 2 - 1)
                            for y in (-ts // 2, ts // 2 - 1)):
        return None

    # A full-width block already supplies edge strips and interior texture.
    # Only compact islands need the tangent sweep.
    diagonal = max(2, round(min(radii) * 0.85))
    core_corners = [channels(mid + dx, mid + dy) for dx in (-diagonal, diagonal)
                    for dy in (-diagonal, diagonal)]
    rectangular_core = all(distance(sample, core) < distance(sample, outside)
                           for sample in core_corners)
    if rectangular_core or max(radii) > ts * 0.65:
        return None
    balance = max(0.18, min(0.65, float(rim_balance)))
    default_extent = min(mid, max(2 * sorted(radii)[1], max(radii) + 2))
    extent = max(1, round(default_extent * (1 - balance) / 0.60))
    return _sweep_path_cap(_scale_path_cap(patch, ts, extent), ts)


def synthesize_vx_ace_from_2x2(
    patch_2x2: QImage, tile_size: int = 32, rim_balance: float = 0.40
) -> QImage:
    """
    Converts a 2x2 tilesheet block (4 tiles = 4x4 half-tiles) into a complete
    RPG Maker VX Ace (2x3 tiles = 4x6 half-tiles) autotile source image.
    Handles BOTH standard full-width 2x2 blocks AND closed circular/tight 2x2
    patches (e.g. dirt-in-grass medallions), sampling edge strips strictly from
    the flat central tangent chord and the center strictly from the inscribed
    pure-interior core so paths connect continuously without repeating circles
    or outer-material divider walls.
    """
    ts = max(8, int(tile_size))
    ht = ts // 2
    if patch_2x2.format() != QImage.Format.Format_ARGB32:
        patch_2x2 = patch_2x2.convertToFormat(QImage.Format.Format_ARGB32)
    outlined = _outlined_2x2_bounds(patch_2x2, ts)
    is_tight, (ix0, ix1, iy0, iy1) = _is_closed_2x2_patch(patch_2x2, ts)
    if outlined is not None:
        is_tight = True
        ix0, ix1, iy0, iy1 = outlined
    irregular_contour = is_tight and _has_detailed_2x2_contour(patch_2x2, ts)
    multilayer = (
        is_tight and max(ix1 - ix0, iy1 - iy0) <= ts // 2
        and _has_compact_intermediate_rim(patch_2x2, ts)
    )
    compact_detail = is_tight and (outlined is not None or (
        not irregular_contour and (multilayer or _has_compact_pixel_detail(patch_2x2, ts))
    ))
    detailed_contour = irregular_contour or compact_detail
    if not detailed_contour:
        centered = _centered_path_source(patch_2x2, ts, rim_balance)
        if centered is not None:
            return centered
    virtual_3x3 = QImage(3 * ts, 3 * ts, QImage.Format.Format_ARGB32)
    virtual_3x3.fill(QColor(0, 0, 0, 0))
    p = QPainter(virtual_3x3)
    # Corners
    p.drawImage(0, 0, patch_2x2, 0, 0, ts, ts)                       # TL
    p.drawImage(2 * ts, 0, patch_2x2, ts, 0, ts, ts)                 # TR
    p.drawImage(0, 2 * ts, patch_2x2, 0, ts, ts, ts)                 # BL
    p.drawImage(2 * ts, 2 * ts, patch_2x2, ts, ts, ts, ts)           # BR

    if is_tight:
        p.end()
        # Use flat middle tangent chord (~55% of radius) for smooth straight edges (zero wavy scallops!)
        rx_core = max(2, int((ix1 - ix0) * 0.28))
        ry_core = max(2, int((iy1 - iy0) * 0.28))
        cx_mid = (ix0 + ix1) // 2
        cy_mid = (iy0 + iy1) // 2
        if compact_detail:
            # Sample inside the actual core, not the rim around an asymmetric motif.
            cx_mid = cy_mid = ts
            rx_core = max(2, int(min(ts - ix0, ix1 - ts) * 0.45))
            ry_core = max(2, int(min(ts - iy0, iy1 - ts) * 0.45))
        sx0, sx1 = max(ix0 + 1, cx_mid - rx_core), min(ix1 - 1, cx_mid + rx_core)
        sy0, sy1 = max(iy0 + 1, cy_mid - ry_core), min(iy1 - 1, cy_mid + ry_core)
        sw_span = max(1, sx1 - sx0 + 1)
        sh_span = max(1, sy1 - sy0 + 1)

        # Seamless Top & Bottom edges (strictly inside flat tangent chord -> zero vertical walls!)
        for x in range(ts):
            src_x = sx0 + _tri_wave(x, sw_span)
            for y in range(ts):
                virtual_3x3.setPixel(ts + x, y, patch_2x2.pixel(src_x, y))
                virtual_3x3.setPixel(ts + x, 2 * ts + y, patch_2x2.pixel(src_x, ts + y))
        # Seamless Left & Right edges (strictly inside flat tangent chord -> zero horizontal walls!)
        for y in range(ts):
            src_y = sy0 + _tri_wave(y, sh_span)
            for x in range(ts):
                virtual_3x3.setPixel(x, ts + y, patch_2x2.pixel(x, src_y))
                virtual_3x3.setPixel(2 * ts + x, ts + y, patch_2x2.pixel(ts + x, src_y))
        # Pure inscribed interior center (guaranteed 100% inside circular patch -> zero outer specks!)
        for y in range(ts):
            src_y = sy0 + _tri_wave(y, sh_span)
            for x in range(ts):
                src_x = sx0 + _tri_wave(x, sw_span)
                virtual_3x3.setPixel(ts + x, ts + y, patch_2x2.pixel(src_x, src_y))
        if detailed_contour:
            # The 3x3 synthesizer interprets balance as bank width, not surface width.
            rim_balance = 0.8 - max(0.18, min(0.65, float(rim_balance)))
        bank_shifts = None
        if outlined is not None:
            target_bank = max(3, round(ht * max(0.18, min(0.65, rim_balance))))

            def shift(depth: int) -> int:
                return max(0, min(ht, depth - target_bank))

            bank_shifts = (
                shift(iy0), shift(2 * ts - 1 - iy1),
                shift(ix0), shift(2 * ts - 1 - ix1),
            )
        result = synthesize_vx_ace_from_3x3(
            virtual_3x3, ts, rim_balance=rim_balance,
            preserve_transparent_center=compact_detail and all(
                patch_2x2.pixel(ts + dx, ts + dy) >> 24 <= 20
                for dy in range(-2, 2) for dx in range(-2, 2)
            ),
            bank_shifts=bank_shifts,
            preserve_outer_rim=compact_detail and outlined is None,
        )
        if compact_detail:
            # Anchor the arm and inner-corner seams to their adjoining source quadrants.
            _anchor_path_seams(result, ts)
        return result

    # Standard full-width 2x2 block
    p.drawImage(ts, 0, patch_2x2, ht, 0, ht, ts)
    p.drawImage(ts + ht, 0, patch_2x2, ts, 0, ht, ts)
    p.drawImage(ts, 2 * ts, patch_2x2, ht, ts, ht, ts)
    p.drawImage(ts + ht, 2 * ts, patch_2x2, ts, ts, ht, ts)
    p.drawImage(0, ts, patch_2x2, 0, ht, ts, ht)
    p.drawImage(0, ts + ht, patch_2x2, 0, ts, ts, ht)
    p.drawImage(2 * ts, ts, patch_2x2, ts, ht, ts, ht)
    p.drawImage(2 * ts, ts + ht, patch_2x2, ts, ts, ts, ht)
    p.drawImage(ts, ts, patch_2x2, ht, ht, ts, ts)
    p.end()
    return synthesize_vx_ace_from_3x3(virtual_3x3, ts, rim_balance=rim_balance)


def analyze_tileset_region(
    sheet: QImage,
    col: int,
    row: int,
    w_tiles: int = 1,
    h_tiles: int = 1,
    tile_size: int = 32,
) -> Dict[str, Any]:
    """
    Analyzes actual pixel content, transparency, and border continuity of a
    selected tileset region to suggest the best autotile synthesis mode.
    """
    ts = max(8, int(tile_size))
    w_t = max(1, int(w_tiles))
    h_t = max(1, int(h_tiles))

    if (
        col < 0
        or row < 0
        or col * ts + w_t * ts > sheet.width()
        or row * ts + h_t * ts > sheet.height()
    ):
        return {
            "suggested_mode": "single_tile",
            "confidence": 0.2,
            "center_is_transparent": False,
            "continuity": 0.0,
            "summary": _tr("path_gen.desc_out_of_bounds"),
        }

    if w_t == 2 and h_t == 2:
        t00 = sheet.copy(col * ts, row * ts, ts, ts)
        t10 = sheet.copy((col + 1) * ts, row * ts, ts, ts)
        t01 = sheet.copy(col * ts, (row + 1) * ts, ts, ts)
        cont = (_border_continuity(t00, t10, "right") + _border_continuity(t00, t01, "bottom")) / 2.0
        enclosed_opening = (
            sheet.pixelColor((col + 1) * ts, (row + 1) * ts).alpha() < 20
            and all(sheet.pixelColor(col * ts + x, row * ts + y).alpha() > 180
                    for x in (0, 2 * ts - 1) for y in (0, 2 * ts - 1))
        )
        if cont < 0.65 and not enclosed_opening:
            representative_col, representative_row = max(
                (
                    (col + dc, row + dr)
                    for dr in range(2)
                    for dc in range(2)
                ),
                key=lambda coordinate: _tile_alpha_ratio(
                    sheet.copy(
                        coordinate[0] * ts,
                        coordinate[1] * ts,
                        ts,
                        ts,
                    )
                ),
            )
            return {
                "suggested_mode": "single_tile",
                "confidence": round(1.0 - cont, 2),
                "center_is_transparent": _tile_alpha_ratio(t00) < 0.25,
                "continuity": round(cont, 2),
                "representative_col": representative_col,
                "representative_row": representative_row,
                "summary": _tr(
                    "path_gen.desc_discontinuous_2x2",
                    col=representative_col,
                    row=representative_row,
                ),
            }
        return {
            "suggested_mode": "block_2x2",
            "confidence": round(min(1.0, 0.55 + cont * 0.45), 2),
            "center_is_transparent": False,
            "continuity": round(cont, 2),
            "summary": _tr("path_gen.desc_block_2x2", pct=int(cont * 100)),
        }

    if w_t == 3 and h_t == 3:
        center = sheet.copy((col + 1) * ts, (row + 1) * ts, ts, ts)
        c_alpha = _tile_alpha_ratio(center)
        top = sheet.copy((col + 1) * ts, row * ts, ts, ts)
        left = sheet.copy(col * ts, (row + 1) * ts, ts, ts)
        cont = (_border_continuity(top, center, "bottom") + _border_continuity(left, center, "right")) / 2.0
        extra = _tr("path_gen.desc_transparent_center_fill") if c_alpha < 0.25 else ""
        return {
            "suggested_mode": "block_3x3_tl",
            "confidence": round(min(1.0, 0.65 + cont * 0.35), 2),
            "center_is_transparent": c_alpha < 0.25,
            "continuity": round(cont, 2),
            "summary": _tr("path_gen.desc_block_3x3", extra=extra),
        }

    if w_t == 2 and h_t == 3:
        return {
            "suggested_mode": "block_2x3_vx",
            "confidence": 0.9,
            "center_is_transparent": False,
            "continuity": 0.9,
            "summary": _tr("path_gen.desc_vx_2x3"),
        }

    if w_t > 1 or h_t > 1:
        return {
            "suggested_mode": "custom_region",
            "confidence": 0.85,
            "center_is_transparent": False,
            "continuity": 0.85,
            "summary": _tr("path_gen.desc_custom_region", w=w_t, h=h_t),
        }

    # Single tile selected: inspect surrounding 3x3 continuity before assuming it's a 3x3 block
    target = sheet.copy(col * ts, row * ts, ts, ts)
    has_3x3 = col >= 1 and row >= 1 and (col + 2) * ts <= sheet.width() and (row + 2) * ts <= sheet.height()
    if has_3x3:
        t_n = sheet.copy(col * ts, (row - 1) * ts, ts, ts)
        t_s = sheet.copy(col * ts, (row + 1) * ts, ts, ts)
        t_w = sheet.copy((col - 1) * ts, row * ts, ts, ts)
        t_e = sheet.copy((col + 1) * ts, row * ts, ts, ts)
        c_alpha = _tile_alpha_ratio(target)
        # Only suggest 3x3 if borders are actually continuous AND neighbors are opaque
        neighbors_opaque = all(_tile_alpha_ratio(n) > 0.2 for n in (t_n, t_s, t_w, t_e))
        cont = (
            _border_continuity(t_n, target, "bottom")
            + _border_continuity(target, t_s, "bottom")
            + _border_continuity(t_w, target, "right")
            + _border_continuity(target, t_e, "right")
        ) / 4.0
        if neighbors_opaque and (cont >= 0.45 or c_alpha < 0.25):
            extra = _tr("path_gen.desc_transparent_center_fill") if c_alpha < 0.25 else ""
            return {
                "suggested_mode": "block_3x3_center",
                "confidence": round(min(1.0, 0.5 + cont * 0.5), 2),
                "center_is_transparent": c_alpha < 0.25,
                "continuity": round(cont, 2),
                "summary": _tr("path_gen.desc_block_3x3_coherent", pct=int(cont * 100), extra=extra),
            }

    return {
        "suggested_mode": "single_tile",
        "confidence": 0.8,
        "center_is_transparent": _tile_alpha_ratio(target) < 0.25,
        "continuity": 0.0,
        "summary": _tr("path_gen.desc_single_tile"),
    }


def _vx_center_overhangs(source: QImage, ts: int):
    """Group flat-floor intrusions by the wall they continue from."""
    half = ts // 2
    if half < 4 or ts % 2 or (source.width(), source.height()) != (2 * ts, 3 * ts):
        return {}
    floor = source.pixel(ts, 2 * ts)

    def is_floor(x, y):
        pixel = source.pixel(x, y)
        return pixel == floor or (pixel >> 24 == 0 and floor >> 24 == 0)

    quarter = half // 2
    if any(not is_floor(x, y) for x in range(ts - quarter, ts + quarter)
           for y in range(2 * ts - quarter, 2 * ts + quarter)):
        return {}

    left, top = half, ts + half
    right, bottom = left + ts - 1, top + ts - 1
    # Contact length distinguishes a south lip spanning the full width from
    # a right wall merely touching the end of that lip.
    contacts = {}
    for i in range(ts):
        for x, y, dx, dy, side in (
            (left + i, top, 0, -1, MASK_N), (left + i, bottom, 0, 1, MASK_S),
            (left, top + i, -1, 0, MASK_W), (right, top + i, 1, 0, MASK_E),
        ):
            if not is_floor(x, y) and not is_floor(x + dx, y + dy):
                contacts.setdefault((x, y), []).append(side)

    visited = set()
    groups = {}
    for seed in contacts:
        if seed in visited:
            continue
        pending = [seed]
        component = []
        counts = {}
        while pending:
            x, y = pending.pop()
            if (x, y) in visited or not (left <= x <= right and top <= y <= bottom):
                continue
            visited.add((x, y))
            if is_floor(x, y):
                continue
            component.append((x, y))
            for side in contacts.get((x, y), ()):
                counts[side] = counts.get(side, 0) + 1
            pending.extend(((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)))
        # Split connected corner overhangs between their two walls.
        for x, y in component:
            distances = {MASK_N: y - top, MASK_S: bottom - y,
                         MASK_W: x - left, MASK_E: right - x}
            owner = min(counts, key=lambda side: (distances[side] + 1) / counts[side])
            groups.setdefault(owner, []).append((x, y))
    return groups


def _clean_vx_pit_inner_corners(source: QImage, ts: int) -> QImage:
    """Keep the antialiased lip and discard faint marks beyond it on the pit floor."""
    result = source.copy()
    half = ts // 2
    for hx in (2, 3):
        for hy in (0, 1):
            xs = range(hx * half, (hx + 1) * half)
            ys = range(hy * half, (hy + 1) * half)
            solid = {(x, y) for y in ys for x in xs if source.pixel(x, y) >> 24 >= 128}
            if not solid:
                continue
            # Keep the antialias fringe in any direction around the curved lip.
            radius = max(1, round(half * 3 / 16))
            for y in ys:
                for x in xs:
                    if (x, y) in solid or source.pixel(x, y) >> 24 == 0:
                        continue
                    if not any((xx, yy) in solid
                               for yy in range(y - radius, y + radius + 1)
                               for xx in range(x - radius, x + radius + 1)):
                        result.setPixel(x, y, 0)
    return result


def _join_vx_pit_profiles(source: QImage, ts: int, repeat_x: bool, repeat_y: bool) -> QImage:
    """Bridge a cut in the translucent inner silhouette, keeping opaque stone intact."""
    half = ts // 2
    band = min(3, half // 4)
    result = source.convertToFormat(QImage.Format.Format_ARGB32)
    for point, repeat in (
        (lambda u, d: (u, ts + d), repeat_x),
        (lambda u, d: (u, 3 * ts - 1 - d), repeat_x),
        (lambda u, d: (d, ts + u), repeat_y),
        (lambda u, d: (2 * ts - 1 - d, ts + u), repeat_y),
    ):
        # VX places the second half of a repeating strip before the first.
        # Its cut and the join between map cells are different source pairs.
        cuts = [(ts - 1, ts)]
        if repeat:
            cuts.append((3 * half - 1, half))
        for left, right in cuts:
            columns = list(range(left - band + 1, left + 1)) + list(range(right, right + band))
            start, end = columns[0] - 1, columns[-1] + 1
            reach = half + band + 1
            # Work only on the inward-facing lip, past the solid body.
            peaks = [max((d for d in range(reach) if source.pixel(*point(u, d)) >> 24 >= 128),
                         default=0) for u in (start, end)]
            lip = range(max(0, min(peaks) - band), reach)
            if not any(abs((source.pixel(*point(left, d)) >> 24)
                           - (source.pixel(*point(right, d)) >> 24)) > 32 for d in lip):
                continue
            for d in lip:
                a, b = (source.pixelColor(*point(u, d)) for u in (start, end))
                for i, u in enumerate(columns, 1):
                    pos = point(u, d)
                    orig = source.pixelColor(*pos)
                    if orig.alpha() == 255 or a.alpha() == b.alpha() == orig.alpha():
                        continue
                    w = len(columns) + 1
                    wa, wb = (w - i) * a.alpha(), i * b.alpha()
                    alpha = round((wa + wb) / w)
                    if not alpha:
                        result.setPixel(*pos, 0)
                    else:
                        rgb = [round((wa * ca + wb * cb) / (wa + wb))
                               for ca, cb in zip(a.getRgb()[:3], b.getRgb()[:3])]
                        result.setPixelColor(*pos, QColor(*rgb, alpha))
    return result


def synthesize_from_tileset_context(
    sheet: QImage,
    col: int,
    row: int,
    tile_size: int = 32,
    mode: str = "auto",
    edge_style: str = "organic",
    w_tiles: int = 1,
    h_tiles: int = 1,
    rim_balance: float = 0.40,
    tile_height: Optional[int] = None,
    material_type: str = "auto",
    texture_orientation: str = "auto",
    inspect_adjacent: bool = False,
    properties=None,
) -> Tuple[QImage, AutotileFormat, str]:
    """
    Extracts a tile or WxH region and creates an Autotile using measured image
    properties, compatible original variants, or a dedicated RPG Maker layout.
    """
    from tileset_map_maker.core.paths.material_classifier import (
        MaterialType,
        TextureOrientation,
        analyze_material_properties,
        is_cohesive_structured_2x2,
        synthesize_cohesive_2x2_surface,
        synthesize_fence_structure,
        synthesize_wxh_surface,
    )

    if sheet.format() != QImage.Format.Format_ARGB32:
        sheet = sheet.convertToFormat(QImage.Format.Format_ARGB32)
    ts = max(8, int(tile_size))
    th = max(8, int(tile_height)) if tile_height is not None else ts
    w_t = max(1, int(w_tiles))
    h_t = max(1, int(h_tiles))

    if (
        col < 0
        or row < 0
        or col * ts + w_t * ts > sheet.width()
        or row * th + h_t * th > sheet.height()
    ):
        if mode in ("prebuilt_tiles", "texture_synthesis", "automatic", "block_3x4_xp"):
            blank = QImage(2 * ts, 3 * th, QImage.Format.Format_ARGB32)
            blank.fill(Qt.GlobalColor.transparent)
            return blank, AutotileFormat.VX_ACE_2X3, _tr("path_gen.desc_out_of_bounds")
        blank = QImage(ts, th, QImage.Format.Format_ARGB32)
        blank.fill(QColor("#9be36a"))
        return (
            synthesize_from_single_tile(blank, ts, edge_style, tile_height=th),
            AutotileFormat.VX_ACE_2X3,
            _tr("path_gen.desc_out_of_bounds"),
        )

    if mode == "block_3x4_xp" and (col + 3) * ts <= sheet.width() and (row + 4) * th <= sheet.height():
        return sheet.copy(col * ts, row * th, 3 * ts, 4 * th), AutotileFormat.XP_3X4, _tr("path_gen.mode_xp3x4")

    if mode in ("prebuilt_tiles", "prebuilt_analysis"):
        preview = sheet.copy(col * ts, row * th, w_t * ts, h_t * th)
        return preview, AutotileFormat.VX_ACE_2X3, _tr("path_gen.desc_prebuilt", w=w_t, h=h_t)

    if mode in ("automatic", "texture_synthesis"):
        if properties is None:
            properties = analyze_material_properties(sheet, col, row, w_t, h_t, ts, th)
        if mode == "automatic":
            from .paths.prebuilt_analyzer import detect_prebuilt_layout_organization

            detected_layout = detect_prebuilt_layout_organization(
                sheet, col, row, w_t, h_t, ts, th
            )
            if detected_layout.layout_kind == "rpg_vx_2x3":
                return (
                    _mark_native_vx_layout(sheet.copy(col * ts, row * th, 2 * ts, 3 * th)),
                    AutotileFormat.VX_ACE_2X3,
                    _tr("path_gen.desc_vx_2x3"),
                )
        if properties.has_linear_connections:
            source = synthesize_fence_structure(sheet, col, row, w_t, h_t, ts, th, properties)
        elif w_t == h_t == 1:
            style = edge_style
            if style == "subtle":
                style = "alpha_fade"
            if style == "auto":
                style = "organic" if properties.border_transparent and properties.orientation == TextureOrientation.AUTO else "flat"
            source = synthesize_from_single_tile(sheet.copy(col * ts, row * th, ts, th), ts, style, tile_height=th, preserve_transparency=True)
        elif (w_t, h_t) == (2, 2):
            patch_2x2 = sheet.copy(col * ts, row * th, 2 * ts, 2 * th)
            if ts != th or ts % 2 != 0 or is_cohesive_structured_2x2(patch_2x2, ts, th, properties):
                source = synthesize_cohesive_2x2_surface(patch_2x2, ts, th, analysis=properties)
            else:
                source = synthesize_vx_ace_from_2x2(patch_2x2, ts, rim_balance=rim_balance)
        elif ts == th and ts % 2 == 0 and (w_t, h_t) == (3, 3):
            patch = sheet.copy(col * ts, row * th, 3 * ts, 3 * th)
            companion = None
            if inspect_adjacent:
                companion = _find_companion_inner_corners(sheet, col, row, ts, _analyze_patch_materials(patch, ts))
            source = synthesize_vx_ace_from_3x3(patch, ts, companion_2x2=companion, rim_balance=rim_balance)
        else:
            source = synthesize_wxh_surface(sheet, col, row, w_t, h_t, ts, th, analysis=properties,
                                            orientation=TextureOrientation(texture_orientation)
                                            if texture_orientation in ("vertical", "horizontal") else properties.orientation)
        return source, AutotileFormat.VX_ACE_2X3, _tr("path_gen.mode_single")

    # Normalize material_type and texture_orientation strings safely
    try:
        req_mat = MaterialType(material_type)
    except ValueError:
        req_mat = MaterialType.AUTO
    try:
        req_ori = TextureOrientation(texture_orientation)
    except ValueError:
        req_ori = TextureOrientation.AUTO

    # Fast path for native 2x3 RPG Maker VX/MV/MZ layout (supports both square e.g. 48x48 and non-square e.g. 32x48!)
    has_2x3_rect = (col + 2) * ts <= sheet.width() and (row + 3) * th <= sheet.height()
    if has_2x3_rect and (
        mode == "block_2x3_vx"
        or (mode == "auto" and w_t == 2 and h_t == 3 and req_mat == MaterialType.AUTO)
    ):
        patch_2x3 = _mark_native_vx_layout(sheet.copy(col * ts, row * th, 2 * ts, 3 * th))
        return patch_2x3, AutotileFormat.VX_ACE_2X3, _tr("path_gen.desc_vx_2x3")

    effective_mode = mode
    analysis = analyze_tileset_region(sheet, col, row, w_t, h_t, ts)
    if mode == "auto":
        effective_mode = analysis["suggested_mode"]

    # 0. Explicit multi-cell logical composition WxH (occupies WxH map cells as 1 indivisible unit!)
    if effective_mode == "composition_wxh" and (w_t > 1 or h_t > 1):
        comp_patch = sheet.copy(col * ts, row * th, w_t * ts, h_t * th)
        if w_t == 2 and h_t == 2 and ts == th:
            fallback_vx = synthesize_vx_ace_from_2x2(comp_patch, ts, rim_balance=rim_balance)
        elif w_t == 3 and h_t == 3 and ts == th:
            fallback_vx = synthesize_vx_ace_from_3x3(comp_patch, ts, rim_balance=rim_balance)
        else:
            fallback_vx = synthesize_from_single_tile(
                sheet.copy(col * ts, row * th, ts, th), ts, edge_style, tile_height=th
            )
        return (
            fallback_vx,
            AutotileFormat.VX_ACE_2X3,
            f"Kompozycja wielokafelkowa {w_t}×{h_t} (1 wariant = {w_t * h_t} komórek mapy)",
        )

    # Legacy modes use independent image properties, not a required material label.
    # Explicit saved categories remain honored only as compatibility overrides.
    mat_analysis = None
    if effective_mode == "custom_region" or (w_t > 1 or h_t > 1) or req_mat != MaterialType.AUTO:
        mat_analysis = analyze_material_properties(
            sheet, col, row, w_t, h_t, ts, th, inspect_adjacent=inspect_adjacent
        )

    legacy_fence_override = req_mat == MaterialType.FENCE
    if legacy_fence_override or (mat_analysis is not None and mat_analysis.has_linear_connections):
        properties = mat_analysis or analyze_material_properties(sheet, col, row, w_t, h_t, ts, th)
        img = synthesize_fence_structure(sheet, col, row, w_t, h_t, ts, th, analysis=properties)
        return img, AutotileFormat.VX_ACE_2X3, f"Fence / linear structure {w_t}×{h_t}"

    # Multi-tile selections retain their measured pattern, transparency and
    # orientation regardless of material identity.
    if mat_analysis is not None and (w_t > 1 or h_t > 1) and (
        effective_mode == "custom_region"
        or req_mat in (
            MaterialType.DIRECTIONAL,
            MaterialType.STRUCTURED,
            MaterialType.COMPLEX_AUTOTILE,
        )
    ):
        img = synthesize_wxh_surface(
            sheet,
            col,
            row,
            w_t,
            h_t,
            ts,
            th,
            analysis=mat_analysis,
            orientation=req_ori,
        )
        return (
            img,
            AutotileFormat.VX_ACE_2X3,
            f"Measured {w_t}×{h_t} ({mat_analysis.orientation.value})",
        )

    # 1. Explicit or detected 2x2 block
    if effective_mode == "block_2x2" and (col + 2) * ts <= sheet.width() and (row + 2) * th <= sheet.height():
        patch_2x2 = sheet.copy(col * ts, row * th, 2 * ts, 2 * th)
        if ts != th or is_cohesive_structured_2x2(patch_2x2, ts, th, mat_analysis):
            img = synthesize_cohesive_2x2_surface(patch_2x2, ts, th, analysis=mat_analysis)
            return img, AutotileFormat.VX_ACE_2X3, f"Blok 2×2 ({ts}×{th})"
        is_tight, _ = _is_closed_2x2_patch(patch_2x2, ts)
        img = synthesize_vx_ace_from_2x2(patch_2x2, ts, rim_balance=rim_balance)
        extra = " (ciągła ścieżka z kompozycji 2×2)" if is_tight else ""
        return img, AutotileFormat.VX_ACE_2X3, f"Blok 2×2 z tilesetu{extra} ({analysis['summary']})"

    # 2. 3x3 block centered at (col, row) -> converted to full VX Ace with inner corners & transparent-center fix
    has_3x3_center = (
        col >= 1 and row >= 1 and
        (col + 2) * ts <= sheet.width() and
        (row + 2) * th <= sheet.height()
    )
    if has_3x3_center and effective_mode == "block_3x3_center":
        if ts != th:
            img = synthesize_wxh_surface(
                sheet, col - 1, row - 1, 3, 3, ts, th, analysis=mat_analysis, orientation=req_ori
            )
            return img, AutotileFormat.VX_ACE_2X3, f"Blok 3×3 (środek, {ts}×{th})"
        patch_3x3 = sheet.copy((col - 1) * ts, (row - 1) * ts, 3 * ts, 3 * ts)
        mat = _analyze_patch_materials(patch_3x3, ts)
        comp = _find_companion_inner_corners(sheet, col - 1, row - 1, ts, mat)
        img = synthesize_vx_ace_from_3x3(patch_3x3, ts, companion_2x2=comp, rim_balance=rim_balance)
        ic_tag = "narożniki 2×2 z arkusza" if comp is not None else "narożniki wewn."
        return img, AutotileFormat.VX_ACE_2X3, f"Blok 3×3 (środek) + {ic_tag} ({analysis['summary']})"

    # 3. 3x3 block starting at (col, row) as Top-Left
    has_3x3_tl = (col + 3) * ts <= sheet.width() and (row + 3) * th <= sheet.height()
    if has_3x3_tl and effective_mode == "block_3x3_tl":
        if ts != th:
            img = synthesize_wxh_surface(
                sheet, col, row, 3, 3, ts, th, analysis=mat_analysis, orientation=req_ori
            )
            return img, AutotileFormat.VX_ACE_2X3, f"Blok 3×3 ({ts}×{th})"
        patch_3x3 = sheet.copy(col * ts, row * ts, 3 * ts, 3 * ts)
        mat = _analyze_patch_materials(patch_3x3, ts)
        comp = _find_companion_inner_corners(sheet, col, row, ts, mat)
        img = synthesize_vx_ace_from_3x3(patch_3x3, ts, companion_2x2=comp, rim_balance=rim_balance)
        ic_tag = "narożniki 2×2 z arkusza" if comp is not None else "narożniki wewn."
        return img, AutotileFormat.VX_ACE_2X3, f"Blok 3×3 z tilesetu (róg TL + {ic_tag})"

    # 4. 2x3 RPG Maker VX Ace block starting at (col, row)
    has_2x3 = (col + 2) * ts <= sheet.width() and (row + 3) * th <= sheet.height()
    if has_2x3 and effective_mode == "block_2x3_vx":
        patch_2x3 = _mark_native_vx_layout(sheet.copy(col * ts, row * th, 2 * ts, 3 * th))
        return patch_2x3, AutotileFormat.VX_ACE_2X3, _tr("path_gen.desc_vx_2x3")

    # 5. Default: single tile synthesis (preserve clean edges for directional/structured single tiles)
    source_col = col
    source_row = row
    if mode == "auto" and effective_mode == "single_tile":
        source_col = int(analysis.get("representative_col", col))
        source_row = int(analysis.get("representative_row", row))
    target_tile = sheet.copy(source_col * ts, source_row * th, ts, th)
    # Old saved directional/structured presets used clean contours; retain that
    # behavior while new presets leave the choice to the independent edge data.
    eff_edge_style = "clean" if req_mat in (
        MaterialType.DIRECTIONAL, MaterialType.STRUCTURED
    ) else edge_style
    img = synthesize_from_single_tile(target_tile, ts, eff_edge_style, tile_height=th)
    description = (
        analysis["summary"]
        if mode == "auto" and effective_mode == "single_tile"
        else _tr("path_gen.desc_single_tile")
    )
    return img, AutotileFormat.VX_ACE_2X3, description


# ==============================================================================
# CANONICAL WANG 47 COMBINATIONS
# ==============================================================================
def generate_all_canonical_masks() -> List[int]:
    """Generates all 47 canonical Wang-blob bitmasks in deterministic order."""
    unique_masks: Dict[int, bool] = {}
    for raw in range(256):
        c = canonicalize_blob_mask(raw)
        unique_masks[c] = True
    return sorted(list(unique_masks.keys()))

CANONICAL_47_MASKS = generate_all_canonical_masks()
MASK_TO_CANONICAL_INDEX: Dict[int, int] = {
    m: i for i, m in enumerate(CANONICAL_47_MASKS)
}


# ==============================================================================
# RPG AUTOTILE CLASS (STANDALONE ONE-CLICK TERRAIN/PATH)
# ==============================================================================
# Marks source QImages that are raw native RPG Maker VX/Ace 2x3 blocks cropped
# from a tileset sheet (as opposed to synthesized VX layouts). Their quadrants
# already follow the canonical VX table, so synthesis repair heuristics must
# never rewrite them.
_NATIVE_VX_LAYOUT_KEY = "tmm_native_vx_layout"


def _mark_native_vx_layout(img: QImage) -> QImage:
    img.setText(_NATIVE_VX_LAYOUT_KEY, "1")
    return img


def _is_native_vx_layout(img: QImage) -> bool:
    return bool(img.text(_NATIVE_VX_LAYOUT_KEY))


def _quad_src_rect(
    sub_map: Dict[int, Dict[int, Tuple[int, int]]],
    q_idx: int,
    state: int,
    ts: int,
    th: int,
    precise_half: bool,
) -> QRect:
    ht = ts // 2
    hh = th // 2
    hx, hy = sub_map[q_idx].get(state, (0, 0))
    if precise_half:
        qw = ts - ht if q_idx % 2 else ht
        qh = th - hh if q_idx >= 2 else hh
        return QRect(hx * ts // 2, hy * th // 2, qw, qh)
    return QRect(hx * ht, hy * hh, ht, hh)


def _compose_quad_tile(
    src: QImage,
    sub_map: Dict[int, Dict[int, Tuple[int, int]]],
    states: Tuple[int, int, int, int],
    ts: int,
    th: int,
    precise_half: bool,
) -> QImage:
    ht = ts // 2
    hh = th // 2
    out = QImage(ts, th, QImage.Format.Format_ARGB32)
    out.fill(0)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
    offsets = ((0, 0), (ht, 0), (0, hh), (ht, hh))
    for q_idx in range(4):
        rect = _quad_src_rect(sub_map, q_idx, states[q_idx], ts, th, precise_half)
        p.drawImage(offsets[q_idx][0], offsets[q_idx][1], src, rect.x(), rect.y(), rect.width(), rect.height())
    p.end()
    return out


def _measure_border_span_1d(diffs: List[float], threshold: float, max_gap: int = 2) -> int:
    """Measure contiguous border depth from index 0 inward, allowing a small internal dip."""
    n = len(diffs)
    if n == 0 or diffs[0] <= threshold:
        return 0
    end = 0
    gap = 0
    for i, d in enumerate(diffs):
        if d > threshold:
            end = i + 1
            gap = 0
        else:
            gap += 1
            if gap > max_gap:
                break
    return end


def _mean_rgba(pixels: List[Tuple[int, int, int, int]]) -> Tuple[float, float, float, float]:
    n = float(max(1, len(pixels)))
    return (
        sum(p[0] for p in pixels) / n,
        sum(p[1] for p in pixels) / n,
        sum(p[2] for p in pixels) / n,
        sum(p[3] for p in pixels) / n,
    )


def _rgb_dist(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> float:
    return (abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2])) / 3.0


def _is_uniform_terrain_surround(
    src: QImage,
    sub_map: Dict[int, Dict[int, Tuple[int, int]]],
    lr_tile: QImage,
    tb_tile: QImage,
    ts: int,
    th: int,
    precise_half: bool,
) -> bool:
    """Return True when all 4 outer edges and outer corners share a continuous background
    surround (e.g. grass-on-sand or rock-ring-on-grass terrain paths whose margin is governed
    by rim_balance) rather than opaque colliding structural borders."""
    def _rgba(img: QImage, x: int, y: int) -> Tuple[int, int, int, int]:
        px = img.pixel(x, y)
        return ((px >> 16) & 0xFF, (px >> 8) & 0xFF, px & 0xFF, (px >> 24) & 0xFF)

    l0 = _mean_rgba([_rgba(lr_tile, 0, y) for y in range(th)])
    r0 = _mean_rgba([_rgba(lr_tile, ts - 1, y) for y in range(th)])
    t0 = _mean_rgba([_rgba(tb_tile, x, 0) for x in range(ts)])
    b0 = _mean_rgba([_rgba(tb_tile, x, th - 1) for x in range(ts)])
    edges = (l0[:3], r0[:3], t0[:3], b0[:3])
    max_pair = max(_rgb_dist(edges[i], edges[j]) for i in range(4) for j in range(i + 1, 4))

    # Check whether the 4 outer corners are continuous background surround (diagonal pixels
    # inside the corner stay close to the outer corner color, unlike a crisp framed border).
    iso = _compose_quad_tile(
        src,
        sub_map,
        (QUAD_OUTER_CORNER, QUAD_OUTER_CORNER, QUAD_OUTER_CORNER, QUAD_OUTER_CORNER),
        ts,
        th,
        precise_half,
    )
    d = max(2, min(4, ts // 8, th // 8))
    corner_pairs = (
        (_rgba(iso, 0, 0)[:3], _rgba(iso, d, d)[:3]),
        (_rgba(iso, ts - 1, 0)[:3], _rgba(iso, ts - 1 - d, d)[:3]),
        (_rgba(iso, 0, th - 1)[:3], _rgba(iso, d, th - 1 - d)[:3]),
        (_rgba(iso, ts - 1, th - 1)[:3], _rgba(iso, ts - 1 - d, th - 1 - d)[:3]),
    )
    jumps = [_rgb_dist(a, b) for a, b in corner_pairs]
    avg_corner_jump = sum(jumps) / 4.0
    flat_corners = sum(1 for j in jumps if j < 12.0)
    if max_pair < 38.0 and avg_corner_jump < 32.0:
        return True
    return flat_corners >= 2 and avg_corner_jump < 32.0


def _analyze_opposing_borders(
    src: QImage,
    sub_map: Dict[int, Dict[int, Tuple[int, int]]],
    ts: int,
    th: int,
    precise_half: bool,
) -> Dict[str, Any]:
    """
    Analyze actual border depths and opposing-edge similarity from the autotile source
    so narrow 1-tile variants (2, 3, or 4 exposed sides) never jam two full wide
    opposing borders directly against each other with little or no interior.
    """
    ht = ts // 2
    rw = ts - ht
    hh = th // 2
    bh = th - hh
    result: Dict[str, Any] = {
        "collide_h": False,
        "collide_v": False,
        "w_left": 0,
        "w_right": 0,
        "b_left": 0,
        "b_right": 0,
        "h_top": 0,
        "h_bottom": 0,
        "b_top": 0,
        "b_bottom": 0,
    }
    if ts < 12 or th < 12:
        return result

    interior = _compose_quad_tile(
        src, sub_map, (QUAD_CENTER, QUAD_CENTER, QUAD_CENTER, QUAD_CENTER), ts, th, precise_half
    )
    lr_tile = _compose_quad_tile(
        src, sub_map, (QUAD_EDGE_V, QUAD_EDGE_V, QUAD_EDGE_V, QUAD_EDGE_V), ts, th, precise_half
    )
    tb_tile = _compose_quad_tile(
        src, sub_map, (QUAD_EDGE_H, QUAD_EDGE_H, QUAD_EDGE_H, QUAD_EDGE_H), ts, th, precise_half
    )

    if _is_uniform_terrain_surround(src, sub_map, lr_tile, tb_tile, ts, th, precise_half):
        return result

    def _rgba(img: QImage, x: int, y: int) -> Tuple[int, int, int, int]:
        px = img.pixel(x, y)
        return ((px >> 16) & 0xFF, (px >> 8) & 0xFF, px & 0xFF, (px >> 24) & 0xFF)

    # --- Horizontal axis (Left vs Right borders) ---
    left_outer = [_rgba(lr_tile, 0, y) for y in range(th)]
    right_outer = [_rgba(lr_tile, ts - 1, y) for y in range(th)]
    if _mean_rgba(left_outer)[3] >= 180.0 and _mean_rgba(right_outer)[3] >= 180.0:
        row_means: List[Tuple[float, float, float]] = []
        h_var_sum = 0.0
        for y in range(th):
            r_s = g_s = b_s = 0.0
            row_px = [_rgba(interior, x, y) for x in range(ts)]
            for r, g, b, _ in row_px:
                r_s += r
                g_s += g
                b_s += b
            mr, mg, mb = r_s / ts, g_s / ts, b_s / ts
            row_means.append((mr, mg, mb))
            h_var_sum += sum(abs(r - mr) + abs(g - mg) + abs(b - mb) for r, g, b, _ in row_px) / (3.0 * ts)
        interior_h_var = h_var_sum / float(th)
        thresh_h = max(16.0, 1.45 * interior_h_var)

        diffs_l: List[float] = []
        for x in range(ht):
            d = 0.0
            for y in range(th):
                r, g, b, _ = _rgba(lr_tile, x, y)
                mr, mg, mb = row_means[y]
                d += (abs(r - mr) + abs(g - mg) + abs(b - mb)) / 3.0
            diffs_l.append(d / float(th))

        diffs_r: List[float] = []
        for dx in range(rw):
            x = ts - 1 - dx
            d = 0.0
            for y in range(th):
                r, g, b, _ = _rgba(lr_tile, x, y)
                mr, mg, mb = row_means[y]
                d += (abs(r - mr) + abs(g - mg) + abs(b - mb)) / 3.0
            diffs_r.append(d / float(th))

        w_left = _measure_border_span_1d(diffs_l, thresh_h)
        w_right = _measure_border_span_1d(diffs_r, thresh_h)
        result["w_left"] = w_left
        result["w_right"] = w_right

        min_edge_h = max(4, ts // 6)
        if w_left >= min_edge_h and w_right >= min_edge_h:
            cmp_w = min(w_left, w_right)
            diff_mirror = 0.0
            diff_direct = 0.0
            for dx in range(cmp_w):
                for y in range(th):
                    rl, gl, bl, _ = _rgba(lr_tile, dx, y)
                    rm, gm, bm, _ = _rgba(lr_tile, ts - 1 - dx, y)
                    rd, gd, bd, _ = _rgba(lr_tile, ts - cmp_w + dx, y)
                    diff_mirror += (abs(rl - rm) + abs(gl - gm) + abs(bl - bm)) / 3.0
                    diff_direct += (abs(rl - rd) + abs(gl - gd) + abs(bl - bd)) / 3.0
            denom = float(max(1, cmp_w * th))
            similar_lr = min(diff_mirror / denom, diff_direct / denom) < 38.0
            total_w = w_left + w_right
            if total_w >= int(ts * 0.62) or (similar_lr and total_w >= int(ts * 0.58)):
                min_interior = max(ts // 3, int(round(ts * 0.50)))
                budget = max(4, ts - min_interior)
                b_left = max(2, min(w_left, int(round(budget * w_left / float(total_w)))))
                b_right = max(2, min(w_right, budget - b_left))
                if b_left < w_left or b_right < w_right:
                    result["collide_h"] = True
                    result["b_left"] = b_left
                    result["b_right"] = b_right

    # --- Vertical axis (Top vs Bottom borders) ---
    top_outer = [_rgba(tb_tile, x, 0) for x in range(ts)]
    bot_outer = [_rgba(tb_tile, x, th - 1) for x in range(ts)]
    if _mean_rgba(top_outer)[3] >= 180.0 and _mean_rgba(bot_outer)[3] >= 180.0:
        col_means: List[Tuple[float, float, float]] = []
        v_var_sum = 0.0
        for x in range(ts):
            r_s = g_s = b_s = 0.0
            col_px = [_rgba(interior, x, y) for y in range(th)]
            for r, g, b, _ in col_px:
                r_s += r
                g_s += g
                b_s += b
            mr, mg, mb = r_s / th, g_s / th, b_s / th
            col_means.append((mr, mg, mb))
            v_var_sum += sum(abs(r - mr) + abs(g - mg) + abs(b - mb) for r, g, b, _ in col_px) / (3.0 * th)
        interior_v_var = v_var_sum / float(ts)
        thresh_v = max(16.0, 1.45 * interior_v_var)

        diffs_t: List[float] = []
        for y in range(hh):
            d = 0.0
            for x in range(ts):
                r, g, b, _ = _rgba(tb_tile, x, y)
                mr, mg, mb = col_means[x]
                d += (abs(r - mr) + abs(g - mg) + abs(b - mb)) / 3.0
            diffs_t.append(d / float(ts))

        diffs_b: List[float] = []
        for dy in range(bh):
            y = th - 1 - dy
            d = 0.0
            for x in range(ts):
                r, g, b, _ = _rgba(tb_tile, x, y)
                mr, mg, mb = col_means[x]
                d += (abs(r - mr) + abs(g - mg) + abs(b - mb)) / 3.0
            diffs_b.append(d / float(ts))

        h_top = _measure_border_span_1d(diffs_t, thresh_v)
        h_bottom = _measure_border_span_1d(diffs_b, thresh_v)
        result["h_top"] = h_top
        result["h_bottom"] = h_bottom

        min_edge_v = max(4, th // 6)
        if h_top >= min_edge_v and h_bottom >= min_edge_v:
            cmp_h = min(h_top, h_bottom)
            diff_mirror = 0.0
            diff_direct = 0.0
            for dy in range(cmp_h):
                for x in range(ts):
                    rt, gt, bt, _ = _rgba(tb_tile, x, dy)
                    rm, gm, bm, _ = _rgba(tb_tile, x, th - 1 - dy)
                    rd, gd, bd, _ = _rgba(tb_tile, x, th - cmp_h + dy)
                    diff_mirror += (abs(rt - rm) + abs(gt - gm) + abs(bt - bm)) / 3.0
                    diff_direct += (abs(rt - rd) + abs(gt - gd) + abs(bt - bd)) / 3.0
            denom = float(max(1, cmp_h * ts))
            similar_tb = min(diff_mirror / denom, diff_direct / denom) < 38.0
            total_h = h_top + h_bottom
            if total_h >= int(th * 0.62) or (similar_tb and total_h >= int(th * 0.58)):
                min_interior_v = max(th // 3, int(round(th * 0.50)))
                budget_v = max(4, th - min_interior_v)
                b_top = max(2, min(h_top, int(round(budget_v * h_top / float(total_h)))))
                b_bottom = max(2, min(h_bottom, budget_v - b_top))
                if b_top < h_top or b_bottom < h_bottom:
                    result["collide_v"] = True
                    result["b_top"] = b_top
                    result["b_bottom"] = b_bottom

    return result


def _apply_h_narrow_composition(
    base_tile: QImage,
    h_open_tile: QImage,
    w_left: int,
    w_right: int,
    b_left: int,
    b_right: int,
) -> QImage:
    """Compose left & right trimmed borders around a 1:1 unscaled horizontal-open core."""
    ts = base_tile.width()
    th = base_tile.height()
    out = QImage(ts, th, QImage.Format.Format_ARGB32)
    out.fill(0)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)

    # 1. Middle 1:1 unscaled interior / horizontal-edge core
    mid_w = max(0, ts - b_left - b_right)
    if mid_w > 0:
        p.drawImage(b_left, 0, h_open_tile, b_left, 0, mid_w, th)

    # 2. Left border: preserve outer silhouette + inner transition rim without scaling
    inner_l = min(2, b_left // 3) if b_left < w_left else 0
    outer_l = b_left - inner_l
    if outer_l > 0:
        p.drawImage(0, 0, base_tile, 0, 0, outer_l, th)
    if inner_l > 0:
        src_x = max(outer_l, w_left - inner_l)
        p.drawImage(outer_l, 0, base_tile, src_x, 0, inner_l, th)

    # 3. Right border: preserve inner transition rim + outer silhouette without scaling
    inner_r = min(2, b_right // 3) if b_right < w_right else 0
    outer_r = b_right - inner_r
    if inner_r > 0:
        src_x = min(ts - outer_r - inner_r, ts - w_right)
        p.drawImage(ts - b_right, 0, base_tile, max(0, src_x), 0, inner_r, th)
    if outer_r > 0:
        p.drawImage(ts - outer_r, 0, base_tile, ts - outer_r, 0, outer_r, th)

    p.end()
    return out


def _apply_v_narrow_composition(
    base_tile: QImage,
    v_open_tile: QImage,
    h_top: int,
    h_bottom: int,
    b_top: int,
    b_bottom: int,
) -> QImage:
    """Compose top & bottom trimmed borders around a 1:1 unscaled vertical-open core."""
    ts = base_tile.width()
    th = base_tile.height()
    out = QImage(ts, th, QImage.Format.Format_ARGB32)
    out.fill(0)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)

    # 1. Middle 1:1 unscaled interior / vertical-edge core
    mid_h = max(0, th - b_top - b_bottom)
    if mid_h > 0:
        p.drawImage(0, b_top, v_open_tile, 0, b_top, ts, mid_h)

    # 2. Top border: preserve outer silhouette + inner transition rim without scaling
    inner_t = min(2, b_top // 3) if b_top < h_top else 0
    outer_t = b_top - inner_t
    if outer_t > 0:
        p.drawImage(0, 0, base_tile, 0, 0, ts, outer_t)
    if inner_t > 0:
        src_y = max(outer_t, h_top - inner_t)
        p.drawImage(0, outer_t, base_tile, 0, src_y, ts, inner_t)

    # 3. Bottom border: preserve inner transition rim + outer silhouette without scaling
    inner_b = min(2, b_bottom // 3) if b_bottom < h_bottom else 0
    outer_b = b_bottom - inner_b
    if inner_b > 0:
        src_y = min(th - outer_b - inner_b, th - h_bottom)
        p.drawImage(0, th - b_bottom, base_tile, 0, max(0, src_y), ts, inner_b)
    if outer_b > 0:
        p.drawImage(0, th - outer_b, base_tile, 0, th - outer_b, ts, outer_b)

    p.end()
    return out


def _compose_opposing_borders_tile(
    base_tile: QImage,
    src: QImage,
    sub_map: Dict[int, Dict[int, Tuple[int, int]]],
    mask: int,
    ts: int,
    th: int,
    info: Dict[str, Any],
    precise_half: bool,
) -> QImage:
    """Resolve colliding opposing borders on a narrow tile (2, 3, or 4 exposed sides)."""
    need_h = bool(info.get("collide_h")) and not (mask & MASK_W) and not (mask & MASK_E)
    need_v = bool(info.get("collide_v")) and not (mask & MASK_N) and not (mask & MASK_S)
    if not need_h and not need_v:
        return base_tile

    top_state = QUAD_EDGE_H if not (mask & MASK_N) else QUAD_CENTER
    bot_state = QUAD_EDGE_H if not (mask & MASK_S) else QUAD_CENTER
    left_state = QUAD_EDGE_V if not (mask & MASK_W) else QUAD_CENTER
    right_state = QUAD_EDGE_V if not (mask & MASK_E) else QUAD_CENTER

    cur = base_tile
    if need_h:
        h_open = _compose_quad_tile(
            src, sub_map, (top_state, top_state, bot_state, bot_state), ts, th, precise_half
        )
        cur = _apply_h_narrow_composition(
            cur, h_open, info["w_left"], info["w_right"], info["b_left"], info["b_right"]
        )

    if need_v:
        v_open = _compose_quad_tile(
            src, sub_map, (left_state, right_state, left_state, right_state), ts, th, precise_half
        )
        if need_h:
            center_tile = _compose_quad_tile(
                src, sub_map, (QUAD_CENTER, QUAD_CENTER, QUAD_CENTER, QUAD_CENTER), ts, th, precise_half
            )
            v_open = _apply_h_narrow_composition(
                v_open, center_tile, info["w_left"], info["w_right"], info["b_left"], info["b_right"]
            )
        cur = _apply_v_narrow_composition(
            cur, v_open, info["h_top"], info["h_bottom"], info["b_top"], info["b_bottom"]
        )

    return cur


class RPGAutotile:
    """
    Complete RPG Maker-style Autotile.
    Represents a full terrain or path type (grass, water, dirt, road, wall)
    that is selected with ONE click and automatically adapts to any painted shape.
    """

    ATLAS_SCHEMA_VERSION = 3

    def __init__(
        self,
        name: str = "Nowy Autotile",
        terrain_type: str = "Ground",
        autotile_format: AutotileFormat = AutotileFormat.VX_ACE_2X3,
        tile_size: int = 32,
        tile_height: Optional[int] = None,
        autotile_id: Optional[str] = None,
        source_image_path: Optional[str] = None,
        source_asset_id: Optional[str] = None,
        source_rect: Optional[Tuple[int, int, int, int]] = None,
        seed: int = 42,
        source_col: int = 0,
        source_row: int = 0,
        source_w_tiles: int = 1,
        source_h_tiles: int = 1,
        generation_mode: str = "auto",
        edge_style: str = "organic",
        material_type: str = "auto",
        texture_orientation: str = "auto",
        inspect_adjacent: bool = False,
        composition_width: int = 1,
        composition_height: int = 1,
        path_width: int = 1,
        rim_balance: float = 0.40,
        id: Optional[str] = None,
        tileset_id: Optional[str] = None,
        archived: bool = False,
        folder: str = "",
        is_favorite: bool = False,
        created_at: Optional[float] = None,
        last_used_at: float = 0.0,
        sort_order: int = 0,
        animation: Optional[Any] = None,
        **kwargs: Any,
    ):
        self.id = autotile_id or id or str(uuid.uuid4())
        self.name = name
        self.terrain_type = terrain_type
        self.format = (
            autotile_format
            if isinstance(autotile_format, AutotileFormat)
            else AutotileFormat(autotile_format)
        )
        self.tile_size = max(8, int(tile_size))
        self.tile_height = max(8, int(tile_height)) if tile_height is not None else self.tile_size
        self.source_image_path = source_image_path
        self.source_asset_id = source_asset_id or tileset_id
        self.source_rect = source_rect
        self.synthesis_rect = kwargs.get("synthesis_rect")
        self.originals_only = kwargs.get("originals_only", generation_mode == "prebuilt_tiles")
        self.seed = seed
        self.source_col = source_col
        self.source_row = source_row
        self.source_w_tiles = max(1, int(source_w_tiles))
        self.source_h_tiles = max(1, int(source_h_tiles))
        self.generation_mode = generation_mode
        self.edge_style = edge_style
        self.material_type = str(material_type or "auto")
        self.texture_orientation = str(texture_orientation or "auto")
        self.inspect_adjacent = bool(inspect_adjacent)
        self.composition_width = max(1, int(composition_width))
        self.composition_height = max(1, int(composition_height))
        if self.generation_mode == "composition_wxh" and self.composition_width == 1 and self.composition_height == 1:
            self.composition_width = self.source_w_tiles
            self.composition_height = self.source_h_tiles
        self.path_width = max(1, min(6, int(path_width)))
        self.rim_balance = max(0.18, min(0.65, float(rim_balance)))
        self.archived = bool(archived)
        self.folder = str(folder or "").strip("/")
        self.is_favorite = bool(is_favorite)
        self.created_at = float(created_at) if created_at is not None else time.time()
        self.last_used_at = float(last_used_at or 0.0)
        self.sort_order = int(sort_order or 0)
        self.animation = kwargs.get("animation", animation)

        # Center / decorative variants: list of dicts with {"weight": float, "sub_coords": tuple}
        self.center_variants: List[Dict[str, Any]] = []
        # Custom multi-tile / single-tile rule overrides (1x1, 2x1, 1x2, 2x2, 3x3, WxH)
        self.custom_variants: List[CustomPathVariant] = []

        # Cached composite atlas: QImage of size (8 * tile_size, 6 * tile_size)
        self._atlas_image: Optional[QImage] = None
        self._atlas_pixmap: Optional[QPixmap] = None
        self._frame_atlas_cache: Dict[int, QPixmap] = {}
        self._preview_pixmap: Optional[QPixmap] = None
        self._composite_preview_cache: Dict[int, QPixmap] = {}
        self._source_qimage: Optional[QImage] = None

    @property
    def is_autotile(self) -> bool:
        return True

    @property
    def is_multi_cell_composition(self) -> bool:
        return self.generation_mode == "composition_wxh" and (
            self.composition_width > 1 or self.composition_height > 1
        )

    def get_animated_object_definition(self) -> Optional[Any]:
        """Returns normalized AnimationDefinition when this preset has an active animation."""
        anim = self.animation
        if isinstance(anim, dict):
            from .animation import AnimationDefinition
            anim = AnimationDefinition.from_dict(anim)
        if anim is not None and getattr(anim, "enabled", False) and getattr(anim, "frames", None):
            return anim
        return None

    @property
    def is_animated_multi_tile_object(self) -> bool:
        """True when animation frames span more than 1x1 tile (e.g. 1x2 doors, 2x2 fountains)
        or explicitly represent an animated object rather than an autotiled path."""
        anim = self.get_animated_object_definition()
        if anim is None:
            return False
        if getattr(anim, "animation_kind", "path") == "object":
            return True
        if int(getattr(anim, "frame_w_tiles", 1)) > 1 or int(getattr(anim, "frame_h_tiles", 1)) > 1:
            return True
        first = anim.frames[0]
        if int(getattr(first, "frame_w_tiles", 1)) > 1 or int(getattr(first, "frame_h_tiles", 1)) > 1:
            return True
        if first.source_w > self.tile_size or first.source_h > self.tile_height:
            return True
        return False

    def get_half_tile_size(self) -> int:
        return self.tile_size // 2

    def load_source_image(self, asset_manager: Optional[Any] = None) -> Optional[QImage]:
        if self._source_qimage and not self._source_qimage.isNull():
            return self._source_qimage

        if self.source_image_path and os.path.exists(self.source_image_path):
            img = QImage(self.source_image_path)
            if not img.isNull():
                if img.format() != QImage.Format.Format_ARGB32:
                    img = img.convertToFormat(QImage.Format.Format_ARGB32)
                if self.source_rect:
                    rx, ry, rw, rh = self.source_rect
                    img = img.copy(rx, ry, rw, rh)
                self._source_qimage = img
                return img

        if self.source_asset_id and asset_manager:
            pm = asset_manager.get_pixmap(self.source_asset_id)
            if pm and not pm.isNull():
                sheet = pm.toImage()
                asset_obj = asset_manager.get_asset(self.source_asset_id) if hasattr(asset_manager, "get_asset") else None
                ts_cfg = getattr(asset_obj, "tileset_config", None) if asset_obj else None
                if ts_cfg is not None:
                    sheet, _, _ = extract_packed_tileset_image(sheet, ts_cfg)
                elif sheet.format() != QImage.Format.Format_ARGB32:
                    sheet = sheet.convertToFormat(QImage.Format.Format_ARGB32)
                if self.originals_only and self.source_rect:
                    self._source_qimage = sheet.copy(*self.source_rect)
                    return self._source_qimage
                src_img, fmt, _ = synthesize_from_tileset_context(
                    sheet.copy(*self.synthesis_rect) if self.synthesis_rect else sheet,
                    0 if self.synthesis_rect else self.source_col, 0 if self.synthesis_rect else self.source_row, self.tile_size,
                    mode=self.generation_mode,
                    edge_style=self.edge_style,
                    w_tiles=1 if self.synthesis_rect else self.source_w_tiles,
                    h_tiles=1 if self.synthesis_rect else self.source_h_tiles,
                    rim_balance=self.rim_balance,
                    tile_height=self.tile_height,
                    material_type=self.material_type,
                    texture_orientation=self.texture_orientation,
                    inspect_adjacent=self.inspect_adjacent,
                )
                self.format = fmt
                self._source_qimage = src_img
                return src_img

        return None

    def set_source_qimage(self, img: QImage) -> None:
        self._source_qimage = img
        self.rebuild_atlas()

    # --------------------------------------------------------------------------
    # SYNTHESIS & ATLAS GENERATION
    # --------------------------------------------------------------------------
    def rebuild_atlas(self, asset_manager: Optional[Any] = None) -> bool:
        self._frame_atlas_cache.clear()
        """
        Synthesizes all 47 seamless full-tile combinations from the source
        autotile fragments into a single fast composite atlas.
        """
        src = self.load_source_image(asset_manager)
        if not src or src.isNull():
            return False
        if src.format() != QImage.Format.Format_ARGB32:
            src = src.convertToFormat(QImage.Format.Format_ARGB32)

        ts = self.tile_size
        th = self.tile_height
        ht = self.get_half_tile_size()
        hh = th // 2

        # Atlas grid: 8 columns x 6 rows of full tiles (48 tiles total)
        cols = 8
        rows = 6
        atlas = QImage(cols * ts, rows * th, QImage.Format.Format_ARGB32)
        atlas.fill(Qt.GlobalColor.transparent)
        painter = QPainter(atlas)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)

        # Select sub-tile mapping table
        if self.format == AutotileFormat.VX_ACE_2X3:
            sub_map = SUBTILES_VX_ACE
        elif self.format == AutotileFormat.XP_3X4:
            sub_map = SUBTILES_XP
        else:
            sub_map = SUBTILES_SIMPLE_3X3

        selection = (self.source_w_tiles, self.source_h_tiles)
        native_vx = ts == th and self.format == AutotileFormat.VX_ACE_2X3 and (
            self.generation_mode == "block_2x3_vx" or
            (self.generation_mode == "auto" and (
                selection == (2, 3) or
                (selection == (1, 1) and not self.source_asset_id)
            ))
        )
        overhangs = _vx_center_overhangs(src, ts) if native_vx else {}
        center_sources = {}
        pit_sources = {}
        fit_pit_edges = bool(overhangs) and src.pixel(ts, 2 * ts) >> 24 == 0
        if fit_pit_edges:
            src = _clean_vx_pit_inner_corners(src, ts)
        precise_half = self.generation_mode in ("automatic", "texture_synthesis", "block_2x3_vx", "block_3x4_xp")
        native_vx_block = _is_native_vx_layout(src) or (
            ts == th
            and self.format == AutotileFormat.VX_ACE_2X3
            and self.generation_mode == "block_2x3_vx"
            and selection == (2, 3)
        )
        opposing_info = (
            None
            if (self.originals_only or fit_pit_edges or native_vx_block)
            else _analyze_opposing_borders(src, sub_map, ts, th, precise_half)
        )
        # Generate each of the 47 canonical tiles
        for idx, mask in enumerate(CANONICAL_47_MASKS):
            tx = (idx % cols) * ts
            ty = (idx // cols) * th
            if self.originals_only:
                variant = self.get_matching_custom_variant(mask)
                if variant and variant.source_asset_id == self.source_asset_id and variant.source_rect and self.source_rect:
                    x, y, w, h = variant.source_rect
                    rect = QRect(x - self.source_rect[0], y - self.source_rect[1], w, h)
                    if src.rect().contains(rect) and (w, h) == (ts, th):
                        painter.drawImage(tx, ty, src, rect.x(), rect.y(), w, h)
                continue
            has_opposing_h = not (mask & MASK_W) and not (mask & MASK_E)
            has_opposing_v = not (mask & MASK_N) and not (mask & MASK_S)
            if (has_opposing_h or has_opposing_v) and self.custom_variants:
                narrow_variant = self.get_matching_custom_variant(mask)
                if (
                    narrow_variant
                    and narrow_variant.source_asset_id == self.source_asset_id
                    and narrow_variant.source_rect
                    and self.source_rect
                ):
                    vx, vy, vw, vh = narrow_variant.source_rect
                    vrect = QRect(vx - self.source_rect[0], vy - self.source_rect[1], vw, vh)
                    if src.rect().contains(vrect) and (vw, vh) == (ts, th):
                        painter.drawImage(tx, ty, src, vrect.x(), vrect.y(), vw, vh)
                        continue
            states = mask_to_quadrant_states(mask)

            # Preserve the native edge profile where its wall is exposed.
            # Suppress the same pixels when a center quadrant tiles open floor.
            layout = (bool(mask & MASK_W and mask & MASK_E), bool(mask & MASK_N and mask & MASK_S))
            tile_source = src
            if fit_pit_edges:
                if layout not in pit_sources:
                    fitted = _join_vx_pit_profiles(src, ts, *layout)
                    pit_sources[layout] = fitted, _vx_center_overhangs(fitted, ts)
                tile_source, overhangs = pit_sources[layout]
            hidden = sum(side for side in overhangs if mask & side)
            key = (layout if fit_pit_edges else None, hidden)
            if hidden and key not in center_sources:
                cleaned = tile_source.copy()
                floor = src.pixel(ts, 2 * ts)
                for side, points in overhangs.items():
                    if hidden & side:
                        for x, y in points:
                            cleaned.setPixel(x, y, floor)
                center_sources[key] = cleaned

            # Paste 4 quarter-tiles
            quad_offsets = [
                (0, 0),       # TL
                (ht, 0),      # TR
                (0, hh),      # BL
                (ht, hh),     # BR
            ]

            need_opposing_fix = (
                opposing_info is not None
                and (
                    (opposing_info["collide_h"] and has_opposing_h)
                    or (opposing_info["collide_v"] and has_opposing_v)
                )
            )
            if need_opposing_fix:
                base_tile = QImage(ts, th, QImage.Format.Format_ARGB32)
                base_tile.fill(0)
                bp = QPainter(base_tile)
                bp.setRenderHint(QPainter.RenderHint.Antialiasing, False)
                bp.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
                bp.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
                for q_idx in range(4):
                    state = states[q_idx]
                    src_rect = _quad_src_rect(sub_map, q_idx, state, ts, th, precise_half)
                    quarter_source = center_sources.get(key, tile_source) if state == QUAD_CENTER else tile_source
                    bp.drawImage(
                        quad_offsets[q_idx][0],
                        quad_offsets[q_idx][1],
                        quarter_source,
                        src_rect.x(),
                        src_rect.y(),
                        src_rect.width(),
                        src_rect.height(),
                    )
                bp.end()
                resolved = _compose_opposing_borders_tile(
                    base_tile, tile_source, sub_map, mask, ts, th, opposing_info, precise_half
                )
                painter.drawImage(tx, ty, resolved)
            else:
                for q_idx in range(4):
                    state = states[q_idx]
                    src_rect = _quad_src_rect(sub_map, q_idx, state, ts, th, precise_half)
                    dest_x = tx + quad_offsets[q_idx][0]
                    dest_y = ty + quad_offsets[q_idx][1]
                    quarter_source = center_sources.get(key, tile_source) if state == QUAD_CENTER else tile_source
                    painter.drawImage(dest_x, dest_y, quarter_source, src_rect.x(), src_rect.y(), src_rect.width(), src_rect.height())

        # Slot 47 (last slot at bottom-right, (7, 5)): Representative / Preview tile!
        # In VX/Ace and XP, top-left 1x1 full tile of source is the designated preview tile!
        preview_dest_x = 7 * ts
        preview_dest_y = 5 * th
        if not self.originals_only:
            painter.drawImage(preview_dest_x, preview_dest_y, src, 0, 0, ts, th)

        painter.end()

        self._atlas_image = atlas
        self._atlas_pixmap = QPixmap.fromImage(atlas)

        # Extract representative 1x1 preview tile
        prev_img = src.copy(0, 0, ts, th)
        self._preview_pixmap = QPixmap.fromImage(prev_img)
        self._composite_preview_cache.clear()

        return True

    def get_composite_preview_pixmap(
        self, size: int = 48, asset_manager: Optional[Any] = None
    ) -> QPixmap:
        """
        Renders a cached mini path-connection thumbnail (L-bend for surfaces or
        3-cell straight run for fences/linear structures) using the actual
        generated atlas so thumbnails show real connected path graphics.
        """
        size = max(16, int(size))
        cached = self._composite_preview_cache.get(size)
        if cached is not None and not cached.isNull():
            return cached

        atlas_pm = self.get_atlas_pixmap(asset_manager)
        if atlas_pm.isNull():
            return self.get_preview_pixmap(size, asset_manager)

        ts = self.tile_size
        th = self.tile_height
        is_fence = self.material_type == "fence"

        if is_fence:
            # 3x1 horizontal fence run: left cap (E), middle (W+E), right cap (W)
            grid_w, grid_h = 3, 1
            cells = [
                (0, 0, MASK_E),
                (1, 0, MASK_W | MASK_E),
                (2, 0, MASK_W),
            ]
        else:
            # 2x2 L-bend connection: TL corner (E+S), TR cap (W), BL cap (N)
            grid_w, grid_h = 2, 2
            cells = [
                (0, 0, MASK_E | MASK_S),
                (1, 0, MASK_W),
                (0, 1, MASK_N),
            ]

        comp = QImage(grid_w * ts, grid_h * th, QImage.Format.Format_ARGB32)
        comp.fill(Qt.GlobalColor.transparent)
        p = QPainter(comp)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        for cx, cy, mask in cells:
            cv = self.get_matching_custom_variant(mask, cx, cy)
            drawn = False
            if cv is not None and asset_manager is not None and hasattr(asset_manager, "get_pixmap"):
                src_pm = asset_manager.get_pixmap(cv.source_asset_id)
                if src_pm and not src_pm.isNull():
                    if cv.source_rect:
                        rx, ry, rw, rh = cv.source_rect
                    else:
                        rx, ry, rw, rh = cv.source_col * ts, cv.source_row * th, ts, th
                    p.drawPixmap(QRect(cx * ts, cy * th, ts, th), src_pm, QRect(rx, ry, rw, rh))
                    drawn = True
            if not drawn:
                sx, sy, sw, sh = self.get_tile_slice_for_mask(mask, cx, cy)
                p.drawPixmap(QRect(cx * ts, cy * th, ts, th), atlas_pm, QRect(sx, sy, sw, sh))
        p.end()

        pm = QPixmap.fromImage(comp).scaled(
            size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation
        )
        self._composite_preview_cache[size] = pm
        return pm

    def get_preview_pixmap(
        self, size: Optional[int] = None, asset_manager: Optional[Any] = None
    ) -> QPixmap:
        """Returns the representative 1x1 thumbnail of this Autotile for the palette."""
        if not self._preview_pixmap or self._preview_pixmap.isNull():
            self.rebuild_atlas(asset_manager)

        if self._preview_pixmap and not self._preview_pixmap.isNull():
            if size and size != self.tile_size:
                return self._preview_pixmap.scaled(
                    size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation
                )
            return self._preview_pixmap

        # Fallback
        pm = QPixmap(size or self.tile_size, size or self.tile_size)
        pm.fill(QColor("#3f8f35"))
        return pm

    def get_tile_slice_for_mask(
        self, mask: int, col: int = 0, row: int = 0
    ) -> Tuple[int, int, int, int]:
        """
        Returns (source_x, source_y, tile_w, tile_h) on the composite atlas for the given mask.
        Supports deterministic center variant selection if configured.
        """
        c_mask = canonicalize_blob_mask(mask)
        idx = MASK_TO_CANONICAL_INDEX.get(c_mask, 0)
        ts = self.tile_size
        cols = 8

        # If solid center (mask 255) and center variants are configured, apply deterministic variant
        if c_mask == 255 and self.center_variants:
            candidates = [(1.0, idx), *[(v["weight"], v["idx"]) for v in self.center_variants]]
            total_w = sum(w for w, _ in candidates)
            h = deterministic_cell_hash(self.seed, col, row)
            target = (h % 1000000) / 1000000.0 * total_w
            accum = 0.0
            for w, variant_idx in candidates:
                accum += w
                if accum >= target:
                    idx = variant_idx
                    break

        sx = (idx % cols) * ts
        sy = (idx // cols) * self.tile_height
        return (sx, sy, ts, self.tile_height)

    @property
    def atlas_pixmap(self) -> QPixmap:
        return self.get_atlas_pixmap()

    def get_atlas_pixmap(self, asset_manager: Optional[Any] = None) -> QPixmap:
        if not self._atlas_pixmap or self._atlas_pixmap.isNull():
            self.rebuild_atlas(asset_manager)
        return self._atlas_pixmap or QPixmap()

    def get_frame_atlas_pixmap(
        self, frame_index: int, asset_manager: Optional[Any] = None
    ) -> QPixmap:
        """Returns the cached synthesized 47-blob atlas QPixmap for animation `frame_index`."""
        anim = self.animation
        if isinstance(anim, dict):
            from .animation import AnimationDefinition
            anim = AnimationDefinition.from_dict(anim)
        if not anim or not getattr(anim, "enabled", False) or not getattr(anim, "frames", None):
            return self.get_atlas_pixmap(asset_manager)

        idx = max(0, min(len(anim.frames) - 1, int(frame_index)))
        cached = self._frame_atlas_cache.get(idx)
        if cached is not None and not cached.isNull():
            return cached

        frame = anim.frames[idx]
        # Frame 0 matching base source rect reuses the primary atlas directly
        base_sx = self.source_col * self.tile_size
        base_sy = self.source_row * self.tile_height
        if (
            idx == 0
            and frame.source_x == base_sx
            and frame.source_y == base_sy
            and (not frame.asset_id or frame.asset_id == self.source_asset_id)
        ):
            pm = self.get_atlas_pixmap(asset_manager)
            if pm and not pm.isNull():
                self._frame_atlas_cache[0] = pm
            return pm

        # Build a lightweight frame-shifted copy sharing the source QImage (zero re-decoding)
        data = self.to_dict()
        data["animation"] = None
        data["source_asset_id"] = frame.asset_id or self.source_asset_id
        data["source_col"] = max(0, int(frame.source_x) // max(1, self.tile_size))
        data["source_row"] = max(0, int(frame.source_y) // max(1, self.tile_height))
        data["source_w_tiles"] = max(1, int(frame.frame_w_tiles or self.source_w_tiles))
        data["source_h_tiles"] = max(1, int(frame.frame_h_tiles or self.source_h_tiles))
        data["source_rect"] = (
            int(frame.source_x),
            int(frame.source_y),
            max(1, int(frame.source_w or self.tile_size)),
            max(1, int(frame.source_h or self.tile_height)),
        )
        frame_at = RPGAutotile.from_dict(data)
        # Do NOT copy self._source_qimage (which is already cropped to frame 0);
        # let frame_at slice its own frame rect from asset_manager's cached sheet image.
        pm = frame_at.get_atlas_pixmap(asset_manager)
        if pm and not pm.isNull():
            self._frame_atlas_cache[idx] = pm
            return pm
        return self.get_atlas_pixmap(asset_manager)

    def has_valid_atlas(self, asset_manager: Optional[Any] = None) -> bool:
        pm = self.get_atlas_pixmap(asset_manager)
        if not pm or pm.isNull():
            return False
        return pm.width() >= 8 * self.tile_size and pm.height() >= 6 * self.tile_height

    def add_custom_variant(self, variant: CustomPathVariant) -> None:
        self.custom_variants.append(variant)

    def remove_custom_variant(self, variant_id: str) -> None:
        self.custom_variants = [v for v in self.custom_variants if v.id != variant_id]

    def clone_as_new_definition(self) -> "RPGAutotile":
        """
        Forks a fresh independent RPGAutotile definition with a new ID so editing
        a definition never retroactively mutates already-painted tiles on maps.
        """
        data = self.to_dict()
        data["id"] = str(uuid.uuid4())
        data["archived"] = False
        cloned = RPGAutotile.from_dict(data)
        if self._source_qimage and not self._source_qimage.isNull():
            cloned.set_source_qimage(self._source_qimage.copy())
        return cloned

    def get_matching_custom_variant(
        self, mask: int, col: int = 0, row: int = 0
    ) -> Optional[CustomPathVariant]:
        """
        Finds the highest-priority CustomPathVariant matching the canonical mask.
        If multiple variants share the highest priority, chooses deterministically
        using weighted random selection seeded by (self.seed, col, row).
        """
        if not self.custom_variants:
            return None
        c_mask = canonicalize_blob_mask(mask)
        matches = [v for v in self.custom_variants if v.mask == c_mask]
        if not matches:
            return None
        max_prio = max(v.priority for v in matches)
        top = [v for v in matches if v.priority == max_prio]
        if len(top) == 1:
            return top[0]
        total_w = sum(v.weight for v in top)
        h = deterministic_cell_hash(self.seed, col, row, salt=1337)
        target = (h % 1000000) / 1000000.0 * total_w
        accum = 0.0
        for v in top:
            accum += v.weight
            if accum >= target:
                return v
        return top[-1]

    # --------------------------------------------------------------------------
    # SERIALIZATION
    # --------------------------------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "terrain_type": self.terrain_type,
            "format": self.format.value,
            "tile_size": self.tile_size,
            "tile_height": self.tile_height,
            "source_image_path": self.source_image_path,
            "source_asset_id": self.source_asset_id,
            "source_rect": list(self.source_rect) if self.source_rect else None,
            "seed": self.seed,
            "source_col": self.source_col,
            "source_row": self.source_row,
            "source_w_tiles": self.source_w_tiles,
            "source_h_tiles": self.source_h_tiles,
            "generation_mode": self.generation_mode,
            "synthesis_rect": self.synthesis_rect,
            "originals_only": self.originals_only,
            "edge_style": self.edge_style,
            "material_type": self.material_type,
            "texture_orientation": self.texture_orientation,
            "inspect_adjacent": self.inspect_adjacent,
            "composition_width": self.composition_width,
            "composition_height": self.composition_height,
            "path_width": self.path_width,
            "rim_balance": self.rim_balance,
            "archived": self.archived,
            "folder": self.folder,
            "is_favorite": self.is_favorite,
            "created_at": self.created_at,
            "last_used_at": self.last_used_at,
            "sort_order": self.sort_order,
            "center_variants": self.center_variants,
            "custom_variants": [v.to_dict() for v in self.custom_variants],
            "animation": self.animation.to_dict() if hasattr(self.animation, "to_dict") else self.animation,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RPGAutotile":
        autotile = cls(
            name=data.get("name", "Autotile"),
            terrain_type=data.get("terrain_type", "Ground"),
            autotile_format=AutotileFormat(data.get("format", AutotileFormat.VX_ACE_2X3.value)),
            tile_size=int(data.get("tile_size", 32)),
            tile_height=int(data["tile_height"]) if data.get("tile_height") is not None else None,
            autotile_id=data.get("id"),
            source_image_path=data.get("source_image_path"),
            source_asset_id=data.get("source_asset_id"),
            source_rect=tuple(data["source_rect"]) if data.get("source_rect") else None,
            seed=int(data.get("seed", 42)),
            source_col=int(data.get("source_col", 0)),
            source_row=int(data.get("source_row", 0)),
            source_w_tiles=int(data.get("source_w_tiles", 1)),
            source_h_tiles=int(data.get("source_h_tiles", 1)),
            generation_mode=data.get("generation_mode", "auto"),
            synthesis_rect=data.get("synthesis_rect"),
            originals_only=data.get("originals_only", data.get("generation_mode") == "prebuilt_tiles"),
            edge_style=data.get("edge_style", "organic"),
            material_type=data.get("material_type", "auto"),
            texture_orientation=data.get("texture_orientation", "auto"),
            inspect_adjacent=bool(data.get("inspect_adjacent", False)),
            composition_width=int(data.get("composition_width", 1)),
            composition_height=int(data.get("composition_height", 1)),
            path_width=int(data.get("path_width", 1)),
            rim_balance=float(data.get("rim_balance", 0.40)),
            archived=bool(data.get("archived", False)),
            folder=str(data.get("folder", "")),
            is_favorite=bool(data.get("is_favorite", False)),
            created_at=data.get("created_at"),
            last_used_at=float(data.get("last_used_at", 0.0)),
            sort_order=int(data.get("sort_order", 0)),
            animation=data.get("animation"),
        )
        autotile.center_variants = list(data.get("center_variants", []))
        autotile.custom_variants = [
            CustomPathVariant.from_dict(v) for v in data.get("custom_variants", [])
        ]
        return autotile


def choose_original_source(sheet, mode, variants, missing_masks):
    """Resolve the atlas source after compatible original masks have been assigned."""
    if mode != "automatic":
        return mode, None
    if not missing_masks:
        return "prebuilt_tiles", None
    candidates = []
    for variant in variants:
        if variant.origin == "auto" and variant.source_rect:
            rect = tuple(variant.source_rect)
            coverage = _tile_alpha_ratio(sheet.copy(*rect))
            if coverage > 0:
                candidates.append((variant.mask.bit_count(), coverage, rect))
    if candidates:
        return mode, max(candidates)[2]
    return mode, None


def create_rpg_autotile_from_tile(
    name: str,
    source_asset_id: str,
    sheet: QImage,
    col: int,
    row: int,
    tile_size: int = 32,
    mode: Optional[str] = None,
    edge_style: Optional[str] = None,
    terrain_type: str = "path",
    seed: int = 42,
    w_tiles: int = 1,
    h_tiles: int = 1,
    path_width: int = 1,
    rim_balance: float = 0.40,
    tile_height: Optional[int] = None,
    material_type: str = "auto",
    texture_orientation: str = "auto",
    inspect_adjacent: bool = False,
) -> RPGAutotile:
    """
    Factory creating a ready-to-paint RPGAutotile from a selected tile or WxH region
    in an existing tileset.
    """
    ts = max(8, int(tile_size))
    th = max(8, int(tile_height)) if tile_height is not None else ts
    if mode is None:
        mode = "automatic" if material_type == "auto" else "auto"
    if edge_style is None:
        edge_style = "auto" if mode in ("automatic", "texture_synthesis") else "organic"
    variants = []
    scale = 1
    source_mode, fallback = mode, None
    if mode in ("automatic", "prebuilt_tiles"):
        from .paths.prebuilt_analyzer import analyze_prebuilt_region, detect_prebuilt_layout_organization
        layout = detect_prebuilt_layout_organization(sheet, col, row, w_tiles, h_tiles, ts, th)
        if mode == "prebuilt_tiles" or layout.is_prebuilt:
            result = analyze_prebuilt_region(sheet, source_asset_id, col, row, w_tiles, h_tiles, ts, th)
            variants = result.variants
            scale = layout.scale
            source_mode, fallback = choose_original_source(sheet, mode, variants, result.missing_masks)
    src_img, fmt, desc = synthesize_from_tileset_context(
        sheet.copy(*fallback) if fallback else sheet,
        0 if fallback else col, 0 if fallback else row, ts * scale if fallback else ts, mode=source_mode, edge_style=edge_style,
        w_tiles=1 if fallback else w_tiles, h_tiles=1 if fallback else h_tiles, rim_balance=rim_balance,
        tile_height=th * scale if fallback else th,
        material_type=material_type,
        texture_orientation=texture_orientation,
        inspect_adjacent=inspect_adjacent,
    )
    autotile = RPGAutotile(
        name=name,
        terrain_type=terrain_type,
        autotile_format=fmt,
        tile_size=ts * scale,
        tile_height=th * scale,
        originals_only=source_mode == "prebuilt_tiles",
        synthesis_rect=fallback,
        source_asset_id=source_asset_id,
        source_rect=(col * ts, row * th, w_tiles * ts, h_tiles * th),
        seed=seed,
        source_col=col,
        source_row=row,
        source_w_tiles=w_tiles,
        source_h_tiles=h_tiles,
        generation_mode=mode,
        edge_style=edge_style,
        material_type=material_type,
        texture_orientation=texture_orientation,
        inspect_adjacent=inspect_adjacent,
        composition_width=w_tiles if mode == "composition_wxh" else 1,
        composition_height=h_tiles if mode == "composition_wxh" else 1,
        path_width=path_width,
        rim_balance=rim_balance,
    )
    autotile.custom_variants = variants
    autotile.set_source_qimage(src_img)
    return autotile


# ==============================================================================
# SELECTED AUTOTILE PALETTE WRAPPER
# ==============================================================================
class SelectedAutotile:
    """
    Palette selection object representing a chosen RPG Maker Autotile.
    When this is selected, the Brush tool paints with this autotile.
    """

    def __init__(self, autotile: RPGAutotile):
        self.autotile = autotile
        self.id = autotile.id
        self.name = autotile.name
        self.terrain_type = autotile.terrain_type
        self.tile_size = autotile.tile_size

    @property
    def is_autotile(self) -> bool:
        return True

    @property
    def asset_id(self) -> str:
        return self.autotile.id
