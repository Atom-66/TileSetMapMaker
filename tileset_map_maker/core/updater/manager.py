# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Asynchronous Qt UpdateManager for checking, downloading, verifying, and installing updates."""

from __future__ import annotations

import json
import logging
import os
import ssl
import sys
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from PyQt6.QtCore import QObject, QThread, QTimer, pyqtSignal

from tileset_map_maker.core.localization import tr
from tileset_map_maker.version import APP_NAME, APP_VERSION

from .installer import (
    DistributionInfo,
    UpdateLock,
    append_update_log,
    apply_appimage_update,
    check_disk_space,
    clear_pending_update,
    confirm_healthy_startup,
    consume_last_update_result,
    create_windows_installer_helper_script,
    create_windows_portable_update_script,
    detect_distribution,
    get_helper_ready_flag_path,
    get_update_log_path,
    get_updates_dir,
    is_windows_system_wide_install,
    launch_detached_executable,
    launch_windows_update_helper,
    load_pending_update,
    read_update_log,
    resolve_update_target_path,
    rollback_update,
    save_pending_update,
)
from .manifest import (
    GITHUB_API_RELEASES_URL,
    TRUSTED_REPO,
    UPDATE_PUBLIC_KEY_HEX,
    UpdateArtifact,
    UpdateRelease,
    diagnose_artifact_compatibility,
    is_trusted_download_url,
    parse_github_release,
    parse_sha256sums,
    select_compatible_artifact,
    select_latest_release,
    verify_file_sha256,
    verify_signed_manifest,
)

logger = logging.getLogger("tileset_map_maker.updater.manager")

MODE_AUTO_NEXT_LAUNCH = "auto_install_next_launch"
MODE_AUTO_DOWNLOAD_ASK = "auto_download_ask"
MODE_NOTIFY_ONLY = "notify_only"
MODE_MANUAL = "manual"
VALID_UPDATE_MODES = (
    MODE_AUTO_NEXT_LAUNCH,
    MODE_AUTO_DOWNLOAD_ASK,
    MODE_NOTIFY_ONLY,
    MODE_MANUAL,
)

DEFAULT_CHECK_INTERVAL_MS = 6 * 60 * 60 * 1000  # 6 hours


_SYSTEM_CA_BUNDLE_PATHS = (
    "/etc/ssl/certs/ca-certificates.crt",
    "/etc/ssl/cert.pem",
    "/etc/pki/tls/certs/ca-bundle.crt",
    "/etc/ssl/ca-bundle.pem",
    "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
    "/etc/ca-certificates/extracted/tls-ca-bundle.pem",
)


def _make_ssl_context() -> ssl.SSLContext:
    """Create a strict TLS context that also resolves host CA bundles inside Linux AppImages."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    try:
        if ctx.cert_store_stats().get("x509_ca", 0) > 0:
            return ctx
    except Exception:
        pass

    candidates: List[str] = []
    env_ca = os.environ.get("SSL_CERT_FILE", "").strip()
    if env_ca:
        candidates.append(env_ca)
    candidates.extend(_SYSTEM_CA_BUNDLE_PATHS)
    try:
        import certifi  # type: ignore
        candidates.append(certifi.where())
    except Exception:
        pass

    for ca_path in candidates:
        if ca_path and os.path.isfile(ca_path):
            try:
                ctx.load_verify_locations(cafile=ca_path)
                if ctx.cert_store_stats().get("x509_ca", 0) > 0:
                    return ctx
            except Exception:
                continue
    return ctx


def _http_get_bytes(
    url: str,
    *,
    timeout: float = 15.0,
    allow_localhost: bool = False,
) -> Tuple[bytes, Dict[str, str]]:
    if not is_trusted_download_url(url, allow_localhost=allow_localhost):
        raise ValueError(f"Untrusted URL blocked: {url}")
    req = Request(
        url,
        headers={
            "User-Agent": f"{APP_NAME}/{APP_VERSION}",
            "Accept": "application/vnd.github+json",
        },
    )
    ctx = _make_ssl_context() if url.startswith("https://") else None
    with urlopen(req, timeout=timeout, context=ctx) as resp:
        headers = {k.lower(): v for k, v in resp.headers.items()}
        return resp.read(), headers


class _CheckWorker(QThread):
    completed = pyqtSignal(object, object, str)  # (release_or_None, artifact_or_None, error_msg)

    def __init__(
        self,
        api_url: str,
        current_version: str,
        include_prereleases: bool,
        distribution_variant: str = "",
        allow_localhost: bool = False,
        parent: Optional[QObject] = None,
    ):
        super().__init__(parent)
        self.api_url = api_url
        self.current_version = current_version
        self.include_prereleases = include_prereleases
        self.distribution_variant = distribution_variant
        self.allow_localhost = allow_localhost

    def run(self) -> None:
        try:
            raw, _ = _http_get_bytes(
                self.api_url, timeout=15.0, allow_localhost=self.allow_localhost
            )
            payload = json.loads(raw.decode("utf-8"))
            items = payload if isinstance(payload, list) else [payload]
            releases = [r for item in items if (r := parse_github_release(item)) is not None]
            latest = select_latest_release(
                releases,
                self.current_version,
                include_prereleases=self.include_prereleases,
            )
            if latest is None:
                self.completed.emit(None, None, "")
                return
            artifact = select_compatible_artifact(latest, variant=self.distribution_variant or None)
            self.completed.emit(latest, artifact, "")
        except HTTPError as exc:
            if exc.code in (403, 429):
                self.completed.emit(None, None, tr("updater.err_rate_limit"))
            else:
                self.completed.emit(None, None, tr("updater.err_http", code=exc.code))
        except URLError as exc:
            logger.warning("Update check URLError (%s): %s", self.api_url, exc.reason)
            if isinstance(exc.reason, ssl.SSLError):
                self.completed.emit(None, None, tr("updater.err_generic", detail=str(exc.reason)))
            else:
                self.completed.emit(None, None, tr("updater.err_offline"))
        except TimeoutError:
            self.completed.emit(None, None, tr("updater.err_timeout"))
        except Exception as exc:
            self.completed.emit(None, None, tr("updater.err_generic", detail=str(exc)))


class _DownloadWorker(QThread):
    progress = pyqtSignal(int, int, float, float)  # downloaded, total, speed_bps, eta_sec
    verifying = pyqtSignal()
    finished_ok = pyqtSignal(str)  # verified staged file path
    failed = pyqtSignal(str)  # error message
    cancelled = pyqtSignal()

    def __init__(
        self,
        release: UpdateRelease,
        artifact: UpdateArtifact,
        updates_dir: str,
        public_key_hex: str,
        allow_localhost: bool = False,
        parent: Optional[QObject] = None,
    ):
        super().__init__(parent)
        self.release = release
        self.artifact = artifact
        self.updates_dir = updates_dir
        self.public_key_hex = public_key_hex
        self.allow_localhost = allow_localhost
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        staging_dir = os.path.join(self.updates_dir, "staging")
        os.makedirs(staging_dir, exist_ok=True)
        part_path = os.path.join(staging_dir, f"{self.artifact.filename}.part")
        final_path = os.path.join(staging_dir, self.artifact.filename)

        try:
            # 1. Verify disk space before downloading
            ok_space, _ = check_disk_space(staging_dir, max(self.artifact.size_bytes, 1))
            if not ok_space:
                self.failed.emit(tr("updater.err_disk_space"))
                return

            # 2. Fetch and cryptographically verify signed manifest BEFORE trusting download
            if not self.release.manifest_url:
                self.failed.emit(tr("updater.err_missing_manifest"))
                return
            if not self.release.manifest_sig_url:
                self.failed.emit(tr("updater.err_missing_sig_file"))
                return
            manifest_bytes, _ = _http_get_bytes(
                self.release.manifest_url, allow_localhost=self.allow_localhost
            )
            sig_bytes, _ = _http_get_bytes(
                self.release.manifest_sig_url, allow_localhost=self.allow_localhost
            )
            ok_sig, manifest, err_code = verify_signed_manifest(
                manifest_bytes,
                sig_bytes,
                public_key_hex=self.public_key_hex,
                expected_version=self.release.version,
            )
            if not ok_sig or manifest is None:
                if err_code == "missing_public_key":
                    self.failed.emit(tr("updater.err_unconfigured_key"))
                else:
                    self.failed.emit(tr("updater.err_invalid_signature"))
                return

            expected_sha = ""
            raw_artifacts = manifest.get("artifacts")
            if isinstance(raw_artifacts, dict):
                entry = raw_artifacts.get(self.artifact.filename)
                if isinstance(entry, dict):
                    expected_sha = str(entry.get("sha256") or "").lower()
            elif isinstance(raw_artifacts, list):
                for entry in raw_artifacts:
                    if isinstance(entry, dict) and entry.get("filename") == self.artifact.filename:
                        expected_sha = str(entry.get("sha256") or "").lower()
                        break
            if not expected_sha and self.release.checksums_url:
                sums_raw, _ = _http_get_bytes(
                    self.release.checksums_url, allow_localhost=self.allow_localhost
                )
                expected_sha = parse_sha256sums(sums_raw.decode("utf-8", errors="replace")).get(
                    self.artifact.filename, ""
                )
            if len(expected_sha) != 64:
                self.failed.emit(tr("updater.err_missing_checksum"))
                return

            # 3. Validate download URL
            if not is_trusted_download_url(self.artifact.url, allow_localhost=self.allow_localhost):
                self.failed.emit(tr("updater.err_untrusted_url"))
                return

            # 4. Streaming download with HTTP Range resume support
            existing_bytes = os.path.getsize(part_path) if os.path.isfile(part_path) else 0
            headers = {"User-Agent": f"{APP_NAME}/{APP_VERSION}"}
            if existing_bytes > 0:
                headers["Range"] = f"bytes={existing_bytes}-"
            req = Request(self.artifact.url, headers=headers)
            ctx = _make_ssl_context() if self.artifact.url.startswith("https://") else None

            with urlopen(req, timeout=30.0, context=ctx) as resp:
                status = getattr(resp, "status", 200)
                if status == 206 and existing_bytes > 0:
                    mode = "ab"
                    downloaded = existing_bytes
                    content_len = int(resp.headers.get("Content-Length") or 0)
                    total = existing_bytes + content_len if content_len > 0 else self.artifact.size_bytes
                else:
                    mode = "wb"
                    downloaded = 0
                    content_len = int(resp.headers.get("Content-Length") or 0)
                    total = content_len if content_len > 0 else self.artifact.size_bytes

                start_t = time.monotonic()
                session_bytes = 0
                last_emit = 0.0
                with open(part_path, mode) as out_f:
                    while True:
                        if self._cancel_event.is_set():
                            self.cancelled.emit()
                            return
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        out_f.write(chunk)
                        downloaded += len(chunk)
                        session_bytes += len(chunk)
                        now = time.monotonic()
                        if now - last_emit >= 0.1 or (total > 0 and downloaded >= total):
                            elapsed = max(0.001, now - start_t)
                            speed = session_bytes / elapsed
                            eta = max(0.0, (total - downloaded) / speed) if (total > 0 and speed > 1.0) else 0.0
                            self.progress.emit(downloaded, total, speed, eta)
                            last_emit = now

            if self._cancel_event.is_set():
                self.cancelled.emit()
                return

            # 5. Verify SHA-256 of downloaded file
            self.verifying.emit()
            if not verify_file_sha256(part_path, expected_sha):
                try:
                    os.remove(part_path)
                except OSError:
                    pass
                self.failed.emit(tr("updater.err_checksum_mismatch"))
                return

            os.replace(part_path, final_path)
            self.finished_ok.emit(final_path)
        except HTTPError as exc:
            if exc.code in (403, 429):
                self.failed.emit(tr("updater.err_rate_limit"))
            else:
                self.failed.emit(tr("updater.err_http", code=exc.code))
        except URLError as exc:
            logger.warning("Update download URLError (%s): %s", self.artifact.url, exc.reason)
            if isinstance(exc.reason, ssl.SSLError):
                self.failed.emit(tr("updater.err_generic", detail=str(exc.reason)))
            else:
                self.failed.emit(tr("updater.err_offline"))
        except TimeoutError:
            self.failed.emit(tr("updater.err_timeout"))
        except Exception as exc:
            self.failed.emit(tr("updater.err_generic", detail=str(exc)))


class UpdateManager(QObject):
    """Central manager coordinating automatic checks, background downloads, and installation."""

    check_started = pyqtSignal()
    update_available = pyqtSignal(object, object)  # (UpdateRelease, Optional[UpdateArtifact])
    up_to_date = pyqtSignal(str)  # current_version
    download_started = pyqtSignal(object, object)  # (UpdateRelease, UpdateArtifact)
    download_progress = pyqtSignal(int, int, float, float)  # downloaded, total, speed, eta
    download_ready = pyqtSignal(str)  # staged_path
    error_occurred = pyqtSignal(str)
    state_changed = pyqtSignal(str)  # idle | checking | available | downloading | verifying | ready | installing | error

    def __init__(
        self,
        config_manager: Any,
        *,
        api_url: str = GITHUB_API_RELEASES_URL,
        current_version: str = APP_VERSION,
        public_key_hex: Optional[str] = None,
        updates_dir: Optional[str] = None,
        allow_localhost: bool = False,
        parent: Optional[QObject] = None,
    ):
        super().__init__(parent)
        self.config_manager = config_manager
        self.api_url = api_url
        self.current_version = current_version
        self.public_key_hex = (
            UPDATE_PUBLIC_KEY_HEX if public_key_hex is None else public_key_hex
        )
        self.updates_dir = updates_dir or get_updates_dir()
        self.allow_localhost = allow_localhost
        self.distribution: DistributionInfo = detect_distribution()

        self.latest_release: Optional[UpdateRelease] = None
        self.latest_artifact: Optional[UpdateArtifact] = None
        self.staged_file_path: Optional[str] = None
        self.state: str = "idle"
        self.last_error: str = ""
        self.last_progress: Tuple[int, int, float, float] = (0, 0, 0.0, 0.0)

        self._check_worker: Optional[_CheckWorker] = None
        self._download_worker: Optional[_DownloadWorker] = None
        self._lock = UpdateLock(self.updates_dir)
        self._periodic_timer = QTimer(self)
        self._periodic_timer.setInterval(DEFAULT_CHECK_INTERVAL_MS)
        self._periodic_timer.timeout.connect(self._on_periodic_check)

        # Confirm healthy startup if an update was just applied, or capture failed previous attempt
        self.confirmed_updated_version: Optional[str] = confirm_healthy_startup(
            self.current_version, self.updates_dir
        )
        self.last_update_result: Optional[Dict[str, Any]] = None
        self._failed_target_version: str = ""
        if not self.confirmed_updated_version:
            self.last_update_result = consume_last_update_result(
                self.current_version, self.updates_dir
            )
            if self.last_update_result:
                res_status = str(self.last_update_result.get("status") or "")
                self._failed_target_version = str(self.last_update_result.get("target_version") or "")
                if res_status == "uac_cancelled":
                    self.last_error = tr("updater.err_uac_cancelled")
                elif res_status == "reboot_required":
                    self.last_error = tr("updater.err_reboot_required")
                else:
                    detail = str(
                        self.last_update_result.get("error_detail")
                        or f"exit code {self.last_update_result.get('exit_code', '')}"
                    )
                    self.last_error = tr("updater.err_install_failed", detail=detail)

    def get_update_log_path(self) -> str:
        return get_update_log_path(self.updates_dir)

    def get_update_log_text(self) -> str:
        return read_update_log(self.updates_dir)

    # --- Preferences ---
    def get_update_mode(self) -> str:
        mode = str(self.config_manager.get_app_setting("update_mode", MODE_AUTO_NEXT_LAUNCH))
        return mode if mode in VALID_UPDATE_MODES else MODE_AUTO_NEXT_LAUNCH

    def set_update_mode(self, mode: str) -> None:
        if mode not in VALID_UPDATE_MODES:
            mode = MODE_AUTO_NEXT_LAUNCH
        self.config_manager.set_app_setting("update_mode", mode)
        self._sync_timer()

    def get_include_prereleases(self) -> bool:
        return bool(self.config_manager.get_app_setting("update_include_prereleases", False))

    def set_include_prereleases(self, enabled: bool) -> None:
        self.config_manager.set_app_setting("update_include_prereleases", bool(enabled))

    def get_last_check_iso(self) -> str:
        return str(self.config_manager.get_app_setting("update_last_check", ""))

    def get_latest_known_version(self) -> str:
        return str(self.config_manager.get_app_setting("update_latest_version", ""))

    def _set_state(self, new_state: str) -> None:
        self.state = new_state
        self.state_changed.emit(new_state)

    def start_background_schedule(self) -> None:
        """Start periodic checks and schedule a delayed startup check if mode allows."""
        self._sync_timer()
        if self.get_update_mode() != MODE_MANUAL:
            QTimer.singleShot(5000, lambda: self.check_for_updates(user_initiated=False))

    def _sync_timer(self) -> None:
        if self.get_update_mode() == MODE_MANUAL:
            self._periodic_timer.stop()
        elif not self._periodic_timer.isActive():
            self._periodic_timer.start()

    def _on_periodic_check(self) -> None:
        if self.get_update_mode() != MODE_MANUAL and self.state in ("idle", "error"):
            self.check_for_updates(user_initiated=False)

    # --- Checking ---
    def check_for_updates(self, *, user_initiated: bool = True) -> None:
        if self._check_worker is not None and self._check_worker.isRunning():
            return
        self.last_error = ""
        self._set_state("checking")
        self.check_started.emit()

        worker = _CheckWorker(
            self.api_url,
            self.current_version,
            self.get_include_prereleases(),
            distribution_variant=self.distribution.variant,
            allow_localhost=self.allow_localhost,
            parent=self,
        )
        worker.completed.connect(
            lambda rel, art, err: self._on_check_completed(rel, art, err, user_initiated)
        )
        self._check_worker = worker
        worker.start()

    def _on_check_completed(
        self,
        release: Optional[UpdateRelease],
        artifact: Optional[UpdateArtifact],
        error: str,
        user_initiated: bool,
    ) -> None:
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        self.config_manager.set_app_setting("update_last_check", now_iso)

        if error:
            self.last_error = error
            self._last_failed_op = "check"
            self._set_state("error")
            if user_initiated:
                self.error_occurred.emit(error)
            return

        if release is None:
            self.latest_release = None
            self.latest_artifact = None
            self.config_manager.set_app_setting("update_latest_version", self.current_version)
            self._set_state("idle")
            self.up_to_date.emit(self.current_version)
            return

        self.latest_release = release
        self.latest_artifact = artifact
        self.config_manager.set_app_setting("update_latest_version", release.version)

        # Reuse an already-downloaded and verified package for this exact version & variant
        pending = load_pending_update(self.updates_dir)
        staged_candidate = str(pending.get("staged_file") or "") if pending else ""
        if (
            pending
            and artifact is not None
            and pending.get("status") == "staged"
            and pending.get("target_version") == release.version
            and staged_candidate
            and os.path.basename(staged_candidate) == artifact.filename
            and os.path.isfile(staged_candidate)
        ):
            self.staged_file_path = staged_candidate
            self._set_state("ready")
            self.update_available.emit(release, artifact)
            self.download_ready.emit(self.staged_file_path)
            return

        self._set_state("available")
        self.update_available.emit(release, artifact)

        mode = self.get_update_mode()
        if (
            not user_initiated
            and artifact is not None
            and mode in (MODE_AUTO_NEXT_LAUNCH, MODE_AUTO_DOWNLOAD_ASK)
        ):
            self.start_download()

    # --- Downloading ---
    def _on_worker_progress(self, downloaded: int, total: int, speed: float, eta: float) -> None:
        self.last_progress = (downloaded, total, speed, eta)
        self.download_progress.emit(downloaded, total, speed, eta)

    def start_download(self) -> bool:
        if self._download_worker is not None and self._download_worker.isRunning():
            return False
        if not self.latest_release:
            self._last_failed_op = "check"
            self.error_occurred.emit(tr("updater.err_no_compatible_pkg"))
            return False
        if not self.latest_artifact:
            status, norm_os, norm_arch = diagnose_artifact_compatibility(
                self.latest_release,
                variant=self.distribution.variant,
            )
            if status == "incompatible_variant":
                msg = tr(
                    "updater.err_incompatible_variant",
                    variant=tr(self.distribution.display_label_key),
                )
            elif status == "incompatible_arch":
                msg = tr("updater.err_incompatible_arch", os=norm_os, arch=norm_arch)
            else:
                msg = tr("updater.err_no_package_os", os=norm_os)
            self.last_error = msg
            self._last_failed_op = "check"
            self._set_state("error")
            self.error_occurred.emit(msg)
            return False
        # Reuse existing verified staged file for the same version if already present
        if (
            self.staged_file_path
            and os.path.isfile(self.staged_file_path)
            and self.state == "ready"
        ):
            self.download_ready.emit(self.staged_file_path)
            return True
        if not self._lock.acquire():
            self.error_occurred.emit(tr("updater.err_concurrent"))
            return False

        self.last_error = ""
        self.last_progress = (0, self.latest_artifact.size_bytes, 0.0, 0.0)
        self._set_state("downloading")
        self.download_started.emit(self.latest_release, self.latest_artifact)
        worker = _DownloadWorker(
            self.latest_release,
            self.latest_artifact,
            self.updates_dir,
            self.public_key_hex,
            allow_localhost=self.allow_localhost,
            parent=self,
        )
        worker.progress.connect(self._on_worker_progress)
        worker.verifying.connect(lambda: self._set_state("verifying"))
        worker.finished_ok.connect(self._on_download_finished)
        worker.failed.connect(self._on_download_failed)
        worker.cancelled.connect(self._on_download_cancelled)
        self._download_worker = worker
        worker.start()
        return True

    def cancel_download(self) -> None:
        if self._download_worker is not None and self._download_worker.isRunning():
            self._download_worker.cancel()

    def _on_download_finished(self, staged_path: str) -> None:
        self._lock.release()
        self.staged_file_path = staged_path
        self._set_state("ready")
        if self.latest_release is not None:
            save_pending_update(
                {
                    "status": "staged",
                    "target_version": self.latest_release.version,
                    "previous_version": self.current_version,
                    "staged_file": staged_path,
                    "install_on_next_launch": self.get_update_mode() == MODE_AUTO_NEXT_LAUNCH,
                },
                self.updates_dir,
            )
        self.download_ready.emit(staged_path)

    def _on_download_failed(self, error_msg: str) -> None:
        self._lock.release()
        self.last_error = error_msg
        self._last_failed_op = "download"
        self._set_state("error")
        self.error_occurred.emit(error_msg)

    def get_safe_release_url(self) -> str:
        """Returns the official GitHub Release HTML URL if valid, else empty string."""
        url = (self.latest_release.html_url if self.latest_release else "").strip()
        prefix = f"https://github.com/{TRUSTED_REPO}/releases"
        if url.startswith(prefix):
            return url
        return f"{prefix}/latest" if self.latest_release is not None else ""

    def retry_last_operation(self) -> None:
        """Retries the specific operation that last failed (check or download)."""
        op = getattr(self, "_last_failed_op", "check")
        if op == "download" and self.latest_release and self.latest_artifact:
            self.start_download()
        else:
            self.check_for_updates(user_initiated=True)

    def _on_download_cancelled(self) -> None:
        self._lock.release()
        self._set_state("available" if self.latest_release else "idle")

    # --- Installation & Rollback ---
    def schedule_install_on_next_launch(self) -> bool:
        if not self.staged_file_path or not os.path.isfile(self.staged_file_path):
            return False
        save_pending_update(
            {
                "status": "staged",
                "target_version": self.latest_release.version if self.latest_release else "",
                "previous_version": self.current_version,
                "staged_file": self.staged_file_path,
                "install_on_next_launch": True,
            },
            self.updates_dir,
        )
        return True

    def install_now(self, *, relaunch: bool = True) -> Tuple[bool, str]:
        """Apply a verified staged update for the active distribution (AppImage / Windows EXE)."""
        staged = self.staged_file_path
        if not staged or not os.path.isfile(staged):
            return False, tr("updater.err_missing_staged")

        dist = self.distribution
        if dist.kind == "source":
            return False, tr("updater.err_source_install", path=staged)

        if dist.kind != "windows_installed" and not dist.writable:
            return False, tr("updater.err_no_write_permission", path=dist.executable_path)

        if dist.kind == "appimage":
            self._set_state("installing")
            new_target = resolve_update_target_path(dist.executable_path, staged, "appimage")
            ok, bak, err = apply_appimage_update(
                staged,
                dist.executable_path,
                new_target_path=new_target,
            )
            if not ok:
                self._set_state("error")
                if err == "permission_denied":
                    return False, tr("updater.err_no_write_permission", path=dist.executable_path)
                if err == "disk_space":
                    return False, tr("updater.err_disk_space")
                return False, tr("updater.err_install_failed", detail=err)

            if relaunch:
                launched = launch_detached_executable(new_target)
                if not launched:
                    rollback_update(new_target, bak)
                    self._set_state("error")
                    return False, tr("updater.err_install_failed", detail="Failed to launch new version.")

            save_pending_update(
                {
                    "status": "applied",
                    "target_version": self.latest_release.version if self.latest_release else "",
                    "previous_version": self.current_version,
                    "backup_path": bak,
                    "previous_path": os.path.realpath(dist.executable_path),
                    "target_path": new_target,
                    "staged_file": staged,
                },
                self.updates_dir,
            )
            return True, ""

        if dist.kind == "windows_installed":
            self._set_state("installing")
            install_dir = os.path.dirname(os.path.abspath(dist.executable_path))
            target_version = self.latest_release.version if self.latest_release else ""
            all_users = is_windows_system_wide_install(install_dir)
            ok_space, _ = check_disk_space(self.updates_dir, os.path.getsize(staged))
            if not ok_space:
                self._set_state("error")
                append_update_log("install", "Insufficient disk space for Windows Setup update.", self.updates_dir)
                return False, tr("updater.err_disk_space")

            append_update_log(
                "install",
                f"Preparing Windows Setup update: current={self.current_version} target={target_version} "
                f"pid={os.getpid()} exe={dist.executable_path} install_dir={install_dir} "
                f"all_users={all_users} staged={staged}",
                self.updates_dir,
            )
            ready_flag = get_helper_ready_flag_path(self.updates_dir)
            script = create_windows_installer_helper_script(
                staged,
                os.getpid(),
                install_dir=install_dir,
                silent=True,
                relaunch=relaunch,
                script_dir=self.updates_dir,
                all_users=all_users,
                target_exe=dist.executable_path,
                target_version=target_version,
                ready_flag_path=ready_flag,
            )
            save_pending_update(
                {
                    "status": "installing",
                    "target_version": target_version,
                    "previous_version": self.current_version,
                    "backup_path": "",
                    "previous_path": dist.executable_path,
                    "target_path": dist.executable_path,
                    "staged_file": staged,
                    "helper_script": script,
                    "variant": "windows_installed",
                },
                self.updates_dir,
            )
            ok_launch, launch_err = launch_windows_update_helper(
                script,
                ready_flag_path=ready_flag,
                updates_dir=self.updates_dir,
            )
            if not ok_launch:
                save_pending_update(
                    {
                        "status": "staged",
                        "target_version": target_version,
                        "previous_version": self.current_version,
                        "staged_file": staged,
                        "variant": "windows_installed",
                    },
                    self.updates_dir,
                )
                self._set_state("error")
                return False, tr("updater.err_helper_launch", detail=launch_err)
            return True, ""

        if dist.kind in ("windows_portable", "windows_exe"):
            self._set_state("installing")
            new_target = resolve_update_target_path(dist.executable_path, staged, dist.kind)
            is_versioned = os.path.normcase(new_target) != os.path.normcase(dist.executable_path)
            target_version = self.latest_release.version if self.latest_release else ""
            target_dir = os.path.dirname(os.path.abspath(new_target))
            ok_space, _ = check_disk_space(target_dir, os.path.getsize(staged))
            if not ok_space:
                self._set_state("error")
                append_update_log("install", "Insufficient disk space for Windows Portable update.", self.updates_dir)
                return False, tr("updater.err_disk_space")

            append_update_log(
                "install",
                f"Preparing Windows Portable update: current={self.current_version} target={target_version} "
                f"pid={os.getpid()} from={dist.executable_path} to={new_target} staged={staged}",
                self.updates_dir,
            )
            ready_flag = get_helper_ready_flag_path(self.updates_dir)
            script = create_windows_portable_update_script(
                staged,
                dist.executable_path,
                os.getpid(),
                relaunch=relaunch,
                script_dir=self.updates_dir,
                new_target_exe=new_target,
                target_version=target_version,
                ready_flag_path=ready_flag,
            )
            save_pending_update(
                {
                    "status": "installing",
                    "target_version": target_version,
                    "previous_version": self.current_version,
                    "backup_path": dist.executable_path if is_versioned else (dist.executable_path + ".bak"),
                    "previous_path": dist.executable_path,
                    "target_path": new_target,
                    "staged_file": staged,
                    "helper_script": script,
                    "variant": "windows_portable",
                },
                self.updates_dir,
            )
            ok_launch, launch_err = launch_windows_update_helper(
                script,
                ready_flag_path=ready_flag,
                updates_dir=self.updates_dir,
            )
            if not ok_launch:
                save_pending_update(
                    {
                        "status": "staged",
                        "target_version": target_version,
                        "previous_version": self.current_version,
                        "staged_file": staged,
                        "variant": "windows_portable",
                    },
                    self.updates_dir,
                )
                self._set_state("error")
                return False, tr("updater.err_helper_launch", detail=launch_err)
            return True, ""

        return False, tr("updater.err_no_compatible_pkg")

    def apply_staged_on_exit_if_scheduled(self) -> None:
        """Apply a staged update on application exit when scheduled for next launch."""
        state = load_pending_update(self.updates_dir)
        if not state or state.get("status") != "staged" or not state.get("install_on_next_launch"):
            return
        staged = str(state.get("staged_file") or "")
        if not staged or not os.path.isfile(staged):
            clear_pending_update(self.updates_dir)
            return
        self.staged_file_path = staged
        self.install_now(relaunch=False)

    def rollback_last_update(self) -> Tuple[bool, str]:
        state = load_pending_update(self.updates_dir)
        if not state:
            return False, tr("updater.err_no_backup")
        target = str(state.get("target_path") or "")
        bak = str(state.get("backup_path") or "")
        if not target or not bak:
            return False, tr("updater.err_no_backup")
        ok, err = rollback_update(target, bak)
        if ok:
            clear_pending_update(self.updates_dir)
        return ok, err

    def shutdown(self) -> None:
        self._periodic_timer.stop()
        if self._download_worker is not None and self._download_worker.isRunning():
            self._download_worker.cancel()
            self._download_worker.wait(1000)
        if self._check_worker is not None and self._check_worker.isRunning():
            self._check_worker.wait(1000)
        self._lock.release()
