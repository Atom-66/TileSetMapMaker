# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
from typing import Callable, Iterable, List, Optional, Tuple

from PyQt6.QtCore import QEvent, QRect, QSize, Qt
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import QLayout, QLayoutItem, QPushButton, QSizePolicy, QWidget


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
    """Uniform-sized, DPI-safe wrapping group of preset buttons using ResponsiveFlowLayout.

    Automatically wraps buttons onto multiple rows when the container is narrow,
    recomputes button dimensions on font/DPI changes, and adapts its height to
    the number of rows without introducing horizontal scrollbars or clipping.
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
    ):
        super().__init__(parent)
        self._unit_suffix = unit_suffix
        self.buttons: List[QPushButton] = []

        self._flow = ResponsiveFlowLayout(
            self,
            margin=0,
            horizontal_spacing=spacing,
            vertical_spacing=spacing,
        )
        self.setLayout(self._flow)

        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

        for pw, ph in presets:
            label = f"{pw}×{ph}"
            btn = QPushButton(label, self)
            if button_object_name:
                btn.setObjectName(button_object_name)
            btn.setToolTip(f"{pw}×{ph} {unit_suffix}".strip())
            btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            btn.clicked.connect(lambda _checked=False, w=pw, h=ph: on_selected(w, h))
            self._flow.addWidget(btn)
            self.buttons.append(btn)

        self._update_uniform_button_metrics()

    def _update_uniform_button_metrics(self) -> None:
        if not self.buttons:
            return
        fm = QFontMetrics(self.font())
        max_text_w = max(fm.horizontalAdvance(b.text()) for b in self.buttons)
        btn_w = max(56, max_text_w + 18)
        btn_h = max(26, fm.height() + 10)
        for btn in self.buttons:
            btn.setFixedSize(btn_w, btn_h)
        self._flow.invalidate()
        self.updateGeometry()

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._flow.heightForWidth(max(1, width))

    def sizeHint(self) -> QSize:
        w = max(self.width(), self._flow.minimumSize().width(), 180)
        return QSize(self._flow.minimumSize().width(), self._flow.heightForWidth(w))

    def minimumSizeHint(self) -> QSize:
        return self._flow.minimumSize()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.updateGeometry()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (
            QEvent.Type.FontChange,
            QEvent.Type.StyleChange,
            QEvent.Type.ApplicationFontChange,
        ):
            self._update_uniform_button_metrics()
