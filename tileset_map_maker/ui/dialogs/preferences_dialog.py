# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import sys
from typing import Any, Dict, Optional
from PyQt6.QtCore import Qt, QSettings, QSize, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QIcon
from PyQt6.QtWidgets import (
    QDialog,
    QTabWidget,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QGroupBox,
    QScrollArea,
    QRadioButton,
    QColorDialog,
    QLabel,
    QComboBox,
    QSlider,
    QSpinBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QSizePolicy,
    QApplication,
    QFileDialog,
    QMessageBox,
)

from ...core.config_manager import (
    ConfigManager,
    DEFAULT_MAP_TILE_PRESETS,
    DEFAULT_MAP_TILE_SIZE_MAX,
    DEFAULT_MAP_TILE_SIZE_MIN,
)
from ...core.shortcuts import (
    DEFAULT_SHORTCUTS,
    SHORTCUT_ORDER,
    normalize_shortcut,
    shortcut_alternatives,
)
from ...core.localization import get_localization, tr
from ...core.updater import (
    MODE_AUTO_DOWNLOAD_ASK,
    MODE_AUTO_NEXT_LAUNCH,
    MODE_MANUAL,
    MODE_NOTIFY_ONLY,
)
from ...version import APP_VERSION
from ..widgets.switch_toggle import SwitchToggle
from ..icons import IconFactory
from ..styles import apply_application_theme
from ..theme_manager import (
    DEFAULT_UI_FONT_SIZE_PT,
    MAX_UI_FONT_SIZE_PT,
    MIN_UI_FONT_SIZE_PT,
    QUICK_ACCENT_PRESETS,
    BUILTIN_INDEX_TO_ID,
    contrast_ratio,
    get_theme_manager,
    parse_color,
    parse_user_color,
    render_theme_thumbnail,
)
from .theme_editor_dialog import ThemeEditorDialog


class _ThemeGalleryListWidget(QListWidget):
    """
    Theme gallery list that dynamically sizes itself to show at least 4 full items
    (accounting for thumbnail height, font metrics, and DPI) and forwards wheel events
    to the outer QScrollArea when it cannot scroll further in that direction.
    """

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self._preferred_height: int = 248
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.MinimumExpanding)

    def update_visible_row_height(self, min_rows: int = 4) -> int:
        row_h = self.sizeHintForRow(0) if self.count() > 0 else -1
        if row_h <= 0:
            icon_h = self.iconSize().height() if not self.iconSize().isEmpty() else 44
            fm_h = self.fontMetrics().height()
            row_h = max(icon_h + 12, fm_h * 2 + 12)
        step_h = row_h + self.spacing() * 2
        frame_pad = self.frameWidth() * 2 + 8
        target_h = max(230, min_rows * step_h + frame_pad)
        self._preferred_height = target_h
        self.setMinimumHeight(target_h)
        self.setMaximumHeight(16777215)
        self.updateGeometry()
        return target_h

    def sizeHint(self) -> QSize:
        base = super().sizeHint()
        return QSize(base.width(), max(base.height(), self._preferred_height))

    def wheelEvent(self, event) -> None:
        sb = self.verticalScrollBar()
        delta = event.angleDelta().y()
        if sb is None or sb.maximum() <= sb.minimum():
            event.ignore()
            return
        if (delta > 0 and sb.value() <= sb.minimum()) or (delta < 0 and sb.value() >= sb.maximum()):
            event.ignore()
            return
        super().wheelEvent(event)


class PreferencesDialog(QDialog):
    """
    Central application preferences dialog.
    Organized into searchable categories backed by ConfigManager as the single source of truth.
    """

    preferences_applied = pyqtSignal(object)
    restore_layout_requested = pyqtSignal()

    _TAB_CATEGORIES = (
        ("maps_projects", "grid", "tab.canvas"),
        ("appearance", "palette", "tab.appearance"),
        ("tools", "brush", "tab.tools"),
        ("tilesets", "download", "tab.import"),
        ("shortcuts", "shortcuts", "tab.shortcuts"),
        ("updates", "update", "tab.updates"),
        ("general", "settings", "tab.general"),
        ("paths_export", "export", "tab.paths_export"),
        ("workspace_perf", "layout", "tab.workspace_perf"),
    )

    def __init__(
        self,
        parent: Optional[QWidget] = None,
        config_manager: Optional[ConfigManager] = None,
        update_manager=None,
    ):
        super().__init__(parent)
        self.setWindowTitle(tr("settings.title"))
        from ..dock_manager import configure_resizable_dialog
        configure_resizable_dialog(self)
        default_h = 700
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail_h = screen.availableGeometry().height()
            if avail_h > 0:
                default_h = max(580, min(720, avail_h - 60))
        self.resize(840, default_h)
        self.settings = QSettings("TileSetMapMaker", "TileSetMapMaker")
        self.config_manager = config_manager or getattr(parent, "config_manager", None) or ConfigManager()
        self.update_manager = update_manager if update_manager is not None else getattr(parent, "update_manager", None)
        self.theme_manager = get_theme_manager()
        self._initial_appearance_state = self.theme_manager.snapshot_state()
        self._initial_language = get_localization().get_language()
        self._ext_signals_connected = True
        self._pending_live_accent: Optional[str] = None
        self._live_accent_timer = QTimer(self)
        self._live_accent_timer.setSingleShot(True)
        self._live_accent_timer.setInterval(16)
        self._live_accent_timer.timeout.connect(self._flush_live_accent_preview)
        self._default_map_bg_color = "#22242a"
        self._init_ui()
        self._load_preferences()
        get_localization().languageChanged.connect(self._apply_language)

    def _apply_language(self, language: str) -> None:
        self.setWindowTitle(tr("settings.title"))
        for idx, (_cat, _icon, label_key) in enumerate(self._TAB_CATEGORIES):
            if idx < self.tab_widget.count():
                self.tab_widget.setTabText(idx, tr(label_key))
            if hasattr(self, "category_list") and idx < self.category_list.count():
                self.category_list.item(idx).setText(tr(label_key))
        self.combo_language.blockSignals(True)
        self.combo_language.setItemText(0, "English")
        self.combo_language.setItemText(1, "Polski")
        self.combo_language.setCurrentIndex(0 if get_localization().get_language() == "en" else 1)
        self.combo_language.blockSignals(False)
        self._retranslate_controls()
        self.table_shortcuts.setHorizontalHeaderLabels(
            [tr("dialog.shortcuts.tool_action"), tr("dialog.shortcuts.shortcut")]
        )
        for row in range(self.table_shortcuts.rowCount()):
            item = self.table_shortcuts.item(row, 0)
            if item:
                action_key = item.data(Qt.ItemDataRole.UserRole)
                item.setText(tr(f"dialog.shortcuts.{action_key}"))

    def _retranslate_controls(self) -> None:
        self.combo_tile_size.setItemText(0, "16×16")
        self.lbl_grid_op.setText(f"{self.slider_grid_opacity.value()}%")
        self.setWindowTitle(tr("settings.title"))
        for idx, (_cat, _icon, label_key) in enumerate(self._TAB_CATEGORIES):
            if idx < self.tab_widget.count():
                self.tab_widget.setTabText(idx, tr(label_key))
            if hasattr(self, "category_list") and idx < self.category_list.count():
                self.category_list.item(idx).setText(tr(label_key))
        if hasattr(self, "edit_settings_search"):
            self.edit_settings_search.setPlaceholderText(tr("settings.search_placeholder"))
        self.chk_show_grid.setText(tr("settings.show_grid"))
        self.chk_show_hud.setText(tr("settings.show_hud"))
        self.chk_checkerboard.setText(tr("settings.checkerboard"))
        self.combo_theme.setItemText(0, tr("theme.dark"))
        self.combo_theme.setItemText(1, tr("theme.light"))
        self.combo_theme.setItemText(2, tr("theme.contrast"))
        self.combo_theme.setItemText(3, tr("theme.forest"))
        self.grp_theme_sec.setTitle(tr("appearance.section.theme"))
        self.grp_accent_sec.setTitle(tr("appearance.section.accent"))
        self.grp_typo_sec.setTitle(tr("appearance.section.typography"))
        if hasattr(self, "lbl_general_language"):
            self.lbl_general_language.setText(tr("settings.language"))
        if hasattr(self, "lbl_general_language_note"):
            self.lbl_general_language_note.setText(tr("settings.immediate"))
        self.radio_accent_theme.setText(tr("appearance.accent.use_theme"))
        self.radio_accent_custom.setText(tr("appearance.accent.use_custom"))
        self.btn_accent_reset.setText(tr("appearance.accent.reset"))
        self.btn_font_default.setText(tr("appearance.font.default"))
        self.chk_snap_default.setText(tr("settings.snap"))
        self.spin_brush_size.setToolTip(tr("settings.brush_size"))
        if hasattr(self, "lbl_default_map_tile_size"):
            self.lbl_default_map_tile_size.setText(tr("settings.default_map_tile_size"))
            self.combo_tile_size.setToolTip(tr("settings.default_map_tile_size_tooltip"))
            custom_idx = self.combo_tile_size.findData("custom")
            if custom_idx >= 0:
                self.combo_tile_size.setItemText(custom_idx, tr("settings.tile_size_custom"))
            self.lbl_custom_tile_w.setText(tr("settings.tile_size_width"))
            self.lbl_custom_tile_h.setText(tr("settings.tile_size_height"))
        self.combo_autosave.setItemText(0, tr("autosave.minute"))
        self.combo_autosave.setItemText(1, tr("autosave.three"))
        self.combo_autosave.setItemText(2, tr("autosave.five"))
        self.combo_autosave.setItemText(3, tr("autosave.ten"))
        self.combo_autosave.setItemText(4, tr("autosave.off"))
        if hasattr(self, "btn_cancel"):
            self.btn_cancel.setText(f" {tr('button.cancel')}")
        if hasattr(self, "btn_apply"):
            self.btn_apply.setText(tr("settings.btn_apply"))
        if hasattr(self, "btn_save"):
            self.btn_save.setText(f" {tr('dialog.shortcuts.save_apply')}")
        if hasattr(self, "btn_reset_category"):
            self.btn_reset_category.setText(tr("settings.btn_reset_category"))
        if hasattr(self, "btn_reset_all"):
            self.btn_reset_all.setText(tr("settings.btn_reset_all"))
        if hasattr(self, "btn_export_config"):
            self.btn_export_config.setText(tr("settings.btn_export_config"))
        if hasattr(self, "btn_import_config"):
            self.btn_import_config.setText(tr("settings.btn_import_config"))
        if hasattr(self, "btn_reset_selected_shortcut"):
            self.btn_reset_selected_shortcut.setText(tr("settings.btn_reset_shortcut"))
        if hasattr(self, "btn_reset_all_shortcuts"):
            self.btn_reset_all_shortcuts.setText(tr("settings.btn_reset_all_shortcuts"))
        self._last_retranslated_lang = get_localization().get_language()
        self._retranslate_updates_tab()

    def _wrap_scroll(self, inner: QWidget) -> QWidget:
        wrapper = QWidget()
        v = QVBoxLayout(wrapper)
        v.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea(wrapper)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(inner)
        v.addWidget(scroll)
        return wrapper

    def _browse_dir_into(self, line_edit: QLineEdit) -> None:
        current = line_edit.text().strip()
        chosen = QFileDialog.getExistingDirectory(self, tr("settings.browse"), current)
        if chosen:
            line_edit.setText(chosen)

    def _choose_default_map_bg(self) -> None:
        color = QColorDialog.getColor(QColor(self._default_map_bg_color), self, tr("dialog.map.choose_bg"))
        if color.isValid():
            self._default_map_bg_color = color.name().lower()
            self._sync_default_map_bg_btn()

    def _sync_default_map_bg_btn(self) -> None:
        if hasattr(self, "btn_default_map_bg"):
            self.btn_default_map_bg.setText(f" {self._default_map_bg_color}")
            text_color = (
                "#ffffff"
                if contrast_ratio("#ffffff", self._default_map_bg_color)
                >= contrast_ratio("#000000", self._default_map_bg_color)
                else "#000000"
            )
            self.btn_default_map_bg.setStyleSheet(
                f"background-color: {self._default_map_bg_color}; color: {text_color}; padding: 3px 10px; border-radius: 4px;"
            )

    def _init_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(10)

        # Top cross-category search bar
        self.edit_settings_search = QLineEdit(self)
        self.edit_settings_search.setPlaceholderText(tr("settings.search_placeholder"))
        self.edit_settings_search.setClearButtonEnabled(True)
        self.edit_settings_search.textChanged.connect(self._filter_settings_search)
        main_layout.addWidget(self.edit_settings_search)

        body_layout = QHBoxLayout()
        body_layout.setSpacing(10)

        # Left category sidebar
        self.category_list = QListWidget(self)
        self.category_list.setFixedWidth(205)
        self.category_list.setIconSize(QSize(16, 16))
        self.category_list.setSpacing(2)
        body_layout.addWidget(self.category_list)

        self.tab_widget = QTabWidget(self)
        self.tab_widget.tabBar().setVisible(False)
        body_layout.addWidget(self.tab_widget, 1)
        main_layout.addLayout(body_layout, 1)

        # Tab 0: Canvas & Grid (Maps & Projects)
        canvas_inner = QWidget()
        c_layout = QFormLayout(canvas_inner)
        c_layout.setContentsMargins(12, 12, 12, 12)
        c_layout.setSpacing(10)

        self.lbl_default_map_tile_size = QLabel(tr("settings.default_map_tile_size"))
        tile_size_container = QWidget(canvas_inner)
        tile_size_v = QVBoxLayout(tile_size_container)
        tile_size_v.setContentsMargins(0, 0, 0, 0)
        tile_size_v.setSpacing(6)

        self.combo_tile_size = QComboBox(tile_size_container)
        self.combo_tile_size.setToolTip(tr("settings.default_map_tile_size_tooltip"))
        for pw, ph in DEFAULT_MAP_TILE_PRESETS:
            self.combo_tile_size.addItem(f"{pw}×{ph}", f"{pw}x{ph}")
        self.combo_tile_size.addItem(tr("settings.tile_size_custom"), "custom")
        self.combo_tile_size.currentIndexChanged.connect(self._on_default_tile_size_combo_changed)
        tile_size_v.addWidget(self.combo_tile_size)

        self.custom_tile_size_widget = QWidget(tile_size_container)
        custom_ts_row = QHBoxLayout(self.custom_tile_size_widget)
        custom_ts_row.setContentsMargins(0, 0, 0, 0)
        custom_ts_row.setSpacing(8)
        self.lbl_custom_tile_w = QLabel(tr("settings.tile_size_width"), self.custom_tile_size_widget)
        self.spin_default_map_tile_w = QSpinBox(self.custom_tile_size_widget)
        self.spin_default_map_tile_w.setRange(DEFAULT_MAP_TILE_SIZE_MIN, DEFAULT_MAP_TILE_SIZE_MAX)
        self.spin_default_map_tile_w.setSuffix(" px")
        self.spin_default_map_tile_w.setValue(32)
        self.lbl_custom_tile_h = QLabel(tr("settings.tile_size_height"), self.custom_tile_size_widget)
        self.spin_default_map_tile_h = QSpinBox(self.custom_tile_size_widget)
        self.spin_default_map_tile_h.setRange(DEFAULT_MAP_TILE_SIZE_MIN, DEFAULT_MAP_TILE_SIZE_MAX)
        self.spin_default_map_tile_h.setSuffix(" px")
        self.spin_default_map_tile_h.setValue(32)
        custom_ts_row.addWidget(self.lbl_custom_tile_w)
        custom_ts_row.addWidget(self.spin_default_map_tile_w)
        custom_ts_row.addWidget(self.lbl_custom_tile_h)
        custom_ts_row.addWidget(self.spin_default_map_tile_h)
        custom_ts_row.addStretch()
        self.custom_tile_size_widget.setVisible(False)
        tile_size_v.addWidget(self.custom_tile_size_widget)
        c_layout.addRow(self.lbl_default_map_tile_size, tile_size_container)

        self.spin_default_map_width = QSpinBox(canvas_inner)
        self.spin_default_map_width.setRange(1, 4096)
        self.spin_default_map_width.setValue(30)
        c_layout.addRow(tr("settings.default_map_width"), self.spin_default_map_width)

        self.spin_default_map_height = QSpinBox(canvas_inner)
        self.spin_default_map_height.setRange(1, 4096)
        self.spin_default_map_height.setValue(20)
        c_layout.addRow(tr("settings.default_map_height"), self.spin_default_map_height)

        self.spin_default_layer_count = QSpinBox(canvas_inner)
        self.spin_default_layer_count.setRange(1, 10)
        self.spin_default_layer_count.setValue(1)
        c_layout.addRow(tr("settings.default_layer_count"), self.spin_default_layer_count)

        self.btn_default_map_bg = QPushButton(canvas_inner)
        self.btn_default_map_bg.setIcon(IconFactory.get_icon("palette", 14))
        self.btn_default_map_bg.clicked.connect(self._choose_default_map_bg)
        self._sync_default_map_bg_btn()
        c_layout.addRow(tr("settings.default_map_bg"), self.btn_default_map_bg)

        self.chk_default_map_bg_transparent = SwitchToggle(
            tr("settings.default_map_bg_transparent"), checked=False
        )
        c_layout.addRow(self.chk_default_map_bg_transparent)

        self.spin_default_canvas_zoom = QSpinBox(canvas_inner)
        self.spin_default_canvas_zoom.setRange(25, 400)
        self.spin_default_canvas_zoom.setSingleStep(25)
        self.spin_default_canvas_zoom.setSuffix("%")
        self.spin_default_canvas_zoom.setValue(100)
        c_layout.addRow(tr("settings.default_canvas_zoom"), self.spin_default_canvas_zoom)

        self.slider_grid_opacity = QSlider(Qt.Orientation.Horizontal)
        self.slider_grid_opacity.setRange(5, 100)
        self.slider_grid_opacity.setValue(35)
        self.lbl_grid_op = QLabel("35%")
        self.slider_grid_opacity.valueChanged.connect(lambda v: self.lbl_grid_op.setText(f"{v}%"))
        op_box = QHBoxLayout()
        op_box.addWidget(self.slider_grid_opacity)
        op_box.addWidget(self.lbl_grid_op)
        c_layout.addRow(tr("settings.grid_opacity"), op_box)

        self.chk_show_grid = SwitchToggle(tr("settings.show_grid"), checked=True)
        c_layout.addRow(self.chk_show_grid)

        self.chk_show_hud = SwitchToggle(tr("settings.show_hud"), checked=False)
        c_layout.addRow(self.chk_show_hud)

        self.chk_checkerboard = SwitchToggle(tr("settings.checkerboard"), checked=True)
        c_layout.addRow(self.chk_checkerboard)

        self.combo_autosave = QComboBox()
        self.combo_autosave.addItem(tr("autosave.minute"), 1)
        self.combo_autosave.addItem(tr("autosave.three"), 3)
        self.combo_autosave.addItem(tr("autosave.five"), 5)
        self.combo_autosave.addItem(tr("autosave.ten"), 10)
        self.combo_autosave.addItem(tr("autosave.off"), 0)
        self.combo_autosave.setCurrentIndex(1)
        c_layout.addRow(tr("settings.autosave"), self.combo_autosave)

        self.chk_project_backup = SwitchToggle(tr("settings.project_backup_enabled"), checked=False)
        c_layout.addRow(self.chk_project_backup)

        self.spin_project_backup_max = QSpinBox(canvas_inner)
        self.spin_project_backup_max.setRange(1, 20)
        self.spin_project_backup_max.setValue(5)
        c_layout.addRow(tr("settings.project_backup_max_count"), self.spin_project_backup_max)

        self.tab_canvas = self._wrap_scroll(canvas_inner)
        self.tab_widget.addTab(self.tab_canvas, IconFactory.get_icon("grid", 16), tr("tab.canvas"))

        # Tab 2: Appearance (Theme, Accent Color, Typography, Language)
        self.tab_appearance = QWidget()
        a_outer = QVBoxLayout(self.tab_appearance)
        a_outer.setContentsMargins(6, 6, 6, 6)
        a_outer.setSpacing(6)

        a_scroll = QScrollArea(self.tab_appearance)
        a_scroll.setWidgetResizable(True)
        a_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        a_content = QWidget()
        a_root = QVBoxLayout(a_content)
        a_root.setContentsMargins(4, 4, 4, 4)
        a_root.setSpacing(8)

        # --- Section 1: Theme ---
        self.grp_theme_sec = QGroupBox(tr("appearance.section.theme"))
        theme_form = QFormLayout(self.grp_theme_sec)
        theme_form.setSpacing(6)

        self.combo_theme = QComboBox()
        self.combo_theme.addItems([
            tr("theme.dark"), tr("theme.light"), tr("theme.contrast"), tr("theme.forest")
        ])
        self.combo_theme.currentIndexChanged.connect(self._on_combo_theme_changed)
        theme_form.addRow(tr("settings.theme"), self.combo_theme)

        self.list_themes = _ThemeGalleryListWidget()
        self.list_themes.setIconSize(QSize(72, 44))
        self.list_themes.setSpacing(2)
        self.list_themes.update_visible_row_height(4)
        self.list_themes.itemClicked.connect(self._on_theme_list_clicked)
        self.list_themes.itemDoubleClicked.connect(lambda _it: self._edit_selected_theme())
        theme_form.addRow(tr("theme.manager.gallery"), self.list_themes)

        theme_btns = QHBoxLayout()
        theme_btns.setSpacing(4)
        self.btn_theme_new = QPushButton(tr("theme.manager.new"))
        self.btn_theme_new.clicked.connect(self._create_theme_from_selected)
        self.btn_theme_edit = QPushButton(tr("theme.manager.edit"))
        self.btn_theme_edit.clicked.connect(self._edit_selected_theme)
        self.btn_theme_dup = QPushButton(tr("theme.manager.duplicate"))
        self.btn_theme_dup.clicked.connect(self._duplicate_selected_theme)
        self.btn_theme_del = QPushButton(tr("theme.manager.delete"))
        self.btn_theme_del.clicked.connect(self._delete_selected_theme)
        self.btn_theme_import = QPushButton(tr("theme.manager.import"))
        self.btn_theme_import.clicked.connect(self._import_theme_json)
        self.btn_theme_export = QPushButton(tr("theme.manager.export"))
        self.btn_theme_export.clicked.connect(self._export_theme_json)
        self.btn_theme_reset = QPushButton(tr("theme.manager.reset_default"))
        self.btn_theme_reset.clicked.connect(self._reset_default_theme)
        for b in (
            self.btn_theme_new, self.btn_theme_edit, self.btn_theme_dup,
            self.btn_theme_del, self.btn_theme_import, self.btn_theme_export, self.btn_theme_reset
        ):
            theme_btns.addWidget(b)
        theme_btns.addStretch()
        theme_form.addRow("", theme_btns)

        self.chk_system_theme = SwitchToggle(tr("theme.manager.system_follow"), checked=False)
        self.chk_system_theme.toggled.connect(self._on_system_theme_toggled)
        theme_form.addRow(self.chk_system_theme)

        sys_pair_row = QHBoxLayout()
        self.combo_sys_light = QComboBox()
        self.combo_sys_dark = QComboBox()
        self.combo_sys_light.currentIndexChanged.connect(self._on_system_pair_changed)
        self.combo_sys_dark.currentIndexChanged.connect(self._on_system_pair_changed)
        sys_pair_row.addWidget(QLabel(tr("theme.manager.system_light")))
        sys_pair_row.addWidget(self.combo_sys_light, 1)
        sys_pair_row.addWidget(QLabel(tr("theme.manager.system_dark")))
        sys_pair_row.addWidget(self.combo_sys_dark, 1)
        theme_form.addRow("", sys_pair_row)
        a_root.addWidget(self.grp_theme_sec)

        # --- Section 2: Accent Color ---
        self.grp_accent_sec = QGroupBox(tr("appearance.section.accent"))
        acc_form = QFormLayout(self.grp_accent_sec)
        acc_form.setSpacing(6)

        mode_row = QHBoxLayout()
        self.radio_accent_theme = QRadioButton(tr("appearance.accent.use_theme"))
        self.radio_accent_custom = QRadioButton(tr("appearance.accent.use_custom"))
        self.radio_accent_theme.toggled.connect(self._on_accent_mode_toggled)
        mode_row.addWidget(self.radio_accent_theme)
        mode_row.addWidget(self.radio_accent_custom)
        mode_row.addStretch()
        acc_form.addRow(mode_row)

        picker_row = QHBoxLayout()
        picker_row.setSpacing(6)
        self.btn_accent_picker = QPushButton()
        self.btn_accent_picker.setFixedSize(30, 24)
        self.btn_accent_picker.setToolTip(tr("theme.editor.pick_color"))
        self.btn_accent_picker.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_accent_picker.clicked.connect(self._pick_custom_accent)
        picker_row.addWidget(self.btn_accent_picker)

        self.edit_accent_color = QLineEdit()
        accent_hex = self.theme_manager.get_base_active_theme().token("accent")
        accent_rgb = parse_color(accent_hex)
        self.edit_accent_color.setPlaceholderText(
            tr(
                "appearance.accent.placeholder",
                hex=accent_hex,
                r=accent_rgb.red(),
                g=accent_rgb.green(),
                b=accent_rgb.blue(),
            )
        )
        self.edit_accent_color.setFixedWidth(165)
        self.edit_accent_color.editingFinished.connect(self._on_accent_text_edited)
        picker_row.addWidget(self.edit_accent_color)

        self.btn_accent_reset = QPushButton(tr("appearance.accent.reset"))
        self.btn_accent_reset.clicked.connect(self._reset_accent_to_theme)
        picker_row.addWidget(self.btn_accent_reset)
        picker_row.addStretch()
        acc_form.addRow(tr("settings.accent"), picker_row)

        # Optional quick accent color shortcuts
        swatches_row = QHBoxLayout()
        swatches_row.setSpacing(4)
        self._accent_swatch_buttons = []
        for pname, phex in QUICK_ACCENT_PRESETS:
            sw = QPushButton()
            sw.setProperty("_tmm_skip_theme_recolor", True)
            sw.setFixedSize(22, 20)
            sw.setToolTip(f"{pname} ({phex})")
            sw.setCursor(Qt.CursorShape.PointingHandCursor)
            sw.setStyleSheet(
                f"background-color: {phex}; border: 1px solid rgba(128,128,128,0.85); border-radius: 3px;"
            )
            sw.clicked.connect(lambda _ch, c=phex: self._apply_quick_accent(c))
            swatches_row.addWidget(sw)
            self._accent_swatch_buttons.append(sw)
        swatches_row.addStretch()
        acc_form.addRow(tr("appearance.accent.quick_presets"), swatches_row)
        a_root.addWidget(self.grp_accent_sec)

        # --- Section 3: Typography ---
        self.grp_typo_sec = QGroupBox(tr("appearance.section.typography"))
        typo_form = QFormLayout(self.grp_typo_sec)
        typo_form.setSpacing(6)

        font_row = QHBoxLayout()
        font_row.setSpacing(6)
        self.spin_font_size = QSpinBox()
        self.spin_font_size.setRange(MIN_UI_FONT_SIZE_PT, MAX_UI_FONT_SIZE_PT)
        self.spin_font_size.setSuffix(" pt")
        self.spin_font_size.setValue(DEFAULT_UI_FONT_SIZE_PT)
        self.spin_font_size.valueChanged.connect(self._on_font_size_changed)
        font_row.addWidget(self.spin_font_size)

        for lbl_key, pt_val in (
            ("appearance.font.small", 9),
            ("appearance.font.medium", 10),
            ("appearance.font.large", 12),
            ("appearance.font.xl", 14),
        ):
            pb = QPushButton(tr(lbl_key))
            pb.clicked.connect(lambda _ch, pv=pt_val: self.spin_font_size.setValue(pv))
            font_row.addWidget(pb)

        self.btn_font_default = QPushButton(tr("appearance.font.default"))
        self.btn_font_default.clicked.connect(lambda: self.spin_font_size.setValue(DEFAULT_UI_FONT_SIZE_PT))
        font_row.addWidget(self.btn_font_default)
        font_row.addStretch()
        typo_form.addRow(tr("settings.font_size"), font_row)

        self.lbl_font_preview = QLabel(tr("appearance.font.preview_sample", pt=DEFAULT_UI_FONT_SIZE_PT))
        typo_form.addRow(tr("appearance.font.preview"), self.lbl_font_preview)
        a_root.addWidget(self.grp_typo_sec)

        # --- Section 4: Linux Multi-Monitor Compatibility (opt-in, never forced) ---
        self.chk_linux_xwayland: Optional[SwitchToggle] = None
        if sys.platform.startswith("linux"):
            self.grp_linux_compat = QGroupBox(tr("settings.linux_multimonitor.section"))
            lc_layout = QVBoxLayout(self.grp_linux_compat)
            lc_layout.setSpacing(6)
            self.chk_linux_xwayland = SwitchToggle(
                tr("settings.linux_multimonitor.prefer_xwayland"),
                checked=self.settings.value("workspace/linux_prefer_xwayland", False, type=bool),
            )
            self.chk_linux_xwayland.setToolTip(tr("settings.linux_multimonitor.prefer_xwayland_tooltip"))
            lc_layout.addWidget(self.chk_linux_xwayland)
            lbl_lc_note = QLabel(tr("settings.linux_multimonitor.note"))
            lbl_lc_note.setWordWrap(True)
            lbl_lc_note.setObjectName("MutedLabel")
            lc_layout.addWidget(lbl_lc_note)
            a_root.addWidget(self.grp_linux_compat)

        a_root.addStretch()
        a_scroll.setWidget(a_content)
        a_outer.addWidget(a_scroll)
        self._refresh_theme_gallery()

        self.tab_widget.addTab(self.tab_appearance, IconFactory.get_icon("palette", 16), tr("tab.appearance"))

        # Tab 2: Tools & Editing
        tools_inner = QWidget()
        t_layout = QFormLayout(tools_inner)
        t_layout.setContentsMargins(12, 12, 12, 12)
        t_layout.setSpacing(10)

        self.spin_brush_size = QSpinBox(tools_inner)
        self.spin_brush_size.setRange(1, 10)
        self.spin_brush_size.setValue(1)
        t_layout.addRow(tr("settings.brush_size"), self.spin_brush_size)

        self.spin_eraser_size = QSpinBox(tools_inner)
        self.spin_eraser_size.setRange(1, 10)
        self.spin_eraser_size.setValue(1)
        t_layout.addRow(tr("settings.eraser_size"), self.spin_eraser_size)

        self.chk_show_brush_preview = SwitchToggle(tr("settings.show_brush_preview"), checked=True)
        t_layout.addRow(self.chk_show_brush_preview)

        self.chk_show_eraser_preview = SwitchToggle(tr("settings.show_eraser_preview"), checked=True)
        t_layout.addRow(self.chk_show_eraser_preview)

        self.slider_brush_preview_op = QSlider(Qt.Orientation.Horizontal, tools_inner)
        self.slider_brush_preview_op.setRange(15, 100)
        self.slider_brush_preview_op.setValue(60)
        self.lbl_brush_preview_op = QLabel("60%")
        self.slider_brush_preview_op.valueChanged.connect(lambda v: self.lbl_brush_preview_op.setText(f"{v}%"))
        bp_box = QHBoxLayout()
        bp_box.addWidget(self.slider_brush_preview_op)
        bp_box.addWidget(self.lbl_brush_preview_op)
        t_layout.addRow(tr("settings.brush_preview_opacity"), bp_box)

        self.combo_rmb_action = QComboBox(tools_inner)
        self.combo_rmb_action.addItem(tr("settings.rmb_erase"), "erase")
        self.combo_rmb_action.addItem(tr("settings.rmb_eyedropper"), "eyedropper")
        self.combo_rmb_action.addItem(tr("settings.rmb_pan"), "pan")
        t_layout.addRow(tr("settings.right_click_action"), self.combo_rmb_action)

        self.combo_wheel_mode = QComboBox(tools_inner)
        self.combo_wheel_mode.addItem(tr("settings.wheel_zoom"), "zoom")
        self.combo_wheel_mode.addItem(tr("settings.wheel_scroll"), "scroll")
        t_layout.addRow(tr("settings.mouse_wheel_mode"), self.combo_wheel_mode)

        self.spin_zoom_speed = QSpinBox(tools_inner)
        self.spin_zoom_speed.setRange(5, 50)
        self.spin_zoom_speed.setSuffix("%")
        self.spin_zoom_speed.setValue(15)
        t_layout.addRow(tr("settings.zoom_speed"), self.spin_zoom_speed)

        self.combo_rot_step = QComboBox(tools_inner)
        self.combo_rot_step.addItem("90°", 90)
        self.combo_rot_step.addItem("45°", 45)
        self.combo_rot_step.addItem("15°", 15)
        t_layout.addRow(tr("settings.rotation"), self.combo_rot_step)

        self.chk_snap_default = SwitchToggle(tr("settings.snap"), checked=False)
        t_layout.addRow(self.chk_snap_default)

        self.spin_undo_limit = QSpinBox(tools_inner)
        self.spin_undo_limit.setRange(10, 500)
        self.spin_undo_limit.setSingleStep(10)
        self.spin_undo_limit.setValue(100)
        t_layout.addRow(tr("settings.undo_history_limit"), self.spin_undo_limit)

        self.tab_tools = self._wrap_scroll(tools_inner)
        self.tab_widget.addTab(self.tab_tools, IconFactory.get_icon("brush", 16), tr("tab.tools"))

        # Tab 3: Tileset Import & Preview
        import_inner = QWidget()
        i_layout = QFormLayout(import_inner)
        i_layout.setContentsMargins(12, 12, 12, 12)
        i_layout.setSpacing(10)

        self.spin_imp_width = QSpinBox()
        self.spin_imp_width.setRange(4, 512)
        self.spin_imp_width.setValue(32)
        i_layout.addRow(tr("settings.import_width"), self.spin_imp_width)

        self.spin_imp_height = QSpinBox()
        self.spin_imp_height.setRange(4, 512)
        self.spin_imp_height.setValue(32)
        i_layout.addRow(tr("settings.import_height"), self.spin_imp_height)

        # Quick preset buttons (unified responsive balanced grid: 6×1 -> 3×2 -> 2×3)
        from ..widgets.responsive_flow_layout import ResponsivePresetButtonGroup

        self.import_preset_group = ResponsivePresetButtonGroup(
            [(16, 16), (24, 24), (32, 32), (32, 48), (48, 48), (64, 64)],
            self._set_import_dims,
            parent=import_inner,
            unit_suffix="px",
            checkable=True,
        )
        self.spin_imp_width.valueChanged.connect(
            lambda *_: self.import_preset_group.set_active_size(
                self.spin_imp_width.value(), self.spin_imp_height.value()
            )
        )
        self.spin_imp_height.valueChanged.connect(
            lambda *_: self.import_preset_group.set_active_size(
                self.spin_imp_width.value(), self.spin_imp_height.value()
            )
        )
        i_layout.addRow(tr("settings.import_presets"), self.import_preset_group)

        self.spin_imp_margin_x = QSpinBox()
        self.spin_imp_margin_x.setRange(0, 128)
        self.spin_imp_margin_x.setValue(0)
        i_layout.addRow(tr("settings.margin_x"), self.spin_imp_margin_x)

        self.spin_imp_margin_y = QSpinBox()
        self.spin_imp_margin_y.setRange(0, 128)
        self.spin_imp_margin_y.setValue(0)
        i_layout.addRow(tr("settings.margin_y"), self.spin_imp_margin_y)

        self.spin_imp_spacing_x = QSpinBox()
        self.spin_imp_spacing_x.setRange(0, 64)
        self.spin_imp_spacing_x.setValue(0)
        i_layout.addRow(tr("settings.spacing_x"), self.spin_imp_spacing_x)

        self.spin_imp_spacing_y = QSpinBox()
        self.spin_imp_spacing_y.setRange(0, 64)
        self.spin_imp_spacing_y.setValue(0)
        i_layout.addRow(tr("settings.spacing_y"), self.spin_imp_spacing_y)

        self.chk_imp_skip_single = SwitchToggle(tr("settings.skip_import"), checked=False)
        i_layout.addRow(self.chk_imp_skip_single)

        self.edit_tileset_import_dir = QLineEdit(import_inner)
        btn_browse_ts_dir = QPushButton(tr("settings.browse"), import_inner)
        btn_browse_ts_dir.clicked.connect(lambda: self._browse_dir_into(self.edit_tileset_import_dir))
        ts_dir_row = QHBoxLayout()
        ts_dir_row.addWidget(self.edit_tileset_import_dir, 1)
        ts_dir_row.addWidget(btn_browse_ts_dir)
        i_layout.addRow(tr("settings.default_tileset_import_dir"), ts_dir_row)

        self.chk_tileset_preview_grid = SwitchToggle(tr("settings.tileset_preview_show_grid"), checked=True)
        i_layout.addRow(self.chk_tileset_preview_grid)

        self.spin_tileset_preview_zoom = QSpinBox(import_inner)
        self.spin_tileset_preview_zoom.setRange(50, 400)
        self.spin_tileset_preview_zoom.setSingleStep(25)
        self.spin_tileset_preview_zoom.setSuffix("%")
        self.spin_tileset_preview_zoom.setValue(100)
        i_layout.addRow(tr("settings.tileset_preview_default_zoom"), self.spin_tileset_preview_zoom)

        self.tab_import = self._wrap_scroll(import_inner)
        self.tab_widget.addTab(self.tab_import, IconFactory.get_icon("download", 16), tr("tab.import"))

        # Tab 4: Keyboard Shortcuts
        self.tab_shortcuts = QWidget()
        s_layout = QVBoxLayout(self.tab_shortcuts)
        s_layout.setContentsMargins(8, 8, 8, 8)
        s_layout.setSpacing(6)

        self.filter_shortcuts = QLineEdit()
        self.filter_shortcuts.setPlaceholderText(tr("dialog.shortcuts.filter"))
        self.filter_shortcuts.textChanged.connect(self._filter_shortcuts_table)
        s_layout.addWidget(self.filter_shortcuts)

        self.table_shortcuts = QTableWidget()
        self.table_shortcuts.setColumnCount(2)
        self.table_shortcuts.setHorizontalHeaderLabels(
            [tr("dialog.shortcuts.tool_action"), tr("dialog.shortcuts.shortcut")]
        )
        self.table_shortcuts.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table_shortcuts.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        s_layout.addWidget(self.table_shortcuts)

        sc_btn_row = QHBoxLayout()
        self.btn_reset_selected_shortcut = QPushButton(tr("settings.btn_reset_shortcut"))
        self.btn_reset_selected_shortcut.clicked.connect(self._reset_selected_shortcut)
        self.btn_reset_all_shortcuts = QPushButton(tr("settings.btn_reset_all_shortcuts"))
        self.btn_reset_all_shortcuts.clicked.connect(self._reset_all_shortcuts)
        sc_btn_row.addWidget(self.btn_reset_selected_shortcut)
        sc_btn_row.addWidget(self.btn_reset_all_shortcuts)
        sc_btn_row.addStretch()
        s_layout.addLayout(sc_btn_row)

        self._populate_shortcuts_table()
        self.tab_widget.addTab(
            self.tab_shortcuts, IconFactory.get_icon("shortcuts", 16), tr("tab.shortcuts")
        )

        # Tab 5: Automatic Updates
        self._build_updates_tab()

        # Tab 6: General / Startup (includes Language at top)
        gen_inner = QWidget()
        g_layout = QFormLayout(gen_inner)
        g_layout.setContentsMargins(12, 12, 12, 12)
        g_layout.setSpacing(10)

        self.lbl_general_language = QLabel(tr("settings.language"), gen_inner)
        lang_box = QWidget(gen_inner)
        lang_v = QVBoxLayout(lang_box)
        lang_v.setContentsMargins(0, 0, 0, 0)
        lang_v.setSpacing(4)
        self.combo_language = QComboBox(lang_box)
        self.combo_language.addItem("English", "en")
        self.combo_language.addItem("Polski", "pl")
        current = get_localization().get_language()
        self.combo_language.setCurrentIndex(0 if current == "en" else 1)
        self.combo_language.currentIndexChanged.connect(
            lambda: get_localization().set_language(self.combo_language.currentData(), persist=False)
        )
        self.lbl_general_language_note = QLabel(tr("settings.immediate"), lang_box)
        self.lbl_general_language_note.setWordWrap(True)
        lang_v.addWidget(self.combo_language)
        lang_v.addWidget(self.lbl_general_language_note)
        g_layout.addRow(self.lbl_general_language, lang_box)

        self.combo_startup_behavior = QComboBox(gen_inner)
        self.combo_startup_behavior.addItem(tr("settings.startup_new_map"), "new_map")
        self.combo_startup_behavior.addItem(tr("settings.startup_restore_last"), "restore_last")
        g_layout.addRow(tr("settings.startup_behavior"), self.combo_startup_behavior)

        self.edit_default_projects_dir = QLineEdit(gen_inner)
        btn_browse_proj_dir = QPushButton(tr("settings.browse"), gen_inner)
        btn_browse_proj_dir.clicked.connect(lambda: self._browse_dir_into(self.edit_default_projects_dir))
        proj_dir_row = QHBoxLayout()
        proj_dir_row.addWidget(self.edit_default_projects_dir, 1)
        proj_dir_row.addWidget(btn_browse_proj_dir)
        g_layout.addRow(tr("settings.default_projects_dir"), proj_dir_row)

        self.spin_recent_projects_limit = QSpinBox(gen_inner)
        self.spin_recent_projects_limit.setRange(3, 30)
        self.spin_recent_projects_limit.setValue(10)
        g_layout.addRow(tr("settings.recent_projects_limit"), self.spin_recent_projects_limit)

        self.tab_general = self._wrap_scroll(gen_inner)
        self.tab_widget.addTab(self.tab_general, IconFactory.get_icon("settings", 16), tr("tab.general"))

        # Tab 7: Paths & Export
        pe_inner = QWidget()
        pe_layout = QFormLayout(pe_inner)
        pe_layout.setContentsMargins(12, 12, 12, 12)
        pe_layout.setSpacing(10)

        self.combo_paths_default_mode = QComboBox(pe_inner)
        self.combo_paths_default_mode.addItem(tr("settings.paths_mode_auto"), "auto")
        self.combo_paths_default_mode.addItem(tr("settings.paths_mode_prebuilt"), "prebuilt")
        self.combo_paths_default_mode.addItem(tr("settings.paths_mode_synthesis"), "synthesis")
        pe_layout.addRow(tr("settings.paths_default_mode"), self.combo_paths_default_mode)

        self.spin_paths_default_width = QSpinBox(pe_inner)
        self.spin_paths_default_width.setRange(1, 5)
        self.spin_paths_default_width.setValue(1)
        pe_layout.addRow(tr("settings.paths_default_width"), self.spin_paths_default_width)

        self.chk_paths_show_grid = SwitchToggle(tr("settings.paths_show_grid"), checked=True)
        pe_layout.addRow(self.chk_paths_show_grid)

        self.edit_export_default_dir = QLineEdit(pe_inner)
        btn_browse_exp_dir = QPushButton(tr("settings.browse"), pe_inner)
        btn_browse_exp_dir.clicked.connect(lambda: self._browse_dir_into(self.edit_export_default_dir))
        exp_dir_row = QHBoxLayout()
        exp_dir_row.addWidget(self.edit_export_default_dir, 1)
        exp_dir_row.addWidget(btn_browse_exp_dir)
        pe_layout.addRow(tr("settings.export_default_dir"), exp_dir_row)

        self.combo_export_default_mode = QComboBox(pe_inner)
        self.combo_export_default_mode.addItem(tr("settings.export_mode_individual"), "individual")
        self.combo_export_default_mode.addItem(tr("settings.export_mode_single"), "single")
        pe_layout.addRow(tr("settings.export_default_mode"), self.combo_export_default_mode)

        self.chk_export_skip_empty = SwitchToggle(tr("settings.export_skip_empty"), checked=True)
        pe_layout.addRow(self.chk_export_skip_empty)

        self.edit_export_prefix = QLineEdit(pe_inner)
        self.edit_export_prefix.setText(tr("settings.export_default_prefix_value"))
        pe_layout.addRow(tr("settings.export_default_prefix"), self.edit_export_prefix)

        self.tab_paths_export = self._wrap_scroll(pe_inner)
        self.tab_widget.addTab(self.tab_paths_export, IconFactory.get_icon("export", 16), tr("tab.paths_export"))

        # Tab 8: Workspace & Performance
        wp_inner = QWidget()
        wp_layout = QFormLayout(wp_inner)
        wp_layout.setContentsMargins(12, 12, 12, 12)
        wp_layout.setSpacing(10)

        self.chk_remember_workspace = SwitchToggle(tr("settings.remember_workspace_layout"), checked=True)
        wp_layout.addRow(self.chk_remember_workspace)

        self.chk_show_diagnostics = SwitchToggle(tr("settings.show_diagnostics_status"), checked=False)
        wp_layout.addRow(self.chk_show_diagnostics)

        self.spin_tile_cache_mb = QSpinBox(wp_inner)
        self.spin_tile_cache_mb.setRange(32, 1024)
        self.spin_tile_cache_mb.setSingleStep(32)
        self.spin_tile_cache_mb.setSuffix(" MiB")
        self.spin_tile_cache_mb.setValue(128)
        wp_layout.addRow(tr("settings.tile_cache_limit_mb"), self.spin_tile_cache_mb)

        self.chk_pause_anim_inactive = SwitchToggle(tr("settings.pause_animations_inactive"), checked=True)
        wp_layout.addRow(self.chk_pause_anim_inactive)

        from ...core.native_bridge import get_native_status
        native_info = get_native_status()
        backend_label = (
            f"Rust Core (tmm_native v{native_info.get('version', '?')})"
            if native_info.get("available")
            else "Python Fallback"
        )
        self.lbl_active_backend_val = QLabel(backend_label, wp_inner)
        self.lbl_active_backend_val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        wp_layout.addRow(tr("settings.active_backend_label"), self.lbl_active_backend_val)

        self.btn_restore_layout = QPushButton(tr("settings.restore_default_layout_btn"), wp_inner)
        self.btn_restore_layout.setIcon(IconFactory.get_icon("layout", 14))
        self.btn_restore_layout.clicked.connect(self.restore_layout_requested.emit)
        wp_layout.addRow("", self.btn_restore_layout)

        cfg_io_row = QHBoxLayout()
        self.btn_export_config = QPushButton(tr("settings.btn_export_config"), wp_inner)
        self.btn_export_config.clicked.connect(self._on_export_config)
        self.btn_import_config = QPushButton(tr("settings.btn_import_config"), wp_inner)
        self.btn_import_config.clicked.connect(self._on_import_config)
        cfg_io_row.addWidget(self.btn_export_config)
        cfg_io_row.addWidget(self.btn_import_config)
        cfg_io_row.addStretch()
        wp_layout.addRow("", cfg_io_row)

        self.tab_workspace_perf = self._wrap_scroll(wp_inner)
        self.tab_widget.addTab(
            self.tab_workspace_perf, IconFactory.get_icon("layout", 16), tr("tab.workspace_perf")
        )

        # Populate left sidebar synchronized with tab_widget
        for idx, (_cat, icon_name, label_key) in enumerate(self._TAB_CATEGORIES):
            item = QListWidgetItem(IconFactory.get_icon(icon_name, 16), tr(label_key))
            item.setData(Qt.ItemDataRole.UserRole, idx)
            self.category_list.addItem(item)
        self.category_list.setCurrentRow(0)
        self.category_list.currentRowChanged.connect(self._on_category_row_changed)

        # Bottom Action Buttons (Reset Category, Reset All | Cancel, Apply, Save)
        btn_layout = QHBoxLayout()
        self.btn_reset_category = QPushButton(tr("settings.btn_reset_category"))
        self.btn_reset_category.clicked.connect(self._on_reset_current_category)
        btn_layout.addWidget(self.btn_reset_category)

        self.btn_reset_all = QPushButton(tr("settings.btn_reset_all"))
        self.btn_reset_all.clicked.connect(self._on_reset_all_settings)
        btn_layout.addWidget(self.btn_reset_all)

        btn_layout.addStretch()

        self.btn_cancel = QPushButton(f" {tr('button.cancel')}")
        self.btn_cancel.setIcon(IconFactory.get_icon("close", 14))
        self.btn_cancel.clicked.connect(self.reject)
        btn_layout.addWidget(self.btn_cancel)

        self.btn_apply = QPushButton(tr("settings.btn_apply"))
        self.btn_apply.clicked.connect(self._apply_without_closing)
        btn_layout.addWidget(self.btn_apply)

        self.btn_save = QPushButton(f" {tr('dialog.shortcuts.save_apply')}")
        self.btn_save.setIcon(IconFactory.get_icon("save", 16))
        self.btn_save.setProperty("class", "primary")
        self.btn_save.clicked.connect(self._save_and_accept)
        btn_layout.addWidget(self.btn_save)

        main_layout.addLayout(btn_layout)

    def _on_category_row_changed(self, row: int) -> None:
        if 0 <= row < self.tab_widget.count():
            self.tab_widget.setCurrentIndex(row)

    def _filter_settings_search(self, query: str) -> None:
        q = query.strip().casefold()
        first_visible = -1
        for idx in range(self.category_list.count()):
            item = self.category_list.item(idx)
            if not q:
                item.setHidden(False)
                continue
            tab_w = self.tab_widget.widget(idx)
            haystack = [item.text().casefold()]
            if tab_w is not None:
                for lbl in tab_w.findChildren(QLabel):
                    t = lbl.text()
                    if t:
                        haystack.append(t.casefold())
                for btn in tab_w.findChildren(QPushButton):
                    t = btn.text()
                    if t:
                        haystack.append(t.casefold())
                for sw in tab_w.findChildren(SwitchToggle):
                    t = sw.text()
                    if t:
                        haystack.append(t.casefold())
                for grp in tab_w.findChildren(QGroupBox):
                    t = grp.title()
                    if t:
                        haystack.append(t.casefold())
            matched = any(q in chunk for chunk in haystack)
            item.setHidden(not matched)
            if matched and first_visible < 0:
                first_visible = idx
        if q and first_visible >= 0:
            self.category_list.setCurrentRow(first_visible)

    def _reset_selected_shortcut(self) -> None:
        row = self.table_shortcuts.currentRow()
        if row < 0:
            return
        act_item = self.table_shortcuts.item(row, 0)
        key_item = self.table_shortcuts.item(row, 1)
        if act_item is not None and key_item is not None:
            action_key = act_item.data(Qt.ItemDataRole.UserRole)
            if action_key in DEFAULT_SHORTCUTS:
                key_item.setText(DEFAULT_SHORTCUTS[action_key])

    def _reset_all_shortcuts(self) -> None:
        for r in range(self.table_shortcuts.rowCount()):
            act_item = self.table_shortcuts.item(r, 0)
            key_item = self.table_shortcuts.item(r, 1)
            if act_item is not None and key_item is not None:
                action_key = act_item.data(Qt.ItemDataRole.UserRole)
                if action_key in DEFAULT_SHORTCUTS:
                    key_item.setText(DEFAULT_SHORTCUTS[action_key])

    def _on_reset_current_category(self) -> None:
        idx = self.tab_widget.currentIndex()
        if not (0 <= idx < len(self._TAB_CATEGORIES)):
            return
        category = self._TAB_CATEGORIES[idx][0]
        if category == "shortcuts":
            self._reset_all_shortcuts()
            return
        if category == "appearance":
            self.theme_manager.set_system_follow(False, persist=False)
            self.theme_manager.set_accent_override("theme", persist=False)
            self.theme_manager.set_ui_font_size(12, persist=False)
            self.theme_manager.set_active_theme("dark", persist=False)
        self.config_manager.reset_category(category)
        self._load_preferences()

    def _on_reset_all_settings(self) -> None:
        ans = QMessageBox.question(
            self,
            tr("settings.reset_all_confirm_title"),
            tr("settings.reset_all_confirm_body"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        self.config_manager.reset_all_app_settings()
        self._reset_all_shortcuts()
        self.theme_manager.set_system_follow(False, persist=False)
        self.theme_manager.set_accent_override("theme", persist=False)
        self.theme_manager.set_ui_font_size(12, persist=False)
        self.theme_manager.set_active_theme("dark", persist=False)
        self._load_preferences()

    def _on_export_config(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("settings.btn_export_config"),
            "tileset_map_maker_settings.json",
            tr("settings.config_file_filter"),
        )
        if not path:
            return
        if self.config_manager.export_preferences(path):
            QMessageBox.information(self, tr("settings.title"), tr("settings.export_success"))

    def _on_import_config(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            tr("settings.btn_import_config"),
            "",
            tr("settings.config_file_filter"),
        )
        if not path:
            return
        if self.config_manager.import_preferences(path):
            self._load_preferences()
            QMessageBox.information(self, tr("settings.title"), tr("settings.import_success"))
        else:
            QMessageBox.warning(self, tr("settings.title"), tr("settings.import_error"))

    def _populate_shortcuts_table(self) -> None:
        saved = self.settings.value("keyboard_shortcuts", {}, type=dict)
        values = dict(DEFAULT_SHORTCUTS)
        if isinstance(saved, dict):
            values.update(saved)
        shortcuts = [
            (key, values[key])
            for key in SHORTCUT_ORDER
            if key in values
        ]
        self.table_shortcuts.setRowCount(len(shortcuts))
        for r, (action_key, key) in enumerate(shortcuts):
            it_act = QTableWidgetItem(tr(f"dialog.shortcuts.{action_key}"))
            it_act.setFlags(it_act.flags() & ~Qt.ItemFlag.ItemIsEditable)
            it_act.setData(Qt.ItemDataRole.UserRole, action_key)
            it_key = QTableWidgetItem(key)
            self.table_shortcuts.setItem(r, 0, it_act)
            self.table_shortcuts.setItem(r, 1, it_key)

    def _set_import_dims(self, w: int, h: int) -> None:
        self.spin_imp_width.setValue(w)
        self.spin_imp_height.setValue(h)

    def _filter_shortcuts_table(self, query: str) -> None:
        q = query.strip().lower()
        for r in range(self.table_shortcuts.rowCount()):
            act = self.table_shortcuts.item(r, 0).text().lower()
            key = self.table_shortcuts.item(r, 1).text().lower()
            visible = (q in act) or (q in key)
            self.table_shortcuts.setRowHidden(r, not visible)

    def _on_default_tile_size_combo_changed(self, _index: int) -> None:
        data = self.combo_tile_size.currentData()
        is_custom = data == "custom"
        self.custom_tile_size_widget.setVisible(is_custom)
        if isinstance(data, str) and "x" in data:
            pw_s, ph_s = data.split("x", 1)
            self.spin_default_map_tile_w.setValue(int(pw_s))
            self.spin_default_map_tile_h.setValue(int(ph_s))

    def get_selected_default_map_tile_size(self) -> tuple[int, int]:
        data = self.combo_tile_size.currentData()
        if isinstance(data, str) and "x" in data:
            pw_s, ph_s = data.split("x", 1)
            return (int(pw_s), int(ph_s))
        return (
            self.spin_default_map_tile_w.value(),
            self.spin_default_map_tile_h.value(),
        )

    def _load_preferences(self) -> None:
        cfg = self.config_manager

        # Maps & Projects / Canvas & Grid
        def_tw, def_th = cfg.get_default_map_tile_size()
        self.spin_default_map_tile_w.setValue(def_tw)
        self.spin_default_map_tile_h.setValue(def_th)
        preset_idx = self.combo_tile_size.findData(f"{def_tw}x{def_th}")
        if preset_idx >= 0:
            self.combo_tile_size.setCurrentIndex(preset_idx)
            self.custom_tile_size_widget.setVisible(False)
        else:
            custom_idx = self.combo_tile_size.findData("custom")
            self.combo_tile_size.setCurrentIndex(custom_idx if custom_idx >= 0 else 0)
            self.custom_tile_size_widget.setVisible(True)

        self.spin_default_map_width.setValue(int(cfg.get_app_setting("default_map_width", 30)))
        self.spin_default_map_height.setValue(int(cfg.get_app_setting("default_map_height", 20)))
        self.spin_default_layer_count.setValue(int(cfg.get_app_setting("default_layer_count", 1)))
        self._default_map_bg_color = str(cfg.get_app_setting("default_map_bg_color", "#22242a"))
        self._sync_default_map_bg_btn()
        self.chk_default_map_bg_transparent.setChecked(
            bool(cfg.get_app_setting("default_map_bg_transparent", False))
        )
        self.spin_default_canvas_zoom.setValue(int(cfg.get_app_setting("default_canvas_zoom", 100)))

        op = int(cfg.get_app_setting("grid_opacity", 35))
        self.slider_grid_opacity.setValue(op)
        self.lbl_grid_op.setText(f"{op}%")

        self.chk_show_grid.setChecked(bool(cfg.get_app_setting("show_grid", True)))
        self.chk_show_hud.setChecked(bool(cfg.get_app_setting("show_hud", False)))
        self.chk_checkerboard.setChecked(bool(cfg.get_app_setting("checkerboard", True)))

        as_min = int(cfg.get_app_setting("autosave_interval", 3))
        as_idx = self.combo_autosave.findData(as_min)
        self.combo_autosave.setCurrentIndex(as_idx if as_idx >= 0 else 1)

        self.chk_project_backup.setChecked(bool(cfg.get_app_setting("project_backup_enabled", False)))
        self.spin_project_backup_max.setValue(int(cfg.get_app_setting("project_backup_max_count", 5)))

        # Appearance
        th_idx = self.settings.value("theme_idx", self.theme_manager.get_active_builtin_index(), type=int)
        self.combo_theme.blockSignals(True)
        self.combo_theme.setCurrentIndex(th_idx if 0 <= th_idx < 4 else 0)
        self.combo_theme.blockSignals(False)
        self.chk_system_theme.blockSignals(True)
        self.chk_system_theme.setChecked(self.theme_manager.is_system_follow_enabled())
        self.chk_system_theme.blockSignals(False)
        self._refresh_theme_gallery()

        acc_mode = self.theme_manager.get_accent_mode()
        self.radio_accent_theme.blockSignals(True)
        self.radio_accent_custom.blockSignals(True)
        self.radio_accent_custom.setChecked(acc_mode == "custom")
        self.radio_accent_theme.setChecked(acc_mode != "custom")
        self.radio_accent_theme.blockSignals(False)
        self.radio_accent_custom.blockSignals(False)
        self._sync_accent_controls_ui()

        pt = self.theme_manager.get_ui_font_size()
        self.spin_font_size.blockSignals(True)
        self.spin_font_size.setValue(pt)
        self.spin_font_size.blockSignals(False)
        self._update_font_preview(pt)

        # Tools & Editing
        self.spin_brush_size.setValue(int(cfg.get_app_setting("brush_size", 1)))
        self.spin_eraser_size.setValue(int(cfg.get_app_setting("eraser_size", 1)))
        self.chk_show_brush_preview.setChecked(bool(cfg.get_app_setting("show_brush_preview", True)))
        self.chk_show_eraser_preview.setChecked(bool(cfg.get_app_setting("show_eraser_preview", True)))
        bp_op = int(cfg.get_app_setting("brush_preview_opacity", 60))
        self.slider_brush_preview_op.setValue(bp_op)
        self.lbl_brush_preview_op.setText(f"{bp_op}%")
        rmb_idx = self.combo_rmb_action.findData(str(cfg.get_app_setting("right_click_action", "erase")))
        self.combo_rmb_action.setCurrentIndex(rmb_idx if rmb_idx >= 0 else 0)
        wheel_idx = self.combo_wheel_mode.findData(str(cfg.get_app_setting("mouse_wheel_mode", "zoom")))
        self.combo_wheel_mode.setCurrentIndex(wheel_idx if wheel_idx >= 0 else 0)
        self.spin_zoom_speed.setValue(int(cfg.get_app_setting("zoom_speed", 15)))
        rot_val = int(cfg.get_app_setting("rotation_step", 90))
        rot_idx = self.combo_rot_step.findData(rot_val)
        self.combo_rot_step.setCurrentIndex(rot_idx if rot_idx >= 0 else 0)
        self.chk_snap_default.setChecked(bool(cfg.get_app_setting("snap_default", False)))
        self.spin_undo_limit.setValue(int(cfg.get_app_setting("undo_history_limit", 100)))

        # Tileset Import & Preview
        imp_cfg = cfg.get_import_settings()
        self.spin_imp_width.setValue(imp_cfg.get("default_tile_width", 32))
        self.spin_imp_height.setValue(imp_cfg.get("default_tile_height", 32))
        self.import_preset_group.set_active_size(
            self.spin_imp_width.value(), self.spin_imp_height.value()
        )
        self.spin_imp_margin_x.setValue(imp_cfg.get("default_margin_x", 0))
        self.spin_imp_margin_y.setValue(imp_cfg.get("default_margin_y", 0))
        self.spin_imp_spacing_x.setValue(imp_cfg.get("default_spacing_x", 0))
        self.spin_imp_spacing_y.setValue(imp_cfg.get("default_spacing_y", 0))
        self.chk_imp_skip_single.setChecked(imp_cfg.get("skip_dialog_on_single", False))
        self.edit_tileset_import_dir.setText(str(cfg.get_app_setting("default_tileset_import_dir", "") or ""))
        self.chk_tileset_preview_grid.setChecked(bool(cfg.get_app_setting("tileset_preview_show_grid", True)))
        self.spin_tileset_preview_zoom.setValue(int(cfg.get_app_setting("tileset_preview_default_zoom", 100)))

        # General / Startup (including Language)
        lang_val = str(cfg.get_app_setting("language", "en"))
        self.combo_language.blockSignals(True)
        lang_idx = self.combo_language.findData(lang_val)
        self.combo_language.setCurrentIndex(lang_idx if lang_idx >= 0 else 0)
        self.combo_language.blockSignals(False)
        sb_idx = self.combo_startup_behavior.findData(str(cfg.get_app_setting("startup_behavior", "new_map")))
        self.combo_startup_behavior.setCurrentIndex(sb_idx if sb_idx >= 0 else 0)
        self.edit_default_projects_dir.setText(str(cfg.get_app_setting("default_projects_dir", "") or ""))
        self.spin_recent_projects_limit.setValue(int(cfg.get_app_setting("recent_projects_limit", 10)))

        # Paths & Export
        pm_idx = self.combo_paths_default_mode.findData(str(cfg.get_app_setting("paths_default_mode", "auto")))
        self.combo_paths_default_mode.setCurrentIndex(pm_idx if pm_idx >= 0 else 0)
        self.spin_paths_default_width.setValue(int(cfg.get_app_setting("paths_default_width", 1)))
        self.chk_paths_show_grid.setChecked(bool(cfg.get_app_setting("paths_show_grid", True)))
        self.edit_export_default_dir.setText(str(cfg.get_app_setting("export_default_dir", "") or ""))
        em_idx = self.combo_export_default_mode.findData(str(cfg.get_app_setting("export_default_mode", "individual")))
        self.combo_export_default_mode.setCurrentIndex(em_idx if em_idx >= 0 else 0)
        self.chk_export_skip_empty.setChecked(bool(cfg.get_app_setting("export_skip_empty_tiles", True)))
        self.edit_export_prefix.setText(str(cfg.get_app_setting("export_default_prefix", "tile") or "tile"))

        # Workspace & Performance
        self.chk_remember_workspace.setChecked(bool(cfg.get_app_setting("remember_workspace_layout", True)))
        self.chk_show_diagnostics.setChecked(bool(cfg.get_app_setting("show_diagnostics_status", False)))
        self.spin_tile_cache_mb.setValue(int(cfg.get_app_setting("tile_cache_limit_mb", 128)))
        self.chk_pause_anim_inactive.setChecked(bool(cfg.get_app_setting("pause_animations_when_inactive", True)))

        # Updates
        upd_mode = str(cfg.get_app_setting("update_mode", MODE_AUTO_NEXT_LAUNCH))
        mode_idx = self.combo_update_mode.findData(upd_mode)
        self.combo_update_mode.setCurrentIndex(mode_idx if mode_idx >= 0 else 0)
        self.chk_update_prereleases.setChecked(
            bool(cfg.get_app_setting("update_include_prereleases", False))
        )
        self.chk_update_show_notifications.setChecked(
            bool(cfg.get_app_setting("update_show_notifications", True))
        )
        self._refresh_updates_tab_status()
        self._capture_saved_snapshot()

    def _collect_current_app_settings(self) -> Dict[str, Any]:
        def_tw, def_th = self.get_selected_default_map_tile_size()
        upd_mode = self.combo_update_mode.currentData() or MODE_AUTO_NEXT_LAUNCH
        upd_pre = self.chk_update_prereleases.isChecked()
        autosave_min = self.combo_autosave.currentData()
        if autosave_min is None:
            autosave_min = 3
        rot_step = self.combo_rot_step.currentData()
        if rot_step is None:
            rot_step = 90
        selected_language = str(self.combo_language.currentData() or "en")
        if selected_language not in ("en", "pl"):
            selected_language = "en"
        return {
            "language": selected_language,
            "default_map_tile_width": def_tw,
            "default_map_tile_height": def_th,
            "tile_size": f"{def_tw}x{def_th}",
            "default_map_width": self.spin_default_map_width.value(),
            "default_map_height": self.spin_default_map_height.value(),
            "default_layer_count": self.spin_default_layer_count.value(),
            "default_map_bg_color": self._default_map_bg_color,
            "default_map_bg_transparent": self.chk_default_map_bg_transparent.isChecked(),
            "default_canvas_zoom": self.spin_default_canvas_zoom.value(),
            "grid_opacity": self.slider_grid_opacity.value(),
            "show_grid": self.chk_show_grid.isChecked(),
            "show_hud": self.chk_show_hud.isChecked(),
            "checkerboard": self.chk_checkerboard.isChecked(),
            "autosave_interval": int(autosave_min),
            "project_backup_enabled": self.chk_project_backup.isChecked(),
            "project_backup_max_count": self.spin_project_backup_max.value(),
            "startup_behavior": str(self.combo_startup_behavior.currentData() or "new_map"),
            "default_projects_dir": self.edit_default_projects_dir.text().strip(),
            "recent_projects_limit": self.spin_recent_projects_limit.value(),
            "brush_size": self.spin_brush_size.value(),
            "eraser_size": self.spin_eraser_size.value(),
            "show_brush_preview": self.chk_show_brush_preview.isChecked(),
            "show_eraser_preview": self.chk_show_eraser_preview.isChecked(),
            "brush_preview_opacity": self.slider_brush_preview_op.value(),
            "right_click_action": str(self.combo_rmb_action.currentData() or "erase"),
            "mouse_wheel_mode": str(self.combo_wheel_mode.currentData() or "zoom"),
            "zoom_speed": self.spin_zoom_speed.value(),
            "rotation_step": int(rot_step),
            "snap_default": self.chk_snap_default.isChecked(),
            "undo_history_limit": self.spin_undo_limit.value(),
            "default_tileset_import_dir": self.edit_tileset_import_dir.text().strip(),
            "tileset_preview_show_grid": self.chk_tileset_preview_grid.isChecked(),
            "tileset_preview_default_zoom": self.spin_tileset_preview_zoom.value(),
            "paths_default_mode": str(self.combo_paths_default_mode.currentData() or "auto"),
            "paths_default_width": self.spin_paths_default_width.value(),
            "paths_show_grid": self.chk_paths_show_grid.isChecked(),
            "export_default_dir": self.edit_export_default_dir.text().strip(),
            "export_default_mode": str(self.combo_export_default_mode.currentData() or "individual"),
            "export_skip_empty_tiles": self.chk_export_skip_empty.isChecked(),
            "export_default_prefix": self.edit_export_prefix.text().strip() or "tile",
            "remember_workspace_layout": self.chk_remember_workspace.isChecked(),
            "show_diagnostics_status": self.chk_show_diagnostics.isChecked(),
            "tile_cache_limit_mb": self.spin_tile_cache_mb.value(),
            "pause_animations_when_inactive": self.chk_pause_anim_inactive.isChecked(),
            "update_mode": upd_mode,
            "update_include_prereleases": upd_pre,
            "update_show_notifications": self.chk_update_show_notifications.isChecked(),
        }

    def _collect_current_shortcuts(self) -> Dict[str, str]:
        shortcut_data: Dict[str, str] = {}
        for r in range(self.table_shortcuts.rowCount()):
            item = self.table_shortcuts.item(r, 0)
            key_item = self.table_shortcuts.item(r, 1)
            if item is not None and key_item is not None:
                shortcut_data[item.data(Qt.ItemDataRole.UserRole)] = key_item.text().strip()
        return shortcut_data

    def _collect_current_import_settings(self) -> Dict[str, Any]:
        return {
            "tile_width": self.spin_imp_width.value(),
            "tile_height": self.spin_imp_height.value(),
            "margin_x": self.spin_imp_margin_x.value(),
            "margin_y": self.spin_imp_margin_y.value(),
            "spacing_x": self.spin_imp_spacing_x.value(),
            "spacing_y": self.spin_imp_spacing_y.value(),
            "skip_dialog_on_single": self.chk_imp_skip_single.isChecked(),
        }

    def _collect_current_appearance_state(self) -> Dict[str, Any]:
        light_id = self.combo_sys_light.currentData() or "light"
        dark_id = self.combo_sys_dark.currentData() or "dark"
        acc_mode = "custom" if self.radio_accent_custom.isChecked() else "theme"
        custom_acc = self.theme_manager.get_custom_accent()
        if acc_mode == "custom":
            parsed = parse_user_color(self.edit_accent_color.text())
            if parsed:
                custom_acc = parsed
        if self.chk_system_theme.isChecked():
            active_id = self.theme_manager._active_theme_id
        else:
            selected_item = self.list_themes.currentItem()
            selected_id = selected_item.data(Qt.ItemDataRole.UserRole) if selected_item else None
            if selected_id and self.theme_manager.get_theme(selected_id):
                active_id = selected_id
            else:
                active_id = BUILTIN_INDEX_TO_ID.get(self.combo_theme.currentIndex(), "dark")
        return {
            "active_theme_id": active_id,
            "system_follow": self.chk_system_theme.isChecked(),
            "system_light_id": light_id,
            "system_dark_id": dark_id,
            "accent_mode": acc_mode,
            "custom_accent": custom_acc,
            "ui_font_size": self.spin_font_size.value(),
        }

    def _capture_saved_snapshot(self) -> None:
        self._saved_app_settings = self._collect_current_app_settings()
        self._saved_shortcuts = self._collect_current_shortcuts()
        self._saved_import_settings = self._collect_current_import_settings()
        self._saved_linux_xwayland = (
            self.chk_linux_xwayland.isChecked() if self.chk_linux_xwayland is not None else None
        )
        self._initial_appearance_state = self.theme_manager.snapshot_state()
        self._initial_language = self._saved_app_settings["language"]
        self.last_changed_keys: set[str] = set()
        self.last_shortcuts_changed: bool = False

    def _apply_without_closing(self) -> None:
        self._persist_preferences(close_dialog=False)

    def _save_and_accept(self) -> None:
        self._persist_preferences(close_dialog=True)

    def _persist_preferences(self, close_dialog: bool = True) -> bool:
        self._flush_live_accent_preview()
        # 1. Compute exact diffs against last saved snapshot
        current_shortcuts = self._collect_current_shortcuts()
        shortcuts_changed = current_shortcuts != getattr(self, "_saved_shortcuts", None)
        if shortcuts_changed:
            used_shortcuts: Dict[str, str] = {}
            for r in range(self.table_shortcuts.rowCount()):
                act = self.table_shortcuts.item(r, 0).text()
                raw_key = self.table_shortcuts.item(r, 1).text().strip()
                for alternative in shortcut_alternatives(raw_key):
                    normalized = normalize_shortcut(alternative)
                    if not normalized:
                        continue
                    if normalized in used_shortcuts:
                        QMessageBox.warning(
                            self,
                            tr("dialog.shortcuts.conflict_title"),
                            tr(
                                "dialog.shortcuts.conflict",
                                key=alternative.upper(),
                                first=used_shortcuts[normalized],
                                second=act,
                            ),
                        )
                        return False
                    used_shortcuts[normalized] = act

        current_app = self._collect_current_app_settings()
        prev_app = getattr(self, "_saved_app_settings", {})
        changed_app = {k: v for k, v in current_app.items() if prev_app.get(k) != v}

        current_import = self._collect_current_import_settings()
        import_changed = current_import != getattr(self, "_saved_import_settings", None)

        current_appearance = self._collect_current_appearance_state()
        appearance_changed = (
            current_appearance != self._initial_appearance_state
            or self.theme_manager.snapshot_state() != self._initial_appearance_state
            or self.theme_manager._live_preview_theme is not None
        )

        selected_language = current_app["language"]
        language_changed = (
            selected_language != self._initial_language
            or get_localization().get_language() != selected_language
        )

        xwayland_changed = (
            self.chk_linux_xwayland is not None
            and self.chk_linux_xwayland.isChecked() != getattr(self, "_saved_linux_xwayland", None)
        )

        # Fast no-op path: nothing changed -> zero disk writes, zero theme rebuilds, zero main-window refreshes!
        if (
            not changed_app
            and not shortcuts_changed
            and not import_changed
            and not appearance_changed
            and not language_changed
            and not xwayland_changed
        ):
            self.last_changed_keys = set()
            self.last_shortcuts_changed = False
            if close_dialog:
                self.accept()
            return True

        # 2. Persist ONLY changed domains
        if shortcuts_changed:
            self.settings.setValue("keyboard_shortcuts", current_shortcuts)

        if changed_app:
            self.config_manager.update_app_settings(changed_app)
            # Sync only changed legacy QSettings keys
            legacy_map = {
                "tile_size": ("default_tile_size_idx", self.combo_tile_size.currentIndex()),
                "grid_opacity": ("grid_opacity", current_app["grid_opacity"]),
                "show_grid": ("show_grid", current_app["show_grid"]),
                "show_hud": ("show_hud", current_app["show_hud"]),
                "checkerboard": ("render_checkerboard", current_app["checkerboard"]),
                "rotation_step": ("rot_step_idx", self.combo_rot_step.currentIndex()),
                "snap_default": ("snap_default", current_app["snap_default"]),
                "autosave_interval": ("autosave_interval_idx", self.combo_autosave.currentIndex()),
                "show_diagnostics_status": ("status/show_diagnostics", current_app["show_diagnostics_status"]),
            }
            for cfg_key, (qs_key, qs_val) in legacy_map.items():
                if cfg_key in changed_app:
                    self.settings.setValue(qs_key, qs_val)

        if xwayland_changed and self.chk_linux_xwayland is not None:
            self.settings.setValue("workspace/linux_prefer_xwayland", self.chk_linux_xwayland.isChecked())

        if appearance_changed:
            self.settings.setValue("theme_idx", self.combo_theme.currentIndex())
            self.theme_manager.apply_appearance_settings(
                active_theme_id=current_appearance["active_theme_id"],
                system_follow=current_appearance["system_follow"],
                system_light_id=current_appearance["system_light_id"],
                system_dark_id=current_appearance["system_dark_id"],
                accent_mode=current_appearance["accent_mode"],
                custom_accent=current_appearance["custom_accent"],
                ui_font_size=current_appearance["ui_font_size"],
                persist=True,
            )

        if language_changed:
            get_localization().set_language(selected_language, persist=True)

        if import_changed:
            self.config_manager.set_import_settings(**current_import)

        if self.update_manager is not None:
            if "update_mode" in changed_app:
                self.update_manager.set_update_mode(current_app["update_mode"])
            if "update_include_prereleases" in changed_app:
                self.update_manager.set_include_prereleases(current_app["update_include_prereleases"])

        self._capture_saved_snapshot()
        self.last_changed_keys = set(changed_app.keys())
        self.last_shortcuts_changed = shortcuts_changed

        if changed_app or shortcuts_changed:
            self.preferences_applied.emit(self)

        if close_dialog:
            self.accept()
        return True

    # ------------------------------------------------------------------
    # Theme Manager Integration
    # ------------------------------------------------------------------
    def _theme_display_name(self, theme) -> str:
        builtin_keys = {
            "dark": "theme.dark",
            "light": "theme.light",
            "high_contrast": "theme.contrast",
            "forest_adventure": "theme.forest",
        }
        if theme.id in builtin_keys:
            return tr(builtin_keys[theme.id])
        return theme.name

    def _refresh_theme_gallery(self) -> None:
        active_id = self.theme_manager.get_active_theme_id()
        self.list_themes.blockSignals(True)
        self.list_themes.clear()
        self.combo_sys_light.clear()
        self.combo_sys_dark.clear()
        sys_light, sys_dark = self.theme_manager.get_system_theme_mapping()

        selected_row = 0
        for row_idx, theme in enumerate(self.theme_manager.all_themes()):
            label = self._theme_display_name(theme)
            if theme.id == active_id:
                label = f"{label}  [{tr('theme.manager.active')}]"
                selected_row = row_idx
            item = QListWidgetItem(QIcon(render_theme_thumbnail(theme, 72, 44)), label)
            item.setData(Qt.ItemDataRole.UserRole, theme.id)
            item.setToolTip(theme.description or theme.name)
            self.list_themes.addItem(item)

            self.combo_sys_light.addItem(self._theme_display_name(theme), theme.id)
            self.combo_sys_dark.addItem(self._theme_display_name(theme), theme.id)

        if self.list_themes.count() > 0:
            self.list_themes.setCurrentRow(selected_row)
        self.list_themes.blockSignals(False)
        self.list_themes.update_visible_row_height(4)

        li = self.combo_sys_light.findData(sys_light)
        di = self.combo_sys_dark.findData(sys_dark)
        if li >= 0:
            self.combo_sys_light.setCurrentIndex(li)
        if di >= 0:
            self.combo_sys_dark.setCurrentIndex(di)
        self._update_theme_buttons_state()

    def _selected_theme_id(self) -> str:
        item = self.list_themes.currentItem()
        if item is not None:
            tid = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(tid, str):
                return tid
        return self.theme_manager.get_active_theme_id()

    def _update_theme_buttons_state(self) -> None:
        theme = self.theme_manager.get_theme(self._selected_theme_id())
        is_custom = theme is not None and not theme.builtin
        self.btn_theme_del.setEnabled(is_custom)
        follow = self.chk_system_theme.isChecked()
        self.combo_sys_light.setEnabled(follow)
        self.combo_sys_dark.setEnabled(follow)

    def _on_combo_theme_changed(self, index: int) -> None:
        tid = BUILTIN_INDEX_TO_ID.get(index, "dark")
        self.theme_manager.set_active_theme(tid, persist=False)
        self._refresh_theme_gallery()
        self._sync_accent_controls_ui()

    def _on_theme_list_clicked(self, item: QListWidgetItem) -> None:
        tid = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(tid, str):
            return
        theme = self.theme_manager.set_active_theme(tid, persist=False)
        if theme.builtin_index is not None:
            self.combo_theme.blockSignals(True)
            self.combo_theme.setCurrentIndex(theme.builtin_index)
            self.combo_theme.blockSignals(False)
        self._refresh_theme_gallery()
        self._sync_accent_controls_ui()

    def _on_system_theme_toggled(self, checked: bool) -> None:
        self._update_theme_buttons_state()
        light_id = self.combo_sys_light.currentData() or "light"
        dark_id = self.combo_sys_dark.currentData() or "dark"
        self.theme_manager.set_system_follow(checked, light_id=light_id, dark_id=dark_id, persist=False)
        self._refresh_theme_gallery()

    def _on_system_pair_changed(self, _index: int) -> None:
        if not self.chk_system_theme.isChecked():
            return
        light_id = self.combo_sys_light.currentData() or "light"
        dark_id = self.combo_sys_dark.currentData() or "dark"
        self.theme_manager.set_system_follow(True, light_id=light_id, dark_id=dark_id, persist=False)
        self._refresh_theme_gallery()

    # ------------------------------------------------------------------
    # Accent Color & Typography Live Controls
    # ------------------------------------------------------------------
    def _sync_accent_controls_ui(self) -> None:
        is_custom = self.radio_accent_custom.isChecked()
        color_hex = (
            self.theme_manager.get_custom_accent()
            if is_custom
            else self.theme_manager.get_base_active_theme().token("accent")
        )
        self.btn_accent_picker.setStyleSheet(
            f"background-color: {color_hex}; border: 1px solid rgba(128,128,128,0.85); border-radius: 3px;"
        )
        self.edit_accent_color.blockSignals(True)
        self.edit_accent_color.setText(color_hex)
        self.edit_accent_color.blockSignals(False)
        self.btn_accent_picker.setEnabled(is_custom)
        self.edit_accent_color.setEnabled(is_custom)
        self.btn_accent_reset.setEnabled(is_custom)

    def _on_accent_mode_toggled(self, _checked: bool) -> None:
        mode = "custom" if self.radio_accent_custom.isChecked() else "theme"
        self.theme_manager.set_accent_override(mode, persist=False)
        self._sync_accent_controls_ui()

    def _set_accent_radio_silently(self, custom: bool) -> None:
        self.radio_accent_custom.blockSignals(True)
        self.radio_accent_theme.blockSignals(True)
        self.radio_accent_custom.setChecked(custom)
        self.radio_accent_theme.setChecked(not custom)
        self.radio_accent_custom.blockSignals(False)
        self.radio_accent_theme.blockSignals(False)

    def schedule_live_accent_preview(self, color_hex: str) -> None:
        """Coalesce rapid accent preview changes (color picker drag / typing) to 60fps without dropping the final color."""
        self._pending_live_accent = color_hex
        self._live_accent_timer.start()

    def _flush_live_accent_preview(self) -> None:
        if self._live_accent_timer.isActive():
            self._live_accent_timer.stop()
        pending = self._pending_live_accent
        self._pending_live_accent = None
        if pending is not None:
            self._set_accent_radio_silently(True)
            self.theme_manager.set_accent_override("custom", pending, persist=False)
            self._sync_accent_controls_ui()

    def _pick_custom_accent(self) -> None:
        initial = parse_color(self.theme_manager.get_custom_accent())
        dlg = QColorDialog(initial, self)
        dlg.setWindowTitle(tr("theme.editor.pick_color"))
        dlg.currentColorChanged.connect(
            lambda c: self.schedule_live_accent_preview(c.name()) if c.isValid() else None
        )
        if dlg.exec():
            chosen = dlg.selectedColor()
            if chosen.isValid():
                self._pending_live_accent = chosen.name()
                self._flush_live_accent_preview()
        else:
            # Cancel color picker -> restore pre-picker accent
            self._live_accent_timer.stop()
            self._pending_live_accent = None
            if self.theme_manager.get_accent_mode() == "custom":
                self.theme_manager.set_accent_override("custom", initial.name(), persist=False)
            self._sync_accent_controls_ui()

    def _on_accent_text_edited(self) -> None:
        parsed = parse_user_color(self.edit_accent_color.text())
        if parsed:
            self._set_accent_radio_silently(True)
            self.schedule_live_accent_preview(parsed)
        self._sync_accent_controls_ui()

    def _apply_quick_accent(self, color_hex: str) -> None:
        self._live_accent_timer.stop()
        self._pending_live_accent = None
        self._set_accent_radio_silently(True)
        self.theme_manager.set_accent_override("custom", color_hex, persist=False)
        self._sync_accent_controls_ui()

    def _reset_accent_to_theme(self) -> None:
        self._live_accent_timer.stop()
        self._pending_live_accent = None
        self._set_accent_radio_silently(False)
        self.theme_manager.set_accent_override("theme", persist=False)
        self._sync_accent_controls_ui()

    def _update_font_preview(self, pt: int) -> None:
        self.lbl_font_preview.setText(tr("appearance.font.preview_sample", pt=pt))
        f = self.lbl_font_preview.font()
        f.setPointSize(pt)
        self.lbl_font_preview.setFont(f)

    def _on_font_size_changed(self, pt: int) -> None:
        self._update_font_preview(pt)
        self.theme_manager.set_ui_font_size(pt, persist=False)

    def prepare_for_open(self) -> None:
        """Refresh controls and snapshot before reusing an existing PreferencesDialog instance."""
        self._connect_external_signals()
        self._load_preferences()
        cur_lang = get_localization().get_language()
        if getattr(self, "_last_retranslated_lang", None) != cur_lang:
            self._apply_language(cur_lang)

    def _connect_external_signals(self) -> None:
        if not getattr(self, "_ext_signals_connected", False):
            get_localization().languageChanged.connect(self._apply_language)
            if self.update_manager is not None:
                self.update_manager.state_changed.connect(self._on_updates_state_changed)
                self.update_manager.error_occurred.connect(self._on_updates_error_status)
            self._ext_signals_connected = True

    def _disconnect_external_signals(self) -> None:
        if not getattr(self, "_ext_signals_connected", True):
            return
        try:
            get_localization().languageChanged.disconnect(self._apply_language)
        except Exception:
            pass
        if self.update_manager is not None:
            try:
                self.update_manager.state_changed.disconnect(self._on_updates_state_changed)
            except Exception:
                pass
            try:
                self.update_manager.error_occurred.disconnect(self._on_updates_error_status)
            except Exception:
                pass
        self._ext_signals_connected = False

    def done(self, result: int) -> None:
        self._disconnect_external_signals()
        super().done(result)

    def reject(self) -> None:
        self._live_accent_timer.stop()
        self._pending_live_accent = None
        # Restore theme & language ONLY if live preview actually modified them (zero-cost close when unchanged!)
        if (
            self.theme_manager.snapshot_state() != self._initial_appearance_state
            or self.theme_manager._live_preview_theme is not None
        ):
            self.theme_manager.restore_state(self._initial_appearance_state, persist=False)
        if get_localization().get_language() != self._initial_language:
            get_localization().set_language(self._initial_language, persist=False)
        super().reject()

    def _create_theme_from_selected(self) -> None:
        source = self.theme_manager.get_theme(self._selected_theme_id()) or self.theme_manager.get_theme("dark")
        dlg = ThemeEditorDialog(source.copy(builtin=True), self.theme_manager, self)
        if dlg.exec() and dlg.saved_theme is not None:
            self._refresh_theme_gallery()

    def _edit_selected_theme(self) -> None:
        source = self.theme_manager.get_theme(self._selected_theme_id()) or self.theme_manager.get_theme("dark")
        dlg = ThemeEditorDialog(source, self.theme_manager, self)
        if dlg.exec() and dlg.saved_theme is not None:
            self._refresh_theme_gallery()

    def _duplicate_selected_theme(self) -> None:
        dup = self.theme_manager.duplicate_theme(self._selected_theme_id())
        self.theme_manager.set_active_theme(dup.id, persist=True)
        self._refresh_theme_gallery()

    def _delete_selected_theme(self) -> None:
        tid = self._selected_theme_id()
        if self.theme_manager.delete_custom_theme(tid):
            self._refresh_theme_gallery()

    def _import_theme_json(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, tr("theme.manager.import"), "", "JSON (*.json)"
        )
        if not path:
            return
        try:
            imported = self.theme_manager.import_theme_from_file(path)
            self.theme_manager.set_active_theme(imported.id, persist=True)
            self._refresh_theme_gallery()
        except Exception as e:
            QMessageBox.warning(self, tr("theme.manager.import"), str(e))

    def _export_theme_json(self) -> None:
        tid = self._selected_theme_id()
        theme = self.theme_manager.get_theme(tid)
        if theme is None:
            return
        default_name = f"{theme.id}.json"
        path, _ = QFileDialog.getSaveFileName(
            self, tr("theme.manager.export"), default_name, "JSON (*.json)"
        )
        if not path:
            return
        try:
            self.theme_manager.export_theme_to_file(tid, path)
        except Exception as e:
            QMessageBox.warning(self, tr("theme.manager.export"), str(e))

    def _reset_default_theme(self) -> None:
        self.chk_system_theme.setChecked(False)
        self.theme_manager.set_active_theme("dark", persist=True)
        self.combo_theme.blockSignals(True)
        self.combo_theme.setCurrentIndex(0)
        self.combo_theme.blockSignals(False)
        self._refresh_theme_gallery()

    # ------------------------------------------------------------------
    # Automatic Updates Tab
    # ------------------------------------------------------------------
    def _build_updates_tab(self) -> None:
        self.tab_updates = QWidget()
        u_layout = QVBoxLayout(self.tab_updates)
        u_layout.setContentsMargins(12, 12, 12, 12)
        u_layout.setSpacing(10)

        self.grp_update_prefs = QGroupBox(tr("updater.settings.section_behavior"))
        pref_form = QFormLayout(self.grp_update_prefs)
        pref_form.setSpacing(8)

        self.combo_update_mode = QComboBox()
        self.combo_update_mode.addItem(
            tr("updater.mode.auto_install_next_launch"), MODE_AUTO_NEXT_LAUNCH
        )
        self.combo_update_mode.addItem(
            tr("updater.mode.auto_download_ask"), MODE_AUTO_DOWNLOAD_ASK
        )
        self.combo_update_mode.addItem(
            tr("updater.mode.notify_only"), MODE_NOTIFY_ONLY
        )
        self.combo_update_mode.addItem(
            tr("updater.mode.manual"), MODE_MANUAL
        )
        self.lbl_update_mode = QLabel(tr("updater.settings.mode_label"))
        pref_form.addRow(self.lbl_update_mode, self.combo_update_mode)

        self.chk_update_prereleases = SwitchToggle(
            tr("updater.settings.include_prereleases"), checked=False
        )
        pref_form.addRow(self.chk_update_prereleases)

        self.chk_update_show_notifications = SwitchToggle(
            tr("settings.update_show_notifications"), checked=True
        )
        pref_form.addRow(self.chk_update_show_notifications)
        u_layout.addWidget(self.grp_update_prefs)

        self.grp_update_status = QGroupBox(tr("updater.settings.section_status"))
        stat_form = QFormLayout(self.grp_update_status)
        stat_form.setSpacing(6)

        self.lbl_upd_current_val = QLabel(APP_VERSION)
        self.lbl_upd_dist_val = QLabel(self._get_distribution_label())
        self.lbl_upd_latest_val = QLabel("—")
        self.lbl_upd_last_check_val = QLabel(tr("updater.settings.never_checked"))
        self.lbl_upd_state_val = QLabel("")
        self.lbl_upd_state_val.setWordWrap(True)

        self.lbl_upd_current_hdr = QLabel(tr("updater.current_version"))
        self.lbl_upd_dist_hdr = QLabel(tr("updater.distribution_label"))
        self.lbl_upd_latest_hdr = QLabel(tr("updater.settings.latest_version"))
        self.lbl_upd_last_check_hdr = QLabel(tr("updater.settings.last_checked"))
        stat_form.addRow(self.lbl_upd_current_hdr, self.lbl_upd_current_val)
        stat_form.addRow(self.lbl_upd_dist_hdr, self.lbl_upd_dist_val)
        stat_form.addRow(self.lbl_upd_latest_hdr, self.lbl_upd_latest_val)
        stat_form.addRow(self.lbl_upd_last_check_hdr, self.lbl_upd_last_check_val)
        stat_form.addRow(self.lbl_upd_state_val)
        u_layout.addWidget(self.grp_update_status)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        self.btn_upd_check_now = QPushButton(tr("updater.btn_check_now"))
        self.btn_upd_check_now.setIcon(IconFactory.get_icon("update", 14))
        self.btn_upd_check_now.clicked.connect(self._on_updates_check_now)
        act_row.addWidget(self.btn_upd_check_now)

        self.btn_upd_open_dialog = QPushButton(tr("updater.settings.open_details"))
        self.btn_upd_open_dialog.clicked.connect(self._on_updates_open_dialog)
        act_row.addWidget(self.btn_upd_open_dialog)

        self.btn_upd_view_log = QPushButton(tr("updater.settings.view_log"))
        self.btn_upd_view_log.clicked.connect(self._on_updates_view_log)
        act_row.addWidget(self.btn_upd_view_log)

        self.btn_upd_cancel_dl = QPushButton(tr("updater.btn_cancel_download"))
        self.btn_upd_cancel_dl.setVisible(False)
        self.btn_upd_cancel_dl.clicked.connect(self._on_updates_cancel_download)
        act_row.addWidget(self.btn_upd_cancel_dl)
        act_row.addStretch(1)
        u_layout.addLayout(act_row)

        u_layout.addStretch(1)
        self.tab_widget.addTab(
            self.tab_updates, IconFactory.get_icon("update", 16), tr("tab.updates")
        )

        if self.update_manager is not None:
            self.update_manager.state_changed.connect(self._on_updates_state_changed)
            self.update_manager.error_occurred.connect(self._on_updates_error_status)

    def _on_updates_state_changed(self, *_args) -> None:
        self._refresh_updates_tab_status()

    def _retranslate_updates_tab(self) -> None:
        if not hasattr(self, "tab_updates"):
            return
        self.grp_update_prefs.setTitle(tr("updater.settings.section_behavior"))
        self.lbl_update_mode.setText(tr("updater.settings.mode_label"))
        self.combo_update_mode.setItemText(0, tr("updater.mode.auto_install_next_launch"))
        self.combo_update_mode.setItemText(1, tr("updater.mode.auto_download_ask"))
        self.combo_update_mode.setItemText(2, tr("updater.mode.notify_only"))
        self.combo_update_mode.setItemText(3, tr("updater.mode.manual"))
        self.chk_update_prereleases.setText(tr("updater.settings.include_prereleases"))
        self.grp_update_status.setTitle(tr("updater.settings.section_status"))
        self.lbl_upd_current_hdr.setText(tr("updater.current_version"))
        self.lbl_upd_dist_hdr.setText(tr("updater.distribution_label"))
        self.lbl_upd_dist_val.setText(self._get_distribution_label())
        self.lbl_upd_latest_hdr.setText(tr("updater.settings.latest_version"))
        self.lbl_upd_last_check_hdr.setText(tr("updater.settings.last_checked"))
        self.btn_upd_check_now.setText(tr("updater.btn_check_now"))
        self.btn_upd_open_dialog.setText(tr("updater.settings.open_details"))
        self.btn_upd_view_log.setText(tr("updater.settings.view_log"))
        self.btn_upd_cancel_dl.setText(tr("updater.btn_cancel_download"))
        self._refresh_updates_tab_status()

    def _on_updates_view_log(self) -> None:
        from PyQt6.QtWidgets import QPlainTextEdit
        from tileset_map_maker.core.updater.installer import get_update_log_path, read_update_log

        if self.update_manager is not None and hasattr(self.update_manager, "get_update_log_text"):
            log_path = self.update_manager.get_update_log_path()
            log_text = self.update_manager.get_update_log_text()
        else:
            log_path = get_update_log_path()
            log_text = read_update_log()

        dlg = QDialog(self)
        dlg.setWindowTitle(tr("updater.log.dialog_title"))
        dlg.resize(680, 420)
        lay = QVBoxLayout(dlg)
        lbl_path = QLabel(log_path, dlg)
        lbl_path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lbl_path.setWordWrap(True)
        lay.addWidget(lbl_path)

        txt = QPlainTextEdit(dlg)
        txt.setReadOnly(True)
        txt.setPlainText(log_text or tr("updater.log.empty"))
        lay.addWidget(txt, 1)

        btn_row = QHBoxLayout()
        btn_copy = QPushButton(tr("updater.log.btn_copy"), dlg)

        def _copy_log() -> None:
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(txt.toPlainText())
            btn_copy.setText(tr("updater.log.copied"))

        btn_copy.clicked.connect(_copy_log)
        btn_row.addWidget(btn_copy)
        btn_row.addStretch(1)
        btn_close = QPushButton(tr("updater.log.btn_close"), dlg)
        btn_close.clicked.connect(dlg.accept)
        btn_row.addWidget(btn_close)
        lay.addLayout(btn_row)
        dlg.exec()

    def _get_distribution_label(self) -> str:
        if self.update_manager is not None and hasattr(self.update_manager, "distribution"):
            return tr(self.update_manager.distribution.display_label_key)
        from tileset_map_maker.core.updater.installer import detect_distribution
        return tr(detect_distribution().display_label_key)

    def _refresh_updates_tab_status(self) -> None:
        if not hasattr(self, "lbl_upd_latest_val"):
            return
        if hasattr(self, "lbl_upd_dist_val"):
            self.lbl_upd_dist_val.setText(self._get_distribution_label())
        latest = str(self.config_manager.get_app_setting("update_latest_version", "") or "").strip()
        last_check = str(self.config_manager.get_app_setting("update_last_check", "") or "").strip()
        self.lbl_upd_latest_val.setText(latest or "—")
        if last_check:
            self.lbl_upd_last_check_val.setText(last_check)
        else:
            self.lbl_upd_last_check_val.setText(tr("updater.settings.never_checked"))

        mgr = self.update_manager
        if mgr is None:
            self.btn_upd_check_now.setEnabled(False)
            self.btn_upd_open_dialog.setEnabled(False)
            self.btn_upd_cancel_dl.setVisible(False)
            return

        is_checking = mgr.state == "checking"
        is_downloading = mgr.state == "downloading"
        self.btn_upd_check_now.setEnabled(not is_checking and not is_downloading)
        self.btn_upd_cancel_dl.setVisible(is_downloading)
        if is_checking:
            self.lbl_upd_state_val.setText(tr("updater.status_checking"))
        elif is_downloading:
            self.lbl_upd_state_val.setText(tr("updater.status_downloading_short"))
        elif mgr.staged_file_path and mgr.latest_release is not None:
            self.lbl_upd_state_val.setText(
                tr("updater.status_ready_install", version=mgr.latest_release.version)
            )
        elif mgr.latest_release is not None:
            self.lbl_upd_state_val.setText(
                tr("updater.status_update_available", version=mgr.latest_release.version)
            )
        else:
            self.lbl_upd_state_val.setText("")

    def _on_updates_error_status(self, message: str) -> None:
        self._refresh_updates_tab_status()
        if hasattr(self, "lbl_upd_state_val"):
            self.lbl_upd_state_val.setText(message)

    def _on_updates_check_now(self) -> None:
        if self.update_manager is None:
            return
        self.update_manager.set_include_prereleases(self.chk_update_prereleases.isChecked())
        self.update_manager.check_for_updates(user_initiated=True)
        self._refresh_updates_tab_status()

    def _on_updates_open_dialog(self) -> None:
        parent = self.parent()
        if parent is not None and hasattr(parent, "open_update_dialog"):
            parent.open_update_dialog(check_now=False, owner=self)

    def _on_updates_cancel_download(self) -> None:
        if self.update_manager is not None:
            self.update_manager.cancel_download()
            self._refresh_updates_tab_status()
