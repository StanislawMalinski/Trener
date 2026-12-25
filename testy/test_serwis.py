from datetime import date, datetime, time, timedelta

import pytest

from trener import baza, katalog, serwis

K = katalog.wczytaj()
PON = date(2026, 12, 21)
DOBRE = {"sen": 4, "miesnie": 4, "energia": 4, "stres": 4}


@pytest.fixture
def db(tmp_path):
    baza.przygotuj(tmp_path / "t.db")
    with baza.polaczenie(tmp_path / "t.db") as db:
        yield db


def rano(db, dzien, odp=DOBRE, czas=180, **k):
    serwis.zapisz_poranek(db, dzien, 65, odp, k.get("bol", {}), k.get("choroba", False), czas)
    return serwis.uloz_trening(db, K, dzien, datetime.combine(dzien, time(7)))


def test_szablon_uklada_daty_od_poniedzialku(db):
    serwis.dodaj_makro(db, K, "wspinaczka", "Zima", PON + timedelta(days=2), szablon="klasyczny")
    m = serwis.plany(db)[0]
    assert m["start"] == PON and [z["tygodnie"] for z in m["mezo"]] == [4, 4, 3, 3]
    assert m["mezo"][1]["start"] == PON + timedelta(weeks=4)
    assert m["koniec"] == PON + timedelta(weeks=14, days=-1)


def test_nakladanie_tylko_w_tej_samej_dyscyplinie(db):
    serwis.dodaj_makro(db, K, "wspinaczka", "A", PON, szablon="krotki")
    serwis.dodaj_makro(db, K, "ergometr", "B", PON, szablon="krotki")
    with pytest.raises(serwis.Blad):
        serwis.dodaj_makro(db, K, "wspinaczka", "C", PON + timedelta(weeks=7))


def test_kolejka_rusza_po_wykonaniu_i_cofa_sie_po_usunieciu(db):
    serwis.dodaj_makro(db, K, "wspinaczka", "Zima", PON, szablon="krotki")
    assert rano(db, PON)["pozycje"][0]["sesja"] == "w-sila-hangs"
    hid = serwis.zapisz_wykonanie(db, K, "w-sila-krotka", PON, time(18), 40, 8)
    z = serwis.mezo_na(db, PON)["wspinaczka"]
    assert serwis.glowa(db, z) == "w-sila-boulder"
    db.execute("DELETE FROM historia WHERE id = ?", (hid,))
    assert serwis.glowa(db, z) == "w-sila-hangs"


def test_odwolana_q_wraca_a_po_7_dniach_przepada(db):
    serwis.dodaj_makro(db, K, "wspinaczka", "Zima", PON, szablon="krotki")
    assert rano(db, PON, choroba=True)["pozycje"] == []
    for i in range(1, 7):
        assert rano(db, PON + timedelta(days=i))["pozycje"][0]["sesja"] == "w-sila-hangs"
    w = rano(db, PON + timedelta(days=7))
    # choroba nie zaczyna odliczania, więc sesja przepada dzień później
    assert w["pozycje"][0]["sesja"] == "w-sila-hangs"
    w = rano(db, PON + timedelta(days=8))
    assert w["pozycje"][0]["sesja"] == "w-sila-boulder" and "przepada" in w["powody"][0]
    assert rano(db, PON + timedelta(days=8))["pozycje"][0]["sesja"] == "w-sila-boulder"


def test_ustawienia_zmieniaja_strefe_i_sa_sprawdzane(db):
    serwis.zapisz_poranek(db, PON, None, DOBRE, {}, False, 60)
    assert serwis.ocena(db, PON)["kod"] == "zielona"
    serwis.zapisz_parametry(db, {"w_kalibracja_zielona": 80})
    assert serwis.ocena(db, PON)["kod"] == "zolta"
    with pytest.raises(serwis.Blad):
        serwis.zapisz_parametry(db, {"hrv_prog_czerwona": -0.2})


def test_caly_tydzien_trafia_w_pule(db):
    """Tydzień dobrych poranków z 3 h dziennie wypełnia pulę i zachowuje przerwy dla palców."""
    serwis.dodaj_makro(db, K, "wspinaczka", "W", PON, szablon="klasyczny")
    serwis.dodaj_makro(db, K, "ergometr", "E", PON, szablon="klasyczny")
    palce = []
    for i in range(7):
        d = PON + timedelta(days=i)
        for poz in rano(db, d, czas=200)["pozycje"]:
            if poz["typ"] == "Q" and poz["dyscyplina"] == "wspinaczka":
                palce.append(d)
            serwis.zapisz_wykonanie(db, K, poz["sesja"], d, time(18), poz["min"], 5)
    assert all((b - a).days >= 2 for a, b in zip(palce, palce[1:]))
    stan = {t["id"]: {k: (z, c) for k, z, c in t["typy"]} for t in serwis.tydzien(db, K, PON)}
    assert stan["wspinaczka"]["Q"] == (3, 3) and stan["ergometr"]["Q"] == (2, 2)
    assert 7 <= len(serwis.historia(db)) <= 12


def test_uzupelnianie_wstecz_w_dowolnej_kolejnosci(db):
    serwis.dodaj_makro(db, K, "wspinaczka", "Zima", PON, szablon="krotki")
    z = serwis.mezo_na(db, PON)["wspinaczka"]
    pierwsza, druga = z["kolejka"][:2]
    serwis.zapisz_wykonanie(db, K, druga, PON + timedelta(days=2), time(18), 90, 8)
    assert serwis.glowa(db, z) == pierwsza
    serwis.zapisz_wykonanie(db, K, pierwsza, PON, time(18), 90, 8)
    assert serwis._pozycja(db, z["id"]) == 2


def test_wczesniejsza_dodatkowa_sesja_nie_przesuwa_kolejki(db):
    serwis.dodaj_makro(db, K, "wspinaczka", "Zima", PON, szablon="krotki")
    z = serwis.mezo_na(db, PON)["wspinaczka"]
    pierwsza, druga = z["kolejka"][:2]
    for i, s in enumerate((pierwsza, pierwsza, druga)):
        serwis.zapisz_wykonanie(db, K, s, PON + timedelta(days=i), time(18), 90, 8)
    assert serwis._pozycja(db, z["id"]) == 2


def test_inny_trening_pilnuje_przerwy_dla_palcow(db):
    serwis.dodaj_makro(db, K, "wspinaczka", "Zima", PON, szablon="krotki")
    serwis.zapisz_wykonanie(db, K, "inny:wspinaczka:Q", PON, time(18), 120, 8, notatka="Skały")
    z = serwis.mezo_na(db, PON)["wspinaczka"]
    assert serwis._pozycja(db, z["id"]) == 0 and "palce" in serwis.historia(db)[0]["obciazenie"]
    assert all(x["typ"] != "Q" for x in rano(db, PON + timedelta(days=1))["pozycje"])
    for zle in ("inny:szachy:Q", "inny:wspinaczka:X", "inny:", ""):
        with pytest.raises(serwis.Blad):
            serwis.zapisz_wykonanie(db, K, zle, PON, time(18), 60, 5)
