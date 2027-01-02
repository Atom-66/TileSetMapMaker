# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Regression tests for recursive layer-group deletion and subtree Undo/Redo."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QMessageBox

from tileset_map_maker.core.history import HistoryManager, LayerRemoveCommand
from tileset_map_maker.core.localization import get_localization, tr
from tileset_map_maker.models.layer import CollisionObject, ItemType, Layer, MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui.layer_panel import LayerPanel


def _tile(asset_id: str, col: int, row: int, item_type: ItemType = ItemType.TILE) -> MapItem:
    return MapItem(
        asset_id=asset_id,
        col=col,
        row=row,
        item_type=item_type,
        source_x=0,
        source_y=0,
        source_w=32,
        source_h=32,
        dest_w=32,
        dest_h=32,
    )


def _assert_no_orphans(test_case, map_model) -> None:
    ids = {layer.id for layer in map_model.layers}
    for layer in map_model.layers:
        test_case.assertTrue(
            layer.group_id is None or layer.group_id in ids,
            f"Layer '{layer.name}' references missing group {layer.group_id}",
        )


class TestLayerGroupDeleteUndo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        get_localization().set_language("en", persist=False)
        self.project = Project(map_width=10, map_height=8, tile_size=32)
        self.map_model = self.project.get_active_map()
        self.history = HistoryManager()
        self.base_layer = self.map_model.layers[0]

    def _build_subtree(self):
        m = self.map_model
        group = m.add_group("Scene")
        child = m.add_layer("Ground", group_id=group.id)
        subgroup = m.add_group("Details", parent_group_id=group.id)
        grandchild = m.add_layer("Roof", group_id=subgroup.id)

        child.visible = False
        child.locked = True
        child.opacity = 0.6
        child.blend_mode = "multiply"
        child.properties = {"tag": "ground"}
        child.set_tile(1, 2, _tile("ground-asset", 1, 2))
        child.add_object(_tile("prop-asset", 3, 4, ItemType.OBJECT))
        child.add_collision(CollisionObject(64, 32, 32, 32, blocking=True))

        grandchild.set_tile(5, 5, _tile("roof-asset", 5, 5))
        grandchild.add_object(_tile("roof-prop", 6, 6, ItemType.OBJECT))
        grandchild.add_collision(CollisionObject(32, 32, 16, 16, trigger=True))
        return group, child, subgroup, grandchild

    def _delete_with_history(self, layer_id: str):
        cmd = LayerRemoveCommand(self.project, layer_id)
        cmd.execute()
        self.history.push(cmd)
        return cmd

    def test_remove_group_removes_full_subtree_and_leaves_no_orphans(self):
        group, child, subgroup, grandchild = self._build_subtree()
        self.map_model.set_active_layer(grandchild.id)
        self.map_model.isolate_layer(grandchild.id)

        self.assertTrue(self.map_model.remove_layer(group.id))

        remaining_ids = {layer.id for layer in self.map_model.layers}
        self.assertEqual(remaining_ids, {self.base_layer.id})
        self.assertIsNone(self.map_model.get_layer(group.id))
        self.assertIsNone(self.map_model.get_layer(child.id))
        self.assertIsNone(self.map_model.get_layer(subgroup.id))
        self.assertIsNone(self.map_model.get_layer(grandchild.id))
        self.assertIsNone(self.map_model.isolated_layer_id)
        self.assertEqual(self.map_model.active_layer_id, self.base_layer.id)
        _assert_no_orphans(self, self.map_model)

    def test_remove_layer_refuses_when_only_one_layer_left(self):
        only_layer = self.map_model.layers[0]
        before = list(self.map_model.layers)
        self.assertFalse(self.map_model.remove_layer(only_layer.id))
        self.assertEqual(self.map_model.layers, before)

    def test_delete_group_and_undo_restores_subtree_content_order_and_active(self):
        group, child, subgroup, grandchild = self._build_subtree()
        # Put siblings around the subtree so restoring original flat order is verified.
        after_sibling = self.map_model.add_layer("After Sibling")
        self.assertEqual(self.map_model.layers[0], self.base_layer)
        self.map_model.set_active_layer(grandchild.id)

        order_before = [layer.id for layer in self.map_model.layers]
        self.assertTrue(self.project.is_modified is False)

        self._delete_with_history(group.id)

        self.assertTrue(self.project.is_modified)
        self.assertTrue(self.map_model.is_modified)
        removed_ids = {group.id, child.id, subgroup.id, grandchild.id}
        remaining_ids = {layer.id for layer in self.map_model.layers}
        self.assertTrue(removed_ids.isdisjoint(remaining_ids))
        self.assertIn(self.base_layer.id, remaining_ids)
        self.assertIn(after_sibling.id, remaining_ids)
        _assert_no_orphans(self, self.map_model)

        self.assertTrue(self.history.undo())
        self.assertEqual([layer.id for layer in self.map_model.layers], order_before)
        self.assertEqual(self.map_model.active_layer_id, grandchild.id)
        _assert_no_orphans(self, self.map_model)

        restored_group = self.map_model.get_layer(group.id)
        restored_child = self.map_model.get_layer(child.id)
        restored_subgroup = self.map_model.get_layer(subgroup.id)
        restored_grandchild = self.map_model.get_layer(grandchild.id)
        self.assertTrue(restored_group.is_group)
        self.assertEqual(restored_group.name, "Scene")
        self.assertEqual(restored_child.group_id, group.id)
        self.assertEqual(restored_subgroup.group_id, group.id)
        self.assertEqual(restored_grandchild.group_id, subgroup.id)

        self.assertFalse(restored_child.visible)
        self.assertTrue(restored_child.locked)
        self.assertAlmostEqual(restored_child.opacity, 0.6, places=3)
        self.assertEqual(restored_child.blend_mode, "multiply")
        self.assertEqual(restored_child.properties, {"tag": "ground"})
        self.assertIn((1, 2), restored_child.tiles)
        self.assertEqual(restored_child.get_tile(1, 2).asset_id, "ground-asset")
        self.assertEqual(len(restored_child.objects), 1)
        self.assertEqual(restored_child.objects[0].asset_id, "prop-asset")
        self.assertEqual(len(restored_child.collisions), 1)
        self.assertTrue(restored_child.collisions[0].blocking)
        self.assertIn((5, 5), restored_grandchild.tiles)
        self.assertEqual(len(restored_grandchild.objects), 1)
        self.assertTrue(restored_grandchild.collisions[0].trigger)

        # Redo removes the whole subtree again, Undo restores it again.
        self.assertTrue(self.history.redo())
        remaining_ids = {layer.id for layer in self.map_model.layers}
        self.assertTrue(removed_ids.isdisjoint(remaining_ids))
        self.assertEqual(len(self.map_model.layers), 2)
        _assert_no_orphans(self, self.map_model)

        self.assertTrue(self.history.undo())
        self.assertEqual([layer.id for layer in self.map_model.layers], order_before)
        self.assertEqual(self.map_model.active_layer_id, grandchild.id)
        self.assertIn((1, 2), self.map_model.get_layer(child.id).tiles)
        self.assertIn((5, 5), self.map_model.get_layer(grandchild.id).tiles)

    def test_delete_empty_group_undo_redo(self):
        group = self.map_model.add_group("Empty")
        order_before = [layer.id for layer in self.map_model.layers]

        self._delete_with_history(group.id)
        self.assertIsNone(self.map_model.get_layer(group.id))
        self.assertEqual(len(self.map_model.layers), len(order_before) - 1)
        _assert_no_orphans(self, self.map_model)

        self.assertTrue(self.history.undo())
        self.assertEqual([layer.id for layer in self.map_model.layers], order_before)
        restored = self.map_model.get_layer(group.id)
        self.assertIsNotNone(restored)
        self.assertTrue(restored.is_group)
        self.assertEqual(restored.name, "Empty")

        self.assertTrue(self.history.redo())
        self.assertIsNone(self.map_model.get_layer(group.id))

    def test_group_only_root_with_children_restores_after_undo(self):
        group, child, subgroup, grandchild = self._build_subtree()
        # Remove the default base layer so the group subtree is all that remains.
        self.assertTrue(self.map_model.remove_layer(self.base_layer.id))
        self.assertEqual(
            [layer.id for layer in self.map_model.layers],
            [group.id, child.id, subgroup.id, grandchild.id],
        )
        self.map_model.set_active_layer(child.id)
        order_before = [layer.id for layer in self.map_model.layers]
        removed_ids = set(order_before)

        self._delete_with_history(group.id)
        # Minimum-one-layer rule creates a placeholder layer when the map empties.
        self.assertEqual(len(self.map_model.layers), 1)
        placeholder = self.map_model.layers[0]
        self.assertNotIn(placeholder.id, removed_ids)
        self.assertFalse(placeholder.is_group)
        self.assertEqual(self.map_model.active_layer_id, placeholder.id)
        _assert_no_orphans(self, self.map_model)

        self.assertTrue(self.history.undo())
        self.assertEqual([layer.id for layer in self.map_model.layers], order_before)
        self.assertIsNone(self.map_model.get_layer(placeholder.id))
        self.assertEqual(self.map_model.active_layer_id, child.id)
        self.assertIn((1, 2), self.map_model.get_layer(child.id).tiles)
        self.assertIn((5, 5), self.map_model.get_layer(grandchild.id).tiles)

        self.assertTrue(self.history.redo())
        self.assertEqual(len(self.map_model.layers), 1)
        self.assertFalse(self.map_model.layers[0].is_group)
        self.assertIsNone(self.map_model.get_layer(group.id))
        self.assertIsNone(self.map_model.get_layer(grandchild.id))

        self.assertTrue(self.history.undo())
        self.assertEqual([layer.id for layer in self.map_model.layers], order_before)
        self.assertIn((1, 2), self.map_model.get_layer(child.id).tiles)
        self.assertIn((5, 5), self.map_model.get_layer(grandchild.id).tiles)

    def test_single_layer_delete_undo_regression(self):
        extra = self.map_model.add_layer("Extra")
        extra.set_tile(2, 2, _tile("ground-asset", 2, 2))
        order_before = [layer.id for layer in self.map_model.layers]
        self.map_model.set_active_layer(extra.id)

        self._delete_with_history(extra.id)
        self.assertIsNone(self.map_model.get_layer(extra.id))
        self.assertNotEqual(self.map_model.active_layer_id, extra.id)

        self.assertTrue(self.history.undo())
        self.assertEqual([layer.id for layer in self.map_model.layers], order_before)
        self.assertEqual(self.map_model.active_layer_id, extra.id)
        self.assertIn((2, 2), self.map_model.get_layer(extra.id).tiles)

    def _find_tree_item(self, layer_id: str):
        def walk(item):
            if item.data(0, Qt.ItemDataRole.UserRole) == layer_id:
                return item
            for idx in range(item.childCount()):
                found = walk(item.child(idx))
                if found is not None:
                    return found
            return None

        for idx in range(self.panel.tree_widget.topLevelItemCount()):
            found = walk(self.panel.tree_widget.topLevelItem(idx))
            if found is not None:
                return found
        return None

    def _tree_layer_ids(self):
        ids = []

        def walk(item):
            ids.append(item.data(0, Qt.ItemDataRole.UserRole))
            for idx in range(item.childCount()):
                walk(item.child(idx))

        for idx in range(self.panel.tree_widget.topLevelItemCount()):
            walk(self.panel.tree_widget.topLevelItem(idx))
        return ids

    def test_panel_delete_group_confirmation_and_undo_refreshes_tree(self):
        group, child, subgroup, grandchild = self._build_subtree()
        self.panel = LayerPanel(self.project, self.history)
        self.addCleanup(self.panel.close)
        self.map_model.set_active_layer(grandchild.id)
        self.panel.refresh_layers()

        group_item = self._find_tree_item(group.id)
        self.assertIsNotNone(group_item)
        self.panel.tree_widget.setCurrentItem(group_item)

        changes = []
        self.panel.layer_changed.connect(lambda: changes.append("changed"))

        with patch(
            "tileset_map_maker.ui.layer_panel.QMessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ) as question:
            self.panel._delete_layer()

        question.assert_called_once()
        args = question.call_args.args
        self.assertEqual(
            args[2],
            tr("layer.delete_group_confirm", name=group.name),
        )
        self.assertEqual(len(self.history.undo_stack), 1)
        self.assertTrue(changes)
        tree_ids = self._tree_layer_ids()
        for removed_id in (group.id, child.id, subgroup.id, grandchild.id):
            self.assertNotIn(removed_id, tree_ids)
        self.assertIn(self.base_layer.id, tree_ids)
        _assert_no_orphans(self, self.map_model)

        self.assertTrue(self.history.undo())
        tree_ids = self._tree_layer_ids()
        for restored_id in (group.id, child.id, subgroup.id, grandchild.id):
            self.assertIn(restored_id, tree_ids)
        # Nested descendants stay attached to their parent widgets after refresh.
        self.assertIsNotNone(self._find_tree_item(group.id).child(0))
        subgroup_item = self._find_tree_item(subgroup.id)
        self.assertIsNotNone(subgroup_item.child(0))
        self.assertEqual(
            subgroup_item.child(0).data(0, Qt.ItemDataRole.UserRole),
            grandchild.id,
        )
        self.assertEqual(self.map_model.active_layer_id, grandchild.id)

        self.assertTrue(self.history.redo())
        tree_ids = self._tree_layer_ids()
        for removed_id in (group.id, child.id, subgroup.id, grandchild.id):
            self.assertNotIn(removed_id, tree_ids)

    def test_panel_delete_group_cancel_keeps_subtree(self):
        group, child, subgroup, grandchild = self._build_subtree()
        self.panel = LayerPanel(self.project, self.history)
        self.addCleanup(self.panel.close)
        self.panel.refresh_layers()
        self.panel.tree_widget.setCurrentItem(self._find_tree_item(group.id))

        with patch(
            "tileset_map_maker.ui.layer_panel.QMessageBox.question",
            return_value=QMessageBox.StandardButton.No,
        ):
            self.panel._delete_layer()

        self.assertEqual(len(self.history.undo_stack), 0)
        for kept_id in (group.id, child.id, subgroup.id, grandchild.id):
            self.assertIsNotNone(self.map_model.get_layer(kept_id))


if __name__ == "__main__":
    unittest.main()
