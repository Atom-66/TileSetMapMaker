# AGENTS.md — Project Development Rules

## Mandatory Bilingualism (English + Polish)

**English** is the default/primary language of TileSet Map Maker, and **Polish (Polski)** is a first-class, complete language version.

**No user-facing feature or change is considered complete if its user-visible text exists in only one language.**

### Required for Every Feature / PR
1. **Application UI (`tileset_map_maker/core/localization.py`):**
   - Never hardcode user-visible strings in UI widgets, dialogs, tooltips, menus, notifications, or status messages.
   - Always use `tr("key")` and add matching entries to **both** `TRANSLATIONS["en"]` and `TRANSLATIONS["pl"]` with identical `{param}` placeholders.
   - Keep `DEFAULT_LANGUAGE = "en"`.
2. **Documentation Pairs:**
   - Keep paired English and Polish documents synchronized:
     - `README.md` ↔ `README.pl.md`
     - `CHANGELOG.md` ↔ `CHANGELOG.pl.md`
     - `CONTRIBUTING.md` ↔ `CONTRIBUTING.pl.md`
     - `RELEASING.md` ↔ `RELEASING.pl.md`
     - `SECURITY.md` ↔ `SECURITY.pl.md`
   - Keep the `**[English](...)** | **[Polski](...)**` switcher at the top of each document.
   - Never modify the binding English `LICENSE` file; keep legal explanations in `LICENSE.pl.md` clearly marked as non-binding.
3. **Bilingual Releases:**
   - Before bumping `APP_VERSION` (`tileset_map_maker/version.py` & `pyproject.toml`), always add matching `## [X.Y.Z] - YYYY-MM-DD` entries to **both** `CHANGELOG.md` and `CHANGELOG.pl.md`.
   - `scripts/generate_release_notes.py` builds bilingual GitHub Release descriptions directly from those changelogs.
4. **Consistent Terminology:**
   - Use consistent EN ↔ PL terms across app UI, docs, and changelogs:
     - `Tileset Preview` ↔ `Podgląd tilesetu`
     - `Tileset Library` ↔ `Biblioteka tilesetów`
     - `Tools` ↔ `Narzędzia`
     - `Layers` ↔ `Warstwy`
     - `Properties` ↔ `Właściwości`
     - `History` ↔ `Historia`
     - `Minimap` ↔ `Minimapa`
     - `Workspace` ↔ `Przestrzeń robocza`
     - `Paths` ↔ `Ścieżki`
     - `Randomizer` ↔ `Losowe warianty`
     - `Appearance` ↔ `Wygląd`
5. **Technical Code Standard:**
   - Keep class names, function names, variables, translation keys, config keys, and technical comments in English.
   - Do not rename existing public APIs, config keys, or file formats solely for linguistic reasons if it would break backward compatibility.
6. **Verification:**
   - Always run `python3 scripts/check_i18n.py` before committing.
