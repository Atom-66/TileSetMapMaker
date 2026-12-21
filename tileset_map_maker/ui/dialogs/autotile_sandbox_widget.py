# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import logging
from typing import Optional, Set, Tuple, Any
from PyQt6.QtCore import Qt, QRect, QPoint, pyqtSignal
from PyQt6.QtWidgets import QWidget
from PyQt6.QtGui import QPainter, QColor, QFont, QPen

from ...core.autotile_engine import AutoTileEngine
from ...core.asset_manager import AssetManager
from ...core.localization import tr
from ...core.animation import AnimationScheduler

logger = logging.getLogger("AutoTileSandbox")


class AutoTileSandboxWidget(QWidget):
    """
    Real-time interactive Path sandbox testing canvas.
    Renders live path connectivity using the Wang 47-blob RPG Maker Autotile algorithm
    with sharp pixel-art scaling, proper aspect ratio, zoom, pan, fit, center, and grid toggle.
    """
    coverage_changed = pyqtSignal()
    zoom_changed = pyqtSignal(float)
    animation_frame_changed = pyqtSignal(int)

    def __init__(
        self,
        ruleset: Optional[Any] = None,
        asset_manager: Optional[AssetManager] = None,
        cols: int = 12,
        rows: int = 8,
        tile_size: int = 32,
        parent: Optional[QWidget] = None,
        **kwargs: Any,
    ):
        super().__init__(parent)
        self.asset_manager = asset_manager
        self.cols = max(4, cols)
        self.rows = max(4, rows)
        self.tile_size = max(16, tile_size)
        self.engine = AutoTileEngine()

        self.active_cells: Set[Tuple[int, int]] = set()
        self.active_rpg_autotile: Optional[Any] = None
        self.tool_mode: str = "brush"  # "brush", "eraser", or "pan"
        self.show_grid: bool = True
        self.zoom_factor: float = 1.0  # 1.0 = auto-fit scale; >1 zooms in, <1 zooms out
        self.pan_x: float = 0.0
        self.pan_y: float = 0.0
        self._hover_cell: Optional[Tuple[int, int]] = None
        self._is_mouse_down: bool = False
        self._is_panning: bool = False
        self._pan_last_pos: Optional[QPoint] = None
        self._mouse_button: Optional[Qt.MouseButton] = None
        self.animation_scheduler = AnimationScheduler(self)
        self.animation_scheduler.tick.connect(self._on_animation_tick)
        self._last_anim_frame: int = -1

        self.setMouseTracking(True)
        self.setMinimumSize(240, 180)
        self.load_sample_curve()

    def set_active_rpg_autotile(self, autotile: Optional[Any]) -> None:
        self.active_rpg_autotile = autotile
        self.update()

    def _get_active_animation(self):
        if self.active_rpg_autotile is None:
            return None
        anim = getattr(self.active_rpg_autotile, "animation", None)
        if isinstance(anim, dict):
            from ...core.animation import AnimationDefinition
            anim = AnimationDefinition.from_dict(anim)
        if anim is not None and getattr(anim, "enabled", False) and getattr(anim, "frames", None):
            return anim
        return None

    def _on_animation_tick(self) -> None:
        anim = self._get_active_animation()
        if anim is not None:
            idx = self.animation_scheduler.frame_index(anim)
            if idx != self._last_anim_frame:
                self._last_anim_frame = idx
                self.animation_frame_changed.emit(idx)
        self.update()

    def play_animation(self) -> None:
        self.animation_scheduler.play()

    def pause_animation(self) -> None:
        self.animation_scheduler.pause()

    def stop_animation(self) -> None:
        self.animation_scheduler.stop()

    def previous_animation_frame(self, frame_count: int = 1) -> None:
        anim = self._get_active_animation()
        idx = self.animation_scheduler.step_previous(anim, fallback_count=frame_count)
        self._last_anim_frame = idx
        self.animation_frame_changed.emit(idx)

    def next_animation_frame(self, frame_count: int = 1) -> None:
        anim = self._get_active_animation()
        idx = self.animation_scheduler.step_next(anim, fallback_count=frame_count)
        self._last_anim_frame = idx
        self.animation_frame_changed.emit(idx)

    def set_preview_animation_frame(self, frame_index: int) -> None:
        self.animation_scheduler.set_preview_frame(max(0, int(frame_index)))
        self._last_anim_frame = max(0, int(frame_index))
        self.animation_frame_changed.emit(self._last_anim_frame)

    def set_preview_speed(self, speed: float) -> None:
        self.animation_scheduler.preview_speed = speed

    def set_tool_mode(self, mode: str) -> None:
        if mode in ("brush", "eraser", "pan"):
            self.tool_mode = mode
            if mode == "pan":
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            else:
                self.setCursor(Qt.CursorShape.CrossCursor)
            self.update()

    def set_show_grid(self, visible: bool) -> None:
        self.show_grid = bool(visible)
        self.update()

    def set_zoom(self, factor: float) -> None:
        clamped = max(0.5, min(4.0, float(factor)))
        if abs(clamped - self.zoom_factor) > 1e-4:
            self.zoom_factor = clamped
            self.zoom_changed.emit(self.zoom_factor)
            self.update()

    def zoom_in(self) -> None:
        self.set_zoom(self.zoom_factor * 1.25)

    def zoom_out(self) -> None:
        self.set_zoom(self.zoom_factor / 1.25)

    def fit_to_view(self) -> None:
        self.zoom_factor = 1.0
        self.pan_x = 0.0
        self.pan_y = 0.0
        self.zoom_changed.emit(self.zoom_factor)
        self.update()

    def center_view(self) -> None:
        self.pan_x = 0.0
        self.pan_y = 0.0
        self.update()

    @property
    def grid(self) -> Set[Tuple[int, int]]:
        return self.active_cells

    @grid.setter
    def grid(self, val: Set[Tuple[int, int]]) -> None:
        self.active_cells = set(val)
        self.update()
        self.coverage_changed.emit()

    def clear(self) -> None:
        self.active_cells.clear()
        self.update()
        self.coverage_changed.emit()

    def load_sample_curve(self) -> None:
        """Loads an S-curve path with bends and endpoints."""
        self.active_cells.clear()
        for c in range(2, 6):
            self.active_cells.add((c, 2))
        self.active_cells.add((5, 3))
        for c in range(5, 9):
            self.active_cells.add((c, 4))
        self.update()
        self.coverage_changed.emit()

    def _tile_aspect_dims(self) -> Tuple[int, int]:
        if self.active_rpg_autotile is not None:
            tw = max(8, int(getattr(self.active_rpg_autotile, "tile_size", self.tile_size) or self.tile_size))
            th = max(8, int(getattr(self.active_rpg_autotile, "tile_height", tw) or tw))
            return tw, th
        return self.tile_size, self.tile_size

    def _effective_cell_size(self) -> Tuple[int, int]:
        """Computes sharp pixel-art cell (w, h) preserving tile aspect ratio and zoom."""
        if self.cols <= 0 or self.rows <= 0:
            return self.tile_size, self.tile_size
        tw, th = self._tile_aspect_dims()
        pad = 16
        avail_w = max(self.cols * 16, self.width() - pad)
        avail_h = max(self.rows * 16, self.height() - pad)
        base_scale = min(avail_w / float(self.cols * tw), avail_h / float(self.rows * th))
        scale = max(0.25, base_scale * self.zoom_factor)
        cw = max(12, int(round(tw * scale)))
        ch = max(12, int(round(th * scale)))
        return cw, ch

    def _effective_tile_size(self) -> int:
        """Backward-compatible scalar cell size helper."""
        cw, ch = self._effective_cell_size()
        return min(cw, ch)

    def _grid_origin(self, cw: int, ch: int) -> Tuple[int, int]:
        grid_w = self.cols * cw
        grid_h = self.rows * ch
        ox = int(round((self.width() - grid_w) * 0.5 + self.pan_x))
        oy = int(round((self.height() - grid_h) * 0.5 + self.pan_y))
        return ox, oy

    def _cell_at(self, pos) -> Optional[Tuple[int, int]]:
        cw, ch = self._effective_cell_size()
        ox, oy = self._grid_origin(cw, ch)
        dx = pos.x() - ox
        dy = pos.y() - oy
        if dx < 0 or dy < 0:
            return None
        c = dx // cw
        r = dy // ch
        if 0 <= c < self.cols and 0 <= r < self.rows:
            return (int(c), int(r))
        return None

    def wheelEvent(self, event) -> None:
        delta = event.angleDelta().y()
        if delta > 0:
            self.zoom_in()
        elif delta < 0:
            self.zoom_out()
        event.accept()

    def mousePressEvent(self, event) -> None:
        if (
            event.button() == Qt.MouseButton.MiddleButton
            or (event.button() == Qt.MouseButton.LeftButton and self.tool_mode == "pan")
        ):
            self._is_panning = True
            self._pan_last_pos = event.pos()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return

        cell = self._cell_at(event.pos())
        if not cell:
            return
        self._is_mouse_down = True
        self._mouse_button = event.button()

        if event.button() == Qt.MouseButton.RightButton or self.tool_mode == "eraser":
            self.active_cells.discard(cell)
        else:
            self.active_cells.add(cell)

        self.update()
        self.coverage_changed.emit()

    def mouseMoveEvent(self, event) -> None:
        if self._is_panning and self._pan_last_pos is not None:
            delta = event.pos() - self._pan_last_pos
            self._pan_last_pos = event.pos()
            self.pan_x += delta.x()
            self.pan_y += delta.y()
            self.update()
            return

        cell = self._cell_at(event.pos())
        if cell != self._hover_cell:
            self._hover_cell = cell
            self.update()

        if not self._is_mouse_down or not cell:
            return

        if self._mouse_button == Qt.MouseButton.RightButton or self.tool_mode == "eraser":
            if cell in self.active_cells:
                self.active_cells.discard(cell)
                self.update()
                self.coverage_changed.emit()
        else:
            if cell not in self.active_cells:
                self.active_cells.add(cell)
                self.update()
                self.coverage_changed.emit()

    def mouseReleaseEvent(self, event) -> None:
        if self._is_panning:
            self._is_panning = False
            self._pan_last_pos = None
            self.setCursor(
                Qt.CursorShape.OpenHandCursor
                if self.tool_mode == "pan"
                else Qt.CursorShape.CrossCursor
            )
            return
        self._is_mouse_down = False
        self._mouse_button = None

    def leaveEvent(self, event) -> None:
        if self._hover_cell is not None:
            self._hover_cell = None
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        self._draw_canvas(painter)

    def render(self, painter: QPainter) -> None:
        """Compatibility method for tests checking widget render."""
        self._draw_canvas(painter)

    def _theme_colors(self) -> Tuple[QColor, QColor, QColor, QColor, QColor]:
        try:
            from ..theme_manager import get_theme_manager
            colors = get_theme_manager().current_theme.colors
            bg = QColor(colors.get("workspace_bg", "#18181b"))
            grid_c = QColor(colors.get("border", "#27272a"))
            grid_c.setAlpha(110)
            accent = QColor(colors.get("accent", "#9be36a"))
            muted = QColor(colors.get("text_muted", "#71717a"))
            border_c = QColor(colors.get("border", "#27272a"))
            return bg, grid_c, accent, muted, border_c
        except Exception:
            pal = self.palette()
            return (
                pal.window().color().darker(115),
                pal.mid().color(),
                pal.highlight().color(),
                pal.placeholderText().color(),
                pal.mid().color(),
            )

    def _draw_canvas(self, painter: QPainter) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        w = self.width()
        h = self.height()
        bg, grid_c, accent, muted, border_c = self._theme_colors()
        painter.fillRect(0, 0, w, h, bg)

        cw, ch = self._effective_cell_size()
        ox, oy = self._grid_origin(cw, ch)
        grid_w = self.cols * cw
        grid_h = self.rows * ch
        grid_rect = QRect(ox, oy, grid_w, grid_h)

        # Subtle checkerboard / viewport boundary
        board_bg = bg.darker(108) if bg.lightness() > 128 else bg.lighter(108)
        painter.fillRect(grid_rect, board_bg)

        # Grid lines
        if self.show_grid:
            grid_pen = QPen(grid_c, 1, Qt.PenStyle.SolidLine)
            painter.setPen(grid_pen)
            for c in range(self.cols + 1):
                x = ox + c * cw
                painter.drawLine(x, oy, x, oy + grid_h)
            for r in range(self.rows + 1):
                y = oy + r * ch
                painter.drawLine(ox, y, ox + grid_w, y)
        else:
            painter.setPen(QPen(border_c, 1))
            painter.drawRect(grid_rect)

        # Draw path tiles via RPG autotile engine (or complete multi-tile animated sprite!)
        if self.active_rpg_autotile and getattr(
            self.active_rpg_autotile, "is_animated_multi_tile_object", False
        ):
            active_anim = self._get_active_animation()
            if active_anim is not None and active_anim.frames and self.asset_manager is not None:
                f_idx = self.animation_scheduler.frame_index(active_anim)
                frame = active_anim.frames[max(0, min(len(active_anim.frames) - 1, f_idx))]
                src_pm = self.asset_manager.get_pixmap(
                    frame.asset_id or self.active_rpg_autotile.source_asset_id
                )
                if src_pm and not src_pm.isNull() and frame.source_w > 0 and frame.source_h > 0:
                    max_fw = max(f.source_w for f in active_anim.frames)
                    max_fh = max(f.source_h for f in active_anim.frames)
                    pad = 24
                    avail_w = max(16, grid_w - pad * 2)
                    avail_h = max(16, grid_h - pad * 2)
                    scale = min(
                        avail_w / float(max(1, max_fw)),
                        avail_h / float(max(1, max_fh)),
                    )
                    if scale >= 1.0:
                        scale = float(max(1, int(scale)))
                    dst_w = max(1, int(round(frame.source_w * scale)))
                    dst_h = max(1, int(round(frame.source_h * scale)))
                    dst_x = grid_rect.center().x() - dst_w // 2
                    dst_y = grid_rect.center().y() - dst_h // 2
                    dst_rect = QRect(dst_x, dst_y, dst_w, dst_h)
                    painter.drawPixmap(
                        dst_rect,
                        src_pm,
                        QRect(frame.source_x, frame.source_y, frame.source_w, frame.source_h),
                    )
                    painter.setPen(QPen(accent, 1, Qt.PenStyle.DashLine))
                    painter.drawRect(dst_rect)
                    # Crisp frame counter badge
                    badge = f"{f_idx + 1}/{len(active_anim.frames)} · {frame.source_w}×{frame.source_h} px"
                    painter.fillRect(QRect(ox + 6, oy + 6, 160, 20), QColor(15, 23, 42, 215))
                    painter.setPen(QColor("#e2e8f0"))
                    painter.setFont(QFont("Sans-Serif", 8, QFont.Weight.Bold))
                    painter.drawText(
                        QRect(ox + 10, oy + 6, 152, 20),
                        Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                        badge,
                    )
        elif self.active_rpg_autotile:
            evaluated_rpg = self.engine.evaluate_rpg_sandbox_grid(
                self.active_cells,
                self.active_rpg_autotile,
                self.cols,
                self.rows,
                asset_manager=self.asset_manager,
            )
            atlas_pm = self.active_rpg_autotile.atlas_pixmap
            active_anim = self._get_active_animation()
            for (c, r), tile_info in evaluated_rpg.items():
                rect = QRect(ox + c * cw, oy + r * ch, cw, ch)
                aid, sx, sy, sw, sh = tile_info
                src_pm = atlas_pm
                if active_anim is not None and aid == self.active_rpg_autotile.id:
                    f_idx = self.animation_scheduler.frame_index(active_anim, key=(c, r))
                    frame_pm = self.active_rpg_autotile.get_frame_atlas_pixmap(
                        f_idx, self.asset_manager
                    )
                    if frame_pm and not frame_pm.isNull():
                        src_pm = frame_pm
                elif (
                    aid != self.active_rpg_autotile.id
                    and self.asset_manager is not None
                    and hasattr(self.asset_manager, "get_pixmap")
                ):
                    custom_pm = self.asset_manager.get_pixmap(aid)
                    if custom_pm and not custom_pm.isNull():
                        src_pm = custom_pm
                if src_pm and not src_pm.isNull():
                    painter.drawPixmap(rect, src_pm, QRect(sx, sy, sw, sh))
                else:
                    painter.fillRect(rect, accent)
        else:
            painter.setPen(muted)
            painter.setFont(QFont("Sans-Serif", 9))
            painter.drawText(
                grid_rect,
                Qt.AlignmentFlag.AlignCenter,
                tr("path_gen.sandbox_select_prompt"),
            )

        # Hover cursor cell highlight
        if self._hover_cell is not None and self.tool_mode != "pan":
            hc, hr = self._hover_cell
            hrect = QRect(ox + hc * cw, oy + hr * ch, cw, ch)
            hcol = QColor(accent)
            hcol.setAlpha(45)
            painter.fillRect(hrect, hcol)
            painter.setPen(QPen(accent, 1))
            painter.drawRect(hrect.adjusted(0, 0, -1, -1))

        # Help hint when empty
        if not self.active_cells and self.active_rpg_autotile:
            painter.setPen(muted)
            painter.setFont(QFont("Sans-Serif", 9))
            painter.drawText(
                grid_rect,
                Qt.AlignmentFlag.AlignCenter,
                tr("path_gen.sandbox_draw_prompt"),
            )

        # Outer border
        painter.setPen(QPen(border_c, 1))
        painter.drawRect(0, 0, w - 1, h - 1)
