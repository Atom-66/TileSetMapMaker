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
    QSpinBox,
)

from ...models.project import Project
from ...core.render_engine import RenderEngine
from ...core.project_io import ProjectIO
from ..widgets.switch_toggle import SwitchToggle
from ..icons import IconFactory
from ...core.localization import tr


FORMAT_GIF = "gif"
FORMAT_APNG = "apng"


class AnimatedExportDialog(QDialog):
    """Dialog for exporting the active map as a multi-frame GIF or APNG file."""

    SCALES = (1.0, 2.0, 4.0, 8.0)
    SPEEDS = (0.25, 0.5, 1.0, 2.0, 4.0)

    def __init__(
        self,
        project: Project,
        render_engine: RenderEngine,
        export_format: str = FORMAT_GIF,
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.project = project
        self.render_engine = render_engine
        self.export_format = (
            FORMAT_APNG if str(export_format).lower() == FORMAT_APNG else FORMAT_GIF
        )
        title_key = (
            "dialog.animated_export.title_apng"
            if self.export_format == FORMAT_APNG
            else "dialog.animated_export.title_gif"
        )
        self.setWindowTitle(tr(title_key))
        self.resize(520, 420)
        self._init_ui()

    def _extension(self) -> str:
        return ".apng" if self.export_format == FORMAT_APNG else ".gif"

    def _with_extension(self, path: str) -> str:
        if not path.lower().endswith(self._extension()):
            path += self._extension()
        return path

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        form = QFormLayout()

        path_layout = QHBoxLayout()
        self.txt_path = QLineEdit()
        default_dir = (
            os.path.dirname(self.project.file_path)
            if self.project.file_path
            else os.getcwd()
        )
        default_file = os.path.join(
            default_dir,
            f"{self.project.name.replace(' ', '_')}{self._extension()}",
        )
        self.txt_path.setText(default_file)
        path_layout.addWidget(self.txt_path)

        btn_browse = QPushButton(" " + tr("button.browse"))
        btn_browse.setIcon(IconFactory.get_icon("folder-open", 14))
        btn_browse.clicked.connect(self._browse_path)
        path_layout.addWidget(btn_browse)
        form.addRow(tr("dialog.animated_export.path"), path_layout)

        self.combo_scale = QComboBox()
        self.combo_scale.addItems([
            tr("dialog.export.scale_1"),
            tr("dialog.export.scale_2"),
            tr("dialog.export.scale_4"),
            tr("dialog.export.scale_8"),
        ])
        form.addRow(tr("dialog.animated_export.scale"), self.combo_scale)

        self.spin_frames = QSpinBox()
        self.spin_frames.setRange(0, 9999)
        self.spin_frames.setValue(0)
        self.spin_frames.setSpecialValueText(tr("dialog.animated_export.frames_auto"))
        form.addRow(tr("dialog.animated_export.frames_label"), self.spin_frames)

        self.combo_speed = QComboBox()
        for speed in self.SPEEDS:
            self.combo_speed.addItem(f"{speed:g}×", speed)
        self.combo_speed.setCurrentIndex(self.SPEEDS.index(1.0))
        form.addRow(tr("dialog.animated_export.speed"), self.combo_speed)

        self.combo_area = QComboBox()
        self.combo_area.addItems([
            tr("dialog.export.area_full"),
            tr("dialog.export.area_crop"),
        ])
        form.addRow(tr("dialog.animated_export.area_label"), self.combo_area)

        self.chk_transparent = SwitchToggle(
            tr("dialog.export.transparent"), checked=True
        )
        form.addRow("", self.chk_transparent)

        layout.addLayout(form)

        animated_count, max_frames = ProjectIO.animated_map_info(self.project)
        w_px, h_px = self.render_engine.get_map_dimensions_px(self.project)
        self.lbl_info = QLabel(
            tr(
                "dialog.animated_export.info",
                tiles=animated_count,
                frames=max_frames,
                width=w_px,
                height=h_px,
            )
        )
        self.lbl_info.setWordWrap(True)
        self.lbl_info.setStyleSheet("color: #a1a1aa; font-size: 11px;")
        layout.addWidget(self.lbl_info)

        layout.addStretch()

        btn_layout = QHBoxLayout()
        btn_cancel = QPushButton(f" {tr('dialog.map.cancel')}")
        btn_cancel.setIcon(IconFactory.get_icon("close", 14))
        btn_cancel.clicked.connect(self.reject)

        action_key = (
            "dialog.animated_export.action_apng"
            if self.export_format == FORMAT_APNG
            else "dialog.animated_export.action_gif"
        )
        btn_export = QPushButton(f" {tr(action_key)}")
        btn_export.setIcon(IconFactory.get_icon("export", 16))
        btn_export.setProperty("class", "primary")
        btn_export.clicked.connect(self._do_export)

        btn_layout.addWidget(btn_cancel)
        btn_layout.addWidget(btn_export)
        layout.addLayout(btn_layout)

    def _browse_path(self) -> None:
        if self.export_format == FORMAT_APNG:
            title = tr("dialog.animated_export.browse_title_apng")
            file_filter = tr("dialog.animated_export.apng_filter")
        else:
            title = tr("dialog.animated_export.browse_title_gif")
            file_filter = tr("dialog.animated_export.gif_filter")
        path, _ = QFileDialog.getSaveFileName(
            self, title, self.txt_path.text(), file_filter
        )
        if path:
            self.txt_path.setText(self._with_extension(path))

    def _do_export(self) -> None:
        out_path = self.txt_path.text().strip()
        if not out_path:
            QMessageBox.warning(
                self,
                tr("dialog.export.error_title"),
                tr("dialog.export.invalid_path"),
            )
            return
        out_path = self._with_extension(out_path)

        missing_assets = ProjectIO.validate_project_assets(
            self.project, self.render_engine.asset_manager
        )
        if missing_assets:
            answer = QMessageBox.question(
                self,
                tr("dialog.export.error_title"),
                tr(
                    "dialog.export.missing_assets_confirm",
                    assets="\n".join(missing_assets[:10]),
                ),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        scale = self.SCALES[self.combo_scale.currentIndex()]
        speed = float(self.combo_speed.currentData())
        options = {
            "frame_count": int(self.spin_frames.value()),
            "transparent_bg": self.chk_transparent.isChecked(),
            "crop_to_content": self.combo_area.currentIndex() == 1,
            "scale": scale,
            "speed": speed,
        }
        if self.export_format == FORMAT_APNG:
            ok = ProjectIO.export_apng(
                self.project, self.render_engine, out_path, **options
            )
        else:
            ok = ProjectIO.export_gif(
                self.project, self.render_engine, out_path, **options
            )

        if ok:
            QMessageBox.information(
                self,
                tr("dialog.export.success_title"),
                tr("dialog.animated_export.success", path=out_path),
            )
            self.accept()
        else:
            QMessageBox.critical(
                self,
                tr("dialog.export.error_title"),
                tr(
                    "dialog.animated_export.failure",
                    error=ProjectIO.get_last_error() or "",
                ),
            )
