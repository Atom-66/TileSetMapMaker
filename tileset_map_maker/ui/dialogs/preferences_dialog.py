# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import sys
from typing import Optional, Dict
from PyQt6.QtCore import Qt, QSettings, QSize
from PyQt6.QtGui import QIcon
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
    QApplication,
)

from ...core.config_manager import (
    ConfigManager,
    DEFAULT_MAP_TILE_PRESETS,
    DEFAULT_MAP_TILE_SIZE_MAX,
    DEFAULT_MAP_TILE_SIZE_MIN,
)
from ...core.shortcuts import DEFAULT_SHORTCUTS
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
    Central application preferences dialog (TASK-1301).
    Tabs: Appearance, Canvas & Grid, Tools, Keyboard Shortcuts.
    Persists configuration in QSettings.
    """

    def __init__(self, parent: Optional[QWidget] = None, config_manager: Optional[ConfigManager] = None):
        super().__init__(parent)
        self.setWindowTitle(tr("settings.title"))
        from ..dock_manager import configure_resizable_dialog
        configure_resizable_dialog(self)
        default_h = 680
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail_h = screen.availableGeometry().height()
            if avail_h > 0:
                default_h = max(560, min(680, avail_h - 60))
        self.resize(680, default_h)
        self.settings = QSettings("TileSetMapMaker", "TileSetMapMaker")
        self.config_manager = config_manager or getattr(parent, "config_manager", None) or ConfigManager()
        self.update_manager = getattr(parent, "update_manager", None)
        self.theme_manager = get_theme_manager()
        self._initial_appearance_state = self.theme_manager.snapshot_state()
        self._init_ui()
        self._load_preferences()
        get_localization().languageChanged.connect(self._apply_language)

    def _apply_language(self, language: str) -> None:
        self.setWindowTitle(tr("settings.title"))
        self.tab_widget.setTabText(0, tr("tab.canvas"))
        self.tab_widget.setTabText(1, tr("tab.appearance"))
        self.tab_widget.setTabText(2, tr("tab.tools"))
        self.tab_widget.setTabText(3, tr("tab.import"))
        self.tab_widget.setTabText(4, tr("tab.shortcuts"))
        self.tab_widget.setTabText(5, tr("tab.updates"))
        self.combo_language.blockSignals(True)
        self.combo_language.setItemText(0, tr("language.english"))
        self.combo_language.setItemText(1, tr("language.polish"))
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
        self.combo_tile_size.setItemText(0, "16x16")
        self.lbl_grid_op.setText(f"{self.slider_grid_opacity.value()}%")
        self.setWindowTitle(tr("settings.title"))
        self.tab_widget.setTabText(0, tr("tab.canvas"))
        self.tab_widget.setTabText(1, tr("tab.appearance"))
        self.tab_widget.setTabText(2, tr("tab.tools"))
        self.tab_widget.setTabText(3, tr("tab.import"))
        self.tab_widget.setTabText(4, tr("tab.shortcuts"))
        self.tab_widget.setTabText(5, tr("tab.updates"))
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
        self.grp_lang_sec.setTitle(tr("appearance.section.language"))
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
        self._retranslate_updates_tab()

    def _init_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(10)

        self.tab_widget = QTabWidget(self)

        # Tab 1: Siatka i Płótno
        self.tab_canvas = QWidget()
        c_layout = QFormLayout(self.tab_canvas)
        c_layout.setContentsMargins(12, 12, 12, 12)
        c_layout.setSpacing(10)

        self.lbl_default_map_tile_size = QLabel(tr("settings.default_map_tile_size"))
        tile_size_container = QWidget(self.tab_canvas)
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

        self.chk_show_hud = SwitchToggle(tr("settings.show_hud"), checked=True)
        c_layout.addRow(self.chk_show_hud)

        self.chk_checkerboard = SwitchToggle(tr("settings.checkerboard"), checked=True)
        c_layout.addRow(self.chk_checkerboard)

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
        self.edit_accent_color.setPlaceholderText("#3b82f6 / rgb(59, 130, 246)")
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
            sw.setStyleSheet(f"background-color: {phex}; border: 1px solid #71717a; border-radius: 3px;")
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

        # --- Section 4: Language (untouched localization mechanism) ---
        self.grp_lang_sec = QGroupBox(tr("appearance.section.language"))
        lang_form = QFormLayout(self.grp_lang_sec)
        lang_form.setSpacing(6)
        self.combo_language = QComboBox()
        self.combo_language.addItem(tr("language.english"), "en")
        self.combo_language.addItem(tr("language.polish"), "pl")
        current = get_localization().get_language()
        self.combo_language.setCurrentIndex(0 if current == "en" else 1)
        self.combo_language.currentIndexChanged.connect(
            lambda: get_localization().set_language(self.combo_language.currentData())
        )
        lang_form.addRow(tr("settings.language"), self.combo_language)
        lang_form.addRow("", QLabel(tr("settings.immediate")))
        a_root.addWidget(self.grp_lang_sec)

        # --- Section 5: Linux Multi-Monitor Compatibility (opt-in, never forced) ---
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

        # Tab 3: Narzędzia
        self.tab_tools = QWidget()
        t_layout = QFormLayout(self.tab_tools)
        t_layout.setContentsMargins(12, 12, 12, 12)
        t_layout.setSpacing(10)

        self.spin_brush_size = QSpinBox()
        self.spin_brush_size.setRange(1, 10)
        self.spin_brush_size.setValue(1)
        t_layout.addRow(tr("settings.brush_size"), self.spin_brush_size)

        self.combo_rot_step = QComboBox()
        self.combo_rot_step.addItems(["90°", "45°", "15°"])
        t_layout.addRow(tr("settings.rotation"), self.combo_rot_step)

        self.chk_snap_default = SwitchToggle(tr("settings.snap"), checked=False)
        t_layout.addRow(self.chk_snap_default)

        self.combo_autosave = QComboBox()
        self.combo_autosave.addItems([
            tr("autosave.minute"), tr("autosave.three"), tr("autosave.five"),
            tr("autosave.ten"), tr("autosave.off"),
        ])
        self.combo_autosave.setCurrentIndex(1)
        t_layout.addRow(tr("settings.autosave"), self.combo_autosave)

        self.tab_widget.addTab(self.tab_tools, IconFactory.get_icon("brush", 16), tr("tab.tools"))

        # Tab 4: Domyślne parametry importu tilesetów
        self.tab_import = QWidget()
        i_layout = QFormLayout(self.tab_import)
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

        # Quick preset buttons
        preset_box = QHBoxLayout()
        for w, h in [(16, 16), (24, 24), (32, 32), (32, 48), (48, 48), (64, 64)]:
            btn = QPushButton(f"{w}x{h}")
            btn.setFixedHeight(24)
            btn.clicked.connect(lambda _, pw=w, ph=h: self._set_import_dims(pw, ph))
            preset_box.addWidget(btn)
        i_layout.addRow(tr("settings.import_presets"), preset_box)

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

        self.tab_widget.addTab(self.tab_import, IconFactory.get_icon("download", 16), tr("tab.import"))

        # Tab 5: Skróty klawiszowe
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

        self._populate_shortcuts_table()
        self.tab_widget.addTab(
            self.tab_shortcuts, IconFactory.get_icon("shortcuts", 16), tr("tab.shortcuts")
        )

        # Tab 6: Automatic Updates
        self._build_updates_tab()

        main_layout.addWidget(self.tab_widget)

        # Bottom Action Buttons
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        btn_save = QPushButton(f" {tr('dialog.shortcuts.save_apply')}")
        btn_save.setIcon(IconFactory.get_icon("save", 16))
        btn_save.setStyleSheet("""
            QPushButton {
                background-color: #2563eb;
                color: white;
                font-weight: 600;
                padding: 6px 16px;
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #1d4ed8;
            }
        """)
        btn_save.clicked.connect(self._save_and_accept)
        btn_layout.addWidget(btn_save)

        btn_cancel = QPushButton(f" {tr('button.cancel')}")
        btn_cancel.setIcon(IconFactory.get_icon("close", 14))
        btn_cancel.clicked.connect(self.reject)
        btn_layout.addWidget(btn_cancel)

        main_layout.addLayout(btn_layout)

    def _populate_shortcuts_table(self) -> None:
        saved = self.settings.value("keyboard_shortcuts", {}, type=dict)
        values = dict(DEFAULT_SHORTCUTS)
        if isinstance(saved, dict):
            values.update(saved)
        preferred_order = [
            "brush", "eraser", "fill", "wand", "selection",
            "free_object", "eyedropper", "line", "rectangle",
            "stamp", "radial", "undo", "redo", "copy",
            "paste_stamp", "delete", "fullscreen",
            "save_project", "open_project", "export",
            "new_project", "grid", "fit",
        ]
        shortcuts = [
            (key, values[key])
            for key in preferred_order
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
        def_tw, def_th = self.config_manager.get_default_map_tile_size()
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

        op = self.settings.value("grid_opacity", 35, type=int)
        self.slider_grid_opacity.setValue(op)

        self.chk_show_grid.setChecked(self.settings.value("show_grid", True, type=bool))
        self.chk_show_hud.setChecked(self.settings.value("show_hud", True, type=bool))
        self.chk_checkerboard.setChecked(self.settings.value("render_checkerboard", True, type=bool))

        th_idx = self.settings.value("theme_idx", self.theme_manager.get_active_builtin_index(), type=int)
        self.combo_theme.blockSignals(True)
        self.combo_theme.setCurrentIndex(th_idx if 0 <= th_idx < 4 else 0)
        self.combo_theme.blockSignals(False)
        self.chk_system_theme.blockSignals(True)
        self.chk_system_theme.setChecked(self.theme_manager.is_system_follow_enabled())
        self.chk_system_theme.blockSignals(False)
        self._refresh_theme_gallery()

        # Load Accent Color state
        acc_mode = self.theme_manager.get_accent_mode()
        self.radio_accent_theme.blockSignals(True)
        self.radio_accent_custom.blockSignals(True)
        self.radio_accent_custom.setChecked(acc_mode == "custom")
        self.radio_accent_theme.setChecked(acc_mode != "custom")
        self.radio_accent_theme.blockSignals(False)
        self.radio_accent_custom.blockSignals(False)
        self._sync_accent_controls_ui()

        # Load Typography state
        pt = self.theme_manager.get_ui_font_size()
        self.spin_font_size.blockSignals(True)
        self.spin_font_size.setValue(pt)
        self.spin_font_size.blockSignals(False)
        self._update_font_preview(pt)

        rot_idx = self.settings.value("rot_step_idx", 0, type=int)
        self.combo_rot_step.setCurrentIndex(rot_idx)

        self.chk_snap_default.setChecked(self.settings.value("snap_default", False, type=bool))

        as_idx = self.settings.value("autosave_interval_idx", 1, type=int)
        self.combo_autosave.setCurrentIndex(as_idx)

        # Load Global Import Settings
        imp_cfg = self.config_manager.get_import_settings()
        self.spin_imp_width.setValue(imp_cfg.get("default_tile_width", 32))
        self.spin_imp_height.setValue(imp_cfg.get("default_tile_height", 32))
        self.spin_imp_margin_x.setValue(imp_cfg.get("default_margin_x", 0))
        self.spin_imp_margin_y.setValue(imp_cfg.get("default_margin_y", 0))
        self.spin_imp_spacing_x.setValue(imp_cfg.get("default_spacing_x", 0))
        self.spin_imp_spacing_y.setValue(imp_cfg.get("default_spacing_y", 0))
        self.chk_imp_skip_single.setChecked(imp_cfg.get("skip_dialog_on_single", False))

        # Load Update Settings
        upd_mode = str(self.config_manager.get_app_setting("update_mode", MODE_AUTO_NEXT_LAUNCH))
        mode_idx = self.combo_update_mode.findData(upd_mode)
        self.combo_update_mode.setCurrentIndex(mode_idx if mode_idx >= 0 else 0)
        self.chk_update_prereleases.setChecked(
            bool(self.config_manager.get_app_setting("update_include_prereleases", False))
        )
        self._refresh_updates_tab_status()

    def _save_and_accept(self) -> None:
        # Detect shortcut duplicates
        used_shortcuts: Dict[str, str] = {}
        for r in range(self.table_shortcuts.rowCount()):
            act = self.table_shortcuts.item(r, 0).text()
            key = self.table_shortcuts.item(r, 1).text().strip().upper()
            if key in used_shortcuts:
                QMessageBox.warning(
                    self,
                    tr("dialog.shortcuts.conflict_title"),
                    tr(
                        "dialog.shortcuts.conflict",
                        key=key,
                        first=used_shortcuts[key],
                        second=act,
                    ),
                )
                return
            if key:
                used_shortcuts[key] = act
        shortcut_data = {}
        for r in range(self.table_shortcuts.rowCount()):
            item = self.table_shortcuts.item(r, 0)
            shortcut_data[item.data(Qt.ItemDataRole.UserRole)] = (
                self.table_shortcuts.item(r, 1).text().strip()
            )
        self.settings.setValue("keyboard_shortcuts", shortcut_data)

        def_tw, def_th = self.get_selected_default_map_tile_size()
        self.config_manager.set_default_map_tile_size(def_tw, def_th)
        self.settings.setValue("default_tile_size_idx", self.combo_tile_size.currentIndex())
        self.settings.setValue("grid_opacity", self.slider_grid_opacity.value())
        self.settings.setValue("show_grid", self.chk_show_grid.isChecked())
        self.settings.setValue("show_hud", self.chk_show_hud.isChecked())
        self.settings.setValue("render_checkerboard", self.chk_checkerboard.isChecked())
        self.settings.setValue("theme_idx", self.combo_theme.currentIndex())
        if self.chk_linux_xwayland is not None:
            self.settings.setValue("workspace/linux_prefer_xwayland", self.chk_linux_xwayland.isChecked())
        light_id = self.combo_sys_light.currentData() or "light"
        dark_id = self.combo_sys_dark.currentData() or "dark"
        self.theme_manager.set_system_follow(
            self.chk_system_theme.isChecked(), light_id=light_id, dark_id=dark_id, persist=True
        )
        acc_mode = "custom" if self.radio_accent_custom.isChecked() else "theme"
        self.theme_manager.set_accent_override(
            acc_mode,
            color_hex=self.edit_accent_color.text() if acc_mode == "custom" else None,
            persist=True,
        )
        self.theme_manager.set_ui_font_size(self.spin_font_size.value(), persist=True)
        if not self.chk_system_theme.isChecked():
            selected_item = self.list_themes.currentItem()
            selected_id = selected_item.data(Qt.ItemDataRole.UserRole) if selected_item else None
            if selected_id and self.theme_manager.get_theme(selected_id):
                self.theme_manager.set_active_theme(selected_id, persist=True)
            else:
                self.theme_manager.set_active_by_index(self.combo_theme.currentIndex(), persist=True)
        else:
            app = QApplication.instance()
            if app is not None:
                self.theme_manager._apply_to_app(self.theme_manager.get_active_theme())
        self._initial_appearance_state = self.theme_manager.snapshot_state()
        self.settings.setValue("rot_step_idx", self.combo_rot_step.currentIndex())
        self.settings.setValue("snap_default", self.chk_snap_default.isChecked())
        self.settings.setValue("autosave_interval_idx", self.combo_autosave.currentIndex())

        language = self.combo_language.currentData()
        if language in ("en", "pl"):
            get_localization().set_language(language)

        # Save Global Import Settings
        self.config_manager.set_import_settings(
            tile_width=self.spin_imp_width.value(),
            tile_height=self.spin_imp_height.value(),
            margin_x=self.spin_imp_margin_x.value(),
            margin_y=self.spin_imp_margin_y.value(),
            spacing_x=self.spin_imp_spacing_x.value(),
            spacing_y=self.spin_imp_spacing_y.value(),
            skip_dialog_on_single=self.chk_imp_skip_single.isChecked(),
        )

        # Save Update Settings
        upd_mode = self.combo_update_mode.currentData() or MODE_AUTO_NEXT_LAUNCH
        upd_pre = self.chk_update_prereleases.isChecked()
        self.config_manager.set_app_setting("update_mode", upd_mode)
        self.config_manager.set_app_setting("update_include_prereleases", upd_pre)
        if self.update_manager is not None:
            self.update_manager.set_update_mode(upd_mode)
            self.update_manager.set_include_prereleases(upd_pre)

        self.accept()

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
            else self.theme_manager.get_base_active_theme().token("accent", "#3b82f6")
        )
        self.btn_accent_picker.setStyleSheet(
            f"background-color: {color_hex}; border: 1px solid #71717a; border-radius: 3px;"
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

    def _pick_custom_accent(self) -> None:
        initial = parse_color(self.theme_manager.get_custom_accent())
        chosen = QColorDialog.getColor(initial, self, tr("theme.editor.pick_color"))
        if chosen.isValid():
            self.radio_accent_custom.setChecked(True)
            self.theme_manager.set_accent_override("custom", chosen.name(), persist=False)
            self._sync_accent_controls_ui()

    def _on_accent_text_edited(self) -> None:
        parsed = parse_user_color(self.edit_accent_color.text())
        if parsed:
            self.radio_accent_custom.setChecked(True)
            self.theme_manager.set_accent_override("custom", parsed, persist=False)
        self._sync_accent_controls_ui()

    def _apply_quick_accent(self, color_hex: str) -> None:
        self.radio_accent_custom.setChecked(True)
        self.theme_manager.set_accent_override("custom", color_hex, persist=False)
        self._sync_accent_controls_ui()

    def _reset_accent_to_theme(self) -> None:
        self.radio_accent_theme.setChecked(True)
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

    def reject(self) -> None:
        # Atomically restore theme, system-follow, accent override, and UI font size on Cancel
        self.theme_manager.restore_state(self._initial_appearance_state, persist=False)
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
        u_layout.addWidget(self.grp_update_prefs)

        self.grp_update_status = QGroupBox(tr("updater.settings.section_status"))
        stat_form = QFormLayout(self.grp_update_status)
        stat_form.setSpacing(6)

        self.lbl_upd_current_val = QLabel(APP_VERSION)
        self.lbl_upd_latest_val = QLabel("—")
        self.lbl_upd_last_check_val = QLabel(tr("updater.settings.never_checked"))
        self.lbl_upd_state_val = QLabel("")
        self.lbl_upd_state_val.setWordWrap(True)

        self.lbl_upd_current_hdr = QLabel(tr("updater.current_version"))
        self.lbl_upd_latest_hdr = QLabel(tr("updater.settings.latest_version"))
        self.lbl_upd_last_check_hdr = QLabel(tr("updater.settings.last_checked"))
        stat_form.addRow(self.lbl_upd_current_hdr, self.lbl_upd_current_val)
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
            self.update_manager.state_changed.connect(lambda *_: self._refresh_updates_tab_status())
            self.update_manager.error_occurred.connect(self._on_updates_error_status)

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
        self.lbl_upd_latest_hdr.setText(tr("updater.settings.latest_version"))
        self.lbl_upd_last_check_hdr.setText(tr("updater.settings.last_checked"))
        self.btn_upd_check_now.setText(tr("updater.btn_check_now"))
        self.btn_upd_open_dialog.setText(tr("updater.settings.open_details"))
        self.btn_upd_cancel_dl.setText(tr("updater.btn_cancel_download"))
        self._refresh_updates_tab_status()

    def _refresh_updates_tab_status(self) -> None:
        if not hasattr(self, "lbl_upd_latest_val"):
            return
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
