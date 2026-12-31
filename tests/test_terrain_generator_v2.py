# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Focused tests for the redesigned Terrain Generator (mapping, scatter, layers)."""
import os
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QImage, QPixmap
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.autotile_engine import AutoTileEngine
from tileset_map_maker.core.history import HistoryManager
from tileset_map_maker.core.rpg_autotile import RPGAutotile
from tileset_map_maker.core.stamp_manager import StampManager
from tileset_map_maker.core.terrain_generator import TerrainApplyCommand
from tileset_map_maker.models.asset import AssetType, TilesetConfig
from tileset_map_maker.models.layer import MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.models.stamp import StampPreset, StampLayerData
from tileset_map_maker.models.terrain import (
    RESOURCE_CATEGORIES,
    TerrainConfig,
    TerrainGenerator,
    TerrainResult,
    TerrainType,
)
from tileset_map_maker.ui.dialogs.terrain_generator_dialog import (
    ResourcePickerDialog,
    TerrainGeneratorDialog,
    TerrainPreviewCanvas,
    TileSheetGrid,
)


APP = QApplication.instance() or QApplication([])


def _make_sheet(path: str, cols: int = 4, rows: int = 4, tile: int = 32) -> QImage:
    image = QImage(cols * tile, rows * tile, QImage.Format.Format_ARGB32)
    palette = [
        "#3f8f35", "#4fa33f", "#2c6f3e", "#c9b458",
        "#2e6cb5", "#1f4f91", "#8a8178", "#b99a6b",
        "#6d4c41", "#a1887f", "#607d8b", "#e57373",
        "#4dd0e1", "#ba68c8", "#ffb74d", "#81c784",
    ]
    for row in range(rows):
        for col in range(cols):
            color = QColor(palette[(row * cols + col) % len(palette)])
            for y in range(row * tile, (row + 1) * tile):
                for x in range(col * tile, (col + 1) * tile):
                    # Distinct inner shading so crops are recognizable in preview tests.
                    shade = 0 if (x % tile) < tile // 2 else 18
                    image.setPixelColor(
                        x, y, QColor(
                            min(255, color.red() + shade),
                            min(255, color.green() + shade),
                            min(255, color.blue() + shade),
                        )
                    )
    image.save(path)
    return image


def _tile_entry(asset_id: str, col: int, row: int, tile: int = 32, weight: float = 1.0,
                tiles_w: int = 1, tiles_h: int = 1) -> dict:
    return {
        "kind": "tile",
        "asset_id": asset_id,
        "sx": col * tile,
        "sy": row * tile,
        "sw": tiles_w * tile,
        "sh": tiles_h * tile,
        "tiles_w": tiles_w,
        "tiles_h": tiles_h,
        "weight": weight,
    }


class TestTerrainGeneratorV2(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.sheet_path = os.path.join(self.tmp.name, "sheet.png")
        _make_sheet(self.sheet_path)
        self.asset_manager = AssetManager()
        self.asset, _, _ = self.asset_manager.import_single_file(
            self.sheet_path,
            default_tileset_config=TilesetConfig(tile_width=32, tile_height=32),
            force_asset_type=AssetType.TILESET,
        )
        self.assertIsNotNone(self.asset)
        self.engine = AutoTileEngine()
        self.grass_path = RPGAutotile(
            id="grass_path", name="Grass Path", tileset_id=self.asset.id, tile_size=32
        )
        self.water_path = RPGAutotile(
            id="water_path", name="Water Path", tileset_id=self.asset.id, tile_size=32
        )
        self.engine.register_rpg_autotile(self.grass_path)
        self.engine.register_rpg_autotile(self.water_path)
        self.stamp_manager = StampManager(storage_path=os.path.join(self.tmp.name, "stamps.json"))
        self.tree_stamp = StampPreset(
            name="Tree 2x2",
            preset_id="tree_stamp",
            width=2,
            height=2,
            anchor=(0, 0),
            tile_size=32,
            layers=[
                StampLayerData(
                    name="Canopy",
                    layer_type="tile",
                    items={
                        (0, 0): MapItem(self.asset.id, 0, 0, source_x=64, source_y=0, source_w=32, source_h=32),
                        (1, 0): MapItem(self.asset.id, 0, 0, source_x=96, source_y=0, source_w=32, source_h=32),
                        (0, 1): MapItem(self.asset.id, 0, 0, source_x=64, source_y=32, source_w=32, source_h=32),
                        (1, 1): MapItem(self.asset.id, 0, 0, source_x=96, source_y=32, source_w=32, source_h=32),
                    },
                )
            ],
        )
        self.stamp_manager.add_stamp(self.tree_stamp, self.asset_manager)
        self.generator = TerrainGenerator()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    # ------------------------------------------------------------------
    def _resource_config(self, **overrides) -> TerrainConfig:
        resources = {
            "grass": [
                _tile_entry(self.asset.id, 0, 0, weight=3.0),
                _tile_entry(self.asset.id, 1, 0, weight=1.0),
            ],
            "water": [_tile_entry(self.asset.id, 0, 1)],
            "lake": [_tile_entry(self.asset.id, 1, 1)],
            "river": [_tile_entry(self.asset.id, 0, 1)],
            "road": [_tile_entry(self.asset.id, 1, 3)],
            "mountain": [_tile_entry(self.asset.id, 3, 1)],
            "sand": [_tile_entry(self.asset.id, 3, 2)],
            "dirt": [_tile_entry(self.asset.id, 0, 2)],
            "trees": [{"kind": "stamp", "stamp_id": "tree_stamp", "weight": 1.0}],
            "bushes": [_tile_entry(self.asset.id, 3, 3)],
            "rocks": [_tile_entry(self.asset.id, 3, 0)],
            "decorations": [_tile_entry(self.asset.id, 2, 3)],
        }
        params = dict(
            seed=4242,
            scale=10,
            water_level=0.32,
            mountain_level=0.74,
            forest_threshold=0.55,
            river_count=1,
            road_count=1,
            resources=resources,
            scatter={
                "trees": {"density": 0.35, "min_spacing": 1, "cluster": 0.0},
                "bushes": {"density": 0.2, "min_spacing": 0, "cluster": 0.0},
                "rocks": {"density": 0.15, "min_spacing": 0, "cluster": 0.0},
                "decorations": {"density": 0.2, "min_spacing": 0, "cluster": 0.0},
            },
        )
        params.update(overrides)
        return TerrainConfig(**params)

    # 1. Single tileset mapping with weighted variants
    def test_single_tileset_weighted_tile_mapping_applies(self) -> None:
        project = Project(map_width=24, map_height=18, tile_size=32)
        config = self._resource_config()
        result = self.generator.generate(24, 18, config, stamp_info={'tree_stamp': {'w': 2, 'h': 2}})
        command = TerrainApplyCommand(
            project,
            project.active_layer_id,
            result,
            config,
            self.engine,
            self.asset_manager,
            self.stamp_manager,
        )
        command.execute()
        layer = project.get_active_layer()
        grass_cells = [
            (c, r)
            for r in range(18)
            for c in range(24)
            if result.get(c, r) == TerrainType.GRASS
        ]
        self.assertTrue(grass_cells)
        object_cells = set()
        for obj in result.objects:
            for dy in range(obj.h):
                for dx in range(obj.w):
                    object_cells.add((obj.col + dx, obj.row + dy))
        used_rects = set()
        checked = 0
        for col, row in grass_cells:
            tile = layer.get_tile(col, row)
            self.assertIsNotNone(tile)
            if (col, row) in object_cells:
                continue
            checked += 1
            self.assertEqual(tile.asset_id, self.asset.id)
            used_rects.add((tile.source_x, tile.source_y))
        self.assertGreater(checked, 0)
        self.assertTrue(used_rects.issubset({(0, 0), (32, 0)}))
        # Objects were placed on the same (active) layer when routing is empty.
        self.assertTrue(result.objects)
        tree_objs = [o for o in result.objects if o.category == "trees"]
        self.assertTrue(tree_objs, "Trees should scatter from the 2x2 Stamp")
        first_tree = tree_objs[0]
        self.assertEqual((first_tree.w, first_tree.h), (2, 2))
        placed = layer.get_tile(first_tree.col, first_tree.row)
        self.assertIsNotNone(placed)
        self.assertEqual(placed.source_x, 64)
        self.assertEqual(placed.source_y, 0)
        self.assertIsNotNone(layer.get_tile(first_tree.col + 1, first_tree.row + 1))

    # 2. Scatter respects forbidden terrain and spacing
    def test_scatter_avoids_water_roads_and_respects_spacing(self) -> None:
        config = self._resource_config()
        config.scatter["trees"] = {"density": 0.6, "min_spacing": 2, "cluster": 0.0}
        result = self.generator.generate(32, 24, config, stamp_info={'tree_stamp': {'w': 2, 'h': 2}})
        tree_objs = [o for o in result.objects if o.category == "trees"]
        self.assertTrue(tree_objs)
        for obj in tree_objs:
            for dy in range(obj.h):
                for dx in range(obj.w):
                    terrain = result.get(obj.col + dx, obj.row + dy)
                    self.assertNotIn(
                        terrain,
                        (TerrainType.WATER, TerrainType.LAKE, TerrainType.RIVER, TerrainType.ROAD),
                    )
        # Minimum spacing: no other tree origin inside the spacing radius of a tree footprint.
        for i, a in enumerate(tree_objs):
            for b in tree_objs[i + 1:]:
                x_overlap = not (
                    b.col >= a.col + a.w + 2 or b.col + b.w + 2 <= a.col
                )
                y_overlap = not (
                    b.row >= a.row + a.h + 2 or b.row + b.h + 2 <= a.row
                )
                self.assertFalse(
                    x_overlap and y_overlap,
                    f"Trees overlap spacing: {a.col},{a.row} vs {b.col},{b.row}",
                )

    # 3. Determinism (seed) and seed changes
    def test_deterministic_for_same_seed_including_objects(self) -> None:
        config = self._resource_config()
        first = self.generator.generate(30, 22, config, stamp_info={'tree_stamp': {'w': 2, 'h': 2}})
        second = self.generator.generate(30, 22, config, stamp_info={'tree_stamp': {'w': 2, 'h': 2}})
        self.assertEqual(first.cells, second.cells)
        self.assertEqual(
            [(o.category, o.col, o.row, o.entry) for o in first.objects],
            [(o.category, o.col, o.row, o.entry) for o in second.objects],
        )
        other = self.generator.generate(30, 22, self._resource_config(seed=999), stamp_info={'tree_stamp': {'w': 2, 'h': 2}})
        self.assertNotEqual(first.cells, other.cells)

    # 4. Layer routing + multi-group apply + undo/redo
    def test_layer_routing_creates_layers_and_undo_redo(self) -> None:
        project = Project(map_width=20, map_height=16, tile_size=32)
        ground_id = project.active_layer_id
        config = self._resource_config(
            layer_routing={"ground": ground_id, "water": "__new__", "objects": "__new__"}
        )
        result = self.generator.generate(20, 16, config, stamp_info={'tree_stamp': {'w': 2, 'h': 2}})
        history = HistoryManager()
        command = TerrainApplyCommand(
            project,
            ground_id,
            result,
            config,
            self.engine,
            self.asset_manager,
            self.stamp_manager,
            {"ground": "Terrain", "water": "Water & Roads", "objects": "Objects"},
        )
        command.execute()
        history.push(command)
        self.assertEqual(len(project.get_active_map().layers), 3)
        self.assertEqual(len(command.created_layer_ids), 2)
        ground = project.get_layer(ground_id)
        water_mapped = [
            (c, r) for r in range(16) for c in range(20)
            if result.get(c, r) in (
                TerrainType.WATER, TerrainType.LAKE, TerrainType.RIVER,
                TerrainType.ROAD, TerrainType.BRIDGE,
            )
        ]
        self.assertTrue(water_mapped)
        water_layer_ids = [lid for lid in command.layer_ids if lid != ground_id]
        self.assertEqual(len(water_layer_ids), 2)
        for col, row in water_mapped[:5]:
            self.assertIsNone(ground.get_tile(col, row))
            self.assertTrue(
                any(project.get_layer(lid).get_tile(col, row) is not None for lid in water_layer_ids)
            )
        # Objects layer contains the tree stamp cells.
        object_layers = [
            project.get_layer(lid) for lid in water_layer_ids
            if project.get_layer(lid).name == "Objects"
        ]
        self.assertEqual(len(object_layers), 1)
        self.assertTrue(object_layers[0].tiles)
        self.assertIsNone(ground.get_tile(0, 0) if result.get(0, 0) not in (
            TerrainType.GRASS, TerrainType.FOREST, TerrainType.SAND, TerrainType.DIRT,
            TerrainType.MOUNTAIN,
        ) else None)

        # Undo removes tiles and the newly created layers
        history.undo()
        self.assertEqual(len(project.get_active_map().layers), 1)
        self.assertEqual(len(ground.tiles), 0)
        # Redo restores layers and tiles
        history.redo()
        self.assertEqual(len(project.get_active_map().layers), 3)
        restored_object_layer = project.get_layer(command.created_layer_ids[-1])
        self.assertIsNotNone(restored_object_layer)
        self.assertTrue(restored_object_layer.tiles)
        # Re-applying the same seed reuses the generated layer ids instead of
        # creating duplicates, and undo must not remove those pre-existing layers.
        second = TerrainApplyCommand(
            project, ground_id, result, config, self.engine,
            self.asset_manager, self.stamp_manager,
        )
        second.execute()
        self.assertEqual(second.created_layer_ids, [])
        self.assertEqual(len(project.get_active_map().layers), 3)
        second.undo()
        self.assertEqual(len(project.get_active_map().layers), 3)

    # 5. Legacy presets remain compatible
    def test_legacy_tile_mappings_and_rulesets_still_work(self) -> None:
        project = Project(map_width=16, map_height=12, tile_size=32)
        legacy = TerrainConfig(
            seed=77,
            scale=9,
            river_count=1,
            road_count=1,
            tile_mappings={
                "grass": (self.asset.id, 0, 0, 32, 32),
                "lake": (self.asset.id, 32, 32, 32, 32),
                "water": (self.asset.id, 0, 32, 32, 32),
                "river": (self.asset.id, 0, 32, 32, 32),
                "road": (self.asset.id, 32, 96, 32, 32),
            },
            ruleset_ids={"mountain": self.water_path.id},
        )
        result = self.generator.generate(16, 12, legacy)
        command = TerrainApplyCommand(
            project, project.active_layer_id, result, legacy, self.engine
        )
        command.execute()
        layer = project.get_active_layer()
        applied = 0
        for r in range(12):
            for c in range(16):
                tile = layer.get_tile(c, r)
                if tile is not None:
                    applied += 1
                    if result.get(c, r) == TerrainType.MOUNTAIN:
                        self.assertTrue(tile.is_auto_tiled)
                        self.assertEqual(tile.asset_id, self.water_path.id)
        self.assertGreater(applied, 0)

        # Roundtrip new fields through persisted generator state
        saved = self.generator.to_dict()
        restored = TerrainGenerator()
        restored.load_from_dict(saved)
        self.assertIn("temperate", restored.presets)
        self.assertEqual(
            restored.last_config.resources.keys(), self.generator.last_config.resources.keys()
        )
        custom_key = restored.add_preset("My Map", self._resource_config())
        self.assertTrue(restored.remove_preset(custom_key))
        self.assertFalse(restored.remove_preset("temperate"))

    # 6. Legacy config dict from old versions deserializes cleanly
    def test_old_config_dict_deserializes_with_new_fields(self) -> None:
        old = {
            "seed": 321,
            "scale": 12,
            "water_level": 0.3,
            "mountain_level": 0.8,
            "forest_threshold": 0.6,
            "river_count": 2,
            "river_width": 2,
            "road_count": 1,
            "road_width": 1,
            "tile_mappings": {"grass": [self.asset.id, 0, 0, 32, 32]},
            "ruleset_ids": {},
        }
        config = TerrainConfig.from_dict(old)
        self.assertEqual(config.seed, 321)
        self.assertEqual(config.beach_width, 2)
        self.assertIn("trees", config.scatter)
        self.assertEqual(config.layer_routing, {"ground": "", "water": "", "objects": ""})
        roundtrip = TerrainConfig.from_dict(config.to_dict())
        self.assertEqual(roundtrip.to_dict(), config.to_dict())

    # 7. Neighborhood / coast / dirt rules
    def test_beach_shallow_water_bridge_and_bridge_fallback(self) -> None:
        config = self._resource_config(
            seed=11, scale=8, beach_width=2, shallow_width=2, river_count=1, road_count=2,
            river_crossings=True,
        )
        result = self.generator.generate(48, 36, config, stamp_info={'tree_stamp': {'w': 2, 'h': 2}})
        values = set(result.cells)
        self.assertIn(int(TerrainType.LAKE), values)
        self.assertIn(int(TerrainType.WATER), values)
        self.assertIn(int(TerrainType.SAND), values)

        # Bridges map with road mapping when no dedicated bridge resource exists
        project = Project(map_width=48, map_height=36, tile_size=32)
        bridge_cell = None
        for r in range(36):
            for c in range(48):
                if result.get(c, r) == TerrainType.BRIDGE:
                    bridge_cell = (c, r)
                    break
            if bridge_cell:
                break
        if bridge_cell is not None:
            command = TerrainApplyCommand(
                project, project.active_layer_id, result, config, self.engine
            )
            command.execute()
            tile = project.get_active_layer().get_tile(*bridge_cell)
            self.assertIsNotNone(tile)
            self.assertEqual((tile.source_x, tile.source_y), (32, 96))

    # 8. UI: dialog, preview modes, picker, resource rows, apply, accent theming
    def test_dialog_layout_preview_picker_and_apply(self) -> None:
        from tileset_map_maker.ui.theme_manager import get_theme_manager

        get_theme_manager().set_accent_override("custom", "#e85d04", persist=False)
        project = Project(map_width=20, map_height=14, tile_size=32)
        history = HistoryManager()
        dialog = TerrainGeneratorDialog(
            project,
            self.engine,
            self.generator,
            history,
            None,
            asset_manager=self.asset_manager,
            stamp_manager=self.stamp_manager,
        )
        dialog.show()
        APP.processEvents()
        try:
            self.assertEqual(dialog.left_tabs.count(), 5)
            self.assertIsInstance(dialog.preview_canvas, TerrainPreviewCanvas)
            self.assertEqual(dialog.combo_view_mode.count(), 2)
            # Pick resources for grass from the single sheet via picker-like flow
            dialog._current_entries["grass"] = [
                _tile_entry(self.asset.id, 0, 0),
                _tile_entry(self.asset.id, 1, 0),
            ]
            dialog._refresh_resource_row("grass")
            self.assertIn("2", dialog.resource_rows["grass"].summary_label.text())
            dialog._current_entries["trees"] = [
                {"kind": "stamp", "stamp_id": "tree_stamp", "weight": 1.0}
            ]
            dialog._refresh_resource_row("trees")
            dialog.spin_rivers.setValue(1)
            dialog.spin_roads.setValue(1)
            dialog._config()
            # Generate preview synchronously through the dialog path
            dialog.preview_generation()
            deadline = time.time() + 8.0
            while dialog.result is None and time.time() < deadline:
                APP.processEvents()
                time.sleep(0.02)
            self.assertIsNotNone(dialog.result)
            self.assertGreater(dialog.preview_canvas.width(), 200)
            # Schematic vs actual previews both paint
            dialog.preview_canvas.set_view_mode("schematic")
            shot_schematic = dialog.preview_canvas.grab().toImage()
            self.assertFalse(shot_schematic.isNull())
            dialog.preview_canvas.set_view_mode("actual")
            dialog.preview_canvas.zoom_by(2.0)
            shot_actual = dialog.preview_canvas.grab().toImage()
            self.assertFalse(shot_actual.isNull())
            self.assertNotEqual(shot_schematic, shot_actual)
            # Layer visibility toggle repaints differently
            dialog.preview_canvas.set_layer_visibility("objects", False)
            shot_no_objects = dialog.preview_canvas.grab().toImage()
            self.assertFalse(shot_no_objects.isNull())

            # Choose layers: new separate layers for water and objects
            for group, value in (("ground", ""), ("water", "__new__"), ("objects", "__new__")):
                combo = dialog.layer_combos[group]
                idx = combo.findData(value)
                self.assertGreaterEqual(idx, 0)
                combo.setCurrentIndex(idx)
            dialog.apply_generation()
            APP.processEvents()
            self.assertEqual(len(project.get_active_map().layers), 3)
            self.assertTrue(history.undo_stack)
            history.undo()
            self.assertEqual(len(project.get_active_map().layers), 1)
            history.redo()
            self.assertEqual(len(project.get_active_map().layers), 3)

            # Picker dialog: rectangle selection for a multi-tile object
            picker = ResourcePickerDialog(
                "trees", [], self.asset_manager, self.engine, self.stamp_manager, dialog
            )
            picker.resize(900, 620)
            picker.show()
            APP.processEvents()
            picker.chk_multi_object.setChecked(True)
            picker._grid_cells_changed({(2, 0), (3, 0), (2, 1), (3, 1)})
            entries = picker.get_entries()
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["kind"], "tile")
            self.assertEqual((entries[0]["tiles_w"], entries[0]["tiles_h"]), (2, 2))
            self.assertEqual((entries[0]["sx"], entries[0]["sy"]), (64, 0))
            self.assertEqual((entries[0]["sw"], entries[0]["sh"]), (64, 64))
            # Add stamp entry via picker list
            picker.list_stamps.setCurrentRow(0)
            picker._add_selected_stamp()
            entries = picker.get_entries()
            self.assertEqual(len(entries), 2)
            self.assertEqual(entries[1]["kind"], "stamp")
            self.assertEqual(entries[1]["stamp_id"], "tree_stamp")
            picker.close()

            # Accent rendering in the tileset grid selection highlight
            grid = TileSheetGrid()
            image = QImage(self.sheet_path)
            grid.resize(420, 420)
            grid.set_asset(self.asset, image)
            grid.set_selected({(0, 0), (1, 0)})
            grid.show()
            APP.processEvents()
            grid_image = grid.grab().toImage()
            accent = QColor("#e85d04")
            hits = 0
            for y in range(0, grid_image.height(), 2):
                for x in range(0, grid_image.width(), 2):
                    c = grid_image.pixelColor(x, y)
                    if (
                        abs(c.red() - accent.red()) < 45
                        and abs(c.green() - accent.green()) < 45
                        and abs(c.blue() - accent.blue()) < 45
                    ):
                        hits += 1
            self.assertGreater(hits, 20, "Custom accent not rendered in tile grid selection")
            grid.close()
        finally:
            dialog.close()
            get_theme_manager().set_accent_override("theme", None, persist=False)


if __name__ == "__main__":
    unittest.main()