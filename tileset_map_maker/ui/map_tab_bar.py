# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
from typing import Callable, Iterable, Optional
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QWidget,
    QHBoxLayout,
    QTabBar,
    QToolButton,
    QInputDialog,
    QMessageBox,
    QMenu,
)
from ..models.project import Project
from .icons import IconFactory
from ..core.localization import tr, get_localization


class MapTabBar(QWidget):
    """
    Top tab bar above the map canvas for navigating between multiple maps (Aseprite & Tiled style).
    Supports:
    - Switching active map
    - Adding new map (+)
    - Closing / deleting map (x)
    - Context menu: Rename, Duplicate, Map Settings
    """
    map_selected = pyqtSignal(str)          # map_id
    new_map_requested = pyqtSignal()
    map_closed = pyqtSignal(str)            # map_id
    map_renamed = pyqtSignal(str, str)      # map_id, new_name
    map_duplicated = pyqtSignal(str)        # map_id

    def __init__(self, project: Project, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.project = project

        self._dirty_map_ids = set()
        # Optional undoable-removal hook installed by MainWindow: called with
        # map_id after the user confirms; returns True when the map was removed.
        self.close_handler: Optional[Callable[[str], bool]] = None
        self._init_ui()
        self.refresh_tabs()
        get_localization().languageChanged.connect(self._apply_language)

    def set_map_dirty(self, map_id: str, dirty: bool = True) -> None:
        if dirty:
            self._dirty_map_ids.add(map_id)
        else:
            self._dirty_map_ids.discard(map_id)
        self._update_tab_labels()

    def set_dirty_maps(self, dirty_map_ids: Iterable[str]) -> None:
        """Replaces the whole dirty set (cheap no-op when unchanged) and repaints labels in place."""
        new_ids = {mid for mid in dirty_map_ids if mid in self.project.maps}
        if new_ids == self._dirty_map_ids:
            return
        self._dirty_map_ids = new_ids
        self._update_tab_labels()

    def dirty_map_ids(self) -> set:
        return set(self._dirty_map_ids)

    def clear_all_dirty(self) -> None:
        if self._dirty_map_ids:
            self._dirty_map_ids.clear()
            self._update_tab_labels()

    def _apply_language(self, _language: str) -> None:
        self.btn_add_map.setToolTip(tr("map.add"))
        self._update_tab_labels()

    def _init_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 0)
        layout.setSpacing(2)

        self.tab_bar = QTabBar(self)
        self.tab_bar.setTabsClosable(True)
        self.tab_bar.setMovable(True)
        self.tab_bar.setDrawBase(False)
        self.tab_bar.setStyleSheet("""
            QTabBar::tab {
                background: #1e1e24;
                color: #a1a1aa;
                border: 1px solid #2e2e38;
                border-bottom: none;
                padding: 6px 14px;
                margin-right: 2px;
                border-top-left-radius: 4px;
                border-top-right-radius: 4px;
                font-size: 11px;
                font-weight: 500;
            }
            QTabBar::tab:selected {
                background: #272730;
                color: #60a5fa;
                border-color: #3b82f6;
                border-bottom: 2px solid #3b82f6;
                font-weight: 600;
            }
            QTabBar::tab:hover:!selected {
                background: #25252d;
                color: #e4e4e7;
            }
            QTabBar::close-button {
                image: none;
                subcontrol-position: right;
            }
        """)

        self.tab_bar.currentChanged.connect(self._on_tab_changed)
        self.tab_bar.tabCloseRequested.connect(self._on_tab_close_requested)
        self.tab_bar.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tab_bar.customContextMenuRequested.connect(self._on_context_menu)

        layout.addWidget(self.tab_bar)

        self.btn_add_map = QToolButton(self)
        self.btn_add_map.setIcon(IconFactory.get_icon("plus", 14))
        self.btn_add_map.setToolTip(tr("map.add"))
        self.btn_add_map.setStyleSheet("""
            QToolButton {
                background: #1e1e24;
                color: #a1a1aa;
                border: 1px solid #2e2e38;
                border-radius: 4px;
                padding: 4px 8px;
                font-size: 11px;
            }
            QToolButton:hover {
                background: #2b2b36;
                color: #ffffff;
                border-color: #3b82f6;
            }
        """)
        self.btn_add_map.clicked.connect(self._on_add_map_clicked)
        layout.addWidget(self.btn_add_map)

        layout.addStretch()

    def set_project(self, project: Project) -> None:
        self.project = project
        self._dirty_map_ids &= set(self.project.maps.keys())
        self.refresh_tabs()

    def _tab_label(self, map_model) -> str:
        if map_model.id in self._dirty_map_ids:
            return f"● {map_model.name}"
        return map_model.name

    def _tab_tooltip(self, map_model) -> str:
        tooltip = f"{map_model.name} ({map_model.map_width}×{map_model.map_height}, {map_model.tile_size}px)"
        if map_model.id in self._dirty_map_ids:
            tooltip = f"{tooltip} – {tr('map.tab_unsaved')}"
        return tooltip

    def _update_tab_labels(self) -> None:
        """Updates tab captions/tooltips in place without rebuilding tabs or moving the selection."""
        for idx in range(self.tab_bar.count()):
            map_id = self.tab_bar.tabData(idx)
            m = self.project.maps.get(map_id)
            if m is None:
                continue
            self.tab_bar.setTabText(idx, self._tab_label(m))
            self.tab_bar.setTabToolTip(idx, self._tab_tooltip(m))

    def refresh_tabs(self) -> None:
        self.tab_bar.blockSignals(True)
        while self.tab_bar.count() > 0:
            self.tab_bar.removeTab(0)

        self._dirty_map_ids &= set(self.project.maps.keys())
        active_idx = 0
        for m in self.project.maps.values():
            idx = self.tab_bar.addTab(
                IconFactory.get_icon("map", 16), self._tab_label(m)
            )
            self.tab_bar.setTabData(idx, m.id)
            self.tab_bar.setTabToolTip(idx, self._tab_tooltip(m))
            if m.id == self.project.active_map_id:
                active_idx = idx

        if self.tab_bar.count() > 0:
            self.tab_bar.setCurrentIndex(active_idx)

        self.tab_bar.blockSignals(False)

    def _on_tab_changed(self, index: int) -> None:
        if index < 0 or index >= self.tab_bar.count():
            return
        map_id = self.tab_bar.tabData(index)
        if map_id:
            self.project.set_active_map(map_id)
            self.map_selected.emit(map_id)

    def _is_map_marked_dirty(self, map_id: str) -> bool:
        if map_id in self._dirty_map_ids:
            return True
        m = self.project.maps.get(map_id)
        return bool(getattr(m, "is_modified", False)) if m is not None else False

    def _confirm_close_map(self, map_id: str, name: str) -> bool:
        """Asks for confirmation; dirty maps get an explicit unsaved-changes/Undo warning."""
        if self._is_map_marked_dirty(map_id):
            res = QMessageBox.question(
                self,
                tr("map.close_dirty_title"),
                tr("map.delete_dirty_confirm", name=name),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
        else:
            res = QMessageBox.question(
                self,
                tr("map.delete_title"),
                tr("map.delete_confirm", name=name),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
        return res == QMessageBox.StandardButton.Yes

    def _on_tab_close_requested(self, index: int) -> None:
        if self.tab_bar.count() <= 1 or len(self.project.maps) <= 1:
            QMessageBox.warning(
                self, tr("map.delete_title"), tr("map.close_error")
            )
            return

        map_id = self.tab_bar.tabData(index)
        m = self.project.maps.get(map_id)
        name = m.name if m else tr("map.this_map")

        if not self._confirm_close_map(map_id, name):
            return

        if self.close_handler is not None:
            removed = bool(self.close_handler(map_id))
        else:
            removed = self.project.remove_map(map_id)
        if not removed:
            return
        self._dirty_map_ids.discard(map_id)
        self.refresh_tabs()
        self.map_closed.emit(map_id)

    def _on_add_map_clicked(self) -> None:
        self.new_map_requested.emit()

    def _on_context_menu(self, pos) -> None:
        tab_idx = self.tab_bar.tabAt(pos)
        if tab_idx < 0:
            return

        map_id = self.tab_bar.tabData(tab_idx)
        m = self.project.maps.get(map_id)
        if not m:
            return

        menu = QMenu(self)
        act_rename = menu.addAction(IconFactory.get_icon("pencil", 16), tr("map.rename"))
        act_dup = menu.addAction(IconFactory.get_icon("copy", 16), tr("map.duplicate"))
        menu.addSeparator()
        act_close = menu.addAction(IconFactory.get_icon("trash", 16), tr("map.close"))
        if self.tab_bar.count() <= 1:
            act_close.setEnabled(False)

        action = menu.exec(self.tab_bar.mapToGlobal(pos))
        if action == act_rename:
            new_name, ok = QInputDialog.getText(
                self,
                tr("map.rename_title"),
                tr("map.rename_prompt"),
                text=m.name,
            )
            if ok and new_name.strip():
                self.project.rename_map(map_id, new_name.strip())
                self.refresh_tabs()
                self.map_renamed.emit(map_id, new_name.strip())
        elif action == act_dup:
            clone = self.project.duplicate_map(map_id)
            if clone:
                self.refresh_tabs()
                self.map_duplicated.emit(clone.id)
        elif action == act_close:
            self._on_tab_close_requested(tab_idx)
