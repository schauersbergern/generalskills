// HTTP-Client für das Staging-Ziel des Pentest-Agenten (TF3). Läuft im Wegwerf-Container (`node --input-type=module -e <diese Datei>`), ohne Argumente.
// Eingabe: ein JSON-Objekt auf stdin {schema, host, port, methode, pfad, header: [[name, wert], ...], body}. Host und Zugangswerte stehen nie in argv.
// Ausgabe wie `anfrage.mjs`: `status:`, `header:`, `body:` (höchstens 4096 Bytes). Redirects werden nicht verfolgt. Auf stderr steht vor dem Request die Zeile `host_ok`: der Client hat
// Schema, Host und effektiven Port der gebauten URL gegen die Eingabe geprüft (der Host selbst steht nirgends in der Ausgabe).
// Exit 0 = Antwort erhalten (jeder Status), 1 = Fehler/Timeout, 2 = ungültige Eingabe (fremder Host/Port/Schema, Pfadregel).
// Testnaht: `SECURITY_AUDIT_STAGING_TEST_LOOPBACK=127.0.0.1:<port>` ersetzt nur das Verbindungsziel (Host und Port); der Vergleich bleibt am Testhost.
// `staging.py` gibt die Variable nie an `docker run` weiter.

const MAX_BODY = 4096;
const TIMEOUT_MS = 20000;
const EINGABE_MAX = 256 * 1024;
const REQUEST_BODY_MAX = 64 * 1024;

function abbruch(text, code) {
  console.error(`fehler: ${text}`);
  process.exit(code);
}

async function stdinLesen() {
  const teile = [];
  let gesamt = 0;
  for await (const teil of process.stdin) {
    gesamt += teil.length;
    if (gesamt > EINGABE_MAX) abbruch("Eingabe zu groß", 2);
    teile.push(teil);
  }
  return Buffer.concat(teile).toString("utf8");
}

function eingabePruefen(e) {
  const gueltig = e !== null && typeof e === "object" && !Array.isArray(e)
    && ["http", "https"].includes(e.schema)
    && typeof e.host === "string" && e.host.length > 0 && e.host.length <= 253
    && Number.isInteger(e.port) && e.port >= 1 && e.port <= 65535
    && typeof e.methode === "string" && /^[A-Z]{1,16}$/.test(e.methode)
    && typeof e.pfad === "string" && typeof e.body === "string" && Buffer.byteLength(e.body) <= REQUEST_BODY_MAX
    && Array.isArray(e.header);
  if (!gueltig) abbruch("Eingabe ungültig", 2);
  for (const h of e.header) {
    if (!Array.isArray(h) || h.length !== 2 || typeof h[0] !== "string" || typeof h[1] !== "string") abbruch("Header ungültig", 2);
    if (!/^[A-Za-z0-9!#$%&'*+.^_`|~-]+$/.test(h[0]) || /[\x00-\x08\x0a-\x1f\x7f]/.test(h[1])) abbruch("Header ungültig", 2);
    if (h[0].toLowerCase() === "host") abbruch("Header Host nicht erlaubt", 2);
  }
  // Pfadregel wie `poc._typ_pfad` plus: kein `://` irgendwo, kein `@` im Pfadteil.
  const vorQuery = e.pfad.split(/[?#]/, 1)[0];
  if (!e.pfad.startsWith("/") || e.pfad.startsWith("//") || e.pfad.includes("://") || vorQuery.includes("@") || /[\x00-\x20\x7f\\]/.test(e.pfad)) abbruch("Pfad ungültig", 2);
}

let e;
try {
  e = JSON.parse(await stdinLesen());
} catch {
  abbruch("Eingabe ungültig", 2);
}
eingabePruefen(e);

let ziel;
try {
  ziel = new URL(`${e.schema}://${e.host}:${e.port}${e.pfad}`);
} catch {
  abbruch("URL ungültig", 2);
}
// Die URL darf nur den freigegebenen Host, Port (effektiv: bei Standardport ist `URL.port` leer) und das Schema tragen, keine Benutzerangabe.
const effektiverPort = ziel.port === "" ? (e.schema === "https" ? "443" : "80") : ziel.port;
if (ziel.protocol !== `${e.schema}:` || ziel.hostname !== e.host || effektiverPort !== String(e.port) || ziel.username !== "" || ziel.password !== "") abbruch("Ziel nicht erlaubt", 2);

const header = new Headers();
for (const [name, wert] of e.header) header.append(name, wert);

let verbindung = ziel;
const umleitung = process.env.SECURITY_AUDIT_STAGING_TEST_LOOPBACK;
if (umleitung !== undefined) {
  const m = /^(127\.0\.0\.1):([0-9]{1,5})$/.exec(umleitung);
  if (!m) abbruch("Testnaht ungültig", 2);
  verbindung = new URL(ziel.href);
  verbindung.hostname = m[1];
  verbindung.port = m[2];
}

console.error("host_ok");
const ohneBody = e.methode === "GET" || e.methode === "HEAD" || e.body.length === 0;
let antwort;
try {
  antwort = await fetch(verbindung, {
    method: e.methode,
    headers: header,
    body: ohneBody ? undefined : Buffer.from(e.body, "utf8"),
    redirect: "manual",
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
} catch (err) {
  abbruch(`Anfrage fehlgeschlagen: ${err && err.name === "TimeoutError" ? "Timeout" : "Verbindung"}`, 1);
}

console.log(`status: ${antwort.status}`);
for (const [k, v] of antwort.headers) console.log(`header: ${k}: ${v}`);

const teile = [];
let gesamt = 0;
let gekuerzt = false;
try {
  if (antwort.body) {
    const leser = antwort.body.getReader();
    for (;;) {
      const { done, value } = await leser.read();
      if (done) break;
      const rest = MAX_BODY - gesamt;
      if (value.length > rest) {
        teile.push(value.subarray(0, rest));
        gesamt += rest;
        gekuerzt = true;
        await leser.cancel();
        break;
      }
      teile.push(value);
      gesamt += value.length;
    }
  }
} catch (err) {
  abbruch(`Body nicht lesbar: ${err && err.name === "TimeoutError" ? "Timeout" : "Lesefehler"}`, 1);
}
console.log(`body${gekuerzt ? " (auf 4096 Bytes gekürzt)" : ""}:`);
console.log(Buffer.concat(teile).toString("utf8"));
