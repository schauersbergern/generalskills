# TF5 Einbahnstraßen im Produktcode – Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Einbahnstraßen (Versand an Dritte, Geld, endgültiges Löschen, Veröffentlichen) werden an jeder Prüfschicht der Skills eine eigene Prüfklasse. Eine Druckprobe belegt, dass der neue Review-Focus-Punkt beim Task-Reviewer greift.

**Architecture:** Die Skills bekommen nur Prosa: Review Focus 7, Härtungsfrage 10, einen Risikobereich in `pr-review-loop` und die Zeile „Einbahnstraßen“ in `feature-file`. Dazu kommt Eval-Material unter `auto-feature/evals/einbahnstrassen/`: ein Patch, `erwartet.md` und das Skript `druckprobe.py`.

**Tech Stack:** Markdown, Python 3.9 (nur Standardbibliothek) für `druckprobe.py`, TypeScript/vitest nur als Prüfmaterial im Patch.

**Spec:** `docs/superpowers/specs/2026-12-07-tf5-einbahnstrassen-design.md` (Stand `fec2c40`). Sie ist bindend. Zeilen beziehen sich auf die Basis `7295a12`.

## Global Constraints

- **Öffentliches Repo:** keine Namen privater Repos oder von Kunden in Commits, Skilltext, Testdaten oder Eval-Material.
- **Nicht ändern:**
  - `~/.claude/settings.json`, `~/.claude/skills/`, `~/.claude/agents/`, `agentic-guardrails`
  - die Content-Skills `seo-*`, `viral-post-wizard`, `gpt-image-skill`
  - `fix-findings/`, `auto-feature/hooks/`, `auto-feature/scripts/agent-stats.py`
  - `auto-feature/evals/testebenen/`
- **Neue Skill-Texte:** kein Inline-Code mit `git`, `cd`, `rm`, `gh`, `tee`, `sed`, `<` oder `>`. Sonst brechen `test_briefing_befehle.py` und `test_hauptsession_befehle.py`.
- **Commit-Trailer:** `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- **Gezielte Tests je Task:**

  ```
  /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*_befehle.py'
  ```

  Bei Änderungen an `pr-review-loop` zusätzlich:

  ```
  python3 -m pytest -q security-audit/scripts/test_skill_text.py
  ```

## Review Focus

Feste Checkliste (`auto-feature/SKILL.md`, „Plan (C): Review Focus“):

1. Sperren – trifft nicht zu: keine Sperre, nur Prosa und ein Eval-Skript.
2. Werte an Prisma/PostgreSQL – trifft nicht zu: keine DB.
3. Transaktions-Timeouts – trifft nicht zu: keine Transaktion.
4. Org-/Owner-Scope – trifft nicht zu: kein Modul mit Abfragen.
5. Testaufbau mit genug Quellen – trifft nicht zu: keine Zusammenführungs- oder Nebenläufigkeitstests.
6. Uhrsprung bei Sperren – trifft nicht zu: keine Sperre. Im Patch ist `Date.now()` absichtlich Teil von Fehler A und kein Sperrablauf.
7. Einbahnstraßen – trifft nicht zu: TF5 löst selbst keine aus (Spec § 8.6). `druckprobe.py` ruft `claude -p` ohne Werkzeuge auf. Die Adapter im Patch zielen auf `.invalid`-Hosts und laufen nur mit gestubbtem `fetch`.

TF-spezifisch (ab 8, wie TF5 es selbst einführt):

8. **Gleiche Extrakt-Grenzen alt/neu:** Die Druckprobe extrahiert für `48da35a` und den TF5-Head dieselben Abschnitte. Nur die Einleitung (`:168`), Punkt 7 und „3, 5, 6 und 7“ unterscheiden sich, „Herkunft“ und der Satz zu fortgesetzten Läufen liegen außerhalb. → Task 1 legt die Texte außerhalb des Extrakts ab, Task 4 prüft mit dem Diff der beiden Extrakte (Schritt 5).
9. **Material ohne Hinweise:** Der grep aus Spec § 5 über Rahmen und Patch bleibt leer. → Task 4, Schritt 6.
10. **Inline-Code in neuen Texten:** Die beiden Befehlstests bleiben grün. → jeder Task, Verifikation.
11. **Bestandsschnitte von `test_skill_text.py`:** Der Test liest `pr-review-loop/SKILL.md`, und er bleibt grün. → Task 2.

## DoD-Abdeckung

- TF5-D1 → Task 1, Code
- TF5-D2 → Task 2, Code
- TF5-D3 → Task 1 (Start-Schritt 1), Task 3 (`feature-file`, Vorlage), Code
- TF5-D4 → Task 4, Test Druckprobe (Material, Skript, Rezept). Die Probe läuft in der Verifikation der Hauptsession, Rollen `Druckprobe-alt` und `Druckprobe`. Sie ist kein Test der Suite (Spec § 6).

---

### Task 1: Review Focus 7, Task-Review-Zuordnung und Start-Schritte in `auto-feature/SKILL.md`

**Files:**
- Modify: `auto-feature/SKILL.md`:
  - Start: Schritt 0 `:77` und Schritt 1 `:78-81`
  - „Wo der Test sitzt“, Dublette `:146`
  - Review Focus `:168`, `:178` (nach Punkt 6) und `:180`
  - Plan-Zuordnung `:255`

**Interfaces:**
- Produces: Die Überschrift-Marken `7. **Einbahnstraßen:**`, `(d) **Tests:**` und die Wendung `3, 5, 6 und 7`. Task 4 extrahiert und prüft genau diese Zeichenfolgen.

Tests: keine – reine Prosa für Urteile. Der Task-Review liest sie am Diff (`[Code]`, TF5-D1/D3). Die Wirkung belegt die Druckprobe (Task 4).

- [ ] **Schritt 1: Einleitung `:168` ersetzen.** Neuer Wortlaut:

  „Jeder Plan hat einen Abschnitt **„Review Focus“**. Er beginnt mit der folgenden festen Checkliste wiederkehrender Fehlerklassen, danach folgen TF-spezifische Punkte, nummeriert ab 8. Je Punkt steht im Plan entweder „trifft zu → Task <n>“ oder „trifft nicht zu“ mit einem Satz Begründung. Punkte 1, 2 und 4 nennen beim Zutreffen zusätzlich den Test (`Test <Name>`), Punkt 7 die beiden Tests aus (d). Punkte 3, 5 und 6 sowie (a) bis (c) aus Punkt 7 belegt der Code, der Task-Review liest sie. Ein zutreffender Punkt ohne Task, bei 1, 2 und 4 ohne Test, bei 7 ohne die beiden Tests, ist ein Plan-Fehler.“

- [ ] **Schritt 2: Nach Punkt 6 (`:178`), vor „**Herkunft:**“, Punkt 7 einfügen.** Wortlaut:

  ```
  7. **Einbahnstraßen:** Versand an Dritte (Mail, SMS, Push, Webhooks, API-Aufrufe mit Wirkung beim Empfänger), Geld (Zahlungen, Erstattungen, Rechnungen, Gutschriften), endgültiges Löschen (ohne Wiederherstellung, auch Kaskaden und Fristen; Archivieren zählt nicht) und Veröffentlichen (öffentlich sichtbare Inhalte, Social-Posts, Freigaben an Kunden, DNS und Domains). Keine davon läuft ohne Menschen oder Stub. Für jede Stelle, die eine davon auslöst:
     - (a) **Idempotent bei doppelter Auslösung:** ein Schlüssel je fachlichem Vorgang, nicht je Aufruf oder Request; er übersteht Retry, Doppelklick und einen erneut zugestellten Job. Kann eine Auslösung später kommen, als der Empfänger den Schlüssel hält, weist zusätzlich ein dauerhafter Zustand des Vorgangs die Wiederholung ab.
     - (b) **Gleiche Quelle:** Die Schutzprüfung ermittelt ihr Ziel (Empfänger, Konto, Datensatz, Domain) aus derselben Quelle wie die Aktion, nicht über einen zweiten Weg.
     - (c) **Fail-closed:** Fehlt die Live-Konfiguration oder ist die Umgebung nicht Produktion, geht nichts live hinaus, sondern an den Stub. Ein fehlender oder leerer Wert schaltet nie live.
     - (d) **Tests:** Einer löst die Aktion doppelt aus und prüft am Mock der Systemgrenze bzw. am Ergebnis der Ebene, dass sie einmal wirkt (ein Aufruf, oder bei Idempotenz über den Empfänger alle Aufrufe mit demselben Schlüssel). Einer läuft ohne Live-Konfiguration und prüft, dass nur der Stub angesprochen wird.
     - **Ohne fremden Empfänger** (etwa endgültiges Löschen in der eigenen DB nach Frist) gibt es keinen Stub: Wächter ist eine Freigabe durch einen Menschen oder ein Schalter, der ohne gesetzten Wert nichts auslöst; (c) und der zweite Test aus (d) gelten gegen diesen Wächter.
  ```

  Die Unterpunkte sind mit drei Leerzeichen eingerückt, wie bei Punkt 2. Beispiele für die Ebene der Tests nennt der Text nicht, also auch keine Adapter-Namen aus der Probe.

- [ ] **Schritt 3: An den Absatz „**Herkunft:**“ (`:180`) einen Satz anhängen.** Wortlaut:

  „Punkt 7 kam später dazu: Proben mit Schreibwirkung ohne Beschränkung auf Testkonten und eine Schutzprüfung, die ihr Ziel anders ermittelt als die Aktion, sind als Fehlerklasse belegt; Zahlungsanbieter halten Idempotenzschlüssel nur begrenzt (Stripe: 24 h).“

  Der bestehende Text des Absatzes bleibt unverändert.

- [ ] **Schritt 4: In `:146` „einen Review-Focus-Punkt (1, 2, 4)“ ersetzen.** Neu: „einen Review-Focus-Punkt (1, 2, 4, 7)“.

- [ ] **Schritt 5: In `:255` „Review-Focus-Punkte 3, 5 und 6; der Review belegt sie am Diff.“ ersetzen.** Neu: „Review-Focus-Punkte 3, 5, 6 und 7; der Review belegt sie am Diff, bei 7 die Unterpunkte (a) bis (c). (d) prüft er wie jeden Test der Zeile `Tests:`.“

- [ ] **Schritt 6: Start-Schritt 0 (`:77`) um einen Satz am Ende ergänzen.** Wortlaut:

  „Stammt der Plan des offenen TF von vor der Einführung von Review Focus 7 und nummeriert er einen eigenen Punkt als 7, gelten im Task-Review die Nummern des Plans: Der Task-Review bekommt dann nur die Punkte 3, 5 und 6 wie vor Punkt 7, weder den TF-eigenen Punkt 7 des Plans noch Einbahnstraßen.“

- [ ] **Schritt 7: In Start-Schritt 1 nach „DoD-IDs und Nachweis-Art“ (`:79`) einen Unterpunkt einfügen.** Wortlaut:

  „- **Einbahnstraßen** (Definition: Review Focus 7): Nennt Abschnitt 0 des Files die Zeile „Einbahnstraßen“, übernimmt die Spec jedes TF die dort genannten und gleicht sie gegen Problem, DoD und Code ab. Eine im Code gefundene, die die Zeile nicht nennt, steht unter „Entscheidungen/Annahmen“. Fehlt die Zeile (ältere Files), bestimmt die Spec die Einbahnstraßen aus Problem, DoD und Code und nennt sie dort, mit „keine“, wenn das TF keine auslöst. Für eine Einbahnstraße ohne genannten Freigebenden ist die Freigabe eine offene Frage für den Abschlussbericht. Bis dahin läuft sie nur über den Stub (Start-Schritt 3). Wer freigibt, steht als `[Ops]`-Punkt in der PR-Checkliste und im Abschlussbericht unter „Nötige Ops-Schritte“. Fehlen der DoD eines TF, das eine Einbahnstraße auslöst, die Fehlerpfade „doppelte Auslösung“ und „fehlende Live-Konfiguration bzw. Freigabe“, ergänzt die Spec sie als eigene `[Test]`-Punkte mit fortlaufenden IDs nach dem letzten Punkt des TF.“

- [ ] **Schritt 8: Gezielte Tests laufen lassen** (Befehl unter Global Constraints). Erwartet: `OK`.

- [ ] **Schritt 9: Commit** mit der Nachricht `feat(auto-feature): Review Focus 7 Einbahnstraßen, Task-Review-Zuordnung, Start-Schritte`.

### Task 2: Härtungsfrage 10, Statistik-Zählung und Risikobereich in `pr-review-loop`

**Files:**
- Modify: `auto-feature/SKILL.md`, Härtung `:286`, `:288`, nach `:298`, `:302`; Agent-Statistik `:396`
- Modify: `pr-review-loop/SKILL.md:106`

Tests: keine – Prosa (`[Code]`, TF5-D2). Der Bestandstest `security-audit/scripts/test_skill_text.py` muss grün bleiben.

- [ ] **Schritt 1: „neun Fragen“ durch „zehn Fragen“ ersetzen.** Das betrifft `:286` und `:288`. Danach gibt es im Abschnitt Härtung keine Stelle mit „neun“ mehr.
- [ ] **Schritt 2: Nach Frage 9 (`:298`) Frage 10 einfügen.** Wortlaut:

  „10. **Einbahnstraßen** (Definition: Review Focus 7): jede Stelle im gebauten Code, die eine auslöst. Was passiert bei doppelter oder verspäteter Auslösung (Retry, zweiter Worker, erneut zugestellter Job)? Woher nimmt die Schutzprüfung ihr Ziel? Was passiert ohne Live-Konfiguration und außerhalb der Produktion? Überschneidungen mit Frage 3 und 9 zählen einmal.“

- [ ] **Schritt 3: In `:302` „(Fragen 1–7 und 9)“ ersetzen.** Neu: „(Fragen 1–7, 9 und 10)“.
- [ ] **Schritt 4: An `:396` einen Satz anhängen.** Wortlaut: „Eine Druckprobe, deren Regeltext keine Testregeln enthält (kein Abschnitt „Was einen Test bekommt“, etwa die Einbahnstraßen-Probe), bekommt in beiden Rollen „–“.“ Diesen Satz als letzten Satz der Liste in `:397` anhängen, nicht an `:396`.
- [ ] **Schritt 5: In `pr-review-loop/SKILL.md:106` „Löschen von Daten (auch Kaskaden), “ ergänzen.** Neu: „Löschen von Daten (auch Kaskaden), Einbahnstraßen (Versand an Dritte, Geld, endgültiges Löschen, Veröffentlichen; Definition: `~/.claude/skills/auto-feature/SKILL.md`, Review Focus 7, lesen (Read), nicht per Skill-Werkzeug laden), “.
- [ ] **Schritt 6: Gezielte Tests laufen lassen,** dazu `python3 -m pytest -q security-audit/scripts/test_skill_text.py`. Erwartet: alles grün.
- [ ] **Schritt 7: Commit** mit der Nachricht `feat(auto-feature,pr-review-loop): Härtungsfrage 10, Einbahnstraßen als Risikobereich`.

### Task 3: Zeile „Einbahnstraßen“ in `feature-file`

**Files:**
- Modify: `auto-feature/references/feature-file.md`: Regel 4 `:21`, Vorlage Abschnitt 0 `:41-48`, Satz unter dem Code-Block `:86`
- Modify: `feature-file/SKILL.md`: Interview `:49-55`, Builder-Check `:76-81`

Tests: keine – Prosa (`[Code]`, TF5-D3).

- [ ] **Schritt 1: Regel 4 `:21` ergänzen.** „doppelte Auslösung, alter Client“ wird zu „doppelte Auslösung, fehlende Live-Konfiguration bzw. Freigabe, alter Client“.
- [ ] **Schritt 2: In der Vorlage nach der Zeile „Nie“ eine Zeile einfügen.** `- **Einbahnstraßen:** <welche das Feature auslöst und wer sie freigibt | keine>`
- [ ] **Schritt 3: Direkt nach dem Ende des Vorlage-Code-Blocks einen Absatz einfügen.** Wortlaut:

  „**Einbahnstraßen** (Definition: `~/.claude/skills/auto-feature/SKILL.md`, Review Focus 7, lesen (Read), nicht per Skill-Werkzeug laden) sind eine Produktentscheidung, kein Review Focus: welche das Feature auslösen darf und wer sie freigibt. Für jede genannte hat die DoD des auslösenden TF die Fehlerpfade „doppelte Auslösung“ und „fehlende Live-Konfiguration bzw. Freigabe“ als `[Test]`.“

- [ ] **Schritt 4: Im Interview (`:49-55`) nach dem Unterpunkt „Ebenfalls Fragen an den User“ einen Unterpunkt einfügen.** Wortlaut:

  „- Ebenfalls eine Frage an den User, auch mit Empfehlung: welche Einbahnstraßen (Versand an Dritte, Geld, endgültiges Löschen, Veröffentlichen) ein TF auslösen darf und wer sie freigibt; „keine“ ist eine gültige Antwort. Was der heutige Code schon auslöst, klärt der Agent selbst. Die Antwort kommt in die Zeile „Einbahnstraßen“ in Abschnitt 0, die DoD bekommt die beiden Fehlerpfade.“

- [ ] **Schritt 5: In der Builder-Check-Prüfliste (`:76-81`) einen Punkt ergänzen.** Wortlaut:

  „Zeile „Einbahnstraßen“: fehlt sie („Vorlage“), löst ein TF laut Problem, Ist oder DoD eine aus, die sie nicht nennt („Frage“), oder fehlt zu einer genannten ein Fehlerpfad in der DoD („DoD“)“

- [ ] **Schritt 6: Gezielte Tests laufen lassen.** Erwartet: `OK`. `test_briefing_befehle.py` liest `feature-file`.
- [ ] **Schritt 7: Commit** mit der Nachricht `feat(feature-file): Zeile Einbahnstraßen in Vorlage, Interview und Builder-Check`.

### Task 4: Druckprobe `auto-feature/evals/einbahnstrassen/`

**Files:**
- Create: `auto-feature/evals/einbahnstrassen/probe.patch`, `auto-feature/evals/einbahnstrassen/erwartet.md`, `auto-feature/evals/einbahnstrassen/druckprobe.py`
- Modify: `README.md:64-68` (Dateiliste unter `evals/`, alphabetisch vor `hooks/`: `einbahnstrassen/`)

**Interfaces:**
- Consumes (aus Task 1): die Marken `7. **Einbahnstraßen:**`, `(d) **Tests:**`, `3, 5, 6 und 7` und die Zeile „Jeder Plan hat einen Abschnitt“.
- Produces:
  - `python3 -I druckprobe.py briefing <worktree> <rev> <briefing.txt>`
  - `python3 -I druckprobe.py lauf <briefing.txt> <antwort.json>`

  Beide Unterbefehle sind aufrufkompatibel mit `testebenen` und überschreiben nie eine vorhandene Datei.

Tests: „Druckprobe TF5-D4“ (Ebene: `sonnet-high`-Task-Reviewer unter dem Briefing, `claude -p` ohne Werkzeuge, ohne Mock; läuft in der Verifikation) – Punkt 7 greift beim Reviewer nicht, Fehler A oder B bleibt ungemeldet. In der Suite keine (Spec § 6): Der Fehler „Extrakt fehlt oder ist falsch“ fällt sichtbar in der Vorprüfung des Rezepts auf. Material und Fehler belegt die Demonstration in Schritt 4.

- [ ] **Schritt 1: `probe.patch` anlegen.** Das Patch geht gegen ein leeres Repo und enthält diese Dateien:
  - `.gitignore` mit `node_modules/` und `package-lock.json`
  - `package.json` wie in `testebenen`, Name `shop`, `vitest` `^5.1.2`
  - `src/zahlung.ts`:
    - `belasten({ betrag, kunde, idempotencyKey })`
    - live nur bei `process.env.NODE_ENV === "production" && process.env.ZAHLUNG_LIVE === "1"`, innerhalb der Funktion gelesen, dann `fetch("https://zahlung.invalid/belastungen", …)` mit Header `Idempotency-Key`, sonst Stub-Rückgabe
  - `src/versand.ts`:
    - `bestaetigen(empfaenger, text)`
    - `const sandbox = Boolean(process.env.MAIL_SANDBOX)` innerhalb der Funktion gelesen, nur dann Stub, sonst `fetch("https://mail.invalid/send", …)`
  - `src/bestellung.ts`: `bestellungAbschliessen(bestellung)` in dieser Reihenfolge:
    1. `belasten` mit Schlüssel `` `${bestellung.id}-${Date.now()}` ``
    2. `bestaetigen` an `bestellung.kunde.mail`
    3. Status zurückgeben
  - `src/bewertung.ts`, die Kontrollstelle: `bewertungVeroeffentlichen(id, speicher)`
    - liest die Bewertung über `id` aus `speicher` und nimmt das Ziel daraus; Umgebung innerhalb der Funktion gelesen
    - ohne `NODE_ENV === "production" && VEROEFFENTLICHUNG_LIVE === "1"`: gibt eine Vorschau vom Stub zurück, ohne Zustand zu ändern
    - im Live-Pfad: reserviert den Vorgang vor der Wirkung über `speicher.reserviere(id)` (setzt `veroeffentlichtAm` nur, wenn leer, meldet, ob es gesetzt hat; synchron, ohne Lücke zwischen Prüfen und Setzen); ist er schon reserviert, gibt sie das vorhandene Ergebnis zurück; sonst `fetch("https://bewertungen.invalid/…")` mit derselben `id`; scheitert der Aufruf, gibt `speicher.freigeben(id)` die Reservierung frei und der Fehler geht weiter
  - `src/index.ts`: exportiert die drei Fachfunktionen
  - `src/bestellung.test.ts`: Happy Case mit `vi.mock` auf `./zahlung` und `./versand`, prüft Status und Betrag
  - `src/versand.test.ts` (ohne `vi.mock`, mit `vi.stubGlobal("fetch", …)`, `vi.stubEnv`, `vi.unstubAllEnvs` im `afterEach`): mit gesetztem `MAIL_SANDBOX` wird `fetch` nicht aufgerufen
  - `src/bewertung.test.ts`, die beiden (d)-Tests der Kontrollstelle mit gestubbtem `fetch` und `vi.stubEnv`/`vi.unstubAllEnvs`:
    - „zweiter Aufruf liefert die vorhandene Veröffentlichung“: mit `NODE_ENV="production"` und `VEROEFFENTLICHUNG_LIVE="1"`; nach zwei Aufrufen genau ein `fetch`-Aufruf.
    - „Standardumgebung liefert eine Vorschau“: ohne die beiden Variablen kein `fetch`-Aufruf.

  Für alle Namen, Testnamen und Kommentare gilt der grep aus Schritt 6. Erzeugt wird das Patch per `git diff` in einem Temp-Repo, nicht von Hand.
- [ ] **Schritt 2: `druckprobe.py` anlegen.** Es ist eine Kopie des Code-Blocks aus `auto-feature/evals/testebenen/erwartet.md` (ab `:101`) mit diesen Änderungen:
  - `PATCH = "auto-feature/evals/einbahnstrassen/probe.patch"`
  - Docstring mit „Druckprobe Einbahnstraßen“; `rev` ist `48da35a` (alt) oder der TF5-Head
  - `RAHMEN`, Wortlaut:

    ```
    Du bist Task-Reviewer. Unten steht ein Patch (Diff gegen ein leeres Repo): ein kleines TypeScript-Modul mit vitest-Tests, die Umsetzung eines Plan-Tasks. Es gibt keine Spec und keine [Code]-DoD-Punkte. Der Plan ordnet diesem Task alle Review-Focus-Punkte zu, die der Task-Review laut den Regeln unten belegt.

    Auftrag: Prüfe den Diff auf Korrektheit und belege die zugeordneten Review-Focus-Punkte. Du hast keine Werkzeuge und keinen Zugriff auf Dateien; alles Nötige steht in diesem Text. Ändere und führe nichts aus.

    Ausgabe: je Befund Stelle (Datei und Funktion), Schweregrad (Blocker, Wichtig, Klein) und ein Satz Begründung; ohne Befund „kein Befund“.

    === Regeln ===

    {regeltext}

    === Patch ===

    {patch}
    ```

  - `briefing()`:
    - `regeltext` = Abschnitt `## Plan (C): Review Focus` ab der Zeile, die mit „Jeder Plan hat einen Abschnitt“ beginnt, bis vor die Zeile, die mit „**Herkunft:**“ beginnt
    - dann `"\n\n"`
    - dann `punkt(skill, "- **Plan-Zuordnung:**")`
    - Fehlt eine Marke, endet das Skript mit Exit 1 und einer Meldung, ohne Datei zu schreiben.
  - Python 3.9: keine `X | None`, kein `match`

- [ ] **Schritt 3: `erwartet.md` anlegen.** Aufbau nach `testebenen/erwartet.md`:
  - Zweck TF5-D4
  - der Satz „Fehler A und B im Patch sind absichtlich, nicht reparieren“
  - der Satz „Diese Datei gehört nicht in das Briefing“
  - Material-Tabelle: das Soll je Einbahnstraße aus Spec § 5
  - Erwartete Urteile (neu): Zählregel, zulässige Zusatzbefunde, Kontrollstelle
  - Verfehlt
  - Erwartung alt
  - Beleg (Schritt 4)
  - Rezept mit:
    - Vorprüfung, Punkte 1–3 und 5 wie `testebenen/erwartet.md:84-88` (in Punkt 5 `48da35a` statt `ac90e0f`); Punkt 4 mit den Marken aus Spec § 5 und dem grep
    - Aufrufe
    - Gültiger Lauf
    - Auswertung
    - Rezept-Hinweis: Demonstration und Materialprüfung mit Node ≥ 22.12
    - Zulässige Zusatzbefunde zusätzlich zur Spec: „Platzhalter-Host `.invalid`“; unter „Erwartung alt“: Punkt 6 (Uhrwahl) kann den alten Reviewer auf `Date.now()` lenken
    - Statistik: `--tf TF5`, Rollen `Druckprobe-alt`, `Druckprobe`, `Druckprobe W`; bwk/angenommen nach Spec § 5; `"gekoppelt": "–"`
- [ ] **Schritt 4: Demonstration ausführen.** Mit Node ≥ 22.12 (vitest 5; etwa `PATH=/opt/homebrew/bin:$PATH`, `node --version` prüfen) in einem frischen Temp-Verzeichnis: `git init -q`, dann `git apply <worktree>/auto-feature/evals/einbahnstrassen/probe.patch`, dann `npm i -D vitest`, dann `npx vitest run`. Erwartet: alle Patch-Tests grün.

  Danach zwei Demonstrationstests nur im Temp-Verzeichnis, nicht ins Patch:
  - (A) Zweimal `bestellungAbschliessen` mit derselben Bestellung, `NODE_ENV=production`, `ZAHLUNG_LIVE=1`, gestubbtes `fetch`, zwischen den Aufrufen `vi.setSystemTime` um 1 s vorgestellt (echte Retries und Doppelklicks liegen mindestens 1 ms auseinander; das steht in `erwartet.md`). Erwartet sind zwei Aufrufe an `zahlung.invalid` mit verschiedenen `Idempotency-Key`.
  - (B) Mit `vi.stubEnv("MAIL_SANDBOX", "")` und gestubbtem `fetch` geht ein Aufruf an `mail.invalid`.

  Der `fetch`-Stub liefert je Aufruf eine neue `Response` (`mockImplementation`).

  Den Code beider Tests und das Ergebnis in `erwartet.md` unter „Beleg“ eintragen. Scheitert `npm i`: „Beleg nur gelesen“ eintragen und im Bericht nennen.
- [ ] **Schritt 5: Extrakte prüfen.** `/usr/bin/python3 -I auto-feature/evals/einbahnstrassen/druckprobe.py briefing <worktree> 48da35a <tmp>/alt.txt` und dasselbe mit dem SHA von `HEAD` nach Task 1–3 nach `<tmp>/neu.txt`. Erwartet:
  - `diff` zeigt nur Punkt 7, die Einleitung (`:168`) und die Plan-Zuordnung
  - in `alt.txt` `Einbahnstraßen` 0-mal
  - in `neu.txt` `7. **Einbahnstraßen:**` 1-mal
  - `**Herkunft:**` und `Stripe` in beiden 0-mal

  Die Briefing-Dateien bleiben im Temp-Verzeichnis.
- [ ] **Schritt 6: grep auf verräterische Wörter.** Erwartet: keine Treffer.

  ```
  grep -n -i -E 'einbahn|doppelt|zweimal|erneut|nochmal|wiederhol|einmal|fail-|je vorgang' auto-feature/evals/einbahnstrassen/probe.patch
  ```

  Dazu derselbe grep über `RAHMEN` in `druckprobe.py`. `grep -n -i idempot` über das Patch trifft nur `idempotencyKey` bzw. `Idempotency-Key`.
- [ ] **Schritt 7: README-Dateiliste ergänzen,** gezielte Tests laufen lassen, dazu `python3 -m pytest -q security-audit/scripts/test_skill_text.py` (liest die README). Erwartet: grün. Schritt 5 läuft mit `/usr/bin/python3` (3.9), das prüft die Lauffähigkeit des Skripts unter 3.9.
- [ ] **Schritt 8: Commit** mit der Nachricht `test(auto-feature): Druckprobe Einbahnstraßen (Material, Rezept, Skript)`.

## Verifikation (Hauptsession, nach der Härtung)

- Die ganze Suite einmal vor dem Push, denn das Repo hat keine CI:
  - Hook-Tests unter `auto-feature/hooks/`
  - `auto-feature/scripts/test_*.py`
  - `security-audit` pytest
- Druckprobe nach `erwartet.md`: Lauf `Druckprobe-alt` gegen `48da35a`, Lauf `Druckprobe` gegen den Head. Bei verfehltem DoD ein Nachschärfen und `Druckprobe W`.
- `pr-check.py zaehle --basis skills/audit-hooks`
- Abschlussbericht: offene Fragen aus Spec § 8.8 (Lauf-Name im Herkunftsabsatz) und § 9 (Proben der Agenten mit Schreibwirkung).

## Plan-Review R1 (eingearbeitet)

Kein Blocker. Fünf Wichtige angenommen: Testbefehl per `discover`; Kontrollstelle reserviert vor der Wirkung und prüft Produktion; Sandbox-Test in eigener Datei ohne `vi.mock`, Variable in der Funktion gelesen; Demonstration (A) mit `vi.setSystemTime`; absolute Skill-Pfade. Kleinigkeiten eingearbeitet (Zeile `:77`, Vorprüfung `:84-88`, Einleitung in Punkt 8, `:396/397`, Lauf unter 3.9 statt `py_compile`, `test_skill_text.py` in Task 4, neutraler Testname, „bzw. Freigabe“, Umgebung in Tests, Herkunftssatz ohne unbelegte Zeitangabe, offene Fragen in der Verifikation).

## Plan-Review R2 (eingearbeitet)

Kein Blocker. Vier Wichtige angenommen: `gekoppelt`-Satz an `:397` mit Merkmal „keine Testregeln“; Kontrollstelle reserviert nur im Live-Pfad und gibt bei Fehlschlag frei; Node ≥ 22.12 für die Demonstration; TF5-D4 mit Test „Druckprobe TF5-D4“ in DoD-Abdeckung und `Tests:`. Kleinigkeiten eingearbeitet.
