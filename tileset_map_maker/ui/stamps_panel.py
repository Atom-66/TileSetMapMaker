# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Dedicated dockable Stamps Library panel (Grid / List / Compact views, folders, search, import/export)."""

from typing import Any, Callable, List, Optional

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QIcon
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
    QVBoxLayout,
    QWidget,
    QSizePolicy,
)

from ..core.localization import get_localization, tr
from ..core.stamp_manager import StampManager
from ..models.stamp import StampPreset
from .dialogs.stamp_dialogs import MissingTilesetRemapDialog, StampEditorDialog
from .icons import IconFactory
from .widgets.responsive_flow_layout import ResponsiveFlowLayout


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
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setObjectName("StampsLibraryPanel")
        self.stamp_manager = stamp_manager
        self.asset_manager = asset_manager
        self._get_paint_item = get_paint_item
        self._get_project_tile_size = get_project_tile_size

        self._view_mode: str = "grid"  # "grid", "list", "compact"
        self._thumb_size: int = 56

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
        self.cmb_sort.currentIndexChanged.connect(self.refresh)
        controls.addWidget(self.cmb_sort)
        root.addLayout(controls)

        # Row 4: Folder selector + thumbnail size slider
        folder_row = QHBoxLayout()
        folder_row.setSpacing(4)
        self.cmb_folder = QComboBox(self)
        self.cmb_folder.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_folder.setMinimumWidth(0)
        self.cmb_folder.setMinimumContentsLength(4)
        self.cmb_folder.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.cmb_folder.currentIndexChanged.connect(self.refresh)
        folder_row.addWidget(self.cmb_folder, 1)

        self.slider_thumb = QSlider(Qt.Orientation.Horizontal, self)
        self.slider_thumb.setRange(36, 96)
        self.slider_thumb.setValue(self._thumb_size)
        self.slider_thumb.setFixedWidth(68)
        self.slider_thumb.setToolTip(tr("stamp.thumb_size.tooltip"))
        self.slider_thumb.valueChanged.connect(self._on_thumb_size_changed)
        folder_row.addWidget(self.slider_thumb)
        root.addLayout(folder_row)

        # Main stamps list/grid view
        self.list_stamps = QListWidget(self)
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
        current = self.cmb_sort.currentData() if self.cmb_sort.count() else "name"
        self.cmb_sort.blockSignals(True)
        self.cmb_sort.clear()
        for key, label_key in (
            ("name", "stamp.sort.name"),
            ("size", "stamp.sort.size"),
            ("layers", "stamp.sort.layers"),
            ("recent", "stamp.sort.recent"),
        ):
            self.cmb_sort.addItem(tr(label_key), key)
        idx = self.cmb_sort.findData(current)
        if idx >= 0:
            self.cmb_sort.setCurrentIndex(idx)
        self.cmb_sort.blockSignals(False)

    def _refresh_folder_combo(self) -> None:
        current = self.cmb_folder.currentData() if self.cmb_folder.count() else None
        self.cmb_folder.blockSignals(True)
        self.cmb_folder.clear()
        self.cmb_folder.addItem(tr("stamp.folder.all"), None)
        self.cmb_folder.addItem(tr("stamp.folder.root"), "")
        for folder in self.stamp_manager.list_folders():
            self.cmb_folder.addItem(folder, folder)
        idx = self.cmb_folder.findData(current)
        if idx >= 0:
            self.cmb_folder.setCurrentIndex(idx)
        self.cmb_folder.blockSignals(False)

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
            self.list_stamps.setIconSize(QSize(self._thumb_size, self._thumb_size))
            self.list_stamps.setGridSize(QSize(self._thumb_size + 28, self._thumb_size + 42))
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

    def refresh(self) -> None:
        self._refresh_folder_combo()
        filt = self.cmb_filter.currentData() or "all"
        sort_by = self.cmb_sort.currentData() or "name"
        folder = self.cmb_folder.currentData()

        scope = filt if filt in ("global", "project") else "all"
        stamps = self.stamp_manager.query_stamps(
            search=self.edit_search.text(),
            scope=scope,
            folder=folder,
            favorites_only=(filt == "favorites"),
            recent_only=(filt == "recent"),
            sort_by=sort_by,
        )
        self.lbl_title.setText(tr("stamp.library.title", count=len(stamps)))

        self.list_stamps.blockSignals(True)
        self.list_stamps.clear()
        icon_px = self.list_stamps.iconSize().width() or self._thumb_size

        for preset in stamps:
            star = "★ " if preset.favorite else ""
            if self._view_mode == "grid":
                text = f"{star}{preset.name}\n{preset.width}×{preset.height} · {preset.layer_count}L"
            elif self._view_mode == "list":
                scope_tag = "P" if preset.scope == "project" else "G"
                text = f"{star}{preset.name}  [{preset.width}×{preset.height}, {preset.layer_count}L, {scope_tag}]"
            else:
                text = f"{star}{preset.name} ({preset.width}×{preset.height})"

            pm = self.stamp_manager.get_thumbnail(preset.id, self.asset_manager, size=icon_px)
            item = QListWidgetItem(QIcon(pm), text)
            item.setData(Qt.ItemDataRole.UserRole, preset.id)
            item.setToolTip(self._build_tooltip(preset))
            self.list_stamps.addItem(item)
            if preset.id == self.stamp_manager.active_stamp_id:
                item.setSelected(True)
        self.list_stamps.blockSignals(False)

    def selected_stamp_ids(self) -> List[str]:
        return [
            item.data(Qt.ItemDataRole.UserRole)
            for item in self.list_stamps.selectedItems()
            if item.data(Qt.ItemDataRole.UserRole)
        ]

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        sid = item.data(Qt.ItemDataRole.UserRole)
        if sid:
            self.stamp_manager.set_active_stamp(sid)

    def _on_item_double_clicked(self, item: QListWidgetItem) -> None:
        sid = item.data(Qt.ItemDataRole.UserRole)
        if sid:
            self.stamp_manager.set_active_stamp(sid)
            self.stamp_activated.emit(sid)

    def _show_context_menu(self, pos) -> None:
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
        folders = [""] + self.stamp_manager.list_folders()
        folder, ok = QInputDialog.getItem(
            self, tr("stamp.action.move_to_folder"), tr("stamp.field.folder"), folders, 0, True
        )
        if ok:
            for sid in ids:
                self.stamp_manager.move_stamp_to_folder(sid, folder.strip())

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
