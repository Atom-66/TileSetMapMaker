**[English](README.md)** | **[Polski](README.pl.md)**

# TileSet Map Maker — project website

Static landing page for **TileSet Map Maker**, published at [https://tsmm.atomicmc.pl](https://tsmm.atomicmc.pl). The site lives in `web/` as a separate Astro project so the desktop editor, its Python packaging and `APP_VERSION` stay independent.

## Requirements

- Node.js **22.23.4 or newer** (required by Astro 7) and npm 9.6.5+
- No backend, database, environment variables or runtime secrets

## Local development

```bash
cd web
npm ci
npm run dev          # http://localhost:4321
npm run check        # Astro type check + EN/PL content parity
npm run build        # static output in web/dist/
npm run preview      # preview the production build
```

| Script | Purpose |
| --- | --- |
| `npm run dev` | Local development server with hot reload |
| `npm run check` | `astro check` followed by `check:locales` |
| `npm run check:locales` | Verifies that EN and PL have identical keys, matching array lengths and no empty strings |
| `npm run build` | Generates static HTML/CSS/JS in `dist/` |
| `npm run preview` | Serves `dist/` locally |

## Structure

```text
web/
  astro.config.mjs          # site URL, static output, trailing slashes, sitemap
  public/
    favicon.svg, icon-*.png, apple-touch-icon.png, site.webmanifest
    robots.txt, _headers    # _headers is used by Cloudflare Pages
    og/og-en.png, og-pl.png # 1200×630 Open Graph cards
  scripts/check-locales.mjs
  src/
    content/types.ts        # SiteContent contract
    content/en.ts, pl.ts    # every visible string, meta, alt and aria label
    content/shared.ts       # URLs, section IDs, source commands
    i18n/routes.ts          # locale paths, absolute URLs, README links
    i18n/icons.ts           # feature icon mapping
    layouts/BaseLayout.astro # head, SEO, JSON-LD, skip link
    pages/index.astro       # EN: /
    pages/pl/index.astro    # PL: /pl/
    pages/404.astro         # bilingual, noindex
    components/             # Header, Hero, Features, Showcase, QuickStart, Footer…
    styles/                 # global.css + section stylesheets, design tokens in base.css
```

## Content and translations

- All user-visible text — navigation, copy, chips, `alt`, `aria-label`, meta titles/descriptions, 404 and copy-button feedback — belongs in **both** `src/content/en.ts` and `src/content/pl.ts`, typed by `SiteContent`.
- Do not hardcode strings in components. URLs, commands and section IDs shared by both languages live in `src/content/shared.ts`.
- After editing content, run `npm run check`. It fails when a key is missing, an array has a different length, or a string is empty in either language.
- The official product name is **TileSet Map Maker** (matching `tileset_map_maker/version.py` and the repository README); `TileSetMapMaker` is the repository name.
- Facts and feature claims come from the repository `README.md` / `README.pl.md`. Keep new copy factual and update both languages together.
- Download buttons point to `https://github.com/Atom-66/TileSetMapMaker/releases/latest`, so the page never needs a version number updated.

## Showcase illustration and real screenshots

No in-app screenshots are committed yet. The Showcase frame renders an original SVG pixel-art map from `MapArtwork.astro` inside `EditorIllustration.astro`, and the caption clearly labels it as an illustration. The hero crop uses the same artwork.

To replace the Showcase illustration with a real screenshot:

1. Add a **1600 × 1000** image (16:10, WebP or AVIF preferred) under `public/media/`, for example `public/media/showcase.webp`.
2. In **both** `src/content/en.ts` and `src/content/pl.ts`, set:
   - `showcase.preview.image` to `'/media/showcase.webp'`;
   - `showcase.preview.imageAlt` to a descriptive, localized alt text;
   - `showcase.preview.caption` to text that no longer calls the scene an illustration.
3. Run `npm run check && npm run build` and review the Showcase section on desktop and mobile.

Set `image: null` and `imageAlt: null` in both files to fall back to the illustration. The editor frame (title bar, tools, dock) stays rendered around either version; the screenshot is lazy-loaded below the fold.

## SEO and social assets

- `BaseLayout.astro` generates localized titles, descriptions, canonical URLs, `hreflang` (`en`, `pl`, `x-default`), Open Graph and Twitter tags, and JSON-LD (`SoftwareApplication`, `WebSite`).
- All absolute URLs use `https://tsmm.atomicmc.pl`; the Astro `site` value is set in `astro.config.mjs`. Do not add a `base` path.
- Open Graph cards are `public/og/og-en.png` and `public/og/og-pl.png` (1200 × 630 PNG). If the tagline or visual language changes, replace both files with matching 1200 × 630 PNGs rendered with the same palette and fonts.
- `@astrojs/sitemap` writes `sitemap-index.xml`; `public/robots.txt` points to it. Update both when routes change.
- The 404 page is bilingual, includes both language links and is marked `noindex, follow`.

## Deploy to `tsmm.atomicmc.pl`

### Cloudflare Pages (recommended)

1. In Cloudflare Pages choose **Connect to Git** and select `Atom-66/TileSetMapMaker`.
2. Use the production branch you deploy from (for example `main`) and set:
   - **Root directory:** `web`
   - **Build command:** `npm run build`
   - **Build output directory:** `dist`
   - **Environment variable:** `NODE_VERSION=22` (it must resolve to 22.23.4 or newer; any newer supported LTS is fine)
3. Deploy. Preview deployments are created for other branches and pull requests.
4. Open **Custom domains** and add `tsmm.atomicmc.pl`. If the domain is already managed in Cloudflare, the DNS record is created automatically. If DNS is hosted elsewhere, create a CNAME from `tsmm` to the assigned `<project>.pages.dev` hostname. TLS is issued automatically.
5. `public/_headers` adds basic security headers and immutable caching for `/_astro/*`. It is consumed by Cloudflare Pages only.

Optional direct upload after a local build:

```bash
npm run build
npx wrangler pages deploy dist --project-name <your-pages-project>
```

### Vercel (alternative)

1. Import the repository and set **Root Directory** to `web`.
2. Framework preset: **Astro**; build command `npm run build`; output directory `dist`; Node.js 22.23.4+.
3. Add `tsmm.atomicmc.pl` under project domains; Vercel provisions DNS instructions and TLS.
4. `_headers` is Cloudflare-specific and ignored by Vercel; configure equivalent headers in the Vercel project if needed.

### Post-deploy check

- `https://tsmm.atomicmc.pl/` and `https://tsmm.atomicmc.pl/pl/` load with valid padlocks and correct language switch.
- `/robots.txt`, `/sitemap-index.xml`, `/og/og-en.png`, `/og/og-pl.png` and a non-existent path return the expected content/404.
- View source confirms canonical and `hreflang` URLs use `https://tsmm.atomicmc.pl`.

## License

The website is part of TileSet Map Maker and is distributed under `GPL-2.0-or-later`, like the rest of the repository.
