# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66

import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

APP = QApplication.instance() or QApplication(sys.argv)

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.localization import get_localization
from tileset_map_maker.core.project_io import ProjectIO
from tileset_map_maker.core.render_engine import RenderEngine
from tileset_map_maker.models.asset import AssetType
from tileset_map_maker.models.layer import MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui.dialogs.about_dialog import AboutDialog
from tileset_map_maker.version import APP_LICENSE_SPDX, APP_NAME, APP_REPO_URL, APP_VERSION

ROOT = Path(__file__).resolve().parents[1]


class TestLicensingAndAbout(unittest.TestCase):
    def test_01_license_and_documentation_files_exist(self):
        for rel in (
            "LICENSE",
            "THIRD_PARTY_NOTICES.md",
            "CONTRIBUTING.md",
            "AUTHORS.md",
            "LICENSE_AUDIT.md",
            "pyproject.toml",
            "README.md",
        ):
            p = ROOT / rel
            self.assertTrue(p.is_file(), f"Missing required file: {rel}")
            self.assertGreater(p.stat().st_size, 100, f"File too small: {rel}")

        lic_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("GNU GENERAL PUBLIC LICENSE", lic_text)
        self.assertIn("Version 2, June 1991", lic_text)
        self.assertIn("NO WARRANTY", lic_text)

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("GPL-2.0-or-later", readme)
        self.assertIn("source code is licensed", readme)
        readme_pl = (ROOT / "README.pl.md").read_text(encoding="utf-8")
        self.assertIn("GPL-2.0-or-later", readme_pl)
        self.assertIn("Kod źródłowy", readme_pl)

    def test_02_about_dialog_in_polish_and_english(self):
        loc = get_localization()
        orig_lang = loc.get_language()
        try:
            loc.set_language("pl", persist=False)
            dlg = AboutDialog()
            self.assertEqual(dlg.windowTitle(), "O programie TileSet Map Maker")
            self.assertIn(APP_NAME, dlg.lbl_title.text())
            self.assertIn(APP_VERSION, dlg.lbl_version.text())
            self.assertIn(APP_LICENSE_SPDX, dlg.lbl_license_badge.text())
            self.assertIn(APP_REPO_URL, dlg.lbl_overview.text())
            self.assertFalse(dlg.lbl_logo.pixmap().isNull())
            self.assertIn("GNU GENERAL PUBLIC LICENSE", dlg.txt_license.toPlainText())
            self.assertIn("PyQt6", dlg.txt_third_party.toPlainText())
            self.assertIn("Tabler Icons", dlg.txt_third_party.toPlainText())
            self.assertEqual(dlg.tabs.tabText(0), "O programie")

            loc.set_language("en", persist=False)
            self.assertEqual(dlg.windowTitle(), "About TileSet Map Maker")
            self.assertEqual(dlg.tabs.tabText(0), "About")
            self.assertEqual(dlg.tabs.tabText(1), "License (GPL)")
            self.assertEqual(dlg.tabs.tabText(2), "Third-Party Notices")
            self.assertIn("NOT covered by GPL", dlg.lbl_overview.text())
            dlg.close()
        finally:
            loc.set_language(orig_lang, persist=False)

    def test_03_user_exports_have_no_gpl_clause_or_watermark(self):
        with tempfile.TemporaryDirectory() as tmp:
            sheet_path = os.path.join(tmp, "tile.png")
            img = QImage(32, 32, QImage.Format.Format_ARGB32)
            img.fill(QColor(40, 180, 70, 255))
            self.assertTrue(img.save(sheet_path))

            am = AssetManager()
            asset, _, _ = am.import_single_file(sheet_path, force_asset_type=AssetType.TILESET)
            project = Project(name="UserGameMap", map_width=2, map_height=2, tile_size=32)
            layer = project.get_active_layer()
            layer.set_tile(
                0, 0,
                MapItem(asset.id, 0, 0, source_x=0, source_y=0, source_w=32, source_h=32, dest_w=32, dest_h=32),
            )

            tmmap_path = os.path.join(tmp, "user_map.tmmap")
            tmx_path = os.path.join(tmp, "user_map.tmx")
            png_path = os.path.join(tmp, "user_map.png")

            self.assertTrue(ProjectIO.save_project(project, am, tmmap_path))
            self.assertTrue(ProjectIO.export_tmx(project, am, tmx_path))
            self.assertTrue(ProjectIO.export_png(project, RenderEngine(am), png_path))

            # v2 .tmmap is a binary ZIP container; inspect its JSON manifest and
            # the exported TMX text instead of decoding the archive as UTF-8.
            self.assertTrue(zipfile.is_zipfile(tmmap_path))
            with zipfile.ZipFile(tmmap_path, "r") as archive:
                self.assertIn("manifest.json", archive.namelist())
                manifest_text = archive.read("manifest.json").decode("utf-8")
            tmx_text = Path(tmx_path).read_text(encoding="utf-8")
            for content in (manifest_text, tmx_text):
                self.assertNotIn("GPL", content)
                self.assertNotIn("GNU GENERAL PUBLIC LICENSE", content)
                self.assertNotIn("watermark", content.lower())

            exported_png = QImage(png_path)
            self.assertEqual((exported_png.width(), exported_png.height()), (64, 64))
            self.assertEqual(exported_png.pixelColor(16, 16).green(), 180)

    def test_04_license_checker_and_sbom_generation(self):
        with tempfile.TemporaryDirectory() as tmp:
            sbom_path = Path(tmp) / "sbom.spdx.json"
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "check_licenses.py"), "--sbom", str(sbom_path)],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertTrue(sbom_path.is_file())
            sbom = json.loads(sbom_path.read_text(encoding="utf-8"))
            self.assertEqual(sbom["spdxVersion"], "SPDX-2.3")
            pkg_names = {p["name"] for p in sbom["packages"]}
            self.assertIn(APP_NAME, pkg_names)
            self.assertIn("Tabler Icons", pkg_names)


if __name__ == "__main__":
    unittest.main()
