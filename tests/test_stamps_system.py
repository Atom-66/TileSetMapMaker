# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Focused verification suite for the upgraded multi-layer Stamps (Prefab) system."""

import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QRect, QSettings, Qt
from PyQt6.QtGui import QColor, QPixmap
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.config_manager import ConfigManager
from tileset_map_maker.core.history import HistoryManager
from tileset_map_maker.core.localization import get_localization, tr
from tileset_map_maker.core.stamp_manager import StampManager
from tileset_map_maker.core.tools.base import ToolContext
from tileset_map_maker.core.tools.select_tool import SelectTool, StampTool
from tileset_map_maker.models.asset import Asset, AssetType, TilesetConfig
from tileset_map_maker.models.layer import ItemType, Layer, MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.models.stamp import StampLayerData, StampPreset
from tileset_map_maker.ui.stamps_panel import StampsLibraryPanel


class TestStampsSystem(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.storage = os.path.join(self._tmp.name, "stamps.json")
        self.project = Project(map_width=12, map_height=10, tile_size=32)
        self.assets = AssetManager()
        self.test_asset = Asset(
            name="TerrainSheet",
            file_path="terrain.png",
            asset_id="asset-terrain-1",
            asset_type=AssetType.TILESET,
            width=128,
            height=128,
            tileset_config=TilesetConfig(tile_width=32, tile_height=32),
        )
        self.assets.assets[self.test_asset.id] = self.test_asset
        self.history = HistoryManager()
        self.manager = StampManager(storage_path=self.storage, project=self.project)
        self.ctx = ToolContext(
            self.project,
            self.assets,
            self.history,
            self.project.get_active_layer(),
            stamp_manager=self.manager,
        )

    def tearDown(self):
        self._tmp.cleanup()

    def _tile(self, c: int, r: int, sc: int = 0, sr: int = 0, aid: str = "asset-terrain-1") -> MapItem:
        return MapItem(
            asset_id=aid,
            col=c,
            row=r,
            item_type=ItemType.TILE,
            source_x=sc * 32,
            source_y=sr * 32,
            source_w=32,
            source_h=32,
            dest_w=32,
            dest_h=32,
        )

    def test_missing_stamp_thumbnail_refreshes_when_tileset_is_restored(self):
        asset_id = "restored-tileset"
        stamp = StampPreset(
            name="Missing",
            width=1,
            height=1,
            asset_refs={asset_id: {"name": "Restored terrain"}},
            layers=[StampLayerData(name="Ground", items={(0, 0): self._tile(0, 0, aid=asset_id)})],
        )
        self.manager.add_stamp(stamp)
        with patch("tileset_map_maker.core.asset_manager.logger.warning") as warning:
            panel = StampsLibraryPanel(self.manager, self.assets)
            warning.assert_not_called()
        item = panel.list_stamps.item(0)
        self.assertIn("Restored terrain", item.toolTip())
        self.assertIn(tr("stamp.error.missing_tileset"), item.toolTip())
        placeholder = item.icon().pixmap(56, 56).toImage().pixelColor(28, 28)
        self.assertNotEqual(placeholder, QColor("lime"))

        with self.assertLogs("AssetManager", level="WARNING"):
            self.assertIsNone(self.assets.get_pixmap(asset_id))
        path = os.path.join(self._tmp.name, "restored.png")
        image = QPixmap(32, 32)
        image.fill(QColor("lime"))
        self.assertTrue(image.save(path))
        asset = Asset(name="Restored terrain", file_path=path, asset_id=asset_id,
                      asset_type=AssetType.TILESET, width=32, height=32)
        config = ConfigManager(custom_config_path=os.path.join(self._tmp.name, "config.json"))
        config.config_data["tileset_library"]["assets"] = [asset.to_dict()]
        config.restore_tileset_library(self.assets)
        self.assertIsNotNone(self.assets.get_pixmap(asset_id))
        item = panel.list_stamps.item(0)
        self.assertNotIn(tr("stamp.error.missing_tileset"), item.toolTip())
        self.assertEqual(item.icon().pixmap(56, 56).toImage().pixelColor(28, 28), QColor("lime"))

        del self.assets.assets[asset_id]
        self.assets.assets_changed.emit()
        item = panel.list_stamps.item(0)
        self.assertIn(tr("stamp.error.missing_tileset"), item.toolTip())
        self.assertNotEqual(item.icon().pixmap(56, 56).toImage().pixelColor(28, 28), QColor("lime"))
        panel.close()

    def test_stamp_thumbnail_handles_registered_autotile_and_missing_file(self):
        pixmap = QPixmap(32, 32)
        pixmap.fill(QColor("blue"))
        autotile = SimpleNamespace(id="auto", name="Path", get_atlas_pixmap=lambda manager: pixmap)
        stamp = StampPreset(
            name="Autotile", width=1, height=1,
            layers=[StampLayerData(name="Ground", items={(0, 0): self._tile(0, 0, aid="auto")})],
        )
        self.manager.add_stamp(stamp)
        panel = StampsLibraryPanel(self.manager, self.assets)
        self.assertIn(tr("stamp.error.missing_tileset"), panel.list_stamps.item(0).toolTip())
        self.assets.register_rpg_autotile(autotile)
        item = panel.list_stamps.item(0)
        self.assertNotIn(tr("stamp.error.missing_tileset"), item.toolTip())
        self.assertEqual(item.icon().pixmap(56, 56).toImage().pixelColor(28, 28), QColor("blue"))
        self.assets.unregister_rpg_autotile("auto")
        self.assertIn(tr("stamp.error.missing_tileset"), panel.list_stamps.item(0).toolTip())
        panel.close()

        stamp.layers[0].items[(0, 0)].asset_id = self.test_asset.id
        with self.assertLogs("AssetManager", level="WARNING") as logs:
            self.manager.render_preset_thumbnail(stamp, self.assets)
        self.assertIn("terrain.png", logs.output[0])

    def test_01_create_from_map_preserves_clipboard_and_captures_multilayer(self):
        active_map = self.project.get_active_map()
        l_ground = active_map.layers[0]
        l_ground.name = "Ground"
        l_roof = Layer(name="Roof", layer_type="tile")
        active_map.layers.append(l_roof)

        l_ground.set_tile(2, 2, self._tile(2, 2, 0, 0))
        l_ground.set_tile(3, 2, self._tile(3, 2, 1, 0))
        l_roof.set_tile(2, 3, self._tile(2, 3, 2, 1))

        # Pre-populate clipboard — saving stamp must NOT overwrite it
        self.ctx.clipboard_tiles[(0, 0)] = self._tile(0, 0, 7, 7)

        sel = SelectTool()
        sel.selection_rect = QRect(2, 2, 2, 2)
        preset = sel.extract_stamp_preset("House", self.ctx, layer_mode="all", anchor=(1, 1))
        self.assertIsNotNone(preset)
        self.assertEqual((preset.width, preset.height), (2, 2))
        self.assertEqual(preset.layer_count, 2)
        self.assertEqual(preset.anchor, (1, 1))
        # Clipboard untouched!
        self.assertEqual(self.ctx.clipboard_tiles[(0, 0)].source_x, 7 * 32)

    def test_02_rectangular_transforms_are_exact_and_non_destructive(self):
        preset = StampPreset(
            name="Tree2x3",
            width=2,
            height=3,
            anchor=(1, 2),
            layers=[
                StampLayerData(
                    name="Trunk",
                    items={(0, 0): self._tile(0, 0, 1, 0), (1, 2): self._tile(1, 2, 2, 1)},
                )
            ],
        )
        def _geom_snapshot(p: StampPreset):
            return (
                p.width,
                p.height,
                p.anchor,
                [
                    (
                        l.name,
                        {
                            k: (v.col, v.row, v.asset_id, v.source_x, v.source_y, v.rotation, v.flip_x, v.flip_y)
                            for k, v in sorted(l.items.items())
                        },
                    )
                    for l in p.layers
                ],
            )

        orig_snap = _geom_snapshot(preset)

        # 4x 90° clockwise rotation restores exact original state
        rot_copy = preset.clone(preserve_id=True)
        for _ in range(4):
            rot_copy.rotate_90()
        self.assertEqual(_geom_snapshot(rot_copy), orig_snap)

        # 2x horizontal flip restores exact original state
        fh_copy = preset.clone(preserve_id=True)
        fh_copy.flip_horizontal()
        fh_copy.flip_horizontal()
        self.assertEqual(_geom_snapshot(fh_copy), orig_snap)

        # 2x vertical flip restores exact original state
        fv_copy = preset.clone(preserve_id=True)
        fv_copy.flip_vertical()
        fv_copy.flip_vertical()
        self.assertEqual(_geom_snapshot(fv_copy), orig_snap)

        # Non-destructive StampTool rotation does NOT mutate saved preset
        self.manager.add_stamp(preset)
        tool = StampTool()
        tool.rotate_clockwise(self.ctx)
        self.assertEqual(preset.width, 2)
        self.assertEqual(preset.height, 3)
        self.assertEqual(preset.anchor, (1, 2))
        eff = tool._get_effective_stamp(self.ctx)
        self.assertEqual((eff.width, eff.height), (3, 2))

    def test_03_multilayer_placement_mapping_and_atomic_undo_redo(self):
        stamp = StampPreset(
            name="Tower",
            width=2,
            height=2,
            anchor=(0, 0),
            layers=[
                StampLayerData(name="Base", items={(0, 0): self._tile(0, 0, 1, 0)}),
                StampLayerData(name="Roof", items={(1, 1): self._tile(1, 1, 2, 0)}),
            ],
        )
        self.manager.add_stamp(stamp)
        active_map = self.project.get_active_map()
        base_layer = active_map.layers[0]
        base_layer.name = "Base"

        tool = StampTool()
        # Approve creating missing "Roof" layer once
        tool.layer_mapping_resolver = lambda s, c: {
            0: {"action": "map", "target_layer_id": base_layer.id},
            1: {"action": "create"},
        }
        tool.on_press(4, 4, self.ctx)

        self.assertEqual(len(active_map.layers), 2)
        roof_layer = active_map.layers[1]
        self.assertEqual(roof_layer.name, "Roof")
        self.assertIsNotNone(base_layer.get_tile(4, 4))
        self.assertIsNotNone(roof_layer.get_tile(5, 5))
        # Single atomic history entry!
        self.assertEqual(len(self.history.undo_stack), 1)

        # Undo removes BOTH tiles AND the created Roof layer
        self.history.undo()
        self.assertEqual(len(active_map.layers), 1)
        self.assertIsNone(base_layer.get_tile(4, 4))

        # Redo restores BOTH tiles AND Roof layer cleanly
        self.history.redo()
        self.assertEqual(len(active_map.layers), 2)
        self.assertIsNotNone(base_layer.get_tile(4, 4))
        self.assertIsNotNone(active_map.layers[1].get_tile(5, 5))

    def test_04_placement_modes_bounds_and_locked_layer(self):
        layer = self.project.get_active_layer()
        layer.set_tile(3, 3, self._tile(3, 3, 9, 9))
        layer.set_tile(4, 3, self._tile(4, 3, 8, 8))

        stamp = StampPreset(
            name="Sparse2x1",
            width=2,
            height=1,
            layers=[StampLayerData(name=layer.name, items={(0, 0): self._tile(0, 0, 1, 1)})],
        )
        self.manager.add_stamp(stamp)
        tool = StampTool()

        # Empty Only preserves (3,3) because it's already occupied
        tool.placement_mode = StampTool.MODE_EMPTY_ONLY
        tool.on_press(3, 3, self.ctx)
        self.assertEqual(layer.get_tile(3, 3).source_x, 9 * 32)

        # Transparent places (0,0) at (3,3) and preserves (4,3)
        tool.placement_mode = StampTool.MODE_TRANSPARENT
        tool.on_press(3, 3, self.ctx)
        self.assertEqual(layer.get_tile(3, 3).source_x, 1 * 32)
        self.assertEqual(layer.get_tile(4, 3).source_x, 8 * 32)

        # Replace clears empty stamp cell (1,0) -> removes tile at (4,3)
        tool.placement_mode = StampTool.MODE_REPLACE
        tool.on_press(3, 3, self.ctx)
        self.assertIsNone(layer.get_tile(4, 3))

        # Strict bounds rejects out-of-bounds placement at col=11 (width=2 -> 11,12)
        ok, reason = tool.validate_placement(11, 3, self.ctx)
        self.assertFalse(ok)
        self.assertEqual(reason, "stamp.error.out_of_bounds")

        # Partial placement allows clipping at edge
        tool.allow_partial_placement = True
        ok_p, _ = tool.validate_placement(11, 3, self.ctx)
        self.assertTrue(ok_p)

        # Locked layer refuses placement
        layer.locked = True
        ok_l, reason_l = tool.validate_placement(3, 3, self.ctx)
        self.assertFalse(ok_l)
        self.assertEqual(reason_l, "stamp.error.layer_locked")

    def test_05_randomizer_preview_matches_placed_and_continuous_single_undo(self):
        layer = self.project.get_active_layer()
        s1 = StampPreset(name="TreeA", width=1, height=1, layers=[StampLayerData(items={(0, 0): self._tile(0, 0, 1, 0)})])
        s2 = StampPreset(name="TreeB", width=1, height=1, layers=[StampLayerData(items={(0, 0): self._tile(0, 0, 2, 0)})])
        self.manager.add_stamp(s1)
        self.manager.add_stamp(s2)

        tool = StampTool()
        tool.randomizer_enabled = True
        tool.set_randomizer_pool([s1.id, s2.id], self.ctx)

        # Preview must show the EXACT stamp that will be placed (and not re-roll on cursor move)
        self.ctx.cursor_col, self.ctx.cursor_row = 2, 2
        prev1 = tool.get_preview_items(self.ctx)
        self.ctx.cursor_col, self.ctx.cursor_row = 3, 2
        prev2 = tool.get_preview_items(self.ctx)
        self.assertEqual(prev1[0].source_x, prev2[0].source_x)
        expected_source_x = prev2[0].source_x

        tool.on_press(3, 2, self.ctx)
        self.assertEqual(layer.get_tile(3, 2).source_x, expected_source_x)

        # Continuous drag produces ONE single undo entry and does not spam same cell
        tool.randomizer_enabled = False
        tool.continuous_mode = True
        tool.continuous_spacing = 1
        before_undo_len = len(self.history.undo_stack)
        tool.on_press(0, 0, self.ctx)
        tool.on_drag(0, 0, self.ctx)  # same cell ignored
        tool.on_drag(1, 0, self.ctx)  # spacing=1 -> step=2, ignored
        tool.on_drag(2, 0, self.ctx)  # placed!
        tool.on_release(2, 0, self.ctx)
        self.assertEqual(len(self.history.undo_stack), before_undo_len + 1)
        self.assertIsNotNone(layer.get_tile(0, 0))
        self.assertIsNone(layer.get_tile(1, 0))
        self.assertIsNotNone(layer.get_tile(2, 0))

    def test_06_v1_migration_corrupt_resilience_scopes_and_import_export(self):
        # Write legacy v1 list format + 1 corrupt item
        legacy_path = os.path.join(self._tmp.name, "legacy_v1.json")
        v1_data = [
            {
                "id": "legacy-1",
                "name": "OldHut",
                "width": 2,
                "height": 2,
                "items": [{"rel_col": 0, "rel_row": 0, "item": self._tile(0, 0, 3, 3).to_dict()}],
            },
            "corrupt-entry-should-not-crash",
        ]
        Path(legacy_path).write_text(json.dumps(v1_data), encoding="utf-8")

        mgr = StampManager(storage_path=legacy_path, project=self.project)
        self.assertIn("legacy-1", mgr.stamps)
        self.assertTrue(os.path.exists(legacy_path + ".v1.bak"))

        # Move to project scope & copy back to global
        self.assertTrue(mgr.move_to_scope("legacy-1", "project"))
        self.assertEqual(len(self.project.project_stamps), 1)
        copied = mgr.copy_to_scope("legacy-1", "global")
        self.assertIsNotNone(copied)
        self.assertEqual(copied.scope, "global")

        # Export & import JSON with conflict rename
        export_json = os.path.join(self._tmp.name, "pack.tmstamp.json")
        self.assertEqual(mgr.export_stamps(["legacy-1"], export_json, asset_manager=self.assets), 1)
        res = mgr.import_stamps(export_json, conflict_policy="rename", asset_manager=self.assets)
        self.assertEqual(res["imported"], 1)
        self.assertEqual(res["renamed"], 1)

        # Zip-slip path traversal rejection
        evil_zip = os.path.join(self._tmp.name, "evil.zip")
        with zipfile.ZipFile(evil_zip, "w") as zf:
            zf.writestr("../escape.txt", "boom")
        with self.assertRaises(ValueError):
            mgr.import_stamps(evil_zip)

        # Missing tileset remap
        missing_stamp = StampPreset(
            name="MissingRef",
            width=1,
            height=1,
            layers=[StampLayerData(items={(0, 0): self._tile(0, 0, 0, 0, aid="deleted-asset")})],
        )
        self.assertEqual(missing_stamp.remap_asset_id("deleted-asset", self.test_asset.id, self.assets), 1)
        self.assertIn(self.test_asset.id, missing_stamp.referenced_asset_ids())

    def test_07_mainwindow_stamps_dock_tileset_creation_and_i18n(self):
        from tileset_map_maker.ui.main_window import MainWindow

        s = QSettings("TileSetMapMaker", "TileSetMapMaker")
        s.clear()
        s.setValue("onboarding_completed", True)
        get_localization().set_language("en", persist=False)
        win = MainWindow()
        try:
            self.assertTrue(hasattr(win, "stamps_dock"))
            self.assertEqual(win.stamps_dock.windowTitle(), "Stamps")
            get_localization().set_language("pl", persist=False)
            self.assertEqual(win.stamps_dock.windowTitle(), "Stemple")

            # Build rectangular 2x3 stamp directly from TilesetCanvas selection
            canvas = win.tileset_palette.canvas
            canvas.current_asset = self.test_asset
            canvas.has_selection = True
            canvas.sel_start_col, canvas.sel_start_row = 0, 0
            canvas.sel_end_col, canvas.sel_end_row = 1, 2
            preset = canvas.build_stamp_from_selection()
            self.assertIsNotNone(preset)
            self.assertEqual((preset.width, preset.height), (2, 3))
            self.assertEqual(preset.total_tile_count, 6)
        finally:
            get_localization().set_language("en", persist=False)
            win.close()
            s.clear()


if __name__ == "__main__":
    unittest.main()
