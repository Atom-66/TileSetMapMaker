# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Data models for multi-layer, transformable, versioned map Stamps (prefabs)."""

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from .layer import MapItem

STAMP_FORMAT_VERSION = 2

ANCHOR_TOP_LEFT = "top_left"
ANCHOR_CENTER = "center"
ANCHOR_BOTTOM_LEFT = "bottom_left"
ANCHOR_BOTTOM_RIGHT = "bottom_right"
ANCHOR_CUSTOM = "custom"


@dataclass
class StampLayerData:
    """Single named layer inside a multi-layer StampPreset."""

    name: str = "Layer 1"
    layer_type: str = "tile"  # "tile", "object", "collision"
    opacity: float = 1.0
    items: Dict[Tuple[int, int], MapItem] = field(default_factory=dict)
    visible: bool = True
    blend_mode: str = "normal"
    group_path: str = ""

    def clone(self) -> "StampLayerData":
        return StampLayerData(
            name=self.name,
            layer_type=self.layer_type,
            opacity=self.opacity,
            items={k: v.clone() for k, v in self.items.items()},
            visible=self.visible,
            blend_mode=self.blend_mode,
            group_path=self.group_path,
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "layer_type": self.layer_type,
            "opacity": self.opacity,
            "visible": self.visible,
            "blend_mode": self.blend_mode,
            "group_path": self.group_path,
            "items": [
                {"rel_col": c, "rel_row": r, "item": item.to_dict()}
                for (c, r), item in sorted(self.items.items())
            ],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StampLayerData":
        items: Dict[Tuple[int, int], MapItem] = {}
        for it_data in data.get("items", []):
            try:
                rc = int(it_data["rel_col"])
                rr = int(it_data["rel_row"])
                items[(rc, rr)] = MapItem.from_dict(it_data["item"])
            except Exception:
                continue
        return cls(
            name=str(data.get("name", "Layer 1")),
            layer_type=str(data.get("layer_type", "tile")),
            opacity=float(data.get("opacity", 1.0)),
            items=items,
            visible=bool(data.get("visible", True)),
            blend_mode=str(data.get("blend_mode", "normal") or "normal"),
            group_path=str(data.get("group_path", "") or ""),
        )


def _transform_point_rot90(c: int, r: int, width: int, height: int) -> Tuple[int, int]:
    """Rotates grid cell (c, r) 90 degrees clockwise inside (width x height)."""
    return height - 1 - r, c


class StampPreset:
    """
    A reusable multi-layer map fragment (prefab) with anchor point, non-destructive
    transformations, tags, folder organization, tileset references, and v1/v2 persistence.
    """

    def __init__(
        self,
        name: str = "Stamp",
        preset_id: Optional[str] = None,
        items: Optional[Dict[Tuple[int, int], MapItem]] = None,
        width: int = 1,
        height: int = 1,
        *,
        layers: Optional[List[StampLayerData]] = None,
        folder: str = "",
        tile_size: int = 32,
        anchor: Tuple[int, int] = (0, 0),
        tags: Optional[List[str]] = None,
        description: str = "",
        favorite: bool = False,
        scope: str = "global",
        weight: float = 1.0,
        asset_refs: Optional[Dict[str, Dict[str, Any]]] = None,
        format_version: int = STAMP_FORMAT_VERSION,
        sort_order: int = 0,
    ):
        self.id: str = preset_id or str(uuid.uuid4())
        self.name: str = name
        self.folder: str = folder.strip("/") if folder else ""
        self.width: int = max(1, int(width))
        self.height: int = max(1, int(height))
        self.tile_size: int = max(1, int(tile_size))
        self.anchor: Tuple[int, int] = (
            max(0, min(int(anchor[0]), self.width - 1)),
            max(0, min(int(anchor[1]), self.height - 1)),
        )
        if layers is not None and len(layers) > 0:
            self.layers: List[StampLayerData] = layers
        else:
            self.layers = [StampLayerData(name="Layer 1", layer_type="tile", items=items or {})]
        self.tags: List[str] = list(tags) if tags else []
        self.description: str = description or ""
        self.favorite: bool = bool(favorite)
        self.scope: str = scope if scope in ("global", "project") else "global"
        self.weight: float = max(0.01, float(weight))
        self.asset_refs: Dict[str, Dict[str, Any]] = dict(asset_refs) if asset_refs else {}
        self.format_version: int = int(format_version)
        self.sort_order: int = int(sort_order or 0)

    # ------------------------------------------------------------------
    # Backward-compatible single-layer `items` proxy
    # ------------------------------------------------------------------
    @property
    def items(self) -> Dict[Tuple[int, int], MapItem]:
        if not self.layers:
            self.layers.append(StampLayerData())
        return self.layers[0].items

    @items.setter
    def items(self, value: Dict[Tuple[int, int], MapItem]) -> None:
        if not self.layers:
            self.layers.append(StampLayerData())
        self.layers[0].items = value

    @property
    def layer_count(self) -> int:
        return len(self.layers)

    @property
    def total_tile_count(self) -> int:
        return sum(len(layer.items) for layer in self.layers)

    def referenced_asset_ids(self) -> Set[str]:
        ids: Set[str] = set()
        for layer in self.layers:
            for item in layer.items.values():
                if item.asset_id:
                    ids.add(item.asset_id)
        return ids

    def update_asset_refs(self, asset_manager: Any) -> None:
        """Records lightweight metadata for all referenced tilesets (no absolute paths)."""
        if asset_manager is None:
            return
        refs: Dict[str, Dict[str, Any]] = {}
        for asset_id in sorted(self.referenced_asset_ids()):
            asset = asset_manager.get_asset(asset_id)
            if asset is not None:
                import os
                file_name = os.path.basename(asset.file_path) if getattr(asset, "file_path", "") else ""
                tile_w = self.tile_size
                if getattr(asset, "tileset_config", None):
                    tile_w = getattr(asset.tileset_config, "tile_width", self.tile_size)
                refs[asset_id] = {
                    "name": getattr(asset, "name", asset_id),
                    "file_name": file_name,
                    "tile_size": tile_w,
                }
            elif asset_id in self.asset_refs:
                refs[asset_id] = dict(self.asset_refs[asset_id])
        self.asset_refs = refs

    def remap_asset_id(self, old_asset_id: str, new_asset_id: str, asset_manager: Any = None) -> int:
        """Rebinds all tiles referencing old_asset_id to new_asset_id."""
        changed = 0
        for layer in self.layers:
            for item in layer.items.values():
                if item.asset_id == old_asset_id:
                    item.asset_id = new_asset_id
                    changed += 1
        if changed and asset_manager is not None:
            self.update_asset_refs(asset_manager)
        return changed

    def content_hash(self) -> str:
        """Stable short hash of visual content for thumbnail caching."""
        payload = json.dumps(
            {
                "w": self.width,
                "h": self.height,
                "ts": self.tile_size,
                "layers": [l.to_dict() for l in self.layers],
            },
            sort_keys=True,
        )
        return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]

    # ------------------------------------------------------------------
    # Anchor helpers
    # ------------------------------------------------------------------
    def set_anchor_preset(self, preset_name: str) -> None:
        if preset_name == ANCHOR_TOP_LEFT:
            self.anchor = (0, 0)
        elif preset_name == ANCHOR_CENTER:
            self.anchor = (self.width // 2, self.height // 2)
        elif preset_name == ANCHOR_BOTTOM_LEFT:
            self.anchor = (0, max(0, self.height - 1))
        elif preset_name == ANCHOR_BOTTOM_RIGHT:
            self.anchor = (max(0, self.width - 1), max(0, self.height - 1))

    def set_anchor(self, col: int, row: int) -> None:
        self.anchor = (
            max(0, min(int(col), self.width - 1)),
            max(0, min(int(row), self.height - 1)),
        )

    # ------------------------------------------------------------------
    # Whole-stamp geometric transforms (in-place and non-destructive)
    # ------------------------------------------------------------------
    def rotate_90(self) -> None:
        """Rotates entire multi-layer stamp 90 degrees clockwise, including anchor."""
        old_w, old_h = self.width, self.height
        for layer in self.layers:
            new_items: Dict[Tuple[int, int], MapItem] = {}
            for (c, r), item in layer.items.items():
                nc, nr = _transform_point_rot90(c, r, old_w, old_h)
                clone = item.clone()
                clone.col = nc
                clone.row = nr
                # Compose rotation cleanly with existing flip flags so 4x rotate_90 == identity
                if clone.flip_x ^ clone.flip_y:
                    clone.rotation = (clone.rotation - 90) % 360
                else:
                    clone.rotation = (clone.rotation + 90) % 360
                new_items[(nc, nr)] = clone
            layer.items = new_items
        ac, ar = self.anchor
        self.anchor = _transform_point_rot90(ac, ar, old_w, old_h)
        self.width, self.height = old_h, old_w

    def flip_horizontal(self) -> None:
        """Flips entire multi-layer stamp horizontally, including anchor."""
        for layer in self.layers:
            new_items: Dict[Tuple[int, int], MapItem] = {}
            for (c, r), item in layer.items.items():
                nc = self.width - 1 - c
                nr = r
                clone = item.clone()
                clone.col = nc
                clone.row = nr
                if clone.rotation in (90, 270):
                    clone.flip_y = not clone.flip_y
                else:
                    clone.flip_x = not clone.flip_x
                new_items[(nc, nr)] = clone
            layer.items = new_items
        ac, ar = self.anchor
        self.anchor = (self.width - 1 - ac, ar)

    def flip_vertical(self) -> None:
        """Flips entire multi-layer stamp vertically, including anchor."""
        for layer in self.layers:
            new_items: Dict[Tuple[int, int], MapItem] = {}
            for (c, r), item in layer.items.items():
                nc = c
                nr = self.height - 1 - r
                clone = item.clone()
                clone.col = nc
                clone.row = nr
                if clone.rotation in (90, 270):
                    clone.flip_x = not clone.flip_x
                else:
                    clone.flip_y = not clone.flip_y
                new_items[(nc, nr)] = clone
            layer.items = new_items
        ac, ar = self.anchor
        self.anchor = (ac, self.height - 1 - ar)

    def transformed_copy(
        self,
        rotation: int = 0,
        flip_x: bool = False,
        flip_y: bool = False,
    ) -> "StampPreset":
        """Returns a non-destructive transformed copy without mutating the source preset."""
        copy = self.clone(preserve_id=True)
        steps = (int(rotation) // 90) % 4
        for _ in range(steps):
            copy.rotate_90()
        if flip_x:
            copy.flip_horizontal()
        if flip_y:
            copy.flip_vertical()
        return copy

    def clone(self, preserve_id: bool = False, new_name: Optional[str] = None) -> "StampPreset":
        return StampPreset(
            name=new_name or self.name,
            preset_id=self.id if preserve_id else None,
            width=self.width,
            height=self.height,
            layers=[layer.clone() for layer in self.layers],
            folder=self.folder,
            tile_size=self.tile_size,
            anchor=self.anchor,
            tags=list(self.tags),
            description=self.description,
            favorite=self.favorite,
            scope=self.scope,
            weight=self.weight,
            asset_refs={k: dict(v) for k, v in self.asset_refs.items()},
            format_version=self.format_version,
            sort_order=0,
        )

    # ------------------------------------------------------------------
    # Serialization (v2 with full v1 backward compatibility)
    # ------------------------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        return {
            "format_version": STAMP_FORMAT_VERSION,
            "id": self.id,
            "name": self.name,
            "folder": self.folder,
            "width": self.width,
            "height": self.height,
            "tile_size": self.tile_size,
            "anchor": [self.anchor[0], self.anchor[1]],
            "layers": [layer.to_dict() for layer in self.layers],
            # Keep legacy top-level `items` mirror of layer 0 for older readers
            "items": [
                {"rel_col": c, "rel_row": r, "item": item.to_dict()}
                for (c, r), item in sorted(self.items.items())
            ],
            "tags": list(self.tags),
            "description": self.description,
            "favorite": self.favorite,
            "scope": self.scope,
            "weight": self.weight,
            "asset_refs": self.asset_refs,
            "sort_order": self.sort_order,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StampPreset":
        if not isinstance(data, dict):
            raise ValueError("Invalid stamp payload: expected JSON object.")
        width = max(1, int(data.get("width", 1)))
        height = max(1, int(data.get("height", 1)))
        anchor_raw = data.get("anchor", [0, 0])
        if isinstance(anchor_raw, (list, tuple)) and len(anchor_raw) == 2:
            anchor = (int(anchor_raw[0]), int(anchor_raw[1]))
        else:
            anchor = (0, 0)

        layers: Optional[List[StampLayerData]] = None
        if isinstance(data.get("layers"), list) and data["layers"]:
            layers = [StampLayerData.from_dict(ld) for ld in data["layers"] if isinstance(ld, dict)]

        legacy_items: Dict[Tuple[int, int], MapItem] = {}
        if not layers:
            for it_data in data.get("items", []):
                try:
                    item = MapItem.from_dict(it_data["item"])
                    legacy_items[(int(it_data["rel_col"]), int(it_data["rel_row"]))] = item
                except Exception:
                    continue

        return cls(
            name=str(data.get("name", "Stamp")),
            preset_id=data.get("id"),
            items=legacy_items if not layers else None,
            width=width,
            height=height,
            layers=layers,
            folder=str(data.get("folder", "")),
            tile_size=int(data.get("tile_size", 32)),
            anchor=anchor,
            tags=[str(t) for t in data.get("tags", []) if str(t).strip()],
            description=str(data.get("description", "")),
            favorite=bool(data.get("favorite", False)),
            scope=str(data.get("scope", "global")),
            weight=float(data.get("weight", 1.0)),
            asset_refs=data.get("asset_refs") if isinstance(data.get("asset_refs"), dict) else {},
            format_version=int(data.get("format_version", 1)),
            sort_order=int(data.get("sort_order", 0) or 0),
        )
