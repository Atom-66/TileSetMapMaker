# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Regression tests for undoable object properties edits and comma values."""

import os
import shutil
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.history import HistoryManager, ObjectPropertyChangeCommand
from tileset_map_maker.core.localization import get_localization
from tileset_map_maker.models.layer import ItemType, MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui.properties_panel import PropertiesPanel

APP = QApplication.instance() or QApplication([])


def _object(obj_id="obj-a", **overrides):
    data = dict(
        asset_id="asset",
        col=1,
        row=2,
        item_type=ItemType.OBJECT,
        free_x=32.0,
        free_y=64.0,
        object_type="npc",
        interaction_label="Rozmowa",
        interaction_radius=48.0,
        properties={"hp": 100, "note": "Hello, world"},
        property_types={"hp": "integer", "note": "string"},
        item_id=obj_id,
    )
    data.update(overrides)
    return MapItem(**data)


class TestObjectPropertiesUndo(unittest.TestCase):
    def setUp(self):
        self.project = Project(map_width=10, map_height=10, tile_size=32)
        self.active_map = self.project.get_active_map()
        self.layer = self.active_map.get_active_layer()
        self.obj = _object()
        self.layer.add_object(self.obj)
        self.history = HistoryManager()
        self.panel = PropertiesPanel(self.project)
        self.panel.set_history_manager(self.history)
        self.panel.set_selected_item(self.obj)

    def test_edit_undo_redo_restores_exact_values_and_panel(self):
        self.panel.txt_object_type.setText("chest")
        self.panel.txt_interaction.setText("Otwórz")
        self.panel.spin_interaction_radius.setValue(96.0)
        self.panel.txt_object_properties.setText(
            "hp=250:integer, note=Hello\\, world:string"
        )
        self.panel.txt_object_type.editingFinished.emit()

        self.assertEqual(len(self.history.undo_stack), 1)
        self.assertIsInstance(self.history.undo_stack[0], ObjectPropertyChangeCommand)
        self.assertEqual(self.obj.object_type, "chest")
        self.assertEqual(self.obj.interaction_label, "Otwórz")
        self.assertEqual(self.obj.interaction_radius, 96.0)
        self.assertEqual(self.obj.properties, {"hp": 250, "note": "Hello, world"})
        self.assertEqual(
            self.obj.property_types, {"hp": "integer", "note": "string"}
        )
        self.assertTrue(self.project.is_modified)

        self.assertTrue(self.history.undo())
        self.assertEqual(self.obj.object_type, "npc")
        self.assertEqual(self.obj.interaction_label, "Rozmowa")
        self.assertEqual(self.obj.interaction_radius, 48.0)
        self.assertEqual(
            self.obj.properties, {"hp": 100, "note": "Hello, world"}
        )
        self.assertEqual(
            self.obj.property_types, {"hp": "integer", "note": "string"}
        )
        self.assertEqual(self.panel.txt_object_type.text(), "npc")
        self.assertEqual(self.panel.txt_interaction.text(), "Rozmowa")
        self.assertEqual(self.panel.spin_interaction_radius.value(), 48.0)
        self.assertIn("Hello\\, world", self.panel.txt_object_properties.text())

        self.assertTrue(self.history.redo())
        self.assertEqual(self.obj.object_type, "chest")
        self.assertEqual(self.obj.interaction_radius, 96.0)
        self.assertEqual(self.obj.properties["hp"], 250)
        self.assertEqual(self.panel.txt_object_type.text(), "chest")
        self.assertEqual(self.panel.spin_interaction_radius.value(), 96.0)

    def test_no_history_entry_when_nothing_changed(self):
        self.panel.txt_object_type.editingFinished.emit()
        self.panel.txt_object_properties.editingFinished.emit()
        self.assertEqual(len(self.history.undo_stack), 0)
        self.assertFalse(self.project.is_modified)
        self.assertEqual(self.obj.object_type, "npc")

        # Formatting-only (same semantic values) must not push an empty command.
        self.panel.txt_object_properties.setText("hp=100:integer, note=Hello\\, world:string")
        self.panel.txt_object_properties.editingFinished.emit()
        self.assertEqual(len(self.history.undo_stack), 0)

    def test_comma_value_roundtrip_and_legacy_format(self):
        formatted = self.panel._format_properties(
            {"note": "Hello, world", "hp": 12, "speed": 1.5, "ok": True, "empty": ""},
            {
                "note": "string",
                "hp": "integer",
                "speed": "float",
                "ok": "boolean",
                "empty": "string",
            },
        )
        self.assertIn("note=Hello\\, world:string", formatted)
        props, types = self.panel._parse_properties(formatted)
        self.assertEqual(props["note"], "Hello, world")
        self.assertEqual(props["hp"], 12)
        self.assertEqual(types["hp"], "integer")
        self.assertAlmostEqual(props["speed"], 1.5)
        self.assertTrue(props["ok"])
        self.assertEqual(props["empty"], "")

        # Legacy key=value:type entries and unescaped comma values still parse.
        legacy, legacy_types = self.panel._parse_properties(
            "hp=100:integer, name=Goblin:string, note=Hello, world:string"
        )
        self.assertEqual(legacy["hp"], 100)
        self.assertEqual(legacy_types["hp"], "integer")
        self.assertEqual(legacy["name"], "Goblin")
        self.assertEqual(legacy["note"], "Hello, world")

        # Empty names are ignored; colon in a string value is preserved.
        parsed, parsed_types = self.panel._parse_properties(
            "=bad:string, url=http://example.test:stuff:string, x=1:2"
        )
        self.assertNotIn("", parsed)
        self.assertEqual(parsed["url"], "http://example.test:stuff")
        self.assertEqual(parsed_types["url"], "string")
        self.assertEqual(parsed["x"], "1:2")

        # Edit through UI keeps a comma value and undo restores the previous one.
        self.panel.txt_object_properties.setText("note=Hello, world:string")
        self.panel.txt_object_properties.editingFinished.emit()
        self.assertEqual(self.obj.properties, {"note": "Hello, world"})
        self.assertEqual(self.obj.property_types, {"note": "string"})
        self.history.undo()
        self.assertEqual(
            self.obj.properties, {"hp": 100, "note": "Hello, world"}
        )

    def test_multiple_maps_use_their_own_history(self):
        second_map = self.project.add_map(name="Mapa 2")
        second_layer = second_map.get_active_layer()
        obj2 = _object(obj_id="obj-b", object_type="portal")
        second_layer.add_object(obj2)
        histories = {
            self.active_map.id: HistoryManager(),
            second_map.id: HistoryManager(),
        }
        panel = PropertiesPanel(self.project)
        panel.history_provider = histories.__getitem__

        # Object on map 1 -> map 1 history.
        self.project.set_active_map(self.active_map.id)
        panel.set_history_manager(histories[self.active_map.id])
        panel.set_selected_item(self.obj)
        panel.txt_object_type.setText("sign")
        panel.txt_object_type.editingFinished.emit()
        self.assertEqual(len(histories[self.active_map.id].undo_stack), 1)
        self.assertEqual(len(histories[second_map.id].undo_stack), 0)

        # Object on map 2 -> map 2 history.
        self.project.set_active_map(second_map.id)
        panel.set_history_manager(histories[second_map.id])
        panel.set_selected_item(obj2)
        panel.txt_object_type.setText("door")
        panel.txt_object_type.editingFinished.emit()
        self.assertEqual(len(histories[second_map.id].undo_stack), 1)
        self.assertEqual(len(histories[self.active_map.id].undo_stack), 1)
        self.assertEqual(obj2.object_type, "door")
        self.assertEqual(self.obj.object_type, "sign")

        # Undo on map 2 only reverts obj2 and keeps map 1 edit intact.
        histories[second_map.id].undo()
        self.assertEqual(obj2.object_type, "portal")
        self.assertEqual(self.obj.object_type, "sign")
        self.assertEqual(panel.txt_object_type.text(), "portal")

        histories[self.active_map.id].undo()
        self.assertEqual(self.obj.object_type, "npc")

    def test_selection_change_during_edit_does_not_crash_or_misapply(self):
        other = _object(obj_id="obj-c", object_type="sign")
        self.layer.add_object(other)
        self.panel.txt_object_type.setText("edited-but-not-committed")
        # Selection changes while the field still holds pending text.
        self.panel.set_selected_item(other)
        self.panel.txt_object_type.editingFinished.emit()
        self.assertEqual(self.panel.txt_object_type.text(), "sign")
        self.assertEqual(self.obj.object_type, "npc")
        self.assertEqual(other.object_type, "sign")
        self.assertEqual(len(self.history.undo_stack), 0)

        # Changing to a non-object selection is also safe.
        self.panel.set_selected_item(None)
        self.panel.txt_object_type.editingFinished.emit()
        self.assertEqual(len(self.history.undo_stack), 0)

        # Removing the selected object behind the panel's back is safe too.
        self.panel.set_selected_item(other)
        self.panel.txt_object_type.setText("gone")
        self.layer.remove_object(other.id)
        self.panel.txt_object_type.editingFinished.emit()
        self.assertEqual(len(self.history.undo_stack), 0)

    def test_main_window_wires_undo_and_refreshes_panel(self):
        tmp = tempfile.mkdtemp(prefix="tmm_obj_props_")
        previous_env = os.environ.get("TILESET_CONFIG_DIR")
        os.environ["TILESET_CONFIG_DIR"] = os.path.join(tmp, "config")
        original_lang = get_localization().get_language()
        get_localization().set_language("en", persist=False)
        win = None
        try:
            from tileset_map_maker.ui.main_window import MainWindow

            win = MainWindow(
                settings=QSettings(
                    os.path.join(tmp, "settings.ini"),
                    QSettings.Format.IniFormat,
                )
            )
            project = win.project
            layer = project.get_active_layer()
            obj = _object(obj_id="win-obj")
            layer.add_object(obj)
            win.properties_panel.set_selected_item(obj)
            win.properties_panel.txt_object_type.setText("barrel")
            win.properties_panel.txt_object_type.editingFinished.emit()
            self.assertEqual(obj.object_type, "barrel")
            self.assertEqual(len(win.history_manager.undo_stack), 1)
            self.assertEqual(win.history_manager.undo_description(), "Zmień właściwości obiektu")

            self.assertTrue(win.history_manager.undo())
            self.assertEqual(obj.object_type, "npc")
            self.assertEqual(win.properties_panel.txt_object_type.text(), "npc")
            self.assertTrue(win.history_manager.redo())
            self.assertEqual(obj.object_type, "barrel")
            self.assertEqual(win.properties_panel.txt_object_type.text(), "barrel")
        finally:
            if win is not None:
                win.close()
            if previous_env is None:
                os.environ.pop("TILESET_CONFIG_DIR", None)
            else:
                os.environ["TILESET_CONFIG_DIR"] = previous_env
            get_localization().set_language(original_lang, persist=False)
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
