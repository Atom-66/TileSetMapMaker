# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Regression tests for manual (drag & drop) ordering in all library panels."""

import json
import os
import tempfile
import unittest
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image as PILImage
from PyQt6.QtCore import QMimeData, QPoint, QPointF, QSettings, Qt
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.autotile_engine import AutoTileEngine
from tileset_map_maker.core.config_manager import ConfigManager
from tileset_map_maker.core.manual_order import manual_order_key, move_items_before_after
from tileset_map_maker.core.project_io import ProjectIO
from tileset_map_maker.core.rpg_autotile import create_rpg_autotile_from_tile
from tileset_map_maker.core.stamp_manager import StampManager
from tileset_map_maker.models.asset import AssetType, TilesetConfig
from tileset_map_maker.models.project import Project
from tileset_map_maker.models.stamp import StampPreset
from tileset_map_maker.ui.grid_folder_view import (
    GRID_KIND_FOLDER,
    grid_item_kind,
    grid_item_value,
)
from tileset_map_maker.ui.paths_panel import (
    PathsPanel,
    _PATH_ITEMS_MIME,
    _ROLE_ITEM_ID,
    _ROLE_ITEM_TYPE,
)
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


class ManualOrderBase(unittest.TestCase):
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
        for y in range(image.height()):
            for x in range(image.width()):
                color = image.pixelColor(x, y)
                if (
                    abs(color.red() - self.accent.red()) < 35
                    and abs(color.green() - self.accent.green()) < 35
                    and abs(color.blue() - self.accent.blue()) < 35
                ):
                    hits += 1
        self.assertGreaterEqual(hits, min_pixels, f"Accent indicator missing in {label} ({hits} px)")

    def _grid_item(self, grid, kind: str, value: str):
        for index in range(grid.count()):
            item = grid.item(index)
            if item is not None and grid_item_kind(item) == kind and grid_item_value(item) == value:
                return item
        return None


class ManualOrderUtilityTests(unittest.TestCase):
    def test_move_items_before_after_preserves_order_and_handles_unknown(self):
        self.assertEqual(
            move_items_before_after(["a", "b", "c", "d"], ["d"], "a", False),
            ["d", "a", "b", "c"],
        )
        self.assertEqual(
            move_items_before_after(["a", "b", "c", "d"], ["b", "c"], "a", False),
            ["b", "c", "a", "d"],
        )
        self.assertEqual(
            move_items_before_after(["a", "b", "c"], ["x"], "b", True),
            ["a", "b", "c"],
        )
        self.assertEqual(
            move_items_before_after(["a", "b"], ["a"], "a", False),
            ["a", "b"],
        )

    def test_manual_order_key_puts_unpositioned_new_items_last(self):
        self.assertLess(
            manual_order_key(1, "Zeta"),
            manual_order_key(0, "Alpha"),
        )


class TilesetManualOrderTests(ManualOrderBase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.settings = QSettings(
            os.path.join(self.tmp.name, "settings.ini"), QSettings.Format.IniFormat
        )
        self.config = ConfigManager(custom_config_path=os.path.join(self.tmp.name, "config.json"))
        self.manager = AssetManager()
        self.manager.category_tree.add_category_path("A/Sub")
        self.manager.category_tree.add_category_path("B")
        self.manager.category_tree.add_category_path("C")
        self.root_assets = []
        for index, name in enumerate(("Alpha Root", "Beta Root", "Gamma Root")):
            path = os.path.join(self.tmp.name, f"root_{index}.png")
            PILImage.new("RGB", (32, 32), (20 + index * 40, 40, 80)).save(path)
            asset, _, error = self.manager.import_single_file(
                path, target_category_path="Custom", force_asset_type=AssetType.TILESET
            )
            self.assertFalse(error)
            asset.name = name
            self.manager.move_asset(asset.id, "")
            self.root_assets.append(asset)
        self.a_assets = []
        for index, name in enumerate(("Delta", "Epsilon", "Zeta")):
            path = os.path.join(self.tmp.name, f"a_{index}.png")
            PILImage.new("RGB", (32, 32), (90, 30 + index * 40, 30)).save(path)
            asset, _, error = self.manager.import_single_file(
                path, target_category_path="A", force_asset_type=AssetType.TILESET
            )
            self.assertFalse(error)
            asset.name = name
            self.a_assets.append(asset)
        self.palette = TilesetPaletteWidget(
            self.manager, self.config, settings=self.settings
        )
        self.palette.resize(520, 760)
        self.palette.splitter.setSizes([260, 500])
        self.palette.expanded_folders = ["A"]
        self.palette.refresh_tilesets()
        self.palette.show()
        self.app.processEvents()
        self.addCleanup(self.palette.close)
        self.tree = self.palette.tree

    def _tree_item(self, kind: str, value: str):
        return self.tree._find_item_by_key((kind, value))

    def _drag_tree(self, payload, target_item, y_offset=None, drop=False):
        self.tree.scrollToItem(target_item)
        self.app.processEvents()
        rect = self.tree.visualItemRect(target_item)
        y = rect.top() + 2 if y_offset is None else y_offset
        point = QPoint(rect.center().x(), y)
        event = FakeDragEvent(_mime(TilesetTreeWidget.LIBRARY_MIME, payload), point, source=self.tree)
        self.tree.dragMoveEvent(event)
        return event, point

    def _drop_tree(self, payload, target_item, y_offset=None):
        self.tree.scrollToItem(target_item)
        self.app.processEvents()
        rect = self.tree.visualItemRect(target_item)
        y = rect.top() + 2 if y_offset is None else y_offset
        event = FakeDragEvent(
            _mime(TilesetTreeWidget.LIBRARY_MIME, payload),
            QPoint(rect.center().x(), y),
            source=self.tree,
        )
        self.tree.dropEvent(event)
        return event

    def test_root_reorder_switches_to_custom_paints_accent_and_persists(self):
        palette = self.palette
        tree = self.tree
        r1, r2, r3 = self.root_assets
        target = self._tree_item("tileset", r1.id)
        self.assertIsNotNone(target)
        preview_event, _point = self._drag_tree([["tileset", r3.id]], target)
        self.assertTrue(preview_event.accepted)
        self.assertIs(tree._drop_between_item, target)
        self.assertFalse(tree._drop_between_after)
        self.app.processEvents()
        tree.viewport().repaint()
        self.app.processEvents()
        self.assertAccentPainted(tree.viewport().grab().toImage(), "tileset tree between")

        drop_event = self._drop_tree([["tileset", r3.id]], target)
        self.assertTrue(drop_event.accepted)
        self.assertEqual(palette.combo_lib_sort.currentData(), "custom")
        self.assertEqual(self.manager.category_tree.root.asset_ids[:3], [r3.id, r1.id, r2.id])
        self.assertEqual(self.settings.value("library/sort_mode"), "custom")
        top_ids = [
            tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole + 1)
            for i in range(tree.topLevelItemCount())
            if tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole) == "tileset"
        ]
        self.assertEqual(top_ids, [r3.id, r1.id, r2.id])

        # Filter/search and grid/list switching keep the manual order.
        palette.txt_library_search.setText("Root")
        palette._apply_library_filter()
        palette._clear_library_search_and_filter()
        palette.set_library_view_mode("grid")
        self.app.processEvents()
        grid_root_ids = [
            grid_item_value(palette.grid_list.item(i))
            for i in range(palette.grid_list.count())
            if grid_item_kind(palette.grid_list.item(i)) == "item"
        ]
        self.assertEqual(grid_root_ids, [r3.id, r1.id, r2.id])
        palette.set_library_view_mode("list")
        self.app.processEvents()
        self.assertEqual(self.manager.category_tree.root.asset_ids[:3], [r3.id, r1.id, r2.id])

        # Switching to an automatic sort still uses alphabetical order; custom restores manual.
        palette.combo_lib_sort.setCurrentIndex(palette.combo_lib_sort.findData("name"))
        self.assertEqual(
            [a.id for a in palette._sorted_filtered_tilesets() if not a.category_path],
            [r1.id, r2.id, r3.id],
        )
        palette.combo_lib_sort.setCurrentIndex(palette.combo_lib_sort.findData("custom"))
        self.assertEqual(
            [a.id for a in palette._sorted_filtered_tilesets() if not a.category_path],
            [r3.id, r1.id, r2.id],
        )

        # Restart restores manual order and sort mode from persisted data/settings.
        restored = AssetManager()
        ConfigManager(custom_config_path=os.path.join(self.tmp.name, "config.json")).restore_tileset_library(restored)
        palette2 = TilesetPaletteWidget(restored, self.config, settings=self.settings)
        self.addCleanup(palette2.close)
        self.assertEqual(palette2.combo_lib_sort.currentData(), "custom")
        self.assertEqual(restored.category_tree.root.asset_ids[:3], [r3.id, r1.id, r2.id])

        # .tmmap container preserves manual asset and folder order.
        tmmap = os.path.join(self.tmp.name, "library.tmmap")
        self.assertTrue(ProjectIO.save_project(Project(), self.manager, tmmap))
        loaded_manager = AssetManager()
        self.assertIsNotNone(ProjectIO.load_project(tmmap, loaded_manager))
        self.assertEqual(loaded_manager.category_tree.root.asset_ids[:3], [r3.id, r1.id, r2.id])

    def test_folder_and_subfolder_reorder_multi_selection_and_new_deleted_items(self):
        palette = self.palette
        tree = self.tree
        # Reorder root folders: drag C before A.
        folder_a = palette._find_folder_item("A")
        folder_c = palette._find_folder_item("C")
        self.assertIsNotNone(folder_a)
        self.assertIsNotNone(folder_c)
        event = self._drop_tree([["folder", "C"]], folder_a)
        self.assertTrue(event.accepted)
        self.assertEqual(self.manager.category_tree.root.child_order[:3], ["C", "A", "B"])
        palette.set_library_view_mode("grid")
        self.app.processEvents()
        folder_paths = [
            grid_item_value(palette.grid_list.item(i))
            for i in range(palette.grid_list.count())
            if grid_item_kind(palette.grid_list.item(i)) == GRID_KIND_FOLDER
        ]
        self.assertEqual(folder_paths[:3], ["C", "A", "B"])
        palette.set_library_view_mode("list")
        self.app.processEvents()

        # Multi-select reorder inside folder A: move Epsilon+Zeta before Delta.
        a1, a2, a3 = self.a_assets
        node_a = self.manager.category_tree.get_node("A")
        self.assertEqual(node_a.asset_ids[:3], [a1.id, a2.id, a3.id])
        target = self._tree_item("tileset", a1.id)
        self.assertIsNotNone(target)
        move_event = self._drop_tree(
            [["tileset", a2.id], ["tileset", a3.id]], target
        )
        self.assertTrue(move_event.accepted)
        self.assertEqual(node_a.asset_ids[:3], [a2.id, a3.id, a1.id])
        refreshed_target = self._tree_item("tileset", a1.id)
        self.assertIsNotNone(refreshed_target)
        displayed = [
            refreshed_target.parent().child(i).data(0, Qt.ItemDataRole.UserRole + 1)
            for i in range(refreshed_target.parent().childCount())
            if refreshed_target.parent().child(i).data(0, Qt.ItemDataRole.UserRole) == "tileset"
        ]
        self.assertEqual(displayed[:3], [a2.id, a3.id, a1.id])

        # Existing folder move (drop on folder center) still moves instead of reordering.
        palette.set_library_view_mode("grid")
        self.app.processEvents()
        grid = palette.grid_list
        source_tile = self._grid_item(grid, "item", a2.id)
        folder_b_tile = self._grid_item(grid, GRID_KIND_FOLDER, "B")
        palette._navigate_grid_folder("A")
        self.app.processEvents()
        source_tile = self._grid_item(grid, "item", a2.id)
        self.assertIsNotNone(source_tile)
        palette.set_library_view_mode("list")
        self.app.processEvents()
        folder_b_item = palette._find_folder_item("B")
        center_event = FakeDragEvent(
            _mime(TilesetTreeWidget.LIBRARY_MIME, [["tileset", a2.id]]),
            self.tree.visualItemRect(folder_b_item).center(),
            source=self.tree,
        )
        self.tree.dropEvent(center_event)
        self.assertTrue(center_event.accepted)
        self.assertEqual(self.manager.get_asset(a2.id).category_path, "B")

        # New asset appends at the end of the custom order; deleting keeps the rest stable.
        node_a = self.manager.category_tree.get_node("A")
        before = list(node_a.asset_ids)
        new_path = os.path.join(self.tmp.name, "new_a.png")
        PILImage.new("RGB", (32, 32), (200, 200, 40)).save(new_path)
        new_asset, _, _ = self.manager.import_single_file(
            new_path, target_category_path="A", force_asset_type=AssetType.TILESET
        )
        new_asset.name = "Newest"
        palette.refresh_tilesets()
        self.assertEqual(node_a.asset_ids[-1], new_asset.id)
        for aid in before:
            self.assertIn(aid, node_a.asset_ids)
        removed_id = a3.id
        self.manager.remove_asset(removed_id)
        palette.refresh_tilesets()
        self.assertNotIn(removed_id, node_a.asset_ids)
        self.assertLess(node_a.asset_ids.index(a1.id), node_a.asset_ids.index(new_asset.id))
        self.assertEqual(
            [a.id for a in palette._sorted_filtered_tilesets() if a.id in node_a.asset_ids],
            node_a.asset_ids,
        )

    def test_grid_between_reorder_and_accent_indicator(self):
        palette = self.palette
        palette.set_library_view_mode("grid")
        self.app.processEvents()
        grid = palette.grid_list
        r1, r2, r3 = self.root_assets
        source_tile = self._grid_item(grid, "item", r3.id)
        target_tile = self._grid_item(grid, "item", r1.id)
        self.assertIsNotNone(source_tile)
        self.assertIsNotNone(target_tile)
        grid.scrollToItem(target_tile)
        self.app.processEvents()
        rect = grid.visualItemRect(target_tile)
        point = QPoint(rect.left() + 2, rect.center().y())
        move_event = FakeDragEvent(
            _mime(TilesetTreeWidget.LIBRARY_MIME, [["tileset", r3.id]]), point, source=grid
        )
        grid.dragMoveEvent(move_event)
        self.assertTrue(move_event.accepted)
        self.assertIs(grid.drop_between_item, target_tile)
        self.assertFalse(grid.drop_between_after)
        self.app.processEvents()
        grid.viewport().repaint()
        self.app.processEvents()
        self.assertAccentPainted(grid.viewport().grab().toImage(), "tileset grid between")

        drop_event = FakeDragEvent(
            _mime(TilesetTreeWidget.LIBRARY_MIME, [["tileset", r3.id]]), point, source=grid
        )
        grid.dropEvent(drop_event)
        self.assertTrue(drop_event.accepted)
        self.assertEqual(palette.combo_lib_sort.currentData(), "custom")
        self.assertEqual(self.manager.category_tree.root.asset_ids[:3], [r3.id, r1.id, r2.id])
        self.assertEqual(palette._grid_folder, "")


class StampsManualOrderTests(ManualOrderBase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.settings = QSettings(
            os.path.join(self.tmp.name, "settings.ini"), QSettings.Format.IniFormat
        )
        self.storage = os.path.join(self.tmp.name, "stamps.json")
        self.project = Project(map_width=8, map_height=8, tile_size=32)
        self.assets = AssetManager()
        self.manager = StampManager(storage_path=self.storage, project=self.project)
        self.root_stamps = []
        for name in ("Root A", "Root B", "Root C"):
            preset = StampPreset(name=name, folder="", scope="global")
            self.manager.add_stamp(preset)
            self.root_stamps.append(preset)
        self.nature_stamps = []
        for name in ("Maple", "Oak", "Pine"):
            preset = StampPreset(name=name, folder="Nature", scope="global")
            self.manager.add_stamp(preset)
            self.nature_stamps.append(preset)
        for folder in ("Nature", "Buildings", "Empty", "Zeta"):
            self.manager.create_folder(folder)
        self.project_stamp = StampPreset(name="Project Root", folder="", scope="project")
        self.manager.add_stamp(self.project_stamp)
        self.manager.save_to_disk()
        self.panel = StampsLibraryPanel(
            self.manager, self.assets, settings=self.settings
        )
        self.panel.resize(520, 720)
        self.panel.show()
        self.app.processEvents()
        self.addCleanup(self.panel.close)
        self.grid = self.panel.list_stamps

    def _grid_point(self, item, before=True, vertical=False):
        rect = self.grid.visualItemRect(item)
        if vertical:
            return QPoint(rect.center().x(), rect.top() + 2 if before else rect.bottom() - 2)
        return QPoint(rect.left() + 2 if before else rect.right() - 2, rect.center().y())

    def test_grid_and_list_stamp_reorder_multi_select_and_persistence(self):
        panel = self.panel
        manager = self.manager
        grid = self.grid
        r_a, r_b, r_c = self.root_stamps
        target = self._grid_item(grid, "item", r_a.id)
        source = self._grid_item(grid, "item", r_c.id)
        self.assertIsNotNone(target)
        self.assertIsNotNone(source)
        grid.scrollToItem(target)
        self.app.processEvents()
        point = self._grid_point(target, before=True)
        move_event = FakeDragEvent(_mime(STAMP_MIME, {"ids": [r_c.id]}), point, source=grid)
        grid.dragMoveEvent(move_event)
        self.assertTrue(move_event.accepted)
        self.assertIs(grid.drop_between_item, target)
        self.app.processEvents()
        grid.viewport().repaint()
        self.app.processEvents()
        self.assertAccentPainted(grid.viewport().grab().toImage(), "stamps grid between")
        drop_event = FakeDragEvent(_mime(STAMP_MIME, {"ids": [r_c.id]}), point, source=grid)
        grid.dropEvent(drop_event)
        self.assertTrue(drop_event.accepted)
        self.assertEqual(panel.cmb_sort.currentData(), "custom")
        self.assertEqual(self.settings.value("stamps_panel/sort_mode"), "custom")
        ordered_root = [
            s.id for s in manager.query_stamps(folder="", sort_by="custom")
        ]
        self.assertEqual(
            ordered_root[:4],
            [self.project_stamp.id, r_c.id, r_a.id, r_b.id],
        )
        # Project stamp order is persisted in project state / .tmmap.
        self.assertIn(self.project_stamp.id, ordered_root)
        reordered_project = next(
            row for row in self.project.to_dict()["project_stamps"]
            if row["id"] == self.project_stamp.id
        )
        self.assertGreater(int(reordered_project["sort_order"]), 0)
        tmmap = os.path.join(self.tmp.name, "stamps.tmmap")
        self.assertTrue(ProjectIO.save_project(self.project, self.assets, tmmap, stamp_manager=manager))

        # Multi-selection in folder Nature, tested in List view with its horizontal indicator.
        panel._navigate_stamp_folder("Nature")
        panel.set_view_mode("list")
        self.app.processEvents()
        grid = panel.list_stamps
        m_maple, m_oak, m_pine = self.nature_stamps
        target = self._grid_item(grid, "item", m_maple.id)
        self.assertIsNotNone(target)
        grid.scrollToItem(target)
        self.app.processEvents()
        point = self._grid_point(target, before=True, vertical=True)
        move_event = FakeDragEvent(
            _mime(STAMP_MIME, {"ids": [m_oak.id, m_pine.id]}), point, source=grid
        )
        grid.dragMoveEvent(move_event)
        self.assertTrue(move_event.accepted)
        self.assertIs(grid.drop_between_item, target)
        self.app.processEvents()
        grid.viewport().repaint()
        self.app.processEvents()
        self.assertAccentPainted(grid.viewport().grab().toImage(), "stamps list between")
        drop_event = FakeDragEvent(
            _mime(STAMP_MIME, {"ids": [m_oak.id, m_pine.id]}), point, source=grid
        )
        grid.dropEvent(drop_event)
        self.assertTrue(drop_event.accepted)
        ordered_nature = [
            s.id for s in manager.query_stamps(folder="Nature", sort_by="custom")
            if s.folder == "Nature"
        ]
        self.assertEqual(ordered_nature, [m_oak.id, m_pine.id, m_maple.id])

        # Exact order persisted in global JSON; reload restores it.
        with open(self.storage, "r", encoding="utf-8") as handle:
            saved = json.load(handle)
        saved_orders = {row["id"]: row["sort_order"] for row in saved["stamps"]}
        self.assertGreater(saved_orders[m_oak.id], 0)
        self.assertLess(saved_orders[m_oak.id], saved_orders[m_pine.id])
        self.assertLess(saved_orders[m_pine.id], saved_orders[m_maple.id])
        reloaded = StampManager(storage_path=self.storage)
        self.assertEqual(
            [s.id for s in reloaded.query_stamps(folder="", sort_by="custom")][:3],
            [r_c.id, r_a.id, r_b.id],
        )
        self.assertEqual(
            [
                s.id for s in reloaded.query_stamps(folder="Nature", sort_by="custom")
                if s.folder == "Nature"
            ],
            [m_oak.id, m_pine.id, m_maple.id],
        )
        # Automatic sorts are not broken by manual order.
        self.assertEqual(
            [s.name for s in reloaded.query_stamps(folder="", sort_by="name")],
            ["Root A", "Root B", "Root C"],
        )

        # New stamp is appended at the end; removed stamps do not corrupt order.
        new_stamp = StampPreset(name="Zzz New", folder="", scope="global")
        manager.add_stamp(new_stamp)
        panel._navigate_stamp_folder("")
        panel.refresh()
        ordered_with_new = [s.id for s in manager.query_stamps(folder="", sort_by="custom")]
        self.assertEqual(ordered_with_new[-1], new_stamp.id)
        manager.remove_stamp(r_a.id)
        ordered_after_delete = [s.id for s in manager.query_stamps(folder="", sort_by="custom")]
        self.assertNotIn(r_a.id, ordered_after_delete)
        self.assertLess(ordered_after_delete.index(r_c.id), ordered_after_delete.index(r_b.id))

    def test_folder_reorder_tree_indicator_and_persistence(self):
        panel = self.panel
        panel.set_view_mode("list")
        panel.refresh()
        self.app.processEvents()
        tree = panel.folder_tree
        # Tree folders at root: Buildings, Empty, Nature, Zeta (custom order unavailable yet).
        zeta = panel._find_folder_tree_item("Zeta", "folder")
        buildings = panel._find_folder_tree_item("Buildings", "folder")
        self.assertIsNotNone(zeta)
        self.assertIsNotNone(buildings)
        tree.scrollToItem(buildings)
        self.app.processEvents()
        rect = tree.visualItemRect(buildings)
        point = QPoint(rect.center().x(), rect.top() + 2)
        move_event = FakeDragEvent(
            _mime(STAMP_FOLDER_MIME, {"folder": "Zeta"}), point, source=tree
        )
        tree.dragMoveEvent(move_event)
        self.assertTrue(move_event.accepted)
        self.assertIs(tree._drop_between_item, buildings)
        self.app.processEvents()
        tree.viewport().repaint()
        self.app.processEvents()
        self.assertAccentPainted(tree.viewport().grab().toImage(), "stamps folder tree between")
        drop_event = FakeDragEvent(
            _mime(STAMP_FOLDER_MIME, {"folder": "Zeta"}), point, source=tree
        )
        tree.dropEvent(drop_event)
        self.assertTrue(drop_event.accepted)
        self.assertEqual(panel.cmb_sort.currentData(), "custom")
        ordered_root_folders = self.manager.ordered_child_folders("")
        self.assertEqual(ordered_root_folders[:4], ["Zeta", "Buildings", "Empty", "Nature"])
        with open(self.storage, "r", encoding="utf-8") as handle:
            saved = json.load(handle)
        self.assertEqual(saved["folder_order"][""][:4], ["Zeta", "Buildings", "Empty", "Nature"])
        reloaded = StampManager(storage_path=self.storage)
        self.assertEqual(reloaded.ordered_child_folders("")[:4], ["Zeta", "Buildings", "Empty", "Nature"])
        # .tmmap also carries stamp folder ordering.
        tmmap = os.path.join(self.tmp.name, "folder_order.tmmap")
        self.assertTrue(
            ProjectIO.save_project(self.project, self.assets, tmmap, stamp_manager=self.manager)
        )
        with zipfile.ZipFile(tmmap, "r") as zf:
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        self.assertEqual(manifest["stamps"]["folder_order"][""][:4], ["Zeta", "Buildings", "Empty", "Nature"])
        # New folder appends at the end.
        reloaded.create_folder("Aardvark New")
        self.assertEqual(reloaded.ordered_child_folders("")[-1], "Aardvark New")

        # Folder drop on center still moves a stamp into the folder.
        panel._navigate_stamp_folder(None)
        target_folder = panel._find_folder_tree_item("Buildings", "folder")
        tree.scrollToItem(target_folder)
        self.app.processEvents()
        center_event = FakeDragEvent(
            _mime(STAMP_MIME, {"ids": [self.root_stamps[0].id]}),
            tree.visualItemRect(target_folder).center(),
            source=tree,
        )
        tree.dropEvent(center_event)
        self.assertTrue(center_event.accepted)
        self.assertEqual(self.root_stamps[0].folder, "Buildings")

        # Grid folder tiles also reorder folders at their sibling level.
        panel.set_view_mode("grid")
        panel._navigate_stamp_folder(None)
        self.app.processEvents()
        grid = panel.list_stamps
        zeta_tile = self._grid_item(grid, GRID_KIND_FOLDER, "Zeta")
        buildings_tile = self._grid_item(grid, GRID_KIND_FOLDER, "Buildings")
        self.assertIsNotNone(zeta_tile)
        self.assertIsNotNone(buildings_tile)
        grid.scrollToItem(buildings_tile)
        self.app.processEvents()
        point = self._grid_point(buildings_tile, before=True)
        grid_event = FakeDragEvent(
            _mime(STAMP_FOLDER_MIME, {"folder": "Zeta"}), point, source=grid
        )
        grid.dragMoveEvent(grid_event)
        self.assertTrue(grid_event.accepted)
        self.assertIs(grid.drop_between_item, buildings_tile)
        grid.dropEvent(
            FakeDragEvent(_mime(STAMP_FOLDER_MIME, {"folder": "Zeta"}), point, source=grid)
        )
        self.assertEqual(self.manager.ordered_child_folders("")[:2], ["Zeta", "Buildings"])


class PathsManualOrderTests(ManualOrderBase):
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
        self.root_paths = []
        for index, name in enumerate(("Root A", "Root B", "Root C")):
            at = create_rpg_autotile_from_tile(
                name, self.asset.id, img, index, 0, tile_size=32, material_type="organic"
            )
            self.engine.register_rpg_autotile(at, self.assets)
            self.root_paths.append(at)
        self.folder_paths = []
        for index, name in enumerate(("Maple", "Oak", "Pine")):
            at = create_rpg_autotile_from_tile(
                name, self.asset.id, img, index, 1, tile_size=32, material_type="organic"
            )
            at.folder = "World/Forest"
            self.engine.register_rpg_autotile(at, self.assets)
            self.folder_paths.append(at)
        self.panel = PathsPanel(self.engine, self.assets, settings=self.settings)
        self.panel._custom_folders = ["World", "World/Forest", "Archive", "Zeta"]
        self.panel._save_custom_folders()
        self.panel._expanded_folders = {"World"}
        self.panel.resize(520, 760)
        self.panel.show()
        self.panel.refresh()
        self.app.processEvents()
        self.addCleanup(self.panel.close)
        self.tree = self.panel.tree

    def _tree_item(self, kind: str, value: str):
        stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while stack:
            item = stack.pop()
            if item is None:
                continue
            if item.data(0, _ROLE_ITEM_TYPE) == kind and item.data(0, _ROLE_ITEM_ID) == value:
                return item
            for idx in range(item.childCount()):
                stack.append(item.child(idx))
        return None

    def _drop_tree(self, payload, target_item, y_offset=None):
        self.tree.scrollToItem(target_item)
        self.app.processEvents()
        rect = self.tree.visualItemRect(target_item)
        y = rect.top() + 2 if y_offset is None else y_offset
        event = FakeDragEvent(
            _mime(_PATH_ITEMS_MIME, payload),
            QPoint(rect.center().x(), y),
            source=self.tree,
        )
        self.tree.dropEvent(event)
        return event

    def test_root_and_folder_path_reorder_multi_select_and_persistence(self):
        panel = self.panel
        tree = self.tree
        r_a, r_b, r_c = self.root_paths
        target = self._tree_item("path", r_a.id)
        self.assertIsNotNone(target)
        tree.scrollToItem(target)
        self.app.processEvents()
        rect = tree.visualItemRect(target)
        point = QPoint(rect.center().x(), rect.top() + 2)
        move_event = FakeDragEvent(
            _mime(_PATH_ITEMS_MIME, {"paths": [r_c.id]}), point, source=tree
        )
        tree.dragMoveEvent(move_event)
        self.assertTrue(move_event.accepted)
        self.assertIs(tree._drop_between_item, target)
        self.app.processEvents()
        tree.viewport().repaint()
        self.app.processEvents()
        self.assertAccentPainted(tree.viewport().grab().toImage(), "paths tree between")
        drop_event = FakeDragEvent(
            _mime(_PATH_ITEMS_MIME, {"paths": [r_c.id]}), point, source=tree
        )
        tree.dropEvent(drop_event)
        self.assertTrue(drop_event.accepted)
        self.assertEqual(panel.cmb_sort.currentData(), "custom")
        self.assertEqual(self.settings.value("paths_panel/sort_mode"), "custom")
        self.assertEqual(
            [a.id for a in panel._filtered_sorted_autotiles() if a.folder == ""],
            [r_c.id, r_a.id, r_b.id],
        )
        self.assertGreater(r_c.sort_order, 0)
        self.assertLess(r_c.sort_order, r_a.sort_order)
        self.assertLess(r_a.sort_order, r_b.sort_order)

        # Persist in autotile config and .tmmap payload.
        cfg = ConfigManager(custom_config_path=os.path.join(self.tmp.name, "config.json"))
        self.assertTrue(cfg.save_autotile_rules(self.engine))
        saved_rules = cfg.config_data["autotile_library"]["rpg_autotiles"]
        self.assertLess(
            saved_rules[r_c.id]["sort_order"],
            saved_rules[r_a.id]["sort_order"],
        )
        self.assertLess(
            saved_rules[r_a.id]["sort_order"],
            saved_rules[r_b.id]["sort_order"],
        )
        project = Project()
        tmmap = os.path.join(self.tmp.name, "paths.tmmap")
        self.assertTrue(ProjectIO.save_project(project, self.assets, tmmap, autotile_engine=self.engine))
        restored_assets = AssetManager()
        restored_engine = AutoTileEngine(asset_manager=restored_assets)
        loaded_project = ProjectIO.load_project(
            tmmap, restored_assets, autotile_engine=restored_engine
        )
        self.assertIsNotNone(loaded_project)
        panel2 = PathsPanel(restored_engine, restored_assets, settings=self.settings)
        self.addCleanup(panel2.close)
        self.assertEqual(panel2.cmb_sort.currentData(), "custom")
        self.assertEqual(
            [a.id for a in panel2._filtered_sorted_autotiles() if a.folder == ""][:3],
            [r_c.id, r_a.id, r_b.id],
        )

        # Multi-select reorder in folder World/Forest.
        m_maple, m_oak, m_pine = self.folder_paths
        target = self._tree_item("path", m_maple.id)
        self.assertIsNotNone(target)
        move_event = self._drop_tree(
            {"paths": [m_oak.id, m_pine.id]}, target
        )
        self.assertTrue(move_event.accepted)
        self.assertEqual(
            [
                a.id for a in panel._filtered_sorted_autotiles()
                if a.folder == "World/Forest"
            ],
            [m_oak.id, m_pine.id, m_maple.id],
        )

        # New path goes to the end; archived/deleted item does not corrupt the order.
        new_at = create_rpg_autotile_from_tile(
            "Zzz New Path",
            self.asset.id,
            self.assets.get_pixmap(self.asset.id).toImage(),
            2,
            2,
            tile_size=32,
            material_type="organic",
        )
        self.engine.register_rpg_autotile(new_at, self.assets)
        panel.refresh()
        ordered_root = [
            a.id for a in panel._filtered_sorted_autotiles() if a.folder == ""
        ]
        self.assertEqual(ordered_root[-1], new_at.id)
        self.engine.archive_rpg_autotile(r_a.id)
        panel.refresh()
        ordered_after = [
            a.id for a in panel._filtered_sorted_autotiles() if a.folder == ""
        ]
        self.assertNotIn(r_a.id, ordered_after)
        self.assertLess(ordered_after.index(r_c.id), ordered_after.index(r_b.id))

        # Automatic sorts remain intact; custom restores manual order.
        panel.cmb_sort.setCurrentIndex(panel.cmb_sort.findData("name"))
        self.assertEqual(
            [a.name for a in panel._filtered_sorted_autotiles() if a.folder == ""],
            sorted([a.name for a in panel._filtered_sorted_autotiles() if a.folder == ""], key=str.lower),
        )
        panel.cmb_sort.setCurrentIndex(panel.cmb_sort.findData("custom"))
        self.assertEqual(
            [a.id for a in panel._filtered_sorted_autotiles() if a.folder == ""],
            ordered_after,
        )

    def test_folder_reorder_and_grid_path_reorder_with_persistence(self):
        panel = self.panel
        tree = self.tree
        zeta = panel._find_folder_item("Zeta")
        archive = panel._find_folder_item("Archive")
        self.assertIsNotNone(zeta)
        self.assertIsNotNone(archive)
        tree.scrollToItem(archive)
        self.app.processEvents()
        rect = tree.visualItemRect(archive)
        point = QPoint(rect.center().x(), rect.top() + 2)
        move_event = FakeDragEvent(
            _mime(_PATH_ITEMS_MIME, {"folders": ["Zeta"]}), point, source=tree
        )
        tree.dragMoveEvent(move_event)
        self.assertTrue(move_event.accepted)
        self.assertIs(tree._drop_between_item, archive)
        self.app.processEvents()
        tree.viewport().repaint()
        self.app.processEvents()
        self.assertAccentPainted(tree.viewport().grab().toImage(), "paths folder between")
        drop_event = FakeDragEvent(
            _mime(_PATH_ITEMS_MIME, {"folders": ["Zeta"]}), point, source=tree
        )
        tree.dropEvent(drop_event)
        self.assertTrue(drop_event.accepted)
        self.assertEqual(panel.cmb_sort.currentData(), "custom")
        ordered = panel._ordered_child_folder_paths("")
        self.assertEqual(ordered[0], "Zeta")
        self.assertLess(ordered.index("Zeta"), ordered.index("Archive"))
        stored_raw = self.settings.value("paths_panel/folder_order", "")
        self.assertIn("Zeta", stored_raw)
        panel3 = PathsPanel(self.engine, self.assets, settings=self.settings)
        self.addCleanup(panel3.close)
        ordered3 = panel3._ordered_child_folder_paths("")
        self.assertEqual(ordered3[0], "Zeta")
        self.assertLess(ordered3.index("Zeta"), ordered3.index("Archive"))

        # Grid item reorder with vertical accent indicator.
        panel.set_view_mode("grid")
        panel._navigate_grid_folder("")
        self.app.processEvents()
        grid = panel.grid_list
        r_a, r_b, r_c = self.root_paths
        source_tile = self._grid_item(grid, "item", r_c.id)
        target_tile = self._grid_item(grid, "item", r_a.id)
        self.assertIsNotNone(source_tile)
        self.assertIsNotNone(target_tile)
        grid.scrollToItem(target_tile)
        self.app.processEvents()
        rect = grid.visualItemRect(target_tile)
        point = QPoint(rect.left() + 2, rect.center().y())
        move_event = FakeDragEvent(
            _mime(_PATH_ITEMS_MIME, {"paths": [r_c.id]}), point, source=grid
        )
        grid.dragMoveEvent(move_event)
        self.assertTrue(move_event.accepted)
        self.assertIs(grid.drop_between_item, target_tile)
        self.app.processEvents()
        grid.viewport().repaint()
        self.app.processEvents()
        self.assertAccentPainted(grid.viewport().grab().toImage(), "paths grid between")
        drop_event = FakeDragEvent(
            _mime(_PATH_ITEMS_MIME, {"paths": [r_c.id]}), point, source=grid
        )
        grid.dropEvent(drop_event)
        self.assertTrue(drop_event.accepted)
        self.assertEqual(
            [a.id for a in panel._filtered_sorted_autotiles() if a.folder == ""][:3],
            [r_c.id, r_a.id, r_b.id],
        )
        # Grid folder order uses custom folder order; folder center drop still moves paths.
        grid_folder_paths = [
            grid_item_value(grid.item(i))
            for i in range(grid.count())
            if grid_item_kind(grid.item(i)) == GRID_KIND_FOLDER
        ]
        self.assertEqual(grid_folder_paths[0], "Zeta")

        # Folder center drop still moves a path into the folder instead of reordering.
        panel._navigate_grid_folder("")
        panel.set_view_mode("list")
        self.app.processEvents()
        forest_item = panel._find_folder_item("World/Forest")
        r_b_item = self._tree_item("path", r_b.id)
        self.assertIsNotNone(r_b_item)
        tree.scrollToItem(forest_item)
        self.app.processEvents()
        center_event = FakeDragEvent(
            _mime(_PATH_ITEMS_MIME, {"paths": [r_b.id]}),
            tree.visualItemRect(forest_item).center(),
            source=tree,
        )
        tree.dropEvent(center_event)
        self.assertTrue(center_event.accepted)
        self.assertEqual(r_b.folder, "World/Forest")


if __name__ == "__main__":
    unittest.main()
