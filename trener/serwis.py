"""Operacje aplikacji: łączy bazę z oceną gotowości i silnikiem."""
import json
from datetime import date, datetime, time, timedelta

from . import silnik
from .gotowosc import Ocena, PYTANIA
from .katalog import CECHY, CZESCI_CIALA
from .parametry import DEFINICJE, DOMYSLNE

SZABLONY = {
    "pusty": ("Pusty, mezocykle dodam później", []),
    "klasyczny": ("Wytrzymałość 4 tyg., siła 4, moc 3, wytrzymałość siłowa 3",
                  [("wytrzymalosc", 4), ("sila", 4), ("moc", 3), ("wytrzymalosc_silowa", 3)]),
    "krotki": ("Siła 3 tyg., moc 2, wytrzymałość siłowa 3",
               [("sila", 3), ("moc", 2), ("wytrzymalosc_silowa", 3)]),
}
WYKONANIE = {"plan": "Zgodnie z planem", "zmiana": "Ze zmianami", "przerwany": "Przerwany"}


class Blad(ValueError):
    """Błąd danych od użytkownika, z komunikatem do pokazania."""


def poniedzialek(d):
    return d - timedelta(days=d.weekday())


# --- ustawienia ------------------------------------------------------------------------

def parametry(db):
    p = dict(DOMYSLNE)
    for r in db.execute("SELECT klucz, wartosc FROM ustawienia"):
        if r["klucz"] in p:
            p[r["klucz"]] = type(DOMYSLNE[r["klucz"]])(r["wartosc"])
    return p


def zapisz_parametry(db, wartosci):
    nowe = {}
    for k, v in wartosci.items():
        domyslna, opis, dol, gora, _ = DEFINICJE[k]
        if not dol <= v <= gora:
            raise Blad(f"„{opis}”: podaj wartość od {dol} do {gora}.")
        if isinstance(domyslna, int) and v != int(v):
            raise Blad(f"„{opis}”: podaj liczbę całkowitą.")
        nowe[k] = v
    p = {**DOMYSLNE, **nowe}
    if p["hrv_prog_czerwona"] >= p["hrv_prog_zolta"]:
        raise Blad("Próg czerwonej strefy musi być niższy niż próg żółtej.")
    if not p["w_minus_2"] <= p["w_minus_1"] <= p["w_kalibracja_zielona"]:
        raise Blad("Progi ankiety muszą rosnąć: obniżenie o 2, obniżenie o 1, zielona w kalibracji.")
    if sum(p[f"waga_{k}"] for k in PYTANIA) <= 0:
        raise Blad("Przynajmniej jedna waga ankiety musi być większa od zera.")
    db.execute("DELETE FROM ustawienia")
    db.executemany("INSERT INTO ustawienia VALUES (?, ?)", [(k, v) for k, v in nowe.items() if v != DOMYSLNE[k]])


# --- plan ------------------------------------------------------------------------------

def plany(db):
    """Makrocykle z mezocyklami i wyliczonymi datami."""
    wynik = []
    for m in db.execute("SELECT * FROM makrocykl ORDER BY start, id"):
        m = {**m, "start": date.fromisoformat(m["start"]), "mezo": []}
        kursor = m["start"]
        for z in db.execute("SELECT * FROM mezocykl WHERE makro_id = ? ORDER BY kolejnosc, id", (m["id"],)):
            z = {**z, "kolejka": json.loads(z["kolejka"]), "start": kursor, "dyscyplina": m["dyscyplina"]}
            kursor += timedelta(weeks=z["tygodnie"])
            z["koniec"] = kursor - timedelta(days=1)
            m["mezo"].append(z)
        m["koniec"] = max(kursor, m["start"] + timedelta(weeks=1)) - timedelta(days=1)
        wynik.append(m)
    return wynik


def mezo_na(db, dzien):
    """{dyscyplina: mezocykl} obowiązujące danego dnia."""
    return {z["dyscyplina"]: z for m in plany(db) for z in m["mezo"] if z["start"] <= dzien <= z["koniec"]}


def _bez_nakladania(db):
    ostatni = {}
    for m in plany(db):
        poprz = ostatni.get(m["dyscyplina"])
        if poprz and m["start"] <= poprz["koniec"]:
            raise Blad(f"Makrocykle „{poprz['nazwa']}” i „{m['nazwa']}” tej samej dyscypliny nakładają się na siebie.")
        ostatni[m["dyscyplina"]] = m


def dodaj_makro(db, katalog, dyscyplina, nazwa, start, cel="", szablon="pusty"):
    if dyscyplina not in katalog.dyscypliny or szablon not in SZABLONY:
        raise Blad("Wybierz dyscyplinę i szablon z listy.")
    if not nazwa.strip():
        raise Blad("Podaj nazwę makrocyklu.")
    mid = db.execute("INSERT INTO makrocykl (dyscyplina, nazwa, start, cel) VALUES (?, ?, ?, ?)",
                     (dyscyplina, nazwa.strip(), poniedzialek(start).isoformat(), cel.strip())).lastrowid
    pula = katalog.dyscypliny[dyscyplina]["domyslnie"]
    for cecha, tygodnie in SZABLONY[szablon][1]:
        zapisz_mezo(db, katalog, mid, None, CECHY[cecha], cecha, tygodnie, pula["q"], pula["e"], pula["r"], [])
    _bez_nakladania(db)
    return mid


def zapisz_mezo(db, katalog, makro_id, mezo_id, nazwa, cecha, tygodnie, q, e, r, kolejka):
    makro = db.execute("SELECT dyscyplina FROM makrocykl WHERE id = ?", (makro_id,)).fetchone()
    if not makro:
        raise Blad("Nie ma takiego makrocyklu.")
    if cecha not in CECHY:
        raise Blad("Wybierz akcent mezocyklu z listy.")
    if not 1 <= tygodnie <= 26:
        raise Blad("Mezocykl może trwać od 1 do 26 tygodni.")
    if not all(0 <= x <= 14 for x in (q, e, r)):
        raise Blad("Liczba sesji w tygodniu musi być od 0 do 14.")
    dostepne = katalog.lista(makro["dyscyplina"], "Q")
    wybrane = [s["id"] for s in dostepne if s["id"] in kolejka] or [s["id"] for s in dostepne if s["cecha"] == cecha]
    if not wybrane:
        raise Blad("Katalog tej dyscypliny nie ma sesji jakościowych z tym akcentem.")
    dane = (nazwa.strip() or CECHY[cecha], cecha, tygodnie, q, e, r, json.dumps(wybrane))
    if mezo_id:
        db.execute("UPDATE mezocykl SET nazwa=?, cecha=?, tygodnie=?, q=?, e=?, r=?, kolejka=? WHERE id=? AND makro_id=?",
                   (*dane, mezo_id, makro_id))
        db.execute("DELETE FROM czeka WHERE mezo_id = ?", (mezo_id,))
    else:
        nr = db.execute("SELECT COALESCE(MAX(kolejnosc), 0) + 1 FROM mezocykl WHERE makro_id = ?", (makro_id,)).fetchone()[0]
        db.execute("INSERT INTO mezocykl (nazwa, cecha, tygodnie, q, e, r, kolejka, makro_id, kolejnosc) "
                   "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (*dane, makro_id, nr))
    _bez_nakladania(db)


def przesun_mezo(db, mezo_id, kierunek):
    z = db.execute("SELECT * FROM mezocykl WHERE id = ?", (mezo_id,)).fetchone()
    if not z:
        return
    znak, porz = ("<", "DESC") if kierunek == "wyzej" else (">", "ASC")
    s = db.execute(f"SELECT * FROM mezocykl WHERE makro_id = ? AND kolejnosc {znak} ? ORDER BY kolejnosc {porz} LIMIT 1",
                   (z["makro_id"], z["kolejnosc"])).fetchone()
    if s:
        db.execute("UPDATE mezocykl SET kolejnosc = ? WHERE id = ?", (s["kolejnosc"], z["id"]))
        db.execute("UPDATE mezocykl SET kolejnosc = ? WHERE id = ?", (z["kolejnosc"], s["id"]))


# --- kolejka sesji jakościowych --------------------------------------------------------

def _pozycja(db, mezo_id):
    return db.execute("SELECT COUNT(*) FROM kolejka_zdarzenie WHERE mezo_id = ?", (mezo_id,)).fetchone()[0]


def glowa(db, mezo):
    return mezo["kolejka"][_pozycja(db, mezo["id"]) % len(mezo["kolejka"])]


def _przeterminuj(db, mezo, dzien, p):
    """Sesja czekająca zbyt długo przepada. Zwraca jej id albo None."""
    poz = _pozycja(db, mezo["id"])
    c = db.execute("SELECT * FROM czeka WHERE mezo_id = ? AND pozycja = ?", (mezo["id"], poz)).fetchone()
    if not c or (dzien - date.fromisoformat(c["od"])).days < p["q_przepada_dni"]:
        return None
    sesja = glowa(db, mezo)
    db.execute("INSERT INTO kolejka_zdarzenie (mezo_id, sesja, powod, data) VALUES (?, ?, 'przepadla', ?)",
               (mezo["id"], sesja, dzien.isoformat()))
    return sesja


def _oznacz_czekanie(db, mezo, dzien):
    poz = _pozycja(db, mezo["id"])
    c = db.execute("SELECT pozycja FROM czeka WHERE mezo_id = ?", (mezo["id"],)).fetchone()
    if not c or c["pozycja"] != poz:
        db.execute("INSERT OR REPLACE INTO czeka VALUES (?, ?, ?)", (mezo["id"], poz, dzien.isoformat()))


# --- poranek i trening dnia ------------------------------------------------------------

def poranki(db):
    return {date.fromisoformat(r["data"]): {**r, "bol": json.loads(r["bol"]), "choroba": bool(r["choroba"])}
            for r in db.execute("SELECT * FROM poranek ORDER BY data")}


def ocena(db, dzien):
    w = poranki(db)
    return Ocena(w, parametry(db)).dzien(dzien) if dzien in w else None


def zapisz_poranek(db, dzien, rmssd, odpowiedzi, bol, choroba, czas, sen_h=None, notatka=""):
    if rmssd is not None and not 3 <= rmssd <= 300:
        raise Blad("HRV (rMSSD) powinno mieścić się między 3 a 300 ms.")
    if any(odpowiedzi.get(k) not in range(1, 6) for k in PYTANIA):
        raise Blad("Odpowiedz na wszystkie cztery pytania ankiety.")
    if not 0 <= czas <= 960:
        raise Blad("Dostępny czas podaj w minutach, od 0 do 960.")
    if sen_h is not None and not 0 <= sen_h <= 24:
        raise Blad("Liczba godzin snu musi być od 0 do 24.")
    bol = {m: s for m, s in bol.items() if m in CZESCI_CIALA and s in ("lekki", "wyrazny")}
    db.execute("INSERT OR REPLACE INTO poranek (data, rmssd, sen, miesnie, energia, stres, bol, choroba, sen_h, notatka, czas) "
               "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
               (dzien.isoformat(), rmssd, *(odpowiedzi[k] for k in PYTANIA), json.dumps(bol), int(choroba),
                sen_h, notatka.strip(), czas))


def historia(db, od=None, malejaco=False):
    r = db.execute("SELECT * FROM historia WHERE data >= ? ORDER BY data" + (" DESC, koniec DESC, id DESC" if malejaco else ", koniec, id"),
                   ((od or date.min).isoformat(),))
    return [{**h, "data": date.fromisoformat(h["data"]), "koniec": datetime.fromisoformat(h["koniec"]),
             "obciazenie": json.loads(h["obciazenie"])} for h in r]


def uloz_trening(db, katalog, dzien, teraz, czas=None):
    """Układa i zapisuje trening dnia na podstawie zapisanego poranka."""
    wpisy, p = poranki(db), parametry(db)
    if dzien not in wpisy:
        raise Blad("Najpierw wypełnij poranny wpis.")
    czas = wpisy[dzien]["czas"] if czas is None else czas
    if not 0 <= czas <= 960:
        raise Blad("Dostępny czas podaj w minutach, od 0 do 960.")
    o = Ocena(wpisy, p).dzien(dzien)
    mezo, dyscypliny, przepadle = mezo_na(db, dzien), [], []
    for d, z in mezo.items():
        if d not in katalog.dyscypliny:
            continue
        if stara := _przeterminuj(db, z, dzien, p):
            przepadle.append(f"„{katalog.sesje[stara]['nazwa'] if stara in katalog.sesje else stara}” czekała "
                             f"{p['q_przepada_dni']} dni i przepada. Kolejka idzie dalej.")
        dyscypliny.append({"id": d, "q": z["q"], "e": z["e"], "r": z["r"], "glowa": glowa(db, z)})
    przypiete = {date.fromisoformat(r["data"]): r["sesja"] for r in db.execute("SELECT * FROM przypieta")}
    w = silnik.uloz(dzien, teraz, czas, o, wpisy[dzien], dyscypliny,
                    historia(db, dzien - timedelta(days=60)), przypiete, katalog, p)
    w["powody"] = przepadle + w["powody"]
    # Zaproponowana albo odłożona Q zaczyna czekać; po wykonaniu kolejka i tak rusza dalej.
    ruszone = set(w["odlozone"])
    for poz in w["pozycje"]:
        if poz["typ"] == "Q" and poz["dyscyplina"] in mezo:
            ruszone.add(glowa(db, mezo[poz["dyscyplina"]]))
    for d in dyscypliny:
        if d["glowa"] in ruszone:
            _oznacz_czekanie(db, mezo[d["id"]], dzien)
    db.execute("INSERT OR REPLACE INTO trening VALUES (?, ?)", (dzien.isoformat(), json.dumps(w, ensure_ascii=False)))
    return w


def trening(db, dzien):
    r = db.execute("SELECT wynik FROM trening WHERE data = ?", (dzien.isoformat(),)).fetchone()
    return json.loads(r["wynik"]) if r else None


def zapisz_wykonanie(db, katalog, sesja_id, dzien, godzina: time, minuty, rpe, wykonanie="plan", notatka=""):
    s = katalog.sesje.get(sesja_id)
    if not s or wykonanie not in WYKONANIE:
        raise Blad("Wybierz sesję z listy.")
    if not 1 <= minuty <= 960 or not 1 <= rpe <= 10:
        raise Blad("Podaj czas od 1 do 960 minut i RPE od 1 do 10.")
    hid = db.execute(
        "INSERT INTO historia (data, koniec, sesja, nazwa, dyscyplina, typ, cecha, obciazenie, minuty, rpe, wykonanie, notatka) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (dzien.isoformat(), datetime.combine(dzien, godzina).isoformat(), s["id"], s["nazwa"], s["dyscyplina"], s["typ"],
         s["cecha"], json.dumps(s["obciazenie"]), minuty, rpe, wykonanie, notatka.strip())).lastrowid
    mezo = mezo_na(db, dzien).get(s["dyscyplina"])
    if s["typ"] == "Q" and mezo:
        g = katalog.sesje.get(glowa(db, mezo))
        if g and (s["id"] == g["id"] or (s["zamiennik"] and s["cecha"] == g["cecha"])):
            db.execute("INSERT INTO kolejka_zdarzenie (mezo_id, sesja, powod, data, historia_id) VALUES (?, ?, 'zrobiona', ?, ?)",
                       (mezo["id"], g["id"], dzien.isoformat(), hid))
    return hid


def tydzien(db, katalog, dzien):
    """Zrobione i zaplanowane sesje bieżącego tygodnia według dyscyplin."""
    hist = [h for h in historia(db, poniedzialek(dzien)) if h["data"] <= poniedzialek(dzien) + timedelta(days=6)]
    wynik = []
    for d, z in mezo_na(db, dzien).items():
        if d not in katalog.dyscypliny:
            continue
        licz = {t: sum(1 for h in hist if h["dyscyplina"] == d and h["typ"] == t) for t in "QER"}
        g = katalog.sesje.get(glowa(db, z))
        wynik.append({"id": d, "nazwa": katalog.dyscypliny[d]["nazwa"], "mezo": z, "nr": (dzien - z["start"]).days // 7 + 1,
                      "typy": [(t, licz[t], z[t.lower()]) for t in "QER" if z[t.lower()] or licz[t]],
                      "nastepna": g["nazwa"] if g else None})
    return wynik
