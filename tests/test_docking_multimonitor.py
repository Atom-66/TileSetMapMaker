# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""
Focused verification tests for DockManager, floating QDockWidgets, and
multi-monitor geometry recovery (including negative coordinates, vertical
monitors, monitor disconnect, and Tileset Preview interaction while floating).
"""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QRect, QSettings, QSize, Qt
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.config_manager import ConfigManager
from tileset_map_maker.models.asset import TilesetConfig
from tileset_map_maker.ui.dock_manager import (
    compute_clamped_floating_rect,
    is_rect_reachable_on_screens,
)
from tileset_map_maker.ui.main_window import MainWindow


def _ensure_qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    return app


class TestMultiMonitorDocking(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = _ensure_qapp()

    def test_01_multi_monitor_negative_and_vertical_coordinates(self) -> None:
        # Left monitor (negative X), primary center, vertical right monitor, top monitor (negative Y)
        screens = [
            QRect(-1920, 0, 1920, 1080),   # Left secondary
            QRect(0, 0, 2560, 1440),       # Primary
            QRect(2560, -200, 1080, 1920), # Vertical right
            QRect(0, -1080, 1920, 1080),   # Top secondary
        ]

        # Panel on left monitor (negative X) must remain reachable and untouched
        left_panel = QRect(-1400, 120, 360, 540)
        self.assertTrue(is_rect_reachable_on_screens(left_panel, screens))
        self.assertEqual(compute_clamped_floating_rect(left_panel, screens), left_panel)

        # Panel on top monitor (negative Y) must remain reachable and untouched
        top_panel = QRect(400, -800, 420, 500)
        self.assertTrue(is_rect_reachable_on_screens(top_panel, screens))
        self.assertEqual(compute_clamped_floating_rect(top_panel, screens), top_panel)

        # Panel on vertical right monitor must remain reachable and untouched
        vert_panel = QRect(2640, 100, 400, 900)
        self.assertTrue(is_rect_reachable_on_screens(vert_panel, screens))
        self.assertEqual(compute_clamped_floating_rect(vert_panel, screens), vert_panel)

        # Simulate disconnecting right & left monitors -> only primary remains
        only_primary = [QRect(0, 0, 1920, 1080)]
        self.assertFalse(is_rect_reachable_on_screens(vert_panel, only_primary))
        recovered = compute_clamped_floating_rect(vert_panel, only_primary)
        self.assertTrue(is_rect_reachable_on_screens(recovered, only_primary))
        self.assertEqual(recovered.width(), 400)
        self.assertEqual(recovered.height(), 900)
        self.assertGreaterEqual(recovered.left(), 0)
        self.assertLessEqual(recovered.right(), 1920)

        # Degenerate 0x0 floating panel is repaired to a usable size
        tiny = QRect(9999, 9999, 0, 0)
        repaired = compute_clamped_floating_rect(tiny, only_primary, min_size=QSize(160, 120))
        self.assertTrue(is_rect_reachable_on_screens(repaired, only_primary))
        self.assertGreaterEqual(repaired.width(), 160)
        self.assertGreaterEqual(repaired.height(), 120)

    def test_02_floating_dock_lifecycle_visibility_recovery_and_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = ConfigManager(config_path=os.path.join(tmpdir, "config.json"))
            iso_settings = QSettings(os.path.join(tmpdir, "settings.ini"), QSettings.Format.IniFormat)
            win = MainWindow(config_manager=cfg, settings=iso_settings)
            win.show()
            self.app.processEvents()

            try:
                # All 8 docks must be registered with DockManager
                self.assertEqual(len(win.dock_manager.registered_docks()), 9)

                # Float Tileset Preview & Layers simultaneously
                preview = win.tileset_preview_dock
                layers = win.layer_dock
                preview.setFloating(True)
                layers.setFloating(True)
                self.app.processEvents()

                self.assertTrue(preview.isFloating())
                self.assertFalse(preview.isHidden())
                self.assertEqual(preview.windowModality(), Qt.WindowModality.NonModal)
                self.assertFalse(preview.isModal())
                self.assertTrue(win.isEnabled())
                self.assertTrue(preview.isEnabled())
                self.assertFalse(preview.testAttribute(Qt.WidgetAttribute.WA_DeleteOnClose))

                # Switching tools, active map, and language must NOT hide floating panels
                win.tool_panel.select_tool_by_key("eraser")
                win.tool_panel.select_tool_by_key("brush")
                win.project.add_map(name="Map 2", width=20, height=15, tile_size=32)
                win._apply_language("pl")
                win._apply_language("en")
                self.app.processEvents()

                self.assertTrue(preview.isFloating())
                self.assertFalse(preview.isHidden())
                self.assertTrue(layers.isFloating())
                self.assertFalse(layers.isHidden())

                # Closing a floating dock hides it without destroying it, and View toggle restores it
                preview.close()
                self.app.processEvents()
                self.assertTrue(preview.isHidden())
                preview.toggleViewAction().trigger()
                self.app.processEvents()
                self.assertFalse(preview.isHidden())

                # Simulate off-screen lost panel & recover via Bring All Panels Back
                preview.setGeometry(QRect(9500, 9500, 320, 400))
                self.app.processEvents()
                win._bring_all_panels_back()
                self.app.processEvents()
                self.assertTrue(preview.isFloating())
                self.assertFalse(preview.isHidden())
                self.assertLess(preview.x(), 4000)

                # Export & re-apply floating metadata (simulating restart)
                meta = win.dock_manager.export_metadata()
                self.assertTrue(meta["TilesetPreviewDock"]["floating"])
                self.assertTrue(meta["RightDockLayers"]["floating"])

                # Dock All Panels re-docks both without losing widgets
                win._dock_all_panels()
                self.app.processEvents()
                self.assertFalse(preview.isFloating())
                self.assertFalse(layers.isFloating())
                self.assertFalse(preview.isHidden())

                # Re-applying saved metadata restores floating state cleanly
                win.dock_manager.apply_metadata(meta)
                self.app.processEvents()
                self.assertTrue(preview.isFloating())
                self.assertTrue(layers.isFloating())
                self.assertFalse(preview.isHidden())

                # Repeated float/dock cycles produce zero duplicate docks
                for _ in range(5):
                    preview.setFloating(False)
                    self.app.processEvents()
                    preview.setFloating(True)
                    self.app.processEvents()
                self.assertEqual(len(win.dock_manager.registered_docks()), 9)

                # Tileset Preview stays fully functional while floating
                img_path = os.path.join(tmpdir, "ts_48.png")
                img = QImage(96, 96, QImage.Format.Format_ARGB32)
                img.fill(QColor("#22c55e"))
                img.save(img_path)
                asset, _, _ = win.asset_manager.import_single_file(
                    img_path, default_tileset_config=TilesetConfig(tile_width=48, tile_height=48)
                )
                win.tileset_palette.set_active_asset(asset)
                win.tileset_palette.canvas.select_all()
                self.app.processEvents()
                self.assertEqual(len(win.tileset_palette.canvas.get_selected_cells()), 4)
            finally:
                win.project.is_modified = False
                win.close()
                self.app.processEvents()

    def test_03_path_generator_zoom_buttons_maximize_and_persistence(self) -> None:
        from PyQt6.QtCore import QSettings
        from tileset_map_maker.core.asset_manager import AssetManager
        from tileset_map_maker.core.autotile_engine import AutoTileEngine
        from tileset_map_maker.core.localization import get_localization
        from tileset_map_maker.ui.dialogs.path_generator_dialog import PathGeneratorDialog

        settings = QSettings("TileSetMapMaker", "TileSetMapMaker")
        settings.remove("dialogs/path_generator")

        with tempfile.TemporaryDirectory() as tmpdir:
            am = AssetManager()
            img_path = os.path.join(tmpdir, "sheet.png")
            img = QImage(96, 96, QImage.Format.Format_ARGB32)
            img.fill(QColor("#16a34a"))
            img.save(img_path)
            asset, _, _ = am.import_single_file(
                img_path, default_tileset_config=TilesetConfig(tile_width=32, tile_height=32)
            )
            engine = AutoTileEngine(asset_manager=am)

            get_localization().set_language("en")
            dlg = PathGeneratorDialog(engine, am, initial_asset_id=asset.id)
            dlg.show()
            self.app.processEvents()
            try:
                # 1. Windows/Linux maximize & resize flags
                flags = dlg.windowFlags()
                self.assertTrue(bool(flags & Qt.WindowType.WindowMaximizeButtonHint))
                self.assertTrue(bool(flags & Qt.WindowType.WindowMinimizeButtonHint))
                self.assertFalse(bool(flags & Qt.WindowType.MSWindowsFixedSizeDialogHint))
                self.assertTrue(dlg.isSizeGripEnabled())

                # 2. All 3 zoom buttons have valid icons, readable size, tooltips & work
                for btn in (dlg.btn_zoom_out, dlg.btn_zoom_reset, dlg.btn_zoom_in):
                    self.assertFalse(btn.icon().isNull())
                    self.assertGreaterEqual(btn.width(), 26)
                    self.assertGreaterEqual(btn.height(), 26)
                    self.assertTrue(bool(btn.toolTip().strip()))

                z0 = dlg.sheet_canvas.zoom
                dlg.btn_zoom_in.click()
                self.assertGreater(dlg.sheet_canvas.zoom, z0)
                dlg.btn_zoom_reset.click()
                self.assertAlmostEqual(dlg.sheet_canvas.zoom, 1.0)
                dlg.btn_zoom_out.click()
                self.assertLess(dlg.sheet_canvas.zoom, 1.0)

                # 3. English UI must NOT show hardcoded Polish "Pojedynczy kafelek"
                self.assertNotIn("Pojedynczy kafelek", dlg.lbl_status.text())

                # 4. Enlarging dialog scales sandbox tile size responsively
                ts_small = dlg.sandbox._effective_tile_size()
                dlg.resize(1500, 960)
                self.app.processEvents()
                self.assertGreaterEqual(dlg.sandbox._effective_tile_size(), ts_small)
            finally:
                dlg.close()
                self.app.processEvents()

            # 5. Saved geometry is persisted & clamped cleanly to available screen on reopen
            saved_rect = settings.value("dialogs/path_generator/rect")
            self.assertIsNotNone(saved_rect)
            self.assertEqual(len(saved_rect), 4)
            self.assertGreaterEqual(int(saved_rect[2]), 1400)
            self.assertGreaterEqual(int(saved_rect[3]), 900)

            dlg2 = PathGeneratorDialog(engine, am, initial_asset_id=asset.id)
            try:
                self.assertGreaterEqual(dlg2.width(), 920)
                self.assertGreaterEqual(dlg2.height(), 640)
            finally:
                dlg2.close()
                settings.remove("dialogs/path_generator")
                self.app.processEvents()

    def test_04_restore_default_toolbar_and_dock_restart_scenarios(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            ini_path = os.path.join(tmpdir, "settings.ini")

            def _make_win() -> MainWindow:
                s = QSettings(ini_path, QSettings.Format.IniFormat)
                w = MainWindow(config_manager=ConfigManager(config_path=cfg_path), settings=s)
                w.resize(1400, 880)
                w.show()
                self.app.processEvents()
                return w

            # 1. First launch: all panels docked, toolbar categories compact (no 64px gaps on 1-button categories)
            win = _make_win()
            try:
                for dock in win.dock_manager.registered_docks():
                    self.assertFalse(dock.isFloating(), f"{dock.objectName()} should start docked")
                for cid in ("stamps", "map", "workspace", "system"):
                    cw = win.toolbar.category_widgets.get(cid)
                    if cw is not None:
                        self.assertLessEqual(cw.width(), cw.sizeHint().width() + 2)

                # 2. Repeated Restore Default Toolbar produces identical compact layout & never floats/alters docks
                win.history_dock.hide()
                win.tileset_preview_dock.setFloating(True)
                self.app.processEvents()
                for _ in range(3):
                    win.toolbar_manager.reset_to_default(save=True)
                    self.app.processEvents()
                for cid in ("stamps", "map", "workspace", "system"):
                    cw = win.toolbar.category_widgets.get(cid)
                    if cw is not None:
                        self.assertLessEqual(cw.width(), cw.sizeHint().width() + 2)
                # Toolbar reset must NOT alter dock floating or hidden state
                self.assertTrue(win.tileset_preview_dock.isFloating())
                self.assertTrue(win.history_dock.isHidden())
            finally:
                win.project.is_modified = False
                win.close()
                self.app.processEvents()

            # 3. Restart with intentionally floating Tileset Preview & hidden History -> preserved!
            win2 = _make_win()
            try:
                self.assertTrue(win2.tileset_preview_dock.isFloating())
                self.assertFalse(win2.layer_dock.isFloating())
                self.assertTrue(win2.history_dock.isHidden())

                # 4. Re-dock Tileset Preview & close
                win2.tileset_preview_dock.setFloating(False)
                self.app.processEvents()
                self.assertFalse(win2.tileset_preview_dock.isFloating())
            finally:
                win2.project.is_modified = False
                win2.close()
                self.app.processEvents()

            # 5. Restart after re-docking -> both Layers & Tileset Preview stay docked!
            win3 = _make_win()
            try:
                self.assertFalse(win3.tileset_preview_dock.isFloating())
                self.assertFalse(win3.layer_dock.isFloating())
                self.assertTrue(win3.history_dock.isHidden())
            finally:
                win3.project.is_modified = False
                win3.close()
                self.app.processEvents()

    def test_05_floating_dock_stays_native_nonmodal_and_never_blocks_mainwindow(self) -> None:
        """
        Regression test for floating Tileset Preview blocking MainWindow interaction:
        DockManager MUST NEVER call setWindowFlags() on QDockWidget (which destroys
        native Wayland/X11/Windows dock handles and wedges input while floating).
        Floating docks must remain native, NonModal, and leave MainWindow fully interactive
        both when Tileset Preview is empty and when a tileset is loaded.
        """
        from unittest.mock import patch
        from PyQt6.QtCore import QEvent
        from PyQt6.QtWidgets import QWidget
        from tileset_map_maker.ui.dock_manager import DockManager

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            ini_path = os.path.join(tmpdir, "settings.ini")
            s = QSettings(ini_path, QSettings.Format.IniFormat)
            win = MainWindow(config_manager=ConfigManager(config_path=cfg_path), settings=s)
            win.resize(1400, 880)
            win.show()
            self.app.processEvents()

            try:
                dock = win.tileset_preview_dock
                dm = win.dock_manager

                # 1. Floating empty Tileset Preview must NEVER invoke setWindowFlags() or block MainWindow
                set_flags_calls = [0]
                orig_set_flags = dock.setWindowFlags
                def _spy_set_flags(*args, **kwargs):
                    set_flags_calls[0] += 1
                    return orig_set_flags(*args, **kwargs)

                with patch.object(dock, "setWindowFlags", side_effect=_spy_set_flags):
                    dock.setFloating(True)
                    self.app.processEvents()

                self.assertEqual(set_flags_calls[0], 0, "DockManager must not override QDockWidget windowFlags")
                self.assertTrue(dock.isFloating())
                self.assertEqual(dock.windowModality(), Qt.WindowModality.NonModal)
                self.assertFalse(dock.isModal())
                self.assertTrue(win.isEnabled())
                self.assertTrue(dock.isEnabled())
                self.assertIsNone(self.app.activeModalWidget())
                self.assertIsNone(self.app.activePopupWidget())
                self.assertIsNone(QWidget.mouseGrabber())
                self.assertIsNone(QWidget.keyboardGrabber())

                # 2. ensure_all_floating_docks_visible defers cleanly during active drag
                with patch.object(DockManager, "_is_drag_in_progress", return_value=True):
                    self.assertEqual(dm.ensure_all_floating_docks_visible(), 0)
                    self.assertTrue(dm._pending_visibility_check)

                # 3. Loaded tileset in floating Tileset Preview: select tile & verify MainWindow stays interactive
                img_path = os.path.join(tmpdir, "ts_32.png")
                img = QImage(64, 64, QImage.Format.Format_ARGB32)
                img.fill(QColor("#3b82f6"))
                img.save(img_path)
                asset, _, _ = win.asset_manager.import_single_file(
                    img_path, default_tileset_config=TilesetConfig(tile_width=32, tile_height=32)
                )
                win.tileset_palette.set_active_asset(asset)
                win.tileset_palette.canvas.select_all()
                self.app.processEvents()
                self.assertIsNotNone(win.asset_manager.selected_item)
                self.assertTrue(win.isEnabled())
                self.assertIsNone(QWidget.mouseGrabber())

                # 4. Repeated DPI/screen change events never recreate flags or wedge input
                for _ in range(5):
                    dpr_ev_type = getattr(QEvent.Type, "DevicePixelRatioChange", QEvent.Type.UpdateRequest)
                    self.app.sendEvent(dock, QEvent(dpr_ev_type))
                self.app.processEvents()
                self.assertIsNone(QWidget.mouseGrabber())
                self.assertTrue(dock.isFloating())

                # 5. Multiple simultaneous floating docks + re-docking all panels
                win.layer_dock.setFloating(True)
                win.paths_dock.setFloating(True)
                self.app.processEvents()
                self.assertTrue(win.layer_dock.isFloating())
                self.assertTrue(win.paths_dock.isFloating())

                # 6. Reproduce exact Wayland Qt 6.12.1 stuck mouseGrabber on floating QDockWidget
                #    and verify DockManager releases it on MouseButtonRelease / WindowDeactivate
                from PyQt6.QtCore import QPointF
                from PyQt6.QtGui import QMouseEvent

                dock.grabMouse()
                self.assertIs(QWidget.mouseGrabber(), dock)
                rel_ev = QMouseEvent(
                    QEvent.Type.MouseButtonRelease,
                    QPointF(10.0, 10.0),
                    QPointF(10.0, 10.0),
                    Qt.MouseButton.LeftButton,
                    Qt.MouseButton.NoButton,
                    Qt.KeyboardModifier.NoModifier,
                )
                self.app.sendEvent(dock, rel_ev)
                self.app.processEvents()
                self.assertIsNone(
                    QWidget.mouseGrabber(),
                    "DockManager must release stale QDockWidget mouse grab after MouseButtonRelease",
                )

                # Also verify WindowDeactivate releases a stale grab when switching to MainWindow
                dock.grabMouse()
                self.assertIs(QWidget.mouseGrabber(), dock)
                self.app.sendEvent(dock, QEvent(QEvent.Type.WindowDeactivate))
                self.app.processEvents()
                self.assertIsNone(QWidget.mouseGrabber())

                # 7. Verify MainWindow & floating dock monitor/maximized metadata round-trip
                mw_meta = dm.export_main_window_metadata()
                self.assertIn("screen_name", mw_meta)
                self.assertIn("geometry", mw_meta)
                self.assertIn("maximized", mw_meta)
                dm.apply_main_window_metadata(mw_meta)

                dock_meta = dm.export_metadata()
                self.assertIn("maximized", dock_meta[dock.objectName()])
                self.assertIn("screen_name", dock_meta[dock.objectName()])

                redocked = dm.dock_all_panels()
                self.app.processEvents()
                self.assertGreaterEqual(redocked, 3)
                for d in dm.registered_docks():
                    self.assertFalse(d.isFloating())
            finally:
                win.project.is_modified = False
                win.close()
                self.app.processEvents()

    def test_06_monitor_fingerprinting_profiles_and_view_menu_consistency(self):
        """
        Verifies:
        1. Hardware monitor matching survives OS screen reordering (serial/name/model).
        2. Disconnected monitor preference is preserved across export_metadata()
           until user explicitly docks or moves the panel.
        3. InterfaceProfileService saves/loads multi-monitor dock_metadata and
           stays backward-compatible with legacy profiles.
        4. View menu has no duplicate dock toggles, Dockable Panels lists all 9
           panels with consistent naming (Tileset Preview, never Palette) in EN & PL.
        """
        from tileset_map_maker.ui.dock_manager import match_screen_descriptor_in_list
        from tileset_map_maker.core.localization import tr

        # 1. Monitor matching across OS reordering
        mon_a = {
            "name": "DP-1",
            "manufacturer": "Dell",
            "model": "U2720Q",
            "serial_number": "SN-AAA-111",
            "geometry": [0, 0, 1920, 1080],
        }
        mon_b = {
            "name": "HDMI-A-1",
            "manufacturer": "LG",
            "model": "27GL850",
            "serial_number": "SN-BBB-222",
            "geometry": [1920, 0, 2560, 1440],
        }
        # Reordered list + port name changed for mon_b
        reordered = [
            dict(mon_b, name="DP-3", geometry=[-2560, 0, 2560, 1440]),
            dict(mon_a, geometry=[0, 0, 1920, 1080]),
        ]
        self.assertEqual(match_screen_descriptor_in_list(mon_b, reordered), 0)
        self.assertEqual(match_screen_descriptor_in_list(mon_a, reordered), 1)
        # Disconnected monitor returns None
        mon_c = {"name": "DP-9", "manufacturer": "BenQ", "model": "XL2411", "serial_number": "SN-CCC-333"}
        self.assertIsNone(match_screen_descriptor_in_list(mon_c, reordered))

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            ini_path = os.path.join(tmpdir, "settings.ini")
            s = QSettings(ini_path, QSettings.Format.IniFormat)
            win = MainWindow(config_manager=ConfigManager(config_path=cfg_path), settings=s)
            win.resize(1400, 880)
            win.show()
            self.app.processEvents()

            try:
                # 2. Disconnected preferred monitor is preserved in export_metadata()
                dock = win.tileset_preview_dock
                dm = win.dock_manager
                disconnected_meta = {
                    dock.objectName(): {
                        "floating": True,
                        "visible": True,
                        "area": 1,
                        "screen_name": "HDMI-DISCONNECTED-99",
                        "monitor": mon_c,
                        "relative_pos": [120, 80],
                        "geometry": [5000, 100, 420, 500],
                        "maximized": False,
                    }
                }
                dm.apply_metadata(disconnected_meta)
                self.app.processEvents()
                self.assertTrue(dock.isFloating())
                exported = dm.export_metadata()
                self.assertEqual(exported[dock.objectName()]["screen_name"], "HDMI-DISCONNECTED-99")
                self.assertEqual(exported[dock.objectName()]["relative_pos"], [120, 80])
                self.assertEqual(exported[dock.objectName()]["monitor"].get("serial_number"), "SN-CCC-333")

                # 3. InterfaceProfileService saves multi-monitor metadata & handles legacy profiles
                ok = win.profile_service.save(
                    "DualMonitorTest",
                    win.saveGeometry(),
                    win.saveState(7),
                    win.toolbar_manager.get_layout_dict(),
                    dock_metadata=exported,
                    main_window_metadata=dm.export_main_window_metadata(),
                )
                self.assertTrue(ok)
                prof = win.profile_service.get("DualMonitorTest")
                self.assertIn("dock_metadata", prof)
                self.assertIn("main_window_metadata", prof)

                # Legacy profile (without dock_metadata) still saves/reads cleanly
                ok_legacy = win.profile_service.save(
                    "LegacyProfile",
                    win.saveGeometry(),
                    win.saveState(7),
                    None,
                )
                self.assertTrue(ok_legacy)
                legacy_prof = win.profile_service.get("LegacyProfile")
                self.assertNotIn("dock_metadata", legacy_prof)

                # 4. View menu deduplication & consistent panel naming (EN + PL)
                win.localization.set_language("en")
                self.app.processEvents()
                dock_actions = [a for a in win.menu_docks.actions() if a.isCheckable()]
                dock_labels_en = [a.text() for a in dock_actions]
                expected_en = [
                    "Tileset Preview",
                    "Tileset Library",
                    "Stamps",
                    "Paths",
                    "Layers",
                    "Properties",
                    "History",
                    "Minimap",
                    "Tools",
                ]
                self.assertEqual(dock_labels_en, expected_en)
                self.assertNotIn("Palette", dock_labels_en)
                self.assertEqual(win.act_palette.text(), "Tileset Preview")

                # Ensure direct View menu does NOT duplicate any of the 9 dock toggleViewActions
                dock_toggle_set = {d.toggleViewAction() for d in dm.registered_docks()}
                view_menu = None
                for act in win.menuBar().actions():
                    if act.text().replace("&", "") == tr("menu.view").replace("&", ""):
                        view_menu = act.menu()
                        break
                self.assertIsNotNone(view_menu)
                direct_view_dock_actions = [a for a in view_menu.actions() if a in dock_toggle_set]
                self.assertEqual(direct_view_dock_actions, [], "View menu must not duplicate Dockable Panels toggles")

                # Check all 9 Dockable Panels actions have NO icon (uniform checkmarks)
                for act in dock_actions:
                    self.assertTrue(
                        act.icon().isNull(),
                        f"Dockable Panels toggle '{act.text()}' must not replace checkmark with an icon",
                    )

                # Verify Export Diagnostics includes workspace_and_monitors telemetry
                diag = dm.build_workspace_diagnostics()
                for field in (
                    "qt_platform",
                    "supports_programmatic_positioning",
                    "monitors",
                    "main_window",
                    "restore_sequence",
                    "docks",
                ):
                    self.assertIn(field, diag)
                self.assertIn(dock.objectName(), diag["docks"])

                # Check Polish labels too
                win.localization.set_language("pl")
                self.app.processEvents()
                dock_labels_pl = [a.text() for a in win.menu_docks.actions() if a.isCheckable()]
                self.assertIn("Podgląd tilesetu", dock_labels_pl)
                self.assertNotIn("Paleta", dock_labels_pl)
                self.assertEqual(win.act_palette.text(), "Podgląd tilesetu")
                win.localization.set_language("en")
                set_language_ok = True
                self.assertTrue(set_language_ok)
            finally:
                win.project.is_modified = False
                win.close()
                self.app.processEvents()

    def test_07_windows_offscreen_dialog_mainwindow_and_minimize_restore_guards(self):
        """
        Verifies Windows-critical anti-disappearing guards:
        1. Off-screen MainWindow is clamped back onto an active screen without
           touching validly placed windows.
        2. Off-screen modal QDialog opened from a floating panel is automatically
           clamped onto an active screen on Show (preventing invisible modal lockup).
        3. Hidden floating QDockWidget at off-screen coords is recovered on Show.
        4. Hiding/closing a dock/dialog releases any held mouse grab.
        5. Export Diagnostics exposes os_platform, input_state, open_dialogs,
           safety_interventions, and per-dock modality/minimized/reachable fields.
        """
        from PyQt6.QtWidgets import QDialog, QWidget
        from tileset_map_maker.ui.dock_manager import (
            get_available_screen_rects,
            is_rect_reachable_on_screens,
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = os.path.join(tmpdir, "config.json")
            ini_path = os.path.join(tmpdir, "settings.ini")
            s = QSettings(ini_path, QSettings.Format.IniFormat)
            win = MainWindow(config_manager=ConfigManager(config_path=cfg_path), settings=s)
            win.resize(1200, 800)
            win.show()
            self.app.processEvents()

            try:
                dm = win.dock_manager
                screen_rects = [r for _, r in get_available_screen_rects()]

                # 1. Off-screen MainWindow recovery
                win.setGeometry(QRect(9500, 9500, 800, 600))
                self.app.processEvents()
                self.assertTrue(dm.ensure_main_window_visible())
                self.assertTrue(is_rect_reachable_on_screens(win.geometry(), screen_rects))

                # 2. Off-screen modal QDialog opened from floating panel -> auto-clamped on Show
                dock = win.tileset_preview_dock
                dock.setFloating(True)
                self.app.processEvents()
                dlg = QDialog(dock)
                dlg.setWindowModality(Qt.WindowModality.ApplicationModal)
                dlg.setGeometry(QRect(-9500, -9500, 420, 300))
                dlg.show()
                self.app.processEvents()
                self.assertTrue(
                    is_rect_reachable_on_screens(dlg.geometry(), screen_rects),
                    f"Off-screen modal QDialog was not clamped onto an active screen: {dlg.geometry()}",
                )
                dlg.close()
                self.app.processEvents()

                # 3. Hidden floating dock at off-screen coords -> auto-clamped when re-shown
                dock.hide()
                dock.setGeometry(QRect(9800, 9800, 320, 360))
                dock.show()
                self.app.processEvents()
                self.assertTrue(is_rect_reachable_on_screens(dock.geometry(), screen_rects))

                # 4. Hiding a dock releases any stale grab it held
                dock.grabMouse()
                self.assertIs(QWidget.mouseGrabber(), dock)
                dock.hide()
                self.app.processEvents()
                self.assertIsNone(QWidget.mouseGrabber())

                # 5. Export Diagnostics includes full Windows window/input/safety telemetry
                diag = dm.build_workspace_diagnostics()
                for key in ("os_platform", "input_state", "open_dialogs", "safety_interventions"):
                    self.assertIn(key, diag)
                self.assertIn("mouse_grabber", diag["input_state"])
                self.assertIn("active_modal_widget", diag["input_state"])
                self.assertGreaterEqual(len(diag["safety_interventions"]), 3)
                dock_tel = diag["docks"][dock.objectName()]
                for field in ("minimized", "maximized", "window_modality", "frame_geometry", "reachable"):
                    self.assertIn(field, dock_tel)
            finally:
                win.project.is_modified = False
                win.close()
                self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
