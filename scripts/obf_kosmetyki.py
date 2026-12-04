#!/usr/bin/env python3
"""
Baza kosmetyków i składów INCI z Open Beauty Facts (CSV, z kodami EAN).

Co robi:
  1. pobiera oficjalny eksport Open Beauty Facts (plik TSV) albo używa Twojego pliku (--input),
  2. filtruje produkty: sprzedawane w Douglasie (pole "stores") lub wybranych marek,
  3. zapisuje trzy pliki CSV:
       produkty.csv          - jeden wiersz = jeden produkt (EAN, marka, nazwa, skład...)
       skladniki.csv         - jeden wiersz = jeden składnik produktu (format długi)
       indeks_skladnikow.csv - ile produktów zawiera dany składnik

Wymagania: Python 3.8+, bez dodatkowych bibliotek.

Przykłady:
  python obf_kosmetyki.py
  python obf_kosmetyki.py --brands "Douglas Collection,Lancôme,The Ordinary"
  python obf_kosmetyki.py --all-poland          # wszystkie produkty z Polski, nie tylko Douglas
  python obf_kosmetyki.py --input moj_plik.csv  # bez pobierania
  python obf_kosmetyki.py --delimiter ","       # separator przecinek zamiast średnika
"""
import argparse
import csv
import datetime
import gzip
import os
import re
import sys
import urllib.request
from collections import Counter, defaultdict

DUMP_URL = "https://static.openbeautyfacts.org/data/en.openbeautyfacts.org.products.csv"

DEFAULT_BRANDS = [
    "Douglas", "Douglas Collection", "Lancôme", "Estée Lauder", "Clarins", "Caudalie",
    "Kiehl's", "The Ordinary", "Shiseido", "Biotherm", "Clinique", "Rituals", "Kérastase",
    "Olaplex", "Aveda", "Sisley", "La Mer", "SKIN1004", "Anua", "Medicube", "Embryolisse",
    "Sol de Janeiro", "Nuxe", "Vichy", "La Roche-Posay", "CeraVe", "Nivea", "Dr Irena Eris",
]


# ---------------------------------------------------------------- pomocnicze
def download(url, dest):
    print(f"Pobieram {url}\n  -> {dest}")
    req = urllib.request.Request(url, headers={"User-Agent": "kosmetyki-baza-edukacyjna/1.0"})
    with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if total:
                print(f"\r  {done/1e6:.0f} / {total/1e6:.0f} MB", end="", flush=True)
            else:
                print(f"\r  {done/1e6:.0f} MB", end="", flush=True)
    print("\nGotowe.")


def ean_valid(code):
    """Sprawdza sumę kontrolną EAN-8 / EAN-13 (UPC-12 z zerem na początku też przejdzie)."""
    if not code.isdigit() or len(code) not in (8, 12, 13):
        return False
    if len(code) == 12:
        code = "0" + code
    digits = [int(c) for c in code]
    check = digits[-1]
    body = digits[:-1]
    if len(code) == 13:
        s = sum(d * (3 if i % 2 else 1) for i, d in enumerate(body))
    else:
        s = sum(d * (1 if i % 2 else 3) for i, d in enumerate(body))
    return (10 - s % 10) % 10 == check


def split_ingredients(text):
    """Dzieli listę INCI po przecinkach, ale nie w nawiasach i nie w '1,2-Hexanediol'."""
    if not text:
        return []
    text = text.strip()
    text = re.sub(r"^\s*(ingredients?|składniki|skład|inci)\s*:\s*", "", text, flags=re.I)
    parts, buf, depth = [], [], 0
    for i, ch in enumerate(text):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        if ch in ",;" and depth == 0:
            prev_c = text[i - 1] if i else ""
            next_c = text[i + 1] if i + 1 < len(text) else ""
            if ch == "," and prev_c.isdigit() and next_c.isdigit():
                buf.append(ch)          # 1,2-Hexanediol
                continue
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    out = []
    for p in parts:
        p = " ".join(p.split()).strip(" .")
        if p:
            out.append(p)
    return out


def normalize(name):
    n = name.replace("α-", "ALPHA-").replace("*", "")
    n = re.sub(r"\s+", " ", n).strip(" .").upper()
    return n


def pick(row, *names):
    for n in names:
        v = row.get(n)
        if v:
            return v.strip()
    return ""


def matches(row, brands_l, all_poland):
    stores = pick(row, "stores", "stores_tags").lower()
    brands = pick(row, "brands", "brands_tags").lower()
    countries = pick(row, "countries_en", "countries", "countries_tags").lower()
    if "douglas" in stores:
        return True
    if any(b in brands for b in brands_l):
        return True
    if all_poland and ("poland" in countries or "polska" in countries or "en:poland" in countries):
        return True
    return False


# ---------------------------------------------------------------- główna część
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", help="gotowy plik TSV/CSV z Open Beauty Facts (jeśli pominięty, zostanie pobrany)")
    ap.add_argument("--outdir", default="obf_output", help="katalog wynikowy (domyślnie obf_output)")
    ap.add_argument("--brands", help="marki oddzielone przecinkami (zastępuje listę domyślną)")
    ap.add_argument("--no-brands", action="store_true", help="filtruj tylko po sklepie Douglas")
    ap.add_argument("--all-poland", action="store_true", help="dołącz wszystkie produkty z Polski")
    ap.add_argument("--keep-without-ingredients", action="store_true", help="zachowaj produkty bez składu")
    ap.add_argument("--delimiter", default=";", help="separator kolumn w CSV (domyślnie ';' - poprawnie otwiera się w polskim Excelu)")
    args = ap.parse_args()

    os.makedirs(args.outdir, exist_ok=True)
    src = args.input
    if not src:
        src = os.path.join(args.outdir, "openbeautyfacts_dump.tsv")
        if not os.path.exists(src):
            download(DUMP_URL, src)
        else:
            print(f"Używam już pobranego pliku: {src}")

    if args.no_brands:
        brands_l = []
    elif args.brands:
        brands_l = [b.strip().lower() for b in args.brands.split(",") if b.strip()]
    else:
        brands_l = [b.lower() for b in DEFAULT_BRANDS]

    csv.field_size_limit(min(sys.maxsize, 2**31 - 1))
    today = datetime.date.today().isoformat()

    products, long_rows = [], []
    seen = set()
    total = 0
    opener = gzip.open if src.endswith(".gz") else open
    with opener(src, "rt", encoding="utf-8", errors="replace", newline="") as f:
        # eksport OBF to TSV (rozszerzenie .csv jest mylące); bez cudzysłowów
        reader = csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)
        cols = reader.fieldnames or []
        if "code" not in cols:
            sys.exit(f"Nie znaleziono kolumny 'code'. Kolumny w pliku: {cols[:15]}")
        for row in reader:
            total += 1
            code = (row.get("code") or "").strip()
            if not code or code in seen:
                continue
            if not matches(row, brands_l, args.all_poland):
                continue
            inci_text = pick(row, "ingredients_text", "ingredients_text_pl", "ingredients_text_en")
            if not inci_text and not args.keep_without_ingredients:
                continue
            seen.add(code)
            ingredients = split_ingredients(inci_text)
            name = pick(row, "product_name", "product_name_pl", "product_name_en", "generic_name")
            last_mod = pick(row, "last_modified_datetime", "last_modified_t")
            products.append({
                "ean": code,
                "ean_poprawny": "TAK" if ean_valid(code) else "NIE",
                "marka": pick(row, "brands"),
                "produkt": name,
                "kategorie": pick(row, "categories_en", "categories"),
                "pojemnosc": pick(row, "quantity"),
                "sklepy": pick(row, "stores"),
                "kraje": pick(row, "countries_en", "countries"),
                "liczba_skladnikow": len(ingredients),
                "sklad_inci": inci_text,
                "link_obf": pick(row, "url") or f"https://world.openbeautyfacts.org/product/{code}",
                "ostatnia_edycja_obf": last_mod,
                "data_pobrania": today,
            })
            for pos, ing in enumerate(ingredients, 1):
                long_rows.append({
                    "ean": code, "produkt": name, "marka": pick(row, "brands"),
                    "pozycja": pos, "skladnik": ing, "skladnik_znormalizowany": normalize(ing),
                })

    print(f"Przeczytano {total} produktów, zachowano {len(products)}.")

    def write(name, fieldnames, rows):
        path = os.path.join(args.outdir, name)
        with open(path, "w", encoding="utf-8-sig", newline="") as f:   # utf-8-sig: Excel poprawnie czyta polskie znaki
            w = csv.DictWriter(f, fieldnames=fieldnames, delimiter=args.delimiter)
            w.writeheader()
            w.writerows(rows)
        print(f"  zapisano {path} ({len(rows)} wierszy)")

    write("produkty.csv", list(products[0].keys()) if products else ["ean"], products)
    write("skladniki.csv",
          ["ean", "produkt", "marka", "pozycja", "skladnik", "skladnik_znormalizowany"], long_rows)

    # indeks składników
    cnt, pos_sum = Counter(), defaultdict(int)
    for r in long_rows:
        cnt[r["skladnik_znormalizowany"]] += 1
        pos_sum[r["skladnik_znormalizowany"]] += r["pozycja"]
    n = max(len(products), 1)
    index = [{
        "skladnik_znormalizowany": k,
        "liczba_wystapien": c,
        "procent_produktow": round(100 * c / n, 1),
        "srednia_pozycja": round(pos_sum[k] / c, 1),
        "funkcja_cosing": "",
    } for k, c in sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))]
    write("indeks_skladnikow.csv",
          ["skladnik_znormalizowany", "liczba_wystapien", "procent_produktow", "srednia_pozycja", "funkcja_cosing"],
          index)
    print("Gotowe. Pamiętaj: dane OBF tworzy społeczność - zachowaj link i datę, opisz źródło w pracy.")


if __name__ == "__main__":
    main()
