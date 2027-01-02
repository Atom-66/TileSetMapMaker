import os
import tempfile
import unittest

from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.config_manager import ConfigManager
from tileset_map_maker.core.localization import LocalizationManager


class TestI18nHardcodedStringsRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        os.unlink(path)
        self.config = ConfigManager(path)
        self.loc = LocalizationManager(self.config)

    def test_new_i18n_keys_translate_in_both_languages(self):
        expected = {
            "en": {
                "dialog.export_selected_tiles.png_filter": "PNG Files (*.png)",
                "dialog.export_selected_tiles.zip_filter": "ZIP Archive (*.zip)",
                "dialog.missing_resources.images_filter": (
                    "Images (*.png *.jpg *.jpeg *.bmp *.webp *.gif);;All Files (*)"
                ),
                "pixel_editor.png_filter": "PNG Files (*.png)",
                "settings.export_default_prefix_value": "tile",
                "appearance.accent.placeholder": "{hex} / rgb({r}, {g}, {b})",
                "properties.collision_properties_placeholder": "key=value, hp=100:integer",
            },
            "pl": {
                "dialog.export_selected_tiles.png_filter": "Pliki PNG (*.png)",
                "dialog.export_selected_tiles.zip_filter": "Archiwum ZIP (*.zip)",
                "dialog.missing_resources.images_filter": (
                    "Grafiki (*.png *.jpg *.jpeg *.bmp *.webp *.gif);;Wszystkie pliki (*)"
                ),
                "pixel_editor.png_filter": "Pliki PNG (*.png)",
                "settings.export_default_prefix_value": "kafelek",
                "appearance.accent.placeholder": "{hex} / rgb({r}, {g}, {b})",
                "properties.collision_properties_placeholder": "klucz=wartość, hp=100:integer",
            },
        }
        for language in ("en", "pl"):
            self.loc.set_language(language, persist=False)
            for key, value in expected[language].items():
                self.assertEqual(self.loc.t(key), value, f"{language}:{key}")

        self.loc.set_language("en", persist=False)
        self.assertEqual(
            self.loc.t("tooltip.with_shortcut", label=self.loc.t("action.undo"), shortcut="Ctrl+Z"),
            "Undo (Ctrl+Z)",
        )
        self.loc.set_language("pl", persist=False)
        self.assertEqual(
            self.loc.t("tooltip.with_shortcut", label=self.loc.t("action.undo"), shortcut="Ctrl+Z"),
            "Cofnij (Ctrl+Z)",
        )

    def test_preferences_language_endonyms_and_accent_placeholder(self):
        from tileset_map_maker.core.localization import get_localization
        from tileset_map_maker.ui.dialogs.preferences_dialog import PreferencesDialog

        localization = get_localization()
        original_language = localization.get_language()
        dialog = PreferencesDialog()
        try:
            for language in ("en", "pl"):
                localization.set_language(language, persist=False)
                self.assertEqual(dialog.combo_language.itemText(0), "English")
                self.assertEqual(dialog.combo_language.itemText(1), "Polski")
                placeholder = dialog.edit_accent_color.placeholderText()
                self.assertRegex(
                    placeholder,
                    r"^#[0-9a-fA-F]{6} / rgb\(\d+, \d+, \d+\)$",
                )
        finally:
            dialog.close()
            localization.set_language(original_language, persist=False)

    def test_view_menu_minimap_and_related_actions_retranslate_both_ways(self):
        from tileset_map_maker.ui.main_window import MainWindow

        window = MainWindow(config_manager=self.config)
        try:
            localization = window.localization
            self.assertIn(window.act_minimap, window.menuBar().actions()[2].menu().actions())
            self.assertEqual(
                window.minimap_dock.toggleViewAction().text(),
                window.minimap_dock.windowTitle(),
            )
            for language, expected in (
                (
                    "pl",
                    {
                        "&Układ",
                        "&Panele dokowalne",
                        "Minimapa",
                        "Pasek zakładek map",
                        "Przestrzeń robocza",
                        "Personalizuj paski narzędzi (Drag Drop)...",
                        "Dostosuj paski narzędzi (Dialog)...",
                    },
                ),
                (
                    "en",
                    {
                        "&Layout",
                        "&Dockable Panels",
                        "Minimap",
                        "Map Tabs",
                        "Workspace",
                        "Customize Toolbars (Drag Drop)...",
                        "Customize Toolbars (Dialog)...",
                    },
                ),
            ):
                localization.set_language(language, persist=False)
                view_items = {
                    action.text()
                    for action in window.menuBar().actions()[2].menu().actions()
                }
                self.assertTrue(expected <= view_items, f"{language}: {view_items}")
                self.assertEqual(window.act_minimap.text(), localization.t("dock.minimap"))
                self.assertEqual(
                    window.minimap_dock.toggleViewAction().text(),
                    localization.t("dock.minimap"),
                )
                self.assertEqual(
                    window.act_map_tab_bar.text(),
                    localization.t("action.map_tab_bar"),
                )
                self.assertEqual(
                    window.act_customize_toolbar.text(),
                    localization.t("action.customize_toolbar"),
                )
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
