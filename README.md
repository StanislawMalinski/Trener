# Trener

Aplikacja dla jednej osoby, do postawienia na własnym serwerze. Trzyma plan z makrocykli i mezocykli, a co rano układa trening na podstawie HRV, krótkiej ankiety i dostępnego czasu. Obsługuje wspinaczkę i ergometr wioślarski.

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

Aby ją przywrócić, zatrzymaj aplikację i podmień plik `/dane/trener.db` w wolumenie.

## Jak to jest zbudowane

| Plik | Co robi |
| --- | --- |
| `trener/gotowosc.py` | Strefa z HRV, wynik ankiety W, gotowość G |
| `trener/silnik.py` | Wybór sesji i dopasowanie do czasu, bez dostępu do bazy |
| `trener/parametry.py` | Wszystkie progi i wagi; do zmiany też na stronie Ustawienia |
| `trener/dyscypliny/*.json` | Katalog sesji każdej dyscypliny |
| `trener/serwis.py` | Plan, kolejka sesji jakościowych, zapis historii |
| `trener/web.py` | Strony |

Reguły: [trening dnia](https://claude.ai/artifact/RtAeyxfQ2hLfSMayZps11D), [skala regeneracji](https://claude.ai/artifact/A8PM252zUVL3a17jkVjM4S).

## Nowa dyscyplina

Dodaj plik JSON obok `wspinaczka.json`, z własnym `id`, domyślną pulą i sesjami typu Q, E i R. Plik o tym samym `id` w katalogu wskazanym przez `TRENER_DYSCYPLINY` zastępuje wbudowany. Nowe miejsce treningu dopisz w `MIEJSCA` (`katalog.py`), a jego dojazd jako `dojazd_<miejsce>` w `parametry.py`.
