# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import base64
import gzip
import math
import os
import shutil
import struct
import tempfile
import xml.etree.ElementTree as ET
import zlib
from pathlib import PureWindowsPath
from typing import Any, Dict, List, Optional, Tuple

from PyQt6.QtGui import QImageReader

from ..models.asset import AssetType, TilesetConfig
from ..models.layer import CollisionObject, CollisionShape, ItemType, MapItem
from ..models.project import Project
from .asset_manager import AssetManager


class ExternalFormatError(ValueError):
    pass


def is_windows_abs_path(path: str) -> bool:
    """Returns True if path is a Windows drive path (e.g. C:\\foo) or UNC path (\\\\srv\\share)."""
    if not path:
        return False
    if len(path) >= 3 and path[0].isalpha() and path[1] == ":" and path[2] in ("\\", "/"):
        return True
    if path.startswith("\\\\") or path.startswith("//"):
        return True
    return False


def is_cross_platform_abs_path(path: str) -> bool:
    """Returns True if path is absolute on POSIX or Windows."""
    if not path:
        return False
    return os.path.isabs(path) or is_windows_abs_path(path) or path.startswith("/")


def normalize_cross_platform_relpath(stored_path: str) -> str:
    """Converts Windows backslashes to OS path separators for relative paths."""
    if not stored_path:
        return ""
    parts = [p for p in stored_path.replace("\\", "/").split("/") if p]
    return os.path.join(*parts) if parts else ""


def _resolve_case_insensitive(base_dir: str, rel_parts: List[str]) -> Optional[str]:
    """Walks base_dir segment by segment with case-insensitive matching on POSIX filesystems."""
    current = base_dir
    for part in rel_parts:
        candidate = os.path.join(current, part)
        if os.path.exists(candidate):
            current = candidate
            continue
        if not os.path.isdir(current):
            return None
        target_lower = part.lower()
        found = None
        try:
            for entry in os.listdir(current):
                if entry.lower() == target_lower:
                    found = os.path.join(current, entry)
                    break
        except OSError:
            return None
        if found is None:
            return None
        current = found
    return current


def resolve_safe_asset_path(
    base_dir: str, stored_path: str, allow_absolute: bool = True,
    *, root_dir: Optional[str] = None,
) -> str:
    if not stored_path:
        return ""
    if is_cross_platform_abs_path(stored_path):
        if not allow_absolute:
            raise ExternalFormatError(
                "Asset path in external format must be relative."
            )
        if os.name != "nt" and is_windows_abs_path(stored_path):
            # Foreign Windows path on Linux/macOS: never join with base_dir!
            # First check if a sidecar copy with the same filename exists in base_dir/assets or base_dir.
            fname = os.path.basename(stored_path.replace("\\", "/"))
            if fname and base_dir:
                for sub in ("assets", ""):
                    candidate_dir = os.path.join(base_dir, sub) if sub else base_dir
                    cand = os.path.join(candidate_dir, fname)
                    if os.path.exists(cand):
                        return os.path.realpath(cand)
                    ci = _resolve_case_insensitive(candidate_dir, [fname])
                    if ci and os.path.exists(ci):
                        return os.path.realpath(ci)
            return stored_path
        return os.path.abspath(stored_path)

    # Relative path: normalize backslashes from Windows-created projects
    norm_rel = stored_path.replace("\\", "/")
    base = os.path.realpath(root_dir or base_dir)
    rel_parts = [p for p in norm_rel.split("/") if p and p != "."]
    resolved = os.path.realpath(os.path.join(base_dir, *rel_parts)) if rel_parts else os.path.realpath(base_dir)
    try:
        common = os.path.commonpath((base, resolved))
    except ValueError as exc:
        raise ExternalFormatError("Asset path escapes project directory.") from exc
    if common != base:
        raise ExternalFormatError(f"Niebezpieczna ścieżka zasobu: {stored_path!r}")

    if not os.path.exists(resolved) and rel_parts and ".." not in rel_parts:
        ci = _resolve_case_insensitive(base_dir, rel_parts)
        if ci:
            ci_real = os.path.realpath(ci)
            try:
                if os.path.commonpath((base, ci_real)) == base:
                    return ci_real
            except ValueError:
                pass
    return resolved


def safe_relative_asset_path(base_dir: str, asset_path: str) -> str:
    if not asset_path:
        return ""
    if os.name != "nt" and is_windows_abs_path(asset_path):
        return asset_path
    asset_path = os.path.abspath(asset_path)
    base_dir = os.path.abspath(base_dir)
    try:
        relative = os.path.relpath(asset_path, base_dir)
    except ValueError:
        return asset_path
    if relative == os.pardir or relative.startswith(os.pardir + os.sep):
        return asset_path
    return relative.replace("\\", "/")


class TiledTMX:
    """Full orthogonal TMX 1.10 import/export (XML, CSV, Base64 raw/zlib/gzip, TSX, flips & rotations)."""

    FLIP_H = 0x80000000
    FLIP_V = 0x40000000
    FLIP_D = 0x20000000
    ROTATE_HEX_120 = 0x10000000
    ALL_FLIP_FLAGS = FLIP_H | FLIP_V | FLIP_D | ROTATE_HEX_120

    last_warnings: List[str] = []

    @classmethod
    def decode_gid_flags(cls, raw_gid: int) -> Tuple[int, float, bool, bool]:
        """Decodes a Tiled GID into (clean_gid, rotation_deg, flip_x, flip_y)."""
        fh = bool(raw_gid & cls.FLIP_H)
        fv = bool(raw_gid & cls.FLIP_V)
        fd = bool(raw_gid & cls.FLIP_D)
        gid = raw_gid & ~cls.ALL_FLIP_FLAGS
        if not fd:
            if fh and fv:
                return gid, 180.0, False, False
            return gid, 0.0, fh, fv
        # Tiled swaps the axes before applying the horizontal and vertical flips.
        if fh and not fv:
            return gid, 90.0, False, False
        if fv and not fh:
            return gid, 270.0, False, False
        if fh and fv:
            return gid, 90.0, True, False
        return gid, 90.0, False, True

    @classmethod
    def encode_gid_flags(
        cls, gid: int, rotation: float = 0.0, flip_x: bool = False, flip_y: bool = False
    ) -> int:
        """Encodes (gid, rotation, flip_x, flip_y) into a Tiled GID with H/V/D flags."""
        if gid <= 0:
            return 0
        rot = int(round(rotation)) % 360
        flags = 0
        if rot == 90:
            if flip_x and not flip_y:
                flags = cls.FLIP_H | cls.FLIP_V | cls.FLIP_D
            elif flip_y and not flip_x:
                flags = cls.FLIP_D
            elif flip_x and flip_y:
                flags = cls.FLIP_V | cls.FLIP_D
            else:
                flags = cls.FLIP_H | cls.FLIP_D
        elif rot == 180:
            if not flip_x:
                flags |= cls.FLIP_H
            if not flip_y:
                flags |= cls.FLIP_V
        elif rot == 270:
            if flip_x and not flip_y:
                flags = cls.FLIP_D
            elif flip_y and not flip_x:
                flags = cls.FLIP_H | cls.FLIP_V | cls.FLIP_D
            elif flip_x and flip_y:
                flags = cls.FLIP_H | cls.FLIP_D
            else:
                flags = cls.FLIP_V | cls.FLIP_D
        else:
            if flip_x:
                flags |= cls.FLIP_H
            if flip_y:
                flags |= cls.FLIP_V
        return gid | flags

    @classmethod
    def _decode_layer_data(cls, data_node: ET.Element, expected_count: int) -> List[int]:
        """Decodes TMX <data> from CSV, XML <tile/>, or Base64 (raw, zlib, gzip, zstd)."""
        encoding = (data_node.get("encoding") or "").strip().lower()
        compression = (data_node.get("compression") or "").strip().lower()

        if encoding == "csv":
            values = [
                int(v.strip())
                for v in (data_node.text or "").replace("\n", "").replace("\r", "").split(",")
                if v.strip()
            ]
        elif encoding == "base64":
            raw_b64 = (data_node.text or "").strip()
            raw_bytes = base64.b64decode(raw_b64) if raw_b64 else b""
            if compression == "zlib":
                try:
                    raw_bytes = zlib.decompress(raw_bytes)
                except zlib.error as exc:
                    raise ExternalFormatError("Uszkodzona warstwa TMX skompresowana zlib.") from exc
            elif compression == "gzip":
                try:
                    raw_bytes = gzip.decompress(raw_bytes)
                except (EOFError, zlib.error) as exc:
                    raise ExternalFormatError("Uszkodzona warstwa TMX skompresowana gzip.") from exc
            elif compression == "zstd":
                try:
                    import zstandard
                    raw_bytes = zstandard.ZstdDecompressor().decompress(raw_bytes)
                except ImportError as exc:
                    raise ExternalFormatError(
                        "Kompresja Base64 zstd wymaga pakietu 'zstandard'."
                    ) from exc
            elif compression:
                raise ExternalFormatError(f"Nieobsługiwana kompresja TMX: {compression!r}")
            if len(raw_bytes) % 4 != 0:
                raise ExternalFormatError("Uszkodzony strumień Base64 w warstwie TMX.")
            count = len(raw_bytes) // 4
            values = list(struct.unpack(f"<{count}I", raw_bytes))
        elif encoding == "":
            # Plain XML <tile gid="..."/>
            values = [int(t.get("gid", "0")) for t in data_node.findall("tile")]
        else:
            raise ExternalFormatError(f"Nieobsługiwane kodowanie warstwy TMX: {encoding!r}")

        if len(values) != expected_count:
            raise ExternalFormatError(
                f"Liczba komórek warstwy ({len(values)}) nie zgadza się z wymiarami mapy ({expected_count})."
            )
        return values

    @staticmethod
    def _safe_filename(name: str, fallback: str) -> str:
        result = "".join(
            character if character.isalnum() or character in ("-", "_") else "_"
            for character in name
        ).strip("_")
        return result or fallback

    @classmethod
    def export_project(
        cls,
        project: Project,
        asset_manager: AssetManager,
        file_path: str,
    ) -> None:
        base_dir = os.path.dirname(os.path.abspath(file_path))
        os.makedirs(base_dir, exist_ok=True)
        assets = [
            asset for asset in asset_manager.assets.values()
            if asset.asset_type in (AssetType.TILESET, AssetType.SINGLE_IMAGE)
        ]
        referenced_ids = {
            item.asset_id
            for map_model in project.maps.values()
            for layer in map_model.layers
            for item in list(layer.tiles.values()) + layer.objects
        }
        assets = [
            asset
            for asset in assets
            if asset.id in referenced_ids
            or (
                asset.tileset_config
                and asset.tileset_config.tiled_first_gid is not None
            )
        ]
        assets.sort(
            key=lambda asset: (
                asset.tileset_config.tiled_first_gid
                if asset.tileset_config
                and asset.tileset_config.tiled_first_gid is not None
                else float("inf"),
                asset.name.casefold(),
            )
        )
        map_model = project.get_active_map()
        root = ET.Element(
            "map",
            version="1.10",
            tiledversion="1.10.2",
            orientation="orthogonal",
            renderorder="right-down",
            width=str(map_model.map_width),
            height=str(map_model.map_height),
            tilewidth=str(getattr(map_model, "tile_width", map_model.tile_size)),
            tileheight=str(getattr(map_model, "tile_height", map_model.tile_size)),
            infinite="0",
        )
        if not map_model.is_bg_transparent:
            root.set("backgroundcolor", map_model.background_color)
        map_properties = dict(map_model.properties)
        map_properties.update({
                "tileset_map_maker.project_id": project.id,
                "tileset_map_maker.map_id": map_model.id,
            })
        cls._add_properties(root, map_properties)
        first_gid = 1
        gid_lookup: Dict[Tuple[str, int, int], int] = {}
        gid_to_tileset: Dict[int, ET.Element] = {}
        assets_dir = os.path.join(base_dir, "assets")
        os.makedirs(assets_dir, exist_ok=True)
        for asset_index, asset in enumerate(assets):
            columns, rows = asset.get_tileset_dimensions()
            if asset.asset_type == AssetType.SINGLE_IMAGE:
                columns = rows = 1
            if columns <= 0 or rows <= 0:
                continue
            config = asset.tileset_config
            tile_w = config.tile_width if config else map_model.tile_size
            tile_h = config.tile_height if config else map_model.tile_size
            columns = config.tiled_columns or columns if config else columns
            tile_count = (
                config.tiled_tile_count
                if config and config.tiled_tile_count is not None
                else columns * rows
            )
            tile_count = max(tile_count, 1)
            asset_first_gid = (
                config.tiled_first_gid
                if config and config.tiled_first_gid is not None
                else first_gid
            )
            if asset_first_gid < first_gid:
                raise ExternalFormatError(
                    f"Tileset '{asset.name}' ma firstgid {asset_first_gid}, który koliduje z wcześniejszym tilesetem."
                )
            tileset = ET.SubElement(
                root,
                "tileset",
                firstgid=str(asset_first_gid),
                name=(config.tiled_name if config and config.tiled_name else asset.name),
                tilewidth=str(tile_w),
                tileheight=str(tile_h),
                tilecount=str(tile_count),
                columns=str(columns),
            )
            if config:
                if config.margin_x:
                    tileset.set("margin", str(config.margin_x))
                if config.spacing_x:
                    tileset.set("spacing", str(config.spacing_x))
            if config and (config.tile_offset_x or config.tile_offset_y):
                ET.SubElement(
                    tileset,
                    "tileoffset",
                    x=str(config.tile_offset_x),
                    y=str(config.tile_offset_y),
                )
            if config:
                for local_id, tile_properties in sorted(
                    config.tiled_tile_properties.items(),
                    key=lambda entry: int(entry[0]),
                ):
                    tile_node = ET.SubElement(
                        tileset, "tile", id=str(int(local_id))
                    )
                    cls._add_properties(tile_node, tile_properties)
            extension = os.path.splitext(asset.original_filename or asset.file_path)[1] or ".png"
            filename = f"{cls._safe_filename(asset.name, f'asset_{asset_index}')}_{asset.id[:8]}{extension}"
            copied_path = os.path.join(assets_dir, filename)
            if asset.file_path and os.path.isfile(asset.file_path):
                shutil.copy2(asset.file_path, copied_path)
            else:
                raw_bytes = asset_manager.read_asset_bytes(asset.id)
                if raw_bytes is None:
                    raise ExternalFormatError(f"Missing image resource for asset {asset.name!r}")
                with open(copied_path, "wb") as out_f:
                    out_f.write(raw_bytes)
            image = ET.SubElement(
                tileset,
                "image",
                source=os.path.relpath(copied_path, base_dir).replace(os.sep, "/"),
                width=str(asset.width),
                height=str(asset.height),
            )
            image.set("tileset-map-maker.asset_id", asset.id)
            for local_id in range(tile_count):
                col = local_id % columns
                row = local_id // columns
                source = asset.get_tile_rect(col, row)
                gid = asset_first_gid + local_id
                gid_lookup[(asset.id, source[0], source[1])] = gid
                gid_to_tileset[gid] = tileset
            first_gid = asset_first_gid + tile_count

        next_object_id = 1
        tile_properties_by_gid: Dict[int, Dict[str, object]] = {}
        for map_layer in map_model.layers:
            for animated_item in list(map_layer.tiles.values()) + map_layer.objects:
                animation_payload = getattr(animated_item, "animation", None)
                if not isinstance(animation_payload, dict):
                    continue
                frames = animation_payload.get("frames")
                if not isinstance(frames, list) or len(frames) < 2:
                    continue
                base_gid = gid_lookup.get(
                    (animated_item.asset_id, animated_item.source_x, animated_item.source_y),
                    0,
                )
                tileset = gid_to_tileset.get(base_gid)
                if not base_gid or tileset is None:
                    continue
                first_gid = int(tileset.get("firstgid", "1"))
                tile_node = next(
                    (
                        node for node in tileset.findall("tile")
                        if int(node.get("id", "-1")) == base_gid - first_gid
                    ),
                    None,
                )
                if tile_node is None:
                    tile_node = ET.SubElement(
                        tileset,
                        "tile",
                        id=str(base_gid - first_gid),
                    )
                animation_node = tile_node.find("animation")
                if animation_node is not None:
                    continue
                animation_node = ET.SubElement(tile_node, "animation")
                for frame in frames:
                    if not isinstance(frame, dict):
                        continue
                    frame_gid = gid_lookup.get(
                        (
                            str(frame.get("asset_id", "")),
                            int(frame.get("source_x", 0)),
                            int(frame.get("source_y", 0)),
                        ),
                        0,
                    )
                    if frame_gid:
                        frame_tileset = gid_to_tileset.get(frame_gid)
                        if frame_tileset is None:
                            continue
                        frame_first_gid = int(frame_tileset.get("firstgid", "1"))
                        ET.SubElement(
                            animation_node,
                            "frame",
                            tileid=str(frame_gid - frame_first_gid),
                            duration=str(max(1, int(frame.get("duration_ms", 250)))),
                        )
        # Generate auxiliary tileset for any tiles with non-destructive pixel_edits
        pixel_edit_gid_lookup: Dict[Tuple[str, int, int, int, int, str], int] = {}
        try:
            from .pixel_editor import (
                apply_pixel_edits_to_qimage,
                has_pixel_edits,
                pixel_edits_cache_key,
            )
            from PyQt6.QtCore import Qt as _Qt
            from PyQt6.QtGui import QImage as _QImage, QPainter as _QPainter

            pe_entries: List[Tuple[Tuple[str, int, int, int, int, str], Any]] = []
            seen_pe: set = set()
            for lyr in map_model.layers:
                if lyr.is_group:
                    continue
                for item in lyr.tiles.values():
                    if has_pixel_edits(getattr(item, "pixel_edits", None)):
                        sig = (
                            item.asset_id,
                            int(item.source_x),
                            int(item.source_y),
                            int(item.source_w),
                            int(item.source_h),
                            pixel_edits_cache_key(item.pixel_edits),
                        )
                        if sig not in seen_pe:
                            seen_pe.add(sig)
                            pe_entries.append((sig, item))

            if pe_entries:
                pe_tw = int(getattr(map_model, "tile_width", map_model.tile_size))
                pe_th = int(getattr(map_model, "tile_height", map_model.tile_size))
                pe_cols = min(8, len(pe_entries))
                pe_rows = (len(pe_entries) + pe_cols - 1) // pe_cols
                atlas = _QImage(pe_cols * pe_tw, pe_rows * pe_th, _QImage.Format.Format_ARGB32_Premultiplied)
                atlas.fill(_Qt.GlobalColor.transparent)
                p = _QPainter(atlas)
                pe_first_gid = first_gid
                for idx, (sig, item) in enumerate(pe_entries):
                    pm = asset_manager.get_pixmap(item.asset_id)
                    if pm and not pm.isNull():
                        sub = pm.copy(int(item.source_x), int(item.source_y), int(item.source_w), int(item.source_h)).toImage()
                        mod_img = apply_pixel_edits_to_qimage(sub, item.pixel_edits)
                        if mod_img.width() != pe_tw or mod_img.height() != pe_th:
                            mod_img = mod_img.scaled(pe_tw, pe_th, _Qt.AspectRatioMode.IgnoreAspectRatio, _Qt.TransformationMode.FastTransformation)
                        col_i = idx % pe_cols
                        row_i = idx // pe_cols
                        p.drawImage(col_i * pe_tw, row_i * pe_th, mod_img)
                    pixel_edit_gid_lookup[sig] = pe_first_gid + idx
                p.end()

                map_stem = os.path.splitext(os.path.basename(file_path))[0]
                pe_png_name = f"{map_stem}_pixel_edits.png"
                pe_png_path = os.path.join(assets_dir, pe_png_name)
                atlas.save(pe_png_path, "PNG")

                pe_ts = ET.SubElement(
                    root,
                    "tileset",
                    firstgid=str(pe_first_gid),
                    name=f"{map_stem}_pixel_edits",
                    tilewidth=str(pe_tw),
                    tileheight=str(pe_th),
                    tilecount=str(len(pe_entries)),
                    columns=str(pe_cols),
                )
                ET.SubElement(
                    pe_ts,
                    "image",
                    source=f"assets/{pe_png_name}",
                    width=str(atlas.width()),
                    height=str(atlas.height()),
                )
                first_gid = pe_first_gid + len(pe_entries)
        except Exception:
            pass

        asset_names = {asset.id: asset.name for asset in assets}
        layer_index_by_id = {
            layer.id: index for index, layer in enumerate(map_model.layers)
        }
        layers_by_group: Dict[str, List[Any]] = {}
        root_layers: List[Any] = []
        for layer in map_model.layers:
            parent_id = getattr(layer, "group_id", None)
            if parent_id and parent_id in layer_index_by_id and parent_id != layer.id:
                layers_by_group.setdefault(parent_id, []).append(layer)
            else:
                root_layers.append(layer)
        emitted_layer_ids: set = set()

        def add_common_layer_attributes(node: ET.Element, layer: Any) -> None:
            node.set("visible", "1" if layer.visible else "0")
            node.set("opacity", str(layer.opacity))
            node.set("offsetx", str(layer.offset_x))
            node.set("offsety", str(layer.offset_y))
            node.set("locked", "1" if layer.locked else "0")
            properties = dict(layer.properties)
            properties.update({
                "tileset_map_maker.layer_type": layer.layer_type,
                "tileset_map_maker.layer_id": layer.id,
            })
            cls._add_properties(node, properties)

        def export_layer(parent_node: ET.Element, layer: Any) -> None:
            nonlocal next_object_id
            if layer.id in emitted_layer_ids:
                return
            emitted_layer_ids.add(layer.id)
            if layer.is_group:
                group_node = ET.SubElement(
                    parent_node,
                    "group",
                    id=str(layer_index_by_id.get(layer.id, 0) + 1),
                    name=layer.name,
                )
                group_properties = dict(layer.properties)
                group_properties["tileset_map_maker.layer_id"] = layer.id
                group_properties["tileset_map_maker.layer_type"] = "group"
                group_node.set("visible", "1" if layer.visible else "0")
                group_node.set("opacity", str(layer.opacity))
                group_node.set("offsetx", str(layer.offset_x))
                group_node.set("offsety", str(layer.offset_y))
                group_node.set("locked", "1" if layer.locked else "0")
                cls._add_properties(group_node, group_properties)
                for child in layers_by_group.get(layer.id, []):
                    export_layer(group_node, child)
                return

            has_objects = bool(layer.objects) or bool(layer.collisions)
            emit_tile_layer = layer.layer_type == "tile" or bool(layer.tiles)
            emit_object_group = layer.layer_type in ("object", "collision") or has_objects
            if not emit_tile_layer and not emit_object_group:
                emit_tile_layer = True

            if emit_tile_layer:
                layer_node = ET.SubElement(
                    parent_node,
                    "layer",
                    id=str(layer_index_by_id.get(layer.id, 0) + 1),
                    name=layer.name,
                    width=str(map_model.map_width),
                    height=str(map_model.map_height),
                )
                add_common_layer_attributes(layer_node, layer)
                values: List[int] = [0] * (
                    map_model.map_width * map_model.map_height
                )
                for (col, row), item in layer.tiles.items():
                    gid = 0
                    if pixel_edit_gid_lookup and getattr(item, "pixel_edits", None):
                        from .pixel_editor import pixel_edits_cache_key as _pe_key
                        pe_sig = (
                            item.asset_id,
                            int(item.source_x),
                            int(item.source_y),
                            int(item.source_w),
                            int(item.source_h),
                            _pe_key(item.pixel_edits),
                        )
                        gid = pixel_edit_gid_lookup.get(pe_sig, 0)
                    if not gid:
                        gid = gid_lookup.get(
                            (item.asset_id, item.source_x, item.source_y), 0
                        )
                    if not gid:
                        asset_label = asset_names.get(item.asset_id, item.asset_id or "?")
                        raise ExternalFormatError(
                            f"Kafelek w warstwie '{layer.name}' (asset '{asset_label}', "
                            f"źródło {item.source_x},{item.source_y}) nie ma mapowania na GID TMX."
                        )
                    tile_properties = item.properties.get("tiled_tile_properties")
                    if isinstance(tile_properties, dict) and tile_properties:
                        existing = tile_properties_by_gid.get(gid)
                        if existing is not None and existing != tile_properties:
                            raise ExternalFormatError(
                                f"Tileset GID {gid} ma sprzeczne właściwości kafelka."
                            )
                        tile_properties_by_gid[gid] = dict(tile_properties)
                    gid = cls.encode_gid_flags(
                        gid, item.rotation, item.flip_x, item.flip_y
                    )
                    if 0 <= col < map_model.map_width and 0 <= row < map_model.map_height:
                        values[row * map_model.map_width + col] = gid
                data = ET.SubElement(layer_node, "data", encoding="csv")
                data.text = ",".join(str(value) for value in values)

            if emit_object_group:
                object_group = ET.SubElement(
                    parent_node,
                    "objectgroup",
                    name=(
                        f"{layer.name} Objects"
                        if has_objects
                        else layer.name
                    ),
                )
                add_common_layer_attributes(object_group, layer)
                for obj in layer.objects:
                    x, y = obj.get_pixel_pos(
                        getattr(map_model, "tile_width", map_model.tile_size),
                        getattr(map_model, "tile_height", map_model.tile_size),
                    )
                    object_node = ET.SubElement(
                        object_group,
                        "object",
                        id=str(next_object_id),
                        name=obj.object_type or obj.id,
                        type=obj.object_type,
                        x=str(x),
                        y=str(y),
                        width=str(obj.dest_w * abs(obj.scale_x)),
                        height=str(obj.dest_h * abs(obj.scale_y)),
                        rotation=str(obj.rotation),
                    )
                    next_object_id += 1
                    props = dict(obj.properties)
                    props.update(
                        {
                            "tileset_map_maker.object_id": obj.id,
                            "tileset_map_maker.asset_id": obj.asset_id,
                            "tileset_map_maker.source_x": obj.source_x,
                            "tileset_map_maker.source_y": obj.source_y,
                            "tileset_map_maker.interaction_label": obj.interaction_label,
                            "tileset_map_maker.interaction_radius": obj.interaction_radius,
                        }
                    )
                    cls._add_properties(object_node, props)
                for collision in layer.collisions:
                    object_node = ET.SubElement(
                        object_group,
                        "object",
                        id=str(next_object_id),
                        name=collision.interaction_label or "Collision",
                        type="collision",
                        x=str(collision.x),
                        y=str(collision.y),
                        width=str(collision.width),
                        height=str(collision.height),
                    )
                    next_object_id += 1
                    if collision.shape == CollisionShape.ELLIPSE:
                        ET.SubElement(object_node, "ellipse")
                    cls._add_properties(
                        object_node,
                        {
                            **collision.properties,
                            "tileset_map_maker.blocking": collision.blocking,
                            "tileset_map_maker.trigger": collision.trigger,
                            "tileset_map_maker.collision_id": collision.id,
                            "tileset_map_maker.interaction_label": collision.interaction_label,
                        },
                    )

        for root_layer in root_layers:
            export_layer(root, root_layer)
        for layer in map_model.layers:
            if layer.id not in emitted_layer_ids:
                export_layer(root, layer)

        for gid, properties in tile_properties_by_gid.items():
            tileset = gid_to_tileset.get(gid)
            if tileset is None:
                continue
            firstgid = int(tileset.get("firstgid", "1"))
            local_id = gid - firstgid
            tile_node = next(
                (
                    child
                    for child in tileset.findall("tile")
                    if int(child.get("id", "-1")) == local_id
                ),
                None,
            )
            if tile_node is not None:
                configured_properties = cls._properties(tile_node)
                if configured_properties != properties:
                    raise ExternalFormatError(
                        f"Tileset GID {gid} ma właściwości kafelka niezgodne z zapisanym tilesetem."
                    )
                continue
            tile_node = ET.Element("tile", id=str(local_id))
            cls._add_properties(tile_node, properties)
            image_node = tileset.find("image")
            insertion_index = (
                list(tileset).index(image_node)
                if image_node is not None
                else len(tileset)
            )
            tileset.insert(insertion_index, tile_node)

        ET.indent(root, space="  ")
        target_dir = os.path.dirname(os.path.abspath(file_path))
        os.makedirs(target_dir, exist_ok=True)
        fd, temp_path = tempfile.mkstemp(
            dir=target_dir,
            prefix=f".{os.path.basename(file_path)}.",
            suffix=".tmp",
        )
        try:
            with os.fdopen(fd, "wb") as handle:
                ET.ElementTree(root).write(
                    handle, encoding="utf-8", xml_declaration=True
                )
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_path, file_path)
            try:
                dir_fd = os.open(target_dir, os.O_RDONLY)
                try:
                    os.fsync(dir_fd)
                finally:
                    os.close(dir_fd)
            except OSError:
                pass
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    @staticmethod
    def _add_properties(node: ET.Element, properties: Dict[str, object]) -> None:
        if not properties:
            return
        properties_node = ET.SubElement(node, "properties")
        for key, value in properties.items():
            if isinstance(value, bool):
                value_type = "bool"
                rendered = "true" if value else "false"
            elif isinstance(value, int):
                value_type = "int"
                rendered = str(value)
            elif isinstance(value, float):
                value_type = "float"
                rendered = str(value)
            else:
                value_type = "string"
                rendered = str(value)
            ET.SubElement(
                properties_node,
                "property",
                name=str(key),
                type=value_type,
                value=rendered,
            )

    @staticmethod
    def _properties(node: ET.Element) -> Dict[str, object]:
        values: Dict[str, object] = {}
        for prop in node.findall("./properties/property"):
            raw = prop.get("value", prop.text or "")
            kind = prop.get("type", "string")
            if kind == "bool":
                values[prop.get("name", "")] = raw.casefold() == "true"
            elif kind == "int":
                values[prop.get("name", "")] = int(raw)
            elif kind == "float":
                values[prop.get("name", "")] = float(raw)
            else:
                values[prop.get("name", "")] = raw
        return values

    @classmethod
    def _recover_tileset_atlas(
        cls, base_dir: str, source: str, tile_width: int, tile_height: int, tile_count: int
    ) -> Optional[ET.Element]:
        """Recover a missing TSX only when a local PNG matches its GID range."""
        stem = PureWindowsPath(source).stem
        key = stem.replace("_", " ").casefold()
        matches = [
            name for name in os.listdir(base_dir)
            if name.lower().endswith(".png") and name[:-4].replace("_", " ").casefold() == key
        ]
        if tile_count <= 0 or len(matches) != 1:
            return None
        try:
            image_path = resolve_safe_asset_path(base_dir, matches[0], allow_absolute=False)
        except ExternalFormatError:
            return None
        size = QImageReader(image_path).size()
        if not size.isValid():
            return None
        columns = size.width() // tile_width
        rows = size.height() // tile_height
        if columns * rows != tile_count:
            return None
        tileset = ET.Element(
            "tileset", name=stem, tilewidth=str(tile_width), tileheight=str(tile_height),
            columns=str(columns), tilecount=str(tile_count),
        )
        ET.SubElement(tileset, "image", source=matches[0])
        cls.last_warnings.append(
            f"Brak TSX: {source}. Użyto lokalnego atlasu {matches[0]} i siatki mapy "
            f"{tile_width}×{tile_height} px (bez marginesów i odstępów)."
        )
        return tileset

    @classmethod
    def import_project(
        cls, file_path: str, asset_manager: AssetManager
    ) -> Project:
        cls.last_warnings = []
        root = ET.parse(file_path).getroot()
        if root.tag != "map":
            raise ExternalFormatError("Plik TMX nie zawiera głównego elementu <map>.")
        orientation = root.get("orientation", "orthogonal")
        if orientation != "orthogonal":
            raise ExternalFormatError(
                f"Obsługiwany jest wyłącznie ortogonalny TMX (otrzymano: {orientation!r})."
            )
        render_order = root.get("renderorder", "right-down")
        if render_order != "right-down":
            cls.last_warnings.append(
                f"Kolejność renderowania '{render_order}' nie jest odtwarzana; użyto kolejności right-down."
            )
        if root.get("infinite") == "1" and root.findall(".//chunk"):
            raise ExternalFormatError(
                "Mapy nieskończone TMX z chunkami nie są obsługiwane; wyeksportuj mapę jako skończoną w Tiled."
            )
        width = int(root.get("width", "0"))
        height = int(root.get("height", "0"))
        tile_width = int(root.get("tilewidth", "32"))
        tile_height = int(root.get("tileheight", "32"))
        if width <= 0 or height <= 0 or tile_width <= 0 or tile_height <= 0:
            raise ExternalFormatError(
                "TMX musi mieć dodatnie wymiary mapy i kafelków."
            )
        project = Project(
            name=os.path.splitext(os.path.basename(file_path))[0],
            map_width=width,
            map_height=height,
            tile_size=tile_width,
            tile_width=tile_width,
            tile_height=tile_height,
            background_color=root.get("backgroundcolor", "#22242a"),
        )
        project.get_active_map().is_bg_transparent = not bool(
            root.get("backgroundcolor")
        )
        map_props = cls._properties(root)
        if map_props:
            project.get_active_map().properties = dict(map_props)

        base_dir = os.path.dirname(os.path.abspath(file_path))
        gid_tiles: Dict[
            int, Tuple[str, int, int, int, int, int, int, int, int, Dict[str, object]]
        ] = {}
        gid_animations: Dict[int, Dict[str, object]] = {}
        tileset_nodes = root.findall("tileset")
        first_gids = sorted({int(node.get("firstgid", "1")) for node in tileset_nodes})
        gid_ranges = {start: end - start for start, end in zip(first_gids, first_gids[1:])}
        for tileset_node in tileset_nodes:
            source = tileset_node.get("source")
            first_gid = int(tileset_node.get("firstgid", "1"))
            effective = tileset_node
            source_dir = base_dir
            if source:
                path_error = None
                try:
                    source_path = resolve_safe_asset_path(base_dir, source, allow_absolute=False)
                except ExternalFormatError as exc:
                    source_path = None
                    path_error = exc
                if source_path and os.path.isfile(source_path):
                    effective = ET.parse(source_path).getroot()
                    source_dir = os.path.dirname(source_path)
                else:
                    effective = cls._recover_tileset_atlas(
                        base_dir, source, tile_width, tile_height, gid_ranges.get(first_gid, 0)
                    )
                    if effective is None:
                        if path_error is not None:
                            raise path_error
                        cls.last_warnings.append(f"Brakujący plik tilesetu TSX: {source}")
                        continue
            image_node = effective.find("image")

            # Support collection-of-images tilesets (<tile id="..."><image source="..."/></tile>)
            tile_offset = effective.find("tileoffset")
            tile_offset_x = int(tile_offset.get("x", "0")) if tile_offset is not None else 0
            tile_offset_y = int(tile_offset.get("y", "0")) if tile_offset is not None else 0
            tile_properties = {
                int(tnode.get("id", "0")): cls._properties(tnode)
                for tnode in effective.findall("tile")
                if tnode.find("./properties/property") is not None
            }
            for tnode in effective.findall("tile"):
                local_id = int(tnode.get("id", "0"))
                animation_node = tnode.find("animation")
                if animation_node is None:
                    continue
                frames = []
                for frame_node in animation_node.findall("frame"):
                    frame_gid = first_gid + int(frame_node.get("tileid", "0"))
                    duration = max(1, int(frame_node.get("duration", "250")))
                    frames.append({
                        "gid": frame_gid,
                        "duration_ms": duration,
                    })
                if frames:
                    gid_animations[first_gid + local_id] = {
                        "enabled": True,
                        "frames": frames,
                        "playback_mode": "loop",
                        "sync_mode": "global",
                        "speed": 1.0,
                        "uniform_duration_ms": frames[0]["duration_ms"],
                        "phase": 0,
                        "preset_id": "",
                        "manual_frame": None,
                    }
            if image_node is None:
                tile_nodes = effective.findall("tile")
                if tile_nodes:
                    for tnode in tile_nodes:
                        t_img = tnode.find("image")
                        if t_img is None or not t_img.get("source"):
                            continue
                        local_id = int(tnode.get("id", "0"))
                        img_src = t_img.get("source", "")
                        img_path = resolve_safe_asset_path(
                            source_dir, img_src, allow_absolute=False, root_dir=base_dir
                        )
                        if not os.path.isfile(img_path):
                            cls.last_warnings.append(f"Brakujący obraz kafelka TMX: {img_src}")
                            continue
                        asset, _, err = asset_manager.import_single_file(
                            img_path, target_category_path="Tiled", force_asset_type=AssetType.SINGLE_IMAGE
                        )
                        if asset and asset_manager.get_pixmap(asset.id):
                            asset.tileset_config = TilesetConfig(
                                tile_width=asset.width,
                                tile_height=asset.height,
                                tile_offset_x=tile_offset_x,
                                tile_offset_y=tile_offset_y,
                                tiled_first_gid=first_gid + local_id,
                                tiled_tile_count=1,
                                tiled_columns=1,
                                tiled_name=f"{effective.get('name', asset.name)}_{local_id}",
                                tiled_tile_properties=(
                                    {"0": tile_properties[local_id]}
                                    if local_id in tile_properties
                                    else {}
                                ),
                            )
                            gid_tiles[first_gid + local_id] = (
                                asset.id,
                                0,
                                0,
                                asset.width,
                                asset.height,
                                asset.width,
                                asset.height,
                                tile_offset_x,
                                tile_offset_y - (asset.height - tile_height),
                                tile_properties.get(local_id, {}),
                            )
                else:
                    cls.last_warnings.append(f"Tileset (firstgid={first_gid}) nie zawiera definicji obrazu.")
                continue

            image_source = image_node.get("source")
            if not image_source:
                continue
            image_path = resolve_safe_asset_path(
                source_dir, image_source, allow_absolute=False, root_dir=base_dir
            )
            if not os.path.isfile(image_path):
                cls.last_warnings.append(f"Brakujący plik grafiki tilesetu: {image_source}")
                continue
            asset, _, error = asset_manager.import_single_file(
                image_path, target_category_path="Tiled", force_asset_type=AssetType.TILESET
            )
            image = asset_manager.get_pixmap(asset.id) if asset else None
            if image is None or image.isNull():
                cls.last_warnings.append(error or f"Nie udało się wczytać obrazu: {image_path}")
                continue
            tw = int(effective.get("tilewidth", tile_width))
            th = int(effective.get("tileheight", tile_height))
            margin = int(effective.get("margin", "0"))
            spacing = int(effective.get("spacing", "0"))
            columns_raw = int(effective.get("columns", "0"))
            if columns_raw <= 0:
                columns = max(1, (asset.width - 2 * margin + spacing) // max(1, tw + spacing))
            else:
                columns = columns_raw
            rows_calc = max(1, (asset.height - 2 * margin + spacing) // max(1, th + spacing))
            tile_count = int(effective.get("tilecount", str(max(1, columns * rows_calc))))
            asset.asset_type = AssetType.TILESET
            asset.tileset_config = TilesetConfig(
                tile_width=tw, tile_height=th, margin_x=margin, margin_y=margin,
                spacing_x=spacing, spacing_y=spacing,
                tile_offset_x=tile_offset_x,
                tile_offset_y=tile_offset_y,
                tiled_first_gid=first_gid,
                tiled_tile_count=tile_count,
                tiled_columns=columns,
                tiled_name=effective.get("name", asset.name),
                tiled_tile_properties={
                    str(local_id): properties
                    for local_id, properties in tile_properties.items()
                },
            )
            for local_id in range(tile_count):
                col = local_id % max(1, columns)
                row = local_id // max(1, columns)
                sx = margin + col * (tw + spacing)
                sy = margin + row * (th + spacing)
                gid_tiles[first_gid + local_id] = (
                    asset.id,
                    sx,
                    sy,
                    tw,
                    th,
                    tw,
                    th,
                    tile_offset_x,
                    tile_offset_y - (th - tile_height),
                    tile_properties.get(local_id, {}),
                )

        project.layers.clear()
        layer_nodes = []

        def collect_layers(parent, group_id=None, offset_x=0.0, offset_y=0.0):
            for node in parent:
                if node.tag == "group":
                    props = cls._properties(node)
                    group_properties = {
                        key: value
                        for key, value in props.items()
                        if key not in {
                            "tileset_map_maker.layer_type",
                            "tileset_map_maker.layer_id",
                        }
                    }
                    group = project.add_group(node.get("name", "Group"), group_id)
                    saved_group_id = str(props.get("tileset_map_maker.layer_id", ""))
                    if saved_group_id:
                        group.id = saved_group_id
                    group.visible = node.get("visible", "1") == "1"
                    group.opacity = float(node.get("opacity", "1"))
                    group.locked = node.get("locked", "0") == "1"
                    group.properties = group_properties
                    layer_document_order[group.id] = len(layer_nodes)
                    layer_nodes.append((node, group_id, offset_x, offset_y))
                    collect_layers(
                        node, group.id,
                        offset_x + float(node.get("offsetx", "0")),
                        offset_y + float(node.get("offsety", "0")),
                    )
                elif node.tag in ("layer", "objectgroup", "imagelayer"):
                    layer_nodes.append((node, group_id, offset_x, offset_y))

        layer_lookup: Dict[str, object] = {}
        layer_document_order: Dict[str, int] = {}
        collect_layers(root)
        missing_gids = set()
        for order, (layer_node, group_id, offset_x, offset_y) in enumerate(layer_nodes):
            if layer_node.tag != "layer":
                continue
            props = cls._properties(layer_node)
            layer_properties = {
                key: value
                for key, value in props.items()
                if key not in {
                    "tileset_map_maker.layer_type",
                    "tileset_map_maker.layer_id",
                }
            }
            layer_offset_x = (
                float(layer_node.get("x", "0")) * tile_width
                + float(layer_node.get("offsetx", "0")) + offset_x
            )
            layer_offset_y = (
                float(layer_node.get("y", "0")) * tile_height
                + float(layer_node.get("offsety", "0")) + offset_y
            )
            layer = project.add_layer(
                layer_node.get("name", "Tiled Layer"),
                group_id=group_id,
                layer_type=str(
                    props.get("tileset_map_maker.layer_type", "tile")
                ),
            )
            layer.id = str(props.get("tileset_map_maker.layer_id", layer.id))
            layer.visible = layer_node.get("visible", "1") == "1"
            layer.opacity = float(layer_node.get("opacity", "1"))
            layer.locked = layer_node.get("locked", "0") == "1"
            layer.offset_x = layer_offset_x
            layer.offset_y = layer_offset_y
            layer.properties = layer_properties
            layer_lookup[layer.id] = layer
            layer_document_order[layer.id] = order
            data_node = layer_node.find("data")
            if data_node is None:
                cls.last_warnings.append(f"Warstwa '{layer.name}' nie zawiera węzła <data>.")
                continue
            layer_width = int(layer_node.get("width", str(width)))
            layer_height = int(layer_node.get("height", str(height)))
            if layer_width <= 0 or layer_height <= 0:
                raise ExternalFormatError(
                    f"Warstwa '{layer.name}' ma nieprawidłowe wymiary."
                )
            values = cls._decode_layer_data(
                data_node, layer_width * layer_height
            )
            for index, gid_value in enumerate(values):
                gid, rotation, flip_x, flip_y = cls.decode_gid_flags(gid_value)
                if gid == 0:
                    continue
                tile = gid_tiles.get(gid)
                if not tile:
                    missing_gids.add(gid)
                    continue
                animation_payload = gid_animations.get(gid)
                resolved_animation = None
                if animation_payload:
                    resolved_frames = []
                    for frame_info in animation_payload["frames"]:
                        frame_tile = gid_tiles.get(int(frame_info["gid"]))
                        if not frame_tile:
                            continue
                        resolved_frames.append({
                            "asset_id": frame_tile[0],
                            "source_x": frame_tile[1],
                            "source_y": frame_tile[2],
                            "source_w": frame_tile[3],
                            "source_h": frame_tile[4],
                            "duration_ms": frame_info["duration_ms"],
                            "autotile_id": "",
                        })
                    if resolved_frames:
                        resolved_animation = {
                            "enabled": True,
                            "frames": resolved_frames,
                            "playback_mode": "loop",
                            "sync_mode": "global",
                            "speed": 1.0,
                            "uniform_duration_ms": resolved_frames[0]["duration_ms"],
                            "phase": 0,
                            "preset_id": "",
                            "manual_frame": None,
                        }
                item = MapItem(
                    tile[0],
                    index % layer_width,
                    index // layer_width,
                    source_x=tile[1],
                    source_y=tile[2],
                    source_w=tile[3],
                    source_h=tile[4],
                    dest_w=tile[5],
                    dest_h=tile[6],
                    offset_x=tile[7],
                    offset_y=tile[8],
                    rotation=rotation,
                    flip_x=flip_x,
                    flip_y=flip_y,
                    properties={"tiled_tile_properties": tile[9]} if tile[9] else {},
                    animation=resolved_animation,
                )
                layer.set_tile(item.col, item.row, item)

        for order, (group, group_id, offset_x, offset_y) in enumerate(layer_nodes):
            if group.tag != "objectgroup":
                continue
            props = cls._properties(group)
            layer_properties = {
                key: value
                for key, value in props.items()
                if key not in {
                    "tileset_map_maker.layer_type",
                    "tileset_map_maker.layer_id",
                }
            }
            group_offset_x = float(group.get("offsetx", "0")) + offset_x
            group_offset_y = float(group.get("offsety", "0")) + offset_y
            requested_id = str(props.get("tileset_map_maker.layer_id", ""))
            layer = layer_lookup.get(requested_id)
            existing_layer = layer is not None
            if not layer:
                layer = project.add_layer(
                    group.get("name", "Objects"),
                    group_id=group_id,
                    layer_type=str(
                        props.get("tileset_map_maker.layer_type", "object")
                    ),
                )
                if requested_id:
                    layer.id = requested_id
            if not existing_layer:
                layer.visible = group.get("visible", "1") == "1"
                layer.opacity = float(group.get("opacity", "1"))
                layer.locked = group.get("locked", "0") == "1"
                layer.offset_x = group_offset_x
                layer.offset_y = group_offset_y
                layer.properties = layer_properties
            group_order = order
            layer_document_order[layer.id] = min(
                layer_document_order.get(layer.id, group_order), group_order
            )
            for object_node in group.findall("object"):
                object_props = cls._properties(object_node)
                x = float(object_node.get("x", "0"))
                y = float(object_node.get("y", "0"))
                w = float(object_node.get("width", "1"))
                h = float(object_node.get("height", "1"))
                if object_node.get("gid"):
                    gid, rotation, flip_x, flip_y = cls.decode_gid_flags(int(object_node.get("gid")))
                    tile = gid_tiles.get(gid)
                    if tile is None:
                        missing_gids.add(gid)
                        continue
                    w = float(object_node.get("width", str(tile[5]))) or tile[5]
                    h = float(object_node.get("height", str(tile[6]))) or tile[6]
                    # Orthogonal tile objects use a bottom-left origin by default.
                    object_angle = float(object_node.get("rotation", "0"))
                    angle = math.radians(object_angle)
                    dx = tile[7] + w / 2
                    dy = tile[8] + tile[4] - tile_height - h / 2
                    x += dx * math.cos(angle) - dy * math.sin(angle) - w / 2
                    y += dx * math.sin(angle) + dy * math.cos(angle) - h / 2
                    layer.add_object(MapItem(
                        tile[0], int(x // tile_width), int(y // tile_height),
                        item_type=ItemType.OBJECT, free_x=x, free_y=y,
                        source_x=tile[1], source_y=tile[2], source_w=tile[3], source_h=tile[4],
                        dest_w=w, dest_h=h, flip_x=flip_x, flip_y=flip_y,
                        rotation=rotation + object_angle,
                        object_type=object_node.get("class", object_node.get("type", "")),
                        properties=object_props,
                    ))
                    continue
                if object_node.get("type") == "collision":
                    if any(
                        object_node.find(shape) is not None
                        for shape in ("polygon", "polyline", "point", "text")
                    ):
                        cls.last_warnings.append(
                            f"Obiekt kolizji '{object_node.get('name', object_node.get('id', '?'))}' używa nieobsługiwanego kształtu."
                        )
                        continue
                    collision_label = object_props.pop(
                        "tileset_map_maker.interaction_label", None
                    )
                    collision = CollisionObject(
                        x, y, w, h,
                        shape=(
                            CollisionShape.ELLIPSE
                            if object_node.find("ellipse") is not None
                            else CollisionShape.RECTANGLE
                        ),
                        collision_id=str(
                            object_props.pop(
                                "tileset_map_maker.collision_id", ""
                            )
                        ) or None,
                        blocking=bool(
                            object_props.pop(
                                "tileset_map_maker.blocking", True
                            )
                        ),
                        trigger=bool(
                            object_props.pop("tileset_map_maker.trigger", False)
                        ),
                        interaction_label=(
                            str(collision_label)
                            if collision_label is not None
                            else object_node.get("name", "")
                        ),
                        properties=object_props,
                    )
                    layer.add_collision(collision)
                    continue
                asset_id = str(
                    object_props.pop("tileset_map_maker.asset_id", "")
                )
                item = MapItem(
                    asset_id,
                    int(x // tile_width),
                    int(y // tile_height),
                    item_type=ItemType.OBJECT,
                    free_x=x,
                    free_y=y,
                    source_x=int(
                        object_props.pop("tileset_map_maker.source_x", 0)
                    ),
                    source_y=int(
                        object_props.pop("tileset_map_maker.source_y", 0)
                    ),
                    source_w=int(w),
                    source_h=int(h),
                    dest_w=max(1, int(w)),
                    dest_h=max(1, int(h)),
                    rotation=float(object_node.get("rotation", "0")),
                    item_id=str(
                        object_props.pop("tileset_map_maker.object_id", "")
                    ) or None,
                    object_type=object_node.get(
                        "type", object_node.get("name", "")
                    ),
                    interaction_label=str(
                        object_props.pop(
                            "tileset_map_maker.interaction_label", ""
                        )
                    ),
                    interaction_radius=float(
                        object_props.pop(
                            "tileset_map_maker.interaction_radius", 0.0
                        )
                    ),
                    properties=object_props,
                )
                layer.add_object(item)
        for order, (image_layer, group_id, offset_x, offset_y) in enumerate(layer_nodes):
            if image_layer.tag != "imagelayer":
                continue
            image_node = image_layer.find("image")
            if image_node is None or not image_node.get("source"):
                cls.last_warnings.append(
                    f"Warstwa obrazu '{image_layer.get('name', 'Image Layer')}' nie zawiera obrazu."
                )
                continue
            image_source = image_node.get("source", "")
            image_path = resolve_safe_asset_path(
                base_dir, image_source, allow_absolute=False
            )
            if not os.path.isfile(image_path):
                cls.last_warnings.append(
                    f"Brakujący obraz warstwy '{image_layer.get('name', 'Image Layer')}': {image_source}"
                )
                continue
            image_asset, _, error = asset_manager.import_single_file(
                image_path,
                target_category_path="Tiled",
                force_asset_type=AssetType.SINGLE_IMAGE,
            )
            if not image_asset:
                cls.last_warnings.append(error or f"Nie udało się zaimportować obrazu: {image_source}")
                continue
            layer = project.add_layer(
                image_layer.get("name", "Image Layer"), layer_type="object", group_id=group_id
            )
            layer.visible = image_layer.get("visible", "1") == "1"
            layer.opacity = float(image_layer.get("opacity", "1"))
            layer.offset_x = float(image_layer.get("offsetx", "0")) + offset_x
            layer.offset_y = float(image_layer.get("offsety", "0")) + offset_y
            x = float(image_layer.get("x", "0")) * tile_width
            y = float(image_layer.get("y", "0")) * tile_height
            layer.add_object(
                MapItem(
                    image_asset.id,
                    int(x // tile_width),
                    int(y // tile_height),
                    item_type=ItemType.OBJECT,
                    source_w=image_asset.width,
                    source_h=image_asset.height,
                    dest_w=image_asset.width,
                    dest_h=image_asset.height,
                    free_x=x,
                    free_y=y,
                    object_type="tiled_image_layer",
                )
            )
            layer_document_order[layer.id] = order
            if image_node.get("trans"):
                cls.last_warnings.append(
                    f"Kolor transparentny warstwy obrazu '{layer.name}' nie jest stosowany."
                )
        if missing_gids:
            gids = ", ".join(map(str, sorted(missing_gids)[:10]))
            cls.last_warnings.append(f"Brak definicji dla {len(missing_gids)} identyfikatorów kafelków TMX (GID: {gids}).")
        project.layers.sort(
            key=lambda layer: layer_document_order.get(layer.id, len(layer_nodes))
        )
        project.active_map_id = project.get_active_map().id
        if not project.get_render_order_layers():
            project.add_layer("Imported")
        editable = next((
            layer for layer in reversed(project.get_render_order_layers())
            if layer.layer_type == "tile" and project.get_effective_visible(layer)
            and not project.get_effective_locked(layer)
        ), None)
        if editable is not None:
            project.active_layer_id = editable.id
        else:
            project.get_active_layer()
        return project
