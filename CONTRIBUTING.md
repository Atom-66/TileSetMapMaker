**[English](CONTRIBUTING.md)** | **[Polski](CONTRIBUTING.pl.md)**

# Contributing to TileSet Map Maker

Thank you for your interest in contributing to **TileSet Map Maker**!

## Contribution License

TileSet Map Maker source code is licensed under the **GNU General Public License v2.0 or later (`GPL-2.0-or-later`)** — see [LICENSE](LICENSE).

By submitting a Pull Request or patch, you confirm that:

1. You have the right to contribute the code or assets under `GPL-2.0-or-later` (or a clearly identified GPL-compatible permissive license such as MIT or BSD).
2. You do not add files, graphics, fonts, or libraries of unknown origin or incompatible license.
3. Every new source file includes the SPDX header:

```python
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) <YEAR> <Your Name/Handle or Atom-66>
```

## Mandatory Bilingualism (English & Polish)

Every user-facing change must be complete in **both English (default) and Polish**:

1. Add all new UI strings to both `"en"` and `"pl"` in `tileset_map_maker/core/localization.py`.
2. Update both English and Polish documentation pairs (`README.md` / `README.pl.md`, `CHANGELOG.md` / `CHANGELOG.pl.md`, etc.).
3. Run the fast i18n completeness check before opening a PR:

```bash
python3 scripts/check_i18n.py
```

## Third-Party Dependencies & Assets

Before adding a new library or asset (icons, fonts, sample graphics):

1. Verify license compatibility with `GPL-2.0-or-later` (and `GPL-3.0` for binaries bundled with PyQt6).
2. Update [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [LICENSE_AUDIT.md](LICENSE_AUDIT.md).
3. Run the automated license check:

```bash
python3 scripts/check_licenses.py
```

## Checks Before Opening a Pull Request

```bash
python3 scripts/check_i18n.py
QT_QPA_PLATFORM=offscreen python3 run_app.py --smoke-test
python3 scripts/run_tests_parallel.py
python3 scripts/check_licenses.py
```

The parallel test runner executes each unittest module in an isolated process to
avoid shared Qt state between modules. Use `--workers N` to limit parallelism.

## Project Independence

TileSet Map Maker is an independent open-source project. Do not copy code, trademarks, logos, or proprietary assets from other editors (including Tiled Map Editor).
