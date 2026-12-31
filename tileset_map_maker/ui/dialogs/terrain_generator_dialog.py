# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import random
from typing import Any, Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QObject, QRunnable, QSize, QThreadPool, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QColor, QImage, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStyle,
    QSplitter,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...core.autotile_engine import AutoTileEngine
from ...core.localization import get_localization, tr
from ...core.terrain_generator import TerrainApplyCommand
from ...models.project import Project
from ...models.terrain import (
    CATEGORY_FOR_TERRAIN,
    OBJECT_CATEGORIES,
    RESOURCE_CATEGORIES,
    ROUTING_GROUP_FOR_CATEGORY,
    TerrainConfig,
    TerrainGenerator,
    TerrainObject,
    TerrainResult,
    TerrainType,
    normalize_resource_entry,
)
from ..theme_manager import contrast_ratio, get_theme_manager, parse_color
from ..icons import IconFactory


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _theme_tokens() -> Dict[str, str]:
    try:
        return get_theme_manager().get_active_theme().tokens
    except Exception:
        return {}


def _theme_color(key: str, fallback: str) -> QColor:
    return parse_color(_theme_tokens().get(key, fallback), fallback)


def _category_label(category: str) -> str:
    return tr(f"dialog.terrain.category_{category}")


def _style_primary_button(button: QPushButton) -> None:
    """Themes the primary action button from central accent tokens."""
    tokens = _theme_tokens()
    accent = tokens.get("accent", "#9be36a")
    hover = tokens.get("accent_hover", accent)
    pressed = tokens.get("accent_pressed", accent)
    try:
        fg = "#ffffff" if contrast_ratio("#ffffff", accent) >= contrast_ratio("#000000", accent) else "#000000"
    except Exception:
        fg = "#ffffff"
    button.setStyleSheet(
        f"QPushButton {{ background-color: {accent}; color: {fg}; "
        f"border: 1px solid {pressed}; border-radius: 4px; padding: 5px 14px; font-weight: 600; }}"
        f"QPushButton:hover {{ background-color: {hover}; }}"
        f"QPushButton:pressed {{ background-color: {pressed}; }}"
    )


# ---------------------------------------------------------------------------
# Generation worker
# ---------------------------------------------------------------------------

class GenerationSignals(QObject):
    finished = pyqtSignal(object)
    failed = pyqtSignal(str)


class TerrainGenerationTask(QRunnable):
    def __init__(
        self,
        generator: TerrainGenerator,
        width: int,
        height: int,
        config: TerrainConfig,
        stamp_info: Optional[Dict[str, Dict[str, int]]] = None,
    ):
        super().__init__()
        self.generator = generator
        self.width = width
        self.height = height
        self.config = config
        self.stamp_info = stamp_info or {}
        self.signals = GenerationSignals()

    @pyqtSlot()
    def run(self) -> None:
        try:
            result = self.generator.generate(
                self.width, self.height, self.config, stamp_info=self.stamp_info
            )
            self.signals.finished.emit(result)
        except Exception as exc:
            self.signals.failed.emit(str(exc))


# ---------------------------------------------------------------------------
# Tile sheet grid used by the resource picker
# ---------------------------------------------------------------------------

class TileSheetGrid(QWidget):
    """Clickable tileset grid supporting single-cell toggle and rectangle drag."""

    cells_changed = pyqtSignal(set)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setMinimumHeight(220)
        self.setMouseTracking(True)
        self.image: Optional[QImage] = None
        self.asset = None
        self.cols = 0
        self.rows = 0
        self.tile_w = 32
        self.tile_h = 32
        self.margin_x = 0
        self.margin_y = 0
        self.spacing_x = 0
        self.spacing_y = 0
        self.start_x = 0
        self.start_y = 0
        self.selected: set[Tuple[int, int]] = set()
        self._drag_start: Optional[Tuple[int, int]] = None
        self._drag_current: Optional[Tuple[int, int]] = None
        self._dragging = False
        self._press_cell: Optional[Tuple[int, int]] = None

    def set_asset(self, asset: Any, image: Optional[QImage]) -> None:
        self.asset = asset
        self.image = image
        self.selected = set()
        self._drag_start = None
        self._drag_current = None
        if asset is None or image is None or image.isNull():
            self.cols = self.rows = 0
        else:
            cfg = getattr(asset, "tileset_config", None)
            if cfg is None:
                self.cols, self.rows = 1, 1
                self.tile_w, self.tile_h = image.width(), image.height()
                self.margin_x = self.margin_y = 0
                self.spacing_x = self.spacing_y = 0
                self.start_x = self.start_y = 0
            else:
                grid = cfg.compute_grid(image.width(), image.height())
                self.cols = max(1, grid["cols"])
                self.rows = max(1, grid["rows"])
                self.tile_w = max(1, cfg.tile_width)
                self.tile_h = max(1, cfg.tile_height)
                self.margin_x = max(0, cfg.margin_x)
                self.margin_y = max(0, cfg.margin_y)
                self.spacing_x = max(0, cfg.spacing_x)
                self.spacing_y = max(0, cfg.spacing_y)
                self.start_x = max(0, cfg.start_x)
                self.start_y = max(0, cfg.start_y)
        self.updateGeometry()
        self.update()

    def set_selected(self, cells: set[Tuple[int, int]]) -> None:
        self.selected = set(cells)
        self.update()

    def _display_geometry(self) -> Tuple[float, int, int]:
        if self.image is None or self.image.isNull():
            return 1.0, 0, 0
        avail_w = max(80, self.width() - 8)
        avail_h = max(120, self.height() - 8)
        scale = min(avail_w / max(1, self.image.width()), avail_h / max(1, self.image.height()))
        scale = max(0.05, min(4.0, scale))
        return scale, self.image.width() * scale, self.image.height() * scale

    def sizeHint(self) -> QSize:  # noqa: N802
        if self.image is None or self.image.isNull():
            return QSize(480, 260)
        scale, w, h = self._display_geometry()
        return QSize(int(max(320, min(720, w + 12))), int(max(220, min(520, h + 12))))

    def _cell_at(self, pos: QPointF) -> Optional[Tuple[int, int]]:
        if self.image is None or self.image.isNull():
            return None
        scale, disp_w, disp_h = self._display_geometry()
        ox = (self.width() - disp_w) / 2.0
        oy = (self.height() - disp_h) / 2.0
        px = (pos.x() - ox) / scale
        py = (pos.y() - oy) / scale
        step_x = self.tile_w + self.spacing_x
        step_y = self.tile_h + self.spacing_y
        col = int((px - self.start_x - self.margin_x) // max(1, step_x))
        row = int((py - self.start_y - self.margin_y) // max(1, step_y))
        if 0 <= col < self.cols and 0 <= row < self.rows:
            local_x = (px - self.start_x - self.margin_x) - col * step_x
            local_y = (py - self.start_y - self.margin_y) - row * step_y
            if 0 <= local_x <= self.tile_w and 0 <= local_y <= self.tile_h:
                return col, row
        return None

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        cell = self._cell_at(event.position())
        if cell is None:
            return
        self._press_cell = cell
        self._drag_start = cell
        self._drag_current = cell
        self._dragging = False
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_start is None or not (event.buttons() & Qt.MouseButton.LeftButton):
            return
        cell = self._cell_at(event.position())
        if cell is not None and cell != self._drag_current:
            self._drag_current = cell
            self._dragging = True
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._drag_start is None:
            return
        changed = False
        if self._dragging and self._drag_current is not None:
            c0, r0 = self._drag_start
            c1, r1 = self._drag_current
            for row in range(min(r0, r1), max(r0, r1) + 1):
                for col in range(min(c0, c1), max(c0, c1) + 1):
                    self.selected.add((col, row))
            changed = True
        elif self._press_cell is not None:
            if self._press_cell in self.selected:
                self.selected.discard(self._press_cell)
            else:
                self.selected.add(self._press_cell)
            changed = True
        self._press_cell = None
        self._drag_start = None
        self._drag_current = None
        self._dragging = False
        if changed:
            self.cells_changed.emit(set(self.selected))
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), _theme_color("input_bg", "#141518"))
        if self.image is None or self.image.isNull():
            painter.setPen(_theme_color("text_secondary", "#a1a1aa"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, tr("dialog.terrain.picker_no_assets"))
            return
        scale, disp_w, disp_h = self._display_geometry()
        ox = (self.width() - disp_w) / 2.0
        oy = (self.height() - disp_h) / 2.0
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.drawImage(QRectF(ox, oy, disp_w, disp_h), self.image)
        accent = _theme_color("accent", "#9be36a")
        grid_color = _theme_color("tileset_grid", "#ffffff40")
        step_x = self.tile_w + self.spacing_x
        step_y = self.tile_h + self.spacing_y
        for row in range(self.rows):
            for col in range(self.cols):
                x = ox + (self.start_x + self.margin_x + col * step_x) * scale
                y = oy + (self.start_y + self.margin_y + row * step_y) * scale
                w = self.tile_w * scale
                h = self.tile_h * scale
                rect = QRectF(x, y, w, h)
                if (col, row) in self.selected:
                    fill = QColor(accent)
                    fill.setAlpha(115)
                    painter.fillRect(rect, fill)
                    painter.setPen(QPen(accent, 2))
                    painter.drawRect(rect)
                else:
                    pen = QPen(grid_color, 1)
                    painter.setPen(pen)
                    painter.drawRect(rect)
        if self._dragging and self._drag_start and self._drag_current:
            c0, r0 = self._drag_start
            c1, r1 = self._drag_current
            min_c, max_c = min(c0, c1), max(c0, c1)
            min_r, max_r = min(r0, r1), max(r0, r1)
            x = ox + (self.start_x + self.margin_x + min_c * step_x) * scale
            y = oy + (self.start_y + self.margin_y + min_r * step_y) * scale
            w = ((max_c - min_c) * step_x + self.tile_w) * scale
            h = ((max_r - min_r) * step_y + self.tile_h) * scale
            accent_fill = QColor(accent)
            accent_fill.setAlpha(60)
            painter.fillRect(QRectF(x, y, w, h), accent_fill)
            painter.setPen(QPen(accent, 2, Qt.PenStyle.DashLine))
            painter.drawRect(QRectF(x, y, w, h))


# ---------------------------------------------------------------------------
# Resource picker dialog
# ---------------------------------------------------------------------------

class ResourcePickerDialog(QDialog):
    """Compact selector for tiles (any tileset), Paths (autotiles) and Stamps."""

    def __init__(
        self,
        category_key: str,
        entries: List[Dict[str, Any]],
        asset_manager: Optional[Any] = None,
        autotile_engine: Optional[Any] = None,
        stamp_manager: Optional[Any] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.category_key = category_key
        self.asset_manager = asset_manager
        self.autotile_engine = autotile_engine
        self.stamp_manager = stamp_manager
        self.entries: List[Dict[str, Any]] = []
        for raw in entries or []:
            entry = normalize_resource_entry(raw)
            if entry is not None:
                self.entries.append(entry)
        self._tileset_assets: List[Any] = []
        self.setWindowTitle(tr("dialog.terrain.picker_title", category=_category_label(category_key)))
        self.resize(920, 640)
        from ..dock_manager import configure_resizable_dialog
        configure_resizable_dialog(self)
        self._init_ui()
        self._refresh_selected_table()

    # ------------------------------------------------------------------
    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)
        hint = QLabel(tr("dialog.terrain.picker_hint"))
        hint.setWordWrap(True)
        hint.setProperty("role", "muted")
        root.addWidget(hint)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(splitter, 1)

        self.tabs = QTabWidget()
        splitter.addWidget(self.tabs)

        # --- Tiles tab ---
        tiles_tab = QWidget()
        tiles_layout = QVBoxLayout(tiles_tab)
        tiles_layout.setContentsMargins(8, 8, 8, 8)
        tileset_row = QHBoxLayout()
        self.lbl_tileset = QLabel(tr("dialog.terrain.picker_tileset"))
        tileset_row.addWidget(self.lbl_tileset)
        self.combo_tileset = QComboBox()
        self.combo_tileset.currentIndexChanged.connect(self._tileset_changed)
        tileset_row.addWidget(self.combo_tileset, 1)
        tiles_layout.addLayout(tileset_row)
        self.grid = TileSheetGrid()
        self.grid.cells_changed.connect(self._grid_cells_changed)
        tiles_layout.addWidget(self.grid, 1)
        self.chk_multi_object = QCheckBox(tr("dialog.terrain.picker_multi_object"))
        self.chk_multi_object.setChecked(self.category_key in OBJECT_CATEGORIES)
        tiles_layout.addWidget(self.chk_multi_object)
        self.tabs.addTab(tiles_tab, tr("dialog.terrain.picker_tab_tiles"))

        # --- Paths tab ---
        paths_tab = QWidget()
        paths_layout = QVBoxLayout(paths_tab)
        paths_layout.setContentsMargins(8, 8, 8, 8)
        self.list_paths = QListWidget()
        self.list_paths.setIconSize(QSize(44, 44))
        self.list_paths.itemDoubleClicked.connect(lambda _item: self._add_selected_path())
        paths_layout.addWidget(self.list_paths, 1)
        self.btn_add_path = QPushButton(tr("dialog.terrain.picker_add_selected"))
        self.btn_add_path.clicked.connect(self._add_selected_path)
        paths_layout.addWidget(self.btn_add_path)
        self.tabs.addTab(paths_tab, tr("dialog.terrain.picker_tab_paths"))

        # --- Stamps tab ---
        stamps_tab = QWidget()
        stamps_layout = QVBoxLayout(stamps_tab)
        stamps_layout.setContentsMargins(8, 8, 8, 8)
        self.list_stamps = QListWidget()
        self.list_stamps.setIconSize(QSize(44, 44))
        self.list_stamps.itemDoubleClicked.connect(lambda _item: self._add_selected_stamp())
        stamps_layout.addWidget(self.list_stamps, 1)
        self.btn_add_stamp = QPushButton(tr("dialog.terrain.picker_add_selected"))
        self.btn_add_stamp.clicked.connect(self._add_selected_stamp)
        stamps_layout.addWidget(self.btn_add_stamp)
        self.tabs.addTab(stamps_tab, tr("dialog.terrain.picker_tab_stamps"))

        # --- Selected entries panel ---
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(6, 6, 6, 6)
        right_layout.setSpacing(6)
        self.lbl_selected = QLabel(tr("dialog.terrain.picker_selected"))
        right_layout.addWidget(self.lbl_selected)
        self.table_selected = QTableWidget(0, 4)
        self.table_selected.setHorizontalHeaderLabels(
            ["", tr("dialog.terrain.picker_resource"), tr("dialog.terrain.picker_weight"), ""]
        )
        self.table_selected.verticalHeader().setVisible(False)
        self.table_selected.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table_selected.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table_selected.setColumnWidth(0, 52)
        self.table_selected.setColumnWidth(2, 74)
        self.table_selected.setColumnWidth(3, 38)
        right_layout.addWidget(self.table_selected, 1)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([560, 340])

        buttons = QHBoxLayout()
        buttons.addStretch()
        self.btn_cancel = QPushButton(tr("button.cancel"))
        self.btn_cancel.clicked.connect(self.reject)
        buttons.addWidget(self.btn_cancel)
        self.btn_ok = QPushButton(tr("button.ok"))
        self.btn_ok.setDefault(True)
        _style_primary_button(self.btn_ok)
        self.btn_ok.clicked.connect(self.accept)
        buttons.addWidget(self.btn_ok)
        root.addLayout(buttons)

        self._populate_tilesets()
        self._populate_paths()
        self._populate_stamps()

    # ------------------------------------------------------------------
    def _populate_tilesets(self) -> None:
        self._tileset_assets = []
        if self.asset_manager is not None:
            for asset in getattr(self.asset_manager, "assets", {}).values():
                if getattr(asset, "asset_type", None) is None:
                    continue
                if not getattr(asset, "file_path", "") and not getattr(asset, "embedded_resource", None):
                    continue
                self._tileset_assets.append(asset)
        self._tileset_assets.sort(key=lambda a: (getattr(a, "category_path", ""), getattr(a, "name", "")))
        self.combo_tileset.blockSignals(True)
        self.combo_tileset.clear()
        for asset in self._tileset_assets:
            category = getattr(asset, "category_path", "")
            label = f"{asset.name} ({category})" if category else asset.name
            self.combo_tileset.addItem(label, asset.id)
        if not self._tileset_assets:
            self.combo_tileset.addItem(tr("dialog.terrain.picker_no_assets"), "")
        self.combo_tileset.blockSignals(False)
        self._tileset_changed(0)

    def _tileset_changed(self, _index: int) -> None:
        asset_id = self.combo_tileset.currentData()
        asset = self.asset_manager.get_asset(asset_id) if asset_id and self.asset_manager else None
        image = self.asset_manager.get_image(asset_id) if asset_id and self.asset_manager else None
        self.grid.set_asset(asset, image)
        self._sync_grid_selection()

    def _sync_grid_selection(self) -> None:
        asset_id = self.combo_tileset.currentData()
        if not asset_id or self.grid.asset is None:
            return
        cfg = getattr(self.grid.asset, "tileset_config", None)
        selected_cells: set[Tuple[int, int]] = set()
        for entry in self.entries:
            if entry.get("kind") != "tile" or entry.get("asset_id") != asset_id:
                continue
            if cfg is None:
                selected_cells.add((0, 0))
                continue
            for row in range(self.grid.rows):
                for col in range(self.grid.cols):
                    rect = self.grid.asset.get_tile_rect(col, row)
                    if rect[0] == int(entry.get("sx", -1)) and rect[1] == int(entry.get("sy", -1)):
                        selected_cells.add((col, row))
        self.grid.set_selected(selected_cells)

    def _grid_cells_changed(self, cells: set) -> None:
        asset_id = self.combo_tileset.currentData()
        if not asset_id or self.grid.asset is None:
            return
        asset = self.grid.asset
        cfg = getattr(asset, "tileset_config", None)
        preserved_weights = {
            (int(e.get("sx", 0)), int(e.get("sy", 0)), int(e.get("tiles_w", 1)), int(e.get("tiles_h", 1))):
                float(e.get("weight", 1.0))
            for e in self.entries
            if e.get("kind") == "tile" and e.get("asset_id") == asset_id
        }
        self.entries = [
            e for e in self.entries
            if not (e.get("kind") == "tile" and e.get("asset_id") == asset_id)
        ]
        if not cells:
            self._refresh_selected_table()
            return
        multi = self.chk_multi_object.isChecked() and len(cells) > 1
        if multi:
            min_c = min(c for c, _ in cells)
            max_c = max(c for c, _ in cells)
            min_r = min(r for _, r in cells)
            max_r = max(r for _, r in cells)
            if cfg is not None:
                first = asset.get_tile_rect(min_c, min_r)
                last = asset.get_tile_rect(max_c, max_r)
                sx, sy = first[0], first[1]
                sw = max(1, last[0] + last[2] - sx)
                sh = max(1, last[1] + last[3] - sy)
                tiles_w = max_c - min_c + 1
                tiles_h = max_r - min_r + 1
            else:
                sx, sy, sw, sh, tiles_w, tiles_h = 0, 0, asset.width, asset.height, 1, 1
            entry = normalize_resource_entry({
                "kind": "tile",
                "asset_id": asset_id,
                "sx": sx,
                "sy": sy,
                "sw": sw,
                "sh": sh,
                "tiles_w": tiles_w,
                "tiles_h": tiles_h,
                "weight": preserved_weights.get((sx, sy, tiles_w, tiles_h), 1.0),
            })
            if entry:
                self.entries.append(entry)
        else:
            for col, row in sorted(cells):
                if cfg is not None:
                    rect = asset.get_tile_rect(col, row)
                    sx, sy, sw, sh = rect
                else:
                    sx, sy, sw, sh = 0, 0, asset.width, asset.height
                entry = normalize_resource_entry({
                    "kind": "tile",
                    "asset_id": asset_id,
                    "sx": sx,
                    "sy": sy,
                    "sw": sw,
                    "sh": sh,
                    "tiles_w": 1,
                    "tiles_h": 1,
                    "weight": preserved_weights.get((sx, sy, 1, 1), 1.0),
                })
                if entry:
                    self.entries.append(entry)
        self._refresh_selected_table()

    def _populate_paths(self) -> None:
        self.list_paths.clear()
        autotiles: List[Any] = []
        if self.autotile_engine is not None:
            autotiles = [
                at for at in getattr(self.autotile_engine, "rpg_autotiles", {}).values()
                if not getattr(at, "archived", False)
            ]
        autotiles.sort(key=lambda at: (getattr(at, "folder", ""), getattr(at, "name", "")))
        for autotile in autotiles:
            item = QListWidgetItem(f"{autotile.name} ({getattr(autotile, 'terrain_type', '')})")
            item.setData(Qt.ItemDataRole.UserRole, autotile.id)
            try:
                pm = autotile.get_composite_preview_pixmap(40, self.asset_manager)
                if pm is not None and not pm.isNull():
                    from PyQt6.QtGui import QIcon
                    item.setIcon(QIcon(pm))
            except Exception:
                pass
            self.list_paths.addItem(item)
        if not autotiles:
            placeholder = QListWidgetItem(tr("dialog.terrain.picker_no_paths"))
            placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list_paths.addItem(placeholder)

    def _populate_stamps(self) -> None:
        self.list_stamps.clear()
        stamps: List[Any] = []
        if self.stamp_manager is not None:
            stamps = list(getattr(self.stamp_manager, "stamps", {}).values())
        stamps.sort(key=lambda s: (getattr(s, "folder", ""), getattr(s, "name", "")))
        from PyQt6.QtGui import QIcon
        for stamp in stamps:
            item = QListWidgetItem(f"{stamp.name} [{stamp.width}×{stamp.height}]")
            item.setData(Qt.ItemDataRole.UserRole, stamp.id)
            try:
                pm = self.stamp_manager.get_thumbnail(stamp.id, self.asset_manager, 40)
                if pm is not None and not pm.isNull():
                    item.setIcon(QIcon(pm))
            except Exception:
                pass
            self.list_stamps.addItem(item)
        if not stamps:
            placeholder = QListWidgetItem(tr("dialog.terrain.picker_no_stamps"))
            placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list_stamps.addItem(placeholder)

    def _add_selected_path(self) -> None:
        item = self.list_paths.currentItem()
        if item is None:
            return
        autotile_id = item.data(Qt.ItemDataRole.UserRole)
        if not autotile_id:
            return
        if any(e.get("kind") == "path" and e.get("autotile_id") == autotile_id for e in self.entries):
            return
        entry = normalize_resource_entry({"kind": "path", "autotile_id": autotile_id, "weight": 1.0})
        if entry:
            self.entries.append(entry)
            self._refresh_selected_table()

    def _add_selected_stamp(self) -> None:
        item = self.list_stamps.currentItem()
        if item is None:
            return
        stamp_id = item.data(Qt.ItemDataRole.UserRole)
        if not stamp_id:
            return
        if any(e.get("kind") == "stamp" and e.get("stamp_id") == stamp_id for e in self.entries):
            return
        stamp = None
        if self.stamp_manager is not None and hasattr(self.stamp_manager, "get_stamp"):
            stamp = self.stamp_manager.get_stamp(stamp_id)
        entry = normalize_resource_entry({
            "kind": "stamp",
            "stamp_id": stamp_id,
            "w": getattr(stamp, "width", 1) if stamp is not None else 1,
            "h": getattr(stamp, "height", 1) if stamp is not None else 1,
            "weight": 1.0,
        })
        if entry:
            self.entries.append(entry)
            self._refresh_selected_table()

    # ------------------------------------------------------------------
    def _entry_label(self, entry: Dict[str, Any]) -> str:
        kind = entry.get("kind")
        if kind == "tile":
            asset = self.asset_manager.get_asset(entry["asset_id"]) if self.asset_manager else None
            name = getattr(asset, "name", entry["asset_id"])
            if int(entry.get("tiles_w", 1)) > 1 or int(entry.get("tiles_h", 1)) > 1:
                return tr(
                    "dialog.terrain.picker_tile_object_label",
                    name=name,
                    w=entry.get("tiles_w", 1),
                    h=entry.get("tiles_h", 1),
                )
            return f"{name} ({int(entry.get('sx', 0))},{int(entry.get('sy', 0))})"
        if kind == "path":
            autotile = None
            if self.autotile_engine is not None:
                autotile = self.autotile_engine.rpg_autotiles.get(str(entry.get("autotile_id", "")))
            if autotile is not None:
                return f"{tr('dialog.terrain.picker_resource_path')}: {autotile.name}"
            return f"{tr('dialog.terrain.picker_resource_path')}: {entry.get('autotile_id')}"
        if kind == "stamp":
            stamp = None
            if self.stamp_manager is not None and hasattr(self.stamp_manager, "get_stamp"):
                stamp = self.stamp_manager.get_stamp(str(entry.get("stamp_id", "")))
            if stamp is not None:
                return f"{tr('dialog.terrain.picker_resource_stamp')}: {stamp.name}"
            return f"{tr('dialog.terrain.picker_resource_stamp')}: {entry.get('stamp_id')}"
        return str(kind)

    def _entry_pixmap(self, entry: Dict[str, Any], size: int = 36) -> QPixmap:
        try:
            kind = entry.get("kind")
            if kind == "tile" and self.asset_manager is not None:
                image = self.asset_manager.get_image(entry["asset_id"])
                if image is not None and not image.isNull():
                    rect = QRect(
                        int(entry.get("sx", 0)),
                        int(entry.get("sy", 0)),
                        int(entry.get("sw", 1)),
                        int(entry.get("sh", 1)),
                    )
                    cropped = image.copy(rect.intersected(image.rect()))
                    return QPixmap.fromImage(cropped).scaled(
                        size, size, Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.FastTransformation,
                    )
            elif kind == "path" and self.autotile_engine is not None:
                autotile = self.autotile_engine.rpg_autotiles.get(str(entry.get("autotile_id", "")))
                if autotile is not None:
                    return autotile.get_composite_preview_pixmap(size, self.asset_manager)
            elif kind == "stamp" and self.stamp_manager is not None:
                return self.stamp_manager.get_thumbnail(
                    str(entry.get("stamp_id", "")), self.asset_manager, size
                )
        except Exception:
            pass
        pm = QPixmap(size, size)
        pm.fill(Qt.GlobalColor.transparent)
        return pm

    def _refresh_selected_table(self) -> None:
        self.table_selected.setRowCount(len(self.entries))
        self._weight_spins: List[QDoubleSpinBox] = []
        for row, entry in enumerate(self.entries):
            icon_label = QLabel()
            icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            icon_label.setFrameShape(QFrame.Shape.StyledPanel)
            icon_label.setPixmap(self._entry_pixmap(entry, 36))
            self.table_selected.setCellWidget(row, 0, icon_label)
            self.table_selected.setItem(row, 1, QTableWidgetItem(self._entry_label(entry)))
            spin = QDoubleSpinBox()
            spin.setRange(0.1, 99.0)
            spin.setSingleStep(0.1)
            spin.setDecimals(2)
            spin.setValue(float(entry.get("weight", 1.0)))
            spin.valueChanged.connect(lambda value, idx=row: self._weight_changed(idx, value))
            self.table_selected.setCellWidget(row, 2, spin)
            remove_btn = QPushButton("×")
            remove_btn.setFixedWidth(32)
            remove_btn.clicked.connect(lambda _checked=False, idx=row: self._remove_entry(idx))
            self.table_selected.setCellWidget(row, 3, remove_btn)
            self._weight_spins.append(spin)
        if not self.entries:
            self.table_selected.setRowCount(1)
            empty = QTableWidgetItem(tr("dialog.terrain.picker_selected_empty"))
            empty.setFlags(Qt.ItemFlag.NoItemFlags)
            self.table_selected.setItem(0, 0, empty)
            self.table_selected.setSpan(0, 0, 1, 4)

    def _weight_changed(self, index: int, value: float) -> None:
        if 0 <= index < len(self.entries):
            self.entries[index]["weight"] = max(0.01, float(value))

    def _remove_entry(self, index: int) -> None:
        if 0 <= index < len(self.entries):
            removed = self.entries.pop(index)
            self._refresh_selected_table()
            if removed.get("kind") == "tile" and self.grid.asset is not None:
                self._sync_grid_selection()

    def get_entries(self) -> List[Dict[str, Any]]:
        result = []
        for entry in self.entries:
            normalized = normalize_resource_entry(entry)
            if normalized is not None:
                result.append(normalized)
        return result


# ---------------------------------------------------------------------------
# Render resolver (used by preview and resource rows)
# ---------------------------------------------------------------------------

class TerrainRenderResolver:
    """Resolves resource mappings into cached pixmaps for the actual preview."""

    def __init__(
        self,
        asset_manager: Optional[Any],
        autotile_engine: Optional[Any],
        stamp_manager: Optional[Any],
    ):
        self.asset_manager = asset_manager
        self.autotile_engine = autotile_engine
        self.stamp_manager = stamp_manager
        self.config: Optional[TerrainConfig] = None
        self._tile_cache: Dict[Tuple[Any, ...], QPixmap] = {}
        self._scaled_cache: Dict[Tuple[Any, ...], QPixmap] = {}
        self._tile_image_cache: Dict[str, Optional[QImage]] = {}

    def set_config(self, config: Optional[TerrainConfig]) -> None:
        self.config = config

    def clear_caches(self) -> None:
        self._tile_cache.clear()
        self._scaled_cache.clear()
        self._tile_image_cache.clear()

    def _image(self, asset_id: str) -> Optional[QImage]:
        if asset_id in self._tile_image_cache:
            return self._tile_image_cache[asset_id]
        image = None
        if self.asset_manager is not None:
            try:
                image = self.asset_manager.get_image(asset_id)
            except Exception:
                image = None
        self._tile_image_cache[asset_id] = image
        return image

    def entry_pixmap(self, entry: Dict[str, Any], target_w: int, target_h: int) -> Optional[QPixmap]:
        key = (
            entry.get("kind"),
            entry.get("asset_id"),
            entry.get("sx"),
            entry.get("sy"),
            entry.get("sw"),
            entry.get("sh"),
            entry.get("autotile_id"),
            entry.get("stamp_id"),
            target_w,
            target_h,
        )
        cached = self._scaled_cache.get(key)
        if cached is not None and not cached.isNull():
            return cached
        pm: Optional[QPixmap] = None
        kind = entry.get("kind")
        if kind == "tile":
            image = self._image(str(entry.get("asset_id", "")))
            if image is not None and not image.isNull():
                rect = QRect(
                    int(entry.get("sx", 0)),
                    int(entry.get("sy", 0)),
                    max(1, int(entry.get("sw", 1))),
                    max(1, int(entry.get("sh", 1))),
                ).intersected(image.rect())
                if rect.width() > 0 and rect.height() > 0:
                    crop = image.copy(rect)
                    pm = QPixmap.fromImage(crop).scaled(
                        max(1, target_w), max(1, target_h),
                        Qt.AspectRatioMode.IgnoreAspectRatio,
                        Qt.TransformationMode.FastTransformation,
                    )
        elif kind == "path":
            autotile = None
            if self.autotile_engine is not None:
                autotile = self.autotile_engine.rpg_autotiles.get(str(entry.get("autotile_id", "")))
            if autotile is not None:
                try:
                    preview = autotile.get_preview_pixmap(max(1, max(target_w, target_h)), self.asset_manager)
                    if preview is not None and not preview.isNull():
                        pm = preview.scaled(
                            max(1, target_w), max(1, target_h),
                            Qt.AspectRatioMode.IgnoreAspectRatio,
                            Qt.TransformationMode.FastTransformation,
                        )
                except Exception:
                    pm = None
        elif kind == "stamp":
            if self.stamp_manager is not None:
                try:
                    thumb = self.stamp_manager.get_thumbnail(
                        str(entry.get("stamp_id", "")),
                        self.asset_manager,
                        max(1, max(target_w, target_h)),
                    )
                    if thumb is not None and not thumb.isNull():
                        pm = thumb.scaled(
                            max(1, target_w), max(1, target_h),
                            Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.FastTransformation,
                        )
                except Exception:
                    pm = None
        if pm is not None:
            self._scaled_cache[key] = pm
        return pm

    def cell_pixmap(
        self, terrain: TerrainType, col: int, row: int, size: int
    ) -> Optional[QPixmap]:
        config = self.config
        if config is None:
            return None
        category = CATEGORY_FOR_TERRAIN.get(int(terrain), "grass")
        entries = list(config.resources.get(category, []))
        if not entries and terrain == TerrainType.BRIDGE:
            entries = list(config.resources.get("road", []))
            category = "road"
        entry: Optional[Dict[str, Any]] = None
        if entries:
            entry = self._pick(entries, col, row, category, config.seed)
        if entry is not None:
            return self.entry_pixmap(entry, size, size)
        # Legacy mapping/autotile fallback for preview.
        terrain_key = terrain.name.casefold()
        legacy_key = terrain_key
        if legacy_key not in config.tile_mappings and legacy_key not in config.ruleset_ids:
            legacy_key = category
        mapping = config.tile_mappings.get(legacy_key)
        if mapping:
            try:
                asset_id, sx, sy, sw, sh = mapping
                legacy_entry = {
                    "kind": "tile", "asset_id": asset_id, "sx": sx, "sy": sy, "sw": sw, "sh": sh,
                }
                return self.entry_pixmap(legacy_entry, size, size)
            except (TypeError, ValueError):
                return None
        if self.autotile_engine is not None:
            rpg_id = config.ruleset_ids.get(legacy_key)
            if rpg_id:
                autotile = self.autotile_engine.get_rpg_autotile(rpg_id)
                if autotile is not None:
                    return self.entry_pixmap(
                        {"kind": "path", "autotile_id": autotile.id}, size, size
                    )
        return None

    def object_pixmap(
        self, obj: TerrainObject, width_px: int, height_px: int
    ) -> Optional[QPixmap]:
        entry = obj.entry
        if not entry:
            return None
        if entry.get("kind") == "tile":
            return self.entry_pixmap(entry, width_px, height_px)
        if entry.get("kind") == "stamp":
            return self.entry_pixmap(entry, width_px, height_px)
        if entry.get("kind") == "path":
            return self.entry_pixmap(entry, width_px, height_px)
        return None

    @staticmethod
    def _pick(
        entries: List[Dict[str, Any]], col: int, row: int, category: str, seed: int
    ) -> Optional[Dict[str, Any]]:
        if not entries:
            return None
        total = sum(float(entry.get("weight", 1.0)) for entry in entries)
        if total <= 0:
            return entries[0]
        try:
            salt = RESOURCE_CATEGORIES.index(category)
        except ValueError:
            salt = 0
        h = TerrainGenerator._hash_noise(col, row, (seed * 31 + salt) & 0xFFFFFFFF)
        target = h * total
        accum = 0.0
        for entry in entries:
            accum += float(entry.get("weight", 1.0))
            if accum >= target:
                return entry
        return entries[-1]


# ---------------------------------------------------------------------------
# Preview canvas (zoom + pan, schematic vs actual, layer toggles)
# ---------------------------------------------------------------------------

BIOME_COLORS: Dict[int, Tuple[int, int, int]] = {
    int(TerrainType.GRASS): (104, 168, 82),
    int(TerrainType.FOREST): (48, 110, 66),
    int(TerrainType.WATER): (86, 150, 214),
    int(TerrainType.LAKE): (52, 104, 180),
    int(TerrainType.MOUNTAIN): (136, 132, 128),
    int(TerrainType.ROAD): (186, 156, 104),
    int(TerrainType.SAND): (224, 205, 148),
    int(TerrainType.DIRT): (150, 112, 80),
    int(TerrainType.RIVER): (72, 140, 206),
    int(TerrainType.BRIDGE): (160, 120, 70),
}

OBJECT_COLORS: Dict[str, Tuple[int, int, int]] = {
    "trees": (34, 92, 48),
    "bushes": (74, 132, 64),
    "rocks": (128, 124, 120),
    "decorations": (230, 196, 90),
}


class TerrainPreviewCanvas(QWidget):
    """Zoomable, pannable preview canvas with schematic and actual modes."""

    zoom_changed = pyqtSignal(float)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setMinimumSize(360, 280)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.result: Optional[TerrainResult] = None
        self.config: Optional[TerrainConfig] = None
        self.renderer: Optional[TerrainRenderResolver] = None
        self.view_mode = "schematic"
        self.show_layers = {"ground": True, "water": True, "objects": True}
        self.show_grid = True
        self.zoom = 1.0
        self.pan_x = 0.0
        self.pan_y = 0.0
        self._drag_last: Optional[QPointF] = None
        self._panning = False

    # --- public API ---
    def set_result(self, result: Optional[TerrainResult]) -> None:
        self.result = result
        self.fit_view()
        self.update()

    def set_config(self, config: Optional[TerrainConfig]) -> None:
        self.config = config
        self.update()

    def set_renderer(self, renderer: Optional[TerrainRenderResolver]) -> None:
        self.renderer = renderer
        self.update()

    def set_view_mode(self, mode: str) -> None:
        self.view_mode = "actual" if mode == "actual" else "schematic"
        self.update()

    def set_layer_visibility(self, layer: str, visible: bool) -> None:
        if layer in self.show_layers:
            self.show_layers[layer] = bool(visible)
            self.update()

    def set_show_grid(self, visible: bool) -> None:
        self.show_grid = bool(visible)
        self.update()

    def fit_view(self) -> None:
        self.zoom = 1.0
        self.pan_x = 0.0
        self.pan_y = 0.0
        self.zoom_changed.emit(self.zoom)
        self.update()

    def zoom_by(self, factor: float) -> None:
        self.zoom = max(0.25, min(16.0, self.zoom * factor))
        self.zoom_changed.emit(self.zoom)
        self.update()

    # --- geometry ---
    def _layout(self) -> Tuple[float, float, float]:
        if self.result is None:
            return 8.0, 0.0, 0.0
        w, h = max(1, self.result.width), max(1, self.result.height)
        margin = 16.0
        avail_w = max(32.0, self.width() - margin * 2)
        avail_h = max(32.0, self.height() - margin * 2)
        fit_cell = min(avail_w / w, avail_h / h)
        cell = max(0.5, fit_cell * self.zoom)
        ox = (self.width() - w * cell) / 2.0 + self.pan_x
        oy = (self.height() - h * cell) / 2.0 + self.pan_y
        return cell, ox, oy

    # --- events ---
    def wheelEvent(self, event) -> None:  # noqa: N802
        if self.result is None:
            return
        delta = event.angleDelta().y()
        if delta == 0:
            return
        old_zoom = self.zoom
        old_cell, old_ox, old_oy = self._layout()
        cursor = event.position()
        map_x = (cursor.x() - old_ox) / max(0.001, old_cell)
        map_y = (cursor.y() - old_oy) / max(0.001, old_cell)
        factor = 1.15 if delta > 0 else 1.0 / 1.15
        self.zoom = max(0.25, min(16.0, self.zoom * factor))
        new_cell, _, _ = self._layout()
        # Recompute pan so the map point under cursor stays fixed.
        w = max(1, self.result.width)
        h = max(1, self.result.height)
        base_ox = (self.width() - w * new_cell) / 2.0
        base_oy = (self.height() - h * new_cell) / 2.0
        self.pan_x = cursor.x() - map_x * new_cell - base_ox
        self.pan_y = cursor.y() - map_y * new_cell - base_oy
        if abs(self.zoom - old_zoom) > 1e-6:
            self.zoom_changed.emit(self.zoom)
        self.update()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            self._drag_last = event.position()
            self._panning = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._panning and self._drag_last is not None:
            delta = event.position() - self._drag_last
            self.pan_x += delta.x()
            self.pan_y += delta.y()
            self._drag_last = event.position()
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            self._panning = False
            self._drag_last = None
            self.unsetCursor()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        self.fit_view()

    # --- painting ---
    def _biome_color(self, terrain_value: int) -> QColor:
        base = BIOME_COLORS.get(terrain_value, (104, 168, 82))
        tokens = _theme_tokens()
        is_light = tokens.get("is_light") == "true" or False
        try:
            is_light = bool(get_theme_manager().get_active_theme().is_light)
        except Exception:
            pass
        color = QColor(*base)
        if is_light:
            panel = _theme_color("panel_bg", "#f8fafc")
            color = QColor(
                int(color.red() + (panel.red() - color.red()) * 0.22),
                int(color.green() + (panel.green() - color.green()) * 0.22),
                int(color.blue() + (panel.blue() - color.blue()) * 0.22),
            )
        return color

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), _theme_color("workspace_bg", "#121316"))
        if self.result is None:
            painter.setPen(_theme_color("text_secondary", "#a1a1aa"))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                tr("dialog.terrain.preview_empty"),
            )
            return

        result = self.result
        cell, ox, oy = self._layout()
        map_w, map_h = result.width, result.height
        map_rect = QRectF(ox, oy, map_w * cell, map_h * cell)

        painter.setClipRect(self.rect())
        # Map background
        painter.fillRect(map_rect, _theme_color("canvas_bg", "#121316"))

        # Visible cell range
        start_col = max(0, int((0 - ox) / max(0.001, cell)))
        end_col = min(map_w - 1, int((self.width() - ox) / max(0.001, cell)) + 1)
        start_row = max(0, int((0 - oy) / max(0.001, cell)))
        end_row = min(map_h - 1, int((self.height() - oy) / max(0.001, cell)) + 1)

        actual = self.view_mode == "actual" and self.renderer is not None and cell >= 3.0
        tile_size_px = max(4, int(round(cell)))

        # Ground + water cells
        for row in range(start_row, end_row + 1):
            row_offset = row * map_w
            for col in range(start_col, end_col + 1):
                terrain_value = result.cells[row_offset + col]
                try:
                    terrain = TerrainType(terrain_value)
                except ValueError:
                    continue
                category = CATEGORY_FOR_TERRAIN.get(terrain_value, "grass")
                group = ROUTING_GROUP_FOR_CATEGORY.get(category, "ground")
                if group == "ground" and not self.show_layers["ground"]:
                    continue
                if group == "water" and not self.show_layers["water"]:
                    continue
                x = ox + col * cell
                y = oy + row * cell
                rect = QRectF(x, y, cell + 0.5, cell + 0.5)
                drawn = False
                if actual:
                    pm = self.renderer.cell_pixmap(terrain, col, row, tile_size_px)
                    if pm is not None and not pm.isNull():
                        painter.drawPixmap(QRect(int(round(x)), int(round(y)), tile_size_px, tile_size_px), pm)
                        drawn = True
                if not drawn:
                    painter.fillRect(rect, self._biome_color(terrain_value))

        # Objects
        if self.show_layers["objects"]:
            for obj in result.objects:
                if obj.col > end_col or obj.row > end_row:
                    continue
                if obj.col + obj.w <= start_col or obj.row + obj.h <= start_row:
                    continue
                x = ox + obj.col * cell
                y = oy + obj.row * cell
                w_px = obj.w * cell
                h_px = obj.h * cell
                drawn = False
                if actual:
                    pm = self.renderer.object_pixmap(obj, max(2, int(round(w_px))), max(2, int(round(h_px))))
                    if pm is not None and not pm.isNull():
                        painter.drawPixmap(QRect(int(round(x)), int(round(y)), int(round(w_px)), int(round(h_px))), pm)
                        drawn = True
                if not drawn:
                    base = QColor(*OBJECT_COLORS.get(obj.category, (60, 120, 60)))
                    if self.view_mode == "schematic":
                        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                        cx = x + w_px / 2.0
                        cy = y + h_px / 2.0
                        r = max(1.5, min(w_px, h_px) * 0.32)
                        if obj.category == "trees":
                            painter.setBrush(base)
                            painter.setPen(Qt.PenStyle.NoPen)
                            painter.drawEllipse(QPointF(cx, cy), r, r)
                            painter.setPen(QPen(QColor(60, 44, 30), max(1.0, r * 0.35)))
                            painter.drawLine(QPointF(cx, cy), QPointF(cx, cy + r))
                        elif obj.category == "rocks":
                            painter.setBrush(base)
                            painter.setPen(QPen(_theme_color("border_strong", "#3f404d"), 1))
                            painter.drawRect(QRectF(cx - r * 0.8, cy - r * 0.6, r * 1.6, r * 1.2))
                        elif obj.category == "bushes":
                            painter.setBrush(base)
                            painter.setPen(Qt.PenStyle.NoPen)
                            painter.drawEllipse(QPointF(cx, cy), r * 0.85, r * 0.7)
                        else:
                            accent = _theme_color("accent", "#9be36a")
                            painter.setBrush(accent)
                            painter.setPen(Qt.PenStyle.NoPen)
                            painter.drawEllipse(QPointF(cx, cy), max(1.2, r * 0.45), max(1.2, r * 0.45))
                        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
                    else:
                        fill = QColor(base)
                        fill.setAlpha(180)
                        painter.fillRect(QRectF(x + w_px * 0.2, y + h_px * 0.2, w_px * 0.6, h_px * 0.6), fill)

        # Grid
        if self.show_grid and cell >= 6.0:
            grid_pen = QPen(_theme_color("map_grid", "#ffffff59"), 1)
            grid_pen.setCosmetic(True)
            painter.setPen(grid_pen)
            for col in range(start_col, end_col + 2):
                gx = ox + col * cell
                painter.drawLine(QPointF(gx, oy), QPointF(gx, oy + map_h * cell))
            for row in range(start_row, end_row + 2):
                gy = oy + row * cell
                painter.drawLine(QPointF(ox, gy), QPointF(ox + map_w * cell, gy))

        # Map border
        painter.setPen(QPen(_theme_color("border_strong", "#3f404d"), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(map_rect)

        # Zoom badge with a theme-token scrim so it stays readable over tiles.
        zoom_text = tr("dialog.terrain.zoom_value", percent=int(round(self.zoom * 100)))
        metrics = painter.fontMetrics()
        text_w = metrics.horizontalAdvance(zoom_text)
        text_h = metrics.height()
        badge = QRectF(
            self.width() - text_w - 22,
            self.height() - text_h - 16,
            text_w + 14,
            text_h + 8,
        )
        scrim = _theme_color("panel_bg", "#18191d")
        scrim.setAlpha(215)
        painter.setPen(QPen(_theme_color("border_strong", "#3f404d"), 1))
        painter.setBrush(scrim)
        painter.drawRoundedRect(badge, 5, 5)
        painter.setPen(_theme_color("text_primary", "#e4e4e7"))
        painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, zoom_text)


# ---------------------------------------------------------------------------
# Resource mapping row
# ---------------------------------------------------------------------------

class ResourceRowWidget(QFrame):
    choose_requested = pyqtSignal(str)
    clear_requested = pyqtSignal(str)

    def __init__(self, category_key: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.category_key = category_key
        self.setFrameShape(QFrame.Shape.NoFrame)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(8)
        self.thumb = QLabel()
        self.thumb.setFixedSize(40, 40)
        self.thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb.setFrameShape(QFrame.Shape.StyledPanel)
        layout.addWidget(self.thumb)
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(0)
        self.name_label = QLabel(_category_label(category_key))
        self.name_label.setProperty("role", "strong")
        text_col.addWidget(self.name_label)
        self.summary_label = QLabel("")
        self.summary_label.setProperty("role", "muted")
        text_col.addWidget(self.summary_label)
        layout.addLayout(text_col, 1)
        self.btn_choose = QPushButton(tr("dialog.terrain.choose"))
        self.btn_choose.clicked.connect(lambda: self.choose_requested.emit(self.category_key))
        layout.addWidget(self.btn_choose)
        self.btn_clear = QPushButton(tr("dialog.terrain.clear"))
        self.btn_clear.clicked.connect(lambda: self.clear_requested.emit(self.category_key))
        layout.addWidget(self.btn_clear)

    def set_entries(self, entries: List[Dict[str, Any]], thumbnail: Optional[QPixmap]) -> None:
        if entries:
            self.thumb.setPixmap(thumbnail if thumbnail is not None else QPixmap())
        else:
            self.thumb.clear()
            self.thumb.setText(tr("dialog.terrain.none_short"))
        count = len(entries)
        if count == 0:
            summary = tr("dialog.terrain.resource_summary_empty")
        elif count == 1:
            kind = entries[0].get("kind", "")
            summary = {
                "tile": tr("dialog.terrain.resource_summary_tile"),
                "path": tr("dialog.terrain.resource_summary_path"),
                "stamp": tr("dialog.terrain.resource_summary_stamp"),
            }.get(kind, tr("dialog.terrain.resource_summary_tile"))
        else:
            summary = tr("dialog.terrain.resource_summary_many", count=count)
        self.summary_label.setText(summary)
        self.btn_clear.setEnabled(bool(entries))

    def apply_language(self) -> None:
        self.name_label.setText(_category_label(self.category_key))
        self.btn_choose.setText(tr("dialog.terrain.choose"))
        self.btn_clear.setText(tr("dialog.terrain.clear"))


# ---------------------------------------------------------------------------
# Main Terrain Generator dialog
# ---------------------------------------------------------------------------

class TerrainGeneratorDialog(QDialog):
    generated = pyqtSignal(object)

    def __init__(
        self,
        project: Project,
        autotile_engine: AutoTileEngine,
        generator: TerrainGenerator,
        history_manager,
        parent: Optional[QWidget] = None,
        asset_manager: Optional[Any] = None,
        stamp_manager: Optional[Any] = None,
    ):
        super().__init__(parent)
        self.project = project
        self.autotile_engine = autotile_engine
        self.generator = generator
        self.history_manager = history_manager
        self.asset_manager = asset_manager
        self.stamp_manager = stamp_manager
        self.result: Optional[TerrainResult] = None
        self._generation_running = False
        self._generation_task: Optional[TerrainGenerationTask] = None
        self._current_entries: Dict[str, List[Dict[str, Any]]] = {}
        self._loading_config = False
        self.renderer = TerrainRenderResolver(asset_manager, autotile_engine, stamp_manager)
        self.setWindowTitle(tr("dialog.terrain.title"))
        from ..dock_manager import configure_resizable_dialog
        configure_resizable_dialog(self)
        self.resize(1360, 820)
        self.setMinimumSize(1240, 660)
        self._init_ui()
        self._refresh_layer_combos()
        self._load_config(self.generator.last_config)
        self._connect_theme()
        get_localization().languageChanged.connect(self._apply_language)

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------
    def _init_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 8)
        root.setSpacing(10)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(splitter, 1)

        # --- Left panel ---
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(6)
        self.left_panel_widget = left
        left.setMinimumWidth(520)
        self.left_tabs = QTabWidget()
        self.left_tabs.setUsesScrollButtons(False)
        left_layout.addWidget(self.left_tabs, 1)
        splitter.addWidget(left)

        self._build_terrain_tab()
        self._build_water_tab()
        self._build_objects_tab()
        self._build_resources_tab()
        self._build_layers_tab()
        self._sync_left_width()

        # --- Right panel ---
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(6)

        preview_header = QHBoxLayout()
        preview_header.setSpacing(8)
        self.lbl_preview_mode = QLabel(tr("dialog.terrain.preview_mode"))
        preview_header.addWidget(self.lbl_preview_mode)
        self.combo_view_mode = QComboBox()
        self.combo_view_mode.addItem(tr("dialog.terrain.preview_schematic"), "schematic")
        self.combo_view_mode.addItem(tr("dialog.terrain.preview_actual"), "actual")
        self.combo_view_mode.currentIndexChanged.connect(self._view_mode_changed)
        preview_header.addWidget(self.combo_view_mode)
        preview_header.addSpacing(6)
        self.chk_show_ground = QCheckBox(tr("dialog.terrain.show_ground"))
        self.chk_show_ground.setChecked(True)
        self.chk_show_ground.toggled.connect(lambda v: self.preview_canvas.set_layer_visibility("ground", v))
        preview_header.addWidget(self.chk_show_ground)
        self.chk_show_water = QCheckBox(tr("dialog.terrain.show_water"))
        self.chk_show_water.setChecked(True)
        self.chk_show_water.toggled.connect(lambda v: self.preview_canvas.set_layer_visibility("water", v))
        preview_header.addWidget(self.chk_show_water)
        self.chk_show_objects = QCheckBox(tr("dialog.terrain.show_objects"))
        self.chk_show_objects.setChecked(True)
        self.chk_show_objects.toggled.connect(lambda v: self.preview_canvas.set_layer_visibility("objects", v))
        preview_header.addWidget(self.chk_show_objects)
        self.chk_show_grid = QCheckBox(tr("dialog.terrain.show_grid"))
        self.chk_show_grid.setChecked(True)
        self.chk_show_grid.toggled.connect(self._toggle_grid)
        preview_header.addWidget(self.chk_show_grid)
        preview_header.addStretch()
        self.btn_fit = QPushButton(tr("dialog.terrain.fit_view"))
        self.btn_fit.clicked.connect(lambda: self.preview_canvas.fit_view())
        preview_header.addWidget(self.btn_fit)
        right_layout.addLayout(preview_header)

        self.preview_canvas = TerrainPreviewCanvas()
        self.preview_canvas.set_renderer(self.renderer)
        self.preview_canvas.zoom_changed.connect(self._zoom_changed)
        right_layout.addWidget(self.preview_canvas, 1)

        self.status_label = QLabel(tr("dialog.terrain.preview_empty"))
        self.status_label.setProperty("role", "muted")
        right_layout.addWidget(self.status_label)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        self.preview_button = QPushButton(tr("dialog.terrain.generate_preview"))
        self.preview_button.clicked.connect(self.preview_generation)
        footer.addWidget(self.preview_button)
        self.randomize_button = QPushButton(tr("dialog.terrain.randomize_seed"))
        self.randomize_button.clicked.connect(self.randomize_seed)
        footer.addWidget(self.randomize_button)
        self.restore_button = QPushButton(tr("dialog.terrain.restore_previous"))
        self.restore_button.clicked.connect(self.restore_previous)
        footer.addWidget(self.restore_button)
        footer.addStretch()
        self.apply_button = QPushButton(tr("dialog.terrain.apply_layer"))
        self.apply_button.setDefault(True)
        _style_primary_button(self.apply_button)
        self.apply_button.clicked.connect(self.apply_generation)
        footer.addWidget(self.apply_button)
        self.close_button = QPushButton(tr("button.close"))
        self.close_button.clicked.connect(self.accept)
        footer.addWidget(self.close_button)
        grip_space = self.style().pixelMetric(QStyle.PixelMetric.PM_SizeGripSize, None, self)
        footer.setContentsMargins(0, 0, grip_space, 0)
        right_layout.addLayout(footer)

        splitter.addWidget(right)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([max(520, self.left_panel_widget.minimumWidth()), 800])

    def _sync_left_width(self) -> None:
        try:
            needed = self.left_tabs.tabBar().sizeHint().width() + 28
        except Exception:
            needed = 520
        width = max(520, min(640, int(needed)))
        self.left_panel_widget.setMinimumWidth(width)
        self.left_panel_widget.setMaximumWidth(max(width + 60, 560))

    def _scroll_tab(self, widget: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(widget)
        return scroll

    def _build_terrain_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        preset_row = QHBoxLayout()
        self.lbl_preset = QLabel(tr("dialog.terrain.preset"))
        preset_row.addWidget(self.lbl_preset)
        self.combo_preset = QComboBox()
        self._populate_presets()
        self.combo_preset.currentIndexChanged.connect(self._preset_changed)
        preset_row.addWidget(self.combo_preset, 1)
        self.btn_save_preset = QPushButton(tr("dialog.terrain.save_preset"))
        self.btn_save_preset.clicked.connect(self._save_preset)
        preset_row.addWidget(self.btn_save_preset)
        self.btn_delete_preset = QPushButton(tr("dialog.terrain.delete_preset"))
        self.btn_delete_preset.clicked.connect(self._delete_preset)
        preset_row.addWidget(self.btn_delete_preset)
        layout.addLayout(preset_row)

        seed_row = QHBoxLayout()
        self.lbl_seed = QLabel(tr("dialog.terrain.seed"))
        seed_row.addWidget(self.lbl_seed)
        self.spin_seed = QSpinBox()
        self.spin_seed.setRange(0, 2_147_483_647)
        seed_row.addWidget(self.spin_seed, 1)
        self.btn_dice = QPushButton()
        self.btn_dice.setIcon(IconFactory.get_icon("dice", 16))
        self.btn_dice.setToolTip(tr("dialog.terrain.randomize_seed_tooltip"))
        self.btn_dice.setFixedWidth(40)
        self.btn_dice.clicked.connect(self._randomize_seed_clicked)
        seed_row.addWidget(self.btn_dice)
        layout.addLayout(seed_row)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        self.spin_scale = self._double_spin(2.0, 500.0, 0.5, 1)
        self.spin_water = self._double_spin(0.05, 0.49, 0.01, 2)
        self.spin_mountain = self._double_spin(0.51, 0.95, 0.01, 2)
        self.spin_forest = self._double_spin(0.51, 0.95, 0.01, 2)
        self.spin_dirt = self._double_spin(0.0, 0.6, 0.01, 2)
        self.spin_beach = QSpinBox()
        self.spin_beach.setRange(0, 12)
        self.spin_shallow = QSpinBox()
        self.spin_shallow.setRange(0, 12)
        self._terrain_field_rows = (
            ("dialog.terrain.scale", self.spin_scale),
            ("dialog.terrain.water_level", self.spin_water),
            ("dialog.terrain.mountain_level", self.spin_mountain),
            ("dialog.terrain.forest_threshold", self.spin_forest),
            ("dialog.terrain.dirt_amount", self.spin_dirt),
            ("dialog.terrain.beach_width", self.spin_beach),
            ("dialog.terrain.shallow_width", self.spin_shallow),
        )
        self._terrain_labels: Dict[str, QLabel] = {}
        for row, (key, widget) in enumerate(self._terrain_field_rows):
            label = QLabel(tr(key))
            grid.addWidget(label, row, 0)
            grid.addWidget(widget, row, 1)
            self._terrain_labels[key] = label
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        layout.addStretch(1)
        self.left_tabs.addTab(self._scroll_tab(page), tr("dialog.terrain.tab_terrain"))
        self.tab_terrain = self.left_tabs.widget(0)

    def _build_water_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        self.spin_rivers = QSpinBox()
        self.spin_rivers.setRange(0, 12)
        self.spin_river_width = QSpinBox()
        self.spin_river_width.setRange(1, 9)
        self.spin_river_meander = self._double_spin(0.0, 1.0, 0.05, 2)
        self.spin_roads = QSpinBox()
        self.spin_roads.setRange(0, 12)
        self.spin_road_width = QSpinBox()
        self.spin_road_width.setRange(1, 7)
        self.spin_road_meander = self._double_spin(0.0, 1.0, 0.05, 2)
        self.chk_crossings = QCheckBox(tr("dialog.terrain.river_crossings"))
        self._water_field_rows = (
            ("dialog.terrain.rivers", self.spin_rivers),
            ("dialog.terrain.river_width", self.spin_river_width),
            ("dialog.terrain.river_meander", self.spin_river_meander),
            ("dialog.terrain.roads", self.spin_roads),
            ("dialog.terrain.road_width", self.spin_road_width),
            ("dialog.terrain.road_meander", self.spin_road_meander),
        )
        self._water_labels: Dict[str, QLabel] = {}
        for row, (key, widget) in enumerate(self._water_field_rows):
            label = QLabel(tr(key))
            grid.addWidget(label, row, 0)
            grid.addWidget(widget, row, 1)
            self._water_labels[key] = label
        grid.addWidget(self.chk_crossings, len(self._water_field_rows), 0, 1, 2)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        layout.addStretch(1)
        self.left_tabs.addTab(self._scroll_tab(page), tr("dialog.terrain.tab_water"))
        self.tab_water = self.left_tabs.widget(1)

    def _build_objects_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        self._obj_headers = (
            tr("dialog.terrain.obj_object"),
            tr("dialog.terrain.obj_density"),
            tr("dialog.terrain.obj_spacing"),
            tr("dialog.terrain.obj_cluster"),
        )
        self._obj_header_labels: List[QLabel] = []
        for col, text in enumerate(self._obj_headers):
            label = QLabel(text)
            grid.addWidget(label, 0, col)
            self._obj_header_labels.append(label)
        self.object_controls: Dict[str, Dict[str, QWidget]] = {}
        self._obj_name_labels: Dict[str, QLabel] = {}
        for row, category in enumerate(OBJECT_CATEGORIES, start=1):
            name_label = QLabel(_category_label(category))
            grid.addWidget(name_label, row, 0)
            self._obj_name_labels[category] = name_label
            density = self._double_spin(0.0, 1.0, 0.01, 2)
            spacing = QSpinBox()
            spacing.setRange(0, 16)
            cluster = self._double_spin(0.0, 1.0, 0.05, 2)
            grid.addWidget(density, row, 1)
            grid.addWidget(spacing, row, 2)
            grid.addWidget(cluster, row, 3)
            self.object_controls[category] = {
                "density": density,
                "min_spacing": spacing,
                "cluster": cluster,
            }
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)
        grid.setColumnStretch(3, 1)
        layout.addLayout(grid)
        layout.addStretch(1)
        self.left_tabs.addTab(self._scroll_tab(page), tr("dialog.terrain.tab_objects"))
        self.tab_objects = self.left_tabs.widget(2)

    def _build_resources_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(4)
        self.resources_note = QLabel(tr("dialog.terrain.resources_note"))
        self.resources_note.setWordWrap(True)
        self.resources_note.setProperty("role", "muted")
        layout.addWidget(self.resources_note)
        self.resource_rows: Dict[str, ResourceRowWidget] = {}
        ordered = list(RESOURCE_CATEGORIES)
        for category in ordered:
            row_widget = ResourceRowWidget(category)
            row_widget.choose_requested.connect(self._choose_resources)
            row_widget.clear_requested.connect(self._clear_resources)
            layout.addWidget(row_widget)
            self.resource_rows[category] = row_widget
            self._current_entries[category] = []
        layout.addStretch(1)
        self.left_tabs.addTab(self._scroll_tab(page), tr("dialog.terrain.tab_resources"))
        self.tab_resources = self.left_tabs.widget(3)

    def _build_layers_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        self.layers_note = QLabel(tr("dialog.terrain.layers_note"))
        self.layers_note.setWordWrap(True)
        self.layers_note.setProperty("role", "muted")
        layout.addWidget(self.layers_note)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        self.layer_combos: Dict[str, QComboBox] = {}
        self._layer_labels: Dict[str, QLabel] = {}
        for row, group in enumerate(("ground", "water", "objects")):
            label = QLabel(tr(f"dialog.terrain.layer_{group}"))
            grid.addWidget(label, row, 0)
            combo = QComboBox()
            grid.addWidget(combo, row, 1)
            self.layer_combos[group] = combo
            self._layer_labels[group] = label
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        layout.addStretch(1)
        self.left_tabs.addTab(self._scroll_tab(page), tr("dialog.terrain.tab_layers"))
        self.tab_layers = self.left_tabs.widget(4)

    @staticmethod
    def _double_spin(minimum: float, maximum: float, step: float, decimals: int) -> QDoubleSpinBox:
        spin = QDoubleSpinBox()
        spin.setRange(minimum, maximum)
        spin.setSingleStep(step)
        spin.setDecimals(decimals)
        return spin

    def _connect_theme(self) -> None:
        try:
            get_theme_manager().theme_changed.connect(self._on_theme_changed)
        except Exception:
            pass

    def _on_theme_changed(self, *_args) -> None:
        _style_primary_button(self.apply_button)
        self.preview_canvas.update()
        for row_widget in self.resource_rows.values():
            row_widget.update()

    # ------------------------------------------------------------------
    # Presets
    # ------------------------------------------------------------------
    def _populate_presets(self) -> None:
        self.combo_preset.blockSignals(True)
        self.combo_preset.clear()
        for key, preset in self.generator.presets.items():
            self.combo_preset.addItem(preset.name, key)
        self.combo_preset.blockSignals(False)

    def _preset_changed(self, _index: int) -> None:
        if self._loading_config:
            return
        preset = self.generator.presets.get(self.combo_preset.currentData())
        if preset:
            self._load_config(preset.config)
            self._update_preset_buttons()

    def _update_preset_buttons(self) -> None:
        key = str(self.combo_preset.currentData() or "")
        self.btn_delete_preset.setEnabled(key.startswith("custom_"))

    def _save_preset(self) -> None:
        key = f"custom_{len(self.generator.presets) + 1}"
        config = self._config()
        num = len(self.generator.presets) + 1
        preset_name = tr("terrain.custom_preset_name", num=num)
        self.generator.presets[key] = type(self.generator.presets["temperate"])(
            preset_name, config
        )
        self.combo_preset.addItem(preset_name, key)
        self.combo_preset.setCurrentIndex(self.combo_preset.count() - 1)
        self._update_preset_buttons()

    def _delete_preset(self) -> None:
        key = str(self.combo_preset.currentData() or "")
        if not self.generator.remove_preset(key):
            return
        self._populate_presets()
        self.combo_preset.setCurrentIndex(0)
        self._update_preset_buttons()

    # ------------------------------------------------------------------
    # Config load/save
    # ------------------------------------------------------------------
    def _load_config(self, config: TerrainConfig) -> None:
        self._loading_config = True
        try:
            self.spin_seed.setValue(config.seed)
            self.spin_scale.setValue(config.scale)
            self.spin_water.setValue(config.water_level)
            self.spin_mountain.setValue(config.mountain_level)
            self.spin_forest.setValue(config.forest_threshold)
            self.spin_dirt.setValue(config.dirt_amount)
            self.spin_beach.setValue(config.beach_width)
            self.spin_shallow.setValue(config.shallow_width)
            self.spin_rivers.setValue(config.river_count)
            self.spin_river_width.setValue(config.river_width)
            self.spin_river_meander.setValue(config.river_meander)
            self.spin_roads.setValue(config.road_count)
            self.spin_road_width.setValue(config.road_width)
            self.spin_road_meander.setValue(config.road_meander)
            self.chk_crossings.setChecked(config.river_crossings)
            for category, controls in self.object_controls.items():
                params = config.scatter.get(category, {})
                controls["density"].setValue(float(params.get("density", 0.0)))
                controls["min_spacing"].setValue(int(params.get("min_spacing", 1)))
                controls["cluster"].setValue(float(params.get("cluster", 0.0)))
            for category in RESOURCE_CATEGORIES:
                entries = [dict(entry) for entry in config.resources.get(category, [])]
                self._current_entries[category] = entries
                self._refresh_resource_row(category)
            if not config.resources and (config.tile_mappings or config.ruleset_ids):
                self.renderer.set_config(config)
            for group, combo in self.layer_combos.items():
                target = config.layer_routing.get(group, "")
                self._set_combo_data(combo, target)
        finally:
            self._loading_config = False
        self._update_preset_buttons()

    @staticmethod
    def _set_combo_data(combo: QComboBox, data: str) -> None:
        index = combo.findData(data)
        if index < 0 and data:
            combo.addItem(data, data)
            index = combo.findData(data)
        combo.setCurrentIndex(max(0, index))

    def _config(self) -> TerrainConfig:
        scatter: Dict[str, Dict[str, Any]] = {}
        for category, controls in self.object_controls.items():
            scatter[category] = {
                "density": controls["density"].value(),
                "min_spacing": controls["min_spacing"].value(),
                "cluster": controls["cluster"].value(),
            }
        routing = {
            group: str(combo.currentData() or "")
            for group, combo in self.layer_combos.items()
        }
        resources = {
            category: [dict(entry) for entry in entries]
            for category, entries in self._current_entries.items()
            if entries
        }
        return TerrainConfig(
            seed=self.spin_seed.value(),
            scale=self.spin_scale.value(),
            water_level=self.spin_water.value(),
            mountain_level=self.spin_mountain.value(),
            forest_threshold=self.spin_forest.value(),
            river_count=self.spin_rivers.value(),
            river_width=self.spin_river_width.value(),
            road_count=self.spin_roads.value(),
            road_width=self.spin_road_width.value(),
            resources=resources,
            scatter=scatter,
            layer_routing=routing,
            beach_width=self.spin_beach.value(),
            shallow_width=self.spin_shallow.value(),
            dirt_amount=self.spin_dirt.value(),
            river_meander=self.spin_river_meander.value(),
            road_meander=self.spin_road_meander.value(),
            river_crossings=self.chk_crossings.isChecked(),
        )

    # ------------------------------------------------------------------
    # Resource mapping rows
    # ------------------------------------------------------------------
    def _refresh_resource_row(self, category: str) -> None:
        entries = self._current_entries.get(category, [])
        thumb: Optional[QPixmap] = None
        if entries:
            first = entries[0]
            kind = first.get("kind")
            if kind == "tile":
                thumb = self.renderer.entry_pixmap(first, 38, 38)
            elif kind == "path" and self.autotile_engine is not None:
                autotile = self.autotile_engine.rpg_autotiles.get(str(first.get("autotile_id", "")))
                if autotile is not None:
                    try:
                        thumb = autotile.get_composite_preview_pixmap(38, self.asset_manager)
                    except Exception:
                        thumb = None
            elif kind == "stamp" and self.stamp_manager is not None:
                try:
                    thumb = self.stamp_manager.get_thumbnail(
                        str(first.get("stamp_id", "")), self.asset_manager, 38
                    )
                except Exception:
                    thumb = None
            else:
                thumb = self.renderer.entry_pixmap(first, 38, 38)
        row = self.resource_rows.get(category)
        if row is not None:
            row.set_entries(entries, thumb)

    def _choose_resources(self, category: str) -> None:
        dialog = ResourcePickerDialog(
            category,
            self._current_entries.get(category, []),
            self.asset_manager,
            self.autotile_engine,
            self.stamp_manager,
            self,
        )
        if dialog.exec():
            self._current_entries[category] = dialog.get_entries()
            self._refresh_resource_row(category)

    def _clear_resources(self, category: str) -> None:
        self._current_entries[category] = []
        self._refresh_resource_row(category)

    # ------------------------------------------------------------------
    # Layers
    # ------------------------------------------------------------------
    def _refresh_layer_combos(self) -> None:
        current = {
            group: str(combo.currentData() or "")
            for group, combo in getattr(self, "layer_combos", {}).items()
        }
        layers = []
        active_map = self.project.get_active_map()
        for layer in getattr(active_map, "layers", []):
            if getattr(layer, "is_group", False):
                continue
            layers.append(layer)
        for group in ("ground", "water", "objects"):
            combo = self.layer_combos.get(group)
            if combo is None:
                continue
            combo.blockSignals(True)
            combo.clear()
            combo.addItem(tr("dialog.terrain.layer_active"), "")
            for layer in layers:
                label = layer.name
                if getattr(layer, "locked", False):
                    label = f"{label} ({tr('dialog.terrain.layer_locked')})"
                combo.addItem(label, layer.id)
            group_name = tr(f"dialog.terrain.layer_{group}").rstrip(": ").strip()
            combo.addItem(
                tr("dialog.terrain.layer_new_named", name=group_name),
                "__new__",
            )
            target = current.get(group, "")
            index = combo.findData(target)
            if index < 0 and target and target != "__new__":
                combo.addItem(target, target)
                index = combo.findData(target)
            combo.setCurrentIndex(max(0, index))
            combo.blockSignals(False)

    # ------------------------------------------------------------------
    # Preview / generation
    # ------------------------------------------------------------------
    def _view_mode_changed(self, _index: int) -> None:
        self.preview_canvas.set_view_mode(str(self.combo_view_mode.currentData() or "schematic"))

    def _toggle_grid(self, checked: bool) -> None:
        self.preview_canvas.set_show_grid(checked)

    def _zoom_changed(self, _zoom: float) -> None:
        pass

    def _stamp_info(self) -> Dict[str, Dict[str, int]]:
        info: Dict[str, Dict[str, int]] = {}
        stamps = getattr(self.stamp_manager, "stamps", {}) if self.stamp_manager is not None else {}
        for stamp_id, stamp in stamps.items():
            info[stamp_id] = {
                "w": max(1, int(getattr(stamp, "width", 1))),
                "h": max(1, int(getattr(stamp, "height", 1))),
            }
        for entries in self._current_entries.values():
            for entry in entries:
                if entry.get("kind") == "stamp":
                    sid = str(entry.get("stamp_id", ""))
                    if sid and sid not in info:
                        info[sid] = {
                            "w": max(1, int(entry.get("w", 1) or 1)),
                            "h": max(1, int(entry.get("h", 1) or 1)),
                        }
        return info

    def preview_generation(self) -> None:
        if self._generation_running:
            return
        config = self._config()
        self.renderer.set_config(config)
        self._generation_running = True
        self.preview_button.setEnabled(False)
        self.status_label.setText(tr("dialog.terrain.status_generating"))
        task = TerrainGenerationTask(
            self.generator,
            self.project.map_width,
            self.project.map_height,
            config,
            self._stamp_info(),
        )
        task.signals.finished.connect(self._generation_finished)
        task.signals.failed.connect(self._generation_failed)
        self._generation_task = task
        QThreadPool.globalInstance().start(task)

    def _generation_finished(self, result: TerrainResult) -> None:
        self._generation_running = False
        self._generation_task = None
        self.preview_button.setEnabled(True)
        self.result = result
        self.preview_canvas.set_result(result)
        self._refresh_status(result)

    def _generation_failed(self, message: str) -> None:
        self._generation_running = False
        self._generation_task = None
        self.preview_button.setEnabled(True)
        QMessageBox.critical(
            self,
            tr("dialog.terrain.error_title"),
            tr("dialog.terrain.error_body", error=message),
        )

    def _refresh_status(self, result: TerrainResult) -> None:
        self.status_label.setText(
            tr(
                "dialog.terrain.status_preview_ready",
                width=result.width,
                height=result.height,
                objects=len(result.objects),
            )
        )

    def _randomize_seed_clicked(self) -> None:
        self.randomize_seed()

    def randomize_seed(self) -> None:
        self.spin_seed.setValue(random.randint(0, 2_147_483_647))
        self.preview_generation()

    def restore_previous(self) -> None:
        result = self.generator.restore_previous()
        if result is None:
            QMessageBox.information(
                self,
                tr("dialog.terrain.no_result_title"),
                tr("dialog.terrain.no_result_body"),
            )
            return
        self.result = result
        self.preview_canvas.set_result(result)
        self._refresh_status(result)

    def _layer_names(self) -> Dict[str, str]:
        return {
            group: tr(f"dialog.terrain.layer_{group}").rstrip(": ").strip()
            for group in ("ground", "water", "objects")
        }

    def apply_generation(self) -> None:
        config = self._config()
        if not config.has_any_mapping():
            QMessageBox.warning(
                self,
                tr("dialog.terrain.no_rules_title"),
                tr("dialog.terrain.no_rules_body"),
            )
            return
        layer = self.project.get_active_layer()
        if not layer or getattr(layer, "locked", False):
            QMessageBox.warning(
                self,
                tr("dialog.terrain.inactive_layer_title"),
                tr("dialog.terrain.inactive_layer_body"),
            )
            return
        for group, target in (config.layer_routing or {}).items():
            if target and target not in ("", "__new__"):
                target_layer = self.project.get_layer(target)
                if target_layer is not None and getattr(target_layer, "locked", False):
                    QMessageBox.warning(
                        self,
                        tr("dialog.terrain.inactive_layer_title"),
                        tr("dialog.terrain.inactive_layer_body"),
                    )
                    return
        if self.result is None:
            try:
                self.result = self.generator.generate(
                    self.project.map_width,
                    self.project.map_height,
                    config,
                    stamp_info=self._stamp_info(),
                )
            except Exception as exc:
                QMessageBox.critical(
                    self,
                    tr("dialog.terrain.error_title"),
                    tr("dialog.terrain.error_body", error=str(exc)),
                )
                return
            self.preview_canvas.set_result(self.result)
            self._refresh_status(self.result)
        self.renderer.set_config(config)
        command = TerrainApplyCommand(
            self.project,
            layer.id,
            self.result,
            config,
            self.autotile_engine,
            self.asset_manager,
            self.stamp_manager,
            self._layer_names(),
        )
        command.execute()
        self.history_manager.push(command)
        self.project.is_modified = True
        self.generated.emit(self.result)
        self._refresh_layer_combos()
        self.status_label.setText(
            tr(
                "dialog.terrain.status_applied",
                layers=len(command.layer_ids),
                objects=len(self.result.objects),
            )
        )

    # ------------------------------------------------------------------
    # Localization
    # ------------------------------------------------------------------
    def _apply_language(self, *_args) -> None:
        self.setWindowTitle(tr("dialog.terrain.title"))
        self.left_tabs.setTabText(0, tr("dialog.terrain.tab_terrain"))
        self.left_tabs.setTabText(1, tr("dialog.terrain.tab_water"))
        self.left_tabs.setTabText(2, tr("dialog.terrain.tab_objects"))
        self.left_tabs.setTabText(3, tr("dialog.terrain.tab_resources"))
        self.left_tabs.setTabText(4, tr("dialog.terrain.tab_layers"))
        self.lbl_preset.setText(tr("dialog.terrain.preset"))
        self.btn_save_preset.setText(tr("dialog.terrain.save_preset"))
        self.btn_delete_preset.setText(tr("dialog.terrain.delete_preset"))
        self.lbl_seed.setText(tr("dialog.terrain.seed"))
        self.btn_dice.setToolTip(tr("dialog.terrain.randomize_seed_tooltip"))
        for key, widget in self._terrain_field_rows:
            self._terrain_labels[key].setText(tr(key))
        for key, widget in self._water_field_rows:
            self._water_labels[key].setText(tr(key))
        self.chk_crossings.setText(tr("dialog.terrain.river_crossings"))
        for index, key in enumerate((
            "dialog.terrain.obj_object",
            "dialog.terrain.obj_density",
            "dialog.terrain.obj_spacing",
            "dialog.terrain.obj_cluster",
        )):
            self._obj_header_labels[index].setText(tr(key))
        for category, label in self._obj_name_labels.items():
            label.setText(_category_label(category))
        self.resources_note.setText(tr("dialog.terrain.resources_note"))
        for row_widget in self.resource_rows.values():
            row_widget.apply_language()
        self.layers_note.setText(tr("dialog.terrain.layers_note"))
        for group, label in self._layer_labels.items():
            label.setText(tr(f"dialog.terrain.layer_{group}"))
        self.lbl_preview_mode.setText(tr("dialog.terrain.preview_mode"))
        self.combo_view_mode.setItemText(0, tr("dialog.terrain.preview_schematic"))
        self.combo_view_mode.setItemText(1, tr("dialog.terrain.preview_actual"))
        self.chk_show_ground.setText(tr("dialog.terrain.show_ground"))
        self.chk_show_water.setText(tr("dialog.terrain.show_water"))
        self.chk_show_objects.setText(tr("dialog.terrain.show_objects"))
        self.chk_show_grid.setText(tr("dialog.terrain.show_grid"))
        self.btn_fit.setText(tr("dialog.terrain.fit_view"))
        self.preview_button.setText(tr("dialog.terrain.generate_preview"))
        self.randomize_button.setText(tr("dialog.terrain.randomize_seed"))
        self.restore_button.setText(tr("dialog.terrain.restore_previous"))
        self.apply_button.setText(tr("dialog.terrain.apply_layer"))
        self.close_button.setText(tr("button.close"))
        for category in RESOURCE_CATEGORIES:
            self._refresh_resource_row(category)
        self._sync_left_width()
        self._refresh_layer_combos()
