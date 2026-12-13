# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
import platform
import sys
import time
from collections import deque
from typing import Any, Deque, Dict, Optional

from ..version import APP_VERSION
from .native_bridge import OperationTimer, get_native_status


class PerformanceMetrics:
    """Lightweight rolling measurements for interactive editor operations."""

    def __init__(self, sample_limit: int = 60):
        self.sample_limit = max(1, sample_limit)
        self.render_ms: Deque[float] = deque(maxlen=self.sample_limit)
        self.visible_items: Deque[int] = deque(maxlen=self.sample_limit)
        self._render_started: Optional[float] = None
        self._drawn_items = 0

    def begin_render(self) -> None:
        self._render_started = time.perf_counter()
        self._drawn_items = 0

    def count_drawn_item(self) -> None:
        self._drawn_items += 1

    def end_render(self) -> float:
        if self._render_started is None:
            return 0.0
        duration_ms = (time.perf_counter() - self._render_started) * 1000.0
        self.render_ms.append(duration_ms)
        self.visible_items.append(self._drawn_items)
        self._render_started = None
        return duration_ms

    @property
    def last_render_ms(self) -> float:
        return self.render_ms[-1] if self.render_ms else 0.0

    @property
    def average_render_ms(self) -> float:
        return sum(self.render_ms) / len(self.render_ms) if self.render_ms else 0.0

    @property
    def estimated_fps(self) -> float:
        avg = self.average_render_ms
        return (1000.0 / avg) if avg > 0.001 else 0.0

    @staticmethod
    def process_memory_mb() -> float:
        # 1. Linux /proc/self/status (exact VmRSS)
        try:
            with open("/proc/self/status", "r", encoding="utf-8") as handle:
                for line in handle:
                    if line.startswith("VmRSS:"):
                        return round(int(line.split()[1]) / 1024.0, 2)
        except (OSError, ValueError):
            pass

        # 2. Windows GetProcessMemoryInfo via ctypes
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes

                class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                    _fields_ = [
                        ("cb", wintypes.DWORD),
                        ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t),
                        ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t),
                        ("PeakPagefileUsage", ctypes.c_size_t),
                    ]

                counters = PROCESS_MEMORY_COUNTERS()
                counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
                hproc = ctypes.windll.kernel32.GetCurrentProcess()
                if ctypes.windll.psapi.GetProcessMemoryInfo(
                    hproc, ctypes.byref(counters), counters.cb
                ):
                    return round(counters.WorkingSetSize / (1024.0 * 1024.0), 2)
            except Exception:
                pass

        # 3. POSIX fallback via resource.getrusage
        try:
            import resource

            rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            if sys.platform == "darwin":
                return round(rss / (1024.0 * 1024.0), 2)
            return round(rss / 1024.0, 2)
        except Exception:
            return 0.0

    @staticmethod
    def process_pss_mb() -> float:
        """Returns Proportional Set Size (PSS) in MB on Linux (0.0 if unavailable)."""
        try:
            with open("/proc/self/smaps_rollup", "r", encoding="utf-8") as handle:
                for line in handle:
                    if line.startswith("Pss:"):
                        return round(int(line.split()[1]) / 1024.0, 2)
        except (OSError, ValueError):
            pass
        return 0.0

    def summary(self) -> Dict[str, float | int]:
        return {
            "last_render_ms": round(self.last_render_ms, 3),
            "average_render_ms": round(self.average_render_ms, 3),
            "estimated_fps": round(self.estimated_fps, 1),
            "last_visible_items": self.visible_items[-1] if self.visible_items else 0,
            "memory_mb": self.process_memory_mb(),
            "pss_mb": self.process_pss_mb(),
            "samples": len(self.render_ms),
            "pid": os.getpid(),
        }


def build_performance_diagnostics(render_engine: Any = None) -> Dict[str, Any]:
    """Builds a comprehensive, non-intrusive performance diagnostics snapshot."""
    try:
        from PyQt6.QtCore import QT_VERSION_STR, PYQT_VERSION_STR
    except Exception:
        QT_VERSION_STR = "unknown"
        PYQT_VERSION_STR = "unknown"

    native_status = get_native_status()
    diag: Dict[str, Any] = {
        "app_version": APP_VERSION,
        "python_version": platform.python_version(),
        "qt_version": QT_VERSION_STR,
        "pyqt_version": PYQT_VERSION_STR,
        "os": platform.platform(),
        "cpu_threads": os.cpu_count() or 1,
        "process_memory_mb": PerformanceMetrics.process_memory_mb(),
        "native_engine": native_status,
        "render_backend": {
            "type": "qt_chunk_cached_raster",
            "chunk_caching_enabled": bool(
                getattr(render_engine, "chunk_caching_enabled", False)
            )
            if render_engine is not None
            else False,
            "gpu_opengl_widget": False,
            "reason": "32x32 QPixmap ChunkCache + viewport culling achieves <3ms/frame with exact pixel-art fidelity and full Wayland/multi-monitor/mixed-DPI stability.",
        },
        "recent_operations_ms": OperationTimer.snapshot(),
    }
    if render_engine is not None:
        if hasattr(render_engine, "metrics"):
            diag["render_metrics"] = render_engine.metrics.summary()
        if hasattr(render_engine, "get_cache_stats"):
            diag["cache_stats"] = render_engine.get_cache_stats()
    return diag
