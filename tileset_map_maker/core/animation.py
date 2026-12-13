# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Shared tile animation model and scheduler."""

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional

from PyQt6.QtCore import QObject, QTimer, Qt, pyqtSignal


@dataclass
class AnimationFrame:
    """One source image or variant used by an animated tile."""

    asset_id: str = ""
    source_x: int = 0
    source_y: int = 0
    source_w: int = 0
    source_h: int = 0
    duration_ms: int = 250
    autotile_id: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": getattr(self, "id", ""),
            "asset_id": self.asset_id,
            "source_x": int(self.source_x),
            "source_y": int(self.source_y),
            "source_w": int(self.source_w),
            "source_h": int(self.source_h),
            "duration_ms": max(1, int(self.duration_ms)),
            "autotile_id": self.autotile_id,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AnimationFrame":
        frame = cls(
            asset_id=str(data.get("asset_id", "")),
            source_x=int(data.get("source_x", 0)),
            source_y=int(data.get("source_y", 0)),
            source_w=int(data.get("source_w", 0)),
            source_h=int(data.get("source_h", 0)),
            duration_ms=max(1, int(data.get("duration_ms", 250))),
            autotile_id=str(data.get("autotile_id", "")),
        )
        frame.id = str(data.get("id", ""))
        return frame


@dataclass
class AnimationDefinition:
    """Backward-compatible, serializable animation definition."""

    enabled: bool = False
    frames: List[AnimationFrame] = field(default_factory=list)
    playback_mode: str = "loop"
    sync_mode: str = "global"
    speed: float = 1.0
    uniform_duration_ms: int = 250
    phase: int = 0
    preset_id: str = ""
    manual_frame: Optional[int] = None

    def normalize(self) -> "AnimationDefinition":
        self.playback_mode = (
            self.playback_mode if self.playback_mode in ("loop", "ping_pong", "once") else "loop"
        )
        self.sync_mode = (
            self.sync_mode
            if self.sync_mode in ("global", "preset", "area", "independent", "phase")
            else "global"
        )
        self.speed = max(0.05, float(self.speed))
        self.uniform_duration_ms = max(1, int(self.uniform_duration_ms))
        if self.frames:
            self.enabled = bool(self.enabled)
        else:
            self.enabled = False
        return self

    @property
    def frame_count(self) -> int:
        return len(self.frames)

    def apply_uniform_duration(self) -> None:
        for frame in self.frames:
            frame.duration_ms = self.uniform_duration_ms

    def to_dict(self) -> Dict[str, Any]:
        self.normalize()
        return {
            "enabled": bool(self.enabled),
            "frames": [frame.to_dict() for frame in self.frames],
            "playback_mode": self.playback_mode,
            "sync_mode": self.sync_mode,
            "speed": float(self.speed),
            "uniform_duration_ms": int(self.uniform_duration_ms),
            "phase": int(self.phase),
            "preset_id": self.preset_id,
            "manual_frame": self.manual_frame,
        }

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "AnimationDefinition":
        if not isinstance(data, dict):
            return cls()
        frames = [
            AnimationFrame.from_dict(frame)
            for frame in data.get("frames", [])
            if isinstance(frame, dict)
        ]
        return cls(
            enabled=bool(data.get("enabled", bool(frames))),
            frames=frames,
            playback_mode=str(data.get("playback_mode", data.get("mode", "loop"))),
            sync_mode=str(data.get("sync_mode", "global")),
            speed=float(data.get("speed", 1.0)),
            uniform_duration_ms=int(data.get("uniform_duration_ms", 250)),
            phase=int(data.get("phase", 0)),
            preset_id=str(data.get("preset_id", "")),
            manual_frame=data.get("manual_frame"),
        ).normalize()


class AnimationScheduler(QObject):
    """One shared monotonic clock for all visible animated tiles."""

    frame_changed = pyqtSignal(int)
    tick = pyqtSignal()

    def __init__(self, key: object = None, parent: Optional[QObject] = None):
        # Allow AnimationScheduler(parent) and AnimationScheduler() while also
        # keeping the small API convenient for tests.
        if isinstance(key, QObject) and parent is None:
            parent = key
            key = None
        super().__init__(parent)
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._on_timeout)
        self._started_at = time.monotonic()
        self._last_frame = -1
        self._enabled = True
        self._preview_frame: Optional[int] = None
        self._timer.start()

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = bool(value)
        if self._enabled:
            self._started_at = time.monotonic()
            self._timer.start()
        else:
            self._timer.stop()

    def play(self) -> None:
        self.enabled = True
        self._preview_frame = None

    def pause(self) -> None:
        self.enabled = False

    def stop(self) -> None:
        self.enabled = False
        self._preview_frame = 0

    def set_preview_frame(self, frame_index: Optional[int]) -> None:
        self._preview_frame = frame_index
        self.frame_changed.emit(-1 if frame_index is None else int(frame_index))
        self.tick.emit()

    def elapsed_ms(self) -> int:
        return int((time.monotonic() - self._started_at) * 1000.0)

    def reset(self) -> None:
        self._started_at = time.monotonic()
        self._last_frame = -1

    def frame_index(self, definition: Optional[Any], key: Any = None) -> int:
        if isinstance(definition, dict):
            definition = AnimationDefinition.from_dict(definition)
        if not isinstance(definition, AnimationDefinition):
            return 0
        if not definition.enabled or definition.frame_count == 0:
            return 0
        if definition.manual_frame is not None:
            return max(0, min(definition.frame_count - 1, int(definition.manual_frame)))
        if self._preview_frame is not None:
            return max(0, min(definition.frame_count - 1, int(self._preview_frame)))
        elapsed = self.elapsed_ms()
        durations = [max(1, int(f.duration_ms)) for f in definition.frames]
        if not definition.frames:
            return 0

        # Deterministic independent/phase modes offset by the stable item key.
        offset = 0
        if definition.sync_mode in ("independent", "phase"):
            if isinstance(key, tuple) and len(key) >= 2:
                offset = ((int(key[0]) * 73856093) ^ (int(key[1]) * 19349663)) % 100000
        offset += int(definition.phase)
        elapsed = max(0, elapsed + offset)

        total_ms = sum(durations)
        if not total_ms:
            return 0
        elapsed = int(elapsed / max(0.05, definition.speed))

        if definition.playback_mode == "once":
            position = elapsed
            if position >= total_ms:
                return definition.frame_count - 1
        elif definition.playback_mode == "ping_pong":
            cycle_ms = sum(durations) + sum(durations[:-1])
            if cycle_ms <= 0:
                return 0
            position = elapsed % cycle_ms
            forward_ms = sum(durations)
            if position < forward_ms:
                position_ms = position
                index = 0
                while position_ms >= durations[index]:
                    position_ms -= durations[index]
                    index += 1
                return index
            position_ms = position - forward_ms
            index = definition.frame_count - 2
            while index > 0 and position_ms >= durations[index]:
                position_ms -= durations[index]
                index -= 1
            return max(0, index)
        else:
            position = elapsed % total_ms

        position_ms = position
        for index, duration in enumerate(durations):
            if position_ms < duration:
                return index
            position_ms -= duration
        return definition.frame_count - 1

    def current_frame(self, definition: Optional[Any], key: Any = None) -> Optional[AnimationFrame]:
        if isinstance(definition, dict):
            definition = AnimationDefinition.from_dict(definition)
        if not isinstance(definition, AnimationDefinition) or not definition.frames:
            return None
        return definition.frames[self.frame_index(definition, key)]

    def _on_timeout(self) -> None:
        self.tick.emit()


__all__ = [
    "AnimationFrame",
    "AnimationDefinition",
    "AnimationScheduler",
]
