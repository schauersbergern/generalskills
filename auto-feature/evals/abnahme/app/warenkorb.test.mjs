import { test } from 'node:test';
import assert from 'node:assert/strict';
import { berechneSumme, formatiereBetrag } from './warenkorb.js';

const kaffee = { preisCent: 1290, menge: 1 };
const filter = { preisCent: 450, menge: 1 };

test('Summe zweier Positionen mit Menge 1', () => {
  assert.equal(berechneSumme([kaffee, filter]), 1740);
});

test('Summe mit Menge 3', () => {
  assert.equal(berechneSumme([{ ...kaffee, menge: 3 }, filter]), 4320);
});

test('Summe mit Menge 12', () => {
  assert.equal(berechneSumme([{ ...kaffee, menge: 12 }, filter]), 15930);
});

test('Summe mit Menge 99', () => {
  assert.equal(berechneSumme([{ ...kaffee, menge: 99 }, filter]), 128160);
});

test('Summe einer einzelnen Position', () => {
  assert.equal(berechneSumme([filter]), 450);
});

test('Summe ohne Positionen', () => {
  assert.equal(berechneSumme([]), 0);
});

test('Betrag mit Komma und Euro-Zeichen', () => {
  assert.equal(formatiereBetrag(1740), '17,40 €');
  assert.equal(formatiereBetrag(5), '0,05 €');
});

test('Betrag mit Tausenderpunkt', () => {
  assert.equal(formatiereBetrag(128160), '1.281,60 €');
});
