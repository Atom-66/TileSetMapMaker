# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Deep-copy helpers for layer group trees (identity, ordering and references)."""

import copy
import uuid
from typing import Dict, Iterable, List, Optional, Set, Tuple

from .layer import Layer


def _layer_index(map_model, layer_id: str) -> Optional[int]:
    for idx, layer in enumerate(map_model.layers):
        if layer.id == layer_id:
            return idx
    return None


def collect_group_subtree(map_model, group_id: str) -> List[Layer]:
    """Returns the group and all descendant layers/groups ordered by flat list index."""
    root = map_model.get_layer(group_id)
    if root is None or not root.is_group:
        return []

    # Build parent -> children lookup once to avoid O(n^2) scans on deep trees.
    children_map: Dict[str, List[str]] = {}
    for layer in map_model.layers:
        if layer.group_id:
            children_map.setdefault(layer.group_id, []).append(layer.id)

    descendant_ids: Set[str] = {root.id}
    stack = [root.id]
    while stack:
        parent = stack.pop()
        for child_id in children_map.get(parent, []):
            if child_id not in descendant_ids:
                descendant_ids.add(child_id)
                stack.append(child_id)

    indexed = [
        (idx, layer)
        for idx, layer in enumerate(map_model.layers)
        if layer.id in descendant_ids
    ]
    indexed.sort(key=lambda item: item[0])
    return [layer for _idx, layer in indexed]


def group_ancestor_ids(map_model, layer: Layer) -> List[str]:
    """Returns ancestor group ids ordered from nearest parent up to the root."""
    ancestors: List[str] = []
    seen: Set[str] = {layer.id}
    parent_id = layer.group_id
    while parent_id and parent_id not in seen:
        parent = map_model.get_layer(parent_id)
        if parent is None:
            break
        ancestors.append(parent.id)
        seen.add(parent.id)
        parent_id = parent.group_id
    return ancestors


def group_path_parts(map_model, layer: Layer, stop_group_id: Optional[str] = None) -> List[str]:
    """Returns nested group names from outermost to the direct parent of ``layer``.

    Ancestors at/above ``stop_group_id`` are excluded (selected group root is the stamp root).
    """
    parts: List[str] = []
    seen: Set[str] = set()
    parent_id = layer.group_id
    while parent_id and parent_id not in seen:
        if stop_group_id and parent_id == stop_group_id:
            break
        parent = map_model.get_layer(parent_id)
        if parent is None:
            break
        parts.append(parent.name)
        seen.add(parent_id)
        parent_id = parent.group_id
    parts.reverse()
    return parts


def _clone_item_group_ids(cloned_layers: Iterable[Layer], group_id_map: Dict[str, str]) -> None:
    """Remaps animation `group_id` values on cloned items so copies never sync with originals."""
    for layer in cloned_layers:
        for item in list(layer.tiles.values()) + list(layer.objects):
            old_gid = getattr(item, "group_id", None)
            if not old_gid:
                continue
            new_gid = group_id_map.get(old_gid)
            if new_gid is None:
                new_gid = f"grp_{uuid.uuid4().hex}"
                group_id_map[old_gid] = new_gid
            item.group_id = new_gid


def clone_layer_subtree(
    template_layers: List[Layer],
    *,
    root_old_id: str,
    root_parent_id: Optional[str],
    rename_root: Optional[str] = None,
    rename_root_suffix: Optional[str] = None,
) -> List[Layer]:
    """Clones a list of layers (ordered by flat list order) with new IDs and remapped parents.

    ``template_layers`` must contain the root group plus all its descendants. The cloned root
    receives ``root_parent_id`` as its group parent. All child parent references are remapped
    to the new group IDs so the copied hierarchy is self-contained.
    """
    if not template_layers:
        return []
    old_layers_by_id = {layer.id: layer for layer in template_layers}
    if root_old_id not in old_layers_by_id:
        # Fall back to the first group in the list
        root_old_id = next((l.id for l in template_layers if l.is_group), template_layers[0].id)

    id_map: Dict[str, str] = {layer.id: str(uuid.uuid4()) for layer in template_layers}
    cloned_layers: List[Layer] = []

    for source in template_layers:
        name = source.name
        if source.id == root_old_id:
            if rename_root is not None:
                name = rename_root
            elif rename_root_suffix:
                name = f"{source.name}{rename_root_suffix}"
        cloned = source.clone(new_name=name)
        cloned.id = id_map[source.id]
        if source.id == root_old_id:
            cloned.group_id = root_parent_id
        else:
            old_parent = source.group_id
            cloned.group_id = id_map.get(old_parent, old_parent)
        cloned_layers.append(cloned)

    _clone_item_group_ids(cloned_layers, {})
    return cloned_layers


def clone_group_subtree(
    map_model,
    group_id: str,
    *,
    rename_root_suffix: Optional[str] = None,
    rename_root: Optional[str] = None,
    root_parent_id: Optional[str] = ...,
) -> List[Layer]:
    """Deep-clones a group subtree with fresh IDs, preserving order and all layer data."""
    subtree = collect_group_subtree(map_model, group_id)
    if not subtree:
        return []
    root = map_model.get_layer(group_id)
    parent_id = root.group_id if root_parent_id is ... else root_parent_id
    return clone_layer_subtree(
        subtree,
        root_old_id=group_id,
        root_parent_id=parent_id,
        rename_root=rename_root,
        rename_root_suffix=rename_root_suffix,
    )


def snapshot_group_layers(map_model, group_id: str) -> Dict[str, object]:
    """Captures a detached, reusable clipboard snapshot of a group subtree."""
    subtree = collect_group_subtree(map_model, group_id)
    if not subtree:
        return {}
    root = map_model.get_layer(group_id)
    root_index = next((i for i, layer in enumerate(subtree) if layer.id == group_id), 0)
    templates = clone_layer_subtree(
        subtree,
        root_old_id=group_id,
        root_parent_id=None,
    )
    asset_ids: Set[str] = set()
    for layer in templates:
        for item in list(layer.tiles.values()) + list(layer.objects):
            if getattr(item, "asset_id", None):
                asset_ids.add(item.asset_id)
    return {
        "layers": templates,
        "root_id": templates[root_index].id if templates else "",
        "root_group_id": group_id,
        "root_name": root.name if root else "",
        "tile_size": map_model.tile_size,
        "source_map_id": map_model.id,
        "asset_ids": sorted(asset_ids),
    }


def instantiate_group_snapshot(
    snapshot: Dict[str, object],
    *,
    target_parent_id: Optional[str],
) -> List[Layer]:
    """Creates fresh layers (new IDs) from a clipboard snapshot for pasting."""
    if not snapshot:
        return []
    layers = snapshot.get("layers") or []
    if not isinstance(layers, list) or not layers:
        return []
    root_id = str(snapshot.get("root_id") or "")
    return clone_layer_subtree(
        layers,
        root_old_id=root_id,
        root_parent_id=target_parent_id,
    )


def deep_copy_layer(layer: Layer, new_name: Optional[str] = None) -> Layer:
    """Convenience wrapper preserving detached deep copy semantics for a single layer."""
    cloned = layer.clone(new_name=new_name or layer.name)
    cloned.properties = copy.deepcopy(layer.properties)
    return cloned
