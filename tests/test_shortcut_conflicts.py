# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Regression tests for shortcut conflicts, dialog accuracy and text fields."""

import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPointF, QSettings, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.config_manager import ConfigManager
from tileset_map_maker.core.localization import get_localization, tr
from tileset_map_maker.core.shortcuts import (
    CANVAS_SHORTCUTS,
    DEFAULT_SHORTCUTS,
    SHORTCUT_ORDER,
    ShortcutManager,
    display_shortcut,
    normalize_shortcut,
    shortcut_alternatives,
)
from tileset_map_maker.core.tools.object_tool import ObjectTool
from tileset_map_maker.core.tools.select_tool import StampTool
from tileset_map_maker.models.layer import ItemType, MapItem
from tileset_map_maker.ui.dialogs.shortcuts_dialog import ShortcutsDialog
from tileset_map_maker.ui.main_window import MainWindow
from tileset_map_maker.ui.map_canvas import MapCanvas


_QAPP = None


def _ensure_app():
    global _QAPP
    _QAPP = QApplication.instance() or QApplication([])
    return _QAPP


def _normalized_sequences(value: str) -> list[str]:
    result = []
    for alternative in shortcut_alternatives(value):
        normalized = normalize_shortcut(alternative)
        if normalized:
            result.append(normalized)
    return result


class ShortcutConflictsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _ensure_app()

    def setUp(self):
        self.localization = get_localization()
        self._original_language = self.localization.get_language()
        self.localization.set_language("en", persist=False)
        self._tmp = tempfile.TemporaryDirectory()
        settings = QSettings(
            os.path.join(self._tmp.name, "settings.ini"),
            QSettings.Format.IniFormat,
        )
        settings.setValue("onboarding_completed", True)
        config = ConfigManager(config_path=os.path.join(self._tmp.name, "cfg.json"))
        self.window = MainWindow(config_manager=config, settings=settings)
        self.window.resize(1200, 800)
        self.window.show()
        self.app.processEvents()
        self.canvas = self.window.canvas
        self.canvas.pan_offset = QPointF(20.0, 20.0)
        self.canvas.zoom = 1.0

    def tearDown(self):
        self.window.project.is_modified = False
        for map_model in self.window.project.maps.values():
            map_model.is_modified = False
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()
        self.localization.set_language(self._original_language, persist=False)
        self._tmp.cleanup()

    def _focus_canvas(self):
        self.canvas.setFocus()
        self.app.processEvents()

    def _reset_brush_flips(self):
        bs = self.canvas.tool_context.brush_settings
        bs.flip_horizontal = False
        bs.flip_vertical = False
        if hasattr(self.window, "brush_options"):
            self.window.brush_options.sync_transform_buttons()
        self.app.processEvents()
        return bs

    def test_default_shortcuts_are_unique_and_all_registered(self):
        manager = self.window.shortcut_manager
        self.assertEqual(set(manager.actions.keys()), set(DEFAULT_SHORTCUTS.keys()))
        self.assertEqual(ShortcutManager.conflicts(DEFAULT_SHORTCUTS.values()), [])
        for key, value in DEFAULT_SHORTCUTS.items():
            action = manager.actions[key]
            self.assertEqual(
                [normalize_shortcut(seq.toString()) for seq in action.shortcuts()],
                _normalized_sequences(value),
                f"action shortcut mismatch for {key}",
            )
            self.assertTrue(action.shortcuts(), f"missing shortcut for {key}")
        self.assertEqual(
            [seq.toString() for seq in manager.actions["free_object"].shortcuts()],
            ["V"],
        )
        self.assertEqual(
            [seq.toString() for seq in manager.actions["delete"].shortcuts()],
            ["Del", "Backspace"],
        )
        for key in ("copy", "cut", "paste", "delete", "select_all"):
            self.assertIn(key, manager.actions)
        self.assertEqual(
            self.window.act_grid_menu.shortcut().toString(),
            self.window.act_grid.shortcut().toString(),
        )
        canvas_combos = []
        for key, combos, _translated in CANVAS_SHORTCUTS:
            self.assertNotIn(key, DEFAULT_SHORTCUTS)
            canvas_combos.extend(normalize_shortcut(combo) for combo in combos)
        self.assertEqual(len(canvas_combos), len(set(canvas_combos)))
        action_combos = []
        for value in DEFAULT_SHORTCUTS.values():
            action_combos.extend(_normalized_sequences(value))
        self.assertEqual(len(action_combos), len(set(action_combos)))
        self.assertFalse(set(canvas_combos) & set(action_combos))

    def test_v_on_brush_selects_object_without_vertical_flip(self):
        bs = self._reset_brush_flips()
        self.window.tool_panel.select_tool_by_key("brush")
        self._focus_canvas()
        self.assertIsInstance(self.canvas.active_tool, self.window.tool_panel.get_tool("brush").__class__)

        QTest.keyClick(self.canvas, Qt.Key.Key_V)
        self.app.processEvents()
        self.assertIsInstance(self.canvas.active_tool, ObjectTool)
        self.assertFalse(bs.flip_horizontal)
        self.assertFalse(bs.flip_vertical)
        if hasattr(self.window.brush_options, "chk_flip_v"):
            self.assertFalse(self.window.brush_options.chk_flip_v.isChecked())

        # Shift+V flips the brush vertically and must not switch to the Object tool.
        self.window.tool_panel.select_tool_by_key("brush")
        self._focus_canvas()
        bs = self._reset_brush_flips()
        QTest.keyClick(self.canvas, Qt.Key.Key_V, Qt.KeyboardModifier.ShiftModifier)
        self.app.processEvents()
        self.assertIsNot(self.canvas.active_tool, self.window.tool_panel.get_tool("object"))
        self.assertIs(self.canvas.active_tool, self.window.tool_panel.get_tool("brush"))
        self.assertTrue(bs.flip_vertical)
        self.assertFalse(bs.flip_horizontal)
        if hasattr(self.window.brush_options, "chk_flip_v"):
            self.assertTrue(self.window.brush_options.chk_flip_v.isChecked())
        QTest.keyClick(self.canvas, Qt.Key.Key_V, Qt.KeyboardModifier.ShiftModifier)
        self.app.processEvents()
        self.assertFalse(bs.flip_vertical)

        # H and Shift+H both flip horizontally without touching vertical flip.
        QTest.keyClick(self.canvas, Qt.Key.Key_H)
        self.app.processEvents()
        self.assertTrue(bs.flip_horizontal)
        self.assertFalse(bs.flip_vertical)
        QTest.keyClick(self.canvas, Qt.Key.Key_H, Qt.KeyboardModifier.ShiftModifier)
        self.app.processEvents()
        self.assertFalse(bs.flip_horizontal)
        self.assertFalse(bs.flip_vertical)

    def test_shift_v_and_h_flip_selection_object_and_stamp(self):
        width, height = self.window.project.map_width, self.window.project.map_height
        layer = self.window.project.get_active_layer()
        layer.set_tile(1, 1, MapItem("asset", 1, 1, properties={"value": 7}))

        self.window.tool_panel.select_tool_by_key("select")
        self._focus_canvas()
        select_tool = self.canvas.active_tool
        select_tool.select_all(self.canvas.tool_context)
        self.app.processEvents()

        QTest.keyClick(self.canvas, Qt.Key.Key_V, Qt.KeyboardModifier.ShiftModifier)
        self.app.processEvents()
        flipped_item = layer.get_tile(1, height - 2)
        self.assertIsNotNone(flipped_item, "Shift+V must flip the selection vertically")
        self.assertTrue(flipped_item.flip_y)
        self.assertFalse(flipped_item.flip_x)
        self.assertIsNone(layer.get_tile(1, 1))

        QTest.keyClick(self.canvas, Qt.Key.Key_H)
        self.app.processEvents()
        flipped_item = layer.get_tile(width - 2, height - 2)
        self.assertIsNotNone(flipped_item, "H must flip the selection horizontally")
        self.assertTrue(flipped_item.flip_x)
        self.assertTrue(flipped_item.flip_y)

        # Shift+H also flips horizontally (and plain V does not flip vertically).
        QTest.keyClick(self.canvas, Qt.Key.Key_V)
        self.app.processEvents()
        self.assertIsInstance(self.canvas.active_tool, ObjectTool)
        QTest.keyClick(self.canvas, Qt.Key.Key_H, Qt.KeyboardModifier.ShiftModifier)
        # Plain V selected the Object tool, so H now toggles the brush fallback;
        # switch back to selection and verify Shift+H on the selection itself.
        self.window.tool_panel.select_tool_by_key("select")
        self._focus_canvas()
        select_tool = self.canvas.active_tool
        select_tool.select_all(self.canvas.tool_context)
        QTest.keyClick(self.canvas, Qt.Key.Key_H, Qt.KeyboardModifier.ShiftModifier)
        self.app.processEvents()
        flipped_item = layer.get_tile(1, height - 2)
        self.assertIsNotNone(flipped_item)
        self.assertFalse(flipped_item.flip_x)
        self.assertTrue(flipped_item.flip_y)

        # Object tool: Shift+V / H transform the selected free object.
        obj = MapItem("tree", 2, 2, item_type=ItemType.OBJECT)
        layer.add_object(obj)
        object_tool = ObjectTool()
        object_tool.selected_ids = [obj.id]
        self.canvas.set_tool(object_tool)
        self._focus_canvas()
        QTest.keyClick(self.canvas, Qt.Key.Key_V, Qt.KeyboardModifier.ShiftModifier)
        self.app.processEvents()
        self.assertTrue(obj.flip_y)
        self.assertFalse(obj.flip_x)
        QTest.keyClick(self.canvas, Qt.Key.Key_H)
        self.app.processEvents()
        self.assertTrue(obj.flip_x)
        self.assertTrue(obj.flip_y)

        # Stamp tool: Shift+V / H toggle the stamp working transform.
        stamp_tool = StampTool()
        self.canvas.set_tool(stamp_tool)
        self._focus_canvas()
        QTest.keyClick(self.canvas, Qt.Key.Key_V, Qt.KeyboardModifier.ShiftModifier)
        self.app.processEvents()
        self.assertTrue(stamp_tool.flip_y)
        self.assertFalse(stamp_tool.flip_x)
        QTest.keyClick(self.canvas, Qt.Key.Key_H)
        self.app.processEvents()
        self.assertTrue(stamp_tool.flip_x)
        self.assertTrue(stamp_tool.flip_y)

    def test_typing_in_search_field_does_not_trigger_shortcuts(self):
        bs = self._reset_brush_flips()
        self.window.tool_panel.select_tool_by_key("eraser")
        layer = self.window.project.get_active_layer()
        layer.set_tile(1, 1, MapItem("asset", 1, 1))
        search = self.window.tileset_palette.txt_library_search
        search.clear()
        search.setFocus()
        self.app.processEvents()
        self.assertIsNot(self.canvas.active_tool, self.window.tool_panel.get_tool("object"))

        QTest.keyClicks(search, "vhrqb")
        self.app.processEvents()
        self.assertEqual(search.text(), "vhrqb")
        self.assertIs(self.canvas.active_tool, self.window.tool_panel.get_tool("eraser"))
        self.assertFalse(bs.flip_horizontal)
        self.assertFalse(bs.flip_vertical)
        self.assertFalse(self.canvas.quick_menu.isVisible())

        QTest.keyClick(search, Qt.Key.Key_V, Qt.KeyboardModifier.ShiftModifier)
        self.app.processEvents()
        self.assertTrue(search.text().startswith("vhrqb"))
        self.assertEqual(len(search.text()), 6)
        self.assertIs(self.canvas.active_tool, self.window.tool_panel.get_tool("eraser"))
        self.assertFalse(bs.flip_vertical)
        self.assertIsNotNone(layer.get_tile(1, 1))

        # Delete / Backspace in the text field edit text, not map contents.
        self.window.tool_panel.select_tool_by_key("select")
        self.canvas.active_tool.select_all(self.canvas.tool_context)
        before_backspace = search.text()
        QTest.keyClick(search, Qt.Key.Key_Backspace)
        self.app.processEvents()
        self.assertEqual(search.text(), before_backspace[:-1])
        self.assertIsNotNone(layer.get_tile(1, 1))

    def test_shortcuts_dialog_matches_live_actions_and_has_unique_rows(self):
        manager = self.window.shortcut_manager
        dlg = ShortcutsDialog(self.window, shortcut_manager=manager)
        try:
            rows = dlg.rows()
            self.assertEqual(
                len(rows),
                len(SHORTCUT_ORDER) + len(CANVAS_SHORTCUTS),
            )
            self.assertEqual(dlg.table.rowCount(), len(rows))
            labels = [label for label, _key in rows]
            self.assertEqual(len(labels), len(set(labels)), "duplicate dialog options")
            self.assertNotIn("Missing translation", labels)
            for _label, shortcut in rows:
                self.assertNotIn("Missing translation", shortcut)
                self.assertTrue(shortcut.strip())

            by_label = dict(rows)
            for key in SHORTCUT_ORDER:
                label = tr(f"dialog.shortcuts.{key}")
                self.assertIn(label, by_label, f"missing dialog row for {key}")
                expected = display_shortcut(manager.shortcuts[key])
                self.assertEqual(by_label[label], expected)
                action = manager.actions[key]
                self.assertEqual(
                    [normalize_shortcut(seq.toString()) for seq in action.shortcuts()],
                    _normalized_sequences(manager.shortcuts[key]),
                )

            # Canvas-local shortcuts are listed from the same shared definitions.
            self.assertEqual(
                by_label[tr("dialog.shortcuts.radial")],
                "Q",
            )
            self.assertEqual(
                by_label[tr("dialog.shortcuts.flip_h")],
                "H / Shift+H",
            )
            self.assertEqual(
                by_label[tr("dialog.shortcuts.flip_v")],
                "Shift+V",
            )
            self.assertEqual(
                by_label[tr("dialog.shortcuts.rotate")],
                "R / Shift+R",
            )
            self.assertEqual(
                by_label[tr("dialog.shortcuts.scale")],
                "+ / -",
            )
            self.assertEqual(
                by_label[tr("dialog.shortcuts.duplicate")],
                "Ctrl+D",
            )

            gesture_labels = {
                tr("dialog.shortcuts.pan"),
                tr("dialog.shortcuts.zoom"),
            }
            all_combos = []
            for label, shortcut in rows:
                if label in gesture_labels:
                    continue
                for combo in shortcut.split(" / "):
                    normalized = normalize_shortcut(combo)
                    self.assertTrue(normalized, f"empty combo in {label!r}")
                    all_combos.append(normalized)
            duplicates = sorted(
                combo for combo in set(all_combos) if all_combos.count(combo) > 1
            )
            self.assertEqual(duplicates, [], f"duplicate shortcuts: {duplicates}")
            # Plain V belongs only to the Object tool; vertical flip is Shift+V.
            self.assertEqual(all_combos.count("v"), 1)
            self.assertIn("shift+v", all_combos)
            self.assertIn("ctrl+shift+s", all_combos)
            self.assertIn("ctrl+k", all_combos)
            self.assertIn("f11", all_combos)
            self.assertIn("ctrl+,", all_combos)
            self.assertIn("ctrl+a", all_combos)
            self.assertIn("ctrl+x", all_combos)
            self.assertIn("ctrl+c", all_combos)
            self.assertIn("ctrl+v", all_combos)
            self.assertIn("del", all_combos)
            self.assertIn("backspace", all_combos)
        finally:
            dlg.close()
            dlg.deleteLater()
            self.app.processEvents()

    def test_standalone_dialog_localizes_and_has_no_dead_v_flip(self):
        self.localization.set_language("en", persist=False)
        dlg = ShortcutsDialog()
        try:
            rows = dlg.rows()
            self.assertEqual(len(rows), len(SHORTCUT_ORDER) + len(CANVAS_SHORTCUTS))
            mapping = dict(rows)
            self.assertEqual(mapping[tr("dialog.shortcuts.free_object")], "V")
            self.assertEqual(mapping[tr("dialog.shortcuts.flip_v")], "Shift+V")
            self.assertNotEqual(mapping[tr("dialog.shortcuts.free_object")], "V / V")
            self.localization.set_language("pl", persist=False)
            self.app.processEvents()
            self.assertEqual(dlg.windowTitle(), "Skróty klawiszowe")
            pl_rows = dlg.rows()
            self.assertEqual(pl_rows[0], ("Pędzel", "B"))
            self.assertNotIn(
                "Missing translation",
                " ".join(label for label, _key in pl_rows),
            )
            mapping_pl = dict(pl_rows)
            self.assertEqual(
                mapping_pl["Odbicie w pionie (pędzel / zaznaczenie / obiekt / stempel)"],
                "Shift+V",
            )
            self.assertIn("Szukaj polecenia", mapping_pl)
            self.assertEqual(mapping_pl["Szukaj polecenia"], "Ctrl+K")
        finally:
            self.localization.set_language("en", persist=False)
            dlg.close()
            dlg.deleteLater()
            self.app.processEvents()

    def test_shortcut_manager_updates_actions_and_rejects_conflicts(self):
        manager = self.window.shortcut_manager
        manager.set_shortcuts({"copy": "Ctrl+Shift+C", "delete": "Backspace"})
        self.assertEqual(self.window.act_copy.shortcut().toString(), "Ctrl+Shift+C")
        self.assertEqual(
            [seq.toString() for seq in self.window.act_del.shortcuts()],
            ["Backspace"],
        )
        dlg = ShortcutsDialog(self.window, shortcut_manager=manager)
        try:
            mapping = dict(dlg.rows())
            self.assertEqual(mapping[tr("dialog.shortcuts.copy")], "Ctrl+Shift+C")
            self.assertEqual(mapping[tr("dialog.shortcuts.delete")], "Backspace")
        finally:
            dlg.close()
            dlg.deleteLater()
            self.app.processEvents()

        # Conflicts inside a proposed shortcut table are rejected atomically.
        with self.assertRaises(ValueError):
            manager.set_shortcuts({"cut": "Ctrl+Shift+C", "paste": "Ctrl+Shift+C"})
        with self.assertRaises(ValueError):
            manager.set_shortcuts({"copy": "Ctrl+K", "command_search": "Ctrl+K"})
        self.assertEqual(manager.shortcuts["copy"], "Ctrl+Shift+C")
        self.assertEqual(manager.shortcuts["cut"], "Ctrl+X")
        self.assertEqual(manager.shortcuts["paste"], "Ctrl+V")
        self.assertEqual(self.window.act_paste.shortcut().toString(), "Ctrl+V")
        self.assertEqual(self.window.act_cut.shortcut().toString(), "Ctrl+X")
        self.assertEqual(self.window.act_command_search.shortcut().toString(), "Ctrl+K")

        # Control keys are applied through the manager, not hardcoded on actions.
        self.assertEqual(manager.shortcuts["command_search"], "Ctrl+K")
        self.assertEqual(self.window.act_command_search.shortcut().toString(), "Ctrl+K")
        self.assertEqual(manager.shortcuts["select_all"], "Ctrl+A")
        self.assertEqual(self.window.act_select_all.shortcut().toString(), "Ctrl+A")
        self.assertEqual(manager.shortcuts["preferences"], "Ctrl+,")
        self.assertEqual(self.window.act_prefs.shortcut().toString(), "Ctrl+,")

    def test_layout_canvas_uses_widget_scoped_tool_shortcuts(self):
        tool_actions = self.window.tool_shortcut_actions
        self.assertTrue(tool_actions)
        for action in tool_actions.values():
            self.assertEqual(
                action.shortcutContext(),
                Qt.ShortcutContext.WidgetWithChildrenShortcut,
            )
        self.assertIs(self.window.canvas, tool_actions["brush"].parent())
        # Canvas key handling belongs to MapCanvas, not the main window text paths.
        self.assertTrue(hasattr(MapCanvas, "keyPressEvent"))
        self.assertTrue(
            hasattr(self.window.canvas, "_flip_horizontal")
            and hasattr(self.window.canvas, "_flip_vertical")
        )


if __name__ == "__main__":
    unittest.main()
