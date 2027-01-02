# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
from typing import Optional, List
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QTreeWidget,
    QTreeWidgetItem,
    QLabel,
    QSlider,
    QInputDialog,
    QMessageBox,
    QToolButton,
    QMenu,
    QComboBox,
    QSizePolicy,
)
from PyQt6.QtGui import QAction, QIcon

from ..models.project import Project
from ..core.localization import tr, get_localization
from ..models.layer import Layer
from ..models.layer_group import (
    clone_group_subtree,
    collect_group_subtree,
    instantiate_group_snapshot,
    snapshot_group_layers,
)
from ..core.history import (
    HistoryManager,
    LayerAddCommand,
    LayerRemoveCommand,
    LayerMoveCommand,
    LayerClearCommand,
    LayerSubtreeAddCommand,
    LayerTypeChangeCommand,
)
from .icons import IconFactory
from .widgets.responsive_flow_layout import ResponsiveFlowLayout


class LayerTreeWidget(QTreeWidget):
    """
    QTreeWidget with Drag & Drop internal moving enabled
    for natural layer stack reordering.
    """
    order_changed = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QTreeWidget.DragDropMode.InternalMove)

    def dropEvent(self, event) -> None:
        super().dropEvent(event)
        self.order_changed.emit()


class LayerPanel(QWidget):
    """
    Advanced hierarchical layer and group manager supporting nested groups,
    group-wide visibility and opacity, locking, and auto-tiling toggle.
    """
    layer_changed = pyqtSignal()

    def __init__(
        self,
        project: Project,
        history_manager: HistoryManager,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.project = project
        self.history_manager = history_manager
        self.asset_manager = None
        self.stamp_from_group_callback = None
        self._group_clipboard = None
        self._clipboard_project_id = None

        self._init_ui()
        self._init_tree_actions()
        self.refresh_layers()
        get_localization().languageChanged.connect(self._apply_language)

    def _init_tree_actions(self) -> None:
        """Panel-scoped shortcuts active while focus is inside the layer tree."""
        self.act_duplicate_group = QAction(self.tree_widget)
        self.act_duplicate_group.setShortcut("Ctrl+D")
        self.act_duplicate_group.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.act_duplicate_group.triggered.connect(self._duplicate_selected_group_or_layer)
        self.tree_widget.addAction(self.act_duplicate_group)

        self.act_copy_group = QAction(self.tree_widget)
        self.act_copy_group.setShortcut("Ctrl+C")
        self.act_copy_group.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.act_copy_group.triggered.connect(self._copy_selected_group_action)
        self.tree_widget.addAction(self.act_copy_group)

        self.act_paste_group = QAction(self.tree_widget)
        self.act_paste_group.setShortcut("Ctrl+V")
        self.act_paste_group.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.act_paste_group.triggered.connect(self._paste_group_action)
        self.tree_widget.addAction(self.act_paste_group)

    def _apply_language(self, _language: str) -> None:
        self.lbl_op_val.setText(f"{int(self.slider_opacity.value())}%")
        self.lbl_op_val.setToolTip("")
        self.combo_blend.setItemText(0, tr("layers.normal"))
        self.combo_blend.setItemText(1, tr("layers.multiply"))
        self.combo_blend.setItemText(2, tr("layers.screen"))
        self.combo_blend.setItemText(3, tr("layers.overlay"))
        self.combo_blend.setItemText(4, tr("layers.additive"))
        self.tree_widget.setHeaderLabels([
            tr("layers.name_visibility_lock"), "", "", "",
        ])
        hdr_item = self.tree_widget.headerItem()
        hdr_item.setToolTip(1, tr("layers.visibility"))
        hdr_item.setToolTip(2, tr("layers.lock"))
        hdr_item.setToolTip(3, tr("action.autotile"))
        if hasattr(self, "btn_add_collision"):
            self.btn_add_collision.setToolTip(tr("layers.add_collision_tooltip"))
        self.refresh_layers()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        # Header with Opacity Slider and Blend Mode
        op_layout = ResponsiveFlowLayout()
        op_layout.setSpacing(3)
        lbl_op = QLabel(tr("layers.opacity_label"))
        lbl_op.setStyleSheet("font-size: 11px; color: #a1a1aa;")
        lbl_op.setMinimumWidth(0)
        op_layout.addWidget(lbl_op)

        self.slider_opacity = QSlider(Qt.Orientation.Horizontal)
        self.slider_opacity.setRange(0, 100)
        self.slider_opacity.setValue(100)
        self.slider_opacity.setMinimumWidth(48)
        self.slider_opacity.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.slider_opacity.valueChanged.connect(self._on_opacity_changed)
        op_layout.addWidget(self.slider_opacity)

        self.lbl_op_val = QLabel("100%")
        self.lbl_op_val.setStyleSheet("font-size: 11px; color: #a1a1aa; min-width: 35px;")
        self.lbl_op_val.setMinimumWidth(35)
        op_layout.addWidget(self.lbl_op_val)

        # Blend Mode Dropdown (TASK-704)
        lbl_bm = QLabel(tr("layers.mode"))
        lbl_bm.setStyleSheet("font-size: 11px; color: #a1a1aa; margin-left: 4px;")
        lbl_bm.setMinimumWidth(0)
        op_layout.addWidget(lbl_bm)

        self.combo_blend = QComboBox(self)
        self.combo_blend.addItem(tr("layers.normal"), "normal")
        self.combo_blend.addItem(tr("layers.multiply"), "multiply")
        self.combo_blend.addItem(tr("layers.screen"), "screen")
        self.combo_blend.addItem(tr("layers.overlay"), "overlay")
        self.combo_blend.addItem(tr("layers.additive"), "add")
        self.combo_blend.setMinimumWidth(0)
        self.combo_blend.setMinimumContentsLength(5)
        self.combo_blend.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.combo_blend.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.combo_blend.setStyleSheet("""
            QComboBox {
                background: #27272a;
                color: #e4e4e7;
                border: 1px solid #3f3f46;
                border-radius: 3px;
                padding: 1px 4px;
                font-size: 10px;
            }
            QComboBox::drop-down {
                border: none;
            }
        """)
        self.combo_blend.currentIndexChanged.connect(self._on_blend_mode_changed)
        op_layout.addWidget(self.combo_blend)

        layout.addLayout(op_layout)

        # Hierarchical Layer Tree Widget with Drag & Drop Reordering
        self.tree_widget = LayerTreeWidget(self)
        self.tree_widget.setHeaderLabels([
            tr("layers.name_visibility_lock"), "", "", "",
        ])
        hdr_item = self.tree_widget.headerItem()
        hdr_item.setIcon(1, IconFactory.get_icon("eye", 14))
        hdr_item.setToolTip(1, tr("layers.visibility"))
        hdr_item.setIcon(2, IconFactory.get_icon("lock", 14))
        hdr_item.setToolTip(2, tr("layers.lock"))
        hdr_item.setIcon(3, IconFactory.get_icon("bolt", 14))
        hdr_item.setToolTip(3, tr("action.autotile"))

        header = self.tree_widget.header()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(24)
        header.setSectionResizeMode(0, header.ResizeMode.Stretch)
        for col in (1, 2, 3):
            header.setSectionResizeMode(col, header.ResizeMode.Fixed)
            self.tree_widget.setColumnWidth(col, 26)
        self.tree_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tree_widget.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.tree_widget.setMinimumWidth(0)
        self.tree_widget.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding
        )

        self.tree_widget.itemClicked.connect(self._on_item_clicked)
        self.tree_widget.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.tree_widget.order_changed.connect(self._on_tree_order_changed)
        self.tree_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree_widget.customContextMenuRequested.connect(self._on_context_menu)
        layout.addWidget(self.tree_widget)

        # Action Buttons Toolbar
        btn_layout = ResponsiveFlowLayout()
        btn_layout.setContentsMargins(0, 0, 0, 0)
        btn_layout.setSpacing(3)

        btn_style = """
            QToolButton {
                background-color: #27272a;
                color: #e4e4e7;
                border: 1px solid #3f3f46;
                border-radius: 4px;
                padding: 4px 7px;
                font-size: 12px;
                font-weight: 500;
            }
            QToolButton:hover {
                background-color: #3b82f6;
                color: #ffffff;
                border-color: #60a5fa;
            }
            QToolButton:pressed {
                background-color: #1d4ed8;
            }
            QToolButton:disabled {
                color: #52525b;
                border-color: #27272a;
                background-color: #18181b;
            }
        """

        btn_add = QToolButton()
        btn_add.setIcon(IconFactory.get_icon("plus", 16))
        btn_add.setToolTip(tr("layers.add_tooltip"))
        btn_add.setStyleSheet(btn_style)
        btn_add.clicked.connect(self._add_layer)

        btn_add_grp = QToolButton()
        btn_add_grp.setIcon(IconFactory.get_icon("folder-plus", 16))
        btn_add_grp.setToolTip(tr("layers.add_group_tooltip"))
        btn_add_grp.setStyleSheet(btn_style)
        btn_add_grp.clicked.connect(self._add_group)

        btn_add_collision = QToolButton()
        btn_add_collision.setObjectName("btn_add_collision_layer")
        btn_add_collision.setIcon(IconFactory.get_icon("collision", 16))
        btn_add_collision.setToolTip(tr("layers.add_collision_tooltip"))
        btn_add_collision.setStyleSheet(btn_style)
        btn_add_collision.clicked.connect(self._add_collision_layer)
        self.btn_add_collision = btn_add_collision

        btn_dup = QToolButton()
        btn_dup.setIcon(IconFactory.get_icon("copy", 16))
        btn_dup.setToolTip(tr("layers.duplicate_tooltip"))
        btn_dup.setStyleSheet(btn_style)
        btn_dup.clicked.connect(self._duplicate_layer)

        btn_del = QToolButton()
        btn_del.setIcon(IconFactory.get_icon("trash", 16))
        btn_del.setToolTip(tr("layers.remove_tooltip"))
        btn_del.setStyleSheet(btn_style)
        btn_del.clicked.connect(self._delete_layer)

        btn_clear = QToolButton()
        btn_clear.setIcon(IconFactory.get_icon("eraser", 16))
        btn_clear.setToolTip(tr("layers.clear_tooltip"))
        btn_clear.setStyleSheet(btn_style)
        btn_clear.clicked.connect(self._clear_layer)

        btn_up = QToolButton()
        btn_up.setIcon(IconFactory.get_icon("arrow-up", 16))
        btn_up.setToolTip(tr("layers.up_tooltip"))
        btn_up.setStyleSheet(btn_style)
        btn_up.clicked.connect(self._move_up)

        btn_down = QToolButton()
        btn_down.setIcon(IconFactory.get_icon("arrow-down", 16))
        btn_down.setToolTip(tr("layers.down_tooltip"))
        btn_down.setStyleSheet(btn_style)
        btn_down.clicked.connect(self._move_down)
        for button in (btn_add, btn_add_grp, btn_add_collision, btn_dup, btn_del, btn_clear, btn_up, btn_down):
            button.setFixedSize(28, 28)

        btn_layout.addWidget(btn_add)
        btn_layout.addWidget(btn_add_grp)
        btn_layout.addWidget(btn_add_collision)
        btn_layout.addWidget(btn_dup)
        btn_layout.addWidget(btn_del)
        btn_layout.addWidget(btn_clear)
        btn_layout.addWidget(btn_up)
        btn_layout.addWidget(btn_down)

        layout.addLayout(btn_layout)

    def set_project(self, project: Project) -> None:
        if self._clipboard_project_id and self._clipboard_project_id != project.id:
            self._group_clipboard = None
            self._clipboard_project_id = None
        self.project = project
        self.refresh_layers()

    def refresh_layers(self) -> None:
        self.tree_widget.blockSignals(True)
        self.tree_widget.clear()

        # Build tree of groups and layers
        # Group root items (layers without group_id)
        roots = [l for l in reversed(self.project.layers) if not l.group_id]

        def _populate(layer: Layer, parent_item: Optional[QTreeWidgetItem]):
            item = QTreeWidgetItem(parent_item or self.tree_widget)
            item.setData(0, Qt.ItemDataRole.UserRole, layer.id)

            if layer.is_group:
                item.setIcon(0, IconFactory.get_icon("folder", 16))
            elif layer.layer_type == "collision":
                item.setIcon(0, IconFactory.get_icon("collision", 16))
            else:
                item.setIcon(0, IconFactory.get_icon("file", 16))
            count = len(layer.tiles) + len(layer.objects) + len(layer.collisions)
            if layer.is_group:
                item.setText(0, layer.name)
            else:
                type_label = tr(f"layer.type_{layer.layer_type}")
                item.setData(0, Qt.ItemDataRole.UserRole + 1, layer.layer_type)
                item.setToolTip(
                    0, f"{layer.name} — {tr('layer.context_layer_type')}: {type_label}"
                )
                item.setText(0, f"{layer.name} ({count})")

            # Visibility button / icon
            item.setIcon(1, IconFactory.get_icon("eye" if layer.visible else "eye-off", 16))
            item.setText(1, "")
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignCenter)

            # Lock button / icon
            item.setIcon(2, IconFactory.get_icon("lock" if layer.locked else "lock-open", 16))
            item.setText(2, "")
            item.setTextAlignment(2, Qt.AlignmentFlag.AlignCenter)

            # Auto-tiling indicator (collision layers show a collision type icon instead)
            if not layer.is_group:
                if layer.layer_type == "collision":
                    item.setIcon(3, IconFactory.get_icon("collision", 16))
                    item.setText(3, "")
                    item.setToolTip(3, tr("layer.type_collision"))
                elif layer.auto_tiling_enabled:
                    item.setIcon(3, IconFactory.get_icon("bolt", 16))
                    item.setText(3, "")
                else:
                    item.setIcon(3, QIcon())
                    item.setText(3, "—")
                item.setTextAlignment(3, Qt.AlignmentFlag.AlignCenter)

            # Highlight active layer
            if layer.id == self.project.active_layer_id:
                self.tree_widget.setCurrentItem(item)
                self.slider_opacity.setValue(int(layer.opacity * 100))
                self.lbl_op_val.setText(f"{int(layer.opacity * 100)}%")
                bm = getattr(layer, "blend_mode", "normal")
                idx = self.combo_blend.findData(bm)
                if idx >= 0:
                    self.combo_blend.blockSignals(True)
                    self.combo_blend.setCurrentIndex(idx)
                    self.combo_blend.blockSignals(False)

            # Children if group
            if layer.is_group:
                children = [l for l in reversed(self.project.layers) if l.group_id == layer.id]
                for child in children:
                    _populate(child, item)

        for root in roots:
            _populate(root, None)

        self.tree_widget.expandAll()
        self.tree_widget.blockSignals(False)

    def _mark_dirty(self) -> None:
        """Marks the active map and project as modified after a layer-panel edit."""
        active_map = self.project.get_active_map()
        if active_map is not None:
            active_map.is_modified = True
        self.project.is_modified = True

    def _on_item_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        layer_id = item.data(0, Qt.ItemDataRole.UserRole)
        layer = self.project.get_layer(layer_id)
        if not layer:
            return

        if column == 1:
            # Toggle visibility
            layer.visible = not layer.visible
            self._mark_dirty()
            self.refresh_layers()
            self.layer_changed.emit()
            return
        elif column == 2:
            # Toggle lock
            layer.locked = not layer.locked
            self._mark_dirty()
            self.refresh_layers()
            self.layer_changed.emit()
            return
        elif column == 3 and not layer.is_group:
            # Toggle auto-tiling
            layer.auto_tiling_enabled = not layer.auto_tiling_enabled
            self._mark_dirty()
            self.refresh_layers()
            self.layer_changed.emit()
            return

        # Select layer
        if not layer.is_group:
            self.project.set_active_layer(layer_id)
        self.slider_opacity.blockSignals(True)
        self.slider_opacity.setValue(int(layer.opacity * 100))
        self.lbl_op_val.setText(f"{int(layer.opacity * 100)}%")
        self.slider_opacity.blockSignals(False)
        self.layer_changed.emit()

    def _on_item_double_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        layer_id = item.data(0, Qt.ItemDataRole.UserRole)
        layer = self.project.get_layer(layer_id)
        if not layer:
            return
        new_name, ok = QInputDialog.getText(
            self,
            tr("layer.rename_title"),
            tr("layer.rename_prompt"),
            text=layer.name,
        )
        if ok and new_name.strip():
            layer.name = new_name.strip()
            self._mark_dirty()
            self.refresh_layers()
            self.layer_changed.emit()

    def _on_opacity_changed(self, val: int) -> None:
        item = self.tree_widget.currentItem()
        layer_id = item.data(0, Qt.ItemDataRole.UserRole) if item else self.project.active_layer_id
        layer = self.project.get_layer(layer_id)
        if layer:
            new_opacity = val / 100.0
            if abs(layer.opacity - new_opacity) < 1e-9:
                self.lbl_op_val.setText(f"{val}%")
                return
            layer.opacity = new_opacity
            self._mark_dirty()
            self.lbl_op_val.setText(f"{val}%")
            self.layer_changed.emit()

    def _on_blend_mode_changed(self, index: int) -> None:
        item = self.tree_widget.currentItem()
        layer_id = item.data(0, Qt.ItemDataRole.UserRole) if item else self.project.active_layer_id
        layer = self.project.get_layer(layer_id)
        if layer:
            mode = self.combo_blend.currentData()
            if mode and layer.blend_mode != mode:
                layer.blend_mode = mode
                self._mark_dirty()
                self.layer_changed.emit()

    def _add_layer(self) -> None:
        item = self.tree_widget.currentItem()
        parent_group_id = None
        if item:
            lid = item.data(0, Qt.ItemDataRole.UserRole)
            target = self.project.get_layer(lid)
            if target and target.is_group:
                parent_group_id = target.id
            elif target and target.group_id:
                parent_group_id = target.group_id

        name, ok = QInputDialog.getText(
            self,
            tr("layer.add_title"),
            tr("layer.add_prompt"),
            text=tr("layer.default_name", index=len(self.project.layers) + 1),
        )
        if ok and name.strip():
            new_layer = Layer(name=name.strip(), group_id=parent_group_id)
            cmd = LayerAddCommand(
                self.project, new_layer, on_change=self._after_history_change
            )
            cmd.execute()
            self.history_manager.push(cmd)
            self.project.set_active_layer(new_layer.id)

    def _add_group(self) -> None:
        name, ok = QInputDialog.getText(
            self,
            tr("layer.add_group_title"),
            tr("layer.add_group_prompt"),
            text=tr("layer.default_group_name"),
        )
        if ok and name.strip():
            new_group = Layer(name=name.strip(), is_group=True)
            cmd = LayerAddCommand(
                self.project, new_group, on_change=self._after_history_change
            )
            cmd.execute()
            self.history_manager.push(cmd)

    def _selected_parent_group_id(self) -> Optional[str]:
        item = self.tree_widget.currentItem()
        if not item:
            return None
        lid = item.data(0, Qt.ItemDataRole.UserRole)
        target = self.project.get_layer(lid)
        if target is None:
            return None
        if target.is_group:
            return target.id
        return target.group_id

    def _add_collision_layer(self) -> None:
        """Prompts for a name and creates a new collision layer (undoable)."""
        name, ok = QInputDialog.getText(
            self,
            tr("layer.add_collision_title"),
            tr("layer.add_collision_prompt"),
            text=tr(
                "layer.default_collision_name", index=len(self.project.layers) + 1
            ),
        )
        if ok and name.strip():
            self.create_collision_layer(name.strip())

    def create_collision_layer(
        self,
        name: Optional[str] = None,
        *,
        group_id: Optional[str] = None,
    ) -> Layer:
        """Creates a collision layer through history and makes it active."""
        if name is None:
            name = tr(
                "layer.default_collision_name", index=len(self.project.layers) + 1
            )
        if group_id is None:
            group_id = self._selected_parent_group_id()
        new_layer = Layer(name=name, layer_type="collision", group_id=group_id)
        cmd = LayerAddCommand(
            self.project, new_layer, on_change=self._after_history_change
        )
        cmd.execute()
        self.history_manager.push(cmd)
        self.project.set_active_layer(new_layer.id)
        return new_layer

    def set_layer_type(
        self,
        layer_id: str,
        new_type: str,
        *,
        confirm: bool = True,
    ) -> bool:
        """Changes a layer type (tile/object/collision) as one Undo/Redo step.

        Switching a layer that already contains tiles (or collision shapes)
        away from its type is confirmed first so data is never hidden silently.
        """
        if new_type not in ("tile", "object", "collision"):
            return False
        layer = self.project.get_layer(layer_id)
        if layer is None or layer.is_group or layer.layer_type == new_type:
            return False
        type_label = tr(f"layer.type_{new_type}")
        message = ""
        if layer.tiles and new_type != "tile":
            message = tr(
                "layer.type_change_tiles_confirm",
                name=layer.name,
                type=type_label,
            )
        elif layer.collisions and new_type != "collision":
            message = tr(
                "layer.type_change_collisions_confirm",
                name=layer.name,
                type=type_label,
            )
        if message and confirm:
            answer = QMessageBox.question(
                self,
                tr("layer.type_change_title"),
                message,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return False
        cmd = LayerTypeChangeCommand(
            self.project,
            layer.id,
            new_type,
            description=tr(
                "layer.command_change_type", name=layer.name, type=type_label
            ),
            on_change=self._after_history_change,
        )
        cmd.execute()
        self.history_manager.push(cmd)
        return True

    def _duplicate_layer(self) -> None:
        self._duplicate_selected_group_or_layer()

    def _after_history_change(self) -> None:
        self.refresh_layers()
        self.layer_changed.emit()

    def _resolve_selected_layer(self, layer_id: Optional[str] = None) -> Optional[Layer]:
        if layer_id:
            return self.project.get_layer(layer_id)
        item = self.tree_widget.currentItem()
        if item is not None:
            lid = item.data(0, Qt.ItemDataRole.UserRole)
            layer = self.project.get_layer(lid)
            if layer is not None:
                return layer
        return self.project.get_active_layer()

    def _duplicate_selected_group_or_layer(self) -> None:
        target = self._resolve_selected_layer()
        if target is None:
            return
        if target.is_group:
            self.duplicate_selected_group(target.id)
        else:
            self._duplicate_single_layer(target.id)

    def _duplicate_single_layer(self, layer_id: str) -> Optional[Layer]:
        active_map = self.project.get_active_map()
        source = active_map.get_layer(layer_id)
        if source is None or source.is_group:
            return None
        idx = active_map.get_layer_index(layer_id)
        if idx is None:
            return None
        new_name = tr("layer.duplicate_copy_name", name=source.name)
        from ..models.layer_group import clone_layer_subtree

        clones = clone_layer_subtree(
            [source],
            root_old_id=source.id,
            root_parent_id=source.group_id,
            rename_root=new_name,
        )
        if not clones:
            return None
        cmd = LayerSubtreeAddCommand(
            self.project,
            clones,
            idx + 1,
            map_id=active_map.id,
            description=tr("layer.command_duplicate_layer", name=source.name),
            on_change=self._after_history_change,
        )
        cmd.execute()
        self.history_manager.push(cmd)
        return clones[0]

    def duplicate_selected_group(self, group_id: Optional[str] = None) -> Optional[list]:
        """Deep-clones the selected/selected-id group (with descendants) as one Undo step."""
        target = self._resolve_selected_layer(group_id)
        if target is None or not target.is_group:
            return None
        active_map = self.project.get_active_map()
        subtree = collect_group_subtree(active_map, target.id)
        if not subtree:
            return None
        indices = [
            index
            for index, layer in enumerate(active_map.layers)
            if layer.id in {item.id for item in subtree}
        ]
        insert_at = (max(indices) + 1) if indices else len(active_map.layers)
        new_name = tr("layer.duplicate_copy_name", name=target.name)
        clones = clone_group_subtree(
            active_map,
            target.id,
            rename_root=new_name,
        )
        if not clones:
            return None
        cmd = LayerSubtreeAddCommand(
            self.project,
            clones,
            insert_at,
            map_id=active_map.id,
            description=tr("layer.command_duplicate_group", name=target.name),
            on_change=self._after_history_change,
        )
        cmd.execute()
        self.history_manager.push(cmd)
        return clones

    def _selected_group_id(self) -> Optional[str]:
        target = self._resolve_selected_layer()
        if target is not None and target.is_group:
            return target.id
        return None

    def copy_selected_group(self, group_id: Optional[str] = None) -> bool:
        """Copies a group subtree to the panel clipboard (cross-map paste supported)."""
        target = self._resolve_selected_layer(group_id)
        if target is None or not target.is_group:
            return False
        snapshot = snapshot_group_layers(self.project.get_active_map(), target.id)
        if not snapshot:
            return False
        self._group_clipboard = snapshot
        self._clipboard_project_id = self.project.id
        return True

    def _copy_selected_group_action(self) -> None:
        self.copy_selected_group()

    def has_group_clipboard(self) -> bool:
        return bool(self._group_clipboard)

    def paste_group(
        self,
        target_layer_id: Optional[str] = None,
        *,
        to_root: bool = False,
    ) -> Optional[list]:
        """Pastes the copied group snapshot as one atomic Undo/Redo step."""
        if not self._group_clipboard:
            return None
        if self._clipboard_project_id and self._clipboard_project_id != self.project.id:
            self._group_clipboard = None
            self._clipboard_project_id = None
            return None
        snapshot = self._group_clipboard
        active_map = self.project.get_active_map()
        if int(snapshot.get("tile_size", active_map.tile_size)) != int(active_map.tile_size):
            QMessageBox.warning(
                self,
                tr("layer.paste_group_title"),
                tr("layer.paste_group_tile_size_mismatch"),
            )
            return None
        asset_manager = self.asset_manager
        if asset_manager is not None:
            missing = []
            autotiles = getattr(asset_manager, "rpg_autotiles", {}) or {}
            for aid in snapshot.get("asset_ids", []) or []:
                if asset_manager.get_asset(aid) is None and aid not in autotiles:
                    missing.append(aid)
            if missing:
                QMessageBox.warning(
                    self,
                    tr("layer.paste_group_title"),
                    tr("layer.paste_group_missing_assets", assets=", ".join(missing)),
                )
                return None

        if to_root:
            parent_id = None
            insert_at = len(active_map.layers)
        else:
            target = self._resolve_selected_layer(target_layer_id)
            if target is not None and target.is_group:
                parent_id = target.id
                insert_at = len(active_map.layers)
            elif target is not None:
                parent_id = target.group_id
                idx = active_map.get_layer_index(target.id)
                insert_at = (idx + 1) if idx is not None else len(active_map.layers)
            else:
                parent_id = None
                insert_at = len(active_map.layers)
        clones = instantiate_group_snapshot(snapshot, target_parent_id=parent_id)
        if not clones:
            return None
        cmd = LayerSubtreeAddCommand(
            self.project,
            clones,
            insert_at,
            map_id=active_map.id,
            description=tr("layer.command_paste_group"),
            on_change=self._after_history_change,
        )
        cmd.execute()
        self.history_manager.push(cmd)
        return clones

    def _paste_group_action(self) -> None:
        self.paste_group()

    def create_stamp_from_selected_group(self, group_id: Optional[str] = None) -> bool:
        target = self._resolve_selected_layer(group_id)
        if target is None or not target.is_group:
            return False
        if callable(self.stamp_from_group_callback):
            self.stamp_from_group_callback(target.id)
            return True
        return False

    def _delete_layer(self) -> None:
        if len(self.project.layers) <= 1:
            QMessageBox.warning(
                self, tr("layer.delete_title"), tr("layer.delete_last")
            )
            return
        item = self.tree_widget.currentItem()
        lid = item.data(0, Qt.ItemDataRole.UserRole) if item else self.project.active_layer_id
        target = self.project.get_layer(lid)
        if target:
            msg = tr(
                "layer.delete_group_confirm" if target.is_group else "layer.delete_confirm",
                name=target.name,
            )
            confirm = QMessageBox.question(
                self,
                tr("layer.delete_title"),
                msg,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if confirm == QMessageBox.StandardButton.Yes:
                cmd = LayerRemoveCommand(
                    self.project,
                    target.id,
                    on_change=self._after_history_change,
                )
                cmd.execute()
                self.history_manager.push(cmd)

    def _clear_layer(self) -> None:
        item = self.tree_widget.currentItem()
        lid = item.data(0, Qt.ItemDataRole.UserRole) if item else self.project.active_layer_id
        target = self.project.get_layer(lid)
        if target and not target.is_group:
            if target.locked:
                QMessageBox.warning(
                    self,
                    tr("layer.clear_title"),
                    tr("layer.locked_clear_warning"),
                )
                return
            confirm = QMessageBox.question(
                self,
                tr("layer.clear_title"),
                tr("layer.clear_confirm", name=target.name),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if confirm == QMessageBox.StandardButton.Yes:
                command = LayerClearCommand(self.project, target.id)
                command.execute()
                self.history_manager.push(command)
                self.refresh_layers()
                self.layer_changed.emit()

    def _move_up(self) -> None:
        item = self.tree_widget.currentItem()
        lid = item.data(0, Qt.ItemDataRole.UserRole) if item else self.project.active_layer_id
        if not lid:
            return
        idx = self.project.get_layer_index(lid)
        if idx is not None and idx < len(self.project.layers) - 1:
            cmd = LayerMoveCommand(
                self.project, idx, idx + 1, on_change=self._after_history_change
            )
            cmd.execute()
            self.history_manager.push(cmd)

    def _move_down(self) -> None:
        item = self.tree_widget.currentItem()
        lid = item.data(0, Qt.ItemDataRole.UserRole) if item else self.project.active_layer_id
        if not lid:
            return
        idx = self.project.get_layer_index(lid)
        if idx is not None and idx > 0:
            cmd = LayerMoveCommand(
                self.project, idx, idx - 1, on_change=self._after_history_change
            )
            cmd.execute()
            self.history_manager.push(cmd)

    def _build_context_menu(self, item: QTreeWidgetItem) -> QMenu:
        lid = item.data(0, Qt.ItemDataRole.UserRole)
        layer = self.project.get_layer(lid)
        menu = QMenu(self)
        if not layer:
            return menu
        if layer.is_group:
            menu.addAction(
                IconFactory.get_icon("copy", 16),
                tr("layer.context_duplicate_group"),
                lambda: self.duplicate_selected_group(layer.id),
            )
            menu.addAction(
                IconFactory.get_icon("copy", 16),
                tr("layer.context_copy_group"),
                lambda: self.copy_selected_group(layer.id),
            )
        act_paste = menu.addAction(
            IconFactory.get_icon("paste", 16),
            tr("layer.context_paste_group"),
            lambda: self.paste_group(layer.id),
        )
        act_paste.setEnabled(bool(self._group_clipboard))
        if layer.is_group:
            menu.addAction(
                IconFactory.get_icon("save_stamp", 16),
                tr("layer.context_create_stamp"),
                lambda: self.create_stamp_from_selected_group(layer.id),
            )
        menu.addSeparator()
        menu.addAction(
            IconFactory.get_icon("collision", 16),
            tr("layer.context_new_collision"),
            lambda: self.create_collision_layer(
                group_id=layer.id if layer.is_group else layer.group_id
            ),
        )
        if not layer.is_group:
            type_menu = menu.addMenu(
                IconFactory.get_icon("layers", 16), tr("layer.context_layer_type")
            )
            for type_key in ("tile", "object", "collision"):
                action = type_menu.addAction(
                    tr(f"layer.type_{type_key}"),
                    lambda t=type_key, lid=layer.id: self.set_layer_type(lid, t),
                )
                action.setCheckable(True)
                action.setChecked(layer.layer_type == type_key)
                action.setEnabled(layer.layer_type != type_key)
        menu.addSeparator()
        menu.addAction(
            IconFactory.get_icon("pencil", 16),
            tr("layer.context_rename"),
            lambda: self._on_item_double_clicked(item, 0),
        )

        if not layer.is_group:
            groups = [l for l in self.project.layers if l.is_group and l.id != layer.id]
            if groups:
                grp_menu = menu.addMenu(IconFactory.get_icon("folder", 16), tr("layer.context_move_to_group"))
                grp_menu.addAction(tr("layer.context_no_group"), lambda: self._set_parent_group(layer, None))
                for g in groups:
                    grp_menu.addAction(
                        tr("layer.context_group_item", name=g.name),
                        lambda g_id=g.id: self._set_parent_group(layer, g_id),
                    )

        menu.addSeparator()
        if not layer.is_group:
            clear_action = menu.addAction(
                IconFactory.get_icon("eraser", 16),
                tr("layer.context_clear"),
                self._clear_layer,
            )
            clear_action.setEnabled(not layer.locked)
        menu.addAction(IconFactory.get_icon("trash", 16), tr("layer.context_delete"), self._delete_layer)
        return menu

    def _on_context_menu(self, pos) -> None:
        item = self.tree_widget.itemAt(pos)
        if not item:
            menu = QMenu(self)
            menu.addAction(
                IconFactory.get_icon("collision", 16),
                tr("layer.context_new_collision"),
                lambda: self.create_collision_layer(),
            )
            if self._group_clipboard:
                menu.addAction(
                    IconFactory.get_icon("paste", 16),
                    tr("layer.context_paste_group"),
                    lambda: self.paste_group(to_root=True),
                )
            menu.exec(self.tree_widget.viewport().mapToGlobal(pos))
            return
        lid = item.data(0, Qt.ItemDataRole.UserRole)
        if not self.project.get_layer(lid):
            return
        menu = self._build_context_menu(item)
        menu.exec(self.tree_widget.mapToGlobal(pos))

    def _set_parent_group(self, layer: Layer, parent_id: Optional[str]) -> None:
        layer.group_id = parent_id
        self._mark_dirty()
        self.refresh_layers()
        self.layer_changed.emit()

    def _on_tree_order_changed(self) -> None:
        """
        Synchronizes self.project.layers when user drags and drops
        items in the layer tree widget.
        """
        top_to_bottom_ids: List[str] = []

        def _traverse(item: QTreeWidgetItem, parent_group_id: Optional[str] = None):
            lid = item.data(0, Qt.ItemDataRole.UserRole)
            layer = self.project.get_layer(lid)
            if layer:
                layer.group_id = parent_group_id
                top_to_bottom_ids.append(lid)
                for i in range(item.childCount()):
                    _traverse(item.child(i), layer.id if layer.is_group else parent_group_id)

        for i in range(self.tree_widget.topLevelItemCount()):
            _traverse(self.tree_widget.topLevelItem(i), None)

        if not top_to_bottom_ids:
            return

        # In render order, index 0 is bottommost, so reverse visual top-to-bottom list
        new_layers = []
        for lid in reversed(top_to_bottom_ids):
            l = self.project.get_layer(lid)
            if l:
                new_layers.append(l)

        # Include any remaining layers not in tree
        existing_ids = set(top_to_bottom_ids)
        for l in self.project.layers:
            if l.id not in existing_ids:
                new_layers.insert(0, l)

        self.project.layers = new_layers
        self._mark_dirty()
        self.refresh_layers()
        self.layer_changed.emit()
