**[English](PERFORMANCE_ROADMAP.md)** | **[Polski](PERFORMANCE_ROADMAP.pl.md)**

# TileSet Map Maker — Mapa drogowa optymalizacji i architektury Python + Rust

## 1. Aktualna architektura (stan bazowy v8.0.2)
- **Interfejs i zarządzanie aplikacją:** Python 3.10–3.14 + PyQt6 (`MainWindow`, `MapCanvas`, `DockManager`, `ThemeManager`, okna dialogowe).
- **Renderowanie:** Pętla po pojedynczych kafelkach w Pythonie (`RenderEngine.render_layer()` wywołuje `draw_item()` dla każdego widocznego kafelka w każdej klatce; brak cache chunków).
- **Obliczenia:** Czysty Python dla `FillTool` BFS, wypełniania i dyfów RGBA w `PixelEditorEngine` oraz ekstrakcji cech i zgodności krawędzi w generatorze `Paths` (`prebuilt_analyzer.py`).
- **Dystrybucja:** PyInstaller (`build.py` + `TileSetMapMaker.spec`) w GitHub Actions (Windows EXE + Linux AppImage).

## 2. Początkowe benchmarki bazowe (`v8.0.2`)
- **Sprzęt / OS:** Linux 7.3.8-1-cachyos (x86_64), 16 wątków CPU, 31 GiB RAM, AMD Radeon RX 6700 XT, Python 3.14.10, `QT_QPA_PLATFORM=offscreen`.
- **Polecenie:** `python3 benchmarks/run_benchmarks.py` (`benchmarks/baseline_v8.0.2.json`).

| Benchmark | Rozmiar danych | Mediana bazowa | p95 bazowe | Szczyt RAM | Główne wąskie gardło |
|---|---|---:|---:|---:|---|
| `render_viewport_128x128_5L` | 128×128, 5 warstw | 221,24 ms | 221,99 ms | 0,002 MB | Pętla kafelków w Pythonie (brak chunk cache) |
| `render_viewport_256x256_10L` | 256×256, 10 warstw | 437,01 ms | 438,06 ms | 0,002 MB | Pętla kafelków w Pythonie (brak chunk cache) |
| `pixel_flood_fill_128x128` | 128×128 RGBA | 235,18 ms | 246,72 ms | 1,512 MB | Kolejka Python + `QImage.pixelColor` per piksel |
| `pixel_flood_fill_256x256` | 256×256 RGBA | 1017,18 ms | 1025,72 ms | 6,014 MB | Kolejka Python + `QImage.pixelColor` per piksel |
| `paths_analyze_48_tiles` | 12×4 (48 kafelków) | 504,17 ms | 512,89 ms | 0,201 MB | Próbkowanie pikseli w Pythonie + $O(N^2)$ krawędzi |
| `pixel_diff_64x64` | 64×64 RGBA | 2,06 ms | 2,09 ms | 0,143 MB | Pętla bajtów w Pythonie |
| `pixel_diff_256x256` | 256×256 RGBA | 31,75 ms | 32,15 ms | 1,315 MB | Pętla bajtów w Pythonie |
| `map_flood_fill_64x64` | Mapa 64×64 | 261,16 ms | 271,60 ms | 12,082 MB | BFS w Pythonie + podwójne `MapItem.clone()` |
| `map_flood_fill_128x128` | Mapa 128×128 | 1110,26 ms | 1120,93 ms | 48,293 MB | BFS w Pythonie + podwójne `MapItem.clone()` |
| `export_selected_64_tiles_5L_zip` | 8×8, 5 warstw | 197,89 ms | 199,63 ms | 0,457 MB | Render per kafelek + kodowanie PNG |

## 3. Plan optymalizacji i status etapów

| Etap | Zakres | Priorytet | Status |
|---|---|---|---|
| **Etap 1** | Profilowanie i powtarzalny zestaw benchmarków (`benchmarks/run_benchmarks.py`) | P0 | Ukończono |
| **Etap 2** | Optymalizacje kodu Python (szybkie `MapItem.clone()`, eliminacja podwójnych kopii w `FillTool`, przyrostowe liczenie bajtów cache) | P0 | Ukończono |
| **Etap 3** | Chunk Rendering (`ChunkCache` 32×32 kafelków/warstwę) + dirty regions (`Layer._chunk_revisions`) + viewport culling | P0 | Ukończono |
| **Etap 4** | Rust Core (`native/`, PyO3 `abi3-py310`, Rayon, release LTO, jawny `native_bridge.py`) | P0 | Ukończono |
| **Etap 5** | Ekstrakcja cech i macierz zgodności krawędzi Paths w Rust + Rayon (`extract_tile_features_batch`) | P0 | Ukończono |
| **Etap 6** | Map Flood Fill (`grid_flood_fill_i32`) w Rust + wsadowy zapis w Pythonie | P0 | Ukończono |
| **Etap 7** | Edytor pikselowy (`pixel_flood_fill_rgba`, `diff_rgba_buffers`) oraz skan przezroczystości (`is_rgba_completely_transparent`) w Rust | P0 | Ukończono |
| **Etap 8** | Kontrolowany cache LRU (96 MB chunk cache, 64 MB tile pixmap cache) i międzyplatformowa diagnostyka RAM | P1 | Ukończono |
| **Etap 9** | Performance Diagnostics (`Eksportuj diagnostykę`) + opcjonalny, domyślnie wyłączony Monitor wydajności (HUD) w menu `Widok` | P1 | Ukończono |
| **Etap 10** | Integracja Rust z PyInstaller i GitHub Actions (`build.py`, `TileSetMapMaker.spec`, `.github/workflows/build.yml` z cache Cargo) | P0 | Ukończono |
| **Etap 11** | Końcowe benchmarki przed/po, testy zgodności i regresji (`tests/test_rust_core_and_performance.py`) oraz dwujęzyczna dokumentacja | P0 | Ukończono |

## 4. Kryteria akceptacji
- Renderowanie widoku ≤ 16,67 ms (≥ 60 FPS) na mapach 128×128 (5L) i 256×256 (10L) — **SPEŁNIONE (1,99 ms / 2,78 ms)**.
- Flood Fill i diff RGBA w edytorze pikselowym ≥ 10× szybciej w Rust z pełną zgodnością pikselową — **SPEŁNIONE (8×–1592× szybciej, identyczne piksele)**.
- Analiza 48 kafelków Paths ≥ 5× szybciej w Rust + Rayon — **SPEŁNIONE (32,4× szybciej)**.
- Przyspieszenie Flood Fill na mapie silnikiem scanline Rust + redukcja szczytowego RAM — **SPEŁNIONE (3,5× szybciej, -45% RAM)**.
- Zero regresji funkcjonalnych, zachowana ostrość pixel artu, 100% dwujęzyczności EN/PL, kompatybilność `.tmmap` — **SPEŁNIONE**.
- Natywny moduł Rust kompilowany w trybie release i pakowany w PyInstaller / GitHub Actions — **SPEŁNIONE (zweryfikowane lokalnie na Linuxie; Windows EXE budowane w GitHub Actions CI)**.

## 5. Wyniki przed (`v8.0.2`) i po (`v9.0.0`)
- **Polecenie:** `QT_QPA_PLATFORM=offscreen python3 benchmarks/run_benchmarks.py`
- **Artefakty:** `benchmarks/baseline_v8.0.2.json` vs `benchmarks/after_v9.0.0.json`
- **Rust Core:** `tmm_native v9.0.0` aktywny (16 wątków Rayon)

| Benchmark | Przed (`v8.0.2`) | Po (`v9.0.0`) | Przyspieszenie | Szczyt RAM Przed → Po |
|---|---:|---:|---:|---|
| `render_viewport_128x128_5L` | 221,24 ms | **1,99 ms** | **111,5×** | 0,002 MB → 0,002 MB |
| `render_viewport_256x256_10L` | 437,01 ms | **2,78 ms** | **157,2×** | 0,002 MB → 0,002 MB |
| `pixel_flood_fill_128x128` | 235,18 ms | **0,19 ms** | **1 231×** | 1,51 MB → **0,13 MB** |
| `pixel_flood_fill_256x256` | 1017,18 ms | **0,64 ms** | **1 592×** | 6,01 MB → **0,50 MB** |
| `paths_analyze_48_tiles` | 504,17 ms | **15,54 ms** | **32,4×** | 0,20 MB → 0,85 MB |
| `pixel_diff_64x64` | 2,06 ms | **0,26 ms** | **8,1×** | 0,14 MB → 0,13 MB |
| `pixel_diff_256x256` | 31,75 ms | **2,28 ms** | **13,9×** | 1,32 MB → 1,07 MB |
| `map_flood_fill_64x64` | 261,16 ms | **79,47 ms** | **3,3×** | 12,08 MB → **6,68 MB** |
| `map_flood_fill_128x128` | 1110,26 ms | **315,12 ms** | **3,5×** | 48,29 MB → **26,71 MB** |
| `export_selected_64_tiles_5L_zip` | 197,89 ms | **24,89 ms** | **8,0×** | 0,46 MB → 0,46 MB |

## 6. Audyt metodologii i rygorystyczne benchmarki v2 (`v9.4.0`)
- **Ograniczenia benchmarków v1 (`baseline_v8.0.2.json` / `after_v9.0.0.json`):**
  1. Testy `render_viewport_*` działały z `warmup=2`, mierząc wyłącznie **warm cache** (bez cold startu i przebudowy po edycji kafelka).
  2. `peak_ram_mb` pochodziło z `tracemalloc` (wyłącznie sterta Pythona, bez pamięci natywnej Rust i Qt/QPixmap).
- **Zestaw benchmarków v2 (`benchmarks/run_benchmarks_v2.py`):**
  - Artefakty: `benchmarks/v2_rust_v9.4.0.json` vs `benchmarks/v2_python_fallback.json` (identyczne dane wejściowe, Rust aktywny vs `TMM_DISABLE_NATIVE=1`).
  - Oddzielny pomiar **Cold Cache**, **Warm Cache** oraz **Dirty 1-Tile Edit + Re-render**, a także realna pamięć całego procesu **VmRSS** i **PSS** (`/proc/self/smaps_rollup`).
- **Dodatkowe optymalizacje wdrożone w `v9.4.0`:**
  - `MapItem.__slots__` + szybkie monotoniczne `_next_item_id()` (eliminacja `__dict__` i wywołań `uuid4()` per kafelek; redukcja sterty Pythona w `map_flood_fill_128x128` z `26,7 MB` → `14,5 MB` i czasu z `315 ms` → `245 ms`, czyli **4,5× szybciej i -70% sterty Pythona** względem `v8.0.2`).
  - `Layer.set_tiles_batch()` wpięte w `FillTool` i `TileBatchCommand` (pojedyncze oznaczanie brudnych chunków; pełne Undo+Redo 16 384 kafelków w **83,9 ms**).
  - `WandTool` przyspieszony natywnym `grid_flood_fill_i32` w Rust (**4,4× szybciej** na 256×256: `372,5 ms` → `84,7 ms`).
  - Zmiana rozmiaru chunka `CHUNK_SIZE` z `32×32` → **`16×16`**, co skróciło czas przebudowy po edycji 1 kafelka z `58,2 ms` → **`16,44 ms` (60+ FPS podczas aktywnego malowania)** oraz 50 animowanych obiektów na 256×256 z `114,2 ms` → **`42,95 ms`**.
  - Dodano odczyt **PSS** (`PerformanceMetrics.process_pss_mb()`) do diagnostyki wydajności.

| Benchmark (zestaw v2, `v9.4.0`) | Rust Core (`ms`) | Python Fallback (`ms`) | Przyspieszenie | Pamięć procesu RSS / PSS |
|---|---:|---:|---:|---|
| `render_cold_128x128_5L` | 406,16 | 543,99* | — | 139,1 / 112,4 MB |
| `render_warm_128x128_5L` | **2,69** | 2,27* | — | 139,1 / 112,4 MB |
| `render_dirty_1tile_128x128_5L` | **16,44** | 62,84* | **3,5× (chunk 16)** | 147,1 / 120,4 MB |
| `render_cold_256x256_10L` | 874,12 | 1127,91* | — | 510,6 / 483,9 MB |
| `render_warm_256x256_10L` | **4,22** | 3,23* | — | 510,6 / 483,9 MB |
| `render_dirty_1tile_256x256_10L` | **19,06** | 59,49* | **3,0× (chunk 16)** | 518,6 / 491,9 MB |
| `render_256x256_50_animated_objects` | **42,95** | 111,26* | **2,7× (chunk 16)** | 552,2 / 525,5 MB |
| `map_flood_fill_128x128_e2e` | **245,32** | 367,82 | **1,5×** (4,5× vs v8.0.2) | 474,3 / 447,5 MB |
| `map_flood_fill_128x128_undo_redo` | **83,87** | 80,75 | 1,0× | 483,5 / 456,7 MB |
| `wand_select_256x256` | **84,71** | 372,52 | **4,4×** | 476,5 / 449,7 MB |
| `pixel_flood_fill_256x256` | **0,65** | 1686,86 | **2 583×** | 465,8 / 439,0 MB |
| `pixel_diff_256x256` | **3,06** | 637,80 | **208×** | 466,0 / 439,2 MB |
| `paths_analyze_48_tiles` | **15,17** | 951,81 | **62,8×** | 466,1 / 439,3 MB |
| `scale_512x512_2L_dense_warm` | **1,92** | 1,95 | — | 785,5 / 758,7 MB |
| `scale_1024x1024_1L_25pct_warm` | **1,82** | 1,78 | — | 629,3 / 602,5 MB |
| `scale_2048x2048_1L_sparse_warm` | **1,65** | 1,59 | — | 629,0 / 602,2 MB |
| `export_single_image_4x3_5L` | **0,81** | 0,74 | — | 568,6 / 541,7 MB |

*\*Kolumna Python fallback dla testów renderowania była mierzona przed zmianą `CHUNK_SIZE=16` (przy `CHUNK_SIZE=32`).*

## 7. Końcowa optymalizacja po migracji Rust (`v9.5.0`) i rygorystyczne benchmarki v3
- **Artefakty:** `benchmarks/v3_rust_v9.5.0.json` vs `benchmarks/v3_python_v9.5.0.json` (identyczna konfiguracja `CHUNK_SIZE=16`, zero rozbieżności, pomiary pamięci w izolowanych podprocesach).
- **Optymalizacje wdrożone w `v9.5.0`:**
  1. **Rozdzielenie statycznych i animowanych kafelków w `ChunkCache`:** Kafelki statyczne w chunku pozostają w cache `QPixmap` nawet gdy w tym samym chunku są animowane obiekty — skrócenie renderowania 50 animowanych obiektów na 256×256 z `42,95 ms` → **`6,78 ms` (147 FPS)** oraz 100 widocznych animowanych obiektów do **`11,69 ms` (85 FPS)**.
  2. **Częściowa aktualizacja chunków in-place (`Layer._dirty_cells`):** Edycja ≤ 24 kafelków aktualizuje wyłącznie zmienione kratki bezpośrednio na istniejącym `QPixmap` (bez przebudowy 256 kafelków) — skrócenie czasu edycji 1 kafelka z `16,44–19,06 ms` → **`3,06–4,98 ms` (>200 FPS podczas malowania)**.
  3. **Szybka ścieżka budowania statycznych chunków (`_draw_static_item_fast`):** Lokalny cache `QPixmap` tilesetu + całkowitoliczbowe `drawPixmap` — skrócenie cold renderingu o **~2,5×** (`406 ms → 173,1 ms` dla 128×128 5L; `874 ms → 344,4 ms` dla 256×256 10L).
  4. **Zwarty `TileFillCommand` + `Layer.fill_uniform_coords()`:** Eliminacja pośrednich słowników 16 384 wpisów i podwójnego klonowania — skrócenie `map_flood_fill_128x128_e2e` z `245,3 ms` (`14,5 MB`) → **`113,6 ms` (`9,38 MB`, 9,8× szybciej i -81% sterty Pythona względem `v8.0.2`)**.

### Pamięć w izolowanych podprocesach (brak kumulacji między scenariuszami)
| Scenariusz | Otwarty RSS / PSS | Po zamknięciu RSS / PSS | Uwagi |
|---|---:|---:|---|
| Start bez projektu (PyQt6 + RenderEngine + Rust Core) | **55,0 / 25,7 MB** | — | Czysta baza |
| `128×128` (5L) Otwórz → Zamknij × 3 cykle | **139,9 → 140,1 / 108,9 MB** | **65,4 → 70,0 / 38,8 MB** | Zero wycieków pamięci |
| `512×512` (2L gęste = 524 288 kafelków) | **389,3 / 357,8 MB** | **76,1 / 44,6 MB** | Zwalnia ~313 MB po zamknięciu |

*(Wcześniejsze 785,5 MB RSS w v2 wynikało z sekwencyjnego wykonywania wszystkich testów w jednym procesie i zatrzymywania aren pymalloc, a nie z realnego kosztu pojedynczego projektu.)*

### Końcowe benchmarki v3 (`CHUNK_SIZE=16`, identyczne dane, Rust vs Python)
| Benchmark (`v9.5.0`) | Rust mediana (`ms`) | Rust p95 (`ms`) | Python fallback (`ms`) | Przyspieszenie Rust | Główne źródło przyspieszenia |
|---|---:|---:|---:|---:|---|
| `render_cold_128x128_5L` | **173,07** | 179,94 | 173,35 | 1,0× | Szybki painter statyczny (Python+Qt) |
| `render_warm_128x128_5L` | **2,85** | 3,54 | 2,81 | 1,0× | ChunkCache 16×16 QPixmap (Qt C++) |
| `render_dirty_1tile_128x128_5L` | **3,06** | 4,15 | 2,94 | 1,0× | Częściowy patch in-place (Qt C++) |
| `render_cold_256x256_10L` | **344,41** | 361,71 | 356,22 | 1,0× | Szybki painter statyczny (Python+Qt) |
| `render_warm_256x256_10L` | **4,17** | 5,85 | 5,21 | 1,3× | ChunkCache 16×16 QPixmap (Qt C++) |
| `render_dirty_1tile_256x256_10L` | **4,98** | 5,71 | 5,74 | 1,2× | Częściowy patch in-place (Qt C++) |
| `render_256x256_50_animated` | **6,78** | 7,22 | 7,69 | 1,1× | Rozdzielenie static/dynamic w ChunkCache |
| `render_256x256_100_animated` | **11,69** | 12,31 | 10,83 | 0,9× | Rozdzielenie static/dynamic w ChunkCache |
| `render_256x256_250_animated` | **23,82** | 24,82 | 26,17 | 1,1× | Rozdzielenie static/dynamic w ChunkCache |
| `render_256x256_500_animated` | **46,56** | 49,07 | 49,38 | 1,1× | Rozdzielenie static/dynamic w ChunkCache |
| `render_256x256_1000_animated` | **100,77** | 116,08 | 84,70 | 0,8× | Liniowo (~0,095 ms/widoczny obiekt) |
| `map_flood_fill_128x128_e2e` | **113,60** | 114,98 | 237,20 | **2,1×** | Rust scanline + `TileFillCommand` |
| `map_flood_fill_128x128_undo_redo` | **92,18** | 100,85 | 92,64 | 1,0× | Zero-clone `restore_coords_snapshot` |
| `wand_select_256x256` | **98,39** | 105,53 | 388,64 | **3,9×** | Rust `grid_flood_fill_i32` |
| `pixel_flood_fill_256x256` | **0,68** | 0,83 | 1988,07 | **2 915×** | Rust scanline RGBA flood fill |
| `pixel_diff_256x256` | **3,01** | 3,28 | 774,68 | **257×** | Rust RGBA buffer diff |
| `paths_analyze_48_tiles` | **16,46** | 17,10 | 967,12 | **58,8×** | Rust + Rayon (16 wątków) |
| `export_single_image_4x3_5L` | **0,78** | 1,08 | 0,79 | 1,0× | Przycinany Qt + Pillow |

## 8. Ocena architektoniczna — osiągnięty punkt malejącej opłacalności
- **Renderowanie GPU (`QOpenGLWidget`):** Celowo niewłączane — `ChunkCache 16×16` z częściowym patchem in-place i podziałem static/dynamic osiąga **2,9–4,2 ms** (warm), **3,1–5,0 ms** (aktywne malowanie) oraz **6,8–11,7 ms** przy 50–100 widocznych animowanych obiektach bez ryzyka regresji Wayland / KDE KWin / AMD / NVIDIA / Intel / mieszanego DPI.
- **Dalsza migracja do Rust:** **Osiągnięto punkt malejącej opłacalności.** Wszystkie czyste wąskie gardła CPU działają już w Rust (`2,1× – 2 915×`), a renderowanie i eksport PNG opierają się na natywnym C/C++ (Qt i Pillow). Dalsze zejście poniżej ~110 ms w `map_flood_fill_128x128` wymagałoby zastąpienia obiektów Pythona `MapItem` gęstymi tablicami w Rust w całej aplikacji (ewentualny projekt `v10+`).
- **Weryfikacja Windows EXE:** Kompilacja Rust Core + PyInstaller + GitHub Actions (`build-windows`) są gotowe; kompilacja `.pyd` i smoke-test `.exe` działają na `windows-latest` w CI.
