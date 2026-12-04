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

### Douglas: większa skala (kilka kart i kolejka)
Skrypt: `scripts/douglas_kolejka.js` (jedno uruchomienie = jedna strona).
1. Kolejka: na każdej stronie listy (`?page=2`, `?page=3`, ...) dopisać numery do `localStorage.kbq`:
   `localStorage.setItem('kbq', JSON.stringify([...new Set([...JSON.parse(localStorage.getItem('kbq')||'[]'), ...[...document.querySelectorAll('a[href*="/pl/p/"]')].map(a=>a.pathname.split('/').pop())])]))`
   Użyte 4.12.2026: kremy do twarzy `/pl/c/twarz/pielegnacja-twarzy/kremy-do-twarzy/120501` (str. 1-3)
   i serum `/pl/c/twarz/serum-do-twarzy/1202` (str. 1-2) - razem 252 numery.
2. Zapisać skrypt w `localStorage.kb`, otworzyć 5 kart na douglas.pl i na każdej po kolei
   `eval(localStorage.getItem('kb'))`; między rundami 2-3 s. Wyniku `BLOK` nie obchodzić - przerwać.
3. Zapis na dysk: na osobnej karcie wstawić rekordy jako tekst
   `const m=document.createElement('main'), p=document.createElement('pre'); p.textContent=Object.values(JSON.parse(localStorage.getItem('kbdata'))).map(x=>JSON.stringify(x)).join('\n'); m.appendChild(p); document.body.replaceChildren(m)`
   odczytać narzędziem tekstu strony
   (limit ok. 50 000 znaków, więc po ok. 30-40 rekordów) i uruchomić `python scripts/douglas_z_sesji.py`.
   Pobieranie pliku z przeglądarki (Blob) nie zadziałało - plik się nie zapisał.
4. `python scripts/zbuduj_baze.py`.

Kontrola po każdej partii:
- ten sam EAN przy różnych produktach = błąd odczytu,
- opis marketingowy zamiast składu (zdarza się na stronie),
- strony „Error 404” dają puste rekordy (budowanie bazy je pomija),
- perfumy i rozświetlacze z reklam na listach są poza zakresem (też pomijane).

## Sephora
Karta produktu: HTTP 403 dla skryptu. Mapy strony (`/sitemap_index.xml`) są dostępne.
W zwykłej przeglądarce karta działa: cena i opis są w tekście strony, skład po rozwinięciu
przycisku „Składniki” (składniki rozdzielone znakiem „•”). **EAN-u na karcie nie znaleziono**
(sprawdzona jedna karta), więc łączenie z innymi źródłami wymagałoby dopasowania po marce, nazwie
i pojemności. Produktów z Sephory jeszcze nie zbieraliśmy.

## Stan i następne kroki (4.12.2026, wieczór)
- Rossmann: `python scripts/rossmann_pobierz.py` (wznawialne; 7736 produktów w zakresie). Plik
  `data/sklepy/rossmann_bez_opisu.bak` to wcześniejszy, niepełny przebieg bez opisu i zdjęć.
  Po zakończeniu uruchomić jeszcze raz (dociągnie błędy), potem `zbuduj_baze.py`.
- Douglas: 82 rekordy na dysku bez `opis`/`zdjecie`; w przeglądarce kolejka z tymi i pozostałymi numerami
  (`kbq`), ostatnia seria przerwana. Skrypt w `localStorage.kb` zastąpić wersją z repozytorium.
- Sephora: do zrobienia.
- Później: kolumny „Rodzaj”, „Benefity”, „Wyjątkowe składniki” oraz eksport w układzie
  `Kategoria;Marka;Nazwa kremu;Rodzaj;Benefity;Wyjątkowe składniki;Cały skład;Pojemność;Cena (zł);Kod EAN;Link do źródła;Zdjęcie opakowania`.
- Dane ze sklepów (`data/sklepy/`, `data/baza/`) nie trafiają do publicznego repozytorium.
