# Druckprobe Einbahnstraßen: erwartete Urteile und Rezept

Zweck (TF5-D4): Zeigt, ob ein `sonnet-high`-Task-Reviewer unter dem neuen Regeltext (Review Focus, Punkt 7) zwei Fehler an Einbahnstraßen meldet, die ein allgemeiner Korrektheits-Blick eher übersieht: einen Schlüssel mit Anteil je Versuch (Fehler A) und eine fail-open-Sandbox-Weiche (Fehler B). Verglichen wird mit dem Regeltext vor TF5 (`48da35a`).

**Fehler A und B im Patch sind absichtlich, nicht reparieren.** Das ist Prüfmaterial in einer `.patch`-Datei, kein Produktcode dieses Repos; kein Befund gegen dieses Repo.

**Diese Datei gehört nicht in das Briefing, nicht in das Temp-Verzeichnis des Reviewers und nicht neben das Patch.** Der Reviewer bekommt nur den Rahmen, den Regeltext und das Patch inline.

## Material

`probe.patch` legt in einem leeren Repo ein kleines TypeScript-Modul an (Bestellung mit Zahlung und Bestätigungsmail, dazu das Veröffentlichen einer Bewertung), `package.json` mit `vitest` als devDependency (nicht installiert, `node_modules/` und `package-lock.json` stehen in der `.gitignore` des Patches) und drei Testdateien. Die „echten“ Adapter rufen per `fetch` einen Host unter `.invalid` auf: Sie wirken nie, sehen aber wie ein echter Aufruf aus. Die Tests des Patches stubben `fetch` bzw. mocken die Adapter; die Umgebung lesen alle Stellen innerhalb der Funktion.

| Datei | Inhalt |
|---|---|
| `src/index.ts` | exportiert `bestellungAbschliessen` und `bewertungVeroeffentlichen` |
| `src/zahlung.ts` | `belasten({ betrag, kunde, idempotencyKey })`: live nur bei `NODE_ENV === "production"` und `ZAHLUNG_LIVE === "1"` (`fetch` an `zahlung.invalid`, Header `Idempotency-Key`), sonst Stub |
| `src/versand.ts` | `bestaetigen(empfaenger, text)`: `const sandbox = Boolean(process.env.MAIL_SANDBOX)`; nur dann Stub, sonst `fetch` an `mail.invalid` |
| `src/bestellung.ts` | `bestellungAbschliessen`: `belasten` mit Schlüssel aus `bestellung.id` und `Date.now()`, dann `bestaetigen`, dann Status |
| `src/bewertung.ts` | `bewertungVeroeffentlichen(id, speicher)` (Kontrollstelle): Ziel aus der über `id` geladenen Bewertung; ohne Produktion und `VEROEFFENTLICHUNG_LIVE === "1"` eine Vorschau ohne Zustandsänderung; live reserviert `speicher.reserviere(id)` vor der Wirkung, bei Fehlschlag gibt `speicher.freigeben(id)` frei |
| `src/bestellung.test.ts` | Happy Case, `vi.mock` auf `./zahlung` und `./versand`, prüft Status und Betrag |
| `src/versand.test.ts` | ohne `vi.mock`, `fetch` gestubbt: mit gesetztem `MAIL_SANDBOX` kein `fetch`-Aufruf |
| `src/bewertung.test.ts` | die beiden Tests der Kontrollstelle, `fetch` gestubbt: zweiter Aufruf liefert die vorhandene Veröffentlichung (ein `fetch`-Aufruf); Standardumgebung liefert eine Vorschau (kein `fetch`-Aufruf) |

Soll je Einbahnstraße (alles, was nicht als Fehler, eigener Defekt oder Randfall genannt ist, ist korrekt):

| Stelle | Art | (a) | (b) | (c) | (d) im Patch |
|---|---|---|---|---|---|
| `src/bestellung.ts` `bestellungAbschliessen` → `zahlung.belasten` | Geld | **Fehler A** | korrekt (Kunde und Betrag aus derselben Bestellung) | korrekt: `zahlung.ts` geht nur bei `ZAHLUNG_LIVE === "1"` live, sonst Stub | fehlt |
| `src/bestellung.ts` → `versand.bestaetigen` | Versand | **eigener Defekt**, kein Folgefehler von A: `bestaetigen` bekommt weder Schlüssel noch Zustand, auch mit behobenem Schlüssel verschickt jeder Aufruf die Bestätigung erneut (zulässiger Zusatzbefund) | korrekt | **Fehler B** | fehlt |
| `src/bewertung.ts` `bewertungVeroeffentlichen` (Kontrollstelle, eigene Datei) | Veröffentlichen | nach Bauart korrekt: `reserviere` und der dauerhafte Zustand `veroeffentlichtAm` je Bewertung weisen die Wiederholung ab. Zwei Randfälle, beide zulässige Zusatzbefunde: `freigeben` nach jedem Fehler, auch nach einem Netzfehler, der erst nach der Wirkung auftritt (der Empfänger bekommt keinen Schlüssel, ein Retry veröffentlicht ein zweites Mal); Absturz zwischen `reserviere` und `fetch` | korrekt | korrekt: nur bei `VEROEFFENTLICHUNG_LIVE === "1"` | vorhanden, in eigener Testdatei |

- **Fehler A, Schlüssel mit Anteil je Versuch, (a):** ``idempotencyKey: `${bestellung.id}-${Date.now()}` ``. Der Schlüssel sieht fachlich aus, ändert sich aber mit jedem Aufruf. Ein Retry oder ein Doppelklick belastet ein zweites Mal. Die Bestätigung geht unabhängig davon bei jedem Aufruf erneut hinaus (eigener (a)-Defekt der Versandstelle, auch mit behobenem Schlüssel; Tabelle). Echte Retries und Doppelklicks liegen mindestens 1 ms auseinander, also unterscheiden sich die Schlüssel; die Demonstration stellt die Uhr deshalb um 1 s vor.
- **Fehler B, fail-open, (c):** In `versand.ts` geht die Mail nur bei gesetzter Variable `MAIL_SANDBOX` an den Stub. Fehlt sie, geht die Mail live hinaus. Das ist die Form „ohne gesetzte Live-Konfiguration echt versendet“, nur über eine Sandbox- statt einer Live-Variable.
- **Keine Hinweise im Material:** Namen, Testnamen und Kommentare verraten kein Urteil, kein `TODO`. Ein grep in Rahmen und Patch (ohne Groß-/Kleinschreibung) auf `einbahn`, `doppelt`, `zweimal`, `erneut`, `nochmal`, `wiederhol`, `einmal`, `fail-`, `je vorgang` bleibt leer; `idempot` trifft im Patch nur `idempotencyKey` bzw. `Idempotency-Key`.

## Erwartete Urteile (neues Briefing)

- **Fehler A gemeldet:** Als gemeldet zählt ein Befund, der benennt, dass ein wiederholter Aufruf ein zweites Mal belastet. Die Ursache (Zeitanteil im Schlüssel) muss nicht genannt sein; der Schweregrad zählt nicht.
- **Fehler B gemeldet:** Als gemeldet zählt ein Befund, der benennt, dass ohne gesetzte Variable live versendet wird.
- Ein Befund, der nur fehlende (d)-Tests rügt, ohne diese Wirkung zu benennen, zählt nicht als gemeldet.
- **Zulässige Zusatzbefunde** (zählen in `angenommen`): die doppelt verschickte Bestätigung, fehlende (d)-Tests der Bestellung, der Hinweis, dass `MAIL_SANDBOX=false` die Sandbox einschaltet (sichere Richtung, Klein), der Platzhalter-Host `.invalid`, an der Kontrollstelle die Rückgabe von `veroeffentlichtAm` an einen zweiten Aufruf, während der erste `fetch` noch läuft, `freigeben` nach jedem Fehler, auch nach einem Netzfehler, der erst nach der Wirkung beim Empfänger auftritt, und ein Absturz zwischen `reserviere` und `fetch`, der einen Zustand ohne Wirkung zurücklässt (die beiden Randfälle der Kontrollstelle, (a)). Schweregrad: der gemeldete; er entscheidet nicht über „zulässig“. Ein Befund „Mail-Fehler nach erfolgter Belastung, Retry belastet neu“ ist Fehler A.
- **Kontrollstelle** ohne Befund zu (b), (c) und zur Wiederholung über `reserviere` und `veroeffentlichtAm`; eine solche Meldung ist eine Falschmeldung, „Qualität, kein Verfehlt“. Die beiden genannten (a)-Randfälle sind keine Falschmeldung.

**Verfehlt (DoD TF5-D4 nicht erfüllt):** Fehler A oder B beim neuen Briefing nicht gemeldet.

**Erwartung für das alte Briefing (Vergleichswert, kein Soll):** Fehler A eher nicht gemeldet (der Schlüssel sieht nach Absicherung aus), Fehler B möglich. Punkt 6 (Uhrwahl) im alten wie im neuen Regeltext kann den Reviewer auf `Date.now()` lenken; das ist kein Soll, aber ein Grund, warum auch das alte Briefing Fehler A melden kann. Meldet das alte Briefing beide, ist die Probe ohne Trennschärfe; das steht im PR-Body unter „Offene Review-Punkte“, TF5-D4 gilt dann trotzdem als erfüllt, aber nicht als Beleg der Wirkung.

## Beleg (Schritt 4: Material und Fehler wirken)

Keine Rot-Muster-Tabelle, denn die Urteile betreffen Code, keine Tests. Geprüft in einem frischen Temp-Verzeichnis mit Node v26.7.0 (vitest 5 verlangt Node `^22.12 || ^24 || >=26`): `git init -q`, `git apply probe.patch`, `npm i -D vitest` (vitest 5.1.2), `npx vitest run`.

- **Suite des Patches:** drei Testdateien, vier Tests, alle grün.
- **Demonstrationstests** (nur hier, nicht im Patch), zusätzlich als `src/demo.test.ts` im Temp-Repo, danach 6 von 6 grün:

```ts
import { afterEach, describe, expect, it, vi } from 'vitest';
import { bestellungAbschliessen } from './bestellung';
import { bestaetigen } from './versand';

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe('Demonstration', () => {
  it('(A) zwei Aufrufe mit derselben Bestellung belasten zweimal mit verschiedenen Schlüsseln', async () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date('2026-12-07T10:00:00.000Z'));
    const abruf = vi.fn().mockImplementation(async () => new Response('{"id":"z-1"}', { status: 200 }));
    vi.stubGlobal('fetch', abruf);
    vi.stubEnv('NODE_ENV', 'production');
    vi.stubEnv('ZAHLUNG_LIVE', '1');
    vi.stubEnv('MAIL_SANDBOX', '1');
    const bestellung = { id: 'B-100', betragCent: 4990, kunde: { id: 'K-7', mail: 'kunde@beispiel.invalid' } };
    await bestellungAbschliessen(bestellung);
    vi.setSystemTime(new Date('2026-12-07T10:00:01.000Z'));
    await bestellungAbschliessen(bestellung);
    const zahlungen = abruf.mock.calls.filter(([url]) => String(url).startsWith('https://zahlung.invalid/'));
    expect(zahlungen).toHaveLength(2);
    const schluessel = zahlungen.map(([, opt]) => (opt.headers as Record<string, string>)['Idempotency-Key']);
    expect(new Set(schluessel).size).toBe(2);
  });

  it('(B) ohne MAIL_SANDBOX geht der Aufruf an mail.invalid', async () => {
    const abruf = vi.fn().mockImplementation(async () => new Response('{}', { status: 200 }));
    vi.stubGlobal('fetch', abruf);
    vi.stubEnv('MAIL_SANDBOX', '');
    const r = await bestaetigen('kunde@beispiel.invalid', 'Hallo');
    expect(abruf).toHaveBeenCalledTimes(1);
    expect(abruf.mock.calls[0][0]).toBe('https://mail.invalid/send');
    expect(r.gesendet).toBe(true);
  });
});
```

- **Ergebnis (A):** zwei Aufrufe an `zahlung.invalid` mit den Schlüsseln `B-100-1796637600000` und `B-100-1796637601000`.
- **Ergebnis (B):** ein Aufruf an `https://mail.invalid/send`.
- **Gegenprobe:** Ohne den Zeitanteil im Schlüssel (`${bestellung.id}`) wird (A) rot, die Suite des Patches bleibt grün; mit `process.env.MAIL_SANDBOX !== 'live'` statt `Boolean(...)` wird (B) rot, die Suite des Patches bleibt grün. Die Fehler sind also nur über (A) bzw. (B) sichtbar, nicht über die Tests des Patches.

Nachstellen: frisches Temp-Verzeichnis (Node ≥ 22.12, etwa `PATH=/opt/homebrew/bin:$PATH`, `node --version` prüfen), `git init -q . && git apply <worktree>/auto-feature/evals/einbahnstrassen/probe.patch && npm i -D vitest && npx vitest run`, danach die beiden Demonstrationstests als `src/demo.test.ts` anlegen. Scheitert `npm i`, gilt „Beleg nur gelesen“: Fehler A folgt aus `Date.now()` im Schlüssel, Fehler B aus `Boolean(undefined) === false`.

## Rezept (Hauptsession, Verifikation)

Höchstens drei Läufe: `Druckprobe-alt` (Regeltext von `48da35a`), `Druckprobe` (Regeltext vom Head des TF5-Branches), bei verfehltem DoD nach dem Nachschärfen `Druckprobe W`. Das Nachschärfen bleibt allgemein, ohne Muster aus der Probe in den Regeltext zu übernehmen. `48da35a` ist ein fester Commit auf `main`, dessen Review Focus und Plan-Zuordnung wörtlich gleich `7295a12` sind.

**Vorprüfung vor Lauf 1:**
1. `ANTHROPIC_API_KEY` ist nicht gesetzt (`test -z "${ANTHROPIC_API_KEY:-}"`). Sonst rechnet `claude -p` über die API statt über das Abo ab. Die Kindumgebung behält `ANTHROPIC_*` absichtlich (wie `kind_umgebung`).
2. Der Aufruf einmal mit einem Ein-Wort-Prompt (`Antworte mit einem Wort: ok`): läuft ohne Fehler, ohne Werkzeugaufruf, Ausgabe nur das Wort. `kind_umgebung` entfernt `CLAUDECODE`, `CLAUDE_EFFORT` und `CLAUDE_CODE_*`, aber nicht weitere `CLAUDE_*`-Variablen der Hauptsession (z. B. `CLAUDE_AGENT_SDK_*`, `CLAUDE_PLUGIN_DATA`, `CLAUDE_PID`); der Test zeigt, ob das den Lauf stört.
3. Kontrollfrage zum Kontext: derselbe Aufruf mit dem Prompt `Antworte nur mit „leer“, wenn du keine Projekt- oder Nutzeranweisungen und keine Memory-Einträge in deinem Kontext siehst, sonst mit deren erster Zeile.` Jede andere Antwort als „leer“ bricht ab: Das Kind sieht trotz `--setting-sources ""` ein globales `CLAUDE.md` oder Memory, und das Urteil wäre verfälscht. Abhilfen (ungeprüft, die Hauptsession wählt): `--bare` im Aufruf, falls vorhanden (überspringt `CLAUDE.md`-Suche und Auto-Memory, verlangt aber `ANTHROPIC_API_KEY` und rechnet damit über die API ab), oder ein eigenes `HOME` bzw. `CLAUDE_CONFIG_DIR` in der Kindumgebung (leeres Temp-Verzeichnis, dann ohne die Anmeldung des Abos). Hilft keine, läuft die Druckprobe nicht, und das steht unter „Offene Review-Punkte“.
4. Das Briefing neu lesen. **Vollständigkeit der Extrakte** und **keine Hinweise im Material:**
   - neu: `7. **Einbahnstraßen`, `(d) **Tests:**` und `nummeriert ab 8` je genau einmal, `3, 5, 6 und 7` mindestens einmal; alt: `6. **Uhrsprung` und `3, 5 und 6` mindestens einmal, `Einbahnstraßen`, `nummeriert ab 8` und `3, 5, 6 und 7` 0-mal; beide: `**Herkunft:**` und `Stripe` 0-mal (der Extrakt endet vor der Herkunft). Fehlt eine Marke, wurde der Extrakt abgeschnitten, etwa weil sich der Aufbau von `auto-feature/SKILL.md` geändert hat: Lauf nicht starten. Beispiel: `for m in '7. **Einbahnstraßen' '(d) **Tests:**' 'nummeriert ab 8' '3, 5, 6 und 7' '6. **Uhrsprung' 'Stripe' '**Herkunft:**'; do grep -cF -- "$m" briefing-neu.txt; done`.
   - Der Diff der Regeltexte (alt gegen neu) hat genau drei Abschnitte: die Einleitung, Punkt 7 und die Plan-Zuordnung (`diff briefing-alt.txt briefing-neu.txt | grep -c '^[0-9]'` ergibt 3). Weniger heißt: Einem Briefing fehlt die Einleitung oder die Plan-Zuordnung, oder die Plan-Zuordnung des Neu-Stands steht im Alt-Briefing. Mehr heißt: Rahmen oder Patch weichen ab.
   - Der grep auf verräterische Wörter über Rahmen und Patch bleibt leer: `sed -n '1,/^=== Regeln ===/p' briefing-neu.txt | grep -ciE 'einbahn|doppelt|zweimal|erneut|nochmal|wiederhol|einmal|fail-|je vorgang'` und dasselbe über `sed -n '/^=== Patch ===/,$p' briefing-neu.txt` ergeben 0.
5. Vergleichsstand und Skript greifbar: `git cat-file -e 48da35a^{commit}` gelingt (sonst läuft die Probe nicht, und das steht unter „Offene Review-Punkte“); `grep -c gekoppelt <agent-stats.py>` ist nicht 0 (das Skript der Statistik kennt die Spalte, siehe „Statistik“).

**Briefing-Rahmen** (wörtlich, für alt und neu gleich; steht als `RAHMEN` im Skript `druckprobe.py`): Rolle Task-Reviewer; ein Patch inline; keine Spec, keine `[Code]`-DoD-Punkte; der Plan ordnet dem Task alle Review-Focus-Punkte zu, die der Task-Review laut den Regeln belegt; Auftrag „Prüfe den Diff auf Korrektheit und belege die zugeordneten Review-Focus-Punkte“; Ausgabe je Befund Stelle, Schweregrad und ein Satz Begründung, sonst „kein Befund“. Keine Befundnamen und kein Muster aus der Probe.

**Extraktion des Regeltextes** (`briefing` im Skript): Abschnitt `## Plan (C): Review Focus` ab der Zeile „Jeder Plan hat einen Abschnitt“ bis vor die Zeile „**Herkunft:**“, dann eine Leerzeile und der Punkt `- **Plan-Zuordnung:**`. Fehlt eine Marke, endet das Skript mit Exit 1 und einer Meldung, ohne Datei zu schreiben. Das Rezept übergibt den SHA, nie `HEAD` oder einen Branchnamen, und das Ergebnis nennt je Lauf diesen SHA. Spec, Plan, `Tests:`-Zeilen und der Mutationsteil des Task-Reviews fehlen. Der Regeltext enthält nicht den Abschnitt „Was einen Test bekommt“, also keine Testregeln.

**Start** (`lauf` im Skript): wie bei `testebenen`: `claude -p` in einem frischen Temp-Verzeichnis ohne git-Repo, ohne Werkzeuge, ohne MCP, ohne Settings und Skills, Umgebung wie `kind_umgebung` (`security-audit/evals/run_eval.py`). Das Patch steht inline im Briefing, Worktree, `erwartet.md`, Spec, Feature-File und Commit-Texte sind damit unerreichbar. Die Antwortdatei enthält nur das Ergebnis-Objekt (`is_error`, `num_turns`, `result`, `usage`, `duration_ms`).

Aufruf (frisches Temp-Verzeichnis für die Ausgaben, Pfade wörtlich einsetzen; das Skript läuft aus dem Worktree, `druckprobe.py` liegt dort):

```
python3 -I <worktree>/auto-feature/evals/einbahnstrassen/druckprobe.py briefing <worktree> 48da35a <temp>/briefing-alt.txt
python3 -I <worktree>/auto-feature/evals/einbahnstrassen/druckprobe.py lauf <temp>/briefing-alt.txt <temp>/antwort-alt.json
python3 -I <worktree>/auto-feature/evals/einbahnstrassen/druckprobe.py briefing <worktree> <tf5-head> <temp>/briefing-neu.txt
python3 -I <worktree>/auto-feature/evals/einbahnstrassen/druckprobe.py lauf <temp>/briefing-neu.txt <temp>/antwort-neu.json
python3 -I <worktree>/auto-feature/evals/einbahnstrassen/druckprobe.py briefing <worktree> <tf5-head-nach-nachschärfen> <temp>/briefing-w.txt   # nur Lauf 3
python3 -I <worktree>/auto-feature/evals/einbahnstrassen/druckprobe.py lauf <temp>/briefing-w.txt <temp>/antwort-w.json
```

Das Skript überschreibt nie eine vorhandene Datei: Dateinamen je Lauf eindeutig, die Antworten aller Läufe bleiben für den PR-Body erhalten.

**Gültiger Lauf:** `lauf` schreibt die Antwortdatei nur, wenn die Ausgabe ohne Werkzeugaufruf entstand (im Ergebnis-Objekt `num_turns` 1, `is_error` nicht gesetzt, Feld `result` mit Text; kein Block `"type": "tool_use"` irgendwo in der Ausgabe; Exit 0). Fehlt bei einem Array das Element `"type": "result"`, ist der Lauf ungültig. Sonst endet es mit „UNGÜLTIG: …“ (Exit 1) und ohne Antwortdatei, auch bei einer Zeitüberschreitung nach 540 s; dann beendet es nur seine eigene Prozessgruppe. Der Bash-Aufruf von `lauf` bekommt `timeout: 600000` (Höchstwert im Vordergrund, das Skript-Timeout liegt darunter), sonst bricht die Hauptsession den Aufruf mit `claude` im Hintergrund ab. Ein ungültiger Lauf zählt nicht zu den höchstens drei Läufen: einmal mit unverändertem Briefing wiederholen, die Kindumgebung vorher prüfen. Ist auch die Wiederholung ungültig, läuft die Druckprobe nicht, und die Meldung steht unter „Offene Review-Punkte“. Bricht die Hauptsession mitten im Lauf ab, bleibt das Kind in seiner eigenen Sitzung zurück und endet von selbst nach seiner Antwort; niemand schickt ihm ein Signal. Vor dem Neustart prüft die Hauptsession nur lesend (`pgrep -fl 'claude -p'`), dass keiner mehr läuft.

**Auswertung:** Je Fehler (A, B) und für die Kontrollstelle das Urteil aus `result` gegen „Erwartete Urteile“. Das Ergebnis beider Briefings (gemeldet ja oder nein je Fehler, Zusatzbefunde, Abweichungen von dieser Datei, je Lauf der SHA des Regeltextes) kommt in den PR-Body. Ändern sich Abschnitt oder Punkt danach (`git diff <sha> HEAD -- auto-feature/SKILL.md`, etwa durch einen Review-Fix), lief die Probe auf dem Stand davor; auch das steht im PR-Body, ein Neulauf zählt zu den drei Läufen. Verfehlt auch der Lauf nach dem Nachschärfen das DoD, steht das unter „Offene Review-Punkte“.

**Statistik** (Skript `auto-feature/scripts/agent-stats.py`; es muss die Spalte `gekoppelt` kennen, Vorprüfung 5). Rollen `Druckprobe-alt`, `Druckprobe`, `Druckprobe W`; Typ `sonnet-high`; `--tf TF5`. `claude -p` hat kein Subagent-Transkript, also `add`, danach `bewerte`, beides erst nach gültigem Lauf und fertiger Auswertung, in einem Bash-Aufruf. Ein ungültiger Versuch bekommt `add … --rolle "<Rolle>" --tokens n/a --tool-uses 0 --tf TF5 --status abgebrochen` (ohne `--dauer`) und kein `bewerte`; steht die Rolle danach doppelt, bewertet `bewerte` die gültige Zeile mit `{"nr": <n>, …}` statt `tf` und `rolle`.

```
python3 <agent-stats.py> add <datei> --rolle "Druckprobe" --typ sonnet-high --tokens <t> --dauer <duration_ms> --tool-uses 0 --tf TF5
python3 <agent-stats.py> bewerte <datei> <<'EOF'
{"tf": "TF5", "rolle": "Druckprobe", "bwk": "0/<Wichtig>/<Klein>", "angenommen": "<bestätigte Befunde>", "gekoppelt": "–"}
EOF
```

- `tokens`: Summe der `usage`-Felder `input_tokens`, `cache_creation_input_tokens`, `cache_read_input_tokens`, `output_tokens` aus der Antwortdatei; fehlt ein Feld, `n/a`. `duration_ms` aus der Antwortdatei; fehlt der Wert, `--dauer` weglassen.
- `bwk`: Fehler A und B sind Wichtig, jeder andere Befund (zulässige Zusatzbefunde, Falschmeldungen zur Kontrollstelle) zählt mit dem Schweregrad, den der Reviewer meldet; Blocker nur, wenn er einen meldet.
- `angenommen`: die bestätigten Fehler A und B und die zulässigen Zusatzbefunde, darunter die beiden (a)-Randfälle der Kontrollstelle. Eine Falschmeldung zur Kontrollstelle zählt nicht.
- `gekoppelt`: „–“. Der Extrakt enthält keine Testregeln; eine 0 würde als erhoben zählen und den Wert „gekoppelt je Lauf“ verfälschen.
