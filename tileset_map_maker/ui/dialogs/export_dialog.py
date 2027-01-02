# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
from typing import Optional
from PyQt6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QLineEdit,
    QPushButton,
    QComboBox,
    QFileDialog,
    QMessageBox,
    QWidget,
    QLabel,
    QColorDialog,
)
from PyQt6.QtGui import QColor

from ...models.project import Project
from ...core.render_engine import RenderEngine
from ...core.project_io import ProjectIO
from ..widgets.switch_toggle import SwitchToggle
from ..icons import IconFactory
from ..theme_manager import contrast_ratio
from ...core.localization import tr


class ExportDialog(QDialog):
    """Dialog for configuring and executing high-resolution PNG exports."""

    def __init__(
        self,
        project: Project,
        render_engine: RenderEngine,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.project = project
        self.render_engine = render_engine
        self.setWindowTitle(tr("dialog.export.title"))
        self.resize(480, 380)

        self.custom_bg_hex = "#ffffff"
        self._default_dir = os.path.dirname(self.project.file_path) if self.project.file_path else os.getcwd()
        self._default_file = os.path.join(
            self._default_dir, f"{self.project.name.replace(' ', '_')}.png"
        )
        self._last_file_path = self._default_file

        self._init_ui()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        form = QFormLayout()

        # Destination file path (or output folder when exporting all maps)
        path_layout = QHBoxLayout()
        self.txt_path = QLineEdit()
        self.txt_path.setText(self._default_file)
        path_layout.addWidget(self.txt_path)

        btn_browse = QPushButton(" " + tr("button.browse"))
        btn_browse.setIcon(IconFactory.get_icon("folder-open", 14))
        btn_browse.clicked.connect(self._browse_path)
        path_layout.addWidget(btn_browse)
        self.lbl_path = QLabel(tr("dialog.export.path"))
        form.addRow(self.lbl_path, path_layout)

        # Scale Factor (for retro games: 1x, 2x, 4x, etc.)
        self.combo_scale = QComboBox()
        self.combo_scale.addItems([
            tr("dialog.export.scale_1"), tr("dialog.export.scale_2"),
            tr("dialog.export.scale_4"), tr("dialog.export.scale_8"),
        ])
        form.addRow(tr("dialog.export.scale"), self.combo_scale)

        self.combo_scope = QComboBox()
        self.combo_scope.addItem(tr("dialog.export.scope_active"))
        self.combo_scope.addItem(tr("dialog.export.scope_all"))
        self.combo_scope.currentIndexChanged.connect(self._on_scope_changed)
        form.addRow(tr("dialog.export.scope_label"), self.combo_scope)

        # Export area
        self.combo_area = QComboBox()
        self.combo_area.addItems([
            tr("dialog.export.area_full"),
            tr("dialog.export.area_crop"),
        ])
        form.addRow(tr("dialog.export.area_label"), self.combo_area)

        # Layers selection
        self.combo_layers = QComboBox()
        self.combo_layers.addItem(tr("dialog.export.layers_all"))
        for layer in self.project.layers:
            self.combo_layers.addItem(
                tr("dialog.export.layer_only", name=layer.name), layer.id
            )
        form.addRow(tr("dialog.export.layers_label"), self.combo_layers)

        # Transparency option
        self.chk_transparent = SwitchToggle(tr("dialog.export.transparent"), checked=True)
        self.chk_transparent.toggled.connect(self._on_transparent_toggled)
        form.addRow("", self.chk_transparent)

        # Custom Background Color
        self.btn_bg_col = QPushButton(f" {tr('dialog.export.choose_bg')}")
        self.btn_bg_col.setIcon(IconFactory.get_icon("palette", 14))
        self.btn_bg_col.setEnabled(False)
        self.btn_bg_col.clicked.connect(self._choose_bg_color)
        form.addRow(tr("dialog.export.bg_label"), self.btn_bg_col)

        layout.addLayout(form)

        # Info summary
        w_px, h_px = self.render_engine.get_map_dimensions_px(self.project)
        self.lbl_info = QLabel(
            tr(
                "dialog.export.info",
                cols=self.project.map_width,
                rows=self.project.map_height,
                width=w_px,
                height=h_px,
                tile_size=f"{self.project.tile_width}×{self.project.tile_height}",
            )
        )
        self.lbl_info.setProperty("infoText", True)
        layout.addWidget(self.lbl_info)

        layout.addStretch()

        # Action buttons
        btn_layout = QHBoxLayout()
        btn_cancel = QPushButton(f" {tr('dialog.map.cancel')}")
        btn_cancel.setIcon(IconFactory.get_icon("close", 14))
        btn_cancel.clicked.connect(self.reject)

        btn_export = QPushButton(f" {tr('dialog.export.action')}")
        btn_export.setIcon(IconFactory.get_icon("export", 16))
        btn_export.setProperty("class", "primary")
        btn_export.clicked.connect(self._do_export)

        btn_layout.addWidget(btn_cancel)
        btn_layout.addWidget(btn_export)
        layout.addLayout(btn_layout)

    def _is_all_maps_scope(self) -> bool:
        return self.combo_scope.currentIndex() == 1

    def _on_scope_changed(self, index: int) -> None:
        current = self.txt_path.text().strip()
        if index == 1:
            if current and current.lower().endswith(".png"):
                self._last_file_path = current
                current = os.path.dirname(current) or "."
            elif not current:
                current = self._default_dir
            self.lbl_path.setText(tr("dialog.export.path_directory"))
            self.txt_path.setText(current)
        else:
            self.lbl_path.setText(tr("dialog.export.path"))
            if not current or os.path.isdir(current):
                base = os.path.basename(self._last_file_path) or f"{self.project.name.replace(' ', '_')}.png"
                current = os.path.join(current or self._default_dir, base)
            elif not current.lower().endswith(".png"):
                current += ".png"
            self._last_file_path = current
            self.txt_path.setText(current)

    def _browse_path(self) -> None:
        if self._is_all_maps_scope():
            directory = QFileDialog.getExistingDirectory(
                self,
                tr("dialog.export.browse_dir_title"),
                self.txt_path.text().strip() or self._default_dir,
            )
            if directory:
                self.txt_path.setText(directory)
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("dialog.export.browse_title"),
            self.txt_path.text(),
            tr("dialog.export.png_filter"),
        )
        if path:
            if not path.lower().endswith(".png"):
                path += ".png"
            self._last_file_path = path
            self.txt_path.setText(path)

    def _on_transparent_toggled(self, checked: bool) -> None:
        self.btn_bg_col.setEnabled(not checked)

    def _choose_bg_color(self) -> None:
        color = QColorDialog.getColor(
            QColor(self.custom_bg_hex), self, tr("dialog.export.choose_bg")
        )
        if color.isValid():
            self.custom_bg_hex = color.name()
            text_color = (
                "#ffffff"
                if contrast_ratio("#ffffff", self.custom_bg_hex)
                >= contrast_ratio("#000000", self.custom_bg_hex)
                else "#000000"
            )
            self.btn_bg_col.setStyleSheet(
                f"background-color: {self.custom_bg_hex}; color: {text_color};"
            )

    def _do_export(self) -> None:
        out_path = self.txt_path.text().strip()
        if not out_path:
            QMessageBox.warning(
                self,
                tr("dialog.export.error_title"),
                tr("dialog.export.invalid_path"),
            )
            return
        missing_assets = ProjectIO.validate_project_assets(
            self.project, self.render_engine.asset_manager
        )
        if missing_assets:
            answer = QMessageBox.question(
                self,
                tr("dialog.export.error_title"),
                tr("dialog.export.missing_assets_confirm", assets="\n".join(missing_assets[:10])),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        scales = [1.0, 2.0, 4.0, 8.0]
        scale = scales[self.combo_scale.currentIndex()]
        crop = self.combo_area.currentIndex() == 1
        trans = self.chk_transparent.isChecked()

        only_layers = None
        if self.combo_layers.currentIndex() > 0:
            lid = self.combo_layers.currentData()
            if lid:
                only_layers = [lid]

        export_options = {
            "transparent_bg": trans,
            "custom_bg_color": None if trans else self.custom_bg_hex,
            "only_layer_ids": only_layers,
            "crop_to_content": crop,
            "scale": scale,
        }
        export_all = self._is_all_maps_scope()
        if export_all:
            output_dir = out_path
            if out_path.lower().endswith(".png"):
                output_dir = os.path.dirname(out_path) or "."
            ok = ProjectIO.export_maps_png(
                project=self.project,
                render_engine=self.render_engine,
                output_dir=output_dir,
                **export_options,
            )
            success_path = output_dir
        else:
            if not out_path.lower().endswith(".png"):
                out_path += ".png"
                self.txt_path.setText(out_path)
            ok = ProjectIO.export_png(
                project=self.project,
                render_engine=self.render_engine,
                file_path=out_path,
                **export_options,
            )
            success_path = out_path

        if ok:
            QMessageBox.information(
                self,
                tr("dialog.export.success_title"),
                tr(
                    "dialog.export.success_all" if export_all else "dialog.export.success",
                    path=success_path,
                ),
            )
            self.accept()
        else:
            QMessageBox.critical(
                self,
                tr("dialog.export.error_title"),
                tr("dialog.export.failure"),
            )


class TmxExportScopeDialog(QDialog):
    """Dialog for choosing whether TMX export covers the active map or all maps."""

    SCOPE_ACTIVE = "active"
    SCOPE_ALL = "all"

    def __init__(
        self,
        project: Project,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.project = project
        self.selected_scope: Optional[str] = None
        self.setWindowTitle(tr("dialog.tmx.export_title"))
        self.resize(460, 240)

        layout = QVBoxLayout(self)
        self.lbl_info = QLabel(
            tr(
                "dialog.tmx.scope_info",
                project=project.name,
                count=len(project.maps),
            )
        )
        self.lbl_info.setWordWrap(True)
        layout.addWidget(self.lbl_info)

        self.lbl_hint = QLabel(tr("dialog.tmx.scope_hint"))
        self.lbl_hint.setWordWrap(True)
        self.lbl_hint.setProperty("infoText", True)
        layout.addWidget(self.lbl_hint)

        layout.addStretch()

        active_name = project.get_active_map().name
        self.btn_active = QPushButton(
            " " + tr("dialog.tmx.scope_active", name=active_name)
        )
        self.btn_active.setIcon(IconFactory.get_icon("export", 14))
        self.btn_active.clicked.connect(
            lambda: self._choose(self.SCOPE_ACTIVE)
        )
        layout.addWidget(self.btn_active)

        self.btn_all = QPushButton(" " + tr("dialog.tmx.scope_all"))
        self.btn_all.setIcon(IconFactory.get_icon("export", 16))
        self.btn_all.setProperty("class", "primary")
        self.btn_all.clicked.connect(lambda: self._choose(self.SCOPE_ALL))
        layout.addWidget(self.btn_all)

        self.btn_cancel = QPushButton(" " + tr("dialog.map.cancel"))
        self.btn_cancel.setIcon(IconFactory.get_icon("close", 14))
        self.btn_cancel.clicked.connect(self.reject)
        layout.addWidget(self.btn_cancel)

    def _choose(self, scope: str) -> None:
        self.selected_scope = scope
        self.accept()
