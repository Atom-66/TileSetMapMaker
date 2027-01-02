# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Regression tests for dirty-state tracking of layer-panel edits."""

import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QSettings, Qt
from PyQt6.QtGui import QCloseEvent
from PyQt6.QtWidgets import QApplication, QMessageBox

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.history import HistoryManager
from tileset_map_maker.core.localization import get_localization
from tileset_map_maker.core.project_io import ProjectIO
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui.layer_panel import LayerPanel

_QUESTION = "tileset_map_maker.ui.main_window.QMessageBox.question"
_INPUT = "tileset_map_maker.ui.layer_panel.QInputDialog.getText"


def _find_item(tree_widget, layer_id):
    def walk(item):
        if item.data(0, Qt.ItemDataRole.UserRole) == layer_id:
            return item
        for child_index in range(item.childCount()):
            found = walk(item.child(child_index))
            if found is not None:
                return found
        return None

    for index in range(tree_widget.topLevelItemCount()):
        found = walk(tree_widget.topLevelItem(index))
        if found is not None:
            return found
    return None


class TestLayerPanelDirtyState(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._original_language = get_localization().get_language()
        get_localization().set_language("en", persist=False)
        self.project = Project(name="Dirty Layers", map_width=8, map_height=6, tile_size=32)
        self.map_model = self.project.get_active_map()
        self.base = self.map_model.layers[0]
        self.overlay = self.map_model.add_layer("Overlay")
        self.map_model.set_active_layer(self.base.id)
        self.history = HistoryManager()
        self.panel = LayerPanel(self.project, self.history)
        self.emitted = []
        self.panel.layer_changed.connect(lambda: self.emitted.append(True))
        self._reset_dirty()

    def tearDown(self):
        self.panel.deleteLater()
        self.app.processEvents()
        get_localization().set_language(self._original_language, persist=False)

    def _reset_dirty(self):
        self.project.is_modified = False
        self.map_model.is_modified = False
        self.emitted.clear()

    def _assert_dirty(self, signal_count=1):
        self.assertTrue(self.project.is_modified)
        self.assertTrue(self.map_model.is_modified)
        self.assertGreaterEqual(len(self.emitted), signal_count)

    def test_visibility_lock_and_autotile_toggles_mark_dirty(self):
        for column, attr in ((1, "visible"), (2, "locked"), (3, "auto_tiling_enabled")):
            with self.subTest(column=column, attr=attr):
                self._reset_dirty()
                before = getattr(self.base, attr)
                item = _find_item(self.panel.tree_widget, self.base.id)
                self.assertIsNotNone(item)
                self.panel._on_item_clicked(item, column)
                self.assertEqual(getattr(self.base, attr), not before)
                self._assert_dirty()

    def test_rename_marks_dirty(self):
        item = _find_item(self.panel.tree_widget, self.base.id)
        with patch(_INPUT, return_value=("Ground Renamed", True)):
            self.panel._on_item_double_clicked(item, 0)
        self.assertEqual(self.base.name, "Ground Renamed")
        self._assert_dirty()

    def test_opacity_and_blend_mark_dirty(self):
        item = _find_item(self.panel.tree_widget, self.base.id)
        self.panel._on_item_clicked(item, 0)  # select (does not dirty)
        self.map_model.set_active_layer(self.base.id)
        self._reset_dirty()

        self.panel._on_opacity_changed(45)
        self.assertAlmostEqual(self.base.opacity, 0.45, places=4)
        self._assert_dirty()

        self._reset_dirty()
        blend_index = self.panel.combo_blend.findData("multiply")
        self.assertGreaterEqual(blend_index, 0)
        self.panel.combo_blend.blockSignals(True)
        self.panel.combo_blend.setCurrentIndex(blend_index)
        self.panel.combo_blend.blockSignals(False)
        self.panel._on_blend_mode_changed(blend_index)
        self.assertEqual(self.base.blend_mode, "multiply")
        self._assert_dirty()

    def test_move_up_down_and_history_undo_redo_mark_dirty(self):
        self.assertEqual([layer.id for layer in self.map_model.layers], [self.base.id, self.overlay.id])
        item = _find_item(self.panel.tree_widget, self.base.id)
        self.panel.tree_widget.setCurrentItem(item)
        self._reset_dirty()

        self.panel._move_up()
        self.assertEqual([layer.id for layer in self.map_model.layers], [self.overlay.id, self.base.id])
        self._assert_dirty()

        self._reset_dirty()
        self.assertTrue(self.history.undo())
        self.assertEqual([layer.id for layer in self.map_model.layers], [self.base.id, self.overlay.id])
        self._assert_dirty()

        self._reset_dirty()
        self.assertTrue(self.history.redo())
        self.assertEqual([layer.id for layer in self.map_model.layers], [self.overlay.id, self.base.id])
        self._assert_dirty()

        # _move_down on the now-top base layer moves it back to index 0.
        self._reset_dirty()
        item = _find_item(self.panel.tree_widget, self.base.id)
        self.panel.tree_widget.setCurrentItem(item)
        self.panel._move_down()
        self.assertEqual([layer.id for layer in self.map_model.layers], [self.base.id, self.overlay.id])
        self._assert_dirty()

    def test_add_group_is_dirty_and_undoable(self):
        with patch(_INPUT, return_value=("Grupa Testowa", True)):
            self.panel._add_group()
        group = next(
            (layer for layer in self.map_model.layers if layer.is_group and layer.name == "Grupa Testowa"),
            None,
        )
        self.assertIsNotNone(group)
        self.assertEqual(self.map_model.active_layer_id, self.base.id)
        self._assert_dirty()
        self.assertTrue(self.history.can_undo())

        self._reset_dirty()
        self.assertTrue(self.history.undo())
        self.assertIsNone(self.map_model.get_layer(group.id))
        self._assert_dirty()

        self._reset_dirty()
        self.assertTrue(self.history.redo())
        self.assertIsNotNone(self.map_model.get_layer(group.id))
        self._assert_dirty()

    def test_edits_survive_save_and_reload(self):
        def item_for(layer_id):
            item = _find_item(self.panel.tree_widget, layer_id)
            self.assertIsNotNone(item)
            return item

        self.panel._on_item_clicked(item_for(self.base.id), 1)  # hidden
        self.panel._on_item_clicked(item_for(self.base.id), 2)  # locked
        self.panel._on_item_clicked(item_for(self.base.id), 3)  # auto-tiling off
        with patch(_INPUT, return_value=("Ground Edited", True)):
            self.panel._on_item_double_clicked(item_for(self.base.id), 0)
        self.panel.tree_widget.setCurrentItem(item_for(self.base.id))
        self.panel._on_opacity_changed(45)
        blend_index = self.panel.combo_blend.findData("multiply")
        self.panel.combo_blend.blockSignals(True)
        self.panel.combo_blend.setCurrentIndex(blend_index)
        self.panel.combo_blend.blockSignals(False)
        self.panel._on_blend_mode_changed(blend_index)
        self.panel._move_up()
        with patch(_INPUT, return_value=("Grupa Zapis", True)):
            self.panel._add_group()

        self.assertTrue(self.project.is_modified)
        tmp = tempfile.mkdtemp(prefix="tmm_layer_dirty_")
        try:
            path = os.path.join(tmp, "dirty.tmmap")
            self.assertTrue(ProjectIO.save_project(self.project, AssetManager(), path), ProjectIO.get_last_error())
            loaded = ProjectIO.load_project(path, AssetManager())
            self.assertIsNotNone(loaded, ProjectIO.get_last_error())
            self.assertFalse(loaded.is_modified)
            names = [layer.name for layer in loaded.layers]
            self.assertEqual(names, ["Overlay", "Ground Edited", "Grupa Zapis"])
            edited = next(layer for layer in loaded.layers if layer.name == "Ground Edited")
            self.assertFalse(edited.visible)
            self.assertTrue(edited.locked)
            self.assertFalse(edited.auto_tiling_enabled)
            self.assertAlmostEqual(edited.opacity, 0.45, places=4)
            self.assertEqual(edited.blend_mode, "multiply")
            group = next(layer for layer in loaded.layers if layer.name == "Grupa Zapis")
            self.assertTrue(group.is_group)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestMainWindowLayerDirtyTitleAndClosePrompt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="tmm_layer_title_")
        self._prev_config_env = os.environ.get("TILESET_CONFIG_DIR")
        os.environ["TILESET_CONFIG_DIR"] = os.path.join(self.tmp, "config")
        self._original_language = get_localization().get_language()
        get_localization().set_language("en", persist=False)
        from tileset_map_maker.ui.main_window import MainWindow

        self.window = MainWindow(
            settings=QSettings(os.path.join(self.tmp, "settings.ini"), QSettings.Format.IniFormat)
        )
        self.panel = self.window.layer_panel
        self.map_model = self.window.project.get_active_map()
        self.base = self.map_model.layers[0]
        self._reset_clean()

    def tearDown(self):
        window = self.window
        window.hide()
        window.project.is_modified = False
        if hasattr(window, "autosave_manager"):
            window.autosave_manager.timer.stop()
        window.close()
        window.deleteLater()
        self.app.processEvents()
        get_localization().set_language(self._original_language, persist=False)
        if self._prev_config_env is None:
            os.environ.pop("TILESET_CONFIG_DIR", None)
        else:
            os.environ["TILESET_CONFIG_DIR"] = self._prev_config_env
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _reset_clean(self):
        self.window.project.is_modified = False
        self.window.project.get_active_map().is_modified = False
        self.window._update_title()

    def _assert_star_title(self):
        self.assertTrue(self.window.project.is_modified)
        self.assertTrue(self.window.project.get_active_map().is_modified)
        self.assertTrue(
            self.window.windowTitle().startswith("*"),
            f"Title lacks dirty marker: {self.window.windowTitle()!r}",
        )

    def _item(self, layer_id=None):
        item = _find_item(self.panel.tree_widget, layer_id or self.base.id)
        self.assertIsNotNone(item)
        return item

    def test_every_layer_edit_refreshes_title_star(self):
        self.assertFalse(self.window.windowTitle().startswith("*"))

        self.panel._on_item_clicked(self._item(), 1)
        self._assert_star_title()

        self._reset_clean()
        self.panel._on_item_clicked(self._item(), 2)
        self._assert_star_title()

        self._reset_clean()
        self.panel._on_item_clicked(self._item(), 3)
        self._assert_star_title()

        self._reset_clean()
        with patch(_INPUT, return_value=("Renamed Layer", True)):
            self.panel._on_item_double_clicked(self._item(), 0)
        self._assert_star_title()

        self._reset_clean()
        self.panel._on_item_clicked(self._item(), 0)  # select base
        self._reset_clean()
        self.panel._on_opacity_changed(60)
        self._assert_star_title()

        self._reset_clean()
        idx = self.panel.combo_blend.findData("screen")
        self.assertGreaterEqual(idx, 0)
        self.panel.combo_blend.blockSignals(True)
        self.panel.combo_blend.setCurrentIndex(idx)
        self.panel.combo_blend.blockSignals(False)
        self.panel._on_blend_mode_changed(idx)
        self._assert_star_title()

        # Add a second layer, then reorder the base layer via move up.
        self.window.project.add_layer("Top Layer")
        self.panel.refresh_layers()
        self.panel.tree_widget.setCurrentItem(self._item(self.base.id))
        self._reset_clean()
        self.panel._move_up()
        self._assert_star_title()

        self._reset_clean()
        with patch(_INPUT, return_value=("New Group", True)):
            self.panel._add_group()
        self._assert_star_title()

    def test_close_event_after_layer_edit_prompts_unsaved_changes(self):
        self.panel._on_item_clicked(self._item(), 2)  # toggle lock -> dirty
        self.assertTrue(self.window.project.is_modified)
        self.window.show()
        self.app.processEvents()
        event = QCloseEvent()
        with patch(_QUESTION, return_value=QMessageBox.StandardButton.Cancel) as question:
            self.window.closeEvent(event)
        question.assert_called_once()
        self.assertFalse(event.isAccepted())


if __name__ == "__main__":
    unittest.main()
