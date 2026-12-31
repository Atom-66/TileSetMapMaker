# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Shared folder navigation tiles, breadcrumb and drop targets for icon-grid views."""

from typing import Callable, List, Optional, Tuple

from PyQt6.QtCore import QEvent, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QDrag, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QHBoxLayout,
    QLabel,
    QListView,
    QListWidget,
    QListWidgetItem,
    QToolButton,
    QWidget,
)

from ..core.localization import tr
from .drag_drop_helpers import (
    accent_color,
    build_drag_pixmap,
    create_item_drag,
    folder_parent,
    folder_ancestors,
    folder_name,
    normalize_folder_path,
    paint_between_drop_indicator,
    paint_between_drop_indicator_vertical,
    paint_folder_drop_highlight,
    resolve_between_drop,
    theme_token_color,
)
from .icons import IconFactory

# Shared data roles used by grid items across all library panels.
GRID_KIND_ROLE = Qt.ItemDataRole.UserRole + 20
GRID_VALUE_ROLE = Qt.ItemDataRole.UserRole + 21
GRID_KIND_FOLDER = "folder"
GRID_KIND_ITEM = "item"
GRID_KIND_UP = "up"


def configure_grid_metrics(view: QListWidget, icon_size: int) -> None:
    """Apply consistent icon-grid sizing with enough room for two label lines."""
    icon_size = max(24, int(icon_size))
    width = max(icon_size + 32, 88)
    height = max(icon_size + 46, 84)
    view.setIconSize(QSize(icon_size, icon_size))
    view.setGridSize(QSize(width, height))


def make_folder_icon(icon_size: int) -> QIcon:
    size = max(24, int(icon_size))
    accent = accent_color()
    try:
        pixmap = IconFactory._render_pixmap("folder", size, accent, accent)
        if pixmap is not None and not pixmap.isNull():
            return QIcon(pixmap)
    except Exception:
        pass
    return IconFactory.get_icon("folder", size)


def make_up_icon(icon_size: int) -> QIcon:
    size = max(24, int(icon_size))
    accent = accent_color()
    try:
        pixmap = IconFactory._render_pixmap("up", size, accent, accent)
        if pixmap is not None and not pixmap.isNull():
            return QIcon(pixmap)
    except Exception:
        pass
    return IconFactory.get_icon("up", size)


def folder_count_label(count: int) -> str:
    count = int(count)
    key = "grid.folder.count_one" if count == 1 else "grid.folder.count"
    return tr(key, count=count)


def create_folder_tile(path: str, count: int, icon_size: int) -> QListWidgetItem:
    clean = normalize_folder_path(path)
    count_text = folder_count_label(count)
    item = QListWidgetItem(
        make_folder_icon(icon_size),
        f"{folder_name(clean)}\n{count_text}",
    )
    item.setData(GRID_KIND_ROLE, GRID_KIND_FOLDER)
    item.setData(GRID_VALUE_ROLE, clean)
    item.setToolTip(f"{clean}\n{count_text}")
    item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
    item.setFlags(
        Qt.ItemFlag.ItemIsEnabled
        | Qt.ItemFlag.ItemIsSelectable
        | Qt.ItemFlag.ItemIsDragEnabled
    )
    return item


def create_up_tile(parent_path: str, icon_size: int) -> QListWidgetItem:
    parent = normalize_folder_path(parent_path)
    item = QListWidgetItem(make_up_icon(icon_size), "..")
    item.setData(GRID_KIND_ROLE, GRID_KIND_UP)
    item.setData(GRID_VALUE_ROLE, parent)
    item.setToolTip(tr("grid.nav.up"))
    item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
    item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
    return item


def mark_item_tile(item: QListWidgetItem, value: str) -> QListWidgetItem:
    item.setData(GRID_KIND_ROLE, GRID_KIND_ITEM)
    item.setData(GRID_VALUE_ROLE, value)
    item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
    item.setFlags(
        Qt.ItemFlag.ItemIsEnabled
        | Qt.ItemFlag.ItemIsSelectable
        | Qt.ItemFlag.ItemIsDragEnabled
    )
    return item


def grid_item_kind(item: Optional[QListWidgetItem]) -> str:
    if item is None:
        return ""
    value = item.data(GRID_KIND_ROLE)
    return str(value) if value else ""


def grid_item_value(item: Optional[QListWidgetItem]) -> Optional[str]:
    if item is None:
        return None
    value = item.data(GRID_VALUE_ROLE)
    return None if value is None else str(value)


class GridBreadcrumb(QWidget):
    """Clickable folder breadcrumb for grid navigation."""

    pathRequested = pyqtSignal(object)

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(2, 1, 2, 1)
        self._layout.setSpacing(2)
        self._root_label = tr("grid.root_library")
        self._root_value = ""
        self._path = ""

    def set_root(self, label: str, value: object = "") -> None:
        if label == self._root_label and value == self._root_value:
            return
        self._root_label = label
        self._root_value = value
        self._rebuild()

    def set_path(self, path: Optional[str]) -> None:
        clean = normalize_folder_path(path)
        if clean == self._path:
            return
        self._path = clean
        self._rebuild()

    def current_path(self) -> str:
        return self._path

    def _clear_layout(self) -> None:
        while self._layout.count():
            entry = self._layout.takeAt(0)
            widget = entry.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def _add_button(self, label: str, value: object, *, bold: bool = False) -> None:
        button = QToolButton(self)
        button.setText(label)
        button.setAutoRaise(True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        if bold:
            font = button.font()
            font.setBold(True)
            button.setFont(font)
        button.clicked.connect(lambda _checked=False, v=value: self.pathRequested.emit(v))
        self._layout.addWidget(button)

    def _add_separator(self) -> None:
        label = QLabel("›", self)
        color = theme_token_color("text_secondary", "#a1a1aa")
        label.setStyleSheet(f"color: {color.name()}; font-weight: 600;")
        self._layout.addWidget(label)

    def _rebuild(self) -> None:
        self._clear_layout()
        self._add_button(self._root_label, self._root_value, bold=not self._path)
        ancestors = folder_ancestors(self._path)
        for index, ancestor in enumerate(ancestors):
            self._add_separator()
            self._add_button(
                folder_name(ancestor),
                ancestor,
                bold=index == len(ancestors) - 1,
            )
        self._layout.addStretch(1)


class FolderGridList(QListWidget):
    """Icon-mode grid with folder tiles as accent-highlighted drop targets."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._pressed_item: Optional[QListWidgetItem] = None
        self._drop_target_item: Optional[QListWidgetItem] = None
        self._drop_empty = False
        self._drop_between_item: Optional[QListWidgetItem] = None
        self._drop_between_after = False
        self._escape_filter_installed = False
        self._default_target: Callable[[], str] = lambda: ""
        self._can_drop: Callable[[object, str], bool] = lambda _mime, _target: False
        self._perform_drop: Callable[[object, str], bool] = lambda _mime, _target: False
        self._can_drop_between: Optional[Callable[[object, QListWidgetItem, bool], bool]] = None
        self._perform_drop_between: Optional[Callable[[object, QListWidgetItem, bool], bool]] = None
        self._between_center_after: Optional[Callable[[object, QListWidgetItem], Optional[bool]]] = None
        self._drag_provider: Optional[Callable[[], Optional[Tuple[QIcon, str, int, str, bytes]]]] = None
        self._drag_cleanup: Optional[Callable[[], None]] = None

        self.setViewMode(QListView.ViewMode.IconMode)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setWrapping(True)
        self.setWordWrap(True)
        self.setUniformItemSizes(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setAcceptDrops(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setDropIndicatorShown(False)

    def configure_drop(
        self,
        *,
        default_target: Callable[[], str],
        can_drop: Callable[[object, str], bool],
        perform_drop: Callable[[object, str], bool],
        drag_provider: Optional[Callable[[], Optional[Tuple[QIcon, str, int, str, bytes]]]] = None,
        drag_cleanup: Optional[Callable[[], None]] = None,
        can_drop_between: Optional[Callable[[object, QListWidgetItem, bool], bool]] = None,
        perform_drop_between: Optional[Callable[[object, QListWidgetItem, bool], bool]] = None,
        between_center_after: Optional[Callable[[object, QListWidgetItem], Optional[bool]]] = None,
    ) -> None:
        self._default_target = default_target
        self._can_drop = can_drop
        self._perform_drop = perform_drop
        self._drag_provider = drag_provider
        self._drag_cleanup = drag_cleanup
        self._can_drop_between = can_drop_between
        self._perform_drop_between = perform_drop_between
        self._between_center_after = between_center_after

    # -- selection / drag source ----------------------------------------
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed_item = self.itemAt(event.position().toPoint())
        super().mousePressEvent(event)

    def startDrag(self, supported_actions: Qt.DropAction) -> None:
        if self._drag_provider is None:
            return
        payload = self._drag_provider()
        if not payload:
            return
        icon, title, count, mime_type, raw = payload
        pixmap = build_drag_pixmap(icon, title, count=count)
        drag = create_item_drag(self, mime_type, raw, pixmap, drag_class=QDrag)
        try:
            drag.exec(Qt.DropAction.MoveAction)
        finally:
            if self._drag_cleanup is not None:
                self._drag_cleanup()
            self._pressed_item = None
            self.clear_drop_target()

    # -- drop target highlight ------------------------------------------
    def set_drop_target_item(self, item: Optional[QListWidgetItem]) -> None:
        changed = (
            item is not self._drop_target_item
            or self._drop_empty
            or self._drop_between_item is not None
        )
        self._drop_target_item = item
        self._drop_empty = False
        self._drop_between_item = None
        self._drop_between_after = False
        if item is not None:
            self._install_escape_filter()
        else:
            self._remove_escape_filter()
        if changed:
            self.viewport().update()

    def set_drop_target_empty(self) -> None:
        changed = (
            not self._drop_empty
            or self._drop_target_item is not None
            or self._drop_between_item is not None
        )
        self._drop_target_item = None
        self._drop_between_item = None
        self._drop_between_after = False
        self._drop_empty = True
        self._install_escape_filter()
        if changed:
            self.viewport().update()

    def set_drop_between_target(self, item: Optional[QListWidgetItem], after: bool = False) -> None:
        changed = (
            item is not self._drop_between_item
            or bool(after) != self._drop_between_after
            or self._drop_target_item is not None
            or self._drop_empty
        )
        self._drop_target_item = None
        self._drop_empty = False
        self._drop_between_item = item
        self._drop_between_after = bool(after)
        if item is not None:
            self._install_escape_filter()
        else:
            self._remove_escape_filter()
        if changed:
            self.viewport().update()

    def clear_drop_target(self) -> None:
        if (
            self._drop_target_item is None
            and not self._drop_empty
            and self._drop_between_item is None
            and not self._escape_filter_installed
        ):
            return
        self._drop_target_item = None
        self._drop_empty = False
        self._drop_between_item = None
        self._drop_between_after = False
        self._remove_escape_filter()
        self.viewport().update()

    def has_drop_target(self) -> bool:
        return (
            self._drop_target_item is not None
            or self._drop_empty
            or self._drop_between_item is not None
        )

    @property
    def drop_target_item(self) -> Optional[QListWidgetItem]:
        return self._drop_target_item

    @property
    def drop_between_item(self) -> Optional[QListWidgetItem]:
        return self._drop_between_item

    @property
    def drop_between_after(self) -> bool:
        return self._drop_between_after

    def _install_escape_filter(self) -> None:
        app = QApplication.instance()
        if app is not None and not self._escape_filter_installed:
            app.installEventFilter(self)
            self._escape_filter_installed = True

    def _remove_escape_filter(self) -> None:
        app = QApplication.instance()
        if app is not None and self._escape_filter_installed:
            app.removeEventFilter(self)
        self._escape_filter_installed = False

    def eventFilter(self, watched, event) -> bool:
        if self._escape_filter_installed and watched is QApplication.instance():
            if event.type() in (QEvent.Type.ApplicationDeactivate, QEvent.Type.WindowDeactivate):
                self.clear_drop_target()
            elif event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
                self.clear_drop_target()
        return super().eventFilter(watched, event)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if not self.has_drop_target():
            return
        painter = QPainter(self.viewport())
        accent = accent_color()
        if self._drop_between_item is not None:
            try:
                if self.row(self._drop_between_item) >= 0:
                    rect = self.visualItemRect(self._drop_between_item)
                    if not rect.isEmpty():
                        if self.viewMode() == QListView.ViewMode.IconMode:
                            paint_between_drop_indicator_vertical(
                                painter, rect, accent, self._drop_between_after
                            )
                        else:
                            paint_between_drop_indicator(
                                painter, rect.adjusted(2, 0, -2, 0), accent, self._drop_between_after
                            )
            except RuntimeError:
                self._drop_between_item = None
        elif self._drop_target_item is not None:
            try:
                if self.row(self._drop_target_item) >= 0:
                    rect = self.visualItemRect(self._drop_target_item)
                    if not rect.isEmpty():
                        paint_folder_drop_highlight(painter, rect.adjusted(2, 2, -2, -2), accent)
            except RuntimeError:
                self._drop_target_item = None
        elif self._drop_empty:
            rect = self.viewport().rect().adjusted(2, 2, -3, -3)
            fill = QColor(accent)
            fill.setAlpha(24)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setBrush(fill)
            painter.setPen(QPen(accent, 2.0))
            painter.drawRoundedRect(rect, 4.0, 4.0)
        painter.end()

    def _event_pos(self, event):
        return event.position().toPoint() if hasattr(event, "position") else event.pos()

    def _resolve_drop(self, event) -> Tuple[Optional[str], bool]:
        """Return (target_folder, is_folder_tile) for a drag position."""
        pos = self._event_pos(event)
        item = self.itemAt(pos)
        if item is None:
            return self._default_target(), False
        if grid_item_kind(item) != GRID_KIND_FOLDER:
            return None, False
        value = grid_item_value(item)
        if value is None:
            return None, False
        return normalize_folder_path(value), True

    def _between_after_for(self, mime, item: QListWidgetItem, rect, vertical: bool) -> Tuple[bool, bool]:
        center_after = None
        if self._between_center_after is not None:
            try:
                center_after = self._between_center_after(mime, item)
            except Exception:
                center_after = None
        return resolve_between_drop(
            rect,
            self._current_drop_pos,
            vertical=vertical,
            edge_only=(grid_item_kind(item) == GRID_KIND_FOLDER),
            edge_ratio=0.30,
            center_after=center_after,
        )

    def _resolve_drop_plan(self, event) -> dict:
        mime = event.mimeData()
        pos = self._event_pos(event)
        self._current_drop_pos = pos
        item = self.itemAt(pos)
        plan = {
            "item": item,
            "target": None,
            "on_folder": False,
            "between_item": None,
            "between_after": False,
            "can": False,
        }
        if item is None:
            target = self._default_target()
            plan["target"] = target
            plan["can"] = bool(self._can_drop(mime, target))
            return plan

        kind = grid_item_kind(item)
        value = grid_item_value(item)
        if kind in (GRID_KIND_FOLDER, GRID_KIND_ITEM):
            rect = self.visualItemRect(item)
            vertical = self.viewMode() != QListView.ViewMode.IconMode
            in_zone, after = self._between_after_for(mime, item, rect, vertical)
            if (
                in_zone
                and self._can_drop_between is not None
                and self._can_drop_between(mime, item, after)
            ):
                plan["between_item"] = item
                plan["between_after"] = after
                plan["can"] = True
                return plan
            if kind == GRID_KIND_FOLDER and value is not None:
                target = normalize_folder_path(value)
                plan["target"] = target
                plan["on_folder"] = True
                plan["can"] = bool(self._can_drop(mime, target))
                return plan
            return plan
        return plan

    def _apply_drop_highlight(self, item: Optional[QListWidgetItem], target: Optional[str], on_folder: bool) -> None:
        if on_folder and item is not None:
            self.set_drop_target_item(item)
        elif target is not None:
            self.set_drop_target_empty()
        else:
            self.clear_drop_target()

    def _apply_plan_highlight(self, plan: dict) -> None:
        if plan["between_item"] is not None:
            self.set_drop_between_target(plan["between_item"], plan["between_after"])
        elif plan["target"] is None or not plan["can"]:
            self.clear_drop_target()
        elif plan["on_folder"] and plan["item"] is not None:
            self.set_drop_target_item(plan["item"])
        else:
            self.set_drop_target_empty()

    def dragEnterEvent(self, event) -> None:
        plan = self._resolve_drop_plan(event)
        if not plan["can"]:
            self.clear_drop_target()
            event.ignore()
            return
        self._apply_plan_highlight(plan)
        event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:
        plan = self._resolve_drop_plan(event)
        if not plan["can"]:
            self.clear_drop_target()
            event.ignore()
            return
        self._apply_plan_highlight(plan)
        event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        plan = self._resolve_drop_plan(event)
        self.clear_drop_target()
        if not plan["can"]:
            event.ignore()
            return
        if plan["between_item"] is not None:
            if (
                self._perform_drop_between is not None
                and self._perform_drop_between(
                    event.mimeData(), plan["between_item"], plan["between_after"]
                )
            ):
                event.setDropAction(Qt.DropAction.MoveAction)
                event.accept()
            else:
                event.ignore()
            return
        target = plan["target"]
        if target is None or not self._can_drop(event.mimeData(), target):
            event.ignore()
            return
        if self._perform_drop(event.mimeData(), target):
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self.clear_drop_target()
        super().dragLeaveEvent(event)

    def hideEvent(self, event) -> None:
        self.clear_drop_target()
        super().hideEvent(event)


def folder_count_for(
    folder_path: str,
    item_folders: List[str],
) -> int:
    """Count items inside a folder and all of its nested subfolders."""
    clean = normalize_folder_path(folder_path)
    prefix = clean + "/" if clean else ""
    if not clean:
        return len(item_folders)
    return sum(
        1
        for raw in item_folders
        if normalize_folder_path(raw) == clean
        or normalize_folder_path(raw).startswith(prefix)
    )


def direct_child_folders(folder_path: str, all_folders: List[str]) -> List[str]:
    """Return immediate subfolder paths of folder_path sorted by name."""
    clean = normalize_folder_path(folder_path)
    children = [
        normalize_folder_path(path)
        for path in all_folders
        if normalize_folder_path(path)
        and folder_parent(normalize_folder_path(path)) == clean
    ]
    return sorted(set(children), key=lambda p: folder_name(p).casefold())
