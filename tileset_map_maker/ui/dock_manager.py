# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""
Unified multi-monitor DockManager for TileSet Map Maker.

Solves floating QDockWidget visibility loss across X11, Wayland, and Windows,
handles multi-monitor geometries (including negative coordinates, vertical
monitors, and mixed DPI), persists/restores floating panel metadata, and
provides non-destructive panel recovery ("Bring All Panels Back" and
"Dock All Panels").
"""
import logging
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PyQt6.QtCore import QByteArray, QEvent, QObject, QPoint, QRect, QSettings, QSize, Qt, QTimer
from PyQt6.QtGui import QGuiApplication, QScreen
from PyQt6.QtWidgets import QApplication, QDialog, QDockWidget, QMainWindow, QSplitter, QWidget

logger = logging.getLogger("DockManager")


# Minimum visible overlap (px) required on any available screen for a floating
# dock's top/title region to be considered reachable by the user.
MIN_VISIBLE_TITLE_W = 80
MIN_VISIBLE_TITLE_H = 28
MIN_FLOATING_W = 140
MIN_FLOATING_H = 100


def is_wayland_platform() -> bool:
    """Returns True when running on a Wayland QPA backend."""
    try:
        name = (QGuiApplication.platformName() or "").lower()
        return name.startswith("wayland")
    except Exception:
        return False


def get_available_screen_rects(
    screens: Optional[Sequence[QScreen]] = None,
) -> List[Tuple[str, QRect]]:
    """
    Returns [(screen_name, available_geometry), ...] for all active monitors.
    Preserves negative coordinates and arbitrary multi-monitor arrangements.
    """
    if screens is None:
        app = QGuiApplication.instance()
        screens = list(app.screens()) if app is not None else []
    result: List[Tuple[str, QRect]] = []
    for idx, scr in enumerate(screens):
        if scr is None:
            continue
        rect = scr.availableGeometry()
        if rect.isValid() and rect.width() > 0 and rect.height() > 0:
            name = scr.name() or f"screen-{idx}"
            result.append((name, QRect(rect)))
    return result


def build_screen_descriptor(screen: Optional[QScreen]) -> Dict[str, Any]:
    """
    Captures a stable, hardware-oriented descriptor for a QScreen so monitors
    can be matched across OS re-ordering, cable changes, and resolution/DPI shifts.
    Never relies on list index.
    """
    if screen is None:
        return {}
    try:
        geom = screen.geometry()
        avail = screen.availableGeometry()
        return {
            "name": str(screen.name() or ""),
            "manufacturer": str(screen.manufacturer() or "") if hasattr(screen, "manufacturer") else "",
            "model": str(screen.model() or "") if hasattr(screen, "model") else "",
            "serial_number": str(screen.serialNumber() or "") if hasattr(screen, "serialNumber") else "",
            "geometry": [geom.x(), geom.y(), geom.width(), geom.height()],
            "available_geometry": [avail.x(), avail.y(), avail.width(), avail.height()],
            "dpi": round(float(screen.logicalDotsPerInch()), 2) if hasattr(screen, "logicalDotsPerInch") else 96.0,
            "dpr": round(float(screen.devicePixelRatio()), 3) if hasattr(screen, "devicePixelRatio") else 1.0,
        }
    except Exception:
        return {}


def match_screen_descriptor_in_list(
    descriptor: Optional[Dict[str, Any]],
    available_descriptors: Sequence[Dict[str, Any]],
) -> Optional[int]:
    """
    Matches a saved monitor descriptor against available monitor descriptors
    using stable identity (serial number -> output name -> manufacturer+model+size -> geometry).
    Returns the matching index in `available_descriptors`, or None if disconnected.
    """
    if not isinstance(descriptor, dict) or not available_descriptors:
        return None

    target_serial = str(descriptor.get("serial_number", "") or "").strip()
    target_mfg = str(descriptor.get("manufacturer", "") or "").strip()
    target_model = str(descriptor.get("model", "") or "").strip()
    target_name = str(descriptor.get("name", "") or "").strip()
    target_geom = descriptor.get("geometry")

    # 1. Exact hardware serial match (most stable across port swaps and OS reordering)
    if target_serial:
        for idx, cand in enumerate(available_descriptors):
            c_serial = str(cand.get("serial_number", "") or "").strip()
            if c_serial and c_serial == target_serial:
                c_model = str(cand.get("model", "") or "").strip()
                if not target_model or not c_model or c_model == target_model:
                    return idx

    # 2. Exact output/connector name match (e.g. HDMI-A-1, DP-2, \\.\DISPLAY2)
    if target_name:
        name_matches = [
            idx
            for idx, cand in enumerate(available_descriptors)
            if str(cand.get("name", "") or "").strip() == target_name
        ]
        if len(name_matches) == 1:
            return name_matches[0]
        if len(name_matches) > 1:
            for idx in name_matches:
                cand = available_descriptors[idx]
                if target_model and str(cand.get("model", "") or "").strip() == target_model:
                    return idx
            return name_matches[0]

    # 3. Manufacturer + model (+ matching resolution if available)
    if target_mfg or target_model:
        hw_matches = []
        for idx, cand in enumerate(available_descriptors):
            c_mfg = str(cand.get("manufacturer", "") or "").strip()
            c_model = str(cand.get("model", "") or "").strip()
            if (not target_mfg or c_mfg == target_mfg) and (not target_model or c_model == target_model):
                hw_matches.append(idx)
        if len(hw_matches) == 1:
            return hw_matches[0]
        if len(hw_matches) > 1 and isinstance(target_geom, (list, tuple)) and len(target_geom) == 4:
            for idx in hw_matches:
                cg = available_descriptors[idx].get("geometry")
                if isinstance(cg, (list, tuple)) and len(cg) == 4 and cg[2] == target_geom[2] and cg[3] == target_geom[3]:
                    return idx
            return hw_matches[0]

    # 4. Exact geometry fallback (legacy or virtual displays without EDID metadata)
    if isinstance(target_geom, (list, tuple)) and len(target_geom) == 4:
        for idx, cand in enumerate(available_descriptors):
            cg = cand.get("geometry")
            if isinstance(cg, (list, tuple)) and len(cg) == 4 and list(cg) == list(target_geom):
                return idx

    return None


def find_screen_by_descriptor(
    descriptor: Optional[Dict[str, Any]] = None,
    screen_name: str = "",
    screens: Optional[Sequence[QScreen]] = None,
) -> Optional[QScreen]:
    """Resolves a saved monitor descriptor (or legacy screen_name) to an active QScreen."""
    if screens is None:
        app = QGuiApplication.instance()
        screens = list(app.screens()) if app is not None else []
    active = [s for s in screens if s is not None]
    if not active:
        return None

    desc: Dict[str, Any] = dict(descriptor) if isinstance(descriptor, dict) else {}
    if screen_name and not desc.get("name"):
        desc["name"] = screen_name
    if not desc:
        return None

    avail_descs = [build_screen_descriptor(s) for s in active]
    idx = match_screen_descriptor_in_list(desc, avail_descs)
    return active[idx] if idx is not None else None


def find_screen_by_name(screen_name: str) -> Optional[QScreen]:
    """Finds an active QScreen matching `screen_name` (e.g. 'HDMI-A-1', 'DP-2')."""
    return find_screen_by_descriptor(screen_name=screen_name)


def assign_widget_screen(
    widget: QWidget,
    screen_name: str = "",
    screen: Optional[QScreen] = None,
    descriptor: Optional[Dict[str, Any]] = None,
) -> Optional[QScreen]:
    """
    Assigns a top-level widget (MainWindow or floating QDockWidget) to the
    matched QScreen if that monitor is currently connected.
    Works natively on Windows/X11 and provides the screen hint on Wayland.
    """
    target = screen or find_screen_by_descriptor(descriptor=descriptor, screen_name=screen_name)
    if target is None:
        return None
    try:
        if hasattr(widget, "setScreen"):
            widget.setScreen(target)
        win_handle = widget.windowHandle()
        if win_handle is not None:
            win_handle.setScreen(target)
    except Exception:
        pass
    return target


def is_rect_reachable_on_screens(
    rect: QRect,
    screen_rects: Sequence[QRect],
    min_title_w: int = MIN_VISIBLE_TITLE_W,
    min_title_h: int = MIN_VISIBLE_TITLE_H,
) -> bool:
    """
    Returns True if the top title-bar strip of `rect` has enough visible
    intersection with at least one available screen so the user can grab it.
    Works with negative screen coordinates (left/top secondary monitors).
    """
    if not rect.isValid() or rect.width() <= 0 or rect.height() <= 0:
        return False
    if not screen_rects:
        return True

    title_strip = QRect(
        rect.left(),
        rect.top(),
        rect.width(),
        min(rect.height(), max(min_title_h, 36)),
    )
    req_w = min(min_title_w, max(24, rect.width()))
    req_h = min(min_title_h, max(16, title_strip.height()))

    for srect in screen_rects:
        inter = title_strip.intersected(srect)
        if inter.width() >= req_w and inter.height() >= req_h:
            return True
    return False


def _closest_screen_rect(
    rect: QRect,
    screen_rects: Sequence[QRect],
    fallback_rect: Optional[QRect] = None,
) -> QRect:
    """Finds the screen whose center is closest to `rect`'s center."""
    if not screen_rects:
        return fallback_rect or QRect(0, 0, 1280, 800)
    cx = rect.center().x()
    cy = rect.center().y()
    best = screen_rects[0]
    best_dist = float("inf")
    for srect in screen_rects:
        sc = srect.center()
        dist = (sc.x() - cx) ** 2 + (sc.y() - cy) ** 2
        if dist < best_dist:
            best_dist = dist
            best = srect
    return QRect(best)


def compute_clamped_floating_rect(
    rect: QRect,
    screen_rects: Sequence[QRect],
    preferred_screen_rect: Optional[QRect] = None,
    min_size: Optional[QSize] = None,
) -> QRect:
    """
    Computes a valid, reachable on-screen geometry for a floating dock widget
    across arbitrary multi-monitor layouts (including negative coordinates,
    vertical displays, and mixed resolutions).
    """
    if not screen_rects:
        return QRect(rect)

    target_screen = (
        QRect(preferred_screen_rect)
        if preferred_screen_rect is not None and preferred_screen_rect.isValid()
        else _closest_screen_rect(rect, screen_rects)
    )

    min_w = max(MIN_FLOATING_W, min_size.width() if min_size else 0)
    min_h = max(MIN_FLOATING_H, min_size.height() if min_size else 0)

    w = rect.width() if rect.width() >= min_w else max(min_w, 280)
    h = rect.height() if rect.height() >= min_h else max(min_h, 320)

    # Clamp dimensions so the window fits inside the target screen (leaving space for native title bar)
    max_w = max(MIN_FLOATING_W, target_screen.width() - 24)
    max_h = max(MIN_FLOATING_H, target_screen.height() - 44)
    w = min(w, max_w)
    h = min(h, max_h)

    # If already reachable on some screen and size is valid, keep position
    candidate = QRect(rect.left(), rect.top(), w, h)
    if is_rect_reachable_on_screens(candidate, screen_rects):
        return candidate

    # Clamp position into target_screen while preserving relative intent
    # Keep at least 32px top clearance so Win32 native title bar is always grabbable
    top_margin = 32 if target_screen.height() > h + 44 else 12
    x = max(target_screen.left() + 12, min(rect.left(), max(target_screen.left() + 12, target_screen.right() - w - 12)))
    y = max(target_screen.top() + top_margin, min(rect.top(), max(target_screen.top() + top_margin, target_screen.bottom() - h - 12)))
    return QRect(x, y, w, h)


class DockManager(QObject):
    """
    Centralized manager for all QDockWidgets in MainWindow.

    Responsibilities:
    - Preserves Qt6's native QDockWidget window management (NEVER calls
      setWindowFlags() on floating docks, which breaks Wayland startSystemMove,
      X11/Windows dock frames, and causes input lockups while floating).
    - Guarantees NonModal, WA_DeleteOnClose=False, and WA_QuitOnClose=False
      at dock registration time so closing a floating dock only hides it and
      floating panels never block MainWindow.
    - Tracks per-dock screen & geometry metadata and persists/restores it
      alongside QMainWindow.saveState().
    - Listens to QApplication screenAdded/screenRemoved/availableGeometryChanged
      to recover orphaned panels automatically without resetting the layout.
    - Provides bring_all_panels_back() and dock_all_panels().
    """

    def __init__(self, main_window: QMainWindow):
        super().__init__(main_window)
        self.main_window = main_window
        self._docks: List[QDockWidget] = []
        self._pending_visibility_check: bool = False
        self._last_floating_geometries: Dict[str, QRect] = {}
        self._last_floating_screens: Dict[str, str] = {}
        self._last_floating_monitors: Dict[str, Dict[str, Any]] = {}
        self._preferred_disconnected_state: Dict[str, Dict[str, Any]] = {}
        self._suppress_geometry_recording: bool = False
        self._connected_screens: set[int] = set()
        self._restore_trace: List[Dict[str, Any]] = []
        self._dock_restore_telemetry: Dict[str, Dict[str, Any]] = {}
        self._safety_interventions: List[Dict[str, Any]] = []
        self._mw_was_minimized: bool = False

        self._drag_finish_timer = QTimer(self)
        self._drag_finish_timer.setInterval(50)
        self._drag_finish_timer.timeout.connect(self._poll_pending_visibility_check)

        self.main_window.installEventFilter(self)

        app = QGuiApplication.instance()
        if app is not None:
            app.installEventFilter(self)
            app.screenAdded.connect(self._on_screens_changed)
            app.screenRemoved.connect(self._on_screens_changed)
            for scr in app.screens():
                self._watch_screen(scr)

    @staticmethod
    def _is_drag_in_progress() -> bool:
        """Returns True while a mouse button is held down or a widget holds a mouse grab."""
        try:
            if QApplication.mouseButtons() != Qt.MouseButton.NoButton:
                return True
            if QWidget.mouseGrabber() is not None:
                return True
        except Exception:
            pass
        return False

    def _poll_pending_visibility_check(self) -> None:
        if self._is_drag_in_progress():
            return
        self._drag_finish_timer.stop()
        if self._pending_visibility_check:
            self._pending_visibility_check = False
            QTimer.singleShot(0, self.ensure_all_floating_docks_visible)

    def _watch_screen(self, screen: Optional[QScreen]) -> None:
        if screen is None or id(screen) in self._connected_screens:
            return
        self._connected_screens.add(id(screen))
        try:
            screen.availableGeometryChanged.connect(self._on_screens_changed)
        except Exception:
            pass

    def _on_screens_changed(self, *args: Any) -> None:
        app = QGuiApplication.instance()
        if app is not None:
            for scr in app.screens():
                self._watch_screen(scr)
        QTimer.singleShot(150, self._handle_screen_topology_change)

    def _handle_screen_topology_change(self) -> None:
        """
        Reacts to monitor connect/disconnect/resize events:
        1. Restores any floating dock whose previously disconnected preferred
           monitor just reconnected.
        2. Relocates any floating dock that became unreachable onto an active screen
           without discarding its preferred monitor metadata.
        """
        if self._is_drag_in_progress():
            self._pending_visibility_check = True
            if not self._drag_finish_timer.isActive():
                self._drag_finish_timer.start()
            return

        wayland = is_wayland_platform()
        dock_map = {d.objectName(): d for d in self._docks if d.objectName()}
        restored_keys: List[str] = []
        for key, pref in list(self._preferred_disconnected_state.items()):
            dock = dock_map.get(key)
            if dock is None or not dock.isFloating() or dock.isHidden():
                continue
            target_screen = find_screen_by_descriptor(
                descriptor=pref.get("monitor"),
                screen_name=str(pref.get("screen_name", "") or ""),
            )
            if target_screen is None:
                continue
            self._suppress_geometry_recording = True
            try:
                assign_widget_screen(dock, screen=target_screen)
                if not wayland:
                    target_rect = self._resolve_rect_on_screen(
                        dock,
                        target_screen,
                        pref.get("relative_pos"),
                        pref.get("geometry"),
                    )
                    dock.setGeometry(target_rect)
                restored_keys.append(key)
            finally:
                self._suppress_geometry_recording = False

        for key in restored_keys:
            self._preferred_disconnected_state.pop(key, None)

        self.ensure_main_window_visible()
        self.ensure_all_floating_docks_visible()

    def register_dock(self, dock: QDockWidget) -> None:
        """Registers a QDockWidget under unified non-modal multi-monitor management."""
        if dock in self._docks:
            return
        self._docks.append(dock)
        dock.setWindowModality(Qt.WindowModality.NonModal)
        dock.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        dock.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        dock.topLevelChanged.connect(
            lambda floating, d=dock: self._on_dock_top_level_changed(d, floating)
        )
        dock.installEventFilter(self)

    def registered_docks(self) -> List[QDockWidget]:
        return list(self._docks)

    def _on_dock_top_level_changed(self, dock: QDockWidget, floating: bool) -> None:
        if floating:
            # Keep Qt6's native QDockWidget floating window completely intact!
            # Never call setWindowFlags() or setGeometry() mid-drag.
            dock.setWindowModality(Qt.WindowModality.NonModal)
            dock.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
            dock.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
            if not self._is_drag_in_progress():
                geom = dock.geometry()
                if geom.width() < MIN_FLOATING_W or geom.height() < MIN_FLOATING_H:
                    hint = dock.sizeHint()
                    dock.resize(
                        max(MIN_FLOATING_W, hint.width(), 280),
                        max(MIN_FLOATING_H, hint.height(), 300),
                    )
                self._record_dock_geometry(dock)
        else:
            # Docked back into MainWindow: forget stale floating geometry & screen
            key = dock.objectName()
            if key:
                self._last_floating_geometries.pop(key, None)
                self._last_floating_screens.pop(key, None)
                self._last_floating_monitors.pop(key, None)
                self._preferred_disconnected_state.pop(key, None)
            dock.setWindowOpacity(1.0)
            dock.updateGeometry()

    def _main_window_screen_rect(self) -> Optional[QRect]:
        scr = self.main_window.screen()
        if scr is None:
            app = QGuiApplication.instance()
            scr = app.primaryScreen() if app is not None else None
        return QRect(scr.availableGeometry()) if scr is not None else None

    def _clamp_dock_rect(
        self,
        dock: QDockWidget,
        rect: QRect,
        preferred_screen_name: Optional[str] = None,
    ) -> QRect:
        screens_info = get_available_screen_rects()
        screen_rects = [r for _, r in screens_info]
        if not screen_rects:
            return rect

        preferred_rect: Optional[QRect] = None
        if preferred_screen_name:
            for name, srect in screens_info:
                if name == preferred_screen_name:
                    preferred_rect = srect
                    break
        if preferred_rect is None and not is_rect_reachable_on_screens(rect, screen_rects):
            preferred_rect = self._main_window_screen_rect()

        return compute_clamped_floating_rect(
            rect,
            screen_rects,
            preferred_screen_rect=preferred_rect,
            min_size=dock.minimumSize(),
        )

    def _record_dock_geometry(self, dock: QDockWidget, *, user_initiated: bool = True) -> None:
        if self._suppress_geometry_recording:
            return
        key = dock.objectName()
        if not key or not dock.isFloating():
            return
        geom = dock.geometry()
        if geom.isValid() and geom.width() >= 40 and geom.height() >= 40:
            prev_geom = self._last_floating_geometries.get(key)
            self._last_floating_geometries[key] = QRect(geom)
            scr = dock.screen()
            if scr is not None:
                if scr.name():
                    self._last_floating_screens[key] = scr.name()
                self._last_floating_monitors[key] = build_screen_descriptor(scr)
            # Only clear a disconnected-monitor preference when the user
            # genuinely moved/resized the dock (not from programmatic clamping).
            if user_initiated and key in self._preferred_disconnected_state:
                moved_significantly = prev_geom is not None and (
                    abs(geom.x() - prev_geom.x()) > 4 or abs(geom.y() - prev_geom.y()) > 4
                )
                if self._is_drag_in_progress() or moved_significantly:
                    self._preferred_disconnected_state.pop(key, None)

    def _release_stale_dock_grab(self, dock: QDockWidget) -> None:
        """
        Qt6 Wayland bug workaround (verified via --dock-debug logs on Qt 6.12.1):
        After dragging a QDockWidget to another monitor on Wayland, qtwayland prints
        'This plugin supports grabbing the mouse only for popup windows' yet Qt's
        widget layer leaves QWidget.mouseGrabber() stuck on the floating QDockWidget
        even after MouseButtonRelease (btns=0), hijacking every click in MainWindow.

        Strictly event-driven (no polling timer): releases the stale widget-level
        mouse grab once all mouse buttons are up and the dock is no longer being dragged.
        """
        if not dock.isFloating():
            return
        if QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            return
        if QWidget.mouseGrabber() is dock:
            dock.releaseMouse()

    def _record_safety_intervention(self, kind: str, target: str, detail: str = "") -> None:
        self._safety_interventions.append({"kind": kind, "target": target, "detail": detail})
        if len(self._safety_interventions) > 64:
            self._safety_interventions = self._safety_interventions[-64:]

    @staticmethod
    def _release_grabs_owned_by(widget: QWidget) -> bool:
        """Releases any stale mouse or keyboard grab held by `widget` or its descendants."""
        released = False
        try:
            mg = QWidget.mouseGrabber()
            if mg is not None and (mg is widget or widget.isAncestorOf(mg)):
                mg.releaseMouse()
                released = True
            kg = QWidget.keyboardGrabber()
            if kg is not None and (kg is widget or widget.isAncestorOf(kg)):
                kg.releaseKeyboard()
                released = True
        except Exception:
            pass
        return released

    def ensure_main_window_visible(self) -> bool:
        """
        Validates that MainWindow is reachable on an active monitor (accounting for
        taskbars, negative coordinates, and DPI changes) without touching valid
        multi-monitor placements. Returns True if adjusted.
        """
        mw = self.main_window
        if mw.isMinimized() or is_wayland_platform():
            return False
        screens_info = get_available_screen_rects()
        screen_rects = [r for _, r in screens_info]
        if not screen_rects:
            return False
        geom = QRect(mw.frameGeometry() if mw.isVisible() else mw.geometry())
        if geom.width() < 200 or geom.height() < 150 or not is_rect_reachable_on_screens(geom, screen_rects):
            clamped = compute_clamped_floating_rect(
                QRect(mw.geometry()),
                screen_rects,
                preferred_screen_rect=self._main_window_screen_rect(),
                min_size=mw.minimumSize(),
            )
            mw.setGeometry(clamped)
            self._record_safety_intervention(
                "clamp_main_window",
                mw.objectName() or "MainWindow",
                f"from={geom.getRect()} to={clamped.getRect()}",
            )
            return True
        return False

    def ensure_dialog_visible(self, dialog: QDialog) -> bool:
        """
        Prevents invisible off-screen modal/non-modal QDialogs on Windows/X11
        (e.g. opened from a floating panel near an edge or after monitor disconnect /
        DPI change). Never modifies dialogs already validly positioned on any monitor.
        """
        if dialog is None or is_wayland_platform():
            return False
        try:
            if dialog.windowState() & Qt.WindowState.WindowMinimized:
                dialog.setWindowState(dialog.windowState() & ~Qt.WindowState.WindowMinimized)
            screens_info = get_available_screen_rects()
            screen_rects = [r for _, r in screens_info]
            if not screen_rects:
                return False
            geom = QRect(dialog.geometry())
            frame = QRect(dialog.frameGeometry()) if dialog.isVisible() else geom
            check_rect = frame if frame.isValid() and frame.width() > 0 else geom
            if (
                geom.width() < MIN_FLOATING_W
                or geom.height() < MIN_FLOATING_H
                or not is_rect_reachable_on_screens(check_rect, screen_rects)
            ):
                parent_w = dialog.parentWidget()
                pref_scr = parent_w.screen() if parent_w is not None else self.main_window.screen()
                pref_rect = QRect(pref_scr.availableGeometry()) if pref_scr is not None else self._main_window_screen_rect()
                clamped = compute_clamped_floating_rect(
                    geom,
                    screen_rects,
                    preferred_screen_rect=pref_rect,
                    min_size=dialog.minimumSize(),
                )
                dialog.setGeometry(clamped)
                self._record_safety_intervention(
                    "clamp_dialog",
                    type(dialog).__name__,
                    f"from={geom.getRect()} to={clamped.getRect()}",
                )
                return True
        except Exception:
            pass
        return False

    def _on_floating_dock_shown(self, dock: QDockWidget) -> None:
        """Ensures a newly shown floating dock (e.g. from View -> Dockable Panels) is reachable."""
        if not dock.isFloating() or dock.isHidden():
            return
        if dock.windowState() & Qt.WindowState.WindowMinimized:
            dock.setWindowState(dock.windowState() & ~Qt.WindowState.WindowMinimized)
        if not is_wayland_platform() and not self._is_drag_in_progress():
            screens_info = get_available_screen_rects()
            screen_rects = [r for _, r in screens_info]
            geom = QRect(dock.geometry())
            if screen_rects and (
                geom.width() < MIN_FLOATING_W
                or geom.height() < MIN_FLOATING_H
                or not is_rect_reachable_on_screens(geom, screen_rects)
            ):
                clamped = self._clamp_dock_rect(dock, geom)
                dock.setGeometry(clamped)
                self._record_safety_intervention(
                    "clamp_shown_dock",
                    dock.objectName() or dock.windowTitle(),
                    f"from={geom.getRect()} to={clamped.getRect()}",
                )

    def _on_main_window_restored_from_minimize(self) -> None:
        """Windows taskbar restore: ensure visible floating docks un-minimize and stay reachable."""
        for dock in self._docks:
            if dock.isFloating() and not dock.isHidden():
                if dock.windowState() & Qt.WindowState.WindowMinimized:
                    dock.setWindowState(dock.windowState() & ~Qt.WindowState.WindowMinimized)
                dock.raise_()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        etype = event.type()

        # Global safety guard for QDialogs (prevents invisible off-screen modal dialogs on Windows)
        if isinstance(watched, QDialog):
            if etype == QEvent.Type.Show:
                QTimer.singleShot(0, lambda d=watched: self.ensure_dialog_visible(d))
            elif etype in (QEvent.Type.Hide, QEvent.Type.Close):
                if self._release_grabs_owned_by(watched):
                    self._record_safety_intervention("release_dialog_grab", type(watched).__name__)
            return False

        # MainWindow minimize -> restore tracking (Windows taskbar restore of floating docks)
        if watched is self.main_window:
            if etype == QEvent.Type.WindowStateChange:
                is_min = bool(self.main_window.windowState() & Qt.WindowState.WindowMinimized)
                if self._mw_was_minimized and not is_min:
                    QTimer.singleShot(0, self._on_main_window_restored_from_minimize)
                self._mw_was_minimized = is_min
            return False

        if isinstance(watched, QDockWidget):
            if etype in (QEvent.Type.Move, QEvent.Type.Resize) and watched.isFloating():
                self._record_dock_geometry(watched)
            elif etype == QEvent.Type.Show and watched.isFloating():
                QTimer.singleShot(0, lambda d=watched: self._on_floating_dock_shown(d))
            elif etype in (QEvent.Type.Hide, QEvent.Type.Close):
                if self._release_grabs_owned_by(watched):
                    self._record_safety_intervention(
                        "release_dock_grab_on_hide", watched.objectName() or watched.windowTitle()
                    )
            elif etype in (
                QEvent.Type.MouseButtonRelease,
                QEvent.Type.NonClientAreaMouseButtonRelease,
            ):
                if watched.isFloating():
                    QTimer.singleShot(0, lambda d=watched: self._release_stale_dock_grab(d))
                if self._pending_visibility_check:
                    QTimer.singleShot(0, self._poll_pending_visibility_check)
            elif etype == QEvent.Type.WindowDeactivate and watched.isFloating():
                self._release_stale_dock_grab(watched)
            elif etype == QEvent.Type.GrabMouse and watched.isFloating():
                if QApplication.mouseButtons() == Qt.MouseButton.NoButton:
                    QTimer.singleShot(0, lambda d=watched: self._release_stale_dock_grab(d))
            elif etype == QEvent.Type.UngrabMouse:
                if self._pending_visibility_check:
                    QTimer.singleShot(0, self._poll_pending_visibility_check)
            elif etype in (
                getattr(QEvent.Type, "DevicePixelRatioChange", None),
                getattr(QEvent.Type, "ScreenChangeInternal", None),
            ):
                # Monitor/DPI changed: record new screen + crisp repaint only
                if watched.isFloating():
                    self._record_dock_geometry(watched)
                watched.update()
                inner = watched.widget()
                if inner is not None:
                    inner.update()
        return False

    # ------------------------------------------------------------------
    # RECOVERY & USER ACTIONS
    # ------------------------------------------------------------------
    def ensure_all_floating_docks_visible(
        self,
        force_onto_main_screen: bool = False,
    ) -> int:
        """
        Ensures every visible floating dock is reachable on an active monitor
        with a valid size. Returns the number of docks adjusted.
        """
        if not force_onto_main_screen and self._is_drag_in_progress():
            self._pending_visibility_check = True
            if not self._drag_finish_timer.isActive():
                self._drag_finish_timer.start()
            return 0
        adjusted = 0
        screens_info = get_available_screen_rects()
        screen_rects = [r for _, r in screens_info]
        main_rect = self._main_window_screen_rect()
        wayland = is_wayland_platform()

        cascade_offset = 0
        for dock in self._docks:
            if not dock.isFloating() or dock.isHidden():
                continue

            geom = QRect(dock.geometry())
            needs_move = force_onto_main_screen or (
                bool(screen_rects) and not is_rect_reachable_on_screens(geom, screen_rects)
            )
            needs_resize = geom.width() < MIN_FLOATING_W or geom.height() < MIN_FLOATING_H

            if needs_move or needs_resize:
                if wayland:
                    # Wayland forbids programmatic top-level positioning; fix size and raise
                    if needs_resize:
                        dock.resize(
                            max(MIN_FLOATING_W, geom.width(), 280),
                            max(MIN_FLOATING_H, geom.height(), 320),
                        )
                else:
                    target_screen = main_rect if force_onto_main_screen else None
                    new_rect = compute_clamped_floating_rect(
                        geom,
                        screen_rects,
                        preferred_screen_rect=target_screen,
                        min_size=dock.minimumSize(),
                    )
                    if force_onto_main_screen and main_rect is not None:
                        cx = main_rect.left() + 48 + cascade_offset
                        cy = main_rect.top() + 48 + cascade_offset
                        cascade_offset = (cascade_offset + 32) % 192
                        new_rect.moveTo(
                            min(cx, max(main_rect.left() + 12, main_rect.right() - new_rect.width() - 12)),
                            min(cy, max(main_rect.top() + 12, main_rect.bottom() - new_rect.height() - 12)),
                        )
                    dock.setGeometry(new_rect)
                adjusted += 1

            dock.show()
            dock.raise_()
            self._record_dock_geometry(dock, user_initiated=False)

        return adjusted

    def bring_all_panels_back(self) -> int:
        """
        View -> Bring All Panels Back:
        Moves all floating panels back onto the main monitor while keeping their
        floating state and sizes intact, raising them so none remain off-screen
        or on a secondary/disconnected monitor. Does NOT dock them or reset layout.
        """
        adjusted = self.ensure_all_floating_docks_visible(force_onto_main_screen=True)
        for dock in self._docks:
            if dock.isFloating() and not dock.isHidden():
                dock.show()
                dock.raise_()
        return adjusted

    def dock_all_panels(self) -> int:
        """
        View -> Dock All Panels:
        Re-docks every currently floating panel back into MainWindow without
        destroying panel state or resetting visibility of hidden panels.
        """
        redocked = 0
        for dock in self._docks:
            if dock.isFloating():
                was_visible = not dock.isHidden()
                dock.setFloating(False)
                if was_visible:
                    dock.show()
                    dock.raise_()
                redocked += 1
        return redocked

    # ------------------------------------------------------------------
    # PERSISTENCE (FLOATING GEOMETRY & MONITOR METADATA)
    # ------------------------------------------------------------------
    def clear_floating_history(self) -> None:
        """Clears cached floating geometries/screens (used when resetting to single-window default)."""
        self._last_floating_geometries.clear()
        self._last_floating_screens.clear()
        self._last_floating_monitors.clear()
        self._preferred_disconnected_state.clear()

    @staticmethod
    def _resolve_rect_on_screen(
        widget: QWidget,
        target_screen: QScreen,
        relative_pos: Any,
        raw_geom: Any,
    ) -> QRect:
        """
        Computes a clamped QRect on `target_screen` preferring relative offset
        `(rel_x, rel_y)` from `target_screen.availableGeometry().topLeft()` so
        panel positions survive OS monitor reordering and virtual desktop shifts.
        """
        avail = QRect(target_screen.availableGeometry())
        min_sz = widget.minimumSize()
        min_w = max(MIN_FLOATING_W, min_sz.width())
        min_h = max(MIN_FLOATING_H, min_sz.height())

        if (
            isinstance(raw_geom, (list, tuple))
            and len(raw_geom) == 4
            and all(isinstance(v, (int, float)) for v in raw_geom)
        ):
            w = max(min_w, int(raw_geom[2]))
            h = max(min_h, int(raw_geom[3]))
            fallback_x, fallback_y = int(raw_geom[0]), int(raw_geom[1])
        else:
            cur = widget.geometry()
            w = max(min_w, cur.width(), 280)
            h = max(min_h, cur.height(), 300)
            fallback_x, fallback_y = avail.left() + 24, avail.top() + 24

        max_w = max(MIN_FLOATING_W, avail.width() - 24)
        max_h = max(MIN_FLOATING_H, avail.height() - 24)
        w = min(w, max_w)
        h = min(h, max_h)

        if (
            isinstance(relative_pos, (list, tuple))
            and len(relative_pos) == 2
            and all(isinstance(v, (int, float)) for v in relative_pos)
        ):
            x = avail.left() + int(relative_pos[0])
            y = avail.top() + int(relative_pos[1])
        else:
            x, y = fallback_x, fallback_y

        x = max(avail.left(), min(x, max(avail.left(), avail.right() - w + 1)))
        y = max(avail.top(), min(y, max(avail.top(), avail.bottom() - h + 1)))
        return QRect(x, y, w, h)

    def export_main_window_metadata(self) -> Dict[str, Any]:
        """Captures MainWindow monitor descriptor, relative position, normal geometry, and maximized state."""
        mw = self.main_window
        is_max = bool(mw.windowState() & Qt.WindowState.WindowMaximized) or mw.isMaximized()
        geom = mw.normalGeometry() if is_max and mw.normalGeometry().isValid() else mw.geometry()
        scr = mw.screen()
        monitor_desc = build_screen_descriptor(scr)
        rel_pos = None
        if scr is not None and geom.isValid():
            avail = scr.availableGeometry()
            rel_pos = [geom.x() - avail.x(), geom.y() - avail.y()]
        return {
            "screen_name": scr.name() if scr is not None and scr.name() else "",
            "monitor": monitor_desc,
            "relative_pos": rel_pos,
            "geometry": [geom.x(), geom.y(), geom.width(), geom.height()] if geom.isValid() else None,
            "maximized": is_max,
        }

    def apply_main_window_metadata(self, data: Optional[Dict[str, Any]]) -> None:
        """Restores MainWindow's saved monitor, relative/clamped geometry, and maximized state."""
        if not isinstance(data, dict):
            return
        mw = self.main_window
        scr_name = str(data.get("screen_name", "") or "")
        monitor_desc = data.get("monitor") if isinstance(data.get("monitor"), dict) else None
        rel_pos = data.get("relative_pos")
        raw_geom = data.get("geometry")
        want_max = bool(data.get("maximized", False))

        target_screen = find_screen_by_descriptor(descriptor=monitor_desc, screen_name=scr_name)
        if target_screen is not None:
            assign_widget_screen(mw, screen=target_screen)

        if (
            isinstance(raw_geom, (list, tuple))
            and len(raw_geom) == 4
            and all(isinstance(v, (int, float)) for v in raw_geom)
        ):
            saved_rect = QRect(
                int(raw_geom[0]),
                int(raw_geom[1]),
                int(raw_geom[2]),
                int(raw_geom[3]),
            )
            if is_wayland_platform():
                mw.resize(
                    max(mw.minimumWidth(), saved_rect.width()),
                    max(mw.minimumHeight(), saved_rect.height()),
                )
            elif target_screen is not None:
                clamped = self._resolve_rect_on_screen(mw, target_screen, rel_pos, raw_geom)
                mw.setGeometry(clamped)
            else:
                screens_info = get_available_screen_rects()
                screen_rects = [r for _, r in screens_info]
                clamped = compute_clamped_floating_rect(
                    saved_rect,
                    screen_rects,
                    preferred_screen_rect=self._main_window_screen_rect(),
                    min_size=mw.minimumSize(),
                )
                mw.setGeometry(clamped)

        if want_max:
            mw.setWindowState(mw.windowState() | Qt.WindowState.WindowMaximized)

    def export_metadata(self) -> Dict[str, Dict[str, Any]]:
        """
        Captures explicit multi-monitor metadata for all registered docks:
        stable objectName, floating state, visibility, dock area, tab group &
        active tab, monitor fingerprint, relative-to-monitor position, normal
        geometry, and maximized state. Preserves preferred monitor metadata for
        docks temporarily relocated due to a disconnected display.
        """
        data: Dict[str, Dict[str, Any]] = {}
        for dock in self._docks:
            key = dock.objectName()
            if not key:
                continue
            floating = dock.isFloating()
            tab_peers = [
                d.objectName()
                for d in self.main_window.tabifiedDockWidgets(dock)
                if d.objectName()
            ] if not floating else []
            tab_active = bool(not floating and not dock.isHidden() and (not tab_peers or not dock.visibleRegion().isEmpty()))

            entry: Dict[str, Any] = {
                "floating": floating,
                "visible": not dock.isHidden(),
                "area": int(self.main_window.dockWidgetArea(dock).value),
                "screen_name": "",
                "monitor": {},
                "relative_pos": None,
                "maximized": False,
                "tab_group": tab_peers,
                "tab_active": tab_active,
            }
            if floating:
                is_max = bool(dock.windowState() & Qt.WindowState.WindowMaximized) or dock.isMaximized()
                geom = dock.normalGeometry() if is_max and dock.normalGeometry().isValid() else dock.geometry()
                if geom is not None and geom.isValid():
                    entry["geometry"] = [geom.x(), geom.y(), geom.width(), geom.height()]
                entry["maximized"] = is_max

                # If this dock was temporarily clamped from a disconnected monitor
                # and the user hasn't manually moved it, preserve preferred monitor intent.
                pref = self._preferred_disconnected_state.get(key)
                if pref:
                    entry["screen_name"] = str(pref.get("screen_name", "") or "")
                    entry["monitor"] = dict(pref.get("monitor") or {})
                    entry["relative_pos"] = pref.get("relative_pos")
                    if pref.get("geometry") and "geometry" not in entry:
                        entry["geometry"] = pref["geometry"]
                else:
                    scr = dock.screen()
                    monitor_desc = build_screen_descriptor(scr) if scr is not None else self._last_floating_monitors.get(key, {})
                    entry["monitor"] = monitor_desc
                    entry["screen_name"] = (
                        scr.name()
                        if scr is not None and scr.name()
                        else str(monitor_desc.get("name", "") or self._last_floating_screens.get(key, ""))
                    )
                    if scr is not None and geom is not None and geom.isValid():
                        avail = scr.availableGeometry()
                        entry["relative_pos"] = [geom.x() - avail.x(), geom.y() - avail.y()]
            data[key] = entry
        return data

    def record_restore_step(self, step: str, detail: str = "") -> None:
        """Appends a timestamped step to the workspace restoration trace for Export Diagnostics."""
        self._restore_trace.append({"step": step, "detail": detail})
        if len(self._restore_trace) > 64:
            self._restore_trace = self._restore_trace[-64:]

    def build_shutdown_snapshot(self) -> Dict[str, Any]:
        """Captures the exact pre-close monitor & geometry state for shutdown/startup diagnostics."""
        import time as _time
        return {
            "timestamp": round(_time.time(), 3),
            "qt_platform": (QGuiApplication.platformName() or "") if QGuiApplication.instance() else "",
            "main_window": self.export_main_window_metadata(),
            "docks": self.export_metadata(),
        }

    @staticmethod
    def _detect_kde_kwin_versions() -> Tuple[str, str]:
        """Safely reads KDE Plasma / KWin version info on Linux without side effects."""
        import os as _os
        import shutil as _shutil
        import subprocess as _subprocess

        desktop = (_os.environ.get("XDG_CURRENT_DESKTOP", "") or "").upper()
        plasma_ver = _os.environ.get("KDE_SESSION_VERSION", "")
        kwin_ver = ""
        if "KDE" in desktop or plasma_ver:
            kwin_bin = _shutil.which("kwin_wayland") or _shutil.which("kwin_x11")
            if kwin_bin:
                try:
                    out = _subprocess.check_output(
                        [kwin_bin, "--version"], text=True, timeout=1.5, stderr=_subprocess.DEVNULL
                    ).strip()
                    kwin_ver = out.splitlines()[0] if out else ""
                except Exception:
                    pass
            plasma_bin = _shutil.which("plasmashell")
            if plasma_bin:
                try:
                    out = _subprocess.check_output(
                        [plasma_bin, "--version"], text=True, timeout=1.5, stderr=_subprocess.DEVNULL
                    ).strip()
                    if out:
                        plasma_ver = out.splitlines()[0]
                except Exception:
                    pass
        return plasma_ver, kwin_ver

    def build_workspace_diagnostics(
        self, last_shutdown_snapshot: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Builds a comprehensive Multi-Monitor Workspace Diagnostics snapshot
        for Export Diagnostics (no separate competing system).
        """
        import os as _os
        import platform as _platform
        from PyQt6.QtCore import QT_VERSION_STR, PYQT_VERSION_STR

        app = QGuiApplication.instance()
        platform_name = (QGuiApplication.platformName() or "") if app is not None else ""
        wayland = is_wayland_platform()
        screens = [build_screen_descriptor(s) for s in (app.screens() if app is not None else []) if s is not None]
        screen_rects = [r for _, r in get_available_screen_rects()]
        plasma_ver, kwin_ver = self._detect_kde_kwin_versions()

        docks_report: Dict[str, Dict[str, Any]] = {}
        for dock in self._docks:
            key = dock.objectName()
            if not key:
                continue
            cur_scr = dock.screen()
            cur_geom = dock.geometry()
            cur_frame = dock.frameGeometry()
            actual_mon = cur_scr.name() if cur_scr is not None else ""
            tel = dict(self._dock_restore_telemetry.get(key, {}))
            tel["floating"] = dock.isFloating()
            tel["visible"] = not dock.isHidden()
            tel["minimized"] = dock.isMinimized()
            tel["maximized"] = dock.isMaximized()
            tel["window_modality"] = str(dock.windowModality().name)
            tel["actual_monitor"] = actual_mon
            tel["actual_geometry"] = [cur_geom.x(), cur_geom.y(), cur_geom.width(), cur_geom.height()]
            tel["frame_geometry"] = [cur_frame.x(), cur_frame.y(), cur_frame.width(), cur_frame.height()]
            tel["reachable"] = is_rect_reachable_on_screens(cur_frame if dock.isVisible() else cur_geom, screen_rects)
            tel["preferred_disconnected"] = key in self._preferred_disconnected_state
            saved_mon = str(tel.get("saved_monitor", "") or "")
            tel["monitor_mismatch"] = bool(dock.isFloating() and saved_mon and actual_mon and saved_mon != actual_mon)
            docks_report[key] = tel

        mw = self.main_window
        mw_scr = mw.screen()
        mw_geom = mw.geometry()
        mw_frame = mw.frameGeometry()

        mg = QWidget.mouseGrabber()
        kg = QWidget.keyboardGrabber()
        qapp = QApplication.instance()
        active_modal = qapp.activeModalWidget() if isinstance(qapp, QApplication) else None
        active_popup = qapp.activePopupWidget() if isinstance(qapp, QApplication) else None

        open_dialogs: List[Dict[str, Any]] = []
        if isinstance(qapp, QApplication):
            for w in qapp.topLevelWidgets():
                if isinstance(w, QDialog) and w.isVisible():
                    dg = w.geometry()
                    df = w.frameGeometry()
                    ds = w.screen()
                    open_dialogs.append({
                        "class": type(w).__name__,
                        "title": w.windowTitle(),
                        "modal": w.isModal(),
                        "window_modality": str(w.windowModality().name),
                        "minimized": w.isMinimized(),
                        "maximized": w.isMaximized(),
                        "monitor": ds.name() if ds is not None else "",
                        "geometry": [dg.x(), dg.y(), dg.width(), dg.height()],
                        "reachable": is_rect_reachable_on_screens(df, screen_rects),
                    })

        return {
            "os_platform": _platform.platform(),
            "qt_version": QT_VERSION_STR,
            "pyqt_version": PYQT_VERSION_STR,
            "kde_plasma_version": plasma_ver,
            "kwin_version": kwin_ver,
            "qt_platform": platform_name,
            "xdg_session_type": _os.environ.get("XDG_SESSION_TYPE", ""),
            "xdg_current_desktop": _os.environ.get("XDG_CURRENT_DESKTOP", ""),
            "wayland_display": _os.environ.get("WAYLAND_DISPLAY", ""),
            "display": _os.environ.get("DISPLAY", ""),
            "supports_programmatic_positioning": not wayland,
            "wayland_note": (
                "Standard Wayland (xdg-shell) does not allow applications to force top-level "
                "window positions or target monitors; KWin places new non-fullscreen windows on "
                "the active/parent monitor. Enable Preferences -> Appearance -> XWayland (xcb) "
                "compatibility or use KWin Window Rules for exact per-monitor restoration."
                if wayland
                else ""
            ),
            "input_state": {
                "mouse_grabber": f"{type(mg).__name__}({mg.objectName()})" if mg is not None else None,
                "keyboard_grabber": f"{type(kg).__name__}({kg.objectName()})" if kg is not None else None,
                "active_modal_widget": type(active_modal).__name__ if active_modal is not None else None,
                "active_popup_widget": type(active_popup).__name__ if active_popup is not None else None,
            },
            "monitors": screens,
            "main_window": {
                "actual_monitor": mw_scr.name() if mw_scr is not None else "",
                "actual_geometry": [mw_geom.x(), mw_geom.y(), mw_geom.width(), mw_geom.height()],
                "frame_geometry": [mw_frame.x(), mw_frame.y(), mw_frame.width(), mw_frame.height()],
                "visible": mw.isVisible(),
                "minimized": mw.isMinimized(),
                "maximized": mw.isMaximized(),
                "window_modality": str(mw.windowModality().name),
                "reachable": is_rect_reachable_on_screens(mw_frame if mw.isVisible() else mw_geom, screen_rects),
            },
            "open_dialogs": open_dialogs,
            "safety_interventions": list(self._safety_interventions),
            "last_shutdown_snapshot": last_shutdown_snapshot if isinstance(last_shutdown_snapshot, dict) else {},
            "restore_sequence": list(self._restore_trace),
            "docks": docks_report,
        }

    def apply_metadata(self, data: Optional[Dict[str, Any]]) -> None:
        """
        Restores floating dock windows, multi-monitor positions (using stable
        monitor descriptors + relative coordinates), maximized state, and tab
        groups safely after QMainWindow.restoreState(). If a saved monitor is
        temporarily disconnected, the panel is clamped onto an available screen
        while preserving its preferred monitor metadata for future reconnects.
        """
        if not isinstance(data, dict):
            self.ensure_all_floating_docks_visible()
            return

        wayland = is_wayland_platform()
        dock_map = {d.objectName(): d for d in self._docks if d.objectName()}
        docks_to_raise_in_tabs: List[QDockWidget] = []

        self.record_restore_step("apply_metadata.start", f"entries={len(data)}")
        self._suppress_geometry_recording = True
        try:
            for key, entry in data.items():
                dock = dock_map.get(key)
                if dock is None or not isinstance(entry, dict):
                    continue

                want_floating = bool(entry.get("floating", False))
                want_visible = bool(entry.get("visible", True))
                want_max = bool(entry.get("maximized", False))
                scr_name = str(entry.get("screen_name", "") or "")
                monitor_desc = entry.get("monitor") if isinstance(entry.get("monitor"), dict) else None
                rel_pos = entry.get("relative_pos")
                raw_geom = entry.get("geometry")

                if want_floating:
                    if not dock.isFloating():
                        dock.setFloating(True)
                    dock.setWindowModality(Qt.WindowModality.NonModal)
                    dock.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
                    dock.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)

                    target_screen = find_screen_by_descriptor(descriptor=monitor_desc, screen_name=scr_name)
                    had_saved_monitor = bool(scr_name or (monitor_desc and any(monitor_desc.values())))
                    fallback_clamped = False

                    if target_screen is not None:
                        assign_widget_screen(dock, screen=target_screen)
                        self._last_floating_screens[key] = target_screen.name() or scr_name
                        self._last_floating_monitors[key] = build_screen_descriptor(target_screen)
                        self._preferred_disconnected_state.pop(key, None)
                    elif had_saved_monitor:
                        fallback_clamped = True
                        # Monitor is temporarily disconnected: remember user's original preference
                        self._preferred_disconnected_state[key] = {
                            "screen_name": scr_name,
                            "monitor": dict(monitor_desc or {}),
                            "relative_pos": list(rel_pos) if isinstance(rel_pos, (list, tuple)) else None,
                            "geometry": list(raw_geom) if isinstance(raw_geom, (list, tuple)) else None,
                        }

                    applied_rect: Optional[QRect] = None
                    if (
                        isinstance(raw_geom, (list, tuple))
                        and len(raw_geom) == 4
                        and all(isinstance(v, (int, float)) for v in raw_geom)
                    ):
                        saved_rect = QRect(
                            int(raw_geom[0]),
                            int(raw_geom[1]),
                            int(raw_geom[2]),
                            int(raw_geom[3]),
                        )
                        if wayland:
                            dock.resize(
                                max(MIN_FLOATING_W, saved_rect.width()),
                                max(MIN_FLOATING_H, saved_rect.height()),
                            )
                            applied_rect = QRect(dock.geometry())
                        elif target_screen is not None:
                            clamped = self._resolve_rect_on_screen(dock, target_screen, rel_pos, raw_geom)
                            dock.setGeometry(clamped)
                            applied_rect = QRect(clamped)
                        else:
                            clamped = self._clamp_dock_rect(
                                dock, saved_rect, preferred_screen_name=scr_name
                            )
                            dock.setGeometry(clamped)
                            applied_rect = QRect(clamped)
                            fallback_clamped = True
                        self._last_floating_geometries[key] = QRect(dock.geometry())

                    if want_max:
                        dock.setWindowState(dock.windowState() | Qt.WindowState.WindowMaximized)

                    if want_visible:
                        dock.show()
                        if target_screen is not None:
                            assign_widget_screen(dock, screen=target_screen)
                        dock.raise_()
                    else:
                        dock.hide()

                    self._dock_restore_telemetry[key] = {
                        "saved_monitor": scr_name or str((monitor_desc or {}).get("name", "")),
                        "saved_geometry": list(raw_geom) if isinstance(raw_geom, (list, tuple)) else None,
                        "saved_relative_pos": list(rel_pos) if isinstance(rel_pos, (list, tuple)) else None,
                        "target_monitor": target_screen.name() if target_screen is not None else "",
                        "applied_geometry": (
                            [applied_rect.x(), applied_rect.y(), applied_rect.width(), applied_rect.height()]
                            if applied_rect is not None
                            else None
                        ),
                        "fallback_clamped": fallback_clamped,
                        "wayland_position_restricted": wayland,
                    }
                else:
                    # Explicitly docked: never float a panel just because a stale
                    # geometry exists or restoreState left it detached.
                    self._preferred_disconnected_state.pop(key, None)
                    if dock.isFloating():
                        dock.setFloating(False)
                    if not want_visible and not dock.isHidden():
                        dock.hide()
                    elif want_visible and bool(entry.get("tab_active", False)):
                        docks_to_raise_in_tabs.append(dock)
                    self._dock_restore_telemetry[key] = {
                        "saved_monitor": "",
                        "saved_geometry": None,
                        "saved_relative_pos": None,
                        "target_monitor": "",
                        "applied_geometry": None,
                        "fallback_clamped": False,
                        "wayland_position_restricted": False,
                    }
        finally:
            self._suppress_geometry_recording = False
        self.record_restore_step("apply_metadata.done", f"docks={len(self._dock_restore_telemetry)}")

        for dock in docks_to_raise_in_tabs:
            if not dock.isFloating() and not dock.isHidden():
                dock.raise_()

        self.ensure_all_floating_docks_visible()


# ==============================================================================
# SHARED RESIZABLE / MAXIMIZABLE DIALOG HELPERS (WINDOWS + LINUX)
# ==============================================================================
def configure_resizable_dialog(dialog: QDialog) -> None:
    """
    Ensures a large QDialog can be freely resized and maximized on Windows
    (where QDialog omits WS_MAXIMIZEBOX/WS_MINIMIZEBOX by default) as well as
    Linux X11 and Wayland.
    """
    flags = dialog.windowFlags()
    flags &= ~Qt.WindowType.MSWindowsFixedSizeDialogHint
    flags |= (
        Qt.WindowType.Window
        | Qt.WindowType.WindowTitleHint
        | Qt.WindowType.WindowSystemMenuHint
        | Qt.WindowType.WindowMinimizeButtonHint
        | Qt.WindowType.WindowMaximizeButtonHint
        | Qt.WindowType.WindowCloseButtonHint
    )
    dialog.setWindowFlags(flags)
    dialog.setSizeGripEnabled(True)


def save_dialog_geometry(
    dialog: QDialog,
    settings_key: str,
    splitter: Optional[QSplitter] = None,
) -> None:
    """Saves normal geometry, maximized state, and optional splitter state."""
    if not settings_key:
        return
    settings = QSettings("TileSetMapMaker", "TileSetMapMaker")
    is_max = bool(dialog.windowState() & Qt.WindowState.WindowMaximized) or dialog.isMaximized()
    rect = dialog.normalGeometry() if is_max and dialog.normalGeometry().isValid() else dialog.geometry()
    if rect.isValid() and rect.width() >= 200 and rect.height() >= 150:
        settings.setValue(
            f"{settings_key}/rect",
            [rect.x(), rect.y(), rect.width(), rect.height()],
        )
    settings.setValue(f"{settings_key}/maximized", is_max)
    if splitter is not None:
        settings.setValue(f"{settings_key}/splitter", splitter.saveState())


def restore_dialog_geometry(
    dialog: QDialog,
    settings_key: str,
    default_size: Optional[QSize] = None,
    splitter: Optional[QSplitter] = None,
) -> bool:
    """
    Restores saved dialog geometry, multi-monitor position (clamped to active
    screens if a monitor was disconnected), maximized state, and splitter sizes.
    Returns True if maximized state was restored.
    """
    if not settings_key:
        return False
    settings = QSettings("TileSetMapMaker", "TileSetMapMaker")
    raw_rect = settings.value(f"{settings_key}/rect")
    screens_info = get_available_screen_rects()
    screen_rects = [r for _, r in screens_info]

    if isinstance(raw_rect, (list, tuple)) and len(raw_rect) == 4:
        try:
            saved = QRect(int(raw_rect[0]), int(raw_rect[1]), int(raw_rect[2]), int(raw_rect[3]))
            if is_wayland_platform():
                dialog.resize(
                    max(dialog.minimumWidth(), saved.width()),
                    max(dialog.minimumHeight(), saved.height()),
                )
            else:
                clamped = compute_clamped_floating_rect(
                    saved, screen_rects, min_size=dialog.minimumSize()
                )
                dialog.setGeometry(clamped)
        except Exception:
            if default_size is not None:
                dialog.resize(default_size)
    elif default_size is not None:
        dialog.resize(default_size)

    if splitter is not None:
        sp_state = settings.value(f"{settings_key}/splitter")
        if isinstance(sp_state, QByteArray) and not sp_state.isEmpty():
            splitter.restoreState(sp_state)

    was_max = settings.value(f"{settings_key}/maximized", False, type=bool)
    dialog.setWindowState(dialog.windowState() & ~Qt.WindowState.WindowMinimized)
    if was_max:
        dialog.setWindowState(dialog.windowState() | Qt.WindowState.WindowMaximized)
    return bool(was_max)
