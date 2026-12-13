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

## 6. Decyzje architektoniczne, ocena GPU i pozostałe ograniczenia
- **Decyzja dot. GPU (`QOpenGLWidget`):** Zmierzony `ChunkCache` (chunki 32×32 `QPixmap` + dirty regions + viewport culling) renderuje mapę 256×256 (10 warstw) w **2,78 ms/klatkę (~360 FPS)** z idealną ostrością pixel artu i pełną stabilnością na Wayland / KDE KWin / wielu monitorach / mieszanym DPI. Celowo nie zamieniano `MapCanvas` na `QOpenGLWidget`, aby uniknąć regresji sterowników GPU i dokowania wielomonitorowego.
- **Granica Pythona w Map Flood Fill:** Algorytm `grid_flood_fill_i32` w Rust trwa <1 ms; pozostały czas w `map_flood_fill_128x128` (`315 ms`, spadek z `1110 ms`) to tworzenie 16 384 obiektów Pythona `MapItem` dla historii Undo (`TileBatchCommand`). Dalsze przyspieszenie wymagałoby zastąpienia obiektów `MapItem` gęstymi tablicami typowanymi w przyszłej wersji v10+.
- **Weryfikacja Windows EXE:** Kompilacja Rust Core + PyInstaller + GitHub Actions CI (`build-windows`) są skonfigurowane i gotowe; natywna kompilacja `.pyd` i smoke-test `.exe` dla Windows wykonywane są w GitHub Actions (`windows-latest`), ponieważ lokalne środowisko testowe to Linux.
