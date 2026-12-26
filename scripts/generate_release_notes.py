#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Generate bilingual (English + Polish) GitHub Release notes from CHANGELOG.md & CHANGELOG.pl.md."""

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def extract_version_section(changelog_path: Path, version: str) -> str:
    """Extracts the markdown body under `## [version]` from a changelog file."""
    if not changelog_path.is_file():
        raise RuntimeError(f"Missing changelog file: {changelog_path}")

    text = changelog_path.read_text(encoding="utf-8")
    pattern = re.compile(
        rf"^##\s+\[{re.escape(version)}\][^\n]*\n(.*?)(?=^##\s+\[|\Z)",
        re.MULTILINE | re.DOTALL,
    )
    match = pattern.search(text)
    if not match:
        raise RuntimeError(
            f"Missing changelog section '## [{version}]' in {changelog_path.name}"
        )
    body = match.group(1).strip()
    if not body:
        raise RuntimeError(
            f"Empty changelog section '## [{version}]' in {changelog_path.name}"
        )
    return body


def build_bilingual_release_notes(version: str, root: Path = ROOT) -> str:
    en_changes = extract_version_section(root / "CHANGELOG.md", version)
    pl_changes = extract_version_section(root / "CHANGELOG.pl.md", version)

    win_file = f"TileSetMapMaker-{version}-Windows-x86_64-Setup.exe"
    win_portable = f"TileSetMapMaker-{version}-Windows-x86_64-Portable.exe"
    lin_file = f"TileSetMapMaker-{version}-Linux-x86_64.AppImage"
    arch_file = f"tileset-map-maker-{version}-1-x86_64.pkg.tar.zst"
    src_file = f"TileSetMapMaker-{version}-src.tar.gz"

    return (
        f"# TileSet Map Maker v{version}\n\n"
        f"**English** | **Polski**\n\n"
        f"## English\n\n"
        f"{en_changes}\n\n"
        f"### Downloads\n"
        f"- **Windows Installer (x86_64):** `{win_file}`\n"
        f"- **Windows Portable (x86_64):** `{win_portable}`\n"
        f"- **Linux Arch package (.pkg.tar.zst):** `{arch_file}`\n"
        f"- **Linux AppImage (x86_64):** `{lin_file}`\n"
        f"- **GPL Corresponding Source:** `{src_file}`\n"
        f"- **Checksums & signature:** `SHA256SUMS.txt`, `SHA256SUMS.txt.sig`, `LICENSE`, `LICENSE.pl.md`, `THIRD_PARTY_NOTICES.md`, `AUTHORS.md`\n\n"
        f"### Installation\n"
        f"- **Linux one-command installer (recommended):**\n"
        f"  ```bash\n"
        f"  curl -fsSL https://tsmm.atomcode.pl/install.sh | bash\n"
        f"  ```\n"
        f"  Uninstall with `... | bash -s -- --uninstall` (keeps user data) or `--uninstall --purge`. The script is readable at https://tsmm.atomcode.pl/install.sh.\n"
        f"- **Windows:** Download `{win_file}` and run it (no Python installation required).\n"
        f"- **Linux manual AppImage (Fedora, Ubuntu, Debian, Arch, openSUSE):**\n"
        f"  ```bash\n"
        f"  chmod +x {lin_file}\n"
        f"  ./{lin_file}\n"
        f"  ```\n"
        f"- Both English and Polish languages are included in the same package (**Edit → Preferences → Appearance**).\n\n"
        f"---\n\n"
        f"## Polski\n\n"
        f"{pl_changes}\n\n"
        f"### Pliki do pobrania\n"
        f"- **Windows Instalator (x86_64):** `{win_file}`\n"
        f"- **Windows Portable (x86_64):** `{win_portable}`\n"
        f"- **Linux pakiet Arch (.pkg.tar.zst):** `{arch_file}`\n"
        f"- **Linux AppImage (x86_64):** `{lin_file}`\n"
        f"- **Kod źródłowy (GPL):** `{src_file}`\n"
        f"- **Sumy kontrolne i podpis:** `SHA256SUMS.txt`, `SHA256SUMS.txt.sig`, `LICENSE`, `LICENSE.pl.md`, `THIRD_PARTY_NOTICES.md`, `AUTHORS.md`\n\n"
        f"### Instalacja\n"
        f"- **Linux instalator jedną komendą (zalecany):**\n"
        f"  ```bash\n"
        f"  curl -fsSL https://tsmm.atomcode.pl/install.sh | bash\n"
        f"  ```\n"
        f"  Deinstalacja: `... | bash -s -- --uninstall` (zachowuje dane) lub `--uninstall --purge`. Skrypt do przejrzenia: https://tsmm.atomcode.pl/install.sh.\n"
        f"- **Windows:** Pobierz `{win_file}` i uruchom bezpośrednio (nie wymaga instalacji Pythona).\n"
        f"- **Linux ręczny AppImage (Fedora, Ubuntu, Debian, Arch, openSUSE):**\n"
        f"  ```bash\n"
        f"  chmod +x {lin_file}\n"
        f"  ./{lin_file}\n"
        f"  ```\n"
        f"- Jedna paczka zawiera oba języki — angielski i polski (**Edycja → Preferencje → Wygląd**).\n"
    )


def main() -> int:
    sys.path.insert(0, str(ROOT))
    from tileset_map_maker.version import APP_VERSION

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--version",
        default=APP_VERSION,
        help=f"Target version (default: {APP_VERSION})",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional output markdown file path (prints to stdout if omitted)",
    )
    args = parser.parse_args()

    try:
        notes = build_bilingual_release_notes(args.version.strip())
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(notes, encoding="utf-8")
        print(f"Generated bilingual release notes: {args.output}")
    else:
        print(notes)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
