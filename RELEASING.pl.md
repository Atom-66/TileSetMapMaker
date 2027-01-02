**[English](RELEASING.md)** | **[Polski](RELEASING.pl.md)**

# Instrukcja zmiany wersji i publikacji wydania

Ten dokument opisuje, jak zaktualizować numer wersji aplikacji **TileSet Map Maker** i uruchomić automatyczną, dwujęzyczną publikację na GitHub Releases.

## 1. Schemat wersjonowania (SemVer)

Aplikacja korzysta z formatu `MAJOR.MINOR.PATCH` (np. `9.20.7`):

- **MAJOR** (`9.20.7` → `10.0.0`) — duże zmiany architektury, przebudowy lub zmiany niezgodne wstecz.
- **MINOR** (`9.20.7` → `9.21.0`) — nowe funkcje z zachowaniem zgodności wstecz.
- **PATCH** (`9.20.7` → `9.20.8`) — poprawki błędów i drobne usprawnienia.

> **Uwaga (Windows EXE):** `build.py` buduje metadane `VSVersionInfo` ze wszystkich 3 liczb wersji (`MAJOR.MINOR.PATCH`), dlatego dla stabilnych wydań zawsze używaj formatu trzech liczb oddzielonych kropkami (np. `9.21.0`).

## 2. Pliki do zaktualizowania

1. **`tileset_map_maker/version.py`** (główne źródło wersji dla aplikacji, okna *O programie*, `build.py` i GitHub Actions):
   ```python
   APP_VERSION = "9.20.7"
   ```
2. **`pyproject.toml`** (metadane pakietu Python — utrzymuj identyczną wartość):
   ```toml
   version = "9.20.7"
   ```
3. **`packaging/arch/PKGBUILD`** (przepis pakietu Arch — utrzymuj identyczne `pkgver`):
   ```bash
   pkgver=9.20.7
   ```
4. **`CHANGELOG.md`** oraz **`CHANGELOG.pl.md`** — dodaj pasującą sekcję `## [9.20.7] - RRRR-MM-DD` w **obu** plikach. Workflow publikacji wykorzystuje te dwa pliki do automatycznego wygenerowania dwujęzycznego opisu GitHub Release.

## 3. Wypchnięcie nowej wersji (automatyczne wydanie)

Nie musisz ręcznie tworzyć tagów Git ani ręcznie publikować wydania. Po aktualizacji powyższych plików wykonaj:

```bash
python3 scripts/check_i18n.py
git add tileset_map_maker/version.py pyproject.toml packaging/arch/PKGBUILD CHANGELOG.md CHANGELOG.pl.md
git commit -m "chore(release): bump version to 9.20.7"
git push origin main
```

Po pushu do gałęzi `main` workflow `.github/workflows/build.yml` automatycznie:

1. Odczyta `APP_VERSION` z `tileset_map_maker/version.py`.
2. Sprawdzi, czy wydanie `v9.20.7` już istnieje w GitHub Releases (jeśli istnieje — pominie budowanie).
3. Zbuduje równolegle:
   - `TileSetMapMaker-9.20.7-Windows-x86_64-Portable.exe`
   - `TileSetMapMaker-9.20.7-Windows-x86_64-Setup.exe` (instalator Inno Setup 6 zbudowany z tego samego pliku EXE)
   - `TileSetMapMaker-9.20.7-Linux-x86_64.AppImage`
   - `tileset-map-maker-9.20.7-1-x86_64.pkg.tar.zst` (pakiet Arch opakowujący zawartość AppImage)
   - `TileSetMapMaker-9.20.7-src.tar.gz`
4. Wykona weryfikację integralności paczek oraz `--smoke-test` na obu platformach i sprawdzi zawartość pakietu Arch.
5. Zweryfikuje i podpisze `SHA256SUMS.txt` (`SHA256SUMS.txt.sig`) oraz `update-manifest.json` (`update-manifest.json.sig`).
6. Wygeneruje dwujęzyczny opis wydania (English + Polski) przez `scripts/generate_release_notes.py`.
7. Utworzy tag `v9.20.7` oraz GitHub Release **TileSet Map Maker v9.20.7** (oznaczony jako **Latest**), dołączając paczki, archiwum źródłowe, `SHA256SUMS.txt`, `SHA256SUMS.txt.sig`, `update-manifest.json`, `update-manifest.json.sig` oraz pliki licencyjne (`LICENSE`, `LICENSE.pl.md`, `THIRD_PARTY_NOTICES.md`, `AUTHORS.md`).

## 4. Ręczne uruchomienie budowania i ponowienie wydania

- **Budowanie samych artefaktów (bez publikacji wydania):**  
  Wejdź w **GitHub → Actions → Build & Auto-Release Desktop Packages → Run workflow** i zostaw opcję `publish_release` odznaczoną (`false`).
- **Ponowienie nieudanego wydania:**  
  Jeżeli budowanie jednej z platform zakończyło się błędem, tag ani Release nie zostały utworzone. Po naprawie problemu wypchnij nowy commit na `main` lub uruchom workflow ręcznie z opcją `publish_release: true`.

## 5. Podpisywanie kryptograficzne dla automatycznych aktualizacji (Ed25519)

Wbudowany system automatycznych aktualizacji weryfikuje każde pobrane wydanie za pomocą podpisanego manifestu `update-manifest.json` + `update-manifest.json.sig` (Ed25519) oraz sum kontrolnych SHA-256.

Jednorazowa konfiguracja po stronie właściciela repozytorium:

1. Wygeneruj lokalnie nową parę kluczy Ed25519 (nigdy nie umieszczaj klucza prywatnego w repozytorium):
   ```bash
   python3 scripts/generate_update_manifest.py --keygen
   ```
2. Dodaj **prywatny klucz (seed hex)** jako sekret GitHub Actions o nazwie `UPDATE_SIGNING_PRIVATE_KEY` (*Settings → Secrets and variables → Actions*).
3. Wklej **klucz publiczny (public key hex)** do stałej `UPDATE_PUBLIC_KEY_HEX` w pliku `tileset_map_maker/core/updater/manifest.py` i zatwierdź zmianę.
4. Od tego momentu `.github/workflows/build.yml` automatycznie podpisuje `update-manifest.json` przy każdym wydaniu, weryfikuje obecność wszystkich trzech wariantów aktualizatora (`windows_portable`, `windows_installed`, `linux_appimage`) i publikuje zarówno `update-manifest.json`, jak i `update-manifest.json.sig`. Pakiet Arch jest publikowany jako dodatkowy zasób wydania (nie jest osobnym wariantem aktualizatora).

> **Uwaga:** Podpisywanie manifestu Ed25519 weryfikuje integralność wydania w aktualizatorze TileSet Map Maker, ale **nie** zastępuje certyfikatu podpisywania kodu Windows Authenticode.

## 6. Szybka checklista przed zmianą wersji

- [ ] Zaktualizowano `APP_VERSION` w `tileset_map_maker/version.py`.
- [ ] Zaktualizowano `version` w `pyproject.toml` oraz `pkgver` w `packaging/arch/PKGBUILD` na dokładnie tę samą wartość.
- [ ] Dodano pasujące sekcje `## [X.Y.Z]` w `CHANGELOG.md` oraz `CHANGELOG.pl.md`.
- [ ] Uruchomiono `python3 scripts/check_i18n.py` (0 błędów).
- [ ] Wykonano commit i `git push origin main`.
