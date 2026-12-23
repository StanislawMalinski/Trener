"""Bloki: sprawdzanie, rozwijanie pętli, skracanie sesji użytkownika i zachowanie postępu planu."""
import sqlite3
from datetime import date, datetime, time, timedelta

import pytest

from trener import baza, bloki, katalog, serwis, silnik
from trener.bloki import Blad
from trener.parametry import DOMYSLNE

PON = date(2026, 12, 21)


def krok(s, rodzaj="glowna", **k):
    return {"typ": "krok", "nazwa": "Krok", "rodzaj": rodzaj, "s": s, **k}


def petla(serie, *b, **k):
    return {"typ": "petla", "serie": serie, "bloki": list(b), **k}


def przerwa(s):
    return {"typ": "przerwa", "s": s}


def mezo(k, cecha="sila", tygodnie=2, *kolejka):
    return {"k": k, "typ": "mezo", "cecha": cecha, "tygodnie": tygodnie, "q": 3, "e": 2, "r": 1, "bloki": list(kolejka)}


def s(i):
    return {"typ": "sesja", "sesja": i}


@pytest.fixture
def K():
    return katalog.wczytaj()


@pytest.fixture
def db(tmp_path):
    baza.przygotuj(tmp_path / "t.db")
    with baza.polaczenie(tmp_path / "t.db") as db:
        yield db


# --- treść sesji -----------------------------------------------------------------------

def test_zagniezdzone_petle_licza_czas():
    t = bloki.tresc([petla(3, petla(6, krok(7), przerwa(3)), przerwa(180), rodzaj="glowna")])
    assert bloki.sekundy(t[0]) == 3 * (60 + 180)
    assert len(list(bloki.rozwin(t))) == 3 * 13


@pytest.mark.parametrize("zle", [
    [], None, [krok(60, "rozgrzewka")], [petla(3)], [petla(0, krok(60))], [petla(101, krok(60))], [krok(0)], [krok(1.5)], [krok(True)],
    [krok(60, nazwa=" ")], [krok(60, "inna")], [s("w-sila-hangs")], ["x"], [petla(100, petla(100, krok(60)))],
    [petla(1, petla(1, petla(1, petla(1, petla(1, petla(1, krok(60)))))))],
])
def test_bledna_tresc(zle):
    with pytest.raises(Blad):
        bloki.tresc(zle)


def test_powtorzone_klucze_dostaja_nowe():
    t = bloki.tresc([{**krok(60), "k": "a"}, {**krok(60), "k": "a"}])
    assert t[0]["k"] == "a" != t[1]["k"]


@pytest.mark.parametrize("typ", "QER")
@pytest.mark.parametrize("wariant", ["pelny", "lite", "polowa"])
def test_skracanie_miesci_sie_w_czasie_i_tnie_cale_serie(typ, wariant):
    sesja = {"typ": typ, "bloki": bloki.tresc([
        krok(615, "rozgrzewka", min_s=300), petla(2, krok(50), przerwa(20), rodzaj="rozgrzewka"),
        petla(5, krok(10), przerwa(170), rodzaj="glowna"), przerwa(200), krok(1000), krok(40),
        petla(3, krok(100), przerwa(35), rodzaj="dodatki"), krok(90, "dodatki"), krok(400, "schlodzenie", min_s=200)])}
    ostatni = 0
    for limit in range(0, 90):
        w = silnik.dopasuj(sesja, limit, DOMYSLNE, wariant)
        if w is None:
            assert not ostatni
            continue
        razem = sum(b["s"] for b in w)
        assert razem <= limit * 60 and razem >= ostatni * 0.8
        ostatni = razem
        assert not w[-1]["przerwa"]
        for b in w:
            if b["serie"] is not None:
                assert b["serie"] >= 1 and b["s"] == b["serie"] * sum(map(bloki.sekundy, b["kroki"]))
    assert ostatni
    if wariant == "pelny":
        assert ostatni == sum(map(bloki.sekundy, sesja["bloki"]))


# --- układ makrocyklu ------------------------------------------------------------------

def zapisz(db, K, mid, *uklad):
    serwis.zapisz_makro(db, K, mid, "Zima", PON, "", list(uklad))
    return serwis.plany(db)[0]["mezo"]


def test_petla_makrocyklu_i_petla_w_kolejce(db, K):
    mid = serwis.dodaj_makro(db, K, "wspinaczka", "Zima", PON)
    m = zapisz(db, K, mid, petla(2, mezo("a", "sila", 3, petla(2, s("w-sila-hangs")), s("w-sila-boulder")), mezo("b", "moc", 1)))
    assert [(z["cecha"], z["tygodnie"]) for z in m] == [("sila", 3), ("moc", 1)] * 2
    assert m[0]["kolejka"] == ["w-sila-hangs", "w-sila-hangs", "w-sila-boulder"]
    assert m[1]["kolejka"] == ["w-moc-campus"]  # pusta kolejka wypełnia się sesjami z akcentem
    assert m[2]["start"] == PON + timedelta(weeks=4)


def test_przebudowa_zachowuje_postep_kolejki(db, K):
    mid = serwis.dodaj_makro(db, K, "wspinaczka", "Zima", PON)
    zapisz(db, K, mid, mezo("a"), mezo("b", "moc"))
    serwis.zapisz_wykonanie(db, K, "w-sila-hangs", PON, time(18), 60, 8)
    assert serwis.glowa(db, serwis.mezo_na(db, PON)["wspinaczka"]) == "w-sila-boulder"
    m = zapisz(db, K, mid, petla(3, mezo("a", "sila", 1)))
    assert len(m) == 3 and [serwis.glowa(db, z) for z in m] == ["w-sila-boulder", "w-sila-hangs", "w-sila-hangs"]


@pytest.mark.parametrize("zle", [
    [petla(2)], [mezo("a", "inna")], [mezo("a", "sila", 27)], [mezo("a", "sila", 1, s("e-wyt-prog"))], [mezo("a", "sila", 1, mezo("b"))],
    [s("w-sila-hangs")], [petla(20, petla(20, mezo("a")))], [petla(20, mezo("a", "sila", 26))], None,
])
def test_bledny_uklad_niczego_nie_zmienia(db, K, zle):
    mid = serwis.dodaj_makro(db, K, "wspinaczka", "Zima", PON, szablon="krotki")
    with pytest.raises(Blad):
        serwis.zapisz_makro(db, K, mid, "X", PON, "", zle)
    assert len(serwis.plany(db)[0]["mezo"]) == 3 and serwis.plany(db)[0]["nazwa"] == "Zima"


# --- własne sesje i migracja -----------------------------------------------------------

def test_wlasna_sesja_w_kolejce_jest_chroniona(db, K):
    dane = {**K.sesje["w-sila-hangs"], "nazwa": "Moja"}
    sid = serwis.zapisz_sesje(db, K, None, dane, PON)
    K.ustaw_wlasne(serwis.wlasne_sesje(db))
    mid = serwis.dodaj_makro(db, K, "wspinaczka", "Zima", PON)
    zapisz(db, K, mid, mezo("a", "sila", 2, s(sid)))
    with pytest.raises(Blad):
        serwis.usun_sesje(db, K, sid, PON)
    with pytest.raises(Blad):
        serwis.zapisz_sesje(db, K, sid, {**dane, "typ": "E"}, PON)
    serwis.zapisz_poranek(db, PON, 65, dict.fromkeys(("sen", "miesnie", "energia", "stres"), 4), {}, False, 180)
    assert serwis.uloz_trening(db, K, PON, datetime.combine(PON, time(7)))["pozycje"][0]["nazwa"] == "Moja"
    zapisz(db, K, mid, mezo("a"))


def test_migracja_z_wersji_1(tmp_path, K):
    plik = tmp_path / "t.db"
    stara = sqlite3.connect(plik)
    stara.executescript("""
        CREATE TABLE makrocykl (id INTEGER PRIMARY KEY, dyscyplina TEXT NOT NULL, nazwa TEXT NOT NULL, start TEXT NOT NULL, cel TEXT NOT NULL DEFAULT '');
        CREATE TABLE mezocykl (id INTEGER PRIMARY KEY, makro_id INTEGER NOT NULL REFERENCES makrocykl(id) ON DELETE CASCADE,
            kolejnosc INTEGER NOT NULL, nazwa TEXT NOT NULL, cecha TEXT NOT NULL, tygodnie INTEGER NOT NULL,
            q INTEGER NOT NULL, e INTEGER NOT NULL, r INTEGER NOT NULL, kolejka TEXT NOT NULL);
        CREATE TABLE kolejka_zdarzenie (id INTEGER PRIMARY KEY, mezo_id INTEGER NOT NULL REFERENCES mezocykl(id) ON DELETE CASCADE,
            sesja TEXT NOT NULL, powod TEXT NOT NULL, data TEXT NOT NULL, historia_id INTEGER);
        CREATE TABLE czeka (mezo_id INTEGER PRIMARY KEY REFERENCES mezocykl(id) ON DELETE CASCADE, pozycja INTEGER NOT NULL, od TEXT NOT NULL);
        INSERT INTO makrocykl VALUES (1, 'wspinaczka', 'Zima', '2026-12-21', '');
        INSERT INTO mezocykl VALUES (7, 1, 2, 'Moc', 'moc', 2, 3, 2, 1, '["w-moc-campus"]');
        INSERT INTO mezocykl VALUES (8, 1, 1, 'Siła', 'sila', 3, 3, 2, 1, '["w-sila-hangs", "w-sila-boulder"]');
        INSERT INTO kolejka_zdarzenie VALUES (1, 8, 'w-sila-hangs', 'przepadla', '2026-12-21', NULL);
        PRAGMA user_version = 1;""")
    stara.close()
    baza.przygotuj(plik)
    baza.przygotuj(plik)
    assert (tmp_path / "t.db.wersja-1").exists()
    with baza.polaczenie(plik) as db:
        m = serwis.plany(db)[0]
        assert [b["nazwa"] for b in m["uklad"]] == ["Siła", "Moc"]
        serwis.zapisz_makro(db, K, 1, "Zima", PON, "", m["uklad"])
        po = serwis.plany(db)[0]["mezo"]
        assert [z["id"] for z in po] == [8, 7] and serwis.glowa(db, po[0]) == "w-sila-boulder"
