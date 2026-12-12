import os
import shutil
import tempfile
import unittest
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QImage, QColor, QPixmap

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.config_manager import ConfigManager
from tileset_map_maker.core.rpg_autotile import (
    AutotileFormat,
    RPGAutotile,
    extract_packed_tileset_image,
    synthesize_from_tileset_context,
)
from tileset_map_maker.models.asset import AssetType, TilesetConfig
from tileset_map_maker.ui.dialogs.preferences_dialog import PreferencesDialog
from tileset_map_maker.ui.dialogs.tileset_import_dialog import TilesetImportDialog
from tileset_map_maker.ui.tileset_palette_widget import TilesetPaletteWidget


def _save_test_png(path: str, w: int, h: int, color: QColor, indexed: bool = False) -> None:
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(color)
    # Draw subtle semi-transparent top edge to exercise premultiplied / alpha paths
    for y in range(min(8, h)):
        for x in range(w):
            img.setPixelColor(x, y, QColor(color.red(), color.green(), color.blue(), 160))
    if indexed:
        img = img.convertToFormat(QImage.Format.Format_Indexed8)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path)


class Test48x48ImportAndLibraryState(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="tsmm_48_test_")
        self.cfg_path = os.path.join(self.tmp_dir, "app_config.json")

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    # ------------------------------------------------------------------
    # 1. 48x48 & 32x48 & Indexed8 format normalization (zero stripe corruption)
    # ------------------------------------------------------------------
    def test_48x48_and_32x48_and_indexed8_vx_2x3_no_color_corruption(self):
        for tw, th, indexed in [(48, 48, False), (48, 48, True), (32, 48, False), (64, 64, False)]:
            png_path = os.path.join(self.tmp_dir, f"sheet_{tw}x{th}_{int(indexed)}.png")
            _save_test_png(png_path, 2 * tw, 3 * th, QColor(72, 148, 92, 255), indexed=indexed)

            pm = QPixmap(png_path)
            self.assertFalse(pm.isNull())
            cfg = TilesetConfig(tile_width=tw, tile_height=th)
            packed, r_tw, r_th = extract_packed_tileset_image(pm.toImage(), cfg)
            self.assertEqual((r_tw, r_th), (tw, th))
            self.assertEqual(packed.format(), QImage.Format.Format_ARGB32)

            src_img, fmt, _ = synthesize_from_tileset_context(
                packed, 0, 0, tw, mode="block_2x3_vx", w_tiles=2, h_tiles=3, tile_height=th
            )
            self.assertEqual(fmt, AutotileFormat.VX_ACE_2X3)
            self.assertEqual((src_img.width(), src_img.height()), (2 * tw, 3 * th))

            at = RPGAutotile(
                name=f"at_{tw}x{th}",
                autotile_format=fmt,
                tile_size=tw,
                tile_height=th,
                generation_mode="block_2x3_vx",
                source_w_tiles=2,
                source_h_tiles=3,
            )
            at.set_source_qimage(src_img)
            atlas = at.get_atlas_pixmap().toImage()
            self.assertEqual((atlas.width(), atlas.height()), (8 * tw, 6 * th))

            # Verify zero electric-blue/purple stripe corruption (B > 180 on green source)
            for y in range(0, th, 4):
                for x in range(0, tw, 4):
                    c = atlas.pixelColor(x, y)
                    self.assertLess(
                        c.blue(), 150,
                        f"Unexpected blue corruption on {tw}x{th} (indexed={indexed}) at ({x},{y}): {c.getRgb()}"
                    )

    # ------------------------------------------------------------------
    # 2. Folder import preserves existing folder expansion & keeps new folders collapsed
    # ------------------------------------------------------------------
    def test_folder_import_preserves_existing_expansion_and_collapses_new(self):
        cfg = ConfigManager(self.cfg_path)
        am = AssetManager()
        am.set_import_defaults_provider(cfg)
        palette = TilesetPaletteWidget(am, config_manager=cfg)

        for folder in ("FolderA", "FolderB", "FolderC", "FolderD"):
            am.category_tree.add_category_path(folder)
        palette.expanded_folders = ["FolderA", "FolderD"]
        palette.refresh_tilesets()

        # Prepare a new folder with nested subfolder to import
        new_root = os.path.join(self.tmp_dir, "FolderE")
        _save_test_png(os.path.join(new_root, "a.png"), 96, 96, QColor(80, 120, 80, 255))
        _save_test_png(os.path.join(new_root, "SubE", "b.png"), 96, 96, QColor(90, 110, 80, 255))

        palette.import_folder_from_path(new_root, show_message=False)

        self.assertTrue(palette._find_folder_item("FolderA").isExpanded())
        self.assertFalse(palette._find_folder_item("FolderB").isExpanded())
        self.assertFalse(palette._find_folder_item("FolderC").isExpanded())
        self.assertTrue(palette._find_folder_item("FolderD").isExpanded())
        self.assertFalse(palette._find_folder_item("FolderE").isExpanded())
        self.assertFalse(palette._find_folder_item("FolderE/SubE").isExpanded())
        self.assertEqual(set(palette.expanded_folders), {"FolderA", "FolderD"})

        # Search temporarily expands, clearing search restores original expansion
        palette.txt_library_search.setText("b")
        palette._apply_library_filter()
        self.assertEqual(set(palette.expanded_folders), {"FolderA", "FolderD"})
        palette.txt_library_search.setText("")
        palette._apply_library_filter()
        self.assertFalse(palette._find_folder_item("FolderE").isExpanded())
        self.assertTrue(palette._find_folder_item("FolderA").isExpanded())

        # Persistence across restart
        cfg2 = ConfigManager(self.cfg_path)
        am2 = AssetManager()
        _, restored_expanded = cfg2.restore_tileset_library(am2)
        self.assertEqual(set(restored_expanded), {"FolderA", "FolderD"})
        palette.close()

    # ------------------------------------------------------------------
    # 3. Default import tile size saved via PreferencesDialog & applied immediately
    # ------------------------------------------------------------------
    def test_default_import_size_saved_immediately_and_persists_across_restart(self):
        cfg = ConfigManager(self.cfg_path)
        am = AssetManager()
        am.set_import_defaults_provider(cfg)

        # Simulate saving 48x48 in PreferencesDialog sharing the same ConfigManager
        dlg = PreferencesDialog(parent=None, config_manager=cfg)
        dlg.spin_imp_width.setValue(48)
        dlg.spin_imp_height.setValue(48)
        dlg._save_and_accept()

        # Immediate effect without restart: single file, folder, subfolder
        f_single = os.path.join(self.tmp_dir, "single48.png")
        _save_test_png(f_single, 192, 192, QColor(60, 130, 70, 255))
        asset1, _, _ = am.import_single_file(f_single, force_asset_type=AssetType.TILESET)
        self.assertIsNotNone(asset1)
        self.assertEqual((asset1.tileset_config.tile_width, asset1.tileset_config.tile_height), (48, 48))

        folder48 = os.path.join(self.tmp_dir, "pack48")
        _save_test_png(os.path.join(folder48, "sub", "tile.png"), 192, 144, QColor(70, 120, 90, 255))
        res = am.import_folder(folder48, force_asset_type=AssetType.TILESET)
        self.assertEqual(len(res["imported"]), 1)
        self.assertEqual(
            (res["imported"][0].tileset_config.tile_width, res["imported"][0].tileset_config.tile_height),
            (48, 48),
        )

        # Change to non-square 32x48 and verify TilesetImportDialog + persistence across restart
        cfg.set_import_settings(tile_width=32, tile_height=48)
        imp_dlg = TilesetImportDialog(
            f_single,
            default_tile_width=cfg.get_import_settings()["default_tile_width"],
            default_tile_height=cfg.get_import_settings()["default_tile_height"],
        )
        self.assertEqual(imp_dlg.get_tile_dimensions(), (32, 48))
        imp_dlg.close()

        # Previously imported 48x48 asset must NOT be modified
        self.assertEqual((asset1.tileset_config.tile_width, asset1.tileset_config.tile_height), (48, 48))

        # Fresh ConfigManager reload from disk preserves 32x48
        cfg_reloaded = ConfigManager(self.cfg_path)
        reloaded = cfg_reloaded.get_import_settings()
        self.assertEqual((reloaded["default_tile_width"], reloaded["default_tile_height"]), (32, 48))


if __name__ == "__main__":
    unittest.main()
