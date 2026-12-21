import os
import tempfile
import unittest
from unittest.mock import patch

from PyQt6.QtWidgets import (
    QApplication,
    QToolBar,
    QToolButton,
    QPushButton,
    QFileDialog,
    QMessageBox,
    QInputDialog,
    QDialog,
)
from PyQt6.QtCore import Qt, QPoint, QPointF, QEvent
from PyQt6.QtGui import QAction, QMouseEvent, QColor

from tileset_map_maker.core.config_manager import ConfigManager
from tileset_map_maker.ui.main_window import MainWindow, LAYOUT_VERSION
from tileset_map_maker.ui.toolbar_manager import (
    ToolbarManager,
    CustomizableToolBar,
    ToolbarItemDragFilter,
    TOOLBAR_LAYOUT_VERSION,
)
from tileset_map_maker.models.project import Project


class TestAuditToolbarAndControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.config_path = os.path.join(self.temp_dir, "test_config.json")
        self.config_manager = ConfigManager(config_path=self.config_path)

    def tearDown(self):
        import shutil
        if os.path.exists(self.temp_dir):
            shutil.rmtree(self.temp_dir)

    def test_01_persistence_and_restart_restoration(self):
        """1. Modyfikacja kolejności przycisków i kategorii, zapis i wierne odtworzenie po restarcie."""
        main_tb = CustomizableToolBar("Main", toolbar_id="main")
        manager = ToolbarManager(main_tb, self.config_manager)

        # Reorder items
        manager.move_item("export", "project", 0)
        manager.move_item("save", "history", 1)
        manager.move_category("system", 0)
        manager.move_category("paths", 1)

        manager.save_layout()

        # Simulate restart: create brand new manager loading from same config file
        main_tb2 = CustomizableToolBar("Main2", toolbar_id="main")
        manager2 = ToolbarManager(main_tb2, self.config_manager)
        manager2.load_layout()

        # Verify exact restoration
        self.assertEqual(manager2.categories["project"].item_ids[0], "export")
        self.assertIn("save", manager2.categories["history"].item_ids)
        self.assertEqual(manager2.categories["system"].toolbar_id, "main")
        self.assertEqual(manager2.categories["paths"].toolbar_id, "main")
        self.assertEqual(manager2.category_order[0], "system")
        self.assertEqual(manager2.category_order[1], "paths")

    def test_02_migration_and_deduplication(self):
        """2. Odporność na uszkodzone dane, duplikaty przycisków w JSON i migracja z 2 pasków do 1."""
        main_tb = CustomizableToolBar("Main", toolbar_id="main")
        manager = ToolbarManager(main_tb, self.config_manager)

        corrupt_layout = {
            "secondary_toolbar_visible": True,
            "categories": [
                {"id": "project", "toolbar_id": "main", "visible": True, "items": ["new", "export", "obsolete_btn"]},
                {"id": "history", "toolbar_id": "secondary", "visible": True, "items": ["export", "undo", "redo"]},
            ]
        }

        manager.apply_layout(corrupt_layout)

        self.assertIn("export", manager.categories["project"].item_ids)
        self.assertNotIn("export", manager.categories["history"].item_ids)
        self.assertNotIn("obsolete_btn", manager.categories["project"].item_ids)
        self.assertIn("save", manager.categories["project"].item_ids)
        self.assertEqual(manager.categories["history"].toolbar_id, "main")

        saved_dict = manager.get_layout_dict()
        self.assertEqual(saved_dict.get("version"), TOOLBAR_LAYOUT_VERSION)

    def test_03_no_drag_filter_leak(self):
        """3. Brak wycieków filtrów zdarzeń przy wielokrotnym przebudowywaniu paska."""
        main_tb = CustomizableToolBar("Main", toolbar_id="main")
        manager = ToolbarManager(main_tb, self.config_manager)

        test_widget = QPushButton("Custom Widget")
        manager.register_item("custom_item", "Custom", "brush", widget=test_widget)

        for _ in range(5):
            manager.build_toolbar()

        filters = [c for c in test_widget.children() if isinstance(c, ToolbarItemDragFilter)]
        self.assertEqual(len(filters), 1)

    def test_04_drag_finished_safety_on_deleted_button(self):
        """4. Bezpieczeństwo on_drag_finished przy przeciąganiu przycisków QAction."""
        main_tb = CustomizableToolBar("Main", toolbar_id="main")
        manager = ToolbarManager(main_tb, self.config_manager)
        manager.set_edit_mode(True)

        act = QAction("Action", main_tb)
        manager.register_item("test_action", "Action", "project", action=act)
        manager.build_toolbar()

        btn = manager.items["test_action"].button
        self.assertIsNotNone(btn)

        manager.on_item_drag_started("test_action", btn)
        manager.move_item("test_action", "project", 0)

        try:
            manager.on_drag_finished()
        except RuntimeError as e:
            self.fail(f"on_drag_finished threw RuntimeError: {e}")

    def test_05_single_unified_toolbar_in_mainwindow(self):
        """5. MainWindow posiada jeden wspólny toolbar zawierający wszystkie kategorie."""
        with patch.object(QFileDialog, "getOpenFileName", return_value=("", "")), \
             patch.object(QFileDialog, "getSaveFileName", return_value=("", "")), \
             patch.object(QDialog, "exec", return_value=QDialog.DialogCode.Rejected):
            win = MainWindow(config_manager=self.config_manager)
            win.show()
            self.assertFalse(hasattr(win, "secondary_toolbar"))
            visible_main_categories = sum(
                category.visible and category.toolbar_id == "main"
                for category in win.toolbar_manager.categories.values()
            )
            self.assertEqual(
                len(win.toolbar.category_widgets),
                visible_main_categories,
            )
            win.close()

    def test_06_toggle_buttons_highlight_persistence(self):
        """6. Zachowanie podświetlenia przycisków przełączników przy zmianach układu."""
        with patch.object(QFileDialog, "getOpenFileName", return_value=("", "")), \
             patch.object(QFileDialog, "getSaveFileName", return_value=("", "")), \
             patch.object(QDialog, "exec", return_value=QDialog.DialogCode.Rejected):
            win = MainWindow(config_manager=self.config_manager)
            win.show()
            bar = win.brush_options

            # Activate Variants and Flip Horizontal
            bar.chk_variants.setChecked(True)
            bar.chk_flip_h.setChecked(True)
            self.assertTrue(bar.chk_variants.isChecked())
            self.assertTrue(bar.chk_flip_h.isChecked())

            # Move Variants to project category
            win.toolbar_manager.move_item("variants_toggle", "project", 0)

            # Verify it is still active and checked
            self.assertTrue(bar.chk_variants.isChecked())
            self.assertTrue(bar.settings.random_variant)

            # Grab widget to verify visual tile-green color (sample background pixel away from white text glyphs)
            pix = bar.chk_variants.grab()
            img = pix.toImage()
            col = img.pixelColor(4, bar.chk_variants.height() // 2)
            self.assertGreater(col.green(), 110)
            self.assertGreater(col.green(), col.red() + 40)
            self.assertGreater(col.green(), col.blue() + 40)
            win.close()


if __name__ == "__main__":
    unittest.main()
