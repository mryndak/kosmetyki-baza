#!/usr/bin/env python3
"""
Pobiera produkty pielęgnacyjne z Rossmann.pl (mapa strony -> karty produktów).

Zapisuje tylko dane faktograficzne: EAN, marka, nazwa, kategoria, cena, skład, link.
Jedno zapytanie na raz, z przerwą. Przy blokadzie (403/429) przerywa i zapisuje to
w data/sklepy/blokady.log - zabezpieczeń nie obchodzimy.
Można przerwać i uruchomić ponownie: pobrane produkty są pomijane.

Użycie:  python scripts/rossmann_pobierz.py [--limit N] [--delay 1.0] [--tylko-lista]
"""
import argparse
import datetime
import gzip
import html
import json
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "sklepy"
BASE = "https://www.rossmann.pl"
UA = "kosmetyki-baza-research/0.1"

# pielęgnacja twarzy, ciała i włosów (bez perfum, makijażu, akcesoriów, higieny jamy ustnej i intymnej)
WLACZ = re.compile(
    r"^(pielegnacja-i-higiena/(twarz|cialo|dlonie-i-stopy|dermokosmetyki)"
    r"|wlosy/(mycie-wlosow|pielegnacja-wlosow|skora-glowy)"
    r"|mezczyzna/(pielegnacja|wlosy/(szampony-i-odzywki|pielegnacja-skory-glowy)|higiena/zele-pod-prysznic)"
    r"|dziecko/(pielegnacja-dziecka|higiena-dziecka/(mycie-i-kapiel|szampony-i-odzywki-dla-dzieci)))(/|,|$)"
)
WYKLUCZ = re.compile(r"akcesoria|depilacja-twarzy/pesety|wklady-i-ostrza|gabki")


def pobierz(url):
    url = urllib.parse.quote(url, safe=":/?&=,%+-._~()!*';@")  # adresy z np. "º"
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=60) as r:
        body = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
    return body.decode("utf-8", "replace")


def locs(url):
    return [html.unescape(u) for u in re.findall(r"<loc>([^<]+)", pobierz(url))]


def lista_produktow():
    kategorie = {}
    for u in locs(BASE + "/sitemap/categories.xml"):
        sciezka = u.split("/kategoria/")[-1]
        if WLACZ.search(sciezka) and not WYKLUCZ.search(sciezka):
            kategorie[sciezka.rsplit(",", 1)[1]] = sciezka.rsplit(",", 1)[0]
    produkty = [u for u in locs(BASE + "/sitemap/products.xml") if u.rsplit(",", 1)[-1] in kategorie]
    return produkty, kategorie


def tekst(fragment):
    t = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>", "\n", fragment)
    t = html.unescape(re.sub(r"<[^>]+>", "", t)).replace("\xa0", " ")
    return "\n".join(" ".join(w.split()) for w in t.split("\n") if w.strip())


def parsuj(strona, url):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', strona, re.S)
    stan = json.loads(m.group(1))["props"]["pageProps"]["initialState"]["product"]
    p = stan["product"]
    sklad = "\n".join(
        tekst(s.get("html") or "")
        for s in (stan.get("productDetails", {}).get("data") or [])
        if s.get("type") == "CharacterComponents"
    )
    opis = "\n".join(
        tekst(s.get("html") or "")
        for s in (stan.get("productDetails", {}).get("data") or [])
        if s.get("type") == "Text"
    )
    zdjecia = p.get("pictures") or [{}]
    return {
        "opis": opis,
        "zdjecie": zdjecia[0].get("large") or "",
        "id_sklepu": str(p.get("id") or ""),
        "ean": [str(e) for e in (p.get("eanNumber") or [])],
        "marka": p.get("brand") or "",
        "nazwa": " ".join(filter(None, [p.get("name"), p.get("caption")])),
        "pojemnosc": p.get("unit") or "",
        "kategoria": p.get("category") or "",
        "cena": p.get("price"),
        "cena_przed_obnizka": p.get("oldPrice"),
        "dostepnosc": p.get("availability") or "",
        "sklad": sklad,
        "link": url,
        "data_pobrania": datetime.date.today().isoformat(),
    }


def zapisz_blokade(info):
    with open(OUT / "blokady.log", "a", encoding="utf-8") as f:
        f.write(f"{datetime.datetime.now().isoformat(timespec='seconds')}\trossmann\t{info}\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, help="maksymalna liczba nowych produktów")
    ap.add_argument("--delay", type=float, default=1.0, help="przerwa między zapytaniami [s]")
    ap.add_argument("--tylko-lista", action="store_true", help="tylko policz produkty")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)

    urls, kategorie = lista_produktow()
    print(f"Kategorie: {len(kategorie)}, produkty w zakresie: {len(urls)}", flush=True)
    (OUT / "rossmann_lista.txt").write_text("\n".join(urls) + "\n", "utf-8")
    if args.tylko_lista:
        return

    plik = OUT / "rossmann.jsonl"
    gotowe = set()
    if plik.exists():
        for linia in plik.read_text("utf-8").split("\n"):
            try:
                gotowe.add(json.loads(linia)["link"])
            except (ValueError, KeyError):
                pass
    todo = [u for u in urls if u not in gotowe][: args.limit]
    print(f"Już pobrane: {len(gotowe)}, do pobrania: {len(todo)}", flush=True)

    bledy_z_rzedu = 0
    with open(plik, "a", encoding="utf-8") as f:
        for i, url in enumerate(todo, 1):
            try:
                rekord = parsuj(pobierz(url), url)
                f.write(json.dumps(rekord, ensure_ascii=False) + "\n")
                f.flush()
                bledy_z_rzedu = 0
            except urllib.error.HTTPError as e:
                if e.code in (403, 429):
                    zapisz_blokade(f"HTTP {e.code} po {i - 1} produktach: {url}")
                    sys.exit(f"Blokada (HTTP {e.code}) - przerywam.")
                print(f"HTTP {e.code}: {url}", flush=True)
                bledy_z_rzedu += e.code != 404
            except Exception as e:  # sieć lub zmieniony układ strony
                print(f"Błąd {type(e).__name__}: {e}: {url}", flush=True)
                bledy_z_rzedu += 1
            if bledy_z_rzedu >= 15:
                zapisz_blokade(f"15 błędów z rzędu po {i} produktach: {url}")
                sys.exit("Zbyt wiele błędów z rzędu - przerywam.")
            if i % 200 == 0:
                print(f"{i}/{len(todo)}", flush=True)
            time.sleep(args.delay)
    print("Gotowe.")


if __name__ == "__main__":
    main()
