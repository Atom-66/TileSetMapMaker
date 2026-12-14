#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) 2026 Atom-66
"""Fast, lightweight i18n completeness checker (no Qt startup required)."""

import ast
import collections
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FMT_PARAM_RE = re.compile(r"\{([a-zA-Z0-9_]+)(?:![rsa])?(?::[^}]*)?\}")
TR_CALL_RE = re.compile(r'\btr\(\s*["\']([a-zA-Z0-9_.-]+)["\']')

BILINGUAL_DOC_PAIRS = (
    ("README.md", "README.pl.md", True),
    ("CHANGELOG.md", "CHANGELOG.pl.md", True),
    ("CONTRIBUTING.md", "CONTRIBUTING.pl.md", True),
    ("RELEASING.md", "RELEASING.pl.md", True),
    ("SECURITY.md", "SECURITY.pl.md", True),
    ("LICENSE", "LICENSE.pl.md", False),
)


def check_localization_dict() -> list[str]:
    from tileset_map_maker.core.localization import DEFAULT_LANGUAGE, TRANSLATIONS

    errors: list[str] = []
    if DEFAULT_LANGUAGE != "en":
        errors.append(f"DEFAULT_LANGUAGE must be 'en', got {DEFAULT_LANGUAGE!r}")

    en = TRANSLATIONS.get("en", {})
    pl = TRANSLATIONS.get("pl", {})

    for key in sorted(set(en) - set(pl)):
        errors.append(f"Missing Polish translation for key: {key}")
    for key in sorted(set(pl) - set(en)):
        errors.append(f"Missing English translation for key: {key}")

    for lang, mapping in (("en", en), ("pl", pl)):
        for key, value in sorted(mapping.items()):
            if not isinstance(value, str) or not value.strip():
                errors.append(f"Empty translation value: [{lang}] {key}")

    for key in sorted(set(en) & set(pl)):
        en_params = set(FMT_PARAM_RE.findall(str(en[key])))
        pl_params = set(FMT_PARAM_RE.findall(str(pl[key])))
        if en_params != pl_params:
            errors.append(
                f"Mismatched format parameters for '{key}': en={sorted(en_params)} pl={sorted(pl_params)}"
            )

    used_keys: set[str] = set()
    for py_file in sorted((ROOT / "tileset_map_maker").rglob("*.py")):
        content = py_file.read_text(encoding="utf-8", errors="ignore")
        for match in TR_CALL_RE.finditer(content):
            used_keys.add(match.group(1))

    for key in sorted(used_keys - set(en)):
        errors.append(f"Code references unknown EN key: tr({key!r})")
    for key in sorted(used_keys - set(pl)):
        errors.append(f"Code references unknown PL key: tr({key!r})")

    return errors


def check_bilingual_docs() -> list[str]:
    errors: list[str] = []
    for en_rel, pl_rel, require_switcher in BILINGUAL_DOC_PAIRS:
        en_path = ROOT / en_rel
        pl_path = ROOT / pl_rel
        if not en_path.is_file() or en_path.stat().st_size == 0:
            errors.append(f"Missing or empty English doc: {en_rel}")
        if not pl_path.is_file() or pl_path.stat().st_size == 0:
            errors.append(f"Missing or empty Polish doc: {pl_rel}")
        if require_switcher and en_path.is_file() and pl_path.is_file():
            for path in (en_path, pl_path):
                head = "\n".join(path.read_text(encoding="utf-8").splitlines()[:5])
                if "English" not in head or "Polski" not in head:
                    errors.append(
                        f"Missing 'English | Polski' language switcher at top of {path.name}"
                    )
    return errors


def check_release_notes() -> list[str]:
    from tileset_map_maker.version import APP_VERSION
    from scripts.generate_release_notes import build_bilingual_release_notes

    errors: list[str] = []
    try:
        notes = build_bilingual_release_notes(APP_VERSION, root=ROOT)
        if "## English" not in notes or "## Polski" not in notes:
            errors.append("Generated release notes missing English or Polish section")
    except RuntimeError as exc:
        errors.append(str(exc))
    return errors


def check_duplicate_keys_ast() -> list[str]:
    """Parse localization.py AST to catch duplicate dictionary keys that Python silently overwrites."""
    errors: list[str] = []
    loc_path = ROOT / "tileset_map_maker" / "core" / "localization.py"
    tree = ast.parse(loc_path.read_text(encoding="utf-8"), filename=str(loc_path))
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "TRANSLATIONS"
            and isinstance(node.value, ast.Dict)
        ):
            for lang_node, dict_node in zip(node.value.keys, node.value.values):
                if not (isinstance(lang_node, ast.Constant) and isinstance(dict_node, ast.Dict)):
                    continue
                counts: collections.Counter[str] = collections.Counter()
                for k_node in dict_node.keys:
                    if isinstance(k_node, ast.Constant) and isinstance(k_node.value, str):
                        counts[k_node.value] += 1
                for dup_key, cnt in sorted(counts.items()):
                    if cnt > 1:
                        errors.append(
                            f"Duplicate translation key in TRANSLATIONS[{lang_node.value!r}]: {dup_key!r} ({cnt}x)"
                        )
    return errors


def main() -> int:
    errors: list[str] = []
    errors.extend(check_duplicate_keys_ast())
    errors.extend(check_localization_dict())
    errors.extend(check_bilingual_docs())
    errors.extend(check_release_notes())

    if errors:
        print(f"i18n check FAILED ({len(errors)} error(s)):", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    from tileset_map_maker.core.localization import TRANSLATIONS
    from tileset_map_maker.version import APP_VERSION

    print(
        f"i18n check PASSED: {len(TRANSLATIONS['en'])} EN/PL keys matched, "
        f"{len(BILINGUAL_DOC_PAIRS)} bilingual doc pairs verified, "
        f"release notes ready for v{APP_VERSION}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
