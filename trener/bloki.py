"""Bloki: sekwencje i pętle, z których składa się treść sesji i układ makrocyklu.

Blok to słownik z polem „typ”. Pętla ma „serie” (liczbę powtórzeń) i „bloki” (sekwencję w środku),
więc pętle można dowolnie zagnieżdżać.

Treść sesji:      krok {nazwa, opis, s, cel?: {wg, od, do}} | przerwa {s} | petla
Układ makrocyklu: mezo {nazwa, cecha, tygodnie, q, e, r, bloki: kolejka} | petla
Kolejka mezo:     sesja {sesja: id} | petla

Pole „k” to stały klucz bloku. Dzięki niemu przestawienie bloku nie gubi postępu mezocyklu.
"""
import secrets

RODZAJE = {"rozgrzewka": "Rozgrzewka", "glowna": "Część główna", "dodatki": "Dodatki", "schlodzenie": "Schłodzenie"}
MAX_GLEBOKOSC = 5
MAX_BLOKOW = 300


class Blad(ValueError):
    """Błąd danych od użytkownika, z komunikatem do pokazania i opcjonalnie kluczem bloku."""

    def __init__(self, komunikat, klucz=None):
        super().__init__(komunikat)
        self.klucz = klucz


# --- wspólne ---------------------------------------------------------------------------

def nowy_klucz():
    return secrets.token_hex(5)


def rozwin(bloki):
    """Bloki po rozwinięciu pętli, w kolejności wykonania."""
    for b in bloki:
        if b["typ"] == "petla":
            for _ in range(b["serie"]):
                yield from rozwin(b["bloki"])
        else:
            yield b


def ile(bloki):
    """Liczba bloków po rozwinięciu, policzona bez rozwijania."""
    return sum(b["serie"] * ile(b["bloki"]) if b["typ"] == "petla" else 1 for b in bloki)


def sekundy(b):
    return b["serie"] * sum(map(sekundy, b["bloki"])) if b["typ"] == "petla" else b["s"]


def liczba(b, pole, opis, dol, gora):
    v = b.get(pole)
    if type(v) is not int or not dol <= v <= gora:
        raise Blad(f"„{opis}”: podaj liczbę całkowitą od {dol} do {gora}.", b.get("k"))
    return v


def tekst(b, pole, limit):
    return str(b.get(pole) or "").strip()[:limit]


class _Czytnik:
    """Sprawdza drzewo z edytora i przepisuje tylko znane pola."""

    def __init__(self, typy, max_serii):
        self.typy, self.max_serii, self.klucze = typy, max_serii, set()

    def lista(self, bloki, glebokosc=0):
        if not isinstance(bloki, list) or not all(isinstance(b, dict) for b in bloki):
            raise Blad("Układ bloków jest uszkodzony. Odśwież stronę i spróbuj ponownie.")
        if glebokosc > MAX_GLEBOKOSC:
            raise Blad(f"Pętle można zagnieżdżać najwyżej {MAX_GLEBOKOSC} razy.")
        return [self.blok(b, glebokosc) for b in bloki]

    def blok(self, b, glebokosc):
        k = b.get("k")
        if not isinstance(k, str) or not 0 < len(k) <= 40 or "#" in k or k in self.klucze:
            k = nowy_klucz()
        self.klucze.add(k)
        if len(self.klucze) > MAX_BLOKOW:
            raise Blad(f"Można użyć najwyżej {MAX_BLOKOW} bloków.")
        if b.get("typ") == "petla":
            n = {"typ": "petla", "serie": liczba(b, "serie", "Powtórzenia pętli", 1, self.max_serii),
                 "bloki": self.lista(b.get("bloki"), glebokosc + 1)}
            if not n["bloki"]:
                raise Blad("Ta pętla jest pusta. Dodaj do niej blok albo ją usuń.", b.get("k"))
        elif b.get("typ") in self.typy:
            n = {"typ": b["typ"], **self.typy[b["typ"]](b)}
        else:
            raise Blad("Tego bloku nie można tu użyć.", b.get("k"))
        return {"k": k, **n}


# --- treść sesji -----------------------------------------------------------------------

def _krok(b, cele):
    nazwa = tekst(b, "nazwa", 80)
    if not nazwa:
        raise Blad("Nazwij ten krok.", b.get("k"))
    n = {"nazwa": nazwa, "opis": tekst(b, "opis", 300), "s": liczba(b, "s", "Czas w sekundach", 1, 4 * 3600)}
    if c := b.get("cel"):
        if not isinstance(c, dict) or c.get("wg") not in cele:
            raise Blad("Wybierz z listy, względem czego liczyć intensywność.", b.get("k"))
        c = {**c, "k": b.get("k")}
        od, do = (liczba(c, p, f"Intensywność {p}", *cele[c["wg"]]) for p in ("od", "do"))
        if od > do:
            raise Blad("Intensywność „od” nie może być większa niż „do”.", b.get("k"))
        n["cel"] = {"wg": c["wg"], "od": od, "do": do}
    return n


def _przerwa(b):
    return {"s": liczba(b, "s", "Czas przerwy w sekundach", 1, 3600)}


def tresc(bloki, cele=None):
    """Sprawdzona treść sesji. Pola dotyczące skracania mają tylko bloki najwyższego poziomu.

    cele: {id wyznacznika: (najmniej, najwięcej)}, według których krok może podawać intensywność.
    """
    wynik = _Czytnik({"krok": lambda b: _krok(b, cele or {}), "przerwa": _przerwa}, 100).lista(bloki)
    rodzaj = "glowna"
    for b, n in zip(bloki, wynik):
        if n["typ"] == "przerwa":
            n["rodzaj"] = rodzaj  # przerwa należy do części, która jest przed nią
            continue
        rodzaj = n["rodzaj"] = b.get("rodzaj") or "glowna"
        if rodzaj not in RODZAJE:
            raise Blad("Wybierz część treningu z listy.", b.get("k"))
        if n["typ"] == "petla":
            n["nazwa"], n["opis"] = tekst(b, "nazwa", 80) or RODZAJE[rodzaj], tekst(b, "opis", 300)
            if lite := tekst(b, "lite", 300):
                n["lite"] = lite
        elif rodzaj in ("rozgrzewka", "schlodzenie") and b.get("min_s") is not None:
            n["min_s"] = min(liczba(b, "min_s", "Najkrótszy czas w sekundach", 0, 4 * 3600), n["s"])
    if not any(n["rodzaj"] == "glowna" and n["typ"] != "przerwa" for n in wynik):
        raise Blad("Sesja potrzebuje co najmniej jednego bloku w części głównej.")
    if sum(map(sekundy, wynik)) > 8 * 3600:
        raise Blad("Sesja może trwać najwyżej 8 godzin.")
    return wynik


def z_pliku(b, gora=True):
    """Blok z pliku dyscypliny (czas w „min” albo „s”, pętla to „serie” i „kroki”) w postaci edytora."""
    if "przerwa" in b or "przerwa_s" in b:
        return {"typ": "przerwa", "s": round(b["przerwa_s"] if "przerwa_s" in b else b["przerwa"] * 60)}
    n = {"nazwa": b.get("nazwa", ""), "opis": b.get("opis", "")}
    if "serie" in b:
        # bez „kroki” seria jest jednym krokiem o długości „min_serii”
        kroki = b.get("kroki") or [{"nazwa": n["nazwa"], "min": b["min_serii"]}]
        n = {"typ": "petla", **n, "serie": b["serie"], "bloki": [z_pliku(x, False) for x in kroki]}
    else:
        n = {"typ": "krok", **n, "s": round(b["s"] if "s" in b else b["min"] * 60)}
        if "cel" in b:
            n["cel"] = b["cel"]
    if gora:
        n["rodzaj"] = b["rodzaj"]
        if "lite" in b:
            n["lite"] = b["lite"]
        if "min_min" in b or "zalecane" in b:
            n["min_s"] = round(b.get("min_min", b.get("zalecane")) * 60)
    return n


# --- układ makrocyklu ------------------------------------------------------------------

def uklad(bloki, cechy, sesje):
    """Sprawdzony układ makrocyklu. sesje: {id: sesja} dozwolone w kolejkach tej dyscypliny."""
    def sesja(b):
        if b.get("sesja") not in sesje:
            raise Blad("Wybierz sesję z listy.", b.get("k"))
        return {"sesja": b["sesja"]}

    def mezo(b):
        if b.get("cecha") not in cechy:
            raise Blad("Wybierz akcent mezocyklu z listy.", b.get("k"))
        n = {"nazwa": tekst(b, "nazwa", 80) or cechy[b["cecha"]], "cecha": b["cecha"],
             "tygodnie": liczba(b, "tygodnie", "Tygodnie", 1, 26),
             **{p: liczba(b, p, f"Sesje {o} w tygodniu", 0, 14)
                for p, o in (("q", "jakościowe"), ("e", "łatwe"), ("r", "regeneracyjne"))}}
        n["bloki"] = kolejka.lista(b.get("bloki") or [])
        if not n["bloki"]:
            n["bloki"] = [{"k": nowy_klucz(), "typ": "sesja", "sesja": i} for i, s in sesje.items() if s["cecha"] == b["cecha"]]
        if not n["bloki"]:
            raise Blad("Katalog tej dyscypliny nie ma sesji jakościowych z tym akcentem. Dodaj sesję do kolejki.", b.get("k"))
        if ile(n["bloki"]) > 100:
            raise Blad("Kolejka po rozwinięciu pętli może mieć najwyżej 100 sesji.", b.get("k"))
        return n

    kolejka = _Czytnik({"sesja": sesja}, 20)
    wynik = _Czytnik({"mezo": mezo}, 20).lista(bloki)
    if ile(wynik) > 100:
        raise Blad("Makrocykl po rozwinięciu pętli może mieć najwyżej 100 mezocykli.")
    if sum(m["tygodnie"] for m in rozwin(wynik)) > 208:
        raise Blad("Makrocykl może trwać najwyżej 4 lata.")
    return wynik
