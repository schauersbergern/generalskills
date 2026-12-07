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
| `agent-stats.py` `hebe_an` `:186-210`, Aufrufer `cmd_add` `:326`, `cmd_import` `:944`, `cmd_bewerte` `:1057` | hebt 16 → 17 | hebt 16 → 18 und Standard-17 → 18 (§ 4.4) |
| `agent-stats.py` `cmd_add` `:361-365`, `cmd_import` `:1018` | neue Zeile mit 17 Zellen | 18 Zellen (`frueher` „–“) |
| `agent-stats.py` `lies_zeilen` `:414-434` | liest `gekoppelt` aus `c[16]` | liest zusätzlich `frueher` aus `c[17]`, nur reine Ziffern, sonst „nicht erhoben“ |
| `agent-stats.py` `BEWERTBAR` `:1050`, `cmd_bewerte` `:1053-1101` | Feld `gekoppelt`, Typprüfung | Feld `frueher` mit derselben Typprüfung; Prüfung, dass die adressierte Zeile die Spalte hat (§ 4.5) |
| `agent-stats.py` Dublettenwahl `summarize-all` `:664` | zählt `bwk`, `betr`, `gek` als Urteil | zählt `frueher` mit |
| `agent-stats.py` `cmd_summarize_all` `:670-717`, `messphasen` `:577-634` | Abschnitt „Messphasen“, kein PR-Bezug | Block „Selbstbewertung“ nach den Messphasen (§ 4.6); Herkunft je Datei aus dem Kopf |
| `auto-feature/scripts/test_agent_stats.py` | Tests für 16 → 17 und `gekoppelt` | Tests nach § 6 |
| `pr-review-loop/SKILL.md` Schritt 3 `:157-166` | bestätigen, verwerfen, Verdacht | Abgleich bei `Herkunft: auto-feature` (§ 4.1) |
| `pr-review-loop/SKILL.md` Format der Befundliste `:256-269` | Folgezeilen `Szenario:`, `Erwartet:`, `Klasse:` | Folgezeile `Früher:` (§ 4.2) |
| `pr-review-loop/SKILL.md` Agent-Statistik `:292-293` | `bewerte` mit `gekoppelt` | Bullet `frueher` mit Zählregel und Rollen (§ 4.3) |
| `fix-findings/SKILL.md` Ablauf 2 `:90-94`, Entscheidungstabelle `:146-155` | kennt `Früher:` nicht | `Früher:` als Teil des Befunds (§ 4.2) |
| `auto-feature/SKILL.md` Agent-Statistik `:439-475` | 17 Spalten, `gekoppelt` | Spaltenliste mit `frueher`, Bullet zur Spalte, `bewerte`-Feld, `summarize-all`-Block (§ 4.7) |
| `auto-feature/SKILL.md` Abschlussbericht `:429` | Abschnitt „Messphasen“ | dazu Block „Selbstbewertung“; „Entscheidung des Users fällig“ als offene Entscheidung |
| `README.md` `:18` | „Spalte `gekoppelt`“ | „Spalten `gekoppelt` und `frueher`“, Selbstbewertung in `summarize-all` |

## 4. Verhalten

### 4.1 Abgleich in Schritt 3 von `pr-review-loop`

- **Wann:** nur bei PRs mit `Herkunft: auto-feature` (Erkennung wie in „Prüftiefe nach PR-Art“), nur für **bestätigte** Befunde, nicht für Verdachte und verworfene. In jeder Runde für die neuen Befunde dieser Runde.
- **Quellen:** die verlinkte Spec (Abschnitte „Entscheidungen/Annahmen“, „Grenzen“ und die Review-Abschnitte mit abgelehnten Befunden), der Plan (Review-Abschnitte), der PR-Body (Abschnitte „Offene Review-Punkte“, „Härtungsdurchgang“, „Reasoning-Weg“).
- **Treffer:** Die Quelle behandelt denselben Fehler, also dieselbe Stelle oder dieselbe Klasse, mit demselben Schaden. Dann gilt:
  - **abgelehnt:** Die Hauptsession hat ihn abgelehnt, als „trifft nicht zu“ beantwortet oder bewusst anders entschieden (Entscheidung/Annahme).
  - **offen:** Er steht als offener Punkt, als offene Lücke der Härtung oder als „nicht verfolgt“.
- **Quelle** in der Folgezeile: Dokument und Abschnitt, bei Spec und Plan mit Paragraf oder Review-Runde (z. B. „Spec § 8.3“, „Plan, Plan-Review R1“, „PR-Body, Offene Review-Punkte“).
- Ein Treffer ändert weder Priorität noch Urteil des Befunds. Gibt es keinen Treffer, entfällt die Zeile.

### 4.2 Folgezeile `Früher:` und `fix-findings`

- Im Befundformat folgt nach `Klasse:` die Zeile `Früher: abgelehnt <Quelle>` bzw. `Früher: offen <Quelle>`, gleich eingerückt, nur bei Treffer.
- `fix-findings` liest `Früher:` als Teil des Befunds. Eine frühere Ablehnung der Hauptsession ist für sich kein Beleg für „abgelehnt mit Beleg“. Der Fixer prüft am Code wie bei jedem Befund. Lehnt er erneut ab, nennt die Entscheidungstabelle die frühere Quelle in der Spalte „Begründung / Beleg“.

### 4.3 Zählung `frueher` in `bewerte` (`pr-review-loop`)

- `frueher` ist die Zahl der bestätigten und verschickten Befunde dieses Reviewers mit Folgezeile `Früher:` (JSON-Ganzzahl ≥ 0).
- **Zählregeln:**
  - Jeder Befund zählt höchstens einmal, und zwar bei dem Reviewer, dessen Befund verschickt wird.
  - Ein unverändert wiederholter Befund („nicht behoben“) zählt in der Folgerunde nicht erneut.
- **Mit Wert:** Bei PRs mit `Herkunft: auto-feature` bekommen alle Zeilen `Review R1 <Fokus>` und `Delta-Review R<r>` einen Wert, auch 0.
- **„–“:** `Repro` und alle Zeilen in PR-Dateien mit `Herkunft: sonst`. In `auto-feature`-Läufen selbst entsteht der Wert nie, dort bleibt jede Zeile „–“.
- **Nenner der Quote:** `angenommen` derselben Zeilen, also die bestätigten und verschickten Befunde des Reviewers. Damit `angenommen` und `frueher` auf dieselben Befunde zählen, gilt die Zählregel „höchstens einmal, beim verschickenden Reviewer“ für beide. Der Bullet sagt das.

### 4.4 18. Spalte und Anhebung

- `SPALTEN` bekommt `frueher` als 18. Spalte. Für die 17 Spalten des Standardkopfs kommt eine eigene Konstante dazu.
- `hebe_an` hebt an:
  - 16-Zellen-Zeilen wie bisher, jetzt aber auf 18 (zwei „–“)
  - 17-Zellen-Zeilen **nur** im Block unter einem Standardkopf mit 17 Spalten oder als Datenzeile ohne Kopf in einem angehobenen Block, ein „–“ dazu
- Ein Kopf mit eigener 17. Spalte (Handformat, z. B. `Notiz`) bleibt samt seinen Zeilen unverändert. Das bisherige Verhalten für Handformat mit 17 und mehr Zellen bleibt.
- `add` und `import` schreiben 18 Zellen. `import` erkennt eingetragene Agenten weiter über die Marke `agent-stats:importiert`, unabhängig von der Spaltenzahl. Beim Aktualisieren bleiben `gekoppelt` und `frueher` stehen.
- **Lesende Befehle** nehmen 16, 17 und 18 Spalten an: `lies_zeilen` liest `frueher` aus der 18. Zelle, wenn vorhanden. Das betrifft `summarize`, `summarize-all`, `messphasen` und die Auswertung.
- `stamp` und `summarize --write` heben weiter nicht an.

### 4.5 `bewerte` mit `frueher`

- Gültig sind eine JSON-Ganzzahl ≥ 0 und „–“ (U+2013), dieselbe Prüfung wie bei `gekoppelt`.
- **Ungültig:** negative Zahl, Dezimalzahl, jeder andere String (auch ASCII-„-“), Boolean und `null`. Dann gilt Exit ≠ 0, eine Meldung mit Eingabezeile und Feld („„frueher“ muss eine Ganzzahl ≥ 0 oder „–“ sein …“), und es wird nichts geschrieben, auch keine gültige Zeile derselben Eingabe.
- **Zeile ohne die Spalte:** Hat eine adressierte Zeile nach der Anhebung weniger Zellen als die Spalte des Felds (Handformat), gibt es Exit ≠ 0 mit Meldung, und nichts wird geschrieben (heute IndexError bzw. Schreiben in eine fremde Spalte).
- Ein gültiger Wert landet genau in der adressierten Zeile.

### 4.6 Block „Selbstbewertung“ in `summarize-all`

- **Herkunft je Datei:** Der Kopf enthält die Zeile `- Herkunft: auto-feature` (Format aus `pr-review-loop`, „Kopf“). Andere Dateien zählen nicht.
- **Geprüfter PR:** eine ausgewählte Datei (nach Dublettenwahl) mit dieser Herkunft und mindestens einer Zeile mit erhobenem `frueher` (reine Ziffern).
- **Werte:**
  - n = Zahl der geprüften PRs
  - bestätigte Befunde = Σ `angenommen` (reine Ziffern) der Zeilen mit erhobenem `frueher`
  - davon früher = Σ `frueher` dieser Zeilen
  - Quote = früher / bestätigt in Prozent mit einer Nachkommastelle, bei 0 bestätigten „–“
- **Ausgabe** nach dem Messphasen-Teil, auch wenn dieser nur seine Kurzzeile liefert:
  ```
  ### Selbstbewertung

  | geprüfte auto-feature-PRs | bestätigte Befunde | davon früher | Quote |
  | --- | --- | --- | --- |
  | <n> | <b> | <f> | <q> |

  Selbstbewertung: läuft (<n> von 20 PRs).
  ```
  Ab n ≥ 20 lautet die letzte Zeile `**Selbstbewertung: Abbruchkriterium erreicht (<n> PRs), Entscheidung des Users fällig.**`. Ohne geprüften PR steht statt Tabelle und Statuszeile nur `Selbstbewertung: – (noch kein auto-feature-PR mit erhobenem frueher).`, nicht 0.
- Filter `--seit` und `--nach-version` wirken wie auf die übrigen Zeilen (der Block nutzt dieselben Zeilen).
- **Dublettenwahl:** `frueher` zählt als Urteil, sonst gewinnt bei Gleichstand eine Kopie ohne den Wert.

### 4.7 Doku in `auto-feature`

- „Agent-Statistik“: Die Spaltenliste bekommt `frueher`, dazu ein Bullet „Spalte `frueher`“ (Anhebung 16/17 → 18 wie bei `gekoppelt`, Handformat).
- `bewerte` nennt das Feld mit der Typprüfung. Zählung: In `auto-feature`-Läufen gilt überall „–“, gezählt wird in `pr-review-loop` mit Verweis.
- `summarize-all` nennt den Block.
- Abschlussbericht: Der Block „Selbstbewertung“ steht neben den Messphasen. „Entscheidung des Users fällig“ steht als offene Entscheidung im Bericht.
- Bestehende Inline-Stücke mit `agent-stats.py` (Schlüssel in `EINSTUFUNG` von `test_hauptsession_befehle.py`) bleiben wörtlich. Neue Stücke mit Regelwort vermeiden.

## 5. Kein Druckprobe-Bedarf

Die DoD verlangt keine Druckprobe. Der Abgleich ist Prosa für ein Urteil des Threads. Seine Wirkung zeigt erst die Messung über 20 PRs.

## 6. Testebenen

Eine Ebene, vorhanden: CLI `agent-stats.py` als Kindprozess (`lauf(...)` in `test_agent_stats.py`), ohne Mocks, mit Dateien in einem Temp-`HOME`/`--root`. Prosa ohne Tests. Die Befehlstests (`test_*_befehle.py`) laufen mit.

- **TF7-D2:** Der bestehende Typtest für `gekoppelt` wird auf beide Felder erweitert (`gekoppelt`, `frueher`), also inhaltlich geändert. Dazu kommt ein Fall „Zeile ohne die Spalte“.
  - Laufzeitfehler: ungültiger Wert wird geschrieben; IndexError oder Schreiben in eine fremde Spalte.
- **TF7-D3:**
  - Die bestehenden Tests zur Anhebung (16er-Datei) ziehen auf 18 nach.
  - Ein neuer Test mit einer Datei im 17er-Standardformat prüft:
    - `summarize` und `summarize-all` liefern dieselben Zahlen wie vor TF7; nur die Zeile der Selbstbewertung kommt dazu.
    - Nach `add` bzw. `bewerte` hat die Tabelle 18 Spalten.
    - Ein zweiter `import` meldet „Nichts Neues“.
  - Der Handformat-Test mit eigener 17. Spalte bleibt unverändert.
  - Laufzeitfehler: Anhebung bricht alte Dateien, oder eine fremde Spalte rutscht in `gekoppelt`/`frueher`.
- **TF7-D4:** ein neuer Test für `summarize-all`. Er prüft:
  - Dateien mit `Herkunft: auto-feature` und Werten ergeben n, Summe und Quote.
  - Eine Datei mit `Herkunft: sonst` zählt nicht.
  - 20 Dateien ergeben „Entscheidung des Users fällig“.
  - Ohne erhobene Werte steht „–“.
  - Dubletten: Die Kopie mit `frueher` gewinnt.
  - Laufzeitfehler: falsche PR-Zählung, 0 statt „–“, verlorenes Urteil bei Dubletten.

## 7. DoD

- **TF7-D1** [Code] Schritt 3 von `pr-review-loop` enthält den Abgleich, das Befundformat die Folgezeile `Früher:`, und `fix-findings` behandelt sie als Teil des Befunds.
- **TF7-D2** [Test] `bewerte` mit `frueher` als negative Zahl, Dezimalzahl, String außer „–“, Boolean oder `null` schreibt nichts und meldet den Fehler. Ein gültiger Wert landet genau in der adressierten Zeile.
- **TF7-D3** [Test] Dateien mit 16 und 17 Spalten liefern in `summarize` und `summarize-all` dieselben Zahlen wie vorher. Nach einem schreibenden Befehl hat ihre Tabelle 18 Spalten, und ein zweiter `import` erkennt eingetragene Agenten.
- **TF7-D4** [Test] `summarize-all` zeigt „Selbstbewertung“ mit n, Quote und dem Abbruchkriterium bei 20 PRs. Ohne erhobene Werte steht „–“, nicht 0.
- **TF7-D5** [Code] Die Abschnitte „Agent-Statistik“ in `auto-feature` und `pr-review-loop` nennen das Feld und die Rollen, die es bekommen. Der Abschlussbericht von `auto-feature` übernimmt den Block aus `summarize-all`.
- **TF7-D6** [Ops] Meldet `summarize-all` „Entscheidung des Users fällig“, entscheidet Nikolaus, ob Ablehnungen der Hauptsession künftig ein frischer Prüfer bewertet. Kommt in die PR-Checkliste.

## 8. Entscheidungen/Annahmen

1. **Abgleich durch den Thread, nicht durch die Reviewer** (§ 2): Das vermeidet den Anker-Effekt, und nur bestätigte Befunde zählen.
2. **Nenner = `angenommen` der Zeilen mit Wert:** `pr-review-loop` hat keine Spalte „bestätigt“. `angenommen` ist dort die Zahl der verschickten Befunde des Reviewers. Die Zählregel „höchstens einmal“ gilt für beide Felder, damit die Quote ≤ 100 % bleibt.
3. **Herkunft nur aus dem Dateikopf:** Ältere PR-Dateien ohne die Kopfzeile zählen nicht. Eine Textsuche („(auto-feature)“ in der Zeile `- PR:`) wäre unzuverlässig, und ältere Dateien haben ohnehin keinen Wert.
4. **Geprüfter PR = Datei mit mindestens einer Zeile mit Wert:** Eine PR-Datei ohne erhobenes `frueher` (Reviewer vor TF7, Herkunft falsch) zählt nicht in n, damit „–“ nicht als 0 einfließt.
5. **Block außerhalb von `messphasen()`:** `messphasen` endet vorzeitig ohne Zeilen der Messgruppen. Der Block hängt deshalb in `cmd_summarize_all` hinter dem Aufruf, damit er auch bei reinen PR-Dateien erscheint.
6. **Quote mit einer Nachkommastelle in Prozent, deutsches Komma** wie die übrigen Werte der Auswertung (`je_lauf`). Die Quote ist kein Vertrag nach außen, Tests prüfen die Zahl nur dort, wo sie das Ergebnis der Ebene ist.
7. **Abbruchkriterium 20 PRs** (Default des Feature-Files), feste Zahl im Skript wie `MESSPHASEN.ziel`.
8. **Handformat-Zeilen** ohne die 18. Spalte: `bewerte frueher` bricht mit Meldung ab, statt still in eine fremde Spalte zu schreiben (§ 4.5). Bisher wäre es ein IndexError gewesen.
9. **Messphase TF7:** ungerade Nummer, deshalb `opus-xhigh` mit den Rollen `Spec-Review R<r>`/`Plan-Review R<r>`. Implementierer: ungerade Tasknummern `Impl-V` (`sonnet-xhigh`), gerade `Impl-M` (`sonnet-high`), Prosa `Impl`.

## 9. Grenzen

- Die Quote misst nur Fehler, die der PR-Review findet. Was beide übersehen, bleibt unsichtbar.
- „Derselbe Fehler“ ist ein Urteil des Threads. Die Zählung ist so gut wie dieser Abgleich.
- Läufe vor TF7 und PR-Reviews ohne den neuen Skilltext liefern keine Werte, sie zählen nicht.
