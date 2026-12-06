# TF3 PR-Prüfung und Agent-Typ per Skript – Design

Feature-File: `docs/features/2026-12-05-pruefen-statt-vertrauen.md`, Abschnitt „TF3“ (bindend) und Abschnitt 0. Basis: Branch `skills/hauptsession-waechter` (TF2, `0313381`), gestapelt. Recherche: Zeilenbelege unten beziehen sich auf diesen Stand.

## 1. Ziel und Warum

Drei Prosa-Regeln der `auto-feature`-Hauptsession werden zu Code, weil sie sich ohne Urteil entscheiden lassen (Leitsatz Abschnitt 0):

1. **PR-Prüfung:** Binär-Check und „Tests im Diff“ sind awk-Rezepte, die die Hauptsession abschreibt (`auto-feature/SKILL.md:286-287`, `:304`); ob der Body vollständig ist (Herkunft, DoD-Haken), prüft niemand vor `gh pr create`. Neu: `pr-check` rechnet beides selbst und prüft den Body; ein Hook ruft es vor `gh pr create` auf.
2. **Agent-Typ:** Die Effort-Regel mit zwei Messphasen nach gerader/ungerader Nummer (`:174`, `:195-214`) entscheidet die Hauptsession aus Tabellen. Neu: `agent-stats.py typ` liefert Agent-Typ, Modell und Rollen-Namen.
3. **Branch-Namen ohne „-f“** (`:307`): bisher Prosa. Neu: Hook beim Anlegen per Bash und per `EnterWorktree`.

## 2. Ansätze

- **A (gewählt): Bibliothek im Hook-Ordner + dünne CLI.** Die Logik liegt in `auto-feature/hooks/prpruefung.py` (Python 3.9, Standardbibliothek, wie die übrigen Hook-Module); `auto-feature/scripts/pr-check.py` ist eine CLI, die das Modul importiert; `hauptsession.py` ruft es im neuen Modus `pr`. Vorteil: ein Rechenweg für Hook und Handaufruf; Pfadtest und Ladetest (`test_hookpfade.py`) gelten unverändert.
- B: alles in `agent-stats.py`. Verworfen: `agent-stats.py` hat keinen 3.9-Vertrag (E7 aus TF2), und die Hooks laufen unter `/usr/bin/python3` 3.9.
- C: PR-Prüfung nur als CLI ohne Hook. Verworfen: TF3-D1 verlangt den Block vor `gh pr create`.

## 3. Andockpunkte (Ist → Soll)

| Ort | Ist | Soll |
|---|---|---|
| `auto-feature/hooks/prpruefung.py` | – | neu: Diffzählung, Binär-Check, Body-Prüfung, DoD aus Feature-File |
| `auto-feature/scripts/pr-check.py` | – | neu: CLI `zaehle` und `pruefe` |
| `auto-feature/hooks/hauptsession.py` | Modi `bash`, `agent`, `edit`, `skill`, `once` (`:41-48`), Prüfer je (skill, modus) (`:853-861`) | neue Modi `pr` (Bash) und `worktree` (`EnterWorktree`) für `auto-feature`; `NS-BRANCH` zusätzlich im bestehenden `bash`-Prüfer von `auto-feature` |
| `auto-feature/hooks/shellzerlegung.py` | `zerlege()` gibt nur `.befehle`; Heredoc-Körper liegt in `_Lauf.store` (`:368`, `:622`, `:827`) | Body aus `--body "$(cat <<'EOF' … EOF)"` zurückgewinnbar (§ 4.3) |
| `auto-feature/SKILL.md` Frontmatter (`:7-39`) | fünf Einträge, alle 10 s, `continue` | zwei neue Einträge (§ 4.1) |
| `auto-feature/hooks/frontmatter.py`, `test_hookpfade.py` (`:40-67`) | kennt die fünf Einträge | kennt die neuen; `onFailure: block` am `pr`-Eintrag erlaubt |
| `auto-feature/scripts/agent-stats.py` | Unterbefehle bis `tests-im-diff` (`:1286-1362`), `ROLLEN` `:400-403` | Unterbefehl `typ` (§ 4.6) |
| `auto-feature/SKILL.md` Prosa | awk-Rezepte `:286-287`, `:304`; Effort-Tabellen `:174`, `:195-214`; Branch-Regel `:307` | Aufrufe von `pr-check.py` und `typ`, Sätze mit Regel-ID (TF3-D5) |
| `auto-feature/hooks/test_hauptsession_befehle.py` (`:84-87`, `:114`), `test_briefing_befehle.py` (`:67-70`) | pinnen die awk-Rezepte | pinnen die neuen Aufrufe |
| `auto-feature/evals/hooks/live_probe_skill.py` | sechs Schritte | Schritt `enterworktree` (§ 4.7) |

## 4. Verhalten im Einzelnen

### 4.1 Frontmatter von `auto-feature`

Zusätzlich zu TF2:

- `matcher: "Bash"`, Befehl `'/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/hauptsession.py" auto-feature pr'`, `timeout: 30`, `onFailure: block`.
- `matcher: "EnterWorktree"`, Befehl `… hauptsession.py auto-feature worktree`, `timeout: 10`, `onFailure: continue`.

`onFailure: block` am `pr`-Eintrag (E1): Ein Timeout der PR-Prüfung soll `gh pr create` nicht durchlassen. Der Modus `pr` kehrt bei jedem anderen Befehl nach der Zerlegung sofort zurück, ein Timeout trifft also praktisch nur `gh pr create`. Ein fehlendes Skript sperrt ohnehin per Exit 2 (Pfadtest TF1-D9 sichert die Pfade).

### 4.2 Modus `pr`: wann geprüft wird

- Nur mit aktiver `auto-feature`-Marke (wie TF2, § 4.3 der TF2-Spec); ohne Marke Exit 0 ohne Ausgabe. Mit `agent_id` (Subagent) keine Prüfung.
- Geprüft wird jeder Teilbefehl mit `gh` und Kopf `pr create` (`_gh_kopf`, `hauptsession.py`). Alle übrigen Befehle: Exit 0.
- Fehlerverhalten: Mit aktiver Marke fail-closed für `gh pr create` (ein Fehler der Prüfung ist ein Block `NS-HOOK` mit Hinweis auf den Handaufruf `pr-check.py pruefe`), sonst fail-open (TF2 E3).
- Feature-File: `marke.verlange_daten(eingabe, "auto-feature", "feature_file")`; ohne Startdaten blockt `NS-MARKE` mit dem Startbefehl (TF2-D10).

### 4.3 Body lesen

Quellen, in dieser Reihenfolge, letzte Angabe gewinnt wie bei `gh`:
- `--body <text>`/`-b <text>` (auch `--body=<text>`), als zerlegtes Wort.
- `--body "$(cat <<'EOF' … EOF)"` und `"$(cat <<EOF …)"`: der Heredoc-Körper (gequotet wörtlich; ungequotet nur, wenn er keine Expansion enthält, sonst unlesbar). `shellzerlegung` bekommt dafür eine öffentliche Funktion `heredoc_text(befehl, wort_index) -> str | None` o. ä., die den Körper aus dem `store` liefert; das bestehende Verhalten von `zerlege()` bleibt.
- `--body-file <pfad>`/`-F <pfad>`: Datei relativ zum Verzeichnis des Befehls (`befehl.verz`), höchstens 1 MB, UTF-8.

**Unlesbar** (Block `NS-PR` mit Hinweis „Body in eine Datei schreiben und `--body-file <pfad>` in einem eigenen Aufruf nutzen“): kein Body, `--body-file -`, Datei fehlt (auch wenn derselbe Aufruf sie erst schreibt), Body mit unaufgelöster Expansion, `--fill`, `--fill-first`, `--fill-verbose`, `--web`, `--template`, `--recover`.

### 4.4 Prüfungen (`pruefe`)

Alle Abweichungen werden gesammelt; die Meldung nennt jede (TF3-D1). Regel-ID `NS-PR`.

1. **Draft:** `--draft`/`-d` gesetzt → Abweichung („nie Draft“).
2. **Basis und Kopf:** Basis aus `--base`/`-B`, sonst `origin/HEAD` (wie `_default_branch`), gerechnet wird gegen das lokale `origin/<basis>` (kein Netz; die Hauptsession hat vorher gefetcht). Fehlt `origin/<basis>` lokal → Abweichung „`git fetch` fehlt“. `--head`/`-H` mit einem anderen Branch als dem aktuellen, `-R`/`--repo` mit einem anderen Repo als `origin` → Abweichung „nicht bestimmbar, aus dem Worktree des Kopf-Branchs aufrufen“. Kopf = aktueller Branch im Verzeichnis des Befehls (losgelöstes HEAD → Abweichung).
3. **Branch-Name:** Kopf-Branch enthält „-f“ → Abweichung.
4. **Binär-Check:** `git diff --numstat origin/<basis>...HEAD`, jede Zeile mit `-` in Spalte 1 → Abweichung mit Dateiname. Bewusst mit Umbenennungserkennung wie das bisherige Rezept (E2).
5. **Herkunft:** erste Zeile des Bodys (ohne führende Leerzeilen und BOM, ohne Leerraum am Rand) ist genau `Herkunft: auto-feature`.
6. **Tests im Diff:** Der Body enthält eine Zeile mit „Tests im Diff“, und in dieser Zeile oder der nächsten nichtleeren Zeile steht genau der berechnete Text `Test +<t> · Code +<c> · Verhältnis <v>` (§ 4.5). Fehlt die Zeile → Abweichung „fehlt“; anderer Wert → Abweichung mit beiden Werten.
7. **DoD:** TF = erste ID `TF<n>[a-z]?-D<m>` im Abschnitt `## DoD` des Bodys, sonst im ganzen Body; ohne ID → Abweichung „DoD-Abschnitt ohne TF-ID“. Die DoD-IDs des TF liest es aus dem Feature-File (Marke): alle `**TF<n>-D<m>**`-Marken im Abschnitt `### TF<n>:` bis zur nächsten `###`/`##`-Überschrift. Jede ID muss im Body als Checkbox-Zeile vorkommen: `^\s*[-*] \[( |x|X)\] .*\bTF<n>-D<m>\b`. Angehakt und offen gelten gleich (offene `[Durchklick]`- und nicht bestandene Punkte). Hat das Feature-File für dieses TF keine IDs (ältere Files, Spec vergibt sie), entfällt die DoD-Prüfung mit dem Hinweis „DoD-IDs nicht im Feature-File, nicht geprüft“ in der Ausgabe von `pruefe` (kein Block, E3).

Ohne Abweichung: Exit 0 ohne Ausgabe (Hook) bzw. `pr-check: ok` (CLI).

### 4.5 Zählung „Tests im Diff“ (TF3-D2)

Genaue Portierung des awk-Befehls (`SKILL.md:304`) auf `git -c core.quotePath=false diff --numstat --no-renames origin/<basis>...HEAD`, Zeile für Zeile in dieser Reihenfolge: Spalte 1 `-` → überspringen; Pfad passt `\.config\.[^/]+$` → überspringen; Pfad ohne Code-Endung `\.(ts|tsx|mts|cts|js|jsx|mjs|cjs|py|go|rb|java|kt|rs|cs|php|swift)$` (groß/klein unterschieden wie awk) → überspringen; Testmuster (`(^|/)(tests?|__tests__|testing|__mocks__|__fixtures__|fixtures)/` oder `test-(helpers|fixtures|utils)|(^|/)conftest\.py$|[._-](test|spec|testdaten|setup)\.[^/]+$|_test\.(go|py)$|(^|/)test_[^/]*\.py$`) → Test; sonst Code. Ausgabe `Test +%d · Code +%d · Verhältnis %s` mit `%.1f` (Rundung wie awk/C-`printf`, also round-half-even auf Binärwert; Python-`"%.1f"` verhält sich gleich) bzw. `–` bei Code +0. Pfade mit Tab oder Zeilenumbruch: wie git sie mit `core.quotePath=false` ausgibt (Grenze § 8).

### 4.6 `agent-stats.py typ` (TF3-D4)

Aufruf: `agent-stats.py typ <rolle> [--tf TF<n>] [--task T<n>] [--runde <r>] [--korrektur <k>] [--bereiche db,sperre,job,zustandsautomat,migration,rawsql] [--mechanisch] [--impl <Impl|Impl-M|Impl-V>] [--impl-typ <typ>] [--kontext <tokens>] [--neue-logik]`, `<rolle>` ∈ `spec-review`, `plan-review`, `impl`, `task-review`, `re-review`, `fix`, `haertung`, `fix-haertung`, `design-pass`.

Ausgabe (eine Zeile, stabil für die Hauptsession): `typ=<agent-typ> model=<opus|sonnet> rolle="<Rolle>" beschreibung="<TF> <Rolle>"` und bei Fix zusätzlich `weg=<fortsetzung|frisch>` und `danach=<re-review|task-review>`; bei Fehlern Exit 2 mit Meldung. Nummern: erste Ziffernfolge (`TF2a` → 2, `T2a` → 2, `T1+T2` → 1, `Task 9a` → 9).

Entscheidungstabelle (heutige Regel, Recherche § 1):

| Rolle | Fall | Typ | Rolle im Namen |
|---|---|---|---|
| spec-/plan-review | TF gerade | opus-high | `Spec-Review-H R<r>` / `Plan-Review-H R<r>` |
| | TF ungerade | opus-xhigh | `Spec-Review R<r>` / `Plan-Review R<r>` |
| impl | `--mechanisch` (ohne Bereiche) | sonnet-high | `Impl T<n>` |
| | Bereich sperre, migration oder zustandsautomat | sonnet-xhigh | `Impl T<n>` |
| | sonst nicht mechanisch (auch reine Logik ohne Bereich, im Zweifel, Misch), Task gerade | sonnet-high | `Impl-M T<n>` |
| | dito, Task ungerade | sonnet-xhigh | `Impl-V T<n>` |
| task-review | Bereich sperre oder migration | sonnet-xhigh | `Task-Review T<n>` |
| | sonst | sonnet-high | `Task-Review T<n>` |
| re-review | immer | sonnet-high | `Re-Review T<n> R<k>` (k ∈ 1, 2) |
| fix | `--kontext` ≤ 250000, keine Ausnahme | Typ des Implementierers | Zeile des Implementierers (`weg=fortsetzung`, `danach=re-review`) |
| | `--kontext` > 250000, keine Ausnahme | Typ des Implementierers | `Fix T<n>` (`weg=frisch`, `danach=re-review`) |
| | Ausnahme: Implementierer sonnet-high, nicht `Impl-M`, Fix mit `--neue-logik` oder xhigh-Bereich | sonnet-xhigh | `Fix T<n>` (`weg=frisch`, `danach=task-review`) |
| | `Impl-M`, Fix ohne sperre/migration/zustandsautomat | sonnet-high | wie keine Ausnahme |
| | `Impl-M`, Fix mit sperre/migration/zustandsautomat | sonnet-xhigh | `Fix T<n>` (`weg=frisch`, `danach=task-review`, Hinweis „`Impl-M`-Zeile auf abgebrochen setzen“) |
| haertung | immer | sonnet-xhigh | `Härtung` |
| fix-haertung | immer | sonnet-xhigh | `Fix Härtung` |
| design-pass | immer | sonnet-xhigh | `Design-Pass` |

Festlegungen zu mehrdeutigen Stellen (E4): reine Logik ohne Bereich = nicht mechanisch (Zweifelsregel `:204`); „etwa 250k“ = 250000, `--kontext` ist der `subagent_tokens`-Wert der letzten Notification; `T1+T2` vereinigt die Bereiche, die der Aufrufer angibt; Design-Pass = `sonnet-xhigh` (schreibt die Änderung eines Design-Passes, wie Härtungs-Fixes); `Zustandsautomat` zählt beim Impl-Ausschluss, nicht beim Task-Review (wie heute). Die Verfügbarkeit der Agent-Typen kennt das Skript nicht; Fallback (`general-purpose`, „Effort nicht garantiert“; `opus-high` fehlt → `opus-xhigh` mit gewohnter Rolle) bleibt Prosa.

Jede ausgegebene Rolle steht in `ROLLEN` (sonst sperrte `NS-ROLLE` den Aufruf); die Tabelle ist ein Literal (TF2 E7).

### 4.7 `NS-BRANCH`: Branch-Namen ohne „-f“ (TF3-D3)

- **Bash** (im bestehenden `bash`-Prüfer von `auto-feature`, mit aktiver Marke, ohne `agent_id`): der neue Branch-Name aus `git checkout -b|-B <n>`, `git switch -c|-C|--create|--force-create <n>`, `git worktree add -b|-B <n> …`, `git worktree add <pfad>` ohne `-b`/`-B`/`--detach` (git legt Branch `basename(<pfad>)` an), `git branch <n> [<start>]` (Anlegen, ohne Lese- oder Löschoptionen), `git branch -m|-M [<alt>] <neu>`. Enthält er „-f“ → Block `NS-BRANCH` mit Ersatz (anderer Name). Name aus unaufgelöster Variable → Block (unbestimmbar). Gebündelte Optionen mit Wert über `_buendel` (TF2).
- **`EnterWorktree`** (Modus `worktree`): Mit `tool_input.name`: Branch = `worktree-<name>` (Annahme aus der Doku zu `--worktree` und den lokalen `worktree-agent-<hex>`-Branches, Recherche § 4); enthält er „-f“ → Block. Folge: Jeder Name, der mit „f“ beginnt, ist gesperrt (`worktree-feat-x`); die Meldung sagt das. Mit `tool_input.path`: kein neuer Branch, frei. Ohne beides: frei (Werkzeug lehnt ab).
- **Probe:** `live_probe_skill.py` bekommt einen Schritt `enterworktree`: der Probe-Agent ruft `EnterWorktree` mit `name: "fprobe"` auf; erwartet `NS-BRANCH` im `tool_result`. `EnterWorktree` kommt in `--allowedTools`. Zusätzlich wertet die Probe aus, ob der Hook überhaupt feuerte (sonst „nicht bestanden: Hook feuert nicht für EnterWorktree“). Die Ableitung `worktree-<name>` ohne Block (Name ohne „f“) belegt die Probe nicht; sie bleibt Annahme (§ 8).

### 4.8 CLI `pr-check.py`

- `pr-check.py zaehle --basis <b>`: gibt den Binär-Check (Liste `BINÄR: <datei>` oder `Binär-Check: leer`) und die Zeile `Test +… · Code +… · Verhältnis …` aus. Ersetzt beide awk-Rezepte im Skill.
- `pr-check.py pruefe --basis <b> --body-file <f> [--feature-file <pfad>] [--draft]`: dieselbe Prüfung wie der Hook; Feature-File ohne Angabe aus der Marke der Session ist hier nicht verfügbar, also Pflicht, wenn DoD geprüft werden soll (sonst Hinweis „DoD nicht geprüft“). Exit 0 ok, 1 Abweichungen, 2 Bedienfehler.
- Läuft unter `/usr/bin/python3` 3.9, `__main__`-Schutz, importiert `prpruefung` über den eigenen Pfad.

### 4.9 Prosa (TF3-D5)

`auto-feature/SKILL.md`: Binär-Check und „Tests im Diff“ durch `pr-check.py zaehle` ersetzen, Satz mit `NS-PR` zur Body-Prüfung (Hook prüft vor `gh pr create`, Handaufruf `pr-check.py pruefe`); Effort-Tabellen und Messphasen-Zuordnung durch Aufrufe von `typ` ersetzen (Begründungen, Messphasen-Ergebnisse und Ende-Kriterien bleiben Prosa, sie sind Urteil bzw. Verlauf); Branch-Regel als Satz mit `NS-BRANCH`. `README.md`: Regel-IDs `NS-PR`, `NS-BRANCH`, Modi `pr`, `worktree`. `agents/*.md:3` und `README.md:22` verweisen statt der Regel auf `typ`, wo sie die Regel wiederholen.

## 5. Testebenen

Vorhandene Ebenen vor neuen:
- **Hook-Prozess** `hauptsession.py auto-feature pr|bash|worktree` mit aktiver Marke, echtes Fixture-Repo mit bare-`origin` (wie `test_hauptsession_fixer.py`), ohne Mock: TF3-D1, TF3-D3.
- **CLI** `pr-check.py zaehle` auf Fixture-Repos mit dem bisherigen awk-Befehl als Orakel (beide laufen im Test; der awk-Befehl ist die Zusage nach außen, TF3-D2).
- **CLI** `agent-stats.py typ` als Kindprozess (wie `test_agent_stats.py`), Fall-Tabelle als Testdaten, die aus der heutigen Prosa abgeschrieben ist, nicht aus dem neuen Code (TF3-D4).
- **Repo-Dateien**: `test_hookpfade.py` (neue Einträge), `test_hauptsession_befehle.py` und `test_briefing_befehle.py` (neue Aufrufe vorgeschrieben und frei).
- **Live-Probe** (Verifikation, nicht Suite): Schritt `enterworktree`.

## 6. Abnahmekriterien

| ID | Nachweis | Kriterium (Kurzform) | Wo |
|---|---|---|---|
| TF3-D1 | [Test] | `gh pr create` im Lauf geblockt bei Binärdatei, falscher erster Zeile, fehlender/abweichender „Tests im Diff“, fehlendem DoD-Punkt, `--draft`, unlesbarem Body; Meldung nennt jede Abweichung; vollständiger PR frei mit `--body`, `--body-file`, Heredoc, auch mit offenen Checkboxen | § 4.2–4.4 |
| TF3-D2 | [Test] | `pr-check.py` zählt wie der awk-Befehl, auch mit Umbenennungen, Binärdateien, `*.config.*`, Code +0 | § 4.5 |
| TF3-D3 | [Test] | Branch mit „-f“ beim Anlegen per Bash und `EnterWorktree` geblockt, andere frei | § 4.7 |
| TF3-D4 | [Test] | `typ` gleich den Tabellen vor dem Umbau für alle genannten Fälle | § 4.6 |
| TF3-D5 | [Code] | `auto-feature` ruft `pr-check.py` und `typ` auf statt Rezepten und Tabellen | § 4.9 |

## 7. Entscheidungen/Annahmen

- **E1 `onFailure: block` am `pr`-Eintrag** statt `continue` (TF2-Default): sonst ließe ein Timeout `gh pr create` ungeprüft durch; Default „Timeout 30 s“ aus dem Feature-File übernommen.
- **E2 Binär-Check mit Umbenennungserkennung** wie das heutige Rezept (`:286`), Zählung ohne (`--no-renames`) wie heute: beide Zusagen bleiben wörtlich gleich; eine reine Umbenennung einer Binärdatei bleibt im Binär-Check unsichtbar (wie heute, § 8).
- **E3 Feature-File ohne DoD-IDs für das TF:** DoD-Prüfung entfällt mit Hinweis statt Block, denn die Spec vergibt dann die IDs (`SKILL.md` Start-Schritt 1), und `pr-check` kennt die Spec nicht. Vorsichtigere Alternative (Block) würde ältere Läufe ohne Ausweg sperren.
- **E4 Mehrdeutigkeiten der Effort-Regel** wie in § 4.6 festgelegt; die Festlegungen kommen als Satz in den Skilltext, damit Prosa und `typ` übereinstimmen.
- **E5 TF aus dem `## DoD`-Abschnitt zuerst**, erst dann aus dem ganzen Body: Merge-Hinweise und Reasoning-Weg nennen Vorgänger-TFs (Feature-File: „erste ID im Body“; Präzisierung, keine Abweichung im Ergebnis bei Bodies nach `SKILL.md`).
- **E6 `NS-BRANCH` im bestehenden `bash`-Prüfer** statt im Modus `pr`: gleicher Zeitpunkt, kein dritter Python-Prozess je Bash-Aufruf.
- **E7 `EnterWorktree`-Branch = `worktree-<name>`** (Annahme, § 4.7); die Probe zeigt nur, dass der Hook feuert und blockt.
- **E8 Kein Netz:** `pr-check` fetcht nicht; fehlt `origin/<basis>`, meldet es das als Abweichung.

## 8. Grenzen

- Ob `EnterWorktree` mit `name` wirklich `worktree-<name>` anlegt, ist unbelegt; die Probe belegt Feuern und Block.
- Gestapelte TFs legen ihre Worktrees per Bash an (`EnterWorktree` zweigt vom Default-Branch ab).
- Branches, die anders entstehen (`git push origin x:neu-f`, `gh pr checkout`, git-Aliasse, Skripte), sieht `NS-BRANCH` nicht.
- Body aus Quellen, die zur Hook-Zeit nicht lesbar sind, blockt (§ 4.3); Ausweg steht in der Meldung.
- `gh pr create` außerhalb des Lauf-Worktrees mit `--head`/`-R` blockt als unbestimmbar.
- Eine reine Umbenennung einer Binärdatei zeigt der Binär-Check nicht (wie heute).
- `typ` kennt die Verfügbarkeit der Agent-Typen nicht; die Bereiche eines Tasks bestimmt die Hauptsession.
