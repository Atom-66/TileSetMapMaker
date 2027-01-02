# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Collision drawing/editing tool operating on collision layers."""

from typing import Any, Dict, List, Optional, Tuple

from PyQt6.QtCore import QPointF, QRectF

from .base import BaseTool, ToolContext, tile_dims
from ...models.layer import CollisionObject, CollisionShape, Layer
from ..history import (
    CollisionAddCommand,
    CollisionRemoveCommand,
    CollisionUpdateCommand,
)
from ..localization import tr


HANDLE_TOLERANCE = 8.0


class CollisionTool(BaseTool):
    """Draw, select, move, resize and delete collision shapes.

    Works only on the active layer when ``layer_type == "collision"``. Every
    mutation goes through Undo/Redo commands (add/update/remove). Geometry is
    snapped to the tile grid by default (``snap_to_grid``), with an optional
    free placement mode.
    """

    def __init__(self):
        super().__init__("Collision", shortcut="C")
        self.shape: CollisionShape = CollisionShape.RECTANGLE
        self.snap_to_grid: bool = True
        self.selected_ids: List[str] = []
        self.drag_mode: Optional[str] = None  # "create" | "move" | "resize"
        self.active_handle: Optional[str] = None
        self._drag_start_px: Optional[QPointF] = None
        self._create_rect: Optional[QRectF] = None
        self._initial_states: Dict[str, Dict[str, Any]] = {}
        self.last_error: str = ""

    # ------------------------------------------------------------------
    # Configuration / helpers
    # ------------------------------------------------------------------
    def set_shape(self, shape: Any) -> None:
        if isinstance(shape, CollisionShape):
            self.shape = shape
            return
        try:
            self.shape = CollisionShape(str(shape))
        except ValueError:
            self.shape = CollisionShape.RECTANGLE

    @staticmethod
    def is_collision_layer(layer: Optional[Layer]) -> bool:
        return (
            layer is not None
            and not layer.is_group
            and layer.layer_type == "collision"
        )

    def _snap_point(self, x: float, y: float, context: ToolContext) -> Tuple[float, float]:
        if not self.snap_to_grid:
            return float(x), float(y)
        tw, th = tile_dims(context.project)
        return float(round(x / tw) * tw), float(round(y / th) * th)

    @staticmethod
    def _handle_points(collision: CollisionObject) -> Dict[str, QPointF]:
        left, top = collision.x, collision.y
        right = collision.x + collision.width
        bottom = collision.y + collision.height
        return {
            "tl": QPointF(left, top),
            "tr": QPointF(right, top),
            "bl": QPointF(left, bottom),
            "br": QPointF(right, bottom),
        }

    def selected_collisions(self, layer: Optional[Layer]) -> List[CollisionObject]:
        if layer is None:
            return []
        result = []
        for cid in self.selected_ids:
            collision = layer.get_collision(cid)
            if collision is not None:
                result.append(collision)
        return result

    def preview_rect(self) -> Optional[QRectF]:
        """Returns the in-progress creation rectangle in layer-local pixels."""
        if self.drag_mode == "create" and self._create_rect is not None:
            return QRectF(self._create_rect)
        return None

    def _reset_drag(self) -> None:
        self.is_active = False
        self.drag_mode = None
        self.active_handle = None
        self._drag_start_px = None
        self._create_rect = None
        self._initial_states = {}

    def cancel(self, context: ToolContext) -> None:
        layer = context.active_layer
        if self.drag_mode in ("move", "resize") and layer is not None:
            for cid, state in self._initial_states.items():
                collision = layer.get_collision(cid)
                if collision is not None:
                    CollisionUpdateCommand.apply_state(collision, state)
            if self._initial_states:
                layer.bump_revision()
        self._reset_drag()

    # ------------------------------------------------------------------
    # Mouse interaction
    # ------------------------------------------------------------------
    def on_press(self, col: int, row: int, context: ToolContext) -> None:
        layer = context.active_layer
        self.last_error = ""
        self._reset_drag()
        if not self.is_collision_layer(layer):
            self.selected_ids.clear()
            self.last_error = tr("collision.error_requires_layer")
            return
        if layer.locked:
            self.selected_ids.clear()
            self.last_error = tr("collision.error_layer_locked")
            return

        px = float(context.cursor_pixel_x)
        py = float(context.cursor_pixel_y)
        self._drag_start_px = QPointF(px, py)

        # Resize handle check for a single selected shape.
        if len(self.selected_ids) == 1:
            primary = layer.get_collision(self.selected_ids[0])
            if primary is not None:
                for handle, point in self._handle_points(primary).items():
                    if abs(px - point.x()) <= HANDLE_TOLERANCE and abs(
                        py - point.y()
                    ) <= HANDLE_TOLERANCE:
                        self.drag_mode = "resize"
                        self.active_handle = handle
                        self.is_active = True
                        self._initial_states = {
                            primary.id: CollisionUpdateCommand.capture(primary)
                        }
                        return

        hit: Optional[CollisionObject] = None
        for collision in reversed(layer.collisions):
            if collision.intersects_point(px, py):
                hit = collision
                break

        if hit is not None:
            if hit.id not in self.selected_ids:
                self.selected_ids = [hit.id]
            self.drag_mode = "move"
            self.is_active = True
            self._initial_states = {
                cid: CollisionUpdateCommand.capture(collision)
                for cid, collision in (
                    (cid, layer.get_collision(cid)) for cid in self.selected_ids
                )
                if collision is not None
            }
            return

        # Empty space: start drawing a new collision shape.
        self.selected_ids.clear()
        start_x, start_y = self._snap_point(px, py, context)
        self._drag_start_px = QPointF(start_x, start_y)
        self._create_rect = QRectF(start_x, start_y, 0.0, 0.0)
        self.drag_mode = "create"
        self.is_active = True

    def on_drag(self, col: int, row: int, context: ToolContext) -> None:
        layer = context.active_layer
        if not self.is_active or self.drag_mode is None:
            return
        if not self.is_collision_layer(layer) or layer.locked:
            return

        px = float(context.cursor_pixel_x)
        py = float(context.cursor_pixel_y)

        if self.drag_mode == "create":
            if self._drag_start_px is None:
                return
            end_x, end_y = self._snap_point(px, py, context)
            self._create_rect = QRectF(
                min(self._drag_start_px.x(), end_x),
                min(self._drag_start_px.y(), end_y),
                abs(end_x - self._drag_start_px.x()),
                abs(end_y - self._drag_start_px.y()),
            )
            return

        if self.drag_mode == "move" and self._drag_start_px is not None:
            dx = px - self._drag_start_px.x()
            dy = py - self._drag_start_px.y()
            for cid, state in self._initial_states.items():
                collision = layer.get_collision(cid)
                if collision is None:
                    continue
                new_x = state["x"] + dx
                new_y = state["y"] + dy
                if self.snap_to_grid:
                    new_x, new_y = self._snap_point(new_x, new_y, context)
                collision.x = new_x
                collision.y = new_y
            layer.bump_revision()
            return

        if self.drag_mode == "resize" and self.active_handle:
            if len(self.selected_ids) != 1:
                return
            collision = layer.get_collision(self.selected_ids[0])
            state = self._initial_states.get(self.selected_ids[0])
            if collision is None or state is None:
                return
            left = state["x"]
            top = state["y"]
            right = state["x"] + state["width"]
            bottom = state["y"] + state["height"]
            if self.snap_to_grid:
                px, py = self._snap_point(px, py, context)
            handle = self.active_handle
            if "l" in handle:
                left = min(px, right - 1.0)
            else:
                right = max(px, left + 1.0)
            if "t" in handle:
                top = min(py, bottom - 1.0)
            else:
                bottom = max(py, top + 1.0)
            collision.x = left
            collision.y = top
            collision.width = max(1.0, right - left)
            collision.height = max(1.0, bottom - top)
            layer.bump_revision()

    def on_release(self, col: int, row: int, context: ToolContext) -> None:
        layer = context.active_layer
        if not self.is_active:
            return
        drag_mode = self.drag_mode
        if not self.is_collision_layer(layer) or layer.locked:
            self._reset_drag()
            return

        if drag_mode == "create":
            rect = self._create_rect
            self._reset_drag()
            if (
                rect is not None
                and rect.width() >= 1.0
                and rect.height() >= 1.0
            ):
                self.create_collision(
                    context,
                    rect.x(),
                    rect.y(),
                    rect.width(),
                    rect.height(),
                    shape=self.shape,
                )
            return

        if drag_mode in ("move", "resize"):
            initial = dict(self._initial_states)
            selected_ids = list(self.selected_ids)
            self._reset_drag()
            history = context.history_manager
            for cid in selected_ids:
                collision = layer.get_collision(cid)
                before = initial.get(cid)
                if collision is None or before is None:
                    continue
                after = CollisionUpdateCommand.capture(collision)
                if after == before:
                    continue
                description = (
                    tr("collision.command_resize")
                    if drag_mode == "resize"
                    else tr("collision.command_move")
                )
                command = CollisionUpdateCommand(
                    context.project,
                    layer.id,
                    cid,
                    before,
                    after,
                    map_id=context.project.active_map_id,
                    description=description,
                )
                command.execute()
                if history is not None:
                    history.push(command)
            return

        self._reset_drag()

    # ------------------------------------------------------------------
    # Programmatic API (also used by tests and UI actions)
    # ------------------------------------------------------------------
    def create_collision(
        self,
        context: ToolContext,
        x: float,
        y: float,
        width: float,
        height: float,
        *,
        shape: Optional[CollisionShape] = None,
        blocking: bool = True,
        trigger: bool = False,
        interaction_label: str = "",
        properties: Optional[Dict[str, Any]] = None,
    ) -> Optional[CollisionObject]:
        """Creates a collision shape on the active collision layer (undoable)."""
        layer = context.active_layer
        if not self.is_collision_layer(layer) or layer.locked:
            self.last_error = (
                tr("collision.error_layer_locked")
                if self.is_collision_layer(layer)
                else tr("collision.error_requires_layer")
            )
            return None
        collision = CollisionObject(
            x,
            y,
            max(1.0, float(width)),
            max(1.0, float(height)),
            shape=shape or self.shape,
            blocking=blocking,
            trigger=trigger,
            interaction_label=interaction_label,
            properties=properties,
        )
        command = CollisionAddCommand(
            context.project,
            layer.id,
            collision,
            map_id=context.project.active_map_id,
            description=tr("collision.command_add"),
        )
        command.execute()
        if context.history_manager is not None:
            context.history_manager.push(command)
        self.selected_ids = [collision.id]
        return collision

    def update_selected(
        self,
        context: ToolContext,
        **changes: Any,
    ) -> int:
        """Updates properties/geometry of the selected collisions as one step each."""
        layer = context.active_layer
        if not self.is_collision_layer(layer) or layer.locked:
            return 0
        updated = 0
        for collision in self.selected_collisions(layer):
            before = CollisionUpdateCommand.capture(collision)
            after = dict(before)
            after.update(changes)
            normalized_after = CollisionUpdateCommand._normalize_state(after)
            if normalized_after == before:
                continue
            command = CollisionUpdateCommand(
                context.project,
                layer.id,
                collision.id,
                before,
                normalized_after,
                map_id=context.project.active_map_id,
                description=tr("collision.command_update"),
            )
            command.execute()
            if context.history_manager is not None:
                context.history_manager.push(command)
            updated += 1
        return updated

    def delete_selected(self, context: ToolContext) -> int:
        """Deletes all selected collision shapes (each undoable)."""
        layer = context.active_layer
        if not self.is_collision_layer(layer) or layer.locked:
            return 0
        removed = 0
        for cid in list(self.selected_ids):
            collision = layer.get_collision(cid)
            if collision is None:
                continue
            command = CollisionRemoveCommand(
                context.project,
                layer.id,
                collision,
                map_id=context.project.active_map_id,
                description=tr("collision.command_delete"),
            )
            command.execute()
            if context.history_manager is not None:
                context.history_manager.push(command)
            removed += 1
        self.selected_ids.clear()
        self._reset_drag()
        return removed
