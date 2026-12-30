# Poland Fuel Prices — ceny paliw w Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories/)

Custom component dla Home Assistanta: średnie ceny paliw w Polsce oraz oficjalne, obowiązujące i zapowiedziane limity cen. Działa na serwerze HA, bez dodatkowego komputera, crona i tokenu dostępu.

English: A Home Assistant custom integration for Polish national/regional fuel price averages and official current/announced government price caps. Daily fetching at 18:00 Europe/Warsaw, independent source status, fetch timestamps and manual refresh.

## Instalacja przez HACS

Wymagany Home Assistant **2026.10.0 lub nowszy**. Działanie sprawdzono na 2026.10.1.

1. Otwórz HACS → menu ⋮ → **Custom repositories / Niestandardowe repozytoria**.
2. Dodaj `https://github.com/dominikgar/ha-poland-fuel-prices` jako kategorię **Integration**.
3. Wyszukaj **Poland Fuel Prices** i wybierz pobranie instalacji.
4. Zrestartuj Home Assistanta.
5. Otwórz **Ustawienia → Urządzenia i usługi → Dodaj integrację → Poland Fuel Prices** i potwierdź.

To repozytorium niestandardowe HACS. Nie jest częścią domyślnego katalogu HACS. Gdy repozytorium nie ma wydania GitHub Release, HACS instaluje kod z domyślnej gałęzi `main`.

Jeżeli komponent 2.0.0 został wcześniej skopiowany ręcznie, pobierz go przez HACS i zrestartuj HA. Pozostaw dotychczasowy wpis integracji — domena i identyfikatory encji są zachowane. Nie dodawaj drugiej integracji ani starego wpisu `sensor: - platform: poland_fuel_prices` do YAML.

## Co pokazuje integracja

| Źródło | Paliwa | Dane |
| --- | --- | --- |
| [AutoCentrum](https://www.autocentrum.pl/paliwa/ceny-paliw/) | Pb95, Pb98, ON, ON+, LPG | Średnia krajowa oraz najniższa i najwyższa **średnia wojewódzka** |
| [Ministerstwo Energii](https://www.gov.pl/web/energia/wiadomosci) | Pb95, Pb98, ON | Oficjalny limit obowiązujący oraz najbliższy limit zapowiedziany z datami obowiązywania |

Regionalne minimum i maksimum nie oznaczają najtańszej i najdroższej stacji w Polsce. Atrybut `regions` pokazuje województwa odpowiadające skrajnej średniej. Zapowiedziana stawka rządowa jest opublikowanym limitem na przyszły okres, nie prognozą analityczną.

Integracja pobiera listę wiadomości ministerstwa i rozpoznaje komunikaty po tytule, niezależnie od zmieniających się nazw adresów. Odczytuje kompletną stawkę, datę publikacji oraz jawnie podany okres obowiązywania. Gdy zajawka nie zawiera wszystkich cen z jednostką zł/l, pobiera pełny komunikat z oficjalnej strony ministerstwa i sprawdza zgodność dat oraz kompletność cen. Nie dopowiada brakujących jednostek. `source_url` wskazuje listę wiadomości, a `announcement_url` prowadzi do komunikatu.

Podczas bieżącego pobierania uwzględnia wyłącznie komunikaty obowiązujące dzisiaj lub w przyszłości według daty w Polsce. Wygasłe komunikaty nie wywołują dodatkowych pobrań i nie blokują aktualnych cen, jeżeli ich archiwalne strony są niedostępne.

AutoCentrum jest odczytywane zarówno w starszym, jak i nowszym układzie strony. Oznaczenie „-” oznacza brak ceny dla danego paliwa: tylko odpowiednie sensory pozostają niedostępne, pozostałe ceny są aktualizowane normalnie. Diagnostyczny atrybut `missing_fuels` wskazuje paliwa bez średniej krajowej. Brak ceny nie jest zastępowany zerem ani historyczną stawką.

Obsługiwane są pojedyncze dni i zakresy dat w jednym miesiącu, między miesiącami (np. 31 października–2 listopada 2026 r.) oraz między latami, gdy oba lata są jawnie podane. Niepoprawne lub niejednoznaczne daty są odrzucane.

## Aktualność i błędy

Każde źródło jest pobierane **raz dziennie o 18:00 czasu Europe/Warsaw**. Harmonogram jest zakotwiczony w godzinie lokalnej i uwzględnia zmianę czasu. Restart HA odtwarza dane z pamięci podręcznej bez dodatkowego pobrania. O północy jedynie przeliczana jest ważność zapisanych limitów, bez połączenia ze źródłami. Przycisk `button.poland_fuel_prices_refresh` pozwala świadomie wykonać dodatkowe pobranie ręczne.

- `last_success` — ostatnie udane pobranie i rozpoznanie danych.
- `last_attempt` — ostatnia próba odświeżenia, również nieudana.
- `last_data_change` — ostatnia zaobserwowana zmiana danych źródła; od wersji 2.0.5 nie zmienia się przy ponownym pobraniu identycznych danych. Pierwsze pobranie po aktualizacji rozpoczyna śledzenie. To nie jest deklarowana przez wydawcę data publikacji ani wyłącznie zmiana kwoty ceny.
- `next_attempt` — planowany termin kolejnego automatycznego sprawdzenia, uwzględniający rzeczywisty interwał po błędzie; ręczne odświeżenie lub restart może go zmienić.
- `last_error` i status `ok` / `stale` / `error` / `waiting` — wynik sprawdzenia źródła; `stale` oznacza ostatnie zapisane dane po nieudanym pobraniu.
- `source_updated_text` — informacja AutoCentrum o aktualizacji jego danych, jeśli jest dostępna.
- `published_on`, `valid_from`, `valid_to` — daty publikacji i obowiązywania limitów.

Czas pobrania strony nie jest datą aktualizacji danych u wydawcy. Znaczniki czasu są zapisywane ze strefą UTC, a interfejs HA wyświetla je lokalnie. Okres obowiązywania polskich limitów jest liczony według `Europe/Warsaw`.

Identyczna cena przy nowym `last_success` oznacza udane sprawdzenie bez zmiany danych, a nie zatrzymanie pobierania. Diagnostyczny `data_age_minutes` jest pomiarem z chwili `age_measured_at`; przykład pulpitu oblicza wiek pobrania na żywo z daty `last_success`.

Po błędzie źródła ostatnie poprawne dane są wyświetlane przez maksymalnie **27 godzin od udanego pobrania**, także po restarcie. Status źródła i atrybut `data_status` zmieniają się na `stale`, a `cached: true` oznacza dane z pamięci podręcznej. To ostatnie znane ceny, nie potwierdzenie bieżących cen w niedostępnym serwisie. Błąd nie nadaje im nowej daty sukcesu. Po przekroczeniu 27 godzin ceny stają się `unavailable`, a status zmienia się na `error`.

W jednym dziennym cyklu wykonywana jest jedna próba dla każdego źródła, bez szybkich ponowień po błędzie. Następna automatyczna próba przypada kolejnego dnia o 18:00. Gdy serwer zwróci `Retry-After`, wybierana jest pierwsza dzienna pora nie wcześniejsza niż wskazany termin. Ręczny przycisk może świadomie wymusić dodatkowe sprawdzenie. Wynik nieudanej próby jest zapamiętywany także po restarcie; restart nie ponawia zapytania. Status `waiting` oznacza oczekiwanie na pierwsze zaplanowane pobranie, gdy nie ma jeszcze danych.

Także dla danych z pamięci podręcznej limity rządowe są wybierane wyłącznie według opublikowanych dat obowiązywania. Brak przyszłego komunikatu daje `unknown` dla limitu zapowiedzianego. Brak komunikatu obejmującego dzisiejszą datę daje `unavailable` dla limitu aktualnego. Komponent nie przedłuża samodzielnie ważności historycznych stawek. Limit pamięci podręcznej 27 godzin obejmuje 25-godzinny dzień przy zmianie czasu oraz dwugodzinny zapas po planowanym pobraniu. Atrybuty źródła pokazują harmonogram i termin kolejnej próby. Powiadomienia o awarii należy odnosić do braku udanego pobrania od zaplanowanej pory, np. sprawdzać o 20:00 wynik pobrania o 18:00, zamiast alarmować po dwóch godzinach od poprzedniego sukcesu.

## Encje

Łącznie **27 sensorów i jeden przycisk**:

| Identyfikator | Znaczenie |
| --- | --- |
| `sensor.poland_fuel_prices_<paliwo>_avg` | Średnia krajowa |
| `sensor.poland_fuel_prices_<paliwo>_regional_min` | Najniższa średnia wojewódzka |
| `sensor.poland_fuel_prices_<paliwo>_regional_max` | Najwyższa średnia wojewódzka |
| `sensor.poland_fuel_prices_<paliwo>_gov_max` | Limit obowiązujący |
| `sensor.poland_fuel_prices_<paliwo>_gov_next` | Limit zapowiedziany |
| `sensor.poland_fuel_prices_<źródło>_last_success` | Ostatnie udane pobranie |
| `sensor.poland_fuel_prices_<źródło>_last_attempt` | Ostatnia próba odświeżenia |
| `sensor.poland_fuel_prices_<źródło>_status` | Status pobierania |
| `button.poland_fuel_prices_refresh` | Odśwież oba źródła |

Kody paliw: `pb` (Pb95), `pbp` (Pb98), `on`, `onp` (ON+) i `lpg`. Limity rządowe mają sensory dla `pb`, `pbp`, `on`. Kody źródeł: `market`, `government`.

## Przykład panelu

W [examples/dashboard.json](examples/dashboard.json) jest gotowy przykład natywnego kokpitu HA z cenami, datami i statusem źródeł. Utwórz pusty panel, otwórz jego edytor konfiguracji i wklej zawartość pliku — JSON jest poprawnym formatem YAML. Panel jest opcjonalny i nie jest automatycznie tworzony przez integrację.

## Instalacja ręczna

Skopiuj `custom_components/poland_fuel_prices` do `/config/custom_components/`, zrestartuj HA i dodaj integrację w ustawieniach. Nie uruchamiaj równolegle starego skryptu demonstracyjnego, który wysyłał stałe ceny przez API.

## Ograniczenia

Oba źródła są odczytywane z HTML. Zmiana struktury stron może wymagać aktualizacji parsera. Integracja korzysta z pierwszej strony wiadomości ministerstwa; jeżeli zniknie z niej komunikat obejmujący bieżący dzień, nie będzie przedstawiać historycznej stawki jako aktualnej. Niekompletne dane są odrzucane. Nie są generowane ceny demonstracyjne ani własne prognozy.

## Rozwój i testy

```sh
python -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest tests -q
```

Testy obejmują parsowanie, zakresy dat i weekendów, przejście zapowiedzi na obowiązujący limit, wygaśnięcie limitów oraz obsługę awarii bez zmiany czasu ostatniego sukcesu. Niewielkie pliki HTML są zsyntetyzowanymi przykładami struktury źródeł; nie wymagają dostępu do sieci ani HA.

GitHub Actions uruchamia testy, walidację HACS oraz hassfest. Zmiany i wersje są opisane w [CHANGELOG.md](CHANGELOG.md). Błędy można zgłaszać w [Issues](https://github.com/dominikgar/ha-poland-fuel-prices/issues).

## Licencja

Kod i własne zasoby graficzne: [MIT](LICENSE). Projekt jest niezależny od AutoCentrum, Ministerstwa Energii i HACS. Dane pochodzą ze wskazanych serwisów.
