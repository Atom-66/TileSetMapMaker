import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QSettings, Qt
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QLineEdit,
    QScrollArea,
)

from tileset_map_maker.core.config_manager import ConfigManager
from tileset_map_maker.models.asset import AssetType, TilesetConfig
from tileset_map_maker.ui.main_window import MainWindow
from tileset_map_maker.ui.widgets.responsive_flow_layout import ResponsiveFlowLayout


class TestResponsiveDockLayouts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_library_docks_wrap_controls_without_horizontal_scrolling(self):
        with tempfile.TemporaryDirectory() as directory:
            config = ConfigManager(config_path=os.path.join(directory, "config.json"))
            settings = QSettings(
                os.path.join(directory, "settings.ini"), QSettings.Format.IniFormat
            )
            window = MainWindow(config_manager=config, settings=settings)
            for index, name in enumerate(
                (
                    "Very Long Decorative Stone Border Variant A",
                    "Wooden Interior Stairs With Extra Details",
                    "Mossy Cobblestone Path Four Seasons",
                )
            ):
                image = QImage(64, 64, QImage.Format.Format_ARGB32)
                image.fill(QColor.fromHsv(index * 100, 200, 220))
                path = os.path.join(directory, f"{name}.png")
                self.assertTrue(image.save(path))
                asset, _created, error = window.asset_manager.import_single_file(
                    path,
                    force_asset_type=AssetType.TILESET,
                    default_tileset_config=TilesetConfig(
                        tile_width=32, tile_height=32
                    ),
                )
                self.assertIsNotNone(asset, error)
            window.tileset_palette.refresh_tilesets()
            window.show()
            self.app.processEvents()

            try:
                for dock in (
                    window.tileset_library_dock,
                    window.stamps_dock,
                    window.paths_dock,
                    window.layer_dock,
                    window.history_dock,
                ):
                    with self.subTest(dock=dock.objectName()):
                        dock.setFloating(True)
                        dock.show()
                        self.app.processEvents()
                        scroll = dock.widget()
                        self.assertEqual(
                            scroll.horizontalScrollBarPolicy(),
                            Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
                        )
                        self.assertEqual(
                            scroll.verticalScrollBarPolicy(),
                            Qt.ScrollBarPolicy.ScrollBarAsNeeded,
                        )
                        library_controls = None
                        if dock is window.tileset_library_dock:
                            library_controls = next(
                                flow
                                for flow in scroll.widget().findChildren(
                                    ResponsiveFlowLayout
                                )
                                if flow.count() == 6
                            )
                        control_rows = {}

                        for width in (200, 250, 300, 350, 400, 500):
                            dock.resize(width, 560)
                            self.app.processEvents()
                            content = scroll.widget()
                            self.assertEqual(scroll.horizontalScrollBar().maximum(), 0)
                            self.assertLessEqual(
                                content.width(), scroll.viewport().width()
                            )
                            if dock is window.tileset_library_dock:
                                tree = window.tileset_palette.tree
                                self.assertEqual(
                                    tree.horizontalScrollBarPolicy(),
                                    Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
                                )
                                self.assertEqual(
                                    tree.textElideMode(), Qt.TextElideMode.ElideRight
                                )
                                self.assertEqual(
                                    tree.selectionBehavior(),
                                    QAbstractItemView.SelectionBehavior.SelectRows,
                                )
                                first_item = tree.item(0)
                                self.assertIn(
                                    "Very Long Decorative Stone Border Variant A",
                                    first_item.toolTip(0),
                                )
                            for edit in content.findChildren(QLineEdit):
                                if not edit.isHidden():
                                    self.assertGreater(edit.width(), 0)
                                    self.assertLessEqual(
                                        edit.width(),
                                        edit.parentWidget().width(),
                                    )

                            for flow in content.findChildren(ResponsiveFlowLayout):
                                flow.activate()
                                self.assertLessEqual(
                                    flow.geometry().right(),
                                    flow.parentWidget().rect().right(),
                                )
                                visible_items = [
                                    flow.itemAt(index).widget()
                                    for index in range(flow.count())
                                    if flow.itemAt(index).widget()
                                    and not flow.itemAt(index).widget().isHidden()
                                ]
                                for item in visible_items:
                                    self.assertTrue(
                                        flow.geometry().contains(item.geometry()),
                                        f"{item.objectName() or item.toolTip()} overflows "
                                        f"{dock.objectName()} at {width}px",
                                    )
                                if flow is library_controls:
                                    control_rows[width] = len(
                                        {item.y() for item in visible_items}
                                    )

                        if library_controls is not None:
                            self.assertGreater(control_rows[200], 1)
                            self.assertEqual(control_rows[500], 1)
                            grid = window.tileset_palette.grid_list
                            window.tileset_palette.set_library_view_mode("grid")
                            for width in (200, 250, 300, 350, 400, 500):
                                dock.resize(width, 560)
                                self.app.processEvents()
                                self.assertEqual(
                                    grid.horizontalScrollBar().maximum(), 0
                                )
                                for index in range(grid.count()):
                                    self.assertTrue(
                                        grid.viewport().rect().contains(
                                            grid.visualItemRect(grid.item(index))
                                        )
                                    )
                            window.tileset_palette.set_library_view_mode("list")

                        dock.setFloating(False)
                        self.app.processEvents()

                properties_scroll = window.properties_panel.findChild(QScrollArea)
                self.assertIsNotNone(properties_scroll)
                self.assertEqual(
                    properties_scroll.horizontalScrollBarPolicy(),
                    Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
                )
                window.properties_dock.setFloating(True)
                window.properties_dock.show()
                for width in (200, 250, 300, 350, 400, 500):
                    window.properties_dock.resize(width, 560)
                    self.app.processEvents()
                    self.assertLessEqual(
                        properties_scroll.widget().width(),
                        properties_scroll.viewport().width(),
                    )
                    self.assertEqual(
                        properties_scroll.horizontalScrollBar().maximum(), 0
                    )
                window.properties_dock.setFloating(False)
                self.app.processEvents()
                self.assertNotEqual(
                    window.tileset_preview_dock.widget().horizontalScrollBarPolicy(),
                    Qt.ScrollBarPolicy.ScrollBarAlwaysOff,
                )
            finally:
                window.close()
                self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
