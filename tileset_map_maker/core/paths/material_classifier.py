# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""
Local, deterministic material classification and adaptive synthesis strategies
for the TileSet Map Maker Paths Generator.

Handles arbitrary tile dimensions (tw x th) and arbitrary selection grids
(1x1, 2x2, 2x3, 3x3, 4x4, 4x6, 6x4, 8x8, WxH) without external services.
"""
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QImage, QPainter


class MaterialType(str, Enum):
    AUTO = "auto"
    ORGANIC = "organic"
    DIRECTIONAL = "directional"
    STRUCTURED = "structured"
    FENCE = "fence"
    COMPLEX_AUTOTILE = "complex_autotile"


class TextureOrientation(str, Enum):
    AUTO = "auto"
    HORIZONTAL = "horizontal"
    VERTICAL = "vertical"
    PRESERVE_SOURCE = "preserve_source"
    FOLLOW_PATH = "follow_path"


@dataclass
class MaterialProperties:
    dominant_orientation: str = "isotropic"  # "horizontal" | "vertical" | "isotropic"
    anisotropy: float = 0.0
    hole_cells: List[Tuple[int, int]] = field(default_factory=list)
    opaque_cells: List[Tuple[int, int]] = field(default_factory=list)
    interior_alpha_mean: float = 1.0
    overall_alpha_mean: float = 1.0
    border_transparent: bool = False
    tile_dimensions: Tuple[int, int] = (0, 0)
    grid_dimensions: Tuple[int, int] = (0, 0)
    pattern_period: Tuple[int, int] = (0, 0)
    pattern_phase: Tuple[int, int] = (0, 0)
    axis_symmetry: Tuple[bool, bool] = (False, False)
    opposing_open_widths: Tuple[int, int] = (0, 0)
    connection_width_px: int = 0
    edge_irregularity: float = 0.0
    edge_continuity: float = 0.0
    alpha_transition_rate: float = 0.0
    adjacent_hints: List[Tuple[int, int]] = field(default_factory=list)
    missing_variants: List[str] = field(default_factory=list)

    @property
    def has_linear_connections(self) -> bool:
        return (self.alpha_transition_rate >= 0.14 and self.overall_alpha_mean < 0.82
                and any(0 < span < size * 0.8 for span, size in zip(self.opposing_open_widths, reversed(self.tile_dimensions))))

    @property
    def has_internal_hole(self) -> bool:
        return bool(self.hole_cells)

    @property
    def orientation(self) -> TextureOrientation:
        if self.dominant_orientation == "vertical":
            return TextureOrientation.VERTICAL
        if self.dominant_orientation == "horizontal":
            return TextureOrientation.HORIZONTAL
        return TextureOrientation.AUTO


@dataclass
class MaterialAnalysis(MaterialProperties):
    """Legacy classification attached only for consumers of the original API."""
    detected_type: MaterialType = MaterialType.ORGANIC
    confidence: float = 0.8


def _cell_alpha_ratio(img: QImage, x0: int, y0: int, w: int, h: int) -> float:
    step_x = max(1, w // 12)
    step_y = max(1, h // 12)
    opaque = 0
    total = 0
    for y in range(y0, y0 + h, step_y):
        for x in range(x0, x0 + w, step_x):
            total += 1
            if ((img.pixel(x, y) >> 24) & 0xFF) > 25:
                opaque += 1
    return opaque / float(max(1, total))


def _cell_directional_energy(img: QImage, x0: int, y0: int, w: int, h: int) -> Tuple[float, float]:
    """
    Computes Sobel-like horizontal (gx) and vertical (gy) luminance gradient energy
    over opaque pixels.
    - Vertical planks/slats produce strong horizontal transitions -> gx >> gy.
    - Horizontal planks/bricks produce strong vertical transitions -> gy >> gx.
    """
    step_x = max(1, w // 16)
    step_y = max(1, h // 16)
    gx_sum = 0.0
    gy_sum = 0.0
    samples = 0

    def _luma_alpha(px: int, py: int) -> Tuple[float, int]:
        p = img.pixel(px, py)
        a = (p >> 24) & 0xFF
        r = (p >> 16) & 0xFF
        g = (p >> 8) & 0xFF
        b = p & 0xFF
        return (0.299 * r + 0.587 * g + 0.114 * b), a

    for y in range(y0 + 1, y0 + h - 1, step_y):
        for x in range(x0 + 1, x0 + w - 1, step_x):
            _, a0 = _luma_alpha(x, y)
            if a0 < 128:
                continue
            lx1, ax1 = _luma_alpha(x - 1, y)
            lx2, ax2 = _luma_alpha(x + 1, y)
            ly1, ay1 = _luma_alpha(x, y - 1)
            ly2, ay2 = _luma_alpha(x, y + 1)
            if ax1 >= 128 and ax2 >= 128 and ay1 >= 128 and ay2 >= 128:
                gx_sum += abs(lx2 - lx1)
                gy_sum += abs(ly2 - ly1)
                samples += 1
    if samples == 0:
        return 0.0, 0.0
    return gx_sum / samples, gy_sum / samples


def _cell_alpha_transitions(img: QImage, x0: int, y0: int, w: int, h: int) -> float:
    """Measures frequency of opaque<->transparent transitions (high on fences/lattices)."""
    step_x = max(1, w // 16)
    step_y = max(1, h // 16)
    transitions = 0
    checks = 0
    for y in range(y0, y0 + h, step_y):
        prev = ((img.pixel(x0, y) >> 24) & 0xFF) > 40
        for x in range(x0 + step_x, x0 + w, step_x):
            cur = ((img.pixel(x, y) >> 24) & 0xFF) > 40
            checks += 1
            if cur != prev:
                transitions += 1
            prev = cur
    for x in range(x0, x0 + w, step_x):
        prev = ((img.pixel(x, y0) >> 24) & 0xFF) > 40
        for y in range(y0 + step_y, y0 + h, step_y):
            cur = ((img.pixel(x, y) >> 24) & 0xFF) > 40
            checks += 1
            if cur != prev:
                transitions += 1
            prev = cur
    return transitions / float(max(1, checks))


def _axis_pattern(lines: List[Tuple[int, ...]]) -> Tuple[int, int, bool]:
    """Measure exact or genuine non-flat approximate repetition on sampled parallel scanlines."""
    width = len(lines[0])
    symmetric = all(line == line[::-1] for line in lines)
    if all(len(set(line)) <= 1 for line in lines):
        return 0, 0, symmetric
    for period in range(1, width // 2 + 1):
        if all(line[period:] == line[:-period] for line in lines):
            # Anchor the cycle to its lexicographically smallest column sequence.
            cycle = list(zip(*(line[:period] for line in lines)))
            phase = min(range(period), key=lambda offset: cycle[offset:] + cycle[:offset])
            return period, phase, symmetric
    # Approximate periodicity for hand-drawn pixel art with subtle shading variation:
    # require genuine internal contrast (baseline_sad > 0.06) so flat/uniform interiors
    # never false-positive as periodic patterns.
    sads_by_period: Dict[int, float] = {}
    for period in range(2, width // 2 + 1):
        sad_sum = 0.0
        count = 0
        for line in lines:
            for i in range(width - period):
                p1 = line[i]
                p2 = line[i + period]
                a1 = (p1 >> 24) & 0xFF
                a2 = (p2 >> 24) & 0xFF
                if a1 < 25 and a2 < 25:
                    continue
                sad_sum += _rgb_sad(p1, p2)
                count += 1
        if count > 0:
            sads_by_period[period] = sad_sum / count
    if len(sads_by_period) >= 3:
        max_sad = max(sads_by_period.values())
        best_period, best_sad = min(sads_by_period.items(), key=lambda kv: kv[1])
        if max_sad >= 0.06 and best_sad < 0.075 and best_sad <= max_sad * 0.45:
            return best_period, 0, symmetric
    return 0, 0, symmetric


def _rgb_sad(p1: int, p2: int) -> float:
    return (
        abs(((p1 >> 16) & 0xFF) - ((p2 >> 16) & 0xFF))
        + abs(((p1 >> 8) & 0xFF) - ((p2 >> 8) & 0xFF))
        + abs((p1 & 0xFF) - (p2 & 0xFF))
        + abs(((p1 >> 24) & 0xFF) - ((p2 >> 24) & 0xFF))
    ) / 1020.0


def _measure_2x2_seam_score(vx_2x3: QImage, tw: int, th: int) -> float:
    """Measures average boundary seam discontinuity across tiling boundaries of a 2x3 VX source."""
    ht = max(1, tw // 2)
    hv = max(1, th // 2)
    total = 0.0
    count = 0
    for y in range(2 * hv, 4 * hv):
        total += _rgb_sad(vx_2x3.pixel(ht, y), vx_2x3.pixel(3 * ht - 1, y))
        count += 1
    for x in range(ht, 3 * ht):
        total += _rgb_sad(vx_2x3.pixel(x, 2 * hv), vx_2x3.pixel(x, 4 * hv - 1))
        count += 1
    return total / max(1, count)


def is_cohesive_structured_2x2(
    patch_2x2: QImage,
    tw: int,
    th: int,
    properties: Optional[MaterialProperties] = None,
) -> bool:
    """
    Universal pixel-based check (no material categories): returns True when a 2x2
    selection represents a cohesive directional or periodic full-rect surface (e.g.
    planks, shingles, bricks, tiled roofs, masonry) rather than a centered circular/organic
    path island surrounded by contrasting ground or transparent margin.
    """
    if patch_2x2.width() < 2 * tw or patch_2x2.height() < 2 * th:
        return False
    if patch_2x2.format() != QImage.Format.Format_ARGB32:
        patch_2x2 = patch_2x2.convertToFormat(QImage.Format.Format_ARGB32)

    w = 2 * tw
    h = 2 * th
    # Non-square 2x2 always uses cohesive WxH synthesis (legacy 2x2 assumes square tiles)
    if tw != th:
        return True

    # 1. Check rectangular opaque coverage (centered organic paths with wide transparent
    #    margins or circular medallions should stay on synthesize_vx_ace_from_2x2).
    opaque = 0
    total = 0
    step_x = max(1, w // 32)
    step_y = max(1, h // 32)
    for y in range(0, h, step_y):
        for x in range(0, w, step_x):
            total += 1
            if ((patch_2x2.pixel(x, y) >> 24) & 0xFF) > 25:
                opaque += 1
    coverage = opaque / max(1, total)
    if coverage < 0.78:
        return False

    # 2. Check directional energy on the interior core at 1px resolution (no subsampling
    #    aliasing that could skip over crisp 1..6px architectural beams or mortar lines).
    ht = max(1, tw // 2)
    hv = max(1, th // 2)
    gx_sum = 0.0
    gy_sum = 0.0
    g_samples = 0
    for y in range(hv + 1, hv + th - 1):
        for x in range(ht + 1, ht + tw - 1):
            p0 = patch_2x2.pixel(x, y)
            if ((p0 >> 24) & 0xFF) < 128:
                continue
            pl = patch_2x2.pixel(x - 1, y)
            pr = patch_2x2.pixel(x + 1, y)
            pt = patch_2x2.pixel(x, y - 1)
            pb = patch_2x2.pixel(x, y + 1)
            if (
                ((pl >> 24) & 0xFF) >= 128
                and ((pr >> 24) & 0xFF) >= 128
                and ((pt >> 24) & 0xFF) >= 128
                and ((pb >> 24) & 0xFF) >= 128
            ):
                ll = 0.299 * ((pl >> 16) & 0xFF) + 0.587 * ((pl >> 8) & 0xFF) + 0.114 * (pl & 0xFF)
                lr = 0.299 * ((pr >> 16) & 0xFF) + 0.587 * ((pr >> 8) & 0xFF) + 0.114 * (pr & 0xFF)
                lt = 0.299 * ((pt >> 16) & 0xFF) + 0.587 * ((pt >> 8) & 0xFF) + 0.114 * (pt & 0xFF)
                lb = 0.299 * ((pb >> 16) & 0xFF) + 0.587 * ((pb >> 8) & 0xFF) + 0.114 * (pb & 0xFF)
                gx_sum += abs(lr - ll)
                gy_sum += abs(lb - lt)
                g_samples += 1
    gx = gx_sum / max(1, g_samples)
    gy = gy_sum / max(1, g_samples)
    max_g = max(gx, gy)
    min_g = min(gx, gy)
    anisotropy = max_g / max(1e-4, min_g)

    # 3. Check genuine non-flat periodicity on the interior core
    (px, _, _), (py, _, _) = _pattern_axes(patch_2x2, ht, hv, tw, th)
    has_period = (px >= 2) or (py >= 2)

    # 4. Reject centered circular/ring islands surrounded by a flat uniform outer collar
    #    (where all 4 outer corners + inner collar pixels share a uniform flat background color)
    c_tl = patch_2x2.pixel(2, 2)
    c_tr = patch_2x2.pixel(w - 3, 2)
    c_bl = patch_2x2.pixel(2, h - 3)
    c_br = patch_2x2.pixel(w - 3, h - 3)
    in_tl = patch_2x2.pixel(ht // 2, hv // 2)
    in_br = patch_2x2.pixel(w - 1 - ht // 2, h - 1 - hv // 2)
    outer_collar_uniform = (
        all(_rgb_sad(c_tl, c) < 0.08 for c in (c_tr, c_bl, c_br))
        and _rgb_sad(c_tl, in_tl) < 0.08
        and _rgb_sad(c_br, in_br) < 0.08
    )
    if outer_collar_uniform:
        # Check if the outer corner region is flat (zero texture) — a flat uniform collar
        # around all 4 corners indicates a centered medallion or ring, not a full-rect surface.
        cgx, cgy = _cell_directional_energy(patch_2x2, 0, 0, max(4, ht // 2), max(4, hv // 2))
        if cgx + cgy < 1.5:
            return False

    # Strong directional texture (e.g. planks/roof/shingles) OR genuine repeating period
    if anisotropy >= 1.65 and max_g >= 4.0:
        return True
    if has_period and max_g >= 3.0:
        return True
    # Full-rect 2D structured 2x2 surfaces (e.g. tiled roofs with vertical ridges +
    # horizontal courses, timber-framed plaster walls, log-end walls, brick/stone masonry)
    # that are NOT a closed circular/ring medallion in a uniform outer collar.
    if max_g >= 1.5 and not outer_collar_uniform:
        from tileset_map_maker.core.rpg_autotile import _is_closed_2x2_patch

        if not _is_closed_2x2_patch(patch_2x2, tw)[0]:
            return True
    return False


def _measure_uniform_perimeter_outline(
    patch_2x2: QImage, tw: int, th: int
) -> Tuple[int, int]:
    """
    Detect whether a 2x2 surface has a genuine uniform 1..2 px solid perimeter outline
    on ALL four outer edges (e.g. a framed tile/slab) as opposed to a directional or
    periodic texture whose edges vary naturally (e.g. wooden logs, planks, shingles).

    Returns (outline_x, outline_y) in pixels — (0, 0) when no uniform 4-sided outline exists.
    """
    w = 2 * tw
    h = 2 * th
    ht = max(1, tw // 2)
    hv = max(1, th // 2)
    if w < 8 or h < 8:
        return 0, 0

    # Sample the outermost 1px ring along all 4 edges
    top_px = [patch_2x2.pixel(x, 0) for x in range(1, w - 1, max(1, w // 16))]
    bot_px = [patch_2x2.pixel(x, h - 1) for x in range(1, w - 1, max(1, w // 16))]
    left_px = [patch_2x2.pixel(0, y) for y in range(1, h - 1, max(1, h // 16))]
    right_px = [patch_2x2.pixel(w - 1, y) for y in range(1, h - 1, max(1, h // 16))]
    all_border = top_px + bot_px + left_px + right_px
    if not all_border:
        return 0, 0

    # All 4 outer edges must be opaque and mutually uniform (low variance around border)
    if any(((px >> 24) & 0xFF) <= 25 for px in all_border):
        return 0, 0
    ref = all_border[0]
    if any(_rgb_sad(ref, px) > 0.10 for px in all_border):
        return 0, 0

    # And the border must clearly contrast with the interior core
    interior_samples = [
        patch_2x2.pixel(ht, hv),
        patch_2x2.pixel(2 * ht, hv),
        patch_2x2.pixel(ht, 2 * hv),
        patch_2x2.pixel(2 * ht, 2 * hv),
    ]
    mean_diff = sum(_rgb_sad(ref, px) for px in interior_samples) / len(interior_samples)
    if mean_diff < 0.18:
        return 0, 0

    # Measure outline thickness up to 2px along X and Y
    ox = 1
    if w >= 12 and all(_rgb_sad(ref, patch_2x2.pixel(1, y)) <= 0.10 for y in range(2, h - 2, max(1, h // 12))):
        ox = 2
    oy = 1
    if h >= 12 and all(_rgb_sad(ref, patch_2x2.pixel(x, 1)) <= 0.10 for x in range(2, w - 2, max(1, w // 12))):
        oy = 2
    return ox, oy


def synthesize_cohesive_2x2_surface(
    patch_2x2: QImage,
    tw: int,
    th: int,
    analysis: Optional[MaterialProperties] = None,
) -> QImage:
    """
    Universal, distortion-free 2x2 -> 2x3 RPG Maker VX Ace synthesizer for cohesive
    directional/periodic surfaces (e.g. wooden roofs, planks, shingles, bricks, walls).

    Treats the 2x2 selection as ONE cohesive 4x4 half-tile source (q00..q33):
    - Maps q00..q33 directly onto the 4x4 VX Ace body (rows 2..5) with zero blurring,
      zero tri-wave mirroring, zero half-tile phase corruption, and zero rotation/flipping.
    - Preserves exact element width, texture direction, and perimeter endings.
    - Maps each VX Ace inner corner (cols 2..3, rows 0..1) from the EXACT same native-phase
      interior quadrant as the QUAD_CENTER it replaces in SUBTILES_VX_ACE:
        * Inner TL (2, 0) <- TL_CENTER (2, 4) = q22 (2*ht, 2*hv)
        * Inner TR (3, 0) <- TR_CENTER (1, 4) = q12 (1*ht, 2*hv)
        * Inner BL (2, 1) <- BL_CENTER (2, 3) = q21 (2*ht, 1*hv)
        * Inner BR (3, 1) <- BR_CENTER (1, 3) = q11 (1*ht, 1*hv)
      This keeps texture lines 100% phase-aligned across all concave L/U/T/hole junctions
      with zero rectangular half-tile jumps or stamped outer-corner patches.
    - Works for any square or rectangular tile size (tw x th).
    """
    if patch_2x2.format() != QImage.Format.Format_ARGB32:
        patch_2x2 = patch_2x2.convertToFormat(QImage.Format.Format_ARGB32)

    ht = max(1, tw // 2)
    hv = max(1, th // 2)
    out = QImage(2 * tw, 3 * th, QImage.Format.Format_ARGB32)
    out.fill(QColor(0, 0, 0, 0))
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)

    # 1. Rows 2..5 (full 2*tw x 2*th VX Ace body): direct 1:1 cohesive copy of patch_2x2!
    #    - 2x2 painted rectangle reproduces the original 2x2 graphic pixel-for-pixel.
    #    - Edges (q10,q20 / q13,q23 / q01,q02 / q31,q32) and interior (q11,q21,q12,q22)
    #      retain exact native alignment, direction, and element width.
    p.drawImage(0, th, patch_2x2, 0, 0, 2 * tw, 2 * th)

    # 2. Standalone / preview icon (cols 0..1, rows 0..1): 4 outer corners (q00, q30, q03, q33)
    p.drawImage(0, 0, patch_2x2, 0, 0, ht, hv)                         # TL
    p.drawImage(ht, 0, patch_2x2, 2 * tw - (tw - ht), 0, tw - ht, hv)  # TR
    p.drawImage(0, hv, patch_2x2, 0, 2 * th - (th - hv), ht, th - hv)  # BL
    p.drawImage(ht, hv, patch_2x2, 2 * tw - (tw - ht), 2 * th - (th - hv), tw - ht, th - hv)  # BR

    # 3. Inner corners (cols 2..3, rows 0..1): copy from the EXACT native-phase QUAD_CENTER
    #    quadrants they replace in SUBTILES_VX_ACE so vertical/horizontal texture continuity
    #    is never broken at concave notches, L/U/T junctions, or internal holes!
    #      TL inner (2, 0) replaces TL_CENTER (2, 4) -> patch_2x2(2*ht, 2*hv)
    #      TR inner (3, 0) replaces TR_CENTER (1, 4) -> patch_2x2(1*ht, 2*hv)
    #      BL inner (2, 1) replaces BL_CENTER (2, 3) -> patch_2x2(2*ht, 1*hv)
    #      BR inner (3, 1) replaces BR_CENTER (1, 3) -> patch_2x2(1*ht, 1*hv)
    rw = tw - ht
    bh = th - hv
    p.drawImage(tw, 0, patch_2x2, tw, th, ht, hv)          # (2, 0) Inner TL <- q22
    p.drawImage(tw + ht, 0, patch_2x2, ht, th, rw, hv)     # (3, 0) Inner TR <- q12
    p.drawImage(tw, hv, patch_2x2, tw, hv, ht, bh)         # (2, 1) Inner BL <- q21
    p.drawImage(tw + ht, hv, patch_2x2, ht, hv, rw, bh)    # (3, 1) Inner BR <- q11
    p.end()

    # 4. Only if all 4 outer edges share a genuine uniform 1..2 px perimeter outline
    #    (e.g. a framed stone slab), carry that exact thin outline pixel into the concave tip.
    #    Directional/periodic textures without a uniform 4-sided outline stay 100% untouched.
    ox, oy = _measure_uniform_perimeter_outline(patch_2x2, tw, th)
    if ox > 0 and oy > 0:
        for dy in range(oy):
            for dx in range(ox):
                out.setPixel(tw + dx, dy, patch_2x2.pixel(dx, dy))
                out.setPixel(2 * tw - 1 - dx, dy, patch_2x2.pixel(2 * tw - 1 - dx, dy))
                out.setPixel(tw + dx, th - 1 - dy, patch_2x2.pixel(dx, 2 * th - 1 - dy))
                out.setPixel(2 * tw - 1 - dx, th - 1 - dy, patch_2x2.pixel(2 * tw - 1 - dx, 2 * th - 1 - dy))

    return out


def _pattern_axes(sheet, ox, oy, tw, th):
    ys = sorted({i * (th - 1) // 8 for i in range(9)})
    xs = sorted({i * (tw - 1) // 8 for i in range(9)})
    rows = [tuple(sheet.pixel(ox + x, oy + y) for x in range(tw)) for y in ys]
    cols = [tuple(sheet.pixel(ox + x, oy + y) for y in range(th)) for x in xs]
    return _axis_pattern(rows), _axis_pattern(cols)


def analyze_material_properties(
    sheet: QImage,
    col: int,
    row: int,
    w_t: int,
    h_t: int,
    tw: int,
    th: int,
    inspect_adjacent: bool = False,
    orientation_min_coverage: float = 0.15,
) -> MaterialProperties:
    """
    Measure a selection in source pixels and retain independent structural observations.
    """
    if sheet.format() != QImage.Format.Format_ARGB32:
        sheet = sheet.convertToFormat(QImage.Format.Format_ARGB32)

    alpha_grid: Dict[Tuple[int, int], float] = {}
    opaque_cells: List[Tuple[int, int]] = []
    hole_cells: List[Tuple[int, int]] = []
    gx_total = 0.0
    gy_total = 0.0
    dir_cells = 0
    trans_sum = 0.0
    trans_cells = 0
    contour_flips = 0
    contour_samples = 0
    for ry in range(h_t):
        for rx in range(w_t):
            px = (col + rx) * tw
            py = (row + ry) * th
            if px < 0 or py < 0 or px + tw > sheet.width() or py + th > sheet.height():
                continue
            step_x = max(1, tw // 24)
            step_y = max(1, th // 24)
            for x in range(px, px + tw, step_x):
                samples = [
                    ((sheet.pixel(x, py + edge_y) >> 24) & 0xFF) > 25
                    for edge_y in (0, th - 1)
                ]
                contour_samples += len(samples)
                contour_flips += int(samples[0] != samples[1])
            for y in range(py, py + th, step_y):
                samples = [
                    ((sheet.pixel(px + edge_x, y) >> 24) & 0xFF) > 25
                    for edge_x in (0, tw - 1)
                ]
                contour_samples += len(samples)
                contour_flips += int(samples[0] != samples[1])

    for ry in range(h_t):
        for rx in range(w_t):
            px = (col + rx) * tw
            py = (row + ry) * th
            if px < 0 or py < 0 or px + tw > sheet.width() or py + th > sheet.height():
                alpha_grid[(rx, ry)] = 0.0
                continue
            ar = _cell_alpha_ratio(sheet, px, py, tw, th)
            alpha_grid[(rx, ry)] = ar
            if ar >= 0.72:
                opaque_cells.append((rx, ry))
            if ar >= orientation_min_coverage:
                gx, gy = _cell_directional_energy(sheet, px, py, tw, th)
                gx_total += gx
                gy_total += gy
                dir_cells += 1
            if ar >= 0.15:
                trans_sum += _cell_alpha_transitions(sheet, px, py, tw, th)
                trans_cells += 1

    # Detect internal holes (empty cells strictly inside the selection or surrounded by >=2 opaque neighbors)
    for ry in range(h_t):
        for rx in range(w_t):
            if alpha_grid.get((rx, ry), 0.0) < 0.15:
                nbr_opaque = 0
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    if alpha_grid.get((rx + dx, ry + dy), 0.0) >= 0.45:
                        nbr_opaque += 1
                if nbr_opaque >= 2 and (0 < rx < w_t - 1 or 0 < ry < h_t - 1):
                    hole_cells.append((rx, ry))

    all_alphas = list(alpha_grid.values())
    overall_alpha = sum(all_alphas) / float(max(1, len(all_alphas)))
    interior_alphas = [
        alpha_grid[(rx, ry)]
        for ry in range(1, max(1, h_t - 1))
        for rx in range(1, max(1, w_t - 1))
        if (rx, ry) in alpha_grid and (rx, ry) not in hole_cells
    ]
    interior_alpha = (
        sum(interior_alphas) / float(len(interior_alphas))
        if interior_alphas
        else overall_alpha
    )
    alpha_trans = trans_sum / float(max(1, trans_cells))

    # Dominant texture direction
    anisotropy = abs(gx_total - gy_total) / (gx_total + gy_total + 1e-6)
    if dir_cells > 0 and gx_total > gy_total * 1.32:
        dominant_orientation = "vertical"
    elif dir_cells > 0 and gy_total > gx_total * 1.32:
        dominant_orientation = "horizontal"
    else:
        dominant_orientation = "isotropic"

    # Border transparency check
    border_alphas = [
        alpha_grid[(rx, ry)]
        for ry in range(h_t)
        for rx in range(w_t)
        if rx == 0 or rx == w_t - 1 or ry == 0 or ry == h_t - 1
    ]
    border_transparent = bool(border_alphas) and (min(border_alphas) < 0.92)

    # Optional adjacent context scan (1 tile outside selection)
    adjacent_hints: List[Tuple[int, int]] = []
    if inspect_adjacent:
        max_cols = sheet.width() // tw
        max_rows = sheet.height() // th
        for dc in range(-1, w_t + 1):
            for dr in range(-1, h_t + 1):
                if 0 <= dc < w_t and 0 <= dr < h_t:
                    continue
                nc, nr = col + dc, row + dr
                if 0 <= nc < max_cols and 0 <= nr < max_rows:
                    ar = _cell_alpha_ratio(sheet, nc * tw, nr * th, tw, th)
                    if 0.12 <= ar <= 0.98:
                        adjacent_hints.append((nc, nr))

    # Sample the most opaque source cell so empty padding cannot define a pattern.
    period_x = phase_x = period_y = phase_y = 0
    sym_x = sym_y = False
    open_w = open_h = 0
    if alpha_grid and max(alpha_grid.values()) > 0:
        rx, ry = max(alpha_grid, key=alpha_grid.get)
        ox, oy = (col + rx) * tw, (row + ry) * th
        horizontal, vertical = _pattern_axes(sheet, ox, oy, tw, th)
        period_x, phase_x, sym_x = horizontal
        period_y, phase_y, sym_y = vertical
        open_w = sum(min(sheet.pixel(ox, oy + y), sheet.pixel(ox + tw - 1, oy + y)) >> 24 > 25 for y in range(th))
        open_h = sum(min(sheet.pixel(ox + x, oy), sheet.pixel(ox + x, oy + th - 1)) >> 24 > 25 for x in range(tw))

    # Measure raw edge-to-edge continuity independently of texture identity.
    continuity_sum = 0.0
    continuity_samples = 0
    sample_limit_x = max(1, th // 16)
    sample_limit_y = max(1, tw // 16)
    for ry in range(h_t):
        for rx in range(w_t):
            px = (col + rx) * tw
            py = (row + ry) * th
            if px < 0 or py < 0 or px + tw > sheet.width() or py + th > sheet.height():
                continue
            neighbors = []
            if rx + 1 < w_t:
                if px + 2 * tw <= sheet.width():
                    neighbors.append(("x", px + tw, py))
            if ry + 1 < h_t:
                if py + 2 * th <= sheet.height():
                    neighbors.append(("y", px, py + th))
            for axis, nx, ny in neighbors:
                length = th if axis == "x" else tw
                step = sample_limit_x if axis == "x" else sample_limit_y
                for offset in range(0, length, step):
                    if axis == "x":
                        first = sheet.pixel(nx - 1, ny + offset)
                        second = sheet.pixel(nx, ny + offset)
                    else:
                        first = sheet.pixel(nx + offset, ny - 1)
                        second = sheet.pixel(nx + offset, ny)
                    first_a, second_a = (first >> 24) & 0xFF, (second >> 24) & 0xFF
                    if (first_a > 25) == (second_a > 25):
                        alpha_score = 1.0
                    else:
                        alpha_score = 0.0
                    if first_a > 25 and second_a > 25:
                        color_dist = (
                            abs(((first >> 16) & 0xFF) - ((second >> 16) & 0xFF))
                            + abs(((first >> 8) & 0xFF) - ((second >> 8) & 0xFF))
                            + abs((first & 0xFF) - (second & 0xFF))
                        ) / 765.0
                    else:
                        color_dist = 0.0
                    continuity_sum += (alpha_score + max(0.0, 1.0 - color_dist)) * 0.5
                    continuity_samples += 1

    return MaterialProperties(
        tile_dimensions=(tw, th),
        grid_dimensions=(w_t, h_t),
        pattern_period=(period_x, period_y),
        pattern_phase=(phase_x, phase_y),
        axis_symmetry=(sym_x, sym_y),
        opposing_open_widths=(open_w, open_h),
        connection_width_px=int(round((open_w + open_h) / 2.0)),
        edge_irregularity=round(contour_flips / float(max(1, contour_samples)), 4),
        edge_continuity=round(
            continuity_sum / float(max(1, continuity_samples)), 4
        ),
        dominant_orientation=dominant_orientation,
        anisotropy=round(anisotropy, 3),
        hole_cells=hole_cells,
        opaque_cells=opaque_cells,
        interior_alpha_mean=round(interior_alpha, 3),
        overall_alpha_mean=round(overall_alpha, 3),
        border_transparent=border_transparent,
        alpha_transition_rate=alpha_trans,
        adjacent_hints=adjacent_hints,
    )


def classify_material_region(
    sheet: QImage, col: int, row: int, w_t: int, h_t: int, tw: int, th: int,
    inspect_adjacent: bool = False,
) -> MaterialAnalysis:
    """Compatibility adapter for saved classification-based strategies."""
    analysis = analyze_material_properties(sheet, col, row, w_t, h_t, tw, th, inspect_adjacent, orientation_min_coverage=0.72)
    # Material classification rules
    if analysis.alpha_transition_rate >= 0.14 and analysis.overall_alpha_mean < 0.82:
        detected = MaterialType.FENCE
        confidence = min(0.95, 0.70 + analysis.alpha_transition_rate)
    elif analysis.dominant_orientation != "isotropic" and analysis.anisotropy >= 0.16 and analysis.interior_alpha_mean >= 0.65:
        detected = MaterialType.DIRECTIONAL
        confidence = min(0.96, 0.72 + analysis.anisotropy * 0.5)
    elif (w_t >= 3 and h_t >= 3) and analysis.hole_cells:
        detected = MaterialType.COMPLEX_AUTOTILE
        confidence = 0.88
    elif not analysis.border_transparent and analysis.interior_alpha_mean >= 0.95 and analysis.anisotropy >= 0.08:
        detected = MaterialType.STRUCTURED
        confidence = 0.80
    else:
        detected = MaterialType.ORGANIC
        confidence = 0.82

    return MaterialAnalysis(**vars(analysis), detected_type=detected, confidence=round(confidence, 2))


def _pick_best_cell(
    candidates: List[Tuple[int, int]],
    sheet: QImage,
    col: int,
    row: int,
    tw: int,
    th: int,
    hole_set: set,
    prefer_opaque: bool = True,
) -> Tuple[int, int]:
    best = candidates[0]
    best_score = -1.0
    for rx, ry in candidates:
        if (rx, ry) in hole_set:
            continue
        ar = _cell_alpha_ratio(sheet, (col + rx) * tw, (row + ry) * th, tw, th)
        score = ar if prefer_opaque else (1.0 - abs(ar - 0.5))
        if score > best_score:
            best_score = score
            best = (rx, ry)
    return best


def _extract_tile(sheet: QImage, col: int, row: int, rx: int, ry: int, tw: int, th: int) -> QImage:
    out = QImage(tw, th, QImage.Format.Format_ARGB32)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
    p.drawImage(0, 0, sheet, (col + rx) * tw, (row + ry) * th, tw, th)
    p.end()
    return out


def _compose_vx_2x3_from_parts(
    tw: int,
    th: int,
    tl_tile: QImage,
    tr_tile: QImage,
    bl_tile: QImage,
    br_tile: QImage,
    top_tile: QImage,
    bot_tile: QImage,
    left_tile: QImage,
    right_tile: QImage,
    center_tile: QImage,
    inner_tl: QImage,
    inner_tr: QImage,
    inner_bl: QImage,
    inner_br: QImage,
) -> QImage:
    """
    Assembles a canonical official RPG Maker VX 2x3 (2*tw x 3*th) source sheet
    following SUBTILES_VX_ACE with pixel-exact CompositionMode_Source copying:
      TL(0): OUTER=(0,2), EDGE_H=(2,2), EDGE_V=(0,4), INNER=(2,0), CENTER=(2,4)
      TR(1): OUTER=(3,2), EDGE_H=(1,2), EDGE_V=(3,4), INNER=(3,0), CENTER=(1,4)
      BL(2): OUTER=(0,5), EDGE_H=(2,5), EDGE_V=(0,3), INNER=(2,1), CENTER=(2,3)
      BR(3): OUTER=(3,5), EDGE_H=(1,5), EDGE_V=(3,3), INNER=(3,1), CENTER=(1,3)
    """
    hw, hh = tw // 2, th // 2
    res = QImage(2 * tw, 3 * th, QImage.Format.Format_ARGB32)
    res.fill(Qt.GlobalColor.transparent)
    p = QPainter(res)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)

    def draw_quarter(qx, qy, image, sx, sy):
        x, y = qx * tw // 2, qy * th // 2
        w, h = (qx + 1) * tw // 2 - x, (qy + 1) * th // 2 - y
        p.drawImage(x, y, image, sx, sy, w, h)

    # Row 0-1, Col 0-1: 1x1 Island preview composed from outer corners
    draw_quarter(0, 0, tl_tile, 0, 0)
    draw_quarter(1, 0, tr_tile, hw, 0)
    draw_quarter(0, 1, bl_tile, 0, hh)
    draw_quarter(1, 1, br_tile, hw, hh)

    # Row 0-1, Col 2-3: 4 Inner corners
    draw_quarter(2, 0, inner_tl, 0, 0)
    draw_quarter(3, 0, inner_tr, 0, 0)
    draw_quarter(2, 1, inner_bl, 0, 0)
    draw_quarter(3, 1, inner_br, 0, 0)

    # Row 2: Top outer corners & top horizontal edge (official VX order: (1,2)=TR_EDGE_H, (2,2)=TL_EDGE_H)
    draw_quarter(0, 2, tl_tile, 0, 0)
    draw_quarter(1, 2, top_tile, hw, 0)
    draw_quarter(2, 2, top_tile, 0, 0)
    draw_quarter(3, 2, tr_tile, hw, 0)

    # Row 3: BL_EDGE_V (0,3), BR_CENTER (1,3), BL_CENTER (2,3), BR_EDGE_V (3,3)
    draw_quarter(0, 3, left_tile, 0, hh)
    draw_quarter(1, 3, center_tile, hw, hh)
    draw_quarter(2, 3, center_tile, 0, hh)
    draw_quarter(3, 3, right_tile, hw, hh)

    # Row 4: TL_EDGE_V (0,4), TR_CENTER (1,4), TL_CENTER (2,4), TR_EDGE_V (3,4)
    draw_quarter(0, 4, left_tile, 0, 0)
    draw_quarter(1, 4, center_tile, hw, 0)
    draw_quarter(2, 4, center_tile, 0, 0)
    draw_quarter(3, 4, right_tile, hw, 0)

    # Row 5: Bottom outer corners & bottom horizontal edge ((1,5)=BR_EDGE_H, (2,5)=BL_EDGE_H)
    draw_quarter(0, 5, bl_tile, 0, hh)
    draw_quarter(1, 5, bot_tile, hw, hh)
    draw_quarter(2, 5, bot_tile, 0, hh)
    draw_quarter(3, 5, br_tile, hw, hh)

    p.end()
    return res


def _extract_inner_corners_from_hole_or_edges(
    sheet: QImage,
    col: int,
    row: int,
    w_t: int,
    h_t: int,
    tw: int,
    th: int,
    hole_cells: List[Tuple[int, int]],
    center_tile: QImage,
    tl_tile: QImage,
    tr_tile: QImage,
    bl_tile: QImage,
    br_tile: QImage,
) -> Tuple[QImage, QImage, QImage, QImage]:
    """
    Extracts true concave inner corners from tiles surrounding an internal hole
    inside a WxH selection (e.g., 4x4 sheets with an empty hole at (2, 1)), or
    falls back cleanly to center_tile + subtle corner border accent.
    """
    hw, hh = tw // 2, th // 2
    in_tl = center_tile.copy(0, 0, hw, hh)
    in_tr = center_tile.copy(hw, 0, tw - hw, hh)
    in_bl = center_tile.copy(0, hh, hw, th - hh)
    in_br = center_tile.copy(hw, hh, tw - hw, th - hh)

    if hole_cells:
        hx, hy = hole_cells[0]
        # Around a hole at (hx, hy):
        # - Cell (hx + 1, hy + 1) has its TL quadrant facing the hole -> inner_tl!
        # - Cell (hx - 1, hy + 1) has its TR quadrant facing the hole -> inner_tr!
        # - Cell (hx + 1, hy - 1) has its BL quadrant facing the hole -> inner_bl!
        # - Cell (hx - 1, hy - 1) has its BR quadrant facing the hole -> inner_br!
        if hx + 1 < w_t and hy + 1 < h_t:
            in_tl = _extract_tile(sheet, col, row, hx + 1, hy + 1, tw, th).copy(0, 0, hw, hh)
        if hx - 1 >= 0 and hy + 1 < h_t:
            in_tr = _extract_tile(sheet, col, row, hx - 1, hy + 1, tw, th).copy(hw, 0, tw - hw, hh)
        if hx + 1 < w_t and hy - 1 >= 0:
            in_bl = _extract_tile(sheet, col, row, hx + 1, hy - 1, tw, th).copy(0, hh, hw, th - hh)
        if hx - 1 >= 0 and hy - 1 >= 0:
            in_br = _extract_tile(sheet, col, row, hx - 1, hy - 1, tw, th).copy(hw, hh, tw - hw, th - hh)
        return in_tl, in_tr, in_bl, in_br

    # No explicit hole: keep clean center quadrants with outer-corner edge accents at the 2px corner tip
    return in_tl, in_tr, in_bl, in_br


def synthesize_wxh_surface(
    sheet: QImage,
    col: int,
    row: int,
    w_t: int,
    h_t: int,
    tw: int,
    th: int,
    analysis: Optional[MaterialProperties] = None,
    material_type: MaterialType = MaterialType.AUTO,
    orientation: TextureOrientation = TextureOrientation.AUTO,
) -> QImage:
    """
    Synthesizes a direction-preserving, hole-aware 2x3 VX autotile source from
    any WxH selection (e.g. 4x4 planks, 4x4 foliage, 4x6, 6x4, 8x8) without
    discarding interior/edge tiles or rotating directional textures.
    """
    if analysis is None:
        analysis = analyze_material_properties(sheet, col, row, w_t, h_t, tw, th)
    if sheet.format() != QImage.Format.Format_ARGB32:
        sheet = sheet.convertToFormat(QImage.Format.Format_ARGB32)

    hole_set = set(analysis.hole_cells)

    # Outer corners
    tl_tile = _extract_tile(sheet, col, row, 0, 0, tw, th)
    tr_tile = _extract_tile(sheet, col, row, w_t - 1, 0, tw, th)
    bl_tile = _extract_tile(sheet, col, row, 0, h_t - 1, tw, th)
    br_tile = _extract_tile(sheet, col, row, w_t - 1, h_t - 1, tw, th)

    # Perimeter edges (prefer interior-column/row edge tiles, skipping holes)
    top_cands = [(x, 0) for x in range(1, w_t - 1)] or [(0, 0)]
    bot_cands = [(x, h_t - 1) for x in range(1, w_t - 1)] or [(0, h_t - 1)]
    left_cands = [(0, y) for y in range(1, h_t - 1)] or [(0, 0)]
    right_cands = [(w_t - 1, y) for y in range(1, h_t - 1)] or [(w_t - 1, 0)]

    top_pos = _pick_best_cell(top_cands, sheet, col, row, tw, th, hole_set)
    bot_pos = _pick_best_cell(bot_cands, sheet, col, row, tw, th, hole_set)
    left_pos = _pick_best_cell(left_cands, sheet, col, row, tw, th, hole_set)
    right_pos = _pick_best_cell(right_cands, sheet, col, row, tw, th, hole_set)

    top_tile = _extract_tile(sheet, col, row, top_pos[0], top_pos[1], tw, th)
    bot_tile = _extract_tile(sheet, col, row, bot_pos[0], bot_pos[1], tw, th)
    left_tile = _extract_tile(sheet, col, row, left_pos[0], left_pos[1], tw, th)
    right_tile = _extract_tile(sheet, col, row, right_pos[0], right_pos[1], tw, th)

    # Interior tile (strictly prefer opaque interior cells, preserving exact plank direction & phase!)
    interior_cands = [
        (x, y)
        for y in range(1, max(1, h_t - 1))
        for x in range(1, max(1, w_t - 1))
        if (x, y) not in hole_set
    ]
    if not interior_cands:
        interior_cands = [top_pos, left_pos, (0, 0)]
    if not isinstance(analysis, MaterialAnalysis) and orientation in (TextureOrientation.HORIZONTAL, TextureOrientation.VERTICAL):
        aligned = []
        for x, y in interior_cands:
            gx, gy = _cell_directional_energy(sheet, (col + x) * tw, (row + y) * th, tw, th)
            if (orientation == TextureOrientation.VERTICAL and gx > gy or
                    orientation == TextureOrientation.HORIZONTAL and gy > gx):
                aligned.append((x, y))
        interior_cands = aligned or interior_cands
    if not isinstance(analysis, MaterialAnalysis) and any(analysis.pattern_period) and len(interior_cands) > 1:
        in_phase = []
        for x, y in interior_cands:
            axes = _pattern_axes(sheet, (col + x) * tw, (row + y) * th, tw, th)
            if all(not period or axis[:2] == (period, phase)
                   for axis, period, phase in zip(axes, analysis.pattern_period, analysis.pattern_phase)):
                in_phase.append((x, y))
        interior_cands = in_phase or interior_cands
    center_pos = _pick_best_cell(interior_cands, sheet, col, row, tw, th, hole_set)
    center_tile = _extract_tile(sheet, col, row, center_pos[0], center_pos[1], tw, th)

    # Inner corners from internal hole (if present) or clean center fallback
    in_tl, in_tr, in_bl, in_br = _extract_inner_corners_from_hole_or_edges(
        sheet, col, row, w_t, h_t, tw, th,
        analysis.hole_cells, center_tile,
        tl_tile, tr_tile, bl_tile, br_tile,
    )

    return _compose_vx_2x3_from_parts(
        tw, th,
        tl_tile, tr_tile, bl_tile, br_tile,
        top_tile, bot_tile, left_tile, right_tile,
        center_tile,
        in_tl, in_tr, in_bl, in_br,
    )


def synthesize_fence_structure(
    sheet: QImage,
    col: int,
    row: int,
    w_t: int,
    h_t: int,
    tw: int,
    th: int,
    analysis: MaterialProperties,
) -> QImage:
    """
    Synthesizes a perspective-preserving linear/fence 2x3 VX autotile source
    from a WxH fence sheet without blindly rotating upright posts/rails and
    without filling enclosed interiors with duplicated fence lattice.
    """
    if sheet.format() != QImage.Format.Format_ARGB32:
        sheet = sheet.convertToFormat(QImage.Format.Format_ARGB32)

    hole_set = set(analysis.hole_cells)

    tl_tile = _extract_tile(sheet, col, row, 0, 0, tw, th)
    tr_tile = _extract_tile(sheet, col, row, w_t - 1, 0, tw, th)
    bl_tile = _extract_tile(sheet, col, row, 0, h_t - 1, tw, th)
    br_tile = _extract_tile(sheet, col, row, w_t - 1, h_t - 1, tw, th)

    top_cands = [(x, 0) for x in range(1, w_t - 1)] or [(0, 0)]
    bot_cands = [(x, h_t - 1) for x in range(1, w_t - 1)] or [(0, h_t - 1)]
    left_cands = [(0, y) for y in range(1, h_t - 1)] or [(0, 0)]
    right_cands = [(w_t - 1, y) for y in range(1, h_t - 1)] or [(w_t - 1, 0)]

    top_pos = _pick_best_cell(top_cands, sheet, col, row, tw, th, hole_set, prefer_opaque=False)
    bot_pos = _pick_best_cell(bot_cands, sheet, col, row, tw, th, hole_set, prefer_opaque=False)
    left_pos = _pick_best_cell(left_cands, sheet, col, row, tw, th, hole_set, prefer_opaque=False)
    right_pos = _pick_best_cell(right_cands, sheet, col, row, tw, th, hole_set, prefer_opaque=False)

    top_tile = _extract_tile(sheet, col, row, top_pos[0], top_pos[1], tw, th)
    bot_tile = _extract_tile(sheet, col, row, bot_pos[0], bot_pos[1], tw, th)
    left_tile = _extract_tile(sheet, col, row, left_pos[0], left_pos[1], tw, th)
    right_tile = _extract_tile(sheet, col, row, right_pos[0], right_pos[1], tw, th)

    # Closed fence enclosures should remain hollow/transparent inside rather than filling with lattice!
    center_tile = QImage(tw, th, QImage.Format.Format_ARGB32)
    center_tile.fill(Qt.GlobalColor.transparent)

    in_tl, in_tr, in_bl, in_br = _extract_inner_corners_from_hole_or_edges(
        sheet, col, row, w_t, h_t, tw, th,
        analysis.hole_cells, center_tile,
        tl_tile, tr_tile, bl_tile, br_tile,
    )

    return _compose_vx_2x3_from_parts(
        tw, th,
        tl_tile, tr_tile, bl_tile, br_tile,
        top_tile, bot_tile, left_tile, right_tile,
        center_tile,
        in_tl, in_tr, in_bl, in_br,
    )
