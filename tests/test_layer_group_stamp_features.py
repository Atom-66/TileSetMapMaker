# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Focused tests for layer group duplication/copy-paste and stamps created from groups."""

import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QPixmap
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.history import HistoryManager
from tileset_map_maker.core.layer_group_stamp import build_stamp_from_group
from tileset_map_maker.core.localization import get_localization
from tileset_map_maker.core.project_io import ProjectIO
from tileset_map_maker.core.stamp_manager import StampManager
from tileset_map_maker.core.tools.base import ToolContext
from tileset_map_maker.core.tools.select_tool import StampTool
from tileset_map_maker.models.asset import Asset, AssetType, TilesetConfig
from tileset_map_maker.models.layer import CollisionObject, ItemType, Layer, MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.models.stamp import StampLayerData, StampPreset
from tileset_map_maker.ui.dialogs.stamp_dialogs import CreateStampFromGroupDialog
from tileset_map_maker.ui.layer_panel import LayerPanel


class TestLayerGroupFeatures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        get_localization().set_language("en", persist=False)
        self._tmp = tempfile.TemporaryDirectory()
        self.project = Project(map_width=10, map_height=8, tile_size=32)
        self.history = HistoryManager()
        self.assets = AssetManager()
        self.ground_asset = self._make_colored_asset("ground", QColor("red"))
        self.roof_asset = self._make_colored_asset("roof", QColor("blue"))
        self.hidden_asset = self._make_colored_asset("hidden", QColor("green"))
        self.panel = LayerPanel(self.project, self.history)
        self.panel.asset_manager = self.assets

    def tearDown(self):
        self.panel.close()
        self._tmp.cleanup()

    def _make_colored_asset(self, name: str, color: QColor) -> Asset:
        path = os.path.join(self._tmp.name, f"{name}.png")
        pm = QPixmap(32, 32)
        pm.fill(color)
        self.assertTrue(pm.save(path))
        asset = Asset(
            name=name,
            file_path=path,
            asset_type=AssetType.TILESET,
            width=32,
            height=32,
            tileset_config=TilesetConfig(tile_width=32, tile_height=32),
        )
        self.assets.assets[asset.id] = asset
        return asset

    def _tile(self, asset: Asset, col: int = 0, row: int = 0, **kwargs) -> MapItem:
        params = dict(
            asset_id=asset.id,
            col=col,
            row=row,
            item_type=ItemType.TILE,
            source_x=0,
            source_y=0,
            source_w=32,
            source_h=32,
            dest_w=32,
            dest_h=32,
        )
        params.update(kwargs)
        return MapItem(**params)

    def _build_nested_group(self):
        active_map = self.project.get_active_map()
        root = active_map.add_group("Scene")
        subgroup = active_map.add_group("Details", parent_group_id=root.id)
        layer_a = active_map.add_layer("Ground", group_id=root.id)
        layer_b = active_map.add_layer("Roof", group_id=subgroup.id)
        layer_a.visible = False
        layer_a.locked = True
        layer_a.opacity = 0.55
        layer_a.blend_mode = "multiply"
        layer_a.auto_tiling_enabled = False
        layer_a.properties = {"tag": "base"}

        item = self._tile(
            self.ground_asset,
            2,
            3,
            animation={"enabled": True, "fps": 4, "frames": [{"asset_id": self.ground_asset.id}]},
            pixel_edits={"0,0": "#ff0000"},
            group_id="anim-sync-1",
            properties={"surface": "grass"},
        )
        layer_a.set_tile(2, 3, item)
        layer_a.add_object(self._tile(self.roof_asset, 4, 4, item_type=ItemType.OBJECT))
        layer_a.add_collision(CollisionObject(64, 96, 32, 32, blocking=True))

        layer_b.set_tile(4, 3, self._tile(self.roof_asset, 4, 3))
        layer_b.set_tile(5, 4, self._tile(self.roof_asset, 5, 4))
        return root, subgroup, layer_a, layer_b

    def test_duplicate_nested_group_unique_ids_and_deep_copy(self):
        root, subgroup, layer_a, layer_b = self._build_nested_group()
        self.panel.refresh_layers()
        history_before = len(self.history.undo_stack)
        clones = self.panel.duplicate_selected_group(root.id)
        self.assertIsNotNone(clones)
        self.assertEqual(len(self.history.undo_stack), history_before + 1)
        self.assertEqual(len(clones), 4)

        all_layers = self.project.layers
        clone_ids = {layer.id for layer in clones}
        original_ids = {root.id, subgroup.id, layer_a.id, layer_b.id}
        self.assertTrue(clone_ids.isdisjoint(original_ids))
        self.assertEqual(len(clone_ids), 4)

        clone_by_name = {layer.name: layer for layer in clones}
        self.assertIn("Scene (Copy)", clone_by_name)
        clone_root = clone_by_name["Scene (Copy)"]
        clone_sub = clone_by_name["Details"]
        clone_a = clone_by_name["Ground"]
        clone_b = clone_by_name["Roof"]
        self.assertIsNone(clone_root.group_id)
        self.assertTrue(clone_root.is_group)
        self.assertEqual(clone_sub.group_id, clone_root.id)
        self.assertEqual(clone_a.group_id, clone_root.id)
        self.assertEqual(clone_b.group_id, clone_sub.id)
        self.assertNotEqual(clone_sub.id, subgroup.id)

        # Properties, visibility, lock, opacity and blend mode preserved
        self.assertFalse(clone_a.visible)
        self.assertTrue(clone_a.locked)
        self.assertAlmostEqual(clone_a.opacity, 0.55, places=3)
        self.assertEqual(clone_a.blend_mode, "multiply")
        self.assertFalse(clone_a.auto_tiling_enabled)
        self.assertEqual(clone_a.properties, {"tag": "base"})

        # Content preserved but never shared
        cloned_item = clone_a.get_tile(2, 3)
        self.assertIsNotNone(cloned_item)
        self.assertEqual(cloned_item.asset_id, self.ground_asset.id)
        self.assertIsNot(cloned_item, layer_a.get_tile(2, 3))
        self.assertNotEqual(cloned_item.id, layer_a.get_tile(2, 3).id)
        self.assertNotEqual(cloned_item.group_id, "anim-sync-1")
        self.assertEqual(cloned_item.get_property("surface"), "grass")
        cloned_item.animation["fps"] = 12
        cloned_item.pixel_edits["0,0"] = "#00ff00"
        self.assertEqual(layer_a.get_tile(2, 3).animation["fps"], 4)
        self.assertEqual(layer_a.get_tile(2, 3).pixel_edits["0,0"], "#ff0000")
        self.assertEqual(cloned_item.pixel_edits["0,0"], "#00ff00")
        self.assertEqual(len(clone_a.objects), 1)
        self.assertIsNot(clone_a.objects[0], layer_a.objects[0])
        self.assertNotEqual(clone_a.objects[0].id, layer_a.objects[0].id)
        self.assertEqual(len(clone_a.collisions), 1)
        self.assertIsNot(clone_a.collisions[0], layer_a.collisions[0])
        self.assertNotEqual(clone_a.collisions[0].id, layer_a.collisions[0].id)
        self.assertIn((4, 3), clone_b.tiles)
        self.assertIn((5, 4), clone_b.tiles)

        # Whole operation is a single Undo/Redo step
        prev_active = self.project.get_active_map().layers[0].id
        self.assertTrue(self.history.undo())
        remaining_ids = {layer.id for layer in self.project.layers}
        self.assertTrue(clone_ids.isdisjoint(remaining_ids))
        self.assertTrue(original_ids.issubset(remaining_ids))
        self.assertNotEqual(self.project.active_layer_id, clone_b.id)
        self.assertTrue(self.history.redo())
        restored_ids = {layer.id for layer in self.project.layers}
        self.assertTrue(clone_ids.issubset(restored_ids))
        self.assertEqual(self.project.get_layer(clone_sub.id).group_id, clone_root.id)

    def test_copy_paste_group_between_maps_and_undo(self):
        root, subgroup, layer_a, layer_b = self._build_nested_group()
        self.panel.refresh_layers()
        self.assertTrue(self.panel.copy_selected_group(root.id))
        self.assertTrue(self.panel.has_group_clipboard())

        second = self.project.add_map("Second", width=10, height=8, tile_size=32)
        self.project.set_active_map(second.id)
        self.panel.set_project(self.project)
        self.assertEqual(len(second.layers), 1)

        clones = self.panel.paste_group(to_root=True)
        self.assertIsNotNone(clones)
        self.assertEqual(len(clones), 4)
        self.assertEqual(len(self.history.undo_stack), 1)
        pasted_root = next(layer for layer in clones if layer.name == "Scene")
        pasted_sub = next(layer for layer in clones if layer.name == "Details")
        pasted_a = next(layer for layer in clones if layer.name == "Ground")
        pasted_b = next(layer for layer in clones if layer.name == "Roof")
        self.assertTrue(pasted_root.is_group)
        self.assertEqual(pasted_sub.group_id, pasted_root.id)
        self.assertEqual(pasted_a.group_id, pasted_root.id)
        self.assertEqual(pasted_b.group_id, pasted_sub.id)
        self.assertTrue({l.id for l in clones}.isdisjoint({root.id, subgroup.id, layer_a.id, layer_b.id}))
        self.assertIn((2, 3), pasted_a.tiles)
        self.assertIn((4, 3), pasted_b.tiles)

        # Paste as child of an existing group
        container = second.add_group("Container")
        self.panel.refresh_layers()
        nested = self.panel.paste_group(container.id)
        self.assertIsNotNone(nested)
        nested_root = next(layer for layer in nested if layer.name == "Scene")
        self.assertEqual(nested_root.group_id, container.id)
        self.assertNotEqual(nested_root.id, pasted_root.id)

        # Undo last paste only
        self.assertTrue(self.history.undo())
        self.assertIsNone(second.get_layer(nested_root.id))
        self.assertIsNotNone(second.get_layer(pasted_root.id))
        self.assertTrue(self.history.redo())
        self.assertIsNotNone(second.get_layer(nested_root.id))

        # Undo original paste restores empty second map (keeping container), then redo
        self.history.undo()
        self.history.undo()
        self.assertIsNone(second.get_layer(pasted_root.id))
        self.assertIsNotNone(second.get_layer(container.id))
        self.history.redo()
        self.history.redo()
        self.assertIsNotNone(second.get_layer(pasted_root.id))

    def test_paste_rejects_missing_assets_or_tile_size_mismatch(self):
        root, *_ = self._build_nested_group()
        self.panel.refresh_layers()
        self.assertTrue(self.panel.copy_selected_group(root.id))

        # Tile size mismatch blocks paste
        other = self.project.add_map("Big", width=5, height=5, tile_size=48)
        self.project.set_active_map(other.id)
        self.panel.set_project(self.project)
        with patch("tileset_map_maker.ui.layer_panel.QMessageBox.warning") as warn:
            self.assertIsNone(self.panel.paste_group(to_root=True))
            warn.assert_called_once()
        self.assertEqual(len(other.layers), 1)

        # Missing asset blocks paste on compatible map
        target = self.project.add_map("Compat", width=10, height=8, tile_size=32)
        self.project.set_active_map(target.id)
        self.panel.set_project(self.project)
        self.assets.assets.pop(self.ground_asset.id)
        with patch("tileset_map_maker.ui.layer_panel.QMessageBox.warning") as warn:
            self.assertIsNone(self.panel.paste_group(to_root=True))
            warn.assert_called_once()
        self.assertEqual(len(target.layers), 1)

    def _build_stamp_group(self):
        active_map = self.project.get_active_map()
        group = active_map.add_group("Cottage")
        sub = active_map.add_group("RoofGroup", parent_group_id=group.id)
        ground = active_map.add_layer("Ground", group_id=group.id)
        roof = active_map.add_layer("Roof", group_id=sub.id)
        hidden = active_map.add_layer("Hidden", group_id=group.id)
        empty = active_map.add_layer("Empty", group_id=group.id)
        hidden.visible = False
        ground.opacity = 0.75
        ground.blend_mode = "overlay"
        ground.set_tile(2, 3, self._tile(self.ground_asset, 2, 3))
        ground.set_tile(5, 4, self._tile(self.ground_asset, 5, 4))
        roof.set_tile(4, 3, self._tile(self.roof_asset, 4, 3))
        hidden.set_tile(0, 0, self._tile(self.hidden_asset, 0, 0))
        return group, sub, ground, roof, hidden, empty

    def test_build_stamp_from_group_tight_bounds_hidden_and_flat(self):
        group, sub, ground, roof, hidden, empty = self._build_stamp_group()
        map_model = self.project.get_active_map()

        stamp = build_stamp_from_group(
            map_model,
            group.id,
            "Cottage",
            folder="Buildings",
            tight_bounds=True,
            asset_manager=self.assets,
        )
        self.assertIsNotNone(stamp)
        self.assertEqual((stamp.width, stamp.height), (4, 2))
        self.assertEqual(stamp.tile_size, 32)
        self.assertEqual(stamp.folder, "Buildings")
        self.assertEqual(stamp.layer_count, 2)
        names = [layer.name for layer in stamp.layers]
        self.assertEqual(names, ["Ground", "Roof"])
        self.assertNotIn("Hidden", names)
        self.assertNotIn("Empty", names)
        ground_sl = stamp.layers[0]
        roof_sl = stamp.layers[1]
        self.assertEqual(ground_sl.group_path, "")
        self.assertEqual(roof_sl.group_path, "RoofGroup")
        self.assertAlmostEqual(ground_sl.opacity, 0.75, places=3)
        self.assertEqual(ground_sl.blend_mode, "overlay")
        self.assertTrue(ground_sl.visible)
        self.assertIn((0, 0), ground_sl.items)
        self.assertIn((3, 1), ground_sl.items)
        self.assertIn((2, 0), roof_sl.items)
        self.assertEqual(ground_sl.items[(0, 0)].col, 0)
        self.assertEqual(ground_sl.items[(0, 0)].row, 0)
        self.assertTrue(self.ground_asset.id in stamp.referenced_asset_ids())

        whole = build_stamp_from_group(
            map_model, group.id, "Whole", tight_bounds=False, asset_manager=self.assets
        )
        self.assertEqual((whole.width, whole.height), (map_model.map_width, map_model.map_height))

        with_hidden = build_stamp_from_group(
            map_model,
            group.id,
            "WithHidden",
            include_hidden=True,
            asset_manager=self.assets,
        )
        self.assertEqual([l.name for l in with_hidden.layers], ["Ground", "Roof", "Hidden"])
        hidden_layer = with_hidden.layers[2]
        self.assertFalse(hidden_layer.visible)
        self.assertEqual((with_hidden.width, with_hidden.height), (6, 5))
        self.assertIn((0, 0), hidden_layer.items)

        kept = build_stamp_from_group(
            map_model,
            group.id,
            "KeepEmpty",
            keep_empty=True,
            asset_manager=self.assets,
        )
        self.assertEqual([l.name for l in kept.layers], ["Ground", "Roof", "Empty"])

        flat = build_stamp_from_group(
            map_model, group.id, "Flat", flatten=True, asset_manager=self.assets
        )
        self.assertEqual(flat.layer_count, 1)
        self.assertEqual((flat.width, flat.height), (4, 2))
        self.assertEqual(flat.layers[0].name, "Cottage")
        self.assertEqual(len(flat.layers[0].items), 3)
        self.assertEqual(flat.layers[0].items[(2, 0)].asset_id, self.roof_asset.id)

        # Nested group path flattening does not mutate original layers
        self.assertEqual(ground.get_tile(2, 3).col, 2)

    def test_group_stamp_thumbnail_composites_visible_layers_only(self):
        group, *_ = self._build_stamp_group()
        map_model = self.project.get_active_map()
        stamp = build_stamp_from_group(
            map_model, group.id, "Thumb", tight_bounds=True, asset_manager=self.assets
        )
        pm = StampManager.render_preset_thumbnail(stamp, self.assets, size=96)
        self.assertFalse(pm.isNull())
        img = pm.toImage()
        colors = {
            img.pixelColor(x, y).name()
            for y in range(img.height())
            for x in range(img.width())
            if img.pixelColor(x, y).alpha() > 80
        }
        reds = [img.pixelColor(x, y) for y in range(img.height()) for x in range(img.width())
                if img.pixelColor(x, y).alpha() > 80 and img.pixelColor(x, y).red() > 150
                and img.pixelColor(x, y).green() < 60 and img.pixelColor(x, y).blue() < 60]
        blues = [img.pixelColor(x, y) for y in range(img.height()) for x in range(img.width())
                 if img.pixelColor(x, y).alpha() > 80 and img.pixelColor(x, y).blue() > 150
                 and img.pixelColor(x, y).red() < 60]
        greens = [img.pixelColor(x, y) for y in range(img.height()) for x in range(img.width())
                  if img.pixelColor(x, y).alpha() > 40 and img.pixelColor(x, y).green() > 100
                  and img.pixelColor(x, y).red() < 80 and img.pixelColor(x, y).blue() < 80]
        self.assertTrue(reds, colors)
        self.assertTrue(blues, colors)
        self.assertFalse(greens, colors)

        stamp_with_hidden = build_stamp_from_group(
            map_model, group.id, "ThumbHidden", include_hidden=True, asset_manager=self.assets
        )
        pm2 = StampManager.render_preset_thumbnail(stamp_with_hidden, self.assets, size=96)
        img2 = pm2.toImage()
        greens2 = [img2.pixelColor(x, y) for y in range(img2.height()) for x in range(img2.width())
                   if img2.pixelColor(x, y).alpha() > 40 and img2.pixelColor(x, y).green() > 100
                   and img2.pixelColor(x, y).red() < 80 and img2.pixelColor(x, y).blue() < 80]
        self.assertFalse(greens2)

    def test_create_stamp_from_group_dialog_options_and_preview(self):
        group, *_ = self._build_stamp_group()
        manager = StampManager(storage_path=os.path.join(self._tmp.name, "stamps.json"), project=self.project)
        manager.create_folder("Buildings/Sub")
        dlg = CreateStampFromGroupDialog(
            map_model=self.project.get_active_map(),
            group=group,
            stamp_manager=manager,
            asset_manager=self.assets,
        )
        try:
            self.assertEqual(dlg.edit_name.text(), "Cottage")
            self.assertEqual(dlg.combo_bounds.currentData(), "tight")
            self.assertEqual(dlg.combo_mode.currentData(), "layers")
            self.assertFalse(dlg.chk_include_hidden.isChecked())
            self.assertFalse(dlg.chk_keep_empty.isChecked())
            folder_items = [dlg.cmb_folder.itemText(i) for i in range(dlg.cmb_folder.count())]
            self.assertIn("Buildings/Sub", folder_items)
            self.assertIsNotNone(dlg.preview_label.pixmap())
            self.assertFalse(dlg.preview_label.pixmap().isNull())

            dlg.edit_name.setText("My Cottage")
            dlg.cmb_folder.setCurrentText("Buildings/Sub")
            dlg.cmb_scope.setCurrentIndex(dlg.cmb_scope.findData("project"))
            preset = dlg.build_preset()
            self.assertEqual(preset.name, "My Cottage")
            self.assertEqual(preset.folder, "Buildings/Sub")
            self.assertEqual(preset.scope, "project")
            self.assertEqual(preset.layer_count, 2)

            dlg.combo_mode.setCurrentIndex(dlg.combo_mode.findData("flat"))
            self.assertEqual(dlg.build_preset().layer_count, 1)
            dlg.combo_bounds.setCurrentIndex(dlg.combo_bounds.findData("whole_map"))
            flat_whole = dlg.build_preset()
            self.assertEqual((flat_whole.width, flat_whole.height), (10, 8))
            dlg.chk_include_hidden.setChecked(True)
            dlg.combo_mode.setCurrentIndex(dlg.combo_mode.findData("layers"))
            self.assertIn("Hidden", [l.name for l in dlg.build_preset().layers])
        finally:
            dlg.close()

    def test_group_stamp_place_on_map_with_groups_opacity_and_undo_redo(self):
        group, *_ = self._build_stamp_group()
        map_model = self.project.get_active_map()
        # Add animation and pixel edits to a source tile to verify they survive the stamp round-trip.
        ground = next(l for l in map_model.layers if l.name == "Ground")
        tile = ground.get_tile(2, 3)
        tile.animation = {"enabled": True, "fps": 6, "frames": [{"asset_id": self.ground_asset.id}]}
        tile.pixel_edits = {"0,0": "#abcdef"}

        stamp = build_stamp_from_group(
            map_model, group.id, "PlacedCottage", tight_bounds=True, asset_manager=self.assets
        )
        manager = StampManager(storage_path=os.path.join(self._tmp.name, "stamps.json"), project=self.project)
        manager.add_stamp(stamp, asset_manager=self.assets)
        self.assertIn(stamp.id, manager.stamps)

        target = Project(map_width=12, map_height=10, tile_size=32)
        target_map = target.get_active_map()
        target_assets = AssetManager()
        for asset in (self.ground_asset, self.roof_asset):
            target_assets.assets[asset.id] = asset
        history = HistoryManager()
        ctx = ToolContext(target, target_assets, history, target.get_active_layer(), stamp_manager=manager)
        tool = StampTool()
        tool.layer_mapping_resolver = lambda s, c: {
            idx: {"action": "create"} for idx in range(len(s.layers))
        }
        tool.on_press(1, 1, ctx)
        self.assertEqual(len(history.undo_stack), 1)

        ground_layer = next(l for l in target_map.layers if l.name == "Ground")
        roof_layer = next(l for l in target_map.layers if l.name == "Roof")
        roof_group = next(l for l in target_map.layers if l.is_group and l.name == "RoofGroup")
        self.assertEqual(roof_layer.group_id, roof_group.id)
        self.assertAlmostEqual(ground_layer.opacity, 0.75, places=3)
        self.assertEqual(ground_layer.blend_mode, "overlay")
        self.assertTrue(roof_layer.visible)
        placed = ground_layer.get_tile(1, 1)
        self.assertIsNotNone(placed)
        self.assertEqual(placed.asset_id, self.ground_asset.id)
        self.assertEqual(placed.animation["fps"], 6)
        self.assertEqual(placed.pixel_edits["0,0"], "#abcdef")
        self.assertIsNotNone(roof_layer.get_tile(3, 1))

        # Single Undo removes all tiles AND created layers/groups
        self.assertTrue(history.undo())
        self.assertIsNone(target_map.get_layer(ground_layer.id))
        self.assertIsNone(target_map.get_layer(roof_layer.id))
        self.assertIsNone(target_map.get_layer(roof_group.id))
        self.assertEqual(len(target_map.layers), 1)

        # Redo restores layers, group hierarchy and tiles
        self.assertTrue(history.redo())
        self.assertIsNotNone(target_map.get_layer(ground_layer.id))
        self.assertIsNotNone(target_map.get_layer(roof_group.id))
        self.assertIsNotNone(target_map.get_layer(ground_layer.id).get_tile(1, 1))
        self.assertEqual(target_map.get_layer(roof_layer.id).group_id, roof_group.id)

    def test_group_context_menu_actions_and_shortcuts(self):
        root, *_ = self._build_nested_group()
        self.panel.refresh_layers()
        item = None
        for i in range(self.panel.tree_widget.topLevelItemCount()):
            candidate = self.panel.tree_widget.topLevelItem(i)
            if candidate.data(0, Qt.ItemDataRole.UserRole) == root.id:
                item = candidate
                break
        self.assertIsNotNone(item)
        self.assertEqual(self.panel.act_duplicate_group.shortcut().toString(), "Ctrl+D")
        self.assertEqual(self.panel.act_copy_group.shortcut().toString(), "Ctrl+C")
        self.assertEqual(self.panel.act_paste_group.shortcut().toString(), "Ctrl+V")

        menu = self.panel._build_context_menu(item)
        texts = [action.text() for action in menu.actions() if not action.isSeparator()]
        self.assertIn("Duplicate Group", texts)
        self.assertIn("Copy Group", texts)
        self.assertIn("Paste Group", texts)
        self.assertIn("Create Stamp from Group...", texts)
        paste_action = next(a for a in menu.actions() if a.text() == "Paste Group")
        self.assertFalse(paste_action.isEnabled())
        self.panel.copy_selected_group(root.id)
        menu2 = self.panel._build_context_menu(item)
        paste_action2 = next(a for a in menu2.actions() if a.text() == "Paste Group")
        self.assertTrue(paste_action2.isEnabled())

        captured = []
        self.panel.stamp_from_group_callback = captured.append
        self.assertTrue(self.panel.create_stamp_from_selected_group(root.id))
        self.assertEqual(captured, [root.id])

    def test_group_stamp_and_group_duplicate_persist_in_tmmap(self):
        root, subgroup, layer_a, layer_b = self._build_nested_group()
        self.panel.refresh_layers()
        clones = self.panel.duplicate_selected_group(root.id)
        self.assertIsNotNone(clones)

        group, *_ = self._build_stamp_group()
        stamp = build_stamp_from_group(
            self.project.get_active_map(),
            group.id,
            "SavedCottage",
            folder="Buildings/Cottages",
            scope="project",
            asset_manager=self.assets,
        )
        manager = StampManager(storage_path=os.path.join(self._tmp.name, "global_stamps.json"), project=self.project)
        manager.add_stamp(stamp, asset_manager=self.assets)
        self.assertIn(stamp.id, manager.stamps)
        self.assertEqual(len(self.project.project_stamps), 1)

        # Global library JSON persistence too
        global_stamp = build_stamp_from_group(
            self.project.get_active_map(), group.id, "GlobalCottage", folder="Nature", asset_manager=self.assets
        )
        global_stamp.scope = "global"
        manager.add_stamp(global_stamp, asset_manager=self.assets)
        reloaded_global = StampManager(storage_path=manager.storage_path)
        self.assertIn(global_stamp.id, reloaded_global.stamps)
        reloaded = reloaded_global.stamps[global_stamp.id]
        self.assertEqual(reloaded.folder, "Nature")
        self.assertEqual(reloaded.layer_count, 2)
        self.assertEqual(reloaded.layers[1].group_path, "RoofGroup")

        tmmap_path = os.path.join(self._tmp.name, "project.tmmap")
        self.assertTrue(
            ProjectIO.save_project(self.project, self.assets, tmmap_path, stamp_manager=manager)
        )
        loaded_assets = AssetManager()
        loaded_manager = StampManager(storage_path=os.path.join(self._tmp.name, "other_global.json"))
        loaded_project = ProjectIO.load_project(
            tmmap_path, loaded_assets, stamp_manager=loaded_manager
        )
        self.assertIsNotNone(loaded_project)
        loaded_manager.bind_project(loaded_project)

        # Duplicated group persisted with hierarchy, IDs and content
        copy_root = next(l for l in loaded_project.layers if l.is_group and l.name == "Scene (Copy)")
        copy_sub = next(
            l
            for l in loaded_project.layers
            if l.is_group and l.name == "Details" and l.group_id == copy_root.id
        )
        copy_a = next(l for l in loaded_project.layers if not l.is_group and l.name == "Ground" and l.group_id == copy_root.id)
        copy_b = next(l for l in loaded_project.layers if not l.is_group and l.name == "Roof" and l.group_id == copy_sub.id)
        self.assertEqual(copy_sub.group_id, copy_root.id)
        self.assertEqual(copy_a.group_id, copy_root.id)
        self.assertEqual(copy_b.group_id, copy_sub.id)
        self.assertEqual(copy_a.id, next(l.id for l in clones if l.name == "Ground"))
        self.assertFalse(copy_a.visible)
        self.assertTrue(copy_a.locked)
        self.assertAlmostEqual(copy_a.opacity, 0.55, places=3)
        self.assertEqual(copy_a.blend_mode, "multiply")
        self.assertIn((2, 3), copy_a.tiles)
        self.assertEqual(copy_a.get_tile(2, 3).pixel_edits["0,0"], "#ff0000")
        self.assertEqual(len(copy_a.objects), 1)
        self.assertEqual(len(copy_a.collisions), 1)
        self.assertIn((5, 4), copy_b.tiles)

        # Project-scoped stamp persisted in .tmmap with all metadata
        loaded_stamp = loaded_manager.get_stamp(stamp.id)
        self.assertIsNotNone(loaded_stamp)
        self.assertEqual(loaded_stamp.name, "SavedCottage")
        self.assertEqual(loaded_stamp.folder, "Buildings/Cottages")
        self.assertEqual(loaded_stamp.scope, "project")
        self.assertEqual((loaded_stamp.width, loaded_stamp.height), (4, 2))
        self.assertEqual(loaded_stamp.layer_count, 2)
        self.assertEqual(loaded_stamp.layers[1].name, "Roof")
        self.assertEqual(loaded_stamp.layers[1].group_path, "RoofGroup")
        self.assertAlmostEqual(loaded_stamp.layers[0].opacity, 0.75, places=3)
        self.assertEqual(loaded_stamp.layers[0].blend_mode, "overlay")
        self.assertIn((0, 0), loaded_stamp.layers[0].items)
        self.assertIn("Buildings/Cottages", loaded_manager.list_folders())
        self.assertTrue(loaded_stamp.asset_refs)


if __name__ == "__main__":
    unittest.main()
