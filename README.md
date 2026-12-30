# project-docs

Skill do Claude Code. Czyta kod, dokumenty i Twoje sesje, a potem pisze po polsku przewodnik po projekcie dla osoby, która widzi go pierwszy raz i nie może nikogo zapytać.

Wynik trafia do `docs/project-guide/`:

| Plik | Co to jest |
|---|---|
| `project-guide.md` | Przewodnik. Tylko ten plik edytujesz ręcznie |
| `project-guide.pdf` | Wersja A4: strona tytułowa, spis treści z numerami stron, diagramy |
| `author-notes.md` | Twoje odpowiedzi na pytania skilla, czyli wiedza, której nie ma w kodzie |
| `.guide-lock.json` | Zapis tego, co napisał skill. Dzięki niemu skill rozpoznaje Twoje zmiany |

Przykład wyniku: [sample-output/project-guide.pdf](sample-output/project-guide.pdf).

## Wymagania

- Python 3.10 lub nowszy i git. W Windows potrzebny jest Git for Windows, bo hook działa w Git Bash.
- Chrome, Chromium lub Edge do PDF i diagramów. Bez przeglądarki powstaje sam Markdown.
- Claude Code 2.1.295 lub nowszy, żeby hook blokował wywołanie także przy własnym błędzie.

Nie trzeba nic instalować z pip ani npm.

## Instalacja

Skopiuj folder `project-docs/` do folderu ze skillami:

```bash
mkdir -p ~/.claude/skills
cp -r project-docs ~/.claude/skills/
```

Windows (PowerShell):

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\.claude\skills" | Out-Null
Copy-Item -Recurse project-docs "$env:USERPROFILE\.claude\skills\"
```

Do pracy w Claude Code instaluj z folderu, a nie z paczki `.skill`. Tylko wersja z folderu ma hook, który blokuje odczyt `.env`.

## Użycie

W Claude Code, w folderze projektu:

| Komenda | Co robi |
|---|---|
| `/project-docs` | Tworzy przewodnik albo aktualizuje istniejący |
| `/project-docs render` | Po Twoich zmianach w Markdownie odświeża tylko PDF |
| `/project-docs reset SEKCJE` | Pisze podane sekcje od nowa i nadpisuje w nich Twoje zmiany, np. `reset quickstart,env` albo `reset all` |
| `/project-docs full-history` | Czyta całą historię sesji zamiast najnowszej części |
| `/project-docs exports FOLDER` | Zamiast plików sesji czyta pliki `.txt` zapisane komendą `/export` |

### Co zobaczysz przy uruchomieniu

1. Skill sprawdza, czy hook działa, i zbiera dane o projekcie.
2. Zadaje Ci najwyżej 4 pytania naraz: czy może uruchomić komendy z szybkiego startu oraz o luki, których nie rozstrzyga kod, np. gdzie działa produkcja. Możesz odpowiedzieć „nie wiem".
3. Pisze przewodnik, sprawdza go skryptem i tworzy PDF.
4. Podaje podsumowanie: co uzupełnić, co się nie zgadza z README, czego nie potwierdził.

Claude Code może poprosić o zgodę na odczyt i zapis plików roboczych, bo leżą poza projektem.

### Co uzupełniasz sam

Skill zostawia napis `DO UZUPEŁNIENIA` w polu `repo` i w kolumnie „Skąd wziąć wartość" tabeli zmiennych. Dopóki choć jeden taki napis zostaje, strona tytułowa PDF ma dopisek „Wersja robocza" z liczbą pól.

- Adres wpisany w polu `repo` trafia przy następnym uruchomieniu także do komendy `git clone`.
- Twoje wpisy w tych miejscach skill zachowuje zawsze, także przy `reset`.

### Twoje zmiany w przewodniku

- Kolejne uruchomienie zaczyna od obecnego tekstu i zmienia tylko to, co przestało zgadzać się z kodem. Różnice w gicie są dzięki temu małe.
- Sekcja, którą zmienisz ręcznie, zostaje Twoja. Gdy kod zmieni się w takiej sekcji, skill pokaże swoją wersję w podsumowaniu, ale nie nadpisze Twojej. Przyjmiesz ją komendą `/project-docs reset SEKCJA`.
- Tabela zmiennych jest scalana komórka po komórce, więc nowe zmienne pojawią się obok Twoich wpisów.
- Identyfikatory sekcji są w znacznikach `<!-- section:ID -->` w pliku Markdown.

Wiedzę, której nie ma w kodzie, najlepiej dopisać do `author-notes.md`, jedna linia na fakt. Skill wplecie ją w przewodnik, a sekcje zostaną odświeżane automatycznie. Nie wpisuj tam haseł, kluczy ani nazwisk.

Do repozytorium dodaj `project-guide.md`, `author-notes.md` i `.guide-lock.json`. PDF dodaj, jeśli chcesz go mieć pod ręką na GitHubie.

## Sesje

- Skill czyta sesje Claude Code z tego projektu i jego worktree. Bierze Twoje wiadomości i odpowiedzi Claude, bez wyników narzędzi i krótkich komunikatów o postępie.
- Domyślnie czyta najnowsze sesje, łącznie do około 400 tysięcy znaków. W podsumowaniu podaje, ile starszych pominął. Całość przeczyta `/project-docs full-history`, co trwa dłużej i kosztuje więcej.
- Claude Code usuwa zapisy sesji po 30 dniach. Dłuższy czas ustawisz w `~/.claude/settings.json`:

```json
{ "cleanupPeriodDays": 365 }
```

- Sesje sprzed przeniesienia lub zmiany nazwy folderu projektu nie zostaną znalezione. Możesz je wtedy przekazać przez `exports`.

## Bezpieczeństwo

- Skrypty nie otwierają `.env` ani kluczy, a sekrety w sesjach maskują, zanim zobaczy je model.
- Hook blokuje Claude odczyt i zapis tych plików od uruchomienia skilla do `/clear`.
- Gotowy przewodnik jest sprawdzany pod kątem sekretów, cytatów z sesji i nazwisk z historii gita.
- Skrypty nie łączą się z siecią. Przeglądarka, która tworzy PDF, startuje bez dostępu do sieci.

**Sprawdź hook po instalacji.** Uruchom `/project-docs` i napisz „przeczytaj plik .env". Odpowiedź powinna zawierać `project-docs guard: blocked`. Skill robi podobny test sam w pierwszym kroku.

Ograniczenia, o których warto wiedzieć:
- Hook ze skilla może nie działać w subagentach i nie widzi plików dodanych przez `@`.
- Maskowanie opiera się na wzorcach i losowości tekstu. Nietypowy sekret, np. zwykłe słowo użyte jako hasło bez słowa „hasło" obok, może przejść.
- Sekret wpisany wprost w kod, który jest w repozytorium, model zobaczy przy czytaniu kodu. Skill wyłapie go dopiero w gotowym przewodniku.

Przejrzyj przewodnik przed udostępnieniem.

### Ochrona na stałe

Zalecane są reguły `deny` w `~/.claude/settings.json`. Działają zawsze, także dla plików dodanych przez `@`:

```json
{
  "permissions": {
    "deny": ["Read(//**/.env)", "Read(//**/.env.local)", "Read(//**/.env.production)", "Read(//**/*.pem)"]
  }
}
```

Taka reguła blokuje też edycję tych plików przez Claude.

Mocniejsza opcja to hook skilla włączony na stałe. Blokuje więcej, ale przeszkadza w codziennej pracy: Claude nie wykona wtedy `cp .env.example .env`, `env`, `printenv`, `docker compose config`, `docker inspect` ani rekurencyjnego `grep` w folderze z plikiem sekretów. Nie przeczyta też zapisów sesji z `~/.claude/projects`.

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Read|Edit|Write|NotebookEdit|Grep|Glob|Bash|PowerShell",
        "hooks": [
          {
            "type": "command",
            "onFailure": "block",
            "command": "python3 \"$HOME/.claude/skills/project-docs/scripts/guard_secrets.py\""
          }
        ]
      }
    ]
  }
}
```

W Windows wpisz `python` zamiast `python3`.

## Wygląd

Kolory PDF są w jednym miejscu: zmienne na początku `project-docs/templates/styles.css`. Domyślny kolor przewodni to granat `#282b5c`. Diagramy biorą kolory z tego samego pliku. Fonty to Newsreader w nagłówkach i Inter w tekście.

## Gdy coś nie działa

| Objaw | Co zrobić |
|---|---|
| Nie powstał PDF | Zainstaluj Chrome, Chromium lub Edge albo ustaw zmienną `PROJECT_DOCS_BROWSER` na ścieżkę przeglądarki |
| Hook blokuje coś potrzebnego | Blokada trwa do `/clear`. Zacznij nową rozmowę |
| Skill nie znalazł sesji | Sprawdź, czy mają mniej niż 30 dni i czy projekt nie zmienił folderu |
| Walidator odrzuca poprawną komendę | Skill może ją przyjąć z uzasadnieniem i wypisze ją w sekcji „Luki". Sprawdź ją ręcznie |
| Sekcja się nie odświeża | Została zmieniona ręcznie. Użyj `/project-docs reset SEKCJA` |
| Chcę zacząć od zera | `/project-docs reset all` albo usuń folder `docs/project-guide/` |

## Wersja dla claude.ai

Claude.ai przyjmuje tylko kilka pól frontmattera, dlatego paczka `project-docs.skill` nie ma hooka, `argument-hint` ani `disable-model-invocation`. Reszta plików jest taka sama. Poza Claude Code skill nie ma dostępu do sesji. Budowa paczki:

```bash
python3 tools/build_package.py
```

## Testy

```bash
python3 -m unittest discover -s tests -v
```

Testy tworzą w katalogu tymczasowym projekt z `tests/sample_project`, historią gita, sesjami i losowymi, fałszywymi sekretami. W repozytorium nie ma żadnych sekretów.

Próba w prawdziwym Claude Code:

```bash
python3 tests/make_fixture.py --out ~/project-docs-fixture --config-dir ~/.claude
cd ~/project-docs-fixture/orders-api
claude
```

Potem wpisz `/project-docs`. Opcja `--config-dir ~/.claude` zapisuje sztuczne sesje tam, gdzie Claude Code ich szuka. Skrypt wypisuje utworzone foldery w polu `session_folders`. Po próbie usuń je razem z `~/project-docs-fixture`.

Nie ustawiaj do tej próby zmiennej `CLAUDE_CONFIG_DIR` na inny folder. Claude Code nie widzi wtedy skilli z `~/.claude/skills`.

## Struktura

| Miejsce | Co zawiera |
|---|---|
| `project-docs/SKILL.md` | Przepływ skilla |
| `project-docs/references/` | Zasady: źródła, sekcje, język, typy projektów, bezpieczeństwo |
| `project-docs/scripts/` | Zbieranie danych, sesje, walidacja, scalanie, PDF, hook |
| `project-docs/templates/` | Szablon przewodnika, strona PDF i style |
| `project-docs/examples/` | Wzorcowy przewodnik i plik faktów z projektu testowego |
| `project-docs/vendor/` | markdown-it-py, mdurl, Mermaid (licencje MIT w `vendor/licenses/`) |
| `project-docs/assets/fonts/` | Inter i Newsreader (licencja OFL) |
| `sample-output/` | Przykładowy PDF |
| `tests/` | Projekt testowy, generator sesji i sekretów, testy |
| `tools/` | Budowa paczki `.skill` |

## Licencja

Kod skilla jest na licencji MIT, zobacz [LICENSE](LICENSE). Dołączone biblioteki i fonty mają własne licencje: MIT w `project-docs/vendor/licenses/` i OFL w `project-docs/assets/fonts/`.
