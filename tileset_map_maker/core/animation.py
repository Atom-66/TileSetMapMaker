# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Shared tile animation model, spritesheet slicer, and monotonic scheduler."""

import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PyQt6.QtCore import QObject, QTimer, Qt, pyqtSignal


VALID_PLAYBACK_MODES = ("loop", "once", "ping_pong", "reverse")
VALID_SYNC_MODES = ("global", "preset", "area", "independent", "phase")
VALID_FRAME_LAYOUTS = ("auto", "horizontal", "vertical", "grid", "manual")


@dataclass
class AnimationFrame:
    """One complete frame (1x1 or multi-tile WxH) of an animated tile/object/path."""

    asset_id: str = ""
    source_x: int = 0
    source_y: int = 0
    source_w: int = 0
    source_h: int = 0
    duration_ms: int = 250
    autotile_id: str = ""
    frame_w_tiles: int = 1
    frame_h_tiles: int = 1
    id: str = ""

    def __post_init__(self) -> None:
        self.duration_ms = max(1, int(self.duration_ms))
        self.frame_w_tiles = max(1, int(self.frame_w_tiles))
        self.frame_h_tiles = max(1, int(self.frame_h_tiles))

    def clone(self) -> "AnimationFrame":
        return AnimationFrame(
            asset_id=self.asset_id,
            source_x=int(self.source_x),
            source_y=int(self.source_y),
            source_w=int(self.source_w),
            source_h=int(self.source_h),
            duration_ms=max(1, int(self.duration_ms)),
            autotile_id=self.autotile_id,
            frame_w_tiles=max(1, int(self.frame_w_tiles)),
            frame_h_tiles=max(1, int(self.frame_h_tiles)),
            id=self.id or str(uuid.uuid4()),
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id or "",
            "asset_id": self.asset_id,
            "source_x": int(self.source_x),
            "source_y": int(self.source_y),
            "source_w": int(self.source_w),
            "source_h": int(self.source_h),
            "duration_ms": max(1, int(self.duration_ms)),
            "autotile_id": self.autotile_id,
            "frame_w_tiles": max(1, int(self.frame_w_tiles)),
            "frame_h_tiles": max(1, int(self.frame_h_tiles)),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "AnimationFrame":
        return cls(
            asset_id=str(data.get("asset_id", "")),
            source_x=int(data.get("source_x", 0)),
            source_y=int(data.get("source_y", 0)),
            source_w=int(data.get("source_w", 0)),
            source_h=int(data.get("source_h", 0)),
            duration_ms=max(1, int(data.get("duration_ms", 250))),
            autotile_id=str(data.get("autotile_id", "")),
            frame_w_tiles=max(1, int(data.get("frame_w_tiles", 1))),
            frame_h_tiles=max(1, int(data.get("frame_h_tiles", 1))),
            id=str(data.get("id", "")),
        )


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
    frame_w_tiles: int = 1
    frame_h_tiles: int = 1
    layout: str = "auto"
    animation_kind: str = "object"  # "object" | "path"

    def normalize(self) -> "AnimationDefinition":
        self.playback_mode = (
            self.playback_mode if self.playback_mode in VALID_PLAYBACK_MODES else "loop"
        )
        self.sync_mode = (
            self.sync_mode if self.sync_mode in VALID_SYNC_MODES else "global"
        )
        self.layout = (
            self.layout if self.layout in VALID_FRAME_LAYOUTS else "auto"
        )
        self.animation_kind = (
            self.animation_kind if self.animation_kind in ("object", "path") else "object"
        )
        self.speed = max(0.05, min(10.0, float(self.speed)))
        self.uniform_duration_ms = max(1, int(self.uniform_duration_ms))
        self.frame_w_tiles = max(1, int(self.frame_w_tiles))
        self.frame_h_tiles = max(1, int(self.frame_h_tiles))
        if self.frames:
            self.enabled = bool(self.enabled)
        else:
            self.enabled = False
        return self

    def clone(self) -> "AnimationDefinition":
        return AnimationDefinition(
            enabled=bool(self.enabled),
            frames=[f.clone() for f in self.frames],
            playback_mode=self.playback_mode,
            sync_mode=self.sync_mode,
            speed=float(self.speed),
            uniform_duration_ms=int(self.uniform_duration_ms),
            phase=int(self.phase),
            preset_id=self.preset_id,
            manual_frame=self.manual_frame,
            frame_w_tiles=int(self.frame_w_tiles),
            frame_h_tiles=int(self.frame_h_tiles),
            layout=self.layout,
            animation_kind=self.animation_kind,
        ).normalize()

    @property
    def frame_count(self) -> int:
        return len(self.frames)

    def apply_uniform_duration(self, duration_ms: Optional[int] = None) -> None:
        if duration_ms is not None:
            self.uniform_duration_ms = max(1, int(duration_ms))
        for frame in self.frames:
            frame.duration_ms = self.uniform_duration_ms

    def reorder_frame(self, old_index: int, new_index: int) -> bool:
        n = len(self.frames)
        if not (0 <= old_index < n and 0 <= new_index < n) or old_index == new_index:
            return False
        item = self.frames.pop(old_index)
        self.frames.insert(new_index, item)
        return True

    def duplicate_frame(self, index: int) -> Optional[AnimationFrame]:
        if not (0 <= index < len(self.frames)):
            return None
        dup = self.frames[index].clone()
        dup.id = str(uuid.uuid4())
        self.frames.insert(index + 1, dup)
        return dup

    def remove_frame(self, index: int) -> Optional[AnimationFrame]:
        if not (0 <= index < len(self.frames)) or len(self.frames) <= 1:
            return None
        return self.frames.pop(index)

    def reverse_frames(self) -> None:
        self.frames.reverse()

    def build_subtile_animation(self, sub_col: int, sub_row: int, tile_w: int, tile_h: int) -> "AnimationDefinition":
        """Extracts a synchronized 1x1 sub-tile AnimationDefinition for cell (sub_col, sub_row)
        of a multi-tile animated object (e.g. top/bottom halves of a 1x2 door)."""
        sub_frames: List[AnimationFrame] = []
        dx = int(sub_col) * int(tile_w)
        dy = int(sub_row) * int(tile_h)
        for f in self.frames:
            sub_frames.append(
                AnimationFrame(
                    asset_id=f.asset_id,
                    source_x=int(f.source_x) + dx,
                    source_y=int(f.source_y) + dy,
                    source_w=int(tile_w),
                    source_h=int(tile_h),
                    duration_ms=max(1, int(f.duration_ms)),
                    autotile_id=f.autotile_id,
                    frame_w_tiles=1,
                    frame_h_tiles=1,
                    id=f.id,
                )
            )
        return AnimationDefinition(
            enabled=self.enabled,
            frames=sub_frames,
            playback_mode=self.playback_mode,
            sync_mode=self.sync_mode,
            speed=self.speed,
            uniform_duration_ms=self.uniform_duration_ms,
            phase=self.phase,
            preset_id=self.preset_id,
            manual_frame=self.manual_frame,
            frame_w_tiles=1,
            frame_h_tiles=1,
            layout=self.layout,
            animation_kind="object",
        ).normalize()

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
            "frame_w_tiles": int(self.frame_w_tiles),
            "frame_h_tiles": int(self.frame_h_tiles),
            "layout": self.layout,
            "animation_kind": self.animation_kind,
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
            frame_w_tiles=max(1, int(data.get("frame_w_tiles", 1))),
            frame_h_tiles=max(1, int(data.get("frame_h_tiles", 1))),
            layout=str(data.get("layout", "auto")),
            animation_kind=str(data.get("animation_kind", "object")),
        ).normalize()


@dataclass
class SpritesheetSliceResult:
    """Validated result of slicing a selected spritesheet region into animation frames."""

    frames: List[AnimationFrame]
    frame_w_tiles: int
    frame_h_tiles: int
    detected_layout: str
    valid: bool = True
    error_key: str = ""
    error_params: Dict[str, Any] = field(default_factory=dict)
    suggested_frame_w: Optional[int] = None
    suggested_frame_h: Optional[int] = None
    suggested_layout: Optional[str] = None
    suggested_count: Optional[int] = None


def suggest_spritesheet_layout(
    sel_w_tiles: int,
    sel_h_tiles: int,
    requested_count: Optional[int] = None,
    requested_fw: Optional[int] = None,
    requested_fh: Optional[int] = None,
) -> Tuple[str, int, int, int]:
    """Suggests a clean `(layout, frame_w_tiles, frame_h_tiles, frame_count)` for a selection."""
    sw = max(1, int(sel_w_tiles))
    sh = max(1, int(sel_h_tiles))

    # 1. If user explicitly gave a frame count > 1, try exact divisions first
    if requested_count is not None and requested_count > 1:
        cnt = int(requested_count)
        if sh % cnt == 0 and (requested_fw is None or sw == requested_fw):
            return ("vertical", sw, max(1, sh // cnt), cnt)
        if sw % cnt == 0 and (requested_fh is None or sh == requested_fh):
            return ("horizontal", max(1, sw // cnt), sh, cnt)
        # Try grid divisors
        for cols in range(1, sw + 1):
            if sw % cols != 0:
                continue
            for rows in range(1, sh + 1):
                if sh % rows != 0:
                    continue
                if cols * rows == cnt:
                    return ("grid", sw // cols, sh // rows, cnt)

    # 2. If user gave frame_w / frame_h that cleanly divide the selection
    if requested_fw is not None and requested_fh is not None:
        fw = max(1, int(requested_fw))
        fh = max(1, int(requested_fh))
        if sw >= fw and sh >= fh and sw % fw == 0 and sh % fh == 0:
            cols = sw // fw
            rows = sh // fh
            if rows == 1:
                return ("horizontal", fw, fh, cols)
            if cols == 1:
                return ("vertical", fw, fh, rows)
            return ("grid", fw, fh, cols * rows)

    # 3. Pure auto-detection from selection shape (e.g. 1x8 -> 4 frames of 1x2 or 8 of 1x1)
    if sw == 1 and sh > 1:
        if sh % 2 == 0 and sh >= 4:
            # Prefer common 1x2 tall sprites (doors/gates/banners) when 1x6/1x8, else 1x1
            if sh in (6, 8):
                return ("vertical", 1, 2, sh // 2)
        return ("vertical", 1, 1, sh)
    if sh == 1 and sw > 1:
        return ("horizontal", 1, 1, sw)
    if sw == 2 and sh > 2 and sh % 2 == 0:
        return ("vertical", 2, 2, sh // 2)
    if sh == 2 and sw > 2 and sw % 2 == 0:
        return ("horizontal", 2, 2, sw // 2)
    if sw > sh and sw % sh == 0:
        return ("horizontal", sh, sh, sw // sh)
    if sh > sw and sh % sw == 0:
        return ("vertical", sw, sw, sh // sw)
    return ("grid", 1, 1, sw * sh)


def slice_spritesheet_frames(
    *,
    asset_id: str,
    start_col: int,
    start_row: int,
    sel_w_tiles: int,
    sel_h_tiles: int,
    tile_w: int,
    tile_h: int,
    layout: str = "auto",
    frame_w_tiles: Optional[int] = None,
    frame_h_tiles: Optional[int] = None,
    frame_count: Optional[int] = None,
    duration_ms: int = 250,
    autotile_id: str = "",
    sheet_width_px: Optional[int] = None,
    sheet_height_px: Optional[int] = None,
    existing_durations: Optional[Sequence[int]] = None,
    manual_frames: Optional[Sequence[AnimationFrame]] = None,
) -> SpritesheetSliceResult:
    """
    Deterministically slices a selected spritesheet region into validated `AnimationFrame`s.

    Never silently generates clipped or out-of-bounds frames: when the chosen
    layout / frame dimensions do not match the selection, returns `valid=False`
    along with an i18n `error_key` and concrete suggested parameters.
    """
    sw = max(1, int(sel_w_tiles))
    sh = max(1, int(sel_h_tiles))
    tw = max(1, int(tile_w))
    th = max(1, int(tile_h))
    dur = max(1, int(duration_ms))
    lay = layout if layout in VALID_FRAME_LAYOUTS else "auto"

    # Manual layout preserves user-picked frames directly
    if lay == "manual":
        mf = [f.clone() for f in (manual_frames or [])]
        fw = max(1, int(frame_w_tiles or (mf[0].frame_w_tiles if mf else sw)))
        fh = max(1, int(frame_h_tiles or (mf[0].frame_h_tiles if mf else sh)))
        if not mf:
            mf = [
                AnimationFrame(
                    asset_id=asset_id,
                    source_x=start_col * tw,
                    source_y=start_row * th,
                    source_w=fw * tw,
                    source_h=fh * th,
                    duration_ms=dur,
                    autotile_id=autotile_id,
                    frame_w_tiles=fw,
                    frame_h_tiles=fh,
                    id=str(uuid.uuid4()),
                )
            ]
        return SpritesheetSliceResult(
            frames=mf,
            frame_w_tiles=fw,
            frame_h_tiles=fh,
            detected_layout="manual",
            valid=True,
        )

    sug_layout, sug_fw, sug_fh, sug_cnt = suggest_spritesheet_layout(
        sw, sh, requested_count=frame_count, requested_fw=frame_w_tiles, requested_fh=frame_h_tiles
    )

    if lay == "auto":
        effective_layout = sug_layout
        fw = max(1, int(frame_w_tiles)) if frame_w_tiles is not None else sug_fw
        fh = max(1, int(frame_h_tiles)) if frame_h_tiles is not None else sug_fh
        # If explicit fw/fh were passed with auto, refine layout direction from them
        if frame_w_tiles is not None or frame_h_tiles is not None:
            if sw >= fw and sh >= fh:
                c_fit = sw // fw
                r_fit = sh // fh
                if r_fit == 1 and c_fit >= 1:
                    effective_layout = "horizontal"
                elif c_fit == 1 and r_fit >= 1:
                    effective_layout = "vertical"
                else:
                    effective_layout = "grid"
    else:
        effective_layout = lay
        if frame_w_tiles is not None and frame_h_tiles is not None:
            fw = max(1, int(frame_w_tiles))
            fh = max(1, int(frame_h_tiles))
        elif frame_count is not None and frame_count >= 1:
            cnt = int(frame_count)
            if effective_layout == "horizontal":
                fw = max(1, sw // cnt) if sw >= cnt else sw
                fh = sh
            elif effective_layout == "vertical":
                fw = sw
                fh = max(1, sh // cnt) if sh >= cnt else sh
            else:
                fw, fh = sug_fw, sug_fh
        else:
            fw, fh = sug_fw, sug_fh

    # Validate frame size fits inside selection
    if fw > sw or fh > sh:
        return SpritesheetSliceResult(
            frames=[],
            frame_w_tiles=fw,
            frame_h_tiles=fh,
            detected_layout=effective_layout,
            valid=False,
            error_key="anim.error.frame_exceeds_selection",
            error_params={"fw": fw, "fh": fh, "sw": sw, "sh": sh},
            suggested_frame_w=sug_fw,
            suggested_frame_h=sug_fh,
            suggested_layout=sug_layout,
            suggested_count=sug_cnt,
        )

    cols_available = sw // fw
    rows_available = sh // fh

    if effective_layout == "horizontal":
        if sw % fw != 0 or sh != fh:
            return SpritesheetSliceResult(
                frames=[],
                frame_w_tiles=fw,
                frame_h_tiles=fh,
                detected_layout=effective_layout,
                valid=False,
                error_key="anim.error.layout_mismatch",
                error_params={
                    "layout": effective_layout,
                    "fw": fw,
                    "fh": fh,
                    "sw": sw,
                    "sh": sh,
                    "sug_layout": sug_layout,
                    "sug_fw": sug_fw,
                    "sug_fh": sug_fh,
                    "sug_cnt": sug_cnt,
                },
                suggested_frame_w=sug_fw,
                suggested_frame_h=sug_fh,
                suggested_layout=sug_layout,
                suggested_count=sug_cnt,
            )
        max_slots = cols_available
        slot_coords = [(start_col + i * fw, start_row) for i in range(max_slots)]
    elif effective_layout == "vertical":
        if sh % fh != 0 or sw != fw:
            return SpritesheetSliceResult(
                frames=[],
                frame_w_tiles=fw,
                frame_h_tiles=fh,
                detected_layout=effective_layout,
                valid=False,
                error_key="anim.error.layout_mismatch",
                error_params={
                    "layout": effective_layout,
                    "fw": fw,
                    "fh": fh,
                    "sw": sw,
                    "sh": sh,
                    "sug_layout": sug_layout,
                    "sug_fw": sug_fw,
                    "sug_fh": sug_fh,
                    "sug_cnt": sug_cnt,
                },
                suggested_frame_w=sug_fw,
                suggested_frame_h=sug_fh,
                suggested_layout=sug_layout,
                suggested_count=sug_cnt,
            )
        max_slots = rows_available
        slot_coords = [(start_col, start_row + i * fh) for i in range(max_slots)]
    else:  # grid
        if sw % fw != 0 or sh % fh != 0:
            return SpritesheetSliceResult(
                frames=[],
                frame_w_tiles=fw,
                frame_h_tiles=fh,
                detected_layout=effective_layout,
                valid=False,
                error_key="anim.error.layout_mismatch",
                error_params={
                    "layout": effective_layout,
                    "fw": fw,
                    "fh": fh,
                    "sw": sw,
                    "sh": sh,
                    "sug_layout": sug_layout,
                    "sug_fw": sug_fw,
                    "sug_fh": sug_fh,
                    "sug_cnt": sug_cnt,
                },
                suggested_frame_w=sug_fw,
                suggested_frame_h=sug_fh,
                suggested_layout=sug_layout,
                suggested_count=sug_cnt,
            )
        max_slots = cols_available * rows_available
        slot_coords = [
            (start_col + gc * fw, start_row + gr * fh)
            for gr in range(rows_available)
            for gc in range(cols_available)
        ]

    if frame_count is not None and frame_count > max_slots:
        return SpritesheetSliceResult(
            frames=[],
            frame_w_tiles=fw,
            frame_h_tiles=fh,
            detected_layout=effective_layout,
            valid=False,
            error_key="anim.error.too_many_frames",
            error_params={
                "requested": int(frame_count),
                "available": max_slots,
                "fw": fw,
                "fh": fh,
            },
            suggested_frame_w=fw,
            suggested_frame_h=fh,
            suggested_layout=effective_layout,
            suggested_count=max_slots,
        )

    use_count = max_slots if frame_count is None else max(1, min(int(frame_count), max_slots))
    frames: List[AnimationFrame] = []
    for idx in range(use_count):
        fc, fr = slot_coords[idx]
        sx = fc * tw
        sy = fr * th
        s_w = fw * tw
        s_h = fh * th
        if sheet_width_px is not None and sx + s_w > sheet_width_px:
            return SpritesheetSliceResult(
                frames=[],
                frame_w_tiles=fw,
                frame_h_tiles=fh,
                detected_layout=effective_layout,
                valid=False,
                error_key="anim.error.out_of_bounds",
                error_params={"index": idx + 1},
                suggested_frame_w=sug_fw,
                suggested_frame_h=sug_fh,
                suggested_layout=sug_layout,
                suggested_count=max(1, idx),
            )
        if sheet_height_px is not None and sy + s_h > sheet_height_px:
            return SpritesheetSliceResult(
                frames=[],
                frame_w_tiles=fw,
                frame_h_tiles=fh,
                detected_layout=effective_layout,
                valid=False,
                error_key="anim.error.out_of_bounds",
                error_params={"index": idx + 1},
                suggested_frame_w=sug_fw,
                suggested_frame_h=sug_fh,
                suggested_layout=sug_layout,
                suggested_count=max(1, idx),
            )
        f_dur = (
            max(1, int(existing_durations[idx]))
            if existing_durations and idx < len(existing_durations)
            else dur
        )
        frames.append(
            AnimationFrame(
                asset_id=asset_id,
                source_x=sx,
                source_y=sy,
                source_w=s_w,
                source_h=s_h,
                duration_ms=f_dur,
                autotile_id=autotile_id,
                frame_w_tiles=fw,
                frame_h_tiles=fh,
                id=str(uuid.uuid4()),
            )
        )

    return SpritesheetSliceResult(
        frames=frames,
        frame_w_tiles=fw,
        frame_h_tiles=fh,
        detected_layout=effective_layout,
        valid=True,
    )


class AnimationScheduler(QObject):
    """One shared monotonic clock for all visible animated tiles & previews."""

    frame_changed = pyqtSignal(int)
    tick = pyqtSignal()

    def __init__(self, key: object = None, parent: Optional[QObject] = None):
        if isinstance(key, QObject) and parent is None:
            parent = key
            key = None
        super().__init__(parent)
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._on_timeout)
        self._started_at = time.monotonic()
        self._paused_elapsed_ms: int = 0
        self._last_frame = -1
        self._enabled = True
        self._preview_frame: Optional[int] = None
        self._preview_speed: float = 1.0
        self._timer.start()

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        val = bool(value)
        if val == self._enabled:
            return
        if val:
            self._enabled = True
            self._started_at = time.monotonic() - (self._paused_elapsed_ms / 1000.0)
            self._timer.start()
        else:
            self._paused_elapsed_ms = self.elapsed_ms()
            self._enabled = False
            self._timer.stop()

    @property
    def preview_speed(self) -> float:
        return self._preview_speed

    @preview_speed.setter
    def preview_speed(self, value: float) -> None:
        self._preview_speed = max(0.05, min(10.0, float(value)))
        self.tick.emit()

    def play(self) -> None:
        self._preview_frame = None
        if not self._enabled:
            self._enabled = True
            self._started_at = time.monotonic() - (self._paused_elapsed_ms / 1000.0)
            self._timer.start()
        self.tick.emit()

    def pause(self) -> None:
        if self._enabled:
            self._paused_elapsed_ms = self.elapsed_ms()
            self._enabled = False
            self._timer.stop()
        self.tick.emit()

    def stop(self) -> None:
        self._enabled = False
        self._timer.stop()
        self._paused_elapsed_ms = 0
        self._started_at = time.monotonic()
        self._preview_frame = 0
        self.frame_changed.emit(0)
        self.tick.emit()

    def set_preview_frame(self, frame_index: Optional[int]) -> None:
        if frame_index is not None:
            self.pause()
        self._preview_frame = None if frame_index is None else max(0, int(frame_index))
        self.frame_changed.emit(-1 if self._preview_frame is None else int(self._preview_frame))
        self.tick.emit()

    def step_previous(self, definition: Optional[Any], fallback_count: int = 1) -> int:
        count = max(1, int(getattr(definition, "frame_count", 0) or fallback_count))
        current = self.frame_index(definition) if definition is not None else int(self._preview_frame or 0)
        nxt = (current - 1) % count
        self.set_preview_frame(nxt)
        return nxt

    def step_next(self, definition: Optional[Any], fallback_count: int = 1) -> int:
        count = max(1, int(getattr(definition, "frame_count", 0) or fallback_count))
        current = self.frame_index(definition) if definition is not None else int(self._preview_frame or 0)
        nxt = (current + 1) % count
        self.set_preview_frame(nxt)
        return nxt

    def elapsed_ms(self) -> int:
        if not self._enabled:
            return max(0, int(self._paused_elapsed_ms))
        return max(0, int((time.monotonic() - self._started_at) * 1000.0))

    def reset(self) -> None:
        self._paused_elapsed_ms = 0
        self._started_at = time.monotonic()
        self._last_frame = -1

    def frame_index(
        self,
        definition: Optional[Any],
        key: Any = None,
        *,
        elapsed_override_ms: Optional[int] = None,
    ) -> int:
        if isinstance(definition, dict):
            definition = AnimationDefinition.from_dict(definition)
        if not isinstance(definition, AnimationDefinition):
            return 0
        n = definition.frame_count
        if not definition.enabled or n == 0:
            return 0
        if definition.manual_frame is not None:
            return max(0, min(n - 1, int(definition.manual_frame)))
        if self._preview_frame is not None:
            return max(0, min(n - 1, int(self._preview_frame)))
        if n == 1:
            return 0

        durations = [max(1, int(f.duration_ms)) for f in definition.frames]
        total_ms = sum(durations)
        if total_ms <= 0:
            return 0

        raw_elapsed = self.elapsed_ms() if elapsed_override_ms is None else max(0, int(elapsed_override_ms))

        # Deterministic independent/phase modes offset by the stable item/group key.
        offset = 0
        if definition.sync_mode in ("independent", "phase") and key is not None:
            if isinstance(key, tuple) and len(key) >= 2:
                offset = ((int(key[0]) * 73856093) ^ (int(key[1]) * 19349663)) % 100000
            else:
                offset = abs(hash(str(key))) % 100000
        offset += int(definition.phase)

        effective_speed = max(0.05, float(definition.speed)) * max(0.05, float(self._preview_speed))
        elapsed = max(0, int((raw_elapsed + offset) * effective_speed))

        if definition.playback_mode == "once":
            if elapsed >= total_ms:
                return n - 1
            return self._index_in_durations(durations, elapsed)

        if definition.playback_mode == "reverse":
            pos = elapsed % total_ms
            rev_durations = list(reversed(durations))
            rev_idx = self._index_in_durations(rev_durations, pos)
            return (n - 1) - rev_idx

        if definition.playback_mode == "ping_pong":
            # Sequence: 0, 1, ..., n-1, n-2, ..., 1 (no double-bounce at endpoints)
            if n == 2:
                pos = elapsed % total_ms
                return self._index_in_durations(durations, pos)
            back_indices = list(range(n - 2, 0, -1))
            seq_indices = list(range(n)) + back_indices
            seq_durations = [durations[i] for i in seq_indices]
            cycle_ms = sum(seq_durations)
            pos = elapsed % max(1, cycle_ms)
            return seq_indices[self._index_in_durations(seq_durations, pos)]

        # Default: "loop"
        pos = elapsed % total_ms
        return self._index_in_durations(durations, pos)

    @staticmethod
    def _index_in_durations(durations: Sequence[int], pos_ms: int) -> int:
        rem = pos_ms
        for idx, dur in enumerate(durations):
            if rem < dur:
                return idx
            rem -= dur
        return max(0, len(durations) - 1)

    def current_frame(
        self,
        definition: Optional[Any],
        key: Any = None,
        *,
        elapsed_override_ms: Optional[int] = None,
    ) -> Optional[AnimationFrame]:
        if isinstance(definition, dict):
            definition = AnimationDefinition.from_dict(definition)
        if not isinstance(definition, AnimationDefinition) or not definition.frames:
            return None
        return definition.frames[
            self.frame_index(definition, key, elapsed_override_ms=elapsed_override_ms)
        ]

    def _on_timeout(self) -> None:
        self.tick.emit()


__all__ = [
    "VALID_PLAYBACK_MODES",
    "VALID_SYNC_MODES",
    "VALID_FRAME_LAYOUTS",
    "AnimationFrame",
    "AnimationDefinition",
    "SpritesheetSliceResult",
    "suggest_spritesheet_layout",
    "slice_spritesheet_frames",
    "AnimationScheduler",
]
