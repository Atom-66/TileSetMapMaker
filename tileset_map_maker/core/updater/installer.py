# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Platform-aware update staging, atomic installation, locking, and rollback."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import stat
import subprocess
import sys
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from tileset_map_maker.core.config_manager import get_config_dir

logger = logging.getLogger("tileset_map_maker.updater.installer")


DISTRIBUTION_MARKER_FILENAMES = ("distribution.json", ".tmm_distribution.json")


@dataclass(frozen=True)
class DistributionInfo:
    kind: str  # "appimage" | "windows_portable" | "windows_installed" | "source"
    executable_path: str
    writable: bool

    @property
    def variant(self) -> str:
        """Return canonical update-manifest variant string."""
        if self.kind == "appimage":
            return "linux_appimage"
        if self.kind == "windows_installed":
            return "windows_installed"
        if self.kind in ("windows_portable", "windows_exe"):
            return "windows_portable"
        return "source"

    @property
    def display_label_key(self) -> str:
        """Return localization key describing this distribution variant."""
        if self.kind == "appimage":
            return "updater.dist.linux_appimage"
        if self.kind == "windows_installed":
            return "updater.dist.windows_installed"
        if self.kind in ("windows_portable", "windows_exe"):
            return "updater.dist.windows_portable"
        return "updater.dist.source"


def _read_distribution_marker(directory: str) -> Optional[Dict[str, Any]]:
    """Read optional distribution.json marker next to an installed executable."""
    for name in DISTRIBUTION_MARKER_FILENAMES:
        marker_path = os.path.join(directory, name)
        if not os.path.isfile(marker_path):
            continue
        try:
            with open(marker_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception:
            continue
    return None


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
    """Detect whether the app runs as Linux AppImage, Windows Installed, Windows Portable, or Source."""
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

        marker = _read_distribution_marker(parent)
        marker_variant = str((marker or {}).get("variant") or "").strip().lower()
        exe_name = os.path.basename(abs_exe)
        exe_name_lower = exe_name.lower()
        if marker_variant in ("windows_installed", "windows_installer", "installed"):
            marker_exe = str((marker or {}).get("executable") or "").strip().lower()
            if marker_exe:
                if exe_name_lower == marker_exe:
                    return DistributionInfo("windows_installed", abs_exe, writable)
            elif "portable" not in exe_name_lower and not _VERSIONED_NAME_RE.search(exe_name):
                return DistributionInfo("windows_installed", abs_exe, writable)

        # Fallback heuristic for Inno Setup installations if marker file was removed
        if (
            exe_name_lower == "tilesetmapmaker.exe"
            and os.path.isfile(os.path.join(parent, "unins000.exe"))
        ):
            return DistributionInfo("windows_installed", abs_exe, writable)

        return DistributionInfo("windows_portable", abs_exe, writable)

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


_VERSIONED_NAME_RE = re.compile(r"-\d+\.\d+\.\d+")


def resolve_update_target_path(
    current_executable: str,
    staged_file: str,
    kind: str,
) -> str:
    """Resolve the destination executable path for an update.

    - Linux AppImage: always synchronizes the filename to the official versioned
      release filename in the same directory (e.g. TileSetMapMaker-9.10.4-Linux-x86_64.AppImage).
    - Windows EXE:
        * Versioned portable EXE (e.g. TileSetMapMaker-9.10.1-Windows-x86_64.exe)
          updates its filename to match the new release.
        * Fixed-name installed EXE (e.g. TileSetMapMaker.exe) preserves its
          stable filename so Start Menu / taskbar shortcuts remain valid.
    """
    current_abs = os.path.abspath(current_executable)
    real_current = os.path.realpath(current_abs) if os.path.islink(current_abs) else current_abs
    parent_dir = os.path.dirname(real_current)
    staged_name = os.path.basename(staged_file)

    if kind == "appimage":
        if staged_name and staged_name.lower().endswith(".appimage"):
            return os.path.join(parent_dir, staged_name)
        return real_current

    if kind == "windows_installed":
        return real_current

    if kind == "windows_portable":
        if staged_name and staged_name.lower().endswith(".exe"):
            return os.path.join(parent_dir, staged_name)
        return real_current

    if kind == "windows_exe":
        curr_name = os.path.basename(real_current)
        if _VERSIONED_NAME_RE.search(curr_name) and staged_name.lower().endswith(".exe"):
            return os.path.join(parent_dir, staged_name)
        return real_current

    return real_current


def update_linux_desktop_entries(
    old_path: str,
    new_path: str,
    *,
    search_dirs: Optional[List[str]] = None,
) -> List[str]:
    """Update user .desktop files that explicitly reference old_path to point to new_path.

    Only modifies files whose Exec= line matches old_path. Never touches other applications.
    Returns list of updated .desktop file paths.
    """
    if not old_path or not new_path or old_path == new_path:
        return []
    if search_dirs is None:
        home = os.path.expanduser("~")
        search_dirs = [
            os.path.join(home, ".local", "share", "applications"),
            os.path.join(home, "Desktop"),
            os.path.join(home, "Pulpit"),
        ]
    updated: List[str] = []
    for d in search_dirs:
        if not d or not os.path.isdir(d):
            continue
        try:
            entries = os.listdir(d)
        except OSError:
            continue
        for name in entries:
            if not name.endswith(".desktop"):
                continue
            fpath = os.path.join(d, name)
            if not os.path.isfile(fpath) or not os.access(fpath, os.W_OK):
                continue
            try:
                with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                    text = f.read()
            except OSError:
                continue
            if old_path not in text:
                continue
            new_lines = []
            changed = False
            for line in text.splitlines(keepends=True):
                if line.startswith(("Exec=", "TryExec=")) and old_path in line:
                    new_lines.append(line.replace(old_path, new_path))
                    changed = True
                else:
                    new_lines.append(line)
            if changed:
                try:
                    tmp = fpath + ".tmp"
                    with open(tmp, "w", encoding="utf-8") as f:
                        f.writelines(new_lines)
                    os.replace(tmp, fpath)
                    updated.append(fpath)
                except OSError as exc:
                    logger.warning("Could not update desktop entry %s: %s", fpath, exc)
    return updated


def apply_appimage_update(
    staged_file: str,
    target_appimage: str,
    *,
    backup_path: Optional[str] = None,
    new_target_path: Optional[str] = None,
    desktop_search_dirs: Optional[List[str]] = None,
) -> Tuple[bool, str, str]:
    """Atomically install a verified Linux AppImage.

    When new_target_path differs from target_appimage (versioned filename update):
    - Installs the new versioned AppImage atomically in the same directory with 0755 permissions.
    - Leaves the previous AppImage untouched on disk until confirm_healthy_startup() verifies
      the new version launched cleanly.
    - Updates any symlink used to launch the AppImage and any user .desktop entry pointing to
      the previous AppImage path.
    - Returns (True, previous_appimage_path, "").

    When new_target_path is omitted or equals target_appimage:
    - Performs an in-place atomic replacement with a single rolling .bak backup.
    """
    if not os.path.isfile(staged_file):
        return False, "", "Staged AppImage file is missing."

    orig_abs = os.path.abspath(target_appimage)
    is_symlink = os.path.islink(orig_abs)
    real_old = os.path.realpath(orig_abs) if is_symlink else orig_abs
    dest = os.path.abspath(new_target_path) if new_target_path else real_old

    parent = os.path.dirname(dest)
    if not os.access(parent, os.W_OK):
        return False, "", "permission_denied"
    if os.path.exists(dest) and not os.access(dest, os.W_OK):
        return False, "", "permission_denied"
    if dest == real_old and os.path.exists(real_old) and not os.access(real_old, os.W_OK):
        return False, "", "permission_denied"

    ok_space, _ = check_disk_space(parent, os.path.getsize(staged_file))
    if not ok_space:
        return False, "", "disk_space"

    # Versioned install (different filename): keep old AppImage intact as rollback fallback!
    if dest != real_old:
        tmp_new = dest + ".new.tmp"
        try:
            shutil.copy2(staged_file, tmp_new)
            os.chmod(
                tmp_new,
                stat.S_IRWXU | stat.S_IRGRP | stat.S_IXGRP | stat.S_IROTH | stat.S_IXOTH,
            )
            os.replace(tmp_new, dest)
            if is_symlink:
                tmp_link = orig_abs + ".link.tmp"
                if os.path.lexists(tmp_link):
                    os.remove(tmp_link)
                os.symlink(dest, tmp_link)
                os.replace(tmp_link, orig_abs)
            if not sys.platform.startswith("win"):
                update_linux_desktop_entries(real_old, dest, search_dirs=desktop_search_dirs)
            return True, real_old, ""
        except Exception as exc:
            logger.exception("Versioned AppImage install failed; cleaning temporary file")
            try:
                if os.path.exists(tmp_new):
                    os.remove(tmp_new)
            except OSError:
                pass
            return False, real_old, str(exc)

    # In-place replacement (same filename): single rolling .bak
    bak = backup_path or (real_old + ".bak")
    tmp_new = real_old + ".new.tmp"
    try:
        shutil.copy2(staged_file, tmp_new)
        os.chmod(
            tmp_new,
            stat.S_IRWXU | stat.S_IRGRP | stat.S_IXGRP | stat.S_IROTH | stat.S_IXOTH,
        )
        if os.path.exists(real_old):
            shutil.copy2(real_old, bak)
        os.replace(tmp_new, real_old)
        return True, bak, ""
    except Exception as exc:
        logger.exception("AppImage replacement failed; attempting rollback")
        try:
            if os.path.exists(tmp_new):
                os.remove(tmp_new)
        except OSError:
            pass
        if os.path.exists(bak):
            rollback_update(real_old, bak)
        return False, bak, str(exc)


def rollback_update(
    target_path: str,
    backup_path: str,
    *,
    desktop_search_dirs: Optional[List[str]] = None,
) -> Tuple[bool, str]:
    """Restore previous executable version from a rolling .bak or intact previous versioned file."""
    if not backup_path or not os.path.isfile(backup_path):
        return False, "Backup file not found."
    try:
        abs_target = os.path.abspath(target_path)
        abs_backup = os.path.abspath(backup_path)
        # Versioned rollback: previous executable is already intact at backup_path
        if abs_target != abs_backup and not abs_backup.endswith(".bak"):
            if os.path.isfile(abs_target):
                os.remove(abs_target)
            if not sys.platform.startswith("win"):
                update_linux_desktop_entries(abs_target, abs_backup, search_dirs=desktop_search_dirs)
            return True, ""

        tmp_restore = abs_target + ".rollback.tmp"
        shutil.copy2(abs_backup, tmp_restore)
        if not sys.platform.startswith("win"):
            os.chmod(
                tmp_restore,
                stat.S_IRWXU | stat.S_IRGRP | stat.S_IXGRP | stat.S_IROTH | stat.S_IXOTH,
            )
        os.replace(tmp_restore, abs_target)
        return True, ""
    except Exception as exc:
        return False, str(exc)


def get_update_result_path(updates_dir: Optional[str] = None) -> str:
    return os.path.join(updates_dir or get_updates_dir(), "update_result.json")


def load_update_result(updates_dir: Optional[str] = None) -> Optional[Dict[str, Any]]:
    path = get_update_result_path(updates_dir)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def clear_update_result(updates_dir: Optional[str] = None) -> None:
    path = get_update_result_path(updates_dir)
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def is_windows_system_wide_install(
    install_dir: Optional[str],
    *,
    env: Optional[Dict[str, str]] = None,
) -> bool:
    """Return True if a Windows installation directory is under a system-wide Program Files path."""
    if not install_dir:
        return False
    env_map = env if env is not None else os.environ
    norm_dir = install_dir.replace("/", "\\").rstrip("\\").lower()

    user_roots = [
        env_map.get("LOCALAPPDATA", ""),
        env_map.get("APPDATA", ""),
        env_map.get("USERPROFILE", ""),
    ]
    for root in user_roots:
        norm_root = root.replace("/", "\\").rstrip("\\").lower()
        if norm_root and (norm_dir == norm_root or norm_dir.startswith(norm_root + "\\")):
            return False

    system_roots = [
        env_map.get("ProgramFiles", ""),
        env_map.get("ProgramFiles(x86)", ""),
        env_map.get("ProgramW6432", ""),
        "C:\\Program Files",
        "C:\\Program Files (x86)",
    ]
    for root in system_roots:
        norm_root = root.replace("/", "\\").rstrip("\\").lower()
        if norm_root and (norm_dir == norm_root or norm_dir.startswith(norm_root + "\\")):
            return True

    if sys.platform.startswith("win") and os.path.isdir(install_dir):
        return not os.access(install_dir, os.W_OK)
    return False


def _ps_quote(value: str) -> str:
    """Return a PowerShell single-quoted literal safe for Unicode, spaces, and special chars."""
    return "'" + str(value).replace("'", "''") + "'"


def _win_arg_quote(arg: str) -> str:
    """Quote a single Win32 command-line argument if it contains spaces or quotes."""
    if not arg:
        return '""'
    if any(ch in arg for ch in (' ', '\t', '"')):
        return '"' + arg.replace('"', '\\"') + '"'
    return arg


def create_windows_update_script(
    staged_exe: str,
    target_exe: str,
    pid: int,
    *,
    relaunch: bool = True,
    script_dir: Optional[str] = None,
    new_target_exe: Optional[str] = None,
) -> str:
    """Create a legacy Windows .cmd helper script (retained for backward compatibility).

    New Windows Portable updates use create_windows_portable_update_script() (.ps1) for full
    Unicode/spaces safety, exact PID/bootloader waiting, retry-safe copying, and structured result
    reporting.
    """
    out_dir = script_dir or get_updates_dir()
    os.makedirs(out_dir, exist_ok=True)
    script_path = os.path.join(out_dir, "apply_update.cmd")
    dest_exe = new_target_exe or target_exe
    is_versioned_rename = os.path.normcase(dest_exe) != os.path.normcase(target_exe)
    bak_exe = target_exe if is_versioned_rename else (target_exe + ".bak")
    relaunch_line = f'start "" "{dest_exe}"\r\n' if relaunch else ""

    if is_versioned_rename:
        copy_block = (
            f'set "DEST={dest_exe}"\r\n'
            'copy /Y "%STAGED%" "%DEST%" >NUL\r\n'
            "if errorlevel 1 (\r\n"
            '    if exist "%DEST%" del /F /Q "%DEST%" >NUL 2>&1\r\n'
            "    exit /b 1\r\n"
            ")\r\n"
        )
    else:
        copy_block = (
            'if exist "%TARGET%" (\r\n'
            '    copy /Y "%TARGET%" "%BACKUP%" >NUL\r\n'
            "    if errorlevel 1 exit /b 1\r\n"
            ")\r\n"
            'copy /Y "%STAGED%" "%TARGET%" >NUL\r\n'
            "if errorlevel 1 (\r\n"
            '    if exist "%BACKUP%" copy /Y "%BACKUP%" "%TARGET%" >NUL\r\n'
            "    exit /b 1\r\n"
            ")\r\n"
        )

    content = (
        "@echo off\r\n"
        "chcp 65001 >NUL\r\n"
        "setlocal enabledelayedexpansion\r\n"
        f'set "TARGET={target_exe}"\r\n'
        f'set "STAGED={staged_exe}"\r\n'
        f'set "BACKUP={bak_exe}"\r\n'
        f"set PID={int(pid)}\r\n"
        ":wait_loop\r\n"
        'tasklist /FI "PID eq %PID%" /FO CSV /NH 2>NUL | findstr /C:",\\"%PID%\\"," >NUL\r\n'
        "if not errorlevel 1 (\r\n"
        "    timeout /t 1 /nobreak >NUL\r\n"
        "    goto wait_loop\r\n"
        ")\r\n"
        f"{copy_block}"
        'del /F /Q "%STAGED%" >NUL 2>&1\r\n'
        f"{relaunch_line}"
        'del /F /Q "%~f0" >NUL 2>&1\r\n'
    )
    with open(script_path, "w", encoding="utf-8", newline="") as f:
        f.write(content)
    return script_path


def create_windows_portable_update_script(
    staged_exe: str,
    target_exe: str,
    pid: int,
    *,
    relaunch: bool = True,
    script_dir: Optional[str] = None,
    new_target_exe: Optional[str] = None,
    target_version: str = "",
    result_path: Optional[str] = None,
    log_path: Optional[str] = None,
) -> str:
    """Create a UTF-8-BOM PowerShell helper for Windows Portable updates.

    - Safe for spaces and Unicode characters (Polish diacritics, etc.).
    - Waits for exact PID exit, PyInstaller parent bootloader exit, and EXE file-lock release.
    - Copies staged EXE to a temporary file with Defender-resilient retries and atomically moves
      it into place at the official versioned filename.
    - Preserves the previous portable EXE intact until confirm_healthy_startup() verifies the new
      version launched cleanly; rolls back automatically on failure.
    - Writes structured diagnostics to update_result.json and last_update_helper.log.
    """
    out_dir = script_dir or get_updates_dir()
    os.makedirs(out_dir, exist_ok=True)
    script_path = os.path.join(out_dir, "apply_portable_update.ps1")
    dest_exe = new_target_exe or target_exe
    res_file = result_path or get_update_result_path(out_dir)
    log_file = log_path or os.path.join(out_dir, "last_update_helper.log")

    content = f"""$ErrorActionPreference = 'Stop'
$AppPid = {int(pid)}
$TargetExe = {_ps_quote(target_exe)}
$DestExe = {_ps_quote(dest_exe)}
$StagedExe = {_ps_quote(staged_exe)}
$TargetVersion = {_ps_quote(target_version)}
$ResultPath = {_ps_quote(res_file)}
$LogPath = {_ps_quote(log_file)}
$Relaunch = {'$true' if relaunch else '$false'}
$IsVersionedRename = ($DestExe.ToLowerInvariant() -ne $TargetExe.ToLowerInvariant())
$BackupExe = if ($IsVersionedRename) {{ $TargetExe }} else {{ "$TargetExe.bak" }}
$TmpExe = "$DestExe.new.tmp"

function Write-HelperLog([string]$Message) {{
    try {{
        $ts = (Get-Date).ToString('yyyy-MM-ddTHH:mm:ss')
        Add-Content -LiteralPath $LogPath -Value "[$ts] [portable] $Message" -Encoding UTF8
    }} catch {{}}
}}

function Write-UpdateResult([string]$Status, [int]$ExitCode, [string]$Detail) {{
    try {{
        $payload = @{{
            variant = 'windows_portable'
            status = $Status
            exit_code = $ExitCode
            error_detail = $Detail
            target_version = $TargetVersion
            target_path = $DestExe
            previous_path = $TargetExe
            timestamp = (Get-Date).ToUniversalTime().ToString('o')
        }} | ConvertTo-Json -Depth 4
        Set-Content -LiteralPath $ResultPath -Value $payload -Encoding UTF8
    }} catch {{}}
}}

function Wait-PidExit([int]$ProcId, [int]$TimeoutSec) {{
    if ($ProcId -le 0) {{ return }}
    try {{
        $p = Get-Process -Id $ProcId -ErrorAction SilentlyContinue
        if ($p) {{
            Write-HelperLog "Waiting for PID $ProcId to exit..."
            Wait-Process -Id $ProcId -Timeout $TimeoutSec -ErrorAction SilentlyContinue
        }}
    }} catch {{}}
}}

function Wait-FileUnlocked([string]$Path, [int]$MaxAttempts, [int]$DelayMs) {{
    if (-not (Test-Path -LiteralPath $Path)) {{ return $true }}
    for ($i = 0; $i -lt $MaxAttempts; $i++) {{
        try {{
            $fs = [System.IO.File]::Open($Path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::ReadWrite, [System.IO.FileShare]::None)
            $fs.Close()
            return $true
        }} catch {{
            Start-Sleep -Milliseconds $DelayMs
        }}
    }}
    return $false
}}

Write-HelperLog "Starting portable update helper (PID=$AppPid, target=$TargetExe, dest=$DestExe)"

# Detect optional PyInstaller --onefile parent bootloader sharing the same executable path
$ParentPid = 0
try {{
    $procInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $AppPid" -ErrorAction SilentlyContinue
    if ($procInfo -and $procInfo.ParentProcessId) {{
        $parentInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $($procInfo.ParentProcessId)" -ErrorAction SilentlyContinue
        if ($parentInfo -and $parentInfo.ExecutablePath -and ($parentInfo.ExecutablePath.ToLowerInvariant() -eq $TargetExe.ToLowerInvariant())) {{
            $ParentPid = [int]$parentInfo.ProcessId
        }}
    }}
}} catch {{}}

Wait-PidExit $AppPid 30
if ($ParentPid -gt 0 -and $ParentPid -ne $AppPid) {{
    Wait-PidExit $ParentPid 20
}}

if (-not $IsVersionedRename) {{
    [void](Wait-FileUnlocked $TargetExe 50 300)
}} elseif (Test-Path -LiteralPath $DestExe) {{
    [void](Wait-FileUnlocked $DestExe 50 300)
}}

if (-not (Test-Path -LiteralPath $StagedExe)) {{
    $msg = "Staged portable executable is missing: $StagedExe"
    Write-HelperLog $msg
    Write-UpdateResult 'failed' 2 $msg
    exit 2
}}

try {{
    $destDir = Split-Path -Parent $DestExe
    if ($destDir -and -not (Test-Path -LiteralPath $destDir)) {{
        New-Item -ItemType Directory -Path $destDir -Force | Out-Null
    }}

    if (-not $IsVersionedRename -and (Test-Path -LiteralPath $TargetExe)) {{
        Copy-Item -LiteralPath $TargetExe -Destination $BackupExe -Force
    }}

    $copied = $false
    $lastErr = ''
    for ($attempt = 1; $attempt -le 10; $attempt++) {{
        try {{
            Copy-Item -LiteralPath $StagedExe -Destination $TmpExe -Force
            Move-Item -LiteralPath $TmpExe -Destination $DestExe -Force
            $copied = $true
            break
        }} catch {{
            $lastErr = $_.Exception.Message
            Write-HelperLog "Copy/move attempt $attempt failed: $lastErr"
            if (Test-Path -LiteralPath $TmpExe) {{
                Remove-Item -LiteralPath $TmpExe -Force -ErrorAction SilentlyContinue
            }}
            Start-Sleep -Milliseconds 500
        }}
    }}

    if (-not $copied) {{
        throw "Failed to install portable update after retries: $lastErr"
    }}

    Write-HelperLog "Installed portable binary to $DestExe"

    if ($Relaunch) {{
        try {{
            $workDir = Split-Path -Parent $DestExe
            $launched = Start-Process -FilePath $DestExe -WorkingDirectory $workDir -PassThru
            Write-HelperLog "Relaunched $DestExe (PID=$($launched.Id))"
        }} catch {{
            $launchErr = $_.Exception.Message
            Write-HelperLog "Relaunch failed; initiating rollback: $launchErr"
            if ($IsVersionedRename) {{
                if (Test-Path -LiteralPath $DestExe) {{
                    Remove-Item -LiteralPath $DestExe -Force -ErrorAction SilentlyContinue
                }}
            }} elseif (Test-Path -LiteralPath $BackupExe) {{
                Copy-Item -LiteralPath $BackupExe -Destination $TargetExe -Force -ErrorAction SilentlyContinue
            }}
            Write-UpdateResult 'failed' 3 "Relaunch failed: $launchErr"
            exit 3
        }}
    }}

    Write-UpdateResult 'succeeded' 0 ''
    exit 0
}} catch {{
    $errMsg = $_.Exception.Message
    Write-HelperLog "Portable update failed: $errMsg"
    if (Test-Path -LiteralPath $TmpExe) {{
        Remove-Item -LiteralPath $TmpExe -Force -ErrorAction SilentlyContinue
    }}
    if (-not $IsVersionedRename -and (Test-Path -LiteralPath $BackupExe)) {{
        Copy-Item -LiteralPath $BackupExe -Destination $TargetExe -Force -ErrorAction SilentlyContinue
    }}
    Write-UpdateResult 'failed' 1 $errMsg
    exit 1
}}
"""
    with open(script_path, "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write(content)
    return script_path


def build_windows_installer_command(
    installer_exe: str,
    *,
    install_dir: Optional[str] = None,
    silent: bool = True,
    relaunch: bool = True,
    all_users: Optional[bool] = None,
    log_file: Optional[str] = None,
) -> List[str]:
    """Build safe Inno Setup upgrade arguments preserving install directory, scope, and user data.

    Never bypasses UAC: per-user installations pass /CURRENTUSER and upgrade silently without
    elevation, while system-wide installations pass /ALLUSERS and trigger standard Windows UAC
    elevation if required.
    """
    is_all_users = (
        bool(all_users)
        if all_users is not None
        else is_windows_system_wide_install(install_dir)
    )
    cmd = [
        installer_exe,
        "/VERYSILENT" if silent else "/SILENT",
        "/SUPPRESSMSGBOXES",
        "/NORESTART",
        "/SP-",
        "/CLOSEAPPLICATIONS",
        "/RESTARTAPPLICATIONS" if relaunch else "/NORESTARTAPPLICATIONS",
        "/ALLUSERS" if is_all_users else "/CURRENTUSER",
    ]
    if install_dir:
        cmd.append(f"/DIR={install_dir}")
    if log_file:
        cmd.append(f"/LOG={log_file}")
    return cmd


def create_windows_installer_helper_script(
    installer_exe: str,
    pid: int,
    *,
    install_dir: Optional[str] = None,
    silent: bool = True,
    relaunch: bool = True,
    script_dir: Optional[str] = None,
    all_users: Optional[bool] = None,
    target_exe: Optional[str] = None,
    target_version: str = "",
    result_path: Optional[str] = None,
    log_path: Optional[str] = None,
    inno_log_path: Optional[str] = None,
) -> str:
    """Create a UTF-8-BOM PowerShell helper for Windows Setup (Inno Setup) upgrades.

    - Safe for spaces and Unicode characters (Polish diacritics, etc.).
    - Waits for exact PID exit, PyInstaller parent bootloader exit, and EXE file-lock release.
    - Invokes the verified Inno Setup installer with matching /CURRENTUSER or /ALLUSERS scope
      and /DIR=<install_dir>, preserving shortcuts, Add/Remove Programs metadata, and user config.
    - Never bypasses UAC; records real exit codes (including UAC cancellation 1223) in
      update_result.json and last_update_helper.log.
    - Relaunches the updated TileSetMapMaker.exe only when ExitCode == 0.
    """
    out_dir = script_dir or get_updates_dir()
    os.makedirs(out_dir, exist_ok=True)
    script_path = os.path.join(out_dir, "run_installer_update.ps1")
    res_file = result_path or get_update_result_path(out_dir)
    log_file = log_path or os.path.join(out_dir, "last_update_helper.log")
    inno_log = inno_log_path or os.path.join(out_dir, "inno_setup_update.log")

    cmd_parts = build_windows_installer_command(
        installer_exe,
        install_dir=install_dir,
        silent=silent,
        relaunch=relaunch,
        all_users=all_users,
        log_file=inno_log,
    )
    quoted_args = [_win_arg_quote(a) for a in cmd_parts[1:]]
    ps_args_array = ", ".join(_ps_quote(a) for a in quoted_args)
    resolved_target = target_exe or (
        os.path.join(install_dir, "TileSetMapMaker.exe") if install_dir else ""
    )

    content = f"""$ErrorActionPreference = 'Stop'
$AppPid = {int(pid)}
$InstallerExe = {_ps_quote(installer_exe)}
$InstallDir = {_ps_quote(install_dir or '')}
$TargetExe = {_ps_quote(resolved_target)}
$TargetVersion = {_ps_quote(target_version)}
$ResultPath = {_ps_quote(res_file)}
$LogPath = {_ps_quote(log_file)}
$InnoLogPath = {_ps_quote(inno_log)}
$Relaunch = {'$true' if relaunch else '$false'}
$InnoArgs = @({ps_args_array})

function Write-HelperLog([string]$Message) {{
    try {{
        $ts = (Get-Date).ToString('yyyy-MM-ddTHH:mm:ss')
        Add-Content -LiteralPath $LogPath -Value "[$ts] [setup] $Message" -Encoding UTF8
    }} catch {{}}
}}

function Write-UpdateResult([string]$Status, [int]$ExitCode, [string]$Detail) {{
    try {{
        $payload = @{{
            variant = 'windows_installed'
            status = $Status
            exit_code = $ExitCode
            error_detail = $Detail
            target_version = $TargetVersion
            target_path = $TargetExe
            install_dir = $InstallDir
            inno_log = $InnoLogPath
            timestamp = (Get-Date).ToUniversalTime().ToString('o')
        }} | ConvertTo-Json -Depth 4
        Set-Content -LiteralPath $ResultPath -Value $payload -Encoding UTF8
    }} catch {{}}
}}

function Wait-PidExit([int]$ProcId, [int]$TimeoutSec) {{
    if ($ProcId -le 0) {{ return }}
    try {{
        $p = Get-Process -Id $ProcId -ErrorAction SilentlyContinue
        if ($p) {{
            Write-HelperLog "Waiting for PID $ProcId to exit..."
            Wait-Process -Id $ProcId -Timeout $TimeoutSec -ErrorAction SilentlyContinue
        }}
    }} catch {{}}
}}

function Wait-FileUnlocked([string]$Path, [int]$MaxAttempts, [int]$DelayMs) {{
    if (-not $Path -or -not (Test-Path -LiteralPath $Path)) {{ return $true }}
    for ($i = 0; $i -lt $MaxAttempts; $i++) {{
        try {{
            $fs = [System.IO.File]::Open($Path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::ReadWrite, [System.IO.FileShare]::None)
            $fs.Close()
            return $true
        }} catch {{
            Start-Sleep -Milliseconds $DelayMs
        }}
    }}
    return $false
}}

Write-HelperLog "Starting Windows Setup update helper (PID=$AppPid, installer=$InstallerExe, dir=$InstallDir)"

$ParentPid = 0
try {{
    $procInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $AppPid" -ErrorAction SilentlyContinue
    if ($procInfo -and $procInfo.ParentProcessId -and $TargetExe) {{
        $parentInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $($procInfo.ParentProcessId)" -ErrorAction SilentlyContinue
        if ($parentInfo -and $parentInfo.ExecutablePath -and ($parentInfo.ExecutablePath.ToLowerInvariant() -eq $TargetExe.ToLowerInvariant())) {{
            $ParentPid = [int]$parentInfo.ProcessId
        }}
    }}
}} catch {{}}

Wait-PidExit $AppPid 30
if ($ParentPid -gt 0 -and $ParentPid -ne $AppPid) {{
    Wait-PidExit $ParentPid 20
}}

if ($TargetExe) {{
    [void](Wait-FileUnlocked $TargetExe 50 300)
}}

if (-not (Test-Path -LiteralPath $InstallerExe)) {{
    $msg = "Verified installer executable is missing: $InstallerExe"
    Write-HelperLog $msg
    Write-UpdateResult 'failed' 2 $msg
    exit 2
}}

try {{
    Write-HelperLog ("Running Inno Setup: $InstallerExe " + ($InnoArgs -join ' '))
    $proc = Start-Process -FilePath $InstallerExe -ArgumentList $InnoArgs -Wait -PassThru
    $exitCode = [int]$proc.ExitCode
    Write-HelperLog "Inno Setup exited with code $exitCode"

    if ($exitCode -eq 0) {{
        Write-UpdateResult 'succeeded' 0 ''
        if ($Relaunch -and $TargetExe -and (Test-Path -LiteralPath $TargetExe)) {{
            $workDir = Split-Path -Parent $TargetExe
            $launched = Start-Process -FilePath $TargetExe -WorkingDirectory $workDir -PassThru
            Write-HelperLog "Relaunched $TargetExe (PID=$($launched.Id))"
        }}
        exit 0
    }} elseif ($exitCode -eq 2) {{
        Write-UpdateResult 'cancelled' $exitCode 'Installer was cancelled by the user.'
        exit $exitCode
    }} else {{
        Write-UpdateResult 'failed' $exitCode "Inno Setup exited with code $exitCode. See $InnoLogPath"
        exit $exitCode
    }}
}} catch [System.ComponentModel.Win32Exception] {{
    $nativeErr = [int]$_.Exception.NativeErrorCode
    $errMsg = $_.Exception.Message
    Write-HelperLog "Win32Exception launching installer (code=$nativeErr): $errMsg"
    if ($nativeErr -eq 1223) {{
        Write-UpdateResult 'uac_cancelled' 1223 'Administrator elevation (UAC) was cancelled by the user.'
        exit 1223
    }}
    Write-UpdateResult 'failed' $nativeErr $errMsg
    exit $nativeErr
}} catch {{
    $errMsg = $_.Exception.Message
    Write-HelperLog "Unexpected error running installer: $errMsg"
    Write-UpdateResult 'failed' 1 $errMsg
    exit 1
}}
"""
    with open(script_path, "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write(content)
    return script_path


def launch_windows_update_helper(script_path: str) -> Tuple[bool, str]:
    """Launch a Windows update helper (.ps1 or .cmd) as a detached hidden process."""
    if not script_path or not os.path.isfile(script_path):
        return False, f"Update helper script not found: {script_path}"
    ext = os.path.splitext(script_path)[1].lower()
    if ext == ".ps1":
        cmd = [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-WindowStyle",
            "Hidden",
            "-File",
            script_path,
        ]
    else:
        cmd = ["cmd.exe", "/c", script_path]

    try:
        creationflags = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
        subprocess.Popen(cmd, creationflags=creationflags, close_fds=True)
        return True, ""
    except Exception as exc:
        logger.error("Failed to launch Windows update helper %s: %s", script_path, exc)
        return False, str(exc)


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
    """Mark a freshly installed update as healthy and prune old backup / previous versioned binary."""
    state = load_pending_update(updates_dir)
    if not state:
        return None
    if (
        state.get("status") in ("applied", "installing")
        and state.get("target_version") == current_version
    ):
        target = os.path.abspath(str(state.get("target_path") or "")) if state.get("target_path") else ""
        for old_key in ("backup_path", "previous_path", "staged_file", "helper_script"):
            old_p = str(state.get(old_key) or "")
            if not old_p:
                continue
            old_abs = os.path.abspath(old_p)
            # Never delete the currently running target executable
            if target and os.path.normcase(old_abs) == os.path.normcase(target):
                continue
            if os.path.isfile(old_abs):
                try:
                    os.remove(old_abs)
                except OSError:
                    pass
        clear_pending_update(updates_dir)
        clear_update_result(updates_dir)
        return current_version
    return None


def consume_last_update_result(
    current_version: str,
    updates_dir: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Inspect update_result.json on startup when the app is still running the previous version.

    Returns the failure/cancellation result dict (and clears stale installing state so the user
    can retry), or None if no failed update result is pending.
    """
    result = load_update_result(updates_dir)
    if not result:
        return None
    status = str(result.get("status") or "").strip().lower()
    target_version = str(result.get("target_version") or "").strip()

    if status == "succeeded" and target_version == current_version:
        clear_update_result(updates_dir)
        return None

    if status in ("failed", "cancelled", "uac_cancelled"):
        logger.warning(
            "Previous update attempt did not complete (variant=%s, target=%s, current=%s, "
            "status=%s, exit_code=%s, detail=%s)",
            result.get("variant"),
            target_version,
            current_version,
            status,
            result.get("exit_code"),
            result.get("error_detail"),
        )
        clear_update_result(updates_dir)
        pending = load_pending_update(updates_dir)
        if pending and pending.get("status") == "installing":
            # Keep staged_file if still present so the user can retry without re-downloading
            staged = str(pending.get("staged_file") or "")
            if staged and os.path.isfile(staged):
                pending["status"] = "staged"
                save_pending_update(pending, updates_dir)
            else:
                clear_pending_update(updates_dir)
        return result

    return None
