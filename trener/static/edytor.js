// Edytor blokowy: sekwencje i pętle. Ten sam kod obsługuje makrocykl („plan”) i treść sesji („sesja”).
// Stan to drzewo bloków opisane w trener/bloki.py; serwer sprawdza je przy zapisie.
(() => {
  const okno = document.querySelector("[data-edytor]");
  if (!okno) return;
  const dane = JSON.parse(okno.querySelector("[data-dane]").textContent);
  const meta = document.querySelector("[data-meta]");
  const plansza = okno.querySelector(".plansza");
  const paleta = okno.querySelector(".paleta");
  const komunikat = okno.querySelector("[data-komunikat]");
  const plan = dane.tryb === "plan";

  // --- pomocnicze ---
  const klucz = () => Array.from({ length: 10 }, () => Math.floor(Math.random() * 36).toString(36)).join("");
  const kopia = (x) => JSON.parse(JSON.stringify(x));
  const el = (tag, wlasnosci = {}, ...dzieci) => {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(wlasnosci)) {
      if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else if (k === "class") e.className = v;
      else if (v === true) e.setAttribute(k, "");
      else if (v !== false && v != null) e.setAttribute(k, v);
    }
    e.append(...dzieci.filter((d) => d != null && d !== false));
    return e;
  };
  const czas = (s) => (s < 60 ? `${s} s` : `${Math.floor(s / 60)}${s % 60 ? ":" + String(s % 60).padStart(2, "0") : ""} min`);
  const tygodni = (n) => `${n} tyg.`;
  const powi = (n) => (n === 1 ? "raz" : "razy");
  const nadajKlucze = (lista, nowe) => lista.forEach((b) => {
    if (nowe || !b.k) b.k = klucz();
    if (b.bloki) nadajKlucze(b.bloki, nowe);
  });
  const suma = (lista, ile) => lista.reduce((a, b) => a + (b.typ === "petla" ? (b.serie || 0) * suma(b.bloki, ile) : ile(b) || 0), 0);
  const sekund = (lista) => suma(lista, (b) => b.s);
  const rozwin = (lista, wynik = [], limit = 400, rodzaj = null) => {
    for (const b of lista) {
      const r = rodzaj || b.rodzaj || "glowna";
      for (let i = 0; i < (b.typ === "petla" ? b.serie || 0 : 1) && wynik.length < limit; i++) {
        if (b.typ === "petla") rozwin(b.bloki, wynik, limit, plan ? null : r);
        else wynik.push({ ...b, rodzaj: r });
      }
    }
    return wynik;
  };

  // --- bloki i miejsca, w których mogą stać ---
  // poziom: „mezo” (sekwencja makrocyklu), „sesja” (kolejka mezocyklu), „krok” (treść sesji)
  const pasuje = (b, poziom) => {
    if (b.typ === "petla") return b.bloki.every((x) => pasuje(x, poziom));
    return poziom === "krok" ? b.typ === "krok" || b.typ === "przerwa" : b.typ === poziom;
  };
  const poziomDzieci = (b, poziom) => (b.typ === "mezo" ? "sesja" : poziom);
  const sesjeCechy = (cecha) => dane.sesje.filter((s) => s.cecha === cecha).map((s) => ({ typ: "sesja", sesja: s.id }));
  const nowy = {
    krok: (z = {}) => ({ typ: "krok", rodzaj: "glowna", nazwa: "Ćwiczenie", opis: "", s: 300, ...z }),
    przerwa: () => ({ typ: "przerwa", s: 120 }),
    petla: (bloki = []) => ({ typ: "petla", serie: 3, bloki, ...(plan ? {} : { rodzaj: "glowna", nazwa: "", opis: "", lite: "" }) }),
    mezo: (cecha, z = {}) => ({ typ: "mezo", nazwa: dane.cechy[cecha], cecha, tygodnie: 4, ...dane.pula, bloki: sesjeCechy(cecha), ...z }),
    sesja: (id = dane.sesje[0].id) => ({ typ: "sesja", sesja: id }),
  };
  const PALETA = plan ? [
    ["Mezocykle", [
      ...Object.entries(dane.cechy).map(([c, n]) => [n, c, () => nowy.mezo(c)]),
      ["Lżejszy tydzień", "wytrzymalosc", () => nowy.mezo("wytrzymalosc", { nazwa: "Lżejszy tydzień", tygodnie: 1, q: 1 })],
    ]],
    ["Sterowanie", [["Pętla", "petla", () => nowy.petla()]]],
    ["Sesje do kolejki", dane.sesje.map((s) => [s.nazwa, s.cecha, () => nowy.sesja(s.id)])],
  ] : [
    ["Sterowanie", [
      ["Pętla", "petla", () => nowy.petla()],
      ["Interwał: praca i przerwa", "petla", () => nowy.petla([nowy.krok({ nazwa: "Praca", s: 60 }), nowy.przerwa()])],
    ]],
    ["Kroki", [
      ["Ćwiczenie", "glowna", () => nowy.krok()],
      ["Przerwa", "przerwa", () => nowy.przerwa()],
      ["Rozgrzewka", "rozgrzewka", () => nowy.krok({ rodzaj: "rozgrzewka", nazwa: "Rozgrzewka", s: 900, min_s: 600 })],
      ["Dodatki", "dodatki", () => nowy.krok({ rodzaj: "dodatki", nazwa: "Dodatki", s: 600 })],
      ["Schłodzenie", "schlodzenie", () => nowy.krok({ rodzaj: "schlodzenie", nazwa: "Schłodzenie", s: 480, min_s: 300 })],
    ]],
  ];

  // --- stan i historia zmian ---
  nadajKlucze(dane.bloki);
  let bloki = dane.bloki;
  let wybrany = null;
  const otwarte = new Set();
  let historia = [JSON.stringify(bloki)];
  let krokHistorii = 0;
  let zapisane = historia[0];
  let metaZmienione = false;
  let bledny = null;

  const zapamietaj = () => {
    const stan = JSON.stringify(bloki);
    if (stan === historia[krokHistorii]) return;
    historia = [...historia.slice(Math.max(0, krokHistorii - 99), krokHistorii + 1), stan];
    krokHistorii = historia.length - 1;
    przyciski();
  };
  const przejdz = (o) => {
    zapamietaj();
    if (!historia[krokHistorii + o]) return;
    krokHistorii += o;
    bloki = JSON.parse(historia[krokHistorii]);
    rysuj();
  };
  const zmien = (f) => { f(); bledny = null; zapamietaj(); rysuj(); };

  const znajdz = (k, lista = bloki, poziom = plan ? "mezo" : "krok", rodzic = null) => {
    for (let i = 0; i < lista.length; i++) {
      if (lista[i].k === k) return { b: lista[i], lista, i, poziom, rodzic };
      if (lista[i].bloki) {
        const w = znajdz(k, lista[i].bloki, poziomDzieci(lista[i], poziom), lista[i]);
        if (w) return w;
      }
    }
    return null;
  };
  const wez = (w) => w.lista.splice(w.i, 1)[0];

  const dodaj = (b) => {
    nadajKlucze([b], true);
    let cel = null;
    let w = wybrany && znajdz(wybrany);
    if (w && w.b.bloki && pasuje(b, poziomDzieci(w.b, w.poziom))) cel = [w.b.bloki, w.b.bloki.length, w.b];
    for (; w && !cel; w = w.rodzic && znajdz(w.rodzic.k)) if (pasuje(b, w.poziom)) cel = [w.lista, w.i + 1, w.rodzic];
    if (!cel && pasuje(b, plan ? "mezo" : "krok")) cel = [bloki, bloki.length, null];
    if (!cel) return powiedz(bloki.length ? "Zaznacz mezocykl, do którego ma trafić sesja." : "Najpierw dodaj mezocykl, a potem sesje do jego kolejki.");
    zmien(() => {
      cel[0].splice(cel[1], 0, b);
      if (cel[2]) otwarte.add(cel[2].k);
      wybrany = b.k;
    });
    pokaz(b.k);
  };

  // Strzałki przechodzą też przez granice pętli, więc cały układ da się zmienić bez przeciągania.
  const przesun = (k, o) => {
    const w = znajdz(k);
    const sasiad = w.lista[w.i + o];
    const rodzic = w.rodzic && znajdz(w.rodzic.k);
    if (!sasiad && !(rodzic && pasuje(w.b, rodzic.poziom))) return;
    zmien(() => {
      wez(w);
      if (sasiad && sasiad.bloki && pasuje(w.b, poziomDzieci(sasiad, w.poziom))) {
        sasiad.bloki.splice(o < 0 ? sasiad.bloki.length : 0, 0, w.b);
        otwarte.add(sasiad.k);
      } else if (sasiad) w.lista.splice(w.i + o, 0, w.b);
      else rodzic.lista.splice(rodzic.i + (o > 0 ? 1 : 0), 0, w.b);
    });
    pokaz(k);
  };

  // --- rysowanie ---
  const pokaz = (k) => {
    const e = plansza.querySelector(`[data-k="${CSS.escape(k)}"]`);
    if (!e) return;
    e.scrollIntoView({ block: "nearest" });
    e.querySelector(".uchwyt").focus({ preventScroll: true });
  };
  const powiedz = (t, blad) => { komunikat.textContent = t; komunikat.className = blad ? "blad" : ""; };

  const opisBloku = (b) => {
    if (b.typ === "krok" || b.typ === "przerwa") return czas(b.s || 0);
    if (b.typ === "mezo") return `${tygodni(b.tygodnie || 0)} W tygodniu ${b.q} jakościowe, ${b.e} łatwe, ${b.r} regeneracyjne`;
    if (b.typ === "petla" && !plan) return `razem ${czas(sekund([b]))}`;
    if (b.typ === "petla" && b.bloki.some((x) => pasuje(x, "mezo"))) return `razem ${tygodni(suma([b], (x) => x.tygodnie))}`;
    return "";
  };
  const nazwaBloku = (b, gora) => {
    if (b.typ === "przerwa") return "Przerwa";
    if (b.typ === "sesja") return (dane.sesje.find((s) => s.id === b.sesja) || { nazwa: "Sesja spoza katalogu" }).nazwa;
    if (b.typ === "petla") return gora && !plan ? b.nazwa || dane.rodzaje[b.rodzaj] : "";
    return b.nazwa || "Bez nazwy";
  };
  const kolor = (b, gora, rodzaj) => {
    if (b.typ === "sesja") return (dane.sesje.find((s) => s.id === b.sesja) || {}).cecha || "droga";
    if (b.typ === "mezo") return b.cecha;
    if (b.typ === "przerwa") return "przerwa";
    return plan ? "petla" : (gora ? b.rodzaj : rodzaj) || "glowna";
  };

  const pole = (b, nazwa, opis, atr = {}, konwersja = null) => el("label", {}, opis, el("input", {
    value: konwersja ? konwersja[0](b[nazwa]) : b[nazwa] ?? "", ...atr,
    oninput: (e) => {
      const v = e.target.value;
      if (konwersja) b[nazwa] = konwersja[1](v);
      else b[nazwa] = atr.type === "number" ? (v === "" ? null : Number(v)) : v;
      odswiez(b);
    },
    onchange: zapamietaj,
  }));
  const wybor = (b, nazwa, opis, opcje, po) => el("label", {}, opis, el("select", {
    onchange: (e) => zmien(() => { const bylo = b[nazwa]; b[nazwa] = e.target.value; if (po) po(bylo); }),
  }, ...Object.entries(opcje).map(([k, n]) => el("option", { value: k, selected: b[nazwa] === k }, n))));
  const poleCzasu = (b) => {
    const wpisz = () => { b.s = (Number(m.value) || 0) * 60 + (Number(s.value) || 0); odswiez(b); };
    const atr = { type: "number", min: 0, inputmode: "numeric", oninput: wpisz, onchange: zapamietaj };
    const m = el("input", { ...atr, max: 240, value: Math.floor((b.s || 0) / 60), "aria-label": "Minuty" });
    const s = el("input", { ...atr, max: 59, step: 5, value: (b.s || 0) % 60, "aria-label": "Sekundy" });
    return el("div", { class: "czas" }, "Czas", el("div", {}, m, "min", s, "s"));
  };
  // Cel intensywności względem wyznacznika z danych zawodnika: procenty albo stopnie od maksimum.
  const poleCelu = (b) => {
    if (!dane.wyznaczniki.length) return null;
    const w = b.cel && dane.wyznaczniki.find((x) => x.id === b.cel.wg);
    const lista = el("label", {}, "Intensywność względem", el("select", { onchange: (e) => zmien(() => {
      const n = dane.wyznaczniki.find((x) => x.id === e.target.value);
      if (!n) delete b.cel;
      else b.cel = { ...(w && w.stopnie === n.stopnie ? b.cel : n.stopnie ? { od: -3, do: -2 } : { od: 75, do: 80 }), wg: n.id };
    }) }, el("option", { value: "" }, "Bez celu"), ...dane.wyznaczniki.map((x) => el("option", { value: x.id, selected: x === w }, x.nazwa))));
    if (!w) return el("div", { class: "rzad" }, lista);
    const atr = { type: "number", min: w.zakres[0], max: w.zakres[1] };
    const jednostka = w.stopnie ? "stopnie od maksimum" : "%";
    return el("div", { class: "rzad" }, lista, pole(b.cel, "od", `Od (${jednostka})`, atr), pole(b.cel, "do", `Do (${jednostka})`, atr));
  };
  const minuty = [(s) => (s == null ? "" : s / 60), (v) => (v === "" ? null : Math.round(Number(v) * 60))];

  const pola = (b, gora) => {
    if (b.typ === "przerwa") return [el("div", { class: "rzad" }, poleCzasu(b))];
    if (b.typ === "sesja") {
      const opcje = Object.fromEntries(dane.sesje.map((s) => [s.id, `${s.nazwa} (${dane.cechy[s.cecha].toLowerCase()})`]));
      if (!opcje[b.sesja]) opcje[b.sesja] = "Sesja spoza katalogu";
      return [wybor(b, "sesja", "Sesja", opcje), el("a", { href: `/sesje/${encodeURIComponent(b.sesja)}` }, "Edytuj treść sesji")];
    }
    if (b.typ === "mezo") {
      const liczba = { type: "number", min: 0, max: 14, inputmode: "numeric" };
      const poAkcencie = (bylo) => {
        // nazwa i kolejka idą za akcentem, dopóki nikt ich nie zmienił
        if (b.nazwa === dane.cechy[bylo]) b.nazwa = dane.cechy[b.cecha];
        const ids = (l) => l.map((x) => x.sesja).join();
        if (ids(b.bloki) === ids(sesjeCechy(bylo))) nadajKlucze(b.bloki = sesjeCechy(b.cecha));
      };
      return [el("div", { class: "rzad" }, pole(b, "nazwa", "Nazwa", { maxlength: 80 }), wybor(b, "cecha", "Akcent", dane.cechy, poAkcencie),
        pole(b, "tygodnie", "Tygodnie", { ...liczba, min: 1, max: 26 })),
      el("div", { class: "rzad" }, pole(b, "q", "Jakościowe / tydz.", liczba), pole(b, "e", "Łatwe / tydz.", liczba), pole(b, "r", "Regeneracyjne / tydz.", liczba))];
    }
    const czesc = gora && !plan && wybor(b, "rodzaj", "Część treningu", dane.rodzaje);
    if (b.typ === "petla") {
      return !gora || plan ? [] : [el("div", { class: "rzad" }, pole(b, "nazwa", "Nazwa", { maxlength: 80 }), czesc),
        pole(b, "opis", "Opis (opcjonalnie)", { maxlength: 300 }),
        pole(b, "lite", "Zmiana w żółtej strefie (opcjonalnie)", { maxlength: 300, placeholder: "np. Ten sam ciężar, mniej serii" })];
    }
    const najkrocej = gora && { rozgrzewka: "Skracaj najwyżej do (min)", schlodzenie: "Zalecane minimum (min)" }[b.rodzaj];
    return [el("div", { class: "rzad" }, pole(b, "nazwa", "Nazwa", { maxlength: 80 }), poleCzasu(b), czesc,
      najkrocej && pole(b, "min_s", najkrocej, { type: "number", min: 0, max: 240 }, minuty)),
    poleCelu(b), pole(b, "opis", "Opis (opcjonalnie)", { maxlength: 300 })];
  };

  const akcje = (b, w) => {
    const guzik = (tekst, opis, f, wyl) => el("button", { type: "button", class: "maly", title: opis, "aria-label": opis, onclick: f, disabled: wyl }, tekst);
    const rodzic = w.rodzic && znajdz(w.rodzic.k);
    const wyjscie = rodzic && pasuje(b, rodzic.poziom);
    return el("div", { class: "narzedzia" },
      guzik("↑", "Przenieś wyżej", () => przesun(b.k, -1), w.i === 0 && !wyjscie),
      guzik("↓", "Przenieś niżej", () => przesun(b.k, 1), w.i === w.lista.length - 1 && !wyjscie),
      guzik("Duplikuj", "Duplikuj blok", () => {
        const d = kopia(b);
        nadajKlucze([d], true);
        zmien(() => { w.lista.splice(w.i + 1, 0, d); wybrany = d.k; });
        pokaz(d.k);
      }),
      guzik("W pętlę", "Otocz blok pętlą", () => {
        const p = nowy.petla([b]);
        p.k = klucz();
        if (!plan) p.rodzaj = b.rodzaj || "glowna";
        zmien(() => { w.lista.splice(w.i, 1, p); wybrany = p.k; });
        pokaz(p.k);
      }),
      b.typ === "petla" && guzik("Rozpakuj", "Usuń pętlę, zostaw jej bloki", () => zmien(() => {
        w.lista.splice(w.i, 1, ...b.bloki);
        wybrany = null;
      })),
      guzik("Usuń", "Usuń blok", () => { zmien(() => { wez(w); wybrany = null; }); powiedz("Blok usunięty. Możesz to cofnąć."); }));
  };

  const rysujBlok = (b, poziom, rodzic, lista, i, rodzaj) => {
    const gora = !rodzic;
    const wyb = wybrany === b.k;
    const rozwiniety = b.typ === "petla" || otwarte.has(b.k);
    const mojKolor = kolor(b, gora, rodzaj);
    const kliknij = () => {
      wybrany = wyb && b.typ !== "mezo" ? null : b.k;
      if (b.typ === "mezo") {
        if (wyb && otwarte.has(b.k)) { otwarte.delete(b.k); wybrany = null; } else otwarte.add(b.k);
      }
      rysuj();
      const u = plansza.querySelector(`[data-k="${CSS.escape(b.k)}"] .tytul`);
      if (u) u.focus({ preventScroll: true });
    };
    const uchwyt = el("button", { type: "button", class: "uchwyt", "aria-label": `Przeciągnij: ${nazwaBloku(b, gora) || "pętla"}. Strzałki góra i dół przenoszą blok.`,
      onpointerdown: (e) => zacznij(e, () => b, b.k),
      onkeydown: (e) => {
        const o = { ArrowUp: -1, ArrowDown: 1 }[e.key];
        if (o) { e.preventDefault(); przesun(b.k, o); }
      } }, "⠿");
    const glowa = el("div", { class: "glowa" }, uchwyt,
      b.typ === "petla" && el("label", { class: "powtorz" }, "Powtórz", el("input", { type: "number", min: 1, max: plan ? 20 : 100, inputmode: "numeric",
        value: b.serie ?? "", "aria-label": "Liczba powtórzeń", onchange: zapamietaj,
        oninput: (e) => { b.serie = e.target.value === "" ? null : Number(e.target.value); odswiez(b); } }), el("span", { "data-razy": true }, powi(b.serie))),
      el("button", { type: "button", class: "tytul", "aria-expanded": String(wyb), onclick: kliknij },
        el("strong", { "data-nazwa": true }, nazwaBloku(b, gora)), el("span", { "data-opis": true }, opisBloku(b)),
        b.opis && !wyb && el("small", {}, b.opis)));
    const e = el("div", { class: `blok typ-${b.typ} ${mojKolor}${wyb ? " wybrany" : ""}${bledny === b.k ? " bledny" : ""}`, "data-k": b.k }, glowa);
    if (wyb) e.append(el("div", { class: "pola" }, ...pola(b, gora), akcje(b, { b, lista, i, poziom, rodzic })));
    if (b.bloki && rozwiniety) {
      if (b.typ === "mezo") e.append(el("p", { class: "podpis kolejka" }, "Kolejka sesji jakościowych, powtarzana do końca mezocyklu"));
      e.append(rysujListe(b.bloki, poziomDzieci(b, poziom), b, mojKolor));
    }
    return e;
  };

  const DODAJ = {
    mezo: [["Mezocykl", () => nowy.mezo(Object.keys(dane.cechy)[0])], ["Pętla", () => nowy.petla()]],
    sesja: [["Sesja", () => nowy.sesja()], ["Pętla", () => nowy.petla()]],
    krok: [["Krok", () => nowy.krok()], ["Przerwa", nowy.przerwa], ["Pętla", () => nowy.petla()]],
  };
  const rysujListe = (lista, poziom, rodzic, rodzaj) => {
    const s = el("div", { class: "sekwencja" }, ...lista.map((b, i) => rysujBlok(b, poziom, rodzic, lista, i, rodzaj)),
      el("div", { class: "dodaj" }, ...DODAJ[poziom].filter(([n]) => n !== "Sesja" || dane.sesje.length).map(([n, f]) => el("button", { type: "button", class: "maly", onclick: () => {
        const b = f();
        nadajKlucze([b], true);
        zmien(() => { lista.push(b); wybrany = b.k; if (b.typ === "mezo") otwarte.add(b.k); });
        pokaz(b.k);
      } }, `+ ${n}`))));
    s.cel = { lista, poziom, rodzic };
    return s;
  };

  const podglad = () => {
    const os = okno.querySelector(".os-czasu");
    const liscie = rozwin(bloki);
    os.replaceChildren(...liscie.map((b) => {
      const i = el("i", { class: b.typ === "przerwa" ? "przerwa" : plan ? b.cecha : b.rodzaj });
      i.style.flexGrow = plan ? b.tygodnie || 0 : b.s || 0;
      return i;
    }));
    let opis;
    if (plan) {
      const t = suma(bloki, (b) => b.tygodnie);
      const d = new Date(`${meta.elements.start.value}T12:00:00`);
      d.setDate(d.getDate() - ((d.getDay() + 6) % 7) + t * 7 - 1);
      opis = t ? `Razem ${tygodni(t)}${isNaN(d) ? "" : `, do ${d.toLocaleDateString("pl-PL")}`}` : "Dodaj pierwszy mezocykl z palety.";
    } else opis = `Razem ${czas(sekund(bloki))} na miejscu`;
    okno.querySelector("[data-suma]").textContent = opis;
  };
  const przyciski = () => {
    okno.querySelector("[data-cofnij]").disabled = krokHistorii === 0;
    okno.querySelector("[data-ponow]").disabled = krokHistorii === historia.length - 1;
  };
  // Podczas pisania zmieniają się tylko podsumowania, żeby pole nie traciło kursora.
  const odswiez = () => {
    plansza.querySelectorAll(".blok").forEach((e) => {
      const w = znajdz(e.dataset.k);
      if (!w) return;
      e.querySelector("[data-nazwa]").textContent = nazwaBloku(w.b, !w.rodzic);
      e.querySelector("[data-opis]").textContent = opisBloku(w.b);
      const r = w.b.typ === "petla" && e.querySelector("[data-razy]");
      if (r) r.textContent = powi(w.b.serie);
    });
    podglad();
  };
  const rysuj = () => {
    plansza.replaceChildren(rysujListe(bloki, plan ? "mezo" : "krok", null, null));
    podglad();
    przyciski();
  };

  // --- przeciąganie (mysz i dotyk) ---
  let koniecPrzeciagania = null;
  function zacznij(start, zrob, k) {
    if (start.button || koniecPrzeciagania) return;
    let duch = null;
    let cel = null;
    let ostatni = start;
    let klatka = 0;
    const zrodlo = start.currentTarget;
    const znacznik = el("div", { class: "wstaw" });
    const b = zrob();
    const wlasny = k && plansza.querySelector(`[data-k="${CSS.escape(k)}"]`);
    const szukaj = () => {
      znacznik.remove();
      cel = null;
      const pod = document.elementFromPoint(ostatni.clientX, ostatni.clientY);
      let s = pod && pod.closest(".sekwencja, .blok, .plansza");
      if (s && s.matches(".blok")) s = [...s.children].find((x) => x.matches(".sekwencja") && ostatni.clientY > x.getBoundingClientRect().top) || s.parentElement;
      else if (s && s.matches(".plansza")) s = s.firstElementChild;
      while (s && ((wlasny && wlasny.contains(s)) || !pasuje(b, s.cel.poziom))) s = s.parentElement.closest(".sekwencja");
      if (!s) return;
      const dzieci = [...s.children].filter((x) => x.matches(".blok"));
      let i = dzieci.findIndex((x) => { const r = x.getBoundingClientRect(); return ostatni.clientY < r.top + r.height / 2; });
      if (i < 0) i = dzieci.length;
      cel = { ...s.cel, i };
      s.insertBefore(znacznik, dzieci[i] || s.querySelector(":scope > .dodaj"));
    };
    const przewijaj = () => {
      const y = ostatni.clientY;
      const o = y < 70 ? -10 : y > innerHeight - 110 ? 10 : 0;
      if (o) { scrollBy(0, o); szukaj(); }
      klatka = requestAnimationFrame(przewijaj);
    };
    const ruch = (e) => {
      if (e.pointerId !== start.pointerId) return;
      ostatni = e;
      if (!duch) {
        if (Math.hypot(e.clientX - start.clientX, e.clientY - start.clientY) < 6) return;
        duch = el("div", { class: "duch" }, nazwaBloku(b, true) || "Pętla");
        document.body.append(duch);
        document.body.classList.add("przeciaganie");
        if (wlasny) wlasny.classList.add("zrodlo");
        klatka = requestAnimationFrame(przewijaj);
      }
      e.preventDefault();
      duch.style.transform = `translate(${e.clientX + 12}px, ${e.clientY + 8}px)`;
      szukaj();
    };
    const koniec = (e) => {
      if (e.type === "keydown" ? e.key !== "Escape" : e.pointerId !== start.pointerId) return;
      koniecPrzeciagania();
      if (!duch) return;
      // klik po przeciągnięciu nie może dodać bloku drugi raz
      const zjedz = (x) => { x.stopPropagation(); x.preventDefault(); };
      zrodlo.addEventListener("click", zjedz, { capture: true, once: true });
      setTimeout(() => zrodlo.removeEventListener("click", zjedz, { capture: true }), 50);
      if (e.type !== "pointerup" || !cel) return;
      zmien(() => {
        let { i } = cel;
        if (k) {
          const w = znajdz(k);
          wez(w);
          if (w.lista === cel.lista && w.i < i) i--;
        } else nadajKlucze([b], true);
        cel.lista.splice(i, 0, b);
        wybrany = b.k;
      });
      pokaz(b.k);
    };
    koniecPrzeciagania = () => {
      cancelAnimationFrame(klatka);
      removeEventListener("pointermove", ruch);
      for (const z of ["pointerup", "pointercancel", "keydown"]) removeEventListener(z, koniec);
      znacznik.remove();
      if (duch) duch.remove();
      if (wlasny) wlasny.classList.remove("zrodlo");
      document.body.classList.remove("przeciaganie");
      koniecPrzeciagania = null;
    };
    addEventListener("pointermove", ruch, { passive: false });
    for (const z of ["pointerup", "pointercancel", "keydown"]) addEventListener(z, koniec);
  }

  paleta.append(...PALETA.filter(([, l]) => l.length).map(([grupa, lista]) => el("div", {}, el("h2", {}, grupa),
    ...lista.map(([nazwa, klasa, f]) => el("button", { type: "button", class: `klocek ${klasa}`, onpointerdown: (e) => zacznij(e, f), onclick: () => dodaj(f()) }, nazwa)))));

  // --- zapis ---
  const zmieniony = () => metaZmienione || JSON.stringify(bloki) !== zapisane;
  meta.addEventListener("input", () => { metaZmienione = true; podglad(); });
  meta.addEventListener("submit", (e) => { e.preventDefault(); zapisz(); });
  addEventListener("beforeunload", (e) => { if (zmieniony()) e.preventDefault(); });
  okno.querySelector("[data-cofnij]").addEventListener("click", () => przejdz(-1));
  okno.querySelector("[data-ponow]").addEventListener("click", () => przejdz(1));
  addEventListener("keydown", (e) => {
    if (!(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== "z" || e.target.matches("input, select")) return;
    e.preventDefault();
    przejdz(e.shiftKey ? 1 : -1);
  });

  const guzikZapisu = okno.querySelector("[data-zapisz]");
  async function zapisz() {
    if (!meta.reportValidity()) return;
    const f = new FormData(meta);
    const tresc = { ...Object.fromEntries(f), bloki };
    if (!plan) Object.assign(tresc, { rpe: Number(f.get("rpe")), obciazenie: f.getAll("obciazenie"), bol: f.getAll("bol") });
    guzikZapisu.disabled = true;
    powiedz("Zapisuję…");
    try {
      const r = await fetch(okno.dataset.adres, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(tresc) });
      const w = await r.json();
      if (r.ok) {
        metaZmienione = false;
        zapisane = JSON.stringify(bloki);
        location.assign(w.adres);
        return;
      }
      powiedz(w.blad || "Serwer odrzucił zapis.", true);
      const z = w.klucz && znajdz(w.klucz);
      if (z) {
        bledny = wybrany = w.klucz;
        for (let x = z; x.rodzic; x = znajdz(x.rodzic.k)) otwarte.add(x.rodzic.k);
        rysuj();
        pokaz(w.klucz);
      }
    } catch {
      powiedz("Nie udało się zapisać. Sprawdź połączenie z serwerem i spróbuj ponownie.", true);
    }
    guzikZapisu.disabled = false;
  }
  guzikZapisu.addEventListener("click", zapisz);
  rysuj();
})();
