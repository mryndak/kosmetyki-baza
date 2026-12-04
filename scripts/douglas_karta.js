// Odczyt jednej karty produktu Douglas.pl w zwykłej przeglądarce (instrukcja: docs/pozyskiwanie.md).
// Uruchamiać na stronie https://www.douglas.pl/pl/p/<nr>. Wynik dopisuje do localStorage 'kbdata'
// i zwraca "liczba_zebranych nr ean długość_składu".
(() => {
  const q = (s) => document.querySelector('[data-testid="' + s + '"]')?.innerText || '';

  // skład: sekcja akordeonu o tym samym numerze co przycisk "Składniki"
  const btn = document.querySelector('button[data-testid="ingredients"]');
  let sklad = '';
  if (btn) {
    const a = btn.parentElement.parentElement;
    const przyciski = [...a.querySelectorAll('button')]
      .filter((x) => !x.dataset.testid.startsWith('product-label'));
    sklad = (a.querySelectorAll(':scope > section')[przyciski.indexOf(btn)]?.textContent || '').trim();
  }

  // EAN nie jest widoczny na stronie. W danych strony stoi jako "nazwa","ean", gdzie nazwa to
  // nazwa z nagłówka (czasem bez linii produktowej). Bierzemy tylko jednoznaczne trafienie.
  const h = q('product-detail-header').split('
');
  const naglowek = (h[1] || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const t = document.getElementById('state-body').textContent;
  const eany = new Set();
  for (const m of t.matchAll(/"([^"]{3,150})","([0-9]{13})"/g)) {
    const n = m[1].replace(/\s+/g, ' ').trim().toLowerCase();
    if (naglowek && (naglowek === n || naglowek.endsWith(' ' + n))) eany.add(m[2]);
  }
  const ean = eany.size === 1 ? [...eany][0] : null;

  const rec = {
    id: location.pathname.split('/').pop(), naglowek: h[0], nazwa: h[1], kategoria: h[2],
    opis: q('product-detail-info__classifications') + '
' + q('product-details-description'),
    zdjecie: [...document.querySelectorAll('img')].map((i) => i.src).find((s) => /-0-global\.jpg/.test(s))?.split('?')[0] || '',
    poj: q('variant-name'), cena: q('discounted-price'), regularna: q('price-original'), ean, sklad,
  };
  const d = JSON.parse(localStorage.getItem('kbdata') || '{}');
  d[rec.id] = rec;
  localStorage.setItem('kbdata', JSON.stringify(d));
  return [Object.keys(d).length, rec.id, rec.ean, rec.sklad.length].join(' ');
})()
