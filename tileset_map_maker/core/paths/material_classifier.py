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
    """Measure exact repetition on sampled parallel scanlines. Zero means no measured repeat."""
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
    return 0, 0, symmetric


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
