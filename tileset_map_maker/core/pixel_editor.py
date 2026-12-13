# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""
Shared pixel-art editing engine and non-destructive per-tile pixel edit helpers
for TileSet Map Maker.

Used by both:
- Edit Source Tiles (modifying tileset PNGs or saving as new tilesets)
- Edit Map Pixels (non-destructive per-instance masks & pixel overrides on MapItem)
"""
import base64
import hashlib
import io
from collections import deque
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from PIL import Image
from PyQt6.QtCore import QPoint, QRect, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap, QTransform

from .native_bridge import (
    OperationTimer,
    get_native_module,
    qimage_to_rgba_bytes,
    rgba_bytes_to_qimage,
)


# ==============================================================================
# NON-DESTRUCTIVE PIXEL EDITS SERIALIZATION & COMPOSITING
# ==============================================================================
def _qimage_to_png_b64(img: QImage) -> str:
    rgba = img.convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = rgba.width(), rgba.height()
    bpl = rgba.bytesPerLine()
    ptr = rgba.constBits()
    ptr.setsize(bpl * h)
    pil = Image.frombuffer("RGBA", (w, h), bytes(ptr), "raw", "RGBA", bpl, 1)
    buf = io.BytesIO()
    pil.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _png_b64_to_qimage(b64_str: str) -> Optional[QImage]:
    if not b64_str or not isinstance(b64_str, str):
        return None
    try:
        raw = base64.b64decode(b64_str.encode("ascii"))
        img = QImage()
        if img.loadFromData(raw, "PNG") and not img.isNull():
            return img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    except Exception:
        pass
    return None


def has_pixel_edits(pixel_edits: Optional[Dict[str, Any]]) -> bool:
    """Returns True if a MapItem pixel_edits dict contains actual mask or paint data."""
    if not isinstance(pixel_edits, dict):
        return False
    return bool(pixel_edits.get("mask_png") or pixel_edits.get("paint_png"))


def pixel_edits_cache_key(pixel_edits: Optional[Dict[str, Any]]) -> str:
    """Returns a compact, deterministic cache digest for RenderEngine._tile_pixmap_cache."""
    if not has_pixel_edits(pixel_edits):
        return ""
    h = hashlib.blake2b(digest_size=12)
    h.update(str(pixel_edits.get("mask_png", "")).encode("ascii", errors="ignore"))
    h.update(b"|")
    h.update(str(pixel_edits.get("paint_png", "")).encode("ascii", errors="ignore"))
    h.update(b"|")
    h.update(str(pixel_edits.get("frame_index", "")).encode("ascii", errors="ignore"))
    return h.hexdigest()


def apply_pixel_edits_to_qimage(
    source_img: QImage,
    pixel_edits: Optional[Dict[str, Any]],
    *,
    current_frame_index: Optional[int] = None,
) -> QImage:
    """
    Applies non-destructive `pixel_edits` (alpha mask + RGBA pixel overrides)
    onto a copy of `source_img` using exact nearest-neighbor pixel operations.
    Never modifies `source_img`.
    """
    base = source_img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    if not has_pixel_edits(pixel_edits):
        return base

    # Respect animated tile per-frame targeting if configured
    apply_all = bool(pixel_edits.get("apply_all_frames", True))
    target_frame = pixel_edits.get("frame_index")
    if (
        not apply_all
        and target_frame is not None
        and current_frame_index is not None
        and int(target_frame) != int(current_frame_index)
    ):
        return base

    out = base.copy()
    mask_b64 = pixel_edits.get("mask_png")
    paint_b64 = pixel_edits.get("paint_png")

    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)

    if mask_b64:
        mask_img = _png_b64_to_qimage(mask_b64)
        if mask_img is not None:
            if mask_img.size() != out.size():
                mask_img = mask_img.scaled(
                    out.size(),
                    Qt.AspectRatioMode.IgnoreAspectRatio,
                    Qt.TransformationMode.FastTransformation,
                )
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
            painter.drawImage(0, 0, mask_img)

    if paint_b64:
        paint_img = _png_b64_to_qimage(paint_b64)
        if paint_img is not None:
            if paint_img.size() != out.size():
                paint_img = paint_img.scaled(
                    out.size(),
                    Qt.AspectRatioMode.IgnoreAspectRatio,
                    Qt.TransformationMode.FastTransformation,
                )
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            painter.drawImage(0, 0, paint_img)

    painter.end()
    return out


def apply_pixel_edits_to_pixmap(
    source_pixmap: QPixmap,
    pixel_edits: Optional[Dict[str, Any]],
    *,
    current_frame_index: Optional[int] = None,
) -> QPixmap:
    """Applies non-destructive `pixel_edits` onto a QPixmap and returns a new QPixmap."""
    if not has_pixel_edits(pixel_edits):
        return source_pixmap
    img = apply_pixel_edits_to_qimage(
        source_pixmap.toImage(),
        pixel_edits,
        current_frame_index=current_frame_index,
    )
    return QPixmap.fromImage(img)


def build_pixel_edits_from_diff(
    original_img: QImage,
    edited_img: QImage,
    *,
    apply_all_frames: bool = True,
    frame_index: Optional[int] = None,
    source_sig: Optional[Sequence[Any]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Computes a compact non-destructive `pixel_edits` dictionary by diffing
    `edited_img` against `original_img`:
    - Unchanged pixels: mask alpha=255, paint alpha=0.
    - Erased pixels (edited alpha==0 where original alpha>0): mask alpha=0, paint alpha=0.
    - Modified/painted pixels: mask alpha=0, paint = edited RGBA pixel.
    Returns None if `edited_img` is pixel-identical to `original_img` (zero bloat!).
    """
    orig = original_img.convertToFormat(QImage.Format.Format_RGBA8888)
    edit = edited_img.convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = edit.width(), edit.height()
    if w <= 0 or h <= 0:
        return None
    if orig.width() != w or orig.height() != h:
        orig = orig.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.FastTransformation)

    native = get_native_module()
    if native is not None:
        with OperationTimer("pixel_diff"):
            orig_bytes = qimage_to_rgba_bytes(orig)
            edit_bytes = qimage_to_rgba_bytes(edit)
            any_masked, any_painted, mask_bytes, paint_bytes = native.diff_rgba_buffers(
                orig_bytes, edit_bytes, w, h
            )
        if not any_masked and not any_painted:
            return None
        result: Dict[str, Any] = {
            "v": 1,
            "w": w,
            "h": h,
            "apply_all_frames": bool(apply_all_frames),
        }
        if frame_index is not None:
            result["frame_index"] = int(frame_index)
        if source_sig is not None:
            result["source_sig"] = list(source_sig)
        if any_masked:
            m_pil = Image.frombuffer("RGBA", (w, h), mask_bytes, "raw", "RGBA", w * 4, 1)
            mb = io.BytesIO()
            m_pil.save(mb, format="PNG")
            result["mask_png"] = base64.b64encode(mb.getvalue()).decode("ascii")
        if any_painted:
            p_pil = Image.frombuffer("RGBA", (w, h), paint_bytes, "raw", "RGBA", w * 4, 1)
            pb = io.BytesIO()
            p_pil.save(pb, format="PNG")
            result["paint_png"] = base64.b64encode(pb.getvalue()).decode("ascii")
        return result

    orig_ptr = orig.constBits()
    orig_ptr.setsize(orig.bytesPerLine() * h)
    orig_raw = bytes(orig_ptr)

    edit_ptr = edit.constBits()
    edit_ptr.setsize(edit.bytesPerLine() * h)
    edit_raw = bytes(edit_ptr)

    obpl = orig.bytesPerLine()
    ebpl = edit.bytesPerLine()

    any_masked = False
    any_painted = False
    mask_buf = bytearray(b"\xff" * (w * h * 4))
    paint_buf = bytearray(w * h * 4)

    for y in range(h):
        o_row = y * obpl
        e_row = y * ebpl
        dst_row = y * w * 4
        for x in range(w):
            oi = o_row + x * 4
            ei = e_row + x * 4
            or_, og, ob, oa = orig_raw[oi], orig_raw[oi + 1], orig_raw[oi + 2], orig_raw[oi + 3]
            er, eg, eb, ea = edit_raw[ei], edit_raw[ei + 1], edit_raw[ei + 2], edit_raw[ei + 3]
            if oa == 0 and ea == 0:
                continue
            if or_ == er and og == eg and ob == eb and oa == ea:
                continue
            di = dst_row + x * 4
            # Hide original pixel in mask
            mask_buf[di + 3] = 0
            any_masked = True
            if ea > 0:
                paint_buf[di] = er
                paint_buf[di + 1] = eg
                paint_buf[di + 2] = eb
                paint_buf[di + 3] = ea
                any_painted = True

    if not any_masked and not any_painted:
        return None

    result: Dict[str, Any] = {
        "v": 1,
        "w": w,
        "h": h,
        "apply_all_frames": bool(apply_all_frames),
    }
    if frame_index is not None:
        result["frame_index"] = int(frame_index)
    if source_sig is not None:
        result["source_sig"] = list(source_sig)

    if any_masked:
        m_pil = Image.frombuffer("RGBA", (w, h), bytes(mask_buf), "raw", "RGBA", w * 4, 1)
        mb = io.BytesIO()
        m_pil.save(mb, format="PNG")
        result["mask_png"] = base64.b64encode(mb.getvalue()).decode("ascii")
    if any_painted:
        p_pil = Image.frombuffer("RGBA", (w, h), bytes(paint_buf), "raw", "RGBA", w * 4, 1)
        pb = io.BytesIO()
        p_pil.save(pb, format="PNG")
        result["paint_png"] = base64.b64encode(pb.getvalue()).decode("ascii")
    return result


def transform_qimage_for_item(img: QImage, rotation: float, flip_x: bool, flip_y: bool) -> QImage:
    """Applies a MapItem's rotation/flip onto a QImage using exact nearest-neighbor pixels."""
    out = img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    if flip_x or flip_y:
        out = out.mirrored(flip_x, flip_y)
    rot = round(rotation) % 360
    if rot != 0:
        out = out.transformed(QTransform().rotate(rot), Qt.TransformationMode.FastTransformation)
    return out


def inverse_transform_qimage_for_item(img: QImage, rotation: float, flip_x: bool, flip_y: bool) -> QImage:
    """Inverts a MapItem's rotation/flip to map edited canvas pixels back to local tile space."""
    out = img.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    rot = round(rotation) % 360
    if rot != 0:
        out = out.transformed(QTransform().rotate(-rot), Qt.TransformationMode.FastTransformation)
    if flip_x or flip_y:
        out = out.mirrored(flip_x, flip_y)
    return out


# ==============================================================================
# SHARED PIXEL BRUSH FOOTPRINT & DRAWING ENGINE (ZERO-OFFSET PREVIEW == ACTION)
# ==============================================================================
def compute_brush_pixels(
    cx: int,
    cy: int,
    size: int,
    shape: str,
    width: int,
    height: int,
    selection_mask: Optional[Set[Tuple[int, int]]] = None,
) -> List[Tuple[int, int]]:
    """
    Single source of truth for pixel tool footprints (Pencil, Pixel Eraser,
    Restore Pixels). Used identically by hover preview and actual stroke drawing
    so preview and action never diverge by even 1 pixel.
    """
    sz = max(1, int(size))
    radius = (sz - 1) // 2
    extra = 1 if (sz % 2 == 0) else 0
    is_circle = (shape == "circle") and sz >= 3
    center_x = cx + (0.5 if extra else 0.0)
    center_y = cy + (0.5 if extra else 0.0)
    r_sq = (sz / 2.0) ** 2

    pixels: List[Tuple[int, int]] = []
    has_sel = bool(selection_mask)
    for dy in range(-radius, radius + extra + 1):
        py = cy + dy
        if not (0 <= py < height):
            continue
        for dx in range(-radius, radius + extra + 1):
            px = cx + dx
            if not (0 <= px < width):
                continue
            if is_circle:
                if (px - center_x) ** 2 + (py - center_y) ** 2 > r_sq:
                    continue
            if has_sel and (px, py) not in selection_mask:
                continue
            pixels.append((px, py))
    return pixels


def bresenham_line(x0: int, y0: int, x1: int, y1: int) -> List[Tuple[int, int]]:
    """Integer Bresenham line algorithm for gap-free continuous pixel strokes."""
    points: List[Tuple[int, int]] = []
    dx = abs(x1 - x0)
    dy = -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    x, y = x0, y0
    while True:
        points.append((x, y))
        if x == x1 and y == y1:
            break
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x += sx
        if e2 <= dx:
            err += dx
            y += sy
    return points


class PixelEditorEngine:
    """
    Core stateful pixel-editing engine for a single active editable QImage
    (with its immutable `original_image` reference for non-destructive restore),
    selection mask, clipboard, and stroke-level Undo/Redo history.
    """

    MAX_HISTORY = 64

    def __init__(self, image: QImage, original_image: Optional[QImage] = None):
        self.image: QImage = image.convertToFormat(QImage.Format.Format_ARGB32)
        self.original_image: QImage = (
            original_image.convertToFormat(QImage.Format.Format_ARGB32)
            if original_image is not None
            else self.image.copy()
        )
        self.selection: Set[Tuple[int, int]] = set()
        self.clipboard_image: Optional[QImage] = None
        self.clipboard_origin: Tuple[int, int] = (0, 0)

        self._undo_stack: List[QImage] = []
        self._redo_stack: List[QImage] = []
        self._stroke_snapshot: Optional[QImage] = None

    @property
    def width(self) -> int:
        return self.image.width()

    @property
    def height(self) -> int:
        return self.image.height()

    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    def can_redo(self) -> bool:
        return bool(self._redo_stack)

    def begin_stroke(self) -> None:
        """Captures a single snapshot before a continuous drag stroke."""
        if self._stroke_snapshot is None:
            self._stroke_snapshot = self.image.copy()

    def end_stroke(self) -> bool:
        """Commits the stroke as a single Undo step if pixels changed."""
        if self._stroke_snapshot is None:
            return False
        before = self._stroke_snapshot
        self._stroke_snapshot = None
        if before == self.image:
            return False
        self._push_undo(before)
        return True

    def _push_undo(self, before_img: QImage) -> None:
        self._undo_stack.append(before_img)
        if len(self._undo_stack) > self.MAX_HISTORY:
            self._undo_stack.pop(0)
        self._redo_stack.clear()

    def undo(self) -> bool:
        if not self._undo_stack:
            return False
        self._redo_stack.append(self.image.copy())
        self.image = self._undo_stack.pop()
        return True

    def redo(self) -> bool:
        if not self._redo_stack:
            return False
        self._undo_stack.append(self.image.copy())
        self.image = self._redo_stack.pop()
        return True

    def apply_brush_at(
        self,
        cx: int,
        cy: int,
        mode: str,
        size: int,
        shape: str,
        color: Optional[QColor] = None,
    ) -> int:
        """
        Applies 'pencil', 'eraser', or 'restore' using `compute_brush_pixels`.
        Returns the number of modified pixels.
        """
        pixels = compute_brush_pixels(
            cx, cy, size, shape, self.width, self.height, self.selection or None
        )
        changed = 0
        if mode == "eraser":
            clear = QColor(0, 0, 0, 0)
            for px, py in pixels:
                if self.image.pixelColor(px, py).alpha() != 0:
                    self.image.setPixelColor(px, py, clear)
                    changed += 1
        elif mode == "restore":
            for px, py in pixels:
                orig_c = self.original_image.pixelColor(px, py)
                if self.image.pixelColor(px, py) != orig_c:
                    self.image.setPixelColor(px, py, orig_c)
                    changed += 1
        elif mode == "pencil" and color is not None:
            for px, py in pixels:
                if self.image.pixelColor(px, py) != color:
                    self.image.setPixelColor(px, py, color)
                    changed += 1
        return changed

    def apply_stroke_line(
        self,
        x0: int,
        y0: int,
        x1: int,
        y1: int,
        mode: str,
        size: int,
        shape: str,
        color: Optional[QColor] = None,
    ) -> int:
        """Applies continuous gap-free stroke between two pixel coordinates."""
        total = 0
        for px, py in bresenham_line(x0, y0, x1, y1):
            total += self.apply_brush_at(px, py, mode, size, shape, color=color)
        return total

    def flood_fill(self, sx: int, sy: int, fill_color: QColor, tolerance: int = 0) -> int:
        """Connected-component flood fill with alpha, tolerance, and selection support."""
        if not (0 <= sx < self.width and 0 <= sy < self.height):
            return 0
        if self.selection and (sx, sy) not in self.selection:
            return 0

        target = self.image.pixelColor(sx, sy)
        if target == fill_color and tolerance == 0:
            return 0

        before = self.image.copy()
        tol = max(0, int(tolerance))

        native = get_native_module()
        if native is not None:
            with OperationTimer("pixel_flood_fill"):
                w, h = self.width, self.height
                rgba_in = qimage_to_rgba_bytes(self.image)
                sel_mask: Optional[bytes] = None
                if self.selection:
                    mask_arr = bytearray(w * h)
                    for px, py in self.selection:
                        if 0 <= px < w and 0 <= py < h:
                            mask_arr[py * w + px] = 1
                    sel_mask = bytes(mask_arr)
                changed, out_rgba = native.pixel_flood_fill_rgba(
                    rgba_in,
                    w,
                    h,
                    int(sx),
                    int(sy),
                    fill_color.red(),
                    fill_color.green(),
                    fill_color.blue(),
                    fill_color.alpha(),
                    tol,
                    sel_mask,
                )
            if changed > 0:
                self.image = rgba_bytes_to_qimage(out_rgba, w, h)
                if before != self.image:
                    self._push_undo(before)
            return int(changed)

        tr_, tg, tb, ta = target.red(), target.green(), target.blue(), target.alpha()

        def _matches(c: QColor) -> bool:
            if tol == 0:
                return c.red() == tr_ and c.green() == tg and c.blue() == tb and c.alpha() == ta
            return (
                abs(c.red() - tr_) <= tol
                and abs(c.green() - tg) <= tol
                and abs(c.blue() - tb) <= tol
                and abs(c.alpha() - ta) <= tol
            )

        visited: Set[Tuple[int, int]] = {(sx, sy)}
        q: deque[Tuple[int, int]] = deque([(sx, sy)])
        changed = 0
        has_sel = bool(self.selection)

        while q:
            x, y = q.popleft()
            self.image.setPixelColor(x, y, fill_color)
            changed += 1
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if not (0 <= nx < self.width and 0 <= ny < self.height):
                    continue
                if (nx, ny) in visited:
                    continue
                if has_sel and (nx, ny) not in self.selection:
                    continue
                if _matches(self.image.pixelColor(nx, ny)):
                    visited.add((nx, ny))
                    q.append((nx, ny))

        if changed > 0 and before != self.image:
            self._push_undo(before)
        return changed

    def restore_region(self, region: Optional[Set[Tuple[int, int]]] = None) -> int:
        """Restores original pixels in `region` (or entire canvas if None)."""
        before = self.image.copy()
        changed = 0
        if region:
            for px, py in region:
                if 0 <= px < self.width and 0 <= py < self.height:
                    oc = self.original_image.pixelColor(px, py)
                    if self.image.pixelColor(px, py) != oc:
                        self.image.setPixelColor(px, py, oc)
                        changed += 1
        else:
            if self.image != self.original_image:
                self.image = self.original_image.copy()
                changed = self.width * self.height
        if changed > 0:
            self._push_undo(before)
        return changed

    def delete_selection(self) -> int:
        """Clears (sets alpha=0) all pixels inside the active selection."""
        if not self.selection:
            return 0
        before = self.image.copy()
        clear = QColor(0, 0, 0, 0)
        changed = 0
        for px, py in self.selection:
            if 0 <= px < self.width and 0 <= py < self.height:
                if self.image.pixelColor(px, py).alpha() != 0:
                    self.image.setPixelColor(px, py, clear)
                    changed += 1
        if changed > 0:
            self._push_undo(before)
        return changed

    def copy_selection(self) -> bool:
        """Copies selected pixels (or whole canvas if no selection) into internal clipboard."""
        coords = self.selection if self.selection else {
            (x, y) for y in range(self.height) for x in range(self.width)
        }
        if not coords:
            return False
        min_x = min(x for x, _ in coords)
        max_x = max(x for x, _ in coords)
        min_y = min(y for _, y in coords)
        max_y = max(y for _, y in coords)
        buf = QImage(max_x - min_x + 1, max_y - min_y + 1, QImage.Format.Format_ARGB32)
        buf.fill(QColor(0, 0, 0, 0))
        for px, py in coords:
            buf.setPixelColor(px - min_x, py - min_y, self.image.pixelColor(px, py))
        self.clipboard_image = buf
        self.clipboard_origin = (min_x, min_y)
        return True

    def cut_selection(self) -> bool:
        if not self.copy_selection():
            return False
        self.delete_selection()
        return True

    def paste_clipboard(self, dest_x: Optional[int] = None, dest_y: Optional[int] = None) -> bool:
        if self.clipboard_image is None or self.clipboard_image.isNull():
            return False
        ox = self.clipboard_origin[0] if dest_x is None else int(dest_x)
        oy = self.clipboard_origin[1] if dest_y is None else int(dest_y)
        before = self.image.copy()
        cb = self.clipboard_image
        for y in range(cb.height()):
            py = oy + y
            if not (0 <= py < self.height):
                continue
            for x in range(cb.width()):
                px = ox + x
                if not (0 <= px < self.width):
                    continue
                c = cb.pixelColor(x, y)
                if c.alpha() > 0:
                    self.image.setPixelColor(px, py, c)
        if before != self.image:
            self._push_undo(before)
            return True
        return False

    def move_selection_pixels(self, dx: int, dy: int) -> bool:
        """Translates pixels inside `self.selection` by `(dx, dy)` and shifts the selection mask."""
        if not self.selection or (dx == 0 and dy == 0):
            return False
        before = self.image.copy()
        extracted = {
            (px, py): self.image.pixelColor(px, py)
            for px, py in self.selection
            if 0 <= px < self.width and 0 <= py < self.height
        }
        clear = QColor(0, 0, 0, 0)
        for px, py in extracted:
            self.image.setPixelColor(px, py, clear)
        new_sel: Set[Tuple[int, int]] = set()
        for (px, py), col in extracted.items():
            nx, ny = px + dx, py + dy
            if 0 <= nx < self.width and 0 <= ny < self.height:
                self.image.setPixelColor(nx, ny, col)
                new_sel.add((nx, ny))
        self.selection = new_sel
        if before != self.image:
            self._push_undo(before)
            return True
        return False

    def transform_region(self, op: str) -> bool:
        """
        Applies lossless pixel transform ('flip_h', 'flip_v', 'rot_90', 'rot_180', 'rot_270')
        to the active selection (centered in its bounding box) or the entire canvas.
        """
        before = self.image.copy()
        if not self.selection:
            if op == "flip_h":
                self.image = self.image.mirrored(True, False)
            elif op == "flip_v":
                self.image = self.image.mirrored(False, True)
            elif op in ("rot_90", "rot_180", "rot_270"):
                angle = {"rot_90": 90, "rot_180": 180, "rot_270": 270}[op]
                rotated = self.image.transformed(
                    QTransform().rotate(angle), Qt.TransformationMode.FastTransformation
                )
                if rotated.size() == self.image.size():
                    self.image = rotated
                else:
                    # Rectangular canvas: center rotated graphic cleanly without distortion
                    out = QImage(self.width, self.height, QImage.Format.Format_ARGB32)
                    out.fill(QColor(0, 0, 0, 0))
                    ox = (self.width - rotated.width()) // 2
                    oy = (self.height - rotated.height()) // 2
                    p = QPainter(out)
                    p.drawImage(ox, oy, rotated)
                    p.end()
                    self.image = out
        else:
            coords = [(x, y) for x, y in self.selection if 0 <= x < self.width and 0 <= y < self.height]
            if not coords:
                return False
            min_x = min(x for x, _ in coords)
            max_x = max(x for x, _ in coords)
            min_y = min(y for _, y in coords)
            max_y = max(y for _, y in coords)
            bw, bh = max_x - min_x + 1, max_y - min_y + 1
            sub = QImage(bw, bh, QImage.Format.Format_ARGB32)
            sub.fill(QColor(0, 0, 0, 0))
            clear = QColor(0, 0, 0, 0)
            for px, py in coords:
                sub.setPixelColor(px - min_x, py - min_y, self.image.pixelColor(px, py))
                self.image.setPixelColor(px, py, clear)
            if op == "flip_h":
                sub = sub.mirrored(True, False)
            elif op == "flip_v":
                sub = sub.mirrored(False, True)
            elif op in ("rot_90", "rot_180", "rot_270"):
                angle = {"rot_90": 90, "rot_180": 180, "rot_270": 270}[op]
                sub = sub.transformed(QTransform().rotate(angle), Qt.TransformationMode.FastTransformation)
            cx = min_x + (bw - sub.width()) // 2
            cy = min_y + (bh - sub.height()) // 2
            new_sel: Set[Tuple[int, int]] = set()
            for y in range(sub.height()):
                py = cy + y
                if not (0 <= py < self.height):
                    continue
                for x in range(sub.width()):
                    px = cx + x
                    if not (0 <= px < self.width):
                        continue
                    c = sub.pixelColor(x, y)
                    if c.alpha() > 0:
                        self.image.setPixelColor(px, py, c)
                        new_sel.add((px, py))
            self.selection = new_sel

        if before != self.image:
            self._push_undo(before)
            return True
        return False
