import type { SiteContent } from './types';

export const en = {
  locale: 'en',
  htmlLang: 'en',
  ogLocale: 'en_US',
  meta: {
    title: 'TileSet Map Maker — Open-source 2D tile map editor',
    description:
      'A desktop 2D map editor for RPG and MMORPG worlds. Paint tiles, generate paths, build multi-layer stamps, edit pixels and export to PNG, TMX, GIF or APNG.',
    ogImage: '/og/og-en.png',
    ogImageAlt: 'TileSet Map Maker — open-source 2D tile map editor. Python, PyQt6 and Rust. tsmm.atomcode.pl',
  },
  common: {
    skipLink: 'Skip to content',
    navLabel: 'Primary navigation',
    menuLabel: 'Menu',
    languageCode: 'PL',
    languageSwitchLabel: 'Switch to Polish',
    githubLabel: 'TileSet Map Maker on GitHub',
    portfolioLabel: 'atomcode.pl — main portfolio',
    logoLabel: 'TileSet Map Maker — home',
    externalLinkLabel: 'opens in a new tab',
  },
  nav: {
    features: 'Features',
    showcase: 'Showcase',
    start: 'Quick start',
  },
  hero: {
    eyebrow: 'Open source · Desktop 2D tile map editor',
    titleLines: ['Build worlds', 'tile by tile.'],
    description:
      'TileSet Map Maker is a desktop editor for RPG and MMORPG maps. Paint with animated autotiles, generate connected paths, compose multi-layer stamps and fix details in a built-in pixel editor — then export game-ready files.',
    primaryCta: 'Download the app',
    secondaryCta: 'View source code',
    featuresCta: 'Explore the features',
    meta: ['Windows & Linux', 'Free & open source', 'English & Polish'],
  },
  facts: {
    label: 'Technology and formats',
    items: [
      'Python 3.10+',
      'PyQt6',
      'Rust Core + Python fallback',
      '.tmmap v2',
      'TMX / TSX',
      'PNG · GIF · APNG',
      'Windows · Linux',
      'GPL-2.0-or-later',
    ],
  },
  features: {
    eyebrow: 'Features',
    title: 'Everything the map needs, in one workspace.',
    description:
      'From the first tile to the final export — built around the way 2D worlds are actually assembled.',
    items: [
      {
        id: 'tools',
        icon: 'tools',
        size: 'wide',
        title: 'Eleven tools, one tile grid',
        description:
          'Brush, eraser, flood fill, line, rectangle, selection, magic wand, object tool, collision tool, eyedropper and stamp — each with a single-key shortcut. Rotate, flip, resize the brush, or let the randomizer pick variants without repeats.',
        keysLabel: 'Tool shortcuts',
        keys: [
          { key: 'B', label: 'Brush' },
          { key: 'E', label: 'Eraser' },
          { key: 'G', label: 'Flood fill' },
          { key: 'L', label: 'Line' },
          { key: 'U', label: 'Rectangle' },
          { key: 'S', label: 'Selection' },
          { key: 'W', label: 'Magic wand' },
          { key: 'V', label: 'Object' },
          { key: 'C', label: 'Collision' },
          { key: 'I', label: 'Eyedropper' },
          { key: 'T', label: 'Stamp' },
        ],
      },
      {
        id: 'paths',
        icon: 'paths',
        size: 'narrow',
        title: 'Paths that connect themselves',
        description:
          'Generate roads and terrain from a selection. Automatic mode uses recognized variants and synthesizes missing links, Prebuilt Tiles leaves gaps for you to fill, and Texture Synthesis builds variants from the selection. Animated autotiles share one frame clock, with playback controls in the Paths sandbox.',
        chipsLabel: 'Modes',
        chips: [
          'Automatic',
          'Prebuilt Tiles',
          'Texture Synthesis',
          'RPG Maker VX 2×3',
          'Animated autotiles',
        ],
      },
      {
        id: 'layers',
        icon: 'layers',
        size: 'narrow',
        title: 'Layers with room for detail',
        description:
          'Group, hide, lock and blend layers. Keep collision and object layers beside your art, work across multiple maps with separate Undo/Redo history, and find any operation again in the History panel.',
        chipsLabel: 'Layer workflow',
        chips: [
          'Groups',
          'Opacity & blend modes',
          'Collision & object layers',
          'Per-map Undo/Redo',
          'Minimap & Properties',
        ],
      },
      {
        id: 'library',
        icon: 'library',
        size: 'wide',
        title: 'A tileset library and stamps that scale',
        description:
          'Browse tilesets in a folder hierarchy with search, filters, favorites and list, compact or grid views. Preview with zoom, grid and sub-tile selection, then save any region as a stamp. Stamps can be multi-layer, mapped to layers, anchored, rotated, randomized and shared as versioned JSON or ZIP.',
        chipsLabel: 'Library and stamps',
        chips: [
          'Tileset Preview',
          'Grid & sub-tile selection',
          'Multi-layer stamps',
          'Global & project scope',
          'JSON / ZIP import & export',
        ],
      },
      {
        id: 'pixel-editor',
        icon: 'pixel',
        size: 'narrow',
        title: 'Pixel-perfect fixes, without flattening',
        description:
          'Touch up source tilesets in the built-in Pixel Editor, or patch individual map tiles non-destructively. Per-tile edits are stored separately as pixel_edits, so late changes never flatten the tile grid.',
        chipsLabel: 'Pixel editing',
        chips: ['Source tilesets', 'Non-destructive per-tile edits', 'pixel_edits'],
      },
      {
        id: 'workspace',
        icon: 'workspace',
        size: 'wide',
        title: 'A workspace that bends to your workflow',
        description:
          'Dock, float, resize and tabify every panel, then save the layout. Switch between Standard, Painting and Asset Management workspaces, choose one of four built-in themes or build your own, set any accent color with WCAG contrast checks, scale the UI font and jump anywhere with Ctrl+K.',
        chipsLabel: 'Workspace and themes',
        chips: [
          'Dockable panels',
          '3 workspaces',
          '4 built-in themes',
          'Custom JSON themes',
          'Accent picker & WCAG checks',
          'Ctrl+K command palette',
          'English / Polish',
        ],
      },
      {
        id: 'export',
        icon: 'export',
        size: 'wide',
        title: 'One project, many ways out',
        description:
          'Keep everything in a portable .tmmap v2 container with embedded tilesets, Paths, animated sprites, stamps and pixel edits — and open legacy v1 projects. Export high-resolution PNG, Tiled TMX/TSX, GIF/APNG, a game-ready bundle, or selected tiles as PNG/ZIP with layers composited.',
        chipsLabel: 'Projects and export',
        chips: [
          '.tmmap v1 / v2',
          'PNG',
          'TMX / TSX',
          'GIF / APNG',
          'Game-ready bundle',
          'Selected tiles PNG / ZIP',
          'Autosave & crash recovery',
        ],
      },
      {
        id: 'performance',
        icon: 'performance',
        size: 'narrow',
        title: 'Fast where it counts',
        description:
          'A 16×16 static and dynamic chunk cache repaints only dirty cells and culls everything outside the viewport. Heavy flood fills, alpha scans and Paths connection analysis run in the compiled Rust Core (PyO3 + Rayon), with an automatic pure-Python fallback.',
        chipsLabel: 'Under the hood',
        chips: [
          '16×16 chunk cache',
          'Viewport culling',
          'Rust Core',
          'Python fallback',
          'Signed auto-updates',
        ],
      },
    ],
  },
  showcase: {
    eyebrow: 'Showcase',
    title: 'The whole map, in view.',
    description:
      'A look at the workspace: the tile canvas in the middle, tools at hand, tilesets and layers at the edge.',
    preview: {
      image: '/showcase.png',
      imageAlt:
        'Screenshot of the TileSet Map Maker desktop editor with a tile map canvas in the centre, a tool palette on the left, and tileset and layer panels on the right.',
      caption: 'TileSet Map Maker workspace screenshot.',
    },
    fallback: {
      title: 'A native desktop workspace.',
      body:
        'TileSet Map Maker brings the tile canvas, tools, tilesets and layers together in one window on Windows and Linux — with no browser or account required.',
    },
    callouts: [
      {
        icon: 'paths',
        title: 'Paths drawn for you',
        description:
          'Connected roads and autotiles from a selection — or hand-pick every piece when you want control.',
      },
      {
        icon: 'layers',
        title: 'Every layer in its place',
        description:
          'Groups, locks, opacity and blend modes, with collision and object layers alongside your art.',
      },
      {
        icon: 'pixel',
        title: 'Pixels you can still change',
        description:
          'Non-destructive per-tile edits mean late fixes do not flatten the map.',
      },
    ],
  },
  quickStart: {
    eyebrow: 'Quick start',
    title: 'From download to first tile in minutes.',
    description:
      'Grab a standalone build for Windows or Linux, or run the editor from source.',
    download: {
      label: 'Ready to use',
      title: 'Download TileSet Map Maker',
      description:
        'Official releases ship with the compiled Rust Core and both interface languages. No Python or Rust installation is required.',
      cta: 'Open latest release',
      items: [
        {
          name: 'Linux one-command installer',
          meta: 'Arch/Garuda · native pacman package',
          description:
            'Downloads the latest stable release, verifies the signed checksums, installs the .pkg.tar.zst package with pacman (or AppImage payload on other distros) and supports clean uninstall.',
        },
        {
          name: 'Windows Installer',
          meta: 'x86_64 · Recommended',
          description:
            'Per-user install, Start Menu shortcut and clean in-place upgrades.',
        },
        {
          name: 'Windows Portable',
          meta: 'x86_64 · No install',
          description: 'A single executable you can run straight from any folder.',
        },
        {
          name: 'Linux AppImage',
          meta: 'x86_64 · Fedora, Ubuntu, Debian, Arch, openSUSE',
          description: 'Make it executable and run it — manual download remains available.',
        },
      ],
      installTitle: 'Install on Linux with one command',
      installDescription:
        'The installer is public and readable before running at tsmm.atomcode.pl/install.sh. Re-running updates to the latest stable release; --uninstall keeps your settings and --purge removes them.',
      installCommand: 'curl -fsSL https://tsmm.atomcode.pl/install.sh | bash',
      installCopyLabel: 'Copy install command',
      installCopiedLabel: 'Copied',
      installPreviewLabel: 'Preview install script',
      checksumNote:
        'Every release includes SHA256SUMS.txt signed as SHA256SUMS.txt.sig (Ed25519) and SHA-256 checksums for all packages.',
      updateNote:
        'Built-in auto-updates verify Ed25519 signatures and SHA-256 checksums.',
    },
    source: {
      label: 'For developers',
      title: 'Run it from source',
      description:
        'All you need is Python 3.10+ with PyQt6 and Pillow. Rust with Cargo is optional — it compiles the native core, while the app falls back to Python automatically.',
      requirementsLabel: 'Requirements',
      requirements: ['Python 3.10+', 'PyQt6', 'Pillow'],
      codeLabel: 'Terminal · Linux / macOS',
      copyLabel: 'Copy commands',
      copiedLabel: 'Copied',
      copyErrorLabel: 'Select the commands and copy them manually.',
      docsLabel: 'Source and build instructions',
    },
  },
  footer: {
    tagline:
      'An open-source desktop tile map editor for 2D worlds. Built with Python, PyQt6 and Rust.',
    exploreLabel: 'Explore',
    resourcesLabel: 'Resources',
    resources: {
      github: 'GitHub repository',
      releases: 'Releases',
      readme: 'README',
      license: 'GPL-2.0-or-later license',
    },
    elsewhereLabel: 'Elsewhere',
    portfolioCta: 'atomcode.pl',
    licenseNote: 'Free software under the GNU General Public License v2.0 or later.',
    copyright: '© 2026 atomcode.pl',
  },
  notFound: {
    eyebrow: '404 · Tile not found',
    title: 'This tile is off the map.',
    description:
      'The page you were looking for does not exist. Head back to the map or jump to the Polish version.',
    homeCta: 'Back to home',
    otherCta: 'Polska wersja',
    otherHint: 'This page is also available in Polish.',
  },
} satisfies SiteContent;
