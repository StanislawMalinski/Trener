"""Ocena gotowości: strefa z HRV, ankieta W, wynik G (dokument „Skala oceny regeneracji v0.1”)."""
import math
from datetime import timedelta
from statistics import mean, stdev

ZIELONA, ZOLTA, CZERWONA = 0, 1, 2
STREFY = ["zielona", "zolta", "czerwona"]
NAZWY = ["Zielona", "Żółta", "Czerwona"]
PRZEDZIALY = [(60, 100), (40, 59), (0, 39)]
PYTANIA = ("sen", "miesnie", "energia", "stres")
MIN_SIGMA = 0.02  # chroni przed dzieleniem przez prawie zero przy bardzo równych pomiarach


def zaokr(x):
    return math.floor(x + 0.5)


def wynik_ankiety(wpis, p):
    wagi = [p[f"waga_{k}"] for k in PYTANIA]
    suma = sum(wagi) or 1
    return round(100 * sum(w * (wpis[k] - 1) / 4 for w, k in zip(wagi, PYTANIA)) / suma, 6)


class Ocena:
    """Liczy gotowość z surowych wpisów, więc poprawka starego wpisu od razu działa na kolejne dni."""

    def __init__(self, wpisy, p):
        """wpisy: {date: {rmssd|None, sen, miesnie, energia, stres, bol: {miejsce: nasilenie}, choroba}}"""
        self.wpisy, self.p, self._pamiec = wpisy, p, {}
        self._ln = {d: math.log(w["rmssd"]) for d, w in wpisy.items() if w["rmssd"]}

    def hrv(self, dzien):
        """Strefa z samego HRV albo None, gdy brak pomiaru lub normy."""
        p = self.p
        okno = [v for d, v in self._ln.items() if dzien - timedelta(days=p["hrv_norma_dni"]) <= d < dzien]
        w = {"pomiary": len(okno), "strefa": None, "z": None}
        if len(okno) < p["hrv_min_pomiarow"]:
            return w
        mi, sigma = mean(okno), max(stdev(okno), MIN_SIGMA)
        w.update(mi=mi, sigma=sigma)
        if dzien not in self._ln:
            return w
        z = (self._ln[dzien] - mi) / sigma
        tydzien = [v for d, v in self._ln.items() if dzien - timedelta(days=7) < d <= dzien]
        w["trend_nisko"] = len(tydzien) >= 3 and mean(tydzien) < mi - p["hrv_pasmo_trendu"] * sigma
        w["z"] = z
        if z < p["hrv_prog_czerwona"]:
            w["strefa"] = CZERWONA
        elif z < p["hrv_prog_zolta"] or w["trend_nisko"]:
            w["strefa"] = ZOLTA
        else:
            w["strefa"] = ZIELONA
        return w

    def _trzy_dni(self, dzien, warunek):
        return all(warunek(dzien - timedelta(days=i)) for i in range(3))

    def dzien(self, dzien):
        if dzien not in self._pamiec:
            self._pamiec[dzien] = self._licz(dzien)
        return self._pamiec[dzien]

    def _licz(self, dzien):
        p, wpis = self.p, self.wpisy[dzien]
        h = self.hrv(dzien)
        W = wynik_ankiety(wpis, p)
        powody, ostrzezenia = [], []
        kalibracja = h["pomiary"] < p["hrv_min_pomiarow"]

        if kalibracja:
            baza = ZIELONA if W >= p["w_kalibracja_zielona"] else ZOLTA if W >= p["w_minus_1"] else CZERWONA
            powody.append(f"Kalibracja: {h['pomiary']} z {p['hrv_min_pomiarow']} pomiarów HRV potrzebnych do normy. "
                          f"Strefa wynika z ankiety (W = {zaokr(W)}).")
        elif h["strefa"] is None:
            wczoraj = dzien - timedelta(days=1)
            baza = max(ZOLTA, self.dzien(wczoraj)["strefa"]) if wczoraj in self.wpisy else ZOLTA
            powody.append("Brak dzisiejszego HRV, więc strefa jest jak wczoraj, ale nie lepsza niż żółta.")
        else:
            baza, z = h["strefa"], h["z"]
            powody.append(f"HRV: z = {z:+.1f}".replace(".", ",").replace("-", "−") + f" względem Twojej normy, strefa {NAZWY[baza].lower()}.")
            if h["trend_nisko"] and z >= p["hrv_prog_zolta"]:
                powody.append("Średnia HRV z 7 dni jest poniżej normy, dlatego strefa jest żółta.")
            if z > p["hrv_wysokie_z"]:
                ostrzezenia.append("HRV jest wyraźnie powyżej normy. Po kilku ciężkich dniach to może być sygnał przemęczenia, a nie lepszej formy.")

        obnizka = 0
        if not kalibracja and W < p["w_minus_1"]:
            obnizka = 2 if W < p["w_minus_2"] else 1
            powody.append(f"Wynik ankiety W = {zaokr(W)} obniża strefę.")
        if any(wpis[k] == 1 for k in PYTANIA[:3]):
            obnizka = max(obnizka, 1)
            powody.append("Jedna z odpowiedzi (sen, mięśnie lub energia) ma najniższą ocenę, co obniża strefę.")
        if "wyrazny" in wpis["bol"].values():
            obnizka = max(obnizka, 1)
            powody.append("Wyraźny ból obniża strefę.")
        strefa = min(CZERWONA, baza + obnizka)

        lzejszy = False
        if self._trzy_dni(dzien, lambda d: d in self._ln and self.hrv(d)["strefa"] in (ZOLTA, CZERWONA)):
            strefa, lzejszy = CZERWONA, True
            powody.append("To trzeci dzień z rzędu z obniżonym HRV, więc strefa jest czerwona.")
        elif self._trzy_dni(dzien, lambda d: d in self.wpisy and wynik_ankiety(self.wpisy[d], p) < p["w_minus_1"]):
            strefa, lzejszy = CZERWONA, True
            powody.append("To trzeci dzień z rzędu ze słabym wynikiem ankiety, więc strefa jest czerwona.")
        if wpis["choroba"]:
            strefa = CZERWONA
            powody.append("Choroba oznacza czerwoną strefę niezależnie od reszty.")
        if lzejszy:
            ostrzezenia.append("Rozważ lżejszy tydzień. Plan się sam nie zmieni, decyzja należy do Ciebie.")

        surowe = W if h["z"] is None else 0.6 * min(100, max(0, 70 + 20 * h["z"])) + 0.4 * W
        dol, gora = PRZEDZIALY[strefa]
        return {"strefa": strefa, "kod": STREFY[strefa], "nazwa": NAZWY[strefa], "W": zaokr(W),
                "G": min(gora, max(dol, zaokr(surowe))), "z": h["z"], "kalibracja": kalibracja,
                "powody": powody, "ostrzezenia": ostrzezenia}
