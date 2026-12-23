# Trener

Aplikacja dla jednej osoby, do postawienia na własnym serwerze. Trzyma plan z makrocykli i mezocykli, a co rano układa trening na podstawie HRV, krótkiej ankiety i dostępnego czasu. Obsługuje wspinaczkę i ergometr wioślarski.

Plan i sesje układa się z bloków, które można przeciągać, powielać i zagnieżdżać w pętlach:

- **Plan → Edytuj bloki**: mezocykle w sekwencji i pętlach, a w każdym mezocyklu kolejka sesji jakościowych.
- **Sesje**: treść sesji z kroków, przerw i pętli. Sesję wbudowaną można zmienić i później przywrócić.

Gdy brakuje czasu, silnik skraca pętle części głównej o całe serie, a krótkie kroki i przerwy zostawia bez zmian.

## Uruchomienie

```sh
cp .env.example .env      # wpisz hasło w TRENER_HASLO
docker compose up -d --build
```

Aplikacja działa pod `http://adres-serwera:8000`. Nazwa użytkownika może być dowolna, liczy się hasło. Hasło idzie przez zwykłe HTTP, więc poza siecią domową wystaw aplikację przez VPN albo reverse proxy z HTTPS.

Bez Dockera (Python 3.13):

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/uvicorn trener.web:app --reload
.venv/bin/pytest
```

## Dane i kopie

Wszystko jest w jednym pliku SQLite w wolumenie `dane`. Kopię pobierzesz na stronie Ustawienia albo spod adresu `/kopia`, np. z crona:

```sh
curl -fsS -u trener:HASLO http://localhost:8000/kopia -o trener-$(date +%F).db
```

Gdy nowa wersja zmienia schemat bazy, aplikacja sama aktualizuje dane przy starcie, a poprzedni stan zostawia obok w pliku `trener.db.wersja-<numer>`.

Aby kopię przywrócić, zatrzymaj aplikację i podmień plik `/dane/trener.db` w wolumenie.

## Jak to jest zbudowane

| Plik | Co robi |
| --- | --- |
| `trener/gotowosc.py` | Strefa z HRV, wynik ankiety W, gotowość G |
| `trener/zawodnik.py` | Zaawansowanie i Stan zawodnika, zmęczenie z historii |
| `trener/intensywnosc.py` | Dzisiejsza intensywność ćwiczenia z poziomu i stanu |
| `trener/silnik.py` | Wybór sesji i dopasowanie do czasu, bez dostępu do bazy |
| `trener/parametry.py` | Wszystkie progi i wagi; do zmiany też na stronie Ustawienia |
| `trener/dyscypliny/*.json` | Katalog sesji każdej dyscypliny |
| `trener/bloki.py` | Bloki: sprawdzanie, pętle, format pliku |
| `trener/static/edytor.js` | Edytor blokowy |
| `trener/serwis.py` | Plan, kolejka sesji jakościowych, zapis historii |
| `trener/web.py` | Strony |

Intensywność: [docs/intensywnosc.md](docs/intensywnosc.md). Reguły: [trening dnia](https://claude.ai/artifact/RtAeyxfQ2hLfSMayZps11D), [skala regeneracji](https://claude.ai/artifact/A8PM252zUVL3a17jkVjM4S).

## Nowa dyscyplina

Dodaj plik JSON obok `wspinaczka.json`, z własnym `id`, domyślną pulą i sesjami typu Q, E i R. Blok ma czas w `min` albo `s`, a pętla `serie` i `kroki`, które też mogą być pętlami. Wyniki opisujące poziom zawodnika wypisz w `wyznaczniki`, a krokom dodaj `cel` ([opis](docs/intensywnosc.md)). Plik o tym samym `id` w katalogu wskazanym przez `TRENER_DYSCYPLINY` zastępuje wbudowany. Nowe miejsce treningu dopisz w `MIEJSCA` (`katalog.py`), a jego dojazd jako `dojazd_<miejsce>` w `parametry.py`.
