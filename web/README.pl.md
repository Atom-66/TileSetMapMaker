**[English](README.md)** | **[Polski](README.pl.md)**

# TileSet Map Maker — strona projektu

Statyczny landing page **TileSet Map Maker**, publikowany pod adresem [https://tsmm.atomicmc.pl](https://tsmm.atomicmc.pl). Strona mieszka w `web/` jako osobny projekt Astro, żeby edytor desktopowy, jego pakowanie w Pythonie i `APP_VERSION` pozostały niezależne.

## Wymagania

- Node.js **22.23.4 lub nowszy** (wymóg silnika Astro 7) oraz npm 9.6.5+
- Bez backendu, bazy danych, zmiennych środowiskowych i sekretów

## Praca lokalna

```bash
cd web
npm ci
npm run dev          # http://localhost:4321
npm run check        # kontrola typów Astro + parzystość treści EN/PL
npm run build        # statyczny wynik w web/dist/
npm run preview      # podgląd builda produkcyjnego
```

| Skrypt | Działanie |
| --- | --- |
| `npm run dev` | Lokalny serwer deweloperski z hot reloadem |
| `npm run check` | `astro check`, a potem `check:locales` |
| `npm run check:locales` | Sprawdza identyczne klucze EN/PL, równe długości tablic i brak pustych stringów |
| `npm run build` | Generuje statyczne HTML/CSS/JS w `dist/` |
| `npm run preview` | Serwuje `dist/` lokalnie |

## Struktura

```text
web/
  astro.config.mjs          # adres strony, static output, trailing slashes, sitemap
  public/
    favicon.svg, icon-*.png, apple-touch-icon.png, site.webmanifest
    robots.txt, _headers    # _headers wykorzystuje Cloudflare Pages
    og/og-en.png, og-pl.png # karty Open Graph 1200×630
  scripts/check-locales.mjs
  src/
    content/types.ts        # kontrakt SiteContent
    content/en.ts, pl.ts    # wszystkie widoczne teksty, meta, alt i aria-label
    content/shared.ts       # adresy URL, identyfikatory sekcji, komendy źródłowe
    i18n/routes.ts          # ścieżki językowe, absolutne URL-e, linki README
    i18n/icons.ts           # mapowanie ikon funkcji
    layouts/BaseLayout.astro # head, SEO, JSON-LD, skip link
    pages/index.astro       # EN: /
    pages/pl/index.astro    # PL: /pl/
    pages/404.astro         # dwujęzyczna, noindex
    components/             # Header, Hero, Features, Showcase, QuickStart, Footer…
    styles/                 # global.css + style sekcji, tokeny w base.css
```

## Treść i tłumaczenia

- Wszystkie widoczne teksty — nawigacja, opisy, chipy, `alt`, `aria-label`, tytuły i opisy meta, 404 oraz komunikaty przycisków kopiowania — trafiają do **obu** plików `src/content/en.ts` i `src/content/pl.ts`, zgodnie z typem `SiteContent`.
- Nie wpisuj stringów na sztywno w komponentach. Adresy URL, komendy i identyfikatory sekcji wspólne dla obu języków są w `src/content/shared.ts`.
- Po zmianie treści uruchom `npm run check`. Kontrola kończy się błędem przy brakującym kluczu, innej długości tablicy lub pustym stringu w którymkolwiek języku.
- Oficjalna nazwa produktu to **TileSet Map Maker** (zgodnie z `tileset_map_maker/version.py` i README repozytorium); `TileSetMapMaker` to nazwa repozytorium.
- Fakty i opisy funkcji pochodzą z `README.md` / `README.pl.md`. Nowe treści muszą być rzeczowe i aktualizowane w obu językach jednocześnie.
- Przyciski pobierania prowadzą do `https://github.com/Atom-66/TileSetMapMaker/releases/latest`, więc strona nie wymaga aktualizowania numeru wersji.

## Ilustracja Showcase i prawdziwe zrzuty ekranu

W repozytorium nie ma jeszcze zrzutów ekranu aplikacji. Rama Showcase renderuje autorską, pixel-artową mapę SVG z `MapArtwork.astro` wewnątrz `EditorIllustration.astro`, a podpis wprost informuje, że to ilustracja. Kadr w hero korzysta z tej samej grafiki.

Aby podmienić ilustrację Showcase na prawdziwy zrzut ekranu:

1. Dodaj obraz **1600 × 1000** (16:10, najlepiej WebP lub AVIF) do `public/media/`, np. `public/media/showcase.webp`.
2. W **obu** plikach `src/content/en.ts` i `src/content/pl.ts` ustaw:
   - `showcase.preview.image` na `'/media/showcase.webp'`;
   - `showcase.preview.imageAlt` na opisowy, przetłumaczony tekst alternatywny;
   - `showcase.preview.caption` na tekst, który nie nazywa już sceny ilustracją.
3. Uruchom `npm run check && npm run build` i sprawdź sekcję Showcase na desktopie oraz mobile.

Ustawienie `image: null` i `imageAlt: null` w obu plikach przywraca ilustrację. Rama edytora (pasek tytułu, narzędzia, dok) zostaje wokół obu wersji; zrzut ekranu ładuje się leniwie poniżej pierwszego ekranu.

## SEO i grafiki społecznościowe

- `BaseLayout.astro` generuje przetłumaczone tytuły, opisy, adresy canonical, `hreflang` (`en`, `pl`, `x-default`), tagi Open Graph i Twitter oraz JSON-LD (`SoftwareApplication`, `WebSite`).
- Wszystkie absolutne adresy używają `https://tsmm.atomicmc.pl`; wartość `site` w Astro jest ustawiona w `astro.config.mjs`. Nie dodawaj ścieżki `base`.
- Karty Open Graph to `public/og/og-en.png` i `public/og/og-pl.png` (PNG 1200 × 630). Przy zmianie hasła lub stylu wizualnego podmień oba pliki na spójne PNG 1200 × 630 w tej samej palecie i fontach.
- `@astrojs/sitemap` zapisuje `sitemap-index.xml`; `public/robots.txt` wskazuje ten plik. Przy zmianie tras zaktualizuj oba.
- Strona 404 jest dwujęzyczna, zawiera linki do obu wersji językowych i ma oznaczenie `noindex, follow`.

## Wdrożenie pod `tsmm.atomicmc.pl`

### Cloudflare Pages (zalecane)

1. W Cloudflare Pages wybierz **Connect to Git** i wskaż `Atom-66/TileSetMapMaker`.
2. Użyj gałęzi produkcyjnej, z której wdrażasz stronę (np. `main`), i ustaw:
   - **Root directory:** `web`
   - **Build command:** `npm run build`
   - **Build output directory:** `dist`
   - **Environment variable:** `NODE_VERSION=22` (musi rozwiązać się do 22.23.4 lub nowszej wersji; każdy nowszy wspierany LTS też jest odpowiedni)
3. Wdróż. Dla pozostałych gałęzi i pull requestów powstaną wdrożenia podglądowe.
4. Otwórz **Custom domains** i dodaj `tsmm.atomicmc.pl`. Jeśli domena jest już zarządzana w Cloudflare, rekord DNS powstanie automatycznie. Przy DNS u innego dostawcy utwórz CNAME z `tsmm` na przypisany host `<project>.pages.dev`. TLS zostanie wydany automatycznie.
5. `public/_headers` dodaje podstawowe nagłówki bezpieczeństwa i niezmienny cache dla `/_astro/*`. Jest wykorzystywany wyłącznie przez Cloudflare Pages.

Opcjonalny bezpośredni upload po lokalnym buildzie:

```bash
npm run build
npx wrangler pages deploy dist --project-name <twoj-projekt-pages>
```

### Vercel (alternatywa)

1. Zaimportuj repozytorium i ustaw **Root Directory** na `web`.
2. Framework preset: **Astro**; build command `npm run build`; output directory `dist`; Node.js 22.23.4+.
3. Dodaj `tsmm.atomicmc.pl` w ustawieniach domen projektu; Vercel udostępni instrukcję DNS i certyfikat TLS.
4. `_headers` jest specyficzny dla Cloudflare i ignorowany przez Vercel; w razie potrzeby skonfiguruj równoważne nagłówki w projekcie Vercel.

### Kontrola po wdrożeniu

- `https://tsmm.atomicmc.pl/` i `https://tsmm.atomicmc.pl/pl/` ładują się z poprawnym certyfikatem i działającym przełącznikiem języka.
- `/robots.txt`, `/sitemap-index.xml`, `/og/og-en.png`, `/og/og-pl.png` oraz nieistniejąca ścieżka zwracają oczekiwaną treść/404.
- Podgląd źródła potwierdza, że canonical i `hreflang` wskazują `https://tsmm.atomicmc.pl`.

## Licencja

Strona jest częścią projektu TileSet Map Maker i podobnie jak całe repozytorium jest udostępniana na licencji `GPL-2.0-or-later`.
