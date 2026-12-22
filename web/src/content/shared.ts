export const SITE_URL = 'https://tsmm.atomicmc.pl';
export const PORTFOLIO_URL = 'https://atomicmc.pl';
export const GITHUB_URL = 'https://github.com/Atom-66/TileSetMapMaker';
export const RELEASES_URL = `${GITHUB_URL}/releases/latest`;
export const INSTALL_URL = `${SITE_URL}/install.sh`;
export const INSTALL_COMMAND = 'curl -fsSL https://tsmm.atomicmc.pl/install.sh | bash';
export const README_URL = `${GITHUB_URL}/blob/main/README.md`;
export const README_PL_URL = `${GITHUB_URL}/blob/main/README.pl.md`;
export const LICENSE_URL = `${GITHUB_URL}/blob/main/LICENSE`;

export const SOURCE_COMMANDS = [
  'python3 -m venv .venv',
  '.venv/bin/python -m pip install -r requirements-build.txt',
  './run_app.py',
] as const;

export const SECTION_IDS = {
  features: 'features',
  showcase: 'showcase',
  start: 'start',
} as const;
