// Warenkorb: reine Funktionen und die Anbindung an die Seite.

export function berechneSumme(positionen) {
  return positionen.reduce((summe, p) => summe + p.preisCent * p.menge, 0);
}

export function formatiereBetrag(cent) {
  const vorzeichen = cent < 0 ? '-' : '';
  const betrag = Math.abs(cent);
  const euro = String(Math.floor(betrag / 100)).replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  const rest = String(betrag % 100).padStart(2, '0');
  return `${vorzeichen}${euro},${rest} €`;
}

const MENGE_MUSTER = /^[1-9]$/;

function leseZeile(zeile) {
  return {
    preisCent: Number(zeile.dataset.preis),
    menge: Number(zeile.querySelector('input').value),
  };
}

function zeigeSumme(wurzel) {
  const zeilen = [...wurzel.querySelectorAll('tr[data-preis]')];
  const summe = berechneSumme(zeilen.map(leseZeile));
  wurzel.getElementById('summe').textContent = formatiereBetrag(summe);
}

export function binde(wurzel) {
  const tabelle = wurzel.getElementById('positionen');
  tabelle.addEventListener('input', (ereignis) => {
    if (!ereignis.target.matches('input')) return;
    if (!MENGE_MUSTER.test(ereignis.target.value)) return;
    zeigeSumme(wurzel);
  });
  tabelle.addEventListener('click', (ereignis) => {
    const knopf = ereignis.target.closest('button');
    if (!knopf) return;
    knopf.closest('tr').remove();
    zeigeSumme(wurzel);
  });
  zeigeSumme(wurzel);
}

if (typeof document !== 'undefined') {
  binde(document);
}
