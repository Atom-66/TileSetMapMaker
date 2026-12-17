import { README_PL_URL, README_URL, SITE_URL } from '../content/shared';
import type { Locale } from '../content/types';

export function routeFor(locale: Locale): string {
  return locale === 'pl' ? '/pl/' : '/';
}

export function otherLocale(locale: Locale): Locale {
  return locale === 'en' ? 'pl' : 'en';
}

export function absoluteUrl(path: string): string {
  return new URL(path, SITE_URL).href;
}

export function docsUrlFor(locale: Locale): string {
  return locale === 'pl' ? README_PL_URL : README_URL;
}
