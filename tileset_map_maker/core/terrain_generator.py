# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
from typing import Any, Dict, List, Optional, Tuple

from .autotile_engine import AutoTileEngine
from .history import Command, TileBatchCommand
from ..models.layer import MapItem, Layer
from ..models.project import Project
from ..models.terrain import (
    CATEGORY_FOR_TERRAIN,
    OBJECT_CATEGORIES,
    RESOURCE_CATEGORIES,
    ROUTING_GROUP_FOR_CATEGORY,
    TerrainConfig,
    TerrainGenerator,
    TerrainObject,
    TerrainResult,
    TerrainType,
)

CATEGORY_TITLES = {
    "grass": "Grass",
    "dirt": "Dirt",
    "sand": "Sand",
    "mountain": "Mountain",
    "water": "Water",
    "lake": "Lake",
    "river": "River",
    "road": "Road",
    "bridge": "Bridge",
    "trees": "Trees",
    "bushes": "Bushes",
    "rocks": "Rocks",
    "decorations": "Decorations",
}

DEFAULT_LAYER_NAMES = {
    "ground": "Terrain",
    "water": "Water & Roads",
    "objects": "Objects",
}


class TerrainApplyCommand(Command):
    """Apply one generated terrain snapshot using Layer Routing + Undo/Redo."""

    def __init__(
        self,
        project: Project,
        layer_id: str,
        result: TerrainResult,
        config: TerrainConfig,
        autotile_engine: Optional[AutoTileEngine] = None,
        asset_manager: Optional[Any] = None,
        stamp_manager: Optional[Any] = None,
        layer_names: Optional[Dict[str, str]] = None,
    ):
        super().__init__("Generowanie terenu")
        self.project = project
        self.layer_id = layer_id
        self.result = result
        self.config = config
        self.autotile_engine = autotile_engine
        self.asset_manager = asset_manager
        self.stamp_manager = stamp_manager
        self.layer_names = dict(DEFAULT_LAYER_NAMES)
        if layer_names:
            self.layer_names.update(layer_names)
        self._pending: Dict[str, Dict[Tuple[int, int], MapItem]] = {
            "ground": {},
            "water": {},
            "objects": {},
        }
        self._layer_changes: Dict[str, Dict[Tuple[int, int], Tuple[Optional[MapItem], Optional[MapItem]]]] = {}
        self._created_layer_ids: List[str] = []
        self._created_layers: Dict[str, Layer] = {}
        self._previous_active_layer_id: Optional[str] = None
        self._build_pending()

    # ------------------------------------------------------------------
    # Pending tile construction
    # ------------------------------------------------------------------
    def _build_pending(self) -> None:
        project = self.project
        tile_size = project.tile_size or 32
        for row in range(min(self.result.height, project.map_height)):
            for col in range(min(self.result.width, project.map_width)):
                terrain = self.result.get(col, row)
                after = self._build_terrain_item(terrain, col, row, tile_size)
                if after is None:
                    continue
                group = self._routing_group_for_terrain(terrain)
                self._pending[group][(col, row)] = after

        for obj in self.result.objects:
            self._build_object_items(obj, tile_size)

    def _routing_group_for_terrain(self, terrain: TerrainType) -> str:
        category = CATEGORY_FOR_TERRAIN.get(int(terrain), "grass")
        return ROUTING_GROUP_FOR_CATEGORY.get(category, "water")

    @staticmethod
    def _weighted_pick(
        entries: List[Dict[str, Any]], col: int, row: int, seed: int, salt: int
    ) -> Optional[Dict[str, Any]]:
        if not entries:
            return None
        total = sum(float(entry.get("weight", 1.0)) for entry in entries)
        if total <= 0:
            return entries[0]
        h = TerrainGenerator._hash_noise(col, row, (seed * 31 + salt) & 0xFFFFFFFF)
        target = h * total
        accum = 0.0
        for entry in entries:
            accum += float(entry.get("weight", 1.0))
            if accum >= target:
                return entry
        return entries[-1]

    def _build_terrain_item(
        self, terrain: TerrainType, col: int, row: int, tile_size: int
    ) -> Optional[MapItem]:
        config = self.config
        category = CATEGORY_FOR_TERRAIN.get(int(terrain), "grass")
        terrain_key = terrain.name.casefold()
        entries = list(config.resources.get(category, []))
        if not entries and terrain == TerrainType.BRIDGE:
            entries = list(config.resources.get("road", []))
            category = "road"
        if entries:
            salt = RESOURCE_CATEGORIES.index(category) if category in RESOURCE_CATEGORIES else 0
            entry = self._weighted_pick(entries, col, row, config.seed, salt)
            item = self._item_from_entry(entry, col, row, tile_size, terrain_key)
            if item is not None:
                return item
        # Legacy fallback: tile_mappings / ruleset_ids keyed by terrain name.
        legacy_terrain_key = terrain_key
        if legacy_terrain_key not in config.tile_mappings and legacy_terrain_key not in config.ruleset_ids:
            if terrain == TerrainType.BRIDGE and "road" in config.tile_mappings:
                legacy_terrain_key = "road"
            else:
                legacy_terrain_key = category
        mapping = config.tile_mappings.get(legacy_terrain_key)
        if mapping:
            try:
                asset_id, source_x, source_y, source_w, source_h = mapping
            except (TypeError, ValueError):
                return None
            return MapItem(
                asset_id,
                col,
                row,
                source_x=int(source_x),
                source_y=int(source_y),
                source_w=int(source_w),
                source_h=int(source_h),
                dest_w=tile_size,
                dest_h=tile_size,
                terrain_type=terrain.name.title(),
                is_auto_tiled=False,
            )
        autotile = None
        if self.autotile_engine:
            rpg_id = config.ruleset_ids.get(legacy_terrain_key)
            if rpg_id:
                autotile = self.autotile_engine.get_rpg_autotile(rpg_id)
        if autotile is not None:
            source_x, source_y, source_w, source_h = autotile.get_tile_slice_for_mask(0, col, row)
            return MapItem(
                autotile.id,
                col,
                row,
                source_x=source_x,
                source_y=source_y,
                source_w=source_w,
                source_h=source_h,
                dest_w=tile_size,
                dest_h=tile_size,
                terrain_type=terrain.name.title(),
                is_auto_tiled=True,
            )
        return None

    def _item_from_entry(
        self,
        entry: Optional[Dict[str, Any]],
        col: int,
        row: int,
        tile_size: int,
        terrain_label: str,
        dest_scale: float = 1.0,
    ) -> Optional[MapItem]:
        if not entry:
            return None
        kind = entry.get("kind")
        if kind == "tile":
            tiles_w = max(1, int(entry.get("tiles_w", 1)))
            tiles_h = max(1, int(entry.get("tiles_h", 1)))
            return MapItem(
                str(entry["asset_id"]),
                col,
                row,
                source_x=int(entry.get("sx", 0)),
                source_y=int(entry.get("sy", 0)),
                source_w=int(entry.get("sw", 1)),
                source_h=int(entry.get("sh", 1)),
                dest_w=max(1, int(round(tile_size * tiles_w * dest_scale))),
                dest_h=max(1, int(round(tile_size * tiles_h * dest_scale))),
                terrain_type=terrain_label,
                is_auto_tiled=False,
            )
        if kind == "path":
            autotile = None
            if self.autotile_engine:
                autotile = self.autotile_engine.rpg_autotiles.get(str(entry.get("autotile_id", "")))
            if autotile is None:
                return None
            source_x, source_y, source_w, source_h = autotile.get_tile_slice_for_mask(0, col, row)
            return MapItem(
                autotile.id,
                col,
                row,
                source_x=source_x,
                source_y=source_y,
                source_w=source_w,
                source_h=source_h,
                dest_w=tile_size,
                dest_h=tile_size,
                terrain_type=terrain_label or str(getattr(autotile, "terrain_type", "")),
                is_auto_tiled=True,
            )
        return None

    def _build_object_items(self, obj: TerrainObject, tile_size: int) -> None:
        entry = obj.entry or {}
        kind = entry.get("kind")
        category = obj.category
        layer_changes = self._pending["objects"]
        label = CATEGORY_TITLES.get(category, category.title())

        if kind == "tile":
            item = self._item_from_entry(entry, obj.col, obj.row, tile_size, label)
            if item is not None:
                layer_changes[(obj.col, obj.row)] = item
            return

        if kind == "path":
            item = self._item_from_entry(entry, obj.col, obj.row, tile_size, label)
            if item is not None:
                layer_changes[(obj.col, obj.row)] = item
            return

        if kind == "stamp":
            stamp = self._get_stamp(str(entry.get("stamp_id", "")))
            if stamp is None:
                return
            anchor_x, anchor_y = getattr(stamp, "anchor", (0, 0))
            for layer_data in getattr(stamp, "layers", []) or []:
                if getattr(layer_data, "layer_type", "tile") not in ("tile", "object"):
                    continue
                for (rel_col, rel_row), item in getattr(layer_data, "items", {}).items():
                    target_col = obj.col + int(rel_col) - int(anchor_x)
                    target_row = obj.row + int(rel_row) - int(anchor_y)
                    if not (
                        0 <= target_col < self.project.map_width
                        and 0 <= target_row < self.project.map_height
                    ):
                        continue
                    cloned = item.clone()
                    cloned.col = target_col
                    cloned.row = target_row
                    if not cloned.terrain_type:
                        cloned.terrain_type = label
                    layer_changes[(target_col, target_row)] = cloned

    def _get_stamp(self, stamp_id: str) -> Optional[Any]:
        if not stamp_id or self.stamp_manager is None:
            return None
        getter = getattr(self.stamp_manager, "get_stamp", None)
        if callable(getter):
            return getter(stamp_id)
        stamps = getattr(self.stamp_manager, "stamps", None)
        if isinstance(stamps, dict):
            return stamps.get(stamp_id)
        return None

    # ------------------------------------------------------------------
    # Layer routing / command lifecycle
    # ------------------------------------------------------------------
    def _resolve_group_layers(self, create_missing: bool) -> Dict[str, str]:
        active_map = self.project.get_active_map()
        resolved: Dict[str, str] = {}
        routing = self.config.layer_routing or {}
        for group in ("ground", "water", "objects"):
            target = str(routing.get(group, "") or "")
            if target == "__new__":
                layer = self._created_layers.get(group)
                if layer is None:
                    if not create_missing:
                        continue
                    if self._previous_active_layer_id is None:
                        self._previous_active_layer_id = active_map.active_layer_id
                    layer_id = f"terrain_{group}_{self.config.seed}"
                    existing = self.project.get_layer(layer_id)
                    if existing is not None:
                        layer = existing
                    else:
                        layer = Layer(name=self.layer_names.get(group, group.title()), layer_id=layer_id)
                        if layer.id not in self._created_layer_ids:
                            self._created_layer_ids.append(layer.id)
                    self._created_layers[group] = layer
                if create_missing and self.project.get_layer(layer.id) is None:
                    if self._previous_active_layer_id is None:
                        self._previous_active_layer_id = active_map.active_layer_id
                    active_map.layers.append(layer)
                    active_map.is_modified = True
                resolved[group] = layer.id
            elif target and self.project.get_layer(target) is not None:
                resolved[group] = target
            else:
                if target and target != "__new__":
                    resolved[group] = target if self.project.get_layer(target) is not None else self.layer_id
                else:
                    resolved[group] = self.layer_id
        return resolved

    def _commit_changes(self) -> None:
        active_map = self.project.get_active_map()
        resolved = self._resolve_group_layers(create_missing=True)
        grouped: Dict[str, Dict[Tuple[int, int], MapItem]] = {}
        for group, items in self._pending.items():
            target_layer_id = resolved.get(group, self.layer_id)
            layer_bucket = grouped.setdefault(target_layer_id, {})
            layer_bucket.update(items)

        self._layer_changes = {}
        for target_layer_id, items in grouped.items():
            layer = self.project.get_layer(target_layer_id)
            if layer is None:
                continue
            changes: Dict[Tuple[int, int], Tuple[Optional[MapItem], Optional[MapItem]]] = {}
            for coord, after in items.items():
                col, row = coord
                before = layer.get_tile(col, row)
                changes[coord] = (before.clone() if before else None, after)
            self._layer_changes[target_layer_id] = changes
            TileBatchCommand(self.project, target_layer_id, changes).execute()
            if self.autotile_engine is not None:
                autotile_changes = self.autotile_engine.recalculate_layer(self.project, layer)
                for coord, (before, after) in autotile_changes.items():
                    if coord in changes:
                        original_before, _ = changes[coord]
                        changes[coord] = (original_before, after)
                    else:
                        changes[coord] = (before, after)
        if self._previous_active_layer_id is not None:
            active_map.active_layer_id = self._previous_active_layer_id

    def execute(self) -> None:
        if self.project.get_active_map() is None:
            return
        self._commit_changes()
        self.project.is_modified = True

    def undo(self) -> None:
        for layer_id, changes in self._layer_changes.items():
            TileBatchCommand(self.project, layer_id, changes).undo()
        active_map = self.project.get_active_map()
        for layer_id in self._created_layer_ids:
            if self.project.get_layer(layer_id) is not None:
                active_map.remove_layer(layer_id)
        self._layer_changes = {}
        self.project.is_modified = True

    @property
    def layer_ids(self) -> List[str]:
        return list(self._layer_changes.keys())

    @property
    def created_layer_ids(self) -> List[str]:
        return list(self._created_layer_ids)
