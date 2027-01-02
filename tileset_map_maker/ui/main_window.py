# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
import sys
from datetime import datetime
from typing import Any, Optional, List, Dict, Tuple
from PyQt6.QtCore import Qt, QSize, QSettings, QTimer
from PyQt6.QtWidgets import (
    QMainWindow,
    QWidget,
    QDialog,
    QHBoxLayout,
    QVBoxLayout,
    QDockWidget,
    QToolButton,
    QTabWidget,
    QStatusBar,
    QScrollArea,
    QSizePolicy,
    QLabel,
    QFileDialog,
    QMessageBox,
    QInputDialog,
    QApplication,
)
from PyQt6.QtGui import QAction, QIcon, QKeyEvent, QColor

from ..models.project import Project
from ..models.asset import Asset, AssetType, SelectedSubTile
from ..models.layer import CollisionShape, ItemType, MapItem
from ..core.asset_manager import AssetManager, INVALID_IMAGE_ERROR_PREFIX
from ..core.config_manager import ConfigManager
from ..core.render_engine import RenderEngine
from ..core.history import HistoryManager, RemoveMapCommand
from ..core.project_io import ProjectIO
from ..core.autosave_manager import AutosaveManager
from ..core.autotile_engine import AutoTileEngine
from ..core.set_manager import SetManager
from ..core.stamp_manager import StampManager
from ..core.updater import UpdateManager
from ..core.app_services import DiagnosticService, InterfaceProfileService
from ..core.shortcuts import ShortcutManager
from ..models.terrain import TerrainGenerator
from ..core.tools.select_tool import SelectTool
from ..core.tools.wand import WandTool
from ..core.tools.object_tool import ObjectTool
from ..core.tools.collision_tool import CollisionTool
from ..core.tools.base import BaseTool
from .icons import IconFactory
from .map_canvas import MapCanvas
from .tileset_palette_widget import ElidedLabel, TilesetPaletteWidget, format_import_error
from .map_tab_bar import MapTabBar
from .properties_panel import PropertiesPanel
from .history_panel import HistoryPanel
from .layer_panel import LayerPanel
from .stamps_panel import StampsLibraryPanel
from .paths_panel import PathsPanel
from .dialogs.stamp_dialogs import (
    CreateStampFromGroupDialog,
    LayerMappingDialog,
    SaveStampDialog,
)
from .tool_panel import ToolPanel, CompactToolDockTitleBar
from .brush_options_bar import BrushOptionsBar
from .widgets.context_tool_bar import ContextToolBar
from .widgets.switch_toggle import SwitchToggle
from .widgets.update_toast import UpdateToastWidget
from .toolbar_manager import ToolbarManager, CustomizableToolBar, ToolbarEditModeBanner
from .minimap_widget import MinimapWidget
from .dialogs import MapSettingsDialog, NewMapDialog, ExportDialog, AnimatedExportDialog, TmxExportScopeDialog, ShortcutsDialog, PreferencesDialog, UpdateDialog
from .dock_manager import DockManager
from .drag_safety import DragSafetyManager
from .dialogs.path_generator_dialog import PathGeneratorDialog
from .dialogs.tileset_import_dialog import TilesetImportDialog
from .dialogs.terrain_generator_dialog import TerrainGeneratorDialog
from .notification_center import NotificationBanner
from .theme_manager import get_theme_manager
from ..core.localization import init_localization, tr, retranslate_application


LAYOUT_VERSION = 5


def _scrollable_dock_content(
    widget: QWidget, *, horizontal_scroll: bool = True
) -> QScrollArea:
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QScrollArea.Shape.NoFrame)
    if not horizontal_scroll:
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        widget.setMinimumWidth(0)
        widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
    scroll.setWidget(widget)
    return scroll


class MainWindow(QMainWindow):
    """Main window for TileSet Map Maker desktop application (Etap 2 Advanced)."""

    def __init__(
        self,
        config_manager: Optional[ConfigManager] = None,
        settings: Optional[QSettings] = None,
    ):
        super().__init__()
        self.setObjectName("TileSetMapMakerMainWindow")
        self._testing_mode = (
            "unittest" in sys.modules
            or "--smoke-test" in sys.argv
            or os.environ.get("TILESET_MM_TESTING", "").strip().lower()
            in {"1", "true", "yes", "on"}
        )
        self._app_settings = settings or QSettings("TileSetMapMaker", "TileSetMapMaker")
        self.drag_safety = DragSafetyManager(QApplication.instance())
        self.diagnostics = DiagnosticService()
        self.config_manager = config_manager or ConfigManager()
        self.localization = init_localization(self.config_manager)
        self.config_manager.migrate_from_qsettings(self._app_settings)
        self.localization.languageChanged.connect(self._apply_language)
        self.setWindowTitle(tr("app.title"))
        self.resize(1400, 880)

        # Core systems
        self.asset_manager = AssetManager()
        self.asset_manager.set_import_defaults_provider(self.config_manager)
        self.project = self._build_default_project()
        self.map_histories: Dict[str, HistoryManager] = {}
        self.history_manager = self.get_map_history(self.project.active_map_id)
        # Per-map dirty tracking: history depth/top command at the last save or load
        # per map id. A map is dirty when its MapModel was modified or its history
        # moved away from that saved marker (see _is_map_dirty).
        self._map_save_markers: Dict[str, Tuple[int, Optional[object]]] = {}
        self._last_closed_map_name: Optional[str] = None
        self.set_manager = SetManager()
        self.stamp_manager = StampManager()
        self.autotile_engine = AutoTileEngine(asset_manager=self.asset_manager)
        self.terrain_generator = TerrainGenerator()
        shortcut_settings = self._app_settings
        self.shortcut_manager = ShortcutManager(shortcut_settings)
        self.profile_service = InterfaceProfileService(shortcut_settings)
        self.autosave_manager = AutosaveManager(self.project, self.asset_manager, parent=self)
        self.autosave_manager.autosaved.connect(self._on_autosaved)
        self._autosave_prompt_skip: set = set()

        self.render_engine = RenderEngine(self.asset_manager, autotile_engine=self.autotile_engine)

        self._init_ui()
        self._init_shortcuts()
        self._connect_events()
        self._restore_settings()
        self.apply_app_preferences(initial=True)
        self._update_title()
        self._update_status_bar()
        self._apply_language(self.localization.get_language())
        if getattr(self.config_manager, "config_load_recovered", False):
            backup_path = (
                getattr(self.config_manager, "corrupt_backup_path", None)
                or self.config_manager.config_path
            )
            self.notification_banner.show_message(
                tr("notify.config_recovered", path=backup_path), "warning"
            )
        if not self._testing_mode:
            startup_recovered = self._check_startup_autosave_recovery()
            if (
                not startup_recovered
                and self.config_manager.get_app_setting("startup_behavior", "new_map") == "restore_last"
            ):
                last_path = self.config_manager.get_last_project_path()
                if last_path and os.path.isfile(last_path):
                    QTimer.singleShot(150, lambda p=last_path: self.open_project(p))
            if not shortcut_settings.value("onboarding_completed", False, type=bool):
                QTimer.singleShot(250, self.show_onboarding)

    def _init_ui(self) -> None:
        central_container = QWidget()
        central_layout = QVBoxLayout(central_container)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)
        self.central_layout = central_layout
        self.notification_banner = NotificationBanner(central_container)

        # Contextual Brush Options Ribbon (Top of Canvas)
        self.canvas = MapCanvas(
            project=self.project,
            render_engine=self.render_engine,
            asset_manager=self.asset_manager,
            history_manager=self.history_manager,
        )
        self.canvas.show_hud = bool(self.config_manager.get_app_setting("show_hud", False))
        self.canvas.tool_context.autotile_engine = self.autotile_engine
        self.canvas.tool_context.stamp_manager = self.stamp_manager
        self.canvas.tool_context.set_manager = self.set_manager

        self.brush_options = BrushOptionsBar(
            self.canvas.tool_context.brush_settings,
            autotile_engine=self.autotile_engine,
            asset_manager=self.asset_manager,
            project=self.project,
            history_manager=self.history_manager,
        )
        self.brush_options.options_changed.connect(self._on_brush_options_changed)

        # Multi-Map Tab Bar (Aseprite & Tiled style)
        self.map_tab_bar = MapTabBar(self.project, central_container)
        central_layout.addWidget(self.map_tab_bar)

        # Compact Contextual Tool Options Strip (directly below map tabs, above MapCanvas)
        self.context_tool_bar = ContextToolBar(central_container)
        central_layout.addWidget(self.context_tool_bar)

        # Middle row: Map Canvas (central area expands to fill all space)
        mid_widget = QWidget()
        mid_layout = QHBoxLayout(mid_widget)
        mid_layout.setContentsMargins(0, 0, 0, 0)
        mid_layout.setSpacing(0)

        self.tool_panel = ToolPanel()
        self.canvas.tool_context.selection_tool = self.tool_panel.get_tool("select")
        mid_layout.addWidget(self.canvas, 1)

        central_layout.addWidget(mid_widget, 1)
        central_layout.addWidget(self.notification_banner)
        self.setCentralWidget(central_container)

        # Initial tool setup
        self.canvas.set_tool(self.tool_panel.get_tool("brush"))

        # Configure Photoshop / Aseprite / Tiled style docking options
        self.setDockOptions(
            QMainWindow.DockOption.AllowTabbedDocks
            | QMainWindow.DockOption.AllowNestedDocks
        )

        # Tabs on top of tabbed dock groups (Photoshop / Tiled style)
        self.setTabPosition(Qt.DockWidgetArea.AllDockWidgetAreas, QTabWidget.TabPosition.North)
        self.setTabShape(QTabWidget.TabShape.Rounded)

        # Full-height vertical left and right dock areas
        self.setCorner(Qt.Corner.TopLeftCorner, Qt.DockWidgetArea.LeftDockWidgetArea)
        self.setCorner(Qt.Corner.BottomLeftCorner, Qt.DockWidgetArea.LeftDockWidgetArea)
        self.setCorner(Qt.Corner.TopRightCorner, Qt.DockWidgetArea.RightDockWidgetArea)
        self.setCorner(Qt.Corner.BottomRightCorner, Qt.DockWidgetArea.RightDockWidgetArea)

        dock_features = (
            QDockWidget.DockWidgetFeature.DockWidgetMovable
            | QDockWidget.DockWidgetFeature.DockWidgetFloatable
            | QDockWidget.DockWidgetFeature.DockWidgetClosable
        )

        # 1. Tool Dock (draggable toolbox, dockable to left, right, top, bottom, or floating)
        self.tool_dock = QDockWidget(tr("dock.tools"), self)
        self.tool_dock.setObjectName("ToolDock")
        self.tool_dock.setFeatures(dock_features)
        self.tool_dock.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
        self.tool_dock.setMinimumWidth(44)
        self.tool_dock.setToolTip(tr("dock.tools"))
        self._tool_dock_title_bar = CompactToolDockTitleBar(self.tool_dock, tr("dock.tools"))
        self.tool_dock.setTitleBarWidget(self._tool_dock_title_bar)
        self.tool_dock.setWidget(self.tool_panel)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.tool_dock)

        # 2. Tileset Palette coordinator (supports separate preview & library docks)
        self.tileset_palette = TilesetPaletteWidget(
            self.asset_manager,
            config_manager=self.config_manager,
            parent=self,
            standalone=False,
            settings=self._app_settings,
        )
        self.tileset_palette.autotile_engine = self.autotile_engine
        self.tileset_palette.refresh_autotiles()

        # 3. Tileset Preview Dock (top section: interactive canvas & tile selector)
        self.tileset_preview_dock = QDockWidget(tr("dock.tileset_preview"), self)
        self.tileset_preview_dock.setObjectName("TilesetPreviewDock")
        self.tileset_preview_dock.setFeatures(dock_features)
        self.tileset_preview_dock.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
        self.tileset_preview_dock.setWidget(_scrollable_dock_content(self.tileset_palette.top_widget))
        self.tileset_dock = self.tileset_preview_dock  # Backward compatibility alias
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.tileset_preview_dock)

        # 4. Tileset Library Dock (bottom section: folders, tree, import buttons)
        self.tileset_library_dock = QDockWidget(tr("dock.tileset_library"), self)
        self.tileset_library_dock.setObjectName("TilesetLibraryDock")
        self.tileset_library_dock.setFeatures(dock_features)
        self.tileset_library_dock.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
        self.tileset_library_dock.setWidget(
            _scrollable_dock_content(
                self.tileset_palette.bottom_widget, horizontal_scroll=False
            )
        )
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.tileset_library_dock)

        # 4b. Stamps Library Dock (tabbed next to Tileset Library by default — zero extra canvas space!)
        self.stamp_manager.bind_project(self.project)
        self.stamps_dock = QDockWidget(tr("dock.stamps"), self)
        self.stamps_dock.setObjectName("StampsDock")
        self.stamps_dock.setFeatures(dock_features)
        self.stamps_dock.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
        self.stamps_panel = StampsLibraryPanel(
            self.stamp_manager,
            self.asset_manager,
            get_paint_item=self._get_current_stamp_paint_item,
            get_project_tile_size=lambda: self.project.tile_size,
            settings=self._app_settings,
            parent=self.stamps_dock,
        )
        self.stamps_dock.setWidget(
            _scrollable_dock_content(self.stamps_panel, horizontal_scroll=False)
        )
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.stamps_dock)

        # 4c. Independent Paths Library Dock (tabbed alongside Tileset Library & Stamps by default)
        self.paths_dock = QDockWidget(tr("dock.paths"), self)
        self.paths_dock.setObjectName("PathsDock")
        self.paths_dock.setFeatures(dock_features)
        self.paths_dock.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
        self.paths_panel = PathsPanel(
            self.autotile_engine,
            self.asset_manager,
            get_current_tileset_id=lambda: (
                self.tileset_palette.canvas.current_asset.id
                if hasattr(self, "tileset_palette") and self.tileset_palette.canvas.current_asset
                else None
            ),
            settings=self._app_settings,
            parent=self.paths_dock,
        )
        self.tileset_palette.paths_panel = self.paths_panel
        self.paths_panel.path_activated.connect(self._on_path_activated_from_panel)
        self.paths_panel.create_path_requested.connect(self.open_path_generator_dialog)
        self.paths_panel.edit_path_requested.connect(
            lambda at_id: self.open_path_generator_dialog(edit_autotile_id=at_id)
        )
        self.paths_panel.show_source_tileset_requested.connect(self._show_source_tileset_in_library)
        self.paths_panel.paths_modified.connect(self._on_paths_panel_modified)
        self.paths_dock.setWidget(
            _scrollable_dock_content(self.paths_panel, horizontal_scroll=False)
        )
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.paths_dock)

        # Wire StampTool multi-layer mapping resolver & Tileset Preview -> Create Stamp
        stamp_tool = self.tool_panel.get_tool("stamp")
        if hasattr(stamp_tool, "layer_mapping_resolver"):
            stamp_tool.layer_mapping_resolver = self._resolve_stamp_layer_mapping
        self.stamps_panel.stamp_activated.connect(self._on_stamp_activated_from_library)
        self.stamps_panel.randomizer_pool_requested.connect(self._on_stamp_randomizer_pool_requested)
        self.tileset_palette.canvas.create_stamp_from_selection_requested.connect(
            self.create_stamp_from_tileset_preset
        )
        self.tileset_palette.canvas.create_animated_tile_requested.connect(
            self.open_animated_tile_dialog
        )

        # 5. Right Docks: Minimap (top), Layers (middle - always accessible), Properties & History (bottom tabbed)
        self.layer_dock = QDockWidget(tr("dock.layers"), self)
        self.layer_dock.setObjectName("RightDockLayers")
        self.layer_dock.setFeatures(dock_features)
        self.layer_dock.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
        self.layer_panel = LayerPanel(self.project, self.history_manager, self.layer_dock)
        self.layer_panel.asset_manager = self.asset_manager
        self.layer_panel.stamp_from_group_callback = self.create_stamp_from_group
        self.layer_dock.setWidget(
            _scrollable_dock_content(self.layer_panel, horizontal_scroll=False)
        )
        self.right_dock = self.layer_dock  # Backward compatibility alias
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.layer_dock)

        # 6. Properties Dock
        self.properties_dock = QDockWidget(tr("dock.properties"), self)
        self.properties_dock.setObjectName("PropertiesDock")
        self.properties_dock.setFeatures(dock_features)
        self.properties_dock.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
        self.properties_panel = PropertiesPanel(self.project, self.asset_manager, self.properties_dock)
        self.properties_panel.history_provider = self.get_map_history
        self.properties_panel.set_history_manager(self.history_manager)
        self.properties_dock.setWidget(self.properties_panel)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.properties_dock)

        # 7. History Dock
        self.history_dock = QDockWidget(tr("dock.history"), self)
        self.history_dock.setObjectName("HistoryDock")
        self.history_dock.setFeatures(dock_features)
        self.history_dock.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
        self.history_panel = HistoryPanel(self.history_manager, self.history_dock)
        self.history_dock.setWidget(
            _scrollable_dock_content(self.history_panel, horizontal_scroll=False)
        )
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.history_dock)

        # 8. Minimap Dock (TASK-505)
        self.minimap_dock = QDockWidget(tr("dock.minimap"), self)
        self.minimap_dock.setObjectName("MinimapDock")
        self.minimap_dock.setFeatures(dock_features)
        self.minimap_dock.setAllowedAreas(Qt.DockWidgetArea.AllDockWidgetAreas)
        self.minimap_widget = MinimapWidget(self.project, self.render_engine, self.canvas, self.minimap_dock)
        self.minimap_dock.setWidget(self.minimap_widget)
        self.minimap_dock.visibilityChanged.connect(self.minimap_widget.set_panel_visible)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.minimap_dock)

        # Unified multi-monitor DockManager for all dockable panels
        self.dock_manager = DockManager(self)
        for _dock in (
            self.tool_dock,
            self.tileset_preview_dock,
            self.tileset_library_dock,
            self.stamps_dock,
            self.paths_dock,
            self.layer_dock,
            self.properties_dock,
            self.history_dock,
            self.minimap_dock,
        ):
            self.dock_manager.register_dock(_dock)

        # Apply the single canonical default single-window dock layout
        self._reset_dock_layout(fit_canvas=False)

        # Top Menu Bar & Toolbar (menubar creates shared QActions registered into MainToolBar)
        self._init_toolbar()
        self._init_menubar()
        self._register_secondary_toolbar_items()
        self.toolbar_manager.load_layout()
        self._apply_shortcuts()
        self._refresh_context_tool_bar("brush")

        # Status Bar (clean essentials on left + compact zoom & quick-restore on right)
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)

        self.lbl_status_pos = ElidedLabel(f"{tr('status.cursor')}: (0, 0)")
        self.lbl_status_size = ElidedLabel(f"{tr('status.size')}: {self.project.map_width}x{self.project.map_height} ({self.project.tile_size}px)")
        self.lbl_status_zoom = QLabel(f"{tr('status.zoom')}: 200%")
        self.lbl_status_layer = ElidedLabel(f"{tr('status.layer')}: {tr('status.none')}")
        self.lbl_status_asset = ElidedLabel(f"{tr('status.asset')}: {tr('status.none')}")
        self.lbl_status_performance = QLabel(tr("status.perf_idle"))

        for label in (self.lbl_status_pos, self.lbl_status_size, self.lbl_status_layer, self.lbl_status_asset):
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self.status_bar.addWidget(label, 1)

        # Compact Zoom Controls on right side of Status Bar
        self._zoom_bar = QWidget(self.status_bar)
        zoom_lay = QHBoxLayout(self._zoom_bar)
        zoom_lay.setContentsMargins(0, 0, 4, 0)
        zoom_lay.setSpacing(2)
        self._btn_zoom_out = QToolButton(self._zoom_bar)
        self._btn_zoom_out.setText("−")
        self._btn_zoom_out.setFixedSize(20, 20)
        self._btn_zoom_out.setToolTip(tr("action.zoom_out"))
        self._btn_zoom_out.clicked.connect(lambda: self.canvas.set_zoom(self.canvas.zoom / 1.25))
        self._btn_zoom_reset = QToolButton(self._zoom_bar)
        self._btn_zoom_reset.setText("200%")
        self._btn_zoom_reset.setMinimumWidth(44)
        self._btn_zoom_reset.setFixedHeight(20)
        self._btn_zoom_reset.setToolTip(tr("action.zoom_reset"))
        self._btn_zoom_reset.clicked.connect(lambda: self.canvas.set_zoom(1.0))
        self._btn_zoom_in = QToolButton(self._zoom_bar)
        self._btn_zoom_in.setText("+")
        self._btn_zoom_in.setFixedSize(20, 20)
        self._btn_zoom_in.setToolTip(tr("action.zoom_in"))
        self._btn_zoom_in.clicked.connect(lambda: self.canvas.set_zoom(self.canvas.zoom * 1.25))
        zoom_lay.addWidget(self._btn_zoom_out)
        zoom_lay.addWidget(self._btn_zoom_reset)
        zoom_lay.addWidget(self._btn_zoom_in)
        self.status_bar.addPermanentWidget(self._zoom_bar)

        # Quick-restore bar for collapsed/hidden dock panels
        self._collapsed_dock_bar = QWidget(self.status_bar)
        self._collapsed_dock_layout = QHBoxLayout(self._collapsed_dock_bar)
        self._collapsed_dock_layout.setContentsMargins(0, 0, 4, 0)
        self._collapsed_dock_layout.setSpacing(3)
        self._collapsed_dock_buttons: Dict[QDockWidget, QToolButton] = {}
        self.status_bar.addPermanentWidget(self._collapsed_dock_bar)
        self._setup_quick_collapse_bar()

        self.status_bar.addPermanentWidget(self.lbl_status_performance)
        show_diag = QSettings("TileSetMapMaker", "TileSetMapMaker").value("status/show_diagnostics", False, type=bool)
        self.lbl_status_performance.setVisible(show_diag)
        if hasattr(self, "act_show_diagnostics"):
            self.act_show_diagnostics.setChecked(show_diag)
        self.performance_timer = QTimer(self)
        self.performance_timer.setInterval(1000)
        self.performance_timer.timeout.connect(self._update_performance_status)
        if show_diag:
            self.performance_timer.start()

        # Live ThemeManager repaint hook
        self._theme_manager = get_theme_manager()
        self._theme_manager.theme_changed.connect(self._on_theme_changed)

        # Automatic Updater (non-blocking, async GitHub Releases)
        self._pending_restart_update: bool = False
        self._update_dialog: Optional[UpdateDialog] = None
        self.update_manager = UpdateManager(self.config_manager, parent=self)
        self.btn_update_badge = QToolButton(self.status_bar)
        self.btn_update_badge.setIcon(IconFactory.get_icon("update", 14))
        self.btn_update_badge.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.btn_update_badge.setVisible(False)
        self.btn_update_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_update_badge.clicked.connect(lambda: self.open_update_dialog(check_now=False))
        self.status_bar.addPermanentWidget(self.btn_update_badge)
        self.update_manager.update_available.connect(self._on_update_available)
        self.update_manager.download_ready.connect(self._on_update_download_ready)
        self.update_toast = UpdateToastWidget(
            self.update_manager,
            on_restart_requested=self._request_restart_and_update,
            on_open_details=lambda: self.open_update_dialog(check_now=False),
            parent=self,
        )
        if (
            os.environ.get("TMM_DISABLE_UPDATE_CHECK") != "1"
            and not self._testing_mode
        ):
            self.update_manager.start_background_schedule()

    def _on_brush_options_changed(self) -> None:
        self.canvas.update()
        bs = self.canvas.tool_context.brush_settings
        if hasattr(self, "tileset_palette") and hasattr(self.tileset_palette, "set_brush_transform"):
            self.tileset_palette.set_brush_transform(
                flip_h=bs.flip_horizontal,
                flip_v=bs.flip_vertical,
                rotation=bs.rotation,
            )
        if hasattr(self, "context_tool_bar"):
            self._refresh_context_tool_bar(getattr(self.brush_options, "active_tool_name", "brush"))

    def _reset_transforms(self) -> None:
        bs = self.canvas.tool_context.brush_settings
        bs.rotation = 0
        bs.flip_horizontal = False
        bs.flip_vertical = False
        if hasattr(self, "brush_options"):
            self.brush_options.sync_transform_buttons()
        self._on_brush_options_changed()

    def _refresh_context_tool_bar(self, tool_key: str) -> None:
        """Updates the unified contextual strip below map tabs for the active tool."""
        if not hasattr(self, "context_tool_bar"):
            return

        bar = self.context_tool_bar
        bar.clear_items()
        bar.setVisible(True)
        bar.set_tool_header(tool_key, tr(f"tool.{tool_key}"))

        bs = self.canvas.tool_context.brush_settings

        if tool_key == "collision":
            from PyQt6.QtWidgets import QComboBox

            collision_tool = self.tool_panel.get_tool("collision")
            if not isinstance(collision_tool, CollisionTool):
                collision_tool = None
            bar.add_separator()
            if collision_tool is not None:
                cmb_shape = QComboBox(bar)
                cmb_shape.addItem(
                    tr("collision.shape_rectangle"), CollisionShape.RECTANGLE.value
                )
                cmb_shape.addItem(
                    tr("collision.shape_ellipse"), CollisionShape.ELLIPSE.value
                )
                current_shape = getattr(collision_tool.shape, "value", "rectangle")
                idx_shape = cmb_shape.findData(current_shape)
                if idx_shape >= 0:
                    cmb_shape.setCurrentIndex(idx_shape)
                cmb_shape.currentIndexChanged.connect(
                    lambda _i, c=cmb_shape, t=collision_tool: t.set_shape(c.currentData())
                )
                bar.add_widget(cmb_shape)
                bar.add_button(
                    text=tr("collision.snap_grid"),
                    icon_name="grid",
                    tooltip=tr("collision.snap_grid_tooltip"),
                    checkable=True,
                    checked=bool(getattr(collision_tool, "snap_to_grid", True)),
                    on_toggled=lambda ch, t=collision_tool: setattr(
                        t, "snap_to_grid", bool(ch)
                    ),
                )
                bar.add_separator()
                bar.add_button(
                    text=tr("collision.delete_selected"),
                    icon_name="trash",
                    tooltip=tr("collision.delete_selected_tooltip"),
                    on_clicked=self._delete_selection,
                )
            active_layer = self.project.get_active_layer()
            if active_layer is None or active_layer.layer_type != "collision":
                hint = QLabel(tr("collision.requires_layer"), bar)
                hint.setObjectName("CollisionLayerHint")
                bar.add_widget(hint)
            bar.finalize_layout()
            return

        if tool_key in ("brush", "eraser"):
            from PyQt6.QtWidgets import QSpinBox

            bar.add_separator()
            lbl_sz = QLabel(tr("brush.size"), bar)
            bar.add_widget(lbl_sz)

            spin_sz = QSpinBox(bar)
            spin_sz.setRange(1, 16)
            current_sz = bs.eraser_size if tool_key == "eraser" else bs.size
            spin_sz.setValue(max(1, min(16, int(current_sz))))
            spin_sz.setSuffix("×")
            spin_sz.setAlignment(Qt.AlignmentFlag.AlignCenter)
            fm = spin_sz.fontMetrics()
            spin_sz.setMinimumWidth(max(68, fm.horizontalAdvance("16×") + 38))
            spin_sz.setMinimumHeight(max(26, fm.height() + 8))
            spin_sz.setToolTip(tr("brush.size"))

            def _on_size_changed(val: int, is_eraser: bool = (tool_key == "eraser")) -> None:
                if is_eraser:
                    bs.eraser_size = val
                else:
                    bs.size = val
                if hasattr(self, "brush_options") and hasattr(self.brush_options, "spin_size"):
                    self.brush_options.spin_size.blockSignals(True)
                    self.brush_options.spin_size.setValue(val)
                    self.brush_options.spin_size.blockSignals(False)
                self.canvas.update()

            spin_sz.valueChanged.connect(_on_size_changed)
            bar.add_widget(spin_sz)

        if tool_key in ("select", "wand"):
            bar.add_separator()
            for act, icon_name in (
                (getattr(self, "act_cut", None), "cut"),
                (getattr(self, "act_copy", None), "copy"),
                (getattr(self, "act_paste", None), "paste"),
                (getattr(self, "act_del", None), "trash"),
            ):
                if act is not None:
                    bar.add_button(action=act, icon_name=icon_name)

            act_save_stamp = getattr(self, "act_save_stamp", None)
            if act_save_stamp is not None:
                bar.add_separator()
                bar.add_button(action=act_save_stamp, icon_name="save_stamp")

        if tool_key in ("brush", "fill", "line", "rect"):
            bar.add_separator()
            bar.add_button(
                text=f"{bs.rotation}°",
                icon_name="rotate",
                tooltip=tr("dialog.shortcuts.rotate"),
                on_clicked=lambda: self.rotate_brush(clockwise=True),
            )
            bar.add_button(
                text=tr("brush.flip_h"),
                icon_name="flip-horizontal",
                tooltip=tr("brush.flip_h_tooltip"),
                checkable=True,
                checked=bool(bs.flip_horizontal),
                on_toggled=lambda ch: self._set_brush_flip(horizontal=True, enabled=ch),
            )
            bar.add_button(
                text=tr("brush.flip_v"),
                icon_name="flip-vertical",
                tooltip=tr("brush.flip_v_tooltip"),
                checkable=True,
                checked=bool(bs.flip_vertical),
                on_toggled=lambda ch: self._set_brush_flip(horizontal=False, enabled=ch),
            )
            if bs.rotation or bs.flip_horizontal or bs.flip_vertical:
                bar.add_separator()
                bar.add_button(
                    text=tr("action.reset_transforms"),
                    icon_name="refresh",
                    tooltip=tr("action.reset_transforms"),
                    on_clicked=self._reset_transforms,
                )

        if tool_key == "stamp":
            from PyQt6.QtWidgets import QComboBox

            stamp_tool = self.tool_panel.get_tool("stamp")
            active_stamp = self.stamp_manager.get_active_stamp()
            all_stamps = self.stamp_manager.query_stamps()

            if all_stamps:
                cmb_stamp = QComboBox(bar)
                cmb_stamp.setMinimumWidth(110)
                cmb_stamp.setMaximumWidth(190)
                for st in all_stamps:
                    cmb_stamp.addItem(st.name, st.id)
                if active_stamp is not None:
                    idx_st = cmb_stamp.findData(active_stamp.id)
                    if idx_st >= 0:
                        cmb_stamp.setCurrentIndex(idx_st)

                def _on_stamp_picked(_i: int, c=cmb_stamp) -> None:
                    sid = c.currentData()
                    if sid:
                        self._on_stamp_activated_from_library(sid)

                cmb_stamp.currentIndexChanged.connect(_on_stamp_picked)
                bar.add_widget(cmb_stamp)
            else:
                lbl_name = QLabel(tr("stamp.none_selected"), bar)
                bar.add_widget(lbl_name)

            # Placement mode selector (Transparent / Replace / Empty Only)
            cmb_mode = QComboBox(bar)
            cmb_mode.addItem(tr("stamp.mode.transparent"), "transparent")
            cmb_mode.addItem(tr("stamp.mode.replace"), "replace")
            cmb_mode.addItem(tr("stamp.mode.empty_only"), "empty_only")
            idx_m = cmb_mode.findData(getattr(stamp_tool, "placement_mode", "transparent"))
            if idx_m >= 0:
                cmb_mode.setCurrentIndex(idx_m)
            cmb_mode.currentIndexChanged.connect(
                lambda _i, c=cmb_mode, st=stamp_tool: setattr(st, "placement_mode", c.currentData())
            )
            bar.add_widget(cmb_mode)

            # Group: Rotation & Flips
            bar.add_separator()
            bar.add_button(
                text=f"{getattr(stamp_tool, 'rotation', 0)}°",
                icon_name="rotate",
                tooltip=tr("stamp.action.rotate_90"),
                on_clicked=self._rotate_stamp_tool,
            )
            bar.add_button(
                text=tr("brush.flip_h"),
                icon_name="flip-horizontal",
                tooltip=tr("brush.flip_h_tooltip"),
                checkable=True,
                checked=bool(getattr(stamp_tool, "flip_x", False)),
                on_clicked=self._flip_stamp_h,
            )
            bar.add_button(
                text=tr("brush.flip_v"),
                icon_name="flip-vertical",
                tooltip=tr("brush.flip_v_tooltip"),
                checkable=True,
                checked=bool(getattr(stamp_tool, "flip_y", False)),
                on_clicked=self._flip_stamp_v,
            )

            # Group: Continuous Placement & Randomizer
            bar.add_separator()
            bar.add_button(
                text=tr("stamp.mode.continuous"),
                icon_name="brush",
                tooltip=tr("stamp.mode.continuous"),
                checkable=True,
                checked=bool(getattr(stamp_tool, "continuous_mode", False)),
                on_toggled=lambda ch, st=stamp_tool: setattr(st, "continuous_mode", ch),
            )
            bar.add_button(
                text=tr("stamp.randomizer.toggle"),
                icon_name="randomizer",
                tooltip=tr("stamp.randomizer.toggle"),
                checkable=True,
                checked=bool(getattr(stamp_tool, "randomizer_enabled", False)),
                on_toggled=self._toggle_stamp_randomizer,
            )
            if getattr(stamp_tool, "randomizer_enabled", False):
                bar.add_button(
                    text=tr("stamp.randomizer.reroll"),
                    icon_name="dice",
                    tooltip=tr("stamp.randomizer.reroll"),
                    on_clicked=self._reroll_stamp_randomizer,
                )

            # Group: Allow Partial (themed SwitchToggle pill)
            bar.add_separator()
            sw_partial = SwitchToggle(
                text=tr("stamp.mode.allow_partial"),
                checked=bool(getattr(stamp_tool, "allow_partial_placement", False)),
                parent=bar,
                pill_width=32,
                pill_height=18,
            )
            sw_partial.toggled.connect(
                lambda ch, st=stamp_tool: setattr(st, "allow_partial_placement", ch)
            )
            bar.add_widget(sw_partial)

        bar.finalize_layout()

    def _set_brush_flip(self, horizontal: bool, enabled: bool) -> None:
        bs = self.canvas.tool_context.brush_settings
        if horizontal:
            bs.flip_horizontal = bool(enabled)
        else:
            bs.flip_vertical = bool(enabled)
        if hasattr(self, "brush_options"):
            self.brush_options.sync_transform_buttons()
        self._on_brush_options_changed()

    def _update_performance_status(self) -> None:
        summary = self.render_engine.metrics.summary()
        self.lbl_status_performance.setText(
            tr(
                "status.perf",
                ms=summary["last_render_ms"],
                items=summary["last_visible_items"],
                ram=summary["memory_mb"],
            )
        )

    def _init_toolbar(self) -> None:
        self.toolbar = CustomizableToolBar(tr("toolbar.main_name"), toolbar_id="main", parent=self)
        self.toolbar.setObjectName("MainToolBar")
        self.toolbar.setIconSize(QSize(20, 20))
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, self.toolbar)
        self.brush_options.setParent(self.toolbar)
        # BrushOptionsBar is only a holder: its controls live in the flow toolbar.
        # Left visible it was an invisible 640x480 overlay on top of the toolbar that
        # swallowed clicks on the first buttons.
        self.brush_options.hide()

        # 1. Project actions
        self.act_new = QAction(IconFactory.get_icon("new", 20), tr("action.new"), self)
        self.act_new.setToolTip(tr("tooltip.new_project"))
        self.act_new.triggered.connect(self.new_project)
        self.addAction(self.act_new)

        self.act_open = QAction(IconFactory.get_icon("open", 20), tr("action.open"), self)
        self.act_open.setToolTip(tr("tooltip.open_project"))
        self.act_open.triggered.connect(self.open_project)
        self.addAction(self.act_open)

        self.act_save = QAction(IconFactory.get_icon("save", 20), tr("action.save"), self)
        self.act_save.setToolTip(tr("tooltip.save_project"))
        self.act_save.triggered.connect(self.save_project)
        self.addAction(self.act_save)

        self.act_export = QAction(IconFactory.get_icon("export", 20), tr("action.export_png"), self)
        self.act_export.setToolTip(tr("tooltip.export_png"))
        self.act_export.triggered.connect(self.export_png_dialog)
        self.addAction(self.act_export)

        # 2. History actions
        self.act_undo = QAction(IconFactory.get_icon("undo", 20), tr("action.undo"), self)
        self.act_undo.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.act_undo.setToolTip(tr("tooltip.undo"))
        self.act_undo.setEnabled(False)
        self.act_undo.triggered.connect(lambda: self.history_manager.undo())
        self.canvas.addAction(self.act_undo)

        self.act_redo = QAction(IconFactory.get_icon("redo", 20), tr("action.redo"), self)
        self.act_redo.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.act_redo.setToolTip(tr("tooltip.redo"))
        self.act_redo.setEnabled(False)
        self.act_redo.triggered.connect(lambda: self.history_manager.redo())
        self.canvas.addAction(self.act_redo)

        # 3. View actions
        self.act_grid = QAction(IconFactory.get_icon("grid", 20), tr("action.grid"), self)
        self.act_grid.setCheckable(True)
        self.act_grid.setChecked(True)
        self.act_grid.setToolTip(tr("tooltip.grid"))
        self.act_grid.triggered.connect(lambda: self.canvas.toggle_grid(self.act_grid.isChecked()))
        self.addAction(self.act_grid)

        # Menu-only mirror of Grid: checked menu items are painted on the regular
        # menu surface, so they need the menu-safe icon variant while the toolbar
        # button keeps the accent-background active colors.
        self.act_grid_menu = QAction(IconFactory.get_menu_icon("grid", 16), tr("action.grid"), self)
        self.act_grid_menu.setCheckable(True)
        self.act_grid_menu.setChecked(self.act_grid.isChecked())
        self.act_grid_menu.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        self.act_grid_menu.setToolTip(tr("tooltip.grid"))
        self.act_grid_menu.triggered.connect(self.act_grid.trigger)
        self.act_grid.toggled.connect(self.act_grid_menu.setChecked)
        self.act_grid.changed.connect(self._sync_grid_menu_shortcut)

        self.act_animation_preview = QAction(
            IconFactory.get_menu_icon("play", 16),
            tr("editor.animation_preview"),
            self,
        )
        self.act_animation_preview.setCheckable(True)
        self.act_animation_preview.setChecked(True)
        self.act_animation_preview.triggered.connect(
            lambda: self.canvas.toggle_animation_preview(
                self.act_animation_preview.isChecked()
            )
        )
        self.addAction(self.act_animation_preview)

        self.act_fit = QAction(IconFactory.get_icon("fit", 20), tr("action.fit"), self)
        self.act_fit.setToolTip(tr("tooltip.fit"))
        self.act_fit.triggered.connect(self.canvas.fit_to_view)
        self.addAction(self.act_fit)

        self.act_command_search = QAction(
            IconFactory.get_icon("search", 20), tr("action.command_search"), self
        )
        self.act_command_search.triggered.connect(self.open_command_search)
        self.addAction(self.act_command_search)

        # Keep tileset_preview_dock.toggleViewAction() iconless so all 9 panels in
        # View -> Dockable Panels render identical visibility checkmarks.
        # Use a dedicated synced toolbar action for the optional toolbar button.
        _preview_toggle = self.tileset_dock.toggleViewAction()
        _preview_toggle.setIcon(QIcon())
        self.act_palette = QAction(IconFactory.get_icon("palette", 20), tr("dock.tileset_preview"), self)
        self.act_palette.setCheckable(True)
        self.act_palette.setChecked(_preview_toggle.isChecked())
        self.act_palette.setToolTip(tr("tooltip.palette"))
        self.act_palette.triggered.connect(lambda checked: self.tileset_dock.setVisible(checked))
        _preview_toggle.toggled.connect(self.act_palette.setChecked)
        self.addAction(self.act_palette)

        # 4. Brush & Stamp
        self.act_save_stamp = QAction(IconFactory.get_icon("save_stamp", 20), tr("action.save_stamp"), self)
        self.act_save_stamp.setToolTip(tr("tooltip.save_stamp"))
        self.act_save_stamp.triggered.connect(self.save_selection_as_stamp)
        self.addAction(self.act_save_stamp)

        # Menu bar references
        self.act_path_gen = QAction(IconFactory.get_icon("path", 20), tr("action.path_generator"), self)
        self.act_path_gen.setToolTip(tr("tooltip.path"))
        self.act_path_gen.triggered.connect(self.open_path_generator_dialog)

        self.act_randomizer = QAction(IconFactory.get_icon("randomizer", 20), tr("action.randomizer"), self)
        self.act_randomizer.setToolTip(tr("tooltip.randomizer"))
        self.act_randomizer.triggered.connect(self.brush_options.open_randomizer_dialog)

        self.act_terrain_generator = QAction(
            IconFactory.get_icon("terrain", 20), tr("action.terrain_generator"), self
        )
        self.act_terrain_generator.setToolTip(tr("action.terrain_generator"))
        self.act_terrain_generator.triggered.connect(
            self.open_terrain_generator_dialog
        )

        self.act_pixel_editor = QAction(
            IconFactory.get_icon("pixel-editor", 20), tr("action.pixel_editor"), self
        )
        self.act_pixel_editor.setToolTip(tr("tooltip.pixel_editor"))
        self.act_pixel_editor.triggered.connect(self.open_pixel_editor_smart)
        self.addAction(self.act_pixel_editor)

        # 5. System actions
        self.act_settings = QAction(IconFactory.get_icon("map-edit", 20), tr("action.settings"), self)
        self.act_settings.setToolTip(tr("tooltip.settings"))
        self.act_settings.triggered.connect(self.open_map_settings)
        self.addAction(self.act_settings)

        self.act_shortcuts = QAction(IconFactory.get_icon("shortcuts", 20), tr("action.shortcuts"), self)
        self.act_shortcuts.setToolTip(tr("tooltip.shortcuts"))
        self.act_shortcuts.triggered.connect(self.open_shortcuts_dialog)
        self.addAction(self.act_shortcuts)

        self.act_reset_ui = QAction(IconFactory.get_icon("reset_ui", 20), tr("action.reset_ui"), self)
        self.act_reset_ui.setToolTip(tr("tooltip.reset_layout"))
        self.act_reset_ui.triggered.connect(self._reset_dock_layout)
        self.addAction(self.act_reset_ui)

        # Modular Toolbar Manager: single unified dynamic top toolbar
        self.toolbar_manager = ToolbarManager(
            toolbar=self.toolbar,
            config_manager=self.config_manager,
            parent=self,
        )

        # Register Project items
        self.toolbar_manager.register_item("new", tr("action.new"), "project", action=self.act_new, icon_name="new")
        self.toolbar_manager.register_item("open", tr("action.open"), "project", action=self.act_open, icon_name="open")
        self.toolbar_manager.register_item("save", tr("action.save"), "project", action=self.act_save, icon_name="save")
        # Register Import & Export items (hidden by default on toolbar; accessible in File menu & customizer)
        self.toolbar_manager.register_item("export", tr("action.export_png"), "import_export", action=self.act_export, icon_name="export")

        # Register History items
        self.toolbar_manager.register_item("undo", tr("action.undo"), "history", action=self.act_undo, icon_name="undo")
        self.toolbar_manager.register_item("redo", tr("action.redo"), "history", action=self.act_redo, icon_name="redo")

        # Register View items
        self.toolbar_manager.register_item("grid", tr("action.grid"), "view", action=self.act_grid, icon_name="grid")
        self.toolbar_manager.register_item("fit", tr("action.fit"), "view", action=self.act_fit, icon_name="fit")
        self.toolbar_manager.register_item("palette", tr("dock.tileset_preview"), "view", action=self.act_palette, icon_name="palette")

        # Register Stamps & Generators items
        self.toolbar_manager.register_item("save_stamp", tr("action.save_stamp"), "stamps", action=self.act_save_stamp, icon_name="save_stamp")
        self.toolbar_manager.register_item("terrain_gen", tr("action.terrain_generator"), "paths", action=self.act_terrain_generator, icon_name="terrain")
        self.toolbar_manager.register_item("pixel_editor", tr("action.pixel_editor"), "brush", action=self.act_pixel_editor, icon_name="pixel-editor")

        # Register Brush Options Bar modular items (brush size, paths, randomizer, transforms)
        for item_id, item_data in self.brush_options.get_toolbar_items().items():
            self.toolbar_manager.register_item(
                item_id=item_id,
                label=item_data["label"],
                category_id=item_data["category"],
                widget=item_data["widget"],
                icon_name=item_data.get("icon", "grid"),
                tooltip=item_data.get("tooltip", ""),
            )

        # Register Map, Workspace & Application items
        self.toolbar_manager.register_item("settings", tr("action.settings"), "map", action=self.act_settings, icon_name="map-edit")
        self.toolbar_manager.register_item("shortcuts", tr("action.shortcuts"), "system", action=self.act_shortcuts, icon_name="shortcuts")
        self.toolbar_manager.register_item("reset_ui", tr("action.reset_ui"), "workspace", action=self.act_reset_ui, icon_name="reset_ui")

        self.toolbar_manager.layout_changed.connect(
            lambda: QTimer.singleShot(0, self.toolbar._sync_container)
        )
        self.toolbar_manager.edit_mode_changed.connect(
            lambda _active: QTimer.singleShot(0, self.toolbar._sync_container)
        )

        # Banner for interactive Drag & Drop customization mode
        self.toolbar_edit_banner = ToolbarEditModeBanner(self.toolbar_manager, parent=self)
        if hasattr(self, "central_layout"):
            self.central_layout.insertWidget(2, self.toolbar_edit_banner)
        self.toolbar_manager.set_edit_banner(self.toolbar_edit_banner)

    def _register_secondary_toolbar_items(self) -> None:
        """Registers shared menu actions into their logical customizable toolbar categories."""
        self.toolbar_manager.register_item("save_as", tr("action.save_as"), "project", action=self.act_save_as, icon_name="save-as")
        self.toolbar_manager.register_item("open_last", tr("action.open_last_session"), "project", action=self.act_open_last, icon_name="history")
        self.toolbar_manager.register_item("cut", tr("selection.cut"), "selection", action=self.act_cut, icon_name="cut")
        self.toolbar_manager.register_item("copy", tr("selection.copy"), "selection", action=self.act_copy, icon_name="copy")
        self.toolbar_manager.register_item("paste", tr("selection.paste"), "selection", action=self.act_paste, icon_name="paste")
        self.toolbar_manager.register_item("delete_sel", tr("selection.delete"), "selection", action=self.act_del, icon_name="trash")
        self.toolbar_manager.register_item("select_all", tr("selection.all"), "selection", action=self.act_select_all, icon_name="select")
        self.toolbar_manager.register_item("zoom_in", tr("action.zoom_in"), "view", action=self.act_zoom_in, icon_name="zoom-in")
        self.toolbar_manager.register_item("zoom_out", tr("action.zoom_out"), "view", action=self.act_zoom_out, icon_name="zoom-out")
        self.toolbar_manager.register_item("zoom_reset", tr("action.zoom_reset"), "view", action=self.act_zoom_reset, icon_name="zoom_reset")
        self.toolbar_manager.register_item("import_map", tr("action.import_map"), "import_export", action=self.act_import_map, icon_name="import")
        self.toolbar_manager.register_item("export_tmx", tr("action.export_tmx"), "import_export", action=self.act_export_tmx, icon_name="export-tmx")
        self.toolbar_manager.register_item("export_animated_gif", tr("action.export_animated_gif"), "import_export", action=self.act_export_animated_gif, icon_name="export-gif")
        self.toolbar_manager.register_item("export_animated_apng", tr("action.export_animated_apng"), "import_export", action=self.act_export_animated_apng, icon_name="export-apng")
        self.toolbar_manager.register_item("export_bundle", tr("action.export_bundle"), "import_export", action=self.act_export_bundle, icon_name="file-zip")
        self.toolbar_manager.register_item("customize_toolbar", tr("action.customize_toolbar"), "workspace", action=self.act_customize_toolbar, icon_name="toolbar-customize")
        self.toolbar_manager.register_item("preferences", tr("action.preferences"), "system", action=self.act_prefs, icon_name="settings")
        self.toolbar_manager.register_item("command_search", tr("action.command_search"), "system", action=self.act_command_search, icon_name="search")

    def _init_menubar(self) -> None:
        mb = self.menuBar()

        # 1. File
        menu_file = mb.addMenu(tr("menu.file"))
        menu_file.addAction(self.act_new)
        menu_file.addAction(self.act_open)
        self.act_import_map = QAction(
            IconFactory.get_icon("import", 16), tr("action.import_map"), self
        )
        self.act_import_map.triggered.connect(lambda: self.import_map_dialog())
        menu_file.addAction(self.act_import_map)
        self.act_open_last = QAction(IconFactory.get_icon("history", 16), tr("action.open_last_session"), self)
        self.act_open_last.triggered.connect(self.open_last_session)
        menu_file.addAction(self.act_open_last)
        menu_file.addAction(self.act_save)
        self.act_save_as = QAction(IconFactory.get_icon("save-as", 16), tr("action.save_as"), self)
        self.act_save_as.triggered.connect(self._save_project_as)
        menu_file.addAction(self.act_save_as)
        menu_file.addSeparator()
        menu_file.addAction(self.act_export)
        self.act_export_animated_gif = QAction(
            IconFactory.get_icon("export-gif", 16), tr("action.export_animated_gif"), self
        )
        self.act_export_animated_gif.setToolTip(tr("tooltip.export_animated_gif"))
        self.act_export_animated_gif.triggered.connect(
            lambda: self.export_animated_dialog("gif")
        )
        menu_file.addAction(self.act_export_animated_gif)
        self.act_export_animated_apng = QAction(
            IconFactory.get_icon("export-apng", 16), tr("action.export_animated_apng"), self
        )
        self.act_export_animated_apng.setToolTip(tr("tooltip.export_animated_apng"))
        self.act_export_animated_apng.triggered.connect(
            lambda: self.export_animated_dialog("apng")
        )
        menu_file.addAction(self.act_export_animated_apng)
        self.act_export_tmx = QAction(
            IconFactory.get_icon("export-tmx", 16), tr("action.export_tmx"), self
        )
        self.act_export_tmx.triggered.connect(self.export_tmx_dialog)
        menu_file.addAction(self.act_export_tmx)
        self.act_export_bundle = QAction(
            IconFactory.get_icon("file-zip", 16), tr("action.export_bundle"), self
        )
        self.act_export_bundle.triggered.connect(self.export_bundle_dialog)
        menu_file.addAction(self.act_export_bundle)
        menu_file.addSeparator()
        self.act_exit = QAction(IconFactory.get_icon("exit", 16), tr("action.exit"), self)
        self.act_exit.triggered.connect(self.close)
        menu_file.addAction(self.act_exit)

        # 2. Edit
        menu_edit = mb.addMenu(tr("menu.edit"))
        menu_edit.addAction(self.act_undo)
        menu_edit.addAction(self.act_redo)
        menu_edit.addSeparator()
        self.act_copy = QAction(IconFactory.get_icon("copy", 16), tr("selection.copy"), self.canvas)
        self.act_copy.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.act_copy.triggered.connect(self._copy_selection)
        self.canvas.addAction(self.act_copy)
        menu_edit.addAction(self.act_copy)
        self.act_cut = QAction(IconFactory.get_icon("cut", 16), tr("selection.cut"), self.canvas)
        self.act_cut.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.act_cut.triggered.connect(self._cut_selection)
        self.canvas.addAction(self.act_cut)
        menu_edit.addAction(self.act_cut)
        self.act_paste = QAction(IconFactory.get_icon("paste", 16), tr("selection.paste"), self.canvas)
        self.act_paste.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.act_paste.triggered.connect(self._paste_stamp)
        self.canvas.addAction(self.act_paste)
        menu_edit.addAction(self.act_paste)
        self.act_del = QAction(IconFactory.get_icon("trash", 16), tr("selection.delete"), self.canvas)
        self.act_del.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.act_del.triggered.connect(self._delete_selection)
        self.canvas.addAction(self.act_del)
        menu_edit.addAction(self.act_del)
        self.act_select_all = QAction(tr("selection.all"), self.canvas)
        self.act_select_all.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.act_select_all.triggered.connect(self._select_all_cells)
        self.canvas.addAction(self.act_select_all)
        menu_edit.addAction(self.act_select_all)
        menu_edit.addSeparator()
        self.act_prefs = QAction(IconFactory.get_icon("settings", 16), tr("action.preferences"), self)
        self.act_prefs.triggered.connect(self.open_preferences_dialog)
        menu_edit.addAction(self.act_prefs)

        # 3. View Menu
        menu_view = mb.addMenu(tr("menu.view"))

        # Submenu: Interface Layout
        self.menu_layout = menu_view.addMenu(IconFactory.get_icon("layout", 16), tr("menu.layout"))

        self.act_layout_default = QAction(IconFactory.get_icon("reset_ui", 16), tr("action.layout_default"), self)
        self.act_layout_default.setShortcut("Ctrl+Shift+D")
        self.act_layout_default.triggered.connect(self._reset_dock_layout)
        self.menu_layout.addAction(self.act_layout_default)

        self.menu_layout.addSeparator()

        self.act_layout_save = QAction(IconFactory.get_icon("save", 16), tr("action.layout_save"), self)
        self.act_layout_save.triggered.connect(self.save_custom_layout_action)
        self.menu_layout.addAction(self.act_layout_save)

        self.menu_load_layout = self.menu_layout.addMenu(IconFactory.get_icon("open", 16), tr("action.layout_load"))
        self.menu_rename_layout = self.menu_layout.addMenu(IconFactory.get_icon("pencil", 16), tr("action.layout_rename"))
        self.menu_delete_layout = self.menu_layout.addMenu(IconFactory.get_icon("trash", 16), tr("action.layout_delete"))

        self.menu_layout.addSeparator()

        # Built-in Presets
        self.act_preset_map_edit = QAction(IconFactory.get_icon("map-edit", 16), tr("action.preset_map_edit"), self)
        self.act_preset_map_edit.triggered.connect(lambda: self.apply_layout_preset("map_editing"))
        self.menu_layout.addAction(self.act_preset_map_edit)

        self.act_preset_tileset = QAction(IconFactory.get_icon("palette", 16), tr("action.preset_tileset"), self)
        self.act_preset_tileset.triggered.connect(lambda: self.apply_layout_preset("tileset_studio"))
        self.menu_layout.addAction(self.act_preset_tileset)

        self.act_preset_minimal = QAction(IconFactory.get_icon("map", 16), tr("action.preset_minimal"), self)
        self.act_preset_minimal.triggered.connect(lambda: self.apply_layout_preset("minimalist"))
        self.menu_layout.addAction(self.act_preset_minimal)

        self.act_preset_expanded = QAction(IconFactory.get_icon("layout", 16), tr("action.preset_expanded"), self)
        self.act_preset_expanded.triggered.connect(lambda: self.apply_layout_preset("expanded"))
        self.menu_layout.addAction(self.act_preset_expanded)

        self._rebuild_layout_menu()

        # Submenu: Dockable Panels (all 9 docks use native iconless checkmarks)
        self.menu_docks = menu_view.addMenu(IconFactory.get_icon("panels", 16), tr("menu.docks"))
        for _dock in (
            self.tileset_preview_dock,
            self.tileset_library_dock,
            self.stamps_dock,
            self.paths_dock,
            self.layer_dock,
            self.properties_dock,
            self.history_dock,
            self.minimap_dock,
            self.tool_dock,
        ):
            _tva = _dock.toggleViewAction()
            _tva.setIcon(QIcon())
            self.menu_docks.addAction(_tva)
        self.menu_docks.addSeparator()

        self.act_bring_panels_back = QAction(
            IconFactory.get_icon("bring_panels_back", 16), tr("action.bring_panels_back"), self
        )
        self.act_bring_panels_back.setToolTip(tr("tooltip.bring_panels_back"))
        self.act_bring_panels_back.triggered.connect(self._bring_all_panels_back)
        self.menu_docks.addAction(self.act_bring_panels_back)

        self.act_dock_all_panels = QAction(
            IconFactory.get_icon("dock_all", 16), tr("action.dock_all_panels"), self
        )
        self.act_dock_all_panels.setToolTip(tr("tooltip.dock_all_panels"))
        self.act_dock_all_panels.triggered.connect(self._dock_all_panels)
        self.menu_docks.addAction(self.act_dock_all_panels)

        # Also expose panel recovery actions directly in View -> Layout
        self.menu_layout.addSeparator()
        self.menu_layout.addAction(self.act_bring_panels_back)
        self.menu_layout.addAction(self.act_dock_all_panels)

        menu_view.addSeparator()
        menu_view.addAction(self.act_command_search)
        self.act_save_profile = QAction(tr("action.save_profile"), self)
        self.act_save_profile.triggered.connect(self.save_interface_profile)
        menu_view.addAction(self.act_save_profile)
        self.act_load_profile = QAction(tr("action.load_profile"), self)
        self.act_load_profile.triggered.connect(self.load_interface_profile)
        menu_view.addAction(self.act_load_profile)
        self.act_onboarding = QAction(tr("action.onboarding"), self)
        self.act_onboarding.triggered.connect(self.show_onboarding)
        menu_view.addAction(self.act_onboarding)
        self.act_diagnostics = QAction(tr("action.export_diagnostics"), self)
        self.act_diagnostics.triggered.connect(self.export_diagnostics)
        menu_view.addAction(self.act_diagnostics)
        self.act_show_diagnostics = QAction(tr("action.show_diagnostics"), self)
        self.act_show_diagnostics.setCheckable(True)
        self.act_show_diagnostics.setChecked(
            QSettings("TileSetMapMaker", "TileSetMapMaker").value("status/show_diagnostics", False, type=bool)
        )
        self.act_show_diagnostics.toggled.connect(self._toggle_status_diagnostics)
        menu_view.addAction(self.act_show_diagnostics)
        self.act_map_tab_bar = self._make_widget_toggle_action(tr("action.map_tab_bar"), self.map_tab_bar)
        menu_view.addAction(self.act_map_tab_bar)
        self.act_minimap = self._make_widget_toggle_action(tr("dock.minimap"), self.minimap_dock)
        self.act_minimap.setChecked(not self.minimap_dock.isHidden())
        self.minimap_dock.visibilityChanged.connect(self.act_minimap.setChecked)
        menu_view.addAction(self.act_minimap)
        menu_view.addAction(self.toolbar.toggleViewAction())
        self.act_toolbar_edit = QAction(IconFactory.get_menu_icon("move", 16), tr("action.toolbar_edit"), self)
        self.act_toolbar_edit.setShortcut("Ctrl+Alt+T")
        self.act_toolbar_edit.setCheckable(True)
        self.act_toolbar_edit.triggered.connect(self.toolbar_manager.toggle_edit_mode)
        menu_view.addAction(self.act_toolbar_edit)
        self.toolbar_manager.edit_mode_changed.connect(self.act_toolbar_edit.setChecked)

        self.act_customize_toolbar = QAction(IconFactory.get_icon("toolbar-customize", 16), tr("action.customize_toolbar"), self)
        self.act_customize_toolbar.setToolTip(tr("tooltip.customize_toolbar"))
        self.act_customize_toolbar.triggered.connect(lambda: self.toolbar_manager.open_customizer_dialog())
        menu_view.addAction(self.act_customize_toolbar)

        self.act_toolbar_visibility = QAction(IconFactory.get_icon("eye", 16), tr("action.toolbar_visibility"), self)
        self.act_toolbar_visibility.setToolTip(tr("tooltip.toolbar_visibility"))
        self.act_toolbar_visibility.triggered.connect(lambda: self.toolbar_manager.open_visibility_dialog(self))
        menu_view.addAction(self.act_toolbar_visibility)

        self.act_toolbar_show_all = QAction(IconFactory.get_icon("check", 16), tr("action.toolbar_show_all"), self)
        self.act_toolbar_show_all.setToolTip(tr("tooltip.toolbar_show_all"))
        self.act_toolbar_show_all.triggered.connect(lambda: self.toolbar_manager.show_all_items())
        menu_view.addAction(self.act_toolbar_show_all)
        menu_view.addAction(self.act_grid_menu)
        menu_view.addAction(self.act_animation_preview)
        self.act_hud = QAction(IconFactory.get_menu_icon("hud", 16), tr("action.hud"), self)
        self.act_hud.setCheckable(True)
        self.act_hud.setChecked(self.canvas.show_hud)
        self.act_hud.triggered.connect(lambda ch: setattr(self.canvas, "show_hud", ch) or self.canvas.update())
        menu_view.addAction(self.act_hud)
        self.act_perf_hud = QAction(IconFactory.get_menu_icon("perf-hud", 16), tr("action.perf_hud"), self)
        self.act_perf_hud.setCheckable(True)
        self.act_perf_hud.setChecked(False)
        self.act_perf_hud.triggered.connect(lambda ch: setattr(self.canvas, "show_perf_hud", ch) or self.canvas.update())
        menu_view.addAction(self.act_perf_hud)
        menu_view.addAction(self.act_fit)
        self.act_zoom_in = QAction(IconFactory.get_icon("zoom-in", 16), tr("action.zoom_in"), self)
        self.act_zoom_in.triggered.connect(lambda: self.canvas.set_zoom(self.canvas.zoom * 1.25))
        menu_view.addAction(self.act_zoom_in)

        self.act_zoom_out = QAction(IconFactory.get_icon("zoom-out", 16), tr("action.zoom_out"), self)
        self.act_zoom_out.triggered.connect(lambda: self.canvas.set_zoom(self.canvas.zoom / 1.25))
        menu_view.addAction(self.act_zoom_out)

        self.act_zoom_reset = QAction(IconFactory.get_icon("zoom_reset", 16), tr("action.zoom_reset"), self)
        self.act_zoom_reset.triggered.connect(lambda: self.canvas.set_zoom(1.0))
        menu_view.addAction(self.act_zoom_reset)

        menu_view.addSeparator()
        # Workspaces submenu inside View (keeps View as the single workspace/panel hub)
        self.menu_workspace = menu_view.addMenu(IconFactory.get_icon("workspace", 16), tr("menu.workspace"))
        self.act_ws_standard = QAction(IconFactory.get_icon("layout", 16), tr("workspace.standard"), self)
        self.act_ws_standard.triggered.connect(lambda: self.apply_layout_preset("standard"))
        self.menu_workspace.addAction(self.act_ws_standard)

        self.act_ws_painting = QAction(IconFactory.get_icon("brush", 16), tr("workspace.painting"), self)
        self.act_ws_painting.triggered.connect(lambda: self.apply_layout_preset("painting"))
        self.menu_workspace.addAction(self.act_ws_painting)

        self.act_ws_assets = QAction(IconFactory.get_icon("palette", 16), tr("workspace.asset_management"), self)
        self.act_ws_assets.triggered.connect(lambda: self.apply_layout_preset("asset_management"))
        self.menu_workspace.addAction(self.act_ws_assets)

        self.menu_workspace.addSeparator()
        self.act_ws_save = QAction(IconFactory.get_icon("save", 16), tr("workspace.save_current"), self)
        self.act_ws_save.triggered.connect(self.save_custom_layout_action)
        self.menu_workspace.addAction(self.act_ws_save)

        self.act_ws_reset = QAction(IconFactory.get_icon("reset_ui", 16), tr("workspace.reset_default"), self)
        self.act_ws_reset.triggered.connect(self._reset_dock_layout)
        self.menu_workspace.addAction(self.act_ws_reset)

        menu_view.addSeparator()
        menu_view.addAction(self.act_reset_ui)
        self.act_full = QAction(IconFactory.get_icon("fullscreen", 16), tr("action.fullscreen"), self)
        self.act_full.triggered.connect(self._toggle_fullscreen_workspace)
        menu_view.addAction(self.act_full)

        # 4. Map menu
        menu_map = mb.addMenu(tr("menu.map"))
        self.act_new_map = QAction(IconFactory.get_icon("plus", 16), tr("action.new_map"), self)
        self.act_new_map.triggered.connect(self._on_new_map_requested)
        menu_map.addAction(self.act_new_map)
        menu_map.addAction(self.act_settings)

        # 5. Layer menu
        menu_layer = mb.addMenu(tr("menu.layer"))
        self.act_layer_add = QAction(IconFactory.get_icon("plus", 16), tr("action.layer_add"), self)
        self.act_layer_add.triggered.connect(self.layer_panel._add_layer)
        menu_layer.addAction(self.act_layer_add)
        self.act_layer_add_group = QAction(IconFactory.get_icon("folder", 16), tr("action.layer_add_group"), self)
        self.act_layer_add_group.triggered.connect(self.layer_panel._add_group)
        menu_layer.addAction(self.act_layer_add_group)
        self.act_layer_add_collision = QAction(
            IconFactory.get_icon("collision", 16), tr("action.layer_add_collision"), self
        )
        self.act_layer_add_collision.triggered.connect(self.layer_panel._add_collision_layer)
        menu_layer.addAction(self.act_layer_add_collision)
        self.act_layer_dup = QAction(IconFactory.get_icon("copy", 16), tr("action.layer_duplicate"), self)
        self.act_layer_dup.triggered.connect(self.layer_panel._duplicate_layer)
        menu_layer.addAction(self.act_layer_dup)
        self.act_layer_dup_group = QAction(IconFactory.get_icon("copy", 16), tr("action.layer_duplicate_group"), self)
        self.act_layer_dup_group.triggered.connect(lambda: self.layer_panel.duplicate_selected_group())
        menu_layer.addAction(self.act_layer_dup_group)
        self.act_layer_copy_group = QAction(IconFactory.get_icon("copy", 16), tr("action.layer_copy_group"), self)
        self.act_layer_copy_group.triggered.connect(lambda: self.layer_panel.copy_selected_group())
        menu_layer.addAction(self.act_layer_copy_group)
        self.act_layer_paste_group = QAction(IconFactory.get_icon("paste", 16), tr("action.layer_paste_group"), self)
        self.act_layer_paste_group.triggered.connect(lambda: self.layer_panel.paste_group())
        menu_layer.addAction(self.act_layer_paste_group)
        self.act_layer_create_stamp = QAction(
            IconFactory.get_icon("save_stamp", 16), tr("action.layer_create_stamp"), self
        )
        self.act_layer_create_stamp.triggered.connect(
            lambda: self.layer_panel.create_stamp_from_selected_group()
        )
        menu_layer.addAction(self.act_layer_create_stamp)
        self.act_layer_del = QAction(IconFactory.get_icon("trash", 16), tr("action.layer_delete"), self)
        self.act_layer_del.triggered.connect(self.layer_panel._delete_layer)
        menu_layer.addAction(self.act_layer_del)

        # 6. Tileset menu
        menu_tileset = mb.addMenu(tr("menu.tileset"))
        self.act_tileset_import = QAction(IconFactory.get_icon("import", 16), tr("action.tileset_import"), self)
        self.act_tileset_import.triggered.connect(lambda: self.tileset_palette._import_files_action())
        menu_tileset.addAction(self.act_tileset_import)
        self.act_tileset_import_folder = QAction(IconFactory.get_icon("folder", 16), tr("action.tileset_import_folder"), self)
        self.act_tileset_import_folder.triggered.connect(lambda: self.tileset_palette._import_folder_action())
        menu_tileset.addAction(self.act_tileset_import_folder)
        self.act_tileset_new_folder = QAction(IconFactory.get_icon("folder-plus", 16), tr("action.tileset_new_folder"), self)
        self.act_tileset_new_folder.triggered.connect(lambda: self.tileset_palette._create_folder_action())
        menu_tileset.addAction(self.act_tileset_new_folder)
        menu_tileset.addSeparator()
        self.act_tileset_export_zip = QAction(IconFactory.get_icon("file-zip", 16), tr("action.tileset_export_zip"), self)
        self.act_tileset_export_zip.triggered.connect(lambda: self.tileset_palette._export_tileset_zip_action(selected_only=False))
        menu_tileset.addAction(self.act_tileset_export_zip)

        # 7. Tools
        menu_tools = mb.addMenu(tr("menu.tools"))
        self._tool_menu_actions = []
        for tool_name in ["brush", "eraser", "fill", "line", "rect", "select", "wand", "object", "collision", "eyedropper", "stamp"]:
            tool_obj = self.tool_panel.get_tool(tool_name)
            if tool_obj:
                act = QAction(
                    IconFactory.get_icon(tool_name, 16),
                    f"{tr(f'tool.{tool_name}')} ({tool_obj.shortcut})",
                    self,
                )
                act.triggered.connect(lambda ch, n=tool_name: self.tool_panel.select_tool_by_key(n))
                menu_tools.addAction(act)
                self._tool_menu_actions.append((act, tool_name, tool_obj.shortcut))
        menu_tools.addSeparator()
        menu_tools.addAction(self.act_path_gen)
        menu_tools.addAction(self.act_randomizer)
        menu_tools.addAction(self.act_terrain_generator)
        menu_tools.addAction(self.act_pixel_editor)
        menu_tools.addAction(self.act_save_stamp)

        # 8. Help
        menu_help = mb.addMenu(tr("menu.help"))
        menu_help.addAction(self.act_shortcuts)
        menu_help.addAction(self.act_onboarding)
        menu_help.addAction(self.act_diagnostics)
        menu_help.addSeparator()
        self.act_check_updates = QAction(
            IconFactory.get_icon("update", 16), tr("action.check_updates"), self
        )
        self.act_check_updates.triggered.connect(lambda: self.open_update_dialog(check_now=True))
        menu_help.addAction(self.act_check_updates)
        self.act_about = QAction(IconFactory.get_icon("about", 16), tr("action.about"), self)
        self.act_about.triggered.connect(self._show_about_dialog)
        menu_help.addAction(self.act_about)

    def _make_widget_toggle_action(self, text: str, widget: QWidget) -> QAction:
        act = QAction(text, self)
        act.setCheckable(True)
        act.setChecked(widget.isVisible())
        act.triggered.connect(lambda checked: widget.setVisible(checked))
        return act

    def _toggle_fullscreen_workspace(self) -> None:
        docks = [
            self.tool_dock,
            self.tileset_preview_dock,
            self.tileset_library_dock,
            self.layer_dock,
            self.properties_dock,
            self.history_dock,
            self.minimap_dock,
        ]
        any_visible = any(d.isVisible() for d in docks)
        for d in docks:
            d.setVisible(not any_visible)
        self.canvas.fit_to_view()

    def _save_project_as(self) -> None:
        old_path = self.project.file_path
        self.project.file_path = None
        self.save_project()
        if not self.project.file_path:
            self.project.file_path = old_path

    def _show_about_dialog(self) -> None:
        from .dialogs.about_dialog import AboutDialog
        dlg = AboutDialog(self)
        dlg.exec()

    def _sync_grid_menu_shortcut(self) -> None:
        if hasattr(self, "act_grid_menu") and hasattr(self, "act_grid"):
            self.act_grid_menu.setShortcut(self.act_grid.shortcut())

    def _init_shortcuts(self) -> None:
        tool_keys = {
            Qt.Key.Key_B: "brush",
            Qt.Key.Key_E: "eraser",
            Qt.Key.Key_G: "fill",
            Qt.Key.Key_L: "line",
            Qt.Key.Key_U: "rect",
            Qt.Key.Key_S: "select",
            Qt.Key.Key_W: "wand",
            Qt.Key.Key_V: "object",
            Qt.Key.Key_C: "collision",
            Qt.Key.Key_I: "eyedropper",
            Qt.Key.Key_T: "stamp",
        }
        self.tool_shortcut_actions = {}
        for _key, name in tool_keys.items():
            act = QAction(self.canvas)
            act.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            act.triggered.connect(lambda checked, n=name: self.tool_panel.select_tool_by_key(n))
            self.canvas.addAction(act)
            self.tool_shortcut_actions[name] = act

        self._apply_shortcuts()

    def _apply_shortcuts(self) -> None:
        actions = {
            "new_project": getattr(self, "act_new", None),
            "open_project": getattr(self, "act_open", None),
            "save_project": getattr(self, "act_save", None),
            "save_as": getattr(self, "act_save_as", None),
            "export": getattr(self, "act_export", None),
            "exit": getattr(self, "act_exit", None),
            "undo": getattr(self, "act_undo", None),
            "redo": getattr(self, "act_redo", None),
            "copy": getattr(self, "act_copy", None),
            "cut": getattr(self, "act_cut", None),
            "paste": getattr(self, "act_paste", None),
            "delete": getattr(self, "act_del", None),
            "select_all": getattr(self, "act_select_all", None),
            "command_search": getattr(self, "act_command_search", None),
            "fullscreen": getattr(self, "act_full", None),
            "grid": getattr(self, "act_grid", None),
            "fit": getattr(self, "act_fit", None),
            "zoom_in": getattr(self, "act_zoom_in", None),
            "zoom_out": getattr(self, "act_zoom_out", None),
            "zoom_reset": getattr(self, "act_zoom_reset", None),
            "preferences": getattr(self, "act_prefs", None),
        }
        tool_shortcut_map = {
            "brush": "brush",
            "eraser": "eraser",
            "fill": "fill",
            "line": "line",
            "rect": "rectangle",
            "select": "selection",
            "wand": "wand",
            "object": "free_object",
            "collision": "collision",
            "eyedropper": "eyedropper",
            "stamp": "stamp",
        }
        tool_actions = getattr(self, "tool_shortcut_actions", {})
        for tool_name, shortcut_key in tool_shortcut_map.items():
            action = tool_actions.get(tool_name)
            if action is not None:
                actions[shortcut_key] = action
        self.shortcut_manager.register_many(
            {key: action for key, action in actions.items() if action is not None}
        )
        self._sync_grid_menu_shortcut()

    def _connect_events(self) -> None:
        self.tool_panel.tool_changed.connect(self._on_tool_changed)
        if hasattr(self, "tool_dock") and hasattr(self.tool_panel, "on_dock_location_changed"):
            self.tool_dock.dockLocationChanged.connect(self._update_tool_dock_width)
            self.tool_dock.topLevelChanged.connect(self._update_tool_dock_width)
            self.tool_panel.orientation_changed.connect(self._on_tool_panel_orientation_changed)
            self.tool_panel.compact_size_changed.connect(
                lambda: QTimer.singleShot(0, self._snap_tool_dock_compact_size)
            )
        self.canvas.quick_tool_requested.connect(self.tool_panel.select_tool_by_key)
        self.layer_panel.layer_changed.connect(self._on_layers_modified)
        self.canvas.cursor_moved.connect(self._on_cursor_moved)
        self.canvas.zoom_changed.connect(self._on_zoom_changed)
        self.canvas.files_dropped.connect(self._on_files_dropped)
        self.canvas.object_selected.connect(
            self.properties_panel.set_selected_item
        )
        self.canvas.operation_error.connect(lambda message: self.statusBar().showMessage(message, 5000))
        self.canvas.export_selected_tiles_requested.connect(self.open_export_selected_tiles_dialog)
        self.canvas.edit_pixels_requested.connect(self.open_pixel_editor_for_map)
        if hasattr(self, "tileset_palette"):
            self.tileset_palette.edit_source_tiles_requested.connect(self.open_pixel_editor_for_source)
            self.tileset_palette.canvas.edit_source_tiles_requested.connect(self.open_pixel_editor_for_source)
        self.properties_panel.object_changed.connect(self.canvas.update)
        self.properties_panel.object_changed.connect(self.minimap_widget.invalidate)

        self.asset_manager.asset_selected.connect(self._on_asset_selected)
        self.history_manager.history_changed.connect(self._on_history_changed)

        self.map_tab_bar.map_selected.connect(self._on_map_switched)
        self.map_tab_bar.new_map_requested.connect(self._on_new_map_requested)
        self.map_tab_bar.map_closed.connect(self._on_map_closed)
        self.map_tab_bar.map_renamed.connect(lambda mid, name: self._on_map_renamed(mid))
        self.map_tab_bar.map_duplicated.connect(self._on_map_duplicated)
        self.map_tab_bar.close_handler = self._close_map_with_undo

    def _on_tool_changed(self, tool: BaseTool) -> None:
        self.canvas.set_tool(tool)
        tool_key = "brush"
        for k, t in self.tool_panel.tools.items():
            if t == tool:
                tool_key = k
                break
        if hasattr(self, "brush_options"):
            self.brush_options.set_active_tool(tool_key)
        self._refresh_context_tool_bar(tool_key)

    def _on_tool_panel_orientation_changed(self, orientation: Qt.Orientation) -> None:
        def adjust() -> None:
            area = self.dockWidgetArea(self.tool_dock)
            desired_width = (self.tool_panel._single_row_width() + 1) // 2 + 32
            if (
                orientation == Qt.Orientation.Horizontal
                and self.tool_panel.current_orientation == orientation
                and area in (Qt.DockWidgetArea.LeftDockWidgetArea, Qt.DockWidgetArea.RightDockWidgetArea)
                and self.width() >= desired_width * 4
                and self.tool_dock.width() < desired_width
            ):
                self.resizeDocks([self.tool_dock], [desired_width], Qt.Orientation.Horizontal)
            self._snap_tool_dock_compact_size()

        QTimer.singleShot(0, adjust)

    def _update_tool_dock_width(self, *args) -> None:
        area = self.dockWidgetArea(self.tool_dock)
        self.tool_dock.setMinimumWidth(self.tool_panel.minimumSizeHint().width())
        self.tool_dock.setMaximumWidth(16777215)
        self.tool_dock.setMaximumHeight(16777215)
        if self.tool_dock.isFloating():
            if hasattr(self, "_tool_dock_title_bar"):
                self._tool_dock_title_bar.set_compact_vertical(False)
            self.tool_panel.on_dock_location_changed(
                Qt.DockWidgetArea.NoDockWidgetArea
            )
            QTimer.singleShot(0, self.tool_dock.adjustSize)
        else:
            self.tool_panel.on_dock_location_changed(area)
            self._snap_tool_dock_compact_size()
            QTimer.singleShot(0, self._snap_tool_dock_compact_size)
        QTimer.singleShot(0, self.tool_panel.updateGeometry)

    def _snap_tool_dock_compact_size(self) -> None:
        """Keep ToolDock compact along its cross-axis so it never wastes vertical or horizontal space."""
        if not hasattr(self, "tool_dock") or not self.tool_dock.isVisible():
            return
        if self.tool_dock.isFloating():
            if hasattr(self, "_tool_dock_title_bar"):
                self._tool_dock_title_bar.set_compact_vertical(False)
            self.tool_dock.setMinimumWidth(self.tool_panel.minimumSizeHint().width())
            self.tool_dock.setMaximumWidth(16777215)
            return
        area = self.dockWidgetArea(self.tool_dock)
        hint = self.tool_panel.sizeHint()
        title_h = (
            self._tool_dock_title_bar.height()
            if hasattr(self, "_tool_dock_title_bar")
            else (max(24, self.tool_dock.height() - self.tool_panel.height()) if self.tool_panel.height() > 0 else 26)
        )
        if area in (Qt.DockWidgetArea.TopDockWidgetArea, Qt.DockWidgetArea.BottomDockWidgetArea):
            if hasattr(self, "_tool_dock_title_bar"):
                self._tool_dock_title_bar.set_compact_vertical(False)
                title_h = self._tool_dock_title_bar.height()
            self.tool_dock.setMinimumWidth(self.tool_panel.minimumSizeHint().width())
            self.tool_dock.setMaximumWidth(16777215)
            target_h = hint.height() + title_h
            if abs(self.tool_dock.height() - target_h) > 4:
                self.resizeDocks([self.tool_dock], [target_h], Qt.Orientation.Vertical)
        elif area in (Qt.DockWidgetArea.LeftDockWidgetArea, Qt.DockWidgetArea.RightDockWidgetArea):
            if self.tool_panel.current_orientation == Qt.Orientation.Vertical:
                # Check if ToolDock is stacked vertically with another wider dock in the same column
                tool_rect = self.tool_dock.geometry()
                shares_column_with_other = False
                for dock in self.findChildren(QDockWidget):
                    if dock is self.tool_dock or not dock.isVisible() or dock.isFloating():
                        continue
                    if self.dockWidgetArea(dock) == area:
                        other_rect = dock.geometry()
                        if abs(other_rect.left() - tool_rect.left()) <= 8 and other_rect.top() != tool_rect.top():
                            shares_column_with_other = True
                            break
                if not shares_column_with_other:
                    if hasattr(self, "_tool_dock_title_bar"):
                        self._tool_dock_title_bar.set_compact_vertical(True)
                    compact_w = hint.width()
                    self.tool_dock.setMinimumWidth(compact_w)
                    self.tool_dock.setMaximumWidth(compact_w)
                    if self.tool_dock.width() != compact_w:
                        self.resizeDocks([self.tool_dock], [compact_w], Qt.Orientation.Horizontal)
                else:
                    if hasattr(self, "_tool_dock_title_bar"):
                        self._tool_dock_title_bar.set_compact_vertical(False)
                    self.tool_dock.setMinimumWidth(self.tool_panel.minimumSizeHint().width())
                    self.tool_dock.setMaximumWidth(16777215)
            else:
                # Stacked horizontally above/below a sidebar panel: full title + snap height to compact rows
                if hasattr(self, "_tool_dock_title_bar"):
                    self._tool_dock_title_bar.set_compact_vertical(False)
                    title_h = self._tool_dock_title_bar.height()
                self.tool_dock.setMinimumWidth(self.tool_panel.minimumSizeHint().width())
                self.tool_dock.setMaximumWidth(16777215)
                target_h = hint.height() + title_h
                if abs(self.tool_dock.height() - target_h) > 4:
                    self.resizeDocks([self.tool_dock], [target_h], Qt.Orientation.Vertical)

    def get_map_history(self, map_id: str) -> HistoryManager:
        if map_id not in self.map_histories:
            limit = int(self.config_manager.get_app_setting("undo_history_limit", 100))
            self.map_histories[map_id] = HistoryManager(max_history=limit)
        return self.map_histories[map_id]

    # ------------------------------------------------------------------
    # Per-map unsaved-changes tracking and undoable map removal
    # ------------------------------------------------------------------

    def _map_history_state(self, map_id: str) -> Tuple[int, Optional[object]]:
        """Returns (undo depth, top command) for a map; stable identity for save markers."""
        hist = self.map_histories.get(map_id)
        if hist is None:
            return (0, None)
        return (len(hist.undo_stack), hist.undo_stack[-1] if hist.undo_stack else None)

    def _is_map_dirty(self, map_id: str) -> bool:
        """True when the map has unsaved edits (modified model or history past its save marker)."""
        m = self.project.maps.get(map_id)
        if m is None:
            return False
        if bool(getattr(m, "is_modified", False)):
            return True
        if map_id not in self.map_histories:
            return False
        marker = self._map_save_markers.get(map_id, (0, None))
        return self._map_history_state(map_id) != marker

    def _dirty_map_ids(self) -> set:
        return {mid for mid in self.project.maps if self._is_map_dirty(mid)}

    def _refresh_map_dirty_indicators(self) -> None:
        tab_bar = getattr(self, "map_tab_bar", None)
        if tab_bar is None:
            return
        try:
            tab_bar.set_dirty_maps(self._dirty_map_ids())
        except RuntimeError:
            pass

    def _reset_map_dirty_state(self) -> None:
        """Marks every open map as saved (after save/load/new project) and refreshes indicators."""
        for m in self.project.maps.values():
            m.is_modified = False
        self._map_save_markers = {
            mid: self._map_history_state(mid) for mid in self.project.maps
        }
        self._refresh_map_dirty_indicators()

    def _mark_project_saved(self) -> None:
        self._reset_map_dirty_state()

    def _sync_map_tabs_with_project(self) -> None:
        """Keeps tabs, per-map histories and dirty markers consistent after undo/redo of map changes."""
        tab_bar = getattr(self, "map_tab_bar", None)
        if tab_bar is not None:
            tab_ids = [
                tab_bar.tab_bar.tabData(i) for i in range(tab_bar.tab_bar.count())
            ]
            if tab_ids != list(self.project.maps.keys()):
                tab_bar.set_project(self.project)
        for mid in list(self.map_histories.keys()):
            if mid not in self.project.maps and mid != self.project.active_map_id:
                self.map_histories.pop(mid, None)
        for mid in list(self._map_save_markers.keys()):
            if mid not in self.project.maps:
                self._map_save_markers.pop(mid, None)
        self._refresh_map_dirty_indicators()

    def _close_map_with_undo(self, map_id: str) -> bool:
        """Removes a map through RemoveMapCommand so Ctrl+Z restores it with all layers/tiles."""
        if len(self.project.maps) <= 1 or map_id not in self.project.maps:
            return False
        was_dirty = self._is_map_dirty(map_id)
        remaining = [mid for mid in self.project.maps if mid != map_id]
        target_active = (
            self.project.active_map_id
            if self.project.active_map_id in remaining
            else remaining[0]
        )
        name = self.project.maps[map_id].name
        command = RemoveMapCommand(
            self.project,
            map_id,
            description=tr("map.delete_command", name=name),
            was_dirty=was_dirty,
        )
        command.execute()
        if map_id in self.project.maps:
            return False
        self._last_closed_map_name = name
        self._map_save_markers.pop(map_id, None)
        # The removal command lives in the history of the map that stays active, so
        # Undo/Redo (and redo of the close) remain available from the tab bar/canvas.
        self.get_map_history(target_active).push(command)
        self._refresh_map_dirty_indicators()
        return True

    def _build_default_project(self, name: Optional[str] = None) -> Project:
        """Creates a new Project initialized from all persisted map/project defaults."""
        def_tw, def_th = self.config_manager.get_default_map_tile_size()
        def_w = int(self.config_manager.get_app_setting("default_map_width", 30))
        def_h = int(self.config_manager.get_app_setting("default_map_height", 20))
        def_bg = str(self.config_manager.get_app_setting("default_map_bg_color", "#22242a"))
        def_trans = bool(self.config_manager.get_app_setting("default_map_bg_transparent", False))
        def_layers = int(self.config_manager.get_app_setting("default_layer_count", 1))
        proj = Project(
            name=name or tr("dialog.project.new_name"),
            map_width=def_w,
            map_height=def_h,
            tile_size=def_tw,
            tile_width=def_tw,
            tile_height=def_th,
            background_color=def_bg,
            is_bg_transparent=def_trans,
        )
        active_m = proj.get_active_map()
        is_en = self.localization.get_language() == "en"
        if is_en and active_m:
            if active_m.name == "Główna Mapa":
                active_m.name = "Main Map"
            if active_m.layers and active_m.layers[0].name == "Warstwa 1":
                active_m.layers[0].name = "Layer 1"
        if active_m and def_layers > 1:
            base_prefix = "Layer" if is_en else "Warstwa"
            for idx in range(2, def_layers + 1):
                active_m.add_layer(f"{base_prefix} {idx}")
            active_m.active_layer_id = active_m.layers[0].id
            active_m.is_modified = False
        proj.is_modified = False
        return proj

    def apply_app_preferences(
        self,
        initial: bool = False,
        changed_keys: Optional[set[str]] = None,
    ) -> None:
        """Applies ConfigManager user preferences live, updating only changed subsystems when diff keys are supplied."""
        if not initial and changed_keys is not None and not changed_keys:
            return
        cfg = self.config_manager

        def _needs(*keys: str) -> bool:
            return initial or changed_keys is None or bool(changed_keys.intersection(keys))

        canvas_dirty = False

        # Canvas & Grid
        if _needs("show_grid", "show_hud", "checkerboard", "grid_opacity", "default_canvas_zoom"):
            show_grid = bool(cfg.get_app_setting("show_grid", True))
            show_hud = bool(cfg.get_app_setting("show_hud", False))
            show_checkerboard = bool(cfg.get_app_setting("checkerboard", True))
            grid_op = int(cfg.get_app_setting("grid_opacity", 35))
            self.canvas.show_grid = show_grid
            self.canvas.show_hud = show_hud
            self.canvas.show_checkerboard = show_checkerboard
            self.canvas.grid_color = QColor(255, 255, 255, int(grid_op * 255 / 100))
            if hasattr(self, "act_grid") and self.act_grid is not None:
                self.act_grid.setChecked(show_grid)
            if hasattr(self, "act_hud") and self.act_hud is not None:
                self.act_hud.setChecked(show_hud)
            if initial:
                def_zoom_pct = int(cfg.get_app_setting("default_canvas_zoom", 100))
                self.canvas.set_zoom(max(0.25, min(4.0, def_zoom_pct / 100.0)))
            canvas_dirty = True

        # Autosave
        if _needs("autosave_interval"):
            autosave_min = int(cfg.get_app_setting("autosave_interval", 3))
            self.autosave_manager.set_interval(autosave_min)

        # Tools & Editing
        if _needs(
            "brush_size",
            "eraser_size",
            "show_brush_preview",
            "show_eraser_preview",
            "brush_preview_opacity",
            "right_click_action",
            "mouse_wheel_mode",
            "zoom_speed",
            "rotation_step",
            "snap_default",
        ):
            brush_sz = int(cfg.get_app_setting("brush_size", 1))
            eraser_sz = int(cfg.get_app_setting("eraser_size", 1))
            self.canvas.tool_context.brush_settings.brush_size = brush_sz
            if hasattr(self.canvas.tool_context.brush_settings, "eraser_size"):
                self.canvas.tool_context.brush_settings.eraser_size = eraser_sz
            if hasattr(self, "spin_brush_size") and self.spin_brush_size is not None:
                self.spin_brush_size.blockSignals(True)
                self.spin_brush_size.setValue(brush_sz)
                self.spin_brush_size.blockSignals(False)

            self.canvas.show_brush_preview = bool(cfg.get_app_setting("show_brush_preview", True))
            self.canvas.show_eraser_preview = bool(cfg.get_app_setting("show_eraser_preview", True))
            self.canvas.brush_preview_opacity = max(0.15, min(1.0, int(cfg.get_app_setting("brush_preview_opacity", 60)) / 100.0))
            self.canvas.right_click_action = str(cfg.get_app_setting("right_click_action", "erase"))
            self.canvas.mouse_wheel_mode = str(cfg.get_app_setting("mouse_wheel_mode", "zoom"))
            self.canvas.zoom_speed = int(cfg.get_app_setting("zoom_speed", 15))
            self.canvas.tool_context.rotation_step = int(cfg.get_app_setting("rotation_step", 90))
            self.canvas.tool_context.snap_to_grid = bool(cfg.get_app_setting("snap_default", False))
            canvas_dirty = True

        # Undo/Redo history cap across all open map histories
        if _needs("undo_history_limit"):
            undo_limit = int(cfg.get_app_setting("undo_history_limit", 100))
            for hist in self.map_histories.values():
                hist.set_max_history(undo_limit)

        # Tileset Preview
        if _needs("tileset_preview_show_grid", "tileset_preview_default_zoom"):
            if hasattr(self, "tileset_palette") and self.tileset_palette is not None:
                ts_grid = bool(cfg.get_app_setting("tileset_preview_show_grid", True))
                if hasattr(self.tileset_palette, "canvas") and hasattr(self.tileset_palette.canvas, "show_grid"):
                    self.tileset_palette.canvas.show_grid = ts_grid
                    if initial:
                        ts_zoom = int(cfg.get_app_setting("tileset_preview_default_zoom", 100))
                        if hasattr(self.tileset_palette.canvas, "zoom"):
                            self.tileset_palette.canvas.zoom = max(0.5, min(4.0, ts_zoom / 100.0))
                    self.tileset_palette.canvas.update()

        # Performance & Diagnostics
        if _needs("tile_cache_limit_mb"):
            cache_mb = int(cfg.get_app_setting("tile_cache_limit_mb", 128))
            self.render_engine.set_tile_cache_limit_mb(cache_mb)
        if _needs("show_diagnostics_status"):
            show_diag = bool(cfg.get_app_setting("show_diagnostics_status", False))
            if hasattr(self, "lbl_status_perf") and self.lbl_status_perf is not None:
                self.lbl_status_perf.setVisible(show_diag)
            if hasattr(self, "act_show_diagnostics") and self.act_show_diagnostics is not None:
                self.act_show_diagnostics.setChecked(show_diag)

        if canvas_dirty:
            self.canvas.update()

    def _set_active_history_manager(self, history_mgr: HistoryManager) -> None:
        if hasattr(self, "history_manager") and self.history_manager:
            try:
                self.history_manager.history_changed.disconnect(self._on_history_changed)
            except Exception:
                pass
        self.history_manager = history_mgr
        self.history_manager.history_changed.connect(self._on_history_changed)
        if hasattr(self, "canvas") and self.canvas:
            self.canvas.tool_context.history_manager = history_mgr
            self.canvas.history_manager = history_mgr
        if hasattr(self, "layer_panel") and self.layer_panel:
            self.layer_panel.history_manager = history_mgr
        if hasattr(self, "properties_panel") and self.properties_panel:
            self.properties_panel.set_history_manager(history_mgr)
        if hasattr(self, "history_panel") and self.history_panel:
            self.history_panel.set_history_manager(history_mgr)
        if hasattr(self, "objects_panel") and self.objects_panel:
            self.objects_panel.set_history_manager(history_mgr)
        self._on_history_changed(
            history_mgr.can_undo(),
            history_mgr.can_redo(),
            history_mgr.undo_description(),
            history_mgr.redo_description(),
        )

    def _update_title(self) -> None:
        self._refresh_map_dirty_indicators()
        mod = "*" if self.project.is_modified else ""
        name = self.project.name
        map_name = self.project.get_active_map().name
        self.setWindowTitle(f"{mod}{name} – [{map_name}] – TileSet Map Maker")

    def _on_map_switched(self, map_id: str) -> None:
        self.project.set_active_map(map_id)
        hist = self.get_map_history(map_id)
        self._set_active_history_manager(hist)
        self.canvas.set_active_layer(self.project.get_active_layer())
        self.layer_panel.set_project(self.project)
        self.properties_panel.set_project(self.project)
        if hasattr(self, "objects_panel") and self.objects_panel:
            self.objects_panel.set_project(self.project)
        if hasattr(self, "minimap_widget") and self.minimap_widget:
            self.minimap_widget.set_project(self.project)
        self._refresh_map_dirty_indicators()
        self.map_tab_bar.refresh_tabs()
        self._update_title()
        self._update_status_bar()

    def _apply_language(self, language: str) -> None:
        """Retextualizes UI only; it deliberately does not rebuild docks or editor state."""
        self.setWindowTitle(tr("app.title"))
        retranslate_application(language)

        action_keys = [
            ("act_new", "action.new"), ("act_open", "action.open"),
            ("act_import_map", "action.import_map"), ("act_open_last", "action.open_last_session"),
            ("act_save", "action.save"), ("act_save_as", "action.save_as"),
            ("act_export", "action.export_png"), ("act_export_tmx", "action.export_tmx"),
            ("act_export_animated_gif", "action.export_animated_gif"),
            ("act_export_animated_apng", "action.export_animated_apng"),
            ("act_export_bundle", "action.export_bundle"), ("act_exit", "action.exit"),
            ("act_undo", "action.undo"), ("act_redo", "action.redo"),
            ("act_copy", "selection.copy"), ("act_cut", "selection.cut"),
            ("act_paste", "selection.paste"), ("act_del", "selection.delete"),
            ("act_select_all", "selection.all"), ("act_prefs", "action.preferences"),
            ("act_grid", "action.grid"), ("act_grid_menu", "action.grid"), ("act_fit", "action.fit"),
            ("act_command_search", "action.command_search"),
            ("act_palette", "dock.tileset_preview"), ("act_save_stamp", "action.save_stamp"),
            ("act_path_gen", "action.path_generator"),
            ("act_randomizer", "action.randomizer"),
            ("act_terrain_generator", "action.terrain_generator"),
            ("act_pixel_editor", "action.pixel_editor"),
            ("act_settings", "action.settings"),
            ("act_shortcuts", "action.shortcuts"), ("act_reset_ui", "action.reset_ui"),
            ("act_layout_default", "action.layout_default"),
            ("act_layout_save", "action.layout_save"),
            ("act_preset_map_edit", "action.preset_map_edit"),
            ("act_preset_tileset", "action.preset_tileset"),
            ("act_preset_minimal", "action.preset_minimal"),
            ("act_preset_expanded", "action.preset_expanded"),
            ("act_save_profile", "action.save_profile"),
            ("act_load_profile", "action.load_profile"),
            ("act_onboarding", "action.onboarding"),
            ("act_diagnostics", "action.export_diagnostics"),
            ("act_show_diagnostics", "action.show_diagnostics"),
            ("act_ws_standard", "workspace.standard"),
            ("act_ws_painting", "workspace.painting"),
            ("act_ws_assets", "workspace.asset_management"),
            ("act_ws_save", "workspace.save_current"),
            ("act_ws_reset", "workspace.reset_default"),
            ("act_map_tab_bar", "action.map_tab_bar"),
            ("act_minimap", "dock.minimap"),
            ("act_toolbar_edit", "action.toolbar_edit"),
            ("act_customize_toolbar", "action.customize_toolbar"),
            ("act_toolbar_visibility", "action.toolbar_visibility"),
            ("act_toolbar_show_all", "action.toolbar_show_all"),
            ("act_hud", "action.hud"),
            ("act_perf_hud", "action.perf_hud"),
            ("act_full", "action.fullscreen"),
            ("act_zoom_in", "action.zoom_in"),
            ("act_zoom_out", "action.zoom_out"),
            ("act_zoom_reset", "action.zoom_reset"),
            ("act_new_map", "action.new_map"),
            ("act_layer_add", "action.layer_add"),
            ("act_layer_add_group", "action.layer_add_group"),
            ("act_layer_add_collision", "action.layer_add_collision"),
            ("act_layer_dup", "action.layer_duplicate"),
            ("act_layer_dup_group", "action.layer_duplicate_group"),
            ("act_layer_copy_group", "action.layer_copy_group"),
            ("act_layer_paste_group", "action.layer_paste_group"),
            ("act_layer_create_stamp", "action.layer_create_stamp"),
            ("act_layer_del", "action.layer_delete"),
            ("act_tileset_import", "action.tileset_import"),
            ("act_tileset_import_folder", "action.tileset_import_folder"),
            ("act_tileset_new_folder", "action.tileset_new_folder"),
            ("act_tileset_export_zip", "action.tileset_export_zip"),
            ("act_bring_panels_back", "action.bring_panels_back"),
            ("act_dock_all_panels", "action.dock_all_panels"),
            ("act_about", "action.about"),
        ]
        for attr, key in action_keys:
            action = getattr(self, attr, None)
            if action is not None:
                action.setText(tr(key))

        tooltip_keys = [
            ("act_new", "tooltip.new_project"), ("act_open", "tooltip.open_project"),
            ("act_save", "tooltip.save_project"), ("act_export", "tooltip.export_png"),
            ("act_export_animated_gif", "tooltip.export_animated_gif"),
            ("act_export_animated_apng", "tooltip.export_animated_apng"),
            ("act_undo", "tooltip.undo"), ("act_redo", "tooltip.redo"),
            ("act_grid", "tooltip.grid"), ("act_grid_menu", "tooltip.grid"), ("act_fit", "tooltip.fit"),
            ("act_palette", "tooltip.palette"), ("act_save_stamp", "tooltip.save_stamp"),
            ("act_path_gen", "tooltip.path"), ("act_randomizer", "tooltip.randomizer"),
            ("act_pixel_editor", "tooltip.pixel_editor"),
            ("act_settings", "tooltip.settings"), ("act_shortcuts", "tooltip.shortcuts"),
            ("act_reset_ui", "tooltip.reset_layout"),
            ("act_customize_toolbar", "tooltip.customize_toolbar"),
            ("act_toolbar_visibility", "tooltip.toolbar_visibility"),
            ("act_toolbar_show_all", "tooltip.toolbar_show_all"),
            ("act_bring_panels_back", "tooltip.bring_panels_back"),
            ("act_dock_all_panels", "tooltip.dock_all_panels"),
        ]
        for attr, key in tooltip_keys:
            action = getattr(self, attr, None)
            if action is not None:
                action.setToolTip(tr(key))

        for act, tool_name, shortcut in getattr(self, "_tool_menu_actions", []):
            act.setText(f"{tr(f'tool.{tool_name}')} ({shortcut})")

        if hasattr(self, "toolbar"):
            self.toolbar.setWindowTitle(tr("toolbar.main_name"))

        dock_keys = [
            ("tool_dock", "dock.tools"),
            ("tileset_preview_dock", "dock.tileset_preview"),
            ("tileset_library_dock", "dock.tileset_library"),
            ("stamps_dock", "dock.stamps"),
            ("paths_dock", "dock.paths"),
            ("layer_dock", "dock.layers"),
            ("properties_dock", "dock.properties"),
            ("history_dock", "dock.history"),
            ("minimap_dock", "dock.minimap"),
        ]
        for attr, key in dock_keys:
            dock = getattr(self, attr, None)
            if dock is not None:
                dock.setWindowTitle(tr(key))
        if hasattr(self, "_tool_dock_title_bar"):
            self._tool_dock_title_bar.set_title(tr("dock.tools"))

        menubar = self.menuBar()
        if menubar is not None:
            actions = menubar.actions()
            menu_keys = (
                "menu.file", "menu.edit", "menu.view", "menu.map",
                "menu.layer", "menu.tileset", "menu.tools", "menu.help",
            )
            for action, key in zip(actions, menu_keys):
                action.setText(tr(key))
            if hasattr(self, "menu_workspace"):
                self.menu_workspace.menuAction().setText(tr("menu.workspace"))
            if hasattr(self, "menu_layout"):
                self.menu_layout.menuAction().setText(tr("menu.layout"))
                self.menu_load_layout.menuAction().setText(tr("action.layout_load"))
                self.menu_rename_layout.menuAction().setText(tr("action.layout_rename"))
                self.menu_delete_layout.menuAction().setText(tr("action.layout_delete"))
                self._rebuild_layout_menu()
            if hasattr(self, "menu_docks"):
                self.menu_docks.menuAction().setText(tr("menu.docks"))

        if hasattr(self, "_btn_zoom_in"):
            self._btn_zoom_in.setToolTip(tr("action.zoom_in"))
            self._btn_zoom_out.setToolTip(tr("action.zoom_out"))
            self._btn_zoom_reset.setToolTip(tr("action.zoom_reset"))
        if hasattr(self, "context_tool_bar") and hasattr(self, "brush_options"):
            self._refresh_context_tool_bar(self.brush_options.active_tool_name)

        if hasattr(self, "act_check_updates"):
            self.act_check_updates.setText(tr("action.check_updates"))
        if hasattr(self, "btn_update_badge") and self.btn_update_badge.isVisible():
            rel = self.update_manager.latest_release
            if rel is not None:
                key = "updater.badge_ready" if self.update_manager.staged_file_path else "updater.badge_available"
                self.btn_update_badge.setText(tr(key, version=rel.version))
        if hasattr(self, "_collapsed_dock_buttons"):
            self._sync_quick_collapse_bar()
        self._update_status_bar()
        self._update_performance_status()
        self._update_title()
        self.canvas.update()

    def _on_new_map_requested(self) -> None:
        def_tw, def_th = self.config_manager.get_default_map_tile_size()
        def_w = int(self.config_manager.get_app_setting("default_map_width", 30))
        def_h = int(self.config_manager.get_app_setting("default_map_height", 20))
        def_layers = int(self.config_manager.get_app_setting("default_layer_count", 1))
        dialog = NewMapDialog(
            default_name=tr("map.default_name", index=len(self.project.maps) + 1),
            default_width=def_w,
            default_height=def_h,
            default_tile_width=def_tw,
            default_tile_height=def_th,
            parent=self,
        )
        try:
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
        except Exception as exc:
            self.diagnostics.logger.exception("Failed to show the New Map dialog")
            QMessageBox.critical(self, tr("map.new_title"), f"{tr('error.new_map')}\n{exc}")
            return
        if accepted:
            try:
                name, width, height, tw, th = dialog.get_values()
                if name:
                    new_m = self.project.add_map(
                        name=name,
                        width=width,
                        height=height,
                        tile_size=tw,
                        tile_width=tw,
                        tile_height=th,
                    )
                    if new_m is None:
                        raise RuntimeError("Project.add_map returned no map")
                    if def_layers > 1:
                        base_prefix = "Layer" if self.localization.get_language() == "en" else "Warstwa"
                        for idx in range(2, def_layers + 1):
                            new_m.add_layer(f"{base_prefix} {idx}")
                        new_m.active_layer_id = new_m.layers[0].id
                    self._on_map_switched(new_m.id)
            except Exception as exc:
                self.diagnostics.logger.exception("Failed to create a new map")
                QMessageBox.critical(self, tr("map.new_title"), f"{tr('error.new_map')}\n{exc}")

    def _on_map_closed(self, map_id: str) -> None:
        self.map_histories.pop(map_id, None)
        self._map_save_markers.pop(map_id, None)
        name = self._last_closed_map_name
        self._last_closed_map_name = None
        if name:
            self.statusBar().showMessage(tr("map.closed_undo_hint", name=name), 6000)
        self._on_map_switched(self.project.active_map_id)

    def _on_map_renamed(self, map_id: Optional[str] = None) -> None:
        if map_id:
            m = self.project.maps.get(map_id)
            if m is not None:
                m.is_modified = True
        self._update_title()

    def _on_map_duplicated(self, map_id: str) -> None:
        self._on_map_switched(map_id)

    def _update_status_bar(self) -> None:
        tw = self.project.tile_width
        th = self.project.tile_height
        ts_str = f"{tw}px" if tw == th else f"{tw}×{th}px"
        self.lbl_status_size.setText(
            f"{tr('status.size')}: {self.project.map_width}x{self.project.map_height} ({ts_str})"
        )
        layer = self.project.get_active_layer()
        self.lbl_status_layer.setText(f"{tr('status.layer')}: {layer.name if layer else tr('status.none')}")

    def _on_cursor_moved(self, col: int, row: int) -> None:
        self.lbl_status_pos.setText(f"{tr('status.cursor')}: ({col}, {row})")

    def _on_zoom_changed(self, zoom: float) -> None:
        pct = f"{int(zoom * 100)}%"
        self.lbl_status_zoom.setText(f"{tr('status.zoom')}: {pct}")
        if hasattr(self, "_btn_zoom_reset"):
            self._btn_zoom_reset.setText(pct)

    def _on_asset_selected(self, item) -> None:
        if item:
            name = getattr(item, "name", None) or getattr(item, "asset_name", None) or "SubTile"
            self.lbl_status_asset.setText(f"{tr('status.asset')}: {name}")
            if isinstance(item, Asset) and item.asset_type == AssetType.TILESET:
                if self.tileset_palette.active_asset_id != item.id:
                    self.tileset_palette.set_active_asset(item)
            elif isinstance(item, SelectedSubTile):
                parent_asset = self.asset_manager.get_asset(item.asset_id)
                if (
                    parent_asset
                    and parent_asset.asset_type == AssetType.TILESET
                    and parent_asset.get_tile_rect(item.col, item.row)
                    == item.get_tile_slice(0, 0)
                ):
                    if self.tileset_palette.active_asset_id != parent_asset.id:
                        self.tileset_palette.set_active_asset(parent_asset, item)
                    else:
                        self.tileset_palette.set_selected_sub_tile(item)
        else:
            self.lbl_status_asset.setText(f"{tr('status.asset')}: {tr('status.none')}")
        self.properties_panel.set_selected_item(item)
        if self.canvas.active_tool is self.tool_panel.get_tool("eyedropper"):
            self.brush_options.sync_transform_buttons()
            self._on_brush_options_changed()

    def _on_history_changed(self, can_undo: bool, can_redo: bool, undo_desc: str, redo_desc: str) -> None:
        self.act_undo.setEnabled(can_undo)
        self.act_undo.setToolTip(
            tr("tooltip.undo_action", desc=undo_desc) if undo_desc else tr("tooltip.undo")
        )
        self.act_redo.setEnabled(can_redo)
        self.act_redo.setToolTip(
            tr("tooltip.redo_action", desc=redo_desc) if redo_desc else tr("tooltip.redo")
        )
        if hasattr(self, "minimap_widget") and self.minimap_widget:
            if not self.history_manager.last_change_was_tile_edit:
                self.minimap_widget.invalidate()
            else:
                self.minimap_widget.request_incremental_refresh()
        if (
            not self.history_manager.last_change_was_tile_edit
            and hasattr(self, "layer_panel")
        ):
            self.layer_panel.refresh_layers()
        # Undo/Redo of map-level commands (e.g. RemoveMapCommand) can add/remove
        # maps; keep tabs, histories and dirty dots consistent with the project.
        self._sync_map_tabs_with_project()
        self._update_title()
        self.canvas.update()

    def _on_layers_modified(self) -> None:
        self._update_title()
        self._update_status_bar()
        self.canvas.set_active_layer(self.project.get_active_layer())
        if hasattr(self, "minimap_widget") and self.minimap_widget:
            self.minimap_widget.update()
        if isinstance(self.canvas.active_tool, CollisionTool) and hasattr(self, "context_tool_bar"):
            self._refresh_context_tool_bar("collision")
        self.canvas.update()

    def _on_files_dropped(self, paths: List[str]) -> None:
        project_prompt_done = False
        project_open_allowed = True
        for p in paths:
            if not os.path.exists(p):
                continue
            if os.path.isdir(p):
                self.tileset_palette.import_folder_from_path(p, show_message=False)
            elif os.path.isfile(p):
                ext = os.path.splitext(p)[1].lower()
                if ext == ".tmmap":
                    if not project_prompt_done:
                        project_prompt_done = True
                        if self.project.is_modified:
                            project_open_allowed = self._confirm_unsaved_changes()
                    if project_open_allowed:
                        self.open_project(p, confirm_unsaved=False)
                elif ext in [".png", ".jpg", ".jpeg", ".bmp", ".webp"]:
                    from ..models.asset import TilesetConfig
                    imp_cfg = self.config_manager.get_import_settings()
                    def_w = max(4, int(imp_cfg.get("default_tile_width", 32)))
                    def_h = max(4, int(imp_cfg.get("default_tile_height", 32)))
                    if imp_cfg.get("skip_dialog_on_single", False):
                        tile_w, tile_h = def_w, def_h
                        accepted = True
                    else:
                        dlg = TilesetImportDialog(
                            p,
                            default_tile_width=def_w,
                            default_tile_height=def_h,
                            parent=self,
                        )
                        accepted = bool(dlg.exec())
                        tile_w, tile_h = dlg.get_tile_dimensions() if accepted else (def_w, def_h)
                    if accepted:
                        ts_cfg = TilesetConfig(
                            tile_width=tile_w,
                            tile_height=tile_h,
                            margin_x=int(imp_cfg.get("default_margin_x", 0)),
                            margin_y=int(imp_cfg.get("default_margin_y", 0)),
                            spacing_x=int(imp_cfg.get("default_spacing_x", 0)),
                            spacing_y=int(imp_cfg.get("default_spacing_y", 0)),
                            start_x=int(imp_cfg.get("default_start_x", 0)),
                            start_y=int(imp_cfg.get("default_start_y", 0)),
                        )
                        asset, is_dup, err = self.asset_manager.import_single_file(
                            p,
                            target_category_path="Terrain",
                            force_asset_type=AssetType.TILESET,
                            default_tileset_config=ts_cfg,
                        )
                        if asset:
                            asset.tileset_config = ts_cfg
                            self.tileset_palette.set_active_asset(asset)
                            self.tool_panel.select_tool_by_key("brush")
                            self.statusBar().showMessage(tr("status.imported_tileset", name=asset.name), 3000)
                        elif err and not is_dup:
                            self.statusBar().showMessage(
                                format_import_error(p, err), 6000
                            )
                else:
                    _asset, _is_dup, err = self.asset_manager.import_single_file(
                        p, force_asset_type=AssetType.TILESET
                    )
                    if err:
                        self.statusBar().showMessage(
                            format_import_error(p, err), 6000
                        )
        self.tileset_palette.refresh_tilesets()

    def _copy_selection(self) -> None:
        tool = self.canvas.active_tool
        if isinstance(tool, WandTool):
            tool = self.canvas.tool_context.selection_tool
        if isinstance(tool, SelectTool) and tool.selection_rect:
            if tool.copy_selection(self.canvas.tool_context):
                self.statusBar().showMessage(tr("status.copied_selection"), 2500)
            else:
                self.statusBar().showMessage(tr("selection.invalid_edit"), 5000)
            return

    def _paste_stamp(self) -> None:
        context = self.canvas.tool_context
        if context.clipboard_tiles or not context.clipboard_region.isEmpty():
            self.tool_panel.select_tool_by_key("select")
            tool = self.canvas.active_tool
            if isinstance(tool, SelectTool):
                tool.start_paste(context)
                self.canvas.update()

    def _cut_selection(self) -> None:
        tool = self.canvas.active_tool
        if isinstance(tool, WandTool):
            tool = self.canvas.tool_context.selection_tool
        if isinstance(tool, SelectTool):
            if not tool.cut_selection(self.canvas.tool_context):
                self.statusBar().showMessage(tr("selection.invalid_edit"), 5000)
            self.canvas.update()

    def _select_all_cells(self) -> None:
        self.tool_panel.select_tool_by_key("select")
        tool = self.canvas.active_tool
        if isinstance(tool, SelectTool):
            tool.select_all(self.canvas.tool_context)
            self.canvas.update()

    def _delete_selection(self) -> None:
        tool = self.canvas.active_tool
        if isinstance(tool, WandTool):
            tool = self.canvas.tool_context.selection_tool
        if isinstance(tool, SelectTool) and tool.selection_rect:
            if not tool.delete_selection(self.canvas.tool_context):
                self.statusBar().showMessage(tr("selection.invalid_edit"), 5000)
            self.canvas.update()
        obj_tool = self.canvas.active_tool
        if isinstance(obj_tool, ObjectTool) and obj_tool.selected_ids and self.project.get_active_layer():
            for oid in list(obj_tool.selected_ids):
                self.project.get_active_layer().remove_object(oid)
            obj_tool.selected_ids.clear()
            self.canvas.tool_context.selected_object_ids.clear()
            self.canvas.update()
        col_tool = self.canvas.active_tool
        if isinstance(col_tool, CollisionTool) and col_tool.selected_ids:
            col_tool.delete_selected(self.canvas.tool_context)
            self.properties_panel.set_selected_item(None)
            self.canvas.update()

    def _get_current_stamp_paint_item(self) -> Optional[MapItem]:
        sel = self.canvas.tool_context.selected_asset
        if isinstance(sel, SelectedSubTile):
            return MapItem(
                asset_id=sel.asset_id,
                col=0,
                row=0,
                item_type=ItemType.TILE,
                source_x=sel.source_x,
                source_y=sel.source_y,
                source_w=sel.source_w,
                source_h=sel.source_h,
                dest_w=sel.source_w,
                dest_h=sel.source_h,
            )
        if isinstance(sel, Asset):
            return MapItem(asset_id=sel.id, col=0, row=0, item_type=ItemType.TILE)
        return None

    def _resolve_stamp_layer_mapping(self, stamp, context):
        active_map = context.project.get_active_map()
        non_groups = [l for l in active_map.layers if l.layer_type != "group"]
        dlg = LayerMappingDialog(stamp, non_groups, parent=self)
        if dlg.exec():
            return dlg.get_mapping()
        return None

    def _on_stamp_activated_from_library(self, stamp_id: str) -> None:
        self.stamp_manager.set_active_stamp(stamp_id)
        self.tool_panel.select_tool_by_key("stamp")
        self._refresh_context_tool_bar("stamp")
        self.canvas.update()

    def create_stamp_from_group(self, group_id: Optional[str] = None) -> None:
        """Opens Create Stamp from Group dialog for the selected layer group."""
        active_map = self.project.get_active_map()
        group = None
        if group_id:
            group = active_map.get_layer(group_id)
        if group is None and hasattr(self, "layer_panel") and self.layer_panel:
            selected = self.layer_panel._resolve_selected_layer()
            if selected is not None and selected.is_group:
                group = selected
        if group is None or not group.is_group:
            QMessageBox.warning(
                self,
                tr("stamp.from_group.title", name=""),
                tr("stamp.from_group.no_group"),
            )
            return
        dlg = CreateStampFromGroupDialog(
            map_model=active_map,
            group=group,
            stamp_manager=self.stamp_manager,
            asset_manager=self.asset_manager,
            allow_project_scope=True,
            parent=self,
        )
        if dlg.exec():
            preset = dlg.build_preset()
            if preset is None:
                QMessageBox.warning(
                    self,
                    tr("stamp.from_group.title", name=group.name),
                    tr("stamp.from_group.empty"),
                )
                return
            self.stamp_manager.add_stamp(preset, asset_manager=self.asset_manager)
            self.stamps_dock.show()
            self.stamps_dock.raise_()
            self.notification_banner.show_message(
                tr("dialog.stamp.saved", name=preset.name), "success"
            )

    def _on_stamp_randomizer_pool_requested(self, stamp_ids: list) -> None:
        stamp_tool = self.tool_panel.get_tool("stamp")
        if hasattr(stamp_tool, "set_randomizer_pool"):
            stamp_tool.randomizer_enabled = True
            stamp_tool.set_randomizer_pool(stamp_ids, self.canvas.tool_context)
            self.tool_panel.select_tool_by_key("stamp")
            self._refresh_context_tool_bar("stamp")
            self.canvas.update()

    def _rotate_stamp_tool(self) -> None:
        stamp_tool = self.tool_panel.get_tool("stamp")
        if hasattr(stamp_tool, "rotate_clockwise"):
            stamp_tool.rotate_clockwise(self.canvas.tool_context)
            self._refresh_context_tool_bar("stamp")
            self.canvas.update()

    def _flip_stamp_h(self) -> None:
        stamp_tool = self.tool_panel.get_tool("stamp")
        if hasattr(stamp_tool, "flip_h"):
            stamp_tool.flip_h(self.canvas.tool_context)
            self._refresh_context_tool_bar("stamp")
            self.canvas.update()

    def _flip_stamp_v(self) -> None:
        stamp_tool = self.tool_panel.get_tool("stamp")
        if hasattr(stamp_tool, "flip_v"):
            stamp_tool.flip_v(self.canvas.tool_context)
            self._refresh_context_tool_bar("stamp")
            self.canvas.update()

    def _toggle_stamp_randomizer(self, checked: bool) -> None:
        stamp_tool = self.tool_panel.get_tool("stamp")
        if hasattr(stamp_tool, "randomizer_enabled"):
            stamp_tool.randomizer_enabled = checked
            if checked:
                if not stamp_tool.randomizer_pool:
                    ids = self.stamps_panel.selected_stamp_ids() or list(self.stamp_manager.stamps.keys())
                    stamp_tool.set_randomizer_pool(ids, self.canvas.tool_context)
                else:
                    stamp_tool.reroll_randomizer(self.canvas.tool_context)
            self._refresh_context_tool_bar("stamp")
            self.canvas.update()

    def _reroll_stamp_randomizer(self) -> None:
        stamp_tool = self.tool_panel.get_tool("stamp")
        if hasattr(stamp_tool, "reroll_randomizer"):
            stamp_tool.reroll_randomizer(self.canvas.tool_context)
            self._refresh_context_tool_bar("stamp")
            self.canvas.update()

    def open_animated_tile_dialog(
        self, asset_id: str, col: int, row: int, w_tiles: int, h_tiles: int
    ) -> None:
        """Opens the dedicated Create Animated Tile / Object dialog directly from Tileset Preview."""
        asset = self.asset_manager.get_asset(asset_id)
        if asset is None:
            return
        from .dialogs.animated_tile_dialog import AnimatedTileDialog
        dlg = AnimatedTileDialog(
            asset_manager=self.asset_manager,
            asset=asset,
            sel_col=col,
            sel_row=row,
            sel_w_tiles=w_tiles,
            sel_h_tiles=h_tiles,
            parent=self,
        )
        if dlg.exec():
            preset = dlg.build_animated_stamp_preset(
                map_tile_size=getattr(self.project, "tile_size", None)
            )
            if preset is not None:
                self.stamp_manager.add_stamp(preset, asset_manager=self.asset_manager)
                self.stamp_manager.set_active_stamp(preset.id)
                self.tool_panel.select_tool_by_key("stamp")
                self.stamps_dock.show()
                self.stamps_dock.raise_()
                self.notification_banner.show_message(
                    tr("anim.dialog.created", name=preset.name), "success"
                )

    def create_stamp_from_tileset_preset(self, initial_preset) -> None:
        """Opens SaveStampDialog for a stamp built directly from a Tileset Preview selection."""
        dlg = SaveStampDialog(
            stamp_manager=self.stamp_manager,
            asset_manager=self.asset_manager,
            initial_preset=initial_preset,
            allow_project_scope=True,
            parent=self,
        )
        if dlg.exec():
            preset = dlg.build_preset()
            if preset is not None:
                self.stamp_manager.add_stamp(preset, asset_manager=self.asset_manager)
                self.stamps_dock.show()
                self.stamps_dock.raise_()
                self.notification_banner.show_message(
                    tr("dialog.stamp.saved", name=preset.name), "success"
                )

    def save_selection_as_stamp(self) -> None:
        tool = self.tool_panel.get_tool("select")
        if isinstance(tool, SelectTool) and tool.selection_rect:
            active_map = self.project.get_active_map()
            avail_layers = [
                (l.id, l.name, active_map.get_effective_visible(l))
                for l in active_map.get_render_order_layers()
                if l.layer_type != "group"
            ]
            initial = tool.extract_stamp_preset(
                tr("dialog.stamp.default_name"),
                self.canvas.tool_context,
                layer_mode="active",
            )
            if initial is None:
                initial = tool.extract_stamp_preset(
                    tr("dialog.stamp.default_name"),
                    self.canvas.tool_context,
                    layer_mode="visible",
                )
            if initial is None:
                QMessageBox.warning(
                    self,
                    tr("dialog.stamp.no_selection_title"),
                    tr("dialog.stamp.no_selection"),
                )
                return

            dlg = SaveStampDialog(
                stamp_manager=self.stamp_manager,
                asset_manager=self.asset_manager,
                initial_preset=initial,
                extract_callback=lambda mode, ids: tool.extract_stamp_preset(
                    tr("dialog.stamp.default_name"),
                    self.canvas.tool_context,
                    layer_mode=mode,
                    layer_ids=ids,
                ),
                available_layers=avail_layers,
                allow_project_scope=True,
                parent=self,
            )
            if dlg.exec():
                preset = dlg.build_preset()
                if preset is not None:
                    self.stamp_manager.add_stamp(preset, asset_manager=self.asset_manager)
                    self.stamps_dock.show()
                    self.stamps_dock.raise_()
                    self.notification_banner.show_message(
                        tr("dialog.stamp.saved", name=preset.name), "success"
                    )
        else:
            QMessageBox.warning(
                self,
                tr("dialog.stamp.no_selection_title"),
                tr("dialog.stamp.no_selection"),
            )

    def _on_paths_panel_modified(self) -> None:
        if hasattr(self, "config_manager"):
            self.config_manager.save_autotile_rules(self.autotile_engine)
        self.project.is_modified = True
        self._update_title()

    def _on_path_activated_from_panel(self, autotile: Any) -> None:
        """Activates painting with the selected path preset from PathsPanel."""
        if hasattr(self, "tileset_palette") and self.tileset_palette:
            self.tileset_palette._select_autotile(autotile)
        if hasattr(self, "tool_panel") and self.tool_panel:
            self.tool_panel.select_tool_by_key("brush")

    def _show_source_tileset_in_library(self, asset_id: str) -> None:
        """Reveals and selects the source tileset in Tileset Library and Tileset Preview."""
        asset = self.asset_manager.get_asset(asset_id)
        if asset is None or not hasattr(self, "tileset_palette"):
            return
        self.tileset_library_dock.show()
        self.tileset_library_dock.raise_()
        self.tileset_preview_dock.show()
        self.tileset_preview_dock.raise_()
        self.tileset_palette._switching_active_asset = True
        try:
            self.tileset_palette.set_active_asset(asset)
        finally:
            self.tileset_palette._switching_active_asset = False

    def open_path_generator_dialog(self, edit_autotile_id: Optional[str] = None) -> None:
        initial_asset_id = None
        initial_col = 0
        initial_row = 0
        if edit_autotile_id and hasattr(self, "autotile_engine"):
            existing = self.autotile_engine.get_rpg_autotile(edit_autotile_id)
            if existing is not None:
                initial_asset_id = existing.source_asset_id
                initial_col = existing.source_col
                initial_row = existing.source_row
        if initial_asset_id is None and hasattr(self, "tileset_palette") and self.tileset_palette:
            if hasattr(self.tileset_palette, "canvas") and self.tileset_palette.canvas.current_asset:
                initial_asset_id = self.tileset_palette.canvas.current_asset.id
                initial_col = getattr(self.tileset_palette.canvas, "sel_start_col", 0)
                initial_row = getattr(self.tileset_palette.canvas, "sel_start_row", 0)

        dlg = PathGeneratorDialog(
            self.autotile_engine,
            self.asset_manager,
            self,
            initial_asset_id=initial_asset_id,
            initial_col=initial_col,
            initial_row=initial_row,
            edit_autotile_id=edit_autotile_id,
        )
        if dlg.exec():
            if hasattr(self, "paths_panel") and self.paths_panel:
                self.paths_panel.refresh()
            if hasattr(self, "tileset_palette") and self.tileset_palette:
                self.tileset_palette.refresh_autotiles()
                if getattr(dlg, "activate_paint_on_accept", True):
                    active_at = self.autotile_engine.get_active_rpg_autotile()
                    if active_at:
                        self.tileset_palette._select_autotile(active_at)
            if getattr(dlg, "activate_paint_on_accept", True) and hasattr(self, "tool_panel") and self.tool_panel:
                self.tool_panel.select_tool_by_key("brush")
            if hasattr(self, "brush_options") and hasattr(self.brush_options, "refresh_rulesets"):
                self.brush_options.refresh_rulesets()
            if hasattr(self, "config_manager"):
                self.config_manager.save_autotile_rules(self.autotile_engine)

    def open_terrain_generator_dialog(self) -> None:
        dialog = TerrainGeneratorDialog(
            self.project,
            self.autotile_engine,
            self.terrain_generator,
            self.history_manager,
            self,
            asset_manager=getattr(self, "asset_manager", None),
            stamp_manager=getattr(self, "stamp_manager", None),
        )
        dialog.generated.connect(
            lambda _result: (
                self.canvas.update(),
                self.layer_panel.refresh_layers(),
                self._update_title(),
            )
        )
        dialog.exec()
        self.config_manager.save_terrain_generator(self.terrain_generator)

    def _on_autosaved(self, path: str) -> None:
        self.statusBar().showMessage(tr("status.autosave_done", time=os.path.basename(path)), 2500)

    def new_project(self) -> None:
        if not self._confirm_unsaved_changes():
            return
        self.project = self._build_default_project(name=tr("dialog.project.new_name"))
        self.map_histories.clear()
        self._set_active_history_manager(self.get_map_history(self.project.active_map_id))
        self.autosave_manager.set_project(self.project)
        self.canvas.set_project(self.project)
        def_zoom_pct = int(self.config_manager.get_app_setting("default_canvas_zoom", 100))
        self.canvas.set_zoom(max(0.25, min(4.0, def_zoom_pct / 100.0)))
        self.stamp_manager.bind_project(self.project)
        self.layer_panel.set_project(self.project)
        self.map_tab_bar.set_project(self.project)
        self._reset_map_dirty_state()
        self.properties_panel.set_project(self.project)
        if hasattr(self, "objects_panel") and self.objects_panel:
            self.objects_panel.set_project(self.project)
        if hasattr(self, "minimap_widget") and self.minimap_widget:
            self.minimap_widget.set_project(self.project)
        self.tileset_palette.refresh_tilesets()
        self._update_title()
        self._update_status_bar()

    def open_project(self, path: Optional[str] = None, confirm_unsaved: bool = True) -> None:
        if not path:
            start_dir = (
                self.config_manager.get_last_project_path()
                or str(self.config_manager.get_app_setting("default_projects_dir", "") or "")
            )
            path, _ = QFileDialog.getOpenFileName(
                self,
                tr("dialog.project.open_title"),
                start_dir,
                tr("dialog.project.open_filter"),
            )
        if not path:
            return

        ext = os.path.splitext(path)[1].casefold()
        if ext == ".png":
            self.import_map_dialog(path)
            return
        if confirm_unsaved and not self._confirm_unsaved_changes():
            return

        if ext == ".tmx":
            proj = ProjectIO.import_tmx(path, self.asset_manager)
            if proj is None:
                QMessageBox.critical(
                    self, tr("dialog.project.error_title"),
                    ProjectIO.get_last_error() or tr("dialog.project.open_error"),
                )
                return
            warnings = ProjectIO.get_last_warnings()
            if warnings:
                QMessageBox.warning(
                    self,
                    tr("dialog.tmx.warnings_title"),
                    tr("dialog.tmx.warnings_body", warnings="\n• ".join(warnings)),
                )
        else:
            if path in self._autosave_prompt_skip:
                self._autosave_prompt_skip.discard(path)
            elif self._handle_autosave_for_path(path):
                return
            proj = ProjectIO.load_project(
                path,
                self.asset_manager,
                autotile_engine=self.autotile_engine,
                stamp_manager=self.stamp_manager,
            )
            if proj is None:
                QMessageBox.critical(
                    self,
                    tr("dialog.project.error_title"),
                    ProjectIO.get_last_error() or tr("dialog.project.open_error"),
                )
                return
        if proj:
            self._apply_opened_project(proj)
            self.config_manager.set_last_project_path(path)
            self.notification_banner.show_message(
                tr("notify.project_opened", name=proj.name), "success"
            )
            if self.asset_manager.get_missing_assets():
                self.open_missing_resources_dialog()

    def _apply_opened_project(self, proj: Project) -> None:
        """Applies a freshly loaded project to the window and refreshes every panel."""
        self.render_engine.clear_caches()
        self.project = proj
        self.map_histories.clear()
        self._set_active_history_manager(
            self.get_map_history(self.project.active_map_id)
        )
        self.autosave_manager.set_project(self.project)
        self.canvas.set_project(self.project)
        self.stamp_manager.bind_project(self.project)
        self.layer_panel.set_project(self.project)
        self.map_tab_bar.set_project(self.project)
        self._reset_map_dirty_state()
        self.properties_panel.set_project(self.project)
        if hasattr(self, "objects_panel") and self.objects_panel:
            self.objects_panel.set_project(self.project)
        if hasattr(self, "minimap_widget") and self.minimap_widget:
            self.minimap_widget.set_project(self.project)
        self._refresh_all_asset_views()
        self._update_title()
        self._update_status_bar()

    # ------------------------------------------------------------------
    # Crash recovery (autosave snapshots)
    # ------------------------------------------------------------------
    def _find_startup_autosave(
        self, last_path: Optional[str]
    ) -> Tuple[Optional[str], Optional[str]]:
        """Returns (target_project_path, autosave_path) offered at startup."""
        if last_path:
            auto_path = self.autosave_manager.check_recovery_available(last_path)
            if auto_path:
                return last_path, auto_path
        autosaves_dir = self.autosave_manager.get_autosaves_dir()
        newest: Optional[str] = None
        newest_mtime = -1.0
        if os.path.isdir(autosaves_dir):
            for name in os.listdir(autosaves_dir):
                if not name.endswith(".tmmap.autosave"):
                    continue
                candidate = os.path.join(autosaves_dir, name)
                try:
                    mtime = os.path.getmtime(candidate)
                except OSError:
                    continue
                if mtime > newest_mtime:
                    newest, newest_mtime = candidate, mtime
        if newest:
            # Unsaved project snapshot: there is no original file to overwrite.
            return None, newest
        return None, None

    def _check_startup_autosave_recovery(self) -> bool:
        """Offers crash recovery at application start; True if a project was recovered."""
        last_path = self.config_manager.get_last_project_path()
        target_path, auto_path = self._find_startup_autosave(
            last_path if last_path and os.path.isfile(last_path) else None
        )
        if not auto_path:
            return False
        choice = self._handle_autosave_recovery(target_path, auto_path)
        if choice == "recover":
            return True
        if choice == "keep" and target_path:
            # Startup restore reopens the same file; do not prompt a second time.
            self._autosave_prompt_skip.add(target_path)
        return False

    def _handle_autosave_for_path(self, path: str) -> bool:
        """Checks autosave for an explicit project path; True if it was recovered."""
        auto_path = self.autosave_manager.check_recovery_available(path)
        if not auto_path:
            return False
        return self._handle_autosave_recovery(path, auto_path) == "recover"

    def _handle_autosave_recovery(
        self, target_path: Optional[str], autosave_path: str
    ) -> str:
        """Prompts about a newer autosave and returns 'recover', 'discard' or 'keep'."""
        choice = self._ask_autosave_recovery(autosave_path, target_path)
        if choice == "recover":
            if self._recover_from_autosave(autosave_path, target_path):
                return "recover"
            return "keep"
        if choice == "discard":
            self._discard_autosave(autosave_path, target_path)
            return "discard"
        return "keep"

    def _ask_autosave_recovery(
        self, autosave_path: str, target_path: Optional[str]
    ) -> str:
        """Shows the localized crash-recovery prompt. Returns 'recover' | 'discard' | 'keep'."""
        try:
            stamp = datetime.fromtimestamp(
                os.path.getmtime(autosave_path)
            ).strftime("%Y-%m-%d %H:%M")
        except (OSError, ValueError, OverflowError):
            stamp = ""
        msg = QMessageBox(self)
        msg.setIcon(QMessageBox.Icon.Question)
        msg.setWindowTitle(tr("dialog.autosave_recovery.title"))
        msg.setText(tr("dialog.autosave_recovery.body", time=stamp))
        if target_path:
            msg.setInformativeText(
                tr("dialog.autosave_recovery.target", path=target_path)
            )
        btn_recover = msg.addButton(
            tr("dialog.autosave_recovery.btn_recover"),
            QMessageBox.ButtonRole.AcceptRole,
        )
        btn_discard = msg.addButton(
            tr("dialog.autosave_recovery.btn_discard"),
            QMessageBox.ButtonRole.DestructiveRole,
        )
        btn_keep = msg.addButton(
            tr("dialog.autosave_recovery.btn_keep"),
            QMessageBox.ButtonRole.RejectRole,
        )
        msg.setDefaultButton(btn_recover)
        msg.setEscapeButton(btn_keep)
        msg.exec()
        clicked = msg.clickedButton()
        if clicked == btn_recover:
            return "recover"
        if clicked == btn_discard:
            return "discard"
        return "keep"

    def _recover_from_autosave(
        self, autosave_path: str, target_path: Optional[str]
    ) -> bool:
        """Loads an autosave snapshot into the app, targeting the original project file."""
        proj = ProjectIO.load_project(
            autosave_path,
            self.asset_manager,
            autotile_engine=self.autotile_engine,
            stamp_manager=self.stamp_manager,
        )
        if proj is None:
            QMessageBox.critical(
                self,
                tr("dialog.project.error_title"),
                ProjectIO.get_last_error()
                or tr("dialog.autosave_recovery.error_body"),
            )
            return False
        # Keep the autosave embedded-resource provider until the next real save, but
        # remember the original project path so Save overwrites the proper .tmmap.
        proj.file_path = target_path
        proj.is_modified = True
        self._apply_opened_project(proj)
        if target_path:
            self.config_manager.set_last_project_path(target_path)
        self._autosave_prompt_skip.discard(target_path)
        self.notification_banner.show_message(
            tr("notify.autosave_recovered"), "success"
        )
        return True

    def _discard_autosave(
        self, autosave_path: str, target_path: Optional[str]
    ) -> None:
        """Removes the offered autosave snapshot without touching the project file."""
        self.autosave_manager.cleanup_autosave(target_path)
        if autosave_path and os.path.exists(autosave_path):
            try:
                os.remove(autosave_path)
            except OSError:
                pass

    def _refresh_all_asset_views(self) -> None:
        """Refreshes all UI panels, caches, minimap, and canvas after project open or asset relink."""
        self.render_engine.clear_caches()
        self.tileset_palette.refresh_tilesets()
        self.tileset_palette.refresh_autotiles()
        if hasattr(self, "paths_panel") and self.paths_panel:
            self.paths_panel.refresh()
        if hasattr(self, "stamps_panel") and self.stamps_panel and hasattr(self.stamps_panel, "refresh"):
            self.stamps_panel.refresh()
        if hasattr(self, "minimap_widget") and self.minimap_widget:
            self.minimap_widget.invalidate()
        if hasattr(self, "canvas") and self.canvas:
            self.canvas.update()

    def open_missing_resources_dialog(self) -> bool:
        """Opens the Missing Resources recovery dialog and refreshes views if any assets were relinked."""
        from .dialogs.missing_resources_dialog import MissingResourcesDialog

        dlg = MissingResourcesDialog(self.asset_manager, self)
        dlg.exec()
        if dlg.relinked_count > 0:
            self._refresh_all_asset_views()
            self.project.is_modified = True
            self._update_title()
            self.notification_banner.show_message(
                tr("notify.resources_relinked", count=dlg.relinked_count), "success"
            )
            return True
        return False

    def import_map_dialog(self, file_path: Optional[str] = None) -> None:
        """Imports a PNG image (as raster map or reference underlay) or a Tiled TMX map."""
        path = file_path
        if not path:
            path, _ = QFileDialog.getOpenFileName(
                self,
                tr("dialog.import_map.title"),
                "",
                tr("dialog.import_map.filter"),
            )
        if not path:
            return
        ext = os.path.splitext(path)[1].casefold()
        if ext in {".tmmap", ".tmx"}:
            self.open_project(path)
            return
        if ext == ".png":
            from .dialogs.import_png_map_dialog import ImportPngMapDialog
            dlg = ImportPngMapDialog(path, default_tile_size=self.project.tile_size, parent=self)
            if not dlg.exec():
                return
            opts = dlg.get_options()
            target_proj = self.project if opts["add_to_current"] else None
            proj = ProjectIO.import_png_as_map(
                path,
                self.asset_manager,
                mode=opts["mode"],
                tile_size=opts["tile_size"],
                opacity=opts["opacity"],
                target_project=target_proj,
            )
            if proj:
                self.project = proj
                if not opts["add_to_current"]:
                    self.map_histories.clear()
                self._set_active_history_manager(
                    self.get_map_history(self.project.active_map_id)
                )
                self.autosave_manager.set_project(self.project)
                self.canvas.set_project(self.project)
                self.stamp_manager.bind_project(self.project)
                self.layer_panel.set_project(self.project)
                self.map_tab_bar.set_project(self.project)
                self._reset_map_dirty_state()
                self.properties_panel.set_project(self.project)
                if hasattr(self, "minimap_widget") and self.minimap_widget:
                    self.minimap_widget.set_project(self.project)
                self.tileset_palette.refresh_tilesets()
                self._update_title()
                self._update_status_bar()
                self.canvas.fit_to_view()
                self.notification_banner.show_message(
                    tr("notify.png_map_imported", name=os.path.basename(path)), "success"
                )
            else:
                QMessageBox.critical(
                    self,
                    tr("dialog.import_png.error_title"),
                    ProjectIO.get_last_error() or tr("dialog.import_png.error_body"),
                )
        else:
            self.diagnostics.logger.error(
                ProjectIO.get_last_error() or tr("dialog.project.open_error")
            )
            self.notification_banner.show_message(
                tr("dialog.project.open_error"),
                "error",
                lambda: QMessageBox.critical(
                    self,
                    tr("dialog.project.error_title"),
                    ProjectIO.get_last_error()
                    or tr("dialog.project.open_error"),
                ),
            )
            QMessageBox.critical(
                self,
                tr("dialog.export.error_title"),
                tr("dialog.project.open_error"),
            )

    def open_last_session(self) -> None:
        path = self.config_manager.get_last_project_path()
        if not path or not os.path.exists(path):
            QMessageBox.information(
                self,
                tr("dialog.project.open_title"),
                tr("dialog.project.no_last_session"),
            )
            return
        if self._confirm_unsaved_changes():
            self.open_project(path, confirm_unsaved=False)

    def _confirm_unsaved_changes(self) -> bool:
        if not self.project.is_modified:
            return True
        answer = QMessageBox.question(
            self,
            tr("dialog.map.save"),
            tr("dialog.project.unsaved_confirm"),
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if answer == QMessageBox.StandardButton.Cancel:
            return False
        if answer == QMessageBox.StandardButton.Save:
            self.save_project()
            return not self.project.is_modified
        return True

    def save_project(self) -> None:
        missing = self.asset_manager.get_missing_assets()
        if missing:
            msg = QMessageBox(self)
            msg.setIcon(QMessageBox.Icon.Warning)
            msg.setWindowTitle(tr("dialog.missing_resources.save_warn_title"))
            msg.setText(tr("dialog.missing_resources.save_warn_body", count=len(missing)))
            btn_locate = msg.addButton(
                tr("dialog.missing_resources.btn_locate_now"),
                QMessageBox.ButtonRole.AcceptRole,
            )
            btn_save = msg.addButton(
                tr("dialog.missing_resources.btn_save_anyway"),
                QMessageBox.ButtonRole.DestructiveRole,
            )
            btn_cancel = msg.addButton(QMessageBox.StandardButton.Cancel)
            msg.setDefaultButton(btn_locate)
            msg.exec()
            clicked = msg.clickedButton()
            if clicked == btn_cancel:
                return
            if clicked == btn_locate:
                self.open_missing_resources_dialog()
                if self.asset_manager.get_missing_assets():
                    return

        if not self.project.file_path:
            default_dir = str(self.config_manager.get_app_setting("default_projects_dir", "") or "")
            default_name = f"{self.project.name.replace(' ', '_')}.tmmap"
            initial_path = os.path.join(default_dir, default_name) if default_dir and os.path.isdir(default_dir) else default_name
            path, _ = QFileDialog.getSaveFileName(
                self,
                tr("dialog.project.save_title"),
                initial_path,
                tr("dialog.project.file_filter").split(";;")[0],
            )
            if not path:
                return
            self.project.file_path = path

        # Optional rotating project backups before overwriting existing .tmmap
        if (
            self.project.file_path
            and os.path.isfile(self.project.file_path)
            and bool(self.config_manager.get_app_setting("project_backup_enabled", False))
        ):
            self._create_project_backup(self.project.file_path)

        ok = ProjectIO.save_project(
            self.project,
            self.asset_manager,
            self.project.file_path,
            autotile_engine=self.autotile_engine,
            stamp_manager=self.stamp_manager,
        )
        if ok:
            self.autosave_manager.cleanup_autosave(self.project.file_path)
            self.config_manager.add_recent_project(self.project.file_path)
            self._mark_project_saved()
            self._update_title()
            self.statusBar().showMessage(tr("dialog.project.saved"), 3000)
            self.notification_banner.show_message(
                tr("notify.project_saved"), "success"
            )
        else:
            self.diagnostics.logger.error(
                ProjectIO.get_last_error() or tr("dialog.project.save_error")
            )
            self.notification_banner.show_message(
                tr("dialog.project.save_error"),
                "error",
                lambda: QMessageBox.critical(
                    self,
                    tr("dialog.project.save_error_title"),
                    ProjectIO.get_last_error()
                    or tr("dialog.project.save_error"),
                ),
            )
            QMessageBox.critical(
                self,
                tr("dialog.export.error_title"),
                tr("dialog.project.save_error"),
            )

    def open_pixel_editor_smart(self) -> None:
        """Opens Pixel Editor in Map mode if a map selection exists, else Source mode for active tileset."""
        tool = self.canvas._selection_tool()
        cells = set(tool._selected_cells()) if tool is not None else set(self.canvas.tool_context.selected_cells)
        if cells:
            self.open_pixel_editor_for_map()
            return
        if hasattr(self, "tileset_palette") and self.tileset_palette.canvas.current_asset is not None:
            self.open_pixel_editor_for_source(self.tileset_palette.canvas.current_asset.id, None)
            return
        self.statusBar().showMessage(tr("pixel_editor.no_target"), 4000)

    def open_pixel_editor_for_map(self) -> None:
        """Opens non-destructive Edit Map Pixels mode for the active map selection."""
        from .dialogs.pixel_editor_dialog import PixelEditorDialog

        tool = self.canvas._selection_tool()
        cells = set(tool._selected_cells()) if tool is not None else set(self.canvas.tool_context.selected_cells)
        if not cells:
            self.statusBar().showMessage(tr("dialog.export_selected_tiles.no_selection"), 4000)
            return
        dlg = PixelEditorDialog.for_map_selection(
            self.project, self.render_engine, self.asset_manager, self.history_manager, cells, self
        )
        if dlg is None:
            return
        if dlg.exec():
            if dlg.saved_new_asset is not None and hasattr(self, "tileset_palette"):
                self.tileset_palette.refresh_tilesets()
            self.canvas.update()
            if hasattr(self, "minimap_widget") and self.minimap_widget:
                self.minimap_widget.request_incremental_refresh()
            if hasattr(self, "history_panel") and self.history_panel:
                self.history_panel.refresh()

    def open_pixel_editor_for_source(self, asset_id: str, rect_px: Optional[object] = None) -> None:
        """Opens Edit Source Tiles mode for a tileset or selected tile block."""
        from .dialogs.pixel_editor_dialog import PixelEditorDialog

        asset = self.asset_manager.get_asset(asset_id)
        if asset is None:
            return
        dlg = PixelEditorDialog.for_source_asset(
            asset, self.asset_manager, self.render_engine, rect_px, self
        )
        if dlg is None:
            return
        if dlg.exec():
            if hasattr(self, "tileset_palette"):
                self.tileset_palette.refresh_tilesets()
                self.tileset_palette.canvas.update()
            self.canvas.update()
            if hasattr(self, "minimap_widget") and self.minimap_widget:
                self.minimap_widget.request_incremental_refresh()

    def open_export_selected_tiles_dialog(self) -> None:
        """Opens Export Selected Tiles dialog for the active map selection."""
        from .dialogs.export_selected_tiles_dialog import ExportSelectedTilesDialog

        tool = self.canvas._selection_tool()
        cells = set(tool._selected_cells()) if tool is not None else set(self.canvas.tool_context.selected_cells)
        if not cells:
            self.statusBar().showMessage(tr("dialog.export_selected_tiles.no_selection"), 4000)
            return

        dlg = ExportSelectedTilesDialog(self.project, self.render_engine, cells, self)
        if dlg.exec() and dlg.last_result and not dlg.last_result.cancelled:
            res = dlg.last_result
            msg = tr(
                "dialog.export_selected_tiles.success",
                exported=res.exported_count,
                skipped=res.skipped_empty_count,
                path=res.output_path,
            )
            if hasattr(self, "notification_banner"):
                self.notification_banner.show_message(msg, "success")
            self.statusBar().showMessage(msg, 5000)

    def open_map_settings(self) -> None:
        dlg = MapSettingsDialog(self.project, self)
        if dlg.exec():
            self._update_status_bar()
            self.canvas.fit_to_view()
            self.canvas.update()

    def export_png_dialog(self) -> None:
        dlg = ExportDialog(self.project, self.render_engine, self)
        dlg.exec()

    def export_animated_dialog(self, export_format: str = "gif") -> None:
        dlg = AnimatedExportDialog(
            self.project, self.render_engine, export_format=export_format, parent=self
        )
        dlg.exec()

    def export_tmx_dialog(self) -> None:
        map_count = len(self.project.maps)
        scope = TmxExportScopeDialog.SCOPE_ACTIVE
        if map_count > 1:
            scope_dialog = TmxExportScopeDialog(self.project, self)
            if not scope_dialog.exec():
                return
            scope = (
                scope_dialog.selected_scope
                or TmxExportScopeDialog.SCOPE_ACTIVE
            )
            if scope == TmxExportScopeDialog.SCOPE_ACTIVE:
                active_name = self.project.get_active_map().name
                msg = QMessageBox(self)
                msg.setIcon(QMessageBox.Icon.Warning)
                msg.setWindowTitle(tr("dialog.tmx.export_title"))
                msg.setText(
                    tr(
                        "dialog.tmx.active_only_warning",
                        name=active_name,
                        others=map_count - 1,
                    )
                )
                btn_continue = msg.addButton(
                    tr("dialog.tmx.active_only_continue"),
                    QMessageBox.ButtonRole.AcceptRole,
                )
                msg.addButton(QMessageBox.StandardButton.Cancel)
                msg.setDefaultButton(btn_continue)
                msg.exec()
                if msg.clickedButton() != btn_continue:
                    return
        if scope == TmxExportScopeDialog.SCOPE_ALL:
            default_dir = (
                os.path.dirname(self.project.file_path)
                if self.project.file_path
                else ""
            )
            output_dir = QFileDialog.getExistingDirectory(
                self,
                tr("dialog.tmx.export_all_dir_title"),
                default_dir,
            )
            if not output_dir:
                return
            if not ProjectIO.export_maps_tmx(
                self.project, self.asset_manager, output_dir
            ):
                QMessageBox.critical(
                    self,
                    tr("dialog.tmx.export_title"),
                    ProjectIO.get_last_error()
                    or tr("dialog.tmx.export_error"),
                )
                return
            message = tr(
                "dialog.tmx.export_all_success",
                count=map_count,
                path=output_dir,
            )
            if hasattr(self, "notification_banner"):
                self.notification_banner.show_message(message, "success")
            self.statusBar().showMessage(message, 5000)
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("dialog.tmx.export_title"),
            f"{self.project.name}.tmx",
            tr("dialog.tmx.export_filter"),
        )
        if path and not ProjectIO.export_tmx(
            self.project, self.asset_manager, path
        ):
            QMessageBox.critical(
                self,
                tr("dialog.tmx.export_title"),
                ProjectIO.get_last_error() or tr("dialog.tmx.export_error"),
            )

    def export_bundle_dialog(self) -> None:
        output_dir = QFileDialog.getExistingDirectory(
            self, tr("dialog.bundle.export_dir_title"), ""
        )
        if output_dir and not ProjectIO.export_bundle(
            self.project,
            self.asset_manager,
            self.render_engine,
            output_dir,
            self.autotile_engine,
        ):
            QMessageBox.critical(
                self,
                tr("dialog.bundle.export_title"),
                ProjectIO.get_last_error() or tr("dialog.bundle.export_error"),
            )

    def open_shortcuts_dialog(self) -> None:
        dlg = ShortcutsDialog(self, shortcut_manager=self.shortcut_manager)
        dlg.exec()

    def _create_project_backup(self, project_path: str) -> None:
        """Creates a rotating .bak copy of project_path up to project_backup_max_count."""
        import shutil
        max_backups = max(1, int(self.config_manager.get_app_setting("project_backup_max_count", 5)))
        try:
            for idx in range(max_backups - 1, 0, -1):
                src = f"{project_path}.bak.{idx}"
                dst = f"{project_path}.bak.{idx + 1}"
                if os.path.exists(src):
                    os.replace(src, dst)
            shutil.copy2(project_path, f"{project_path}.bak.1")
        except OSError as exc:
            self.diagnostics.logger.warning("Failed to create project backup: %s", exc)

    def open_preferences_dialog(self) -> None:
        dlg = getattr(self, "_preferences_dialog", None)
        if dlg is None:
            dlg = PreferencesDialog(
                self,
                config_manager=self.config_manager,
                update_manager=getattr(self, "update_manager", None),
            )
            if hasattr(dlg, "preferences_applied"):
                dlg.preferences_applied.connect(self._on_preferences_applied)
            if hasattr(dlg, "restore_layout_requested"):
                dlg.restore_layout_requested.connect(self._reset_dock_layout)
            self._preferences_dialog = dlg
        else:
            dlg.prepare_for_open()
        # Note: preferences_applied already fires on both Apply and Save before accept(),
        # so do NOT call _on_preferences_applied(dlg) a second time after dlg.exec().
        dlg.exec()

    def _on_preferences_applied(self, dlg: Optional[PreferencesDialog] = None) -> None:
        changed_keys: Optional[set[str]] = None
        shortcuts_changed = True
        if dlg is not None:
            if hasattr(dlg, "last_changed_keys"):
                changed_keys = set(dlg.last_changed_keys)
            if hasattr(dlg, "last_shortcuts_changed"):
                shortcuts_changed = bool(dlg.last_shortcuts_changed)
            if shortcuts_changed:
                saved = dlg.settings.value("keyboard_shortcuts", {}, type=dict)
                if isinstance(saved, dict):
                    try:
                        self.shortcut_manager.set_shortcuts(saved)
                    except ValueError:
                        pass
        self.apply_app_preferences(initial=False, changed_keys=changed_keys)

    def open_command_search(self) -> None:
        """Live-filtering Command Palette (Ctrl+K) reusing all registered QActions."""
        from PyQt6.QtWidgets import QDialog, QListWidget, QListWidgetItem

        actions = [
            action
            for action in self.findChildren(QAction)
            if not action.isSeparator() and action.text()
        ]
        seen = set()
        unique_actions = []
        for action in actions:
            label = action.text().replace("&", "").strip()
            if label and label not in seen:
                seen.add(label)
                unique_actions.append((label, action))
        unique_actions.sort(key=lambda pair: pair[0].casefold())
        if not unique_actions:
            return

        dlg = QDialog(self)
        dlg.setWindowTitle(tr("dialog.command_search.title"))
        dlg.resize(440, 360)
        layout = QVBoxLayout(dlg)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        search_input = QLineEdit(dlg)
        search_input.setPlaceholderText(tr("dialog.command_search.prompt"))
        search_input.setClearButtonEnabled(True)
        layout.addWidget(search_input)

        result_list = QListWidget(dlg)
        layout.addWidget(result_list, 1)

        def populate(query: str = "") -> None:
            q = query.strip().casefold()
            result_list.clear()
            for label, act in unique_actions:
                sc = act.shortcut().toString()
                haystack = f"{label} {sc}".casefold()
                if q and q not in haystack:
                    continue
                display = f"{label}    [{sc}]" if sc else label
                item = QListWidgetItem(act.icon(), display)
                item.setData(Qt.ItemDataRole.UserRole, act)
                result_list.addItem(item)
            if result_list.count() > 0:
                result_list.setCurrentRow(0)

        def execute_selected() -> None:
            item = result_list.currentItem()
            if item is None:
                return
            target = item.data(Qt.ItemDataRole.UserRole)
            dlg.accept()
            if target and target.isEnabled():
                target.trigger()

        search_input.textChanged.connect(populate)
        search_input.returnPressed.connect(execute_selected)
        result_list.itemActivated.connect(lambda _it: execute_selected())
        populate()
        search_input.setFocus()
        dlg.exec()

    def save_interface_profile(self) -> None:
        name, ok = QInputDialog.getText(
            self, tr("dialog.profile.title"), tr("dialog.profile.name_prompt")
        )
        if ok and name.strip():
            layout = self.toolbar_manager.get_layout_dict()
            dock_meta = self.dock_manager.export_metadata() if hasattr(self, "dock_manager") else None
            mw_meta = self.dock_manager.export_main_window_metadata() if hasattr(self, "dock_manager") else None
            self.profile_service.save(
                name.strip(),
                self.saveGeometry(),
                self.saveState(LAYOUT_VERSION),
                layout,
                dock_metadata=dock_meta,
                main_window_metadata=mw_meta,
            )
            self.notification_banner.show_message(
                tr("dialog.profile.saved", name=name.strip()), "success"
            )

    def load_interface_profile(self) -> None:
        names = self.profile_service.names()
        if not names:
            QMessageBox.information(
                self, tr("dialog.profile.list_title"), tr("dialog.profile.empty")
            )
            return
        name, ok = QInputDialog.getItem(
            self,
            tr("dialog.profile.title"),
            tr("dialog.profile.select_prompt"),
            names,
            0,
            False,
        )
        if not ok or not name:
            return
        data = self.profile_service.get(name)
        if data:
            from PyQt6.QtCore import QByteArray
            if data.get("geometry"):
                self.restoreGeometry(
                    QByteArray.fromBase64(data.get("geometry", "").encode("ascii"))
                )
            if hasattr(self, "dock_manager") and isinstance(data.get("main_window_metadata"), dict):
                self.dock_manager.apply_main_window_metadata(data.get("main_window_metadata"))
            if hasattr(self, "dock_manager"):
                self.dock_manager.ensure_main_window_visible()
            if data.get("state"):
                self.restoreState(
                    QByteArray.fromBase64(data.get("state", "").encode("ascii")),
                    LAYOUT_VERSION,
                )
            if hasattr(self, "dock_manager"):
                dock_meta = data.get("dock_metadata")
                if isinstance(dock_meta, dict):
                    self.dock_manager.apply_metadata(dock_meta)
                else:
                    self.dock_manager.ensure_all_floating_docks_visible()
            toolbar_layout = data.get("toolbar_layout")
            if toolbar_layout:
                self.toolbar_manager.apply_layout(toolbar_layout)
            QTimer.singleShot(0, self._snap_tool_dock_compact_size)

    def export_diagnostics(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("dialog.diagnostics.export_title"),
            "tileset-map-maker-diagnostics.json",
            "JSON (*.json)",
        )
        if path:
            extra = {}
            if hasattr(self, "dock_manager"):
                last_snap = self._app_settings.value("last_shutdown_workspace_snapshot")
                ws_diag = self.dock_manager.build_workspace_diagnostics(
                    last_shutdown_snapshot=last_snap if isinstance(last_snap, dict) else None
                )
                extra["multi_monitor_workspace_diagnostics"] = ws_diag
                extra["workspace_and_monitors"] = ws_diag
            from ..core.performance_metrics import build_performance_diagnostics
            extra["performance_diagnostics"] = build_performance_diagnostics(
                getattr(self, "render_engine", None)
            )
            self.diagnostics.export_report(path, extra=extra)
            self.notification_banner.show_message(
                tr("dialog.diagnostics.saved"), "success"
            )

    def show_onboarding(self) -> None:
        QMessageBox.information(
            self,
            tr("dialog.onboarding.title"),
            tr("dialog.onboarding.body"),
        )
        QSettings("TileSetMapMaker", "TileSetMapMaker").setValue(
            "onboarding_completed", True
        )

    def _bring_all_panels_back(self) -> None:
        """Recovers any off-screen or buried floating panels onto available monitors."""
        if hasattr(self, "dock_manager"):
            self.dock_manager.bring_all_panels_back()
            if hasattr(self, "status_bar"):
                self.status_bar.showMessage(tr("status.panels_recovered"), 3000)

    def _dock_all_panels(self) -> None:
        """Re-docks all floating panels back into the main window."""
        if hasattr(self, "dock_manager"):
            self.dock_manager.dock_all_panels()
            QTimer.singleShot(0, self._snap_tool_dock_compact_size)
            QTimer.singleShot(0, self._polish_dock_tab_bars)
            if hasattr(self, "status_bar"):
                self.status_bar.showMessage(tr("status.panels_docked"), 3000)

    def _reset_dock_layout(self, fit_canvas: bool = True) -> None:
        """
        Single source of truth for the default single-window Photoshop/Tiled
        workspace layout. All 9 standard panels are docked inside MainWindow
        with zero floating windows.
        """
        all_docks = [
            self.tool_dock,
            self.tileset_preview_dock,
            self.tileset_library_dock,
            self.stamps_dock,
            self.paths_dock,
            self.layer_dock,
            self.properties_dock,
            self.history_dock,
            self.minimap_dock,
        ]
        for dock in all_docks:
            dock.setFloating(False)
            dock.show()

        if hasattr(self, "dock_manager"):
            self.dock_manager.clear_floating_history()

        # Left side: Tools, Tileset Preview & Library (with Stamps & Paths tabbed alongside Library)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.tool_dock)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.tileset_preview_dock)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.tileset_library_dock)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.stamps_dock)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.paths_dock)
        self.splitDockWidget(self.tool_dock, self.tileset_preview_dock, Qt.Orientation.Horizontal)
        self.splitDockWidget(self.tileset_preview_dock, self.tileset_library_dock, Qt.Orientation.Vertical)
        self.tabifyDockWidget(self.tileset_library_dock, self.stamps_dock)
        self.tabifyDockWidget(self.stamps_dock, self.paths_dock)
        self.tileset_library_dock.raise_()

        # Right side: Minimap (top), Layers (middle - always accessible), Properties & History (bottom tabbed)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.minimap_dock)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.layer_dock)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.properties_dock)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.history_dock)

        self.splitDockWidget(self.minimap_dock, self.layer_dock, Qt.Orientation.Vertical)
        self.splitDockWidget(self.layer_dock, self.properties_dock, Qt.Orientation.Vertical)
        self.tabifyDockWidget(self.properties_dock, self.history_dock)
        self.properties_dock.raise_()
        self.layer_dock.raise_()

        # Unified multi-monitor DockManager for all dockable panels
        self.dock_manager = DockManager(self)
        for _dock in (
            self.tool_dock,
            self.tileset_preview_dock,
            self.tileset_library_dock,
            self.stamps_dock,
            self.paths_dock,
            self.layer_dock,
            self.properties_dock,
            self.history_dock,
            self.minimap_dock,
        ):
            self.dock_manager.register_dock(_dock)

        # Proportions
        self.resizeDocks([self.tileset_preview_dock], [270], Qt.Orientation.Horizontal)
        self.resizeDocks([self.layer_dock], [250], Qt.Orientation.Horizontal)
        self.resizeDocks([self.tool_dock], [44], Qt.Orientation.Horizontal)
        self.resizeDocks(
            [self.minimap_dock, self.layer_dock, self.properties_dock],
            [140, 260, 260],
            Qt.Orientation.Vertical,
        )

        if hasattr(self, "tileset_palette"):
            self.tileset_palette.reset_splitter_sizes()
        if fit_canvas and hasattr(self, "canvas"):
            self.canvas.fit_to_view()
        QTimer.singleShot(0, self._snap_tool_dock_compact_size)
        QTimer.singleShot(0, self._polish_dock_tab_bars)
        if hasattr(self, "dock_manager"):
            QTimer.singleShot(0, self.dock_manager.ensure_all_floating_docks_visible)

    def apply_layout_preset(self, preset_name: str) -> None:
        """Applies a built-in workspace / layout preset."""
        if preset_name in ("default", "standard"):
            self._reset_dock_layout()
        elif preset_name == "painting":
            self._reset_dock_layout()
            # Maximum canvas space: compact Tools, Preview, compact Library; right panels collapsed
            self.layer_dock.hide()
            self.properties_dock.hide()
            self.history_dock.hide()
            self.minimap_dock.hide()
            self.tool_dock.show()
            self.tileset_preview_dock.show()
            self.tileset_library_dock.show()
            if hasattr(self, "tileset_palette"):
                self.tileset_palette.set_library_view_mode("compact")
            self.resizeDocks([self.tool_dock], [44], Qt.Orientation.Horizontal)
            self.resizeDocks([self.tileset_preview_dock], [220], Qt.Orientation.Horizontal)
        elif preset_name == "asset_management":
            self._reset_dock_layout()
            # Enlarged library & preview + properties for asset inspection
            self.history_dock.hide()
            self.minimap_dock.hide()
            self.layer_dock.hide()
            self.properties_dock.show()
            self.splitDockWidget(self.tileset_preview_dock, self.tileset_library_dock, Qt.Orientation.Horizontal)
            if hasattr(self, "tileset_palette"):
                self.tileset_palette.set_library_view_mode("grid")
            self.resizeDocks([self.tileset_preview_dock, self.tileset_library_dock], [280, 320], Qt.Orientation.Horizontal)
            self.resizeDocks([self.properties_dock], [260], Qt.Orientation.Horizontal)
        elif preset_name == "map_editing":
            self._reset_dock_layout()
            # Maximized map canvas: keep primary tools and layers visible
            self.tileset_library_dock.hide()
            self.properties_dock.hide()
            self.tabifyDockWidget(self.layer_dock, self.history_dock)
            self.tabifyDockWidget(self.layer_dock, self.minimap_dock)
            self.layer_dock.raise_()
            self.resizeDocks([self.tileset_preview_dock], [220], Qt.Orientation.Horizontal)
            self.resizeDocks([self.layer_dock], [240], Qt.Orientation.Horizontal)
        elif preset_name == "tileset_studio":
            self._reset_dock_layout()
            self.history_dock.hide()
            self.minimap_dock.hide()
            self.splitDockWidget(self.tileset_preview_dock, self.tileset_library_dock, Qt.Orientation.Horizontal)
            self.resizeDocks([self.tileset_preview_dock, self.tileset_library_dock], [260, 260], Qt.Orientation.Horizontal)
        elif preset_name == "minimalist":
            for dock in [
                self.tileset_library_dock,
                self.layer_dock,
                self.properties_dock,
                self.history_dock,
                self.minimap_dock,
            ]:
                dock.hide()
            self.tool_dock.show()
            self.tileset_preview_dock.show()
            self.resizeDocks([self.tileset_preview_dock], [240], Qt.Orientation.Horizontal)
        elif preset_name == "expanded":
            for dock in [
                self.tool_dock,
                self.tileset_preview_dock,
                self.tileset_library_dock,
                self.stamps_dock,
                self.paths_dock,
                self.layer_dock,
                self.properties_dock,
                self.history_dock,
                self.minimap_dock,
            ]:
                dock.setFloating(False)
                dock.show()
            self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.tool_dock)
            self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.tileset_preview_dock)
            self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.tileset_library_dock)
            self.splitDockWidget(self.tileset_preview_dock, self.tileset_library_dock, Qt.Orientation.Vertical)

            self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.layer_dock)
            self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.properties_dock)
            self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.history_dock)
            self.tabifyDockWidget(self.properties_dock, self.history_dock)
            self.tabifyDockWidget(self.properties_dock, self.minimap_dock)

        self.canvas.fit_to_view()

    def save_custom_layout_action(self) -> None:
        """Prompts for a name and saves current layout."""
        name, ok = QInputDialog.getText(
            self,
            tr("dialog.layout.save_title"),
            tr("dialog.layout.save_prompt"),
        )
        if ok and name.strip():
            self.save_custom_layout(name.strip())

    def save_custom_layout(self, name: str) -> None:
        """Saves current dock & window state under a custom name."""
        settings = self._app_settings
        custom_layouts = settings.value("custom_layouts", {})
        if not isinstance(custom_layouts, dict):
            custom_layouts = {}
        state_b64 = self.saveState(LAYOUT_VERSION).toBase64().data().decode("ascii")
        geom_b64 = self.saveGeometry().toBase64().data().decode("ascii")
        dock_meta = self.dock_manager.export_metadata() if hasattr(self, "dock_manager") else {}
        mw_meta = self.dock_manager.export_main_window_metadata() if hasattr(self, "dock_manager") else {}
        custom_layouts[name] = {
            "state": state_b64,
            "geometry": geom_b64,
            "version": LAYOUT_VERSION,
            "dock_metadata": dock_meta,
            "main_window_metadata": mw_meta,
        }
        settings.setValue("custom_layouts", custom_layouts)
        self._rebuild_layout_menu()
        if hasattr(self, "status_bar"):
            self.status_bar.showMessage(tr("dialog.layout.saved", name=name), 3000)

    def load_custom_layout(self, name: str) -> bool:
        """Loads and applies a previously saved custom layout with safe fallback."""
        settings = self._app_settings
        custom_layouts = settings.value("custom_layouts", {})
        if isinstance(custom_layouts, dict) and name in custom_layouts:
            data = custom_layouts[name]
            from PyQt6.QtCore import QByteArray
            success = True
            version = data.get("version", 2)
            if version < 3:
                self._reset_dock_layout()
                if hasattr(self, "status_bar"):
                    self.status_bar.showMessage(
                        tr("dialog.layout.old_version", name=name), 4000
                    )
                return False
            if "geometry" in data:
                geom_bytes = QByteArray.fromBase64(data["geometry"].encode("ascii"))
                self.restoreGeometry(geom_bytes)
            if hasattr(self, "dock_manager") and isinstance(data.get("main_window_metadata"), dict):
                self.dock_manager.apply_main_window_metadata(data.get("main_window_metadata"))
            if hasattr(self, "dock_manager"):
                self.dock_manager.ensure_main_window_visible()
            if "state" in data:
                state_bytes = QByteArray.fromBase64(data["state"].encode("ascii"))
                success = self.restoreState(state_bytes, version)

            if not success:
                self._reset_dock_layout()
                if hasattr(self, "status_bar"):
                    self.status_bar.showMessage(
                        tr("dialog.layout.invalid", name=name), 4000
                    )
                return False

            if hasattr(self, "dock_manager"):
                self.dock_manager.apply_metadata(data.get("dock_metadata"))

            if hasattr(self, "status_bar"):
                self.status_bar.showMessage(tr("dialog.layout.loaded", name=name), 3000)
            QTimer.singleShot(0, self._snap_tool_dock_compact_size)
            return True
        return False

    def rename_custom_layout(self, old_name: str, new_name: str) -> bool:
        """Renames an existing saved layout preset."""
        if not old_name or not new_name or old_name == new_name:
            return False
        settings = QSettings("TileSetMapMaker", "TileSetMapMaker")
        custom_layouts = settings.value("custom_layouts", {})
        if not isinstance(custom_layouts, dict) or old_name not in custom_layouts:
            return False
        if new_name in custom_layouts:
            return False
        custom_layouts[new_name] = custom_layouts.pop(old_name)
        settings.setValue("custom_layouts", custom_layouts)
        self._rebuild_layout_menu()
        if hasattr(self, "status_bar"):
            self.status_bar.showMessage(
                tr("dialog.layout.renamed", old_name=old_name, new_name=new_name), 3000
            )
        return True

    def rename_custom_layout_action(self, old_name: Optional[str] = None) -> None:
        """Prompts for a new name for an existing layout preset."""
        settings = QSettings("TileSetMapMaker", "TileSetMapMaker")
        custom_layouts = settings.value("custom_layouts", {})
        if not isinstance(custom_layouts, dict) or not custom_layouts:
            QMessageBox.information(
                self,
                tr("dialog.layout.rename_title"),
                tr("dialog.layout.none_to_rename"),
            )
            return

        if not old_name:
            items = sorted(custom_layouts.keys())
            item, ok = QInputDialog.getItem(
                self,
                tr("dialog.layout.rename_title"),
                tr("dialog.layout.select_to_rename"),
                items,
                0,
                False,
            )
            if not ok or not item:
                return
            old_name = item

        new_name, ok = QInputDialog.getText(
            self,
            tr("dialog.layout.rename_title"),
            tr("dialog.layout.new_name", name=old_name),
            text=old_name,
        )
        if ok and new_name.strip() and new_name.strip() != old_name:
            if not self.rename_custom_layout(old_name, new_name.strip()):
                QMessageBox.warning(
                    self,
                    tr("dialog.export.error_title"),
                    tr("dialog.layout.rename_error", name=new_name.strip()),
                )

    def delete_custom_layout(self, name: str) -> None:
        """Deletes a saved layout preset."""
        settings = QSettings("TileSetMapMaker", "TileSetMapMaker")
        custom_layouts = settings.value("custom_layouts", {})
        if isinstance(custom_layouts, dict) and name in custom_layouts:
            del custom_layouts[name]
            settings.setValue("custom_layouts", custom_layouts)
            self._rebuild_layout_menu()
            if hasattr(self, "status_bar"):
                self.status_bar.showMessage(tr("dialog.layout.deleted", name=name), 3000)

    def _rebuild_layout_menu(self) -> None:
        """Rebuilds the dynamically populated Load/Rename/Delete submenus."""
        if not hasattr(self, "menu_load_layout") or not hasattr(self, "menu_delete_layout"):
            return

        self.menu_load_layout.clear()
        if hasattr(self, "menu_rename_layout"):
            self.menu_rename_layout.clear()
        self.menu_delete_layout.clear()

        settings = QSettings("TileSetMapMaker", "TileSetMapMaker")
        custom_layouts = settings.value("custom_layouts", {})
        if not isinstance(custom_layouts, dict) or not custom_layouts:
            act_empty1 = QAction(tr("menu.layout.empty"), self)
            act_empty1.setEnabled(False)
            self.menu_load_layout.addAction(act_empty1)

            if hasattr(self, "menu_rename_layout"):
                act_empty_ren = QAction(tr("menu.layout.empty"), self)
                act_empty_ren.setEnabled(False)
                self.menu_rename_layout.addAction(act_empty_ren)

            act_empty2 = QAction(tr("menu.layout.empty"), self)
            act_empty2.setEnabled(False)
            self.menu_delete_layout.addAction(act_empty2)
            return

        for layout_name in sorted(custom_layouts.keys()):
            act_load = QAction(IconFactory.get_icon("layout", 16), layout_name, self)
            act_load.triggered.connect(lambda ch, ln=layout_name: self.load_custom_layout(ln))
            self.menu_load_layout.addAction(act_load)

            if hasattr(self, "menu_rename_layout"):
                act_ren = QAction(
                    IconFactory.get_icon("pencil", 16),
                    tr("menu.layout.rename", name=layout_name),
                    self,
                )
                act_ren.triggered.connect(lambda ch, ln=layout_name: self.rename_custom_layout_action(ln))
                self.menu_rename_layout.addAction(act_ren)

            act_del = QAction(
                IconFactory.get_icon("trash", 16),
                tr("menu.layout.delete", name=layout_name),
                self,
            )
            act_del.triggered.connect(lambda ch, ln=layout_name: self.delete_custom_layout(ln))
            self.menu_delete_layout.addAction(act_del)

    def _restore_settings(self) -> None:
        if not bool(self.config_manager.get_app_setting("remember_workspace_layout", True)):
            self._reset_dock_layout()
            QTimer.singleShot(0, self._snap_tool_dock_compact_size)
            return
        settings = self._app_settings
        geom = settings.value("geometry")
        if geom:
            self.restoreGeometry(geom)
            if hasattr(self, "dock_manager"):
                self.dock_manager.record_restore_step("restoreGeometry", "applied")
        if hasattr(self, "dock_manager"):
            mw_meta = settings.value("main_window_metadata")
            if isinstance(mw_meta, dict):
                self.dock_manager.apply_main_window_metadata(mw_meta)
                self.dock_manager.record_restore_step(
                    "apply_main_window_metadata", str(mw_meta.get("screen_name", ""))
                )
            self.dock_manager.ensure_main_window_visible()
        state = settings.value("windowState")
        saved_ver = settings.value("windowStateVersion", 0, type=int)
        if state and saved_ver == LAYOUT_VERSION:
            success = self.restoreState(state, LAYOUT_VERSION)
            if hasattr(self, "dock_manager"):
                self.dock_manager.record_restore_step("restoreState", f"ok={success}")
            if not success:
                self._reset_dock_layout()
            elif hasattr(self, "dock_manager"):
                dock_meta = settings.value("dock_floating_metadata")
                self.dock_manager.apply_metadata(dock_meta if isinstance(dock_meta, dict) else None)
        elif state and saved_ver < LAYOUT_VERSION:
            # Safe migration from previous layout version: try restoring docked state
            # without forcing stale floating metadata; fall back to clean standard layout.
            success = self.restoreState(state, saved_ver or 4)
            if not success:
                self._reset_dock_layout()
            else:
                for dock in self.dock_manager.registered_docks():
                    if dock.isFloating():
                        dock.setFloating(False)
                # Ensure newly introduced PathsDock is docked alongside Library & Stamps
                if hasattr(self, "paths_dock") and hasattr(self, "stamps_dock"):
                    self.paths_dock.setFloating(False)
                    self.tabifyDockWidget(self.stamps_dock, self.paths_dock)
                    self.tileset_library_dock.raise_()
        else:
            self._reset_dock_layout()
        QTimer.singleShot(0, self._snap_tool_dock_compact_size)

        # Restore persistent tileset library from ConfigManager
        active_id, expanded = self.config_manager.restore_tileset_library(self.asset_manager)
        if hasattr(self, "tileset_palette"):
            self.tileset_palette.expanded_folders = list(expanded)
            self.tileset_palette.refresh_tilesets()
            if active_id:
                active_asset = self.asset_manager.get_asset(active_id)
                if active_asset:
                    self.tileset_palette.set_active_asset(active_asset)

        # Restore persistent autotile rules
        self.config_manager.restore_autotile_rules(self.autotile_engine, self.asset_manager)
        if hasattr(self, "paths_panel") and self.paths_panel:
            self.paths_panel.refresh()
        if hasattr(self, "tileset_palette") and self.tileset_palette:
            self.tileset_palette.refresh_autotiles()
        self.config_manager.restore_terrain_generator(self.terrain_generator)
        if hasattr(self, "brush_options") and hasattr(self.brush_options, "refresh_rulesets"):
            self.brush_options.refresh_rulesets()

        # Restore persistent brush randomizer settings
        self.config_manager.restore_brush_settings(self.canvas.tool_context.brush_settings)
        if hasattr(self, "brush_options") and hasattr(self.brush_options, "update_variants_summary"):
            self.brush_options.update_variants_summary()

    def rotate_brush(self, clockwise: bool = True) -> bool:
        """Rotates active brush orientation 90° clockwise (R) or counter-clockwise (Shift+R)."""
        if hasattr(self, "brush_options") and hasattr(self.brush_options, "rotate_brush"):
            return self.brush_options.rotate_brush(clockwise=clockwise)
        return False

    def _is_text_input_focused(self) -> bool:
        from PyQt6.QtWidgets import (
            QAbstractSpinBox,
            QComboBox,
            QLineEdit,
            QPlainTextEdit,
            QTextEdit,
        )
        focus = QApplication.focusWidget() or self.focusWidget()
        if focus is None:
            return False
        if isinstance(focus, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox)):
            return True
        if isinstance(focus, QComboBox) and focus.isEditable():
            return True
        return False

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.drag_safety.cancel_all("escape")
            if hasattr(self, "toolbar_manager") and self.toolbar_manager.is_edit_mode:
                self.toolbar_manager.set_edit_mode(False)
                event.accept()
                return
        elif event.key() == Qt.Key.Key_R and not (
            event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier)
        ):
            if not self._is_text_input_focused():
                if event.isAutoRepeat():
                    event.accept()
                    return
                clockwise = not bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
                self.rotate_brush(clockwise=clockwise)
                event.accept()
                return
        super().keyPressEvent(event)

    def _setup_quick_collapse_bar(self) -> None:
        """Register dock panels with the status-bar quick-restore strip."""
        dock_specs = [
            (self.tool_dock, "brush"),
            (self.tileset_preview_dock, "palette"),
            (self.tileset_library_dock, "folder"),
            (self.stamps_dock, "stamp"),
            (self.paths_dock, "road"),
            (self.layer_dock, "layers"),
            (self.properties_dock, "adjustments"),
            (self.history_dock, "history"),
            (self.minimap_dock, "map"),
        ]
        for dock, icon_name in dock_specs:
            btn = QToolButton(self._collapsed_dock_bar)
            btn.setIcon(IconFactory.get_icon(icon_name, 14))
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            btn.setFixedHeight(20)
            btn.clicked.connect(lambda _ch, d=dock: (d.show(), d.raise_()))
            btn.setVisible(False)
            self._collapsed_dock_layout.addWidget(btn)
            self._collapsed_dock_buttons[dock] = btn
            dock.visibilityChanged.connect(lambda _vis, _d=dock: self._sync_quick_collapse_bar())
        self._sync_quick_collapse_bar()

    def _sync_quick_collapse_bar(self) -> None:
        any_hidden = False
        for dock, btn in self._collapsed_dock_buttons.items():
            hidden = dock.isHidden()
            btn.setText(dock.windowTitle())
            btn.setToolTip(tr("dock.restore_tooltip", name=dock.windowTitle()))
            btn.setVisible(hidden)
            if hidden:
                any_hidden = True
        self._collapsed_dock_bar.setVisible(any_hidden)
        self._update_quick_restore_style()

    def _update_quick_restore_style(self) -> None:
        visible_buttons = [btn for btn in self._collapsed_dock_buttons.values() if not btn.isHidden()]
        text_width = sum(
            btn.fontMetrics().horizontalAdvance(btn.text())
            + btn.iconSize().width() + 20 + self._collapsed_dock_layout.spacing()
            for btn in visible_buttons
        )
        compact = text_width + self._zoom_bar.sizeHint().width() + 200 > self.width()
        style = (
            Qt.ToolButtonStyle.ToolButtonIconOnly
            if compact else Qt.ToolButtonStyle.ToolButtonTextBesideIcon
        )
        for btn in self._collapsed_dock_buttons.values():
            if btn.toolButtonStyle() != style:
                btn.setToolButtonStyle(style)

    def _toggle_status_diagnostics(self, enabled: bool) -> None:
        QSettings("TileSetMapMaker", "TileSetMapMaker").setValue("status/show_diagnostics", bool(enabled))
        self.lbl_status_performance.setVisible(bool(enabled))
        if enabled:
            self._update_performance_status()
            if not self.performance_timer.isActive():
                self.performance_timer.start()
        else:
            self.performance_timer.stop()

    def _on_theme_changed(self, _theme) -> None:
        """Repaint canvases & minimap and re-sync toolbar/tabs immediately on live theme/font/accent change."""
        if hasattr(self, "canvas"):
            self.canvas.update()
        if hasattr(self, "minimap_widget"):
            self.minimap_widget.update()
        if hasattr(self, "tileset_palette") and hasattr(self.tileset_palette, "canvas"):
            self.tileset_palette.canvas.update()

        app = QApplication.instance()
        if app is not None and getattr(app, "_tmm_last_change_accent_only", False):
            # Accent-only updates never alter icon palettes or widget geometry;
            # skip expensive panel/toolbar layout rebuilds.
            return

        if hasattr(self, "properties_panel"):
            self.properties_panel.refresh()
        if hasattr(self, "context_tool_bar"):
            self.context_tool_bar.finalize_layout()
        if hasattr(self, "toolbar"):
            QTimer.singleShot(0, self.toolbar._sync_container)
        QTimer.singleShot(0, self._snap_tool_dock_compact_size)
        QTimer.singleShot(0, self._polish_dock_tab_bars)
        if hasattr(self, "dock_manager"):
            QTimer.singleShot(0, self.dock_manager.ensure_all_floating_docks_visible)

    def _polish_dock_tab_bars(self) -> None:
        """Ensure dock tab bars display full readable tab titles without premature elision."""
        from PyQt6.QtWidgets import QTabBar
        for tb in self.findChildren(QTabBar, options=Qt.FindChildOption.FindDirectChildrenOnly):
            tb.setExpanding(False)
            tb.setDrawBase(False)
            tb.setElideMode(Qt.TextElideMode.ElideNone)
            tb.setUsesScrollButtons(True)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if hasattr(self, "context_tool_bar"):
            self.context_tool_bar.refresh_icons()
            self.context_tool_bar.finalize_layout()
        if hasattr(self, "toolbar"):
            QTimer.singleShot(0, self.toolbar._sync_container)
        QTimer.singleShot(0, self._snap_tool_dock_compact_size)
        QTimer.singleShot(0, self._polish_dock_tab_bars)
        if hasattr(self, "dock_manager"):
            QTimer.singleShot(0, self.dock_manager.ensure_all_floating_docks_visible)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "toolbar"):
            self.toolbar._sync_container()
        if hasattr(self, "update_toast") and self.update_toast.isVisible():
            self.update_toast.reposition()
        if hasattr(self, "act_check_updates"):
            self.act_check_updates.setText(tr("action.check_updates"))
        if hasattr(self, "btn_update_badge") and self.btn_update_badge.isVisible():
            rel = self.update_manager.latest_release
            if rel is not None:
                key = "updater.badge_ready" if self.update_manager.staged_file_path else "updater.badge_available"
                self.btn_update_badge.setText(tr(key, version=rel.version))
        if hasattr(self, "_collapsed_dock_buttons"):
            self._update_quick_restore_style()
        self._polish_dock_tab_bars()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        from PyQt6.QtCore import QEvent
        if event.type() == QEvent.Type.ActivationChange:
            if bool(self.config_manager.get_app_setting("pause_animations_when_inactive", True)):
                self.render_engine.set_animation_preview_enabled(self.isActiveWindow())

    def closeEvent(self, event) -> None:
        if self.project.is_modified and self.isVisible():
            answer = QMessageBox.question(
                self,
                tr("dialog.map.save"),
                tr("dialog.project.unsaved_close_confirm"),
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Save,
            )
            if answer == QMessageBox.StandardButton.Cancel:
                self._pending_restart_update = False
                event.ignore()
                return
            if answer == QMessageBox.StandardButton.Save:
                self.save_project()
                if self.project.is_modified:
                    self._pending_restart_update = False
                    event.ignore()
                    return
        self.drag_safety.cancel_all("window closing")
        if bool(self.config_manager.get_app_setting("remember_workspace_layout", True)):
            settings = self._app_settings
            geom = self.saveGeometry()
            state = self.saveState(LAYOUT_VERSION)
            settings.setValue("geometry", geom)
            settings.setValue("windowState", state)
            settings.setValue("windowStateVersion", LAYOUT_VERSION)
            if hasattr(self, "dock_manager"):
                settings.setValue("main_window_metadata", self.dock_manager.export_main_window_metadata())
                settings.setValue("dock_floating_metadata", self.dock_manager.export_metadata())
                settings.setValue("last_shutdown_workspace_snapshot", self.dock_manager.build_shutdown_snapshot())
            if hasattr(self, "tileset_palette"):
                self.tileset_palette.save_splitter_state()
        if hasattr(self, "tileset_palette"):
            self.tileset_palette._auto_save_library()

        # Save autotile rules to ConfigManager
        self.config_manager.save_autotile_rules(self.autotile_engine)

        # Save brush settings to ConfigManager
        self.config_manager.save_brush_settings(self.canvas.tool_context.brush_settings)
        self.config_manager.save_terrain_generator(self.terrain_generator)

        # Save toolbar layout
        if hasattr(self, "toolbar_manager"):
            self.toolbar_manager.save_layout()

        # Save to ConfigManager
        geom_b64 = geom.toBase64().data().decode("ascii") if geom else ""
        state_b64 = state.toBase64().data().decode("ascii") if state else ""
        splitter_b64 = ""
        if hasattr(self, "tileset_palette") and hasattr(self.tileset_palette, "splitter"):
            splitter_b64 = self.tileset_palette.splitter.saveState().toBase64().data().decode("ascii")
        self.config_manager.save_window_state(geom_b64, state_b64, splitter_b64)

        if hasattr(self, "update_manager") and self.update_manager is not None:
            if self._pending_restart_update:
                self._pending_restart_update = False
                ok, err = self.update_manager.install_now(relaunch=True)
                if not ok:
                    QMessageBox.warning(
                        self,
                        tr("updater.dialog_title"),
                        err or tr("updater.err_install_failed", detail="Unknown error"),
                    )
                    # Do NOT close the application if the independent update helper failed to start!
                    event.ignore()
                    return
            else:
                self.update_manager.apply_staged_on_exit_if_scheduled()
            self.update_manager.shutdown()

        super().closeEvent(event)

    # ------------------------------------------------------------------
    # Automatic Updates UI Integration
    # ------------------------------------------------------------------
    def _on_update_available(self, release, _artifact) -> None:
        self.btn_update_badge.setText(tr("updater.badge_available", version=release.version))
        self.btn_update_badge.setToolTip(tr("updater.status_update_available", version=release.version))
        self.btn_update_badge.setVisible(True)

    def _on_update_download_ready(self, _staged_path: str) -> None:
        rel = self.update_manager.latest_release
        ver = rel.version if rel is not None else self.update_manager.get_latest_known_version()
        self.btn_update_badge.setText(tr("updater.badge_ready", version=ver))
        self.btn_update_badge.setToolTip(tr("updater.status_ready_install", version=ver))
        self.btn_update_badge.setVisible(True)

    def open_update_dialog(self, check_now: bool = False, owner: Optional[QWidget] = None) -> None:
        if owner is not None and owner is not self:
            # Opened from a modal dialog (e.g. PreferencesDialog): parent it to `owner`
            # and run exec() so Qt delivers mouse/keyboard events instead of blocking them
            # behind the active modal grab!
            def _restart_from_owner() -> None:
                owner.close()
                self._request_restart_and_update()

            dlg = UpdateDialog(
                self.update_manager,
                on_restart_requested=_restart_from_owner,
                parent=owner,
            )
            if check_now and self.update_manager.state not in ("checking", "downloading", "verifying"):
                self.update_manager.check_for_updates(user_initiated=True)
            dlg.exec()
            return

        if self._update_dialog is None:
            self._update_dialog = UpdateDialog(
                self.update_manager,
                on_restart_requested=self._request_restart_and_update,
                parent=self,
            )
            self._update_dialog.setWindowModality(Qt.WindowModality.NonModal)
        else:
            self._update_dialog.refresh_from_manager()
        if check_now and self.update_manager.state not in ("checking", "downloading", "verifying"):
            self.update_manager.check_for_updates(user_initiated=True)
        self._update_dialog.show()
        self._update_dialog.raise_()
        self._update_dialog.activateWindow()

    def _request_restart_and_update(self) -> None:
        """Closes MainWindow safely (respecting unsaved project prompt) before applying update."""
        self._pending_restart_update = True
        self.close()
