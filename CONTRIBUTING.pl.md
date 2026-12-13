**[English](CONTRIBUTING.md)** | **[Polski](CONTRIBUTING.pl.md)**

# Współtworzenie projektu (Contributing)

Dziękujemy za zainteresowanie rozwojem **TileSet Map Maker**!

## Licencja wkładu

Własny kod źródłowy projektu **TileSet Map Maker** jest udostępniany na licencji **GNU General Public License v2.0 or later (`GPL-2.0-or-later`)** — pełny tekst znajduje się w pliku [LICENSE](LICENSE) (niewiążące polskie objaśnienie: [LICENSE.pl.md](LICENSE.pl.md)).

Zgłaszając Pull Request lub łatkę (patch), potwierdzasz, że:

1. Masz prawo udostępnić przekazywany kod lub zasoby na warunkach licencji `GPL-2.0-or-later` (lub kompatybilnej licencji permisywnej, np. MIT / BSD, wyraźnie wskazanej w opisie).
2. Nie dodajesz do repozytorium plików, grafik, czcionek ani bibliotek o nieznanym pochodzeniu lub niekompatybilnej licencji.
3. Każdy nowy własny plik źródłowy zawiera nagłówek SPDX:

```python
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (C) <ROK> <Twoje imię/nick lub Atom-66>
```

## Obowiązkowa dwujęzyczność (English i Polski)

Każda zmiana widoczna dla użytkownika musi być kompletna w **obu językach — angielskim (domyślnym) i polskim**:

1. Dodaj wszystkie nowe teksty interfejsu do obu słowników (`"en"` i `"pl"`) w `tileset_map_maker/core/localization.py`.
2. Zaktualizuj obie wersje językowe dokumentacji (`README.md` / `README.pl.md`, `CHANGELOG.md` / `CHANGELOG.pl.md` itd.).
3. Przed wysłaniem Pull Requesta uruchom szybką kontrolę kompletności tłumaczeń:

```bash
python3 scripts/check_i18n.py
```

## Zależności i zasoby zewnętrzne

Przed dodaniem nowej biblioteki lub zasobu (np. ikony, czcionki, grafiki przykładowej):

1. Zweryfikuj zgodność jej licencji z `GPL-2.0-or-later` (oraz z `GPL-3.0` dla binariów budowanych z PyQt6).
2. Zaktualizuj plik [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) oraz [LICENSE_AUDIT.md](LICENSE_AUDIT.md).
3. Uruchom automatyczną kontrolę licencji:

```bash
python3 scripts/check_licenses.py
```

## Testy przed zgłoszeniem zmian

```bash
python3 scripts/check_i18n.py
QT_QPA_PLATFORM=offscreen python3 run_app.py --smoke-test
python3 scripts/run_tests_parallel.py
python3 scripts/check_licenses.py
```

Równoległy runner uruchamia każdy moduł unittest w osobnym procesie, aby uniknąć
współdzielenia stanu Qt między modułami. Użyj `--workers N`, aby ograniczyć
równoległość.

## Niezależność projektu

TileSet Map Maker jest niezależnym projektem open source. Prosimy nie kopiować kodu, znaków towarowych, logotypów ani materiałów zastrzeżonych z innych edytorów (w tym z Tiled Map Editor).
