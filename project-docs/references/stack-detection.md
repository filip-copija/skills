# Co przeczytać w danym projekcie

Zacznij od `project.json`: `manifests`, `entrypoint_candidates`, `commands`, `env`, `ci_files`. Potem przeczytaj pliki z tej listy.

## Zawsze

1. README i CLAUDE.md lub AGENTS.md.
2. Manifest i plik z komendami: `package.json`, `pyproject.toml`, `Makefile` itp.
3. Punkt wejścia i plik z konfiguracją.
4. Jedna pełna ścieżka przez system: od wejścia (żądanie, plik, zdarzenie) do wyniku (odpowiedź, zapis, raport).
5. Workflow CI i pliki wdrożenia.
6. Dwa lub trzy testy. Pokazują, jak autor rozumie działanie.

W dużym projekcie wybierz najważniejsze moduły. To, czego nie przeczytasz, wpisz do „Luk".

## Według typu

| Ślad w projekcie | Przeczytaj też |
|---|---|
| FastAPI, Flask, Django | routery lub `urls.py`, modele, serwisy, ustawienia, middleware |
| Express, NestJS, Next.js | routing, `middleware`, `next.config`, warstwę dostępu do danych |
| React, Vue, Svelte | główny komponent, routing, stan, klienta API |
| Alembic, Prisma, Flyway, EF | ostatnie migracje i konfigurację, komendę tworzącą migrację |
| Docker Compose | usługi, porty, `env_file`, `depends_on`, `healthcheck`, wolumeny, profile |
| Dockerfile | etapy, użytkownika, `CMD`, `ENTRYPOINT` |
| Terraform, Helm, Bicep | zmienne wejściowe, środowiska, moduły. Bez `*.tfvars` i stanu |
| dbt, Airflow, Dagster | źródła, modele, harmonogram, połączenia (same nazwy) |
| Power BI, Fabric, notebooki | źródła danych, kolejność notebooków, miary, harmonogram odświeżania |
| SQL Server, procedury | schematy, zadania, kolejność skryptów |
| Agent LLM, RAG | prompty, modele, narzędzia agenta, magazyn wektorowy, limity i ewaluację |
| CLI lub biblioteka | publiczne API, `project.scripts` lub `bin`, przykłady użycia |
| Monorepo | manifest główny, listę pakietów i zależności między nimi. Szczegóły tylko głównych pakietów |
| .NET | `Program.cs`, `appsettings.json` (same nazwy kluczy), `launchSettings.json`, projekty w `.sln` |
| Java, Spring | klasę z `main`, `application.yml` lub `.properties` (same nazwy kluczy), profile |
| Go | `main.go` w `cmd/`, pakiety w `internal/`, sposób czytania konfiguracji |
| Schemat zmiennych w TypeScript (zod, envalid) | plik ze schematem. To on mówi, które zmienne są wymagane |

## Na co zwrócić uwagę

- Kolejność startu: co musi działać, zanim ruszy reszta.
- Zmienne wymagane do startu. `os.environ["X"]` kończy program błędem, a `os.getenv("X")` zwraca pustą wartość.
- `project.json` rozpoznaje typowe sposoby czytania zmiennych. Własne funkcje konfiguracyjne sprawdź ręcznie.
- `env.check_manually` to nazwy odgadnięte ze schematu. Dodaj do tabeli tylko te, które potwierdzisz w kodzie.
- Konfiguracja bywa poza zmiennymi środowiskowymi, np. w `appsettings.json`. Opisz wtedy nazwy kluczy w sekcji o zmiennych, bez wartości.
- `ci_secrets` to sekrety i zmienne, których CI oczekuje w ustawieniach repozytorium.
- Port i adres widoczny z komputera mogą być inne niż wewnątrz kontenera.
- `stale_document_commands` zawiera komendy z README, których nie ma w projekcie. Podaj działającą i zgłoś różnicę.
- Komendę tylko z README traktuj jako niepotwierdzoną, dopóki nie znajdziesz jej w manifeście albo skrypcie.
