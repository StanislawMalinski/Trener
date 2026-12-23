"""Katalog dyscyplin. Nowy sport = nowy plik JSON w katalogu dyscypliny/, bez zmian w algorytmie."""
import json
import os
from pathlib import Path

from . import bloki

CECHY = {
    "wytrzymalosc": "Wytrzymałość",
    "sila": "Siła",
    "moc": "Moc",
    "wytrzymalosc_silowa": "Wytrzymałość siłowa",
}
TYPY = {"Q": "jakościowa", "E": "łatwa", "R": "regeneracyjna"}
CZESCI_CIALA = {
    "palce": "Palce", "lokiec": "Łokieć", "bark": "Bark", "nadgarstek": "Nadgarstek",
    "plecy": "Plecy", "kolano": "Kolano", "inne": "Inne",
}
MIEJSCA = {"dom": "Dom", "boulderownia": "Boulderownia", "ergometr": "Ergometr", "lina": "Ściana linowa"}


class Katalog:
    """Sesje z plików, a na nich własne sesje użytkownika z bazy."""

    def __init__(self, dyscypliny):
        self.dyscypliny = {d["id"]: d for d in dyscypliny}
        self.wbudowane = {}
        for d in dyscypliny:
            for s in d["sesje"]:
                _sprawdz(s)
                s = {"cecha": None, "zamiennik": False, "na_czerwona": False, "obciazenie": [], **s,
                     "dyscyplina": d["id"], "bloki": [bloki.z_pliku(b) for b in s["bloki"]]}
                s.setdefault("bol", s["obciazenie"])
                if s["id"] in self.wbudowane:
                    raise ValueError(f"Powtórzony identyfikator sesji: {s['id']}")
                self.wbudowane[s["id"]] = s
        self.sesje = dict(self.wbudowane)

    def ustaw_wlasne(self, wlasne):
        """Własna sesja o id sesji wbudowanej zastępuje ją na tym samym miejscu listy."""
        self.sesje = {**self.wbudowane, **{s["id"]: s for s in wlasne if s["dyscyplina"] in self.dyscypliny}}

    def lista(self, dyscyplina, typ, cecha=None, zamiennik=False):
        return [s for s in self.sesje.values()
                if s["dyscyplina"] == dyscyplina and s["typ"] == typ
                and s["zamiennik"] == zamiennik and cecha in (None, s["cecha"])]


def _sprawdz(s):
    if s["typ"] not in TYPY or (s["typ"] == "Q" and s["cecha"] not in CECHY):
        raise ValueError(f"Sesja {s['id']}: błędny typ lub cecha")
    if not any(b["rodzaj"] == "glowna" for b in s["bloki"]):
        raise ValueError(f"Sesja {s['id']}: brak części głównej")
    for b in s["bloki"]:
        if b["rodzaj"] not in bloki.RODZAJE:
            raise ValueError(f"Sesja {s['id']}: nieznany rodzaj bloku {b['rodzaj']}")


def wczytaj(katalog=None):
    """Czyta wbudowane pliki oraz, jeśli podano TRENER_DYSCYPLINY, pliki użytkownika."""
    sciezki = [katalog] if katalog else [Path(__file__).parent / "dyscypliny", os.environ.get("TRENER_DYSCYPLINY")]
    pliki = {}
    for sc in sciezki:
        if sc and Path(sc).is_dir():
            for plik in sorted(Path(sc).glob("*.json")):
                d = json.loads(plik.read_text(encoding="utf-8"))
                pliki[d["id"]] = d
    return Katalog(list(pliki.values()))
