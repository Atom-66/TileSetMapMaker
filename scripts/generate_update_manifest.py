#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Generate and Ed25519-sign update-manifest.json for TileSet Map Maker GitHub Releases.

Usage:
  1. Generate a new Ed25519 signing keypair (run once locally by repository owner):
       python3 scripts/generate_update_manifest.py --keygen
     Store the private seed in GitHub Actions Secret `UPDATE_SIGNING_PRIVATE_KEY`
     and paste the public key hex into `UPDATE_PUBLIC_KEY_HEX` in
     `tileset_map_maker/core/updater/manifest.py`.

  2. Generate (and optionally sign) release manifest in CI:
       UPDATE_SIGNING_PRIVATE_KEY=<hex> python3 scripts/generate_update_manifest.py \\
           --version 9.7.0 --tag v9.7.0 --artifacts-dir release-artifacts
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tileset_map_maker.core.updater.ed25519 import (
    generate_keypair,
    public_key_from_seed,
    sign_ed25519,
)
from tileset_map_maker.core.updater.manifest import (
    TRUSTED_REPO,
    UPDATE_PUBLIC_KEY_HEX,
    classify_asset_filename,
    classify_asset_variant,
    compute_file_sha256,
    verify_signed_manifest,
)


def _load_signing_seed() -> bytes:
    """Reads and validates UPDATE_SIGNING_PRIVATE_KEY from environment without echoing it."""
    priv_hex = os.environ.get("UPDATE_SIGNING_PRIVATE_KEY", "").strip()
    if not priv_hex:
        raise ValueError(
            "UPDATE_SIGNING_PRIVATE_KEY secret is not set. "
            "Configure it in GitHub Repository Settings -> Secrets and variables -> Actions."
        )
    try:
        seed = bytes.fromhex(priv_hex)
    except ValueError as exc:
        raise ValueError("UPDATE_SIGNING_PRIVATE_KEY is not valid hexadecimal.") from exc
    if len(seed) != 32:
        raise ValueError(
            f"UPDATE_SIGNING_PRIVATE_KEY must be a 32-byte (64 hex chars) Ed25519 seed (got {len(seed)} bytes)."
        )
    return seed


def _sign_and_verify_manifest(
    manifest_path: Path,
    *,
    expected_version: str,
    require_signature: bool,
    require_public_key: bool,
    verify: bool,
    public_key_override: str = "",
) -> int:
    manifest_bytes = manifest_path.read_bytes()
    priv_present = bool(os.environ.get("UPDATE_SIGNING_PRIVATE_KEY", "").strip())

    if not priv_present:
        if require_signature:
            print(
                "ERROR: UPDATE_SIGNING_PRIVATE_KEY is not configured — refusing to publish an unsigned release.",
                file=sys.stderr,
            )
            return 1
        print(
            "WARNING: UPDATE_SIGNING_PRIVATE_KEY not set — update-manifest.json.sig was NOT generated.",
            file=sys.stderr,
        )
        return 0

    try:
        seed = _load_signing_seed()
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    derived_pub_hex = public_key_from_seed(seed).hex()
    embedded_pub_hex = (public_key_override or UPDATE_PUBLIC_KEY_HEX or "").strip().lower()

    if require_public_key and len(embedded_pub_hex) != 64:
        print(
            "ERROR: UPDATE_PUBLIC_KEY_HEX in tileset_map_maker/core/updater/manifest.py is empty or invalid. "
            "Embed the matching 64-hex-char Ed25519 public key before publishing a signed release.",
            file=sys.stderr,
        )
        return 1

    if embedded_pub_hex and embedded_pub_hex != derived_pub_hex:
        print(
            "ERROR: UPDATE_SIGNING_PRIVATE_KEY does not match UPDATE_PUBLIC_KEY_HEX embedded in manifest.py! "
            "Refusing to sign with a mismatched key.",
            file=sys.stderr,
        )
        return 1

    sig = sign_ed25519(seed, manifest_bytes)
    sig_path = Path(str(manifest_path) + ".sig")
    sig_path.write_text(sig.hex() + "\n", encoding="utf-8")
    print(f"Signed manifest -> {sig_path}")

    if verify:
        verify_pub = embedded_pub_hex or derived_pub_hex
        ok, parsed, err = verify_signed_manifest(
            manifest_path.read_bytes(),
            sig_path.read_bytes(),
            public_key_hex=verify_pub,
            expected_version=expected_version,
        )
        if not ok or parsed is None:
            print(f"ERROR: Post-sign manifest verification failed ({err})!", file=sys.stderr)
            return 1
        print(f"Verified Ed25519 signature against public key ({verify_pub[:12]}...)")

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate & sign update-manifest.json")
    parser.add_argument("--keygen", action="store_true", help="Generate a new Ed25519 keypair")
    parser.add_argument("--version", default="", help="Release version (e.g. 9.10.1)")
    parser.add_argument("--tag", default="", help="Git tag (e.g. v9.10.1)")
    parser.add_argument("--artifacts-dir", default="release-artifacts", help="Directory with built release files")
    parser.add_argument("--output", default="", help="Output path for update-manifest.json")
    parser.add_argument(
        "--require-signature",
        action="store_true",
        help="Fail with non-zero exit code if UPDATE_SIGNING_PRIVATE_KEY is missing or invalid",
    )
    parser.add_argument(
        "--require-public-key",
        action="store_true",
        help="Fail if UPDATE_PUBLIC_KEY_HEX in manifest.py is empty or does not match the signing key",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify the generated signature immediately after signing",
    )
    parser.add_argument(
        "--require-platforms",
        default="",
        help="Comma-separated OS list required in manifest (e.g. windows,linux)",
    )
    parser.add_argument(
        "--require-variants",
        default="",
        help="Comma-separated distribution variants required in manifest (e.g. windows_portable,windows_installed,linux_appimage)",
    )
    parser.add_argument(
        "--sign-existing",
        default="",
        help="Sign an existing update-manifest.json file without modifying binary packages",
    )
    parser.add_argument(
        "--public-key",
        default="",
        help="Optional Ed25519 public key hex override for offline/test verification",
    )
    args = parser.parse_args()

    if args.keygen:
        seed, pub = generate_keypair()
        print("=== TileSet Map Maker Ed25519 Update Signing Keypair ===")
        print("PUBLIC KEY  (embed in tileset_map_maker/core/updater/manifest.py -> UPDATE_PUBLIC_KEY_HEX):")
        print(f"  {pub.hex()}")
        print("PRIVATE SEED (store ONLY in GitHub Secret UPDATE_SIGNING_PRIVATE_KEY — NEVER commit!):")
        print(f"  {seed.hex()}")
        return 0

    if args.sign_existing:
        existing_path = Path(args.sign_existing)
        if not existing_path.is_file():
            print(f"ERROR: manifest not found: {existing_path}", file=sys.stderr)
            return 1
        data = json.loads(existing_path.read_text(encoding="utf-8"))
        exp_ver = args.version or str(data.get("version") or "")
        return _sign_and_verify_manifest(
            existing_path,
            expected_version=exp_ver,
            require_signature=True,
            require_public_key=args.require_public_key,
            verify=True,
            public_key_override=args.public_key,
        )

    if not args.version or not args.tag:
        parser.error("--version and --tag are required unless --keygen or --sign-existing is passed")

    art_dir = Path(args.artifacts_dir)
    if not art_dir.is_dir():
        print(f"ERROR: artifacts directory not found: {art_dir}", file=sys.stderr)
        return 1

    artifacts = []
    seen_os = set()
    seen_variants = set()
    for entry in sorted(art_dir.iterdir()):
        if not entry.is_file():
            continue
        classified = classify_asset_filename(entry.name)
        if classified is None:
            continue
        os_name, arch, pkg_type = classified
        variant = classify_asset_variant(entry.name) or ""
        seen_os.add(os_name)
        if variant:
            seen_variants.add(variant)
        artifacts.append(
            {
                "filename": entry.name,
                "os": os_name,
                "arch": arch,
                "type": pkg_type,
                "variant": variant,
                "size": entry.stat().st_size,
                "sha256": compute_file_sha256(str(entry)),
            }
        )

    if args.require_platforms:
        required = {p.strip().lower() for p in args.require_platforms.split(",") if p.strip()}
        missing = sorted(required - seen_os)
        if missing:
            print(
                f"ERROR: Missing required platform artifacts in {art_dir}: {', '.join(missing)}",
                file=sys.stderr,
            )
            return 1

    if args.require_variants:
        required_vars = {v.strip().lower() for v in args.require_variants.split(",") if v.strip()}
        missing_vars = sorted(required_vars - seen_variants)
        if missing_vars:
            print(
                f"ERROR: Missing required distribution variants in {art_dir}: {', '.join(missing_vars)}",
                file=sys.stderr,
            )
            return 1

    manifest = {
        "schema_version": 1,
        "repository": TRUSTED_REPO,
        "version": args.version,
        "tag": args.tag,
        "published_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "artifacts": artifacts,
    }

    out_path = Path(args.output) if args.output else (art_dir / "update-manifest.json")
    manifest_bytes = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    out_path.write_bytes(manifest_bytes)
    print(f"Generated {out_path} ({len(artifacts)} binary artifacts)")

    return _sign_and_verify_manifest(
        out_path,
        expected_version=args.version,
        require_signature=args.require_signature,
        require_public_key=args.require_public_key,
        verify=args.verify or args.require_signature,
        public_key_override=args.public_key,
    )


if __name__ == "__main__":
    raise SystemExit(main())
