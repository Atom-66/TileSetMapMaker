# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
from abc import ABC, abstractmethod
from typing import List, Dict, Tuple, Optional
from PyQt6.QtCore import QObject, pyqtSignal

from ..models.layer import Layer, MapItem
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


class LayerAddCommand(Command):
    """Command to add a layer."""

    def __init__(self, project: Project, layer: Layer, index: Optional[int] = None):
        super().__init__(f"Dodaj warstwę '{layer.name}'")
        self.project = project
        self.layer = layer
        self.index = index if index is not None else len(project.layers)

    def execute(self) -> None:
        if self.index <= len(self.project.layers):
            self.project.layers.insert(self.index, self.layer)
        else:
            self.project.layers.append(self.layer)
        self.project.active_layer_id = self.layer.id
        self.project.is_modified = True

    def undo(self) -> None:
        self.project.remove_layer(self.layer.id)
        self.project.is_modified = True


class LayerRemoveCommand(Command):
    """Command to remove a layer."""

    def __init__(self, project: Project, layer_id: str):
        layer = project.get_layer(layer_id)
        super().__init__(f"Usuń warstwę '{layer.name if layer else ''}'")
        self.project = project
        self.layer_id = layer_id
        if layer:
            self.layer = layer.clone(new_name=layer.name)
            self.layer.id = layer.id
        else:
            self.layer = None
        self.index = project.get_layer_index(layer_id)

    def execute(self) -> None:
        if self.layer_id:
            self.project.remove_layer(self.layer_id)
            self.project.is_modified = True

    def undo(self) -> None:
        if self.layer and self.index is not None:
            restored = self.layer.clone(new_name=self.layer.name)
            restored.id = self.layer_id
            self.project.layers.insert(self.index, restored)
            self.project.active_layer_id = self.layer_id
            self.project.is_modified = True


class LayerMoveCommand(Command):
    """Command to move layer position."""

    def __init__(self, project: Project, from_index: int, to_index: int):
        super().__init__("Zmień kolejność warstw")
        self.project = project
        self.from_index = from_index
        self.to_index = to_index

    def execute(self) -> None:
        self.project.move_layer(self.from_index, self.to_index)

    def undo(self) -> None:
        self.project.move_layer(self.to_index, self.from_index)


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
