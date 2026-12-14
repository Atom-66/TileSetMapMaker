# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Automatic update engine for TileSet Map Maker."""

from .ed25519 import generate_keypair, public_key_from_seed, sign_ed25519, verify_ed25519
from .manifest import (
    GITHUB_API_RELEASES_URL,
    TRUSTED_REPO,
    UPDATE_PUBLIC_KEY_HEX,
    VARIANT_LINUX_APPIMAGE,
    VARIANT_SOURCE,
    VARIANT_WINDOWS_INSTALLED,
    VARIANT_WINDOWS_PORTABLE,
    UpdateArtifact,
    UpdateRelease,
    classify_asset_filename,
    classify_asset_variant,
    compute_file_sha256,
    diagnose_artifact_compatibility,
    extract_localized_release_notes,
    is_trusted_download_url,
    normalize_distribution_variant,
    parse_github_release,
    parse_sha256sums,
    select_compatible_artifact,
    select_latest_release,
    verify_file_sha256,
    verify_signed_manifest,
)
from .semver import SemVer, is_newer_version

_LAZY_INSTALLER_EXPORTS = {
    "DistributionInfo",
    "UpdateLock",
    "apply_appimage_update",
    "build_windows_installer_command",
    "check_disk_space",
    "clear_update_result",
    "confirm_healthy_startup",
    "consume_last_update_result",
    "create_windows_installer_helper_script",
    "create_windows_portable_update_script",
    "create_windows_update_script",
    "detect_distribution",
    "get_update_result_path",
    "is_windows_system_wide_install",
    "launch_windows_update_helper",
    "load_update_result",
    "resolve_update_target_path",
    "rollback_update",
    "update_linux_desktop_entries",
}
_LAZY_MANAGER_EXPORTS = {
    "MODE_AUTO_DOWNLOAD_ASK",
    "MODE_AUTO_NEXT_LAUNCH",
    "MODE_MANUAL",
    "MODE_NOTIFY_ONLY",
    "VALID_UPDATE_MODES",
    "UpdateManager",
}


def __getattr__(name: str):
    if name in _LAZY_INSTALLER_EXPORTS:
        from . import installer
        return getattr(installer, name)
    if name in _LAZY_MANAGER_EXPORTS:
        from . import manager
        return getattr(manager, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = [
    "DistributionInfo",
    "GITHUB_API_RELEASES_URL",
    "MODE_AUTO_DOWNLOAD_ASK",
    "MODE_AUTO_NEXT_LAUNCH",
    "MODE_MANUAL",
    "MODE_NOTIFY_ONLY",
    "SemVer",
    "TRUSTED_REPO",
    "UPDATE_PUBLIC_KEY_HEX",
    "UpdateArtifact",
    "UpdateLock",
    "UpdateManager",
    "UpdateRelease",
    "VALID_UPDATE_MODES",
    "VARIANT_LINUX_APPIMAGE",
    "VARIANT_SOURCE",
    "VARIANT_WINDOWS_INSTALLED",
    "VARIANT_WINDOWS_PORTABLE",
    "apply_appimage_update",
    "build_windows_installer_command",
    "check_disk_space",
    "classify_asset_filename",
    "classify_asset_variant",
    "clear_update_result",
    "compute_file_sha256",
    "confirm_healthy_startup",
    "consume_last_update_result",
    "create_windows_installer_helper_script",
    "create_windows_portable_update_script",
    "create_windows_update_script",
    "detect_distribution",
    "diagnose_artifact_compatibility",
    "extract_localized_release_notes",
    "generate_keypair",
    "get_update_result_path",
    "is_newer_version",
    "is_trusted_download_url",
    "is_windows_system_wide_install",
    "launch_windows_update_helper",
    "load_update_result",
    "normalize_distribution_variant",
    "parse_github_release",
    "parse_sha256sums",
    "public_key_from_seed",
    "resolve_update_target_path",
    "rollback_update",
    "select_compatible_artifact",
    "select_latest_release",
    "sign_ed25519",
    "update_linux_desktop_entries",
    "verify_ed25519",
    "verify_file_sha256",
    "verify_signed_manifest",
]
