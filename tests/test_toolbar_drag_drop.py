import os
import tempfile
import unittest
from PyQt6.QtCore import Qt, QPoint, QPointF, QEvent
from PyQt6.QtGui import QAction, QMouseEvent
from PyQt6.QtWidgets import QApplication, QWidget

from tileset_map_maker.core.config_manager import ConfigManager
from tileset_map_maker.ui.toolbar_manager import (
    ToolbarManager,
    CustomizableToolBar,
    ToolbarItemDef,
    ToolbarCategoryDef,
    ToolbarEditModeBanner,
    ToolbarItemDragFilter,
    CategoryGripWidget,
)
from tileset_map_maker.ui.main_window import MainWindow

app = QApplication.instance()
if app is None:
    app = QApplication([])


class TestToolbarDragDrop(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.cfg_path = os.path.join(self.tmp_dir.name, "test_drag_drop_config.json")
        self.config_manager = ConfigManager(custom_config_path=self.cfg_path)

        self.main_toolbar = CustomizableToolBar("Main", toolbar_id="main")
        self.manager = ToolbarManager(self.main_toolbar, self.config_manager)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_01_move_item_last_to_first(self):
        """1. Przeniesienie ostatniego przycisku na pierwszą pozycję."""
        project_cat = self.manager.categories["project"]
        initial_items = list(project_cat.item_ids)
        last_item = initial_items[-1]

        self.manager.move_item(last_item, "project", 0)

        self.assertEqual(project_cat.item_ids, [last_item, *initial_items[:-1]])
        self.assertEqual(self.manager.items[last_item].category_id, "project")

    def test_02_move_item_insert_between_two_existing(self):
        """2. Wstawienie ostatniego przycisku między dwa istniejące."""
        project_cat = self.manager.categories["project"]
        initial_items = list(project_cat.item_ids)
        last_item = initial_items[-1]

        self.manager.move_item(last_item, "project", 1)

        self.assertEqual(
            project_cat.item_ids,
            [initial_items[0], last_item, *initial_items[1:-1]],
        )

    def test_03_move_item_first_to_last(self):
        """3. Przeniesienie pierwszego przycisku na koniec."""
        project_cat = self.manager.categories["project"]
        initial_items = list(project_cat.item_ids)
        first_item = initial_items[0]

        self.manager.move_item(first_item, "project", len(initial_items))

        self.assertEqual(project_cat.item_ids, [*initial_items[1:], first_item])

    def test_04_move_items_multiple_in_sequence(self):
        """4. Przenoszenie kilku różnych przycisków pod rząd."""
        project_cat = self.manager.categories["project"]
        initial_items = list(project_cat.item_ids)
        expected = ["save", *[item for item in initial_items if item != "save"]]

        self.manager.move_item("save", "project", 0)
        self.assertEqual(project_cat.item_ids, expected)

        expected.remove("open")
        expected.insert(1, "open")
        self.manager.move_item("open", "project", 1)
        self.assertEqual(project_cat.item_ids, expected)

        expected.remove("save")
        expected.append("save")
        self.manager.move_item("save", "project", len(expected))
        self.assertEqual(project_cat.item_ids, expected)

    def test_05_move_item_between_categories_on_unified_toolbar(self):
        """5. Przenoszenie przycisku między kategoriami wspólnego paska."""
        proj_cat = self.manager.categories["project"]
        hist_cat = self.manager.categories["history"]
        paths_cat = self.manager.categories["paths"]

        self.assertIn("undo", hist_cat.item_ids)
        self.assertEqual(hist_cat.toolbar_id, "main")
        self.assertEqual(paths_cat.toolbar_id, "main")

        # 5a. Przenieś 'undo' z kategorii 'history' do kategorii 'project' pod indeks 1
        self.manager.move_item("undo", "project", 1)
        self.assertNotIn("undo", hist_cat.item_ids)
        self.assertEqual(
            proj_cat.item_ids,
            ["new", "undo", "open", "save", "save_as", "open_last"],
        )
        self.assertEqual(self.manager.items["undo"].category_id, "project")

        # 5b. Przenieś 'undo' z project do paths; both categories use the main toolbar.
        self.manager.move_item("undo", "paths", 0)
        self.assertNotIn("undo", proj_cat.item_ids)
        self.assertIn("undo", paths_cat.item_ids)
        self.assertEqual(paths_cat.item_ids[0], "undo")
        self.assertEqual(self.manager.items["undo"].category_id, "paths")
        self.assertEqual(paths_cat.toolbar_id, "main")

    def test_06_move_category_order_and_toolbar(self):
        """6. Zmiana kolejności kategorii na wspólnym pasku."""
        initial_order = list(self.manager.category_order)
        self.assertEqual(self.manager.categories["history"].toolbar_id, "main")

        # 6a. Przenieś kategorię 'history' przed 'project' (indeks 0)
        self.manager.move_category("history", 0)
        self.assertEqual(
            self.manager.category_order,
            ["history", *[category for category in initial_order if category != "history"]],
        )
        self.assertEqual(self.manager.categories["history"].toolbar_id, "main")

    def test_07_drag_cancel_no_side_effects(self):
        """7. Anulowanie przeciągania nie powoduje zmian w kolejności ani uszkodzeń."""
        proj_cat = self.manager.categories["project"]
        initial_order = list(proj_cat.item_ids)

        w = QWidget()
        self.manager.on_item_drag_started("new", w)
        self.assertEqual(self.manager.dragged_item_id, "new")

        # Użytkownik anuluje przeciąganie (np. Esc lub upuszczenie poza dozwolonym obszarem)
        self.manager.on_drag_finished()
        self.assertIsNone(self.manager.dragged_item_id)
        self.assertEqual(proj_cat.item_ids, initial_order)

        # Idempotent repeated cleanup must be safe.
        self.manager.on_drag_finished()
        self.manager.on_drag_finished()

    def test_08_save_and_restore_after_restart(self):
        """8. Zapisanie układu po zmianach i odtworzenie go po ponownym uruchomieniu."""
        # Dokonaj zmian
        self.manager.move_item("export", "project", 0)
        self.manager.move_item("save", "history", 1)
        self.manager.move_category("system", 0)

        # Symuluj restart aplikacji: utwórz nowy manager z tym samym plikiem konfiguracyjnym
        new_main_tb = CustomizableToolBar("Main2", toolbar_id="main")
        new_manager = ToolbarManager(new_main_tb, self.config_manager)
        new_manager.load_layout()

        # Sprawdź odtworzenie stanu
        self.assertEqual(new_manager.categories["project"].item_ids[0], "export")
        self.assertIn("save", new_manager.categories["history"].item_ids)
        self.assertEqual(new_manager.categories["system"].toolbar_id, "main")
        self.assertEqual(new_manager.category_order[0], "system")

    def test_09_normal_clicking_vs_edit_mode_safety(self):
        """9. Normalne klikanie przycisków poza trybem personalizacji vs ochrona w trybie edycji."""
        act_test = QAction("Test Action", self.main_toolbar)
        clicks = []
        act_test.triggered.connect(lambda: clicks.append(True))
        self.manager.register_item("test_action", "Test", "project", action=act_test)
        self.manager.build_toolbar()

        btn = self.manager.items["test_action"].button
        self.assertIsNotNone(btn)

        # 9a. Poza trybem personalizacji: kliknięcie normalnie wywołuje akcję
        self.assertFalse(self.manager.is_edit_mode)
        btn.click()
        self.assertEqual(clicks, [True])

        # 9b. W trybie personalizacji: akcja jest chroniona, kliknięcie nie wywołuje akcji
        self.manager.set_edit_mode(True)
        self.assertTrue(self.manager.is_edit_mode)

        filter_obj = self.manager._item_drag_filters["test_action"]
        press_event = QMouseEvent(
            QEvent.Type.MouseButtonPress,
            QPointF(5.0, 5.0),
            QPointF(5.0, 5.0),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        release_event = QMouseEvent(
            QEvent.Type.MouseButtonRelease,
            QPointF(5.0, 5.0),
            QPointF(5.0, 5.0),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )

        # Press remains available for Qt's mouse tracking; release is consumed to suppress activation.
        self.assertFalse(filter_obj.eventFilter(btn, press_event))
        self.assertTrue(filter_obj.eventFilter(btn, release_event))
        self.assertEqual(clicks, [True], "W trybie edycji liczba wywołań akcji nie powinna wzrosnąć")

        # 9c. Wyłączenie trybu edycji
        self.manager.set_edit_mode(False)
        self.assertFalse(self.manager.is_edit_mode)
        btn.click()
        self.assertEqual(clicks, [True, True], "Po wyjściu z trybu edycji akcja znów działa natychmiast")

    def test_10_drop_slot_calculation_and_visual_indicator(self):
        """10. Weryfikacja obliczania pozycji slotu (calculate_item_drop_slot) i wskaźnika wstawienia."""
        self.main_toolbar.set_manager(self.manager)
        self.manager.set_edit_mode(True)
        self.manager.build_toolbar()

        # Symuluj przeciąganie nad paskiem głównym
        drop_pos = QPoint(15, 12)
        slot_x, cat_id, item_idx = self.main_toolbar.calculate_item_drop_slot(drop_pos, "export")
        self.assertIsInstance(slot_x, int)
        self.assertIn(cat_id, self.manager.categories)
        self.assertGreaterEqual(item_idx, 0)

        # Ustaw wskaźnik upuszczenia i sprawdź czy Toolbar go rejestruje
        self.main_toolbar.drop_indicator_x = slot_x
        self.assertEqual(self.main_toolbar.drop_indicator_x, slot_x)

    def test_11_mainwindow_edit_mode_and_escape_key(self):
        """11. Weryfikacja aktywacji trybu edycji i klawisza Esc w MainWindow."""
        win = MainWindow()
        win.show()
        tm = win.toolbar_manager

        # Początkowo tryb edycji wyłączony, baner ukryty
        self.assertFalse(tm.is_edit_mode)
        self.assertTrue(win.toolbar_edit_banner.isHidden())

        # Włącz tryb edycji
        tm.set_edit_mode(True)
        self.assertTrue(tm.is_edit_mode)
        self.assertFalse(win.toolbar_edit_banner.isHidden())
        self.assertTrue(win.act_toolbar_edit.isChecked())

        # Wciśnięcie Esc wyłącza tryb edycji
        from PyQt6.QtGui import QKeyEvent
        esc_event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
        win.keyPressEvent(esc_event)

        self.assertFalse(tm.is_edit_mode)
        self.assertTrue(win.toolbar_edit_banner.isHidden())
        self.assertFalse(win.act_toolbar_edit.isChecked())

        win.close()
