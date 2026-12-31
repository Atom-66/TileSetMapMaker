# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Focused drag & drop folder tests for Tilesets, Stamps and Paths panels."""

import json
import os
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image as PILImage
from PyQt6.QtCore import QEvent, QMimeData, QPoint, QPointF, QSettings, Qt
from PyQt6.QtGui import QColor, QDragLeaveEvent, QImage, QKeyEvent, QPixmap
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.autotile_engine import AutoTileEngine
from tileset_map_maker.core.config_manager import ConfigManager
from tileset_map_maker.core.project_io import ProjectIO
from tileset_map_maker.core.rpg_autotile import create_rpg_autotile_from_tile
from tileset_map_maker.core.stamp_manager import StampManager
from tileset_map_maker.models.asset import AssetType, TilesetConfig
from tileset_map_maker.models.project import Project
from tileset_map_maker.models.stamp import StampPreset
from tileset_map_maker.ui.paths_panel import PathsPanel, _PATH_ITEMS_MIME, _ROLE_ITEM_ID, _ROLE_ITEM_TYPE
from tileset_map_maker.ui.stamps_panel import STAMP_FOLDER_MIME, STAMP_MIME, StampsLibraryPanel
from tileset_map_maker.ui.theme_manager import get_theme_manager
from tileset_map_maker.ui.tileset_palette_widget import TilesetPaletteWidget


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


class FakeDrag:
    last_mime = None
    last_pixmap = None

    def __init__(self, _source):
        pass

    def setMimeData(self, mime):
        FakeDrag.last_mime = mime

    def setPixmap(self, pixmap):
        FakeDrag.last_pixmap = pixmap

    def setHotSpot(self, _hotspot):
        pass

    def exec(self, _action):
        return Qt.DropAction.IgnoreAction


def _mime(kind: str, payload) -> QMimeData:
    mime = QMimeData()
    data = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
    mime.setData(kind, data)
    return mime


class DragDropFolderTestCase(unittest.TestCase):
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
        accent = self.accent
        hits = 0
        for y in range(image.height()):
            for x in range(image.width()):
                color = image.pixelColor(x, y)
                if (
                    abs(color.red() - accent.red()) < 35
                    and abs(color.green() - accent.green()) < 35
                    and abs(color.blue() - accent.blue()) < 35
                ):
                    hits += 1
        self.assertGreaterEqual(hits, min_pixels, f"Accent highlight not rendered in {label} ({hits} px)")


class TilesetDragDropTests(DragDropFolderTestCase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = ConfigManager(custom_config_path=os.path.join(self.tmp.name, "app_config.json"))
        self.manager = AssetManager()
        self.manager.category_tree.add_category_path("A/Sub/Deep")
        self.manager.category_tree.add_category_path("B")
        self.manager.category_tree.add_category_path("Empty")
        self.assets = []
        for index, folder in enumerate(("A", "A/Sub/Deep", "B")):
            path = os.path.join(self.tmp.name, f"{index}.png")
            PILImage.new("RGB", (32, 32), (index * 70, 0, 0)).save(path)
            asset, _, error = self.manager.import_single_file(
                path, target_category_path=folder, force_asset_type=AssetType.TILESET
            )
            self.assertFalse(error)
            self.assets.append(asset)
        self.palette = TilesetPaletteWidget(self.manager, self.config)
        self.palette.resize(500, 700)
        self.palette.splitter.setSizes([300, 400])
        self.palette.show()
        self.app.processEvents()
        self.addCleanup(self.palette.close)
        self.tree = self.palette.tree

    def _drag_mime(self, items):
        return _mime(self.tree.LIBRARY_MIME, [[k, v] for k, v in items])

    def test_drag_preview_uses_grabbed_item_and_multi_count(self):
        tree = self.tree
        item_a = tree._find_item_by_key(("tileset", self.assets[0].id))
        item_b = tree._find_item_by_key(("tileset", self.assets[2].id))
        self.assertIsNotNone(item_a)
        self.assertIsNotNone(item_b)
        item_a.setSelected(True)
        item_b.setSelected(True)
        tree._pressed_key = ("tileset", self.assets[2].id)
        captured = {}

        def fake_build(icon, title, count=1, **kwargs):
            captured["title"] = title
            captured["count"] = count
            captured["icon_null"] = icon is None or icon.isNull()
            pm = QPixmap(20, 20)
            pm.fill(self.accent)
            return pm

        FakeDrag.last_mime = None
        FakeDrag.last_pixmap = None
        with patch("tileset_map_maker.ui.tileset_palette_widget.build_drag_pixmap", side_effect=fake_build), \
                patch("tileset_map_maker.ui.tileset_palette_widget.QDrag", FakeDrag):
            tree.startDrag(Qt.DropAction.MoveAction)
        self.assertEqual(captured["title"], self.assets[2].name)
        self.assertEqual(captured["count"], 2)
        self.assertFalse(captured["icon_null"])
        payload = json.loads(bytes(FakeDrag.last_mime.data(tree.LIBRARY_MIME)).decode("utf-8"))
        self.assertEqual(
            {tuple(row) for row in payload},
            {("tileset", self.assets[0].id), ("tileset", self.assets[2].id)},
        )
        self.assertIsNotNone(FakeDrag.last_pixmap)

    def test_folder_highlight_uses_theme_accent_and_clears(self):
        folder_b = self.palette._find_folder_item("B")
        self.assertIsNotNone(folder_b)
        tree = self.tree
        event = FakeDragEvent(
            self._drag_mime([("tileset", self.assets[0].id)]),
            tree.visualItemRect(folder_b).center(),
            source=tree,
        )
        tree.dragMoveEvent(event)
        self.assertTrue(event.accepted)
        self.assertIs(tree.drop_target_item, folder_b)
        self.app.processEvents()
        tree.viewport().repaint()
        self.app.processEvents()
        self.assertAccentPainted(tree.viewport().grab().toImage(), "tileset folder row")

        tree.dragLeaveEvent(QDragLeaveEvent())
        self.assertFalse(tree.has_drop_target())

        tree.set_drop_target_item(folder_b)
        key_event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(self.app, key_event)
        self.assertFalse(tree.has_drop_target())

        tree.set_drop_target_item(folder_b)
        drop_event = FakeDragEvent(
            self._drag_mime([("tileset", self.assets[0].id)]),
            tree.visualItemRect(folder_b).center(),
            source=tree,
        )
        tree.dropEvent(drop_event)
        self.assertTrue(drop_event.accepted)
        self.assertFalse(tree.has_drop_target())
        self.assertEqual(self.assets[0].category_path, "B")

    def test_root_drop_and_nested_folder_guard_preserve_collapsed_state(self):
        tree = self.tree
        folder_a = self.palette._find_folder_item("A")
        self.palette.expanded_folders = ["A"]
        self.palette.refresh_tilesets()
        folder_a = self.palette._find_folder_item("A")
        folder_sub = self.palette._find_folder_item("A/Sub")
        self.assertIsNotNone(folder_sub)
        tree.scrollToItem(folder_sub)
        self.app.processEvents()

        invalid = FakeDragEvent(
            self._drag_mime([("folder", "A")]),
            tree.visualItemRect(folder_sub).center(),
            source=tree,
        )
        tree.dragMoveEvent(invalid)
        self.assertTrue(invalid.ignored)
        self.assertFalse(tree.has_drop_target())

        drop_root = FakeDragEvent(
            self._drag_mime([("tileset", self.assets[0].id)]),
            QPoint(10, tree.viewport().height() - 5),
            source=tree,
        )
        tree.dragMoveEvent(drop_root)
        self.assertTrue(drop_root.accepted)
        self.assertTrue(tree.drop_target_is_root)
        self.app.processEvents()
        tree.viewport().repaint()
        self.app.processEvents()
        self.assertAccentPainted(tree.viewport().grab().toImage(), "tileset root drop")
        tree.dropEvent(drop_root)
        self.assertTrue(drop_root.accepted)
        self.assertFalse(tree.has_drop_target())
        self.assertEqual(self.assets[0].category_path, "")

        folder_b = self.palette._find_folder_item("B")
        self.palette.expanded_folders = ["A"]
        self.palette.refresh_tilesets()
        folder_b = self.palette._find_folder_item("B")
        self.assertFalse(folder_b.isExpanded())
        folder_a = self.palette._find_folder_item("A")
        drop_folder = FakeDragEvent(
            self._drag_mime([("folder", "A")]),
            tree.visualItemRect(folder_b).center(),
            source=tree,
        )
        tree.dropEvent(drop_folder)
        self.assertTrue(drop_folder.accepted)
        self.assertEqual(self.palette.expanded_folders, ["B/A"])
        self.assertIsNotNone(self.manager.category_tree.get_node("B/A/Sub/Deep"))
        folder_b_after = self.palette._find_folder_item("B")
        self.assertFalse(folder_b_after.isExpanded())


class StampDragDropTests(DragDropFolderTestCase):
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
            ("Tower", "", "project"),
        ):
            preset = StampPreset(name=name, folder=folder, scope=scope)
            self.manager.add_stamp(preset)
            self.stamps.append(preset)
        self.manager.create_folder("Empty/Sub")
        self.panel = StampsLibraryPanel(self.manager, self.assets)
        self.panel.resize(460, 620)
        self.panel.show()
        self.app.processEvents()
        self.addCleanup(self.panel.close)

    def _folder_item(self, path: str):
        return self.panel._find_folder_tree_item(path, "folder")

    def _target_event(self, kind: str, payload, target_item):
        tree = self.panel.folder_tree
        point = tree.visualItemRect(target_item).center()
        return FakeDragEvent(_mime(kind, payload), point, source=tree)

    def test_stamps_preview_and_drop_move_with_persistence(self):
        panel = self.panel
        list_widget = panel.list_stamps
        item_oak = next(list_widget.item(i) for i in range(list_widget.count())
                        if list_widget.item(i).data(Qt.ItemDataRole.UserRole) == self.stamps[0].id)
        item_pine = next(list_widget.item(i) for i in range(list_widget.count())
                         if list_widget.item(i).data(Qt.ItemDataRole.UserRole) == self.stamps[1].id)
        list_widget.clearSelection()
        item_oak.setSelected(True)
        item_pine.setSelected(True)
        list_widget._pressed_item = item_pine
        captured = {}

        def fake_build(icon, title, count=1, **kwargs):
            captured["title"] = title
            captured["count"] = count
            pm = QPixmap(20, 20)
            pm.fill(self.accent)
            return pm

        FakeDrag.last_mime = None
        with patch("tileset_map_maker.ui.stamps_panel.build_drag_pixmap", side_effect=fake_build), \
                patch("tileset_map_maker.ui.stamps_panel.QDrag", FakeDrag):
            list_widget.startDrag(Qt.DropAction.MoveAction)
        self.assertEqual(captured["title"], self.stamps[1].name)
        self.assertEqual(captured["count"], 2)
        payload = json.loads(bytes(FakeDrag.last_mime.data(STAMP_MIME)).decode("utf-8"))
        self.assertEqual(set(payload["ids"]), {self.stamps[0].id, self.stamps[1].id})

        folder_buildings = self._folder_item("Buildings")
        self.assertIsNotNone(folder_buildings)
        tree = panel.folder_tree
        move_event = self._target_event(STAMP_MIME, {"ids": payload["ids"]}, folder_buildings)
        tree.dragMoveEvent(move_event)
        self.assertTrue(move_event.accepted)
        self.assertIs(tree.drop_target_item, folder_buildings)
        self.app.processEvents()
        tree.viewport().repaint()
        self.app.processEvents()
        self.assertAccentPainted(tree.viewport().grab().toImage(), "stamps folder row")
        tree.dropEvent(move_event)
        self.assertTrue(move_event.accepted)
        self.assertFalse(tree.has_drop_target())
        self.assertEqual(self.stamps[0].folder, "Buildings")
        self.assertEqual(self.stamps[1].folder, "Buildings")
        with open(self.storage, "r", encoding="utf-8") as handle:
            saved = json.load(handle)
        saved_folders = {row["name"]: row["folder"] for row in saved["stamps"]}
        self.assertEqual(saved_folders["Oak"], "Buildings")
        self.assertEqual(saved_folders["Pine"], "Buildings")

        # Project-scoped stamp moves persist in project state and .tmmap payload.
        self.assertTrue(panel._move_stamps_to_folder([self.stamps[3].id], "Nature/Trees"))
        self.assertEqual(self.stamps[3].folder, "Nature/Trees")
        self.assertTrue(self.project.is_modified)
        stamped_in_project = self.project.to_dict()["project_stamps"]
        self.assertEqual(stamped_in_project[0]["folder"], "Nature/Trees")
        tmmap = os.path.join(self.tmp.name, "stamps.tmmap")
        self.assertTrue(ProjectIO.save_project(
            self.project, self.assets, tmmap, stamp_manager=self.manager
        ))
        with zipfile.ZipFile(tmmap, "r") as zf:
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        self.assertEqual(
            manifest["project"]["project_stamps"][0]["folder"], "Nature/Trees"
        )

    def test_nested_folder_tree_guard_root_drop_and_collapsed_state(self):
        panel = self.panel
        self.manager.create_folder("Nature/Extra")
        panel._expanded_folders = {"Nature"}
        panel.refresh()
        panel.show()
        self.app.processEvents()
        nature_item = self._folder_item("Nature")
        child_item = self._folder_item("Nature/Trees")
        extra_item = self._folder_item("Nature/Extra")
        self.assertIsNotNone(nature_item)
        self.assertIsNotNone(child_item)
        self.assertIsNotNone(extra_item)
        self.assertTrue(nature_item.isExpanded())
        self.assertFalse(self._folder_item("Empty").isExpanded())

        tree = panel.folder_tree
        tree.scrollToItem(child_item)
        self.app.processEvents()
        invalid = self._target_event(
            STAMP_FOLDER_MIME, {"folder": "Nature"}, child_item
        )
        tree.dragMoveEvent(invalid)
        self.assertTrue(invalid.ignored)
        self.assertFalse(tree.has_drop_target())

        buildings = self._folder_item("Buildings")
        tree.scrollToItem(buildings)
        self.app.processEvents()
        move_folder = self._target_event(
            STAMP_FOLDER_MIME, {"folder": "Nature"}, buildings
        )
        tree.dragMoveEvent(move_folder)
        self.assertTrue(move_folder.accepted)
        self.assertIs(tree.drop_target_item, buildings)
        tree.dropEvent(move_folder)
        self.assertTrue(move_folder.accepted)
        self.assertEqual(self.stamps[0].folder, "Buildings/Nature")
        self.assertEqual(self.stamps[1].folder, "Buildings/Nature/Trees")
        self.assertIn("Buildings/Nature", self.manager.list_folders())
        self.assertEqual(panel._expanded_folders, {"Buildings/Nature"})
        refreshed_nature = self._folder_item("Buildings/Nature")
        self.assertTrue(refreshed_nature.isExpanded())
        self.assertFalse(self._folder_item("Buildings").isExpanded())

        root_item = panel._find_folder_tree_item("", "root")
        self.assertIsNotNone(root_item)
        tree.scrollToItem(root_item)
        self.app.processEvents()
        root_event = self._target_event(STAMP_MIME, {"ids": [self.stamps[2].id]}, root_item)
        tree.dragMoveEvent(root_event)
        self.assertTrue(root_event.accepted)
        self.assertIs(tree.drop_target_item, root_item)
        tree.dropEvent(root_event)
        self.assertTrue(root_event.accepted)
        self.assertEqual(self.stamps[2].folder, "")

        tree.set_drop_target_item(root_item)
        QApplication.sendEvent(
            self.app,
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier),
        )
        self.assertFalse(tree.has_drop_target())


class PathsDragDropTests(DragDropFolderTestCase):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.settings = QSettings(os.path.join(self.tmp.name, "settings.ini"), QSettings.Format.IniFormat)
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
            "Stone Road", self.asset.id, img, 1, 0, tile_size=32, material_type="organic"
        )
        self.engine.register_rpg_autotile(self.at_a, self.assets)
        self.engine.register_rpg_autotile(self.at_b, self.assets)
        self.panel = PathsPanel(self.engine, self.assets, settings=self.settings)
        self.panel._custom_folders = ["World", "World/Forest", "World/Forest/Deep", "Archive"]
        self.panel._save_custom_folders()
        self.panel._expanded_folders = {"World"}
        self.settings.setValue("paths_panel/expanded_folders", sorted(self.panel._expanded_folders))
        self.panel.resize(460, 640)
        self.panel.show()
        self.panel.refresh()
        self.app.processEvents()
        self.addCleanup(self.panel.close)
        self.tree = self.panel.tree

    def _tree_item_for_path(self, at_id: str):
        stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while stack:
            item = stack.pop()
            if item is None:
                continue
            if item.data(0, _ROLE_ITEM_TYPE) == "path" and item.data(0, _ROLE_ITEM_ID) == at_id:
                return item
            for idx in range(item.childCount()):
                stack.append(item.child(idx))
        return None

    def _folder_item(self, path: str):
        return self.panel._find_folder_item(path)

    def test_paths_nested_folders_preview_highlight_drop_root_and_persistence(self):
        panel = self.panel
        tree = self.tree
        world = self._folder_item("World")
        forest = self._folder_item("World/Forest")
        deep = self._folder_item("World/Forest/Deep")
        self.assertIsNotNone(world)
        self.assertIsNotNone(forest)
        self.assertIsNotNone(deep)
        self.assertTrue(world.isExpanded())
        self.assertFalse(forest.isExpanded())
        self.assertFalse(deep.isExpanded())

        item_a = self._tree_item_for_path(self.at_a.id)
        item_b = self._tree_item_for_path(self.at_b.id)
        self.assertIsNotNone(item_a)
        self.assertIsNotNone(item_b)
        item_a.setSelected(True)
        item_b.setSelected(True)
        tree._pressed_item = item_b
        captured = {}

        def fake_build(icon, title, count=1, **kwargs):
            captured["title"] = title
            captured["count"] = count
            pm = QPixmap(20, 20)
            pm.fill(self.accent)
            return pm

        FakeDrag.last_mime = None
        with patch("tileset_map_maker.ui.paths_panel.build_drag_pixmap", side_effect=fake_build), \
                patch("tileset_map_maker.ui.paths_panel.QDrag", FakeDrag):
            tree.startDrag(Qt.DropAction.MoveAction)
        self.assertEqual(captured["title"], self.at_b.name)
        self.assertEqual(captured["count"], 2)
        payload = json.loads(bytes(FakeDrag.last_mime.data(_PATH_ITEMS_MIME)).decode("utf-8"))
        self.assertEqual(set(payload["paths"]), {self.at_a.id, self.at_b.id})

        tree.scrollToItem(forest)
        self.app.processEvents()
        move_event = FakeDragEvent(
            _mime(_PATH_ITEMS_MIME, payload),
            tree.visualItemRect(forest).center(),
            source=tree,
        )
        tree.dragMoveEvent(move_event)
        self.assertTrue(move_event.accepted)
        self.assertIs(tree.drop_target_item, forest)
        self.app.processEvents()
        tree.viewport().repaint()
        self.app.processEvents()
        self.assertAccentPainted(tree.viewport().grab().toImage(), "paths folder row")
        tree.dropEvent(move_event)
        self.assertTrue(move_event.accepted)
        self.assertFalse(tree.has_drop_target())
        self.assertEqual(self.at_a.folder, "World/Forest")
        self.assertEqual(self.at_b.folder, "World/Forest")
        self.assertEqual(panel._expanded_folders, {"World"})
        self.assertFalse(self._folder_item("World/Forest").isExpanded())

        # Reject folder drag into itself / descendant.
        world = self._folder_item("World")
        forest = self._folder_item("World/Forest")
        tree.scrollToItem(forest)
        self.app.processEvents()
        invalid = FakeDragEvent(
            _mime(_PATH_ITEMS_MIME, {"folders": ["World"]}),
            tree.visualItemRect(forest).center(),
            source=tree,
        )
        tree.dragMoveEvent(invalid)
        self.assertTrue(invalid.ignored)
        self.assertFalse(tree.has_drop_target())

        # Move folder into another folder; expansion state remaps, nothing auto-expands.
        archive = self._folder_item("Archive")
        tree.scrollToItem(archive)
        self.app.processEvents()
        move_folder = FakeDragEvent(
            _mime(_PATH_ITEMS_MIME, {"folders": ["World"]}),
            tree.visualItemRect(archive).center(),
            source=tree,
        )
        tree.dragMoveEvent(move_folder)
        self.assertTrue(move_folder.accepted)
        tree.dropEvent(move_folder)
        self.assertTrue(move_folder.accepted)
        self.assertEqual(self.at_a.folder, "Archive/World/Forest")
        self.assertEqual(self.at_b.folder, "Archive/World/Forest")
        self.assertIn("Archive/World", panel._custom_folders)
        self.assertNotIn("World", panel._custom_folders)
        self.assertEqual(panel._expanded_folders, {"Archive/World"})
        new_world = self._folder_item("Archive/World")
        self.assertTrue(new_world.isExpanded())
        self.assertFalse(self._folder_item("Archive/World/Forest").isExpanded())

        # Move path back to root via drop on empty tree area.
        panel._move_path_items_to_folder({"paths": [self.at_a.id]}, "")
        self.assertEqual(self.at_a.folder, "")
        root_event = FakeDragEvent(
            _mime(_PATH_ITEMS_MIME, {"paths": [self.at_b.id]}),
            QPoint(10, tree.viewport().height() - 5),
            source=tree,
        )
        tree.dragMoveEvent(root_event)
        self.assertTrue(root_event.accepted)
        self.assertTrue(tree.drop_target_is_root)
        self.app.processEvents()
        tree.viewport().repaint()
        self.app.processEvents()
        self.assertAccentPainted(tree.viewport().grab().toImage(), "paths root drop")
        tree.dropEvent(root_event)
        self.assertTrue(root_event.accepted)
        self.assertFalse(tree.has_drop_target())
        self.assertEqual(self.at_b.folder, "")

        # Persistence: autotile folder serialized in .tmmap, custom folders in app state.
        panel._move_path_items_to_folder({"paths": [self.at_a.id]}, "Archive/World/Forest")
        self.assertEqual(self.at_a.folder, "Archive/World/Forest")
        tmmap = os.path.join(self.tmp.name, "paths.tmmap")
        project = Project()
        self.assertTrue(ProjectIO.save_project(
            project, self.assets, tmmap, autotile_engine=self.engine
        ))
        with zipfile.ZipFile(tmmap, "r") as zf:
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        self.assertEqual(
            manifest["autotile"]["rpg_autotiles"][self.at_a.id]["folder"],
            "Archive/World/Forest",
        )
        state_folders = self.settings.value("paths_panel/folders", []) or []
        self.assertIn("Archive/World", state_folders)
        self.assertIn("Archive/World/Forest", state_folders)

        # Escape/lost focus clears highlight.
        forest = self._folder_item("Archive/World/Forest")
        tree.set_drop_target_item(forest)
        QApplication.sendEvent(
            self.app,
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier),
        )
        self.assertFalse(tree.has_drop_target())


if __name__ == "__main__":
    unittest.main()
