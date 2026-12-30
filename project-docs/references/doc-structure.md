# Sekcje przewodnika

Każda sekcja zaczyna się znacznikiem `<!-- section:ID -->` i nagłówkiem `##`. Nie zmieniaj ID, bo po nich działa zachowanie ręcznych zmian. Pomiń sekcję, która nie pasuje do projektu. Zawsze zostają: `overview`, `quickstart`, `map`, `gaps`, a przy zmiennych środowiskowych także `env`.

Strona tytułowa i spis treści w PDF powstają same z metadanych i nagłówków.

## Metadane

| Pole | Wartość |
|---|---|
| `title` | nazwa projektu |
| `description` | jedno zdanie: co robi i dla kogo |
| `author` | `git.author` z `project.json` |
| `date` | `date` z `project.json` |
| `commit` | `git.commit` z `project.json`, a gdy są niezatwierdzone zmiany, z dopiskiem `+ zmiany lokalne` |
| `repo` | `DO UZUPEŁNIENIA`. Autor wpisuje adres sam, a skrypt zachowuje go przy kolejnych uruchomieniach |

## Pytania, na które odpowiada sekcja

| ID | Nagłówek | Pytania |
|---|---|---|
| `overview` | Projekt w 60 sekund | Co to jest? Kto tego używa? Co wchodzi i co wychodzi? Jakie są główne części? |
| `quickstart` | Szybki start | Jak uruchomić projekt od zera? Po czym poznam, że działa? |
| `requirements` | Wymagania i dostępy | Co muszę mieć zainstalowane? Jakich dostępów potrzebuję? |
| `env` | Zmienne środowiskowe | Co ustawić, w jakim formacie, co się stanie bez tego? |
| `architecture` | Architektura | Z czego składa się system? Którędy płyną dane? |
| `map` | Mapa folderów | Gdzie co leży? Od którego pliku zacząć? Gdzie zmienić konkretną funkcję? |
| `daily` | Codzienna praca | Jak uruchomić, testować, zmienić bazę? Jak zrobić i oddać typową zmianę? |
| `deployment` | Wdrożenie i środowiska | Jak kod trafia na produkcję? Czym różnią się środowiska? |
| `decisions` | Decyzje techniczne | Dlaczego jest tak, a nie inaczej? Czego nie próbować ponownie? |
| `problems` | Typowe problemy | Co zrobić, gdy widzę ten błąd? |
| `glossary` | Słowniczek | Co znaczą nazwy z projektu i trudniejsze pojęcia? |
| `gaps` | Luki i rzeczy niepotwierdzone | Czemu nie ufać? Czego nie wiadomo? |

## Wymagania szczegółowe

**quickstart.** Ponumerowane kroki od sklonowania repo do działającego projektu. Każdy krok ma komendę, oczekiwany efekt i sposób sprawdzenia.
- Pierwszy krok to `git clone <adres repozytorium>` i `cd <folder projektu>`. Zostaw dosłownie `<adres repozytorium>`: skrypt wstawi adres, gdy autor wpisze go w polu `repo`.
- Uwzględnij zmienne, których nie ma w `.env.example`, bo bez nich start się nie uda.
- Napisz, które wartości czytelnik wymyśla sam i jakich znaków unikać, np. `@` i `/` w haśle wewnątrz adresu bazy.
- Powiedz, kiedy potrzebne jest drugie okno terminala i czy projekt musi już działać.
- Ostatni wynik pokaż w całości, np. przykładową odpowiedź API.
- Podaj, jak zatrzymać projekt.
- Jeśli komend nie uruchomiono, napisz to jednym zdaniem na początku sekcji, z linkiem do „Luk".

**requirements.** Wymień każde narzędzie, które czytelnik uruchamia w komendach przewodnika, także pomocnicze, np. `curl` i `openssl`. Gdy skróty z `make` nie zadziałają w Windows, dodaj tabelę: skrót i pełna komenda dla każdego używanego skrótu. Sekrety i zmienne z `ci_secrets` w `project.json` wypisz jako ustawienia repozytorium potrzebne do działania CI, bez wartości.

**env.** Jedna tabela z sześcioma kolumnami w tej kolejności: Zmienna, Do czego służy, Wymagana, Przykładowy format, Gdzie używana, Skąd wziąć wartość. Nazwa w backtickach. W ostatniej kolumnie zawsze `DO UZUPEŁNIENIA`, bo wypełnia ją autor. Pod tabelą dodaj zdanie, które wartości do pracy lokalnej można wymyślić samemu, a które trzeba od kogoś dostać. Napisz, co się stanie bez każdej wymaganej zmiennej. Potem wypisz różnice między kodem a `.env.example`: czego brakuje i co jest nieużywane.

**architecture.** Najpierw dwa zdania, potem diagram Mermaid, potem ponumerowany przepływ jednego typowego żądania lub zadania. Drugi diagram dodaj tylko dla osobnego, ważnego przepływu.
- Projekt z API: dodaj tabelę adresów (metoda, ścieżka, do czego służy) i jedno przykładowe żądanie z pełną treścią. Uwzględnij strony, które tworzy sam framework, np. dokumentację pod `/docs`. Napisz, czy API sprawdza, kto pyta.
- Integracja z podpisem lub tokenem: podaj algorytm, kodowanie i nagłówek oraz komendę, którą można to sprawdzić lokalnie.
- Projekt z danymi: pokaż przykładowy plik lub rekord na wejściu i na wyjściu.

**map.** Tabela folderów i ważnych plików z głównego katalogu, w tym plików z zasadami dla osób zmieniających kod, np. `CLAUDE.md`. Dalej akapit „Zacznij od", a potem tabela „Chcę zmienić… → plik" z 4-8 typowymi zmianami i nazwami funkcji. Rozróżnij zmianę lokalną (`.env`) od zmiany dla wszystkich (kod). Gdy zmiana ma opisaną procedurę w sekcji `daily`, wskaż ją.

**daily.** Tabela komend z informacją, czy projekt musi działać, a potem 2-3 typowe zmiany krok po kroku. Wybierz takie, które wynikają z budowy projektu, np. nowy endpoint i nowa kolumna w bazie. Wymień wszystkie pliki na drodze danych: przyjęcie, przetworzenie, zapis, odpowiedź, test. Ścieżkę pliku, który dopiero powstanie, zapisz z `<nazwą>`, np. `app/routers/<nazwa>.py`. Na końcu dodaj krótki punkt „Oddaj zmianę", jeśli CI albo historia gita pokazują, jak to się robi: gałąź, pull request, co sprawdza CI.

**deployment.** Opisz to, co widać w CI i plikach wdrożenia, oraz to, co autor zapisał w notatkach. Jeśli pipeline kończy się na zbudowaniu obrazu, napisz to wprost.

**decisions.** Tabela lub krótkie akapity: decyzja, powód, skutek dla osoby zmieniającej kod. Porzucone pomysły w osobnym punkcie „Sprawdzone i porzucone", z powodem.

**problems.** Tabela: objaw, przyczyna, rozwiązanie. Objaw to tekst błędu albo zachowanie, które zobaczy użytkownik. Rozwiązanie to działanie, a nie samo „sprawdź": napisz też, co zrobić, gdy sprawdzany element jest w porządku.

**gaps.** Lista punktów. Tu trafiają nieaktualne fragmenty README, fakty `unconfirmed`, komendy, których nie uruchomiono, i komendy z `overrides`.
- Czytelnik nie może nikogo zapytać. Nie pisz „zapytaj autora" ani „ustal z zespołem". Napisz, czego nie wiadomo i jak to ograniczyć albo sprawdzić samemu.
- Luki, które zna tylko autor, zamknij pytaniami w kroku 5, zanim trafią do tej sekcji.
- Poprawki, które powinien zrobić opiekun projektu, np. dopisanie zmiennej do `.env.example`, zapisz jako czynność do wykonania.
