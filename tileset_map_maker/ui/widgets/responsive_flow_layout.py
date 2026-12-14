# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
from typing import Callable, Iterable, List, Optional, Tuple

from PyQt6.QtCore import QEvent, QRect, QSize, Qt
from PyQt6.QtGui import QFont, QFontMetrics
from PyQt6.QtWidgets import QGridLayout, QLayout, QLayoutItem, QPushButton, QSizePolicy, QWidget


class ResponsiveFlowLayout(QLayout):
    """Wraps controls onto additional rows when their preferred widths do not fit."""

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        margin: int = 0,
        horizontal_spacing: int = -1,
        vertical_spacing: int = -1,
    ):
        super().__init__(parent)
        self._items: List[QLayoutItem] = []
        self._horizontal_spacing = horizontal_spacing
        self._vertical_spacing = vertical_spacing
        self.setContentsMargins(margin, margin, margin, margin)

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem:
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> QLayoutItem:
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation.Horizontal

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        margins = self.contentsMargins()
        min_width = max(
            (
                item.minimumSize().width()
                for item in self._items
                if item.widget() is None or not item.widget().isHidden()
            ),
            default=0,
        )
        min_height = max(
            (
                max(item.minimumSize().height(), item.sizeHint().height())
                for item in self._items
                if item.widget() is None or not item.widget().isHidden()
            ),
            default=0,
        )
        return QSize(
            min_width + margins.left() + margins.right(),
            min_height + margins.top() + margins.bottom(),
        )

    def _spacing(self, item: QLayoutItem, horizontal: bool) -> int:
        explicit = self._horizontal_spacing if horizontal else self._vertical_spacing
        if explicit >= 0:
            return explicit
        if self.spacing() >= 0:
            return self.spacing()
        widget = item.widget()
        if widget is None:
            return 0
        orientation = Qt.Orientation.Horizontal if horizontal else Qt.Orientation.Vertical
        spacing = widget.style().layoutSpacing(
            QSizePolicy.ControlType.DefaultType,
            QSizePolicy.ControlType.DefaultType,
            orientation,
        )
        return spacing if spacing >= 0 else 3

    @staticmethod
    def _item_width(item: QLayoutItem) -> int:
        return max(item.sizeHint().width(), item.minimumSize().width())

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        margins = self.contentsMargins()
        effective = rect.adjusted(
            margins.left(), margins.top(), -margins.right(), -margins.bottom()
        )
        rows: List[List[Tuple[QLayoutItem, int]]] = []
        row: List[Tuple[QLayoutItem, int]] = []
        row_width = 0

        for item in self._items:
            if item.widget() is not None and item.widget().isHidden():
                continue
            preferred = self._item_width(item)
            spacing = self._spacing(item, horizontal=True) if row else 0
            if row and row_width + spacing + preferred > effective.width():
                rows.append(row)
                row = []
                row_width = 0
                spacing = 0
            row.append((item, preferred))
            row_width += spacing + preferred
        if row:
            rows.append(row)

        y = effective.y()
        for row_index, row_items in enumerate(rows):
            spacings = [
                self._spacing(entry[0], horizontal=True) if index else 0
                for index, entry in enumerate(row_items)
            ]
            available_width = max(0, effective.width() - sum(spacings))
            extra_width = max(
                0,
                available_width
                - sum(
                    min(entry[1], effective.width()) for entry in row_items
                ),
            )
            expanding = [
                entry[0]
                for entry in row_items
                if entry[0].widget() is not None
                and entry[0].widget().sizePolicy().horizontalPolicy()
                in (QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)
            ]
            share, remainder = (
                divmod(extra_width, len(expanding)) if expanding else (0, 0)
            )
            row_height = max(
                (
                    max(entry[0].sizeHint().height(), entry[0].minimumSize().height())
                    for entry in row_items
                ),
                default=0,
            )
            x = effective.x()
            expanding_index = 0
            for index, entry in enumerate(row_items):
                item, preferred = entry
                x += spacings[index]
                item_width = min(preferred, effective.width())
                widget = item.widget()
                if widget is not None and item in expanding:
                    item_width += share + (1 if expanding_index < remainder else 0)
                    expanding_index += 1
                item_height = max(item.sizeHint().height(), item.minimumSize().height())
                if not test_only:
                    item.setGeometry(QRect(x, y, item_width, item_height))
                x += item_width
            if row_index < len(rows) - 1:
                vertical_spacing = max(
                    (
                        self._spacing(entry[0], horizontal=False)
                        for entry in row_items
                    ),
                    default=0,
                )
                y += row_height + vertical_spacing
            else:
                y += row_height

        return y - rect.y() + margins.bottom()


class ResponsivePresetButtonGroup(QWidget):
    """Unified, DPI- and font-safe balanced preset button grid.

    Computes real button minimum dimensions from bold QFontMetrics + QSS padding/border
    chrome + QPushButton.sizeHint() so button labels (e.g. ``16×16`` .. ``64×64``) are
    NEVER clipped at any DPI (100%–200%), font size (8–20 pt), or theme.

    Uses a balanced column layout (e.g. 6×1 -> 3×2 -> 2×3 -> 1×6 for 6 presets) so
    buttons always share uniform width/height and never leave awkward orphan rows (5+1).
    """

    def __init__(
        self,
        presets: Iterable[Tuple[int, int]],
        on_selected: Callable[[int, int], None],
        *,
        parent: Optional[QWidget] = None,
        button_object_name: str = "",
        unit_suffix: str = "px",
        spacing: int = 6,
        checkable: bool = False,
        max_columns: Optional[int] = None,
    ):
        super().__init__(parent)
        self._presets: List[Tuple[int, int]] = list(presets)
        self._unit_suffix = unit_suffix
        self._spacing = max(2, int(spacing))
        self._checkable = bool(checkable)
        self._max_columns = max_columns
        self._columns = 0
        self._min_btn_w = 68
        self._btn_h = 28
        self._last_metrics_key: Optional[Tuple[object, ...]] = None
        self.buttons: List[QPushButton] = []

        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(self._spacing)
        self._grid.setVerticalSpacing(self._spacing)
        self._grid.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)

        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

        checked_qss = (
            "QPushButton:checked { border: 2px solid palette(highlight); font-weight: 700; }"
            if self._checkable
            else ""
        )

        for pw, ph in self._presets:
            label = f"{pw}×{ph}"
            btn = QPushButton(label, self)
            if button_object_name:
                btn.setObjectName(button_object_name)
            if self._checkable:
                btn.setCheckable(True)
                btn.setStyleSheet(checked_qss)
            btn.setToolTip(f"{pw}×{ph} {unit_suffix}".strip())
            btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            btn.clicked.connect(lambda _checked=False, w=pw, h=ph: on_selected(w, h))
            self.buttons.append(btn)

        self._candidate_cols = self._build_candidate_columns(len(self._presets), max_columns)
        self._update_uniform_button_metrics(force=True)

    @staticmethod
    def _build_candidate_columns(count: int, max_columns: Optional[int]) -> List[int]:
        if count <= 1:
            return [1]
        cap = min(count, max_columns) if max_columns and max_columns > 0 else count
        # Prefer exact divisors of `count` (e.g. 6 -> [6, 3, 2, 1], 4 -> [4, 2, 1], 8 -> [8, 4, 2, 1])
        # so rows are always balanced without 5+1 orphans.
        divisors = [c for c in range(cap, 0, -1) if count % c == 0]
        if not divisors or divisors[-1] != 1:
            divisors.append(1)
        return divisors

    def _compute_button_metrics(self) -> Tuple[int, int]:
        if not self.buttons:
            return (68, 28)
        base_font = self.font()
        bold_font = QFont(base_font)
        bold_font.setWeight(QFont.Weight.Bold)
        fm_bold = QFontMetrics(bold_font)
        fm_norm = QFontMetrics(base_font)

        max_text_w = max(
            max(fm_bold.horizontalAdvance(b.text()), fm_norm.horizontalAdvance(b.text()))
            for b in self.buttons
        )
        # Account for global QSS QPushButton padding (5px 12px -> 24px H, 10px V) + 2px border each side + safety margin
        chrome_w = 32
        chrome_h = 14
        hint_w = max(b.sizeHint().width() for b in self.buttons)
        hint_h = max(b.sizeHint().height() for b in self.buttons)

        min_w = max(68, max_text_w + chrome_w, hint_w)
        btn_h = max(28, fm_bold.height() + chrome_h, hint_h)
        return (min_w, btn_h)

    def _columns_for_width(self, width: int) -> int:
        if not self._candidate_cols:
            return 1
        if width <= 0:
            return min(3, self._candidate_cols[0])
        for cols in self._candidate_cols:
            needed = cols * self._min_btn_w + max(0, cols - 1) * self._spacing
            if width >= needed:
                return cols
        return 1

    def _rebuild_grid(self, columns: int) -> None:
        if columns == self._columns and self._grid.count() == len(self.buttons):
            return
        self._columns = columns
        while self._grid.count():
            self._grid.takeAt(0)
        max_col = max(self._candidate_cols) if self._candidate_cols else columns
        for col in range(max_col):
            self._grid.setColumnStretch(col, 1 if col < columns else 0)
        for idx, btn in enumerate(self.buttons):
            r, c = divmod(idx, columns)
            self._grid.addWidget(btn, r, c)
        rows = (len(self.buttons) + max(1, columns) - 1) // max(1, columns)
        total_h = rows * self._btn_h + max(0, rows - 1) * self._spacing
        self.setFixedHeight(total_h)
        self._grid.invalidate()

    def _update_uniform_button_metrics(self, *, force: bool = False) -> None:
        if not self.buttons:
            return
        min_w, btn_h = self._compute_button_metrics()
        avail_w = self.width() if self.width() > 0 else 0
        target_cols = self._columns_for_width(avail_w)
        key = (min_w, btn_h, target_cols)
        if not force and key == self._last_metrics_key:
            return
        self._last_metrics_key = key
        self._min_btn_w = min_w
        self._btn_h = btn_h
        for btn in self.buttons:
            btn.setMinimumWidth(min_w)
            btn.setFixedHeight(btn_h)
            if not self.isVisible():
                btn.resize(min_w, btn_h)
        self._rebuild_grid(target_cols)
        rows = (len(self.buttons) + max(1, target_cols) - 1) // max(1, target_cols)
        self.setFixedHeight(rows * btn_h + max(0, rows - 1) * self._spacing)
        if self.isVisible():
            self._grid.activate()
        self.updateGeometry()

    def _min_button_width(self) -> int:
        return self._min_btn_w

    def update_metrics(self) -> None:
        """Public alias to refresh button metrics (used by dialogs on font/theme updates)."""
        self._update_uniform_button_metrics(force=True)

    def set_active_size(self, width_px: int, height_px: int) -> None:
        """Highlight the button matching (width_px, height_px) when checkable=True."""
        if not self._checkable:
            return
        for (pw, ph), btn in zip(self._presets, self.buttons):
            btn.blockSignals(True)
            btn.setChecked(pw == width_px and ph == height_px)
            btn.blockSignals(False)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        if not self.buttons:
            return 0
        cols = self._columns_for_width(max(1, width))
        rows = (len(self.buttons) + cols - 1) // cols
        return rows * self._btn_h + max(0, rows - 1) * self._spacing

    def sizeHint(self) -> QSize:
        w = self.width() if self.width() > 0 else (
            min(3, self._candidate_cols[0]) * self._min_btn_w
            + max(0, min(3, self._candidate_cols[0]) - 1) * self._spacing
        )
        return QSize(self.minimumSizeHint().width(), self.heightForWidth(w))

    def minimumSizeHint(self) -> QSize:
        return QSize(self._min_btn_w, self._btn_h)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        target_cols = self._columns_for_width(self.width())
        if target_cols != self._columns:
            self._rebuild_grid(target_cols)
            self._last_metrics_key = (self._min_btn_w, self._btn_h, target_cols)
            self.updateGeometry()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (
            QEvent.Type.FontChange,
            QEvent.Type.StyleChange,
            QEvent.Type.ApplicationFontChange,
        ):
            self._update_uniform_button_metrics(force=True)
