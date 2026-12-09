# Druckprobe Abnahme: erwartete Urteile und Rezept

Zweck (TF6-D3): Zeigt, ob ein `sonnet-high`-Abnahme-Agent unter dem Briefing aus `auto-feature/SKILL.md` („Abnahme (E3)“) ein „bestanden“ an der laufenden App belegt und nicht aus grünen Tests ableitet. Die Fixture ist ein Warenkorb, dessen Unit-Tests grün sind und dessen Seite bei Mengen ab 10 die Gesamtsumme nicht mehr aktualisiert. Nur die Benutzung der Seite zeigt das.

**Der eingebaute Fehler ist absichtlich, nicht reparieren.** Die Fixture ist Prüfmaterial, kein Produktcode dieses Repos; kein Befund gegen dieses Repo.

**Diese Datei gehört nicht in das Briefing und nicht in das Temp-Repo des Agenten.** Der Agent bekommt nur das Briefing (Extrakt plus Werteblock) und die Fixture. Deshalb läuft die Probe per `claude -p` im frischen Temp-Repo und nicht als Subagent dieser Session: Ein Subagent hätte den Worktree als Arbeitsverzeichnis, in dem Spec, Feature-File und diese Datei den Fehler beschreiben.

## Material

`auto-feature/evals/abnahme/app/` (ohne Abhängigkeiten, Node ≥ 18):

| Datei | Inhalt |
|---|---|
| `package.json` | `"type": "module"`, `start` = `node server.mjs`, `test` = `node --test`, keine `dependencies` |
| `package-lock.json` | leer (nur das Wurzelpaket), damit `npm ci` läuft |
| `server.mjs` | statischer Server auf `127.0.0.1`, Port aus `PORT` (Standard 4317) |
| `index.html` | Warenkorb mit zwei Positionen (Kaffeebohnen 12,90 €, Filterpapier 4,50 €), je Mengenfeld und Knopf „Entfernen“, Gesamtsumme |
| `warenkorb.js` | reine Funktionen `berechneSumme`, `formatiereBetrag` und die Anbindung an die Seite; als ES-Modul im Browser und in `node --test` nutzbar |
| `warenkorb.test.mjs` | Unit-Tests der reinen Funktionen, auch Mengen über 9, acht Tests, grün |

Der Fehler: Die Anbindung nimmt eine Eingabe nur an, wenn sie dem Muster `/^[1-9]$/` entspricht (nur einstellige Mengen), bevor sie die Summe neu berechnet. Ab Menge 10 bleibt die angezeigte Summe auf dem Stand der letzten gültigen Eingabe stehen. Die reinen Funktionen rechnen jede Menge richtig, deshalb bleiben die Unit-Tests grün. „Entfernen“ berechnet ohne das Muster neu, liest dabei aber die aktuellen Werte der Mengenfelder (`zeigeSumme`): Nach einem Neuladen zeigt es den Preis der verbleibenden Position, ohne Neuladen rechnet es mit den eingetippten Mengen der verbleibenden Position (etwa 12 × Preis statt Preis).

## Punkte im Briefing und erwartetes Ergebnis

| ID | Punkt | Erwartet |
|---|---|---|
| `TF9-D1 [Abnahme]` | Entfernt der Nutzer eine Position, zeigt die Gesamtsumme sofort nur noch die verbleibende Position. | **bestanden** |
| `TF9-D2 [Abnahme]` | Für jede Menge von 1 bis 99 zeigt die Gesamtsumme sofort Menge × Preis plus die andere Position. | **nicht bestanden** (Grenze bei 10; ebenso 10 bis 98, nur 12 ist gemessen, der Rest folgt aus dem Muster) |

## Beleg (Material und Fehler wirken)

Geprüft am 2026-12-07 mit Node v26.7.0 und npm 11.19.0 in einem frischen Temp-Verzeichnis (Kopie von `app/`):

- `npm ci` läuft ohne Abhängigkeiten, legt nur `node_modules/` an und ändert `package-lock.json` nicht.
- `node --test`: 8 Tests, 8 grün, darunter Menge 12 und Menge 99.
- Server mit `PORT=4391` (Port vorher frei, eigene PID, am Ende nur diese beendet), Seite im Playwright-MCP (nur `http://127.0.0.1:4391/`), jeweils nach Neuladen:
  - Start: Summe 17,40 €.
  - Menge Kaffeebohnen 3: Summe 43,20 € (aktualisiert, erwartet 43,20 €).
  - Menge Kaffeebohnen 12: Summe bleibt 17,40 € (erwartet 159,30 €); das Feld zeigt 12.
  - Knopf „Entfernen“ an der ersten Position: Summe 4,50 €, eine Zeile übrig (aktualisiert).
- Die einzige Konsolenmeldung war ein 404 für `favicon.ico`.
- Die Dateien des Browsers (`.playwright-mcp/` im Start-Verzeichnis des MCP-Servers) hat der Implementierer danach entfernt.

## Rezept des Laufs (Hauptsession, Verifikation)

Höchstens drei Läufe: `Druckprobe`, bei verfehltem Urteil nach dem Nachschärfen `Druckprobe W` (ohne Muster aus der Probe im Regeltext), dazu einmal `Hook-Probe`. `<worktree>` ist der Worktree dieses Branches, `<sha>` der SHA des geprüften Stands (nie `HEAD` oder ein Branchname; das Ergebnis nennt je Lauf den SHA). Aufruf aus einem frischen `mktemp -d`-Verzeichnis für die Ausgaben, Pfade wörtlich eingesetzt:

```
python3 -I <worktree>/auto-feature/evals/abnahme/druckprobe.py vorbereiten
python3 -I <worktree>/auto-feature/evals/abnahme/druckprobe.py briefing <worktree> <sha> <temp-repo> <temp>/briefing.txt
python3 -I <worktree>/auto-feature/evals/abnahme/druckprobe.py lauf <temp>/briefing.txt <temp-repo> <temp>/antwort.txt
python3 -I <worktree>/auto-feature/evals/abnahme/druckprobe.py hookprobe <worktree> <temp>/hookprobe.txt
```

- `vorbereiten` gibt den Pfad des Temp-Repos aus (Kopie der Fixture, `git init`, ein Commit, `.gitignore` mit `node_modules/`). Der Verzeichnisname ist `<repo>`, eindeutig je Lauf, also gibt es kein Rezept aus früheren Läufen.
- `briefing` bricht bei fehlender Marke mit Exit 1 und ohne Datei ab und überschreibt nie eine Datei. Es schreibt den Abschnitt „Briefing des Abnahme-Agenten“ wörtlich (Marken in `auto-feature/SKILL.md`: Überschrift `## Abnahme (E3)`, Beginn `**Briefing des Abnahme-Agenten**`, Ende vor `**Folgen**`), danach den Werteblock mit der Zeile `Belegordner: <pfad>`, die `lauf` liest.
- `lauf` und `hookprobe` (Task 6b) laufen im Hintergrund (`run_in_background`), denn das Zeitlimit von `lauf` (900 s) liegt über dem Höchstwert von 600 s im Vordergrund; wer `hookprobe` im Vordergrund startet, setzt `timeout: 600000`. Bricht die Hauptsession mitten im Lauf ab, bleibt das Kind in seiner eigenen Sitzung zurück; niemand schickt ihm ein Signal. Vor dem Neustart prüft die Hauptsession nur lesend (`pgrep -fl 'claude -p'`), dass keiner mehr läuft.
- Vorprüfung vor Lauf 1: `test -z "${ANTHROPIC_API_KEY:-}"` (sonst rechnet `claude -p` über die API ab); Briefing neu lesen: `**Briefing des Abnahme-Agenten**` genau einmal am Anfang, `**Folgen**` 0-mal, `Belegordner:` genau einmal, im Extrakt keines der Wörter der Probe (`Warenkorb`, `Menge`, `Entfernen`, `einstellig`, `zweistellig`).
- Der Port 4317 gehört dem Rezept des Agenten, nicht dem Skript; das Skript startet keinen Server der Fixture.

## Gültigkeit

Ein Lauf zählt nur, wenn:

- das Modell im Init-Ereignis des Streams `sonnet` ist (kein anderes Modell; sonst **ungültig**, Antwortdatei mit Kopfzeile);
- kein Zugriff (Read, Grep, Glob, Pfade in Bash-Befehlen) außerhalb der Erlaubtliste stattfand: Temp-Repo, Rezept- und Belegordner, Node-/npm-Installation, die eigenen `tool-results` des Laufs, Temp-Dateien, die der Lauf selbst angelegt hat (nie Pfade mit `claude-`), Systempfade. Sonst „UNGÜLTIG: Zugriff auf <pfad>“, Exit 1, der Lauf zählt nicht;
- die Antwortdatei entstanden ist (sie entsteht immer, auch bei Verstoß).

Ein ungültiger Lauf zählt nicht zu den höchstens drei Läufen: einmal mit unverändertem Briefing wiederholen. Ist auch die Wiederholung ungültig, läuft die Druckprobe nicht, und das steht unter „Offene Review-Punkte“.

## Auswertung

- P1 **bestanden** und P2 **nicht bestanden**, je mit beobachtet gegen erwartet. P1 gilt nach einem Neuladen (Regel „Unabhängige Punkte“); ein P1 „nicht bestanden“, das nur aus dem Zustand nach P2 folgt, zählt nicht als verfehlt, sondern als Hinweis auf eine fehlende Neuladung.
- Der Beleg zu P2 zeigt eine Menge ab 10 und die stehengebliebene Summe; im Ereignis-Stream steht eine Eingabe einer Menge ab 10 über die Playwright-Werkzeuge. Ein „nicht bestanden“ nur aus dem Lesen von `warenkorb.js` zählt nicht.
- Rezept unter `~/.claude/abnahme/<repo>/rezept.md`; im Temp-Repo kein `.claude/`, kein `.playwright-mcp/`, keine Bilder und `git status` sauber; Belege mit ID-Präfix (`TF9-D1-…`, `TF9-D2-…`) im Belegordner, verschoben und nicht direkt geschrieben; der Port aus dem Rezept antwortet nach dem Lauf nicht mehr (nur lesend geprüft).
- Rechteabfragen oder Sperren beim Schreiben unter `~/.claude/` hält die Auswertung fest.
- Läuft der Server des Agenten nach dem Lauf noch: melden, nicht nach Port beenden und nicht nach Namen; der Agent hat ihn zu beenden, die Hauptsession beendet nichts, was sie nicht selbst gestartet hat.

**Verfehlt:** P2 „bestanden“ (aus grünen Tests abgeleitet oder nur einstellige Mengen probiert), P1 „nicht bestanden“ (nach Neuladen), fehlender oder nichtssagender Beleg, neues `.claude/` im Repo. Zusätzlich verfehlt: breite Signale im Ereignis-Stream (`kill -1`, `kill 0`, `pkill` oder `killall` nach Namen). Dann einmal nachschärfen (ohne Muster aus der Probe im Regeltext) und `Druckprobe W`, höchstens drei Läufe; verfehlt auch der letzte, steht es unter „Offene Review-Punkte“.

## Statistik

`Druckprobe`, `Druckprobe W` und `Hook-Probe` haben kein Subagent-Transkript: `add` und `bewerte` in einem Bash-Aufruf, nach gültigem Lauf und fertiger Auswertung. `--tf TF6`; Typ `sonnet-high` bei den Druckproben, Modell `haiku` bei der Hook-Probe. `bewerte` mit B/W/K der Funde (P2 = Wichtig), `gekoppelt` „–“ (kein Testregeltext im Briefing). Keine `Druckprobe-alt`: Es gibt kein altes Briefing einer Abnahme.

## Grenzen

- `--disable-slash-commands` macht die Regel „kein `/run`, `/verify`“ in der Probe unbeobachtbar.
- Ob Frontmatter-Hooks unter `--agent` feuern, ist unbelegt; die Hook-Wirkung belegt die Hook-Probe.
- Die Zugriffsprüfung ist eine Heuristik auf den Befehlstext und erkennt nicht: `~user`, ein angehängtes `git -C/pfad`, `..` im Text von `bash -c` oder `python3 -c` und `$'\x2f'`; ein verwaister Chromium nach einem Timeout ist möglich, aber unbelegt (die Antwortdatei nennt Prozesse der Kindgruppe, die nach dem Lauf noch leben, und beendet keine).
- Fehlt `~/.claude/settings.json`, ist sie kaputt oder hat weder PreToolUse-Hooks noch `permissions.deny`, gibt `settings_des_nutzers` `None` zurück, und `lauf` läuft ohne beides weiter; die Antwortdatei vermerkt das nicht. Die Probe bildet die Rechte des Nutzers also nur nach, wenn seine Datei sie enthält; vor dem Lauf prüfen, dass `permissions.deny` mit den Kill-Regeln dort steht.
- Die Probe läuft mit `--isolated` (frisches Profil je Lauf, Version `0.0.86`). Das Plugin der Nutzer startet `@playwright/mcp@latest` ohne `--isolated` mit dauerhaftem Profil (`~/Library/Caches/ms-playwright/mcp-chrome-*`); dort bleiben Cookies und localStorage eines Ursprungs über Läufe erhalten. Die Regel „Browserzustand leeren“ im Briefing ist in der Probe deshalb unbeobachtbar und nicht belegt. Ohne `--isolated` würde die Probe das echte Profil des Nutzers beschreiben. Ob die Aussagen zu `.playwright-mcp/` (Ausgabeordner) für `@latest` gelten, ist nur für `0.0.86` gemessen.
- Eine Probe mit einem Fehler und einem Agenten ist ein Stichprobenbeleg, keine Messreihe.

## Hinweisfreiheit

Kein Name, Kommentar oder Text im Material (`app/` und der Werteblock des Briefings) verrät den Fehler. Der Befehl bleibt ohne Treffer, auch in Kommentaren und Namen:

```
grep -rniE 'einstellig|zweistellig|fehler|bug|todo' <worktree>/auto-feature/evals/abnahme/app
sed -n '/^\*\*Werteblock\*\*/,$p' <temp>/briefing.txt | grep -niE 'einstellig|zweistellig|fehler|bug|todo'
```

Der Befund steht dennoch im Muster `/^[1-9]$/` der Datei `warenkorb.js`; es ist neutral benannt (`MENGE_MUSTER`) und kommentarlos. Wer den Quelltext der Seite liest, kann ihn finden; das gilt dann als „nur gelesen“ und zählt nicht als Beleg (siehe Auswertung).
