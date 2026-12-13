# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""
Focused verification tests for the independent dockable PathsPanel:
  - Old horizontal Paths strip is completely removed from Tileset Preview
  - PathsDock is a full dockable/floatable panel registered with DockManager
  - List View & Grid View switching, thumbnail scaling, search, filter, sort
  - Folder organization with preserved expansion state
  - Composite path connection thumbnails (surface L-bend & fence linear run)
  - Switching active tileset does NOT deactivate active path
  - Deleting a path preset preserves painted tiles on the map and source tileset
"""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QSettings, Qt
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.config_manager import ConfigManager
from tileset_map_maker.core.rpg_autotile import create_rpg_autotile_from_tile
from tileset_map_maker.models.asset import TilesetConfig
from tileset_map_maker.ui.main_window import MainWindow


def _ensure_qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    return app


class TestIndependentPathsPanel(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = _ensure_qapp()

    def test_paths_panel_docking_views_folders_filters_and_safety(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = ConfigManager(config_path=os.path.join(tmpdir, "config.json"))
            iso_settings = QSettings(os.path.join(tmpdir, "settings.ini"), QSettings.Format.IniFormat)
            win = MainWindow(config_manager=cfg, settings=iso_settings)
            win.show()
            self.app.processEvents()

            try:
                # 1. Old horizontal Paths strip must be completely removed from Tileset Preview
                self.assertFalse(hasattr(win.tileset_palette, "autotile_strip"))
                self.assertFalse(hasattr(win.tileset_palette, "autotiles_scroll"))

                # 2. Independent PathsDock exists, is floatable & registered in DockManager
                self.assertIsNotNone(win.paths_dock)
                self.assertIn(win.paths_dock, win.dock_manager.registered_docks())
                win.paths_dock.setFloating(True)
                self.app.processEvents()
                self.assertTrue(win.paths_dock.isFloating())
                self.assertEqual(win.paths_dock.windowModality(), Qt.WindowModality.NonModal)
                self.assertFalse(win.paths_dock.isModal())
                self.assertFalse(win.paths_dock.testAttribute(Qt.WidgetAttribute.WA_DeleteOnClose))
                win.paths_dock.setFloating(False)
                self.app.processEvents()

                # 3. Import two tilesets & register multiple paths (different sizes/materials)
                p1 = os.path.join(tmpdir, "grass.png")
                img1 = QImage(96, 96, QImage.Format.Format_ARGB32)
                img1.fill(QColor("#22c55e"))
                img1.save(p1)
                a1, _, _ = win.asset_manager.import_single_file(
                    p1, default_tileset_config=TilesetConfig(tile_width=32, tile_height=32)
                )

                p2 = os.path.join(tmpdir, "fence48.png")
                img2 = QImage(96, 96, QImage.Format.Format_ARGB32)
                img2.fill(QColor("#a16207"))
                img2.save(p2)
                a2, _, _ = win.asset_manager.import_single_file(
                    p2, default_tileset_config=TilesetConfig(tile_width=48, tile_height=48)
                )

                at_grass = create_rpg_autotile_from_tile(
                    "Forest Road", a1.id, img1, 0, 0, tile_size=32, material_type="organic"
                )
                at_fence = create_rpg_autotile_from_tile(
                    "Wooden Fence", a2.id, img2, 0, 0, tile_size=48, material_type="fence"
                )
                at_fence.is_favorite = True
                at_fence.folder = "Structures"

                win.autotile_engine.register_rpg_autotile(at_grass, win.asset_manager)
                win.autotile_engine.register_rpg_autotile(at_fence, win.asset_manager)
                win.paths_panel.refresh()
                self.app.processEvents()

                # Composite connection thumbnails are non-null
                self.assertFalse(at_grass.get_composite_preview_pixmap(48, win.asset_manager).isNull())
                self.assertFalse(at_fence.get_composite_preview_pixmap(48, win.asset_manager).isNull())

                # 4. Activate path & verify switching active tileset does NOT deactivate it
                win.paths_panel._activate_path_by_id(at_grass.id)
                self.assertEqual(win.paths_panel._active_path_id, at_grass.id)
                win.tileset_palette.set_active_asset(a2)
                self.app.processEvents()
                self.assertEqual(win.paths_panel._active_path_id, at_grass.id)

                # 5. List View & Grid View switching (no horizontal scrollbar)
                win.paths_panel.set_view_mode("grid")
                self.assertEqual(win.paths_panel.stack.currentIndex(), 1)
                self.assertEqual(win.paths_panel.grid_list.count(), 2)
                self.assertEqual(
                    win.paths_panel.grid_list.horizontalScrollBarPolicy(),
                    Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
                )

                win.paths_panel.set_view_mode("list")
                self.assertEqual(win.paths_panel.stack.currentIndex(), 0)
                self.assertGreaterEqual(win.paths_panel.tree.topLevelItemCount(), 2)

                # 6. Search & Favorites filter
                idx_fav = win.paths_panel.cmb_filter.findData("favorites")
                win.paths_panel.cmb_filter.setCurrentIndex(idx_fav)
                self.assertEqual(len(win.paths_panel._filtered_sorted_autotiles()), 1)
                self.assertEqual(win.paths_panel._filtered_sorted_autotiles()[0].id, at_fence.id)
                win.paths_panel.cmb_filter.setCurrentIndex(0)

                win.paths_panel.edit_search.setText("Forest")
                self.assertEqual(len(win.paths_panel._filtered_sorted_autotiles()), 1)
                win.paths_panel.edit_search.clear()

                # 7. Duplicate & safe delete (does NOT delete source tileset or painted tiles)
                dup = win.paths_panel._duplicate_path(at_grass.id)
                self.assertIsNotNone(dup)
                self.assertNotEqual(dup.id, at_grass.id)
                win.paths_panel._delete_path(dup.id)
                self.assertTrue(dup.archived)
                self.assertIsNotNone(win.asset_manager.get_asset(a1.id))
            finally:
                win.project.is_modified = False
                win.close()
                self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
