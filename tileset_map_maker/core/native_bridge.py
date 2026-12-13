# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Explicit bridge between Python/PyQt6 and the compiled Rust Core (`tmm_native`).

This module loads the compiled PyO3 extension (`tmm_native`) and exposes a
transparent status API (`get_native_status()`) so diagnostics, tests, and the
UI always know whether the Rust Core is active, which version/thread count it
runs, or the exact load error if a fallback to Python is active.
"""

from __future__ import annotations

import logging
import os
import time
from typing import Any, Dict, Optional

from PyQt6.QtGui import QImage

logger = logging.getLogger(__name__)

_NATIVE_MODULE: Any = None
_NATIVE_LOAD_ERROR: Optional[str] = None
_NATIVE_LOADED_FROM: Optional[str] = None
_NATIVE_FORCE_DISABLED: bool = os.environ.get("TMM_DISABLE_NATIVE", "").strip().lower() in {
    "1",
    "true",
    "yes",
}


def _load_native() -> Any:
    global _NATIVE_MODULE, _NATIVE_LOAD_ERROR, _NATIVE_LOADED_FROM
    if _NATIVE_FORCE_DISABLED:
        _NATIVE_LOAD_ERROR = "Disabled via TMM_DISABLE_NATIVE environment variable"
        logger.warning("Rust Core (tmm_native) explicitly disabled via TMM_DISABLE_NATIVE.")
        return None

    errors = []
    for mod_name in ("tileset_map_maker.tmm_native", "tmm_native"):
        try:
            mod = __import__(mod_name, fromlist=["*"])
            _NATIVE_MODULE = mod
            _NATIVE_LOADED_FROM = getattr(mod, "__file__", mod_name)
            _NATIVE_LOAD_ERROR = None
            logger.info(
                "Loaded Rust Core tmm_native v%s (%d Rayon threads) from %s",
                getattr(mod, "__version__", "unknown"),
                mod.rayon_num_threads() if hasattr(mod, "rayon_num_threads") else 1,
                _NATIVE_LOADED_FROM,
            )
            return mod
        except Exception as exc:
            errors.append(f"{mod_name}: {exc}")

    _NATIVE_MODULE = None
    _NATIVE_LOAD_ERROR = "; ".join(errors)
    logger.warning(
        "Rust Core (tmm_native) unavailable; falling back to Python engine. Details: %s",
        _NATIVE_LOAD_ERROR,
    )
    return None


tmm_native: Any = _load_native()


def is_native_active() -> bool:
    """Return True when the compiled Rust Core extension is loaded and active."""
    return tmm_native is not None


def get_native_module() -> Any:
    """Return the loaded `tmm_native` module or None if unavailable."""
    return tmm_native


def get_native_status() -> Dict[str, Any]:
    """Return explicit runtime diagnostics for the Rust Core extension."""
    if tmm_native is not None:
        return {
            "active": True,
            "engine": "rust",
            "version": str(getattr(tmm_native, "__version__", "unknown")),
            "rayon_threads": int(tmm_native.rayon_num_threads())
            if hasattr(tmm_native, "rayon_num_threads")
            else 1,
            "loaded_from": _NATIVE_LOADED_FROM,
            "error": None,
            "forced_disabled": False,
        }
    return {
        "active": False,
        "engine": "python_fallback",
        "version": None,
        "rayon_threads": 0,
        "loaded_from": None,
        "error": _NATIVE_LOAD_ERROR,
        "forced_disabled": _NATIVE_FORCE_DISABLED,
    }


def qimage_to_rgba_bytes(image: QImage) -> bytes:
    """Extract tightly packed RGBA8888 bytes from a QImage, respecting stride."""
    if image.isNull() or image.width() <= 0 or image.height() <= 0:
        return b""
    rgba = (
        image
        if image.format() == QImage.Format.Format_RGBA8888
        else image.convertToFormat(QImage.Format.Format_RGBA8888)
    )
    w = rgba.width()
    h = rgba.height()
    bpl = rgba.bytesPerLine()
    row_bytes = w * 4
    ptr = rgba.constBits()
    ptr.setsize(bpl * h)
    raw = bytes(ptr)
    if bpl == row_bytes:
        return raw
    # Strip Qt row padding to tightly packed RGBA8888
    out = bytearray(row_bytes * h)
    for y in range(h):
        src_start = y * bpl
        dst_start = y * row_bytes
        out[dst_start : dst_start + row_bytes] = raw[src_start : src_start + row_bytes]
    return bytes(out)


def rgba_bytes_to_qimage(data: bytes, width: int, height: int) -> QImage:
    """Create an owning Format_ARGB32 QImage from tightly packed RGBA8888 bytes."""
    if width <= 0 or height <= 0 or not data:
        return QImage()
    img = QImage(data, width, height, width * 4, QImage.Format.Format_RGBA8888)
    # .convertToFormat makes a deep copy owning its memory buffer
    return img.convertToFormat(QImage.Format.Format_ARGB32)


class OperationTimer:
    """Lightweight recorder for recent engine operation timings (diagnostics)."""

    _recent: Dict[str, float] = {}

    @classmethod
    def record(cls, name: str, elapsed_ms: float) -> None:
        cls._recent[name] = round(float(elapsed_ms), 3)

    @classmethod
    def snapshot(cls) -> Dict[str, float]:
        return dict(cls._recent)

    def __init__(self, name: str):
        self._name = name
        self._t0 = 0.0

    def __enter__(self) -> "OperationTimer":
        self._t0 = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.record(self._name, (time.perf_counter() - self._t0) * 1000.0)
