#!/usr/bin/env python3
"""
Buduje od zera bazę SQLite i CSV z: Open Beauty Facts, Rossmanna i ręcznych danych Douglasa.

Wynik (data/baza/): kosmetyki.sqlite, zestawienie.csv
Z OBF trafiają produkty z Polski, z jedną z trzech sieci w polu "stores"
oraz te, których EAN pasuje do produktu ze sklepu.

Użycie:  python scripts/zbuduj_baze.py
"""
import csv
import gzip
import json
import pathlib
import re
import sqlite3

from obf_kosmetyki import ean_valid, normalize, split_ingredients

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = DATA / "baza"
SIECI = ("rossmann", "douglas", "sephora")

SCHEMAT = """
CREATE TABLE produkt (
  id INTEGER PRIMARY KEY, ean TEXT, obf_id TEXT, obf_link TEXT, marka TEXT, nazwa TEXT,
  kategoria TEXT, pojemnosc TEXT, sklad_inci TEXT, zrodlo_skladu TEXT,
  opis TEXT, zdjecie TEXT);
CREATE TABLE produkt_ean (produkt_id INTEGER REFERENCES produkt(id), ean TEXT);
CREATE TABLE oferta (
  produkt_id INTEGER REFERENCES produkt(id), siec TEXT, id_w_sklepie TEXT, cena REAL,
  cena_przed_obnizka REAL, dostepnosc TEXT, link TEXT, data_pobrania TEXT,
  zrodlo TEXT);  -- 'sklep' (karta w sklepie) albo 'obf' (pole stores, bez ceny)
CREATE TABLE skladnik (id INTEGER PRIMARY KEY, nazwa TEXT UNIQUE);
CREATE TABLE produkt_skladnik (
  produkt_id INTEGER REFERENCES produkt(id), czesc INTEGER, pozycja INTEGER,
  skladnik_id INTEGER REFERENCES skladnik(id));
CREATE INDEX i_ean ON produkt_ean(ean);
CREATE INDEX i_oferta ON oferta(produkt_id);
CREATE INDEX i_ps ON produkt_skladnik(produkt_id);
"""


def klucz(ean):
    """EAN do porównań: bez zer wiodących (UPC-12 = EAN-13 z zerem)."""
    return re.sub(r"\D", "", ean or "").lstrip("0")


def czesci_skladu(sklad):
    """Zestawy mają kilka list (po jednej w wierszu, z etykietą 'KREM DO RĄK:')."""
    wynik = []
    for linia in (sklad or "").split("\n"):
        linia = re.sub(r"(?i)^\s*(ingredients?|składniki|skład|inci)\s*(\(inci\))?\s*:[\s:]*", "", linia)
        linia = re.sub(r"^[^,:()]{1,60}:\s+", "", linia)
        skladniki = split_ingredients(linia)
        if len(skladniki) > 1:  # pojedyncze fragmenty to zwykle nagłówki lub uwagi
            wynik.append(skladniki)
    return wynik


class Baza:
    def __init__(self, sciezka):
        self.db = sqlite3.connect(sciezka)
        self.db.executescript(SCHEMAT)
        self.po_ean = {}
        self.skladniki = {}

    def produkt(self, eany, **pola):
        kolumny = ", ".join(pola)
        pid = self.db.execute(
            f"INSERT INTO produkt (ean, {kolumny}) VALUES ({','.join('?' * (len(pola) + 1))})",
            [eany[0] if eany else ""] + list(pola.values()),
        ).lastrowid
        for e in eany:
            self.db.execute("INSERT INTO produkt_ean VALUES (?,?)", (pid, e))
            if klucz(e):
                self.po_ean.setdefault(klucz(e), pid)
        return pid

    def sklad(self, pid, tekst):
        for nr, czesc in enumerate(czesci_skladu(tekst), 1):
            for pozycja, nazwa in enumerate(czesc, 1):
                n = normalize(nazwa)
                if not n:
                    continue
                if n not in self.skladniki:
                    self.skladniki[n] = self.db.execute("INSERT INTO skladnik (nazwa) VALUES (?)", (n,)).lastrowid
                self.db.execute("INSERT INTO produkt_skladnik VALUES (?,?,?,?)", (pid, nr, pozycja, self.skladniki[n]))

    def oferta(self, pid, siec, zrodlo, id_w_sklepie="", cena=None, przed=None, dostepnosc="", link="", data=""):
        self.db.execute("INSERT INTO oferta VALUES (?,?,?,?,?,?,?,?,?)",
                        (pid, siec, id_w_sklepie, cena, przed, dostepnosc, link, data, zrodlo))


def dodaj_rossmann(b):
    plik = DATA / "sklepy" / "rossmann.jsonl"
    if not plik.exists():
        return
    for linia in plik.read_text("utf-8").split("\n"):
        try:
            r = json.loads(linia)
        except ValueError:  # pusta albo niedokończona linia
            continue
        pid = b.produkt(r["ean"], marka=r["marka"], nazwa=r["nazwa"], kategoria=r["kategoria"],
                        pojemnosc=r["pojemnosc"], sklad_inci=r["sklad"],
                        zrodlo_skladu="rossmann" if r["sklad"] else "",
                        opis=r.get("opis", ""), zdjecie=r.get("zdjecie", ""))
        b.sklad(pid, r["sklad"])
        b.oferta(pid, "rossmann", "sklep", r["id_sklepu"], r["cena"], r["cena_przed_obnizka"],
                 r["dostepnosc"], r["link"], r["data_pobrania"])


def cena(tekst):
    """'Cena regularna115,00 zł
92,00 zł' -> ostatnia kwota."""
    kwoty = re.findall(r"(\d[\d  ]*,\d\d)\s*zł(?!\s*/)", tekst or "")
    return float(re.sub(r"\s", "", kwoty[-1]).replace(",", ".")) if kwoty else None


def czysty_sklad(s):
    """Usuwa kody, nagłówki i dopiski producenta; opis marketingowy zamiast składu -> pusto."""
    s = re.sub(r"</?p>", "", s or "")
    s = re.split(r"(?i)\.?\s*(lista składników|listy składników|uwaga:|wyłącznie do celów|\*wyłącznie|wymienione składniki)", s)[0]
    s = re.sub(r"(?i)^[#\w. ]{0,20}?-?\s*(składniki/)?ingredients?\s*(\(inci\))?\s*:[\s.]*", "", s.strip())
    s = re.sub(r"^(#\d+|\d{5,7} \w{1,3} -)\s*", "", s).replace(" • ", ", ").replace(" [] ", ", ")
    if s.count(",") < 3 and s.count(". ") > 3:  # np. składniki rozdzielone kropkami
        s = s.replace(". ", ", ")
    return "" if re.search(r"(?i)\b(krem|skóry|skórę)\b", s) else s.strip()


def dodaj_douglas_przegladarka(b):
    """Karty odczytane w przeglądarce (docs/pozyskiwanie.md). Zwraca numery produktów."""
    plik = DATA / "sklepy" / "douglas_przegladarka.jsonl"
    numery = set()
    with open(DATA / "douglas" / "produkty_douglas.csv", encoding="utf-8-sig", newline="") as csvf:
        reczne = {r["Link do produktu"].rstrip("/").split("/")[-1]: r["Skład INCI (pełny)"]
                  for r in csv.DictReader(csvf, delimiter=";")}
    if not plik.exists():
        return numery
    for linia in plik.read_text("utf-8").splitlines():
        if not linia.strip():
            continue
        r = json.loads(linia)
        if not r.get("naglowek"):  # karta się nie wczytała
            continue
        if (r.get("kategoria") or "").startswith(("Woda ", "Perfumy", "Rozświetlacz")):  # poza zakresem
            continue
        r["sklad"] = czysty_sklad(r["sklad"]) or reczne.get(r["id"], "")
        ean = r.get("ean") or ""
        kategoria = r.get("kategoria") or ""
        marka = r["naglowek"].removesuffix(kategoria.upper()).strip()
        pid = b.produkt([ean] if ean_valid(ean) else [], marka=marka, nazwa=(r.get("nazwa") or "").strip(),
                        kategoria=kategoria, pojemnosc=r.get("poj") or "", sklad_inci=r["sklad"],
                        zrodlo_skladu="douglas" if r["sklad"] else "",
                        opis=r.get("opis", ""), zdjecie=r.get("zdjecie", ""))
        b.sklad(pid, r["sklad"])
        b.oferta(pid, "douglas", "sklep", r["id"], cena(r.get("cena")), cena(r.get("regularna")),
                 link=f"https://www.douglas.pl/pl/p/{r['id']}", data=r.get("data_pobrania", ""))
        numery.add(r["id"])
    return numery


def dodaj_douglas(b, pomin):
    """Ręczne dane: karty ze składem (produkty_douglas) i reszta listy bez składu (katalog_douglas)."""
    def czytaj(nazwa):
        with open(DATA / "douglas" / nazwa, encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f, delimiter=";"))

    def liczba(x):
        try:
            return float(x.replace(",", "."))
        except ValueError:
            return None

    for r in czytaj("produkty_douglas.csv"):
        if r["Link do produktu"].rstrip("/").split("/")[-1] in pomin:
            continue
        sklad = r["Skład INCI (pełny)"]
        pid = b.produkt([], marka=r["Marka"], nazwa=r["Produkt"], kategoria=r["Kategoria"],
                        pojemnosc=r["Pojemność"], sklad_inci=sklad, zrodlo_skladu="douglas")
        b.sklad(pid, sklad)
        b.oferta(pid, "douglas", "sklep", r["Nr art. Douglas"], liczba(r["Cena w dniu pobrania (PLN)"]),
                 liczba(r["Cena regularna (PLN)"]), link=r["Link do produktu"], data=r["Data pobrania"])
    for r in czytaj("katalog_douglas.csv"):
        if r["Skład INCI"].startswith("pobrany") or r["Produkt (nazwa ze strony)"].upper() in b.nazwy_douglas:
            continue
        pid = b.produkt([], marka=r["Marka"], nazwa=r["Produkt (nazwa ze strony)"],
                        kategoria=r["Kategoria wg Douglas"], pojemnosc=r["Pojemność"],
                        sklad_inci="", zrodlo_skladu="")
        b.oferta(pid, "douglas", "sklep", cena=liczba(r["Cena na liście (PLN)"]),
                 link=r["Źródło listy (strona Douglas.pl)"], data=r["Data odczytu"])


def dodaj_obf(b):
    """OBF na końcu: dopina ID i brakujące składy po EAN."""
    pliki = sorted((DATA / "obf").glob("openbeautyfacts_*.csv.gz"))
    if not pliki:
        raise SystemExit("Brak zrzutu OBF w data/obf/ (zob. README).")
    data = re.search(r"\d{4}-\d{2}-\d{2}", pliki[-1].name).group(0)
    csv.field_size_limit(2**31 - 1)
    with gzip.open(pliki[-1], "rt", encoding="utf-8", errors="replace", newline="") as f:
        for r in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            kod = (r.get("code") or "").strip()
            sklepy = (r.get("stores") or "").lower()
            sieci = [s for s in SIECI if s in sklepy]
            pid = b.po_ean.get(klucz(kod))
            polska = "poland" in (r.get("countries_en") or "").lower()
            if not kod or not (pid or sieci or polska):
                continue
            sklad = r.get("ingredients_text") or ""
            link = r.get("url") or f"https://world.openbeautyfacts.org/product/{kod}"
            if pid is None:
                pid = b.produkt([kod], obf_id=kod, obf_link=link, marka=r.get("brands_en") or r.get("brands_tags") or "",
                                nazwa=r.get("product_name") or "", kategoria=r.get("categories_en") or "",
                                pojemnosc=r.get("quantity") or "", sklad_inci=sklad,
                                zrodlo_skladu="obf" if sklad else "",
                                zdjecie=r.get("image_url") or "")
                b.sklad(pid, sklad)
            else:
                b.db.execute("UPDATE produkt SET obf_id=?, obf_link=? WHERE id=? AND obf_id IS NULL", (kod, link, pid))
                if sklad and b.db.execute("SELECT sklad_inci FROM produkt WHERE id=?", (pid,)).fetchone()[0] == "":
                    b.db.execute("UPDATE produkt SET sklad_inci=?, zrodlo_skladu='obf' WHERE id=?", (sklad, pid))
                    b.sklad(pid, sklad)
            for s in sieci:
                if not b.db.execute("SELECT 1 FROM oferta WHERE produkt_id=? AND siec=?", (pid, s)).fetchone():
                    b.oferta(pid, s, "obf", link=link, data=data)


def widok_i_csv(b):
    # 'brak danych' nie znaczy, że sieć nie sprzedaje produktu - tylko że tego nie potwierdziliśmy.
    kolumny = []
    for s in SIECI:
        w = f"FROM oferta o WHERE o.produkt_id=p.id AND o.siec='{s}'"
        kolumny.append(f"""CASE WHEN EXISTS(SELECT 1 {w} AND o.zrodlo='sklep') THEN 'TAK'
            WHEN EXISTS(SELECT 1 {w}) THEN 'wg OBF' ELSE 'brak danych' END AS {s}""")
        kolumny.append(f"(SELECT MIN(o.cena) {w}) AS cena_{s}")
        kolumny.append(f"(SELECT o.link {w} ORDER BY o.zrodlo='sklep' DESC LIMIT 1) AS link_{s}")
    b.db.execute(f"""CREATE VIEW zestawienie AS SELECT p.id, p.ean,
        (SELECT group_concat(e.ean, ' ') FROM produkt_ean e WHERE e.produkt_id=p.id) AS wszystkie_ean,
        p.obf_id, p.marka, p.nazwa, p.kategoria, p.pojemnosc, {', '.join(kolumny)},
        p.zrodlo_skladu, p.sklad_inci, p.opis, p.zdjecie, p.obf_link FROM produkt p""")
    cur = b.db.execute("SELECT * FROM zestawienie ORDER BY id")
    with open(OUT / "zestawienie.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow([c[0] for c in cur.description])
        for wiersz in cur:
            w.writerow([" | ".join(v.split("\n")) if isinstance(v, str) else v for v in wiersz])


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    sciezka = OUT / "kosmetyki.sqlite"
    sciezka.unlink(missing_ok=True)
    b = Baza(sciezka)
    dodaj_rossmann(b)
    numery = dodaj_douglas_przegladarka(b)
    b.nazwy_douglas = {n.upper() for (n,) in b.db.execute(
        "SELECT p.nazwa FROM produkt p JOIN oferta o ON o.produkt_id=p.id WHERE o.siec='douglas'")}
    dodaj_douglas(b, numery)
    dodaj_obf(b)
    widok_i_csv(b)
    b.db.commit()
    q = lambda s: b.db.execute(s).fetchone()[0]
    print(f"Produkty: {q('SELECT COUNT(*) FROM produkt')}")
    print(f"  ze składem: {q('SELECT COUNT(*) FROM produkt WHERE sklad_inci<>' + chr(39) * 2)}")
    print(f"  z EAN: {q('SELECT COUNT(*) FROM produkt WHERE ean<>' + chr(39) * 2)}")
    print(f"  z ID OBF: {q('SELECT COUNT(obf_id) FROM produkt')}")
    for s, z, n in b.db.execute("SELECT siec, zrodlo, COUNT(DISTINCT produkt_id) FROM oferta GROUP BY 1,2"):
        print(f"  {s} ({z}): {n}")
    print(f"Składniki (unikalne): {q('SELECT COUNT(*) FROM skladnik')}")


if __name__ == "__main__":
    main()
