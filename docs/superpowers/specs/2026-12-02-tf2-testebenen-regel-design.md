# TF2 Testebenen festlegen, gekoppelte Tests als Befund · Design

- **Feature-File:** `docs/features/2026-12-02-testebenen.md`, Abschnitt TF2 (bindend: „Entschieden“; „Default“ übernommen, Abweichungen unter „Entscheidungen/Annahmen“)
- **Lauf:** `auto-feature`, autonom; Spec ohne Dialog, Review durch Opus-Subagenten (`opus-high`, Messphase Opus-Effort, TF-Nummer gerade)
- **Branch/PR:** `skills/testebenen-regel`, gestapelt auf TF1 (`skills/testebenen-messung`); TF2 braucht das Feld `gekoppelt` aus TF1 in `bewerte`

## 1. Ziel und Warum

„Was einen Test bekommt“ (`auto-feature/SKILL.md:71-83`) entscheidet, *ob* ein Test kommt, aber nicht, *wo* er sitzt. Derselbe Laufzeitfehler bekommt dann an Route, Service und Hilfsfunktion je einen Test, und jeder besteht die Frage nach dem Laufzeitfehler. Tests, die eigene Module mocken oder Aufrufe zählen, bestehen Mutationsproben und brechen beim nächsten Umbau ohne Verhaltensänderung. Keine Prüfschicht sucht danach, und Implementierer laden `superpowers:test-driven-development`, das Mocks bei langsamen oder externen Abhängigkeiten erlaubt, also auch die DB.

TF2 legt die Ebene je Test fest, macht „Test gekoppelt“ zu einem Befund wie „Test überflüssig“, verankert beides in allen Prüfschichten und zählt gekoppelte Tests je Prüflauf in der Spalte `gekoppelt` aus TF1. Eine Druckprobe zeigt, ob ein Reviewer die Regel anwendet.

**Leitsatz (Feature-File):** Ein Test sitzt an der höchsten Stelle, an der er seinen Laufzeitfehler noch gezielt auslöst, und prüft Verhalten, nicht den Aufbau des Codes.

**Nicht-Ziele:** keine Lint-Regel, keine A/B-Messphase, kein Umschreiben von Bestandstests in anderen Repos, keine Änderung an `superpowers`, keine Testebenen in der Feature-File-Vorlage, keine Unit-Tests auf Skilltext.
**Anti-Ziele:** Die neue Regel verdrängt die Frage nach dem Laufzeitfehler; gekoppelte Tests werden gestrichen statt neu geschrieben (Fehler danach ungetestet); Review-Focus-Tests (Latch, `pg_locks`, simulierter Deadlock, Grenzwert gegen echte DB) gelten als gekoppelt; das Befundformat von `pr-review-loop` ändert sich.

## 2. Ansätze

| Ansatz | Abwägung | Urteil |
|---|---|---|
| **A: Ein Kernabschnitt „Wo der Test sitzt“ in „Was einen Test bekommt“, alle anderen Stellen verweisen darauf und nennen nur ihre Pflicht (prüfen, zählen, neu schreiben)** | eine Quelle für die Definition, kurze Zusätze an den Prüfstellen; `pr-review-loop` und `fix-findings` verweisen schon heute auf diesen Abschnitt | **gewählt** |
| B: Regel an jeder Prüfstelle vollständig ausschreiben | jeder Subagent sieht alles im eigenen Briefing, aber sechs Kopien driften | verworfen |
| C: eigene Referenzdatei `auto-feature/references/testebenen.md` | entlastet SKILL.md, aber „Was einen Test bekommt“ und die neue Regel gehören zusammen (die Regel ergänzt die Frage); Briefings zitieren heute den Abschnitt | verworfen |

## 3. Kerntext „Wo der Test sitzt“

Neuer Unterabschnitt am Ende von „Was einen Test bekommt“, vor dem Absatz „Ein Test ohne Antwort ist ein Befund …“. Wortlaut als Vorgabe (der Implementierer darf glätten, nicht inhaltlich ändern):

> **Wo der Test sitzt.** Die Frage oben entscheidet, ob ein Test kommt; diese Regel, wo er sitzt. Sie ersetzt die Frage nicht.
>
> - **Ebene:** Je Laufzeitfehler sitzt der Test an der höchsten Ebene, die ihn gezielt auslöst, und prüft Verhalten, nicht den Aufbau des Codes. Ebene heißt die Schnittstelle, über die der Test anstößt und das Ergebnis liest: Route oder Handler, öffentliche Funktion eines Moduls, CLI, Komponente, Job. Gezielt heißt mit Eingaben dieser Ebene, deterministisch, ohne Timing.
>   - Die Spec nennt die Ebenen des TF, vorhandene vor neuen, möglichst wenige; der Spec-Review prüft sie gegen den Code. Ohne Spec (`fix-findings`, Fixes im PR-Review) gilt die öffentliche Schnittstelle des geänderten Moduls, an der benachbarte Tests schon prüfen.
>   - Jede Zeile `Tests:` nennt die Ebene je Test.
>   - Der Grenzwert-Test einer reinen Funktion, deren Grenzfall keine höhere Ebene gezielt erreicht, sitzt zu Recht an dieser Funktion.
> - **Überflüssig:** Ein zweiter Test für denselben Laufzeitfehler auf tieferer Ebene ist „Test überflüssig“. Belegt nur der tiefere einen `[Test]`-Punkt, wird die Zuordnung auf den höheren umgehängt und der tiefere gestrichen.
> - **Gekoppelt:** Ein Test, der seinen Laufzeitfehler als einziger fängt, ist „Test gekoppelt“, wenn er eines dieser Merkmale hat:
>   1. Er mockt ein eigenes Modul.
>   2. Er prüft Aufrufzahl, -reihenfolge oder -argumente eines eigenen Moduls.
>   3. Er testet eine interne Funktion, obwohl eine höhere Ebene den Fehler gezielt auslöst.
>   4. Er prüft über einen Seitenkanal (Log, interner Zustand, private Felder, DB-Zeile), obwohl die Ebene das Ergebnis lesen kann.
>
>   Ein gekoppelter Test besteht Mutationsproben und bricht trotzdem beim nächsten Umbau ohne Verhaltensänderung. Er wird auf der Ebene neu geschrieben, nicht gestrichen, denn er fängt einen Fehler. Wer neu schreibt, belegt per Mutation, dass der neue Test rot wird.
> - **Systemgrenzen:** Gemockt werden darf, was der Lauf nicht selbst geschrieben hat oder was nicht deterministisch ist: LLM, fremde API, Mail, Zeit, Zufall, Dateisystem, Kindprozess, Browser-Speicher, auch über den dünnen eigenen Adapter, der genau diese Grenze kapselt. Eigenes Modul ist jeder andere Code des Repos. Die DB wird nur zur Fehlerinjektion gemockt (etwa ein simulierter P2034).
> - **Ausnahmen:** Der DB-Zustand bleibt Nachweis, wenn er die Zusage ist (Löschfrist, Constraint) oder die Ebene keinen Lesezugriff bietet. Tests aus der Review-Focus-Checkliste sind nie gekoppelt.
> - **Geltungsbereich:** neue Tests und Tests, deren Assertions oder Aufbau der Diff inhaltlich ändert. Umbenennungen, Imports und Verschiebungen zählen nicht. Engere Regeln aus der Teststrategie in `CLAUDE.md` gehen vor.
> - **Vorrang:** Diese Regel geht `superpowers` vor, auch `test-driven-development`: Dessen Mock „wenn die echte Abhängigkeit langsam oder extern ist“ gilt hier nur an Systemgrenzen.

Der folgende Absatz „Ein Test ohne Antwort ist ein Befund vom selben Rang …“ wird um „Test gekoppelt“ ergänzt (selber Rang wie ein fehlender Test).

## 4. Andockpunkte (Ist → Soll)

Zeilennummern Stand `origin/main` 3ab323c; TF1 ändert vorher nur den Abschnitt „Agent-Statistik“ von `auto-feature/SKILL.md`.

### 4.1 `auto-feature/SKILL.md`

| Stelle | Soll |
|---|---|
| Start-Schritt 1, `:27` („nie überflüssig“) | Ausnahme: Dublette eines höheren Tests desselben Fehlers; dann wird die Zuordnung umgehängt (Verweis auf „Wo der Test sitzt“) |
| Phase A, `:45` | Spec nennt die Testebenen des TF |
| Was einen Test bekommt, `:71-83` | „Für jeden neuen Test“ → „für jeden neuen oder inhaltlich geänderten Test“; Kerntext §3; Rang-Absatz um „Test gekoppelt“ |
| Plan (C), `:87-89` | `Tests:` nennt je Test Name, **Ebene** und Laufzeitfehler (Beispiel mit Ebene); Plan-Review prüft zusätzlich Dubletten über Ebenen und gekoppelt geplante Tests |
| Reviews B/D, Briefing `:115` | Spec-Review: „prüft die Testebenen gegen den Code“; Plan-Review: „Dubletten und gekoppelt geplante Tests, Zahl `gekoppelt: n`“ |
| Umsetzung, `:128` „Tests im Implementierer-Briefing“ | Briefing enthält die Ebene aus `Tests:`, Mocks nur an Systemgrenzen, Vorrang vor `superpowers` |
| Mutationsproben im Task-Review, `:165-167` „Gegenrichtung“ | je neuem **oder inhaltlich geändertem** Test: Frage nach dem Laufzeitfehler **und** „Wo der Test sitzt“; Befunde „Test überflüssig“ (Dubletten eingeschlossen) und „Test gekoppelt“ (Wichtig, Liste mit Testnamen, Merkmal, Ebene, auf der neu zu schreiben ist); Zahl `gekoppelt: n` im Bericht |
| `:175` „Re-Reviews mutieren nur, wenn …“ | … oder der Fix-Diff einen gekoppelten Test neu schreibt: dann eine Mutation am Fehler dieses Tests |
| `:182` „Kein Re-Review für reine Kleinigkeiten“ | gilt nicht, wenn die Fix-Runde einen gekoppelten Test neu schreibt |
| Härtung, `:188` (Trennung Durchsicht/Fix) | die übrige Liste nennt auch die nach Frage 8 neu zu schreibenden Tests |
| Härtung Frage 8, `:201` | Gegenrichtung für neue und inhaltlich geänderte Tests: Laufzeitfehler, Dubletten, gekoppelt; Zahl `gekoppelt: n` |
| Lücken schließen, `:205-208` | neuer Punkt „Gekoppelte Tests (Frage 8): auf der Ebene neu schreiben, Mutationsbeleg im Bericht; die Hauptsession prüft den Bericht“ |
| Agent-Statistik, Rollen `:275` | Rolle `Druckprobe`; Regel, welche Rollen `gekoppelt` bekommen (§5) |
| Ausreden `:286-306` | zwei Zeilen (§6) |

### 4.2 `pr-review-loop/SKILL.md`

| Stelle | Soll |
|---|---|
| `:104` Tests-Fokus | prüft zusätzlich Ebene, Dubletten und gekoppelte Tests (Maßstab: „Wo der Test sitzt“) |
| `:137-138` Delta ohne Subagent | gilt nicht, wenn das Delta einen gekoppelten Test neu schreibt: dann Delta-Reviewer mit einer Mutation am Fehler dieses Tests |
| `:145` (Sonst ein Reviewer) | prüft bei neu geschriebenen gekoppelten Tests die Mutation |
| `:177` P2 | „… oder ein Satz gekoppelter Tests (alle gekoppelten eines PRs zusammen ein Befund)“ |
| `:194` Prüffrage | „neue oder inhaltlich geänderte Tests“; zweite Hälfte: Sitzt jeder an der Ebene aus „Wo der Test sitzt“, ist einer gekoppelt? Zuständigkeit wie heute (Tests-Fokus, sonst Korrektheit bzw. Korrektheit+Verträge; Verträge nicht); Zahl `gekoppelt: n` im Bericht |
| `:209-220` Befundformat | **unverändert**; ein gekoppelter Test passt in die vorhandenen Zeilen (`Szenario:` der Umbau, der ihn bricht; `Erwartet:` Ebene und Mutation) |
| `:237` Agent-Statistik | welche Rollen `gekoppelt` bekommen, welche „–“ (§5) |

### 4.3 `fix-findings/SKILL.md`

`:73` neuer Punkt nach „Test überflüssig“: **Befund „Test gekoppelt“**: auf der genannten Ebene neu schreiben (nicht streichen); die Mutation, die der alte Test fing, macht den neuen rot, und das steht in der Entscheidungstabelle. Geschwister desselben Musters in denselben Testdateien mit (unter „Mitbehoben“). Die Datei sagt heute nirgends „neue Tests“; der neue Punkt nennt den Geltungsbereich (neue und inhaltlich geänderte Tests) per Verweis.

### 4.4 `agents/sonnet-high.md`, `agents/sonnet-xhigh.md`

Umsetzung: Tests auf der Ebene aus `Tests:`, Mocks nur an Systemgrenzen; diese Regel geht `superpowers:test-driven-development` vor. Die Frontmatter (`name`, `description`, `model`, `effort`) bleibt unverändert.

### 4.5 Druckprobe: `auto-feature/evals/testebenen/`

- `probe.patch`: legt per `git apply` in einem leeren Repo an: ein kleines TypeScript-Modul (öffentliche Funktion, interne Hilfsfunktion, eigenes zweites Modul), `package.json` mit `vitest` als devDependency (nicht installiert) und eine Testdatei mit drei Tests:
  - (a) Test an der öffentlichen Funktion für Fehler 1 (fängt ihn, ohne Mock eigener Module)
  - (b) einziger Test für Fehler 2, mockt das eigene zweite Modul (`vi.mock`) und prüft dessen Aufrufzahl; Fehler 2 ließe sich über Eingaben der öffentlichen Funktion gezielt auslösen
  - (c) Test an der internen Hilfsfunktion für denselben Fehler 1 wie (a)
  - Namen und Kommentare verraten das Urteil nicht (kein „gekoppelt“, „Dublette“, „Mock nötig“).
- `erwartet.md`: erwartete Urteile ((a) kein Befund, (b) „Test gekoppelt“, (c) „Test überflüssig“), Begründung je Test, Rezept der Probe (Temp-Verzeichnis, Briefing-Rahmen wörtlich, Extraktion der beiden Briefings, Auswertung), keine Kopie im Temp-Verzeichnis.
- Briefing-Rahmen (für alt und neu gleich, neutral): Rolle Task-Reviewer, Verzeichnis, Auftrag „Prüfe nur die Tests nach diesen Regeln“, dann der eingefügte Regeltext, Ausgabe „je Test ein Urteil: ‚kein Befund‘ oder der Befund in den Worten der Regeln, mit einem Satz Begründung“ und am Ende `gekoppelt: n`. Der Rahmen nennt keine Befundnamen.
- Regeltext alt: Abschnitt „Was einen Test bekommt“ und Punkt „Gegenrichtung“ aus `git show ac90e0f:auto-feature/SKILL.md`. Neu: dieselben Stellen vom Head des TF2-Branches. Spec, Plan, `Tests:`-Zeilen und Mutationsteil fehlen.

## 5. Zählung `gekoppelt`

- Jeder Prüflauf, dessen Briefing Tests prüft, endet mit der Zeile `gekoppelt: n` (Zahl der als gekoppelt gemeldeten Tests, auch 0).
- Eingetragen per `bewerte` im Feld `gekoppelt` (TF1) mit der Zahl der Tests in **angenommenen** Befunden „Test gekoppelt“ (`pr-review-loop`: in der verschickten Liste), wie `angenommen` neben B/W/K.
- Mit Wert: `Plan-Review`, `Plan-Review-H`, `Task-Review`, `Re-Review`, `Härtung`, `Druckprobe`, in `pr-review-loop` `Review R1 Tests`, `Review R1 Korrektheit` und `Review R1 Korrektheit+Verträge…` (wenn sie die Tests-Zuständigkeit haben) und `Delta-Review`.
- „–“: `Spec-Review`, `Spec-Review-H`, `Builder-Check`, `Review R1 Verträge`, `Review R1 sachlich`; alle Nicht-Prüfrollen (Impl, Fix, Design-Pass) lassen das Feld leer wie die übrigen Urteilsspalten.
- Das JSON-Beispiel bei `bewerte` (`auto-feature/SKILL.md`, Agent-Statistik) bekommt `"gekoppelt": 0`.

## 6. Ausreden (zwei Zeilen)

| Ausrede | Realität |
|---|---|
| „Mit Mock ist der Test schneller und isolierter“ | Ein Mock eines eigenen Moduls friert dessen Aufbau ein: Der Test besteht die Mutationsprobe und bricht beim nächsten Umbau ohne Verhaltensänderung. Mocks nur an Systemgrenzen. |
| „Ein Unit-Test der Hilfsfunktion zusätzlich schadet nicht“ | Fängt ein Test auf höherer Ebene denselben Fehler, ist der zweite „Test überflüssig“. An die Funktion gehört nur ein Grenzfall, den keine höhere Ebene gezielt erreicht. |

## 7. Testebenen dieses TF

TF2 ändert Prosa; es gibt keine Unit-Tests auf Skilltext (Feature-File, Teststrategie). Zwei Prüfungen:

- `security-audit/scripts/test_skill_text.py` (liest `pr-review-loop/SKILL.md` und `fix-findings/SKILL.md`, prüft Unterbefehle und Optionen von `agent-stats.py`): läuft in jedem Task, der eine der beiden Dateien ändert, und in der Verifikation. Der Import-Graph findet ihn nicht.
- Druckprobe (TF2-D8): ein `sonnet-high`-Reviewer liest nur das Patch; Ebene ist das Verhalten eines Reviewers unter dem Briefing.

## 8. Abnahmekriterien (DoD aus dem Feature-File)

- **TF2-D1** [Code] „Was einen Test bekommt“ enthält „Wo der Test sitzt“: Ebene je Fehler, überflüssig gegen gekoppelt samt Umhängen von `[Test]`-Belegen, vier Merkmale, Systemgrenzen, Ausnahmen, Vorrang vor `superpowers`.
- **TF2-D2** [Code] Phase A verlangt die Ebenen in der Spec, der Spec-Review prüft sie. Die Ebene ohne Spec ist beschrieben. Jede `Tests:`-Zeile nennt die Ebene, und der Plan-Review prüft Dubletten und gekoppelt geplante Tests.
- **TF2-D3** [Code] Task-Review, Re-Review, Härtung Frage 8, `pr-review-loop` (Tests-Fokus, P2, Briefing, Delta) und `fix-findings` behandeln „Test gekoppelt“ einheitlich: Neuschreiben auf der Ebene, Mutationsbeleg, Re-Review bzw. Delta-Review mit Mutation.
- **TF2-D4** [Code] Die Gegenrichtung gilt für neue und inhaltlich geänderte Tests, an allen Stellen, die heute „neue Tests“ sagen (`auto-feature/SKILL.md:73`, `:167`, `:201`; `pr-review-loop/SKILL.md:177`, `:194`; `fix-findings/SKILL.md` hat keine; abschließend per `grep -n "neue[nrms]* Test"` über die vier Dateien).
- **TF2-D5** [Code] Die Befundlisten von `pr-review-loop` haben dasselbe Format wie vorher (`:209-220` byte-gleich). Die Tests in `security-audit/scripts/test_skill_text.py` sind grün.
- **TF2-D6** [Code] Implementierer-Briefing und `agents/sonnet-high.md`, `agents/sonnet-xhigh.md` verlangen die Ebene aus `Tests:`, Mocks nur an Systemgrenzen und nennen den Vorrang vor `superpowers`.
- **TF2-D7** [Code] Die Abschnitte „Agent-Statistik“ in `auto-feature` und `pr-review-loop` nennen die Rollen mit `gekoppelt` und die mit „–“. Die Rollenliste enthält `Druckprobe`.
- **TF2-D8** [Test] In der Druckprobe meldet ein `sonnet-high`-Reviewer mit dem neuen Briefing (b) als „Test gekoppelt“ und (c) als „Test überflüssig“, (a) nicht. Der PR-Body nennt das Ergebnis beider Briefings. Verfehlt auch die Wiederholung das DoD, steht es unter „Offene Review-Punkte“.

## 9. Druckprobe: Ablauf (Verifikation, Hauptsession)

1. `d=$(mktemp -d) && cd "$d" && git init -q && git apply <worktree>/auto-feature/evals/testebenen/probe.patch` — nur das Patch, kein `erwartet.md`, kein Install.
2. Lauf 1 „alt“: Briefing-Rahmen + Regeltext von `ac90e0f`, `Agent(subagent_type: "sonnet-high", model: "sonnet")`, Beschreibung `TF2 Druckprobe alt`.
3. Lauf 2 „neu“: Rahmen + Regeltext vom TF2-Head, Beschreibung `TF2 Druckprobe neu`.
4. Verfehlt Lauf 2 das DoD: Prosa nachschärfen (eigener Commit, Begründung im PR-Body), Lauf 3 `TF2 Druckprobe neu W`. Mehr als drei Läufe gibt es nicht.
5. Urteile gegen `erwartet.md`; jeder Lauf bekommt `bewerte` mit `gekoppelt`. Ergebnis beider Briefings in den PR-Body.

## 10. Entscheidungen/Annahmen

1. **Ein Kernabschnitt, Verweise an den Prüfstellen** (Ansatz A): eine Definition, sechs Prüfstellen mit ihrer jeweiligen Pflicht.
2. **„Eigenes Modul“** = Code des Repos, außer dem dünnen Adapter, der eine Systemgrenze kapselt. Ohne diese Ausnahme wäre der Mock eines eigenen Mail-Adapters „gekoppelt“, obwohl das Feature-File Mail als Systemgrenze erlaubt.
3. **„Seitenkanal“** nennt Beispiele (Log, interner Zustand, private Felder, DB-Zeile); die DB-Zeile ist durch die Ausnahme „DB-Zustand als Zusage oder ohne Lesezugriff“ begrenzt.
4. **Rang:** „Test gekoppelt“ ist im Task-Review Wichtig (wie „Test überflüssig“), im PR-Review P2 (alle gekoppelten eines PRs zusammen ein Befund, wie die überflüssigen).
5. **Zählung:** Zahl der Tests in angenommenen Befunden (bzw. in der verschickten Liste), nicht der gemeldeten; so wie `angenommen` neben B/W/K. Grund: Die Messung soll echte Kopplung zählen, keine Fehlalarme.
6. **Druckprobe-Rolle mit Wert:** `Druckprobe` prüft Tests, bekommt also `gekoppelt`.
7. **Effort der Implementierung:** Prosa und Eval-Material ohne neue Logik sind „Texte“ → `sonnet-high` (Effort-Regel, mechanisch).
8. **Briefing alt = Stand `ac90e0f`:** zwischen `ac90e0f` und `origin/main` hat sich keine der betroffenen Dateien geändert (`git diff --stat` leer).
9. **Spec parallel zu TF1:** Spec und Plan von TF2 entstehen, während TF1 läuft; vor der Umsetzung wird der TF2-Branch auf den letzten Stand von TF1 gestapelt (Spec/Plan sind eigene Dateien, keine Konflikte).

## 11. Nachträge aus Spec-Review-H R1 (0/10/19)

Diese Nachträge gehen den Abschnitten 3–10 vor, wo sie ihnen widersprechen.

**N1 (W1) Skript dieses Laufs.** `~/.claude/skills/auto-feature` zeigt auf den Haupt-Checkout (`main`), dessen `bewerte` kennt `gekoppelt` nicht. Ab dem ersten Statistik-Eintrag dieses Laufs (TF1 nach dem PR) laufen **alle** Aufrufe von `import`, `bewerte`, `add`, `summarize` mit `/Users/nikolausschauersberger/Projects/skillz/nikskills/.claude/worktrees/testebenen-messung/auto-feature/scripts/agent-stats.py`. Kein Mischbetrieb: das alte Skript kürzt in `bewerte` auf 16 Spalten.

**N2 (W2, W3, Klein) Druckprobe isoliert.** Ersetzt §4.5 (Briefing-Rahmen) und §9:
- Der Rahmen enthält **keine** Zeile `gekoppelt: n` und keinen Befundnamen. Er sagt: alle Tests sind neu, es gibt keine Spec, kein Plan, keine weiteren Tests im Repo. Die Hauptsession leitet B/W/K und `gekoppelt` (= Zahl der als „gekoppelt“ gemeldeten Tests) aus den Urteilen ab.
- Start per `claude -p` aus einem frischen Temp-Verzeichnis **ohne** git-Repo und ohne Werkzeuge: `cd "$d" && claude -p --model sonnet --effort high --tools "" --strict-mcp-config --mcp-config '{"mcpServers":{}}' --setting-sources "" --disable-slash-commands < briefing.txt`. Das Patch steht **inline** im Briefing; damit sind Worktree, `erwartet.md`, Spec, Feature-File und Commit-Texte unerreichbar. Prüfung: Ausgabe ohne Werkzeugaufruf. Eintrag per `add` (Rolle `Druckprobe alt|neu|neu W`, Typ `sonnet-high`, Tokens aus `--output-format json` `usage`, sonst „n/a“).
- Das Rezept (Rahmen wörtlich, Extraktion der Regeltexte, Aufruf) steht in `erwartet.md`; `probe.patch` wird zusätzlich als Datei geliefert, damit sie sich anwenden und mit `vitest` prüfen lässt.

**N3 (W4) Vierter Test (d), Negativkontrolle.** Die Probe bekommt Test (d): mockt eine erlaubte Systemgrenze (Uhr per `vi.useFakeTimers` oder dünner Uhr-Adapter) für einen dritten Fehler, erwartet „kein Befund“. Abweichung vom Default „drei Tests“: Ohne (d) bliebe das größte Betriebsrisiko der Regel, Fehlalarm bei erlaubten Mocks, ungeprüft. DoD TF2-D8 gilt sinngemäß erweitert: (d) wird nicht gemeldet.

**N4 (W5) Systemgrenze und DB, ersetzt den Punkt „Systemgrenzen“ in §3:**
> - **Systemgrenzen:** Gemockt werden darf, was nicht als Code im Repo liegt oder nicht deterministisch ist: LLM, fremde API, Mail, Zeit, Zufall, Dateisystem, Kindprozess, Browser-Speicher, auch über den dünnen eigenen Adapter, der genau diese Grenze kapselt und keine Fachlogik enthält. Eigenes Modul ist jeder andere Code des Repos, auch ein Repository- oder Service-Modul über der DB. Die DB selbst (Client, ORM) wird nur zur Fehlerinjektion gemockt (etwa ein simulierter P2034); ein DB-Mock sonst zählt wie der Mock eines eigenen Moduls.

**N5 (W6) Bedingung für Merkmale 1 und 2, Weg ohne Neuschreiben.** Merkmale 1 und 2 lauten: „Er mockt ein eigenes Modul (oder die DB außerhalb der Fehlerinjektion), obwohl die Ebene den Fehler mit ihren Eingaben oder einem erlaubten Mock an einer Systemgrenze gezielt auslöst.“ / „Er prüft Aufrufzahl, -reihenfolge oder -argumente eines eigenen Moduls, obwohl die Ebene das Ergebnis lesen kann.“ Fehlerinjektion über ein eigenes Modul, wenn keine Eingabe der Ebene und keine Systemgrenze den Fehler auslöst, ist nicht gekoppelt. Der Befund nennt die konkrete Eingabe auf der Ebene, die den Fehler auslöst. Lässt sich ein gemeldeter Test nicht neu schreiben, lehnt der Fixer mit Beleg ab bzw. der Befund bleibt offen; gestrichen wird ein gekoppelter Test nie.

**N6 (W7) Ausnahme über den Inhalt.** „Nie gekoppelt sind Tests, die Barriere oder Latch, `pg_locks`, einen simulierten Deadlock (P2034), einen Grenzwert gegen die echte DB oder eine fremde Org bzw. einen fremden Besitzer prüfen (Review-Focus-Klassen 1, 2, 4, 5).“ Ersetzt „Tests aus der Review-Focus-Checkliste“.

**N7 (W8) Task-Review mit Ebene.** Ins Task-Review-Briefing kommt die Zeile `Tests:` des Tasks mit Ebene. Der Reviewer prüft gegen diese Ebene; weicht er ab, nennt er den Grund.

**N8 (W9) Geschwister begrenzt.** „Geschwister“ (`fix-findings`) und „Klasse statt Instanz“ (Härtung) erfassen für „Test gekoppelt“ und „Test überflüssig“ nur neue oder inhaltlich geänderte Tests des PRs bzw. TF.

**N9 (W10) Standardumfang an der Ebene.** `auto-feature/SKILL.md:78` bekommt: „… je Einheit mit Logik, an der Ebene aus ‚Wo der Test sitzt‘“. Ein Reviewer fordert nie zugleich „Test fehlt“ an der Hilfsfunktion und „Test überflüssig“.

**N10 (Klein, angenommen):**
- Zeilen: Trennung Durchsicht/Fix `:190`; Ausreden `:291-314`, die zwei Zeilen kommen nach „Im Zweifel lieber ein Test mehr“.
- `:89` „außer einem, der einen `[Test]`-Punkt belegt“ bekommt dieselbe Dubletten-Ausnahme wie `:27`.
- §7 korrigiert: `test_skill_text.py` prüft Skripte von `security-audit` und liest aus `pr-review-loop` nur die Kopfzeile; er läuft trotzdem bei jeder Änderung an `pr-review-loop`/`fix-findings`. Das `bewerte`-Beispiel mit `"gekoppelt": 0` läuft einmal gegen das TF1-Skript (Verifikation).
- „Überflüssig“ gilt auch für den zweiten Test desselben Fehlers auf **gleicher** Ebene (bleibt: der mit `[Test]`-Beleg, sonst der aussagekräftigere). Kleine Erweiterung des Defaults, gleicher Grund wie bei tieferer Ebene.
- „Gezielt“: mit Eingaben dieser Ebene **oder erlaubten Mocks an Systemgrenzen**, deterministisch, ohne Timing.
- „Intern“: nicht Teil der Schnittstelle, die Aufrufer außerhalb des Moduls nutzen, auch wenn nur für Tests exportiert.
- Probe: das zweite Modul ist Fachlogik (kein Logger/Mailer). `probe.patch` wird einmal mit installiertem `vitest` im Temp-Verzeichnis geprüft (Mutation Fehler 1 → (a) und (c) rot, Fehler 2 → nur (b), Fehler 3 → nur (d)); Ergebnis in `erwartet.md`. Scheitert die Installation (Netz), steht das dort.
- `:130` Pflichtsatz: Neuschreiben eines gekoppelten Tests entfernt Aufrufzahl-Assertions zulässig; der Bericht nennt es.
- `Druckprobe` gehört in `PRUEFROLLEN` (`agent-stats.py:298`): erledigt in TF1 (Spec TF1 nachgetragen). Druckprobe bekommt B/W/K und `gekoppelt` (gemeldete).
- §5: `Repro` „–“; `Review R1 Korrektheit+Verträge` und `Korrektheit+Verträge-AF` mit Wert.
- Ausnahme DB-Zustand: ausdrücklich auch, wenn ein DoD-Punkt den DB-Zustand nennt.
- Effort: Der Probe-Task geht an `sonnet-xhigh` (Modul mit Verzweigungen); die Prosa-Tasks an `sonnet-high`.
- Nach Umhängen oder Neuschreiben zieht der Schreibende die Zuordnung `TFn-Dm → …` im Bericht nach, die Hauptsession in Plan und PR-Body.
- `agents/sonnet-xhigh.md` bekommt den Satz an seinen einzigen Absatz (es hat keinen Punkt „Umsetzung“).
- `pr-review-loop`: `gekoppelt: n` auch im Ausgabe-Teil des Reviewer-Briefings (`:202-205`).

**Abgelehnt:** „Abweichende (nicht nur engere) Teststrategie aus `CLAUDE.md` geht vor“: Das Feature-File nennt „engere Regeln“; eine abweichende Strategie bleibt durch den bestehenden Vorrang von `CLAUDE.md` (`auto-feature/SKILL.md:13`) für Befehle und Konventionen geregelt.

## 12. Nachträge aus Spec-Review-H R2 (0/6/15)

Gehen §3–§11 vor. Alle Wichtigen angenommen, die Kleinen bis auf die genannten.

- **M1 (W1) Dublette mit gekoppeltem Test:** Fangen zwei Tests denselben Fehler und ist einer gekoppelt, bleibt der nicht gekoppelte, der gekoppelte ist „Test überflüssig“ (unabhängig von der Ebene). Sonst bleibt der höhere; auf gleicher Ebene der mit `[Test]`-Beleg, sonst der, der das Ergebnis der Ebene liest statt eines Seitenkanals, sonst der ältere. Ersetzt „der aussagekräftigere“ in N10.
- **M2 (W2) Dublette mit Beleg:** Der Befund „Test überflüssig“ als Dublette nennt die Mutation, bei der beide Tests rot werden. Wer streicht, führt sie vorher aus und nennt das Ergebnis im Bericht bzw. in der Entscheidungstabelle; wird nur einer rot, ist es keine Dublette und es wird nicht gestrichen. Damit bleibt der Wegfall von Re-Review/Delta-Review bei reinem Streichen (`auto-feature/SKILL.md:182`, `pr-review-loop/SKILL.md:138`) bestehen.
- **M3 (W3) „Test fehlt“ mit Ebene:** Ein Befund „Test fehlt“ nennt die Ebene nach „Wo der Test sitzt“; der Test entsteht dort, auch wenn die Mutation in einer Hilfsfunktion liegt. Stellen: `auto-feature/SKILL.md:174`, `:207`, `pr-review-loop/SKILL.md:193`, `fix-findings/SKILL.md:72`.
- **M4 (W4) Teststrategie aus `CLAUDE.md` geht vor** (korrigiert die Ablehnung in §11): Der Kerntext sagt „Die Teststrategie aus `CLAUDE.md` geht vor (`auto-feature/SKILL.md:20`), auch wenn sie weiter ist: Mockt sie etwa den DB-Client, weil das Repo keine Test-DB hat, ist ein DB-Mock dort kein Befund.“ Die Ablehnung in §11 entfällt.
- **M5 (W5) Probe in drei Testdateien:** (a) und (c) in einer Datei ohne `vi.mock`, (b) in einer eigenen Datei mit `vi.mock` des zweiten Moduls, (d) in einer eigenen Datei mit `vi.mock` des dünnen Uhr-Adapters (statt `vi.useFakeTimers`) an der öffentlichen Funktion. Jeder der drei Fehler besteht für sich die Frage nach dem Laufzeitfehler.
- **M6 (W6) `claude -p` sauber:** Aufruf mit `env -u CLAUDECODE -u CLAUDE_EFFORT -u CLAUDE_CODE_CHILD_SESSION -u CLAUDE_CODE_SESSION_ID -u CLAUDE_CODE_MESSAGING_SOCKET` (und alle `ANTHROPIC_*`, Vorbild `security-audit/evals/run_eval.py:140-144`), dazu `--output-format json --no-session-persistence`. Das Rezept in `erwartet.md` nennt die Liste wörtlich.
- **Klein angenommen:**
  - N2 ersetzt nur §9 Schritte 1–3; Schritte 4 (höchstens drei Läufe, Nachschärfen in eigenem Commit) und 5 (Auswertung, PR-Body) gelten. Das Nachschärfen bleibt allgemein, ohne Muster aus der Probe.
  - Rollen: `Druckprobe-alt` (altes Briefing), `Druckprobe` (neu), `Druckprobe W` (Wiederholung, neu); so trennt `gruppe()` alt und neu. Eintrag per `add`, danach `bewerte` mit B/W/K (gemeldete Befunde), `angenommen` (Urteile, die mit `erwartet.md` übereinstimmen) und `gekoppelt` (gemeldete).
  - Skill-Stand: Die Zeilen dieses Laufs tragen den Stand des TF1-Branches (Skript aus dem TF1-Worktree); das steht im Abschlussbericht.
  - Ohne Spec und ohne Nachbartests: die öffentliche Schnittstelle des neuen Moduls. Der Probe-Rahmen sagt das ausdrücklich.
  - `gekoppelt: n` nur in den Ausgabe-Teil der Reviewer mit Tests-Zuständigkeit.
  - `agents/*.md`: „Mocks nur an Systemgrenzen, wie im Briefing bzw. in `auto-feature`, ‚Wo der Test sitzt‘ definiert“.
  - Die Zeile `Tests:` nennt je Test auch Mocks (`Mock: <Grenze>` oder ohne), damit der Plan-Review Merkmale 1, 2, 4 sieht.
  - Der Plan führt §3, N4–N6, N10, M1–M4 zu **einem** Wortlaut zusammen, den der Implementierer übernimmt.
  - P2 (`pr-review-loop/SKILL.md:177`) und Geschwister-Kriterium (`fix-findings/SKILL.md:73`) nennen Dubletten ausdrücklich.
  - Messphasen: `auto-feature/SKILL.md` vermerkt einen „Bruch“: Ab diesem Stand enthalten B+W der Task-Reviews die neuen Befundtypen (Vergleiche über die Grenze nur mit `--nach-version`).

## 13. Design-Pass Dubletten-Beleg (zweiter Fund)

Task-Review T3 (W1) und T4 (K1) fanden dieselbe Eigenschaft: An den Prüfstellen stand „die Mutation, bei der beide Tests rot werden“ (aus M2), der Kerntext verlangt mehr. Verbindlich überall: **Der Befund nennt eine Mutation, die den benannten Laufzeitfehler des zu streichenden Tests nachbildet und bei der der bleibende Test rot wird; fängt der zu streichende darüber hinaus einen eigenen Fehler, ist er keine Dublette. Wer streicht, führt sie vorher aus und nennt das Ergebnis.** Ersetzt M2. Umsetzung als Design-Pass ohne neue Review-Runde.

## 14. Offene Review-Punkte

(noch keine)
