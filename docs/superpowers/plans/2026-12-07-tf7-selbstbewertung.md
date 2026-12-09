# TF7 Selbstbewertung der Hauptsession messen – Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `pr-review-loop` gleicht bestätigte Befunde mit früheren Urteilen der Hauptsession (Quellentabelle in Schritt 3: Spec, Plan, PR-Body) ab und markiert Treffer mit `Früher:`. `agent-stats.py` bekommt die 18. Spalte `frueher` samt Anhebung, Fremdkopf-Schutz, Nenner-Prüfung und Warnung, `summarize-all` den Block „Selbstbewertung“ mit Abbruchkriterium bei 20 PRs.

**Architecture:** Alles Prüfbare sitzt in `auto-feature/scripts/agent-stats.py` (Spalte, Anhebung, `bewerte`, Warnung in `summarize`, Block in `summarize-all`). Der Abgleich selbst ist Prosa in `pr-review-loop/SKILL.md`; `fix-findings` und `auto-feature` bekommen Prosa.

**Tech Stack:** Python 3 (nur Standardbibliothek), Markdown.

**Spec:** `docs/superpowers/specs/2026-12-07-tf7-selbstbewertung-design.md` (Stand nach Plan-Review R1), bindend. Zeilen beziehen sich auf die Basis `d6321fc`.

## Global Constraints

- **Öffentliches Repo:** keine Namen privater Repos oder von Kunden in Commits, Skilltext, Testdaten.
- **Nicht ändern:** `~/.claude/settings.json`, `~/.claude/skills/`, `~/.claude/agents/`, `agentic-guardrails`; Content-Skills; `security-audit/`; `auto-feature/evals/`; das Feature-File.
- **Skill-Prosa:** Bestehende Inline-Stücke mit `agent-stats.py` bleiben in allen vier Workflow-Skills wörtlich (Schlüssel in `EINSTUFUNG` von `auto-feature/hooks/test_hauptsession_befehle.py`). Neue Inline-Stücke mit `git`, `cd`, `rm`, `gh`, `tee`, `sed`, `pr-check.py`, `agent-stats.py`, `marke.py` oder losem `<`/`>` vermeiden; wo unvermeidbar, Eintrag in `EINSTUFUNG` im selben Task.
- **`ROLLEN` und `PRAEFIX` bleiben unverändert** (`hauptsession.py` liest sie per `ast` unter Python 3.9).
- **Commit-Trailer:** `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- **Gezielte Tests je Task** (nicht die ganze Suite):
  - Skript: `python3 auto-feature/scripts/test_agent_stats.py <Klasse> …` und `/usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_hauptsession_rolle.py'` (Python 3.9 liest `agent-stats.py` per `ast`; ein Syntaxmerkmal ab 3.10, etwa ein f-String nach PEP 701, macht NS-ROLLE fail-closed und sperrt jeden Agent-Aufruf)
  - Prosa: `/usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*_befehle.py'` und `cd security-audit && python3 -m pytest -q scripts/test_skill_text.py`

## Review Focus

Feste Checkliste (`auto-feature/SKILL.md`, „Plan (C): Review Focus“):

1. Sperren – trifft nicht zu: keine Sperre; `agent-stats.py` schreibt wie bisher per Vergleich mit dem gelesenen Stand (`lies_datei`), daran ändert TF7 nichts.
2. Werte an Prisma/PostgreSQL – trifft nicht zu: keine DB.
3. Transaktions-Timeouts – trifft nicht zu: keine Transaktion.
4. Org-/Owner-Scope – trifft nicht zu: kein Modul mit Abfragen über Mandanten.
5. Testaufbau mit genug Quellen – trifft zu → Task 3: Die PR-Zählung führt Dateien und Repos zusammen; der Test hat zwei Dateien desselben PRs und dieselbe Nummer in einem zweiten Repo.
6. Uhrsprung bei Sperren – trifft nicht zu: keine Sperre, kein Lease.
7. Einbahnstraßen – trifft nicht zu: TF7 schreibt nur Dateien unter Temp-Verzeichnissen der Tests und Markdown im Repo.

TF-spezifisch (ab 8):

8. **Fremdkopf strukturell, Nachbartabellen frei** (Spec § 4.4): Kopf = Zeile vor der Trennzeile; Threads-, Auswertungs-, Runden-Tabellen blockieren nichts; „14b“ ist Datenzeile. → Task 1; die Bestandstests `test_import_nach_summarize_write_landet_in_der_tabelle` und `test_alte_datei_import_zweimal` müssen grün bleiben (fangen dateiweite Prüfung bzw. „14b als Kopf“).
9. **Abwärtskompatibilität:** Die ersten neun Spalten von `summarize` bleiben wie `SUMMARIZE_ALT`, und die volle `summarize`-Ausgabe der 17er-Datei inklusive `gekoppelt`-Spalten bleibt wie die feste Referenz `SUMMARIZE_ALT17`. `SUMMARIZE_ALL_ALT` bleibt bis auf den neuen Block. → Task 1 (Anhebung), Task 3 (Block).
10. **Alles oder nichts in `bewerte`:** Typ und Fremdkopf im Prüf-Loop (`:1059-1090`); die Nenner-Prüfung nach dem Anwenden aller Eingabezeilen im Speicher (Loop `:1093`), vor `schreibe` (`:1099`). Ein Fehler irgendwo → nichts geschrieben. → Task 2, Test „frueher Typen und Nenner“.
11. **Nenner-Prüfung auf der Ergebniszeile**, auch wenn eine spätere Eingabe nur `angenommen` ändert (Spec § 4.5). → Task 2, derselbe Test.
12. **Division durch 0 und Schwelle** (Spec § 4.6). → Task 3, Test „Selbstbewertung“.
13. **Befehls- und Skilltext-Tests der Prosa** bleiben grün (`EINSTUFUNG`, `test_skill_text.py`). → Task 4, Task 5.
14. **Spaltenindex statt „letzte Zelle“:** Wo der Code heute `c[-1]` oder `c[16]` für `gekoppelt` nimmt, muss er nach der Anhebung `c[16]` behalten und `frueher` aus `c[17]` lesen. → Task 1, Task 2.

## DoD-Abdeckung

- TF7-D1 → Task 4, Code
- TF7-D2 → Task 2, Test „frueher Typen und Nenner“ (`test_bewerte_gekoppelt_typen`, erweitert) und „Zelle zählt nur reine Ziffern“ (`test_gekoppelt_zelle_zaehlt_nur_reine_ziffern`, nachgezogen)
- TF7-D3 → Task 1, Test `test_alte_datei_zahlen_und_anhebung` (auf 18), neuer Test „17er-Standarddatei“, `test_alte_datei_import_zweimal` (auf 18), Handformat-Test (erweitert)
- TF7-D4 → Task 3, Test „Selbstbewertung in summarize-all“, `SUMMARIZE_ALL_ALT` mit „–“-Block
- TF7-D5 → Task 4 (`pr-review-loop`), Task 5 (`auto-feature`), Code
- TF7-D6 → PR-Checkliste (Ops)

## Agent-Typen (Effort-Regel, Messphase Implementierer)

- Task 1: Dateiformat (Storage), ungerade → `Impl-V T1` (`sonnet-xhigh`); Task-Review `sonnet-high`.
- Task 2: `bewerte`/`lies_zeilen`/Warnung, gerade → `Impl-M T2` (`sonnet-high`).
- Task 3: `summarize-all`, ungerade → `Impl-V T3` (`sonnet-xhigh`).
- Task 4, Task 5: Prosa → `Impl T4`, `Impl T5` (`sonnet-high`); laufen parallel zu Task 1–3 (andere Dateien).

Reihenfolge: Task 1 → Task 2 → Task 3 (dieselbe Datei). Task 4 → Task 5 nacheinander (die Befehlstests lesen alle SKILL.md), beide parallel zu Task 1–3; nur eigene Dateien stagen.

---

### Task 1: 18. Spalte, Anhebung, Fremdkopf

**Files:**
- Modify: `auto-feature/scripts/agent-stats.py` (`SPALTEN` `:58-62`, `agenten_ende` `:157-170`, `hebe_an` `:186-210`, `cmd_add` `:326`/`:361-377`, `cmd_import` `:944`/`:1003`/`:1018-1036`, `cmd_bewerte` `:1057` nur Anhebung und Fremdkopf-Abbruch), `auto-feature/scripts/test_agent_stats.py` (`KOPF16`/`KOPF17` `:1010`, `ALT16` `:1028`, `angehoben` `:1113`, Klasse `Anhebung` `:1158-1272`, `Import.test_neue_datei_aus_import_hat_17_spalten` `:959`, `Import.test_alte_datei_import_zweimal` `:965`)

**Festlegungen (Plan-Review R1):**
- Das Prädikat „Datenzeile“ (≥ 16 Zellen, erste Zelle beginnt mit Ziffer) gilt nur für Block-Status und `hebe_an`. `ist_datenzeile` (`:106`, ganze Zelle Ziffern) bleibt unverändert, sonst bricht `int("14b")` in `:355`/`:428`.
- Die kopflose Zeile „14c“ in `ALT16` wird damit 18 Zellen breit; `angehoben` (`:1119`) und der Kommentar `:1027` ziehen nach.
- Neue Zeilen kommen ans Ende des Standardblocks, vor einen folgenden Kopf im selben Tabellenblock (heute Ende des Tabellenblocks, `:166`).
- Die 17er-Fixture ist ein Literal `ALT17`, einmal erzeugt mit dem Skript von `d6321fc` (`git show d6321fc:auto-feature/scripts/agent-stats.py` in ein Temp-Verzeichnis, darauf `bewerte {"nr":2,"gekoppelt":1}` auf `ALT16`), im Test als Text eingefügt, wie `SUMMARIZE_ALT`. Der Test prüft vor den Befehlen: Kopf = `KOPF17`, Zeile 95 hat 17 Zellen.

**Interfaces:**
- Produces: `SPALTEN` mit 18 Einträgen (`frueher` am Ende), eine Konstante für den 17er-Standardkopf; eine Funktion, die je Zeilenindex den Block-Status liefert (Standard, fremd, sonstig, kopflos), von `hebe_an`, `agenten_ende` und `cmd_bewerte` genutzt; Fehlermeldung bei Fremdkopf mit Ausweg (Spec § 4.4).

Tests:
- `test_alte_datei_zahlen_und_anhebung` (CLI `summarize`/`summarize-all`/`add`/`bewerte`, ohne Mock), auf 18 nachgezogen inkl. kopfloser Zeile 95 – fängt eine Anhebung, die alte Dateien bricht oder Werte verschiebt (TF7-D3).
- „17er-Standarddatei“ (CLI, ohne Mock), neu: Fixture `ALT17` (siehe Festlegungen), dann volle `summarize`-Ausgabe = feste Referenz `SUMMARIZE_ALT17` (einmal mit dem Skript von `d6321fc` auf `ALT17` erzeugt, inklusive der `gekoppelt`-Spalten; fängt etwa `len(c) > 17` in `lies_zeilen`, das `gekoppelt` aus allen Dateien seit TF1 still verlöre) und `summarize-all` = `SUMMARIZE_ALL_ALT` in den ersten neun Spalten; nach `add` Kopf = `SPALTEN` und Trennzeile 18 Zellen; nach `add` jede Datenzeile 18 Zellen, `gekoppelt` an Stelle 17; `bewerte {"nr":95,"frueher":1}` ohne Traceback (Feld `frueher` kommt in Task 2; in Task 1 prüft der Test mit `gekoppelt` auf Zeile 95, Task 2 ergänzt `frueher`); eine 17er-Zeile unter einem 18er-Kopf wird beim nächsten `bewerte` aufgefüllt (Task 2 setzt dort `frueher` und prüft, dass er landet) – fängt den IndexError der kopflosen 17er-Zeile und stillen Verlust bei älteren Skriptständen (TF7-D3).
- Handformat-Test (`test_kopf_mit_eigener_17_spalte_bleibt_die_tabelle`, inhaltlich geändert, zieht nach `Import`, weil er `import` braucht): Kopf mit `KOPF16 + ["Notiz"]` und einer Datenzeile; `add`, `import` (mit einem neuen Agenten im Transkript, sonst endet er mit „Nichts Neues“) und `bewerte` enden mit Exit ≠ 0, Meldung nennt den Ausweg, Datei byte-gleich – fängt das Überschreiben einer fremden Spalte (TF7-D3).
- `test_alte_datei_import_zweimal` (CLI `import`, Transkript-Fixture), auf 18 nachgezogen – fängt doppelte Einträge nach der Anhebung (TF7-D3).
- `test_neue_datei_aus_add_hat_17_spalten`/`…_import_hat_17_spalten`: nur Konstante und Name auf 18 (kein inhaltlicher Umbau).
- `test_gekoppelt_zelle_zaehlt_nur_reine_ziffern`: Index statt „letzte Zelle“ (Aufbau angepasst, Assertions unverändert).

- [ ] **Schritt 1:** Tests umstellen bzw. neu schreiben (rot): `SPALTEN`-Erwartungen auf 18, `angehoben` liefert 18 Zellen (und nimmt optional `frueher=(nr, wert)` für Task 2), 17er-Fixture, Handformat mit Datenzeile. `test_gekoppelt_zelle_zaehlt_nur_reine_ziffern` ersetzt die Zelle per Spaltenindex 16 statt „letzte Zelle“ (sonst wird er rot, sobald `add` 18 Zellen schreibt).
- [ ] **Schritt 2:** `SPALTEN` + 17er-Konstante; Block-Status-Funktion nach Spec § 4.4 (Tabellenblock, Kopf vor Trennzeile, Datenzeile = ≥ 16 Zellen und Ziffer vorn, Standard/Fremd).
- [ ] **Schritt 3:** `hebe_an`: Standardköpfe → `SPALTEN`, deren Trennzeile → 18 × `---`; Datenzeilen mit 16/17 Zellen außerhalb von Fremdkopf-Blöcken → 18 mit „–“.
- [ ] **Schritt 3b:** Kommentar und Docstrings mit der alten Regel nachziehen (`:61` „Handformat“, `:158-159`, `:187-192`).
- [ ] **Schritt 4:** `agenten_ende`: erster Standardkopf als Ziel, Fremdköpfe überspringen; ohne Standardkopf mit Fremdkopf-Ziel → Abbruch in `add`/`import` (Exit ≠ 0, nichts geschrieben). `import`-Update einer Zeile im Fremdkopf-Block und `bewerte` dort → derselbe Abbruch. `add`/`import` schreiben 18 Zellen, das Update lässt `c[16]` und `c[17]` stehen.
- [ ] **Schritt 5:** `python3 auto-feature/scripts/test_agent_stats.py Anhebung Import Schreiben Auswertung SkillStand Fortsetzung` und `test_hauptsession_rolle.py` grün; Commit `feat(agent-stats): 18. Spalte frueher, Anhebung und Fremdkopf-Schutz (TF7-D3)`.

### Task 2: `bewerte frueher`, Nenner-Prüfung, Lesen, Warnung

**Files:**
- Modify: `auto-feature/scripts/agent-stats.py` (`BEWERTBAR` `:1050`, `cmd_bewerte` `:1053-1101`, `lies_zeilen` `:414-434`, `cmd_summarize` `:472-490`), `auto-feature/scripts/test_agent_stats.py` (`Anhebung.test_bewerte_gekoppelt_typen`, `Anhebung.test_gekoppelt_zelle_zaehlt_nur_reine_ziffern`, neuer Test in `Auswertung`, Ergänzung „17er-Standarddatei“ um `frueher` auf Zeile 95)

**Interfaces:**
- Consumes: `SPALTEN`, Block-Status aus Task 1.
- Produces: Zeilen-Dict aus `lies_zeilen` mit `frueher` und `angenommen` (int oder None; nur reine Ziffern 0–9), Feld `frueher` in `bewerte`, Warnung in `summarize` (stderr).

Tests:
- „frueher Typen und Nenner“ (`test_bewerte_gekoppelt_typen`, inhaltlich erweitert; CLI `bewerte`, ohne Mock): dieselben ungültigen Werte für beide Felder, Meldung nennt Feld und Eingabezeile, `gekoppelt`-Meldung wörtlich; gültiges `frueher` → ganze Struktur gleich `angehoben(frueher=…)` (fängt eine falsche Spalte in `BEWERTBAR`); `frueher` 2 bei `angenommen` „8/8“ und bei `angenommen` 1 → Exit ≠ 0, byte-gleich; `angenommen` 3 und `frueher` 2 in einer Zeile gültig; **in einem Aufruf** `{"nr":2,"angenommen":3,"frueher":2}` gefolgt von `{"nr":2,"angenommen":1}` → Exit ≠ 0, byte-gleich (fängt eine Nenner-Prüfung im Prüf-Loop vor dem Anwenden) – fängt geschriebene ungültige Werte und einen Nenner unter `frueher` (TF7-D2).
- „Zelle zählt nur reine Ziffern“ (`test_gekoppelt_zelle_zaehlt_nur_reine_ziffern`, Index-Umstellung schon in Task 1): setzt „²“ zusätzlich in `frueher` – fängt den Traceback bei „²“ in beiden Feldern (TF7-D2). Den Präfix-Treffer bei `frueher` fängt der D4-Test (Task 3), weil `summarize` `frueher` nicht ausgibt.
- „Warnung frueher fehlt“ (CLI `summarize`, ohne Mock), neu: Datei mit `- Herkunft: auto-feature` vor der Tabelle und `Review R1 Korrektheit` ohne `frueher` → stderr nennt die Nummer; mit Wert, mit `- Herkunft: sonst`, für `Delta-Review R2` ohne Wert und für eine abgebrochene `Review R1`-Zeile keine Warnung – fängt ein vergessenes `frueher`, das sonst still aus der Zählung fällt.
- „17er-Standarddatei“ (aus Task 1) ergänzt `bewerte {"nr":95,"frueher":1}` und `frueher` auf der 17er-Zeile unter dem 18er-Kopf – Teil des Tests aus Task 1, kein neuer Test.

- [ ] **Schritt 1:** Tests erweitern/neu (rot).
- [ ] **Schritt 2:** `BEWERTBAR["frueher"] = 17`, Typprüfung wie `gekoppelt` mit feldbezogener Meldung im Prüf-Loop; Nenner-Prüfung auf jeder geänderten Zeile nach dem Anwenden aller Eingabezeilen im Speicher, vor `schreibe`.
- [ ] **Schritt 3:** `lies_zeilen`: `frueher` aus `c[17]`, `angenommen` aus `c[12]`, jeweils nur reine Ziffern 0–9, sonst None.
- [ ] **Schritt 4:** `cmd_summarize`: Herkunft = genau die Zeile `- Herkunft: auto-feature` vor der ersten Tabelle; Warnung für nicht abgebrochene Zeilen mit Rolle `Review R1 …` ohne `frueher` (nicht über `"Review" in gruppe`, sonst warnt `Delta-Review`).
- [ ] **Schritt 5:** `python3 auto-feature/scripts/test_agent_stats.py Anhebung Auswertung Import` und `test_hauptsession_rolle.py` grün; Commit `feat(agent-stats): bewerte frueher mit Nenner-Prüfung, Warnung bei fehlendem frueher (TF7-D2)`.

### Task 3: Block „Selbstbewertung“ in `summarize-all`

**Files:**
- Modify: `auto-feature/scripts/agent-stats.py` (`cmd_summarize_all` `:637-717`, neue Funktion für den Block), `auto-feature/scripts/test_agent_stats.py` (`SUMMARIZE_ALL_ALT` `:1065`, neuer Test in `Messphasen` oder eigener Klasse)

**Interfaces:**
- Consumes: `frueher`, `angenommen` aus `lies_zeilen` (Task 2), `tf_norm`, Herkunft-Erkennung aus Task 2.

Tests:
- „Selbstbewertung in summarize-all“ (CLI `summarize-all --root`, ohne Mock), neu: mehrere Dateien mit Werten → n, Summen, Quote „12,5 %“-Format; gleicher PR als „PR12“ und „12“ im selben Repo = 1, gleiche Nummer im anderen Repo = 2; `Herkunft: sonst`, Freitext-`angenommen` und „3 offen“ in `frueher` zählen nicht (Zeile fällt weg; „²“ prüft schon Task 2); n ≥ 1 mit Σ 0 → Quote „–“; 19 → „läuft (19 von 20 PRs)“, 20 → „Entscheidung des Users fällig“, geprüft an der Zeile, die mit „Selbstbewertung:“ bzw. „**Selbstbewertung:“ beginnt (der Satz steht auch in den Messphasen); ohne Zeile „–“-Satz – fängt falsche PR-Zählung, Division durch 0, verschobene Schwelle, 0 statt „–“ (TF7-D4).
- `test_alte_datei_zahlen_und_anhebung` über `SUMMARIZE_ALL_ALT`: Referenz bekommt den „–“-Block am Ende (Assertion-Änderung, kein neuer Test).

- [ ] **Schritt 1:** Test und Referenz (rot).
- [ ] **Schritt 2:** Block nach Spec § 4.6 (`## Selbstbewertung`, Tabelle, Statuszeile), nach dem `messphasen`-Aufruf, `--seit` gilt, `--nach-version` nicht; (Repo aus der Kopfzeile `- Repo:`, Rückfall Ordnername; PR-Nummer über `tf_norm`).
- [ ] **Schritt 3:** `python3 auto-feature/scripts/test_agent_stats.py Anhebung Messphasen SkillStand Auswertung <neue Klasse, falls eigene>` und `test_hauptsession_rolle.py` grün; Commit `feat(agent-stats): Block Selbstbewertung in summarize-all (TF7-D4)`.

### Task 4: Prosa `pr-review-loop` und `fix-findings`

**Files:**
- Modify: `pr-review-loop/SKILL.md` (Schritt 3 `:157-166`, Befundformat `:256-269`, Agent-Statistik `:292-293`, Auswertung `:297`), `fix-findings/SKILL.md` (Ablauf 2 `:90-94`, Entscheidungstabelle `:146-155`)

Tests: keine – Prosa; die Befehls- und Skilltext-Tests laufen als Regression.

- [ ] **Schritt 1:** Schritt 3: Abgleich nach Spec § 4.1 (Quellen ausdrücklich: Spec, Plan und PR-Body des PRs, bei Bedarf in Schritt 3 erneut lesen, auch nach einer Kompaktierung; Wann, Quellentabelle mit Klassen inkl. Reasoning-Weg, Ausschlüsse, Vorrang „offen“, Treffer inkl. Ausnahme „trifft nicht zu“, Folgezeile, ohne Treffer keine Zeile).
- [ ] **Schritt 2:** Befundformat: Folgezeile `Früher:` nach `Klasse:`.
- [ ] **Schritt 3:** Agent-Statistik: neuer Bullet „`frueher` in `bewerte`“ nach dem `gekoppelt`-Bullet (Spec § 4.3: Definition, `angenommen` als Ganzzahl als Bruch der losen Bedeutung, „ausgeliefert“, einmal je Befund, erneut verschickt zählt nicht, Rollen mit Wert/„–“, Nenner-Prüfung). Ein wegen Stillstand zurückgehaltener Befund zählt nicht, auch nicht bei späterem Versand (Delta-Befunde, `frueher` dort „–“; Review R1-2). Auswertung: die neue Warnung gehört zu den nachzuholenden.
- [ ] **Schritt 4:** `fix-findings`: `Früher:` als Teil des Befunds, frühere Ablehnung ist kein Beleg, Entscheidungstabelle nennt die Quelle.
- [ ] **Schritt 5:** `/usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*_befehle.py'` und `cd security-audit && python3 -m pytest -q scripts/test_skill_text.py` grün; Commit `docs(pr-review-loop,fix-findings): Abgleich Früher und Zählung frueher (TF7-D1, TF7-D5)`.

### Task 5: Prosa `auto-feature` und README

**Files:**
- Modify: `auto-feature/SKILL.md` (Agent-Statistik `:439-475`, Abschlussbericht `:429`), `README.md` (`:18`)

Tests: keine – Prosa; die Befehls- und Skilltext-Tests laufen als Regression.

- [ ] **Schritt 1:** Spaltenliste mit `frueher`; im Bullet „Spalte `gekoppelt`“ (`:462`) den Satz „Zeilen mit 17 oder mehr Zellen gelten als Handformat und bleiben“ an die neue Regel anpassen (17er-Zeilen werden angehoben, Fremdkopf bricht ab); Bullet „Spalte `frueher`“ (Anhebung 16/17 → 18, Fremdkopf mit Abbruch, ältere Skriptstände); `bewerte` nennt das Feld mit Typ- und Nenner-Prüfung; Bullet „Zählung `frueher`“ (Rollen mit Wert/„–“ wörtlich wie in `pr-review-loop`, Verweis auf `pr-review-loop` für die Zählregel); `summarize` nennt die neue Warnung, `summarize-all` den Block.
- [ ] **Schritt 2:** Abschlussbericht: Block „Selbstbewertung“ neben den Messphasen, „Entscheidung des Users fällig“ als offene Entscheidung.
- [ ] **Schritt 3:** README `:18`: Spalten `gekoppelt` und `frueher`, Selbstbewertung in `summarize-all`.
- [ ] **Schritt 4:** Befehls- und Skilltext-Tests wie Task 4 grün; Commit `docs(auto-feature): Spalte frueher und Block Selbstbewertung (TF7-D5)`.

## Plan-Review R1 (eingearbeitet)

Blocker: keine. Angenommen: W1 Prädikat „Datenzeile“ nur für Block-Status/Anhebung, `ist_datenzeile` bleibt, „14c“ wird 18; W2 Literal `ALT17` aus dem Stand `d6321fc` mit Vorab-Assertion; W3 Präfix-Treffer bei `frueher` im D4-Test. Kleinigkeiten: `summarize-all` für die 17er-Datei, `test_hauptsession_rolle.py` in T1–T3, Review Focus 5 trifft zu, `Delta-Review` und abgebrochene Zeilen ohne Warnung, Statuszeile gezielt prüfen, Einfügen vor einem folgenden Kopf, `import` mit neuem Agenten, T4 → T5 nacheinander. Offen (Task-Review liest den Code): das Import-Update einer Zeile im Fremdkopf-Block hat keinen eigenen Test; die Fixture dafür (Marke im Fremdkopf-Block) kommt im Betrieb nicht vor.

## Plan-Review R2 (eingearbeitet)

Blocker: keine. Angenommen: W1 Index-Umstellung des Ziffern-Tests schon in Task 1; W2 feste Referenz `SUMMARIZE_ALT17` der vollen `summarize`-Ausgabe (fängt Verlust von `gekoppelt`), Review Focus 9 berichtigt; W3 Nenner-Prüfung nach dem Anwenden, Test mit beiden Eingabezeilen in einem Aufruf; W4 alter Doku-Satz in `auto-feature/SKILL.md:462` und Kommentare in `agent-stats.py` ziehen nach. Kleinigkeiten: ganze Struktur beim gültigen `frueher`, Kopf/Trennzeile 18 im 17er-Test, `frueher` auf der 17er-Zeile unter 18er-Kopf, „²“ nur in Task 2, Testklasse in Task 3, Quellen in Schritt 3 ausdrücklich, Neubewertung bei zurückgehaltener Liste, Rollen wörtlich in Task 5.
