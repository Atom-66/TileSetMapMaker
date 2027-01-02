# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import math
from collections import OrderedDict
from typing import Dict, Optional, List, Tuple
from PyQt6.QtCore import QRect, QRectF, QPointF, QLineF, Qt
from PyQt6.QtGui import (
    QPainter,
    QColor,
    QImage,
    QPixmap,
    QPen,
    QBrush,
    QRegion,
    QPainterPath,
)

from ..models.project import Project
from ..models.layer import CollisionShape, Layer, MapItem
from .asset_manager import AssetManager
from .performance_metrics import PerformanceMetrics
from .animation import AnimationScheduler, AnimationDefinition
from .pixel_editor import (
    apply_pixel_edits_to_pixmap,
    has_pixel_edits,
    pixel_edits_cache_key,
)


class RenderOptions:
    """Configuration options for map rendering."""

    def __init__(
        self,
        show_grid: bool = True,
        grid_color: QColor = QColor(255, 255, 255, 35),
        show_selection: bool = True,
        selection_rect: Optional[QRect] = None,
        selection_cells: Optional[List[Tuple[int, int]]] = None,
        selected_object_ids: Optional[List[str]] = None,
        preview_items: Optional[List[MapItem]] = None,
        preview_opacity: float = 0.65,
        only_layer_ids: Optional[List[str]] = None,
        ignore_hidden_layers: bool = True,
        transparent_bg: bool = False,
        custom_bg_color: Optional[QColor] = None,
        scale: float = 1.0,
        render_checkerboard: bool = True,
        selection_region: Optional[QRegion] = None,
        selected_collision_ids: Optional[List[str]] = None,
        collision_preview: Optional[Dict] = None,
    ):
        self.show_grid = show_grid
        self.grid_color = grid_color
        self.show_selection = show_selection
        self.selection_rect = selection_rect
        self.selection_cells = selection_cells
        self.selection_region = selection_region
        self.selected_object_ids = selected_object_ids or []
        self.selected_collision_ids = selected_collision_ids or []
        self.collision_preview = collision_preview
        self.preview_items = preview_items or []
        self.preview_opacity = preview_opacity
        self.only_layer_ids = only_layer_ids
        self.ignore_hidden_layers = ignore_hidden_layers
        self.transparent_bg = transparent_bg
        self.custom_bg_color = custom_bg_color
        self.scale = scale
        self.render_checkerboard = render_checkerboard


class RenderEngine:
    """
    Renders map projects to QPainter or high-resolution QImage.
    Supports layer groups, opacity hierarchies, freeform objects with rotation and scaling.
    """

    CHUNK_SIZE = 16  # 16x16 tiles per cached layer chunk (4x faster dirty rebuilds)

    def __init__(self, asset_manager: AssetManager, autotile_engine: Optional[object] = None):
        self.asset_manager = asset_manager
        self.autotile_engine = autotile_engine
        self.animation_scheduler = AnimationScheduler()
        self.metrics = PerformanceMetrics()
        self.rendered_animation = False
        self._tile_pixmap_cache: OrderedDict[
            Tuple, QPixmap
        ] = OrderedDict()
        self._tile_cache_bytes: int = 0
        self._tile_cache_limit = 2048
        self._tile_cache_limit_bytes = 64 * 1024 * 1024
        # Bounded LRU ChunkCache:
        # slot_key (gen, asset_gen, layer_id, cx, cy, ts) ->
        #   (static_pixmap | None, byte_size, rev_tuple, tile_count, dynamic_items)
        self.chunk_caching_enabled: bool = True
        self._chunk_cache: OrderedDict[Tuple, Tuple[Optional[QPixmap], int, Tuple[int, int], int, List[MapItem]]] = OrderedDict()
        self._chunk_cache_bytes: int = 0
        self._chunk_cache_limit_bytes: int = 256 * 1024 * 1024
        self._checkerboard_brushes: Dict[int, QBrush] = {}
        self._chunk_generation: int = 0
        self._chunk_hits: int = 0
        self._chunk_misses: int = 0
        self._chunk_patches: int = 0

    def invalidate_chunks(self, layer_id: Optional[str] = None) -> None:
        """Invalidates cached chunks globally or for a specific layer."""
        if layer_id is None:
            self._chunk_generation += 1
            self._chunk_cache.clear()
            self._chunk_cache_bytes = 0
            return
        to_del = [k for k in self._chunk_cache.keys() if k[2] == layer_id]
        for k in to_del:
            entry = self._chunk_cache.pop(k)
            self._chunk_cache_bytes = max(0, self._chunk_cache_bytes - entry[1])

    def clear_caches(self) -> None:
        """Clears both tile pixmap and layer chunk caches."""
        self._tile_pixmap_cache.clear()
        self._tile_cache_bytes = 0
        self.invalidate_chunks()

    def get_cache_stats(self) -> dict:
        """Returns bounded cache diagnostics for Performance Diagnostics and HUD."""
        total = self._chunk_hits + self._chunk_misses
        hit_rate = (self._chunk_hits / total * 100.0) if total > 0 else 0.0
        return {
            "chunk_caching_enabled": self.chunk_caching_enabled,
            "chunk_size_tiles": self.CHUNK_SIZE,
            "chunk_count": len(self._chunk_cache),
            "chunk_cache_mb": round(self._chunk_cache_bytes / (1024 * 1024), 2),
            "chunk_cache_limit_mb": round(self._chunk_cache_limit_bytes / (1024 * 1024), 2),
            "chunk_hits": self._chunk_hits,
            "chunk_misses": self._chunk_misses,
            "chunk_hit_rate_pct": round(hit_rate, 1),
            "tile_cache_count": len(self._tile_pixmap_cache),
            "tile_cache_mb": round(self._tile_cache_bytes / (1024 * 1024), 2),
        }

    def set_animation_preview_enabled(self, enabled: bool) -> None:
        """Enables or pauses all application animations without deleting definitions."""
        self.animation_scheduler.enabled = bool(enabled)

    def set_tile_cache_limit_mb(self, limit_mb: int) -> None:
        """Updates the tile pixmap cache memory cap in MiB and evicts excess entries."""
        clamped = max(32, min(1024, int(limit_mb)))
        self._tile_cache_limit_bytes = clamped * 1024 * 1024
        self._evict_tile_cache()

    @staticmethod
    def _tile_dims(project) -> Tuple[int, int]:
        ts = int(getattr(project, "tile_size", 32) or 32)
        tw = int(getattr(project, "tile_width", ts) or ts)
        th = int(getattr(project, "tile_height", ts) or ts)
        return tw, th

    def get_map_dimensions_px(self, project: Project) -> Tuple[int, int]:
        tw, th = self._tile_dims(project)
        w_px = project.map_width * tw
        h_px = project.map_height * th
        return w_px, h_px

    def calculate_item_bounding_rect(
        self, item: MapItem, tile_size: int, tile_height: Optional[int] = None
    ) -> QRectF:
        """Calculates transformed bounding box in pixel coordinates."""
        px, py = item.get_pixel_pos(tile_size, tile_height)
        w = item.dest_w * abs(item.scale_x)
        h = item.dest_h * abs(item.scale_y)

        # Standard axis-aligned if no rotation
        if abs(item.rotation % 360) < 0.001:
            return QRectF(px, py, w, h)

        # Rotated bounding box
        rad = math.radians(item.rotation)
        cos_a = abs(math.cos(rad))
        sin_a = abs(math.sin(rad))
        rot_w = w * cos_a + h * sin_a
        rot_h = w * sin_a + h * cos_a
        cx = px + item.dest_w * item.anchor_x
        cy = py + item.dest_h * item.anchor_y
        return QRectF(cx - rot_w / 2, cy - rot_h / 2, rot_w, rot_h)

    def calculate_content_bounding_box(self, project: Project) -> QRect:
        min_x = float("inf")
        min_y = float("inf")
        max_x = float("-inf")
        max_y = float("-inf")
        tw, th = self._tile_dims(project)
        found_any = False

        for layer in project.layers:
            if layer.is_group or not project.get_effective_visible(layer):
                continue
            for item in list(layer.tiles.values()) + layer.objects:
                rect = self.calculate_item_bounding_rect(item, tw, th).translated(
                    layer.offset_x, layer.offset_y
                )
                min_x = min(min_x, rect.left())
                min_y = min(min_y, rect.top())
                max_x = max(max_x, rect.right())
                max_y = max(max_y, rect.bottom())
                found_any = True

        if not found_any:
            w_px, h_px = self.get_map_dimensions_px(project)
            return QRect(0, 0, w_px, h_px)

        return QRect(int(min_x), int(min_y), int(max_x - min_x), int(max_y - min_y))

    def draw_checkerboard(self, painter: QPainter, rect: QRectF, square_size: int = 16) -> None:
        brush = self._checkerboard_brushes.get(square_size)
        if brush is None:
            tile_sz = square_size * 2
            pm = QPixmap(tile_sz, tile_sz)
            c1 = QColor("#1e1e24")
            c2 = QColor("#282830")
            pm.fill(c1)
            tp = QPainter(pm)
            tp.fillRect(square_size, 0, square_size, square_size, c2)
            tp.fillRect(0, square_size, square_size, square_size, c2)
            tp.end()
            brush = QBrush(pm)
            self._checkerboard_brushes[square_size] = brush
        painter.fillRect(rect, brush)

    def draw_item(
        self, painter: QPainter, item: MapItem, tile_size: int, tile_height: Optional[int] = None
    ) -> None:
        self.metrics.count_drawn_item()
        if item.source_w <= 0 or item.source_h <= 0:
            return
        pixmap = self.asset_manager.get_pixmap(item.asset_id)
        source_x, source_y = item.source_x, item.source_y
        source_w, source_h = item.source_w, item.source_h

        animation = getattr(item, "animation", None)
        if isinstance(animation, dict):
            animation = AnimationDefinition.from_dict(animation)
        if isinstance(animation, AnimationDefinition) and animation.enabled:
            self.rendered_animation = True
            sync_key = item.group_id if getattr(item, "group_id", None) else (item.col, item.row)
            frame = self.animation_scheduler.current_frame(
                animation,
                key=sync_key,
            )
            if frame is not None:
                if frame.asset_id:
                    frame_pixmap = self.asset_manager.get_pixmap(frame.asset_id)
                    if frame_pixmap and not frame_pixmap.isNull():
                        pixmap = frame_pixmap
                if frame.source_w > 0 and frame.source_h > 0:
                    source_x = frame.source_x
                    source_y = frame.source_y
                    source_w = frame.source_w
                    source_h = frame.source_h
        elif self.autotile_engine is not None:
            autotile_id = item.get_property("autotile_id") or item.asset_id
            autotile = self.autotile_engine.get_rpg_autotile(autotile_id) if autotile_id else None
            if autotile is not None:
                at_anim = getattr(autotile, "animation", None)
                if isinstance(at_anim, dict):
                    at_anim = AnimationDefinition.from_dict(at_anim)
                if isinstance(at_anim, AnimationDefinition) and at_anim.enabled and at_anim.frames:
                    self.rendered_animation = True
                    f_idx = self.animation_scheduler.frame_index(
                        at_anim,
                        key=(item.col, item.row),
                    )
                    frame_atlas = autotile.get_frame_atlas_pixmap(f_idx, self.asset_manager)
                    if frame_atlas and not frame_atlas.isNull():
                        pixmap = frame_atlas
                elif not pixmap or pixmap.isNull():
                    pixmap = autotile.get_atlas_pixmap(self.asset_manager)
                    if pixmap and not pixmap.isNull():
                        self.asset_manager.register_rpg_autotile(autotile)
        if not pixmap or pixmap.isNull():
            return

        px_x, px_y, draw_w, draw_h = self._frame_geometry(
            item, tile_size, source_w, source_h, tile_height
        )
        source_rect = QRectF(
            source_x, source_y, source_w, source_h
        )
        pe = getattr(item, "pixel_edits", None)
        has_pe = has_pixel_edits(pe)
        pe_key = pixel_edits_cache_key(pe) if has_pe else ""

        cache_key = (
            item.asset_id,
            pixmap.cacheKey(),
            source_x,
            source_y,
            source_w,
            source_h,
            pe_key,
        )

        has_transform = (
            abs(item.rotation % 360) > 0.001
            or item.scale_x != 1.0
            or item.scale_y != 1.0
            or item.flip_x
            or item.flip_y
        )

        if has_transform or has_pe:
            if cache_key in self._tile_pixmap_cache:
                tile_pixmap = self._tile_pixmap_cache.pop(cache_key)
                self._tile_pixmap_cache[cache_key] = tile_pixmap
            else:
                tile_pixmap = pixmap.copy(
                    int(source_x),
                    int(source_y),
                    int(source_w),
                    int(source_h),
                )
                if has_pe:
                    tile_pixmap = apply_pixel_edits_to_pixmap(tile_pixmap, pe)
                self._tile_pixmap_cache[cache_key] = tile_pixmap
                self._tile_cache_bytes += tile_pixmap.width() * tile_pixmap.height() * 4
                self._evict_tile_cache()

            if has_transform:
                painter.save()
                anchor_px_x = px_x + draw_w * item.anchor_x
                anchor_px_y = px_y + draw_h * item.anchor_y

                painter.translate(anchor_px_x, anchor_px_y)
                if item.rotation != 0.0:
                    painter.rotate(item.rotation)

                sx = item.scale_x * (-1 if item.flip_x else 1)
                sy = item.scale_y * (-1 if item.flip_y else 1)
                painter.scale(sx, sy)

                target = QRectF(
                    -draw_w * item.anchor_x,
                    -draw_h * item.anchor_y,
                    draw_w,
                    draw_h,
                )
                painter.drawPixmap(target, tile_pixmap, QRectF(tile_pixmap.rect()))
                painter.restore()
            else:
                dest_rect = QRectF(px_x, px_y, draw_w, draw_h)
                painter.drawPixmap(dest_rect, tile_pixmap, QRectF(tile_pixmap.rect()))
        else:
            dest_rect = QRectF(px_x, px_y, draw_w, draw_h)
            painter.drawPixmap(dest_rect, pixmap, source_rect)

    @staticmethod
    def _frame_geometry(item, tile_size, source_w, source_h, tile_height=None):
        px_x, px_y = item.get_pixel_pos(tile_size, tile_height)
        draw_w = float(item.dest_w)
        draw_h = float(item.dest_h)
        # Preserve proportional multi-tile frame dimensions when a single MapItem
        # holds a multi-tile animation frame (anchored at bottom-left, never squashed).
        if (
            item.source_w > 0
            and item.source_h > 0
            and (source_w != item.source_w or source_h != item.source_h)
        ):
            scale_ratio_w = draw_w / float(item.source_w)
            scale_ratio_h = draw_h / float(item.source_h)
            new_w = source_w * scale_ratio_w
            new_h = source_h * scale_ratio_h
            # Anchor at bottom-left so taller frames grow upward cleanly
            px_y -= (new_h - draw_h)
            draw_w = new_w
            draw_h = new_h
        return px_x, px_y, draw_w, draw_h

    def _evict_tile_cache(self) -> None:
        while len(self._tile_pixmap_cache) > 1 and (
            len(self._tile_pixmap_cache) > self._tile_cache_limit
            or self._tile_cache_bytes > self._tile_cache_limit_bytes
        ):
            _, evicted = self._tile_pixmap_cache.popitem(last=False)
            self._tile_cache_bytes = max(
                0, self._tile_cache_bytes - evicted.width() * evicted.height() * 4
            )

    def _evict_chunk_cache(self) -> None:
        while len(self._chunk_cache) > 1 and self._chunk_cache_bytes > self._chunk_cache_limit_bytes:
            _, entry = self._chunk_cache.popitem(last=False)
            self._chunk_cache_bytes = max(0, self._chunk_cache_bytes - entry[1])

    def _item_is_animated(self, item: MapItem) -> bool:
        # Always treat items with an enabled animation as dynamic (never bake into static chunks),
        # so pausing and manually stepping frames never serves a stale cached chunk.
        anim = getattr(item, "animation", None)
        if isinstance(anim, dict):
            if anim.get("enabled"):
                return True
        elif isinstance(anim, AnimationDefinition) and anim.enabled:
            return True
        if self.autotile_engine is not None:
            autotile_id = item.get_property("autotile_id") or item.asset_id
            if autotile_id:
                autotile = self.autotile_engine.get_rpg_autotile(autotile_id)
                if autotile is not None:
                    a2 = getattr(autotile, "animation", None)
                    if isinstance(a2, dict) and a2.get("enabled"):
                        return True
                    if isinstance(a2, AnimationDefinition) and a2.enabled:
                        return True
        return False

    def _item_overflows_cell(
        self, item: MapItem, ts: int, tile_height: Optional[int] = None
    ) -> bool:
        th = ts if tile_height is None else tile_height
        return (
            item.dest_w > ts
            or item.dest_h > th
            or item.offset_x != 0
            or item.offset_y != 0
            or abs(item.scale_x) > 1.0001
            or abs(item.scale_y) > 1.0001
            or abs(item.rotation % 90.0) > 0.001
        )

    def _draw_static_item_fast(
        self,
        cp: QPainter,
        item: MapItem,
        ts: int,
        x_px: int,
        y_px: int,
        pm_cache: dict,
        tile_height: Optional[int] = None,
    ) -> None:
        """Zero-allocation fast path for untransformed, unedited static grid tiles."""
        th = ts if tile_height is None else int(tile_height)
        if (
            not item.pixel_edits
            and not item.is_auto_tiled
            and item.rotation == 0.0
            and item.scale_x == 1.0
            and item.scale_y == 1.0
            and not item.flip_x
            and not item.flip_y
            and item.dest_w == item.source_w
            and item.dest_h == item.source_h
            and item.source_w > 0
            and item.source_h > 0
        ):
            aid = item.asset_id
            src_pm = pm_cache.get(aid)
            if src_pm is None:
                src_pm = self.asset_manager.get_pixmap(aid)
                pm_cache[aid] = src_pm
            if src_pm and not src_pm.isNull():
                cp.drawPixmap(
                    item.col * ts + item.offset_x - x_px,
                    item.row * th + item.offset_y - y_px,
                    src_pm,
                    item.source_x,
                    item.source_y,
                    item.source_w,
                    item.source_h,
                )
                return
        cp.save()
        cp.translate(-x_px, -y_px)
        self.draw_item(cp, item, ts, th)
        cp.restore()

    def cached_static_chunk(self, layer, cx, cy, ts, tile_height: Optional[int] = None):
        """Read a current, fully static chunk without changing LRU or dirty state."""
        th = ts if tile_height is None else int(tile_height)
        key = (
            self._chunk_generation,
            self.asset_manager.cache_generation,
            layer.id,
            cx,
            cy,
            ts,
            th,
        )
        entry = self._chunk_cache.get(key)
        if entry is None:
            return None
        pixmap, _, revision, tile_count, dynamic_items = entry
        if dynamic_items or tile_count != len(layer.tiles) or revision != layer.get_chunk_revision(cx, cy):
            return None
        return pixmap

    def _render_layer_tiles_chunked(
        self,
        painter: QPainter,
        layer: Layer,
        ts: int,
        min_col: int,
        max_col: int,
        min_row: int,
        max_row: int,
        tile_height: Optional[int] = None,
    ) -> None:
        tw = int(ts)
        th = tw if tile_height is None else int(tile_height)
        cs = self.CHUNK_SIZE
        min_cx = min_col // cs
        max_cx = max_col // cs
        min_cy = min_row // cs
        max_cy = max_row // cs
        chunk_px_w = cs * tw
        chunk_px_h = cs * th
        tiles_dict = layer.tiles
        tile_count = len(tiles_dict)
        get_tile = tiles_dict.get
        asset_gen = getattr(self.asset_manager, "cache_generation", 0)
        has_get_rev = hasattr(layer, "get_chunk_revision")
        has_pop_dirty = hasattr(layer, "pop_dirty_cells")
        local_pm_cache: dict = {}

        # Choose nearest-neighbor LOD factor when zoomed out so large multi-layer
        # viewports (e.g. 25%-50% zoom on 32px/48px maps) fit easily in ChunkCache
        # without ever thrashing or falling back to slow per-tile loops.
        view_scale = abs(painter.transform().m11())
        lod_ref = min(chunk_px_w, chunk_px_h)
        if view_scale <= 0.28 and lod_ref >= 128:
            lod = 4
        elif view_scale <= 0.55 and lod_ref >= 64:
            lod = 2
        else:
            lod = 1
        lod_px_w = max(1, chunk_px_w // lod)
        lod_px_h = max(1, chunk_px_h // lod)

        # Guard against LRU cache thrashing when zoomed extremely far out on huge maps:
        visible_chunks = (max_cx - min_cx + 1) * (max_cy - min_cy + 1)
        chunk_bytes = lod_px_w * lod_px_h * 4
        layer_mul = max(1, getattr(self, "_active_visible_layer_count", 1))
        if visible_chunks * chunk_bytes * layer_mul > self._chunk_cache_limit_bytes:
            for r in range(min_row, max_row + 1):
                for c in range(min_col, max_col + 1):
                    item = get_tile((c, r))
                    if item is not None:
                        self._draw_static_item_fast(
                            painter, item, tw, 0, 0, local_pm_cache, th
                        )
            return

        for cy in range(min_cy, max_cy + 1):
            r0 = cy * cs
            r1 = r0 + cs
            y_px = r0 * th
            for cx in range(min_cx, max_cx + 1):
                c0 = cx * cs
                c1 = c0 + cs
                x_px = c0 * tw
                rev = layer.get_chunk_revision(cx, cy) if has_get_rev else (0, 0)
                base_key = (
                    self._chunk_generation,
                    asset_gen,
                    layer.id,
                    cx,
                    cy,
                    tw,
                    th,
                )
                slot_key = (
                    base_key
                    if lod == 1
                    else (
                        self._chunk_generation,
                        asset_gen,
                        layer.id,
                        cx,
                        cy,
                        tw,
                        th,
                        lod,
                    )
                )

                cached = self._chunk_cache.get(slot_key)
                if cached is not None:
                    pm, byte_size, c_rev, c_tcount, dyn_items = cached
                    if c_rev == rev and c_tcount == tile_count:
                        self._chunk_hits += 1
                        self._chunk_cache.move_to_end(slot_key)
                        if pm is not None:
                            if lod == 1:
                                painter.drawPixmap(x_px, y_px, pm)
                            else:
                                painter.drawPixmap(
                                    QRectF(x_px, y_px, chunk_px_w, chunk_px_h),
                                    pm,
                                    QRectF(0, 0, pm.width(), pm.height()),
                                )
                        if dyn_items:
                            for ditem in dyn_items:
                                self.draw_item(painter, ditem, tw, th)
                        continue

                    # Fast-path in-place partial patch when <= 24 cells changed in this chunk (full-res LOD=1)
                    dirty_cells = (
                        layer.pop_dirty_cells(cx, cy)
                        if (has_pop_dirty and lod == 1)
                        else None
                    )
                    if (
                        lod == 1
                        and pm is not None
                        and c_rev[0] == rev[0]
                        and dirty_cells
                        and len(dirty_cells) <= 24
                    ):
                        self._chunk_patches += 1
                        cp = QPainter(pm)
                        cp.setRenderHint(QPainter.RenderHint.Antialiasing, False)
                        cp.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
                        dyn_by_pos = (
                            {(d.col, d.row): d for d in dyn_items} if dyn_items else {}
                        )
                        for dc, dr in dirty_cells:
                            if not (c0 <= dc < c1 and r0 <= dr < r1):
                                continue
                            dyn_by_pos.pop((dc, dr), None)
                            cp.setCompositionMode(
                                QPainter.CompositionMode.CompositionMode_Clear
                            )
                            cp.fillRect(
                                (dc - c0) * tw,
                                (dr - r0) * th,
                                tw,
                                th,
                                Qt.GlobalColor.transparent,
                            )
                            cp.setCompositionMode(
                                QPainter.CompositionMode.CompositionMode_SourceOver
                            )
                            new_item = get_tile((dc, dr))
                            if new_item is not None:
                                if self._item_is_animated(
                                    new_item
                                ) or self._item_overflows_cell(new_item, tw, th):
                                    dyn_by_pos[(dc, dr)] = new_item
                                else:
                                    self._draw_static_item_fast(
                                        cp,
                                        new_item,
                                        tw,
                                        x_px,
                                        y_px,
                                        local_pm_cache,
                                        th,
                                    )
                        cp.end()
                        new_dyn = list(dyn_by_pos.values())
                        self._chunk_cache[slot_key] = (
                            pm,
                            byte_size,
                            rev,
                            tile_count,
                            new_dyn,
                        )
                        self._chunk_cache.move_to_end(slot_key)
                        painter.drawPixmap(x_px, y_px, pm)
                        if new_dyn:
                            for ditem in new_dyn:
                                self.draw_item(painter, ditem, tw, th)
                        continue

                    # Evict stale slot bytes before full rebuild
                    self._chunk_cache.pop(slot_key, None)
                    self._chunk_cache_bytes = max(0, self._chunk_cache_bytes - byte_size)
                else:
                    if has_pop_dirty and lod == 1:
                        layer.pop_dirty_cells(cx, cy)

                # Fast LOD derivation: if full-res LOD=1 chunk is already cached & current,
                # downsample it via nearest-neighbor instead of re-iterating 256 tiles.
                if lod > 1:
                    full_cached = self._chunk_cache.get(base_key)
                    if full_cached is not None:
                        fpm, _, f_rev, f_tcount, f_dyn = full_cached
                        if f_rev == rev and f_tcount == tile_count:
                            self._chunk_hits += 1
                            if fpm is not None:
                                pm_lod = fpm.scaled(
                                    lod_px_w,
                                    lod_px_h,
                                    Qt.AspectRatioMode.IgnoreAspectRatio,
                                    Qt.TransformationMode.FastTransformation,
                                )
                                byte_size = lod_px_w * lod_px_h * 4
                            else:
                                pm_lod = None
                                byte_size = 0
                            self._chunk_cache[slot_key] = (
                                pm_lod,
                                byte_size,
                                rev,
                                tile_count,
                                f_dyn,
                            )
                            self._chunk_cache_bytes += byte_size
                            self._evict_chunk_cache()
                            if pm_lod is not None:
                                painter.drawPixmap(
                                    QRectF(x_px, y_px, chunk_px_w, chunk_px_h),
                                    pm_lod,
                                    QRectF(0, 0, pm_lod.width(), pm_lod.height()),
                                )
                            if f_dyn:
                                for ditem in f_dyn:
                                    self.draw_item(painter, ditem, tw, th)
                            continue

                self._chunk_misses += 1
                static_items: List[MapItem] = []
                dynamic_items: List[MapItem] = []
                for r in range(r0, r1):
                    for c in range(c0, c1):
                        item = get_tile((c, r))
                        if item is not None:
                            if self._item_is_animated(item) or self._item_overflows_cell(
                                item, tw, th
                            ):
                                dynamic_items.append(item)
                            else:
                                static_items.append(item)

                if not static_items and not dynamic_items:
                    # Cache empty chunk sentinel (0 bytes)
                    self._chunk_cache[slot_key] = (None, 0, rev, tile_count, [])
                    continue

                pm_out: Optional[QPixmap] = None
                byte_size = 0
                if static_items:
                    pm_out = QPixmap(lod_px_w, lod_px_h)
                    pm_out.fill(Qt.GlobalColor.transparent)
                    cp = QPainter(pm_out)
                    cp.setRenderHint(QPainter.RenderHint.Antialiasing, False)
                    cp.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
                    if lod > 1:
                        inv = 1.0 / lod
                        cp.scale(inv, inv)
                    for item in static_items:
                        self._draw_static_item_fast(
                            cp, item, tw, x_px, y_px, local_pm_cache, th
                        )
                    cp.end()
                    byte_size = lod_px_w * lod_px_h * 4

                self._chunk_cache[slot_key] = (
                    pm_out,
                    byte_size,
                    rev,
                    tile_count,
                    dynamic_items,
                )
                self._chunk_cache_bytes += byte_size
                self._evict_chunk_cache()
                if pm_out is not None:
                    if lod == 1:
                        painter.drawPixmap(x_px, y_px, pm_out)
                    else:
                        painter.drawPixmap(
                            QRectF(x_px, y_px, chunk_px_w, chunk_px_h),
                            pm_out,
                            QRectF(0, 0, pm_out.width(), pm_out.height()),
                        )
                if dynamic_items:
                    for ditem in dynamic_items:
                        self.draw_item(painter, ditem, tw, th)

    def render_layer(
        self,
        painter: QPainter,
        layer: Layer,
        project: Project,
        effective_opacity: float,
        clip_rect: Optional[QRectF] = None,
    ) -> None:
        if effective_opacity <= 0.0:
            return

        painter.save()
        painter.translate(layer.offset_x, layer.offset_y)
        local_clip = (
            clip_rect.translated(-layer.offset_x, -layer.offset_y)
            if clip_rect is not None
            else None
        )
        if effective_opacity < 1.0:
            painter.setOpacity(painter.opacity() * effective_opacity)

        # Apply Blend Mode (TASK-704)
        bm = getattr(layer, "blend_mode", "normal")
        if bm == "multiply":
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
        elif bm == "screen":
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Screen)
        elif bm == "overlay":
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Overlay)
        elif bm == "add":
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)

        self._draw_layer_items(painter, layer, project, local_clip)

        if layer.layer_type == "collision":
            painter.save()
            for collision in layer.collisions:
                collision_rect = QRectF(
                    collision.x,
                    collision.y,
                    collision.width,
                    collision.height,
                )
                if local_clip is not None and not collision_rect.intersects(local_clip):
                    continue
                color = QColor(
                    239, 68, 68, 90
                ) if collision.blocking else QColor(59, 130, 246, 70)
                painter.setBrush(QBrush(color))
                painter.setPen(QPen(color.lighter(150), 2))
                if collision.shape.value == "ellipse":
                    painter.drawEllipse(collision_rect)
                else:
                    painter.drawRect(collision_rect)
            painter.restore()

        painter.restore()

    def _draw_layer_items(self, painter, layer, project, local_clip):
        # 1. Grid tiles with Chunk Caching & Viewport Culling
        tw, th = self._tile_dims(project)
        if self.chunk_caching_enabled and len(layer.tiles) > 32:
            if local_clip is not None:
                min_col = int(math.floor(local_clip.left() / tw)) - 1
                max_col = int(math.ceil(local_clip.right() / tw)) + 1
                min_row = int(math.floor(local_clip.top() / th)) - 1
                max_row = int(math.ceil(local_clip.bottom() / th)) + 1
            else:
                min_col = 0
                max_col = max(0, project.map_width - 1)
                min_row = 0
                max_row = max(0, project.map_height - 1)
            self._render_layer_tiles_chunked(
                painter, layer, tw, min_col, max_col, min_row, max_row, th
            )
        elif local_clip is not None and len(layer.tiles) > 32:
            min_col = int(math.floor(local_clip.left() / tw)) - 1
            max_col = int(math.ceil(local_clip.right() / tw)) + 1
            min_row = int(math.floor(local_clip.top() / th)) - 1
            max_row = int(math.ceil(local_clip.bottom() / th)) + 1
            visible_cell_count = max(0, max_col - min_col + 1) * max(
                0, max_row - min_row + 1
            )
            if visible_cell_count < len(layer.tiles):
                for r in range(min_row, max_row + 1):
                    for c in range(min_col, max_col + 1):
                        item = layer.tiles.get((c, r))
                        if item:
                            self.draw_item(painter, item, tw, th)
            else:
                for item in layer.tiles.values():
                    rect = self.calculate_item_bounding_rect(item, tw, th)
                    if rect.intersects(local_clip):
                        self.draw_item(painter, item, tw, th)
        else:
            sorted_tiles = sorted(layer.tiles.values(), key=lambda t: (t.row, t.col))
            for item in sorted_tiles:
                self.draw_item(painter, item, tw, th)

        # 2. Objects with culling
        sorted_objs = sorted(layer.objects, key=lambda o: (o.z_index, o.row, o.col))
        for obj in sorted_objs:
            if local_clip is not None:
                ox, oy = obj.get_pixel_pos(tw, th)
                obj_rect = QRectF(ox, oy, obj.dest_w * obj.scale_x, obj.dest_h * obj.scale_y)
                if not obj_rect.intersects(local_clip):
                    continue
            self.draw_item(painter, obj, tw, th)

    def render(
        self,
        painter: QPainter,
        project: Project,
        options: RenderOptions,
        clip_rect: Optional[QRectF] = None,
    ) -> None:
        self.rendered_animation = False
        self.metrics.begin_render()
        try:
            self._render(
                painter=painter,
                project=project,
                options=options,
                clip_rect=clip_rect,
            )
        finally:
            self.metrics.end_render()

    def _render(
        self,
        painter: QPainter,
        project: Project,
        options: RenderOptions,
        clip_rect: Optional[QRectF] = None,
    ) -> None:
        w_px, h_px = self.get_map_dimensions_px(project)
        map_rect = QRectF(0, 0, w_px, h_px)
        visible_rect = map_rect.intersected(clip_rect) if clip_rect is not None else map_rect

        # 1. Background
        if options.transparent_bg or project.is_bg_transparent:
            if options.render_checkerboard:
                painter.save()
                self.draw_checkerboard(painter, visible_rect)
                painter.restore()
        else:
            bg_color = (
                options.custom_bg_color
                if options.custom_bg_color
                else QColor(project.background_color)
            )
            painter.fillRect(visible_rect, bg_color)

        # 2. Render Layers in ascending order
        self._active_visible_layer_count = sum(
            1
            for layer in project.layers
            if not layer.is_group
            and (project.isolated_layer_id is None or layer.id == project.isolated_layer_id)
            and (not options.only_layer_ids or layer.id in options.only_layer_ids)
            and (not options.ignore_hidden_layers or project.get_effective_visible(layer))
        )
        for layer in project.layers:
            if layer.is_group:
                continue
            if (
                project.isolated_layer_id is not None
                and layer.id != project.isolated_layer_id
            ):
                continue
            if options.only_layer_ids and layer.id not in options.only_layer_ids:
                continue

            # Respect group hierarchy visibility and opacity
            is_visible = project.get_effective_visible(layer)
            if options.ignore_hidden_layers and not is_visible:
                continue

            effective_op = project.get_effective_opacity(layer)
            self.render_layer(painter, layer, project, effective_op, clip_rect=clip_rect)

        # 3. Tool Previews
        tw, th = self._tile_dims(project)
        if options.preview_items:
            painter.save()
            painter.setOpacity(options.preview_opacity)
            for item in options.preview_items:
                self.draw_item(painter, item, tw, th)
            painter.restore()

        # 4. Grid overlay
        if options.show_grid:
            self.draw_grid(painter, project, options.grid_color, clip_rect)

        # 5. Selection overlay (Tile Marquee)
        self._draw_selection_overlay(painter, project, options, tw, th)

        # 6. Selected Objects Bounding Handles
        if options.selected_object_ids:
            self.draw_selected_objects(painter, project, options.selected_object_ids)

        # 7. Collision editing overlays (selection handles + creation preview)
        if options.selected_collision_ids:
            self.draw_selected_collisions(
                painter, project, options.selected_collision_ids
            )
        if options.collision_preview:
            self.draw_collision_preview(painter, options.collision_preview)

    @staticmethod
    def _collision_base_color(blocking: bool, trigger: bool) -> QColor:
        if blocking:
            return QColor(239, 68, 68)
        return QColor(59, 130, 246)

    def draw_selected_collisions(
        self,
        painter: QPainter,
        project: Project,
        selected_ids: List[str],
    ) -> None:
        """Draws accent outlines and corner resize handles for selected collisions."""
        if not selected_ids:
            return
        painter.save()
        pen = QPen(self._theme_accent_color(240))
        pen.setWidth(2)
        pen.setStyle(Qt.PenStyle.SolidLine)
        handle_pen = QPen(QColor(30, 30, 36), 1)
        handle_brush = QBrush(QColor(255, 255, 255))
        for layer in project.layers:
            if layer.is_group or layer.layer_type != "collision":
                continue
            for collision in layer.collisions:
                if collision.id not in selected_ids:
                    continue
                rect = QRectF(
                    collision.x + layer.offset_x,
                    collision.y + layer.offset_y,
                    collision.width,
                    collision.height,
                )
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                if collision.shape == CollisionShape.ELLIPSE:
                    painter.drawEllipse(rect)
                else:
                    painter.drawRect(rect)
                painter.setPen(handle_pen)
                painter.setBrush(handle_brush)
                hs = 7.0
                for pt in (
                    rect.topLeft(),
                    rect.topRight(),
                    rect.bottomLeft(),
                    rect.bottomRight(),
                ):
                    painter.drawRect(
                        QRectF(pt.x() - hs / 2, pt.y() - hs / 2, hs, hs)
                    )
        painter.restore()

    def draw_collision_preview(self, painter: QPainter, preview: Dict) -> None:
        """Draws the in-progress collision shape matching renderer colors."""
        if not preview:
            return
        rect = QRectF(
            float(preview.get("x", 0.0)),
            float(preview.get("y", 0.0)),
            max(1.0, float(preview.get("width", 1.0))),
            max(1.0, float(preview.get("height", 1.0))),
        )
        base = self._collision_base_color(
            bool(preview.get("blocking", True)), bool(preview.get("trigger", False))
        )
        fill = QColor(base)
        fill.setAlpha(70)
        pen = QPen(base.lighter(140))
        pen.setWidthF(2.0)
        pen.setStyle(Qt.PenStyle.DashLine)
        painter.save()
        painter.setBrush(QBrush(fill))
        painter.setPen(pen)
        if (
            str(preview.get("shape", CollisionShape.RECTANGLE.value))
            == CollisionShape.ELLIPSE.value
        ):
            painter.drawEllipse(rect)
        else:
            painter.drawRect(rect)
        painter.restore()

    def _draw_selection_overlay(self, painter, project, options, tw, th) -> None:
        if not (
            options.show_selection
            and (options.selection_region or options.selection_rect or options.selection_cells)
        ):
            return
        if options.selection_region and not options.selection_region.isEmpty():
            painter.save()
            painter.scale(tw, th)
            path = QPainterPath()
            path.addRegion(options.selection_region)
            pen = QPen(self._theme_accent_color(230))
            pen.setCosmetic(True)
            pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(self._theme_accent_color(55))
            painter.drawPath(path)
            painter.restore()
        elif options.selection_cells:
            self.draw_selection_cells(
                painter, options.selection_cells, tw, th
            )
        elif options.selection_rect:
            self.draw_selection(
                painter, options.selection_rect, tw, th
            )

    @staticmethod
    def _theme_accent_color(alpha: int = 255, *, hover: bool = False) -> QColor:
        """Fetch the active theme accent/selection color without mutating or clearing any render cache."""
        key = "accent_hover" if hover else "selection_border"
        fallback = "#b7f38a" if hover else "#9be36a"
        try:
            from ..ui.styles import get_canvas_theme_colors

            colors = get_canvas_theme_colors()
            col = QColor(str(colors.get(key) or colors.get("accent") or fallback))
        except Exception:
            col = QColor(fallback)
        if not col.isValid():
            col = QColor(fallback)
        col.setAlpha(max(0, min(255, int(alpha))))
        return col

    def render_overlays(
        self,
        painter: QPainter,
        project: Project,
        options: RenderOptions,
    ) -> None:
        """Draws only interactive overlays (tool previews, selection marquee, selected object handles)."""
        tw, th = self._tile_dims(project)
        # Tool Previews
        if options.preview_items:
            painter.save()
            painter.setOpacity(options.preview_opacity)
            for item in options.preview_items:
                self.draw_item(painter, item, tw, th)
            painter.restore()

        # Selection overlay (Tile Marquee)
        self._draw_selection_overlay(painter, project, options, tw, th)

        # Selected Objects Bounding Handles
        if options.selected_object_ids:
            self.draw_selected_objects(painter, project, options.selected_object_ids)

        # Collision editing overlays
        if options.selected_collision_ids:
            self.draw_selected_collisions(
                painter, project, options.selected_collision_ids
            )
        if options.collision_preview:
            self.draw_collision_preview(painter, options.collision_preview)

    def draw_grid(
        self,
        painter: QPainter,
        project: Project,
        grid_color: QColor,
        clip_rect: Optional[QRectF] = None,
    ) -> None:
        tw = getattr(project, "tile_width", project.tile_size)
        th = getattr(project, "tile_height", project.tile_size)
        w_px, h_px = self.get_map_dimensions_px(project)

        painter.save()
        # Skip sub-pixel inner grid lines when zoomed very far out (avoids moire & 1000+ useless lines)
        screen_tile_px = min(tw, th) * abs(painter.transform().m11())
        if screen_tile_px >= 4.0:
            pen = QPen(grid_color)
            pen.setWidth(1)
            pen.setCosmetic(True)
            pen.setStyle(Qt.PenStyle.SolidLine)
            painter.setPen(pen)

            if clip_rect is None:
                min_x, max_x, min_y, max_y = 0, w_px, 0, h_px
            else:
                min_x = max(0, int(clip_rect.left() // tw) * tw)
                max_x = min(w_px, math.ceil(clip_rect.right() / tw) * tw)
                min_y = max(0, int(clip_rect.top() // th) * th)
                max_y = min(h_px, math.ceil(clip_rect.bottom() / th) * th)

            lines = [QLineF(x, min_y, x, max_y) for x in range(min_x, max_x + 1, tw)]
            lines.extend(QLineF(min_x, y, max_x, y) for y in range(min_y, max_y + 1, th))
            if lines:
                painter.drawLines(lines)

        border_pen = QPen(self._theme_accent_color(170))
        border_pen.setWidth(2)
        border_pen.setCosmetic(True)
        painter.setPen(border_pen)
        painter.drawRect(QRectF(0, 0, w_px, h_px))
        painter.restore()

    def draw_selection(
        self,
        painter: QPainter,
        sel_rect: QRect,
        tile_size: int,
        tile_height: Optional[int] = None,
    ) -> None:
        th = tile_size if tile_height is None else tile_height
        px_x = sel_rect.x() * tile_size
        px_y = sel_rect.y() * th
        px_w = sel_rect.width() * tile_size
        px_h = sel_rect.height() * th

        painter.save()
        fill_brush = QBrush(self._theme_accent_color(60))
        rect = QRectF(px_x, px_y, px_w, px_h)
        painter.fillRect(rect, fill_brush)

        pen = QPen(self._theme_accent_color(230))
        pen.setWidth(2)
        pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.drawRect(rect)
        painter.restore()

    def draw_selection_cells(
        self,
        painter: QPainter,
        cells,
        tile_size: int,
        tile_height: Optional[int] = None,
    ) -> None:
        th = tile_size if tile_height is None else tile_height
        painter.save()
        fill = self._theme_accent_color(55)
        pen = QPen(self._theme_accent_color(230, hover=True))
        pen.setWidth(2)
        painter.setPen(pen)
        painter.setBrush(fill)
        for col, row in cells:
            painter.drawRect(
                QRectF(col * tile_size, row * th, tile_size, th)
            )
        painter.restore()

    def draw_selected_objects(
        self,
        painter: QPainter,
        project: Project,
        selected_ids: List[str],
    ) -> None:
        """Draws bounding boxes and transform gizmo handles (scale corners + rotation knob) around selected objects."""
        painter.save()
        pen = QPen(self._theme_accent_color(240))
        pen.setWidth(2)
        pen.setStyle(Qt.PenStyle.SolidLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        handle_pen = QPen(QColor(30, 30, 36), 1)
        handle_brush = QBrush(QColor(255, 255, 255))

        tw, th = self._tile_dims(project)
        for layer in project.layers:
            for obj in layer.objects:
                if obj.id in selected_ids:
                    rect = self.calculate_item_bounding_rect(obj, tw, th)
                    painter.setPen(pen)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawRect(rect)

                    # Rotation stem and handle knob
                    stem_top = QPointF(rect.center().x(), rect.top() - 16)
                    painter.drawLine(QPointF(rect.center().x(), rect.top()), stem_top)

                    painter.setPen(handle_pen)
                    painter.setBrush(handle_brush)
                    painter.drawEllipse(stem_top, 4.5, 4.5)

                    # 4 Corner scale handles
                    hs = 7.0
                    corners = [
                        rect.topLeft(),
                        rect.topRight(),
                        rect.bottomLeft(),
                        rect.bottomRight(),
                    ]
                    for pt in corners:
                        painter.drawRect(QRectF(pt.x() - hs / 2, pt.y() - hs / 2, hs, hs))
        painter.restore()

    def export_to_image(
        self,
        project: Project,
        options: Optional[RenderOptions] = None,
        crop_to_content: bool = False,
    ) -> QImage:
        if options is None:
            options = RenderOptions(
                show_grid=False,
                show_selection=False,
                selected_object_ids=[],
                preview_items=[],
                render_checkerboard=False,
                ignore_hidden_layers=True,
            )
        else:
            options.show_grid = False
            options.show_selection = False
            options.selected_object_ids = []
            options.preview_items = []
            options.render_checkerboard = False

        if crop_to_content:
            target_rect = self.calculate_content_bounding_box(project)
        else:
            w_px, h_px = self.get_map_dimensions_px(project)
            target_rect = QRect(0, 0, w_px, h_px)

        img = QImage(
            target_rect.width(),
            target_rect.height(),
            QImage.Format.Format_ARGB32_Premultiplied,
        )
        img.fill(Qt.GlobalColor.transparent)

        painter = QPainter(img)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)

        if crop_to_content:
            painter.translate(-target_rect.x(), -target_rect.y())

        self.render(painter, project, options)
        painter.end()

        return img
