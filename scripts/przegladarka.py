#!/usr/bin/env python3
"""
Lokalna przeglądarka bazy kosmetyków w przeglądarce internetowej.

Uruchamia mały serwer HTTP na 127.0.0.1 (tylko ten komputer) i otwiera stronę z:
  - wyszukiwaniem (marka, nazwa, EAN),
  - filtrami: kategoria, sieć + stan oferty (TAK / wg OBF / brak danych), składnik w INCI, zdjęcie, bez składu,
  - sortowaniem i stronicowaniem,
  - kartą produktu (pełny skład, opis, ceny i linki do sklepów),
  - eksportem bieżącego wyniku do CSV (separator ;, UTF-8 z BOM, jak zestawienie.csv).

Wymaga wcześniej zbudowanej bazy: python scripts/zbuduj_baze.py
Bez zewnętrznych bibliotek (Python 3.8+).

Użycie:
  python scripts/przegladarka.py                 # port 8000, otwiera przeglądarkę
  python scripts/przegladarka.py --port 8080 --nie-otwieraj
  python scripts/przegladarka.py --baza sciezka/do/kosmetyki.sqlite
"""
import argparse
import csv
import io
import json
import pathlib
import sqlite3
import sys
import threading
import webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOMYSLNA_BAZA = ROOT / "data" / "baza" / "kosmetyki.sqlite"
SIECI = ("rossmann", "douglas", "sephora")
STANY = ("TAK", "wg OBF", "brak danych")
SORTOWANIE = {
    "marka": "p.marka", "nazwa": "p.nazwa", "kategoria": "p.kategoria", "pojemnosc": "p.pojemnosc",
    "cena_rossmann": "cena_rossmann", "cena_douglas": "cena_douglas", "cena_sephora": "cena_sephora",
    "skladniki": "skladniki", "id": "p.id",
}
KOLUMNY_CSV = ["ean", "marka", "nazwa", "kategoria", "pojemnosc", "rossmann", "cena_rossmann",
               "douglas", "cena_douglas", "sephora", "cena_sephora", "liczba_skladnikow", "sklad_inci"]


def polacz(sciezka):
    if not pathlib.Path(sciezka).exists():
        sys.exit(f"Brak bazy: {sciezka}\n"
                 "Baza jest tylko lokalna (poza gitem). Jeśli uruchamiasz z worktree, podaj ścieżkę do bazy "
                 "z głównego checkoutu:\n  python scripts/przegladarka.py --baza "
                 "C:/Users/konta/Projects/kosmetyki-baza/data/baza/kosmetyki.sqlite\n"
                 "Jeśli bazy nie ma wcale, uruchom najpierw: python scripts/zbuduj_baze.py")
    db = sqlite3.connect(f"file:{sciezka}?mode=ro", uri=True, check_same_thread=False)
    db.row_factory = sqlite3.Row
    return db


def warunki(q):
    """Buduje klauzulę WHERE i parametry z filtrów zapytania. Wszystko parametryzowane."""
    where, par = [], []
    tekst = (q.get("q") or [""])[0].strip()
    if tekst:
        where.append("(p.marka LIKE ? OR p.nazwa LIKE ? OR p.ean LIKE ? OR p.id IN "
                     "(SELECT produkt_id FROM produkt_ean WHERE ean LIKE ?))")
        par += [f"%{tekst}%"] * 4
    kat = (q.get("kategoria") or [""])[0]
    if kat:
        where.append("p.kategoria LIKE ?")
        par.append(f"{kat}%")
    skl = (q.get("skladnik") or [""])[0].strip()
    if skl:
        where.append("p.id IN (SELECT ps.produkt_id FROM produkt_skladnik ps JOIN skladnik s "
                     "ON s.id = ps.skladnik_id WHERE s.nazwa LIKE ?)")
        par.append(f"%{skl.upper()}%")
    siec = (q.get("siec") or [""])[0]
    stan = (q.get("stan") or [""])[0]
    if siec in SIECI and stan in STANY:
        if stan == "TAK":
            where.append("EXISTS (SELECT 1 FROM oferta o WHERE o.produkt_id=p.id AND o.siec=? AND o.zrodlo='sklep')")
        elif stan == "wg OBF":
            where.append("EXISTS (SELECT 1 FROM oferta o WHERE o.produkt_id=p.id AND o.siec=? AND o.zrodlo<>'sklep')"
                         " AND NOT EXISTS (SELECT 1 FROM oferta o WHERE o.produkt_id=p.id AND o.siec=? AND o.zrodlo='sklep')")
            par.append(siec)
        else:
            where.append("NOT EXISTS (SELECT 1 FROM oferta o WHERE o.produkt_id=p.id AND o.siec=?)")
        par.append(siec)
    elif siec in SIECI and stan == "":
        where.append("EXISTS (SELECT 1 FROM oferta o WHERE o.produkt_id=p.id AND o.siec=?)")
        par.append(siec)
    ceny = []
    for klucz, op in (("cena_od", ">="), ("cena_do", "<=")):
        surowa = (q.get(klucz) or [""])[0].strip().replace(",", ".")
        if surowa:
            ceny.append((op, float(surowa)))  # ValueError -> 400 w do_GET
    if ceny:
        # cena dotyczy wybranej sieci, a bez wyboru sieci - dowolnej z sieci
        filtr_sieci = "AND o.siec=?" if siec in SIECI else ""
        for op, wartosc in ceny:
            # każdy warunek (od/do) osobno: oferta z ceną w zakresie
            where.append(f"EXISTS (SELECT 1 FROM oferta o WHERE o.produkt_id=p.id {filtr_sieci} AND o.cena {op} ?)")
            if filtr_sieci:
                par.append(siec)
            par.append(wartosc)
    if (q.get("zdjecie") or [""])[0] == "1":
        where.append("COALESCE(p.zdjecie,'') <> ''")
    if (q.get("bez_skladu") or [""])[0] == "1":
        where.append("COALESCE(p.sklad_inci,'') = ''")
    return ("WHERE " + " AND ".join(where)) if where else "", par


SELECT_LISTY = """
SELECT p.id, p.ean, p.marka, p.nazwa, p.kategoria, p.pojemnosc, p.zdjecie, p.sklad_inci,
  (SELECT COUNT(*) FROM produkt_skladnik ps WHERE ps.produkt_id = p.id) AS skladniki,
  (SELECT group_concat(nazwa, ', ') FROM (SELECT s.nazwa FROM produkt_skladnik ps JOIN skladnik s
     ON s.id = ps.skladnik_id WHERE ps.produkt_id = p.id ORDER BY ps.pozycja)) AS lista_skladnikow,
  (CASE WHEN EXISTS(SELECT 1 FROM oferta o WHERE o.produkt_id=p.id AND o.siec='rossmann' AND o.zrodlo='sklep') THEN 'TAK'
        WHEN EXISTS(SELECT 1 FROM oferta o WHERE o.produkt_id=p.id AND o.siec='rossmann') THEN 'wg OBF'
        ELSE 'brak danych' END) AS rossmann,
  (SELECT MIN(o.cena) FROM oferta o WHERE o.produkt_id=p.id AND o.siec='rossmann') AS cena_rossmann,
  (CASE WHEN EXISTS(SELECT 1 FROM oferta o WHERE o.produkt_id=p.id AND o.siec='douglas' AND o.zrodlo='sklep') THEN 'TAK'
        WHEN EXISTS(SELECT 1 FROM oferta o WHERE o.produkt_id=p.id AND o.siec='douglas') THEN 'wg OBF'
        ELSE 'brak danych' END) AS douglas,
  (SELECT MIN(o.cena) FROM oferta o WHERE o.produkt_id=p.id AND o.siec='douglas') AS cena_douglas,
  (CASE WHEN EXISTS(SELECT 1 FROM oferta o WHERE o.produkt_id=p.id AND o.siec='sephora') THEN 'wg OBF'
        ELSE 'brak danych' END) AS sephora,
  (SELECT MIN(o.cena) FROM oferta o WHERE o.produkt_id=p.id AND o.siec='sephora') AS cena_sephora
FROM produkt p
"""


def lista(db, q):
    where, par = warunki(q)
    sort = (q.get("sort") or ["marka"])[0]
    kier = "DESC" if (q.get("kierunek") or ["asc"])[0] == "desc" else "ASC"
    kol = SORTOWANIE.get(sort, "p.marka")
    try:
        na_stronie = min(max(int((q.get("na_stronie") or ["50"])[0]), 1), 500)
        strona = max(int((q.get("strona") or ["1"])[0]), 1)
    except ValueError:
        na_stronie, strona = 50, 1
    razem = db.execute(f"SELECT COUNT(*) FROM produkt p {where}", par).fetchone()[0]
    # Zapytanie zewnętrzne, żeby sortować po kolumnach wyliczonych w SELECT.
    sql = (f"SELECT * FROM ({SELECT_LISTY}) AS p {where} "
           f"ORDER BY ({kol} IS NULL OR {kol} = ''), {kol} {kier}, p.id LIMIT ? OFFSET ?")
    wiersze = db.execute(sql, par + [na_stronie, (strona - 1) * na_stronie]).fetchall()
    return {"razem": razem, "strona": strona, "na_stronie": na_stronie,
            "produkty": [dict(w) for w in wiersze]}


def szczegoly(db, pid):
    p = db.execute("SELECT * FROM produkt WHERE id=?", (pid,)).fetchone()
    if p is None:
        return None
    produkt = dict(p)
    produkt["eany"] = [r[0] for r in db.execute("SELECT ean FROM produkt_ean WHERE produkt_id=?", (pid,))]
    produkt["oferty"] = [dict(r) for r in db.execute(
        "SELECT siec, zrodlo, id_w_sklepie, cena, cena_przed_obnizka, dostepnosc, link, data_pobrania "
        "FROM oferta WHERE produkt_id=? ORDER BY siec, zrodlo", (pid,))]
    produkt["skladniki"] = [dict(r) for r in db.execute(
        "SELECT s.nazwa, ps.pozycja FROM produkt_skladnik ps JOIN skladnik s ON s.id=ps.skladnik_id "
        "WHERE ps.produkt_id=? ORDER BY ps.pozycja", (pid,))]
    return produkt


def csv_wynik(db, q):
    where, par = warunki(q)
    sql = f"SELECT * FROM ({SELECT_LISTY}) AS p {where} ORDER BY p.marka, p.nazwa"
    bufor = io.StringIO()
    w = csv.writer(bufor, delimiter=";")
    w.writerow(KOLUMNY_CSV)
    for r in db.execute(sql, par):
        w.writerow([r["ean"], r["marka"], r["nazwa"], r["kategoria"], r["pojemnosc"],
                    r["rossmann"], r["cena_rossmann"], r["douglas"], r["cena_douglas"],
                    r["sephora"], r["cena_sephora"], r["skladniki"], r["sklad_inci"]])
    return ("﻿" + bufor.getvalue()).encode("utf-8")


def kategorie(db):
    return [r[0] for r in db.execute(
        "SELECT DISTINCT SUBSTR(kategoria, 1, INSTR(kategoria||'-','-')-1) FROM produkt WHERE kategoria<>'' ORDER BY 1")]


def utworz_handler(db, strona_html):
    class Handler(BaseHTTPRequestHandler):
        def _wyslij(self, kod, typ, dane, dodatkowe=None):
            self.send_response(kod)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(dane)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (dodatkowe or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(dane)

        def _json(self, obj, kod=200):
            self._wyslij(kod, "application/json; charset=utf-8",
                         json.dumps(obj, ensure_ascii=False).encode("utf-8"))

        def do_GET(self):
            url = urlparse(self.path)
            q = parse_qs(url.query)
            try:
                if url.path == "/":
                    self._wyslij(200, "text/html; charset=utf-8", strona_html.encode("utf-8"))
                elif url.path == "/api/produkty":
                    self._json(lista(db, q))
                elif url.path == "/api/produkt":
                    wynik = szczegoly(db, int((q.get("id") or ["0"])[0]))
                    self._json(wynik or {"blad": "nie znaleziono"}, 200 if wynik else 404)
                elif url.path == "/api/kategorie":
                    self._json(kategorie(db))
                elif url.path == "/api/csv":
                    self._wyslij(200, "text/csv; charset=utf-8", csv_wynik(db, q),
                                 {"Content-Disposition": 'attachment; filename="wynik.csv"'})
                else:
                    self._json({"blad": "brak strony"}, 404)
            except ValueError:
                self._json({"blad": "złe parametry"}, 400)

        def log_message(self, fmt, *args):
            pass  # bez śmiecenia w konsoli

    return Handler


STRONA = r"""<!DOCTYPE html>
<html lang="pl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Baza kosmetyków - przeglądarka</title>
<style>
 :root{--tlo:#f6f5f2;--karta:#fff;--tekst:#222;--szary:#777;--ramka:#e2dfd8;--akcent:#8a4f7d;
   --tak:#2e7d4f;--obf:#b7791f;--brak:#aaa}
 *{box-sizing:border-box}
 body{margin:0;font:14px/1.45 system-ui,Segoe UI,Arial,sans-serif;background:var(--tlo);color:var(--tekst)}
 header{position:sticky;top:0;z-index:5;background:var(--karta);border-bottom:1px solid var(--ramka);padding:12px 16px}
 h1{font-size:17px;margin:0 0 10px}
 .filtry{display:flex;flex-wrap:wrap;gap:8px;align-items:end}
 .filtry label{display:flex;flex-direction:column;font-size:12px;color:var(--szary);gap:3px}
 input,select,button{font:inherit;padding:6px 8px;border:1px solid #cfcac0;border-radius:6px;background:#fff}
 input[type=search]{width:260px}
 input.skl{width:180px}
 select{max-width:240px}
 button{cursor:pointer}
 button.glowny{background:var(--akcent);color:#fff;border-color:var(--akcent)}
 .pasek{display:flex;justify-content:space-between;align-items:center;margin:10px 16px;color:var(--szary)}
 .tabela-wrap{margin:0 16px 24px;background:var(--karta);border:1px solid var(--ramka);border-radius:8px;overflow:auto}
 table{width:100%;border-collapse:collapse}
 th,td{padding:7px 9px;border-bottom:1px solid #eee;text-align:left;vertical-align:top}
 th{position:sticky;top:0;background:#faf9f6;font-weight:600;cursor:pointer;white-space:nowrap;user-select:none}
 tr.wiersz{cursor:pointer}
 tr.wiersz:hover{background:#fbf7fb}
 td.num{text-align:right;white-space:nowrap}
 .nazwa{max-width:360px}
 .skl-lista{max-width:460px;font-size:12px;color:#444;display:-webkit-box;-webkit-line-clamp:4;
   -webkit-box-orient:vertical;overflow:hidden}
 .marka{font-weight:600}
 .szary{color:var(--szary);font-size:12px}
 .st{display:inline-block;padding:1px 6px;border-radius:9px;font-size:11px;color:#fff;white-space:nowrap}
 .st.TAK{background:var(--tak)} .st.obf{background:var(--obf)} .st.brak{background:var(--brak)}
 .sieci{white-space:nowrap}
 .sieci div{margin:1px 0}
 .szuflada{position:fixed;top:0;right:0;height:100%;width:min(560px,96vw);background:var(--karta);
   box-shadow:-6px 0 24px rgba(0,0,0,.15);transform:translateX(105%);transition:transform .2s;overflow:auto;z-index:10;padding:18px}
 .szuflada.otwarta{transform:none}
 .szuflada h2{font-size:16px;margin:4px 0 2px}
 .zamknij{float:right}
 .zdj{max-width:140px;max-height:140px;float:right;margin:0 0 8px 12px;border-radius:6px;border:1px solid var(--ramka)}
 .sklad{font-size:13px;line-height:1.6;background:#faf9f6;border:1px solid var(--ramka);padding:10px;border-radius:6px;max-height:320px;overflow:auto}
 dl{display:grid;grid-template-columns:auto 1fr;gap:4px 12px;margin:10px 0}
 dt{color:var(--szary)}
 dd{margin:0;word-break:break-word}
 a{color:var(--akcent)}
 .puste{padding:30px;text-align:center;color:var(--szary)}
 .pag{display:flex;gap:6px;align-items:center}
</style></head>
<body>
<header>
 <h1>Baza kosmetyków <span class="szary" id="stan"></span></h1>
 <div class="filtry">
  <label>Szukaj (marka, nazwa, EAN)<input type="search" id="q" placeholder="np. niacinamide, the ordinary, 5906…"></label>
  <label>Składnik w INCI<input type="search" class="skl" id="skladnik" placeholder="np. NIACINAMIDE"></label>
  <label>Kategoria<select id="kategoria"><option value="">wszystkie</option></select></label>
  <label>Sieć<select id="siec"><option value="">dowolna</option><option>rossmann</option><option>douglas</option><option>sephora</option></select></label>
  <label>Stan oferty<select id="stan_oferty">
    <option value="">dowolny</option><option>TAK</option><option>wg OBF</option><option>brak danych</option></select></label>
  <label><span>&nbsp;</span><span><input type="checkbox" id="zdjecie"> ze zdjęciem</span></label>
  <label><span>&nbsp;</span><span><input type="checkbox" id="bez_skladu"> bez składu</span></label>
  <label>Cena od (zł)<input type="number" min="0" step="0.01" id="cena_od" style="width:100px"></label>
  <label>Cena do (zł)<input type="number" min="0" step="0.01" id="cena_do" style="width:100px"></label>
  <label>Na stronie<select id="na_stronie"><option>25</option><option selected>50</option><option>100</option><option>250</option></select></label>
  <button class="glowny" id="czysc">Wyczyść filtry</button>
  <button id="csv">Pobierz CSV</button>
 </div>
</header>
<div class="pasek">
  <div id="podsum"></div>
  <div class="pag"><button id="poprz">&larr;</button><span id="strona"></span><button id="nast">&rarr;</button></div>
</div>
<div class="tabela-wrap">
<table>
 <thead><tr>
  <th data-k="marka">Marka</th><th data-k="nazwa">Produkt</th><th data-k="kategoria">Kategoria</th>
  <th data-k="pojemnosc">Poj.</th><th>Sieci (stan / cena)</th><th>Składniki (INCI)</th>
 </tr></thead>
 <tbody id="cialo"></tbody>
</table>
</div>
<aside class="szuflada" id="szuflada"></aside>

<script>
const $ = id => document.getElementById(id);
const stany = {"TAK": "TAK", "wg OBF": "wg OBF", "brak danych": "brak"};
let sort = "marka", kier = "asc", strona = 1, timer = null, zapytanie = 0;

function esc(s){return String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
function cena(v){return v==null ? "" : Number(v).toFixed(2).replace(".", ",") + " zł";}
function stanSpan(st){const k = stany[st] || "brak"; const cls = k==="TAK"?"TAK":(k==="wg OBF"?"obf":"brak");
  return `<span class="st ${cls}">${esc(st)}</span>`;}

function parametry(){
  const p = new URLSearchParams();
  const pola = {q:"q", skladnik:"skladnik", kategoria:"kategoria", siec:"siec", stan:"stan_oferty",
                cena_od:"cena_od", cena_do:"cena_do"};
  for (const [k, id] of Object.entries(pola)) { const v = $(id).value.trim(); if (v) p.set(k, v); }
  if ($("zdjecie").checked) p.set("zdjecie", "1");
  if ($("bez_skladu").checked) p.set("bez_skladu", "1");
  p.set("sort", sort); p.set("kierunek", kier); p.set("strona", strona); p.set("na_stronie", $("na_stronie").value);
  return p;
}

async function laduj(){
  const nr = ++zapytanie;
  const r = await fetch("/api/produkty?" + parametry());
  const d = await r.json();
  if (nr !== zapytanie) return;
  const od = (d.strona-1)*d.na_stronie + 1, do_ = Math.min(d.strona*d.na_stronie, d.razem);
  $("podsum").textContent = d.razem ? `Znaleziono ${d.razem} — pokazano ${od}–${do_}` : "Brak wyników";
  $("strona").textContent = `${d.strona} / ${Math.max(1, Math.ceil(d.razem/d.na_stronie))}`;
  $("poprz").disabled = d.strona <= 1;
  $("nast").disabled = d.strona * d.na_stronie >= d.razem;
  const cialo = $("cialo");
  if (!d.produkty.length){ cialo.innerHTML = `<tr><td colspan="6" class="puste">Nic nie pasuje do filtrów.</td></tr>`; return; }
  cialo.innerHTML = d.produkty.map(p => `
    <tr class="wiersz" data-id="${p.id}">
      <td class="marka">${esc(p.marka) || '<span class="szary">—</span>'}</td>
      <td class="nazwa">${esc(p.nazwa)}<div class="szary">${esc(p.ean)}</div></td>
      <td class="szary">${esc((p.kategoria||"").split("-").slice(-1)[0])}</td>
      <td class="sieci">${esc(p.pojemnosc)}</td>
      <td class="sieci">
        ${["rossmann","douglas","sephora"].map(s => `<div>${s}: ${stanSpan(p[s])} ${cena(p["cena_"+s])}</div>`).join("")}
      </td>
      <td class="skl-lista" title="${esc(p.lista_skladnikow)}">${esc(p.lista_skladnikow) || '<span class="szary">brak składu</span>'}</td>
    </tr>`).join("");
  cialo.querySelectorAll("tr.wiersz").forEach(tr => tr.onclick = () => pokaz(tr.dataset.id));
}

function odswiez(natychmiast){
  strona = 1;
  clearTimeout(timer);
  timer = setTimeout(laduj, natychmiast ? 0 : 250);
}

async function pokaz(id){
  const r = await fetch("/api/produkt?id=" + id);
  const p = await r.json();
  const oferty = p.oferty.length ? p.oferty.map(o => `
    <div style="margin-bottom:6px"><b>${esc(o.siec)}</b> — ${esc(o.zrodlo==="sklep" ? "sklep" : "wg OBF")}
    ${o.cena!=null ? " · " + cena(o.cena) : ""}${o.cena_przed_obnizka ? ` <span class="szary">(przed: ${cena(o.cena_przed_obnizka)})</span>` : ""}
    ${o.link ? `<br><a href="${esc(o.link)}" target="_blank" rel="noopener noreferrer">${esc(o.link.slice(0,80))}…</a>` : ""}
    <div class="szary">pobrano: ${esc(o.data_pobrania)}</div></div>`).join("")
    : '<span class="szary">brak ofert</span>';
  const sklad = p.skladniki.length ? p.skladniki.map(s => s.nazwa).join(", ") : "";
  $("szuflada").innerHTML = `
    <button class="zamknij" id="zamknij">✕</button>
    ${p.zdjecie ? `<img class="zdj" src="${esc(p.zdjecie)}" alt="" referrerpolicy="no-referrer" onerror="this.remove()">` : ""}
    <div class="szary">${esc(p.marka)}</div>
    <h2>${esc(p.nazwa)}</h2>
    <div class="szary">${esc(p.kategoria)}</div>
    <dl>
      <dt>EAN</dt><dd>${esc(p.ean) || "—"}</dd>
      <dt>Wszystkie EAN</dt><dd>${esc(p.eany.join(", ")) || "—"}</dd>
      <dt>Pojemność</dt><dd>${esc(p.pojemnosc) || "—"}</dd>
      <dt>Źródło składu</dt><dd>${esc(p.zrodlo_skladu) || "—"}</dd>
      <dt>Open Beauty Facts</dt><dd>${p.obf_link ? `<a href="${esc(p.obf_link)}" target="_blank" rel="noopener noreferrer">${esc(p.obf_id)}</a>` : "—"}</dd>
    </dl>
    <h3 style="font-size:14px">Oferty</h3>${oferty}
    ${p.opis ? `<h3 style="font-size:14px">Opis</h3><p>${esc(p.opis)}</p>` : ""}
    <h3 style="font-size:14px">Skład (INCI) — ${p.skladniki.length} składników</h3>
    <div class="sklad">${esc(p.sklad_inci) || '<span class="szary">brak składu</span>'}</div>
    ${sklad ? `<details style="margin-top:8px"><summary>Składniki znormalizowane</summary><p class="szary">${esc(sklad)}</p></details>` : ""}
  `;
  $("szuflada").classList.add("otwarta");
  $("zamknij").onclick = () => $("szuflada").classList.remove("otwarta");
}

document.querySelectorAll("th[data-k]").forEach(th => th.onclick = () => {
  const k = th.dataset.k;
  kier = (sort === k && kier === "asc") ? "desc" : "asc"; sort = k; strona = 1; laduj();
});
["q","skladnik","cena_od","cena_do"].forEach(id => $(id).addEventListener("input", () => odswiez(false)));
["kategoria","siec","stan_oferty","zdjecie","bez_skladu","na_stronie"].forEach(id => $(id).addEventListener("change", () => odswiez(true)));
$("poprz").onclick = () => { strona--; laduj(); };
$("nast").onclick = () => { strona++; laduj(); };
$("czysc").onclick = () => { ["q","skladnik","cena_od","cena_do"].forEach(i => $(i).value=""); ["kategoria","siec","stan_oferty"].forEach(i => $(i).value="");
  $("zdjecie").checked = false; $("bez_skladu").checked = false; strona = 1; laduj(); };
$("csv").onclick = () => { window.location = "/api/csv?" + parametry(); };
document.addEventListener("keydown", e => { if (e.key === "Escape") $("szuflada").classList.remove("otwarta"); });

(async () => {
  const kat = await (await fetch("/api/kategorie")).json();
  kat.forEach(k => { const o = document.createElement("option"); o.textContent = k; o.value = k; $("kategoria").appendChild(o); });
  laduj();
})();
</script>
</body></html>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--baza", default=str(DOMYSLNA_BAZA), help="ścieżka do kosmetyki.sqlite")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--nie-otwieraj", action="store_true", help="nie otwieraj przeglądarki automatycznie")
    args = ap.parse_args()

    db = polacz(args.baza)
    serwer = ThreadingHTTPServer(("127.0.0.1", args.port), utworz_handler(db, STRONA))
    adres = f"http://127.0.0.1:{args.port}/"
    print(f"Przeglądarka bazy: {adres}  (Ctrl+C kończy)")
    if not args.nie_otwieraj:
        threading.Timer(0.7, lambda: webbrowser.open(adres)).start()
    try:
        serwer.serve_forever()
    except KeyboardInterrupt:
        print("\nZatrzymano.")
    finally:
        serwer.server_close()


if __name__ == "__main__":
    main()
