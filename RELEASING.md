**[English](RELEASING.md)** | **[Polski](RELEASING.pl.md)**

# Versioning & Release Guide

This guide explains how to update the **TileSet Map Maker** version and trigger an automated bilingual GitHub Release.

## 1. Versioning Scheme (SemVer)

The project follows `MAJOR.MINOR.PATCH` (e.g., `9.20.7`):

- **MAJOR** (`9.20.7` → `10.0.0`) — major architectural changes or breaking updates.
- **MINOR** (`9.20.7` → `9.21.0`) — new features with backward compatibility.
- **PATCH** (`9.20.7` → `9.20.8`) — bug fixes and minor improvements.

> **Note (Windows EXE):** `build.py` embeds `VSVersionInfo` using all 3 numeric components (`MAJOR.MINOR.PATCH`), so stable releases must always use 3 dot-separated numbers (e.g., `9.21.0`).

## 2. Files to Update

1. **`tileset_map_maker/version.py`** (central version source used by the app, About dialog, `build.py`, and GitHub Actions):
   ```python
   APP_VERSION = "9.20.7"
   ```
2. **`pyproject.toml`** (Python package metadata — keep identical):
   ```toml
   version = "9.20.7"
   ```
3. **`packaging/arch/PKGBUILD`** (Arch package recipe — keep `pkgver` identical):
   ```bash
   pkgver=9.20.7
   ```
4. **`CHANGELOG.md`** and **`CHANGELOG.pl.md`** — add a matching `## [9.20.7] - YYYY-MM-DD` section in **both** files. The release workflow uses these two files to generate bilingual GitHub Release notes automatically.

## 3. Pushing a New Version (Automated Release)

You do not need to create Git tags manually. After updating the files above:

```bash
python3 scripts/check_i18n.py
git add tileset_map_maker/version.py pyproject.toml packaging/arch/PKGBUILD CHANGELOG.md CHANGELOG.pl.md
git commit -m "chore(release): bump version to 9.20.7"
git push origin main
```

On push to `main`, `.github/workflows/build.yml` automatically:

1. Reads `APP_VERSION` from `tileset_map_maker/version.py`.
2. Checks whether release `v9.20.7` already exists on GitHub Releases (if it exists, skips building).
3. Builds in parallel:
   - `TileSetMapMaker-9.20.7-Windows-x86_64-Portable.exe`
   - `TileSetMapMaker-9.20.7-Windows-x86_64-Setup.exe` (Inno Setup 6 installer built from the same executable)
   - `TileSetMapMaker-9.20.7-Linux-x86_64.AppImage`
   - `tileset-map-maker-9.20.7-1-x86_64.pkg.tar.zst` (Arch package wrapping the AppImage payload)
   - `TileSetMapMaker-9.20.7-src.tar.gz`
4. Runs package integrity verification and `--smoke-test` on both platforms, plus checks the Arch package contents.
5. Verifies and signs `SHA256SUMS.txt` (`SHA256SUMS.txt.sig`) and `update-manifest.json` (`update-manifest.json.sig`).
6. Generates bilingual release notes (English + Polski) via `scripts/generate_release_notes.py`.
7. Creates tag `v9.20.7` and publishes **TileSet Map Maker v9.20.7** (marked as **Latest**) with all binaries, source archive, `SHA256SUMS.txt`, `SHA256SUMS.txt.sig`, `update-manifest.json`, `update-manifest.json.sig`, and license files (`LICENSE`, `LICENSE.pl.md`, `THIRD_PARTY_NOTICES.md`, `AUTHORS.md`).

## 4. Manual Builds & Retries

- **Artifacts only (no release):** Go to **Actions → Build & Auto-Release Desktop Packages → Run workflow** with `publish_release` set to `false`.
- **Retrying a failed release:** If either platform build failed, no tag or release is created. Push a fix to `main` or run the workflow manually with `publish_release: true`.

## 5. Cryptographic Signing for Automatic Updates (Ed25519)

The built-in updater verifies every downloaded release against a signed `update-manifest.json` + `update-manifest.json.sig` (Ed25519) and its SHA-256 checksums.

One-time setup by the repository owner:

1. Generate a fresh Ed25519 key pair locally (never commit the private key):
   ```bash
   python3 scripts/generate_update_manifest.py --keygen
   ```
2. Add the **private seed hex** as a GitHub Actions repository secret named `UPDATE_SIGNING_PRIVATE_KEY` (*Settings → Secrets and variables → Actions*).
3. Paste the **public key hex** into `UPDATE_PUBLIC_KEY_HEX` in `tileset_map_maker/core/updater/manifest.py` and commit it.
4. From that point onward, `.github/workflows/build.yml` automatically signs `update-manifest.json` during every release, verifies that all three updater variants (`windows_portable`, `windows_installed`, `linux_appimage`) are present, and publishes both `update-manifest.json` and `update-manifest.json.sig`. The Arch package is published as an additional release asset (not a separate updater variant).

> **Note:** Ed25519 manifest signing verifies release integrity inside TileSet Map Maker's updater; it does **not** replace a Windows Authenticode code-signing certificate.

## 6. Pre-Release Checklist

- [ ] Updated `APP_VERSION` in `tileset_map_maker/version.py`.
- [ ] Updated `version` in `pyproject.toml` and `pkgver` in `packaging/arch/PKGBUILD` to the exact same value.
- [ ] Added matching `## [X.Y.Z]` sections in both `CHANGELOG.md` and `CHANGELOG.pl.md`.
- [ ] Verified `python3 scripts/check_i18n.py` passes with 0 errors.
- [ ] Committed and pushed to `main`.
