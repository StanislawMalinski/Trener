"""Wszystkie progi i wagi z dokumentów reguł w jednym miejscu.

Wartości domyślne można nadpisać na stronie Ustawienia; nadpisania trafiają do bazy.
"""

# klucz: (wartość domyślna, opis, minimum, maksimum, grupa)
DEFINICJE = {
    "hrv_prog_zolta": (-0.5, "Poniżej tego z strefa żółta", -5, 0, "Strefa z HRV"),
    "hrv_prog_czerwona": (-1.5, "Poniżej tego z strefa czerwona", -5, 0, "Strefa z HRV"),
    "hrv_pasmo_trendu": (0.5, "Pasmo trendu 7 dni (× σ)", 0, 3, "Strefa z HRV"),
    "hrv_wysokie_z": (1.5, "Powyżej tego z ostrzeżenie o wysokim HRV", 0, 5, "Strefa z HRV"),
    "hrv_norma_dni": (60, "Okno normy osobistej (dni)", 14, 365, "Strefa z HRV"),
    "hrv_min_pomiarow": (14, "Pomiary potrzebne do normy", 5, 60, "Strefa z HRV"),
    "waga_sen": (0.30, "Waga: sen", 0, 1, "Ankieta"),
    "waga_miesnie": (0.30, "Waga: mięśnie", 0, 1, "Ankieta"),
    "waga_energia": (0.25, "Waga: energia", 0, 1, "Ankieta"),
    "waga_stres": (0.15, "Waga: stres", 0, 1, "Ankieta"),
    "w_minus_1": (40, "Wynik ankiety, poniżej którego strefa spada o 1", 0, 100, "Ankieta"),
    "w_minus_2": (20, "Wynik ankiety, poniżej którego strefa spada o 2", 0, 100, "Ankieta"),
    "w_kalibracja_zielona": (60, "Kalibracja: wynik ankiety dający zieloną strefę", 0, 100, "Ankieta"),
    "udzial_lite": (0.667, "Wariant lite: udział objętości", 0.3, 1, "Trening"),
    "udzial_min": (0.6, "Najmniejszy udział części głównej", 0.3, 1, "Trening"),
    "udzial_e_czerwona": (0.5, "Sesja E w czerwonej strefie: udział", 0.2, 1, "Trening"),
    "min_na_miejscu": (30, "Najkrótszy opłacalny trening poza domem (min)", 10, 120, "Trening"),
    "nadwyzka_min": (20, "Nadwyżka czasu warta dodania E (min)", 5, 60, "Trening"),
    "nadwyzka_max": (30, "Najwięcej dodanej E (min)", 5, 90, "Trening"),
    "palce_odstep_dni": (2, "Odstęp między Q na palce (dni)", 1, 7, "Trening"),
    "dwie_q_odstep_h": (6, "Przerwa między dwiema Q jednego dnia (h)", 1, 14, "Trening"),
    "q_przepada_dni": (7, "Po ilu dniach czekania Q przepada", 1, 28, "Trening"),
    "int_zolta_wytrzymalosc": (10, "Żółta strefa: wytrzymałość lżej o (%)", 0, 40, "Intensywność"),
    "int_zolta_sila": (0, "Żółta strefa: siła lżej o (%)", 0, 40, "Intensywność"),
    "int_zolta_moc": (0, "Żółta strefa: moc lżej o (%)", 0, 40, "Intensywność"),
    "int_czerwona": (10, "Czerwona strefa: wszystko lżej o (%)", 0, 40, "Intensywność"),
    "int_zm_prog": (80, "Zmęczenie, powyżej którego intensywność spada", 50, 99, "Intensywność"),
    "int_zm_max": (10, "Obniżka przy zmęczeniu 100 (%)", 0, 40, "Intensywność"),
    "zm_dni_ostre": (7, "Zmęczenie: okres bieżący (dni)", 3, 14, "Zmęczenie"),
    "zm_dni_przewlekle": (42, "Zmęczenie: okres porównawczy (dni)", 21, 90, "Zmęczenie"),
    "zm_min_dni": (14, "Dni historii potrzebne do wyliczenia", 7, 60, "Zmęczenie"),
    "dojazd_boulderownia": (25, "Dom – boulderownia", 0, 240, "Dojazd (min w jedną stronę)"),
    "dojazd_ergometr": (25, "Dom – ergometr", 0, 240, "Dojazd (min w jedną stronę)"),
    "dojazd_lina": (50, "Dom – ściana linowa", 0, 240, "Dojazd (min w jedną stronę)"),
    "przejazd_boulderownia_ergometr": (15, "Boulderownia – ergometr", 0, 240, "Dojazd (min w jedną stronę)"),
}

DOMYSLNE = {k: v[0] for k, v in DEFINICJE.items()}


def dojazd(p, miejsce):
    if miejsce == "dom":
        return 0
    return p.get(f"dojazd_{miejsce}", 25)


def przejazd(p, a, b):
    """Czas między dwoma miejscami; bez znanego przejazdu liczymy drogę przez dom."""
    if a == b:
        return 0
    x, y = sorted((a, b))
    return p.get(f"przejazd_{x}_{y}", dojazd(p, a) + dojazd(p, b))
