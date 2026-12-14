# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Comprehensive unit and end-to-end tests for the TileSet Map Maker Auto-Updater."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, Optional
from unittest.mock import patch

from PyQt6.QtCore import QCoreApplication, QEventLoop, QTimer
from PyQt6.QtWidgets import QApplication, QMessageBox

from tileset_map_maker.core.config_manager import ConfigManager
from tileset_map_maker.core.localization import get_localization, tr
from tileset_map_maker.core.updater import (
    MODE_AUTO_DOWNLOAD_ASK,
    MODE_AUTO_NEXT_LAUNCH,
    MODE_MANUAL,
    MODE_NOTIFY_ONLY,
    DistributionInfo,
    SemVer,
    UpdateLock,
    UpdateManager,
    apply_appimage_update,
    check_disk_space,
    confirm_healthy_startup,
    create_windows_update_script,
    extract_localized_release_notes,
    generate_keypair as ed25519_generate_keypair,
    is_newer_version,
    is_trusted_download_url,
    parse_github_release,
    public_key_from_seed as ed25519_public_key_from_seed,
    rollback_update,
    select_compatible_artifact,
    select_latest_release,
    sign_ed25519 as ed25519_sign,
    verify_ed25519 as ed25519_verify,
    verify_signed_manifest,
)
from tileset_map_maker.ui.dialogs import PreferencesDialog, UpdateDialog


_QAPP_REF: Optional[QApplication] = None


def _ensure_qapp() -> QApplication:
    global _QAPP_REF
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    _QAPP_REF = app
    return app


def tearDownModule() -> None:
    global _QAPP_REF
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
        app.quit()
        app.processEvents()
    _QAPP_REF = None


def _pump_until(predicate, timeout_ms: int = 8000) -> bool:
    deadline = time.monotonic() + (timeout_ms / 1000.0)
    while time.monotonic() < deadline:
        QCoreApplication.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return bool(predicate())


class _RangeHTTPServer:
    """Local HTTP server simulating GitHub Releases API + Range-capable asset downloads."""

    def __init__(self, routes: Dict[str, bytes], status_overrides: Optional[Dict[str, int]] = None):
        self.routes = routes
        self.status_overrides = status_overrides or {}
        self.range_requests_seen = 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):  # noqa: A002
                return

            def do_GET(self):  # noqa: N802
                if self.path in outer.status_overrides:
                    code = outer.status_overrides[self.path]
                    self.send_response(code)
                    self.end_headers()
                    self.wfile.write(b'{"message":"rate limit"}')
                    return

                data = outer.routes.get(self.path)
                if data is None:
                    self.send_response(404)
                    self.end_headers()
                    return

                rng = self.headers.get("Range")
                if rng and rng.startswith("bytes="):
                    outer.range_requests_seen += 1
                    spec = rng[len("bytes="):].split(",")[0]
                    start_s, _, end_s = spec.partition("-")
                    start = int(start_s) if start_s else 0
                    end = int(end_s) if end_s else len(data) - 1
                    chunk = data[start : end + 1]
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
                    self.send_header("Content-Length", str(len(chunk)))
                    self.end_headers()
                    self.wfile.write(chunk)
                    return

                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._httpd.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)

    def __enter__(self) -> "_RangeHTTPServer":
        self._thread.start()
        return self

    def __exit__(self, *_args) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
        self._thread.join(timeout=2.0)


class TestAutoUpdaterCore(unittest.TestCase):
    def test_ed25519_rfc8032_vector_1(self) -> None:
        # RFC 8032 Section 7.1 TEST 1 (empty message)
        seed = bytes.fromhex(
            "9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60"
        )
        expected_pub = bytes.fromhex(
            "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a"
        )
        expected_sig = bytes.fromhex(
            "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
            "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"
        )
        pub = ed25519_public_key_from_seed(seed)
        self.assertEqual(pub, expected_pub)
        sig = ed25519_sign(seed, b"")
        self.assertEqual(sig, expected_sig)
        self.assertTrue(ed25519_verify(pub, b"", sig))
        self.assertFalse(ed25519_verify(pub, b"tampered", sig))
        bad_sig = bytes([sig[0] ^ 0xFF]) + sig[1:]
        self.assertFalse(ed25519_verify(pub, b"", bad_sig))

    def test_semver_comparison(self) -> None:
        self.assertTrue(is_newer_version("9.10.0", "9.9.0"))
        self.assertTrue(is_newer_version("10.0.0", "9.99.99"))
        self.assertTrue(is_newer_version("9.7.0", "9.7.0-rc.1"))
        self.assertTrue(is_newer_version("9.7.0-beta.2", "9.7.0-beta.1"))
        self.assertFalse(is_newer_version("9.7.0", "9.7.0"))
        self.assertFalse(is_newer_version("9.6.19", "9.7.0"))
        sv = SemVer.parse("v9.7.0")
        self.assertEqual((sv.major, sv.minor, sv.patch), (9, 7, 0))

    def test_trusted_url_policy(self) -> None:
        self.assertTrue(
            is_trusted_download_url(
                "https://github.com/Atom-66/TileSetMapMaker/releases/download/v9.7.0/app.AppImage"
            )
        )
        self.assertTrue(
            is_trusted_download_url(
                "https://objects.githubusercontent.com/github-production-release-asset/123"
            )
        )
        self.assertFalse(is_trusted_download_url("http://github.com/Atom-66/TileSetMapMaker"))
        self.assertFalse(is_trusted_download_url("https://evil.example.com/app.AppImage"))
        self.assertFalse(is_trusted_download_url("http://127.0.0.1:8080/a", allow_localhost=False))
        self.assertTrue(is_trusted_download_url("http://127.0.0.1:8080/a", allow_localhost=True))

    def test_artifact_selection_and_prerelease_filtering(self) -> None:
        payload = [
            {
                "tag_name": "v9.8.0-beta.1",
                "prerelease": True,
                "draft": False,
                "published_at": "2026-12-15T10:00:00Z",
                "body": "Beta notes",
                "assets": [
                    {
                        "name": "TileSetMapMaker-9.8.0-beta.1-Linux-x86_64.AppImage",
                        "browser_download_url": "https://github.com/Atom-66/TileSetMapMaker/releases/download/v9.8.0-beta.1/TileSetMapMaker-9.8.0-beta.1-Linux-x86_64.AppImage",
                        "size": 1000,
                    }
                ],
            },
            {
                "tag_name": "v9.7.1",
                "prerelease": False,
                "draft": False,
                "published_at": "2026-12-14T10:00:00Z",
                "body": "## English\n- Feature A\n\n## Polski\n- Funkcja A",
                "assets": [
                    {
                        "name": "TileSetMapMaker-9.7.1-src.tar.gz",
                        "browser_download_url": "https://github.com/Atom-66/TileSetMapMaker/releases/download/v9.7.1/TileSetMapMaker-9.7.1-src.tar.gz",
                        "size": 500,
                    },
                    {
                        "name": "TileSetMapMaker-9.7.1-Windows-x86_64.exe",
                        "browser_download_url": "https://github.com/Atom-66/TileSetMapMaker/releases/download/v9.7.1/TileSetMapMaker-9.7.1-Windows-x86_64.exe",
                        "size": 2000,
                    },
                    {
                        "name": "TileSetMapMaker-9.7.1-Linux-x86_64.AppImage",
                        "browser_download_url": "https://github.com/Atom-66/TileSetMapMaker/releases/download/v9.7.1/TileSetMapMaker-9.7.1-Linux-x86_64.AppImage",
                        "size": 3000,
                    },
                ],
            },
        ]
        releases = [parse_github_release(item) for item in payload]
        releases = [r for r in releases if r is not None]

        stable = select_latest_release(releases, "9.7.0", include_prereleases=False)
        self.assertIsNotNone(stable)
        self.assertEqual(stable.version, "9.7.1")

        beta = select_latest_release(releases, "9.7.0", include_prereleases=True)
        self.assertIsNotNone(beta)
        self.assertEqual(beta.version, "9.8.0-beta.1")

        lin_art = select_compatible_artifact(stable, os_name="linux", arch="x86_64")
        win_art = select_compatible_artifact(stable, os_name="windows", arch="x86_64")
        arm_art = select_compatible_artifact(stable, os_name="linux", arch="arm64")
        self.assertEqual(lin_art.pkg_type, "appimage")
        self.assertEqual(win_art.pkg_type, "exe")
        self.assertIsNone(arm_art)

        self.assertIn("Feature A", extract_localized_release_notes(stable.body_markdown, "en"))
        self.assertIn("Funkcja A", extract_localized_release_notes(stable.body_markdown, "pl"))

    def test_update_lock_and_disk_space(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lock1 = UpdateLock(tmp)
            lock2 = UpdateLock(tmp)
            self.assertTrue(lock1.acquire())
            self.assertFalse(lock2.acquire())
            lock1.release()
            self.assertTrue(lock2.acquire())
            lock2.release()

            ok_small, _ = check_disk_space(tmp, 1024)
            ok_huge, _ = check_disk_space(tmp, 10**18)
            self.assertTrue(ok_small)
            self.assertFalse(ok_huge)

    def test_windows_update_script_generation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            script_path = create_windows_update_script(
                staged_exe=r"C:\Temp\TileSetMapMaker-9.7.1.exe",
                target_exe=r"C:\Apps\TileSetMapMaker.exe",
                pid=4242,
                relaunch=True,
                script_dir=tmp,
            )
            self.assertTrue(os.path.isfile(script_path))
            with open(script_path, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("4242", content)
            self.assertIn(".bak", content)
            self.assertIn('copy /Y "%BACKUP%" "%TARGET%"', content)
            self.assertIn('start ""', content)

    def test_ssl_context_resolves_system_ca_bundle_in_appimage_env(self) -> None:
        import ssl
        from tileset_map_maker.core.updater.manager import _make_ssl_context

        with patch.dict(os.environ, {"SSL_CERT_FILE": "/nonexistent/ubuntu/cert.pem", "SSL_CERT_DIR": "/nonexistent/dir"}):
            ctx = _make_ssl_context()
            self.assertTrue(ctx.check_hostname)
            self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
            self.assertGreater(ctx.cert_store_stats().get("x509_ca", 0), 0)

    def test_windows_setup_and_portable_helpers_and_lifecycle(self) -> None:
        from pathlib import Path
        from tileset_map_maker.core.updater.installer import (
            build_windows_installer_command,
            confirm_healthy_startup,
            consume_last_update_result,
            create_windows_installer_helper_script,
            create_windows_portable_update_script,
            detect_distribution,
            get_update_result_path,
            is_windows_system_wide_install,
            load_pending_update,
            save_pending_update,
        )

        with tempfile.TemporaryDirectory() as tmp:
            upd_dir = os.path.join(tmp, "updates")
            os.makedirs(upd_dir, exist_ok=True)

            # 1. Setup + Portable coexistence even in the same directory
            shared_dir = os.path.join(tmp, "win_coexist")
            os.makedirs(shared_dir, exist_ok=True)
            with open(os.path.join(shared_dir, "distribution.json"), "w", encoding="utf-8") as f:
                json.dump({"variant": "windows_installed", "executable": "TileSetMapMaker.exe"}, f)
            inst_exe = os.path.join(shared_dir, "TileSetMapMaker.exe")
            port_exe = os.path.join(shared_dir, "TileSetMapMaker-9.11.3-Windows-x86_64-Portable.exe")
            for p in (inst_exe, port_exe):
                with open(p, "wb") as f:
                    f.write(b"MZ")

            d_inst = detect_distribution(env={}, platform_name="win32", frozen=True, executable=inst_exe)
            d_port = detect_distribution(env={}, platform_name="win32", frozen=True, executable=port_exe)
            self.assertEqual(d_inst.kind, "windows_installed")
            self.assertEqual(d_port.kind, "windows_portable")

            # 2. Per-user vs system-wide install scope detection
            win_env = {
                "LOCALAPPDATA": r"C:\Users\Łukasz Ąę\AppData\Local",
                "USERPROFILE": r"C:\Users\Łukasz Ąę",
                "ProgramFiles": r"C:\Program Files",
                "ProgramFiles(x86)": r"C:\Program Files (x86)",
            }
            self.assertFalse(
                is_windows_system_wide_install(
                    r"C:\Users\Łukasz Ąę\AppData\Local\Programs\TileSet Map Maker", env=win_env
                )
            )
            self.assertTrue(
                is_windows_system_wide_install(r"C:\Program Files\TileSet Map Maker", env=win_env)
            )

            cmd_user = build_windows_installer_command(
                r"C:\Temp\Setup.exe",
                install_dir=r"C:\Users\Łukasz Ąę\AppData\Local\Programs\TileSet Map Maker",
                all_users=False,
                log_file=r"C:\Temp\inno.log",
            )
            self.assertIn("/CURRENTUSER", cmd_user)
            self.assertNotIn("/ALLUSERS", cmd_user)
            self.assertIn(r"/LOG=C:\Temp\inno.log", cmd_user)

            cmd_admin = build_windows_installer_command(
                r"C:\Temp\Setup.exe",
                install_dir=r"C:\Program Files\TileSet Map Maker",
                all_users=True,
            )
            self.assertIn("/ALLUSERS", cmd_admin)
            self.assertNotIn("/CURRENTUSER", cmd_admin)

            # 3. PowerShell helpers preserve Unicode/spaces, use UTF-8 BOM, exact PID wait, and result JSON
            unicode_dir = r"C:\Users\Łukasz Ąę\AppData\Local\Programs\TileSet Map Maker"
            setup_ps1 = create_windows_installer_helper_script(
                r"C:\Users\Łukasz Ąę\updates\TileSetMapMaker-9.11.4-Windows-x86_64-Setup.exe",
                4321,
                install_dir=unicode_dir,
                all_users=False,
                target_version="9.11.4",
                script_dir=upd_dir,
            )
            self.assertTrue(setup_ps1.endswith(".ps1"))
            with open(setup_ps1, "rb") as fb:
                self.assertEqual(fb.read(3), b"\xef\xbb\xbf")
            setup_text = Path(setup_ps1).read_text(encoding="utf-8-sig")
            self.assertIn("Łukasz Ąę", setup_text)
            self.assertIn("Wait-Process", setup_text)
            self.assertIn("Wait-FileUnlocked", setup_text)
            self.assertIn("Clear-PyInstallerEnv", setup_text)
            self.assertIn("ReadyFlagPath", setup_text)
            self.assertIn("ProductVersion", setup_text)
            self.assertIn("reboot_required", setup_text)
            self.assertIn("3010", setup_text)
            self.assertIn("uac_cancelled", setup_text)
            self.assertIn("1223", setup_text)
            self.assertIn("/NORESTARTAPPLICATIONS", setup_text)
            self.assertNotIn("tasklist", setup_text)

            # 3b. Clean subprocess env strips PyInstaller _MEI* and _PYI_* vars
            from tileset_map_maker.core.updater.installer import (
                append_update_log,
                build_clean_subprocess_env,
                read_update_log,
            )
            dirty_env = {
                "PATH": os.pathsep.join(["/tmp/_MEI12345", "/usr/bin"]),
                "_MEIPASS2": "/tmp/_MEI12345",
                "_PYI_APPLICATION_HOME_DIR": "/tmp/_MEI12345",
                "_PYI_ARCHIVE_FILE": "/opt/app.exe",
                "QT_PLUGIN_PATH": "/tmp/_MEI12345/PyQt6/Qt6/plugins",
                "HOME": "/home/user",
            }
            clean_env = build_clean_subprocess_env(dirty_env, meipass="/tmp/_MEI12345")
            self.assertNotIn("_MEIPASS2", clean_env)
            self.assertNotIn("_PYI_APPLICATION_HOME_DIR", clean_env)
            self.assertNotIn("_PYI_ARCHIVE_FILE", clean_env)
            self.assertNotIn("QT_PLUGIN_PATH", clean_env)
            self.assertNotIn("_MEI12345", clean_env["PATH"])
            self.assertEqual(clean_env["HOME"], "/home/user")

            # 3c. Persistent update.log append & read
            append_update_log("test", "Windows Setup handoff verified", upd_dir)
            log_text = read_update_log(upd_dir)
            self.assertIn("Windows Setup handoff verified", log_text)

            port_ps1 = create_windows_portable_update_script(
                r"C:\Users\Łukasz Ąę\updates\TileSetMapMaker-9.11.4-Windows-x86_64-Portable.exe",
                r"C:\Users\Łukasz Ąę\Portable\TileSetMapMaker-9.11.3-Windows-x86_64-Portable.exe",
                4321,
                new_target_exe=r"C:\Users\Łukasz Ąę\Portable\TileSetMapMaker-9.11.4-Windows-x86_64-Portable.exe",
                target_version="9.11.4",
                script_dir=upd_dir,
            )
            self.assertTrue(port_ps1.endswith(".ps1"))
            with open(port_ps1, "rb") as fb:
                self.assertEqual(fb.read(3), b"\xef\xbb\xbf")
            port_text = Path(port_ps1).read_text(encoding="utf-8-sig")
            self.assertIn("Łukasz Ąę", port_text)
            self.assertIn(".new.tmp", port_text)
            self.assertIn("Move-Item", port_text)
            self.assertIn("Wait-FileUnlocked", port_text)

            # 4. confirm_healthy_startup prunes previous versioned binary, staged file & helper script
            clean_dir = os.path.join(tmp, "healthy_prune")
            os.makedirs(clean_dir, exist_ok=True)
            old_p = os.path.join(clean_dir, "TileSetMapMaker-9.11.3-Windows-x86_64-Portable.exe")
            new_p = os.path.join(clean_dir, "TileSetMapMaker-9.11.4-Windows-x86_64-Portable.exe")
            staged_p = os.path.join(clean_dir, "staged.exe")
            helper_p = os.path.join(clean_dir, "apply_portable_update.ps1")
            for p in (old_p, new_p, staged_p, helper_p):
                with open(p, "wb") as f:
                    f.write(b"MZ")
            save_pending_update(
                {
                    "status": "installing",
                    "target_version": "9.11.4",
                    "previous_version": "9.11.3",
                    "backup_path": old_p,
                    "previous_path": old_p,
                    "target_path": new_p,
                    "staged_file": staged_p,
                    "helper_script": helper_p,
                },
                clean_dir,
            )
            self.assertEqual(confirm_healthy_startup("9.11.4", clean_dir), "9.11.4")
            self.assertFalse(os.path.exists(old_p))
            self.assertFalse(os.path.exists(staged_p))
            self.assertFalse(os.path.exists(helper_p))
            self.assertTrue(os.path.exists(new_p))
            self.assertIsNone(load_pending_update(clean_dir))

            # 5. consume_last_update_result captures UAC cancellation and keeps staged file retryable
            fail_dir = os.path.join(tmp, "uac_cancel_dir")
            os.makedirs(fail_dir, exist_ok=True)
            staged_setup = os.path.join(fail_dir, "TileSetMapMaker-9.11.4-Windows-x86_64-Setup.exe")
            with open(staged_setup, "wb") as f:
                f.write(b"MZ-setup")
            save_pending_update(
                {
                    "status": "installing",
                    "target_version": "9.11.4",
                    "staged_file": staged_setup,
                    "variant": "windows_installed",
                },
                fail_dir,
            )
            with open(get_update_result_path(fail_dir), "w", encoding="utf-8") as f:
                json.dump(
                    {
                        "variant": "windows_installed",
                        "status": "uac_cancelled",
                        "exit_code": 1223,
                        "error_detail": "UAC cancelled",
                        "target_version": "9.11.4",
                    },
                    f,
                )
            consumed = consume_last_update_result("9.11.3", fail_dir)
            self.assertIsNotNone(consumed)
            self.assertEqual(consumed["status"], "uac_cancelled")
            pending_after = load_pending_update(fail_dir)
            self.assertEqual(pending_after["status"], "staged")
            self.assertTrue(os.path.isfile(staged_setup))


class TestAutoUpdaterEndToEnd(unittest.TestCase):
    def setUp(self) -> None:
        self.app = _ensure_qapp()
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg_dir = os.path.join(self.tmp.name, "cfg")
        self.upd_dir = os.path.join(self.tmp.name, "updates")
        os.makedirs(self.cfg_dir, exist_ok=True)
        os.makedirs(self.upd_dir, exist_ok=True)
        self.config = ConfigManager(config_path=os.path.join(self.cfg_dir, "config.json"))

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _build_signed_release_routes(
        self,
        *,
        version: str,
        payload_bytes: bytes,
        seed: bytes,
        tamper_manifest: bool = False,
        tamper_sha: bool = False,
        omit_sig: bool = False,
    ) -> tuple[Dict[str, bytes], str]:
        asset_name = f"TileSetMapMaker-{version}-Linux-x86_64.AppImage"
        sha = hashlib.sha256(payload_bytes).hexdigest()
        if tamper_sha:
            sha = "0" * 64
        manifest = {
            "schema_version": 1,
            "version": version,
            "tag": f"v{version}",
            "artifacts": {
                asset_name: {"sha256": sha, "size": len(payload_bytes)},
            },
        }
        manifest_bytes = json.dumps(manifest, sort_keys=True).encode("utf-8")
        sig_hex = ed25519_sign(seed, manifest_bytes).hex().encode("ascii")
        if tamper_manifest:
            manifest_bytes = manifest_bytes + b" "

        routes: Dict[str, bytes] = {
            f"/download/{asset_name}": payload_bytes,
            "/download/SHA256SUMS.txt": f"{sha}  {asset_name}\n".encode("utf-8"),
            "/download/update-manifest.json": manifest_bytes,
        }
        if not omit_sig:
            routes["/download/update-manifest.json.sig"] = sig_hex
        return routes, asset_name

    def test_e2e_check_resume_download_verify_apply_rollback_and_confirm(self) -> None:
        seed, pub = ed25519_generate_keypair()
        v1_bin = os.path.join(self.tmp.name, "TileSetMapMaker.AppImage")
        v1_script = b"#!/bin/sh\necho TileSetMapMaker-9.7.0\n"
        with open(v1_bin, "wb") as f:
            f.write(v1_script)
        os.chmod(v1_bin, 0o755)

        v2_script = b"#!/bin/sh\necho TileSetMapMaker-9.7.1\n" + (b"# padding\n" * 400)
        routes, asset_name = self._build_signed_release_routes(
            version="9.7.1", payload_bytes=v2_script, seed=seed
        )

        # Pre-seed partial download in staging/ to verify HTTP Range resume
        staging_dir = os.path.join(self.upd_dir, "staging")
        os.makedirs(staging_dir, exist_ok=True)
        part_path = os.path.join(staging_dir, f"{asset_name}.part")
        with open(part_path, "wb") as f:
            f.write(v2_script[:512])

        with _RangeHTTPServer(routes) as srv:
            api_payload = [
                {
                    "tag_name": "v9.7.1",
                    "prerelease": False,
                    "draft": False,
                    "published_at": "2026-12-14T12:00:00Z",
                    "body": "## English\n- Auto-update verified\n\n## Polski\n- Automatyczna aktualizacja",
                    "assets": [
                        {
                            "name": asset_name,
                            "browser_download_url": f"{srv.base_url}/download/{asset_name}",
                            "size": len(v2_script),
                        },
                        {
                            "name": "SHA256SUMS.txt",
                            "browser_download_url": f"{srv.base_url}/download/SHA256SUMS.txt",
                            "size": len(routes["/download/SHA256SUMS.txt"]),
                        },
                        {
                            "name": "update-manifest.json",
                            "browser_download_url": f"{srv.base_url}/download/update-manifest.json",
                            "size": len(routes["/download/update-manifest.json"]),
                        },
                        {
                            "name": "update-manifest.json.sig",
                            "browser_download_url": f"{srv.base_url}/download/update-manifest.json.sig",
                            "size": len(routes["/download/update-manifest.json.sig"]),
                        },
                    ],
                }
            ]
            routes["/api/releases"] = json.dumps(api_payload).encode("utf-8")

            self.config.set_app_setting("update_mode", MODE_NOTIFY_ONLY)
            mgr = UpdateManager(
                self.config,
                api_url=f"{srv.base_url}/api/releases",
                current_version="9.7.0",
                public_key_hex=pub.hex(),
                updates_dir=self.upd_dir,
                allow_localhost=True,
            )
            mgr.distribution = DistributionInfo(
                kind="appimage",
                executable_path=v1_bin,
                writable=True,
            )

            seen_available = []
            seen_ready = []
            seen_errors = []
            mgr.update_available.connect(lambda rel, art: seen_available.append((rel, art)))
            mgr.download_ready.connect(lambda p: seen_ready.append(p))
            mgr.error_occurred.connect(lambda e: seen_errors.append(e))

            mgr.check_for_updates(user_initiated=True)
            self.assertTrue(_pump_until(lambda: bool(seen_available) or bool(seen_errors)))
            self.assertEqual(seen_errors, [])
            self.assertEqual(seen_available[0][0].version, "9.7.1")

            mgr.start_download()
            self.assertTrue(_pump_until(lambda: bool(seen_ready) or bool(seen_errors)))
            self.assertEqual(seen_errors, [])
            self.assertGreaterEqual(srv.range_requests_seen, 1)
            staged_path = seen_ready[0]
            self.assertTrue(os.path.isfile(staged_path))

            # Apply atomic Linux AppImage versioned update (9.7.0 -> 9.7.1 filename)
            ok, err = mgr.install_now(relaunch=False)
            self.assertTrue(ok, err)
            v2_bin = os.path.join(os.path.dirname(v1_bin), asset_name)
            self.assertTrue(os.path.isfile(v2_bin))
            out_v2 = subprocess.check_output([v2_bin], text=True).strip()
            self.assertEqual(out_v2, "TileSetMapMaker-9.7.1")
            # Previous versioned binary stays intact until confirm_healthy_startup
            self.assertTrue(os.path.isfile(v1_bin))

            # Verify rollback removes v2_bin and keeps v1_bin runnable
            rb_ok, rb_err = rollback_update(v2_bin, v1_bin)
            self.assertTrue(rb_ok, rb_err)
            self.assertFalse(os.path.exists(v2_bin))
            out_v1 = subprocess.check_output([v1_bin], text=True).strip()
            self.assertEqual(out_v1, "TileSetMapMaker-9.7.0")

            # Re-apply and verify healthy startup prunes backup
            staged_copy = os.path.join(self.upd_dir, "reapply.AppImage")
            with open(staged_copy, "wb") as f:
                f.write(v2_script)
            ok2, bak2, err2 = apply_appimage_update(staged_copy, v1_bin)
            self.assertTrue(ok2, err2)
            self.assertTrue(os.path.isfile(bak2))
            from tileset_map_maker.core.updater.installer import save_pending_update
            save_pending_update(
                {
                    "status": "applied",
                    "target_version": "9.7.1",
                    "target_path": v1_bin,
                    "backup_path": bak2,
                },
                self.upd_dir,
            )
            self.assertEqual(confirm_healthy_startup("9.7.1", self.upd_dir), "9.7.1")
            self.assertFalse(os.path.exists(bak2))

            mgr.shutdown()

    def test_security_rejections_bad_signature_missing_sig_bad_sha_and_rate_limit(self) -> None:
        seed, pub = ed25519_generate_keypair()
        payload = b"fake-binary-content"

        # 1. Tampered manifest signature rejected
        routes, asset_name = self._build_signed_release_routes(
            version="9.7.1", payload_bytes=payload, seed=seed, tamper_manifest=True
        )
        ok, _manifest, err = verify_signed_manifest(
            routes["/download/update-manifest.json"],
            routes["/download/update-manifest.json.sig"],
            pub.hex(),
        )
        self.assertFalse(ok)
        self.assertIn("signature", err.lower())

        # 2. Missing signature rejected in full download flow
        routes_nosig, asset_name = self._build_signed_release_routes(
            version="9.7.1", payload_bytes=payload, seed=seed, omit_sig=True
        )
        with _RangeHTTPServer(routes_nosig) as srv:
            routes_nosig["/api/releases"] = json.dumps(
                [
                    {
                        "tag_name": "v9.7.1",
                        "prerelease": False,
                        "draft": False,
                        "assets": [
                            {
                                "name": asset_name,
                                "browser_download_url": f"{srv.base_url}/download/{asset_name}",
                                "size": len(payload),
                            },
                            {
                                "name": "update-manifest.json",
                                "browser_download_url": f"{srv.base_url}/download/update-manifest.json",
                                "size": len(routes_nosig["/download/update-manifest.json"]),
                            },
                        ],
                    }
                ]
            ).encode("utf-8")

            self.config.set_app_setting("update_mode", MODE_NOTIFY_ONLY)
            mgr = UpdateManager(
                self.config,
                api_url=f"{srv.base_url}/api/releases",
                current_version="9.7.0",
                public_key_hex=pub.hex(),
                updates_dir=self.upd_dir,
                allow_localhost=True,
            )
            errors = []
            mgr.error_occurred.connect(errors.append)
            mgr.check_for_updates(user_initiated=True)
            self.assertTrue(_pump_until(lambda: mgr.latest_release is not None))
            mgr.start_download()
            self.assertTrue(_pump_until(lambda: bool(errors)))
            self.assertIsNone(mgr.staged_file_path)
            mgr.shutdown()

        # 3. GitHub API 403 rate-limit handled gracefully
        with _RangeHTTPServer({}, status_overrides={"/api/releases": 403}) as srv:
            mgr_rl = UpdateManager(
                self.config,
                api_url=f"{srv.base_url}/api/releases",
                current_version="9.7.0",
                public_key_hex=pub.hex(),
                updates_dir=self.upd_dir,
                allow_localhost=True,
            )
            errors_rl = []
            mgr_rl.error_occurred.connect(errors_rl.append)
            mgr_rl.check_for_updates(user_initiated=True)
            self.assertTrue(_pump_until(lambda: bool(errors_rl)))
            self.assertEqual(errors_rl[0], tr("updater.err_rate_limit"))
            mgr_rl.shutdown()

    def test_readonly_target_dir_refuses_without_sudo(self) -> None:
        ro_dir = os.path.join(self.tmp.name, "readonly_dir")
        os.makedirs(ro_dir, exist_ok=True)
        target = os.path.join(ro_dir, "TileSetMapMaker.AppImage")
        staged = os.path.join(self.upd_dir, "staged.AppImage")
        with open(target, "wb") as f:
            f.write(b"v1")
        with open(staged, "wb") as f:
            f.write(b"v2")
        os.chmod(ro_dir, stat.S_IRUSR | stat.S_IXUSR)
        try:
            ok, _bak, err = apply_appimage_update(staged, target)
            # Skip assertion only if running as root (UID 0 bypasses DAC mode bits)
            if os.geteuid() != 0:
                self.assertFalse(ok)
                self.assertTrue(bool(err))
        finally:
            os.chmod(ro_dir, 0o755)

    def test_ui_dialogs_bilingual_and_preferences_persistence(self) -> None:
        loc = get_localization()
        loc.set_language("en")
        mgr = UpdateManager(
            self.config,
            current_version="9.7.0",
            updates_dir=self.upd_dir,
            allow_localhost=True,
        )
        dlg = UpdateDialog(mgr)
        self.assertEqual(dlg.windowTitle(), tr("updater.dialog_title"))
        loc.set_language("pl")
        QCoreApplication.processEvents()
        self.assertEqual(dlg.windowTitle(), tr("updater.dialog_title"))
        dlg.close()

        prefs = PreferencesDialog(config_manager=self.config)
        self.assertEqual(prefs.tab_widget.count(), 9)
        self.assertEqual(prefs.tab_widget.tabText(5), tr("tab.updates"))
        idx = prefs.combo_update_mode.findData(MODE_AUTO_DOWNLOAD_ASK)
        self.assertGreaterEqual(idx, 0)
        prefs.combo_update_mode.setCurrentIndex(idx)
        prefs.chk_update_prereleases.setChecked(True)
        prefs._save_and_accept()
        self.assertEqual(self.config.get_app_setting("update_mode"), MODE_AUTO_DOWNLOAD_ASK)
        self.assertTrue(self.config.get_app_setting("update_include_prereleases"))

        loc.set_language("en")
        mgr.shutdown()

    def test_unsaved_project_cancel_aborts_restart_update(self) -> None:
        from tileset_map_maker.ui.main_window import MainWindow

        win = MainWindow(config_manager=self.config)
        win.show()
        QCoreApplication.processEvents()
        win.project.is_modified = True
        with patch.object(
            QMessageBox, "question", return_value=QMessageBox.StandardButton.Cancel
        ):
            win._request_restart_and_update()
            QCoreApplication.processEvents()
        self.assertFalse(win._pending_restart_update)
        self.assertTrue(win.isVisible())
        win.project.is_modified = False
        win.close()

    def test_auto_download_toast_reuse_staged_and_markdown_rendering(self) -> None:
        from PyQt6.QtCore import Qt
        from PyQt6.QtWidgets import QTextBrowser, QWidget
        from tileset_map_maker.ui.widgets.update_toast import UpdateToastWidget

        seed, pub = ed25519_generate_keypair()
        v2_bytes = b"#!/bin/sh\necho 9.8.0\n" + (b"# data\n" * 300)
        routes, asset_name = self._build_signed_release_routes(
            version="9.8.0", payload_bytes=v2_bytes, seed=seed
        )
        with _RangeHTTPServer(routes) as srv:
            routes["/api/releases"] = json.dumps(
                [
                    {
                        "tag_name": "v9.8.0",
                        "prerelease": False,
                        "draft": False,
                        "published_at": "2026-12-14T15:00:00Z",
                        "body": "## English\n### Added\n- **Toast notifications** with `progress` bar\n\n## Polski\n### Dodano\n- **Powiadomienia** z paskiem `postępu`",
                        "assets": [
                            {
                                "name": asset_name,
                                "browser_download_url": f"{srv.base_url}/download/{asset_name}",
                                "size": len(v2_bytes),
                            },
                            {
                                "name": "update-manifest.json",
                                "browser_download_url": f"{srv.base_url}/download/update-manifest.json",
                                "size": len(routes["/download/update-manifest.json"]),
                            },
                            {
                                "name": "update-manifest.json.sig",
                                "browser_download_url": f"{srv.base_url}/download/update-manifest.json.sig",
                                "size": len(routes["/download/update-manifest.json.sig"]),
                            },
                        ],
                    }
                ]
            ).encode("utf-8")

            host = QWidget()
            host.resize(900, 650)
            host.show()
            self.config.set_app_setting("update_mode", MODE_AUTO_NEXT_LAUNCH)
            mgr = UpdateManager(
                self.config,
                api_url=f"{srv.base_url}/api/releases",
                current_version="9.7.6",
                public_key_hex=pub.hex(),
                updates_dir=self.upd_dir,
                allow_localhost=True,
            )
            toast = UpdateToastWidget(mgr, parent=host)
            self.assertEqual(toast.focusPolicy(), Qt.FocusPolicy.NoFocus)
            self.assertTrue(toast.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating))

            seen_states = []
            mgr.state_changed.connect(seen_states.append)

            # 1. Background check in auto_install_next_launch MUST auto-start download & reach ready!
            mgr.check_for_updates(user_initiated=False)
            self.assertTrue(_pump_until(lambda: mgr.state == "ready", timeout_ms=8000))
            self.assertIn("downloading", seen_states)
            self.assertIn("verifying", seen_states)
            self.assertTrue(toast.isVisible())
            self.assertEqual(toast._mode_state, "ready")

            # 2. Markdown rendering in UpdateDialog (safe QTextBrowser, formatted HTML, no raw ##)
            get_localization().set_language("en")
            dlg = UpdateDialog(mgr)
            self.assertIsInstance(dlg.txt_notes, QTextBrowser)
            self.assertFalse(dlg.txt_notes.openExternalLinks())
            html = dlg.txt_notes.toHtml()
            self.assertIn("Toast notifications", html)
            self.assertIn("monospace", html)
            self.assertNotIn("## English", dlg.txt_notes.toPlainText())
            dlg.close()

            # 3. Closing toast during download hides toast ONLY without cancelling
            toast._mode_state = "downloading"
            mgr.state = "downloading"
            toast._on_close_clicked()
            self.assertFalse(toast.isVisible())
            self.assertTrue(toast._user_closed_during_download)
            mgr.state = "ready"

            # 4. Re-checking the same already-staged version MUST reuse staged file (no re-download!)
            seen_states.clear()
            mgr.check_for_updates(user_initiated=False)
            self.assertTrue(_pump_until(lambda: mgr.state == "ready", timeout_ms=5000))
            self.assertNotIn("downloading", seen_states)

            # 5. Notify-only mode shows available toast with Download button; Later suppresses repeat
            mgr.set_update_mode(MODE_NOTIFY_ONLY)
            mgr.staged_file_path = None
            from tileset_map_maker.core.updater.installer import clear_pending_update
            clear_pending_update(self.upd_dir)
            toast.setVisible(False)
            toast._mode_state = "hidden"
            mgr.check_for_updates(user_initiated=False)
            self.assertTrue(_pump_until(lambda: mgr.state == "available", timeout_ms=5000))
            self.assertTrue(toast.isVisible())
            self.assertEqual(toast._mode_state, "available")
            toast._on_later_clicked()
            self.assertFalse(toast.isVisible())
            # Same version should not nag again in this session
            toast._on_update_available(mgr.latest_release, mgr.latest_artifact)
            self.assertFalse(toast.isVisible())

            mgr.shutdown()
            host.close()

    def test_manifest_script_signing_verification_and_failure_guards(self) -> None:
        import subprocess
        import sys
        from tileset_map_maker.core.updater.ed25519 import generate_keypair
        from tileset_map_maker.core.updater.manifest import (
            UpdateArtifact,
            UpdateRelease,
            diagnose_artifact_compatibility,
            verify_signed_manifest,
        )

        art_dir = os.path.join(self.tmp.name, "ci_artifacts")
        os.makedirs(art_dir, exist_ok=True)
        win_path = os.path.join(art_dir, "TileSetMapMaker-9.10.1-Windows-x86_64.exe")
        lin_path = os.path.join(art_dir, "TileSetMapMaker-9.10.1-Linux-x86_64.AppImage")
        with open(win_path, "wb") as f:
            f.write(b"MZ-dummy-windows-exe-payload")
        with open(lin_path, "wb") as f:
            f.write(b"ELF-dummy-linux-appimage-payload")

        script = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "scripts", "generate_update_manifest.py")
        )
        seed, pub = generate_keypair()

        # 1. --require-signature MUST fail when UPDATE_SIGNING_PRIVATE_KEY is unset
        env_no_key = {k: v for k, v in os.environ.items() if k != "UPDATE_SIGNING_PRIVATE_KEY"}
        r_fail = subprocess.run(
            [
                sys.executable, script,
                "--version", "9.10.1", "--tag", "v9.10.1",
                "--artifacts-dir", art_dir,
                "--require-platforms", "windows,linux",
                "--require-signature",
            ],
            env=env_no_key,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(r_fail.returncode, 0)

        # 2. Valid private key + matching public key generates manifest + .sig and passes --verify
        env_with_key = dict(env_no_key, UPDATE_SIGNING_PRIVATE_KEY=seed.hex())
        r_ok = subprocess.run(
            [
                sys.executable, script,
                "--version", "9.10.1", "--tag", "v9.10.1",
                "--artifacts-dir", art_dir,
                "--require-platforms", "windows,linux",
                "--require-signature",
                "--public-key", pub.hex(),
                "--verify",
            ],
            env=env_with_key,
            capture_output=True,
            text=True,
        )
        self.assertEqual(r_ok.returncode, 0, msg=r_ok.stderr)
        with open(os.path.join(art_dir, "update-manifest.json"), "rb") as f:
            man_bytes = f.read()
        with open(os.path.join(art_dir, "update-manifest.json.sig"), "rb") as f:
            sig_bytes = f.read()
        ok, parsed, err = verify_signed_manifest(
            man_bytes, sig_bytes, public_key_hex=pub.hex(), expected_version="9.10.1"
        )
        self.assertTrue(ok, msg=err)
        self.assertEqual(len(parsed["artifacts"]), 2)

        # 3. Wrong public key MUST fail verification
        _, other_pub = generate_keypair()
        ok_wrong, _, _ = verify_signed_manifest(
            man_bytes, sig_bytes, public_key_hex=other_pub.hex(), expected_version="9.10.1"
        )
        self.assertFalse(ok_wrong)

        # 4. --require-platforms fails if Windows binary is missing
        os.remove(win_path)
        r_missing_win = subprocess.run(
            [
                sys.executable, script,
                "--version", "9.10.1", "--tag", "v9.10.1",
                "--artifacts-dir", art_dir,
                "--require-platforms", "windows,linux",
                "--require-signature",
            ],
            env=env_with_key,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(r_missing_win.returncode, 0)

        # 5. diagnose_artifact_compatibility distinguishes missing OS vs incompatible arch
        rel = UpdateRelease(
            version="9.10.1",
            tag_name="v9.10.1",
            published_at="2026-12-14T12:00:00Z",
            prerelease=False,
            draft=False,
            html_url="https://github.com/Atom-66/TileSetMapMaker/releases/tag/v9.10.1",
            body_markdown="",
            artifacts=(
                UpdateArtifact(
                    filename="TileSetMapMaker-9.10.1-Linux-x86_64.AppImage",
                    url="https://github.com/Atom-66/TileSetMapMaker/releases/download/v9.10.1/TileSetMapMaker-9.10.1-Linux-x86_64.AppImage",
                    size_bytes=1024,
                    os_name="linux",
                    arch="x86_64",
                    pkg_type="appimage",
                ),
            ),
        )
        self.assertEqual(diagnose_artifact_compatibility(rel, "linux", "x86_64")[0], "ok")
        self.assertEqual(diagnose_artifact_compatibility(rel, "linux", "arm64")[0], "incompatible_arch")
        self.assertEqual(diagnose_artifact_compatibility(rel, "windows", "x86_64")[0], "no_package_os")

    def test_distinct_missing_manifest_vs_missing_sig_manual_fallback_and_retry(self) -> None:
        from PyQt6.QtWidgets import QMainWindow
        from tileset_map_maker.ui.widgets.update_toast import UpdateToastWidget
        from tileset_map_maker.core.localization import tr
        from tileset_map_maker.core.updater.ed25519 import generate_keypair, sign_ed25519

        seed, pub = generate_keypair()
        asset_name = "TileSetMapMaker-9.10.1-Linux-x86_64.AppImage"
        payload = b"#!/bin/sh\necho ok\n" * 64
        sha = hashlib.sha256(payload).hexdigest()
        manifest_bytes = json.dumps(
            {
                "schema_version": 1,
                "version": "9.10.1",
                "artifacts": {asset_name: {"sha256": sha, "size": len(payload)}},
            }
        ).encode("utf-8")
        sig_bytes = sign_ed25519(seed, manifest_bytes).hex().encode("utf-8")

        routes = {
            f"/dl/{asset_name}": payload,
            "/dl/update-manifest.json": manifest_bytes,
            "/dl/update-manifest.json.sig": sig_bytes,
        }

        with _RangeHTTPServer(routes) as srv:
            def _set_assets(asset_list):
                routes["/releases"] = json.dumps(
                    [
                        {
                            "tag_name": "v9.10.1",
                            "draft": False,
                            "prerelease": False,
                            "published_at": "2026-12-14T12:00:00Z",
                            "html_url": "https://github.com/Atom-66/TileSetMapMaker/releases/tag/v9.10.1",
                            "body": "Release notes",
                            "assets": asset_list,
                        }
                    ]
                ).encode("utf-8")

            # Case A: Release has update-manifest.json, but MISSING update-manifest.json.sig
            _set_assets(
                [
                    {"name": asset_name, "browser_download_url": f"{srv.base_url}/dl/{asset_name}", "size": len(payload)},
                    {"name": "update-manifest.json", "browser_download_url": f"{srv.base_url}/dl/update-manifest.json", "size": len(manifest_bytes)},
                ]
            )

            mgr = UpdateManager(
                config_manager=self.config,
                current_version="9.10.0",
                api_url=f"{srv.base_url}/releases",
                public_key_hex=pub.hex(),
                updates_dir=self.upd_dir,
                allow_localhost=True,
            )
            mgr.distribution = DistributionInfo("appimage", os.path.join(self.tmp.name, "fake.AppImage"), True)
            host = QMainWindow()
            host.resize(800, 500)
            toast = UpdateToastWidget(mgr, parent=host)
            dlg = UpdateDialog(mgr, parent=host)

            errors = []
            mgr.error_occurred.connect(errors.append)

            mgr.check_for_updates(user_initiated=True)
            self.assertTrue(_pump_until(lambda: mgr.state == "available", timeout_ms=5000))
            mgr.start_download()
            self.assertTrue(_pump_until(lambda: mgr.state == "error", timeout_ms=5000))
            self.assertEqual(errors[-1], tr("updater.err_missing_sig_file"))
            self.assertEqual(
                mgr.get_safe_release_url(),
                "https://github.com/Atom-66/TileSetMapMaker/releases/tag/v9.10.1",
            )
            self.assertTrue(dlg.btn_open_release.isVisibleTo(dlg))
            self.assertTrue(toast.btn_secondary.isVisibleTo(toast))

            # Case B: Missing manifest entirely -> distinct updater.err_missing_manifest
            _set_assets(
                [
                    {"name": asset_name, "browser_download_url": f"{srv.base_url}/dl/{asset_name}", "size": len(payload)},
                ]
            )
            mgr.check_for_updates(user_initiated=True)
            self.assertTrue(_pump_until(lambda: mgr.state == "available", timeout_ms=5000))
            mgr.start_download()
            self.assertTrue(_pump_until(lambda: mgr.state == "error", timeout_ms=5000))
            self.assertEqual(errors[-1], tr("updater.err_missing_manifest"))

            # Case C: Fix release with signed manifest -> Retry succeeds!
            _set_assets(
                [
                    {"name": asset_name, "browser_download_url": f"{srv.base_url}/dl/{asset_name}", "size": len(payload)},
                    {"name": "update-manifest.json", "browser_download_url": f"{srv.base_url}/dl/update-manifest.json", "size": len(manifest_bytes)},
                    {"name": "update-manifest.json.sig", "browser_download_url": f"{srv.base_url}/dl/update-manifest.json.sig", "size": len(sig_bytes)},
                ]
            )
            mgr.check_for_updates(user_initiated=True)
            self.assertTrue(_pump_until(lambda: mgr.state == "available", timeout_ms=5000))
            mgr.start_download()
            self.assertTrue(_pump_until(lambda: mgr.state == "ready", timeout_ms=8000))
            self.assertTrue(os.path.isfile(mgr.staged_file_path))

            dlg.close()
            host.close()
            mgr.shutdown()

    def test_versioned_filename_sync_desktop_symlink_polish_path_rollback_and_windows(self) -> None:
        import stat
        from tileset_map_maker.core.updater.installer import (
            apply_appimage_update,
            confirm_healthy_startup,
            create_windows_update_script,
            resolve_update_target_path,
            rollback_update,
            save_pending_update,
        )

        # 1. Directory with spaces & Polish characters
        app_dir = os.path.join(self.tmp.name, "Moje Aplikacje Żółć")
        desktop_dir = os.path.join(self.tmp.name, "desktop_entries")
        os.makedirs(app_dir, exist_ok=True)
        os.makedirs(desktop_dir, exist_ok=True)

        old_app = os.path.join(app_dir, "TileSetMapMaker-9.10.1-Linux-x86_64.AppImage")
        with open(old_app, "wb") as f:
            f.write(b"OLD_9_10_1_PAYLOAD")
        os.chmod(old_app, 0o755)

        # Symlink pointing to old version + TileSet .desktop + unrelated .desktop
        stable_link = os.path.join(app_dir, "TileSetMapMaker-current.AppImage")
        os.symlink(old_app, stable_link)
        tmm_desktop = os.path.join(desktop_dir, "tileset-map-maker.desktop")
        other_desktop = os.path.join(desktop_dir, "other-app.desktop")
        with open(tmm_desktop, "w", encoding="utf-8") as f:
            f.write(f"[Desktop Entry]\nName=TileSet Map Maker\nExec={old_app} %f\n")
        with open(other_desktop, "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\nName=Other\nExec=/usr/bin/other\n")

        staged_9104 = os.path.join(self.upd_dir, "TileSetMapMaker-9.10.4-Linux-x86_64.AppImage")
        with open(staged_9104, "wb") as f:
            f.write(b"NEW_9_10_4_PAYLOAD")

        # Resolve target filename -> TileSetMapMaker-9.10.4-Linux-x86_64.AppImage in same dir
        dest_9104 = resolve_update_target_path(stable_link, staged_9104, "appimage")
        self.assertEqual(dest_9104, os.path.join(app_dir, "TileSetMapMaker-9.10.4-Linux-x86_64.AppImage"))

        ok, bak, err = apply_appimage_update(
            staged_9104,
            stable_link,
            new_target_path=dest_9104,
            desktop_search_dirs=[desktop_dir],
        )
        self.assertTrue(ok, msg=err)
        self.assertEqual(bak, old_app)
        # New versioned file exists & is executable; old file STILL intact until healthy startup!
        self.assertTrue(os.path.isfile(dest_9104))
        self.assertTrue(bool(os.stat(dest_9104).st_mode & stat.S_IXUSR))
        self.assertTrue(os.path.isfile(old_app))
        # Symlink and TileSet .desktop updated; unrelated .desktop untouched
        self.assertEqual(os.path.realpath(stable_link), dest_9104)
        with open(tmm_desktop, encoding="utf-8") as f:
            self.assertIn(dest_9104, f.read())
        with open(other_desktop, encoding="utf-8") as f:
            self.assertEqual(f.read(), "[Desktop Entry]\nName=Other\nExec=/usr/bin/other\n")

        # Test rollback before healthy startup: removes 9.10.4 and restores .desktop to 9.10.1
        ok_rb, err_rb = rollback_update(dest_9104, bak, desktop_search_dirs=[desktop_dir])
        self.assertTrue(ok_rb, msg=err_rb)
        self.assertFalse(os.path.exists(dest_9104))
        self.assertTrue(os.path.isfile(old_app))
        with open(tmm_desktop, encoding="utf-8") as f:
            self.assertIn(old_app, f.read())

        # Re-apply 9.10.4, confirm healthy startup -> old 9.10.1 file is pruned!
        ok2, bak2, err2 = apply_appimage_update(
            staged_9104,
            old_app,
            new_target_path=dest_9104,
            desktop_search_dirs=[desktop_dir],
        )
        self.assertTrue(ok2, msg=err2)
        save_pending_update(
            {
                "status": "applied",
                "target_version": "9.10.4",
                "previous_version": "9.10.1",
                "backup_path": bak2,
                "previous_path": old_app,
                "target_path": dest_9104,
                "staged_file": staged_9104,
            },
            self.upd_dir,
        )
        self.assertEqual(confirm_healthy_startup("9.10.4", self.upd_dir), "9.10.4")
        self.assertFalse(os.path.exists(old_app))
        self.assertTrue(os.path.isfile(dest_9104))

        # 2. Second consecutive update 9.10.4 -> 9.10.6
        staged_9106 = os.path.join(self.upd_dir, "TileSetMapMaker-9.10.6-Linux-x86_64.AppImage")
        with open(staged_9106, "wb") as f:
            f.write(b"NEW_9_10_6_PAYLOAD")
        dest_9106 = resolve_update_target_path(dest_9104, staged_9106, "appimage")
        ok3, bak3, _ = apply_appimage_update(
            staged_9106, dest_9104, new_target_path=dest_9106, desktop_search_dirs=[desktop_dir]
        )
        self.assertTrue(ok3)
        save_pending_update(
            {
                "status": "applied",
                "target_version": "9.10.6",
                "previous_version": "9.10.4",
                "backup_path": bak3,
                "previous_path": dest_9104,
                "target_path": dest_9106,
            },
            self.upd_dir,
        )
        self.assertEqual(confirm_healthy_startup("9.10.6", self.upd_dir), "9.10.6")
        self.assertFalse(os.path.exists(dest_9104))
        self.assertTrue(os.path.isfile(dest_9106))

        # 3. Windows portable versioned EXE vs fixed-name installed EXE
        win_staged = os.path.join(self.upd_dir, "TileSetMapMaker-9.10.6-Windows-x86_64.exe")
        win_portable = os.path.join(app_dir, "TileSetMapMaker-9.10.1-Windows-x86_64.exe")
        win_fixed = os.path.join(app_dir, "TileSetMapMaker.exe")

        self.assertEqual(
            resolve_update_target_path(win_portable, win_staged, "windows_exe"),
            os.path.join(app_dir, "TileSetMapMaker-9.10.6-Windows-x86_64.exe"),
        )
        self.assertEqual(
            resolve_update_target_path(win_fixed, win_staged, "windows_exe"),
            win_fixed,
        )

        # Verify generated Windows script for portable EXE relaunches the NEW versioned filename
        win_dest = resolve_update_target_path(win_portable, win_staged, "windows_exe")
        cmd_path = create_windows_update_script(
            win_staged, win_portable, 12345, relaunch=True, script_dir=self.upd_dir, new_target_exe=win_dest
        )
        with open(cmd_path, encoding="utf-8") as f:
            cmd_text = f.read()
        self.assertIn(f'set "DEST={win_dest}"', cmd_text)
        self.assertIn(f'start "" "{win_dest}"', cmd_text)

        # 4. Configuration (including language) remains completely independent of executable filename
        self.config.update_app_settings({"language": "en", "brush_size": 4})
        reloaded_cfg = ConfigManager(config_path=self.config.config_path)
        self.assertEqual(reloaded_cfg.get_app_setting("language"), "en")
        self.assertEqual(reloaded_cfg.get_app_setting("brush_size"), 4)

    def test_distribution_variants_detection_matching_and_inno_setup(self) -> None:
        """Verify Windows Installed vs Portable vs Linux AppImage detection, strict matching,
        Inno Setup upgrade command generation, manifest --require-variants, and .iss integrity."""
        from pathlib import Path
        from tileset_map_maker.core.updater import (
            VARIANT_LINUX_APPIMAGE,
            VARIANT_WINDOWS_INSTALLED,
            VARIANT_WINDOWS_PORTABLE,
            build_windows_installer_command,
            classify_asset_filename,
            classify_asset_variant,
            create_windows_installer_helper_script,
            detect_distribution,
            diagnose_artifact_compatibility,
        )

        # 1. Distribution detection: windows_installed (marker & unins000.exe) vs windows_portable vs appimage vs source
        inst_dir = os.path.join(self.tmp.name, "win_installed")
        os.makedirs(inst_dir, exist_ok=True)
        inst_exe = os.path.join(inst_dir, "TileSetMapMaker.exe")
        with open(inst_exe, "wb") as f:
            f.write(b"MZ")
        with open(os.path.join(inst_dir, "distribution.json"), "w", encoding="utf-8") as f:
            json.dump({"variant": "windows_installed", "installer": "inno_setup"}, f)

        d_inst = detect_distribution(env={}, platform_name="win32", frozen=True, executable=inst_exe)
        self.assertEqual(d_inst.kind, "windows_installed")
        self.assertEqual(d_inst.variant, VARIANT_WINDOWS_INSTALLED)

        # Fallback heuristic via unins000.exe when distribution.json is absent
        inst_dir2 = os.path.join(self.tmp.name, "win_installed_unins")
        os.makedirs(inst_dir2, exist_ok=True)
        inst_exe2 = os.path.join(inst_dir2, "TileSetMapMaker.exe")
        with open(inst_exe2, "wb") as f:
            f.write(b"MZ")
        with open(os.path.join(inst_dir2, "unins000.exe"), "wb") as f:
            f.write(b"MZ")
        d_inst2 = detect_distribution(env={}, platform_name="win32", frozen=True, executable=inst_exe2)
        self.assertEqual(d_inst2.kind, "windows_installed")

        # Windows Portable (no marker, no unins000.exe)
        port_dir = os.path.join(self.tmp.name, "win_portable")
        os.makedirs(port_dir, exist_ok=True)
        port_exe = os.path.join(port_dir, "TileSetMapMaker-9.11.0-Windows-x86_64-Portable.exe")
        with open(port_exe, "wb") as f:
            f.write(b"MZ")
        d_port = detect_distribution(env={}, platform_name="win32", frozen=True, executable=port_exe)
        self.assertEqual(d_port.kind, "windows_portable")
        self.assertEqual(d_port.variant, VARIANT_WINDOWS_PORTABLE)

        # Linux AppImage & Source
        appimg = os.path.join(self.tmp.name, "TileSetMapMaker-9.11.0-Linux-x86_64.AppImage")
        d_lin = detect_distribution(env={"APPIMAGE": appimg}, platform_name="linux", frozen=True, executable="/usr/bin/python3")
        self.assertEqual(d_lin.kind, "appimage")
        self.assertEqual(d_lin.variant, VARIANT_LINUX_APPIMAGE)
        d_src = detect_distribution(env={}, platform_name="linux", frozen=False, executable="/usr/bin/python3")
        self.assertEqual(d_src.kind, "source")
        self.assertEqual(d_src.variant, "source")

        # 2. Asset classification & backward compatibility with legacy Windows EXE filename
        self.assertEqual(
            classify_asset_variant("TileSetMapMaker-9.11.0-Windows-x86_64-Portable.exe"),
            VARIANT_WINDOWS_PORTABLE,
        )
        self.assertEqual(
            classify_asset_variant("TileSetMapMaker-9.11.0-Windows-x86_64-Setup.exe"),
            VARIANT_WINDOWS_INSTALLED,
        )
        self.assertEqual(
            classify_asset_variant("TileSetMapMaker-9.10.6-Windows-x86_64.exe"),
            VARIANT_WINDOWS_PORTABLE,
        )
        self.assertEqual(
            classify_asset_variant("TileSetMapMaker-9.11.0-Linux-x86_64.AppImage"),
            VARIANT_LINUX_APPIMAGE,
        )
        self.assertEqual(
            classify_asset_filename("TileSetMapMaker-9.11.0-Windows-x86_64-Setup.exe"),
            ("windows", "x86_64", "installer"),
        )

        # 3. Strict cross-variant matching & rejection
        rel_all = parse_github_release(
            {
                "tag_name": "v9.11.0",
                "assets": [
                    {
                        "name": "TileSetMapMaker-9.11.0-Windows-x86_64-Portable.exe",
                        "browser_download_url": "https://github.com/Atom-66/TileSetMapMaker/releases/download/v9.11.0/TileSetMapMaker-9.11.0-Windows-x86_64-Portable.exe",
                        "size": 5000,
                    },
                    {
                        "name": "TileSetMapMaker-9.11.0-Windows-x86_64-Setup.exe",
                        "browser_download_url": "https://github.com/Atom-66/TileSetMapMaker/releases/download/v9.11.0/TileSetMapMaker-9.11.0-Windows-x86_64-Setup.exe",
                        "size": 6000,
                    },
                    {
                        "name": "TileSetMapMaker-9.11.0-Linux-x86_64.AppImage",
                        "browser_download_url": "https://github.com/Atom-66/TileSetMapMaker/releases/download/v9.11.0/TileSetMapMaker-9.11.0-Linux-x86_64.AppImage",
                        "size": 7000,
                    },
                ],
            }
        )
        self.assertIsNotNone(rel_all)
        art_port = select_compatible_artifact(rel_all, os_name="windows", arch="x86_64", variant=VARIANT_WINDOWS_PORTABLE)
        art_inst = select_compatible_artifact(rel_all, os_name="windows", arch="x86_64", variant=VARIANT_WINDOWS_INSTALLED)
        art_lin = select_compatible_artifact(rel_all, os_name="linux", arch="x86_64", variant=VARIANT_LINUX_APPIMAGE)
        self.assertTrue(art_port.filename.endswith("-Portable.exe"))
        self.assertTrue(art_inst.filename.endswith("-Setup.exe"))
        self.assertTrue(art_lin.filename.endswith(".AppImage"))

        # Release with ONLY Portable must NOT match Windows Installed!
        rel_portable_only = parse_github_release(
            {
                "tag_name": "v9.11.0",
                "assets": [
                    {
                        "name": "TileSetMapMaker-9.11.0-Windows-x86_64-Portable.exe",
                        "browser_download_url": "https://github.com/Atom-66/TileSetMapMaker/releases/download/v9.11.0/TileSetMapMaker-9.11.0-Windows-x86_64-Portable.exe",
                        "size": 5000,
                    }
                ],
            }
        )
        self.assertIsNone(
            select_compatible_artifact(rel_portable_only, os_name="windows", arch="x86_64", variant=VARIANT_WINDOWS_INSTALLED)
        )
        self.assertEqual(
            diagnose_artifact_compatibility(rel_portable_only, os_name="windows", arch="x86_64", variant=VARIANT_WINDOWS_INSTALLED)[0],
            "incompatible_variant",
        )

        # 4. Inno Setup upgrade command & helper script
        cmd = build_windows_installer_command(
            r"C:\Temp\TileSetMapMaker-9.11.0-Windows-x86_64-Setup.exe",
            install_dir=r"C:\Users\Test\AppData\Local\Programs\TileSet Map Maker",
            silent=True,
            relaunch=True,
        )
        self.assertIn("/VERYSILENT", cmd)
        self.assertIn("/SUPPRESSMSGBOXES", cmd)
        self.assertIn("/NORESTART", cmd)
        self.assertIn("/CLOSEAPPLICATIONS", cmd)
        self.assertIn("/NORESTARTAPPLICATIONS", cmd)
        self.assertIn(r"/DIR=C:\Users\Test\AppData\Local\Programs\TileSet Map Maker", cmd)

        helper_cmd = create_windows_installer_helper_script(
            r"C:\Temp\TileSetMapMaker-9.11.0-Windows-x86_64-Setup.exe",
            9876,
            install_dir=r"C:\Users\Test\AppData\Local\Programs\TileSet Map Maker",
            script_dir=self.upd_dir,
        )
        self.assertTrue(helper_cmd.endswith(".ps1"))
        with open(helper_cmd, "rb") as fb:
            self.assertTrue(fb.read(3) == b"\xef\xbb\xbf", "PowerShell helper must use UTF-8 BOM")
        with open(helper_cmd, encoding="utf-8-sig") as f:
            helper_text = f.read()
        self.assertIn("$AppPid = 9876", helper_text)
        self.assertIn("/VERYSILENT", helper_text)
        self.assertIn("/CURRENTUSER", helper_text)
        self.assertIn("TileSetMapMaker.exe", helper_text)

        # 5. Validate Inno Setup script (packaging/windows/TileSetMapMaker.iss)
        repo_root = Path(__file__).resolve().parents[1]
        iss_path = repo_root / "packaging" / "windows" / "TileSetMapMaker.iss"
        self.assertTrue(iss_path.is_file(), "Missing Inno Setup script packaging/windows/TileSetMapMaker.iss")
        iss_text = iss_path.read_text(encoding="utf-8")
        for expected in (
            "AppId={{7B6F5C42-8E1D-4A93-B2A5-3F19C8E4D601}}",
            "PrivilegesRequired=lowest",
            "PrivilegesRequiredOverridesAllowed=dialog commandline",
            "compiler:Default.isl",
            "compiler:Languages\\Polish.isl",
            'DestName: "{#MyAppExeName}"',
            'DestName: "distribution.json"',
            "CloseApplications=yes",
            "LicenseFile=",
            "{autoprograms}",
            "{autodesktop}",
        ):
            self.assertIn(expected, iss_text)
        # Uninstaller must never delete user appdata/config
        self.assertNotIn("[UninstallDelete]", iss_text)

        # 6. Manifest generation with all 3 variants + --require-variants guard
        import sys
        seed, pub = ed25519_generate_keypair()
        art_dir = os.path.join(self.tmp.name, "rel_3variants")
        os.makedirs(art_dir, exist_ok=True)
        for fname in (
            "TileSetMapMaker-9.11.0-Windows-x86_64-Portable.exe",
            "TileSetMapMaker-9.11.0-Windows-x86_64-Setup.exe",
            "TileSetMapMaker-9.11.0-Linux-x86_64.AppImage",
        ):
            with open(os.path.join(art_dir, fname), "wb") as f:
                f.write(fname.encode("utf-8") * 50)

        env = os.environ.copy()
        env["UPDATE_SIGNING_PRIVATE_KEY"] = seed.hex()
        gen_script = str(repo_root / "scripts" / "generate_update_manifest.py")
        res = subprocess.run(
            [
                sys.executable,
                gen_script,
                "--version",
                "9.11.0",
                "--tag",
                "v9.11.0",
                "--artifacts-dir",
                art_dir,
                "--require-platforms",
                "windows,linux",
                "--require-variants",
                "windows_portable,windows_installed,linux_appimage",
                "--require-signature",
                "--verify",
                "--public-key",
                pub.hex(),
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 0, f"Manifest generation failed: {res.stderr}")
        with open(os.path.join(art_dir, "update-manifest.json"), encoding="utf-8") as f:
            manifest_data = json.load(f)
        variants_in_manifest = {a["variant"] for a in manifest_data["artifacts"]}
        self.assertEqual(
            variants_in_manifest,
            {VARIANT_WINDOWS_PORTABLE, VARIANT_WINDOWS_INSTALLED, VARIANT_LINUX_APPIMAGE},
        )

        # Removing Setup.exe must fail --require-variants
        os.remove(os.path.join(art_dir, "TileSetMapMaker-9.11.0-Windows-x86_64-Setup.exe"))
        res_missing = subprocess.run(
            [
                sys.executable,
                gen_script,
                "--version",
                "9.11.0",
                "--tag",
                "v9.11.0",
                "--artifacts-dir",
                art_dir,
                "--require-variants",
                "windows_portable,windows_installed,linux_appimage",
            ],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(res_missing.returncode, 0)
        self.assertIn("windows_installed", res_missing.stderr)

        # 7. UI distribution indicator renders in AboutDialog, PreferencesDialog, UpdateDialog
        from tileset_map_maker.ui.dialogs.about_dialog import AboutDialog
        about = AboutDialog()
        self.assertIn(tr("dialog.about.distribution"), about.lbl_distribution.text())
        about.close()

    def test_windows_setup_and_portable_update_hardening(self) -> None:
        from pathlib import Path
        from tileset_map_maker.core.updater.installer import (
            DistributionInfo,
            build_windows_installer_command,
            confirm_healthy_startup,
            consume_last_update_result,
            create_windows_installer_helper_script,
            create_windows_portable_update_script,
            detect_distribution,
            get_update_result_path,
            is_windows_system_wide_install,
            load_pending_update,
            save_pending_update,
        )
        from tileset_map_maker.core.updater.manifest import UpdateRelease

        # 1. Setup + Portable coexistence even when placed in the same directory
        shared_dir = os.path.join(self.tmp.name, "win_coexist")
        os.makedirs(shared_dir, exist_ok=True)
        with open(os.path.join(shared_dir, "distribution.json"), "w", encoding="utf-8") as f:
            json.dump({"variant": "windows_installed", "executable": "TileSetMapMaker.exe"}, f)
        inst_exe = os.path.join(shared_dir, "TileSetMapMaker.exe")
        port_exe = os.path.join(shared_dir, "TileSetMapMaker-9.11.3-Windows-x86_64-Portable.exe")
        for p in (inst_exe, port_exe):
            with open(p, "wb") as f:
                f.write(b"MZ")

        d_inst = detect_distribution(env={}, platform_name="win32", frozen=True, executable=inst_exe)
        d_port = detect_distribution(env={}, platform_name="win32", frozen=True, executable=port_exe)
        self.assertEqual(d_inst.kind, "windows_installed")
        self.assertEqual(d_port.kind, "windows_portable")

        # 2. Per-user vs system-wide install scope detection
        win_env = {
            "LOCALAPPDATA": r"C:\Users\Łukasz Ąę\AppData\Local",
            "USERPROFILE": r"C:\Users\Łukasz Ąę",
            "ProgramFiles": r"C:\Program Files",
            "ProgramFiles(x86)": r"C:\Program Files (x86)",
        }
        self.assertFalse(
            is_windows_system_wide_install(
                r"C:\Users\Łukasz Ąę\AppData\Local\Programs\TileSet Map Maker", env=win_env
            )
        )
        self.assertTrue(
            is_windows_system_wide_install(r"C:\Program Files\TileSet Map Maker", env=win_env)
        )

        cmd_user = build_windows_installer_command(
            r"C:\Temp\Setup.exe",
            install_dir=r"C:\Users\Łukasz Ąę\AppData\Local\Programs\TileSet Map Maker",
            all_users=False,
            log_file=r"C:\Temp\inno.log",
        )
        self.assertIn("/CURRENTUSER", cmd_user)
        self.assertNotIn("/ALLUSERS", cmd_user)
        self.assertIn(r"/LOG=C:\Temp\inno.log", cmd_user)

        cmd_admin = build_windows_installer_command(
            r"C:\Temp\Setup.exe",
            install_dir=r"C:\Program Files\TileSet Map Maker",
            all_users=True,
        )
        self.assertIn("/ALLUSERS", cmd_admin)
        self.assertNotIn("/CURRENTUSER", cmd_admin)

        # 3. PowerShell helpers preserve Unicode/spaces, use UTF-8 BOM, exact PID wait, and result JSON
        unicode_dir = r"C:\Users\Łukasz Ąę\AppData\Local\Programs\TileSet Map Maker"
        setup_ps1 = create_windows_installer_helper_script(
            r"C:\Users\Łukasz Ąę\updates\TileSetMapMaker-9.11.4-Windows-x86_64-Setup.exe",
            4321,
            install_dir=unicode_dir,
            all_users=False,
            target_version="9.11.4",
            script_dir=self.upd_dir,
        )
        self.assertTrue(setup_ps1.endswith(".ps1"))
        with open(setup_ps1, "rb") as fb:
            self.assertEqual(fb.read(3), b"\xef\xbb\xbf")
        setup_text = Path(setup_ps1).read_text(encoding="utf-8-sig")
        self.assertIn("Łukasz Ąę", setup_text)
        self.assertIn("Wait-Process", setup_text)
        self.assertIn("Wait-FileUnlocked", setup_text)
        self.assertIn("uac_cancelled", setup_text)
        self.assertIn("1223", setup_text)
        self.assertNotIn("tasklist", setup_text)

        port_ps1 = create_windows_portable_update_script(
            r"C:\Users\Łukasz Ąę\updates\TileSetMapMaker-9.11.4-Windows-x86_64-Portable.exe",
            r"C:\Users\Łukasz Ąę\Portable\TileSetMapMaker-9.11.3-Windows-x86_64-Portable.exe",
            4321,
            new_target_exe=r"C:\Users\Łukasz Ąę\Portable\TileSetMapMaker-9.11.4-Windows-x86_64-Portable.exe",
            target_version="9.11.4",
            script_dir=self.upd_dir,
        )
        self.assertTrue(port_ps1.endswith(".ps1"))
        with open(port_ps1, "rb") as fb:
            self.assertEqual(fb.read(3), b"\xef\xbb\xbf")
        port_text = Path(port_ps1).read_text(encoding="utf-8-sig")
        self.assertIn("Łukasz Ąę", port_text)
        self.assertIn(".new.tmp", port_text)
        self.assertIn("Move-Item", port_text)
        self.assertIn("Wait-FileUnlocked", port_text)

        # 4. confirm_healthy_startup prunes previous versioned binary, staged file & helper script
        clean_dir = os.path.join(self.tmp.name, "healthy_prune")
        os.makedirs(clean_dir, exist_ok=True)
        old_p = os.path.join(clean_dir, "TileSetMapMaker-9.11.3-Windows-x86_64-Portable.exe")
        new_p = os.path.join(clean_dir, "TileSetMapMaker-9.11.4-Windows-x86_64-Portable.exe")
        staged_p = os.path.join(clean_dir, "staged.exe")
        helper_p = os.path.join(clean_dir, "apply_portable_update.ps1")
        for p in (old_p, new_p, staged_p, helper_p):
            with open(p, "wb") as f:
                f.write(b"MZ")
        save_pending_update(
            {
                "status": "installing",
                "target_version": "9.11.4",
                "previous_version": "9.11.3",
                "backup_path": old_p,
                "previous_path": old_p,
                "target_path": new_p,
                "staged_file": staged_p,
                "helper_script": helper_p,
            },
            clean_dir,
        )
        self.assertEqual(confirm_healthy_startup("9.11.4", clean_dir), "9.11.4")
        self.assertFalse(os.path.exists(old_p))
        self.assertFalse(os.path.exists(staged_p))
        self.assertFalse(os.path.exists(helper_p))
        self.assertTrue(os.path.exists(new_p))
        self.assertIsNone(load_pending_update(clean_dir))

        # 5. consume_last_update_result captures UAC cancellation and keeps staged file retryable
        fail_dir = os.path.join(self.tmp.name, "uac_cancel_dir")
        os.makedirs(fail_dir, exist_ok=True)
        staged_setup = os.path.join(fail_dir, "TileSetMapMaker-9.11.4-Windows-x86_64-Setup.exe")
        with open(staged_setup, "wb") as f:
            f.write(b"MZ-setup")
        save_pending_update(
            {
                "status": "installing",
                "target_version": "9.11.4",
                "staged_file": staged_setup,
                "variant": "windows_installed",
            },
            fail_dir,
        )
        with open(get_update_result_path(fail_dir), "w", encoding="utf-8") as f:
            json.dump(
                {
                    "variant": "windows_installed",
                    "status": "uac_cancelled",
                    "exit_code": 1223,
                    "error_detail": "UAC cancelled",
                    "target_version": "9.11.4",
                },
                f,
            )
        consumed = consume_last_update_result("9.11.3", fail_dir)
        self.assertIsNotNone(consumed)
        self.assertEqual(consumed["status"], "uac_cancelled")
        pending_after = load_pending_update(fail_dir)
        self.assertEqual(pending_after["status"], "staged")
        self.assertTrue(os.path.isfile(staged_setup))

        # 6. UpdateManager.install_now saves 'installing' and handles helper launch errors
        mgr = UpdateManager(self.config, current_version="9.11.3", updates_dir=fail_dir)
        mgr.distribution = DistributionInfo("windows_installed", inst_exe, True)
        mgr.latest_release = UpdateRelease(
            version="9.11.4",
            tag_name="v9.11.4",
            published_at="",
            prerelease=False,
            draft=False,
            html_url="",
            body_markdown="",
        )
        mgr.staged_file_path = staged_setup

        with patch(
            "tileset_map_maker.core.updater.manager.launch_windows_update_helper",
            return_value=(True, ""),
        ) as mock_launch:
            ok, err = mgr.install_now(relaunch=True)
            self.assertTrue(ok, err)
            self.assertTrue(mock_launch.called)
            st = load_pending_update(fail_dir)
            self.assertEqual(st["status"], "installing")

        with patch(
            "tileset_map_maker.core.updater.manager.launch_windows_update_helper",
            return_value=(False, "powershell not found"),
        ):
            ok_fail, err_fail = mgr.install_now(relaunch=True)
            self.assertFalse(ok_fail)
            self.assertIn("powershell not found", err_fail)
            self.assertEqual(load_pending_update(fail_dir)["status"], "staged")
        mgr.shutdown()


if __name__ == "__main__":
    unittest.main()
