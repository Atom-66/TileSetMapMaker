# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import uuid
from typing import List, Optional, Dict, Any
from .layer import Layer


class MapModel:
    """
    Represents an individual 2D tilemap with layers, dimensions, and settings.
    Multiple MapModels can belong to a single Project.
    """

    def __init__(
        self,
        name: str = "Nowa Mapa",
        map_width: int = 30,
        map_height: int = 20,
        tile_size: int = 32,
        background_color: str = "#22242a",
        is_bg_transparent: bool = False,
        map_id: Optional[str] = None,
        tile_width: Optional[int] = None,
        tile_height: Optional[int] = None,
    ):
        self.id = map_id or str(uuid.uuid4())
        self.name = name
        self.map_width = max(1, map_width)
        self.map_height = max(1, map_height)
        base_ts = max(4, int(tile_size))
        self.tile_width = max(4, int(tile_width)) if tile_width is not None else base_ts
        self.tile_height = max(4, int(tile_height)) if tile_height is not None else base_ts
        self.background_color = background_color
        self.is_bg_transparent = is_bg_transparent
        self.is_modified = False

        self.layers: List[Layer] = []
        self.active_layer_id: Optional[str] = None
        self.isolated_layer_id: Optional[str] = None
        self.properties: Dict[str, Any] = {}

        self.ensure_default_layers()
        # Creating the implicit default layer is not a user edit: a fresh map
        # (and a map built by from_dict/clone) starts clean for dirty indicators.
        self.is_modified = False

    @property
    def tile_size(self) -> int:
        return self.tile_width

    @tile_size.setter
    def tile_size(self, value: int) -> None:
        v = max(4, int(value))
        self.tile_width = v
        self.tile_height = v

    def ensure_default_layers(self) -> None:
        if not self.layers:
            ground = self.add_layer("Warstwa 1")
            self.active_layer_id = ground.id

    def add_layer(
        self,
        name: str = "Warstwa",
        at_index: Optional[int] = None,
        group_id: Optional[str] = None,
        is_group: bool = False,
        layer_type: str = "tile",
    ) -> Layer:
        layer = Layer(
            name=name,
            group_id=group_id,
            is_group=is_group,
            layer_type=layer_type,
        )
        if at_index is not None and 0 <= at_index <= len(self.layers):
            self.layers.insert(at_index, layer)
        else:
            self.layers.append(layer)
        if not is_group:
            self.active_layer_id = layer.id
        self.is_modified = True
        return layer

    def add_group(self, name: str = "Grupa", parent_group_id: Optional[str] = None) -> Layer:
        return self.add_layer(name=name, is_group=True, group_id=parent_group_id)

    def remove_layer(self, layer_id: str) -> bool:
        if len(self.layers) <= 1:
            return False
        idx = self.get_layer_index(layer_id)
        if idx is None:
            return False

        target = self.layers[idx]
        if target.is_group:
            from .layer_group import collect_group_subtree

            removed_ids = {layer.id for layer in collect_group_subtree(self, layer_id)}
            removed_ids.add(target.id)
        else:
            removed_ids = {target.id}

        self.layers = [layer for layer in self.layers if layer.id not in removed_ids]

        if not self.layers:
            self.ensure_default_layers()

        if self.isolated_layer_id in removed_ids:
            self.isolated_layer_id = None

        if self.active_layer_id in removed_ids:
            non_groups = [l for l in self.layers if not l.is_group]
            self.active_layer_id = non_groups[0].id if non_groups else self.layers[0].id

        self.is_modified = True
        return True

    def duplicate_layer(self, layer_id: str) -> Optional[Layer]:
        idx = self.get_layer_index(layer_id)
        if idx is not None:
            source = self.layers[idx]
            if source.is_group:
                clones = self.duplicate_group(layer_id)
                if not clones:
                    return None
                active = next((layer for layer in clones if not layer.is_group), None)
                return active or clones[0]
            clone = source.clone(f"{source.name} (Copy)")
            self.layers.insert(idx + 1, clone)
            if not clone.is_group:
                self.active_layer_id = clone.id
            self.is_modified = True
            return clone
        return None

    def duplicate_group(
        self, group_id: str, suffix: str = " (Copy)"
    ) -> Optional[List[Layer]]:
        """Deep-clones a layer group with every descendant, assigning fresh unique IDs."""
        from .layer_group import clone_group_subtree

        root_index = self.get_layer_index(group_id)
        if root_index is None:
            return None
        root = self.layers[root_index]
        if not root.is_group:
            return None
        clones = clone_group_subtree(self, group_id, rename_root_suffix=suffix)
        if not clones:
            return None
        insert_at = root_index + 1
        for offset, layer in enumerate(clones):
            self.layers.insert(insert_at + offset, layer)
        active = next((layer for layer in clones if not layer.is_group), None)
        if active is not None:
            self.active_layer_id = active.id
        self.is_modified = True
        return clones

    def move_layer(self, from_index: int, to_index: int) -> bool:
        if 0 <= from_index < len(self.layers) and 0 <= to_index < len(self.layers):
            layer = self.layers.pop(from_index)
            self.layers.insert(to_index, layer)
            self.is_modified = True
            return True
        return False

    def get_layer(self, layer_id: Optional[str]) -> Optional[Layer]:
        if not layer_id:
            return None
        for layer in self.layers:
            if layer.id == layer_id:
                return layer
        return None

    def get_layer_index(self, layer_id: str) -> Optional[int]:
        for i, layer in enumerate(self.layers):
            if layer.id == layer_id:
                return i
        return None

    def get_active_layer(self) -> Optional[Layer]:
        layer = self.get_layer(self.active_layer_id)
        if (not layer or layer.is_group) and self.layers:
            non_groups = [l for l in self.layers if not l.is_group]
            if non_groups:
                self.active_layer_id = non_groups[0].id
                return non_groups[0]
            self.active_layer_id = self.layers[0].id
            return self.layers[0]
        return layer

    def set_active_layer(self, layer_id: str) -> bool:
        layer = self.get_layer(layer_id)
        if layer and not layer.is_group:
            self.active_layer_id = layer_id
            return True
        return False

    def get_effective_visible(self, layer: Layer) -> bool:
        curr: Optional[Layer] = layer
        while curr:
            if not curr.visible:
                return False
            curr = self.get_layer(curr.group_id) if curr.group_id else None
        return True

    def get_effective_opacity(self, layer: Layer) -> float:
        op = layer.opacity
        curr: Optional[Layer] = self.get_layer(layer.group_id) if layer.group_id else None
        while curr:
            op *= curr.opacity
            curr = self.get_layer(curr.group_id) if curr.group_id else None
        return max(0.0, min(1.0, op))

    def get_effective_locked(self, layer: Layer) -> bool:
        curr: Optional[Layer] = layer
        while curr:
            if curr.locked:
                return True
            curr = self.get_layer(curr.group_id) if curr.group_id else None
        return False

    def get_render_order_layers(self) -> List[Layer]:
        return [l for l in self.layers if not l.is_group]

    def isolate_layer(self, layer_id: Optional[str]) -> bool:
        if layer_id is not None and not self.get_layer(layer_id):
            return False
        self.isolated_layer_id = layer_id
        self.is_modified = True
        return True

    def resize_map(self, new_width: int, new_height: int, anchor: str = "top_left") -> None:
        new_width = max(1, new_width)
        new_height = max(1, new_height)
        if new_width == self.map_width and new_height == self.map_height:
            return

        dx = 0
        dy = 0
        if anchor == "center":
            dx = (new_width - self.map_width) // 2
            dy = (new_height - self.map_height) // 2
        elif anchor == "bottom_right":
            dx = new_width - self.map_width
            dy = new_height - self.map_height

        if dx != 0 or dy != 0:
            tw = self.tile_width
            th = self.tile_height
            for layer in self.layers:
                new_tiles = {}
                for (c, r), item in layer.tiles.items():
                    nc = c + dx
                    nr = r + dy
                    if 0 <= nc < new_width and 0 <= nr < new_height:
                        item.col = nc
                        item.row = nr
                        new_tiles[(nc, nr)] = item
                layer.tiles = new_tiles
                retained_objects = []
                for obj in layer.objects:
                    obj.col += dx
                    obj.row += dy
                    if obj.free_x is not None:
                        obj.free_x += dx * tw
                    if obj.free_y is not None:
                        obj.free_y += dy * th
                    if (
                        -1 <= obj.col <= new_width
                        and -1 <= obj.row <= new_height
                    ):
                        retained_objects.append(obj)
                layer.objects = retained_objects
                layer.collisions = [
                    collision
                    for collision in layer.collisions
                    if 0 <= collision.x + dx * tw < new_width * tw
                    and 0 <= collision.y + dy * th < new_height * th
                ]
                for collision in layer.collisions:
                    collision.x += dx * tw
                    collision.y += dy * th
        else:
            tw = self.tile_width
            th = self.tile_height
            for layer in self.layers:
                layer.tiles = {
                    (c, r): item
                    for (c, r), item in layer.tiles.items()
                    if c < new_width and r < new_height
                }
                layer.objects = [
                    obj
                    for obj in layer.objects
                    if -1 <= obj.col < new_width + 1
                    and -1 <= obj.row < new_height + 1
                ]
                layer.collisions = [
                    collision
                    for collision in layer.collisions
                    if collision.x < new_width * tw
                    and collision.y < new_height * th
                ]

        for layer in self.layers:
            layer.bump_revision()
        self.map_width = new_width
        self.map_height = new_height
        self.is_modified = True

    def clone(self, new_name: Optional[str] = None) -> "MapModel":
        c = MapModel(
            name=new_name or f"{self.name} (Kopia)",
            map_width=self.map_width,
            map_height=self.map_height,
            tile_size=self.tile_size,
            tile_width=self.tile_width,
            tile_height=self.tile_height,
            background_color=self.background_color,
            is_bg_transparent=self.is_bg_transparent,
        )
        id_map = {}
        c.layers = []
        for source in self.layers:
            cloned = source.clone(source.name)
            id_map[source.id] = cloned.id
            c.layers.append(cloned)
        for layer in c.layers:
            if layer.group_id in id_map:
                layer.group_id = id_map[layer.group_id]
        c.active_layer_id = id_map.get(self.active_layer_id)
        c.properties = dict(self.properties)
        return c

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "map_width": self.map_width,
            "map_height": self.map_height,
            "tile_size": self.tile_size,
            "tile_width": self.tile_width,
            "tile_height": self.tile_height,
            "background_color": self.background_color,
            "is_bg_transparent": self.is_bg_transparent,
            "active_layer_id": self.active_layer_id,
            "isolated_layer_id": self.isolated_layer_id,
            "properties": self.properties,
            "layers": [layer.to_dict() for layer in self.layers],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "MapModel":
        ts = data.get("tile_size", 32)
        tw = data.get("tile_width", ts)
        th = data.get("tile_height", ts)
        m = cls(
            name=data.get("name", "Mapa"),
            map_width=data.get("map_width", 30),
            map_height=data.get("map_height", 20),
            tile_size=ts,
            tile_width=tw,
            tile_height=th,
            background_color=data.get("background_color", "#22242a"),
            is_bg_transparent=data.get("is_bg_transparent", False),
            map_id=data.get("id"),
        )
        m.layers = [Layer.from_dict(l_data) for l_data in data.get("layers", [])]
        m.active_layer_id = data.get("active_layer_id")
        m.isolated_layer_id = data.get("isolated_layer_id")
        m.properties = dict(data.get("properties", {}))
        if not m.get_layer(m.isolated_layer_id):
            m.isolated_layer_id = None
        if not m.layers:
            m.ensure_default_layers()
        if not m.get_active_layer() and m.layers:
            non_groups = [l for l in m.layers if not l.is_group]
            m.active_layer_id = non_groups[0].id if non_groups else m.layers[0].id
        m.is_modified = False
        return m
