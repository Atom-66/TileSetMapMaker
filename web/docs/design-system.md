# Design System — Matte Technical

The site uses a small, flat visual system shared across atomicmc.pl projects. It is
built around matte dark surfaces, hairline borders, restrained type and a single
natural tile-green accent taken from the TileSet Map Maker logo. No runtime theme
layer or external font CDN is involved: everything is plain CSS plus self-hosted
Fontsource variable fonts bundled by Astro.

## Tokens

Tokens live in `src/styles/base.css` on `:root` and keep the common names used by
the other atomicmc.pl sites.

| Token | Value | Use |
| --- | --- | --- |
| `--color-bg` | `#101214` | Page background, header, code wells |
| `--color-bg-deep` | `#0c0e10` | Terminal / code block background |
| `--color-surface` | `#181b1e` | Cards, footer, screenshot frame, menus |
| `--color-surface-hover` | `#22262a` | Hover state for nav items and secondary controls |
| `--color-border` | `#30363c` | 1px hairlines on cards, sections and decor |
| `--color-border-strong` | `#66727c` | Borders of interactive controls (≥3:1 on surfaces) |
| `--color-border-hover` | `#4d5760` | Subtle hover border on cards |
| `--color-text` | `#e8eaed` | Primary text |
| `--color-text-muted` | `#9ba3ac` | Secondary text, captions, metadata |
| `--color-accent` | `#54966e` | Primary button fill, small markers, selection |
| `--color-accent-strong` | `#6faf88` | Primary button hover |
| `--color-accent-text` | `#7fc49a` | Accent text and icons (9.2:1 on `--color-bg`) |
| `--color-accent-text-hover` | `#9ad5b1` | Link hover |
| `--color-accent-soft` | `rgba(84, 150, 110, 0.16)` | Rare accent tint fill |
| `--color-on-accent` | `#0b120e` | Ink on accent fills (5.4:1 on `--color-accent`) |
| `--color-success` | `#73c991` | Success feedback |
| `--color-warning` | `#e6b450` | Warnings and copy errors |
| `--color-danger` | `#f28b82` | Errors |
| `--color-info` | `#8ab4f8` | Informational feedback |

Status colours are intentionally separate from the brand accent. Do not recolour
errors, warnings or success feedback to the tile green.

Layout and motion tokens: `--font-sans` (Inter Variable), `--font-mono`
(JetBrains Mono Variable), `--radius-sm` 4px, `--radius-button` 6px,
`--radius-card` 8px, `--radius-lg` 12px, `--space-1`…`--space-9` (4px to 96px),
`--container-width` 1280px, `--header-height` 64px, `--transition-fast` 120ms,
`--transition-normal` 180ms.

Fonts are imported at the top of `src/styles/global.css` from
`@fontsource-variable/inter` and `@fontsource-variable/jetbrains-mono`; the `woff2`
files are emitted into the build with hashed filenames. There are no Google Fonts
requests.

## Type scale

- H1: `clamp(2.375rem, 4.5vw, 3rem)` (38–48px), weight 680, line-height 1.06.
- H2: `clamp(1.75rem, 3vw, 2rem)` (28–32px), weight 650, line-height 1.15.
- H3: 16–20px, weight 620–640.
- Body: 16px desktop / 15px small screens, line-height 1.6–1.65.
- Buttons: 14px, weight 600, 42px minimum height.
- Labels and metadata: 11–12px JetBrains Mono, uppercase with 0.08em tracking for
  section labels only. Body copy is never letter-spaced.

## Components

- **Header** (`Header.astro`): sticky, solid `--color-bg`, 1px bottom border, 64px
  tall. Desktop links are plain text buttons; below 960px they collapse into a
  button-driven menu (`aria-expanded`, `aria-controls`, `hidden`, Escape to close,
  outside click, focus returns to the trigger). No backdrop blur or floating pill.
- **Buttons** (`.btn--primary`, `.btn--secondary`): 6px radius, 42px min height.
  Primary is accent fill with dark ink; secondary is surface fill with a strong
  hairline. Hover, active, disabled and `:focus-visible` states are defined in
  `base.css`.
- **Links**: `.text-link` is accent text with an underline on hover and a small
  arrow shift; footer and nav links rely on colour and underline-on-hover only.
- **Cards**: flat `--color-surface` panels with 1px `--color-border`, 8px radius and
  no shadow. Feature cards use a 12-column bento (7/5 split wide/narrow, 6/6 at
  ≤980px, single column at ≤700px).
- **Eyebrow**: monospace label with a 7px accent square, no pill container.
- **Screenshot** (`Screenshot.astro`): build-time existence check on
  `public/<src>`; renders a 16:10 frame (1px border, 10px radius, no shadow) with a
  localized caption, or the text fallback when the file is absent. The hero uses
  `loading="eager"` with `fetchpriority="high"`; the showcase instance is lazy.
- **Showcase**: `public/showcase.png` (1600×1000) is the main visual, followed by
  three capability callouts. The same real screenshot is the hero product visual.
- **Quick start**: download card with platform rows and release CTA; source card
  with requirements, a copy-to-clipboard terminal block and README link.
- **Footer**: surface background, four-column link grid collapsing to two columns
  on small screens, bottom bar with license and language switch.
- **404**: bilingual panels in one card, same tokens and button styles.

## Visual rules

- Flat matte surfaces; 1px hairlines instead of shadows.
- No glows, gradients, backdrop filters, decorative glass, neon colours or animated
  marquees. Radii stay between 4px and 12px; pill shapes are not used for buttons
  or cards.
- Transitions only animate background, border, colour, opacity and small hover
  transforms, at 120–180ms. `prefers-reduced-motion: reduce` disables transitions,
  animations and smooth scrolling.
- Icons are inline Lucide-style SVGs with `currentColor`, stroke 1.8.
- Logos (`public/logo.png`, `favicon.svg`, app icons) and the Open Graph cards are
  shared brand assets and are not restyled by CSS.
- Real screenshots are the only large visuals; no illustrative mockups.

## Accessibility

- `:focus-visible` uses a 2px `--color-accent-text` outline with 2px offset.
- Skip link precedes the header and targets `#main-content`.
- Landmarks: `header`, `nav`, `main`, `footer`, sections with `aria-labelledby`.
- Text contrast meets WCAG 2.2 AA: body `#e8eaed` and muted `#9ba3ac` on `#101214`
  or `#181b1e` exceed 6.7:1; accent text `#7fc49a` exceeds 8.4:1; dark ink on the
  accent fill is 5.4:1. Interactive control borders use `--color-border-strong`
  (≥3:1).
- Layout is verified without horizontal overflow at 360, 390, 768, 1024, 1440 and
  1920px; long code lines wrap below 640px.
- All copy, alt text and aria labels live in `src/content/en.ts` and
  `src/content/pl.ts`; `npm run check` enforces key and array parity.
