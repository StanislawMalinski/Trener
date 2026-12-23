"""Interfejs WWW: strony renderowane po stronie serwera."""
import base64
import binascii
import json
import logging
import os
import secrets
import sqlite3
import tempfile
from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.background import BackgroundTask

from . import baza, bloki, gotowosc, intensywnosc, katalog as kat, serwis
from .bloki import Blad
from .gotowosc import PYTANIA
from .parametry import DEFINICJE

TU = Path(__file__).parent
KATALOG = kat.wczytaj()
ANKIETA = {
    "sen": ("Jak minęła noc?", ["Bardzo źle lub prawie bez snu", "Słabo, z pobudkami", "Przeciętnie", "Dobrze", "Świetnie, pełny wypoczynek"]),
    "miesnie": ("Jak czują się mięśnie?", ["Bardzo obolałe, ruch boli", "Mocno obolałe, sztywne", "Umiarkowanie obolałe", "Lekko czuć wczorajszy trening", "Świeże, bez obolałości"]),
    "energia": ("Energia i chęć do treningu", ["Brak, wyczerpanie", "Niska, ciężko się zebrać", "Neutralna", "Dobra", "Pełna, chcę trenować"]),
    "stres": ("Stres i napięcie", ["Bardzo duży, przytłaczający", "Duży", "Umiarkowany", "Lekki", "Spokój"]),
}
DNI = ["poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota", "niedziela"]
MIESIACE = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia", "września",
            "października", "listopada", "grudnia"]


@asynccontextmanager
async def start(app):
    baza.przygotuj()
    odswiez_katalog()
    if not os.environ.get("TRENER_HASLO"):
        logging.getLogger("uvicorn.error").warning("TRENER_HASLO nie jest ustawione: aplikacja działa bez logowania.")
    yield


app = FastAPI(title="Trener", lifespan=start, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=TU / "static"), name="static")
szablony = Jinja2Templates(directory=TU / "szablony")


def liczba_pl(x):
    return f"{x:g}".replace(".", ",").replace("-", "−")


def czas_s(s):
    """Sekundy jako „40 s”, „8 min” albo „4:50 min”."""
    s = round(s)
    if s < 60:
        return f"{s} s"
    return f"{s // 60} min" if s % 60 == 0 else f"{s // 60}:{s % 60:02d} min"


szablony.env.filters.update(
    czas_s=czas_s,
    dzien=lambda d: f"{DNI[d.weekday()]}, {d.day} {MIESIACE[d.month - 1]}",
    krotka=lambda d: f"{d.day}.{d.month:02d}",
    liczba=liczba_pl,
    godziny=lambda m: f"{int(m) // 60} h {int(m) % 60:02d} min" if m >= 60 else f"{liczba_pl(m)} min",
)
szablony.env.policies["json.dumps_kwargs"] = {}  # bez sortowania kluczy: kolejność cech i części jest znacząca
szablony.env.globals.update(KATALOG=KATALOG, CECHY=kat.CECHY, TYPY=kat.TYPY, CIALO=kat.CZESCI_CIALA, ANKIETA=ANKIETA,
                            WYKONANIE=serwis.WYKONANIE, SZABLONY=serwis.SZABLONY)


def teraz():
    """Czas lokalny (zmienna TZ); osobna funkcja, żeby testy mogły ją podmienić."""
    return datetime.now()


# --- bezpieczeństwo --------------------------------------------------------------------

def _haslo_ok(naglowek, haslo):
    schemat, _, reszta = naglowek.partition(" ")
    if schemat.lower() != "basic":
        return False
    try:
        podane = base64.b64decode(reszta, validate=True).partition(b":")[2]
    except (binascii.Error, ValueError):
        return False
    return secrets.compare_digest(podane, haslo.encode())


@app.middleware("http")
async def straznik(request: Request, dalej):
    haslo = os.environ.get("TRENER_HASLO")
    if haslo and request.url.path != "/zdrowie" and not _haslo_ok(request.headers.get("authorization", ""), haslo):
        return PlainTextResponse("Podaj hasło.", 401, {"WWW-Authenticate": 'Basic realm="Trener", charset="UTF-8"'})
    if request.method == "POST":
        # Przeglądarka sama dołącza hasło, więc formularz z obcej strony musi zostać odrzucony.
        zrodlo = request.headers.get("origin") or request.headers.get("referer")
        hosty = {request.headers.get("host"), request.headers.get("x-forwarded-host")}
        if zrodlo and urlsplit(zrodlo).netloc not in hosty:
            return PlainTextResponse("Żądanie z innej strony zostało odrzucone.", 403)
    odp = await dalej(request)
    odp.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'"
    odp.headers["X-Content-Type-Options"] = "nosniff"
    odp.headers["Referrer-Policy"] = "same-origin"
    if not request.url.path.startswith("/static"):
        odp.headers["Cache-Control"] = "no-store"
    return odp


@app.exception_handler(Blad)
def pokaz_blad(request, e):
    if request.headers.get("content-type", "").startswith("application/json"):
        return JSONResponse({"blad": str(e), "klucz": e.klucz}, 400)
    return szablony.TemplateResponse(request, "blad.html", {"komunikat": str(e), "strona": ""}, status_code=400)


# --- pomocnicze ------------------------------------------------------------------------

async def formularz(request: Request):
    return await request.form()


async def dane_json(request: Request):
    try:
        d = json.loads(await request.body())
    except (ValueError, RecursionError):
        d = None
    if not isinstance(d, dict):
        raise Blad("Dane z edytora są uszkodzone. Odśwież stronę i spróbuj ponownie.")
    return d


def liczba(f, klucz, opis, typ=int, wymagana=True):
    tekst = str(f.get(klucz, "")).strip().replace(",", ".")
    if not tekst and not wymagana:
        return None
    try:
        return typ(tekst)
    except (ValueError, OverflowError):
        raise Blad(f"„{opis}”: podaj liczbę.") from None


def data(tekst):
    try:
        return date.fromisoformat(str(tekst))
    except ValueError:
        raise Blad("Podaj poprawną datę.") from None


def na(adres):
    return RedirectResponse(adres, 303)


def strona(request, nazwa, **k):
    return szablony.TemplateResponse(request, f"{nazwa}.html", {"strona": nazwa, "dzis": teraz().date(), **k})


# --- dziś ------------------------------------------------------------------------------

@app.get("/")
def dzis(request: Request):
    d = teraz().date()
    with baza.polaczenie() as db:
        ocena = serwis.ocena(db, d)
        if not ocena:
            return na("/poranek")
        hist = [h for h in serwis.historia(db, d) if h["data"] == d]
        wynik = serwis.trening(db, d)
        zrobione = {h["sesja"] for h in hist}
        brak = serwis.dopisz_cele(db, KATALOG, d, wynik) if wynik else []
        return strona(request, "dzis", ocena=ocena, wynik=wynik, hist=hist, zrobione=zrobione, brak=brak,
                      tydzien=serwis.tydzien(db, KATALOG, d), godzina=teraz().strftime("%H:%M"))


@app.get("/poranek")
def poranek(request: Request, d: str = ""):
    dzien = data(d) if d else teraz().date()
    with baza.polaczenie() as db:
        wpisy = serwis.poranki(db)
    ostatni = wpisy[max(wpisy)] if wpisy else None
    return strona(request, "poranek", dzien=dzien, wpis=wpisy.get(dzien),
                  czas=(wpisy.get(dzien) or ostatni or {"czas": 120})["czas"])


@app.post("/poranek")
def zapisz_poranek(f=Depends(formularz)):
    dzien, t = data(f.get("data")), teraz()
    if dzien > t.date():
        raise Blad("Nie można zapisać poranka z przyszłości.")
    with baza.polaczenie() as db:
        serwis.zapisz_poranek(
            db, dzien, liczba(f, "rmssd", "HRV", float, False),
            {k: liczba(f, k, ANKIETA[k][0], wymagana=False) for k in PYTANIA},
            {m: f.get(f"bol_{m}", "") for m in kat.CZESCI_CIALA}, f.get("choroba") == "1",
            liczba(f, "czas", "Dostępny czas"), liczba(f, "sen_h", "Godziny snu", float, False), str(f.get("notatka", "")))
        if dzien == t.date():
            serwis.uloz_trening(db, KATALOG, dzien, t)
    return na("/" if dzien == t.date() else "/historia")


@app.post("/przelicz")
def przelicz(f=Depends(formularz)):
    with baza.polaczenie() as db:
        serwis.uloz_trening(db, KATALOG, teraz().date(), teraz(), liczba(f, "czas", "Dostępny czas"))
    return na("/")


# --- zawodnik --------------------------------------------------------------------------

@app.get("/zawodnik")
def zawodnik(request: Request):
    d = teraz().date()
    with baza.polaczenie() as db:
        z, stan, pomiary = serwis.zaawansowanie(db, KATALOG, d), serwis.stan(db, d), serwis.pomiary(db, KATALOG)
        p = serwis.parametry(db)
    grupy = [("Wspólne", [w for w in KATALOG.wyznaczniki.values() if not w["dyscyplina"]])]
    grupy += [(x["nazwa"], [KATALOG.wyznaczniki[w["id"]] for w in x["wyznaczniki"]]) for x in KATALOG.dyscypliny.values()]
    tabele = [(w["nazwa"], t) for w in KATALOG.wyznaczniki.values() if w["dyscyplina"] and (t := intensywnosc.poziomy(w, z))]
    return strona(request, "zawodnik", stan=stan, z=z, grupy=[g for g in grupy if g[1]], tabele=tabele, pomiary=pomiary,
                  dodatkowe=[(kat.CZESCI_CIALA.get(c, c), x.wynik) for c, x in stan.partie.items()],
                  min_dni=p["zm_min_dni"], prog=p["int_zm_prog"], napisz=intensywnosc.napisz, STREFY=gotowosc.STREFY, NAZWY=gotowosc.NAZWY)


@app.post("/zawodnik")
def zapisz_zawodnika(f=Depends(formularz)):
    dzien = data(f.get("data"))
    if dzien > teraz().date():
        raise Blad("Nie można zapisać wyniku z przyszłości.")
    with baza.polaczenie() as db:
        serwis.zapisz_pomiary(db, KATALOG, dzien, {i: f.get(f"w_{i}", "") for i in KATALOG.wyznaczniki})
    return na("/zawodnik")


@app.post("/zawodnik/usun")
def usun_pomiar(f=Depends(formularz)):
    with baza.polaczenie() as db:
        db.execute("DELETE FROM pomiar WHERE data = ? AND wyznacznik = ?", (data(f.get("data")).isoformat(), str(f.get("wyznacznik"))))
    return na("/zawodnik")


# --- historia --------------------------------------------------------------------------

@app.post("/wykonanie")
def wykonanie(f=Depends(formularz)):
    dzien = data(f.get("data"))
    if dzien > teraz().date():
        raise Blad("Nie można zapisać treningu z przyszłości.")
    try:
        godzina = time.fromisoformat(str(f.get("koniec", "")))
    except ValueError:
        raise Blad("Podaj godzinę zakończenia.") from None
    with baza.polaczenie() as db:
        serwis.zapisz_wykonanie(db, KATALOG, str(f.get("sesja")), dzien, godzina.replace(tzinfo=None), liczba(f, "minuty", "Czas"),
                                liczba(f, "rpe", "RPE"), str(f.get("wykonanie", "plan")), str(f.get("notatka", "")))
    return na("/" if f.get("skad") == "dzis" else "/historia")


@app.get("/historia")
def historia(request: Request):
    t = teraz()
    with baza.polaczenie() as db:
        wpisy = serwis.poranki(db)
        o = serwis.Ocena(wpisy, serwis.parametry(db))
        oceny = [(d, wpisy[d], o.dzien(d)) for d in sorted(wpisy, reverse=True)[:60]]
        hist = serwis.historia(db, t.date() - timedelta(days=180), malejaco=True)
    return strona(request, "historia", hist=hist, oceny=oceny, godzina=t.strftime("%H:%M"))


@app.post("/historia/{hid}/usun")
def usun_trening(hid: int):
    with baza.polaczenie() as db:
        db.execute("DELETE FROM historia WHERE id = ?", (hid,))
    return na("/historia")


# --- plan ------------------------------------------------------------------------------

@app.get("/plan")
def plan(request: Request):
    d = teraz().date()
    with baza.polaczenie() as db:
        przypiete = [(date.fromisoformat(r["data"]), KATALOG.sesje.get(r["sesja"])) for r in
                     db.execute("SELECT * FROM przypieta WHERE data >= ? ORDER BY data", (d.isoformat(),))]
        return strona(request, "plan", plany=serwis.plany(db), przypiete=przypiete)


@app.post("/makro")
def makro(f=Depends(formularz)):
    with baza.polaczenie() as db:
        mid = serwis.dodaj_makro(db, KATALOG, f.get("dyscyplina"), str(f.get("nazwa", "")), data(f.get("start")),
                                 str(f.get("cel", "")), f.get("szablon"))
    return na(f"/makro/{mid}/edytor")


@app.post("/makro/{mid}/usun")
def usun_makro(mid: int):
    with baza.polaczenie() as db:
        db.execute("DELETE FROM makrocykl WHERE id = ?", (mid,))
    return na("/plan")


@app.get("/makro/{mid}/edytor")
def edytor_makro(request: Request, mid: int):
    with baza.polaczenie() as db:
        m = next((m for m in serwis.plany(db) if m["id"] == mid), None)
    if not m or m["dyscyplina"] not in KATALOG.dyscypliny:
        raise Blad("Nie ma takiego makrocyklu.")
    return strona(request, "edytor_makro", makro=m, dane={
        "tryb": "plan", "bloki": m["uklad"], "cechy": kat.CECHY, "pula": KATALOG.dyscypliny[m["dyscyplina"]]["domyslnie"],
        "sesje": [{"id": s["id"], "nazwa": s["nazwa"], "cecha": s["cecha"]} for s in KATALOG.lista(m["dyscyplina"], "Q")]})


@app.post("/makro/{mid}/edytor")
def zapisz_makro(mid: int, d=Depends(dane_json)):
    with baza.polaczenie() as db:
        serwis.zapisz_makro(db, KATALOG, mid, d.get("nazwa", ""), data(d.get("start")), d.get("cel", ""), d.get("bloki"))
    return {"adres": "/plan"}


@app.post("/przypnij")
def przypnij(f=Depends(formularz)):
    d, sesja = data(f.get("data")), str(f.get("sesja"))
    if sesja not in KATALOG.sesje or d < teraz().date():
        raise Blad("Wybierz sesję z listy i dzień od dziś w przód.")
    with baza.polaczenie() as db:
        db.execute("INSERT OR REPLACE INTO przypieta VALUES (?, ?)", (d.isoformat(), sesja))
    return na("/plan")


@app.post("/odepnij")
def odepnij(f=Depends(formularz)):
    with baza.polaczenie() as db:
        db.execute("DELETE FROM przypieta WHERE data = ?", (data(f.get("data")).isoformat(),))
    return na("/plan")


# --- sesje -----------------------------------------------------------------------------

def odswiez_katalog():
    """Po każdej zmianie własnych sesji; katalog jest wspólny dla wszystkich stron."""
    with baza.polaczenie() as db:
        KATALOG.ustaw_wlasne(serwis.wlasne_sesje(db))


@app.get("/sesje")
def sesje(request: Request):
    with baza.polaczenie() as db:
        wlasne = {s["id"] for s in serwis.wlasne_sesje(db)}
    return strona(request, "sesje", wlasne=wlasne)


def _edytor_sesji(request, s, sesja_id, wlasna):
    return strona(request, "edytor_sesji", s=s, sesja_id=sesja_id, wlasna=wlasna, wbudowana=sesja_id in KATALOG.wbudowane,
                  MIEJSCA=kat.MIEJSCA, dane={"tryb": "sesja", "bloki": s["bloki"], "rodzaje": bloki.RODZAJE,
                                             "wyznaczniki": [{"id": i, "nazwa": KATALOG.wyznaczniki[i]["nazwa"], "zakres": zakres,
                                                              "stopnie": KATALOG.wyznaczniki[i]["skala"] == "stopnie"}
                                                             for i, zakres in KATALOG.cele(s["dyscyplina"]).items()]})


@app.get("/sesje/nowa")
def nowa_sesja(request: Request, dyscyplina: str = "", z: str = ""):
    if wzor := KATALOG.sesje.get(z):
        s = {**wzor, "nazwa": f"{wzor['nazwa']} (kopia)"}
    elif dyscyplina in KATALOG.dyscypliny:
        s = {"nazwa": "", "dyscyplina": dyscyplina, "typ": "Q", "cecha": "sila", "miejsce": "ergometr" if dyscyplina == "ergometr" else "boulderownia",
             "rpe": 7, "obciazenie": [], "bol": [], "zamiennik": False, "na_czerwona": False, "bloki": [
                 {"typ": "krok", "rodzaj": "rozgrzewka", "nazwa": "Rozgrzewka", "opis": "", "s": 900, "min_s": 600},
                 {"typ": "petla", "rodzaj": "glowna", "nazwa": "Część główna", "opis": "", "serie": 4, "bloki": [
                     {"typ": "krok", "nazwa": "Praca", "opis": "", "s": 240}, {"typ": "przerwa", "s": 120}]},
                 {"typ": "krok", "rodzaj": "schlodzenie", "nazwa": "Schłodzenie", "opis": "", "s": 480, "min_s": 300}]}
    else:
        raise Blad("Wybierz dyscyplinę z listy.")
    return _edytor_sesji(request, s, None, False)


@app.get("/sesje/{sid}")
def edytuj_sesje(request: Request, sid: str):
    if sid not in KATALOG.sesje:
        raise Blad("Nie ma takiej sesji.")
    with baza.polaczenie() as db:
        wlasna = any(s["id"] == sid for s in serwis.wlasne_sesje(db))
    return _edytor_sesji(request, KATALOG.sesje[sid], sid, wlasna)


@app.post("/sesje")
@app.post("/sesje/{sid}")
def zapisz_sesje(sid: str | None = None, d=Depends(dane_json)):
    with baza.polaczenie() as db:
        serwis.zapisz_sesje(db, KATALOG, sid, d, teraz().date())
    odswiez_katalog()
    return {"adres": "/sesje"}


@app.post("/sesje/{sid}/usun")
def usun_sesje(sid: str):
    with baza.polaczenie() as db:
        serwis.usun_sesje(db, KATALOG, sid, teraz().date())
    odswiez_katalog()
    return na("/sesje")


# --- ustawienia ------------------------------------------------------------------------

@app.get("/ustawienia")
def ustawienia(request: Request):
    with baza.polaczenie() as db:
        p = serwis.parametry(db)
    grupy = {}
    for k, (dom, opis, dol, gora, grupa) in DEFINICJE.items():
        grupy.setdefault(grupa, []).append((k, opis, p[k], dom, dol, gora, isinstance(dom, int)))
    return strona(request, "ustawienia", grupy=grupy)


@app.post("/ustawienia")
def zapisz_ustawienia(f=Depends(formularz)):
    with baza.polaczenie() as db:
        serwis.zapisz_parametry(db, {} if f.get("domyslne") else
                                {k: liczba(f, k, v[1], float) for k, v in DEFINICJE.items()})
    return na("/ustawienia")


@app.get("/kopia")
def kopia():
    """Spójna kopia bazy, także gdy aplikacja właśnie zapisuje."""
    uchwyt, plik = tempfile.mkstemp(suffix=".db")
    os.close(uchwyt)
    with baza.polaczenie() as db:
        cel = sqlite3.connect(plik)
        db.backup(cel)
        cel.close()
    return FileResponse(plik, filename=f"trener-{teraz():%Y-%m-%d}.db", media_type="application/vnd.sqlite3",
                        background=BackgroundTask(os.unlink, plik))


@app.get("/zdrowie")
def zdrowie():
    return Response("ok", media_type="text/plain")
