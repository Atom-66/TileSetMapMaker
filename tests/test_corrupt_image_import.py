import os
import tempfile
import unittest

from PIL import Image
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.models.asset import Asset, AssetType
from tileset_map_maker.ui.tileset_palette_widget import format_import_error

APP = QApplication.instance() or QApplication([])


class TestCorruptImageImport(unittest.TestCase):
    def _write_text_as_png(self, directory: str, name: str = "bad.png") -> str:
        path = os.path.join(directory, name)
        with open(path, "wb") as handle:
            handle.write(b"this is definitely not an image")
        return path

    def _write_image(self, directory: str, name: str, fmt: str = "PNG") -> str:
        path = os.path.join(directory, name)
        image = Image.new("RGBA", (16, 12), (120, 200, 80, 255))
        if fmt == "JPEG":
            image = image.convert("RGB")
        image.save(path, format=fmt)
        return path

    def _write_truncated_png(self, directory: str) -> str:
        source = self._write_image(directory, "source.png")
        with open(source, "rb") as handle:
            data = handle.read()
        path = os.path.join(directory, "truncated.png")
        with open(path, "wb") as handle:
            handle.write(data[: len(data) // 2])
        return path

    def test_text_file_with_png_extension_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self._write_text_as_png(directory)
            manager = AssetManager()
            asset, is_dup, error = manager.import_single_file(path)
            self.assertIsNone(asset)
            self.assertFalse(is_dup)
            self.assertIn("Nieprawidłowy/uszkodzony obraz", error)
            self.assertEqual(manager.assets, {})
            self.assertEqual(manager.hash_to_id, {})
            self.assertEqual(manager.category_tree.get_node("Custom"), None)

    def test_truncated_png_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self._write_truncated_png(directory)
            manager = AssetManager()
            asset, is_dup, error = manager.import_single_file(path)
            self.assertIsNone(asset)
            self.assertFalse(is_dup)
            self.assertIn("Nieprawidłowy/uszkodzony obraz", error)
            self.assertEqual(manager.assets, {})
            self.assertEqual(manager.hash_to_id, {})

    def test_analyze_file_path_does_not_fabricate_dimensions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self._write_text_as_png(directory)
            info = Asset.analyze_file_path(path)
            self.assertTrue(info.get("error"))
            self.assertEqual(info["width"], 0)
            self.assertEqual(info["height"], 0)
            self.assertNotEqual(info["width"], 32)
            self.assertNotEqual(info["height"], 32)

    def test_asset_without_embedded_resource_attribute_returns_none(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self._write_text_as_png(directory, "broken.png")
            manager = AssetManager()
            asset = Asset.__new__(Asset)
            asset.id = "broken"
            asset.name = "Broken"
            asset.file_path = path
            asset.asset_type = AssetType.TILESET
            manager.assets[asset.id] = asset
            self.assertFalse(hasattr(asset, "embedded_resource"))

            self.assertIsNone(manager.get_pixmap(asset.id))
            self.assertIsNone(manager.get_image(asset.id))
            self.assertEqual(
                manager.read_asset_bytes(asset.id), b"this is definitely not an image"
            )
            self.assertTrue(manager.has_asset_source(asset.id))

    def test_real_asset_with_removed_embedded_resource_attribute(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self._write_image(directory, "ok.png")
            manager = AssetManager()
            asset, _, error = manager.import_single_file(path)
            self.assertIsNotNone(asset)
            self.assertEqual(error, "")
            del asset.embedded_resource
            pixmap = manager.get_pixmap(asset.id)
            image = manager.get_image(asset.id)
            self.assertIsNotNone(pixmap)
            self.assertIsNotNone(image)
            self.assertEqual((pixmap.width(), pixmap.height()), (16, 12))
            self.assertEqual((image.width(), image.height()), (16, 12))

    def test_valid_png_jpg_and_webp_still_import(self):
        with tempfile.TemporaryDirectory() as directory:
            cases = (
                ("ok.png", "PNG"),
                ("ok.jpg", "JPEG"),
                ("ok.webp", "WEBP"),
            )
            manager = AssetManager()
            for name, fmt in cases:
                path = self._write_image(directory, name, fmt)
                asset, is_dup, error = manager.import_single_file(path)
                self.assertIsNotNone(asset, f"{name}: {error}")
                self.assertFalse(is_dup)
                self.assertEqual(error, "")
                self.assertEqual((asset.width, asset.height), (16, 12))
                self.assertIn(asset.id, manager.assets)
                self.assertIn(asset.content_hash, manager.hash_to_id)
                self.assertIsNotNone(manager.get_pixmap(asset.id))
            self.assertEqual(len(manager.assets), 3)

    def test_import_multiple_and_folder_skip_corrupt_files(self):
        with tempfile.TemporaryDirectory() as directory:
            good = self._write_image(directory, "good.png")
            bad = self._write_text_as_png(directory, "bad.png")
            manager = AssetManager()
            result = manager.import_multiple_files([good, bad])
            self.assertEqual(result["imported_count"], 1)
            self.assertEqual(result["duplicates_count"], 0)
            self.assertEqual(len(result["errors"]), 1)
            self.assertIn("bad.png", result["errors"][0])
            self.assertIn("Nieprawidłowy/uszkodzony obraz", result["errors"][0])
            self.assertEqual(len(manager.assets), 1)

            folder_manager = AssetManager()
            folder_result = folder_manager.import_folder(directory)
            self.assertEqual(folder_result["imported_count"], 1)
            self.assertEqual(folder_result["error_count"], 1)
            self.assertEqual(len(folder_manager.assets), 1)
            self.assertIn("bad.png", folder_result["errors"][0])

    def test_missing_asset_file_remains_registered(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self._write_image(directory, "temporary.png")
            manager = AssetManager()
            asset, _, error = manager.import_single_file(path)
            self.assertIsNotNone(asset)
            self.assertEqual(error, "")
            asset_id = asset.id
            os.remove(path)

            self.assertIn(asset_id, manager.assets)
            self.assertFalse(manager.has_asset_source(asset_id))
            self.assertIn(asset, manager.get_missing_assets())
            self.assertIsNone(manager.get_pixmap(asset_id))
            self.assertIsNone(manager.get_image(asset_id))
            self.assertIn(asset_id, manager.assets)

            missing, _, missing_error = manager.import_single_file(path)
            self.assertIsNone(missing)
            self.assertIn("Plik nie istnieje", missing_error)

    def test_import_error_message_is_localized(self):
        message = format_import_error(
            "/tmp/bad.png", "Nieprawidłowy/uszkodzony obraz: cannot identify image file"
        )
        self.assertIn("bad.png", message)
        self.assertIn("cannot identify image file", message)
        self.assertNotIn("Nieprawidłowy/uszkodzony obraz", message)
        self.assertIn("Invalid or corrupted image file", message)


if __name__ == "__main__":
    unittest.main()
