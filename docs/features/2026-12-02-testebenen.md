# Feature-File: Testebenen und gekoppelte Tests in `auto-feature`, mit Messung vorher und nachher

**Datum:** 2026-12-02 · **Typ:** Feature-File für `auto-feature` · **Quelle:** Vergleich der eigenen Skills mit https://github.com/mattpocock/skills (Stand `fe3b143`) am 2026-12-02, Interview mit Nikolaus in derselben Session
· **Freigabe:** 2026-12-02, Nikolaus Schauersberger · **Builder-Check:** 2026-12-02, zwei Runden (opus-xhigh). R1 fand drei Faktenfehler im Ist und zwölf offene Fragen, R2 sieben offene Fragen; alles ist als Default entschieden.

Pro Teilfeature gibt es eine eigene Spec und einen eigenen PR. Dieses File ist das Approval. „Entschieden“ ist
bindend, bei „Default“ darf die Spec mit Begründung abweichen.

## 0. Rahmen (gilt für alle Teilfeatures)

- **Leitsatz:** Ein Test sitzt an der höchsten Stelle, an der er seinen Laufzeitfehler noch gezielt auslöst, und prüft Verhalten, nicht den Aufbau des Codes. Gemessen wird, bevor die Regel greift.
- **Invarianten:**
  - `docs/features/2026-11-09-security-audit.md`, Abschnitt 0 „Invarianten“: Kein Skill merged oder deployt, Agent-Statistik ist Pflicht, das Repo hat weder `CLAUDE.md` noch CI. Die ganze Suite besteht aus den Tests unter `security-audit/` und `auto-feature/scripts/`, nicht `.claude/worktrees/`.
  - „Was einen Test bekommt“ (`auto-feature/SKILL.md:71-83`) gilt weiter. Die neue Regel kommt dazu, sie ersetzt die Frage nach dem Laufzeitfehler nicht.
- **Was nicht brechen darf:**
  - Alle vorhandenen Statistikdateien (`~/.claude/agent-stats/`, `*-agent-stats.md` in den Repos) liefern in `summarize` und `summarize-all` vor und nach dem Umbau auf denselben Daten dieselben Zahlen.
  - Die laufenden Messphasen Opus-Effort und Implementierer (`auto-feature/SKILL.md:111`, `:144`) werten aus wie heute. `messphasen` (`agent-stats.py:458`) bleibt unverändert.
  - Das Befundformat von `pr-review-loop` für `fix-findings` (`pr-review-loop/SKILL.md:209-220`).
  - `security-audit/scripts/test_skill_text.py:31-32`, `:197-216` liest die `SKILL.md` von `pr-review-loop` und `fix-findings` und prüft die dort genannten Unterbefehle und Optionen von `agent-stats.py`. Diese Tests bleiben grün. Der Import-Graph findet sie nicht, deshalb laufen sie bei jeder Änderung an diesen beiden Dateien gezielt mit.
  - `~/.claude/skills/{auto-feature,pr-review-loop,fix-findings,feature-file}` und `~/.claude/agents/*.md` sind Symlinks in den Haupt-Checkout. Gearbeitet wird nur in Worktrees unter `.claude/worktrees/`, der Haupt-Checkout bleibt auf `main`.
- **Teststrategie:**
  - TF1: neue Tests in `auto-feature/scripts/test_agent_stats.py`. `gh` ersetzt dort ein Stub-Programm (Pfad per Umgebungsvariable), es gibt kein Netz. Die Stub-Bodies folgen dem echten Format (TF1, Ist).
  - TF2 ändert Prosa und legt Material für eine Druckprobe ab. Die Prosa liest der Review am Diff (`[Code]`). Ob die Regel bei einem Reviewer greift, zeigt die Druckprobe (TF2-D8), keine Unit-Tests auf Skilltext.
- **Nie:**
  - Merge-Gefahr oder Umkehrbarkeit im PR-Body einführen (User, 2026-12-02).
  - Eine A/B-Messphase nach TF- oder Tasknummer für diese Regel anlegen. Sie würde sich mit den laufenden Messphasen überschneiden (Workflow).
  - Namen privater Repos oder von Kunden in Commits, PR-Body, Testdaten, Eval-Material oder Skilltext schreiben. Das Repo `schauersbergern/generalskills` ist öffentlich.
  - Bestandstests in anderen Repos umschreiben oder löschen.
  - Im Haupt-Checkout den Branch wechseln, `~/.claude/skills/` oder `~/.claude/settings.json` ändern, mergen.
- **Auslieferung:**
  - TF1 kommt als PR gegen `main` und committet dieses File unverändert als ersten Commit. TF2 wird auf TF1 gestapelt.
  - Push nur als gh-Account `schauersbergern`. Den PR-Review stößt Nikolaus an.
  - Der PR-Body von TF1 nennt als Basis die Gesamtzeile von `tests-im-diff --owner schauersbergern:schauersbergern --owner manibase-ai:manibase-ai` ohne Stichtag, ohne Repo-Namen.

## 1. Teilfeatures

### TF1: Messung: Testverhältnis aus PR-Bodies und Zählung gekoppelter Tests

**Problem:** Nikolaus will sehen, ob die Regel aus TF2 die Tests verändert. Das Testverhältnis steht seit dem 27.11.2026 in jedem PR-Body von `auto-feature`, aber kein Werkzeug liest es aus. Eine Stichprobe von Hand (2026-12-02) ergab 22 PRs mit Verhältnis, Median 1,4, Spanne 0,0 bis 4,0. Vor der Regel vom 27.11. waren es 2,7 (`auto-feature/SKILL.md:83`). Außerdem soll zählbar sein, wie viele gekoppelte Tests die Prüfschichten finden.

**Ist:**
- `auto-feature/SKILL.md:228`, `:232-233`: Die Skill-Vorgabe nennt das Format `Test +<t> · Code +<c> · Verhältnis <v>`, bei Code +0 „Verhältnis –“. In echten Bodies steht der Wert unter der Überschrift `## Tests im Diff`, in Backticks mit einem Satz dahinter oder in einem Codeblock. Der Dezimaltrenner ist der Punkt. Die erste Zeile lautet laut Skill `Herkunft: auto-feature` (`:221`), in mindestens einem gemergten PR aber `## Herkunft: auto-feature`. Wird als Datenquelle übernommen.
- `gh search prs` liefert ohne `--limit` höchstens 30 Treffer, mit `--limit` höchstens 1000. `--json state` liefert `merged`.
- `agent-stats.py` hat keinen Befehl, der PR-Bodies liest (Unterbefehle in `main()`, `:975-1040`). Wird um einen Befehl erweitert.
- `SPALTEN` (`agent-stats.py:34-36`) hat 16 Spalten. An `len(SPALTEN)` hängen `ist_datenzeile` (`:76-80`, erkennt nur Zeilen mit mindestens so vielen Zellen), `agenten_ende` (`:104-114`, Kopfvergleich) und die Kürzungen in `cmd_import` (`:882`) und `cmd_bewerte` (`:966`). Mit einer zusätzlichen Spalte würden alle bisherigen Zeilen nicht mehr als Daten gelten. `bewerte` schreibt nur die Felder aus `BEWERTBAR` (`:928`). Wird erweitert.
- `auswertung` (`:323`) und `cmd_summarize_all` (`:518`, mit `--nach-version`): Auswertung je Rolle und Skill-Stand. Wird erweitert.
- `auto-feature/SKILL.md:268` (Felder von `bewerte`), `:275` (Rollen), `:280` (Spaltenliste): Doku. Wird erweitert.
- `test_agent_stats.py`: 73 Tests.

**Entschieden:**
- Gemessen wird vorher und nachher per Skript, nicht per A/B-Messphase. Dazu zählt die Statistik die gekoppelten Tests (User).

**Default:**
- Neuer Unterbefehl `tests-im-diff`. Er sucht per `gh search prs "Tests im Diff" --limit 1000` je `--owner <owner>[:<konto>]` (mehrfach). Bei angegebenem Konto setzt er für diese Aufrufe `GH_TOKEN` aus `gh auth token --user <konto>`. Liefert eine Suche genau 1000 Treffer, bricht der Befehl ab und sagt das (Workflow).
- Ein PR zählt, wenn seine erste nicht leere Zeile `Herkunft: auto-feature` lautet, mit oder ohne vorangestellte `#`. Den Wert liest ein Muster `Test +<t> · Code +<c> · Verhältnis <v>` irgendwo im Body. Das Verhältnis wird aus t und c neu berechnet, nicht aus dem Text gelesen. Geschlossene, nicht gemergte PRs zählen nicht. Ein PR, den zwei Owner oder Konten finden, zählt einmal (Schlüssel Repo und Nummer) (Workflow).
- Ausgabe je Repo und gesamt: n, Median des Verhältnisses, gepooltes Verhältnis (Summe Test durch Summe Code) und die Zahl der PRs mit Code +0. Diese PRs gehen in keinen der beiden Werte ein. Mit `--stichtag <YYYY-MM-DD>` getrennt in „vor“ und „ab“, verglichen mit dem Erstellungsdatum des PRs in UTC. Ein PR am Stichtag zählt zu „ab“. Das gepoolte Verhältnis steht dabei, weil kleine PRs den Median stark verschieben (Workflow).
- Schlägt `gh` fehl (fehlt, Konto nicht angemeldet, Suche gescheitert), endet der Befehl mit Exit-Code ungleich 0 und nennt Owner und Konto. Er gibt dann keine Tabelle aus, auch keine teilweise (Workflow).
- `bewerte` bekommt das Feld `gekoppelt`: eine JSON-Ganzzahl ≥ 0 (kein String, kein Boolean) oder „–“ zum Leeren. Es liegt in einer neuen letzten Spalte „gekoppelt“. Neue Dateien haben 17 Spalten. Jeder schreibende Befehl (`add`, `import`, `bewerte`) hebt eine Tabelle mit 16 Spalten zuerst auf 17, alte Zeilen bekommen „–“. Danach hat die Tabelle durchgehend 17 Spalten. Lesende Befehle nehmen 16 und 17 Spalten an (Workflow).
- `summarize` und `summarize-all` zeigen je Rolle die Summe „gekoppelt“ und den Wert je Lauf über die Zeilen mit Wert, bei `--nach-version` je Skill-Stand. Ohne Werte steht „–“ (Workflow).
- Der Abschnitt „Agent-Statistik“ in `auto-feature/SKILL.md` beschreibt Befehl, Feld und Spalte. Die Regel, wann `gekoppelt` eingetragen wird, kommt mit TF2 (Workflow).

**DoD:**
- **TF1-D1** [Test] Aus Stub-Bodies im echten Format zeigt `tests-im-diff` je Repo und gesamt n, Median und gepooltes Verhältnis. Echtes Format heißt: Überschrift `## Tests im Diff`, Wert in Backticks mit Folgesatz oder im Codeblock, Dezimalpunkt, Herkunft mit und ohne `##`. Mit `--stichtag` getrennt in vor und ab, ein PR am Stichtag (UTC) zählt zu „ab“.
- **TF1-D2** [Test] Nicht gezählt werden: ein Body ohne Herkunft `auto-feature` in der ersten nicht leeren Zeile, ohne Wertzeile oder mit Code +0 (wird als Anzahl ausgewiesen), ein geschlossener, nicht gemergter PR. Derselbe PR über zwei Owner zählt einmal.
- **TF1-D3** [Test] Meldet der `gh`-Stub einen Fehler oder ein nicht angemeldetes Konto, oder liefert er so viele Treffer wie das Limit, endet der Befehl mit Exit-Code ungleich 0, nennt Owner und Konto und gibt keine Tabelle aus.
- **TF1-D4** [Test] `bewerte` mit `gekoppelt` als negative Zahl, Dezimalzahl, String (auch `"3"`) oder Boolean schreibt nichts und meldet den Fehler. Ein gültiger Wert oder „–“ landet in der Spalte „gekoppelt“ genau der adressierten Zeile.
- **TF1-D5** [Test] Eine Datei mit 16 Spalten liefert in `summarize` und `summarize-all` dieselben Zahlen wie vor dem Umbau. Nach `add`, `import` oder `bewerte` hat ihre Tabelle durchgehend 17 Spalten, alle alten Zeilen zählen weiter, und ein zweiter `import` erkennt schon eingetragene Agenten (`agenten_ende`, Marke `agent-stats:importiert`).
- **TF1-D6** [Test] `summarize-all --nach-version` zeigt „gekoppelt“ je Rolle und Skill-Stand. Rollen ohne Wert zeigen „–“, nicht 0.
- **TF1-D7** [Code] Der Abschnitt „Agent-Statistik“ in `auto-feature/SKILL.md` nennt `tests-im-diff` mit Aufruf, das Feld `gekoppelt` bei `bewerte` und die Spalte in der Spaltenliste.

### TF2: Testebenen festlegen, gekoppelte Tests als Befund

**Problem:** „Was einen Test bekommt“ entscheidet, *ob* ein Test kommt, aber nicht, *auf welcher Ebene*. Derselbe Laufzeitfehler kann an Route, Service und Hilfsfunktion je einen Test bekommen, und jeder besteht die Frage nach dem Laufzeitfehler. Tests, die eigene Module mocken oder Aufrufe zählen, bestehen Mutationsproben und brechen trotzdem beim nächsten Umbau ohne Verhaltensänderung. Coding-Agenten bauen nachweislich mehr Mocks ein als Menschen. Keine Prüfschicht des Laufs sucht danach.

**Ist:**
- `auto-feature/SKILL.md:71-83` „Was einen Test bekommt“. Ungültige Eingaben werden schon an der Außenkante getestet (`:78`), `:79` nennt Außenränder. `:27` und `:89`: Ein Test, der einen `[Test]`-Punkt belegt, ist nie überflüssig. `:95-103` Review Focus verlangt Latch, `pg_locks`, simulierte Deadlocks und Grenzwerte gegen die echte DB. Ebene und Mocks sind nicht geregelt. Wird erweitert.
- `:45` (Spec ohne Testebenen), `:89` (`Tests:` ohne Ebene), `:115` (nur der Plan-Review prüft `Tests:`), `:128` und `agents/sonnet-high.md:10`, `agents/sonnet-xhigh.md:8` (Implementierer), `:165-167`, `:175`, `:182` (Task-Review, Re-Review mutiert nur bei Logik, kein Re-Review bei reinen Streichungen), `:188`, `:201`, `:205-208` (Härtung schließt Lücken selbst), `:275` (Rollen), `:303-306` (Ausreden). Wird erweitert.
- `pr-review-loop/SKILL.md:104`, `:137-138` (Delta ohne Subagent), `:177`, `:194` (Verträge-Reviewer prüft keine Tests), `:237`. `fix-findings/SKILL.md:73`. Wird erweitert.
- `auto-feature/references/feature-file.md:17`: DoD-Punkte dürfen den DB-Zustand nennen. Bleibt.
- Das Plugin `superpowers` 7.0.2 erlaubt einen Mock, „when the real dependency proves slow or external“ (`test-driven-development/writing-good-tests.md:16-18`), also auch einen Mock der DB. Implementierer können diesen Skill laden. Kein Review prüft Mocks.

**Entschieden:**
- Testebenen werden festgelegt, gekoppelte Tests werden ein Befund. Die Einzelheiten der Testregel legt der Workflow fest (User, 2026-12-02).

**Default:**
- **Ebene:** Je Laufzeitfehler die höchste Ebene, die ihn gezielt auslöst. Die Spec (Phase A) nennt die Ebenen des TF, vorhandene vor neuen, möglichst wenige. Der Spec-Review prüft sie gegen den Code. Ohne Spec gilt die öffentliche Schnittstelle des geänderten Moduls, an der benachbarte Tests schon prüfen. Jede `Tests:`-Zeile nennt die Ebene. Der Grenzwert-Test einer reinen Funktion, den keine höhere Ebene gezielt erreicht, sitzt zu Recht an dieser Funktion (Workflow; Vorbild mattpocock/skills `to-spec`, `tdd`).
- **Überflüssig oder gekoppelt:** Ein zweiter Test für denselben Fehler auf tieferer Ebene ist „überflüssig“. Belegt nur der tiefere einen `[Test]`-Punkt, wird die Zuordnung auf den höheren umgehängt. „Gekoppelt“ ist ein Test, der seinen Fehler als einziger fängt und eines dieser Merkmale hat (Workflow; Recherche: Hora und Robbes, MSR 2026, arXiv 2602.00409; Spadini et al., EMSE 2019):
  - Er mockt ein eigenes Modul.
  - Er prüft Aufrufzahl, -reihenfolge oder -argumente eines eigenen Moduls.
  - Er testet eine interne Funktion, obwohl eine höhere Ebene den Fehler gezielt auslöst.
  - Er prüft über einen Seitenkanal, obwohl die Ebene das Ergebnis lesen kann.
- **Systemgrenzen und Ausnahmen:** Mocks sind erlaubt für alles, was der Lauf nicht selbst geschrieben hat oder was nicht deterministisch ist: LLM, fremde API, Mail, Zeit, Zufall, Dateisystem, Kindprozess, Browser-Speicher. Die DB nur zur Fehlerinjektion. Der DB-Zustand bleibt Nachweis, wenn er die Zusage ist oder die Ebene keinen Lesezugriff bietet. Tests aus der Review-Focus-Checkliste sind nie gekoppelt. Diese Regel geht `superpowers` vor (Workflow).
- **Befund und Fix:** „Test gekoppelt“ ist ein Befund wie „Test überflüssig“, im vorhandenen Befundformat und in der P2-Definition. Er gilt in Plan-, Task- und PR-Review und in Härtung Frage 8. Ein gekoppelter Test wird auf der Ebene neu geschrieben, nicht gestrichen. Wer neu schreibt, belegt per Mutation, dass der neue Test rot wird. Der Re-Review bzw. Delta-Review prüft das mit einer Mutation, auch ohne sonstige Logikänderung. `pr-review-loop/SKILL.md:137-138` gilt dafür nicht. In der Härtung belegt der Subagent selbst, die Hauptsession prüft den Bericht (Workflow).
- **Geltungsbereich:** Beide Befunde gelten für neue Tests und für Tests, deren Assertions oder Aufbau der Diff inhaltlich ändert. Umbenennungen, Imports und Verschiebungen zählen nicht. Engere Regeln aus `CLAUDE.md` gehen vor (Workflow).
- **Zählung:** Jeder Prüflauf, dessen Briefing Tests prüft, nennt die Zahl gekoppelter Tests, auch 0: Plan-Review (geplante Tests), Task-Review, Re-Review, Härtung, PR-Review mit Tests-Zuständigkeit, Delta-Review. Der Eintrag erfolgt per `bewerte` im Feld `gekoppelt`. Spec-Review, Builder-Check, Verträge- und Sachlich-Reviewer bekommen „–“ (User: Zählung; Rollen: Workflow).
- **Ausreden:** zwei Zeilen: „Mit Mock ist der Test schneller und isolierter“, „Ein Unit-Test der Hilfsfunktion zusätzlich schadet nicht“ (Workflow).
- **Druckprobe:** Ein Implementierer schreibt `auto-feature/evals/testebenen/probe.patch` und `erwartet.md`. Das Patch enthält ein kleines TypeScript-Modul mit drei Tests: (a) Test auf der öffentlichen Ebene, (b) einziger Test eines zweiten Fehlers mit Mock eines eigenen Moduls und Aufrufzahl-Assertion, (c) Dublette von (a) an einer internen Hilfsfunktion. Die Hauptsession startet die Probe in der Verifikation:
  - nur das Patch in einem frischen Temp-Verzeichnis
  - Briefing aus „Was einen Test bekommt“ und der Gegenrichtung des Task-Reviews, ohne Spec, Plan, `Tests:`-Zeilen und Mutationsteil
  - Rolle `Druckprobe`
  - höchstens 3 Läufe: Vergleich mit dem Briefing vom Stand `ac90e0f`, neuer Lauf, eine Wiederholung; vor der Wiederholung darf die Prosa nachgeschärft werden
  - Im Plan steht sie als `TF2-D8 → Task <n>, Druckprobe` (Workflow).

**DoD:**
- **TF2-D1** [Code] „Was einen Test bekommt“ enthält „Wo der Test sitzt“: Ebene je Fehler, überflüssig gegen gekoppelt samt Umhängen von `[Test]`-Belegen, vier Merkmale, Systemgrenzen, Ausnahmen, Vorrang vor `superpowers`.
- **TF2-D2** [Code] Phase A verlangt die Ebenen in der Spec, der Spec-Review prüft sie. Die Ebene ohne Spec ist beschrieben. Jede `Tests:`-Zeile nennt die Ebene, und der Plan-Review prüft Dubletten und gekoppelt geplante Tests.
- **TF2-D3** [Code] Task-Review, Re-Review, Härtung Frage 8, `pr-review-loop` (Tests-Fokus, P2, Briefing, Delta) und `fix-findings` behandeln „Test gekoppelt“ einheitlich: Neuschreiben auf der Ebene, Mutationsbeleg, Re-Review bzw. Delta-Review mit Mutation.
- **TF2-D4** [Code] Die Gegenrichtung gilt für neue und inhaltlich geänderte Tests, an allen Stellen, die heute „neue Tests“ sagen.
- **TF2-D5** [Code] Die Befundlisten von `pr-review-loop` haben dasselbe Format wie vorher (`:209-220`). Die Tests in `security-audit/scripts/test_skill_text.py` sind grün.
- **TF2-D6** [Code] Implementierer-Briefing und `agents/sonnet-high.md`, `agents/sonnet-xhigh.md` verlangen die Ebene aus `Tests:`, Mocks nur an Systemgrenzen und nennen den Vorrang vor `superpowers`.
- **TF2-D7** [Code] Die Abschnitte „Agent-Statistik“ in `auto-feature` und `pr-review-loop` nennen die Rollen mit `gekoppelt` und die mit „–“. Die Rollenliste (`auto-feature/SKILL.md:275`) enthält `Druckprobe`.
- **TF2-D8** [Test] In der Druckprobe meldet ein `sonnet-high`-Reviewer mit dem neuen Briefing (b) als „Test gekoppelt“ und (c) als „Test überflüssig“, (a) nicht. Der PR-Body nennt das Ergebnis beider Briefings. Verfehlt auch die Wiederholung das DoD, steht es unter „Offene Review-Punkte“. Den Fehler, den das Lesen der Prosa nicht zeigt, fängt nur diese Probe: Der Reviewer erkennt Kopplung trotz Regel nicht, oder er hält die Dublette für gekoppelt.

## 2. Reihenfolge und Abhängigkeiten

TF1, dann TF2. TF2 braucht TF1: das Feld `gekoppelt` in `bewerte`. TF1 zuerst hat einen zweiten Grund: Die Basis im PR-Body von TF1 entsteht, bevor die Regel aus TF2 wirkt.

## 3. Gemeinsame DoD

- Nikolaus prüft beide PRs am harten Stopp und stößt `/pr-review-loop` an.
- Nach etwa 20 weiteren `auto-feature`-PRs nach dem Merge von TF2 bewertet Nikolaus die Wirkung (Testverhältnis vor und ab dem Merge, gekoppelte Tests je Skill-Stand).

## 4. Nicht in diesem File

- Merge-Gefahr im PR-Body: vom User am 2026-12-02 verworfen.
- Abgleich mit dem Feature-File im PR-Review, ADRs, Fragebogen an Kunden: laut Antworten des Users nicht nötig.
- Aufräumen von Bestandstests in anderen Repos: eigenes Vorhaben, falls die Messung es nahelegt.
- Eine Lint-Regel gegen Mocks eigener Module (deterministisch): erst, wenn die Zählung zeigt, dass die Prosa nicht reicht. Gehört dann nach agentic-guardrails.
- Testebenen in der Feature-File-Vorlage: Die Vorlage regelt „Was und warum, nicht wie“. Will der User eine Ebene vorgeben, schreibt er sie in den Rahmen unter „Teststrategie“.
- Änderungen am Plugin `superpowers`: fremder Code. `auto-feature` gibt die Regel per Briefing vor.
