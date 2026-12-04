#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""
Automated license compliance checker and SPDX 2.3 SBOM generator for TileSet Map Maker.

Checks:
1. Required repository license & notice files (including verbatim GNU GPL v2 header).
2. SPDX-License-Identifier and Copyright headers on own source files.
3. Installed runtime/build dependency licenses against scripts/license_policy.json
   (missing licenses, potentially incompatible licenses, and license changes on updates).
4. Optional verification of built distribution directories or tarballs (--check-dist).
5. Optional generation of an SPDX 2.3 JSON SBOM (--sbom <path>).

Note: Automated checks are a technical safeguard and do not constitute legal advice.
"""

import argparse
import datetime
import importlib.metadata as importlib_metadata
import json
import sys
import tarfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
POLICY_PATH = ROOT / "scripts" / "license_policy.json"

sys.path.insert(0, str(ROOT))
from tileset_map_maker.version import (  # noqa: E402
    APP_AUTHOR,
    APP_LICENSE_SPDX,
    APP_NAME,
    APP_REPO_URL,
    APP_VERSION,
)


def _normalize_license(dist: importlib_metadata.Distribution) -> str:
    meta = dist.metadata
    expr = (meta.get("License-Expression") or "").strip()
    if expr:
        return expr
    raw = (meta.get("License") or "").strip()
    if raw and raw.upper() != "UNKNOWN" and len(raw) <= 80:
        return raw
    classifiers = [
        c.split("::")[-1].strip()
        for c in (meta.get_all("Classifier") or [])
        if c.startswith("License ::")
    ]
    if classifiers:
        joined = " / ".join(classifiers)
        if "GNU General Public License v3" in joined:
            return "GPL-3.0-only"
        if "GNU General Public License v2 or later" in joined:
            return "GPL-2.0-or-later"
        if "GNU Lesser General Public License v3" in joined:
            return "LGPL-3.0-only"
        if "MIT" in joined:
            return "MIT"
        if "BSD" in joined:
            return "BSD-3-Clause"
        return joined
    if raw and raw.upper() != "UNKNOWN":
        first_line = raw.splitlines()[0].strip()
        if "GPL" in first_line and "2" in first_line:
            return "GPL-2.0-or-later"
        if "GPL" in first_line and "3" in first_line:
            return "GPL-3.0-only"
        if "MIT" in first_line:
            return "MIT"
        return first_line[:80]
    return "NOASSERTION"


def check_repo_files(policy: dict) -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    warnings: List[str] = []
    for rel in policy.get("required_repo_files", []):
        p = ROOT / rel
        if not p.is_file() or p.stat().st_size == 0:
            errors.append(f"Brak wymaganego pliku licencyjnego: {rel}")

    lic = ROOT / "LICENSE"
    if lic.is_file():
        head = lic.read_text(encoding="utf-8", errors="replace")[:400]
        if "GNU GENERAL PUBLIC LICENSE" not in head or "Version 2, June 1991" not in head:
            errors.append("Plik LICENSE nie zawiera oficjalnego nagłówka GNU GPL Version 2.")
    return errors, warnings


def check_source_headers() -> Tuple[List[str], List[str]]:
    errors: List[str] = []
    warnings: List[str] = []
    own_files = sorted(ROOT.glob("tileset_map_maker/**/*.py")) + [
        ROOT / "run_app.py",
        ROOT / "build.py",
        ROOT / "sample_assets" / "generate_samples.py",
    ]
    for path in own_files:
        if not path.is_file():
            continue
        head = path.read_text(encoding="utf-8", errors="replace")[:400]
        if "SPDX-License-Identifier:" not in head:
            errors.append(f"Brak nagłówka SPDX w pliku źródłowym: {path.relative_to(ROOT)}")
        if "Copyright" not in head:
            errors.append(f"Brak informacji Copyright w pliku źródłowym: {path.relative_to(ROOT)}")
    return errors, warnings


def check_dependencies(policy: dict) -> Tuple[List[str], List[str], List[Dict[str, str]]]:
    errors: List[str] = []
    warnings: List[str] = []
    discovered: List[Dict[str, str]] = []

    allowed = set(policy.get("allowed_dependency_licenses", []))
    incompatible = [m.lower() for m in policy.get("incompatible_license_markers", [])]
    approved = policy.get("approved_packages", {})

    for pkg_name, expected_lic in approved.items():
        try:
            dist = importlib_metadata.distribution(pkg_name)
        except importlib_metadata.PackageNotFoundError:
            continue
        actual_lic = _normalize_license(dist)
        discovered.append(
            {
                "name": dist.metadata.get("Name", pkg_name),
                "version": dist.version,
                "license": actual_lic,
            }
        )
        lower_lic = actual_lic.lower()
        if actual_lic == "NOASSERTION":
            errors.append(f"Zależność '{pkg_name}' ({dist.version}) nie ma określonej licencji.")
        elif any(marker in lower_lic for marker in incompatible):
            errors.append(
                f"Zależność '{pkg_name}' ({dist.version}) ma potencjalnie niekompatybilną licencję: {actual_lic}"
            )
        elif actual_lic not in allowed:
            warnings.append(
                f"Zależność '{pkg_name}' ({dist.version}) ma niezweryfikowaną licencję: {actual_lic}"
            )
        if expected_lic and actual_lic != expected_lic and actual_lic != "NOASSERTION":
            warnings.append(
                f"Zmiana licencji zależności '{pkg_name}': oczekiwano '{expected_lic}', wykryto '{actual_lic}'."
            )

    return errors, warnings, discovered


def check_distribution(dist_path: Path, policy: dict) -> List[str]:
    errors: List[str] = []
    required = policy.get("required_dist_files", ["LICENSE", "THIRD_PARTY_NOTICES.md", "AUTHORS.md"])
    if not dist_path.exists():
        return [f"Ścieżka dystrybucji nie istnieje: {dist_path}"]

    if dist_path.is_file() and (dist_path.name.endswith(".tar.gz") or dist_path.name.endswith(".tgz")):
        with tarfile.open(dist_path, "r:gz") as tf:
            names = [m.name for m in tf.getmembers()]
        for req in required:
            if not any(n == req or n.endswith("/" + req) for n in names):
                errors.append(f"Brak pliku '{req}' w archiwum {dist_path.name}")
    elif dist_path.is_dir():
        all_files = {p.name for p in dist_path.rglob("*") if p.is_file()}
        for req in required:
            if req not in all_files:
                errors.append(f"Brak pliku '{req}' w katalogu dystrybucji {dist_path}")
    return errors


def generate_spdx_sbom(output_path: Path, packages: List[Dict[str, str]]) -> None:
    now_iso = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    spdx_packages = [
        {
            "name": APP_NAME,
            "SPDXID": "SPDXRef-Package-TileSetMapMaker",
            "versionInfo": APP_VERSION,
            "downloadLocation": APP_REPO_URL,
            "filesAnalyzed": False,
            "licenseConcluded": APP_LICENSE_SPDX,
            "licenseDeclared": APP_LICENSE_SPDX,
            "copyrightText": f"Copyright (C) 2026 {APP_AUTHOR}",
        },
        {
            "name": "Tabler Icons",
            "SPDXID": "SPDXRef-Package-TablerIcons",
            "versionInfo": "2.x",
            "downloadLocation": "https://github.com/tabler/tabler-icons",
            "filesAnalyzed": False,
            "licenseConcluded": "MIT",
            "licenseDeclared": "MIT",
            "copyrightText": "Copyright (c) 2020-2024 Pawel Kuna",
        },
    ]
    relationships = [
        {
            "spdxElementId": "SPDXRef-DOCUMENT",
            "relationshipType": "DESCRIBES",
            "relatedSpdxElement": "SPDXRef-Package-TileSetMapMaker",
        },
        {
            "spdxElementId": "SPDXRef-Package-TileSetMapMaker",
            "relationshipType": "CONTAINS",
            "relatedSpdxElement": "SPDXRef-Package-TablerIcons",
        },
    ]

    for pkg in packages:
        safe_id = "".join(ch if ch.isalnum() or ch in ".-" else "-" for ch in pkg["name"])
        spdx_id = f"SPDXRef-Package-{safe_id}"
        spdx_packages.append(
            {
                "name": pkg["name"],
                "SPDXID": spdx_id,
                "versionInfo": pkg["version"],
                "downloadLocation": "NOASSERTION",
                "filesAnalyzed": False,
                "licenseConcluded": pkg["license"],
                "licenseDeclared": pkg["license"],
                "copyrightText": "NOASSERTION",
            }
        )
        relationships.append(
            {
                "spdxElementId": "SPDXRef-Package-TileSetMapMaker",
                "relationshipType": "DEPENDS_ON",
                "relatedSpdxElement": spdx_id,
            }
        )

    doc = {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": f"TileSetMapMaker-{APP_VERSION}",
        "documentNamespace": f"{APP_REPO_URL}/spdx/tileset-map-maker-{APP_VERSION}",
        "creationInfo": {
            "created": now_iso,
            "creators": [f"Tool: TileSetMapMaker-check_licenses.py"],
        },
        "packages": spdx_packages,
        "relationships": relationships,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check-dist",
        type=Path,
        action="append",
        default=[],
        help="Sprawdź obecność plików licencyjnych w katalogu lub archiwum .tar.gz",
    )
    parser.add_argument(
        "--sbom",
        type=Path,
        default=None,
        help="Zapisz raport SBOM w formacie SPDX 2.3 JSON do podanej ścieżki",
    )
    args = parser.parse_args()

    policy = json.loads(POLICY_PATH.read_text(encoding="utf-8"))
    errors: List[str] = []
    warnings: List[str] = []

    e1, w1 = check_repo_files(policy)
    e2, w2 = check_source_headers()
    e3, w3, packages = check_dependencies(policy)
    errors.extend(e1 + e2 + e3)
    warnings.extend(w1 + w2 + w3)

    for dist_target in args.check_dist:
        errors.extend(check_distribution(dist_target, policy))

    if args.sbom is not None:
        generate_spdx_sbom(args.sbom, packages)
        print(f"[SBOM] Wygenerowano SPDX 2.3 JSON: {args.sbom}")

    print(f"[LICENSES] Sprawdzono zależności: {len(packages)}")
    for pkg in packages:
        print(f"  - {pkg['name']} {pkg['version']}: {pkg['license']}")

    if warnings:
        print("\n[OSTRZEŻENIA]:")
        for w in warnings:
            print(f"  ! {w}")

    if errors:
        print("\n[BŁĘDY KONTROLI LICENCJI]:", file=sys.stderr)
        for e in errors:
            print(f"  ✗ {e}", file=sys.stderr)
        return 1

    print("\n[OK] Kontrola licencji zakończona pomyślnie.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
