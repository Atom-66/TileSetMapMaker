**[English](SECURITY.md)** | **[Polski](SECURITY.pl.md)**

# Polityka bezpieczeństwa

## Wspierane wersje

Poprawki bezpieczeństwa są dostarczane dla najnowszej stabilnej gałęzi wydań:

| Wersja | Wsparcie |
| ------ | -------- |
| 6.x    | Tak      |
| < 6.0  | Nie      |

## Zgłaszanie podatności bezpieczeństwa

Jeżeli odkryjesz lukę bezpieczeństwa (np. niebezpieczne parsowanie plików `.tmmap` / `.tmx` / `.tsx`, path traversal podczas importu/eksportu lub problem w łańcuchu budowania/dystrybucji):

1. **Nie otwieraj** publicznego zgłoszenia (Issue) ze szczegółami wykorzystania błędu.
2. Skorzystaj z **GitHub Private Vulnerability Reporting** (*Security → Advisories → Report a vulnerability*) w tym repozytorium lub skontaktuj się prywatnie z opiekunem projektu przez GitHub.
3. Dołącz:
   - wersję aplikacji i system operacyjny,
   - minimalne kroki reprodukcji lub przykładowy plik,
   - opis potencjalnego wpływu oraz ewentualną propozycję poprawki.

Potwierdzimy odbiór zgłoszenia najszybciej jak to możliwe i skoordynujemy wydanie poprawki przed publicznym ujawnieniem szczegółów.
