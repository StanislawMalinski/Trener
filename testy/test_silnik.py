"""Dziewięć scenariuszy z dokumentu „Reguły układania treningu dnia v0.1” i ograniczenia."""
from datetime import datetime, date, time, timedelta

import pytest

from trener import katalog, silnik
from trener.parametry import DOMYSLNE

K = katalog.wczytaj()
SRODA = date(2026, 12, 23)
STREFY = {"zielona": 0, "zolta": 1, "czerwona": 2}


def h(dni_temu, sesja, godz=18):
    s, d = K.sesje[sesja], SRODA - timedelta(days=dni_temu)
    return {"data": d, "koniec": datetime.combine(d, time(godz)), "sesja": sesja, "dyscyplina": s["dyscyplina"],
            "typ": s["typ"], "cecha": s["cecha"], "obciazenie": s["obciazenie"]}


def uloz(kolor, czas, wsp=None, erg=None, bol=None, choroba=False, historia=(), przypiete=None, teraz=time(7), pula=None):
    dys = []
    if wsp:
        dys.append({"id": "wspinaczka", "q": 3, "e": 2, "r": 1, "glowa": wsp, **(pula or {})})
    if erg:
        dys.append({"id": "ergometr", "q": 2, "e": 2, "r": 0, "glowa": erg, **(pula or {})})
    return silnik.uloz(SRODA, datetime.combine(SRODA, teraz), czas, {"strefa": STREFY[kolor], "kod": kolor},
                       {"bol": bol or {}, "choroba": choroba}, dys, list(historia), przypiete or {}, K, DOMYSLNE)


def pierwsza(w):
    return w["pozycje"][0]


def test_1_pelna_sesja():
    w = uloz("zielona", 180, wsp="w-sila-hangs")
    assert len(w["pozycje"]) == 1
    assert (pierwsza(w)["sesja"], pierwsza(w)["min"], w["razem"]) == ("w-sila-hangs", 120, 170)
    assert not w["wskazowki"]


def test_2_zamiennik_przy_malym_czasie():
    w = uloz("zielona", 85, wsp="w-sila-hangs")
    assert [(b["nazwa"], b["min"]) for b in pierwsza(w)["bloki"]] == [("Rozgrzewka", 15), ("Max hangs", 15), ("Antagonisty", 5)]


def test_3_lite_na_ergometrze():
    p = pierwsza(uloz("zolta", 100, erg="e-wyt-prog"))
    assert p["wariant"] == "lite" and 48 <= p["min"] <= 50
    assert [b["serie"] for b in p["bloki"] if b["rodzaj"] == "glowna"] == [3]
    assert p["bloki"][-1] == {**p["bloki"][-1], "rodzaj": "schlodzenie", "min": 5}


def test_4_czerwona_bez_q():
    w = uloz("czerwona", 130, wsp="w-moc-campus", erg="e-wyt-prog")
    assert (pierwsza(w)["sesja"], pierwsza(w)["min"]) == ("e-e-ut2", 30)
    assert w["odlozone"] == ["w-moc-campus"]


def test_5_wyjazd_sie_nie_oplaca():
    w = uloz("zolta", 60, wsp="w-ws-4x4")
    assert (pierwsza(w)["typ"], pierwsza(w)["miejsce"], w["razem"]) == ("R", "dom", 25)
    assert w["odlozone"] == ["w-ws-4x4"]


def test_6_druga_dyscyplina_nie_miesci_sie():
    w = uloz("zielona", 200, wsp="w-sila-hangs", erg="e-wyt-prog")
    assert [p["sesja"] for p in w["pozycje"]] == ["w-sila-hangs"]


def test_6b_druga_dyscyplina_miesci_sie():
    w = uloz("zielona", 250, wsp="w-sila-hangs", erg="e-wyt-prog")
    assert [p["sesja"] for p in w["pozycje"]] == ["w-sila-hangs", "e-e-ut2"]
    assert [p["dojazd"] for p in w["pozycje"]] == [25, 15]
    assert w["razem"] <= 250


def test_7_czerwona_na_ergometrze():
    w = uloz("czerwona", 80, erg="e-moc-sprinty")
    assert (pierwsza(w)["sesja"], pierwsza(w)["min"]) == ("e-e-ut2", 30)


def test_9_bol_palcow_daje_q_na_ergometrze():
    w = uloz("zielona", 150, wsp="w-sila-hangs", erg="e-wyt-prog", bol={"palce": "lekki"})
    assert pierwsza(w)["sesja"] == "e-wyt-prog" and w["odlozone"] == ["w-sila-hangs"]


def test_t_min_sesji_120_minut_to_60():
    s = K.sesje["w-sila-hangs"]
    assert silnik.dopasuj(s, 59, DOMYSLNE) is None
    assert sum(b["min"] for b in silnik.dopasuj(s, 60, DOMYSLNE)) == 60


def test_wytrzymalosc_silowa_w_zoltej_to_latwa_tej_samej_dyscypliny():
    w = uloz("zolta", 150, wsp="w-ws-4x4", erg="e-wyt-prog")
    assert (pierwsza(w)["typ"], pierwsza(w)["dyscyplina"]) == ("E", "wspinaczka")


def test_wyrazny_bol_blokuje_tez_latwe():
    w = uloz("zolta", 150, wsp="w-ws-4x4", bol={"palce": "wyrazny"})
    assert pierwsza(w)["typ"] == "R"


def test_48_h_dla_palcow():
    assert pierwsza(uloz("zielona", 180, wsp="w-sila-hangs", historia=[h(1, "w-moc-campus")]))["typ"] == "E"
    assert pierwsza(uloz("zielona", 180, wsp="w-sila-hangs", historia=[h(2, "w-moc-campus")]))["typ"] == "Q"


def test_q_dzien_po_dniu_przy_innym_obciazeniu():
    w = uloz("zielona", 150, wsp="w-sila-hangs", erg="e-wyt-prog", historia=[h(1, "w-moc-campus")])
    assert pierwsza(w)["sesja"] == "e-wyt-prog"


def test_dwie_q_jednego_dnia():
    rano = [h(0, "w-sila-hangs", 9)]
    assert pierwsza(uloz("zielona", 150, wsp="w-sila-boulder", erg="e-wyt-prog", historia=rano, teraz=time(13)))["typ"] == "E"
    assert pierwsza(uloz("zielona", 150, wsp="w-sila-boulder", erg="e-wyt-prog", historia=rano, teraz=time(16)))["sesja"] == "e-wyt-prog"
    prog = [h(0, "e-wyt-prog", 9)]
    assert pierwsza(uloz("zielona", 150, wsp="w-sila-hangs", erg="e-wyt-prog", historia=prog, teraz=time(16)))["typ"] == "E"


def test_tygodniowa_liczba_q_i_pelna_pula():
    zrobione = [h(1, "e-wyt-prog"), h(2, "e-wyt-prog")]
    assert pierwsza(uloz("zielona", 150, erg="e-wyt-prog", historia=zrobione))["typ"] == "E"
    w = uloz("zielona", 150, erg="e-wyt-prog", historia=zrobione, pula={"e": 0})
    assert w["pozycje"] == []


def test_poprzedni_tydzien_sie_nie_liczy():
    assert pierwsza(uloz("zielona", 150, erg="e-wyt-prog", historia=[h(3, "e-wyt-prog"), h(5, "e-wyt-prog")]))["typ"] == "Q"


def test_choroba_to_dzien_wolny():
    assert uloz("czerwona", 180, wsp="w-sila-hangs", choroba=True)["pozycje"] == []


def test_przypieta_ma_pierwszenstwo_ale_nie_w_czerwonej():
    pin = {SRODA: "w-wyt-drogi"}
    w = uloz("zielona", 240, wsp="w-sila-hangs", przypiete=pin, historia=[h(1, "w-moc-campus")])
    assert pierwsza(w)["sesja"] == "w-wyt-drogi" and w["wskazowki"]
    assert pierwsza(uloz("czerwona", 240, wsp="w-sila-hangs", przypiete=pin))["typ"] != "Q"


def test_dzien_przed_przypieta_q_oszczedza_palce():
    w = uloz("zielona", 180, wsp="w-sila-hangs", przypiete={SRODA + timedelta(days=1): "w-wyt-drogi"})
    assert pierwsza(w)["typ"] == "E"


@pytest.mark.parametrize("kolor", STREFY)
@pytest.mark.parametrize("wsp", [s["id"] for s in K.lista("wspinaczka", "Q")])
@pytest.mark.parametrize("erg", [s["id"] for s in K.lista("ergometr", "Q")])
def test_nigdy_nie_przekracza_czasu(kolor, wsp, erg):
    for czas in range(0, 330, 5):
        w = uloz(kolor, czas, wsp=wsp, erg=erg)
        assert w["razem"] <= czas
        for p in w["pozycje"]:
            assert p["miejsce"] == "dom" or p["min"] >= 24
            assert kolor != "czerwona" or p["typ"] != "Q"


def test_kazda_cecha_ma_sesje_i_zamiennik():
    for d in K.dyscypliny:
        for c in katalog.CECHY:
            assert K.lista(d, "Q", c), (d, c)
            for s in K.lista(d, "Q", c, zamiennik=True):
                assert silnik.dopasuj(s, 30, DOMYSLNE), s["id"]
