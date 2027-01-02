# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import math
from typing import Optional, Tuple, Any
from PyQt6.QtCore import Qt, QRect, QRectF, QPointF, QPoint, pyqtSignal
from PyQt6.QtWidgets import QWidget, QApplication, QMenu
from PyQt6.QtGui import (
    QPainter,
    QColor,
    QPen,
    QBrush,
    QPixmap,
    QWheelEvent,
    QMouseEvent,
    QKeyEvent,
    QPaintEvent,
    QDragEnterEvent,
    QDropEvent,
    QCursor,
    QFocusEvent,
    QRegion,
)

from ..models.project import Project
from ..models.layer import Layer
from ..core.render_engine import RenderEngine, RenderOptions
from ..core.asset_manager import AssetManager
from ..core.history import HistoryManager
from ..core.tools.base import BaseTool, ToolContext
from ..core.tools.brush import BrushTool
from ..core.tools.eraser import EraserTool
from ..core.tools.object_tool import ObjectTool
from ..core.tools.collision_tool import CollisionTool
from ..core.tools.select_tool import StampTool, SelectTool
from ..core.tools.wand import WandTool
from .icons import IconFactory
from .quick_action_menu import QuickActionMenu
from .styles import get_canvas_theme_colors
from ..core.localization import tr


class MapCanvas(QWidget):
    """
    Interactive 2D map viewport supporting smooth zoom, pan,
    left-click tool execution, right-click temporary eraser,
    object transforms, live previews, and robust focus/leave handling.
    """
    cursor_moved = pyqtSignal(int, int)  # col, row
    zoom_changed = pyqtSignal(float)      # zoom factor
    files_dropped = pyqtSignal(list)      # paths of dropped files/folders
    viewport_changed = pyqtSignal()
    quick_tool_requested = pyqtSignal(str)
    object_selected = pyqtSignal(object)
    operation_error = pyqtSignal(str)
    export_selected_tiles_requested = pyqtSignal()
    edit_pixels_requested = pyqtSignal()
    edit_stroke_started = pyqtSignal()
    edit_stroke_finished = pyqtSignal()

    def __init__(
        self,
        project: Project,
        render_engine: RenderEngine,
        asset_manager: AssetManager,
        history_manager: HistoryManager,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.project = project
        self.render_engine = render_engine
        self.asset_manager = asset_manager
        self.history_manager = history_manager
        self._has_visible_animation = False
        self.render_engine.animation_scheduler.tick.connect(self._on_animation_tick)

        self.active_tool: Optional[BaseTool] = None
        self.eraser_tool = EraserTool()
        self.is_right_erasing = False
        self._edit_stroke_active = False

        self.tool_context = ToolContext(
            project=self.project,
            asset_manager=self.asset_manager,
            history_manager=self.history_manager,
            active_layer=self.project.get_active_layer(),
            selected_asset=self.asset_manager.selected_item,
        )

        # Viewport navigation state
        self.zoom: float = 2.0
        self.pan_offset = QPointF(50.0, 50.0)
        self.is_panning = False
        self.space_pressed = False
        self.last_mouse_pos = QPointF()

        # Canvas options
        self.show_grid = True
        self.grid_color = QColor(255, 255, 255, 35)
        self.show_hud = False
        self.show_perf_hud = False
        self.show_checkerboard = True
        self.show_brush_preview = True
        self.show_eraser_preview = True
        self.brush_preview_opacity: float = 0.60
        self.right_click_action: str = "erase"
        self.mouse_wheel_mode: str = "zoom"
        self.zoom_speed: int = 15
        self._is_right_panning = False
        self.cursor_tile_col: int = 0
        self.cursor_tile_row: int = 0
        self.cursor_px_x: float = 0.0
        self.cursor_px_y: float = 0.0
        self._last_emitted_cursor: Tuple[int, int] = (-999999, -999999)
        self._viewport_cache: Optional[QPixmap] = None
        self._viewport_cache_key: Optional[Tuple] = None
        self._viewport_view_sig: Optional[Tuple] = None
        self._viewport_layers_sig: Optional[Tuple] = None
        self._pending_vp_dirty_world: Optional[QRectF] = None
        self._last_drag_tool_cell: Optional[Tuple[int, int]] = None
        self._last_preview_screen_rect: QRect = QRect()
        self._last_hud_screen_rect: QRect = QRect()

        self.quick_menu = QuickActionMenu(self)
        self.quick_menu.tool_selected.connect(self.quick_tool_requested.emit)

        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAcceptDrops(True)

        self.asset_manager.asset_selected.connect(self._on_asset_selected)

    def _begin_edit_stroke(self) -> None:
        if not self._edit_stroke_active:
            self._edit_stroke_active = True
            self.edit_stroke_started.emit()

    def _end_edit_stroke(self) -> None:
        if self._edit_stroke_active:
            self._edit_stroke_active = False
            self.edit_stroke_finished.emit()

    def set_project(self, project: Project) -> None:
        self._end_edit_stroke()
        selection = self._selection_tool()
        if selection:
            selection.cancel(self.tool_context)
            selection.clear_selection(self.tool_context)
        if project is not self.project:
            self.tool_context.clipboard_tiles.clear()
            self.tool_context.clipboard_region = QRegion()
        self.project = project
        self.tool_context.project = project
        self.tool_context.active_layer = project.get_active_layer()
        self._viewport_cache = None
        self._viewport_cache_key = None
        self._viewport_view_sig = None
        self._viewport_layers_sig = None
        self._pending_vp_dirty_world = None
        self._has_visible_animation = False
        self.fit_to_view()
        self.update()

    def set_tool(self, tool: BaseTool) -> None:
        self._end_edit_stroke()
        if self.active_tool and (
            self.active_tool.is_active or (
                self.active_tool is not tool
                and isinstance(self.active_tool, SelectTool)
                and self.active_tool.pasting
            )
        ):
            self.active_tool.cancel(self.tool_context)
        self.active_tool = tool
        if isinstance(tool, SelectTool) and tool.selection_owner is not None:
            layer = self.project.get_active_layer()
            owner = (self.project.active_map_id, layer.id) if layer else None
            if owner != tool.selection_owner:
                tool.clear_selection(self.tool_context)
        if isinstance(tool, SelectTool):
            tool._set_region(tool._region(), self.tool_context)
        elif isinstance(tool, WandTool):
            selection = self._selection_tool()
            if selection:
                selection._set_region(selection._region(), self.tool_context)
                tool.selected_cells = set(self.tool_context.selected_cells)
                tool.selection_rect = selection.selection_rect
            else:
                self.tool_context.selected_cells = set(tool.selected_cells)
        else:
            self.tool_context.selected_cells = set(getattr(tool, "selected_cells", set()))
        self.update()

    def _on_asset_selected(self, item: Any) -> None:
        self.tool_context.selected_asset = item
        if getattr(item, "is_autotile", False) or hasattr(item, "autotile"):
            self.tool_context.brush_settings.selected_autotile = item
        else:
            self.tool_context.brush_settings.selected_autotile = None
        self.update()

    def set_active_layer(self, layer: Optional[Layer]) -> None:
        selection = self._selection_tool()
        if selection:
            owner = selection.selection_owner
            target = (self.project.active_map_id, layer.id) if layer else None
            if owner is not None and owner != target:
                selection.cancel(self.tool_context)
                selection.clear_selection(self.tool_context)
        self.tool_context.active_layer = layer
        self.update()

    def _selection_tool(self) -> Optional[SelectTool]:
        tool = self.tool_context.selection_tool
        if isinstance(tool, SelectTool):
            return tool
        return self.active_tool if isinstance(self.active_tool, SelectTool) else None

    def toggle_grid(self, visible: Optional[bool] = None) -> bool:
        if visible is None:
            self.show_grid = not self.show_grid
        else:
            self.show_grid = visible
        self.update()
        return self.show_grid

    def _on_animation_tick(self) -> None:
        if self.isVisible() and self._has_visible_animation:
            self.update()

    def toggle_animation_preview(self, enabled: Optional[bool] = None) -> bool:
        if enabled is None:
            enabled = not self.render_engine.animation_scheduler.enabled
        self.render_engine.set_animation_preview_enabled(bool(enabled))
        self.update()
        return bool(enabled)

    def fit_to_view(self) -> None:
        w_px, h_px = self.render_engine.get_map_dimensions_px(self.project)
        if w_px <= 0 or h_px <= 0 or self.width() <= 0 or self.height() <= 0:
            return

        margin = 40
        available_w = max(10, self.width() - margin * 2)
        available_h = max(10, self.height() - margin * 2)

        scale_x = available_w / w_px
        scale_y = available_h / h_px
        fit_zoom = min(scale_x, scale_y)

        self.zoom = max(0.25, min(fit_zoom, 4.0))

        cx = (self.width() - w_px * self.zoom) / 2
        cy = (self.height() - h_px * self.zoom) / 2
        self.pan_offset = QPointF(cx, cy)

        self.zoom_changed.emit(self.zoom)
        self.viewport_changed.emit()
        self.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.viewport_changed.emit()

    def center_on_world_pos(self, world_x: float, world_y: float) -> None:
        """Centers viewport on world coordinates."""
        self.pan_offset = QPointF(
            self.width() / 2.0 - world_x * self.zoom,
            self.height() / 2.0 - world_y * self.zoom,
        )
        self.viewport_changed.emit()
        self.update()

    def show_quick_menu(self, global_pos: Optional[QPoint] = None) -> None:
        """Displays quick action radial/grid tool menu."""
        if not global_pos:
            global_pos = QCursor.pos()
        self.quick_menu.show_at(global_pos)

    def pan_to_tile(self, col: int, row: int) -> None:
        """Centers the camera viewport on the given tile coordinates."""
        tw = self.project.tile_width
        th = self.project.tile_height
        px = col * tw + tw / 2
        py = row * th + th / 2
        self.pan_offset = QPointF(self.width() / 2 - px * self.zoom, self.height() / 2 - py * self.zoom)
        self.viewport_changed.emit()
        self.update()

    def set_zoom(self, zoom: float) -> None:
        self.zoom = max(0.1, min(zoom, 32.0))
        self.zoom_changed.emit(self.zoom)
        self.viewport_changed.emit()
        self.update()

    def screen_to_world(self, screen_pos: QPointF) -> QPointF:
        return (screen_pos - self.pan_offset) / self.zoom

    def screen_to_tile(self, screen_pos: QPointF) -> Tuple[int, int]:
        world = self.screen_to_world(screen_pos)
        tw = self.project.tile_width
        th = self.project.tile_height
        col = int(world.x() // tw)
        row = int(world.y() // th)
        return col, row

    def _screen_to_layer_tile(
        self, screen_pos: QPointF, layer: Optional[Layer]
    ) -> Tuple[int, int]:
        world = self.screen_to_world(screen_pos)
        if layer is not None:
            world = world - QPointF(layer.offset_x, layer.offset_y)
        tw = self.project.tile_width
        th = self.project.tile_height
        return int(world.x() // tw), int(world.y() // th)

    def _world_rect_to_screen_rect(self, world_rect: QRectF, pad: int = 4) -> QRect:
        x0 = int(math.floor(self.pan_offset.x() + world_rect.left() * self.zoom)) - pad
        y0 = int(math.floor(self.pan_offset.y() + world_rect.top() * self.zoom)) - pad
        x1 = int(math.ceil(self.pan_offset.x() + world_rect.right() * self.zoom)) + pad
        y1 = int(math.ceil(self.pan_offset.y() + world_rect.bottom() * self.zoom)) + pad
        return QRect(x0, y0, max(1, x1 - x0), max(1, y1 - y0))

    def _estimate_tool_dirty_world_rect(
        self,
        col: int,
        row: int,
        prev_col: Optional[int] = None,
        prev_row: Optional[int] = None,
        extra_margin_tiles: int = 2,
    ) -> QRectF:
        tw = float(getattr(self.project, "tile_width", self.project.tile_size) or self.project.tile_size)
        th = float(getattr(self.project, "tile_height", self.project.tile_size) or self.project.tile_size)
        bs = max(1, int(getattr(self.tool_context.brush_settings, "brush_size", 1)))
        sel = self.tool_context.selected_asset
        sel_w = int(getattr(sel, "cols_count", 1) or 1) if sel is not None else 1
        sel_h = int(getattr(sel, "rows_count", 1) or 1) if sel is not None else 1
        span_x = max(bs, sel_w) + extra_margin_tiles
        span_y = max(bs, sel_h) + extra_margin_tiles
        c_min = min(col, prev_col) if prev_col is not None else col
        c_max = max(col, prev_col) if prev_col is not None else col
        r_min = min(row, prev_row) if prev_row is not None else row
        r_max = max(row, prev_row) if prev_row is not None else row
        layer = self.project.get_active_layer()
        off_x = float(layer.offset_x) if layer is not None else 0.0
        off_y = float(layer.offset_y) if layer is not None else 0.0
        return QRectF(
            off_x + (c_min - span_x) * tw,
            off_y + (r_min - span_y) * th,
            (c_max - c_min + 1 + span_x * 2) * tw,
            (r_max - r_min + 1 + span_y * 2) * th,
        )

    def _queue_vp_dirty_world(self, world_rect: QRectF) -> None:
        if self._pending_vp_dirty_world is None:
            self._pending_vp_dirty_world = QRectF(world_rect)
        else:
            self._pending_vp_dirty_world = self._pending_vp_dirty_world.united(world_rect)

    def _build_viewport_cache_key(
        self,
        theme_index: int,
        grid_color: QColor,
        dpr: float,
    ) -> Tuple[Tuple, Tuple]:
        proj = self.project
        layers_sig = tuple(
            (
                layer.id,
                proj.get_effective_visible(layer),
                proj.get_effective_opacity(layer),
                layer.offset_x,
                layer.offset_y,
                layer.blend_mode,
                layer.revision,
                len(layer.objects),
                len(layer.collisions),
            )
            for layer in proj.layers
            if not layer.is_group
        )
        view_sig = (
            self.width(),
            self.height(),
            round(dpr, 3),
            round(self.pan_offset.x(), 2),
            round(self.pan_offset.y(), 2),
            round(self.zoom, 6),
            theme_index,
            self.show_grid,
            self.show_checkerboard,
            grid_color.rgba() if self.show_grid else 0,
            proj.active_map_id,
            proj.map_width,
            proj.map_height,
            proj.tile_width,
            proj.tile_height,
            proj.background_color,
            proj.is_bg_transparent,
            proj.isolated_layer_id,
            getattr(self.asset_manager, "cache_generation", 0),
            self.render_engine._chunk_generation,
        )
        return view_sig, layers_sig

    def _can_patch_viewport_cache(self, view_sig: Tuple, layers_sig: Tuple) -> bool:
        if (
            self._viewport_cache is None
            or self._viewport_view_sig != view_sig
            or self._viewport_layers_sig is None
            or self._pending_vp_dirty_world is None
            or len(layers_sig) != len(self._viewport_layers_sig)
        ):
            return False
        # Allow in-place patch when only layer tile revisions changed (not visibility/opacity/offsets/objects)
        changed = 0
        for old_l, new_l in zip(self._viewport_layers_sig, layers_sig):
            if old_l == new_l:
                continue
            if old_l[:6] != new_l[:6] or old_l[7:] != new_l[7:]:
                return False
            changed += 1
        return changed >= 1

    def paintEvent(self, event: QPaintEvent) -> None:
        dirty_rect = event.rect()
        if dirty_rect.isEmpty():
            return
        painter = QPainter(self)
        painter.setClipRect(dirty_rect)
        app = QApplication.instance()
        theme_index = int(app.property("theme_index") or 0) if app else 0
        theme_colors = get_canvas_theme_colors(theme_index)
        bg_qcolor = QColor(theme_colors["background"])
        grid_qcolor = self._theme_grid_color(theme_colors["grid"])

        previews = []
        effective_tool = self.eraser_tool if self.is_right_erasing else self.active_tool
        selection_tool = (
            self._selection_tool() if isinstance(effective_tool, (SelectTool, WandTool)) else None
        )
        if effective_tool and self.underMouse() and not self.is_right_erasing and self.show_brush_preview:
            previews = effective_tool.get_preview_items(self.tool_context)

        sel_rect = selection_tool.selection_rect if selection_tool else getattr(effective_tool, "selection_rect", None)
        sel_region = (
            self.tool_context.clipboard_region.translated(self.tool_context.cursor_col, self.tool_context.cursor_row)
            if selection_tool and selection_tool.pasting
            else selection_tool._region().translated(*selection_tool.move_preview)
            if selection_tool and selection_tool.moving_selection
            else selection_tool._region() if selection_tool else None
        )
        sel_cells = (
            list(self.tool_context.selected_cells)
            if self.tool_context.selected_cells and not (sel_region and not sel_region.isEmpty())
            else None
        )

        collision_tool = (
            effective_tool if isinstance(effective_tool, CollisionTool) else None
        )
        selected_collision_ids = (
            list(collision_tool.selected_ids) if collision_tool is not None else []
        )
        collision_preview = None
        if collision_tool is not None and not self.is_right_erasing:
            preview_rect = collision_tool.preview_rect()
            if preview_rect is not None:
                active_layer = self.tool_context.active_layer or self.project.get_active_layer()
                off_x = float(active_layer.offset_x) if active_layer is not None else 0.0
                off_y = float(active_layer.offset_y) if active_layer is not None else 0.0
                collision_preview = {
                    "x": preview_rect.x() + off_x,
                    "y": preview_rect.y() + off_y,
                    "width": preview_rect.width(),
                    "height": preview_rect.height(),
                    "shape": collision_tool.shape.value,
                    "blocking": True,
                    "trigger": False,
                }

        overlay_options = RenderOptions(
            show_grid=False,
            show_selection=True,
            selection_rect=sel_rect,
            selection_cells=sel_cells,
            selection_region=sel_region,
            selected_object_ids=self.tool_context.selected_object_ids,
            selected_collision_ids=selected_collision_ids,
            collision_preview=collision_preview,
            preview_items=previews,
            preview_opacity=self.brush_preview_opacity,
            render_checkerboard=False,
        )

        top_left = self.screen_to_world(QPointF(0, 0))
        bot_right = self.screen_to_world(QPointF(self.width(), self.height()))
        clip_rect = QRectF(top_left, bot_right)

        dpr = self.devicePixelRatioF()
        can_use_vp_cache = (
            not self._has_visible_animation
            and self.width() > 0
            and self.height() > 0
            and self.render_engine.chunk_caching_enabled
        )

        if can_use_vp_cache:
            view_sig, layers_sig = self._build_viewport_cache_key(theme_index, grid_qcolor, dpr)
            vp_key = (view_sig, layers_sig)
            if self._viewport_cache is None or self._viewport_cache_key != vp_key:
                pw = max(1, int(round(self.width() * dpr)))
                ph = max(1, int(round(self.height() * dpr)))
                static_opts = RenderOptions(
                    show_grid=self.show_grid,
                    grid_color=grid_qcolor,
                    show_selection=False,
                    preview_items=[],
                    render_checkerboard=self.show_checkerboard,
                )
                if (
                    self._viewport_cache is not None
                    and self._viewport_cache.width() == pw
                    and self._viewport_cache.height() == ph
                    and self._can_patch_viewport_cache(view_sig, layers_sig)
                ):
                    # Fast in-place dirty patch: re-render ONLY the modified world region!
                    dirty_world = self._pending_vp_dirty_world.intersected(clip_rect)
                    self._pending_vp_dirty_world = None
                    if not dirty_world.isEmpty():
                        dirty_screen = self._world_rect_to_screen_rect(dirty_world, pad=3).intersected(self.rect())
                        if not dirty_screen.isEmpty():
                            vp_painter = QPainter(self._viewport_cache)
                            try:
                                vp_painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
                                vp_painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
                                vp_painter.setClipRect(dirty_screen)
                                vp_painter.fillRect(dirty_screen, bg_qcolor)
                                vp_painter.translate(self.pan_offset)
                                vp_painter.scale(self.zoom, self.zoom)
                                patch_world = QRectF(
                                    self.screen_to_world(QPointF(dirty_screen.left(), dirty_screen.top())),
                                    self.screen_to_world(QPointF(dirty_screen.right() + 1, dirty_screen.bottom() + 1)),
                                )
                                self.render_engine.render(
                                    vp_painter, self.project, static_opts, clip_rect=patch_world
                                )
                            finally:
                                vp_painter.end()
                else:
                    self._pending_vp_dirty_world = None
                    if (
                        self._viewport_cache is None
                        or self._viewport_cache.width() != pw
                        or self._viewport_cache.height() != ph
                    ):
                        self._viewport_cache = QPixmap(pw, ph)
                        self._viewport_cache.setDevicePixelRatio(dpr)
                    self._viewport_cache.fill(bg_qcolor)
                    vp_painter = QPainter(self._viewport_cache)
                    try:
                        vp_painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
                        vp_painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
                        vp_painter.translate(self.pan_offset)
                        vp_painter.scale(self.zoom, self.zoom)
                        self.render_engine.render(
                            vp_painter, self.project, static_opts, clip_rect=clip_rect
                        )
                    finally:
                        vp_painter.end()
                self._has_visible_animation = self.render_engine.rendered_animation
                if self._has_visible_animation:
                    self._viewport_cache_key = None
                    self._viewport_view_sig = None
                    self._viewport_layers_sig = None
                else:
                    self._viewport_cache_key = vp_key
                    self._viewport_view_sig = view_sig
                    self._viewport_layers_sig = layers_sig

            # Blit ONLY the dirty_rect slice from _viewport_cache (critical for Windows 125-200% DPI!)
            if dirty_rect == self.rect():
                painter.drawPixmap(0, 0, self._viewport_cache)
            else:
                src_dirty = QRectF(
                    dirty_rect.x() * dpr,
                    dirty_rect.y() * dpr,
                    dirty_rect.width() * dpr,
                    dirty_rect.height() * dpr,
                )
                painter.drawPixmap(QRectF(dirty_rect), self._viewport_cache, src_dirty)
            painter.save()
            painter.translate(self.pan_offset)
            painter.scale(self.zoom, self.zoom)
            self.render_engine.render_overlays(painter, self.project, overlay_options)
        else:
            self._viewport_cache_key = None
            self._viewport_view_sig = None
            self._viewport_layers_sig = None
            self._pending_vp_dirty_world = None
            painter.fillRect(dirty_rect, bg_qcolor)
            painter.save()
            painter.translate(self.pan_offset)
            painter.scale(self.zoom, self.zoom)
            full_options = RenderOptions(
                show_grid=self.show_grid,
                grid_color=grid_qcolor,
                show_selection=True,
                selection_rect=sel_rect,
                selection_cells=sel_cells,
                selection_region=sel_region,
                selected_object_ids=self.tool_context.selected_object_ids,
                selected_collision_ids=selected_collision_ids,
                collision_preview=collision_preview,
                preview_items=previews,
                preview_opacity=self.brush_preview_opacity,
                render_checkerboard=self.show_checkerboard,
            )
            self.render_engine.render(painter, self.project, full_options, clip_rect=clip_rect)
            self._has_visible_animation = self.render_engine.rendered_animation

        # Draw crisp stamp footprint outline (valid accent / invalid warning)
        if (
            isinstance(effective_tool, StampTool)
            and self.underMouse()
            and not self.is_right_erasing
            and effective_tool.last_preview_rect is not None
        ):
            r = effective_tool.last_preview_rect
            tw = self.project.tile_width
            th = self.project.tile_height
            rect_px = QRectF(r.left() * tw, r.top() * th, r.width() * tw, r.height() * th)
            if effective_tool.last_validation_ok:
                pen_color = QColor(theme_colors.get("accent_hover", theme_colors.get("selection_border", "#b7f38a")))
                fill_color = QColor(pen_color)
                fill_color.setAlpha(26)
            else:
                pen_color = QColor("#ef4444")
                fill_color = QColor(239, 68, 68, 45)
            painter.fillRect(rect_px, fill_color)
            pen = QPen(pen_color)
            pen.setWidthF(max(1.0, 2.0 / max(0.25, self.zoom)))
            painter.setPen(pen)
            painter.drawRect(rect_px)

        # Draw dynamic eraser footprint preview (exact match with EraserTool._erase_at)
        if isinstance(effective_tool, EraserTool) and self.underMouse() and self.show_eraser_preview:
            self.tool_context.active_layer = self.project.get_active_layer()
            eraser_cells = effective_tool.get_footprint_cells(
                self.tool_context.cursor_col,
                self.tool_context.cursor_row,
                self.tool_context,
            )
            if eraser_cells:
                layer = self.tool_context.active_layer
                off_x = float(layer.offset_x) if layer is not None else 0.0
                off_y = float(layer.offset_y) if layer is not None else 0.0
                tw = float(getattr(self.project, "tile_width", self.project.tile_size) or self.project.tile_size)
                th = float(getattr(self.project, "tile_height", self.project.tile_size) or self.project.tile_size)

                min_c = min(c for c, _ in eraser_cells)
                max_c = max(c for c, _ in eraser_cells)
                min_r = min(r for _, r in eraser_cells)
                max_r = max(r for _, r in eraser_cells)

                rect_px = QRectF(
                    off_x + min_c * tw,
                    off_y + min_r * th,
                    (max_c - min_c + 1) * tw,
                    (max_r - min_r + 1) * th,
                )

                # Soft semi-transparent red fill preserving underlying tile visibility
                painter.fillRect(rect_px, QColor(239, 68, 68, 46))

                # Subtle inner cell dividers for multi-tile erasers (helpful when grid is hidden)
                z_scale = max(0.25, self.zoom)
                if len(eraser_cells) > 1:
                    sub_pen = QPen(QColor(239, 68, 68, 90))
                    sub_pen.setWidthF(max(0.75, 1.0 / z_scale))
                    painter.setPen(sub_pen)
                    for c in range(min_c + 1, max_c + 1):
                        x = off_x + c * tw
                        painter.drawLine(QPointF(x, rect_px.top()), QPointF(x, rect_px.bottom()))
                    for r in range(min_r + 1, max_r + 1):
                        y = off_y + r * th
                        painter.drawLine(QPointF(rect_px.left(), y), QPointF(rect_px.right(), y))

                # High-contrast dual stroke (dark halo + bright red outline) readable on light & dark maps
                halo_pen = QPen(QColor(0, 0, 0, 150))
                halo_pen.setWidthF(max(1.5, 3.0 / z_scale))
                painter.setPen(halo_pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(rect_px)

                border_pen = QPen(QColor(239, 68, 68, 240))
                border_pen.setWidthF(max(1.0, 1.75 / z_scale))
                painter.setPen(border_pen)
                painter.drawRect(rect_px)

        painter.restore()

        # TASK-203: Floating HUD Overlay
        if self.show_hud:
            hud_text = f"Tile: ({self.cursor_tile_col}, {self.cursor_tile_row})  |  Pos: ({int(self.cursor_px_x)}, {int(self.cursor_px_y)})  |  Zoom: {int(self.zoom * 100)}%"
            painter.save()
            font = painter.font()
            font.setPointSize(9)
            font.setFamily("Consolas")
            painter.setFont(font)
            fm = painter.fontMetrics()
            text_w = fm.horizontalAdvance(hud_text)
            text_h = fm.height()
            pad_x, pad_y = 12, 6
            box_w = text_w + pad_x * 2
            box_h = text_h + pad_y * 2
            box_x = self.width() - box_w - 14
            box_y = self.height() - box_h - 14
            hud_rect = QRectF(box_x, box_y, box_w, box_h)
            self._last_hud_screen_rect = QRect(
                int(box_x) - 3, int(box_y) - 3, int(box_w) + 6, int(box_h) + 6
            )

            painter.setPen(QPen(QColor(theme_colors["hud_border"]), 1))
            hud_background = QColor(theme_colors["hud_background"])
            hud_background.setAlpha(215)
            painter.setBrush(QBrush(hud_background))
            painter.drawRoundedRect(hud_rect, 6, 6)

            painter.setPen(QColor(theme_colors["hud_text"]))
            painter.drawText(hud_rect, Qt.AlignmentFlag.AlignCenter, hud_text)
            painter.restore()

        # Optional Performance Monitor HUD (off by default)
        if self.show_perf_hud:
            from ..core.native_bridge import get_native_status
            metrics = self.render_engine.metrics
            cache = self.render_engine.get_cache_stats()
            nst = get_native_status()
            core_str = (
                f"Rust v{nst['version']} ({nst['rayon_threads']}T)"
                if nst["active"]
                else "Python fallback"
            )
            perf_text = (
                f"Frame: {metrics.last_render_ms:.2f} ms ({metrics.estimated_fps:.0f} FPS)"
                f"  |  RAM: {metrics.process_memory_mb():.0f} MB"
                f"  |  Chunks: {cache['chunk_count']} ({cache['chunk_hit_rate_pct']:.0f}% hit)"
                f"  |  Core: {core_str}"
            )
            painter.save()
            font = painter.font()
            font.setPointSize(9)
            font.setFamily("Consolas")
            painter.setFont(font)
            fm = painter.fontMetrics()
            text_w = fm.horizontalAdvance(perf_text)
            text_h = fm.height()
            pad_x, pad_y = 12, 6
            box_w = text_w + pad_x * 2
            box_h = text_h + pad_y * 2
            box_x = self.width() - box_w - 14
            box_y = 14
            perf_rect = QRectF(box_x, box_y, box_w, box_h)

            painter.setPen(QPen(QColor(theme_colors["hud_border"]), 1))
            hud_background = QColor(theme_colors["hud_background"])
            hud_background.setAlpha(215)
            painter.setBrush(QBrush(hud_background))
            painter.drawRoundedRect(perf_rect, 6, 6)

            painter.setPen(QColor(theme_colors["hud_text"]))
            painter.drawText(perf_rect, Qt.AlignmentFlag.AlignCenter, perf_text)
            painter.restore()

    def _theme_grid_color(self, theme_color: tuple[int, int, int, int]) -> QColor:
        color = QColor(*theme_color)
        color.setAlpha(
            min(255, round(color.alpha() * self.grid_color.alpha() / 89))
        )
        return color

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta_y = event.angleDelta().y()
        delta_x = event.angleDelta().x()
        if delta_y == 0 and delta_x == 0:
            return

        modifiers = event.modifiers()
        wants_scroll = (
            self.mouse_wheel_mode == "scroll"
            and not (modifiers & Qt.KeyboardModifier.ControlModifier)
        )
        if wants_scroll:
            step = 48.0
            if modifiers & Qt.KeyboardModifier.ShiftModifier:
                dx = (delta_y / 120.0) * step
                dy = 0.0
            else:
                dx = (delta_x / 120.0) * step
                dy = (delta_y / 120.0) * step
            self.pan_offset += QPointF(dx, dy)
            self.viewport_changed.emit()
            self.update()
            event.accept()
            return

        delta = delta_y if delta_y != 0 else delta_x
        step_factor = 1.0 + max(5, min(50, int(self.zoom_speed))) / 100.0
        factor = step_factor if delta > 0 else (1.0 / step_factor)
        old_zoom = self.zoom
        new_zoom = max(0.1, min(self.zoom * factor, 32.0))
        if new_zoom == old_zoom:
            return

        mouse_pos = event.position()
        world_before = self.screen_to_world(mouse_pos)

        self.zoom = new_zoom
        world_after = self.screen_to_world(mouse_pos)
        self.pan_offset += (world_after - world_before) * self.zoom

        self.zoom_changed.emit(self.zoom)
        self.viewport_changed.emit()
        self.update()
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        self.last_mouse_pos = pos

        # Alt + Right Click: Quick Action Menu (TASK-204)
        if event.button() == Qt.MouseButton.RightButton and (event.modifiers() & Qt.KeyboardModifier.AltModifier):
            self.show_quick_menu(event.globalPosition().toPoint())
            event.accept()
            return

        # Pan on Middle Click or Space + Left Click
        if (
            event.button() == Qt.MouseButton.MiddleButton
            or (event.button() == Qt.MouseButton.LeftButton and self.space_pressed)
        ):
            self.is_panning = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return

        # Update cursor coordinates accurately
        self.tool_context.active_layer = self.project.get_active_layer()
        layer = self.tool_context.active_layer

        world = self.screen_to_world(pos)
        col, row = self.screen_to_tile(pos)
        tool_col, tool_row = self._screen_to_layer_tile(pos, layer)
        self.cursor_tile_col = col
        self.cursor_tile_row = row
        self.cursor_px_x = world.x()
        self.cursor_px_y = world.y()
        self.tool_context.cursor_col = tool_col
        self.tool_context.cursor_row = tool_row
        self.tool_context.cursor_pixel_x = world.x() - (layer.offset_x if layer else 0)
        self.tool_context.cursor_pixel_y = world.y() - (layer.offset_y if layer else 0)

        # Right Click: Configurable action (erase / eyedropper / pan)
        if event.button() == Qt.MouseButton.RightButton:
            if isinstance(self.active_tool, (SelectTool, WandTool)):
                selection = self._selection_tool()
                if selection and selection._region().contains(QPoint(col, row)):
                    self._selection_context_menu(event.globalPosition().toPoint())
                event.accept()
                return
            if self.right_click_action == "pan":
                self.is_panning = True
                self._is_right_panning = True
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                event.accept()
                return
            if self.right_click_action == "eyedropper":
                from ..core.tools import EyedropperTool
                eyedropper = EyedropperTool()
                eyedropper.on_press(tool_col, tool_row, self.tool_context)
                event.accept()
                return
            if not layer or layer.locked or not self.project.get_effective_visible(layer):
                event.accept()
                return
            self.is_right_erasing = True
            self._last_drag_tool_cell = (tool_col, tool_row)
            self._begin_edit_stroke()
            self.eraser_tool.on_press(tool_col, tool_row, self.tool_context)
            dirty_w = self._estimate_tool_dirty_world_rect(tool_col, tool_row)
            self._queue_vp_dirty_world(dirty_w)
            self.update(self._world_rect_to_screen_rect(dirty_w).intersected(self.rect()))
            event.accept()
            return

        # Left Click: Standard Tool execution
        if event.button() == Qt.MouseButton.LeftButton:
            if self.active_tool:
                self.tool_context.selection_modifiers = event.modifiers()
                self._last_drag_tool_cell = (tool_col, tool_row)
                self._begin_edit_stroke()
                self.active_tool.on_press(tool_col, tool_row, self.tool_context)
                if not self.active_tool.is_active:
                    # One-shot tool (e.g. FillTool, WandTool, Eyedropper): end stroke immediately
                    self._end_edit_stroke()
                    self._last_drag_tool_cell = None
                if isinstance(self.active_tool, SelectTool) and self.active_tool.last_error:
                    self.operation_error.emit(tr(self.active_tool.last_error))
                    self.active_tool.last_error = ""
                if isinstance(self.active_tool, ObjectTool):
                    selected = (
                        layer.get_object(self.active_tool.selected_ids[0])
                        if layer and self.active_tool.selected_ids
                        else None
                    )
                    self.object_selected.emit(selected)
                if isinstance(self.active_tool, CollisionTool):
                    if self.active_tool.last_error:
                        self.operation_error.emit(self.active_tool.last_error)
                        self.active_tool.last_error = ""
                    selected = (
                        layer.get_collision(self.active_tool.selected_ids[0])
                        if layer and self.active_tool.selected_ids
                        else None
                    )
                    self.object_selected.emit(selected)
                if isinstance(self.active_tool, (BrushTool, EraserTool)):
                    dirty_w = self._estimate_tool_dirty_world_rect(tool_col, tool_row)
                    self._queue_vp_dirty_world(dirty_w)
                    self.update(self._world_rect_to_screen_rect(dirty_w).intersected(self.rect()))
                else:
                    self.update()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        world = self.screen_to_world(pos)
        col, row = self.screen_to_tile(pos)
        layer = self.project.get_active_layer()
        tool_col, tool_row = self._screen_to_layer_tile(pos, layer)
        prev_cursor_tile = (self.cursor_tile_col, self.cursor_tile_row)
        self.tool_context.active_layer = layer
        self.tool_context.cursor_col = tool_col
        self.tool_context.cursor_row = tool_row
        self.tool_context.cursor_pixel_x = world.x() - (layer.offset_x if layer else 0)
        self.tool_context.cursor_pixel_y = world.y() - (layer.offset_y if layer else 0)

        self.cursor_tile_col = col
        self.cursor_tile_row = row
        self.cursor_px_x = world.x()
        self.cursor_px_y = world.y()
        cell_changed = (col, row) != prev_cursor_tile
        if (col, row) != self._last_emitted_cursor:
            self._last_emitted_cursor = (col, row)
            self.cursor_moved.emit(col, row)

        if self.is_panning:
            diff = pos - self.last_mouse_pos
            self.pan_offset += diff
            self.last_mouse_pos = pos
            self.viewport_changed.emit()
            self.update()
            event.accept()
            return

        # Right Mouse Drag Erasing (deduplicate 500-1000 Hz intra-cell mouse events!)
        if self.is_right_erasing and (event.buttons() & Qt.MouseButton.RightButton):
            if (tool_col, tool_row) != self._last_drag_tool_cell:
                prev_dc = self._last_drag_tool_cell
                self._last_drag_tool_cell = (tool_col, tool_row)
                self.eraser_tool.on_drag(tool_col, tool_row, self.tool_context)
                dirty_w = self._estimate_tool_dirty_world_rect(
                    tool_col, tool_row, prev_dc[0] if prev_dc else None, prev_dc[1] if prev_dc else None
                )
                self._queue_vp_dirty_world(dirty_w)
                region = QRegion(self._world_rect_to_screen_rect(dirty_w))
                if not self._last_preview_screen_rect.isEmpty():
                    region = region.united(self._last_preview_screen_rect)
                if self.show_hud and not self._last_hud_screen_rect.isEmpty():
                    region = region.united(self._last_hud_screen_rect)
                self._last_preview_screen_rect = self._world_rect_to_screen_rect(dirty_w)
                self.update(region.intersected(QRegion(self.rect())))
            event.accept()
            return

        # Left Mouse Drag Tool
        if event.buttons() & Qt.MouseButton.LeftButton:
            if self.active_tool and self.active_tool.is_active:
                if isinstance(self.active_tool, (BrushTool, EraserTool)):
                    if (tool_col, tool_row) != self._last_drag_tool_cell:
                        prev_dc = self._last_drag_tool_cell
                        self._last_drag_tool_cell = (tool_col, tool_row)
                        self.active_tool.on_drag(tool_col, tool_row, self.tool_context)
                        dirty_w = self._estimate_tool_dirty_world_rect(
                            tool_col, tool_row, prev_dc[0] if prev_dc else None, prev_dc[1] if prev_dc else None
                        )
                        self._queue_vp_dirty_world(dirty_w)
                        region = QRegion(self._world_rect_to_screen_rect(dirty_w))
                        if not self._last_preview_screen_rect.isEmpty():
                            region = region.united(self._last_preview_screen_rect)
                        if self.show_hud and not self._last_hud_screen_rect.isEmpty():
                            region = region.united(self._last_hud_screen_rect)
                        self._last_preview_screen_rect = self._world_rect_to_screen_rect(dirty_w)
                        self.update(region.intersected(QRegion(self.rect())))
                else:
                    self.active_tool.on_drag(tool_col, tool_row, self.tool_context)
                    self.update()
            event.accept()
        else:
            # Hover: use dirty-region repaint instead of full-viewport flush!
            if isinstance(self.active_tool, (ObjectTool, SelectTool)):
                self.update()
            elif cell_changed:
                new_prev_r = self._world_rect_to_screen_rect(
                    self._estimate_tool_dirty_world_rect(tool_col, tool_row, extra_margin_tiles=1), pad=6
                )
                region = QRegion(new_prev_r)
                if not self._last_preview_screen_rect.isEmpty():
                    region = region.united(self._last_preview_screen_rect)
                if self.show_hud and not self._last_hud_screen_rect.isEmpty():
                    region = region.united(self._last_hud_screen_rect)
                self._last_preview_screen_rect = new_prev_r
                clipped = region.intersected(QRegion(self.rect()))
                if not clipped.isEmpty():
                    self.update(clipped)
            elif self.show_hud and not self._last_hud_screen_rect.isEmpty():
                self.update(self._last_hud_screen_rect.intersected(self.rect()))

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        world = self.screen_to_world(pos)
        col, row = self.screen_to_tile(pos)
        layer = self.project.get_active_layer()
        tool_col, tool_row = self._screen_to_layer_tile(pos, layer)
        self.tool_context.active_layer = layer
        self.tool_context.cursor_col = tool_col
        self.tool_context.cursor_row = tool_row
        self.tool_context.cursor_pixel_x = world.x() - (layer.offset_x if layer else 0)
        self.tool_context.cursor_pixel_y = world.y() - (layer.offset_y if layer else 0)

        if event.button() in [Qt.MouseButton.MiddleButton, Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton] and self.is_panning:
            self.is_panning = False
            self._is_right_panning = False
            self.setCursor(Qt.CursorShape.OpenHandCursor if self.space_pressed else Qt.CursorShape.ArrowCursor)
            event.accept()
            return

        # Right Click Release: End Eraser and restore previous tool automatically!
        if event.button() == Qt.MouseButton.RightButton and self.is_right_erasing:
            self.is_right_erasing = False
            self._last_drag_tool_cell = None
            self.eraser_tool.on_release(tool_col, tool_row, self.tool_context)
            self._end_edit_stroke()
            self.update()
            event.accept()
            return

        # Left Click Release: Tool commit
        if event.button() == Qt.MouseButton.LeftButton:
            self._last_drag_tool_cell = None
            if self.active_tool and self.active_tool.is_active:
                self.active_tool.on_release(tool_col, tool_row, self.tool_context)
                if isinstance(self.active_tool, SelectTool) and self.active_tool.last_error:
                    self.operation_error.emit(tr(self.active_tool.last_error))
                    self.active_tool.last_error = ""
                if isinstance(self.active_tool, CollisionTool):
                    if self.active_tool.last_error:
                        self.operation_error.emit(self.active_tool.last_error)
                        self.active_tool.last_error = ""
                    layer_after = self.project.get_active_layer()
                    selected = (
                        layer_after.get_collision(self.active_tool.selected_ids[0])
                        if layer_after and self.active_tool.selected_ids
                        else None
                    )
                    self.object_selected.emit(selected)
                self.update()
            self._end_edit_stroke()
            event.accept()

    def contextMenuEvent(self, event) -> None:
        # Suppress context menu so Right Click erases seamlessly without popup
        event.accept()

    def _selection_context_menu(self, pos: QPoint) -> None:
        tool = self._selection_tool()
        if tool is None:
            return
        context = self.tool_context
        editable = tool._valid_layer(context, edit=True)
        menu = QMenu(self)
        copy = menu.addAction(tr("selection.copy"))
        cut = menu.addAction(tr("selection.cut"))
        paste = menu.addAction(tr("selection.paste"))
        duplicate = menu.addAction(tr("selection.duplicate"))
        delete = menu.addAction(tr("selection.delete"))
        fill = menu.addAction(tr("selection.fill"))
        menu.addSeparator()
        edit_pixels = menu.addAction(
            IconFactory.get_icon("pixel-editor", 16), tr("selection.edit_pixels")
        )
        export_tiles = menu.addAction(
            IconFactory.get_icon("export-zip", 16), tr("selection.export_tiles")
        )
        menu.addSeparator()
        all_cells = menu.addAction(tr("selection.all"))
        contents = menu.addAction(tr("selection.contents"))
        invert = menu.addAction(tr("selection.invert"))
        clear = menu.addAction(tr("selection.clear"))
        has_selection = bool(tool._selected_cells())
        copy.setEnabled(tool._valid_layer(context))
        cut.setEnabled(editable)
        delete.setEnabled(editable)
        duplicate.setEnabled(editable)
        fill.setEnabled(editable and bool(
            context.selected_asset or (context.asset_manager and context.asset_manager.selected_item)
        ))
        paste.setEnabled(editable and (not context.clipboard_region.isEmpty() or bool(context.clipboard_tiles)))
        edit_pixels.setEnabled(has_selection)
        export_tiles.setEnabled(has_selection)
        action = menu.exec(pos)
        if action == copy:
            tool.copy_selection(context)
        elif action == cut:
            tool.cut_selection(context)
        elif action == paste:
            if not isinstance(self.active_tool, SelectTool):
                self.quick_tool_requested.emit("select")
            tool.start_paste(context)
        elif action == duplicate:
            tool.copy_selection(context)
            if not isinstance(self.active_tool, SelectTool):
                self.quick_tool_requested.emit("select")
            tool.start_paste(context)
        elif action == delete:
            tool.delete_selection(context)
        elif action == fill:
            if not tool.fill_selection(context):
                self.operation_error.emit(tr("selection.invalid_fill"))
        elif action == edit_pixels:
            self.edit_pixels_requested.emit()
        elif action == export_tiles:
            self.export_selected_tiles_requested.emit()
        elif action == all_cells:
            tool.select_all(context)
        elif action == contents:
            tool.select_layer_contents(context)
        elif action == invert:
            tool.invert_selection(context)
        elif action == clear:
            tool.clear_selection(context)
        self.update()

    def focusOutEvent(self, event: QFocusEvent) -> None:
        # Prevent eraser or panning from being stuck when window loses focus
        if self.active_tool and (
            self.active_tool.is_active
            or (isinstance(self.active_tool, SelectTool) and self.active_tool.pasting)
        ):
            self.active_tool.cancel(self.tool_context)
            self.update()
        if self.is_right_erasing:
            self.is_right_erasing = False
            self.eraser_tool.on_release(self.tool_context.cursor_col, self.tool_context.cursor_row, self.tool_context)
            self.update()
        if self.is_panning:
            self.is_panning = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
        self.space_pressed = False
        self._end_edit_stroke()
        super().focusOutEvent(event)

    def leaveEvent(self, event) -> None:
        # Check if right button was released outside the window
        if not (QApplication.mouseButtons() & (Qt.MouseButton.LeftButton | Qt.MouseButton.MiddleButton | Qt.MouseButton.RightButton)):
            if self.active_tool and self.active_tool.is_active:
                self.active_tool.cancel(self.tool_context)
                self.update()
            self.is_panning = False
            self.is_right_erasing = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self._end_edit_stroke()
        if self.is_right_erasing and not (QApplication.mouseButtons() & Qt.MouseButton.RightButton):
            self.is_right_erasing = False
            self.eraser_tool.on_release(self.tool_context.cursor_col, self.tool_context.cursor_row, self.tool_context)
            self._end_edit_stroke()
        self.update()
        super().leaveEvent(event)

    def _flip_horizontal(self) -> None:
        if isinstance(self.active_tool, ObjectTool):
            self.active_tool.flip_selected(horizontal=True, context=self.tool_context)
        elif isinstance(self.active_tool, SelectTool):
            if self.active_tool._selected_cells():
                self.active_tool.flip_selection_horizontal(self.tool_context)
        elif isinstance(self.active_tool, StampTool):
            self.active_tool.flip_h(self.tool_context)
            win = self.window()
            if hasattr(win, "_refresh_context_tool_bar"):
                win._refresh_context_tool_bar("stamp")
        elif not isinstance(self.active_tool, WandTool):
            win = self.window()
            if hasattr(win, "brush_options") and hasattr(win.brush_options, "chk_flip_h"):
                win.brush_options.chk_flip_h.toggle()
            else:
                self.tool_context.brush_settings.toggle_flip_horizontal()
        self.update()

    def _flip_vertical(self) -> None:
        if isinstance(self.active_tool, ObjectTool):
            self.active_tool.flip_selected(horizontal=False, context=self.tool_context)
        elif isinstance(self.active_tool, SelectTool):
            if self.active_tool._selected_cells():
                self.active_tool.flip_selection_vertical(self.tool_context)
        elif isinstance(self.active_tool, StampTool):
            self.active_tool.flip_v(self.tool_context)
            win = self.window()
            if hasattr(win, "_refresh_context_tool_bar"):
                win._refresh_context_tool_bar("stamp")
        elif not isinstance(self.active_tool, WandTool):
            win = self.window()
            if hasattr(win, "brush_options") and hasattr(win.brush_options, "chk_flip_v"):
                win.brush_options.chk_flip_v.toggle()
            else:
                self.tool_context.brush_settings.toggle_flip_vertical()
        self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        ctrl_alt_meta = (
            Qt.KeyboardModifier.ControlModifier
            | Qt.KeyboardModifier.AltModifier
            | Qt.KeyboardModifier.MetaModifier
        )
        if event.key() == Qt.Key.Key_Escape:
            selection_tool = (
                self._selection_tool()
                if isinstance(self.active_tool, (SelectTool, WandTool))
                else None
            )
            selection_gesture_active = bool(
                selection_tool and (selection_tool.is_active or selection_tool.pasting)
            )
            if self._edit_stroke_active:
                if (
                    self.active_tool
                    and self.active_tool.is_active
                    and not selection_gesture_active
                ):
                    self.active_tool.cancel(self.tool_context)
                self._end_edit_stroke()
                self.update()
            if selection_tool is not None:
                if selection_gesture_active:
                    # Abort only the in-progress drag/move/selection gesture; keep the
                    # previously committed selection so the next drag stays predictable.
                    selection_tool.cancel(self.tool_context)
                else:
                    selection_tool.clear_selection(self.tool_context)
                    if isinstance(self.active_tool, WandTool):
                        self.active_tool.clear_selection(self.tool_context)
                self.update()
                event.accept()
            else:
                super().keyPressEvent(event)
        elif event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self.space_pressed = True
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
        elif event.key() == Qt.Key.Key_Q and not (event.modifiers() & ctrl_alt_meta):
            self.show_quick_menu()
            event.accept()
        elif event.key() == Qt.Key.Key_R and not (event.modifiers() & ctrl_alt_meta):
            if event.isAutoRepeat():
                event.accept()
                return
            clockwise = not bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            if isinstance(self.active_tool, ObjectTool):
                self.active_tool.rotate_selected(90.0 if clockwise else -90.0, self.tool_context)
                self.update()
            elif isinstance(self.active_tool, SelectTool) and self.active_tool._selected_cells():
                steps = 1 if clockwise else 3
                for _ in range(steps):
                    self.active_tool.rotate_selection_clockwise(self.tool_context)
                self.update()
            elif isinstance(self.active_tool, StampTool):
                steps = 1 if clockwise else 3
                for _ in range(steps):
                    self.active_tool.rotate_clockwise(self.tool_context)
                self.update()
            else:
                win = self.window()
                if hasattr(win, "rotate_brush"):
                    win.rotate_brush(clockwise=clockwise)
                else:
                    if clockwise:
                        self.tool_context.brush_settings.rotate_cw()
                    else:
                        self.tool_context.brush_settings.rotate_ccw()
                    self.update()
            event.accept()
        elif event.key() == Qt.Key.Key_H and not (event.modifiers() & ctrl_alt_meta):
            if event.isAutoRepeat():
                event.accept()
                return
            # H / Shift+H flip the active tool, selection, stamp or object horizontally.
            self._flip_horizontal()
            event.accept()
        elif (
            event.key() == Qt.Key.Key_V
            and bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            and not (event.modifiers() & ctrl_alt_meta)
        ):
            if event.isAutoRepeat():
                event.accept()
                return
            # Plain V selects the Object tool; Shift+V flips vertically everywhere.
            self._flip_vertical()
            event.accept()
        elif event.key() == Qt.Key.Key_Plus and isinstance(self.active_tool, ObjectTool):
            self.active_tool.scale_selected(1.2, self.tool_context)
            self.update()
        elif event.key() == Qt.Key.Key_Minus and isinstance(self.active_tool, ObjectTool):
            self.active_tool.scale_selected(0.8, self.tool_context)
            self.update()
        elif event.key() == Qt.Key.Key_D and (event.modifiers() & Qt.KeyboardModifier.ControlModifier) and isinstance(self.active_tool, ObjectTool):
            self.active_tool.duplicate_selected(self.tool_context)
            self.update()
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self.space_pressed = False
            if not self.is_panning:
                self.setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
        else:
            super().keyReleaseEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        urls = event.mimeData().urls()
        paths = [url.toLocalFile() for url in urls if url.isLocalFile()]
        if paths:
            self.files_dropped.emit(paths)
            event.acceptProposedAction()
