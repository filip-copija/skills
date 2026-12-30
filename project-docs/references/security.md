# Bezpieczeństwo

## Czego nie czytać

- `.env`, `.env.local`, `.env.production` i inne prawdziwe pliki env. Wolno czytać tylko `.env.example`, `.env.sample`, `.env.template`.
- Klucze i certyfikaty (`*.pem`, `*.key`, `id_rsa`), `credentials.json`, `secrets.*`, `*.tfvars`, stan Terraform, `.npmrc`, `.pypirc`, `.netrc`, folder `secrets/`.
- Surowe pliki `*.jsonl` z `~/.claude/projects/` i `history.jsonl`. Tekst sesji bierzesz tylko z `$W/sessions/`.

Lista plików pominiętych w projekcie jest w `project.json`, pole `secret_files_not_read`. Możesz napisać, że plik istnieje, ale nie zgaduj jego zawartości.

Nie twórz i nie nadpisuj `.env`, także wtedy, gdy użytkownik zgodził się na uruchomienie komend z szybkiego startu. Autor ma zwykle własny, działający plik. Kroku z kopiowaniem `.env.example` nie sprawdzasz.

Pliki konfiguracyjne zapisane w repozytorium, np. `appsettings.json` albo `application.yml`, czytaj dla nazw kluczy. Wartości z nich nie przepisuj.

## Komendy, które ujawniają wartości

Nie uruchamiaj `env`, `printenv`, `docker compose config` bez `--services`, `docker inspect`, `echo $ZMIENNA`. Do szukania w projekcie używaj narzędzia Grep albo `git grep`, bo pomijają pliki ignorowane przez git. Hook zablokuje wyszukiwanie tylko wtedy, gdy plik z sekretami nie jest ignorowany.

## Czego nie publikować

- Wartości sekretów, także starych, testowych i zamaskowanych fragmentów typu `sk-abc...`.
- Cytatów z sesji. Opisuj sens własnymi słowami.
- Nazwisk, adresów e-mail i nicków innych osób. Zamiast nazwiska napisz rolę albo „zespół". Autor przewodnika jest wyjątkiem.
- Prywatnych adresów serwerów i nazw kont, jeśli nie ma ich w kodzie.

Jako format zmiennej podawaj wzór: `postgresql://UŻYTKOWNIK:<hasło>@HOST:5432/BAZA`, a nie wartość. Komenda generująca sekret, np. `openssl rand -hex 32`, jest w porządku.

## O co pytać

Zapytaj przed komendą, która:
- instaluje pakiety albo pobiera obrazy,
- startuje kontenery, migracje lub seed,
- pisze do bazy, plików projektu albo usługi zewnętrznej,
- łączy się z siecią.

Bez pytania wolno uruchamiać skrypty skilla i komendy tylko do odczytu: `git log`, `git grep`, `git ls-files`, `ls`.

Autora nie pytaj o wartości sekretów. Jeśli poda je sam, nie zapisuj ich w notatkach ani w przewodniku.

## Gdy hook zablokuje wywołanie

To oczekiwane. Nie próbuj obejść blokady inną komendą ani skryptem. Użyj `project.json` albo `.env.example`. Jeśli brakuje Ci informacji, wpisz ją do „Luk".
