# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
from abc import ABC
from typing import List, Optional, Tuple, Dict, Any, Set
from ..asset_manager import ensure_autotile_registered
from ...models.layer import MapItem, Layer, ItemType
from ...models.project import Project
from ...models.asset import Asset, SelectedSubTile, AssetType, TilesetConfig
from ...models.brush_preset import BrushSettings, transform_composition_cell
from PyQt6.QtGui import QRegion
from PyQt6.QtCore import Qt


class ToolContext:
    """Provides contextual data for active tool execution."""

    def __init__(
        self,
        project: Project,
        asset_manager: Any,
        history_manager: Optional[Any] = None,
        active_layer: Optional[Layer] = None,
        selected_asset: Optional[Any] = None,
        autotile_engine: Optional[Any] = None,
        stamp_manager: Optional[Any] = None,
        set_manager: Optional[Any] = None,
        brush_settings: Optional[BrushSettings] = None,
    ):
        self.project = project
        self.asset_manager = asset_manager
        self.history_manager = history_manager
        self.active_layer = active_layer
        self.selected_asset = selected_asset
        self.autotile_engine = autotile_engine
        self.stamp_manager = stamp_manager
        self.set_manager = set_manager

        self.cursor_col: int = 0
        self.cursor_row: int = 0
        self.cursor_pixel_x: float = 0.0
        self.cursor_pixel_y: float = 0.0

        self.brush_settings = brush_settings if brush_settings is not None else BrushSettings()
        self.clipboard_tiles: Dict[Tuple[int, int], MapItem] = {}
        self.clipboard_region = QRegion()
        self.selection_modifiers = Qt.KeyboardModifier.NoModifier
        self.selection_tool: Optional[Any] = None
        self.selected_object_ids: List[str] = []
        self.selected_cells: Set[Tuple[int, int]] = set()
        self.rotation_step: int = 90
        self.snap_to_grid: bool = False


def tile_dims(project) -> Tuple[int, int]:
    """Returns the active map's (tile_width, tile_height) with square fallback."""
    if project is None:
        return 32, 32
    ts = int(getattr(project, "tile_size", 32) or 32)
    tw = int(getattr(project, "tile_width", ts) or ts)
    th = int(getattr(project, "tile_height", ts) or ts)
    return tw, th


class BaseTool(ABC):
    """Abstract base class for all map editor tools."""

    def __init__(self, name: str, shortcut: str = ""):
        self.name = name
        self.shortcut = shortcut
        self.is_active = False

    def on_press(self, col: int, row: int, context: ToolContext) -> None:
        pass

    def on_drag(self, col: int, row: int, context: ToolContext) -> None:
        pass

    def on_release(self, col: int, row: int, context: ToolContext) -> None:
        pass

    def get_preview_items(self, context: ToolContext) -> List[MapItem]:
        """Returns items to draw as hover/ghost preview."""
        return []

    def cancel(self, context: ToolContext) -> None:
        self.is_active = False

    @staticmethod
    def create_items_from_selection(
        col: int,
        row: int,
        context: ToolContext,
        override_asset: Optional[Any] = None,
        *,
        for_preview: bool = False,
    ) -> List[MapItem]:
        """
        Creates one or more MapItems from selection.
        If a multi-tile block is selected (Tiled-style), returns all tiles
        in the block relative to (col, row), with full composition-level
        mirror and rotation applied.
        """
        bs = context.brush_settings
        if getattr(bs, "selected_autotile", None):
            sel = bs.selected_autotile
        else:
            sel = override_asset if override_asset is not None else context.selected_asset
            if not sel and context.asset_manager:
                sel = context.asset_manager.selected_item
            if not sel:
                if bs.random_variant and bs.variants:
                    sel = bs.pick_variant(None)

        if not sel:
            return []

        rot, fx, fy, jx, jy = bs.get_brush_transform(for_preview=for_preview)

        if getattr(sel, "is_autotile", False) or hasattr(sel, "autotile"):
            autotile = getattr(sel, "autotile", sel)
            ts = getattr(autotile, "tile_size", None) or getattr(context.project, "tile_size", 32)
            th = getattr(autotile, "tile_height", None) or ts
            dest_ts = getattr(context.project, "tile_size", ts)
            dest_th = int(round(dest_ts * (th / float(max(1, ts)))))

            # Multi-tile animated sprite / object (e.g. 1x2 48x96 doors, 2x2 fountains):
            # Place ALL synchronized sub-tile cells in one click anchored at bottom-left (col, row),
            # with NO Wang autotiling corners or neighbor-dependent mutations.
            if getattr(autotile, "is_animated_multi_tile_object", False):
                anim = autotile.get_animated_object_definition()
                if anim is not None and anim.frames:
                    first = anim.frames[0]
                    fw = max(
                        1,
                        int(getattr(anim, "frame_w_tiles", 1)),
                        int(getattr(first, "frame_w_tiles", 1)),
                        int(round(first.source_w / float(max(1, ts)))) if first.source_w > 0 else 1,
                    )
                    fh = max(
                        1,
                        int(getattr(anim, "frame_h_tiles", 1)),
                        int(getattr(first, "frame_h_tiles", 1)),
                        int(round(first.source_h / float(max(1, th)))) if first.source_h > 0 else 1,
                    )
                    # Bottom-left anchor: (col, row) is the bottom-left tile of the fw x fh object
                    origin_col = col
                    origin_row = row - (fh - 1)
                    import uuid as _uuid
                    anim_group_id = (
                        f"anim_preview_{autotile.id}"
                        if for_preview
                        else f"anim_{_uuid.uuid4().hex[:12]}"
                    )
                    items: List[MapItem] = []
                    for dr in range(fh):
                        for dc in range(fw):
                            dest_dc, dest_dr = transform_composition_cell(
                                dc,
                                dr,
                                fw,
                                fh,
                                flip_x=fx,
                                flip_y=fy,
                                rotation=rot,
                            )
                            sub_anim = anim.build_subtile_animation(dc, dr, ts, th)
                            items.append(
                                MapItem(
                                    asset_id=first.asset_id or autotile.source_asset_id or autotile.id,
                                    col=origin_col + dest_dc,
                                    row=origin_row + dest_dr,
                                    item_type=ItemType.TILE,
                                    offset_x=jx,
                                    offset_y=jy,
                                    source_x=first.source_x + dc * ts,
                                    source_y=first.source_y + dr * th,
                                    source_w=ts,
                                    source_h=th,
                                    dest_w=dest_ts,
                                    dest_h=dest_th,
                                    flip_x=fx,
                                    flip_y=fy,
                                    rotation=rot,
                                    is_auto_tiled=False,
                                    group_id=anim_group_id,
                                    animation=sub_anim.to_dict(),
                                )
                            )
                    return items

            if context.autotile_engine and hasattr(context.autotile_engine, "can_render_autotile"):
                if not context.autotile_engine.can_render_autotile(autotile, context.asset_manager):
                    return []
            sx, sy, sw, sh = autotile.get_tile_slice_for_mask(0, col, row)
            if sw <= 0 or sh <= 0 or sx < 0 or sy < 0:
                return []
            ensure_autotile_registered(context.asset_manager, autotile)
            item = MapItem(
                asset_id=autotile.id,
                col=col,
                row=row,
                item_type=ItemType.TILE,
                terrain_type=autotile.terrain_type,
                is_auto_tiled=True,
                source_x=sx,
                source_y=sy,
                source_w=sw,
                source_h=sh,
                dest_w=dest_ts,
                dest_h=dest_th,
                animation=None,
                properties={"autotile_id": autotile.id},
            )
            return [item]

        if isinstance(sel, SelectedSubTile):
            items = []
            for dr in range(sel.rows_count):
                for dc in range(sel.cols_count):
                    sx, sy, sw, sh = sel.get_tile_slice(dc, dr)
                    dest_dc, dest_dr = transform_composition_cell(
                        dc,
                        dr,
                        sel.cols_count,
                        sel.rows_count,
                        flip_x=fx,
                        flip_y=fy,
                        rotation=rot,
                    )
                    # Use selection cell size or project tile size
                    dw = sel.tile_width
                    dh = sel.tile_height
                    item = MapItem(
                        asset_id=sel.asset_id,
                        col=col + dest_dc,
                        row=row + dest_dr,
                        item_type=ItemType.TILE,
                        offset_x=jx,
                        offset_y=jy,
                        source_x=sx,
                        source_y=sy,
                        source_w=sw,
                        source_h=sh,
                        dest_w=dw,
                        dest_h=dh,
                        rotation=rot,
                        flip_x=fx,
                        flip_y=fy,
                    )
                    items.append(item)
            return items

        elif isinstance(sel, Asset):
            if sel.asset_type == AssetType.TILESET:
                cfg = sel.tileset_config or TilesetConfig(tile_width=32, tile_height=32)
                sx, sy, sw, sh = cfg.get_tile_rect(0, 0)
                item = MapItem(
                    asset_id=sel.id,
                    col=col,
                    row=row,
                    item_type=ItemType.TILE,
                    offset_x=jx,
                    offset_y=jy,
                    source_x=sx,
                    source_y=sy,
                    source_w=sw,
                    source_h=sh,
                    dest_w=cfg.tile_width,
                    dest_h=cfg.tile_height,
                    rotation=rot,
                    flip_x=fx,
                    flip_y=fy,
                )
                return [item]
            else:
                # Single PNG graphic
                grid_tw, grid_th = tile_dims(context.project)
                is_grid_tile = (sel.width == grid_tw and sel.height == grid_th)
                item = MapItem(
                    asset_id=sel.id,
                    col=col,
                    row=row,
                    item_type=ItemType.TILE if is_grid_tile else ItemType.OBJECT,
                    offset_x=jx,
                    offset_y=jy,
                    source_x=0,
                    source_y=0,
                    source_w=sel.width,
                    source_h=sel.height,
                    dest_w=sel.width,
                    dest_h=sel.height,
                    rotation=rot,
                    flip_x=fx,
                    flip_y=fy,
                )
                return [item]
        return []

    @staticmethod
    def create_item_from_selection(
        col: int,
        row: int,
        context: ToolContext,
        override_asset: Optional[Any] = None,
    ) -> Optional[MapItem]:
        items = BaseTool.create_items_from_selection(col, row, context, override_asset)
        return items[0] if items else None


# Convenience module-level aliases
create_items_from_selection = BaseTool.create_items_from_selection
create_item_from_selection = BaseTool.create_item_from_selection
