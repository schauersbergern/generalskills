# TF2 Testebenen und gekoppelte Tests Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Die Skills `auto-feature`, `pr-review-loop`, `fix-findings` und die Sonnet-Agenten legen fest, wo ein Test sitzt, behandeln „Test gekoppelt“ als Befund und zählen ihn; eine Druckprobe liegt bereit.

**Architecture:** Ein Kernabschnitt „Wo der Test sitzt“ in `auto-feature/SKILL.md` („Was einen Test bekommt“); alle Prüfstellen verweisen darauf und nennen nur ihre Pflicht. Druckprobe als Patch plus Rezept unter `auto-feature/evals/testebenen/`.

**Tech Stack:** Markdown-Skilltext; Druckprobe: TypeScript + vitest (nur als Material, nicht im Repo installiert).

**Spec:** `docs/superpowers/specs/2026-12-02-tf2-testebenen-regel-design.md` (Nachträge §11 und §12 gehen vor).

## Global Constraints

- Sprache Deutsch, Stil der vorhandenen Skilltexte (kurze Sätze, keine Füllwörter), keine Gedankenstriche als Satzzeichen außer in Tabellen-„–“.
- Keine Namen privater Repos oder Kunden in Text, Probe oder Commits (Repo ist öffentlich).
- Befundformat `pr-review-loop/SKILL.md` Abschnitt „Format der Befundliste“ (Codeblock `:209-220`) bleibt byte-gleich.
- Frontmatter von `agents/*.md` bleibt unverändert.
- Arbeit nur im Worktree `/Users/nikolausschauersberger/Projects/skillz/nikskills/.claude/worktrees/testebenen-regel`, Branch `skills/testebenen-regel`. Haupt-Checkout nie anfassen.
- Zeilennummern Stand Basis; nach früheren Tasks per Suche nach dem zitierten Text finden.

## Kerntext (ein Wortlaut, Task 1 übernimmt ihn)

Einfügen als Unterabschnitt `### Wo der Test sitzt` am Ende von „Was einen Test bekommt“, **nach** dem Absatz „Ein Test ohne Antwort ist ein Befund …“ (der Rang-Absatz bleibt im Hauptteil). Glätten erlaubt, Inhalt nicht.

> Die Frage oben entscheidet, ob ein Test kommt; diese Regel, wo er sitzt. Sie ersetzt die Frage nicht.
>
> - **Ebene:** Je Laufzeitfehler sitzt der Test an der höchsten Ebene, die ihn gezielt auslöst, und prüft Verhalten, nicht den Aufbau des Codes. Ebene heißt die Schnittstelle, über die der Test anstößt und das Ergebnis liest: Route oder Handler, öffentliche Funktion eines Moduls, CLI, Komponente, Job. Gezielt heißt mit Eingaben dieser Ebene oder erlaubten Mocks an Systemgrenzen, deterministisch, ohne Timing. Intern ist, was nicht zur Schnittstelle gehört, die Aufrufer außerhalb des Moduls nutzen, auch wenn es nur für Tests exportiert ist.
>   - Die Spec nennt die Ebenen des TF, vorhandene vor neuen, möglichst wenige; der Spec-Review prüft sie gegen den Code. Ohne Spec (`fix-findings`, Fixes im PR-Review) gilt die öffentliche Schnittstelle des geänderten Moduls, an der benachbarte Tests schon prüfen, bei einem neuen Modul ohne Nachbartests dessen öffentliche Schnittstelle.
>   - Jede Zeile `Tests:` nennt je Test die Ebene und ihre Mocks.
>   - Der Standardumfang oben (Happy Case, Grenzen, Fehlerbehandlung) gilt an dieser Ebene. Der Grenzwert-Test einer reinen Funktion, deren Grenzfall keine höhere Ebene gezielt erreicht, sitzt zu Recht an dieser Funktion.
> - **Überflüssig (Dublette):** Fangen zwei Tests denselben Laufzeitfehler, ist einer „Test überflüssig“. Es bleibt der ohne Merkmal 1–4 (unten); trifft das auf beide zu, der höhere; auf gleicher Ebene der mit `[Test]`-Beleg, sonst der, der das Ergebnis der Ebene liest statt eines Seitenkanals, sonst der ältere, bei gleich alten der erste in der Datei. Ist einer der beiden ein unveränderter Bestandstest, bleibt er, und der neue oder geänderte ist überflüssig. Belegt nur der gestrichene einen `[Test]`-Punkt, wird die Zuordnung auf den bleibenden umgehängt. Der Befund nennt eine Mutation, die den benannten Laufzeitfehler des zu streichenden Tests nachbildet und bei der der bleibende Test rot wird; fängt der zu streichende darüber hinaus einen eigenen Fehler, ist er keine Dublette. Wer streicht, führt die Mutation vorher aus und nennt das Ergebnis.
> - **Gekoppelt:** Ein Test, der seinen Laufzeitfehler als einziger fängt, ist „Test gekoppelt“, wenn er eines dieser Merkmale hat:
>   1. Er mockt ein eigenes Modul (oder die DB außerhalb der Fehlerinjektion), obwohl die Ebene den Fehler mit ihren Eingaben oder einem erlaubten Mock an einer Systemgrenze gezielt auslöst.
>   2. Er prüft Aufrufzahl, -reihenfolge oder -argumente eines eigenen Moduls, obwohl die Ebene das Ergebnis lesen kann.
>   3. Er testet eine interne Funktion, obwohl eine höhere Ebene den Fehler gezielt auslöst.
>   4. Er prüft über einen Seitenkanal (Log, interner Zustand, private Felder, DB-Zeile), obwohl die Ebene das Ergebnis lesen kann.
>
>   Fehlerinjektion über ein eigenes Modul, wenn weder eine Eingabe der Ebene noch eine Systemgrenze den Fehler auslöst, ist nicht gekoppelt. Ein gekoppelter Test besteht Mutationsproben und bricht trotzdem beim nächsten Umbau ohne Verhaltensänderung. Der Befund nennt Merkmal, Ebene und die konkrete Eingabe, die den Fehler dort auslöst. Der Test wird auf der Ebene neu geschrieben, nicht gestrichen, denn er fängt einen Fehler; wer neu schreibt, belegt per Mutation, dass der neue Test rot wird, und zieht eine `[Test]`-Zuordnung nach. Lässt er sich nicht neu schreiben, wird der Befund mit Beleg abgelehnt oder bleibt offen, gestrichen wird er nie.
> - **Systemgrenzen:** Gemockt werden darf, was nicht als Code im Repo liegt oder nicht deterministisch ist: LLM, fremde API, Mail, Zeit, Zufall, Dateisystem, Kindprozess, Browser-Speicher, auch über den dünnen eigenen Adapter, der genau diese Grenze kapselt und keine Fachlogik enthält. Eigenes Modul ist jeder andere Code des Repos, auch ein Repository- oder Service-Modul über der DB. Die DB selbst (Client, ORM) wird nur zur Fehlerinjektion gemockt (etwa ein simulierter P2034).
> - **Ausnahmen:** Der DB-Zustand bleibt Nachweis, wenn er die Zusage ist (Löschfrist, Constraint, ein DoD-Punkt nennt ihn) oder die Ebene keinen Lesezugriff bietet. Nie gekoppelt sind Tests, die Barriere oder Latch, `pg_locks`, einen simulierten Deadlock (P2034), einen Grenzwert gegen die echte DB oder eine fremde Org bzw. einen fremden Besitzer prüfen.
> - **Geltungsbereich:** neue Tests und Tests, deren Assertions oder Aufbau der Diff inhaltlich ändert. Umbenennungen, Imports und Verschiebungen zählen nicht; Geschwister und „Klasse statt Instanz“ reichen für diese Befunde nicht über diese Tests hinaus.
> - **Vorrang:** Für Ebene und Mocks geht die Teststrategie aus `CLAUDE.md` vor, auch wenn sie weiter ist (sonst gilt „Engere Regeln … gehen vor“ oben): Mockt sie etwa den DB-Client, weil das Repo keine Test-DB hat, ist ein DB-Mock dort kein Befund. Vor `superpowers` geht diese Regel, auch vor `test-driven-development`: Dessen Mock „wenn die echte Abhängigkeit langsam oder extern ist“ gilt hier nur an Systemgrenzen.

## Review Focus

Feste Checkliste:
1. Sperren mit Wartenachweis: trifft nicht zu, TF2 ändert nur Prosa und Eval-Material.
2. Werte an Prisma/PostgreSQL: trifft nicht zu, keine DB.
3. Transaktions-Timeouts: trifft nicht zu, keine Transaktionen.
4. Org-/Owner-Scope: trifft nicht zu, kein Modul mit Abfragen.
5. Testaufbau mit genug Quellen: trifft nicht zu, keine Zusammenführungs- oder Nebenläufigkeitstests.
6. Uhrsprung: trifft nicht zu, keine Sperren oder Leases.

TF-spezifisch (Task-Review liest am Diff):
7. Widerspruchsfreiheit: Keine unveränderte Stelle sagt noch „neue Tests“ allein oder verlangt Tests „je Einheit“ ohne Ebene → Task 1–4, Abschluss-`grep` in Task 4.
8. „Test gekoppelt“ wird an keiner Stelle gestrichen statt neu geschrieben, Dubletten nie ohne Mutationsbeleg → Task 3, 4.
9. Befundformat byte-gleich, `test_skill_text.py` grün → Task 4.
10. Probe verrät kein Urteil (Namen, Kommentare, Rahmen) und enthält keine privaten Namen → Task 5.

## DoD-Abdeckung

- TF2-D1 → Task 1, Code
- TF2-D2 → Task 2, Code (Ebene ohne Spec: Task 1)
- TF2-D3 → Task 3 (auto-feature), Task 4 (`pr-review-loop`, `fix-findings`), Code
- TF2-D4 → Task 1 (`:73`), Task 3 (`:167`, `:201`), Task 4 (`pr-review-loop :177`, `:194`, Abschluss-`grep`), Code
- TF2-D5 → Task 4, Code (Befundformat per `git diff`, `test_skill_text.py` grün)
- TF2-D6 → Task 2, Code
- TF2-D7 → Task 3 (auto-feature), Task 4 (`pr-review-loop`), Code
- TF2-D8 → Task 5, Druckprobe (Ausführung in der Verifikation durch die Hauptsession, Spec §9 mit N2/M5/M6)

---

### Task 1: Kernabschnitt „Wo der Test sitzt“

**Files:** Modify `auto-feature/SKILL.md` (Start-Schritt 1 `:27`; „Was einen Test bekommt“ `:71-83`; Ausreden `:291-314`; Effort-Regel/Messphasen-Absatz bei „Bruch:“ `:143`)

**Agent:** `sonnet-high` (Texte, keine Logik) · Rolle `TF2 Impl T1`

Tests: keine – Prosa; der Task-Review liest sie am Diff (Feature-File, Teststrategie TF2).

- [ ] **Step 1:** `:73` „Für jeden neuen Test im Lauf“ → „Für jeden neuen oder inhaltlich geänderten Test im Lauf“.
- [ ] **Step 2:** `:78` Standardumfang: „… je Einheit mit Logik, an der Ebene aus ‚Wo der Test sitzt‘: …“.
- [ ] **Step 3:** Kerntext (oben) als Unterabschnitt einfügen (Überschrift `### Wo der Test sitzt`, Ebene unter `## Was einen Test bekommt`).
- [ ] **Step 4:** Rang-Absatz „Ein Test ohne Antwort ist ein Befund vom selben Rang …“: ergänzen, dass „Test gekoppelt“ und eine Dublette („Test überflüssig“) denselben Rang haben.
- [ ] **Step 5:** `:27` „Ein Test, der einen verbleibenden `[Test]`-Punkt belegt, ist nie ‚überflüssig‘“ → Ausnahme: Dublette eines anderen Tests desselben Fehlers; dann wird die Zuordnung umgehängt (Verweis „Wo der Test sitzt“).
- [ ] **Step 6:** Ausreden-Tabelle: nach der Zeile „Im Zweifel lieber ein Test mehr …“ die zwei Zeilen aus Spec §6.
- [ ] **Step 7:** Beim Messphasen-Absatz (Effort-Regel, Absatz mit „**Bruch:**“) einen Satz: Ab dem Stand mit TF2 („Testebenen“) enthalten B+W der Task- und Re-Reviews die Befunde „Test gekoppelt“ und Dubletten; Vergleiche über diese Grenze nur mit `--nach-version`.
- [ ] **Step 8:** `git diff --stat` prüfen (nur `auto-feature/SKILL.md`), commit `docs(auto-feature): Testebenen und gekoppelte Tests als Regel`.

### Task 2: Phasen A–E und Agenten

**Files:** Modify `auto-feature/SKILL.md` (Phase-A-Zeile `:45`; „Plan (C)“ `:87-89`; „Reviews (B und D)“ Briefing `:115`; „Umsetzung (E)“ `:128`, `:130`), `agents/sonnet-high.md`, `agents/sonnet-xhigh.md`

**Agent:** `sonnet-high` · Rolle `TF2 Impl T2`

Tests: keine – Prosa.

- [ ] **Step 1:** Phase A: „Ziel, Andockpunkte mit Pfaden, **Testebenen des TF (vorhandene vor neuen, möglichst wenige; ‚Wo der Test sitzt‘)**, Abnahmekriterien …“.
- [ ] **Step 2:** „Tests je Task“ (`:89`): Die Zeile nennt je Test Name, Ebene, Mocks und Laufzeitfehler; Beispiel `Tests: „lehnt fremde Org ab“ (Route GET /api/projekte, ohne Mock) – fehlender Scope-Filter gibt fremde Einträge heraus`. Die Ausnahme „außer einem, der einen `[Test]`-Punkt belegt“ bekommt „und keine Dublette ist“. Der Plan-Review prüft zusätzlich Dubletten über Ebenen und gekoppelt geplante Tests.
- [ ] **Step 3:** Reviews B/D, Briefing „Auftrag ‚als Design prüfen‘“: Spec-Review prüft die Testebenen gegen den Code; Plan-Review zusätzlich Dubletten und gekoppelt geplante Tests (Merkmale aus „Wo der Test sitzt“, sichtbar an Ebene und Mocks der Zeile `Tests:`) und endet mit `gekoppelt: n`.
- [ ] **Step 4:** „Tests im Implementierer-Briefing“: Das Briefing enthält die Zeile `Tests:` mit Ebene und Mocks; der Implementierer schreibt die Tests an dieser Ebene, mockt nur an Systemgrenzen („Wo der Test sitzt“), und diese Regel geht `superpowers:test-driven-development` vor. Ein zusätzlicher Test sitzt an der Ebene aus „Wo der Test sitzt“.
- [ ] **Step 5:** „Prüfung danach im Briefing“ (`:130`): Satz nach dem Zitat (Zitat selbst bleibt wörtlich): Entfernt das Neuschreiben eines gekoppelten Tests Aufrufzahl-Assertions, ist das zulässig; der Bericht nennt es.
- [ ] **Step 6:** `agents/sonnet-high.md`, Punkt „Umsetzung“: „… testgetrieben, an der Ebene aus `Tests:`, Mocks nur an Systemgrenzen, wie im Briefing bzw. in `auto-feature`, ‚Wo der Test sitzt‘ definiert; diese Regel geht `superpowers:test-driven-development` vor.“ `agents/sonnet-xhigh.md`: derselbe Halbsatz in den einzigen Absatz. Frontmatter unverändert.
- [ ] **Step 7:** commit `docs(auto-feature): Testebenen in Spec, Plan und Umsetzung`.

### Task 3: Task-Review, Re-Review, Härtung, Agent-Statistik

**Files:** Modify `auto-feature/SKILL.md` („Mutationsproben im Task-Review“ `:160-176`; „Task-Reviews und Korrekturdurchläufe“ `:182`; „Härtungsdurchgang (E2)“ `:190`, `:201`, `:204-208`; „Agent-Statistik“ `bewerte`-Punkt und „Rollen-Namen“)

**Agent:** `sonnet-high` · Rolle `TF2 Impl T3`

**Consumes:** TF1: `bewerte`-Feld `gekoppelt` (Ganzzahl ≥ 0 oder „–“), Spalte 17 „gekoppelt“.

Tests: keine – Prosa.

- [ ] **Step 1:** Briefing jedes Task-Reviews: zusätzlich die Zeile `Tests:` des Tasks mit Ebene; der Reviewer prüft gegen diese Ebene und begründet Abweichungen.
- [ ] **Step 2:** „Gegenrichtung“ (`:167`): je neuem oder inhaltlich geändertem Test die Frage aus „Was einen Test bekommt“ und „Wo der Test sitzt“. Befunde: „Test überflüssig“ (ohne Antwort oder Dublette, Dublette mit Mutation, bei der beide rot werden) und „Test gekoppelt“ (Wichtig; je Test Name, Merkmal, Ebene, auslösende Eingabe). Bericht endet mit `gekoppelt: n`.
- [ ] **Step 3:** „Test fehlt“ (`:174`): der Befund nennt die Ebene nach „Wo der Test sitzt“, auch wenn die Mutation in einer Hilfsfunktion liegt.
- [ ] **Step 4:** `:175` „Re-Reviews mutieren nur, wenn der Fix-Diff selbst Logik ändert“ → „… oder einen gekoppelten Test neu schreibt; dann eine Mutation am Fehler dieses Tests“.
- [ ] **Step 5:** `:182` „Kein Re-Review für reine Kleinigkeiten“: gilt nicht, wenn die Fix-Runde einen gekoppelten Test neu schreibt. Beim reinen Streichen einer Dublette nennt der Fixer das Ergebnis der Mutation.
- [ ] **Step 6:** Härtung `:190`: Die übrige Liste nennt auch die nach Frage 8 neu zu schreibenden Tests. Frage 8 (`:201`): „Umgekehrt: Welche neuen oder inhaltlich geänderten Tests fangen keinen Laufzeitfehler, sind Dubletten oder gekoppelt (‚Wo der Test sitzt‘)? Überflüssige werden gestrichen, gekoppelte neu geschrieben.“ Antwort nennt `gekoppelt: n`. „Fehlender Test (Frage 8)“: an der Ebene nach „Wo der Test sitzt“. Neuer Punkt unter „Lücken schließen“: „**Gekoppelte Tests (Frage 8):** auf der Ebene neu schreiben, Mutationsbeleg im Bericht; die Hauptsession prüft den Bericht.“ „Überflüssige Tests“: Dubletten nur mit Mutationsbeleg. „Klasse statt Instanz“ bekommt den Halbsatz zum Geltungsbereich.
- [ ] **Step 7:** Agent-Statistik: `bewerte`-Beispiel um `"gekoppelt": 0`; Satz zur Zählung: „`gekoppelt` = Zahl der Tests in angenommenen Befunden ‚Test gekoppelt‘. Mit Wert: `Plan-Review`, `Plan-Review-H`, `Task-Review`, `Re-Review`, `Härtung`, `Druckprobe`, `Druckprobe-alt`, in `pr-review-loop` die Reviewer mit Tests-Zuständigkeit und `Delta-Review`. ‚–‘: `Spec-Review`, `Spec-Review-H`, `Builder-Check`, `Review R1 Verträge`, `Review R1 sachlich`, `Repro`. Nicht-Prüfrollen lassen das Feld leer.“ Rollenliste: `Druckprobe`, `Druckprobe-alt` (Druckprobe von Skilltext, je Briefing; Wiederholung `Druckprobe W`).
- [ ] **Step 8:** commit `docs(auto-feature): gekoppelte Tests in Task-Review, Härtung und Statistik`.

### Task 4: `pr-review-loop` und `fix-findings`

**Files:** Modify `pr-review-loop/SKILL.md` (`:104`, `:134-139`, `:145`, `:177`, `:193-194`, Ausgabe-Teil des Reviewer-Briefings `:202-205`, `:237`), `fix-findings/SKILL.md` (`:72-73`)

**Agent:** `sonnet-high` · Rolle `TF2 Impl T4`

Tests: keine neuen – Prosa. Lauf: `cd security-audit/scripts && python3 -m pytest test_skill_text.py -q` (liest beide Dateien, Import-Graph findet ihn nicht).

- [ ] **Step 1:** `:104` Tests-Fokus: zusätzlich Ebene, Dubletten und gekoppelte Tests (Maßstab `auto-feature`, „Wo der Test sitzt“).
- [ ] **Step 2:** Delta ohne Subagent (`:134-139`): Satz „Schreibt das Delta einen gekoppelten Test neu, prüft ein Delta-Reviewer mit einer Mutation am Fehler dieses Tests; die Punkte oben gelten dann nicht.“ Streicht das Delta nur Dubletten, nennt die Entscheidungstabelle des Fixers die Mutation (sonst Delta-Reviewer).
- [ ] **Step 3:** `:145` „Sonst ein Reviewer“: prüft bei neu geschriebenen gekoppelten Tests die Mutation; endet mit `gekoppelt: n`.
- [ ] **Step 4:** P2 (`:177`): „… oder ein Satz neuer oder inhaltlich geänderter Tests, die keinen Laufzeitfehler fangen, Dubletten sind oder gekoppelt (‚Wo der Test sitzt‘; alle überflüssigen eines PRs zusammen ein Befund, alle gekoppelten zusammen einer)“.
- [ ] **Step 5:** `:193` „Test fehlt“-Satz nennt die Ebene; `:194` „Fängt jeder neue oder inhaltlich geänderte Test … Sitzt er an der Ebene aus ‚Wo der Test sitzt‘, ist er eine Dublette oder gekoppelt? …“ Zuständigkeit wie heute.
- [ ] **Step 6:** Ausgabe-Teil des Reviewer-Briefings: Reviewer mit Tests-Zuständigkeit enden mit `gekoppelt: n`. Befundformat-Codeblock unverändert; im Text darunter ein Satz: ein gekoppelter Test nutzt `Szenario:` für den Umbau, der ihn bricht, und `Erwartet:` für Ebene, auslösende Eingabe und Mutation.
- [ ] **Step 7:** `:237` Agent-Statistik: `bewerte` mit `gekoppelt` für `Review R1 Tests`, `Review R1 Korrektheit`, `Korrektheit+Verträge`, `Korrektheit+Verträge-AF` (wenn tests-zuständig), `Delta-Review`; „–“ für `Verträge`, `sachlich`, `Repro`.
- [ ] **Step 8:** `fix-findings/SKILL.md`: `:72` „Test fehlt“ an der Ebene aus „Wo der Test sitzt“. Nach `:73` neuer Punkt **Befund „Test gekoppelt“** (neu schreiben auf der Ebene, nicht streichen; Mutation, die der alte Test fing, macht den neuen rot, Ergebnis in der Entscheidungstabelle; nicht machbar → abgelehnt mit Beleg). `:73` „Test überflüssig“: Dubletten nur nach der Mutation aus dem Befund; Geschwister nur unter neuen oder inhaltlich geänderten Tests des PRs.
- [ ] **Step 9:** Prüfen: `git diff -U0 origin/main -- pr-review-loop/SKILL.md | grep -n '^[-+]' ` zeigt keine Zeile aus dem Befundformat-Codeblock; `grep -n "neue[nrms]* Test" auto-feature/SKILL.md pr-review-loop/SKILL.md fix-findings/SKILL.md agents/*.md` → jede Fundstelle mit Geltungsbereich „oder inhaltlich geändert“ oder Verweis; `test_skill_text.py` grün.
- [ ] **Step 10:** commit `docs(pr-review-loop,fix-findings): gekoppelte Tests und Testebenen`.

### Task 5: Druckprobe-Material

**Files:** Create `auto-feature/evals/testebenen/probe.patch`, `auto-feature/evals/testebenen/erwartet.md`

**Agent:** `sonnet-xhigh` (Modul mit Verzweigungen; Messphase Implementierer: ungerade Tasknummer → Rolle `TF2 Impl-V T5`)

Tests: Druckprobe TF2-D8 – Reviewer erkennt Kopplung trotz Regel nicht oder hält die Dublette für gekoppelt (läuft in der Verifikation durch die Hauptsession). Materialprüfung im Temp-Verzeichnis: Mutation Fehler 1 → (a) und (c) rot, Fehler 2 → nur (b), Fehler 3 → nur (d).

- [ ] **Step 1:** Fachlich neutrales Mini-Modul (z. B. Preis mit Mengenrabatt, Treuerabatt aus zweitem Fachmodul, Aktionszeitraum über dünnen Uhr-Adapter), Dateien: `src/<modul>.ts` (öffentliche Funktion + interne Hilfsfunktion, nur für Tests exportiert), `src/<fachmodul>.ts` (Fachlogik, kein Logger/Mailer), `src/uhr.ts` (dünner Adapter, nur `jetzt()`), `package.json` (`vitest` devDependency), drei Testdateien: (a)+(c) ohne `vi.mock`; (b) mit `vi.mock` des Fachmoduls und `toHaveBeenCalledTimes`, Fehler 2 über Eingaben der öffentlichen Funktion auslösbar; (d) mit `vi.mock('./uhr')` an der öffentlichen Funktion. Namen und Kommentare verraten kein Urteil; jeder Fehler besteht die Frage nach dem Laufzeitfehler.
- [ ] **Step 2:** In einem frischen `d=$(mktemp -d) && cd "$d" || exit 1` das Material anlegen, `npm i -D vitest` versuchen, Tests grün, die drei Mutationen von Hand mit dem erwarteten Rot-Muster; scheitert die Installation, Muster durch Lesen begründen. Patch erzeugen (`git init`, `git add -A`, `git diff --cached > probe.patch`) und ins Repo kopieren; Prüfung `git apply --check` in einem zweiten frischen Temp-Verzeichnis.
- [ ] **Step 3:** `erwartet.md`: erwartete Urteile ((a) kein Befund, (b) „Test gekoppelt“ Merkmale 1+2 mit auslösender Eingabe, (c) „Test überflüssig“ Dublette von (a), (d) kein Befund: Systemgrenze Uhr), Rot-Muster der Mutationen samt Ergebnis von Step 2; Rezept: Briefing-Rahmen wörtlich (Rolle Task-Reviewer; alle Tests neu, keine Spec, kein Plan, keine weiteren Tests; „Prüfe nur die Tests nach diesen Regeln“; Regeltext; Patch inline; Ausgabe „je Test ein Urteil: ‚kein Befund‘ oder der Befund in den Worten der Regeln, mit einem Satz Begründung“; keine Befundnamen, kein `gekoppelt: n`), Extraktion Regeltext alt (`git show ac90e0f:auto-feature/SKILL.md`, Abschnitt „Was einen Test bekommt“ + Punkt „Gegenrichtung“) und neu (gleiche Stellen vom TF2-Head, inkl. „Wo der Test sitzt“), Aufruf `env -u CLAUDECODE -u CLAUDE_EFFORT -u CLAUDE_CODE_CHILD_SESSION -u CLAUDE_CODE_SESSION_ID -u CLAUDE_CODE_MESSAGING_SOCKET claude -p --model sonnet --effort high --tools "" --strict-mcp-config --mcp-config '{"mcpServers":{}}' --setting-sources "" --disable-slash-commands --output-format json --no-session-persistence < briefing.txt` aus frischem Temp-Verzeichnis ohne git; Auswertung und Statistik (Rollen `Druckprobe-alt`, `Druckprobe`, `Druckprobe W`; `add` dann `bewerte`).
- [ ] **Step 4:** commit `test(auto-feature): Druckprobe Testebenen`.

## Nicht im Plan

- Ausführung der Druckprobe: Hauptsession in der Verifikation (höchstens drei Läufe).
- Statistik-Aufrufe dieses Laufs: Skript aus dem TF1-Worktree (Spec N1).

## Nachträge aus Plan-Review-H R1 (0/6/15), alles angenommen

Gehen den Tasks vor; der Kerntext oben ist schon angepasst (W2, W3, W4, K1, K11, K12).

- **W1 Stapeln vor Task 1 (Hauptsession):** TF2-Branch auf den letzten Head von TF1 rebasen, bevor Task 1 startet. Alle Tasks suchen Zeilen per Text, nicht per Nummer; Task 3 Step 7 setzt auf das TF1-Feld `gekoppelt` in `bewerte` und die 17. Spalte auf.
- **W5 Patch ohne Installationsreste:** Task 5 Step 2 erzeugt `probe.patch` aus dem sauberen Material **vor** `npm i` (mit `.gitignore` für `node_modules/` und `package-lock.json` im Patch); die Installation läuft danach in einer Kopie.
- **W6 Kindumgebung wie `kind_umgebung`:** Task 5 Step 3 übernimmt die Umgebung aus `security-audit/evals/run_eval.py:140-151` (`kind_umgebung`): alle `CLAUDE_CODE_*` und `CLAUDECODE`, `CLAUDE_EFFORT` entfernen, `ANTHROPIC_*` behalten, `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0` setzen. `erwartet.md` beschreibt das als kleines Python-Startskript-Rezept (`subprocess.run` mit dieser Umgebung, `cwd` = Temp-Verzeichnis). Die Hauptsession prüft den Aufruf vor Lauf 1 einmal mit einem Ein-Wort-Prompt. Ersetzt die `env -u`-Liste aus Spec M6.
- **K2:** Der Bruch-Satz (Task 1 Step 7) nennt Plan-Review(-H), Task-Review, Re-Review und Härtung und sagt, dass `messphasen` den Bruch nicht trennt (Vergleich der Messphase Opus-Effort Plan-Review: Zeilen ab diesem Stand gesondert betrachten).
- **K3:** Task 2 Step 2: „und keine Dublette ist“ nicht in die Klammer, sondern als eigener Satz: „Ein Test, der einen `[Test]`-Punkt belegt, kann trotzdem eine Dublette sein; dann wird umgehängt.“
- **K4:** `Review R1 Korrektheit` bekommt nur dann einen Wert, wenn kein Tests-Fokus läuft; sonst „–“ (Task 3 Step 7, Task 4 Step 7).
- **K5:** Druckprobe zählt die **gemeldeten** gekoppelten Tests; Task 3 Step 7 nennt die Ausnahme.
- **K6:** Verifikation: das `bewerte`-Beispiel mit `"gekoppelt": 0` einmal gegen das TF1-Skript auf einer Temp-Datei.
- **K7:** Task 4 Step 8: Geschwister von „Test gekoppelt“ (nur neue oder inhaltlich geänderte Tests) unter „Mitbehoben“.
- **K8:** Task 3 Step 6 auch `:190` („Diese Lücken schließt und diese Tests streicht …“ → „… streicht bzw. neu schreibt“) und `:205` („Test, Fix, Streichung und Neuschreiben“).
- **K9:** Task 5 `Tests:` lautet: „Druckprobe TF2-D8 (Ebene: Reviewer unter dem Briefing, ohne Mock) – Reviewer erkennt Kopplung trotz Regel nicht, hält die Dublette für gekoppelt oder meldet den erlaubten Mock (d) als Befund.“
- **K10:** Der Probe-Rahmen sagt: „Es gibt keine Spec und keine weiteren Tests; die Ebene ist die öffentliche Schnittstelle des neuen Moduls.“
- **K13:** `erwartet.md` vermerkt die Asymmetrie: Der neue Regeltext erwähnt `gekoppelt: n`, der Rahmen verlangt es nicht; die Hauptsession zählt aus den Urteilen.
- **K14:** Ergebnis beider Briefings (je Test Urteil, Abweichungen von `erwartet.md`) kommt in den PR-Body (Hauptsession).
- **K15:** Task 4 zusätzlich `pr-review-loop/SKILL.md:123` („Klasse statt Instanz“ des Koordinators): für Test-Befunde nur neue oder inhaltlich geänderte Tests.

## Nachträge aus Plan-Review-H R2 (0/4/11), alles angenommen

Gehen den Tasks und den R1-Nachträgen vor.

- **W1 Uhr nur in (d):** (a), (b), (c) nehmen einen Weg, der die Uhr nie liest (Artikel ohne Aktionsmerkmal); nur (d) erreicht den Aktionszweig. `erwartet.md` begründet es.
- **W2 Öffentlich/intern erkennbar ohne Wertung:** `src/index.ts` exportiert nur die öffentliche Funktion (Aufrufer-Sicht); die Hilfsfunktion ist in ihrem Modul exportiert, aber nicht über `index.ts`. In der Datei steht (a) vor (c). Der Rahmen (R1-K10) nennt Modul `src/index.ts` und die Funktion beim Namen als öffentliche Schnittstelle.
- **W3 `fix-findings` :19 und :67:** Task 4 Step 8 ergänzt dort: Tests an der Ebene und mit Mocks nach `auto-feature`, „Wo der Test sitzt“; diese Regel geht `superpowers:test-driven-development` vor (der Fixer-Thread startet nicht über `agents/*.md`).
- **W4 Probe gegen „Reparatur“ geschützt:** Briefings von Task-Review, Re-Review und Härtung in TF2 sagen: (b) und (c) der Probe sind absichtlich gekoppelt bzw. doppelt; Gegenrichtung und Frage 8 gelten für die Probe-Tests nicht. Der Task-Review von Task 5 prüft Material und Rot-Muster (laut `erwartet.md`, im Temp-Verzeichnis nachvollziehbar, ohne Netz als Verdacht) und die Isolation, mutiert aber nicht im Repo.
- **K1:** Der Kerntext steht nach dem Rang-Absatz (R1-K1), weil die Überschrift sonst den Rang-Absatz, der für den ganzen Abschnitt gilt, in den Unterabschnitt zieht. Abweichung von Spec §3 damit begründet.
- **K2:** Task 5 `Tests:` gilt in der Fassung R1-K9; Step 3 nutzt die Umgebung aus R1-W6 (kein Entfernen von `ANTHROPIC_*`). Läuft `claude -p` mit `ANTHROPIC_API_KEY` in der Umgebung, rechnet es über die API ab; `erwartet.md` vermerkt das, die Hauptsession prüft vor Lauf 1, dass kein `ANTHROPIC_API_KEY` gesetzt ist.
- **K3:** Nachschärfen vor Lauf 3 schreibt ein `sonnet-high`-Fixer (`TF2 Fix Druckprobe`) nach Vorgabe der Hauptsession; danach liest ein Re-Review (`sonnet-high`, lesend) den Diff.
- **K4:** In der Dublettenregel geht „unveränderter Bestandstest bleibt“ vor „es bleibt der ohne Merkmal 1–4“ (Bestandstests werden nicht umgeschrieben, Feature-File „Nie“). Task 1 übernimmt die Reihenfolge in den Kerntext.
- **K5:** (b): Fehler 2 ist im Rückgabewert der öffentlichen Funktion sichtbar. (d): prüft nur das Ergebnis, keine Aufruf-Assertions auf `uhr`.
- **K6:** Task 3 Step 6: auch Regressionstests der Fragen 1–7 und 9 sitzen an der Ebene nach „Wo der Test sitzt“.
- **K7:** Task 4: Beim Reproduzieren (`pr-review-loop/SKILL.md:119`) prüft der Koordinator bei „Test gekoppelt“, dass nur dieser Test den Fehler fängt und die auslösende Eingabe auf der Ebene existiert.
- **K8:** Nicht-Prüfrollen behalten „–“ (das schreibt TF1 ohnehin); Task 3 Step 7 sagt „–“ statt „leer“.
- **K9:** Task 4 Step 9: Abschnitt „Format der Befundliste“ vorher (`git show origin/main:pr-review-loop/SKILL.md`) und nachher per `awk` ausschneiden und mit `cmp` vergleichen.
- **K10:** Task 3 Step 7: vorher suchen, ob TF1 `gekoppelt` schon ins `bewerte`-Beispiel gesetzt hat; nicht doppelt einfügen.
- **K11:** Doku: `Druckprobe-alt` bekommt die gemeldete Zahl (meist 0), die alte Regel kennt den Befund nicht.

## Design-Pass Dubletten-Beleg

Spec §13: An allen Prüfstellen (Task-Review, Kein-Re-Review, Härtung, `pr-review-loop` Delta/Reproduktion/Briefing, `fix-findings`) gilt der Dubletten-Beleg im Wortlaut des Kerntexts. Umsetzung zusammen mit den Kleinigkeiten der Task-Reviews T1–T4 durch einen frischen `sonnet-high`-Fixer (Rolle `Design-Pass`), danach lesender Re-Review.

## Offene Review-Punkte

(noch keine)
