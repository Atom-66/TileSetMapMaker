import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.project_io import ProjectIO
from tileset_map_maker.models.asset import AssetType, TilesetConfig
from tileset_map_maker.models.layer import MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui.dialogs.export_dialog import TmxExportScopeDialog


class TestTmxMultimapExport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        sheet_path = os.path.join(self.tmp.name, "sheet.png")
        image = QImage(64, 64, QImage.Format.Format_ARGB32)
        image.fill(QColor(40, 180, 60))
        image.setPixelColor(4, 36, QColor(60, 100, 220))
        self.assertTrue(image.save(sheet_path))
        self.manager = AssetManager()
        self.asset, _, error = self.manager.import_single_file(
            sheet_path, force_asset_type=AssetType.TILESET
        )
        self.assertIsNotNone(self.asset, error)
        self.asset.tileset_config = TilesetConfig(tile_width=32, tile_height=32)
        self.project = Project(name="Multi", map_width=2, map_height=2, tile_size=32)

    def tearDown(self):
        self.tmp.cleanup()

    def _tile(self, source_x=0, source_y=0):
        return MapItem(
            self.asset.id,
            0,
            0,
            source_x=source_x,
            source_y=source_y,
            source_w=32,
            source_h=32,
            dest_w=32,
            dest_h=32,
        )

    def _build_three_map_project(self):
        map_a = self.project.get_active_map()
        map_a.name = "Level 1: Start / Beta"
        map_a.layers[0].set_tile(0, 0, self._tile(0, 0))

        map_b = self.project.add_map("Ścieżka główna?", width=3, height=2)
        map_b.layers[0].set_tile(1, 0, self._tile(32, 0))

        map_c = self.project.add_map("Map@#2", width=2, height=3)
        map_c.layers[0].set_tile(0, 1, self._tile(0, 32))

        self.project.set_active_map(map_b.id)
        return map_a, map_b, map_c

    def _layer_values(self, root):
        values = []
        for layer in root.findall("layer"):
            data = layer.find("data")
            if data is None or not (data.text or "").strip():
                continue
            values.extend(
                int(part)
                for part in data.text.replace("\n", "").replace("\r", "").split(",")
                if part.strip()
            )
        return values

    def _map_property(self, root, name):
        node = root.find(f"./properties/property[@name='{name}']")
        self.assertIsNotNone(node, f"missing map property {name}")
        return node.get("value")

    def test_export_maps_tmx_exports_every_map_with_safe_names(self):
        map_a, map_b, map_c = self._build_three_map_project()
        original_active = self.project.active_map_id
        out_dir = os.path.join(self.tmp.name, "tmx_all")

        self.assertTrue(
            ProjectIO.export_maps_tmx(self.project, self.manager, out_dir),
            ProjectIO.get_last_error(),
        )
        self.assertEqual(self.project.active_map_id, original_active)

        files = sorted(
            name for name in os.listdir(out_dir) if name.endswith(".tmx")
        )
        self.assertEqual(
            files,
            sorted(
                [
                    "Level_1__Start___Beta.tmx",
                    "Ścieżka_główna.tmx",
                    "Map__2.tmx",
                ]
            ),
        )
        self.assertFalse(
            [name for name in os.listdir(out_dir) if name.endswith(".tmp")]
        )

        expected = {
            "Level_1__Start___Beta.tmx": (map_a, 2, 2, (0, 0)),
            "Ścieżka_główna.tmx": (map_b, 3, 2, (1, 0)),
            "Map__2.tmx": (map_c, 2, 3, (0, 1)),
        }
        for filename, (map_model, width, height, tile_cell) in expected.items():
            root = ET.parse(os.path.join(out_dir, filename)).getroot()
            self.assertEqual(int(root.get("width")), width)
            self.assertEqual(int(root.get("height")), height)
            self.assertEqual(
                self._map_property(root, "tileset_map_maker.map_id"),
                map_model.id,
            )
            values = self._layer_values(root)
            non_zero = [index for index, value in enumerate(values) if value]
            expected_index = tile_cell[1] * width + tile_cell[0]
            self.assertEqual(non_zero, [expected_index])

            imported = ProjectIO.import_tmx(
                os.path.join(out_dir, filename), AssetManager()
            )
            self.assertIsNotNone(imported, ProjectIO.get_last_error())
            self.assertEqual(
                (imported.map_width, imported.map_height), (width, height)
            )
            imported_tiles = [
                cell
                for layer in imported.layers
                for cell in layer.tiles.keys()
            ]
            self.assertEqual(imported_tiles, [tile_cell])

    def test_active_only_export_keeps_signature_and_exports_active_map(self):
        map_a, map_b, map_c = self._build_three_map_project()
        out_path = os.path.join(self.tmp.name, "active_only.tmx")
        self.assertTrue(
            ProjectIO.export_tmx(self.project, self.manager, out_path),
            ProjectIO.get_last_error(),
        )
        self.assertTrue(os.path.isfile(out_path))
        root = ET.parse(out_path).getroot()
        self.assertEqual(int(root.get("width")), 3)
        self.assertEqual(int(root.get("height")), 2)
        self.assertEqual(
            self._map_property(root, "tileset_map_maker.map_id"), map_b.id
        )
        self.assertEqual(self.project.active_map_id, map_b.id)
        self.assertEqual(
            [name for name in os.listdir(self.tmp.name) if name.endswith(".tmx")],
            ["active_only.tmx"],
        )

    def test_duplicate_map_names_get_unique_tmx_files(self):
        map_a = self.project.get_active_map()
        map_a.name = "Arena"
        map_b = self.project.add_map("Arena", width=3, height=2)
        map_c = self.project.add_map("Arena_2", width=2, height=3)
        out_dir = os.path.join(self.tmp.name, "tmx_dupes")
        self.assertTrue(
            ProjectIO.export_maps_tmx(self.project, self.manager, out_dir),
            ProjectIO.get_last_error(),
        )
        files = sorted(
            name for name in os.listdir(out_dir) if name.endswith(".tmx")
        )
        self.assertEqual(len(files), 3)
        self.assertIn("Arena.tmx", files)
        self.assertIn("Arena_2.tmx", files)
        self.assertIn("Arena_2_2.tmx", files)
        by_name = {filename: ET.parse(os.path.join(out_dir, filename)).getroot() for filename in files}
        self.assertEqual(
            self._map_property(by_name["Arena.tmx"], "tileset_map_maker.map_id"),
            map_a.id,
        )
        self.assertEqual(
            self._map_property(by_name["Arena_2.tmx"], "tileset_map_maker.map_id"),
            map_b.id,
        )
        self.assertEqual(
            self._map_property(by_name["Arena_2_2.tmx"], "tileset_map_maker.map_id"),
            map_c.id,
        )

    def test_failed_export_restores_active_map_and_leaves_no_partial_tmx(self):
        map_a, map_b, map_c = self._build_three_map_project()
        broken_layer = map_c.layers[0]
        broken_layer.name = "Broken Layer"
        broken_layer.set_tile(1, 1, self._tile(999, 999))
        original_active = self.project.active_map_id
        out_dir = os.path.join(self.tmp.name, "tmx_fail")

        self.assertFalse(
            ProjectIO.export_maps_tmx(self.project, self.manager, out_dir)
        )
        self.assertEqual(self.project.active_map_id, original_active)
        error = ProjectIO.get_last_error()
        self.assertIsNotNone(error)
        self.assertIn("Broken Layer", error)
        self.assertFalse(os.path.exists(os.path.join(out_dir, "Map__2.tmx")))
        self.assertFalse(
            [name for name in os.listdir(out_dir) if name.endswith(".tmp")]
        )

    def test_scope_dialog_offers_active_and_all_map_options(self):
        self._build_three_map_project()
        dialog = TmxExportScopeDialog(self.project)
        try:
            self.assertIn("Multi", dialog.lbl_info.text())
            self.assertIn("3", dialog.lbl_info.text())
            self.assertIn("Ścieżka główna", dialog.btn_active.text())
            self.assertIn(".tmx", dialog.btn_all.text())
            dialog.btn_all.click()
            self.assertEqual(dialog.selected_scope, TmxExportScopeDialog.SCOPE_ALL)
        finally:
            dialog.deleteLater()

        dialog_active = TmxExportScopeDialog(self.project)
        try:
            dialog_active.btn_active.click()
            self.assertEqual(
                dialog_active.selected_scope,
                TmxExportScopeDialog.SCOPE_ACTIVE,
            )
        finally:
            dialog_active.deleteLater()

    def test_main_window_dialog_exports_all_maps_after_scope_choice(self):
        from tileset_map_maker.ui.main_window import MainWindow

        prev_env = os.environ.get("TILESET_CONFIG_DIR")
        os.environ["TILESET_CONFIG_DIR"] = self.tmp.name
        out_dir = os.path.join(self.tmp.name, "ui_tmx_all")
        try:
            win = MainWindow()
            try:
                map_a, map_b, map_c = self._build_three_map_project()
                win.project = self.project
                win.asset_manager = self.manager
                original_active = self.project.active_map_id

                def choose_all(self_dialog):
                    self_dialog.selected_scope = TmxExportScopeDialog.SCOPE_ALL
                    return 1

                with (
                    patch.object(TmxExportScopeDialog, "exec", choose_all),
                    patch.object(
                        QFileDialog,
                        "getExistingDirectory",
                        return_value=out_dir,
                    ),
                    patch.object(QFileDialog, "getSaveFileName") as save_dialog,
                ):
                    win.export_tmx_dialog()

                save_dialog.assert_not_called()
                self.assertEqual(self.project.active_map_id, original_active)
                self.assertEqual(
                    sorted(
                        name
                        for name in os.listdir(out_dir)
                        if name.endswith(".tmx")
                    ),
                    sorted(
                        [
                            "Level_1__Start___Beta.tmx",
                            "Ścieżka_główna.tmx",
                            "Map__2.tmx",
                        ]
                    ),
                )
            finally:
                win.close()
        finally:
            if prev_env is None:
                os.environ.pop("TILESET_CONFIG_DIR", None)
            else:
                os.environ["TILESET_CONFIG_DIR"] = prev_env

    def test_main_window_warns_before_exporting_only_active_map(self):
        from tileset_map_maker.ui.main_window import MainWindow

        prev_env = os.environ.get("TILESET_CONFIG_DIR")
        os.environ["TILESET_CONFIG_DIR"] = self.tmp.name
        out_path = os.path.join(self.tmp.name, "ui_active_only.tmx")
        warning_texts = []
        try:
            win = MainWindow()
            try:
                map_a, map_b, map_c = self._build_three_map_project()
                win.project = self.project
                win.asset_manager = self.manager

                def choose_active(self_dialog):
                    self_dialog.selected_scope = TmxExportScopeDialog.SCOPE_ACTIVE
                    return 1

                captured = {}

                def capture_exec(msg_box):
                    warning_texts.append(msg_box.text())
                    captured["msg"] = msg_box
                    return 0

                with (
                    patch.object(TmxExportScopeDialog, "exec", choose_active),
                    patch.object(QMessageBox, "exec", capture_exec),
                    patch.object(
                        QMessageBox,
                        "clickedButton",
                        side_effect=lambda: captured["msg"].buttons()[0],
                    ),
                    patch.object(
                        QFileDialog,
                        "getSaveFileName",
                        return_value=(out_path, ""),
                    ) as save_dialog,
                ):
                    win.export_tmx_dialog()

                save_dialog.assert_called_once()
                self.assertEqual(len(warning_texts), 1)
                self.assertIn("Ścieżka główna", warning_texts[0])
                self.assertIn("2", warning_texts[0])
                self.assertTrue(os.path.isfile(out_path))
                root = ET.parse(out_path).getroot()
                self.assertEqual(
                    self._map_property(root, "tileset_map_maker.map_id"),
                    map_b.id,
                )
            finally:
                win.close()
        finally:
            if prev_env is None:
                os.environ.pop("TILESET_CONFIG_DIR", None)
            else:
                os.environ["TILESET_CONFIG_DIR"] = prev_env


if __name__ == "__main__":
    unittest.main()
