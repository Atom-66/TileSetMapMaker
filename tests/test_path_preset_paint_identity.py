import os
import tempfile
import unittest

from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.autotile_engine import AutoTileEngine
from tileset_map_maker.core.history import HistoryManager
from tileset_map_maker.core.paths.models import CustomPathVariant
from tileset_map_maker.core.project_io import ProjectIO
from tileset_map_maker.core.render_engine import RenderEngine, RenderOptions
from tileset_map_maker.core.rpg_autotile import RPGAutotile
from tileset_map_maker.models.asset import AssetType, TilesetConfig
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui.main_window import MainWindow
from tileset_map_maker.ui.paths_panel import _ROLE_ITEM_ID


APP = QApplication.instance() or QApplication([])


class TestPathPresetPaintIdentity(unittest.TestCase):
    def _render(self, project, asset_manager, engine):
        tile_size = project.tile_size
        image = QImage(
            project.map_width * tile_size,
            project.map_height * tile_size,
            QImage.Format.Format_ARGB32,
        )
        image.fill(QColor(0, 0, 0, 0))
        painter = QPainter(image)
        RenderEngine(asset_manager, engine).render(
            painter,
            project,
            RenderOptions(
                show_grid=False,
                show_selection=False,
                transparent_bg=True,
                render_checkerboard=False,
            ),
        )
        painter.end()
        return image

    def _visible_path_item(self, panel, path_id):
        for index in range(panel.tree.topLevelItemCount()):
            item = panel.tree.topLevelItem(index)
            if item.data(0, _ROLE_ITEM_ID) == path_id:
                return item
        return None

    def test_selected_preset_identity_survives_brush_ripple_and_project_reload(self):
        with tempfile.TemporaryDirectory() as directory:
            window = MainWindow()
            try:
                window.autotile_engine.rpg_autotiles.clear()
                window.autotile_engine.active_rpg_autotile_id = None
                window.asset_manager.rpg_autotiles.clear()

                project = Project(
                    name="Path preset identity",
                    map_width=8,
                    map_height=6,
                    tile_size=48,
                )
                window.project = project
                window.history_manager = HistoryManager()
                window.canvas.set_project(project)
                overview = window.minimap_widget
                overview.set_project(project)
                window.show()
                window.minimap_dock.show()
                window.minimap_dock.raise_()
                APP.processEvents()
                window.canvas.tool_context.history_manager = window.history_manager

                sheet = QImage(36 * 48, 4 * 48, QImage.Format.Format_ARGB32)
                colors = {
                    "A": QColor(38, 190, 72),
                    "B": QColor(174, 112, 62),
                    "C": QColor(80, 112, 204),
                }
                for name, start_col in (("A", 0), ("B", 12), ("C", 24)):
                    painter = QPainter(sheet)
                    painter.fillRect(
                        start_col * 48,
                        0,
                        12 * 48,
                        4 * 48,
                        colors[name],
                    )
                    painter.end()

                sheet_path = os.path.join(directory, "three_paths.png")
                self.assertTrue(sheet.save(sheet_path))
                asset, _, error = window.asset_manager.import_single_file(
                    sheet_path,
                    force_asset_type=AssetType.TILESET,
                    default_tileset_config=TilesetConfig(
                        tile_width=48,
                        tile_height=48,
                    ),
                )
                self.assertFalse(error)
                window.tileset_palette.set_active_asset(asset)

                presets = {}
                for name, source_col in (("A", 0), ("B", 12), ("C", 24)):
                    preset = RPGAutotile(
                        name=f"{name} path",
                        terrain_type="same-ground",
                        tile_size=48,
                        source_asset_id=asset.id,
                        source_col=source_col,
                        source_row=0,
                        source_w_tiles=12,
                        source_h_tiles=4,
                        generation_mode="automatic",
                    )
                    preset.custom_variants = [
                        CustomPathVariant(
                            mask=-1,
                            source_asset_id=asset.id,
                            source_col=source_col,
                            source_row=0,
                        )
                    ]
                    presets[name] = preset

                # The UI sorts by name; registry order is deliberately different.
                for name in ("B", "C", "A"):
                    window.autotile_engine.register_rpg_autotile(
                        presets[name],
                        window.asset_manager,
                    )

                panel = window.paths_panel
                panel.cmb_sort.setCurrentIndex(panel.cmb_sort.findData("name"))
                panel.edit_search.setText("A path")
                self.assertEqual(
                    [item.id for item in panel._filtered_sorted_autotiles()],
                    [presets["A"].id],
                )

                def paint(name, col, row):
                    preset = presets[name]
                    item = self._visible_path_item(panel, preset.id)
                    self.assertIsNotNone(item, f"{name} preset was not visible in Paths")
                    panel.tree.setCurrentItem(item)
                    panel._on_tree_item_clicked(item, 0)
                    context = window.canvas.tool_context
                    selected = context.brush_settings.selected_autotile.autotile
                    self.assertEqual(selected.id, preset.id)
                    self.assertEqual(window.autotile_engine.active_rpg_autotile_id, preset.id)
                    brush = window.tool_panel.get_tool("brush")
                    self.assertIs(window.canvas.active_tool, brush)
                    generation = window.asset_manager.cache_generation
                    brush.on_press(col, row, context)
                    brush.on_release(col, row, context)
                    self.assertEqual(window.asset_manager.cache_generation, generation)
                    tile = project.get_active_layer().get_tile(col, row)
                    diagnostic = (
                        f"selected={preset.name} ({preset.id}), "
                        f"source_tileset={asset.id}, "
                        f"source_region=({preset.source_col},{preset.source_row},"
                        f"{preset.source_w_tiles}x{preset.source_h_tiles}), "
                        f"variants={[(v.id, v.source_asset_id, v.source_col, v.source_row) for v in preset.custom_variants]}, "
                        f"painted_asset={tile.asset_id if tile else None}, "
                        f"painted_autotile={(tile.properties or {}).get('autotile_id') if tile else None}"
                    )
                    self.assertIsNotNone(tile, diagnostic)
                    self.assertEqual(
                        tile.properties.get("autotile_id"),
                        preset.id,
                        diagnostic,
                    )
                    overview._refresh()
                    while overview._pending:
                        overview._refresh()
                    image = overview._image
                    self.assertEqual(image.pixelColor(
                        int((col + 0.5) * image.width() / project.map_width),
                        int((row + 0.5) * image.height() / project.map_height)), colors[name])
                    rendered = self._render(project, window.asset_manager, window.autotile_engine)
                    self.assertEqual(
                        rendered.pixelColor(col * 48 + 24, row * 48 + 24),
                        colors[name],
                        diagnostic,
                    )

                # Selection is by stable ID, regardless of sorting or filtering.
                paint("A", 1, 1)
                panel.edit_search.clear()
                panel.cmb_sort.setCurrentIndex(panel.cmb_sort.findData("source"))
                paint("B", 2, 1)
                paint("C", 3, 1)
                paint("A", 1, 2)

                # A later stroke must not reinterpret already-painted presets.
                paint("A", 2, 2)
                layer = project.get_active_layer()
                for name, col, row in (
                    ("A", 1, 1),
                    ("B", 2, 1),
                    ("C", 3, 1),
                    ("A", 1, 2),
                    ("A", 2, 2),
                ):
                    tile = layer.get_tile(col, row)
                    self.assertEqual(tile.properties.get("autotile_id"), presets[name].id)
                    rendered = self._render(project, window.asset_manager, window.autotile_engine)
                    self.assertEqual(
                        rendered.pixelColor(col * 48 + 24, row * 48 + 24),
                        colors[name],
                    )

                self.assertTrue(window.history_manager.undo())
                self.assertIsNone(layer.get_tile(2, 2))
                self.assertTrue(window.history_manager.redo())
                self.assertEqual(
                    layer.get_tile(2, 2).properties.get("autotile_id"),
                    presets["A"].id,
                )

                eraser = window.tool_panel.get_tool("eraser")
                window.canvas.set_tool(eraser)
                eraser.on_press(2, 1, window.canvas.tool_context)
                eraser.on_release(2, 1, window.canvas.tool_context)
                self.assertIsNone(layer.get_tile(2, 1))
                self.assertEqual(
                    layer.get_tile(1, 1).properties.get("autotile_id"),
                    presets["A"].id,
                )
                self.assertEqual(
                    layer.get_tile(3, 1).properties.get("autotile_id"),
                    presets["C"].id,
                )
                self.assertTrue(window.history_manager.undo())
                self.assertEqual(
                    layer.get_tile(2, 1).properties.get("autotile_id"),
                    presets["B"].id,
                )
                self.assertTrue(window.history_manager.redo())
                self.assertIsNone(layer.get_tile(2, 1))
                self.assertTrue(window.history_manager.undo())

                project_path = os.path.join(directory, "identity.tmmap")
                self.assertTrue(
                    ProjectIO.save_project(
                        project,
                        window.asset_manager,
                        project_path,
                        window.autotile_engine,
                    ),
                    ProjectIO.get_last_error(),
                )
                restored_assets = AssetManager()
                restored_engine = AutoTileEngine(restored_assets)
                restored_project = ProjectIO.load_project(
                    project_path,
                    restored_assets,
                    restored_engine,
                )
                self.assertIsNotNone(restored_project, ProjectIO.get_last_error())
                restored_image = self._render(
                    restored_project,
                    restored_assets,
                    restored_engine,
                )
                for name, col, row in (
                    ("A", 1, 1),
                    ("B", 2, 1),
                    ("C", 3, 1),
                    ("A", 1, 2),
                    ("A", 2, 2),
                ):
                    tile = restored_project.get_active_layer().get_tile(col, row)
                    self.assertEqual(tile.properties.get("autotile_id"), presets[name].id)
                    self.assertEqual(
                        restored_image.pixelColor(col * 48 + 24, row * 48 + 24),
                        colors[name],
                    )
            finally:
                window.project.is_modified = False
                window.close()
                APP.processEvents()


if __name__ == "__main__":
    unittest.main()
