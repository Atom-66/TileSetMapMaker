# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
from typing import Callable, List, Optional, Tuple

from PyQt6.QtCore import Qt, QSize, QEvent, QTimer
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QSizePolicy,
    QSpinBox,
    QToolButton,
    QWidget,
    QWidgetAction,
)

from ..icons import IconFactory


class ContextToolBar(QWidget):
    """
    Unified, theme-aware contextual tool options strip displayed directly
    below the map tab bar and above MapCanvas.

    Features:
    - Shared ThemeManager QSS styling matching MainToolBar buttons, inputs,
      separators, and active accent states across all built-in & custom themes.
    - Content-driven compact height that adapts to font scale & DPI without
      shifting the map canvas when switching between tools.
    - Adaptive overflow menu ('»') when horizontal space is constrained so
      controls are never clipped.
    """

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("ContextToolBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(8, 3, 8, 3)
        self._layout.setSpacing(5)

        # Tool identity header (always visible at left)
        self._tool_icon = QLabel(self)
        self._tool_icon.setFixedSize(16, 16)
        self._tool_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._tool_label = QLabel(self)
        self._tool_label.setObjectName("ContextToolTitle")
        self._tool_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

        self._layout.addWidget(self._tool_icon, 0, Qt.AlignmentFlag.AlignVCenter)
        self._layout.addWidget(self._tool_label, 0, Qt.AlignmentFlag.AlignVCenter)

        # Trailing stretch keeps controls left-aligned; overflow button sits on far right
        self._layout.addStretch(1)

        self._overflow_btn = QToolButton(self)
        self._overflow_btn.setObjectName("ContextOverflowButton")
        self._overflow_btn.setAutoRaise(False)
        self._overflow_btn.setIcon(IconFactory.get_icon("chevron-down", 14))
        self._overflow_btn.setIconSize(QSize(14, 14))
        self._overflow_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._overflow_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._overflow_menu = QMenu(self._overflow_btn)
        self._overflow_btn.setMenu(self._overflow_menu)
        self._overflow_btn.hide()
        self._layout.addWidget(self._overflow_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        # Tracked dynamic items: (widget, is_separator)
        self._items: List[Tuple[QWidget, bool]] = []
        self._tool_key: str = "brush"

        self._sync_metrics()

    # ------------------------------------------------------------------
    # Metrics & Theme Sync
    # ------------------------------------------------------------------
    def minimumSizeHint(self) -> QSize:
        margins = self._layout.contentsMargins()
        width = (
            margins.left() + margins.right()
            + self._tool_icon.width()
            + self._tool_label.sizeHint().width()
            + self._overflow_btn.sizeHint().width()
            + 3 * self._layout.spacing()
        )
        return QSize(width, super().minimumSizeHint().height())

    def _control_height(self) -> int:
        fm_h = self.fontMetrics().height()
        return max(24, fm_h + 10)

    def _sync_metrics(self) -> None:
        ctrl_h = self._control_height()
        bar_h = ctrl_h + 6  # 3px top + 3px bottom symmetrical margins
        self.setFixedHeight(bar_h)
        self._overflow_btn.setFixedHeight(ctrl_h)
        for widget, is_sep in self._items:
            if is_sep:
                widget.setFixedHeight(max(16, ctrl_h - 6))
            elif isinstance(widget, QToolButton):
                widget.setFixedHeight(ctrl_h)
            elif hasattr(widget, "setFixedHeight") and not isinstance(widget, QLabel):
                widget.setFixedHeight(ctrl_h)

    def refresh_icons(self) -> None:
        """Refreshes tool header and dynamic button icons after a theme change."""
        self._tool_icon.setPixmap(IconFactory.get_icon(self._tool_key, 16).pixmap(16, 16))
        self._overflow_btn.setIcon(IconFactory.get_icon("chevron-down", 14))
        for widget, _ in self._items:
            icon_name = widget.property("ctx_icon_name")
            if isinstance(widget, QToolButton) and icon_name:
                widget.setIcon(IconFactory.get_icon(str(icon_name), 16))
            elif hasattr(widget, "refresh_theme"):
                widget.refresh_theme()

    # ------------------------------------------------------------------
    # Content Management
    # ------------------------------------------------------------------
    def set_tool_header(self, tool_key: str, title: str) -> None:
        self._tool_key = tool_key
        self._tool_icon.setPixmap(IconFactory.get_icon(tool_key, 16).pixmap(16, 16))
        self._tool_label.setText(title)

    def clear_items(self) -> None:
        self._overflow_menu.clear()
        self._overflow_btn.hide()
        while self._items:
            w, _ = self._items.pop()
            self._layout.removeWidget(w)
            w.hide()
            w.setParent(None)
            w.deleteLater()

    def _insert_item(self, widget: QWidget, is_separator: bool = False) -> None:
        # Insert right before trailing stretch & overflow button (last 2 layout slots)
        insert_idx = max(2, self._layout.count() - 2)
        self._layout.insertWidget(insert_idx, widget, 0, Qt.AlignmentFlag.AlignVCenter)
        self._items.append((widget, is_separator))

    def add_separator(self) -> QFrame:
        sep = QFrame(self)
        sep.setObjectName("ContextToolSeparator")
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setFrameShadow(QFrame.Shadow.Plain)
        sep.setFixedWidth(1)
        sep.setFixedHeight(max(16, self._control_height() - 6))
        self._insert_item(sep, is_separator=True)
        return sep

    def add_button(
        self,
        text: str = "",
        icon_name: Optional[str] = None,
        tooltip: str = "",
        checkable: bool = False,
        checked: bool = False,
        action: Optional[QAction] = None,
        on_clicked: Optional[Callable] = None,
        on_toggled: Optional[Callable] = None,
    ) -> QToolButton:
        btn = QToolButton(self)
        btn.setAutoRaise(False)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setIconSize(QSize(16, 16))
        btn.setFixedHeight(self._control_height())

        if action is not None:
            btn.setDefaultAction(action)
            if text:
                btn.setText(text)
            if icon_name:
                btn.setIcon(IconFactory.get_icon(icon_name, 16))
                btn.setProperty("ctx_icon_name", icon_name)
        else:
            if text:
                btn.setText(text)
            if icon_name:
                btn.setIcon(IconFactory.get_icon(icon_name, 16))
                btn.setProperty("ctx_icon_name", icon_name)
            if tooltip:
                btn.setToolTip(tooltip)
            if checkable:
                btn.setCheckable(True)
                btn.setChecked(bool(checked))
            if on_clicked is not None:
                btn.clicked.connect(on_clicked)
            if on_toggled is not None:
                btn.toggled.connect(on_toggled)

        if btn.text() and not btn.icon().isNull():
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        elif not btn.icon().isNull():
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        else:
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)

        self._insert_item(btn, is_separator=False)
        return btn

    def add_widget(self, widget: QWidget) -> QWidget:
        widget.setParent(self)
        if not isinstance(widget, QLabel) and hasattr(widget, "setFixedHeight"):
            widget.setFixedHeight(self._control_height())
        self._insert_item(widget, is_separator=False)
        return widget

    def finalize_layout(self) -> None:
        self._sync_metrics()
        self._update_overflow()

    # ------------------------------------------------------------------
    # Adaptive Overflow Handling
    # ------------------------------------------------------------------
    def _update_overflow(self) -> None:
        if not self._items:
            self._overflow_btn.hide()
            return

        margins = self._layout.contentsMargins()
        spacing = self._layout.spacing()
        avail = self.width() - margins.left() - margins.right()
        if avail <= 0:
            for w, _ in self._items:
                w.setVisible(True)
            self._overflow_btn.hide()
            return

        header_w = (
            self._tool_icon.sizeHint().width()
            + spacing
            + self._tool_label.sizeHint().width()
        )
        overflow_reserve = 30 + spacing

        # Measure total required width
        item_widths = [max(w.minimumSizeHint().width(), w.sizeHint().width()) for w, _ in self._items]
        total_w = header_w + sum(w + spacing for w in item_widths)

        if total_w <= avail:
            for w, _ in self._items:
                w.setVisible(True)
            self._overflow_menu.clear()
            self._overflow_btn.hide()
            return

        # Collapse trailing items into overflow menu
        used = header_w + overflow_reserve
        visible_flags: List[bool] = []
        overflowed: List[Tuple[QWidget, bool]] = []
        overflow_started = False

        for (w, is_sep), iw in zip(self._items, item_widths):
            if not overflow_started and (used + spacing + iw) <= avail:
                visible_flags.append(True)
                used += spacing + iw
            else:
                overflow_started = True
                visible_flags.append(False)
                overflowed.append((w, is_sep))

        # Avoid trailing separator right before the overflow button
        for idx in range(len(visible_flags) - 1, -1, -1):
            if visible_flags[idx]:
                if self._items[idx][1]:
                    visible_flags[idx] = False
                break

        for (w, _), vis in zip(self._items, visible_flags):
            w.setVisible(vis)

        # Populate overflow menu with clean proxy actions
        self._overflow_menu.clear()
        added_any = False
        for w, is_sep in overflowed:
            if is_sep:
                if added_any:
                    self._overflow_menu.addSeparator()
                continue
            if isinstance(w, QToolButton):
                default_act = w.defaultAction()
                if default_act is not None:
                    if default_act.isCheckable():
                        proxy = QAction(
                            IconFactory.menu_icon_from(default_act.icon()),
                            default_act.text(),
                            self._overflow_menu,
                        )
                        proxy.setCheckable(True)
                        proxy.setChecked(default_act.isChecked())
                        proxy.setEnabled(default_act.isEnabled())
                        proxy.triggered.connect(lambda _ch=False, act=default_act: act.trigger())
                        default_act.toggled.connect(proxy.setChecked)
                        self._overflow_menu.addAction(proxy)
                    else:
                        self._overflow_menu.addAction(default_act)
                else:
                    proxy = QAction(
                        IconFactory.menu_icon_from(w.icon()) if w.isCheckable() else w.icon(),
                        w.text() or w.toolTip(),
                        self._overflow_menu,
                    )
                    proxy.setCheckable(w.isCheckable())
                    if w.isCheckable():
                        proxy.setChecked(w.isChecked())
                    proxy.setEnabled(w.isEnabled())
                    proxy.triggered.connect(lambda _ch=False, b=w: b.click())
                    self._overflow_menu.addAction(proxy)
                added_any = True
            elif hasattr(w, "isChecked") and hasattr(w, "toggle") and hasattr(w, "text"):
                # SwitchToggle or similar checkable control
                proxy = QAction(w.text(), self._overflow_menu)
                proxy.setCheckable(True)
                proxy.setChecked(bool(w.isChecked()))
                proxy.setEnabled(w.isEnabled())
                proxy.triggered.connect(lambda _ch=False, ctrl=w: ctrl.toggle())
                self._overflow_menu.addAction(proxy)
                added_any = True
            elif isinstance(w, QSpinBox):
                row = QWidget(self._overflow_menu)
                layout = QHBoxLayout(row)
                layout.setContentsMargins(8, 2, 8, 2)
                index = next(i for i, (item, _) in enumerate(self._items) if item is w)
                if index and isinstance(self._items[index - 1][0], QLabel):
                    layout.addWidget(QLabel(self._items[index - 1][0].text(), row))
                proxy = QSpinBox(row)
                proxy.setRange(w.minimum(), w.maximum())
                proxy.setSingleStep(w.singleStep())
                proxy.setPrefix(w.prefix())
                proxy.setSuffix(w.suffix())
                proxy.setValue(w.value())
                proxy.valueChanged.connect(w.setValue)
                w.valueChanged.connect(proxy.setValue)
                layout.addWidget(proxy)
                action = QWidgetAction(self._overflow_menu)
                action.setDefaultWidget(row)
                self._overflow_menu.addAction(action)
                added_any = True
            else:
                if hasattr(w, "currentText") and hasattr(w, "count"):
                    sub = self._overflow_menu.addMenu(w.currentText())
                    for i in range(w.count()):
                        item_act = QAction(w.itemText(i), sub)
                        item_act.setCheckable(True)
                        item_act.setChecked(i == w.currentIndex())
                        item_act.triggered.connect(lambda _ch=False, cb=w, idx=i: cb.setCurrentIndex(idx))
                        sub.addAction(item_act)
                    added_any = True

        self._overflow_btn.setVisible(added_any)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_overflow()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (
            QEvent.Type.FontChange,
            QEvent.Type.StyleChange,
            QEvent.Type.PaletteChange,
        ):
            self._sync_metrics()
            QTimer.singleShot(0, self._update_overflow)
