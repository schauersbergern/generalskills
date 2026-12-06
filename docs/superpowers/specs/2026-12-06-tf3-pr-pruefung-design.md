# TF3 PR-Prüfung und Agent-Typ per Skript – Design

Feature-File: `docs/features/2026-12-05-pruefen-statt-vertrauen.md`, Abschnitt „TF3“ (bindend) und Abschnitt 0. Basis: Branch `skills/hauptsession-waechter` (TF2, `0313381`), gestapelt. Recherche: Zeilenbelege unten beziehen sich auf diesen Stand.

## 1. Ziel und Warum

Drei Prosa-Regeln der `auto-feature`-Hauptsession werden zu Code, weil sie sich ohne Urteil entscheiden lassen (Leitsatz Abschnitt 0):

1. **PR-Prüfung:** Binär-Check und „Tests im Diff“ sind awk-Rezepte, die die Hauptsession abschreibt (`auto-feature/SKILL.md:286-287`, `:304`); ob der Body vollständig ist (Herkunft, DoD-Haken), prüft niemand vor `gh pr create`. Neu: `pr-check` rechnet beides selbst und prüft den Body; ein Hook ruft es vor `gh pr create` auf.
2. **Agent-Typ:** Die Effort-Regel mit zwei Messphasen nach gerader/ungerader Nummer (`:174`, `:195-214`) entscheidet die Hauptsession aus Tabellen. Neu: `agent-stats.py typ` liefert Agent-Typ, Modell und Rollen-Namen.
3. **Branch-Namen ohne „-f“** (`:307`): bisher Prosa. Neu: Hook beim Anlegen per Bash und per `EnterWorktree`.

## 2. Ansätze

- **A (gewählt): Bibliothek im Hook-Ordner + dünne CLI.** Die Logik liegt in `auto-feature/hooks/prpruefung.py` (Python 3.9, Standardbibliothek, wie die übrigen Hook-Module); `auto-feature/scripts/pr-check.py` ist eine CLI, die das Modul importiert; `hauptsession.py` ruft es im neuen Modus `pr`. Vorteil: ein Rechenweg für Hook und Handaufruf; Pfadtest und Ladetest (`test_hookpfade.py`) gelten unverändert.
- B: alles in `agent-stats.py`. Verworfen: `agent-stats.py` läuft unter `python3` (nicht unter dem Hook-Interpreter), und die Hooks sollen kein Fremdmodul mit Fachlogik importieren. Achtung: `hauptsession.py:87` parst `agent-stats.py` per `ast` für `NS-ROLLE`; die Datei muss daher unter 3.9 **parsebar** bleiben (kein `match`, keine 3.10-Syntax), sonst sperrt der fail-closed Modus `agent` jeden Agent-Aufruf (K6). `test_hookpfade.py` bekommt dafür eine Ladeprüfung `ast.parse` unter `/usr/bin/python3`.
- D: Hook-Feld `if:` mit Muster `Bash(gh pr create*)` statt Vorfilter im Modus `pr`. Verworfen: Verkettete Befehle (`cd x && gh pr create …`) passen nicht auf ein Präfixmuster, das gäbe einen Durchlass; der Modus `pr` zerlegt wie `bash` und kehrt bei allen anderen Befehlen sofort zurück.
- C: PR-Prüfung nur als CLI ohne Hook. Verworfen: TF3-D1 verlangt den Block vor `gh pr create`.

## 3. Andockpunkte (Ist → Soll)

| Ort | Ist | Soll |
|---|---|---|
| `auto-feature/hooks/prpruefung.py` | – | neu: Diffzählung, Binär-Check, Body-Prüfung, DoD aus Feature-File |
| `auto-feature/scripts/pr-check.py` | – | neu: CLI `zaehle` und `pruefe` |
| `auto-feature/hooks/hauptsession.py` | Modi `bash`, `agent`, `edit`, `skill`, `once` (`:41-48`), Prüfer je (skill, modus) (`:853-861`) | neue Modi `pr` (Bash) und `worktree` (`EnterWorktree`) für `auto-feature`; `NS-BRANCH` zusätzlich im bestehenden `bash`-Prüfer von `auto-feature` |
| `auto-feature/hooks/shellzerlegung.py` | `zerlege()` gibt nur `.befehle`; Heredoc-Körper liegt in `_Lauf.store` (`:368`, `:622`, `:827`), `Befehl` hat keine Referenz darauf (`:73-86`) | neuer öffentlicher Einstieg, der neben den Befehlen die Heredoc-Körper je Befehl liefert (§ 4.3); `zerlege()` bleibt unverändert |
| `auto-feature/SKILL.md` Frontmatter (`:7-39`) | fünf Einträge, alle 10 s, `continue` | zwei neue Einträge (§ 4.1) |
| `test_hookpfade.py` (`:38-39`, `:55-67`) | pinnt die fünf Einträge | pinnt die sieben; Ladeprüfung auch für `prpruefung.py` und `ast.parse` von `agent-stats.py` unter `/usr/bin/python3`. `frontmatter.py` bleibt unverändert |
| `auto-feature/scripts/agent-stats.py` | Unterbefehle bis `tests-im-diff` (`:1286-1362`), `ROLLEN` `:400-403` | Unterbefehl `typ` (§ 4.6) |
| `auto-feature/SKILL.md` Prosa | awk-Rezepte `:286-287`, `:304`; Effort-Tabellen `:174`, `:195-214`; Branch-Regel `:307` | Aufrufe von `pr-check.py` und `typ`, Sätze mit Regel-ID (TF3-D5) |
| `auto-feature/hooks/test_hauptsession_befehle.py` (`:84-87`, `:114`), `test_briefing_befehle.py` (`:67-70`) | pinnen die awk-Rezepte | pinnen die neuen Aufrufe |
| `auto-feature/evals/hooks/live_probe_skill.py` | sechs Schritte, Probe-Repo ohne `origin` (`:402ff`) | Schritte `enterworktree` und `prcreate` (§ 4.7, § 4.2), Probe-Repo mit bare-`origin` |
| `auto-feature/test_hauptsession_befehle.py`-Lauf (`:367`) | jeder vorgeschriebene Befehl nur durch Modus `bash` | durch alle Bash-Modi des Skills (`bash`, `pr`), mit Marke samt `feature_file` und Fixture-Body (W6) |
| `agents/*.md:3` | Effort-Regel in der Beschreibung | nur der `auto-feature`-Teil verweist auf `typ`; Teile für `pr-review-loop`, `security-audit`, `feature-file` bleiben |

## 4. Verhalten im Einzelnen

### 4.1 Frontmatter von `auto-feature`

Zusätzlich zu TF2:

- `matcher: "Bash"`, Befehl `'/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/hauptsession.py" auto-feature pr'`, `timeout: 30`, `onFailure: continue`.
- `matcher: "EnterWorktree"`, Befehl `… hauptsession.py auto-feature worktree`, `timeout: 10`, `onFailure: continue`.

Zeitbudget (E1): Der Modus `pr` legt seinen `GitLaeufer` mit Budget **25 s** an (Standard 7 s, `hauptsession.py:910`, `hookbasis.py:227`), also unter dem CLI-Timeout. Überläuft das Budget oder wirft die Prüfung, blockt der Prozess selbst mit `NS-HOOK` (Exit 2) für `gh pr create`. `onFailure` bleibt `continue` wie in TF2 (E3 der TF2-Spec: ein Absturz beim Import sperrt keine Session; mit `block` würde ein Importfehler jeden Bash-Aufruf bis `/clear` sperren, auch den Endbefehl). `prpruefung` wird erst im Prüfer importiert, innerhalb des `try` von `main`.

### 4.2 Modus `pr`: wann geprüft wird

- Nur mit aktiver `auto-feature`-Marke (wie TF2, § 4.3 der TF2-Spec); ohne Marke oder nach dem Endbefehl Exit 0 ohne Ausgabe, auch mit unvollständigem Body (etwa ein `feature-file`-PR nach dem Lauf). Mit `agent_id` (Subagent) keine Prüfung.
- Geprüft wird jeder Teilbefehl mit `gh` und Kopf `pr create` (`_gh_kopf`, `hauptsession.py`). Alle übrigen Befehle: Exit 0.
- Fehlerverhalten: Mit aktiver Marke fail-closed für `gh pr create` (ein Fehler oder Budget-Überlauf der Prüfung ist ein Block `NS-HOOK` mit Hinweis auf den Handaufruf `pr-check.py pruefe`), sonst fail-open (TF2 E3). Hinweise ohne Block (E3) gehen als `systemMessage` mit Exit 0 hinaus.
- Hook und CLI rufen dieselbe Funktion von `prpruefung` mit demselben `GitLaeufer` (`LC_ALL=C`, `errors="replace"`).
- Feature-File: `marke.verlange_daten(eingabe, "auto-feature", "feature_file")`; ohne Startdaten blockt `NS-MARKE` mit dem Startbefehl (TF2-D10).

### 4.3 Body lesen

Genau eine Quelle:
- `--body <text>`/`-b <text>` (auch `--body=<text>`), als zerlegtes Wort.
- `--body "$(cat <<'EOF' … EOF)"` und `"$(cat <<EOF …)"`: der Heredoc-Körper (gequotet wörtlich; ungequotet nur, wenn er keine Expansion enthält, sonst unlesbar). `shellzerlegung` bekommt dafür einen neuen öffentlichen Einstieg, der zu jedem Befehl die Heredoc-Körper seiner Wörter liefert (der `store` hängt heute nur am internen `_Lauf`); `zerlege()` bleibt unverändert. Typannotationen unter 3.9 nur mit `from __future__ import annotations` oder ohne `X | None`.
- `--body-file <pfad>`/`-F <pfad>`: Datei relativ zum Verzeichnis des Befehls (`befehl.verz`), höchstens 1 MB, UTF-8.

**Unlesbar** (Block `NS-PR` mit Hinweis „Body in eine Datei schreiben und `--body-file <pfad>` in einem eigenen Aufruf nutzen“): kein Body; mehr als eine Body-Quelle (`--body` und `--body-file` zusammen, oder eine doppelt); `--body-file -`; Datei fehlt; Datei ist im selben Aufruf Schreibziel (Umleitung, `tee`, `sed -i`, `cp`/`mv` – über `schreibziele`, `hauptsession.py:237`), denn der Hook sähe sonst den alten Inhalt (W7); `befehl.verz` unbestimmt bei relativem Pfad; Body mit unaufgelöster Expansion; `--fill`, `--fill-first`, `--fill-verbose`, `-f`, `--web`, `-w`, `--template`, `-T`, `--recover`, `--editor`, `-e`.

### 4.4 Prüfungen (`pruefe`)

Alle Abweichungen werden gesammelt; die Meldung nennt jede (TF3-D1). Regel-ID `NS-PR`.

1. **Draft:** `--draft`/`-d`/`--draft=true` gesetzt → Abweichung („nie Draft“); `--draft=false` ist kein Draft.
2. **Basis und Kopf:** Basis aus `--base`/`-B`, sonst `origin/HEAD` (wie `_default_branch`), gerechnet wird gegen das lokale `origin/<basis>` (kein Netz; die Hauptsession hat vorher gefetcht). Fehlt `origin/<basis>` lokal → Abweichung „`origin/<basis>` fehlt lokal: `git fetch` nachholen oder Basis erst pushen“. `--head`/`-H` mit einem anderen Branch als dem aktuellen (auch in der Form `owner:branch`) und jedes `-R`/`--repo` (der Lauf nutzt es nicht; ein Vergleich mit `origin` müsste SSH-Host-Aliase auflösen) → Abweichung „nicht bestimmbar, ohne `-R`/`--head` aus dem Worktree des Kopf-Branchs aufrufen“. Kopf = aktueller Branch im Verzeichnis des Befehls (losgelöstes HEAD → Abweichung).
3. **Branch-Name:** Kopf-Branch enthält „-f“ → Abweichung.
4. **Binär-Check:** `git diff --numstat -z origin/<basis>...HEAD`, jeder Eintrag mit `-` in Spalte 1 → Abweichung mit Dateiname (bei Umbenennung der neue Name). Bewusst mit Umbenennungserkennung wie das bisherige Rezept (E2). `-z` statt `-c core.quotePath=false`, weil `GitLaeufer._vorspann` (`hookbasis.py:216`) `-c <wert>` nicht vollständig durchreicht (K15).
5. **Herkunft:** erste Zeile des Bodys (ohne führende Leerzeilen und BOM, ohne Leerraum am Rand) ist genau `Herkunft: auto-feature`.
6. **Tests im Diff:** Bestanden, wenn eine Zeile des Bodys mit „Tests im Diff“ den berechneten Text `Test +<t> · Code +<c> · Verhältnis <v>` (§ 4.5) enthält oder die nächste nichtleere Zeile nach einer solchen Zeile ihn enthält. Weitere Zeilen mit dem Begriff (Reasoning-Weg `SKILL.md:323`, Fließtext) stören nicht. Sonst: Steht irgendwo im Body ein Text nach dem Muster `Test +\d+ · Code +\d+`, Abweichung „anderer Wert“ mit dem ersten gefundenen und dem berechneten Wert; sonst Abweichung „fehlt“ (W1).
7. **DoD:** Der Body muss einen Abschnitt `## DoD` haben (bis zur nächsten `## `-Überschrift); `SKILL.md` schreibt die Überschrift vor (§ 4.9). Fehlt er → Abweichung „Abschnitt `## DoD` fehlt“. TF = erste ID `TF<n>[a-z]?-D<m>` in diesem Abschnitt; ohne ID → Abweichung „DoD-Abschnitt ohne TF-ID“. Kein Rückfall auf den ganzen Body (Vorgänger-IDs in „was gebaut wurde“, W1). Die DoD-IDs des TF liest es aus dem Feature-File (Marke): alle Marken `**TF<n>-D<m>**` (genau dieses TF-Kürzel, auch `TF2a`) im ganzen File, ohne durchgestrichene (`~~` vor der Marke in derselben Zeile, `references/feature-file.md:16`). Jede ID muss im Body als Checkbox-Zeile vorkommen: `^\s*[-*] \[( |x|X)\] .*\bTF<n>-D<m>\b`. Angehakt und offen gelten gleich (offene `[Durchklick]`- und nicht bestandene Punkte). Die Meldung nennt das erkannte TF. Hat das Feature-File für dieses TF keine IDs (ältere Files, Spec vergibt sie), entfällt die DoD-Prüfung mit dem Hinweis „DoD-IDs für TF<n> nicht im Feature-File, nicht geprüft“ (Hook: `systemMessage`, CLI: Ausgabe; kein Block, E3).

Ohne Abweichung: Exit 0 ohne Ausgabe (Hook) bzw. `pr-check: ok` (CLI).

### 4.5 Zählung „Tests im Diff“ (TF3-D2)

Genaue Portierung des awk-Befehls (`SKILL.md:304`) auf `git diff --numstat -z --no-renames origin/<basis>...HEAD` (Pfade ungequotet wie mit `core.quotePath=false`), Zeile für Zeile in dieser Reihenfolge: Spalte 1 `-` → überspringen; Pfad passt `\.config\.[^/]+$` → überspringen; Pfad ohne Code-Endung `\.(ts|tsx|mts|cts|js|jsx|mjs|cjs|py|go|rb|java|kt|rs|cs|php|swift)$` (groß/klein unterschieden wie awk) → überspringen; Testmuster (`(^|/)(tests?|__tests__|testing|__mocks__|__fixtures__|fixtures)/` oder `test-(helpers|fixtures|utils)|(^|/)conftest\.py$|[._-](test|spec|testdaten|setup)\.[^/]+$|_test\.(go|py)$|(^|/)test_[^/]*\.py$`) → Test; sonst Code. Ausgabe `Test +%d · Code +%d · Verhältnis %s` mit `%.1f` (Rundung wie awk/C-`printf`, also round-half-even auf Binärwert; Python-`"%.1f"` verhält sich gleich) bzw. `–` bei Code +0. Pfade mit Tab, Zeilenumbruch oder `"` weichen vom awk-Ergebnis ab (§ 8).

### 4.6 `agent-stats.py typ` (TF3-D4)

Aufruf: `agent-stats.py typ <rolle> [--tf TF<n>] [--task T<n>] [--runde <r>] [--korrektur <k>] [--bereiche db,sperre,job,zustandsautomat,migration,rawsql] [--mechanisch] [--impl <Impl|Impl-M|Impl-V>] [--impl-typ <typ>] [--kontext <tokens>] [--neue-logik]`, `<rolle>` ∈ `spec-review`, `plan-review`, `impl`, `task-review`, `re-review`, `fix`, `haertung`, `fix-haertung`, `design-pass`.

Ausgabe (eine Zeile, stabil für die Hauptsession): `typ=<agent-typ> model=<opus|sonnet> rolle="<Rolle>" beschreibung="<TF> <Rolle>"` und bei Fix zusätzlich `weg=<fortsetzung|frisch>` und `danach=<re-review|task-review>` (`re-review` ist der Standardfall; „Kein Re-Review für reine Kleinigkeiten“, `SKILL.md:251`, bleibt Urteil der Hauptsession); bei Fehlern Exit 2 mit Meldung. Nummern für die Parität: erste Ziffernfolge (`TF2a` → 2, `T2a` → 2, `T1+T2` → 1, `Task 9a` → 9). Im Rollen-Namen steht die Task-ID **unverändert** (`Impl-M T2a`, `Impl-V T1+T2`), sonst hätten `T2a` und `T2b` gleiche Zeilen und `bewerte` scheiterte (K5).

Pflichtargumente (fehlt eins → Exit 2): `--tf` bei spec-/plan-review und in `beschreibung` aller Rollen; `--task` bei impl, task-review, re-review, fix; `--runde` bei spec-/plan-review; `--korrektur` bei re-review; `--kontext` und genau eins von `--impl`/`--impl-typ` bei fix (`--impl` nennt die Messphasen-Rolle des Implementierers, `--impl-typ` dessen Typ außerhalb der Messphase). Widersprüche → Exit 2: `--mechanisch` mit `--bereiche` (eine DB-Abfrage ist nicht mechanisch, `SKILL.md:204`), `--impl Impl-M` mit `--impl-typ`. Bei `fix` meint `--bereiche` die Bereiche des Fixes.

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

Festlegungen zu mehrdeutigen Stellen (E4): Der frische Ausnahme-Fixer heißt `Fix T<n>` (`SKILL.md:212` nennt nur „frischer sonnet-xhigh-Implementierer“); „Typ des Implementierers“ (`:208`) und „Typ nach dieser Regel“ (`:212`) meinen bei Fixes ohne Ausnahme denselben Typ, den Typ des Implementierers; reine Logik ohne Bereich = nicht mechanisch (Zweifelsregel `:204`); „etwa 250k“ = 250000, `--kontext` ist der `subagent_tokens`-Wert der letzten Notification; `T1+T2` vereinigt die Bereiche, die der Aufrufer angibt; Design-Pass = `sonnet-xhigh` (schreibt die Änderung eines Design-Passes, wie Härtungs-Fixes); `Zustandsautomat` zählt beim Impl-Ausschluss, nicht beim Task-Review (wie heute). Die Verfügbarkeit der Agent-Typen kennt das Skript nicht; Fallback (`general-purpose`, „Effort nicht garantiert“; `opus-high` fehlt → `opus-xhigh` mit gewohnter Rolle) bleibt Prosa.

Jede ausgegebene Rolle steht in `ROLLEN` (sonst sperrte `NS-ROLLE` den Aufruf); die Tabelle ist ein Literal (TF2 E7).

### 4.7 `NS-BRANCH`: Branch-Namen ohne „-f“ (TF3-D3)

- **Bash** (im bestehenden `bash`-Prüfer von `auto-feature`, mit aktiver Marke, ohne `agent_id`, mit der Wegwerf-Repo-Ausnahme der übrigen git-Regeln): der neue Branch-Name aus
  - `git checkout -b|-B|--orphan <n>`, `git switch -c|-C|--create|--force-create|--orphan <n>`;
  - `git checkout -t|--track <remote>/<x>` ohne `-b` (DWIM legt `<x>` an);
  - `git worktree add -b|-B <n> …`;
  - `git worktree add <pfad>` mit genau einer Positionsangabe, ohne `-b`/`-B`/`--detach`/`-d`, und nur wenn `refs/heads/basename(<pfad>)` noch nicht existiert (sonst checkt git den vorhandenen Branch aus; mit `<commit-ish>` entsteht losgelöstes HEAD; gemessen, W5);
  - `git branch [-f] <n> [<start>]` (Anlegen), `git branch -m|-M|-c|-C [<alt>] <neu>`; nicht bei Lese-, Lösch- und Upstream-Optionen (`-d/-D`, `-l/--list`, `-a`, `-r`, `-v`, `--contains`, `--merged`, `--show-current`, `-u/--set-upstream-to`, `--unset-upstream`, `--edit-description`).

  Enthält der Name „-f“ → Block `NS-BRANCH` mit Ersatz (anderer Name). Name aus unaufgelöster Variable → Block (unbestimmbar). Gebündelte Optionen mit Wert über `_buendel` (TF2).
- **`EnterWorktree`** (Modus `worktree`): Branch = `worktree-<name>` (per Probe belegt, E7). Mit `tool_input.name`: enthält `worktree-<name>` „-f“ → Block; damit ist jeder Name gesperrt, der mit „f“ beginnt (`feat-x`), die Meldung sagt das. Mit `tool_input.path` (vorhandener Worktree): kein neuer Branch, frei. Ohne `name` und ohne `path` erzeugt das Werkzeug einen Zufallsnamen aus Wörtern (Probe: `worktree-lovely-dreaming-duckling`), der „-f“ enthalten kann → Block mit Ersatz „`name` angeben“ (W3).
- **Probe `prcreate`:** Der Probe-Agent ruft bei aktiver Marke `gh pr create --draft --body x` auf; erwartet `NS-PR` im `tool_result` (der Hook sperrt vor jedem Netzzugriff). Belegt, dass der zweite Bash-Eintrag geladen wird (K17).
- **Probe `enterworktree`:** `live_probe_skill.py` bekommt einen Schritt `enterworktree`: der Probe-Agent ruft `EnterWorktree` mit `name: "fprobe"` auf (bei aktiver Marke, also zwischen Start- und Endbefehl); erwartet `NS-BRANCH` im `tool_result`, und es entsteht kein Branch `worktree-fprobe`. `EnterWorktree` kommt in `--allowedTools`. Feuert der Hook nicht, ist das „nicht bestanden: Hook feuert nicht für EnterWorktree“. Das Probe-Repo bekommt ein bare-`origin`, denn `EnterWorktree` zweigt von `origin/<default>` ab.

### 4.8 CLI `pr-check.py`

- `pr-check.py zaehle --basis <b>`: gibt den Binär-Check (Liste `BINÄR: <datei>` oder `Binär-Check: leer`) und die Zeile `Test +… · Code +… · Verhältnis …` aus. Ersetzt beide awk-Rezepte im Skill.
- `pr-check.py pruefe --basis <b> --body-file <f> [--feature-file <pfad>] [--draft]`: dieselbe Prüfung wie der Hook; Feature-File ohne Angabe aus der Marke der Session ist hier nicht verfügbar, also Pflicht, wenn DoD geprüft werden soll (sonst Hinweis „DoD nicht geprüft“). Exit 0 ok, 1 Abweichungen, 2 Bedienfehler.
- Läuft unter `/usr/bin/python3` 3.9, `__main__`-Schutz, importiert `prpruefung` über den eigenen Pfad.

### 4.9 Prosa (TF3-D5)

`auto-feature/SKILL.md`: Binär-Check und „Tests im Diff“ durch `pr-check.py zaehle` ersetzen, Satz mit `NS-PR` zur Body-Prüfung (Hook prüft vor `gh pr create`, Handaufruf `pr-check.py pruefe`); im PR-Body-Abschnitt (`:291-302`) die Überschrift `## DoD` für die DoD-Checkliste vorschreiben; Effort-Tabellen und Messphasen-Zuordnung durch Aufrufe von `typ` ersetzen (Begründungen, Messphasen-Ergebnisse und Ende-Kriterien bleiben Prosa, sie sind Urteil bzw. Verlauf); Branch-Regel als Satz mit `NS-BRANCH`. `README.md`: Regel-IDs `NS-PR`, `NS-BRANCH`, Modi `pr`, `worktree`. `agents/*.md:3` und `README.md:22` verweisen statt der Regel auf `typ`, wo sie die `auto-feature`-Regel wiederholen; Beschreibungsteile für `pr-review-loop`, `security-audit` und `feature-file` bleiben (die Beschreibung erscheint in jeder Session, K16).

## 5. Testebenen

Vorhandene Ebenen vor neuen:
- **Hook-Prozess** `hauptsession.py auto-feature pr|bash|worktree` mit aktiver Marke, echtes Fixture-Repo mit bare-`origin` (wie `test_hauptsession_fixer.py`), ohne Mock: TF3-D1, TF3-D3. Dazu je ein Fall: `pr` und `worktree` ohne Marke bzw. nach dem Endbefehl frei, auch mit unvollständigem Body (K14).
- **CLI** `pr-check.py zaehle` auf Fixture-Repos mit dem bisherigen awk-Befehl als Orakel (beide laufen im Test; der awk-Befehl ist die Zusage nach außen, TF3-D2).
- **CLI** `agent-stats.py typ` als Kindprozess (wie `test_agent_stats.py`), Fall-Tabelle als Testdaten, die aus der heutigen Prosa abgeschrieben ist, nicht aus dem neuen Code (TF3-D4).
- **Repo-Dateien**: `test_hookpfade.py` (neue Einträge, Ladeprüfung `prpruefung`, `ast.parse(agent-stats.py)` unter `/usr/bin/python3`), `test_hauptsession_befehle.py` und `test_briefing_befehle.py` (neue Aufrufe vorgeschrieben und frei). Der TF2-D9-Lauf schickt jeden vorgeschriebenen Bash-Befehl durch **alle** Bash-Modi des Skills (`bash` und `pr`), mit Marke samt `daten.feature_file` und Fixture-Feature-File; der vorgeschriebene `gh pr create`-Eintrag bekommt einen Fixture-Body, der die Prüfung besteht (W6).
- **Live-Probe** (Verifikation, nicht Suite): Schritte `prcreate` und `enterworktree`.

## 6. Abnahmekriterien

| ID | Nachweis | Kriterium (Kurzform) | Wo |
|---|---|---|---|
| TF3-D1 | [Test] | `gh pr create` im Lauf geblockt bei Binärdatei, falscher erster Zeile, fehlender/abweichender „Tests im Diff“, fehlendem DoD-Punkt, `--draft`, unlesbarem Body; Meldung nennt jede Abweichung; vollständiger PR frei mit `--body`, `--body-file`, Heredoc, auch mit offenen Checkboxen | § 4.2–4.4 |
| TF3-D2 | [Test] | `pr-check.py` zählt wie der awk-Befehl, auch mit Umbenennungen, Binärdateien, `*.config.*`, Code +0 | § 4.5 |
| TF3-D3 | [Test] | Branch mit „-f“ beim Anlegen per Bash und `EnterWorktree` geblockt, andere frei | § 4.7 |
| TF3-D4 | [Test] | `typ` gleich den Tabellen vor dem Umbau für alle genannten Fälle | § 4.6 |
| TF3-D5 | [Code] | `auto-feature` ruft `pr-check.py` und `typ` auf statt Rezepten und Tabellen | § 4.9 |

## 7. Entscheidungen/Annahmen

- **E1 Eigenes Budget 25 s statt `onFailure: block`:** Timeout 30 s aus dem Feature-File; der Prozess blockt bei Budget-Überlauf und Fehler selbst (`NS-HOOK`). `onFailure: block` verworfen: Ein Importfehler oder Absturz vor `main` würde jeden Bash-Aufruf der Session sperren, auch den Endbefehl (Widerspruch zu TF2 E3). Restrisiko: Stirbt der Prozess vor der Prüfung oder überschreitet die CLI die 30 s, geht `gh pr create` ungeprüft durch (§ 8).
- **E2 Binär-Check mit Umbenennungserkennung** wie das heutige Rezept (`:286`), Zählung ohne (`--no-renames`) wie heute: beide Zusagen bleiben wörtlich gleich; eine reine Umbenennung einer Binärdatei bleibt im Binär-Check unsichtbar (wie heute, § 8).
- **E3 Feature-File ohne DoD-IDs für das TF:** DoD-Prüfung entfällt mit Hinweis statt Block, denn die Spec vergibt dann die IDs (`SKILL.md` Start-Schritt 1), und `pr-check` kennt die Spec nicht. Vorsichtigere Alternative (Block) würde ältere Läufe ohne Ausweg sperren.
- **E4 Mehrdeutigkeiten der Effort-Regel** wie in § 4.6 festgelegt; die Festlegungen kommen als Satz in den Skilltext, damit Prosa und `typ` übereinstimmen.
- **E5 TF aus dem `## DoD`-Abschnitt zuerst**, erst dann aus dem ganzen Body: Merge-Hinweise und Reasoning-Weg nennen Vorgänger-TFs (Feature-File: „erste ID im Body“; Präzisierung, keine Abweichung im Ergebnis bei Bodies nach `SKILL.md`).
- **E6 `NS-BRANCH` im bestehenden `bash`-Prüfer** statt im Modus `pr`: gleicher Zeitpunkt, kein dritter Python-Prozess je Bash-Aufruf.
- **E7 `EnterWorktree`-Branch = `worktree-<name>`**, per Probe belegt (2026-12-06, CLI dieser Session, Wegwerf-Repo mit bare-`origin`): `name: "probe1"` → Branch `worktree-probe1`; ohne Argumente → `worktree-lovely-dreaming-duckling`. Die Live-Probe in der Verifikation belegt Feuern und Block.
- **E8 Kein Netz:** `pr-check` fetcht nicht; fehlt `origin/<basis>`, meldet es das als Abweichung.

## 8. Grenzen

- Ändert eine spätere CLI die Ableitung `worktree-<name>`, stimmt `NS-BRANCH` für `EnterWorktree` nicht mehr; die Live-Probe nach CLI-Updates zeigt das nur für den Block-Fall.
- Stirbt der `pr`-Prozess vor der Prüfung oder überschreitet die CLI 30 s, geht `gh pr create` ungeprüft durch (E1).
- Pfade mit Tab, Zeilenumbruch oder `"` zählt `pr-check` anders als der awk-Befehl (der bricht an ihnen ohnehin).
- Gestapelte TFs legen ihre Worktrees per Bash an (`EnterWorktree` zweigt vom Default-Branch ab).
- Branches, die anders entstehen (`git push origin x:neu-f`, `gh pr checkout`, git-Aliasse, Skripte), sieht `NS-BRANCH` nicht.
- Body aus Quellen, die zur Hook-Zeit nicht lesbar sind, blockt (§ 4.3); Ausweg steht in der Meldung.
- `gh pr create` außerhalb des Lauf-Worktrees mit `--head`/`-R` blockt als unbestimmbar.
- Eine reine Umbenennung einer Binärdatei zeigt der Binär-Check nicht (wie heute).
- `typ` kennt die Verfügbarkeit der Agent-Typen nicht; die Bereiche eines Tasks bestimmt die Hauptsession.

## 9. Verlauf Spec-Review R1 (opus-xhigh)

Keine Blocker. Übernommen: W1 (Tests-im-Diff-Zeile und `## DoD` eindeutig, kein Rückfall), W2 (Budget 25 s, `onFailure: continue`, später Import; E1 neu), W3 (`EnterWorktree` ohne `name` blockt), W4 (Ableitung per Probe belegt, E7), W5 (`worktree add <pfad>` wie git), W6 (Befehlstest durch alle Bash-Modi), W7 (Body-Datei als Schreibziel ist unlesbar), K1–K19 (K10: genau eine Body-Quelle statt „letzte gewinnt“; K18: jedes `-R` ist unbestimmbar; K19: Ansatz D begründet verworfen). Nichts abgelehnt.
