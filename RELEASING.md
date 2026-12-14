**[English](RELEASING.md)** | **[Polski](RELEASING.pl.md)**

# Versioning & Release Guide

This guide explains how to update the **TileSet Map Maker** version and trigger an automated bilingual GitHub Release.

## 1. Versioning Scheme (SemVer)

The project follows `MAJOR.MINOR.PATCH` (e.g., `6.0.0`):

- **MAJOR** (`6.0.0` → `7.0.0`) — major architectural changes or breaking updates.
- **MINOR** (`6.0.0` → `6.1.0`) — new features with backward compatibility.
- **PATCH** (`6.0.0` → `6.0.1`) — bug fixes and minor improvements.

> **Note (Windows EXE):** `build.py` embeds `VSVersionInfo` using all 3 numeric components (`MAJOR.MINOR.PATCH`), so stable releases must always use 3 dot-separated numbers (e.g., `6.1.0`).

## 2. Files to Update

1. **`tileset_map_maker/version.py`** (central version source used by the app, About dialog, `build.py`, and GitHub Actions):
   ```python
   APP_VERSION = "6.1.0"
   ```
2. **`pyproject.toml`** (Python package metadata — keep identical):
   ```toml
   version = "6.1.0"
   ```
3. **`CHANGELOG.md`** and **`CHANGELOG.pl.md`** — add a matching `## [6.1.0] - YYYY-MM-DD` section in **both** files. The release workflow uses these two files to generate bilingual GitHub Release notes automatically.

## 3. Pushing a New Version (Automated Release)

You do not need to create Git tags manually. After updating the files above:

```bash
python3 scripts/check_i18n.py
git add tileset_map_maker/version.py pyproject.toml CHANGELOG.md CHANGELOG.pl.md
git commit -m "chore(release): bump version to 6.1.0"
git push origin main
```

On push to `main`, `.github/workflows/build.yml` automatically:

1. Reads `APP_VERSION` from `tileset_map_maker/version.py`.
2. Checks whether release `v6.1.0` already exists on GitHub Releases (if it exists, skips building).
3. Builds in parallel:
   - `TileSetMapMaker-6.1.0-Windows-x86_64-Portable.exe`
   - `TileSetMapMaker-6.1.0-Windows-x86_64-Setup.exe` (Inno Setup 6 installer built from the same executable)
   - `TileSetMapMaker-6.1.0-Linux-x86_64.AppImage`
   - `TileSetMapMaker-6.1.0-src.tar.gz`
4. Runs package integrity verification and `--smoke-test` on both platforms.
5. Generates bilingual release notes (English + Polski) via `scripts/generate_release_notes.py`.
6. Creates tag `v6.1.0` and publishes **TileSet Map Maker v6.1.0** (marked as **Latest**) with all binaries, source archive, `SHA256SUMS.txt`, and license files (`LICENSE`, `LICENSE.pl.md`, `THIRD_PARTY_NOTICES.md`, `AUTHORS.md`).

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
4. From that point onward, `.github/workflows/build.yml` automatically signs `update-manifest.json` during every release, verifies that all three variants (`windows_portable`, `windows_installed`, `linux_appimage`) are present, and publishes both `update-manifest.json` and `update-manifest.json.sig`.

> **Note:** Ed25519 manifest signing verifies release integrity inside TileSet Map Maker's updater; it does **not** replace a Windows Authenticode code-signing certificate.

## 6. Pre-Release Checklist

- [ ] Updated `APP_VERSION` in `tileset_map_maker/version.py`.
- [ ] Updated `version` in `pyproject.toml` to the exact same value.
- [ ] Added matching `## [X.Y.Z]` sections in both `CHANGELOG.md` and `CHANGELOG.pl.md`.
- [ ] Verified `python3 scripts/check_i18n.py` passes with 0 errors.
- [ ] Committed and pushed to `main`.
