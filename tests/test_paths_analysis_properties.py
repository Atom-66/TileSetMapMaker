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
from tileset_map_maker.core.rpg_autotile import (
    AutotileFormat,
    synthesize_from_tileset_context,
)
from tileset_map_maker.models.asset import TilesetConfig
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
