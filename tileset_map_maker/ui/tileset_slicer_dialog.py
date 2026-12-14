# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
from typing import Callable, Iterable, List, Optional, Tuple
from PyQt6.QtCore import QEvent, Qt, QRectF, QPointF, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLabel,
    QSpinBox,
    QPushButton,
    QWidget,
    QGroupBox,
    QScrollArea,
    QSizePolicy,
)
from PyQt6.QtGui import (
    QFontMetrics,
    QPainter,
    QColor,
    QPen,
    QBrush,
    QMouseEvent,
    QWheelEvent,
    QPaintEvent,
)

from ..models.asset import Asset, AssetType, TilesetConfig, SelectedSubTile
from ..core.asset_manager import AssetManager
from ..core.localization import get_localization, tr
from .widgets.switch_toggle import SwitchToggle
from .icons import IconFactory


class SlicerPreviewCanvas(QWidget):
    """
    Interactive sheet preview showing the full PNG, regular grid lines,
    incomplete edge fragments, cell hover details, and zoom/pan navigation.
    """
    cell_clicked = pyqtSignal(int, int)  # col, row
    cell_hovered = pyqtSignal(int, int)  # col, row

    def __init__(self, asset: Asset, asset_manager: AssetManager, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.asset = asset
        self.asset_manager = asset_manager
        self.pixmap = asset_manager.get_pixmap(asset.id)

        self.zoom: float = 1.0
        self.pan_offset = QPointF(20.0, 20.0)
        self.is_panning = False
        self.last_mouse_pos = QPointF()

        self.show_grid = True
        self.hover_cell: Optional[Tuple[int, int]] = None
        self.selected_col = 0
        self.selected_row = 0

        self.setMouseTracking(True)

    def set_zoom(self, zoom: float) -> None:
        self.zoom = max(0.2, min(zoom, 16.0))
        self.update()

    def fit_to_view(self) -> None:
        if self.width() <= 0 or self.height() <= 0 or self.asset.width <= 0 or self.asset.height <= 0:
            return
        margin = 30
        scale_x = (self.width() - margin * 2) / self.asset.width
        scale_y = (self.height() - margin * 2) / self.asset.height
        self.zoom = max(0.2, min(min(scale_x, scale_y), 4.0))

        cx = (self.width() - self.asset.width * self.zoom) / 2
        cy = (self.height() - self.asset.height * self.zoom) / 2
        self.pan_offset = QPointF(cx, cy)
        self.update()

    def screen_to_world(self, screen_pos: QPointF) -> QPointF:
        return (screen_pos - self.pan_offset) / self.zoom

    def world_to_cell(self, world_pos: QPointF) -> Optional[Tuple[int, int]]:
        if not self.asset.tileset_config:
            return None
        cfg = self.asset.tileset_config
        grid = cfg.compute_grid(self.asset.width, self.asset.height)

        x = world_pos.x() - cfg.start_x - cfg.margin_x
        y = world_pos.y() - cfg.start_y - cfg.margin_y
        step_w = cfg.tile_width + cfg.spacing_x
        step_h = cfg.tile_height + cfg.spacing_y

        if x < 0 or y < 0:
            return None

        col = int(x // step_w)
        row = int(y // step_h)

        if 0 <= col < grid["cols"] and 0 <= row < grid["rows"]:
            return col, row
        return None

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#121316"))

        if not self.pixmap or self.pixmap.isNull():
            painter.setPen(QColor("#ef4444"))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                tr("dialog.slicer.error", path=self.asset.file_path),
            )
            return

        w = self.asset.width
        h = self.asset.height
        cfg = self.asset.tileset_config or TilesetConfig()
        grid = cfg.compute_grid(w, h)

        painter.save()
        painter.translate(self.pan_offset)
        painter.scale(self.zoom, self.zoom)

        # 1. Checkerboard
        c1 = QColor("#1c1c22")
        c2 = QColor("#26262e")
        painter.fillRect(QRectF(0, 0, w, h), c1)
        painter.setBrush(QBrush(c2))
        painter.setPen(Qt.PenStyle.NoPen)
        sq = 16
        for y in range(0, h, sq):
            offset = 0 if (y // sq) % 2 == 0 else sq
            for x in range(offset, w, sq * 2):
                bw = min(sq, w - x)
                bh = min(sq, h - y)
                if bw > 0 and bh > 0:
                    painter.drawRect(x, y, bw, bh)

        # 2. Draw original PNG untouched
        painter.drawPixmap(QRectF(0, 0, w, h), self.pixmap, QRectF(0, 0, w, h))

        # 3. Incomplete edge remainder fragments (shaded hatched pattern)
        if grid["has_incomplete_edges"]:
            rem_brush = QBrush(QColor(0, 0, 0, 150))
            if grid["remainder_x"] > 0:
                rx = w - grid["remainder_x"]
                painter.fillRect(QRectF(rx, 0, grid["remainder_x"], h), rem_brush)
            if grid["remainder_y"] > 0:
                ry = h - grid["remainder_y"]
                painter.fillRect(QRectF(0, ry, w, grid["remainder_y"]), rem_brush)

        # 4. Regular Grid Lines (CRITICAL FIX: setBrush to NoBrush so cells are not filled with dark color)
        if self.show_grid:
            grid_pen = QPen(QColor(80, 140, 255, 140))
            grid_pen.setWidthF(1.0 / self.zoom)
            painter.setPen(grid_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)

            for c in range(grid["cols"]):
                for r in range(grid["rows"]):
                    tx, ty, tw, th = cfg.get_tile_rect(c, r)
                    painter.drawRect(QRectF(tx, ty, tw, th))

        # 5. Hover highlight
        if self.hover_cell:
            hc, hr = self.hover_cell
            hx, hy, hw, hh = cfg.get_tile_rect(hc, hr)
            hover_brush = QBrush(QColor(255, 255, 255, 40))
            painter.fillRect(QRectF(hx, hy, hw, hh), hover_brush)

        # 6. Selected cell highlight
        if 0 <= self.selected_col < grid["cols"] and 0 <= self.selected_row < grid["rows"]:
            sx, sy, sw, sh = cfg.get_tile_rect(self.selected_col, self.selected_row)
            painter.fillRect(QRectF(sx, sy, sw, sh), QColor(255, 215, 0, 70))
            sel_pen = QPen(QColor(255, 215, 0, 240))
            sel_pen.setWidthF(max(1.5, 2.0 / self.zoom))
            painter.setPen(sel_pen)
            painter.drawRect(QRectF(sx, sy, sw, sh))

        # Outer border
        painter.setPen(QPen(QColor(63, 63, 70), 1.0 / self.zoom))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(0, 0, w, h))

        painter.restore()

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta == 0:
            return
        factor = 1.15 if delta > 0 else (1.0 / 1.15)
        old_zoom = self.zoom
        new_zoom = max(0.2, min(self.zoom * factor, 16.0))
        if new_zoom == old_zoom:
            return

        mouse_pos = event.position()
        world_before = self.screen_to_world(mouse_pos)
        self.zoom = new_zoom
        world_after = self.screen_to_world(mouse_pos)
        self.pan_offset += (world_after - world_before) * self.zoom

        self.update()
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        self.last_mouse_pos = pos

        if event.button() == Qt.MouseButton.MiddleButton:
            self.is_panning = True
            event.accept()
            return

        if event.button() == Qt.MouseButton.LeftButton:
            world = self.screen_to_world(pos)
            cell = self.world_to_cell(world)
            if cell:
                self.selected_col, self.selected_row = cell
                self.cell_clicked.emit(cell[0], cell[1])
                self.update()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        pos = event.position()
        world = self.screen_to_world(pos)

        if self.is_panning:
            diff = pos - self.last_mouse_pos
            self.pan_offset += diff
            self.last_mouse_pos = pos
            self.update()
            event.accept()
            return

        prev_hover = self.hover_cell
        self.hover_cell = self.world_to_cell(world)
        if self.hover_cell != prev_hover:
            if self.hover_cell:
                self.cell_hovered.emit(self.hover_cell[0], self.hover_cell[1])
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton:
            self.is_panning = False
            event.accept()


class _BalancedPresetGrid(QWidget):
    """Balanced 3×2 (or 2×3 on ultra-narrow widths) grid of uniform checkable preset buttons.

    Fills 100% of available width with equal column widths, never produces 5+1 orphan rows,
    and highlights the currently active tile size.
    """

    def __init__(
        self,
        presets: Iterable[Tuple[int, int]],
        on_selected: Callable[[int, int], None],
        *,
        parent: Optional[QWidget] = None,
        unit_suffix: str = "px",
        spacing: int = 6,
    ):
        super().__init__(parent)
        self._presets: List[Tuple[int, int]] = list(presets)
        self._spacing = spacing
        self._columns = 3
        self.buttons: List[QPushButton] = []

        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(spacing)
        self._grid.setVerticalSpacing(spacing)

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        for pw, ph in self._presets:
            btn = QPushButton(f"{pw}×{ph}", self)
            btn.setCheckable(True)
            btn.setToolTip(f"{pw}×{ph} {unit_suffix}".strip())
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            btn.clicked.connect(lambda _checked=False, w=pw, h=ph: on_selected(w, h))
            self.buttons.append(btn)

        self._rebuild_grid(3)
        self.update_metrics()

    def _min_button_width(self) -> int:
        if not self.buttons:
            return 64
        fm = QFontMetrics(self.font())
        max_text_w = max(fm.horizontalAdvance(b.text()) for b in self.buttons)
        return max(64, max_text_w + 20)

    def update_metrics(self) -> None:
        if not self.buttons:
            return
        fm = QFontMetrics(self.font())
        btn_h = max(30, fm.height() + 12)
        min_w = self._min_button_width()
        accent = "#3b82f6"
        try:
            from .theme_manager import get_theme_manager
            theme = get_theme_manager().get_active_theme()
            if theme and getattr(theme, "accent", None):
                accent = theme.accent
        except Exception:
            pass
        checked_qss = (
            f"QPushButton:checked {{ border: 2px solid {accent}; font-weight: 700; }}"
        )
        for btn in self.buttons:
            btn.setMinimumWidth(min_w)
            btn.setFixedHeight(btn_h)
            btn.setStyleSheet(checked_qss)
        self._reflow_for_width(self.width())
        self.updateGeometry()

    def _rebuild_grid(self, columns: int) -> None:
        self._columns = columns
        while self._grid.count():
            self._grid.takeAt(0)
        for col in range(3):
            self._grid.setColumnStretch(col, 1 if col < columns else 0)
        for idx, btn in enumerate(self.buttons):
            r, c = divmod(idx, columns)
            self._grid.addWidget(btn, r, c)

    def _reflow_for_width(self, width: int) -> None:
        if width <= 0:
            return
        min_3col = 3 * self._min_button_width() + 2 * self._spacing
        target_cols = 2 if width < min_3col else 3
        if target_cols != self._columns:
            self._rebuild_grid(target_cols)

    def set_active_size(self, tile_w: int, tile_h: int) -> None:
        for (pw, ph), btn in zip(self._presets, self.buttons):
            btn.blockSignals(True)
            btn.setChecked(pw == tile_w and ph == tile_h)
            btn.blockSignals(False)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._reflow_for_width(event.size().width())

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (
            QEvent.Type.FontChange,
            QEvent.Type.StyleChange,
            QEvent.Type.ApplicationFontChange,
        ):
            self.update_metrics()


class TilesetSlicerDialog(QDialog):
    """
    Comprehensive Tileset Configuration & Grid Slicer Dialog.
    Enforces uniform regular grid cells, provides live info, and real-time interactive preview.
    """

    def __init__(self, asset: Asset, asset_manager: AssetManager, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.asset = asset
        self.asset_manager = asset_manager
        self.setWindowTitle(tr("dialog.slicer.title", name=asset.name))
        from .dock_manager import configure_resizable_dialog
        configure_resizable_dialog(self)
        self.resize(1000, 700)

        if not self.asset.tileset_config:
            self.asset.tileset_config = TilesetConfig(tile_width=32, tile_height=32)
            self.asset.asset_type = AssetType.TILESET
        if hasattr(self.asset_manager, "invalidate_asset_caches"):
            self.asset_manager.invalidate_asset_caches(self.asset.id)

        self.cfg = self.asset.tileset_config
        self._init_ui()
        self._hover_cell: Optional[Tuple[int, int]] = None
        get_localization().languageChanged.connect(self._apply_language)

    def _apply_language(self, _language: str) -> None:
        self.setWindowTitle(tr("dialog.slicer.title", name=self.asset.name))
        self.preset_group.setTitle(tr("dialog.slicer.presets"))
        self.dim_group.setTitle(tr("dialog.slicer.cell_size"))
        self.extra_group.setTitle(tr("dialog.slicer.grid_params"))
        self.info_group.setTitle(tr("dialog.slicer.file_info"))
        for lbl, key in self._form_label_keys:
            lbl.setText(tr(key))
        self.btn_reset.setText(f" {tr('dialog.slicer.reset')}")
        self.btn_cancel.setText(f" {tr('dialog.slicer.cancel')}")
        self.btn_ok.setText(f" {tr('dialog.slicer.apply')}")
        self.chk_grid.setText(tr("dialog.slicer.show_grid"))
        self.btn_fit.setText(f" {tr('dialog.slicer.fit')}")
        self._update_info()
        if self._hover_cell:
            self._on_cell_hovered(*self._hover_cell)
        else:
            self.lbl_cursor_info.setText(tr("dialog.slicer.hover_hint"))
        self._sync_responsive_metrics()
        self.canvas.update()

    def _add_aligned_spin_row(
        self,
        grid: QGridLayout,
        row_idx: int,
        label_key: str,
        spin: QSpinBox,
    ) -> None:
        lbl = QLabel(tr(label_key))
        lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        lbl.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._form_labels.append(lbl)
        self._form_label_keys.append((lbl, label_key))
        self._form_spins.append(spin)
        spin.setSuffix(" px")
        spin.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        grid.addWidget(lbl, row_idx, 0)
        grid.addWidget(spin, row_idx, 1)

    def _sync_responsive_metrics(self) -> None:
        fm = QFontMetrics(self.font())
        spin_h = max(30, fm.height() + 10)
        btn_h = max(32, fm.height() + 14)

        # Shared label column width so ALL numeric inputs start & end identically across both sections
        max_label_w = max(
            (fm.horizontalAdvance(lbl.text()) for lbl in self._form_labels),
            default=120,
        ) + 12
        for lbl in self._form_labels:
            lbl.setFixedWidth(max_label_w)

        min_spin_w = max(108, fm.horizontalAdvance("9999 px") + 38)
        for spin in self._form_spins:
            spin.setMinimumWidth(min_spin_w)
            spin.setFixedHeight(spin_h)

        self.preset_button_group.update_metrics()

        # Footer & Reset buttons sized from live fontMetrics so EN/PL never clips
        cancel_w = max(92, fm.horizontalAdvance(self.btn_cancel.text()) + 38)
        apply_w = max(140, fm.horizontalAdvance(self.btn_ok.text()) + 44)
        self.btn_cancel.setMinimumWidth(cancel_w)
        self.btn_cancel.setFixedHeight(btn_h)
        self.btn_ok.setMinimumWidth(apply_w)
        self.btn_ok.setFixedHeight(btn_h)
        self.btn_reset.setFixedHeight(btn_h)

        # Metadata label alignment in File & Grid Info
        info_key_w = max(
            (fm.horizontalAdvance(lbl.text()) for lbl in self._info_key_labels),
            default=90,
        ) + 8
        for lbl in self._info_key_labels:
            lbl.setMinimumWidth(info_key_w)

        # Compute optimal left column width from real content metrics + vertical scrollbar width
        self.ctrl_scroll.widget().adjustSize()
        sb_w = max(16, self.ctrl_scroll.verticalScrollBar().sizeHint().width())
        content_min_w = self.ctrl_scroll.widget().minimumSizeHint().width()
        needed_form_w = max_label_w + min_spin_w + 56
        needed_footer_w = cancel_w + apply_w + 20
        needed_preset_w = 3 * self.preset_button_group._min_button_width() + 56
        target_left_w = max(
            356,
            min(540, max(content_min_w, needed_form_w, needed_footer_w, needed_preset_w) + sb_w + 14),
        )
        self.ctrl_panel.setMinimumWidth(min(320, target_left_w))
        self.ctrl_panel.setMaximumWidth(target_left_w + 40)
        self.ctrl_panel.setFixedWidth(target_left_w)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (
            QEvent.Type.FontChange,
            QEvent.Type.StyleChange,
            QEvent.Type.ApplicationFontChange,
        ) and hasattr(self, "ctrl_panel"):
            self._sync_responsive_metrics()

    def _init_ui(self) -> None:
        self._form_labels: List[QLabel] = []
        self._form_label_keys: List[Tuple[QLabel, str]] = []
        self._form_spins: List[QSpinBox] = []
        self._info_key_labels: List[QLabel] = []

        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(12)

        # Left panel: Scrollable settings controls + pinned bottom action buttons
        self.ctrl_panel = QWidget()
        ctrl_outer = QVBoxLayout(self.ctrl_panel)
        ctrl_outer.setContentsMargins(0, 0, 0, 0)
        ctrl_outer.setSpacing(8)

        self.ctrl_scroll = QScrollArea(self.ctrl_panel)
        self.ctrl_scroll.setWidgetResizable(True)
        self.ctrl_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.ctrl_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.ctrl_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        ctrl_content = QWidget()
        ctrl_layout = QVBoxLayout(ctrl_content)
        ctrl_layout.setContentsMargins(0, 0, 10, 0)
        ctrl_layout.setSpacing(10)

        # 1. Quick Grid Size Presets (balanced 3×2 grid, 2×3 if ultra-narrow — never 5+1)
        self.preset_group = QGroupBox(tr("dialog.slicer.presets"))
        preset_layout = QVBoxLayout(self.preset_group)
        preset_layout.setContentsMargins(10, 12, 10, 10)
        self.preset_button_group = _BalancedPresetGrid(
            [(16, 16), (24, 24), (32, 32), (32, 48), (48, 48), (64, 64)],
            self._set_preset_size,
            parent=self.preset_group,
            unit_suffix="px",
        )
        preset_layout.addWidget(self.preset_button_group)
        ctrl_layout.addWidget(self.preset_group)

        # 2. Cell Size (shared aligned 2-column grid)
        self.dim_group = QGroupBox(tr("dialog.slicer.cell_size"))
        dim_grid = QGridLayout(self.dim_group)
        dim_grid.setContentsMargins(10, 12, 10, 10)
        dim_grid.setHorizontalSpacing(10)
        dim_grid.setVerticalSpacing(8)
        dim_grid.setColumnStretch(0, 0)
        dim_grid.setColumnStretch(1, 1)

        self.spin_w = QSpinBox()
        self.spin_w.setRange(4, 512)
        self.spin_w.setValue(self.cfg.tile_width)
        self.spin_w.valueChanged.connect(self._on_param_changed)
        self._add_aligned_spin_row(dim_grid, 0, "dialog.slicer.tile_width", self.spin_w)

        self.spin_h = QSpinBox()
        self.spin_h.setRange(4, 512)
        self.spin_h.setValue(self.cfg.tile_height)
        self.spin_h.valueChanged.connect(self._on_param_changed)
        self._add_aligned_spin_row(dim_grid, 1, "dialog.slicer.tile_height", self.spin_h)

        ctrl_layout.addWidget(self.dim_group)

        # 3. Additional Grid Parameters (same shared aligned 2-column grid)
        self.extra_group = QGroupBox(tr("dialog.slicer.grid_params"))
        extra_grid = QGridLayout(self.extra_group)
        extra_grid.setContentsMargins(10, 12, 10, 10)
        extra_grid.setHorizontalSpacing(10)
        extra_grid.setVerticalSpacing(8)
        extra_grid.setColumnStretch(0, 0)
        extra_grid.setColumnStretch(1, 1)

        self.spin_margin_x = QSpinBox()
        self.spin_margin_x.setRange(0, 256)
        self.spin_margin_x.setValue(self.cfg.margin_x)
        self.spin_margin_x.valueChanged.connect(self._on_param_changed)
        self._add_aligned_spin_row(extra_grid, 0, "dialog.slicer.margin_x", self.spin_margin_x)

        self.spin_margin_y = QSpinBox()
        self.spin_margin_y.setRange(0, 256)
        self.spin_margin_y.setValue(self.cfg.margin_y)
        self.spin_margin_y.valueChanged.connect(self._on_param_changed)
        self._add_aligned_spin_row(extra_grid, 1, "dialog.slicer.margin_y", self.spin_margin_y)

        self.spin_spacing_x = QSpinBox()
        self.spin_spacing_x.setRange(0, 256)
        self.spin_spacing_x.setValue(self.cfg.spacing_x)
        self.spin_spacing_x.valueChanged.connect(self._on_param_changed)
        self._add_aligned_spin_row(extra_grid, 2, "dialog.slicer.spacing_x", self.spin_spacing_x)

        self.spin_spacing_y = QSpinBox()
        self.spin_spacing_y.setRange(0, 256)
        self.spin_spacing_y.setValue(self.cfg.spacing_y)
        self.spin_spacing_y.valueChanged.connect(self._on_param_changed)
        self._add_aligned_spin_row(extra_grid, 3, "dialog.slicer.spacing_y", self.spin_spacing_y)

        self.spin_start_x = QSpinBox()
        self.spin_start_x.setRange(0, 512)
        self.spin_start_x.setValue(self.cfg.start_x)
        self.spin_start_x.valueChanged.connect(self._on_param_changed)
        self._add_aligned_spin_row(extra_grid, 4, "dialog.slicer.start_x", self.spin_start_x)

        self.spin_start_y = QSpinBox()
        self.spin_start_y.setRange(0, 512)
        self.spin_start_y.setValue(self.cfg.start_y)
        self.spin_start_y.valueChanged.connect(self._on_param_changed)
        self._add_aligned_spin_row(extra_grid, 5, "dialog.slicer.start_y", self.spin_start_y)

        ctrl_layout.addWidget(self.extra_group)

        # 4. File and Grid Information (structured key-value grid + full-width wrapped status)
        self.info_group = QGroupBox(tr("dialog.slicer.file_info"))
        info_v = QVBoxLayout(self.info_group)
        info_v.setContentsMargins(10, 12, 10, 10)
        info_v.setSpacing(6)

        info_grid = QGridLayout()
        info_grid.setContentsMargins(0, 0, 0, 0)
        info_grid.setHorizontalSpacing(8)
        info_grid.setVerticalSpacing(4)
        info_grid.setColumnStretch(0, 0)
        info_grid.setColumnStretch(1, 1)

        self._info_val_labels: List[QLabel] = []
        self._info_key_defs = [
            "dialog.slicer.resolution",
            "dialog.slicer.format",
            "dialog.slicer.grid",
            "dialog.slicer.full_cells",
        ]
        for r_idx, key in enumerate(self._info_key_defs):
            k_lbl = QLabel(tr(key))
            k_lbl.setStyleSheet("font-weight: 600;")
            k_lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            v_lbl = QLabel("")
            v_lbl.setWordWrap(True)
            v_lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            v_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            self._info_key_labels.append(k_lbl)
            self._info_val_labels.append(v_lbl)
            info_grid.addWidget(k_lbl, r_idx, 0)
            info_grid.addWidget(v_lbl, r_idx, 1)
        info_v.addLayout(info_grid)

        self.lbl_info = QLabel()
        self.lbl_info.setWordWrap(True)
        self.lbl_info.setTextFormat(Qt.TextFormat.RichText)
        self.lbl_info.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        info_v.addWidget(self.lbl_info)
        ctrl_layout.addWidget(self.info_group)

        # Reset defaults button
        self.btn_reset = QPushButton(f" {tr('dialog.slicer.reset')}")
        self.btn_reset.setIcon(IconFactory.get_icon("refresh", 14))
        self.btn_reset.clicked.connect(self._reset_defaults)
        ctrl_layout.addWidget(self.btn_reset)

        ctrl_layout.addStretch()
        self.ctrl_scroll.setWidget(ctrl_content)
        ctrl_outer.addWidget(self.ctrl_scroll, 1)

        # Pinned Action Buttons (always visible at bottom of left column)
        btn_layout = QHBoxLayout()
        btn_layout.setContentsMargins(0, 4, 0, 0)
        btn_layout.setSpacing(8)
        self.btn_cancel = QPushButton(f" {tr('dialog.slicer.cancel')}")
        self.btn_cancel.setIcon(IconFactory.get_icon("close", 14))
        self.btn_cancel.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.btn_cancel.clicked.connect(self.reject)

        self.btn_ok = QPushButton(f" {tr('dialog.slicer.apply')}")
        self.btn_ok.setIcon(IconFactory.get_icon("check", 16))
        self.btn_ok.setProperty("class", "primary")
        self.btn_ok.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.btn_ok.clicked.connect(self._on_apply)

        btn_layout.addWidget(self.btn_cancel)
        btn_layout.addWidget(self.btn_ok)
        ctrl_outer.addLayout(btn_layout)

        main_layout.addWidget(self.ctrl_panel)

        # Right panel: Interactive Canvas (maximum space)
        right_container = QWidget()
        right_layout = QVBoxLayout(right_container)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(6)

        # Top Canvas toolbar
        canv_tools = QHBoxLayout()
        canv_tools.setSpacing(8)
        self.chk_grid = SwitchToggle(tr("dialog.slicer.show_grid"), checked=True)
        self.chk_grid.toggled.connect(self._toggle_grid)
        canv_tools.addWidget(self.chk_grid)

        self.btn_fit = QPushButton(f" {tr('dialog.slicer.fit')}")
        self.btn_fit.setIcon(IconFactory.get_icon("fit", 16))
        self.btn_fit.clicked.connect(self._fit_canvas)
        canv_tools.addWidget(self.btn_fit)

        canv_tools.addStretch()
        self.lbl_cursor_info = QLabel(tr("dialog.slicer.hover_hint"))
        self.lbl_cursor_info.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        canv_tools.addWidget(self.lbl_cursor_info)
        right_layout.addLayout(canv_tools)

        self.canvas = SlicerPreviewCanvas(self.asset, self.asset_manager)
        self.canvas.cell_clicked.connect(self._on_cell_clicked)
        self.canvas.cell_hovered.connect(self._on_cell_hovered)
        right_layout.addWidget(self.canvas, 1)

        main_layout.addWidget(right_container, 1)

        self._update_info()
        self._sync_responsive_metrics()

    def _set_preset_size(self, w: int, h: int) -> None:
        self.spin_w.setValue(w)
        self.spin_h.setValue(h)

    def _on_param_changed(self) -> None:
        self.cfg.tile_width = self.spin_w.value()
        self.cfg.tile_height = self.spin_h.value()
        self.cfg.margin_x = self.spin_margin_x.value()
        self.cfg.margin_y = self.spin_margin_y.value()
        self.cfg.spacing_x = self.spin_spacing_x.value()
        self.cfg.spacing_y = self.spin_spacing_y.value()
        self.cfg.start_x = self.spin_start_x.value()
        self.cfg.start_y = self.spin_start_y.value()

        self._update_info()
        self.canvas.update()

    def _reset_defaults(self) -> None:
        self.spin_w.setValue(32)
        self.spin_h.setValue(32)
        self.spin_margin_x.setValue(0)
        self.spin_margin_y.setValue(0)
        self.spin_spacing_x.setValue(0)
        self.spin_spacing_y.setValue(0)
        self.spin_start_x.setValue(0)
        self.spin_start_y.setValue(0)

    def _update_info(self) -> None:
        self.preset_button_group.set_active_size(self.cfg.tile_width, self.cfg.tile_height)
        grid = self.cfg.compute_grid(self.asset.width, self.asset.height)
        fi = self.asset.file_info or {}
        mode = fi.get("mode", "RGBA")
        fmt = fi.get("format", "PNG")
        alpha = (
            tr("dialog.slicer.alpha_yes")
            if fi.get("has_alpha", True)
            else tr("dialog.slicer.alpha_no")
        )

        for lbl, key in zip(self._info_key_labels, self._info_key_defs):
            lbl.setText(tr(key))

        values = [
            f"{self.asset.width} × {self.asset.height} px",
            f"{fmt} ({mode}, {alpha})",
            f"{grid['cols']} × {grid['rows']}",
            str(grid["total_cells"]),
        ]
        for v_lbl, text in zip(self._info_val_labels, values):
            v_lbl.setText(text)

        if grid["has_incomplete_edges"]:
            rem_details = []
            if grid["remainder_x"] > 0:
                rem_details.append(
                    tr("dialog.slicer.remainder_right", size=grid["remainder_x"])
                )
            if grid["remainder_y"] > 0:
                rem_details.append(
                    tr("dialog.slicer.remainder_bottom", size=grid["remainder_y"])
                )
            status_html = (
                "<span style='color: #d97706; font-weight: 600;'>"
                + tr("dialog.slicer.remainder", details=", ".join(rem_details))
                + "</span>"
            )
        else:
            status_html = (
                "<span style='color: #16a34a; font-weight: 600;'>"
                + tr("dialog.slicer.perfect")
                + "</span>"
            )

        self.lbl_info.setText(status_html)

    def _on_cell_clicked(self, col: int, row: int) -> None:
        grid = self.cfg.compute_grid(self.asset.width, self.asset.height)
        idx = row * grid["cols"] + col + 1
        self.lbl_cursor_info.setText(
            tr(
                "dialog.slicer.selected",
                col=col,
                row=row,
                index=idx,
                total=grid["total_cells"],
            )
        )

    def _on_cell_hovered(self, col: int, row: int) -> None:
        self._hover_cell = (col, row)
        grid = self.cfg.compute_grid(self.asset.width, self.asset.height)
        idx = row * grid["cols"] + col + 1
        self.lbl_cursor_info.setText(
            tr("dialog.slicer.cursor", col=col, row=row, index=idx)
        )

    def _toggle_grid(self, checked: bool) -> None:
        self.canvas.show_grid = checked
        self.canvas.update()

    def _fit_canvas(self) -> None:
        self.canvas.fit_to_view()

    def _on_apply(self) -> None:
        self.asset.asset_type = AssetType.TILESET
        if hasattr(self.asset_manager, "invalidate_asset_caches"):
            self.asset_manager.invalidate_asset_caches(self.asset.id)
        c = self.canvas.selected_col
        r = self.canvas.selected_row
        sx, sy, sw, sh = self.asset.get_tile_rect(c, r)

        sub_tile = SelectedSubTile(
            asset_id=self.asset.id,
            col=c,
            row=r,
            sub_x=sx,
            sub_y=sy,
            sub_w=sw,
            sub_h=sh,
            tile_width=self.cfg.tile_width,
            tile_height=self.cfg.tile_height,
            spacing_x=self.cfg.spacing_x,
            spacing_y=self.cfg.spacing_y,
        )
        self.asset_manager.select_asset(self.asset, sub_tile)
        self.accept()
