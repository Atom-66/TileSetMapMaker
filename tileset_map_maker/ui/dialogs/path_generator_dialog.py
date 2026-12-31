# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import logging
import os
from typing import Optional, List, Any, Tuple

from PyQt6.QtCore import Qt, pyqtSignal, QRect, QSize, QThread, QThreadPool
from PyQt6.QtWidgets import (
    QDialog,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QToolButton,
    QComboBox,
    QMessageBox,
    QSplitter,
    QScrollArea,
    QTableWidget,
    QListWidget,
    QListWidgetItem,
    QSpinBox,
    QDoubleSpinBox,
    QCheckBox,
    QFrame,
    QSizePolicy,
    QButtonGroup,
    QStyle,
)
from PyQt6.QtGui import QPixmap, QImage, QPainter, QColor, QFont, QPen, QMouseEvent, QIcon

from ...models.asset import Asset, AssetType
from ...core.asset_manager import AssetManager
from ...core.autotile_engine import AutoTileEngine
from ...core.rpg_autotile import (
    RPGAutotile,
    CANONICAL_47_MASKS,
    CustomPathVariant,
    VARIANT_ROLES,
    extract_packed_tileset_image,
    synthesize_from_tileset_context,
    choose_original_source,
    MASK_N,
    MASK_E,
    MASK_S,
    MASK_W,
    MASK_NW,
    MASK_NE,
    MASK_SE,
    MASK_SW,
)
from ...core.paths import (
    ConnectionRuleEngine,
    detect_material_groups,
    detect_sheet_material_groups,
    detect_tilesetter_12x4_layout,
    detect_tilesetter_blocks_in_sheet,
    detect_prebuilt_layout_organization,
    analyze_prebuilt_region,
)
from ...core.paths.prebuilt_analyzer import count_unmatched_connections, extract_tile_feature
from ...core.paths.material_classifier import (
    analyze_material_properties,
)
from ..icons import IconFactory
from ..theme_manager import get_theme_manager
from ..dock_manager import (
    configure_resizable_dialog,
    restore_dialog_geometry,
    save_dialog_geometry,
)
from ...core.localization import get_localization, tr
from ...core.animation import (
    AnimationDefinition,
    AnimationFrame,
    slice_spritesheet_frames,
)
from ..widgets.animation_timeline import (
    AnimationTimelineWidget,
    draw_spritesheet_frame_overlay,
)
from .autotile_sandbox_widget import AutoTileSandboxWidget

logger = logging.getLogger("PathGeneratorDialog")


# ==============================================================================
# GEOMETRIC VECTOR ICONS (ZERO EMOJI, THEME-ADAPTIVE)
# ==============================================================================
def _make_pattern_icon(pattern: str, color: QColor) -> QIcon:
    """Draws a crisp 16x16 geometric vector icon representing a sandbox test pattern."""
    pm = QPixmap(16, 16)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    pen = QPen(color, 2)
    p.setPen(pen)
    p.setBrush(color)
    if pattern == "s_path":
        p.drawRect(2, 3, 7, 2)
        p.drawRect(7, 3, 2, 10)
        p.drawRect(7, 11, 7, 2)
    elif pattern == "cross":
        p.drawRect(7, 2, 2, 12)
        p.drawRect(2, 7, 12, 2)
    elif pattern == "loop":
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(3, 3, 10, 10)
    elif pattern == "area":
        p.drawRect(3, 3, 10, 10)
    elif pattern == "lines":
        p.drawRect(2, 4, 8, 2)
        p.drawRect(12, 2, 2, 12)
        p.drawRect(3, 10, 3, 3)
    elif pattern == "hole":
        p.drawRect(2, 2, 12, 12)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        p.fillRect(6, 6, 4, 4, Qt.GlobalColor.transparent)
    p.end()
    return QIcon(pm)


def _make_mask_shape_icon(mask: int, accent: QColor, bg: QColor) -> QIcon:
    """Draws a 20x20 graphical 3x3 connectivity diagram for an 8-way canonical mask."""
    pm = QPixmap(20, 20)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, False)

    # Subtle 3x3 background grid
    cell = 6
    off = 1
    p.fillRect(off, off, cell * 3, cell * 3, bg)

    if mask < 0:
        # Decoration / multi-tile wildcard
        p.setPen(QPen(accent, 1))
        p.drawRect(off + 2, off + 2, cell * 3 - 5, cell * 3 - 5)
        p.fillRect(off + cell, off + cell, cell, cell, accent)
        p.end()
        return QIcon(pm)

    bits_grid = [
        (MASK_NW, 0, 0), (MASK_N, 1, 0), (MASK_NE, 2, 0),
        (MASK_W,  0, 1), (-1,     1, 1), (MASK_E,  2, 1),
        (MASK_SW, 0, 2), (MASK_S, 1, 2), (MASK_SE, 2, 2),
    ]
    dim = QColor(accent)
    dim.setAlpha(40)
    for bit, gx, gy in bits_grid:
        rx = off + gx * cell
        ry = off + gy * cell
        active = (bit == -1) or bool(mask & bit)
        p.fillRect(rx + 1, ry + 1, cell - 2, cell - 2, accent if active else dim)
    p.end()
    return QIcon(pm)


def _compose_variant_list_icon(
    mask: int,
    tile_pm: Optional[QPixmap],
    accent: QColor,
    bg: QColor,
) -> QIcon:
    """Combines the 3x3 graphical mask shape and the assigned tile thumbnail side by side."""
    pm = QPixmap(46, 22)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
    shape_pm = _make_mask_shape_icon(mask, accent, bg).pixmap(20, 20)
    p.drawPixmap(1, 1, shape_pm)
    if tile_pm and not tile_pm.isNull():
        scaled = tile_pm.scaled(
            20, 20, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation
        )
        p.drawPixmap(25 + (20 - scaled.width()) // 2, 1 + (20 - scaled.height()) // 2, scaled)
    else:
        p.setPen(QPen(bg.lighter(140), 1, Qt.PenStyle.DashLine))
        p.drawRect(25, 1, 19, 19)
    p.end()
    return QIcon(pm)


# ==============================================================================
# COLLAPSIBLE SECTION WIDGET (LIGHTWEIGHT, THEME-NATIVE)
# ==============================================================================
class _CollapsibleSection(QWidget):
    """Compact collapsible section with header toggle and optional right summary."""
    toggled = pyqtSignal(bool)

    def __init__(
        self,
        title: str,
        expanded: bool = False,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._expanded = expanded
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(4)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(6)

        self.btn_toggle = QToolButton(self)
        self.btn_toggle.setObjectName("collapsibleHeaderBtn")
        self.btn_toggle.setCheckable(True)
        self.btn_toggle.setChecked(expanded)
        self.btn_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_toggle.setArrowType(
            Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow
        )
        self.btn_toggle.setText(title)
        self.btn_toggle.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.btn_toggle.setFixedHeight(26)
        self.btn_toggle.clicked.connect(self._on_clicked)
        header_row.addWidget(self.btn_toggle, 1)

        self.lbl_summary = QLabel("", self)
        self.lbl_summary.setObjectName("mutedLabel")
        header_row.addWidget(self.lbl_summary)
        outer.addLayout(header_row)

        self.content = QWidget(self)
        self.content.setVisible(expanded)
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(6, 4, 4, 4)
        self.content_layout.setSpacing(6)
        outer.addWidget(self.content)

    def set_title(self, title: str) -> None:
        self.btn_toggle.setText(title)

    def set_summary(self, text: str) -> None:
        self.lbl_summary.setText(text)
        self.lbl_summary.setVisible(bool(text))

    def set_expanded(self, expanded: bool) -> None:
        self._expanded = bool(expanded)
        self.btn_toggle.setChecked(self._expanded)
        self.btn_toggle.setArrowType(
            Qt.ArrowType.DownArrow if self._expanded else Qt.ArrowType.RightArrow
        )
        self.content.setVisible(self._expanded)

    def is_expanded(self) -> bool:
        return self._expanded

    def _on_clicked(self, checked: bool) -> None:
        self.set_expanded(checked)
        self.toggled.emit(checked)


# ==============================================================================
# BACKGROUND SHEET ANALYSIS WORKER
# ==============================================================================
class _SheetAnalyzeWorker(QThread):
    """Runs sheet-wide material group analysis off the main UI thread."""
    groups_ready = pyqtSignal(list)

    def __init__(self, sheet: QImage, tw: int, th: int, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._sheet = sheet.copy()
        self._tw = tw
        self._th = th
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        groups = detect_sheet_material_groups(
            self._sheet,
            self._tw,
            self._th,
            cancel_check=lambda: self._cancelled,
        )
        if not self._cancelled:
            self.groups_ready.emit(groups)


# ==============================================================================
# INTERACTIVE TILESET SHEET CANVAS
# ==============================================================================
class TilesetSheetCanvas(QWidget):
    """
    Renders the original tileset sheet with a grid overlay and lets
    the user click (1x1) or click-and-drag (2x1, 1x2, 2x2, 3x3, custom WxH)
    any region to pick it as the source for the path or custom variant.
    """
    tile_selected = pyqtSignal(int, int)
    region_selected = pyqtSignal(int, int, int, int)
    group_clicked = pyqtSignal(int)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.pixmap: Optional[QPixmap] = None
        self.tile_w: int = 32
        self.tile_h: int = 32
        self.tileset_config: Optional[Any] = None
        self.zoom: float = 1.0
        self.show_grid: bool = True
        self.sel_col: int = 0
        self.sel_row: int = 0
        self.sel_w_tiles: int = 1
        self.sel_h_tiles: int = 1
        self.hover_col: int = -1
        self.hover_row: int = -1
        self._dragging: bool = False
        self._drag_anchor: Tuple[int, int] = (0, 0)
        self._detected_groups: List[Any] = []
        self._group_badge_rects: List[Tuple[int, QRect]] = []
        self._highlight_variant_rect: Optional[Tuple[int, int, int, int]] = None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def set_show_grid(self, visible: bool) -> None:
        self.show_grid = bool(visible)
        self.update()

    def set_detected_groups(self, groups: List[Any]) -> None:
        self._detected_groups = list(groups or [])
        self._group_badge_rects = []
        self.update()

    def set_highlighted_variant_rect(
        self, rect: Optional[Tuple[int, int, int, int]]
    ) -> None:
        self._highlight_variant_rect = rect
        self.update()

    def set_zoom(self, zoom: float) -> None:
        self.zoom = max(0.5, min(4.0, float(zoom)))
        if self.pixmap and not self.pixmap.isNull():
            self.setFixedSize(
                max(1, int(round(self.pixmap.width() * self.zoom))),
                max(1, int(round(self.pixmap.height() * self.zoom))),
            )
        self.update()

    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            delta = event.angleDelta().y()
            step = 0.25 if delta > 0 else -0.25
            self.set_zoom(self.zoom + step)
            event.accept()
            return
        super().wheelEvent(event)

    def set_sheet(
        self,
        pixmap: Optional[QPixmap],
        tile_w: int = 32,
        tile_h: int = 32,
        tileset_config: Optional[Any] = None,
    ) -> None:
        self.pixmap = pixmap
        self.tileset_config = tileset_config
        self.tile_w = max(8, int(tile_w))
        self.tile_h = max(8, int(tile_h))
        self._detected_groups = []
        self._group_badge_rects = []
        self._highlight_variant_rect = None
        if pixmap and not pixmap.isNull():
            self.setFixedSize(
                max(1, int(round(pixmap.width() * self.zoom))),
                max(1, int(round(pixmap.height() * self.zoom))),
            )
        else:
            self.setFixedSize(320, 220)
        self.update()

    def _grid_dims(self) -> Tuple[int, int]:
        if not self.pixmap or self.pixmap.isNull():
            return 0, 0
        if self.tileset_config is not None:
            g = self.tileset_config.compute_grid(self.pixmap.width(), self.pixmap.height())
            return int(g["cols"]), int(g["rows"])
        return self.pixmap.width() // self.tile_w, self.pixmap.height() // self.tile_h

    def _cell_rect(self, col: int, row: int, w_tiles: int = 1, h_tiles: int = 1) -> QRect:
        if self.tileset_config is not None:
            x0, y0, tw, th = self.tileset_config.get_tile_rect(col, row)
            x1, y1, tw2, th2 = self.tileset_config.get_tile_rect(
                col + max(1, w_tiles) - 1, row + max(1, h_tiles) - 1
            )
            return QRect(x0, y0, (x1 + tw2) - x0, (y1 + th2) - y0)
        return QRect(col * self.tile_w, row * self.tile_h, w_tiles * self.tile_w, h_tiles * self.tile_h)

    def _pos_to_cell(self, px: float, py: float) -> Tuple[int, int]:
        unscaled_x = px / max(0.25, self.zoom)
        unscaled_y = py / max(0.25, self.zoom)
        if self.tileset_config is not None:
            ox = self.tileset_config.start_x + self.tileset_config.margin_x
            oy = self.tileset_config.start_y + self.tileset_config.margin_y
            step_w = max(1, self.tileset_config.tile_width + self.tileset_config.spacing_x)
            step_h = max(1, self.tileset_config.tile_height + self.tileset_config.spacing_y)
            return int((unscaled_x - ox) // step_w), int((unscaled_y - oy) // step_h)
        return int(unscaled_x // self.tile_w), int(unscaled_y // self.tile_h)

    def set_selected_tile(self, col: int, row: int, w_tiles: int = 1, h_tiles: int = 1) -> None:
        self.sel_col = max(0, col)
        self.sel_row = max(0, row)
        self.sel_w_tiles = max(1, int(w_tiles))
        self.sel_h_tiles = max(1, int(h_tiles))
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.pixmap and not self.pixmap.isNull():
            col, row = self._pos_to_cell(event.position().x(), event.position().y())
            max_c, max_r = self._grid_dims()
            if 0 <= col < max_c and 0 <= row < max_r:
                if self._dragging:
                    ac, ar = self._drag_anchor
                    self.sel_col = min(ac, col)
                    self.sel_row = min(ar, row)
                    self.sel_w_tiles = abs(col - ac) + 1
                    self.sel_h_tiles = abs(row - ar) + 1
                    self.update()
                    return
                if col != self.hover_col or row != self.hover_row:
                    self.hover_col = col
                    self.hover_row = row
                    self.update()
                    return
        if not self._dragging:
            self.hover_col = -1
            self.hover_row = -1
            self.update()

    def leaveEvent(self, event) -> None:
        self.hover_col = -1
        self.hover_row = -1
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.pixmap and not self.pixmap.isNull():
            ux = int(event.position().x() / max(0.25, self.zoom))
            uy = int(event.position().y() / max(0.25, self.zoom))
            for gid, brect in self._group_badge_rects:
                if brect.contains(ux, uy):
                    self.group_clicked.emit(gid)
                    return

            col, row = self._pos_to_cell(event.position().x(), event.position().y())
            max_c, max_r = self._grid_dims()
            if 0 <= col < max_c and 0 <= row < max_r:
                self._dragging = True
                self._drag_anchor = (col, row)
                self.sel_col = col
                self.sel_row = row
                self.sel_w_tiles = 1
                self.sel_h_tiles = 1
                self.tile_selected.emit(col, row)
                self.region_selected.emit(col, row, 1, 1)
                self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self.region_selected.emit(
                self.sel_col, self.sel_row, self.sel_w_tiles, self.sel_h_tiles
            )
            self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)

        try:
            colors = get_theme_manager().current_theme.colors
            accent = QColor(colors.get("accent", "#9be36a"))
            bg_c = QColor(colors.get("workspace_bg", "#18181b"))
            muted_c = QColor(colors.get("text_muted", "#71717a"))
        except Exception:
            accent = self.palette().highlight().color()
            bg_c = self.palette().window().color()
            muted_c = self.palette().placeholderText().color()

        if self.pixmap and not self.pixmap.isNull():
            painter.fillRect(self.rect(), bg_c)
            painter.save()
            if abs(self.zoom - 1.0) > 0.001:
                painter.scale(self.zoom, self.zoom)
            painter.drawPixmap(0, 0, self.pixmap)

            max_c, max_r = self._grid_dims()

            if self.show_grid:
                grid_pen = QPen(QColor(255, 255, 255, 38), 1)
                grid_pen.setCosmetic(True)
                painter.setPen(grid_pen)
                if self.tileset_config is not None and (
                    self.tileset_config.margin_x
                    or self.tileset_config.margin_y
                    or self.tileset_config.spacing_x
                    or self.tileset_config.spacing_y
                    or self.tileset_config.start_x
                    or self.tileset_config.start_y
                ):
                    for r in range(max_r):
                        for c in range(max_c):
                            painter.drawRect(self._cell_rect(c, r, 1, 1))
                else:
                    pw = self.pixmap.width()
                    ph = self.pixmap.height()
                    for x in range(0, pw + 1, self.tile_w):
                        painter.drawLine(x, 0, x, ph)
                    for y in range(0, ph + 1, self.tile_h):
                        painter.drawLine(0, y, pw, y)

            if self.hover_col >= 0 and self.hover_row >= 0 and not self._dragging:
                hr = self._cell_rect(self.hover_col, self.hover_row, 1, 1)
                painter.fillRect(hr, QColor(255, 255, 255, 45))

            # Detected material group overlays (from Auto-Analyze Sheet)
            self._group_badge_rects = []
            if self._detected_groups:
                grp_pen = QPen(QColor("#10b981"), 1.5, Qt.PenStyle.DashLine)
                grp_pen.setCosmetic(True)
                painter.setFont(QFont("Sans-Serif", 8, QFont.Weight.Bold))
                for g in self._detected_groups:
                    gr = self._cell_rect(g.col, g.row, g.w_tiles, g.h_tiles)
                    painter.setPen(grp_pen)
                    painter.drawRect(gr.adjusted(1, 1, -1, -1))
                    tag = f"#{g.group_id}"
                    brect = QRect(gr.left() + 2, gr.top() + 2, 24, 15)
                    painter.fillRect(brect, QColor(6, 78, 59, 220))
                    painter.setPen(QColor("#6ee7b7"))
                    painter.drawText(brect, Qt.AlignmentFlag.AlignCenter, tag)
                    self._group_badge_rects.append((g.group_id, brect))

            # Highlighted variant source tile
            if self._highlight_variant_rect is not None:
                vc, vr, vw, vh = self._highlight_variant_rect
                vrect = self._cell_rect(vc, vr, vw, vh)
                painter.fillRect(vrect, QColor(245, 158, 11, 75))
                vpen = QPen(QColor("#f59e0b"), 2)
                vpen.setCosmetic(True)
                painter.setPen(vpen)
                painter.drawRect(vrect.adjusted(1, 1, -1, -1))

            # Selected tile / WxH region
            sr = self._cell_rect(
                self.sel_col, self.sel_row, self.sel_w_tiles, self.sel_h_tiles
            )
            sel_fill = QColor(accent)
            sel_fill.setAlpha(65)
            painter.fillRect(sr, sel_fill)
            sel_pen = QPen(accent, 2)
            sel_pen.setCosmetic(True)
            painter.setPen(sel_pen)
            painter.drawRect(sr.adjusted(1, 1, -1, -1))
            if self.sel_w_tiles > 1 or self.sel_h_tiles > 1:
                badge_rect = QRect(sr.left() + 3, sr.top() + 3, 38, 16)
                painter.fillRect(badge_rect, QColor(15, 23, 42, 210))
                painter.setPen(accent.lighter(135))
                painter.setFont(QFont("Sans-Serif", 8, QFont.Weight.Bold))
                painter.drawText(
                    badge_rect,
                    Qt.AlignmentFlag.AlignCenter,
                    f"{self.sel_w_tiles}×{self.sel_h_tiles}",
                )

            # Visual animation frame boundaries, indices, and playback direction
            anim_frames = getattr(self, "_anim_overlay_frames", None)
            if anim_frames:
                draw_spritesheet_frame_overlay(
                    painter,
                    anim_frames,
                    scale=1.0,
                    offset_x=0.0,
                    offset_y=0.0,
                    active_index=int(getattr(self, "_anim_overlay_active_idx", -1)),
                    layout_name=str(getattr(self, "_anim_overlay_layout", "horizontal")),
                )
            painter.restore()
        else:
            painter.fillRect(self.rect(), bg_c)
            painter.setPen(muted_c)
            painter.setFont(QFont("Sans-Serif", 10))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                tr("path_gen.sheet_empty"),
            )


# ==============================================================================
# REDESIGNED STUDIO PATH & AUTOTILE GENERATOR DIALOG
# ==============================================================================
class PathGeneratorDialog(QDialog):
    """
    Modern three-zone studio dialog for creating and editing smart Paths:
      - Left: Searchable source tileset, prominent preview, Auto-Analyze, core settings, collapsible Advanced Settings.
      - Right: Hero Interactive Path Sandbox with geometric toolbar, compact Analysis Results, visual Variants & Exceptions studio.
      - Bottom: Preset quick-load, Path Name, Cancel, Save Path, and Save & Paint.
    """
    path_rulesets_changed = pyqtSignal()
    autotile_created = pyqtSignal(object)
    selection_analyzed = pyqtSignal(object, object)

    def __init__(
        self,
        autotile_engine: AutoTileEngine,
        asset_manager: AssetManager,
        parent: Optional[QWidget] = None,
        initial_asset_id: Optional[str] = None,
        initial_col: int = 0,
        initial_row: int = 0,
        edit_autotile_id: Optional[str] = None,
    ):
        super().__init__(parent)
        self.engine = autotile_engine
        self.asset_manager = asset_manager
        self.current_autotile: Optional[RPGAutotile] = None
        self.current_ruleset: Optional[Any] = None
        self.activate_paint_on_accept: bool = True

        self.selected_asset: Optional[Asset] = None
        self.selected_col: int = initial_col
        self.selected_row: int = initial_row
        self.selected_w_tiles: int = 1
        self.selected_h_tiles: int = 1
        self._editing_autotile_id: Optional[str] = edit_autotile_id
        self._custom_variants: List[CustomPathVariant] = []
        self._detected_groups: List[Any] = []
        self._group_cells = None
        self._selected_group_key = None
        self._analyze_worker: Optional[_SheetAnalyzeWorker] = None
        self._all_tileset_assets: List[Asset] = []
        self._variant_filter_mode: str = "all"
        self._last_missing_masks: List[int] = []
        self._analysis_request = None
        self.selection_analyzed.connect(self._receive_selection_analysis)
        self._analysis_key = None
        self._variant_analysis_key = None
        self._synthesis_key = None
        self._validation_key = None

        # Backward compatibility stub for legacy tests
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["ID", tr("dialog.path.table_role")])

        self.setWindowTitle(tr("dialog.path.title"))
        configure_resizable_dialog(self)
        self.setMinimumSize(920, 640)
        self.resize(1160, 740)

        self._build_ui()
        self._apply_theme()
        self._populate_tilesets(initial_asset_id)
        self._populate_saved_autotiles()
        if edit_autotile_id:
            self._load_autotile_for_editing(edit_autotile_id)
        elif self.selected_asset:
            self._on_tile_clicked(initial_col, initial_row)

        get_localization().languageChanged.connect(self._apply_language)
        try:
            get_theme_manager().theme_changed.connect(self._on_theme_changed)
        except Exception:
            pass
        self._restore_window_state()

    def _restore_window_state(self) -> None:
        restore_dialog_geometry(
            self,
            "dialogs/path_generator",
            default_size=QSize(1160, 740),
            splitter=getattr(self, "_main_splitter", None),
        )

    def _save_window_state(self) -> None:
        save_dialog_geometry(
            self,
            "dialogs/path_generator",
            splitter=getattr(self, "_main_splitter", None),
        )

    def closeEvent(self, event) -> None:
        self._analysis_request = None
        if self._analyze_worker is not None and self._analyze_worker.isRunning():
            self._analyze_worker.cancel()
            self._analyze_worker.wait(500)
        self._save_window_state()
        super().closeEvent(event)

    def _on_theme_changed(self, *_args) -> None:
        # Purely visual update — never re-runs analysis!
        self._apply_theme()
        self._refresh_pattern_icons()
        self._refresh_variant_list_widget()
        self.sheet_canvas.update()
        self.sandbox.update()

    def _apply_theme(self) -> None:
        """Applies live ThemeManager tokens (zero hardcoded dark-only colors)."""
        try:
            colors = get_theme_manager().current_theme.colors
        except Exception:
            colors = {}

        panel_bg = colors.get("panel_bg", self.palette().window().color().name())
        ws_bg = colors.get("workspace_bg", self.palette().base().color().name())
        border = colors.get("border", self.palette().mid().color().name())
        accent = colors.get("accent", self.palette().highlight().color().name())
        accent_hover = colors.get("accent_hover", accent)
        accent_pressed = colors.get("accent_pressed", accent)
        text_primary = colors.get("text_primary", self.palette().windowText().color().name())
        text_muted = colors.get("text_muted", self.palette().placeholderText().color().name())
        is_dark = QColor(panel_bg).lightnessF() < 0.5
        self._semantic_ok_color = "#4ade80" if is_dark else "#15803d"
        self._semantic_warn_color = "#fbbf24" if is_dark else "#b45309"

        self.setStyleSheet(f"""
            QLabel#sectionTitle {{
                font-weight: 600;
                font-size: 11px;
                color: {text_primary};
            }}
            QLabel#mutedLabel {{
                color: {text_muted};
                font-size: 11px;
            }}
            QLabel#detectedBadge {{
                background-color: {ws_bg};
                color: {text_primary};
                border: 1px solid {border};
                border-left: 3px solid {accent};
                border-radius: 4px;
                padding: 2px 8px;
                font-size: 11px;
                font-weight: 600;
            }}
            QFrame#subtleBar {{
                background-color: {panel_bg};
                border: 1px solid {border};
                border-radius: 6px;
            }}
            QFrame#bottomActionBar {{
                background-color: {panel_bg};
                border-top: 1px solid {border};
            }}
            QToolButton#collapsibleHeaderBtn {{
                background-color: transparent;
                border: none;
                border-bottom: 1px solid {border};
                text-align: left;
                font-weight: 600;
                font-size: 11px;
                padding: 2px 4px;
                color: {text_primary};
            }}
            QToolButton#collapsibleHeaderBtn:hover {{
                color: {accent};
            }}
            QToolButton#filterPill {{
                border: 1px solid {border};
                border-radius: 10px;
                padding: 2px 8px;
                font-size: 10px;
                background-color: transparent;
                color: {text_muted};
            }}
            QToolButton#filterPill:checked {{
                background-color: {accent};
                border-color: {accent};
                color: #ffffff;
                font-weight: 600;
            }}
            QPushButton#primaryAccentBtn {{
                background-color: {accent};
                color: #ffffff;
                border: 1px solid {accent};
                border-radius: 5px;
                padding: 6px 14px;
                font-weight: 600;
            }}
            QPushButton#primaryAccentBtn:hover {{
                background-color: {accent_hover};
                border-color: {accent_hover};
            }}
            QPushButton#primaryAccentBtn:pressed {{
                background-color: {accent_pressed};
            }}
            QPushButton#primaryAccentBtn:disabled {{
                background-color: {border};
                border-color: {border};
                color: {text_muted};
            }}
        """)

    def _apply_language(self, *_args) -> None:
        """Retranslates all UI labels and tooltips without re-running analysis."""
        self.setWindowTitle(tr("dialog.path.title"))
        self.table.setHorizontalHeaderLabels(["ID", tr("dialog.path.table_role")])
        self.lbl_source_title.setText(tr("path_gen.sec_source"))
        self.txt_tileset_search.setPlaceholderText(tr("path_gen.tileset_search_placeholder"))
        self.btn_zoom_out.setToolTip(tr("path_gen.zoom_out_tooltip"))
        self.btn_zoom_reset.setToolTip(tr("path_gen.zoom_reset_tooltip"))
        self.btn_zoom_in.setToolTip(tr("path_gen.zoom_in_tooltip"))
        self.btn_sheet_grid.setToolTip(tr("path_gen.grid_toggle_tooltip"))

        self.btn_analyze_sheet.setText(tr("path_gen.btn_analyze"))
        self.btn_analyze_sheet.setToolTip(tr("path_gen.btn_analyze_tooltip"))
        self.btn_analyze_selection.setText(tr("path_gen.btn_analyze_selection"))
        self.btn_analyze_selection.setToolTip(tr("path_gen.btn_analyze_selection_tooltip"))

        self.lbl_core_title.setText(tr("path_gen.sec_settings"))
        self.sec_advanced.set_title(tr("path_gen.sec_advanced"))
        self.sec_variants.set_title(tr("path_gen.grp_variants"))
        self.sec_analysis.set_title(tr("path_gen.sec_analysis"))

        for key, widget in (
            ("path_gen.mode_label", self.cmb_mode),
            ("path_gen.width_label", self.spin_path_width),
            ("path_gen.orientation_label", self.cmb_orientation),
            ("path_gen.surface_label", self.cmb_rim_balance),
            ("path_gen.style_label", self.cmb_style),
            ("path_gen.terrain_label", self.cmb_terrain),
        ):
            lbl = self._form_labels.get(id(widget))
            if lbl is not None:
                lbl.setText(tr(key))

        mode_keys = (
            "path_gen.mode_auto",
            "path_gen.mode_prebuilt",
            "path_gen.mode_single",
            "path_gen.mode_vx2x3",
            "path_gen.mode_comp_wxh",
            "path_gen.mode_xp3x4",
        )
        for i, key in enumerate(mode_keys):
            if i < self.cmb_mode.count():
                self.cmb_mode.setItemText(i, tr(key))

        ori_keys = (
            "path_gen.ori_auto",
            "path_gen.ori_horizontal",
            "path_gen.ori_vertical",
            "path_gen.ori_preserve",
            "path_gen.ori_follow",
        )
        for i, key in enumerate(ori_keys):
            if i < self.cmb_orientation.count():
                self.cmb_orientation.setItemText(i, tr(key))

        self.chk_adjacent.setText(tr("path_gen.use_adjacent"))
        self.chk_adjacent.setToolTip(tr("path_gen.use_adjacent_tooltip"))
        self.spin_path_width.setSuffix(tr("path_gen.tiles_suffix"))

        for i, key in enumerate(("path_gen.surface_narrow", "path_gen.surface_balanced", "path_gen.surface_wide")):
            if i < self.cmb_rim_balance.count():
                self.cmb_rim_balance.setItemText(i, tr(key))
        for i, key in enumerate(("path_gen.ori_auto", "path_gen.style_organic", "path_gen.style_flat", "path_gen.style_subtle")):
            if i < self.cmb_style.count():
                self.cmb_style.setItemText(i, tr(key))

        terrain_keys = (
            "path_gen.terrain_path",
            "path_gen.terrain_dirt",
            "path_gen.terrain_stone",
            "path_gen.terrain_grass",
            "path_gen.terrain_water",
            "path_gen.terrain_sand",
            "path_gen.terrain_snow",
            "path_gen.terrain_cliff",
        )
        for i, key in enumerate(terrain_keys):
            if i < self.cmb_terrain.count():
                self.cmb_terrain.setItemText(i, tr(key))

        self.btn_add_variant.setText(tr("path_gen.btn_assign"))
        self.btn_lock_variant.setToolTip(tr("path_gen.btn_lock_tooltip"))
        self.btn_del_variant.setToolTip(tr("path_gen.btn_delete_saved"))
        self.btn_suggest_compat.setText(tr("path_gen.btn_compat"))
        self.btn_suggest_compat.setToolTip(tr("path_gen.btn_compat_tooltip"))
        self.btn_reanalyze_missing.setText(tr("path_gen.btn_reanalyze_missing"))
        self.btn_reanalyze_missing.setToolTip(tr("path_gen.btn_reanalyze_missing_tooltip"))

        filter_keys = {
            "all": "path_gen.vfilter_all",
            "auto": "path_gen.vfilter_auto",
            "manual": "path_gen.vfilter_manual",
            "missing": "path_gen.vfilter_missing",
            "locked": "path_gen.vfilter_locked",
            "review": "path_gen.vfilter_review",
        }
        for fk, btn in self._variant_filter_buttons.items():
            btn.setText(tr(filter_keys[fk]))

        self.btn_sample_curve.setToolTip(tr("path_gen.sample_curve"))
        self.btn_sample_cross.setToolTip(tr("path_gen.sample_cross"))
        self.btn_sample_loop.setToolTip(tr("path_gen.sample_loop"))
        self.btn_sample_area.setToolTip(tr("path_gen.sample_area"))
        self.btn_sample_lines.setToolTip(tr("path_gen.sample_lines"))
        self.btn_sample_hole.setToolTip(tr("path_gen.sample_hole"))
        self.btn_sb_brush.setToolTip(tr("path_gen.sb_tool_draw"))
        self.btn_sb_eraser.setToolTip(tr("path_gen.sb_tool_erase"))
        self.btn_sb_pan.setToolTip(tr("path_gen.sb_tool_pan"))
        self.btn_sample_clear.setToolTip(tr("path_gen.sample_clear"))
        self.btn_sb_zoom_out.setToolTip(tr("path_gen.zoom_out_tooltip"))
        self.btn_sb_zoom_in.setToolTip(tr("path_gen.zoom_in_tooltip"))
        self.btn_sb_fit.setToolTip(tr("path_gen.sb_fit_tooltip"))
        self.btn_sb_center.setToolTip(tr("path_gen.sb_center_tooltip"))
        self.btn_sb_grid.setToolTip(tr("path_gen.grid_toggle_tooltip"))

        self.lbl_name_bar.setText(tr("path_gen.name_label"))
        self.edit_name.setPlaceholderText(tr("path_gen.name_placeholder"))
        self.btn_cancel.setText(tr("common.cancel"))
        self.btn_save_only.setText(tr("path_gen.btn_save_only"))
        self.btn_accept.setText(tr("path_gen.btn_save_paint"))
        self.sheet_canvas.update()
        self.sandbox.update()

    # --------------------------------------------------------------------------
    # UI CONSTRUCTION (3-ZONE STUDIO LAYOUT)
    # --------------------------------------------------------------------------
    def _build_ui(self) -> None:
        self._form_labels: dict[int, QLabel] = {}
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Main Horizontal Splitter (Left: Material & Config | Right: Preview & Diagnostics)
        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.setHandleWidth(5)
        self._main_splitter = splitter

        # ======================================================================
        # LEFT PANE: SOURCE MATERIAL + CORE SETTINGS + COLLAPSIBLE ADVANCED
        # ======================================================================
        left_scroll = QScrollArea(self)
        left_scroll.setWidgetResizable(True)
        left_scroll.setFrameShape(QFrame.Shape.NoFrame)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        left_scroll.setMinimumWidth(380)
        self._left_scroll = left_scroll

        left_container = QWidget()
        left_layout = QVBoxLayout(left_container)
        left_layout.setContentsMargins(12, 10, 10, 10)
        left_layout.setSpacing(8)

        def _configure_responsive_combo(combo: QComboBox) -> None:
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(10)
            combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        # --- Section 1: Source Material ---
        self.lbl_source_title = QLabel(tr("path_gen.sec_source"), left_container)
        self.lbl_source_title.setObjectName("sectionTitle")
        left_layout.addWidget(self.lbl_source_title)

        self.lbl_tileset_info = QLabel("", left_container)
        self.lbl_tileset_info.setObjectName("mutedLabel")
        self.lbl_tileset_info.setWordWrap(True)
        left_layout.addWidget(self.lbl_tileset_info)

        ts_row = QHBoxLayout()
        ts_row.setContentsMargins(0, 0, 0, 0)
        ts_row.setSpacing(6)
        self.txt_tileset_search = QLineEdit(left_container)
        self.txt_tileset_search.setPlaceholderText(tr("path_gen.tileset_search_placeholder"))
        self.txt_tileset_search.setClearButtonEnabled(True)
        self.txt_tileset_search.setMinimumWidth(90)
        self.txt_tileset_search.setMaximumWidth(150)
        self.txt_tileset_search.textChanged.connect(self._filter_tileset_combo)
        ts_row.addWidget(self.txt_tileset_search)

        self.cmb_tileset = QComboBox(left_container)
        self.cmb_tileset.setMinimumHeight(26)
        _configure_responsive_combo(self.cmb_tileset)
        self.cmb_tileset.currentIndexChanged.connect(self._on_tileset_changed)
        ts_row.addWidget(self.cmb_tileset, 1)
        left_layout.addLayout(ts_row)

        # Prominent Tileset Sheet Preview
        self.sheet_scroll = QScrollArea(left_container)
        self.sheet_scroll.setWidgetResizable(False)
        self.sheet_scroll.setMinimumHeight(210)
        self.sheet_scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.sheet_canvas = TilesetSheetCanvas(self.sheet_scroll)
        self.sheet_canvas.tile_selected.connect(self._on_tile_clicked)
        self.sheet_canvas.region_selected.connect(self._on_region_selected)
        self.sheet_canvas.group_clicked.connect(self._on_canvas_group_clicked)
        self.sheet_scroll.setWidget(self.sheet_canvas)
        left_layout.addWidget(self.sheet_scroll, 2)

        # Compact Sheet Selection & Zoom Bar
        sel_bar = QHBoxLayout()
        sel_bar.setContentsMargins(0, 0, 0, 0)
        sel_bar.setSpacing(6)
        self.lbl_tile_thumb = QLabel(left_container)
        self.lbl_tile_thumb.setFixedSize(28, 28)
        self.lbl_tile_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sel_bar.addWidget(self.lbl_tile_thumb)

        self.lbl_tile_coords = QLabel(tr("path_gen.select_tile_prompt"), left_container)
        self.lbl_tile_coords.setObjectName("mutedLabel")
        self.lbl_tile_coords.setWordWrap(True)
        sel_bar.addWidget(self.lbl_tile_coords, 1)

        self.btn_zoom_out = QToolButton(left_container)
        self.btn_zoom_out.setIcon(IconFactory.get_icon("zoom-out", 15))
        self.btn_zoom_out.setFixedSize(26, 26)
        self.btn_zoom_out.setToolTip(tr("path_gen.zoom_out_tooltip"))
        self.btn_zoom_out.clicked.connect(lambda: self.sheet_canvas.set_zoom(self.sheet_canvas.zoom - 0.25))
        sel_bar.addWidget(self.btn_zoom_out)

        self.btn_zoom_reset = QToolButton(left_container)
        self.btn_zoom_reset.setIcon(IconFactory.get_icon("zoom_reset", 15))
        self.btn_zoom_reset.setFixedSize(26, 26)
        self.btn_zoom_reset.setToolTip(tr("path_gen.zoom_reset_tooltip"))
        self.btn_zoom_reset.clicked.connect(lambda: self.sheet_canvas.set_zoom(1.0))
        sel_bar.addWidget(self.btn_zoom_reset)

        self.btn_zoom_in = QToolButton(left_container)
        self.btn_zoom_in.setIcon(IconFactory.get_icon("zoom-in", 15))
        self.btn_zoom_in.setFixedSize(26, 26)
        self.btn_zoom_in.setToolTip(tr("path_gen.zoom_in_tooltip"))
        self.btn_zoom_in.clicked.connect(lambda: self.sheet_canvas.set_zoom(self.sheet_canvas.zoom + 0.25))
        sel_bar.addWidget(self.btn_zoom_in)

        self.btn_sheet_grid = QToolButton(left_container)
        self.btn_sheet_grid.setIcon(IconFactory.get_icon("grid", 15))
        self.btn_sheet_grid.setCheckable(True)
        self.btn_sheet_grid.setChecked(True)
        self.btn_sheet_grid.setFixedSize(26, 26)
        self.btn_sheet_grid.setToolTip(tr("path_gen.grid_toggle_tooltip"))
        self.btn_sheet_grid.toggled.connect(self.sheet_canvas.set_show_grid)
        sel_bar.addWidget(self.btn_sheet_grid)
        left_layout.addLayout(sel_bar)

        # Promoted Auto-Analyze Row (directly beneath source tileset preview)
        analyze_row = QHBoxLayout()
        analyze_row.setContentsMargins(0, 0, 0, 0)
        analyze_row.setSpacing(6)
        self.btn_analyze_sheet = QPushButton(tr("path_gen.btn_analyze"), left_container)
        self.btn_analyze_sheet.setIcon(IconFactory.get_icon("search", 14))
        self.btn_analyze_sheet.setToolTip(tr("path_gen.btn_analyze_tooltip"))
        self.btn_analyze_sheet.setMinimumHeight(28)
        self.btn_analyze_sheet.clicked.connect(lambda: self._auto_analyze_sheet(synchronous=False))
        analyze_row.addWidget(self.btn_analyze_sheet, 1)

        self.btn_analyze_selection = QPushButton(tr("path_gen.btn_analyze_selection"), left_container)
        self.btn_analyze_selection.setIcon(IconFactory.get_icon("wand", 14))
        self.btn_analyze_selection.setToolTip(tr("path_gen.btn_analyze_selection_tooltip"))
        self.btn_analyze_selection.setMinimumHeight(28)
        self.btn_analyze_selection.clicked.connect(self._analyze_current_selection)
        analyze_row.addWidget(self.btn_analyze_selection, 1)
        left_layout.addLayout(analyze_row)

        self.cmb_material_groups = QComboBox(left_container)
        self.cmb_material_groups.setIconSize(QSize(20, 20))
        _configure_responsive_combo(self.cmb_material_groups)
        self.cmb_material_groups.setVisible(False)
        self.cmb_material_groups.currentIndexChanged.connect(self._on_material_group_chosen)
        left_layout.addWidget(self.cmb_material_groups)

        # --- Section 2: Core Generation Settings ---
        sep1 = QFrame(left_container)
        sep1.setFrameShape(QFrame.Shape.HLine)
        left_layout.addWidget(sep1)

        self.lbl_core_title = QLabel(tr("path_gen.sec_settings"), left_container)
        self.lbl_core_title.setObjectName("sectionTitle")
        left_layout.addWidget(self.lbl_core_title)

        core_form = QFormLayout()
        core_form.setContentsMargins(0, 0, 0, 0)
        core_form.setSpacing(6)
        core_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        core_form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self.cmb_mode = QComboBox(left_container)
        _configure_responsive_combo(self.cmb_mode)
        self.cmb_mode.addItem(tr("path_gen.mode_auto"), "auto")
        self.cmb_mode.addItem(tr("path_gen.mode_prebuilt"), "prebuilt_analysis")
        self.cmb_mode.addItem(tr("path_gen.mode_single"), "single_tile")
        self.cmb_mode.addItem(tr("path_gen.mode_vx2x3"), "rpg_vx_2x3")
        self.cmb_mode.addItem(tr("path_gen.mode_comp_wxh"), "composition_wxh")
        self.cmb_mode.addItem(tr("path_gen.mode_xp3x4"), "block_3x4_xp")
        self.cmb_mode.currentIndexChanged.connect(self._regenerate_autotile)
        self._add_form_row(core_form, "path_gen.mode_label", self.cmb_mode)

        self._legacy_material = "auto"
        self._legacy_mode = None

        self.spin_path_width = QSpinBox(left_container)
        self.spin_path_width.setRange(1, 5)
        self.spin_path_width.setValue(1)
        self.spin_path_width.setMinimumWidth(96)
        self.spin_path_width.setSuffix(tr("path_gen.tiles_suffix"))
        self.spin_path_width.valueChanged.connect(self._regenerate_autotile)
        self._add_form_row(core_form, "path_gen.width_label", self.spin_path_width)

        left_layout.addLayout(core_form)

        # --- Section 3: Collapsible Advanced Settings (collapsed by default) ---
        self.sec_advanced = _CollapsibleSection(tr("path_gen.sec_advanced"), expanded=False, parent=left_container)
        adv_form = QFormLayout()
        adv_form.setContentsMargins(0, 0, 0, 0)
        adv_form.setSpacing(6)
        adv_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        adv_form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self.cmb_orientation = QComboBox(self.sec_advanced.content)
        _configure_responsive_combo(self.cmb_orientation)
        self.cmb_orientation.addItem(tr("path_gen.ori_auto"), "auto")
        self.cmb_orientation.addItem(tr("path_gen.ori_horizontal"), "horizontal")
        self.cmb_orientation.addItem(tr("path_gen.ori_vertical"), "vertical")
        self.cmb_orientation.addItem(tr("path_gen.ori_preserve"), "preserve")
        self.cmb_orientation.currentIndexChanged.connect(self._regenerate_autotile)
        self._row_orientation = self._add_form_row(adv_form, "path_gen.orientation_label", self.cmb_orientation)

        self.cmb_rim_balance = QComboBox(self.sec_advanced.content)
        _configure_responsive_combo(self.cmb_rim_balance)
        self.cmb_rim_balance.addItem(tr("path_gen.surface_narrow"), 0.56)
        self.cmb_rim_balance.addItem(tr("path_gen.surface_balanced"), 0.40)
        self.cmb_rim_balance.addItem(tr("path_gen.surface_wide"), 0.28)
        self.cmb_rim_balance.setCurrentIndex(1)
        self.cmb_rim_balance.currentIndexChanged.connect(self._regenerate_autotile)
        self._row_surface = self._add_form_row(adv_form, "path_gen.surface_label", self.cmb_rim_balance)

        self.cmb_style = QComboBox(self.sec_advanced.content)
        _configure_responsive_combo(self.cmb_style)
        self.cmb_style.addItem(tr("path_gen.ori_auto"), "auto")
        self.cmb_style.addItem(tr("path_gen.style_organic"), "organic")
        self.cmb_style.addItem(tr("path_gen.style_flat"), "flat")
        self.cmb_style.addItem(tr("path_gen.style_subtle"), "subtle")
        self.cmb_style.currentIndexChanged.connect(self._regenerate_autotile)
        self._row_style = self._add_form_row(adv_form, "path_gen.style_label", self.cmb_style)

        self.cmb_terrain = QComboBox(self.sec_advanced.content)
        _configure_responsive_combo(self.cmb_terrain)
        for terrain, key in (
            ("path", "path_gen.terrain_path"),
            ("dirt", "path_gen.terrain_dirt"),
            ("stone", "path_gen.terrain_stone"),
            ("grass", "path_gen.terrain_grass"),
            ("water", "path_gen.terrain_water"),
            ("sand", "path_gen.terrain_sand"),
            ("snow", "path_gen.terrain_snow"),
            ("cliff", "path_gen.terrain_cliff"),
        ):
            self.cmb_terrain.addItem(tr(key), terrain)
        self.cmb_terrain.currentIndexChanged.connect(self._regenerate_autotile)
        self._row_terrain = self._add_form_row(adv_form, "path_gen.terrain_label", self.cmb_terrain)
        for widget in self._row_terrain:
            widget.setVisible(False)

        self.chk_adjacent = QCheckBox(tr("path_gen.use_adjacent"), self.sec_advanced.content)
        self.chk_adjacent.setChecked(False)
        self.chk_adjacent.setToolTip(tr("path_gen.use_adjacent_tooltip"))
        self.chk_adjacent.toggled.connect(self._regenerate_autotile)
        adv_form.addRow("", self.chk_adjacent)

        self.sec_advanced.content_layout.addLayout(adv_form)
        left_layout.addWidget(self.sec_advanced)

        # Compact, collapsed-by-default Animation configuration.
        self.sec_animation = _CollapsibleSection(tr("path_gen.sec_animation"), expanded=False, parent=left_container)
        animation_layout = QVBoxLayout()
        animation_layout.setContentsMargins(0, 0, 0, 0)
        animation_layout.setSpacing(6)

        self._anim_manual_frames: List[AnimationFrame] = []
        self._anim_last_slice = None
        self._anim_syncing = False

        self.chk_animation = QCheckBox(tr("path_gen.animation_enabled"), self.sec_animation.content)
        self.chk_animation.setChecked(False)
        animation_layout.addWidget(self.chk_animation)

        self._anim_details_widget = QWidget(self.sec_animation.content)
        anim_details_layout = QVBoxLayout(self._anim_details_widget)
        anim_details_layout.setContentsMargins(0, 0, 0, 0)
        anim_details_layout.setSpacing(6)

        animation_form = QFormLayout()
        animation_form.setContentsMargins(0, 0, 0, 0)
        animation_form.setSpacing(6)
        animation_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        animation_form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

        self.cmb_frame_layout = QComboBox(self._anim_details_widget)
        _configure_responsive_combo(self.cmb_frame_layout)
        self.cmb_frame_layout.addItem(tr("anim.layout_auto"), "auto")
        self.cmb_frame_layout.addItem(tr("path_gen.animation_layout_horizontal"), "horizontal")
        self.cmb_frame_layout.addItem(tr("path_gen.animation_layout_vertical"), "vertical")
        self.cmb_frame_layout.addItem(tr("path_gen.animation_layout_grid"), "grid")
        self.cmb_frame_layout.addItem(tr("path_gen.animation_layout_manual"), "manual")
        animation_form.addRow(tr("path_gen.animation_layout"), self.cmb_frame_layout)

        # Frame size (W x H tiles) + Auto-detect toggle
        fsize_row = QHBoxLayout()
        fsize_row.setContentsMargins(0, 0, 0, 0)
        fsize_row.setSpacing(4)
        self.spin_anim_frame_w = QSpinBox(self._anim_details_widget)
        self.spin_anim_frame_w.setRange(1, 32)
        self.spin_anim_frame_w.setValue(1)
        self.spin_anim_frame_h = QSpinBox(self._anim_details_widget)
        self.spin_anim_frame_h.setRange(1, 32)
        self.spin_anim_frame_h.setValue(1)
        self.chk_anim_auto_size = QCheckBox(tr("anim.auto_detect_size"), self._anim_details_widget)
        self.chk_anim_auto_size.setChecked(True)
        fsize_row.addWidget(self.spin_anim_frame_w)
        fsize_row.addWidget(QLabel("×", self._anim_details_widget))
        fsize_row.addWidget(self.spin_anim_frame_h)
        fsize_row.addWidget(self.chk_anim_auto_size)
        fsize_row.addStretch(1)
        animation_form.addRow(tr("anim.frame_size"), fsize_row)

        self.spin_animation_frames = QSpinBox(self._anim_details_widget)
        self.spin_animation_frames.setRange(1, 64)
        self.spin_animation_frames.setValue(4)
        animation_form.addRow(tr("path_gen.animation_frame_count"), self.spin_animation_frames)

        self.cmb_playback_mode = QComboBox(self._anim_details_widget)
        _configure_responsive_combo(self.cmb_playback_mode)
        self.cmb_playback_mode.addItem(tr("path_gen.animation_loop"), "loop")
        self.cmb_playback_mode.addItem(tr("path_gen.animation_once"), "once")
        self.cmb_playback_mode.addItem(tr("path_gen.animation_ping_pong"), "ping_pong")
        self.cmb_playback_mode.addItem(tr("anim.playback_reverse"), "reverse")
        animation_form.addRow(tr("path_gen.animation_playback"), self.cmb_playback_mode)

        self.spin_uniform_duration = QSpinBox(self._anim_details_widget)
        self.spin_uniform_duration.setRange(1, 60000)
        self.spin_uniform_duration.setValue(250)
        self.spin_uniform_duration.setSuffix(" ms")
        animation_form.addRow(tr("path_gen.animation_duration"), self.spin_uniform_duration)

        self.spin_animation_speed = QDoubleSpinBox(self._anim_details_widget)
        self.spin_animation_speed.setRange(0.05, 10.0)
        self.spin_animation_speed.setSingleStep(0.25)
        self.spin_animation_speed.setValue(1.0)
        animation_form.addRow(tr("path_gen.animation_speed"), self.spin_animation_speed)

        self.spin_preview_speed = QDoubleSpinBox(self._anim_details_widget)
        self.spin_preview_speed.setRange(0.05, 10.0)
        self.spin_preview_speed.setSingleStep(0.25)
        self.spin_preview_speed.setValue(1.0)
        self.spin_preview_speed.setToolTip(tr("anim.preview_speed_tooltip"))
        animation_form.addRow(tr("anim.preview_speed"), self.spin_preview_speed)

        self.cmb_sync_mode = QComboBox(self._anim_details_widget)
        _configure_responsive_combo(self.cmb_sync_mode)
        self.cmb_sync_mode.addItem(tr("path_gen.animation_sync_global"), "global")
        self.cmb_sync_mode.addItem(tr("path_gen.animation_sync_preset"), "preset")
        self.cmb_sync_mode.addItem(tr("path_gen.animation_sync_area"), "area")
        self.cmb_sync_mode.addItem(tr("path_gen.animation_sync_independent"), "independent")
        self.cmb_sync_mode.addItem(tr("path_gen.animation_sync_phase"), "phase")
        animation_form.addRow(tr("path_gen.animation_sync"), self.cmb_sync_mode)
        anim_details_layout.addLayout(animation_form)

        # Validation / Summary banner + Apply Suggested button
        val_row = QHBoxLayout()
        val_row.setContentsMargins(0, 0, 0, 0)
        val_row.setSpacing(6)
        self.lbl_anim_validation = QLabel("", self._anim_details_widget)
        self.lbl_anim_validation.setWordWrap(True)
        self.lbl_anim_validation.setStyleSheet("font-size: 11px;")
        self.btn_anim_apply_suggested = QPushButton(
            tr("anim.apply_suggested"), self._anim_details_widget
        )
        self.btn_anim_apply_suggested.setVisible(False)
        self.btn_anim_apply_suggested.clicked.connect(self._apply_suggested_animation_layout)
        val_row.addWidget(self.lbl_anim_validation, 1)
        val_row.addWidget(self.btn_anim_apply_suggested)
        anim_details_layout.addLayout(val_row)

        # Compact Animation Timeline filmstrip
        self.anim_timeline = AnimationTimelineWidget(self.asset_manager, self._anim_details_widget)
        self.anim_timeline.frame_selected.connect(self._on_timeline_frame_selected)
        self.anim_timeline.frames_changed.connect(self._on_timeline_frames_edited)
        self.anim_timeline.add_frame_requested.connect(self._on_timeline_add_frame)
        anim_details_layout.addWidget(self.anim_timeline)

        controls = QHBoxLayout()
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(4)
        self.btn_animation_play = QPushButton(tr("path_gen.animation_play"), self._anim_details_widget)
        self.btn_animation_pause = QPushButton(tr("path_gen.animation_pause"), self._anim_details_widget)
        self.btn_animation_stop = QPushButton(tr("path_gen.animation_stop"), self._anim_details_widget)
        self.btn_animation_prev = QPushButton(tr("path_gen.animation_previous"), self._anim_details_widget)
        self.btn_animation_next = QPushButton(tr("path_gen.animation_next"), self._anim_details_widget)
        for button in (
            self.btn_animation_play,
            self.btn_animation_pause,
            self.btn_animation_stop,
            self.btn_animation_prev,
            self.btn_animation_next,
        ):
            button.setMinimumWidth(0)
            button.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            controls.addWidget(button)
        controls.addStretch(1)
        anim_details_layout.addLayout(controls)

        self._anim_details_widget.setVisible(False)
        animation_layout.addWidget(self._anim_details_widget)

        self.btn_animation_play.clicked.connect(self.sandbox_play_animation)
        self.btn_animation_pause.clicked.connect(self.sandbox_pause_animation)
        self.btn_animation_stop.clicked.connect(self.sandbox_stop_animation)
        self.btn_animation_prev.clicked.connect(self.sandbox_previous_animation_frame)
        self.btn_animation_next.clicked.connect(self.sandbox_next_animation_frame)

        # Live reactive animation controls
        self.chk_animation.toggled.connect(self._on_animation_settings_changed)
        self.cmb_frame_layout.currentIndexChanged.connect(self._on_animation_settings_changed)
        self.chk_anim_auto_size.toggled.connect(self._on_animation_settings_changed)
        self.spin_anim_frame_w.valueChanged.connect(self._on_animation_settings_changed)
        self.spin_anim_frame_h.valueChanged.connect(self._on_animation_settings_changed)
        self.spin_animation_frames.valueChanged.connect(self._on_animation_settings_changed)
        self.cmb_playback_mode.currentIndexChanged.connect(self._on_animation_settings_changed)
        self.spin_uniform_duration.valueChanged.connect(self._on_uniform_duration_changed)
        self.spin_animation_speed.valueChanged.connect(self._on_animation_settings_changed)
        self.cmb_sync_mode.currentIndexChanged.connect(self._on_animation_settings_changed)
        self.spin_preview_speed.valueChanged.connect(
            lambda val: self.sandbox.set_preview_speed(float(val))
        )

        self.sec_animation.content_layout.addLayout(animation_layout)
        left_layout.addWidget(self.sec_animation)
        left_layout.addStretch(1)

        left_scroll.setWidget(left_container)
        splitter.addWidget(left_scroll)

        # ======================================================================
        # RIGHT PANE: INTERACTIVE SANDBOX + ANALYSIS RESULTS + VARIANTS STUDIO
        # ======================================================================
        right_widget = QWidget(self)
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(10, 10, 12, 10)
        right_layout.setSpacing(8)

        # Unified Sandbox Toolbar (Patterns | Tools | View — zero emoji!)
        sb_bar_frame = QFrame(right_widget)
        sb_bar_frame.setObjectName("subtleBar")
        sb_bar = QHBoxLayout(sb_bar_frame)
        sb_bar.setContentsMargins(6, 4, 6, 4)
        sb_bar.setSpacing(3)

        self.btn_sample_curve = self._make_tb_btn(sb_bar_frame, tr("path_gen.sample_curve"), self._load_sample_curve)
        self.btn_sample_cross = self._make_tb_btn(sb_bar_frame, tr("path_gen.sample_cross"), self._load_sample_cross)
        self.btn_sample_loop = self._make_tb_btn(sb_bar_frame, tr("path_gen.sample_loop"), self._load_sample_loop)
        self.btn_sample_area = self._make_tb_btn(sb_bar_frame, tr("path_gen.sample_area"), self._load_sample_area)
        self.btn_sample_lines = self._make_tb_btn(sb_bar_frame, tr("path_gen.sample_lines"), self._load_sample_lines)
        self.btn_sample_hole = self._make_tb_btn(sb_bar_frame, tr("path_gen.sample_hole"), self._load_sample_hole)
        for b in (
            self.btn_sample_curve,
            self.btn_sample_cross,
            self.btn_sample_loop,
            self.btn_sample_area,
            self.btn_sample_lines,
            self.btn_sample_hole,
        ):
            sb_bar.addWidget(b)

        sb_bar.addWidget(self._vsep(sb_bar_frame))

        self._sb_tool_group = QButtonGroup(self)
        self._sb_tool_group.setExclusive(True)

        self.btn_sb_brush = self._make_tb_btn(
            sb_bar_frame, tr("path_gen.sb_tool_draw"), lambda: self.sandbox.set_tool_mode("brush"),
            icon=IconFactory.get_icon("brush", 15), checkable=True, checked=True,
        )
        self.btn_sb_eraser = self._make_tb_btn(
            sb_bar_frame, tr("path_gen.sb_tool_erase"), lambda: self.sandbox.set_tool_mode("eraser"),
            icon=IconFactory.get_icon("eraser", 15), checkable=True,
        )
        self.btn_sb_pan = self._make_tb_btn(
            sb_bar_frame, tr("path_gen.sb_tool_pan"), lambda: self.sandbox.set_tool_mode("pan"),
            icon=IconFactory.get_icon("move", 15), checkable=True,
        )
        for b in (self.btn_sb_brush, self.btn_sb_eraser, self.btn_sb_pan):
            self._sb_tool_group.addButton(b)
            sb_bar.addWidget(b)

        self.btn_sample_clear = self._make_tb_btn(
            sb_bar_frame, tr("path_gen.sample_clear"), self._clear_sandbox,
            icon=IconFactory.get_icon("trash", 15),
        )
        sb_bar.addWidget(self.btn_sample_clear)

        sb_bar.addStretch(1)
        sb_bar.addWidget(self._vsep(sb_bar_frame))

        self.btn_sb_zoom_out = self._make_tb_btn(
            sb_bar_frame, tr("path_gen.zoom_out_tooltip"), lambda: self.sandbox.zoom_out(),
            icon=IconFactory.get_icon("zoom-out", 15),
        )
        self.btn_sb_zoom_in = self._make_tb_btn(
            sb_bar_frame, tr("path_gen.zoom_in_tooltip"), lambda: self.sandbox.zoom_in(),
            icon=IconFactory.get_icon("zoom-in", 15),
        )
        self.btn_sb_fit = self._make_tb_btn(
            sb_bar_frame, tr("path_gen.sb_fit_tooltip"), lambda: self.sandbox.fit_to_view(),
            icon=IconFactory.get_icon("fit", 15),
        )
        self.btn_sb_center = self._make_tb_btn(
            sb_bar_frame, tr("path_gen.sb_center_tooltip"), lambda: self.sandbox.center_view(),
            icon=IconFactory.get_icon("center", 15),
        )
        self.btn_sb_grid = self._make_tb_btn(
            sb_bar_frame, tr("path_gen.grid_toggle_tooltip"), None,
            icon=IconFactory.get_icon("grid", 15), checkable=True, checked=True,
        )
        for b in (
            self.btn_sb_zoom_out,
            self.btn_sb_zoom_in,
            self.btn_sb_fit,
            self.btn_sb_center,
            self.btn_sb_grid,
        ):
            sb_bar.addWidget(b)

        right_layout.addWidget(sb_bar_frame)

        # Hero Interactive Path Sandbox
        self.sandbox = AutoTileSandboxWidget(
            ruleset=None,
            asset_manager=self.asset_manager,
            cols=11,
            rows=8,
            tile_size=36,
            parent=right_widget,
        )
        self.sandbox.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.sandbox.animation_frame_changed.connect(self._on_sandbox_anim_frame_changed)
        self.btn_sb_grid.toggled.connect(self.sandbox.set_show_grid)
        right_layout.addWidget(self.sandbox, 3)

        # Compact Analysis Results Section (1-line summary + expandable diagnostics)
        self.sec_analysis = _CollapsibleSection(tr("path_gen.sec_analysis"), expanded=False, parent=right_widget)
        an_top = QHBoxLayout()
        an_top.setContentsMargins(0, 0, 0, 0)
        an_top.setSpacing(6)
        self.lbl_analysis_summary = QLabel("", right_widget)
        self.lbl_analysis_summary.setObjectName("detectedBadge")
        an_top.addWidget(self.lbl_analysis_summary)
        self.lbl_compat_info = QLabel(tr("path_gen.compat_default"), right_widget)
        self.lbl_compat_info.setObjectName("mutedLabel")
        an_top.addWidget(self.lbl_compat_info, 1)
        right_layout.addLayout(an_top)

        self.lbl_status = QLabel("", self.sec_analysis.content)
        self.lbl_status.setObjectName("mutedLabel")
        self.lbl_status.setWordWrap(True)
        self.sec_analysis.content_layout.addWidget(self.lbl_status)

        self.lbl_diag_details = QLabel("", self.sec_analysis.content)
        self.lbl_diag_details.setObjectName("mutedLabel")
        self.lbl_diag_details.setWordWrap(True)
        self.sec_analysis.content_layout.addWidget(self.lbl_diag_details)
        right_layout.addWidget(self.sec_analysis)

        # Redesigned Collapsible Variants & Exceptions Studio
        self.sec_variants = _CollapsibleSection(tr("path_gen.grp_variants"), expanded=False, parent=right_widget)

        # Filter pills row
        vfilter_row = QHBoxLayout()
        vfilter_row.setContentsMargins(0, 0, 0, 0)
        vfilter_row.setSpacing(4)
        self._variant_filter_group = QButtonGroup(self)
        self._variant_filter_group.setExclusive(True)
        self._variant_filter_buttons: dict[str, QToolButton] = {}
        for fkey, tkey in (
            ("all", "path_gen.vfilter_all"),
            ("auto", "path_gen.vfilter_auto"),
            ("manual", "path_gen.vfilter_manual"),
            ("missing", "path_gen.vfilter_missing"),
            ("locked", "path_gen.vfilter_locked"),
            ("review", "path_gen.vfilter_review"),
        ):
            fb = QToolButton(self.sec_variants.content)
            fb.setObjectName("filterPill")
            fb.setCheckable(True)
            fb.setChecked(fkey == "all")
            fb.setText(tr(tkey))
            fb.clicked.connect(lambda _c, k=fkey: self._set_variant_filter(k))
            self._variant_filter_group.addButton(fb)
            self._variant_filter_buttons[fkey] = fb
            vfilter_row.addWidget(fb)
        vfilter_row.addStretch(1)
        self.sec_variants.content_layout.addLayout(vfilter_row)

        # Visual Variant List (3x3 graphical mask shape + tile thumbnail + metadata)
        self.list_variants = QListWidget(self.sec_variants.content)
        self.list_variants.setIconSize(QSize(46, 22))
        self.list_variants.setMaximumHeight(140)
        self.list_variants.currentRowChanged.connect(self._on_variant_list_row_changed)
        self.sec_variants.content_layout.addWidget(self.list_variants)

        # Compatibility ComboBox kept synchronized for existing APIs/tests
        self.cmb_custom_variants = QComboBox(self.sec_variants.content)
        self.cmb_custom_variants.setVisible(False)
        self.cmb_custom_variants.currentIndexChanged.connect(self._on_custom_variant_highlighted)
        self.sec_variants.content_layout.addWidget(self.cmb_custom_variants)

        # Variant Detail Inspector Row 1: Mask + Role + Priority + Weight
        insp_row1 = QHBoxLayout()
        insp_row1.setContentsMargins(0, 0, 0, 0)
        insp_row1.setSpacing(6)

        self.cmb_variant_mask = QComboBox(self.sec_variants.content)
        for label, mval in (
            (tr("path_gen.mask_t_n"), MASK_N | MASK_E | MASK_W),
            (tr("path_gen.mask_t_s"), MASK_S | MASK_E | MASK_W),
            (tr("path_gen.mask_t_e"), MASK_E | MASK_N | MASK_S),
            (tr("path_gen.mask_t_w"), MASK_W | MASK_N | MASK_S),
            (tr("path_gen.mask_cross"), MASK_N | MASK_E | MASK_S | MASK_W),
            (tr("path_gen.mask_horiz"), MASK_E | MASK_W),
            (tr("path_gen.mask_vert"), MASK_N | MASK_S),
            (tr("path_gen.mask_corner_ne"), MASK_N | MASK_E),
            (tr("path_gen.mask_corner_se"), MASK_S | MASK_E),
            (tr("path_gen.mask_corner_sw"), MASK_S | MASK_W),
            (tr("path_gen.mask_corner_nw"), MASK_N | MASK_W),
            (tr("path_gen.mask_end_n"), MASK_S),
            (tr("path_gen.mask_end_s"), MASK_N),
            (tr("path_gen.mask_end_w"), MASK_E),
            (tr("path_gen.mask_end_e"), MASK_W),
            (tr("path_gen.mask_center"), 0b11111111),
            (tr("path_gen.mask_single"), 0),
            (tr("path_gen.mask_deco"), -1),
        ):
            self.cmb_variant_mask.addItem(label, mval)
        for mask in CANONICAL_47_MASKS:
            if self.cmb_variant_mask.findData(mask) < 0:
                self.cmb_variant_mask.addItem(f"#{mask}", mask)
        insp_row1.addWidget(self.cmb_variant_mask, 1)

        self.cmb_variant_role = QComboBox(self.sec_variants.content)
        for role_name in VARIANT_ROLES:
            self.cmb_variant_role.addItem(role_name, role_name)
        self.cmb_variant_role.setToolTip(tr("path_gen.role_tooltip"))
        insp_row1.addWidget(self.cmb_variant_role)

        self.spin_variant_prio = QSpinBox(self.sec_variants.content)
        self.spin_variant_prio.setRange(1, 999)
        self.spin_variant_prio.setValue(10)
        self.spin_variant_prio.setPrefix("P: ")
        self.spin_variant_prio.setMinimumWidth(78)
        insp_row1.addWidget(self.spin_variant_prio)

        self.spin_variant_weight = QDoubleSpinBox(self.sec_variants.content)
        self.spin_variant_weight.setRange(0.1, 100.0)
        self.spin_variant_weight.setSingleStep(0.5)
        self.spin_variant_weight.setValue(1.0)
        self.spin_variant_weight.setPrefix("W: ")
        self.spin_variant_weight.setMinimumWidth(86)
        insp_row1.addWidget(self.spin_variant_weight)
        self.sec_variants.content_layout.addLayout(insp_row1)

        # Variant Actions Row 2: Assign, Lock, Delete, Compatibility, Re-analyze Missing
        insp_row2 = QHBoxLayout()
        insp_row2.setContentsMargins(0, 0, 0, 0)
        insp_row2.setSpacing(6)

        self.btn_add_variant = QPushButton(tr("path_gen.btn_assign"), self.sec_variants.content)
        self.btn_add_variant.setIcon(IconFactory.get_icon("plus", 14))
        self.btn_add_variant.clicked.connect(self._add_custom_variant)
        insp_row2.addWidget(self.btn_add_variant)

        self.btn_lock_variant = QToolButton(self.sec_variants.content)
        self.btn_lock_variant.setIcon(IconFactory.get_icon("lock", 15))
        self.btn_lock_variant.setFixedSize(26, 26)
        self.btn_lock_variant.setToolTip(tr("path_gen.btn_lock_tooltip"))
        self.btn_lock_variant.clicked.connect(self._toggle_lock_selected_variant)
        insp_row2.addWidget(self.btn_lock_variant)

        self.btn_del_variant = QToolButton(self.sec_variants.content)
        self.btn_del_variant.setIcon(IconFactory.get_icon("trash", 15))
        self.btn_del_variant.setFixedSize(26, 26)
        self.btn_del_variant.setToolTip(tr("path_gen.btn_delete_saved"))
        self.btn_del_variant.clicked.connect(self._remove_selected_custom_variant)
        insp_row2.addWidget(self.btn_del_variant)

        insp_row2.addStretch(1)

        self.btn_suggest_compat = QPushButton(tr("path_gen.btn_compat"), self.sec_variants.content)
        self.btn_suggest_compat.setToolTip(tr("path_gen.btn_compat_tooltip"))
        self.btn_suggest_compat.clicked.connect(self._auto_suggest_compatibility)
        insp_row2.addWidget(self.btn_suggest_compat)

        self.btn_reanalyze_missing = QPushButton(tr("path_gen.btn_reanalyze_missing"), self.sec_variants.content)
        self.btn_reanalyze_missing.setToolTip(tr("path_gen.btn_reanalyze_missing_tooltip"))
        self.btn_reanalyze_missing.clicked.connect(self._reanalyze_unassigned_variants)
        insp_row2.addWidget(self.btn_reanalyze_missing)
        self.sec_variants.content_layout.addLayout(insp_row2)

        right_layout.addWidget(self.sec_variants)

        right_widget.setMinimumWidth(420)
        splitter.addWidget(right_widget)
        splitter.setCollapsible(0, False)
        splitter.setCollapsible(1, False)
        splitter.setSizes([490, 650])
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 5)
        root.addWidget(splitter, 1)

        # ======================================================================
        # BOTTOM ACTION BAR (PINNED: LOAD PRESET + PATH NAME + CANCEL / SAVE / SAVE & PAINT)
        # ======================================================================
        bottom_bar = QFrame(self)
        bottom_bar.setObjectName("bottomActionBar")
        bb_layout = QHBoxLayout(bottom_bar)
        # Reserve the bottom-right corner for QSizeGrip so it never overlaps
        # the primary action button (visible as a clipped corner on X11).
        grip_reserve = 0
        if self.isSizeGripEnabled():
            try:
                grip_px = int(
                    self.style().pixelMetric(QStyle.PixelMetric.PM_SizeGripSize, None, self)
                )
            except Exception:
                grip_px = 16
            grip_reserve = max(14, grip_px) + 4
        bb_layout.setContentsMargins(12, 8, 12 + grip_reserve, 8)
        bb_layout.setSpacing(8)

        # Compact preset loader (replaces duplicated library panel)
        self.cmb_saved = QComboBox(bottom_bar)
        self.cmb_saved.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_saved.setMinimumContentsLength(10)
        self.cmb_saved.setMinimumWidth(140)
        self.cmb_saved.setMaximumWidth(220)
        self.cmb_saved.setToolTip(tr("path_gen.load_preset_tooltip"))
        self.cmb_saved.currentIndexChanged.connect(self._on_saved_autotile_selected)
        bb_layout.addWidget(self.cmb_saved)

        self.lbl_name_bar = QLabel(tr("path_gen.name_label"), bottom_bar)
        self.lbl_name_bar.setObjectName("sectionTitle")
        bb_layout.addWidget(self.lbl_name_bar)

        self.edit_name = QLineEdit(bottom_bar)
        self.edit_name.setPlaceholderText(tr("path_gen.name_placeholder"))
        self.edit_name.setMinimumWidth(140)
        bb_layout.addWidget(self.edit_name, 1)

        self.btn_cancel = QPushButton(tr("common.cancel"), bottom_bar)
        self.btn_cancel.setMinimumHeight(32)
        self.btn_cancel.clicked.connect(self.reject)
        bb_layout.addWidget(self.btn_cancel)

        self.btn_save_only = QPushButton(tr("path_gen.btn_save_only"), bottom_bar)
        self.btn_save_only.setIcon(IconFactory.get_icon("save", 15))
        self.btn_save_only.setMinimumHeight(32)
        self.btn_save_only.clicked.connect(self._save_path_only)
        bb_layout.addWidget(self.btn_save_only)

        self.btn_accept = QPushButton(tr("path_gen.btn_save_paint"), bottom_bar)
        self.btn_accept.setObjectName("primaryAccentBtn")
        self.btn_accept.setIcon(IconFactory.get_icon("brush", 15))
        self.btn_accept.setMinimumHeight(32)
        self.btn_accept.setDefault(True)
        self.btn_accept.clicked.connect(self._accept_and_paint)
        bb_layout.addWidget(self.btn_accept)

        root.addWidget(bottom_bar)
        self._refresh_pattern_icons()

    def _add_form_row(self, form: QFormLayout, label_key: str, widget: QWidget) -> Tuple[QLabel, QWidget]:
        lbl = QLabel(tr(label_key))
        self._form_labels[id(widget)] = lbl
        form.addRow(lbl, widget)
        return lbl, widget

    @staticmethod
    def _vsep(parent: QWidget) -> QFrame:
        sep = QFrame(parent)
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setFixedHeight(18)
        return sep

    @staticmethod
    def _make_tb_btn(
        parent: QWidget,
        tooltip: str,
        callback: Optional[Any],
        icon: Optional[QIcon] = None,
        checkable: bool = False,
        checked: bool = False,
    ) -> QToolButton:
        btn = QToolButton(parent)
        btn.setFixedSize(26, 26)
        btn.setToolTip(tooltip)
        btn.setCheckable(checkable)
        if checkable:
            btn.setChecked(checked)
        if icon is not None:
            btn.setIcon(icon)
            btn.setIconSize(QSize(15, 15))
        if callback is not None:
            btn.clicked.connect(callback)
        return btn

    def _refresh_pattern_icons(self) -> None:
        try:
            col = QColor(get_theme_manager().current_theme.colors.get("text_primary", "#e4e4e7"))
        except Exception:
            col = self.palette().windowText().color()
        for btn, pat in (
            (self.btn_sample_curve, "s_path"),
            (self.btn_sample_cross, "cross"),
            (self.btn_sample_loop, "loop"),
            (self.btn_sample_area, "area"),
            (self.btn_sample_lines, "lines"),
            (self.btn_sample_hole, "hole"),
        ):
            btn.setIcon(_make_pattern_icon(pat, col))
            btn.setIconSize(QSize(16, 16))

    # --------------------------------------------------------------------------
    # SEARCHABLE TILESET POPULATION & SELECTION
    # --------------------------------------------------------------------------
    def _populate_tilesets(self, initial_asset_id: Optional[str] = None) -> None:
        self._all_tileset_assets = [
            a for a in self.asset_manager.assets.values()
            if a.asset_type == AssetType.TILESET
        ]
        self._all_tileset_assets.sort(key=lambda a: a.name.casefold())
        self._refill_tileset_combo(preferred_id=initial_asset_id)

    def _filter_tileset_combo(self, _text: str) -> None:
        cur_id = self.cmb_tileset.currentData()
        self._refill_tileset_combo(preferred_id=cur_id)

    def _refill_tileset_combo(self, preferred_id: Optional[str] = None) -> None:
        q = self.txt_tileset_search.text().strip().casefold()
        self.cmb_tileset.blockSignals(True)
        self.cmb_tileset.clear()

        matched: List[Asset] = []
        for a in self._all_tileset_assets:
            if q:
                fname = os.path.basename((a.file_path or "").replace("\\", "/"))
                haystack = f"{a.name}\n{fname}\n{a.category_path}".casefold()
                if q not in haystack and not all(tok in haystack for tok in q.split()):
                    continue
            matched.append(a)

        selected_idx = 0
        for idx, asset in enumerate(matched):
            cfg = asset.tileset_config
            tw = cfg.tile_width if cfg else 32
            th = cfg.tile_height if cfg else 32
            label = f"{asset.name} ({tw}×{th})"
            self.cmb_tileset.addItem(label, asset.id)
            if preferred_id and asset.id == preferred_id:
                selected_idx = idx

        self.cmb_tileset.blockSignals(False)

        if matched:
            self.cmb_tileset.setCurrentIndex(selected_idx)
            self._on_tileset_changed(selected_idx)
        else:
            self.selected_asset = None
            self.sheet_canvas.set_sheet(None)
            self.lbl_tileset_info.setText(tr("path_gen.no_tilesets"))
            self.btn_accept.setEnabled(False)
            self.btn_save_only.setEnabled(False)

    def _load_autotile_for_editing(self, autotile_id: str) -> None:
        at = self.engine.get_rpg_autotile(autotile_id)
        if not at:
            return
        self._editing_autotile_id = at.id
        if at.source_asset_id:
            idx = self.cmb_tileset.findData(at.source_asset_id)
            if idx >= 0:
                self.cmb_tileset.setCurrentIndex(idx)
        self.selected_col = max(0, int(at.source_col))
        self.selected_row = max(0, int(at.source_row))
        self.selected_w_tiles = max(1, int(at.source_w_tiles))
        self.selected_h_tiles = max(1, int(at.source_h_tiles))
        self.sheet_canvas.set_selected_tile(
            self.selected_col, self.selected_row, self.selected_w_tiles, self.selected_h_tiles
        )

        display_mode = {"automatic": "auto", "texture_synthesis": "single_tile",
                        "prebuilt_tiles": "prebuilt_analysis", "block_2x3_vx": "rpg_vx_2x3"}.get(at.generation_mode, at.generation_mode)
        self._loaded_region = (at.source_asset_id, self.selected_col, self.selected_row, self.selected_w_tiles, self.selected_h_tiles)
        self._legacy_material = at.material_type
        self._legacy_mode = ((display_mode, at.generation_mode) if at.generation_mode not in
                             ("automatic", "texture_synthesis", "prebuilt_tiles") else None)
        for combo, val in (
            (self.cmb_mode, display_mode),
            (self.cmb_style, at.edge_style),
            (self.cmb_orientation, getattr(at, "texture_orientation", "auto")),
        ):
            c_idx = combo.findData(val)
            if c_idx < 0:
                combo.addItem(tr("path_gen.saved_setting", value=val), val)
                c_idx = combo.count() - 1
            if c_idx >= 0:
                combo.blockSignals(True)
                combo.setCurrentIndex(c_idx)
                combo.blockSignals(False)

        self.chk_adjacent.blockSignals(True)
        self.chk_adjacent.setChecked(bool(getattr(at, "inspect_adjacent", False)))
        self.chk_adjacent.blockSignals(False)

        terrain_idx = self.cmb_terrain.findData(at.terrain_type)
        if terrain_idx < 0:
            self.cmb_terrain.addItem(at.terrain_type, at.terrain_type)
            terrain_idx = self.cmb_terrain.count() - 1
        self.cmb_terrain.setCurrentIndex(terrain_idx)

        self.spin_path_width.blockSignals(True)
        self.spin_path_width.setValue(max(1, min(5, int(at.path_width))))
        self.spin_path_width.blockSignals(False)

        best_rim_idx = 1
        best_diff = 999.0
        for i in range(self.cmb_rim_balance.count()):
            diff = abs(float(self.cmb_rim_balance.itemData(i)) - float(at.rim_balance))
            if diff < best_diff:
                best_diff = diff
                best_rim_idx = i
        self.cmb_rim_balance.blockSignals(True)
        self.cmb_rim_balance.setCurrentIndex(best_rim_idx)
        self.cmb_rim_balance.blockSignals(False)

        self.edit_name.setText(at.name)

        self._restore_variants = True
        self._variant_analysis_key = None
        self._custom_variants = [v.clone() for v in at.custom_variants]
        self._refresh_custom_variants_combo()
        self._regenerate_autotile()

    def _on_tileset_changed(self, index: int) -> None:
        self._group_cells = None
        self._selected_group_key = None
        self._analysis_request = None
        self._analysis_key = None
        self._variant_analysis_key = None
        self._synthesis_key = None
        self._prebuilt_result = None
        self._loaded_region = None
        if index < 0:
            self.selected_asset = None
            self._detected_groups = []
            self.cmb_material_groups.clear()
            self.sheet_canvas.set_sheet(None)
            self._invalidate_current_generation(tr("path_gen.no_tilesets"))
            return
        asset_id = self.cmb_tileset.itemData(index)
        asset = self.asset_manager.get_asset(asset_id)
        if not asset:
            self.selected_asset = None
            self._detected_groups = []
            self.cmb_material_groups.clear()
            self.sheet_canvas.set_sheet(None)
            self._invalidate_current_generation(tr("path_gen.tileset_load_err"))
            return

        self.selected_asset = asset
        self.cmb_material_groups.setVisible(False)
        self.cmb_material_groups.blockSignals(True)
        self.cmb_material_groups.clear()
        self.cmb_material_groups.blockSignals(False)
        self._detected_groups = []
        pm = self.asset_manager.get_pixmap(asset.id)
        cfg = asset.tileset_config
        tw = cfg.tile_width if cfg else 32
        th = cfg.tile_height if cfg else 32

        if pm and not pm.isNull():
            self.sheet_canvas.set_sheet(pm, tw, th, tileset_config=cfg)
            if cfg is not None:
                g = cfg.compute_grid(pm.width(), pm.height())
                cols, rows = g["cols"], g["rows"]
            else:
                cols, rows = pm.width() // tw, pm.height() // th
            self.lbl_tileset_info.setText(
                tr(
                    "path_gen.tileset_info",
                    w=pm.width(),
                    h=pm.height(),
                    tw=tw,
                    th=th,
                    cols=cols,
                    rows=rows,
                    count=cols * rows,
                )
            )
            self.selected_col = min(self.selected_col, max(0, cols - 1))
            self.selected_row = min(self.selected_row, max(0, rows - 1))
            self.selected_w_tiles = 1
            self.selected_h_tiles = 1
            self.sheet_canvas.set_selected_tile(self.selected_col, self.selected_row, 1, 1)
            self._retain_variants_for_current_source()
            self._regenerate_autotile()
        else:
            self.sheet_canvas.set_sheet(None)
            self.lbl_tileset_info.setText(tr("path_gen.tileset_load_err"))
            self._invalidate_current_generation(tr("path_gen.tileset_load_err"))

    def _on_tile_clicked(self, col: int, row: int) -> None:
        self._group_cells = None
        self._selected_group_key = None
        self._loaded_region = None
        self._analysis_request = None
        if self.cmb_material_groups.count() > 0:
            self.cmb_material_groups.blockSignals(True)
            self.cmb_material_groups.setCurrentIndex(0)
            self.cmb_material_groups.blockSignals(False)
        self.selected_col = col
        self.selected_row = row
        self.selected_w_tiles = 1
        self.selected_h_tiles = 1
        self.sheet_canvas.set_selected_tile(col, row, 1, 1)
        self._retain_variants_for_current_source()
        if self.selected_asset and not self._editing_autotile_id:
            self.edit_name.setText(f"{self.selected_asset.name} ({col},{row})")
        self._regenerate_autotile()

    def _on_region_selected(self, col: int, row: int, w_tiles: int, h_tiles: int) -> None:
        self._group_cells = None
        self._selected_group_key = None
        self._loaded_region = None
        self._analysis_request = None
        if self.cmb_material_groups.count() > 0:
            self.cmb_material_groups.blockSignals(True)
            self.cmb_material_groups.setCurrentIndex(0)
            self.cmb_material_groups.blockSignals(False)
        self.selected_col = col
        self.selected_row = row
        self.selected_w_tiles = max(1, int(w_tiles))
        self.selected_h_tiles = max(1, int(h_tiles))
        self.sheet_canvas.set_selected_tile(
            self.selected_col, self.selected_row, self.selected_w_tiles, self.selected_h_tiles
        )
        self._retain_variants_for_current_source()
        if self.selected_asset and not self._editing_autotile_id:
            dim = f" {self.selected_w_tiles}×{self.selected_h_tiles}" if (self.selected_w_tiles > 1 or self.selected_h_tiles > 1) else ""
            self.edit_name.setText(f"{self.selected_asset.name} ({col},{row}){dim}")
        self._regenerate_autotile()

    def _retain_variants_for_current_source(self) -> None:
        """Drop assigned variants outside the currently selected source material."""
        if not self.selected_asset:
            retained = []
        else:
            config = self.selected_asset.tileset_config
            tw = config.tile_width if config else 32
            th = config.tile_height if config else 32
            left = self.selected_col * tw
            top = self.selected_row * th
            right = left + self.selected_w_tiles * tw
            bottom = top + self.selected_h_tiles * th
            allowed_cells = self._group_cells
            retained = []
            for variant in self._custom_variants:
                if variant.source_asset_id != self.selected_asset.id:
                    continue
                if variant.source_rect and len(variant.source_rect) == 4:
                    sx, sy, sw, sh = variant.source_rect
                else:
                    sx = variant.source_col * tw
                    sy = variant.source_row * th
                    sw = variant.width_tiles * tw
                    sh = variant.height_tiles * th
                if sw <= 0 or sh <= 0 or sx < left or sy < top or sx + sw > right or sy + sh > bottom:
                    continue
                if allowed_cells:
                    c0, r0 = sx // tw, sy // th
                    c1, r1 = (sx + sw - 1) // tw, (sy + sh - 1) // th
                    if any((c, r) not in allowed_cells
                           for r in range(r0, r1 + 1)
                           for c in range(c0, c1 + 1)):
                        continue
                retained.append(variant)
        if len(retained) != len(self._custom_variants):
            self._custom_variants = retained
            self._refresh_custom_variants_combo()

    # --------------------------------------------------------------------------
    # AUTO-ANALYZE SHEET & SELECTION
    # --------------------------------------------------------------------------
    def _format_layout_kind(self, layout_kind: str, w: int, h: int) -> str:
        if layout_kind == "blob_47_12x4":
            return tr("path_gen.layout_blob_12x4")
        if layout_kind == "blob_47_24x8":
            return tr("path_gen.layout_blob_24x8")
        if layout_kind == "blob_47_4x12":
            return tr("path_gen.layout_blob_4x12")
        if layout_kind == "subblock_4x4_hole":
            return tr("path_gen.layout_subblock_4x4")
        if layout_kind == "prebuilt_grid":
            return tr("path_gen.layout_prebuilt_grid", w=w, h=h)
        if layout_kind == "rpg_vx_2x3":
            return tr("path_gen.layout_rpg_vx_2x3")
        return f"{w}×{h}"

    def _analyze_current_selection(self) -> None:
        """Runs Prebuilt Tile Analysis explicitly on the currently selected region."""
        if not self.selected_asset:
            return
        idx_prebuilt = self.cmb_mode.findData("prebuilt_analysis")
        if idx_prebuilt >= 0 and self.cmb_mode.currentIndex() != idx_prebuilt:
            self.cmb_mode.setCurrentIndex(idx_prebuilt)
        else:
            self._regenerate_autotile()

    def _auto_analyze_sheet(self, synchronous: bool = False) -> None:
        if not self.selected_asset:
            return
        pm = self.asset_manager.get_pixmap(self.selected_asset.id)
        if not pm or pm.isNull():
            return
        ts_cfg = self.selected_asset.tileset_config
        sheet, tw, th = extract_packed_tileset_image(pm.toImage(), ts_cfg)

        if self._analyze_worker is not None and self._analyze_worker.isRunning():
            self._analyze_worker.cancel()
            self._analyze_worker.wait(500)

        if synchronous:
            groups = detect_sheet_material_groups(sheet, tw, th)
            self._on_sheet_groups_detected(groups, sheet, tw, th)
            return

        self.btn_analyze_sheet.setEnabled(False)
        self.lbl_compat_info.setText(tr("path_gen.analyzing_sheet"))
        worker = _SheetAnalyzeWorker(sheet, tw, th, parent=self)
        asset_id = self.selected_asset.id
        source_cache_key = pm.cacheKey()

        def receive_groups(groups: List[Any]) -> None:
            if (
                self._analyze_worker is not worker
                or not self.selected_asset
                or self.selected_asset.id != asset_id
            ):
                return
            current_pixmap = self.asset_manager.get_pixmap(asset_id)
            if not current_pixmap or current_pixmap.isNull() or current_pixmap.cacheKey() != source_cache_key:
                return
            self._on_sheet_groups_detected(groups, sheet, tw, th)

        worker.groups_ready.connect(receive_groups)
        worker.finished.connect(
            lambda: self.btn_analyze_sheet.setEnabled(
                self._analyze_worker is worker
                or self._analyze_worker is None
                or not self._analyze_worker.isRunning()
            )
        )
        self._analyze_worker = worker
        worker.start()

    def _on_sheet_groups_detected(
        self, groups: List[Any], sheet: QImage, tw: int, th: int
    ) -> None:
        previous_group_key = self._selected_group_key
        self.btn_analyze_sheet.setEnabled(True)
        self._detected_groups = list(groups or [])
        self.sheet_canvas.set_detected_groups(self._detected_groups)

        self.cmb_material_groups.blockSignals(True)
        self.cmb_material_groups.clear()
        if self._detected_groups:
            self.cmb_material_groups.addItem(
                tr("path_gen.select_group_placeholder", count=len(self._detected_groups)),
                None,
            )
            for g in self._detected_groups:
                crop = sheet.copy(g.col * tw, g.row * th, min(g.w_tiles, 4) * tw, min(g.h_tiles, 4) * th)
                icon = QIcon(
                    QPixmap.fromImage(crop).scaled(
                        20, 20, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation
                    )
                )
                layout_txt = self._format_layout_kind(g.layout_kind, g.w_tiles, g.h_tiles)
                lbl = tr(
                    "path_gen.group_item_fmt",
                    idx=g.group_id,
                    col=g.col,
                    row=g.row,
                    w=g.w_tiles,
                    h=g.h_tiles,
                    layout=layout_txt,
                    count=g.tile_count,
                )
                self.cmb_material_groups.addItem(icon, lbl, self._material_group_key(g))
            self.cmb_material_groups.setVisible(True)
            self.lbl_compat_info.setText(
                tr("path_gen.groups_detected", count=len(self._detected_groups))
            )
        else:
            self.cmb_material_groups.setVisible(False)
            self.lbl_compat_info.setText(tr("path_gen.groups_none"))
        self.cmb_material_groups.blockSignals(False)
        if previous_group_key:
            selected_group = next(
                (
                    group
                    for group in self._detected_groups
                    if self._material_group_key(group) == previous_group_key
                ),
                None,
            )
            if selected_group is None:
                self._invalidate_selected_group()
            else:
                index = self.cmb_material_groups.findData(previous_group_key)
                if index >= 0:
                    self.cmb_material_groups.blockSignals(True)
                    self.cmb_material_groups.setCurrentIndex(index)
                    self.cmb_material_groups.blockSignals(False)
                self._select_detected_group(selected_group)

    def _on_canvas_group_clicked(self, group_id: int) -> None:
        group = next(
            (group for group in self._detected_groups if group.group_id == group_id),
            None,
        )
        if group is None:
            self._invalidate_selected_group()
            return
        index = self.cmb_material_groups.findData(self._material_group_key(group))
        if index >= 0:
            self.cmb_material_groups.blockSignals(True)
            self.cmb_material_groups.setCurrentIndex(index)
            self.cmb_material_groups.blockSignals(False)
        self._select_detected_group(group)

    def _on_material_group_chosen(self, index: int) -> None:
        if index < 0:
            return
        group_key = self.cmb_material_groups.itemData(index)
        if not group_key:
            return
        if (
            not isinstance(group_key, tuple)
            or len(group_key) != 5
            or not self.selected_asset
            or group_key[0] != self.selected_asset.id
        ):
            self._invalidate_selected_group()
            return
        group = next(
            (
                candidate
                for candidate in self._detected_groups
                if self._material_group_key(candidate) == group_key
            ),
            None,
        )
        if group is None:
            self._invalidate_selected_group()
            return
        self._select_detected_group(group)

    def _material_group_key(self, group: Any) -> Tuple[str, int, int, int, int]:
        return (
            self.selected_asset.id if self.selected_asset else "",
            int(group.col),
            int(group.row),
            int(group.w_tiles),
            int(group.h_tiles),
        )

    def _select_detected_group(self, group: Any) -> None:
        self._group_cells = group.cells or None
        self._selected_group_key = self._material_group_key(group)
        c, r = int(group.col), int(group.row)
        w, h = max(1, int(group.w_tiles)), max(1, int(group.h_tiles))
        self.selected_col, self.selected_row = c, r
        self.selected_w_tiles, self.selected_h_tiles = w, h
        self.sheet_canvas.set_selected_tile(c, r, w, h)
        self._retain_variants_for_current_source()
        if self.selected_asset and not self._editing_autotile_id:
            self.edit_name.setText(f"{self.selected_asset.name} ({c},{r}) {w}×{h}")
        self._regenerate_autotile()

    def _invalidate_selected_group(self) -> None:
        self._group_cells = None
        self._selected_group_key = None
        self._invalidate_current_generation(tr("path_gen.group_unavailable"))

    def _invalidate_current_generation(self, message: str) -> None:
        self._analysis_request = None
        self.current_autotile = None
        self.sandbox.set_active_rpg_autotile(None)
        self.btn_accept.setEnabled(False)
        self.btn_save_only.setEnabled(False)
        self.lbl_analysis_summary.clear()
        self.lbl_diag_details.clear()
        self.lbl_status.setText(message)

    # --------------------------------------------------------------------------
    # VISUAL VARIANTS & EXCEPTIONS STUDIO
    # --------------------------------------------------------------------------
    def _set_variant_filter(self, mode: str) -> None:
        self._variant_filter_mode = mode
        self._refresh_variant_list_widget()

    def _add_custom_variant(self) -> None:
        if not self.selected_asset:
            return
        mask = int(self.cmb_variant_mask.currentData())
        label = self.cmb_variant_mask.currentText()
        role = str(self.cmb_variant_role.currentData() or "auto")
        ts_cfg = self.selected_asset.tileset_config
        tw = ts_cfg.tile_width if ts_cfg else 32
        th = ts_cfg.tile_height if ts_cfg else 32
        pm = self.asset_manager.get_pixmap(self.selected_asset.id)
        edges = {}
        if pm and not pm.isNull():
            measured = self.engine.analyzer.analyze_variant(
                pm.toImage(), self.selected_asset.id, self.selected_col, self.selected_row,
                self.selected_w_tiles, self.selected_h_tiles, tileset_config=ts_cfg,
                cache_key=str(pm.cacheKey()),
            )
            edges = measured.edges
        variant = CustomPathVariant(
            mask=mask,
            source_asset_id=self.selected_asset.id,
            source_col=self.selected_col,
            source_row=self.selected_row,
            width_tiles=self.selected_w_tiles,
            height_tiles=self.selected_h_tiles,
            source_rect=(
                self.selected_col * tw,
                self.selected_row * th,
                self.selected_w_tiles * tw,
                self.selected_h_tiles * th,
            ),
            role=role,
            surface_width_px=self.selected_w_tiles * tw,
            surface_width_tiles=self.selected_w_tiles,
            edges=edges,
            priority=int(self.spin_variant_prio.value()),
            weight=float(self.spin_variant_weight.value()),
            name=f"{label} [{self.selected_w_tiles}×{self.selected_h_tiles} @ {self.selected_col},{self.selected_row}]",
            origin="manual",
            confidence=1.0,
        )
        self._custom_variants.append(variant)
        self._refresh_custom_variants_combo()
        self._regenerate_autotile()

    def _toggle_lock_selected_variant(self) -> None:
        vid = self._selected_variant_id()
        if not vid:
            return
        for v in self._custom_variants:
            if v.id == vid:
                v.locked = not v.locked
                break
        self._refresh_custom_variants_combo(preserve_id=vid)

    def _remove_selected_custom_variant(self) -> None:
        vid = self._selected_variant_id()
        if not vid:
            return
        self._custom_variants = [v for v in self._custom_variants if v.id != vid]
        self._refresh_custom_variants_combo()
        self._regenerate_autotile()

    def _selected_variant_id(self) -> Optional[str]:
        item = self.list_variants.currentItem()
        if item is not None:
            data = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(data, str) and data:
                return data
        idx = self.cmb_custom_variants.currentIndex()
        if idx >= 0:
            return self.cmb_custom_variants.itemData(idx)
        return None

    def _reanalyze_unassigned_variants(self) -> None:
        if not self.selected_asset:
            return
        pm = self.asset_manager.get_pixmap(self.selected_asset.id)
        if not pm or pm.isNull():
            return
        ts_cfg = self.selected_asset.tileset_config
        sheet, tw, th = extract_packed_tileset_image(pm.toImage(), ts_cfg)
        res = analyze_prebuilt_region(
            sheet,
            self.selected_asset.id,
            self.selected_col,
            self.selected_row,
            self.selected_w_tiles,
            self.selected_h_tiles,
            tw,
            th,
            existing_variants=self._custom_variants,
            reanalyze_unassigned_only=True,
            allowed_cells=self._group_cells,
        )
        self._prebuilt_result = res
        self._custom_variants = res.variants
        self._last_missing_masks = list(res.missing_masks)
        self._refresh_custom_variants_combo()
        self.lbl_compat_info.setText(
            tr(
                "path_gen.prebuilt_coverage",
                auto=res.auto_count,
                manual=res.manual_count,
                locked=res.locked_count,
                missing=len(res.missing_masks),
            )
        )
        self._regenerate_autotile()

    def _auto_suggest_compatibility(self) -> None:
        if not self._custom_variants:
            self.lbl_compat_info.setText(tr("path_gen.compat_empty"))
            return
        for variant in self._custom_variants:
            asset = self.asset_manager.get_asset(variant.source_asset_id)
            pm = self.asset_manager.get_pixmap(variant.source_asset_id)
            if variant.edges or not asset or not pm or pm.isNull():
                continue
            measured = self.engine.analyzer.analyze_variant(
                pm.toImage(), asset.id, variant.source_col, variant.source_row,
                variant.width_tiles, variant.height_tiles, tileset_config=asset.tileset_config,
                cache_key=str(pm.cacheKey()),
            )
            variant.edges = measured.edges
        matrix = ConnectionRuleEngine.suggest_compatibility_matrix(self._custom_variants)
        links = 0
        for v in self._custom_variants:
            v_rules = matrix.get(v.id, {})
            v.compatible_neighbors = {d: list(ids) for d, ids in v_rules.items()}
            links += sum(len(ids) for ids in v_rules.values())
        self._regenerate_autotile()
        self.lbl_compat_info.setText(tr("path_gen.compat_result", links=links, count=len(self._custom_variants)))

    def _on_custom_variant_highlighted(self, index: int) -> None:
        if index < 0:
            self.sheet_canvas.set_highlighted_variant_rect(None)
            return
        vid = self.cmb_custom_variants.itemData(index)
        for v in self._custom_variants:
            if v.id == vid:
                self.sheet_canvas.set_highlighted_variant_rect(
                    (v.source_col, v.source_row, v.width_tiles, v.height_tiles)
                )
                return
        self.sheet_canvas.set_highlighted_variant_rect(None)

    def _on_variant_list_row_changed(self, row: int) -> None:
        if row < 0:
            self.sheet_canvas.set_highlighted_variant_rect(None)
            return
        item = self.list_variants.item(row)
        if not item:
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(data, int):
            # Missing mask entry — pre-select mask in inspector for quick Assign Area!
            idx = self.cmb_variant_mask.findData(data)
            if idx >= 0:
                self.cmb_variant_mask.setCurrentIndex(idx)
            self.sheet_canvas.set_highlighted_variant_rect(None)
            return
        if isinstance(data, str):
            cidx = self.cmb_custom_variants.findData(data)
            if cidx >= 0:
                self.cmb_custom_variants.setCurrentIndex(cidx)
            for v in self._custom_variants:
                if v.id == data:
                    self.sheet_canvas.set_highlighted_variant_rect(
                        (v.source_col, v.source_row, v.width_tiles, v.height_tiles)
                    )
                    self.spin_variant_prio.setValue(v.priority)
                    self.spin_variant_weight.setValue(v.weight)
                    midx = self.cmb_variant_mask.findData(v.mask)
                    if midx >= 0:
                        self.cmb_variant_mask.setCurrentIndex(midx)
                    ridx = self.cmb_variant_role.findData(v.role)
                    if ridx >= 0:
                        self.cmb_variant_role.setCurrentIndex(ridx)
                    return

    def _refresh_custom_variants_combo(self, preserve_id: Optional[str] = None) -> None:
        self.cmb_custom_variants.blockSignals(True)
        self.cmb_custom_variants.clear()
        for v in self._custom_variants:
            if getattr(v, "locked", False):
                tag = "[LOCK] "
            elif getattr(v, "origin", "manual") != "auto":
                tag = "[MAN] "
            elif getattr(v, "confidence", 1.0) < 0.65:
                tag = "[LOW?] "
            else:
                tag = "[AUTO] "
            self.cmb_custom_variants.addItem(
                f"{tag}{v.name} (P:{v.priority}, W:{v.weight:.1f})", v.id
            )
        if preserve_id:
            idx = self.cmb_custom_variants.findData(preserve_id)
            if idx >= 0:
                self.cmb_custom_variants.setCurrentIndex(idx)
        self.cmb_custom_variants.blockSignals(False)
        self._refresh_variant_list_widget(preserve_id=preserve_id)
        self.sheet_canvas.set_highlighted_variant_rect(None)

    def _refresh_variant_list_widget(self, preserve_id: Optional[str] = None) -> None:
        try:
            colors = get_theme_manager().current_theme.colors
            accent = QColor(colors.get("accent", "#9be36a"))
            bg = QColor(colors.get("workspace_bg", "#18181b"))
        except Exception:
            accent = self.palette().highlight().color()
            bg = self.palette().base().color()

        pm = self.asset_manager.get_pixmap(self.selected_asset.id) if self.selected_asset else None
        tw = self.selected_asset.tileset_config.tile_width if (self.selected_asset and self.selected_asset.tileset_config) else 32
        th = self.selected_asset.tileset_config.tile_height if (self.selected_asset and self.selected_asset.tileset_config) else 32

        self.list_variants.blockSignals(True)
        self.list_variants.clear()

        mode = self._variant_filter_mode
        if mode == "missing":
            for m in self._last_missing_masks:
                icon = _compose_variant_list_icon(m, None, accent, bg)
                it = QListWidgetItem(icon, tr("path_gen.missing_mask_item", mask=m))
                it.setData(Qt.ItemDataRole.UserRole, int(m))
                self.list_variants.addItem(it)
        else:
            for v in self._custom_variants:
                is_locked = getattr(v, "locked", False)
                is_auto = getattr(v, "origin", "manual") == "auto"
                is_low = is_auto and getattr(v, "confidence", 1.0) < 0.65
                if mode == "auto" and not is_auto:
                    continue
                if mode == "manual" and is_auto:
                    continue
                if mode == "locked" and not is_locked:
                    continue
                if mode == "review" and not is_low:
                    continue

                tile_pm = None
                if pm and not pm.isNull():
                    if v.source_rect and len(v.source_rect) == 4:
                        sx, sy, sw, sh = v.source_rect
                        tile_pm = pm.copy(sx, sy, sw, sh)
                    else:
                        tile_pm = pm.copy(v.source_col * tw, v.source_row * th, v.width_tiles * tw, v.height_tiles * th)

                tag = "[LOCK]" if is_locked else ("[LOW?]" if is_low else ("[AUTO]" if is_auto else "[MAN]"))
                icon = _compose_variant_list_icon(v.mask, tile_pm, accent, bg)
                it = QListWidgetItem(icon, f"{tag} {v.name}  (P:{v.priority} W:{v.weight:.1f})")
                it.setData(Qt.ItemDataRole.UserRole, v.id)
                self.list_variants.addItem(it)
                if preserve_id and v.id == preserve_id:
                    self.list_variants.setCurrentItem(it)

        self.list_variants.blockSignals(False)
        self.sec_variants.set_summary(
            tr("path_gen.variants_summary", count=len(self._custom_variants), missing=len(self._last_missing_masks))
        )

    # --------------------------------------------------------------------------
    # GENERATION & SANDBOX UPDATE (UNCHANGED CORE ALGORITHMS)
    # --------------------------------------------------------------------------
    def _receive_selection_analysis(self, request, result):
        if request != self._analysis_request:
            return
        self._analysis_request = None
        if result is None:
            self.lbl_status.setText(tr("path_gen.analysis_failed"))
            return
        key, mode, group_key, cells = request
        self._layout_info, self._material_info, prebuilt = result
        self._analysis_key = key
        if prebuilt is not None:
            self._variant_analysis_key = (key, group_key, cells)
            self._prebuilt_result = prebuilt
            if not getattr(self, "_restore_variants", False):
                self._custom_variants = prebuilt.variants
            self._restore_variants = False
        self._regenerate_autotile()

    def sandbox_play_animation(self) -> None:
        self.sandbox.play_animation()

    def sandbox_pause_animation(self) -> None:
        self.sandbox.pause_animation()

    def sandbox_stop_animation(self) -> None:
        self.sandbox.stop_animation()

    def sandbox_previous_animation_frame(self) -> None:
        self.sandbox.previous_animation_frame(int(self.spin_animation_frames.value()))

    def sandbox_next_animation_frame(self) -> None:
        self.sandbox.next_animation_frame(int(self.spin_animation_frames.value()))

    def _on_sandbox_anim_frame_changed(self, idx: int) -> None:
        if hasattr(self, "anim_timeline"):
            self.anim_timeline.set_active_play_index(idx)
        if hasattr(self, "picker"):
            self.picker._anim_overlay_active_idx = idx
            self.picker.update()

    def _on_timeline_frame_selected(self, idx: int) -> None:
        self.sandbox.set_preview_animation_frame(idx)

    def _on_timeline_frames_edited(self) -> None:
        if self._anim_syncing:
            return
        self._anim_manual_frames = self.anim_timeline.get_frames()
        # Switch to manual only if frames were reordered/added/deleted; preserve durations
        if self.current_autotile is not None:
            anim = self._build_animation_definition(self.current_autotile, use_timeline_frames=True)
            self.current_autotile.animation = anim
            self.current_autotile._frame_atlas_cache.clear()
            self._update_picker_animation_overlay(anim)
            self.sandbox.update()

    def _on_timeline_add_frame(self) -> None:
        if not self.selected_asset:
            return
        ts_cfg = self.selected_asset.tileset_config
        tw = max(8, int(getattr(ts_cfg, "tile_width", 32) or 32))
        th = max(8, int(getattr(ts_cfg, "tile_height", tw) or tw))
        fw = max(1, int(self.selected_w_tiles))
        fh = max(1, int(self.selected_h_tiles))
        new_frame = AnimationFrame(
            asset_id=self.selected_asset.id,
            source_x=self.selected_col * tw,
            source_y=self.selected_row * th,
            source_w=fw * tw,
            source_h=fh * th,
            duration_ms=int(self.spin_uniform_duration.value()),
            autotile_id=str(getattr(self.current_autotile, "id", "")) if self.current_autotile else "",
            frame_w_tiles=fw,
            frame_h_tiles=fh,
        )
        frames = self.anim_timeline.get_frames()
        frames.append(new_frame)
        self._anim_manual_frames = frames
        idx_manual = self.cmb_frame_layout.findData("manual")
        if idx_manual >= 0:
            self._anim_syncing = True
            self.cmb_frame_layout.setCurrentIndex(idx_manual)
            self._anim_syncing = False
        self.anim_timeline.set_frames(frames, select_index=len(frames) - 1)
        self._on_timeline_frames_edited()

    def _on_uniform_duration_changed(self, value: int) -> None:
        if self._anim_syncing:
            return
        frames = self.anim_timeline.get_frames()
        for f in frames:
            f.duration_ms = max(1, int(value))
        if frames:
            self.anim_timeline.set_frames(frames)
        self._on_animation_settings_changed()

    def _on_animation_settings_changed(self, *args) -> None:
        if hasattr(self, "_anim_details_widget"):
            self._anim_details_widget.setVisible(bool(self.chk_animation.isChecked()))
        if self._anim_syncing:
            return
        auto_sz = bool(self.chk_anim_auto_size.isChecked())
        self.spin_anim_frame_w.setEnabled(not auto_sz)
        self.spin_anim_frame_h.setEnabled(not auto_sz)
        if self.current_autotile is not None:
            anim = self._build_animation_definition(self.current_autotile)
            self.current_autotile.animation = anim
            self.current_autotile._frame_atlas_cache.clear()
            self._update_picker_animation_overlay(anim)
            self.sandbox.update()
        else:
            anim = self._build_animation_definition(None)
            self._update_picker_animation_overlay(anim)

    def _apply_suggested_animation_layout(self) -> None:
        sl = self._anim_last_slice
        if sl is None:
            return
        self._anim_syncing = True
        if sl.suggested_layout:
            idx = self.cmb_frame_layout.findData(sl.suggested_layout)
            if idx >= 0:
                self.cmb_frame_layout.setCurrentIndex(idx)
        if sl.suggested_frame_w is not None:
            self.spin_anim_frame_w.setValue(max(1, int(sl.suggested_frame_w)))
        if sl.suggested_frame_h is not None:
            self.spin_anim_frame_h.setValue(max(1, int(sl.suggested_frame_h)))
        if sl.suggested_count is not None:
            self.spin_animation_frames.setValue(max(1, int(sl.suggested_count)))
        self._anim_syncing = False
        self._on_animation_settings_changed()

    def _update_picker_animation_overlay(self, anim: Optional[AnimationDefinition]) -> None:
        if not hasattr(self, "picker"):
            return
        if anim is not None and anim.enabled and anim.frames:
            self.picker._anim_overlay_frames = list(anim.frames)
            self.picker._anim_overlay_layout = anim.layout
        else:
            self.picker._anim_overlay_frames = []
            self.picker._anim_overlay_active_idx = -1
        self.picker.update()

    def _build_animation_definition(
        self,
        autotile: Optional[RPGAutotile] = None,
        *,
        use_timeline_frames: bool = False,
    ) -> AnimationDefinition:
        enabled = bool(self.chk_animation.isChecked())
        layout = str(self.cmb_frame_layout.currentData() or "auto")
        asset_id = getattr(getattr(self, "selected_asset", None), "id", "")
        ts_cfg = getattr(self.selected_asset, "tileset_config", None) if self.selected_asset else None
        tw = max(8, int(getattr(autotile, "tile_size", 0) or getattr(ts_cfg, "tile_width", 32) or 32))
        th = max(8, int(getattr(autotile, "tile_height", 0) or getattr(ts_cfg, "tile_height", tw) or tw))
        pm = self.asset_manager.get_pixmap(asset_id) if asset_id else None
        sheet_w = pm.width() if (pm and not pm.isNull()) else None
        sheet_h = pm.height() if (pm and not pm.isNull()) else None

        existing_durs = [f.duration_ms for f in self.anim_timeline.get_frames()] if hasattr(self, "anim_timeline") else []
        if use_timeline_frames and self._anim_manual_frames:
            frames = [f.clone() for f in self._anim_manual_frames]
            fw = frames[0].frame_w_tiles if frames else 1
            fh = frames[0].frame_h_tiles if frames else 1
            valid = True
        else:
            auto_sz = bool(self.chk_anim_auto_size.isChecked())
            req_fw = None if auto_sz else int(self.spin_anim_frame_w.value())
            req_fh = None if auto_sz else int(self.spin_anim_frame_h.value())
            req_cnt = None if (layout == "auto" and auto_sz) else int(self.spin_animation_frames.value())
            sl = slice_spritesheet_frames(
                asset_id=asset_id,
                start_col=int(getattr(self, "selected_col", 0)),
                start_row=int(getattr(self, "selected_row", 0)),
                sel_w_tiles=max(1, int(getattr(self, "selected_w_tiles", 1))),
                sel_h_tiles=max(1, int(getattr(self, "selected_h_tiles", 1))),
                tile_w=tw,
                tile_h=th,
                layout=layout,
                frame_w_tiles=req_fw,
                frame_h_tiles=req_fh,
                frame_count=req_cnt,
                duration_ms=int(self.spin_uniform_duration.value()),
                autotile_id=str(getattr(autotile, "id", "")) if autotile is not None else "",
                sheet_width_px=sheet_w,
                sheet_height_px=sheet_h,
                existing_durations=existing_durs if len(existing_durs) > 1 else None,
                manual_frames=self._anim_manual_frames if layout == "manual" else None,
            )
            self._anim_last_slice = sl
            frames = sl.frames
            fw = sl.frame_w_tiles
            fh = sl.frame_h_tiles
            valid = sl.valid
            if hasattr(self, "lbl_anim_validation"):
                if not enabled:
                    self.lbl_anim_validation.setText("")
                    self.btn_anim_apply_suggested.setVisible(False)
                elif valid and frames:
                    ok_col = getattr(self, "_semantic_ok_color", "#4ade80")
                    self.lbl_anim_validation.setStyleSheet(f"font-size: 11px; color: {ok_col};")
                    self.lbl_anim_validation.setText(
                        tr(
                            "anim.slice_summary",
                            count=len(frames),
                            fw=fw,
                            fh=fh,
                            px_w=fw * tw,
                            px_h=fh * th,
                            layout=sl.detected_layout,
                        )
                    )
                    self.btn_anim_apply_suggested.setVisible(False)
                    if auto_sz and not self._anim_syncing:
                        self._anim_syncing = True
                        self.spin_anim_frame_w.setValue(fw)
                        self.spin_anim_frame_h.setValue(fh)
                        self.spin_animation_frames.setValue(len(frames))
                        self._anim_syncing = False
                else:
                    warn_col = getattr(self, "_semantic_warn_color", "#fbbf24")
                    self.lbl_anim_validation.setStyleSheet(f"font-size: 11px; color: {warn_col};")
                    self.lbl_anim_validation.setText(tr(sl.error_key, **sl.error_params))
                    self.btn_anim_apply_suggested.setVisible(sl.suggested_layout is not None)
            if hasattr(self, "anim_timeline") and not use_timeline_frames:
                self.anim_timeline.set_frames(frames)

        definition = AnimationDefinition(
            enabled=bool(enabled and valid and bool(frames)),
            frames=frames,
            playback_mode=str(self.cmb_playback_mode.currentData() or "loop"),
            sync_mode=str(self.cmb_sync_mode.currentData() or "global"),
            speed=float(self.spin_animation_speed.value()),
            uniform_duration_ms=int(self.spin_uniform_duration.value()),
            preset_id=str(getattr(autotile, "id", "")) if autotile is not None else "",
            frame_w_tiles=fw,
            frame_h_tiles=fh,
            layout=layout,
            animation_kind="path",
        )
        return definition.normalize()

    def _regenerate_autotile(self) -> None:
        if not self.selected_asset:
            return
        pm = self.asset_manager.get_pixmap(self.selected_asset.id)
        if not pm or pm.isNull():
            return

        ts_cfg = self.selected_asset.tileset_config
        sheet, ts, th = extract_packed_tileset_image(pm.toImage(), ts_cfg)
        mode = self.cmb_mode.currentData() or "auto"
        edge_style = self.cmb_style.currentData() or "organic"
        terrain = self.cmb_terrain.currentData() or "path"
        name = self.edit_name.text().strip() or f"{self.selected_asset.name} ({self.selected_col},{self.selected_row})"

        # Update selected region thumbnail
        tile_rect = QRect(
            self.selected_col * ts,
            self.selected_row * th,
            self.selected_w_tiles * ts,
            self.selected_h_tiles * th,
        )
        if tile_rect.x() + tile_rect.width() <= sheet.width() and tile_rect.y() + tile_rect.height() <= sheet.height():
            cropped_tile = sheet.copy(tile_rect)
            self.lbl_tile_thumb.setPixmap(
                QPixmap.fromImage(cropped_tile).scaled(
                    28, 28, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation
                )
            )
        self.lbl_tile_coords.setText(
            tr(
                "path_gen.selected_region",
                col=self.selected_col,
                row=self.selected_row,
                w=self.selected_w_tiles,
                h=self.selected_h_tiles,
                px=self.selected_w_tiles * ts,
                py=self.selected_h_tiles * th,
            )
        )

        rim_balance = float(self.cmb_rim_balance.currentData() or 0.40)
        path_width = int(self.spin_path_width.value())
        # Material category fields are retained in old presets for migration,
        # but are not an input to new analysis or strategy selection.
        material_type = (
            self._legacy_material
            if self._legacy_mode is not None
            else "auto"
        )
        texture_orientation = str(self.cmb_orientation.currentData() or "auto")
        inspect_adjacent = bool(self.chk_adjacent.isChecked())

        grid = tuple(getattr(ts_cfg, attr, 0) for attr in
                     ("margin_x", "margin_y", "spacing_x", "spacing_y", "start_x", "start_y"))
        region = (self.selected_col, self.selected_row, self.selected_w_tiles, self.selected_h_tiles)
        key = (self.selected_asset.id, pm.cacheKey(), grid, region, ts, th, inspect_adjacent)
        request = (key, mode, self._selected_group_key, self._group_cells)
        if self._analysis_request != request:
            self._analysis_request = None
        needs_variants = mode == "prebuilt_analysis" or (
            mode == "auto" and self._analysis_key == key and (self._layout_info.is_prebuilt or self._group_cells))
        variant_key = (key, self._selected_group_key, self._group_cells)
        uncached = self._analysis_key != key or needs_variants and self._variant_analysis_key != variant_key
        if region[2] * region[3] > 64 and uncached:
            if self._analysis_request == request:
                return
            self._analysis_request = request
            self.current_autotile = None
            self.btn_accept.setEnabled(False)
            self.btn_save_only.setEnabled(False)
            self.lbl_status.setText(tr("path_gen.analyzing_sheet"))
            cells = self._group_cells
            variants = [v.clone() for v in self._custom_variants]
            preserve = getattr(self, "_restore_variants", False)

            def analyze():
                try:
                    layout = detect_prebuilt_layout_organization(sheet, *region, ts, th)
                    props = analyze_material_properties(sheet, *region, ts, th, inspect_adjacent=inspect_adjacent)
                    prebuilt = None
                    if mode == "prebuilt_analysis" or mode == "auto" and (layout.is_prebuilt or cells):
                        prebuilt = analyze_prebuilt_region(
                            sheet, key[0], *region, ts, th, existing_variants=variants,
                            allowed_cells=cells,
                            reanalyze_unassigned_only=preserve,
                            cancel_check=lambda: request != self._analysis_request,
                        )
                    result = (layout, props, prebuilt)
                except Exception:
                    logger.exception("Selection analysis failed")
                    result = None
                if request == self._analysis_request:
                    self.selection_analyzed.emit(request, result)

            QThreadPool.globalInstance().start(analyze)
            return
        if self._analysis_key != key:
            self._layout_info = detect_prebuilt_layout_organization(sheet, *region, ts, th)
            self._material_info = analyze_material_properties(sheet, *region, ts, th, inspect_adjacent=inspect_adjacent)
            self._analysis_key = key
        layout_info = self._layout_info
        mat_info = self._material_info
        if layout_info.layout_kind == "mixed_groups" and mode in ("auto", "single_tile") and not self._group_cells and not self._legacy_mode:
            self.lbl_status.setText(tr("path_gen.select_coherent_group"))
            self.lbl_analysis_summary.clear()
            self.lbl_diag_details.clear()
            self.lbl_compat_info.clear()
            self.current_autotile = None
            self.sandbox.set_active_rpg_autotile(None)
            self.btn_accept.setEnabled(False)
            self.btn_save_only.setEnabled(False)
            return
        layout_label = self._format_layout_kind(layout_info.layout_kind, self.selected_w_tiles, self.selected_h_tiles)

        auto_native_vx = mode == "auto" and layout_info.layout_kind == "rpg_vx_2x3"
        use_prebuilt = (mode == "prebuilt_analysis") or (
            mode == "auto" and not auto_native_vx and (
                layout_info.is_prebuilt or self._group_cells is not None or
                getattr(self, "_loaded_region", None) == (self.selected_asset.id, *region)
                and any(v.origin == "auto" for v in self._custom_variants)
            )
        )

        # Contextually adapt strategy-specific controls (hide/disable inapplicable controls)
        synth = mode in ("auto", "single_tile")
        single = self.selected_w_tiles == self.selected_h_tiles == 1
        for widget in self._row_style:
            widget.setVisible(synth and single and not mat_info.has_linear_connections)
        for widget in self._row_orientation:
            widget.setVisible(synth and not single and not use_prebuilt and not mat_info.has_linear_connections
                              and (ts != th or (self.selected_w_tiles, self.selected_h_tiles) not in ((2, 2), (3, 3))))
        for widget in self._row_surface:
            widget.setVisible(synth and not use_prebuilt and ts == th and (self.selected_w_tiles, self.selected_h_tiles) in ((2, 2), (3, 3)))
        for widget in self._row_terrain:
            widget.setVisible(False)
        self.chk_adjacent.setVisible(synth and not use_prebuilt and ts == th and region[2:] == (3, 3)
                                     or bool(self._legacy_mode and self._legacy_mode[1] in ("auto", "custom_region")))

        effective_synth_mode = {"auto": "automatic", "single_tile": "texture_synthesis",
                                "prebuilt_analysis": "prebuilt_tiles", "rpg_vx_2x3": "block_2x3_vx"}.get(mode, mode)
        if self._legacy_mode and self._legacy_mode[0] == mode:
            effective_synth_mode = self._legacy_mode[1]
        prebuilt = None
        if use_prebuilt:
            if variant_key != self._variant_analysis_key:
                prebuilt = analyze_prebuilt_region(
                    sheet,
                    self.selected_asset.id,
                    self.selected_col,
                    self.selected_row,
                    self.selected_w_tiles,
                    self.selected_h_tiles,
                    ts,
                    th,
                    existing_variants=self._custom_variants,
                    reanalyze_unassigned_only=getattr(self, "_restore_variants", False),
                    allowed_cells=self._group_cells,
                )
                if not getattr(self, "_restore_variants", False):
                    self._custom_variants = prebuilt.variants
                self._restore_variants = False
                self._variant_analysis_key = variant_key
                self._prebuilt_result = prebuilt
            prebuilt = self._prebuilt_result
            masks = {variant.mask for variant in self._custom_variants}
            self._last_missing_masks = [mask for mask in CANONICAL_47_MASKS if mask not in masks]
            self._refresh_custom_variants_combo()
            self.lbl_compat_info.setText(
                tr(
                    "path_gen.prebuilt_coverage",
                    auto=sum(v.origin == "auto" for v in self._custom_variants),
                    manual=sum(v.origin != "auto" for v in self._custom_variants),
                    locked=sum(v.locked for v in self._custom_variants),
                    missing=len(self._last_missing_masks),
                )
            )
            self.lbl_diag_details.setText(
                tr(
                    "path_gen.diag_prebuilt",
                    auto=sum(v.origin == "auto" for v in self._custom_variants),
                    missing=len(self._last_missing_masks),
                    low=prebuilt.low_confidence_count,
                    rejected=prebuilt.rejected_count,
                    ms=int(round(prebuilt.elapsed_ms)),
                )
            )
        else:
            self._variant_analysis_key = None
            self.lbl_compat_info.clear()
            kept = [v for v in self._custom_variants if v.locked or v.origin != "auto" or getattr(self, "_restore_variants", False)]
            self._restore_variants = False
            self._last_missing_masks = []
            if len(kept) != len(self._custom_variants):
                self._custom_variants = kept
                self._refresh_custom_variants_combo()
            else:
                self._refresh_variant_list_widget()
        scale = layout_info.scale if use_prebuilt else 1
        fallback = None
        if use_prebuilt:
            effective_synth_mode, fallback = choose_original_source(
                sheet, effective_synth_mode, self._custom_variants, self._last_missing_masks)
        if self._group_cells and not fallback and not layout_info.is_prebuilt and effective_synth_mode in ("automatic", "texture_synthesis"):
            cx, cy = max(sorted(self._group_cells), key=lambda pt: extract_tile_feature(sheet, *pt, ts, th).alpha_ratio)
            fallback = (cx * ts, cy * th, ts, th)
        synthesis_key = (
            key,
            self._selected_group_key,
            self._group_cells,
            effective_synth_mode,
            fallback,
            edge_style,
            rim_balance,
            texture_orientation,
        )
        if synthesis_key != self._synthesis_key:
            self._synthesis = synthesize_from_tileset_context(
                sheet.copy(*fallback) if fallback else sheet,
                0 if fallback else region[0], 0 if fallback else region[1], ts * scale if fallback else ts,
                mode=effective_synth_mode, edge_style=edge_style, w_tiles=1 if fallback else region[2],
                h_tiles=1 if fallback else region[3], rim_balance=rim_balance, tile_height=th * scale if fallback else th,
                material_type=material_type if self._legacy_mode is not None else "auto",
                texture_orientation=texture_orientation, inspect_adjacent=inspect_adjacent,
                properties=None if fallback else mat_info,
            )
            self._synthesis_key = synthesis_key
        src_img, fmt, desc = self._synthesis
        self.lbl_status.setText(tr("path_gen.status_fmt", desc=desc))
        available_count = (
            len(self._custom_variants)
            if use_prebuilt else int(getattr(layout_info, "distinct_signatures", 0))
        )
        missing_count = (
            str(len(self._last_missing_masks))
            if use_prebuilt else tr("path_gen.analysis_not_applicable")
        )
        orientation_label = (
            tr("path_gen.ori_vertical")
            if mat_info.dominant_orientation == "vertical"
            else tr("path_gen.ori_horizontal")
            if mat_info.dominant_orientation == "horizontal"
            else tr("path_gen.analysis_not_detected")
        )
        if use_prebuilt:
            if effective_synth_mode == "prebuilt_tiles":
                source_label = tr("path_gen.analysis_original")
            elif effective_synth_mode == "automatic" and fallback:
                source_label = tr("path_gen.analysis_original_hybrid")
            else:
                source_label = tr("path_gen.analysis_synthesis")
        else:
            source_label = (
                tr("path_gen.analysis_rpg")
                if mode in ("rpg_vx_2x3", "block_3x4_xp") or auto_native_vx
                else tr("path_gen.analysis_synthesis")
            )
        if layout_info.layout_kind == "rpg_vx_2x3" and not use_prebuilt:
            self.lbl_analysis_summary.setText(
                tr(
                    "path_gen.analysis_summary_native",
                    layout=layout_label,
                    available=available_count,
                    source=source_label,
                )
            )
        else:
            self.lbl_analysis_summary.setText(
                tr(
                    "path_gen.analysis_summary",
                    layout=layout_label,
                    available=available_count,
                    missing=missing_count,
                    orientation=orientation_label,
                    source=source_label,
                )
            )
        if use_prebuilt and effective_synth_mode == "automatic":
            self.lbl_diag_details.setText(self.lbl_diag_details.text() + "\n" + tr("path_gen.hybrid_details", count=len(self._last_missing_masks)))
        if not use_prebuilt:
            self.lbl_diag_details.setText(
                tr(
                    "path_gen.diag_synth",
                    fmt=fmt.value,
                    w=ts,
                    h=th,
                )
            )

        px, py = mat_info.pattern_period
        if px or py:
            self.lbl_diag_details.setText(self.lbl_diag_details.text() + "\n" + tr(
                "path_gen.repeat_details", x=px, y=py, phase_x=mat_info.pattern_phase[0], phase_y=mat_info.pattern_phase[1]))
        autotile = RPGAutotile(
            name=name,
            terrain_type=terrain if self._legacy_mode is not None else "path",
            autotile_format=fmt,
            tile_size=ts * scale,
            tile_height=th * scale,
            source_asset_id=self.selected_asset.id,
            source_rect=(
                self.selected_col * ts,
                self.selected_row * th,
                self.selected_w_tiles * ts,
                self.selected_h_tiles * th,
            ),
            source_col=self.selected_col,
            source_row=self.selected_row,
            source_w_tiles=self.selected_w_tiles,
            source_h_tiles=self.selected_h_tiles,
            generation_mode="automatic" if mode == "auto" and effective_synth_mode == "prebuilt_tiles" else effective_synth_mode,
            originals_only=effective_synth_mode == "prebuilt_tiles",
            edge_style=edge_style,
            material_type=material_type,
            texture_orientation=texture_orientation,
            inspect_adjacent=inspect_adjacent,
            composition_width=self.selected_w_tiles if mode == "composition_wxh" else 1,
            composition_height=self.selected_h_tiles if mode == "composition_wxh" else 1,
            path_width=path_width,
            rim_balance=rim_balance,
        )
        animation = self._build_animation_definition(autotile)
        autotile.animation = animation
        autotile.synthesis_rect = fallback
        if self._editing_autotile_id:
            previous = self.engine.get_rpg_autotile(self._editing_autotile_id)
            if previous:
                autotile.seed = previous.seed
                autotile.center_variants = list(previous.center_variants)
                for attr in ("folder", "is_favorite", "created_at", "last_used_at", "sort_order"):
                    setattr(autotile, attr, getattr(previous, attr))
        autotile.custom_variants = list(self._custom_variants)
        autotile.set_source_qimage(src_img)
        # Check both original variants and the actual atlas fallback used by the solver.
        variant_sources = tuple((v.mask, v.source_asset_id, v.source_rect) for v in self._custom_variants)
        validation_key = (synthesis_key, variant_sources)
        if validation_key != self._validation_key:
            tiles = []
            assigned = set()
            for variant in self._custom_variants:
                if variant.mask < 0 or not variant.allow_connections or not variant.source_rect:
                    continue
                x, y, width, height = variant.source_rect
                if variant.source_asset_id == self.selected_asset.id and width and height:
                    pixels = sheet.copy(x, y, width, height)
                    tiles.append((variant.mask, extract_tile_feature(pixels, 0, 0, width, height)))
                    assigned.add(variant.mask)
            if not autotile.originals_only:
                atlas = autotile.atlas_pixmap.toImage()
                for mask in CANONICAL_47_MASKS:
                    if mask not in assigned:
                        x, y, width, height = autotile.get_tile_slice_for_mask(mask)
                        tiles.append((mask, extract_tile_feature(atlas, x // width, y // height, width, height)))
            self._unmatched_edges = count_unmatched_connections(tiles)
            self._validation_key = validation_key
        if self._unmatched_edges:
            self.lbl_diag_details.setText(self.lbl_diag_details.text() + "\n" + tr(
                "path_gen.unmatched_edges", count=self._unmatched_edges))
        self.current_autotile = autotile

        self.sandbox.set_active_rpg_autotile(autotile)
        if not self.sandbox.active_cells:
            self._load_sample_curve()
        self.sandbox.update()
        self.btn_accept.setEnabled(True)
        self.btn_save_only.setEnabled(True)

    # --------------------------------------------------------------------------
    # SANDBOX PRESETS
    # --------------------------------------------------------------------------
    def _load_sample_curve(self) -> None:
        self.sandbox.active_cells.clear()
        for c in range(1, 5):
            self.sandbox.active_cells.add((c, 2))
        for r in range(2, 6):
            self.sandbox.active_cells.add((4, r))
        for c in range(4, 9):
            self.sandbox.active_cells.add((c, 5))
        self.sandbox.update()

    def _load_sample_cross(self) -> None:
        self.sandbox.active_cells.clear()
        for c in range(2, 9):
            self.sandbox.active_cells.add((c, 3))
        for r in range(1, 7):
            self.sandbox.active_cells.add((5, r))
        self.sandbox.active_cells.add((3, 2))
        self.sandbox.active_cells.add((7, 4))
        self.sandbox.update()

    def _load_sample_loop(self) -> None:
        self.sandbox.active_cells.clear()
        for c in range(2, 9):
            self.sandbox.active_cells.add((c, 2))
            self.sandbox.active_cells.add((c, 5))
        for r in range(2, 6):
            self.sandbox.active_cells.add((2, r))
            self.sandbox.active_cells.add((8, r))
        self.sandbox.update()

    def _load_sample_area(self) -> None:
        self.sandbox.active_cells.clear()
        for r in range(2, 6):
            for c in range(3, 8):
                self.sandbox.active_cells.add((c, r))
        self.sandbox.active_cells.discard((5, 3))
        self.sandbox.update()

    def _load_sample_lines(self) -> None:
        self.sandbox.active_cells.clear()
        for c in range(1, 7):
            self.sandbox.active_cells.add((c, 2))
        for r in range(1, 7):
            self.sandbox.active_cells.add((8, r))
        self.sandbox.active_cells.add((2, 5))
        self.sandbox.update()

    def _load_sample_hole(self) -> None:
        self.sandbox.active_cells.clear()
        for r in range(1, 6):
            for c in range(3, 8):
                self.sandbox.active_cells.add((c, r))
        self.sandbox.active_cells.discard((5, 3))
        self.sandbox.update()

    def _clear_sandbox(self) -> None:
        self.sandbox.active_cells.clear()
        self.sandbox.update()

    # --------------------------------------------------------------------------
    # COMPACT PRESET LOADER (NO DUPLICATED LIBRARY)
    # --------------------------------------------------------------------------
    def _populate_saved_autotiles(self) -> None:
        self.cmb_saved.blockSignals(True)
        self.cmb_saved.clear()
        self.cmb_saved.addItem(tr("path_gen.load_preset_placeholder"), None)
        rpg_map = getattr(self.engine, "rpg_autotiles", {})
        count = 0
        for at_id, at in rpg_map.items():
            if at.archived:
                continue
            preview = at.get_preview_pixmap(16)
            self.cmb_saved.addItem(QIcon(preview), f"{at.name}", at_id)
            count += 1
        self.cmb_saved.setVisible(count > 0)
        self.cmb_saved.blockSignals(False)

    def _on_saved_autotile_selected(self, index: int) -> None:
        if index <= 0:
            return
        at_id = self.cmb_saved.itemData(index)
        if at_id:
            self._load_autotile_for_editing(at_id)

    # --------------------------------------------------------------------------
    # SAVE PATH / SAVE & PAINT
    # --------------------------------------------------------------------------
    def _commit_current_path(self, activate_paint: bool) -> bool:
        if not self.current_autotile:
            QMessageBox.warning(self, tr("dialog.error"), tr("path_gen.err_select_tile"))
            return False

        # Ensure latest name is applied before saving
        entered_name = self.edit_name.text().strip()
        if entered_name:
            self.current_autotile.name = entered_name

        if not self.current_autotile.has_valid_atlas(self.asset_manager):
            if not self.current_autotile.rebuild_atlas(self.asset_manager) or not self.current_autotile.has_valid_atlas(self.asset_manager):
                QMessageBox.warning(
                    self,
                    tr("path_gen.err_atlas_title"),
                    tr("path_gen.err_atlas_body"),
                )
                return False

        if self._editing_autotile_id and self._editing_autotile_id in self.engine.rpg_autotiles:
            self.current_autotile = self.engine.update_rpg_autotile_definition(
                self._editing_autotile_id, self.current_autotile, self.asset_manager
            )
        else:
            self.engine.register_rpg_autotile(self.current_autotile, self.asset_manager)
            if self.asset_manager and hasattr(self.asset_manager, "register_rpg_autotile"):
                self.asset_manager.register_rpg_autotile(self.current_autotile)

        if activate_paint:
            self.engine.active_rpg_autotile_id = self.current_autotile.id

        self.activate_paint_on_accept = activate_paint
        self.autotile_created.emit(self.current_autotile)
        self.path_rulesets_changed.emit()

        parent_w = self.parent()
        while parent_w:
            if hasattr(parent_w, "paths_panel") and parent_w.paths_panel is not None:
                parent_w.paths_panel.refresh()
                if activate_paint:
                    parent_w.paths_panel.set_active_path(self.current_autotile.id)
            if hasattr(parent_w, "tileset_palette"):
                parent_w.tileset_palette.refresh_autotiles()
                if activate_paint:
                    parent_w.tileset_palette._select_autotile(self.current_autotile)
            if activate_paint and hasattr(parent_w, "tool_panel"):
                parent_w.tool_panel.select_tool_by_key("brush")
            if hasattr(parent_w, "tileset_palette") or hasattr(parent_w, "tool_panel"):
                break
            parent_w = parent_w.parent()

        self.accept()
        return True

    def _save_path_only(self) -> None:
        self._commit_current_path(activate_paint=False)

    def _accept_and_paint(self) -> None:
        self._commit_current_path(activate_paint=True)
