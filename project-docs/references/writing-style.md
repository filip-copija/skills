# Język

Czytelnik jest programistą albo analitykiem, ale nie zna tego projektu. Czyta wybiórczo, najczęściej PDF albo plik Markdown w repozytorium.

## Zasady

1. Jedno zdanie, jedna myśl. Najczęściej do 20 słów.
2. Zacznij od odpowiedzi, potem dodaj szczegóły.
3. Pisz do czytelnika: „uruchom", „sprawdź".
4. Nowe pojęcie wyjaśnij przy pierwszym użyciu jednym zdaniem.
5. Podawaj konkret: plik, funkcję, komendę, liczbę.
6. Nazwy plików, komend i zmiennych zapisuj w backtickach, dokładnie jak w kodzie.
7. Liczbę z kodu przelicz na zrozumiałą jednostkę: „20000 groszy, czyli 200 zł".
8. Nie używaj długich pauz. Wystarczy przecinek, dwukropek albo kropka.
9. Bez ocen („nowoczesny", „wydajny") i bez wstępów typu „W tej sekcji".
10. Zamiast „ta zmienna" albo „ten plik" podaj nazwę, zwłaszcza w ramkach i tabelach. Czytelnik może zacząć od tego miejsca.
11. To samo działanie opisuj wszędzie tak samo, np. restart po zmianie `.env`.
12. Fakt znany tylko z notatek autora zacznij od słów „Według autora projektu". Czytelnik wie wtedy, że nie znajdzie go w kodzie.
13. Nie wspominaj o sesjach, faktach, skryptach ani o tym, jak powstał przewodnik. Wyjątek: sekcja „Luki" może mówić, że informacja pochodzi z zapisków z pracy nad projektem.

## Przykłady

| Źle | Dobrze |
|---|---|
| Aplikacja wykorzystuje mechanizm healthcheck w celu zapewnienia poprawnej kolejności startu. | API czeka, aż baza będzie gotowa. Pilnuje tego `healthcheck`, czyli test, który Docker powtarza co 2 sekundy. |
| Skonfiguruj odpowiednio zmienne środowiskowe. | Skopiuj `.env.example` do `.env` i dopisz `PAYMENT_WEBHOOK_SECRET`. Bez tej zmiennej API kończy pracę błędem `KeyError`. |
| Logika biznesowa znajduje się w warstwie serwisów. | Cenę liczy funkcja `price_order()` w `app/services/pricing.py`. |
| Uruchom testy. | Uruchom `make test`. Na końcu zobaczysz `4 passed`. |
| Zdecydowano o zastosowaniu integerów. | Kwoty są w groszach, bo ułamki dawały błędy zaokrągleń. Nowe pole z kwotą też zapisz jako liczbę całkowitą. |

## Formatowanie

- Blok kodu zawsze ma język: `bash`, `powershell`, `json`, `text`, `mermaid`.
- Blok `bash` zawiera tylko komendy. Oczekiwany wynik podaj w osobnym bloku `text` albo w zdaniu.
- Po komendzie, która coś sprawdza, napisz, jaki wynik oznacza sukces.
- Link do innej sekcji prowadzi do nagłówka: małe litery, myślniki zamiast spacji, bez kropek i przecinków, np. `[Wymagania](#wymagania-i-dostępy)`. Takie linki działają na GitHubie i w PDF.
- Gdy komenda różni się w Windows, podaj obie wersje.
- Linia kodu ma do 90 znaków, żeby zmieściła się w PDF.
- Tabela ma najwyżej 4 kolumny. Wyjątkiem jest tabela zmiennych.
- Ramkę z akcentem tworzy cytat zaczynający się od `**Ważne:**`. Użyj jej najwyżej 3 razy w całym przewodniku.
- Znak `|` w komórce tabeli zapisz jako `\|`.

## Diagramy

- Użyj `flowchart TB` albo `sequenceDiagram`. Układ pionowy mieści się na stronie A4.
- Najwyżej 10 elementów i krótkie etykiety, do 4 słów.
- Etykiety z nawiasami, ukośnikami lub polskimi znakami zapisz w cudzysłowie: `api["API (FastAPI)"]`.
- Nie ustawiaj kolorów ani stylów. Motyw dodaje skrypt.
- Każdy element diagramu musi istnieć w kodzie albo być zewnętrzną usługą, z którą kod się łączy.
