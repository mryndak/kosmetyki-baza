# Jak pozyskujemy dane (do ponownego użycia)

Stan na 2026-12-04. Układ stron może się zmienić - po zmianie sprawdź najpierw jedną kartę.

## Open Beauty Facts
Pobrać `https://static.openbeautyfacts.org/data/en.openbeautyfacts.org.products.csv.gz`
do `data/obf/openbeautyfacts_<data>.csv.gz`. To TSV mimo rozszerzenia. Klucz: `code` (EAN).

## Rossmann (skrypt)
`python scripts/rossmann_pobierz.py`
- lista: `/sitemap/categories.xml` i `/sitemap/products.xml` (ostatnia liczba w adresie = kategoria),
- karta: JSON w `<script id="__NEXT_DATA__">`, `props.pageProps.initialState.product`:
  `product.eanNumber`, `product.price`, a skład w `productDetails.data[]` o typie `CharacterComponents`.

## Douglas (przeglądarka)
Skrypty dostają HTTP 400; w zwykłej przeglądarce strona działa. Czytamy karta po karcie, bez pętli
pobierającej w tle. Przy CAPTCHA lub blokadzie przerywamy.
1. Lista: otworzyć stronę kategorii lub marki, np. `/pl/b/douglas-collection/.../b9834_120501`, i w konsoli:
   `[...new Set([...document.querySelectorAll('a[href*="/pl/p/"]')].map(a=>a.pathname.split('/').pop()))]`
   Uwaga: lista zawiera też reklamy z innych kategorii. Kolejne strony: przycisk „Następna strona”.
2. Karta: `https://www.douglas.pl/pl/p/<nr>`, odczekać ok. 3 s, uruchomić `scripts/douglas_karta.js`.
   Aby nie wklejać go za każdym razem: raz `localStorage.setItem('kb', <treść skryptu>)`,
   potem `eval(localStorage.getItem('kb'))`.
3. Zebrane rekordy: `Object.values(JSON.parse(localStorage.getItem('kbdata')))`. Zapisać po jednym
   obiekcie JSON w wierszu do `data/sklepy/douglas_przegladarka.jsonl`, dodając pole `data_pobrania`.
4. Pusty skład lub `ean: null` = nie udało się odczytać; warto otworzyć kartę ponownie.
   EAN jest brany z danych strony tylko przy jednoznacznym dopasowaniu nazwy; `zbuduj_baze.py` sprawdza
   sumę kontrolną. Pierwsza wersja (EAN „po opisie składu”) przypisywała kody polecanych produktów - nie wracać do niej.

Pola `opis` (cechy i opis, podstawa pod „benefity”) i `zdjecie` (link, pliku nie pobieramy).

## Sephora
Karta produktu: HTTP 403 dla skryptu. Mapy strony (`/sitemap_index.xml`) są dostępne.
W zwykłej przeglądarce karta działa: cena i opis są w tekście strony, skład po rozwinięciu
przycisku „Składniki” (składniki rozdzielone znakiem „•”). **EAN-u na karcie nie znaleziono**
(sprawdzona jedna karta), więc łączenie z innymi źródłami wymagałoby dopasowania po marce, nazwie
i pojemności. Produktów z Sephory jeszcze nie zbieraliśmy.
