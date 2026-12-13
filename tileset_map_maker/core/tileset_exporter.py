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


EXPORT_MODE_INDIVIDUAL = "individual"
EXPORT_MODE_SINGLE_IMAGE = "single_image"


@dataclass(frozen=True)
class TilesetExportResult:
    """Summary of a completed (or cancelled) tile export."""

    output_path: str
    total_cells: int
    exported_count: int
    skipped_empty_count: int
    cols: int
    rows: int
    tile_width: int
    tile_height: int
    cancelled: bool = False
    export_mode: str = EXPORT_MODE_INDIVIDUAL
    output_width: int = 0
    output_height: int = 0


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


def default_png_filename(base_name: str, selected_only: bool = False) -> str:
    """Returns the default single-image PNG filename (e.g. 'Forest_selected.png')."""
    base = sanitize_export_name(base_name)
    suffix = "_selected" if selected_only else ""
    return f"{base}{suffix}.png"


def export_tileset_single_image(
    source_path: str,
    tileset_name: str,
    tileset_config: Optional[TilesetConfig],
    output_png_path: str,
    *,
    selected_cells: Optional[Iterable[Tuple[int, int]]] = None,
    progress_callback: Optional[Callable[[int, int], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> TilesetExportResult:
    """
    Combines selected tileset cells (or the entire tileset) into a single lossless
    RGBA PNG preserving their exact spatial grid layout (no margins, no spacing,
    unselected holes in irregular selections remain transparent).
    """
    if not source_path or not os.path.isfile(source_path):
        raise TilesetExportError(f"Source tileset image not found: {source_path}")
    if not output_png_path:
        raise TilesetExportError("Output PNG path is empty.")

    cfg = tileset_config or TilesetConfig(tile_width=32, tile_height=32)
    tw = max(1, int(cfg.tile_width))
    th = max(1, int(cfg.tile_height))

    try:
        with Image.open(source_path) as raw_img:
            src_img = raw_img.convert("RGBA")
    except Exception as exc:
        raise TilesetExportError(f"Failed to open tileset image: {exc}") from exc

    img_w, img_h = src_img.size
    grid = cfg.compute_grid(img_w, img_h)
    grid_cols, grid_rows = int(grid["cols"]), int(grid["rows"])
    if grid_cols <= 0 or grid_rows <= 0:
        raise TilesetExportError("Tileset image is smaller than a single tile.")

    if selected_cells is not None:
        cells = sorted(
            {
                (int(c), int(r))
                for c, r in selected_cells
                if 0 <= int(c) < grid_cols and 0 <= int(r) < grid_rows
            },
            key=lambda cr: (cr[1], cr[0]),
        )
    else:
        cells = [(c, r) for r in range(grid_rows) for c in range(grid_cols)]

    if not cells:
        raise TilesetExportError("No selected tiles to export.")

    min_c = min(c for c, _ in cells)
    max_c = max(c for c, _ in cells)
    min_r = min(r for _, r in cells)
    max_r = max(r for _, r in cells)
    cols_span = max_c - min_c + 1
    rows_span = max_r - min_r + 1
    out_w = cols_span * tw
    out_h = rows_span * th

    canvas = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
    total = len(cells)
    if progress_callback is not None:
        progress_callback(0, total)

    for idx, (c, r) in enumerate(cells, start=1):
        if cancel_check is not None and cancel_check():
            return TilesetExportResult(
                output_path=os.path.abspath(output_png_path),
                total_cells=total,
                exported_count=0,
                skipped_empty_count=0,
                cols=cols_span,
                rows=rows_span,
                tile_width=tw,
                tile_height=th,
                cancelled=True,
                export_mode=EXPORT_MODE_SINGLE_IMAGE,
                output_width=out_w,
                output_height=out_h,
            )
        sx, sy, sw, sh = cfg.get_tile_rect(c, r)
        if sx + sw <= img_w and sy + sh <= img_h:
            crop = src_img.crop((sx, sy, sx + sw, sy + sh))
            canvas.paste(crop, ((c - min_c) * tw, (r - min_r) * th))
        if progress_callback is not None and (idx == total or idx % 16 == 0):
            progress_callback(idx, total)

    output_abs = os.path.abspath(output_png_path)
    parent_dir = os.path.dirname(output_abs)
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)
    tmp_path: Optional[str] = None
    try:
        fd, tmp_path = tempfile.mkstemp(
            prefix=".tileset_single_",
            suffix=".png.tmp",
            dir=parent_dir or None,
        )
        os.close(fd)
        canvas.save(tmp_path, format="PNG")
        os.replace(tmp_path, output_abs)
        tmp_path = None
    except Exception as exc:
        _safe_remove(tmp_path)
        raise TilesetExportError(f"Failed to save PNG image: {exc}") from exc

    return TilesetExportResult(
        output_path=output_abs,
        total_cells=total,
        exported_count=1,
        skipped_empty_count=0,
        cols=cols_span,
        rows=rows_span,
        tile_width=tw,
        tile_height=th,
        cancelled=False,
        export_mode=EXPORT_MODE_SINGLE_IMAGE,
        output_width=out_w,
        output_height=out_h,
    )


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


def _resolve_layers_to_render(
    project: object,
    layer_mode: str,
    *,
    layer_id: Optional[str] = None,
    layer_ids: Optional[Iterable[str]] = None,
) -> List[Tuple[object, float]]:
    """
    Resolves `(layer, effective_opacity)` tuples in original ascending map order
    without ever modifying project layer visibility, order, or properties.

    Supported modes:
    - 'all_visible': all visible non-group layers.
    - 'active_layer': the active layer (or `layer_id` if explicitly passed).
    - 'selected_layer': single layer matching `layer_id` (even if hidden).
    - 'selected_layers': arbitrary subset matching `layer_ids` (even if hidden),
      strictly preserved in ascending project layer order.
    """
    if layer_mode not in ("all_visible", "active_layer", "selected_layer", "selected_layers"):
        raise TilesetExportError(f"Unsupported layer mode: {layer_mode}")

    layers_to_render: List[Tuple[object, float]] = []
    all_layers = [
        lyr for lyr in getattr(project, "layers", []) if not getattr(lyr, "is_group", False)
    ]

    if layer_mode == "all_visible":
        for lyr in all_layers:
            if project.get_effective_visible(lyr):
                layers_to_render.append((lyr, project.get_effective_opacity(lyr)))
    elif layer_mode == "active_layer":
        target = None
        if layer_id:
            target = next((l for l in all_layers if l.id == layer_id), None)
        if target is None and hasattr(project, "get_active_layer"):
            cand = project.get_active_layer()
            if cand is not None and not getattr(cand, "is_group", False):
                target = cand
        if target is None:
            raise TilesetExportError("Active layer not found.")
        layers_to_render.append((target, project.get_effective_opacity(target)))
    elif layer_mode == "selected_layer":
        target = next((l for l in all_layers if l.id == layer_id), None)
        if target is None:
            raise TilesetExportError(f"Selected layer not found: {layer_id}")
        layers_to_render.append((target, project.get_effective_opacity(target)))
    else:  # selected_layers
        wanted = {str(lid) for lid in (layer_ids or []) if lid}
        if not wanted:
            raise TilesetExportError("No layers selected for export.")
        # Iterate project layers in original ascending order so selection order
        # never alters compositing order.
        for lyr in all_layers:
            if lyr.id in wanted:
                layers_to_render.append((lyr, project.get_effective_opacity(lyr)))
        if not layers_to_render:
            raise TilesetExportError("No matching layers found for export.")

    return layers_to_render


def render_map_selection_image(
    project: object,
    render_engine: object,
    selected_cells: Iterable[Tuple[int, int]],
    *,
    layer_mode: str = "all_visible",
    layer_id: Optional[str] = None,
    layer_ids: Optional[Iterable[str]] = None,
) -> Tuple[object, int, int, int, int, int]:
    """
    Renders ONLY the selected map cells into a single tightly-bounded transparent
    QImage preserving exact spatial placement (irregular holes stay transparent,
    zero full-map rendering, zero grid/UI overlays).
    Returns `(qimage, cols_span, rows_span, tile_w, tile_h, total_cells)`.
    """
    from PyQt6.QtCore import QRect, QRectF, Qt
    from PyQt6.QtGui import QImage, QPainter, QRegion

    map_w = int(getattr(project, "map_width", 0))
    map_h = int(getattr(project, "map_height", 0))
    tile_w = int(getattr(project, "tile_width", getattr(project, "tile_size", 32)) or 32)
    tile_h = int(getattr(project, "tile_height", getattr(project, "tile_size", 32)) or 32)

    cells = _sorted_valid_map_cells(selected_cells, map_w, map_h)
    if not cells:
        raise TilesetExportError("No selected tiles to export.")

    layers_to_render = _resolve_layers_to_render(
        project, layer_mode, layer_id=layer_id, layer_ids=layer_ids
    )

    min_c = min(c for c, _ in cells)
    max_c = max(c for c, _ in cells)
    min_r = min(r for _, r in cells)
    max_r = max(r for _, r in cells)
    cols_span = max_c - min_c + 1
    rows_span = max_r - min_r + 1
    out_w = cols_span * tile_w
    out_h = rows_span * tile_h

    out_img = QImage(out_w, out_h, QImage.Format.Format_ARGB32_Premultiplied)
    out_img.fill(Qt.GlobalColor.transparent)

    painter = QPainter(out_img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)

    # For irregular selections, clip strictly to the exact selected cells so unselected
    # gaps inside the bounding box remain 100% transparent.
    if len(cells) < cols_span * rows_span:
        clip_region = QRegion()
        for c, r in cells:
            clip_region = clip_region.united(
                QRect((c - min_c) * tile_w, (r - min_r) * tile_h, tile_w, tile_h)
            )
        painter.setClipRegion(clip_region)

    painter.translate(-min_c * tile_w, -min_r * tile_h)
    clip_rect = QRectF(min_c * tile_w, min_r * tile_h, out_w, out_h)
    for lyr, eff_opacity in layers_to_render:
        render_engine.render_layer(painter, lyr, project, eff_opacity, clip_rect=clip_rect)
    painter.end()

    return out_img, cols_span, rows_span, tile_w, tile_h, len(cells)


def export_map_selected_tiles(
    project: object,
    render_engine: object,
    selected_cells: Iterable[Tuple[int, int]],
    output_path: str,
    *,
    output_format: str = "folder",
    export_mode: str = EXPORT_MODE_INDIVIDUAL,
    layer_mode: str = "all_visible",
    layer_id: Optional[str] = None,
    layer_ids: Optional[Iterable[str]] = None,
    filename_prefix: str = "tile",
    include_empty: bool = False,
    progress_callback: Optional[Callable[[int, int], None]] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> TilesetExportResult:
    """
    Exports selected map cells either as:
    - `export_mode='individual'`: individual lossless PNGs (folder or ZIP archive).
    - `export_mode='single_image'`: one combined lossless PNG preserving exact spatial
      grid placement (with transparent holes for irregular selections).
    """
    from PyQt6.QtCore import QRectF, Qt
    from PyQt6.QtGui import QImage, QPainter

    if not output_path:
        raise TilesetExportError("Output path is empty.")
    if export_mode not in (EXPORT_MODE_INDIVIDUAL, EXPORT_MODE_SINGLE_IMAGE):
        raise TilesetExportError(f"Unsupported export mode: {export_mode}")

    if export_mode == EXPORT_MODE_SINGLE_IMAGE:
        if progress_callback is not None:
            progress_callback(0, 1)
        out_img, cols_span, rows_span, tile_w, tile_h, total_cells = render_map_selection_image(
            project,
            render_engine,
            selected_cells,
            layer_mode=layer_mode,
            layer_id=layer_id,
            layer_ids=layer_ids,
        )
        output_abs = os.path.abspath(output_path)
        parent_dir = os.path.dirname(output_abs)
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)
        tmp_png: Optional[str] = None
        try:
            png_bytes = qimage_to_png_bytes(out_img)
            fd, tmp_png = tempfile.mkstemp(
                prefix=".map_single_export_",
                suffix=".png.tmp",
                dir=parent_dir or None,
            )
            os.close(fd)
            with open(tmp_png, "wb") as f:
                f.write(png_bytes)
            os.replace(tmp_png, output_abs)
            tmp_png = None
        except Exception as exc:
            _safe_remove(tmp_png)
            raise TilesetExportError(f"Failed to export single PNG image: {exc}") from exc
        if progress_callback is not None:
            progress_callback(1, 1)
        return TilesetExportResult(
            output_path=output_abs,
            total_cells=total_cells,
            exported_count=1,
            skipped_empty_count=0,
            cols=cols_span,
            rows=rows_span,
            tile_width=tile_w,
            tile_height=tile_h,
            cancelled=False,
            export_mode=EXPORT_MODE_SINGLE_IMAGE,
            output_width=out_img.width(),
            output_height=out_img.height(),
        )

    if output_format not in ("folder", "zip"):
        raise TilesetExportError(f"Unsupported output format: {output_format}")

    map_w = int(getattr(project, "map_width", 0))
    map_h = int(getattr(project, "map_height", 0))
    tile_w = int(getattr(project, "tile_width", getattr(project, "tile_size", 32)) or 32)
    tile_h = int(getattr(project, "tile_height", getattr(project, "tile_size", 32)) or 32)

    cells_to_export = _sorted_valid_map_cells(selected_cells, map_w, map_h)
    if not cells_to_export:
        raise TilesetExportError("No selected tiles to export.")

    # Resolve layers to render without modifying project state
    layers_to_render = _resolve_layers_to_render(
        project, layer_mode, layer_id=layer_id, layer_ids=layer_ids
    )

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
