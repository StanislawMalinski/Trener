from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from trener import web

RANO = {"data": "2026-12-23", "rmssd": "65,5", "czas": "180", "sen": "4", "miesnie": "4", "energia": "4", "stres": "4"}
MAKRO = {"dyscyplina": "wspinaczka", "nazwa": "Zima", "start": "2026-12-21", "szablon": "krotki"}


@pytest.fixture
def k(tmp_path, monkeypatch):
    monkeypatch.setenv("TRENER_DANE", str(tmp_path))
    monkeypatch.delenv("TRENER_HASLO", raising=False)
    monkeypatch.setattr(web, "teraz", lambda: datetime(2026, 12, 23, 7, 0))
    with TestClient(web.app) as klient:
        yield klient


def test_caly_dzien(k):
    assert "Poranny wpis" in k.get("/").text
    assert "Siła" in k.post("/makro", data=MAKRO).text
    r = k.post("/poranek", data=RANO)
    assert "Strefa zielona" in r.text and "Max hangs i boulder na limicie" in r.text
    r = k.post("/wykonanie", data={"sesja": "w-sila-hangs", "data": "2026-12-23", "skad": "dzis", "koniec": "18:30",
                                   "minuty": "118", "rpe": "8", "wykonanie": "plan", "notatka": "<b>ok</b>"})
    assert "Na dziś wystarczy" in r.text and "Boulder siłowy na stromym" in r.text
    r = k.get("/historia")
    assert "944" in r.text and "&lt;b&gt;ok" in r.text and "65,5" in r.text
    assert k.get("/kopia").content.startswith(b"SQLite format 3")


def test_edycja_planu(k):
    k.post("/makro", data=MAKRO)
    assert "Kolejka sesji" in k.get("/makro/1/mezo/1").text
    r = k.post("/makro/1/mezo/1", data={"cecha": "moc", "tygodnie": "2", "nazwa": "Moc krótka", "q": "2", "e": "1", "r": "0"})
    assert "Moc krótka" in r.text
    k.post("/mezo/1/przesun", data={"kierunek": "nizej"})
    k.post("/mezo/2/usun")
    r = k.post("/przypnij", data={"data": "2026-12-26", "sesja": "w-wyt-drogi"})
    assert "Drogi ciągłe z liną" in r.text
    assert k.post("/makro/1/usun").status_code == 200


@pytest.mark.parametrize("zmiana", [{"rmssd": "abc"}, {"rmssd": "nan"}, {"czas": ""}, {"czas": "-5"}, {"sen": "9"}, {"sen": ""}, {"data": "jutro"}, {"data": "2026-12-24"}])
def test_bledne_dane_daja_komunikat(k, zmiana):
    r = k.post("/poranek", data={**RANO, **zmiana})
    assert r.status_code == 400 and "Nie zapisano" in r.text


def test_ustawienia(k):
    from trener.parametry import DOMYSLNE
    assert k.post("/ustawienia", data={**DOMYSLNE, "dojazd_lina": 40}).status_code == 200
    assert 'name="dojazd_lina" value="40"' in k.get("/ustawienia").text
    k.post("/ustawienia", data={"domyslne": "1"})
    assert 'name="dojazd_lina" value="50"' in k.get("/ustawienia").text


def test_haslo_i_obce_formularze(k, monkeypatch):
    assert k.post("/przelicz", data={"czas": "60"}, headers={"origin": "https://zla.example"}).status_code == 403
    monkeypatch.setenv("TRENER_HASLO", "tajne")
    assert k.get("/").status_code == 401 and k.get("/", auth=("x", "zle")).status_code == 401
    assert k.get("/plan", auth=("x", "tajne")).status_code == 200
    assert k.get("/zdrowie").status_code == 200
