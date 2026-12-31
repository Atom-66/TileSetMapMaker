# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""
Independent dockable Paths Library panel (List / Grid views, folders, search,
filtering, sorting, favorites, context menu, and non-destructive preset actions).
"""
import os
import json
import time
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from PyQt6.QtCore import QSettings, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QDrag, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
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
    QPushButton,
    QStackedWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
    QSizePolicy,
)

from ..core.localization import get_localization, tr
from ..core.manual_order import manual_order_key, move_items_before_after
from ..core.paths.prebuilt_analyzer import (
    analyze_prebuilt_region,
    detect_material_groups,
    detect_tilesetter_blocks_in_sheet,
)
from ..core.rpg_autotile import (
    AutotileFormat,
    RPGAutotile,
    extract_packed_tileset_image,
    synthesize_from_tileset_context,
)
from .dock_manager import configure_resizable_dialog
from .drag_drop_helpers import (
    DropHighlightTreeWidget,
    accent_color,
    build_drag_pixmap,
    collect_folder_paths,
    create_item_drag,
    folder_ancestors,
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
    configure_grid_metrics,
    create_folder_tile,
    create_up_tile,
    direct_child_folders,
    folder_count_for,
    grid_item_kind,
    grid_item_value,
    mark_item_tile,
)
from .icons import IconFactory
from .theme_manager import get_theme_manager
from .widgets.responsive_flow_layout import ResponsiveFlowLayout


_ROLE_ITEM_TYPE = Qt.ItemDataRole.UserRole + 1  # "path" | "folder"
_ROLE_ITEM_ID = Qt.ItemDataRole.UserRole + 2    # autotile.id | folder_name
_PATH_ITEMS_MIME = "application/x-tmm-path-items"


class PathsTreeWidget(DropHighlightTreeWidget):
    """Tree/list drag source and folder drop target for PathsPanel."""

    def __init__(self, panel: "PathsPanel", parent: Optional[QWidget] = None):
        super().__init__(parent, show_root_badge=True)
        self.panel = panel
        self._pressed_item: Optional[QTreeWidgetItem] = None
        self._drag_payload: Dict[str, List[str]] = {"paths": [], "folders": []}
        self.setHeaderHidden(True)
        self.setIndentation(16)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed_item = self.itemAt(event.position().toPoint())
        super().mousePressEvent(event)

    def _item_payload(self, item: Optional[QTreeWidgetItem]) -> Optional[Tuple[str, str]]:
        if item is None:
            return None
        kind = item.data(0, _ROLE_ITEM_TYPE)
        value = item.data(0, _ROLE_ITEM_ID)
        if kind == "path" and isinstance(value, str) and value:
            return ("path", value)
        if kind == "folder" and isinstance(value, str) and value:
            return ("folder", normalize_folder_path(value))
        return None

    def _target_from_item(self, item: Optional[QTreeWidgetItem]) -> Optional[str]:
        if item is None:
            return ""
        kind = item.data(0, _ROLE_ITEM_TYPE)
        value = item.data(0, _ROLE_ITEM_ID)
        if kind == "folder":
            return normalize_folder_path(value)
        if kind == "path":
            parent = item.parent()
            if parent is not None and parent.data(0, _ROLE_ITEM_TYPE) == "folder":
                return normalize_folder_path(parent.data(0, _ROLE_ITEM_ID))
            return ""
        return None

    def _decode_drop(self, event) -> Optional[Dict[str, List[str]]]:
        mime = event.mimeData()
        if not mime.hasFormat(_PATH_ITEMS_MIME):
            return None
        try:
            raw = bytes(mime.data(_PATH_ITEMS_MIME)).decode("utf-8")
            data = json.loads(raw)
            paths = [str(x) for x in data.get("paths", []) if x]
            folders = [normalize_folder_path(x) for x in data.get("folders", []) if normalize_folder_path(x)]
            if not paths and not folders:
                return None
            return {"paths": paths, "folders": folders}
        except Exception:
            return None

    def _apply_target_highlight(self, target: str) -> None:
        if target == "":
            self.set_drop_target_root()
            return
        folder_item = self.panel._find_folder_item(target)
        if folder_item is not None:
            self.set_drop_target_item(folder_item)
        else:
            self.set_drop_target_root()

    def _find_item_by_key(self, kind: str, value: str) -> Optional[QTreeWidgetItem]:
        stack = [self.topLevelItem(i) for i in range(self.topLevelItemCount())]
        while stack:
            item = stack.pop()
            if item is None:
                continue
            if item.data(0, _ROLE_ITEM_TYPE) == kind and item.data(0, _ROLE_ITEM_ID) == value:
                return item
            for idx in range(item.childCount()):
                stack.append(item.child(idx))
        return None

    def _between_context(self, event):
        payload = self._decode_drop(event)
        if payload is None:
            return None
        paths = payload.get("paths", [])
        folders = payload.get("folders", [])
        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        target_item = self.itemAt(pos)
        if target_item is None:
            return None
        itype = target_item.data(0, _ROLE_ITEM_TYPE)
        iid = target_item.data(0, _ROLE_ITEM_ID)
        if itype == "folder":
            if not folders or paths:
                return None
            target_path = normalize_folder_path(iid)
            if not target_path or target_path in folders:
                return None
            parent = folder_parent(target_path)
            if any(folder_parent(folder) != parent for folder in folders):
                return None
            edge_only = True
            source_value = folders[0]
            target_key = ("folder", target_path)
        elif itype == "path":
            if not paths or folders:
                return None
            target_at = self.panel._get_autotile(iid)
            if target_at is None or iid in paths:
                return None
            target_folder = normalize_folder_path(getattr(target_at, "folder", ""))
            for at_id in paths:
                at = self.panel._get_autotile(at_id)
                if at is None or normalize_folder_path(getattr(at, "folder", "")) != target_folder:
                    return None
            edge_only = False
            source_value = paths[0]
            target_key = ("path", iid)
        else:
            return None
        rect = self.visualItemRect(target_item)
        center_after = True
        source_item = self._find_item_by_key(itype, source_value)
        if source_item is not None and source_item is not target_item:
            source_rect = self.visualItemRect(source_item)
            center_after = (source_rect.top(), source_rect.left()) < (rect.top(), rect.left())
        in_zone, after = resolve_between_drop(
            rect,
            pos,
            vertical=True,
            edge_only=edge_only,
            edge_ratio=0.28,
            center_after=center_after,
        )
        if not in_zone:
            return None
        return target_item, target_key, payload, after

    def dragEnterEvent(self, event) -> None:
        between = self._between_context(event)
        if between is not None:
            target_item, _key, _payload, after = between
            self.set_drop_between_target(target_item, after)
            event.acceptProposedAction()
            return
        payload = self._decode_drop(event)
        if payload is None:
            self.clear_drop_target()
            if event.mimeData().hasFormat(_PATH_ITEMS_MIME):
                event.ignore()
            else:
                super().dragEnterEvent(event)
            return
        target = self._target_from_item(self.itemAt(event.position().toPoint()))
        if target is not None and self.panel._validate_path_drop(payload, target):
            self._apply_target_highlight(target)
            event.acceptProposedAction()
        else:
            self.clear_drop_target()
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        between = self._between_context(event)
        if between is not None:
            target_item, _key, _payload, after = between
            self.set_drop_between_target(target_item, after)
            event.acceptProposedAction()
            return
        payload = self._decode_drop(event)
        if payload is None:
            self.clear_drop_target()
            if event.mimeData().hasFormat(_PATH_ITEMS_MIME):
                event.ignore()
            else:
                super().dragMoveEvent(event)
            return
        target = self._target_from_item(self.itemAt(event.position().toPoint()))
        if target is not None and self.panel._validate_path_drop(payload, target):
            self._apply_target_highlight(target)
            event.acceptProposedAction()
        else:
            self.clear_drop_target()
            event.ignore()

    def dropEvent(self, event) -> None:
        between = self._between_context(event)
        if between is not None:
            self.clear_drop_target()
            _target_item, target_key, payload, after = between
            kind, value = target_key
            if kind == "folder":
                ok = self.panel._reorder_folders_to_target(payload.get("folders", []), value, after)
            else:
                ok = self.panel._reorder_paths_to_target(payload.get("paths", []), value, after)
            if ok:
                event.setDropAction(Qt.DropAction.MoveAction)
                event.accept()
            else:
                event.ignore()
            return
        payload = self._decode_drop(event)
        target = self._target_from_item(self.itemAt(event.position().toPoint()))
        self.clear_drop_target()
        if payload is None or target is None or not self.panel._validate_path_drop(payload, target):
            event.ignore()
            return
        if self.panel._move_path_items_to_folder(payload, target):
            event.setDropAction(Qt.DropAction.MoveAction)
            event.accept()
        else:
            event.ignore()

    def startDrag(self, supported_actions: Qt.DropAction) -> None:
        items = list(self.selectedItems())
        pressed = self._pressed_item
        pressed_payload = self._item_payload(pressed)
        if pressed_payload is not None:
            if pressed not in items:
                items = [pressed] if not pressed.isSelected() else [pressed, *items]
        payload: Dict[str, List[str]] = {"paths": [], "folders": []}
        primary: Optional[QTreeWidgetItem] = None
        for item in items:
            entry = self._item_payload(item)
            if entry is None:
                continue
            kind, value = entry
            if kind == "path":
                if value not in payload["paths"] and self.panel._get_autotile(value) is not None:
                    payload["paths"].append(value)
                    if primary is None:
                        primary = item
                    if item is pressed:
                        primary = item
            else:
                if value not in payload["folders"] and value in set(self.panel._all_folder_paths()):
                    payload["folders"].append(value)
                    if primary is None:
                        primary = item
                    if item is pressed:
                        primary = item
        # Collapse nested selected folders so only the top-most moved folder is sent.
        if len(payload["folders"]) > 1:
            folders = payload["folders"]
            payload["folders"] = [
                f for f in folders
                if not any(other != f and f.startswith(other + "/") for other in folders)
            ]
        if not payload["paths"] and not payload["folders"]:
            return
        entry = self._item_payload(primary)
        title = ""
        icon = primary.icon(0) if primary is not None else None
        if entry is not None:
            kind, value = entry
            if kind == "path":
                at = self.panel._get_autotile(value)
                title = at.name if at is not None else (primary.text(0) if primary is not None else value)
            else:
                title = folder_name(value)
        if icon is None or icon.isNull():
            fallback = "folder" if entry is not None and entry[0] == "folder" else "path"
            icon = IconFactory.get_icon(fallback, 32)
        count = len(payload["paths"]) + len(payload["folders"])
        pixmap = build_drag_pixmap(icon, title, count=count)
        raw = json.dumps(payload).encode("utf-8")
        self._drag_payload = {"paths": list(payload["paths"]), "folders": list(payload["folders"])}
        drag = create_item_drag(self, _PATH_ITEMS_MIME, raw, pixmap, drag_class=QDrag)
        try:
            drag.exec(Qt.DropAction.MoveAction)
        finally:
            self._drag_payload = {"paths": [], "folders": []}
            self._pressed_item = None
            self.clear_drop_target()


class BatchPathsImportDialog(QDialog):
    """
    One-click batch importer for multi-material PNG tileset sheets (such as
    47-blob 12x4 / 24x8 sheets or grouped PNG regions). Previews each detected
    material and lets the user import all or selected paths into PathsPanel.
    """

    def __init__(
        self,
        sheet,
        tw: int,
        th: int,
        blocks: List[Tuple[int, int, int, int, int]],
        default_folder: str,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(tr("paths_panel.batch_import.title"))
        configure_resizable_dialog(self)
        self.resize(620, 480)
        self._blocks = blocks

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(8)

        lbl_info = QLabel(
            tr("paths_panel.batch_import.subtitle", count=len(blocks)), self
        )
        lbl_info.setWordWrap(True)
        root.addWidget(lbl_info)

        folder_row = QHBoxLayout()
        folder_row.addWidget(QLabel(tr("paths_panel.batch_import.folder_label"), self))
        self.edit_folder = QLineEdit(default_folder, self)
        folder_row.addWidget(self.edit_folder, 1)

        btn_all = QPushButton(tr("paths_panel.batch_import.select_all"), self)
        btn_all.clicked.connect(lambda: self._set_all_checked(True))
        folder_row.addWidget(btn_all)

        btn_none = QPushButton(tr("paths_panel.batch_import.select_none"), self)
        btn_none.clicked.connect(lambda: self._set_all_checked(False))
        folder_row.addWidget(btn_none)
        root.addLayout(folder_row)

        self.list_blocks = QListWidget(self)
        self.list_blocks.setViewMode(QListView.ViewMode.IconMode)
        self.list_blocks.setResizeMode(QListView.ResizeMode.Adjust)
        self.list_blocks.setMovement(QListView.Movement.Static)
        self.list_blocks.setWrapping(True)
        self.list_blocks.setIconSize(QSize(56, 56))
        self.list_blocks.setGridSize(QSize(96, 92))
        self.list_blocks.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        for idx, (bc, br, bw, bh, bscale) in enumerate(blocks, 1):
            cell_w = tw * bscale
            cell_h = th * bscale
            # Preview sample: use the center tile (9, 2) or TL corner (1, 0) if 47-blob
            px = (bc + 1 * bscale) * tw if bw >= 12 * bscale else bc * tw
            py = (br + 0 * bscale) * th
            pw = min(cell_w * 2, sheet.width() - px)
            ph = min(cell_h * 2, sheet.height() - py)
            crop = sheet.copy(px, py, max(tw, pw), max(th, ph))
            pm = QPixmap.fromImage(crop).scaled(
                56, 56, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation
            )
            item = QListWidgetItem(QIcon(pm), f"#{idx} ({cell_w}×{cell_h})")
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            item.setData(Qt.ItemDataRole.UserRole, idx - 1)
            self.list_blocks.addItem(item)

        root.addWidget(self.list_blocks, 1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        btn_ok = QPushButton(tr("paths_panel.batch_import.btn_import"), self)
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self.accept)
        btns.addWidget(btn_ok)
        btn_cancel = QPushButton(tr("button.cancel"), self)
        btn_cancel.clicked.connect(self.reject)
        btns.addWidget(btn_cancel)
        root.addLayout(btns)

    def _set_all_checked(self, checked: bool) -> None:
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        for i in range(self.list_blocks.count()):
            self.list_blocks.item(i).setCheckState(state)

    def selected_blocks(self) -> List[Tuple[int, int, int, int, int]]:
        out: List[Tuple[int, int, int, int, int]] = []
        for i in range(self.list_blocks.count()):
            it = self.list_blocks.item(i)
            if it and it.checkState() == Qt.CheckState.Checked:
                idx = int(it.data(Qt.ItemDataRole.UserRole))
                out.append(self._blocks[idx])
        return out

    def target_folder(self) -> str:
        return self.edit_folder.text().strip().strip("/")


class PathsPanel(QWidget):
    """
    Full-featured dockable Paths Library panel styled to match Tileset Library
    and Stamps Library.
    """

    path_activated = pyqtSignal(object)          # RPGAutotile
    create_path_requested = pyqtSignal()
    edit_path_requested = pyqtSignal(str)        # autotile_id
    show_source_tileset_requested = pyqtSignal(str)  # source_asset_id
    paths_modified = pyqtSignal()

    def __init__(
        self,
        autotile_engine: Any,
        asset_manager: Any,
        *,
        get_current_tileset_id: Optional[Callable[[], Optional[str]]] = None,
        settings: Optional[QSettings] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setObjectName("PathsPanel")
        self.engine = autotile_engine
        self.asset_manager = asset_manager
        self._get_current_tileset_id = get_current_tileset_id

        self._settings = settings or QSettings("TileSetMapMaker", "TileSetMapMaker")
        self._view_mode: str = str(self._settings.value("paths_panel/view_mode", "list") or "list")
        if self._view_mode not in ("list", "grid"):
            self._view_mode = "list"
        self._thumb_size: int = max(32, min(96, int(self._settings.value("paths_panel/thumb_size", 48))))
        self._initial_sort_mode: str = str(self._settings.value("paths_panel/sort_mode", "name") or "name")
        if self._initial_sort_mode not in (
            "name", "custom", "created", "last_used", "tile_size", "source", "strategy"
        ):
            self._initial_sort_mode = "name"
        self._folder_order: Dict[str, List[str]] = self._load_folder_order()
        self._active_path_id: Optional[str] = None
        self._custom_folders: List[str] = []
        for raw_folder in self._settings.value("paths_panel/folders", []) or []:
            clean_folder = normalize_folder_path(str(raw_folder))
            if clean_folder and clean_folder not in self._custom_folders:
                self._custom_folders.append(clean_folder)
        saved_exp = self._settings.value("paths_panel/expanded_folders", []) or []
        self._expanded_folders: Set[str] = {
            normalize_folder_path(str(x)) for x in saved_exp if normalize_folder_path(str(x))
        }
        self._grid_folder: str = ""

        self._init_ui()
        get_localization().languageChanged.connect(self._apply_language)
        get_theme_manager().theme_changed.connect(self._on_theme_changed)
        if self.asset_manager is not None and hasattr(self.asset_manager, "autotiles_changed"):
            self.asset_manager.autotiles_changed.connect(self.refresh)
        self.refresh()

    # ------------------------------------------------------------------
    # UI CONSTRUCTION
    # ------------------------------------------------------------------
    def _make_icon_btn(
        self,
        icon_name: str,
        tooltip: str,
        slot: Callable,
        *,
        checkable: bool = False,
    ) -> QToolButton:
        btn = QToolButton(self)
        btn.setIcon(IconFactory.get_icon(icon_name, 15))
        btn.setIconSize(QSize(15, 15))
        btn.setFixedSize(26, 26)
        btn.setToolTip(tooltip)
        btn.setCheckable(checkable)
        btn.setAutoRaise(False)
        btn.clicked.connect(slot)
        return btn

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(5)

        # Row 1: Count + management toolbar
        header = ResponsiveFlowLayout()
        header.setSpacing(3)
        self.lbl_title = QLabel(tr("paths_panel.title", count=0), self)
        self.lbl_title.setStyleSheet("font-weight: 600;")
        self.lbl_title.setMinimumWidth(0)
        self.lbl_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        header.addWidget(self.lbl_title)

        self.btn_add = self._make_icon_btn("plus", tr("paths_panel.action.add"), self._on_add_clicked)
        self.btn_batch_import = self._make_icon_btn("import", tr("paths_panel.action.batch_import"), self._on_batch_import_clicked)
        self.btn_edit = self._make_icon_btn("pencil", tr("paths_panel.action.edit"), self._on_edit_selected)
        self.btn_duplicate = self._make_icon_btn("copy", tr("paths_panel.action.duplicate"), self._on_duplicate_selected)
        self.btn_new_folder = self._make_icon_btn("folder", tr("paths_panel.action.new_folder"), self._create_folder)
        self.btn_delete = self._make_icon_btn("trash", tr("paths_panel.action.delete"), self._on_delete_selected)
        self.btn_display = self._make_icon_btn("adjustments", tr("paths_panel.action.display_settings"), self._open_display_menu)

        for b in (
            self.btn_add,
            self.btn_batch_import,
            self.btn_edit,
            self.btn_duplicate,
            self.btn_new_folder,
            self.btn_delete,
            self.btn_display,
        ):
            header.addWidget(b)
        root.addLayout(header)

        # Row 2: Search box
        self.edit_search = QLineEdit(self)
        self.edit_search.setClearButtonEnabled(True)
        self.edit_search.setPlaceholderText(tr("paths_panel.search_placeholder"))
        self.edit_search.setMinimumWidth(0)
        self.edit_search.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.edit_search.textChanged.connect(self.refresh)
        root.addWidget(self.edit_search)

        # Row 3: View toggle + Filter + Sort
        controls = ResponsiveFlowLayout()
        controls.setSpacing(3)

        self.btn_view_list = self._make_icon_btn(
            "list", tr("paths_panel.view.list"), lambda: self.set_view_mode("list"), checkable=True
        )
        self.btn_view_grid = self._make_icon_btn(
            "grid", tr("paths_panel.view.grid"), lambda: self.set_view_mode("grid"), checkable=True
        )
        controls.addWidget(self.btn_view_list)
        controls.addWidget(self.btn_view_grid)

        self.cmb_filter = QComboBox(self)
        self.cmb_filter.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_filter.setMinimumWidth(0)
        self.cmb_filter.setMinimumContentsLength(4)
        self.cmb_filter.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.cmb_filter.currentIndexChanged.connect(self.refresh)
        controls.addWidget(self.cmb_filter)

        self.cmb_sort = QComboBox(self)
        self.cmb_sort.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_sort.setMinimumWidth(0)
        self.cmb_sort.setMinimumContentsLength(4)
        self.cmb_sort.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.cmb_sort.currentIndexChanged.connect(self._on_sort_changed)
        controls.addWidget(self.cmb_sort)
        root.addLayout(controls)

        self._populate_filter_combo()
        self._populate_sort_combo()

        # Stacked content: List (Tree with folders) & Grid (responsive IconMode)
        self.stack = QStackedWidget(self)

        # 0: List / Folder Tree View
        self.tree = PathsTreeWidget(self, self.stack)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._on_tree_context_menu)
        self.tree.itemClicked.connect(self._on_tree_item_clicked)
        self.tree.itemDoubleClicked.connect(self._on_tree_item_double_clicked)
        self.tree.itemExpanded.connect(self._on_folder_expanded)
        self.tree.itemCollapsed.connect(self._on_folder_collapsed)
        self.stack.addWidget(self.tree)

        # 1: Grid View (folder tiles + responsive IconMode)
        self.grid_page = QWidget(self.stack)
        grid_layout = QVBoxLayout(self.grid_page)
        grid_layout.setContentsMargins(0, 0, 0, 0)
        grid_layout.setSpacing(2)
        self.grid_breadcrumb = GridBreadcrumb(self.grid_page)
        self.grid_breadcrumb.set_root(tr("grid.root_paths"), "")
        self.grid_breadcrumb.pathRequested.connect(self._on_grid_breadcrumb_requested)
        grid_layout.addWidget(self.grid_breadcrumb)
        self.grid_list = FolderGridList(self.grid_page)
        self.grid_list.configure_drop(
            default_target=lambda: self._grid_folder,
            can_drop=self._grid_can_drop_paths,
            perform_drop=self._grid_perform_paths_drop,
            drag_provider=self._grid_paths_drag_payload,
            drag_cleanup=self._grid_paths_drag_cleanup,
            can_drop_between=self._grid_can_reorder_paths,
            perform_drop_between=self._grid_perform_reorder_paths,
            between_center_after=self._grid_between_center_after_paths,
        )
        self.grid_list.customContextMenuRequested.connect(self._on_grid_context_menu)
        self.grid_list.itemClicked.connect(self._on_grid_item_clicked)
        self.grid_list.itemDoubleClicked.connect(self._on_grid_item_double_clicked)
        grid_layout.addWidget(self.grid_list, 1)
        self.stack.addWidget(self.grid_page)

        root.addWidget(self.stack, 1)

        # Empty-state hint
        self.lbl_empty = QLabel(tr("paths_panel.empty"), self)
        self.lbl_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_empty.setWordWrap(True)
        self.lbl_empty.setStyleSheet("color: #71717a; font-size: 11px; padding: 12px;")
        self.lbl_empty.hide()
        root.addWidget(self.lbl_empty)

        self._apply_view_mode_ui()

    def _populate_filter_combo(self) -> None:
        cur = self.cmb_filter.currentData() or "all"
        self.cmb_filter.blockSignals(True)
        self.cmb_filter.clear()
        self.cmb_filter.addItem(tr("paths_panel.filter.all"), "all")
        self.cmb_filter.addItem(tr("paths_panel.filter.current_tileset"), "current_tileset")
        self.cmb_filter.addItem(tr("paths_panel.filter.favorites"), "favorites")
        # Dynamic tile sizes present in saved paths
        sizes = sorted({f"{a.tile_size}x{a.tile_height}" for a in self._all_active_autotiles()})
        for sz in sizes:
            self.cmb_filter.addItem(tr("paths_panel.filter.size", size=sz.replace("x", "×")), f"size:{sz}")
        idx = self.cmb_filter.findData(cur)
        self.cmb_filter.setCurrentIndex(idx if idx >= 0 else 0)
        self.cmb_filter.blockSignals(False)

    def _populate_sort_combo(self) -> None:
        cur = self.cmb_sort.currentData() if self.cmb_sort.count() else None
        if cur is None:
            cur = self._initial_sort_mode
        self.cmb_sort.blockSignals(True)
        self.cmb_sort.clear()
        self.cmb_sort.addItem(tr("paths_panel.sort.name"), "name")
        self.cmb_sort.addItem(tr("paths_panel.sort.custom"), "custom")
        self.cmb_sort.addItem(tr("paths_panel.sort.created"), "created")
        self.cmb_sort.addItem(tr("paths_panel.sort.last_used"), "last_used")
        self.cmb_sort.addItem(tr("paths_panel.sort.tile_size"), "tile_size")
        self.cmb_sort.addItem(tr("paths_panel.sort.source"), "source")
        self.cmb_sort.addItem(tr("paths_panel.sort.material"), "strategy")
        idx = self.cmb_sort.findData(cur)
        self.cmb_sort.setCurrentIndex(idx if idx >= 0 else 0)
        self.cmb_sort.blockSignals(False)

    def _on_sort_changed(self, _index: int) -> None:
        mode = str(self.cmb_sort.currentData() or "name")
        self._initial_sort_mode = mode
        self._settings.setValue("paths_panel/sort_mode", mode)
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
        self._initial_sort_mode = "custom"
        self._settings.setValue("paths_panel/sort_mode", "custom")

    def _load_folder_order(self) -> Dict[str, List[str]]:
        raw = self._settings.value("paths_panel/folder_order", "")
        parsed: Any = raw
        if isinstance(raw, str):
            if not raw.strip():
                return {}
            try:
                parsed = json.loads(raw)
            except Exception:
                return {}
        if not isinstance(parsed, dict):
            return {}
        result: Dict[str, List[str]] = {}
        for parent, children in parsed.items():
            if not isinstance(children, list):
                continue
            clean_parent = normalize_folder_path(str(parent)) if str(parent) else ""
            items: List[str] = []
            for child in children:
                clean_child = normalize_folder_path(str(child))
                if clean_child and clean_child not in items:
                    items.append(clean_child)
            if items:
                result[clean_parent] = items
        return result

    def _save_folder_order(self) -> None:
        self._settings.setValue(
            "paths_panel/folder_order",
            json.dumps(self._folder_order, ensure_ascii=False, sort_keys=True),
        )

    def _apply_language(self, *_args: Any) -> None:
        self.btn_add.setToolTip(tr("paths_panel.action.add"))
        self.btn_batch_import.setToolTip(tr("paths_panel.action.batch_import"))
        self.btn_edit.setToolTip(tr("paths_panel.action.edit"))
        self.btn_duplicate.setToolTip(tr("paths_panel.action.duplicate"))
        self.btn_new_folder.setToolTip(tr("paths_panel.action.new_folder"))
        self.btn_delete.setToolTip(tr("paths_panel.action.delete"))
        self.btn_display.setToolTip(tr("paths_panel.action.display_settings"))
        self.edit_search.setPlaceholderText(tr("paths_panel.search_placeholder"))
        self.btn_view_list.setToolTip(tr("paths_panel.view.list"))
        self.btn_view_grid.setToolTip(tr("paths_panel.view.grid"))
        self.grid_breadcrumb.set_root(tr("grid.root_paths"), "")
        self.lbl_empty.setText(tr("paths_panel.empty"))
        self._populate_filter_combo()
        self._populate_sort_combo()
        self.refresh()

    def _on_theme_changed(self, *_args: Any) -> None:
        for btn, name in (
            (self.btn_add, "plus"),
            (self.btn_batch_import, "import"),
            (self.btn_edit, "pencil"),
            (self.btn_duplicate, "copy"),
            (self.btn_new_folder, "folder"),
            (self.btn_delete, "trash"),
            (self.btn_display, "adjustments"),
            (self.btn_view_list, "list"),
            (self.btn_view_grid, "grid"),
        ):
            btn.setIcon(IconFactory.get_icon(name, 15))
        self.refresh()

    # ------------------------------------------------------------------
    # DATA COLLECTION, FILTERING & SORTING
    # ------------------------------------------------------------------
    def _all_active_autotiles(self) -> List[RPGAutotile]:
        merged: Dict[str, RPGAutotile] = {}
        if self.asset_manager is not None and hasattr(self.asset_manager, "rpg_autotiles"):
            for k, v in self.asset_manager.rpg_autotiles.items():
                if not getattr(v, "archived", False):
                    merged[k] = v
        if self.engine is not None and hasattr(self.engine, "rpg_autotiles"):
            for k, v in self.engine.rpg_autotiles.items():
                if not getattr(v, "archived", False):
                    merged[k] = v
        return list(merged.values())

    def _get_autotile(self, at_id: Optional[str]) -> Optional[RPGAutotile]:
        if not at_id:
            return None
        if self.engine is not None and hasattr(self.engine, "rpg_autotiles"):
            at = self.engine.rpg_autotiles.get(at_id)
            if at is not None and not getattr(at, "archived", False):
                return at
        if self.asset_manager is not None and hasattr(self.asset_manager, "rpg_autotiles"):
            at = self.asset_manager.rpg_autotiles.get(at_id)
            if at is not None and not getattr(at, "archived", False):
                return at
        return None

    def _source_name(self, at: RPGAutotile) -> str:
        if at.source_asset_id and self.asset_manager is not None:
            asset = self.asset_manager.get_asset(at.source_asset_id)
            if asset is not None:
                return asset.name
        return ""

    def _sort_autotiles_for_mode(self, out: List[RPGAutotile], sort_by: str) -> List[RPGAutotile]:
        if sort_by == "created":
            out.sort(key=lambda a: (-a.created_at, a.name.lower()))
        elif sort_by == "last_used":
            out.sort(key=lambda a: (-a.last_used_at, a.name.lower()))
        elif sort_by == "tile_size":
            out.sort(key=lambda a: (a.tile_size, a.tile_height, a.name.lower()))
        elif sort_by == "source":
            out.sort(key=lambda a: (self._source_name(a).lower(), a.name.lower()))
        elif sort_by == "strategy":
            out.sort(key=lambda a: (a.generation_mode, a.name.lower()))
        elif sort_by == "custom":
            out.sort(key=lambda a: (manual_order_key(a.sort_order, a.name), a.id))
        else:
            out.sort(key=lambda a: a.name.lower())
        return out

    def _filtered_sorted_autotiles(self) -> List[RPGAutotile]:
        items = self._all_active_autotiles()
        query = self.edit_search.text().strip().lower()
        flt = str(self.cmb_filter.currentData() or "all")
        cur_ts_id = self._get_current_tileset_id() if callable(self._get_current_tileset_id) else None

        out: List[RPGAutotile] = []
        for at in items:
            if query:
                hay = f"{at.name} {at.generation_mode} {at.folder} {self._source_name(at)}".lower()
                if query not in hay:
                    continue
            if flt == "current_tileset":
                if cur_ts_id and at.source_asset_id != cur_ts_id:
                    continue
            elif flt == "favorites":
                if not at.is_favorite:
                    continue
            elif flt.startswith("size:"):
                sz = flt[5:]
                if f"{at.tile_size}x{at.tile_height}" != sz:
                    continue
            out.append(at)

        sort_by = str(self.cmb_sort.currentData() or "name")
        return self._sort_autotiles_for_mode(out, sort_by)

    # ------------------------------------------------------------------
    # VIEW MODE & REFRESH
    # ------------------------------------------------------------------
    def set_view_mode(self, mode: str) -> None:
        if mode not in ("list", "grid"):
            return
        previous = self._view_mode
        if mode == "grid" and previous != "grid":
            # Keep the folder context from the tree when entering grid mode.
            cur = self.tree.currentItem()
            if cur is not None:
                kind = cur.data(0, _ROLE_ITEM_TYPE)
                if kind == "folder":
                    candidate = normalize_folder_path(cur.data(0, _ROLE_ITEM_ID))
                elif kind == "path":
                    at = self._get_autotile(cur.data(0, _ROLE_ITEM_ID))
                    candidate = normalize_folder_path(getattr(at, "folder", "") if at else "")
                else:
                    candidate = ""
                if candidate == "" or candidate in set(self._all_folder_paths()):
                    self._grid_folder = candidate
        elif mode == "list" and previous == "grid":
            folders_to_expand = set()
            if self._grid_folder:
                folders_to_expand.update(folder_ancestors(self._grid_folder))
            if self._active_path_id:
                active = self._get_autotile(self._active_path_id)
                active_folder = normalize_folder_path(getattr(active, "folder", "") if active else "")
                if active_folder:
                    folders_to_expand.update(folder_ancestors(active_folder))
            if folders_to_expand:
                self._expanded_folders.update(folders_to_expand)
                self._settings.setValue(
                    "paths_panel/expanded_folders", sorted(self._expanded_folders)
                )
        self._view_mode = mode
        self._settings.setValue("paths_panel/view_mode", mode)
        self._apply_view_mode_ui()
        self.refresh()

    def set_thumb_size(self, size: int) -> None:
        self._thumb_size = max(32, min(96, int(size)))
        self._settings.setValue("paths_panel/thumb_size", self._thumb_size)
        self.refresh()

    def _apply_view_mode_ui(self) -> None:
        is_list = self._view_mode == "list"
        self.btn_view_list.setChecked(is_list)
        self.btn_view_grid.setChecked(not is_list)
        self.stack.setCurrentIndex(0 if is_list else 1)

    def set_active_path(self, at_id: Optional[str]) -> None:
        self._active_path_id = at_id
        self._highlight_active_items()

    def _accent_color(self) -> QColor:
        return accent_color()

    def _all_autotile_objects(self) -> List[RPGAutotile]:
        merged: Dict[str, RPGAutotile] = {}
        if self.asset_manager is not None and hasattr(self.asset_manager, "rpg_autotiles"):
            for key, value in self.asset_manager.rpg_autotiles.items():
                merged[key] = value
        if self.engine is not None and hasattr(self.engine, "rpg_autotiles"):
            for key, value in self.engine.rpg_autotiles.items():
                merged[key] = value
        return list(merged.values())

    def _all_folder_paths(self) -> List[str]:
        sources = list(self._custom_folders)
        for at in self._all_autotile_objects():
            if not getattr(at, "archived", False) and getattr(at, "folder", ""):
                sources.append(at.folder)
        return collect_folder_paths(sources)

    def _ordered_child_folder_paths(
        self,
        parent_path: str,
        all_paths: Optional[List[str]] = None,
    ) -> List[str]:
        clean_parent = normalize_folder_path(parent_path)
        paths = all_paths if all_paths is not None else self._all_folder_paths()
        defaults = direct_child_folders(clean_parent, paths)
        if str(self.cmb_sort.currentData() or "name") != "custom":
            return defaults
        saved = self._folder_order.get(clean_parent, [])
        valid_set = set(defaults)
        ordered = [
            path for path in saved
            if path in valid_set
        ]
        seen: Set[str] = set()
        result: List[str] = []
        for path in ordered:
            if path not in seen:
                seen.add(path)
                result.append(path)
        for path in defaults:
            if path not in seen:
                result.append(path)
        return result

    def _base_path_ids_in_folder(self, folder_path: str) -> List[str]:
        clean = normalize_folder_path(folder_path)
        items = [
            at for at in self._all_active_autotiles()
            if normalize_folder_path(getattr(at, "folder", "")) == clean
        ]
        sort_by = str(self.cmb_sort.currentData() or "name")
        self._sort_autotiles_for_mode(items, sort_by)
        return [at.id for at in items]

    def _reorder_paths_to_target(self, moving_ids: List[str], target_id: str, after: bool) -> bool:
        target = self._get_autotile(target_id)
        if target is None or not moving_ids or target_id in moving_ids:
            return False
        clean = normalize_folder_path(getattr(target, "folder", ""))
        for at_id in moving_ids:
            at = self._get_autotile(at_id)
            if at is None or normalize_folder_path(getattr(at, "folder", "")) != clean:
                return False
        base_ids = self._base_path_ids_in_folder(clean)
        if target_id not in base_ids:
            return False
        new_ids = move_items_before_after(base_ids, moving_ids, target_id, after)
        for index, at_id in enumerate(new_ids, start=1):
            at = self._get_autotile(at_id)
            if at is not None:
                at.sort_order = index
        self._activate_custom_sort_mode()
        self.paths_modified.emit()
        self.refresh()
        return True

    def _reorder_folders_to_target(self, moving_paths: List[str], target_path: str, after: bool) -> bool:
        target = normalize_folder_path(target_path)
        moving = [normalize_folder_path(p) for p in moving_paths if normalize_folder_path(p)]
        all_paths = set(self._all_folder_paths())
        if not target or target not in all_paths or not moving or target in moving:
            return False
        parent = folder_parent(target)
        for path in moving:
            if path not in all_paths or folder_parent(path) != parent:
                return False
        base_paths = self._ordered_child_folder_paths(parent, list(all_paths))
        new_paths = move_items_before_after(base_paths, moving, target, after)
        self._folder_order[parent] = list(new_paths)
        self._save_folder_order()
        self._activate_custom_sort_mode()
        self.refresh()
        return True

    def _remap_folder_order(self, mapping: Dict[str, str]) -> None:
        remapped: Dict[str, List[str]] = {}
        for parent, children in self._folder_order.items():
            new_parent = remap_folder_path(parent, mapping) if parent else ""
            bucket = remapped.setdefault(new_parent, [])
            for child in children:
                new_child = remap_folder_path(child, mapping)
                if new_child and new_child not in bucket:
                    bucket.append(new_child)
        self._folder_order = remapped
        self._save_folder_order()

    def _save_custom_folders(self) -> None:
        normalized: List[str] = []
        for raw in self._custom_folders:
            clean = normalize_folder_path(raw)
            if clean and clean not in normalized:
                normalized.append(clean)
        self._custom_folders = normalized
        self._settings.setValue("paths_panel/folders", sorted(self._custom_folders))

    def _find_folder_item(self, path: str) -> Optional[QTreeWidgetItem]:
        clean = normalize_folder_path(path)
        if not clean:
            return None
        stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while stack:
            item = stack.pop()
            if item is None:
                continue
            if item.data(0, _ROLE_ITEM_TYPE) == "folder" and normalize_folder_path(item.data(0, _ROLE_ITEM_ID)) == clean:
                return item
            for idx in range(item.childCount()):
                stack.append(item.child(idx))
        return None

    def _format_item_subtitle(self, at: RPGAutotile) -> str:
        size_str = f"{at.tile_size}×{at.tile_height}"
        strategy = at.generation_mode
        return f"{size_str} • {strategy}"

    def _format_item_tooltip(self, at: RPGAutotile) -> str:
        src = self._source_name(at) or "-"
        return (
            f"{at.name}\n"
            f"{tr('paths_panel.tooltip_size', w=at.tile_size, h=at.tile_height)}\n"
            f"{tr('paths_panel.tooltip_strategy', mode=at.generation_mode)}\n"
            f"{tr('paths_panel.tooltip_source', name=src)}"
        )

    def refresh(self) -> None:
        """Refreshes the visible list/grid while preserving folder expansion and scroll state."""
        all_items = self._all_active_autotiles()
        self.lbl_title.setText(tr("paths_panel.title", count=len(all_items)))
        self._populate_filter_combo()

        filtered = self._filtered_sorted_autotiles()
        is_empty = len(filtered) == 0 and not self._custom_folders
        self.lbl_empty.setVisible(is_empty)
        self.stack.setVisible(not is_empty)

        if self._view_mode == "list":
            self._rebuild_tree(filtered)
        else:
            self._rebuild_grid(filtered)

    def update_path_item(self, at_id: str) -> None:
        """Fast single-item refresh after editing a preset without full rebuild."""
        at = self._get_autotile(at_id)
        if at is None:
            self.refresh()
            return
        if self._view_mode == "list":
            self._update_tree_item_in_place(at)
        else:
            self._update_grid_item_in_place(at)

    def _update_tree_item_in_place(self, at: RPGAutotile) -> None:
        icon_sz = max(28, min(48, self._thumb_size))
        pm = at.get_composite_preview_pixmap(icon_sz, self.asset_manager)
        prefix = "★ " if at.is_favorite else ""
        label = f"{prefix}{at.name}  [{self._format_item_subtitle(at)}]"
        stack: List[QTreeWidgetItem] = [
            self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())
        ]
        while stack:
            item = stack.pop()
            if item is None:
                continue
            if item.data(0, _ROLE_ITEM_TYPE) == "path" and item.data(0, _ROLE_ITEM_ID) == at.id:
                item.setText(0, label)
                item.setIcon(0, QIcon(pm))
                item.setToolTip(0, self._format_item_tooltip(at))
                return
            for i in range(item.childCount()):
                stack.append(item.child(i))
        self.refresh()

    def _update_grid_item_in_place(self, at: RPGAutotile) -> None:
        pm = at.get_composite_preview_pixmap(self._thumb_size, self.asset_manager)
        prefix = "★ " if at.is_favorite else ""
        for i in range(self.grid_list.count()):
            item = self.grid_list.item(i)
            if (
                item
                and item.data(_ROLE_ITEM_TYPE) == "path"
                and item.data(_ROLE_ITEM_ID) == at.id
            ):
                item.setText(f"{prefix}{at.name}\n{at.tile_size}×{at.tile_height}")
                item.setIcon(QIcon(pm))
                item.setToolTip(self._format_item_tooltip(at))
                return
        self.refresh()

    def _rebuild_tree(self, items: List[RPGAutotile]) -> None:
        vscroll = self.tree.verticalScrollBar().value()
        searching = bool(self.edit_search.text().strip())
        self.tree.blockSignals(True)
        self.tree.clear_drop_target()
        self.tree.clear()

        icon_sz = max(28, min(48, self._thumb_size))
        self.tree.setIconSize(QSize(icon_sz, icon_sz))
        accent = self._accent_color()

        # Collect all folders (explicit + referenced by paths) and their nested parents
        sources = set(self._custom_folders) | {
            normalize_folder_path(a.folder) for a in items if normalize_folder_path(a.folder)
        }
        folder_paths = collect_folder_paths(sources)
        folder_nodes: Dict[str, QTreeWidgetItem] = {}
        folder_icon = IconFactory.get_icon("folder", 16)
        def add_folders(parent_path: str, parent_item: Optional[QTreeWidgetItem]) -> None:
            for fpath in self._ordered_child_folder_paths(parent_path, folder_paths):
                label = folder_name(fpath)
                fitem = (
                    QTreeWidgetItem(parent_item, [label])
                    if parent_item is not None
                    else QTreeWidgetItem(self.tree, [label])
                )
                fitem.setIcon(0, folder_icon)
                fitem.setData(0, _ROLE_ITEM_TYPE, "folder")
                fitem.setData(0, _ROLE_ITEM_ID, fpath)
                fitem.setToolTip(0, fpath)
                fitem.setExpanded(searching or (fpath in self._expanded_folders))
                folder_nodes[fpath] = fitem
                add_folders(fpath, fitem)
        add_folders("", None)

        for at in items:
            folder_path = normalize_folder_path(at.folder)
            parent_node = folder_nodes.get(folder_path)
            prefix = "★ " if at.is_favorite else ""
            label = f"{prefix}{at.name}  [{self._format_item_subtitle(at)}]"
            titem = QTreeWidgetItem(parent_node or self.tree, [label])
            titem.setData(0, _ROLE_ITEM_TYPE, "path")
            titem.setData(0, _ROLE_ITEM_ID, at.id)
            pm = at.get_composite_preview_pixmap(icon_sz, self.asset_manager)
            titem.setIcon(0, QIcon(pm))
            titem.setToolTip(0, self._format_item_tooltip(at))
            if at.id == self._active_path_id:
                titem.setForeground(0, QBrush(accent))
                font = titem.font(0)
                font.setBold(True)
                titem.setFont(0, font)
                titem.setSelected(True)

        self.tree.blockSignals(False)
        self.tree.verticalScrollBar().setValue(vscroll)

    def _grid_is_filtered(self) -> bool:
        if self.edit_search.text().strip():
            return True
        return str(self.cmb_filter.currentData() or "all") != "all"

    def _ensure_grid_folder_valid(self) -> None:
        if self._grid_folder and self._grid_folder not in set(self._all_folder_paths()):
            self._grid_folder = ""

    def _rebuild_grid(self, items: List[RPGAutotile]) -> None:
        self._ensure_grid_folder_valid()
        vscroll = self.grid_list.verticalScrollBar().value()
        selected_ids = {
            item.data(_ROLE_ITEM_ID)
            for item in self.grid_list.selectedItems()
            if item.data(_ROLE_ITEM_TYPE) == "path"
        }
        self.grid_list.blockSignals(True)
        self.grid_list.clear()

        sz = self._thumb_size
        configure_grid_metrics(self.grid_list, sz)
        accent = self._accent_color()
        filtered = self._grid_is_filtered()
        self.grid_breadcrumb.set_path(self._grid_folder)

        if not filtered and self._grid_folder:
            self.grid_list.addItem(create_up_tile(folder_parent(self._grid_folder), sz))

        all_folders = self._all_folder_paths()
        if not filtered:
            item_folders = [normalize_folder_path(getattr(a, "folder", "")) for a in self._all_active_autotiles()]
            for child in self._ordered_child_folder_paths(self._grid_folder, all_folders):
                count = folder_count_for(child, item_folders)
                tile = create_folder_tile(child, count, sz)
                tile.setData(_ROLE_ITEM_TYPE, "folder")
                tile.setData(_ROLE_ITEM_ID, child)
                self.grid_list.addItem(tile)

        if filtered:
            visible_items = list(items)
        else:
            visible_items = [
                at for at in items
                if normalize_folder_path(getattr(at, "folder", "")) == self._grid_folder
            ]

        for at in visible_items:
            prefix = "★ " if at.is_favorite else ""
            litem = QListWidgetItem(f"{prefix}{at.name}\n{at.tile_size}×{at.tile_height}")
            mark_item_tile(litem, at.id)
            litem.setData(_ROLE_ITEM_TYPE, "path")
            litem.setData(_ROLE_ITEM_ID, at.id)
            pm = at.get_composite_preview_pixmap(sz, self.asset_manager)
            litem.setIcon(QIcon(pm))
            litem.setToolTip(self._format_item_tooltip(at))
            if at.id == self._active_path_id or at.id in selected_ids:
                litem.setSelected(True)
            if at.id == self._active_path_id:
                litem.setForeground(QBrush(accent))
                font = litem.font()
                font.setBold(True)
                litem.setFont(font)
                self.grid_list.setCurrentItem(litem)
            self.grid_list.addItem(litem)

        self.grid_list.blockSignals(False)
        self.grid_list.verticalScrollBar().setValue(vscroll)

    def _highlight_active_items(self) -> None:
        self.refresh()

    # ------------------------------------------------------------------
    # SELECTION & ACTIVATION
    # ------------------------------------------------------------------
    def selected_path_id(self) -> Optional[str]:
        if self._view_mode == "list":
            cur = self.tree.currentItem()
            if cur and cur.data(0, _ROLE_ITEM_TYPE) == "path":
                return cur.data(0, _ROLE_ITEM_ID)
        else:
            cur = self.grid_list.currentItem()
            if cur and cur.data(_ROLE_ITEM_TYPE) == "path":
                return cur.data(_ROLE_ITEM_ID)
        return self._active_path_id

    def _activate_path_by_id(self, at_id: str) -> None:
        at = self._get_autotile(at_id)
        if at is None:
            return
        at.last_used_at = time.time()
        self._active_path_id = at.id
        if self.engine is not None:
            self.engine.active_rpg_autotile_id = at.id
        self._highlight_active_items()
        self.path_activated.emit(at)

    def _on_tree_item_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        if item.data(0, _ROLE_ITEM_TYPE) == "path":
            self._activate_path_by_id(item.data(0, _ROLE_ITEM_ID))

    def _on_tree_item_double_clicked(self, item: QTreeWidgetItem, _col: int) -> None:
        if item.data(0, _ROLE_ITEM_TYPE) == "path":
            self.edit_path_requested.emit(item.data(0, _ROLE_ITEM_ID))

    def _on_grid_item_clicked(self, item: QListWidgetItem) -> None:
        if item.data(_ROLE_ITEM_TYPE) == "path":
            self._activate_path_by_id(item.data(_ROLE_ITEM_ID))

    def _on_grid_item_double_clicked(self, item: QListWidgetItem) -> None:
        kind = grid_item_kind(item)
        if kind == "folder":
            self._navigate_grid_folder(grid_item_value(item) or "")
            return
        if kind == "up":
            self._navigate_grid_folder(grid_item_value(item) or "")
            return
        if item.data(_ROLE_ITEM_TYPE) == "path":
            self.edit_path_requested.emit(item.data(_ROLE_ITEM_ID))

    def _clear_path_grid_filters(self) -> None:
        if self.edit_search.text():
            self.edit_search.blockSignals(True)
            self.edit_search.clear()
            self.edit_search.blockSignals(False)
        if str(self.cmb_filter.currentData() or "all") != "all":
            self.cmb_filter.blockSignals(True)
            idx = self.cmb_filter.findData("all")
            if idx >= 0:
                self.cmb_filter.setCurrentIndex(idx)
            self.cmb_filter.blockSignals(False)

    def _navigate_grid_folder(self, path: Optional[str]) -> None:
        target = normalize_folder_path(path)
        if target and target not in set(self._all_folder_paths()):
            return
        self._clear_path_grid_filters()
        self._grid_folder = target
        self.refresh()
        self.grid_list.verticalScrollBar().setValue(0)

    def _on_grid_breadcrumb_requested(self, path: object) -> None:
        self._navigate_grid_folder(None if path is None else str(path))

    # -- Grid folder drag & drop -----------------------------------------
    @staticmethod
    def _decode_path_mime(mime) -> Optional[Dict[str, List[str]]]:
        if mime is None or not mime.hasFormat(_PATH_ITEMS_MIME):
            return None
        try:
            raw = bytes(mime.data(_PATH_ITEMS_MIME)).decode("utf-8")
            data = json.loads(raw)
            paths = [str(x) for x in data.get("paths", []) if x]
            folders = [
                normalize_folder_path(x)
                for x in data.get("folders", [])
                if normalize_folder_path(x)
            ]
            if not paths and not folders:
                return None
            return {"paths": paths, "folders": folders}
        except Exception:
            return None

    def _grid_can_drop_paths(self, mime, target: str) -> bool:
        payload = self._decode_path_mime(mime)
        if payload is None:
            return False
        return self._validate_path_drop(payload, target)

    def _grid_perform_paths_drop(self, mime, target: str) -> bool:
        payload = self._decode_path_mime(mime)
        if payload is None:
            return False
        return self._move_path_items_to_folder(payload, target)

    def _grid_can_reorder_paths(self, mime, item: QListWidgetItem, after: bool) -> bool:
        payload = self._decode_path_mime(mime)
        if payload is None or item is None:
            return False
        paths = payload.get("paths", [])
        folders = payload.get("folders", [])
        kind = grid_item_kind(item)
        value = grid_item_value(item)
        if kind == GRID_KIND_FOLDER:
            if not value or not folders or paths:
                return False
            target = normalize_folder_path(value)
            moving = [normalize_folder_path(f) for f in folders]
            if target in moving:
                return False
            parent = folder_parent(target)
            return all(folder_parent(f) == parent for f in moving)
        if kind == "item":
            if not value or not paths or folders:
                return False
            target_at = self._get_autotile(value)
            if target_at is None or value in paths:
                return False
            folder = normalize_folder_path(getattr(target_at, "folder", ""))
            for at_id in paths:
                at = self._get_autotile(at_id)
                if at is None or normalize_folder_path(getattr(at, "folder", "")) != folder:
                    return False
            return True
        return False

    def _grid_perform_reorder_paths(self, mime, item: QListWidgetItem, after: bool) -> bool:
        if not self._grid_can_reorder_paths(mime, item, after):
            return False
        payload = self._decode_path_mime(mime)
        if payload is None or item is None:
            return False
        kind = grid_item_kind(item)
        value = str(grid_item_value(item) or "")
        if kind == GRID_KIND_FOLDER:
            return self._reorder_folders_to_target(payload.get("folders", []), value, after)
        return self._reorder_paths_to_target(payload.get("paths", []), value, after)

    def _grid_between_center_after_paths(self, mime, item: QListWidgetItem) -> Optional[bool]:
        payload = self._decode_path_mime(mime)
        if payload is None or item is None:
            return None
        source_item = None
        if payload.get("folders") and not payload.get("paths"):
            source_path = normalize_folder_path(payload["folders"][0])
            for index in range(self.grid_list.count()):
                candidate = self.grid_list.item(index)
                if (
                    candidate is not None
                    and grid_item_kind(candidate) == GRID_KIND_FOLDER
                    and normalize_folder_path(grid_item_value(candidate) or "") == source_path
                ):
                    source_item = candidate
                    break
        elif payload.get("paths") and not payload.get("folders"):
            source_id = payload["paths"][0]
            for index in range(self.grid_list.count()):
                candidate = self.grid_list.item(index)
                if (
                    candidate is not None
                    and grid_item_kind(candidate) == "item"
                    and grid_item_value(candidate) == source_id
                ):
                    source_item = candidate
                    break
        if source_item is None or source_item is item:
            return None
        source_rect = self.grid_list.visualItemRect(source_item)
        target_rect = self.grid_list.visualItemRect(item)
        return (source_rect.top(), source_rect.left()) < (target_rect.top(), target_rect.left())

    def _grid_paths_drag_payload(self):
        grid = self.grid_list
        items = list(grid.selectedItems())
        pressed = grid._pressed_item
        if pressed is not None and grid.row(pressed) >= 0 and pressed not in items:
            items = [pressed] if not pressed.isSelected() else [pressed, *items]
        payload: Dict[str, List[str]] = {"paths": [], "folders": []}
        primary: Optional[QListWidgetItem] = None
        for item in items:
            kind = grid_item_kind(item)
            value = grid_item_value(item)
            if kind == GRID_KIND_FOLDER and value:
                if value not in payload["folders"] and value in set(self._all_folder_paths()):
                    payload["folders"].append(value)
                    if primary is None or item is pressed:
                        primary = item
            elif kind == "item" and value:
                if value not in payload["paths"] and self._get_autotile(value) is not None:
                    payload["paths"].append(value)
                    if primary is None or item is pressed:
                        primary = item
        if len(payload["folders"]) > 1:
            folders = payload["folders"]
            payload["folders"] = [
                f for f in folders
                if not any(other != f and f.startswith(other + "/") for other in folders)
            ]
        if not payload["paths"] and not payload["folders"]:
            return None
        if primary is None:
            return None
        title = primary.text().splitlines()[0].lstrip("★ ") if primary.text() else ""
        icon = primary.icon()
        if icon is None or icon.isNull():
            icon = IconFactory.get_icon(
                "folder" if grid_item_kind(primary) == GRID_KIND_FOLDER else "path", 32
            )
        count = len(payload["paths"]) + len(payload["folders"])
        return (icon, title, count, _PATH_ITEMS_MIME, json.dumps(payload).encode("utf-8"))

    def _grid_paths_drag_cleanup(self) -> None:
        self.grid_list.clear_drop_target()

    def _on_folder_expanded(self, item: QTreeWidgetItem) -> None:
        if item.data(0, _ROLE_ITEM_TYPE) == "folder" and not self.edit_search.text().strip():
            self._expanded_folders.add(str(item.data(0, _ROLE_ITEM_ID)))
            self._settings.setValue("paths_panel/expanded_folders", sorted(self._expanded_folders))

    def _on_folder_collapsed(self, item: QTreeWidgetItem) -> None:
        if item.data(0, _ROLE_ITEM_TYPE) == "folder" and not self.edit_search.text().strip():
            self._expanded_folders.discard(str(item.data(0, _ROLE_ITEM_ID)))
            self._settings.setValue("paths_panel/expanded_folders", sorted(self._expanded_folders))

    # ------------------------------------------------------------------
    # MANAGEMENT ACTIONS & CONTEXT MENUS
    # ------------------------------------------------------------------
    def _on_add_clicked(self) -> None:
        self.create_path_requested.emit()

    def _on_batch_import_clicked(self) -> None:
        """One-click batch import of ready-to-use paths from a PNG tileset sheet."""
        cur_id = self._get_current_tileset_id() if callable(self._get_current_tileset_id) else None
        if cur_id and self.asset_manager is not None:
            asset = self.asset_manager.get_asset(cur_id)
            if asset is not None:
                self.import_paths_from_asset(asset, interactive=True)
                return

        file_path, _ = QFileDialog.getOpenFileName(
            self,
            tr("paths_panel.batch_import.file_dialog_title"),
            "",
            tr("palette.image_filter"),
        )
        if not file_path:
            return
        self.import_paths_from_file(file_path, interactive=True)

    def import_paths_from_file(
        self,
        file_path: str,
        *,
        interactive: bool = True,
        folder_override: Optional[str] = None,
    ) -> List[RPGAutotile]:
        """Imports a PNG tileset into AssetManager and batch-creates paths from its detected blocks."""
        if self.asset_manager is None or self.engine is None:
            return []

        asset, _is_dup, err = self.asset_manager.import_single_file(file_path)
        if asset is None:
            if interactive:
                QMessageBox.warning(self, tr("dialog.error"), err or file_path)
            return []
        return self.import_paths_from_asset(asset, interactive=interactive, folder_override=folder_override)

    def import_paths_from_asset(
        self,
        asset: Any,
        *,
        interactive: bool = True,
        folder_override: Optional[str] = None,
    ) -> List[RPGAutotile]:
        """
        Detects all 47-blob or multi-tile material blocks in an imported PNG
        tileset asset and registers ready-to-paint RPGAutotiles in PathsPanel.
        """
        if self.asset_manager is None or self.engine is None or asset is None:
            return []

        pm = self.asset_manager.get_pixmap(asset.id)
        if pm is None or pm.isNull():
            return []
        sheet, tw, th = extract_packed_tileset_image(pm.toImage(), asset.tileset_config)

        # Fast 47-blob 12x4 / 24x8 detection first; fall back to connected-component groups
        blocks = detect_tilesetter_blocks_in_sheet(sheet, tw, th)
        if not blocks:
            groups = detect_material_groups(sheet, tw, th)
            blocks = [(g.col, g.row, g.w_tiles, g.h_tiles, 1) for g in groups if g.tile_count >= 4]
        if not blocks:
            if interactive:
                QMessageBox.information(
                    self,
                    tr("paths_panel.batch_import.title"),
                    tr("paths_panel.batch_import.none_found"),
                )
            return []

        default_folder = folder_override if folder_override is not None else asset.name
        chosen = blocks
        target_folder = default_folder
        if interactive:
            dlg = BatchPathsImportDialog(sheet, tw, th, blocks, default_folder, parent=self)
            if not dlg.exec():
                return []
            chosen = dlg.selected_blocks()
            target_folder = dlg.target_folder()

        if not chosen:
            return []

        target_folder = normalize_folder_path(target_folder)
        if target_folder and target_folder not in self._custom_folders:
            self._custom_folders.append(target_folder)
            self._save_custom_folders()

        created: List[RPGAutotile] = []
        base_name = asset.name
        for idx, (bc, br, bw, bh, bscale) in enumerate(chosen, 1):
            res = analyze_prebuilt_region(
                sheet, asset.id, bc, br, bw, bh, tw, th
            )
            src_img, fmt, _ = synthesize_from_tileset_context(
                sheet, bc, br, tw, mode="prebuilt_tiles", w_tiles=bw, h_tiles=bh, tile_height=th
            )
            at = RPGAutotile(
                name=f"{base_name} #{idx}",
                terrain_type="path",
                autotile_format=fmt,
                tile_size=tw * bscale,
                tile_height=th * bscale,
                source_asset_id=asset.id,
                source_rect=(bc * tw, br * th, bw * tw, bh * th),
                source_col=bc,
                source_row=br,
                source_w_tiles=bw,
                source_h_tiles=bh,
                generation_mode="prebuilt_tiles",
                folder=target_folder,
            )
            at.custom_variants = list(res.variants)
            at.set_source_qimage(src_img)
            self.engine.register_rpg_autotile(at, self.asset_manager)
            if hasattr(self.asset_manager, "register_rpg_autotile"):
                self.asset_manager.register_rpg_autotile(at)
            created.append(at)

        self.paths_modified.emit()
        self.refresh()
        if created:
            self._activate_path_by_id(created[0].id)
        return created

    def _on_edit_selected(self) -> None:
        at_id = self.selected_path_id()
        if at_id:
            self.edit_path_requested.emit(at_id)

    def _on_duplicate_selected(self) -> None:
        self._duplicate_path(self.selected_path_id())

    def _on_delete_selected(self) -> None:
        self._delete_path(self.selected_path_id())

    def _open_display_menu(self) -> None:
        menu = QMenu(self)
        act_list = menu.addAction(tr("paths_panel.view.list"))
        act_list.setCheckable(True)
        act_list.setChecked(self._view_mode == "list")
        act_list.triggered.connect(lambda: self.set_view_mode("list"))

        act_grid = menu.addAction(tr("paths_panel.view.grid"))
        act_grid.setCheckable(True)
        act_grid.setChecked(self._view_mode == "grid")
        act_grid.triggered.connect(lambda: self.set_view_mode("grid"))

        menu.addSeparator()
        size_menu = menu.addMenu(tr("paths_panel.thumb_size"))
        for sz in (32, 48, 64, 80):
            act_sz = size_menu.addAction(f"{sz}×{sz} px")
            act_sz.setCheckable(True)
            act_sz.setChecked(self._thumb_size == sz)
            act_sz.triggered.connect(lambda _ch, s=sz: self.set_thumb_size(s))

        menu.exec(self.btn_display.mapToGlobal(self.btn_display.rect().bottomLeft()))

    def _normalized_drop_payload(self, payload: Dict[str, List[str]]) -> Tuple[List[str], List[str]]:
        paths: List[str] = []
        for raw in payload.get("paths", []) or []:
            at_id = str(raw or "")
            if at_id and at_id not in paths and self._get_autotile(at_id) is not None:
                paths.append(at_id)
        folders: List[str] = []
        for raw in payload.get("folders", []) or []:
            folder = normalize_folder_path(raw)
            if folder and folder not in folders:
                folders.append(folder)
        if len(folders) > 1:
            folders = [
                folder for folder in folders
                if not any(other != folder and folder.startswith(other + "/") for other in folders)
            ]
        return paths, folders

    def _validate_path_drop(self, payload: Dict[str, List[str]], target: str) -> bool:
        target_clean = normalize_folder_path(target)
        existing_folders = set(self._all_folder_paths())
        if target_clean and target_clean not in existing_folders:
            return False
        paths, folders = self._normalized_drop_payload(payload)
        if not paths and not folders:
            return False
        new_paths: Set[str] = set()
        for folder in folders:
            if folder not in existing_folders:
                return False
            if folder_is_same_or_descendant(target_clean, folder):
                return False
            new_path = f"{target_clean}/{folder_name(folder)}" if target_clean else folder_name(folder)
            if new_path != folder and new_path in existing_folders:
                return False
            if new_path in new_paths and new_path != folder:
                return False
            new_paths.add(new_path)
        return True

    def _move_path_items_to_folder(self, payload: Dict[str, List[str]], target: str) -> bool:
        target_clean = normalize_folder_path(target)
        if not self._validate_path_drop(payload, target_clean):
            return False
        paths, folders = self._normalized_drop_payload(payload)
        existing_folders = set(self._all_folder_paths())
        mapping: Dict[str, str] = {}
        for folder in folders:
            new_path = f"{target_clean}/{folder_name(folder)}" if target_clean else folder_name(folder)
            mapping[folder] = new_path
        changed = False
        if mapping:
            self._remap_folder_order(mapping)
            remapped_custom: List[str] = []
            for raw in self._custom_folders:
                new_folder = remap_folder_path(normalize_folder_path(raw), mapping)
                if new_folder and new_folder not in remapped_custom:
                    remapped_custom.append(new_folder)
            for old, new in mapping.items():
                if old != new and new not in remapped_custom and new in existing_folders:
                    remapped_custom.append(new)
            self._custom_folders = remapped_custom
            self._save_custom_folders()
            self._expanded_folders = {
                remap_folder_path(folder, mapping) for folder in self._expanded_folders
            }
            self._settings.setValue(
                "paths_panel/expanded_folders", sorted(self._expanded_folders)
            )
            self._grid_folder = remap_folder_path(self._grid_folder, mapping)
            for at in self._all_autotile_objects():
                current_folder = normalize_folder_path(getattr(at, "folder", ""))
                new_folder = remap_folder_path(current_folder, mapping)
                if new_folder != current_folder:
                    at.folder = new_folder
                    changed = True
            changed = changed or any(old != new for old, new in mapping.items())
        if paths:
            moved: List[RPGAutotile] = []
            for at_id in paths:
                at = self._get_autotile(at_id)
                if at is None:
                    continue
                if normalize_folder_path(at.folder) != target_clean:
                    at.folder = target_clean
                    moved.append(at)
                    changed = True
            if moved:
                existing_paths = [
                    other for other in self._all_active_autotiles()
                    if other not in moved
                    and normalize_folder_path(getattr(other, "folder", "")) == target_clean
                ]
                existing_paths.sort(
                    key=lambda a: (manual_order_key(a.sort_order, a.name), a.id)
                )
                next_order = 1
                for existing in existing_paths:
                    if existing.sort_order != next_order:
                        existing.sort_order = next_order
                    next_order += 1
                for at in moved:
                    at.sort_order = next_order
                    next_order += 1
        if not changed:
            self.refresh()
            return True
        self.paths_modified.emit()
        self.refresh()
        return True

    def _create_folder(self) -> Optional[str]:
        name, ok = QInputDialog.getText(
            self, tr("paths_panel.folder.new_title"), tr("paths_panel.folder.new_prompt")
        )
        name = normalize_folder_path(name) if ok else ""
        if not name:
            return None
        if name not in self._custom_folders:
            self._custom_folders.append(name)
            self._save_custom_folders()
        self.refresh()
        return name

    def _rename_folder(self, old_name: str) -> None:
        old_clean = normalize_folder_path(old_name)
        if not old_clean:
            return
        new_name, ok = QInputDialog.getText(
            self, tr("paths_panel.folder.rename_title"), tr("paths_panel.folder.rename_prompt"),
            text=folder_name(old_clean),
        )
        if not ok or not new_name.strip():
            return
        leaf = normalize_folder_path(new_name).rsplit("/", 1)[-1]
        if not leaf:
            return
        new_path = f"{folder_parent(old_clean)}/{leaf}" if folder_parent(old_clean) else leaf
        if new_path == old_clean:
            return
        existing_folders = set(self._all_folder_paths())
        if new_path in existing_folders:
            QMessageBox.warning(
                self, tr("palette.move_error_title"), tr("drag.folder_move_failed")
            )
            return
        mapping = {old_clean: new_path}
        self._remap_folder_order(mapping)
        updated_custom: List[str] = []
        for raw in self._custom_folders:
            folder = remap_folder_path(normalize_folder_path(raw), mapping)
            if folder and folder not in updated_custom:
                updated_custom.append(folder)
        self._custom_folders = updated_custom
        self._save_custom_folders()
        self._expanded_folders = {
            remap_folder_path(folder, mapping) for folder in self._expanded_folders
        }
        self._grid_folder = remap_folder_path(self._grid_folder, mapping)
        self._settings.setValue(
            "paths_panel/expanded_folders", sorted(self._expanded_folders)
        )
        for at in self._all_autotile_objects():
            current_folder = normalize_folder_path(getattr(at, "folder", ""))
            if folder_is_same_or_descendant(current_folder, old_clean):
                at.folder = remap_folder_path(current_folder, mapping)
        self.paths_modified.emit()
        self.refresh()

    def _rename_path(self, at_id: Optional[str]) -> None:
        at = self._get_autotile(at_id)
        if at is None:
            return
        new_name, ok = QInputDialog.getText(
            self, tr("paths_panel.action.rename"), tr("paths_panel.rename_prompt"), text=at.name
        )
        if ok and new_name.strip():
            at.name = new_name.strip()
            self.paths_modified.emit()
            self.update_path_item(at.id)

    def _duplicate_path(self, at_id: Optional[str]) -> Optional[RPGAutotile]:
        at = self._get_autotile(at_id)
        if at is None or self.engine is None:
            return None
        cloned = at.clone_as_new_definition()
        cloned.name = tr("paths_panel.copy_name", name=at.name)
        cloned.created_at = time.time()
        cloned.last_used_at = 0.0
        self.engine.register_rpg_autotile(cloned, self.asset_manager)
        if self.asset_manager is not None and hasattr(self.asset_manager, "register_rpg_autotile"):
            self.asset_manager.register_rpg_autotile(cloned)
        self.paths_modified.emit()
        self.refresh()
        self._activate_path_by_id(cloned.id)
        return cloned

    def _toggle_favorite(self, at_id: Optional[str]) -> None:
        at = self._get_autotile(at_id)
        if at is None:
            return
        at.is_favorite = not at.is_favorite
        self.paths_modified.emit()
        self.update_path_item(at.id)

    def _move_to_folder(self, at_id: Optional[str], folder: str) -> None:
        at = self._get_autotile(at_id)
        if at is None:
            return
        target = normalize_folder_path(folder)
        if normalize_folder_path(at.folder) == target:
            return
        at.folder = target
        self.paths_modified.emit()
        self.refresh()

    def _delete_path(self, at_id: Optional[str]) -> None:
        at = self._get_autotile(at_id)
        if at is None or self.engine is None:
            return
        # Safe archival: preserves already-painted tiles on maps and never deletes source tileset!
        self.engine.archive_rpg_autotile(at.id)
        if self._active_path_id == at.id:
            self._active_path_id = None
        self.paths_modified.emit()
        self.refresh()

    def _show_path_context_menu(self, at_id: str, global_pos) -> None:
        at = self._get_autotile(at_id)
        if at is None:
            return
        menu = QMenu(self)
        menu.addAction(IconFactory.get_icon("brush", 15), tr("paths_panel.ctx.activate"), lambda: self._activate_path_by_id(at.id))
        menu.addAction(IconFactory.get_icon("pencil", 15), tr("paths_panel.ctx.edit"), lambda: self.edit_path_requested.emit(at.id))
        menu.addAction(tr("paths_panel.ctx.rename"), lambda: self._rename_path(at.id))
        menu.addAction(IconFactory.get_icon("copy", 15), tr("paths_panel.ctx.duplicate"), lambda: self._duplicate_path(at.id))

        fav_key = "paths_panel.ctx.unfavorite" if at.is_favorite else "paths_panel.ctx.favorite"
        menu.addAction(tr(fav_key), lambda: self._toggle_favorite(at.id))

        move_menu = menu.addMenu(IconFactory.get_icon("folder", 15), tr("paths_panel.ctx.move_folder"))
        move_menu.addAction(tr("paths_panel.folder.root"), lambda: self._move_to_folder(at.id, ""))
        all_folders = self._all_folder_paths()
        for fn in all_folders:
            move_menu.addAction(fn, lambda f=fn: self._move_to_folder(at.id, f))
        move_menu.addSeparator()
        move_menu.addAction(
            tr("paths_panel.action.new_folder"),
            lambda: (lambda nf: self._move_to_folder(at.id, nf) if nf else None)(self._create_folder()),
        )

        if at.source_asset_id:
            menu.addAction(
                IconFactory.get_icon("palette", 15),
                tr("paths_panel.ctx.show_source"),
                lambda: self.show_source_tileset_requested.emit(at.source_asset_id),
            )

        menu.addSeparator()
        menu.addAction(IconFactory.get_icon("trash", 15), tr("paths_panel.ctx.delete"), lambda: self._delete_path(at.id))
        menu.exec(global_pos)

    def _on_tree_context_menu(self, pos) -> None:
        item = self.tree.itemAt(pos)
        if item is None:
            return
        itype = item.data(0, _ROLE_ITEM_TYPE)
        iid = item.data(0, _ROLE_ITEM_ID)
        if itype == "path":
            self._show_path_context_menu(iid, self.tree.viewport().mapToGlobal(pos))
        elif itype == "folder":
            menu = QMenu(self)
            menu.addAction(tr("paths_panel.folder.rename_title"), lambda: self._rename_folder(iid))
            menu.exec(self.tree.viewport().mapToGlobal(pos))

    def _on_grid_context_menu(self, pos) -> None:
        item = self.grid_list.itemAt(pos)
        if item is None:
            menu = QMenu(self)
            menu.addAction(tr("paths_panel.action.new_folder"), lambda: self._create_folder())
            menu.exec(self.grid_list.viewport().mapToGlobal(pos))
            return
        kind = grid_item_kind(item)
        if kind == "folder":
            folder_path = grid_item_value(item) or ""
            menu = QMenu(self)
            menu.addAction(
                tr("grid.action.open"),
                lambda: self._navigate_grid_folder(folder_path),
            )
            menu.addAction(
                tr("paths_panel.folder.rename_title"),
                lambda: self._rename_folder(folder_path),
            )
            menu.exec(self.grid_list.viewport().mapToGlobal(pos))
            return
        if item.data(_ROLE_ITEM_TYPE) == "path":
            self._show_path_context_menu(
                item.data(_ROLE_ITEM_ID), self.grid_list.viewport().mapToGlobal(pos)
            )
