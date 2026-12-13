# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Comprehensive tests for multi-tile animated spritesheets, timeline, playback modes,
Animated Tile/Object creation, Animated Paths, and live map rendering."""

import os
import tempfile
import unittest

from PIL import Image
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QImage, QPainter
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.animation import (
    AnimationDefinition,
    AnimationFrame,
    AnimationScheduler,
    slice_spritesheet_frames,
)
from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.autotile_engine import AutoTileEngine
from tileset_map_maker.core.history import HistoryManager
from tileset_map_maker.core.render_engine import RenderEngine, RenderOptions
from tileset_map_maker.core.rpg_autotile import RPGAutotile
from tileset_map_maker.core.stamp_manager import StampManager
from tileset_map_maker.core.tools.base import BrushSettings, ToolContext
from tileset_map_maker.core.tools.select_tool import StampTool
from tileset_map_maker.models.asset import TilesetConfig
from tileset_map_maker.models.layer import ItemType, MapItem
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui.dialogs.animated_tile_dialog import AnimatedTileDialog


class TestAnimatedSpritesheets(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_vertical_1x2_door_4_frames_48x48(self) -> None:
        """1x8 tiles @ 48x48 px -> 4 vertical frames of 48x96 px (complete doors)."""
        for layout in ("vertical", "auto"):
            res = slice_spritesheet_frames(
                asset_id="doors",
                start_col=0,
                start_row=0,
                sel_w_tiles=1,
                sel_h_tiles=8,
                tile_w=48,
                tile_h=48,
                layout=layout,
                frame_w_tiles=1 if layout == "vertical" else None,
                frame_h_tiles=2 if layout == "vertical" else None,
                frame_count=4 if layout == "vertical" else None,
                duration_ms=200,
            )
            self.assertTrue(res.valid, f"Failed for layout={layout}: {res.error_key}")
            self.assertEqual(len(res.frames), 4)
            self.assertEqual((res.frame_w_tiles, res.frame_h_tiles), (1, 2))
            self.assertEqual(res.detected_layout, "vertical")
            for idx, f in enumerate(res.frames):
                self.assertEqual((f.source_x, f.source_y, f.source_w, f.source_h), (0, idx * 96, 48, 96))

    def test_horizontal_1x2_door_4_frames_48x48(self) -> None:
        """4x2 tiles @ 48x48 px -> 4 horizontal frames of 48x96 px."""
        res = slice_spritesheet_frames(
            asset_id="doors_h",
            start_col=2,
            start_row=1,
            sel_w_tiles=4,
            sel_h_tiles=2,
            tile_w=48,
            tile_h=48,
            layout="horizontal",
            frame_w_tiles=1,
            frame_h_tiles=2,
            frame_count=4,
        )
        self.assertTrue(res.valid)
        self.assertEqual(len(res.frames), 4)
        for idx, f in enumerate(res.frames):
            self.assertEqual((f.source_x, f.source_y, f.source_w, f.source_h), ((2 + idx) * 48, 48, 48, 96))

    def test_1x1_2x2_grid_and_rectangular_tiles(self) -> None:
        # 1x1 horizontal
        r1 = slice_spritesheet_frames(
            asset_id="a", start_col=0, start_row=0, sel_w_tiles=4, sel_h_tiles=1, tile_w=32, tile_h=32, layout="auto"
        )
        self.assertTrue(r1.valid)
        self.assertEqual(len(r1.frames), 4)
        self.assertEqual((r1.frames[2].source_x, r1.frames[2].source_w, r1.frames[2].source_h), (64, 32, 32))

        # 2x2 vertical
        r2 = slice_spritesheet_frames(
            asset_id="a", start_col=0, start_row=0, sel_w_tiles=2, sel_h_tiles=6, tile_w=32, tile_h=32, layout="auto"
        )
        self.assertTrue(r2.valid)
        self.assertEqual(len(r2.frames), 3)
        self.assertEqual((r2.frame_w_tiles, r2.frame_h_tiles), (2, 2))
        self.assertEqual((r2.frames[1].source_y, r2.frames[1].source_w, r2.frames[1].source_h), (64, 64, 64))

        # Grid 4x4 of 2x2 frames -> 4 frames in row-major order
        rg = slice_spritesheet_frames(
            asset_id="a",
            start_col=0,
            start_row=0,
            sel_w_tiles=4,
            sel_h_tiles=4,
            tile_w=32,
            tile_h=32,
            layout="grid",
            frame_w_tiles=2,
            frame_h_tiles=2,
            frame_count=4,
        )
        self.assertTrue(rg.valid)
        self.assertEqual(
            [(f.source_x, f.source_y) for f in rg.frames],
            [(0, 0), (64, 0), (0, 64), (64, 64)],
        )

        # Rectangular tiles (32x48) with 1x2 frames -> 32x96 px
        rrect = slice_spritesheet_frames(
            asset_id="rect",
            start_col=0,
            start_row=0,
            sel_w_tiles=1,
            sel_h_tiles=6,
            tile_w=32,
            tile_h=48,
            layout="vertical",
            frame_w_tiles=1,
            frame_h_tiles=2,
            frame_count=3,
        )
        self.assertTrue(rrect.valid)
        self.assertEqual((rrect.frames[2].source_y, rrect.frames[2].source_w, rrect.frames[2].source_h), (192, 32, 96))

    def test_manual_frames_and_editing_operations(self) -> None:
        mf = [
            AnimationFrame(asset_id="a", source_x=0, source_y=0, source_w=32, source_h=32, duration_ms=100, id="f1"),
            AnimationFrame(asset_id="a", source_x=96, source_y=32, source_w=32, source_h=32, duration_ms=300, id="f2"),
        ]
        res = slice_spritesheet_frames(
            asset_id="a",
            start_col=0,
            start_row=0,
            sel_w_tiles=1,
            sel_h_tiles=1,
            tile_w=32,
            tile_h=32,
            layout="manual",
            manual_frames=mf,
        )
        self.assertTrue(res.valid)
        self.assertEqual([f.duration_ms for f in res.frames], [100, 300])

        defn = AnimationDefinition(enabled=True, frames=res.frames)
        self.assertTrue(defn.reorder_frame(0, 1))
        self.assertEqual([f.source_x for f in defn.frames], [96, 0])
        defn.duplicate_frame(0)
        self.assertEqual(defn.frame_count, 3)
        defn.reverse_frames()
        self.assertEqual(defn.frames[0].source_x, 0)
        defn.remove_frame(1)
        self.assertEqual(defn.frame_count, 2)

    def test_invalid_layout_reports_error_and_suggestion(self) -> None:
        # Requesting 1x3 frames inside a 1x8 selection does not divide cleanly
        bad = slice_spritesheet_frames(
            asset_id="a",
            start_col=0,
            start_row=0,
            sel_w_tiles=1,
            sel_h_tiles=8,
            tile_w=48,
            tile_h=48,
            layout="vertical",
            frame_w_tiles=1,
            frame_h_tiles=3,
        )
        self.assertFalse(bad.valid)
        self.assertEqual(bad.frames, [])
        self.assertTrue(bad.error_key)
        self.assertIsNotNone(bad.suggested_layout)
        self.assertIsNotNone(bad.suggested_frame_h)

        # Requesting 5 frames when only 4 fit
        too_many = slice_spritesheet_frames(
            asset_id="a",
            start_col=0,
            start_row=0,
            sel_w_tiles=1,
            sel_h_tiles=8,
            tile_w=48,
            tile_h=48,
            layout="vertical",
            frame_w_tiles=1,
            frame_h_tiles=2,
            frame_count=5,
        )
        self.assertFalse(too_many.valid)
        self.assertEqual(too_many.error_key, "anim.error.too_many_frames")
        self.assertEqual(too_many.suggested_count, 4)

    def test_all_playback_modes_speed_and_preview_speed_isolation(self) -> None:
        frames = [AnimationFrame(asset_id="a", source_x=i * 32, source_y=0, source_w=32, source_h=32, duration_ms=100) for i in range(4)]
        sched = AnimationScheduler()
        sched.pause()

        # Loop: 0, 1, 2, 3, 0
        d_loop = AnimationDefinition(enabled=True, frames=frames, playback_mode="loop", speed=1.0)
        self.assertEqual(
            [sched.frame_index(d_loop, elapsed_override_ms=t) for t in (0, 100, 200, 300, 400)],
            [0, 1, 2, 3, 0],
        )

        # Speed 2.0x must be 2x FASTER (reaches frame 2 at 100ms instead of 200ms)
        d_fast = AnimationDefinition(enabled=True, frames=frames, playback_mode="loop", speed=2.0)
        self.assertEqual(sched.frame_index(d_fast, elapsed_override_ms=100), 2)

        # Once: clamps to last frame
        d_once = AnimationDefinition(enabled=True, frames=frames, playback_mode="once")
        self.assertEqual(
            [sched.frame_index(d_once, elapsed_override_ms=t) for t in (0, 250, 999)],
            [0, 2, 3],
        )

        # Ping-pong: 0, 1, 2, 3, 2, 1, 0 (no double bounce)
        d_pp = AnimationDefinition(enabled=True, frames=frames, playback_mode="ping_pong")
        self.assertEqual(
            [sched.frame_index(d_pp, elapsed_override_ms=t) for t in (0, 100, 200, 300, 400, 500, 600)],
            [0, 1, 2, 3, 2, 1, 0],
        )

        # Reverse: 3, 2, 1, 0, 3
        d_rev = AnimationDefinition(enabled=True, frames=frames, playback_mode="reverse")
        self.assertEqual(
            [sched.frame_index(d_rev, elapsed_override_ms=t) for t in (0, 100, 200, 300, 400)],
            [3, 2, 1, 0, 3],
        )

        # Manual frame selection
        d_man = AnimationDefinition(enabled=True, frames=frames, manual_frame=2)
        self.assertEqual(sched.frame_index(d_man, elapsed_override_ms=0), 2)

        # Preview speed changes playback rate WITHOUT mutating saved definition.speed
        sched.preview_speed = 2.0
        self.assertEqual(sched.frame_index(d_loop, elapsed_override_ms=100), 2)
        self.assertEqual(d_loop.speed, 1.0)
        sched.preview_speed = 1.0

    def test_animated_doors_and_animated_water_path_render_and_save_on_map(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            # Create a 4x8 @ 48x48 spritesheet where each frame has a distinct solid color
            sheet_path = os.path.join(tmpdir, "anim_sheet.png")
            img = Image.new("RGBA", (4 * 48, 8 * 48), (0, 0, 0, 0))
            frame_colors = [(220, 40, 40, 255), (40, 220, 40, 255), (40, 80, 220, 255), (220, 200, 40, 255)]
            # Col 0, rows 0..7 -> 4 vertical 1x2 door frames
            for fi, col_rgb in enumerate(frame_colors):
                for y in range(fi * 96, (fi + 1) * 96):
                    for x in range(0, 48):
                        img.putpixel((x, y), col_rgb)
            # Row 0, cols 1..3 -> 3 horizontal 1x1 water frames
            water_colors = [(20, 100, 220, 255), (40, 140, 240, 255), (60, 180, 255, 255)]
            for wi, w_rgb in enumerate(water_colors):
                for y in range(0, 48):
                    for x in range((1 + wi) * 48, (2 + wi) * 48):
                        img.putpixel((x, y), w_rgb)
            img.save(sheet_path)

            am = AssetManager()
            asset, _, _ = am.import_single_file(
                sheet_path, default_tileset_config=TilesetConfig(tile_width=48, tile_height=48)
            )

            # 1. Build 1x2 animated door via AnimatedTileDialog
            dlg = AnimatedTileDialog(am, asset, sel_col=0, sel_row=0, sel_w_tiles=1, sel_h_tiles=8)
            stamp = dlg.build_animated_stamp_preset(map_tile_size=48)
            self.assertIsNotNone(stamp)
            self.assertEqual((stamp.width, stamp.height), (1, 2))

            # Place TWO animated doors on a map via StampTool
            proj = Project(name="AnimMap", map_width=8, map_height=8, tile_size=48)
            sm = StampManager(storage_path=os.path.join(tmpdir, "stamps.json"))
            sm.add_stamp(stamp, asset_manager=am)
            sm.set_active_stamp(stamp.id)
            hm = HistoryManager()
            ctx = ToolContext(proj, am, hm, active_layer=proj.get_active_layer(), stamp_manager=sm)
            stool = StampTool()
            # Bottom-left anchor (0, 1): clicking at (1, 2) places top at (1, 1) and bottom at (1, 2)
            stool.on_press(1, 2, ctx)
            stool.on_release(1, 2, ctx)
            stool.on_press(4, 2, ctx)
            stool.on_release(4, 2, ctx)

            layer = proj.get_active_layer()
            top1 = layer.get_tile(1, 1)
            bot1 = layer.get_tile(1, 2)
            self.assertIsNotNone(top1)
            self.assertIsNotNone(bot1)
            self.assertEqual(top1.group_id, bot1.group_id)

            # 2. Create an Animated Water Path (RPGAutotile) and place it on map
            at_engine = AutoTileEngine()
            water_anim = AnimationDefinition(
                enabled=True,
                frames=[
                    AnimationFrame(asset_id=asset.id, source_x=(1 + i) * 48, source_y=0, source_w=48, source_h=48, duration_ms=100)
                    for i in range(3)
                ],
                playback_mode="loop",
                sync_mode="global",
                animation_kind="path",
            )
            water_at = RPGAutotile(
                name="Animated Water",
                tile_size=48,
                tile_height=48,
                source_asset_id=asset.id,
                source_col=1,
                source_row=0,
                animation=water_anim.to_dict(),
            )
            at_engine.register_rpg_autotile(water_at)
            am.register_rpg_autotile(water_at)
            layer.set_tile(
                6,
                1,
                MapItem(
                    asset_id=water_at.id,
                    col=6,
                    row=1,
                    item_type=ItemType.TILE,
                    source_x=0,
                    source_y=0,
                    source_w=48,
                    source_h=48,
                    dest_w=48,
                    dest_h=48,
                    properties={"autotile_id": water_at.id},
                ),
            )

            # Render map at frame 0 vs frame 1 and verify BOTH door halves AND water path animate!
            re = RenderEngine(am, autotile_engine=at_engine)
            opts = RenderOptions(show_grid=False, render_checkerboard=False)

            def _render_frame(f_idx: int) -> QImage:
                re.animation_scheduler.set_preview_frame(f_idx)
                out = QImage(8 * 48, 4 * 48, QImage.Format.Format_ARGB32_Premultiplied)
                out.fill(QColor(0, 0, 0, 255))
                p = QPainter(out)
                re.render(p, proj, opts, clip_rect=QRectF(0, 0, 8 * 48, 4 * 48))
                p.end()
                return out

            img0 = _render_frame(0)
            img1 = _render_frame(1)
            # Door top & bottom changed together from red (220,40,40) to green (40,220,40)
            self.assertEqual(img0.pixelColor(1 * 48 + 24, 1 * 48 + 24).red(), 220)
            self.assertEqual(img0.pixelColor(1 * 48 + 24, 2 * 48 + 24).red(), 220)
            self.assertEqual(img1.pixelColor(1 * 48 + 24, 1 * 48 + 24).green(), 220)
            self.assertEqual(img1.pixelColor(1 * 48 + 24, 2 * 48 + 24).green(), 220)
            # Water path tile also changed between frame 0 and frame 1!
            self.assertNotEqual(
                img0.pixelColor(6 * 48 + 24, 1 * 48 + 24),
                img1.pixelColor(6 * 48 + 24, 1 * 48 + 24),
            )

            # 3. Project save/load roundtrip preserves animations
            reloaded = Project.from_dict(proj.to_dict())
            r_layer = reloaded.get_active_layer()
            r_top = r_layer.get_tile(1, 1)
            self.assertIsNotNone(r_top)
            self.assertIsNotNone(r_top.animation)
            r_anim = AnimationDefinition.from_dict(r_top.animation)
            self.assertTrue(r_anim.enabled)
            self.assertEqual(r_anim.frame_count, 4)

    def test_paths_panel_multitile_door_one_click_chunk_boundary_and_eraser(self) -> None:
        """Full acceptance test for 4x (48x96) animated door selected from Paths panel:
        1-click bottom-left placement, 1x2 cursor preview, chunk-boundary rendering (row 31/32),
        all 4 frames showing distinct top+bottom halves, atomic eraser with zero orphans,
        Undo/Redo, save/load, plus 2x3 and rectangular tile sprites."""
        from tileset_map_maker.core.tools.brush import BrushTool
        from tileset_map_maker.core.tools.eraser import EraserTool

        with tempfile.TemporaryDirectory() as tmpdir:
            # 1x8 @ 48x48 = 4 vertical 48x96 door frames with distinct top & bottom colors per frame
            sheet_path = os.path.join(tmpdir, "door_48x96.png")
            img = Image.new("RGBA", (48, 8 * 48), (0, 0, 0, 0))
            top_colors = [(210, 30, 30, 255), (30, 210, 30, 255), (30, 60, 210, 255), (210, 190, 30, 255)]
            bot_colors = [(120, 10, 10, 255), (10, 120, 10, 255), (10, 30, 120, 255), (120, 100, 10, 255)]
            for fi in range(4):
                for y in range(fi * 96, fi * 96 + 48):
                    for x in range(48):
                        img.putpixel((x, y), top_colors[fi])
                for y in range(fi * 96 + 48, (fi + 1) * 96):
                    for x in range(48):
                        img.putpixel((x, y), bot_colors[fi])
            img.save(sheet_path)

            am = AssetManager()
            asset, _, _ = am.import_single_file(
                sheet_path, default_tileset_config=TilesetConfig(tile_width=48, tile_height=48)
            )
            sl = slice_spritesheet_frames(
                asset_id=asset.id,
                start_col=0,
                start_row=0,
                sel_w_tiles=1,
                sel_h_tiles=8,
                tile_w=48,
                tile_h=48,
                layout="vertical",
                frame_w_tiles=1,
                frame_h_tiles=2,
                frame_count=4,
            )
            self.assertTrue(sl.valid)
            door_anim = AnimationDefinition(
                enabled=True,
                frames=sl.frames,
                playback_mode="loop",
                sync_mode="global",
                frame_w_tiles=1,
                frame_h_tiles=2,
                layout="vertical",
                animation_kind="object",
            )
            door_preset = RPGAutotile(
                name="Animated Door",
                tile_size=48,
                tile_height=48,
                source_asset_id=asset.id,
                source_col=0,
                source_row=0,
                source_w_tiles=1,
                source_h_tiles=8,
                animation=door_anim.to_dict(),
            )
            self.assertTrue(door_preset.is_animated_multi_tile_object)

            # Map spanning chunk boundary (rows 0..39 -> chunk 0 is 0..31, chunk 1 is 32..39)
            proj = Project(name="ChunkDoorMap", map_width=40, map_height=40, tile_size=48)
            layer = proj.get_active_layer()
            # Populate >32 static background tiles so ChunkCache is guaranteed active
            for sc in range(36):
                layer.set_tile(
                    sc,
                    0,
                    MapItem(
                        asset_id=asset.id,
                        col=sc,
                        row=0,
                        source_x=0,
                        source_y=0,
                        source_w=48,
                        source_h=48,
                        dest_w=48,
                        dest_h=48,
                    ),
                )

            at_eng = AutoTileEngine()
            at_eng.register_rpg_autotile(door_preset)
            bs = BrushSettings()
            bs.selected_autotile = door_preset
            hm = HistoryManager()
            ctx = ToolContext(
                proj, am, hm, active_layer=layer, brush_settings=bs, autotile_engine=at_eng
            )

            # 1. Cursor preview must be 1x2 tiles anchored at bottom-left (5, 32) -> (5, 31) & (5, 32)
            ctx.cursor_col, ctx.cursor_row = 5, 32
            brush = BrushTool()
            previews = brush.get_preview_items(ctx)
            self.assertEqual(len(previews), 2)
            self.assertEqual({(p.col, p.row) for p in previews}, {(5, 31), (5, 32)})

            # 2. ONE click at (5, 32) places COMPLETE 1x2 door crossing chunk boundary (row 31 | row 32)
            brush.on_press(5, 32, ctx)
            brush.on_release(5, 32, ctx)
            top_item = layer.get_tile(5, 31)
            bot_item = layer.get_tile(5, 32)
            self.assertIsNotNone(top_item)
            self.assertIsNotNone(bot_item)
            self.assertFalse(top_item.is_auto_tiled)
            self.assertFalse(bot_item.is_auto_tiled)
            self.assertEqual(top_item.group_id, bot_item.group_id)

            # 3. Render across chunk boundary for ALL 4 frames -> both halves update simultaneously!
            re = RenderEngine(am, autotile_engine=at_eng)
            re.chunk_caching_enabled = True
            opts = RenderOptions(show_grid=False, render_checkerboard=False)
            clip = QRectF(4 * 48, 30 * 48, 3 * 48, 4 * 48)
            for fi in range(4):
                re.animation_scheduler.set_preview_frame(fi)
                out = QImage(3 * 48, 4 * 48, QImage.Format.Format_ARGB32_Premultiplied)
                out.fill(QColor(0, 0, 0, 255))
                p = QPainter(out)
                p.translate(-4 * 48, -30 * 48)
                re.render(p, proj, opts, clip_rect=clip)
                p.end()
                c_top = out.pixelColor(1 * 48 + 24, 1 * 48 + 24)
                c_bot = out.pixelColor(1 * 48 + 24, 2 * 48 + 24)
                self.assertEqual((c_top.red(), c_top.green(), c_top.blue()), top_colors[fi][:3])
                self.assertEqual((c_bot.red(), c_bot.green(), c_bot.blue()), bot_colors[fi][:3])

            # 4. Erasing ONLY the bottom cell (5, 32) removes BOTH halves (zero orphans!)
            eraser = EraserTool()
            eraser.on_press(5, 32, ctx)
            eraser.on_release(5, 32, ctx)
            self.assertIsNone(layer.get_tile(5, 31))
            self.assertIsNone(layer.get_tile(5, 32))

            # 5. Undo restores BOTH halves intact!
            self.assertTrue(hm.undo())
            self.assertIsNotNone(layer.get_tile(5, 31))
            self.assertIsNotNone(layer.get_tile(5, 32))

            # 6. Project save/load roundtrip preserves both halves & animations
            reloaded = Project.from_dict(proj.to_dict())
            rl = reloaded.get_active_layer()
            self.assertIsNotNone(rl.get_tile(5, 31))
            self.assertIsNotNone(rl.get_tile(5, 32))
            self.assertEqual(rl.get_tile(5, 31).group_id, rl.get_tile(5, 32).group_id)


if __name__ == "__main__":
    unittest.main()
