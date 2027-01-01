# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Dialogs for creating, editing, layer-mapping, and remapping Stamps (prefabs)."""

from typing import Any, Callable, Dict, List, Optional, Tuple

from PyQt6.QtCore import QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QMouseEvent, QPainter, QPen, QTransform
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
    QHeaderView,
)

from ...core.localization import tr
from ...core.layer_group_stamp import build_stamp_from_group
from ...core.stamp_manager import StampManager
from ...models.layer import ItemType, MapItem
from ...models.stamp import (
    ANCHOR_BOTTOM_LEFT,
    ANCHOR_BOTTOM_RIGHT,
    ANCHOR_CENTER,
    ANCHOR_TOP_LEFT,
    StampLayerData,
    StampPreset,
)


class _InteractiveStampCanvas(QWidget):
    """
    Compact pixel-art canvas for previewing a StampPreset, clicking to set anchor,
    or painting/erasing tiles directly in the Stamp Editor.
    """

    anchor_changed = pyqtSignal(int, int)
    stamp_modified = pyqtSignal()

    def __init__(
        self,
        preset: StampPreset,
        asset_manager: Any,
        *,
        editable: bool = False,
        get_paint_item: Optional[Callable[[], Optional[MapItem]]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.preset = preset
        self.asset_manager = asset_manager
        self.editable = editable
        self.get_paint_item = get_paint_item
        self.active_layer_idx: int = 0
        self.anchor_pick_mode: bool = not editable
        self.setMinimumSize(180, 140)
        self.setMouseTracking(True)

    def set_preset(self, preset: StampPreset) -> None:
        self.preset = preset
        self.active_layer_idx = min(self.active_layer_idx, max(0, len(preset.layers) - 1))
        self.update()

    def _cell_metrics(self) -> Tuple[float, float, float]:
        w = max(1, self.preset.width)
        h = max(1, self.preset.height)
        cell = max(8.0, min((self.width() - 12) / w, (self.height() - 12) / h, 48.0))
        ox = (self.width() - cell * w) / 2.0
        oy = (self.height() - cell * h) / 2.0
        return ox, oy, cell

    def _pos_to_cell(self, x: float, y: float) -> Optional[Tuple[int, int]]:
        ox, oy, cell = self._cell_metrics()
        c = int((x - ox) // cell)
        r = int((y - oy) // cell)
        if 0 <= c < self.preset.width and 0 <= r < self.preset.height:
            return c, r
        return None

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.fillRect(self.rect(), QColor(24, 24, 28))

        ox, oy, cell = self._cell_metrics()
        w, h = self.preset.width, self.preset.height

        # Checkerboard background for transparency
        for r in range(h):
            for c in range(w):
                bg = QColor(42, 44, 52) if (c + r) % 2 == 0 else QColor(34, 36, 42)
                painter.fillRect(QRectF(ox + c * cell, oy + r * cell, cell, cell), bg)

        # Render all layers in order
        for layer in self.preset.layers:
            if not getattr(layer, "visible", True):
                continue
            painter.save()
            painter.setOpacity(max(0.0, min(1.0, layer.opacity)))
            for (c, r), item in layer.items.items():
                if not (0 <= c < w and 0 <= r < h):
                    continue
                rect = QRectF(ox + c * cell, oy + r * cell, cell, cell)
                pix = None
                if self.asset_manager is not None and item.asset_id:
                    sheet = self.asset_manager.get_pixmap(item.asset_id)
                    if sheet is not None and not sheet.isNull():
                        if item.source_w > 0 and item.source_h > 0 and (
                            item.source_x + item.source_w <= sheet.width()
                            and item.source_y + item.source_h <= sheet.height()
                        ):
                            pix = sheet.copy(item.source_x, item.source_y, item.source_w, item.source_h)
                        else:
                            pix = sheet
                if pix is not None and not pix.isNull():
                    if item.rotation or item.flip_x or item.flip_y:
                        t = QTransform()
                        t.scale(-1.0 if item.flip_x else 1.0, -1.0 if item.flip_y else 1.0)
                        if item.rotation:
                            t.rotate(item.rotation)
                        pix = pix.transformed(t, Qt.TransformationMode.FastTransformation)
                    painter.drawPixmap(rect, pix, QRectF(pix.rect()))
                else:
                    painter.fillRect(rect, QColor(180, 40, 120, 170))
            painter.restore()

        # Subtle grid
        painter.setPen(QPen(QColor(255, 255, 255, 36), 1))
        for c in range(w + 1):
            x = ox + c * cell
            painter.drawLine(int(x), int(oy), int(x), int(oy + h * cell))
        for r in range(h + 1):
            y = oy + r * cell
            painter.drawLine(int(ox), int(y), int(ox + w * cell), int(y))

        # Anchor highlight
        ac, ar = self.preset.anchor
        anchor_rect = QRectF(ox + ac * cell + 1, oy + ar * cell + 1, cell - 2, cell - 2)
        from ..styles import get_canvas_theme_colors

        anchor_col = QColor(get_canvas_theme_colors().get("accent_hover", "#b7f38a"))
        painter.setPen(QPen(anchor_col, 2))
        painter.drawRect(anchor_rect)
        painter.end()

    def _apply_mouse(self, event: QMouseEvent) -> None:
        cell = self._pos_to_cell(event.position().x(), event.position().y())
        if cell is None:
            return
        c, r = cell
        if self.anchor_pick_mode or not self.editable:
            self.preset.set_anchor(c, r)
            self.anchor_changed.emit(c, r)
            self.update()
            return

        if not self.preset.layers:
            return
        layer = self.preset.layers[max(0, min(self.active_layer_idx, len(self.preset.layers) - 1))]
        if event.buttons() & Qt.MouseButton.RightButton:
            if (c, r) in layer.items:
                del layer.items[(c, r)]
                self.stamp_modified.emit()
                self.update()
        elif event.buttons() & Qt.MouseButton.LeftButton:
            template = self.get_paint_item() if self.get_paint_item else None
            if template is not None:
                clone = template.clone()
                clone.col = c
                clone.row = r
                layer.items[(c, r)] = clone
                self.stamp_modified.emit()
                self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._apply_mouse(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() & (Qt.MouseButton.LeftButton | Qt.MouseButton.RightButton):
            self._apply_mouse(event)


class SaveStampDialog(QDialog):
    """
    Compact creation dialog for saving a map selection OR tileset selection as a StampPreset.
    Supports layer capture modes (Active / Visible / All / Custom), folder, scope, anchor, tags, description.
    """

    def __init__(
        self,
        *,
        stamp_manager: StampManager,
        asset_manager: Any,
        initial_preset: Optional[StampPreset] = None,
        extract_callback: Optional[Callable[[str, List[str]], Optional[StampPreset]]] = None,
        available_layers: Optional[List[Tuple[str, str, bool]]] = None,  # (id, name, visible)
        allow_project_scope: bool = True,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(tr("stamp.dialog.create_title"))
        self.setMinimumWidth(460)
        self.stamp_manager = stamp_manager
        self.asset_manager = asset_manager
        self._extract_callback = extract_callback
        self._preset: Optional[StampPreset] = initial_preset.clone() if initial_preset else None

        root = QVBoxLayout(self)
        root.setSpacing(8)

        # Preview + Anchor presets
        preview_row = QHBoxLayout()
        dummy = self._preset or StampPreset(name="Stamp", width=1, height=1)
        self.preview_canvas = _InteractiveStampCanvas(dummy, asset_manager, editable=False, parent=self)
        self.preview_canvas.setFixedHeight(150)
        self.preview_canvas.anchor_changed.connect(self._on_anchor_changed)
        preview_row.addWidget(self.preview_canvas, 1)

        anchor_col = QVBoxLayout()
        self.lbl_dims = QLabel("", self)
        anchor_col.addWidget(self.lbl_dims)
        self.lbl_anchor = QLabel("", self)
        anchor_col.addWidget(self.lbl_anchor)
        for preset_key, label_key in (
            (ANCHOR_TOP_LEFT, "stamp.anchor.top_left"),
            (ANCHOR_CENTER, "stamp.anchor.center"),
            (ANCHOR_BOTTOM_LEFT, "stamp.anchor.bottom_left"),
            (ANCHOR_BOTTOM_RIGHT, "stamp.anchor.bottom_right"),
        ):
            btn = QPushButton(tr(label_key), self)
            btn.clicked.connect(lambda _ch=False, k=preset_key: self._apply_anchor_preset(k))
            anchor_col.addWidget(btn)
        anchor_col.addStretch(1)
        preview_row.addLayout(anchor_col)
        root.addLayout(preview_row)

        # Metadata form
        form = QFormLayout()
        self.edit_name = QLineEdit(dummy.name, self)
        self.edit_name.setPlaceholderText(tr("stamp.field.name_placeholder"))
        form.addRow(tr("stamp.field.name"), self.edit_name)

        self.cmb_folder = QComboBox(self)
        self.cmb_folder.setEditable(True)
        self.cmb_folder.addItem("")
        for f in stamp_manager.list_folders():
            self.cmb_folder.addItem(f)
        self.cmb_folder.setCurrentText(dummy.folder)
        form.addRow(tr("stamp.field.folder"), self.cmb_folder)

        self.cmb_scope = QComboBox(self)
        self.cmb_scope.addItem(tr("stamp.scope.global"), "global")
        if allow_project_scope:
            self.cmb_scope.addItem(tr("stamp.scope.project"), "project")
        form.addRow(tr("stamp.field.scope"), self.cmb_scope)

        self.edit_tags = QLineEdit(", ".join(dummy.tags), self)
        self.edit_tags.setPlaceholderText(tr("stamp.field.tags_placeholder"))
        form.addRow(tr("stamp.field.tags"), self.edit_tags)

        self.edit_desc = QLineEdit(dummy.description, self)
        self.edit_desc.setPlaceholderText(tr("stamp.field.description_placeholder"))
        form.addRow(tr("stamp.field.description"), self.edit_desc)
        root.addLayout(form)

        # Layer capture mode (only shown when creating from a multi-layer map selection)
        self._layer_checks: List[Tuple[str, QCheckBox]] = []
        self.cmb_layer_mode: Optional[QComboBox] = None
        if extract_callback is not None and available_layers:
            self.cmb_layer_mode = QComboBox(self)
            self.cmb_layer_mode.addItem(tr("stamp.layers.active"), "active")
            self.cmb_layer_mode.addItem(tr("stamp.layers.visible"), "visible")
            self.cmb_layer_mode.addItem(tr("stamp.layers.all"), "all")
            self.cmb_layer_mode.addItem(tr("stamp.layers.custom"), "custom")
            self.cmb_layer_mode.currentIndexChanged.connect(self._on_layer_mode_changed)
            form.addRow(tr("stamp.field.layers"), self.cmb_layer_mode)

            self._custom_layers_box = QWidget(self)
            cl_lay = QVBoxLayout(self._custom_layers_box)
            cl_lay.setContentsMargins(0, 0, 0, 0)
            cl_lay.setSpacing(2)
            for lid, lname, lvis in available_layers:
                cb = QCheckBox(lname, self._custom_layers_box)
                cb.setChecked(lvis)
                cb.toggled.connect(self._refresh_extracted_preset)
                cl_lay.addWidget(cb)
                self._layer_checks.append((lid, cb))
            self._custom_layers_box.setVisible(False)
            root.addWidget(self._custom_layers_box)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self._update_labels()

    def _on_layer_mode_changed(self) -> None:
        if self.cmb_layer_mode is None:
            return
        mode = self.cmb_layer_mode.currentData()
        self._custom_layers_box.setVisible(mode == "custom")
        self._refresh_extracted_preset()

    def _refresh_extracted_preset(self) -> None:
        if self._extract_callback is None or self.cmb_layer_mode is None:
            return
        mode = self.cmb_layer_mode.currentData()
        ids = [lid for lid, cb in self._layer_checks if cb.isChecked()]
        old_anchor = self._preset.anchor if self._preset else (0, 0)
        extracted = self._extract_callback(mode, ids)
        if extracted is not None:
            extracted.set_anchor(*old_anchor)
            self._preset = extracted
            self.preview_canvas.set_preset(extracted)
            self._update_labels()

    def _apply_anchor_preset(self, key: str) -> None:
        if self._preset is None:
            return
        self._preset.set_anchor_preset(key)
        self.preview_canvas.update()
        self._update_labels()

    def _on_anchor_changed(self, _c: int, _r: int) -> None:
        self._update_labels()

    def _update_labels(self) -> None:
        p = self._preset
        if not p:
            return
        self.lbl_dims.setText(
            tr("stamp.info.dims_layers", w=p.width, h=p.height, layers=p.layer_count)
        )
        self.lbl_anchor.setText(
            tr("stamp.info.anchor", x=p.anchor[0], y=p.anchor[1])
        )

    def build_preset(self) -> Optional[StampPreset]:
        if self._preset is None:
            return None
        p = self._preset.clone(preserve_id=False)
        p.name = self.edit_name.text().strip() or tr("stamp.default_name")
        p.folder = self.cmb_folder.currentText().strip().strip("/")
        p.scope = str(self.cmb_scope.currentData() or "global")
        p.tags = [t.strip() for t in self.edit_tags.text().split(",") if t.strip()]
        p.description = self.edit_desc.text().strip()
        p.update_asset_refs(self.asset_manager)
        return p


class StampEditorDialog(QDialog):
    """
    In-place visual Stamp Editor reusing AssetManager pixel-art rendering.
    Allows painting/erasing tiles, editing layers, resizing, anchor editing, metadata,
    Save, Save as New, and Cancel without modifying already-placed map tiles.
    """

    def __init__(
        self,
        preset: StampPreset,
        stamp_manager: StampManager,
        asset_manager: Any,
        get_paint_item: Optional[Callable[[], Optional[MapItem]]] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(tr("stamp.dialog.edit_title", name=preset.name))
        from ..dock_manager import configure_resizable_dialog
        configure_resizable_dialog(self)
        self.resize(680, 480)
        self.stamp_manager = stamp_manager
        self.asset_manager = asset_manager
        self._original_id = preset.id
        self.working = preset.clone(preserve_id=True)
        self.save_as_new_requested = False

        root = QVBoxLayout(self)
        top = QHBoxLayout()

        # Left: interactive pixel-art canvas + mode toggle
        left = QVBoxLayout()
        mode_row = QHBoxLayout()
        self.btn_mode_paint = QToolButton(self)
        self.btn_mode_paint.setText(tr("stamp.editor.mode_paint"))
        self.btn_mode_paint.setCheckable(True)
        self.btn_mode_paint.setChecked(True)
        self.btn_mode_anchor = QToolButton(self)
        self.btn_mode_anchor.setText(tr("stamp.editor.mode_anchor"))
        self.btn_mode_anchor.setCheckable(True)
        self.btn_mode_paint.clicked.connect(lambda: self._set_mode(False))
        self.btn_mode_anchor.clicked.connect(lambda: self._set_mode(True))
        mode_row.addWidget(self.btn_mode_paint)
        mode_row.addWidget(self.btn_mode_anchor)
        mode_row.addStretch(1)
        left.addLayout(mode_row)

        self.canvas = _InteractiveStampCanvas(
            self.working, asset_manager, editable=True, get_paint_item=get_paint_item, parent=self
        )
        self.canvas.anchor_changed.connect(lambda c, r: self.lbl_anchor.setText(tr("stamp.info.anchor", x=c, y=r)))
        left.addWidget(self.canvas, 1)

        hint = QLabel(tr("stamp.editor.hint"), self)
        hint.setWordWrap(True)
        left.addWidget(hint)
        top.addLayout(left, 2)

        # Right: metadata, size, layers
        right = QVBoxLayout()
        form = QFormLayout()
        self.edit_name = QLineEdit(self.working.name, self)
        form.addRow(tr("stamp.field.name"), self.edit_name)

        self.cmb_folder = QComboBox(self)
        self.cmb_folder.setEditable(True)
        self.cmb_folder.addItem("")
        for f in stamp_manager.list_folders():
            self.cmb_folder.addItem(f)
        self.cmb_folder.setCurrentText(self.working.folder)
        form.addRow(tr("stamp.field.folder"), self.cmb_folder)

        size_row = QHBoxLayout()
        self.spin_w = QSpinBox(self)
        self.spin_w.setRange(1, 64)
        self.spin_w.setValue(self.working.width)
        self.spin_h = QSpinBox(self)
        self.spin_h.setRange(1, 64)
        self.spin_h.setValue(self.working.height)
        self.spin_w.valueChanged.connect(self._on_size_changed)
        self.spin_h.valueChanged.connect(self._on_size_changed)
        size_row.addWidget(self.spin_w)
        size_row.addWidget(QLabel("×", self))
        size_row.addWidget(self.spin_h)
        form.addRow(tr("stamp.field.dimensions"), size_row)

        self.lbl_anchor = QLabel(
            tr("stamp.info.anchor", x=self.working.anchor[0], y=self.working.anchor[1]), self
        )
        form.addRow(tr("stamp.field.anchor"), self.lbl_anchor)

        self.spin_weight = QDoubleSpinBox(self)
        self.spin_weight.setRange(0.1, 20.0)
        self.spin_weight.setSingleStep(0.5)
        self.spin_weight.setValue(self.working.weight)
        form.addRow(tr("stamp.field.weight"), self.spin_weight)

        self.edit_tags = QLineEdit(", ".join(self.working.tags), self)
        form.addRow(tr("stamp.field.tags"), self.edit_tags)

        self.edit_desc = QTextEdit(self.working.description, self)
        self.edit_desc.setFixedHeight(48)
        form.addRow(tr("stamp.field.description"), self.edit_desc)
        right.addLayout(form)

        # Stamp layers editor
        right.addWidget(QLabel(tr("stamp.field.layers"), self))
        self.list_layers = QListWidget(self)
        self.list_layers.setFixedHeight(100)
        self.list_layers.currentRowChanged.connect(self._on_layer_selected)
        right.addWidget(self.list_layers)

        lbtn_row = QHBoxLayout()
        btn_add_l = QPushButton(tr("action.layer_add"), self)
        btn_add_l.clicked.connect(self._add_layer)
        btn_del_l = QPushButton(tr("action.layer_delete"), self)
        btn_del_l.clicked.connect(self._remove_layer)
        lbtn_row.addWidget(btn_add_l)
        lbtn_row.addWidget(btn_del_l)
        right.addLayout(lbtn_row)
        top.addLayout(right, 1)
        root.addLayout(top, 1)

        # Buttons: Save | Save as New | Cancel
        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_save_new = QPushButton(tr("stamp.editor.save_as_new"), self)
        btn_save_new.clicked.connect(self._save_as_new)
        btn_save = QPushButton(tr("action.save"), self)
        btn_save.setDefault(True)
        btn_save.clicked.connect(self._save_existing)
        btn_cancel = QPushButton(tr("action.cancel"), self)
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_save_new)
        btn_row.addWidget(btn_save)
        btn_row.addWidget(btn_cancel)
        root.addLayout(btn_row)

        self._refresh_layers()

    def _set_mode(self, anchor_mode: bool) -> None:
        self.canvas.anchor_pick_mode = anchor_mode
        self.btn_mode_paint.setChecked(not anchor_mode)
        self.btn_mode_anchor.setChecked(anchor_mode)

    def _on_size_changed(self) -> None:
        self.working.width = self.spin_w.value()
        self.working.height = self.spin_h.value()
        self.working.set_anchor(*self.working.anchor)
        self.lbl_anchor.setText(
            tr("stamp.info.anchor", x=self.working.anchor[0], y=self.working.anchor[1])
        )
        self.canvas.update()

    def _refresh_layers(self) -> None:
        self.list_layers.clear()
        for idx, layer in enumerate(self.working.layers):
            self.list_layers.addItem(f"{layer.name} ({len(layer.items)})")
        if self.working.layers:
            self.list_layers.setCurrentRow(min(self.canvas.active_layer_idx, len(self.working.layers) - 1))

    def _on_layer_selected(self, row: int) -> None:
        if 0 <= row < len(self.working.layers):
            self.canvas.active_layer_idx = row

    def _add_layer(self) -> None:
        idx = len(self.working.layers) + 1
        self.working.layers.append(StampLayerData(name=f"Layer {idx}", layer_type="tile"))
        self.canvas.active_layer_idx = len(self.working.layers) - 1
        self._refresh_layers()

    def _remove_layer(self) -> None:
        if len(self.working.layers) <= 1:
            return
        row = self.list_layers.currentRow()
        if 0 <= row < len(self.working.layers):
            self.working.layers.pop(row)
            self.canvas.active_layer_idx = max(0, row - 1)
            self._refresh_layers()
            self.canvas.update()

    def _sync_metadata(self) -> None:
        self.working.name = self.edit_name.text().strip() or self.working.name
        self.working.folder = self.cmb_folder.currentText().strip().strip("/")
        self.working.weight = self.spin_weight.value()
        self.working.tags = [t.strip() for t in self.edit_tags.text().split(",") if t.strip()]
        self.working.description = self.edit_desc.toPlainText().strip()
        # Prune out-of-bounds tiles after shrink
        for layer in self.working.layers:
            layer.items = {
                (c, r): it
                for (c, r), it in layer.items.items()
                if 0 <= c < self.working.width and 0 <= r < self.working.height
            }
        self.working.update_asset_refs(self.asset_manager)

    def _save_existing(self) -> None:
        self._sync_metadata()
        self.save_as_new_requested = False
        self.accept()

    def _save_as_new(self) -> None:
        self._sync_metadata()
        self.working = self.working.clone(preserve_id=False)
        self.save_as_new_requested = True
        self.accept()


class LayerMappingDialog(QDialog):
    """Maps source layers of a multi-layer stamp onto target map layers (Map / Create / Skip)."""

    def __init__(self, stamp: StampPreset, map_layers: List[Any], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle(tr("stamp.mapping.title", name=stamp.name))
        self.setMinimumWidth(460)
        self.stamp = stamp
        self._combos: Dict[int, QComboBox] = {}

        root = QVBoxLayout(self)
        info = QLabel(tr("stamp.mapping.description"), self)
        info.setWordWrap(True)
        root.addWidget(info)

        table = QTableWidget(len(stamp.layers), 2, self)
        table.setHorizontalHeaderLabels([tr("stamp.mapping.source_layer"), tr("stamp.mapping.target_action")])
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        table.verticalHeader().setVisible(False)

        for idx, slayer in enumerate(stamp.layers):
            label = slayer.name
            group_path = getattr(slayer, "group_path", "")
            if group_path:
                label = f"{group_path}/{label}"
            details = f"{label} ({slayer.layer_type}, {len(slayer.items)})"
            if not getattr(slayer, "visible", True):
                details += " " + tr("stamp.mapping.hidden_suffix")
            src_item = QTableWidgetItem(details)
            src_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            table.setItem(idx, 0, src_item)

            cmb = QComboBox(table)
            compatible = [l for l in map_layers if l.layer_type == slayer.layer_type]
            exact_idx = -1
            for l in compatible:
                cmb.addItem(tr("stamp.mapping.map_to", name=l.name), ("map", l.id))
                if l.name == slayer.name and exact_idx == -1:
                    exact_idx = cmb.count() - 1
            create_idx = cmb.count()
            cmb.addItem(tr("stamp.mapping.create_layer", name=slayer.name), ("create", None))
            cmb.addItem(tr("stamp.mapping.skip_layer"), ("skip", None))
            cmb.setCurrentIndex(exact_idx if exact_idx >= 0 else create_idx)
            table.setCellWidget(idx, 1, cmb)
            self._combos[idx] = cmb

        root.addWidget(table)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def get_mapping(self) -> Dict[int, Dict[str, Any]]:
        result: Dict[int, Dict[str, Any]] = {}
        for idx, cmb in self._combos.items():
            action, target_id = cmb.currentData()
            entry: Dict[str, Any] = {"action": action}
            if target_id is not None:
                entry["target_layer_id"] = target_id
            result[idx] = entry
        return result


class MissingTilesetRemapDialog(QDialog):
    """Allows rebinding missing tileset references on a stamp to existing loaded tilesets."""

    def __init__(
        self,
        stamp: StampPreset,
        missing_ids: List[str],
        available_assets: List[Any],
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(tr("stamp.remap.title", name=stamp.name))
        self.setMinimumWidth(420)
        self._combos: Dict[str, QComboBox] = {}

        root = QVBoxLayout(self)
        root.addWidget(QLabel(tr("stamp.remap.description"), self))
        form = QFormLayout()
        for old_id in missing_ids:
            ref_name = stamp.asset_refs.get(old_id, {}).get("name", old_id)
            cmb = QComboBox(self)
            cmb.addItem(tr("stamp.remap.keep_missing"), None)
            for asset in available_assets:
                cmb.addItem(f"{asset.name}", asset.id)
            form.addRow(f"{ref_name}:", cmb)
            self._combos[old_id] = cmb
        root.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def get_remapping(self) -> Dict[str, str]:
        return {
            old_id: cmb.currentData()
            for old_id, cmb in self._combos.items()
            if cmb.currentData()
        }


class CreateStampFromGroupDialog(QDialog):
    """Creates a reusable Stamp (prefab) from a layer group subtree."""

    def __init__(
        self,
        *,
        map_model: Any,
        group: Any,
        stamp_manager: StampManager,
        asset_manager: Any,
        allow_project_scope: bool = True,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.map_model = map_model
        self.group = group
        self.stamp_manager = stamp_manager
        self.asset_manager = asset_manager
        self.setWindowTitle(tr("stamp.from_group.title", name=getattr(group, "name", "")))
        self.setMinimumWidth(480)

        root = QVBoxLayout(self)
        root.setSpacing(8)

        top = QHBoxLayout()
        self.preview_label = QLabel(self)
        self.preview_label.setFixedSize(148, 148)
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setStyleSheet(
            "QLabel { background: rgba(127, 127, 127, 35); border-radius: 6px; }"
        )
        top.addWidget(self.preview_label)

        info_col = QVBoxLayout()
        self.lbl_info = QLabel(self)
        self.lbl_info.setWordWrap(True)
        info_col.addWidget(self.lbl_info)
        self.lbl_empty = QLabel(tr("stamp.from_group.empty"), self)
        self.lbl_empty.setWordWrap(True)
        info_col.addWidget(self.lbl_empty)
        info_col.addStretch(1)
        top.addLayout(info_col, 1)
        root.addLayout(top)

        form = QFormLayout()
        self.edit_name = QLineEdit(getattr(group, "name", ""), self)
        self.edit_name.setPlaceholderText(tr("stamp.field.name_placeholder"))
        self.edit_name.textChanged.connect(self._refresh_preview)
        form.addRow(tr("stamp.field.name"), self.edit_name)

        self.cmb_folder = QComboBox(self)
        self.cmb_folder.setEditable(True)
        self.cmb_folder.addItem("")
        for folder in stamp_manager.list_folders():
            self.cmb_folder.addItem(folder)
        if self.cmb_folder.lineEdit() is not None:
            self.cmb_folder.lineEdit().setPlaceholderText(
                tr("stamp.field.folder_placeholder")
            )
        form.addRow(tr("stamp.field.folder"), self.cmb_folder)

        self.cmb_scope = QComboBox(self)
        self.cmb_scope.addItem(tr("stamp.scope.global"), "global")
        if allow_project_scope:
            self.cmb_scope.addItem(tr("stamp.scope.project"), "project")
        form.addRow(tr("stamp.field.scope"), self.cmb_scope)

        self.combo_bounds = QComboBox(self)
        self.combo_bounds.addItem(tr("stamp.from_group.bounds_tight"), "tight")
        self.combo_bounds.addItem(tr("stamp.from_group.bounds_whole_map"), "whole_map")
        self.combo_bounds.currentIndexChanged.connect(self._refresh_preview)
        form.addRow(tr("stamp.from_group.bounds_label"), self.combo_bounds)

        self.combo_mode = QComboBox(self)
        self.combo_mode.addItem(tr("stamp.from_group.mode_layers"), "layers")
        self.combo_mode.addItem(tr("stamp.from_group.mode_flat"), "flat")
        self.combo_mode.currentIndexChanged.connect(self._refresh_preview)
        form.addRow(tr("stamp.from_group.mode_label"), self.combo_mode)

        self.chk_include_hidden = QCheckBox(tr("stamp.from_group.include_hidden"), self)
        self.chk_include_hidden.setChecked(False)
        self.chk_include_hidden.toggled.connect(self._refresh_preview)
        form.addRow("", self.chk_include_hidden)

        self.chk_keep_empty = QCheckBox(tr("stamp.from_group.keep_empty"), self)
        self.chk_keep_empty.setChecked(False)
        self.chk_keep_empty.toggled.connect(self._refresh_preview)
        form.addRow("", self.chk_keep_empty)

        root.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self._refresh_preview()

    def build_preset(self) -> Optional[StampPreset]:
        name = self.edit_name.text().strip() or getattr(self.group, "name", "") or tr("stamp.default_name")
        scope = str(self.cmb_scope.currentData() or "global")
        folder = self.cmb_folder.currentText().strip().strip("/")
        return build_stamp_from_group(
            self.map_model,
            self.group.id,
            name,
            folder=folder,
            scope=scope,
            tight_bounds=self.combo_bounds.currentData() == "tight",
            include_hidden=self.chk_include_hidden.isChecked(),
            keep_empty=self.chk_keep_empty.isChecked(),
            flatten=self.combo_mode.currentData() == "flat",
            asset_manager=self.asset_manager,
        )

    def _refresh_preview(self, *_args) -> None:
        preset = self.build_preset()
        if preset is None:
            self.preview_label.clear()
            self.lbl_info.setText("")
            self.lbl_empty.setVisible(True)
            return
        self.lbl_empty.setVisible(False)
        self.lbl_info.setText(
            tr(
                "stamp.info.dims_layers",
                w=preset.width,
                h=preset.height,
                layers=preset.layer_count,
            )
        )
        pm = StampManager.render_preset_thumbnail(preset, self.asset_manager, size=140)
        self.preview_label.setPixmap(pm)

    def accept(self) -> None:
        if self.build_preset() is None:
            QMessageBox.warning(
                self,
                tr("stamp.from_group.title", name=getattr(self.group, "name", "")),
                tr("stamp.from_group.empty"),
            )
            return
        super().accept()
