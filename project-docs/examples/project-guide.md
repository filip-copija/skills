---
title: "orders-api"
description: "API, które przyjmuje zamówienia sklepu i zapisuje, czy zostały opłacone."
author: "Anna Nowak"
date: "2026-12-30"
commit: "55a52cd"
repo: "DO UZUPEŁNIENIA"
---

<!-- section:overview -->
## Projekt w 60 sekund

`orders-api` to API HTTP, czyli program, z którym inne programy rozmawiają przez adresy URL. Sklep wysyła do niego zamówienia, a operator płatności informuje je o wpłatach.

- **Wejście:** lista produktów z cenami i adres e-mail klienta.
- **Wynik:** zapisane zamówienie z kosztem dostawy, sumą i datą płatności.
- **Główne części:** aplikacja w Pythonie (FastAPI) i baza PostgreSQL. Obie działają w Dockerze.

Projekt nie ma ekranów dla użytkownika. Nie wysyła też paczek ani maili.

<!-- section:quickstart -->
## Szybki start

Potrzebujesz Dockera i `make`. Szczegóły i wersja dla Windows są w sekcji [Wymagania i dostępy](#wymagania-i-dostępy). Efekty kroków wynikają z kodu. Komend nie uruchomiono podczas pisania, zobacz [Luki](#luki-i-rzeczy-niepotwierdzone).

### 1. Pobierz kod

```bash
git clone <adres repozytorium>
cd <folder projektu>
```

**Efekt:** jesteś w folderze z plikiem `docker-compose.yml`. Wszystkie dalsze komendy uruchamiaj w tym miejscu.

### 2. Utwórz plik z konfiguracją

```bash
cp .env.example .env
```

**Efekt:** powstaje plik `.env`. Git go ignoruje, więc Twoje hasła nie trafią do repozytorium.

### 3. Uzupełnij konfigurację

Najpierw wygeneruj losowy klucz:

```bash
openssl rand -hex 32
```

Otwórz `.env` i dopisz na końcu linię z tym kluczem:

```text
PAYMENT_WEBHOOK_SECRET=<wygenerowany klucz>
```

W tym samym pliku hasło bazy to `change-me`. Występuje dwa razy: w `POSTGRES_PASSWORD` i wewnątrz `DATABASE_URL`. Możesz je zmienić na własne, ale w obu miejscach musi być takie samo. Użyj tylko liter i cyfr, bo znaki `@`, `:` i `/` psują adres bazy.

> **Ważne:** `PAYMENT_WEBHOOK_SECRET` nie ma w `.env.example`. Bez tej zmiennej API kończy pracę błędem `KeyError`.

### 4. Uruchom API i bazę

```bash
make dev
```

**Efekt:** po zbudowaniu obrazu zobaczysz `Uvicorn running on http://0.0.0.0:8000`. Zostaw to okno otwarte.

**Sprawdź:** otwórz drugie okno terminala w tym samym folderze i uruchom `curl http://localhost:8000/health`. Odpowiedź to `{"status":"ok"}`.

### 5. Utwórz tabele i przykładowe zamówienie

W drugim oknie, gdy projekt działa:

```bash
make migrate
make seed
```

**Efekt:** powstają tabele `orders` i `order_items`, a druga komenda wypisze `Seeded 1 order`. Każde kolejne `make seed` dodaje następne takie samo zamówienie.

**Sprawdź:** otwórz <http://localhost:8000/orders/1>. Zobaczysz:

```json
{
  "id": 1,
  "customer_email": "klient@example.com",
  "shipping_grosze": 1499,
  "total_grosze": 21199,
  "paid_at": null
}
```

### 6. Zatrzymaj projekt

```bash
make stop
```

**Efekt:** kontenery znikają, a dane w bazie zostają.

<!-- section:requirements -->
## Wymagania i dostępy

| Co | Po co | Jak sprawdzić |
|---|---|---|
| Docker z Compose | Uruchamia API i bazę | `docker compose version` |
| `make` | Skraca komendy | `make --version` |
| `git` | Pobiera kod | `git --version` |
| `openssl` | Generuje klucz i podpis testowy | `openssl version` |
| `curl` | Wysyła próbne żądania do API | `curl --version` |

Nie musisz instalować Pythona ani PostgreSQL. Są w obrazach Dockera: Python 3.13 i PostgreSQL 17.

Do pracy lokalnej nie potrzebujesz żadnych kont. Według autora projektu prawdziwe płatności obsługuje operator Płatności24. Klucz webhooka ustawia się w jego panelu, w zakładce Integracje.

### Windows

W Windows możesz użyć Git Bash. Ma `cp` i `openssl`, ale nie ma `make`. Zamiast skrótów wpisuj pełne komendy:

| Skrót | Pełna komenda |
|---|---|
| `make dev` | `docker compose up --build` |
| `make stop` | `docker compose down` |
| `make migrate` | `docker compose exec api alembic upgrade head` |
| `make migration m="opis"` | `docker compose exec api alembic revision --autogenerate -m "opis"` |
| `make seed` | `docker compose exec api python -m scripts.seed` |
| `make test` | `docker compose run --rm --no-deps api pytest` |

<!-- section:env -->
## Zmienne środowiskowe

Zmienne środowiskowe to ustawienia przekazywane programowi z zewnątrz. Docker Compose czyta je z pliku `.env` w głównym folderze.

| Zmienna | Do czego służy | Wymagana | Przykładowy format | Gdzie używana | Skąd wziąć wartość |
|---|---|---|---|---|---|
| `DATABASE_URL` | Adres bazy dla API i migracji | Tak | `postgresql+psycopg://orders:<hasło>@db:5432/orders` | `app/config.py:3` | DO UZUPEŁNIENIA |
| `PAYMENT_WEBHOOK_SECRET` | Klucz, którym API sprawdza podpis powiadomień o płatności | Tak | `<losowy tekst, 64 znaki>` | `app/config.py:4` | DO UZUPEŁNIENIA |
| `POSTGRES_PASSWORD` | Hasło lokalnej bazy. Musi być takie samo jak w `DATABASE_URL` | Tak | `<hasło>` | `docker-compose.yml:19` | DO UZUPEŁNIENIA |
| `APP_ENV` | Rodzaj środowiska. Wartość `production` ukrywa stronę `/docs` | Nie, domyślnie `development` | `development` | `app/config.py:5` | DO UZUPEŁNIENIA |
| `LOG_LEVEL` | Jak szczegółowe są logi | Nie, domyślnie `INFO` | `DEBUG` | `app/config.py:6` | DO UZUPEŁNIENIA |
| `FREE_SHIPPING_FROM` | Kwota zamówienia w groszach, od której dostawa jest darmowa | Nie, domyślnie `20000`, czyli 200 zł | `20000` | `app/config.py:7` | DO UZUPEŁNIENIA |

Do pracy lokalnej nie potrzebujesz wartości od nikogo. Zostaw te z `.env.example`, ewentualnie zmień hasło bazy, i dopisz własny `PAYMENT_WEBHOOK_SECRET`. Na produkcji ten klucz musi być taki sam jak w panelu operatora płatności.

Bez `DATABASE_URL` lub `PAYMENT_WEBHOOK_SECRET` API kończy pracę błędem `KeyError`. Bez `POSTGRES_PASSWORD` nie wystartuje baza.

### Różnice między kodem a .env.example

- **Brakuje:** `PAYMENT_WEBHOOK_SECRET`. Kod jej wymaga, a w `.env.example` jej nie ma.
- **Nieużywana:** `REDIS_URL`. Jest w `.env.example`, ale kod jej nie czyta. Możesz ją pominąć.

<!-- section:architecture -->
## Architektura

System ma dwie części: API i bazę danych. API przyjmuje żądania, liczy cenę i zapisuje wynik w bazie.

```mermaid
flowchart TB
  shop["Sklep"] -->|"nowe zamówienie"| api["API (FastAPI)"]
  operator["Operator płatności"] -->|"webhook z podpisem"| api
  api --> pricing["Liczenie ceny i dostawy"]
  api -->|"odczyt i zapis"| db[("PostgreSQL")]
  alembic["Migracje Alembic"] -->|"zmiany tabel"| db
```

### Adresy API

| Metoda i ścieżka | Do czego służy |
|---|---|
| `POST /orders` | Tworzy zamówienie |
| `GET /orders/{order_id}` | Zwraca zamówienie |
| `POST /payments/webhook` | Przyjmuje potwierdzenie płatności |
| `GET /health` | Sprawdza, czy API i baza działają |
| `GET /docs` | Strona z listą adresów i formularzami do prób. Tworzy ją FastAPI. Na produkcji jest ukryta |

> **Ważne:** adresy `/orders` nie sprawdzają, kto pyta. Każdy, kto ma dostęp do API, może czytać i tworzyć zamówienia.

### Droga zamówienia

1. Sklep wysyła `POST /orders` z e-mailem i listą produktów.
2. `create_order()` w `app/routers/orders.py` sprawdza dane i woła `price_order()`.
3. `price_order()` w `app/services/pricing.py` sumuje produkty i dolicza dostawę.
4. API zapisuje zamówienie i produkty w bazie, a potem odsyła je z numerem `id`.

Przykładowe żądanie:

```bash
curl -X POST http://localhost:8000/orders \
  -H "Content-Type: application/json" \
  -d '{"customer_email": "klient@example.com",
       "items": [{"name": "Kawa", "quantity": 2, "unit_price_grosze": 4500}]}'
```

Odpowiedź ma `total_grosze` równe `10499`: dwa razy 45 zł i 14,99 zł za dostawę. Błędne dane dają odpowiedź 422 z nazwą pola.

### Droga płatności

Webhook to żądanie, które wysyła do nas inny system, gdy coś się u niego stanie. Tutaj robi to operator płatności.

1. Operator wysyła `POST /payments/webhook` z polem `order_id` i nagłówkiem `X-Signature`.
2. `payment_webhook()` w `app/routers/payments.py` liczy podpis z treści żądania i klucza `PAYMENT_WEBHOOK_SECRET`. To HMAC SHA-256 zapisany szesnastkowo.
3. Zły podpis daje odpowiedź 401, a nieznane zamówienie 404.
4. Przy poprawnym podpisie API zapisuje datę w polu `paid_at` i odpowiada 204. Jeśli data już jest, zostaje bez zmian.

Tak sprawdzisz webhook lokalnie. W miejsce klucza wpisz wartość z `.env`:

```bash
BODY='{"order_id": 1}'
SIG=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac "<klucz>" -r | cut -d' ' -f1)
curl -i -X POST http://localhost:8000/payments/webhook \
  -H "X-Signature: $SIG" -d "$BODY"
```

Odpowiedź `204` oznacza sukces. Adres `/orders/1` pokaże wtedy datę w polu `paid_at`.

<!-- section:map -->
## Mapa folderów

| Miejsce | Co zawiera |
|---|---|
| `app/main.py` | Start aplikacji, podłączenie adresów, `/health` |
| `app/routers/` | Obsługa żądań: zamówienia i płatności |
| `app/services/` | Reguły liczenia ceny |
| `app/models.py` | Tabele bazy jako klasy Pythona |
| `app/schemas.py` | Kształt danych na wejściu i wyjściu |
| `app/config.py` | Odczyt zmiennych środowiskowych |
| `migrations/versions/` | Kolejne zmiany struktury bazy |
| `scripts/seed.py` | Przykładowe zamówienie |
| `tests/` | Testy automatyczne |
| `Makefile` | Skróty komend |
| `docker-compose.yml`, `Dockerfile` | Uruchamianie lokalne i obraz API |
| `.github/workflows/` | Testy i budowanie obrazu w GitHubie |
| `CLAUDE.md` | Dwie zasady dla zmieniających kod: kwoty w groszach, zmiany bazy tylko migracją |

**Zacznij od** `app/main.py`, potem przejdź do `app/routers/orders.py` i `app/services/pricing.py`. Te trzy pliki pokazują całą drogę zamówienia.

### Gdzie co zmienić

| Chcę zmienić | Plik i funkcja |
|---|---|
| Koszt dostawy (dziś 14,99 zł) | `app/services/pricing.py`, stała `STANDARD_SHIPPING_GROSZE` |
| Próg darmowej dostawy tylko u siebie | Zmienna `FREE_SHIPPING_FROM` w `.env` |
| Próg darmowej dostawy dla wszystkich | Wartość domyślna w `app/config.py`, o ile produkcja nie ustawia własnej |
| Sposób liczenia ceny | `app/services/pricing.py`, funkcja `price_order()` |
| Pola przyjmowane w zamówieniu | `app/schemas.py`, klasy `OrderIn` i `ItemIn`, oraz `create_order()` w `app/routers/orders.py`. Pole zapisywane w bazie: zobacz punkt „Dodaj kolumnę w bazie” |
| Sprawdzanie podpisu płatności | `app/routers/payments.py`, funkcja `payment_webhook()` |
| Kolumny w bazie | `app/models.py` i nowa migracja |

<!-- section:daily -->
## Codzienna praca

| Zadanie | Komenda | Projekt musi działać? |
|---|---|---|
| Uruchom projekt | `make dev` | Nie |
| Zatrzymaj projekt | `make stop` | Tak |
| Uruchom testy | `make test` | Nie |
| Zastosuj migracje | `make migrate` | Tak |
| Utwórz migrację | `make migration m="opis"` | Tak |
| Zobacz logi API | `docker compose logs -f api` | Tak |

Zmiany w kodzie działają od razu, bo folder projektu jest podłączony do kontenera. Po zmianie `requirements.txt` lub `.env` uruchom `make stop`, a potem `make dev`.

Testy używają bazy SQLite w pamięci, dlatego nie zmieniają Twoich danych. Dziś poprawny wynik to `4 passed`. SQLite różni się od PostgreSQL, więc zmiany w bazie sprawdź też na działającym projekcie.

### Dodaj nowy adres API

1. Otwórz właściwy plik w `app/routers/` albo utwórz `app/routers/<nazwa>.py`.
2. Dopisz funkcję z dekoratorem `@router.get` lub `@router.post`. Wzoruj się na `read_order()`.
3. Dane wejściowe i wyjściowe opisz klasą w `app/schemas.py`.
4. Nowy plik podłącz w `app/main.py` przez `include_router()`.
5. Dodaj test w `tests/test_api.py` i uruchom `make test`.

### Dodaj kolumnę w bazie

Migracja to plik, który opisuje jedną zmianę struktury bazy.

1. Dodaj pole w klasie `Order` lub `OrderItem` w `app/models.py`.
2. Przy uruchomionym projekcie wykonaj `make migration m="add notes"`.
3. Przeczytaj nowy plik w `migrations/versions/`. Kolumna wymagana w tabeli z danymi potrzebuje wartości domyślnej.
4. Uruchom `make migrate`.
5. Jeśli sklep ma wysyłać to pole, dodaj je w `OrderIn` lub `ItemIn` w `app/schemas.py`. Jeśli ma je widzieć w odpowiedzi, dodaj je w `OrderOut`.
6. Pole zamówienia przekaż w `create_order()` w `app/routers/orders.py`. Pola produktu z `ItemIn` zapisują się same.
7. Uruchom `make test`.

### Oddaj zmianę

1. Wyślij zmianę jako pull request do gałęzi `main`.
2. GitHub Actions uruchomi testy. Ich wynik zobaczysz przy pull requeście.
3. Po scaleniu z `main` powstaje nowy obraz produkcyjny. Na serwer trafia ręcznie, co opisuje sekcja [Wdrożenie i środowiska](#wdrożenie-i-środowiska).

<!-- section:deployment -->
## Wdrożenie i środowiska

Wdrożenie zaczyna się w GitHub Actions, czyli usłudze GitHuba, która sama uruchamia komendy po zmianie w repozytorium. Opisuje je plik `.github/workflows/ci.yml`.

1. Każdy pull request i zmiana na gałęzi `main` uruchamia testy.
2. Po testach na `main` powstaje obraz Dockera w wersji `production`.
3. Obraz trafia do GHCR, czyli magazynu obrazów GitHuba. Jego oznaczeniem jest numer commita.

Na tym automatyka się kończy. Według autora projektu produkcja działa na jednym serwerze VPS, czyli wynajętym serwerze wirtualnym. Nowy obraz uruchamia tam ręcznie administrator sklepu. Po każdym wdrożeniu wykonuje też migracje.

| | Lokalnie | Produkcja |
|---|---|---|
| Etap w `Dockerfile` | `dev` | `production` |
| Przeładowanie po zmianie kodu | Tak | Nie |
| Strona `/docs` | Dostępna | Ukryta, gdy `APP_ENV` ma wartość `production` |

<!-- section:decisions -->
## Decyzje techniczne

| Decyzja | Powód | Co to znaczy dla Ciebie |
|---|---|---|
| Kwoty są liczbami całkowitymi w groszach | Ułamki dawały błędy zaokrągleń | Nowe pole z kwotą nazwij z końcówką `_grosze` i zapisz jako `Integer` |
| API czeka, aż baza będzie gotowa | API startowało szybciej niż PostgreSQL i kończyło pracę błędem | Nie usuwaj `healthcheck` i `depends_on` z `docker-compose.yml` |
| Drugie powiadomienie o tej samej płatności niczego nie zmienia | Operator potrafi je powtórzyć | Zachowaj pierwszą datę w `paid_at` |
| Strukturę bazy zmieniają tylko migracje | Powód nieznany, zasada jest w `CLAUDE.md` | Nie zmieniaj tabel ręcznie w bazie |

### Sprawdzone i porzucone

- **Redis jako pamięć podręczna zamówień.** Odczyt przyspieszył tylko z 3 do 2 ms, a doszło czyszczenie danych po każdej płatności. Pomysł wycofano. Została po nim nieużywana zmienna `REDIS_URL`.

<!-- section:problems -->
## Typowe problemy

| Objaw | Przyczyna | Rozwiązanie |
|---|---|---|
| `KeyError: 'PAYMENT_WEBHOOK_SECRET'` | Zmiennej nie ma w `.env.example` | Dopisz `PAYMENT_WEBHOOK_SECRET` do `.env`, potem `make stop` i `make dev` |
| `connection refused` przy starcie API | Baza jeszcze nie przyjmuje połączeń | Przywróć `healthcheck` i `depends_on` w `docker-compose.yml`, jeśli ich brakuje. Jeśli są, zobacz logi bazy: `docker compose logs db` |
| `password authentication failed` | Hasła w `.env` są różne albo baza pamięta stare hasło | Ustaw to samo hasło w obu zmiennych. Jeśli to nie pomoże, usuń lokalną bazę: `docker compose down -v`. Tracisz wtedy jej dane |
| `relation "orders" does not exist` | Tabele jeszcze nie powstały | Uruchom `make migrate` |
| Webhook zwraca 401 | Podpis nie pasuje do klucza | Podpisz dokładnie tę samą treść, którą wysyłasz, i użyj klucza z `.env` |

<!-- section:glossary -->
## Słowniczek

| Pojęcie | Znaczenie |
|---|---|
| Alembic | Narzędzie, które tworzy i uruchamia migracje |
| FastAPI | Biblioteka Pythona do budowy API |
| Grosze | Jednostka wszystkich kwot. `4500` to 45 zł |
| Healthcheck | Test, który Docker powtarza, żeby sprawdzić, czy usługa działa |
| Migracja | Plik z jedną zmianą struktury bazy |
| Podpis HMAC | Skrót treści policzony z tajnym kluczem. Potwierdza, kto wysłał wiadomość |
| Seed | Przykładowe dane do pracy lokalnej |
| Webhook | Żądanie wysyłane do nas przez inny system |

<!-- section:gaps -->
## Luki i rzeczy niepotwierdzone

- **README jest nieaktualne.** Podaje `make start`, ale w `Makefile` nie ma takiej nazwy. Działa `make dev`.
- **Do poprawienia w repozytorium.** Dopisz `PAYMENT_WEBHOOK_SECRET` do `.env.example`, a `REDIS_URL` usuń.
- **Komendy nie były uruchamiane** podczas pisania przewodnika. Sprawdzono je tylko w kodzie.
- **Wdrożenie jest ręczne.** W repozytorium nie ma plików, które je opisują. Nie wiadomo, jakimi komendami administrator uruchamia nowy obraz, pod jakim adresem działa API ani kto zatwierdza pull requesty.
- **Dostęp do API.** W kodzie nie ma sprawdzania uprawnień. Nie wiadomo, czy chroni je coś przed serwerem.
- **Odbiorca projektu.** Tylko README mówi, że API służy małemu sklepowi.
- **Wersje bibliotek.** `requirements.txt` podaje zakresy, a nie dokładne wersje. Nowa instalacja może dać inne wersje.
- **Plany.** Z zapisków z pracy nad projektem wynika, że API ma kiedyś wysyłać faktury mailem. W kodzie jeszcze tego nie ma.
