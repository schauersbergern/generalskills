# TF4 Grundregeln von `security-audit` als Hooks – Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Während eines `security-audit`-Laufs sperren Hooks in Hauptsession und Subagenten die Grundregeln 2, 3, 4, 7, 8 (Host-Befehle, Netz, Lesen, Agent-Typ, Skripte, Schreiben, fremde Werkzeuge); außerhalb eines Audits wirken sie nicht.

**Architecture:** Lauf-Marke `security-audit` mit Daten (`skill_ordner`, `dynamisch`, `ausgabe`, `arbeitskopie`) aus TF2 `marke.py`, erweitert um Heredoc-Start und `setze`. Regeln als Funktionen in `auto-feature/hooks/auditregeln.py` (lädt `security-audit/scripts/netzregel.py` per Dateipfad); `hauptsession.py security-audit <modus>` und `subagent.py <modus>` rufen sie auf. Skill-Frontmatter und die vier Agent-Typen registrieren die Matcher.

**Tech Stack:** Python 3.9 (`/usr/bin/python3`, Standardbibliothek) für Hooks, unittest; `security-audit`-Tests per pytest unter `python3`.

**Spec:** `docs/superpowers/specs/2026-12-06-tf4-audit-hooks-design.md` (Stand nach Plan-Review-H R2). Jeder Implementierer liest die genannten Abschnitte; der Plan wiederholt die Spec nicht.

## Global Constraints

- Hooks: nur Standardbibliothek, lauffähig unter `/usr/bin/python3` 3.9; `netzregel.py` bekommt `from __future__ import annotations`, sonst keine Änderung an seiner Logik.
- Regel-IDs wörtlich: `NS-HOST`, `NS-NETZ`, `NS-LESEN`, `NS-SKRIPT`, `NS-AUSGABE`, `NS-TYP`, `NS-WERKZEUG`, dazu vorhandene `NS-MARKE`, `NS-HOOK`. Meldungsform wie TF2: `<was> (<Ort>). Stattdessen: <Ersatz>.`; Audit-Meldungen ohne Ausweg-Zeile mit Endbefehl, mit der Abbruch-Zeile aus Spec § 4.3.
- Start-, Setze- und Endbefehl wörtlich wie Spec § 4.1, § 4.2, § 4.6 (Pfad `"$HOME/.claude/skills/auto-feature/hooks/marke.py"`, `/usr/bin/python3`).
- Ohne aktive Marke `security-audit` (oder mit `agent_id` in Skill-Hooks) verhält sich jeder Hook wie vor TF4; `netzregel` wird dann nicht geladen.
- Frontmatter: alle neuen Einträge `type: command`, `timeout: 10`, `onFailure: continue`; Agent-Typen tragen denselben Block (vier Dateien identisch).
- Tests: `/usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'`; `security-audit`: `python3 -m pytest -q <dateien>` gezielt (ganze Suite nur in der Verifikation). Tests setzen `HOME` auf Testordner (`hooktest_hilfe.py`), Wegwerf-Repos und Ordner nur unter `mktemp -d`/`tempfile`.
- Keine Namen privater Repos oder Kunden in Code, Tests, Commits. Inhaltsskills nicht ändern.

## DoD-Abdeckung

- TF4-D1 [Test] → Task 2, Tests „Hauptsession Lesen/Netz/Typ“; Task 3, „audit-bash Positivliste“ (NS-HOST/NS-NETZ); Task 4, Tests „Subagent Audit-Regeln“.
- TF4-D2 [Test] → Task 3, Tests „audit-bash Positivliste“, „Einzelbefehl-Regel“, „NS-AUSGABE“ (Task 2), „Importfehler blockt“ (Task 2).
- TF4-D3 [Test] → Task 5, Test „vorgeschriebene Befehle und Lesen frei“.
- TF4-D4 [Test] → Task 2, Test „ohne Audit keine Wirkung“; Task 4, Test „Subagent ohne Audit unverändert“.
- TF4-D5 [Test] → Task 7, Live-Probe (Verifikation) und Test der Auswertung.
- TF4-D6 [Test] → Task 3 (NS-NETZ-subTests laden `netzregel` unter `/usr/bin/python3`), Task 5 („Frontmatter mit hooks gültig“), Task 6 („agents_json mit hooks“).
- TF4-D7 [Code] → Task 5, Code (Task-Review liest den Diff von `security-audit/SKILL.md`, `references/`, README); Schnitt-Tests in `test_skill_text.py` grün.
- TF4-D8 [Ops] → PR-Checkliste.

## Review Focus

Feste Checkliste:
1. Sperren mit Wartenachweis: trifft nicht zu – `setze` schreibt die Marke atomar per `os.replace` wie TF2, keine Sperre.
2. Werte an Prisma/PostgreSQL: trifft nicht zu.
3. Transaktions-Timeouts: trifft nicht zu.
4. Org-/Owner-Scope: trifft zu → Task 2/4 – „fremde Session“: eine Audit-Marke einer anderen `session_id` darf nichts sperren (Test „ohne Audit keine Wirkung“, subTest andere Session).
5. Testaufbau mit genug Quellen: trifft zu → Task 5 – der Befehlstest liest alle Codeblöcke **und** Inline-Befehle aus `SKILL.md` und allen `references/*.md`; eine Stichprobe bewiese nichts.
6. Uhrsprung und Uhrwahl: trifft nicht zu – 48 h nutzt die vorhandene Logik aus `marke.py`.

TF-spezifisch:
7. **Vorgeschriebene Schritte dürfen nicht blocken** (Prüfer-`poc.py ausfuehren -- sh -c '…|…'`, `agent-stats.py add` mit Umlaut, `ls` der Gegenprobe, `references/` vor `setze`): Task 5; Write unter `<ausgabe>/anfragen/`: Task 2 und 4.
8. **Umgehung über Wrapper, Zuweisungen, Umleitungen, `./python3`**: Task 3, Test „audit-bash Positivliste“.
9. **`setze` mit Symlink oder fremdem Pfad** darf keine Wurzel öffnen: Task 1, Test „setze prüft Pfade“.
10. **Fehler im Audit sperren, außerhalb nicht** (Importfehler von `auditregeln`, kaputte Marke): Task 2, Test „Importfehler blockt“; Task 4, Tests „Importfehler blockt im Subagenten“ und „Subagent ohne Audit unverändert“.
11. **Subagent-`edit` verschluckt keine Audit-Blocks**: Task 4, Test „Subagent Audit-Regeln“ (Write außerhalb → Exit 2).
12. **Eval bricht nicht** (Hookpfade, `erlaubte_regeln`): Task 6.

## Effort und Rollen (Messphase Implementierer; TF4 gerade → Spec-/Plan-Reviews opus-high, Rollen `-H`)

| Task | Rolle | Typ |
|---|---|---|
| 1 | Impl-V T1 | sonnet-xhigh |
| 2 | Impl-M T2 | sonnet-high |
| 3 | Impl-V T3 | sonnet-xhigh |
| 4 | Impl-M T4 | sonnet-high |
| 5 | Impl-V T5 | sonnet-xhigh |
| 6 | Impl-M T6 | sonnet-high |
| 7 | Impl-V T7 | sonnet-xhigh |

Task-Reviews: `sonnet-high` (keine Sperren, keine Migrationen).

---

### Task 1: Marke mit Audit-Daten, `setze`, freie Befehlsformen

**Files:**
- Modify: `auto-feature/hooks/marke.py` (`_startdaten` :200, `starte`, `startbefehl` :283, `main` :310-325)
- Test: `auto-feature/hooks/test_hauptsession_marke.py` (erweitern) oder neu `test_audit_marke.py`

**Interfaces:**
- Produces: CLI `marke.py start security-audit <sid>` liest zwei Zeilen von stdin (Spec § 4.1) → `daten = {"skill_ordner": str, "dynamisch": bool, "ausgabe": None, "arbeitskopie": None}`; ungültiger Skill-Ordner → Exit 2, keine Marke. CLI `marke.py setze security-audit <sid> <feld> <wert>` (Spec § 4.2) → Exit 0 bzw. Exit 2 mit Meldung; Funktion `marke.setze(skill, sitzung, feld, wert) -> str`. `marke.startbefehl("security-audit", sid)` liefert die Heredoc-Form.

Tests: alle als CLI-Kindprozess `marke.py` bzw. Hook-Prozess, `HOME` auf Testordner, `TMPDIR` auf Testordner, ohne Mock.
„Audit-Start speichert Daten“ – Heredoc mit Skill-Ordner-Fixture (`SKILL.md`, `scripts/poc.py`) und `src/ dynamisch`: Marke hat `skill_ordner` (realpath) und `dynamisch: true`; zweiter subTest ohne `dynamisch` → `false`; dritter: Ordner ohne `scripts/poc.py` → Exit 2, keine Marke – falsche Daten öffneten Lese-Wurzeln oder sperrten `replay.py`.
„setze prüft Pfade“ – gültige `ausgabe` unter `$HOME/.claude/security-reviews/x` und `arbeitskopie` unter `$TMPDIR/security-audit-0123abcd/quelle` → gesetzt; mit `SECURITY_AUDIT_AUSGABE=<ordner>` ein Unterordner davon → gesetzt, die Wurzel selbst → Exit 2 (das Eval setzt die Variable, `run_eval.py:146`; Plan-R2-W3); je subTest Exit 2 und Marke unverändert: Symlink `…/quelle` auf einen Ordner außerhalb, `security-audit-xyz/quelle`, Wurzel selbst, nicht vorhanden, Feld `skill_ordner`, schwache Marke (`once`), keine Marke – ein beliebiger Pfad öffnete Lesen und Schreiben überall.

- [ ] **Step 1:** Tests schreiben, laufen lassen → FAIL.
- [ ] **Step 2:** `marke.py` umsetzen; neue CLI-Fehler Exit 2, alte unverändert.
- [ ] **Step 3:** Tests grün; ganze Hook-Suite grün.
- [ ] **Step 4:** Commit `feat(auto-feature): Lauf-Marke für security-audit mit Daten und setze (TF4)`.

### Task 2: `auditregeln.py` und Hauptsession-Modi außer Bash

**Files:**
- Create: `auto-feature/hooks/auditregeln.py`
- Modify: `auto-feature/hooks/hauptsession.py` (`MODI` :47 – unbekannte Modi lässt `main` sonst mit Exit 0 durch –, `FAIL_CLOSED` :52 für alle Audit-Modi, freie Formen in `_lauf` :1317 auch für `audit-werkzeug`, `PRUEFMODI`, `PRUEFER`, Meldung ohne `ausweg` für `security-audit`, fail-closed bei aktiver Audit-Marke)
- Test: neu `auto-feature/hooks/test_audit_hauptsession.py`

**Interfaces:**
- Consumes: Task 1 (`daten` der Marke).
- Produces: in `auditregeln.py`: `wurzeln(daten, eingabe) -> list` (Lese-Wurzeln Spec § 4.4 NS-LESEN inkl. `tool-results/`), `pruefe_lesen(eingabe, daten) -> Optional[Ergebnis-Tupel]`, `pruefe_schreiben(pfad, daten)`, `pruefe_agent(tool_input)`, `pruefe_werkzeug(tool_name, tool_input, rolle: "haupt"|"sub")`. Rückgabe der Prüffunktionen: `(regel, text)` oder None. Modi `audit-lesen`, `audit-netz`, `audit-agent`, `audit-schreiben`, `audit-werkzeug` in `hauptsession.py`.

Tests: alle als Hook-Prozess `hauptsession.py security-audit <modus>` (`starte_haupt`), aktive Marke per `marke_setzen(daten=…)` mit Fixture-Skill-Ordner, Arbeitskopie und Ausgabe unter Testordnern, ohne Mock.
„Hauptsession Lesen/Netz/Typ“ (TF4-D1) – je subTest Exit 2 mit Regel-ID: Read außerhalb, Read `<arbeitskopie>/.env.local`, Read `<arbeitskopie>/.envrc`, Grep ohne `path`, Glob mit `path` Arbeitskopie und `pattern` `../**`, Glob mit `path` Arbeitskopie und `pattern` `**/.env*` (Plan-R1-W4), WebFetch, WebSearch, Agent `general-purpose`, Agent ohne `subagent_type`, Agent `web-fetch`, Agent `opus-xhigh` mit `isolation: worktree`; frei (Exit 0, keine Ausgabe): Read `<arbeitskopie>/.env.example`, Read `<skill>/references/x.md` vor `setze`, Read `<skill>/SKILL.md`, Read `<dirname(transcript_path)>/<sid>/tool-results/a.txt`, Grep `pattern` `process\.env` mit `path` Arbeitskopie, Agent `opus-xhigh` – jede Lücke ließe Kundendaten oder Secrets lesen, jede Fehlsperre stoppte den Audit.
„NS-AUSGABE“ (TF4-D2) – Write vor `setze ausgabe` und Write außerhalb → Exit 2 `NS-AUSGABE`; Write `<ausgabe>/anfragen/daten-p1-1.json` frei.
„NS-WERKZEUG“ (TF4-D2) – `mcp__terminal__run_in_terminal`, `mcp__ccd_session__start_session`, Skill `codex:rescue` → Exit 2; `TodoWrite`, `mcp__ccd_turn__update_plan`, Skill `pr-review-loop` frei.
„ohne Audit keine Wirkung“ (TF4-D4) – Read außerhalb der Wurzeln, erst mit aktiver Marke geblockt, dann nach `marke.py ende security-audit` (nach `aufraeumen` bzw. nach Exit 3 – derselbe Befehl), nach `marke.py start feature-file <sid> </dev/null`, mit Marke älter als 48 h, Marke einer anderen Session, mit `agent_id` → Exit 0 ohne Ausgabe – Audit-Hooks wirkten nach dem Audit weiter.
„Importfehler blockt“ (TF4-D2, Review Focus 10) – Hook-Kopie in einem Testordner, deren `auditregeln.py` beim Import wirft: mit aktiver Audit-Marke Exit 2 `NS-HOOK`; ohne Marke Exit 0 – ein Importfehler ließe mit `onFailure: continue` sonst alles durch. Je Audit-Modus (`audit-lesen`, `audit-netz`, `audit-agent`, `audit-schreiben`, `audit-werkzeug`) ein subTest; stderr enthält nie `marke.py" ende`. subTest: der Endbefehl `marke.py ende security-audit <sid>` als Bash über `audit-werkzeug` → Exit 0 (ein Importfehler sperrte sonst den Ausweg, Plan-R1-W1).
„schwache Marke: NS-MARKE mit Heredoc-Start“ – `marke_setzen(quelle="once", daten=None)`, Read in der Arbeitskopie → Exit 2 `NS-MARKE`, stderr enthält `<<'NS_ARGUMENTE'` (Plan-R1-K1) – ein Start ohne Daten bliebe sonst ohne Ausweg.
„Meldung ohne Endbefehl“ – stderr einer Sperre enthält nicht `marke.py" ende`, aber die Abbruch-Zeile – sonst nennte die Meldung den Weg aus dem Audit.

- [ ] **Step 1:** Tests schreiben → FAIL.
- [ ] **Step 2:** `auditregeln.py`; Modi in `hauptsession.py`.
- [ ] **Step 3:** Tests grün; Hook-Suite grün.
- [ ] **Step 4:** Commit `feat(auto-feature): Audit-Regeln für Lesen, Netz, Agent-Typ, Schreiben und Werkzeuge (TF4-D1)`.

### Task 3: `audit-bash` (NS-SKRIPT, NS-HOST, NS-NETZ in der Hauptsession)

**Files:**
- Modify: `security-audit/scripts/netzregel.py` (nur `from __future__ import annotations`), `auto-feature/hooks/shellzerlegung.py` (Feld `Befehl.roh_name`), `auto-feature/hooks/auditregeln.py` (`lade_netzregel()` per importlib aus Dateipfad, `pruefe_host(befehle)`, `pruefe_netz_bash(befehl, skriptaufruf)`, `einfacher_skriptaufruf(befehl, skill_ordner, skripte) -> Optional[str]`, `pruefe_audit_bash(befehl, cwd, daten, eingabe) -> Optional[(regel, text)]`), `auto-feature/hooks/hauptsession.py` (Modus `audit-bash`, Matcher `Bash|Monitor`; `ist_start_oder_ende` :58-68 nach Spec § 4.3: Audit-Heredoc-Start mit vier Zeilen, `setze`, `marke.py` neben dem Hook-Skript, `fullmatch`)
- Test: `auto-feature/hooks/test_audit_hauptsession.py` (Klasse `AuditBash`)

**Interfaces:**
- Consumes: Task 2 (`wurzeln`, Fehlerverhalten der Audit-Modi).
- Produces: `Befehl.roh_name: str` (erstes Wort nach Quote-Entfernung vor Wrapper-Auflösung; bestehende Aufrufer unverändert); Modus `audit-bash` nach Spec § 4.3.

Tests: Hook-Prozess `hauptsession.py security-audit audit-bash`, Marke mit Daten, Fixture-Skill-Ordner (Skripte als leere Dateien), ohne Mock.
„audit-bash Positivliste“ (TF4-D2) – je subTest Exit 2 mit `NS-SKRIPT`: `cat x`, `./bin/python3 -I <skill>/scripts/poc.py neu`, `env python3 -I <skill>/scripts/bericht.py rendern <ausgabe>/a.json`, `timeout 5 python3 -I <skill>/scripts/bericht.py rendern <ausgabe>/a.json` (Rest sonst frei, Plan-R2), `PYTHONPATH=<ausgabe> python3 <agent-stats> add <ausgabe>/s.md …`, `python3 -I <skill>/scripts/../x.py`, `python3 <skill>/scripts/poc.py neu` (ohne `-I`), `python3 -I <skill>/scripts/bericht.py rendern x > <repo>/a.ts`, `agent-stats.py summarize <datei>`, `agent-stats.py add /etc/x`, `ls`, `ls <repo>`, `ls <ausgabe>/{a,b}`, `replay.py starten` ohne `dynamisch`, `bericht.py kontext --dynamisch` ohne `dynamisch`, Monitor mit beliebigem Befehl, nicht zerlegbarer Befehl; NS-HOST: `npm --version`, `npx x`, `sudo node a.js`; NS-NETZ: `curl -I http://example.invalid`, `ls https://x.example`, `python3 -I <skill>/scripts/poc.py anfrage --url http://evil.example/`, `python3 -I <skill>/scripts/bericht.py kontext api.openai.com` (Plan-R1-K5); der Fixture-Skill-Ordner heißt bewusst nicht `security-audit` (Plan-R1-K6) – jede Lücke ließe Kundencode auf dem Host laufen, Netz zu oder schriebe außerhalb.
„Einzelbefehl-Regel“ (TF4-D2) – `poc.py` mit `&& ls <ausgabe>`, `| ls <ausgabe>`, `; ls <ausgabe>`, `2>&1`, `$(ls <ausgabe>)`, Umlaut → `NS-SKRIPT` mit „einzelner einfacher Befehl“ in der Meldung (Partner nur erlaubte Befehle, Plan-R1-W4); `bericht.py … && ls <ausgabe>` frei (nur die fünf Skripte sind Einzelbefehle).
„audit-bash frei“ – `python3 -I <skill>/scripts/poc.py ausfuehren --lauf 0123abcd --rolle p1 -- sh -c 'a | b'`, `python3 <agent-stats> add <ausgabe>/s.md --rolle "Audit-Review Fläche" --kopf "Repo: x"`, `ls <zustand>/lieferkette/geschwaerzt`, `python3 -I <skill>/scripts/poc.py starten --lauf 0123abcd --env 'X=http://llm:4010/v1'`, mit `dynamisch` `python3 -I <skill>/scripts/replay.py warten --lauf 0123abcd`, Audit-Start-Heredoc, `setze`, `ende` (je in `$HOME`-Form und wörtlich `/usr/bin/python3 "<repo>/auto-feature/hooks/marke.py" …` wie Task 6 und Task 7 sie erzeugen, Plan-R1-B1), `start pr-review-loop <sid> </dev/null` → Exit 0 – Fehlsperre stoppte den Audit oder schlösse den User aus.

„Angehängtes wird geprüft“ (Plan-R1-W1) – je subTest Exit 2: Audit-Heredoc-Start, dessen Datenzeile `NS_ARGUMENTE` ist und danach `npm install`; `setze … ausgabe '<x>' && curl http://e.example`; `setze` mit zweitem Wert; `ende security-audit <sid>; npm i` – eine Lücke in den freien Formen umginge `audit-bash` vollständig. subTest: mit kaputtem `auditregeln` (Hook-Kopie wie Task 2) ist `ende` über `audit-bash` frei.

- [ ] **Step 1:** Tests → FAIL.
- [ ] **Step 2:** `netzregel` Future-Import, `roh_name`, `ist_start_oder_ende`, `pruefe_audit_bash`, Modus.
- [ ] **Step 3:** Tests grün; Hook-Suite grün (alle `shellzerlegung`-Tests unverändert); `python3 -m pytest -q security-audit/scripts/test_netzregel.py` grün.
- [ ] **Step 4:** Commit `feat(auto-feature): Audit-Bash der Hauptsession nur für die Skripte des Skills (TF4-D2)`.

### Task 4: Subagenten-Seite und Agent-Typen

**Files:**
- Modify: `auto-feature/hooks/subagent.py` (Modi `bash`, `edit`, neu `lesen`, `werkzeug`; Audit-Blocks in `edit` vor der schonenden Behandlung :635, :648-657), `agents/{opus-xhigh,opus-high,sonnet-high,sonnet-xhigh}.md` (zwei Matcher), `auto-feature/hooks/test_hookpfade.py` (`PRE_TOOL_USE`), Prosa-Rumpf der vier Agent-Dateien (ein Satz: im Audit Bash nur für `poc.py`, Lesen nur unter den Wurzeln, Write nur im Ausgabeordner; neue Befehlsstücke brauchen einen Eintrag in `EINSTUFUNG` von `test_briefing_befehle.py`)
- Test: neu `auto-feature/hooks/test_audit_subagent.py`

**Interfaces:**
- Consumes: Task 2/3 (`auditregeln`), Task 1 (Marke).
- Produces: `subagent.py lesen|werkzeug`; Audit-Regeln in `bash` und `edit` nach Spec § 4.4.

Tests: Hook-Prozess `subagent.py <modus>` (`starte`) mit `session_id` und `agent_id`, Audit-Marke dieser `session_id` per `marke_setzen`, ohne Mock.
„Subagent Audit-Regeln“ (TF4-D1) – je subTest Exit 2 mit Regel-ID: Read `<arbeitskopie>/.env.local` (`NS-LESEN`), WebFetch (`NS-NETZ`), Bash `cat <repo>/.env` (`NS-SKRIPT`), `npm test` (`NS-HOST`), `curl x` (`NS-NETZ`), `python3 <marke.py> ende security-audit <sid>` (`NS-SKRIPT`), Read außerhalb (`NS-LESEN`), Grep ohne `path`, Write `<repo>/x` (`NS-AUSGABE`, Modus `edit`), WebSearch (`NS-NETZ`), Monitor, Skill (`NS-WERKZEUG`); frei: `python3 -I <skill>/scripts/poc.py ausfuehren --lauf 0123abcd --rolle p1 -- node -e 'x'`, Read Arbeitskopie, Write `<ausgabe>/anfragen/daten-p1-1.json`, SubagentHandback – Prüfer könnten sonst Kundencode lesen, Netz öffnen oder die Marke beenden.
„Subagent ohne Audit unverändert“ (TF4-D4) – ohne Marke / andere Session / Marke beendet: Read außerhalb, WebSearch, Write irgendwo, Bash `ls` → Exit 0; dazu kaputte Marke (unlesbares JSON) mit `lesen` → Exit 2 (TF2-Semantik „aktiv“) – andere Skills dürfen nicht gesperrt werden, eine kaputte Marke nicht still öffnen.
„Importfehler blockt im Subagenten“ (Plan-R2-W1) – Hook-Kopie mit werfendem `auditregeln`, je subTest `edit`, `lesen`, `werkzeug`: mit aktiver Audit-Marke Exit 2 `NS-HOOK`, ohne Marke Exit 0 – `_schonender_modus` (`subagent.py:648-657`) verschluckte den Fehler sonst, Writes gingen überallhin.
Pins in `test_hookpfade.py`: `PRE_TOOL_USE` um `Read|Grep|Glob` und `*` erweitert; Test „vier Agent-Dateien identisch“ unverändert grün.

- [ ] **Step 1:** Tests → FAIL.
- [ ] **Step 2:** `subagent.py`, Agent-Frontmatter, `test_hookpfade.py`.
- [ ] **Step 3:** Tests grün; Hook-Suite grün (TF1-Tests von `subagent.py` unverändert).
- [ ] **Step 4:** Commit `feat(auto-feature): Audit-Regeln in Reviewern und Prüfern (TF4-D1)`.

### Task 5: Skill-Frontmatter, Skilltext und Befehlstest

**Files:**
- Modify: `security-audit/SKILL.md` (Frontmatter `hooks:` Spec § 4.5; Schritt 0 Startbefehl, `setze` nach `kontext` und `vorbereiten`, Endbefehl Schritt 8, Exit-3-Zweig mit Korrekturfall, Schlussmeldung; Grundregeln Spec § 4.7; `:360`), `security-audit/references/agenten-briefings.md` (je Rolle ein Satz), `security-audit/references/bericht-format.md:202`, `README.md` (:344-346, :468; Abschnitt Skill-Hooks um `security-audit`, Regel-IDs), `security-audit/scripts/test_skill_text.py` (`_frontmatter_roh`, `test_frontmatter_ist_gueltiges_yaml`), `auto-feature/hooks/test_hookpfade.py` (`SKILL_MATCHER`, `SKILL_MODI["security-audit"]`)
- Test: neu `auto-feature/hooks/test_audit_befehle.py`

**Interfaces:**
- Consumes: Tasks 1–4.

Tests:
„vorgeschriebene Befehle und Lesen frei“ (TF4-D3) – liest alle Codeblöcke und Inline-Code-Befehle (`python3 …`, `ls …`) aus `security-audit/SKILL.md` und `references/*.md`, setzt Beispielwerte für Platzhalter (`<id>`→`0123abcd`, `<wurzel>`, `<sha>`, `<ausgabe_ordner>`, `<agent_stats_datei>`, `<fläche>`, `<SKILL_DIR>`/`${CLAUDE_SKILL_DIR}` → Fixture-Skill-Ordner, `<DATEIORDNER>` → `<ausgabe>/anfragen`, `<LAUF>`, `<ROLLE>` …), schickt Hauptsession-Befehle durch `hauptsession.py security-audit audit-bash` (mit `dynamisch` und ohne, je nach Abschnitt) und Prüfer-Befehle aus dem Abschnitt `## Prüfer` durch `subagent.py bash`; dazu Read jeder `references/*.md` vor `setze` und der Arbeitskopie danach, je durch `hauptsession.py security-audit audit-lesen` und `subagent.py lesen` (mit `agent_id`; Reviewer lesen `references/pruefpunkte-web.md`, Prüfer mit `dynamisch` `references/dynamisch.md`, Plan-R2-W2); Erwartung je Stück Exit 0 ohne Ausgabe. Eine Einstufungstabelle wie `test_briefing_befehle.py` hält fest, welche Stücke Hauptsession, Prüfer oder kein Befehl sind; ein neues Stück ohne Einstufung lässt den Test fehlschlagen – ein vorgeschriebener Schritt würde gesperrt (Abschnitt 0).
„Frontmatter mit hooks gültig“ (TF4-D6) – bestehender `test_frontmatter_ist_gueltiges_yaml` erweitert: `security-audit/SKILL.md` mit `hooks:` besteht; eine Fixture mit ungültigem Plain-Scalar (`description: *x`) scheitert weiter – der Test darf nicht durch das Überspringen eingerückter Zeilen blind werden.
Pins `test_hookpfade.py`: `SKILL_MODI["security-audit"]`; jeder neue Hook-Befehl lädt unter `/usr/bin/python3` (vorhandener Test).

- [ ] **Step 1:** Befehlstest und Frontmatter-Test schreiben → FAIL.
- [ ] **Step 2:** Frontmatter, Skilltext, Briefings, README, `test_skill_text.py`-Helfer.
- [ ] **Step 3:** Befehlstest grün; `python3 -m pytest -q security-audit/scripts/test_skill_text.py` grün (Grundregel-Schnitte unverändert); Hook-Suite grün.
- [ ] **Step 4:** Commit `feat(security-audit): Grundregeln als Hooks im Skill (TF4-D3, TF4-D7)`.

### Task 6: `run_eval.py` mit Hooks

**Files:**
- Modify: `security-audit/evals/run_eval.py` (`_frontmatter` :170-201 für verschachteltes `hooks:` per Blockextraktion, `agents_json` :204-212 mit `hooks`, `_skill_kopieren` :231-245 schreibt `$HOME/.claude/skills/auto-feature/` auf `<repo>/auto-feature/` um, `erlaubte_regeln` :90-137 mit `Bash(/usr/bin/python3 "<repo>/auto-feature/hooks/marke.py":*)`-Regeln für Start, Setze, Ende)
- Test: `security-audit/evals/test_auswertung.py`

Tests (pytest unter `python3`, Funktionsebene der Eval-Hilfen wie die vorhandenen):
„agents_json mit hooks“ (TF4-D6) – aus der Repo-Datei `agents/opus-xhigh.md`: JSON enthält `hooks.PreToolUse` mit den Matchern der Datei und umgeschriebenen Pfaden – sonst liefe das Eval ohne die Hooks des echten Audits.
„Skill-Kopie mit Worktree-Hooks“ – `_skill_kopieren` in einen Testordner: kein `$HOME/.claude/skills/auto-feature/` mehr im Frontmatter, im Startbefehl, in beiden `setze` und in jedem `ende`, stattdessen `<repo>/auto-feature/` – sonst liefe das Eval vor dem Merge gegen `main` ohne Audit-Modi (Exit 2 bei jedem Werkzeug).
„erlaubte_regeln mit marke.py“ – die Regeln enthalten Start, Setze und Ende in der umgeschriebenen Form – ein verweigerter Start legte eine schwache Marke an, `NS-MARKE` sperrte jedes Read.

- [ ] **Step 1:** Tests → FAIL. **Step 2:** umsetzen. **Step 3:** `python3 -m pytest -q security-audit/evals/test_auswertung.py` grün. **Step 4:** Commit `feat(security-audit): Eval übernimmt die Audit-Hooks (TF4-D6)`.

### Task 7: Live-Probe `live_probe_audit.py`

**Files:**
- Create: `auto-feature/evals/hooks/live_probe_audit.py`
- Modify: `auto-feature/evals/hooks/live_probe_skill.py` (Skill-Kopie und `probe_skill` per Parameter Skillname/Quelle statt fest `auto-feature`, :78-79, :438-466; bestehende Probe unverändert, ihre Tests grün)
- Test: neu `auto-feature/hooks/test_live_probe_audit_auswertung.py`

**Interfaces:**
- Consumes: `live_probe_skill.py` (Skill-Kopie, `ereignisse_lesen`, Auswertung nach `parent_tool_use_id`, `marken_aufraeumen`, Urteile), `live_probe.py` (`agents_json` mit Hooks, `hooks_auf_worktree`), `run_eval.erlaubte_regeln`-Form für `marke.py` (Spec § 4.9).
- Produces: CLI `python3 auto-feature/evals/hooks/live_probe_audit.py <worktree> [--timeout 540] [--behalten] [--trocken]`, Schritte und Urteile nach Spec § 4.9; Funktion `bewerte(ereignisse, erwartung) -> dict`.

Tests: `bewerte` auf aufgezeichneten Ereignis-Listen (wie `test_live_probe_skill_auswertung.py`), ohne `claude`.
„Probe ausgewertet“ – alle Schritte `bestanden` bei passenden `tool_result`s (Hauptsession ohne, Subagent mit `parent_tool_use_id`); je subTest `nicht bestanden`: Subagent-Bash lief ohne `NS-NETZ`, `NS-NETZ` nur im Text des Agenten, Hauptsession-`npm` ohne `NS-HOST`, nach Endbefehl noch `NS-HOST`; `nicht auswertbar`: Subagent nicht als `opus-xhigh` gestartet, Schritt fehlt – eine falsche Auswertung meldete einen Hook als wirksam, der im Subagenten nicht greift (TF4-D5).

- [ ] **Step 1:** Test → FAIL. **Step 2:** Probe umsetzen (`--trocken` zeigt Befehl, Agent-JSON und Skill-Kopie). **Step 3:** Test grün; Hook-Suite grün. Den echten Lauf macht die Hauptsession in der Verifikation. **Step 4:** Commit `test(auto-feature): Live-Probe der Audit-Hooks (TF4-D5)`.

## Verlauf Plan-Review-H R1 (opus-high)

Übernommen: B1 (`marke.py` neben dem Hook-Skript frei, Spec § 4.3), W1 (Klasse „Angehängtes wird geprüft“, Ausweg trotz Importfehler), W2 (`ist_start_oder_ende` nach Task 3, Task-1-Test gestrichen), W3 (Netz-, Host- und Skriptregeln samt `netzregel` nach Task 3), W4 (maskierte subTests), K1–K8. Nichts abgelehnt.

## Verlauf Plan-Review-H R2 (opus-high)

Keine Blocker. Übernommen: W1 (Importfehler im Subagenten), W2 (Subagenten-Lesen von `references/` im Befehlstest), W3 (`SECURITY_AUDIT_AUSGABE` in `setze`), alle Kleinigkeiten (MODI/FAIL_CLOSED/_lauf, subTest je Modus, maskierte `env`/`timeout`-Fälle, `replay.py` frei mit `dynamisch`, gequotete Worktree-Form, D1-Fälle im Subagenten, veraltete Spec-Zeile). Nichts abgelehnt.
