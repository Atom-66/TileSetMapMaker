# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""
Opt-in file-logging diagnostics for multi-monitor QDockWidget input/focus debugging.

Enabled ONLY when launched with `--dock-debug` or `TMM_DOCK_DEBUG=1`.
Writes timestamped events, a 500ms GUI event-loop heartbeat, and a background
watchdog thread (which dumps Python stack traces via faulthandler if the GUI
thread stalls > 2s) to `~/.tileset_map_maker_dock_diag.log`.
"""
import faulthandler
import os
import sys
import threading
import time
from typing import Any, Optional

from PyQt6.QtCore import QEvent, QObject, QT_VERSION_STR, PYQT_VERSION_STR, Qt, QTimer
from PyQt6.QtWidgets import QApplication, QDockWidget, QMainWindow, QWidget


DEFAULT_DIAG_LOG_PATH = os.path.expanduser("~/.tileset_map_maker_dock_diag.log")


class DockDiagnosticsRecorder(QObject):
    """Records GUI heartbeat, input events, grabs, modality, and window states to a file."""

    def __init__(
        self,
        app: QApplication,
        main_window: QMainWindow,
        log_path: str = DEFAULT_DIAG_LOG_PATH,
    ):
        super().__init__(app)
        self.app = app
        self.main_window = main_window
        self.log_path = log_path
        self._lock = threading.Lock()
        self._file = open(self.log_path, "w", encoding="utf-8", buffering=1)
        self._hb_count = 0
        self._last_hb_monotonic = time.monotonic()
        self._stop_watchdog = threading.Event()
        self._stalled_reported = False

        self._log("=" * 72)
        self._log(
            f"START platform={app.platformName()} Qt={QT_VERSION_STR} PyQt={PYQT_VERSION_STR} "
            f"XDG_SESSION_TYPE={os.environ.get('XDG_SESSION_TYPE', '')} "
            f"WAYLAND_DISPLAY={os.environ.get('WAYLAND_DISPLAY', '')} "
            f"DISPLAY={os.environ.get('DISPLAY', '')}"
        )
        self._log_screens()

        # Install global event filter (strictly passive: ALWAYS returns False)
        app.installEventFilter(self)

        # Hook topLevelChanged on all QDockWidgets
        for dock in main_window.findChildren(QDockWidget):
            dock.topLevelChanged.connect(
                lambda floating, d=dock: self._on_dock_top_level(d, floating)
            )

        # 500ms GUI event-loop heartbeat
        self._hb_timer = QTimer(self)
        self._hb_timer.setInterval(500)
        self._hb_timer.timeout.connect(self._on_heartbeat)
        self._hb_timer.start()

        # Background watchdog thread to detect true GUI thread stalls (> 2s)
        self._watchdog = threading.Thread(
            target=self._watchdog_loop, name="DockDiagWatchdog", daemon=True
        )
        self._watchdog.start()

        app.aboutToQuit.connect(self.shutdown)

    def _log(self, msg: str) -> None:
        ts = time.strftime("%H:%M:%S")
        ms = int((time.time() % 1.0) * 1000)
        line = f"[{ts}.{ms:03d}] {msg}\n"
        with self._lock:
            if not self._file.closed:
                self._file.write(line)
                self._file.flush()

    def _log_screens(self) -> None:
        screens = [
            f"{s.name()}(geom={s.geometry().x()},{s.geometry().y()},{s.geometry().width()}x{s.geometry().height()} "
            f"avail={s.availableGeometry().x()},{s.availableGeometry().y()},{s.availableGeometry().width()}x{s.availableGeometry().height()} "
            f"dpr={s.devicePixelRatio()})"
            for s in self.app.screens()
        ]
        self._log("SCREENS: " + " | ".join(screens))

    def _on_dock_top_level(self, dock: QDockWidget, floating: bool) -> None:
        self._log(
            f"SIGNAL topLevelChanged dock={dock.objectName() or dock.windowTitle()} "
            f"floating={floating} flags={int(dock.windowFlags())} "
            f"modality={dock.windowModality()} geom={dock.geometry()} "
            f"screen={dock.screen().name() if dock.screen() else None}"
        )
        self.dump_snapshot(f"after topLevelChanged({dock.objectName()}, {floating})")

    def _on_heartbeat(self) -> None:
        self._hb_count += 1
        self._last_hb_monotonic = time.monotonic()
        self._stalled_reported = False
        # Every 2 seconds (every 4th tick), log heartbeat + floating state summary
        if self._hb_count % 4 == 0:
            floating_docks = [
                f"{d.objectName()}@{d.screen().name() if d.screen() else '?'}({d.geometry().x()},{d.geometry().y()})"
                for d in self.main_window.findChildren(QDockWidget)
                if d.isFloating()
            ]
            self._log(
                f"HEARTBEAT #{self._hb_count} win_en={self.main_window.isEnabled()} "
                f"activeWin={self._wname(self.app.activeWindow())} "
                f"focus={self._wname(self.app.focusWidget())} "
                f"modal={self._wname(self.app.activeModalWidget())} "
                f"popup={self._wname(self.app.activePopupWidget())} "
                f"mouseGrab={self._wname(QWidget.mouseGrabber())} "
                f"kbGrab={self._wname(QWidget.keyboardGrabber())} "
                f"btns={int(QApplication.mouseButtons().value)} "
                f"floating={floating_docks}"
            )

    def _watchdog_loop(self) -> None:
        while not self._stop_watchdog.wait(0.5):
            gap = time.monotonic() - self._last_hb_monotonic
            if gap >= 2.0 and not self._stalled_reported:
                self._stalled_reported = True
                self._log(f"!!! GUI THREAD STALLED FOR {gap:.2f}s — DUMPING TRACEBACKS !!!")
                with self._lock:
                    if not self._file.closed:
                        faulthandler.dump_traceback(file=self._file, all_threads=True)
                        self._file.flush()

    @staticmethod
    def _wname(w: Optional[Any]) -> str:
        if w is None:
            return "None"
        oname = getattr(w, "objectName", lambda: "")()
        return f"{type(w).__name__}({oname})" if oname else type(w).__name__

    def dump_snapshot(self, reason: str) -> None:
        self._log(f"--- SNAPSHOT ({reason}) ---")
        for w in self.app.topLevelWidgets():
            if w.isVisible():
                scr = w.screen().name() if w.screen() else "None"
                wh = w.windowHandle()
                tp = wh.transientParent().objectName() if (wh and wh.transientParent()) else "None"
                self._log(
                    f"  TOP {self._wname(w)} title={w.windowTitle()!r} "
                    f"en={w.isEnabled()} modal={w.isModal()} modality={w.windowModality()} "
                    f"flags={int(w.windowFlags())} geom={w.geometry()} scr={scr} tp={tp}"
                )

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        et = event.type()
        if et in (
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseButtonRelease,
            QEvent.Type.NonClientAreaMouseButtonPress,
            QEvent.Type.NonClientAreaMouseButtonRelease,
        ):
            win = watched.window() if isinstance(watched, QWidget) else None
            gpos = ""
            if hasattr(event, "globalPosition"):
                gp = event.globalPosition()
                gpos = f"gpos=({int(gp.x())},{int(gp.y())})"
            self._log(
                f"EV {et.name} target={self._wname(watched)} win={self._wname(win)} {gpos} "
                f"activeWin={self._wname(self.app.activeWindow())} "
                f"modal={self._wname(self.app.activeModalWidget())} "
                f"popup={self._wname(self.app.activePopupWidget())} "
                f"grab={self._wname(QWidget.mouseGrabber())}"
            )
        elif et == QEvent.Type.KeyPress:
            key = getattr(event, "key", lambda: 0)()
            self._log(
                f"EV KeyPress key={key} target={self._wname(watched)} "
                f"activeWin={self._wname(self.app.activeWindow())}"
            )
        elif et in (
            QEvent.Type.WindowBlocked,
            QEvent.Type.WindowUnblocked,
            QEvent.Type.GrabMouse,
            QEvent.Type.UngrabMouse,
            QEvent.Type.GrabKeyboard,
            QEvent.Type.UngrabKeyboard,
            QEvent.Type.ApplicationActivate,
            QEvent.Type.ApplicationDeactivate,
            QEvent.Type.WindowActivate,
            QEvent.Type.WindowDeactivate,
        ):
            if isinstance(watched, (QMainWindow, QDockWidget)) or et in (
                QEvent.Type.WindowBlocked,
                QEvent.Type.WindowUnblocked,
                QEvent.Type.GrabMouse,
                QEvent.Type.UngrabMouse,
                QEvent.Type.ApplicationActivate,
                QEvent.Type.ApplicationDeactivate,
            ):
                self._log(f"EV {et.name} target={self._wname(watched)}")
        return False

    def shutdown(self) -> None:
        self._stop_watchdog.set()
        self._hb_timer.stop()
        self._log("SHUTDOWN")
        with self._lock:
            if not self._file.closed:
                self._file.close()
