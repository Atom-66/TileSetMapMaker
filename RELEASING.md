# Instrukcja zmiany wersji i publikacji wydania

Ten dokument opisuje, jak zaktualizować numer wersji aplikacji **TileSet Map Maker** i opublikować nowe wydanie na GitHub Releases.

## 1. Schemat wersjonowania (SemVer)

Aplikacja korzysta z formatu `MAJOR.MINOR.PATCH` (np. `6.0.0`):

- **MAJOR** (`6.0.0` → `7.0.0`) — duże zmiany architektury, przebudowy lub zmiany niezgodne wstecz.
- **MINOR** (`6.0.0` → `6.1.0`) — nowe funkcje z zachowaniem zgodności wstecz.
- **PATCH** (`6.0.0` → `6.0.1`) — poprawki błędów i drobne usprawnienia.

> **Uwaga (Windows EXE):** `build.py` buduje metadane `VSVersionInfo` ze wszystkich 3 liczb wersji (`MAJOR.MINOR.PATCH`), dlatego dla stabilnych wydań zawsze używaj formatu trzech liczb oddzielonych kropkami (np. `6.1.0`).

## 2. Pliki do zaktualizowania

Numer wersji zmienia się w **dwóch** plikach:

1. **`tileset_map_maker/version.py`** (główne źródło wersji dla aplikacji, okna *O programie*, `build.py` i GitHub Actions):
   ```python
   APP_VERSION = "6.1.0"
   ```
2. **`pyproject.toml`** (metadane pakietu Python — utrzymuj identyczną wartość):
   ```toml
   version = "6.1.0"
   ```

Wszystkie pozostałe miejsca (okno *O programie*, nazwa archiwum źródłowego GPL, metadane pliku `.exe`, tag `v6.1.0` i nazwa wydania w GitHub Releases) pobierają numer wersji automatycznie z `tileset_map_maker/version.py`.

## 3. Wypchnięcie nowej wersji (automatyczne wydanie)

Nie musisz ręcznie tworzyć tagów Git ani ręcznie publikować wydania. Po zmianie wersji w obu plikach wykonaj:

```bash
git add tileset_map_maker/version.py pyproject.toml
git commit -m "chore(release): bump version to 6.1.0"
git push origin main
```

Po pushu do gałęzi `main` workflow `.github/workflows/build.yml` automatycznie:

1. Odczyta `APP_VERSION` z `tileset_map_maker/version.py`.
2. Sprawdzi, czy wydanie `v6.1.0` już istnieje w GitHub Releases (jeśli istnieje — pominie budowanie).
3. Zbuduje równolegle:
   - `TileSetMapMaker-6.1.0-Windows-x86_64.exe`
   - `TileSetMapMaker-6.1.0-Linux-x86_64.AppImage`
   - `TileSetMapMaker-6.1.0-src.tar.gz`
4. Wykona podstawową weryfikację obu paczek oraz `--smoke-test`.
5. Utworzy tag `v6.1.0` oraz GitHub Release **TileSet Map Maker v6.1.0** (oznaczony jako **Latest**), dołączając paczki, `SHA256SUMS.txt` oraz pliki licencyjne (`LICENSE`, `THIRD_PARTY_NOTICES.md`, `AUTHORS.md`).

## 4. Ręczne uruchomienie budowania / ponowienie wydania

- **Budowanie samych artefaktów (bez publikacji wydania):**  
  Wejdź w **GitHub → Actions → Build & Auto-Release Desktop Packages → Run workflow** i zostaw opcję `publish_release` odznaczoną (`false`).
- **Ponowienie nieudanego wydania:**  
  Jeżeli budowanie jednej z platform zakończyło się błędem, tag ani Release nie zostały utworzone. Po naprawie problemu wystarczy wypchnąć nowy commit na `main` lub uruchomić workflow ręcznie z zaznaczoną opcją `publish_release: true`.

## 5. Szybka checklista przed zmianą wersji

- [ ] Zaktualizowano `APP_VERSION` w `tileset_map_maker/version.py`.
- [ ] Zaktualizowano `version` w `pyproject.toml` na dokładnie tę samą wartość.
- [ ] (Opcjonalnie) Uruchomiono lokalnie `QT_QPA_PLATFORM=offscreen python3 run_app.py --smoke-test`.
- [ ] Wykonano commit i `git push origin main`.
- [ ] Sprawdzono w zakładce **Actions** i **Releases**, że paczki Windows, Linux oraz archiwum źródłowe zostały opublikowane.
