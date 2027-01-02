import type { SiteContent } from './types';

export const pl = {
  locale: 'pl',
  htmlLang: 'pl',
  ogLocale: 'pl_PL',
  meta: {
    title: 'TileSet Map Maker — otwarty edytor map kafelkowych 2D',
    description:
      'Desktopowy edytor map 2D do gier RPG i MMORPG. Maluj kafle, generuj ścieżki, twórz wielowarstwowe stemple, edytuj piksele i eksportuj do PNG, TMX, GIF lub APNG.',
    ogImage: '/og/og-pl.png',
    ogImageAlt: 'TileSet Map Maker — otwarty edytor map kafelkowych 2D. Python, PyQt6 i Rust. tsmm.atomcode.pl',
  },
  common: {
    skipLink: 'Przejdź do treści',
    navLabel: 'Nawigacja główna',
    menuLabel: 'Menu',
    languageCode: 'EN',
    languageSwitchLabel: 'Przełącz na angielski',
    githubLabel: 'TileSet Map Maker na GitHubie',
    portfolioLabel: 'atomcode.pl — portfolio główne',
    logoLabel: 'TileSet Map Maker — strona główna',
    externalLinkLabel: 'otwiera się w nowej karcie',
  },
  nav: {
    features: 'Funkcje',
    showcase: 'Podgląd',
    start: 'Szybki start',
  },
  hero: {
    eyebrow: 'Otwarty kod · Desktopowy edytor map 2D',
    titleLines: ['Buduj światy', 'kafel po kafelku.'],
    description:
      'TileSet Map Maker to desktopowy edytor map do gier RPG i MMORPG. Maluj animowanymi autotile’ami, generuj połączone ścieżki, składaj wielowarstwowe stemple i poprawiaj detale w wbudowanym edytorze pikselowym — a potem eksportuj pliki gotowe do gry.',
    primaryCta: 'Pobierz aplikację',
    secondaryCta: 'Zobacz kod źródłowy',
    featuresCta: 'Poznaj funkcje',
    meta: ['Windows i Linux', 'Otwarty kod źródłowy', 'English i Polski'],
  },
  facts: {
    label: 'Technologia i formaty',
    items: [
      'Python 3.10+',
      'PyQt6',
      'Rust Core + fallback Pythona',
      '.tmmap v2',
      'TMX / TSX',
      'PNG · GIF · APNG',
      'Windows · Linux',
      'GPL-2.0-or-later',
    ],
  },
  features: {
    eyebrow: 'Funkcje',
    title: 'Wszystko, czego potrzebuje mapa, w jednym miejscu.',
    description:
      'Od pierwszego kafla po gotowy eksport — wokół tego, jak naprawdę powstają światy 2D.',
    items: [
      {
        id: 'tools',
        icon: 'tools',
        size: 'wide',
        title: 'Jedenaście narzędzi, jedna siatka kafli',
        description:
          'Pędzel, gumka, wypełnienie, linia, prostokąt, zaznaczenie, różdżka, narzędzie obiektów, narzędzie kolizji, pipeta i stempel — każde z własnym skrótem klawiszowym. Obracaj, odbijaj, zmieniaj rozmiar pędzla i losuj warianty bez powtórzeń.',
        keysLabel: 'Skróty narzędzi',
        keys: [
          { key: 'B', label: 'Pędzel' },
          { key: 'E', label: 'Gumka' },
          { key: 'G', label: 'Wypełnienie' },
          { key: 'L', label: 'Linia' },
          { key: 'U', label: 'Prostokąt' },
          { key: 'S', label: 'Zaznaczenie' },
          { key: 'W', label: 'Różdżka' },
          { key: 'V', label: 'Obiekty' },
          { key: 'C', label: 'Kolizje' },
          { key: 'I', label: 'Pipeta' },
          { key: 'T', label: 'Stempel' },
        ],
      },
      {
        id: 'paths',
        icon: 'paths',
        size: 'narrow',
        title: 'Ścieżki, które łączą się same',
        description:
          'Generuj drogi i teren z zaznaczenia. Tryb automatyczny używa rozpoznanych oryginalnych wariantów i syntezuje brakujące połączenia, Gotowe kafelki zostawiają luki do ręcznego uzupełnienia, a Synteza tekstury tworzy warianty z zaznaczenia. Animowane autotile dzielą jeden zegar klatek, a sandbox Paths daje sterowanie odtwarzaniem.',
        chipsLabel: 'Tryby',
        chips: [
          'Automatyczny',
          'Gotowe kafelki',
          'Synteza tekstury',
          'RPG Maker VX 2×3',
          'Animowane autotile',
        ],
      },
      {
        id: 'layers',
        icon: 'layers',
        size: 'narrow',
        title: 'Warstwy z miejscem na detal',
        description:
          'Grupuj, ukrywaj, blokuj i mieszaj warstwy. Trzymaj kolizje i obiekty obok grafiki, pracuj na wielu mapach z osobną historią Cofnij/Ponów i wracaj do dowolnej operacji w panelu Historii.',
        chipsLabel: 'Praca z warstwami',
        chips: [
          'Grupy',
          'Krycie i tryby mieszania',
          'Warstwy kolizji i obiektów',
          'Cofnij/Ponów dla mapy',
          'Minimapa i Właściwości',
        ],
      },
      {
        id: 'library',
        icon: 'library',
        size: 'wide',
        title: 'Biblioteka tilesetów i stemple, które rosną z projektem',
        description:
          'Przeglądaj tilesety w hierarchii folderów z wyszukiwaniem, filtrami, ulubionymi i widokami listy, kompaktowym lub siatki. Oglądaj z powiększeniem, siatką i wyborem pod-kafelków, a dowolny fragment zapisz jako stempel. Stemple mogą być wielowarstwowe, mapowane na warstwy, kotwiczone, obracane, losowane i udostępniane jako wersjonowane JSON lub ZIP.',
        chipsLabel: 'Biblioteka i stemple',
        chips: [
          'Podgląd tilesetu',
          'Siatka i wybór pod-kafelków',
          'Wielowarstwowe stemple',
          'Zakres globalny i projektowy',
          'Import i eksport JSON / ZIP',
        ],
      },
      {
        id: 'pixel-editor',
        icon: 'pixel',
        size: 'narrow',
        title: 'Poprawki pikseli bez spłaszczania mapy',
        description:
          'Możesz poprawiać źródłowe tilesety w wbudowanym Edytorze pikselowym albo nanosić niedestrukcyjne zmiany na pojedynczych kaflach mapy. Zmiany kafli są przechowywane osobno jako pixel_edits, więc późne poprawki nie spłaszczają siatki mapy.',
        chipsLabel: 'Edycja pikseli',
        chips: ['Źródłowe tilesety', 'Niedestrukcyjne zmiany kafli', 'pixel_edits'],
      },
      {
        id: 'workspace',
        icon: 'workspace',
        size: 'wide',
        title: 'Przestrzeń robocza, która dopasowuje się do Ciebie',
        description:
          'Dokuj, odłączaj, zmieniaj rozmiar i łącz panele w zakładki, a potem zapisz układ. Przełączaj się między przestrzeniami Standardowa, Malowanie i Zarządzanie zasobami, wybierz jeden z czterech wbudowanych motywów lub zbuduj własny, ustaw dowolny akcent z kontrolą kontrastu WCAG, skaluj czcionkę interfejsu i przeskakuj wszędzie przez Ctrl+K.',
        chipsLabel: 'Przestrzeń robocza i motywy',
        chips: [
          'Dokowalne panele',
          '3 przestrzenie robocze',
          '4 motywy wbudowane',
          'Własne motywy JSON',
          'Akcent i kontrast WCAG',
          'Paleta poleceń Ctrl+K',
          'English / Polish',
        ],
      },
      {
        id: 'export',
        icon: 'export',
        size: 'wide',
        title: 'Jeden projekt, wiele dróg wyjścia',
        description:
          'Trzymaj wszystko w przenośnym kontenerze .tmmap v2 z osadzonymi tilesetami, ścieżkami, animowanymi sprite’ami, stemplami i zmianami pikseli — i otwieraj starsze projekty v1. Eksportuj wysokiej rozdzielczości PNG, TMX/TSX dla Tiled, GIF/APNG, gotowy pakiet zasobów lub zaznaczone kafle jako PNG/ZIP z połączonymi warstwami.',
        chipsLabel: 'Projekty i eksport',
        chips: [
          '.tmmap v1 / v2',
          'PNG',
          'TMX / TSX',
          'GIF / APNG',
          'Pakiet zasobów',
          'Zaznaczone kafle PNG / ZIP',
          'Autozapis i odzyskiwanie po awarii',
        ],
      },
      {
        id: 'performance',
        icon: 'performance',
        size: 'narrow',
        title: 'Szybkość tam, gdzie ma znaczenie',
        description:
          'Statyczny i dynamiczny cache chunków 16×16 odświeża tylko brudne kafle i pomija wszystko poza widokiem. Ciężkie wypełniania, skanowanie kanału alfa i analiza połączeń w generatorze ścieżek działają w skompilowanym Rust Core (PyO3 + Rayon), z automatycznym fallbackiem w czystym Pythonie.',
        chipsLabel: 'Pod maską',
        chips: [
          'Cache chunków 16×16',
          'Viewport culling',
          'Rust Core',
          'Fallback Pythona',
          'Podpisane autoaktualizacje',
        ],
      },
    ],
  },
  showcase: {
    eyebrow: 'Podgląd',
    title: 'Cała mapa w jednym widoku.',
    description:
      'Spojrzenie na przestrzeń roboczą: płótno mapy pośrodku, narzędzia pod ręką, tilesety i warstwy z boku.',
    preview: {
      image: '/showcase.png',
      imageAlt:
        'Zrzut ekranu desktopowego edytora TileSet Map Maker: płótno mapy kafelkowej pośrodku, pasek narzędzi po lewej oraz panele tilesetu i warstw po prawej.',
      caption: 'Zrzut ekranu przestrzeni roboczej TileSet Map Maker.',
    },
    fallback: {
      title: 'Natywna przestrzeń robocza na pulpicie.',
      body:
        'TileSet Map Maker łączy płótno mapy, narzędzia, tilesety i warstwy w jednym oknie na Windows i Linux — bez przeglądarki i bez konta.',
    },
    callouts: [
      {
        icon: 'paths',
        title: 'Ścieżki rysowane za Ciebie',
        description:
          'Połączone drogi i autotile z zaznaczenia — albo ręczny wybór każdego elementu, gdy chcesz mieć kontrolę.',
      },
      {
        icon: 'layers',
        title: 'Każda warstwa na swoim miejscu',
        description:
          'Grupy, blokady, krycie i tryby mieszania, a obok grafiki warstwy kolizji i obiektów.',
      },
      {
        icon: 'pixel',
        title: 'Piksele, które wciąż możesz zmienić',
        description:
          'Niedestrukcyjne zmiany kafli sprawiają, że późne poprawki nie spłaszczają mapy.',
      },
    ],
  },
  quickStart: {
    eyebrow: 'Szybki start',
    title: 'Od pobrania do pierwszego kafla w kilka minut.',
    description:
      'Pobierz samodzielną paczkę dla Windows lub Linux albo uruchom edytor ze źródeł.',
    download: {
      label: 'Gotowe do użycia',
      title: 'Pobierz TileSet Map Maker',
      description:
        'Oficjalne wydania zawierają skompilowany Rust Core i oba języki interfejsu. Nie wymagają instalowania Pythona ani Rusta.',
      cta: 'Otwórz najnowsze wydanie',
      items: [
        {
          name: 'Instalator Linux jedną komendą',
          meta: 'Arch/Garuda · natywny pakiet pacman',
          description:
            'Pobiera najnowsze stabilne wydanie, weryfikuje podpisane sumy kontrolne, instaluje pakiet .pkg.tar.zst przez pacman (lub AppImage na innych dystrybucjach) i obsługuje czystą deinstalację.',
        },
        {
          name: 'Windows Installer',
          meta: 'x86_64 · Zalecany',
          description:
            'Instalacja dla bieżącego użytkownika, skrót w Menu Start i czysta aktualizacja w miejscu.',
        },
        {
          name: 'Windows Portable',
          meta: 'x86_64 · Bez instalacji',
          description: 'Jeden plik wykonywalny, który uruchomisz z dowolnego folderu.',
        },
        {
          name: 'Linux AppImage',
          meta: 'x86_64 · Fedora, Ubuntu, Debian, Arch, openSUSE',
          description: 'Nadaj prawo wykonywania i uruchom — ręczne pobieranie nadal dostępne.',
        },
      ],
      installTitle: 'Instalacja na Linux jedną komendą',
      installDescription:
        'Instalator jest publiczny i można go przejrzeć przed uruchomieniem pod adresem tsmm.atomcode.pl/install.sh. Ponowne uruchomienie aktualizuje do najnowszego stabilnego wydania; --uninstall zachowuje ustawienia, a --purge je usuwa.',
      installCommand: 'curl -fsSL https://tsmm.atomcode.pl/install.sh | bash',
      installCopyLabel: 'Kopiuj komendę instalacji',
      installCopiedLabel: 'Skopiowano',
      installPreviewLabel: 'Podejrzyj skrypt instalatora',
      checksumNote:
        'Każde wydanie zawiera SHA256SUMS.txt podpisany jako SHA256SUMS.txt.sig (Ed25519) oraz sumy SHA-256 wszystkich pakietów.',
      updateNote:
        'Wbudowane autoaktualizacje weryfikują podpisy Ed25519 i sumy SHA-256.',
    },
    source: {
      label: 'Dla deweloperów',
      title: 'Uruchom ze źródeł',
      description:
        'Wystarczy Python 3.10+ z PyQt6 i Pillow. Rust z Cargo jest opcjonalny — kompiluje natywny rdzeń, a aplikacja automatycznie korzysta z fallbacku w Pythonie.',
      requirementsLabel: 'Wymagania',
      requirements: ['Python 3.10+', 'PyQt6', 'Pillow'],
      codeLabel: 'Terminal · Linux / macOS',
      copyLabel: 'Kopiuj komendy',
      copiedLabel: 'Skopiowano',
      copyErrorLabel: 'Zaznacz komendy i skopiuj je ręcznie.',
      docsLabel: 'Instrukcja uruchomienia i budowania',
    },
  },
  footer: {
    tagline:
      'Otwarty desktopowy edytor map kafelkowych dla światów 2D. Zbudowany w Pythonie, PyQt6 i Rust.',
    exploreLabel: 'Odkrywaj',
    resourcesLabel: 'Zasoby',
    resources: {
      github: 'Repozytorium GitHub',
      releases: 'Wydania',
      readme: 'README',
      license: 'Licencja GPL-2.0-or-later',
    },
    elsewhereLabel: 'W sieci',
    portfolioCta: 'atomcode.pl',
    licenseNote:
      'Wolne oprogramowanie na licencji GNU General Public License v2.0 lub późniejszej.',
    copyright: '© 2026 atomcode.pl',
  },
  notFound: {
    eyebrow: '404 · Nie znaleziono kafla',
    title: 'Ten kafel wypadł z mapy.',
    description:
      'Strona, której szukasz, nie istnieje. Wróć na stronę główną albo przejdź do wersji angielskiej.',
    homeCta: 'Wróć na stronę główną',
    otherCta: 'English version',
    otherHint: 'Ta strona jest dostępna również po angielsku.',
  },
} satisfies SiteContent;
