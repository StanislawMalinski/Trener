"""SQLite: schemat i połączenie."""
import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

WERSJA = 3
SCHEMAT = """
CREATE TABLE ustawienia (klucz TEXT PRIMARY KEY, wartosc REAL NOT NULL);
CREATE TABLE makrocykl (
    id INTEGER PRIMARY KEY, dyscyplina TEXT NOT NULL, nazwa TEXT NOT NULL,
    start TEXT NOT NULL, cel TEXT NOT NULL DEFAULT '', uklad TEXT NOT NULL DEFAULT '[]');
-- Układ makrocyklu to bloki i pętle. Wiersze mezocykl to ten układ po rozwinięciu, po jednym na każdy obieg pętli;
-- klucz to „klucz bloku#numer wystąpienia”.
CREATE TABLE mezocykl (
    id INTEGER PRIMARY KEY, makro_id INTEGER NOT NULL REFERENCES makrocykl(id) ON DELETE CASCADE,
    kolejnosc INTEGER NOT NULL, nazwa TEXT NOT NULL, cecha TEXT NOT NULL, tygodnie INTEGER NOT NULL,
    q INTEGER NOT NULL, e INTEGER NOT NULL, r INTEGER NOT NULL, kolejka TEXT NOT NULL,
    klucz TEXT NOT NULL DEFAULT '');
CREATE TABLE poranek (
    data TEXT PRIMARY KEY, rmssd REAL, sen INTEGER NOT NULL, miesnie INTEGER NOT NULL,
    energia INTEGER NOT NULL, stres INTEGER NOT NULL, bol TEXT NOT NULL, choroba INTEGER NOT NULL,
    sen_h REAL, notatka TEXT NOT NULL DEFAULT '', czas INTEGER NOT NULL);
CREATE TABLE trening (data TEXT PRIMARY KEY, wynik TEXT NOT NULL);
CREATE TABLE historia (
    id INTEGER PRIMARY KEY, data TEXT NOT NULL, koniec TEXT NOT NULL, sesja TEXT NOT NULL, nazwa TEXT NOT NULL,
    dyscyplina TEXT NOT NULL, typ TEXT NOT NULL, cecha TEXT, obciazenie TEXT NOT NULL,
    minuty INTEGER NOT NULL, rpe INTEGER NOT NULL, wykonanie TEXT NOT NULL, notatka TEXT NOT NULL DEFAULT '');
CREATE INDEX historia_data ON historia(data);
-- Pozycja w kolejce Q mezocyklu to liczba zdarzeń. Usunięcie treningu cofa kolejkę.
CREATE TABLE kolejka_zdarzenie (
    id INTEGER PRIMARY KEY, mezo_id INTEGER NOT NULL REFERENCES mezocykl(id) ON DELETE CASCADE,
    sesja TEXT NOT NULL, powod TEXT NOT NULL, data TEXT NOT NULL,
    historia_id INTEGER REFERENCES historia(id) ON DELETE CASCADE);
CREATE TABLE czeka (
    mezo_id INTEGER PRIMARY KEY REFERENCES mezocykl(id) ON DELETE CASCADE,
    pozycja INTEGER NOT NULL, od TEXT NOT NULL);
CREATE TABLE przypieta (data TEXT PRIMARY KEY, sesja TEXT NOT NULL);
-- Sesje dodane lub zmienione w edytorze. To samo id co w pliku dyscypliny zastępuje sesję z pliku.
CREATE TABLE sesja (id TEXT PRIMARY KEY, dane TEXT NOT NULL);
"""
# Wyniki, które opisują zaawansowanie zawodnika. Zostają wszystkie, a liczy się najnowszy.
POMIAR = """CREATE TABLE pomiar (
    data TEXT NOT NULL, wyznacznik TEXT NOT NULL, wartosc TEXT NOT NULL, PRIMARY KEY (data, wyznacznik))"""


def sciezka():
    return Path(os.environ.get("TRENER_DANE", "dane")) / "trener.db"


@contextmanager
def polaczenie(plik=None):
    """Jedna transakcja: zatwierdzana na końcu, wycofywana przy wyjątku."""
    plik = Path(plik or sciezka())
    plik.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(plik, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def _kopia(db, wersja):
    """Kopia obok bazy, zanim zmieni się jej schemat."""
    plik = db.execute("PRAGMA database_list").fetchone()["file"]
    cel = sqlite3.connect(f"{plik}.wersja-{wersja}")
    try:
        db.backup(cel)
    finally:
        cel.close()


def _z_1_do_2(db):
    """Układ blokowy: dotychczasowe mezocykle stają się sekwencją bloków, z zachowanym postępem kolejek."""
    db.execute("ALTER TABLE makrocykl ADD COLUMN uklad TEXT NOT NULL DEFAULT '[]'")
    db.execute("ALTER TABLE mezocykl ADD COLUMN klucz TEXT NOT NULL DEFAULT ''")
    db.execute("CREATE TABLE sesja (id TEXT PRIMARY KEY, dane TEXT NOT NULL)")
    db.execute("UPDATE mezocykl SET klucz = 'm' || id || '#0'")
    for (makro,) in db.execute("SELECT id FROM makrocykl").fetchall():
        uklad = [{"k": f"m{z['id']}", "typ": "mezo", **{p: z[p] for p in ("nazwa", "cecha", "tygodnie", "q", "e", "r")},
                  "bloki": [{"k": f"m{z['id']}s{i}", "typ": "sesja", "sesja": s} for i, s in enumerate(json.loads(z["kolejka"]))]}
                 for z in db.execute("SELECT * FROM mezocykl WHERE makro_id = ? ORDER BY kolejnosc, id", (makro,))]
        db.execute("UPDATE makrocykl SET uklad = ? WHERE id = ?", (json.dumps(uklad, ensure_ascii=False), makro))


def _z_2_do_3(db):
    db.execute(POMIAR)


def przygotuj(plik=None):
    with polaczenie(plik) as db:
        wersja = db.execute("PRAGMA user_version").fetchone()[0]
        if wersja == 0:
            db.executescript(f"BEGIN; {SCHEMAT} {POMIAR}; PRAGMA user_version = {WERSJA}; COMMIT;")
        elif wersja in (1, 2):
            _kopia(db, wersja)
            db.execute("BEGIN")
            if wersja == 1:
                _z_1_do_2(db)
            _z_2_do_3(db)
            db.execute(f"PRAGMA user_version = {WERSJA}")
        elif wersja != WERSJA:
            raise RuntimeError(f"Baza ma wersję {wersja}, a aplikacja obsługuje {WERSJA}")
