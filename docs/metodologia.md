# Metodologia

## Cel
Baza wiedzy o składach (INCI) kosmetyków dostępnych na polskim rynku, w szczególności w Douglas.pl,
na potrzeby pracy licencjackiej.

## Źródła danych
1. **Open Beauty Facts** (openbeautyfacts.org) – otwarta, społecznościowa baza produktów; eksport hurtowy.
   Zawiera kod EAN, markę, skład. Dane na licencji ODbL – przy publikacji podaj źródło.
2. **Douglas.pl** – ręcznie odczytane karty produktów (`data/douglas/`). Zawierają skład, cenę i link.
   Stan na 2026-12-04. Za skład odpowiada producent; składy się zmieniają.
3. **CosIng** (baza Komisji Europejskiej) – do uzupełnienia funkcji składników (kolumna `funkcja_cosing`).

## Zasady
- Przy każdym produkcie zapisujemy link do źródła i datę pobrania.
- Klucz produktu: kod EAN (jeśli jest); dla danych z Douglasa tymczasowo numer artykułu Douglas.
- Skład zapisujemy tak, jak jest w źródle; do analiz używamy kolumny znormalizowanej (wielkie litery, bez `*`).
- Pozycja składnika w INCI jest orientacyjna: do ok. 1% w kolejności malejącej, potem dowolnie.

## Ograniczenia i kwestie prawne
- Próba nie jest losowa; metodę doboru opisujemy w pracy.
- Regulamin Douglas.pl może ograniczać masowe pobieranie danych – nie scrapujemy sklepu automatycznie,
  robots.txt blokuje adresy z parametrami. Uzgodnić z promotorem.
- Dane Open Beauty Facts tworzy społeczność – możliwe błędy i nieaktualne składy.

## Do zrobienia
- [ ] Uruchomić `scripts/obf_kosmetyki.py` i sprawdzić pokrycie produktów Douglas/Polska.
- [ ] Ujednolicić nazwy składników (słownik synonimów, np. Parfum / Parfum (Fragrance)).
- [ ] Uzupełnić funkcje składników z CosIng.
- [ ] Połączyć dane z Douglasa i OBF po EAN.
- [ ] Opisać metodę doboru próby w pracy.
