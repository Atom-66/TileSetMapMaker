# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import json
import logging
import os
import platform
import sys
import traceback
from logging.handlers import RotatingFileHandler
from typing import Any, Dict, List, Optional

from PyQt6.QtCore import QStandardPaths


class DiagnosticService:
    """Rotating local diagnostics and an exportable environment report."""

    def __init__(self):
        self.log_dir = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.AppLocalDataLocation
        )
        os.makedirs(self.log_dir, exist_ok=True)
        self.log_path = os.path.join(self.log_dir, "tileset-map-maker.log")
        self.logger = logging.getLogger("TileSetMapMaker")
        self.logger.setLevel(logging.INFO)
        self.logger.propagate = False
        if not self.logger.handlers:
            handler = RotatingFileHandler(
                self.log_path,
                maxBytes=2 * 1024 * 1024,
                backupCount=3,
                encoding="utf-8",
            )
            handler.setFormatter(
                logging.Formatter(
                    "%(asctime)s %(levelname)s %(name)s: %(message)s"
                )
            )
            self.logger.addHandler(handler)

    def exception(self, context: str, exc: BaseException) -> None:
        self.logger.error(
            "%s: %s\n%s",
            context,
            exc,
            "".join(traceback.format_exception(exc)),
        )

    def build_report(self, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        from PyQt6.QtCore import PYQT_VERSION_STR, QT_VERSION_STR
        from PyQt6.QtGui import QGuiApplication
        from .native_bridge import get_native_status

        screens_info: List[Dict[str, Any]] = []
        app = QGuiApplication.instance()
        if app is not None:
            for scr in QGuiApplication.screens():
                g = scr.geometry()
                screens_info.append({
                    "name": scr.name(),
                    "geometry": [g.x(), g.y(), g.width(), g.height()],
                    "device_pixel_ratio": round(scr.devicePixelRatio(), 3),
                    "logical_dpi": round(scr.logicalDotsPerInch(), 1),
                })

        report: Dict[str, Any] = {
            "application": "TileSet Map Maker",
            "python": sys.version,
            "platform": platform.platform(),
            "machine": platform.machine(),
            "executable": sys.executable,
            "frozen": bool(getattr(sys, "frozen", False)),
            "qt_version": QT_VERSION_STR,
            "pyqt_version": PYQT_VERSION_STR,
            "qt_platform": QGuiApplication.platformName() if app is not None else "",
            "native_backend": get_native_status(),
            "screens": screens_info,
            "log_path": self.log_path,
        }
        if isinstance(extra, dict):
            report.update(extra)
        return report

    def export_report(self, file_path: str, extra: Optional[Dict[str, Any]] = None) -> None:
        with open(file_path, "w", encoding="utf-8") as handle:
            json.dump(
                self.build_report(extra=extra),
                handle,
                indent=2,
                ensure_ascii=False,
            )


class InterfaceProfileService:
    def __init__(self, settings):
        self.settings = settings

    def names(self) -> List[str]:
        profiles = self.settings.value("interface_profiles", {}, type=dict)
        return sorted(profiles) if isinstance(profiles, dict) else []

    def save(
        self,
        name: str,
        geometry,
        state,
        toolbar_layout: Optional[dict],
        dock_metadata: Optional[dict] = None,
        main_window_metadata: Optional[dict] = None,
    ) -> bool:
        name = name.strip()
        if not name:
            return False
        profiles = self.settings.value("interface_profiles", {}, type=dict)
        if not isinstance(profiles, dict):
            profiles = {}
        entry: Dict[str, Any] = {
            "geometry": geometry.toBase64().data().decode("ascii"),
            "state": state.toBase64().data().decode("ascii"),
            "toolbar_layout": toolbar_layout,
        }
        if isinstance(dock_metadata, dict):
            entry["dock_metadata"] = dock_metadata
        if isinstance(main_window_metadata, dict):
            entry["main_window_metadata"] = main_window_metadata
        profiles[name] = entry
        self.settings.setValue("interface_profiles", profiles)
        self.settings.setValue("active_interface_profile", name)
        return True

    def get(self, name: str) -> Optional[Dict[str, Any]]:
        profiles = self.settings.value("interface_profiles", {}, type=dict)
        return profiles.get(name) if isinstance(profiles, dict) else None

    def active(self) -> str:
        return self.settings.value("active_interface_profile", "", type=str)
