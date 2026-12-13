import os
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.config_manager import ConfigManager
from tileset_map_maker.models.asset import Asset, AssetType, TilesetConfig
from tileset_map_maker.ui.tileset_palette_widget import TilesetPaletteWidget


def _make_png(path: str, color: QColor = QColor(80, 160, 90)) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img = QImage(64, 64, QImage.Format.Format_ARGB32)
    img.fill(color)
    assert img.save(path, "PNG")
    return path


class TestTilesetLibrarySearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _collect_visible_tileset_ids(self, palette: TilesetPaletteWidget) -> set:
        found = set()

        def walk(item):
            if item.isHidden():
                return
            itype = item.data(0, Qt.ItemDataRole.UserRole)
            if itype == "tileset":
                found.add(item.data(0, Qt.ItemDataRole.UserRole + 1))
            for i in range(item.childCount()):
                walk(item.child(i))

        for i in range(palette.tree.topLevelItemCount()):
            walk(palette.tree.topLevelItem(i))
        return found

    def test_filename_fragments_extensions_polish_and_renames(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            am = AssetManager()
            p1 = _make_png(os.path.join(tmp, "XP_to_Ace_006-Desert01.png"), QColor(200, 180, 90))
            p2 = _make_png(os.path.join(tmp, "Łąka_Górska-02.png"), QColor(60, 180, 80))

            a1, _, _ = am.import_single_file(p1, target_category_path="RPG/Pustynia", force_asset_type=AssetType.TILESET)
            a2, _, _ = am.import_single_file(p2, target_category_path="Polskie/Góry", force_asset_type=AssetType.TILESET)
            assert a1 is not None and a2 is not None

            for q in ("Desert", "desert01", "006", "XP_to_Ace", "Desert01.png", "xp_to_ace desert", "Pustynia"):
                ids = {a.id for a in am.search_assets(query=q, asset_type=AssetType.TILESET)}
                self.assertIn(a1.id, ids, f"Query {q!r} should find XP_to_Ace_006-Desert01.png")

            for q in ("łąka", "ŁĄKA", "górska", "Górska-02.png", "Polskie/Góry", "polskie góry"):
                ids = {a.id for a in am.search_assets(query=q, asset_type=AssetType.TILESET)}
                self.assertIn(a2.id, ids, f"Query {q!r} should find Łąka_Górska-02.png")

            # Rename display name: both new display name AND original filename must still match
            am.rename_asset(a1.id, "Custom Dunes")
            self.assertIn(a1.id, {a.id for a in am.search_assets("Custom Dunes")})
            self.assertIn(a1.id, {a.id for a in am.search_assets("Desert01.png")})
            self.assertIn(a1.id, {a.id for a in am.search_assets("XP_to_Ace")})

            # Move to another folder: new folder name matches immediately
            am.move_asset(a1.id, "Biomes/Arid")
            self.assertIn(a1.id, {a.id for a in am.search_assets("Arid")})

            # Delete: no longer returned
            am.remove_asset(a1.id)
            self.assertNotIn(a1.id, {a.id for a in am.search_assets("Desert")})

    def test_startup_restore_invalidates_search_index_and_preserves_folders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = os.path.join(tmp, "config.json")
            p_a = _make_png(os.path.join(tmp, "Forest_01.png"), QColor(30, 120, 40))
            p_b = _make_png(os.path.join(tmp, "XP_to_Ace_006-Desert01.png"), QColor(210, 180, 80))
            p_c = _make_png(os.path.join(tmp, "Snow_03.png"), QColor(220, 235, 250))

            # 1. Seed and save library
            am_save = AssetManager()
            a_a, _, _ = am_save.import_single_file(p_a, target_category_path="FolderA", force_asset_type=AssetType.TILESET)
            a_b, _, _ = am_save.import_single_file(p_b, target_category_path="FolderB/Nested", force_asset_type=AssetType.TILESET)
            a_c, _, _ = am_save.import_single_file(p_c, target_category_path="FolderC", force_asset_type=AssetType.TILESET)
            assert a_a and a_b and a_c

            cfg = ConfigManager(config_path=cfg_path)
            cfg.save_tileset_library(am_save, active_asset_id=a_a.id, expanded_folders=["FolderA"])

            # 2. Simulate exact app startup: create palette BEFORE restoring library
            am = AssetManager()
            cfg2 = ConfigManager(config_path=cfg_path)
            palette = TilesetPaletteWidget(am, config_manager=cfg2, standalone=True)
            palette.show()
            active_id, expanded = cfg2.restore_tileset_library(am)
            palette.active_asset_id = active_id
            palette.expanded_folders = list(expanded)
            palette.refresh_tilesets()

            # Verify pre-search folder state: FolderA expanded, FolderB & FolderC collapsed
            self.assertTrue(palette._find_folder_item("FolderA").isExpanded())
            self.assertFalse(palette._find_folder_item("FolderB").isExpanded())
            self.assertFalse(palette._find_folder_item("FolderB/Nested").isExpanded())
            self.assertFalse(palette._find_folder_item("FolderC").isExpanded())

            # 3. Search for restored tileset inside collapsed nested folder
            palette.txt_library_search.setText("Desert01.png")
            palette._apply_library_filter()

            visible_ids = self._collect_visible_tileset_ids(palette)
            self.assertEqual(visible_ids, {a_b.id})
            self.assertTrue(palette._find_folder_item("FolderB").isExpanded())
            self.assertTrue(palette._find_folder_item("FolderB/Nested").isExpanded())
            self.assertTrue(palette._find_folder_item("FolderA").isHidden())
            self.assertTrue(palette._find_folder_item("FolderC").isHidden())
            self.assertTrue(palette.lbl_search_results.isVisible())
            self.assertIn("1", palette.lbl_search_results.text())
            self.assertFalse(palette.library_empty_widget.isVisible())
            # Saved expansion state must NOT be mutated by temporary search expansion
            self.assertEqual(palette.expanded_folders, ["FolderA"])

            # 4. Identical results in Grid and Compact modes
            palette.set_library_view_mode("grid")
            self.assertEqual(palette.grid_list.count(), 1)
            self.assertEqual(palette.grid_list.item(0).data(Qt.ItemDataRole.UserRole), a_b.id)
            palette.set_library_view_mode("compact")
            self.assertEqual(self._collect_visible_tileset_ids(palette), {a_b.id})
            palette.set_library_view_mode("list")

            # 5. Empty results state
            palette.txt_library_search.setText("NoSuchTilesetXYZ")
            palette._apply_library_filter()
            self.assertTrue(palette.library_empty_widget.isVisible())
            self.assertTrue(palette.tree.isHidden())
            self.assertIn("NoSuchTilesetXYZ", palette.lbl_library_empty.text())

            # 6. Clear search restores exact pre-search folder expand/collapse state
            palette._clear_library_search_and_filter()
            self.assertFalse(palette.library_empty_widget.isVisible())
            self.assertFalse(palette.lbl_search_results.isVisible())
            self.assertTrue(palette._find_folder_item("FolderA").isExpanded())
            self.assertFalse(palette._find_folder_item("FolderB").isExpanded())
            self.assertFalse(palette._find_folder_item("FolderB/Nested").isExpanded())
            self.assertFalse(palette._find_folder_item("FolderC").isExpanded())
            self.assertEqual(palette.expanded_folders, ["FolderA"])

            palette.close()

    def test_search_performance_3000_assets(self) -> None:
        am = AssetManager()
        for i in range(3000):
            asset = Asset(
                file_path=f"/virtual/tilesets/pack_{i % 20}/XP_to_Ace_{i:04d}-Biome_{i % 50}.png",
                name=f"XP_to_Ace_{i:04d}-Biome_{i % 50}",
                category_path=f"Pack_{i % 20}/Sub_{i % 5}",
                asset_type=AssetType.TILESET,
                tileset_config=TilesetConfig(32, 32),
                width=256,
                height=256,
            )
            am.assets[asset.id] = asset
        am.invalidate_search_index()

        # Warm index + time repeated searches
        t0 = time.perf_counter()
        res = am.search_assets("XP_to_Ace_1234", asset_type=AssetType.TILESET)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertEqual(len(res), 1)
        self.assertLess(elapsed_ms, 200.0, f"Initial index+search took {elapsed_ms:.1f} ms")

        t1 = time.perf_counter()
        res2 = am.search_assets("Biome_17.png", asset_type=AssetType.TILESET)
        elapsed2_ms = (time.perf_counter() - t1) * 1000.0
        self.assertEqual(len(res2), 60)
        self.assertLess(elapsed2_ms, 50.0, f"Cached search took {elapsed2_ms:.1f} ms")


if __name__ == "__main__":
    unittest.main()
