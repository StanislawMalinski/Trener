"""Dwa obiekty o zawodniku: Zaawansowanie (co potrafi) i Stan (w jakiej jest dziś formie).

Oba są liczone z surowych wpisów przy każdym użyciu, więc poprawka starego pomiaru, poranka albo treningu
od razu działa na dalsze dni. Intensywność ćwiczeń wylicza z nich intensywnosc.py.
"""
import math
from dataclasses import dataclass, field
from datetime import date, timedelta


# --- zaawansowanie ---------------------------------------------------------------------

@dataclass(frozen=True)
class Zaawansowanie:
    """Poziom zawodnika danego dnia: ostatni znany wynik każdego wyznacznika (np. czas na 2000 m)."""
    wartosci: dict[str, float | str] = field(default_factory=dict)
    daty: dict[str, date] = field(default_factory=dict)

    @classmethod
    def z_pomiarow(cls, pomiary, dzien):
        """pomiary: [{data, wyznacznik, wartosc}] w dowolnej kolejności; późniejsze niż dzien są pomijane."""
        znane = sorted((m for m in pomiary if m["data"] <= dzien), key=lambda m: m["data"])
        return cls({m["wyznacznik"]: m["wartosc"] for m in znane}, {m["wyznacznik"]: m["data"] for m in znane})


# --- stan ------------------------------------------------------------------------------

@dataclass(frozen=True)
class Zmeczenie:
    """Obciążenie ostatnich dni na tle tego, do czego zawodnik jest przyzwyczajony."""
    ostre: float       # średnie dzienne obciążenie (RPE × min), głównie z ostatniego tygodnia
    przewlekle: float  # to samo, głównie z ostatnich sześciu tygodni

    @property
    def wynik(self):
        """0–100, gdzie 50 oznacza tyle obciążenia co zwykle, a 100 o połowę więcej lub jeszcze więcej."""
        return min(100, max(0, math.floor(100 * (self.ostre / self.przewlekle - 0.5) + 0.5)))


@dataclass(frozen=True)
class Stan:
    """Forma z porannego wpisu i zmęczenie policzone z historii treningów."""
    dzien: date
    strefa: int | None = None     # gotowosc.ZIELONA / ZOLTA / CZERWONA; None bez porannego wpisu
    gotowosc: int | None = None   # G, 0–100
    ankieta: int | None = None    # W, 0–100
    bol: dict[str, str] = field(default_factory=dict)
    choroba: bool = False
    zmeczenie: Zmeczenie | None = None  # None, gdy historia jest za krótka
    partie: dict[str, Zmeczenie] = field(default_factory=dict)  # to samo dla obciążanych części ciała

    def zmeczenie_dla(self, partie):
        """Najwyższe zmęczenie istotne dla ćwiczenia: (wynik, część ciała albo None dla całości)."""
        wyniki = [(self.zmeczenie.wynik, None)] if self.zmeczenie else []
        wyniki += [(self.partie[c].wynik, c) for c in partie if c in self.partie]
        return max(wyniki, key=lambda w: w[0], default=(None, None))


MIN_PRZEWLEKLE = 10  # RPE × min na dzień; po długiej przerwie jeden lekki trening nie udaje przeciążenia


def _srednia(obciazenia, od, do, tau):
    """Średnia dzienna z dni od–do wstecz, w której dzień sprzed tau dni waży e razy mniej niż dzisiejszy."""
    wagi = {i: math.exp(-i / tau) for i in range(od, do + 1)}
    return sum(w * obciazenia.get(i, 0) for i, w in wagi.items()) / sum(wagi.values())


def policz_zmeczenie(dzien, historia, p):
    """(zmęczenie ogólne, {część ciała: zmęczenie}) albo (None, {}), gdy historia jest krótsza niż zm_min_dni.

    historia: [{data, minuty, rpe, obciazenie}]. Dzisiejszy dzień liczy się dopiero po treningu,
    żeby poranny wynik nie spadał tylko dlatego, że dziś nic jeszcze nie zrobiono.
    """
    dni = [((dzien - h["data"]).days, h) for h in historia if h["data"] <= dzien]
    if not dni or max(i for i, _ in dni) < p["zm_min_dni"]:
        return None, {}
    od, do = (0 if any(i == 0 for i, _ in dni) else 1), max(i for i, _ in dni)

    def licz(wybrane):
        suma = {}
        for i, h in wybrane:
            suma[i] = suma.get(i, 0) + h["minuty"] * h["rpe"]
        return Zmeczenie(_srednia(suma, od, do, p["zm_dni_ostre"]),
                         max(MIN_PRZEWLEKLE, _srednia(suma, od, do, p["zm_dni_przewlekle"])))

    czesci = {c for _, h in dni for c in h["obciazenie"]}
    return licz(dni), {c: licz([(i, h) for i, h in dni if c in h["obciazenie"]]) for c in sorted(czesci)}


def okno_historii(dzien, p):
    """Od kiedy potrzebna jest historia; starsze treningi ważą mniej niż 2% dzisiejszego."""
    return dzien - timedelta(days=4 * p["zm_dni_przewlekle"])


def stan(dzien, ocena, wpis, historia, p):
    """ocena: wynik gotowosc.Ocena.dzien, wpis: poranek; oba mogą być None, gdy nie ma porannego wpisu."""
    ogolne, partie = policz_zmeczenie(dzien, historia, p)
    forma = {} if not ocena else {"strefa": ocena["strefa"], "gotowosc": ocena["G"], "ankieta": ocena["W"],
                                  "bol": wpis["bol"], "choroba": wpis["choroba"]}
    return Stan(dzien, **forma, zmeczenie=ogolne, partie=partie)
