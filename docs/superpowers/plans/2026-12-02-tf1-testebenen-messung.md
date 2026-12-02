# TF1 Messung: Testverhältnis und Spalte „gekoppelt“ Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `agent-stats.py` bekommt die 17. Spalte „gekoppelt“ (setzbar per `bewerte`, ausgewertet je Rolle und Skill-Stand, alte Dateien werden angehoben) und den Unterbefehl `tests-im-diff`, der das Testverhältnis aus PR-Bodies liest.

**Architecture:** Alles in `auto-feature/scripts/agent-stats.py` (nur Standardbibliothek). Tests in `auto-feature/scripts/test_agent_stats.py` auf der CLI-Ebene (`lauf()` startet das Skript als Subprozess), `gh` per Stub-Programm über `AGENT_STATS_GH`.

**Tech Stack:** Python 3 Standardbibliothek, `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-02-tf1-testebenen-messung-design.md` (Nachträge §8 und §9 gehen den Abschnitten 3–7 vor).

## Global Constraints

- Nur Python-Standardbibliothek. Keine Netzaufrufe in Tests.
- Testdaten ohne echte Repo-, Owner- oder Kundennamen (erfundene wie `beispiel-a/alpha`); keine echten Statistikdateien oder PR-Bodies kopieren.
- `messphasen` bleibt unverändert. Die ersten neun Spalten der Auswertung bleiben Zeichen für Zeichen.
- Arbeit nur im Worktree `/Users/nikolausschauersberger/Projects/skillz/nikskills/.claude/worktrees/testebenen-messung`, Branch `skills/testebenen-messung`.
- Testlauf je Task: `python3 auto-feature/scripts/test_agent_stats.py` (eine Datei, ~25 s; das ist zugleich „Tests der geänderten Dateien“).
- „–“ ist U+2013.

## Testebene

Eine Ebene: CLI von `agent-stats.py` per Subprozess (`lauf()`), wie die 73 vorhandenen Tests. Mocks nur an der Systemgrenze `gh` (fremdes Programm, Netz) per Stub.

## Review Focus

Feste Checkliste:
1. Sperren: trifft nicht zu, keine Sperren (Dateischreiben bleibt atomar über `schreibe`).
2. Werte an Prisma/PostgreSQL: trifft nicht zu, keine DB. Entsprechung an der Außenkante: JSON von `gh` und `bewerte` → Task 1 (Test `test_bewerte_gekoppelt_typen`), Task 3 (Test `test_tests_im_diff_formatfehler`).
3. Transaktions-Timeouts: trifft nicht zu; Entsprechung `gh`-Timeout → Task 3 (Code + Test `test_tests_im_diff_timeout`).
4. Owner-Scope: trifft sinngemäß zu, Token je Owner darf nicht zum nächsten wandern → Task 3, Test `test_tests_im_diff_format_owner_stichtag`.
5. Genug Quellen: trifft zu, Zusammenführung über Owner → Task 3 mit drei Ownern (zwei Konten, einer ohne) und Dublette über zwei Owner.
6. Uhr: trifft zu für die Datumsgrenze des Stichtags (UTC, nie Lokalzeit) → Task 3, Test mit `TZ=Pacific/Kiritimati`.

TF-spezifisch:
7. Anhebung 16→17 schreibt nur, wenn der Befehl ohnehin schreibt; Abbruch lässt die Datei byte-gleich → Task 1.
8. Kein Token in Ausgaben → Task 3.
9. Keine Teil-Tabelle bei Fehler → Task 3.

## DoD-Abdeckung

- TF1-D1 → Task 3, Test `test_tests_im_diff_format_owner_stichtag`
- TF1-D2 → Task 3, Test `test_tests_im_diff_zaehlt_nicht`
- TF1-D3 → Task 3, Tests `test_tests_im_diff_gh_fehler`, `test_tests_im_diff_timeout`, `test_tests_im_diff_formatfehler`
- TF1-D4 → Task 1, Test `test_bewerte_gekoppelt_typen`
- TF1-D5 → Task 1, Tests `test_alte_datei_zahlen_und_anhebung`, `test_alte_datei_import_zweimal`
- TF1-D6 → Task 2, Test `test_nach_version_gekoppelt_je_stand`
- TF1-D7 → Task 4, Code

---

### Task 1: Spalte 17, Anhebung, `bewerte gekoppelt`

**Files:** Modify `auto-feature/scripts/agent-stats.py` (`SPALTEN` `:34-36`, `ist_datenzeile` `:76-80`, `agenten_ende` `:104-114`, neu `hebe_an`, `cmd_add` `:222-284`, `lies_zeilen` `:302-320`, `cmd_import` `:816-922`, `BEWERTBAR`/`cmd_bewerte` `:928-972`); Test `auto-feature/scripts/test_agent_stats.py`

**Agent:** `sonnet-xhigh` · Rolle `TF1 Impl T1` (In-place-Migration persistenter Dateien → Ausnahme „Migrationen“ der Messphase, nicht messfähig; Task-Review ebenfalls `sonnet-xhigh`)

**Produces:** `SPALTEN` (17, letzte `"gekoppelt"`), `SPALTEN_ALT = SPALTEN[:16]`, `hebe_an(zeilen: list[str]) -> bool` (ändert in place), Zeilen-Dict aus `lies_zeilen` mit Schlüssel `"gek": int | None`.

Tests:
- „`test_bewerte_gekoppelt_typen`“ (CLI `bewerte` auf 16-Spalten-Datei, ohne Mock) – ein `bewerte`, das `-1`, `2.0`, `"3"`, `true`, `null` annimmt oder vor der Prüfung anhebt und schreibt, verfälscht die Zählung bzw. die Datei; gültig `2` und `"–"` landen nur in der adressierten Zeile.
- „`test_alte_datei_zahlen_und_anhebung`“ (CLI `summarize`, `summarize-all`, `add`, `bewerte`, ohne Mock) – Anhebung oder Lesen von 16-Spalten-Dateien ändert die Zahlen (Zusage Feature-File „Was nicht brechen darf“) oder lässt Zeilen bei 16 Zellen.
- „`test_alte_datei_import_zweimal`“ (CLI `import` mit Transkript-Fixture wie Klasse `Import`, ohne Mock) – nach der Anhebung findet `agenten_ende` den Kopf nicht mehr, neue Zeilen landen in einer zweiten Tabelle oder ein zweiter Import trägt doppelt ein.

- [ ] **Step 1: Fixture** `ALT16` (Klassenkonstante): Datei mit Kopf, 16-Spalten-Agenten-Tabelle (mind. 6 Zeilen über 3 Rollen, mit B/W/K und betriebsrelevant, eine Zeile `14b`), Marke `agent-stats:importiert`, danach ein zweiter Standardkopf außerhalb des Blocks mit 16-Zellen-Zeilen darunter (Spec P2). Erwartete Ausgabe von `summarize` und `summarize-all --root <tmp>` auf `ALT16` einmal mit dem Skript von `origin/main` erzeugen (`git show origin/main:auto-feature/scripts/agent-stats.py > $tmp/alt.py`) und als Literal in den Test (Kommentar: woher).
- [ ] **Step 2: Failing tests** schreiben:
  - `test_alte_datei_zahlen_und_anhebung`: `summarize`/`summarize-all` auf `ALT16` → erste neun Zellen jeder Tabellenzeile = Literal, neue Spalten „–“. Dann je eine Kopie mit `add`, `bewerte` (setzt `gekoppelt: 1` auf eine alte 16-Zellen-Zeile) → im Agenten-Block jede Tabellenzeile 17 Zellen (Kopf mit `gekoppelt`, Trennzeile, auch `14b`), zweiter Kopf außerhalb unverändert 16, `summarize` erste neun Zellen gleich.
  - `test_alte_datei_import_zweimal`: `ALT16` mit Fixture-Transkript (Muster `Import.setUp`) → `import` fügt die Zeile in denselben Block (eine Kopfzeile `| # |` im Block), alle Zeilen 17; zweiter `import` → „Nichts Neues zu importieren“, Datei byte-gleich.
  - `test_bewerte_gekoppelt_typen`: auf `ALT16`-Kopie: je Wert `-1`, `2.0`, `"3"`, `true`, `null` → Exit ≠ 0, stderr nennt die Eingabezeile, Datei byte-gleich (16 Spalten bleiben). Dann `{"nr": 2, "gekoppelt": 2}` → Zeile 2 Zelle 17 = `2`, alle anderen Zeilen Zelle 17 = `–`; `{"nr": 2, "gekoppelt": "–"}` → `–`.
- [ ] **Step 3:** Run, erwartetes Rot.
- [ ] **Step 4: Implementieren:** `SPALTEN`/`SPALTEN_ALT`; `ist_datenzeile` mit `len(SPALTEN_ALT)`; `agenten_ende` vergleicht die ersten 16 Zellen mit `SPALTEN_ALT`; `hebe_an` nach Spec 4.2 + N4/P2 (im Block jede Tabellenzeile mit 16 Zellen: Kopf → `zeile_md(SPALTEN)`, Trennzeile → `["---"]*17`, sonst `+ ["–"]`; außerhalb nur `ist_datenzeile`-Zeilen mit 16 Zellen; Köpfe außerhalb bleiben); `cmd_add`, `cmd_import`, `cmd_bewerte` rufen `hebe_an` nach dem Einlesen, vor jedem Spaltenzugriff, geschrieben wird nur auf dem Schreibpfad; neue Zeilen mit `"–"`; `BEWERTBAR["gekoppelt"] = 16` mit Typprüfung in der Lese-Schleife (`type(v) is int and v >= 0` oder `v == "–"`); `lies_zeilen` `"gek"` per `re.fullmatch(r"[0-9]+", c[16])` bei `len(c) > 16`.
- [ ] **Step 5:** Run, alle Tests grün (73 + 3).
- [ ] **Step 6:** Commit `feat(agent-stats): Spalte gekoppelt, Anhebung alter Dateien`.

### Task 2: Auswertung „gekoppelt“

**Files:** Modify `auto-feature/scripts/agent-stats.py` (`PRUEFROLLEN` `:298`, `auswertung` `:323-350`, `cmd_summarize_all` `urteile` `:545`); Test wie oben

**Agent:** `sonnet-high` (Messphase gerade → Rolle `TF1 Impl-M T2`)

**Consumes:** `"gek"` aus Task 1.

Tests: „`test_nach_version_gekoppelt_je_stand`“ (CLI `summarize-all --nach-version`, ohne Mock) – Summe oder je-Lauf-Wert über falsche Zeilen (Stand oder Rolle gemischt, Zeilen ohne Wert als 0 gezählt) verfälscht die Messung vorher/nachher; Rolle ohne Wert muss „–“ zeigen, nicht 0.

- [ ] **Step 1: Failing test:** zwei Stände (`stand=` wie `SkillStand.test_summarize_all_trennt_nach_stand`), Stand A: `Task-Review` mit `gekoppelt` 2 und 1 und eine Zeile „–“, `Spec-Review` ohne Wert; Stand B: `Task-Review` mit 0. Erwartet je Stand: `Task-Review` Σ `3`, je Lauf `1,50 (2 von 3)`; B: `0`, `0,00 (1 von 1)`; `Spec-Review` beide Spalten `–`.
- [ ] **Step 2:** Run, Rot.
- [ ] **Step 3: Implementieren:** `auswertung` hängt `gekoppelt Σ` und `gekoppelt je Lauf (erhoben)` an (Spec 4.3); `urteile` zählt Zeilen mit `gek` mit (N7); `PRUEFROLLEN` um `"Druckprobe"` (N13).
- [ ] **Step 4:** Run, grün.
- [ ] **Step 5:** Commit `feat(agent-stats): gekoppelt in der Auswertung je Rolle und Stand`.

### Task 3: `tests-im-diff`

**Files:** Modify `auto-feature/scripts/agent-stats.py` (neu `cmd_tests_im_diff`, Parser in `main()`, Docstring `:1-20`); Test wie oben

**Agent:** `sonnet-xhigh` (Außenrand, Fehlerpfade; Messphase ungerade → Rolle `TF1 Impl-V T3`)

**Produces:** `agent-stats.py tests-im-diff --owner <owner>[:<konto>] … [--stichtag YYYY-MM-DD]`; Umgebung `AGENT_STATS_GH`, `AGENT_STATS_GH_TIMEOUT`.

Stub (Testhelfer): ein Python-Skript im Temp-Ordner, ausführbar, liest `STUB_DATEN` (JSON: `konten: {konto: token}`, `owner: {owner: {"konto": konto|null, "treffer": [...]} }`, `fehler: {owner: text}`, `haengen: bool`). `auth token --user K` → Token oder Exit 1 „no oauth token found for github.com account K“. `search prs … --owner O` → Treffer nur, wenn `GH_TOKEN` zum Konto von O passt bzw. bei O ohne Konto fehlt, sonst Exit 1; `haengen` → `os.execvp("sleep", ["sleep","5"])`. Helfer `tid(*args, daten, env_extra=None)` setzt `AGENT_STATS_GH` immer (Standard nicht vorhandener Pfad), entfernt `GH_TOKEN`/`GITHUB_TOKEN`.

Tests (alle CLI, Mock nur `gh`):
- „`test_tests_im_diff_format_owner_stichtag`“ – falsches Parsen echter Bodies (Backticks mit Folgesatz, Codeblock, freie Zeile, Herkunft mit/ohne `##`), falsche Median-/Pool-Rechnung, Token des einen Owners beim nächsten oder Stichtag in Lokalzeit trennt still falsch.
- „`test_tests_im_diff_zaehlt_nicht`“ – Herkunft nur in Zeile 2, fehlende Wertzeile, Code +0, `closed` oder Dublette über zwei Owner verfälschen n.
- „`test_tests_im_diff_gh_fehler`“ – ein Fehler von `gh` (Suche, Konto, fehlendes Programm, Limit, ungültiger Stichtag) gibt eine Teil-Tabelle oder ein Token aus statt Abbruch mit Owner und Konto.
- „`test_tests_im_diff_timeout`“ – fehlendes `timeout=` hängt endlos, nicht abgefangenes `TimeoutExpired` gibt einen Traceback statt Owner und Konto.
- „`test_tests_im_diff_formatfehler`“ – ein geändertes `gh`-Format (fehlendes `nameWithOwner`, `number` als String, unbekannter `state`) ergibt still falsche Zahlen.

- [ ] **Step 1: Failing tests:**
  - `format_owner_stichtag`: Owner `beispiel-a:konto-a` (Repo `beispiel-a/alpha`: PR 1 merged `Herkunft: auto-feature` + `## Tests im Diff` + `` `Test +30 · Code +20 · Verhältnis 1.5` – Satz``, createdAt `2026-12-01T23:59:59Z`; PR 2 open `## Herkunft: auto-feature` + Codeblock `Test +10 · Code +10 · Verhältnis 1.0`, `2026-12-02T00:00:00Z`), Owner `beispiel-b:konto-b` (Repo `beispiel-b/beta`: PR 7 merged, freie Zeile `Test +40 · Code +10 · Verhältnis 4.0`, `2026-12-03T10:00:00Z`), Owner `beispiel-c` ohne Konto (Repo `beispiel-c/gamma`: PR 3 merged, Body beginnt mit einer Leerzeile, dann `Herkunft: auto-feature`, Wert `Test +5 · Code +10 · Verhältnis 0.5`, `2026-11-20T08:00:00Z`). Alle gezählten Bodies beginnen (nach optionalen Leerzeilen) mit der Herkunftszeile. `TZ=Pacific/Kiritimati`. Ohne Stichtag: gesamt n 4, Median `1,25`, gepoolt `85/50 = 1,70`; je Repo eine Zeile. Mit `--stichtag 2026-12-02`: gesamt vor n 2 (PR 1, 3; Median `1,00`, gepoolt `35/30 = 1,17`), ab n 2 (PR 2, 7; Median `2,50`, gepoolt `50/20 = 2,50`). Token-Strings nicht in stdout/stderr.
  - `zaehlt_nicht`: Owner x und y finden beide `beispiel-x/delta` PR 5 (zählt einmal); dazu Body mit Leerzeile + `Notiz` + `Herkunft: auto-feature` (nicht gezählt), Body ohne Wertzeile, Body mit `Code +0` (Spalte Code +0 = 1, n unverändert), PR `closed`. stderr nennt die Zahlen (1 geschlossen, 1 ohne Herkunft, 1 ohne Wertzeile, 1 Dublette).
  - `gh_fehler` (subTests): Suche von Owner 2 scheitert nach erfolgreichem Owner 1 mit Konto (Token ausgegeben, dann Fehler); Konto nicht angemeldet; `AGENT_STATS_GH` zeigt ins Leere; Owner mit genau 1000 Treffern; `--stichtag 2026-12-2`. Je Fall: Exit ≠ 0, stderr enthält Owner und Konto (bzw. „Stichtag“), stdout ohne `|`, kein Token-String, kein `Traceback`.
  - `timeout`: `haengen`, `AGENT_STATS_GH_TIMEOUT=1` → Dauer < 4 s, Exit ≠ 0, Owner in stderr, kein `Traceback`.
  - `formatfehler` (subTests): Eintrag ohne `repository.nameWithOwner`; `number` `"5"`; `state` `"draft"` → Exit ≠ 0, keine Tabelle.
- [ ] **Step 2:** Run, Rot.
- [ ] **Step 3: Implementieren** nach Spec 4.1 mit N1–N3, N8–N10, N12, P3, P8, P9: Umgebung je Aufruf kopieren (`dict(os.environ)`, `GH_TOKEN` nur dort setzen), `subprocess.run(..., timeout=t, capture_output=True, text=True)`, `TimeoutExpired`/`OSError` abfangen; alle Owner lesen, dann zählen, dann ausgeben; Zahlen zwei Nachkommastellen mit Komma; stderr-Zeilen: Treffer je Owner/Konto, „Nicht gezählt: …“. Docstring um Aufruf, Umgebung und die Grenzen (N12, P8).
- [ ] **Step 4:** Run, grün.
- [ ] **Step 5:** Commit `feat(agent-stats): tests-im-diff liest das Testverhältnis aus PR-Bodies`.

### Task 4: Doku

**Files:** Modify `auto-feature/SKILL.md` (Abschnitt „Agent-Statistik“: Werkzeugliste `:266-274`, `bewerte` `:268`, Spalten `:280`, Auswertung je Rolle `:288`), `README.md:18`

**Agent:** `sonnet-high` (Texte) · Rolle `TF1 Impl T4`

Tests: keine – Prosa; der Task-Review liest sie am Diff (TF1-D7).

- [ ] **Step 1:** Werkzeugliste: Punkt `python3 ~/.claude/skills/auto-feature/scripts/agent-stats.py tests-im-diff --owner <owner>[:<konto>] … [--stichtag YYYY-MM-DD]` mit Zweck (Testverhältnis aus `auto-feature`-PR-Bodies, n/Median/gepoolt/Code +0 je Repo und gesamt, vor/ab Stichtag), Abbruchverhalten (Fehler, Limit 1000) und Grenzen (Konto ohne Zugriff filtert still; `incomplete_results` nicht sichtbar).
- [ ] **Step 2:** `bewerte`: Feld `gekoppelt` (JSON-Ganzzahl ≥ 0 oder „–“), Beispiel ohne Rollenregel (die kommt mit TF2).
- [ ] **Step 3:** Spalten: `… | Fix-Runden | Status | gekoppelt`; Satz: Dateien mit 16 Spalten werden beim nächsten `add`/`import`/`bewerte` angehoben, alte Zeilen bekommen „–“. Auswertung je Rolle: `gekoppelt Σ` und `gekoppelt je Lauf (erhoben)`.
- [ ] **Step 4:** `README.md:18` (Zeile `auto-feature`): `tests-im-diff` bei den Fähigkeiten von `agent-stats.py` nennen.
- [ ] **Step 5:** Commit `docs(auto-feature): tests-im-diff und Spalte gekoppelt`.

## Verifikation (Hauptsession)

- Ganze Suite: `python3 auto-feature/scripts/test_agent_stats.py` und `cd security-audit && python3 -m pytest -q` (Repo ohne CI).
- Bestandsdaten: `summarize-all --repos ~/Projects` mit `alt.py` (origin/main) und neuem Skript, erste neun Spalten und „Messphasen“ gleich; im PR-Body nur das Ergebnis (Spec P1).
- Basiszeile: `tests-im-diff --owner schauersbergern:schauersbergern --owner manibase-ai:manibase-ai`, im PR-Body nur die Gesamtzeile (Spec P1, P12).

## Nachträge aus Plan-Review R1 (0/2/10), alles angenommen

Gehen den Tasks vor.

- **W1:** Task 1 prüft an `summarize`/`summarize-all` nur „erste neun Zellen = Literal“ und dass keine Zeile wegfällt. Die Assertion „neue Spalten zeigen ‚–‘ auf einer 16-Spalten-Datei“ gehört in Task 2 (`test_nach_version_gekoppelt_je_stand` bekommt zusätzlich eine 16-Spalten-Datei ohne Werte → beide neuen Spalten „–“).
- **W2:** Fixture korrigiert (PR 3 mit `· Verhältnis 0.5`, Herkunft bei allen gezählten Bodies). Erwartungen bleiben.
- **K1:** `add` in Task 1 mit `--tokens n/a`; Erwartung: erste neun Zellen gleich, Hinweis „Nicht ausgewertet: #…“ auf stderr.
- **K2:** Zuerst ein No-op-`import` auf dem unveränderten `ALT16` (kein neuer Agent) → Datei byte-gleich, 16 Spalten. Dann der Import mit neuem Agenten. „Alle Zeilen 17“ heißt: alle Zeilen im Agenten-Block; der Kopf außerhalb bleibt 16 (P2).
- **K3:** Zeilen unter dem zweiten Kopf in `ALT16` tragen Nummern, die im Block nicht vorkommen (ab 90).
- **K4:** Timeout-Test prüft Owner und Konto (Owner mit Konto).
- **K5:** `zaehlt_nicht` behält „Leerzeile + Notiz + Herkunft“ (nicht gezählt); PR 3 in `format_owner_stichtag` beginnt mit Leerzeile (gezählt) und fängt `splitlines()[0]`.
- **K6:** `test_tests_im_diff_timeout` bekommt subTests `AGENT_STATS_GH_TIMEOUT` = `nan`, `inf`, `0`, `-1`, `abc` mit funktionierendem Stub: Exit 0, Tabelle, stderr-Hinweis auf Standard 120 s, kein Traceback.
- **K7:** `STUB_DATEN` ist ein Dateipfad (JSON-Datei im Temp-Ordner); Shebang des Stubs mit `sys.executable`.
- **K8:** Task 1 ist Migration → `Impl T1`, `sonnet-xhigh`, Task-Review `sonnet-xhigh` (oben geändert). Task 2 bleibt `Impl-M T2`, Task 3 `Impl-V T3`.
- **K9:** Verifikation: Basiszeile gegen die Handstichprobe (22 PRs, Median 1,4) und die stderr-Zeile „Nicht gezählt“ prüfen; große Zahlen bei „ohne Herkunft“ oder „ohne Wertzeile“ untersucht die Hauptsession (nur Zählungen in den Bericht).
- **K10:** Datei ohne Standardkopf: `hebe_an` hebt die Datenzeilen an, es gibt keinen Kopf zum Anheben. Kein eigener Test (Bestand nicht belegt, Lesen zeigt es).

## Nachträge aus Plan-Review R2 (0/1/8), alles angenommen

Gehen allem Vorigen vor.

- **W1 je Repo prüfen:** `format_owner_stichtag` prüft ohne Stichtag zusätzlich `beispiel-a/alpha` n 2, Median 1,25, gepoolt 40/30 = 1,33; `beispiel-b/beta` 1 / 4,00 / 4,00; `beispiel-c/gamma` 1 / 0,50 / 0,50. Mit Stichtag: `beispiel-b/beta` „vor“ n 0 bzw. „–“ und `beispiel-c/gamma` „ab“ n 0 bzw. „–“ (Median und gepoolt „–“, kein Absturz bei `statistics.median([])`).
- **K1 Anhebung je Tabellenblock (ersetzt Spec N4/P2):** Jeder Block aufeinanderfolgender Tabellenzeilen, der mit einem Standardkopf (genau 16 Zellen = `SPALTEN_ALT`) beginnt, wird ganz angehoben: Kopf, Trennzeile, jede Zeile mit 16 Zellen. In Blöcken ohne Standardkopf nur `ist_datenzeile`-Zeilen mit 16 Zellen. So hat jede Agenten-Tabelle durchgehend 17 Spalten. Die D5-Fixture prüft beide Köpfe auf 17.
- **K2:** Die 16-Spalten-Zusatzdatei in Task 2 liegt ohne Stand-Stempel (Stand „unbekannt“) und erzeugt eine eigene Gruppe; die Erwartungen für Stand A/B bleiben.
- **K3:** Der `closed`-PR in `zaehlt_nicht` hat Herkunft und eine Wertzeile mit c > 0. Einstufungsreihenfolge (je PR genau ein Grund): Dublette, geschlossen, ohne Herkunft, ohne Wertzeile, Code +0.
- **K4:** Timeout-Werte-Matrix: `nan`, `0`, `abc` (je Guard einer).
- **K5:** `subprocess.run(..., text=True, encoding="utf-8")` für alle `gh`-Aufrufe; der Stub gibt Bodies mit `ensure_ascii=False` aus.
- **K6:** `Tests:`-Begründung von `test_alte_datei_import_zweimal`: „ohne `SPALTEN_ALT` findet `agenten_ende` den 16er-Kopf vor der Anhebung nicht, neue Zeilen landen in einer zweiten Tabelle; ein zweiter Import trägt doppelt ein; ein Import-Update überschreibt `gekoppelt`.“
- **K7:** Task 4 ergänzt in `auto-feature/SKILL.md:270` die gewarnten Prüfläufe um `Druckprobe`.
- **K8:** Task 1 Step 4: Beim Import-Update bleibt Spalte 17 stehen (Kürzung `:882` mit `len(SPALTEN)`). `test_alte_datei_import_zweimal` bekommt den Fall: `bewerte` setzt `gekoppelt` 3 auf die importierte Zeile, das Transkript wächst (Fortsetzung, Muster `Import.test_fortsetzung_nach_dem_import_aktualisiert_die_zeile`), erneuter `import` aktualisiert die Zeile, `gekoppelt` bleibt 3.

## Offene Review-Punkte

(noch keine)
