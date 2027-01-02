# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
import hashlib
import uuid
from enum import Enum
from typing import Optional, Dict, Any, Tuple, List
from PIL import Image


class AssetType(str, Enum):
    SINGLE_IMAGE = "single_image"
    TILESET = "tileset"


class TilesetConfig:
    """
    Configuration for a uniform, regular grid tileset.
    Every tileset strictly uses one cell size (tile_width x tile_height)
    across the entire image sheet.
    """

    def __init__(
        self,
        tile_width: int = 32,
        tile_height: int = 32,
        margin_x: int = 0,
        margin_y: int = 0,
        spacing_x: int = 0,
        spacing_y: int = 0,
        start_x: int = 0,
        start_y: int = 0,
        margin: Optional[int] = None,
        spacing: Optional[int] = None,
        auto_detected: bool = False,
        tile_offset_x: int = 0,
        tile_offset_y: int = 0,
        tiled_first_gid: Optional[int] = None,
        tiled_tile_count: Optional[int] = None,
        tiled_columns: Optional[int] = None,
        tiled_name: Optional[str] = None,
        tiled_tile_properties: Optional[Dict[str, Dict[str, Any]]] = None,
    ):
        self.tile_width = max(1, tile_width)
        self.tile_height = max(1, tile_height)
        self.margin_x = max(0, margin if margin is not None else margin_x)
        self.margin_y = max(0, margin if margin is not None else margin_y)
        self.spacing_x = max(0, spacing if spacing is not None else spacing_x)
        self.spacing_y = max(0, spacing if spacing is not None else spacing_y)
        self.start_x = max(0, start_x)
        self.start_y = max(0, start_y)
        self.auto_detected = auto_detected
        self.tile_offset_x = int(tile_offset_x)
        self.tile_offset_y = int(tile_offset_y)
        self.tiled_first_gid = (
            int(tiled_first_gid) if tiled_first_gid is not None else None
        )
        self.tiled_tile_count = (
            int(tiled_tile_count) if tiled_tile_count is not None else None
        )
        self.tiled_columns = int(tiled_columns) if tiled_columns is not None else None
        self.tiled_name = tiled_name
        self.tiled_tile_properties = {
            str(tile_id): dict(properties)
            for tile_id, properties in (tiled_tile_properties or {}).items()
        }

    @property
    def margin(self) -> int:
        return self.margin_x

    @property
    def spacing(self) -> int:
        return self.spacing_x

    def compute_grid(self, img_w: int, img_h: int) -> Dict[str, Any]:
        """
        Calculates the exact regular grid division of the image.
        Returns cols, rows, total_cells, and remainder edge fragments.
        """
        if img_w <= 0 or img_h <= 0:
            return {
                "cols": 0,
                "rows": 0,
                "total_cells": 0,
                "remainder_x": 0,
                "remainder_y": 0,
                "has_incomplete_edges": False,
            }

        # Available space after grid start and outer margins
        avail_w = img_w - self.start_x - (self.margin_x * 2)
        avail_h = img_h - self.start_y - (self.margin_y * 2)

        # Standard step between cell start positions
        step_w = self.tile_width + self.spacing_x
        step_h = self.tile_height + self.spacing_y

        if avail_w < self.tile_width:
            cols = 0
            remainder_x = max(0, avail_w)
        else:
            cols = 1 + (avail_w - self.tile_width) // step_w
            used_w = (cols - 1) * step_w + self.tile_width
            remainder_x = max(0, avail_w - used_w)

        if avail_h < self.tile_height:
            rows = 0
            remainder_y = max(0, avail_h)
        else:
            rows = 1 + (avail_h - self.tile_height) // step_h
            used_h = (rows - 1) * step_h + self.tile_height
            remainder_y = max(0, avail_h - used_h)

        return {
            "cols": cols,
            "rows": rows,
            "total_cells": cols * rows,
            "remainder_x": remainder_x,
            "remainder_y": remainder_y,
            "has_incomplete_edges": remainder_x > 0 or remainder_y > 0,
        }

    def get_tile_rect(self, col: int, row: int) -> Tuple[int, int, int, int]:
        """Calculates exact (x, y, w, h) in pixels for the given col, row."""
        x = self.start_x + self.margin_x + col * (self.tile_width + self.spacing_x)
        y = self.start_y + self.margin_y + row * (self.tile_height + self.spacing_y)
        return x, y, self.tile_width, self.tile_height

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tile_width": self.tile_width,
            "tile_height": self.tile_height,
            "margin_x": self.margin_x,
            "margin_y": self.margin_y,
            "spacing_x": self.spacing_x,
            "spacing_y": self.spacing_y,
            "start_x": self.start_x,
            "start_y": self.start_y,
            "margin": self.margin_x,
            "spacing": self.spacing_x,
            "auto_detected": self.auto_detected,
            "tile_offset_x": self.tile_offset_x,
            "tile_offset_y": self.tile_offset_y,
            "tiled_first_gid": self.tiled_first_gid,
            "tiled_tile_count": self.tiled_tile_count,
            "tiled_columns": self.tiled_columns,
            "tiled_name": self.tiled_name,
            "tiled_tile_properties": self.tiled_tile_properties,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TilesetConfig":
        margin = data.get("margin", 0)
        spacing = data.get("spacing", 0)
        return cls(
            tile_width=data.get("tile_width", 32),
            tile_height=data.get("tile_height", 32),
            margin_x=data.get("margin_x", margin),
            margin_y=data.get("margin_y", margin),
            spacing_x=data.get("spacing_x", spacing),
            spacing_y=data.get("spacing_y", spacing),
            start_x=data.get("start_x", 0),
            start_y=data.get("start_y", 0),
            auto_detected=data.get("auto_detected", False),
            tile_offset_x=data.get("tile_offset_x", 0),
            tile_offset_y=data.get("tile_offset_y", 0),
            tiled_first_gid=data.get("tiled_first_gid"),
            tiled_tile_count=data.get("tiled_tile_count"),
            tiled_columns=data.get("tiled_columns"),
            tiled_name=data.get("tiled_name"),
            tiled_tile_properties=data.get("tiled_tile_properties"),
        )


class SelectedSubTile:
    """
    Represents a selected single tile or multi-tile rectangular block
    within a tileset sheet (Tiled-style selection).
    """

    def __init__(
        self,
        asset_id: str,
        col: int = 0,
        row: int = 0,
        cols_count: int = 1,
        rows_count: int = 1,
        sub_x: int = 0,
        sub_y: int = 0,
        sub_w: int = 32,
        sub_h: int = 32,
        tile_width: int = 32,
        tile_height: int = 32,
        spacing_x: int = 0,
        spacing_y: int = 0,
        asset_name: Optional[str] = None,
    ):
        self.asset_id = asset_id
        self.asset_name = asset_name
        self.col = col
        self.row = row
        self.cols_count = max(1, cols_count)
        self.rows_count = max(1, rows_count)
        self.sub_x = sub_x
        self.sub_y = sub_y
        self.sub_w = sub_w
        self.sub_h = sub_h
        self.tile_width = max(1, tile_width)
        self.tile_height = max(1, tile_height)
        self.spacing_x = spacing_x
        self.spacing_y = spacing_y

    @property
    def id(self) -> str:
        return self.asset_id

    def is_multi_tile(self) -> bool:
        return self.cols_count > 1 or self.rows_count > 1

    def extract_single_tiles(self) -> List["SelectedSubTile"]:
        """
        Decomposes a multi-tile block selection into individual 1x1 SelectedSubTiles.
        Enables seamless creation of variant groups from any rectangular block selection.
        """
        tiles: List["SelectedSubTile"] = []
        for dr in range(self.rows_count):
            for dc in range(self.cols_count):
                sx, sy, sw, sh = self.get_tile_slice(dc, dr)
                sub = SelectedSubTile(
                    asset_id=self.asset_id,
                    col=self.col + dc,
                    row=self.row + dr,
                    cols_count=1,
                    rows_count=1,
                    sub_x=sx,
                    sub_y=sy,
                    sub_w=sw,
                    sub_h=sh,
                    tile_width=self.tile_width,
                    tile_height=self.tile_height,
                    spacing_x=self.spacing_x,
                    spacing_y=self.spacing_y,
                    asset_name=self.asset_name,
                )
                tiles.append(sub)
        return tiles

    def get_tile_slice(self, dc: int, dr: int) -> Tuple[int, int, int, int]:
        """Returns pixel (x, y, w, h) for sub-cell (dc, dr) relative to selection origin."""
        x = self.sub_x + dc * (self.tile_width + self.spacing_x)
        y = self.sub_y + dr * (self.tile_height + self.spacing_y)
        return x, y, self.tile_width, self.tile_height

    def to_dict(self) -> Dict[str, Any]:
        return {
            "asset_id": self.asset_id,
            "col": self.col,
            "row": self.row,
            "cols_count": self.cols_count,
            "rows_count": self.rows_count,
            "sub_x": self.sub_x,
            "sub_y": self.sub_y,
            "sub_w": self.sub_w,
            "sub_h": self.sub_h,
            "tile_width": self.tile_width,
            "tile_height": self.tile_height,
            "spacing_x": self.spacing_x,
            "spacing_y": self.spacing_y,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SelectedSubTile":
        return cls(
            asset_id=data["asset_id"],
            col=data.get("col", 0),
            row=data.get("row", 0),
            cols_count=data.get("cols_count", 1),
            rows_count=data.get("rows_count", 1),
            sub_x=data.get("sub_x", 0),
            sub_y=data.get("sub_y", 0),
            sub_w=data.get("sub_w", 32),
            sub_h=data.get("sub_h", 32),
            tile_width=data.get("tile_width", 32),
            tile_height=data.get("tile_height", 32),
            spacing_x=data.get("spacing_x", 0),
            spacing_y=data.get("spacing_y", 0),
        )


def _is_windows_abs_path(path: str) -> bool:
    """Returns True if path looks like a Windows drive path (C:\\...) or UNC path (\\\\server\\share)."""
    if not path:
        return False
    if len(path) >= 3 and path[0].isalpha() and path[1] == ":" and path[2] in ("\\", "/"):
        return True
    if path.startswith("\\\\") or path.startswith("//"):
        return True
    return False


def _cross_platform_basename(path: str) -> str:
    """Extracts filename from either POSIX or Windows paths on any OS."""
    if not path:
        return ""
    return os.path.basename(path.replace("\\", "/"))


class Asset:
    """Represents an imported asset: single PNG or uniform-grid tileset."""

    def __init__(
        self,
        file_path: str,
        name: Optional[str] = None,
        category_path: str = "Custom",
        asset_type: AssetType = AssetType.SINGLE_IMAGE,
        asset_id: Optional[str] = None,
        width: int = 0,
        height: int = 0,
        content_hash: Optional[str] = None,
        is_favorite: bool = False,
        last_used_time: float = 0.0,
        tileset_config: Optional[TilesetConfig] = None,
        embedded_resource: Optional[str] = None,
        original_filename: Optional[str] = None,
    ):
        self.id = asset_id or str(uuid.uuid4())
        if not file_path:
            self.file_path = ""
        elif os.name != "nt" and _is_windows_abs_path(file_path):
            # Preserve foreign Windows path without corrupting it via os.path.abspath on Linux/macOS
            self.file_path = file_path
        else:
            self.file_path = os.path.abspath(file_path)
        self.original_filename = original_filename or _cross_platform_basename(file_path)
        self.embedded_resource: Optional[str] = embedded_resource
        self.name = name or os.path.splitext(self.original_filename)[0]
        self.category_path = category_path.strip("/")
        self.asset_type = asset_type
        self.width = width
        self.height = height
        self.content_hash = content_hash or (
            self.calculate_hash(self.file_path) if self.file_path else ""
        )
        self.is_favorite = is_favorite
        self.last_used_time = last_used_time
        self.file_info: Dict[str, Any] = {}

        self.tileset_config = tileset_config or (
            TilesetConfig() if asset_type == AssetType.TILESET else None
        )

        if self.file_path and os.path.exists(self.file_path):
            self.analyze_file()

    @staticmethod
    def calculate_hash(path: str) -> str:
        if not os.path.exists(path):
            return ""
        hasher = hashlib.sha256()
        with open(path, "rb") as f:
            while chunk := f.read(65536):
                hasher.update(chunk)
        return hasher.hexdigest()

    @classmethod
    def analyze_file_path(cls, file_path: str) -> Dict[str, Any]:
        """
        Intelligently analyzes the imported file path:
        format, dimensions, color mode, alpha channel presence, and transparency.
        Returns zeroed metadata plus an ``error`` field when the file cannot be
        decoded as a valid image; never fabricates placeholder dimensions.
        """
        try:
            with Image.open(file_path) as img:
                img.verify()
            with Image.open(file_path) as img:
                img.load()
                width, height = img.size
                if width <= 0 or height <= 0:
                    raise ValueError("Image has invalid dimensions")
                has_alpha = (
                    img.mode in ("RGBA", "LA")
                    or (img.mode == "P" and "transparency" in img.info)
                )
                return {
                    "format": img.format or "PNG",
                    "width": width,
                    "height": height,
                    "mode": img.mode,
                    "has_alpha": has_alpha,
                }
        except Exception as e:
            return {
                "format": None,
                "width": 0,
                "height": 0,
                "mode": None,
                "has_alpha": False,
                "error": str(e),
            }

    def analyze_file(self) -> Dict[str, Any]:
        """
        Intelligently analyzes this asset's file:
        format, dimensions, color mode, alpha channel presence, and transparency.
        """
        res = self.analyze_file_path(self.file_path)
        self.width = res["width"]
        self.height = res["height"]
        self.file_info = res
        return self.file_info

    def get_tileset_dimensions(self) -> Tuple[int, int]:
        """Returns (cols, rows) count of full cells in this tileset."""
        if not self.tileset_config:
            return 1, 1
        grid = self.tileset_config.compute_grid(self.width, self.height)
        return grid["cols"], grid["rows"]

    def get_tile_rect(self, col: int, row: int) -> Tuple[int, int, int, int]:
        """Returns (x, y, w, h) in pixels for the specified col, row."""
        if not self.tileset_config:
            return 0, 0, self.width, self.height
        return self.tileset_config.get_tile_rect(col, row)

    def to_dict(self) -> Dict[str, Any]:
        d = {
            "id": self.id,
            "name": self.name,
            "file_path": self.file_path,
            "original_filename": self.original_filename,
            "category_path": self.category_path,
            "asset_type": self.asset_type.value,
            "width": self.width,
            "height": self.height,
            "content_hash": self.content_hash,
            "is_favorite": self.is_favorite,
            "last_used_time": self.last_used_time,
            "tileset_config": self.tileset_config.to_dict() if self.tileset_config else None,
            "file_info": self.file_info,
        }
        embedded_resource = getattr(self, "embedded_resource", None)
        if embedded_resource:
            d["embedded_resource"] = embedded_resource
        return d

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Asset":
        ts_cfg = (
            TilesetConfig.from_dict(data["tileset_config"])
            if data.get("tileset_config")
            else None
        )
        asset = cls(
            file_path=data.get("file_path", ""),
            name=data["name"],
            category_path=data.get("category_path", "Custom"),
            asset_type=AssetType(data.get("asset_type", AssetType.SINGLE_IMAGE.value)),
            asset_id=data.get("id"),
            width=data.get("width", 0),
            height=data.get("height", 0),
            content_hash=data.get("content_hash"),
            is_favorite=data.get("is_favorite", False),
            last_used_time=data.get("last_used_time", 0.0),
            tileset_config=ts_cfg,
            embedded_resource=data.get("embedded_resource"),
            original_filename=data.get("original_filename"),
        )
        asset.file_info = data.get("file_info", {})
        return asset
