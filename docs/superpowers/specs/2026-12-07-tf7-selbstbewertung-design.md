# TF7 Selbstbewertung der Hauptsession messen – Design

Feature-File: `docs/features/2026-12-05-pruefen-statt-vertrauen.md`, Abschnitt „TF7“ (bindend) und Abschnitt 0. Basis: Branch `skills/abnahme` (TF6, `d6321fc`), gestapelt. Zeilen beziehen sich auf `d6321fc`; die Zeilen im Feature-File sind veraltet.

## 1. Ziel und Warum

Die Hauptsession von `auto-feature` schreibt Spec und Plan und urteilt dann selbst über die Befunde dagegen, ebenso über die Berichte der Härtung. Wie oft sie dabei zu Unrecht ablehnt oder offen lässt, misst heute niemand. TF7 misst es am einzigen unabhängigen Prüfer danach, dem PR-Review: Bestätigt `pr-review-loop` einen Befund, den die Hauptsession in B, D oder E2 abgelehnt oder offen gelassen hat, bekommt er die Folgezeile `Früher:`. Die Statistik zählt diese Befunde in einer neuen Spalte `frueher`. `summarize-all` zeigt die Quote, ab 20 geprüften PRs fällt die Entscheidung des Users.

**Nicht-Ziele:**
- kein zweites Modell, kein Codex (Entschieden)
- keine Änderung am Urteil der Hauptsession in `auto-feature` selbst; TF7 misst nur
- keine rückwirkende Erhebung für PRs, die vor TF7 geprüft wurden

## 2. Ansätze

- **A (gewählt): Abgleich in Schritt 3 von `pr-review-loop` durch den Thread, Zählung je Reviewer-Zeile.** Der Thread hat in Schritt 3 PR-Body, Spec und Plan schon im Kontext (Schritt 1 liest sie) und bestätigt ohnehin jeden Befund. Die Zählung je Reviewer-Zeile folgt dem Vorbild `gekoppelt`.
- **B: Abgleich durch die Reviewer.** Verworfen: Die Reviewer würden auf frühere Ablehnungen gelenkt (Anker-Effekt), und ein Reviewer-Befund ist vor Schritt 3 nicht bestätigt.
- **C: eigene Zeile je PR statt Feld je Reviewer.** Verworfen: neue Rolle, neue Mechanik; `bewerte` und die Anhebung haben das Vorbild `gekoppelt` schon.

## 3. Andockpunkte (Ist → Soll)

| Datei | Ist (`d6321fc`) | Soll |
|---|---|---|
| `auto-feature/scripts/agent-stats.py` `SPALTEN` `:58-62` | 17 Spalten, `SPALTEN_ALT` = 16 | 18 Spalten, letzte `frueher`; Standardkopf 17 als eigene Konstante (§ 4.4) |
| `agent-stats.py` `hebe_an` `:186-210`, Aufrufer `cmd_add` `:326`, `cmd_import` `:944`, `cmd_bewerte` `:1057` | hebt 16 → 17 | hebt Datenzeilen mit 16/17 Zellen außerhalb von Fremdkopf-Blöcken auf 18, Standardköpfe auf `SPALTEN` (§ 4.4) |
| `agent-stats.py` `cmd_add` `:361-365`, `cmd_import` `:1018`, `agenten_ende` `:157-170` | neue Zeile mit 17 Zellen; Zieltabelle über das Präfix der 16 Standardspalten (erster Treffer) | 18 Zellen (`frueher` „–“); Ziel ist der erste Standardkopf, kein Schreiben in einen Block mit Fremdkopf (§ 4.4) |
| `agent-stats.py` `lies_zeilen` `:414-434` | liest `gekoppelt` aus `c[16]`, `angenommen` gar nicht | liest zusätzlich `frueher` aus `c[17]` und `angenommen` aus `c[12]`, beide nur reine Ziffern |
| `agent-stats.py` `BEWERTBAR` `:1050`, `cmd_bewerte` `:1053-1101` | Feld `gekoppelt`, Typprüfung | Feld `frueher` mit derselben Typprüfung, Fremdkopf-Abbruch und Nenner-Prüfung (§ 4.5) |
| `agent-stats.py` `cmd_summarize` (Warnungen `:484-490`) | warnt vor Prüfläufen ohne `bewerte` | warnt zusätzlich vor `Review R1`-Zeilen ohne `frueher` bei `Herkunft: auto-feature` (§ 4.5a) |
| `agent-stats.py` `cmd_summarize_all` `:637-717`, `messphasen` `:577-634` | Abschnitt „Messphasen“, kein PR-Bezug | Block „Selbstbewertung“ nach den Messphasen (§ 4.6); Herkunft je Datei aus dem Kopf |
| `auto-feature/scripts/test_agent_stats.py` | Tests für 16 → 17 und `gekoppelt` | Tests nach § 6 |
| `pr-review-loop/SKILL.md` Schritt 3 `:157-166` | bestätigen, verwerfen, Verdacht | Abgleich bei `Herkunft: auto-feature` (§ 4.1) |
| `pr-review-loop/SKILL.md` Format der Befundliste `:256-269` | Folgezeilen `Szenario:`, `Erwartet:`, `Klasse:` | Folgezeile `Früher:` (§ 4.2) |
| `pr-review-loop/SKILL.md` Agent-Statistik `:292-293` | `bewerte` mit `gekoppelt`; „Auswertung“ holt Warnungen nach | Bullet `frueher` mit Zählregel und Rollen (§ 4.3); die neue Warnung gehört zu den nachzuholenden (§ 4.5a) |
| `fix-findings/SKILL.md` Ablauf 2 `:90-94`, Entscheidungstabelle `:146-155` | kennt `Früher:` nicht | `Früher:` als Teil des Befunds (§ 4.2) |
| `auto-feature/SKILL.md` Agent-Statistik `:439-475` | 17 Spalten, `gekoppelt` | Spaltenliste mit `frueher`, Bullet zur Spalte, `bewerte`-Feld, `summarize-all`-Block (§ 4.7) |
| `auto-feature/SKILL.md` Abschlussbericht `:429` | Abschnitt „Messphasen“ | dazu Block „Selbstbewertung“; „Entscheidung des Users fällig“ als offene Entscheidung |
| `README.md` `:18` | „Spalte `gekoppelt`“ | „Spalten `gekoppelt` und `frueher`“, Selbstbewertung in `summarize-all` |

## 4. Verhalten

### 4.1 Abgleich in Schritt 3 von `pr-review-loop`

- **Wann:** nur bei PRs mit `Herkunft: auto-feature` (Erkennung wie in „Prüftiefe nach PR-Art“), nur für **bestätigte** Befunde, nicht für Verdachte und verworfene. **Erst bestätigen oder verwerfen, dann abgleichen:** Der Abgleich ändert weder das Urteil noch die Priorität (kein Anker-Effekt beim Thread). In jeder Runde gilt er für die neuen Befunde dieser Runde.
- **Umfang: die Quellen dieser Tabelle, Urteile der Hauptsession zu Spec, Plan und PR-Body** (Feature-File: „in B, D oder E2“; die Phasenbuchstaben stehen nicht im Skill `pr-review-loop`, dort gilt die Tabelle). Task-Review- und Abnahme-Befunde in „Offene Review-Punkte“ zählen über diese Zeile als „offen“ (Review R1-4). Die Quellen und ihre Klasse:

  | Quelle | Klasse |
  |---|---|
  | Spec und Plan, Review-Abschnitte („Spec-Review R<r>“, „Plan-Review R<r>“ bzw. die eingearbeiteten Abschnitte): ein Befund, den die Hauptsession mit Grund abgelehnt hat | abgelehnt |
  | Spec, „Entscheidungen/Annahmen“: eine Entscheidung der Hauptsession, die den Fehler bewusst in Kauf nimmt (nicht: eine Wiedergabe von „Entschieden“ aus dem Feature-File oder eine Entscheidung des Users) | abgelehnt |
  | Plan, „Review Focus“: ein Punkt, den der Plan mit „trifft nicht zu“ beantwortet | abgelehnt |
  | PR-Body, „Härtungsdurchgang“: eine Frage mit „trifft nicht zu“ oder eine gemeldete Lücke, die die Hauptsession verworfen hat | abgelehnt |
  | PR-Body, „Reasoning-Weg“, Review-Verlauf B/D: ein Befund „abgelehnt mit Grund“ | abgelehnt |
  | Spec und Plan „Offene Review-Punkte“, Spec „Grenzen“, PR-Body „Offene Review-Punkte“ und offene Lücken der Härtung | offen |

  Nicht dazu gehören Task-Review- und Abnahme-Ergebnisse (E3) als solche (ein Eintrag unter „Offene Review-Punkte“ zählt über diese Zeile als „offen“), verworfene Ansätze (Designwahl, kein Befund) und Befunde, die angenommen, aber nicht umgesetzt wurden. Das ist ein Umsetzungsfehler und keine Selbstbewertung.
- **Vorrang:** Steht derselbe Punkt in einer Quelle „abgelehnt“ und in einer Quelle „offen“, gilt „offen“. Der User hat ihn dann als offen gesehen, und TF7-D6 betrifft Ablehnungen, die er nicht sieht.
- **Treffer:** Die Quelle nennt **dasselbe Szenario (Auslöser) und denselben Schaden** wie der bestätigte Befund. Derselbe Bereich oder dieselbe Klasse allein reicht nicht. **Ausnahme für „trifft nicht zu“** (Review Focus, Härtungsfrage): Diese Quellen urteilen über eine ganze Klasse und nennen keinen Auslöser. Ein Treffer liegt vor, wenn der Befund unter den Punkt fällt und den Begründungssatz der Quelle widerlegt (Beispiel: „Sperren – trifft nicht zu: keine Sperre“ gegen einen bestätigten Deadlock).
- **Folgezeile:** `Früher: abgelehnt <Quelle>` bzw. `Früher: offen <Quelle>`. `<Quelle>` nennt das Dokument, den Abschnitt und den Punkt selbst: seine ID (z. B. „Spec, Spec-Review R1 W3“, „Plan, Review Focus 5“) oder, ohne ID, ein kurzes Zitat. So lässt sich das Urteil nachprüfen.
- Ohne Treffer entfällt die Zeile.

### 4.2 Folgezeile `Früher:` und `fix-findings`

- Im Befundformat folgt nach `Klasse:` die Zeile `Früher: abgelehnt <Quelle>` bzw. `Früher: offen <Quelle>`, gleich eingerückt, nur bei Treffer.
- `fix-findings` liest `Früher:` als Teil des Befunds. Eine frühere Ablehnung der Hauptsession ist für sich kein Beleg für „abgelehnt mit Beleg“. Der Fixer prüft am Code wie bei jedem Befund. Lehnt er erneut ab, nennt die Entscheidungstabelle die frühere Quelle in der Spalte „Begründung / Beleg“.

### 4.3 Zählung in `bewerte` (`pr-review-loop`)

- **`frueher`:** Zahl der ausgelieferten Befunde dieses Reviewers mit `Früher: abgelehnt` (JSON-Ganzzahl ≥ 0). `Früher: offen` zählt nicht. Die Entscheidung, die TF7 vorbereitet (TF7-D6), betrifft nur Ablehnungen. Offene Punkte hat die Hauptsession dem User schon vorgelegt.
- **`angenommen` in Zeilen mit `frueher`:** die Zahl der ausgelieferten Befunde dieses Reviewers, als Ganzzahl. Freitext wie „8/8“ oder „11 bestätigt“ ist dort nicht mehr zulässig. Der Bullet nennt das als Bruch der bisherigen, losen Bedeutung.
- **Zählregeln für beide Felder:**
  - **Ausgeliefert** heißt: ein bestätigter Befund mit eigener ID `R<r>-<k>`, in der Liste an den Fixer oder als User-Entscheidung verschickt. Nicht dazu gehören `Verdacht (nicht belegt)`, `Verworfen` und CI- oder Konflikt-P1 (kein Reviewer). Ein wegen Stillstand zurückgehaltener Befund zählt nicht, auch nicht bei späterem Versand: Stillstand tritt frühestens in Runde 3 ein, die Liste enthält nur Delta-Befunde oder erneut verschickte Befunde (Review R1-2). Das weicht vom Default „bestätigte Befunde“ des Feature-Files ab: Ein bestätigter, aber nie ausgelieferter Befund erreicht weder Fixer noch User (Entscheidung 2).
  - Jeder Befund zählt höchstens einmal, bei dem Reviewer, dessen Befund ausgeliefert wird.
  - Ein erneut verschickter Befund („nicht behoben“, „Ablehnung nicht überzeugend“) zählt in der Folgerunde nicht erneut.
- **Mit Wert:** In PR-Dateien mit `Herkunft: auto-feature` bekommen die Zeilen `Review R1 <Fokus>` einen Wert, auch 0.
- **„–“:**
  - `Delta-Review R<r>`: Delta-Befunde betreffen fast nur Fix-Code, der nie „früher“ sein kann, und würden den Nenner verzerren.
  - `Repro`
  - alle Zeilen in Dateien mit `Herkunft: sonst`
  - alle Zeilen in `auto-feature`-Läufen, dort entsteht der Wert nie

### 4.4 18. Spalte und Anhebung

- `SPALTEN` bekommt `frueher` als 18. Spalte. Für den Standardkopf mit 17 Spalten kommt eine eigene Konstante dazu.
- **Begriffe:**
  - **Tabellenblock:** zusammenhängende Zeilen, die mit `|` beginnen.
  - **Kopf:** die Tabellenzeile direkt vor einer Trennzeile (`| --- | … |`). Der **Block einer Zeile** reicht vom letzten Kopf darüber im selben Tabellenblock bis vor den nächsten Kopf. Eine Zeile ohne Kopf darüber ist kopflos.
  - **Datenzeile:** eine Zeile mit mindestens 16 Zellen, deren erste Zelle mit einer Ziffer beginnt. Eine Zeile wie „14b“ oder „14c“ ist also Datenzeile und kein Kopf. Das Prädikat gilt nur für Block-Status und Anhebung; `ist_datenzeile` (ganze erste Zelle aus Ziffern, Grundlage für `int(...)` beim Nummerieren und Lesen) bleibt unverändert.
  - **Standardkopf:** ein Kopf, dessen Zellen genau `SPALTEN[:16]`, `SPALTEN[:17]` oder `SPALTEN` sind.
  - **Fremdkopf:** ein anderer Kopf, der mit den 16 Standardspalten beginnt (Handformat mit eigener Spalte) oder unter dem Datenzeilen stehen. Andere Köpfe (Threads, Auswertung, Runden, Liste) sind weder Standard noch fremd. Unter ihnen stehen keine Datenzeilen, also ändert und blockiert sie nichts.
- **`hebe_an`** wirkt nur im Speicher, wie bisher:
  - Ein Standardkopf wird zu `SPALTEN`, seine Trennzeile zu 18 × `---`, auch mitten in einem Tabellenblock.
  - Jede Datenzeile mit 16 oder 17 Zellen, die nicht im Block eines Fremdkopfs steht, wird mit „–“ auf 18 aufgefüllt. Das gilt auch für kopflose Zeilen, für eine kopflose 17er-Zeile, die der Stand vor TF7 aus einer 16er-Zeile gemacht hat, und für Zeilen, die ein älterer Skriptstand unter einen 18er-Kopf geschrieben hat.
  - Blöcke unter einem Fremdkopf bleiben unverändert.
- **Ziel und Schreiben nur in Standardblöcke:** `agenten_ende` nimmt den ersten Standardkopf als Ziel, Fremdköpfe überspringt es. Die neue Zeile kommt ans Ende des Standardblocks, vor einen folgenden Kopf im selben Tabellenblock. Fehlt ein Standardkopf und wäre das Ziel ein Fremdkopf-Block (Präfix- oder Rückfalltreffer), enden `add` und `import` mit Exit ≠ 0 und einer Meldung, die den Ausweg nennt (Kopf auf die Standardspalten bringen oder die eigene Spalte in eine eigene Tabelle verschieben), und schreiben nichts. Dasselbe gilt für `bewerte` auf einer Zeile in einem Fremdkopf-Block und für das Aktualisieren einer solchen Zeile durch `import`. Das schließt das heutige Schreiben von `gekoppelt` in eine fremde 17. Spalte mit ein. In den vorhandenen Dateien gibt es keinen Fremdkopf in diesem Sinn (Scan des Spec-Reviews R2 über 460 Dateien).
- `add` und `import` schreiben 18 Zellen. `import` erkennt eingetragene Agenten weiter über die Marke `agent-stats:importiert`, unabhängig von der Spaltenzahl. Beim Aktualisieren bleiben `gekoppelt` und `frueher` stehen.
- **Lesende Befehle** nehmen 16, 17 und 18 Spalten an. `lies_zeilen` liest `frueher` aus der 18. Zelle und `angenommen` aus der 13. Zelle, beide nur aus reinen Ziffern, sonst gelten sie als „nicht erhoben“. Das betrifft `summarize`, `summarize-all` und `messphasen`. `summarize` bekommt keinen neuen Block, und die Tabelle von `auswertung` bleibt unverändert.
- `stamp` und `summarize --write` heben weiter nicht an.

### 4.5 `bewerte` mit `frueher`

- Gültig sind eine JSON-Ganzzahl ≥ 0 und „–“ (U+2013), dieselbe Prüfung wie bei `gekoppelt`.
- **Ungültig:** negative Zahl, Dezimalzahl, jeder andere String (auch ASCII-„-“), Boolean und `null`. Dann gibt es Exit ≠ 0 und eine Meldung mit Eingabezeile und Feld („„frueher“ muss eine Ganzzahl ≥ 0 oder „–“ sein …“). Geschrieben wird nichts, auch keine gültige Zeile derselben Eingabe. Die Meldung für `gekoppelt` bleibt wörtlich.
- **Fremdkopf:** Liegt eine adressierte Zeile in einem Block mit Fremdkopf, gibt es Exit ≠ 0 mit Meldung, und nichts wird geschrieben (§ 4.4).
- **Nenner-Prüfung:** Steht nach Anwendung einer Eingabezeile in der Zeile ein `frueher` aus Ziffern, muss `angenommen` dort aus reinen Ziffern bestehen und mindestens so groß sein. Sonst Exit ≠ 0 mit Meldung („„frueher“ braucht „angenommen“ als Ganzzahl ≥ frueher …“), und nichts wird geschrieben. Die Prüfung greift auch, wenn eine spätere Eingabe nur `angenommen` ändert. Damit hält Entscheidung 2 („Quote ≤ 100 %“) ohne Vertrauen auf den Thread.
- Ein gültiger Wert landet genau in der adressierten Zeile.

### 4.5a Warnung in `summarize`

- Steht im Dateikopf `- Herkunft: auto-feature` (wie § 4.6) und hat eine Zeile mit Rolle `Review R1 …` kein `frueher` aus Ziffern, warnt `summarize` wie bei „Prüfläufe ohne bewerte“: `Warnung: frueher fehlt bei #<nr>, … (Herkunft auto-feature) – mit bewerte nachtragen.`
- `pr-review-loop` holt das vor dem Ende nach, wie die übrigen Warnungen (Abschnitt „Auswertung“). So zeigt sich ein Thread, der den Abgleich nicht anwendet, schon im ersten PR statt nach Wochen als Quote 0.

### 4.6 Block „Selbstbewertung“ in `summarize-all`

- **Herkunft je Datei:** Vor der ersten Tabelle steht genau die Zeile `- Herkunft: auto-feature` (Kopfformat aus `pr-review-loop`). Andere Dateien zählen nicht.
- **Gezählte Zeile:** eine Zeile `Review R1 …` einer solchen Datei (Härtung: andere Rollen tragen laut § 4.3 „–“, eine Zahl dort zählt nicht), deren Felder `frueher` und `angenommen` beide aus reinen Ziffern bestehen, nach der Dublettenwahl. Zeilen mit Δ „n/a“ fallen wie überall weg (Grenze).
- **Geprüfter PR:** ein Paar (Repo, PR-Nummer aus der Spalte TF) mit mindestens einer gezählten Zeile. Das Repo ist der Name aus der Kopfzeile `- Repo:` (erstes Token ohne Owner; ein Alias in Klammern nur, wenn er „owner/name“ ist und das Token keinen Owner hat; Pfade und Branches dahinter zählen nie), klein geschrieben (Rückfall: Ordnername der Ablage; derselbe Name gilt für die Dublettenwahl), die PR-Nummer über `tf_norm` („PR12“, „#12“ und „12“ sind gleich). Zwei Review-Dateien desselben PRs an verschiedenen Tagen ergeben also einen PR, dieselbe Nummer in zwei Repos zwei.
- **Werte:**
  - n = Zahl der geprüften PRs
  - ausgelieferte Befunde = Σ `angenommen` der gezählten Zeilen
  - davon früher abgelehnt = Σ `frueher` der gezählten Zeilen
  - Quote = früher / ausgeliefert in Prozent mit einer Nachkommastelle, deutsches Komma und „ %“ (z. B. „12,5 %“), bei 0 ausgelieferten „–“ (auch bei n ≥ 1)
- **Ausgabe** hinter dem Messphasen-Teil, auch wenn dieser nur seine Kurzzeile liefert. Die Überschrift steht immer, auf derselben Ebene wie „## Messphasen“:
  ```
  ## Selbstbewertung

  | geprüfte auto-feature-PRs | ausgelieferte Befunde | davon früher abgelehnt | Quote |
  | --- | --- | --- | --- |
  | <n> | <b> | <f> | <q> |

  Selbstbewertung: läuft (<n> von 20 PRs).
  ```
  Ab n ≥ 20 lautet die letzte Zeile `**Selbstbewertung: Abbruchkriterium erreicht (<n> PRs), Entscheidung des Users fällig.**`. Ohne geprüften PR folgt auf die Überschrift statt Tabelle und Statuszeile nur `Selbstbewertung: – (noch kein auto-feature-PR mit erhobenem frueher).`, nicht 0.
- `--seit` filtert wie bei den übrigen Zeilen. `--nach-version` ist kein Filter: Der Block steht einmal über alle Zeilen, wie die Messphasen.
- Die Dublettenwahl bleibt unverändert: `urteile` zählt je Zeile mit `or`, und im Betrieb steht `frueher` mit `bwk` in derselben Zeile.

### 4.7 Doku in `auto-feature`

- „Agent-Statistik“:
  - Die Spaltenliste bekommt `frueher`.
  - Neuer Bullet „Spalte `frueher`“: Anhebung 16/17 → 18, Fremdkopf mit Abbruch, ältere Skriptstände schreiben 17 Zellen, die der nächste schreibende Befehl auffüllt, und verlieren `frueher` beim Schreiben.
- `bewerte` nennt das Feld mit der Typprüfung und der Nenner-Prüfung.
- Neuer Bullet „Zählung `frueher`“ mit den Rollen wörtlich wie in `pr-review-loop`. Mit Wert: `Review R1 <Fokus>` in PR-Dateien mit `Herkunft: auto-feature`. „–“: `Delta-Review R<r>`, `Repro` und alle Rollen der `auto-feature`-Läufe. Für die Zählregel verweist der Bullet auf `pr-review-loop`.
- `summarize-all` nennt den Block, `summarize` die neue Warnung (§ 4.5a).
- Abschlussbericht: Der Block „Selbstbewertung“ steht neben den Messphasen, „Entscheidung des Users fällig“ als offene Entscheidung.
- Bestehende Inline-Stücke mit `agent-stats.py` bleiben in allen vier Workflow-Skills wörtlich, denn sie sind Schlüssel in `EINSTUFUNG` von `test_hauptsession_befehle.py`, die alle vier liest. Neue Stücke mit Regelwort vermeiden.

## 5. Kein Druckprobe-Bedarf

Die DoD verlangt keine Druckprobe. Der Abgleich ist Prosa für ein Urteil des Threads. Ob der Thread ihn anwendet, zeigt die Warnung aus § 4.5a schon im ersten PR. Seine Wirkung zeigt erst die Messung über 20 PRs.

## 6. Testebenen

Es gibt eine Ebene, und sie ist vorhanden: das CLI `agent-stats.py` als Kindprozess (`lauf(...)` in `test_agent_stats.py`), ohne Mocks, mit Dateien in einem Temp-`HOME`/`--root`. Prosa bekommt keine Tests. Mit laufen die Befehlstests (`test_*_befehle.py`), `test_hauptsession_rolle.py` (denn `hauptsession.py` liest `PRAEFIX`/`ROLLEN` per `ast` unter Python 3.9) und `security-audit/scripts/test_skill_text.py`, der beide geänderten SKILL.md liest.

- **TF7-D2:**
  - Der bestehende Typtest für `gekoppelt` wird auf beide Felder erweitert, ist also inhaltlich geändert. Dazu kommt die Nenner-Prüfung: `frueher` 2 bei `angenommen` „8/8“ und bei `angenommen` 1 endet mit Exit ≠ 0, die Datei bleibt byte-gleich.
  - Der bestehende Test „Zelle zählt nur reine Ziffern“ zieht nach, weil er heute die letzte Zelle ersetzt, und gilt dann für beide Felder.
  - Ein neuer Test für die Warnung aus § 4.5a: Datei mit `- Herkunft: auto-feature` und einer Zeile `Review R1 Korrektheit` ohne `frueher` → `summarize` warnt und nennt die Nummer; mit Wert keine Warnung.
  - Laufzeitfehler: Ein ungültiger Wert wird geschrieben, eine Ziffer wie „²“ führt zu einem Traceback in der Auswertung, ein Nenner unter `frueher` treibt die Quote über 100 %, ein vergessenes `frueher` geht still verloren.
- **TF7-D3:**
  - Die bestehenden Tests zur Anhebung (16er-Datei, `ALT16`) ziehen auf 18 nach, auch für die kopflose Zeile 95. Die Referenzausgaben `SUMMARIZE_ALT`/`SUMMARIZE_ALL_ALT` bleiben die festen Ausgaben vor TF7. Nur `SUMMARIZE_ALL_ALT` bekommt am Ende den „–“-Block der Selbstbewertung.
  - Ein neuer Test mit einer Datei im 17er-Standardformat (`ALT16`, einmal durch das `bewerte gekoppelt` des Stands vor TF7 geschrieben, also samt kopfloser 17er-Zeile 95) prüft:
    - `summarize` liefert dieselbe Ausgabe wie vor TF7 (feste Referenz). `summarize-all` liefert sie ebenfalls, plus den „–“-Block.
    - Nach `add` hat jede Datenzeile 18 Zellen, auch Zeile 95, und `gekoppelt`-Werte bleiben an ihrer Stelle.
    - `bewerte` mit `frueher` auf Zeile 95 läuft ohne Traceback, der Wert landet dort.
    - Eine Zeile mit 17 Zellen unter einem 18er-Kopf (älterer Skriptstand) wird beim nächsten `bewerte` aufgefüllt, und `frueher` landet dort.
  - Der bestehende Handformat-Test (Kopf mit 16 Standardspalten plus `Notiz`) wird inhaltlich erweitert:
    - Kopf und Zeilen bleiben bei 17 Zellen.
    - `add`, `import` und `bewerte` in diesen Block enden mit Exit ≠ 0, die Datei bleibt byte-gleich.
  - Ein zweiter `import` nach der Anhebung prüft schon `test_alte_datei_import_zweimal` (Marke spaltenunabhängig). Dieser Test zieht auf 18 nach, ein neuer kommt nicht dazu.
  - Laufzeitfehler: Die Anhebung bricht alte Dateien, Werte verschieben sich, eine kopflose 17er-Zeile führt zu einem IndexError, eine fremde Spalte wird überschrieben, ein älterer Skriptstand verliert `frueher` still.
- **TF7-D4:** ein neuer Test für `summarize-all`. Er prüft:
  - Mehrere Dateien mit `- Herkunft: auto-feature` und Werten ergeben n, Summen und Quote.
  - Zwei Dateien desselben PRs (gleiche TF-Nummer in verschiedener Schreibweise, gleiches Repo) zählen als ein PR, dieselbe Nummer in einem anderen Repo als zweiter.
  - Eine Datei mit `Herkunft: sonst` zählt nicht.
  - Eine Zeile mit `angenommen` als Freitext zählt nicht.
  - n ≥ 1 mit Σ `angenommen` = 0 ergibt Quote „–“ ohne Traceback.
  - 19 PRs ergeben „läuft“, 20 ergeben „Entscheidung des Users fällig“.
  - Ohne gezählte Zeile steht „–“.
  - Laufzeitfehler: falsche PR-Zählung, Quote über 100 % durch Freitext im Nenner, Division durch 0, Schwelle um eins verschoben, 0 statt „–“.

## 7. DoD

- **TF7-D1** [Code] Schritt 3 von `pr-review-loop` enthält den Abgleich, das Befundformat die Folgezeile `Früher:`, und `fix-findings` behandelt sie als Teil des Befunds.
- **TF7-D2** [Test] `bewerte` mit `frueher` als negative Zahl, Dezimalzahl, String außer „–“, Boolean oder `null` schreibt nichts und meldet den Fehler. Ein gültiger Wert landet genau in der adressierten Zeile.
- **TF7-D3** [Test] Dateien mit 16 und 17 Spalten liefern in `summarize` und `summarize-all` dieselben Zahlen wie vorher. Nach einem schreibenden Befehl hat ihre Tabelle 18 Spalten, und ein zweiter `import` erkennt eingetragene Agenten.
- **TF7-D4** [Test] `summarize-all` zeigt „Selbstbewertung“ mit n, Quote und dem Abbruchkriterium bei 20 PRs. Ohne erhobene Werte steht „–“, nicht 0.
- **TF7-D5** [Code] Die Abschnitte „Agent-Statistik“ in `auto-feature` und `pr-review-loop` nennen das Feld und die Rollen, die es bekommen. Der Abschlussbericht von `auto-feature` übernimmt den Block aus `summarize-all`.
- **TF7-D6** [Ops] Meldet `summarize-all` „Entscheidung des Users fällig“, entscheidet Nikolaus, ob Ablehnungen der Hauptsession künftig ein frischer Prüfer bewertet. Kommt in die PR-Checkliste.

## 8. Entscheidungen/Annahmen

1. **Abgleich durch den Thread, nicht durch die Reviewer** (§ 2). Der Thread bestätigt zuerst und gleicht dann ab. So zählen nur bestätigte Befunde, und der Anker-Effekt fällt bei beiden weg.
2. **Nenner = `angenommen` als Ganzzahl.** `pr-review-loop` hatte für `angenommen` keine feste Bedeutung, in echten Dateien steht dort Freitext („8/8“, „11 bestätigt“). Für Zeilen mit `frueher` legt TF7 fest: Ganzzahl, ausgelieferte Befunde, höchstens einmal je Befund. Andere Zeilen zählen nicht (§ 4.6). Damit bleibt die Quote ≤ 100 %.
3. **Nur „abgelehnt“ zählt** (Review R1 W2). Die Folgezeile unterscheidet weiter „abgelehnt“ und „offen“, für Fixer und Protokoll.
4. **Umfang über die Quellentabelle** (Feature-File „in B, D oder E2“; Review R1-4). Task-Reviews protokollieren ihre Ablehnungen nicht, deshalb fallen sie heraus. Entscheidungen des Users und Wiedergaben aus „Entschieden“ sind keine Ablehnung der Hauptsession.
5. **Treffer = dasselbe Szenario und derselbe Schaden.** Die Folgezeile nennt den Punkt selbst (ID oder Zitat). „Dieselbe Klasse“ allein war zu weit (Review R1 W4).
6. **`Delta-Review R<r>` ohne Wert:** Seine Befunde betreffen fast nur Fix-Code. Ein Wert würde die Quote systematisch senken.
7. **Herkunft nur aus dem Dateikopf.** Ältere PR-Dateien ohne die Zeile zählen nicht. Sie hätten ohnehin keinen Wert.
8. **n zählt PRs (Repo, PR-Nummer), nicht Dateien.** Eine zweite Review-Datei desselben PRs an einem anderen Tag ergibt keinen zweiten PR.
9. **Block außerhalb von `messphasen()`:** `messphasen` endet vorzeitig, wenn es keine Zeilen der Messgruppen gibt. Der Block hängt deshalb in `cmd_summarize_all` hinter dem Aufruf.
10. **Quote in Prozent mit einer Nachkommastelle, deutsches Komma**, wie die übrigen Werte der Auswertung.
11. **Abbruchkriterium 20 PRs** (Default des Feature-Files), feste Zahl im Skript.
12. **Fremdköpfe werden nie beschrieben** (§ 4.4, Review R1 W6). Bisher schrieb `bewerte gekoppelt` in eine fremde 17. Spalte und schnitt weitere Spalten ab. Künftig enden `add`, `import` und `bewerte` dort mit einer Meldung. In den vorhandenen Dateien gibt es keinen Fremdkopf.
13. **Ältere Skriptstände** schreiben unter einen 18er-Kopf Zeilen mit 17 Zellen. Der nächste schreibende Befehl des neuen Stands füllt sie auf (§ 4.4). `bewerte` und das Aktualisieren durch `import` eines alten Stands kürzen eine 18er-Zeile auf 17 und verlieren `frueher`. Das lässt sich nicht verhindern, die Doku nennt es wie bei `gekoppelt` (Grenze).
14. **Messphase TF7:** ungerade Nummer, deshalb `opus-xhigh` mit den Rollen `Spec-Review R<r>`/`Plan-Review R<r>`. Implementierer: ungerade Tasknummern `Impl-V` (`sonnet-xhigh`), gerade `Impl-M` (`sonnet-high`), Prosa `Impl`.
15. **Vorrang „offen“ vor „abgelehnt“** bei demselben Punkt in zwei Quellen (§ 4.1, Review R2 W3). Der User hat ihn als offen gesehen.
16. **Nenner-Prüfung und Warnung im Skript** (§ 4.5, § 4.5a, Review R2 W4). Regeln, die Code entscheiden kann, stehen nicht nur als Prosa.
17. **Fremdkopf strukturell** (§ 4.4, Review R2 W6): Kopf = Zeile vor der Trennzeile, fremd nur mit Standardpräfix oder Datenzeilen darunter. Threads- und Auswertungstabellen sind damit weder Standard noch fremd.

## 9. Grenzen

- Die Quote misst nur Fehler, die der PR-Review findet. Was beide übersehen, bleibt unsichtbar.
- „Dasselbe Szenario“ ist ein Urteil des Threads. Die Zählung ist so gut wie dieser Abgleich, und die Folgezeile macht ihn nachprüfbar.
- Ablehnungen in Task-Reviews und in der Abnahme misst TF7 nicht.
- Läufe vor TF7 und PR-Reviews ohne den neuen Skilltext liefern keine Werte und zählen nicht.
- Zeilen mit Δ „n/a“ (Handeinträge) verwirft `lies_zeilen` ganz, ihr `frueher` sieht der Block nicht.
- Ein älterer Skriptstand kann `frueher` beim Schreiben verlieren (Entscheidung 13).

## Spec-Review R1 (eingearbeitet)

Blocker: keine. Alle sieben Wichtigen sind angenommen:
- Nenner `angenommen` als Ganzzahl, beide Felder aus reinen Ziffern
- nur „abgelehnt“ zählt
- Umfang über die Quellentabelle (Spec, Plan, PR-Body) mit Klassen je Quelle, User-Entscheidungen ausgenommen
- Treffer über Szenario und Schaden, Punkt in der Folgezeile, erst bestätigen, dann abgleichen
- 17er-Zeilen unter einem 18er-Kopf werden aufgefüllt
- Fremdköpfe werden nie beschrieben
- Handformat-Test inhaltlich erweitert

Kleinigkeiten eingearbeitet:
- Kopf und Trennzeile bei der Anhebung
- kopflose Zeilen
- feste Referenzausgabe
- `summarize` ohne Block
- Ziffern-Test für beide Felder
- Dubletten-Test gestrichen (kommt im Betrieb nicht vor)
- `--nach-version` ist kein Filter
- `Delta-Review` ohne Wert
- Kopf-Definition
- n zählt PRs
- erneut verschickte Befunde
- „ausgeliefert“ inklusive User-Entscheidung und Stillstand
- Rollen in `auto-feature`
- `EINSTUFUNG` in allen vier Skills
- `test_hauptsession_rolle`
- n/a-Zeilen als Grenze
- Überschrift im „–“-Fall

## Spec-Review R2 (eingearbeitet)

Blocker: keine. Alle sieben Wichtigen sind angenommen:
- „ausgeliefert“ = bestätigter Befund mit ID, ohne Verdacht, Verworfen und CI/Konflikt; als Abweichung vom Default markiert
- Treffer bei „trifft nicht zu“: Befund fällt unter den Punkt und widerlegt dessen Begründung
- Vorrang „offen“ vor „abgelehnt“, Reasoning-Weg als Quelle, verworfene Ansätze ausgenommen
- Nenner-Prüfung in `bewerte`, Warnung in `summarize` bei fehlendem `frueher`, § 5 trennt Anwendung und Wirkung
- kopflose 17er-Zeilen werden angehoben (IndexError per Simulation belegt), Zeile 95 bleibt in der Fixture
- Fremdkopf strukturell definiert, Widerspruch der Anhebungsregeln aufgelöst
- Quote bei 0 ausgelieferten Befunden im D4-Test

Kleinigkeiten eingearbeitet:
- Import-Abbruch mit Ausweg und im Handformat-Test
- 17er-Testpunkt „zweiter import“ gestrichen (Dublette von `test_alte_datei_import_zweimal`)
- Repo- und PR-Normalisierung samt Testfall
- Schwelle 19/20
- Dublettenwahl-Zeile gestrichen
- Quote mit „ %“
- `test_skill_text.py` läuft mit
- Entscheidung 13 um `import` ergänzt
- Abweichung vom Default markiert
- Zeilenangabe `cmd_summarize_all`
- „## Selbstbewertung“ auf eigener Ebene
- `agenten_ende` überspringt Fremdköpfe
