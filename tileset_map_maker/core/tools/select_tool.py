# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import random
from typing import Any, Callable, Dict, Tuple, Optional, List
from PyQt6.QtCore import QRect, QPoint, Qt
from PyQt6.QtGui import QRegion, QTransform
from .base import BaseTool, ToolContext, tile_dims
from ...models.layer import Layer, MapItem, ItemType
from ...models.stamp import StampLayerData, StampPreset
from ..history import StampPlacementCommand, TileBatchCommand


class SelectTool(BaseTool):
    """Selects a rectangular area of tiles for copying, moving, saving as stamp, or deleting."""

    def __init__(self):
        super().__init__("Zaznaczanie", shortcut="S")
        self.start_col: int = 0
        self.start_row: int = 0
        self.current_col: int = 0
        self.current_row: int = 0
        self.selection_rect: Optional[QRect] = None
        self.polygon_points: List[Tuple[int, int]] = []
        self.selection_cells: set[Tuple[int, int]] = set()
        self.moving_selection = False
        self.move_preview = (0, 0)
        self.region = QRegion()
        self.selection_owner = None
        self._initial_region = QRegion()
        self._selection_mode = "replace"
        self.pasting = False
        self.last_error = ""

    def _region(self) -> QRegion:
        if not self.region.isEmpty():
            return QRegion(self.region)
        if self.selection_cells:
            result = QRegion()
            for col, row in self.selection_cells:
                result = result.united(QRegion(QRect(col, row, 1, 1)))
            return result
        return QRegion(self.selection_rect) if self.selection_rect else QRegion()

    def _set_region(self, region: QRegion, context: ToolContext) -> None:
        self.region = QRegion(region)
        self.selection_rect = None if region.isEmpty() else region.boundingRect()
        self.selection_cells.clear()
        self.polygon_points.clear()
        context.selected_cells.clear()
        if self.selection_rect and self.selection_rect.width() * self.selection_rect.height() <= 10000:
            r = self.selection_rect
            context.selected_cells = {
                (col, row) for row in range(r.top(), r.bottom() + 1)
                for col in range(r.left(), r.right() + 1)
                if region.contains(QPoint(col, row))
            }

    def _valid_layer(self, context: ToolContext, edit: bool = False) -> bool:
        layer = context.active_layer
        return bool(
            layer and layer.layer_type == "tile" and not layer.is_group
            and layer is context.project.get_active_layer()
            and context.project.get_effective_visible(layer)
            and (not edit or not context.project.get_effective_locked(layer))
            and (self.selection_owner is None or self.selection_owner == (context.project.active_map_id, layer.id))
        )

    def _bind(self, context: ToolContext) -> None:
        layer = context.active_layer
        self.selection_owner = (context.project.active_map_id, layer.id) if layer else None

    @staticmethod
    def _position_item(
        item: MapItem,
        col: int,
        row: int,
        tile_size: int,
        tile_height: Optional[int] = None,
    ) -> None:
        th = tile_size if tile_height is None else tile_height
        if item.free_x is not None:
            item.free_x += (col - item.col) * tile_size
        if item.free_y is not None:
            item.free_y += (row - item.row) * th
        item.col, item.row = col, row

    def _bounded_rect(self, col: int, row: int, context: ToolContext) -> QRect:
        x1 = max(0, min(self.start_col, col))
        y1 = max(0, min(self.start_row, row))
        x2 = min(context.project.map_width - 1, max(self.start_col, col))
        y2 = min(context.project.map_height - 1, max(self.start_row, row))
        return QRect(x1, y1, max(0, x2 - x1 + 1), max(0, y2 - y1 + 1))

    def _update_selection(self, col: int, row: int, context: ToolContext) -> None:
        area = QRegion(self._bounded_rect(col, row, context))
        if self._selection_mode == "add":
            area = self._initial_region.united(area)
        elif self._selection_mode == "subtract":
            area = self._initial_region.subtracted(area)
        self._set_region(area, context)

    def on_press(self, col: int, row: int, context: ToolContext) -> None:
        self.last_error = ""
        if self.pasting:
            if not self.paste_at(col, row, context):
                self.last_error = "selection.invalid_paste"
            return
        if not self._valid_layer(context) or not (
            0 <= col < context.project.map_width and 0 <= row < context.project.map_height
        ):
            return
        self.is_active = True
        self.start_col = col
        self.start_row = row
        self.current_col = col
        self.current_row = row
        self._bind(context)
        self._initial_region = self._region()
        modifiers = context.selection_modifiers
        self._selection_mode = (
            "subtract" if modifiers & Qt.KeyboardModifier.AltModifier else
            "add" if modifiers & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier)
            else "replace"
        )
        self.moving_selection = (
            self._selection_mode == "replace" and self._initial_region.contains(QPoint(col, row))
        )
        self.move_preview = (0, 0)
        if not self.moving_selection:
            self._update_selection(col, row, context)

    def on_drag(self, col: int, row: int, context: ToolContext) -> None:
        if not self.is_active:
            return
        if self.moving_selection:
            self.move_preview = (col - self.start_col, row - self.start_row)
            return
        self._update_selection(col, row, context)

    def on_release(self, col: int, row: int, context: ToolContext) -> None:
        if not self.is_active:
            return
        self.is_active = False
        if self.moving_selection:
            dx, dy = col - self.start_col, row - self.start_row
            self.moving_selection = False
            self.move_preview = (0, 0)
            if dx or dy:
                if not self.move_selection(dx, dy, context):
                    self.last_error = "selection.invalid_move"
            return
        self._update_selection(col, row, context)

    def clear_selection(self, context: Optional[ToolContext] = None) -> None:
        self.selection_rect = None
        self.polygon_points.clear()
        self.selection_cells.clear()
        self.moving_selection = False
        self.move_preview = (0, 0)
        self.region = QRegion()
        self.selection_owner = None
        if context:
            context.selected_cells.clear()

    def cancel(self, context: ToolContext) -> None:
        if self.is_active and not self.moving_selection:
            self._set_region(self._initial_region, context)
        self.is_active = False
        self.moving_selection = False
        self.move_preview = (0, 0)
        self.pasting = False

    def select_all(self, context: ToolContext) -> None:
        if self._valid_layer(context):
            self.pasting = False
            self._bind(context)
            self._set_region(QRegion(QRect(0, 0, context.project.map_width, context.project.map_height)), context)

    def select_layer_contents(self, context: ToolContext) -> None:
        if not self._valid_layer(context):
            return
        self.pasting = False
        region = QRegion()
        for col, row in context.active_layer.tiles:
            region = region.united(QRegion(QRect(col, row, 1, 1)))
        self._bind(context)
        self._set_region(region, context)

    def select_cells(self, cells: set[Tuple[int, int]], context: ToolContext) -> None:
        region = QRegion()
        for col, row in cells:
            region = region.united(QRegion(QRect(col, row, 1, 1)))
        self._bind(context)
        self._set_region(region, context)

    def invert_selection(self, context: ToolContext) -> None:
        if self._valid_layer(context):
            self.pasting = False
            self._bind(context)
            full = QRegion(QRect(0, 0, context.project.map_width, context.project.map_height))
            self._set_region(full.subtracted(self._region()), context)

    def set_polygon_selection(self, points: List[Tuple[int, int]]) -> bool:
        if len(points) < 3:
            return False
        min_col = min(point[0] for point in points)
        max_col = max(point[0] for point in points)
        min_row = min(point[1] for point in points)
        max_row = max(point[1] for point in points)
        self.polygon_points = list(points)
        self.region = QRegion()
        self.selection_rect = QRect(
            min_col, min_row, max_col - min_col + 1, max_row - min_row + 1
        )
        self.selection_cells = {
            (col, row)
            for row in range(min_row, max_row + 1)
            for col in range(min_col, max_col + 1)
            if self._point_in_polygon(col + 0.5, row + 0.5, points)
        }
        return bool(self.selection_cells)

    @staticmethod
    def _point_in_polygon(
        x: float, y: float, polygon: List[Tuple[int, int]]
    ) -> bool:
        inside = False
        previous = polygon[-1]
        for current in polygon:
            x1, y1 = previous
            x2, y2 = current
            if (y1 > y) != (y2 > y):
                crossing_x = (x2 - x1) * (y - y1) / (y2 - y1) + x1
                if x < crossing_x:
                    inside = not inside
            previous = current
        return inside

    def _selected_cells(self) -> set[Tuple[int, int]]:
        if not self.region.isEmpty():
            rect = self.region.boundingRect()
            return {(col, row) for row in range(rect.top(), rect.bottom() + 1)
                    for col in range(rect.left(), rect.right() + 1)
                    if self.region.contains(QPoint(col, row))}
        if self.selection_cells:
            return set(self.selection_cells)
        if not self.selection_rect:
            return set()
        rect = self.selection_rect
        return {
            (col, row)
            for row in range(rect.top(), rect.bottom() + 1)
            for col in range(rect.left(), rect.right() + 1)
        }

    def copy_selection(self, context: ToolContext) -> bool:
        """Copies tiles in the selection rectangle to the clipboard."""
        if not self.selection_rect or not self._valid_layer(context):
            return False
        r = self.selection_rect
        context.clipboard_tiles.clear()
        region = self._region()
        context.clipboard_region = region.translated(-r.left(), -r.top())
        for (col, row), item in context.active_layer.tiles.items():
            if region.contains(QPoint(col, row)):
                rel_col = col - r.left()
                rel_row = row - r.top()
                context.clipboard_tiles[(rel_col, rel_row)] = item.clone()
        return True

    def get_preview_items(self, context: ToolContext) -> List[MapItem]:
        tw, th = tile_dims(context.project)
        if self.pasting:
            previews = []
            for (col, row), item in context.clipboard_tiles.items():
                clone = item.clone()
                self._position_item(clone, context.cursor_col + col, context.cursor_row + row,
                                    tw, th)
                previews.append(clone)
            return previews
        if not self.moving_selection or not context.active_layer:
            return []
        dx, dy = self.move_preview
        if not dx and not dy:
            return []
        previews = []
        region = self._region()
        for (col, row), item in context.active_layer.tiles.items():
            if region.contains(QPoint(col, row)):
                preview = item.clone()
                self._position_item(preview, col + dx, row + dy, tw, th)
                previews.append(preview)
        return previews

    def extract_stamp_preset(
        self,
        name: str,
        context: ToolContext,
        *,
        layer_mode: str = "active",  # "active", "visible", "all", "custom"
        layer_ids: Optional[List[str]] = None,
        folder: str = "",
        anchor: Tuple[int, int] = (0, 0),
        tags: Optional[List[str]] = None,
        description: str = "",
        scope: str = "global",
    ) -> Optional[StampPreset]:
        """
        Captures the current map selection into a StampPreset WITHOUT modifying
        the map and WITHOUT overwriting context.clipboard_tiles.
        """
        if not self.selection_rect or not context.project:
            return None
        r = self.selection_rect
        region = self._region()
        active_map = context.project.get_active_map()

        source_layers: List[Layer] = []
        if layer_mode == "active":
            if context.active_layer and context.active_layer.layer_type != "group":
                source_layers = [context.active_layer]
        elif layer_mode == "visible":
            source_layers = [
                l for l in active_map.get_render_order_layers()
                if l.layer_type != "group" and active_map.get_effective_visible(l)
            ]
        elif layer_mode == "all":
            source_layers = [
                l for l in active_map.get_render_order_layers()
                if l.layer_type != "group"
            ]
        elif layer_mode == "custom" and layer_ids:
            wanted = set(layer_ids)
            source_layers = [
                l for l in active_map.get_render_order_layers()
                if l.id in wanted and l.layer_type != "group"
            ]

        stamp_layers: List[StampLayerData] = []
        for layer in source_layers:
            captured: Dict[Tuple[int, int], MapItem] = {}
            for (col, row), item in layer.tiles.items():
                if region.contains(QPoint(col, row)):
                    rel_c = col - r.left()
                    rel_r = row - r.top()
                    clone = item.clone()
                    clone.col = rel_c
                    clone.row = rel_r
                    captured[(rel_c, rel_r)] = clone
            if captured or layer_mode == "custom":
                stamp_layers.append(
                    StampLayerData(
                        name=layer.name,
                        layer_type=layer.layer_type,
                        opacity=layer.opacity,
                        items=captured,
                    )
                )

        if not any(sl.items for sl in stamp_layers):
            return None

        preset = StampPreset(
            name=name,
            width=r.width(),
            height=r.height(),
            layers=stamp_layers,
            folder=folder,
            tile_size=context.project.tile_size,
            anchor=anchor,
            tags=tags,
            description=description,
            scope=scope,
        )
        preset.update_asset_refs(context.asset_manager)
        return preset

    def save_as_stamp_preset(self, name: str, context: ToolContext) -> Optional[StampPreset]:
        """Saves current selection to the persistent StampManager without clobbering clipboard."""
        if not context.stamp_manager:
            return None
        preset = self.extract_stamp_preset(name, context, layer_mode="active")
        if preset is None:
            return None
        context.stamp_manager.add_stamp(preset, asset_manager=context.asset_manager)
        return preset

    def delete_selection(self, context: ToolContext) -> bool:
        """Deletes all tiles in the selection rectangle from the active layer."""
        if not self.selection_rect or not self._valid_layer(context, edit=True):
            return False
        layer = context.active_layer
        changes: Dict[Tuple[int, int], Tuple[Optional[MapItem], Optional[MapItem]]] = {}

        region = self._region()
        for (col, row), tile in layer.tiles.items():
            if region.contains(QPoint(col, row)):
                changes[(col, row)] = (tile.clone(preserve_id=True), None)

        return self._commit(context, changes, "Usunięcie zaznaczenia")

    def _commit(self, context: ToolContext, changes, description: str) -> bool:
        if not changes or not context.history_manager:
            return False
        cmd = TileBatchCommand(context.project, context.active_layer.id, changes, description)
        cmd.execute()
        context.history_manager.push(cmd)
        return True

    def cut_selection(self, context: ToolContext) -> bool:
        if self._valid_layer(context, edit=True) and self.selection_rect:
            self.copy_selection(context)
            return self.delete_selection(context)
        return False

    def start_paste(self, context: ToolContext) -> bool:
        if context.clipboard_region.isEmpty() and context.clipboard_tiles:
            region = QRegion()
            for col, row in context.clipboard_tiles:
                region = region.united(QRegion(QRect(col, row, 1, 1)))
            context.clipboard_region = region
        self.pasting = not context.clipboard_region.isEmpty()
        self.last_error = ""
        return self.pasting

    def paste_at(self, col: int, row: int, context: ToolContext) -> bool:
        layer = context.active_layer
        if not layer or layer is not context.project.get_active_layer() or context.project.get_effective_locked(layer) or layer.layer_type != "tile" or layer.is_group or not context.project.get_effective_visible(layer):
            return False
        target = context.clipboard_region.translated(col, row)
        bounds = target.boundingRect()
        if target.isEmpty() or bounds.left() < 0 or bounds.top() < 0 or bounds.right() >= context.project.map_width or bounds.bottom() >= context.project.map_height:
            return False
        changes = {}
        tw, th = tile_dims(context.project)
        for pos, item in layer.tiles.items():
            if target.contains(QPoint(*pos)):
                changes[pos] = (item.clone(preserve_id=True), None)
        for (dc, dr), item in context.clipboard_tiles.items():
            pos = (col + dc, row + dr)
            previous = layer.get_tile(*pos)
            new_item = item.clone()
            self._position_item(new_item, *pos, tw, th)
            changes[pos] = (previous.clone(preserve_id=True) if previous else None, new_item)
        result = self._commit(context, changes, "Wklejenie zaznaczenia")
        if result:
            self._bind(context)
            self._set_region(target, context)
        return result

    def fill_selection(self, context: ToolContext) -> bool:
        if not self.selection_rect or not self._valid_layer(context, edit=True):
            return False
        region = self._region()
        rect = region.boundingRect()
        changes = {}
        for row in range(rect.top(), rect.bottom() + 1):
            for col in range(rect.left(), rect.right() + 1):
                if not region.contains(QPoint(col, row)):
                    continue
                item = self.create_item_from_selection(col, row, context)
                if item is None or item.item_type != ItemType.TILE:
                    return False
                old = context.active_layer.get_tile(col, row)
                changes[(col, row)] = (old.clone(preserve_id=True) if old else None, item)
        return self._commit(context, changes, "Wypełnienie zaznaczenia")

    def _transform_selection(
        self,
        context: ToolContext,
        position_transform,
        item_transform,
        description: str,
        target_region: QRegion,
    ) -> bool:
        if not self.selection_rect or not self._valid_layer(context, edit=True):
            return False
        layer = context.active_layer
        bounds = target_region.boundingRect()
        if bounds.left() < 0 or bounds.top() < 0 or bounds.right() >= context.project.map_width or bounds.bottom() >= context.project.map_height:
            return False

        changes: Dict[
            Tuple[int, int], Tuple[Optional[MapItem], Optional[MapItem]]
        ] = {}
        selected: Dict[Tuple[int, int], MapItem] = {}
        region = self._region()
        for (col, row), item in layer.tiles.items():
            if region.contains(QPoint(col, row)):
                selected[(col, row)] = item.clone(preserve_id=True)
        if not selected:
            return False

        transformed: Dict[Tuple[int, int], MapItem] = {}
        tw, th = tile_dims(context.project)
        for position, item in selected.items():
            new_col, new_row = position_transform(*position)
            if not (
                0 <= new_col < context.project.map_width
                and 0 <= new_row < context.project.map_height
            ):
                return False
            clone = item_transform(item.clone(preserve_id=True))
            self._position_item(clone, new_col, new_row, tw, th)
            transformed[(new_col, new_row)] = clone

        affected = set(selected) | set(transformed)
        affected.update(
            position for position in layer.tiles if target_region.contains(QPoint(*position))
        )
        for position in affected:
            before = layer.get_tile(*position)
            changes[position] = (
                before.clone(preserve_id=True) if before else None,
                transformed[position].clone(preserve_id=True) if position in transformed else None,
            )

        if not changes:
            return False
        return self._commit(context, changes, description)

    def move_selection(self, dx: int, dy: int, context: ToolContext) -> bool:
        if not self.selection_rect or not self._valid_layer(context, edit=True):
            return False
        source = self._region()
        target = source.translated(dx, dy)
        bounds = target.boundingRect()
        if bounds.left() < 0 or bounds.top() < 0 or bounds.right() >= context.project.map_width or bounds.bottom() >= context.project.map_height:
            return False
        layer = context.active_layer
        changes = {}
        moved = {}
        tw, th = tile_dims(context.project)
        for pos, item in layer.tiles.items():
            if source.contains(QPoint(*pos)):
                clone = item.clone(preserve_id=True)
                self._position_item(clone, pos[0] + dx, pos[1] + dy, tw, th)
                moved[(clone.col, clone.row)] = clone
            if source.contains(QPoint(*pos)) or target.contains(QPoint(*pos)):
                changes[pos] = (item.clone(preserve_id=True), None)
        if not moved:
            return False
        for pos, item in moved.items():
            old = layer.get_tile(*pos)
            changes[pos] = (old.clone(preserve_id=True) if old else None, item)
        if not self._commit(context, changes, "Przesunięcie zaznaczenia"):
            return False
        self._set_region(target, context)
        return True

    def rotate_selection_clockwise(self, context: ToolContext) -> bool:
        if not self.selection_rect:
            return False
        rect = self.selection_rect
        transform = QTransform(0, 1, -1, 0,
                               rect.left() + rect.height() + rect.top(),
                               rect.top() - rect.left())
        target = transform.map(self._region())

        def rotate_position(col: int, row: int) -> Tuple[int, int]:
            rel_col, rel_row = col - rect.left(), row - rect.top()
            return rect.left() + rect.height() - 1 - rel_row, rect.top() + rel_col

        def rotate_item(item: MapItem) -> MapItem:
            item.rotation = (item.rotation + 90.0) % 360.0
            return item

        rotated = self._transform_selection(
            context,
            rotate_position,
            rotate_item,
            "Obrót zaznaczenia",
            target,
        )
        if rotated:
            self._set_region(target, context)
        return rotated

    def flip_selection_horizontal(self, context: ToolContext) -> bool:
        if not self.selection_rect:
            return False
        rect = self.selection_rect
        transform = QTransform(-1, 0, 0, 1, rect.left() + rect.right() + 1, 0)
        target = transform.map(self._region())
        changed = self._transform_selection(
            context,
            lambda col, row: (rect.right() - (col - rect.left()), row),
            lambda item: self._toggle_flip(item, "x"),
            "Odbicie zaznaczenia poziomo",
            target,
        )
        if changed:
            self._set_region(target, context)
        return changed

    def flip_selection_vertical(self, context: ToolContext) -> bool:
        if not self.selection_rect:
            return False
        rect = self.selection_rect
        transform = QTransform(1, 0, 0, -1, 0, rect.top() + rect.bottom() + 1)
        target = transform.map(self._region())
        changed = self._transform_selection(
            context,
            lambda col, row: (col, rect.bottom() - (row - rect.top())),
            lambda item: self._toggle_flip(item, "y"),
            "Odbicie zaznaczenia pionowo",
            target,
        )
        if changed:
            self._set_region(target, context)
        return changed

    @staticmethod
    def _toggle_flip(item: MapItem, axis: str) -> MapItem:
        if axis == "x":
            item.flip_x = not item.flip_x
        else:
            item.flip_y = not item.flip_y
        return item


class StampTool(BaseTool):
    """
    Full-featured multi-layer Stamp (prefab) placement tool.
    Supports:
    - Non-destructive working transforms (Rotate 90° with R, Flip H/V, Reset)
    - Anchor point offset calculation
    - Placement modes: transparent, replace, empty_only
    - Single & Continuous drag placement with configurable spacing
    - Strict map bounds (or optional allow_partial_placement)
    - Weighted Stamp Randomizer with preview-before-placement
    - Multi-layer placement with layer mapping and atomic single-entry Undo/Redo
    """

    MODE_TRANSPARENT = "transparent"
    MODE_REPLACE = "replace"
    MODE_EMPTY_ONLY = "empty_only"

    def __init__(self):
        super().__init__("Stempel", shortcut="T")
        self.rotation: int = 0
        self.flip_x: bool = False
        self.flip_y: bool = False

        # Placement configuration
        self.placement_mode: str = self.MODE_TRANSPARENT
        self.continuous_mode: bool = False
        self.continuous_spacing: int = 0  # extra gap in tiles between continuous stamps
        self.allow_partial_placement: bool = False

        # Stamp Randomizer configuration
        self.randomizer_enabled: bool = False
        self.randomizer_pool: List[str] = []
        self.random_rotation: bool = False
        self.random_flip_x: bool = False
        self.random_flip_y: bool = False
        self._rolled_stamp_id: Optional[str] = None
        self._rolled_rotation: int = 0
        self._rolled_flip_x: bool = False
        self._rolled_flip_y: bool = False

        # Optional UI callback: (stamp, context) -> Optional[Dict[int, Dict[str, Any]]]
        self.layer_mapping_resolver: Optional[Callable[[StampPreset, ToolContext], Optional[Dict[int, Dict[str, Any]]]]] = None

        # Continuous stroke accumulator (so 1 drag = 1 Undo/Redo entry)
        self._stroke_active: bool = False
        self._stroke_last_pos: Optional[Tuple[int, int]] = None
        self._stroke_layer_changes: Dict[str, Dict[Tuple[int, int], Tuple[Optional[MapItem], Optional[MapItem]]]] = {}
        self._stroke_created_layers: List[Tuple[int, Layer]] = []

        # Live preview validation state for MapCanvas overlay
        self.last_validation_ok: bool = True
        self.last_validation_reason: str = ""
        self.last_preview_rect: Optional[QRect] = None

    # ------------------------------------------------------------------
    # Non-destructive working transforms (NEVER mutate saved preset!)
    # ------------------------------------------------------------------
    def rotate_clockwise(self, context: ToolContext) -> None:
        self.rotation = (self.rotation + 90) % 360

    def flip_h(self, context: ToolContext) -> None:
        self.flip_x = not self.flip_x

    def flip_v(self, context: ToolContext) -> None:
        self.flip_y = not self.flip_y

    def reset_transforms(self) -> None:
        self.rotation = 0
        self.flip_x = False
        self.flip_y = False

    # ------------------------------------------------------------------
    # Stamp Randomizer (rolls BEFORE preview, never changes on mouse move)
    # ------------------------------------------------------------------
    def set_randomizer_pool(self, stamp_ids: List[str], context: Optional[ToolContext] = None) -> None:
        self.randomizer_pool = list(dict.fromkeys(stamp_ids))
        self._rolled_stamp_id = None
        if self.randomizer_enabled and context is not None:
            self.reroll_randomizer(context)

    def reroll_randomizer(self, context: ToolContext) -> None:
        if not context.stamp_manager:
            self._rolled_stamp_id = None
            return
        candidates = [
            context.stamp_manager.get_stamp(sid)
            for sid in self.randomizer_pool
            if context.stamp_manager.get_stamp(sid) is not None
        ]
        if not candidates:
            active = context.stamp_manager.get_active_stamp()
            candidates = [active] if active is not None else []
        if not candidates:
            self._rolled_stamp_id = None
            return

        weights = [max(0.01, c.weight) for c in candidates]
        chosen = random.choices(candidates, weights=weights, k=1)[0]
        self._rolled_stamp_id = chosen.id
        self._rolled_rotation = random.choice((0, 90, 180, 270)) if self.random_rotation else self.rotation
        self._rolled_flip_x = random.choice((False, True)) if self.random_flip_x else self.flip_x
        self._rolled_flip_y = random.choice((False, True)) if self.random_flip_y else self.flip_y

    def _get_effective_stamp(self, context: ToolContext) -> Optional[StampPreset]:
        """Returns a non-destructive transformed copy of the active (or rolled) stamp."""
        base_stamp: Optional[StampPreset] = None
        rot, fx, fy = self.rotation, self.flip_x, self.flip_y

        if context.stamp_manager:
            if self.randomizer_enabled:
                if not self._rolled_stamp_id or context.stamp_manager.get_stamp(self._rolled_stamp_id) is None:
                    self.reroll_randomizer(context)
                if self._rolled_stamp_id:
                    base_stamp = context.stamp_manager.get_stamp(self._rolled_stamp_id)
                    rot = self._rolled_rotation
                    fx = self._rolled_flip_x
                    fy = self._rolled_flip_y
            if base_stamp is None:
                base_stamp = context.stamp_manager.get_active_stamp()

        if base_stamp is not None and base_stamp.total_tile_count > 0:
            return base_stamp.transformed_copy(rotation=rot, flip_x=fx, flip_y=fy)

        # Fallback to clipboard tiles as a temporary single-layer stamp
        if context.clipboard_tiles:
            max_c = max(c for c, _ in context.clipboard_tiles) + 1
            max_r = max(r for _, r in context.clipboard_tiles) + 1
            temp = StampPreset(
                name="Clipboard",
                items={k: v.clone() for k, v in context.clipboard_tiles.items()},
                width=max_c,
                height=max_r,
                tile_size=context.project.tile_size if context.project else 32,
            )
            return temp.transformed_copy(rotation=rot, flip_x=fx, flip_y=fy)
        return None

    # ------------------------------------------------------------------
    # Multi-layer mapping resolution
    # ------------------------------------------------------------------
    def resolve_layer_targets(
        self,
        stamp: StampPreset,
        context: ToolContext,
        allow_prompt: bool = False,
    ) -> Tuple[Optional[Dict[int, Dict[str, Any]]], bool]:
        """
        Resolves each stamp layer index to a target action:
        - Single-layer stamp -> maps directly to context.active_layer.
        - Multi-layer stamp -> uses cached approved mapping, or unambiguous exact (name + layer_type) match,
          or invokes layer_mapping_resolver when allow_prompt=True.
        Returns (mapping_or_none, needs_user_mapping).
        """
        if not context.project:
            return None, False

        active_map = context.project.get_active_map()

        if stamp.layer_count <= 1:
            if not context.active_layer or context.active_layer.layer_type == "group":
                return None, False
            return {0: {"action": "map", "target_layer_id": context.active_layer.id}}, False

        # Check approved cached mapping for (project.id, stamp.id)
        if context.stamp_manager:
            cached = context.stamp_manager.get_layer_mapping(context.project.id, stamp.id)
            if cached is not None:
                valid = True
                for idx, entry in cached.items():
                    if entry.get("action") == "map" and active_map.get_layer(entry.get("target_layer_id", "")) is None:
                        valid = False
                        break
                if valid and len(cached) == stamp.layer_count:
                    return cached, False

        # Attempt unambiguous exact (name + layer_type) auto-match
        auto_mapping: Dict[int, Dict[str, Any]] = {}
        unmatched = False
        for idx, slayer in enumerate(stamp.layers):
            matches = [
                l for l in active_map.layers
                if l.layer_type == slayer.layer_type and l.name == slayer.name
            ]
            if len(matches) == 1:
                auto_mapping[idx] = {"action": "map", "target_layer_id": matches[0].id}
            else:
                unmatched = True

        if not unmatched:
            return auto_mapping, False

        if allow_prompt and self.layer_mapping_resolver is not None:
            resolved = self.layer_mapping_resolver(stamp, context)
            if resolved is not None and context.stamp_manager:
                context.stamp_manager.set_layer_mapping(context.project.id, stamp.id, resolved)
            return resolved, False

        return None, True

    # ------------------------------------------------------------------
    # Placement validation (used by BOTH preview and click)
    # ------------------------------------------------------------------
    def validate_placement(
        self,
        col: int,
        row: int,
        context: ToolContext,
        stamp: Optional[StampPreset] = None,
        mapping: Optional[Dict[int, Dict[str, Any]]] = None,
    ) -> Tuple[bool, str]:
        if stamp is None:
            stamp = self._get_effective_stamp(context)
        if stamp is None or not context.project:
            return False, "stamp.error.no_stamp"

        # 1. Tile size compatibility check (never silently scale incompatible grid sizes)
        if stamp.tile_size != context.project.tile_size:
            return False, "stamp.error.tile_size_mismatch"

        # 2. Missing tileset check
        if context.asset_manager is not None:
            for aid in stamp.referenced_asset_ids():
                if context.asset_manager.get_asset(aid) is None:
                    return False, "stamp.error.missing_tileset"

        # 3. Map bounds check using anchor offset
        origin_c = col - stamp.anchor[0]
        origin_r = row - stamp.anchor[1]
        map_w = context.project.map_width
        map_h = context.project.map_height
        in_bounds_full = (
            origin_c >= 0
            and origin_r >= 0
            and origin_c + stamp.width <= map_w
            and origin_r + stamp.height <= map_h
        )
        if not in_bounds_full:
            if not self.allow_partial_placement:
                return False, "stamp.error.out_of_bounds"
            if (
                origin_c + stamp.width <= 0
                or origin_r + stamp.height <= 0
                or origin_c >= map_w
                or origin_r >= map_h
            ):
                return False, "stamp.error.out_of_bounds"

        # 4. Target layer lock & mapping check
        if mapping is None:
            mapping, needs_mapping = self.resolve_layer_targets(stamp, context, allow_prompt=False)
            if needs_mapping:
                return False, "stamp.error.needs_layer_mapping"
        if not mapping:
            return False, "stamp.error.no_target_layer"

        active_map = context.project.get_active_map()
        for entry in mapping.values():
            if entry.get("action") == "map":
                target_layer = active_map.get_layer(entry.get("target_layer_id", ""))
                if target_layer is None:
                    return False, "stamp.error.no_target_layer"
                if active_map.get_effective_locked(target_layer):
                    return False, "stamp.error.layer_locked"

        return True, ""

    # ------------------------------------------------------------------
    # Group hierarchy helpers (multi-layer stamps with nested groups)
    # ------------------------------------------------------------------
    @staticmethod
    def _ensure_group_hierarchy(
        active_map,
        group_path: str,
        created_layers: List[Tuple[int, Layer]],
    ) -> Optional[str]:
        parts = [part.strip() for part in str(group_path or "").split("/") if part.strip()]
        parent_id: Optional[str] = None
        for part in parts:
            found = next(
                (
                    layer
                    for layer in active_map.layers
                    if layer.is_group and layer.group_id == parent_id and layer.name == part
                ),
                None,
            )
            if found is None:
                found = Layer(name=part, is_group=True, group_id=parent_id)
                insert_idx = len(active_map.layers)
                active_map.layers.insert(insert_idx, found)
                created_layers.append((insert_idx, found))
            parent_id = found.id
        return parent_id

    # ------------------------------------------------------------------
    # Core single-stamp application into stroke buffers
    # ------------------------------------------------------------------
    def _apply_stamp_at(self, col: int, row: int, context: ToolContext, allow_prompt: bool) -> bool:
        stamp = self._get_effective_stamp(context)
        if stamp is None or not context.project:
            return False

        mapping, _needs_mapping = self.resolve_layer_targets(stamp, context, allow_prompt=allow_prompt)
        if mapping is None:
            return False

        ok, reason = self.validate_placement(col, row, context, stamp=stamp, mapping=mapping)
        self.last_validation_ok = ok
        self.last_validation_reason = reason
        if not ok:
            return False

        active_map = context.project.get_active_map()
        origin_c = col - stamp.anchor[0]
        origin_r = row - stamp.anchor[1]
        map_w = context.project.map_width
        map_h = context.project.map_height

        # Resolve / create target layers if approved by user mapping
        resolved_layers: Dict[int, Layer] = {}
        for idx, slayer in enumerate(stamp.layers):
            entry = mapping.get(idx, {"action": "skip"})
            action = entry.get("action", "skip")
            if action == "skip":
                continue
            elif action == "map":
                tl = active_map.get_layer(entry.get("target_layer_id", ""))
                if tl is not None and not active_map.get_effective_locked(tl):
                    resolved_layers[idx] = tl
            elif action == "create":
                existing = next(
                    (l for l in active_map.layers if l.name == slayer.name and l.layer_type == slayer.layer_type),
                    None,
                )
                if existing is not None:
                    resolved_layers[idx] = existing
                else:
                    group_id = self._ensure_group_hierarchy(
                        active_map,
                        getattr(slayer, "group_path", ""),
                        self._stroke_created_layers,
                    )
                    new_layer = Layer(
                        name=slayer.name,
                        layer_type=slayer.layer_type,
                        opacity=slayer.opacity,
                        visible=bool(getattr(slayer, "visible", True)),
                        blend_mode=getattr(slayer, "blend_mode", "normal") or "normal",
                        group_id=group_id,
                    )
                    insert_idx = len(active_map.layers)
                    active_map.layers.insert(insert_idx, new_layer)
                    self._stroke_created_layers.append((insert_idx, new_layer))
                    resolved_layers[idx] = new_layer
                    entry["action"] = "map"
                    entry["target_layer_id"] = new_layer.id

        if context.stamp_manager and stamp.layer_count > 1:
            context.stamp_manager.set_layer_mapping(context.project.id, stamp.id, mapping)

        placed_any = False
        placement_anim_group = f"anim_{origin_c}_{origin_r}_{random.randint(1000, 999999)}"
        for idx, slayer in enumerate(stamp.layers):
            target_layer = resolved_layers.get(idx)
            if target_layer is None:
                continue
            changes = self._stroke_layer_changes.setdefault(target_layer.id, {})

            if self.placement_mode == self.MODE_REPLACE:
                coords_to_visit = [
                    (rc, rr)
                    for rr in range(stamp.height)
                    for rc in range(stamp.width)
                ]
            else:
                coords_to_visit = list(slayer.items.keys())

            for rc, rr in coords_to_visit:
                tc = origin_c + rc
                tr = origin_r + rr
                if not (0 <= tc < map_w and 0 <= tr < map_h):
                    continue

                template = slayer.items.get((rc, rr))
                existing_tile = target_layer.get_tile(tc, tr)

                if self.placement_mode == self.MODE_EMPTY_ONLY and existing_tile is not None:
                    continue
                if self.placement_mode == self.MODE_TRANSPARENT and template is None:
                    continue

                if (tc, tr) not in changes:
                    orig_old = existing_tile.clone() if existing_tile else None
                else:
                    orig_old = changes[(tc, tr)][0]

                if template is None:
                    if existing_tile is not None:
                        target_layer.set_tile(tc, tr, None)
                        changes[(tc, tr)] = (orig_old, None)
                        placed_any = True
                else:
                    new_item = template.clone()
                    new_item.col = tc
                    new_item.row = tr
                    if getattr(new_item, "animation", None):
                        new_item.group_id = placement_anim_group
                    target_layer.set_tile(tc, tr, new_item)
                    changes[(tc, tr)] = (orig_old, new_item.clone())
                    placed_any = True

        if placed_any:
            context.project.is_modified = True
            if context.stamp_manager and stamp.id in context.stamp_manager.stamps:
                context.stamp_manager.mark_used(stamp.id)
            if self.randomizer_enabled:
                self.reroll_randomizer(context)
        return placed_any

    def _commit_stroke(self, context: ToolContext) -> None:
        non_empty_changes = {lid: ch for lid, ch in self._stroke_layer_changes.items() if ch}
        if non_empty_changes or self._stroke_created_layers:
            cmd = StampPlacementCommand(
                context.project,
                non_empty_changes,
                created_layers=self._stroke_created_layers,
                description="Użycie stempla",
            )
            context.history_manager.push(cmd)
        self._stroke_active = False
        self._stroke_last_pos = None
        self._stroke_layer_changes = {}
        self._stroke_created_layers = []

    def on_press(self, col: int, row: int, context: ToolContext) -> None:
        self._stroke_active = True
        self._stroke_last_pos = None
        self._stroke_layer_changes = {}
        self._stroke_created_layers = []

        if self._apply_stamp_at(col, row, context, allow_prompt=True):
            self._stroke_last_pos = (col, row)

        if not self.continuous_mode:
            self._commit_stroke(context)

    def on_drag(self, col: int, row: int, context: ToolContext) -> None:
        if not self.continuous_mode or not self._stroke_active:
            return
        stamp = self._get_effective_stamp(context)
        if stamp is None:
            return
        if self._stroke_last_pos is not None:
            last_c, last_r = self._stroke_last_pos
            step_x = max(1, stamp.width + self.continuous_spacing)
            step_y = max(1, stamp.height + self.continuous_spacing)
            if abs(col - last_c) < step_x and abs(row - last_r) < step_y:
                return
        if self._apply_stamp_at(col, row, context, allow_prompt=False):
            self._stroke_last_pos = (col, row)

    def on_release(self, col: int, row: int, context: ToolContext) -> None:
        if self._stroke_active:
            self._commit_stroke(context)

    def get_preview_items(self, context: ToolContext) -> List[MapItem]:
        stamp = self._get_effective_stamp(context)
        if stamp is None:
            self.last_validation_ok = False
            self.last_validation_reason = "stamp.error.no_stamp"
            self.last_preview_rect = None
            return []

        col = context.cursor_col
        row = context.cursor_row
        origin_c = col - stamp.anchor[0]
        origin_r = row - stamp.anchor[1]
        self.last_preview_rect = QRect(origin_c, origin_r, stamp.width, stamp.height)

        ok, reason = self.validate_placement(col, row, context, stamp=stamp)
        self.last_validation_ok = ok
        self.last_validation_reason = reason

        map_w = context.project.map_width if context.project else 99999
        map_h = context.project.map_height if context.project else 99999
        previews: List[MapItem] = []

        for slayer in stamp.layers:
            if not getattr(slayer, "visible", True):
                continue
            for (rc, rr), item in slayer.items.items():
                tc = origin_c + rc
                tr = origin_r + rr
                if self.allow_partial_placement and not (0 <= tc < map_w and 0 <= tr < map_h):
                    continue
                clone = item.clone()
                clone.col = tc
                clone.row = tr
                previews.append(clone)
        return previews
