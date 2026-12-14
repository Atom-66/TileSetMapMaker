# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Platform-aware update staging, atomic installation, locking, and rollback."""

from __future__ import annotations

import json
import logging
import os
import shutil
import stat
import subprocess
import sys
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

from tileset_map_maker.core.config_manager import get_config_dir

logger = logging.getLogger("tileset_map_maker.updater.installer")


@dataclass(frozen=True)
class DistributionInfo:
    kind: str  # "appimage" | "windows_exe" | "source"
    executable_path: str
    writable: bool


def get_updates_dir() -> str:
    path = os.path.join(get_config_dir(), "updates")
    os.makedirs(path, exist_ok=True)
    return path


def detect_distribution(
    *,
    env: Optional[Dict[str, str]] = None,
    platform_name: Optional[str] = None,
    frozen: Optional[bool] = None,
    executable: Optional[str] = None,
) -> DistributionInfo:
    """Detect whether the app runs as a Linux AppImage, Windows EXE, or from source."""
    env_map = env if env is not None else os.environ
    plat = (platform_name or sys.platform).lower()
    is_frozen = bool(getattr(sys, "frozen", False)) if frozen is None else bool(frozen)
    exe = executable or sys.executable

    appimage_path = env_map.get("APPIMAGE", "").strip()
    if appimage_path and plat.startswith("linux"):
        parent = os.path.dirname(os.path.abspath(appimage_path))
        writable = os.access(parent, os.W_OK) and (
            not os.path.exists(appimage_path) or os.access(appimage_path, os.W_OK)
        )
        return DistributionInfo("appimage", os.path.abspath(appimage_path), writable)

    if plat.startswith("win") and is_frozen and exe.lower().endswith(".exe"):
        abs_exe = os.path.abspath(exe)
        parent = os.path.dirname(abs_exe)
        writable = os.access(parent, os.W_OK)
        return DistributionInfo("windows_exe", abs_exe, writable)

    return DistributionInfo("source", os.path.abspath(exe), False)


def check_disk_space(target_dir: str, required_bytes: int) -> Tuple[bool, int]:
    """Return (has_enough_space, free_bytes) requiring at least 2.5x package size + 20 MiB."""
    try:
        os.makedirs(target_dir, exist_ok=True)
        usage = shutil.disk_usage(target_dir)
        needed = int(required_bytes * 2.5) + 20 * 1024 * 1024
        return usage.free >= needed, usage.free
    except OSError:
        return True, 0


class UpdateLock:
    """PID lockfile preventing concurrent update downloads or installations."""

    def __init__(self, lock_dir: Optional[str] = None):
        self.lock_path = os.path.join(lock_dir or get_updates_dir(), "update.lock")
        self._acquired = False

    @staticmethod
    def _pid_alive(pid: int) -> bool:
        if pid <= 0:
            return False
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return False

    def acquire(self) -> bool:
        if self._acquired:
            return True
        os.makedirs(os.path.dirname(self.lock_path), exist_ok=True)
        if os.path.exists(self.lock_path):
            try:
                with open(self.lock_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                old_pid = int(data.get("pid", -1))
                if self._pid_alive(old_pid):
                    return False
            except Exception:
                pass
        try:
            with open(self.lock_path, "w", encoding="utf-8") as f:
                json.dump({"pid": os.getpid(), "ts": time.time()}, f)
            self._acquired = True
            return True
        except OSError:
            return False

    def release(self) -> None:
        if not self._acquired:
            return
        self._acquired = False
        try:
            if os.path.exists(self.lock_path):
                os.remove(self.lock_path)
        except OSError:
            pass


def _pending_state_path(updates_dir: Optional[str] = None) -> str:
    return os.path.join(updates_dir or get_updates_dir(), "pending_update.json")


def save_pending_update(state: Dict[str, Any], updates_dir: Optional[str] = None) -> None:
    path = _pending_state_path(updates_dir)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp, path)


def load_pending_update(updates_dir: Optional[str] = None) -> Optional[Dict[str, Any]]:
    path = _pending_state_path(updates_dir)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def clear_pending_update(updates_dir: Optional[str] = None) -> None:
    path = _pending_state_path(updates_dir)
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def apply_appimage_update(
    staged_file: str,
    target_appimage: str,
    *,
    backup_path: Optional[str] = None,
) -> Tuple[bool, str, str]:
    """Atomically replace a Linux AppImage while keeping a single rolling backup.

    Never invokes sudo. Handles paths with spaces/special characters.
    Returns (ok, backup_path_used, error_message).
    """
    if not os.path.isfile(staged_file):
        return False, "", "Staged AppImage file is missing."
    target = os.path.abspath(target_appimage)
    parent = os.path.dirname(target)
    if not os.access(parent, os.W_OK):
        return False, "", "permission_denied"
    if os.path.exists(target) and not os.access(target, os.W_OK):
        return False, "", "permission_denied"

    bak = backup_path or (target + ".bak")
    tmp_new = target + ".new.tmp"
    try:
        # Copy staged package into target directory so os.replace() is atomic on the same filesystem
        shutil.copy2(staged_file, tmp_new)
        os.chmod(
            tmp_new,
            stat.S_IRWXU | stat.S_IRGRP | stat.S_IXGRP | stat.S_IROTH | stat.S_IXOTH,
        )
        # Keep only ONE rolling backup (overwrite any older .bak)
        if os.path.exists(target):
            shutil.copy2(target, bak)
        os.replace(tmp_new, target)
        return True, bak, ""
    except Exception as exc:
        logger.exception("AppImage replacement failed; attempting rollback")
        try:
            if os.path.exists(tmp_new):
                os.remove(tmp_new)
        except OSError:
            pass
        if os.path.exists(bak):
            rollback_update(target, bak)
        return False, bak, str(exc)


def rollback_update(target_path: str, backup_path: str) -> Tuple[bool, str]:
    """Restore previous executable version from its rolling .bak backup."""
    if not backup_path or not os.path.isfile(backup_path):
        return False, "Backup file not found."
    try:
        tmp_restore = target_path + ".rollback.tmp"
        shutil.copy2(backup_path, tmp_restore)
        if not sys.platform.startswith("win"):
            os.chmod(
                tmp_restore,
                stat.S_IRWXU | stat.S_IRGRP | stat.S_IXGRP | stat.S_IROTH | stat.S_IXOTH,
            )
        os.replace(tmp_restore, target_path)
        return True, ""
    except Exception as exc:
        return False, str(exc)


def create_windows_update_script(
    staged_exe: str,
    target_exe: str,
    pid: int,
    *,
    relaunch: bool = True,
    script_dir: Optional[str] = None,
) -> str:
    """Create a safe Windows .cmd helper script that waits for PID exit, backs up the
    running EXE, replaces it, rolls back on failure, and optionally relaunches."""
    out_dir = script_dir or get_updates_dir()
    os.makedirs(out_dir, exist_ok=True)
    script_path = os.path.join(out_dir, "apply_update.cmd")
    bak_exe = target_exe + ".bak"
    relaunch_line = f'start "" "{target_exe}"\r\n' if relaunch else ""
    content = (
        "@echo off\r\n"
        "setlocal enabledelayedexpansion\r\n"
        f'set "TARGET={target_exe}"\r\n'
        f'set "STAGED={staged_exe}"\r\n'
        f'set "BACKUP={bak_exe}"\r\n'
        f"set PID={int(pid)}\r\n"
        ":wait_loop\r\n"
        'tasklist /FI "PID eq %PID%" 2>NUL | find /I "%PID%" >NUL\r\n'
        "if not errorlevel 1 (\r\n"
        "    timeout /t 1 /nobreak >NUL\r\n"
        "    goto wait_loop\r\n"
        ")\r\n"
        'if exist "%TARGET%" (\r\n'
        '    copy /Y "%TARGET%" "%BACKUP%" >NUL\r\n'
        "    if errorlevel 1 exit /b 1\r\n"
        ")\r\n"
        'copy /Y "%STAGED%" "%TARGET%" >NUL\r\n'
        "if errorlevel 1 (\r\n"
        '    if exist "%BACKUP%" copy /Y "%BACKUP%" "%TARGET%" >NUL\r\n'
        "    exit /b 1\r\n"
        ")\r\n"
        'del /F /Q "%STAGED%" >NUL 2>&1\r\n'
        f"{relaunch_line}"
        'del /F /Q "%~f0" >NUL 2>&1\r\n'
    )
    with open(script_path, "w", encoding="utf-8", newline="") as f:
        f.write(content)
    return script_path


def launch_detached_executable(exe_path: str, extra_args: Optional[list[str]] = None) -> bool:
    """Launch the updated executable as a detached process."""
    cmd = [exe_path] + list(extra_args or [])
    try:
        if sys.platform.startswith("win"):
            creationflags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
                subprocess, "CREATE_NEW_PROCESS_GROUP", 0
            )
            subprocess.Popen(cmd, creationflags=creationflags, close_fds=True)
        else:
            subprocess.Popen(cmd, start_new_session=True, close_fds=True)
        return True
    except Exception as exc:
        logger.error("Failed to launch updated executable %s: %s", exe_path, exc)
        return False


def confirm_healthy_startup(current_version: str, updates_dir: Optional[str] = None) -> Optional[str]:
    """Mark a freshly installed update as healthy and prune old rolling backup."""
    state = load_pending_update(updates_dir)
    if not state:
        return None
    if state.get("status") == "applied" and state.get("target_version") == current_version:
        bak = state.get("backup_path", "")
        if bak and os.path.isfile(bak):
            try:
                os.remove(bak)
            except OSError:
                pass
        clear_pending_update(updates_dir)
        return current_version
    return None
