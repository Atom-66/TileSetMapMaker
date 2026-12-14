# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Update manifest schema, GitHub Release parsing, artifact selection, and verification."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from .ed25519 import verify_ed25519
from .semver import SemVer

TRUSTED_REPO = "Atom-66/TileSetMapMaker"
GITHUB_API_RELEASES_URL = f"https://api.github.com/repos/{TRUSTED_REPO}/releases"
TRUSTED_DOWNLOAD_HOSTS = frozenset(
    {
        "github.com",
        "api.github.com",
        "objects.githubusercontent.com",
        "release-assets.githubusercontent.com",
        "github-releases.githubusercontent.com",
    }
)

# Ed25519 public key (64 hex chars) embedded at release time by the repository owner.
# Private signing key MUST NEVER be stored in this repository or in distributed builds.
# Generate a keypair with: python3 scripts/generate_update_manifest.py --keygen
UPDATE_PUBLIC_KEY_HEX = "71dcb9b1323b2fe7cccd0a5f547638dfc6f6c5063a827e9e97eb7fc6d96e7f86"

_SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_SOURCE_ARCHIVE_SUFFIXES = (".tar.gz", ".tar.xz", ".tar.bz2", ".zip", ".src.tar.gz")


@dataclass(frozen=True)
class UpdateArtifact:
    filename: str
    url: str
    size_bytes: int
    os_name: str  # "linux" | "windows"
    arch: str  # "x86_64" | "arm64"
    pkg_type: str  # "appimage" | "exe"
    sha256: str = ""


@dataclass(frozen=True)
class UpdateRelease:
    version: str
    tag_name: str
    published_at: str
    prerelease: bool
    draft: bool
    html_url: str
    body_markdown: str
    artifacts: Tuple[UpdateArtifact, ...] = ()
    checksums_url: str = ""
    manifest_url: str = ""
    manifest_sig_url: str = ""


def normalize_os_name(raw: Optional[str] = None) -> str:
    sys_name = (raw or platform.system()).strip().lower()
    if sys_name.startswith("win"):
        return "windows"
    if sys_name.startswith("linux"):
        return "linux"
    if sys_name.startswith("darwin") or sys_name.startswith("mac"):
        return "macos"
    return sys_name


def normalize_arch(raw: Optional[str] = None) -> str:
    m = (raw or platform.machine()).strip().lower()
    if m in ("x86_64", "amd64", "x64"):
        return "x86_64"
    if m in ("aarch64", "arm64"):
        return "arm64"
    if m in ("i386", "i686", "x86"):
        return "x86"
    return m


def is_safe_filename(name: str) -> bool:
    if not name or "/" in name or "\\" in name or ".." in name:
        return False
    return bool(_SAFE_FILENAME_RE.match(name))


def is_trusted_download_url(url: str, *, allow_localhost: bool = False) -> bool:
    """Validate URL scheme and host against trusted GitHub release endpoints."""
    try:
        parsed = urlparse(url)
    except Exception:
        return False
    host = (parsed.hostname or "").lower()
    if allow_localhost and host in ("127.0.0.1", "localhost") and parsed.scheme in ("http", "https"):
        return True
    if parsed.scheme != "https":
        return False
    return host in TRUSTED_DOWNLOAD_HOSTS


def classify_asset_filename(filename: str) -> Optional[Tuple[str, str, str]]:
    """Classify a release asset into (os_name, arch, pkg_type) or None if not an installable binary."""
    if not is_safe_filename(filename):
        return None
    low = filename.lower()
    if low.endswith(_SOURCE_ARCHIVE_SUFFIXES):
        return None

    arch = "x86_64"
    if "arm64" in low or "aarch64" in low:
        arch = "arm64"
    elif "x86_64" in low or "amd64" in low or "x64" in low:
        arch = "x86_64"
    elif "win32" in low or "i686" in low:
        arch = "x86"

    if low.endswith(".appimage"):
        return ("linux", arch, "appimage")
    if low.endswith(".exe"):
        return ("windows", arch, "exe")
    return None


def parse_github_release(payload: Dict[str, Any]) -> Optional[UpdateRelease]:
    """Parse a single GitHub Releases API JSON object into an UpdateRelease."""
    if not isinstance(payload, dict):
        return None
    tag = str(payload.get("tag_name") or "").strip()
    if not tag:
        return None
    try:
        parsed_ver = SemVer.parse(tag)
    except ValueError:
        return None

    draft = bool(payload.get("draft", False))
    prerelease = bool(payload.get("prerelease", False)) or parsed_ver.is_prerelease
    published_at = str(payload.get("published_at") or payload.get("created_at") or "")
    html_url = str(payload.get("html_url") or "")
    body = str(payload.get("body") or "")

    artifacts: List[UpdateArtifact] = []
    checksums_url = ""
    manifest_url = ""
    manifest_sig_url = ""

    for asset in payload.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "").strip()
        url = str(asset.get("browser_download_url") or "").strip()
        size = int(asset.get("size") or 0)
        if not name or not url:
            continue
        low = name.lower()
        if low == "sha256sums.txt":
            checksums_url = url
            continue
        if low == "update-manifest.json":
            manifest_url = url
            continue
        if low == "update-manifest.json.sig":
            manifest_sig_url = url
            continue
        classified = classify_asset_filename(name)
        if classified is not None:
            os_name, arch, pkg_type = classified
            artifacts.append(
                UpdateArtifact(
                    filename=name,
                    url=url,
                    size_bytes=max(0, size),
                    os_name=os_name,
                    arch=arch,
                    pkg_type=pkg_type,
                )
            )

    return UpdateRelease(
        version=str(parsed_ver),
        tag_name=tag,
        published_at=published_at,
        prerelease=prerelease,
        draft=draft,
        html_url=html_url,
        body_markdown=body,
        artifacts=tuple(artifacts),
        checksums_url=checksums_url,
        manifest_url=manifest_url,
        manifest_sig_url=manifest_sig_url,
    )


def select_latest_release(
    releases: List[UpdateRelease],
    current_version: str,
    *,
    include_prereleases: bool = False,
) -> Optional[UpdateRelease]:
    """Select the highest SemVer published release strictly newer than current_version."""
    curr = SemVer.parse(current_version)
    candidates: List[Tuple[SemVer, UpdateRelease]] = []
    for rel in releases:
        if rel.draft:
            continue
        if rel.prerelease and not include_prereleases:
            continue
        try:
            ver = SemVer.parse(rel.version)
        except ValueError:
            continue
        if ver > curr:
            candidates.append((ver, rel))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def select_compatible_artifact(
    release: UpdateRelease,
    os_name: Optional[str] = None,
    arch: Optional[str] = None,
) -> Optional[UpdateArtifact]:
    """Return the matching binary package for the current OS & CPU architecture, or None."""
    target_os = normalize_os_name(os_name)
    target_arch = normalize_arch(arch)
    for art in release.artifacts:
        if art.os_name == target_os and art.arch == target_arch:
            return art
    return None


def diagnose_artifact_compatibility(
    release: UpdateRelease,
    os_name: Optional[str] = None,
    arch: Optional[str] = None,
) -> Tuple[str, str, str]:
    """Return (status, norm_os, norm_arch) where status is 'ok', 'incompatible_arch', or 'no_package_os'."""
    target_os = normalize_os_name(os_name)
    target_arch = normalize_arch(arch)
    os_matches = [art for art in release.artifacts if art.os_name == target_os]
    if not os_matches:
        return ("no_package_os", target_os, target_arch)
    for art in os_matches:
        if art.arch == target_arch:
            return ("ok", target_os, target_arch)
    return ("incompatible_arch", target_os, target_arch)


def parse_sha256sums(text: str) -> Dict[str, str]:
    """Parse GNU sha256sum output (`<hex>  <filename>`) into {filename: sha256_lower}."""
    out: Dict[str, str] = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        digest, fname = parts[0].lower(), parts[1].strip().lstrip("*")
        if len(digest) == 64 and all(c in "0123456789abcdef" for c in digest) and is_safe_filename(fname):
            out[fname] = digest
    return out


def compute_file_sha256(file_path: str) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def verify_file_sha256(file_path: str, expected_sha256: str) -> bool:
    exp = (expected_sha256 or "").strip().lower()
    if len(exp) != 64 or not os.path.isfile(file_path):
        return False
    return compute_file_sha256(file_path) == exp


def verify_signed_manifest(
    manifest_bytes: bytes,
    signature_bytes: bytes,
    public_key_hex: Optional[str] = None,
    expected_version: Optional[str] = None,
) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """Cryptographically verify update-manifest.json with Ed25519 and parse it.

    Returns (ok, parsed_manifest_dict, error_code).
    Never silently skips verification when key or signature is missing/invalid.
    """
    pub_hex = (public_key_hex if public_key_hex is not None else UPDATE_PUBLIC_KEY_HEX).strip()
    if len(pub_hex) != 64:
        return False, None, "missing_public_key"
    try:
        pub_bytes = bytes.fromhex(pub_hex)
    except ValueError:
        return False, None, "invalid_public_key"

    sig_raw = signature_bytes.strip()
    if len(sig_raw) == 128:
        try:
            sig_bytes = bytes.fromhex(sig_raw.decode("ascii"))
        except (ValueError, UnicodeDecodeError):
            return False, None, "invalid_signature_format"
    elif len(signature_bytes) == 64:
        sig_bytes = signature_bytes
    else:
        return False, None, "invalid_signature_format"

    if not verify_ed25519(pub_bytes, manifest_bytes, sig_bytes):
        return False, None, "signature_mismatch"

    try:
        manifest = json.loads(manifest_bytes.decode("utf-8"))
    except Exception:
        return False, None, "invalid_manifest_json"
    if not isinstance(manifest, dict):
        return False, None, "invalid_manifest_json"

    if manifest.get("repository") and manifest.get("repository") != TRUSTED_REPO:
        return False, None, "untrusted_repository"

    if expected_version:
        try:
            if SemVer.parse(str(manifest.get("version", ""))) != SemVer.parse(expected_version):
                return False, None, "manifest_version_mismatch"
        except ValueError:
            return False, None, "manifest_version_mismatch"

    return True, manifest, ""


def extract_localized_release_notes(body_markdown: str, language: str = "en") -> str:
    """Extract the English or Polish section from bilingual GitHub Release notes."""
    text = (body_markdown or "").strip()
    if not text:
        return ""
    lang = (language or "en").lower()
    # Match headers produced by scripts/generate_release_notes.py (e.g. "## English" / "## Polski")
    en_match = re.search(r"(?im)^##\s+English\b.*$", text)
    pl_match = re.search(r"(?im)^##\s+Polski\b.*$", text)
    if en_match and pl_match:
        if lang.startswith("pl"):
            if pl_match.start() > en_match.start():
                return text[pl_match.end():].strip()
            return text[pl_match.end():en_match.start()].strip()
        if en_match.start() < pl_match.start():
            return text[en_match.end():pl_match.start()].strip()
        return text[en_match.end():].strip()
    return text
