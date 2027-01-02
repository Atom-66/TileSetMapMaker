# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""
Integrated Pixel Art Editor dialog for TileSet Map Maker.

Supports two modes sharing one unified PixelEditorEngine and canvas:
1. Edit Source Tiles (single tile, tile block, or full tileset PNG)
2. Edit Map Pixels (non-destructive per-instance pixel masks & overrides on MapItem
   with full multi-layer live compositing, isolate/dim preview, and single-step Undo/Redo).
"""
import math
import os
from typing import Dict, Iterable, List, Optional, Set, Tuple

from PyQt6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QWheelEvent,
)
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QSplitter,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ...core.asset_manager import AssetManager
from ...core.history import HistoryManager, TileBatchCommand
from ...core.localization import tr
from ...core.pixel_editor import (
    PixelEditorEngine,
    apply_pixel_edits_to_qimage,
    bresenham_line,
    build_pixel_edits_from_diff,
    compute_brush_pixels,
    has_pixel_edits,
    inverse_transform_qimage_for_item,
    transform_qimage_for_item,
)
from ...core.render_engine import RenderEngine
from ...models.asset import Asset, TilesetConfig
from ...models.layer import Layer, MapItem
from ...models.project import Project
from ..dock_manager import configure_resizable_dialog, restore_dialog_geometry, save_dialog_geometry
from ..icons import IconFactory
from ..widgets.switch_toggle import SwitchToggle


# ==============================================================================
# PIXEL CANVAS WIDGET (NEAREST-NEIGHBOR, DUAL GRID, EXACT BRUSH PREVIEW)
# ==============================================================================
class PixelEditorCanvas(QWidget):
    """High-precision nearest-neighbor pixel art canvas with exact tool preview."""

    cursor_moved = pyqtSignal(int, int)
    color_picked = pyqtSignal(QColor)
    canvas_changed = pyqtSignal()
    zoom_changed = pyqtSignal(float)

    def __init__(self, dialog: "PixelEditorDialog", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.dialog = dialog
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(320, 280)

        self.zoom: float = 8.0
        self.pan_offset = QPointF(24.0, 24.0)
        self.show_pixel_grid: bool = True
        self.show_tile_grid: bool = True

        self.hover_px: int = -1
        self.hover_py: int = -1
        self._is_panning: bool = False
        self._pan_last = QPointF()
        self._dragging: bool = False
        self._last_draw_px: Optional[Tuple[int, int]] = None
        self._line_start: Optional[Tuple[int, int]] = None
        self._rect_start: Optional[Tuple[int, int]] = None
        self._lasso_points: List[Tuple[int, int]] = []
        self._move_last: Optional[Tuple[int, int]] = None

    def _canvas_size(self) -> Tuple[int, int]:
        return self.dialog.canvas_width, self.dialog.canvas_height

    def screen_to_pixel(self, pos: QPointF) -> Tuple[int, int]:
        x = (pos.x() - self.pan_offset.x()) / self.zoom
        y = (pos.y() - self.pan_offset.y()) / self.zoom
        return math.floor(x), math.floor(y)

    def fit_to_view(self) -> None:
        cw, ch = self._canvas_size()
        if cw <= 0 or ch <= 0 or self.width() <= 20 or self.height() <= 20:
            return
        zx = (self.width() - 48) / cw
        zy = (self.height() - 48) / ch
        self.zoom = max(1.0, min(48.0, min(zx, zy)))
        self.pan_offset = QPointF(
            (self.width() - cw * self.zoom) / 2.0,
            (self.height() - ch * self.zoom) / 2.0,
        )
        self.zoom_changed.emit(self.zoom)
        self.update()

    def set_zoom(self, new_zoom: float, anchor: Optional[QPointF] = None) -> None:
        clamped = max(1.0, min(64.0, float(new_zoom)))
        if abs(clamped - self.zoom) < 1e-4:
            return
        if anchor is None:
            anchor = QPointF(self.width() / 2.0, self.height() / 2.0)
        wx = (anchor.x() - self.pan_offset.x()) / self.zoom
        wy = (anchor.y() - self.pan_offset.y()) / self.zoom
        self.zoom = clamped
        self.pan_offset = QPointF(anchor.x() - wx * self.zoom, anchor.y() - wy * self.zoom)
        self.zoom_changed.emit(self.zoom)
        self.update()

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        factor = 1.25 if delta > 0 else 0.8
        self.set_zoom(self.zoom * factor, anchor=event.position())
        event.accept()

    def leaveEvent(self, event) -> None:
        self.hover_px = -1
        self.hover_py = -1
        self.update()
        super().leaveEvent(event)

    def _effective_selection_mask(self, engine: PixelEditorEngine) -> Optional[Set[Tuple[int, int]]]:
        allowed = self.dialog.allowed_edit_pixels
        if engine.selection and allowed is not None:
            return engine.selection & allowed
        if engine.selection:
            return engine.selection
        return allowed

    def _apply_tool_pixel_point(self, px: int, py: int, prev: Optional[Tuple[int, int]]) -> None:
        engine = self.dialog.active_engine()
        if engine is None or self.dialog.is_active_layer_locked():
            return
        tool = self.dialog.active_tool
        size = self.dialog.brush_size
        shape = self.dialog.brush_shape
        color = self.dialog.primary_color
        # Temporarily intersect engine.selection with allowed irregular map cells
        saved_sel = engine.selection
        eff_sel = self._effective_selection_mask(engine)
        if eff_sel is not None:
            engine.selection = eff_sel
        try:
            if prev is None:
                changed = engine.apply_brush_at(px, py, tool, size, shape, color=color)
            else:
                changed = engine.apply_stroke_line(prev[0], prev[1], px, py, tool, size, shape, color=color)
        finally:
            engine.selection = saved_sel
        if changed:
            self.canvas_changed.emit()
            self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        px, py = self.screen_to_pixel(pos)
        self.hover_px, self.hover_py = px, py
        tool = self.dialog.active_tool

        if event.button() == Qt.MouseButton.MiddleButton or (
            event.button() == Qt.MouseButton.LeftButton and tool == "pan"
        ):
            self._is_panning = True
            self._pan_last = pos
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return

        if event.button() == Qt.MouseButton.RightButton:
            # Quick eyedropper on right-click
            picked = self.dialog.sample_color_at(px, py)
            if picked is not None:
                self.color_picked.emit(picked)
            event.accept()
            return

        if event.button() != Qt.MouseButton.LeftButton:
            return

        engine = self.dialog.active_engine()
        if engine is None:
            return

        if tool == "eyedropper":
            picked = self.dialog.sample_color_at(px, py)
            if picked is not None:
                self.color_picked.emit(picked)
            event.accept()
            return

        if tool == "select_rect":
            self._dragging = True
            self._rect_start = (px, py)
            self.update()
            event.accept()
            return

        if tool == "select_lasso":
            self._dragging = True
            self._lasso_points = [(px, py)]
            self.update()
            event.accept()
            return

        if self.dialog.is_active_layer_locked():
            self.dialog.notify_locked_layer()
            event.accept()
            return

        if tool in ("pencil", "eraser", "restore"):
            self._dragging = True
            engine.begin_stroke()
            self._last_draw_px = (px, py)
            self._apply_tool_pixel_point(px, py, None)
            event.accept()
            return

        if tool == "line":
            self._dragging = True
            self._line_start = (px, py)
            self.update()
            event.accept()
            return

        if tool == "fill":
            saved_sel = engine.selection
            eff_sel = self._effective_selection_mask(engine)
            if eff_sel is not None:
                engine.selection = eff_sel
            try:
                changed = engine.flood_fill(px, py, self.dialog.primary_color, self.dialog.fill_tolerance)
            finally:
                engine.selection = saved_sel
            if changed:
                self.canvas_changed.emit()
                self.update()
            event.accept()
            return

        if tool == "move_selection":
            if engine.selection:
                self._dragging = True
                self._move_last = (px, py)
            event.accept()
            return

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        px, py = self.screen_to_pixel(pos)
        self.hover_px, self.hover_py = px, py
        self.cursor_moved.emit(px, py)

        if self._is_panning:
            diff = pos - self._pan_last
            self.pan_offset += diff
            self._pan_last = pos
            self.update()
            event.accept()
            return

        if self._dragging:
            tool = self.dialog.active_tool
            engine = self.dialog.active_engine()
            if engine is not None:
                if tool in ("pencil", "eraser", "restore"):
                    self._apply_tool_pixel_point(px, py, self._last_draw_px)
                    self._last_draw_px = (px, py)
                elif tool == "select_lasso":
                    if not self._lasso_points or self._lasso_points[-1] != (px, py):
                        self._lasso_points.append((px, py))
                elif tool == "move_selection" and self._move_last is not None:
                    dx = px - self._move_last[0]
                    dy = py - self._move_last[1]
                    if dx != 0 or dy != 0:
                        if engine.move_selection_pixels(dx, dy):
                            self.canvas_changed.emit()
                        self._move_last = (px, py)
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        px, py = self.screen_to_pixel(pos)
        if self._is_panning:
            self._is_panning = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            event.accept()
            return

        if not self._dragging:
            return
        self._dragging = False
        tool = self.dialog.active_tool
        engine = self.dialog.active_engine()
        cw, ch = self._canvas_size()

        if engine is not None:
            if tool in ("pencil", "eraser", "restore"):
                if engine.end_stroke():
                    self.canvas_changed.emit()
                self._last_draw_px = None
            elif tool == "line" and self._line_start is not None:
                engine.begin_stroke()
                saved_sel = engine.selection
                eff_sel = self._effective_selection_mask(engine)
                if eff_sel is not None:
                    engine.selection = eff_sel
                try:
                    engine.apply_stroke_line(
                        self._line_start[0], self._line_start[1], px, py,
                        "pencil", self.dialog.brush_size, self.dialog.brush_shape,
                        color=self.dialog.primary_color,
                    )
                finally:
                    engine.selection = saved_sel
                if engine.end_stroke():
                    self.canvas_changed.emit()
                self._line_start = None
            elif tool == "select_rect" and self._rect_start is not None:
                x0, y0 = self._rect_start
                min_x, max_x = max(0, min(x0, px)), min(cw - 1, max(x0, px))
                min_y, max_y = max(0, min(y0, py)), min(ch - 1, max(y0, py))
                new_sel = {(x, y) for y in range(min_y, max_y + 1) for x in range(min_x, max_x + 1)}
                mods = event.modifiers()
                if mods & Qt.KeyboardModifier.ShiftModifier:
                    engine.selection |= new_sel
                elif mods & Qt.KeyboardModifier.AltModifier:
                    engine.selection -= new_sel
                else:
                    engine.selection = new_sel
                self._rect_start = None
            elif tool == "select_lasso" and len(self._lasso_points) >= 3:
                poly = QPolygonF([QPointF(x + 0.5, y + 0.5) for x, y in self._lasso_points])
                path = QPainterPath()
                path.addPolygon(poly)
                path.closeSubpath()
                br = path.boundingRect()
                min_x = max(0, math.floor(br.left()))
                max_x = min(cw - 1, math.ceil(br.right()))
                min_y = max(0, math.floor(br.top()))
                max_y = min(ch - 1, math.ceil(br.bottom()))
                new_sel = {
                    (x, y)
                    for y in range(min_y, max_y + 1)
                    for x in range(min_x, max_x + 1)
                    if path.contains(QPointF(x + 0.5, y + 0.5))
                }
                mods = event.modifiers()
                if mods & Qt.KeyboardModifier.ShiftModifier:
                    engine.selection |= new_sel
                elif mods & Qt.KeyboardModifier.AltModifier:
                    engine.selection -= new_sel
                else:
                    engine.selection = new_sel
                self._lasso_points.clear()
            elif tool == "move_selection":
                self._move_last = None

        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.fillRect(self.rect(), QColor("#181a20"))

        cw, ch = self._canvas_size()
        if cw <= 0 or ch <= 0:
            return

        painter.save()
        painter.translate(self.pan_offset)
        painter.scale(self.zoom, self.zoom)

        # 1. Transparency checkerboard
        c1, c2 = QColor("#2a2d36"), QColor("#363a46")
        painter.fillRect(QRectF(0, 0, cw, ch), c1)
        chk = max(1, min(8, cw // 4 if cw >= 8 else 1))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(c2)
        for y in range(0, ch, chk):
            for x in range(0, cw, chk):
                if ((x // chk) + (y // chk)) % 2:
                    painter.drawRect(QRectF(x, y, min(chk, cw - x), min(chk, ch - y)))

        # 2. Composite image (nearest-neighbor, zero blur)
        comp = self.dialog.compose_display_image()
        painter.drawImage(QRectF(0, 0, cw, ch), comp)

        # 3. Dim non-editable cells if irregular map selection
        if self.dialog.allowed_edit_pixels is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 120))
            tw, th = self.dialog.tile_w, self.dialog.tile_h
            for r in range(self.dialog.grid_rows):
                for c in range(self.dialog.grid_cols):
                    if (c * tw, r * th) not in self.dialog.allowed_edit_pixels:
                        painter.drawRect(QRectF(c * tw, r * th, tw, th))

        # 4. Pixel Grid (only when zoom >= 5 so it never clutters small zooms)
        if self.show_pixel_grid and self.zoom >= 5.0:
            pen = QPen(QColor(255, 255, 255, 38))
            pen.setCosmetic(True)
            painter.setPen(pen)
            for x in range(1, cw):
                painter.drawLine(QPointF(x, 0), QPointF(x, ch))
            for y in range(1, ch):
                painter.drawLine(QPointF(0, y), QPointF(cw, y))

        from ..styles import get_canvas_theme_colors

        tc = get_canvas_theme_colors()
        accent_hover = QColor(tc.get("accent_hover", "#b7f38a"))
        accent_sel = QColor(tc.get("selection_border", "#9be36a"))

        # 5. Tile Grid
        if self.show_tile_grid and self.dialog.tile_w > 0 and self.dialog.tile_h > 0:
            tcol = QColor(accent_hover)
            tcol.setAlpha(170)
            tpen = QPen(tcol)
            tpen.setCosmetic(True)
            tpen.setWidthF(1.5)
            painter.setPen(tpen)
            for x in range(0, cw + 1, self.dialog.tile_w):
                painter.drawLine(QPointF(x, 0), QPointF(x, ch))
            for y in range(0, ch + 1, self.dialog.tile_h):
                painter.drawLine(QPointF(0, y), QPointF(cw, y))

        # 6. Active pixel selection overlay
        engine = self.dialog.active_engine()
        if engine is not None and engine.selection:
            painter.setPen(Qt.PenStyle.NoPen)
            sel_fill = QColor(accent_sel)
            sel_fill.setAlpha(55)
            painter.setBrush(sel_fill)
            for sx, sy in engine.selection:
                painter.drawRect(QRectF(sx, sy, 1, 1))

        # 7. Active drag previews (rect selection / line / lasso)
        if self._dragging and self._rect_start is not None:
            x0, y0 = self._rect_start
            rx0, rx1 = min(x0, self.hover_px), max(x0, self.hover_px)
            ry0, ry1 = min(y0, self.hover_py), max(y0, self.hover_py)
            spen = QPen(accent_hover)
            spen.setCosmetic(True)
            painter.setPen(spen)
            drag_fill = QColor(accent_hover)
            drag_fill.setAlpha(40)
            painter.setBrush(drag_fill)
            painter.drawRect(QRectF(rx0, ry0, rx1 - rx0 + 1, ry1 - ry0 + 1))

        if self._dragging and self._line_start is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self.dialog.primary_color)
            for lx, ly in bresenham_line(self._line_start[0], self._line_start[1], self.hover_px, self.hover_py):
                for bx, by in compute_brush_pixels(lx, ly, self.dialog.brush_size, self.dialog.brush_shape, cw, ch):
                    painter.drawRect(QRectF(bx, by, 1, 1))

        # 8. Exact shared-footprint hover preview (ZERO offset from real action!)
        if self.underMouse() and 0 <= self.hover_px < cw and 0 <= self.hover_py < ch:
            tool = self.dialog.active_tool
            if tool in ("pencil", "eraser", "restore"):
                eff_sel = self._effective_selection_mask(engine) if engine is not None else None
                preview_pixels = compute_brush_pixels(
                    self.hover_px, self.hover_py,
                    self.dialog.brush_size, self.dialog.brush_shape,
                    cw, ch, eff_sel,
                )
                if preview_pixels:
                    if tool == "eraser":
                        fill_c = QColor(239, 68, 68, 70)
                        edge_c = QColor(239, 68, 68, 235)
                    elif tool == "restore":
                        fill_c = QColor(34, 197, 94, 70)
                        edge_c = QColor(34, 197, 94, 235)
                    else:
                        fill_c = QColor(self.dialog.primary_color)
                        fill_c.setAlpha(140)
                        edge_c = QColor(255, 255, 255, 220)

                    ep = QPen(edge_c)
                    ep.setCosmetic(True)
                    painter.setPen(ep)
                    painter.setBrush(fill_c)
                    for bx, by in preview_pixels:
                        painter.drawRect(QRectF(bx, by, 1, 1))

        painter.restore()


# ==============================================================================
# INTEGRATED PIXEL EDITOR DIALOG (SOURCE TILES + MAP PIXELS MODES)
# ==============================================================================
class PixelEditorDialog(QDialog):
    """
    Unified integrated pixel editor supporting both:
    - mode='source': Edit Source Tiles (single tile, tile block, or entire tileset)
    - mode='map':    Edit Map Pixels (non-destructive per-instance edits on MapItem)
    """

    def __init__(
        self,
        *,
        mode: str,
        title_label: str,
        tile_w: int,
        tile_h: int,
        grid_cols: int,
        grid_rows: int,
        asset_manager: AssetManager,
        render_engine: RenderEngine,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.mode = mode  # 'source' or 'map'
        self.title_label = title_label
        self.tile_w = max(1, int(tile_w))
        self.tile_h = max(1, int(tile_h))
        self.grid_cols = max(1, int(grid_cols))
        self.grid_rows = max(1, int(grid_rows))
        self.canvas_width = self.grid_cols * self.tile_w
        self.canvas_height = self.grid_rows * self.tile_h
        self.asset_manager = asset_manager
        self.render_engine = render_engine

        # Tool state
        self.active_tool: str = "eraser" if mode == "map" else "pencil"
        self.brush_size: int = 1
        self.brush_shape: str = "square"
        self.fill_tolerance: int = 0
        self.primary_color = QColor(255, 255, 255, 255)
        self.secondary_color = QColor(0, 0, 0, 255)
        self.sample_all_layers: bool = False

        # Layer state (source mode has 1 synthetic layer; map mode has all non-group map layers)
        self.engines: Dict[str, PixelEditorEngine] = {}
        self.layer_order: List[str] = []  # bottom-to-top
        self.layer_names: Dict[str, str] = {}
        self.layer_locked: Dict[str, bool] = {}
        self.layer_opacity: Dict[str, float] = {}
        self.layer_preview_visible: Dict[str, bool] = {}
        self.active_layer_id: str = ""
        self.isolate_active_layer: bool = False
        self.helper_layers_opacity: float = 1.0
        self.allowed_edit_pixels: Optional[Set[Tuple[int, int]]] = None

        # Mode-specific context
        self._source_asset: Optional[Asset] = None
        self._source_rect_px: Optional[QRect] = None
        self._project: Optional[Project] = None
        self._history_manager: Optional[HistoryManager] = None
        self._selected_map_cells: Set[Tuple[int, int]] = set()
        self._map_origin_col: int = 0
        self._map_origin_row: int = 0
        self._map_cell_originals: Dict[Tuple[str, int, int], QImage] = {}
        self.saved_new_asset: Optional[Asset] = None

        configure_resizable_dialog(self)
        self.setWindowTitle(tr("pixel_editor.title", mode=self._mode_display_name(), name=title_label))
        self.resize(1120, 740)

    def _mode_display_name(self) -> str:
        return (
            tr("pixel_editor.mode_map")
            if self.mode == "map"
            else tr("pixel_editor.mode_source")
        )

    # ------------------------------------------------------------------
    # FACTORY CONSTRUCTORS
    # ------------------------------------------------------------------
    @classmethod
    def for_source_asset(
        cls,
        asset: Asset,
        asset_manager: AssetManager,
        render_engine: RenderEngine,
        selected_rect_px: Optional[QRect] = None,
        parent: Optional[QWidget] = None,
    ) -> Optional["PixelEditorDialog"]:
        src_img = asset_manager.get_image(asset.id)
        if src_img is None or src_img.isNull():
            return None
        cfg = asset.tileset_config or TilesetConfig(tile_width=32, tile_height=32)
        tw, th = max(1, cfg.tile_width), max(1, cfg.tile_height)
        if selected_rect_px is not None and selected_rect_px.isValid():
            sub_rect = selected_rect_px.intersected(QRect(0, 0, src_img.width(), src_img.height()))
            work_img = src_img.copy(sub_rect)
        else:
            sub_rect = QRect(0, 0, src_img.width(), src_img.height())
            work_img = src_img.copy()

        gcols = max(1, math.ceil(work_img.width() / tw))
        grows = max(1, math.ceil(work_img.height() / th))
        dlg = cls(
            mode="source",
            title_label=asset.name,
            tile_w=tw,
            tile_h=th,
            grid_cols=gcols,
            grid_rows=grows,
            asset_manager=asset_manager,
            render_engine=render_engine,
            parent=parent,
        )
        dlg.canvas_width = work_img.width()
        dlg.canvas_height = work_img.height()
        dlg._source_asset = asset
        dlg._source_rect_px = sub_rect
        dlg.engines["source"] = PixelEditorEngine(work_img, work_img.copy())
        dlg.layer_order = ["source"]
        dlg.layer_names["source"] = asset.name
        dlg.layer_locked["source"] = False
        dlg.layer_opacity["source"] = 1.0
        dlg.layer_preview_visible["source"] = True
        dlg.active_layer_id = "source"
        dlg._build_ui()
        return dlg

    @classmethod
    def for_map_selection(
        cls,
        project: Project,
        render_engine: RenderEngine,
        asset_manager: AssetManager,
        history_manager: HistoryManager,
        selected_cells: Iterable[Tuple[int, int]],
        parent: Optional[QWidget] = None,
    ) -> Optional["PixelEditorDialog"]:
        valid = {
            (int(c), int(r))
            for c, r in selected_cells
            if 0 <= int(c) < project.map_width and 0 <= int(r) < project.map_height
        }
        if not valid:
            return None

        min_c = min(c for c, _ in valid)
        max_c = max(c for c, _ in valid)
        min_r = min(r for _, r in valid)
        max_r = max(r for _, r in valid)
        gcols = max_c - min_c + 1
        grows = max_r - min_r + 1
        tw = int(getattr(project, "tile_width", project.tile_size) or project.tile_size)
        th = int(getattr(project, "tile_height", project.tile_size) or project.tile_size)

        active_map = project.get_active_map()
        dlg = cls(
            mode="map",
            title_label=active_map.name if active_map else project.name,
            tile_w=tw,
            tile_h=th,
            grid_cols=gcols,
            grid_rows=grows,
            asset_manager=asset_manager,
            render_engine=render_engine,
            parent=parent,
        )
        dlg._project = project
        dlg._history_manager = history_manager
        dlg._selected_map_cells = valid
        dlg._map_origin_col = min_c
        dlg._map_origin_row = min_r

        # If irregular selection, restrict editable pixels strictly to selected cells
        if len(valid) < gcols * grows:
            allowed: Set[Tuple[int, int]] = set()
            for c, r in valid:
                ox = (c - min_c) * tw
                oy = (r - min_r) * th
                for y in range(oy, oy + th):
                    for x in range(ox, ox + tw):
                        allowed.add((x, y))
            dlg.allowed_edit_pixels = allowed

        cw, ch = gcols * tw, grows * th
        active_layer = project.get_active_layer()

        for lyr in project.layers:
            if getattr(lyr, "is_group", False):
                continue
            orig_canvas = QImage(cw, ch, QImage.Format.Format_ARGB32)
            orig_canvas.fill(QColor(0, 0, 0, 0))
            curr_canvas = QImage(cw, ch, QImage.Format.Format_ARGB32)
            curr_canvas.fill(QColor(0, 0, 0, 0))

            p_orig = QPainter(orig_canvas)
            p_curr = QPainter(curr_canvas)
            for c, r in valid:
                item = lyr.get_tile(c, r)
                if item is None:
                    continue
                raw_tile = dlg._extract_raw_tile_image(item)
                if raw_tile is None:
                    continue
                ox = (c - min_c) * tw
                oy = (r - min_r) * th
                # Render original (transformed, without pixel_edits)
                orig_t = transform_qimage_for_item(raw_tile, item.rotation, item.flip_x, item.flip_y)
                if orig_t.width() != tw or orig_t.height() != th:
                    orig_t = orig_t.scaled(tw, th, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
                p_orig.drawImage(ox, oy, orig_t)
                dlg._map_cell_originals[(lyr.id, c, r)] = orig_t

                # Render current (with existing pixel_edits applied before transform)
                if has_pixel_edits(item.pixel_edits):
                    edited_local = apply_pixel_edits_to_qimage(raw_tile, item.pixel_edits)
                    curr_t = transform_qimage_for_item(edited_local, item.rotation, item.flip_x, item.flip_y)
                    if curr_t.width() != tw or curr_t.height() != th:
                        curr_t = curr_t.scaled(tw, th, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)
                    p_curr.drawImage(ox, oy, curr_t)
                else:
                    p_curr.drawImage(ox, oy, orig_t)
            p_orig.end()
            p_curr.end()

            dlg.engines[lyr.id] = PixelEditorEngine(curr_canvas, orig_canvas)
            dlg.layer_order.append(lyr.id)
            dlg.layer_names[lyr.id] = lyr.name
            dlg.layer_locked[lyr.id] = bool(lyr.locked or project.get_effective_locked(lyr))
            dlg.layer_opacity[lyr.id] = float(project.get_effective_opacity(lyr))
            dlg.layer_preview_visible[lyr.id] = bool(project.get_effective_visible(lyr))

        if active_layer is not None and active_layer.id in dlg.engines:
            dlg.active_layer_id = active_layer.id
        elif dlg.layer_order:
            dlg.active_layer_id = dlg.layer_order[-1]

        dlg._build_ui()
        return dlg

    def _extract_raw_tile_image(self, item: MapItem) -> Optional[QImage]:
        pm = self.asset_manager.get_pixmap(item.asset_id)
        if (pm is None or pm.isNull()) and self.render_engine.autotile_engine is not None:
            at = self.render_engine.autotile_engine.get_rpg_autotile(item.asset_id)
            if at is not None:
                pm = at.get_atlas_pixmap(self.asset_manager)
        if pm is None or pm.isNull():
            return None
        sub = pm.copy(int(item.source_x), int(item.source_y), int(item.source_w), int(item.source_h))
        return sub.toImage().convertToFormat(QImage.Format.Format_ARGB32)

    # ------------------------------------------------------------------
    # ENGINE & COMPOSITING HELPERS
    # ------------------------------------------------------------------
    def active_engine(self) -> Optional[PixelEditorEngine]:
        return self.engines.get(self.active_layer_id)

    def is_active_layer_locked(self) -> bool:
        return bool(self.layer_locked.get(self.active_layer_id, False))

    def notify_locked_layer(self) -> None:
        QMessageBox.information(
            self,
            tr("pixel_editor.locked_title"),
            tr("pixel_editor.locked_msg"),
        )

    def compose_display_image(self, *, ignore_preview_dim: bool = False) -> QImage:
        out = QImage(self.canvas_width, self.canvas_height, QImage.Format.Format_ARGB32_Premultiplied)
        out.fill(Qt.GlobalColor.transparent)
        painter = QPainter(out)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        for lid in self.layer_order:
            is_active = (lid == self.active_layer_id)
            if self.isolate_active_layer and not is_active and not ignore_preview_dim:
                continue
            if not self.layer_preview_visible.get(lid, True) and not (is_active and self.isolate_active_layer):
                continue
            eng = self.engines.get(lid)
            if eng is None:
                continue
            op = self.layer_opacity.get(lid, 1.0)
            if not is_active and not ignore_preview_dim:
                op *= self.helper_layers_opacity
            painter.setOpacity(max(0.0, min(1.0, op)))
            painter.drawImage(0, 0, eng.image)
        painter.end()
        return out

    def sample_color_at(self, px: int, py: int) -> Optional[QColor]:
        if not (0 <= px < self.canvas_width and 0 <= py < self.canvas_height):
            return None
        if self.sample_all_layers or self.mode == "source":
            img = self.compose_display_image(ignore_preview_dim=True)
            return img.pixelColor(px, py)
        eng = self.active_engine()
        return eng.image.pixelColor(px, py) if eng is not None else None

    # ------------------------------------------------------------------
    # UI CONSTRUCTION
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        # === TOP BAR ===
        top_bar = QHBoxLayout()
        top_bar.setSpacing(6)

        lbl_info = QLabel(
            f"<b>{self._mode_display_name()}</b> — {self.title_label}  ({self.canvas_width}×{self.canvas_height} px)"
        )
        top_bar.addWidget(lbl_info)
        top_bar.addStretch()

        self.lbl_cursor = QLabel("px: -,-")
        self.lbl_cursor.setMinimumWidth(84)
        top_bar.addWidget(self.lbl_cursor)

        self.btn_undo = QToolButton()
        self.btn_undo.setIcon(IconFactory.get_icon("undo", 16))
        self.btn_undo.setToolTip(
            tr("tooltip.with_shortcut", label=tr("action.undo"), shortcut="Ctrl+Z")
        )
        self.btn_undo.clicked.connect(self._do_undo)
        top_bar.addWidget(self.btn_undo)

        self.btn_redo = QToolButton()
        self.btn_redo.setIcon(IconFactory.get_icon("redo", 16))
        self.btn_redo.setToolTip(
            tr("tooltip.with_shortcut", label=tr("action.redo"), shortcut="Ctrl+Y")
        )
        self.btn_redo.clicked.connect(self._do_redo)
        top_bar.addWidget(self.btn_redo)

        self.btn_zoom_out = QToolButton()
        self.btn_zoom_out.setIcon(IconFactory.get_icon("zoom-out", 16))
        self.btn_zoom_out.setToolTip(tr("action.zoom_out"))
        self.btn_zoom_out.clicked.connect(lambda: self.canvas.set_zoom(self.canvas.zoom * 0.8))
        top_bar.addWidget(self.btn_zoom_out)

        self.lbl_zoom = QLabel("800%")
        self.lbl_zoom.setMinimumWidth(46)
        self.lbl_zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top_bar.addWidget(self.lbl_zoom)

        self.btn_zoom_in = QToolButton()
        self.btn_zoom_in.setIcon(IconFactory.get_icon("zoom-in", 16))
        self.btn_zoom_in.setToolTip(tr("action.zoom_in"))
        self.btn_zoom_in.clicked.connect(lambda: self.canvas.set_zoom(self.canvas.zoom * 1.25))
        top_bar.addWidget(self.btn_zoom_in)

        self.btn_fit = QToolButton()
        self.btn_fit.setIcon(IconFactory.get_icon("fit", 16))
        self.btn_fit.setToolTip(tr("action.fit"))
        self.btn_fit.clicked.connect(lambda: self.canvas.fit_to_view())
        top_bar.addWidget(self.btn_fit)

        self.btn_pixel_grid = QToolButton()
        self.btn_pixel_grid.setCheckable(True)
        self.btn_pixel_grid.setChecked(True)
        self.btn_pixel_grid.setIcon(IconFactory.get_icon("grid", 16))
        self.btn_pixel_grid.setToolTip(tr("pixel_editor.toggle_pixel_grid"))
        self.btn_pixel_grid.toggled.connect(self._toggle_pixel_grid)
        top_bar.addWidget(self.btn_pixel_grid)

        self.btn_tile_grid = QToolButton()
        self.btn_tile_grid.setCheckable(True)
        self.btn_tile_grid.setChecked(True)
        self.btn_tile_grid.setIcon(IconFactory.get_icon("grid-3x3", 16))
        self.btn_tile_grid.setToolTip(tr("pixel_editor.toggle_tile_grid"))
        self.btn_tile_grid.toggled.connect(self._toggle_tile_grid)
        top_bar.addWidget(self.btn_tile_grid)

        root.addLayout(top_bar)

        # === MIDDLE: LEFT TOOLS | CENTER CANVAS | RIGHT INSPECTOR ===
        mid = QHBoxLayout()
        mid.setSpacing(6)

        # Left Tool Strip
        tool_frame = QFrame()
        tool_layout = QVBoxLayout(tool_frame)
        tool_layout.setContentsMargins(4, 4, 4, 4)
        tool_layout.setSpacing(4)

        self._tool_group = QButtonGroup(self)
        self._tool_group.setExclusive(True)
        tools_spec = [
            ("pencil", "pencil", tr("pixel_editor.tool.pencil"), "B"),
            ("eraser", "eraser", tr("pixel_editor.tool.eraser"), "E"),
            ("restore", "refresh", tr("pixel_editor.tool.restore"), "R"),
            ("eyedropper", "eyedropper", tr("pixel_editor.tool.eyedropper"), "I"),
            ("fill", "bucket", tr("pixel_editor.tool.fill"), "G"),
            ("line", "line", tr("pixel_editor.tool.line"), "L"),
            ("select_rect", "select", tr("pixel_editor.tool.select_rect"), "M"),
            ("select_lasso", "wand", tr("pixel_editor.tool.select_lasso"), "W"),
            ("move_selection", "move", tr("pixel_editor.tool.move"), "V"),
            ("pan", "arrows-maximize", tr("pixel_editor.tool.pan"), "H"),
        ]
        self._tool_buttons: Dict[str, QToolButton] = {}
        for key, icon_name, label, sc in tools_spec:
            btn = QToolButton()
            btn.setCheckable(True)
            btn.setIcon(IconFactory.get_icon(icon_name, 18))
            btn.setFixedSize(34, 34)
            btn.setToolTip(f"{label} ({sc})")
            btn.clicked.connect(lambda _ch, k=key: self._select_tool(k))
            self._tool_group.addButton(btn)
            self._tool_buttons[key] = btn
            tool_layout.addWidget(btn)
        tool_layout.addStretch()
        mid.addWidget(tool_frame)

        # Center Canvas
        self.canvas = PixelEditorCanvas(self)
        self.canvas.cursor_moved.connect(lambda x, y: self.lbl_cursor.setText(f"px: {x}, {y}"))
        self.canvas.color_picked.connect(self._set_primary_color)
        self.canvas.canvas_changed.connect(self._refresh_previews_and_buttons)
        self.canvas.zoom_changed.connect(lambda z: self.lbl_zoom.setText(f"{int(round(z * 100))}%"))
        mid.addWidget(self.canvas, 1)

        # Right Panel (scrollable for small windows / high DPI)
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setFrameShape(QFrame.Shape.NoFrame)
        right_scroll.setFixedWidth(268)
        right_container = QWidget()
        right_layout = QVBoxLayout(right_container)
        right_layout.setContentsMargins(4, 2, 4, 2)
        right_layout.setSpacing(8)

        # Tool Options
        grp_tool = QGroupBox(tr("pixel_editor.tool_options"))
        tf = QFormLayout(grp_tool)
        tf.setSpacing(5)
        self.spin_size = QSpinBox()
        self.spin_size.setRange(1, 32)
        self.spin_size.setValue(1)
        self.spin_size.setSuffix(" px")
        self.spin_size.valueChanged.connect(self._on_brush_size_changed)
        tf.addRow(tr("pixel_editor.size"), self.spin_size)

        self.combo_shape = QComboBox()
        self.combo_shape.addItem(tr("pixel_editor.shape_square"), "square")
        self.combo_shape.addItem(tr("pixel_editor.shape_circle"), "circle")
        self.combo_shape.currentIndexChanged.connect(
            lambda: setattr(self, "brush_shape", self.combo_shape.currentData())
        )
        tf.addRow(tr("pixel_editor.shape"), self.combo_shape)

        self.spin_tol = QSpinBox()
        self.spin_tol.setRange(0, 255)
        self.spin_tol.setValue(0)
        self.spin_tol.valueChanged.connect(lambda v: setattr(self, "fill_tolerance", int(v)))
        tf.addRow(tr("pixel_editor.tolerance"), self.spin_tol)

        self.chk_sample_all = SwitchToggle(tr("pixel_editor.sample_all_layers"), checked=False)
        self.chk_sample_all.toggled.connect(lambda v: setattr(self, "sample_all_layers", bool(v)))
        tf.addRow(self.chk_sample_all)
        right_layout.addWidget(grp_tool)

        # Color & Palette
        grp_color = QGroupBox(tr("pixel_editor.color"))
        cl = QVBoxLayout(grp_color)
        cl.setSpacing(6)
        c_row = QHBoxLayout()
        self.btn_primary_color = QPushButton()
        self.btn_primary_color.setFixedSize(36, 28)
        self.btn_primary_color.clicked.connect(self._pick_primary_color_dialog)
        self.btn_swap_colors = QToolButton()
        self.btn_swap_colors.setIcon(IconFactory.get_icon("flip-horizontal", 14))
        self.btn_swap_colors.setToolTip(tr("pixel_editor.swap_colors"))
        self.btn_swap_colors.clicked.connect(self._swap_colors)
        self.btn_secondary_color = QPushButton()
        self.btn_secondary_color.setFixedSize(28, 24)
        self.btn_secondary_color.clicked.connect(self._pick_secondary_color_dialog)
        self.edit_hex = QLineEdit("#FFFFFF")
        self.edit_hex.setMaximumWidth(84)
        self.edit_hex.editingFinished.connect(self._on_hex_edited)
        c_row.addWidget(self.btn_primary_color)
        c_row.addWidget(self.btn_swap_colors)
        c_row.addWidget(self.btn_secondary_color)
        c_row.addWidget(self.edit_hex, 1)
        cl.addLayout(c_row)

        alpha_row = QHBoxLayout()
        alpha_row.addWidget(QLabel("A:"))
        self.slider_alpha = QSlider(Qt.Orientation.Horizontal)
        self.slider_alpha.setRange(0, 255)
        self.slider_alpha.setValue(255)
        self.slider_alpha.valueChanged.connect(self._on_alpha_changed)
        self.lbl_alpha = QLabel("255")
        self.lbl_alpha.setMinimumWidth(28)
        alpha_row.addWidget(self.slider_alpha, 1)
        alpha_row.addWidget(self.lbl_alpha)
        cl.addLayout(alpha_row)

        # Quick swatches
        sw_grid = QGridLayout()
        sw_grid.setSpacing(2)
        swatches = [
            "#000000", "#ffffff", "#7f7f7f", "#ef4444", "#f97316", "#eab308",
            "#22c55e", "#14b8a6", "#3b82f6", "#8b5cf6", "#ec4899", "#8b5a2b",
        ]
        for idx, hex_c in enumerate(swatches):
            sb = QPushButton()
            sb.setFixedSize(18, 18)
            sb.setStyleSheet(f"background:{hex_c}; border:1px solid #444; border-radius:2px;")
            sb.clicked.connect(lambda _ch, hc=hex_c: self._set_primary_color(QColor(hc)))
            sw_grid.addWidget(sb, idx // 6, idx % 6)
        cl.addLayout(sw_grid)
        right_layout.addWidget(grp_color)

        # Transforms & Restore
        grp_ops = QGroupBox(tr("pixel_editor.transforms"))
        ol = QGridLayout(grp_ops)
        ol.setSpacing(4)
        btn_fh = QPushButton(IconFactory.get_icon("flip-horizontal", 14), "")
        btn_fh.setToolTip(tr("pixel_editor.flip_h"))
        btn_fh.clicked.connect(lambda: self._apply_transform("flip_h"))
        btn_fv = QPushButton(IconFactory.get_icon("flip-vertical", 14), "")
        btn_fv.setToolTip(tr("pixel_editor.flip_v"))
        btn_fv.clicked.connect(lambda: self._apply_transform("flip_v"))
        btn_r90 = QPushButton(IconFactory.get_icon("rotate", 14), "90°")
        btn_r90.setToolTip(tr("pixel_editor.rot_90"))
        btn_r90.clicked.connect(lambda: self._apply_transform("rot_90"))
        btn_restore_all = QPushButton(IconFactory.get_icon("refresh", 14), tr("pixel_editor.reset_layer"))
        btn_restore_all.setToolTip(tr("pixel_editor.reset_layer_tooltip"))
        btn_restore_all.clicked.connect(self._reset_active_layer_pixels)
        ol.addWidget(btn_fh, 0, 0)
        ol.addWidget(btn_fv, 0, 1)
        ol.addWidget(btn_r90, 0, 2)
        ol.addWidget(btn_restore_all, 1, 0, 1, 3)
        right_layout.addWidget(grp_ops)

        # Map Layers Section (only in Map mode)
        if self.mode == "map":
            grp_layers = QGroupBox(tr("dock.layers"))
            ll = QVBoxLayout(grp_layers)
            ll.setSpacing(5)
            self.list_layers = QListWidget()
            self.list_layers.setMaximumHeight(140)
            for lid in reversed(self.layer_order):
                name = self.layer_names[lid]
                if self.layer_locked.get(lid, False):
                    name += f" [{tr('pixel_editor.locked_tag')}]"
                item = QListWidgetItem(name)
                item.setData(Qt.ItemDataRole.UserRole, lid)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(
                    Qt.CheckState.Checked if self.layer_preview_visible.get(lid, True) else Qt.CheckState.Unchecked
                )
                self.list_layers.addItem(item)
                if lid == self.active_layer_id:
                    self.list_layers.setCurrentItem(item)
            self.list_layers.currentItemChanged.connect(self._on_layer_selected)
            self.list_layers.itemChanged.connect(self._on_layer_check_changed)
            ll.addWidget(self.list_layers)

            self.chk_isolate = SwitchToggle(tr("pixel_editor.isolate_layer"), checked=False)
            self.chk_isolate.toggled.connect(self._on_isolate_toggled)
            ll.addWidget(self.chk_isolate)

            dim_row = QHBoxLayout()
            dim_row.addWidget(QLabel(tr("pixel_editor.helper_opacity")))
            self.slider_helper_op = QSlider(Qt.Orientation.Horizontal)
            self.slider_helper_op.setRange(15, 100)
            self.slider_helper_op.setValue(100)
            self.slider_helper_op.valueChanged.connect(self._on_helper_opacity_changed)
            dim_row.addWidget(self.slider_helper_op, 1)
            ll.addLayout(dim_row)
            right_layout.addWidget(grp_layers)

        # 1:1 Live Preview
        grp_prev = QGroupBox(tr("pixel_editor.preview_1to1"))
        pl = QVBoxLayout(grp_prev)
        self.lbl_preview = QLabel()
        self.lbl_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_preview.setMinimumHeight(72)
        pl.addWidget(self.lbl_preview)
        right_layout.addWidget(grp_prev)

        right_layout.addStretch()
        right_scroll.setWidget(right_container)
        mid.addWidget(right_scroll)
        root.addLayout(mid, 1)

        # === BOTTOM BAR ===
        bot = QHBoxLayout()
        bot.setSpacing(8)
        self.btn_save_new = QPushButton(
            IconFactory.get_icon("save-as", 16),
            tr("pixel_editor.save_as_new_tileset") if self.mode == "source" else tr("pixel_editor.save_as_new_tile"),
        )
        self.btn_save_new.clicked.connect(self._save_as_new_asset)
        bot.addWidget(self.btn_save_new)
        bot.addStretch()

        self.btn_cancel = QPushButton(IconFactory.get_icon("close", 14), tr("button.cancel"))
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_apply = QPushButton(IconFactory.get_icon("check", 16), tr("pixel_editor.apply"))
        self.btn_apply.setDefault(True)
        self.btn_apply.clicked.connect(self._apply_changes)
        bot.addWidget(self.btn_cancel)
        bot.addWidget(self.btn_apply)
        root.addLayout(bot)

        self._select_tool(self.active_tool)
        self._update_color_buttons()
        self._refresh_previews_and_buttons()
        restore_dialog_geometry(self, "pixel_editor_dialog", QSize(1120, 740))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.canvas.fit_to_view()

    def closeEvent(self, event) -> None:
        save_dialog_geometry(self, "pixel_editor_dialog")
        super().closeEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        mods = event.modifiers()
        if mods & Qt.KeyboardModifier.ControlModifier:
            if key == Qt.Key.Key_Z:
                self._do_undo()
                return
            if key == Qt.Key.Key_Y:
                self._do_redo()
                return
            if key == Qt.Key.Key_C:
                eng = self.active_engine()
                if eng:
                    eng.copy_selection()
                return
            if key == Qt.Key.Key_X:
                eng = self.active_engine()
                if eng and not self.is_active_layer_locked():
                    if eng.cut_selection():
                        self._refresh_previews_and_buttons()
                return
            if key == Qt.Key.Key_V:
                eng = self.active_engine()
                if eng and not self.is_active_layer_locked():
                    if eng.paste_clipboard():
                        self._refresh_previews_and_buttons()
                return
        if key == Qt.Key.Key_Delete:
            eng = self.active_engine()
            if eng and not self.is_active_layer_locked() and eng.delete_selection():
                self._refresh_previews_and_buttons()
            return
        if key == Qt.Key.Key_Escape:
            eng = self.active_engine()
            if eng and eng.selection:
                eng.selection.clear()
                self.canvas.update()
                return
        shortcut_map = {
            Qt.Key.Key_B: "pencil",
            Qt.Key.Key_E: "eraser",
            Qt.Key.Key_R: "restore",
            Qt.Key.Key_I: "eyedropper",
            Qt.Key.Key_G: "fill",
            Qt.Key.Key_L: "line",
            Qt.Key.Key_M: "select_rect",
            Qt.Key.Key_W: "select_lasso",
            Qt.Key.Key_V: "move_selection",
            Qt.Key.Key_H: "pan",
        }
        if not mods and key in shortcut_map:
            self._select_tool(shortcut_map[key])
            return
        super().keyPressEvent(event)

    # ------------------------------------------------------------------
    # UI SLOTS
    # ------------------------------------------------------------------
    def _select_tool(self, tool_key: str) -> None:
        self.active_tool = tool_key
        btn = self._tool_buttons.get(tool_key)
        if btn is not None:
            btn.setChecked(True)
        self.canvas.update()

    def _on_brush_size_changed(self, val: int) -> None:
        self.brush_size = max(1, int(val))
        self.canvas.update()

    def _toggle_pixel_grid(self, checked: bool) -> None:
        self.canvas.show_pixel_grid = checked
        self.canvas.update()

    def _toggle_tile_grid(self, checked: bool) -> None:
        self.canvas.show_tile_grid = checked
        self.canvas.update()

    def _set_primary_color(self, color: QColor) -> None:
        if color.isValid():
            self.primary_color = QColor(color)
            self._update_color_buttons()

    def _swap_colors(self) -> None:
        self.primary_color, self.secondary_color = self.secondary_color, self.primary_color
        self._update_color_buttons()

    def _pick_primary_color_dialog(self) -> None:
        c = QColorDialog.getColor(
            self.primary_color, self, tr("pixel_editor.color"),
            QColorDialog.ColorDialogOption.ShowAlphaChannel,
        )
        if c.isValid():
            self._set_primary_color(c)

    def _pick_secondary_color_dialog(self) -> None:
        c = QColorDialog.getColor(
            self.secondary_color, self, tr("pixel_editor.color"),
            QColorDialog.ColorDialogOption.ShowAlphaChannel,
        )
        if c.isValid():
            self.secondary_color = QColor(c)
            self._update_color_buttons()

    def _on_hex_edited(self) -> None:
        c = QColor(self.edit_hex.text().strip())
        if c.isValid():
            c.setAlpha(self.slider_alpha.value())
            self._set_primary_color(c)

    def _on_alpha_changed(self, val: int) -> None:
        self.primary_color.setAlpha(val)
        self.lbl_alpha.setText(str(val))
        self._update_color_buttons()

    def _update_color_buttons(self) -> None:
        pc = self.primary_color
        sc = self.secondary_color
        self.btn_primary_color.setStyleSheet(
            f"background: rgba({pc.red()},{pc.green()},{pc.blue()},{pc.alpha()}); border: 1px solid #888; border-radius: 3px;"
        )
        self.btn_secondary_color.setStyleSheet(
            f"background: rgba({sc.red()},{sc.green()},{sc.blue()},{sc.alpha()}); border: 1px solid #666; border-radius: 3px;"
        )
        self.edit_hex.blockSignals(True)
        self.edit_hex.setText(pc.name(QColor.NameFormat.HexRgb).upper())
        self.edit_hex.blockSignals(False)
        self.slider_alpha.blockSignals(True)
        self.slider_alpha.setValue(pc.alpha())
        self.slider_alpha.blockSignals(False)
        self.lbl_alpha.setText(str(pc.alpha()))

    def _on_layer_selected(self, current: Optional[QListWidgetItem], _prev) -> None:
        if current is None:
            return
        lid = current.data(Qt.ItemDataRole.UserRole)
        if lid in self.engines:
            self.active_layer_id = lid
            self._refresh_previews_and_buttons()
            self.canvas.update()

    def _on_layer_check_changed(self, item: QListWidgetItem) -> None:
        lid = item.data(Qt.ItemDataRole.UserRole)
        self.layer_preview_visible[lid] = (item.checkState() == Qt.CheckState.Checked)
        self._refresh_previews_and_buttons()
        self.canvas.update()

    def _on_isolate_toggled(self, checked: bool) -> None:
        self.isolate_active_layer = bool(checked)
        self.canvas.update()

    def _on_helper_opacity_changed(self, val: int) -> None:
        self.helper_layers_opacity = max(0.15, min(1.0, val / 100.0))
        self.canvas.update()

    def _do_undo(self) -> None:
        eng = self.active_engine()
        if eng and eng.undo():
            self._refresh_previews_and_buttons()
            self.canvas.update()

    def _do_redo(self) -> None:
        eng = self.active_engine()
        if eng and eng.redo():
            self._refresh_previews_and_buttons()
            self.canvas.update()

    def _apply_transform(self, op: str) -> None:
        if self.is_active_layer_locked():
            self.notify_locked_layer()
            return
        eng = self.active_engine()
        if eng and eng.transform_region(op):
            self._refresh_previews_and_buttons()
            self.canvas.update()

    def _reset_active_layer_pixels(self) -> None:
        if self.is_active_layer_locked():
            self.notify_locked_layer()
            return
        eng = self.active_engine()
        if eng:
            region = eng.selection if eng.selection else None
            if eng.restore_region(region):
                self._refresh_previews_and_buttons()
                self.canvas.update()

    def _refresh_previews_and_buttons(self) -> None:
        eng = self.active_engine()
        self.btn_undo.setEnabled(bool(eng and eng.can_undo()))
        self.btn_redo.setEnabled(bool(eng and eng.can_redo()))
        comp = self.compose_display_image(ignore_preview_dim=True)
        pm = QPixmap.fromImage(comp)
        if pm.width() > 220 or pm.height() > 140:
            pm = pm.scaled(220, 140, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation)
        self.lbl_preview.setPixmap(pm)

    # ------------------------------------------------------------------
    # SAVE AS NEW ASSET / APPLY CHANGES
    # ------------------------------------------------------------------
    def _save_as_new_asset(self) -> None:
        default_dir = os.path.expanduser("~")
        if self._source_asset and self._source_asset.file_path:
            default_dir = os.path.dirname(self._source_asset.file_path)
        default_name = f"{self.title_label}_edited.png"
        out_path, _ = QFileDialog.getSaveFileName(
            self,
            tr("pixel_editor.save_new_title"),
            os.path.join(default_dir, default_name),
            tr("pixel_editor.png_filter"),
        )
        if not out_path:
            return
        if not out_path.lower().endswith(".png"):
            out_path += ".png"

        img = self.compose_display_image(ignore_preview_dim=True)
        if not img.save(out_path, "PNG"):
            QMessageBox.critical(self, tr("pixel_editor.save_new_title"), tr("pixel_editor.save_failed"))
            return

        # Import directly into Tileset Library preserving current tile dimensions
        cfg = TilesetConfig(tile_width=self.tile_w, tile_height=self.tile_h)
        asset, _, _ = self.asset_manager.import_single_file(out_path, default_tileset_config=cfg)
        self.saved_new_asset = asset
        QMessageBox.information(
            self,
            tr("pixel_editor.save_new_title"),
            tr("pixel_editor.saved_to_library", path=os.path.basename(out_path)),
        )

    def _apply_changes(self) -> None:
        if self.mode == "source":
            self._apply_source_changes()
        else:
            self._apply_map_changes()

    def _apply_source_changes(self) -> None:
        asset = self._source_asset
        eng = self.engines.get("source")
        if asset is None or eng is None:
            self.reject()
            return
        if eng.image == eng.original_image:
            self.accept()
            return

        ans = QMessageBox.warning(
            self,
            tr("pixel_editor.overwrite_source_title"),
            tr("pixel_editor.overwrite_source_msg", path=os.path.basename(asset.file_path)),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return

        full_img = self.asset_manager.get_image(asset.id)
        if full_img is None or full_img.isNull():
            QMessageBox.critical(self, tr("pixel_editor.overwrite_source_title"), tr("pixel_editor.save_failed"))
            return

        updated = full_img.convertToFormat(QImage.Format.Format_ARGB32).copy()
        rect = self._source_rect_px or QRect(0, 0, updated.width(), updated.height())
        painter = QPainter(updated)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        painter.drawImage(rect.topLeft(), eng.image)
        painter.end()

        if not updated.save(asset.file_path, "PNG"):
            QMessageBox.critical(self, tr("pixel_editor.overwrite_source_title"), tr("pixel_editor.save_failed"))
            return

        self.asset_manager.invalidate_asset_caches(asset.id)
        self.render_engine._tile_pixmap_cache.clear()
        save_dialog_geometry(self, "pixel_editor_dialog")
        self.accept()

    def apply_map_changes_programmatic(self) -> int:
        """
        Commits all non-destructive per-tile pixel edits back to MapItems
        and pushes a single Undo/Redo command per modified layer.
        Returns total number of modified tiles.
        """
        if self._project is None or self._history_manager is None:
            return 0
        tw, th = self.tile_w, self.tile_h
        min_c, min_r = self._map_origin_col, self._map_origin_row
        total_modified = 0

        for lyr in self._project.layers:
            if getattr(lyr, "is_group", False) or lyr.id not in self.engines:
                continue
            if self.layer_locked.get(lyr.id, False):
                continue
            eng = self.engines[lyr.id]
            if eng.image == eng.original_image:
                continue

            changes: Dict[Tuple[int, int], Tuple[Optional[MapItem], Optional[MapItem]]] = {}
            for c, r in self._selected_map_cells:
                item = lyr.get_tile(c, r)
                if item is None:
                    continue
                ox = (c - min_c) * tw
                oy = (r - min_r) * th
                edited_cell = eng.image.copy(ox, oy, tw, th)
                orig_cell = self._map_cell_originals.get((lyr.id, c, r))
                if orig_cell is None:
                    continue

                # Map back to tile's local pixel space if rotated/flipped
                if item.rotation != 0.0 or item.flip_x or item.flip_y:
                    local_orig = inverse_transform_qimage_for_item(orig_cell, item.rotation, item.flip_x, item.flip_y)
                    local_edit = inverse_transform_qimage_for_item(edited_cell, item.rotation, item.flip_x, item.flip_y)
                else:
                    local_orig = orig_cell
                    local_edit = edited_cell

                new_pe = build_pixel_edits_from_diff(
                    local_orig,
                    local_edit,
                    apply_all_frames=True,
                    source_sig=[item.asset_id, item.source_x, item.source_y, item.source_w, item.source_h],
                )
                if new_pe == item.pixel_edits:
                    continue

                before_clone = item.clone(preserve_id=True)
                after_clone = item.clone(preserve_id=True)
                after_clone.pixel_edits = new_pe
                lyr.set_tile(c, r, after_clone)
                changes[(c, r)] = (before_clone, after_clone)
                total_modified += 1

            if changes:
                cmd = TileBatchCommand(
                    self._project,
                    lyr.id,
                    changes,
                    description=tr("pixel_editor.history_edit"),
                )
                self._history_manager.push(cmd)
                self._project.is_modified = True

        if total_modified > 0:
            self.render_engine._tile_pixmap_cache.clear()
        return total_modified

    def _apply_map_changes(self) -> None:
        self.apply_map_changes_programmatic()
        save_dialog_geometry(self, "pixel_editor_dialog")
        self.accept()
