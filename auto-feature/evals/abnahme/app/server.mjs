import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';

const DATEIEN = {
  '/': ['index.html', 'text/html; charset=utf-8'],
  '/index.html': ['index.html', 'text/html; charset=utf-8'],
  '/warenkorb.js': ['warenkorb.js', 'text/javascript; charset=utf-8'],
};

const port = Number(process.env.PORT ?? 4317);

function sende(antwort, status, typ, inhalt) {
  antwort.writeHead(status, { 'content-type': typ, 'cache-control': 'no-store' });
  antwort.end(inhalt);
}

createServer(async (anfrage, antwort) => {
  let pfad;
  try {
    pfad = new URL(anfrage.url, 'http://127.0.0.1').pathname;
  } catch {
    sende(antwort, 400, 'text/plain; charset=utf-8', 'ungültige Anfrage');
    return;
  }
  const eintrag = DATEIEN[pfad];
  if (!eintrag) {
    sende(antwort, 404, 'text/plain; charset=utf-8', 'nicht gefunden');
    return;
  }
  let inhalt;
  try {
    inhalt = await readFile(fileURLToPath(new URL(eintrag[0], import.meta.url)));
  } catch {
    sende(antwort, 500, 'text/plain; charset=utf-8', 'nicht lesbar');
    return;
  }
  sende(antwort, 200, eintrag[1], inhalt);
}).listen(port, '127.0.0.1', () => {
  console.log(`http://127.0.0.1:${port}/`);
});
