# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import copy
from abc import ABC, abstractmethod
from typing import Any, List, Dict, Tuple, Optional
from PyQt6.QtCore import QObject, pyqtSignal

from ..models.layer import CollisionShape, Layer, MapItem
from ..models.map_model import MapModel
from ..models.project import Project


class Command(ABC):
    """Abstract base class for undoable commands."""

    def __init__(self, description: str = ""):
        self.description = description

    @abstractmethod
    def execute(self) -> None:
        pass

    @abstractmethod
    def undo(self) -> None:
        pass

    def redo(self) -> None:
        self.execute()


class TileBatchCommand(Command):
    """Command that handles changing tiles on a layer."""

    def __init__(
        self,
        project: Project,
        layer_id: str,
        changes: Dict[Tuple[int, int], Tuple[Optional[MapItem], Optional[MapItem]]],
        description: str = "Edycja kafelków",
    ):
        """
        changes maps (col, row) -> (before_item, after_item).
        """
        super().__init__(description)
        self.project = project
        self.layer_id = layer_id
        self.changes = changes

    def execute(self) -> None:
        layer = self.project.get_layer(self.layer_id)
        if not layer:
            return
        if hasattr(layer, "set_tiles_batch") and len(self.changes) > 8:
            batch = {
                coord: (None if after_item is None else after_item.clone(preserve_id=True))
                for coord, (_, after_item) in self.changes.items()
            }
            layer.set_tiles_batch(batch)
        else:
            for (col, row), (_, after_item) in self.changes.items():
                if after_item is None:
                    layer.remove_tile(col, row)
                else:
                    layer.set_tile(col, row, after_item.clone(preserve_id=True))
        self.project.is_modified = True

    def undo(self) -> None:
        layer = self.project.get_layer(self.layer_id)
        if not layer:
            return
        if hasattr(layer, "set_tiles_batch") and len(self.changes) > 8:
            batch = {
                coord: (None if before_item is None else before_item.clone(preserve_id=True))
                for coord, (before_item, _) in self.changes.items()
            }
            layer.set_tiles_batch(batch)
        else:
            for (col, row), (before_item, _) in self.changes.items():
                if before_item is None:
                    layer.remove_tile(col, row)
                else:
                    layer.set_tile(col, row, before_item.clone(preserve_id=True))
        self.project.is_modified = True


class TileFillCommand(Command):
    """Compact, memory-efficient Undo/Redo command for uniform bucket fills.

    Stores only the filled coordinate list, non-empty overwritten tiles, and a
    single `after_template`, avoiding 2x MapItem duplication on large fills.
    """

    def __init__(
        self,
        project: Project,
        layer_id: str,
        coords: List[Tuple[int, int]],
        before_non_empty: Dict[Tuple[int, int], MapItem],
        after_template: MapItem,
        description: str = "Wypełnienie wiadrem",
        bounds: Optional[Tuple[int, int, int, int]] = None,
    ):
        super().__init__(description)
        self.project = project
        self.layer_id = layer_id
        self.coords = coords
        self.before_non_empty = before_non_empty
        self.after_template = after_template
        self.bounds = bounds

    def execute(self) -> None:
        layer = self.project.get_layer(self.layer_id)
        if not layer:
            return
        layer.fill_uniform_coords(
            self.coords,
            self.after_template,
            capture_before=False,
            bounds=self.bounds,
        )
        self.project.is_modified = True

    def undo(self) -> None:
        layer = self.project.get_layer(self.layer_id)
        if not layer:
            return
        layer.restore_coords_snapshot(
            self.coords,
            self.before_non_empty,
            bounds=self.bounds,
        )
        self.project.is_modified = True


class ObjectAddCommand(Command):
    """Command to add a freeform object/prop to a layer."""

    def __init__(self, project: Project, layer_id: str, obj: MapItem, description: str = "Dodaj obiekt"):
        super().__init__(description)
        self.project = project
        self.layer_id = layer_id
        self.obj = obj

    def execute(self) -> None:
        layer = self.project.get_layer(self.layer_id)
        if layer and not layer.locked:
            layer.add_object(self.obj.clone())
            self.project.is_modified = True

    def undo(self) -> None:
        layer = self.project.get_layer(self.layer_id)
        if layer:
            layer.remove_object(self.obj.id)
            self.project.is_modified = True


class ObjectRemoveCommand(Command):
    """Command to remove a freeform object/prop from a layer."""

    def __init__(self, project: Project, layer_id: str, obj: MapItem, description: str = "Usuń obiekt"):
        super().__init__(description)
        self.project = project
        self.layer_id = layer_id
        self.obj = obj

    def execute(self) -> None:
        layer = self.project.get_layer(self.layer_id)
        if layer and not layer.locked:
            layer.remove_object(self.obj.id)
            self.project.is_modified = True

    def undo(self) -> None:
        layer = self.project.get_layer(self.layer_id)
        if layer:
            layer.add_object(self.obj.clone())
            self.project.is_modified = True


class ObjectPropertyChangeCommand(Command):
    """Undoable change of a map object's metadata and custom properties.

    Stores the exact before/after state of ``object_type``,
    ``interaction_label``, ``interaction_radius``, ``properties`` and
    ``property_types`` for an object identified by map/layer/object id, so
    Undo/Redo works even when the selection in the UI changed in the meantime.
    """

    def __init__(
        self,
        project: Project,
        map_id: str,
        layer_id: str,
        object_id: str,
        before: Dict[str, Any],
        after: Dict[str, Any],
        description: str = "Zmień właściwości obiektu",
    ):
        super().__init__(description)
        self.project = project
        self.map_id = map_id
        self.layer_id = layer_id
        self.object_id = object_id
        self.before = self._normalize_state(before)
        self.after = self._normalize_state(after)

    @staticmethod
    def _normalize_state(state: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        state = state or {}
        properties = state.get("properties") or {}
        property_types = state.get("property_types") or {}
        try:
            radius = float(state.get("interaction_radius") or 0.0)
        except (TypeError, ValueError):
            radius = 0.0
        return {
            "object_type": str(state.get("object_type") or ""),
            "interaction_label": str(state.get("interaction_label") or ""),
            "interaction_radius": radius,
            "properties": copy.deepcopy(dict(properties)),
            "property_types": copy.deepcopy(dict(property_types)),
        }

    def _resolve(self) -> Tuple[Optional[MapItem], Optional[Layer]]:
        map_model = self.project.maps.get(self.map_id)
        if map_model is None:
            return None, None
        layer = map_model.get_layer(self.layer_id)
        if layer is None:
            return None, None
        obj = layer.get_object(self.object_id)
        return obj, layer

    def _apply(self, state: Dict[str, Any]) -> None:
        obj, layer = self._resolve()
        if obj is None:
            return
        obj.object_type = state["object_type"]
        obj.interaction_label = state["interaction_label"]
        obj.interaction_radius = state["interaction_radius"]
        obj.properties = copy.deepcopy(state["properties"])
        obj.property_types = copy.deepcopy(state["property_types"])
        if layer is not None and hasattr(layer, "bump_revision"):
            layer.bump_revision()
        map_model = self.project.maps.get(self.map_id)
        if map_model is not None:
            map_model.is_modified = True
        self.project.is_modified = True

    def execute(self) -> None:
        self._apply(self.after)

    def undo(self) -> None:
        self._apply(self.before)


class LayerTypeChangeCommand(Command):
    """Undoable change of a layer type (``tile`` / ``object`` / ``collision``).

    Validation of layer contents (e.g. confirming a tile layer switch) belongs
    to the UI layer; this command only applies and reverts the type with dirty
    state, revision bump and an optional ``on_change`` UI callback.
    """

    VALID_LAYER_TYPES = ("tile", "object", "collision")

    def __init__(
        self,
        project: Project,
        layer_id: str,
        new_layer_type: str,
        *,
        map_id: Optional[str] = None,
        description: str = "",
        on_change: Optional[Any] = None,
    ):
        if new_layer_type not in self.VALID_LAYER_TYPES:
            raise ValueError(f"Unsupported layer type: {new_layer_type!r}")
        target_map = project.get_active_map()
        self.project = project
        self.map_id = map_id or (target_map.id if target_map is not None else None)
        self.layer_id = layer_id
        self.new_layer_type = new_layer_type
        self._on_change = on_change
        layer = target_map.get_layer(layer_id) if target_map is not None else None
        self.old_layer_type = layer.layer_type if layer is not None else "tile"
        super().__init__(
            description
            or f"Zmień typ warstwy '{layer.name if layer is not None else ''}'"
        )

    def _target_map(self):
        target = self.project.maps.get(self.map_id) if self.map_id else None
        return target or self.project.get_active_map()

    def _apply(self, layer_type: str) -> None:
        target = self._target_map()
        if target is None:
            return
        layer = target.get_layer(self.layer_id)
        if layer is None or layer.is_group:
            return
        layer.layer_type = layer_type
        layer.bump_revision()
        target.is_modified = True
        self.project.is_modified = True
        self._notify()

    def execute(self) -> None:
        self._apply(self.new_layer_type)

    def undo(self) -> None:
        self._apply(self.old_layer_type)

    def _notify(self) -> None:
        if callable(self._on_change):
            try:
                self._on_change()
            except Exception:
                pass


class _CollisionCommandBase(Command):
    """Shared map/layer/collision resolution for collision edit commands."""

    def __init__(
        self,
        project: Project,
        layer_id: str,
        collision_id: Optional[str],
        *,
        map_id: Optional[str] = None,
        description: str = "",
        on_change: Optional[Any] = None,
    ):
        super().__init__(description)
        self.project = project
        active_map = project.get_active_map()
        self.map_id = map_id or (active_map.id if active_map is not None else None)
        self.layer_id = layer_id
        self.collision_id = collision_id
        self._on_change = on_change

    def _resolve(self):
        target = self.project.maps.get(self.map_id) if self.map_id else None
        if target is None:
            target = self.project.get_active_map()
        if target is None:
            return None, None, None
        layer = target.get_layer(self.layer_id)
        if layer is None:
            return target, None, None
        collision = (
            layer.get_collision(self.collision_id) if self.collision_id else None
        )
        return target, layer, collision

    def _mark_changed(self, target, layer) -> None:
        if layer is not None and hasattr(layer, "bump_revision"):
            layer.bump_revision()
        if target is not None:
            target.is_modified = True
        self.project.is_modified = True
        self._notify()

    def _notify(self) -> None:
        if callable(self._on_change):
            try:
                self._on_change()
            except Exception:
                pass


class CollisionAddCommand(_CollisionCommandBase):
    """Adds a ``CollisionObject`` to a layer as one Undo/Redo step."""

    def __init__(
        self,
        project: Project,
        layer_id: str,
        collision,
        *,
        map_id: Optional[str] = None,
        description: str = "Dodaj kolizję",
        on_change: Optional[Any] = None,
    ):
        super().__init__(
            project,
            layer_id,
            collision.id,
            map_id=map_id,
            description=description,
            on_change=on_change,
        )
        self.collision = collision

    def execute(self) -> None:
        target, layer, _existing = self._resolve()
        if layer is None or layer.locked:
            return
        if layer.get_collision(self.collision.id) is None:
            layer.add_collision(self.collision)
        self._mark_changed(target, layer)

    def undo(self) -> None:
        target, layer, _existing = self._resolve()
        if layer is None:
            return
        layer.remove_collision(self.collision.id)
        self._mark_changed(target, layer)


class CollisionRemoveCommand(_CollisionCommandBase):
    """Removes a ``CollisionObject`` from a layer as one Undo/Redo step."""

    def __init__(
        self,
        project: Project,
        layer_id: str,
        collision,
        *,
        map_id: Optional[str] = None,
        description: str = "Usuń kolizję",
        on_change: Optional[Any] = None,
    ):
        super().__init__(
            project,
            layer_id,
            collision.id,
            map_id=map_id,
            description=description,
            on_change=on_change,
        )
        self.collision = collision

    def execute(self) -> None:
        target, layer, _existing = self._resolve()
        if layer is None or layer.locked:
            return
        layer.remove_collision(self.collision.id)
        self._mark_changed(target, layer)

    def undo(self) -> None:
        target, layer, _existing = self._resolve()
        if layer is None:
            return
        if layer.get_collision(self.collision.id) is None:
            layer.add_collision(self.collision)
        self._mark_changed(target, layer)


class CollisionUpdateCommand(_CollisionCommandBase):
    """Undoable edit of a collision shape's geometry and gameplay properties."""

    STATE_KEYS = (
        "x",
        "y",
        "width",
        "height",
        "shape",
        "blocking",
        "trigger",
        "interaction_label",
        "properties",
    )

    def __init__(
        self,
        project: Project,
        layer_id: str,
        collision_id: str,
        before: Dict[str, Any],
        after: Dict[str, Any],
        *,
        map_id: Optional[str] = None,
        description: str = "Edytuj kolizję",
        on_change: Optional[Any] = None,
    ):
        super().__init__(
            project,
            layer_id,
            collision_id,
            map_id=map_id,
            description=description,
            on_change=on_change,
        )
        self.before = self._normalize_state(before)
        self.after = self._normalize_state(after)

    @staticmethod
    def capture(collision) -> Dict[str, Any]:
        return CollisionUpdateCommand._normalize_state(
            {
                "x": collision.x,
                "y": collision.y,
                "width": collision.width,
                "height": collision.height,
                "shape": collision.shape.value,
                "blocking": collision.blocking,
                "trigger": collision.trigger,
                "interaction_label": collision.interaction_label,
                "properties": collision.properties,
            }
        )

    @staticmethod
    def _normalize_state(state: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        state = state or {}
        shape_value = state.get("shape", CollisionShape.RECTANGLE.value)
        if isinstance(shape_value, CollisionShape):
            shape_value = shape_value.value
        try:
            shape_value = CollisionShape(shape_value).value
        except ValueError:
            shape_value = CollisionShape.RECTANGLE.value
        try:
            width = max(1.0, float(state.get("width", 1.0)))
        except (TypeError, ValueError):
            width = 1.0
        try:
            height = max(1.0, float(state.get("height", 1.0)))
        except (TypeError, ValueError):
            height = 1.0
        try:
            x = float(state.get("x", 0.0))
            y = float(state.get("y", 0.0))
        except (TypeError, ValueError):
            x, y = 0.0, 0.0
        return {
            "x": x,
            "y": y,
            "width": width,
            "height": height,
            "shape": shape_value,
            "blocking": bool(state.get("blocking", True)),
            "trigger": bool(state.get("trigger", False)),
            "interaction_label": str(state.get("interaction_label") or ""),
            "properties": copy.deepcopy(dict(state.get("properties") or {})),
        }

    @staticmethod
    def apply_state(collision, state: Dict[str, Any]) -> None:
        state = CollisionUpdateCommand._normalize_state(state)
        collision.x = state["x"]
        collision.y = state["y"]
        collision.width = state["width"]
        collision.height = state["height"]
        collision.shape = CollisionShape(state["shape"])
        collision.blocking = state["blocking"]
        collision.trigger = state["trigger"]
        collision.interaction_label = state["interaction_label"]
        collision.properties = copy.deepcopy(state["properties"])

    def _apply(self, state: Dict[str, Any]) -> None:
        target, layer, collision = self._resolve()
        if collision is None:
            return
        self.apply_state(collision, state)
        self._mark_changed(target, layer)

    def execute(self) -> None:
        self._apply(self.after)

    def undo(self) -> None:
        self._apply(self.before)


class LayerAddCommand(Command):
    """Command to add a layer."""

    def __init__(
        self,
        project: Project,
        layer: Layer,
        index: Optional[int] = None,
        *,
        on_change: Optional[Any] = None,
    ):
        super().__init__(f"Dodaj warstwę '{layer.name}'")
        self.project = project
        self.layer = layer
        self.index = index if index is not None else len(project.layers)
        self._on_change = on_change

    def execute(self) -> None:
        if self.index <= len(self.project.layers):
            self.project.layers.insert(self.index, self.layer)
        else:
            self.project.layers.append(self.layer)
        if not self.layer.is_group:
            self.project.active_layer_id = self.layer.id
        active_map = self.project.get_active_map()
        if active_map is not None:
            active_map.is_modified = True
        self.project.is_modified = True
        self._notify()

    def undo(self) -> None:
        self.project.remove_layer(self.layer.id)
        active_map = self.project.get_active_map()
        if active_map is not None:
            active_map.is_modified = True
        self.project.is_modified = True
        self._notify()

    def _notify(self) -> None:
        if callable(self._on_change):
            try:
                self._on_change()
            except Exception:
                pass


class LayerRemoveCommand(Command):
    """Atomically removes a layer or an entire group subtree with full Undo/Redo.

    A group removal snapshots every descendant (layers, nested groups and their
    tiles/objects/collisions) together with its flat-list position, so Undo
    restores the exact hierarchy, ordering and active layer in one step.
    """

    def __init__(
        self,
        project: Project,
        layer_id: str,
        *,
        on_change: Optional[Any] = None,
    ):
        target_map = project.get_active_map()
        layer = target_map.get_layer(layer_id)
        super().__init__(f"Usuń warstwę '{layer.name if layer else ''}'")
        self.project = project
        self.layer_id = layer_id
        self.map_id = target_map.id
        self._on_change = on_change
        self.prev_active_layer_id = target_map.active_layer_id
        self.after_active_layer_id: Optional[str] = None
        self._entries: List[Tuple[int, Layer]] = []
        self._created_layer_ids: List[str] = []
        self._removed = False

        if layer is not None:
            if layer.is_group:
                from ..models.layer_group import collect_group_subtree

                subtree = collect_group_subtree(target_map, layer_id) or [layer]
            else:
                subtree = [layer]
            for item in subtree:
                idx = target_map.get_layer_index(item.id)
                if idx is None:
                    continue
                self._entries.append((idx, Layer.from_dict(item.to_dict())))
        self._entries.sort(key=lambda entry: entry[0])

        root_snapshot = next(
            (snapshot for _idx, snapshot in self._entries if snapshot.id == layer_id),
            None,
        )
        self.layer = root_snapshot
        self.index = target_map.get_layer_index(layer_id)

    def _target_map(self):
        target = self.project.maps.get(self.map_id) if self.map_id else None
        return target or self.project.get_active_map()

    def execute(self) -> None:
        if not self.layer_id:
            return
        target = self._target_map()
        if target.get_layer(self.layer_id) is None:
            return
        ids_before = {layer.id for layer in target.layers}
        if not target.remove_layer(self.layer_id):
            return
        self._created_layer_ids = [
            layer.id for layer in target.layers if layer.id not in ids_before
        ]
        self.after_active_layer_id = target.active_layer_id
        self._removed = True
        target.is_modified = True
        self.project.is_modified = True
        self._notify()

    def undo(self) -> None:
        if not self._entries:
            return
        target = self._target_map()
        # Remove placeholder layers auto-created when the removal emptied the map.
        for created_id in self._created_layer_ids:
            idx = target.get_layer_index(created_id)
            if idx is not None:
                target.layers.pop(idx)
        removed_ids = {snapshot.id for _idx, snapshot in self._entries}
        target.layers = [layer for layer in target.layers if layer.id not in removed_ids]
        for index, snapshot in self._entries:
            restored = Layer.from_dict(snapshot.to_dict())
            target.layers.insert(min(index, len(target.layers)), restored)
        if (
            self.prev_active_layer_id
            and target.get_layer(self.prev_active_layer_id) is not None
        ):
            target.active_layer_id = self.prev_active_layer_id
        else:
            target.get_active_layer()
        target.is_modified = True
        self.project.is_modified = True
        self._created_layer_ids = []
        self._removed = False
        self._notify()

    def _notify(self) -> None:
        if callable(self._on_change):
            try:
                self._on_change()
            except Exception:
                pass


class LayerSubtreeAddCommand(Command):
    """Atomic Undo/Redo command adding a cloned layer group/subtree as one history step."""

    def __init__(
        self,
        project: Project,
        layers: List[Layer],
        insert_index: int,
        *,
        map_id: Optional[str] = None,
        description: str = "Duplicate layer group",
        on_change: Optional[Any] = None,
        select_new: bool = True,
    ):
        super().__init__(description)
        self.project = project
        self.layers = list(layers)
        self.insert_index = max(0, int(insert_index))
        active_map = project.get_active_map()
        self.map_id = map_id or active_map.id
        self._layer_ids = [layer.id for layer in self.layers]
        self.prev_active_layer_id = active_map.active_layer_id
        self.new_active_layer_id = (
            next((layer.id for layer in self.layers if not layer.is_group), None)
            if select_new
            else None
        )
        self._on_change = on_change
        self._inserted = False

    def _target_map(self):
        target = self.project.maps.get(self.map_id) if self.map_id else None
        return target or self.project.get_active_map()

    def execute(self) -> None:
        target = self._target_map()
        index = max(0, min(self.insert_index, len(target.layers)))
        for offset, layer in enumerate(self.layers):
            if target.get_layer(layer.id) is None:
                target.layers.insert(min(index + offset, len(target.layers)), layer)
        if self.new_active_layer_id and target.get_layer(self.new_active_layer_id):
            target.active_layer_id = self.new_active_layer_id
        target.is_modified = True
        self.project.is_modified = True
        self._inserted = True
        self._notify()

    def undo(self) -> None:
        target = self._target_map()
        removed_ids = set(self._layer_ids)
        target.layers = [layer for layer in target.layers if layer.id not in removed_ids]
        if target.active_layer_id in removed_ids:
            if self.prev_active_layer_id and target.get_layer(self.prev_active_layer_id):
                target.active_layer_id = self.prev_active_layer_id
            else:
                target.get_active_layer()
        target.is_modified = True
        self.project.is_modified = True
        self._inserted = False
        self._notify()

    def _notify(self) -> None:
        if callable(self._on_change):
            try:
                self._on_change()
            except Exception:
                pass


class LayerMoveCommand(Command):
    """Command to move layer position."""

    def __init__(
        self,
        project: Project,
        from_index: int,
        to_index: int,
        *,
        on_change: Optional[Any] = None,
    ):
        super().__init__("Zmień kolejność warstw")
        self.project = project
        self.from_index = from_index
        self.to_index = to_index
        self._on_change = on_change

    def _mark_dirty(self) -> None:
        active_map = self.project.get_active_map()
        if active_map is not None:
            active_map.is_modified = True
        self.project.is_modified = True

    def execute(self) -> None:
        if self.project.move_layer(self.from_index, self.to_index):
            self._mark_dirty()
            self._notify()

    def undo(self) -> None:
        if self.project.move_layer(self.to_index, self.from_index):
            self._mark_dirty()
            self._notify()

    def _notify(self) -> None:
        if callable(self._on_change):
            try:
                self._on_change()
            except Exception:
                pass


class LayerClearCommand(Command):
    """Snapshot and clear every item type on a layer."""

    def __init__(self, project: Project, layer_id: str):
        layer = project.get_layer(layer_id)
        super().__init__(f"Wyczyść warstwę '{layer.name if layer else ''}'")
        self.project = project
        self.layer_id = layer_id
        self.tiles = {
            coord: item.clone()
            for coord, item in layer.tiles.items()
        } if layer else {}
        self.objects = [item.clone() for item in layer.objects] if layer else []
        self.collisions = [
            collision.clone() for collision in layer.collisions
        ] if layer else []

    def execute(self) -> None:
        layer = self.project.get_layer(self.layer_id)
        if not layer or layer.locked:
            return
        layer.clear()
        self.project.is_modified = True

    def undo(self) -> None:
        layer = self.project.get_layer(self.layer_id)
        if not layer:
            return
        layer.tiles = {
            coord: item.clone() for coord, item in self.tiles.items()
        }
        layer.objects = [item.clone() for item in self.objects]
        layer.collisions = [
            collision.clone() for collision in self.collisions
        ]
        layer.bump_revision()
        self.project.is_modified = True


class StampPlacementCommand(Command):
    """
    Atomic multi-layer Undo/Redo command for stamp placement (single or continuous stroke).
    Handles tile mutations across any number of layers plus any newly created layers
    as ONE single history operation.
    """

    def __init__(
        self,
        project: Project,
        layer_changes: Dict[str, Dict[Tuple[int, int], Tuple[Optional[MapItem], Optional[MapItem]]]],
        created_layers: Optional[List[Tuple[int, Layer]]] = None,
        description: str = "Użycie stempla",
    ):
        super().__init__(description)
        self.project = project
        # layer_id -> {(col, row): (old_item, new_item)}
        self.layer_changes = layer_changes
        # List of (insert_index, Layer) created during approved stamp placement
        self.created_layers: List[Tuple[int, Layer]] = list(created_layers) if created_layers else []

    def execute(self) -> None:
        active_map = self.project.get_active_map()
        for insert_idx, layer in self.created_layers:
            if active_map.get_layer(layer.id) is None:
                idx = max(0, min(insert_idx, len(active_map.layers)))
                active_map.layers.insert(idx, layer)
        for layer_id, changes in self.layer_changes.items():
            layer = self.project.get_layer(layer_id)
            if not layer:
                continue
            for (c, r), (_old_item, new_item) in changes.items():
                layer.set_tile(c, r, new_item.clone() if new_item else None)
        self.project.is_modified = True

    def undo(self) -> None:
        active_map = self.project.get_active_map()
        for layer_id, changes in self.layer_changes.items():
            layer = self.project.get_layer(layer_id)
            if not layer:
                continue
            for (c, r), (old_item, _new_item) in changes.items():
                layer.set_tile(c, r, old_item.clone() if old_item else None)
        for _insert_idx, layer in reversed(self.created_layers):
            if active_map.get_layer(layer.id) is not None and len(active_map.layers) > 1:
                active_map.remove_layer(layer.id)
        self.project.is_modified = True


class RemoveMapCommand(Command):
    """
    Undoable removal of a whole map from a project.

    Stores a full serialized snapshot of the removed ``MapModel`` (layers, tiles,
    objects, properties, ids), its position in ``project.maps`` and the active map
    id, so Undo restores the exact map without sharing references with the removed
    instance. Redo removes it again. The minimum-one-map rule is enforced here too.
    """

    def __init__(
        self,
        project: Project,
        map_id: str,
        description: str = "",
        was_dirty: bool = False,
    ):
        super().__init__(description or "Usuń mapę")
        self.project = project
        self.map_id = map_id
        source = project.maps.get(map_id)
        self._map_snapshot: Optional[Dict[str, Any]] = (
            copy.deepcopy(source.to_dict()) if source is not None else None
        )
        self._map_name = source.name if source is not None else ""
        self._index = (
            list(project.maps.keys()).index(map_id) if source is not None else -1
        )
        self._was_dirty = bool(was_dirty)
        self._prev_active_map_id = project.active_map_id
        self._removed = False

    @property
    def map_name(self) -> str:
        return self._map_name

    @property
    def map_snapshot(self) -> Optional[Dict[str, Any]]:
        if self._map_snapshot is None:
            return None
        return copy.deepcopy(self._map_snapshot)

    @property
    def was_dirty(self) -> bool:
        return self._was_dirty

    @property
    def index(self) -> int:
        return self._index

    @property
    def prev_active_map_id(self) -> str:
        return self._prev_active_map_id

    @property
    def is_removed(self) -> bool:
        return self._removed

    def execute(self) -> None:
        if self._map_snapshot is None:
            return
        if self.map_id not in self.project.maps:
            return
        remaining = [mid for mid in self.project.maps if mid != self.map_id]
        if not remaining:
            return  # Keep at least one map
        self.project.maps.pop(self.map_id, None)
        if (
            self.project.active_map_id == self.map_id
            or self.project.active_map_id not in self.project.maps
        ):
            self.project.active_map_id = remaining[0]
        self.project.is_modified = True
        self._removed = True

    def undo(self) -> None:
        if self._map_snapshot is None or self.map_id in self.project.maps:
            return
        restored = MapModel.from_dict(copy.deepcopy(self._map_snapshot))
        restored.id = self.map_id
        restored.is_modified = self._was_dirty
        items = list(self.project.maps.items())
        insert_at = max(0, min(self._index, len(items)))
        items.insert(insert_at, (self.map_id, restored))
        self.project.maps.clear()
        self.project.maps.update(items)
        # Keep the current active map when it still exists so the per-map
        # Undo/Redo stack that holds this command stays active and coherent;
        # only fall back to the restored map when the active id is invalid.
        if self.project.active_map_id not in self.project.maps:
            self.project.active_map_id = restored.id
        self.project.is_modified = True
        self._removed = False

    def redo(self) -> None:
        self.execute()


class HistoryManager(QObject):
    """Manages undo/redo history stacks."""
    history_changed = pyqtSignal(bool, bool, str, str)  # can_undo, can_redo, undo_desc, redo_desc

    def __init__(self, max_history: int = 100):
        super().__init__()
        self.last_change_was_tile_edit = False
        self.max_history = max_history
        self.undo_stack: List[Command] = []
        self.redo_stack: List[Command] = []

    def set_max_history(self, limit: int) -> None:
        """Updates the maximum number of undo steps retained."""
        self.max_history = max(10, min(500, int(limit)))
        if len(self.undo_stack) > self.max_history:
            del self.undo_stack[: len(self.undo_stack) - self.max_history]
            self._notify()

    def push(self, command: Command) -> None:
        """Pushes and executes a command (or if already executed, registers it)."""
        self.undo_stack.append(command)
        if len(self.undo_stack) > self.max_history:
            self.undo_stack.pop(0)
        self.redo_stack.clear()
        self._notify(command)

    def undo(self) -> bool:
        if not self.undo_stack:
            return False
        cmd = self.undo_stack.pop()
        cmd.undo()
        self.redo_stack.append(cmd)
        self._notify(cmd)
        return True

    def redo(self) -> bool:
        if not self.redo_stack:
            return False
        cmd = self.redo_stack.pop()
        cmd.redo()
        self.undo_stack.append(cmd)
        self._notify(cmd)
        return True

    def can_undo(self) -> bool:
        return len(self.undo_stack) > 0

    def can_redo(self) -> bool:
        return len(self.redo_stack) > 0

    def undo_description(self) -> str:
        return self.undo_stack[-1].description if self.undo_stack else ""

    def redo_description(self) -> str:
        return self.redo_stack[-1].description if self.redo_stack else ""

    def clear(self) -> None:
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._notify()

    def _notify(self, command: Optional[Command] = None) -> None:
        self.last_change_was_tile_edit = isinstance(command, (TileBatchCommand, TileFillCommand, StampPlacementCommand))
        undo_desc = self.undo_stack[-1].description if self.undo_stack else ""
        redo_desc = self.redo_stack[-1].description if self.redo_stack else ""
        self.history_changed.emit(self.can_undo(), self.can_redo(), undo_desc, redo_desc)
