# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
import os
import time
from typing import Optional
from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from ..models.project import Project
from .asset_manager import AssetManager
from .config_manager import get_config_dir
from .project_io import ProjectIO


class AutosaveManager(QObject):
    """
    Background timer-based autosave system (TASK-1204).
    Automatically saves .tmmap.autosave copies when changes are detected,
    and provides crash recovery detection.
    """
    autosaved = pyqtSignal(str)

    def __init__(
        self,
        project: Project,
        asset_manager: AssetManager,
        interval_ms: int = 180000,
        parent: Optional[QObject] = None,
    ):
        super().__init__(parent)
        self.project = project
        self.asset_manager = asset_manager
        self.interval_ms = interval_ms
        self.enabled = True
        self._last_autosave_at = 0.0

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.perform_autosave)
        if self.interval_ms > 0:
            self.timer.start(self.interval_ms)

    def set_project(self, project: Project) -> None:
        self.project = project
        self._last_autosave_at = 0.0

    def set_interval(self, minutes: int) -> None:
        if minutes <= 0:
            self.enabled = False
            self.timer.stop()
        else:
            self.enabled = True
            self.interval_ms = minutes * 60 * 1000
            self.timer.start(self.interval_ms)

    def get_autosaves_dir(self) -> str:
        """Directory holding autosave snapshots for projects without a file on disk."""
        return os.path.join(get_config_dir(), "autosaves")

    def _unsaved_autosave_path(self) -> str:
        return os.path.join(
            self.get_autosaves_dir(), f"{self.project.id}.tmmap.autosave"
        )

    def get_autosave_path(self, target_path: Optional[str] = None) -> str:
        path = target_path or self.project.file_path
        if path:
            return f"{path}.autosave"
        # Unsaved projects get a unique per-project snapshot path (project.id),
        # never a shared file in the system temp directory.
        return self._unsaved_autosave_path()

    def perform_autosave(self) -> Optional[str]:
        if not self.enabled or not self.project.is_modified:
            return None
        now = time.monotonic()
        if self.interval_ms > 0 and (
            now - self._last_autosave_at < self.interval_ms / 1000
        ):
            return None

        save_path = self.get_autosave_path()
        # Detached snapshot: autosave must not rebind the live AssetManager embedded
        # provider, project.file_path or is_modified.
        success = ProjectIO.save_project(
            self.project,
            self.asset_manager,
            save_path,
            bind_live_state=False,
        )

        if success:
            self._last_autosave_at = now
            self.autosaved.emit(save_path)
            return save_path
        return None

    def check_recovery_available(self, target_path: Optional[str] = None) -> Optional[str]:
        """Returns autosave file path if an autosave newer than original exists."""
        auto_path = self.get_autosave_path(target_path)
        if not os.path.exists(auto_path):
            return None

        orig_path = target_path or self.project.file_path
        if orig_path and os.path.exists(orig_path):
            if os.path.getmtime(auto_path) > os.path.getmtime(orig_path):
                return auto_path
            return None
        return auto_path

    def cleanup_autosave(self, target_path: Optional[str] = None) -> None:
        """Removes the autosave file upon normal save or discard."""
        candidates = [self.get_autosave_path(target_path)]
        # Also drop a leftover snapshot from before an unsaved project was first saved.
        unsaved_path = self._unsaved_autosave_path()
        if unsaved_path not in candidates:
            candidates.append(unsaved_path)
        for auto_path in candidates:
            if os.path.exists(auto_path):
                try:
                    os.remove(auto_path)
                except OSError:
                    pass
