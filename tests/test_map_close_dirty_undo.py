# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Regression tests for per-map dirty indicators and undoable map closing."""

import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QApplication, QMessageBox

from tileset_map_maker.core.history import RemoveMapCommand, TileBatchCommand
from tileset_map_maker.core.localization import get_localization, tr
from tileset_map_maker.models.layer import MapItem
from tileset_map_maker.models.project import Project

_APP = QApplication.instance() or QApplication([])
_TAB_QUESTION = "tileset_map_maker.ui.map_tab_bar.QMessageBox.question"
_TAB_WARNING = "tileset_map_maker.ui.map_tab_bar.QMessageBox.warning"


def _tile(col: int, row: int) -> MapItem:
    return MapItem(
        asset_id="asset-test",
        col=col,
        row=row,
        source_x=0,
        source_y=0,
        source_w=32,
        source_h=32,
    )


class TestMapCloseDirtyUndo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="tmm_map_close_")
        self.config_dir = os.path.join(self.tmp, "config")
        self._prev_config_env = os.environ.get("TILESET_CONFIG_DIR")
        os.environ["TILESET_CONFIG_DIR"] = self.config_dir
        self._original_language = get_localization().get_language()
        get_localization().set_language("en", persist=False)

        settings_path = os.path.join(self.tmp, "settings.ini")
        from tileset_map_maker.ui.main_window import MainWindow

        self.win = MainWindow(
            settings=QSettings(settings_path, QSettings.Format.IniFormat)
        )
        self.assertFalse(self.win.project.is_modified)

    def tearDown(self):
        try:
            self.win.close()
        finally:
            if self._prev_config_env is None:
                os.environ.pop("TILESET_CONFIG_DIR", None)
            else:
                os.environ["TILESET_CONFIG_DIR"] = self._prev_config_env
            get_localization().set_language(self._original_language, persist=False)
            shutil.rmtree(self.tmp, ignore_errors=True)

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _tab_text(self, map_id: str) -> str:
        bar = self.win.map_tab_bar.tab_bar
        for i in range(bar.count()):
            if bar.tabData(i) == map_id:
                return bar.tabText(i)
        self.fail(f"tab for map {map_id} not found")

    def _tab_index(self, map_id: str) -> int:
        bar = self.win.map_tab_bar.tab_bar
        for i in range(bar.count()):
            if bar.tabData(i) == map_id:
                return i
        self.fail(f"tab for map {map_id} not found")

    def _add_map(self, name: str):
        m = self.win.project.add_map(name, width=12, height=10, tile_size=32)
        self.win._on_map_switched(m.id)
        return m

    def _paint(self, col: int = 1, row: int = 1, layer_id: str = None) -> None:
        layer = (
            self.win.project.get_layer(layer_id)
            if layer_id
            else self.win.project.get_active_layer()
        )
        self.assertIsNotNone(layer)
        cmd = TileBatchCommand(
            self.win.project,
            layer.id,
            {(col, row): (None, _tile(col, row))},
        )
        cmd.execute()
        self.win.history_manager.push(cmd)

    # ------------------------------------------------------------------
    # dirty indicator
    # ------------------------------------------------------------------
    def test_dirty_dot_tracks_per_map_edits_and_save(self):
        first = self.win.project.get_active_map()
        second = self._add_map("Podziemia")

        # Fresh maps have no unsaved edits and no dot.
        self.assertFalse(self._tab_text(first.id).startswith("●"))
        self.assertFalse(self._tab_text(second.id).startswith("●"))
        self.assertEqual(self.win.map_tab_bar.dirty_map_ids(), set())

        # Editing the active map marks only that map dirty.
        self._paint()
        self.assertIn(second.id, self.win.map_tab_bar.dirty_map_ids())
        self.assertNotIn(first.id, self.win.map_tab_bar.dirty_map_ids())
        self.assertEqual(self._tab_text(second.id), "● Podziemia")

        # Switching to the first map keeps the dot on the inactive edited map.
        self.win._on_map_switched(first.id)
        self.assertEqual(self._tab_text(second.id), "● Podziemia")
        self.assertFalse(self._tab_text(first.id).startswith("●"))

        # Saving the project clears every dirty dot and the global asterisk.
        self.win.project.file_path = os.path.join(self.tmp, "dirty_dot.tmmap")
        self.win.save_project()
        self.assertEqual(self.win.map_tab_bar.dirty_map_ids(), set())
        self.assertEqual(self._tab_text(second.id), "Podziemia")
        self.assertFalse(self.win.windowTitle().startswith("*"))

        # New edit after save shows the dot again; undoing back to the save point clears it.
        self._paint(col=2, row=1)
        self.assertIn(first.id, self.win.map_tab_bar.dirty_map_ids())
        self.assertEqual(self._tab_text(first.id), f"● {first.name}")
        self.assertTrue(self.win.history_manager.undo())
        self.assertNotIn(first.id, self.win.map_tab_bar.dirty_map_ids())
        self.assertEqual(self._tab_text(first.id), first.name)

    def test_dirty_tooltip_reports_unsaved_changes(self):
        second = self._add_map("Jaskinia")
        self._paint()
        bar = self.win.map_tab_bar.tab_bar
        tooltip = bar.tabToolTip(self._tab_index(second.id))
        self.assertIn(tr("map.tab_unsaved"), tooltip)
        self.assertIn("Jaskinia", tooltip)

    # ------------------------------------------------------------------
    # undoable close
    # ------------------------------------------------------------------
    def test_close_map_undo_restores_layers_and_tiles(self):
        first = self.win.project.get_active_map()
        second = self._add_map("Jaskinia")
        second.add_layer("Detale")
        detail_layer = second.layers[-1]
        self._paint(col=3, row=2, layer_id=detail_layer.id)
        second.active_layer_id = detail_layer.id

        expected_layers = [
            (layer.id, layer.name, len(layer.tiles)) for layer in second.layers
        ]
        expected_tiles = {
            layer.id: {coord: item.asset_id for coord, item in layer.tiles.items()}
            for layer in second.layers
        }
        self.assertTrue(any(count > 0 for _, _, count in expected_layers))
        self.assertEqual(list(self.win.project.maps.keys()), [first.id, second.id])

        index = self._tab_index(second.id)
        with patch(_TAB_QUESTION, return_value=QMessageBox.StandardButton.Yes) as question:
            self.win.map_tab_bar._on_tab_close_requested(index)
        question.assert_called_once()
        self.assertEqual(list(self.win.project.maps.keys()), [first.id])
        self.assertEqual(self.win.project.active_map_id, first.id)
        self.assertNotIn(second.id, self.win.map_histories)
        self.assertEqual(self.win.map_tab_bar.tab_bar.count(), 1)
        self.assertIsInstance(self.win.history_manager.undo_stack[-1], RemoveMapCommand)
        self.assertTrue(self.win.history_manager.can_undo())
        self.assertIn(tr("map.closed_undo_hint", name="Jaskinia"), self.win.statusBar().currentMessage())

        # Undo restores the map with the same position, layers, ids and tiles.
        self.assertTrue(self.win.history_manager.undo())
        self.assertEqual(list(self.win.project.maps.keys()), [first.id, second.id])
        restored = self.win.project.maps[second.id]
        self.assertEqual(restored.name, "Jaskinia")
        self.assertEqual(restored.active_layer_id, detail_layer.id)
        self.assertEqual(
            [(layer.id, layer.name, len(layer.tiles)) for layer in restored.layers],
            expected_layers,
        )
        for layer in restored.layers:
            got = {coord: item.asset_id for coord, item in layer.tiles.items()}
            self.assertEqual(got, expected_tiles[layer.id])
        self.assertEqual(self.win.map_tab_bar.tab_bar.count(), 2)
        self.assertEqual(self.win.project.active_map_id, first.id)
        # Restored map had unsaved work before closing, so it stays marked dirty.
        self.assertEqual(self._tab_text(second.id), "● Jaskinia")

        # Redo removes it again and does not leak history entries.
        self.assertTrue(self.win.history_manager.redo())
        self.assertEqual(list(self.win.project.maps.keys()), [first.id])
        self.assertNotIn(second.id, self.win.map_histories)
        self.assertEqual(self.win.map_tab_bar.tab_bar.count(), 1)
        self.assertSetEqual(
            set(self.win.map_histories.keys()), set(self.win.project.maps.keys())
        )

        # Undo/Redo still toggle cleanly after the round trip.
        self.assertTrue(self.win.history_manager.undo())
        self.assertIn(second.id, self.win.project.maps)
        self.assertEqual(len(self.win.project.maps[second.id].layers), len(expected_layers))
        self.assertTrue(self.win.history_manager.redo())
        self.assertNotIn(second.id, self.win.project.maps)

    def test_close_inactive_map_keeps_active_history_and_restores_clean_state(self):
        first = self.win.project.get_active_map()
        second = self._add_map("Strefa Czysta")
        # No edits on the second map: it is clean.
        self.win._on_map_switched(first.id)

        with patch(_TAB_QUESTION, return_value=QMessageBox.StandardButton.Yes):
            self.win.map_tab_bar._on_tab_close_requested(self._tab_index(second.id))
        self.assertNotIn(second.id, self.win.project.maps)
        self.assertEqual(self.win.project.active_map_id, first.id)
        self.assertNotIn(second.id, self.win.map_histories)

        self.assertTrue(self.win.history_manager.undo())
        self.assertIn(second.id, self.win.project.maps)
        self.assertEqual(self.win.project.maps[second.id].name, "Strefa Czysta")
        # Restored clean map stays clean (no dot) and gets a fresh isolated history.
        self.assertEqual(self._tab_text(second.id), "Strefa Czysta")
        self.assertNotIn(second.id, self.win.map_tab_bar.dirty_map_ids())
        restored_hist = self.win.get_map_history(second.id)
        self.assertIsNot(restored_hist, self.win.history_manager)
        self.assertEqual(len(restored_hist.undo_stack), 0)

    # ------------------------------------------------------------------
    # prompts
    # ------------------------------------------------------------------
    def test_dirty_close_prompt_mentions_unsaved_changes_and_undo(self):
        first = self.win.project.get_active_map()
        second = self._add_map("Brudna Mapa")
        self._paint()
        index = self._tab_index(second.id)

        with patch(_TAB_QUESTION, return_value=QMessageBox.StandardButton.No) as question:
            self.win.map_tab_bar._on_tab_close_requested(index)
        question.assert_called_once()
        args = question.call_args[0]
        self.assertEqual(args[1], tr("map.close_dirty_title"))
        self.assertIn("Brudna Mapa", args[2])
        self.assertIn("unsaved changes", args[2])
        self.assertIn("Undo", args[2])
        # Cancel keeps everything untouched.
        self.assertEqual(list(self.win.project.maps.keys()), [first.id, second.id])
        self.assertEqual(self.win.project.active_map_id, second.id)

        # Confirming closes the map through the undoable path.
        with patch(_TAB_QUESTION, return_value=QMessageBox.StandardButton.Yes):
            self.win.map_tab_bar._on_tab_close_requested(index)
        self.assertEqual(list(self.win.project.maps.keys()), [first.id])
        self.assertTrue(self.win.history_manager.can_undo())

    def test_clean_close_prompt_uses_regular_confirmation(self):
        first = self.win.project.get_active_map()
        second = self._add_map("Czysta Mapa")
        self.assertNotIn(second.id, self.win.map_tab_bar.dirty_map_ids())
        with patch(_TAB_QUESTION, return_value=QMessageBox.StandardButton.Yes) as question:
            self.win.map_tab_bar._on_tab_close_requested(self._tab_index(second.id))
        question.assert_called_once()
        args = question.call_args[0]
        self.assertEqual(args[1], tr("map.delete_title"))
        self.assertEqual(args[2], tr("map.delete_confirm", name="Czysta Mapa"))
        self.assertNotIn(second.id, self.win.project.maps)
        self.assertIn(first.id, self.win.project.maps)

    def test_polish_dirty_prompt_is_localized(self):
        get_localization().set_language("pl", persist=False)
        self._add_map("Jaskinia")
        self._paint()
        with patch(_TAB_QUESTION, return_value=QMessageBox.StandardButton.No) as question:
            self.win.map_tab_bar._on_tab_close_requested(
                self._tab_index(self.win.project.active_map_id)
            )
        question.assert_called_once()
        args = question.call_args[0]
        self.assertIn("niezapisane zmiany", args[2])
        self.assertIn("Cofnij", args[2])

    def test_close_last_map_is_blocked_without_crash(self):
        only_id = self.win.project.active_map_id
        with patch(_TAB_QUESTION, side_effect=AssertionError("must not ask")) as question, patch(
            _TAB_WARNING, return_value=QMessageBox.StandardButton.Ok
        ) as warning:
            self.win.map_tab_bar._on_tab_close_requested(0)
        warning.assert_called_once()
        question.assert_not_called()
        self.assertEqual(list(self.win.project.maps.keys()), [only_id])
        self.assertEqual(self.win.map_tab_bar.tab_bar.count(), 1)

        # The command itself also refuses to remove the last remaining map.
        cmd = RemoveMapCommand(self.win.project, only_id)
        cmd.execute()
        self.assertIn(only_id, self.win.project.maps)
        self.assertFalse(cmd.is_removed)

    def test_close_handler_fallback_without_main_window(self):
        """Standalone MapTabBar keeps its original direct-removal behaviour."""
        project = Project(name="Samodzielny", map_width=10, map_height=10, tile_size=32)
        from tileset_map_maker.ui.map_tab_bar import MapTabBar

        tab_bar = MapTabBar(project)
        second = project.add_map("Druga", width=8, height=8, tile_size=32)
        tab_bar.refresh_tabs()
        tab_bar.set_map_dirty(second.id, True)
        self.assertEqual(tab_bar.tab_bar.tabText(1), "● Druga")
        tab_bar.set_map_dirty(second.id, False)
        self.assertEqual(tab_bar.tab_bar.tabText(1), "Druga")
        with patch(_TAB_QUESTION, return_value=QMessageBox.StandardButton.Yes):
            tab_bar._on_tab_close_requested(1)
        self.assertNotIn(second.id, project.maps)
        self.assertIsNone(tab_bar.close_handler)


if __name__ == "__main__":
    unittest.main()
