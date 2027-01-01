# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Builds a multi-layer or flattened StampPreset from a layer group subtree."""

from typing import Any, Dict, List, Optional, Tuple

from ..models.layer_group import collect_group_subtree, group_path_parts
from ..models.stamp import StampLayerData, StampPreset


def _copy_items_in_bounds(
    layer,
    min_col: int,
    min_row: int,
    max_col: int,
    max_row: int,
    tile_size: int,
    *,
    overwrite: Optional[Dict[Tuple[int, int], Any]] = None,
) -> Dict[Tuple[int, int], Any]:
    target: Dict[Tuple[int, int], Any] = overwrite if overwrite is not None else {}
    for (col, row), item in layer.tiles.items():
        if not (min_col <= col <= max_col and min_row <= row <= max_row):
            continue
        rel_c = col - min_col
        rel_r = row - min_row
        clone = item.clone()
        clone.col = rel_c
        clone.row = rel_r
        if getattr(clone, "free_x", None) is not None:
            clone.free_x = clone.free_x - min_col * tile_size
        if getattr(clone, "free_y", None) is not None:
            clone.free_y = clone.free_y - min_row * tile_size
        target[(rel_c, rel_r)] = clone
    return target


def build_stamp_from_group(
    map_model: Any,
    group_id: str,
    name: str,
    *,
    folder: str = "",
    scope: str = "global",
    tight_bounds: bool = True,
    include_hidden: bool = False,
    keep_empty: bool = False,
    flatten: bool = False,
    asset_manager: Optional[Any] = None,
    anchor: Tuple[int, int] = (0, 0),
) -> Optional[StampPreset]:
    """Extracts a group subtree into a StampPreset.

    Returns ``None`` when the group has no visible tiles to capture.
    """
    root = map_model.get_layer(group_id) if map_model is not None else None
    if root is None or not root.is_group:
        return None

    subtree = collect_group_subtree(map_model, group_id)
    ordered_layers = [layer for layer in subtree if not layer.is_group]

    included: List[Tuple[Any, bool, str]] = []
    for layer in ordered_layers:
        effective_visible = bool(map_model.get_effective_visible(layer))
        if not include_hidden and not effective_visible:
            continue
        path = "/".join(group_path_parts(map_model, layer, stop_group_id=group_id))
        included.append((layer, effective_visible, path))

    # Compute bounds from tiles that will actually be captured.
    coords: List[Tuple[int, int]] = []
    for layer, _visible, _path in included:
        if not keep_empty and not layer.tiles:
            continue
        coords.extend(layer.tiles.keys())
    if not coords:
        return None

    if tight_bounds:
        min_col = min(c for c, _r in coords)
        max_col = max(c for c, _r in coords)
        min_row = min(r for _c, r in coords)
        max_row = max(r for _c, r in coords)
    else:
        min_col, min_row = 0, 0
        max_col = max(0, int(map_model.map_width) - 1)
        max_row = max(0, int(map_model.map_height) - 1)

    width = max(1, max_col - min_col + 1)
    height = max(1, max_row - min_row + 1)

    stamp_layers: List[StampLayerData] = []
    tile_size = max(1, int(map_model.tile_size))
    if flatten:
        merged_items: Dict[Tuple[int, int], Any] = {}
        first_type = "tile"
        for index, (layer, _visible, _path) in enumerate(included):
            if index == 0 and getattr(layer, "layer_type", "tile") != "tile":
                first_type = layer.layer_type
            _copy_items_in_bounds(
                layer,
                min_col,
                min_row,
                max_col,
                max_row,
                tile_size,
                overwrite=merged_items,
            )
        if not merged_items:
            return None
        stamp_layers.append(
            StampLayerData(
                name=root.name or name,
                layer_type=first_type,
                opacity=1.0,
                visible=True,
                blend_mode="normal",
                group_path="",
                items=merged_items,
            )
        )
    else:
        for layer, visible, group_path in included:
            if not layer.tiles and not keep_empty:
                continue
            items = _copy_items_in_bounds(
                layer, min_col, min_row, max_col, max_row, tile_size
            )
            if not items and not keep_empty:
                continue
            stamp_layers.append(
                StampLayerData(
                    name=layer.name,
                    layer_type=layer.layer_type,
                    opacity=layer.opacity,
                    visible=visible,
                    blend_mode=getattr(layer, "blend_mode", "normal") or "normal",
                    group_path=group_path,
                    items=items,
                )
            )
        if not stamp_layers:
            return None

    preset = StampPreset(
        name=name.strip() or root.name or "Stamp",
        width=width,
        height=height,
        layers=stamp_layers,
        folder=folder.strip("/") if folder else "",
        tile_size=int(map_model.tile_size),
        anchor=anchor,
        scope=scope if scope in ("global", "project") else "global",
    )
    preset.set_anchor(int(anchor[0]), int(anchor[1]))
    if asset_manager is not None:
        preset.update_asset_refs(asset_manager)
    return preset
