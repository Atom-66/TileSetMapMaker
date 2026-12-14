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

from tileset_map_maker.core.updater.ed25519 import generate_keypair, sign_ed25519
from tileset_map_maker.core.updater.manifest import (
    TRUSTED_REPO,
    classify_asset_filename,
    compute_file_sha256,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate & sign update-manifest.json")
    parser.add_argument("--keygen", action="store_true", help="Generate a new Ed25519 keypair")
    parser.add_argument("--version", default="", help="Release version (e.g. 9.7.0)")
    parser.add_argument("--tag", default="", help="Git tag (e.g. v9.7.0)")
    parser.add_argument("--artifacts-dir", default="release-artifacts", help="Directory with built release files")
    parser.add_argument("--output", default="", help="Output path for update-manifest.json")
    args = parser.parse_args()

    if args.keygen:
        seed, pub = generate_keypair()
        print("=== TileSet Map Maker Ed25519 Update Signing Keypair ===")
        print(f"PUBLIC KEY  (embed in tileset_map_maker/core/updater/manifest.py -> UPDATE_PUBLIC_KEY_HEX):")
        print(f"  {pub.hex()}")
        print(f"PRIVATE SEED (store ONLY in GitHub Secret UPDATE_SIGNING_PRIVATE_KEY — NEVER commit!):")
        print(f"  {seed.hex()}")
        return 0

    if not args.version or not args.tag:
        parser.error("--version and --tag are required unless --keygen is passed")

    art_dir = Path(args.artifacts_dir)
    if not art_dir.is_dir():
        print(f"ERROR: artifacts directory not found: {art_dir}", file=sys.stderr)
        return 1

    artifacts = []
    for entry in sorted(art_dir.iterdir()):
        if not entry.is_file():
            continue
        classified = classify_asset_filename(entry.name)
        if classified is None:
            continue
        os_name, arch, pkg_type = classified
        artifacts.append(
            {
                "filename": entry.name,
                "os": os_name,
                "arch": arch,
                "type": pkg_type,
                "size": entry.stat().st_size,
                "sha256": compute_file_sha256(str(entry)),
            }
        )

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

    priv_hex = os.environ.get("UPDATE_SIGNING_PRIVATE_KEY", "").strip()
    if priv_hex:
        seed = bytes.fromhex(priv_hex)
        sig = sign_ed25519(seed, manifest_bytes)
        sig_path = Path(str(out_path) + ".sig")
        sig_path.write_text(sig.hex() + "\n", encoding="utf-8")
        print(f"Signed manifest -> {sig_path}")
    else:
        print(
            "WARNING: UPDATE_SIGNING_PRIVATE_KEY not set — update-manifest.json.sig was NOT generated.",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
