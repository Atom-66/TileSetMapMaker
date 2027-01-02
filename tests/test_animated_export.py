# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
from PyQt6.QtGui import QImageReader
from PyQt6.QtWidgets import QApplication, QMessageBox

from tileset_map_maker.core.animation import AnimationDefinition, AnimationFrame
from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.localization import get_localization, tr
from tileset_map_maker.core.project_io import ProjectIO
from tileset_map_maker.core.render_engine import RenderEngine
from tileset_map_maker.models.asset import AssetType
from tileset_map_maker.models.layer import MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui.dialogs.animated_export_dialog import (
    FORMAT_APNG,
    FORMAT_GIF,
    AnimatedExportDialog,
)

FRAME_COLORS = ((255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255))
FRAME_DURATIONS = (100, 200, 300)
BACKGROUND_RGB = (16, 32, 48, 255)  # #102030


class TestAnimatedExport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmpdir = self._tmp.name
        sheet_path = os.path.join(self.tmpdir, "sheet.png")
        sheet = Image.new("RGBA", (96, 32), (0, 0, 0, 0))
        for index, color in enumerate(FRAME_COLORS):
            for x in range(index * 32, (index + 1) * 32):
                for y in range(32):
                    sheet.putpixel((x, y), color)
        sheet.save(sheet_path)

        self.manager = AssetManager()
        self.asset, _is_new, error = self.manager.import_single_file(
            sheet_path, force_asset_type=AssetType.TILESET
        )
        self.assertFalse(error)
        self.assertIsNotNone(self.asset)
        self.render_engine = RenderEngine(self.manager)
        self.project = self._make_project(animated=True)

    def tearDown(self):
        self._tmp.cleanup()

    def _animation_dict(self):
        definition = AnimationDefinition(
            enabled=True,
            frames=[
                AnimationFrame(
                    asset_id=self.asset.id,
                    source_x=index * 32,
                    source_y=0,
                    source_w=32,
                    source_h=32,
                    duration_ms=duration,
                )
                for index, duration in enumerate(FRAME_DURATIONS)
            ],
        )
        return definition.to_dict()

    def _make_project(self, animated=True):
        project = Project(
            name="Anim Test",
            map_width=2,
            map_height=2,
            tile_size=32,
            background_color="#102030",
        )
        item = MapItem(
            asset_id=self.asset.id,
            col=0,
            row=0,
            source_x=0,
            source_y=0,
            source_w=32,
            source_h=32,
            dest_w=32,
            dest_h=32,
            animation=self._animation_dict() if animated else None,
        )
        project.get_active_layer().set_tile(0, 0, item)
        return project

    def _frame_pixels(self, path):
        frames = []
        durations = []
        with Image.open(path) as image:
            total = getattr(image, "n_frames", 1)
            for index in range(total):
                image.seek(index)
                durations.append(int(image.info.get("duration", 0)))
                frames.append(image.convert("RGBA"))
            size = image.size
            image_format = image.format
            is_animated = getattr(image, "is_animated", False)
            frame_count = total
        return {
            "format": image_format,
            "size": size,
            "is_animated": is_animated,
            "n_frames": frame_count,
            "durations": durations,
            "frames": frames,
        }

    def test_export_gif_multiframe_alpha_pixels_and_qt(self):
        out_path = os.path.join(self.tmpdir, "map.gif")
        self.assertTrue(
            ProjectIO.export_gif(self.project, self.render_engine, out_path)
        )
        self.assertIsNone(ProjectIO.get_last_error())
        data = self._frame_pixels(out_path)
        self.assertEqual(data["format"], "GIF")
        self.assertTrue(data["is_animated"])
        self.assertGreaterEqual(data["n_frames"], 2)
        self.assertEqual(data["n_frames"], 3)
        self.assertEqual(data["size"], (64, 64))
        self.assertEqual(data["durations"], list(FRAME_DURATIONS))
        for index, frame in enumerate(data["frames"]):
            self.assertEqual(frame.getpixel((5, 5)), FRAME_COLORS[index])
            self.assertEqual(frame.getpixel((60, 60))[3], 0)
        self.assertNotEqual(data["frames"][0].tobytes(), data["frames"][1].tobytes())
        self.assertNotEqual(data["frames"][1].tobytes(), data["frames"][2].tobytes())

        reader = QImageReader(out_path)
        self.assertTrue(reader.canRead())
        qt_image = reader.read()
        self.assertFalse(qt_image.isNull())
        self.assertEqual((qt_image.width(), qt_image.height()), (64, 64))

    def test_export_apng_multiframe_alpha_pixels_and_qt(self):
        out_path = os.path.join(self.tmpdir, "map.apng")
        self.assertTrue(
            ProjectIO.export_apng(self.project, self.render_engine, out_path)
        )
        self.assertIsNone(ProjectIO.get_last_error())
        data = self._frame_pixels(out_path)
        self.assertEqual(data["format"], "PNG")
        self.assertTrue(data["is_animated"])
        self.assertGreaterEqual(data["n_frames"], 2)
        self.assertEqual(data["n_frames"], 3)
        self.assertEqual(data["size"], (64, 64))
        self.assertEqual(data["durations"], list(FRAME_DURATIONS))
        for index, frame in enumerate(data["frames"]):
            self.assertEqual(frame.getpixel((5, 5)), FRAME_COLORS[index])
            self.assertEqual(frame.getpixel((60, 60))[3], 0)
        self.assertNotEqual(data["frames"][0].tobytes(), data["frames"][1].tobytes())

        reader = QImageReader(out_path)
        self.assertTrue(reader.canRead())
        qt_image = reader.read()
        self.assertFalse(qt_image.isNull())
        self.assertEqual((qt_image.width(), qt_image.height()), (64, 64))

    def test_export_without_animation_fails_and_leaves_no_partial_file(self):
        project = self._make_project(animated=False)
        gif_path = os.path.join(self.tmpdir, "empty.gif")
        apng_path = os.path.join(self.tmpdir, "empty.apng")
        self.assertFalse(ProjectIO.export_gif(project, self.render_engine, gif_path))
        self.assertTrue(ProjectIO.get_last_error())
        self.assertFalse(os.path.exists(gif_path))
        self.assertFalse(ProjectIO.export_apng(project, self.render_engine, apng_path))
        self.assertTrue(ProjectIO.get_last_error())
        self.assertFalse(os.path.exists(apng_path))

        existing = os.path.join(self.tmpdir, "keep.gif")
        with open(existing, "wb") as handle:
            handle.write(b"original-content")
        self.assertFalse(ProjectIO.export_gif(project, self.render_engine, existing))
        with open(existing, "rb") as handle:
            self.assertEqual(handle.read(), b"original-content")
        self.assertFalse(
            [name for name in os.listdir(self.tmpdir) if name.startswith(".animated_export_")]
        )

    def test_no_animation_error_is_localized(self):
        project = self._make_project(animated=False)
        localization = get_localization()
        original = localization.get_language()
        try:
            localization.set_language("en", persist=False)
            self.assertFalse(
                ProjectIO.export_gif(
                    project,
                    self.render_engine,
                    os.path.join(self.tmpdir, "missing_en.gif"),
                )
            )
            self.assertIn("animated tiles", ProjectIO.get_last_error())
            localization.set_language("pl", persist=False)
            self.assertFalse(
                ProjectIO.export_gif(
                    project,
                    self.render_engine,
                    os.path.join(self.tmpdir, "missing_pl.gif"),
                )
            )
            self.assertIn("animowanych kafelków", ProjectIO.get_last_error())
        finally:
            localization.set_language(original, persist=False)

    def test_scale_uses_nearest_neighbor_and_opaque_background(self):
        out_path = os.path.join(self.tmpdir, "scaled.gif")
        self.assertTrue(
            ProjectIO.export_gif(
                self.project,
                self.render_engine,
                out_path,
                transparent_bg=False,
                scale=2.0,
            )
        )
        data = self._frame_pixels(out_path)
        self.assertEqual(data["size"], (128, 128))
        first = data["frames"][0]
        self.assertEqual(first.getpixel((5, 5)), FRAME_COLORS[0])
        self.assertEqual(first.getpixel((63, 63)), FRAME_COLORS[0])
        self.assertEqual(first.getpixel((64, 64)), BACKGROUND_RGB)
        self.assertEqual(first.getpixel((127, 127)), BACKGROUND_RGB)

    def test_frame_count_speed_and_crop_options(self):
        out_path = os.path.join(self.tmpdir, "options.apng")
        self.assertTrue(
            ProjectIO.export_apng(
                self.project,
                self.render_engine,
                out_path,
                frame_count=2,
                speed=2.0,
                crop_to_content=True,
            )
        )
        data = self._frame_pixels(out_path)
        self.assertEqual(data["n_frames"], 2)
        self.assertEqual(data["size"], (32, 32))
        self.assertEqual(data["durations"], [50, 100])
        self.assertEqual(data["frames"][0].getpixel((5, 5)), FRAME_COLORS[0])
        self.assertEqual(data["frames"][1].getpixel((5, 5)), FRAME_COLORS[1])

    def test_export_gif_appends_extension(self):
        base_path = os.path.join(self.tmpdir, "noext")
        self.assertTrue(
            ProjectIO.export_gif(self.project, self.render_engine, base_path)
        )
        self.assertTrue(os.path.exists(base_path + ".gif"))

    def test_animated_export_dialog_exports_gif_and_apng(self):
        for export_format in (FORMAT_GIF, FORMAT_APNG):
            dialog = AnimatedExportDialog(
                self.project, self.render_engine, export_format=export_format
            )
            try:
                self.assertEqual(dialog.chk_transparent.isChecked(), True)
                self.assertEqual(dialog.spin_frames.value(), 0)
                self.assertEqual(dialog.combo_speed.currentData(), 1.0)
                target = os.path.join(self.tmpdir, f"dialog_{export_format}")
                dialog.txt_path.setText(target)
                with patch.object(
                    QMessageBox, "information", return_value=QMessageBox.StandardButton.Ok
                ), patch.object(
                    QMessageBox, "critical", return_value=QMessageBox.StandardButton.Ok
                ), patch.object(
                    QMessageBox, "warning", return_value=QMessageBox.StandardButton.Ok
                ):
                    dialog._do_export()
                expected_path = target + (
                    ".apng" if export_format == FORMAT_APNG else ".gif"
                )
                self.assertTrue(os.path.exists(expected_path))
                self.assertEqual(dialog.result(), 1)
                data = self._frame_pixels(expected_path)
                self.assertEqual(data["n_frames"], 3)
            finally:
                dialog.close()

    def test_animated_export_dialog_reports_error_without_animation(self):
        project = self._make_project(animated=False)
        dialog = AnimatedExportDialog(
            project, self.render_engine, export_format=FORMAT_GIF
        )
        try:
            target = os.path.join(self.tmpdir, "ui_missing.gif")
            dialog.txt_path.setText(target)
            with patch.object(QMessageBox, "critical") as critical_mock:
                dialog._do_export()
            self.assertTrue(critical_mock.called)
            message = critical_mock.call_args.args[2]
            self.assertIn(tr("error.animated.no_animation"), message)
            self.assertFalse(os.path.exists(target))
            self.assertNotEqual(dialog.result(), 1)
        finally:
            dialog.close()

    def test_main_window_exposes_animated_export_actions_and_retranslates(self):
        from tileset_map_maker.core.config_manager import ConfigManager
        from tileset_map_maker.core.localization import init_localization
        from tileset_map_maker.ui.main_window import MainWindow

        localization = get_localization()
        original_config = localization.config_manager
        original_language = localization.get_language()
        config_path = os.path.join(self.tmpdir, "config.json")
        window = MainWindow(config_manager=ConfigManager(config_path))
        try:
            self.assertEqual(
                window.act_export_animated_gif.text(), "Export Animated GIF..."
            )
            self.assertEqual(
                window.act_export_animated_apng.text(), "Export Animated APNG..."
            )
            self.assertEqual(
                window.act_export_animated_gif.toolTip(),
                tr("tooltip.export_animated_gif"),
            )
            file_menu = window.menuBar().actions()[0].menu()
            file_texts = [action.text() for action in file_menu.actions()]
            self.assertIn("Export Animated GIF...", file_texts)
            self.assertIn("Export Animated APNG...", file_texts)
            self.assertIn(
                "export_animated_gif", window.toolbar_manager.categories["import_export"].item_ids
            )
            self.assertIn(
                "export_animated_apng", window.toolbar_manager.categories["import_export"].item_ids
            )

            window.localization.set_language("pl", persist=False)
            self.assertEqual(
                window.act_export_animated_gif.text(), "Eksport animowanego GIF..."
            )
            self.assertEqual(
                window.act_export_animated_apng.text(), "Eksport animowanego APNG..."
            )
            self.assertEqual(
                window.act_export_animated_apng.toolTip(),
                tr("tooltip.export_animated_apng"),
            )
        finally:
            window.close()
            init_localization(original_config)
            get_localization().set_language(original_language, persist=False)

    def test_animated_export_dialog_titles_in_both_languages(self):
        localization = get_localization()
        original = localization.get_language()
        try:
            for language, gif_title, apng_title in (
                ("en", "Export Animated GIF", "Export Animated APNG"),
                ("pl", "Eksport animowanego GIF", "Eksport animowanego APNG"),
            ):
                localization.set_language(language, persist=False)
                gif_dialog = AnimatedExportDialog(
                    self.project, self.render_engine, export_format=FORMAT_GIF
                )
                apng_dialog = AnimatedExportDialog(
                    self.project, self.render_engine, export_format=FORMAT_APNG
                )
                try:
                    self.assertEqual(gif_dialog.windowTitle(), gif_title)
                    self.assertEqual(apng_dialog.windowTitle(), apng_title)
                    self.assertTrue(
                        gif_dialog.txt_path.text().endswith(".gif")
                    )
                    self.assertTrue(
                        apng_dialog.txt_path.text().endswith(".apng")
                    )
                finally:
                    gif_dialog.close()
                    apng_dialog.close()
        finally:
            localization.set_language(original, persist=False)


if __name__ == "__main__":
    unittest.main()
