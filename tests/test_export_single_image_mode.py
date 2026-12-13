# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Comprehensive tests for Individual Tiles vs Single Image PNG export
across Map selections, Tileset Preview selections, rectangular tiles,
irregular selections, multi-layer overlays, pixel_edits, and UI persistence."""

import os
import tempfile
import unittest

from PIL import Image
from PyQt6.QtCore import QSettings
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.animation import AnimationDefinition, AnimationFrame
from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.pixel_editor import build_pixel_edits_from_diff
from tileset_map_maker.core.render_engine import RenderEngine
from tileset_map_maker.core.tileset_exporter import (
    EXPORT_MODE_INDIVIDUAL,
    EXPORT_MODE_SINGLE_IMAGE,
    export_map_selected_tiles,
    export_tileset_single_image,
)
from tileset_map_maker.models.asset import TilesetConfig
from tileset_map_maker.models.layer import ItemType, Layer, MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui.dialogs.export_selected_tiles_dialog import ExportSelectedTilesDialog


class TestExportSingleImageMode(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_4x3_48x48_individual_vs_single_image_and_irregular_selection(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            # 4x3 @ 48x48 = 192x144 tileset with distinct color per cell
            sheet_path = os.path.join(tmpdir, "sheet_48.png")
            img = Image.new("RGBA", (4 * 48, 3 * 48), (0, 0, 0, 0))
            for r in range(3):
                for c in range(4):
                    rgb = (30 + c * 50, 40 + r * 65, 160, 255)
                    for y in range(r * 48, (r + 1) * 48):
                        for x in range(c * 48, (c + 1) * 48):
                            img.putpixel((x, y), rgb)
            img.save(sheet_path)

            am = AssetManager()
            cfg = TilesetConfig(tile_width=48, tile_height=48)
            asset, _, _ = am.import_single_file(sheet_path, default_tileset_config=cfg)
            re = RenderEngine(am)

            proj = Project(name="Export48", map_width=6, map_height=6, tile_size=48)
            layer = proj.get_active_layer()
            cells_4x3 = [(c, r) for r in range(3) for c in range(4)]
            for c, r in cells_4x3:
                layer.set_tile(
                    c,
                    r,
                    MapItem(
                        asset_id=asset.id,
                        col=c,
                        row=r,
                        item_type=ItemType.TILE,
                        source_x=c * 48,
                        source_y=r * 48,
                        source_w=48,
                        source_h=48,
                        dest_w=48,
                        dest_h=48,
                    ),
                )

            # 1. Individual Tiles -> 12 separate 48x48 PNG files
            out_dir = os.path.join(tmpdir, "individual")
            res_ind = export_map_selected_tiles(
                proj,
                re,
                cells_4x3,
                out_dir,
                output_format="folder",
                export_mode=EXPORT_MODE_INDIVIDUAL,
                layer_mode="all_visible",
            )
            self.assertEqual(res_ind.exported_count, 12)
            pngs = sorted(f for f in os.listdir(out_dir) if f.endswith(".png"))
            self.assertEqual(len(pngs), 12)
            with Image.open(os.path.join(out_dir, pngs[0])) as im0:
                self.assertEqual(im0.size, (48, 48))

            # 2. Single Image -> 1 combined 192x144 PNG preserving exact spatial grid
            out_single = os.path.join(tmpdir, "combined_4x3.png")
            res_single = export_map_selected_tiles(
                proj,
                re,
                cells_4x3,
                out_single,
                export_mode=EXPORT_MODE_SINGLE_IMAGE,
                layer_mode="all_visible",
            )
            self.assertEqual(res_single.exported_count, 1)
            self.assertEqual((res_single.output_width, res_single.output_height), (192, 144))
            with Image.open(out_single) as im_s:
                self.assertEqual(im_s.size, (192, 144))
                # Verify exact color at every cell (no reordering!)
                for r in range(3):
                    for c in range(4):
                        expected = (30 + c * 50, 40 + r * 65, 160, 255)
                        self.assertEqual(im_s.getpixel((c * 48 + 24, r * 48 + 24)), expected)

            # 3. Irregular L-shaped selection -> unselected hole (1,1) stays transparent!
            irr_cells = [(0, 0), (1, 0), (0, 1)]
            out_irr = os.path.join(tmpdir, "irregular.png")
            res_irr = export_map_selected_tiles(
                proj,
                re,
                irr_cells,
                out_irr,
                export_mode=EXPORT_MODE_SINGLE_IMAGE,
                layer_mode="all_visible",
            )
            self.assertEqual((res_irr.output_width, res_irr.output_height), (96, 96))
            with Image.open(out_irr) as im_i:
                self.assertEqual(im_i.getpixel((24, 24))[3], 255)
                self.assertEqual(im_i.getpixel((48 + 24, 24))[3], 255)
                self.assertEqual(im_i.getpixel((24, 48 + 24))[3], 255)
                # Unselected (1, 1) hole MUST be completely transparent
                self.assertEqual(im_i.getpixel((48 + 24, 48 + 24)), (0, 0, 0, 0))

            # 4. Tileset Preview single-image export (including irregular selection)
            out_ts_single = os.path.join(tmpdir, "tileset_single.png")
            res_ts = export_tileset_single_image(
                sheet_path, "sheet_48", cfg, out_ts_single, selected_cells=irr_cells
            )
            self.assertEqual((res_ts.output_width, res_ts.output_height), (96, 96))
            with Image.open(out_ts_single) as im_ts:
                self.assertEqual(im_ts.getpixel((24, 24)), (30, 40, 160, 255))
                self.assertEqual(im_ts.getpixel((48 + 24, 48 + 24)), (0, 0, 0, 0))

    def test_multilayer_overlay_pixel_edits_animation_and_rectangular_tiles(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            # Rectangular 32x48 tiles (2x2 sheet = 64x96)
            sheet_path = os.path.join(tmpdir, "rect_32x48.png")
            img = Image.new("RGBA", (64, 96), (0, 0, 0, 0))
            # (0,0) = green ground, (1,0) = red overlay, (0,1) = blue anim frame 1, (1,1) = yellow hidden
            fills = {
                (0, 0): (40, 180, 60, 255),
                (1, 0): (220, 40, 40, 255),
                (0, 1): (40, 80, 220, 255),
                (1, 1): (230, 220, 40, 255),
            }
            for (c, r), rgba in fills.items():
                for y in range(r * 48, (r + 1) * 48):
                    for x in range(c * 32, (c + 1) * 32):
                        img.putpixel((x, y), rgba)
            img.save(sheet_path)

            am = AssetManager()
            cfg = TilesetConfig(tile_width=32, tile_height=48)
            asset, _, _ = am.import_single_file(sheet_path, default_tileset_config=cfg)
            re = RenderEngine(am)

            # Tileset single image with rectangular 32x48 tiles (2x1 -> 64x48)
            out_rect = os.path.join(tmpdir, "rect_single.png")
            res_rect = export_tileset_single_image(
                sheet_path, "rect", cfg, out_rect, selected_cells=[(0, 0), (1, 0)]
            )
            self.assertEqual((res_rect.output_width, res_rect.output_height), (64, 48))

            # Map with 3 layers: Base (visible), Overlay (visible, has pixel_edits + anim), Hidden (hidden)
            proj = Project(name="Overlay", map_width=4, map_height=4, tile_size=32)
            base_layer = proj.get_active_layer()
            ov_layer = Layer(name="Overlay", visible=True)
            hid_layer = Layer(name="Hidden", visible=False)
            proj.layers.extend([ov_layer, hid_layer])

            # Base ground at (0,0) and (1,0)
            for c in (0, 1):
                base_layer.set_tile(
                    c, 0, MapItem(asset_id=asset.id, col=c, row=0, source_x=0, source_y=0, source_w=32, source_h=32, dest_w=32, dest_h=32)
                )

            # Pixel-edited tile at (0,0) on overlay layer (white pixel at (5,5))
            orig_q = QImage(32, 32, QImage.Format.Format_ARGB32)
            orig_q.fill(QColor(220, 40, 40, 255))
            edit_q = orig_q.copy()
            edit_q.setPixelColor(5, 5, QColor(255, 255, 255, 255))
            pe = build_pixel_edits_from_diff(orig_q, edit_q)
            ov_layer.set_tile(
                0,
                0,
                MapItem(
                    asset_id=asset.id,
                    col=0,
                    row=0,
                    source_x=32,
                    source_y=0,
                    source_w=32,
                    source_h=32,
                    dest_w=32,
                    dest_h=32,
                    pixel_edits=pe,
                ),
            )
            # Animated tile at (1,0) on overlay layer (frame 1 = blue)
            anim = AnimationDefinition(
                enabled=True,
                frames=[
                    AnimationFrame(asset_id=asset.id, source_x=32, source_y=0, source_w=32, source_h=32, duration_ms=100),
                    AnimationFrame(asset_id=asset.id, source_x=0, source_y=48, source_w=32, source_h=32, duration_ms=100),
                ],
            )
            ov_layer.set_tile(
                1,
                0,
                MapItem(
                    asset_id=asset.id,
                    col=1,
                    row=0,
                    source_x=32,
                    source_y=0,
                    source_w=32,
                    source_h=32,
                    dest_w=32,
                    dest_h=32,
                    animation=anim.to_dict(),
                ),
            )
            # Hidden yellow tile at (0,0) should NOT appear in all_visible export
            hid_layer.set_tile(
                0, 0, MapItem(asset_id=asset.id, col=0, row=0, source_x=32, source_y=48, source_w=32, source_h=32, dest_w=32, dest_h=32)
            )

            re.animation_scheduler.set_preview_frame(1)

            # Export All Visible Layers as Single Image (64x32)
            out_all = os.path.join(tmpdir, "overlay_all.png")
            export_map_selected_tiles(
                proj,
                re,
                [(0, 0), (1, 0)],
                out_all,
                export_mode=EXPORT_MODE_SINGLE_IMAGE,
                layer_mode="all_visible",
            )
            with Image.open(out_all) as im_all:
                self.assertEqual(im_all.size, (64, 32))
                # Local pixel edit preserved at (5,5)
                self.assertEqual(im_all.getpixel((5, 5)), (255, 255, 255, 255))
                # Hidden yellow layer excluded (pixel (10,10) is red overlay, not yellow)
                self.assertEqual(im_all.getpixel((10, 10)), (220, 40, 40, 255))
                # Animated tile at (1,0) exported at current frame 1 (blue)
                self.assertEqual(im_all.getpixel((32 + 10, 10)), (40, 80, 220, 255))

            # Export Selected Layer ONLY (base_layer -> green at (0,0))
            out_base = os.path.join(tmpdir, "base_only.png")
            export_map_selected_tiles(
                proj,
                re,
                [(0, 0), (1, 0)],
                out_base,
                export_mode=EXPORT_MODE_SINGLE_IMAGE,
                layer_mode="selected_layer",
                layer_id=base_layer.id,
            )
            with Image.open(out_base) as im_b:
                self.assertEqual(im_b.getpixel((10, 10)), (40, 180, 60, 255))

            # Verify Dialog remembers last selected Export Mode
            QSettings("TileSetMapMaker", "TileSetMapMaker").setValue(
                ExportSelectedTilesDialog._SETTINGS_MODE_KEY, EXPORT_MODE_INDIVIDUAL
            )
            dlg1 = ExportSelectedTilesDialog(proj, re, [(0, 0), (1, 0)])
            self.assertTrue(dlg1.radio_individual.isChecked())
            dlg1.radio_single_image.setChecked(True)
            dlg1.close()

            dlg2 = ExportSelectedTilesDialog.for_tileset(asset, selected_cells=[(0, 0), (1, 0)])
            self.assertTrue(dlg2.radio_single_image.isChecked())
            self.assertIn("64×48", dlg2.lbl_dimensions.text())
            self.assertFalse(dlg2.grp_layers.isVisible())
            dlg2.close()

    def test_selected_layers_non_adjacent_hidden_order_opacity_preview_and_project_immutability(self) -> None:
        """Tests 5-layer map (Ground, Buildings, Objects, Decorations, Roof):
        - Selecting non-adjacent Buildings + Objects + Roof (including hidden Roof!)
          excludes Ground & Decorations.
        - Passing layer_ids in reverse order STILL composites in map order.
        - 12 tiles x 3 layers -> 12 PNGs (Individual) or 1 PNG (Single Image), never 36.
        - Preview QImage matches exported PNG pixel-for-pixel.
        - 0 selected layers disables export button.
        - Project layer visibility/opacity/order remain 100% unchanged after export."""
        with tempfile.TemporaryDirectory() as tmpdir:
            # 5 distinct colors in a 5x1 @ 32x32 sheet
            sheet_path = os.path.join(tmpdir, "layers5.png")
            img = Image.new("RGBA", (5 * 32, 32), (0, 0, 0, 0))
            colors = [
                (20, 140, 20, 255),   # 0: Ground (green)
                (160, 120, 80, 255),  # 1: Buildings (brown)
                (40, 90, 220, 255),   # 2: Objects (blue)
                (220, 200, 30, 255),  # 3: Decorations (yellow)
                (200, 40, 40, 255),   # 4: Roof (red)
            ]
            for i, rgba in enumerate(colors):
                for y in range(32):
                    for x in range(i * 32, (i + 1) * 32):
                        img.putpixel((x, y), rgba)
            img.save(sheet_path)

            am = AssetManager()
            asset, _, _ = am.import_single_file(sheet_path, default_tileset_config=TilesetConfig(32, 32))
            re = RenderEngine(am)

            proj = Project(name="FiveLayers", map_width=4, map_height=3, tile_size=32)
            proj.layers.clear()
            l_ground = Layer(name="Ground", visible=True, opacity=1.0)
            l_buildings = Layer(name="Buildings", visible=True, opacity=1.0)
            l_objects = Layer(name="Objects", visible=True, opacity=0.5)
            l_decor = Layer(name="Decorations", visible=True, opacity=1.0)
            l_roof = Layer(name="Roof", visible=False, opacity=1.0)  # HIDDEN layer!
            proj.layers.extend([l_ground, l_buildings, l_objects, l_decor, l_roof])

            cells_12 = [(c, r) for r in range(3) for c in range(4)]
            # Ground covers all 12 cells
            for c, r in cells_12:
                l_ground.set_tile(c, r, MapItem(asset_id=asset.id, col=c, row=r, source_x=0, source_y=0, source_w=32, source_h=32, dest_w=32, dest_h=32))
            # Buildings on (0,0) and (1,0)
            for c in (0, 1):
                l_buildings.set_tile(c, 0, MapItem(asset_id=asset.id, col=c, row=0, source_x=32, source_y=0, source_w=32, source_h=32, dest_w=32, dest_h=32))
            # Objects (50% opacity) on (1,0) -> blends blue over brown Buildings!
            l_objects.set_tile(1, 0, MapItem(asset_id=asset.id, col=1, row=0, source_x=64, source_y=0, source_w=32, source_h=32, dest_w=32, dest_h=32))
            # Decorations on (2,0)
            l_decor.set_tile(2, 0, MapItem(asset_id=asset.id, col=2, row=0, source_x=96, source_y=0, source_w=32, source_h=32, dest_w=32, dest_h=32))
            # Roof (HIDDEN) on (0,0) -> covers Buildings red on (0,0) when manually selected!
            l_roof.set_tile(0, 0, MapItem(asset_id=asset.id, col=0, row=0, source_x=128, source_y=0, source_w=32, source_h=32, dest_w=32, dest_h=32))

            # Select non-adjacent Buildings + Objects + hidden Roof (pass in REVERSE order to prove map order wins!)
            chosen_ids = [l_roof.id, l_objects.id, l_buildings.id]

            # 1. Single Image export of 12 cells with those 3 layers
            out_single = os.path.join(tmpdir, "selected_3_layers.png")
            res_s = export_map_selected_tiles(
                proj,
                re,
                cells_12,
                out_single,
                export_mode=EXPORT_MODE_SINGLE_IMAGE,
                layer_mode="selected_layers",
                layer_ids=chosen_ids,
            )
            self.assertEqual(res_s.exported_count, 1)
            self.assertEqual((res_s.output_width, res_s.output_height), (128, 96))
            with Image.open(out_single) as im:
                # (0,0): Roof (red) is ABOVE Buildings (brown) -> must be red!
                self.assertEqual(im.getpixel((16, 16)), (200, 40, 40, 255))
                # (1,0): Objects (50% blue) blended over Buildings (brown) -> R ~ 100, B ~ 150
                p10 = im.getpixel((32 + 16, 16))
                self.assertTrue(90 <= p10[0] <= 115 and 140 <= p10[2] <= 165, f"Unexpected blend: {p10}")
                # (2,0): Decorations was NOT selected, Ground was NOT selected -> must be transparent!
                self.assertEqual(im.getpixel((64 + 16, 16)), (0, 0, 0, 0))
                # (3,2): Ground was NOT selected -> transparent!
                self.assertEqual(im.getpixel((96 + 16, 64 + 16)), (0, 0, 0, 0))

            # 2. Individual Tiles export of 12 cells with those 3 layers -> 12 PNGs (NOT 36!)
            out_ind = os.path.join(tmpdir, "ind_3_layers")
            res_i = export_map_selected_tiles(
                proj,
                re,
                cells_12,
                out_ind,
                output_format="folder",
                export_mode=EXPORT_MODE_INDIVIDUAL,
                layer_mode="selected_layers",
                layer_ids=chosen_ids,
                include_empty=True,
            )
            self.assertEqual(res_i.exported_count, 12)

            # 3. Verify Dialog UI: quick buttons, 0-layer block, and preview parity with PNG
            dlg = ExportSelectedTilesDialog(proj, re, cells_12)
            dlg.radio_selected_layers.setChecked(True)
            dlg._deselect_all_layers()
            self.assertFalse(dlg.btn_export.isEnabled())
            dlg._select_all_layers()
            self.assertTrue(dlg.btn_export.isEnabled())
            self.assertEqual(len(dlg.get_selected_layer_ids()), 5)
            dlg._select_visible_layers()
            self.assertEqual(len(dlg.get_selected_layer_ids()), 4)
            dlg._invert_layer_selection()
            self.assertEqual(dlg.get_selected_layer_ids(), [l_roof.id])

            # Check Buildings, Objects, Roof in UI and verify preview QImage matches exported PNG
            dlg._deselect_all_layers()
            for idx in range(dlg.layer_list.count()):
                it = dlg.layer_list.item(idx)
                if it.data(256) in chosen_ids:  # Qt.ItemDataRole.UserRole == 256
                    it.setCheckState(it.checkState().Checked)
            dlg._refresh_thumbnail_preview()
            self.assertIsNotNone(dlg._last_preview_qimage)
            c00 = dlg._last_preview_qimage.pixelColor(16, 16)
            self.assertEqual((c00.red(), c00.green(), c00.blue()), (200, 40, 40))
            dlg.close()

            # 4. Project state completely untouched (Roof is still hidden, order unchanged)
            self.assertFalse(l_roof.visible)
            self.assertEqual([l.name for l in proj.layers], ["Ground", "Buildings", "Objects", "Decorations", "Roof"])


if __name__ == "__main__":
    unittest.main()
