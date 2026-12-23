"""Sześć poranków z dokumentu „Skala oceny regeneracji v0.1” i reguły wokół nich."""
import math
from datetime import date, timedelta

import pytest

from trener.gotowosc import Ocena
from trener.parametry import DOMYSLNE

DZIS = date(2026, 12, 21)
MI, S = 4.20, 0.12


def wpis(z=None, odp=(4, 4, 4, 4), bol=None, choroba=False, mi=MI, s=S):
    return {"rmssd": None if z is None else math.exp(mi + z * s), "sen": odp[0], "miesnie": odp[1],
            "energia": odp[2], "stres": odp[3], "bol": bol or {}, "choroba": choroba}


def historia(ile=40, koniec=DZIS):
    """Wpisy naprzemiennie +1σ i −1σ, więc norma to 4,20 i ok. 0,12."""
    k = math.sqrt((ile - 1) / ile)
    return {koniec - timedelta(days=i + 1): wpis(k if i % 2 else -k) for i in range(ile)}




@pytest.mark.parametrize("z,odp,bol,choroba,kolor,W,G", [
    (0.2, (4, 4, 4, 4), {}, False, "zielona", 75, 74),
    (-0.2, (2, 2, 3, 3), {}, False, "zolta", 35, 54),
    (0.3, (4, 1, 4, 4), {}, False, "zolta", 53, 59),
    (-1.2, (4, 4, 4, 4), {"palce": "lekki"}, False, "zolta", 75, 58),
    (-0.3, (2, 2, 2, 2), {}, True, "czerwona", 25, 39),
])
def test_przyklady_z_dokumentu(z, odp, bol, choroba, kolor, W, G):
    w = {**historia(), DZIS: wpis(z, odp, bol, choroba)}
    o = Ocena(w, DOMYSLNE).dzien(DZIS)
    assert (o["kod"], o["W"], o["G"]) == (kolor, W, G)


def test_kalibracja():
    w = {**historia(5), DZIS: wpis(0, (4, 3, 4, 4))}
    o = Ocena(w, DOMYSLNE).dzien(DZIS)
    assert o["kalibracja"] and (o["kod"], o["W"], o["G"]) == ("zielona", 68, 68)


def test_w_ponizej_20_obniza_o_dwa_i_nie_sumuje_sie():
    w = {**historia(), DZIS: wpis(0, (1, 1, 2, 2), {"palce": "wyrazny"})}
    assert Ocena(w, DOMYSLNE).dzien(DZIS)["kod"] == "czerwona"
    w = {**historia(), DZIS: wpis(0, (2, 2, 2, 2), {"palce": "wyrazny"})}
    assert Ocena(w, DOMYSLNE).dzien(DZIS)["kod"] == "zolta"


def test_trzy_zolte_dni_daja_czerwona():
    w = historia()
    for i in range(3):
        w[DZIS - timedelta(days=i)] = wpis(-0.9)
    w[DZIS - timedelta(days=3)] = wpis(0.5)
    o = Ocena(w, DOMYSLNE)
    assert o.dzien(DZIS - timedelta(days=1))["kod"] == "zolta"
    assert o.dzien(DZIS)["kod"] == "czerwona" and o.dzien(DZIS)["ostrzezenia"]


def test_trzy_dni_slabej_ankiety_daja_czerwona():
    w = historia()
    for i in range(3):
        w[DZIS - timedelta(days=i)] = wpis(0.5, (2, 2, 3, 3))
    assert Ocena(w, DOMYSLNE).dzien(DZIS)["kod"] == "czerwona"


def test_brak_pomiaru_nie_lepiej_niz_zolta():
    w = {**historia(), DZIS: wpis(None)}
    assert Ocena(w, DOMYSLNE).dzien(DZIS)["kod"] == "zolta"


def test_trend_ponizej_pasma():
    w = historia(60)
    for i in range(2, 9):
        w[DZIS - timedelta(days=i)] = wpis(-0.4)
    w[DZIS - timedelta(days=1)] = wpis(-2.5)
    w[DZIS] = wpis(-0.2)
    o = Ocena(w, DOMYSLNE)
    assert o.hrv(DZIS)["trend_nisko"] and o.dzien(DZIS)["kod"] == "zolta"


def test_wysokie_hrv_tylko_ostrzega():
    o = Ocena({**historia(), DZIS: wpis(2.0)}, DOMYSLNE).dzien(DZIS)
    assert o["kod"] == "zielona" and o["ostrzezenia"]


def test_identyczne_pomiary_nie_wywracaja_obliczen():
    w = {DZIS - timedelta(days=i): wpis(0) for i in range(20)}
    assert Ocena(w, DOMYSLNE).dzien(DZIS)["kod"] == "zielona"
