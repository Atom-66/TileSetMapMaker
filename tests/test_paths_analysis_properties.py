import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.autotile_engine import AutoTileEngine
from tileset_map_maker.core.paths.material_classifier import analyze_material_properties
from tileset_map_maker.core.paths.models import CustomPathVariant
from tileset_map_maker.core.rpg_autotile import (
    AutotileFormat,
    synthesize_from_tileset_context,
)
from tileset_map_maker.models.asset import TilesetConfig
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui.dialogs.path_generator_dialog import PathGeneratorDialog


class TestPathsAnalysisProperties(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_automatic_generation_does_not_consult_legacy_category_classifier(self):
        sheet = QImage(4 * 32, 4 * 32, QImage.Format.Format_ARGB32)
        sheet.fill(Qt.GlobalColor.transparent)
        for y in range(sheet.height()):
            for x in range(sheet.width()):
                if 4 <= x % 32 < 28 and 4 <= y % 32 < 28:
                    sheet.setPixelColor(x, y, QColor(38, 148, 88))

        with patch(
            "tileset_map_maker.core.paths.material_classifier.classify_material_region",
            side_effect=AssertionError("legacy category classification was used"),
        ):
            result, fmt, _ = synthesize_from_tileset_context(
                sheet,
                0,
                0,
                tile_size=32,
                mode="auto",
                w_tiles=4,
                h_tiles=4,
            )

        self.assertEqual(fmt, AutotileFormat.VX_ACE_2X3)
        self.assertEqual((result.width(), result.height()), (64, 96))

    def test_properties_report_dimensions_continuity_and_transparency_separately(self):
        sheet = QImage(64, 64, QImage.Format.Format_ARGB32)
        sheet.fill(QColor(80, 120, 160))
        properties = analyze_material_properties(sheet, 0, 0, 2, 2, 32, 32)

        self.assertEqual(properties.tile_dimensions, (32, 32))
        self.assertEqual(properties.grid_dimensions, (2, 2))
        self.assertEqual(properties.edge_continuity, 1.0)
        self.assertEqual(properties.edge_irregularity, 0.0)
        self.assertFalse(properties.has_internal_hole)

    def test_legacy_classification_argument_is_not_needed_for_texture_synthesis(self):
        sheet = QImage(32, 48, QImage.Format.Format_ARGB32)
        sheet.fill(QColor(140, 96, 64))
        result, fmt, _ = synthesize_from_tileset_context(
            sheet,
            0,
            0,
            tile_size=32,
            tile_height=48,
            mode="texture_synthesis",
            w_tiles=1,
            h_tiles=1,
        )

        self.assertEqual(fmt, AutotileFormat.VX_ACE_2X3)
        self.assertEqual((result.width(), result.height()), (64, 144))

    def test_prebuilt_analysis_preserves_selected_original_pixels(self):
        sheet = QImage(64, 64, QImage.Format.Format_ARGB32)
        sheet.fill(QColor(0, 0, 0, 0))
        sheet.setPixelColor(2, 3, QColor(210, 80, 40, 128))
        sheet.setPixelColor(34, 35, QColor(30, 180, 90))

        result, _, _ = synthesize_from_tileset_context(
            sheet,
            0,
            0,
            tile_size=32,
            mode="prebuilt_analysis",
            w_tiles=2,
            h_tiles=2,
        )

        self.assertEqual((result.width(), result.height()), (64, 64))
        self.assertEqual(result.pixelColor(2, 3), QColor(210, 80, 40, 128))
        self.assertEqual(result.pixelColor(34, 35), QColor(30, 180, 90))

    def test_switching_detected_material_does_not_reuse_previous_material_variant(self):
        for tile_size in (24, 32, 48, 64):
            with self.subTest(tile_size=tile_size):
                with tempfile.TemporaryDirectory() as tmpdir:
                    path = os.path.join(tmpdir, "adjacent_materials.png")
                    sheet = QImage(
                        8 * tile_size,
                        2 * tile_size,
                        QImage.Format.Format_ARGB32,
                    )
                    sheet.fill(Qt.GlobalColor.transparent)
                    colors = (
                        QColor(230, 30, 30),
                        QColor(20, 210, 50),
                        QColor(30, 60, 230),
                    )
                    for color, start_col in zip(colors, (0, 3, 6)):
                        for y in range(2 * tile_size):
                            for x in range(start_col * tile_size, (start_col + 2) * tile_size):
                                sheet.setPixelColor(x, y, color)
                    self.assertTrue(sheet.save(path))

                    asset_manager = AssetManager()
                    asset, _, error = asset_manager.import_single_file(
                        path,
                        default_tileset_config=TilesetConfig(
                            tile_width=tile_size,
                            tile_height=tile_size,
                        ),
                    )
                    self.assertFalse(error)
                    engine = AutoTileEngine(asset_manager)
                    dialog = PathGeneratorDialog(
                        engine,
                        asset_manager,
                        initial_asset_id=asset.id,
                    )
                    try:
                        dialog._auto_analyze_sheet(synchronous=True)
                        self.assertEqual(len(dialog._detected_groups), 3)
                        dialog.cmb_material_groups.setCurrentIndex(1)
                        dialog._on_region_selected(0, 0, 1, 1)
                        mask_index = dialog.cmb_variant_mask.findData(255)
                        self.assertGreaterEqual(mask_index, 0)
                        dialog.cmb_variant_mask.setCurrentIndex(mask_index)
                        dialog._add_custom_variant()
                        self.assertEqual(dialog._custom_variants[0].source_col, 0)
                        dialog._custom_variants[0].locked = True

                        groups = dialog._detected_groups
                        dialog._detected_groups = [groups[2], groups[0], groups[1]]
                        dialog.cmb_material_groups.setCurrentIndex(2)
                        autotile = dialog.current_autotile
                        self.assertEqual((autotile.source_col, autotile.source_row), (3, 0))
                        self.assertTrue(
                            all(variant.source_col >= 3 for variant in autotile.custom_variants)
                        )

                        project = Project(
                            name="MaterialSwitch",
                            map_width=3,
                            map_height=3,
                            tile_size=tile_size,
                        )
                        layer = project.get_active_layer()
                        engine.apply_rpg_autotile_stroke(
                            layer,
                            [(col, row) for row in range(3) for col in range(3)],
                            autotile,
                            project,
                            asset_manager=asset_manager,
                        )
                        center = layer.get_tile(1, 1)
                        self.assertIsNotNone(center)
                        source_image = (
                            autotile.atlas_pixmap.toImage()
                            if center.asset_id == autotile.id
                            else asset_manager.get_pixmap(center.asset_id).toImage()
                        )
                        actual_color = source_image.pixelColor(
                            center.source_x + center.source_w // 2,
                            center.source_y + center.source_h // 2,
                        )
                        self.assertEqual(actual_color, colors[1])
                    finally:
                        dialog.close()

    def test_generator_reports_structure_instead_of_material_category(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "sheet.png")
            sheet = QImage(128, 128, QImage.Format.Format_ARGB32)
            sheet.fill(QColor(48, 132, 76))
            self.assertTrue(sheet.save(path))
            asset_manager = AssetManager()
            asset, _, error = asset_manager.import_single_file(
                path,
                default_tileset_config=TilesetConfig(tile_width=32, tile_height=32),
            )
            self.assertFalse(error)
            dialog = PathGeneratorDialog(
                AutoTileEngine(asset_manager),
                asset_manager,
                initial_asset_id=asset.id,
            )
            try:
                self.assertEqual(
                    [dialog.cmb_mode.itemData(i) for i in range(dialog.cmb_mode.count())][:3],
                    ["auto", "prebuilt_analysis", "single_tile"],
                )
                self.assertTrue(all(widget.isHidden() for widget in dialog._row_terrain))
                dialog.selected_w_tiles = 2
                dialog.selected_h_tiles = 2
                dialog._regenerate_autotile()
                summary = dialog.lbl_analysis_summary.text()
                self.assertIn("Layout:", summary)
                self.assertIn("Texture direction:", summary)
                self.assertNotIn("Detected:", summary)
            finally:
                dialog.close()


if __name__ == "__main__":
    unittest.main()
