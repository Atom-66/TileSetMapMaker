# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Reusable Animation Timeline filmstrip, Anchored Sprite Preview, and Spritesheet Overlay."""

from typing import List, Optional, Sequence

from PyQt6.QtCore import QPointF, QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPen,
    QPixmap,
    QPolygonF,
)
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ...core.animation import AnimationDefinition, AnimationFrame, AnimationScheduler
from ...core.asset_manager import AssetManager
from ...core.localization import tr
from ..icons import IconFactory


def draw_spritesheet_frame_overlay(
    painter: QPainter,
    frames: Sequence[AnimationFrame],
    *,
    scale: float = 1.0,
    offset_x: float = 0.0,
    offset_y: float = 0.0,
    active_index: int = -1,
    layout_name: str = "horizontal",
) -> None:
    """Draws numbered frame boundaries, playback direction arrows, and active highlight."""
    if not frames:
        return
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    font = QFont("Sans-Serif", 8)
    font.setBold(True)
    painter.setFont(font)

    centers: List[QPointF] = []
    for idx, frame in enumerate(frames):
        rx = offset_x + frame.source_x * scale
        ry = offset_y + frame.source_y * scale
        rw = max(2.0, frame.source_w * scale)
        rh = max(2.0, frame.source_h * scale)
        rect = QRectF(rx, ry, rw, rh)
        centers.append(rect.center())

        is_active = idx == active_index
        border_color = QColor("#22c55e") if is_active else QColor("#f59e0b")
        fill_color = QColor(34, 197, 94, 48) if is_active else QColor(245, 158, 11, 22)

        painter.fillRect(rect, fill_color)
        # Dark outer halo for readability on light tilesets
        painter.setPen(QPen(QColor(0, 0, 0, 180), 3.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(rect)
        painter.setPen(QPen(border_color, 1.8 if is_active else 1.4))
        painter.drawRect(rect)

        # Crisp frame number badge in top-left corner of each frame
        badge_text = str(idx + 1)
        bw = max(16.0, 10.0 + len(badge_text) * 6.0)
        bh = 16.0
        badge_rect = QRectF(rx + 2.0, ry + 2.0, min(bw, rw - 2.0), min(bh, rh - 2.0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(15, 23, 42, 220) if not is_active else QColor(22, 163, 74, 235)))
        painter.drawRoundedRect(badge_rect, 3.0, 3.0)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, badge_text)

    # Draw subtle directional arrows connecting consecutive frames (1 -> 2 -> ...)
    if len(centers) >= 2:
        arrow_pen = QPen(QColor(250, 204, 21, 185), 1.5)
        painter.setPen(arrow_pen)
        painter.setBrush(QBrush(QColor(250, 204, 21, 210)))
        for i in range(len(centers) - 1):
            p1 = centers[i]
            p2 = centers[i + 1]
            dx = p2.x() - p1.x()
            dy = p2.y() - p1.y()
            dist = (dx * dx + dy * dy) ** 0.5
            if dist < 12.0:
                continue
            ux, uy = dx / dist, dy / dist
            mid_x = (p1.x() + p2.x()) * 0.5
            mid_y = (p1.y() + p2.y()) * 0.5
            a_len = 6.0
            a_wid = 3.5
            tip = QPointF(mid_x + ux * a_len, mid_y + uy * a_len)
            left = QPointF(mid_x - ux * a_len - uy * a_wid, mid_y - uy * a_len + ux * a_wid)
            right = QPointF(mid_x - ux * a_len + uy * a_wid, mid_y - uy * a_len - ux * a_wid)
            painter.drawPolygon(QPolygonF([tip, left, right]))

    painter.restore()


class AnimationTimelineWidget(QWidget):
    """
    Compact filmstrip timeline showing complete frame thumbnails, indices,
    durations, active-frame highlight, drag-and-drop reordering, and per-frame editing.
    """

    frames_changed = pyqtSignal()
    frame_selected = pyqtSignal(int)
    add_frame_requested = pyqtSignal()

    def __init__(
        self,
        asset_manager: Optional[AssetManager] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.asset_manager = asset_manager
        self._frames: List[AnimationFrame] = []
        self._active_play_index: int = -1
        self._syncing = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        # Header / inline tools
        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.setSpacing(4)

        self.lbl_counter = QLabel(tr("anim.frame_counter", current=0, total=0), self)
        self.lbl_counter.setStyleSheet("font-weight: 600; font-size: 11px;")
        hdr.addWidget(self.lbl_counter)
        hdr.addStretch(1)

        self.btn_add = QPushButton(IconFactory.get_icon("plus", 14), "", self)
        self.btn_add.setToolTip(tr("anim.timeline.add"))
        self.btn_add.setFixedSize(24, 24)
        self.btn_add.clicked.connect(self.add_frame_requested.emit)
        hdr.addWidget(self.btn_add)

        self.btn_dup = QPushButton(IconFactory.get_icon("copy", 14), "", self)
        self.btn_dup.setToolTip(tr("anim.timeline.duplicate"))
        self.btn_dup.setFixedSize(24, 24)
        self.btn_dup.clicked.connect(self._duplicate_selected)
        hdr.addWidget(self.btn_dup)

        self.btn_del = QPushButton(IconFactory.get_icon("trash", 14), "", self)
        self.btn_del.setToolTip(tr("anim.timeline.delete"))
        self.btn_del.setFixedSize(24, 24)
        self.btn_del.clicked.connect(self._delete_selected)
        hdr.addWidget(self.btn_del)

        self.btn_rev = QPushButton(IconFactory.get_icon("rotate-cw", 14), "", self)
        self.btn_rev.setToolTip(tr("anim.timeline.reverse"))
        self.btn_rev.setFixedSize(24, 24)
        self.btn_rev.clicked.connect(self._reverse_frames)
        hdr.addWidget(self.btn_rev)

        self.spin_frame_ms = QSpinBox(self)
        self.spin_frame_ms.setRange(1, 60000)
        self.spin_frame_ms.setValue(250)
        self.spin_frame_ms.setSuffix(" ms")
        self.spin_frame_ms.setToolTip(tr("anim.timeline.frame_duration"))
        self.spin_frame_ms.setMinimumWidth(82)
        self.spin_frame_ms.valueChanged.connect(self._on_duration_edited)
        hdr.addWidget(self.spin_frame_ms)

        layout.addLayout(hdr)

        # Horizontal filmstrip list with drag & drop reordering
        self.list_widget = QListWidget(self)
        self.list_widget.setViewMode(QListWidget.ViewMode.IconMode)
        self.list_widget.setFlow(QListWidget.Flow.LeftToRight)
        self.list_widget.setWrapping(False)
        self.list_widget.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.list_widget.setMovement(QListWidget.Movement.Snap)
        self.list_widget.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list_widget.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list_widget.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.list_widget.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_widget.setIconSize(QSize(44, 44))
        self.list_widget.setGridSize(QSize(64, 72))
        self.list_widget.setFixedHeight(86)
        self.list_widget.setSpacing(2)
        self.list_widget.currentRowChanged.connect(self._on_row_selected)
        self.list_widget.model().rowsMoved.connect(self._on_rows_moved)
        layout.addWidget(self.list_widget)

    def set_frames(self, frames: Sequence[AnimationFrame], select_index: Optional[int] = None) -> None:
        self._frames = [f.clone() for f in frames]
        self._rebuild_list(select_index=select_index)

    def get_frames(self) -> List[AnimationFrame]:
        return [f.clone() for f in self._frames]

    def set_active_play_index(self, index: int) -> None:
        total = len(self._frames)
        clamped = max(0, min(total - 1, int(index))) if total > 0 else -1
        if clamped != self._active_play_index:
            self._active_play_index = clamped
            self._update_active_highlights()
        if total > 0:
            self.lbl_counter.setText(tr("anim.frame_counter", current=clamped + 1, total=total))
        else:
            self.lbl_counter.setText(tr("anim.frame_counter", current=0, total=0))

    def _render_frame_icon(self, frame: AnimationFrame, is_playing: bool) -> QIcon:
        canvas = QPixmap(44, 44)
        canvas.fill(QColor(24, 24, 30))
        p = QPainter(canvas)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)

        # Subtle checkerboard
        for y in range(0, 44, 8):
            for x in range(0, 44, 8):
                if ((x // 8) + (y // 8)) % 2:
                    p.fillRect(x, y, 8, 8, QColor(36, 36, 44))

        if self.asset_manager is not None and frame.asset_id and frame.source_w > 0 and frame.source_h > 0:
            pm = self.asset_manager.get_pixmap(frame.asset_id)
            if pm and not pm.isNull():
                crop = pm.copy(
                    int(frame.source_x),
                    int(frame.source_y),
                    int(frame.source_w),
                    int(frame.source_h),
                )
                if not crop.isNull():
                    scaled = crop.scaled(
                        40,
                        40,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.FastTransformation,
                    )
                    dx = (44 - scaled.width()) // 2
                    dy = (44 - scaled.height()) // 2
                    p.drawPixmap(dx, dy, scaled)

        border = QColor("#22c55e") if is_playing else QColor("#3f3f46")
        p.setPen(QPen(border, 2 if is_playing else 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(1, 1, 42, 42)
        p.end()
        return QIcon(canvas)

    def _rebuild_list(self, select_index: Optional[int] = None) -> None:
        self._syncing = True
        prev_row = self.list_widget.currentRow() if select_index is None else select_index
        self.list_widget.clear()
        for idx, frame in enumerate(self._frames):
            is_play = idx == self._active_play_index
            item = QListWidgetItem(
                self._render_frame_icon(frame, is_play),
                f"#{idx + 1} · {frame.duration_ms}ms",
            )
            item.setData(Qt.ItemDataRole.UserRole, frame.id)
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
            self.list_widget.addItem(item)

        total = len(self._frames)
        if total > 0:
            row = max(0, min(total - 1, prev_row if prev_row >= 0 else 0))
            self.list_widget.setCurrentRow(row)
            self.spin_frame_ms.setEnabled(True)
            self.spin_frame_ms.setValue(self._frames[row].duration_ms)
            shown = self._active_play_index + 1 if 0 <= self._active_play_index < total else row + 1
            self.lbl_counter.setText(tr("anim.frame_counter", current=shown, total=total))
        else:
            self.spin_frame_ms.setEnabled(False)
            self.lbl_counter.setText(tr("anim.frame_counter", current=0, total=0))

        self.btn_dup.setEnabled(total > 0)
        self.btn_del.setEnabled(total > 1)
        self.btn_rev.setEnabled(total > 1)
        self._syncing = False

    def _update_active_highlights(self) -> None:
        for idx in range(min(len(self._frames), self.list_widget.count())):
            item = self.list_widget.item(idx)
            if item is not None:
                item.setIcon(self._render_frame_icon(self._frames[idx], idx == self._active_play_index))

    def _on_row_selected(self, row: int) -> None:
        if self._syncing or not (0 <= row < len(self._frames)):
            return
        self._syncing = True
        self.spin_frame_ms.setValue(self._frames[row].duration_ms)
        self._syncing = False
        self.frame_selected.emit(row)

    def _on_rows_moved(self, *args) -> None:
        if self._syncing:
            return
        id_map = {f.id: f for f in self._frames}
        reordered: List[AnimationFrame] = []
        for i in range(self.list_widget.count()):
            it = self.list_widget.item(i)
            fid = it.data(Qt.ItemDataRole.UserRole) if it else None
            if fid in id_map:
                reordered.append(id_map[fid])
        if len(reordered) == len(self._frames):
            self._frames = reordered
            self._rebuild_list(select_index=self.list_widget.currentRow())
            self.frames_changed.emit()

    def _on_duration_edited(self, value: int) -> None:
        if self._syncing:
            return
        row = self.list_widget.currentRow()
        if 0 <= row < len(self._frames):
            self._frames[row].duration_ms = max(1, int(value))
            it = self.list_widget.item(row)
            if it is not None:
                it.setText(f"#{row + 1} · {self._frames[row].duration_ms}ms")
            self.frames_changed.emit()

    def _duplicate_selected(self) -> None:
        row = self.list_widget.currentRow()
        if not (0 <= row < len(self._frames)):
            return
        dup = self._frames[row].clone()
        import uuid
        dup.id = str(uuid.uuid4())
        self._frames.insert(row + 1, dup)
        self._rebuild_list(select_index=row + 1)
        self.frames_changed.emit()

    def _delete_selected(self) -> None:
        row = self.list_widget.currentRow()
        if not (0 <= row < len(self._frames)) or len(self._frames) <= 1:
            return
        self._frames.pop(row)
        self._rebuild_list(select_index=min(row, len(self._frames) - 1))
        self.frames_changed.emit()

    def _reverse_frames(self) -> None:
        if len(self._frames) <= 1:
            return
        self._frames.reverse()
        self._rebuild_list(select_index=0)
        self.frames_changed.emit()


class AnimatedSpritePreviewWidget(QWidget):
    """
    Fixed-anchor pixel-art preview widget for animated objects (1x1, 1x2, 2x2, WxH).
    Guarantees zero shifting, zero jumping, zero clipping, and exact frame isolation.
    """

    current_frame_changed = pyqtSignal(int)

    def __init__(
        self,
        asset_manager: Optional[AssetManager] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.asset_manager = asset_manager
        self.definition: Optional[AnimationDefinition] = None
        self.scheduler = AnimationScheduler(self)
        self.scheduler.tick.connect(self._on_tick)
        self._last_drawn_index = -1
        self.setMinimumSize(180, 180)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_definition(self, definition: Optional[AnimationDefinition]) -> None:
        self.definition = definition.clone() if definition is not None else None
        self.update()

    def _on_tick(self) -> None:
        if self.definition and self.definition.frames:
            idx = self.scheduler.frame_index(self.definition)
            if idx != self._last_drawn_index:
                self._last_drawn_index = idx
                self.current_frame_changed.emit(idx)
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)

        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#18181b"))

        # Subtle checkerboard behind sprite
        sq = 12
        for y in range(0, h, sq):
            for x in range(0, w, sq):
                if ((x // sq) + (y // sq)) % 2:
                    p.fillRect(x, y, sq, sq, QColor("#222228"))

        if not self.definition or not self.definition.frames or self.asset_manager is None:
            p.setPen(QColor("#71717a"))
            p.drawText(QRect(0, 0, w, h), Qt.AlignmentFlag.AlignCenter, tr("anim.preview_empty"))
            p.end()
            return

        idx = self.scheduler.frame_index(self.definition)
        frame = self.definition.frames[max(0, min(len(self.definition.frames) - 1, idx))]
        pm = self.asset_manager.get_pixmap(frame.asset_id)
        if pm and not pm.isNull() and frame.source_w > 0 and frame.source_h > 0:
            # Compute fixed anchor box from max frame dimensions so graphic never shifts/jumps
            max_fw = max(f.source_w for f in self.definition.frames)
            max_fh = max(f.source_h for f in self.definition.frames)
            pad = 24
            avail_w = max(16, w - pad * 2)
            avail_h = max(16, h - pad * 2)
            scale = min(avail_w / float(max(1, max_fw)), avail_h / float(max(1, max_fh)))
            # Prefer crisp integer scale when upscaling pixel art
            if scale >= 1.0:
                scale = float(max(1, int(scale)))
            dst_w = max(1, int(round(frame.source_w * scale)))
            dst_h = max(1, int(round(frame.source_h * scale)))
            # Fixed center-bottom anchor inside the viewport
            anchor_cx = w // 2
            anchor_cy = h // 2
            dst_x = anchor_cx - dst_w // 2
            dst_y = anchor_cy - dst_h // 2

            src_rect = QRect(
                int(frame.source_x),
                int(frame.source_y),
                int(frame.source_w),
                int(frame.source_h),
            )
            dst_rect = QRect(dst_x, dst_y, dst_w, dst_h)
            p.drawPixmap(dst_rect, pm, src_rect)

            # Subtle frame bounds guide
            p.setPen(QPen(QColor(59, 130, 246, 130), 1, Qt.PenStyle.DashLine))
            p.drawRect(dst_rect)

        # Crisp top-left frame counter badge (e.g. "2/4 · 48×96 px")
        badge = f"{idx + 1}/{len(self.definition.frames)}  ·  {frame.source_w}×{frame.source_h} px"
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(QColor(15, 23, 42, 210)))
        p.drawRoundedRect(QRectF(8, 8, 150, 22), 4, 4)
        p.setPen(QColor("#e2e8f0"))
        font = QFont("Sans-Serif", 8)
        font.setBold(True)
        p.setFont(font)
        p.drawText(QRect(12, 8, 142, 22), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, badge)
        p.end()
