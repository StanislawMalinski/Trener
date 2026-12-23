"""SQLite: schemat i połączenie."""
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

WERSJA = 1
SCHEMAT = """
CREATE TABLE ustawienia (klucz TEXT PRIMARY KEY, wartosc REAL NOT NULL);
CREATE TABLE makrocykl (
    id INTEGER PRIMARY KEY, dyscyplina TEXT NOT NULL, nazwa TEXT NOT NULL,
    start TEXT NOT NULL, cel TEXT NOT NULL DEFAULT '');
CREATE TABLE mezocykl (
    id INTEGER PRIMARY KEY, makro_id INTEGER NOT NULL REFERENCES makrocykl(id) ON DELETE CASCADE,
    kolejnosc INTEGER NOT NULL, nazwa TEXT NOT NULL, cecha TEXT NOT NULL, tygodnie INTEGER NOT NULL,
    q INTEGER NOT NULL, e INTEGER NOT NULL, r INTEGER NOT NULL, kolejka TEXT NOT NULL);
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
"""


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


def przygotuj(plik=None):
    with polaczenie(plik) as db:
        wersja = db.execute("PRAGMA user_version").fetchone()[0]
        if wersja == 0:
            db.executescript(f"BEGIN; {SCHEMAT} PRAGMA user_version = {WERSJA}; COMMIT;")
        elif wersja != WERSJA:
            raise RuntimeError(f"Baza ma wersję {wersja}, a aplikacja obsługuje {WERSJA}")
