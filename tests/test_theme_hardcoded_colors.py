# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Regression tests for theme-token driven layer panel and dialog styling.

Ensures that widgets/dialogs that previously hardcoded dark-theme colors
(#27272a / #3b82f6 / #a1a1aa etc.) now follow the active ThemeManager palette,
Studio Light, High Contrast and custom user accents.
"""

from __future__ import annotations

import os
import re
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from PyQt6.QtCore import QEvent, QObject, QPoint, QPointF, QSettings, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QEnterEvent
from PyQt6.QtWidgets import QApplication, QLabel, QToolButton, QWidget

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.config_manager import ConfigManager
from tileset_map_maker.core.history import HistoryManager
from tileset_map_maker.core.localization import get_localization
from tileset_map_maker.core.render_engine import RenderEngine
from tileset_map_maker.models.brush_preset import BrushSettings
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui import styles
from tileset_map_maker.ui.dialogs.about_dialog import AboutDialog
from tileset_map_maker.ui.dialogs.export_dialog import ExportDialog
from tileset_map_maker.ui.dialogs.preferences_dialog import PreferencesDialog
from tileset_map_maker.ui.dialogs.shortcuts_dialog import ShortcutsDialog
from tileset_map_maker.ui.dialogs.tile_randomizer_dialog import TileRandomizerDialog
from tileset_map_maker.ui.layer_panel import LayerPanel
from tileset_map_maker.ui.main_window import MainWindow
from tileset_map_maker.ui.paths_panel import PathsPanel
from tileset_map_maker.ui.theme_manager import (
    BUILTIN_THEMES,
    contrast_ratio,
    get_theme_manager,
)
from tileset_map_maker.ui.widgets.update_toast import UpdateToastWidget

ROOT = Path(__file__).resolve().parents[1]

THEMED_SOURCE_FILES = [
    "tileset_map_maker/ui/layer_panel.py",
    "tileset_map_maker/ui/dialogs/export_dialog.py",
    "tileset_map_maker/ui/dialogs/shortcuts_dialog.py",
    "tileset_map_maker/ui/paths_panel.py",
    "tileset_map_maker/ui/widgets/update_toast.py",
    "tileset_map_maker/ui/dialogs/tile_randomizer_dialog.py",
    "tileset_map_maker/ui/dialogs/about_dialog.py",
    "tileset_map_maker/ui/dialogs/preferences_dialog.py",
    "tileset_map_maker/ui/dialogs/update_dialog.py",
]

# Legacy hardcoded dark-theme / blue-accent literals that must not come back
# in the themed widgets (white/black contrast pairs and user-picked content
# colors such as the default map background are legitimate data values).
FORBIDDEN_HEX = (
    "#27272a",
    "#3f3f46",
    "#e4e4e7",
    "#a1a1aa",
    "#71717a",
    "#3b82f6",
    "#60a5fa",
    "#1d4ed8",
    "#2563eb",
    "#18181b",
    "#f4f4f5",
    "#52525b",
    "#22c55e",
    "#16a34a",
    "#94a3b8",
)


class _FakeUpdateManager(QObject):
    update_available = pyqtSignal(object, object)
    download_started = pyqtSignal(object, object)
    download_progress = pyqtSignal(int, int, float, float)
    download_ready = pyqtSignal(str)
    error_occurred = pyqtSignal(str)
    state_changed = pyqtSignal(str)

    def __init__(self) -> None:
        super().__init__()
        self.state = "idle"
        self.latest_release = None
        self.latest_artifact = None

    def get_update_mode(self) -> str:
        return "ask"

    def get_safe_release_url(self) -> str:
        return ""

    def get_latest_known_version(self) -> str:
        return "1.0"


def _close_widget(widget: QWidget) -> None:
    widget.close()
    widget.deleteLater()
    QApplication.processEvents()


class TestThemeHardcodedColors(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls._orig_state = get_theme_manager().snapshot_state()
        cls._orig_lang = get_localization().get_language()

    @classmethod
    def tearDownClass(cls) -> None:
        get_theme_manager().restore_state(cls._orig_state, persist=False)
        get_localization().set_language(cls._orig_lang, persist=False)

    def setUp(self) -> None:
        get_localization().set_language("en", persist=False)

    def tearDown(self) -> None:
        get_theme_manager().restore_state(self._orig_state, persist=False)
        get_localization().set_language(self._orig_lang, persist=False)

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _activate(self, theme_id: str, accent: str | None = None):
        mgr = get_theme_manager()
        mgr.set_active_theme(theme_id, persist=False)
        if accent:
            mgr.set_accent_override("custom", accent, persist=False)
        else:
            mgr.set_accent_override("theme", persist=False)
        active = mgr.get_active_theme()
        styles.apply_theme_definition(self.app, active)
        QApplication.processEvents()
        return active

    def _contrast_from_render(
        self, window: QWidget, label: QWidget
    ) -> tuple[float, str, str]:
        img = window.grab().toImage()
        origin = label.mapTo(window, QPoint(0, 0))
        rect = label.rect().translated(origin)
        counts: Counter[str] = Counter()
        for y in range(rect.top(), min(rect.bottom() + 1, img.height())):
            for x in range(rect.left(), min(rect.right() + 1, img.width())):
                counts[img.pixelColor(x, y).name()] += 1
        self.assertTrue(counts, "label rendered no pixels")
        bg = counts.most_common(1)[0][0]
        best_ratio = 0.0
        best_fg = bg
        for color, _count in counts.items():
            ratio = contrast_ratio(color, bg)
            if ratio > best_ratio:
                best_ratio, best_fg = ratio, color
        return best_ratio, bg, best_fg

    @staticmethod
    def _color_close(actual: str, expected: str, tolerance: int = 12) -> bool:
        a, e = QColor(actual), QColor(expected)
        return (
            abs(a.red() - e.red()) <= tolerance
            and abs(a.green() - e.green()) <= tolerance
            and abs(a.blue() - e.blue()) <= tolerance
        )

    def _assert_label_contrast(
        self, window: QWidget, label: QLabel, minimum: float = 4.5
    ) -> None:
        ratio, bg, fg = self._contrast_from_render(window, label)
        self.assertGreaterEqual(
            ratio,
            minimum,
            f"Label {label.text()!r} contrast {ratio:.2f} ({fg} on {bg}) < {minimum}",
        )

    # ------------------------------------------------------------------
    # tests
    # ------------------------------------------------------------------
    def test_01_no_hardcoded_theme_hex_in_themed_widgets(self) -> None:
        for rel in THEMED_SOURCE_FILES:
            source = (ROOT / rel).read_text(encoding="utf-8").lower()
            for hex_code in FORBIDDEN_HEX:
                self.assertNotIn(
                    hex_code,
                    source,
                    f"{rel} still hardcodes legacy theme color {hex_code}",
                )

        # Global QSS must own the layer panel / labels / progress bar styling
        # with token or palette-accent references.
        dark_qss = styles.build_qss(BUILTIN_THEMES[0], use_palette_accent=True)
        self.assertIn("#LayerPanel QToolButton", dark_qss)
        self.assertIn("#LayerPanel QToolButton:hover", dark_qss)
        self.assertIn("#LayerPanel QComboBox", dark_qss)
        self.assertIn('QLabel[infoText="true"]', dark_qss)
        self.assertIn('QLabel[sectionLabel="true"]', dark_qss)
        self.assertIn('QLabel[emptyHint="true"]', dark_qss)
        self.assertIn("#UpdateToastWidget", dark_qss)
        self.assertIn("QProgressBar::chunk", dark_qss)
        layer_hover_block = dark_qss.split("#LayerPanel QToolButton:hover", 1)[1][:180]
        self.assertIn("palette(highlight)", layer_hover_block)
        for theme in BUILTIN_THEMES:
            qss = styles.build_qss(theme)
            progress_block = qss.split("QProgressBar::chunk", 1)[1][:120]
            self.assertIn(theme.tokens["success"], progress_block)

    def test_02_layer_panel_uses_theme_tokens_and_custom_accent(self) -> None:
        project = Project(map_width=4, map_height=4, tile_size=32)
        panel = LayerPanel(project, HistoryManager())
        panel.resize(260, 420)
        panel.show()
        QApplication.processEvents()
        try:
            for theme_id, accent in (
                ("dark", None),
                ("light", None),
                ("light", "#e85d04"),
                ("high_contrast", None),
            ):
                active = self._activate(theme_id, accent)
                tokens = active.tokens
                panel_bg = panel.grab().toImage().pixelColor(2, 2).name()
                self.assertTrue(
                    self._color_close(panel_bg, tokens["panel_bg"]),
                    f"{theme_id}/{accent}: layer panel background {panel_bg} != {tokens['panel_bg']}",
                )

                combo = panel.combo_blend
                combo_img = combo.grab().toImage()
                combo_bg = combo_img.pixelColor(combo_img.width() // 2, 2).name()
                self.assertTrue(
                    self._color_close(combo_bg, tokens["input_bg"]),
                    f"{theme_id}/{accent}: combo background {combo_bg} != {tokens['input_bg']}",
                )

                buttons = panel.findChildren(QToolButton)
                self.assertGreaterEqual(len(buttons), 8)
                btn_bg = buttons[0].grab().toImage().pixelColor(2, 2).name()
                self.assertTrue(
                    self._color_close(btn_bg, tokens["button_bg"]),
                    f"{theme_id}/{accent}: tool button background {btn_bg} != {tokens['button_bg']}",
                )

                info_labels = [
                    lbl for lbl in panel.findChildren(QLabel) if lbl.property("layerInfo")
                ]
                self.assertGreaterEqual(len(info_labels), 3)
                for lbl in info_labels:
                    self._assert_label_contrast(panel, lbl)

            # Custom accent drives the hover state and updates live.
            self._activate("light", "#e85d04")
            hover_btn = panel.findChildren(QToolButton)[0]
            hover_btn.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, True)
            QApplication.sendEvent(
                hover_btn,
                QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)),
            )
            QApplication.processEvents()
            hover_color = hover_btn.grab().toImage().pixelColor(3, 3).name()
            self.assertTrue(
                self._color_close(hover_color, "#e85d04", tolerance=18),
                f"Layer panel hover should use custom accent #e85d04, got {hover_color}",
            )
            self.assertEqual(
                self.app.palette().color(self.app.palette().ColorRole.Highlight).name().lower(),
                "#e85d04",
            )

            # Live accent change while visible refreshes the hovered tool button.
            get_theme_manager().set_accent_override("custom", "#22c55e", persist=False)
            styles.apply_theme_definition(self.app, get_theme_manager().get_active_theme())
            QApplication.processEvents()
            QApplication.sendEvent(
                hover_btn,
                QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)),
            )
            QApplication.processEvents()
            hover_color2 = hover_btn.grab().toImage().pixelColor(3, 3).name()
            self.assertTrue(
                self._color_close(hover_color2, "#22c55e", tolerance=18),
                f"Layer panel hover did not refresh after live accent change: {hover_color2}",
            )
            _close_widget(panel)
        finally:
            _close_widget(panel)

    def test_03_dialogs_widgets_tokens_and_contrast(self) -> None:
        project = Project(map_width=8, map_height=8, tile_size=32)
        with tempfile.TemporaryDirectory() as tmp:
            cfg = ConfigManager(config_path=os.path.join(tmp, "app_config.json"))
            iso_settings = QSettings(
                os.path.join(tmp, "settings.ini"), QSettings.Format.IniFormat
            )
            modes = (
                ("dark", None),
                ("light", None),
                ("light", "#e85d04"),
                ("high_contrast", None),
            )
            for theme_id, accent in modes:
                active = self._activate(theme_id, accent)
                tokens = active.tokens
                expected_accent = tokens["accent"].lower()

                # ExportDialog info label + primary button
                dlg = ExportDialog(project, RenderEngine(AssetManager()))
                dlg.show()
                QApplication.processEvents()
                try:
                    bg = dlg.grab().toImage().pixelColor(5, 5).name()
                    self.assertTrue(
                        self._color_close(bg, tokens["panel_bg"]),
                        f"ExportDialog bg {bg} != {tokens['panel_bg']}",
                    )
                    self._assert_label_contrast(dlg, dlg.lbl_info)
                    primary = next(
                        b for b in dlg.findChildren(QWidget) if b.property("class") == "primary"
                    )
                    btn_bg = primary.grab().toImage().pixelColor(4, 4).name()
                    self.assertTrue(
                        self._color_close(btn_bg, expected_accent),
                        f"Export primary button {btn_bg} != accent {expected_accent}",
                    )
                finally:
                    _close_widget(dlg)

                # ShortcutsDialog description label
                sd = ShortcutsDialog()
                sd.show()
                QApplication.processEvents()
                try:
                    bg = sd.grab().toImage().pixelColor(5, 5).name()
                    self.assertTrue(self._color_close(bg, tokens["panel_bg"]))
                    self._assert_label_contrast(sd, sd.lbl_description)
                finally:
                    _close_widget(sd)

                # PreferencesDialog save button follows accent token
                prefs = PreferencesDialog(None, config_manager=cfg)
                prefs.show()
                QApplication.processEvents()
                try:
                    save_bg = prefs.btn_save.grab().toImage().pixelColor(4, 4).name()
                    self.assertTrue(
                        self._color_close(save_bg, expected_accent),
                        f"Preferences save button {save_bg} != accent {expected_accent}",
                    )
                finally:
                    _close_widget(prefs)

                # Tile randomizer table uses theme table colors (no dark hardcode)
                rand = TileRandomizerDialog(
                    BrushSettings(),
                    AssetManager(),
                    project=project,
                )
                rand.show()
                QApplication.processEvents()
                try:
                    table_img = rand.table.grab().toImage()
                    table_bg = table_img.pixelColor(
                        table_img.width() // 2, table_img.height() // 2
                    ).name()
                    self.assertTrue(
                        self._color_close(table_bg, tokens["surface_alt"]),
                        f"Randomizer table bg {table_bg} != {tokens['surface_alt']}",
                    )
                finally:
                    _close_widget(rand)

                # About dialog overview footer uses text_secondary token
                about = AboutDialog()
                about.show()
                QApplication.processEvents()
                try:
                    expected_muted = QColor(
                        tokens["text_secondary"]
                    ).name().lower()
                    html = about.lbl_overview.text()
                    self.assertIn(expected_muted, html.lower())
                    self.assertNotIn("#94a3b8", html.lower())
                    self._assert_label_contrast(about, about.lbl_overview)
                finally:
                    _close_widget(about)

                # Paths panel empty-state hint
                paths = PathsPanel(
                    None,
                    AssetManager(),
                    settings=iso_settings,
                    parent=None,
                )
                paths.resize(280, 320)
                paths.show()
                QApplication.processEvents()
                try:
                    if not paths.lbl_empty.isVisible():
                        paths.lbl_empty.setVisible(True)
                        QApplication.processEvents()
                    self._assert_label_contrast(paths, paths.lbl_empty)
                finally:
                    _close_widget(paths)

                # Update toast frame, labels, success progress bar and badge
                host = QWidget()
                host.resize(480, 300)
                host.show()
                QApplication.processEvents()
                try:
                    toast = UpdateToastWidget(_FakeUpdateManager(), parent=host)
                    toast.lbl_title.setText("Update ready")
                    toast.lbl_detail.setText("Package downloaded and verified")
                    toast.progress_bar.setVisible(True)
                    toast.progress_bar.setValue(60)
                    toast.btn_primary.setText("Restart")
                    toast.btn_primary.setVisible(True)
                    toast.btn_row_widget.setVisible(True)
                    toast._set_header_icon("check", green_badge=True)
                    toast.adjustSize()
                    toast.show()
                    QApplication.processEvents()
                    timg = toast.grab().toImage()
                    frame_bg = timg.pixelColor(10, 10).name()
                    self.assertTrue(
                        self._color_close(frame_bg, tokens["panel_bg"]),
                        f"Toast frame bg {frame_bg} != {tokens['panel_bg']}",
                    )
                    self._assert_label_contrast(host, toast.lbl_title)
                    self._assert_label_contrast(host, toast.lbl_detail)

                    prog_img = toast.progress_bar.grab().toImage()
                    chunk = prog_img.pixelColor(
                        max(2, int(prog_img.width() * 0.3)),
                        prog_img.height() // 2,
                    ).name()
                    self.assertTrue(
                        self._color_close(chunk, tokens["success"], tolerance=18),
                        f"Toast progress chunk {chunk} != success {tokens['success']}",
                    )
                    badge_img = toast.lbl_icon.grab().toImage()
                    badge_pixels = {
                        badge_img.pixelColor(x, y).name()
                        for y in range(badge_img.height())
                        for x in range(badge_img.width())
                    }
                    self.assertTrue(
                        any(
                            self._color_close(p, tokens["success"], tolerance=24)
                            for p in badge_pixels
                        ),
                        f"Toast success badge missing success token {tokens['success']}: {badge_pixels}",
                    )
                finally:
                    _close_widget(host)

    def test_04_main_window_and_offscreen_screenshots(self) -> None:
        screenshot_dir = os.environ.get("TSMM_THEME_SCREENSHOT_DIR")
        tmp_ctx = None
        if not screenshot_dir:
            tmp_ctx = tempfile.TemporaryDirectory()
            screenshot_dir = tmp_ctx.name
        os.makedirs(screenshot_dir, exist_ok=True)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                cfg = ConfigManager(config_path=os.path.join(tmp, "cfg.json"))
                iso_settings = QSettings(
                    os.path.join(tmp, "settings.ini"), QSettings.Format.IniFormat
                )
                win = MainWindow(config_manager=cfg, settings=iso_settings)
                win.resize(1280, 760)
                win.show()
                QApplication.processEvents()
                try:
                    for label, theme_id, accent in (
                        ("dark", "dark", None),
                        ("studio_light", "light", None),
                        ("custom_accent_e85d04", "light", "#e85d04"),
                    ):
                        active = self._activate(theme_id, accent)
                        tokens = active.tokens
                        panel = win.layer_panel
                        panel_bg = panel.grab().toImage().pixelColor(2, 2).name()
                        self.assertTrue(
                            self._color_close(panel_bg, tokens["panel_bg"]),
                            f"{label}: layer panel bg {panel_bg} != {tokens['panel_bg']}",
                        )
                        if theme_id == "light":
                            self.assertGreater(
                                QColor(panel_bg).lightness(), 180,
                                f"Studio Light layer panel is still dark: {panel_bg}",
                            )

                        # Live custom accent propagates to the layers panel hover
                        if accent:
                            btn = panel.findChildren(QToolButton)[0]
                            btn.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, True)
                            QApplication.sendEvent(
                                btn,
                                QEnterEvent(
                                    QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)
                                ),
                            )
                            QApplication.processEvents()
                            hover = btn.grab().toImage().pixelColor(3, 3).name()
                            self.assertTrue(
                                self._color_close(hover, accent, tolerance=18),
                                f"{label}: layers panel hover {hover} != {accent}",
                            )
                            btn.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, False)

                        # Save offscreen screenshots for visual regression evidence
                        panel_img = panel.grab().toImage()
                        panel_img.save(os.path.join(screenshot_dir, f"layer_panel_{label}.png"))
                        win_img = win.grab().toImage()
                        win_img.save(os.path.join(screenshot_dir, f"main_window_{label}.png"))

                        project = win.project
                        export = ExportDialog(project, win.render_engine, parent=win)
                        export.show()
                        QApplication.processEvents()
                        export.grab().toImage().save(
                            os.path.join(screenshot_dir, f"export_dialog_{label}.png")
                        )
                        _close_widget(export)

                        shortcuts = ShortcutsDialog(parent=win)
                        shortcuts.show()
                        QApplication.processEvents()
                        shortcuts.grab().toImage().save(
                            os.path.join(screenshot_dir, f"shortcuts_dialog_{label}.png")
                        )
                        _close_widget(shortcuts)

                    for fname in (
                        "layer_panel_dark.png",
                        "layer_panel_studio_light.png",
                        "layer_panel_custom_accent_e85d04.png",
                        "export_dialog_studio_light.png",
                        "shortcuts_dialog_studio_light.png",
                    ):
                        path = os.path.join(screenshot_dir, fname)
                        self.assertTrue(os.path.isfile(path), f"missing screenshot {fname}")
                        self.assertGreater(os.path.getsize(path), 500)
                finally:
                    win.project.is_modified = False
                    win.close()
                    win.deleteLater()
                    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                    QApplication.processEvents()
        finally:
            if tmp_ctx is not None:
                tmp_ctx.cleanup()


if __name__ == "__main__":
    unittest.main()
