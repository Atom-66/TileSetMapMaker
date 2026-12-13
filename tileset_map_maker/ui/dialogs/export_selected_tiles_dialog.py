# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
from typing import Iterable, List, Optional, Tuple

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from ...core.localization import tr
from ...core.render_engine import RenderEngine
from ...core.tileset_exporter import (
    TilesetExportError,
    TilesetExportResult,
    export_map_selected_tiles,
    find_existing_map_tile_files,
    sanitize_export_name,
)
from ...models.project import Project
from ..icons import IconFactory
from ..widgets.switch_toggle import SwitchToggle


class ExportSelectedTilesDialog(QDialog):
    """
    Dialog for exporting selected map cells as individual PNG files
    (either into a target folder or a ZIP archive), supporting both
    single-layer and composited all-visible-layers export modes.
    """

    def __init__(
        self,
        project: Project,
        render_engine: RenderEngine,
        selected_cells: Iterable[Tuple[int, int]],
        parent: Optional[QWidget] = None,
    ):
        super().__init__(parent)
        self.project = project
        self.render_engine = render_engine
        self.selected_cells: List[Tuple[int, int]] = sorted(
            {
                (int(c), int(r))
                for c, r in selected_cells
                if 0 <= int(c) < project.map_width and 0 <= int(r) < project.map_height
            },
            key=lambda cr: (cr[1], cr[0]),
        )
        self.last_result: Optional[TilesetExportResult] = None

        self.setWindowTitle(tr("dialog.export_selected_tiles.title"))
        self.setMinimumWidth(460)
        self._init_ui()
        self._update_preview_label()

    def _tile_dimensions(self) -> Tuple[int, int]:
        tw = int(getattr(self.project, "tile_width", self.project.tile_size) or self.project.tile_size)
        th = int(getattr(self.project, "tile_height", self.project.tile_size) or self.project.tile_size)
        return tw, th

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        tw, th = self._tile_dimensions()
        summary = QLabel(
            tr(
                "dialog.export_selected_tiles.summary",
                count=len(self.selected_cells),
                width=tw,
                height=th,
            )
        )
        summary.setWordWrap(True)
        root.addWidget(summary)

        # 1. Layer mode section
        grp_layers = QGroupBox(tr("dialog.export_selected_tiles.layer_mode"))
        lay_layout = QVBoxLayout(grp_layers)
        lay_layout.setSpacing(6)

        self.layer_mode_group = QButtonGroup(self)
        self.radio_all_visible = QRadioButton(tr("dialog.export_selected_tiles.mode_all_visible"))
        self.radio_all_visible.setToolTip(tr("dialog.export_selected_tiles.mode_all_visible_tooltip"))
        self.radio_selected_layer = QRadioButton(tr("dialog.export_selected_tiles.mode_selected_layer"))
        self.radio_selected_layer.setToolTip(tr("dialog.export_selected_tiles.mode_selected_layer_tooltip"))

        self.layer_mode_group.addButton(self.radio_all_visible)
        self.layer_mode_group.addButton(self.radio_selected_layer)
        self.radio_all_visible.setChecked(True)

        lay_layout.addWidget(self.radio_all_visible)

        sel_row = QHBoxLayout()
        sel_row.setSpacing(8)
        sel_row.addWidget(self.radio_selected_layer)
        self.combo_layer = QComboBox()
        self.combo_layer.setEnabled(False)
        active_layer = self.project.get_active_layer()
        active_idx = 0
        for lyr in self.project.layers:
            if getattr(lyr, "is_group", False):
                continue
            label = lyr.name
            if not self.project.get_effective_visible(lyr):
                label = f"{label} ({tr('dialog.export_selected_tiles.layer_hidden')})"
            idx = self.combo_layer.count()
            self.combo_layer.addItem(label, lyr.id)
            if active_layer is not None and lyr.id == active_layer.id:
                active_idx = idx
        if self.combo_layer.count() > 0:
            self.combo_layer.setCurrentIndex(active_idx)
        sel_row.addWidget(self.combo_layer, 1)
        lay_layout.addLayout(sel_row)

        self.radio_selected_layer.toggled.connect(self.combo_layer.setEnabled)
        root.addWidget(grp_layers)

        # 2. Destination & naming section
        grp_dest = QGroupBox(tr("dialog.export_selected_tiles.destination"))
        dest_layout = QVBoxLayout(grp_dest)
        dest_layout.setSpacing(8)

        fmt_row = QHBoxLayout()
        fmt_row.setSpacing(12)
        self.output_fmt_group = QButtonGroup(self)
        self.radio_folder = QRadioButton(tr("dialog.export_selected_tiles.format_folder"))
        self.radio_zip = QRadioButton(tr("dialog.export_selected_tiles.format_zip"))
        self.output_fmt_group.addButton(self.radio_folder)
        self.output_fmt_group.addButton(self.radio_zip)
        self.radio_folder.setChecked(True)
        fmt_row.addWidget(self.radio_folder)
        fmt_row.addWidget(self.radio_zip)
        fmt_row.addStretch()
        dest_layout.addLayout(fmt_row)

        path_row = QHBoxLayout()
        path_row.setSpacing(6)
        self.edit_path = QLineEdit()
        self.edit_path.setPlaceholderText(tr("dialog.export_selected_tiles.path_placeholder"))
        self.btn_browse = QPushButton(IconFactory.get_icon("folder-open", 14), tr("button.browse"))
        self.btn_browse.clicked.connect(self._browse_destination)
        path_row.addWidget(self.edit_path, 1)
        path_row.addWidget(self.btn_browse)
        dest_layout.addLayout(path_row)

        form = QFormLayout()
        form.setSpacing(6)
        self.edit_prefix = QLineEdit("tile")
        self.edit_prefix.textChanged.connect(self._update_preview_label)
        form.addRow(tr("dialog.export_selected_tiles.prefix"), self.edit_prefix)

        self.lbl_filename_preview = QLabel("")
        self.lbl_filename_preview.setObjectName("MutedLabel")
        form.addRow(tr("dialog.export_selected_tiles.preview"), self.lbl_filename_preview)
        dest_layout.addLayout(form)

        self.chk_skip_empty = SwitchToggle(
            tr("dialog.export_selected_tiles.skip_empty"),
            checked=True,
        )
        self.chk_skip_empty.setToolTip(tr("dialog.export_selected_tiles.skip_empty_tooltip"))
        dest_layout.addWidget(self.chk_skip_empty)

        self.radio_zip.toggled.connect(self._on_output_format_changed)
        root.addWidget(grp_dest)

        # 3. Dialog action buttons
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self.btn_cancel = QPushButton(IconFactory.get_icon("close", 14), tr("button.cancel"))
        self.btn_cancel.clicked.connect(self.reject)
        self.btn_export = QPushButton(IconFactory.get_icon("export", 16), tr("button.export"))
        self.btn_export.setDefault(True)
        self.btn_export.clicked.connect(self._run_export)
        btn_row.addWidget(self.btn_cancel)
        btn_row.addWidget(self.btn_export)
        root.addLayout(btn_row)

    def _on_output_format_changed(self, is_zip: bool) -> None:
        cur = self.edit_path.text().strip()
        if not cur:
            return
        if is_zip and not cur.lower().endswith(".zip"):
            prefix = sanitize_export_name(self.edit_prefix.text(), fallback="tile")
            if os.path.isdir(cur):
                self.edit_path.setText(os.path.join(cur, f"{prefix}_tiles.zip"))
            else:
                self.edit_path.setText(f"{cur}.zip")
        elif not is_zip and cur.lower().endswith(".zip"):
            self.edit_path.setText(os.path.dirname(cur))

    def _update_preview_label(self) -> None:
        prefix = sanitize_export_name(self.edit_prefix.text(), fallback="tile")
        pad = max(3, len(str(max(1, len(self.selected_cells)))))
        ex1 = f"{prefix}_{1:0{pad}d}.png"
        ex2 = f"{prefix}_{2:0{pad}d}.png"
        if len(self.selected_cells) > 1:
            self.lbl_filename_preview.setText(f"{ex1}, {ex2}, ...")
        else:
            self.lbl_filename_preview.setText(ex1)

    def _browse_destination(self) -> None:
        start_dir = self.edit_path.text().strip()
        if start_dir and not os.path.isdir(start_dir):
            start_dir = os.path.dirname(start_dir)
        if not start_dir or not os.path.isdir(start_dir):
            start_dir = os.path.expanduser("~")

        if self.radio_zip.isChecked():
            prefix = sanitize_export_name(self.edit_prefix.text(), fallback="tile")
            default_zip = os.path.join(start_dir, f"{prefix}_tiles.zip")
            path, _ = QFileDialog.getSaveFileName(
                self,
                tr("dialog.export_selected_tiles.choose_zip"),
                default_zip,
                "ZIP (*.zip)",
            )
            if path:
                if not path.lower().endswith(".zip"):
                    path += ".zip"
                self.edit_path.setText(path)
        else:
            folder = QFileDialog.getExistingDirectory(
                self,
                tr("dialog.export_selected_tiles.choose_folder"),
                start_dir,
            )
            if folder:
                self.edit_path.setText(folder)

    def _run_export(self) -> None:
        if not self.selected_cells:
            QMessageBox.warning(
                self,
                tr("dialog.export_selected_tiles.title"),
                tr("dialog.export_selected_tiles.no_selection"),
            )
            return

        out_path = self.edit_path.text().strip()
        if not out_path:
            self._browse_destination()
            out_path = self.edit_path.text().strip()
            if not out_path:
                return

        is_zip = self.radio_zip.isChecked()
        output_format = "zip" if is_zip else "folder"
        if is_zip and not out_path.lower().endswith(".zip"):
            out_path += ".zip"

        prefix = sanitize_export_name(self.edit_prefix.text(), fallback="tile")
        layer_mode = "selected_layer" if self.radio_selected_layer.isChecked() else "all_visible"
        layer_id = self.combo_layer.currentData() if layer_mode == "selected_layer" else None
        include_empty = not self.chk_skip_empty.isChecked()

        # Overwrite confirmation
        if is_zip:
            if os.path.exists(out_path):
                ans = QMessageBox.question(
                    self,
                    tr("dialog.export_selected_tiles.overwrite_title"),
                    tr("dialog.export_selected_tiles.overwrite_zip", path=os.path.basename(out_path)),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if ans != QMessageBox.StandardButton.Yes:
                    return
        else:
            existing = find_existing_map_tile_files(out_path, len(self.selected_cells), prefix)
            if existing:
                ans = QMessageBox.question(
                    self,
                    tr("dialog.export_selected_tiles.overwrite_title"),
                    tr("dialog.export_selected_tiles.overwrite_folder", count=len(existing)),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if ans != QMessageBox.StandardButton.Yes:
                    return

        progress: Optional[QProgressDialog] = None
        if len(self.selected_cells) >= 16:
            progress = QProgressDialog(
                tr("dialog.export_selected_tiles.progress"),
                tr("button.cancel"),
                0,
                len(self.selected_cells),
                self,
            )
            progress.setWindowTitle(tr("dialog.export_selected_tiles.title"))
            progress.setWindowModality(Qt.WindowModality.WindowModal)
            progress.setMinimumDuration(200)

        def _on_progress(done: int, total: int) -> None:
            if progress is not None:
                progress.setMaximum(total)
                progress.setValue(done)
                QApplication.processEvents()

        def _is_cancelled() -> bool:
            return progress is not None and progress.wasCanceled()

        try:
            result = export_map_selected_tiles(
                self.project,
                self.render_engine,
                self.selected_cells,
                out_path,
                output_format=output_format,
                layer_mode=layer_mode,
                layer_id=layer_id,
                filename_prefix=prefix,
                include_empty=include_empty,
                progress_callback=_on_progress,
                cancel_check=_is_cancelled,
            )
        except TilesetExportError as exc:
            if progress is not None:
                progress.close()
            QMessageBox.critical(self, tr("dialog.export_selected_tiles.title"), str(exc))
            return
        finally:
            if progress is not None:
                progress.close()

        self.last_result = result
        if result.cancelled:
            return
        self.accept()
