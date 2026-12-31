# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Dedicated dockable Stamps Library panel (Grid / List / Compact views, folders, search, import/export)."""

import json
from typing import Any, Callable, List, Optional, Tuple

from PyQt6.QtCore import QSettings, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QDrag, QIcon
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QSlider,
    QToolButton,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
    QSizePolicy,
)

from ..core.localization import get_localization, tr
from ..core.manual_order import move_items_before_after
from ..core.stamp_manager import StampManager
from ..models.stamp import StampPreset
from .dialogs.stamp_dialogs import MissingTilesetRemapDialog, StampEditorDialog
from .drag_drop_helpers import (
    DropHighlightTreeWidget,
    build_drag_pixmap,
    create_item_drag,
    folder_is_same_or_descendant,
    folder_name,
    folder_parent,
    normalize_folder_path,
    remap_folder_path,
    resolve_between_drop,
)
from .grid_folder_view import (
    FolderGridList,
    GridBreadcrumb,
    GRID_KIND_FOLDER,
    GRID_KIND_UP,
    GRID_VALUE_ROLE,
    configure_grid_metrics,
    create_folder_tile,
    create_up_tile,
    direct_child_folders,
    grid_item_kind,
    grid_item_value,
    mark_item_tile,
)
from .icons import IconFactory
from .widgets.responsive_flow_layout import ResponsiveFlowLayout


STAMP_MIME = "application/x-tmm-stamp-items"
STAMP_FOLDER_MIME = "application/x-tmm-stamp-folder"
_STAMP_ALL_TARGET = "__all_folders__"


class StampsListWidget(FolderGridList):
    """Stamps grid/list drag source with an accurate grabbed-item preview."""

    def __init__(self, panel: "StampsLibraryPanel", parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.panel = panel
        self._pressed_item: Optional[QListWidgetItem] = None
        self._drag_ids: List[str] = []
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed_item = self.itemAt(event.position().toPoint())
        super().mousePressEvent(event)

    def _clear_drag_state(self) -> None:
        self._drag_ids = []
        self._pressed_item = None
        self.clear_drop_target()
        self.panel.folder_tree.clear_drop_target()

    def startDrag(self, supported_actions: Qt.DropAction) -> None:
        items = list(self.selectedItems())
        pressed = self._pressed_item
        if pressed is not None and self.row(pressed) >= 0:
            if grid_item_kind(pressed) == GRID_KIND_FOLDER:
                path = normalize_folder_path(grid_item_value(pressed) or "")
                if path:
                    icon = pressed.icon()
                    if icon is None or icon.isNull():
                        icon = IconFactory.get_icon("folder", 32)
                    pixmap = build_drag_pixmap(icon, folder_name(path), count=1)
                    payload = json.dumps({"folder": path}).encode("utf-8")
                    drag = create_item_drag(
                        self, STAMP_FOLDER_MIME, payload, pixmap, drag_class=QDrag
                    )
                    try:
                        drag.exec(Qt.DropAction.MoveAction)
                    finally:
                        self._clear_drag_state()
                return
            if grid_item_kind(pressed) == GRID_KIND_UP:
                return
            if not pressed.isSelected():
                items = [pressed]
            elif pressed not in items:
                items.insert(0, pressed)
        ids: List[str] = []
        for item in items:
            if grid_item_kind(item) not in ("", "item"):
                continue
            sid = item.data(Qt.ItemDataRole.UserRole)
            if sid and sid not in ids:
                ids.append(sid)
        if not ids:
            return
        primary = None
        if pressed is not None and self.row(pressed) >= 0 and pressed.data(Qt.ItemDataRole.UserRole) in ids:
            primary = pressed
        elif items:
            primary = items[0]
        preset = self.panel.stamp_manager.get_stamp(primary.data(Qt.ItemDataRole.UserRole)) if primary else None
        title = preset.name if preset is not None else (primary.text().splitlines()[0].lstrip("★ ") if primary else "")
        icon = primary.icon() if primary is not None else None
        if icon is None or icon.isNull():
            icon = IconFactory.get_icon("stamp", 32)
        pixmap = build_drag_pixmap(icon, title, count=len(ids))
        payload = json.dumps({"ids": ids}).encode("utf-8")
        self._drag_ids = list(ids)
        drag = create_item_drag(self, STAMP_MIME, payload, pixmap, drag_class=QDrag)
        try:
            drag.exec(Qt.DropAction.MoveAction)
        finally:
            self._clear_drag_state()


class StampsFolderTree(DropHighlightTreeWidget):
    """Folder tree drop target (stamps + nested folders) with accent row highlight."""

    def __init__(self, panel: "StampsLibraryPanel", parent: Optional[QWidget] = None):
        super().__init__(parent, show_root_badge=True)
        self.panel = panel
        self._pressed_item: Optional[QTreeWidgetItem] = None
        self.setHeaderHidden(True)
        self.setIndentation(12)
        self.setAnimated(False)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setMinimumHeight(72)
        self.setMaximumHeight(140)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed_item = self.itemAt(event.position().toPoint())
        super().mousePressEvent(event)

    def _target_from_item(self, item: Optional[QTreeWidgetItem]) -> Optional[str]:
        if item is None:
            return ""
        kind = item.data(0, Qt.ItemDataRole.UserRole)
        if kind == "root":
            return ""
        if kind == "folder":
            return normalize_folder_path(item.data(0, Qt.ItemDataRole.UserRole + 1))
        return None  # "All folders" or unknown

    def _folder_between_context(self, event):
        mime = event.mimeData()
        if not mime.hasFormat(STAMP_FOLDER_MIME) or mime.hasFormat(STAMP_MIME):
            return None
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        target_item = self.itemAt(pos)
        if target_item is None or target_item.data(0, Qt.ItemDataRole.UserRole) != "folder":
            return None
        target_path = normalize_folder_path(target_item.data(0, Qt.ItemDataRole.UserRole + 1))
        if not target_path:
            return None
        try:
            data = json.loads(bytes(mime.data(STAMP_FOLDER_MIME)).decode("utf-8"))
            old_path = normalize_folder_path(data.get("folder"))
        except Exception:
            return None
        if not old_path or old_path == target_path:
            return None
        existing = set(self.panel.stamp_manager.list_folders())
        if old_path not in existing:
            return None
        if folder_parent(old_path) != folder_parent(target_path):
            return None
        rect = self.visualItemRect(target_item)
        center_after = True
        source_item = self._find_item_for_target(old_path)
        if source_item is not None and source_item is not target_item:
            source_rect = self.visualItemRect(source_item)
            center_after = (source_rect.top(), source_rect.left()) < (rect.top(), rect.left())
        in_zone, after = resolve_between_drop(
            rect,
            pos,
            vertical=True,
            edge_only=True,
            edge_ratio=0.28,
            center_after=center_after,
        )
        if not in_zone:
            return None
        return target_item, old_path, target_path, after

    def _find_item_for_target(self, target: str) -> Optional[QTreeWidgetItem]:
        stack = [self.topLevelItem(i) for i in range(self.topLevelItemCount())]
        while stack:
            item = stack.pop()
            if item is None:
                continue
            kind = item.data(0, Qt.ItemDataRole.UserRole)
            if target == "" and kind == "root":
                return item
            if target and kind == "folder" and normalize_folder_path(item.data(0, Qt.ItemDataRole.UserRole + 1)) == target:
                return item
            for idx in range(item.childCount()):
                stack.append(item.child(idx))
        return None

    def _apply_target_highlight(self, target: str) -> None:
        item = self._find_item_for_target(target)
        if item is not None:
            self.set_drop_target_item(item)
        else:
            self.set_drop_target_root()

    def _parse_drop(self, event) -> Optional[Tuple[str, Any, str]]:
        """Return (kind, payload, target_path) or None if invalid."""
        mime = event.mimeData()
        has_stamps = mime.hasFormat(STAMP_MIME)
        has_folder = mime.hasFormat(STAMP_FOLDER_MIME)
        if not has_stamps and not has_folder:
            return None
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        target = self._target_from_item(self.itemAt(pos))
        if target is None:
            return None
        try:
            if has_stamps:
                raw = bytes(mime.data(STAMP_MIME)).decode("utf-8")
                data = json.loads(raw)
                ids = [str(sid) for sid in data.get("ids", []) if sid]
                if not ids or not any(self.panel.stamp_manager.get_stamp(sid) for sid in ids):
                    return None
                return ("stamps", ids, target)
            raw = bytes(mime.data(STAMP_FOLDER_MIME)).decode("utf-8")
            data = json.loads(raw)
            old_path = normalize_folder_path(data.get("folder"))
            if not old_path:
                return None
            if folder_is_same_or_descendant(target, old_path):
                return None
            if target and target not in set(self.panel.stamp_manager.list_folders()):
                return None
            return ("folder", old_path, target)
        except Exception:
            return None

    def dragEnterEvent(self, event) -> None:
        between = self._folder_between_context(event)
        if between is not None:
            target_item, _old, _target, after = between
            self.set_drop_between_target(target_item, after)
            event.acceptProposedAction()
            return
        parsed = self._parse_drop(event)
        if parsed is None:
            self.clear_drop_target()
            if event.mimeData().hasFormat(STAMP_MIME) or event.mimeData().hasFormat(STAMP_FOLDER_MIME):
                event.ignore()
            else:
                super().dragEnterEvent(event)
            return
        self._apply_target_highlight(parsed[2])
        event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:
        between = self._folder_between_context(event)
        if between is not None:
            target_item, _old, _target, after = between
            self.set_drop_between_target(target_item, after)
            event.acceptProposedAction()
            return
        parsed = self._parse_drop(event)
        if parsed is None:
            self.clear_drop_target()
            if event.mimeData().hasFormat(STAMP_MIME) or event.mimeData().hasFormat(STAMP_FOLDER_MIME):
                event.ignore()
            else:
                super().dragMoveEvent(event)
            return
        self._apply_target_highlight(parsed[2])
        event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        between = self._folder_between_context(event)
        if between is not None:
            self.clear_drop_target()
            _target_item, old_path, target_path, after = between
            if self.panel._reorder_folders_to_target([old_path], target_path, after):
                event.setDropAction(Qt.DropAction.MoveAction)
                event.accept()
            else:
                event.ignore()
            return
        parsed = self._parse_drop(event)
        self.clear_drop_target()
        if parsed is None:
            event.ignore()
            return
        kind, payload, target = parsed
        if kind == "stamps":
            ok = self.panel._move_stamps_to_folder(payload, target)
        else:
            ok = self.panel._move_stamp_folder(payload, target)
        if ok:
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
        else:
            event.ignore()

    def startDrag(self, supported_actions: Qt.DropAction) -> None:
        item = self._pressed_item
        if item is None or item.data(0, Qt.ItemDataRole.UserRole) != "folder":
            return
        path = normalize_folder_path(item.data(0, Qt.ItemDataRole.UserRole + 1))
        if not path:
            return
        payload = json.dumps({"folder": path}).encode("utf-8")
        pixmap = build_drag_pixmap(item.icon(0), folder_name(path), count=1)
        drag = create_item_drag(self, STAMP_FOLDER_MIME, payload, pixmap, drag_class=QDrag)
        try:
            drag.exec(Qt.DropAction.MoveAction)
        finally:
            self._pressed_item = None
            self.clear_drop_target()


class StampsLibraryPanel(QWidget):
    """
    Dockable Stamps Library panel styled to match Tileset Library.
    Supports Grid/List/Compact views, thumbnail scaling, folders, favorites, recents,
    search/filter/sort, multi-select, randomizer pool selection, editing, and JSON/ZIP import/export.
    """

    stamp_activated = pyqtSignal(str)  # stamp_id (activates StampTool)
    randomizer_pool_requested = pyqtSignal(list)  # list of stamp_ids

    def __init__(
        self,
        stamp_manager: StampManager,
        asset_manager: Any,
        *,
        get_paint_item: Optional[Callable[[], Any]] = None,
        get_project_tile_size: Optional[Callable[[], int]] = None,
        settings: Optional[QSettings] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setObjectName("StampsLibraryPanel")
        self.stamp_manager = stamp_manager
        self.asset_manager = asset_manager
        self._get_paint_item = get_paint_item
        self._get_project_tile_size = get_project_tile_size
        self._settings = settings or QSettings("TileSetMapMaker", "TileSetMapMaker")

        self._view_mode: str = "grid"  # "grid", "list", "compact"
        self._thumb_size: int = 56
        self._folder_filter: Optional[str] = None  # None=all, ""=root, path=folder
        self._expanded_folders: set = set()

        self._init_ui()
        self.stamp_manager.stamps_changed.connect(self.refresh)
        if self.asset_manager is not None:
            self.asset_manager.assets_changed.connect(self._on_assets_changed)
            self.asset_manager.autotiles_changed.connect(self._on_assets_changed)
        get_localization().languageChanged.connect(self._apply_language)
        self.refresh()

    def _on_assets_changed(self) -> None:
        self.stamp_manager.invalidate_all_thumbnails()
        self.refresh()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(5)

        # Row 1: Title + quick action icon buttons
        header = ResponsiveFlowLayout()
        header.setSpacing(3)
        self.lbl_title = QLabel(tr("stamp.library.title", count=0), self)
        self.lbl_title.setStyleSheet("font-weight: 600;")
        self.lbl_title.setMinimumWidth(0)
        self.lbl_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        header.addWidget(self.lbl_title)

        self.btn_new_folder = self._make_icon_btn("folder", tr("stamp.action.new_folder"), self._create_folder)
        self.btn_import = self._make_icon_btn("import", tr("stamp.action.import"), self._import_stamps)
        self.btn_export = self._make_icon_btn("export", tr("stamp.action.export"), self._export_selected_or_all)
        self.btn_delete = self._make_icon_btn("trash", tr("stamp.action.delete"), self._delete_selected)
        for b in (self.btn_new_folder, self.btn_import, self.btn_export, self.btn_delete):
            header.addWidget(b)
        root.addLayout(header)

        # Row 2: Search input
        self.edit_search = QLineEdit(self)
        self.edit_search.setClearButtonEnabled(True)
        self.edit_search.setPlaceholderText(tr("stamp.search.placeholder"))
        self.edit_search.setMinimumWidth(0)
        self.edit_search.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.edit_search.textChanged.connect(self.refresh)
        root.addWidget(self.edit_search)

        # Row 3: View mode toggle + Filter + Sort
        controls = ResponsiveFlowLayout()
        controls.setSpacing(3)

        self.btn_view_grid = self._make_icon_btn("grid", tr("stamp.view.grid"), lambda: self.set_view_mode("grid"), checkable=True)
        self.btn_view_list = self._make_icon_btn("list", tr("stamp.view.list"), lambda: self.set_view_mode("list"), checkable=True)
        self.btn_view_compact = self._make_icon_btn("layout", tr("stamp.view.compact"), lambda: self.set_view_mode("compact"), checkable=True)
        self.btn_view_grid.setChecked(True)
        controls.addWidget(self.btn_view_grid)
        controls.addWidget(self.btn_view_list)
        controls.addWidget(self.btn_view_compact)

        self.cmb_filter = QComboBox(self)
        self.cmb_filter.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_filter.setMinimumWidth(0)
        self.cmb_filter.setMinimumContentsLength(4)
        self.cmb_filter.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self._populate_filter_combo()
        self.cmb_filter.currentIndexChanged.connect(self.refresh)
        controls.addWidget(self.cmb_filter)

        self.cmb_sort = QComboBox(self)
        self.cmb_sort.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_sort.setMinimumWidth(0)
        self.cmb_sort.setMinimumContentsLength(4)
        self.cmb_sort.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self._populate_sort_combo()
        self.cmb_sort.currentIndexChanged.connect(self._on_sort_changed)
        controls.addWidget(self.cmb_sort)
        root.addLayout(controls)

        # Row 4: Folder tree + thumbnail size slider
        folder_row = QHBoxLayout()
        folder_row.setSpacing(4)
        self.folder_tree = StampsFolderTree(self, self)
        self.folder_tree.itemClicked.connect(self._on_folder_tree_clicked)
        self.folder_tree.itemExpanded.connect(self._on_folder_tree_expanded)
        self.folder_tree.itemCollapsed.connect(self._on_folder_tree_collapsed)
        folder_row.addWidget(self.folder_tree, 1)

        self.slider_thumb = QSlider(Qt.Orientation.Horizontal, self)
        self.slider_thumb.setRange(36, 96)
        self.slider_thumb.setValue(self._thumb_size)
        self.slider_thumb.setFixedWidth(68)
        self.slider_thumb.setToolTip(tr("stamp.thumb_size.tooltip"))
        self.slider_thumb.valueChanged.connect(self._on_thumb_size_changed)
        folder_row.addWidget(self.slider_thumb, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(folder_row)

        # Grid folder breadcrumb (visible in Grid view)
        self.grid_breadcrumb = GridBreadcrumb(self)
        self.grid_breadcrumb.set_root(tr("stamp.folder.all"), None)
        self.grid_breadcrumb.pathRequested.connect(self._on_grid_breadcrumb_requested)
        self.grid_breadcrumb.setVisible(False)
        root.addWidget(self.grid_breadcrumb)

        # Main stamps list/grid view
        self.list_stamps = StampsListWidget(self, self)
        self.list_stamps.configure_drop(
            default_target=self._grid_default_drop_target,
            can_drop=self._grid_can_drop_stamps,
            perform_drop=self._grid_perform_stamps_drop,
            can_drop_between=self._grid_can_reorder_stamps,
            perform_drop_between=self._grid_perform_reorder_stamps,
            between_center_after=self._grid_between_center_after_stamps,
        )
        self.list_stamps.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list_stamps.setResizeMode(QListView.ResizeMode.Adjust)
        self.list_stamps.setWordWrap(True)
        self.list_stamps.setUniformItemSizes(False)
        self.list_stamps.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_stamps.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.list_stamps.setMinimumWidth(0)
        self.list_stamps.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding
        )
        self.list_stamps.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_stamps.customContextMenuRequested.connect(self._show_context_menu)
        self.list_stamps.itemClicked.connect(self._on_item_clicked)
        self.list_stamps.itemDoubleClicked.connect(self._on_item_double_clicked)
        root.addWidget(self.list_stamps, 1)

        self._apply_view_mode()

    def _make_icon_btn(
        self, icon_name: str, tooltip: str, slot: Callable[[], None], checkable: bool = False
    ) -> QToolButton:
        btn = QToolButton(self)
        btn.setIcon(IconFactory.get_icon(icon_name, 16))
        btn.setIconSize(QSize(15, 15))
        btn.setFixedSize(24, 24)
        btn.setToolTip(tooltip)
        btn.setCheckable(checkable)
        btn.clicked.connect(slot)
        return btn

    def _populate_filter_combo(self) -> None:
        current = self.cmb_filter.currentData() if self.cmb_filter.count() else "all"
        self.cmb_filter.blockSignals(True)
        self.cmb_filter.clear()
        for key, label_key in (
            ("all", "stamp.filter.all"),
            ("global", "stamp.scope.global"),
            ("project", "stamp.scope.project"),
            ("favorites", "stamp.filter.favorites"),
            ("recent", "stamp.filter.recent"),
        ):
            self.cmb_filter.addItem(tr(label_key), key)
        idx = self.cmb_filter.findData(current)
        if idx >= 0:
            self.cmb_filter.setCurrentIndex(idx)
        self.cmb_filter.blockSignals(False)

    def _populate_sort_combo(self) -> None:
        current = self.cmb_sort.currentData() if self.cmb_sort.count() else None
        if current is None:
            current = str(self._settings.value("stamps_panel/sort_mode", "name") or "name")
        if current not in ("name", "custom", "size", "layers", "recent"):
            current = "name"
        self.cmb_sort.blockSignals(True)
        self.cmb_sort.clear()
        for key, label_key in (
            ("name", "stamp.sort.name"),
            ("custom", "stamp.sort.custom"),
            ("size", "stamp.sort.size"),
            ("layers", "stamp.sort.layers"),
            ("recent", "stamp.sort.recent"),
        ):
            self.cmb_sort.addItem(tr(label_key), key)
        idx = self.cmb_sort.findData(current)
        if idx >= 0:
            self.cmb_sort.setCurrentIndex(idx)
        self.cmb_sort.blockSignals(False)

    def _on_sort_changed(self, _index: int) -> None:
        mode = str(self.cmb_sort.currentData() or "name")
        self._settings.setValue("stamps_panel/sort_mode", mode)
        self.refresh()

    def _activate_custom_sort_mode(self) -> None:
        mode = str(self.cmb_sort.currentData() or "name")
        if mode == "custom":
            return
        idx = self.cmb_sort.findData("custom")
        if idx >= 0:
            self.cmb_sort.blockSignals(True)
            self.cmb_sort.setCurrentIndex(idx)
            self.cmb_sort.blockSignals(False)
        self._settings.setValue("stamps_panel/sort_mode", "custom")

    def _find_folder_tree_item(self, path: str, kind: Optional[str] = None) -> Optional[QTreeWidgetItem]:
        clean_path = normalize_folder_path(path)
        stack = [self.folder_tree.topLevelItem(i) for i in range(self.folder_tree.topLevelItemCount())]
        while stack:
            item = stack.pop()
            if item is None:
                continue
            item_kind = item.data(0, Qt.ItemDataRole.UserRole)
            item_path = normalize_folder_path(item.data(0, Qt.ItemDataRole.UserRole + 1))
            if kind is not None:
                if item_kind == kind and (kind != "folder" or item_path == clean_path):
                    return item
            elif item_kind == "folder" and item_path == clean_path:
                return item
            for idx in range(item.childCount()):
                stack.append(item.child(idx))
        return None

    def _refresh_folder_tree(self) -> None:
        selected_filter = self._folder_filter
        self.folder_tree.blockSignals(True)
        self.folder_tree.clear_drop_target()
        self.folder_tree.clear()
        folder_icon = IconFactory.get_icon("folder", 14)

        all_item = QTreeWidgetItem(self.folder_tree, [tr("stamp.folder.all")])
        all_item.setIcon(0, IconFactory.get_icon("folder-open", 14))
        all_item.setData(0, Qt.ItemDataRole.UserRole, "all")

        root_item = QTreeWidgetItem(self.folder_tree, [tr("stamp.folder.root")])
        root_item.setIcon(0, folder_icon)
        root_item.setData(0, Qt.ItemDataRole.UserRole, "root")
        root_item.setData(0, Qt.ItemDataRole.UserRole + 1, "")

        nodes = {}
        def add_children(parent_path: str, parent_item: Optional[QTreeWidgetItem]) -> None:
            if self._stamp_custom_sort_active():
                child_paths = self.stamp_manager.ordered_child_folders(parent_path)
            else:
                child_paths = direct_child_folders(parent_path, self.stamp_manager.list_folders())
            for child in child_paths:
                clean = normalize_folder_path(child)
                if not clean:
                    continue
                name = folder_name(clean)
                if parent_item is not None:
                    item = QTreeWidgetItem(parent_item, [name])
                else:
                    item = QTreeWidgetItem(self.folder_tree, [name])
                item.setIcon(0, folder_icon)
                item.setData(0, Qt.ItemDataRole.UserRole, "folder")
                item.setData(0, Qt.ItemDataRole.UserRole + 1, clean)
                item.setToolTip(0, clean)
                item.setExpanded(clean in self._expanded_folders)
                nodes[clean] = item
                add_children(clean, item)
        add_children("", None)

        if selected_filter is None:
            target_item = all_item
        elif selected_filter == "":
            target_item = root_item
        else:
            target_item = nodes.get(normalize_folder_path(selected_filter))
            if target_item is None:
                self._folder_filter = None
                target_item = all_item
        self.folder_tree.setCurrentItem(target_item)
        self.folder_tree.blockSignals(False)

    def _on_folder_tree_clicked(self, item: QTreeWidgetItem, _column: int = 0) -> None:
        if item is None:
            return
        kind = item.data(0, Qt.ItemDataRole.UserRole)
        if kind == "all":
            new_filter: Optional[str] = None
        elif kind == "root":
            new_filter = ""
        elif kind == "folder":
            new_filter = normalize_folder_path(item.data(0, Qt.ItemDataRole.UserRole + 1))
        else:
            return
        if new_filter != self._folder_filter:
            self._folder_filter = new_filter
            self.refresh()

    def _on_folder_tree_expanded(self, item: QTreeWidgetItem) -> None:
        if item is not None and item.data(0, Qt.ItemDataRole.UserRole) == "folder":
            path = normalize_folder_path(item.data(0, Qt.ItemDataRole.UserRole + 1))
            if path:
                self._expanded_folders.add(path)

    def _on_folder_tree_collapsed(self, item: QTreeWidgetItem) -> None:
        if item is not None and item.data(0, Qt.ItemDataRole.UserRole) == "folder":
            path = normalize_folder_path(item.data(0, Qt.ItemDataRole.UserRole + 1))
            self._expanded_folders.discard(path)

    def _apply_language(self, _lang: str) -> None:
        self.edit_search.setPlaceholderText(tr("stamp.search.placeholder"))
        self.btn_new_folder.setToolTip(tr("stamp.action.new_folder"))
        self.btn_import.setToolTip(tr("stamp.action.import"))
        self.btn_export.setToolTip(tr("stamp.action.export"))
        self.btn_delete.setToolTip(tr("stamp.action.delete"))
        self.btn_view_grid.setToolTip(tr("stamp.view.grid"))
        self.btn_view_list.setToolTip(tr("stamp.view.list"))
        self.btn_view_compact.setToolTip(tr("stamp.view.compact"))
        self.slider_thumb.setToolTip(tr("stamp.thumb_size.tooltip"))
        self._populate_filter_combo()
        self._populate_sort_combo()
        self.refresh()

    def set_view_mode(self, mode: str) -> None:
        if mode not in ("grid", "list", "compact"):
            return
        self._view_mode = mode
        self.btn_view_grid.setChecked(mode == "grid")
        self.btn_view_list.setChecked(mode == "list")
        self.btn_view_compact.setChecked(mode == "compact")
        self._apply_view_mode()
        self.refresh()

    def _apply_view_mode(self) -> None:
        if self._view_mode == "grid":
            self.list_stamps.setViewMode(QListView.ViewMode.IconMode)
            configure_grid_metrics(self.list_stamps, self._thumb_size)
            self.list_stamps.setSpacing(4)
        elif self._view_mode == "list":
            self.list_stamps.setViewMode(QListView.ViewMode.ListMode)
            sz = min(48, max(28, self._thumb_size - 8))
            self.list_stamps.setIconSize(QSize(sz, sz))
            self.list_stamps.setGridSize(QSize())
            self.list_stamps.setSpacing(2)
        else:
            self.list_stamps.setViewMode(QListView.ViewMode.ListMode)
            self.list_stamps.setIconSize(QSize(24, 24))
            self.list_stamps.setGridSize(QSize())
            self.list_stamps.setSpacing(1)
        self.grid_breadcrumb.setVisible(
            self._view_mode == "grid" and not self._stamp_grid_flat_filtered()
        )

    def _on_thumb_size_changed(self, value: int) -> None:
        self._thumb_size = value
        self._apply_view_mode()
        self.refresh()

    def _build_tooltip(self, preset: StampPreset) -> str:
        lines = [
            f"{preset.name}",
            tr("stamp.info.dims_layers", w=preset.width, h=preset.height, layers=preset.layer_count),
            tr("stamp.info.anchor", x=preset.anchor[0], y=preset.anchor[1]),
            f"{tr('stamp.field.scope')}: {tr('stamp.scope.project') if preset.scope == 'project' else tr('stamp.scope.global')}",
        ]
        if preset.folder:
            lines.append(f"{tr('stamp.field.folder')}: {preset.folder}")
        if preset.tags:
            lines.append(f"{tr('stamp.field.tags')}: {', '.join(preset.tags)}")
        if preset.description:
            lines.append(preset.description)

        tileset_names = []
        missing = []
        for aid in sorted(preset.referenced_asset_ids()):
            asset = self.asset_manager.get_asset(aid) if self.asset_manager else None
            autotile = self.asset_manager.rpg_autotiles.get(aid) if self.asset_manager else None
            if asset is not None:
                tileset_names.append(asset.name)
            elif autotile is not None:
                tileset_names.append(autotile.name)
            else:
                missing.append(preset.asset_refs.get(aid, {}).get("name", aid))
        if tileset_names:
            lines.append(f"{tr('stamp.info.tilesets')}: {', '.join(tileset_names)}")
        if missing:
            lines.append(f"⚠ {tr('stamp.error.missing_tileset')}: {', '.join(missing)}")
        return "\n".join(lines)

    def _stamp_grid_flat_filtered(self) -> bool:
        if self.edit_search.text().strip():
            return True
        filt = self.cmb_filter.currentData() or "all"
        return filt in ("favorites", "recent")

    def _stamp_scope_filter(self) -> str:
        filt = self.cmb_filter.currentData() or "all"
        return filt if filt in ("global", "project") else "all"

    def _stamp_custom_sort_active(self) -> bool:
        return str(self.cmb_sort.currentData() or "name") == "custom"

    def _stamp_direct_child_folders(self) -> List[str]:
        current = "" if self._folder_filter is None else normalize_folder_path(self._folder_filter)
        if self._stamp_custom_sort_active():
            return self.stamp_manager.ordered_child_folders(current)
        return direct_child_folders(current, self.stamp_manager.list_folders())

    def _stamp_folder_count(self, folder_path: str) -> int:
        scope = self._stamp_scope_filter()
        clean = normalize_folder_path(folder_path)
        prefix = clean + "/" if clean else ""
        count = 0
        for preset in self.stamp_manager.stamps.values():
            if scope in ("global", "project") and preset.scope != scope:
                continue
            folder = normalize_folder_path(preset.folder)
            if folder == clean or (prefix and folder.startswith(prefix)):
                count += 1
        return count

    def _stamp_up_value(self) -> Optional[str]:
        current = self._folder_filter
        if current is None:
            return None
        clean = normalize_folder_path(current)
        if clean == "":
            return _STAMP_ALL_TARGET
        parent = folder_parent(clean)
        return parent if parent else ""

    def _resolve_stamp_target(self, value: Optional[str]) -> Optional[str]:
        if value == _STAMP_ALL_TARGET:
            return None
        return None if value is None else normalize_folder_path(value)

    def _update_stamp_grid_breadcrumb(self) -> None:
        current = self._folder_filter
        if current is None:
            self.grid_breadcrumb.set_root(tr("stamp.folder.all"), None)
            self.grid_breadcrumb.set_path("")
        elif normalize_folder_path(current) == "":
            self.grid_breadcrumb.set_root(tr("stamp.folder.root"), "")
            self.grid_breadcrumb.set_path("")
        else:
            self.grid_breadcrumb.set_root(tr("stamp.folder.all"), None)
            self.grid_breadcrumb.set_path(normalize_folder_path(current))
        self.grid_breadcrumb.setVisible(
            self._view_mode == "grid" and not self._stamp_grid_flat_filtered()
        )

    def _stamp_item_text(self, preset: StampPreset) -> str:
        star = "★ " if preset.favorite else ""
        if self._view_mode == "grid":
            return f"{star}{preset.name}\n{preset.width}×{preset.height} · {preset.layer_count}L"
        if self._view_mode == "list":
            scope_tag = "P" if preset.scope == "project" else "G"
            return f"{star}{preset.name}  [{preset.width}×{preset.height}, {preset.layer_count}L, {scope_tag}]"
        return f"{star}{preset.name} ({preset.width}×{preset.height})"

    def refresh(self) -> None:
        selected_ids = set(self.selected_stamp_ids())
        self._refresh_folder_tree()
        filt = self.cmb_filter.currentData() or "all"
        sort_by = self.cmb_sort.currentData() or "name"
        search = self.edit_search.text()
        scope = self._stamp_scope_filter()
        favorites_only = filt == "favorites"
        recent_only = filt == "recent"
        is_grid = self._view_mode == "grid"
        flat_filtered = is_grid and self._stamp_grid_flat_filtered()

        self.list_stamps.blockSignals(True)
        self.list_stamps.clear()
        icon_px = self.list_stamps.iconSize().width() or self._thumb_size

        folders_to_show: List[str] = []
        if is_grid and not flat_filtered:
            folders_to_show = self._stamp_direct_child_folders()

        if is_grid and flat_filtered:
            stamps = self.stamp_manager.query_stamps(
                search=search,
                scope=scope,
                folder=None,
                favorites_only=favorites_only,
                recent_only=recent_only,
                sort_by=sort_by,
            )
        else:
            stamps = self.stamp_manager.query_stamps(
                search=search,
                scope=scope,
                folder=self._folder_filter,
                favorites_only=favorites_only,
                recent_only=recent_only,
                sort_by=sort_by,
            )
            if is_grid and not flat_filtered:
                current = self._folder_filter
                if current is None:
                    # "All Folders" keeps every stamp visible alongside folder tiles.
                    pass
                else:
                    clean = normalize_folder_path(current)
                    stamps = [
                        s for s in stamps
                        if normalize_folder_path(s.folder) == clean
                    ]
        self.lbl_title.setText(tr("stamp.library.title", count=len(stamps)))

        if is_grid and not flat_filtered:
            up_value = self._stamp_up_value()
            if up_value is not None:
                up_tile = create_up_tile("" if up_value == _STAMP_ALL_TARGET else up_value, icon_px)
                up_tile.setData(GRID_VALUE_ROLE, up_value)
                self.list_stamps.addItem(up_tile)
            for child in folders_to_show:
                tile = create_folder_tile(child, self._stamp_folder_count(child), icon_px)
                self.list_stamps.addItem(tile)

        for preset in stamps:
            text = self._stamp_item_text(preset)
            pm = self.stamp_manager.get_thumbnail(preset.id, self.asset_manager, size=icon_px)
            item = QListWidgetItem(QIcon(pm), text)
            item.setData(Qt.ItemDataRole.UserRole, preset.id)
            mark_item_tile(item, preset.id)
            item.setToolTip(self._build_tooltip(preset))
            self.list_stamps.addItem(item)
            if preset.id == self.stamp_manager.active_stamp_id or preset.id in selected_ids:
                item.setSelected(True)
        self.list_stamps.blockSignals(False)
        self._update_stamp_grid_breadcrumb()

    def selected_stamp_ids(self) -> List[str]:
        return [
            item.data(Qt.ItemDataRole.UserRole)
            for item in self.list_stamps.selectedItems()
            if item.data(Qt.ItemDataRole.UserRole)
        ]

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        if grid_item_kind(item) in (GRID_KIND_FOLDER, GRID_KIND_UP):
            return
        sid = item.data(Qt.ItemDataRole.UserRole)
        if sid:
            self.stamp_manager.set_active_stamp(sid)

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        kind = grid_item_kind(item)
        if kind == GRID_KIND_FOLDER:
            self._navigate_stamp_folder(grid_item_value(item) or "")
            return
        if kind == GRID_KIND_UP:
            value = grid_item_value(item)
            self._navigate_stamp_folder(self._resolve_stamp_target(value))
            return
        sid = item.data(Qt.ItemDataRole.UserRole)
        if sid:
            self.stamp_manager.set_active_stamp(sid)
            self.stamp_activated.emit(sid)

    def _clear_stamp_grid_filters(self) -> None:
        if self.edit_search.text():
            self.edit_search.blockSignals(True)
            self.edit_search.clear()
            self.edit_search.blockSignals(False)
        if (self.cmb_filter.currentData() or "all") != "all":
            self.cmb_filter.blockSignals(True)
            idx = self.cmb_filter.findData("all")
            if idx >= 0:
                self.cmb_filter.setCurrentIndex(idx)
            self.cmb_filter.blockSignals(False)

    def _navigate_stamp_folder(self, target: object) -> None:
        if target is None:
            resolved: Optional[str] = None
        else:
            clean = normalize_folder_path(str(target))
            if clean and clean not in set(self.stamp_manager.list_folders()):
                return
            resolved = clean
        self._clear_stamp_grid_filters()
        self._folder_filter = resolved
        self.refresh()
        self.list_stamps.verticalScrollBar().setValue(0)

    def _on_grid_breadcrumb_requested(self, path: object) -> None:
        self._navigate_stamp_folder(path)

    # -- Grid folder drag & drop -----------------------------------------
    def _grid_default_drop_target(self) -> str:
        if self._folder_filter:
            return normalize_folder_path(self._folder_filter)
        return ""

    def _parse_stamp_grid_drop(self, mime, target: str):
        if mime is None:
            return None
        has_stamps = mime.hasFormat(STAMP_MIME)
        has_folder = mime.hasFormat(STAMP_FOLDER_MIME)
        if not has_stamps and not has_folder:
            return None
        target_clean = normalize_folder_path(target)
        folders = set(self.stamp_manager.list_folders())
        if target_clean and target_clean not in folders:
            return None
        try:
            if has_stamps:
                raw = bytes(mime.data(STAMP_MIME)).decode("utf-8")
                data = json.loads(raw)
                ids = [str(sid) for sid in data.get("ids", []) if sid]
                if not ids or not any(self.stamp_manager.get_stamp(sid) for sid in ids):
                    return None
                return ("stamps", ids, target_clean)
            raw = bytes(mime.data(STAMP_FOLDER_MIME)).decode("utf-8")
            data = json.loads(raw)
            old_path = normalize_folder_path(data.get("folder"))
            if not old_path or old_path not in folders:
                return None
            if folder_is_same_or_descendant(target_clean, old_path):
                return None
            return ("folder", old_path, target_clean)
        except Exception:
            return None

    def _grid_can_drop_stamps(self, mime, target: str) -> bool:
        if self._view_mode != "grid":
            return False
        return self._parse_stamp_grid_drop(mime, target) is not None

    def _grid_perform_stamps_drop(self, mime, target: str) -> bool:
        parsed = self._parse_stamp_grid_drop(mime, target)
        if parsed is None:
            return False
        kind, payload, target_clean = parsed
        if kind == "stamps":
            return self._move_stamps_to_folder(payload, target_clean)
        return self._move_stamp_folder(payload, target_clean)

    def _base_stamp_ids_in_folder(self, folder: str) -> List[str]:
        clean = normalize_folder_path(folder)
        sort_by = str(self.cmb_sort.currentData() or "name")
        ordered = self.stamp_manager.query_stamps(
            scope="all",
            folder=clean,
            sort_by=sort_by,
        )
        return [
            s.id for s in ordered
            if normalize_folder_path(s.folder) == clean
        ]

    def _reorder_stamps_to_target(self, moving_ids: List[str], target_id: str, after: bool) -> bool:
        target = self.stamp_manager.get_stamp(target_id)
        if target is None or not moving_ids or target_id in moving_ids:
            return False
        clean = normalize_folder_path(target.folder)
        for sid in moving_ids:
            preset = self.stamp_manager.get_stamp(sid)
            if preset is None or normalize_folder_path(preset.folder) != clean:
                return False
        base_ids = self._base_stamp_ids_in_folder(clean)
        if target_id not in base_ids:
            return False
        new_ids = move_items_before_after(base_ids, moving_ids, target_id, after)
        if not self.stamp_manager.reorder_stamps(clean, new_ids):
            return False
        self._activate_custom_sort_mode()
        self.refresh()
        return True

    def _base_folder_paths_in_parent(self, parent_path: str) -> List[str]:
        parent = normalize_folder_path(parent_path)
        if self._stamp_custom_sort_active():
            return list(self.stamp_manager.ordered_child_folders(parent))
        return direct_child_folders(parent, self.stamp_manager.list_folders())

    def _reorder_folders_to_target(self, moving_paths: List[str], target_path: str, after: bool) -> bool:
        target = normalize_folder_path(target_path)
        moving = [normalize_folder_path(p) for p in moving_paths if normalize_folder_path(p)]
        if not target or not moving or target in moving:
            return False
        existing = set(self.stamp_manager.list_folders())
        if target not in existing:
            return False
        parent = folder_parent(target)
        for path in moving:
            if path not in existing or folder_parent(path) != parent:
                return False
        base_paths = self._base_folder_paths_in_parent(parent)
        new_paths = move_items_before_after(base_paths, moving, target, after)
        if not self.stamp_manager.reorder_folders(parent, new_paths):
            return False
        self._activate_custom_sort_mode()
        self.refresh()
        return True

    def _parse_stamp_single_folder_mime(self, mime) -> Optional[str]:
        if mime is None or not mime.hasFormat(STAMP_FOLDER_MIME) or mime.hasFormat(STAMP_MIME):
            return None
        try:
            data = json.loads(bytes(mime.data(STAMP_FOLDER_MIME)).decode("utf-8"))
            path = normalize_folder_path(data.get("folder"))
            return path or None
        except Exception:
            return None

    def _grid_can_reorder_stamps(self, mime, item: QListWidgetItem, after: bool) -> bool:
        if item is None:
            return False
        kind = grid_item_kind(item)
        value = grid_item_value(item)
        if kind == GRID_KIND_FOLDER:
            if not value:
                return False
            old_path = self._parse_stamp_single_folder_mime(mime)
            if not old_path or old_path == normalize_folder_path(value):
                return False
            if old_path not in set(self.stamp_manager.list_folders()):
                return False
            return folder_parent(old_path) == folder_parent(normalize_folder_path(value))
        if kind == "item":
            if mime is None or not mime.hasFormat(STAMP_MIME) or mime.hasFormat(STAMP_FOLDER_MIME):
                return False
            try:
                data = json.loads(bytes(mime.data(STAMP_MIME)).decode("utf-8"))
                ids = [str(sid) for sid in data.get("ids", []) if sid]
            except Exception:
                return False
            target = self.stamp_manager.get_stamp(value)
            if target is None or not ids or value in ids:
                return False
            folder = normalize_folder_path(target.folder)
            for sid in ids:
                preset = self.stamp_manager.get_stamp(sid)
                if preset is None or normalize_folder_path(preset.folder) != folder:
                    return False
            return True
        return False

    def _grid_perform_reorder_stamps(self, mime, item: QListWidgetItem, after: bool) -> bool:
        if not self._grid_can_reorder_stamps(mime, item, after):
            return False
        kind = grid_item_kind(item)
        value = grid_item_value(item) or ""
        if kind == GRID_KIND_FOLDER:
            old_path = self._parse_stamp_single_folder_mime(mime)
            if not old_path:
                return False
            return self._reorder_folders_to_target([old_path], value, after)
        try:
            data = json.loads(bytes(mime.data(STAMP_MIME)).decode("utf-8"))
            ids = [str(sid) for sid in data.get("ids", []) if sid]
        except Exception:
            return False
        return self._reorder_stamps_to_target(ids, value, after)

    def _grid_between_center_after_stamps(self, mime, item: QListWidgetItem) -> Optional[bool]:
        if item is None:
            return None
        source_item = None
        if mime is not None and mime.hasFormat(STAMP_MIME) and not mime.hasFormat(STAMP_FOLDER_MIME):
            try:
                data = json.loads(bytes(mime.data(STAMP_MIME)).decode("utf-8"))
                ids = [str(sid) for sid in data.get("ids", []) if sid]
            except Exception:
                ids = []
            source_id = ids[0] if ids else None
            for index in range(self.list_stamps.count()):
                candidate = self.list_stamps.item(index)
                if candidate is not None and grid_item_kind(candidate) == "item" and grid_item_value(candidate) == source_id:
                    source_item = candidate
                    break
        elif mime is not None and mime.hasFormat(STAMP_FOLDER_MIME):
            source_path = self._parse_stamp_single_folder_mime(mime)
            for index in range(self.list_stamps.count()):
                candidate = self.list_stamps.item(index)
                if candidate is not None and grid_item_kind(candidate) == GRID_KIND_FOLDER and grid_item_value(candidate) == source_path:
                    source_item = candidate
                    break
        if source_item is None or source_item is item:
            return None
        source_rect = self.list_stamps.visualItemRect(source_item)
        target_rect = self.list_stamps.visualItemRect(item)
        return (source_rect.top(), source_rect.left()) < (target_rect.top(), target_rect.left())

    def _show_context_menu(self, pos) -> None:
        menu_item = self.list_stamps.itemAt(pos)
        if menu_item is not None and grid_item_kind(menu_item) == GRID_KIND_FOLDER:
            folder_path = grid_item_value(menu_item) or ""
            menu = QMenu(self)
            menu.addAction(
                tr("grid.action.open"), lambda: self._navigate_stamp_folder(folder_path)
            )
            menu.exec(self.list_stamps.viewport().mapToGlobal(pos))
            return
        ids = self.selected_stamp_ids()
        menu = QMenu(self)

        if len(ids) == 1:
            sid = ids[0]
            preset = self.stamp_manager.get_stamp(sid)
            if preset is not None:
                act_use = menu.addAction(tr("stamp.action.use"))
                act_use.triggered.connect(lambda: self.stamp_activated.emit(sid))
                act_edit = menu.addAction(tr("stamp.action.edit"))
                act_edit.triggered.connect(lambda: self.edit_stamp(sid))
                act_rename = menu.addAction(tr("stamp.action.rename"))
                act_rename.triggered.connect(lambda: self._rename_stamp(sid))
                act_dup = menu.addAction(tr("stamp.action.duplicate"))
                act_dup.triggered.connect(lambda: self.stamp_manager.duplicate_stamp(sid))
                act_fav = menu.addAction(tr("stamp.action.toggle_favorite"))
                act_fav.triggered.connect(lambda: self.stamp_manager.toggle_favorite(sid))
                menu.addSeparator()

                # Scope transfer
                other_scope = "project" if preset.scope == "global" else "global"
                act_copy_scope = menu.addAction(tr(f"stamp.action.copy_to_{other_scope}"))
                act_copy_scope.triggered.connect(lambda: self.stamp_manager.copy_to_scope(sid, other_scope))
                act_move_scope = menu.addAction(tr(f"stamp.action.move_to_{other_scope}"))
                act_move_scope.triggered.connect(lambda: self.stamp_manager.move_to_scope(sid, other_scope))

                # Missing tileset remap if needed
                missing = [
                    aid for aid in preset.referenced_asset_ids()
                    if self.asset_manager and self.asset_manager.get_asset(aid) is None
                    and aid not in self.asset_manager.rpg_autotiles
                ]
                if missing:
                    act_remap = menu.addAction(tr("stamp.action.remap_tilesets"))
                    act_remap.triggered.connect(lambda: self._remap_tilesets(sid, missing))

        if ids:
            menu.addSeparator()
            act_move_folder = menu.addAction(tr("stamp.action.move_to_folder"))
            act_move_folder.triggered.connect(lambda: self._move_selected_to_folder(ids))
            act_rand = menu.addAction(tr("stamp.action.use_as_randomizer_pool"))
            act_rand.triggered.connect(lambda: self.randomizer_pool_requested.emit(ids))
            act_exp = menu.addAction(tr("stamp.action.export_selected"))
            act_exp.triggered.connect(lambda: self._export_ids(ids))
            act_del = menu.addAction(tr("stamp.action.delete"))
            act_del.triggered.connect(self._delete_selected)

        menu.addSeparator()
        act_new_f = menu.addAction(tr("stamp.action.new_folder"))
        act_new_f.triggered.connect(self._create_folder)
        act_imp = menu.addAction(tr("stamp.action.import"))
        act_imp.triggered.connect(self._import_stamps)
        menu.exec(self.list_stamps.viewport().mapToGlobal(pos))

    def edit_stamp(self, stamp_id: str) -> None:
        preset = self.stamp_manager.get_stamp(stamp_id)
        if not preset:
            return
        dlg = StampEditorDialog(
            preset,
            self.stamp_manager,
            self.asset_manager,
            get_paint_item=self._get_paint_item,
            parent=self,
        )
        if dlg.exec():
            if dlg.save_as_new_requested:
                self.stamp_manager.add_stamp(dlg.working, asset_manager=self.asset_manager)
            else:
                self.stamp_manager.update_stamp(dlg.working, asset_manager=self.asset_manager)

    def _rename_stamp(self, stamp_id: str) -> None:
        preset = self.stamp_manager.get_stamp(stamp_id)
        if not preset:
            return
        new_name, ok = QInputDialog.getText(
            self, tr("stamp.action.rename"), tr("stamp.field.name"), text=preset.name
        )
        if ok and new_name.strip():
            self.stamp_manager.rename_stamp(stamp_id, new_name.strip())

    def _create_folder(self) -> None:
        name, ok = QInputDialog.getText(
            self, tr("stamp.action.new_folder"), tr("stamp.field.folder")
        )
        if ok and name.strip():
            self.stamp_manager.create_folder(name.strip())

    def _move_selected_to_folder(self, ids: List[str]) -> None:
        folders = ["", *self.stamp_manager.list_folders()]
        current = ids[0] if ids else None
        preset = self.stamp_manager.get_stamp(current)
        curr_index = folders.index(preset.folder) if preset and preset.folder in folders else 0
        folder, ok = QInputDialog.getItem(
            self, tr("stamp.action.move_to_folder"), tr("stamp.field.folder"), folders, curr_index, True
        )
        if ok:
            self._move_stamps_to_folder(ids, folder.strip())

    def _move_stamps_to_folder(self, ids: List[str], target: str) -> bool:
        target = normalize_folder_path(target)
        try:
            ok = self.stamp_manager.move_stamps_to_folder(ids, target)
        except Exception:
            ok = False
        if not ok:
            QMessageBox.warning(
                self, tr("palette.move_error_title"), tr("drag.move_failed")
            )
        return ok

    def _move_stamp_folder(self, old_path: str, target: str) -> bool:
        old_clean = normalize_folder_path(old_path)
        target_clean = normalize_folder_path(target)
        if folder_is_same_or_descendant(target_clean, old_clean):
            QMessageBox.warning(
                self, tr("palette.move_error_title"), tr("drag.folder_move_failed")
            )
            return False
        try:
            new_path = self.stamp_manager.move_folder(old_clean, target_clean)
        except Exception:
            new_path = None
        if new_path is None:
            QMessageBox.warning(
                self, tr("palette.move_error_title"), tr("drag.folder_move_failed")
            )
            return False
        mapping = {old_clean: new_path}
        self._expanded_folders = {
            remap_folder_path(path, mapping) for path in self._expanded_folders
        }
        if self._folder_filter and folder_is_same_or_descendant(self._folder_filter, old_clean):
            self._folder_filter = remap_folder_path(self._folder_filter, mapping)
        self.refresh()
        return True

    def _remap_tilesets(self, stamp_id: str, missing_ids: List[str]) -> None:
        preset = self.stamp_manager.get_stamp(stamp_id)
        if not preset or not self.asset_manager:
            return
        available = list(self.asset_manager.assets.values())
        dlg = MissingTilesetRemapDialog(preset, missing_ids, available, parent=self)
        if dlg.exec():
            remapping = dlg.get_remapping()
            for old_id, new_id in remapping.items():
                preset.remap_asset_id(old_id, new_id, asset_manager=self.asset_manager)
            if remapping:
                self.stamp_manager.update_stamp(preset, asset_manager=self.asset_manager)

    def _delete_selected(self) -> None:
        ids = self.selected_stamp_ids()
        if not ids:
            return
        res = QMessageBox.question(
            self,
            tr("stamp.action.delete"),
            tr("stamp.confirm.delete", count=len(ids)),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if res == QMessageBox.StandardButton.Yes:
            self.stamp_manager.remove_stamps(ids)

    def _export_selected_or_all(self) -> None:
        ids = self.selected_stamp_ids() or list(self.stamp_manager.stamps.keys())
        self._export_ids(ids)

    def _export_ids(self, ids: List[str]) -> None:
        if not ids:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("stamp.action.export"),
            "stamps.tmstamp.json",
            tr("stamp.file_filter.export"),
        )
        if not path:
            return
        include_tilesets = path.lower().endswith(".zip")
        try:
            count = self.stamp_manager.export_stamps(
                ids, path, asset_manager=self.asset_manager, include_tilesets=include_tilesets
            )
            QMessageBox.information(
                self, tr("stamp.action.export"), tr("stamp.export.success", count=count)
            )
        except Exception as exc:
            QMessageBox.warning(self, tr("stamp.action.export"), str(exc))

    def _import_stamps(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("stamp.action.import"),
            "",
            tr("stamp.file_filter.import"),
        )
        if not path:
            return
        try:
            tile_size = self._get_project_tile_size() if self._get_project_tile_size else None
            summary = self.stamp_manager.import_stamps(
                path,
                conflict_policy="rename",
                target_scope="global",
                asset_manager=self.asset_manager,
                project_tile_size=tile_size,
            )
            msg = tr(
                "stamp.import.summary",
                imported=summary["imported"],
                skipped=summary["skipped"],
                renamed=summary["renamed"],
            )
            if summary["missing_assets"]:
                msg += f"\n⚠ {tr('stamp.error.missing_tileset')}: {', '.join(summary['missing_assets'])}"
            if summary["tile_size_warnings"]:
                msg += f"\n⚠ {tr('stamp.error.tile_size_mismatch')}: {', '.join(summary['tile_size_warnings'])}"
            QMessageBox.information(self, tr("stamp.action.import"), msg)
        except Exception as exc:
            QMessageBox.warning(self, tr("stamp.action.import"), str(exc))
