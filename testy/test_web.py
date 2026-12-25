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
    assert "Edytor makrocyklu" in k.post("/makro", data=MAKRO).text
    assert "Akcent: siła" in k.get("/plan").text
    r = k.post("/poranek", data=RANO)
    assert "Strefa zielona" in r.text and "Max hangs i boulder na limicie" in r.text
    assert "<b>10 s</b> Zwis blisko maksimum" in r.text and "4:50 min" in r.text
    r = k.post("/wykonanie", data={"sesja": "w-sila-hangs", "data": "2026-12-23", "skad": "dzis", "koniec": "18:30",
                                   "minuty": "118", "rpe": "8", "wykonanie": "plan", "notatka": "<b>ok</b>"})
    assert "Na dziś wystarczy" in r.text and "Boulder siłowy na stromym" in r.text
    r = k.get("/historia")
    assert "944" in r.text and "&lt;b&gt;ok" in r.text and "65,5" in r.text
    assert k.get("/kopia").content.startswith(b"SQLite format 3")


def test_edytor_makrocyklu(k):
    k.post("/makro", data=MAKRO)
    assert "data-edytor" in k.get("/makro/1/edytor").text
    mezo = {"typ": "mezo", "k": "a", "nazwa": "Moc krótka", "cecha": "moc", "tygodnie": 2, "q": 2, "e": 1, "r": 0, "bloki": []}
    dane = {"nazwa": "Wiosna", "start": "2026-12-23", "cel": "", "bloki": [{"typ": "petla", "k": "p", "serie": 3, "bloki": [mezo]}]}
    assert k.post("/makro/1/edytor", json=dane).json() == {"adres": "/plan"}
    assert k.get("/plan").text.count("<strong>Moc krótka</strong>") == 3
    r = k.post("/makro/1/edytor", json={**dane, "bloki": [{**mezo, "tygodnie": 0}]})
    assert r.status_code == 400 and r.json()["klucz"] == "a" and "Tygodnie" in r.json()["blad"]
    r = k.post("/makro/1/edytor", content="[", headers={"content-type": "application/json"})
    assert r.status_code == 400 and r.json()["blad"]
    assert k.post("/makro/1/edytor", json=dane, headers={"origin": "https://zla.example"}).status_code == 403
    r = k.post("/przypnij", data={"data": "2026-12-26", "sesja": "w-wyt-drogi"})
    assert "Drogi ciągłe z liną" in r.text
    assert k.post("/makro/1/usun").status_code == 200


def test_edytor_sesji_zmienia_trening_dnia(k):
    k.post("/makro", data=MAKRO)
    sesja = {"nazwa": "Moje zwisy", "typ": "Q", "cecha": "sila", "miejsce": "boulderownia", "rpe": 8, "obciazenie": ["palce"], "bol": ["palce"],
             "bloki": [{"typ": "petla", "rodzaj": "glowna", "nazwa": "Zwisy", "serie": 3, "bloki": [
                 {"typ": "petla", "serie": 6, "bloki": [{"typ": "krok", "nazwa": "Zwis <7 s>", "s": 7}, {"typ": "przerwa", "s": 3}]},
                 {"typ": "przerwa", "s": 180}]}]}
    assert k.post("/sesje/w-sila-hangs", json=sesja).status_code == 200
    r = k.post("/poranek", data=RANO).text
    assert "Moje zwisy" in r and "Powtórz 6 ×" in r and "Zwis &lt;7 s&gt;" in r
    assert "Zmieniona" in k.get("/sesje").text and "data-edytor" in k.get("/sesje/w-sila-hangs").text
    assert "Moje zwisy" not in k.post("/sesje/w-sila-hangs/usun").text
    assert k.post("/sesje", json={**sesja, "dyscyplina": "wspinaczka"}).status_code == 200
    assert "Własna" in k.get("/sesje").text
    assert k.post("/sesje", json={**sesja, "dyscyplina": "wspinaczka", "bloki": []}).status_code == 400
    assert k.get("/sesje/nowa?dyscyplina=ergometr").status_code == 200 and k.get("/sesje/nowa?z=w-sila-hangs").status_code == 200
    assert k.get("/sesje/nie-ma").status_code == 400


@pytest.mark.parametrize("zmiana", [{"rmssd": "abc"}, {"rmssd": "nan"}, {"czas": ""}, {"czas": "-5"}, {"sen": "9"}, {"sen": ""}, {"data": "jutro"}, {"data": "2026-12-24"}])
def test_bledne_dane_daja_komunikat(k, zmiana):
    r = k.post("/poranek", data={**RANO, **zmiana})
    assert r.status_code == 400 and "Nie zapisano" in r.text


def test_uzupelnianie_historii(k):
    k.post("/makro", data=MAKRO)
    assert "Max hangs i boulder na limicie" in k.post("/poranek", data=RANO).text
    r = k.get("/uzupelnij").text
    assert "Zapisz zaproponowany: Max hangs" in r and 'id="d-2026-12-21"' in r and 'id="d-2026-12-24"' not in r
    dawny = {"skad": "uzupelnij", "koniec": "", "minuty": "100", "rpe": "8"}
    # wczorajsza sesja jakościowa zmienia dzisiejszy trening
    r = k.post("/wykonanie", data={**dawny, "sesja": "w-sila-hangs", "data": "2026-12-22"})
    assert r.status_code == 200 and "Zmieniło to dzisiejszy trening" in r.text and "100 min, RPE 8" in r.text
    assert "palce potrzebują 48 h" in k.get("/").text
    # trening sprzed roku jest widoczny w historii, a dzisiejszego nie zmienia
    r = k.post("/wykonanie", data={**dawny, "sesja": "inny:wspinaczka:E", "data": "2025-06-10", "notatka": "Jura"})
    assert "Zmieniło to" not in r.text and "Jura" in r.text and "Następny tydzień" in r.text
    assert "10.06.2025" in k.get("/historia").text
    # usunięcie pomyłki przywraca poprzednią propozycję
    k.post("/historia/1/usun")
    assert "palce potrzebują 48 h" not in k.get("/").text
    assert k.post("/wykonanie", data={**dawny, "sesja": "w-e-arc", "data": "2026-12-24"}).status_code == 400
    assert k.post("/wykonanie", data={**dawny, "sesja": "w-e-arc", "data": "2026-12-23"}).status_code == 400
    assert k.get("/uzupelnij?d=0001-01-01").status_code == 400 and k.get("/uzupelnij?d=9999-12-31").status_code == 200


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
