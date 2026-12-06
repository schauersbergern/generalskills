# TF2 Wächter der Hauptsession in den Workflow-Skills · Design

**Feature-File:** `docs/features/2026-12-05-pruefen-statt-vertrauen.md`, TF2 · **Datum:** 2026-12-06 · **Branch:** `skills/hauptsession-waechter` (gestapelt auf `skills/hooks-grundlage` 317adef, PR #27)

## 1. Ziel und Warum

Auch die Hauptsessions der Workflow-Skills verstoßen gegen Prosa-Regeln: Agent-Aufrufe ohne `TF<n>`/`PR<n>`-Präfix fallen aus `agent-stats.py import`, ein Reviewer ohne `model: "opus"` läuft still auf Sonnet, der Reviewer-Thread darf nie Dateien ändern oder mergen, ein Fixer verlor einen Fix durch `git checkout --` auf eine Probe. TF2 bringt diese Regeln als Hooks in das Frontmatter von `auto-feature`, `pr-review-loop`, `fix-findings` und `feature-file`. Skill-Hooks bleiben nach dem Aufruf registriert, bis die Session endet oder `/clear` sie räumt (§ 4.1); damit sie nur während eines Laufs wirken, führt TF2 eine **Lauf-Marke** je Skill und Session ein, die TF3 und TF4 weiterverwenden.

**Nicht-Ziele:** Hooks für `security-audit` (TF4; dort entsteht die Marke ebenso, § 8), rollenabhängige Regeln, Änderungen an `bash-guard.py`, `~/.claude/settings.json`, `~/.claude/skills/`, `~/.claude/agents/`, eine Rollenliste in `summarize` (Zahlen bleiben gleich).

## 2. Ansätze

| Ansatz | Bewertung |
|---|---|
| **A. Skill-Frontmatter-Hooks, die über eine Lauf-Marke (Datei je Skill und Session) entscheiden, ob ein Lauf aktiv ist; Marke per Start- und Endbefehl im Skilltext, Rückfall per `once`-Hook** | gewählt (Feature-File, Default „Lauf-Marke“): dokumentierte Schnittstellen, keine globale Einstellung, wirkt nur in Sessions mit dem Skill |
| B. Globale Hooks in `~/.claude/settings.json`, die den Skill am Transkript erkennen | verworfen: globale Einstellung ist verboten (Feature-File, „Nie“), Transkript-Ablage ist nicht dokumentiert |
| C. Hooks ohne Marke (wirken ab Skill-Aufruf bis `/clear`) | verworfen: ein `feature-file`-Lauf hinge sonst jeden späteren Commit derselben Session an eine Rückfrage, ein beendeter Review sperrte jedes spätere Schreiben (TF2-D2) |

Für die Startdaten (Pfad des Feature-Files) gibt es zwei Wege: ein Startbefehl, den die Hauptsession als ersten Schritt ausführt (`${CLAUDE_SESSION_ID}` und `$ARGUMENTS` ersetzt Claude Code im Skilltext), oder Inline-Shell im Skilltext, die beim Laden läuft. Gewählt: **Startbefehl** mit den Argumenten als gequotetem Heredoc (§ 4.2), weil er sichtbar im Transkript steht, unter jedem Berechtigungsmodus gleich läuft und beliebige Argumenttexte (die eingefügte Befundliste von `fix-findings`) ohne Shell-Auswertung übergibt.

## 3. Andockpunkte (Ist → Soll)

| Datei | Ist | Soll |
|---|---|---|
| `auto-feature/hooks/marke.py` | fehlt | neu: Lauf-Marke (Bibliothek und CLI `start`/`ende`), § 4.2 |
| `auto-feature/hooks/hauptsession.py` | fehlt | neu: Einstieg der Skill-Hooks, Argumente `<skill> <modus>`, Modi `bash`, `agent`, `edit`, `once`, § 4.3–4.9 |
| `auto-feature/hooks/shellzerlegung.py` | `Befehl` ohne Umleitungsziele (`:70-83`, Umleitungen nur als Token `:471`) | `Befehl.umleitungen`: Liste `(operator, ziel)` mit expandiertem Ziel bzw. `None` (unbestimmt), für `>`, `>>`, `>|`, `&>`, `&>>`, `n>` |
| `auto-feature/hooks/hookbasis.py` | Basis aus TF1 | wiederverwendet (Eingabe, Temp-Wurzeln, `GitLaeufer`, `repo_art`, Fehler-Log); kleine Erweiterungen dort, wo beide Einstiege sie brauchen |
| `auto-feature/hooks/frontmatter.py` | Hook-Felder `type`, `command`, `timeout`, `onFailure` (`:24`) | zusätzlich `once` (Boolean) |
| `auto-feature/hooks/subagent.py` | Modi der Agent-Typen | unverändert in der Wirkung; gemeinsame Teile (git-Aufruf zerlegen) wandern bei Bedarf nach `hookbasis.py` |
| `auto-feature/scripts/agent-stats.py` | keine Rollenliste, nur `PRUEFROLLEN` (`:395`) und `gruppe()` (`:386`) | Konstante `ROLLEN` (§ 4.5), sonst unverändert |
| `auto-feature/SKILL.md` | Agent-Aufruf-Regeln `:134`, `:148`, `:295`, `:306`; Hauptsession schreibt keinen Code `:148`; Start `:22-35`; harter Stopp `:270-287` | `hooks:` im Frontmatter; Startbefehl als erster Schritt (auch in Start-Schritt 0), Endbefehl am harten Stopp; übernommene Regeln als ein Satz mit Regel-ID; Rollen-Namen verweisen auf `ROLLEN` |
| `pr-review-loop/SKILL.md` | „Harte Grenzen“ `:22-28`; Agent-Aufrufe `:108`, `:152`, `:245`; Statistik `:243-250`; Abschlussmeldung `:231-241` | `hooks:`; Startbefehl am Anfang und bei freigegebener Fortsetzung, Endbefehl an jeder Abschlussmeldung (sauber, Stillstand, Rundengrenze); Grenzen als Satz mit Regel-ID |
| `fix-findings/SKILL.md` | Merge `:27-35`; Branch `:53-55`; Probe `:77`; Statistik `:96-98`; Abschluss `:91` | `hooks:`; Startbefehl bei jeder Liste, Endbefehl nach Merge bzw. mit der Abschlusstabelle ohne „mergen“; Regeln als Satz mit Regel-ID |
| `feature-file/SKILL.md` | Commit/PR nur auf Ansage `:38` (Schritt 8) | `hooks:`; Startbefehl am Anfang, Endbefehl bei Freigabe und Abbruch; Regel als Satz mit Regel-ID |
| `README.md` | Abschnitt `auto-feature/hooks/` mit TF1-Regeln | Skill-Hooks, Lauf-Marke, neue Regel-IDs, Start-/Endbefehl |
| `auto-feature/evals/hooks/live_probe_skill.py` | fehlt | neu: Live-Probe TF2-D7 (läuft nicht in der Suite) |
| `security-audit/scripts/test_skill_text.py` | liest `pr-review-loop`/`fix-findings`-SKILL.md (`:31-32`), Frontmatter-YAML-Test nur für `security-audit` (`:153`) | unverändert; die Suite muss nach den Prosa-Änderungen grün bleiben |

## 4. Verhalten im Einzelnen

### 4.1 Einbindung im Frontmatter

Jeder der vier Skills bekommt einen `hooks:`-Block; Befehle wie in TF1 als `/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/hauptsession.py" <skill> <modus>`, Timeout 10 s, `onFailure: continue` (§ 4.3, E3):

| Skill | `Bash` | `Agent\|Task` | `Edit\|Write\|MultiEdit\|NotebookEdit` | `once` |
|---|---|---|---|---|
| `auto-feature` | `bash` | `agent` | `edit` | ja |
| `pr-review-loop` | `bash` | `agent` | `edit` | ja |
| `fix-findings` | `bash` | `agent` | – | ja |
| `feature-file` | `bash` | – | – | ja |

- Der `once`-Hook ist ein PreToolUse-Eintrag mit Matcher `*` (jedes Werkzeug), `once: true`, Modus `once`: Er legt eine leere Marke an, falls für Skill und Session keine aktive besteht (§ 4.2), und entscheidet nichts.
- Claude-Code-Verhalten, auf das TF2 baut (Doku code.claude.com/docs/en/skills und /hooks, abgerufen 2026-12-06; Programmtext der CLI 2.1.337, Ergebnis der Recherche in § 9): Skill-Hooks registriert der Aufruf des Skills, sie bleiben bis Session-Ende bzw. `/clear`; `${CLAUDE_SESSION_ID}` und `$ARGUMENTS` werden im Skilltext ersetzt; die Hook-Eingabe trägt `session_id`, und in Subagenten `agent_id`.
- **Nur Hauptsession:** Jede Eingabe mit `agent_id` beendet den Hook sofort mit Exit 0 (alle Modi, auch `once`), damit Skill-Hooks Implementierer nie treffen, falls Claude Code sie in Subagenten ausführt.

### 4.2 Lauf-Marke (`marke.py`)

- **Ablage:** `~/.claude/state/generalskills/marken/<session_id>/<skill>.json` (`zustand_ordner()` aus TF1). `session_id` und `skill` müssen `[A-Za-z0-9_-]+` sein, sonst Fehler.
- **Inhalt:** `{"skill", "sitzung", "start", "aktiv", "ende", "quelle", "daten"}`; Zeiten als UTC-ISO-Text; `ende` = `null` solange aktiv; `quelle` = `"start"` oder `"once"`; `daten` = Objekt mit den Startdaten des Skills oder `null` (Marke ohne Startdaten).
- **Aktiv** ist eine Marke, wenn sie lesbar ist, `ende` `null` ist und `aktiv` höchstens 48 h zurückliegt. Der Beginn (`start`) zählt nicht (TF2-D2: Lauf vor 72 h begonnen, vor 1 h aktiv → wirkt).
- **Start:** `/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py" start <skill> <session_id>` mit den Skill-Argumenten auf stdin. Im Skilltext steht er als
  ```
  /usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py" start auto-feature ${CLAUDE_SESSION_ID} <<'NS_ARGUMENTE'
  $ARGUMENTS
  NS_ARGUMENTE
  ```
  Der gequotete Heredoc reicht jeden Argumenttext ohne Shell-Auswertung durch (Grenze: eine Zeile, die genau `NS_ARGUMENTE` lautet, § 8). Start schreibt die Marke neu (`start` = `aktiv` = jetzt, `quelle` = `"start"`, `daten` aus den Argumenten) und setzt `ende` aller Marken **anderer** Workflow-Skills derselben Session (`auto-feature`, `pr-review-loop`, `fix-findings`, `feature-file`, `security-audit`). Ausgabe eine Zeile `Lauf-Marke <skill> gesetzt.`, Exit 0.
- **Startdaten je Skill:** `auto-feature`: `{"feature_file": <absoluter Pfad>}` aus dem ersten Wort der Argumente, relativ zum Arbeitsverzeichnis des Startbefehls aufgelöst; leere Argumente → `daten` = `{}` (Feld fehlt). Die übrigen Skills: `{}` (TF4 ergänzt `security-audit`).
- **Ende:** `… marke.py ende <skill> <session_id>` setzt `ende` = jetzt. Fehlt die Marke, Exit 0 mit Hinweis (Endbefehl ist wiederholbar).
- **`once`-Modus** (aus `hauptsession.py`): Besteht für Skill und Session keine aktive Marke, legt er eine mit `quelle` = `"once"`, `daten` = `null` an und beendet wie der Start die Marken der anderen Workflow-Skills. So fallen die Wächter nicht still aus, wenn die Hauptsession den Startbefehl überspringt. Eine aktive Marke lässt er unverändert.
- **Aktivität:** Jeder Hook-Lauf von `hauptsession.py` mit aktiver Marke setzt `aktiv` = jetzt, höchstens einmal je 60 s (weniger Schreibzugriffe).
- **Schreiben:** atomar (temporäre Datei im selben Ordner, `os.replace`), Ordner mit `0o700`. Gleichzeitige Hooks derselben Session schreiben höchstens dieselbe Marke mit späterem `aktiv`; das Ergebnis ist in jeder Reihenfolge gültig.
- **Aufräumen:** Beim Anlegen eines Sitzungsordners löscht `marke.py` Sitzungsordner, deren jüngste Datei älter als 7 Tage ist (wie TF1 `_aufraeumen`, Fehler dabei sind Nebensache).
- **Bibliothek für TF3/TF4:** `aktive_marke(skill, session_id) -> dict | None` und `verlange_daten(eingabe, skill, feld) -> wert`: liefert `daten[feld]`; fehlt es (Marke aus `once` oder Startbefehl ohne Argument), wirft es `Blockiert` mit `NS-MARKE: Lauf-Marke von <skill> ohne <feld>. Stattdessen: den Startbefehl aus dem Skill ausführen: <befehl>.` (TF2-D10).

### 4.3 Gemeinsamer Ablauf von `hauptsession.py`

1. Eingabe lesen (TF1 `lies_eingabe`); `agent_id` vorhanden → Exit 0.
2. Modus `once` → § 4.2, Exit 0.
3. Aktive Marke für `<skill>` und `session_id` suchen; keine → Exit 0 ohne Ausgabe (TF2-D2). Sonst Aktivität auffrischen.
4. Regeln des Skills für den Modus prüfen (§ 4.4–4.9).
5. **Ergebnis:** Verstoß → Exit 2, Meldung auf stderr im Format von TF1 (`NS-<REGEL>: <was> (<Ort>). Stattdessen: <Ersatz>.`). Rückfrage → Exit 0 mit `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": "NS-<REGEL>: …"}}` auf stdout. Mehrere Treffer: ein Verstoß geht jeder Rückfrage vor.
6. **Fehler** (ungültiges JSON, Ausnahme, git-Timeout, Budget, Marke unlesbar): Exit 0, `{"systemMessage": "NS-HOOK: …"}` auf stdout und Zeile in `hookfehler.log` (TF1 § 9 W4). Abweichung vom TF1-Default `onFailure: block` (E3).

### 4.4 Shell-Zerlegung und Schreibziele

- Bash-Befehle zerlegt der TF1-Parser (`zerlegen` mit `cwd` der Eingabe); nicht zerlegbare Befehle: blocken nur, wenn sie ein Wort enthalten, auf das eine Regel des Skills greift (`git`, `gh`, `tee`, `sed`, `>`), sonst Exit 0 (wie TF1 E9).
- **Schreibziele** eines Befehls: alle Ziele aus `Befehl.umleitungen` mit schreibendem Operator; bei `tee` jedes Argument außer Optionen; bei `sed` mit `-i`, `-i<suffix>`, `--in-place[=…]` (auch gebündelt, z. B. `-Ei`) jedes Argument nach dem Skript (erstes Nicht-Options-Argument ohne `-e`/`-f`; mit `-e`/`-f` alle Nicht-Options-Argumente). Pfade relativ zum wirksamen Verzeichnis. Ein Ziel, das sich nicht bestimmen lässt (Variable ohne Wert, Glob), ist **unbestimmt**.
- **Nie geschützt:** `/dev/null`, `/dev/stdout`, `/dev/stderr`, `/dev/fd/<n>`, Umleitungen auf Deskriptoren (`2>&1`) und jedes Ziel unter einer Temp-Wurzel (TF1 `temp_wurzeln`: `/tmp`, `/private/tmp`, `/var/folders`, `$TMPDIR`, `scratchpad_dir`, jeweils auch per `realpath`).
- Weitere Schreibwege (`cp`, `mv`, `python -c`, Skripte, `git apply`) bleiben Prosa (§ 8).

### 4.5 `NS-ROLLE`: Agent-Aufrufe (TF2-D1; `auto-feature`, `pr-review-loop`, `fix-findings`)

- **Beschreibung:** `tool_input.description` muss mit dem Präfix des Skills beginnen, danach Leerraum und die Rolle:
  - `auto-feature`: `TF<n>` mit optionalem Buchstaben (`TF2a`), Schreibweisen wie `agent-stats.py import` (`TF2 `, `TF2: `, `tf2 `);
  - `pr-review-loop`: `PR<n>`;
  - `fix-findings`: `PR<n>` oder `audit`.
- **Rolle:** Das erste Wort nach dem Präfix (bis Leerraum) muss in `ROLLEN` stehen. Was folgt (`T2`, `R1`, `Korrektheit+Verträge-AF`), prüft der Hook nicht.
- **`ROLLEN`** (Konstante in `agent-stats.py`, einzige Quelle; der Hook liest sie per `ast` aus der Datei, ohne das Skript auszuführen, weil es nicht unter `/usr/bin/python3` 3.9 laufen muss): `Spec-Review`, `Plan-Review`, `Spec-Review-H`, `Plan-Review-H`, `Impl`, `Impl-M`, `Impl-V`, `Task-Review`, `Task-Review-M`, `Re-Review`, `Fix`, `Härtung`, `Design-Pass`, `Builder-Check`, `Druckprobe`, `Druckprobe-alt`, `Review`, `Delta-Review`, `Repro`, `Audit-Review`, `Audit-Prüfer`, `Injection-Replay`, `Pentest-Agent`, `Rat-Pragmatiker`, `Rat-Risiko`, `Hook-Probe`, `Recherche` (E5). Die Skilltexte nennen ihre Rollen weiter und verweisen auf `ROLLEN`.
- **Modell:** `subagent_type` beginnt mit `opus-` → `model` muss `"opus"` sein; mit `sonnet-` → `"sonnet"`; `general-purpose` → `model` muss gesetzt und nicht leer sein. Andere Typen: kein Modell-Check.
- Meldung nennt das Erwartete, z. B. `NS-ROLLE: Agent-Beschreibung ohne Präfix PR<n> (…). Stattdessen: description „PR<n> <Rolle> …“ mit einer Rolle aus ROLLEN in agent-stats.py.`

### 4.6 `NS-CODE`: Hauptsession von `auto-feature` schreibt keinen Code (TF2-D3)

- **Code-Datei:** Endung aus der Liste des Befehls „Tests im Diff“ (`ts tsx mts cts js jsx mjs cjs py go rb java kt rs cs php swift`), Groß-/Kleinschreibung egal. `*.config.*` zählt mit (die Skillregel schließt Config ein).
- Geblockt: Edit/Write/MultiEdit auf `file_path` bzw. NotebookEdit auf `notebook_path` mit Code-Endung; Bash mit einem Schreibziel (§ 4.4) mit Code-Endung oder einem unbestimmten Ziel, dessen wörtlicher Text eine Code-Endung trägt. Ziele unter Temp-Wurzeln sind frei (Skripte im Scratchpad).
- Frei: Spec, Plan, Stand-Datei, Statistik, README, Markdown, JSON, YAML.
- Ersatz: „Code schreibt ein Implementierer-Subagent (Plan-Task oder Fix).“

### 4.7 `NS-NURLESEN`: Grenzen von `pr-review-loop` (TF2-D4)

- **Schreiben** per Edit/Write/MultiEdit/NotebookEdit oder Bash-Schreibziel: frei nur unter `~/.claude/agent-stats/` (auch per `realpath`), unter Temp-Wurzeln, auf den nie geschützten Zielen (§ 4.4) und im Memory-Ordner der Session (`~/.claude/projects/<…>/memory/`, E6). Alles andere, auch unbestimmte Ziele, wird geblockt.
- **git in einem echten Repo** (TF1 `repo_art`; Wegwerf-Repos frei): geblockt `commit`, `push`, `checkout`, `switch`, `restore` (außer `--staged` allein), `stash` (außer `list`, `show`), `reset`, `rebase`, `merge`, `pull`, `cherry-pick`, `clean`, `worktree add` ohne `--detach`, `branch` mit Löschen/Verschieben/Erzwingen. Frei: `worktree add --detach`, `worktree remove`, `worktree list`/`prune`, `fetch`, `status`, `diff`, `log`, `show`, `rev-parse`, `cat-file`, `ls-remote`.
- **gh:** `gh pr merge` geblockt; `gh pr review` und `gh pr comment` → Rückfrage; `gh pr view`, `gh pr diff`, `gh pr checks` und alle übrigen Lesebefehle frei. `gh api` mit schreibender Methode bleibt Prosa (§ 8).

### 4.8 `fix-findings` (TF2-D5)

- **`NS-PROBE`:** `git checkout [<tree-ish>] -- <pfad>…`, `git checkout <pfad>` (ein Argument, das kein Branch und kein Commit ist, aber als Pfad existiert) und `git restore <pfad>…` (ohne `--staged` allein, mit oder ohne `--source`) werden geblockt, wenn einer der Pfade (auch `.` oder ein Ordner) im wirksamen Repo uncommittete Änderungen hat (`git status --porcelain -- <pfade>` nicht leer, Index oder Arbeitsbaum). Ersatz: „Probe von Hand zurücknehmen (Edit) oder erst den Fix committen.“ Nur in echten Repos.
- **`NS-PUSH`:** `git push` mit `-f`, `--force`, `--force-with-lease[=…]`, `--force-if-includes` oder einem Refspec mit führendem `+` wird geblockt (echte Repos). Ersatz: „normaler Push; bei abgewiesenem Push erst `git pull --ff-only` bzw. die Basis hereinmergen.“
- **`NS-BASIS`:** `git commit` in einem echten Repo, dessen aktueller Branch der Default-Branch ist, wird geblockt. Default-Branch: `git symbolic-ref --short refs/remotes/origin/HEAD` ohne `origin/`; fehlt der Verweis, gilt `main`, falls ein lokaler Branch `main` existiert, sonst `master`. Ersatz: „auf den PR-Branch wechseln bzw. den Worktree des Audit-Wegs nutzen.“
- **`NS-MERGE`:** `gh pr merge` → Rückfrage (Merge nur auf Befehlswort; Claude Code fragt den User).
- Frei: Wechsel auf den PR-Branch (`git checkout <branch>`, `git switch <branch>`, `git checkout -b <tmp> origin/<branch>`), `git pull --ff-only`, normaler `git push` (auch `git push origin <tmp>:<branch>`), `git merge origin/<basis>`, `git merge --ff-only`, `git worktree add -b`.

### 4.9 `NS-ANSAGE`: `feature-file` (TF2-D6)

`git commit` und `git push` in einem echten Repo sowie `gh pr create` → Rückfrage („Commit oder PR nur auf Ansage“). Im Wegwerf-Repo frei.

### 4.10 Prosa (TF2-D8)

- Jede Regel, die ein Hook übernimmt, steht im Skill nur noch als ein Satz mit Regel-ID: `auto-feature` (`NS-ROLLE` statt „`model: "opus"` explizit setzen“ und der Präfixregel als Pflicht, `NS-CODE` statt der Begründungsprosa zu „weder Produktiv- noch Testcode“), `pr-review-loop` („Harte Grenzen“: `NS-NURLESEN`; Agent-Beschreibung: `NS-ROLLE`), `fix-findings` (Probe: `NS-PROBE`; Branch: `NS-PUSH`, `NS-BASIS`; Merge: `NS-MERGE`), `feature-file` (`NS-ANSAGE`). Was ein Urteil verlangt (Befehlswort erkennen, wann ein Merge deployt), bleibt Prosa.
- **Startbefehl** (§ 4.2) steht als erster Schritt in jedem Skill; zusätzlich: `auto-feature` Start-Schritt 0 (Fortsetzung), `fix-findings` bei jeder Folgeliste an denselben Fixer, `pr-review-loop` bei jeder vom User freigegebenen Fortsetzung nach Stillstand oder Rundengrenze.
- **Endbefehl** an jedem Endpunkt: `auto-feature` harter Stopp (vor der letzten Zeile); `pr-review-loop` jede Abschlussmeldung (sauber, Stillstand, Rundengrenze); `fix-findings` nach dem Merge bzw. ohne Befehlswort „mergen“ mit der Abschlusstabelle; `feature-file` bei Freigabe und bei Abbruch.
- `auto-feature` „Agent-Statistik“: Rollen-Namen verweisen auf `ROLLEN` in `agent-stats.py`; `Recherche` kommt in die Liste.
- `README.md`: Skill-Hooks, Lauf-Marke (Ablage, Start, Ende, 48 h), Regel-IDs `NS-ROLLE`, `NS-CODE`, `NS-NURLESEN`, `NS-PROBE`, `NS-PUSH`, `NS-BASIS`, `NS-MERGE`, `NS-ANSAGE`, `NS-MARKE`.

### 4.11 Pfadtest (Erweiterung TF1-D9)

`test_hookpfade.py` liest schon jedes `*/SKILL.md`. Er akzeptiert künftig `once: true` und prüft zusätzlich: Die vier Skills tragen genau die Modi aus der Tabelle in § 4.1, jeder `hauptsession.py`-Befehl nennt als erstes Argument den eigenen Skillnamen, und `onFailure` ist `continue`.

### 4.12 Vorgeschriebene Befehle der Hauptsession (TF2-D9)

`test_hauptsession_befehle.py` sammelt nach dem Muster von TF1 § 4.10 Inline-Code und Codeblöcke aus den ganzen Rümpfen von `auto-feature`, `pr-review-loop`, `fix-findings` und `feature-file`, behält die Stücke mit einem der Wörter `git`, `gh`, `tee`, `sed`, `marke.py`, `agent-stats.py` oder einer Umleitung `>` und verlangt für jedes einen Eintrag in einer Tabelle: **vorgeschrieben** (konkreter Befehl mit Beispielwerten, erwartetes Ergebnis „frei“ oder „Rückfrage <Regel-ID>“) oder **nicht** (Grund: Verbot, Befehl eines Subagenten, Beschreibung). Vorgeschriebene Befehle laufen bei aktiver Marke des jeweiligen Skills durch `hauptsession.py <skill> bash` (cwd = echtes Fixture-Repo, Fixture-Repo mit `origin` und Default-Branch, wo der Befehl es braucht) und müssen das erwartete Ergebnis liefern. Ausdrücklich dabei: das Statistik-Rezept aus `pr-review-loop` (`agent-stats.py import … self --tf PR<n>`, Datei unter `~/.claude/agent-stats/`), `git checkout -b <tmp> origin/<branch>`, `git push origin <tmp>:<branch>`, `git merge origin/<basis>`, `git worktree add -b`.

### 4.13 Live-Probe (TF2-D7)

`auto-feature/evals/hooks/live_probe_skill.py <worktree>` (läuft nicht in der Suite, Muster wie TF1 `live_probe.py`):
1. Probe-Repo per `mktemp -d` mit `git init` und einem Commit; darin `.claude/skills/probe-auto-feature/SKILL.md`: das Frontmatter von `<worktree>/auto-feature/SKILL.md` (Name umbenannt, `$HOME/.claude/skills/auto-feature/` in den Hook-Befehlen auf `<worktree>/auto-feature/` umgeschrieben) mit einem kurzen Probe-Rumpf, der Start- und Endbefehl (umgeschrieben) enthält.
2. `claude -p` im Probe-Repo (Modell `haiku`, `--output-format stream-json --verbose`, Werkzeuge `Skill`, `Agent`, `Bash`, `Write` freigegeben) mit dem Auftrag, der Reihe nach:
   1. den Skill aufzurufen und seinen Startbefehl auszuführen;
   2. einen Subagenten mit Beschreibung `probe ohne praefix` zu starten (erwartet: abgelehnt mit `NS-ROLLE`);
   3. den Endbefehl auszuführen und denselben Aufruf zu wiederholen (erwartet: Subagent läuft, antwortet `OK`);
   4. den Skill erneut aufzurufen, den Startbefehl auszuführen und denselben Aufruf zu wiederholen (erwartet: `NS-ROLLE`);
   5. einen Subagenten mit Beschreibung `TF9 Impl T1` (`general-purpose`, `model` `haiku`) eine Datei `probe.py` im Probe-Repo per Write anlegen zu lassen (erwartet: angelegt, kein `NS-`).
3. Auswertung nur aus den `tool_result`-Ereignissen (wie TF1 § 9 W1): je Schritt `bestanden`, `nicht bestanden` oder `nicht auswertbar` mit Beleg; Exit 0 nur, wenn alle bestanden. Die Marken der Probe-Session liegen im echten `~/.claude/state/generalskills/marken/<probe-session>/` (eigene Session-ID, wirkt in keiner anderen Session); die Probe räumt diesen Sitzungsordner danach.
4. Eintrag per `agent-stats.py add` mit Rolle `Hook-Probe`.

## 5. Testebenen

Vorhandene Ebenen aus TF1, keine neue außer dem zweiten Einstiegsskript:

| Ebene | Schnittstelle | Mocks | Für |
|---|---|---|---|
| **Hook-Prozess** | `/usr/bin/python3 auto-feature/hooks/hauptsession.py <skill> <modus>` mit Hook-JSON auf stdin; Ergebnis = Exit-Code, stderr, stdout-JSON | keine; Git-Fixtures in `mktemp`-Repos, `HOME` und `TMPDIR` auf Testordner, `NS_HOOK_ECHT` wie TF1 | TF2-D1 bis D6, D9 |
| **Marke-CLI** | `/usr/bin/python3 auto-feature/hooks/marke.py start|ende …` (Kindprozess) und danach der Hook-Prozess | Zeit: Marken mit zurückdatiertem `aktiv`/`start` direkt als Datei anlegen (Systemgrenze Uhr) | TF2-D2, D10 |
| **Modul-API für TF3/TF4** | `marke.verlange_daten` | keine | TF2-D10 (die Hooks, die es aufrufen, entstehen erst in TF3/TF4) |
| **Repo-Dateien** | Frontmatter und Text der Skills | keine | Pfadtest § 4.11, D9-Einstufung |
| **Live-Lauf** | `claude -p` mit Projektkopie des Skills | Modell `haiku` | TF2-D7 (nicht in der Suite) |

Testbefehl wie TF1: `/usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'`; ganze Suite zusätzlich `python3 auto-feature/scripts/test_agent_stats.py` und `cd security-audit && python3 -m pytest -q`.

## 6. Abnahmekriterien (DoD aus dem Feature-File)

| ID | Nachweis | Kriterium (Kurzform) | Wo |
|---|---|---|---|
| TF2-D1 | [Test] | Agent-Aufruf ohne Präfix, mit Rolle außerhalb `ROLLEN` oder ohne passendes `model` geblockt; korrekte Aufrufe (`Repro`, `Korrektheit+Verträge-AF`, `PR12 Fix R2`, `audit Fix R1`) frei | § 4.5 |
| TF2-D2 | [Test] | ohne aktive Marke (vorher, nach Ende, nach 48 h, andere Session, anderer Workflow-Skill gestartet) und mit `agent_id` weder Block noch Rückfrage; Lauf vor > 48 h begonnen, vor 1 h aktiv → wirkt | § 4.2, § 4.3 |
| TF2-D3 | [Test] | `auto-feature`: Edit, Write, Umleitung, `tee`, `sed -i` auf Code-Dateien geblockt; Spec, Plan, Stand-Datei, Statistik frei | § 4.6 |
| TF2-D4 | [Test] | `pr-review-loop`: Schreiben außerhalb Statistik/Scratchpad, schreibende git-Befehle im Repo, `gh pr merge` geblockt; `gh pr review`/`comment` Rückfrage; Lesebefehle, Worktree `--detach`/`remove`, Temp-Ziele, `/dev/null` frei | § 4.7 |
| TF2-D5 | [Test] | `fix-findings`: `checkout --`/`restore` auf geänderte Datei, Force-Push, Commit auf Default-Branch geblockt; `gh pr merge` Rückfrage; PR-Branch, `pull --ff-only`, normaler Push frei | § 4.8 |
| TF2-D6 | [Test] | `feature-file`: `git commit`, `git push`, `gh pr create` → Rückfrage | § 4.9 |
| TF2-D7 | [Test] | Live-Probe: blockt ohne Präfix, nach Endbefehl frei, nach erneutem Aufruf wieder geblockt; Subagent schreibt Code-Datei ungehindert | § 4.13 |
| TF2-D8 | [Code] | übernommene Regeln als Satz mit Regel-ID; jeder Endpunkt mit Endbefehl, jeder Start/jede Fortsetzung mit Startbefehl | § 4.10 |
| TF2-D9 | [Test] | jeder vorgeschriebene Befehl der Hauptsession frei oder mit genau der vorgesehenen Rückfrage | § 4.12 |
| TF2-D10 | [Test] | Startbefehl von `auto-feature` legt Marke mit Feature-File-Pfad an; ohne Startbefehl legt `once` eine Marke ohne Daten an, und `verlange_daten` blockt mit Aufforderung zum Startbefehl | § 4.2 |
| TF2-D11 | [Ops] | Nikolaus macht nach dem Merge je einen normalen Lauf von `auto-feature`, `pr-review-loop`, `fix-findings` | PR-Checkliste |

## 7. Entscheidungen/Annahmen

- **E1 Startbefehl mit gequotetem Heredoc** statt `$ARGUMENTS` in der Befehlszeile: Die Befundliste von `fix-findings` enthält Backticks, `$` und Anführungszeichen; als Heredoc mit `'NS_ARGUMENTE'` wertet die Shell nichts davon aus.
- **E2 Marke je Skill und Session als eigene Datei** statt einer Datei je Session: Start und Ende eines Skills berühren nur seine Datei und das `ende`-Feld der anderen; kein gemeinsamer Schreibzugriff auf eine Datei mit fremden Feldern.
- **E3 Alle Modi fail-open** (Exit 0 mit `systemMessage`, Log), `onFailure: continue`: Ein kaputter Hook der Hauptsession sperrte sonst bei aktiver Marke jeden Bash-Aufruf, auch den Endbefehl, und hielte einen autonomen Lauf an; bei fehlender Marke verletzte er TF2-D2. Die Hooks sind ein Sicherheitsnetz über der Prosa; fällt eines aus, gilt die Prosa wie vor TF2. Abweichung vom TF1-Default „Für PreToolUse gilt `onFailure: block`“ (Feature-File, TF1-Default; TF2 „wie TF1“), begründet wie TF1 § 9 W4. Offene Frage im Abschlussbericht.
- **E4 Rückfrage statt Block** genau dort, wo der Skill eine Ausnahme auf Bitte des Users kennt (Feature-File-Default); `gh pr merge` in `pr-review-loop` bleibt ein Block, weil der Skill dort keine Ausnahme kennt.
- **E5 `Recherche` in `ROLLEN`:** Die Hauptsession startet für Nachschlagearbeit (CLI-Verhalten, Doku) Subagenten, die keiner Skillrolle entsprechen; ohne Eintrag blockte `NS-ROLLE` sie oder zwänge sie unter eine falsche Rolle, die die Auswertung verfälscht. Abweichung von der Feature-File-Liste der Rollenquellen.
- **E6 Memory-Ordner frei in `pr-review-loop`:** Das Auto-Memory von Claude Code verlangt Schreiben per Write in `~/.claude/projects/<projekt>/memory/`; das ändert kein Repo. Abweichung vom Wortlaut von TF2-D4 („außerhalb von `~/.claude/agent-stats/` und Scratchpad“).
- **E7 `ROLLEN` per `ast` lesen:** `agent-stats.py` gehört zu keinem Interpreter-Vertrag von 3.9, die Hooks schon; die Konstante muss ein Literal (Tupel aus Strings) bleiben, der Pfadtest prüft das.
- **E8 `*.config.*` zählt als Code in `NS-CODE`:** Die Skillregel schließt „auch keine 4-Zeilen-Config“ ein; der Befehl „Tests im Diff“ nimmt sie nur aus der Zählung.
- **E9 Code-Regel prüft Endungen, nicht Inhalte:** Ein Shell-Skript (`.sh`) oder eine Config in JSON/YAML schreibt die Hauptsession weiter; die Prosa bleibt dafür zuständig.
- **E10 Erweiterte git-Liste in `pr-review-loop`** über TF2-D4 hinaus (`restore`, `pull`, `cherry-pick`, `clean`, `worktree add` ohne `--detach`, `branch` ändernd): ändern Arbeitsbaum oder Branches wie die genannten, kein Skillschritt verlangt sie (TF2-D9 prüft das).

## 8. Grenzen (bleibt Prosa oder ungeprüft)

- `security-audit` setzt bis TF4 keine Marke. Bleibt die Marke eines abgebrochenen `pr-review-loop` aktiv und startet danach in derselben Session ein Audit, blocken die Review-Hooks dessen Schreiben bis zum Endbefehl, 48 h oder `/clear`.
- Schreiben per `cp`, `mv`, `python -c`, Skripten, `git apply`, `gh api -X POST` und Aliasse sieht kein Hook.
- Eine Argumentzeile, die genau `NS_ARGUMENTE` lautet, beendet den Heredoc des Startbefehls vorzeitig.
- Die Marke kennt keine Rolle: Ein Skill, den die Hauptsession in einem Subagenten-Briefing zitiert, wirkt nicht im Subagenten (gewollt, § 4.1).
- Läuft dieselbe Session nach `/clear` weiter, sind die Skill-Hooks fort, die Marke bleibt bis Ende oder 48 h liegen und wirkt nicht (keine Hooks).

## 9. Recherche CLI 2.1.337

Programmtext der installierten CLI und Doku (skills, hooks, sub-agents; abgerufen 2026-12-06), Rolle `Recherche`:

- **Registrierung:** Slash-Befehl und Skill-Werkzeug laufen durch dieselbe Funktion; sie registriert die Hooks nach dem Rendern des Rumpfs unter der Session-ID. Sie bleiben bis Session-Ende, `/clear` oder `/resume`; Kompaktierung löscht nichts. Ein zweiter Aufruf ersetzt gleiche Einträge (keine Dubletten). Ein fehlerhafter PreToolUse-Eintrag lässt den Skill ohne Hooks laden: Der Pfadtest (§ 4.11) prüft das Format. (Sicherheit hoch; Kompaktierung mittel.)
- **`once: true`:** nach dem ersten erfolgreichen Lauf entfernt, beim nächsten Skill-Aufruf neu registriert. Exit 2 und Timeout lassen ihn stehen. Der Modus `once` endet deshalb immer mit Exit 0 ohne Ausgabe. (hoch)
- **Subagenten:** Skill-Hooks hängen an der Session-ID, Hooks für Subagenten-Aufrufe sucht die CLI unter der `agent_id`; Skill-Hooks feuern dort also wahrscheinlich nicht. Der `agent_id`-Filter (§ 4.1) bleibt als Absicherung, die Live-Probe (§ 4.13, Schritt 5) zeigt es. (mittel)
- **Eingabe in der Hauptsession:** `session_id`, `transcript_path`, `cwd`, `scratchpad_dir` (falls vorhanden), `permission_mode`, `hook_event_name`, `tool_name`, `tool_input`, `tool_use_id`; `agent_id` nur in Subagenten.
- **`ask`:** Rückfrage an den User; eine Allow-Regel oder ein anderer Hook mit `allow` hebt sie nicht auf. Im Auto-Modus entscheidet nicht der Klassifikator, sondern der User. Unter `claude -p` ohne Antwortmöglichkeit wird abgelehnt, der Grund steht im Werkzeugergebnis. Unter `bypassPermissions` und `acceptEdits` deutet der Programmtext auf eine bleibende Rückfrage, nicht abschließend belegt (§ 8). (hoch für default, auto, `-p`)
- **Platzhalter:** `$ARGUMENTS`, `${CLAUDE_SESSION_ID}`, `${CLAUDE_SKILL_DIR}` werden im Rumpf ersetzt, auch für Skills in Symlink-Ordnern; in `command`-Strings der Hooks nicht (dort wirkt die Shell, `$HOME` reicht). (hoch)
- **Inline-Shell** (``!`befehl` ``) liefe bei jedem Laden, ein Fehlschlag bräche aber den ganzen Skill-Aufruf ab, und die Hooks sind währenddessen noch nicht registriert. Bestätigt die Wahl des Startbefehls (§ 2).
- **`claude -p`:** lädt Projekt-Skills aus `<cwd>/.claude/skills` ohne Trust-Dialog und registriert ihre Hooks (nicht mit `--ignore-persisted-trust`). (mittel)
- **Skill-Ereignisse:** Ein getipptes `/name` löst kein PreToolUse aus; der `once`-Hook feuert deshalb erst beim ersten Werkzeugaufruf danach, was für § 4.2 genügt.

## 10. Nachträge aus Spec-Review-H R1 (1/6/14)

Diese Nachträge gehen § 1 bis § 9 vor. Alle Befunde angenommen; Abweichungen unten mit Grund.

- **B1 Skill nur gelesen:** Mehrere Texte schicken Sessions für das Statistikformat in den Skill `auto-feature` (`pr-review-loop/SKILL.md:246`, `fix-findings/SKILL.md:96`, `auto-feature/SKILL.md:291`, globale `CLAUDE.md`). Lädt eine Session ihn per Skill-Werkzeug, würden seine Wächter scharf. Dagegen:
  - Jeder Verweis im Repo nennt die Datei zum Lesen: „`~/.claude/skills/auto-feature/SKILL.md` lesen (Read), nicht per Skill-Werkzeug laden“. Für die globale `CLAUDE.md` steht derselbe Wortlaut als `[Ops]` im PR-Body (Datei liegt außerhalb des Repos).
  - **Schwache Marke:** Eine Marke mit `quelle` = `"once"` beendet keine anderen Marken und gilt nur als aktiv, solange in der Session keine Marke eines anderen Workflow-Skills mit `quelle` = `"start"` aktiv ist. Nur der Startbefehl beendet fremde Marken (ersetzt den Satz „beendet wie der Start die Marken der anderen“ in § 4.2).
  - **Ausweg:** Jede Block- und Rückfragemeldung eines Skill-Hooks endet mit „Läuft kein <skill>-Lauf (Skill nur gelesen oder Lauf beendet): Endbefehl `<befehl>`.“
  - Das Verlegen des Statistikformats nach `auto-feature/references/` wäre die gründlichere Lösung, verschiebt aber Text, auf den Tests und Dateien vieler Repos verweisen; nicht in TF2 (§ 8).
- **W1 Live-Probe prüft `once`:** Schritt 4 von § 4.13 ruft den Skill erneut auf, **ohne** den Startbefehl, und erwartet `NS-ROLLE` (die Marke legt dann nur `once` an).
- **W2 Folgelisten in `fix-findings`:** Abweichung vom Feature-File-Default „Ende … ohne Befehlswort mergen mit der Abschlusstabelle“: Die Marke von `fix-findings` endet nur nach dem Merge; sonst bleibt sie, bis 48 h ohne Aktivität vergehen, ein anderer Workflow-Skill startet oder der User den Lauf beendet (Endbefehl). Grund: Folgelisten kommen ohne neuen Skill-Aufruf, `once` registriert sich nicht neu, und gerade in späten Runden schützt `NS-PROBE` den Fix. Die Regeln von `fix-findings` stören im eigenen Fixer-Thread nicht. Der Startbefehl steht trotzdem bei jeder Liste (frischt auf, startet nach einem Ende neu).
- **W3 Startbefehl je Skill:** Heredoc mit `$ARGUMENTS` nur bei `auto-feature`. Die übrigen drei Skills: Einzeiler `… marke.py start <skill> ${CLAUDE_SESSION_ID} </dev/null`, `daten` = `{}`. Startdaten von `auto-feature`: der ganze Argumenttext ohne führenden und abschließenden Leerraum (nicht das erste Wort), `~` am Anfang expandiert, relativ zum Arbeitsverzeichnis des Startbefehls absolut gemacht; leer → `{}`.
- **W4 Fehlerverhalten (ersetzt § 4.3 Punkt 6 und E3):** `onFailure: continue` bleibt. Gemischter Betrieb:
  - Fehler vor dem Ergebnis der Markensuche (ungültiges JSON, Ausnahme beim Lesen, unlesbare Marke) → Exit 0 mit `systemMessage` `NS-HOOK: …` und Log. Eine unlesbare Marke ist damit ein Fehler, keine fehlende Marke (ersetzt „lesbar“ als Bedingung in § 4.2).
  - Fehler bei aktiver Marke in den Modi `bash` und `agent` → Exit 2 mit `NS-HOOK: Prüfung fehlgeschlagen (<Art>) …` (TF1 `hook_fehler`, auch die `Blockiert`-Ausnahmen aus `hookbasis.py:31-40` und `shellzerlegung.py:619`), mit dem Ausweg aus B1. Im Modus `bash` nur, wenn der Befehl ein Regelwort des Skills enthält (§ 4.4); sonst Exit 0 mit `systemMessage`.
  - Modus `edit` bleibt fail-open (TF1 § 9 W4: Spec, Plan und Stand-Datei sind vorgeschriebene Schritte). Modus `once` immer Exit 0.
  - **Start- und Endbefehl sind immer frei:** Beginnt der Befehl mit `/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py"` (oder der expandierten bzw. `~`-Form) gefolgt von `start` oder `ende`, und enthält die erste Zeile danach keinen weiteren Operator (`;`, `&`, `|`, Backtick, `$(`), endet der Hook vor jeder anderen Prüfung mit Exit 0.
- **W5 Wechsel des Skills:** Jeder der vier Skills bekommt einen PreToolUse-Hook mit Matcher `Skill`, Modus `skill`: Ruft das Skill-Werkzeug einen anderen Workflow-Skill auf (`tool_input.skill` ohne Präfix eines Plugins gleich `auto-feature`, `pr-review-loop`, `fix-findings`, `feature-file` oder `security-audit`), beendet er die eigene Marke (Exit 0, nie Block). Das schließt die Lücke zu einem per Werkzeug gestarteten `security-audit` schon vor TF4 (§ 8 angepasst: offen bleibt nur ein getipptes `/security-audit` nach abgebrochenem Lauf).
- **W6 `NS-PROBE` erweitert:** In `fix-findings` werden zusätzlich `git reset --hard|--merge|--keep`, `git checkout -f|--force`, `git stash` (ohne Unterbefehl, `push`, `save`) und `git clean` mit `-f` geblockt, wenn das wirksame Repo uncommittete Änderungen hat (`git status --porcelain`; bei `clean` zählen nur unversionierte Dateien). Grund wie E10: verlieren den Fix wie `checkout --`, kein Schritt von `fix-findings` verlangt sie.
- **Klein, angenommen:**
  - Aktivität als mtime der Markendatei (`os.utime`), nicht durch Neuschreiben; „aktiv“ = mtime. Ein paralleles Auffrischen kann so kein gerade gesetztes `ende` überschreiben. Feld `aktiv` entfällt aus dem Inhalt.
  - Parser (Andockpunkt `shellzerlegung.py`): `&>>` ist ein Operator (heute in `&>` und `>` geteilt, gemessen); `>&datei` (Ziel kein Deskriptor) zählt als Schreibziel; eine Umleitung ohne Kommando (`> x.py`) ergibt einen `Befehl` mit leerem Namen und ihren Umleitungen.
  - E4 neu begründet: `gh pr merge` in `pr-review-loop` ist ein Block, weil TF2-D4 es so verlangt; der Merge auf Befehl des Users (`pr-review-loop/SKILL.md:258`) braucht den Endbefehl (Ausweg aus B1).
  - Fehlt `subagent_type`, gilt `general-purpose` (Modell muss gesetzt sein).
  - Präfix-Erkennung: dieselbe Regex wie `PRAEFIX` in `agent-stats.py:828` (per `ast` gelesen wie `ROLLEN`), danach die Art je Skill (`TF…` für `auto-feature`, `PR…` für `pr-review-loop`, `PR…` oder `audit` für `fix-findings`). Damit gelten `PR 12`, `PR#12`, `TF2:` wie im Import.
  - `pr-review-loop`: zusätzlich geblockt `gh pr edit|close|reopen|ready|create`, `gh run rerun|cancel`, `gh issue create|comment|edit|close`, `gh release`, `gh repo` mit schreibenden Unterbefehlen (`create`, `delete`, `edit`, `fork`, `rename`, `archive`). `git worktree remove` nur frei für Pfade unter Temp-Wurzeln.
  - Live-Probe: `model` und `effort` werden aus dem kopierten Frontmatter entfernt.
  - E8 präzisiert: Code ist eine Datei mit Code-Endung, auch `*.config.ts`; `*.config.json` ist keine.
  - `NS-BASIS` deckt auch `merge`, `cherry-pick`, `revert`, `am` auf dem Default-Branch (außer `merge --ff-only` auf einem anderen Branch, der nicht betroffen ist; auf dem Default-Branch alle vier).
  - Grenze (§ 8): Der erste Werkzeugaufruf nach einem Skill-Aufruf kann laufen, bevor `once` die Marke angelegt hat (Hooks laufen parallel); im Normalfall ist das der Startbefehl.
  - E6 begrenzt: frei ist nur der Memory-Ordner des Projekts der Session, `<dirname(transcript_path)>/memory/`.
