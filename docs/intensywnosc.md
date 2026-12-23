# Poziom, stan i intensywność

Progi, procenty i przypisania celów do ćwiczeń to propozycje startowe. Wartości oznaczone (U) zmienia się na stronie Ustawienia.

## Zaawansowanie (`zawodnik.Zaawansowanie`)

Mówi, co zawodnik potrafi. Przechowuje ostatni znany wynik każdego wyznacznika i jego datę. W bazie (tabela `pomiar`) zostają wszystkie wyniki, więc widać postęp.

| Dyscyplina | Wyznacznik | Skala | Co oznacza 100% |
| --- | --- | --- | --- |
| wspólny | `masa` | liczba | kg |
| ergometr | `test_2k`: czas na 2000 m | `czas` | średnia moc tego testu |
| ergometr | `sprint`: moc z 10–15 s | `liczba` | ta moc |
| wspinaczka | `boulder`: najtrudniejszy boulder (Fontainebleau) | `stopnie` | ten stopień |
| wspinaczka | `droga`: najtrudniejsza droga (skala francuska) | `stopnie` | ten stopień |
| wspinaczka | `zwis`: dodatkowe kg w zwisie 10 s na 20 mm | `z_masa` | masa ciała razem z nimi |

Moc na ergometrze liczy [wzór Concept2](https://www.concept2.com/training/watts-calculator): `W = 2,80 / (sekundy na metr)³`.

Skala trudności względem maksimum:

| | Procenty | Stopnie |
| --- | --- | --- |
| Łatwe | do 70% | 7 lub więcej poniżej |
| Umiarkowane | do 80% | 4–6 poniżej |
| Trudne | do 95% | 2–3 poniżej |
| Na granicy | do 100% | 0–1 poniżej |
| Ponad poziom | powyżej 100% | powyżej |

## Stan (`zawodnik.Stan`)

- **Forma** z porannego wpisu: strefa, gotowość G, wynik ankiety W, ból, choroba. Bez zmian względem skali regeneracji.
- **Zmęczenie** z historii treningów, osobno dla całego ciała i każdej obciążanej partii (np. palców).

Obciążenie treningu to RPE × minuty. Liczymy dwie średnie dzienne, w których starsze dni ważą wykładniczo mniej: ostrą (7 dni, U) i przewlekłą (42 dni, U).

`zmęczenie = 100 × (ostra / przewlekła − 0,5)`, przycięte do 0–100

Wynik 50 to tyle co zwykle, 80 to o 30% więcej, a 100 to co najmniej o 50% więcej. Pojawia się po 14 dniach historii (U). Granica 1,3 pochodzi z badań nad stosunkiem obciążeń, które [same zalecają ostrożność](https://pmc.ncbi.nlm.nih.gov/articles/PMC7047972). Dlatego zmęczenie tylko łagodzi intensywność i nie odwołuje treningu.

## Intensywność (`intensywnosc.py`)

Krok sesji ma cel względem wyznacznika, np. `"cel": {"wg": "test_2k", "od": 75, "do": 80}` albo `"cel": {"wg": "boulder", "od": -2, "do": -1}`. Ustawia się go też w edytorze sesji.

| Funkcja | Co zwraca |
| --- | --- |
| `maksimum` | 100% wyznacznika dla zawodnika |
| `korekta` | o ile dziś zejść z intensywności i dlaczego |
| `cel` | dzisiejszy cel ćwiczenia, np. tempo, waty, kilogramy, stopnie |
| `trudnosc` | jak trudne jest konkretne ćwiczenie, np. boulder 6C |
| `poziomy` | zakresy od łatwego do granicznego |

Korekta to **największa** z obniżek, nie ich suma:

| Powód | Obniżka |
| --- | --- |
| Żółta strefa, sesja jakościowa | wytrzymałość 10%, siła i moc 0% (U); siła i moc tracą objętość, a nie ciężar |
| Czerwona strefa | 10% (U) |
| Zmęczenie powyżej 80 (U), całego ciała albo ćwiczonej partii | rośnie od 0 do 10% (U) przy zmęczeniu 100 |

W stopniach 10% to jeden stopień. Wyższa gotowość nigdy nie podnosi celu ponad plan.

Przykład: 7:30 na 2000 m to 246 W. Próg 75–80% daje 184–197 W. W żółtej strefie ten sam krok to 166–177 W.

## Nowa dyscyplina

W pliku JSON dodaj `wyznaczniki`: `id` (niepowtarzalne w całej aplikacji), `nazwa`, `skala`, `opis`, a do tego `stopnie` (lista od najłatwiejszego), `dystans` (dla `czas`, tylko ergometr Concept2) lub `jednostka` (dla `liczba` i `z_masa`). Poza skalą `stopnie` potrzebne są też `min` i `max` dozwolonego wyniku.
