# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Automated icon registry, uniqueness, and visual consistency tests."""

from __future__ import annotations

import collections
import hashlib
import os
import pathlib
import tempfile
import unittest
from typing import Optional

from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.config_manager import ConfigManager
from tileset_map_maker.ui.icons import IconFactory
from tileset_map_maker.ui.main_window import MainWindow

_QAPP_REF: Optional[QApplication] = None


def _ensure_qapp() -> QApplication:
    global _QAPP_REF
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    _QAPP_REF = app
    return app


class TestIconConsistency(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = _ensure_qapp()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.cfg = ConfigManager(config_path=os.path.join(cls.tmp.name, "cfg.json"))
        cls.win = MainWindow(config_manager=cls.cfg)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.win.close()
        cls.tmp.cleanup()

    def test_no_byte_identical_svg_files(self) -> None:
        icons_root = pathlib.Path(__file__).resolve().parents[1] / "icons"
        hashes = collections.defaultdict(list)
        for svg in sorted(icons_root.rglob("*.svg")):
            h = hashlib.sha256(svg.read_bytes()).hexdigest()
            hashes[h].append(str(svg.relative_to(icons_root)))
        duplicates = {h: paths for h, paths in hashes.items() if len(paths) > 1}
        self.assertEqual(duplicates, {}, f"Byte-identical SVG files found: {duplicates}")

    def test_all_registered_icons_exist_and_render_across_all_themes(self) -> None:
        icons_root = pathlib.Path(__file__).resolve().parents[1] / "icons"
        all_stems = {p.stem for p in icons_root.rglob("*.svg")}
        for key, stem in IconFactory.ICON_NAME_MAP.items():
            self.assertIn(stem, all_stems, f"ICON_NAME_MAP[{key!r}] -> {stem!r}.svg missing")
        for action_id, icon_key in IconFactory.ACTION_ICON_REGISTRY.items():
            stem = IconFactory.resolve_action_svg_name(action_id)
            self.assertIn(stem, all_stems, f"ACTION_ICON_REGISTRY[{action_id!r}] -> {stem!r}.svg missing")

        for theme_idx in range(4):
            self.app.setProperty("theme_index", theme_idx)
            IconFactory._cache.clear()
            for key in (
                "settings",
                "map-edit",
                "toolbar-customize",
                "pixel-editor",
                "export-tmx",
                "file-zip",
                "perf-hud",
                "update",
                "adjustments",
                "slicer",
                "dice",
            ):
                icon = IconFactory.get_icon(key, 20)
                pm = icon.pixmap(20, 20)
                self.assertFalse(pm.isNull(), f"Null pixmap for {key} in theme {theme_idx}")
                self.assertEqual(pm.width(), 20)
                self.assertEqual(pm.height(), 20)
        self.app.setProperty("theme_index", 0)
        IconFactory._cache.clear()

    def test_main_toolbar_has_no_unintended_duplicate_icons(self) -> None:
        # Only justified shared SVG: variants_count is a numeric text badge "(N)"
        # paired with variants_toggle in the Randomizer category (no icon button of its own).
        allowed_shared_ids = {"variants_count"}

        by_svg = collections.defaultdict(list)
        for item_id, item in self.win.toolbar_manager.items.items():
            if item_id in allowed_shared_ids:
                continue
            svg = IconFactory.ICON_NAME_MAP.get(item.icon_name, item.icon_name)
            by_svg[svg].append(item_id)

        conflicts = {svg: ids for svg, ids in by_svg.items() if len(ids) > 1}
        self.assertEqual(
            conflicts,
            {},
            f"Duplicate SVG icons assigned to distinct toolbar actions: {conflicts}",
        )

    def test_settings_gears_are_not_reused_for_map_or_toolbar_or_panels(self) -> None:
        items = self.win.toolbar_manager.items
        self.assertEqual(IconFactory.resolve_svg_name(items["preferences"].icon_name), "settings")
        self.assertEqual(IconFactory.resolve_svg_name(items["settings"].icon_name), "map-edit")
        self.assertEqual(
            IconFactory.resolve_svg_name(items["customize_toolbar"].icon_name),
            "toolbar-customize",
        )
        self.assertNotEqual(
            IconFactory.resolve_svg_name(items["settings"].icon_name),
            IconFactory.resolve_svg_name(items["preferences"].icon_name),
        )

    def test_toolbar_items_have_valid_labels_and_tooltips(self) -> None:
        for item_id, item in self.win.toolbar_manager.items.items():
            self.assertTrue(bool(item.label.strip()), f"Empty label for toolbar item {item_id}")
            self.assertFalse(
                item.label.startswith(("action.", "toolbar.", "brush.")),
                f"Untranslated label key on toolbar item {item_id}: {item.label}",
            )
            if item.action is not None:
                tip = item.action.toolTip().strip()
                self.assertTrue(bool(tip), f"Empty tooltip for action item {item_id}")
                self.assertFalse(
                    tip.startswith(("tooltip.", "action.")),
                    f"Untranslated tooltip key on action item {item_id}: {tip}",
                )


if __name__ == "__main__":
    unittest.main()
