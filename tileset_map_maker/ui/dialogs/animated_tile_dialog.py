# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Dedicated dialog for creating Animated Tiles & Multi-Tile Animated Objects
(doors, gates, chests, torches, flags, fountains) directly from Tileset Preview,
without going through the Paths / Autotile generator."""

from typing import Dict, List, Optional, Tuple

from PyQt6.QtCore import QRect, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from ...core.animation import (
    AnimationDefinition,
    AnimationFrame,
    slice_spritesheet_frames,
)
from ...core.asset_manager import AssetManager
from ...core.localization import tr
from ...models.asset import Asset, TilesetConfig
from ...models.layer import ItemType, MapItem
from ...models.stamp import StampPreset
from ..dock_manager import configure_resizable_dialog
from ..widgets.animation_timeline import (
    AnimatedSpritePreviewWidget,
    AnimationTimelineWidget,
    draw_spritesheet_frame_overlay,
)


class _SpritesheetRegionView(QWidget):
    """Compact interactive spritesheet view showing grid, selection, and live frame divisions."""

    region_changed = pyqtSignal(int, int, int, int)

    def __init__(self, pixmap: QPixmap, tw: int, th: int, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.pixmap = pixmap
        self.tw = max(4, int(tw))
        self.th = max(4, int(th))
        self.zoom = 1.0
        if not pixmap.isNull():
            # Pick a comfortable zoom so small spritesheets are easy to read
            self.zoom = 2.0 if max(pixmap.width(), pixmap.height()) <= 256 else 1.0
            self.setFixedSize(
                max(64, int(pixmap.width() * self.zoom)),
                max(64, int(pixmap.height() * self.zoom)),
            )
        self.sel_col = 0
        self.sel_row = 0
        self.sel_w = 1
        self.sel_h = 1
        self._dragging = False
        self._anchor = (0, 0)
        self.overlay_frames: List[AnimationFrame] = []
        self.overlay_active_idx: int = -1
        self.overlay_layout: str = "auto"

    def set_selection(self, col: int, row: int, w: int, h: int) -> None:
        self.sel_col = max(0, int(col))
        self.sel_row = max(0, int(row))
        self.sel_w = max(1, int(w))
        self.sel_h = max(1, int(h))
        self.update()

    def _cell_at(self, pos) -> Tuple[int, int]:
        max_c = max(1, self.pixmap.width() // self.tw)
        max_r = max(1, self.pixmap.height() // self.th)
        c = max(0, min(max_c - 1, int(pos.x() / (self.tw * self.zoom))))
        r = max(0, min(max_r - 1, int(pos.y() / (self.th * self.zoom))))
        return c, r

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self.pixmap.isNull():
            c, r = self._cell_at(event.position())
            self._dragging = True
            self._anchor = (c, r)
            self.set_selection(c, r, 1, 1)

    def mouseMoveEvent(self, event) -> None:
        if self._dragging:
            c, r = self._cell_at(event.position())
            ac, ar = self._anchor
            c0, c1 = min(ac, c), max(ac, c)
            r0, r1 = min(ar, r), max(ar, r)
            self.set_selection(c0, r0, c1 - c0 + 1, r1 - r0 + 1)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self.region_changed.emit(self.sel_col, self.sel_row, self.sel_w, self.sel_h)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        p.fillRect(self.rect(), QColor("#18181b"))
        if self.pixmap.isNull():
            p.end()
            return

        p.save()
        p.scale(self.zoom, self.zoom)
        p.drawPixmap(0, 0, self.pixmap)

        # Subtle tile grid
        pen = QPen(QColor(255, 255, 255, 40), 1)
        pen.setCosmetic(True)
        p.setPen(pen)
        pw, ph = self.pixmap.width(), self.pixmap.height()
        for x in range(0, pw + 1, self.tw):
            p.drawLine(x, 0, x, ph)
        for y in range(0, ph + 1, self.th):
            p.drawLine(0, y, pw, y)

        # Selection outline
        sr = QRect(
            self.sel_col * self.tw,
            self.sel_row * self.th,
            self.sel_w * self.tw,
            self.sel_h * self.th,
        )
        from ..styles import get_canvas_theme_colors

        accent_c = QColor(get_canvas_theme_colors().get("selection_border", "#3b82f6"))
        fill_c = QColor(accent_c)
        fill_c.setAlpha(48)
        p.fillRect(sr, fill_c)
        sel_pen = QPen(accent_c, 2)
        sel_pen.setCosmetic(True)
        p.setPen(sel_pen)
        p.drawRect(sr.adjusted(1, 1, -1, -1))

        if self.overlay_frames:
            draw_spritesheet_frame_overlay(
                p,
                self.overlay_frames,
                scale=1.0,
                offset_x=0.0,
                offset_y=0.0,
                active_index=self.overlay_active_idx,
                layout_name=self.overlay_layout,
            )
        p.restore()
        p.end()


class AnimatedTileDialog(QDialog):
    """
    Create Animated Tile / Multi-Tile Animated Object dialog.
    Produces a synchronized `StampPreset` that can be stamped directly onto maps.
    """

    def __init__(
        self,
        asset_manager: AssetManager,
        asset: Asset,
        sel_col: int = 0,
        sel_row: int = 0,
        sel_w_tiles: int = 1,
        sel_h_tiles: int = 1,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.asset_manager = asset_manager
        self.asset = asset
        cfg = asset.tileset_config or TilesetConfig(tile_width=32, tile_height=32)
        self.tw = max(4, int(cfg.tile_width))
        self.th = max(4, int(cfg.tile_height))
        self.sel_col = max(0, int(sel_col))
        self.sel_row = max(0, int(sel_row))
        self.sel_w = max(1, int(sel_w_tiles))
        self.sel_h = max(1, int(sel_h_tiles))

        self._manual_frames: List[AnimationFrame] = []
        self._last_slice = None
        self._syncing = False
        self._current_definition: Optional[AnimationDefinition] = None
        self.result_stamp: Optional[StampPreset] = None

        self.setWindowTitle(tr("anim.dialog.title"))
        configure_resizable_dialog(self)
        self.setMinimumSize(760, 520)
        self.resize(880, 600)

        self._build_ui()
        self._rebuild_frames()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)

        # ---- LEFT: Spritesheet picker + configuration ----
        left_w = QWidget(self)
        left_l = QVBoxLayout(left_w)
        left_l.setContentsMargins(0, 0, 6, 0)
        left_l.setSpacing(8)

        pm = self.asset_manager.get_pixmap(self.asset.id) or QPixmap()
        self.sheet_view = _SpritesheetRegionView(pm, self.tw, self.th, left_w)
        self.sheet_view.set_selection(self.sel_col, self.sel_row, self.sel_w, self.sel_h)
        self.sheet_view.region_changed.connect(self._on_region_changed)

        scroll = QScrollArea(left_w)
        scroll.setWidget(self.sheet_view)
        scroll.setWidgetResizable(False)
        scroll.setMinimumHeight(200)
        left_l.addWidget(scroll, 2)

        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(6)

        self.edit_name = QLineEdit(f"{self.asset.name} Animated", left_w)
        form.addRow(tr("anim.dialog.name"), self.edit_name)

        self.cmb_layout = QComboBox(left_w)
        self.cmb_layout.addItem(tr("anim.layout_auto"), "auto")
        self.cmb_layout.addItem(tr("path_gen.animation_layout_horizontal"), "horizontal")
        self.cmb_layout.addItem(tr("path_gen.animation_layout_vertical"), "vertical")
        self.cmb_layout.addItem(tr("path_gen.animation_layout_grid"), "grid")
        self.cmb_layout.addItem(tr("path_gen.animation_layout_manual"), "manual")
        form.addRow(tr("path_gen.animation_layout"), self.cmb_layout)

        fs_row = QHBoxLayout()
        fs_row.setContentsMargins(0, 0, 0, 0)
        fs_row.setSpacing(4)
        self.spin_fw = QSpinBox(left_w)
        self.spin_fw.setRange(1, 32)
        self.spin_fw.setValue(1)
        self.spin_fh = QSpinBox(left_w)
        self.spin_fh.setRange(1, 32)
        self.spin_fh.setValue(1)
        self.chk_auto_size = QCheckBox(tr("anim.auto_detect_size"), left_w)
        self.chk_auto_size.setChecked(True)
        fs_row.addWidget(self.spin_fw)
        fs_row.addWidget(QLabel("×", left_w))
        fs_row.addWidget(self.spin_fh)
        fs_row.addWidget(self.chk_auto_size)
        fs_row.addStretch(1)
        form.addRow(tr("anim.frame_size"), fs_row)

        self.spin_count = QSpinBox(left_w)
        self.spin_count.setRange(1, 64)
        self.spin_count.setValue(4)
        form.addRow(tr("path_gen.animation_frame_count"), self.spin_count)

        self.cmb_playback = QComboBox(left_w)
        self.cmb_playback.addItem(tr("path_gen.animation_loop"), "loop")
        self.cmb_playback.addItem(tr("path_gen.animation_once"), "once")
        self.cmb_playback.addItem(tr("path_gen.animation_ping_pong"), "ping_pong")
        self.cmb_playback.addItem(tr("anim.playback_reverse"), "reverse")
        form.addRow(tr("path_gen.animation_playback"), self.cmb_playback)

        self.spin_duration = QSpinBox(left_w)
        self.spin_duration.setRange(1, 60000)
        self.spin_duration.setValue(220)
        self.spin_duration.setSuffix(" ms")
        form.addRow(tr("path_gen.animation_duration"), self.spin_duration)

        self.spin_speed = QDoubleSpinBox(left_w)
        self.spin_speed.setRange(0.05, 10.0)
        self.spin_speed.setSingleStep(0.25)
        self.spin_speed.setValue(1.0)
        form.addRow(tr("path_gen.animation_speed"), self.spin_speed)

        self.cmb_sync = QComboBox(left_w)
        self.cmb_sync.addItem(tr("path_gen.animation_sync_global"), "global")
        self.cmb_sync.addItem(tr("path_gen.animation_sync_independent"), "independent")
        self.cmb_sync.addItem(tr("path_gen.animation_sync_phase"), "phase")
        form.addRow(tr("path_gen.animation_sync"), self.cmb_sync)

        left_l.addLayout(form)

        # Validation banner + Apply Suggested
        val_row = QHBoxLayout()
        self.lbl_validation = QLabel("", left_w)
        self.lbl_validation.setWordWrap(True)
        self.lbl_validation.setStyleSheet("font-size: 11px;")
        self.btn_apply_suggested = QPushButton(tr("anim.apply_suggested"), left_w)
        self.btn_apply_suggested.setVisible(False)
        self.btn_apply_suggested.clicked.connect(self._apply_suggested)
        val_row.addWidget(self.lbl_validation, 1)
        val_row.addWidget(self.btn_apply_suggested)
        left_l.addLayout(val_row)

        splitter.addWidget(left_w)

        # ---- RIGHT: Anchored Live Preview + Controls + Timeline ----
        right_w = QWidget(self)
        right_l = QVBoxLayout(right_w)
        right_l.setContentsMargins(6, 0, 0, 0)
        right_l.setSpacing(8)

        self.preview = AnimatedSpritePreviewWidget(self.asset_manager, right_w)
        self.preview.current_frame_changed.connect(self._on_preview_frame_changed)
        right_l.addWidget(self.preview, 2)

        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(4)
        self.btn_play = QPushButton(tr("path_gen.animation_play"), right_w)
        self.btn_pause = QPushButton(tr("path_gen.animation_pause"), right_w)
        self.btn_stop = QPushButton(tr("path_gen.animation_stop"), right_w)
        self.btn_prev = QPushButton(tr("path_gen.animation_previous"), right_w)
        self.btn_next = QPushButton(tr("path_gen.animation_next"), right_w)
        for b in (self.btn_play, self.btn_pause, self.btn_stop, self.btn_prev, self.btn_next):
            ctrl_row.addWidget(b)
        ctrl_row.addStretch(1)
        ctrl_row.addWidget(QLabel(tr("anim.preview_speed"), right_w))
        self.spin_preview_speed = QDoubleSpinBox(right_w)
        self.spin_preview_speed.setRange(0.05, 10.0)
        self.spin_preview_speed.setSingleStep(0.25)
        self.spin_preview_speed.setValue(1.0)
        self.spin_preview_speed.setToolTip(tr("anim.preview_speed_tooltip"))
        ctrl_row.addWidget(self.spin_preview_speed)
        right_l.addLayout(ctrl_row)

        self.timeline = AnimationTimelineWidget(self.asset_manager, right_w)
        self.timeline.frame_selected.connect(self._on_timeline_frame_selected)
        self.timeline.frames_changed.connect(self._on_timeline_edited)
        self.timeline.add_frame_requested.connect(self._on_timeline_add_frame)
        right_l.addWidget(self.timeline)

        splitter.addWidget(right_w)
        splitter.setSizes([430, 430])
        root.addWidget(splitter, 1)

        # Footer buttons
        footer = QHBoxLayout()
        footer.addStretch(1)
        self.btn_cancel = QPushButton(tr("button.cancel"), self)
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_create = QPushButton(tr("anim.dialog.create_and_paint"), self)
        self.btn_create.setDefault(True)
        self.btn_create.clicked.connect(self._on_accept)
        footer.addWidget(self.btn_cancel)
        footer.addWidget(self.btn_create)
        root.addLayout(footer)

        # Signals
        self.cmb_layout.currentIndexChanged.connect(self._rebuild_frames)
        self.chk_auto_size.toggled.connect(self._rebuild_frames)
        self.spin_fw.valueChanged.connect(self._rebuild_frames)
        self.spin_fh.valueChanged.connect(self._rebuild_frames)
        self.spin_count.valueChanged.connect(self._rebuild_frames)
        self.cmb_playback.currentIndexChanged.connect(self._update_definition_only)
        self.spin_duration.valueChanged.connect(self._on_uniform_duration_changed)
        self.spin_speed.valueChanged.connect(self._update_definition_only)
        self.cmb_sync.currentIndexChanged.connect(self._update_definition_only)

        self.btn_play.clicked.connect(self.preview.scheduler.play)
        self.btn_pause.clicked.connect(self.preview.scheduler.pause)
        self.btn_stop.clicked.connect(self.preview.scheduler.stop)
        self.btn_prev.clicked.connect(
            lambda: self.preview.scheduler.step_previous(self._current_definition)
        )
        self.btn_next.clicked.connect(
            lambda: self.preview.scheduler.step_next(self._current_definition)
        )
        self.spin_preview_speed.valueChanged.connect(
            lambda v: setattr(self.preview.scheduler, "preview_speed", float(v))
        )

    def _on_region_changed(self, col: int, row: int, w: int, h: int) -> None:
        self.sel_col, self.sel_row, self.sel_w, self.sel_h = col, row, w, h
        self._rebuild_frames()

    def _on_preview_frame_changed(self, idx: int) -> None:
        self.timeline.set_active_play_index(idx)
        self.sheet_view.overlay_active_idx = idx
        self.sheet_view.update()

    def _on_timeline_frame_selected(self, idx: int) -> None:
        self.preview.scheduler.set_preview_frame(idx)
        self.sheet_view.overlay_active_idx = idx
        self.sheet_view.update()

    def _on_timeline_edited(self) -> None:
        if self._syncing:
            return
        self._manual_frames = self.timeline.get_frames()
        self._update_definition_only(use_timeline=True)

    def _on_timeline_add_frame(self) -> None:
        new_f = AnimationFrame(
            asset_id=self.asset.id,
            source_x=self.sel_col * self.tw,
            source_y=self.sel_row * self.th,
            source_w=self.sel_w * self.tw,
            source_h=self.sel_h * self.th,
            duration_ms=int(self.spin_duration.value()),
            frame_w_tiles=self.sel_w,
            frame_h_tiles=self.sel_h,
        )
        frames = self.timeline.get_frames()
        frames.append(new_f)
        self._manual_frames = frames
        self._syncing = True
        idx_m = self.cmb_layout.findData("manual")
        if idx_m >= 0:
            self.cmb_layout.setCurrentIndex(idx_m)
        self._syncing = False
        self.timeline.set_frames(frames, select_index=len(frames) - 1)
        self._update_definition_only(use_timeline=True)

    def _on_uniform_duration_changed(self, value: int) -> None:
        if self._syncing:
            return
        frames = self.timeline.get_frames()
        for f in frames:
            f.duration_ms = max(1, int(value))
        self.timeline.set_frames(frames)
        self._manual_frames = frames
        self._update_definition_only(use_timeline=True)

    def _apply_suggested(self) -> None:
        sl = self._last_slice
        if sl is None:
            return
        self._syncing = True
        if sl.suggested_layout:
            idx = self.cmb_layout.findData(sl.suggested_layout)
            if idx >= 0:
                self.cmb_layout.setCurrentIndex(idx)
        if sl.suggested_frame_w is not None:
            self.spin_fw.setValue(max(1, int(sl.suggested_frame_w)))
        if sl.suggested_frame_h is not None:
            self.spin_fh.setValue(max(1, int(sl.suggested_frame_h)))
        if sl.suggested_count is not None:
            self.spin_count.setValue(max(1, int(sl.suggested_count)))
        self._syncing = False
        self._rebuild_frames()

    def _rebuild_frames(self, *args) -> None:
        if self._syncing:
            return
        auto_sz = bool(self.chk_auto_size.isChecked())
        self.spin_fw.setEnabled(not auto_sz)
        self.spin_fh.setEnabled(not auto_sz)
        layout = str(self.cmb_layout.currentData() or "auto")
        pm = self.asset_manager.get_pixmap(self.asset.id)
        sheet_w = pm.width() if (pm and not pm.isNull()) else None
        sheet_h = pm.height() if (pm and not pm.isNull()) else None

        sl = slice_spritesheet_frames(
            asset_id=self.asset.id,
            start_col=self.sel_col,
            start_row=self.sel_row,
            sel_w_tiles=self.sel_w,
            sel_h_tiles=self.sel_h,
            tile_w=self.tw,
            tile_h=self.th,
            layout=layout,
            frame_w_tiles=None if auto_sz else int(self.spin_fw.value()),
            frame_h_tiles=None if auto_sz else int(self.spin_fh.value()),
            frame_count=None if (layout == "auto" and auto_sz) else int(self.spin_count.value()),
            duration_ms=int(self.spin_duration.value()),
            sheet_width_px=sheet_w,
            sheet_height_px=sheet_h,
            manual_frames=self._manual_frames if layout == "manual" else None,
        )
        self._last_slice = sl
        if sl.valid and sl.frames:
            self.lbl_validation.setStyleSheet("font-size: 11px; color: #22c55e;")
            self.lbl_validation.setText(
                tr(
                    "anim.slice_summary",
                    count=len(sl.frames),
                    fw=sl.frame_w_tiles,
                    fh=sl.frame_h_tiles,
                    px_w=sl.frame_w_tiles * self.tw,
                    px_h=sl.frame_h_tiles * self.th,
                    layout=sl.detected_layout,
                )
            )
            self.btn_apply_suggested.setVisible(False)
            self.btn_create.setEnabled(True)
            if auto_sz:
                self._syncing = True
                self.spin_fw.setValue(sl.frame_w_tiles)
                self.spin_fh.setValue(sl.frame_h_tiles)
                self.spin_count.setValue(len(sl.frames))
                self._syncing = False
            self._manual_frames = [f.clone() for f in sl.frames]
            self.timeline.set_frames(sl.frames)
            self._update_definition_only(use_timeline=True)
        else:
            self.lbl_validation.setStyleSheet("font-size: 11px; color: #f59e0b;")
            self.lbl_validation.setText(tr(sl.error_key, **sl.error_params))
            self.btn_apply_suggested.setVisible(sl.suggested_layout is not None)
            self.btn_create.setEnabled(False)
            self.timeline.set_frames([])
            self.sheet_view.overlay_frames = []
            self.sheet_view.update()
            self.preview.set_definition(None)

    def _update_definition_only(self, *args, use_timeline: bool = False) -> None:
        frames = self.timeline.get_frames() if use_timeline else list(self._manual_frames)
        if not frames:
            return
        fw = frames[0].frame_w_tiles
        fh = frames[0].frame_h_tiles
        defn = AnimationDefinition(
            enabled=True,
            frames=frames,
            playback_mode=str(self.cmb_playback.currentData() or "loop"),
            sync_mode=str(self.cmb_sync.currentData() or "global"),
            speed=float(self.spin_speed.value()),
            uniform_duration_ms=int(self.spin_duration.value()),
            frame_w_tiles=fw,
            frame_h_tiles=fh,
            layout=str(self.cmb_layout.currentData() or "auto"),
            animation_kind="object",
        ).normalize()
        self._current_definition = defn
        self.sheet_view.overlay_frames = list(defn.frames)
        self.sheet_view.overlay_layout = defn.layout
        self.sheet_view.update()
        self.preview.set_definition(defn)

    def build_animated_stamp_preset(self, map_tile_size: Optional[int] = None) -> Optional[StampPreset]:
        """Builds a synchronized multi-tile (or 1x1) animated `StampPreset`."""
        defn = self._current_definition
        if defn is None or not defn.frames:
            return None
        fw = max(1, int(defn.frame_w_tiles))
        fh = max(1, int(defn.frame_h_tiles))
        first = defn.frames[0]
        ts = int(map_tile_size or self.tw)
        items: Dict[Tuple[int, int], MapItem] = {}
        for r in range(fh):
            for c in range(fw):
                sub_anim = defn.build_subtile_animation(c, r, self.tw, self.th)
                items[(c, r)] = MapItem(
                    asset_id=first.asset_id or self.asset.id,
                    col=c,
                    row=r,
                    item_type=ItemType.TILE,
                    source_x=first.source_x + c * self.tw,
                    source_y=first.source_y + r * self.th,
                    source_w=self.tw,
                    source_h=self.th,
                    dest_w=ts,
                    dest_h=ts,
                    animation=sub_anim.to_dict(),
                )
        name = self.edit_name.text().strip() or f"{self.asset.name} Animated"
        return StampPreset(
            name=name,
            items=items,
            width=fw,
            height=fh,
            tile_size=ts,
            anchor=(0, fh - 1),
            tags=["animated"],
        )

    def _on_accept(self) -> None:
        self.result_stamp = self.build_animated_stamp_preset()
        if self.result_stamp is not None:
            self.accept()
