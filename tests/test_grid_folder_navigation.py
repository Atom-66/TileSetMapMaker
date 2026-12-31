# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Regression tests for folder navigation and drag & drop in grid views."""

import json
import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image as PILImage
from PyQt6.QtCore import QMimeData, QPoint, QPointF, QSettings, Qt
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.autotile_engine import AutoTileEngine
from tileset_map_maker.core.config_manager import ConfigManager
from tileset_map_maker.core.rpg_autotile import create_rpg_autotile_from_tile
from tileset_map_maker.core.stamp_manager import StampManager
from tileset_map_maker.models.asset import AssetType, TilesetConfig
from tileset_map_maker.models.project import Project
from tileset_map_maker.models.stamp import StampPreset
from tileset_map_maker.ui.grid_folder_view import (
    GRID_KIND_FOLDER,
    GRID_KIND_UP,
    folder_count_label,
    grid_item_kind,
    grid_item_value,
)
from tileset_map_maker.ui.paths_panel import PathsPanel, _PATH_ITEMS_MIME
from tileset_map_maker.ui.stamps_panel import (
    STAMP_FOLDER_MIME,
    STAMP_MIME,
    StampsLibraryPanel,
)
from tileset_map_maker.ui.theme_manager import get_theme_manager
from tileset_map_maker.ui.tileset_palette_widget import (
    TilesetPaletteWidget,
    TilesetTreeWidget,
)


class FakeDragEvent:
    def __init__(self, mime: QMimeData, point: QPoint, source=None):
        self._mime = mime
        self._point = point
        self._source = source
        self.accepted = False
        self.ignored = False
        self.action = None

    def position(self):
        return QPointF(self._point)

    def pos(self):
        return self._point

    def mimeData(self):
        return self._mime

    def source(self):
        return self._source

    def acceptProposedAction(self):
        self.accepted = True

    def accept(self):
        self.accepted = True

    def ignore(self):
        self.ignored = True

    def setDropAction(self, action):
        self.action = action


def _mime(kind: str, payload) -> QMimeData:
    mime = QMimeData()
    data = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
    mime.setData(kind, data)
    return mime


def _items_of_kind(grid, kind: str):
    return [
        grid.item(i)
        for i in range(grid.count())
        if grid_item_kind(grid.item(i)) == kind
    ]


def _folder_tile(grid, path: str):
    for item in _items_of_kind(grid, GRID_KIND_FOLDER):
        if grid_item_value(item) == path:
            return item
    return None


class GridFolderTestBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.theme_before = get_theme_manager().snapshot_state()
        get_theme_manager().set_accent_override("custom", "#e85d04", persist=False)
        self.accent = QColor("#e85d04")

    def tearDown(self):
        get_theme_manager().restore_state(self.theme_before, persist=False)

    def assertAccentPainted(self, image: QImage, label: str, min_pixels: int = 8):
        hits = 0
        accent = self.accent
        for y in range(image.height()):
            for x in range(image.width()):
                color = image.pixelColor(x, y)
                if (
                    abs(color.red() - accent.red()) < 35
                    and abs(color.green() - accent.green()) < 35
                    and abs(color.blue() - accent.blue()) < 35
                ):
                    hits += 1
        self.assertGreaterEqual(hits, min_pixels, f"Accent highlight not rendered in {label}")


class TilesetGridFolderTests(GridFolderTestBase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = ConfigManager(custom_config_path=os.path.join(self.tmp.name, "config.json"))
        self.manager = AssetManager()
        self.manager.category_tree.add_category_path("A/Sub")
        self.manager.category_tree.add_category_path("B")
        self.manager.category_tree.add_category_path("Empty")
        self.assets = []
        for name, folder, color in (
            ("Root Terrain", "A", (180, 40, 20)),
            ("Nested Asset", "A/Sub", (20, 180, 40)),
            ("Building Set", "B", (20, 40, 180)),
        ):
            path = os.path.join(self.tmp.name, f"{name.replace(' ', '_').lower()}.png")
            PILImage.new("RGB", (32, 32), color).save(path)
            asset, _, error = self.manager.import_single_file(
                path, target_category_path=folder, force_asset_type=AssetType.TILESET
            )
            self.assertFalse(error)
            asset.name = name
            self.assets.append(asset)
        self.palette = TilesetPaletteWidget(self.manager, self.config)
        self.palette.resize(540, 780)
        self.palette.splitter.setSizes([280, 500])
        self.palette.show()
        self.palette.set_library_view_mode("grid")
        self.app.processEvents()
        self.addCleanup(self.palette.close)
        self.grid = self.palette.grid_list

    def test_folders_visible_navigation_up_breadcrumb_and_labels(self):
        grid = self.grid
        root_folders = _items_of_kind(grid, GRID_KIND_FOLDER)
        self.assertEqual(
            {grid_item_value(i) for i in root_folders}, {"A", "B", "Empty"}
        )
        tile_a = _folder_tile(grid, "A")
        self.assertIsNotNone(tile_a)
        self.assertFalse(tile_a.icon().isNull())
        self.assertIn("A", tile_a.text())
        self.assertIn(folder_count_label(2), tile_a.text())
        self.assertGreaterEqual(grid.gridSize().height() >= 84, True)
        self.assertTrue(grid.wordWrap())

        self.palette._on_grid_item_double_clicked(tile_a)
        self.assertEqual(self.palette._grid_folder, "A")
        self.assertEqual(self.palette.grid_breadcrumb.current_path(), "A")
        self.assertIsNotNone(_folder_tile(grid, "A/Sub"))
        self.assertIsNotNone(_items_of_kind(grid, GRID_KIND_UP))
        visible_ids = {
            item.data(Qt.ItemDataRole.UserRole)
            for item in _items_of_kind(grid, "item")
        }
        self.assertIn(self.assets[0].id, visible_ids)
        self.assertNotIn(self.assets[1].id, visible_ids)

        sub_tile = _folder_tile(grid, "A/Sub")
        self.assertIn(folder_count_label(1), sub_tile.text())
        self.assertNotIn("items", sub_tile.text())
        self.palette._on_grid_item_double_clicked(sub_tile)
        self.assertEqual(self.palette._grid_folder, "A/Sub")
        visible_ids = {
            item.data(Qt.ItemDataRole.UserRole)
            for item in _items_of_kind(grid, "item")
        }
        self.assertEqual(visible_ids, {self.assets[1].id})

        up_tile = _items_of_kind(grid, GRID_KIND_UP)[0]
        self.assertEqual(up_tile.text(), "..")
        self.palette._on_grid_item_double_clicked(up_tile)
        self.assertEqual(self.palette._grid_folder, "A")

        self.palette.grid_breadcrumb.pathRequested.emit("")
        self.assertEqual(self.palette._grid_folder, "")
        self.assertIsNotNone(_folder_tile(grid, "B"))

    def test_search_filter_and_folder_drag_drop_with_selection_transfer(self):
        palette = self.palette
        grid = self.grid
        palette._navigate_grid_folder("A")
        palette.txt_library_search.setText("Nested")
        palette._apply_library_filter()
        self.app.processEvents()
        self.assertEqual(_items_of_kind(grid, GRID_KIND_FOLDER), [])
        visible_ids = {
            item.data(Qt.ItemDataRole.UserRole)
            for item in _items_of_kind(grid, "item")
        }
        self.assertEqual(visible_ids, {self.assets[1].id})

        palette._clear_library_search_and_filter()
        palette._navigate_grid_folder("A")
        self.app.processEvents()

        source_tile = next(
            item
            for item in _items_of_kind(grid, "item")
            if item.data(Qt.ItemDataRole.UserRole) == self.assets[0].id
        )
        target_tile = _folder_tile(grid, "A/Sub")
        grid.scrollToItem(target_tile)
        self.app.processEvents()
        event = FakeDragEvent(
            _mime(TilesetTreeWidget.LIBRARY_MIME, [["tileset", self.assets[0].id]]),
            grid.visualItemRect(target_tile).center(),
            source=grid,
        )
        grid.dragMoveEvent(event)
        self.assertTrue(event.accepted)
        self.assertIs(grid.drop_target_item, target_tile)
        self.app.processEvents()
        grid.viewport().repaint()
        self.app.processEvents()
        self.assertAccentPainted(grid.viewport().grab().toImage(), "tileset grid folder tile")
        grid.clear_drop_target()
        self.assertFalse(grid.has_drop_target())

        drop_event = FakeDragEvent(
            _mime(TilesetTreeWidget.LIBRARY_MIME, [["tileset", self.assets[0].id]]),
            grid.visualItemRect(target_tile).center(),
            source=grid,
        )
        grid.dropEvent(drop_event)
        self.assertTrue(drop_event.accepted)
        self.assertEqual(self.assets[0].category_path, "A/Sub")
        self.assertFalse(
            palette._grid_can_drop_library(
                _mime(TilesetTreeWidget.LIBRARY_MIME, [["folder", "A"]]), "A/Sub"
            )
        )

        # Filtering + selection survive grid -> list switching.
        palette.toggle_favorite_asset(self.assets[1].id)
        idx = palette.combo_lib_filter.findData("favorites")
        palette.combo_lib_filter.setCurrentIndex(idx)
        palette._apply_library_filter()
        self.app.processEvents()
        self.assertEqual(
            {
                item.data(Qt.ItemDataRole.UserRole)
                for item in _items_of_kind(grid, "item")
            },
            {self.assets[1].id},
        )
        palette.combo_lib_filter.setCurrentIndex(0)
        palette._apply_library_filter()
        palette._navigate_grid_folder("A/Sub")
        palette.set_active_asset(self.assets[1])
        target_item = next(
            item
            for item in _items_of_kind(grid, "item")
            if item.data(Qt.ItemDataRole.UserRole) == self.assets[1].id
        )
        grid.clearSelection()
        target_item.setSelected(True)
        grid.setCurrentItem(target_item)
        palette.set_library_view_mode("list")
        selected_keys = {
            palette.tree._item_key(item)
            for item in palette.tree.selected_library_items()
        }
        self.assertIn(("tileset", self.assets[1].id), selected_keys)
        self.assertTrue(palette._find_folder_item("A").isExpanded())
        self.assertTrue(palette._find_folder_item("A/Sub").isExpanded())


class PathsGridFolderTests(GridFolderTestBase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.settings = QSettings(
            os.path.join(self.tmp.name, "settings.ini"), QSettings.Format.IniFormat
        )
        self.assets = AssetManager()
        self.engine = AutoTileEngine(asset_manager=self.assets)
        self.image_path = os.path.join(self.tmp.name, "sheet.png")
        img = QImage(96, 96, QImage.Format.Format_ARGB32)
        img.fill(QColor("#22c55e"))
        img.save(self.image_path)
        self.asset, _, _ = self.assets.import_single_file(
            self.image_path,
            default_tileset_config=TilesetConfig(tile_width=32, tile_height=32),
        )
        self.at_a = create_rpg_autotile_from_tile(
            "Forest Road", self.asset.id, img, 0, 0, tile_size=32, material_type="organic"
        )
        self.at_b = create_rpg_autotile_from_tile(
            "Deep Path", self.asset.id, img, 1, 0, tile_size=32, material_type="organic"
        )
        self.at_c = create_rpg_autotile_from_tile(
            "Root Road", self.asset.id, img, 2, 0, tile_size=32, material_type="organic"
        )
        self.at_a.folder = "World/Forest"
        self.at_b.folder = "World/Forest/Deep"
        self.engine.register_rpg_autotile(self.at_a, self.assets)
        self.engine.register_rpg_autotile(self.at_b, self.assets)
        self.engine.register_rpg_autotile(self.at_c, self.assets)
        self.panel = PathsPanel(self.engine, self.assets, settings=self.settings)
        self.panel._custom_folders = ["World", "World/Forest", "World/Forest/Deep", "Archive"]
        self.panel._save_custom_folders()
        self.panel.resize(500, 680)
        self.panel.show()
        self.panel.set_view_mode("grid")
        self.app.processEvents()
        self.addCleanup(self.panel.close)
        self.grid = self.panel.grid_list

    def test_paths_grid_folders_navigation_search_and_drag_drop(self):
        panel = self.panel
        grid = self.grid
        root_folders = {grid_item_value(i) for i in _items_of_kind(grid, GRID_KIND_FOLDER)}
        self.assertIn("World", root_folders)
        self.assertIn("Archive", root_folders)
        world_tile = _folder_tile(grid, "World")
        self.assertFalse(world_tile.icon().isNull())
        self.assertIn(folder_count_label(2), world_tile.text())
        visible_ids = {
            item.data(Qt.ItemDataRole.UserRole + 2)
            for item in _items_of_kind(grid, "item")
        }
        self.assertIn(self.at_c.id, visible_ids)

        panel._on_grid_item_double_clicked(world_tile)
        self.assertEqual(panel._grid_folder, "World")
        forest_tile = _folder_tile(grid, "World/Forest")
        self.assertIsNotNone(forest_tile)
        panel._on_grid_item_double_clicked(forest_tile)
        self.assertEqual(panel._grid_folder, "World/Forest")
        self.assertIsNotNone(_folder_tile(grid, "World/Forest/Deep"))
        self.assertIn(
            self.at_a.id,
            {
                item.data(Qt.ItemDataRole.UserRole + 2)
                for item in _items_of_kind(grid, "item")
            },
        )

        district_ids = {
            item.data(Qt.ItemDataRole.UserRole + 2)
            for item in _items_of_kind(grid, "item")
        }
        self.assertEqual(district_ids, {self.at_a.id})
        deep_tile = _folder_tile(grid, "World/Forest/Deep")
        panel._on_grid_item_double_clicked(deep_tile)
        self.assertEqual(panel._grid_folder, "World/Forest/Deep")
        self.assertIn(
            self.at_b.id,
            {
                item.data(Qt.ItemDataRole.UserRole + 2)
                for item in _items_of_kind(grid, "item")
            },
        )

        up_tile = _items_of_kind(grid, GRID_KIND_UP)[0]
        panel._on_grid_item_double_clicked(up_tile)
        self.assertEqual(panel._grid_folder, "World/Forest")

        # Search reaches nested collapsed/other folders and clears back to folder view.
        panel.edit_search.setText("Deep Path")
        panel.refresh()
        self.app.processEvents()
        self.assertEqual(_items_of_kind(grid, GRID_KIND_FOLDER), [])
        self.assertEqual(
            {
                item.data(Qt.ItemDataRole.UserRole + 2)
                for item in _items_of_kind(grid, "item")
            },
            {self.at_b.id},
        )
        panel._clear_path_grid_filters()
        panel._navigate_grid_folder("World/Forest")
        panel.refresh()

        # Drag Forest Road into the Deep subfolder with accent highlight.
        source_item = next(
            item
            for item in _items_of_kind(grid, "item")
            if item.data(Qt.ItemDataRole.UserRole + 2) == self.at_a.id
        )
        target_tile = _folder_tile(grid, "World/Forest/Deep")
        grid.scrollToItem(target_tile)
        self.app.processEvents()
        event = FakeDragEvent(
            _mime(_PATH_ITEMS_MIME, {"paths": [self.at_a.id]}),
            grid.visualItemRect(target_tile).center(),
            source=grid,
        )
        grid.dragMoveEvent(event)
        self.assertTrue(event.accepted)
        self.assertIs(grid.drop_target_item, target_tile)
        self.app.processEvents()
        grid.viewport().repaint()
        self.app.processEvents()
        self.assertAccentPainted(grid.viewport().grab().toImage(), "paths grid folder tile")
        grid.clear_drop_target()
        drop_event = FakeDragEvent(
            _mime(_PATH_ITEMS_MIME, {"paths": [self.at_a.id]}),
            grid.visualItemRect(target_tile).center(),
            source=grid,
        )
        grid.dropEvent(drop_event)
        self.assertTrue(drop_event.accepted)
        self.assertEqual(self.at_a.folder, "World/Forest/Deep")
        self.assertFalse(
            panel._grid_can_drop_paths(
                _mime(_PATH_ITEMS_MIME, {"folders": ["World"]}), "World/Forest"
            )
        )

        # Active selection and folder context survive grid -> list.
        panel._activate_path_by_id(self.at_b.id)
        panel.set_view_mode("list")
        self.assertEqual(panel._active_path_id, self.at_b.id)
        self.assertTrue(panel._find_folder_item("World/Forest/Deep").isExpanded())
        selected = panel.tree.selectedItems()
        self.assertTrue(
            any(
                item.data(0, Qt.ItemDataRole.UserRole + 2) == self.at_b.id
                for item in selected
            )
        )


class StampsGridFolderTests(GridFolderTestBase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.storage = os.path.join(self.tmp.name, "stamps.json")
        self.project = Project(map_width=8, map_height=8, tile_size=32)
        self.assets = AssetManager()
        self.manager = StampManager(storage_path=self.storage, project=self.project)
        self.stamps = []
        for name, folder, scope in (
            ("Oak", "Nature", "global"),
            ("Pine", "Nature/Trees", "global"),
            ("Barn", "Buildings", "global"),
            ("Loose Rock", "", "global"),
        ):
            preset = StampPreset(name=name, folder=folder, scope=scope)
            self.manager.add_stamp(preset)
            self.stamps.append(preset)
        self.manager.create_folder("Empty/Sub")
        self.panel = StampsLibraryPanel(self.manager, self.assets)
        self.panel.resize(520, 700)
        self.panel.show()
        self.app.processEvents()
        self.addCleanup(self.panel.close)
        self.grid = self.panel.list_stamps

    def test_stamps_grid_folders_navigation_search_and_drag_drop(self):
        panel = self.panel
        grid = self.grid
        root_folders = {grid_item_value(i) for i in _items_of_kind(grid, GRID_KIND_FOLDER)}
        self.assertIn("Nature", root_folders)
        self.assertIn("Buildings", root_folders)
        self.assertIn("Empty", root_folders)
        nature_tile = _folder_tile(grid, "Nature")
        self.assertFalse(nature_tile.icon().isNull())
        self.assertIn(folder_count_label(2), nature_tile.text())
        visible_ids = {
            item.data(Qt.ItemDataRole.UserRole)
            for item in _items_of_kind(grid, "item")
        }
        self.assertEqual(visible_ids, {s.id for s in self.stamps})

        panel._on_item_double_clicked(nature_tile)
        self.assertEqual(panel._folder_filter, "Nature")
        trees_tile = _folder_tile(grid, "Nature/Trees")
        self.assertIsNotNone(trees_tile)
        self.assertIsNotNone(_items_of_kind(grid, GRID_KIND_UP))
        direct_ids = {
            item.data(Qt.ItemDataRole.UserRole)
            for item in _items_of_kind(grid, "item")
        }
        self.assertEqual(direct_ids, {self.stamps[0].id})

        panel._on_item_double_clicked(trees_tile)
        self.assertEqual(panel._folder_filter, "Nature/Trees")
        self.assertEqual(panel.grid_breadcrumb.current_path(), "Nature/Trees")
        self.assertEqual(
            {
                item.data(Qt.ItemDataRole.UserRole)
                for item in _items_of_kind(grid, "item")
            },
            {self.stamps[1].id},
        )
        up_tile = _items_of_kind(grid, GRID_KIND_UP)[0]
        panel._on_item_double_clicked(up_tile)
        self.assertEqual(panel._folder_filter, "Nature")

        # Search finds stamps in another nested/root location from current folder.
        panel.edit_search.setText("Barn")
        panel.refresh()
        self.app.processEvents()
        self.assertEqual(_items_of_kind(grid, GRID_KIND_FOLDER), [])
        self.assertEqual(
            {
                item.data(Qt.ItemDataRole.UserRole)
                for item in _items_of_kind(grid, "item")
            },
            {self.stamps[2].id},
        )
        self.assertFalse(panel.grid_breadcrumb.isVisible())
        panel._clear_stamp_grid_filters()
        panel.refresh()
        self.assertEqual(panel._folder_filter, "Nature")
        self.assertEqual(
            {
                item.data(Qt.ItemDataRole.UserRole)
                for item in _items_of_kind(grid, "item")
            },
            {self.stamps[0].id},
        )

        # Drop Oak onto Buildings folder tile at All view with accent highlight.
        panel._navigate_stamp_folder(None)
        self.app.processEvents()
        target_tile = _folder_tile(grid, "Buildings")
        grid.scrollToItem(target_tile)
        self.app.processEvents()
        event = FakeDragEvent(
            _mime(STAMP_MIME, {"ids": [self.stamps[0].id]}),
            grid.visualItemRect(target_tile).center(),
            source=grid,
        )
        grid.dragMoveEvent(event)
        self.assertTrue(event.accepted)
        self.assertIs(grid.drop_target_item, target_tile)
        self.app.processEvents()
        grid.viewport().repaint()
        self.app.processEvents()
        self.assertAccentPainted(grid.viewport().grab().toImage(), "stamps grid folder tile")
        grid.clear_drop_target()
        drop_event = FakeDragEvent(
            _mime(STAMP_MIME, {"ids": [self.stamps[0].id]}),
            grid.visualItemRect(target_tile).center(),
            source=grid,
        )
        grid.dropEvent(drop_event)
        self.assertTrue(drop_event.accepted)
        self.assertEqual(self.stamps[0].folder, "Buildings")
        with open(self.storage, "r", encoding="utf-8") as handle:
            saved = json.load(handle)
        self.assertEqual(
            {row["name"]: row["folder"] for row in saved["stamps"]}["Oak"],
            "Buildings",
        )
        self.assertFalse(
            panel._grid_can_drop_stamps(
                _mime(STAMP_FOLDER_MIME, {"folder": "Nature"}), "Nature/Trees"
            )
        )

        # Folder filter and stamp selection survive grid -> list -> grid.
        panel._navigate_stamp_folder("Nature/Trees")
        panel.stamp_manager.set_active_stamp(self.stamps[1].id)
        grid.clearSelection()
        pine_tile = next(
            item
            for item in _items_of_kind(grid, "item")
            if item.data(Qt.ItemDataRole.UserRole) == self.stamps[1].id
        )
        pine_tile.setSelected(True)
        panel.set_view_mode("list")
        self.assertEqual(panel._folder_filter, "Nature/Trees")
        self.assertIn(self.stamps[1].id, panel.selected_stamp_ids())
        panel.set_view_mode("grid")
        self.assertEqual(panel._folder_filter, "Nature/Trees")
        self.assertIn(self.stamps[1].id, panel.selected_stamp_ids())


if __name__ == "__main__":
    unittest.main()
