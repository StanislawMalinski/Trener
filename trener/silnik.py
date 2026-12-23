"""Układanie treningu dnia (dokument „Reguły układania treningu dnia v0.1”).

Czyste funkcje: cały stan wchodzi w argumentach, nic nie jest zapisywane.
"""
import math
from datetime import timedelta

from .bloki import sekundy
from .gotowosc import CZERWONA, ZIELONA, ZOLTA, zaokr
from .katalog import MIEJSCA
from .parametry import dojazd, przejazd


# --- dopasowanie jednej sesji do czasu -------------------------------------------------

def _sufit(x):
    return math.ceil(x - 1e-9)


def _suma(bloki):
    return sum(b["s"] for b in bloki)


def t_pelny(sesja):
    """Pełny czas sesji w minutach."""
    return sum(map(sekundy, sesja["bloki"])) / 60


def dopasuj(sesja, limit, p, wariant="pelny"):
    """Bloki sesji mieszczące się w limicie minut albo None, gdy limit jest poniżej T_min.

    Pętle skracają się o całe serie, kroki o pełne minuty. Liczone w sekundach.
    wariant: pelny, lite (mniej serii) albo polowa (sesja E w czerwonej strefie).
    """
    if wariant == "polowa":
        limit = min(limit, t_pelny(sesja) * p["udzial_e_czerwona"])
    limit *= 60
    lite = wariant == "lite"
    if sesja["typ"] == "Q":
        udzial = p["udzial_min"]
    else:
        # w sesjach E i R długość jest dowolna, byle nie symboliczna
        udzial = min(1, 15 * 60 / sum(sekundy(b) for b in sesja["bloki"] if b["rodzaj"] == "glowna"))
    bloki = []
    for b in sesja["bloki"]:
        n = {"rodzaj": b["rodzaj"], "nazwa": b.get("nazwa") or "Przerwa", "opis": b.get("opis", ""), "serie": b.get("serie"),
             "kroki": b.get("bloki", []), "s": sekundy(b), "przerwa": b["typ"] == "przerwa", "dol": 0, "cel": b.get("cel")}
        n["pelne_s"] = n["s"]
        if n["serie"]:
            n["s_serii"], n["pelne"] = n["s"] // n["serie"], n["serie"]
        if b["rodzaj"] == "glowna" and n["serie"]:
            n["dol"] = _sufit(b["serie"] * udzial)
            if lite:
                n["serie"] = max(n["dol"], zaokr(b["serie"] * p["udzial_lite"]))
                n["s"] = n["serie"] * n["s_serii"]
        elif b["rodzaj"] == "glowna":
            # przerwy i krótkie kroki zostają w całości
            caly = n["przerwa"] or n["s"] < 5 * 60
            n["dol"] = n["s"] if caly else min(n["s"], _sufit(n["s"] * udzial / 60) * 60)
            if lite and not caly:
                n["s"] = max(n["dol"], zaokr(n["s"] * p["udzial_lite"] / 60) * 60)
        elif b["rodzaj"] == "rozgrzewka":
            n["dol"] = b.get("min_s", n["s"])
        n["zalecane"] = b.get("min_s", 0)
        if lite and b.get("lite"):
            n["opis"] += f"{'. ' if n['opis'] else ''}Lite: {b['lite'][0].lower()}{b['lite'][1:]}"
        bloki.append(n)

    def skroc(n, podloga):
        nadmiar = _suma(bloki) - limit
        if nadmiar <= 0 or n["s"] <= podloga:
            return
        if n["serie"]:
            n["serie"] = max(_sufit(podloga / n["s_serii"]), math.floor((n["s"] - nadmiar) / n["s_serii"]))
            n["s"] = n["serie"] * n["s_serii"]
        else:
            n["s"] = max(podloga, math.floor((n["s"] - nadmiar) / 60) * 60)

    for rodzaj, podloga in (("schlodzenie", "zalecane"), ("dodatki", None), ("rozgrzewka", "dol"), ("schlodzenie", None)):
        for n in bloki:
            if n["rodzaj"] == rodzaj:
                skroc(n, n[podloga] if podloga else 0)
    while _suma(bloki) > limit:
        do_ciecia = [n for n in bloki if n["rodzaj"] == "glowna" and n["serie"] and n["serie"] > n["dol"]]
        if not do_ciecia:
            break
        n = max(do_ciecia, key=lambda n: n["serie"] / n["pelne"])
        n["serie"] -= 1
        n["s"] -= n["s_serii"]
    for n in bloki:
        if n["rodzaj"] == "glowna" and not n["serie"]:
            skroc(n, n["dol"])
    if _suma(bloki) > limit:
        return None
    # resztki po skróceniu krótsze niż 3 min nie są osobnym blokiem
    bloki = [n for n in bloki if n["s"] and (n["s"] == n["pelne_s"] or n["s"] >= 180 or n["rodzaj"] in ("rozgrzewka", "glowna"))]
    while bloki and bloki[-1]["przerwa"]:
        bloki.pop()
    return [{**{k: n[k] for k in ("rodzaj", "nazwa", "opis", "serie", "s", "kroki", "przerwa", "cel")},
             "min": n["s"] / 60, "skrocony": n["s"] < n["pelne_s"]} for n in bloki]


# --- wybór sesji -----------------------------------------------------------------------

def _poniedzialek(d):
    return d - timedelta(days=d.weekday())


class _Dzien:
    def __init__(self, dzien, teraz, czas, ocena, wpis, dyscypliny, historia, przypiete, katalog, p):
        self.dzien, self.teraz, self.czas = dzien, teraz, czas
        self.strefa, self.choroba, self.bol = ocena["strefa"], wpis["choroba"], wpis["bol"]
        self.dyscypliny = {d["id"]: d for d in dyscypliny}
        self.katalog, self.p, self.przypiete = katalog, p, przypiete
        self.historia = [h for h in historia if h["data"] <= dzien]
        self.dzis = [h for h in self.historia if h["data"] == dzien]
        self.pozycje, self.powody, self.wskazowki, self.odlozone = [], [], [], []

    # liczniki
    def zrobione(self, dyscyplina, typ):
        pon = _poniedzialek(self.dzien)
        return sum(1 for h in self.historia
                   if h["data"] >= pon and h["dyscyplina"] == dyscyplina and h["typ"] == typ)

    def zostalo(self, dyscyplina, typ):
        return self.dyscypliny[dyscyplina][typ.lower()] - self.zrobione(dyscyplina, typ)

    def ostatnio(self, warunek):
        return max((h["data"] for h in self.historia if warunek(h)), default=None)

    # ograniczenia
    def na_miejscu(self, miejsce):
        return self.czas - 2 * dojazd(self.p, miejsce)

    def ciasno(self, sesja):
        """Powód, dla którego Q nie może być dziś ze względu na inne sesje, albo None."""
        obc = set(sesja["obciazenie"])
        for h in self.historia:
            if h["typ"] != "Q":
                continue
            dni = (self.dzien - h["data"]).days
            if dni == 0:
                if h["dyscyplina"] == sesja["dyscyplina"]:
                    return "dziś była już sesja jakościowa tej dyscypliny"
                if self.teraz - h["koniec"] < timedelta(hours=self.p["dwie_q_odstep_h"]):
                    return f"od poprzedniej sesji jakościowej nie minęło {self.p['dwie_q_odstep_h']} h"
                if sesja["cecha"] in ("sila", "moc") and h["cecha"] not in ("sila", "moc"):
                    return "siła i moc idą przed wytrzymałością"
            if "palce" in obc and "palce" in h["obciazenie"] and dni < self.p["palce_odstep_dni"]:
                return "palce potrzebują 48 h przerwy od ostatniej sesji jakościowej"
            if dni <= 1 and obc & set(h["obciazenie"]):
                return "wczorajsza sesja jakościowa obciążyła te same partie"
        jutro = self.katalog.sesje.get(self.przypiete.get(self.dzien + timedelta(days=1)))
        if jutro and jutro["typ"] == "Q" and obc & set(jutro["obciazenie"]):
            return f"na jutro przypięta jest sesja „{jutro['nazwa']}”, która obciąża te same partie"
        return None

    def boli(self, sesja, tylko_wyrazny=False):
        return [m for m, sila in self.bol.items()
                if m in sesja["bol"] and (sila == "wyrazny" or not tylko_wyrazny)]

    # budowa wyniku
    def dodaj(self, sesja, bloki, wariant, etykieta):
        self.pozycje.append({
            "sesja": sesja["id"], "nazwa": sesja["nazwa"], "dyscyplina": sesja["dyscyplina"],
            "typ": sesja["typ"], "cecha": sesja["cecha"], "miejsce": sesja["miejsce"],
            "miejsce_nazwa": MIEJSCA.get(sesja["miejsce"], sesja["miejsce"].capitalize()),
            "wariant": wariant, "etykieta": etykieta, "rpe": sesja["rpe"], "bloki": bloki,
            "min": _sufit(_suma(bloki) / 60), "stop": self.katalog.dyscypliny[sesja["dyscyplina"]]["stop"] if sesja["typ"] != "R" else None,
        })
        self._trasa()

    def _trasa(self):
        """Dojazdy przy każdej pozycji; suma to czas od wyjścia do powrotu."""
        skad = "dom"
        for i, poz in enumerate(self.pozycje):
            poz["dojazd"] = przejazd(self.p, skad, poz["miejsce"])
            poz["powrot"] = dojazd(self.p, poz["miejsce"]) if i == len(self.pozycje) - 1 else 0
            skad = poz["miejsce"]

    def sprobuj_q(self, sesja):
        """Układa Q. Zwraca True, gdy się udało, albo komunikat, dlaczego nie."""
        if self.boli(sesja):
            return "ból w miejscu, które ta sesja obciąża"
        limit = self.na_miejscu(sesja["miejsce"])
        if limit < self.p["min_na_miejscu"]:
            return "po odjęciu dojazdu zostaje mniej niż " + str(self.p["min_na_miejscu"]) + " min"
        wariant = "lite" if self.strefa == ZOLTA else "pelny"
        etykieta = "Lite" if wariant == "lite" else "Pełna sesja"
        if bloki := dopasuj(sesja, limit, self.p, wariant):
            if wariant == "pelny" and any(b["skrocony"] and b["rodzaj"] == "glowna" for b in bloki):
                etykieta = "Skrócona do czasu"
            elif wariant == "pelny" and _suma(bloki) < t_pelny(sesja) * 60:
                mial, ma = (any(b["rodzaj"] == "dodatki" for b in x) for x in (sesja["bloki"], bloki))
                etykieta = "Bez dodatków" if mial and not ma else "Lekko skrócona"
            self.dodaj(sesja, bloki, wariant, etykieta)
            return True
        for z in self.katalog.lista(sesja["dyscyplina"], "Q", sesja["cecha"], zamiennik=True):
            if z["miejsce"] == sesja["miejsce"] and not self.boli(z) and (bloki := dopasuj(z, limit, self.p, wariant)):
                self.powody.append(f"Na „{sesja['nazwa']}” jest za mało czasu, więc wchodzi krótki zamiennik tej samej cechy.")
                self.dodaj(z, bloki, wariant, "Zamiennik, lite" if wariant == "lite" else "Zamiennik")
                return True
        return "czasu jest mniej niż minimum tej sesji i nie ma dla niej krótkiego zamiennika"

    def sprobuj_e(self, dyscypliny, wymagaj_puli=True, limit_dla=None):
        """Najlepsza sesja E z podanych dyscyplin."""
        limit_dla = limit_dla or (lambda s: self.na_miejscu(s["miejsce"]))
        kandydaci = []
        for d in dyscypliny:
            zostalo = self.zostalo(d, "E")
            if wymagaj_puli and zostalo <= 0:
                continue
            for i, s in enumerate(self.katalog.lista(d, "E")):
                limit = limit_dla(s)
                if limit < self.p["min_na_miejscu"] or self.boli(s, tylko_wyrazny=True):
                    continue
                kiedy = self.ostatnio(lambda h: h["sesja"] == s["id"])
                kandydaci.append(((self.strefa == CZERWONA and not s["na_czerwona"],
                                   limit < 0.6 * t_pelny(s), -zostalo,
                                   kiedy.toordinal() if kiedy else 0, i), s, limit))
        for _, s, limit in sorted(kandydaci, key=lambda k: k[0]):
            wariant = "polowa" if self.strefa == CZERWONA else "pelny"
            if bloki := dopasuj(s, limit, self.p, wariant):
                self.dodaj(s, bloki, wariant, "Połowa objętości" if wariant == "polowa" else "Łatwa")
                return True
        return False

    def sprobuj_r(self, wymagaj_puli):
        kolejnosc = sorted(self.dyscypliny, key=lambda d: -self.zostalo(d, "R"))
        for d in kolejnosc:
            if wymagaj_puli and self.zostalo(d, "R") <= 0:
                continue
            for s in self.katalog.lista(d, "R"):
                if not self.boli(s, tylko_wyrazny=True) and (bloki := dopasuj(s, self.czas, self.p)):
                    self.dodaj(s, bloki, "pelny", "Regeneracja")
                    return True
        return False

    def odloz(self, sesja, dlaczego):
        self.odlozone.append(sesja["id"])
        self.powody.append(f"„{sesja['nazwa']}” czeka w kolejce: {dlaczego}.")

    # główny przebieg
    def uloz(self):
        if self.choroba:
            self.powody.append("Choroba: dziś wolne. Kolejka sesji jakościowych poczeka.")
            return
        if self._przypieta():
            return
        q = self._kandydaci_q()
        if self.strefa == CZERWONA:
            self._czerwona(q)
            return
        for s in q:
            if self.strefa == ZOLTA and s["cecha"] == "wytrzymalosc_silowa":
                self.odloz(s, "w żółtej strefie wytrzymałość siłową zastępuje łatwa sesja tej samej dyscypliny")
                if self.sprobuj_e([s["dyscyplina"]], wymagaj_puli=False):
                    return
                break
            wynik = self.sprobuj_q(s)
            if wynik is True:
                self._po_q()
                return
            self.odloz(s, wynik)
        self._latwy_dzien()

    def _przypieta(self):
        s = self.katalog.sesje.get(self.przypiete.get(self.dzien))
        if not s or any(h["sesja"] == s["id"] for h in self.dzis):
            return False
        self.powody.append(f"Na dziś przypięta jest sesja „{s['nazwa']}”, więc ma pierwszeństwo.")
        if s["typ"] == "Q":
            if self.strefa == CZERWONA:
                wynik = "strefa jest czerwona"
            elif self.strefa == ZOLTA and s["cecha"] == "wytrzymalosc_silowa":
                wynik = "strefa jest żółta, a wytrzymałość siłowa wymaga zielonej"
            else:
                ciasno = self.ciasno(s)
                wynik = self.sprobuj_q(s)
                if wynik is True and ciasno:
                    self.wskazowki.append(f"Uwaga: {ciasno}. Sesja zostaje, bo jest przypięta.")
        else:
            limit = self.na_miejscu(s["miejsce"])
            polowa = self.strefa == CZERWONA and s["typ"] == "E"
            wynik = "za mało czasu albo ból w obciążanym miejscu"
            wystarczy = s["miejsce"] == "dom" or limit >= self.p["min_na_miejscu"]
            if wystarczy and not self.boli(s, True) and (bl := dopasuj(s, limit, self.p, "polowa" if polowa else "pelny")):
                self.dodaj(s, bl, "polowa" if polowa else "pelny", "Połowa objętości" if polowa else "Przypięta")
                wynik = True
        if wynik is True:
            return True
        self.powody.append(f"Przypiętej sesji nie da się dziś zrobić: {wynik}.")
        return False

    def _kandydaci_q(self):
        """Pierwsze Q z kolejek, od dyscypliny z największą zaległością w tym tygodniu."""
        wynik = []
        for d, dane in self.dyscypliny.items():
            s = self.katalog.sesje.get(dane["glowa"])
            if not s:
                continue
            zaleglosc = self.zostalo(d, "Q")
            if zaleglosc <= 0:
                self.powody.append(f"{self.katalog.dyscypliny[d]['nazwa']}: tygodniowa liczba sesji jakościowych jest już zrobiona.")
                continue
            if ciasno := self.ciasno(s):
                self.powody.append(f"{self.katalog.dyscypliny[d]['nazwa']}: dziś bez sesji jakościowej, bo {ciasno}.")
                continue
            kiedy = self.ostatnio(lambda h: h["dyscyplina"] == d and h["typ"] == "Q")
            wynik.append(((-zaleglosc, kiedy.toordinal() if kiedy else 0), s))
        return [s for _, s in sorted(wynik, key=lambda k: k[0])]

    def _czerwona(self, q):
        if q:
            self.odloz(q[0], "w czerwonej strefie nie ma sesji jakościowych")
        inne = [d for d in self.dyscypliny if d not in {h["dyscyplina"] for h in self.dzis}]
        if not (q and q[0]["cecha"] == "wytrzymalosc_silowa") and self.sprobuj_e(inne, wymagaj_puli=False):
            self.wskazowki.append("Dzień wolny też będzie dobrym wyborem.")
            return
        if not self.dzis and self.sprobuj_r(False):
            self.wskazowki.append("Możesz też wziąć dzień wolny.")

    def _po_q(self):
        """W zielonej strefie pozostały czas może wypełnić łatwa sesja drugiej dyscypliny."""
        if self.strefa != ZIELONA:
            return
        q = self.pozycje[0]
        zajete = q["dojazd"] + q["min"]
        inne = [d for d in self.dyscypliny
                if d != q["dyscyplina"] and d not in {h["dyscyplina"] for h in self.dzis}]
        limit = lambda s: self.czas - zajete - przejazd(self.p, q["miejsce"], s["miejsce"]) - dojazd(self.p, s["miejsce"])
        if self.sprobuj_e(inne, limit_dla=limit):
            return
        wolne = self.na_miejscu(q["miejsce"]) - q["min"]
        if wolne >= self.p["nadwyzka_min"] and "Zamiennik" not in q["etykieta"]:
            ile = int(min(wolne, self.p["nadwyzka_max"]))
            self.wskazowki.append(f"Zostaje zapas czasu. Jeśli chcesz, dodaj na miejscu do {ile} min łatwej pracy.")

    def _latwy_dzien(self):
        inne = [d for d in self.dyscypliny if d not in {h["dyscyplina"] for h in self.dzis}]
        if self.sprobuj_e(inne):
            return
        if self.dzis:
            return
        # brak czasu na wyjazd: R w domu zawsze jest sensowne, przy pełnej puli lepszy jest odpoczynek
        pula_e = any(self.zostalo(d, "E") > 0 for d in self.dyscypliny)
        if self.sprobuj_r(wymagaj_puli=not (pula_e or self.odlozone)):
            if pula_e or self.odlozone:
                self.wskazowki.append("Możesz też wziąć dzień wolny.")
        elif not pula_e:
            self.powody.append("Pula łatwych sesji na ten tydzień jest zrobiona.")


def uloz(dzien, teraz, czas, ocena, wpis, dyscypliny, historia, przypiete, katalog, p):
    """Trening na dany dzień.

    dyscypliny: [{id, q, e, r, glowa}], gdzie q/e/r to pula tygodnia, a glowa to pierwsza Q w kolejce.
    historia: [{data, koniec, sesja, dyscyplina, typ, cecha, obciazenie}].
    przypiete: {data: id sesji}.
    """
    d = _Dzien(dzien, teraz, czas, ocena, wpis, dyscypliny, historia, przypiete, katalog, p)
    d.uloz()
    return {
        "strefa": ocena["kod"], "czas": czas, "pozycje": d.pozycje, "powody": d.powody,
        "wskazowki": d.wskazowki, "odlozone": d.odlozone,
        "razem": sum(x["dojazd"] + x["min"] + x["powrot"] for x in d.pozycje),
    }
