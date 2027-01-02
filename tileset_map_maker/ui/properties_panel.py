# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
from typing import Optional, Any
from PyQt6.QtCore import Qt, QRect
from PyQt6.QtGui import QPixmap, QPainter, QColor
from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QLabel,
    QGroupBox,
    QScrollArea,
    QFrame,
    QLineEdit,
    QDoubleSpinBox,
    QToolButton,
    QApplication,
    QSizePolicy,
)
from PyQt6.QtCore import pyqtSignal
from ..models.project import Project
from ..models.layer import MapItem
from ..models.asset import Asset, AssetType, SelectedSubTile
from ..core.asset_manager import AssetManager
from ..core.localization import tr, get_localization
from .styles import get_canvas_theme_colors


class _CollapsibleSection(QWidget):
    """Compact collapsible section with toggle header for Properties inspector."""

    def __init__(self, title: str = "", expanded: bool = True, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._expanded = expanded
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(2)

        self.btn_header = QToolButton(self)
        self.btn_header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_header.setArrowType(
            Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow
        )
        self.btn_header.setText(title)
        self.btn_header.setCheckable(True)
        self.btn_header.setChecked(expanded)
        self.btn_header.setProperty("collapsibleHeader", True)
        self.btn_header.setStyleSheet("")
        self.btn_header.toggled.connect(self._on_toggled)
        root.addWidget(self.btn_header)

        self.body = QFrame(self)
        self.body.setVisible(expanded)
        root.addWidget(self.body)

    def setTitle(self, title: str) -> None:
        self.btn_header.setText(title)

    def title(self) -> str:
        return self.btn_header.text()

    def _on_toggled(self, checked: bool) -> None:
        self._expanded = checked
        self.btn_header.setArrowType(
            Qt.ArrowType.DownArrow if checked else Qt.ArrowType.RightArrow
        )
        self.body.setVisible(checked)


def create_checkerboard_preview(
    pixmap: Optional[QPixmap],
    target_w: int = 84,
    target_h: int = 84,
    cell_size: int = 8,
) -> QPixmap:
    """
    Renders a crisp preview pixmap with a theme-aware checkerboard background
    (transparency pattern) and nearest-neighbor scaling for pixel art.
    """
    app = QApplication.instance()
    theme_idx = int(app.property("theme_index") or 0) if app else 0
    colors = get_canvas_theme_colors(theme_idx)
    out = QPixmap(target_w, target_h)
    out.fill(QColor(colors.get("checker_b", "#18181b")))
    p = QPainter(out)

    c1 = QColor(colors.get("checker_a", "#222226"))
    c2 = QColor(colors.get("checker_b", "#18181c"))
    for y in range(0, target_h, cell_size):
        for x in range(0, target_w, cell_size):
            p.fillRect(
                x,
                y,
                cell_size,
                cell_size,
                c1 if ((x // cell_size + y // cell_size) % 2 == 0) else c2,
            )

    if pixmap and not pixmap.isNull():
        max_draw_w = max(1, target_w - 8)
        max_draw_h = max(1, target_h - 8)
        scaled = pixmap.scaled(
            max_draw_w,
            max_draw_h,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )
        ox = (target_w - scaled.width()) // 2
        oy = (target_h - scaled.height()) // 2
        p.drawPixmap(ox, oy, scaled)

        p.setPen(QColor(colors.get("selection_border", "#9be36a")))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(ox - 1, oy - 1, scaled.width() + 1, scaled.height() + 1)
    else:
        p.setPen(QColor("#71717a"))
        p.drawText(QRect(0, 0, target_w, target_h), Qt.AlignmentFlag.AlignCenter, tr("properties.no_preview"))

    p.end()
    return out


class PropertiesPanel(QWidget):
    """
    Inspector / Properties dock displaying live parameters of active map,
    active layer, and selected tile/object with an interactive visual preview.
    """

    def __init__(
        self,
        project: Project,
        asset_manager: Optional[AssetManager] = None,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.project = project
        self.asset_manager = asset_manager
        self.selected_item: Optional[Any] = None

        self._init_ui()
        get_localization().languageChanged.connect(self._retranslate)
        self._retranslate()
        self.refresh()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        container = QWidget()
        container.setMinimumWidth(0)
        container.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.MinimumExpanding
        )
        c_layout = QVBoxLayout(container)
        c_layout.setContentsMargins(0, 0, 0, 0)
        c_layout.setSpacing(8)

        # 1. Map Properties (Collapsible)
        self.grp_map = _CollapsibleSection(expanded=True)
        self.form_map = QFormLayout(self.grp_map.body)
        self.form_map.setContentsMargins(10, 2, 4, 4)
        self.form_map.setSpacing(4)
        self.lbl_map_name = QLabel()
        self.lbl_map_dim = QLabel()
        self.lbl_tile_dim = QLabel()
        self.lbl_layers_cnt = QLabel()
        for lbl in (self.lbl_map_name, self.lbl_map_dim, self.lbl_tile_dim, self.lbl_layers_cnt):
            lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            lbl.setWordWrap(True)
        self.form_map.addRow(tr("properties.name"), self.lbl_map_name)
        self.form_map.addRow(tr("properties.map_dimensions"), self.lbl_map_dim)
        self.form_map.addRow(tr("properties.tile_size"), self.lbl_tile_dim)
        self.form_map.addRow(tr("properties.layer_count"), self.lbl_layers_cnt)
        c_layout.addWidget(self.grp_map)

        # 2. Active Layer Properties (Collapsible)
        self.grp_layer = _CollapsibleSection(expanded=True)
        self.form_layer = QFormLayout(self.grp_layer.body)
        self.form_layer.setContentsMargins(10, 2, 4, 4)
        self.form_layer.setSpacing(4)
        self.lbl_layer_name = QLabel()
        self.lbl_layer_status = QLabel()
        self.lbl_layer_opacity = QLabel()
        for lbl in (self.lbl_layer_name, self.lbl_layer_status, self.lbl_layer_opacity):
            lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            lbl.setWordWrap(True)
        self.form_layer.addRow(tr("properties.name"), self.lbl_layer_name)
        self.form_layer.addRow(tr("properties.status"), self.lbl_layer_status)
        self.form_layer.addRow(tr("properties.opacity"), self.lbl_layer_opacity)
        c_layout.addWidget(self.grp_layer)

        # 3. Selection Properties & Compact Sliced Preview (Collapsible)
        self.grp_sel = _CollapsibleSection(expanded=True)
        v_sel_layout = QVBoxLayout(self.grp_sel.body)
        v_sel_layout.setContentsMargins(10, 2, 4, 4)
        v_sel_layout.setSpacing(4)

        # Compact Visual Thumbnail Container
        preview_container = QFrame()
        pc_layout = QHBoxLayout(preview_container)
        pc_layout.setContentsMargins(2, 2, 2, 2)
        pc_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.lbl_preview_img = QLabel()
        self.lbl_preview_img.setFixedSize(84, 84)
        self.lbl_preview_img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pc_layout.addWidget(self.lbl_preview_img)
        v_sel_layout.addWidget(preview_container)

        self.form_sel = QFormLayout()
        self.form_sel.setContentsMargins(0, 0, 0, 0)
        self.lbl_sel_type = QLabel()
        self.lbl_sel_name = QLabel("-")
        self.lbl_sel_pos = QLabel("-")
        self.lbl_sel_size = QLabel("-")
        self.form_sel.addRow(tr("properties.type"), self.lbl_sel_type)
        self.form_sel.addRow(tr("properties.asset"), self.lbl_sel_name)
        self.form_sel.addRow(tr("properties.source_position"), self.lbl_sel_pos)
        self.form_sel.addRow(tr("properties.source_size"), self.lbl_sel_size)
        self.txt_object_type = QLineEdit()
        self.txt_interaction = QLineEdit()
        self.txt_object_type.setMinimumWidth(0)
        self.txt_interaction.setMinimumWidth(0)
        self.spin_interaction_radius = QDoubleSpinBox()
        self.spin_interaction_radius.setMinimumWidth(0)
        self.spin_interaction_radius.setRange(0.0, 10000.0)
        self.spin_interaction_radius.setSuffix(" px")
        self.txt_object_properties = QLineEdit()
        self.txt_object_properties.setMinimumWidth(0)
        self.txt_object_properties.setPlaceholderText(
            "hp=100:integer, name=Goblin:string"
        )
        for label_key, field in (
            ("properties.object_type", self.txt_object_type),
            ("properties.interaction", self.txt_interaction),
            ("properties.radius", self.spin_interaction_radius),
            ("properties.custom_properties", self.txt_object_properties),
        ):
            self.form_sel.addRow(tr(label_key), field)
        self.txt_object_type.editingFinished.connect(self._save_object_properties)
        self.txt_interaction.editingFinished.connect(self._save_object_properties)
        self.spin_interaction_radius.editingFinished.connect(
            self._save_object_properties
        )
        self.txt_object_properties.editingFinished.connect(
            self._save_object_properties
        )
        v_sel_layout.addLayout(self.form_sel)

        c_layout.addWidget(self.grp_sel)

        c_layout.addStretch()
        scroll.setWidget(container)
        layout.addWidget(scroll)

    def set_project(self, project: Project) -> None:
        self.project = project
        self.refresh()

    def set_selected_item(self, item: Any) -> None:
        self.selected_item = item
        self.refresh()

    def _retranslate(self, *_args) -> None:
        self.grp_map.setTitle(tr("properties.map_title"))
        self.grp_layer.setTitle(tr("properties.layer_title"))
        self.grp_sel.setTitle(tr("properties.selection_title"))
        for form, fields, keys in (
            (
                self.form_map,
                (self.lbl_map_name, self.lbl_map_dim, self.lbl_tile_dim, self.lbl_layers_cnt),
                ("properties.name", "properties.map_dimensions", "properties.tile_size", "properties.layer_count"),
            ),
            (
                self.form_layer,
                (self.lbl_layer_name, self.lbl_layer_status, self.lbl_layer_opacity),
                ("properties.name", "properties.status", "properties.opacity"),
            ),
            (
                self.form_sel,
                (
                    self.lbl_sel_type,
                    self.lbl_sel_name,
                    self.lbl_sel_pos,
                    self.lbl_sel_size,
                    self.txt_object_type,
                    self.txt_interaction,
                    self.spin_interaction_radius,
                    self.txt_object_properties,
                ),
                (
                    "properties.type",
                    "properties.asset",
                    "properties.source_position",
                    "properties.source_size",
                    "properties.object_type",
                    "properties.interaction",
                    "properties.radius",
                    "properties.custom_properties",
                ),
            ),
        ):
            for field, key in zip(fields, keys):
                label = form.labelForField(field)
                if label is not None:
                    label.setText(tr(key))
        self.refresh()

    def refresh(self) -> None:
        active_map = self.project.get_active_map()
        self.lbl_map_name.setText(active_map.name)
        self.lbl_map_dim.setText(
            f"{active_map.map_width} × {active_map.map_height} {tr('properties.cells')}"
        )
        self.lbl_tile_dim.setText(
            f"{active_map.tile_width} × {active_map.tile_height} px"
        )
        self.lbl_layers_cnt.setText(f"{len(active_map.layers)} {tr('properties.layers')}")

        layer = active_map.get_active_layer()
        if layer:
            self.lbl_layer_name.setText(layer.name)
            vis = tr("properties.visible") if layer.visible else tr("properties.hidden")
            lock = tr("properties.locked") if layer.locked else tr("properties.editable")
            self.lbl_layer_status.setText(f"{vis}, {lock}")
            self.lbl_layer_opacity.setText(f"{int(layer.opacity * 100)}%")
        else:
            self.lbl_layer_name.setText(tr("properties.none"))
            self.lbl_layer_status.setText("-")
            self.lbl_layer_opacity.setText("-")

        # Update preview pixmap and text labels
        sub_pixmap: Optional[QPixmap] = None

        if isinstance(self.selected_item, SelectedSubTile):
            sub = self.selected_item
            name_prefix = f"{sub.asset_name} – " if getattr(sub, "asset_name", None) else ""
            if sub.is_multi_tile():
                self.lbl_sel_type.setText(tr("properties.tileset_block"))
                self.lbl_sel_name.setText(
                    f"{name_prefix}{sub.cols_count} × {sub.rows_count} {tr('properties.tiles')}"
                )
            else:
                self.lbl_sel_type.setText(tr("properties.single_tile"))
                self.lbl_sel_name.setText(
                    f"{name_prefix}{tr('properties.cell', col=sub.col, row=sub.row)}"
                )
            self.lbl_sel_pos.setText(f"X: {sub.sub_x} px, Y: {sub.sub_y} px")
            self.lbl_sel_size.setText(f"{sub.sub_w} × {sub.sub_h} px")

            # Extract exact slice from AssetManager
            if self.asset_manager:
                full_pix = self.asset_manager.get_pixmap(sub.asset_id)
                if full_pix and not full_pix.isNull():
                    sub_pixmap = full_pix.copy(sub.sub_x, sub.sub_y, sub.sub_w, sub.sub_h)

        elif isinstance(self.selected_item, Asset):
            asset = self.selected_item
            is_ts = (asset.asset_type == AssetType.TILESET)
            self.lbl_sel_type.setText(
                tr("properties.tileset_sheet") if is_ts else tr("properties.png_object")
            )
            self.lbl_sel_name.setText(asset.name)
            self.lbl_sel_pos.setText("0, 0")
            self.lbl_sel_size.setText(f"{asset.width} × {asset.height} px")

            if self.asset_manager:
                sub_pixmap = self.asset_manager.get_pixmap(asset.id)
        elif isinstance(self.selected_item, MapItem):
            obj = self.selected_item
            self.lbl_sel_type.setText(obj.object_type or tr("properties.object_default"))
            self.lbl_sel_name.setText(obj.id)
            self.lbl_sel_pos.setText(
                f"X: {obj.free_x if obj.free_x is not None else obj.col}, "
                f"Y: {obj.free_y if obj.free_y is not None else obj.row}"
            )
            self.lbl_sel_size.setText(
                f"{obj.dest_w * abs(obj.scale_x):.1f} × "
                f"{obj.dest_h * abs(obj.scale_y):.1f}"
            )
            self.txt_object_type.setText(obj.object_type)
            self.txt_interaction.setText(obj.interaction_label)
            self.spin_interaction_radius.setValue(obj.interaction_radius)
            self.txt_object_properties.setText(
                self._format_properties(obj.properties, obj.property_types)
            )
        else:
            self.lbl_sel_type.setText(tr("properties.no_selection"))
            self.lbl_sel_name.setText("-")
            self.lbl_sel_pos.setText("-")
            self.lbl_sel_size.setText("-")

        preview_pix = create_checkerboard_preview(sub_pixmap, 120, 120)
        self.lbl_preview_img.setPixmap(preview_pix)
        is_object = isinstance(self.selected_item, MapItem)
        for field in (
            self.txt_object_type,
            self.txt_interaction,
            self.spin_interaction_radius,
            self.txt_object_properties,
        ):
            field.setEnabled(is_object)

    @staticmethod
    def _format_properties(
        properties: dict, property_types: dict
    ) -> str:
        return ", ".join(
            f"{key}={value}:{property_types.get(key, 'string')}"
            for key, value in properties.items()
        )

    def _save_object_properties(self) -> None:
        if not isinstance(self.selected_item, MapItem):
            return
        obj = self.selected_item
        obj.object_type = self.txt_object_type.text().strip()
        obj.interaction_label = self.txt_interaction.text().strip()
        obj.interaction_radius = self.spin_interaction_radius.value()
        properties = {}
        property_types = {}
        for entry in self.txt_object_properties.text().split(","):
            entry = entry.strip()
            if not entry or "=" not in entry:
                continue
            name, raw_value = entry.split("=", 1)
            value_text = raw_value.strip()
            property_type = "string"
            if ":" in value_text:
                value_text, property_type = value_text.rsplit(":", 1)
                property_type = property_type.strip().lower()
            try:
                if property_type == "integer":
                    value = int(value_text)
                elif property_type == "float":
                    value = float(value_text)
                elif property_type == "boolean":
                    value = value_text.casefold() in ("true", "1", "yes")
                else:
                    property_type = "string"
                    value = value_text
            except ValueError:
                property_type = "string"
                value = value_text
            properties[name.strip()] = value
            property_types[name.strip()] = property_type
        obj.properties = properties
        obj.property_types = property_types
        self.project.is_modified = True
        self.object_changed.emit()
    object_changed = pyqtSignal()
