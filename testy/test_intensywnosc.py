"""Zaawansowanie, stan i wyliczanie intensywności."""
import sqlite3
from datetime import date, timedelta

import pytest

from trener import baza, bloki, gotowosc, intensywnosc as I, katalog, serwis
from trener.bloki import Blad
from trener.parametry import DOMYSLNE as P
from trener.zawodnik import Stan, Zaawansowanie, Zmeczenie, policz_zmeczenie, stan

D = date(2026, 12, 23)
W = katalog.wczytaj().wyznaczniki
Z = Zaawansowanie({"test_2k": 450.0, "sprint": 500.0, "boulder": "7A", "droga": "7a", "zwis": 20.0, "masa": 70.0})
Q_WYT = {"typ": "Q", "cecha": "wytrzymalosc", "obciazenie": ["plecy"]}
Q_SILA = {"typ": "Q", "cecha": "sila", "obciazenie": ["palce"]}


def h(dni_temu, minuty=60, rpe=5, partie=()):
    return {"data": D - timedelta(days=dni_temu), "minuty": minuty, "rpe": rpe, "obciazenie": list(partie)}


def c(wg, od, do):
    return {"wg": wg, "od": od, "do": do}


# --- zaawansowanie ---------------------------------------------------------------------

def test_liczy_sie_najnowszy_pomiar_do_danego_dnia():
    m = [{"data": D - timedelta(days=i), "wyznacznik": "boulder", "wartosc": v} for i, v in [(5, "6C"), (90, "6B"), (-1, "8A")]]
    z = Zaawansowanie.z_pomiarow(m, D)
    assert z.wartosci == {"boulder": "6C"} and z.daty["boulder"] == D - timedelta(days=5)


@pytest.mark.parametrize("i, tekst, v", [("test_2k", "7:32,4", 452.4), ("zwis", "−5,5", -5.5), ("zwis", "+12", 12), ("boulder", "6C+", "6C+")])
def test_odczyt_wyniku(i, tekst, v):
    assert I.odczytaj(W[i], tekst) == pytest.approx(v) if not isinstance(v, str) else I.odczytaj(W[i], tekst) == v


@pytest.mark.parametrize("i, tekst", [("test_2k", "452"), ("test_2k", "7:75"), ("test_2k", "1:00"), ("masa", "nan"), ("masa", "10"),
                                      ("boulder", "V5"), ("sprint", "1e3"), ("zwis", "")])
def test_bledny_wynik(i, tekst):
    with pytest.raises(Blad):
        I.odczytaj(W[i], tekst)


def test_czas_przy_granicy_minuty_nie_pokazuje_60_sekund():
    assert I.napisz(W["test_2k"], 479.96) == "8:00,0"


# --- zmęczenie -------------------------------------------------------------------------

def test_rowne_obciazenie_daje_50_a_brak_dzisiejszego_treningu_nic_nie_zmienia():
    rowno = [h(i) for i in range(1, 60)]
    assert policz_zmeczenie(D, rowno, P)[0].wynik == 50
    assert policz_zmeczenie(D, [h(0), *rowno], P)[0].wynik == 50


def test_skok_obciazenia_i_odpoczynek():
    rowno = [h(i) for i in range(8, 60)]
    assert policz_zmeczenie(D, rowno + [h(i, 120) for i in range(1, 8)], P)[0].wynik > 80
    assert policz_zmeczenie(D, rowno, P)[0].wynik < 20


def test_zmeczenie_partii_jest_osobne():
    hist = [h(i, partie=["plecy"]) for i in range(1, 40)] + [h(1, partie=["palce"]), h(2, partie=["palce"])]
    _, partie = policz_zmeczenie(D, hist, P)
    assert partie["palce"].wynik == 100 and partie["plecy"].wynik == 50


def test_krotka_historia_i_powrot_po_przerwie():
    assert policz_zmeczenie(D, [], P) == (None, {})
    assert policz_zmeczenie(D, [h(1), h(13)], P) == (None, {})
    assert policz_zmeczenie(D, [h(1, 20, 2), h(100, 60)], P)[0].wynik < 80


def test_stan_bez_poranka():
    s = stan(D, None, None, [], P)
    assert s.strefa is None and s.zmeczenie is None and I.korekta(Q_WYT, s, P).procent == 0


# --- korekta ---------------------------------------------------------------------------

@pytest.mark.parametrize("sesja, strefa, procent", [
    (Q_WYT, gotowosc.ZIELONA, 0), (Q_WYT, gotowosc.ZOLTA, 10), (Q_SILA, gotowosc.ZOLTA, 0),
    ({**Q_WYT, "typ": "E"}, gotowosc.ZOLTA, 0), ({**Q_WYT, "typ": "E"}, gotowosc.CZERWONA, 10)])
def test_korekta_ze_strefy(sesja, strefa, procent):
    assert I.korekta(sesja, Stan(D, strefa), P).procent == procent


def test_liczy_sie_najwieksza_obnizka_i_tylko_cwiczone_partie():
    s = Stan(D, gotowosc.ZOLTA, zmeczenie=Zmeczenie(100, 100), partie={"palce": Zmeczenie(140, 100)})
    k = I.korekta(Q_SILA, s, P)
    assert k.procent == 5 and "palce" in k.powod
    assert I.korekta(Q_WYT, s, P) == I.Korekta(10, "żółta strefa")


# --- cele i trudność -------------------------------------------------------------------

def test_moc_wedlug_concept2():
    assert I.moc_z_czasu(125, 500) == pytest.approx(179.2)
    assert I.czas_500(179.2) == pytest.approx(125)


@pytest.mark.parametrize("cel, bez, zolta", [
    (c("test_2k", 75, 80), "2:03,8–2:01,2 na 500 m (184–197 W)", "2:08,2–2:05,5 na 500 m (166–177 W)"),
    (c("sprint", 90, 100), "450–500 W", "405–450 W"),
    (c("boulder", -2, -1), "6C do 6C+", "6B+ do 6C"),
    (c("boulder", -40, -30), "3", "3"),
    (c("zwis", 85, 90), "+7 do +11 kg", "odciążenie 1 kg"),
    (c("zwis", 60, 70), "odciążenie 16–7 kg", "odciążenie 21–13 kg")])
def test_cel_na_dzis(cel, bez, zolta):
    assert I.cel(cel, W, Z) == bez
    if cel != c("zwis", 85, 90):
        assert I.cel(cel, W, Z, I.Korekta(10)) == zolta


def test_zwis_po_obu_stronach_masy_ciala():
    assert I.cel(c("zwis", 75, 85), W, Z) == "−2 do +7 kg"
    assert I.cel(c("zwis", 78, 85), W, Z) == "0 do +7 kg"


def test_brak_wyniku():
    puste = Zaawansowanie({"zwis": 10.0})
    assert I.cel(c("zwis", 85, 90), W, puste) is None
    assert I.brakuje(c("zwis", 85, 90), W, puste) == ["masa"]
    assert I.cel(None, W, Z) is None and I.brakuje(None, W, Z) == []
    assert I.trudnosc(W["boulder"], "6A", puste) is None and I.poziomy(W["boulder"], puste) == []


@pytest.mark.parametrize("i, v, k, nazwa", [
    ("boulder", "5", 0, "Łatwe"), ("boulder", "6B", 0, "Umiarkowane"), ("boulder", "6C", 0, "Trudne"), ("boulder", "7A", 0, "Na granicy"),
    ("boulder", "7A", 10, "Ponad poziom"), ("test_2k", 520.0, 0, "Łatwe"), ("test_2k", 450.0, 0, "Na granicy"), ("test_2k", 440.0, 0, "Ponad poziom")])
def test_trudnosc(i, v, k, nazwa):
    assert I.trudnosc(W[i], v, Z, I.Korekta(k))[0] == nazwa


def test_poziomy_zgadzaja_sie_z_trudnoscia():
    assert I.poziomy(W["boulder"], Z) == [("Łatwe", "do 5+"), ("Umiarkowane", "6A do 6B"), ("Trudne", "6B+ do 6C"), ("Na granicy", "6C+ do 7A")]
    slaby = Zaawansowanie({"boulder": "5"})
    assert I.poziomy(W["boulder"], slaby) == [("Trudne", "do 3"), ("Na granicy", "4 do 5")]


# --- bloki, katalog i baza -------------------------------------------------------------

def test_cel_w_edytorze():
    cele, krok = {"boulder": (-20, 3)}, {"typ": "krok", "nazwa": "Próba", "s": 30}
    dobry = {"wg": "boulder", "od": -2, "do": -1}
    assert bloki.tresc([{**krok, "cel": dobry}], cele)[0]["cel"] == dobry
    for zly in ({**dobry, "od": 0}, {**dobry, "do": None}, {**dobry, "wg": "test_2k"}, {**dobry, "od": -21}, "x"):
        with pytest.raises(Blad):
            bloki.tresc([{**krok, "cel": zly}], cele)


def test_wbudowane_sesje_przechodza_przez_edytor_bez_utraty_celow():
    K = katalog.wczytaj()
    for s in K.wbudowane.values():
        po = bloki.tresc(s["bloki"], K.cele(s["dyscyplina"]))
        assert [b.get("cel") for b in bloki.rozwin(po)] == [b.get("cel") for b in bloki.rozwin(s["bloki"])]


def test_baza_w_wersji_2_dostaje_tabele_pomiarow(tmp_path):
    plik = tmp_path / "t.db"
    stara = sqlite3.connect(plik)
    stara.executescript(baza.SCHEMAT + "INSERT INTO ustawienia VALUES ('hrv_norma_dni', 50); PRAGMA user_version = 2;")
    stara.close()
    baza.przygotuj(plik)
    K = katalog.wczytaj()
    with baza.polaczenie(plik) as db:
        serwis.zapisz_pomiary(db, K, D, {"test_2k": "7:30", "boulder": "7A", "masa": " "})
        assert serwis.zaawansowanie(db, K, D).wartosci == {"test_2k": 450.0, "boulder": "7A"}
        assert serwis.parametry(db)["hrv_norma_dni"] == 50
    assert (tmp_path / "t.db.wersja-2").exists()
