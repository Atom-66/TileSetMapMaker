import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from typing import Optional, get_type_hints

from PIL import Image
from PyQt6.QtCore import QPoint
from PyQt6.QtWidgets import QApplication, QLabel, QScrollArea, QSpinBox, QVBoxLayout, QWidget, QWidgetAction

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.project_io import ProjectIO
from tileset_map_maker.models.asset import Asset, AssetType
from tileset_map_maker.models.layer import MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui.main_window import MainWindow
from tileset_map_maker.ui.widgets.context_tool_bar import ContextToolBar
from tileset_map_maker.version import APP_VERSION


APP = QApplication.instance() or QApplication([])
ROOT = os.path.dirname(os.path.dirname(__file__))


class TestPhase10Release(unittest.TestCase):
    def test_stamp_paint_item_type_annotation_is_resolvable(self):
        hints = get_type_hints(MainWindow._get_current_stamp_paint_item)
        self.assertEqual(hints["return"], Optional[MapItem])

    def test_path_activation_item_type_annotation_is_resolvable(self):
        hints = get_type_hints(MainWindow._on_path_activated_from_panel)
        self.assertIn("autotile", hints)

    def test_smoke_test_starts_without_network_or_assets(self):
        environment = dict(os.environ)
        environment.update(
            {
                "QT_QPA_PLATFORM": "offscreen",
                "TILESET_CONFIG_DIR": os.path.join(
                    tempfile.gettempdir(), "tmm-smoke-config"
                ),
            }
        )
        completed = subprocess.run(
            [sys.executable, "run_app.py", "--smoke-test"],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(
            completed.returncode,
            0,
            completed.stdout + completed.stderr,
        )

    def test_corrupt_png_is_reported_without_crash(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "broken.png")
            with open(path, "wb") as handle:
                handle.write(b"not a png")
            manager = AssetManager()
            asset = Asset.__new__(Asset)
            asset.id = "broken"
            asset.name = "Broken"
            asset.file_path = path
            asset.asset_type = AssetType.TILESET
            manager.assets[asset.id] = asset
            self.assertIsNone(manager.get_pixmap(asset.id))
            self.assertIsNone(manager.get_image(asset.id))

    def test_corrupt_project_returns_diagnostic(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "broken.tmmap")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write('{"project":')
            self.assertIsNone(ProjectIO.load_project(path, AssetManager()))
            self.assertTrue(ProjectIO.get_last_error())

    def test_missing_asset_can_be_exported_only_after_validation_failure(self):
        project = Project()
        project.get_active_layer().set_tile(
            0, 0, MapItem("missing", 0, 0)
        )
        with tempfile.TemporaryDirectory() as directory:
            output = os.path.join(directory, "invalid.json")
            manager = AssetManager()
            self.assertFalse(
                ProjectIO.export_public_json(project, manager, output)
            )
            self.assertIn("missing", ProjectIO.get_last_error())
            self.assertFalse(os.path.exists(output))

    def test_multiple_save_load_cycles_preserve_data(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "cycles.tmmap")
            manager = AssetManager()
            project = Project(name="Cycles", map_width=8, map_height=6)
            project.get_active_layer().set_tile(
                3, 2, MapItem("asset", 3, 2)
            )
            for cycle in range(20):
                self.assertTrue(
                    ProjectIO.save_project(project, manager, path)
                )
                restored = ProjectIO.load_project(path, AssetManager())
                self.assertIsNotNone(restored)
                self.assertIsNotNone(
                    restored.get_active_layer().get_tile(3, 2)
                )
                project = restored
                manager = AssetManager()
            # v2 .tmmap is a ZIP container (manifest.json + embedded resources/),
            # not the legacy plain JSON file.
            self.assertTrue(zipfile.is_zipfile(path))
            with zipfile.ZipFile(path, "r") as archive:
                self.assertIn("manifest.json", archive.namelist())
                payload = json.loads(
                    archive.read("manifest.json").decode("utf-8")
                )
            self.assertEqual(payload["project"]["name"], "Cycles")
            self.assertTrue(os.path.exists(path + ".bak"))

    def test_repeated_window_resize_and_toolbar_cycles(self):
        window = MainWindow()
        for width, height in (
            (800, 600),
            (1200, 750),
            (500, 500),
            (1400, 850),
        ):
            window.resize(width, height)
            window.toolbar_manager.set_edit_mode(True)
            window.toolbar_manager.build_toolbar()
            window.toolbar_manager.set_edit_mode(False)
            APP.processEvents()
            self.assertEqual(window.width(), width)
            self.assertGreaterEqual(window.height(), height)
        window.close()

    def test_dragging_docks_repeatedly_keeps_widgets_valid(self):
        window = MainWindow()
        window.show()
        for _ in range(8):
            window.addDockWidget(
                window.dockWidgetArea(window.properties_dock),
                window.properties_dock,
            )
            window.tabifyDockWidget(
                window.layer_dock, window.properties_dock
            )
            APP.processEvents()
            self.assertIsNotNone(window.properties_dock.parentWidget())
        window.project.is_modified = False
        window.close()

    def test_visible_window_resizes_and_panel_controls_remain_reachable(self):
        window = MainWindow()
        window._reset_dock_layout()
        window.show()
        APP.processEvents()
        for language in ("en", "pl"):
            window.localization.set_language(language, persist=False)
            for _ in range(10):
                APP.processEvents()
            window.resize(500, 500)
            for _ in range(10):
                APP.processEvents()
            self.assertEqual(window.width(), 500)
            self.assertGreaterEqual(window.height(), 500)
            self.assertEqual(window.lbl_status_size.toolTip(), window.lbl_status_size.text())
        window.tileset_library_dock.raise_()
        APP.processEvents()
        scroll = window.tileset_library_dock.widget()
        self.assertIsInstance(scroll, QScrollArea)
        button = window.tileset_palette.btn_view_list
        scroll.ensureWidgetVisible(button, 0, 0)
        APP.processEvents()
        pos = button.mapTo(scroll.viewport(), QPoint(0, 0))
        self.assertTrue(scroll.viewport().rect().contains(pos))
        button.click()
        self.assertTrue(button.isChecked())
        for dock in window._collapsed_dock_buttons:
            dock.hide()
            APP.processEvents()
        self.assertEqual(window.width(), 500)
        self.assertGreaterEqual(window.height(), 500)
        for dock, restore in window._collapsed_dock_buttons.items():
            self.assertTrue(restore.isVisible())
            self.assertTrue(restore.toolTip())
            self.assertTrue(window.status_bar.rect().contains(
                restore.mapTo(window.status_bar, restore.rect().bottomRight())
            ))
            restore.click()
            APP.processEvents()
            self.assertFalse(dock.isHidden())
        window.resize(1400, 850)
        APP.processEvents()
        self.assertEqual(window.width(), 1400)
        self.assertGreaterEqual(window.height(), 850)
        window.localization.set_language("en", persist=False)
        window.project.is_modified = False
        window.close()

    def test_context_overflow_preserves_brush_size_control(self):
        container = QWidget()
        layout = QVBoxLayout(container)
        bar = ContextToolBar(container)
        layout.addWidget(bar)
        bar.set_tool_header("brush", "Brush")
        bar.add_widget(QLabel("Size"))
        spin = QSpinBox()
        spin.setRange(1, 16)
        spin.setValue(2)
        bar.add_widget(spin)
        container.resize(110, 60)
        container.show()
        bar.finalize_layout()
        APP.processEvents()
        self.assertTrue(spin.isHidden())
        actions = [a for a in bar._overflow_menu.actions() if isinstance(a, QWidgetAction)]
        self.assertEqual(len(actions), 1)
        proxy = actions[0].defaultWidget().findChild(QSpinBox)
        proxy.setValue(7)
        self.assertEqual(spin.value(), 7)
        spin.setValue(9)
        self.assertEqual(proxy.value(), 9)
        container.resize(600, 60)
        APP.processEvents()
        self.assertFalse(spin.isHidden())
        self.assertEqual(spin.value(), 9)
        container.close()

    def test_release_version_is_semantic(self):
        major, minor, patch = APP_VERSION.split(".")
        self.assertTrue(major.isdigit())
        self.assertTrue(minor.isdigit())
        self.assertTrue(patch.isdigit())


if __name__ == "__main__":
    unittest.main()
