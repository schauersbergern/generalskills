import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';

const DATEIEN = {
  '/': ['index.html', 'text/html; charset=utf-8'],
  '/index.html': ['index.html', 'text/html; charset=utf-8'],
  '/warenkorb.js': ['warenkorb.js', 'text/javascript; charset=utf-8'],
};

const port = Number(process.env.PORT ?? 4317);

createServer(async (anfrage, antwort) => {
  const pfad = new URL(anfrage.url, 'http://127.0.0.1').pathname;
  const eintrag = DATEIEN[pfad];
  if (!eintrag) {
    antwort.writeHead(404, { 'content-type': 'text/plain; charset=utf-8' });
    antwort.end('nicht gefunden');
    return;
  }
  const inhalt = await readFile(fileURLToPath(new URL(eintrag[0], import.meta.url)));
  antwort.writeHead(200, { 'content-type': eintrag[1], 'cache-control': 'no-store' });
  antwort.end(inhalt);
}).listen(port, '127.0.0.1', () => {
  console.log(`http://127.0.0.1:${port}/`);
});
