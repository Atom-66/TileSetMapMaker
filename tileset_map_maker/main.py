# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import sys
import os
from typing import Sequence, Optional
from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QIcon
from PyQt6.QtCore import QSettings

from .ui.main_window import MainWindow
from .ui.styles import apply_theme_definition
from .ui.theme_manager import get_theme_manager


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    if "--version-file" in args:
        from .version import APP_VERSION
        idx = args.index("--version-file")
        if idx + 1 < len(args):
            with open(args[idx + 1], "w", encoding="utf-8") as f:
                f.write(APP_VERSION + "\n")
        return 0
    if "--version" in args:
        from .version import APP_VERSION
        if sys.stdout is not None:
            try:
                print(APP_VERSION, flush=True)
            except OSError:
                pass
        return 0

    # Enable High DPI scaling
    os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"

    smoke_test = "--smoke-test" in args
    diag_backend = "--diag-backend" in args
    dock_debug = ("--dock-debug" in args) or (os.environ.get("TMM_DOCK_DEBUG", "") == "1")
    # Optional, user-controlled Linux XWayland compatibility mode:
    # Only activated when the user explicitly opts in via Preferences -> Appearance
    # and no explicit QT_QPA_PLATFORM override is set in the environment.
    if (
        sys.platform.startswith("linux")
        and not os.environ.get("QT_QPA_PLATFORM")
        and os.environ.get("DISPLAY")
    ):
        try:
            pre_settings = QSettings("TileSetMapMaker", "TileSetMapMaker")
            if pre_settings.value("workspace/linux_prefer_xwayland", False, type=bool):
                os.environ["QT_QPA_PLATFORM"] = "xcb"
        except Exception:
            pass

    qt_args = [sys.argv[0]] + [arg for arg in args if arg not in ("--smoke-test", "--dock-debug", "--diag-backend")]
    app = QApplication(qt_args)
    app.setApplicationName("TileSet Map Maker")
    app.setOrganizationName("TileSetMapMaker")
    app_icon_paths = [
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "icons", "app_icon.png"),
        os.path.join(getattr(sys, "_MEIPASS", ""), "icons", "app_icon.png"),
    ]
    for icon_path in app_icon_paths:
        if os.path.isfile(icon_path):
            app.setWindowIcon(QIcon(icon_path))
            break

    if diag_backend:
        import json
        from .core.app_services import DiagnosticService
        print(json.dumps(DiagnosticService().build_report(), indent=2, ensure_ascii=False), flush=True)
        return 0

    theme_mgr = get_theme_manager()
    settings = QSettings("TileSetMapMaker", "TileSetMapMaker")
    if not settings.value("appearance/theme_id", ""):
        legacy_idx = settings.value("theme_idx", 0, type=int)
        theme_mgr.set_active_by_index(legacy_idx, persist=False)
    apply_theme_definition(app, theme_mgr.get_active_theme())

    window = MainWindow()
    _diag_recorder = None
    if dock_debug:
        from .ui.dock_diagnostics import DockDiagnosticsRecorder
        _diag_recorder = DockDiagnosticsRecorder(app, window)
        print(f"[DockDiag] Logging to {_diag_recorder.log_path}", flush=True)
    window.show()
    if smoke_test:
        app.processEvents()
        if window.width() <= 0 or window.height() <= 0:
            window.close()
            return 1
        window.close()
        app.processEvents()
        return 0
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
