# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
from math import floor

from .base import BaseTool, ToolContext
from ...models.asset import AssetType, SelectedSubTile


class EyedropperTool(BaseTool):
    """Pick a tile or a grid cell of an imported image."""

    def __init__(self):
        super().__init__("Pipeta", shortcut="I")

    def on_press(self, col: int, row: int, context: ToolContext) -> None:
        project = context.project
        size = project.tile_size
        active = context.active_layer
        world_x = col * size + (active.offset_x if active else 0)
        world_y = row * size + (active.offset_y if active else 0)
        # The canvas supplies the precise position within the clicked cell.
        if (floor(context.cursor_pixel_x / size), floor(context.cursor_pixel_y / size)) == (col, row):
            world_x += context.cursor_pixel_x - col * size
            world_y += context.cursor_pixel_y - row * size

        layers = list(reversed(project.get_render_order_layers()))
        if active in layers:
            layers.remove(active)
            layers.insert(0, active)

        for layer in layers:
            if not project.get_effective_visible(layer) or not project.get_effective_opacity(layer):
                continue
            if project.isolated_layer_id and project.isolated_layer_id != layer.id:
                continue
            x, y = world_x - layer.offset_x, world_y - layer.offset_y
            cell = floor(x / size), floor(y / size)
            tile = layer.get_tile(*cell)
            if tile is not None and self._pick_item(tile, context):
                return
            for item in reversed(layer.objects):
                left, top = item.get_pixel_pos(size)
                if item.object_type in ("png_map_reference", "png_map_raster", "tiled_image_layer"):
                    cell_x, cell_y = floor((x - left) / size), floor((y - top) / size)
                    sx, sy = cell_x * size, cell_y * size
                    if 0 <= sx < item.source_w and 0 <= sy < item.source_h:
                        asset = context.asset_manager.get_asset(item.asset_id)
                        if asset is None:
                            continue
                        sw = min(size, item.source_w - sx)
                        sh = min(size, item.source_h - sy)
                        image = context.asset_manager.get_image(asset.id)
                        if image is None or image.isNull():
                            continue
                        crop = image.copy(item.source_x + sx, item.source_y + sy, sw, sh)
                        if crop.hasAlphaChannel() and not any(
                            crop.pixelColor(px, py).alpha()
                            for py in range(sh) for px in range(sw)
                        ):
                            continue
                        context.brush_settings.reset_transform()
                        self._select_slice(
                            context, asset, cell_x, cell_y,
                            item.source_x + sx, item.source_y + sy, sw, sh,
                        )
                        return
                elif (
                    left <= x < left + item.dest_w and top <= y < top + item.dest_h
                    and self._pick_item(item, context)
                ):
                    return

    def _pick_item(self, item, context: ToolContext) -> bool:
        asset = context.asset_manager.get_asset(item.asset_id)
        if asset is None:
            return False

        settings = context.brush_settings
        settings.set_rotation(item.rotation)
        settings.flip_horizontal = item.flip_x
        settings.flip_vertical = item.flip_y

        cfg = asset.tileset_config
        sw = item.source_w or (cfg.tile_width if cfg else asset.width)
        sh = item.source_h or (cfg.tile_height if cfg else asset.height)
        if asset.asset_type == AssetType.TILESET or (
            item.source_x or item.source_y or (sw, sh) != (asset.width, asset.height)
        ):
            col, row = 0, 0
            if cfg:
                col = max(0, (item.source_x - cfg.start_x - cfg.margin_x) // (cfg.tile_width + cfg.spacing_x))
                row = max(0, (item.source_y - cfg.start_y - cfg.margin_y) // (cfg.tile_height + cfg.spacing_y))
            self._select_slice(context, asset, col, row, item.source_x, item.source_y, sw, sh)
        else:
            context.asset_manager.select_asset(asset)
        return True

    @staticmethod
    def _select_slice(context, asset, col, row, x, y, width, height):
        context.asset_manager.select_asset(asset, SelectedSubTile(
            asset_id=asset.id, asset_name=asset.name, col=col, row=row,
            sub_x=x, sub_y=y, sub_w=width, sub_h=height,
            tile_width=width, tile_height=height,
        ))
