# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
from typing import Any, Optional, Tuple
from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QComboBox,
    QPushButton,
    QColorDialog,
    QWidget,
)
from PyQt6.QtGui import QColor

from ...models.project import Project
from ..widgets.switch_toggle import SwitchToggle
from ..icons import IconFactory
from ...core.localization import tr
from ...core.config_manager import (
    DEFAULT_MAP_TILE_PRESETS,
    DEFAULT_MAP_TILE_SIZE_MAX,
    DEFAULT_MAP_TILE_SIZE_MIN,
)


def _parse_tile_size_data(data: Any) -> Optional[Tuple[int, int]]:
    """Safely parses a combo item's tile-size payload.

    Accepts tuple/list pairs or strings such as ``"32x32"`` / ``"32×32"``
    (including surrounding whitespace). Returns None for invalid payloads so
    callers can fall back to the spin boxes instead of crashing.
    """
    if isinstance(data, (tuple, list)) and len(data) == 2:
        try:
            return int(data[0]), int(data[1])
        except (TypeError, ValueError):
            return None
    if not isinstance(data, str):
        return None
    cleaned = data.strip().lower().replace("×", "x").replace(" ", "")
    if "x" not in cleaned:
        return None
    pw_s, ph_s = cleaned.split("x", 1)
    try:
        return int(pw_s), int(ph_s)
    except ValueError:
        return None


class MapSettingsDialog(QDialog):
    """Dialog for editing map dimensions, tile size, and background."""

    def __init__(self, project: Project, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.project = project
        self.setWindowTitle(tr("dialog.map_settings.title"))
        self.resize(380, 320)

        self.current_bg = project.background_color

        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        form = QFormLayout()

        # Map Width (in tiles)
        self.spin_width = QSpinBox()
        self.spin_width.setRange(1, 2_147_483_647)
        self.spin_width.setValue(self.project.map_width)
        form.addRow(tr("dialog.map.width"), self.spin_width)

        # Map Height (in tiles)
        self.spin_height = QSpinBox()
        self.spin_height.setRange(1, 2_147_483_647)
        self.spin_height.setValue(self.project.map_height)
        form.addRow(tr("dialog.map.height"), self.spin_height)

        # Tile Size (px) — presets + Custom W×H (local to this map only)
        tile_size_container = QWidget(self)
        tile_size_v = QVBoxLayout(tile_size_container)
        tile_size_v.setContentsMargins(0, 0, 0, 0)
        tile_size_v.setSpacing(6)

        self.combo_tile_size = QComboBox(tile_size_container)
        for pw, ph in DEFAULT_MAP_TILE_PRESETS:
            self.combo_tile_size.addItem(f"{pw}×{ph}", f"{pw}x{ph}")
        self.combo_tile_size.addItem(tr("settings.tile_size_custom"), "custom")
        self.combo_tile_size.currentIndexChanged.connect(self._on_tile_size_combo_changed)
        tile_size_v.addWidget(self.combo_tile_size)

        self.custom_tile_widget = QWidget(tile_size_container)
        custom_row = QHBoxLayout(self.custom_tile_widget)
        custom_row.setContentsMargins(0, 0, 0, 0)
        custom_row.setSpacing(6)
        self.spin_tile_w = QSpinBox(self.custom_tile_widget)
        self.spin_tile_w.setRange(DEFAULT_MAP_TILE_SIZE_MIN, DEFAULT_MAP_TILE_SIZE_MAX)
        self.spin_tile_w.setSuffix(" px")
        self.spin_tile_h = QSpinBox(self.custom_tile_widget)
        self.spin_tile_h.setRange(DEFAULT_MAP_TILE_SIZE_MIN, DEFAULT_MAP_TILE_SIZE_MAX)
        self.spin_tile_h.setSuffix(" px")
        custom_row.addWidget(QLabel(tr("settings.tile_size_width"), self.custom_tile_widget))
        custom_row.addWidget(self.spin_tile_w)
        custom_row.addWidget(QLabel(tr("settings.tile_size_height"), self.custom_tile_widget))
        custom_row.addWidget(self.spin_tile_h)
        custom_row.addStretch()
        tile_size_v.addWidget(self.custom_tile_widget)

        cur_tw = int(getattr(self.project, "tile_width", self.project.tile_size))
        cur_th = int(getattr(self.project, "tile_height", self.project.tile_size))
        self.spin_tile_w.setValue(cur_tw)
        self.spin_tile_h.setValue(cur_th)
        preset_idx = self.combo_tile_size.findData(f"{cur_tw}x{cur_th}")
        if preset_idx >= 0:
            self.combo_tile_size.setCurrentIndex(preset_idx)
            self.custom_tile_widget.setVisible(False)
        else:
            custom_idx = self.combo_tile_size.findData("custom")
            self.combo_tile_size.setCurrentIndex(custom_idx if custom_idx >= 0 else 0)
            self.custom_tile_widget.setVisible(True)

        form.addRow(tr("dialog.map.tile_size"), tile_size_container)

        # Anchor for resizing
        self.combo_anchor = QComboBox()
        self.combo_anchor.addItems([
            tr("dialog.map.anchor.top_left"), tr("dialog.map.anchor.center"),
            tr("dialog.map.anchor.bottom_right"),
        ])
        form.addRow(tr("dialog.map.anchor"), self.combo_anchor)

        # Background color
        bg_layout = QHBoxLayout()
        self.btn_color = QPushButton(" " + tr("dialog.map.choose_color"))
        self.btn_color.setIcon(IconFactory.get_icon("palette", 14))
        self._update_color_btn()
        self.btn_color.clicked.connect(self._choose_color)
        bg_layout.addWidget(self.btn_color)
        form.addRow(tr("dialog.map.background"), bg_layout)

        # Transparent background toggle
        self.chk_transparent = SwitchToggle(tr("dialog.map.transparent"), checked=self.project.is_bg_transparent)
        form.addRow("", self.chk_transparent)

        layout.addLayout(form)
        layout.addStretch()

        # Action buttons
        btn_layout = QHBoxLayout()
        btn_cancel = QPushButton(f" {tr('dialog.map.cancel')}")
        btn_cancel.setIcon(IconFactory.get_icon("close", 14))
        btn_cancel.clicked.connect(self.reject)

        btn_save = QPushButton(f" {tr('dialog.map.save')}")
        btn_save.setIcon(IconFactory.get_icon("save", 16))
        btn_save.setProperty("class", "primary")
        btn_save.clicked.connect(self._save_settings)

        btn_layout.addWidget(btn_cancel)
        btn_layout.addWidget(btn_save)
        layout.addLayout(btn_layout)

    def _choose_color(self) -> None:
        initial = QColor(self.current_bg)
        color = QColorDialog.getColor(initial, self, tr("dialog.map.choose_bg"))
        if color.isValid():
            self.current_bg = color.name()
            self._update_color_btn()

    def _update_color_btn(self) -> None:
        self.btn_color.setStyleSheet(f"background-color: {self.current_bg}; color: #ffffff;")

    def _on_tile_size_combo_changed(self, _index: int) -> None:
        data = self.combo_tile_size.currentData()
        is_custom = data == "custom"
        self.custom_tile_widget.setVisible(is_custom)
        parsed = _parse_tile_size_data(data)
        if parsed is not None:
            self.spin_tile_w.setValue(parsed[0])
            self.spin_tile_h.setValue(parsed[1])

    def _selected_tile_dimensions(self) -> Tuple[int, int]:
        parsed = _parse_tile_size_data(self.combo_tile_size.currentData())
        if parsed is not None:
            return parsed
        return (self.spin_tile_w.value(), self.spin_tile_h.value())

    def _save_settings(self) -> None:
        new_w = self.spin_width.value()
        new_h = self.spin_height.value()
        new_tw, new_th = self._selected_tile_dimensions()

        anchors = ["top_left", "center", "bottom_right"]
        anchor_val = anchors[self.combo_anchor.currentIndex()]

        self.project.resize_map(new_w, new_h, anchor=anchor_val)
        self.project.tile_width = new_tw
        self.project.tile_height = new_th
        self.project.background_color = self.current_bg
        self.project.is_bg_transparent = self.chk_transparent.isChecked()
        self.accept()


class NewMapDialog(QDialog):
    """Dialog for creating a new map pre-filled with the global default map tile size.

    Manual overrides apply only to the newly created map and never mutate the
    global default tile size stored in ConfigManager.
    """

    def __init__(
        self,
        default_name: str,
        default_width: int = 30,
        default_height: int = 20,
        default_tile_width: int = 32,
        default_tile_height: int = 32,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(tr("map.new_title"))
        self.resize(380, 260)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.edit_name = QLineEdit(default_name, self)
        form.addRow(tr("dialog.new_map.name"), self.edit_name)

        self.spin_width = QSpinBox(self)
        self.spin_width.setRange(1, 2_147_483_647)
        self.spin_width.setValue(max(1, int(default_width)))
        form.addRow(tr("dialog.map.width"), self.spin_width)

        self.spin_height = QSpinBox(self)
        self.spin_height.setRange(1, 2_147_483_647)
        self.spin_height.setValue(max(1, int(default_height)))
        form.addRow(tr("dialog.map.height"), self.spin_height)

        tile_size_container = QWidget(self)
        tile_size_v = QVBoxLayout(tile_size_container)
        tile_size_v.setContentsMargins(0, 0, 0, 0)
        tile_size_v.setSpacing(6)

        self.combo_tile_size = QComboBox(tile_size_container)
        for pw, ph in DEFAULT_MAP_TILE_PRESETS:
            self.combo_tile_size.addItem(f"{pw}×{ph}", f"{pw}x{ph}")
        self.combo_tile_size.addItem(tr("settings.tile_size_custom"), "custom")
        self.combo_tile_size.currentIndexChanged.connect(self._on_tile_size_combo_changed)
        tile_size_v.addWidget(self.combo_tile_size)

        self.custom_tile_widget = QWidget(tile_size_container)
        custom_row = QHBoxLayout(self.custom_tile_widget)
        custom_row.setContentsMargins(0, 0, 0, 0)
        custom_row.setSpacing(6)
        self.spin_tile_w = QSpinBox(self.custom_tile_widget)
        self.spin_tile_w.setRange(DEFAULT_MAP_TILE_SIZE_MIN, DEFAULT_MAP_TILE_SIZE_MAX)
        self.spin_tile_w.setSuffix(" px")
        self.spin_tile_h = QSpinBox(self.custom_tile_widget)
        self.spin_tile_h.setRange(DEFAULT_MAP_TILE_SIZE_MIN, DEFAULT_MAP_TILE_SIZE_MAX)
        self.spin_tile_h.setSuffix(" px")
        custom_row.addWidget(QLabel(tr("settings.tile_size_width"), self.custom_tile_widget))
        custom_row.addWidget(self.spin_tile_w)
        custom_row.addWidget(QLabel(tr("settings.tile_size_height"), self.custom_tile_widget))
        custom_row.addWidget(self.spin_tile_h)
        custom_row.addStretch()
        tile_size_v.addWidget(self.custom_tile_widget)

        tw = max(DEFAULT_MAP_TILE_SIZE_MIN, min(DEFAULT_MAP_TILE_SIZE_MAX, int(default_tile_width)))
        th = max(DEFAULT_MAP_TILE_SIZE_MIN, min(DEFAULT_MAP_TILE_SIZE_MAX, int(default_tile_height)))
        self.spin_tile_w.setValue(tw)
        self.spin_tile_h.setValue(th)
        preset_idx = self.combo_tile_size.findData(f"{tw}x{th}")
        if preset_idx >= 0:
            self.combo_tile_size.setCurrentIndex(preset_idx)
            self.custom_tile_widget.setVisible(False)
        else:
            custom_idx = self.combo_tile_size.findData("custom")
            self.combo_tile_size.setCurrentIndex(custom_idx if custom_idx >= 0 else 0)
            self.custom_tile_widget.setVisible(True)

        form.addRow(tr("dialog.map.tile_size"), tile_size_container)

        layout.addLayout(form)
        layout.addStretch()

        btn_layout = QHBoxLayout()
        btn_cancel = QPushButton(f" {tr('dialog.map.cancel')}")
        btn_cancel.setIcon(IconFactory.get_icon("close", 14))
        btn_cancel.clicked.connect(self.reject)

        btn_create = QPushButton(f" {tr('dialog.new_map.create')}")
        btn_create.setIcon(IconFactory.get_icon("add", 16))
        btn_create.setProperty("class", "primary")
        btn_create.clicked.connect(self.accept)

        btn_layout.addWidget(btn_cancel)
        btn_layout.addWidget(btn_create)
        layout.addLayout(btn_layout)

    def _on_tile_size_combo_changed(self, _index: int) -> None:
        data = self.combo_tile_size.currentData()
        is_custom = data == "custom"
        self.custom_tile_widget.setVisible(is_custom)
        parsed = _parse_tile_size_data(data)
        if parsed is not None:
            self.spin_tile_w.setValue(parsed[0])
            self.spin_tile_h.setValue(parsed[1])

    def get_values(self) -> Tuple[str, int, int, int, int]:
        """Returns (name, map_width, map_height, tile_width, tile_height)."""
        parsed = _parse_tile_size_data(self.combo_tile_size.currentData())
        if parsed is not None:
            tw, th = parsed
        else:
            tw, th = self.spin_tile_w.value(), self.spin_tile_h.value()
        return (
            self.edit_name.text().strip(),
            self.spin_width.value(),
            self.spin_height.value(),
            tw,
            th,
        )
