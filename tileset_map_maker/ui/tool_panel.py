# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
from typing import Optional, Dict, List, Tuple
from PyQt6.QtCore import Qt, QSize, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QWidget,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QToolButton,
    QButtonGroup,
    QLayout,
    QFrame,
    QSizePolicy,
    QStyle,
    QDockWidget,
)

from ..core.tools import (
    BaseTool,
    BrushTool,
    EraserTool,
    FillTool,
    LineTool,
    RectTool,
    SelectTool,
    StampTool,
    EyedropperTool,
    ObjectTool,
    WandTool,
)
from .icons import IconFactory
from ..core.localization import tr, get_localization


class CompactToolDockTitleBar(QWidget):
    """
    Adaptive title bar for ToolDock.
    In narrow vertical mode, omits the text label and uses compact icon buttons so
    the dock header never forces ToolDock wider than a single column of tool buttons.
    In horizontal or floating mode, displays the full localized title.
    """

    def __init__(self, dock: QDockWidget, title: str = "", parent: Optional[QWidget] = None):
        super().__init__(parent or dock)
        self._dock = dock
        self._compact_vertical = False
        self.setObjectName("CompactToolDockTitleBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(2, 2, 2, 2)
        self._layout.setSpacing(2)

        self._title_label = QLabel(title, self)
        self._title_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._layout.addWidget(self._title_label, 1)

        self._float_btn = QToolButton(self)
        self._float_btn.setAutoRaise(False)
        self._float_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._float_btn.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_TitleBarNormalButton))
        self._float_btn.clicked.connect(self._toggle_floating)
        self._layout.addWidget(self._float_btn)

        self._close_btn = QToolButton(self)
        self._close_btn.setAutoRaise(False)
        self._close_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._close_btn.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_TitleBarCloseButton))
        self._close_btn.clicked.connect(self._dock.close)
        self._layout.addWidget(self._close_btn)

        self.set_title(title)
        self.set_compact_vertical(True)

    def _toggle_floating(self) -> None:
        self._dock.setFloating(not self._dock.isFloating())

    def set_title(self, title: str) -> None:
        self._title_label.setText(title)
        self.setToolTip(title)

    def set_compact_vertical(self, compact: bool) -> None:
        self._compact_vertical = compact
        if compact:
            self._title_label.hide()
            self._layout.setContentsMargins(2, 2, 2, 2)
            self._layout.setSpacing(2)
            self._layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._float_btn.setFixedSize(15, 15)
            self._float_btn.setIconSize(QSize(10, 10))
            self._close_btn.setFixedSize(15, 15)
            self._close_btn.setIconSize(QSize(10, 10))
            self.setMinimumWidth(0)
            self.setFixedHeight(20)
        else:
            self._title_label.show()
            self._layout.setContentsMargins(8, 3, 4, 3)
            self._layout.setSpacing(4)
            self._layout.setAlignment(Qt.AlignmentFlag.AlignVCenter)
            self._float_btn.setFixedSize(18, 18)
            self._float_btn.setIconSize(QSize(12, 12))
            self._close_btn.setFixedSize(18, 18)
            self._close_btn.setIconSize(QSize(12, 12))
            self.setMinimumWidth(0)
            self.setFixedHeight(max(24, self._title_label.sizeHint().height() + 8))
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        if self._compact_vertical:
            return QSize(36, 20)
        return QSize(max(100, self._title_label.sizeHint().width() + 56), self.height() or 26)

    def minimumSizeHint(self) -> QSize:
        if self._compact_vertical:
            return QSize(36, 20)
        return QSize(44, 24)


class ToolPanel(QWidget):
    """
    Adaptive tools panel on the side of the canvas with crisp vector icons.
    Automatically transitions from vertical to horizontal layout when flattened
    or when docked to top/bottom dock areas.
    """
    tool_changed = pyqtSignal(BaseTool)
    orientation_changed = pyqtSignal(object)
    compact_size_changed = pyqtSignal()

    TOOL_DEFS: List[Tuple[str, str]] = [
        ("brush", tr("tool.brush") + " (B)"),
        ("eraser", tr("tool.eraser") + " (E)"),
        ("fill", tr("tool.fill") + " (G)"),
        ("line", tr("tool.line") + " (L)"),
        ("rect", tr("tool.rect") + " (U)"),
        ("select", tr("tool.select") + " (S)"),
        ("wand", tr("tool.wand") + " (W)"),
        ("object", tr("tool.object") + " (V)"),
        ("eyedropper", tr("tool.eyedropper") + " (I)"),
        ("stamp", tr("tool.stamp") + " (T)"),
    ]

    # Insert subtle logical separators after Fill, Rect, and Object
    _GROUP_BREAKS = {2, 4, 7}

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.tools: Dict[str, BaseTool] = {
            "brush": BrushTool(),
            "eraser": EraserTool(),
            "fill": FillTool(),
            "line": LineTool(),
            "rect": RectTool(),
            "select": SelectTool(),
            "wand": WandTool(),
            "object": ObjectTool(),
            "eyedropper": EyedropperTool(),
            "stamp": StampTool(),
        }

        self.buttons: Dict[str, QToolButton] = {}
        self._separators: List[QFrame] = []
        self.current_orientation = Qt.Orientation.Vertical
        self._wrapped_cols: int = len(self.TOOL_DEFS)
        self._wrapped_rows: int = 1
        self.current_layout: Optional[QLayout] = None
        self._layout_mode: Optional[str] = None
        self._orientation_update_in_progress = False
        self._dock_orientation: Optional[Qt.Orientation] = Qt.Orientation.Vertical
        self._orientation_update_pending = False

        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self._create_buttons()
        self._apply_orientation(Qt.Orientation.Vertical)
        self._apply_language(get_localization().get_language())
        get_localization().languageChanged.connect(self._apply_language)

    def _apply_language(self, _language: str) -> None:
        specs = {
            "brush": ("tool.brush", "B", "tool.desc.brush"),
            "eraser": ("tool.eraser", "E", "tool.desc.eraser"),
            "fill": ("tool.fill", "G", "tool.desc.fill"),
            "line": ("tool.line", "L", "tool.desc.line"),
            "rect": ("tool.rect", "U", "tool.desc.rect"),
            "select": ("tool.select", "S", "tool.desc.select"),
            "wand": ("tool.wand", "W", "tool.desc.wand"),
            "object": ("tool.object", "V", "tool.desc.object"),
            "eyedropper": ("tool.eyedropper", "I", "tool.desc.eyedropper"),
            "stamp": ("tool.stamp", "T", "tool.desc.stamp"),
        }
        for key, button in self.buttons.items():
            title_k, sc, desc_k = specs[key]
            desc = tr(desc_k)
            if desc and desc != desc_k:
                button.setToolTip(f"{tr(title_k)} ({sc})\n{desc}")
            else:
                button.setToolTip(f"{tr(title_k)} ({sc})")

    def _create_buttons(self) -> None:
        self.btn_group = QButtonGroup(self)
        self.btn_group.setExclusive(True)

        tool_btn_style = """
            QToolButton {
                background-color: #27272a;
                border: 1px solid #3f3f46;
                border-radius: 6px;
                padding: 4px;
            }
            QToolButton:hover {
                background-color: #3f3f46;
                border-color: #60a5fa;
            }
            QToolButton:pressed {
                background-color: #1d4ed8;
                border-color: #2563eb;
            }
            QToolButton:checked {
                background-color: #2563eb;
                border: 2px solid #93c5fd;
            }
            QToolButton:checked:hover {
                background-color: #1d4ed8;
                border-color: #bfdbfe;
            }
        """

        for key, tooltip in self.TOOL_DEFS:
            btn = QToolButton(self)
            btn.setIcon(IconFactory.get_icon(key, size=24))
            btn.setIconSize(QSize(22, 22))
            btn.setToolTip(tooltip)
            btn.setCheckable(True)
            btn.setFixedSize(36, 36)
            btn.setStyleSheet(tool_btn_style)
            self.btn_group.addButton(btn)
            btn.clicked.connect(lambda checked, k=key: self._on_tool_clicked(k))
            self.buttons[key] = btn

        self.buttons["brush"].setChecked(True)

    def _clear_current_layout(self) -> None:
        if isinstance(self.layout(), QGridLayout):
            while self.layout().count():
                self.layout().takeAt(0)
        for sep in self._separators:
            sep.setParent(None)
            sep.deleteLater()
        self._separators.clear()

    def _make_separator(self, orientation: Qt.Orientation) -> QFrame:
        sep = QFrame(self)
        if orientation == Qt.Orientation.Horizontal:
            sep.setFrameShape(QFrame.Shape.VLine)
            sep.setFixedSize(2, 24)
        else:
            sep.setFrameShape(QFrame.Shape.HLine)
            sep.setFixedSize(24, 2)
        sep.setStyleSheet("background-color: #3f3f46; border: none;")
        self._separators.append(sep)
        return sep

    def _single_row_width(self) -> int:
        btn_w = next(iter(self.buttons.values())).width() if self.buttons else 36
        n = len(self.TOOL_DEFS)
        seps = len(self._GROUP_BREAKS)
        return 8 + n * btn_w + seps * 2 + (n + seps - 1) * 4

    def _single_col_height(self) -> int:
        btn_h = next(iter(self.buttons.values())).height() if self.buttons else 36
        n = len(self.TOOL_DEFS)
        seps = len(self._GROUP_BREAKS)
        return 8 + n * btn_h + seps * 2 + (n + seps - 1) * 4

    def _compute_horizontal_cols(self) -> int:
        single_w = self._single_row_width()
        if not self.isVisible() or self.width() <= 0 or self.width() >= single_w:
            return len(self.TOOL_DEFS)
        btn_w = next(iter(self.buttons.values())).width() if self.buttons else 36
        avail_w = max(btn_w, self.width() - 8)
        return max(1, min(len(self.TOOL_DEFS), (avail_w + 4) // (btn_w + 4)))

    def _apply_orientation(self, orientation: Qt.Orientation, force: bool = False) -> None:
        cols_target = (
            self._compute_horizontal_cols()
            if orientation == Qt.Orientation.Horizontal
            else 1
        )
        if self._orientation_update_in_progress or (
            not force
            and self.current_layout is not None
            and orientation == self.current_orientation
            and cols_target == self._wrapped_cols
        ):
            return
        self._orientation_update_in_progress = True
        orientation_changed = orientation != self.current_orientation
        prev_rows = self._wrapped_rows
        self.current_orientation = orientation
        self._wrapped_cols = cols_target
        self._clear_current_layout()
        grid = self.layout()
        if not isinstance(grid, QGridLayout):
            grid = QGridLayout(self)
        self.current_layout = grid
        total_slots = len(self.TOOL_DEFS) + len(self._GROUP_BREAKS)
        for index in range(total_slots + 2):
            grid.setRowStretch(index, 0)
            grid.setColumnStretch(index, 0)
        grid.setContentsMargins(4, 4, 4, 4)
        grid.setHorizontalSpacing(4)
        grid.setVerticalSpacing(4)

        btn_w = next(iter(self.buttons.values())).width() if self.buttons else 36
        btn_h = next(iter(self.buttons.values())).height() if self.buttons else 36
        # Never force a huge minimum width (e.g. 422px) that bloats adjacent sidebars or main window!
        self.setMinimumWidth(btn_w + 8)
        self.setMaximumWidth(16777215)
        self.setMaximumHeight(16777215)

        if orientation == Qt.Orientation.Horizontal:
            if cols_target >= len(self.TOOL_DEFS):
                self._wrapped_rows = 1
                col = 0
                for idx, (key, _) in enumerate(self.TOOL_DEFS):
                    grid.addWidget(self.buttons[key], 0, col)
                    col += 1
                    if idx in self._GROUP_BREAKS:
                        grid.addWidget(self._make_separator(orientation), 0, col, Qt.AlignmentFlag.AlignCenter)
                        col += 1
                grid.setColumnStretch(col, 1)
                grid.setRowStretch(1, 1)
            else:
                # Compact multi-row wrapping when horizontal dock is narrower than single row
                row = 0
                col = 0
                for idx, (key, _) in enumerate(self.TOOL_DEFS):
                    grid.addWidget(self.buttons[key], row, col)
                    col += 1
                    if col >= cols_target:
                        col = 0
                        row += 1
                self._wrapped_rows = row + (1 if col > 0 else 0)
                grid.setColumnStretch(cols_target, 1)
                grid.setRowStretch(self._wrapped_rows, 1)
            needed_h = 8 + self._wrapped_rows * btn_h + max(0, self._wrapped_rows - 1) * 4
            self.setMinimumHeight(needed_h)
            if self._dock_orientation == Qt.Orientation.Horizontal:
                # Top/Bottom dock: strictly compact vertical height, never stretch vertically
                self.setMaximumHeight(needed_h)
                self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            else:
                self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        else:
            self._wrapped_rows = len(self.TOOL_DEFS)
            self.setMinimumHeight(btn_h + 8)
            row = 0
            for idx, (key, _) in enumerate(self.TOOL_DEFS):
                grid.addWidget(self.buttons[key], row, 0)
                row += 1
                if idx in self._GROUP_BREAKS:
                    grid.addWidget(self._make_separator(orientation), row, 0, Qt.AlignmentFlag.AlignCenter)
                    row += 1
            grid.setRowStretch(row, 1)
            grid.setColumnStretch(1, 1)
            self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)

        self.updateGeometry()
        self._orientation_update_in_progress = False
        if orientation_changed:
            self.orientation_changed.emit(orientation)
        elif self._wrapped_rows != prev_rows:
            self.compact_size_changed.emit()

    def sizeHint(self) -> QSize:
        btn_w = next(iter(self.buttons.values())).width() if self.buttons else 36
        btn_h = next(iter(self.buttons.values())).height() if self.buttons else 36
        if self.current_orientation == Qt.Orientation.Horizontal:
            if self._wrapped_cols >= len(self.TOOL_DEFS):
                return QSize(self._single_row_width(), btn_h + 8)
            w = 8 + self._wrapped_cols * btn_w + max(0, self._wrapped_cols - 1) * 4
            h = 8 + self._wrapped_rows * btn_h + max(0, self._wrapped_rows - 1) * 4
            return QSize(w, h)
        return QSize(btn_w + 8, self._single_col_height())

    def minimumSizeHint(self) -> QSize:
        btn_w = next(iter(self.buttons.values())).width() if self.buttons else 36
        btn_h = next(iter(self.buttons.values())).height() if self.buttons else 36
        return QSize(btn_w + 8, btn_h + 8)

    def _update_orientation(self, force: bool = False) -> None:
        self._orientation_update_pending = False
        vertical_height = self._single_col_height()
        if self._dock_orientation == Qt.Orientation.Horizontal:
            target = Qt.Orientation.Horizontal
        elif self._dock_orientation is None:
            if not self.isVisible() or self.height() <= 0 or self.width() <= 0:
                if force:
                    self._apply_orientation(self.current_orientation, force=True)
                return
            target = (
                Qt.Orientation.Horizontal
                if self.width() > self.height()
                else Qt.Orientation.Vertical
            )
        else:
            btn_w = next(iter(self.buttons.values())).width() if self.buttons else 36
            if not self.isVisible() or self.height() <= 0 or self.width() < (2 * btn_w + 12):
                target = Qt.Orientation.Vertical
            else:
                target = (
                    Qt.Orientation.Horizontal
                    if self.height() < vertical_height
                    else Qt.Orientation.Vertical
                )
        cols_needed = (
            self._compute_horizontal_cols()
            if target == Qt.Orientation.Horizontal
            else 1
        )
        if force or target != self.current_orientation or cols_needed != self._wrapped_cols:
            self._apply_orientation(target, force=force)
        elif (
            target == Qt.Orientation.Vertical
            and self._dock_orientation == Qt.Orientation.Vertical
            and self.width() > self.sizeHint().width()
        ):
            self.compact_size_changed.emit()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._orientation_update_pending:
            self._orientation_update_pending = True
            QTimer.singleShot(0, self._update_orientation)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if not self.isVisible():
            return
        if not self._orientation_update_pending:
            self._orientation_update_pending = True
            QTimer.singleShot(0, self._update_orientation)

    def on_dock_location_changed(self, area: Qt.DockWidgetArea) -> None:
        if area in (Qt.DockWidgetArea.TopDockWidgetArea, Qt.DockWidgetArea.BottomDockWidgetArea):
            self._dock_orientation = Qt.Orientation.Horizontal
        elif area in (Qt.DockWidgetArea.LeftDockWidgetArea, Qt.DockWidgetArea.RightDockWidgetArea):
            self._dock_orientation = Qt.Orientation.Vertical
        else:
            self._dock_orientation = None
        self._update_orientation(force=True)

    def _on_tool_clicked(self, key: str) -> None:
        tool = self.tools.get(key)
        if tool:
            self.tool_changed.emit(tool)

    def select_tool_by_key(self, key: str) -> None:
        if key in self.buttons:
            self.buttons[key].setChecked(True)
            self._on_tool_clicked(key)

    def get_tool(self, key: str) -> Optional[BaseTool]:
        return self.tools.get(key)
