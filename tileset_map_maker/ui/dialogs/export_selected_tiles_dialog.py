# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
from typing import Iterable, List, Optional, Tuple

from PIL import Image
from PyQt6.QtCore import QSettings, Qt, QTimer
from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap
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
    QListWidget,
    QListWidgetItem,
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
    EXPORT_MODE_INDIVIDUAL,
    EXPORT_MODE_SINGLE_IMAGE,
    TilesetExportError,
    TilesetExportResult,
    default_png_filename,
    default_zip_filename,
    export_map_selected_tiles,
    export_tileset_single_image,
    export_tileset_to_zip,
    find_existing_map_tile_files,
    render_map_selection_image,
    sanitize_export_name,
)
from ...models.asset import Asset, TilesetConfig
from ...models.project import Project
from ..icons import IconFactory
from ..widgets.switch_toggle import SwitchToggle


class ExportSelectedTilesDialog(QDialog):
    """
    Unified dialog for exporting selected map cells OR tileset cells as either:
    - Individual Tiles (separate PNGs into a folder or ZIP archive), or
    - Single Image (one combined lossless PNG preserving exact spatial layout),
    with full multi-layer selection (Active Layer, All Visible Layers, or
    arbitrary Selected Layers including manually checked hidden layers).
    """

    _SETTINGS_MODE_KEY = "export_tiles/mode"

    def __init__(
        self,
        project: Optional[Project],
        render_engine: Optional[RenderEngine],
        selected_cells: Iterable[Tuple[int, int]],
        parent: Optional[QWidget] = None,
        *,
        tileset_asset: Optional[Asset] = None,
        tileset_selected_only: bool = True,
    ):
        super().__init__(parent)
        self.project = project
        self.render_engine = render_engine
        self.tileset_asset = tileset_asset
        self.tileset_selected_only = bool(tileset_selected_only)
        self._is_tileset_mode = tileset_asset is not None
        self._syncing_layers = False
        self._last_preview_qimage: Optional[QImage] = None

        if self._is_tileset_mode and tileset_asset is not None:
            cfg = tileset_asset.tileset_config or TilesetConfig(tile_width=32, tile_height=32)
            self._tw = max(1, int(cfg.tile_width))
            self._th = max(1, int(cfg.tile_height))
            grid = cfg.compute_grid(
                max(1, int(tileset_asset.width)), max(1, int(tileset_asset.height))
            )
            grid_cols, grid_rows = int(grid["cols"]), int(grid["rows"])
            if tileset_selected_only:
                self.selected_cells: List[Tuple[int, int]] = sorted(
                    {
                        (int(c), int(r))
                        for c, r in selected_cells
                        if 0 <= int(c) < grid_cols and 0 <= int(r) < grid_rows
                    },
                    key=lambda cr: (cr[1], cr[0]),
                )
            else:
                self.selected_cells = [(c, r) for r in range(grid_rows) for c in range(grid_cols)]
        else:
            assert project is not None
            self._tw = int(getattr(project, "tile_width", project.tile_size) or project.tile_size)
            self._th = int(getattr(project, "tile_height", project.tile_size) or project.tile_size)
            self.selected_cells = sorted(
                {
                    (int(c), int(r))
                    for c, r in selected_cells
                    if 0 <= int(c) < project.map_width and 0 <= int(r) < project.map_height
                },
                key=lambda cr: (cr[1], cr[0]),
            )

        self.last_result: Optional[TilesetExportResult] = None

        # Debounce timer so rapid checkbox toggling never lags preview compositing
        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(50)
        self._preview_timer.timeout.connect(self._refresh_thumbnail_preview)

        self.setWindowTitle(tr("dialog.export_selected_tiles.title"))
        self.setMinimumWidth(540)
        self._init_ui()
        self._restore_last_export_mode()
        self._restore_project_layer_selection()
        self._update_mode_ui()
        self._refresh_thumbnail_preview()

    @classmethod
    def for_tileset(
        cls,
        asset: Asset,
        selected_cells: Optional[Iterable[Tuple[int, int]]] = None,
        parent: Optional[QWidget] = None,
    ) -> "ExportSelectedTilesDialog":
        return cls(
            project=None,
            render_engine=None,
            selected_cells=selected_cells if selected_cells is not None else [],
            parent=parent,
            tileset_asset=asset,
            tileset_selected_only=selected_cells is not None,
        )

    def _tile_dimensions(self) -> Tuple[int, int]:
        return self._tw, self._th

    def _selection_bounds(self) -> Tuple[int, int]:
        if not self.selected_cells:
            return 0, 0
        min_c = min(c for c, _ in self.selected_cells)
        max_c = max(c for c, _ in self.selected_cells)
        min_r = min(r for _, r in self.selected_cells)
        max_r = max(r for _, r in self.selected_cells)
        return (max_c - min_c + 1), (max_r - min_r + 1)

    def _is_single_image_mode(self) -> bool:
        return self.radio_single_image.isChecked()

    def _project_layers_key(self) -> Optional[str]:
        if self._is_tileset_mode or self.project is None:
            return None
        pid = getattr(self.project, "id", None) or getattr(self.project, "name", "")
        return f"export_tiles/project_{pid}/layer_ids" if pid else None

    def get_selected_layer_ids(self) -> List[str]:
        """Returns checked layer IDs in original ascending map order."""
        if self._is_tileset_mode:
            return []
        ids: List[str] = []
        for i in range(self.layer_list.count()):
            item = self.layer_list.item(i)
            if item is not None and item.checkState() == Qt.CheckState.Checked:
                lid = item.data(Qt.ItemDataRole.UserRole)
                if lid:
                    ids.append(str(lid))
        return ids

    def _effective_layer_selection(self) -> Tuple[str, Optional[str], Optional[List[str]], int]:
        """Returns `(layer_mode, layer_id, layer_ids, resolved_count)`."""
        if self._is_tileset_mode or self.project is None:
            return "all_visible", None, None, 0
        if self.radio_selected_layers.isChecked():
            ids = self.get_selected_layer_ids()
            return "selected_layers", None, ids, len(ids)
        if self.radio_selected_layer.isChecked():
            lid = self.combo_layer.currentData()
            return "selected_layer", lid, None, (1 if lid else 0)
        vis_cnt = sum(
            1
            for lyr in self.project.layers
            if not getattr(lyr, "is_group", False) and self.project.get_effective_visible(lyr)
        )
        return "all_visible", None, None, vis_cnt

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        # 1. Export Mode section (Individual Tiles vs Single Image)
        grp_mode = QGroupBox(tr("dialog.export_selected_tiles.export_mode"))
        mode_layout = QHBoxLayout(grp_mode)
        mode_layout.setSpacing(14)
        self.export_mode_group = QButtonGroup(self)
        self.radio_individual = QRadioButton(tr("dialog.export_selected_tiles.mode_individual"))
        self.radio_individual.setToolTip(tr("dialog.export_selected_tiles.mode_individual_tooltip"))
        self.radio_single_image = QRadioButton(tr("dialog.export_selected_tiles.mode_single_image"))
        self.radio_single_image.setToolTip(tr("dialog.export_selected_tiles.mode_single_image_tooltip"))
        self.export_mode_group.addButton(self.radio_individual)
        self.export_mode_group.addButton(self.radio_single_image)
        self.radio_individual.setChecked(True)
        mode_layout.addWidget(self.radio_individual)
        mode_layout.addWidget(self.radio_single_image)
        mode_layout.addStretch()
        self.radio_single_image.toggled.connect(self._on_export_mode_changed)
        root.addWidget(grp_mode)

        # 2. Layers to Export section (Map export only)
        self.grp_layers = QGroupBox(tr("dialog.export_selected_tiles.layer_mode"))
        lay_layout = QVBoxLayout(self.grp_layers)
        lay_layout.setSpacing(6)

        self.layer_mode_group = QButtonGroup(self)
        self.radio_all_visible = QRadioButton(tr("dialog.export_selected_tiles.mode_all_visible"))
        self.radio_all_visible.setToolTip(tr("dialog.export_selected_tiles.mode_all_visible_tooltip"))
        self.radio_selected_layer = QRadioButton(tr("dialog.export_selected_tiles.mode_active_or_single"))
        self.radio_selected_layer.setToolTip(tr("dialog.export_selected_tiles.mode_selected_layer_tooltip"))
        self.radio_selected_layers = QRadioButton(tr("dialog.export_selected_tiles.mode_selected_layers"))
        self.radio_selected_layers.setToolTip(tr("dialog.export_selected_tiles.mode_selected_layers_tooltip"))

        self.layer_mode_group.addButton(self.radio_all_visible)
        self.layer_mode_group.addButton(self.radio_selected_layer)
        self.layer_mode_group.addButton(self.radio_selected_layers)
        self.radio_all_visible.setChecked(True)

        lay_layout.addWidget(self.radio_all_visible)

        sel_row = QHBoxLayout()
        sel_row.setSpacing(8)
        sel_row.addWidget(self.radio_selected_layer)
        self.combo_layer = QComboBox()
        self.combo_layer.setEnabled(False)
        sel_row.addWidget(self.combo_layer, 1)
        lay_layout.addLayout(sel_row)

        lay_layout.addWidget(self.radio_selected_layers)

        # Multi-layer checklist container
        self.multi_layer_container = QWidget()
        ml_layout = QVBoxLayout(self.multi_layer_container)
        ml_layout.setContentsMargins(18, 2, 0, 2)
        ml_layout.setSpacing(6)

        btn_bar = QHBoxLayout()
        btn_bar.setContentsMargins(0, 0, 0, 0)
        btn_bar.setSpacing(4)
        self.btn_layers_all = QPushButton(tr("dialog.export_selected_tiles.select_all"))
        self.btn_layers_none = QPushButton(tr("dialog.export_selected_tiles.deselect_all"))
        self.btn_layers_vis = QPushButton(tr("dialog.export_selected_tiles.select_visible"))
        self.btn_layers_inv = QPushButton(tr("dialog.export_selected_tiles.invert_selection"))
        for b in (self.btn_layers_all, self.btn_layers_none, self.btn_layers_vis, self.btn_layers_inv):
            b.setStyleSheet("padding: 3px 8px; font-size: 11px;")
            btn_bar.addWidget(b)
        btn_bar.addStretch(1)
        ml_layout.addLayout(btn_bar)

        self.layer_list = QListWidget()
        self.layer_list.setMaximumHeight(120)
        self.layer_list.setAlternatingRowColors(True)
        ml_layout.addWidget(self.layer_list)

        self.lbl_layer_count = QLabel("")
        self.lbl_layer_count.setObjectName("MutedLabel")
        ml_layout.addWidget(self.lbl_layer_count)

        if not self._is_tileset_mode and self.project is not None:
            active_layer = self.project.get_active_layer()
            active_idx = 0
            for lyr in self.project.layers:
                if getattr(lyr, "is_group", False):
                    continue
                is_vis = bool(self.project.get_effective_visible(lyr))
                label = lyr.name
                if not is_vis:
                    label = f"{label} ({tr('dialog.export_selected_tiles.layer_hidden')})"
                idx = self.combo_layer.count()
                self.combo_layer.addItem(label, lyr.id)
                if active_layer is not None and lyr.id == active_layer.id:
                    active_idx = idx

                li = QListWidgetItem(label)
                li.setFlags(li.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                li.setCheckState(Qt.CheckState.Checked if is_vis else Qt.CheckState.Unchecked)
                li.setData(Qt.ItemDataRole.UserRole, lyr.id)
                li.setData(Qt.ItemDataRole.UserRole + 1, is_vis)
                self.layer_list.addItem(li)
            if self.combo_layer.count() > 0:
                self.combo_layer.setCurrentIndex(active_idx)

        self.btn_layers_all.clicked.connect(self._select_all_layers)
        self.btn_layers_none.clicked.connect(self._deselect_all_layers)
        self.btn_layers_vis.clicked.connect(self._select_visible_layers)
        self.btn_layers_inv.clicked.connect(self._invert_layer_selection)
        self.layer_list.itemChanged.connect(self._on_layer_list_changed)

        self.radio_all_visible.toggled.connect(self._on_layer_mode_changed)
        self.radio_selected_layer.toggled.connect(self._on_layer_mode_changed)
        self.radio_selected_layers.toggled.connect(self._on_layer_mode_changed)
        self.combo_layer.currentIndexChanged.connect(self._on_layer_mode_changed)

        self.multi_layer_container.setVisible(False)
        lay_layout.addWidget(self.multi_layer_container)
        self.grp_layers.setVisible(not self._is_tileset_mode)
        root.addWidget(self.grp_layers)

        # 3. Output Settings section
        grp_dest = QGroupBox(tr("dialog.export_selected_tiles.destination"))
        dest_layout = QVBoxLayout(grp_dest)
        dest_layout.setSpacing(8)

        self.fmt_widget = QWidget()
        fmt_row = QHBoxLayout(self.fmt_widget)
        fmt_row.setContentsMargins(0, 0, 0, 0)
        fmt_row.setSpacing(12)
        self.output_fmt_group = QButtonGroup(self)
        self.radio_folder = QRadioButton(tr("dialog.export_selected_tiles.format_folder"))
        self.radio_zip = QRadioButton(tr("dialog.export_selected_tiles.format_zip"))
        self.output_fmt_group.addButton(self.radio_folder)
        self.output_fmt_group.addButton(self.radio_zip)
        if self._is_tileset_mode:
            self.radio_zip.setChecked(True)
            self.radio_folder.setVisible(False)
        else:
            self.radio_folder.setChecked(True)
        fmt_row.addWidget(self.radio_folder)
        fmt_row.addWidget(self.radio_zip)
        fmt_row.addStretch()
        dest_layout.addWidget(self.fmt_widget)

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
        default_prefix = (
            sanitize_export_name(self.tileset_asset.name, fallback="tileset")
            if self._is_tileset_mode and self.tileset_asset is not None
            else "tile"
        )
        self.edit_prefix = QLineEdit(default_prefix)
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

        # 4. Export Preview section (summary + dimensions + live checkerboard thumbnail)
        grp_preview = QGroupBox(tr("dialog.export_selected_tiles.preview_section"))
        prev_row = QHBoxLayout(grp_preview)
        prev_row.setSpacing(12)

        info_col = QVBoxLayout()
        info_col.setSpacing(4)
        self.lbl_summary = QLabel("")
        self.lbl_summary.setWordWrap(True)
        self.lbl_dimensions = QLabel("")
        self.lbl_dimensions.setObjectName("MutedLabel")
        self.lbl_dimensions.setWordWrap(True)
        self.lbl_layers_summary = QLabel("")
        self.lbl_layers_summary.setObjectName("MutedLabel")
        self.lbl_layers_summary.setWordWrap(True)
        info_col.addWidget(self.lbl_summary)
        info_col.addWidget(self.lbl_dimensions)
        info_col.addWidget(self.lbl_layers_summary)
        info_col.addStretch(1)
        prev_row.addLayout(info_col, 1)

        self.lbl_thumb = QLabel()
        self.lbl_thumb.setFixedSize(96, 96)
        self.lbl_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_thumb.setStyleSheet(
            "border: 1px solid rgba(128, 128, 128, 80); border-radius: 4px; background: #18181b;"
        )
        prev_row.addWidget(self.lbl_thumb)
        root.addWidget(grp_preview)

        # 5. Dialog action buttons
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

    def _restore_last_export_mode(self) -> None:
        from ...core.config_manager import ConfigManager
        cfg = ConfigManager()
        default_mode = str(cfg.get_app_setting("export_default_mode", "individual") or "individual")
        fallback_mode = EXPORT_MODE_SINGLE_IMAGE if default_mode == "single" else EXPORT_MODE_INDIVIDUAL
        settings = QSettings("TileSetMapMaker", "TileSetMapMaker")
        saved = str(settings.value(self._SETTINGS_MODE_KEY, fallback_mode) or fallback_mode)
        if saved == EXPORT_MODE_SINGLE_IMAGE:
            self.radio_single_image.setChecked(True)
        else:
            self.radio_individual.setChecked(True)
        if hasattr(self, "chk_skip_empty"):
            self.chk_skip_empty.setChecked(bool(cfg.get_app_setting("export_skip_empty_tiles", True)))
        if hasattr(self, "edit_prefix"):
            pref = str(cfg.get_app_setting("export_default_prefix", "tile") or "tile").strip()
            if pref:
                self.edit_prefix.setText(pref)
        if hasattr(self, "edit_output_dir") and not self.edit_output_dir.text().strip():
            def_dir = str(cfg.get_app_setting("export_default_dir", "") or "").strip()
            if def_dir:
                self.edit_output_dir.setText(def_dir)

    def _save_export_mode(self) -> None:
        mode = EXPORT_MODE_SINGLE_IMAGE if self._is_single_image_mode() else EXPORT_MODE_INDIVIDUAL
        QSettings("TileSetMapMaker", "TileSetMapMaker").setValue(self._SETTINGS_MODE_KEY, mode)

    def _restore_project_layer_selection(self) -> None:
        key = self._project_layers_key()
        if not key or self.layer_list.count() == 0:
            return
        saved = QSettings("TileSetMapMaker", "TileSetMapMaker").value(key)
        if not isinstance(saved, list) or not saved:
            return
        wanted = {str(x) for x in saved}
        valid_ids = {
            str(self.layer_list.item(i).data(Qt.ItemDataRole.UserRole))
            for i in range(self.layer_list.count())
        }
        if not (wanted & valid_ids):
            return
        self._syncing_layers = True
        for i in range(self.layer_list.count()):
            it = self.layer_list.item(i)
            lid = str(it.data(Qt.ItemDataRole.UserRole))
            it.setCheckState(Qt.CheckState.Checked if lid in wanted else Qt.CheckState.Unchecked)
        self._syncing_layers = False

    def _save_project_layer_selection(self) -> None:
        key = self._project_layers_key()
        if not key:
            return
        if self.radio_selected_layers.isChecked():
            QSettings("TileSetMapMaker", "TileSetMapMaker").setValue(
                key, self.get_selected_layer_ids()
            )

    def _select_all_layers(self) -> None:
        self._syncing_layers = True
        for i in range(self.layer_list.count()):
            self.layer_list.item(i).setCheckState(Qt.CheckState.Checked)
        self._syncing_layers = False
        self._on_layer_list_changed()

    def _deselect_all_layers(self) -> None:
        self._syncing_layers = True
        for i in range(self.layer_list.count()):
            self.layer_list.item(i).setCheckState(Qt.CheckState.Unchecked)
        self._syncing_layers = False
        self._on_layer_list_changed()

    def _select_visible_layers(self) -> None:
        self._syncing_layers = True
        for i in range(self.layer_list.count()):
            it = self.layer_list.item(i)
            is_vis = bool(it.data(Qt.ItemDataRole.UserRole + 1))
            it.setCheckState(Qt.CheckState.Checked if is_vis else Qt.CheckState.Unchecked)
        self._syncing_layers = False
        self._on_layer_list_changed()

    def _invert_layer_selection(self) -> None:
        self._syncing_layers = True
        for i in range(self.layer_list.count()):
            it = self.layer_list.item(i)
            it.setCheckState(
                Qt.CheckState.Unchecked
                if it.checkState() == Qt.CheckState.Checked
                else Qt.CheckState.Checked
            )
        self._syncing_layers = False
        self._on_layer_list_changed()

    def _on_layer_list_changed(self, *args) -> None:
        if self._syncing_layers:
            return
        self._update_mode_ui()
        self._preview_timer.start()

    def _on_layer_mode_changed(self, *args) -> None:
        self.combo_layer.setEnabled(self.radio_selected_layer.isChecked())
        self.multi_layer_container.setVisible(self.radio_selected_layers.isChecked())
        self._update_mode_ui()
        self._preview_timer.start()

    def _on_export_mode_changed(self, is_single: bool) -> None:
        self._save_export_mode()
        cur = self.edit_path.text().strip()
        if cur:
            prefix = sanitize_export_name(self.edit_prefix.text(), fallback="tile")
            if is_single:
                if os.path.isdir(cur):
                    self.edit_path.setText(os.path.join(cur, f"{prefix}.png"))
                elif cur.lower().endswith(".zip"):
                    self.edit_path.setText(cur[:-4] + ".png")
                elif not cur.lower().endswith(".png"):
                    self.edit_path.setText(f"{cur}.png")
            else:
                if cur.lower().endswith(".png"):
                    if self.radio_zip.isChecked():
                        self.edit_path.setText(cur[:-4] + ".zip")
                    else:
                        self.edit_path.setText(os.path.dirname(cur))
        self._update_mode_ui()

    def _update_mode_ui(self) -> None:
        is_single = self._is_single_image_mode()
        self.fmt_widget.setVisible(not is_single)
        self.chk_skip_empty.setVisible(not is_single)

        tw, th = self._tile_dimensions()
        cols_span, rows_span = self._selection_bounds()
        out_w = cols_span * tw
        out_h = rows_span * th
        count = len(self.selected_cells)

        if is_single:
            self.lbl_summary.setText(
                tr(
                    "dialog.export_selected_tiles.summary_single",
                    count=count,
                    cols=cols_span,
                    rows=rows_span,
                )
            )
            self.lbl_dimensions.setText(
                tr(
                    "dialog.export_selected_tiles.dims_single",
                    out_w=out_w,
                    out_h=out_h,
                    tw=tw,
                    th=th,
                )
            )
        else:
            self.lbl_summary.setText(
                tr(
                    "dialog.export_selected_tiles.summary",
                    count=count,
                    width=tw,
                    height=th,
                )
            )
            self.lbl_dimensions.setText(
                tr(
                    "dialog.export_selected_tiles.dims_individual",
                    files=count,
                    tw=tw,
                    th=th,
                )
            )

        if self._is_tileset_mode:
            self.lbl_layers_summary.setVisible(False)
            self.btn_export.setEnabled(count > 0)
        else:
            total_layers = self.layer_list.count()
            checked_cnt = len(self.get_selected_layer_ids())
            self.lbl_layer_count.setText(
                tr(
                    "dialog.export_selected_tiles.layers_checked_count",
                    selected=checked_cnt,
                    total=total_layers,
                )
            )
            _, _, _, resolved_cnt = self._effective_layer_selection()
            self.lbl_layers_summary.setVisible(True)
            if resolved_cnt <= 0:
                self.lbl_layers_summary.setStyleSheet("color: #ef4444; font-weight: 600;")
                self.lbl_layers_summary.setText(tr("dialog.export_selected_tiles.no_layers_selected"))
                self.btn_export.setEnabled(False)
            else:
                self.lbl_layers_summary.setStyleSheet("")
                self.lbl_layers_summary.setText(
                    tr("dialog.export_selected_tiles.layers_to_export_count", count=resolved_cnt)
                )
                self.btn_export.setEnabled(count > 0)

        self._update_preview_label()

    def _refresh_thumbnail_preview(self) -> None:
        cols_span, rows_span = self._selection_bounds()
        self._last_preview_qimage = None
        if not self.selected_cells or cols_span * rows_span > 256:
            self.lbl_thumb.setPixmap(QPixmap())
            return

        src_pm: Optional[QPixmap] = None
        try:
            if self._is_tileset_mode and self.tileset_asset is not None:
                if self.tileset_asset.file_path and os.path.isfile(self.tileset_asset.file_path):
                    cfg = self.tileset_asset.tileset_config or TilesetConfig(self._tw, self._th)
                    min_c = min(c for c, _ in self.selected_cells)
                    min_r = min(r for _, r in self.selected_cells)
                    with Image.open(self.tileset_asset.file_path) as raw:
                        rgba = raw.convert("RGBA")
                        out_w = cols_span * self._tw
                        out_h = rows_span * self._th
                        comp = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
                        iw, ih = rgba.size
                        for c, r in self.selected_cells:
                            sx, sy, sw, sh = cfg.get_tile_rect(c, r)
                            if sx + sw <= iw and sy + sh <= ih:
                                comp.paste(
                                    rgba.crop((sx, sy, sx + sw, sy + sh)),
                                    ((c - min_c) * self._tw, (r - min_r) * self._th),
                                )
                        raw_bytes = comp.tobytes("raw", "RGBA")
                        qimg = QImage(
                            raw_bytes, out_w, out_h, out_w * 4, QImage.Format.Format_RGBA8888
                        ).copy()
                        self._last_preview_qimage = qimg
                        src_pm = QPixmap.fromImage(qimg)
            elif self.project is not None and self.render_engine is not None:
                layer_mode, layer_id, layer_ids, resolved_cnt = self._effective_layer_selection()
                if resolved_cnt > 0:
                    qimg, *_ = render_map_selection_image(
                        self.project,
                        self.render_engine,
                        self.selected_cells,
                        layer_mode=layer_mode,
                        layer_id=layer_id,
                        layer_ids=layer_ids,
                    )
                    self._last_preview_qimage = qimg
                    src_pm = QPixmap.fromImage(qimg)
        except Exception:
            src_pm = None

        canvas = QPixmap(92, 92)
        canvas.fill(QColor("#1e1e24"))
        p = QPainter(canvas)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        for y in range(0, 92, 8):
            for x in range(0, 92, 8):
                if ((x // 8) + (y // 8)) % 2:
                    p.fillRect(x, y, 8, 8, QColor("#2a2a33"))
        if src_pm is not None and not src_pm.isNull():
            scaled = src_pm.scaled(
                88,
                88,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.FastTransformation,
            )
            p.drawPixmap((92 - scaled.width()) // 2, (92 - scaled.height()) // 2, scaled)
        p.end()
        self.lbl_thumb.setPixmap(canvas)

    def _on_output_format_changed(self, is_zip: bool) -> None:
        if self._is_single_image_mode():
            return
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
        if self._is_single_image_mode():
            self.lbl_filename_preview.setText(f"{prefix}.png")
            return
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
            if self._is_tileset_mode and self.tileset_asset and self.tileset_asset.file_path:
                cand = os.path.dirname(self.tileset_asset.file_path)
                start_dir = cand if os.path.isdir(cand) else os.path.expanduser("~")
            else:
                start_dir = os.path.expanduser("~")

        prefix = sanitize_export_name(self.edit_prefix.text(), fallback="tile")
        if self._is_single_image_mode():
            default_png = os.path.join(
                start_dir,
                default_png_filename(prefix, selected_only=self.tileset_selected_only)
                if self._is_tileset_mode
                else f"{prefix}.png",
            )
            path, _ = QFileDialog.getSaveFileName(
                self,
                tr("dialog.export_selected_tiles.choose_png"),
                default_png,
                tr("dialog.export_selected_tiles.png_filter"),
            )
            if path:
                if not path.lower().endswith(".png"):
                    path += ".png"
                self.edit_path.setText(path)
        elif self.radio_zip.isChecked():
            default_zip = os.path.join(
                start_dir,
                default_zip_filename(prefix, selected_only=self.tileset_selected_only)
                if self._is_tileset_mode
                else f"{prefix}_tiles.zip",
            )
            path, _ = QFileDialog.getSaveFileName(
                self,
                tr("dialog.export_selected_tiles.choose_zip"),
                default_zip,
                tr("dialog.export_selected_tiles.zip_filter"),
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

        if not self._is_tileset_mode:
            layer_mode, layer_id, layer_ids, resolved_cnt = self._effective_layer_selection()
            if resolved_cnt <= 0:
                QMessageBox.warning(
                    self,
                    tr("dialog.export_selected_tiles.title"),
                    tr("dialog.export_selected_tiles.no_layers_selected"),
                )
                return
        else:
            layer_mode, layer_id, layer_ids = "all_visible", None, None

        out_path = self.edit_path.text().strip()
        if not out_path:
            self._browse_destination()
            out_path = self.edit_path.text().strip()
            if not out_path:
                return

        self._save_export_mode()
        self._save_project_layer_selection()
        is_single = self._is_single_image_mode()
        is_zip = (not is_single) and self.radio_zip.isChecked()
        prefix = sanitize_export_name(self.edit_prefix.text(), fallback="tile")
        include_empty = not self.chk_skip_empty.isChecked()

        if is_single:
            if not out_path.lower().endswith(".png"):
                out_path += ".png"
            if os.path.exists(out_path):
                ans = QMessageBox.question(
                    self,
                    tr("dialog.export_selected_tiles.overwrite_title"),
                    tr("dialog.export_selected_tiles.overwrite_png", path=os.path.basename(out_path)),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if ans != QMessageBox.StandardButton.Yes:
                    return
        elif is_zip:
            if not out_path.lower().endswith(".zip"):
                out_path += ".zip"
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
                progress.setMaximum(max(1, total))
                progress.setValue(done)
                QApplication.processEvents()

        def _is_cancelled() -> bool:
            return progress is not None and progress.wasCanceled()

        try:
            if self._is_tileset_mode and self.tileset_asset is not None:
                if is_single:
                    result = export_tileset_single_image(
                        source_path=self.tileset_asset.file_path,
                        tileset_name=prefix,
                        tileset_config=self.tileset_asset.tileset_config,
                        output_png_path=out_path,
                        selected_cells=self.selected_cells if self.tileset_selected_only else None,
                        progress_callback=_on_progress,
                        cancel_check=_is_cancelled,
                    )
                else:
                    result = export_tileset_to_zip(
                        source_path=self.tileset_asset.file_path,
                        tileset_name=prefix,
                        tileset_config=self.tileset_asset.tileset_config,
                        output_zip_path=out_path,
                        selected_cells=self.selected_cells if self.tileset_selected_only else None,
                        include_empty=include_empty,
                        progress_callback=_on_progress,
                        cancel_check=_is_cancelled,
                    )
            else:
                result = export_map_selected_tiles(
                    self.project,
                    self.render_engine,
                    self.selected_cells,
                    out_path,
                    output_format="zip" if is_zip else "folder",
                    export_mode=EXPORT_MODE_SINGLE_IMAGE if is_single else EXPORT_MODE_INDIVIDUAL,
                    layer_mode=layer_mode,
                    layer_id=layer_id,
                    layer_ids=layer_ids,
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
