# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
from collections import OrderedDict
from math import ceil, floor
from time import perf_counter
from typing import Optional
from PyQt6.QtCore import Qt, QRect, QRectF, QPointF, QTimer
from PyQt6.QtWidgets import QWidget, QApplication
from PyQt6.QtGui import QPainter, QColor, QPen, QMouseEvent, QImage, QTransform

from ..core.animation import AnimationDefinition
from ..models.layer import Layer
from ..models.project import Project
from ..core.render_engine import RenderEngine, RenderOptions
from .map_canvas import MapCanvas
from .styles import get_canvas_theme_colors


class _OverviewRenderer(RenderEngine):
    """Render into overview pixels without allocating full-resolution chunks."""

    def __init__(self, canvas_engine):
        super().__init__(canvas_engine.asset_manager, canvas_engine.autotile_engine)
        self.canvas_engine = canvas_engine
        self.animation_scheduler.stop()
        self.reset_bounds()

    def reset_bounds(self):
        self.overhang = {}
        self.chunk_bounds = {}
        self.new_damage = []
        self.object_bounds = {}

    def _footprint(self, item, ts, tile_height=None):
        sw, sh = item.source_w, item.source_h
        animation = item.animation
        if isinstance(animation, dict):
            animation = AnimationDefinition.from_dict(animation)
        if animation and animation.enabled:
            frame = self.animation_scheduler.current_frame(animation)
            if frame and frame.source_w > 0 and frame.source_h > 0:
                sw, sh = frame.source_w, frame.source_h
        x, y, w, h = self._frame_geometry(item, ts, sw, sh, tile_height)
        transform = QTransform()
        ax, ay = w * item.anchor_x, h * item.anchor_y
        transform.translate(x + ax, y + ay)
        transform.rotate(item.rotation)
        transform.scale(-item.scale_x if item.flip_x else item.scale_x,
                        -item.scale_y if item.flip_y else item.scale_y)
        return transform.mapRect(QRectF(-ax, -ay, w, h))

    def _draw_layer_items(self, painter, layer, project, local_clip):
        tw, th = self._tile_dims(project)
        extra = self.overhang.get(layer.id, 0)
        chunk_px_w = layer.CHUNK_SIZE * tw
        chunk_px_h = layer.CHUNK_SIZE * th
        cx, cy = floor(local_clip.left() / chunk_px_w), floor(local_clip.top() / chunk_px_h)
        if (not extra and local_clip.right() <= (cx + 1) * chunk_px_w
                and local_clip.bottom() <= (cy + 1) * chunk_px_h):
            pixmap = self.canvas_engine.cached_static_chunk(layer, cx, cy, tw, th)
            if pixmap is not None:
                painter.drawPixmap(cx * chunk_px_w, cy * chunk_px_h, pixmap)
                self._draw_objects(painter, layer, tw, th, local_clip)
                return
        query = local_clip.adjusted(-extra, -extra, extra, extra)
        left, right = floor(query.left() / tw), ceil(query.right() / tw)
        top, bottom = floor(query.top() / th), ceil(query.bottom() / th)
        if (right - left) * (bottom - top) < len(layer.tiles):
            items = (layer.tiles.get((x, y)) for y in range(top, bottom)
                     for x in range(left, right))
        else:
            items = sorted((item for (x, y), item in layer.tiles.items()
                            if left <= x < right and top <= y < bottom),
                           key=lambda item: (item.row, item.col))

        pixmaps = {}
        for item in items:
            if item is None:
                continue
            if (item.animation or item.rotation or item.free_x is not None
                    or item.flip_x or item.flip_y or self._item_overflows_cell(item, tw, th)):
                bounds = self._footprint(item, tw, th)
                cell = QRectF(item.col * tw, item.row * th, tw, th)
                if not cell.contains(bounds) and not bounds.isEmpty():
                    key = (layer.id, item.col // layer.CHUNK_SIZE, item.row // layer.CHUNK_SIZE)
                    previous = self.chunk_bounds.get(key, QRectF())
                    if not previous.contains(bounds):
                        self.chunk_bounds[key] = previous.united(bounds)
                        self.new_damage.append(bounds.translated(layer.offset_x, layer.offset_y))
                        self.overhang[layer.id] = max(
                            self.overhang.get(layer.id, 0), cell.left() - bounds.left(),
                            cell.top() - bounds.top(), bounds.right() - cell.right(),
                            bounds.bottom() - cell.bottom())
                self.draw_item(painter, item, tw, th)
            elif self.autotile_engine and self.autotile_engine.get_rpg_autotile(
                    item.get_property("autotile_id") or item.asset_id):
                self.draw_item(painter, item, tw, th)
            else:
                self._draw_static_item_fast(painter, item, tw, 0, 0, pixmaps, th)

        self._draw_objects(painter, layer, tw, th, local_clip)

    def _draw_objects(self, painter, layer, tw, th, local_clip):
        if layer.id not in self.object_bounds:
            objects = sorted(layer.objects, key=lambda obj: (obj.z_index, obj.row, obj.col))
            self.object_bounds[layer.id] = [(self._footprint(obj, tw, th), obj) for obj in objects]
        for bounds, obj in self.object_bounds[layer.id]:
            if local_clip.intersects(bounds):
                self.draw_item(painter, obj, tw, th)


class MinimapWidget(QWidget):
    """
    Interactive minimap dock widget showing full map overview
    with live camera viewport rectangle and click-to-pan navigation.
    """

    def __init__(
        self,
        project: Project,
        render_engine: RenderEngine,
        canvas: MapCanvas,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.project = project
        # QPixmap-backed assets must be drawn on the GUI thread. Keep the
        # canvas chunk LRU and its consumable dirty sets exclusive to the canvas.
        self.render_engine = _OverviewRenderer(render_engine)
        self._options = RenderOptions(show_grid=False, show_selection=False, render_checkerboard=False)
        self._image = QImage()
        self._layout = None
        self._revisions = {}
        self._pending = OrderedDict()
        self._timer = QTimer(self)
        self._timer.setInterval(75)
        self._timer.timeout.connect(self._refresh)
        self.canvas = canvas

        self.setMinimumSize(80, 64)
        self.setMouseTracking(True)
        self._is_dragging = False
        self._painting_suspended = False
        self.full_rebuilds: int = 0
        self.partial_updates: int = 0
        self.last_updated_blocks: int = 0

        self.canvas.viewport_changed.connect(self.update)
        if hasattr(self.canvas, "edit_stroke_started"):
            self.canvas.edit_stroke_started.connect(self.begin_edit_suspension)
        if hasattr(self.canvas, "edit_stroke_finished"):
            self.canvas.edit_stroke_finished.connect(self.end_edit_suspension)
        self.render_engine.asset_manager.assets_changed.connect(self.invalidate)

    def begin_edit_suspension(self) -> None:
        """Suspends minimap overview rendering while an active canvas edit stroke is in progress."""
        self._painting_suspended = True
        self._timer.stop()

    def end_edit_suspension(self) -> None:
        """Resumes minimap overview rendering and performs a single coalesced dirty-region refresh."""
        if not self._painting_suspended:
            return
        self._painting_suspended = False
        self.request_incremental_refresh()

    def request_incremental_refresh(self) -> None:
        """Triggers an immediate incremental dirty-region refresh without full cache invalidation."""
        if self._painting_suspended or not self.isVisible():
            return
        self._refresh()
        if not self._timer.isActive():
            self._timer.start(12 if self._pending else 75)

    def set_project(self, project: Project) -> None:
        self._painting_suspended = False
        self.project = project
        self.render_engine.clear_caches()
        self.invalidate()

    def invalidate(self):
        self._layout = None
        self._pending.clear()
        self.render_engine.reset_bounds()
        if not self.isVisible():
            self._image = QImage()
        elif not self._painting_suspended:
            self._timer.start(16)
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        self.set_panel_visible(True)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.isVisible() and not self._painting_suspended:
            self._timer.start(16)

    def set_panel_visible(self, visible):
        if visible:
            if not self._painting_suspended:
                if not self._timer.isActive():
                    self._timer.start(16)
                if self.isVisible():
                    self._refresh()
        else:
            self._timer.stop()

    def hideEvent(self, event):
        self._timer.stop()
        super().hideEvent(event)

    def _refresh(self):
        if self._painting_suspended or not self.isVisible():
            return
        project = self.project
        world_w, world_h, _, _, _, draw_w, draw_h = self._get_transform_params()
        pixel_ratio = self.devicePixelRatioF()
        scale = min(1.0, draw_w * pixel_ratio / world_w, draw_h * pixel_ratio / world_h,
                    768 / max(world_w, world_h))
        width, height = max(1, round(world_w * scale)), max(1, round(world_h * scale))
        sx, sy = width / world_w, height / world_h
        tw = int(getattr(project, "tile_width", project.tile_size) or project.tile_size)
        th = int(getattr(project, "tile_height", project.tile_size) or project.tile_size)
        # Split work on device pixel boundaries so adjacent patches never leave seams.
        block_w = max(1, ceil(Layer.CHUNK_SIZE * tw * sx))
        block_h = max(1, ceil(Layer.CHUNK_SIZE * th * sy))
        layout = (project.active_map_id, world_w, world_h, tw, th, width, height,
                  project.background_color, project.is_bg_transparent, project.isolated_layer_id,
                  self.render_engine.asset_manager.cache_generation,
                  tuple((layer.id, project.get_effective_visible(layer),
                         project.get_effective_opacity(layer), layer.group_id,
                         layer.offset_x, layer.offset_y, layer.blend_mode, len(layer.objects),
                         len(layer.collisions), layer.clear_revision) for layer in project.layers))
        is_full_rebuild = layout != self._layout
        if is_full_rebuild:
            self._layout = layout
            self.full_rebuilds += 1
            self.render_engine.reset_bounds()
            self._image = QImage(width, height, QImage.Format.Format_ARGB32_Premultiplied)
            self._image.fill(Qt.GlobalColor.transparent if project.is_bg_transparent
                             else QColor(project.background_color))
            item_count = sum(len(layer.tiles) + len(layer.objects) + len(layer.collisions)
                             for layer in project.layers)
            if item_count <= 128:
                self._pending = OrderedDict([((0, 0), self._image.rect())])
            else:
                self._pending = OrderedDict.fromkeys(
                    (x, y) for y in range(0, height, block_h) for x in range(0, width, block_w))
            self._revisions = {layer.id: layer.revision for layer in project.layers}
        else:
            self._collect_edits()
        self._queue_damage(sx, sy, block_w, block_h)
        if not self._pending:
            return
        blocks_rendered = 0
        deadline = perf_counter() + 0.0015
        painter = QPainter(self._image)
        try:
            while self._pending:
                pos, rect = self._pending.popitem(last=False)
                if rect is None:
                    rect = QRect(*pos, block_w, block_h).intersected(self._image.rect())
                painter.save()
                painter.setClipRect(rect)
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
                painter.fillRect(rect, Qt.GlobalColor.transparent)
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
                painter.scale(sx, sy)
                clip = QRectF(rect.x() / sx, rect.y() / sy, rect.width() / sx, rect.height() / sy)
                self.render_engine.render(painter, project, self._options, clip)
                painter.restore()
                blocks_rendered += 1
                self._queue_damage(sx, sy, block_w, block_h)
                if perf_counter() >= deadline:
                    break
        finally:
            painter.end()
        self.last_updated_blocks = blocks_rendered
        if not is_full_rebuild and blocks_rendered > 0:
            self.partial_updates += 1
        self.update()
        self._timer.setInterval(12 if self._pending else 75)

    def _collect_edits(self):
        tw = int(getattr(self.project, "tile_width", self.project.tile_size) or self.project.tile_size)
        th = int(getattr(self.project, "tile_height", self.project.tile_size) or self.project.tile_size)
        for layer in self.project.layers:
            previous = self._revisions[layer.id]
            if previous == layer.revision:
                continue
            self._revisions[layer.id] = layer.revision
            span_x = layer.CHUNK_SIZE * tw
            span_y = layer.CHUNK_SIZE * th
            for cx, cy in layer.changed_chunks_since(previous):
                self.render_engine.new_damage.append(QRectF(
                    cx * span_x + layer.offset_x, cy * span_y + layer.offset_y, span_x, span_y))
                previous_bounds = self.render_engine.chunk_bounds.pop((layer.id, cx, cy), None)
                if previous_bounds is not None:
                    self.render_engine.new_damage.append(previous_bounds.translated(layer.offset_x, layer.offset_y))

    def _queue_damage(self, sx, sy, block_w, block_h):
        for world in self.render_engine.new_damage:
            rect = QRectF(world.x() * sx, world.y() * sy, world.width() * sx,
                          world.height() * sy).toAlignedRect().intersected(self._image.rect())
            if rect.isEmpty():
                continue
            for y in range(rect.top() // block_h, rect.bottom() // block_h + 1):
                for x in range(rect.left() // block_w, rect.right() // block_w + 1):
                    self._pending.setdefault((x * block_w, y * block_h), None)
        self.render_engine.new_damage.clear()

    def _get_transform_params(self):
        tw = int(getattr(self.project, "tile_width", self.project.tile_size) or self.project.tile_size)
        th = int(getattr(self.project, "tile_height", self.project.tile_size) or self.project.tile_size)
        w_px = max(1, self.project.map_width * tw)
        h_px = max(1, self.project.map_height * th)

        pad = 8.0
        avail_w = max(10.0, self.width() - pad * 2)
        avail_h = max(10.0, self.height() - pad * 2)

        scale = min(avail_w / w_px, avail_h / h_px)
        draw_w = w_px * scale
        draw_h = h_px * scale
        off_x = (self.width() - draw_w) / 2.0
        off_y = (self.height() - draw_h) / 2.0

        return w_px, h_px, scale, off_x, off_y, draw_w, draw_h

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        app = QApplication.instance()
        theme_idx = int(app.property("theme_index") or 0) if app else 0
        colors = get_canvas_theme_colors(theme_idx)
        painter.fillRect(self.rect(), QColor(colors.get("minimap_bg", "#18181b")))

        w_px, h_px, scale, off_x, off_y, draw_w, draw_h = self._get_transform_params()
        map_rect = QRectF(off_x, off_y, draw_w, draw_h)

        # Background of map area
        painter.fillRect(map_rect, QColor(colors.get("background", "#121316")))

        if not self._image.isNull():
            painter.drawImage(map_rect, self._image)
        elif self.isVisible() and not self._painting_suspended and not self._timer.isActive():
            self._timer.start(16)

        # Border around map
        painter.setPen(QPen(QColor(colors.get("hud_border", "#3f3f46")), 1))
        painter.drawRect(map_rect)

        # Live Camera Viewport Rectangle
        tl_world = self.canvas.screen_to_world(QPointF(0, 0))
        br_world = self.canvas.screen_to_world(QPointF(self.canvas.width(), self.canvas.height()))

        cam_x = off_x + tl_world.x() * scale
        cam_y = off_y + tl_world.y() * scale
        cam_w = (br_world.x() - tl_world.x()) * scale
        cam_h = (br_world.y() - tl_world.y()) * scale
        cam_rect = QRectF(cam_x, cam_y, cam_w, cam_h).intersected(map_rect)

        # Draw translucent fill and crisp border for viewport box
        vp_color = QColor(colors.get("minimap_viewport", "#9be36a"))
        vp_fill = QColor(vp_color)
        vp_fill.setAlpha(48)
        painter.fillRect(cam_rect, vp_fill)
        cam_pen = QPen(vp_color)
        cam_pen.setWidth(2)
        painter.setPen(cam_pen)
        painter.drawRect(cam_rect)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_dragging = True
            self._navigate_to_pos(event.position())
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._is_dragging and (event.buttons() & Qt.MouseButton.LeftButton):
            self._navigate_to_pos(event.position())
            event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._is_dragging = False
            event.accept()

    def focusOutEvent(self, event) -> None:
        self._is_dragging = False
        super().focusOutEvent(event)

    def leaveEvent(self, event) -> None:
        if not (QApplication.mouseButtons() & Qt.MouseButton.LeftButton):
            self._is_dragging = False
        super().leaveEvent(event)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self._is_dragging = False
            event.accept()
            return
        super().keyPressEvent(event)

    def _navigate_to_pos(self, pos: QPointF) -> None:
        w_px, h_px, scale, off_x, off_y, draw_w, draw_h = self._get_transform_params()
        if scale <= 0:
            return

        world_x = (pos.x() - off_x) / scale
        world_y = (pos.y() - off_y) / scale

        # Clamp to map boundaries
        world_x = max(0.0, min(world_x, float(w_px)))
        world_y = max(0.0, min(world_y, float(h_px)))

        self.canvas.center_on_world_pos(world_x, world_y)
        self.update()
