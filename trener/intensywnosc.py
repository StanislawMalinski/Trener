"""Intensywność ćwiczeń: łączy Zaawansowanie i Stan (zawodnik.py) z celem zapisanym w kroku sesji.

Krok sesji mówi, jak ciężko ma być względem maksimum, np. {"wg": "test_2k", "od": 75, "do": 80}.
Wyznacznik („test_2k”) opisuje plik dyscypliny. Jego skala mówi, co znaczą liczby od i do:

  czas       wynik to czas na dystansie „dystans” m na ergometrze, cel w % mocy z tego testu
  liczba     wynik to liczba w jednostce „jednostka”, cel w % tej liczby
  z_masa     wynik to dodatkowe kilogramy, cel w % masy ciała razem z nimi
  stopnie    wynik to pozycja z listy „stopnie”, cel w stopniach względem maksimum (−2 = dwa poniżej)

Wszystkie funkcje są czyste. Procenty i progi trudności to propozycje do sprawdzenia w praktyce.
"""
import re
from dataclasses import dataclass

from .bloki import Blad
from .gotowosc import CZERWONA, ZOLTA, zaokr
from .katalog import CZESCI_CIALA, MASA

TRUDNOSCI = ["Łatwe", "Umiarkowane", "Trudne", "Na granicy", "Ponad poziom"]
# górna granica (włącznie) każdej trudności poza ostatnią
PROGI_PROCENT = [70, 80, 95, 100]
PROGI_STOPNIE = [-7, -4, -2, 0]


def _pl(x, miejsca=1):
    return f"{round(x, miejsca):g}".replace(".", ",").replace("-", "−")


def _tempo(s):
    dziesiate = round(s * 10)
    return f"{dziesiate // 600}:{dziesiate % 600 // 10:02d},{dziesiate % 10}"


# --- wyniki wpisywane przez użytkownika ------------------------------------------------

def odczytaj(w, tekst):
    """Wynik z formularza: czas „7:32,4” w sekundach, liczba albo stopień z listy."""
    tekst = str(tekst).strip().replace(",", ".").replace("−", "-")
    if w["skala"] == "stopnie":
        if tekst not in w["stopnie"]:
            raise Blad(f"„{w['nazwa']}”: wybierz stopień z listy.")
        return tekst
    if w["skala"] == "czas":
        m = re.fullmatch(r"(\d{1,3}):([0-5]\d(?:\.\d+)?)", tekst, re.ASCII)
        if not m:
            raise Blad(f"„{w['nazwa']}”: podaj czas jako minuty:sekundy, np. 7:45,0.")
        v = int(m[1]) * 60 + float(m[2])
    else:
        if not re.fullmatch(r"[+-]?\d{1,6}(\.\d+)?", tekst, re.ASCII):
            raise Blad(f"„{w['nazwa']}”: podaj liczbę.")
        v = float(tekst)
    if not w["min"] <= v <= w["max"]:
        raise Blad(f"„{w['nazwa']}”: podaj wynik od {napisz(w, w['min'])} do {napisz(w, w['max'])}.")
    return v


def napisz(w, v):
    if w["skala"] == "stopnie":
        return v
    if w["skala"] == "czas":
        return _tempo(v)
    return f"{'+' if w['skala'] == 'z_masa' and v > 0 else ''}{_pl(v)} {w['jednostka']}"


# --- skala wyznacznika -----------------------------------------------------------------

def moc_z_czasu(s, dystans):
    """Średnia moc w watach na ergometrze Concept2: 2,80 / (sekundy na metr)³."""
    return 2.80 / (s / dystans) ** 3


def czas_500(waty):
    """Tempo na 500 m w sekundach."""
    return 500 * (2.80 / waty) ** (1 / 3)


def maksimum(w, z):
    """100% wyznacznika: waty, kilogramy razem z masą ciała albo numer stopnia. None, gdy brakuje wyniku."""
    v = z.wartosci.get(w["id"])
    if v is None:
        return None
    if w["skala"] == "stopnie":
        return w["stopnie"].index(v) if v in w["stopnie"] else None
    if w["skala"] == "czas":
        return moc_z_czasu(v, w["dystans"])
    if w["skala"] == "z_masa":
        masa = z.wartosci.get(MASA)
        return masa + v if masa and masa + v > 0 else None
    return v


def _bezwzglednie(w, z, wzgledna):
    """Wartość odpowiadająca intensywności względnej (% albo stopnie od maksimum)."""
    maks = maksimum(w, z)
    if w["skala"] == "stopnie":
        return min(len(w["stopnie"]) - 1, max(0, maks + wzgledna))
    return maks * wzgledna / 100


def _zakres(w, z, od, do):
    """Zakres intensywności względnej słowami, które da się zastosować na treningu."""
    a, b = _bezwzglednie(w, z, od), _bezwzglednie(w, z, do)
    if w["skala"] == "stopnie":
        a, b = w["stopnie"][a], w["stopnie"][b]
        return a if a == b else f"{a} do {b}"
    if w["skala"] == "czas":
        waty = f"{zaokr(a)}–{zaokr(b)} W" if a != b else f"{zaokr(a)} W"
        tempo = f"{_tempo(czas_500(a))}–{_tempo(czas_500(b))}" if a != b else _tempo(czas_500(a))
        return f"{tempo} na 500 m ({waty})"
    if w["skala"] == "z_masa":
        a, b = (zaokr(x - z.wartosci[MASA]) for x in (a, b))
        if b <= 0:
            return f"odciążenie {-a}–{-b} kg" if a != b else (f"odciążenie {-a} kg" if a else "bez obciążenia")
        a, b = (f"{x:+d}".replace("-", "−") if x else "0" for x in (a, b))
        return f"{a} do {b} kg" if a != b else f"{a} kg"
    return f"{zaokr(a)}–{zaokr(b)} {w['jednostka']}" if a != b else f"{zaokr(a)} {w['jednostka']}"


# --- wpływ dzisiejszego stanu ----------------------------------------------------------

@dataclass(frozen=True)
class Korekta:
    procent: float = 0  # o ile obniżyć intensywność
    powod: str = ""

    @property
    def stopnie(self):
        """Ta sama obniżka w stopniach trudności: około 10% na stopień."""
        return zaokr(self.procent / 10)

    def opis(self, skale):
        """O ile lżejsze są cele podane w tych skalach, np. „o 10% i o 1 stopień”; pusty, gdy nic się nie zmienia."""
        czesci = [f"o {_pl(self.procent)}%"] if self.procent and set(skale) - {"stopnie"} else []
        if self.stopnie and "stopnie" in skale:
            czesci.append(f"o {self.stopnie} {'stopień' if self.stopnie == 1 else 'stopnie'}")
        return " i ".join(czesci)


def korekta(sesja, stan, p):
    """O ile dziś obniżyć intensywność sesji {typ, cecha, obciazenie}. Liczy się największa obniżka, nie suma.

    W żółtej strefie siła i moc zachowują intensywność, bo silnik skraca im objętość.
    """
    mozliwe = [Korekta()]
    if stan.strefa == CZERWONA:
        mozliwe.append(Korekta(p["int_czerwona"], "czerwona strefa"))
    elif stan.strefa == ZOLTA and sesja["typ"] == "Q":
        mozliwe.append(Korekta(p.get(f"int_zolta_{sesja['cecha']}", 0), "żółta strefa"))
    wynik, czesc = stan.zmeczenie_dla(sesja["obciazenie"])
    prog = p["int_zm_prog"]
    if wynik is not None and wynik > prog:
        gdzie = f" ({CZESCI_CIALA[czesc].lower()})" if czesc in CZESCI_CIALA else ""
        mozliwe.append(Korekta(round(p["int_zm_max"] * (wynik - prog) / (100 - prog), 1), f"zmęczenie {wynik} na 100{gdzie}"))
    return max(mozliwe, key=lambda k: k.procent)


def _po_korekcie(w, wzgledna, k):
    return wzgledna - k.stopnie if w["skala"] == "stopnie" else wzgledna * (1 - k.procent / 100)


# --- wyniki ----------------------------------------------------------------------------

def cel(krok_cel, wyznaczniki, z, k=Korekta()):
    """Dzisiejszy cel kroku słowami, np. „2:03,1–2:00,5 na 500 m (188–200 W)”.

    None, gdy krok nie ma celu albo brakuje wyniku, od którego cel zależy.
    """
    w = wyznaczniki.get(krok_cel["wg"]) if krok_cel else None
    if not w or maksimum(w, z) is None:
        return None
    return _zakres(w, z, _po_korekcie(w, krok_cel["od"], k), _po_korekcie(w, krok_cel["do"], k))


def brakuje(krok_cel, wyznaczniki, z):
    """Id wyników, bez których nie da się policzyć celu kroku."""
    w = wyznaczniki.get(krok_cel["wg"]) if krok_cel else None
    if not w:
        return []
    potrzebne = [w["id"]] + ([MASA] if w["skala"] == "z_masa" else [])
    return [i for i in potrzebne if i not in z.wartosci]


def trudnosc(w, wartosc, z, k=Korekta()):
    """Jak trudne jest dla zawodnika coś konkretnego: (nazwa z TRUDNOSCI, % albo stopnie względem maksimum).

    wartosc jest w tej samej postaci co wynik wyznacznika: stopień drogi, czas na dystansie testu, kilogramy.
    Z korektą maksimum jest dzisiejsze, czyli to samo ćwiczenie może być dziś o poziom trudniejsze.
    """
    maks = maksimum(w, z)
    if maks is None:
        return None
    proba = maksimum(w, type(z)({**z.wartosci, w["id"]: wartosc}))
    if w["skala"] == "stopnie":
        wzgledna, progi = proba - (maks - k.stopnie), PROGI_STOPNIE
    else:
        wzgledna, progi = 100 * proba / (maks * (1 - k.procent / 100)), PROGI_PROCENT
    return TRUDNOSCI[sum(round(wzgledna, 6) > g for g in progi)], wzgledna


def poziomy(w, z, k=Korekta()):
    """Co jest dla zawodnika łatwe, a co trudne: [(nazwa trudności, zakres słowami)]."""
    maks = maksimum(w, z)
    if maks is None:
        return []
    if w["skala"] != "stopnie":
        dol = [50, *PROGI_PROCENT]
        return [(n, _zakres(w, z, _po_korekcie(w, a, k), _po_korekcie(w, b, k))) for n, a, b in zip(TRUDNOSCI, dol, dol[1:])]
    wynik, poprz = [], None
    for n, prog in zip(TRUDNOSCI, PROGI_STOPNIE):
        do = maks - k.stopnie + prog
        if do >= 0:
            od = 0 if poprz is None else max(0, poprz + 1)
            wynik.append((n, f"do {w['stopnie'][do]}" if od == 0 else _zakres(w, z, od - maks, do - maks)))
        poprz = do
    return wynik
