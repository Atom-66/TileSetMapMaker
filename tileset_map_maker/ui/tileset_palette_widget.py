# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
import math
import json
import logging
import threading
from typing import Optional, Tuple, List, Set, Dict, Any
from PyQt6.QtCore import (
    Qt, QRect, QRectF, QPointF, QLineF, pyqtSignal, QSize, QSettings, QByteArray, QTimer,
    QMimeData, QItemSelectionModel, QThread, QEvent,
)
from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QSlider,
    QToolButton,
    QFileDialog,
    QInputDialog,
    QMessageBox,
    QMenu,
    QSplitter,
    QScrollArea,
    QTreeWidget,
    QTreeWidgetItem,
    QListWidget,
    QListWidgetItem,
    QComboBox,
    QAbstractItemView,
    QDialog,
    QFormLayout,
    QSpinBox,
    QLineEdit,
    QDialogButtonBox,
    QPushButton,
    QApplication,
    QProgressDialog,
    QSizePolicy,
)
from PyQt6.QtGui import (
    QAction,
    QBrush,
    QPainter,
    QColor,
    QPen,
    QRegion,
    QWheelEvent,
    QMouseEvent,
    QKeyEvent,
    QPaintEvent,
    QIcon,
    QDragEnterEvent,
    QDropEvent,
    QPixmap,
    QShowEvent,
    QDrag,
    QTransform,
)

from ..models.asset import Asset, AssetType, TilesetConfig, SelectedSubTile
from ..models.category import CategoryNode
from ..core.asset_manager import AssetManager, INVALID_IMAGE_ERROR_PREFIX
from ..core.config_manager import ConfigManager
from ..core.manual_order import manual_order_key, move_items_before_after
from ..core.rpg_autotile import RPGAutotile, SelectedAutotile
from ..core.tileset_exporter import (
    TilesetExportResult,
    default_zip_filename,
    export_tileset_to_zip,
)
from .styles import get_canvas_theme_colors
from .drag_drop_helpers import (
    DropHighlightTreeWidget,
    build_drag_pixmap,
    create_item_drag,
    folder_ancestors,
    folder_is_same_or_descendant,
    folder_parent,
    normalize_folder_path,
    resolve_between_drop,
)
from .grid_folder_view import (
    FolderGridList,
    GridBreadcrumb,
    GRID_KIND_FOLDER,
    configure_grid_metrics,
    create_folder_tile,
    create_up_tile,
    direct_child_folders,
    folder_count_for,
    grid_item_kind,
    grid_item_value,
    mark_item_tile,
)
from .tileset_slicer_dialog import TilesetSlicerDialog
from .dialogs.tileset_import_dialog import TilesetImportDialog
from .widgets.switch_toggle import SwitchToggle
from .widgets.responsive_flow_layout import ResponsiveFlowLayout
from .icons import IconFactory
from ..core.localization import tr, get_localization

logger = logging.getLogger("TilesetPalette")


def format_import_error(file_path: str, error: str) -> str:
    """Returns a localized, user-readable import error for dialogs/status bars."""
    name = os.path.basename(file_path)
    detail = (error or "").strip()
    if detail.startswith(INVALID_IMAGE_ERROR_PREFIX):
        detail = detail[len(INVALID_IMAGE_ERROR_PREFIX):].lstrip(": ").strip()
        return tr("palette.import_invalid_image", name=name, error=detail)
    return tr("palette.import_error_detail", name=name, error=detail)


class ElidedLabel(QLabel):
    """
    Compact QLabel that gracefully accommodates tight dock panels
    without forcing excessive layout expansion via minimumSizeHint.
    """
    def __init__(self, text: str = "", parent: Optional[QWidget] = None):
        super().__init__(text, parent)
        self._full_text = text
        if text:
            self.setToolTip(text)

    def setText(self, text: str) -> None:
        self._full_text = text
        self.setToolTip(text)
        super().setText(text)

    def text(self) -> str:
        return self._full_text

    def minimumSizeHint(self) -> QSize:
        return QSize(40, super().minimumSizeHint().height())


class TilesetCanvas(QWidget):
    """
    Tiled-style 2D interactive canvas for viewing an entire tileset PNG sheet
    with a uniform regular grid overlay and selecting single tiles or multi-tile rectangular blocks.
    """
    selection_changed = pyqtSignal(object)  # SelectedSubTile
    zoom_changed = pyqtSignal(float)
    create_stamp_from_selection_requested = pyqtSignal(object)  # StampPreset
    create_animated_tile_requested = pyqtSignal(str, int, int, int, int)  # asset_id, col, row, w, h
    export_selected_tiles_requested = pyqtSignal()
    edit_source_tiles_requested = pyqtSignal(str, object)       # (asset_id, QRect | None)

    def __init__(self, asset_manager: AssetManager, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.asset_manager = asset_manager
        self.current_asset: Optional[Asset] = None

        self.zoom: float = 1.5
        self.pan_offset = QPointF(10.0, 10.0)
        self.is_panning = False
        self.space_pressed = False
        self.last_mouse_pos = QPointF()

        self.show_grid = True
        self.hover_cell: Optional[Tuple[int, int]] = None

        # Selection state: rectangular bounding block (start_c, start_r) to (end_c, end_r)
        self.is_selecting = False
        self.has_selection = True
        self.sel_start_col = 0
        self.sel_start_row = 0
        self.sel_end_col = 0
        self.sel_end_row = 0

        # View state cache per tileset asset ID: {asset_id: {"zoom": float, "pan_offset": QPointF, ...}}
        self.tileset_view_states: Dict[str, Dict[str, Any]] = {}
        self._user_adjusted_view: Dict[str, bool] = {}
        self._pending_initial_fit: bool = False
        self._has_init_shown = False

        # Lightweight rendering caches (zero full-sheet scaled copies!)
        self._checker_cache_key: Optional[Tuple[int, str, str]] = None
        self._checker_brush: Optional[QBrush] = None
        self._grid_cache_key: Optional[Tuple[str, int, int, int, int, int, int, int, int]] = None
        self._grid_cache: Optional[Dict[str, Any]] = None

        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def build_stamp_from_selection(self) -> Optional[Any]:
        """Builds a StampPreset directly from the selected tileset block (any WxH dimensions)."""
        if not self.current_asset or not self.has_selection:
            return None
        from ..models.layer import ItemType, MapItem
        from ..models.stamp import StampLayerData, StampPreset

        c0 = min(self.sel_start_col, self.sel_end_col)
        c1 = max(self.sel_start_col, self.sel_end_col)
        r0 = min(self.sel_start_row, self.sel_end_row)
        r1 = max(self.sel_start_row, self.sel_end_row)
        w = max(1, c1 - c0 + 1)
        h = max(1, r1 - r0 + 1)
        cfg = getattr(self.current_asset, "tileset_config", None)
        tile_w = getattr(cfg, "tile_width", 32) if cfg else 32
        tile_h = getattr(cfg, "tile_height", 32) if cfg else 32
        margin = getattr(cfg, "margin", 0) if cfg else 0
        spacing = getattr(cfg, "spacing", 0) if cfg else 0

        items = {}
        for rr in range(h):
            for rc in range(w):
                sx = margin + (c0 + rc) * (tile_w + spacing)
                sy = margin + (r0 + rr) * (tile_h + spacing)
                items[(rc, rr)] = MapItem(
                    asset_id=self.current_asset.id,
                    col=rc,
                    row=rr,
                    item_type=ItemType.TILE,
                    source_x=sx,
                    source_y=sy,
                    source_w=tile_w,
                    source_h=tile_h,
                    dest_w=tile_w,
                    dest_h=tile_h,
                )

        preset = StampPreset(
            name=f"{self.current_asset.name} ({w}×{h})",
            width=w,
            height=h,
            tile_size=tile_w,
            layers=[StampLayerData(name="Layer 1", layer_type="tile", items=items)],
        )
        preset.update_asset_refs(self.asset_manager)
        return preset

    def contextMenuEvent(self, event) -> None:
        if not self.current_asset:
            return
        menu = QMenu(self)
        act_edit_sel = None
        act_stamp = None
        act_anim_tile = None
        act_export_sel = None
        if self.has_selection:
            act_edit_sel = menu.addAction(
                IconFactory.get_icon("pixel-editor", 16), tr("pixel_editor.context.edit_selected_tiles")
            )
            act_anim_tile = menu.addAction(
                IconFactory.get_icon("play", 16), tr("anim.action.create_animated_tile")
            )
            act_stamp = menu.addAction(tr("stamp.action.create_from_tileset"))
            act_export_sel = menu.addAction(
                IconFactory.get_icon("export", 16), tr("selection.export_tiles")
            )
            menu.addSeparator()
        act_edit_all = menu.addAction(
            IconFactory.get_icon("pixel-editor", 16), tr("pixel_editor.context.edit_entire_tileset")
        )
        chosen = menu.exec(event.globalPos())
        if chosen is not None and chosen is act_export_sel:
            self.export_selected_tiles_requested.emit()
        elif chosen is not None and chosen is act_anim_tile:
            c0 = min(self.sel_start_col, self.sel_end_col)
            c1 = max(self.sel_start_col, self.sel_end_col)
            r0 = min(self.sel_start_row, self.sel_end_row)
            r1 = max(self.sel_start_row, self.sel_end_row)
            self.create_animated_tile_requested.emit(
                self.current_asset.id, c0, r0, c1 - c0 + 1, r1 - r0 + 1
            )
        elif chosen is not None and chosen is act_stamp:
            preset = self.build_stamp_from_selection()
            if preset is not None:
                self.create_stamp_from_selection_requested.emit(preset)
        elif chosen is not None and chosen is act_edit_sel:
            cfg = self.current_asset.tileset_config or TilesetConfig(tile_width=32, tile_height=32)
            c0 = min(self.sel_start_col, self.sel_end_col)
            c1 = max(self.sel_start_col, self.sel_end_col)
            r0 = min(self.sel_start_row, self.sel_end_row)
            r1 = max(self.sel_start_row, self.sel_end_row)
            x0, y0, tw, th = cfg.get_tile_rect(c0, r0)
            x1, y1, tw2, th2 = cfg.get_tile_rect(c1, r1)
            rect_px = QRect(x0, y0, (x1 + tw2) - x0, (y1 + th2) - y0)
            self.edit_source_tiles_requested.emit(self.current_asset.id, rect_px)
        elif chosen is act_edit_all:
            self.edit_source_tiles_requested.emit(self.current_asset.id, None)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not self._has_init_shown:
            self._has_init_shown = True
        if self.current_asset and (
            self._pending_initial_fit
            or self.current_asset.id not in self.tileset_view_states
            or not self._user_adjusted_view.get(self.current_asset.id, False)
        ):
            if self.width() > 20 and self.height() > 20:
                self.fit_to_view()

    def event(self, ev: QEvent) -> bool:
        if ev.type() in (
            getattr(QEvent.Type, "DevicePixelRatioChange", None),
            getattr(QEvent.Type, "ScreenChangeInternal", None),
        ):
            # Repaint crisply when moved to a monitor with a different DPI
            # without reloading the tileset asset or resetting zoom/pan.
            self.update()
        return super().event(ev)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if not self.current_asset or self.width() <= 20 or self.height() <= 20:
            return
        aid = self.current_asset.id
        if self._pending_initial_fit or not self._user_adjusted_view.get(aid, False):
            self.fit_to_view()
        else:
            w_scaled = self.current_asset.width * self.zoom
            h_scaled = self.current_asset.height * self.zoom
            if self.pan_offset.x() > self.width() - 16:
                self.pan_offset.setX(max(8.0, (self.width() - w_scaled) / 2.0))
            if self.pan_offset.y() > self.height() - 16:
                self.pan_offset.setY(max(8.0, (self.height() - h_scaled) / 2.0))
            self.update()

    def save_current_view_state(self) -> None:
        """Saves current zoom, pan offset and selection bounds for the active asset."""
        if self.current_asset and self.current_asset.id:
            self.tileset_view_states[self.current_asset.id] = {
                "zoom": self.zoom,
                "pan_offset": QPointF(self.pan_offset.x(), self.pan_offset.y()),
                "sel_start_col": self.sel_start_col,
                "sel_start_row": self.sel_start_row,
                "sel_end_col": self.sel_end_col,
                "sel_end_row": self.sel_end_row,
            }

    def restore_or_init_view_state(self, asset_id: str) -> None:
        """Restores previously saved zoom and pan for this tileset, or computes initial fit."""
        if asset_id in self.tileset_view_states:
            st = self.tileset_view_states[asset_id]
            self.zoom = st["zoom"]
            self.pan_offset = QPointF(st["pan_offset"].x(), st["pan_offset"].y())
            self.sel_start_col = st.get("sel_start_col", 0)
            self.sel_start_row = st.get("sel_start_row", 0)
            self.sel_end_col = st.get("sel_end_col", 0)
            self.sel_end_row = st.get("sel_end_row", 0)
            self._pending_initial_fit = False
            self.zoom_changed.emit(self.zoom)
        else:
            self.sel_start_col = 0
            self.sel_start_row = 0
            self.sel_end_col = 0
            self.sel_end_row = 0
            self._user_adjusted_view[asset_id] = False
            if self.isVisible() and self.width() > 40 and self.height() > 40:
                self.fit_to_view()
            else:
                self._pending_initial_fit = True
                self.zoom = 1.0
                self.pan_offset = QPointF(8.0, 8.0)
                self.zoom_changed.emit(self.zoom)

    def set_asset(self, asset: Optional[Asset]) -> None:
        if not asset:
            if self.current_asset:
                self.save_current_view_state()
            self.current_asset = None
            self.update()
            return

        if self.current_asset and self.current_asset.id == asset.id:
            # Same asset already active, keep zoom/pan/selection completely intact!
            self.current_asset = asset
            self.update()
            return

        # Switching to a different asset: save previous asset view state
        if self.current_asset:
            self.save_current_view_state()

        self.current_asset = asset
        self.restore_or_init_view_state(asset.id)
        self._emit_selection()
        self.update()

    def set_zoom(self, zoom: float) -> None:
        old_zoom = self.zoom
        new_zoom = max(0.05, min(zoom, 16.0))
        if self.current_asset and self.width() > 0 and self.height() > 0 and old_zoom > 0:
            center = QPointF(self.width() / 2.0, self.height() / 2.0)
            world_before = self.screen_to_world(center)
            self.zoom = new_zoom
            world_after = self.screen_to_world(center)
            self.pan_offset += (world_after - world_before) * self.zoom
            self._user_adjusted_view[self.current_asset.id] = True
            self._pending_initial_fit = False
        else:
            self.zoom = new_zoom
        self.save_current_view_state()
        self.zoom_changed.emit(self.zoom)
        self.update()

    def fit_to_view(self) -> None:
        if not self.current_asset or self.width() <= 0 or self.height() <= 0:
            self._pending_initial_fit = True
            return
        w = self.current_asset.width
        h = self.current_asset.height
        if w <= 0 or h <= 0:
            return

        margin = 8
        avail_w = max(16, self.width() - margin * 2)
        avail_h = max(16, self.height() - margin * 2)
        scale_x = avail_w / w
        scale_y = avail_h / h
        self.zoom = max(0.05, min(min(scale_x, scale_y), 4.0))

        cx = (self.width() - w * self.zoom) / 2.0
        cy = (self.height() - h * self.zoom) / 2.0
        self.pan_offset = QPointF(cx, cy)
        self._pending_initial_fit = False
        self._user_adjusted_view[self.current_asset.id] = False
        self.save_current_view_state()
        self.zoom_changed.emit(self.zoom)
        self.update()

    def screen_to_world(self, screen_pos: QPointF) -> QPointF:
        return (screen_pos - self.pan_offset) / self.zoom

    def _get_tileset_config_and_grid(self) -> Tuple[TilesetConfig, Dict[str, Any]]:
        asset = self.current_asset
        cfg = (asset.tileset_config if asset else None) or TilesetConfig(tile_width=32, tile_height=32)
        if not asset:
            return cfg, {"cols": 0, "rows": 0, "total_cells": 0, "has_incomplete_edges": False, "remainder_x": 0, "remainder_y": 0}
        key = (
            asset.id,
            asset.width,
            asset.height,
            cfg.tile_width,
            cfg.tile_height,
            cfg.margin_x,
            cfg.margin_y,
            cfg.spacing_x,
            cfg.spacing_y,
        )
        if key != self._grid_cache_key or self._grid_cache is None:
            self._grid_cache_key = key
            self._grid_cache = cfg.compute_grid(asset.width, asset.height)
        return cfg, self._grid_cache

    def _get_checker_brush(self, check_size: int, c1_hex: str, c2_hex: str) -> QBrush:
        key = (check_size, c1_hex, c2_hex)
        if self._checker_cache_key == key and self._checker_brush is not None:
            return self._checker_brush
        pm = QPixmap(check_size * 2, check_size * 2)
        c1 = QColor(c1_hex)
        c2 = QColor(c2_hex)
        pm.fill(c1)
        p = QPainter(pm)
        p.fillRect(check_size, 0, check_size, check_size, c2)
        p.fillRect(0, check_size, check_size, check_size, c2)
        p.end()
        self._checker_cache_key = key
        self._checker_brush = QBrush(pm)
        return self._checker_brush

    def _cell_screen_rect(self, col: int, row: int, pad: int = 4) -> QRect:
        if not self.current_asset:
            return QRect()
        cfg, _ = self._get_tileset_config_and_grid()
        hx, hy, hw, hh = cfg.get_tile_rect(col, row)
        x0 = int(math.floor(self.pan_offset.x() + hx * self.zoom)) - pad
        y0 = int(math.floor(self.pan_offset.y() + hy * self.zoom)) - pad
        x1 = int(math.ceil(self.pan_offset.x() + (hx + hw) * self.zoom)) + pad
        y1 = int(math.ceil(self.pan_offset.y() + (hy + hh) * self.zoom)) + pad
        return QRect(x0, y0, max(1, x1 - x0), max(1, y1 - y0))

    def _selection_screen_rect(self, c1: int, r1: int, c2: int, r2: int, pad: int = 5) -> QRect:
        if not self.current_asset:
            return QRect()
        cfg, grid = self._get_tileset_config_and_grid()
        if grid["cols"] <= 0 or grid["rows"] <= 0:
            return QRect()
        cc1 = max(0, min(c1, c2))
        cc2 = min(grid["cols"] - 1, max(c1, c2))
        rr1 = max(0, min(r1, r2))
        rr2 = min(grid["rows"] - 1, max(r1, r2))
        x1, y1, _, _ = cfg.get_tile_rect(cc1, rr1)
        x2, y2, tw2, th2 = cfg.get_tile_rect(cc2, rr2)
        sx0 = int(math.floor(self.pan_offset.x() + x1 * self.zoom)) - pad
        sy0 = int(math.floor(self.pan_offset.y() + y1 * self.zoom)) - pad
        sx1 = int(math.ceil(self.pan_offset.x() + (x2 + tw2) * self.zoom)) + pad
        sy1 = int(math.ceil(self.pan_offset.y() + (y2 + th2) * self.zoom)) + pad
        return QRect(sx0, sy0, max(1, sx1 - sx0), max(1, sy1 - sy0))

    def world_to_cell(self, world_pos: QPointF) -> Optional[Tuple[int, int]]:
        if not self.current_asset:
            return None
        cfg, grid = self._get_tileset_config_and_grid()

        x = world_pos.x() - cfg.start_x - cfg.margin_x
        y = world_pos.y() - cfg.start_y - cfg.margin_y
        step_w = cfg.tile_width + cfg.spacing_x
        step_h = cfg.tile_height + cfg.spacing_y

        if x < 0 or y < 0 or step_w <= 0 or step_h <= 0:
            return None

        col = int(x // step_w)
        row = int(y // step_h)

        if 0 <= col < grid["cols"] and 0 <= row < grid["rows"]:
            in_tile_x = x % step_w
            in_tile_y = y % step_h
            if in_tile_x < cfg.tile_width and in_tile_y < cfg.tile_height:
                return col, row
        return None

    def select_all(self) -> None:
        if not self.current_asset:
            return
        cfg = self.current_asset.tileset_config or TilesetConfig(tile_width=32, tile_height=32)
        grid = cfg.compute_grid(self.current_asset.width, self.current_asset.height)
        if grid["cols"] > 0 and grid["rows"] > 0:
            self.has_selection = True
            self.sel_start_col = 0
            self.sel_start_row = 0
            self.sel_end_col = grid["cols"] - 1
            self.sel_end_row = grid["rows"] - 1
            self._emit_selection()
            self.save_current_view_state()
            self.update()

    def deselect(self) -> None:
        """Clears active selection box on the canvas."""
        self.has_selection = False
        self.is_selecting = False
        self.update()

    def get_selected_cell_count(self) -> int:
        """O(1) count of currently selected cells without allocating a coordinate list."""
        if not self.current_asset or not getattr(self, "has_selection", True):
            return 0
        _, grid = self._get_tileset_config_and_grid()
        if grid["cols"] <= 0 or grid["rows"] <= 0:
            return 0
        c1 = max(0, min(self.sel_start_col, self.sel_end_col))
        c2 = min(grid["cols"] - 1, max(self.sel_start_col, self.sel_end_col))
        r1 = max(0, min(self.sel_start_row, self.sel_end_row))
        r2 = min(grid["rows"] - 1, max(self.sel_start_row, self.sel_end_row))
        return max(0, c2 - c1 + 1) * max(0, r2 - r1 + 1)

    def get_selected_cells(self) -> List[Tuple[int, int]]:
        """
        Returns the ordered list of currently selected (col, row) cells in the
        active tileset (left-to-right, top-to-bottom), or an empty list if no
        tileset is loaded or no cells are selected.
        """
        if not self.current_asset or not getattr(self, "has_selection", True):
            return []
        _, grid = self._get_tileset_config_and_grid()
        if grid["cols"] <= 0 or grid["rows"] <= 0:
            return []

        c1 = max(0, min(self.sel_start_col, self.sel_end_col))
        c2 = min(grid["cols"] - 1, max(self.sel_start_col, self.sel_end_col))
        r1 = max(0, min(self.sel_start_row, self.sel_end_row))
        r2 = min(grid["rows"] - 1, max(self.sel_start_row, self.sel_end_row))
        return [(c, r) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)]

    def paintEvent(self, event: QPaintEvent) -> None:
        dirty_rect = event.rect()
        if dirty_rect.isEmpty():
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.setClipRect(dirty_rect)

        # Layer 1: Background (dirty region only)
        app = QApplication.instance()
        theme_index = int(app.property("theme_index") or 0) if app else 0
        theme_colors = get_canvas_theme_colors(theme_index)
        painter.fillRect(
            dirty_rect,
            QColor(theme_colors["background"]),
        )

        if not self.current_asset:
            painter.setPen(QColor("#71717a"))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                tr("palette.canvas_empty"),
            )
            return

        pixmap = self.asset_manager.get_pixmap(self.current_asset.id)
        if not pixmap or pixmap.isNull():
            painter.setPen(QColor("#ef4444"))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                tr("palette.canvas_load_error", path=self.current_asset.file_path),
            )
            return

        w = self.current_asset.width
        h = self.current_asset.height
        zoom = self.zoom
        ox = self.pan_offset.x()
        oy = self.pan_offset.y()
        dest_rect = QRectF(ox, oy, w * zoom, h * zoom)
        dirty_f = QRectF(dirty_rect)
        vis_dest = dest_rect.intersected(dirty_f)

        # Layer 2 & 3: Cached tiled checkerboard + viewport/dirty-clipped sheet blit (nearest-neighbor)
        if not vis_dest.isEmpty() and zoom > 0:
            check_size = max(4, min(64, int(12 * zoom)))
            checker_brush = self._get_checker_brush(
                check_size,
                theme_colors.get("checker_a", "#1e1e24"),
                theme_colors.get("checker_b", "#282830"),
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrushOrigin(int(math.floor(ox)), int(math.floor(oy)))
            painter.fillRect(vis_dest, checker_brush)

            # Blit ONLY the source sub-rect covering the dirty/visible region
            sx0 = max(0, int(math.floor((vis_dest.left() - ox) / zoom)))
            sy0 = max(0, int(math.floor((vis_dest.top() - oy) / zoom)))
            sx1 = min(w, int(math.ceil((vis_dest.right() - ox) / zoom)))
            sy1 = min(h, int(math.ceil((vis_dest.bottom() - oy) / zoom)))
            if sx1 > sx0 and sy1 > sy0:
                src_sub = QRectF(sx0, sy0, sx1 - sx0, sy1 - sy0)
                dst_sub = QRectF(
                    ox + sx0 * zoom,
                    oy + sy0 * zoom,
                    (sx1 - sx0) * zoom,
                    (sy1 - sy0) * zoom,
                )
                painter.drawPixmap(dst_sub, pixmap, src_sub)

        # Reset brush to NoBrush so grid/overlay drawing never fills cells
        painter.setBrush(Qt.BrushStyle.NoBrush)

        cfg, grid = self._get_tileset_config_and_grid()
        cols = grid["cols"]
        rows = grid["rows"]
        step_w = cfg.tile_width + cfg.spacing_x
        step_h = cfg.tile_height + cfg.spacing_y
        grid_origin_x = cfg.start_x + cfg.margin_x
        grid_origin_y = cfg.start_y + cfg.margin_y

        # Layer 4: Viewport-culled batched grid overlay
        if (
            self.show_grid
            and cols > 0
            and rows > 0
            and step_w > 0
            and step_h > 0
            and not vis_dest.isEmpty()
            and cfg.tile_width * zoom >= 3.0
            and cfg.tile_height * zoom >= 3.0
        ):
            gr, gg, gb, ga = theme_colors.get("tileset_grid", (255, 255, 255, 75))
            grid_pen = QPen(QColor(gr, gg, gb, ga))
            grid_pen.setWidth(1)
            painter.setPen(grid_pen)

            vis_wx0 = (vis_dest.left() - ox) / zoom - grid_origin_x
            vis_wy0 = (vis_dest.top() - oy) / zoom - grid_origin_y
            vis_wx1 = (vis_dest.right() - ox) / zoom - grid_origin_x
            vis_wy1 = (vis_dest.bottom() - oy) / zoom - grid_origin_y

            c_start = max(0, int(math.floor(vis_wx0 / step_w)))
            c_end = min(cols - 1, int(math.floor(vis_wx1 / step_w)))
            r_start = max(0, int(math.floor(vis_wy0 / step_h)))
            r_end = min(rows - 1, int(math.floor(vis_wy1 / step_h)))

            if c_start <= c_end and r_start <= r_end:
                if cfg.spacing_x == 0 and cfg.spacing_y == 0:
                    gx0 = ox + (grid_origin_x + c_start * cfg.tile_width) * zoom
                    gx1 = ox + (grid_origin_x + (c_end + 1) * cfg.tile_width) * zoom
                    gy0 = oy + (grid_origin_y + r_start * cfg.tile_height) * zoom
                    gy1 = oy + (grid_origin_y + (r_end + 1) * cfg.tile_height) * zoom
                    lines: List[QLineF] = []
                    tw_z = cfg.tile_width * zoom
                    th_z = cfg.tile_height * zoom
                    base_x = ox + grid_origin_x * zoom
                    base_y = oy + grid_origin_y * zoom
                    for c in range(c_start, c_end + 2):
                        x_pos = base_x + c * tw_z
                        lines.append(QLineF(x_pos, gy0, x_pos, gy1))
                    for r in range(r_start, r_end + 2):
                        y_pos = base_y + r * th_z
                        lines.append(QLineF(gx0, y_pos, gx1, y_pos))
                    if lines:
                        painter.drawLines(lines)
                else:
                    rects: List[QRectF] = []
                    tw_z = cfg.tile_width * zoom
                    th_z = cfg.tile_height * zoom
                    for r in range(r_start, r_end + 1):
                        sy_px = oy + (grid_origin_y + r * step_h) * zoom
                        for c in range(c_start, c_end + 1):
                            sx_px = ox + (grid_origin_x + c * step_w) * zoom
                            rects.append(QRectF(sx_px, sy_px, tw_z, th_z))
                    if rects:
                        painter.drawRects(rects)

        accent_border = QColor(theme_colors.get("selection_border", "#9be36a"))
        accent_hover = QColor(theme_colors.get("accent_hover", theme_colors.get("selection_border", "#b7f38a")))

        # Layer 5a: Outer border
        if dest_rect.adjusted(-3, -3, 3, 3).intersects(dirty_f):
            border_pen = QPen(accent_border)
            border_pen.setWidth(2)
            painter.setPen(border_pen)
            painter.drawRect(dest_rect)

        # Layer 5b: Hover cell (only if inside dirty region)
        if self.hover_cell:
            hc, hr = self.hover_cell
            if 0 <= hc < cols and 0 <= hr < rows:
                hx, hy, hw, hh = cfg.get_tile_rect(hc, hr)
                hs_rect = QRectF(
                    ox + hx * zoom,
                    oy + hy * zoom,
                    hw * zoom,
                    hh * zoom,
                )
                if hs_rect.adjusted(-2, -2, 2, 2).intersects(dirty_f):
                    painter.fillRect(hs_rect, QColor(255, 255, 255, 30))
                    h_pen = QPen(QColor(255, 255, 255, 180))
                    h_pen.setWidth(1)
                    painter.setPen(h_pen)
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawRect(hs_rect)

        # Layer 5c: Selection block (viewport/dirty-culled)
        if getattr(self, "has_selection", True) and cols > 0 and rows > 0:
            c1 = max(0, min(self.sel_start_col, self.sel_end_col))
            c2 = min(cols - 1, max(self.sel_start_col, self.sel_end_col))
            r1 = max(0, min(self.sel_start_row, self.sel_end_row))
            r2 = min(rows - 1, max(self.sel_start_row, self.sel_end_row))

            x1, y1, _, _ = cfg.get_tile_rect(c1, r1)
            x2, y2, tw2, th2 = cfg.get_tile_rect(c2, r2)
            sel_screen = QRectF(
                ox + x1 * zoom,
                oy + y1 * zoom,
                ((x2 + tw2) - x1) * zoom,
                ((y2 + th2) - y1) * zoom,
            )

            if sel_screen.adjusted(-3, -3, 3, 3).intersects(dirty_f):
                # Highlight fill (clipped to dirty region by painter)
                sel_fill = QColor(accent_border)
                sel_fill.setAlpha(65)
                painter.fillRect(sel_screen, sel_fill)

                # Primary outer selection border
                sel_pen = QPen(accent_hover)
                sel_pen.setWidth(2)
                painter.setPen(sel_pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(sel_screen)

                # Sub-tile internal separators (culled to visible/dirty region!)
                if (c1 != c2 or r1 != r2) and cfg.tile_width * zoom >= 4.0 and cfg.tile_height * zoom >= 4.0:
                    inner_col = QColor(accent_hover)
                    inner_col.setAlpha(120)
                    inner_pen = QPen(inner_col)
                    inner_pen.setWidth(1)
                    inner_pen.setStyle(Qt.PenStyle.DashLine)
                    painter.setPen(inner_pen)

                    vis_sel = sel_screen.intersected(dirty_f)
                    vc1 = max(c1, int(math.floor(((vis_sel.left() - ox) / zoom - grid_origin_x) / max(1, step_w))))
                    vc2 = min(c2, int(math.floor(((vis_sel.right() - ox) / zoom - grid_origin_x) / max(1, step_w))))
                    vr1 = max(r1, int(math.floor(((vis_sel.top() - oy) / zoom - grid_origin_y) / max(1, step_h))))
                    vr2 = min(r2, int(math.floor(((vis_sel.bottom() - oy) / zoom - grid_origin_y) / max(1, step_h))))

                    if vc1 <= vc2 and vr1 <= vr2:
                        if cfg.spacing_x == 0 and cfg.spacing_y == 0:
                            sel_lines: List[QLineF] = []
                            base_x = ox + grid_origin_x * zoom
                            base_y = oy + grid_origin_y * zoom
                            tw_z = cfg.tile_width * zoom
                            th_z = cfg.tile_height * zoom
                            sy0_l = max(sel_screen.top(), dirty_f.top())
                            sy1_l = min(sel_screen.bottom(), dirty_f.bottom())
                            sx0_l = max(sel_screen.left(), dirty_f.left())
                            sx1_l = min(sel_screen.right(), dirty_f.right())
                            for c in range(max(c1 + 1, vc1), min(c2, vc2) + 1):
                                xp = base_x + c * tw_z
                                sel_lines.append(QLineF(xp, sy0_l, xp, sy1_l))
                            for r in range(max(r1 + 1, vr1), min(r2, vr2) + 1):
                                yp = base_y + r * th_z
                                sel_lines.append(QLineF(sx0_l, yp, sx1_l, yp))
                            if sel_lines:
                                painter.drawLines(sel_lines)
                        else:
                            sel_rects: List[QRectF] = []
                            tw_z = cfg.tile_width * zoom
                            th_z = cfg.tile_height * zoom
                            for r in range(vr1, vr2 + 1):
                                iy = oy + (grid_origin_y + r * step_h) * zoom
                                for c in range(vc1, vc2 + 1):
                                    ix = ox + (grid_origin_x + c * step_w) * zoom
                                    sel_rects.append(QRectF(ix, iy, tw_z, th_z))
                            if sel_rects:
                                painter.drawRects(sel_rects)

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        delta_x = event.angleDelta().x()
        if delta == 0 and delta_x == 0:
            return

        # 1. Ctrl + Wheel: Smooth Zoom centered at mouse cursor
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            factor = 1.15 if delta > 0 else (1.0 / 1.15)
            old_zoom = self.zoom
            new_zoom = max(0.05, min(self.zoom * factor, 16.0))
            if new_zoom == old_zoom:
                return

            mouse_pos = event.position()
            world_before = self.screen_to_world(mouse_pos)
            self.zoom = new_zoom
            world_after = self.screen_to_world(mouse_pos)
            self.pan_offset += (world_after - world_before) * self.zoom
            if self.current_asset:
                self._user_adjusted_view[self.current_asset.id] = True
                self._pending_initial_fit = False

            self.save_current_view_state()
            self.zoom_changed.emit(self.zoom)
            self.update()
            event.accept()
            return

        # 2. Shift + Wheel: Horizontal scroll/pan
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            step = (delta if delta != 0 else delta_x)
            self.pan_offset.setX(self.pan_offset.x() + step)
            self.save_current_view_state()
            self.update()
            event.accept()
            return

        # 3. Standard Wheel: Vertical scroll/pan
        if delta != 0:
            self.pan_offset.setY(self.pan_offset.y() + delta)
            self.save_current_view_state()
            self.update()
            event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        # Middle click or Space+LMB -> Pan
        if event.button() == Qt.MouseButton.MiddleButton or (
            event.button() == Qt.MouseButton.LeftButton and self.space_pressed
        ):
            self.is_panning = True
            self.last_mouse_pos = pos
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return

        # Left Click: Select cell or multi-tile block
        if event.button() == Qt.MouseButton.LeftButton:
            world = self.screen_to_world(pos)
            cell = self.world_to_cell(world)
            if cell:
                old_had = self.has_selection
                old_rect = (
                    self._selection_screen_rect(
                        self.sel_start_col, self.sel_start_row, self.sel_end_col, self.sel_end_row
                    )
                    if old_had
                    else QRect()
                )
                self.has_selection = True
                col, row = cell
                if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                    self.sel_end_col = col
                    self.sel_end_row = row
                else:
                    self.is_selecting = True
                    self.sel_start_col = col
                    self.sel_start_row = row
                    self.sel_end_col = col
                    self.sel_end_row = row

                new_rect = self._selection_screen_rect(
                    self.sel_start_col, self.sel_start_row, self.sel_end_col, self.sel_end_row
                )
                self._emit_selection()
                self.save_current_view_state()
                dirty = old_rect.united(new_rect) if not old_rect.isEmpty() else new_rect
                self.update(dirty.intersected(self.rect()))
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        world = self.screen_to_world(pos)

        # Pan Drag
        if self.is_panning:
            diff = pos - self.last_mouse_pos
            if diff.x() != 0.0 or diff.y() != 0.0:
                self.pan_offset += diff
                self.last_mouse_pos = pos
                self.update()
            event.accept()
            return

        # Selection Drag (Multi-tile rectangular block selection)
        if self.is_selecting and (event.buttons() & Qt.MouseButton.LeftButton):
            cell = self.world_to_cell(world)
            if cell and cell != (self.sel_end_col, self.sel_end_row):
                old_rect = self._selection_screen_rect(
                    self.sel_start_col, self.sel_start_row, self.sel_end_col, self.sel_end_row
                )
                self.sel_end_col, self.sel_end_row = cell
                new_rect = self._selection_screen_rect(
                    self.sel_start_col, self.sel_start_row, self.sel_end_col, self.sel_end_row
                )
                self._emit_selection()
                self.update(old_rect.united(new_rect).intersected(self.rect()))
            event.accept()
            return

        # Hover update (dirty-region repaint ONLY for previous + new cell!)
        prev_hover = self.hover_cell
        new_hover = self.world_to_cell(world)
        if new_hover != prev_hover:
            self.hover_cell = new_hover
            region = QRegion()
            if prev_hover is not None:
                region = region.united(self._cell_screen_rect(*prev_hover))
            if new_hover is not None:
                region = region.united(self._cell_screen_rect(*new_hover))
            clipped = region.intersected(QRegion(self.rect()))
            if not clipped.isEmpty():
                self.update(clipped)

    def leaveEvent(self, event) -> None:
        if self.hover_cell is not None:
            old_rect = self._cell_screen_rect(*self.hover_cell).intersected(self.rect())
            self.hover_cell = None
            if not old_rect.isEmpty():
                self.update(old_rect)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.LeftButton) and self.is_panning:
            self.is_panning = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self.save_current_view_state()
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton and self.is_selecting:
            self.is_selecting = False
            self._emit_selection()
            self.save_current_view_state()
            event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self.space_pressed = True
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        elif event.key() == Qt.Key.Key_A and (event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            self.select_all()
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self.space_pressed = False
            if not self.is_panning:
                self.setCursor(Qt.CursorShape.ArrowCursor)
        else:
            super().keyReleaseEvent(event)

    def _emit_selection(self) -> None:
        if not self.current_asset:
            return

        cfg = self.current_asset.tileset_config or TilesetConfig(tile_width=32, tile_height=32)
        grid = cfg.compute_grid(self.current_asset.width, self.current_asset.height)
        if grid["cols"] <= 0 or grid["rows"] <= 0:
            return

        c1 = max(0, min(self.sel_start_col, self.sel_end_col))
        c2 = min(grid["cols"] - 1, max(self.sel_start_col, self.sel_end_col))
        r1 = max(0, min(self.sel_start_row, self.sel_end_row))
        r2 = min(grid["rows"] - 1, max(self.sel_start_row, self.sel_end_row))

        cols_count = c2 - c1 + 1
        rows_count = r2 - r1 + 1

        sx, sy, _, _ = cfg.get_tile_rect(c1, r1)
        sub_w = cols_count * cfg.tile_width + (cols_count - 1) * cfg.spacing_x
        sub_h = rows_count * cfg.tile_height + (rows_count - 1) * cfg.spacing_y

        sub_tile = SelectedSubTile(
            asset_id=self.current_asset.id,
            col=c1,
            row=r1,
            cols_count=cols_count,
            rows_count=rows_count,
            sub_x=sx,
            sub_y=sy,
            sub_w=sub_w,
            sub_h=sub_h,
            tile_width=cfg.tile_width,
            tile_height=cfg.tile_height,
            spacing_x=cfg.spacing_x,
            spacing_y=cfg.spacing_y,
            asset_name=self.current_asset.name,
        )
        self.asset_manager.select_asset(self.current_asset, sub_tile)
        self.selection_changed.emit(sub_tile)


class TilesetTreeItem(QTreeWidgetItem):
    """QTreeWidgetItem with backwards-compatible parameterless .text() and .icon()."""
    def text(self, column: int = 0) -> str:
        return super().text(column)

    def icon(self, column: int = 0) -> QIcon:
        return super().icon(column)


class TilesetTreeWidget(DropHighlightTreeWidget):
    """
    Hierarchical tree widget for managing imported tilesets inside custom user folders.
    Supports theme-aware drag & drop into folders, external file/folder drop, renaming, and selection.
    """
    LIBRARY_MIME = "application/x-tmm-library-items"

    def __init__(self, palette_widget: "TilesetPaletteWidget", parent: Optional[QWidget] = None):
        super().__init__(parent, show_root_badge=True)
        self.palette = palette_widget
        self.setHeaderHidden(True)
        self.setIndentation(16)
        self.setAnimated(False)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self._drag_items: List[Tuple[str, str]] = []
        self._pressed_key: Optional[Tuple[str, str]] = None

    def count(self) -> int:
        return len(self._get_all_tileset_items())

    def item(self, index: int) -> Optional[TilesetTreeItem]:
        items = self._get_all_tileset_items()
        if 0 <= index < len(items):
            return items[index]
        return None

    def setCurrentRow(self, row: int) -> None:
        it = self.item(row)
        if it:
            self.setCurrentItem(it)

    def _get_all_tileset_items(self) -> List[TilesetTreeItem]:
        res: List[TilesetTreeItem] = []
        def _collect(item: QTreeWidgetItem):
            if item.data(0, Qt.ItemDataRole.UserRole) == "tileset":
                res.append(item)  # type: ignore
            for i in range(item.childCount()):
                _collect(item.child(i))
        for i in range(self.topLevelItemCount()):
            _collect(self.topLevelItem(i))
        return res

    def selected_library_items(self) -> List[QTreeWidgetItem]:
        selected: List[QTreeWidgetItem] = []

        def collect(item: QTreeWidgetItem) -> None:
            if item.isSelected():
                selected.append(item)
            for index in range(item.childCount()):
                collect(item.child(index))

        for index in range(self.topLevelItemCount()):
            collect(self.topLevelItem(index))
        return selected

    @staticmethod
    def _item_key(item: Optional[QTreeWidgetItem]) -> Optional[Tuple[str, str]]:
        if item is None:
            return None
        kind = item.data(0, Qt.ItemDataRole.UserRole)
        value = item.data(0, Qt.ItemDataRole.UserRole + 1)
        if kind in ("folder", "tileset") and isinstance(value, str):
            return (kind, value)
        return None

    def _find_item_by_key(self, key: Tuple[str, str]) -> Optional[QTreeWidgetItem]:
        def walk(item: QTreeWidgetItem) -> Optional[QTreeWidgetItem]:
            if self._item_key(item) == key:
                return item
            for idx in range(item.childCount()):
                found = walk(item.child(idx))
                if found is not None:
                    return found
            return None

        for idx in range(self.topLevelItemCount()):
            found = walk(self.topLevelItem(idx))
            if found is not None:
                return found
        return None

    def _key_is_valid(self, key: Tuple[str, str]) -> bool:
        kind, value = key
        if kind == "folder":
            return self.palette.asset_manager.category_tree.get_node(value) is not None
        if kind == "tileset":
            return self.palette.asset_manager.get_asset(value) is not None
        return False

    def _collect_drag_items(self) -> List[Tuple[str, str]]:
        keys: List[Tuple[str, str]] = []
        for item in self.selected_library_items():
            key = self._item_key(item)
            if key is not None and key not in keys:
                keys.append(key)
        anchor = self._pressed_key
        if anchor is not None and anchor not in keys:
            if self._key_is_valid(anchor):
                keys = [anchor]
            else:
                anchor = None
        if anchor is None and keys:
            anchor = keys[0]
        for key in self.palette._hidden_selection:
            if key not in keys and self._key_is_valid(key):
                keys.append(key)
        return [key for key in keys if self._key_is_valid(key)]

    def _drag_preview_source(self, items: List[Tuple[str, str]]) -> Tuple[Optional[QIcon], str]:
        key = self._pressed_key if self._pressed_key in items else (items[0] if items else None)
        item = self._find_item_by_key(key) if key else None
        icon = item.icon(0) if item is not None else None
        title = ""
        if key is not None:
            kind, value = key
            if kind == "tileset":
                asset = self.palette.asset_manager.get_asset(value)
                title = asset.name if asset is not None else (item.text(0) if item is not None else value)
                if icon is None or icon.isNull():
                    thumb = self.palette.asset_manager.get_thumbnail(value, 32)
                    icon = QIcon(thumb) if thumb is not None and not thumb.isNull() else IconFactory.get_icon("map", 32)
            else:
                node = self.palette.asset_manager.category_tree.get_node(value)
                title = node.name if node is not None and node.name else value.rsplit("/", 1)[-1]
                if icon is None or icon.isNull():
                    icon = IconFactory.get_icon("folder", 32)
        if icon is None or icon.isNull():
            icon = IconFactory.get_icon("map", 32)
        return icon, title

    def _drop_target_context(self, event) -> Tuple[str, bool, List[Tuple[str, str]]]:
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        target_item = self.itemAt(pos)
        target_category = normalize_folder_path(
            self.palette._get_category_path_for_item(target_item)
        )
        items: List[Tuple[str, str]] = []
        if event.mimeData().hasUrls():
            valid = target_category == "" or self.palette.asset_manager.category_tree.get_node(target_category) is not None
            return target_category, valid, items
        raw = bytes(event.mimeData().data(self.LIBRARY_MIME)) if event.mimeData().hasFormat(self.LIBRARY_MIME) else b""
        if raw and raw != b"1":
            try:
                decoded = json.loads(raw.decode("utf-8"))
                items = [(str(kind), str(value)) for kind, value in decoded]
            except Exception:
                items = []
        if not items:
            items = list(self._drag_items)
        valid = bool(items) and all(self._key_is_valid(key) for key in items)
        if valid:
            node = self.palette.asset_manager.category_tree.get_node(target_category)
            valid = target_category == "" or (node is not None and node.path == target_category)
        if valid:
            for kind, value in items:
                if kind == "folder" and folder_is_same_or_descendant(target_category, value):
                    valid = False
                    break
        return target_category, valid, items

    def _apply_drop_highlight(self, target_category: str) -> None:
        if target_category == "":
            self.set_drop_target_root()
            return
        folder_item = self.palette._find_folder_item(target_category)
        if folder_item is not None:
            self.set_drop_target_item(folder_item)
        else:
            self.set_drop_target_root()

    def _decode_library_entries(self, mime) -> List[Tuple[str, str]]:
        if mime is None or not mime.hasFormat(self.LIBRARY_MIME):
            return []
        raw = bytes(mime.data(self.LIBRARY_MIME))
        if not raw or raw == b"1":
            return []
        try:
            decoded = json.loads(raw.decode("utf-8"))
            return [(str(kind), str(value)) for kind, value in decoded]
        except Exception:
            return []

    def _between_context(self, event) -> Optional[Tuple[QTreeWidgetItem, Tuple[str, str], List[Tuple[str, str]], bool]]:
        if event.mimeData().hasUrls() or not event.mimeData().hasFormat(self.LIBRARY_MIME):
            return None
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        target_item = self.itemAt(pos)
        target_key = self._item_key(target_item)
        if target_item is None or target_key is None:
            return None
        entries = self._decode_library_entries(event.mimeData()) or list(self._drag_items)
        if not entries:
            return None
        if not all(self._key_is_valid(key) for key in entries):
            return None
        kinds = {kind for kind, _value in entries}
        if len(kinds) != 1:
            return None
        kind = next(iter(kinds))
        target_kind, target_value = target_key
        if kind != target_kind:
            return None
        if kind == "folder":
            target_parent = target_value.rsplit("/", 1)[0] if "/" in target_value else ""
            moving_values = [value for _k, value in entries]
            if target_value in moving_values:
                return None
            for value in moving_values:
                parent = value.rsplit("/", 1)[0] if "/" in value else ""
                if parent != target_parent:
                    return None
            edge_only = True
        else:
            target_asset = self.palette.asset_manager.get_asset(target_value)
            if target_asset is None:
                return None
            parent = normalize_folder_path(target_asset.category_path)
            moving_ids = [value for _k, value in entries]
            if target_value in moving_ids:
                return None
            for aid in moving_ids:
                asset = self.palette.asset_manager.get_asset(aid)
                if asset is None or normalize_folder_path(asset.category_path) != parent:
                    return None
            edge_only = False
        rect = self.visualItemRect(target_item)
        source_item = None
        if self._pressed_key in entries:
            source_item = self._find_item_by_key(self._pressed_key)
        if source_item is None:
            source_item = self._find_item_by_key(entries[0])
        center_after = True
        if source_item is not None and source_item is not target_item:
            source_rect = self.visualItemRect(source_item)
            center_after = (source_rect.top(), source_rect.left()) < (rect.top(), rect.left())
        in_zone, after = resolve_between_drop(
            rect,
            pos,
            vertical=True,
            edge_only=edge_only,
            edge_ratio=0.28,
            center_after=center_after,
        )
        if not in_zone:
            return None
        return target_item, target_key, entries, after

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls() or event.mimeData().hasFormat(self.LIBRARY_MIME):
            between = self._between_context(event)
            if between is not None:
                target_item, _key, _entries, after = between
                self.set_drop_between_target(target_item, after)
                event.acceptProposedAction()
                return
            target, valid, _items = self._drop_target_context(event)
            if valid:
                self._apply_drop_highlight(target)
                event.acceptProposedAction()
            else:
                self.clear_drop_target()
                event.ignore()
        else:
            super().dragEnterEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed_key = self._item_key(self.itemAt(event.position().toPoint()))
        if (event.button() == Qt.MouseButton.LeftButton
                and not self.itemAt(event.position().toPoint())
                and not self._drag_items):
            self.palette._hidden_selection.clear()
        super().mousePressEvent(event)

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasUrls() or event.mimeData().hasFormat(self.LIBRARY_MIME):
            between = self._between_context(event)
            if between is not None:
                target_item, _key, _entries, after = between
                self.set_drop_between_target(target_item, after)
                event.acceptProposedAction()
                return
            target, valid, _items = self._drop_target_context(event)
            if valid:
                self._apply_drop_highlight(target)
                event.acceptProposedAction()
            else:
                self.clear_drop_target()
                event.ignore()
        else:
            super().dragMoveEvent(event)

    def startDrag(self, supported_actions: Qt.DropAction) -> None:
        self._drag_items = self._collect_drag_items()
        if not self._drag_items:
            self._drag_items = []
            return
        icon, title = self._drag_preview_source(self._drag_items)
        pixmap = build_drag_pixmap(icon, title, count=len(self._drag_items))
        payload = json.dumps(
            [[kind, value] for kind, value in self._drag_items]
        ).encode("utf-8")
        drag = create_item_drag(
            self, self.LIBRARY_MIME, payload, pixmap, drag_class=QDrag
        )
        try:
            drag.exec(Qt.DropAction.MoveAction)
        finally:
            self._drag_items = []
            self._pressed_key = None
            self.clear_drop_target()

    def dropEvent(self, event: QDropEvent) -> None:
        between = self._between_context(event)
        self.clear_drop_target()
        if between is not None:
            _target_item, target_key, entries, after = between
            if self.palette._reorder_library_entries(entries, target_key, after):
                event.setDropAction(Qt.DropAction.MoveAction)
                event.accept()
            else:
                event.ignore()
            return
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        target_item = self.itemAt(pos)
        target_category = normalize_folder_path(
            self.palette._get_category_path_for_item(target_item)
        )

        # External file/folder drop from OS file manager
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            local_paths = [
                u.toLocalFile()
                for u in urls
                if u.isLocalFile()
                and os.path.exists(u.toLocalFile())
            ]
            for fpath in local_paths:
                try:
                    if os.path.isdir(fpath):
                        self.palette.import_folder_from_path(
                            fpath,
                            target_category=target_category,
                            show_message=len(local_paths) == 1,
                            refresh=False,
                        )
                    elif os.path.isfile(fpath):
                        self.palette.import_file_from_path(
                            fpath, target_category=target_category, refresh=False
                        )
                except Exception:
                    logger.exception(
                        "Nie udało się zaimportować przeciągniętej ścieżki: %s",
                        fpath,
                    )
                    QMessageBox.critical(
                        self,
                        tr("palette.import_error_title"),
                        tr("palette.import_error_body", path=fpath),
                    )
            if local_paths:
                self.palette.refresh_tilesets()
                self.palette._auto_save_library()
            event.acceptProposedAction()
            return

        if event.source() == self or event.mimeData().hasFormat(self.LIBRARY_MIME):
            _target, valid, items = self._drop_target_context(event)
            if valid and items and self.palette._move_library_items(items, target_category):
                event.setDropAction(Qt.DropAction.MoveAction)
                event.accept()
            else:
                event.ignore()
            return
        event.ignore()


class GlobalImportSettingsDialog(QDialog):
    """Dialog for editing global tileset import default parameters."""
    def __init__(self, config_manager: ConfigManager, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.config_manager = config_manager
        self.setWindowTitle(tr("dialog.import_settings.title"))
        self.setMinimumWidth(380)
        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(8)

        cfg = self.config_manager.get_import_settings()

        self.spin_width = QSpinBox()
        self.spin_width.setRange(4, 512)
        self.spin_width.setValue(cfg.get("default_tile_width", 32))
        form.addRow(tr("dialog.import_settings.default_width"), self.spin_width)

        self.spin_height = QSpinBox()
        self.spin_height.setRange(4, 512)
        self.spin_height.setValue(cfg.get("default_tile_height", 32))
        form.addRow(tr("dialog.import_settings.default_height"), self.spin_height)

        # Quick preset buttons (responsive wrapping flow layout)
        from .widgets.responsive_flow_layout import ResponsivePresetButtonGroup

        self.preset_button_group = ResponsivePresetButtonGroup(
            [(16, 16), (24, 24), (32, 32), (32, 48), (48, 48), (64, 64)],
            self._set_dims,
            parent=self,
            unit_suffix="px",
        )
        form.addRow(tr("dialog.tileset_import.presets"), self.preset_button_group)

        self.spin_margin_x = QSpinBox()
        self.spin_margin_x.setRange(0, 128)
        self.spin_margin_x.setValue(cfg.get("default_margin_x", 0))
        form.addRow(tr("dialog.import_settings.margin_x"), self.spin_margin_x)

        self.spin_margin_y = QSpinBox()
        self.spin_margin_y.setRange(0, 128)
        self.spin_margin_y.setValue(cfg.get("default_margin_y", 0))
        form.addRow(tr("dialog.import_settings.margin_y"), self.spin_margin_y)

        self.spin_spacing_x = QSpinBox()
        self.spin_spacing_x.setRange(0, 64)
        self.spin_spacing_x.setValue(cfg.get("default_spacing_x", 0))
        form.addRow(tr("dialog.import_settings.spacing_x"), self.spin_spacing_x)

        self.spin_spacing_y = QSpinBox()
        self.spin_spacing_y.setRange(0, 64)
        self.spin_spacing_y.setValue(cfg.get("default_spacing_y", 0))
        form.addRow(tr("dialog.import_settings.spacing_y"), self.spin_spacing_y)

        self.chk_skip_single = SwitchToggle(
            tr("dialog.import_settings.skip_single"),
            checked=cfg.get("skip_dialog_on_single", False),
        )
        form.addRow(self.chk_skip_single)

        layout.addLayout(form)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._save_settings)
        btns.rejected.connect(self.reject)
        layout.addWidget(btns)

    def _set_dims(self, w: int, h: int) -> None:
        self.spin_width.setValue(w)
        self.spin_height.setValue(h)

    def _save_settings(self) -> None:
        self.config_manager.set_import_settings(
            tile_width=self.spin_width.value(),
            tile_height=self.spin_height.value(),
            margin_x=self.spin_margin_x.value(),
            margin_y=self.spin_margin_y.value(),
            spacing_x=self.spin_spacing_x.value(),
            spacing_y=self.spin_spacing_y.value(),
            skip_dialog_on_single=self.chk_skip_single.isChecked(),
        )
        self.accept()


class TilesetZipExportWorker(QThread):
    """Background worker that slices a tileset (all or selected tiles) into a ZIP of PNGs."""

    progress = pyqtSignal(int, int)
    export_finished = pyqtSignal(object)  # TilesetExportResult
    export_failed = pyqtSignal(str)

    def __init__(
        self,
        source_path: str,
        tileset_name: str,
        tileset_config: Optional[TilesetConfig],
        output_zip_path: str,
        selected_cells: Optional[List[Tuple[int, int]]] = None,
        include_empty: bool = False,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self._source_path = source_path
        self._tileset_name = tileset_name
        self._tileset_config = (
            TilesetConfig.from_dict(tileset_config.to_dict())
            if tileset_config is not None
            else TilesetConfig(tile_width=32, tile_height=32)
        )
        self._output_zip_path = output_zip_path
        self._selected_cells = list(selected_cells) if selected_cells is not None else None
        self._include_empty = include_empty
        self._cancel_event = threading.Event()

    def request_cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        try:
            result = export_tileset_to_zip(
                source_path=self._source_path,
                tileset_name=self._tileset_name,
                tileset_config=self._tileset_config,
                output_zip_path=self._output_zip_path,
                selected_cells=self._selected_cells,
                include_empty=self._include_empty,
                progress_callback=lambda done, total: self.progress.emit(done, total),
                cancel_check=self._cancel_event.is_set,
            )
            self.export_finished.emit(result)
        except Exception as exc:
            logger.exception("Tileset ZIP export failed")
            self.export_failed.emit(str(exc))


class TilesetPaletteWidget(QWidget):
    """
    Two-section vertical layout for tileset management:
    - TOP SECTION: Tileset Canvas Preview & Tile Selector (occupies majority of height,
      uniform regular grid overlay, single & multi-tile rectangular selection, zoom & pan).
      NO browser-like tabs. Selection happens strictly via the lower library tree.
    - DRAGGABLE SPLITTER: Smooth vertical separator with state persistence and minimum heights.
    - BOTTOM SECTION: Tileset Library Tree (hierarchical folders, subfolders, drag & drop,
      recursive folder import, global settings, renaming, safe deletion, and auto-save).
    """
    tileset_tab_changed = pyqtSignal(str)  # asset_id (signal retained for backwards compatibility)
    tileset_selected = pyqtSignal(str)     # asset_id
    edit_source_tiles_requested = pyqtSignal(str, object)  # (asset_id, QRect | None)

    def __init__(
        self,
        asset_manager: AssetManager,
        config_manager: Optional[ConfigManager] = None,
        parent: Optional[QWidget] = None,
        standalone: bool = True,
        settings: Optional[QSettings] = None,
    ):
        super().__init__(parent)
        self.asset_manager = asset_manager
        self.config_manager = config_manager or ConfigManager()
        self.standalone = standalone
        self._settings = settings or QSettings("TileSetMapMaker", "TileSetMapMaker")
        self.active_asset_id: Optional[str] = None
        self.open_tileset_ids: List[str] = []  # For backward compatibility
        self.expanded_folders: List[str] = []
        self._library_showing_empty: bool = False
        self._hidden_selection: Set[Tuple[str, str]] = set()
        self.autotile_buttons: Dict[str, QToolButton] = {}
        self.selected_autotile_id: Optional[str] = None
        self.autotile_engine: Optional[Any] = None
        self.paths_panel: Optional[Any] = None
        self._switching_active_asset: bool = False
        self._export_worker: Optional[TilesetZipExportWorker] = None
        self._export_progress_dialog: Optional[QProgressDialog] = None
        self._exporting_tileset_name: str = ""
        self._brush_flip_h: bool = False
        self._brush_flip_v: bool = False
        self._brush_rotation: int = 0
        self._last_thumb_sub_tile: Optional[SelectedSubTile] = None

        self.setAcceptDrops(True)
        self._init_ui()
        self._connect_signals()
        get_localization().languageChanged.connect(self._apply_language)
        if self.standalone:
            self.restore_splitter_state()
        self.refresh_tilesets()
        self.refresh_autotiles()

    def _apply_language(self, _language: str) -> None:
        self.btn_config.setToolTip(tr("palette.slicer_tooltip"))
        self.btn_fit.setToolTip(tr("palette.fit_tooltip"))
        self.btn_export_zip.setToolTip(tr("palette.export_zip_tooltip"))
        self.act_export_all_tiles.setText(tr("palette.export_zip_all"))
        self.act_export_include_empty.setText(tr("palette.export_zip_include_empty"))
        self._update_export_zip_menu_state()
        self.preview_thumb.setToolTip(tr("palette.preview_tooltip"))
        self.btn_zoom_out.setToolTip(tr("palette.zoom_out_tooltip"))
        self.btn_zoom_in.setToolTip(tr("palette.zoom_in_tooltip"))
        self.btn_zoom_100.setToolTip(tr("palette.zoom_100_tooltip"))
        self.btn_add_files.setToolTip(tr("palette.add_files_tooltip"))
        self.btn_import_folder.setToolTip(tr("palette.add_folder_tooltip"))
        self.btn_new_folder.setToolTip(tr("palette.new_folder_tooltip"))
        self.btn_rename.setToolTip(tr("palette.rename_tooltip"))
        self.btn_delete.setToolTip(tr("palette.delete_tooltip"))
        self.btn_settings.setToolTip(tr("palette.settings_tooltip"))
        self.txt_library_search.setPlaceholderText(tr("palette.search_placeholder"))
        self.btn_clear_search.setText(tr("palette.search_clear"))
        self._retranslate_library_sort_combo()
        self.grid_breadcrumb.set_root(tr("grid.root_library"), "")
        self.canvas.update()
        self.refresh_tilesets()
        self.refresh_autotiles()

    @property
    def tab_bar(self):
        """
        Backward compatibility stub for tests checking tab_bar.count().
        There are NO visual tabs in the UI; selection is driven by the library tree.
        """
        class _DummyTabBar:
            def __init__(self, owner: "TilesetPaletteWidget"):
                self.owner = owner
            def count(self) -> int:
                return len([
                    a for a in self.owner.asset_manager.assets.values()
                    if a.asset_type == AssetType.TILESET
                ])
        return _DummyTabBar(self)

    def _init_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Vertical Splitter
        self.splitter = QSplitter(Qt.Orientation.Vertical, self)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setStyleSheet("""
            QSplitter::handle:vertical {
                background-color: #27272a;
                height: 5px;
                margin: 1px 0px;
                border-top: 1px solid #3f3f46;
                border-bottom: 1px solid #18181b;
            }
            QSplitter::handle:vertical:hover {
                background-color: palette(highlight);
            }
            QSplitter::handle:vertical:pressed {
                background-color: palette(link-visited);
            }
        """)

        # ==========================================
        # 1. GÓRNA SEKCJA – PODGLĄD TILESETU I WYBÓR KAFELKÓW
        # ==========================================
        self.top_widget = QWidget(self if self.standalone else None)
        self.top_widget.setMinimumHeight(140)
        top_layout = QVBoxLayout(self.top_widget)
        top_layout.setContentsMargins(4, 4, 4, 2)
        top_layout.setSpacing(4)

        # Header: Active tileset title & Quick Action buttons (NO TABS!)
        top_header = ResponsiveFlowLayout()
        top_header.setContentsMargins(2, 2, 2, 2)
        top_header.setSpacing(4)

        self.lbl_active_title = ElidedLabel(tr("palette.preview_empty"))
        self.lbl_active_title.setMinimumWidth(0)
        self.lbl_active_title.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        self.lbl_active_title.setStyleSheet("color: #93c5fd; font-size: 11px; font-weight: bold;")
        top_header.addWidget(self.lbl_active_title)

        self.btn_config = QToolButton(self.top_widget)
        self.btn_config.setIcon(IconFactory.get_icon("slicer", 16))
        self.btn_config.setFixedSize(26, 26)
        self.btn_config.setToolTip(tr("palette.slicer_tooltip"))
        self.btn_config.setStyleSheet(self._button_style())
        self.btn_config.clicked.connect(self._open_slicer_dialog)
        top_header.addWidget(self.btn_config)

        self.btn_fit = QToolButton(self.top_widget)
        self.btn_fit.setIcon(IconFactory.get_icon("fit", 16))
        self.btn_fit.setFixedSize(26, 26)
        self.btn_fit.setToolTip(tr("palette.fit_tooltip"))
        self.btn_fit.setStyleSheet(self._button_style())
        self.btn_fit.clicked.connect(self._fit_to_view)
        top_header.addWidget(self.btn_fit)

        self.btn_export_zip = QToolButton(self.top_widget)
        self.btn_export_zip.setIcon(IconFactory.get_icon("export-zip", 16))
        self.btn_export_zip.setFixedSize(32, 26)
        self.btn_export_zip.setToolTip(tr("palette.export_zip_tooltip"))
        self.btn_export_zip.setStyleSheet(self._export_button_style())
        self.btn_export_zip.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.btn_export_zip.setEnabled(False)

        self.export_zip_menu = QMenu(self.btn_export_zip)
        self.export_zip_menu.aboutToShow.connect(self._update_export_zip_menu_state)

        self.act_export_all_tiles = QAction(
            IconFactory.get_icon("export-zip", 16),
            tr("palette.export_zip_all"),
            self.export_zip_menu,
        )
        self.act_export_all_tiles.triggered.connect(
            lambda: self._export_tileset_zip_action(selected_only=False)
        )
        self.export_zip_menu.addAction(self.act_export_all_tiles)

        self.act_export_selected_tiles = QAction(
            IconFactory.get_icon("select", 16),
            tr("palette.export_zip_selected"),
            self.export_zip_menu,
        )
        self.act_export_selected_tiles.setEnabled(False)
        self.act_export_selected_tiles.triggered.connect(
            lambda: self._export_tileset_zip_action(selected_only=True)
        )
        self.export_zip_menu.addAction(self.act_export_selected_tiles)

        self.export_zip_menu.addSeparator()

        self.act_export_include_empty = QAction(
            tr("palette.export_zip_include_empty"),
            self.export_zip_menu,
        )
        self.act_export_include_empty.setCheckable(True)
        self.act_export_include_empty.setChecked(False)
        self.export_zip_menu.addAction(self.act_export_include_empty)

        self.btn_export_zip.setMenu(self.export_zip_menu)
        top_header.addWidget(self.btn_export_zip)

        top_layout.addLayout(top_header)

        # Central 2D Interactive Canvas (full space dedicated to Tileset Preview; Paths live in PathsDock)
        self.canvas = TilesetCanvas(self.asset_manager, self.top_widget)
        self.canvas.selection_changed.connect(self._on_selection_changed)
        self.canvas.export_selected_tiles_requested.connect(
            lambda: self._export_tileset_zip_action(selected_only=True)
        )
        top_layout.addWidget(self.canvas, 1)

        # Bottom Info Bar inside top preview section
        info_layout = ResponsiveFlowLayout()
        info_layout.setContentsMargins(2, 2, 2, 2)
        info_layout.setSpacing(6)

        # Live tile selection preview thumbnail
        self.preview_thumb = QLabel(self.top_widget)
        self.preview_thumb.setFixedSize(26, 26)
        self.preview_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_thumb.setStyleSheet("""
            QLabel {
                background: #18181b;
                border: 1px solid #3f3f46;
                border-radius: 4px;
            }
        """)
        self.preview_thumb.setToolTip(tr("palette.preview_tooltip"))
        info_layout.addWidget(self.preview_thumb)

        self.lbl_info = ElidedLabel(tr("palette.no_selection"))
        self.lbl_info.setMinimumWidth(0)
        self.lbl_info.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        self.lbl_info.setStyleSheet("color: #a1a1aa; font-size: 11px;")
        info_layout.addWidget(self.lbl_info)

        # Zoom Controls
        self.btn_zoom_out = QToolButton(self.top_widget)
        self.btn_zoom_out.setIcon(IconFactory.get_icon("zoom-out", 14))
        self.btn_zoom_out.setFixedSize(26, 26)
        self.btn_zoom_out.setToolTip(tr("palette.zoom_out_tooltip"))
        self.btn_zoom_out.setStyleSheet(self._button_style())
        self.btn_zoom_out.clicked.connect(lambda: self.canvas.set_zoom(self.canvas.zoom / 1.25))
        info_layout.addWidget(self.btn_zoom_out)

        self.slider_zoom = QSlider(Qt.Orientation.Horizontal)
        self.slider_zoom.setRange(25, 400)
        self.slider_zoom.setValue(150)
        self.slider_zoom.setFixedWidth(55)
        self.slider_zoom.valueChanged.connect(lambda v: self.canvas.set_zoom(v / 100.0))
        info_layout.addWidget(self.slider_zoom)

        self.btn_zoom_in = QToolButton(self.top_widget)
        self.btn_zoom_in.setIcon(IconFactory.get_icon("zoom-in", 14))
        self.btn_zoom_in.setFixedSize(26, 26)
        self.btn_zoom_in.setToolTip(tr("palette.zoom_in_tooltip"))
        self.btn_zoom_in.setStyleSheet(self._button_style())
        self.btn_zoom_in.clicked.connect(lambda: self.canvas.set_zoom(self.canvas.zoom * 1.25))
        info_layout.addWidget(self.btn_zoom_in)

        self.btn_zoom_100 = QToolButton(self.top_widget)
        self.btn_zoom_100.setText("1:1")
        self.btn_zoom_100.setFixedSize(28, 26)
        self.btn_zoom_100.setToolTip(tr("palette.zoom_100_tooltip"))
        self.btn_zoom_100.setStyleSheet(self._button_style())
        self.btn_zoom_100.clicked.connect(lambda: self.canvas.set_zoom(1.0))
        info_layout.addWidget(self.btn_zoom_100)

        self.canvas.zoom_changed.connect(self._on_canvas_zoom_changed)
        top_layout.addLayout(info_layout)
        if self.standalone:
            self.splitter.addWidget(self.top_widget)

        # ==========================================
        # 2. DOLNA SEKCJA – BIBLIOTEKA ZAIMPORTOWANYCH TILESETÓW (DRZEWO)
        # ==========================================
        self.bottom_widget = QWidget(self if self.standalone else None)
        self.bottom_widget.setMinimumHeight(120)
        bottom_layout = QVBoxLayout(self.bottom_widget)
        bottom_layout.setContentsMargins(4, 2, 4, 4)
        bottom_layout.setSpacing(4)

        # Header for the library section
        lib_header = ResponsiveFlowLayout()
        lib_header.setContentsMargins(2, 2, 2, 2)
        lib_header.setSpacing(3)

        self.lbl_list_title = ElidedLabel(
            tr(
                "palette.library_title" if self.standalone else "palette.tilesets_title",
                count=0,
            )
        )
        self.lbl_list_title.setStyleSheet("color: #e4e4e7; font-size: 11px; font-weight: 600;")
        lib_header.addWidget(self.lbl_list_title)

        # Action buttons for library management - uniform 26x26 icon-only buttons
        self.btn_add_files = QToolButton(self.bottom_widget)
        self.btn_add_files.setIcon(IconFactory.get_icon("file-plus", 14))
        self.btn_add_files.setFixedSize(26, 26)
        self.btn_add_files.setToolTip(tr("palette.add_files_tooltip"))
        self.btn_add_files.setStyleSheet(self._button_style())
        self.btn_add_files.clicked.connect(lambda: self._import_files_action())
        lib_header.addWidget(self.btn_add_files)

        self.btn_import_folder = QToolButton(self.bottom_widget)
        self.btn_import_folder.setIcon(IconFactory.get_icon("folder-open", 14))
        self.btn_import_folder.setFixedSize(26, 26)
        self.btn_import_folder.setToolTip(tr("palette.add_folder_tooltip"))
        self.btn_import_folder.setStyleSheet(self._button_style())
        self.btn_import_folder.clicked.connect(lambda: self._import_folder_action())
        lib_header.addWidget(self.btn_import_folder)

        self.btn_new_folder = QToolButton(self.bottom_widget)
        self.btn_new_folder.setIcon(IconFactory.get_icon("folder-plus", 14))
        self.btn_new_folder.setFixedSize(26, 26)
        self.btn_new_folder.setToolTip(tr("palette.new_folder_tooltip"))
        self.btn_new_folder.setStyleSheet(self._button_style())
        self.btn_new_folder.clicked.connect(lambda: self._create_folder_action())
        lib_header.addWidget(self.btn_new_folder)

        self.btn_rename = QToolButton(self.bottom_widget)
        self.btn_rename.setIcon(IconFactory.get_icon("pencil", 14))
        self.btn_rename.setFixedSize(26, 26)
        self.btn_rename.setToolTip(tr("palette.rename_tooltip"))
        self.btn_rename.setStyleSheet(self._button_style())
        self.btn_rename.clicked.connect(self._rename_action)
        lib_header.addWidget(self.btn_rename)

        self.btn_delete = QToolButton(self.bottom_widget)
        self.btn_delete.setIcon(IconFactory.get_icon("trash", 14))
        self.btn_delete.setFixedSize(26, 26)
        self.btn_delete.setToolTip(tr("palette.delete_tooltip"))
        self.btn_delete.setStyleSheet(self._button_style())
        self.btn_delete.clicked.connect(self._delete_action)
        lib_header.addWidget(self.btn_delete)

        self.btn_settings = QToolButton(self.bottom_widget)
        self.btn_settings.setIcon(IconFactory.get_icon("adjustments", 14))
        self.btn_settings.setFixedSize(26, 26)
        self.btn_settings.setToolTip(tr("palette.settings_tooltip"))
        self.btn_settings.setStyleSheet(self._button_style())
        self.btn_settings.clicked.connect(self._open_global_settings_dialog)
        lib_header.addWidget(self.btn_settings)

        bottom_layout.addLayout(lib_header)
        self.txt_library_search = QLineEdit(self.bottom_widget)
        self.txt_library_search.setPlaceholderText(tr("palette.search_placeholder"))
        self.txt_library_search.setClearButtonEnabled(True)
        self.txt_library_search.setMinimumWidth(0)
        self.txt_library_search.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.library_search_timer = QTimer(self)
        self.library_search_timer.setSingleShot(True)
        self.library_search_timer.setInterval(120)
        self.library_search_timer.timeout.connect(self._apply_library_filter)
        self.txt_library_search.textChanged.connect(self._on_library_search_text_changed)
        bottom_layout.addWidget(self.txt_library_search)

        self.lbl_search_results = QLabel(self.bottom_widget)
        self.lbl_search_results.setStyleSheet("color: #9ca3af; font-size: 11px; padding: 0px 2px;")
        self.lbl_search_results.setVisible(False)
        bottom_layout.addWidget(self.lbl_search_results)

        # Compact Library Controls: View Mode (List / Compact / Grid), Sort, Filter (All / Fav / Recent)
        self._library_view_mode: str = "list"
        self._library_sort_mode: str = "name"
        self._library_filter_mode: str = "all"
        self._grid_folder: str = ""
        self._favorite_asset_ids: Set[str] = set()
        self._recent_asset_ids: List[str] = []
        self._grid_thumb_cache: Dict[Tuple[str, int], QIcon] = {}
        self._load_library_prefs()

        lib_ctrl = ResponsiveFlowLayout()
        lib_ctrl.setContentsMargins(0, 0, 0, 0)
        lib_ctrl.setSpacing(3)

        self.btn_view_list = QToolButton(self.bottom_widget)
        self.btn_view_list.setIcon(IconFactory.get_icon("layers", 14))
        self.btn_view_list.setCheckable(True)
        self.btn_view_list.setChecked(True)
        self.btn_view_list.setFixedSize(24, 22)
        self.btn_view_list.setToolTip(tr("palette.view_list"))
        self.btn_view_list.clicked.connect(lambda: self.set_library_view_mode("list"))
        lib_ctrl.addWidget(self.btn_view_list)

        self.btn_view_compact = QToolButton(self.bottom_widget)
        self.btn_view_compact.setIcon(IconFactory.get_icon("layout", 14))
        self.btn_view_compact.setCheckable(True)
        self.btn_view_compact.setFixedSize(24, 22)
        self.btn_view_compact.setToolTip(tr("palette.view_compact"))
        self.btn_view_compact.clicked.connect(lambda: self.set_library_view_mode("compact"))
        lib_ctrl.addWidget(self.btn_view_compact)

        self.btn_view_grid = QToolButton(self.bottom_widget)
        self.btn_view_grid.setIcon(IconFactory.get_icon("grid", 14))
        self.btn_view_grid.setCheckable(True)
        self.btn_view_grid.setFixedSize(24, 22)
        self.btn_view_grid.setToolTip(tr("palette.view_grid"))
        self.btn_view_grid.clicked.connect(lambda: self.set_library_view_mode("grid"))
        lib_ctrl.addWidget(self.btn_view_grid)

        self.combo_lib_sort = QComboBox(self.bottom_widget)
        self.combo_lib_sort.setFixedHeight(22)
        self.combo_lib_sort.setMinimumWidth(0)
        self.combo_lib_sort.setMinimumContentsLength(4)
        self.combo_lib_sort.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.combo_lib_sort.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        for label_key, sort_id in (
            ("palette.sort_name", "name"),
            ("palette.sort_custom", "custom"),
            ("palette.sort_tile_size", "tile_size"),
            ("palette.sort_recent", "recent"),
        ):
            self.combo_lib_sort.addItem(tr(label_key), sort_id)
        sort_idx = self.combo_lib_sort.findData(self._library_sort_mode)
        if sort_idx >= 0:
            self.combo_lib_sort.blockSignals(True)
            self.combo_lib_sort.setCurrentIndex(sort_idx)
            self.combo_lib_sort.blockSignals(False)
        self.combo_lib_sort.currentIndexChanged.connect(self._on_library_sort_changed)
        lib_ctrl.addWidget(self.combo_lib_sort)

        self.combo_lib_filter = QComboBox(self.bottom_widget)
        self.combo_lib_filter.setFixedHeight(22)
        self.combo_lib_filter.setMinimumWidth(0)
        self.combo_lib_filter.setMinimumContentsLength(4)
        self.combo_lib_filter.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.combo_lib_filter.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        for label_key, filter_id in (
            ("palette.filter_all", "all"),
            ("palette.filter_favorites", "favorites"),
            ("palette.filter_recent", "recent"),
        ):
            self.combo_lib_filter.addItem(tr(label_key), filter_id)
        self.combo_lib_filter.currentIndexChanged.connect(self._on_library_filter_mode_changed)
        lib_ctrl.addWidget(self.combo_lib_filter)

        self.slider_thumb_size = QSlider(Qt.Orientation.Horizontal, self.bottom_widget)
        self.slider_thumb_size.setRange(36, 96)
        self.slider_thumb_size.setValue(56)
        self.slider_thumb_size.setFixedWidth(48)
        self.slider_thumb_size.setMinimumWidth(48)
        self.slider_thumb_size.setToolTip(tr("palette.thumb_size_tooltip"))
        self.slider_thumb_size.setVisible(False)
        self.slider_thumb_size.valueChanged.connect(self._on_thumb_size_changed)
        lib_ctrl.addWidget(self.slider_thumb_size)

        bottom_layout.addLayout(lib_ctrl)

        # Hierarchical Tree Widget displaying folders, subfolders and tilesets
        self.tree = TilesetTreeWidget(self, self.bottom_widget)
        self.tileset_list = self.tree
        self.tree.currentItemChanged.connect(self._on_tree_item_changed)
        self.tree.itemSelectionChanged.connect(self._on_library_selection_changed)
        self.tree.itemExpanded.connect(self._on_item_expanded)
        self.tree.itemCollapsed.connect(self._on_item_collapsed)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_tree_context_menu)
        self.tree.itemDoubleClicked.connect(self._on_tree_double_clicked)
        bottom_layout.addWidget(self.tree, 1)

        # Grid navigation breadcrumb + Thumbnail Grid View (Grid mode)
        self.grid_breadcrumb = GridBreadcrumb(self.bottom_widget)
        self.grid_breadcrumb.set_root(tr("grid.root_library"), "")
        self.grid_breadcrumb.pathRequested.connect(self._on_grid_breadcrumb_requested)
        self.grid_breadcrumb.setVisible(False)
        bottom_layout.addWidget(self.grid_breadcrumb)

        self.grid_list = FolderGridList(self.bottom_widget)
        self.grid_list.configure_drop(
            default_target=lambda: self._grid_folder,
            can_drop=self._grid_can_drop_library,
            perform_drop=self._grid_perform_library_drop,
            drag_provider=self._grid_drag_payload,
            drag_cleanup=self._grid_drag_cleanup,
            can_drop_between=self._grid_can_reorder_library,
            perform_drop_between=self._grid_perform_reorder_library,
            between_center_after=self._grid_between_center_after_library,
        )
        self.grid_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.grid_list.customContextMenuRequested.connect(self._on_grid_context_menu)
        self.grid_list.setMinimumWidth(0)
        self.grid_list.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding
        )
        self.grid_list.setVisible(False)
        self.grid_list.itemClicked.connect(self._on_grid_item_clicked)
        self.grid_list.itemDoubleClicked.connect(self._on_grid_item_double_clicked)
        bottom_layout.addWidget(self.grid_list, 1)

        # Empty search/filter state overlay
        self.library_empty_widget = QWidget(self.bottom_widget)
        empty_layout = QVBoxLayout(self.library_empty_widget)
        empty_layout.setContentsMargins(12, 20, 12, 20)
        empty_layout.setSpacing(8)
        empty_layout.addStretch(1)
        self.lbl_library_empty = QLabel(self.library_empty_widget)
        self.lbl_library_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_library_empty.setWordWrap(True)
        self.lbl_library_empty.setStyleSheet("color: #9ca3af; font-size: 12px;")
        empty_layout.addWidget(self.lbl_library_empty)
        self.btn_clear_search = QPushButton(tr("palette.search_clear"), self.library_empty_widget)
        self.btn_clear_search.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_search.setFixedHeight(26)
        self.btn_clear_search.clicked.connect(self._clear_library_search_and_filter)
        empty_layout.addWidget(self.btn_clear_search, 0, Qt.AlignmentFlag.AlignCenter)
        empty_layout.addStretch(1)
        self.library_empty_widget.setVisible(False)
        bottom_layout.addWidget(self.library_empty_widget, 1)

        if self.standalone:
            self.splitter.addWidget(self.bottom_widget)
            # Splitter proportion defaults (top gets ~70%, bottom gets ~30%)
            self.splitter.setStretchFactor(0, 7)
            self.splitter.setStretchFactor(1, 3)
            self.splitter.splitterMoved.connect(lambda pos, index: self.save_splitter_state())
            main_layout.addWidget(self.splitter)
        else:
            self.splitter.addWidget(QWidget())
            self.splitter.addWidget(QWidget())
            main_layout.addWidget(self.splitter)
            self.hide()

    @staticmethod
    def _button_style() -> str:
        return """
            QToolButton {
                background: #27272a;
                color: #e4e4e7;
                border: 1px solid #3f3f46;
                border-radius: 4px;
                padding: 2px;
                font-size: 11px;
                font-weight: 500;
            }
            QToolButton:hover {
                background: #3f3f46;
                color: #ffffff;
                border-color: #60a5fa;
            }
            QToolButton:pressed {
                background: #1d4ed8;
                border-color: #2563eb;
            }
            QToolButton:disabled {
                color: #52525b;
                border-color: #27272a;
                background: #18181b;
            }
        """

    @staticmethod
    def _export_button_style() -> str:
        return TilesetPaletteWidget._button_style() + """
            QToolButton {
                padding-right: 10px;
            }
            QToolButton::menu-indicator {
                subcontrol-origin: padding;
                subcontrol-position: right center;
                right: 3px;
                width: 7px;
            }
        """

    def _connect_signals(self) -> None:
        self.asset_manager.assets_changed.connect(self.refresh_tilesets)
        self.asset_manager.categories_changed.connect(self.refresh_tilesets)

    def save_splitter_state(self) -> None:
        """Persists the vertical splitter state to QSettings and ConfigManager."""
        state = self.splitter.saveState()
        settings = self._settings
        settings.setValue("tileset_panel/splitter_state", state)
        if self.config_manager:
            b64 = state.toBase64().data().decode("ascii")
            ws = self.config_manager.get_window_state()
            self.config_manager.save_window_state(
                geometry_b64=ws.get("geometry", ""),
                state_b64=ws.get("state", ""),
                splitter_state_b64=b64,
            )

    def restore_splitter_state(self) -> None:
        """Restores the vertical splitter state from QSettings or ConfigManager."""
        settings = self._settings
        state = settings.value("tileset_panel/splitter_state")
        if state:
            if isinstance(state, QByteArray) and not state.isEmpty():
                self.splitter.restoreState(state)
                return
            elif isinstance(state, (bytes, bytearray)) and len(state) > 0:
                self.splitter.restoreState(state)
                return

        if self.config_manager:
            ws = self.config_manager.get_window_state()
            b64 = ws.get("splitter_state", "")
            if b64:
                qba = QByteArray.fromBase64(b64.encode("ascii"))
                if not qba.isEmpty():
                    self.splitter.restoreState(qba)
                    return

        self.splitter.setSizes([450, 160])

    def reset_splitter_sizes(self) -> None:
        """Resets splitter to default 70/30 proportion."""
        self.splitter.setSizes([450, 160])
        self.save_splitter_state()

    def _on_canvas_zoom_changed(self, z: float) -> None:
        val = int(round(z * 100))
        self.slider_zoom.blockSignals(True)
        self.slider_zoom.setValue(max(self.slider_zoom.minimum(), min(val, self.slider_zoom.maximum())))
        self.slider_zoom.blockSignals(False)

    def _get_import_config(self) -> Dict[str, Any]:
        return self.config_manager.get_import_settings()

    def _auto_save_library(self) -> bool:
        if self.config_manager:
            return self.config_manager.save_tileset_library(
                asset_manager=self.asset_manager,
                active_asset_id=self.active_asset_id,
                expanded_folders=self.expanded_folders,
            )
        return False

    @staticmethod
    def _remap_folder_path(path: str, mapping: Dict[str, str]) -> str:
        for old, new in mapping.items():
            if path == old or path.startswith(old + "/"):
                return new + path[len(old):]
        return path

    def _move_library_items(self, items: List[Tuple[str, str]], destination: str) -> bool:
        old_expanded = list(self.expanded_folders)

        def persist(mapping: Dict[str, str]) -> bool:
            self.expanded_folders = [
                self._remap_folder_path(path, mapping) for path in old_expanded
            ]
            return self._auto_save_library()

        try:
            mapping = self.asset_manager.move_library_items(items, destination, persist)
        except (ValueError, OSError) as exc:
            self.expanded_folders = old_expanded
            logger.warning("Library move cancelled: %s", exc)
            QMessageBox.warning(self, tr("palette.move_error_title"), str(exc))
            return False
        except Exception as exc:
            self.expanded_folders = old_expanded
            logger.exception("Unexpected library move failure")
            QMessageBox.warning(self, tr("palette.move_error_title"), str(exc))
            return False

        def remap_item(item: QTreeWidgetItem) -> None:
            if item.data(0, Qt.ItemDataRole.UserRole) == "folder":
                path = item.data(0, Qt.ItemDataRole.UserRole + 1)
                item.setData(0, Qt.ItemDataRole.UserRole + 1, self._remap_folder_path(path, mapping))
            for index in range(item.childCount()):
                remap_item(item.child(index))

        for index in range(self.tree.topLevelItemCount()):
            remap_item(self.tree.topLevelItem(index))
        self._hidden_selection = {
            (kind, self._remap_folder_path(value, mapping) if kind == "folder" else value)
            for kind, value in self._hidden_selection
        }
        self.asset_manager.categories_changed.emit()
        self.asset_manager.assets_changed.emit()
        return True

    def _is_library_search_active(self) -> bool:
        return bool(self.txt_library_search.text().strip())

    def _on_library_search_text_changed(self, text: str) -> None:
        if not text.strip():
            self.library_search_timer.stop()
            self._apply_library_filter()
        else:
            self.library_search_timer.start()

    def _clear_library_search_and_filter(self) -> None:
        self.library_search_timer.stop()
        if self.txt_library_search.text():
            self.txt_library_search.clear()
        elif self._library_filter_mode != "all":
            idx = self.combo_lib_filter.findData("all")
            if idx >= 0:
                self.combo_lib_filter.setCurrentIndex(idx)
            else:
                self._library_filter_mode = "all"
                self._apply_library_filter()

    def _on_item_expanded(self, item: QTreeWidgetItem) -> None:
        if self._is_library_search_active():
            return
        itype = item.data(0, Qt.ItemDataRole.UserRole)
        if itype == "folder":
            fpath = item.data(0, Qt.ItemDataRole.UserRole + 1)
            if fpath and fpath not in self.expanded_folders:
                self.expanded_folders.append(fpath)
                self._auto_save_library()

    def _on_item_collapsed(self, item: QTreeWidgetItem) -> None:
        if self._is_library_search_active():
            return
        itype = item.data(0, Qt.ItemDataRole.UserRole)
        if itype == "folder":
            fpath = item.data(0, Qt.ItemDataRole.UserRole + 1)
            if fpath in self.expanded_folders:
                self.expanded_folders.remove(fpath)
                self._auto_save_library()

    def _get_category_path_for_item(self, item: Optional[QTreeWidgetItem]) -> str:
        if not item:
            return ""
        itype = item.data(0, Qt.ItemDataRole.UserRole)
        if itype == "folder":
            return item.data(0, Qt.ItemDataRole.UserRole + 1) or ""
        elif itype == "tileset":
            parent = item.parent()
            if parent:
                return parent.data(0, Qt.ItemDataRole.UserRole + 1) or ""
            return ""
        return ""

    def refresh_tilesets(self) -> None:
        """Syncs tilesets and category tree into hierarchical QTreeWidget."""
        selected = {
            (item.data(0, Qt.ItemDataRole.UserRole), item.data(0, Qt.ItemDataRole.UserRole + 1))
            for item in self.tree.selected_library_items()
        } | self._hidden_selection
        scroll_val = self.tree.verticalScrollBar().value()
        current_item = self.tree.currentItem()
        current_key = (
            (current_item.data(0, Qt.ItemDataRole.UserRole),
             current_item.data(0, Qt.ItemDataRole.UserRole + 1))
            if current_item else None
        )
        had_items = self.tree.topLevelItemCount() > 0
        all_tilesets = [
            a for a in self.asset_manager.assets.values()
            if a.asset_type == AssetType.TILESET
        ]
        title_key = "palette.library_title" if self.standalone else "palette.tilesets_title"
        self.lbl_list_title.setText(tr(title_key, count=len(all_tilesets)))

        self.tree.blockSignals(True)
        self.tree.clear_drop_target()
        self.tree.clear()

        # Track which assets have been placed in tree
        placed_asset_ids: Set[str] = set()

        def _add_category_nodes(cat_node: CategoryNode, parent_item: Optional[QTreeWidgetItem]) -> None:
            if self._library_sort_mode == "custom":
                child_entries = cat_node.ordered_children()
            else:
                child_entries = sorted(cat_node.children.items(), key=lambda kv: kv[0].lower())
            for child_name, child_node in child_entries:
                folder_item = TilesetTreeItem()
                folder_item.setData(0, Qt.ItemDataRole.UserRole, "folder")
                folder_item.setData(0, Qt.ItemDataRole.UserRole + 1, child_node.path)

                # Count tilesets in this subtree
                sub_count = len(child_node.get_all_asset_ids())
                folder_item.setIcon(0, IconFactory.get_icon("folder", 16))
                folder_item.setText(0, f"{child_node.name} ({sub_count})")
                folder_item.setToolTip(
                    0, tr("palette.folder_tooltip", path=child_node.path, count=sub_count)
                )

                if parent_item:
                    parent_item.addChild(folder_item)
                else:
                    self.tree.addTopLevelItem(folder_item)

                if child_node.path in self.expanded_folders:
                    folder_item.setExpanded(True)

                # Add subcategories
                _add_category_nodes(child_node, folder_item)

                # Add tilesets in this category
                for aid in child_node.asset_ids:
                    asset = self.asset_manager.get_asset(aid)
                    if asset and asset.asset_type == AssetType.TILESET:
                        placed_asset_ids.add(asset.id)
                        t_item = self._create_tileset_tree_item(asset)
                        folder_item.addChild(t_item)

        # 1. Populate category tree
        _add_category_nodes(self.asset_manager.category_tree.root, None)

        # 2. Add root-level tilesets or any unplaced tilesets
        if self._library_sort_mode == "custom":
            root_ids = list(self.asset_manager.category_tree.root.asset_ids)
            root_ids += [a.id for a in all_tilesets if a.id not in root_ids]
            ordered_root_assets = [
                asset for aid in root_ids
                if (asset := self.asset_manager.get_asset(aid)) is not None
                and asset.id not in placed_asset_ids
            ]
        else:
            ordered_root_assets = [a for a in all_tilesets if a.id not in placed_asset_ids]
        for asset in ordered_root_assets:
            # Placed in root or its specified category
            cat_path = asset.category_path.strip("/")
            if not cat_path:
                t_item = self._create_tileset_tree_item(asset)
                self.tree.addTopLevelItem(t_item)
                placed_asset_ids.add(asset.id)
            else:
                node = self.asset_manager.category_tree.add_category_path(cat_path)
                if asset.id not in node.asset_ids:
                    node.asset_ids.append(asset.id)
                # Will be placed on next cycle or build now
                t_item = self._create_tileset_tree_item(asset)
                # Find folder item in tree
                f_item = self._find_folder_item(cat_path)
                if f_item:
                    f_item.addChild(t_item)
                else:
                    self.tree.addTopLevelItem(t_item)
                placed_asset_ids.add(asset.id)

        has_tilesets = len(all_tilesets) > 0
        self.btn_rename.setEnabled(has_tilesets or self.tree.topLevelItemCount() > 0)
        self.btn_delete.setEnabled(has_tilesets or self.tree.topLevelItemCount() > 0)
        self.btn_config.setEnabled(has_tilesets)
        self.btn_fit.setEnabled(has_tilesets)

        # Restore active asset
        active_asset = self.asset_manager.get_asset(self.active_asset_id) if self.active_asset_id else None
        if not active_asset and has_tilesets:
            active_asset = all_tilesets[0]
            self.active_asset_id = active_asset.id

        if active_asset:
            self.btn_export_zip.setEnabled(True)
            if not had_items and not selected:
                self._select_tree_item_for_asset(active_asset.id)
            self.canvas.set_asset(active_asset)
            self._update_info_label(active_asset)
            cfg = active_asset.tileset_config or TilesetConfig(tile_width=32, tile_height=32)
            self.lbl_active_title.setText(
                tr(
                    "palette.sheet_title",
                    name=active_asset.name,
                    width=cfg.tile_width,
                    height=cfg.tile_height,
                )
            )
        else:
            self.active_asset_id = None
            self.btn_export_zip.setEnabled(False)
            self.canvas.set_asset(None)
            self.lbl_active_title.setText(tr("palette.preview_empty"))
            self.lbl_info.setText(tr("palette.no_tilesets_import_hint"))

        self._update_export_zip_menu_state()

        def restore_selection(item: QTreeWidgetItem) -> None:
            key = (item.data(0, Qt.ItemDataRole.UserRole), item.data(0, Qt.ItemDataRole.UserRole + 1))
            if key in selected:
                item.setSelected(True)
            if key == current_key:
                self.tree.setCurrentItem(item, 0, QItemSelectionModel.SelectionFlag.NoUpdate)
            for index in range(item.childCount()):
                restore_selection(item.child(index))

        for index in range(self.tree.topLevelItemCount()):
            restore_selection(self.tree.topLevelItem(index))
        self.tree.blockSignals(False)
        self._apply_library_filter()
        self.tree.verticalScrollBar().setValue(scroll_val)

    def _apply_library_filter(self) -> None:
        selected = {
            (item.data(0, Qt.ItemDataRole.UserRole), item.data(0, Qt.ItemDataRole.UserRole + 1))
            for item in self.tree.selected_library_items()
        } | self._hidden_selection
        self._hidden_selection = set()
        raw_query = self.txt_library_search.text().strip()
        query = raw_query.casefold()
        filter_active = bool(query) or self._library_filter_mode != "all"

        matching_ids = {
            asset.id
            for asset in self.asset_manager.search_assets(
                query=query, asset_type=AssetType.TILESET
            )
        }
        total_tilesets = sum(
            1 for a in self.asset_manager.assets.values() if a.asset_type == AssetType.TILESET
        )
        matched_count = 0

        def filter_item(item: QTreeWidgetItem) -> bool:
            nonlocal matched_count
            item_type = item.data(0, Qt.ItemDataRole.UserRole)
            key = (item_type, item.data(0, Qt.ItemDataRole.UserRole + 1))
            if item_type == "tileset":
                asset_id = item.data(0, Qt.ItemDataRole.UserRole + 1)
                visible = (not query or asset_id in matching_ids)
                if visible and self._library_filter_mode == "favorites":
                    visible = asset_id in self._favorite_asset_ids
                elif visible and self._library_filter_mode == "recent":
                    visible = asset_id in self._recent_asset_ids
                if visible:
                    matched_count += 1
                item.setHidden(not visible)
                if key in selected:
                    if visible:
                        item.setSelected(True)
                    else:
                        self._hidden_selection.add(key)
                return visible
            child_visible = False
            for child_index in range(item.childCount()):
                child_visible = filter_item(item.child(child_index)) or child_visible
            item.setHidden(filter_active and not child_visible)
            if key in selected:
                if item.isHidden():
                    self._hidden_selection.add(key)
                else:
                    item.setSelected(True)
            if child_visible and query:
                item.setExpanded(True)
            elif not query and item_type == "folder":
                fpath = item.data(0, Qt.ItemDataRole.UserRole + 1)
                item.setExpanded(bool(fpath and fpath in self.expanded_folders))
            return child_visible

        self.tree.blockSignals(True)
        for index in range(self.tree.topLevelItemCount()):
            filter_item(self.tree.topLevelItem(index))
        self.tree.blockSignals(False)

        if self._library_view_mode == "grid":
            self._populate_grid_view()

        if filter_active:
            self.lbl_search_results.setText(
                tr("palette.search_results_count", found=matched_count, total=total_tilesets)
            )
            self.lbl_search_results.setVisible(True)
        else:
            self.lbl_search_results.setVisible(False)

        show_empty = filter_active and total_tilesets > 0 and matched_count == 0
        self._library_showing_empty = show_empty
        if show_empty:
            if raw_query:
                self.lbl_library_empty.setText(
                    tr("palette.search_no_results", query=raw_query)
                )
            else:
                self.lbl_library_empty.setText(tr("palette.filter_no_results"))
            self.library_empty_widget.setVisible(True)
            self.tree.setVisible(False)
            self.grid_list.setVisible(False)
            self.grid_breadcrumb.setVisible(False)
        else:
            self.library_empty_widget.setVisible(False)
            is_grid = self._library_view_mode == "grid"
            self.tree.setVisible(not is_grid)
            self.grid_list.setVisible(is_grid)
            self.grid_breadcrumb.setVisible(is_grid and not filter_active)

    def _on_library_selection_changed(self) -> None:
        modifiers = QApplication.keyboardModifiers()
        if not modifiers & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier):
            self._hidden_selection.clear()

    def _create_tileset_tree_item(self, asset: Asset) -> TilesetTreeItem:
        cfg = asset.tileset_config or TilesetConfig(tile_width=32, tile_height=32)
        grid = cfg.compute_grid(asset.width, asset.height)
        is_missing = not self.asset_manager.has_asset_source(asset.id)
        item = TilesetTreeItem()
        item.setData(0, Qt.ItemDataRole.UserRole, "tileset")
        item.setData(0, Qt.ItemDataRole.UserRole + 1, asset.id)
        label = f"{asset.name}  ({cfg.tile_width}×{cfg.tile_height} px | {grid['cols']}×{grid['rows']})"
        if is_missing:
            label += f" — {tr('palette.missing_file_marker')}"
        item.setText(0, label)
        tooltip = tr(
            "palette.tileset_tooltip",
            name=asset.name,
            path=asset.file_path,
            width=asset.width,
            height=asset.height,
            cols=grid["cols"],
            rows=grid["rows"],
            count=grid["total_cells"],
        )
        if is_missing:
            tooltip += f"\n{tr('palette.missing_file_hint')}"
        item.setToolTip(0, tooltip)

        thumb = self.asset_manager.get_thumbnail(asset.id, 24)
        if thumb and not thumb.isNull():
            item.setIcon(0, QIcon(thumb))
        else:
            item.setIcon(0, IconFactory.get_icon("map", 16))
        return item

    def _find_folder_item(self, path: str) -> Optional[QTreeWidgetItem]:
        def _search(item: QTreeWidgetItem) -> Optional[QTreeWidgetItem]:
            if item.data(0, Qt.ItemDataRole.UserRole) == "folder" and item.data(0, Qt.ItemDataRole.UserRole + 1) == path:
                return item
            for i in range(item.childCount()):
                res = _search(item.child(i))
                if res:
                    return res
            return None

        for idx in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(idx)
            res = _search(top)
            if res:
                return res
        return None

    def _select_tree_item_for_asset(self, asset_id: str, expand_parents: bool = False) -> None:
        def _search(item: QTreeWidgetItem) -> Optional[QTreeWidgetItem]:
            if item.data(0, Qt.ItemDataRole.UserRole) == "tileset" and item.data(0, Qt.ItemDataRole.UserRole + 1) == asset_id:
                return item
            for i in range(item.childCount()):
                res = _search(item.child(i))
                if res:
                    return res
            return None

        for idx in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(idx)
            found = _search(top)
            if found:
                if found.isSelected():
                    self.tree.setCurrentItem(found, 0, QItemSelectionModel.SelectionFlag.NoUpdate)
                else:
                    self.tree.setCurrentItem(found)
                if expand_parents:
                    p = found.parent()
                    while p:
                        p.setExpanded(True)
                        p = p.parent()
                return

    def set_active_asset(self, asset: Optional[Asset], sub_tile: Optional[SelectedSubTile] = None) -> None:
        if not asset:
            self.active_asset_id = None
            self.btn_export_zip.setEnabled(False)
            self.canvas.set_asset(None)
            self.lbl_active_title.setText(tr("palette.preview_empty"))
            self.lbl_info.setText(tr("palette.no_tilesets"))
            self._update_export_zip_menu_state()
            return

        if asset.asset_type != AssetType.TILESET:
            self.asset_manager.set_asset_type(asset.id, AssetType.TILESET)

        is_different_asset = (self.active_asset_id != asset.id)
        self.active_asset_id = asset.id
        self.btn_export_zip.setEnabled(True)

        if not asset.tileset_config:
            asset.tileset_config = TilesetConfig(tile_width=32, tile_height=32)

        cfg = asset.tileset_config
        title_text = tr(
            "palette.sheet_title",
            name=asset.name,
            width=cfg.tile_width,
            height=cfg.tile_height,
        )
        self.lbl_active_title.setText(title_text)
        self.lbl_active_title.setToolTip(f"{asset.name}\n{asset.file_path}")
        self._record_recent_asset(asset.id)

        if is_different_asset:
            prev_switching = self._switching_active_asset
            self._switching_active_asset = True
            try:
                self.canvas.set_asset(asset)
            finally:
                self._switching_active_asset = prev_switching
            current = self.tree.currentItem()
            if not current or current.data(0, Qt.ItemDataRole.UserRole + 1) != asset.id:
                self._select_tree_item_for_asset(asset.id)
            self._auto_save_library()

        if sub_tile:
            self.canvas.sel_start_col = sub_tile.col
            self.canvas.sel_start_row = sub_tile.row
            self.canvas.sel_end_col = sub_tile.col + sub_tile.cols_count - 1
            self.canvas.sel_end_row = sub_tile.row + sub_tile.rows_count - 1
            self.canvas.save_current_view_state()
        elif is_different_asset and asset.id not in self.canvas.tileset_view_states:
            self.canvas.sel_start_col = 0
            self.canvas.sel_start_row = 0
            self.canvas.sel_end_col = 0
            self.canvas.sel_end_row = 0

        self._update_info_label(asset, sub_tile)
        self._update_export_zip_menu_state()
        self.canvas.update()

    def set_selected_sub_tile(self, sub_tile: SelectedSubTile) -> None:
        """Updates tile selection on the palette canvas without touching zoom or view position."""
        if not self.canvas.current_asset or self.canvas.current_asset.id != sub_tile.asset_id:
            asset = self.asset_manager.get_asset(sub_tile.asset_id)
            if asset:
                self.set_active_asset(asset, sub_tile)
            return

        self.canvas.sel_start_col = sub_tile.col
        self.canvas.sel_start_row = sub_tile.row
        self.canvas.sel_end_col = sub_tile.col + sub_tile.cols_count - 1
        self.canvas.sel_end_row = sub_tile.row + sub_tile.rows_count - 1
        self.canvas.save_current_view_state()
        self._update_info_label(self.canvas.current_asset, sub_tile)
        self.canvas.update()

    def _on_tree_item_changed(self, current: Optional[QTreeWidgetItem], previous: Optional[QTreeWidgetItem]) -> None:
        if not current:
            return
        itype = current.data(0, Qt.ItemDataRole.UserRole)
        if itype == "tileset":
            aid = current.data(0, Qt.ItemDataRole.UserRole + 1)
            asset = self.asset_manager.get_asset(aid)
            if asset and asset.id != self.active_asset_id:
                self.set_active_asset(asset)
                self.tileset_tab_changed.emit(asset.id)
                self.tileset_selected.emit(asset.id)
        elif itype == "folder":
            fpath = current.data(0, Qt.ItemDataRole.UserRole + 1)
            if not self.active_asset_id:
                self.lbl_active_title.setText(tr("palette.folder_title", path=fpath))

    def _on_tree_double_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        itype = item.data(0, Qt.ItemDataRole.UserRole)
        if itype == "tileset":
            aid = item.data(0, Qt.ItemDataRole.UserRole + 1)
            asset = self.asset_manager.get_asset(aid)
            if asset:
                self.set_active_asset(asset)
                self._open_slicer_dialog()

    def _on_tree_context_menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        menu = QMenu(self)

        if item:
            if item.isSelected():
                self.tree.setCurrentItem(item, 0, QItemSelectionModel.SelectionFlag.NoUpdate)
            else:
                self.tree.setCurrentItem(item)
            itype = item.data(0, Qt.ItemDataRole.UserRole)
            val = item.data(0, Qt.ItemDataRole.UserRole + 1)

            if itype == "tileset":
                asset = self.asset_manager.get_asset(val)
                if asset:
                    self.set_active_asset(asset)
                    act_open = menu.addAction(
                        IconFactory.get_icon("eye", 16), tr("palette.folder_context_preview")
                    )
                    is_fav = asset.id in self._favorite_asset_ids
                    act_fav = menu.addAction(
                        IconFactory.get_icon("sparkles", 16),
                        tr("palette.unfavorite" if is_fav else "palette.favorite"),
                    )
                    act_slicer = menu.addAction(
                        IconFactory.get_icon("slicer", 16), tr("palette.folder_context_slicer")
                    )
                    act_edit_ts = menu.addAction(
                        IconFactory.get_icon("pixel-editor", 16), tr("pixel_editor.context.edit_tileset")
                    )
                    act_rename = menu.addAction(
                        IconFactory.get_icon("pencil", 16),
                        tr("palette.folder_context_rename_tileset"),
                    )
                    act_move = menu.addAction(
                        IconFactory.get_icon("folder-share", 16),
                        tr("palette.folder_context_move_tileset"),
                    )
                    menu.addSeparator()
                    act_del = menu.addAction(
                        IconFactory.get_icon("trash", 16),
                        tr("palette.folder_context_delete_tileset"),
                    )

                    action = menu.exec(self.tree.mapToGlobal(pos))
                    if action == act_open:
                        self.set_active_asset(asset)
                    elif action == act_fav:
                        self.toggle_favorite_asset(asset.id)
                    elif action == act_slicer:
                        self._open_slicer_dialog()
                    elif action == act_edit_ts:
                        self.edit_source_tiles_requested.emit(asset.id, None)
                    elif action == act_rename:
                        self._rename_action()
                    elif action == act_move:
                        self._move_tileset_dialog(asset.id)
                    elif action == act_del:
                        self._delete_action()
                    return

            elif itype == "folder":
                folder_path = val
                act_add_files = menu.addAction(
                    IconFactory.get_icon("file-plus", 16),
                    tr("palette.folder_context_add_files"),
                )
                act_import_sub = menu.addAction(
                    IconFactory.get_icon("folder", 16),
                    tr("palette.folder_context_import_folder"),
                )
                act_new_sub = menu.addAction(
                    IconFactory.get_icon("folder-plus", 16),
                    tr("palette.folder_context_new_subfolder"),
                )
                menu.addSeparator()
                act_rename_f = menu.addAction(
                    IconFactory.get_icon("pencil", 16),
                    tr("palette.folder_context_rename"),
                )
                act_del_f = menu.addAction(
                    IconFactory.get_icon("trash", 16),
                    tr("palette.folder_context_delete"),
                )

                action = menu.exec(self.tree.mapToGlobal(pos))
                if action == act_add_files:
                    self._import_files_action(target_category=folder_path)
                elif action == act_import_sub:
                    self._import_folder_action(target_category=folder_path)
                elif action == act_new_sub:
                    self._create_folder_action(parent_path=folder_path)
                elif action == act_rename_f:
                    self._rename_action()
                elif action == act_del_f:
                    self._delete_action()
                return

        # Empty space context menu
        act_add = menu.addAction(
            IconFactory.get_icon("file-plus", 16),
            tr("palette.folder_context_import_files"),
        )
        act_imp_folder = menu.addAction(
            IconFactory.get_icon("folder", 16),
            tr("palette.folder_context_import_all"),
        )
        act_folder = menu.addAction(
            IconFactory.get_icon("folder-plus", 16),
            tr("palette.folder_context_new"),
        )
        menu.addSeparator()
        act_global = menu.addAction(
            IconFactory.get_icon("adjustments", 16),
            tr("palette.folder_context_settings"),
        )

        action = menu.exec(self.tree.mapToGlobal(pos))
        if action == act_add:
            self._import_files_action()
        elif action == act_imp_folder:
            self._import_folder_action()
        elif action == act_folder:
            self._create_folder_action()
        elif action == act_global:
            self._open_global_settings_dialog()

    def _create_folder_action(self, parent_path: Optional[str] = None) -> None:
        parent_path = parent_path or ""

        prompt = (
            tr("palette.new_subfolder_prompt", parent=parent_path)
            if parent_path
            else tr("palette.new_folder_prompt")
        )
        name, ok = QInputDialog.getText(
            self,
            tr("palette.new_folder_title"),
            prompt,
            text=tr("palette.new_folder_default"),
        )
        if ok and name.strip():
            folder_name = name.strip().replace("/", "_")
            full_path = f"{parent_path}/{folder_name}" if parent_path else folder_name
            self.asset_manager.category_tree.add_category_path(full_path)
            if full_path not in self.expanded_folders:
                self.expanded_folders.append(full_path)
            self.refresh_tilesets()
            self._auto_save_library()

    def _rename_action(self) -> None:
        curr = self.tree.currentItem()
        if not curr:
            return
        itype = curr.data(0, Qt.ItemDataRole.UserRole)
        val = curr.data(0, Qt.ItemDataRole.UserRole + 1)

        if itype == "folder":
            old_path = val
            node = self.asset_manager.category_tree.get_node(old_path)
            if not node or not node.name:
                return
            new_name, ok = QInputDialog.getText(
                self,
                tr("dialog.library.rename_folder_title"),
                tr("dialog.library.rename_folder_prompt"),
                text=node.name,
            )
            if ok and new_name.strip():
                clean_name = new_name.strip().replace("/", "_")
                renamed_path = self.asset_manager.rename_category(old_path, clean_name)
                if renamed_path:
                    self.expanded_folders = [
                        p.replace(old_path, renamed_path, 1) if p.startswith(old_path) else p
                        for p in self.expanded_folders
                    ]
                    self.refresh_tilesets()
                    self._auto_save_library()

        elif itype == "tileset":
            asset = self.asset_manager.get_asset(val)
            if not asset:
                return
            new_name, ok = QInputDialog.getText(
                self,
                tr("dialog.library.rename_tileset_title"),
                tr("dialog.library.rename_tileset_prompt"),
                text=asset.name,
            )
            if ok and new_name.strip():
                self.asset_manager.rename_asset(asset.id, new_name.strip())
                self.refresh_tilesets()
                self._auto_save_library()

    def _delete_action(self) -> None:
        curr = self.tree.currentItem()
        if not curr:
            return
        itype = curr.data(0, Qt.ItemDataRole.UserRole)
        val = curr.data(0, Qt.ItemDataRole.UserRole + 1)

        if itype == "tileset":
            asset = self.asset_manager.get_asset(val)
            if not asset:
                return
            confirm = QMessageBox.question(
                self,
                tr("dialog.library.delete_tileset_title"),
                tr(
                    "dialog.library.delete_tileset_confirm",
                    name=asset.name,
                    path=asset.file_path,
                ),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if confirm == QMessageBox.StandardButton.Yes:
                self.asset_manager.remove_asset(asset.id)
                if self.active_asset_id == asset.id:
                    self.active_asset_id = None
                self.refresh_tilesets()
                self._auto_save_library()

        elif itype == "folder":
            folder_path = val
            node = self.asset_manager.category_tree.get_node(folder_path)
            if not node:
                return
            all_asset_ids = node.get_all_asset_ids()

            if len(all_asset_ids) > 0:
                msg_box = QMessageBox(self)
                msg_box.setWindowTitle(tr("dialog.library.delete_folder_title"))
                msg_box.setText(
                    tr(
                        "dialog.library.delete_folder_contents",
                        name=node.name,
                        count=len(all_asset_ids),
                    )
                )
                btn_reparent = msg_box.addButton(
                    tr("dialog.library.move_tilesets_up"), QMessageBox.ButtonRole.ActionRole
                )
                btn_delete_all = msg_box.addButton(
                    tr("dialog.library.delete_tilesets"), QMessageBox.ButtonRole.DestructiveRole
                )
                btn_cancel = msg_box.addButton(
                    tr("button.cancel"), QMessageBox.ButtonRole.RejectRole
                )
                msg_box.setDefaultButton(btn_cancel)
                msg_box.exec()

                clicked = msg_box.clickedButton()
                if clicked == btn_cancel or clicked is None:
                    return
                delete_assets = (clicked == btn_delete_all)
                self.asset_manager.delete_category(folder_path, delete_assets=delete_assets)
            else:
                confirm = QMessageBox.question(
                    self,
                    tr("dialog.library.delete_empty_title"),
                    tr("dialog.library.delete_empty_confirm", name=node.name),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if confirm != QMessageBox.StandardButton.Yes:
                    return
                self.asset_manager.delete_category(folder_path, delete_assets=False)

            if folder_path in self.expanded_folders:
                self.expanded_folders.remove(folder_path)
            self.refresh_tilesets()
            self._auto_save_library()

    def _move_tileset_dialog(self, asset_id: str) -> None:
        asset = self.asset_manager.get_asset(asset_id)
        if not asset:
            return
        root_label = tr("dialog.library.root_folder")
        paths = [root_label] + self.asset_manager.category_tree.get_all_paths()
        curr_idx = 0
        if asset.category_path in paths:
            curr_idx = paths.index(asset.category_path)

        chosen, ok = QInputDialog.getItem(
            self,
            tr("dialog.library.move_tileset_title"),
            tr("dialog.library.move_tileset_prompt", name=asset.name),
            paths,
            current=curr_idx,
            editable=False,
        )
        if ok and chosen:
            target = "" if chosen == root_label else chosen
            self._move_library_items([("tileset", asset.id)], target)

    def _import_files_action(self, target_category: Optional[str] = None) -> None:
        if target_category is None:
            curr = self.tree.currentItem()
            target_category = self._get_category_path_for_item(curr)

        files, _ = QFileDialog.getOpenFileNames(
            self,
            tr("dialog.library.select_files"),
            "",
            tr("palette.image_filter"),
        )
        if not files:
            return

        import_cfg = self._get_import_config()
        first_added_asset = None
        imported_count = 0
        dup_count = 0
        import_errors: list[str] = []

        # Single file import (can show slicer/import config if enabled)
        if len(files) == 1 and not import_cfg.get("skip_dialog_on_single", False):
            f = files[0]
            dlg = TilesetImportDialog(
                f,
                default_tile_width=import_cfg.get("default_tile_width", 32),
                default_tile_height=import_cfg.get("default_tile_height", 32),
                parent=self,
            )
            if dlg.exec():
                tile_w, tile_h = dlg.get_tile_dimensions()
                asset, is_dup, err = self.asset_manager.import_single_file(
                    f,
                    target_category_path=target_category,
                    force_asset_type=AssetType.TILESET,
                )
                if asset:
                    asset.tileset_config = TilesetConfig(
                        tile_width=tile_w,
                        tile_height=tile_h,
                        margin_x=import_cfg.get("default_margin_x", 0),
                        margin_y=import_cfg.get("default_margin_y", 0),
                        spacing_x=import_cfg.get("default_spacing_x", 0),
                        spacing_y=import_cfg.get("default_spacing_y", 0),
                        start_x=import_cfg.get("default_start_x", 0),
                        start_y=import_cfg.get("default_start_y", 0),
                    )
                    first_added_asset = asset
                    imported_count += 1
                elif is_dup:
                    dup_count += 1
                elif err:
                    import_errors.append(format_import_error(f, err))
        else:
            # Multiple files (or skip dialog): apply global settings directly without prompting!
            def_cfg = TilesetConfig(
                tile_width=import_cfg.get("default_tile_width", 32),
                tile_height=import_cfg.get("default_tile_height", 32),
                margin_x=import_cfg.get("default_margin_x", 0),
                margin_y=import_cfg.get("default_margin_y", 0),
                spacing_x=import_cfg.get("default_spacing_x", 0),
                spacing_y=import_cfg.get("default_spacing_y", 0),
                start_x=import_cfg.get("default_start_x", 0),
                start_y=import_cfg.get("default_start_y", 0),
            )
            for f in files:
                asset, is_dup, err = self.asset_manager.import_single_file(
                    f,
                    target_category_path=target_category,
                    force_asset_type=AssetType.TILESET,
                )
                if asset:
                    asset.tileset_config = TilesetConfig(
                        tile_width=def_cfg.tile_width,
                        tile_height=def_cfg.tile_height,
                        margin_x=def_cfg.margin_x,
                        margin_y=def_cfg.margin_y,
                        spacing_x=def_cfg.spacing_x,
                        spacing_y=def_cfg.spacing_y,
                        start_x=def_cfg.start_x,
                        start_y=def_cfg.start_y,
                    )
                    if not first_added_asset:
                        first_added_asset = asset
                    imported_count += 1
                elif is_dup:
                    dup_count += 1
                elif err:
                    import_errors.append(format_import_error(f, err))

        self.refresh_tilesets()
        if first_added_asset:
            self.set_active_asset(first_added_asset)
        self._auto_save_library()

        if import_errors:
            QMessageBox.warning(
                self,
                tr("palette.import_error_title"),
                "\n\n".join(import_errors),
            )
        if len(files) > 1:
            QMessageBox.information(
                self,
                tr("dialog.library.import_done_title"),
                tr(
                    "dialog.library.import_done",
                    imported=imported_count,
                    duplicates=dup_count,
                ),
            )

    def import_file_from_path(
        self,
        file_path: str,
        target_category: str = "",
        refresh: bool = True,
    ) -> None:
        """Direct file import from external drag & drop."""
        import_cfg = self._get_import_config()
        asset, is_dup, err = self.asset_manager.import_single_file(
            file_path,
            target_category_path=target_category,
            force_asset_type=AssetType.TILESET,
        )
        if err and not is_dup:
            QMessageBox.warning(
                self,
                tr("palette.import_error_title"),
                format_import_error(file_path, err),
            )
        if asset:
            asset.tileset_config = TilesetConfig(
                tile_width=import_cfg.get("default_tile_width", 32),
                tile_height=import_cfg.get("default_tile_height", 32),
                margin_x=import_cfg.get("default_margin_x", 0),
                margin_y=import_cfg.get("default_margin_y", 0),
                spacing_x=import_cfg.get("default_spacing_x", 0),
                spacing_y=import_cfg.get("default_spacing_y", 0),
                start_x=import_cfg.get("default_start_x", 0),
                start_y=import_cfg.get("default_start_y", 0),
            )
            if refresh:
                self.refresh_tilesets()
            self.set_active_asset(asset)
            if refresh:
                self._auto_save_library()

    def _import_folder_action(self, target_category: Optional[str] = None) -> None:
        target_category = target_category or ""

        folder = QFileDialog.getExistingDirectory(
            self,
            tr("dialog.library.select_folder"),
            "",
            QFileDialog.Option.ShowDirsOnly,
        )
        if not folder:
            return

        self.import_folder_from_path(folder, target_category=target_category)

    def import_folder_from_path(
        self,
        folder_path: str,
        target_category: str = "",
        show_message: bool = True,
        refresh: bool = True,
    ) -> None:
        """Recursive folder import mirroring directory structure."""
        import_cfg = self._get_import_config()
        default_config = TilesetConfig(
            tile_width=import_cfg.get("default_tile_width", 32),
            tile_height=import_cfg.get("default_tile_height", 32),
            margin_x=import_cfg.get("default_margin_x", 0),
            margin_y=import_cfg.get("default_margin_y", 0),
            spacing_x=import_cfg.get("default_spacing_x", 0),
            spacing_y=import_cfg.get("default_spacing_y", 0),
            start_x=import_cfg.get("default_start_x", 0),
            start_y=import_cfg.get("default_start_y", 0),
        )

        res = self.asset_manager.import_folder(
            folder_path,
            target_category_path=target_category,
            force_asset_type=AssetType.TILESET,
            default_tileset_config=default_config,
        )

        # Preserve existing folder expansion state; newly imported folders start collapsed by default.
        if refresh:
            self.refresh_tilesets()

        if res["imported"]:
            self.set_active_asset(res["imported"][0])

        if refresh:
            self._auto_save_library()

        error_count = res.get("error_count", len(res.get("errors", [])))
        if show_message:
            QMessageBox.information(
                self,
                tr("dialog.library.import_folder_done_title"),
                tr(
                    "dialog.library.import_folder_done",
                    folder=os.path.basename(folder_path),
                    imported=res.get("imported_count", 0),
                    skipped=res.get("skipped_count", 0),
                    duplicates=res.get("duplicates_count", 0),
                    errors=error_count,
                ),
            )

    def _open_global_settings_dialog(self) -> None:
        dlg = GlobalImportSettingsDialog(self.config_manager, self)
        dlg.exec()

    def set_brush_transform(
        self, flip_h: bool = False, flip_v: bool = False, rotation: int = 0
    ) -> None:
        """Updates the active-brush thumbnail preview transform without altering the source tileset sheet."""
        self._brush_flip_h = bool(flip_h)
        self._brush_flip_v = bool(flip_v)
        self._brush_rotation = int(round(rotation / 90.0) * 90) % 360
        if self.canvas.current_asset is not None:
            self._render_thumb(self.canvas.current_asset, self._last_thumb_sub_tile)

    def _render_thumb(self, asset: Optional[Asset], sub_tile: Optional[SelectedSubTile] = None) -> None:
        if not hasattr(self, "preview_thumb"):
            return
        self._last_thumb_sub_tile = sub_tile
        thumb = QPixmap(32, 32)
        thumb.fill(QColor("#18181b"))
        p = QPainter(thumb)
        for y in range(0, 32, 4):
            for x in range(0, 32, 4):
                col = QColor("#222226") if ((x // 4 + y // 4) % 2 == 0) else QColor("#18181c")
                p.fillRect(x, y, 4, 4, col)

        if asset and sub_tile:
            full_pix = self.asset_manager.get_pixmap(asset.id)
            if full_pix and not full_pix.isNull():
                cropped = full_pix.copy(sub_tile.sub_x, sub_tile.sub_y, sub_tile.sub_w, sub_tile.sub_h)
                if self._brush_flip_h or self._brush_flip_v or self._brush_rotation:
                    t = QTransform()
                    if self._brush_rotation:
                        t.rotate(self._brush_rotation)
                    t.scale(-1 if self._brush_flip_h else 1, -1 if self._brush_flip_v else 1)
                    cropped = cropped.transformed(t, Qt.TransformationMode.FastTransformation)
                scaled = cropped.scaled(
                    26,
                    26,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.FastTransformation,
                )
                ox = (32 - scaled.width()) // 2
                oy = (32 - scaled.height()) // 2
                p.drawPixmap(ox, oy, scaled)
                p.setPen(QColor(get_canvas_theme_colors().get("selection_border", "#9be36a")))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(ox - 1, oy - 1, scaled.width() + 1, scaled.height() + 1)
        p.end()
        self.preview_thumb.setPixmap(thumb)

    def _update_info_label(self, asset: Asset, sub_tile: Optional[SelectedSubTile] = None) -> None:
        cfg = asset.tileset_config or TilesetConfig(tile_width=32, tile_height=32)
        grid = cfg.compute_grid(asset.width, asset.height)
        if sub_tile:
            if sub_tile.is_multi_tile():
                info = tr(
                    "palette.selected_tiles_info",
                    cols=sub_tile.cols_count,
                    rows=sub_tile.rows_count,
                    width=sub_tile.sub_w,
                    height=sub_tile.sub_h,
                    col=sub_tile.col,
                    row=sub_tile.row,
                )
            else:
                idx = sub_tile.row * grid["cols"] + sub_tile.col + 1
                info = tr(
                    "palette.selected_tile_info",
                    col=sub_tile.col,
                    row=sub_tile.row,
                    index=idx,
                    count=grid["total_cells"],
                    width=cfg.tile_width,
                    height=cfg.tile_height,
                )
        else:
            info = tr(
                "palette.grid_info",
                cols=grid["cols"],
                rows=grid["rows"],
                count=grid["total_cells"],
                width=cfg.tile_width,
                height=cfg.tile_height,
            )

        if grid["has_incomplete_edges"]:
            rem_info = []
            if grid["remainder_x"] > 0:
                rem_info.append(tr("palette.remainder_x", size=grid["remainder_x"]))
            if grid["remainder_y"] > 0:
                rem_info.append(tr("palette.remainder_y", size=grid["remainder_y"]))
            info += f" ({', '.join(rem_info)})"

        if not self.asset_manager.has_asset_source(asset.id):
            info += f" — {tr('palette.missing_file_marker')}: {tr('palette.missing_file_hint')}"

        self.lbl_info.setText(info)
        self._render_thumb(asset, sub_tile)

    def _on_selection_changed(self, sub_tile: SelectedSubTile) -> None:
        if not self._switching_active_asset and self.selected_autotile_id:
            self.selected_autotile_id = None
            if self.paths_panel is not None:
                self.paths_panel.set_active_path(None)
        if self.canvas.current_asset:
            self._update_info_label(self.canvas.current_asset, sub_tile)
        self._update_export_zip_menu_state()

    def _open_slicer_dialog(self) -> None:
        if not self.canvas.current_asset:
            return
        dlg = TilesetSlicerDialog(self.canvas.current_asset, self.asset_manager, self)
        if dlg.exec():
            self._update_info_label(self.canvas.current_asset)
            self.refresh_tilesets()
            self.canvas.update()
            self._auto_save_library()

    def _fit_to_view(self) -> None:
        self.canvas.fit_to_view()

    def _update_export_zip_menu_state(self) -> None:
        if not hasattr(self, "act_export_selected_tiles"):
            return
        has_asset = self.canvas.current_asset is not None
        self.act_export_all_tiles.setEnabled(has_asset)
        count = self.canvas.get_selected_cell_count() if has_asset else 0
        self.act_export_selected_tiles.setEnabled(has_asset and count > 0)
        if count > 0:
            self.act_export_selected_tiles.setText(
                tr("palette.export_zip_selected_count", count=count)
            )
        else:
            self.act_export_selected_tiles.setText(tr("palette.export_zip_selected"))

    def _export_tileset_zip_action(self, selected_only: bool = False) -> None:
        asset = self.canvas.current_asset
        if not asset:
            return
        if self._export_worker is not None and self._export_worker.isRunning():
            return

        selected_cells: Optional[List[Tuple[int, int]]] = None
        if selected_only:
            selected_cells = self.canvas.get_selected_cells()
            if not selected_cells:
                return

        from .dialogs.export_selected_tiles_dialog import ExportSelectedTilesDialog
        dlg = ExportSelectedTilesDialog.for_tileset(
            asset,
            selected_cells=selected_cells,
            parent=self,
        )
        if dlg.exec() and dlg.last_result is not None and not dlg.last_result.cancelled:
            res = dlg.last_result
            if res.export_mode == "single_image":
                QMessageBox.information(
                    self,
                    tr("dialog.export_selected_tiles.title"),
                    tr(
                        "dialog.export_selected_tiles.done_single",
                        width=res.output_width,
                        height=res.output_height,
                        path=res.output_path,
                    ),
                )
            else:
                QMessageBox.information(
                    self,
                    tr("dialog.tileset_export.done_title"),
                    tr(
                        "dialog.tileset_export.done_message",
                        exported=res.exported_count,
                        path=res.output_path,
                        skipped=res.skipped_empty_count,
                    ),
                )

    def _start_tileset_zip_export(
        self,
        asset: Asset,
        save_path: str,
        *,
        selected_cells: Optional[List[Tuple[int, int]]] = None,
        include_empty: bool = False,
    ) -> None:
        self._exporting_tileset_name = asset.name

        progress = QProgressDialog(
            tr(
                "dialog.tileset_export.progress_label",
                name=asset.name,
                current=0,
                total=0,
            ),
            tr("button.cancel"),
            0,
            0,
            self,
        )
        progress.setWindowTitle(tr("dialog.tileset_export.progress_title"))
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(150)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        self._export_progress_dialog = progress

        worker = TilesetZipExportWorker(
            source_path=asset.file_path,
            tileset_name=asset.name,
            tileset_config=asset.tileset_config,
            output_zip_path=save_path,
            selected_cells=selected_cells,
            include_empty=include_empty,
            parent=self,
        )
        self._export_worker = worker
        self.btn_export_zip.setEnabled(False)

        progress.canceled.connect(worker.request_cancel)
        worker.progress.connect(self._on_tileset_zip_export_progress)
        worker.export_finished.connect(self._on_tileset_zip_export_finished)
        worker.export_failed.connect(self._on_tileset_zip_export_failed)
        worker.finished.connect(self._cleanup_tileset_zip_export_worker)
        worker.start()

    def _on_tileset_zip_export_progress(self, current: int, total: int) -> None:
        dlg = self._export_progress_dialog
        if not dlg:
            return
        if dlg.maximum() != total:
            dlg.setMaximum(total)
        dlg.setValue(current)
        dlg.setLabelText(
            tr(
                "dialog.tileset_export.progress_label",
                name=self._exporting_tileset_name,
                current=current,
                total=total,
            )
        )

    def _close_export_progress_dialog(self) -> None:
        dlg = self._export_progress_dialog
        self._export_progress_dialog = None
        if dlg is not None:
            dlg.close()
            dlg.deleteLater()

    def _on_tileset_zip_export_finished(self, result: TilesetExportResult) -> None:
        self._close_export_progress_dialog()
        if result.cancelled:
            return
        if result.exported_count == 0:
            QMessageBox.information(
                self,
                tr("dialog.tileset_export.done_title"),
                tr(
                    "dialog.tileset_export.empty_message",
                    total=result.total_cells,
                    path=result.output_path,
                ),
            )
            return
        QMessageBox.information(
            self,
            tr("dialog.tileset_export.done_title"),
            tr(
                "dialog.tileset_export.done_message",
                exported=result.exported_count,
                skipped=result.skipped_empty_count,
                path=result.output_path,
            ),
        )

    def _on_tileset_zip_export_failed(self, error_message: str) -> None:
        self._close_export_progress_dialog()
        QMessageBox.critical(
            self,
            tr("dialog.tileset_export.error_title"),
            tr("dialog.tileset_export.error_message", error=error_message),
        )

    def _cleanup_tileset_zip_export_worker(self) -> None:
        worker = self._export_worker
        self._export_worker = None
        self.btn_export_zip.setEnabled(self.canvas.current_asset is not None)
        if worker is not None:
            worker.deleteLater()

    # --------------------------------------------------------------------------
    # RPG MAKER AUTOTILES INTEGRATION (DELEGATED TO INDEPENDENT PATHS PANEL)
    # --------------------------------------------------------------------------
    def refresh_autotiles(self) -> None:
        """Refreshes the dedicated PathsPanel when attached."""
        if self.paths_panel is not None and hasattr(self.paths_panel, "refresh"):
            self.paths_panel.refresh()

    def _select_autotile(self, autotile: RPGAutotile) -> None:
        self.selected_autotile_id = autotile.id
        if self.asset_manager and hasattr(self.asset_manager, "register_rpg_autotile"):
            self.asset_manager.register_rpg_autotile(autotile)
        if self.paths_panel is not None and hasattr(self.paths_panel, "set_active_path"):
            self.paths_panel.set_active_path(autotile.id)

        selected = SelectedAutotile(autotile)
        self.asset_manager.selected_item = selected
        self.asset_manager.asset_selected.emit(selected)

        # Update preview thumbnail and info label
        self.preview_thumb.setPixmap(autotile.get_preview_pixmap(24))
        self.lbl_info.setText(
            tr("palette.autotile_selected_info", name=autotile.name, terrain=autotile.terrain_type)
        )
        if hasattr(self.canvas, "deselect"):
            self.canvas.deselect()
        self._update_export_zip_menu_state()

    def _open_autotile_import_dialog(self) -> None:
        win = self.window()
        if hasattr(win, "open_path_generator_dialog") and win is not self:
            win.open_path_generator_dialog()
            return

        engine = getattr(self, "autotile_engine", None)
        if not engine:
            if hasattr(self.parent(), "autotile_engine"):
                engine = self.parent().autotile_engine
            else:
                from ..core.autotile_engine import AutoTileEngine
                engine = AutoTileEngine()
                self.autotile_engine = engine

        initial_asset_id = self.canvas.current_asset.id if self.canvas.current_asset else None
        from .dialogs.path_generator_dialog import PathGeneratorDialog
        dlg = PathGeneratorDialog(
            engine,
            self.asset_manager,
            self,
            initial_asset_id=initial_asset_id,
            initial_col=getattr(self.canvas, "sel_start_col", 0),
            initial_row=getattr(self.canvas, "sel_start_row", 0),
        )
        if dlg.exec():
            self.refresh_autotiles()
            active_at = engine.get_active_rpg_autotile()
            if active_at:
                self._select_autotile(active_at)

    # --------------------------------------------------------------------------
    # ENHANCED LIBRARY: VIEW MODES, SORTING, FAVORITES & RECENT
    # --------------------------------------------------------------------------
    def _load_library_prefs(self) -> None:
        settings = self._settings
        favs = settings.value("library/favorites", [])
        if isinstance(favs, list):
            self._favorite_asset_ids = {str(x) for x in favs if x}
        rec = settings.value("library/recent", [])
        if isinstance(rec, list):
            self._recent_asset_ids = [str(x) for x in rec if x][:25]
        sort_mode = str(settings.value("library/sort_mode", "name") or "name")
        if sort_mode not in ("name", "custom", "tile_size", "recent"):
            sort_mode = "name"
        self._library_sort_mode = sort_mode

    def _save_library_prefs(self) -> None:
        settings = self._settings
        settings.setValue("library/favorites", sorted(self._favorite_asset_ids))
        settings.setValue("library/recent", self._recent_asset_ids[:25])
        settings.setValue("library/sort_mode", self._library_sort_mode)

    def toggle_favorite_asset(self, asset_id: str) -> bool:
        if asset_id in self._favorite_asset_ids:
            self._favorite_asset_ids.remove(asset_id)
            is_fav = False
        else:
            self._favorite_asset_ids.add(asset_id)
            is_fav = True
        self._save_library_prefs()
        self._apply_library_filter()
        return is_fav

    def _record_recent_asset(self, asset_id: str) -> None:
        if not asset_id:
            return
        if asset_id in self._recent_asset_ids:
            self._recent_asset_ids.remove(asset_id)
        self._recent_asset_ids.insert(0, asset_id)
        self._recent_asset_ids = self._recent_asset_ids[:25]
        self._save_library_prefs()

    def set_library_view_mode(self, mode: str) -> None:
        if mode not in ("list", "compact", "grid"):
            mode = "list"
        previous = self._library_view_mode
        if mode == "grid" and previous != "grid":
            for item in self.tree.selected_library_items():
                key = self.tree._item_key(item)
                if key is not None:
                    self._hidden_selection.add(key)
        elif mode != "grid" and previous == "grid":
            grid_keys = {
                ("tileset", str(item.data(Qt.ItemDataRole.UserRole)))
                for item in self.grid_list.selectedItems()
                if item.data(Qt.ItemDataRole.UserRole)
                and grid_item_kind(item) != GRID_KIND_FOLDER
            }
            if grid_keys:
                self._hidden_selection = grid_keys
            if self._grid_folder:
                expanded = list(self.expanded_folders)
                for ancestor in folder_ancestors(self._grid_folder):
                    if ancestor not in expanded:
                        expanded.append(ancestor)
                self.expanded_folders = expanded
            self.tree.blockSignals(True)
            self.tree.clearSelection()
            self.tree.blockSignals(False)
            self._library_view_mode = mode
            self.refresh_tilesets()
        self._library_view_mode = mode
        self.btn_view_list.setChecked(mode == "list")
        self.btn_view_compact.setChecked(mode == "compact")
        self.btn_view_grid.setChecked(mode == "grid")
        is_grid = (mode == "grid")
        if self._library_showing_empty:
            self.tree.setVisible(False)
            self.grid_list.setVisible(False)
            self.grid_breadcrumb.setVisible(False)
            self.library_empty_widget.setVisible(True)
        else:
            self.tree.setVisible(not is_grid)
            self.grid_list.setVisible(is_grid)
            self.library_empty_widget.setVisible(False)
            filter_active = bool(self.txt_library_search.text().strip()) or self._library_filter_mode != "all"
            self.grid_breadcrumb.setVisible(is_grid and not filter_active)
        self.slider_thumb_size.setVisible(is_grid)
        if mode == "compact":
            self.tree.setIconSize(QSize(14, 14))
            self.tree.setIndentation(12)
        elif mode == "list":
            self.tree.setIconSize(QSize(24, 24))
            self.tree.setIndentation(18)
        elif is_grid:
            self._populate_grid_view()

    def _retranslate_library_sort_combo(self) -> None:
        if not hasattr(self, "combo_lib_sort"):
            return
        for label_key, sort_id in (
            ("palette.sort_name", "name"),
            ("palette.sort_custom", "custom"),
            ("palette.sort_tile_size", "tile_size"),
            ("palette.sort_recent", "recent"),
        ):
            index = self.combo_lib_sort.findData(sort_id)
            if index >= 0:
                self.combo_lib_sort.setItemText(index, tr(label_key))

    def _on_library_sort_changed(self, _index: int) -> None:
        self._library_sort_mode = self.combo_lib_sort.currentData() or "name"
        self._save_library_prefs()
        if self._library_sort_mode == "custom":
            self.refresh_tilesets()
            return
        if self._library_sort_mode == "name":
            self.tree.sortItems(0, Qt.SortOrder.AscendingOrder)
        if self._library_view_mode == "grid":
            self._populate_grid_view()

    def _activate_custom_sort_mode(self) -> None:
        """Switch the Sort control to manual order without triggering a rebuild."""
        if self._library_sort_mode == "custom":
            return
        self._library_sort_mode = "custom"
        idx = self.combo_lib_sort.findData("custom")
        if idx >= 0:
            self.combo_lib_sort.blockSignals(True)
            self.combo_lib_sort.setCurrentIndex(idx)
            self.combo_lib_sort.blockSignals(False)
        self._save_library_prefs()

    def _on_library_filter_mode_changed(self, _index: int) -> None:
        self._library_filter_mode = self.combo_lib_filter.currentData() or "all"
        self._apply_library_filter()

    def _on_thumb_size_changed(self, size: int) -> None:
        configure_grid_metrics(self.grid_list, size)
        if self._library_view_mode == "grid":
            self._populate_grid_view()

    def _sort_library_assets(self, assets: List[Asset]) -> List[Asset]:
        if self._library_sort_mode == "tile_size":
            assets.sort(
                key=lambda a: (
                    (a.tileset_config.tile_width if a.tileset_config else 32)
                    * (a.tileset_config.tile_height if a.tileset_config else 32),
                    a.name.casefold(),
                )
            )
        elif self._library_sort_mode == "recent":
            order = {aid: idx for idx, aid in enumerate(self._recent_asset_ids)}
            assets.sort(key=lambda a: (order.get(a.id, 9999), a.name.casefold()))
        elif self._library_sort_mode == "custom":
            ranks = self.asset_manager.custom_asset_rank_map()
            assets.sort(
                key=lambda a: (
                    ranks.get(a.id, 10**9),
                    manual_order_key(0, a.name),
                )
            )
        else:
            assets.sort(key=lambda a: a.name.casefold())
        return assets

    def _sorted_filtered_tilesets(self) -> List[Asset]:
        query = self.txt_library_search.text().strip().casefold()
        assets = self.asset_manager.search_assets(query=query, asset_type=AssetType.TILESET)
        if self._library_filter_mode == "favorites":
            assets = [a for a in assets if a.id in self._favorite_asset_ids]
        elif self._library_filter_mode == "recent":
            rec_set = set(self._recent_asset_ids)
            assets = [a for a in assets if a.id in rec_set]
        return self._sort_library_assets(assets)

    def _full_sibling_asset_ids(self, folder_path: str) -> List[str]:
        clean = normalize_folder_path(folder_path)
        node = self.asset_manager.category_tree.get_node(clean)
        if node is None:
            return []
        if self._library_sort_mode == "custom":
            return list(node.asset_ids)
        tilesets = [
            asset for asset in self.asset_manager.assets.values()
            if asset.id in set(node.asset_ids)
            and asset.asset_type == AssetType.TILESET
            and normalize_folder_path(asset.category_path) == clean
        ]
        ordered = [a.id for a in self._sort_library_assets(tilesets)]
        for aid in node.asset_ids:
            if aid not in ordered:
                ordered.append(aid)
        return ordered

    def _full_sibling_folder_paths(self, parent_path: str) -> List[str]:
        clean = normalize_folder_path(parent_path)
        node = self.asset_manager.category_tree.get_node(clean)
        if node is None:
            return []
        if self._library_sort_mode == "custom":
            return [child.path for _name, child in node.ordered_children()]
        return [
            child.path for _name, child in sorted(
                node.children.items(), key=lambda kv: kv[0].lower()
            )
        ]

    def _reorder_library_entries(
        self,
        entries: List[Tuple[str, str]],
        target_key: Tuple[str, str],
        after: bool,
    ) -> bool:
        if not entries:
            return False
        kinds = {kind for kind, _value in entries}
        if len(kinds) != 1 or not target_key:
            return False
        kind = next(iter(kinds))
        target_kind, target_value = target_key
        if kind != target_kind:
            return False
        try:
            if kind == "folder":
                target_parent = folder_parent(target_value)
                moving_paths = [value for _k, value in entries]
                if target_value in moving_paths:
                    return False
                if any(folder_parent(value) != target_parent for value in moving_paths):
                    return False
                base_paths = self._full_sibling_folder_paths(target_parent)
                base_names = [path.rsplit("/", 1)[-1] for path in base_paths]
                moving_names = [path.rsplit("/", 1)[-1] for path in moving_paths]
                target_name = target_value.rsplit("/", 1)[-1]
                new_names = move_items_before_after(
                    base_names, moving_names, target_name, after
                )
                if not self.asset_manager.set_category_child_order(
                    target_parent, new_names, self._auto_save_library
                ):
                    return False
            elif kind == "tileset":
                target_asset = self.asset_manager.get_asset(target_value)
                if target_asset is None:
                    return False
                parent = normalize_folder_path(target_asset.category_path)
                moving_ids = [value for _k, value in entries]
                if target_value in moving_ids:
                    return False
                for aid in moving_ids:
                    asset = self.asset_manager.get_asset(aid)
                    if asset is None or normalize_folder_path(asset.category_path) != parent:
                        return False
                base_ids = self._full_sibling_asset_ids(parent)
                new_ids = move_items_before_after(
                    base_ids, moving_ids, target_value, after
                )
                if not self.asset_manager.set_category_asset_order(
                    parent, new_ids, self._auto_save_library
                ):
                    return False
            else:
                return False
        except (ValueError, OSError) as exc:
            logger.warning("Library reorder cancelled: %s", exc)
            QMessageBox.warning(self, tr("palette.move_error_title"), str(exc))
            return False
        except Exception as exc:
            logger.exception("Unexpected library reorder failure")
            QMessageBox.warning(self, tr("palette.move_error_title"), str(exc))
            return False
        self._activate_custom_sort_mode()
        self.refresh_tilesets()
        return True

    def _grid_is_filtered(self) -> bool:
        return bool(self.txt_library_search.text().strip()) or self._library_filter_mode != "all"

    def _ensure_grid_folder_valid(self) -> None:
        if not self._grid_folder:
            return
        node = self.asset_manager.category_tree.get_node(self._grid_folder)
        if node is None or node.path != self._grid_folder:
            self._grid_folder = ""

    def _library_folder_paths(self) -> List[str]:
        paths = set(self.asset_manager.category_tree.get_all_paths())
        for asset in self.asset_manager.assets.values():
            if asset.asset_type != AssetType.TILESET:
                continue
            clean = normalize_folder_path(asset.category_path)
            if clean:
                paths.update(folder_ancestors(clean))
        return sorted(paths, key=str.casefold)

    def _ordered_library_child_folders(self, parent_path: str) -> List[str]:
        clean = normalize_folder_path(parent_path)
        all_paths = self._library_folder_paths()
        default_children = direct_child_folders(clean, all_paths)
        if self._library_sort_mode != "custom":
            return default_children
        node = self.asset_manager.category_tree.get_node(clean)
        ordered: List[str] = []
        if node is not None:
            for _name, child in node.ordered_children():
                if child.path in all_paths and child.path not in ordered:
                    ordered.append(child.path)
        for child in default_children:
            if child not in ordered:
                ordered.append(child)
        return ordered

    def _library_folder_count(self, folder_path: str) -> int:
        prefix = folder_path + "/" if folder_path else ""
        count = 0
        for asset in self.asset_manager.assets.values():
            if asset.asset_type != AssetType.TILESET:
                continue
            cat = normalize_folder_path(asset.category_path)
            if cat == folder_path or (prefix and cat.startswith(prefix)):
                count += 1
        return count

    def _populate_grid_view(self) -> None:
        self._ensure_grid_folder_valid()
        size = self.slider_thumb_size.value()
        configure_grid_metrics(self.grid_list, size)
        selected_ids = {
            str(item.data(Qt.ItemDataRole.UserRole))
            for item in self.grid_list.selectedItems()
            if item.data(Qt.ItemDataRole.UserRole)
            and grid_item_kind(item) != GRID_KIND_FOLDER
        }
        selected_ids.update(
            value for kind, value in self._hidden_selection if kind == "tileset"
        )
        if self.active_asset_id:
            selected_ids.add(self.active_asset_id)

        scroll = self.grid_list.verticalScrollBar().value()
        self.grid_list.blockSignals(True)
        self.grid_list.clear()
        self.grid_breadcrumb.set_path(self._grid_folder)
        filtered = self._grid_is_filtered()

        if not filtered and self._grid_folder:
            self.grid_list.addItem(create_up_tile(folder_parent(self._grid_folder), size))

        if not filtered:
            for child_path in self._ordered_library_child_folders(self._grid_folder):
                count = self._library_folder_count(child_path)
                tile = create_folder_tile(child_path, count, size)
                self.grid_list.addItem(tile)

        assets = self._sorted_filtered_tilesets()
        if not filtered:
            assets = [
                a for a in assets
                if normalize_folder_path(a.category_path) == self._grid_folder
            ]
            if self._library_sort_mode == "custom":
                node = self.asset_manager.category_tree.get_node(self._grid_folder)
                if node is not None:
                    rank = {aid: idx for idx, aid in enumerate(node.asset_ids)}
                    assets = sorted(
                        assets,
                        key=lambda a: (rank.get(a.id, 10**9), a.name.casefold()),
                    )

        for asset in assets:
            cache_key = (asset.id, size)
            icon = self._grid_thumb_cache.get(cache_key)
            if icon is None:
                thumb = self.asset_manager.get_thumbnail(asset.id, size)
                icon = QIcon(thumb) if (thumb and not thumb.isNull()) else IconFactory.get_icon("map", min(size, 32))
                self._grid_thumb_cache[cache_key] = icon
            star = "★ " if asset.id in self._favorite_asset_ids else ""
            item = QListWidgetItem(icon, f"{star}{asset.name}")
            item.setData(Qt.ItemDataRole.UserRole, asset.id)
            mark_item_tile(item, asset.id)
            tooltip = f"{asset.name}\n{asset.file_path}"
            if not self.asset_manager.has_asset_source(asset.id):
                tooltip += f"\n{tr('palette.missing_file_hint')}"
            item.setToolTip(tooltip)
            if asset.id in selected_ids:
                item.setSelected(True)
            self.grid_list.addItem(item)
            if asset.id == self.active_asset_id:
                self.grid_list.setCurrentItem(item)
        self.grid_list.blockSignals(False)
        self.grid_list.verticalScrollBar().setValue(scroll)

    def _on_grid_item_clicked(self, item: QListWidgetItem) -> None:
        if grid_item_kind(item) == GRID_KIND_FOLDER or grid_item_kind(item) == "up":
            return
        asset_id = item.data(Qt.ItemDataRole.UserRole)
        if asset_id:
            asset = self.asset_manager.get_asset(asset_id)
            if asset:
                self.set_active_asset(asset)

    def _on_grid_item_double_clicked(self, item: QListWidgetItem) -> None:
        kind = grid_item_kind(item)
        if kind == GRID_KIND_FOLDER or kind == "up":
            self._navigate_grid_folder(grid_item_value(item) or "")
            return
        self._open_slicer_dialog()

    def _clear_library_grid_filters(self) -> None:
        self.library_search_timer.stop()
        if self.txt_library_search.text():
            self.txt_library_search.blockSignals(True)
            self.txt_library_search.clear()
            self.txt_library_search.blockSignals(False)
        if self._library_filter_mode != "all":
            self.combo_lib_filter.blockSignals(True)
            idx = self.combo_lib_filter.findData("all")
            if idx >= 0:
                self.combo_lib_filter.setCurrentIndex(idx)
            self._library_filter_mode = "all"
            self.combo_lib_filter.blockSignals(False)

    def _navigate_grid_folder(self, path: Optional[str]) -> None:
        target = normalize_folder_path(path)
        if target:
            node = self.asset_manager.category_tree.get_node(target)
            if node is None or node.path != target:
                return
        self._clear_library_grid_filters()
        self._grid_folder = target
        self._grid_thumb_cache.clear()
        self._populate_grid_view()
        self.grid_list.verticalScrollBar().setValue(0)

    def _on_grid_breadcrumb_requested(self, path: object) -> None:
        self._navigate_grid_folder(None if path is None else str(path))

    # -- Grid folder drag & drop -----------------------------------------
    def _decode_library_grid_mime(self, mime) -> List[Tuple[str, str]]:
        if mime is None or not mime.hasFormat(TilesetTreeWidget.LIBRARY_MIME):
            return []
        try:
            raw = bytes(mime.data(TilesetTreeWidget.LIBRARY_MIME))
            if not raw or raw == b"1":
                return []
            decoded = json.loads(raw.decode("utf-8"))
            return [(str(kind), str(value)) for kind, value in decoded]
        except Exception:
            return []

    def _grid_can_drop_library(self, mime, target: str) -> bool:
        items = self._decode_library_grid_mime(mime)
        if not items:
            return False
        if not all(self.tree._key_is_valid(key) for key in items):
            return False
        destination = normalize_folder_path(target)
        node = self.asset_manager.category_tree.get_node(destination)
        if destination and (node is None or node.path != destination):
            return False
        for kind, value in items:
            if kind == "folder" and folder_is_same_or_descendant(destination, value):
                return False
        return True

    def _grid_perform_library_drop(self, mime, target: str) -> bool:
        items = self._decode_library_grid_mime(mime)
        if not items:
            return False
        return self._move_library_items(items, normalize_folder_path(target))

    def _grid_can_reorder_library(self, mime, item: QListWidgetItem, after: bool) -> bool:
        entries = self._decode_library_grid_mime(mime)
        if not entries or item is None:
            return False
        kinds = {kind for kind, _value in entries}
        if len(kinds) != 1:
            return False
        kind = next(iter(kinds))
        if not all(self.tree._key_is_valid(key) for key in entries):
            return False
        item_kind = grid_item_kind(item)
        value = grid_item_value(item)
        if item_kind == GRID_KIND_FOLDER:
            if kind != "folder" or not value:
                return False
            target_path = normalize_folder_path(value)
            moving = [normalize_folder_path(v) for _k, v in entries]
            if target_path in moving:
                return False
            target_parent = folder_parent(target_path)
            return all(folder_parent(path) == target_parent for path in moving)
        if item_kind == "item":
            if kind != "tileset" or not value:
                return False
            target_asset = self.asset_manager.get_asset(value)
            if target_asset is None:
                return False
            parent = normalize_folder_path(target_asset.category_path)
            moving = [v for _k, v in entries]
            if value in moving:
                return False
            for aid in moving:
                asset = self.asset_manager.get_asset(aid)
                if asset is None or normalize_folder_path(asset.category_path) != parent:
                    return False
            return True
        return False

    def _grid_perform_reorder_library(self, mime, item: QListWidgetItem, after: bool) -> bool:
        entries = self._decode_library_grid_mime(mime)
        if not entries or item is None or not self._grid_can_reorder_library(mime, item, after):
            return False
        kind = grid_item_kind(item)
        value = grid_item_value(item) or ""
        target_key = ("folder", normalize_folder_path(value)) if kind == GRID_KIND_FOLDER else ("tileset", value)
        return self._reorder_library_entries(entries, target_key, after)

    def _grid_between_center_after_library(self, mime, item: QListWidgetItem) -> Optional[bool]:
        entries = self._decode_library_grid_mime(mime)
        if not entries or item is None:
            return None
        kind, value = entries[0]
        source_item = None
        for index in range(self.grid_list.count()):
            candidate = self.grid_list.item(index)
            if candidate is None:
                continue
            if kind == "folder" and grid_item_kind(candidate) == GRID_KIND_FOLDER and grid_item_value(candidate) == value:
                source_item = candidate
                break
            if kind == "tileset" and grid_item_kind(candidate) == "item" and grid_item_value(candidate) == value:
                source_item = candidate
                break
        if source_item is None or source_item is item:
            return None
        source_rect = self.grid_list.visualItemRect(source_item)
        target_rect = self.grid_list.visualItemRect(item)
        return (source_rect.top(), source_rect.left()) < (target_rect.top(), target_rect.left())

    def _grid_drag_payload(self):
        grid = self.grid_list
        items = list(grid.selectedItems())
        pressed = grid._pressed_item
        if pressed is not None and grid.row(pressed) >= 0 and pressed not in items:
            items = [pressed] if not pressed.isSelected() else [pressed, *items]
        entries: List[Tuple[str, str]] = []
        primary: Optional[QListWidgetItem] = None
        for item in items:
            kind = grid_item_kind(item)
            if kind == GRID_KIND_FOLDER:
                value = grid_item_value(item) or ""
                entry = ("folder", value)
            elif kind == "item":
                value = grid_item_value(item)
                entry = ("tileset", value or "")
            else:
                continue
            if entry[1] and entry not in entries and self.tree._key_is_valid(entry):
                entries.append(entry)
                if primary is None or item is pressed:
                    primary = item
        if not entries or primary is None:
            return None
        icon = primary.icon()
        if icon is None or icon.isNull():
            if grid_item_kind(primary) == GRID_KIND_FOLDER:
                icon = IconFactory.get_icon("folder", 32)
            else:
                icon = IconFactory.get_icon("map", 32)
        if grid_item_kind(primary) == GRID_KIND_FOLDER:
            title = grid_item_value(primary) or ""
            title = title.rsplit("/", 1)[-1]
        else:
            asset = self.asset_manager.get_asset(primary.data(Qt.ItemDataRole.UserRole))
            title = asset.name if asset else primary.text().lstrip("★ ")
        payload = json.dumps([[kind, value] for kind, value in entries]).encode("utf-8")
        return (icon, title, len(entries), TilesetTreeWidget.LIBRARY_MIME, payload)

    def _grid_drag_cleanup(self) -> None:
        self.grid_list.clear_drop_target()

    # -- Grid context menu ----------------------------------------------
    def _select_tree_item_for_key(self, kind: str, value: str) -> Optional[QTreeWidgetItem]:
        item = self.tree._find_item_by_key((kind, value))
        if item is not None:
            self.tree.setCurrentItem(item)
        return item

    def _on_grid_context_menu(self, pos) -> None:
        item = self.grid_list.itemAt(pos)
        menu = QMenu(self)
        if item is not None:
            kind = grid_item_kind(item)
            if kind == GRID_KIND_FOLDER:
                folder_path = grid_item_value(item) or ""
                act_open = menu.addAction(tr("grid.action.open"))
                act_files = menu.addAction(tr("palette.folder_context_add_files"))
                act_sub = menu.addAction(tr("palette.folder_context_new_subfolder"))
                menu.addSeparator()
                act_rename = menu.addAction(tr("palette.folder_context_rename"))
                act_delete = menu.addAction(tr("palette.folder_context_delete"))
                action = menu.exec(self.grid_list.viewport().mapToGlobal(pos))
                if action == act_open:
                    self._navigate_grid_folder(folder_path)
                elif action == act_files:
                    self._import_files_action(target_category=folder_path)
                elif action == act_sub:
                    self._create_folder_action(parent_path=folder_path)
                elif action == act_rename:
                    tree_item = self._select_tree_item_for_key("folder", folder_path)
                    if tree_item is not None:
                        self._rename_action()
                elif action == act_delete:
                    tree_item = self._select_tree_item_for_key("folder", folder_path)
                    if tree_item is not None:
                        self._delete_action()
                return
            if kind == "item":
                asset_id = grid_item_value(item) or ""
                act_rename = menu.addAction(tr("palette.folder_context_rename_tileset"))
                act_move = menu.addAction(tr("palette.folder_context_move_tileset"))
                menu.addSeparator()
                act_delete = menu.addAction(tr("palette.folder_context_delete_tileset"))
                action = menu.exec(self.grid_list.viewport().mapToGlobal(pos))
                if action == act_rename:
                    tree_item = self._select_tree_item_for_key("tileset", asset_id)
                    if tree_item is not None:
                        self._rename_action()
                elif action == act_move:
                    self._move_tileset_dialog(asset_id)
                elif action == act_delete:
                    tree_item = self._select_tree_item_for_key("tileset", asset_id)
                    if tree_item is not None:
                        self._delete_action()
                return
        act_add = menu.addAction(tr("palette.folder_context_import_files"))
        act_folder = menu.addAction(tr("palette.folder_context_new"))
        action = menu.exec(self.grid_list.viewport().mapToGlobal(pos))
        if action == act_add:
            self._import_files_action(target_category=self._grid_folder)
        elif action == act_folder:
            self._create_folder_action(parent_path=self._grid_folder)
