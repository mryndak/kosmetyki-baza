# kosmetyki-baza

Baza składów kosmetyków (INCI) z kodami EAN – projekt na potrzeby pracy licencjackiej.

## Struktura
```
scripts/obf_kosmetyki.py   pobiera i przetwarza eksport Open Beauty Facts -> CSV
data/douglas/              ręcznie zebrane dane z Douglas.pl (stan 2026-12-04)
data/obf/                  wyniki skryptu (produkty.csv, skladniki.csv, indeks_skladnikow.csv)
data/raw/                  pobrany surowy eksport (poza gitem)
docs/metodologia.md        źródła, zasady, ograniczenia, lista zadań
```

## Szybki start
Wymagany Python 3.8+, bez zewnętrznych bibliotek.
```
python scripts/obf_kosmetyki.py --outdir data/obf
python scripts/obf_kosmetyki.py --outdir data/obf --all-poland     # wszystkie produkty z Polski
python scripts/obf_kosmetyki.py --outdir data/obf --brands "Douglas Collection,Lancôme"
python scripts/obf_kosmetyki.py --input data/raw/dump.tsv --outdir data/obf
```
Pliki CSV: separator `;`, UTF-8 z BOM (poprawnie otwierają się w polskim Excelu). W Excelu importuj
przez „Dane → Z tekstu/CSV” i ustaw kolumnę `ean` jako tekst.

## Pliki danych
| Plik | Zawartość |
|---|---|
| `produkty*.csv` | produkt: EAN, marka, nazwa, skład INCI, link, data |
| `skladniki*.csv` | składnik na wiersz (format długi) z pozycją w składzie |
| `indeks_skladnikow*.csv` | liczba produktów zawierających dany składnik |
| `data/douglas/katalog_douglas.csv` | lista produktów z Douglasa z cenami; część bez pobranego składu |

Szczegóły i ograniczenia: [docs/metodologia.md](docs/metodologia.md).
