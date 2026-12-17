export type Locale = 'en' | 'pl';

export type IconName =
  | 'arrowDown'
  | 'arrowRight'
  | 'arrowUpRight'
  | 'bolt'
  | 'brush'
  | 'bucket'
  | 'check'
  | 'copy'
  | 'download'
  | 'eraser'
  | 'export'
  | 'github'
  | 'globe'
  | 'layers'
  | 'library'
  | 'line'
  | 'map'
  | 'paths'
  | 'pixel'
  | 'rectangle'
  | 'stamp'
  | 'terminal'
  | 'wand'
  | 'workspace';

export type FeatureIcon =
  | 'tools'
  | 'paths'
  | 'layers'
  | 'library'
  | 'pixel'
  | 'workspace'
  | 'export'
  | 'performance';

export interface ToolKey {
  key: string;
  label: string;
}

export interface FeatureCard {
  id: string;
  icon: FeatureIcon;
  size: 'wide' | 'narrow';
  title: string;
  description: string;
  keysLabel?: string;
  keys?: ToolKey[];
  chipsLabel?: string;
  chips?: string[];
}

export interface ShowcaseCallout {
  icon: FeatureIcon;
  title: string;
  description: string;
}

export interface DownloadItem {
  name: string;
  meta: string;
  description: string;
}

export interface SiteContent {
  locale: Locale;
  htmlLang: string;
  ogLocale: string;
  meta: {
    title: string;
    description: string;
    ogImage: string;
    ogImageAlt: string;
  };
  common: {
    skipLink: string;
    navLabel: string;
    menuLabel: string;
    languageCode: string;
    languageSwitchLabel: string;
    githubLabel: string;
    portfolioLabel: string;
    logoLabel: string;
    externalLinkLabel: string;
  };
  nav: {
    features: string;
    showcase: string;
    start: string;
  };
  hero: {
    eyebrow: string;
    titleLines: [string, string];
    description: string;
    primaryCta: string;
    secondaryCta: string;
    featuresCta: string;
    meta: string[];
    visual: {
      projectName: string;
      ariaLabel: string;
      zoom: string;
      tileInfo: string;
      badges: Array<{ label: string; value: string }>;
    };
  };
  facts: {
    label: string;
    items: string[];
  };
  features: {
    eyebrow: string;
    title: string;
    description: string;
    items: FeatureCard[];
  };
  showcase: {
    eyebrow: string;
    title: string;
    description: string;
    preview: {
      projectName: string;
      mapAriaLabel: string;
      image: string | null;
      imageAlt: string | null;
      toolsLabel: string;
      layersLabel: string;
      tilesetLabel: string;
      tileInfo: string;
      zoom: string;
      layers: string[];
      caption: string;
    };
    callouts: ShowcaseCallout[];
  };
  quickStart: {
    eyebrow: string;
    title: string;
    description: string;
    download: {
      label: string;
      title: string;
      description: string;
      cta: string;
      items: DownloadItem[];
      checksumNote: string;
      updateNote: string;
    };
    source: {
      label: string;
      title: string;
      description: string;
      requirementsLabel: string;
      requirements: string[];
      codeLabel: string;
      copyLabel: string;
      copiedLabel: string;
      copyErrorLabel: string;
      docsLabel: string;
    };
  };
  footer: {
    tagline: string;
    exploreLabel: string;
    resourcesLabel: string;
    resources: {
      github: string;
      releases: string;
      readme: string;
      license: string;
    };
    elsewhereLabel: string;
    portfolioCta: string;
    licenseNote: string;
    copyright: string;
  };
  notFound: {
    eyebrow: string;
    title: string;
    description: string;
    homeCta: string;
    otherCta: string;
    otherHint: string;
  };
}
