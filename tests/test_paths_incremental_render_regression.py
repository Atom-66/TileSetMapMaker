# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
import shutil
import tempfile
import unittest

from PIL import Image
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QImage, QPainter
from PyQt6.QtWidgets import QApplication

from tileset_map_maker.core.asset_manager import AssetManager
from tileset_map_maker.core.autotile_engine import AutoTileEngine, RPGAutotile
from tileset_map_maker.core.history import HistoryManager, TileBatchCommand
from tileset_map_maker.core.project_io import ProjectIO
from tileset_map_maker.core.render_engine import RenderEngine, RenderOptions
from tileset_map_maker.models.asset import AssetType, TilesetConfig
from tileset_map_maker.models.project import Project
from tileset_map_maker.ui.map_canvas import MapCanvas

_APP = QApplication.instance() or QApplication([])


def _make_distinct_vx_tileset(path: str, ts: int = 32) -> None:
    """Creates a 2x3 RPG Maker VX autotile sheet with unique border vs interior colors
    so every autotile neighbor mask produces a visually distinct rendered tile."""
    w, h = ts * 2, ts * 3
    img = Image.new("RGBA", (w, h), (30, 120, 40, 255))
    px = img.load()
    # Distinct bright stone border around the 2x2 floor block (rows 1..2)
    b = max(2, ts // 6)
    for y in range(ts, h):
        for x in range(w):
            if y < ts + b or y >= h - b or x < b or x >= w - b:
                px[x, y] = (230, 210, 140, 255)
            else:
                px[x, y] = (50, 55, 65, 255)
    # Distinct inner-corner markers in top-right (col 1, row 0)
    for y in range(0, ts):
        for x in range(ts, w):
            px[x, y] = (210, 90, 90, 255)
    img.save(path, "PNG")


def _qimg_bytes(qimg: QImage) -> bytes:
    rgba = qimg.convertToFormat(QImage.Format.Format_RGBA8888)
    ptr = rgba.bits()
    ptr.setsize(rgba.sizeInBytes())
    return bytes(ptr)


def _render_region(engine: RenderEngine, project: Project, clip: QRectF) -> bytes:
    img = QImage(int(clip.width()), int(clip.height()), QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(0)
    p = QPainter(img)
    p.translate(-clip.left(), -clip.top())
    opts = RenderOptions(show_grid=False, show_selection=False, render_checkerboard=False, transparent_bg=True)
    engine.render(p, project, opts, clip_rect=clip)
    p.end()
    return _qimg_bytes(img)


class TestPathsIncrementalRenderRegression(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="tmm_paths_inc_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _build_env(self, ts: int = 32):
        sheet = os.path.join(self.tmp, f"vx_{ts}.png")
        _make_distinct_vx_tileset(sheet, ts)
        am = AssetManager()
        asset, _, _ = am.import_single_file(
            sheet,
            force_asset_type=AssetType.TILESET,
            default_tileset_config=TilesetConfig(tile_width=ts, tile_height=ts),
        )
        engine = AutoTileEngine(am)
        auto = RPGAutotile(
            name="Stone Path",
            source_asset_id=asset.id,
            source_col=0,
            source_row=0,
            tile_size=ts,
            generation_mode="rpgmaker_vx",
        )
        auto.rebuild_atlas(am)
        engine.register_rpg_autotile(auto)
        project = Project(name="PathsInc", map_width=40, map_height=40, tile_size=ts)
        project.add_layer("Overlay")
        re_inc = RenderEngine(am, autotile_engine=engine)
        re_ref = RenderEngine(am, autotile_engine=engine)
        re_ref.chunk_caching_enabled = False
        return am, engine, auto, project, re_inc, re_ref

    def test_incremental_paths_paint_cross_chunk_erase_undo_redo_matches_reference(self):
        """Regression: painting/erasing Paths across 16x16 chunk boundaries must update
        ALL modified neighbors in ChunkCache with pixel-exact parity vs full reference render."""
        for ts in (32, 48):
            with self.subTest(tile_size=ts):
                am, auto_eng, auto, proj, re_inc, re_ref = self._build_env(ts)
                layer = proj.layers[0]
                hm = HistoryManager()
                # Viewport straddling the 16x16 chunk boundary (cols 12..20, rows 2..10)
                clip = QRectF(12 * ts, 2 * ts, 8 * ts, 8 * ts)

                # Seed initial render so both chunks (0, 0) and (1, 0) are cached!
                _render_region(re_inc, proj, clip)

                # Paint a path step-by-step across the chunk boundary (col 15 -> 16 -> 17)
                # plus a T-junction and crossroad, rendering incrementally after EVERY stroke!
                stroke_sequence = [
                    [(14, 5)],
                    [(15, 5)],          # neighbor (14,5) must update in-place
                    [(16, 5)],          # crosses 16x16 chunk boundary! (15,5) in chunk(0,0) must update!
                    [(17, 5)],
                    [(16, 4)],          # T-junction at (16,5)
                    [(16, 6)],          # Crossroad at (16,5)
                    [(15, 6)],          # 2x2 corner block across chunk boundary!
                    [(15, 5)],          # Repaint over existing cell
                ]

                for coords in stroke_sequence:
                    changes = auto_eng.apply_rpg_autotile_stroke(layer, coords, auto, proj, am)
                    if changes:
                        hm.push(TileBatchCommand(proj, layer.id, changes))
                    inc_px = _render_region(re_inc, proj, clip)
                    ref_px = _render_region(re_ref, proj, clip)
                    self.assertEqual(
                        inc_px,
                        ref_px,
                        f"Incremental ChunkCache diverged from full reference after painting {coords} (ts={ts})",
                    )

                # Erase the crossroad center (16, 5) — neighbors in BOTH chunks (0,0) & (1,0) must update!
                prev = layer.remove_tile(16, 5)
                erase_changes = {(16, 5): (prev, None)}
                erase_changes.update(auto_eng.update_rpg_neighbors_after_erase(layer, {(16, 5)}, proj))
                hm.push(TileBatchCommand(proj, layer.id, erase_changes))

                self.assertEqual(_render_region(re_inc, proj, clip), _render_region(re_ref, proj, clip))

                # Undo & Redo must remain pixel-exact
                hm.undo()
                self.assertEqual(_render_region(re_inc, proj, clip), _render_region(re_ref, proj, clip))
                hm.redo()
                self.assertEqual(_render_region(re_inc, proj, clip), _render_region(re_ref, proj, clip))

                # Deterministic render: zooming / hovering / re-rendering must NEVER alter tile data or pixels
                before_snapshot = {k: (v.asset_id, v.source_x, v.source_y) for k, v in layer.tiles.items()}
                canvas = MapCanvas(proj, re_inc, am, hm)
                canvas.resize(512, 512)
                canvas.show()
                for z in (1.0, 0.5, 0.25, 1.0):
                    canvas.zoom = z
                    canvas.grab()
                canvas.close()
                after_snapshot = {k: (v.asset_id, v.source_x, v.source_y) for k, v in layer.tiles.items()}
                self.assertEqual(before_snapshot, after_snapshot)
                self.assertEqual(_render_region(re_inc, proj, clip), _render_region(re_ref, proj, clip))

                # Round-trip save & reload portable .tmmap preserves exact rendered path
                tmmap_path = os.path.join(self.tmp, f"path_rt_{ts}.tmmap")
                self.assertTrue(ProjectIO.save_project(proj, am, tmmap_path, autotile_engine=auto_eng))
                am2 = AssetManager()
                auto_eng2 = AutoTileEngine(am2)
                proj2 = ProjectIO.load_project(tmmap_path, am2, autotile_engine=auto_eng2)
                self.assertIsNotNone(proj2)
                re2 = RenderEngine(am2, autotile_engine=auto_eng2)
                self.assertEqual(_render_region(re2, proj2, clip), _render_region(re_ref, proj, clip))


if __name__ == "__main__":
    unittest.main()
