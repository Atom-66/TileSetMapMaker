**[English](SECURITY.md)** | **[Polski](SECURITY.pl.md)**

# Security Policy

## Supported Versions

Security fixes are provided for the latest stable release series:

| Version | Supported |
| ------- | --------- |
| 6.x     | Yes       |
| < 6.0   | No        |

## Reporting a Vulnerability

If you discover a security vulnerability (for example, unsafe file parsing in `.tmmap` / `.tmx` / `.tsx`, path traversal during import/export, or supply-chain issues in build/release pipelines):

1. **Do not** open a public GitHub Issue with exploit details.
2. Use **GitHub Private Vulnerability Reporting** (*Security → Advisories → Report a vulnerability*) on this repository, or contact the maintainer privately via GitHub.
3. Include:
   - Affected version and operating system,
   - Minimal reproduction steps or sample file,
   - Potential impact and suggested mitigation (if known).

We will acknowledge your report as soon as possible and coordinate a fix and public disclosure once resolved.
