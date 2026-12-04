# kosmetyki-baza

Baza składów kosmetyków (INCI) z kodami EAN – projekt na potrzeby pracy licencjackiej.

## Struktura
```
scripts/obf_kosmetyki.py    zrzut Open Beauty Facts -> CSV
scripts/rossmann_pobierz.py pielęgnacja z Rossmann.pl -> data/sklepy/rossmann.jsonl
scripts/douglas_*.js, douglas_z_sesji.py   odczyt kart Douglas w przeglądarce
scripts/zbuduj_baze.py      łączy wszystko w data/baza/ (SQLite + CSV)
scripts/przegladarka.py     przeglądarka bazy w przeglądarce www (lokalny serwer na 127.0.0.1)
data/obf/                   zrzut OBF z 2026-12-04 (.csv.gz) i produkty z Polski (CSV)
data/douglas/               ręcznie zebrane dane z Douglas.pl
data/sklepy/, data/baza/    dane ze sklepów i połączona baza - tylko lokalnie, poza gitem
docs/pozyskiwanie.md        jak pobrać dane ponownie (OBF, Rossmann, Douglas)
docs/metodologia.md         źródła, zasady, ograniczenia, lista zadań
```

## Szybki start
Wymagany Python 3.8+, bez zewnętrznych bibliotek.
```
python scripts/rossmann_pobierz.py   # kilka godzin; po przerwaniu uruchom ponownie
python scripts/zbuduj_baze.py        # odtwarza bazę od zera
python scripts/przegladarka.py       # przeglądarka: wyszukiwanie, filtry, karta produktu, eksport CSV (http://127.0.0.1:8000/)
python scripts/obf_kosmetyki.py --input data/obf/openbeautyfacts_2026-12-04.csv.gz --outdir data/obf --all-poland --no-brands
```

## Baza (data/baza/)
`zestawienie.csv` (oraz widok `zestawienie` w `kosmetyki.sqlite`): EAN, ID z OBF, marka, nazwa,
kategoria, skład INCI i jego źródło, a dla każdej sieci (rossmann, douglas, sephora) status, cena i link.

Status sieci: `TAK` - widzieliśmy produkt w sklepie; `wg OBF` - sieć podana przez użytkowników OBF;
`brak danych` - nie potwierdzono (**to nie znaczy, że sieć go nie sprzedaje**).

ID z OBF to kod produktu (kolumna `code`), pod którym OBF go przechowuje.

Tabele: `produkt`, `produkt_ean`, `oferta`, `skladnik`, `produkt_skladnik`. Przykład:
```sql
SELECT z.marka, z.nazwa, z.cena_rossmann FROM zestawienie z
JOIN produkt_skladnik ps ON ps.produkt_id = z.id
JOIN skladnik s ON s.id = ps.skladnik_id
WHERE s.nazwa = 'NIACINAMIDE';
```

Pliki CSV: separator `;`, UTF-8 z BOM. W Excelu ustaw kolumny z EAN jako tekst.

Dane Open Beauty Facts: © społeczność Open Beauty Facts, licencja ODbL (openbeautyfacts.org).

Szczegóły i ograniczenia: [docs/metodologia.md](docs/metodologia.md).
