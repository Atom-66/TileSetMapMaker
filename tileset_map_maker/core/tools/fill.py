# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
from collections import deque
from typing import Dict, List, Tuple, Optional, Set
from .base import BaseTool, ToolContext
from ...models.layer import MapItem
from ..history import TileBatchCommand, TileFillCommand
from ..native_bridge import OperationTimer, get_native_module


class FillTool(BaseTool):
    """Fills a contiguous area of matching tiles or empty cells."""

    def __init__(self):
        super().__init__("Wypełnianie", shortcut="G")

    def on_press(self, col: int, row: int, context: ToolContext) -> None:
        layer = context.active_layer
        if not layer or layer.locked or not context.project.get_effective_visible(layer):
            return

        w = context.project.map_width
        h = context.project.map_height
        if not (0 <= col < w and 0 <= row < h):
            return

        replacement_template = self.create_item_from_selection(col, row, context)
        if not replacement_template:
            return

        target_tile = layer.get_tile(col, row)

        target_rot = int(round(target_tile.rotation)) % 360 if target_tile else 0
        target_fx = bool(target_tile.flip_x) if target_tile else False
        target_fy = bool(target_tile.flip_y) if target_tile else False

        # Check if already the replacement
        if (
            target_tile
            and target_tile.asset_id == replacement_template.asset_id
            and target_tile.source_x == replacement_template.source_x
            and target_tile.source_y == replacement_template.source_y
            and target_rot == int(round(replacement_template.rotation)) % 360
            and target_fx == bool(replacement_template.flip_x)
            and target_fy == bool(replacement_template.flip_y)
        ):
            return

        changes: Dict[Tuple[int, int], Tuple[Optional[MapItem], Optional[MapItem]]] = {}
        native = get_native_module()

        with OperationTimer("map_flood_fill"):
            bounds = None
            if native is not None and hasattr(native, "grid_flood_fill_u8"):
                grid = bytearray(w * h)
                if target_tile is None:
                    if layer.tiles:
                        for (tc, tr) in layer.tiles.keys():
                            if 0 <= tc < w and 0 <= tr < h:
                                grid[tr * w + tc] = 1
                else:
                    t_aid = target_tile.asset_id
                    t_sx = target_tile.source_x
                    t_sy = target_tile.source_y
                    for (tc, tr), curr in layer.tiles.items():
                        if 0 <= tc < w and 0 <= tr < h:
                            if (
                                curr.asset_id == t_aid
                                and curr.source_x == t_sx
                                and curr.source_y == t_sy
                                and int(round(curr.rotation)) % 360 == target_rot
                                and bool(curr.flip_x) == target_fx
                                and bool(curr.flip_y) == target_fy
                            ):
                                grid[tr * w + tc] = 1
                coords, min_c, min_r, max_c, max_r = native.grid_flood_fill_u8(
                    bytes(grid), w, h, col, row
                )
                if coords:
                    bounds = (min_c, min_r, max_c, max_r)
            elif native is not None:
                grid_i32 = [0] * (w * h)
                if target_tile is None:
                    for (tc, tr) in layer.tiles.keys():
                        if 0 <= tc < w and 0 <= tr < h:
                            grid_i32[tr * w + tc] = 1
                else:
                    t_aid = target_tile.asset_id
                    t_sx = target_tile.source_x
                    t_sy = target_tile.source_y
                    for (tc, tr), curr in layer.tiles.items():
                        if 0 <= tc < w and 0 <= tr < h:
                            if (
                                curr.asset_id == t_aid
                                and curr.source_x == t_sx
                                and curr.source_y == t_sy
                                and int(round(curr.rotation)) % 360 == target_rot
                                and bool(curr.flip_x) == target_fx
                                and bool(curr.flip_y) == target_fy
                            ):
                                grid_i32[tr * w + tc] = 1
                coords = native.grid_flood_fill_i32(grid_i32, w, h, col, row)
            else:
                def is_match(c: int, r: int) -> bool:
                    curr = layer.get_tile(c, r)
                    if target_tile is None:
                        return curr is None
                    if curr is None:
                        return False
                    return (
                        curr.asset_id == target_tile.asset_id
                        and curr.source_x == target_tile.source_x
                        and curr.source_y == target_tile.source_y
                        and int(round(curr.rotation)) % 360 == target_rot
                        and bool(curr.flip_x) == target_fx
                        and bool(curr.flip_y) == target_fy
                    )

                queue = deque([(col, row)])
                visited: Set[Tuple[int, int]] = {(col, row)}
                coords = []
                while queue:
                    cx, cy = queue.popleft()
                    coords.append((cx, cy))
                    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                        nx, ny = cx + dx, cy + dy
                        if 0 <= nx < w and 0 <= ny < h and (nx, ny) not in visited:
                            if is_match(nx, ny):
                                visited.add((nx, ny))
                                queue.append((nx, ny))

            use_random = bool(context.brush_settings.random_variant)
            avoid_adj = bool(context.brush_settings.avoid_adjacent)
            if not use_random:
                if coords:
                    before_non_empty = layer.fill_uniform_coords(
                        coords, replacement_template, bounds=bounds
                    )
                    cmd = TileFillCommand(
                        context.project,
                        layer.id,
                        coords,
                        before_non_empty,
                        replacement_template.clone(),
                        description="Wypełnienie wiadrem",
                        bounds=bounds,
                    )
                    context.history_manager.push(cmd)
                return
            else:
                for cx, cy in coords:
                    prev_tile = layer.get_tile(cx, cy)
                    adj = None
                    if avoid_adj:
                        adj = [
                            layer.get_tile(cx - 1, cy),
                            layer.get_tile(cx + 1, cy),
                            layer.get_tile(cx, cy - 1),
                            layer.get_tile(cx, cy + 1),
                        ]
                    v = context.brush_settings.pick_variant(context.selected_asset, avoid_adjacent_items=adj)
                    items = self.create_items_from_selection(cx, cy, context, override_asset=v)
                    new_tile = items[0] if items else replacement_template.clone()
                    new_tile.col = cx
                    new_tile.row = cy
                    layer.set_tile(cx, cy, new_tile)
                    changes[(cx, cy)] = (prev_tile, new_tile)

        if changes:
            cmd = TileBatchCommand(
                context.project,
                layer.id,
                changes,
                description="Wypełnienie wiadrem",
            )
            context.history_manager.push(cmd)
