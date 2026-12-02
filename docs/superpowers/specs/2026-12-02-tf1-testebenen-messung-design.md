# TF1 Messung: Testverhältnis aus PR-Bodies und Spalte „gekoppelt“ · Design

- **Feature-File:** `docs/features/2026-12-02-testebenen.md`, Abschnitt TF1 (bindend: „Entschieden“; „Default“ übernommen, Abweichungen unter „Entscheidungen/Annahmen“)
- **Lauf:** `auto-feature`, autonom; Spec ohne Dialog, Review durch Opus-Subagenten
- **Branch/PR:** `skills/testebenen-messung` gegen `main`, erster Commit = Feature-File unverändert (8969c3a)

## 1. Ziel und Warum

Nikolaus will messen, ob die Regel aus TF2 (Testebenen, gekoppelte Tests) die Tests der `auto-feature`-Läufe verändert. Zwei Messgrößen:

1. **Testverhältnis je PR**, aus dem Abschnitt „Tests im Diff“, den jeder `auto-feature`-PR seit 27.11.2026 trägt. Heute liest das kein Werkzeug; eine Stichprobe von Hand ergab 22 PRs, Median 1,4. Der neue Unterbefehl `tests-im-diff` liefert den Wert vor und ab einem Stichtag (Merge von TF2).
2. **Gekoppelte Tests je Prüflauf**, als neue letzte Spalte „gekoppelt“ der Agent-Statistik, gesetzt per `bewerte`, ausgewertet je Rolle und Skill-Stand. Wann ein Lauf sie einträgt, regelt TF2.

**Nicht-Ziele:** keine A/B-Messphase (Feature-File „Nie“), keine Änderung an `messphasen`, keine Regel zum Eintragen von `gekoppelt` (TF2), kein Lesen anderer PR-Abschnitte.
**Anti-Ziele:** Bestehende Statistikdateien zählen nach dem Umbau anders; private Repo- oder Kundennamen landen in Testdaten, Commits oder PR-Body; eine teilweise Tabelle bei gescheiterter Suche täuscht Vollständigkeit vor.

## 2. Ansätze

| Ansatz | Abwägung | Urteil |
|---|---|---|
| **A: Unterbefehl `tests-im-diff` in `agent-stats.py`, `gh search prs` je Owner, Spalte 17 am Tabellenende** | ein Werkzeug, eine Doku; Spaltenindizes 0–15 bleiben, alte Zeilen lesbar; `gh` ist schon Voraussetzung der Skills | **gewählt** (Feature-File-Default) |
| B: eigenes Skript für PR-Bodies | zweites Werkzeug, zweite Doku-Stelle, eigene Tests | verworfen |
| C: `gh api graphql` mit Paginierung statt `gh search prs` | über 1000 Treffer möglich, aber Query-Pflege, mehr Code; 1000 sind bei 22 PRs weit weg, der Abbruch bei 1000 macht die Grenze sichtbar | verworfen |
| D: Zählung in vorhandener Spalte (etwa „betriebsrelevant“) oder Nebentabelle | keine Formatänderung, aber vermischt Bedeutungen bzw. braucht eigenen Parser | verworfen |

## 3. Andockpunkte (Ist → Soll)

Alle Pfade relativ zum Repo. Zeilennummern Stand `origin/main` 3ab323c.

### 3.1 `auto-feature/scripts/agent-stats.py`

| Stelle | Ist | Soll |
|---|---|---|
| Docstring `:1-20` | listet Unterbefehle | `tests-im-diff` mit Aufruf, Umgebungsvariablen `AGENT_STATS_GH`, `AGENT_STATS_GH_TIMEOUT` |
| `SPALTEN` `:34-36` | 16 Spalten | 17, letzte `"gekoppelt"`; dazu `SPALTEN_ALT = SPALTEN[:16]` |
| `ist_datenzeile` `:76-80` | `len(z) >= len(SPALTEN)` | `len(z) >= len(SPALTEN_ALT)`: 16 und 17 Zellen sind Daten (Verhalten für alte Dateien unverändert) |
| `agenten_ende` `:104-114` | Kopf = `zellen(z)[:len(SPALTEN)] == SPALTEN` | Kopf = erste 16 Zellen gleich `SPALTEN_ALT` (16- und 17-Spalten-Kopf) |
| neu: `hebe_an(zeilen)` | – | Upgrade 16 → 17 in der Zeilenliste (siehe 4.2), gibt zurück, ob etwas geändert wurde |
| `cmd_add` `:222-284` | neue Zeile 16 Werte | `hebe_an` vor dem Einfügen; neue Zeile mit `"–"` als 17. Wert; neue Datei mit 17-Spalten-Kopf |
| `lies_zeilen` `:302-320` | Dict ohne gekoppelt | Schlüssel `"gek"`: `int(c[16])` wenn 17. Zelle vorhanden und rein aus Ziffern, sonst `None` |
| `auswertung` `:323-350` | 9 Spalten | dieselben 9 Spalten unverändert, dahinter `gekoppelt Σ` und `gekoppelt je Lauf (erhoben)` (4.3) |
| `cmd_summarize`, `cmd_summarize_all` `:353`, `:518` | nutzen `auswertung` | unverändert; `--nach-version` zeigt die neuen Spalten je Skill-Stand automatisch |
| `messphasen` `:458` | – | **unverändert** |
| `cmd_import` `:816-922` | `werte` 15 Einträge, Kürzung `[:len(SPALTEN)]` `:882` | `hebe_an` direkt nach dem Einlesen (geschrieben wird nur, wenn ohnehin geschrieben wird); neue Zeilen mit `"–"` als 17. Wert; beim Aktualisieren bleibt Spalte 17 stehen (Urteilsspalte) |
| `BEWERTBAR` `:928`, `cmd_bewerte` `:931-972` | 4 Felder | Feld `gekoppelt` → Spalte 16, mit Typprüfung (4.4); `hebe_an` vor dem Schreiben |
| neu: `cmd_tests_im_diff` + Parser in `main()` `:975-1040` | – | 4.1 |

### 3.2 `auto-feature/scripts/test_agent_stats.py`

73 Tests, Ebene: CLI per Subprozess (`lauf()`), Fixtures in Temp-Verzeichnissen. Die neuen Tests bleiben auf dieser Ebene; `gh` ersetzt ein Stub-Programm, das der Test schreibt und über `AGENT_STATS_GH` einsetzt (kein Netz).

### 3.3 `auto-feature/SKILL.md`, Abschnitt „Agent-Statistik“

- Werkzeugliste (`:266-274`): neuer Punkt `tests-im-diff` mit Aufruf und Zweck.
- `bewerte` (`:268`): Feld `gekoppelt` (Ganzzahl ≥ 0 oder „–“).
- Spaltenliste (`:280`): `… | Status | gekoppelt`, mit Satz zu alten Dateien (16 Spalten, Anhebung beim nächsten Schreiben).
- Rollen (`:275`) und Eintragsregel: unverändert, kommen mit TF2.

## 4. Verhalten im Einzelnen

### 4.1 `tests-im-diff`

Aufruf: `agent-stats.py tests-im-diff --owner <owner>[:<konto>] [--owner …] [--stichtag YYYY-MM-DD]`

1. `--owner` mindestens einmal (sonst argparse-Fehler). Der Teil vor dem ersten `:` ist der Owner (nicht leer), der Rest das Konto (leer = kein Konto). `--stichtag` muss ein gültiges Datum `YYYY-MM-DD` sein, sonst Abbruch vor jedem `gh`-Aufruf.
2. Programm: `AGENT_STATS_GH` (Standard `gh`). Jeder `gh`-Aufruf mit Timeout `AGENT_STATS_GH_TIMEOUT` Sekunden (Standard 120).
3. Je `--owner` in der Reihenfolge der Angabe:
   - Mit Konto: `gh auth token --user <konto>`; Exit ≠ 0, Timeout, fehlendes Programm oder leere Ausgabe → **Fehler**. Das Token geht nur als `GH_TOKEN` in die Umgebung der Suche dieses Owners, nie in eine Ausgabe.
   - Suche: `gh search prs "Tests im Diff" --owner <owner> --limit 1000 --json repository,number,state,createdAt,body`. Exit ≠ 0, Timeout, fehlendes Programm, kein JSON-Array → **Fehler**. Genau 1000 (oder mehr) Einträge → **Fehler** „Limit 1000 erreicht, Ergebnis unvollständig“.
   - Je Eintrag Pflichtfelder: `repository.nameWithOwner` (String), `number` (Ganzzahl), `state` (String), `createdAt` (ISO-8601, als UTC lesbar). Fehlt eines oder hat den falschen Typ → **Fehler** (Format von `gh` hat sich geändert). `body` darf `null` sein und gilt dann als leer.
   - **Fehler** heißt: Meldung auf stderr mit Owner und Konto (`Konto: aktives gh-Konto`, wenn keins angegeben) und der ersten Zeile von `gh`-stderr, Exit-Code 1, **keine Tabelle**, auch nicht für schon gelesene Owner. Alle Suchen laufen, bevor irgendetwas ausgegeben wird.
4. Zählen (nach Lesen aller Owner):
   - Schlüssel `(nameWithOwner.lower(), number)`; jeder weitere Fund desselben Schlüssels ist eine Dublette.
   - `state` (Kleinschreibung) `closed` → nicht gezählt („geschlossen, nicht gemergt“). `open` und `merged` zählen.
   - Herkunft: die erste Zeile des Bodies, die nach `strip()` nicht leer ist, passt auf `^#*\s*Herkunft:\s*auto-feature\s*$`. Sonst nicht gezählt.
   - Wert: erster Treffer von `Test \+(\d+)\s*·\s*Code \+(\d+)\s*·\s*Verhältnis` im ganzen Body (Backticks, Codeblock, freie Zeile gleichermaßen). Kein Treffer → nicht gezählt („ohne Wertzeile“). Der Verhältnis-Text wird nicht gelesen.
   - Code +0 → zählt als „Code +0“, geht in Median und gepooltes Verhältnis nicht ein.
   - Sonst Verhältnis = t / c.
   - Zeitraum mit `--stichtag`: Datum von `createdAt` in UTC < Stichtag → „vor“, sonst „ab“.
5. Ausgabe (stdout), Markdown-Tabelle:
   `| Repo | Zeitraum | n | Median Verhältnis | gepoolt (Σ Test / Σ Code) | Code +0 |`
   - Je Repo mit mindestens einem gezählten PR (n oder Code +0) eine Zeile je Zeitraum, nach Repo-Name sortiert, dann `gesamt`. Ohne `--stichtag` Zeitraum `alle`, mit Stichtag je Repo und gesamt zwei Zeilen `vor <d>` und `ab <d>`.
   - Zahlen mit zwei Nachkommastellen und Komma (wie die übrige Ausgabe des Skripts); n = 0 → „–“.
   - stderr: eine Zeile „Nicht gezählt: a geschlossen, b ohne Herkunft auto-feature, c ohne Wertzeile, d Dubletten.“ Ist gar kein PR gezählt, zusätzlich ein Hinweis; Exit 0 mit Tabelle (gesamt n = 0).

### 4.2 Anhebung 16 → 17 Spalten (`hebe_an`)

- Kopfzeile: Tabellenzeile, deren erste 16 Zellen `SPALTEN_ALT` sind und die genau 16 Zellen hat → `zeile_md(SPALTEN)`. Die direkt folgende Trennzeile (alle Zellen aus `-` und `:`) mit 16 Zellen → `zeile_md(["---"] * 17)`.
- Datenzeile (`ist_datenzeile`) mit genau 16 Zellen → `zeile_md(zellen(z) + ["–"])`. Zeilen mit 17 oder mehr Zellen bleiben, wie sie sind.
- Läuft nur in `add`, `import` und `bewerte`, und nur, wenn der Befehl ohnehin schreibt (bei Abbruch oder „Nichts Neues zu importieren“ bleibt die Datei byte-gleich).
- Marke `agent-stats:importiert` und Auswertungsblock bleiben unberührt; `agenten_ende` findet den angehobenen Kopf.

### 4.3 Auswertung

Je Gruppe (Rolle, Agent-Typ) über die Zeilen mit `gek` ≠ `None`: `gekoppelt Σ` = Summe, `gekoppelt je Lauf (erhoben)` = Summe / Anzahl mit zwei Nachkommastellen und `(<m> von <n>)`. Ohne Zeile mit Wert beide „–“ (nicht 0). Die ersten neun Spalten bleiben Zeichen für Zeichen, wie sie sind.

### 4.4 `bewerte` mit `gekoppelt`

- Gültig: JSON-Ganzzahl ≥ 0 (`type(v) is int`, also kein Boolean, kein `2.0`) oder der String „–“ (Gedankenstrich U+2013).
- Ungültig (negativ, Dezimalzahl, String wie `"3"`, Boolean, `null`): Meldung mit Eingabezeile, Exit ≠ 0, Datei byte-gleich; die Prüfung liegt in der Lese-Schleife, also vor jedem Schreiben.
- Geschrieben wird nur Spalte 17 der genau einen adressierten Zeile (bestehende Adressierung `nr`/`tf`/`rolle`).

## 5. Testebenen

Eine Ebene: die CLI von `agent-stats.py` per Subprozess, wie alle 73 vorhandenen Tests. Systemgrenze ist `gh` (fremdes Programm, Netz): Stub per `AGENT_STATS_GH`. Kein Test ruft interne Funktionen auf oder mockt eigene Module.

Der Stub gibt die Daten eines Owners nur heraus, wenn `GH_TOKEN` zum Konto dieses Owners passt; damit prüft der Test zu TF1-D1 nebenbei, dass das Token je Owner gesetzt wird (sonst liefert ein Lauf mit zwei Konten still zu wenige PRs).

## 6. Abnahmekriterien (DoD aus dem Feature-File)

- **TF1-D1** [Test] Aus Stub-Bodies im echten Format zeigt `tests-im-diff` je Repo und gesamt n, Median und gepooltes Verhältnis. Echtes Format: Überschrift `## Tests im Diff`, Wert in Backticks mit Folgesatz, im Codeblock oder als freie Zeile, Dezimalpunkt, Herkunft mit und ohne `##`. Mit `--stichtag` getrennt in vor und ab, ein PR am Stichtag (UTC, 00:00:00Z) zählt zu „ab“, einer um 23:59:59Z am Vortag zu „vor“.
- **TF1-D2** [Test] Nicht gezählt: Body ohne Herkunft `auto-feature` in der ersten nicht leeren Zeile (auch: Herkunft erst in Zeile 2), ohne Wertzeile, mit Code +0 (als Anzahl ausgewiesen), geschlossener, nicht gemergter PR. Derselbe PR über zwei Owner zählt einmal.
- **TF1-D3** [Test] Meldet der `gh`-Stub einen Fehler, ein nicht angemeldetes Konto, fehlt das Programm, oder liefert er so viele Treffer wie das Limit: Exit ≠ 0, Owner und Konto in der Meldung, keine Tabelle, auch nicht, wenn ein vorheriger Owner schon gelesen war.
- **TF1-D4** [Test] `bewerte` mit `gekoppelt` als negative Zahl, Dezimalzahl (auch `2.0`), String (auch `"3"`) oder Boolean schreibt nichts und meldet den Fehler. Ein gültiger Wert oder „–“ landet in Spalte „gekoppelt“ genau der adressierten Zeile.
- **TF1-D5** [Test] Eine Datei mit 16 Spalten liefert in `summarize` und `summarize-all` dieselben Zahlen wie vor dem Umbau (erwartete Werte aus dem Skript auf `origin/main` erzeugt; Zusage nach außen laut Feature-File „Was nicht brechen darf“). Nach `add`, `import` oder `bewerte` hat ihre Tabelle durchgehend 17 Spalten, alle alten Zeilen zählen weiter, und ein zweiter `import` erkennt schon eingetragene Agenten.
- **TF1-D6** [Test] `summarize-all --nach-version` zeigt „gekoppelt“ je Rolle und Skill-Stand; Rollen ohne Wert zeigen „–“, nicht 0.
- **TF1-D7** [Code] Abschnitt „Agent-Statistik“ in `auto-feature/SKILL.md` nennt `tests-im-diff` mit Aufruf, das Feld `gekoppelt` bei `bewerte` und die Spalte in der Spaltenliste.

Zusätzlich in der Verifikation (Hauptsession, kein Unit-Test): `summarize-all --repos ~/Projects` mit dem Skript von `origin/main` und dem neuen Skript auf den echten Dateien; die ersten neun Spalten und der Abschnitt „Messphasen“ müssen gleich sein. Danach die Basiszeile für den PR-Body (Feature-File „Auslieferung“).

## 7. Entscheidungen/Annahmen

1. **Programmpfad und Timeout:** `AGENT_STATS_GH` (Standard `gh`), `AGENT_STATS_GH_TIMEOUT` (Standard 120 s je Aufruf). Grund: Teststub ohne PATH-Manipulation; eine hängende Suche darf den Befehl nicht endlos blockieren.
2. **Zustände:** `open` und `merged` zählen, nur `closed` nicht (Feature-File: „geschlossene, nicht gemergte PRs zählen nicht“). Offene PRs sind die jüngsten und für „ab Stichtag“ nötig.
3. **Erster Treffer der Wertzeile** im ganzen Body (Feature-File: „irgendwo im Body“). Ein Body mit zwei Wertzeilen ist bisher nicht bekannt.
4. **Unbekanntes Eintragsformat von `gh` ist ein Fehler**, kein Überspringen: Ein stilles Überspringen ergäbe falsche Zahlen ohne Hinweis.
5. **Ausgabe:** Markdown-Tabelle mit Komma-Dezimalen wie `summarize`; die übersprungenen PRs als Anzahl auf stderr, damit nichts still wegfällt.
6. **`add` bekommt keine Option `--gekoppelt`.** Das Feature-File nennt nur `bewerte`; Handeinträge setzen das Feld per `bewerte`. Die Skill-Texte von `security-audit` und `fix-findings` (Prüfung in `security-audit/scripts/test_skill_text.py`) bleiben unberührt.
7. **Anhebung nur für Zeilen mit genau 16 Zellen**, Neuschreiben per `zeile_md` (wie `bewerte`/`import` es für berührte Zeilen schon tun). Zeilen mit mehr Zellen sind Handformat und bleiben stehen; ihre 17. Zelle zählt nur, wenn sie rein aus Ziffern besteht.
8. **„–“ nur als Gedankenstrich U+2013**, wie überall in den Statistikdateien; ein ASCII-`-` ist ungültig.
9. **Literale Erwartungswerte in TF1-D5** sind zulässig: Sie sind die Zusage „dieselben Zahlen wie vor dem Umbau“ aus dem Feature-File.
10. **Eintragsregel für `gekoppelt`** (welche Rolle wann) kommt mit TF2; TF1 dokumentiert nur Befehl, Feld und Spalte.

## 8. Nachträge aus Spec-Review R1 (0/3/11), alles angenommen

Diese Nachträge gehen den Abschnitten 3–7 vor.

- **N1 (W1) Timeout-Test.** Zu TF1-D3 kommt der Fall „`gh` hängt“: Stub mit `exec sleep 5`, `AGENT_STATS_GH_TIMEOUT=1`, Befehl endet in < 4 s mit Exit ≠ 0, Owner und Konto in der Meldung, kein Traceback, keine Tabelle (Vorbild `test_agent_stats.py:360-371`). Ungültiger Wert in `AGENT_STATS_GH_TIMEOUT` → Standard 120 s mit Hinweis auf stderr (wie `git()` `:140`).
- **N2 (W2) Formatfehler-Test.** Zu TF1-D3 kommt ein Stub-Eintrag ohne `repository.nameWithOwner` und einer mit `number` als String: Exit ≠ 0, keine Tabelle. Ein `state` außer `open`, `merged`, `closed` ist ebenfalls Formatfehler.
- **N3 (W3) Token je Owner.** TF1-D1 bekommt den gemischten Fall `--owner a:ka --owner b:kb --owner c` (c ohne Konto). Der Stub gibt die Daten eines Owners mit Konto nur bei passendem `GH_TOKEN` heraus und die eines Owners ohne Konto nur, wenn `GH_TOKEN` fehlt (bzw. dem Wert aus der Testumgebung entspricht). Die neuen Tests nehmen `GH_TOKEN` und `GITHUB_TOKEN` aus der geerbten Umgebung. In den Fällen zu TF1-D3 steht der Token-String des Stubs weder in stdout noch in stderr. Umsetzung: Umgebung je Aufruf kopieren, nie `os.environ` ändern.
- **N4 Anhebung vollständig.** `hebe_an` hebt im Agenten-Block (Kopf bis Blockende, `agenten_ende`) **jede** Tabellenzeile mit 16 Zellen an, auch Zeilen mit Nummern wie „14b“, die `ist_datenzeile` nicht als Daten zählt; außerhalb des Blocks nur Zeilen mit `ist_datenzeile`. So hat die Tabelle durchgehend 17 Spalten (Feature-File). Die Zahlen ändert das nicht.
- **N5 Reihenfolge in `bewerte`.** `hebe_an` läuft vor dem Zugriff `c = zellen(…)[:len(SPALTEN)]` (`:966`). Der Fall `bewerte` in TF1-D5 setzt `gekoppelt` auf einer alten Zeile mit 16 Zellen.
- **N6 Zählweise.** Die neue Spalte ist die **17. Spalte (Index 16)**; „Spalte 16“ in 3.1 meint den Index.
- **N7 Dubletten-Auswahl.** `urteile` in `cmd_summarize_all` (`:545`) zählt Zeilen mit `gek` mit (Bestandsdateien unverändert, weil dort `gek` fehlt).
- **N8 Meldung bei `gh`-Fehler:** alle Zeilen von `gh`-stderr, einzeilig zusammengefügt, gekürzt auf 300 Zeichen (der Grund steht oft erst in Zeile 2).
- **N9 Ziffern:** 17. Zelle nur per `re.fullmatch(r"[0-9]+", …)` als Zahl (kein `isdigit`, „²“ ließe `int()` abstürzen).
- **N10 Stichtag:** `--stichtag 2026-12-2` → Abbruch vor `gh` (Fall in TF1-D3). Prüfung per `dt.date.fromisoformat` plus Format `\d{4}-\d{2}-\d{2}`.
- **N11 TF1-D4** prüft zusätzlich `null`.
- **N12 Grenze dokumentieren:** `gh search prs --json` gibt `incomplete_results` der Search-API vermutlich nicht weiter; eine serverseitig abgebrochene Suche wäre still unvollständig. Steht im Docstring und in SKILL.md als Grenze (Verdacht, nicht belegt).
- **N13 (aus TF2-Spec-Review) `Druckprobe` in `PRUEFROLLEN`** (`:298`), damit `summarize` unbewertete Druckproben meldet.

## 9. Nachträge aus Spec-Review R2 (0/1/11), alles angenommen

Gehen §3–§8 vor.

- **P1 (W1) Keine Repo-Namen nach außen.** Ausgaben mit Repo-Namen (`summarize-all`-Tabelle „Repo“, Dateipfade auf stderr, `tests-im-diff` je Repo) bleiben in der Session. PR-Body und Abschlussbericht enthalten nur: Vergleichsergebnis (gleich/ungleich, Zahl der Dateien und Läufe) und die Gesamtzeile von `tests-im-diff`.
- **P2 (K1) Köpfe außerhalb des Blocks** bleiben unverändert (N4 gilt nur für den Agenten-Block); D5-Fixture enthält einen zweiten Standardkopf außerhalb des Blocks mit 16-Zellen-Zeilen darunter und eine Zeile mit Nummer „14b“ im Block.
- **P3 (K2) Timeout-Wert:** gültig nur endlich und > 0 (`math.isfinite`), sonst Standard 120 s mit Hinweis auf stderr. Ersetzt „wie `git()`“ in N1.
- **P4 (K3)** Stichtag-Test setzt `TZ` auf eine Zone fern von UTC (z. B. `Pacific/Kiritimati`); Datum aus `createdAt` in UTC, nie `astimezone()` ohne Zone.
- **P5 (K4)** D1-Fixture enthält einen `open`-PR, der zählt.
- **P6 (K5)** Ein D3-Fall: Konto mit erfolgreichem `auth token`, danach scheiternde Suche; Token-String weder in stdout noch stderr.
- **P7 (K6)** Testhelfer für `tests-im-diff` setzt `AGENT_STATS_GH` immer (Standard: nicht vorhandener Pfad).
- **P8 (K7)** Grenze dokumentieren: Ein Konto ohne Zugriff (auch SSO) filtert private Repos still weg. stderr nennt je Owner und Konto die Trefferzahl.
- **P9 (K8)** Meldung ohne Konto: „Konto: keins angegeben (gh-Umgebung)“.
- **P10 (K9)** Fehlerfälle zu D4 auf einer Datei mit 16 Spalten: byte-gleich danach.
- **P11 (K10)** Doku zusätzlich: `auto-feature/SKILL.md:288` (Spalten der Auswertung um die zwei neuen) und `README.md:18` (Fähigkeiten von `agent-stats.py` um `tests-im-diff`).
- **P12 (K11)** Ist ein Konto lokal nicht angemeldet, steht die Basiszeile unter „Offene Review-Punkte“, nicht geschätzt.

## 10. Offene Review-Punkte

(noch keine)
