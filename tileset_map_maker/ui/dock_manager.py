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

    # Clamp dimensions so the window fits inside the target screen
    max_w = max(MIN_FLOATING_W, target_screen.width() - 24)
    max_h = max(MIN_FLOATING_H, target_screen.height() - 24)
    w = min(w, max_w)
    h = min(h, max_h)

    # If already reachable on some screen and size is valid, keep position
    candidate = QRect(rect.left(), rect.top(), w, h)
    if is_rect_reachable_on_screens(candidate, screen_rects):
        return candidate

    # Clamp position into target_screen while preserving relative intent
    x = max(target_screen.left() + 12, min(rect.left(), target_screen.right() - w - 12))
    y = max(target_screen.top() + 12, min(rect.top(), target_screen.bottom() - h - 12))
    return QRect(x, y, w, h)


class DockManager(QObject):
    """
    Centralized manager for all QDockWidgets in MainWindow.

    Responsibilities:
    - Upgrades floating docks from fragile Qt.WindowType.Tool popups into
      full independent application tool windows (Qt.WindowType.Window) so they
      never vanish on focus change, tool switch, or multi-monitor moves.
    - Guarantees WA_DeleteOnClose=False so closing a floating dock only hides it.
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
        self._applying_flags: set[int] = set()
        self._pending_float_upgrades: set[QDockWidget] = set()
        self._pending_visibility_check: bool = False
        self._last_floating_geometries: Dict[str, QRect] = {}
        self._last_floating_screens: Dict[str, str] = {}
        self._connected_screens: set[int] = set()

        # Polls cleanly until an active OS/Qt dock drag finishes (mouseButtons==NoButton & mouseGrabber==None)
        # so we NEVER destroy/recreate native window handles mid-drag!
        self._drag_finish_timer = QTimer(self)
        self._drag_finish_timer.setInterval(35)
        self._drag_finish_timer.timeout.connect(self._poll_pending_post_drag_work)

        app = QGuiApplication.instance()
        if app is not None:
            app.screenAdded.connect(self._on_screens_changed)
            app.screenRemoved.connect(self._on_screens_changed)
            for scr in app.screens():
                self._watch_screen(scr)

    @staticmethod
    def _is_drag_in_progress() -> bool:
        """
        Returns True while a mouse button is held down or any widget holds a
        Qt mouse grab (e.g. during QDockWidget titlebar undock/re-dock drag).
        Calling setWindowFlags()/setGeometry() while True destroys the native
        window handle mid-drag and wedges Qt's mouse-grab / drag state!
        """
        try:
            if QApplication.mouseButtons() != Qt.MouseButton.NoButton:
                return True
            if QWidget.mouseGrabber() is not None:
                return True
        except Exception:
            pass
        return False

    def _schedule_floating_upgrade(self, dock: QDockWidget) -> None:
        self._pending_float_upgrades.add(dock)
        if not self._drag_finish_timer.isActive():
            self._drag_finish_timer.start()

    def _poll_pending_post_drag_work(self) -> None:
        if self._is_drag_in_progress():
            return
        self._drag_finish_timer.stop()
        # Wait one event-loop tick so QDockWidgetPrivate::endDrag() finishes 100% cleanly
        QTimer.singleShot(0, self._flush_pending_post_drag_work)

    def _flush_pending_post_drag_work(self) -> None:
        if self._is_drag_in_progress():
            if not self._drag_finish_timer.isActive():
                self._drag_finish_timer.start()
            return

        pending = list(self._pending_float_upgrades)
        self._pending_float_upgrades.clear()
        for dock in pending:
            if dock in self._docks and dock.isFloating():
                self._configure_floating_window(dock, allow_during_drag=False)

        if self._pending_visibility_check:
            self._pending_visibility_check = False
            self.ensure_all_floating_docks_visible()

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
        QTimer.singleShot(150, self.ensure_all_floating_docks_visible)

    def register_dock(self, dock: QDockWidget) -> None:
        """Registers a QDockWidget under unified multi-monitor management."""
        if dock in self._docks:
            return
        self._docks.append(dock)
        dock.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        dock.topLevelChanged.connect(
            lambda floating, d=dock: self._on_dock_top_level_changed(d, floating)
        )
        dock.installEventFilter(self)

    def registered_docks(self) -> List[QDockWidget]:
        return list(self._docks)

    def _on_dock_top_level_changed(self, dock: QDockWidget, floating: bool) -> None:
        dock_id = id(dock)
        if dock_id in self._applying_flags:
            return

        if floating:
            # CRITICAL: If the user is actively dragging the dock titlebar (mouse held
            # or grab active), defer setWindowFlags() until the drag ends cleanly!
            if self._is_drag_in_progress():
                self._schedule_floating_upgrade(dock)
            else:
                self._configure_floating_window(dock, allow_during_drag=False)
        else:
            # Docked back into MainWindow: cancel any pending float upgrade & forget stale floating state
            self._pending_float_upgrades.discard(dock)
            key = dock.objectName()
            if key:
                self._last_floating_geometries.pop(key, None)
                self._last_floating_screens.pop(key, None)
            dock.setWindowOpacity(1.0)
            dock.updateGeometry()

    def _configure_floating_window(
        self, dock: QDockWidget, *, allow_during_drag: bool = False
    ) -> None:
        """
        Converts a floating QDockWidget from Qt.WindowType.Tool (which Linux
        WMs and multi-monitor setups often hide or lose on deactivate) into a
        first-class independent Window owned by the application.

        NEVER runs while a mouse drag or grab is active unless explicitly forced,
        preventing native window destruction mid-drag (which freezes input).
        """
        if not dock.isFloating():
            return
        if not allow_during_drag and self._is_drag_in_progress():
            self._schedule_floating_upgrade(dock)
            return

        dock_id = id(dock)
        if dock_id in self._applying_flags:
            return

        self._applying_flags.add(dock_id)
        try:
            was_visible = not dock.isHidden()
            current_geom = QRect(dock.geometry())

            # Replace WindowType.Tool with full Window while preserving Qt dock hints
            cur_flags = dock.windowFlags()
            cur_type = cur_flags & Qt.WindowType.WindowType_Mask
            flags_changed = False
            if cur_type != Qt.WindowType.Window:
                desired_flags = (
                    (cur_flags & ~Qt.WindowType.WindowType_Mask)
                    | Qt.WindowType.Window
                    | Qt.WindowType.WindowMinMaxButtonsHint
                )
                dock.setWindowFlags(desired_flags)
                flags_changed = True

            dock.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
            dock.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)

            # Ensure sensible minimum & actual size so floating window never collapses to 0x0
            if current_geom.width() < MIN_FLOATING_W or current_geom.height() < MIN_FLOATING_H:
                hint = dock.sizeHint()
                w = max(MIN_FLOATING_W, hint.width(), 280)
                h = max(MIN_FLOATING_H, hint.height(), 300)
                dock.resize(w, h)
                current_geom.setSize(QSize(w, h))

            # On non-Wayland platforms, preserve exact multi-monitor position and only
            # clamp if the window is genuinely unreachable on all active screens
            if not is_wayland_platform():
                clamped = self._clamp_dock_rect(dock, current_geom)
                if clamped != current_geom:
                    dock.setGeometry(clamped)
                elif flags_changed and current_geom.isValid():
                    # Preserve exact Monitor 2 coordinates after setWindowFlags()
                    dock.setGeometry(current_geom)

            # setWindowFlags() hides visible widgets in Qt — restore visibility only when needed
            if was_visible and (flags_changed or not dock.isVisible()):
                dock.show()
                dock.raise_()

            self._record_dock_geometry(dock)
        finally:
            self._applying_flags.discard(dock_id)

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

    def _record_dock_geometry(self, dock: QDockWidget) -> None:
        key = dock.objectName()
        if not key or not dock.isFloating():
            return
        geom = dock.geometry()
        if geom.isValid() and geom.width() >= 40 and geom.height() >= 40:
            self._last_floating_geometries[key] = QRect(geom)
            scr = dock.screen()
            if scr is not None and scr.name():
                self._last_floating_screens[key] = scr.name()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if isinstance(watched, QDockWidget):
            etype = event.type()
            if etype in (QEvent.Type.Move, QEvent.Type.Resize) and watched.isFloating():
                self._record_dock_geometry(watched)
            elif etype in (
                QEvent.Type.MouseButtonRelease,
                QEvent.Type.NonClientAreaMouseButtonRelease,
                QEvent.Type.UngrabMouse,
            ):
                if self._pending_float_upgrades or self._pending_visibility_check:
                    QTimer.singleShot(0, self._poll_pending_post_drag_work)
            elif etype == QEvent.Type.Show and watched.isFloating():
                if id(watched) not in self._applying_flags:
                    cur_type = watched.windowFlags() & Qt.WindowType.WindowType_Mask
                    if cur_type != Qt.WindowType.Window:
                        self._schedule_floating_upgrade(watched)
            elif etype in (
                getattr(QEvent.Type, "DevicePixelRatioChange", None),
                getattr(QEvent.Type, "ScreenChangeInternal", None),
            ):
                # Monitor/DPI changed: crisp repaint only — never recreate window flags or reload assets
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

            # Make sure window flags are upgraded
            cur_type = dock.windowFlags() & Qt.WindowType.WindowType_Mask
            if cur_type != Qt.WindowType.Window:
                self._configure_floating_window(dock)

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
            self._record_dock_geometry(dock)

        return adjusted

    def bring_all_panels_back(self) -> int:
        """
        View -> Bring All Panels Back:
        Recovers all floating panels onto currently reachable screens (keeping
        their floating state & sizes intact) and raises them so none remain
        hidden off-screen or behind other windows. Does NOT reset docked layout.
        """
        adjusted = self.ensure_all_floating_docks_visible(force_onto_main_screen=False)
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

    def export_metadata(self) -> Dict[str, Dict[str, Any]]:
        """
        Captures explicit multi-monitor metadata for all registered docks
        (floating state, visibility, dock area, and geometry ONLY when currently floating).
        """
        data: Dict[str, Dict[str, Any]] = {}
        for dock in self._docks:
            key = dock.objectName()
            if not key:
                continue
            floating = dock.isFloating()
            entry: Dict[str, Any] = {
                "floating": floating,
                "visible": not dock.isHidden(),
                "area": int(self.main_window.dockWidgetArea(dock).value),
                "screen_name": "",
            }
            if floating:
                geom = dock.geometry()
                if geom is not None and geom.isValid():
                    entry["geometry"] = [geom.x(), geom.y(), geom.width(), geom.height()]
                scr = dock.screen()
                entry["screen_name"] = (
                    scr.name() if scr is not None else self._last_floating_screens.get(key, "")
                )
            data[key] = entry
        return data

    def apply_metadata(self, data: Optional[Dict[str, Any]]) -> None:
        """
        Restores floating dock windows and multi-monitor positions safely after
        QMainWindow.restoreState(). If a saved monitor is no longer connected,
        the floating dock is cleanly relocated to an available screen.
        """
        if not isinstance(data, dict):
            self.ensure_all_floating_docks_visible()
            return

        wayland = is_wayland_platform()
        dock_map = {d.objectName(): d for d in self._docks if d.objectName()}

        for key, entry in data.items():
            dock = dock_map.get(key)
            if dock is None or not isinstance(entry, dict):
                continue

            want_floating = bool(entry.get("floating", False))
            want_visible = bool(entry.get("visible", True))
            scr_name = str(entry.get("screen_name", "") or "")
            raw_geom = entry.get("geometry")

            if want_floating:
                if not dock.isFloating():
                    dock.setFloating(True)
                self._configure_floating_window(dock)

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
                    else:
                        clamped = self._clamp_dock_rect(
                            dock, saved_rect, preferred_screen_name=scr_name
                        )
                        dock.setGeometry(clamped)
                    self._last_floating_geometries[key] = QRect(dock.geometry())
                    if scr_name:
                        self._last_floating_screens[key] = scr_name

                if want_visible:
                    dock.show()
                    dock.raise_()
                else:
                    dock.hide()
            else:
                # Explicitly docked: never float a panel just because a stale
                # geometry exists or restoreState left it detached.
                if dock.isFloating():
                    dock.setFloating(False)
                if not want_visible and not dock.isHidden():
                    dock.hide()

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
    if was_max:
        dialog.setWindowState(dialog.windowState() | Qt.WindowState.WindowMaximized)
    return bool(was_max)
