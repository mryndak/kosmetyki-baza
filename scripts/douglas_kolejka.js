// Odczyt kart Douglas.pl na kilku kartach przeglądarki, z kolejką (instrukcja: docs/pozyskiwanie.md).
// Każde uruchomienie obsługuje JEDNĄ stronę: zapisuje produkt i przechodzi do następnego z kolejki.
// localStorage: 'kbq' = tablica numerów produktów, 'kbdata' = {numer: rekord}.
// Wynik: "zebrane nr ean długość_składu qPozostało", 'czekam' (uruchom ponownie) albo 'BLOK' (przerwij).
(() => {
  const q = (s) => document.querySelector('[data-testid="' + s + '"]')?.innerText || '';
  if (/captcha|access denied|just a moment/i.test(document.title)) return 'BLOK';
  const Q = JSON.parse(localStorage.getItem('kbq') || '[]');
  const D = JSON.parse(localStorage.getItem('kbdata') || '{}');
  const next = () => {
    let n;
    do { n = Q.shift(); } while (n && D[n]);
    localStorage.setItem('kbq', JSON.stringify(Q));
    sessionStorage.setItem('kbt', '0');
    if (n) location.href = '/pl/p/' + n;
    return n;
  };
  if (!location.pathname.startsWith('/pl/p/')) return 'start ' + next();

  const hdr = q('product-detail-header');
  const btn = document.querySelector('button[data-testid="ingredients"]');
  let sklad = '';
  if (btn) {
    const a = btn.parentElement.parentElement;
    const przyciski = [...a.querySelectorAll('button')]
      .filter((x) => !x.dataset.testid.startsWith('product-label'));
    sklad = (a.querySelectorAll(':scope > section')[przyciski.indexOf(btn)]?.textContent || '').trim();
  }
  // jedna powtórka, gdy strona jeszcze się nie wczytała
  if ((!hdr || !sklad) && +(sessionStorage.getItem('kbt') || 0) < 1) {
    sessionStorage.setItem('kbt', '1');
    return 'czekam';
  }

  // EAN: w danych strony jako "nazwa","ean"; tylko jednoznaczne dopasowanie nazwy z nagłówka
  const h = hdr.split('\n');
  const norm = (s) => (s || '').replace(/\s+/g, ' ').trim().toLowerCase(); // w nagłówku bywa twarda spacja
  const nh = norm(h[1]);
  const t = document.getElementById('state-body')?.textContent || '';
  const eany = new Set();
  for (const m of t.matchAll(/"([^"]{3,150})","([0-9]{13})"/g)) {
    const n = norm(m[1]);
    if (nh && (nh === n || nh.endsWith(' ' + n))) eany.add(m[2]);
  }

  const id = location.pathname.split('/').pop();
  const zdjecie = [...document.querySelectorAll('img')].map((i) => i.src)
    .find((s) => s.includes('/medias/') && /[0-9]-0-[A-Za-z-]+\.jpg/.test(s)) || '';
  D[id] = {
    id, naglowek: h[0], nazwa: h[1], kategoria: h[2],
    opis: q('product-detail-info__classifications') + '\n' + q('product-details-description'),
    zdjecie: zdjecie.split('?')[0],
    poj: q('variant-name'), cena: q('discounted-price'), regularna: q('price-original'),
    ean: eany.size === 1 ? [...eany][0] : null, sklad,
    data_pobrania: new Date().toISOString().slice(0, 10),
  };
  localStorage.setItem('kbdata', JSON.stringify(D));
  next();
  return [Object.keys(D).length, id, D[id].ean, sklad.length, 'q' + Q.length].join(' ');
})()
