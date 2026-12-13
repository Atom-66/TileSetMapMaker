# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import io
import os
import re
import tempfile
import zipfile
from dataclasses import dataclass
from typing import Callable, Iterable, List, Optional, Tuple

from PIL import Image

from ..models.asset import Asset, TilesetConfig
from .native_bridge import get_native_module, qimage_to_rgba_bytes


class TilesetExportError(Exception):
    """Raised when exporting a tileset to ZIP fails."""


@dataclass(frozen=True)
class TilesetExportResult:
    """Summary of a completed (or cancelled) tileset-to-ZIP export."""

    output_path: str
    total_cells: int
    exported_count: int
    skipped_empty_count: int
    cols: int
    rows: int
    tile_width: int
    tile_height: int
    cancelled: bool = False


_INVALID_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


def sanitize_export_name(name: str, fallback: str = "tileset") -> str:
    """Returns a filesystem- and ZIP-safe base name derived from the tileset name."""
    cleaned = _INVALID_FILENAME_CHARS_RE.sub("_", (name or "").strip())
    cleaned = cleaned.strip(" .")
    return cleaned or fallback


def default_zip_filename(tileset_name: str, selected_only: bool = False) -> str:
    """Returns the default archive filename for a tileset (e.g. 'Forest.zip' or 'Forest_selected.zip')."""
    base = sanitize_export_name(tileset_name)
    suffix = "_selected" if selected_only else ""
    return f"{base}{suffix}.zip"


def is_tile_completely_transparent(tile: Image.Image) -> bool:
    """
    Returns True if every pixel in the tile has alpha == 0.
    Images without an alpha channel are never completely transparent.
    """
    if tile.mode == "RGBA":
        _, max_alpha = tile.getchannel("A").getextrema()
        return max_alpha == 0
    if "A" in tile.getbands():
        _, max_alpha = tile.getchannel("A").getextrema()
        return max_alpha == 0
    return False


def export_tileset_to_zip(
    source_path: str,
    tileset_name: str,
    tileset_config: Optional[TilesetConfig],
    output_zip_path: str,
    *,
    selected_cells: Optional[Iterable[Tuple[int, int]]] = None,
    include_empty: bool = False,
    progress_callback: Optional[Callable[[int, int], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> TilesetExportResult:
    """
    Slices the source tileset image using the exact TilesetConfig grid and packs
    each individual tile as a lossless PNG into a single ZIP archive.

    - If `selected_cells` is None, exports all cells in the tileset sheet.
    - If `selected_cells` is provided (iterable of `(col, row)` pairs), exports
      only those cells as separate PNG files while preserving their original
      1-based sheet indices (left-to-right, top-to-bottom).
    - Never modifies the source image file.
    - Preserves original tile size, pixel values, colors, and transparency.
    - Writes atomically via a temporary file in the target directory so errors
      or cancellation never leave a corrupted archive behind.
    """
    if not source_path or not os.path.isfile(source_path):
        raise TilesetExportError(f"Source tileset file not found: {source_path}")

    if not output_zip_path:
        raise TilesetExportError("Output ZIP path is empty.")

    cfg = (
        TilesetConfig.from_dict(tileset_config.to_dict())
        if tileset_config is not None
        else TilesetConfig(tile_width=32, tile_height=32)
    )

    try:
        with Image.open(source_path) as src_img:
            img_w, img_h = src_img.size
            rgba_img = src_img.convert("RGBA")
    except Exception as exc:
        raise TilesetExportError(f"Could not open source image: {exc}") from exc

    grid = cfg.compute_grid(img_w, img_h)
    cols = int(grid["cols"])
    rows = int(grid["rows"])
    sheet_total_cells = int(grid["total_cells"])

    if sheet_total_cells <= 0:
        raise TilesetExportError(
            f"Tileset grid has no valid tiles ({cols}x{rows}) for image {img_w}x{img_h}px."
        )

    if selected_cells is None:
        cells_to_export: List[Tuple[int, int]] = [
            (c, r) for r in range(rows) for c in range(cols)
        ]
    else:
        valid_unique = {
            (int(c), int(r))
            for c, r in selected_cells
            if 0 <= int(c) < cols and 0 <= int(r) < rows
        }
        cells_to_export = sorted(valid_unique, key=lambda cr: (cr[1], cr[0]))
        if not cells_to_export:
            raise TilesetExportError("No selected tiles to export.")

    total_cells = len(cells_to_export)
    safe_prefix = sanitize_export_name(tileset_name)
    pad_width = max(4, len(str(sheet_total_cells)))

    output_abs = os.path.abspath(output_zip_path)
    output_dir = os.path.dirname(output_abs)
    if output_dir and not os.path.isdir(output_dir):
        try:
            os.makedirs(output_dir, exist_ok=True)
        except OSError as exc:
            raise TilesetExportError(f"Cannot create output directory: {exc}") from exc

    tmp_path: Optional[str] = None
    exported_count = 0
    skipped_empty_count = 0

    try:
        fd, tmp_path = tempfile.mkstemp(
            prefix=".tileset_export_",
            suffix=".zip.tmp",
            dir=output_dir or None,
        )
        os.close(fd)

        if progress_callback is not None:
            progress_callback(0, total_cells)

        with zipfile.ZipFile(tmp_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for processed, (c, r) in enumerate(cells_to_export, start=1):
                if cancel_check is not None and cancel_check():
                    zf.close()
                    _safe_remove(tmp_path)
                    return TilesetExportResult(
                        output_path=output_abs,
                        total_cells=total_cells,
                        exported_count=exported_count,
                        skipped_empty_count=skipped_empty_count,
                        cols=cols,
                        rows=rows,
                        tile_width=cfg.tile_width,
                        tile_height=cfg.tile_height,
                        cancelled=True,
                    )

                tile_index = r * cols + c + 1
                sx, sy, tw, th = cfg.get_tile_rect(c, r)
                tile = rgba_img.crop((sx, sy, sx + tw, sy + th))

                if not include_empty and is_tile_completely_transparent(tile):
                    skipped_empty_count += 1
                else:
                    buf = io.BytesIO()
                    tile.save(buf, format="PNG")
                    arcname = f"{safe_prefix}_{tile_index:0{pad_width}d}.png"
                    zf.writestr(arcname, buf.getvalue())
                    exported_count += 1

                if progress_callback is not None:
                    progress_callback(processed, total_cells)

        os.replace(tmp_path, output_abs)
        tmp_path = None
    except TilesetExportError:
        _safe_remove(tmp_path)
        raise
    except Exception as exc:
        _safe_remove(tmp_path)
        raise TilesetExportError(f"Failed to write ZIP archive: {exc}") from exc

    return TilesetExportResult(
        output_path=output_abs,
        total_cells=total_cells,
        exported_count=exported_count,
        skipped_empty_count=skipped_empty_count,
        cols=cols,
        rows=rows,
        tile_width=cfg.tile_width,
        tile_height=cfg.tile_height,
        cancelled=False,
    )


def export_asset_tiles_to_zip(
    asset: Asset,
    output_zip_path: str,
    *,
    selected_cells: Optional[Iterable[Tuple[int, int]]] = None,
    include_empty: bool = False,
    progress_callback: Optional[Callable[[int, int], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> TilesetExportResult:
    """Convenience wrapper exporting an Asset instance (all or selected tiles) to a ZIP archive."""
    return export_tileset_to_zip(
        source_path=asset.file_path,
        tileset_name=asset.name,
        tileset_config=asset.tileset_config,
        output_zip_path=output_zip_path,
        selected_cells=selected_cells,
        include_empty=include_empty,
        progress_callback=progress_callback,
        cancel_check=cancel_check,
    )


def _safe_remove(path: Optional[str]) -> None:
    if path and os.path.exists(path):
        try:
            os.remove(path)
        except OSError:
            pass


# ==============================================================================
# MAP SELECTION TILE EXPORTER (SHARED PNG/ZIP INFRASTRUCTURE)
# ==============================================================================
def is_qimage_completely_transparent(image: object) -> bool:
    """
    Returns True if every pixel in a QImage has alpha == 0.
    Uses RGBA8888 raw buffer scan with zero scaling or project mutation.
    """
    from PyQt6.QtGui import QImage

    if not isinstance(image, QImage) or image.isNull():
        return True
    w = image.width()
    h = image.height()
    if w <= 0 or h <= 0:
        return True
    native = get_native_module()
    if native is not None:
        return bool(native.is_rgba_completely_transparent(qimage_to_rgba_bytes(image)))
    rgba = image.convertToFormat(QImage.Format.Format_RGBA8888)
    bpl = rgba.bytesPerLine()
    ptr = rgba.constBits()
    ptr.setsize(bpl * h)
    raw = bytes(ptr)
    row_bytes = w * 4
    if bpl == row_bytes:
        # Alpha channel is every 4th byte starting at index 3
        return not any(raw[3::4])
    for y in range(h):
        start = y * bpl
        if any(raw[start + 3 : start + row_bytes : 4]):
            return False
    return True


def qimage_to_png_bytes(image: object) -> bytes:
    """Encodes a QImage losslessly as RGBA PNG bytes using Pillow (shared with TilesetExporter)."""
    from PyQt6.QtGui import QImage

    if not isinstance(image, QImage) or image.isNull():
        raise TilesetExportError("Cannot encode empty QImage to PNG.")
    rgba = image.convertToFormat(QImage.Format.Format_RGBA8888)
    w = rgba.width()
    h = rgba.height()
    bpl = rgba.bytesPerLine()
    ptr = rgba.constBits()
    ptr.setsize(bpl * h)
    pil_img = Image.frombuffer("RGBA", (w, h), bytes(ptr), "raw", "RGBA", bpl, 1)
    buf = io.BytesIO()
    pil_img.save(buf, format="PNG")
    return buf.getvalue()


def _sorted_valid_map_cells(
    selected_cells: Iterable[Tuple[int, int]],
    map_width: int,
    map_height: int,
) -> List[Tuple[int, int]]:
    """Deduplicates and sorts selected map cells left-to-right, top-to-bottom."""
    valid = {
        (int(c), int(r))
        for c, r in selected_cells
        if 0 <= int(c) < map_width and 0 <= int(r) < map_height
    }
    return sorted(valid, key=lambda cr: (cr[1], cr[0]))


def find_existing_map_tile_files(
    output_dir: str,
    total_cells: int,
    filename_prefix: str = "tile",
) -> List[str]:
    """Returns existing PNG filenames in `output_dir` that would be overwritten by a folder export."""
    if not output_dir or not os.path.isdir(output_dir) or total_cells <= 0:
        return []
    safe_prefix = sanitize_export_name(filename_prefix, fallback="tile")
    pad_width = max(3, len(str(total_cells)))
    existing: List[str] = []
    for idx in range(1, total_cells + 1):
        fname = f"{safe_prefix}_{idx:0{pad_width}d}.png"
        if os.path.exists(os.path.join(output_dir, fname)):
            existing.append(fname)
    return existing


def export_map_selected_tiles(
    project: object,
    render_engine: object,
    selected_cells: Iterable[Tuple[int, int]],
    output_path: str,
    *,
    output_format: str = "folder",
    layer_mode: str = "all_visible",
    layer_id: Optional[str] = None,
    filename_prefix: str = "tile",
    include_empty: bool = False,
    progress_callback: Optional[Callable[[int, int], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> TilesetExportResult:
    """
    Exports each selected map cell as an individual lossless PNG (to a folder
    or an atomic ZIP archive), respecting exact irregular selection cells.

    Layer modes:
    - 'selected_layer': renders ONLY the specified layer (by `layer_id`).
    - 'all_visible': composites all visible non-group layers in ascending order
      with true opacity, transparency, transforms, Paths, stamps, and current
      animation frames into a single PNG per cell.

    Never renders the full map per cell, never stores all tiles in memory,
    never renders grid/selection/background/UI overlays, and never modifies
    project data, selection, layers, or undo history.
    """
    from PyQt6.QtCore import QRectF, Qt
    from PyQt6.QtGui import QImage, QPainter

    if not output_path:
        raise TilesetExportError("Output path is empty.")
    if output_format not in ("folder", "zip"):
        raise TilesetExportError(f"Unsupported output format: {output_format}")
    if layer_mode not in ("selected_layer", "all_visible"):
        raise TilesetExportError(f"Unsupported layer mode: {layer_mode}")

    map_w = int(getattr(project, "map_width", 0))
    map_h = int(getattr(project, "map_height", 0))
    tile_w = int(getattr(project, "tile_width", getattr(project, "tile_size", 32)) or 32)
    tile_h = int(getattr(project, "tile_height", getattr(project, "tile_size", 32)) or 32)

    cells_to_export = _sorted_valid_map_cells(selected_cells, map_w, map_h)
    if not cells_to_export:
        raise TilesetExportError("No selected tiles to export.")

    # Resolve layers to render without modifying project state
    layers_to_render = []
    if layer_mode == "selected_layer":
        target_layer = None
        for lyr in getattr(project, "layers", []):
            if not getattr(lyr, "is_group", False) and lyr.id == layer_id:
                target_layer = lyr
                break
        if target_layer is None:
            raise TilesetExportError(f"Selected layer not found: {layer_id}")
        layers_to_render.append((target_layer, project.get_effective_opacity(target_layer)))
    else:
        for lyr in getattr(project, "layers", []):
            if getattr(lyr, "is_group", False):
                continue
            if not project.get_effective_visible(lyr):
                continue
            layers_to_render.append((lyr, project.get_effective_opacity(lyr)))

    total_cells = len(cells_to_export)
    cols_span = max(c for c, _ in cells_to_export) - min(c for c, _ in cells_to_export) + 1
    rows_span = max(r for _, r in cells_to_export) - min(r for _, r in cells_to_export) + 1
    safe_prefix = sanitize_export_name(filename_prefix, fallback="tile")
    pad_width = max(3, len(str(total_cells)))

    output_abs = os.path.abspath(output_path)
    if output_format == "folder":
        os.makedirs(output_abs, exist_ok=True)
    else:
        parent_dir = os.path.dirname(output_abs)
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)

    # Single reusable tile buffer (zero RAM accumulation for large selections)
    tile_img = QImage(tile_w, tile_h, QImage.Format.Format_ARGB32_Premultiplied)
    exported_count = 0
    skipped_empty_count = 0
    tmp_zip_path: Optional[str] = None
    zf: Optional[zipfile.ZipFile] = None

    try:
        if output_format == "zip":
            fd, tmp_zip_path = tempfile.mkstemp(
                prefix=".map_tiles_export_",
                suffix=".zip.tmp",
                dir=os.path.dirname(output_abs) or None,
            )
            os.close(fd)
            zf = zipfile.ZipFile(tmp_zip_path, mode="w", compression=zipfile.ZIP_DEFLATED)

        if progress_callback is not None:
            progress_callback(0, total_cells)

        file_seq = 0
        for processed, (col, row) in enumerate(cells_to_export, start=1):
            if cancel_check is not None and cancel_check():
                if zf is not None:
                    zf.close()
                    zf = None
                    _safe_remove(tmp_zip_path)
                return TilesetExportResult(
                    output_path=output_abs,
                    total_cells=total_cells,
                    exported_count=exported_count,
                    skipped_empty_count=skipped_empty_count,
                    cols=cols_span,
                    rows=rows_span,
                    tile_width=tile_w,
                    tile_height=tile_h,
                    cancelled=True,
                )

            tile_img.fill(Qt.GlobalColor.transparent)
            painter = QPainter(tile_img)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
            painter.translate(-col * tile_w, -row * tile_h)
            clip_rect = QRectF(col * tile_w, row * tile_h, tile_w, tile_h)

            for lyr, eff_opacity in layers_to_render:
                render_engine.render_layer(painter, lyr, project, eff_opacity, clip_rect=clip_rect)
            painter.end()

            if not include_empty and is_qimage_completely_transparent(tile_img):
                skipped_empty_count += 1
            else:
                file_seq += 1
                fname = f"{safe_prefix}_{file_seq:0{pad_width}d}.png"
                png_bytes = qimage_to_png_bytes(tile_img)
                if zf is not None:
                    zf.writestr(fname, png_bytes)
                else:
                    target_file = os.path.join(output_abs, fname)
                    with open(target_file, "wb") as out_f:
                        out_f.write(png_bytes)
                exported_count += 1

            if progress_callback is not None:
                progress_callback(processed, total_cells)

        if zf is not None:
            zf.close()
            zf = None
            os.replace(tmp_zip_path, output_abs)
            tmp_zip_path = None
    except TilesetExportError:
        if zf is not None:
            zf.close()
        _safe_remove(tmp_zip_path)
        raise
    except Exception as exc:
        if zf is not None:
            zf.close()
        _safe_remove(tmp_zip_path)
        raise TilesetExportError(f"Failed to export selected map tiles: {exc}") from exc

    return TilesetExportResult(
        output_path=output_abs,
        total_cells=total_cells,
        exported_count=exported_count,
        skipped_empty_count=skipped_empty_count,
        cols=cols_span,
        rows=rows_span,
        tile_width=tile_w,
        tile_height=tile_h,
        cancelled=False,
    )
