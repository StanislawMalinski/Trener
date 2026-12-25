"""Operacje aplikacji: łączy bazę z oceną gotowości i silnikiem."""
import json
from collections import Counter
from datetime import date, datetime, time, timedelta

from . import bloki, silnik
from .bloki import Blad
from .gotowosc import Ocena, PYTANIA
from .katalog import CECHY, CZESCI_CIALA, MIEJSCA, TYPY
from .parametry import DEFINICJE, DOMYSLNE

SZABLONY = {
    "pusty": ("Pusty, mezocykle dodam później", []),
    "klasyczny": ("Wytrzymałość 4 tyg., siła 4, moc 3, wytrzymałość siłowa 3",
                  [("wytrzymalosc", 4), ("sila", 4), ("moc", 3), ("wytrzymalosc_silowa", 3)]),
    "krotki": ("Siła 3 tyg., moc 2, wytrzymałość siłowa 3",
               [("sila", 3), ("moc", 2), ("wytrzymalosc_silowa", 3)]),
}
WYKONANIE = {"plan": "Zgodnie z planem", "zmiana": "Ze zmianami", "przerwany": "Przerwany"}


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
        m = {**m, "start": date.fromisoformat(m["start"]), "uklad": json.loads(m["uklad"]), "mezo": []}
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
    pula = katalog.dyscypliny[dyscyplina]["domyslnie"]
    uklad = [{"typ": "mezo", "cecha": cecha, "tygodnie": tygodnie, **pula} for cecha, tygodnie in SZABLONY[szablon][1]]
    mid = db.execute("INSERT INTO makrocykl (dyscyplina, nazwa, start) VALUES (?, '', ?)",
                     (dyscyplina, start.isoformat())).lastrowid
    zapisz_makro(db, katalog, mid, nazwa, start, cel, uklad)
    return mid


def zapisz_makro(db, katalog, makro_id, nazwa, start, cel, uklad):
    """Zapisuje układ blokowy i rozwija go na mezocykle. Mezocykl z tym samym kluczem zachowuje postęp kolejki."""
    makro = db.execute("SELECT dyscyplina FROM makrocykl WHERE id = ?", (makro_id,)).fetchone()
    if not makro or makro["dyscyplina"] not in katalog.dyscypliny:
        raise Blad("Nie ma takiego makrocyklu.")
    nazwa, cel = str(nazwa).strip()[:80], str(cel).strip()[:200]
    if not nazwa:
        raise Blad("Podaj nazwę makrocyklu.")
    uklad = bloki.uklad(uklad, CECHY, {s["id"]: s for s in katalog.lista(makro["dyscyplina"], "Q")})
    db.execute("UPDATE makrocykl SET nazwa = ?, start = ?, cel = ?, uklad = ? WHERE id = ?",
               (nazwa, poniedzialek(start).isoformat(), cel, json.dumps(uklad, ensure_ascii=False), makro_id))
    stare = {r["klucz"]: r for r in db.execute("SELECT id, klucz, kolejka FROM mezocykl WHERE makro_id = ?", (makro_id,))}
    wystapienia = Counter()
    for nr, z in enumerate(bloki.rozwin(uklad)):
        klucz = f"{z['k']}#{wystapienia[z['k']]}"
        wystapienia[z["k"]] += 1
        kolejka = json.dumps([s["sesja"] for s in bloki.rozwin(z["bloki"])])
        dane = (nr, *(z[p] for p in ("nazwa", "cecha", "tygodnie", "q", "e", "r")), kolejka)
        if stary := stare.pop(klucz, None):
            db.execute("UPDATE mezocykl SET kolejnosc=?, nazwa=?, cecha=?, tygodnie=?, q=?, e=?, r=?, kolejka=? WHERE id=?",
                       (*dane, stary["id"]))
            if stary["kolejka"] != kolejka:
                db.execute("DELETE FROM czeka WHERE mezo_id = ?", (stary["id"],))
        else:
            db.execute("INSERT INTO mezocykl (kolejnosc, nazwa, cecha, tygodnie, q, e, r, kolejka, makro_id, klucz) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (*dane, makro_id, klucz))
    db.executemany("DELETE FROM mezocykl WHERE id = ?", [(r["id"],) for r in stare.values()])
    _bez_nakladania(db)


# --- własne sesje ----------------------------------------------------------------------

def wlasne_sesje(db):
    return [{**json.loads(r["dane"]), "id": r["id"]} for r in db.execute("SELECT * FROM sesja ORDER BY rowid")]


def _uzyta(db, sesja_id, dzis):
    if db.execute("SELECT 1 FROM przypieta WHERE sesja = ? AND data >= ?", (sesja_id, dzis.isoformat())).fetchone():
        return "jest przypięta do dnia"
    for m in plany(db):
        if any(sesja_id in z["kolejka"] for z in m["mezo"]):
            return f"jest w kolejce makrocyklu „{m['nazwa']}”"
    return None


def zapisz_sesje(db, katalog, sesja_id, dane, dzis):
    """Nowa sesja (sesja_id None) albo zmiana istniejącej, także wbudowanej. Zwraca id."""
    stara = katalog.sesje.get(sesja_id)
    if sesja_id and not stara:
        raise Blad("Nie ma takiej sesji.")
    if not isinstance(dane, dict):
        raise Blad("Dane sesji są uszkodzone. Odśwież stronę i spróbuj ponownie.")
    s = {"nazwa": bloki.tekst(dane, "nazwa", 80), "dyscyplina": stara["dyscyplina"] if stara else dane.get("dyscyplina"),
         "typ": dane.get("typ"), "cecha": dane.get("cecha") or None, "miejsce": dane.get("miejsce"),
         "rpe": bloki.liczba(dane, "rpe", "Planowane RPE", 1, 10)}
    if not s["nazwa"]:
        raise Blad("Podaj nazwę sesji.")
    if s["dyscyplina"] not in katalog.dyscypliny or s["typ"] not in TYPY or s["miejsce"] not in MIEJSCA:
        raise Blad("Wybierz dyscyplinę, typ i miejsce z listy.")
    if s["cecha"] not in (None, *CECHY) or (s["typ"] == "Q" and not s["cecha"]):
        raise Blad("Sesja jakościowa potrzebuje akcentu: wytrzymałość, siła, moc albo wytrzymałość siłowa.")
    s["zamiennik"] = s["typ"] == "Q" and bool(dane.get("zamiennik"))
    s["na_czerwona"] = s["typ"] == "E" and bool(dane.get("na_czerwona"))
    for pole in ("obciazenie", "bol"):
        s[pole] = [m for m in CZESCI_CIALA if m in (dane.get(pole) or [])]
    s["bloki"] = bloki.tresc(dane.get("bloki"))
    if stara and (stara["typ"], stara["zamiennik"]) != (s["typ"], s["zamiennik"]) and (gdzie := _uzyta(db, sesja_id, dzis)):
        raise Blad(f"Nie można zmienić typu tej sesji, bo {gdzie}. Najpierw ją stamtąd usuń albo zapisz kopię.")
    sesja_id = sesja_id or f"u-{bloki.nowy_klucz()}"
    db.execute("INSERT INTO sesja VALUES (?, ?) ON CONFLICT (id) DO UPDATE SET dane = excluded.dane",
               (sesja_id, json.dumps(s, ensure_ascii=False)))
    return sesja_id


def usun_sesje(db, katalog, sesja_id, dzis):
    """Usuwa własną sesję albo przywraca wbudowaną do wersji z pliku."""
    oryginal, obecna = katalog.wbudowane.get(sesja_id), katalog.sesje.get(sesja_id)
    zmienia_typ = oryginal and obecna and (oryginal["typ"], oryginal["zamiennik"]) != (obecna["typ"], obecna["zamiennik"])
    if (not oryginal or zmienia_typ) and (gdzie := _uzyta(db, sesja_id, dzis)):
        raise Blad(f"Nie można usunąć tej sesji, bo {gdzie}. Najpierw ją stamtąd usuń.")
    db.execute("DELETE FROM sesja WHERE id = ?", (sesja_id,))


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


def inny_trening(katalog, sesja_id):
    """Trening spoza katalogu: „inny:dyscyplina:typ”. Obciąża te same partie co sesje tego typu, żeby zachować przerwy."""
    _, _, reszta = sesja_id.partition("inny:")
    d, _, typ = reszta.partition(":")
    if d not in katalog.dyscypliny or typ not in TYPY:
        return None
    partie = {m for s in katalog.sesje.values() if (s["dyscyplina"], s["typ"]) == (d, typ) for m in s["obciazenie"]}
    return {"id": sesja_id, "nazwa": f"Inna sesja: {katalog.dyscypliny[d]['nazwa'].lower()} ({TYPY[typ]})", "dyscyplina": d, "typ": typ,
            "cecha": None, "zamiennik": False, "obciazenie": [m for m in CZESCI_CIALA if m in partie]}


def zapisz_wykonanie(db, katalog, sesja_id, dzien, godzina: time, minuty, rpe, wykonanie="plan", notatka=""):
    s = katalog.sesje.get(sesja_id) or inny_trening(katalog, sesja_id)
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
    if s["typ"] == "Q" and mezo and _zalicz(db, katalog, mezo, s, dzien, hid):
        # Przy uzupełnianiu wstecz późniejsze sesje mogły zostać zapisane wcześniej i dopiero teraz pasują do kolejki.
        for h in db.execute(
                "SELECT * FROM historia h WHERE dyscyplina = ? AND typ = 'Q' AND data <= ? AND (koniec, id) > (SELECT koniec, id FROM historia WHERE id = ?) "
                "AND NOT EXISTS (SELECT 1 FROM kolejka_zdarzenie WHERE historia_id = h.id) ORDER BY koniec, id",
                (s["dyscyplina"], mezo["koniec"].isoformat(), hid)).fetchall():
            if pozniejsza := katalog.sesje.get(h["sesja"]):
                _zalicz(db, katalog, mezo, pozniejsza, date.fromisoformat(h["data"]), h["id"])
    return hid


def _zalicz(db, katalog, mezo, s, dzien, hid):
    """Przesuwa kolejkę, jeśli sesja jest jej głową albo zamiennikiem głowy."""
    g = katalog.sesje.get(glowa(db, mezo))
    if not g or not (s["id"] == g["id"] or (s["zamiennik"] and s["cecha"] == g["cecha"])):
        return False
    db.execute("INSERT INTO kolejka_zdarzenie (mezo_id, sesja, powod, data, historia_id) VALUES (?, ?, 'zrobiona', ?, ?)",
               (mezo["id"], g["id"], dzien.isoformat(), hid))
    return True


def odswiez_dzis(db, katalog, teraz):
    """Po zmianie historii układa dzisiejszy trening od nowa, o ile nic dziś jeszcze nie zrobiono. True, gdy się zmienił."""
    dzis = teraz.date()
    stary = trening(db, dzis)
    if not stary or any(h["data"] == dzis for h in historia(db, dzis)):
        return False
    return uloz_trening(db, katalog, dzis, teraz, stary["czas"])["pozycje"] != stary["pozycje"]


def dni_tygodnia(db, katalog, dzien, dzis):
    """Dni tygodnia do dziś włącznie: zapisane treningi i sesje zaproponowane, których nie zapisano."""
    pon, wynik = poniedzialek(dzien), []
    hist = historia(db, pon)
    for d in (pon + timedelta(days=i) for i in range(7)):
        if d > dzis:
            break
        zrobione = [h for h in hist if h["data"] == d]
        propozycje = [x for x in (trening(db, d) or {"pozycje": []})["pozycje"]
                      if x["sesja"] in katalog.sesje and x["sesja"] not in {h["sesja"] for h in zrobione}]
        wynik.append({"data": d, "zrobione": zrobione, "propozycje": propozycje})
    return wynik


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
