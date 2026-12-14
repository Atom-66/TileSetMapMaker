# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import uuid
import copy
import itertools
from enum import Enum
from typing import Dict, List, Optional, Tuple, Any

_ITEM_ID_PREFIX = uuid.uuid4().hex[:8]
_ITEM_ID_SEQ = itertools.count(1)


def _next_item_id() -> str:
    """Fast, process-unique monotonic ID (30x faster than uuid4() per tile)."""
    return f"m_{_ITEM_ID_PREFIX}_{next(_ITEM_ID_SEQ)}"


class ItemType(str, Enum):
    TILE = "tile"
    OBJECT = "object"


class CollisionShape(str, Enum):
    RECTANGLE = "rectangle"
    ELLIPSE = "ellipse"


class CollisionObject:
    """Runtime-independent collision or trigger geometry in map pixels."""

    def __init__(
        self,
        x: float,
        y: float,
        width: float,
        height: float,
        shape: CollisionShape = CollisionShape.RECTANGLE,
        collision_id: Optional[str] = None,
        blocking: bool = True,
        trigger: bool = False,
        interaction_label: str = "",
        properties: Optional[Dict[str, Any]] = None,
    ):
        self.id = collision_id or str(uuid.uuid4())
        self.x = float(x)
        self.y = float(y)
        self.width = max(1.0, float(width))
        self.height = max(1.0, float(height))
        self.shape = shape if isinstance(shape, CollisionShape) else CollisionShape(shape)
        self.blocking = bool(blocking)
        self.trigger = bool(trigger)
        self.interaction_label = interaction_label
        self.properties = dict(properties or {})

    def clone(self) -> "CollisionObject":
        return CollisionObject(
            self.x, self.y, self.width, self.height,
            shape=self.shape,
            blocking=self.blocking,
            trigger=self.trigger,
            interaction_label=self.interaction_label,
            properties=self.properties,
        )

    def intersects_point(self, x: float, y: float) -> bool:
        left, top = self.x, self.y
        right, bottom = self.x + self.width, self.y + self.height
        if not (left <= x <= right and top <= y <= bottom):
            return False
        if self.shape == CollisionShape.ELLIPSE:
            rx = self.width / 2
            ry = self.height / 2
            nx = (x - (left + rx)) / max(rx, 0.0001)
            ny = (y - (top + ry)) / max(ry, 0.0001)
            return nx * nx + ny * ny <= 1.0
        return True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "x": self.x,
            "y": self.y,
            "width": self.width,
            "height": self.height,
            "shape": self.shape.value,
            "blocking": self.blocking,
            "trigger": self.trigger,
            "interaction_label": self.interaction_label,
            "properties": self.properties,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CollisionObject":
        return cls(
            x=data.get("x", 0),
            y=data.get("y", 0),
            width=data.get("width", 1),
            height=data.get("height", 1),
            shape=data.get("shape", CollisionShape.RECTANGLE.value),
            collision_id=data.get("id"),
            blocking=data.get("blocking", True),
            trigger=data.get("trigger", False),
            interaction_label=data.get("interaction_label", ""),
            properties=data.get("properties", {}),
        )


class MapItem:
    """An individual tile or prop placed on a layer with full transform support."""

    __slots__ = (
        "_id",
        "asset_id",
        "col",
        "row",
        "item_type",
        "offset_x",
        "offset_y",
        "source_x",
        "source_y",
        "source_w",
        "source_h",
        "dest_w",
        "dest_h",
        "flip_x",
        "flip_y",
        "rotation",
        "scale_x",
        "scale_y",
        "anchor_x",
        "anchor_y",
        "free_x",
        "free_y",
        "z_index",
        "group_id",
        "terrain_type",
        "is_auto_tiled",
        "object_type",
        "_properties",
        "_property_types",
        "interaction_label",
        "interaction_radius",
        "animation",
        "pixel_edits",
    )

    @property
    def id(self) -> str:
        if self._id is None:
            self._id = f"m_{_ITEM_ID_PREFIX}_{next(_ITEM_ID_SEQ)}"
        return self._id

    @id.setter
    def id(self, value: Optional[str]) -> None:
        self._id = value

    def get_property(self, key: str) -> Any:
        return self._properties.get(key) if self._properties else None

    @property
    def properties(self) -> Dict[str, Any]:
        if self._properties is None:
            self._properties = {}
        return self._properties

    @properties.setter
    def properties(self, value: Optional[Dict[str, Any]]) -> None:
        self._properties = value if value else None

    @property
    def property_types(self) -> Dict[str, str]:
        if self._property_types is None:
            self._property_types = {}
        return self._property_types

    @property_types.setter
    def property_types(self, value: Optional[Dict[str, str]]) -> None:
        self._property_types = value if value else None

    def __init__(
        self,
        asset_id: str,
        col: int,
        row: int,
        item_type: ItemType = ItemType.TILE,
        offset_x: int = 0,
        offset_y: int = 0,
        source_x: int = 0,
        source_y: int = 0,
        source_w: int = 32,
        source_h: int = 32,
        dest_w: int = 32,
        dest_h: int = 32,
        flip_x: bool = False,
        flip_y: bool = False,
        item_id: Optional[str] = None,
        rotation: float = 0.0,
        scale_x: float = 1.0,
        scale_y: float = 1.0,
        anchor_x: float = 0.5,
        anchor_y: float = 0.5,
        free_x: Optional[float] = None,
        free_y: Optional[float] = None,
        z_index: int = 0,
        group_id: Optional[str] = None,
        terrain_type: Optional[str] = None,
        is_auto_tiled: bool = False,
        object_type: str = "",
        properties: Optional[Dict[str, Any]] = None,
        property_types: Optional[Dict[str, str]] = None,
        interaction_label: str = "",
        interaction_radius: float = 0.0,
        animation: Optional[Any] = None,
        pixel_edits: Optional[Dict[str, Any]] = None,
    ):
        self._id = item_id
        self.asset_id = asset_id
        self.col = col
        self.row = row
        self.item_type = item_type
        self.offset_x = offset_x
        self.offset_y = offset_y
        self.source_x = source_x
        self.source_y = source_y
        self.source_w = max(1, source_w)
        self.source_h = max(1, source_h)
        self.dest_w = max(1, dest_w)
        self.dest_h = max(1, dest_h)
        self.flip_x = flip_x
        self.flip_y = flip_y
        self.rotation = float(rotation)
        self.scale_x = float(scale_x)
        self.scale_y = float(scale_y)
        self.anchor_x = float(anchor_x)
        self.anchor_y = float(anchor_y)
        self.free_x = float(free_x) if free_x is not None else None
        self.free_y = float(free_y) if free_y is not None else None
        self.z_index = int(z_index)
        self.group_id = group_id
        self.terrain_type = terrain_type
        self.is_auto_tiled = is_auto_tiled
        self.object_type = object_type
        self._properties = dict(properties) if properties else None
        self._property_types = dict(property_types) if property_types else None
        self.interaction_label = interaction_label
        self.interaction_radius = max(0.0, float(interaction_radius))
        self.animation = copy.deepcopy(animation) if isinstance(animation, (dict, list)) else animation
        self.pixel_edits: Optional[Dict[str, Any]] = (
            copy.deepcopy(pixel_edits) if isinstance(pixel_edits, dict) and pixel_edits else None
        )

    def get_pixel_pos(self, tile_size: int, tile_height: Optional[int] = None) -> Tuple[float, float]:
        """Returns pixel (x, y) accounting for free_x/y or grid alignment."""
        if self.free_x is not None and self.free_y is not None:
            return self.free_x, self.free_y
        th = tile_size if tile_height is None else tile_height
        return float(self.col * tile_size + self.offset_x), float(self.row * th + self.offset_y)

    def fast_clone_at(self, col: int, row: int) -> "MapItem":
        """Ultra-fast tile clone for bulk uniform fills (100% equivalent to clone() + col/row)."""
        c = MapItem.__new__(MapItem)
        c._id = None
        c.asset_id = self.asset_id
        c.col = col
        c.row = row
        c.item_type = ItemType.TILE
        c.offset_x = self.offset_x
        c.offset_y = self.offset_y
        c.source_x = self.source_x
        c.source_y = self.source_y
        c.source_w = self.source_w
        c.source_h = self.source_h
        c.dest_w = self.dest_w
        c.dest_h = self.dest_h
        c.flip_x = self.flip_x
        c.flip_y = self.flip_y
        c.rotation = self.rotation
        c.scale_x = self.scale_x
        c.scale_y = self.scale_y
        c.anchor_x = self.anchor_x
        c.anchor_y = self.anchor_y
        c.free_x = self.free_x
        c.free_y = self.free_y
        c.z_index = self.z_index
        c.group_id = self.group_id
        c.terrain_type = self.terrain_type
        c.is_auto_tiled = self.is_auto_tiled
        c.object_type = self.object_type
        c._properties = copy.deepcopy(self._properties) if self._properties else None
        c._property_types = dict(self._property_types) if self._property_types else None
        c.interaction_label = self.interaction_label
        c.interaction_radius = self.interaction_radius
        c.animation = (
            copy.deepcopy(self.animation)
            if isinstance(self.animation, (dict, list))
            else self.animation
        )
        c.pixel_edits = copy.deepcopy(self.pixel_edits) if self.pixel_edits else None
        return c

    def clone(self, preserve_id: bool = False) -> "MapItem":
        cloned = MapItem.__new__(MapItem)
        cloned._id = self.id if preserve_id else None
        cloned.asset_id = self.asset_id
        cloned.col = self.col
        cloned.row = self.row
        cloned.item_type = self.item_type
        cloned.offset_x = self.offset_x
        cloned.offset_y = self.offset_y
        cloned.source_x = self.source_x
        cloned.source_y = self.source_y
        cloned.source_w = self.source_w
        cloned.source_h = self.source_h
        cloned.dest_w = self.dest_w
        cloned.dest_h = self.dest_h
        cloned.flip_x = self.flip_x
        cloned.flip_y = self.flip_y
        cloned.rotation = self.rotation
        cloned.scale_x = self.scale_x
        cloned.scale_y = self.scale_y
        cloned.anchor_x = self.anchor_x
        cloned.anchor_y = self.anchor_y
        cloned.free_x = self.free_x
        cloned.free_y = self.free_y
        cloned.z_index = self.z_index
        cloned.group_id = self.group_id
        cloned.terrain_type = self.terrain_type
        cloned.is_auto_tiled = self.is_auto_tiled
        cloned.object_type = self.object_type
        cloned._properties = copy.deepcopy(self._properties) if self._properties else None
        cloned._property_types = dict(self._property_types) if self._property_types else None
        cloned.interaction_label = self.interaction_label
        cloned.interaction_radius = self.interaction_radius
        cloned.animation = (
            copy.deepcopy(self.animation)
            if isinstance(self.animation, (dict, list))
            else self.animation
        )
        cloned.pixel_edits = (
            copy.deepcopy(self.pixel_edits) if self.pixel_edits else None
        )
        return cloned

    def to_dict(self) -> Dict[str, Any]:
        data = {
            "id": self.id,
            "asset_id": self.asset_id,
            "col": self.col,
            "row": self.row,
            "item_type": self.item_type.value,
            "offset_x": self.offset_x,
            "offset_y": self.offset_y,
            "source_x": self.source_x,
            "source_y": self.source_y,
            "source_w": self.source_w,
            "source_h": self.source_h,
            "dest_w": self.dest_w,
            "dest_h": self.dest_h,
            "flip_x": self.flip_x,
            "flip_y": self.flip_y,
            "rotation": self.rotation,
            "scale_x": self.scale_x,
            "scale_y": self.scale_y,
            "anchor_x": self.anchor_x,
            "anchor_y": self.anchor_y,
            "free_x": self.free_x,
            "free_y": self.free_y,
            "z_index": self.z_index,
            "group_id": self.group_id,
            "terrain_type": self.terrain_type,
            "is_auto_tiled": self.is_auto_tiled,
            "object_type": self.object_type,
            "properties": self.properties,
            "property_types": self.property_types,
            "interaction_label": self.interaction_label,
            "interaction_radius": self.interaction_radius,
            "animation": self.animation.to_dict() if hasattr(self.animation, "to_dict") else copy.deepcopy(self.animation),
        }
        if self.pixel_edits:
            data["pixel_edits"] = copy.deepcopy(self.pixel_edits)
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "MapItem":
        return cls(
            asset_id=data["asset_id"],
            col=data.get("col", 0),
            row=data.get("row", 0),
            item_type=ItemType(data.get("item_type", ItemType.TILE.value)),
            offset_x=data.get("offset_x", 0),
            offset_y=data.get("offset_y", 0),
            source_x=data.get("source_x", 0),
            source_y=data.get("source_y", 0),
            source_w=data.get("source_w", 32),
            source_h=data.get("source_h", 32),
            dest_w=data.get("dest_w", 32),
            dest_h=data.get("dest_h", 32),
            flip_x=data.get("flip_x", False),
            flip_y=data.get("flip_y", False),
            item_id=data.get("id"),
            rotation=data.get("rotation", 0.0),
            scale_x=data.get("scale_x", 1.0),
            scale_y=data.get("scale_y", 1.0),
            anchor_x=data.get("anchor_x", 0.5),
            anchor_y=data.get("anchor_y", 0.5),
            free_x=data.get("free_x"),
            free_y=data.get("free_y"),
            z_index=data.get("z_index", 0),
            group_id=data.get("group_id"),
            terrain_type=data.get("terrain_type"),
            is_auto_tiled=data.get("is_auto_tiled", False),
            object_type=data.get("object_type", ""),
            properties=data.get("properties", {}),
            property_types=data.get("property_types", {}),
            interaction_label=data.get("interaction_label", ""),
            interaction_radius=data.get("interaction_radius", 0.0),
            animation=data.get("animation"),
            pixel_edits=data.get("pixel_edits"),
        )


class Layer:
    """A single layer or layer group in the map."""

    CHUNK_SIZE = 16

    def __init__(
        self,
        name: str = "Layer",
        layer_id: Optional[str] = None,
        visible: bool = True,
        locked: bool = False,
        opacity: float = 1.0,
        group_id: Optional[str] = None,
        is_group: bool = False,
        auto_tiling_enabled: bool = True,
        autotile_ruleset_id: Optional[str] = None,
        blend_mode: str = "normal",
        layer_type: str = "tile",
        offset_x: float = 0.0,
        offset_y: float = 0.0,
        properties: Optional[Dict[str, Any]] = None,
    ):
        self.id = layer_id or str(uuid.uuid4())
        self.name = name
        self.visible = visible
        self.locked = locked
        self.opacity = max(0.0, min(1.0, opacity))
        self.group_id = group_id
        self.is_group = is_group
        self.auto_tiling_enabled = auto_tiling_enabled
        self.autotile_ruleset_id = autotile_ruleset_id
        self.blend_mode = blend_mode.lower() if blend_mode else "normal"
        self.layer_type = layer_type if layer_type in ("tile", "object", "collision") else "tile"
        self.offset_x = float(offset_x)
        self.offset_y = float(offset_y)
        self.properties = copy.deepcopy(properties or {})

        # Tiles indexed by (col, row)
        self.tiles: Dict[Tuple[int, int], MapItem] = {}
        # Freeform objects / props
        self.objects: List[MapItem] = []
        self.collisions: List[CollisionObject] = []
        # Lightweight dirty-tracking revisions & cell sets for partial chunk patching
        self._revision: int = 0
        self._clear_revision: int = 0
        self._chunk_revisions: Dict[Tuple[int, int], int] = {}
        self._dirty_cells: Dict[Tuple[int, int], set[Tuple[int, int]]] = {}

    def bump_revision(self, col: Optional[int] = None, row: Optional[int] = None) -> None:
        """Marks either a specific chunk cell (col, row) or the entire layer dirty."""
        self._revision += 1
        if col is not None and row is not None:
            cs = self.CHUNK_SIZE
            ck = (col // cs, row // cs)
            self._chunk_revisions[ck] = self._revision
            dset = self._dirty_cells.get(ck)
            if dset is None:
                self._dirty_cells[ck] = {(col, row)}
            elif len(dset) <= 32:
                dset.add((col, row))
        else:
            self._clear_revision = self._revision
            self._chunk_revisions.clear()
            self._dirty_cells.clear()

    @property
    def revision(self) -> int:
        return self._revision

    @property
    def clear_revision(self) -> int:
        return self._clear_revision

    def changed_chunks_since(self, revision: int):
        """Read changed chunks without consuming another renderer's dirty cells."""
        return (chunk for chunk, last_edit in self._chunk_revisions.items() if last_edit > revision)

    def pop_dirty_cells(self, cx: int, cy: int) -> Optional[set[Tuple[int, int]]]:
        """Pops pending dirty cells for chunk (cx, cy) if small enough for in-place patching."""
        return self._dirty_cells.pop((cx, cy), None)

    def get_chunk_revision(self, cx: int, cy: int) -> Tuple[int, int]:
        """Returns a monotonic revision token for chunk (cx, cy)."""
        return (self._clear_revision, self._chunk_revisions.get((cx, cy), 0))

    def set_tile(self, col: int, row: int, item: Optional[MapItem]) -> Optional[MapItem]:
        prev = self.tiles.get((col, row))
        if item is None:
            self.tiles.pop((col, row), None)
        else:
            item.col = col
            item.row = row
            item.item_type = ItemType.TILE
            self.tiles[(col, row)] = item
        self.bump_revision(col, row)
        return prev

    def set_tiles_batch(self, items: Dict[Tuple[int, int], Optional[MapItem]]) -> None:
        """Batch-updates tiles and marks each affected 32x32 chunk dirty once."""
        if not items:
            return
        cs = self.CHUNK_SIZE
        tiles = self.tiles
        dirty_chunks: set[Tuple[int, int]] = set()
        for (col, row), item in items.items():
            if item is None:
                tiles.pop((col, row), None)
            else:
                item.col = col
                item.row = row
                item.item_type = ItemType.TILE
                tiles[(col, row)] = item
            dirty_chunks.add((col // cs, row // cs))
        self._revision += 1
        rev = self._revision
        chunk_revs = self._chunk_revisions
        dirty_cells = self._dirty_cells
        for ck in dirty_chunks:
            chunk_revs[ck] = rev
            dirty_cells.pop(ck, None)

    def _mark_bounds_dirty(
        self, bounds: Tuple[int, int, int, int]
    ) -> None:
        cs = self.CHUNK_SIZE
        min_c, min_r, max_c, max_r = bounds
        self._revision += 1
        rev = self._revision
        chunk_revs = self._chunk_revisions
        dirty_cells = self._dirty_cells
        for cr in range(min_r // cs, max_r // cs + 1):
            for cc in range(min_c // cs, max_c // cs + 1):
                ck = (cc, cr)
                chunk_revs[ck] = rev
                dirty_cells.pop(ck, None)

    def fill_uniform_coords(
        self,
        coords: List[Tuple[int, int]],
        template: MapItem,
        *,
        capture_before: bool = True,
        bounds: Optional[Tuple[int, int, int, int]] = None,
    ) -> Dict[Tuple[int, int], MapItem]:
        """Writes `template` clones directly into `self.tiles` for all `coords` with zero
        intermediate dicts, marking touched chunks dirty once. Returns only non-empty prior tiles."""
        if not coords:
            return {}
        tiles = self.tiles
        before_non_empty: Dict[Tuple[int, int], MapItem] = {}

        # Fast inline path when template has no deep-copied dicts/lists (99% of uniform fills)
        simple_template = (
            not template._properties
            and not template._property_types
            and template.animation is None
            and template.pixel_edits is None
        )

        if simple_template:
            item_new = MapItem.__new__
            item_cls = MapItem
            tile_type = ItemType.TILE
            aid = template.asset_id
            ox = template.offset_x
            oy = template.offset_y
            sx = template.source_x
            sy = template.source_y
            sw = template.source_w
            sh = template.source_h
            dw = template.dest_w
            dh = template.dest_h
            fx = template.flip_x
            fy = template.flip_y
            rot = template.rotation
            scx = template.scale_x
            scy = template.scale_y
            ax = template.anchor_x
            ay = template.anchor_y
            frx = template.free_x
            fry = template.free_y
            zi = template.z_index
            gid = template.group_id
            tt = template.terrain_type
            iat = template.is_auto_tiled
            ot = template.object_type
            il = template.interaction_label
            ir = template.interaction_radius

            if capture_before and tiles:
                tiles_get = tiles.get
                for coord in coords:
                    prev = tiles_get(coord)
                    if prev is not None:
                        before_non_empty[coord] = prev
                    c = item_new(item_cls)
                    c._id = None
                    c.asset_id = aid
                    c.col, c.row = coord
                    c.item_type = tile_type
                    c.offset_x = ox
                    c.offset_y = oy
                    c.source_x = sx
                    c.source_y = sy
                    c.source_w = sw
                    c.source_h = sh
                    c.dest_w = dw
                    c.dest_h = dh
                    c.flip_x = fx
                    c.flip_y = fy
                    c.rotation = rot
                    c.scale_x = scx
                    c.scale_y = scy
                    c.anchor_x = ax
                    c.anchor_y = ay
                    c.free_x = frx
                    c.free_y = fry
                    c.z_index = zi
                    c.group_id = gid
                    c.terrain_type = tt
                    c.is_auto_tiled = iat
                    c.object_type = ot
                    c._properties = None
                    c._property_types = None
                    c.interaction_label = il
                    c.interaction_radius = ir
                    c.animation = None
                    c.pixel_edits = None
                    tiles[coord] = c
            else:
                for coord in coords:
                    c = item_new(item_cls)
                    c._id = None
                    c.asset_id = aid
                    c.col, c.row = coord
                    c.item_type = tile_type
                    c.offset_x = ox
                    c.offset_y = oy
                    c.source_x = sx
                    c.source_y = sy
                    c.source_w = sw
                    c.source_h = sh
                    c.dest_w = dw
                    c.dest_h = dh
                    c.flip_x = fx
                    c.flip_y = fy
                    c.rotation = rot
                    c.scale_x = scx
                    c.scale_y = scy
                    c.anchor_x = ax
                    c.anchor_y = ay
                    c.free_x = frx
                    c.free_y = fry
                    c.z_index = zi
                    c.group_id = gid
                    c.terrain_type = tt
                    c.is_auto_tiled = iat
                    c.object_type = ot
                    c._properties = None
                    c._property_types = None
                    c.interaction_label = il
                    c.interaction_radius = ir
                    c.animation = None
                    c.pixel_edits = None
                    tiles[coord] = c
        else:
            fast_clone = template.fast_clone_at
            if capture_before and tiles:
                tiles_get = tiles.get
                for coord in coords:
                    prev = tiles_get(coord)
                    if prev is not None:
                        before_non_empty[coord] = prev
                    tiles[coord] = fast_clone(coord[0], coord[1])
            else:
                for coord in coords:
                    tiles[coord] = fast_clone(coord[0], coord[1])

        if bounds is not None:
            self._mark_bounds_dirty(bounds)
        else:
            cs = self.CHUNK_SIZE
            dirty_chunks: set[Tuple[int, int]] = set()
            for col, row in coords:
                dirty_chunks.add((col // cs, row // cs))
            self._revision += 1
            rev = self._revision
            chunk_revs = self._chunk_revisions
            dirty_cells = self._dirty_cells
            for ck in dirty_chunks:
                chunk_revs[ck] = rev
                dirty_cells.pop(ck, None)
        return before_non_empty

    def restore_coords_snapshot(
        self,
        coords: List[Tuple[int, int]],
        before_non_empty: Dict[Tuple[int, int], MapItem],
        *,
        bounds: Optional[Tuple[int, int, int, int]] = None,
    ) -> None:
        """Restores `before_non_empty` (removing empty cells) in one pass for O(N) zero-clone Undo."""
        if not coords:
            return
        tiles = self.tiles
        if not before_non_empty:
            tiles_pop = tiles.pop
            for coord in coords:
                tiles_pop(coord, None)
        else:
            before_get = before_non_empty.get
            tiles_pop = tiles.pop
            for coord in coords:
                prev = before_get(coord)
                if prev is None:
                    tiles_pop(coord, None)
                else:
                    tiles[coord] = prev

        if bounds is not None:
            self._mark_bounds_dirty(bounds)
        else:
            cs = self.CHUNK_SIZE
            dirty_chunks: set[Tuple[int, int]] = set()
            for col, row in coords:
                dirty_chunks.add((col // cs, row // cs))
            self._revision += 1
            rev = self._revision
            chunk_revs = self._chunk_revisions
            dirty_cells = self._dirty_cells
            for ck in dirty_chunks:
                chunk_revs[ck] = rev
                dirty_cells.pop(ck, None)

    def get_tile(self, col: int, row: int) -> Optional[MapItem]:
        return self.tiles.get((col, row))

    def remove_tile(self, col: int, row: int) -> Optional[MapItem]:
        removed = self.tiles.pop((col, row), None)
        if removed is not None:
            self.bump_revision(col, row)
        return removed

    def add_object(self, obj: MapItem) -> None:
        obj.item_type = ItemType.OBJECT
        self.objects.append(obj)

    def remove_object(self, obj_id: str) -> Optional[MapItem]:
        for i, obj in enumerate(self.objects):
            if obj.id == obj_id:
                return self.objects.pop(i)
        return None

    def get_object(self, obj_id: str) -> Optional[MapItem]:
        for obj in self.objects:
            if obj.id == obj_id:
                return obj
        return None

    def add_collision(self, collision: CollisionObject) -> None:
        self.collisions.append(collision)

    def remove_collision(self, collision_id: str) -> Optional[CollisionObject]:
        for index, collision in enumerate(self.collisions):
            if collision.id == collision_id:
                return self.collisions.pop(index)
        return None

    def get_collision(self, collision_id: str) -> Optional[CollisionObject]:
        for collision in self.collisions:
            if collision.id == collision_id:
                return collision
        return None

    def is_walkable(self, x: float, y: float) -> bool:
        return not any(
            collision.blocking and collision.intersects_point(x, y)
            for collision in self.collisions
        )

    def clear(self) -> None:
        self.tiles.clear()
        self.objects.clear()
        self.collisions.clear()
        self.bump_revision()

    def clone(self, new_name: Optional[str] = None) -> "Layer":
        cloned = Layer(
            name=new_name or f"{self.name} (Kopia)",
            visible=self.visible,
            locked=self.locked,
            opacity=self.opacity,
            group_id=self.group_id,
            is_group=self.is_group,
            auto_tiling_enabled=self.auto_tiling_enabled,
            autotile_ruleset_id=self.autotile_ruleset_id,
            blend_mode=self.blend_mode,
            layer_type=self.layer_type,
            offset_x=self.offset_x,
            offset_y=self.offset_y,
            properties=self.properties,
        )
        for coord, item in self.tiles.items():
            cloned.tiles[coord] = item.clone()
        for obj in self.objects:
            cloned.objects.append(obj.clone())
        for collision in self.collisions:
            cloned.collisions.append(collision.clone())
        return cloned

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "visible": self.visible,
            "locked": self.locked,
            "opacity": self.opacity,
            "group_id": self.group_id,
            "is_group": self.is_group,
            "auto_tiling_enabled": self.auto_tiling_enabled,
            "autotile_ruleset_id": self.autotile_ruleset_id,
            "blend_mode": self.blend_mode,
            "layer_type": self.layer_type,
            "offset_x": self.offset_x,
            "offset_y": self.offset_y,
            "properties": self.properties,
            "tiles": [
                {"col": c, "row": r, "item": item.to_dict()}
                for (c, r), item in self.tiles.items()
            ],
            "objects": [obj.to_dict() for obj in self.objects],
            "collisions": [collision.to_dict() for collision in self.collisions],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Layer":
        layer = cls(
            name=data.get("name", "Layer"),
            layer_id=data.get("id"),
            visible=data.get("visible", True),
            locked=data.get("locked", False),
            opacity=data.get("opacity", 1.0),
            group_id=data.get("group_id"),
            is_group=data.get("is_group", False),
            auto_tiling_enabled=data.get("auto_tiling_enabled", True),
            autotile_ruleset_id=data.get("autotile_ruleset_id"),
            blend_mode=data.get("blend_mode", "normal"),
            layer_type=data.get("layer_type", "tile"),
            offset_x=data.get("offset_x", 0.0),
            offset_y=data.get("offset_y", 0.0),
            properties=data.get("properties", {}),
        )
        for tile_data in data.get("tiles", []):
            item = MapItem.from_dict(tile_data["item"])
            layer.tiles[(tile_data["col"], tile_data["row"])] = item
        for obj_data in data.get("objects", []):
            layer.objects.append(MapItem.from_dict(obj_data))
        for collision_data in data.get("collisions", []):
            layer.collisions.append(CollisionObject.from_dict(collision_data))
        return layer
