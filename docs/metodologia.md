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

4. **Rossmann.pl** - karty produktów pobrane skryptem (`scripts/rossmann_pobierz.py`), 2026-12-04:
   EAN, marka, nazwa, kategoria, cena, skład. Zakres: pielęgnacja twarzy, ciała, dłoni, stóp i włosów
   (bez perfum, makijażu, akcesoriów, koloryzacji i stylizacji, higieny jamy ustnej i intymnej, dezodorantów męskich).

### Stan dostępu do sklepów (2026-12-04)
- Rossmann: karty dostępne; jedno zapytanie naraz z przerwą.
- Sephora: skrypt dostaje HTTP 403; w przeglądarce karta działa, ale bez EAN. Produktów nie zebrano.
- Douglas: zapytania skryptu odrzucane (HTTP 400); w zwykłej przeglądarce karty działają
  (sposób: [pozyskiwanie.md](pozyskiwanie.md)), więc próbka jest ograniczona.
- Zabezpieczeń nie obchodzimy (bez proxy, podszywania się, rozwiązywania CAPTCHA).

## Zasady
- Przy każdym produkcie zapisujemy link do źródła i datę pobrania.
- Klucz produktu: kod EAN (jeśli jest); dla danych z Douglasa tymczasowo numer artykułu Douglas.
- Skład zapisujemy tak, jak jest w źródle; do analiz używamy kolumny znormalizowanej (wielkie litery, bez `*`).
- Pozycja składnika w INCI jest orientacyjna: do ok. 1% w kolejności malejącej, potem dowolnie.

## Ograniczenia i kwestie prawne
- Próba nie jest losowa; metodę doboru opisujemy w pracy.
- Regulaminy sklepów mogą ograniczać masowe pobieranie danych. Autor zdecydował o pobieraniu do celów
  badawczych; uzgodnić z promotorem. Danych ze sklepów nie publikujemy w publicznym repozytorium.
- Łączenie źródeł tylko po EAN; dane Douglasa nie mają EAN, więc nie są połączone z innymi.
- Składy z OBF bywają odczytane automatycznie z opakowań i zawierają śmieci.
- Dane Open Beauty Facts tworzy społeczność – możliwe błędy i nieaktualne składy.

## Do zrobienia
- [x] Pobrać OBF i sprawdzić pokrycie (81 745 produktów, z Polski 981, w tym 273 ze składem).
- [ ] Uzupełnić Sephorę i Douglasa (przeglądarka, ręcznie).
- [ ] Ujednolicić nazwy składników (słownik synonimów, np. Parfum / Parfum (Fragrance)).
- [ ] Uzupełnić funkcje składników z CosIng.
- [ ] Połączyć dane z Douglasa i OBF po EAN.
- [ ] Opisać metodę doboru próby w pracy.
