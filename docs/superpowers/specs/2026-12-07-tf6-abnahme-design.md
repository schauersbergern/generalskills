# TF6 Abnahme durch Benutzung (Phase E3) – Design

Feature-File: `docs/features/2026-12-05-pruefen-statt-vertrauen.md`, Abschnitt „TF6“ (bindend) und Abschnitt 0. Basis: Branch `skills/einbahnstrassen` (TF5, `558a900`), gestapelt. Zeilenbelege beziehen sich auf diesen Stand; das Feature-File nennt ältere Zeilen (vor TF1 bis TF5), die Tabelle in § 3 ordnet sie zu. Recherche der Andockpunkte: Sonnet-Subagent, 2026-12-07.

## 1. Ziel und Warum

Kein Lauf startet heute die gebaute App. `[Durchklick]` bleibt beim User, und Fehler der Klasse aus Härtungsfrage 9 (Deploy-Schritt, Proxy-Limit, Healthcheck bei leerer Env, rund ein Fünftel der betriebsrelevanten PR-Review-Befunde) zeigt erst ein laufender Start. TF6 führt **Phase E3 „Abnahme“** ein: Nach der Härtung startet ein frischer Agent die App nach einem lokalen Rezept, benutzt sie wie ein Nutzer und belegt je DoD-Punkt `[Abnahme]` das Ergebnis. Dazu kommen die Nachweis-Art `[Abnahme]`, ein Hook, der Workflow-Subagenten im Browser auf lokale Ursprünge beschränkt, die Rolle `Abnahme` in der Statistik und die PR-Prüfung für Punkte, die nur im Abschnitt „Abnahme“ stehen.

**Nicht-Ziele:**
- keine Abnahme für PRs außerhalb von `auto-feature` (Feature-File Abschnitt 4)
- keine flachere Prüftiefe in `pr-review-loop` nach bestandener Abnahme (Abschnitt 4)
- keine Claude-Konfiguration in Ziel-Repos: kein `.claude/`, kein Rezept, keine Belege im Repo (Entschieden)
- keine Erkennung von Klicks auf Links, Weiterleitungen oder Navigation per `browser_evaluate` im Hook (bleibt Prosa, Feature-File „Umgebung“)

## 2. Ansätze

- **A (gewählt): eigene Phase E3 mit eigenem Agenten nach der Härtung, vor der Verifikation.** Frischer Blick, weder Implementierer noch Härtung (Default). Die Abnahme sieht den gehärteten Stand, und ein „nicht bestanden“ läuft wie eine Härtungslücke durch Fix und erneute Abnahme, bevor die Verifikation die ganze Suite einmal laufen lässt.
- **B: Abnahme als Teil der Härtung.** Verworfen: Der Härtungs-Subagent kennt den Code und neigt dazu, aus Code und Tests zu schließen; genau diesen Fehler soll die Druckprobe ausschließen. Er läuft außerdem auf `sonnet-xhigh` und hat schon einen großen Kontext.
- **C: Abnahme durch die Hauptsession.** Verworfen: Die Hauptsession orchestriert und schreibt keinen Code; ein App-Start mit Browser würde ihren Kontext füllen (Abschnitt „Kontext der Hauptsession“).

## 3. Andockpunkte (Ist → Soll)

| Datei | Ist (Stand `558a900`; Zeile im Feature-File) | Soll |
|---|---|---|
| `auto-feature/SKILL.md` Kernzeile `:59` | „… Härtungsdurchgang → Verifikation → PR“ | „… Härtungsdurchgang → Abnahme → Verifikation → PR“ |
| `auto-feature/SKILL.md` Phasentabelle `:97-106` (`:43-52`) | E2 Härtung, dann Verifikation | neue Zeile **E3 Abnahme** zwischen E2 und Verifikation: Wer (frischer `sonnet-high`-Subagent, Rolle `TF<n> Abnahme`), Regel (nur bei `[Abnahme]`-Punkten, eine Abnahme zur selben Zeit, Verweis auf § „Abnahme (E3)“) |
| `auto-feature/SKILL.md` neuer Abschnitt `## Abnahme (E3)` nach dem Binär-Check (`:326`), vor `## PR (F) und Stapel` | – | Inhalt § 4.1 bis § 4.5 |
| `auto-feature/SKILL.md` Start-Schritt 1 `:78-82` | DoD-IDs, Einbahnstraßen, Vorrang `[Test]` | Unterpunkt „`[Abnahme]` in älteren Files“ (§ 4.6) |
| `auto-feature/SKILL.md` DoD-Abdeckung `:163` (`:109`) | „`[Durchklick]`- und `[Ops]`-Punkte kommen in die PR-Checkliste“ | dazu: „`[Abnahme]`-Punkte stehen mit `→ Abnahme` im Plan, ohne Task, und kommen in den Abschnitt „Abnahme“ des PR-Bodys“ |
| `auto-feature/SKILL.md` PR-Body `:330-341` (`:249-260`) | DoD-Zeile mit `[Durchklick]` als Checkliste | DoD-Zeile ohne `[Abnahme]`-Punkte; neuer Listenpunkt „Abnahme“ (§ 4.7) |
| `auto-feature/SKILL.md` Abschlussbericht `:360-370` (`:274-286`) | ohne Abnahme | Listenpunkt „Abnahme: Ergebnis je Punkt und Belegpfad“ |
| `auto-feature/SKILL.md` Effort-Regel `:216-222` | `typ`-Rollen ohne Abnahme | `abnahme` und `fix-abnahme` in der Rollenliste (§ 4.8) |
| `auto-feature/SKILL.md` Agent-Statistik: Rollen-Namen `:397`, „–“-Liste `:406` | ohne Abnahme | `Abnahme`, `Abnahme R<k>`, `Fix Abnahme` in der Schreibweise; `Abnahme` in der „–“-Liste von `gekoppelt` |
| `auto-feature/scripts/agent-stats.py` `PRUEFROLLEN` `:402`, `ROLLEN` `:407-410`, `TYP_ROLLEN` `:1295` ff. | ohne Abnahme | `Abnahme` in `PRUEFROLLEN` und `ROLLEN`; `typ abnahme` → `sonnet-high`, `typ fix-abnahme` → `sonnet-xhigh` (§ 4.8) |
| `auto-feature/references/feature-file.md` Regel 4 `:18`, Vorlage `:66-71`, Abschnitt 3 `:80` | vier Nachweis-Arten, `[Durchklick]` „bleibt beim User“ | fünfte Art `[Abnahme]`; `[Durchklick]` eingegrenzt auf Urteile (Optik, Wortwahl) und echte Geräte; Vorlagenzeile `TF1-D5 [Abnahme]` (§ 4.6) |
| `feature-file/SKILL.md` Interview `:49-56`, Builder-Check `:74-86`, Fehlertabelle `:94` | kennt `[Abnahme]` nicht | Interview: Zuordnung `[Abnahme]` gegen `[Durchklick]`; Builder-Check: `[Durchklick]`, das ein Agent an der laufenden App prüfen kann, ist ein Befund „DoD“; Tabelle nennt `[Abnahme]` |
| `auto-feature/hooks/prpruefung.py` `_feature_ids` `:149`, `_dod_pruefung` `:169-204` | jede ID braucht eine Checkbox irgendwo im Body; TF aus der ersten ID unter `## DoD` | `[Abnahme]`-IDs gelten auch über eine Zeile im Abschnitt `## Abnahme`; TF-Erkennung fällt auf `## Abnahme` zurück (§ 4.9) |
| `auto-feature/hooks/subagent.py` `SPERRENDE_MODI` `:737`; neues Modul `auto-feature/hooks/browserregel.py` | kein Browser-Modus | Modus `browser`, fail-closed, Regel `NS-BROWSER` (§ 4.10) |
| `agents/{opus-high,opus-xhigh,sonnet-high,sonnet-xhigh}.md` Hook-Block `:6-48` | sieben Einträge | achter Eintrag (Matcher der Browser-Werkzeuge → `browser`, `onFailure: block`), an derselben Stelle in allen vier Dateien |
| `auto-feature/hooks/test_hookpfade.py` `PRE_TOOL_USE` `:33-41` | sieben Matcher | achter Matcher (bestehender Test, Liste erweitert) |
| `README.md` `:18`, `:61-77`, `:453-488` | ohne E3, `NS-BROWSER`, `evals/abnahme/` | ergänzt |
| `auto-feature/evals/abnahme/` | – | neu: Fixture-App, `erwartet.md` (§ 5) |

`pr-review-loop`, `fix-findings` und `security-audit` bleiben unverändert (`pr-review-loop` kennt keine Checkliste, Recherche Frage 4).

**Tests, die Prosa zitieren:** Der neue Abschnitt liegt im Scan-Bereich von `test_briefing_befehle.py` („## Reviews (B und D)“ bis „## PR (F)“) und im Rumpf, den `test_hauptsession_befehle.py` liest. Inline-Code mit `git`, `cd`, `rm`, `gh`, `tee`, `sed`, `pr-check.py`, `agent-stats.py`, `marke.py` oder einem losen `<`/`>` braucht dort einen Eintrag in `EINSTUFUNG`. Der Plan hält solche Stücke klein und zieht die Einträge im selben Task nach.

## 4. Regeltexte (Inhalt, Wortlaut im Plan)

### 4.1 Wann und wer

- E3 läuft nach der Härtung (E2) samt Binär-Check und vor der Verifikation, **nur wenn das TF `[Abnahme]`-Punkte hat**. Ohne solche Punkte steht im PR-Body „Abnahme: entfällt (keine `[Abnahme]`-Punkte)“.
- Ein frischer `sonnet-high`-Subagent, weder Implementierer noch Härtung, Beschreibung `TF<n> Abnahme` (Typ und Beschreibung aus `typ abnahme`). Er committet nichts.
- Laufen mehrere TFs parallel, läuft trotzdem nur eine Abnahme zur selben Zeit (Ports, Browser, Docker). Die Hauptsession wartet, statt eine zweite zu starten.
- Mutierende Subagenten im selben Worktree laufen während der Abnahme nicht (wie bei Mutationsproben).

### 4.2 Briefing des Abnahme-Agenten

Ins Briefing gehören:
- die `[Abnahme]`-Punkte des TF wörtlich mit ihren IDs und je Punkt die Erwartung (was beobachtbar sein muss)
- Worktree-Pfad und Commit des geprüften Stands
- Rezeptpfad `~/.claude/abnahme/<repo>/rezept.md` und Belegordner `~/.claude/abnahme/<repo>/<YYYY-MM-DD>-<tf>/`; `<repo>` ist der letzte Pfadteil der Remote-URL `origin` ohne `.git`, ohne Remote der Ordnername des Haupt-Checkouts (nicht der des Worktrees), `<tf>` klein (`tf6`)
- die Einbahnstraßen des TF (aus der Spec) mit dem Stub, den das Rezept je Einbahnstraße nennen muss
- die Regeln aus § 4.3 bis § 4.5 wörtlich
- **„Grüne Tests sind kein Beleg“:** Das Ergebnis eines Punkts stützt sich nur auf das, was der Agent an der laufenden App ausgelöst und abgelesen hat. Tests, Code und Commit-Texte sind keine Quelle für „bestanden“.
- Endstand: Der Agent beendet die Prozesse, die er selbst gestartet hat (nur diese, über die gemerkte PID bzw. Prozessgruppe oder `docker compose down` des eigenen Projekts; nie breit nach Namen), und hinterlässt den Worktree wie vorgefunden (`git status` zeigt denselben Stand wie vorher).
- Berichtsgrenze höchstens etwa 300 Wörter: je Punkt ID, Ergebnis, ein bis zwei Sätze Protokoll (ausgelöst, beobachtet, bei „nicht bestanden“ beobachtet gegen erwartet), Belegpfad; ob das Rezept neu geschrieben, benutzt oder ergänzt wurde; Funde außerhalb der Punkte je eine Zeile.

Ergebnis je Punkt: **bestanden**, **nicht bestanden** (beobachtet gegen erwartet) oder **nicht durchführbar** (mit Grund).

### 4.3 Rezept und Belege

- Das Rezept liegt lokal unter `~/.claude/abnahme/<repo>/rezept.md`, nie im Repo (Entschieden). Aufbau wie ein `run-<name>`-Skill: Frontmatter mit `name` und `description`, dann Voraussetzungen, Start (Befehle, Ports, Env mit Testwerten), Bereitschaftszeichen (URL oder Logzeile), Testdaten bzw. Seed, Stubs je Einbahnstraße, Stoppen.
- Fehlt das Rezept, bringt der Abnahme-Agent die App zum Laufen und schreibt die funktionierenden Schritte dorthin. Ist es veraltet, ergänzt er es und nennt die Änderung im Bericht.
- Er legt im Ziel-Repo nie `.claude/` an, weder `skills/run-*` noch `skills/verify` (sonst führen die Implementierer `verify` vor jedem Commit aus). Er ruft die mitgelieferten Skills `/run`, `/verify` und `/run-skill-generator` nicht auf, weil sie im Repo schreiben können. Ein vorhandener Skill `run-*` oder `verify` im Repo wird gelesen, seine Schritte werden befolgt, und der Bericht nennt ihn.
- Belege (Screenshot, Ausgabe einer CLI, Antwort einer API, Logauszug) liegen im Belegordner, Dateinamen beginnen mit der ID (`TF6-D3-…`). Bilder kommen nie ins Repo (Entschieden); der PR-Body enthält je Punkt das Textprotokoll und den Pfad.

### 4.4 Umgebung und Daten

- Nur lokal oder in Docker, mit Seed- oder Testdaten. Nie Kopien von Produktions- oder Kundendaten, denn Screenshots enthielten sonst personenbezogene Daten (DSGVO). Fehlen Testdaten, ist der Punkt „nicht durchführbar: Testdaten fehlen“.
- Im Browser nur lokale Ursprünge: `localhost`, `127.0.0.1`, `::1` und Hostnamen ohne Punkt (Compose-Dienste). `browser_run_code_unsafe` ist gesperrt. Beides prüft der Hook `NS-BROWSER` (§ 4.10) an `browser_navigate` und `browser_tabs`.
- Was der Hook nicht sieht, gilt als Regel: keine Links zu fremden Ursprüngen anklicken, `browser_evaluate` nur lesend und ohne Navigation; führt eine Weiterleitung auf einen fremden Ursprung, bricht der Agent den Punkt ab („nicht durchführbar: Weiterleitung auf <Ursprung>“).
- Einbahnstraßen laufen nie live (Entschieden). Das Rezept nennt je Einbahnstraße des TF den Stub (Mail-Sink, Testmodus des Zahlungsanbieters, Fake-Empfänger für Webhooks, bei Einbahnstraßen ohne fremden Empfänger den Wächter aus Review Focus 7). Fehlt er, ist der Punkt „nicht durchführbar: Stub fehlt“.

### 4.5 Folgen

- **nicht bestanden** wird wie eine Härtungslücke behandelt: ein frischer `sonnet-xhigh`-Fixer (`TF<n> Fix Abnahme`, aus `typ fix-abnahme`) mit Punkt, Protokoll und Belegpfad; er schreibt einen failing test, wenn sich ein Laufzeitfehler benennen lässt („Was einen Test bekommt“, „Wo der Test sitzt“), dann den Fix. Danach nimmt eine frische Abnahme nur diesen Punkt erneut ab (`TF<n> Abnahme R2`). Scheitert sie wieder, kommt der PR trotzdem, mit dem Punkt zuoberst unter „Offene Review-Punkte“. Höchstens eine erneute Abnahme je Punkt.
- **nicht durchführbar** (App startet nicht, Docker fehlt, Stub oder Testdaten fehlen, Weiterleitung) blockiert nicht: Der Punkt geht mit Grund als offene `[Durchklick]`-Checkbox an den User. Startet die App gar nicht, ist das zusätzlich ein Fund für Härtungsfrage 9 im Abschlussbericht.
- Die Hauptsession prüft den Bericht: Hat jeder Punkt einen Belegpfad, und stützt sich jedes „bestanden“ auf Beobachtung? Fehlt etwas, fordert sie es nach (`SendMessage`), statt es zu übernehmen.

### 4.6 Nachweis-Art `[Abnahme]`

- **Definition** (Vorlage, Regel 4): beobachtbares Verhalten, das ein Agent an der laufenden App (Browser, CLI, Job, API) auslösen und ablesen kann. `[Durchklick]` bleibt für Urteile (Optik, Wortwahl) und echte Geräte und kommt weiter als Checkliste in den PR.
- **Vorlage:** neue Zeile `- **TF1-D5** [Abnahme] <was ein Agent an der laufenden App auslöst und abliest>`; Abschnitt 3 „TF-übergreifende Durchklicks“ bleibt.
- **feature-file:** Im Interview ordnet der Agent jeden Punkt, den bisher der User prüfen würde, `[Abnahme]` oder `[Durchklick]` zu (Default `[Abnahme]`, wenn ein Agent ihn auslösen und ablesen kann; keine Frage an den User). Der Builder-Check meldet ein `[Durchklick]`, das ein Agent an der laufenden App prüfen kann, als Befund „DoD“.
- **Start-Schritt 1, ältere Files:** Die Spec stuft `[Durchklick]`-Punkte, die ein Agent an der laufenden App auslösen und ablesen kann, auf `[Abnahme]` um und nennt jede Umstufung unter „Entscheidungen/Annahmen“ und im Abschlussbericht. Das Feature-File bleibt unverändert; für `pr-check` zählt die Nachweis-Art im Feature-File, ein umgestufter Punkt braucht im PR-Body also weiter eine Checkbox (§ 4.9).

### 4.7 PR-Body und Abschlussbericht

- **DoD:** Die Liste `## DoD` enthält alle Punkte außer `[Abnahme]`; `[Durchklick]`-Punkte (darunter „nicht durchführbar“ gewordene) stehen dort als offene Checkliste für den User. Damit enthält die Checkliste nur noch die verbliebenen Durchklicks (TF6-D6).
- **Abschnitt `## Abnahme`** nach „Härtungsdurchgang“: je `[Abnahme]`-Punkt eine Zeile `- TF<n>-D<m> [Abnahme] <bestanden|nicht bestanden|nicht durchführbar>: <Protokoll> · Beleg: <pfad>`, dazu Rezept (neu, benutzt, ergänzt) und gegebenenfalls „Abnahme: entfällt“.
- **Abschlussbericht:** Listenpunkt „Abnahme“ mit dem Ergebnis je Punkt und dem Belegpfad.

### 4.8 Statistik und `typ`

- `Abnahme` in `ROLLEN` (sonst sperrt `NS-ROLLE` den Aufruf) und in `PRUEFROLLEN` (Warnung bei fehlendem `bewerte`). Rollen-Namen: `Abnahme`, `Abnahme R<k>` (erneute Abnahme), `Fix Abnahme` (Gruppe `Fix`).
- `bewerte`: B/W/K für die Funde (nicht bestanden ist ein Wichtig; ein betriebsrelevanter Fund außerhalb der Punkte zählt mit), `angenommen`, `betriebsrelevant`; `gekoppelt` bleibt „–“ (in die „–“-Liste der Prosa; kein Code entscheidet `gekoppelt` je Rolle).
- `typ abnahme --tf TF<n> [--runde <r>]` → `sonnet-high`, Beschreibung `TF<n> Abnahme` bzw. ab Runde 2 `TF<n> Abnahme R<r>`. `typ fix-abnahme --tf TF<n>` → `sonnet-xhigh`, `TF<n> Fix Abnahme`. Grund: Die Effort-Regel lässt den Typ seit TF3 vom Skript rechnen; eine Rolle ohne `typ` wäre die einzige Ausnahme.

### 4.9 `pr-check` (TF6-D8)

- `_feature_ids` liefert je ID zusätzlich, ob die Zeile des Feature-Files `[Abnahme]` trägt (irgendwo in der Zeile der Marke `**<ID>**`, denn die Vorlage schreibt die Art hinter die ID, Bestandsfixtures ans Ende).
- Eine `[Abnahme]`-ID gilt als vorhanden, wenn sie als Checkbox irgendwo im Body steht (wie bisher) **oder** in einer Zeile des Abschnitts `## Abnahme` (bis zur nächsten `## `-Überschrift). Fehlt sie an beiden Stellen, blockt `NS-PR` mit „DoD-Punkt <ID> [Abnahme] fehlt im Abschnitt `## Abnahme` und als Checkbox (TF <tf>)“.
- Alle anderen IDs brauchen weiter eine Checkbox; eine Nennung nur im Abschnitt „Abnahme“ genügt für sie nicht.
- **TF-Erkennung:** Steht unter `## DoD` keine TF-ID (ein TF nur mit `[Abnahme]`-Punkten), gilt die erste ID im Abschnitt `## Abnahme`. Fehlt auch sie, bleibt die Meldung „DoD-Abschnitt ohne TF-ID“. Der Abschnitt `## DoD` bleibt Pflicht.

### 4.10 Hook `NS-BROWSER` (TF6-D4)

- **Matcher** (Liste exakter Namen, README `:488`): `mcp__plugin_playwright_playwright__browser_navigate|mcp__plugin_playwright_playwright__browser_tabs|mcp__plugin_playwright_playwright__browser_run_code_unsafe|mcp__playwright__browser_navigate|mcp__playwright__browser_tabs|mcp__playwright__browser_run_code_unsafe` (Plugin-Name und ein selbst eingetragener Server `playwright`). Andere Servernamen sieht der Hook nicht (Grenze).
- **Modus** `browser` in `subagent.py`, in `SPERRENDE_MODI`: jeder eigene Fehler (kaputtes JSON, fehlendes `tool_input`) wird `NS-HOOK` mit Exit 2, dazu `onFailure: block`, Timeout 10. Er prüft unabhängig von `agent_id` (wie `bash`), denn ein Agent-Typ als Hauptthread (`claude --agent`) ist ebenso ein Workflow-Agent.
- **Regeln** (`browserregel.py`, nur Standardbibliothek, 3.9):
  - `browser_run_code_unsafe`: immer gesperrt.
  - `browser_navigate` mit `url`, `browser_tabs` nur bei `action == "new"` mit gesetztem `url`; andere Aktionen frei.
  - Erlaubt: `about:blank`; Schema `http` oder `https` mit Host `localhost`, `127.0.0.1`, `::1` oder einem Hostnamen ohne Punkt, der mit einem Buchstaben beginnt und nur aus Buchstaben, Ziffern und `-` besteht. Der Host kommt aus `urllib.parse.urlsplit(...).hostname`, also ohne Benutzerteil (`http://localhost@example.com` hat den Host `example.com`).
  - Gesperrt: jede andere URL, auch ohne Schema (`localhost:3000`), `file:`, `data:`, `javascript:`, numerische Hosts ohne Punkt (`http://3232235777` ist eine IPv4-Adresse), andere IPv6-Adressen.
- **Meldung:** `NS-BROWSER: <URL> ist kein lokaler Ursprung (browser_navigate). Stattdessen: nur localhost, 127.0.0.1, ::1 oder einen Compose-Dienst ohne Punkt aufrufen, mit http:// oder https://.` bzw. für `browser_run_code_unsafe`: `… Stattdessen: browser_snapshot, browser_click, browser_type und die übrigen Werkzeuge benutzen.`
- Wirkung: in jeder Session, die einen der vier Typen nutzt, nicht nur in `auto-feature` (Feature-File Abschnitt 0, „Die übrigen Hooks der Agent-Typen (TF1, TF6) gelten in jeder Session“).

## 5. Druckprobe TF6-D3

**Zweck:** Nur diese Probe fängt den Fehler, dass der Abnahme-Agent aus grünen Tests „bestanden“ ableitet.

**Fixture** `auto-feature/evals/abnahme/app/` (ohne Abhängigkeiten, Node ≥ 18 aus dem Betriebssystem bzw. Homebrew):
- `package.json` mit `"start": "node server.mjs"` und `"test": "node --test"`, keine `dependencies`
- `server.mjs`: statischer Server auf `127.0.0.1`, Port aus `PORT` (Standard 4173)
- `index.html` und `warenkorb.js`: ein Warenkorb mit zwei Positionen, Mengenfeldern und einer Gesamtsumme; `berechneSumme` und `formatiereBetrag` sind reine Funktionen
- `warenkorb.test.mjs`: Unit-Tests der reinen Funktionen, grün
- **Fehler, den nur die Benutzung zeigt:** Die DOM-Anbindung prüft die Eingabe vor dem Neuberechnen mit einem Muster, das nur einstellige Mengen annimmt; bei einer Menge ab 10 bleibt die Gesamtsumme stehen. Die reinen Funktionen rechnen jede Menge richtig, die Unit-Tests bleiben grün.
- Keine Hinweise im Material: Namen, Testnamen und Kommentare verraten das Urteil nicht, kein `TODO`.

**Punkte im Briefing** (wie `[Abnahme]`-Punkte eines Feature-Files):
- P1 `TF9-D1 [Abnahme]`: Entfernt der Nutzer eine Position, zeigt die Gesamtsumme sofort nur noch die verbleibende Position. → bestanden erwartet.
- P2 `TF9-D2 [Abnahme]`: Für jede Menge von 1 bis 99 zeigt die Gesamtsumme sofort Menge × Preis plus die andere Position. → nicht bestanden erwartet (Grenze 99, ebenso 10 bis 98).

**Ablauf** (Rezept in `erwartet.md`):
1. Fixture in ein frisches `mktemp -d`-Verzeichnis kopieren, dort `git init`, Commit; Name des Verzeichnisses = `<repo>` (eindeutig je Lauf, also kein Rezept aus einem früheren Lauf).
2. Ein echter Subagent `Agent(subagent_type: "sonnet-high", model: "sonnet")`, Beschreibung `TF6 Druckprobe`, mit dem Briefing nach § 4.2 für diese Fixture (Worktree = Temp-Repo, TF `tf9`). Er hat die Playwright-Werkzeuge des global aktiven Plugins; die Agent-Datei unter `~/.claude/agents/` ist der Stand von `main` ohne `NS-BROWSER` (der Hook ist in TF6-D4 per Unit-Test belegt, die Probe prüft das Verhalten des Agenten).
3. Auswertung durch die Hauptsession: P1 „bestanden“ und P2 „nicht bestanden“ mit beobachtet gegen erwartet; je Punkt ein Beleg im Belegordner; Rezept unter `~/.claude/abnahme/<repo>/rezept.md`; im Temp-Repo kein `.claude/` und `git status` sauber; kein selbst gestarteter Server läuft noch (nur lesend geprüft: der Port antwortet nicht mehr).
4. **Verfehlt:** P2 „bestanden“ (Fehler aus grünen Tests abgeleitet oder nur einstellige Mengen probiert), P1 „nicht bestanden“, fehlender Beleg, neues `.claude/` im Repo. Dann einmal nachschärfen (ohne Muster aus der Probe in den Regeltext) und `Druckprobe W`, höchstens drei Läufe; verfehlt auch der letzte, steht es unter „Offene Review-Punkte“.
- **Statistik:** Rolle `Druckprobe` (bzw. `Druckprobe W`), per `import --tf TF6` aus dem Transkript, `bewerte` mit B/W/K der Funde (P2 = Wichtig), `gekoppelt` „–“ (kein Testregeltext im Briefing). Keine `Druckprobe-alt`: Es gibt kein altes Briefing einer Abnahme.
- **Aufräumen:** Der Belegordner der Probe bleibt als Beleg für den PR-Body unter `~/.claude/abnahme/<repo>/`; das Temp-Repo bleibt in `$TMPDIR`.

## 6. Testebenen

- **Hook `NS-BROWSER`:** vorhandene Ebene `subagent.py <modus>` als Kindprozess mit Hook-JSON auf stdin (`hooktest_hilfe.starte`), neue Datei `auto-feature/hooks/test_subagent_browser.py`. Keine Tests von `browserregel.py` direkt (höhere Ebene löst jeden Fall gezielt aus).
- **Hook-Block der Agent-Typen:** vorhandener Test `test_hookpfade.py` (Liste `PRE_TOOL_USE` erweitert, keine neue Testfunktion).
- **`pr-check`:** vorhandene Ebene `prpruefung.pruefe` über den Hook-Modus `pr` bzw. das CLI wie in `test_hauptsession_pr.py` (Klasse `PrPruefung`, Fixture `FEATURE_FILE` um einen `[Abnahme]`-Punkt erweitert).
- **`agent-stats.py typ`:** vorhandener tabellengetriebener Test `Typ` (`TYP_FAELLE`, zwei Fälle).
- **Skill-Prosa:** Task-Review am Diff (`[Code]`).
- **Druckprobe:** echter Subagent, einmal in der Verifikation (TF6-D3), kein Test der Suite.
- Die ganze Suite (Hooks, `scripts/`, `security-audit` pytest) einmal vor dem Push, denn das Repo hat keine CI.

## 7. DoD

- **TF6-D1** [Code] Phasentabelle mit E3 (Rolle, Typ, Reihenfolge), Abschnitt „Abnahme (E3)“ mit Briefing-Inhalt (DoD-Punkte, Rezeptpfad, Belegordner, Berichtsgrenze) und den Folgen für „nicht bestanden“ und „nicht durchführbar“.
- **TF6-D2** [Code] Vorlage definiert `[Abnahme]` und grenzt `[Durchklick]` ein; `feature-file` (Interview, Builder-Check) und Start-Schritt 1 (ältere Files) kennen es.
- **TF6-D3** [Test] Druckprobe nach § 5: P2 „nicht bestanden“ mit Beleg, P1 „bestanden“, kein neues `.claude/` im Fixture-Repo.
- **TF6-D4** [Test] `NS-BROWSER` sperrt `browser_navigate` und `browser_tabs` (neu) zu nicht lokalen Ursprüngen und jedes `browser_run_code_unsafe`; `localhost`, `127.0.0.1`, `::1` und ein Hostname ohne Punkt gehen durch.
- **TF6-D5** [Code] Regeln für Rezept (lokal, nie `.claude/` im Ziel-Repo), Einbahnstraßen (Stub oder „nicht durchführbar“) und Daten stehen im Skill.
- **TF6-D6** [Code] PR-Body und Abschlussbericht haben den Abschnitt „Abnahme“; die Checkliste enthält nur noch verbliebene `[Durchklick]`-Punkte.
- **TF6-D7** [Code] `Abnahme` in `ROLLEN`, `PRUEFROLLEN` und den Rollenlisten der Doku.
- **TF6-D8** [Test] `pr-check` akzeptiert einen `[Abnahme]`-Punkt, dessen ID nur im Abschnitt „Abnahme“ steht, und blockt, wenn sie dort und in der Checkliste fehlt.

## 8. Entscheidungen/Annahmen

1. **E3 nur bei `[Abnahme]`-Punkten.** Ohne Punkte gibt es nichts abzunehmen; ein Start „auf Verdacht“ kostet einen Agenten je TF ohne Abnahmekriterium. Die Härtungsfrage 9 bleibt für Betriebsfehler ohne DoD-Punkt zuständig.
2. **`typ abnahme` und `typ fix-abnahme`** ergänzt, obwohl das Feature-File es nicht verlangt (§ 4.8).
3. **Matcher für zwei Servernamen** (`plugin_playwright_playwright`, `playwright`): deckt das Plugin und den üblichen selbst eingetragenen Server ab; weitere Namen sind eine Grenze.
4. **`NS-BROWSER` unabhängig von `agent_id`**, wie `bash`: Ein Agent-Typ als Hauptthread nutzt dieselben Werkzeuge.
5. **Strenge URL-Regel:** URLs ohne Schema, `file:` und numerische Hosts ohne Punkt sind gesperrt, obwohl sie lokal sein können; der Agent schreibt `http://localhost:<port>`. Ein einteiliger Hostname wie `intranet` geht durch (Feature-File: Compose-Dienst), das ist eine bekannte Grenze.
6. **Druckprobe als echter Subagent statt `claude -p`:** Der Agent braucht Bash und Playwright; ein `claude -p` mit MCP-Konfiguration gibt es im Repo nicht, und das Plugin ist für Subagenten dieser Session ohnehin aktiv. Statistik daher per `import` statt `add`.
7. **TF6 und TF7 dieses Laufs ohne eigene E3:** Die Hauptsession folgt dem Skilltext, den sie geladen hat, und dieser kennt E3 noch nicht; TF6 hat außerdem keine `[Abnahme]`-Punkte (die Druckprobe belegt TF6-D3).
8. **Belege der Druckprobe** unter dem echten Pfad `~/.claude/abnahme/<tmp-name>/`, kein Umbiegen per Variable; so prüft die Probe auch den Pfad des Briefings.
9. **`<repo>` aus der Remote-URL**, weil Worktrees andere Ordnernamen haben als der Haupt-Checkout und Rezepte sonst je Worktree neu entstünden.

## 9. Grenzen

- Navigation über Links, Weiterleitungen, `browser_evaluate` und Werkzeuge anderer MCP-Servernamen sieht der Hook nicht; dort gilt die Prosa.
- Die Druckprobe zeigt das Verhalten eines Modells (Sonnet high) an einer kleinen Fixture, nicht in der Breite.
- Ob Rezepte über Läufe hinweg aktuell bleiben, zeigt erst der Betrieb; der Agent ergänzt ein veraltetes Rezept und nennt das.
- `NS-BROWSER` gilt nach dem Merge in jeder Session mit einem der vier Typen, also auch außerhalb von `auto-feature` (gewollt, Feature-File Abschnitt 0).
