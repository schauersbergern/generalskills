# TF2 Wächter der Hauptsession in den Workflow-Skills · Design

**Feature-File:** `docs/features/2026-12-05-pruefen-statt-vertrauen.md`, TF2 · **Datum:** 2026-12-06 · **Branch:** `skills/hauptsession-waechter` (gestapelt auf `skills/hooks-grundlage` 317adef, PR #27)

Stand nach Spec-Review-H R1 und R2: Die Befunde sind in § 1–8 eingearbeitet; § 10 und § 11 halten fest, was sich wodurch geändert hat.

## 1. Ziel und Warum

Auch die Hauptsessions der Workflow-Skills verstoßen gegen Prosa-Regeln: Agent-Aufrufe ohne `TF<n>`/`PR<n>`-Präfix fallen aus `agent-stats.py import`, ein Reviewer ohne `model: "opus"` läuft still auf Sonnet, der Reviewer-Thread darf nie Dateien ändern oder mergen, ein Fixer verlor einen Fix durch `git checkout --` auf eine Probe. TF2 bringt diese Regeln als Hooks in das Frontmatter von `auto-feature`, `pr-review-loop`, `fix-findings` und `feature-file`. Skill-Hooks bleiben nach dem Aufruf registriert, bis die Session endet oder `/clear`/`/resume` sie räumt (§ 9); damit sie nur während eines Laufs wirken, führt TF2 eine **Lauf-Marke** je Skill und Session ein, die TF3 und TF4 weiterverwenden.

**Nicht-Ziele:** Hooks für `security-audit` (TF4), rollenabhängige Regeln, Änderungen an `bash-guard.py`, `~/.claude/settings.json`, `~/.claude/skills/`, `~/.claude/agents/`, eine Rollenliste in `summarize` (Zahlen bleiben gleich), das Verlegen des Statistikformats aus `auto-feature/SKILL.md`.

## 2. Ansätze

| Ansatz | Bewertung |
|---|---|
| **A. Skill-Frontmatter-Hooks, die über eine Lauf-Marke (Datei je Skill und Session) entscheiden, ob ein Lauf aktiv ist; Marke per Start- und Endbefehl im Skilltext, Rückfall per `once`-Hook** | gewählt (Feature-File, Default „Lauf-Marke“): dokumentierte Schnittstellen, keine globale Einstellung, wirkt nur in Sessions mit dem Skill |
| B. Globale Hooks in `~/.claude/settings.json`, die den Skill am Transkript erkennen | verworfen: globale Einstellung verboten, Transkript-Ablage nicht dokumentiert |
| C. Hooks ohne Marke (wirken ab Skill-Aufruf bis `/clear`) | verworfen: ein `feature-file`-Lauf hinge jeden späteren Commit derselben Session an eine Rückfrage, ein beendeter Review sperrte jedes spätere Schreiben (TF2-D2) |

Startdaten kommen über einen **Startbefehl**, den die Hauptsession als ersten Schritt ausführt (`${CLAUDE_SESSION_ID}` und `$ARGUMENTS` ersetzt Claude Code im Skilltext). Inline-Shell (``!`befehl` ``) liefe zwar beim Laden, bräche aber bei einem Fehler den ganzen Skill-Aufruf ab und liefe, bevor die Hooks registriert sind (§ 9).

## 3. Andockpunkte (Ist → Soll)

| Datei | Ist | Soll |
|---|---|---|
| `auto-feature/hooks/marke.py` | fehlt | neu: Lauf-Marke (Bibliothek und CLI `start`/`ende`), § 4.2 |
| `auto-feature/hooks/hauptsession.py` | fehlt | neu: Einstieg der Skill-Hooks, Argumente `<skill> <modus>`, Modi `bash`, `agent`, `edit`, `skill`, `once`, § 4.3–4.9 |
| `auto-feature/hooks/shellzerlegung.py` | `Befehl` ohne Umleitungsziele (`:70-83`); `&>>` wird in `&>` und `>` geteilt (Operatorliste `:375`); Umleitungen nach `}`, `)`, `done`, `fi`, `esac` und ohne Kommando gehen verloren (`:434-438`, `:509-527`, `:716-724`) | `Befehl.umleitungen`: Liste `(operator, ziel, roh)`, Ziel expandiert oder `None` (unbestimmt); § 4.4 |
| `auto-feature/hooks/hookbasis.py` | Basis aus TF1 | wiederverwendet (Eingabe, Temp-Wurzeln, `GitLaeufer`, `repo_art`, Fehler-Log, `hook_fehler`); gemeinsame Teile beider Einstiege wandern hierher |
| `auto-feature/hooks/frontmatter.py` | Hook-Felder `type`, `command`, `timeout`, `onFailure` (`:24`); `true` gesperrt (`:22`) | zusätzlich `once: true` (Ausnahme vom gesperrten `true` nur für dieses Feld); Matcher `"*"` gequotet |
| `auto-feature/hooks/test_hookpfade.py` | prüft Hook-Befehle in `agents/*.md` und `*/SKILL.md` | prüft zusätzlich die Skill-Hooks (§ 4.11) und die Form von `ROLLEN` und `PRAEFIX` |
| `auto-feature/scripts/agent-stats.py` | keine Rollenliste, `PRUEFROLLEN` `:395`, `gruppe()` `:386`, `PRAEFIX` `:828` | Konstante `ROLLEN` (§ 4.5), sonst unverändert |
| `auto-feature/SKILL.md` | Agent-Aufrufe `:134`, `:148`, `:295`, `:306`; keine Code-Edits `:148`; Start `:22-35`; harter Stopp `:270-287`; Format „gilt auch für … jede andere Session“ `:291` | `hooks:`; Startbefehl, Endbefehl, Sätze mit Regel-ID; Rollen verweisen auf `ROLLEN`; Lesehinweis § 4.10 |
| `pr-review-loop/SKILL.md` | „Harte Grenzen“ `:22-28`; Agent-Aufrufe `:108`, `:152`, `:246`; Mehrere PRs `:85`; Worktrees `:111`; Statistik `:243-251`; Abschlussmeldung `:231-241` | `hooks:`; Start, Fortsetzung, Ende (nach dem letzten PR des Threads); Grenzen als Satz mit Regel-ID; Lesehinweis |
| `fix-findings/SKILL.md` | Merge `:27-33`; Branch `:53-55`; Probe `:77`; Statistik `:96-98`; Abschluss `:91` | `hooks:`; Start bei jeder Liste, Ende nach § 4.2; Regeln als Satz mit Regel-ID; Lesehinweis |
| `feature-file/SKILL.md` | Commit/PR nur auf Ansage `:38`; Statistik nach `~/.claude/CLAUDE.md` `:52` | `hooks:`; Start, Ende bei Freigabe und Abbruch; Satz mit Regel-ID; Lesehinweis |
| `architektur-rat/SKILL.md` | Statistik „nach `auto-feature`“ `:56` | Lesehinweis (kein Hook) |
| `README.md` | Abschnitt `auto-feature/hooks/` (TF1) | Skill-Hooks, Lauf-Marke, Regel-IDs, Start- und Endbefehl |
| `auto-feature/evals/hooks/live_probe_skill.py` | fehlt | neu: Live-Probe TF2-D7 (nicht in der Suite) |
| `security-audit/scripts/test_skill_text.py` | liest `pr-review-loop`/`fix-findings`-SKILL.md (`:31-32`); YAML-Test nur für `security-audit` (`:153`) | unverändert; muss nach den Prosa-Änderungen grün bleiben |

## 4. Verhalten im Einzelnen

### 4.1 Einbindung im Frontmatter

Befehle wie TF1: `/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/hauptsession.py" <skill> <modus>`, Timeout 10 s, `onFailure: continue` (§ 4.3).

| Skill | `Bash` | `Agent\|Task` | `Edit\|Write\|MultiEdit\|NotebookEdit` | `Skill` | `"*"` mit `once: true` |
|---|---|---|---|---|---|
| `auto-feature` | `bash` | `agent` | `edit` | `skill` | `once` |
| `pr-review-loop` | `bash` | `agent` | `edit` | `skill` | `once` |
| `fix-findings` | `bash` | `agent` | – | `skill` | `once` |
| `feature-file` | `bash` | – | – | `skill` | `once` |

- **Nur Hauptsession:** Jede Eingabe mit `agent_id` beendet den Hook sofort mit Exit 0 (alle Modi). Laut Programmtext feuern Skill-Hooks in Subagenten wahrscheinlich gar nicht (§ 9); der Filter sichert ab, die Live-Probe zeigt es.

### 4.2 Lauf-Marke (`marke.py`)

- **Ablage:** `~/.claude/state/generalskills/marken/<session_id>/<skill>.json` (TF1 `zustand_ordner()`), Ordner `0o700`. `session_id` und `skill` müssen `[A-Za-z0-9_-]+` sein.
- **Inhalt:** `{"skill", "sitzung", "start", "ende", "quelle", "daten"}`. Zeiten als UTC-ISO-Text; `ende` = `null`, solange nicht beendet; `quelle` = `"start"` (Startbefehl) oder `"once"` (Rückfall); `daten` = Startdaten oder `null`.
- **Letzte Aktivität** = mtime der Datei. Jeder Lauf von `hauptsession.py`, der eine aktive Marke findet, setzt sie per `os.utime` auf jetzt (höchstens einmal je 60 s). Kein Neuschreiben, also kann ein paralleles Auffrischen kein gerade gesetztes `ende` überschreiben.
- **Aktiv** ist eine Marke, wenn `ende` `null` ist, die letzte Aktivität höchstens 48 h zurückliegt und, bei `quelle` = `"once"`, keine Marke eines anderen Workflow-Skills derselben Session mit `quelle` = `"start"` aktiv ist (**schwache Marke**). `start` zählt für das Alter nicht (TF2-D2: Lauf vor 72 h begonnen, vor 1 h aktiv → wirkt). Eine Marke, die sich nicht lesen oder parsen lässt, ist ein Fehler (§ 4.3), keine fehlende Marke.
- **Workflow-Skills:** `auto-feature`, `pr-review-loop`, `fix-findings`, `feature-file`, `security-audit`.
- **Startbefehl** (schreibt die Marke neu mit `quelle` = `"start"`, `start` = jetzt, `ende` = `null`; setzt `ende` aller Marken anderer Workflow-Skills derselben Session; Ausgabe `Lauf-Marke <skill> gesetzt.`, Exit 0):
  - `auto-feature`, mit den Argumenten als gequotetem Heredoc (keine Shell-Auswertung):
    ```
    /usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py" start auto-feature ${CLAUDE_SESSION_ID} <<'NS_ARGUMENTE'
    $ARGUMENTS
    NS_ARGUMENTE
    ```
    `daten` = `{"feature_file": <pfad>}`: der ganze Argumenttext ohne führenden und abschließenden Leerraum, `~` am Anfang expandiert, relativ zum Arbeitsverzeichnis des Befehls absolut gemacht. Leer → `daten` = `{}`. Existiert die Datei nicht, setzt er die Marke trotzdem und gibt zusätzlich `Warnung: Feature-File <pfad> nicht gefunden.` aus.
  - die übrigen drei: `/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py" start <skill> ${CLAUDE_SESSION_ID} </dev/null`, `daten` = `{}`.
- **Endbefehl:** `… marke.py ende <skill> <session_id>` setzt `ende` = jetzt und beendet zusätzlich alle schwachen Marken der Session (`quelle` = `"once"`, auch anderer Skills). Fehlt die Marke, Exit 0 mit Hinweis.
- **Wann der Lauf endet** (wo der Skilltext den Endbefehl nennt):
  - `auto-feature`: am harten Stopp.
  - `pr-review-loop`: an der Abschlussmeldung (sauber, Stillstand, Rundengrenze); führt der Thread mehrere PRs, erst nach der letzten.
  - `fix-findings`: Kam die Liste aus einem Reviewer-Thread (Zeile „Antwort an:“ im Kopf), nur nach dem Merge; sonst bleibt die Marke für Folgelisten stehen, bis 48 h ohne Aktivität vergehen, ein anderer Workflow-Skill startet oder der User den Lauf beendet (§ 11 W8). Ohne „Antwort an:“ (vom User eingefügt): mit der Abschlusstabelle bzw. nach dem Merge.
  - `feature-file`: bei Freigabe und bei Abbruch.
- **`once`-Modus:** Besteht für Skill und Session keine aktive Marke (fehlend, beendet oder älter als 48 h; eine schwache Marke, die nur wegen einer fremden Startmarke ruht, zählt als vorhanden), schreibt er eine neue mit `quelle` = `"once"`, `start` = jetzt, `daten` = `null` (temporäre Datei + `os.replace`; unmittelbar davor liest er erneut und schreibt nicht, wenn inzwischen eine Startmarke mit `ende` = `null` liegt). Er beendet keine anderen Marken und endet immer mit Exit 0 ohne Ausgabe (nur dann gilt der Lauf als erfolgreich und der Hook wird entfernt, § 9).
- **`skill`-Modus** (PreToolUse auf das Skill-Werkzeug): Ist `tool_input.skill` `security-audit` (ohne Plugin-Präfix), setzt er `ende` der eigenen Marke; nie Block, Exit 0. Andere Ziele lassen die Marke unverändert: Ein per Werkzeug geladener `auto-feature` kann auch nur zum Lesen geladen sein (§ 11 B1), sein Startbefehl beendet die anderen Marken.
- **Aufräumen:** Beim Anlegen eines Sitzungsordners löscht `marke.py` Sitzungsordner, deren jüngste Datei älter als 7 Tage ist (wie TF1 `_aufraeumen`; Fehler dabei sind Nebensache).
- **Bibliothek für TF3/TF4:** `aktive_marke(skill, session_id) -> dict | None` und `verlange_daten(eingabe, skill, feld)`: liefert `daten[feld]`; fehlt es (schwache Marke oder Start ohne Argument), wirft es `Blockiert` mit `NS-MARKE: Lauf-Marke von <skill> ohne <feld>. Stattdessen: den Startbefehl aus dem Skill ausführen: <befehl mit echter session_id>.` (TF2-D10).

### 4.3 Ablauf von `hauptsession.py` und Fehlerverhalten

1. Eingabe lesen (TF1 `lies_eingabe`). `agent_id` vorhanden → Exit 0.
2. **Start und Ende frei:** Modus `bash` und der Befehl ist genau ein Startbefehl oder Endbefehl in einer der Formen aus § 4.2 (Einzeiler: eine Zeile ohne `;`, `&`, `|`, `` ` ``, `$(`, `>`, `<` außer `</dev/null`; Heredoc-Form: genau die drei Zeilen, die letzte ist `NS_ARGUMENTE`, danach nichts; Pfad als `"$HOME/…"`, `~/…` oder ausgeschrieben) → Exit 0 vor jeder anderen Prüfung.
3. Modi `once` und `skill` → § 4.2.
4. Aktive Marke für `<skill>` und `session_id` suchen. Keine → Exit 0 ohne Ausgabe (TF2-D2). Sonst Aktivität auffrischen.
5. Regeln des Skills für den Modus prüfen (§ 4.4–4.9).
6. **Ergebnis:** Verstoß → Exit 2, stderr im TF1-Format `NS-<REGEL>: <was> (<Ort>). Stattdessen: <Ersatz>.` Rückfrage → Exit 0, stdout `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": "NS-<REGEL>: …"}}`. Ein Verstoß geht jeder Rückfrage vor. Jede Meldung endet mit dem **Ausweg:** `Läuft kein <skill>-Lauf (Skill nur gelesen oder Lauf beendet): <Endbefehl mit der session_id aus der Eingabe>.`
7. **Fehler** (ungültiges JSON, Ausnahme, git-Timeout, Budget, unlesbare Marke, TF1-`Blockiert` aus `hook_fehler`):
   - vor dem Ergebnis von Schritt 4 (keine aktive Marke festgestellt) → Exit 0, stdout `{"systemMessage": "NS-HOOK: …"}`, Zeile in `hookfehler.log`;
   - mit aktiver Marke in den Modi `agent` und `bash` → Exit 2 mit `NS-HOOK: Prüfung fehlgeschlagen (<Art>). …` und dem Ausweg; im Modus `bash` nur, wenn der Befehl ein Regelwort des Skills enthält (`git`, `gh`, `tee`, `sed` oder ein Umleitungsoperator), sonst wie oben fail-open;
   - Modus `edit` immer fail-open (Spec, Plan und Stand-Datei sind vorgeschriebene Schritte; TF1 § 9 W4); `once` und `skill` immer Exit 0.

### 4.4 Shell-Zerlegung und Schreibziele

- Bash-Befehle zerlegt der TF1-Parser (`cwd` der Eingabe). Nicht zerlegbar: Block nur bei aktiver Marke und einem Regelwort (wie TF1 E9), Meldung `NS-HOOK` mit Ausweg.
- **Umleitungen im Parser:** `Befehl.umleitungen` = Liste `(operator, ziel, roh)` (`ziel` expandiert oder `None`, `roh` = Wortlaut nach Quote-Entfernung) nur für Ausgabe-Umleitungen `>`, `>>`, `>|`, `&>`, `&>>` (ein Operator), `n>`/`n>>` und `>&ziel`, wenn das Ziel kein Deskriptor ist. Umleitungen nach einer Gruppe oder Schleife (`{ …; } > f`, `( … ) > f`, `done > f`, `fi > f`, `esac > f`) und ohne Kommando (`> x.py`) ergeben einen `Befehl` (Name leer) mit diesen Umleitungen.
- **Schreibziele** eines Befehls: Ziele aus `umleitungen`; bei `tee` jedes Nicht-Options-Argument; bei `sed` mit `-i`, `-i<suffix>`, `--in-place[=…]` (auch gebündelt, `-Ei`) jedes Dateiargument (ohne `-e`/`-f`: alle Nicht-Options-Argumente nach dem ersten; mit `-e`/`-f`: alle Nicht-Options-Argumente). Relativ zum wirksamen Verzeichnis. Nicht bestimmbar (Variable ohne Wert, Glob) → **unbestimmt**.
- **Nie geschützt:** `/dev/null`, `/dev/stdout`, `/dev/stderr`, `/dev/fd/<n>`, Ziele unter einer Temp-Wurzel (TF1 `temp_wurzeln`, auch per `realpath`). **Testnaht:** Ein Ziel unter einer der `NS_HOOK_ECHT`-Wurzeln (TF1 § 9 W7) gilt nie als Temp, damit Fixtures unter `mkdtemp` echte Ziele darstellen.
- Weitere Schreibwege (`cp`, `mv`, `python -c`, Skripte) bleiben Prosa (§ 8).

### 4.5 `NS-ROLLE`: Agent-Aufrufe (TF2-D1; `auto-feature`, `pr-review-loop`, `fix-findings`)

- **Präfix:** `tool_input.description` muss auf `PRAEFIX` aus `agent-stats.py` passen (`^(TF\d+\w*|FF|audit|PR ?#?(\d+))[\s:]+(.+)$`, ohne Groß-/Kleinschreibung; der Hook liest das Muster per `ast` aus dem `re.compile`-Aufruf und setzt `re.I` fest, der Pfadtest hält diese Form fest). Danach die Art je Skill: `auto-feature` nur `TF…`; `pr-review-loop` nur `PR…`; `fix-findings` `PR…` oder `audit`.
- **Rolle:** Das erste Wort des Rests muss in `ROLLEN` stehen; was folgt (`T2`, `R1`, `Korrektheit+Verträge-AF`), prüft der Hook nicht.
- **`ROLLEN`** (Tupel aus Strings in `agent-stats.py`, einzige Quelle, per `ast` gelesen, denn `agent-stats.py` muss nicht unter `/usr/bin/python3` 3.9 laufen): `Spec-Review`, `Plan-Review`, `Spec-Review-H`, `Plan-Review-H`, `Impl`, `Impl-M`, `Impl-V`, `Task-Review`, `Task-Review-M`, `Re-Review`, `Fix`, `Härtung`, `Design-Pass`, `Builder-Check`, `Druckprobe`, `Druckprobe-alt`, `Review`, `Delta-Review`, `Repro`, `Audit-Review`, `Audit-Prüfer`, `Injection-Replay`, `Pentest-Agent`, `Rat-Pragmatiker`, `Rat-Risiko`, `Hook-Probe`, `Recherche` (E5).
- **Modell:** `subagent_type` fehlt → `general-purpose`. Beginnt er mit `opus-` → `model` muss `"opus"` sein; mit `sonnet-` → `"sonnet"`; `general-purpose` → `model` gesetzt und nicht leer. Andere Typen: kein Modell-Check.

### 4.6 `NS-CODE`: `auto-feature` schreibt in der Hauptsession keinen Code (TF2-D3)

- **Code-Datei:** Endung `ts tsx mts cts js jsx mjs cjs py go rb java kt rs cs php swift` (Liste des Befehls „Tests im Diff“), Groß-/Kleinschreibung egal; `*.config.ts` ist Code, `*.config.json` nicht (E8).
- Geblockt: Edit/Write/MultiEdit (`file_path`) und NotebookEdit (`notebook_path`) auf eine Code-Datei; Bash mit einem Schreibziel mit Code-Endung oder einem unbestimmten Ziel, dessen wörtlicher Text auf eine Code-Endung endet. Ziele unter Temp-Wurzeln sind frei.
- Frei: Spec, Plan, Stand-Datei, Statistik, Markdown, JSON, YAML, Shell-Skripte (E9).
- Ersatz: „Code schreibt ein Implementierer-Subagent (Plan-Task oder Fix).“

### 4.7 `NS-NURLESEN`: Grenzen von `pr-review-loop` (TF2-D4)

- **Schreiben** (Edit/Write/MultiEdit/NotebookEdit oder Bash-Schreibziel): frei nur unter `~/.claude/agent-stats/` (auch per `realpath`), unter Temp-Wurzeln, auf den nie geschützten Zielen (§ 4.4) und im Memory-Ordner des Projekts der Session (`<dirname(transcript_path)>/memory/`, E6). Alles andere, auch unbestimmte Ziele, wird geblockt.
- **git in einem echten Repo** (TF1 `repo_art`; Wegwerf-Repos frei), **Positivliste**: frei sind `status`, `diff`, `log`, `show`, `fetch`, `rev-parse`, `rev-list`, `cat-file`, `ls-remote`, `ls-files`, `ls-tree`, `merge-base`, `blame`, `grep`, `describe`, `shortlog`, `name-rev`, `for-each-ref`, `show-ref`, `diff-tree`, `range-diff`, `cherry`, `check-ignore`, `check-attr`, `count-objects`, `var`, `version`, `help`; `config` nur mit `--get*`/`--list`/`-l`; `remote` nur ohne Unterbefehl, mit `-v`, `show`, `get-url`; `branch` nur ohne Argumente oder mit `-a`, `-r`, `-v`, `-vv`, `--list`, `--show-current`, `--contains`, `--merged`, `--no-merged`; `tag` nur ohne Argumente oder mit `-l`/`--list`; `symbolic-ref` nur mit einem Argument (lesen); `stash` nur `list`, `show`; `worktree` nur `list`, `prune`, `add --detach <pfad> …` und `remove [--force] <pfad>` mit `<pfad>` unter einer Temp-Wurzel (Reviewer-Worktrees liegen im Scratchpad, `pr-review-loop/SKILL.md:111`). Jeder andere Unterbefehl wird geblockt (E10).
- **gh**, Positivliste: frei `pr view|diff|checks|list|status`, `run view|list|watch`, `issue view|list`, `repo view`, `search …`, `auth status`, `release view|list`, `api` ohne `-X`/`--method` außer `GET` und ohne `-f`/`-F`/`--field`/`--raw-field`/`--input`. Rückfrage: `pr review`, `pr comment`. Alles andere (u. a. `pr merge`, `pr edit`, `pr close`, `api -X POST`) wird geblockt.

### 4.8 `fix-findings` (TF2-D5)

- **`NS-PROBE`** (echte Repos): geblockt, wenn die betroffenen Pfade bzw. das Repo uncommittete Änderungen haben (`git status --porcelain [-- <pfade>]` nicht leer; bei `clean` zählen nur unversionierte Dateien):
  - `git checkout [<tree-ish>] -- <pfad>…`; `git checkout <pfad>` (Argument ist kein Branch, Tag oder Commit, existiert aber als Pfad); bei mehreren Argumenten ohne `--` ist nur das erste ein möglicher Ref (`git checkout HEAD <pfad>` stellt den Pfad wieder her), `-b`, `-B` und `--orphan` nehmen keine Pfade; `git restore <pfad>…` (außer nur `--staged`);
  - `git checkout -f|--force`, `git reset --hard|--merge|--keep`, `git stash` ohne Unterbefehl, `push`, `save`, `git clean` mit `-f`.
  - Ersatz: „Probe von Hand zurücknehmen (Edit).“ Ein Commit ist kein Ersatz: Die Probe läge im Fix-Commit, und die git-Rücknahme der Probe bliebe gesperrt, solange sie uncommittet im Pfad liegt (git geht nur bei sauberem Pfad).
- **`NS-PUSH`** (echte Repos): `git push` mit `-f`, `--force`, `--force-with-lease[=…]`, `--force-if-includes` oder einem Refspec mit führendem `+`.
- **`NS-BASIS`** (echte Repos): `git commit`, `merge`, `cherry-pick`, `revert`, `am` auf dem Default-Branch. Default-Branch: `git symbolic-ref --short refs/remotes/origin/HEAD` ohne `origin/`; fehlt der Verweis, `main`, falls lokal vorhanden, sonst `master`. Ersatz: „auf den PR-Branch wechseln bzw. den Worktree des Audit-Wegs nutzen.“
- **`NS-MERGE`:** `gh pr merge` → Rückfrage.
- Frei: `git checkout <branch>`, `git switch <branch>`, `git checkout -b <tmp> origin/<branch>`, `git pull --ff-only`, normaler `git push` (auch `git push origin <tmp>:<branch>`), `git merge origin/<basis>` und `git merge --ff-only …` auf einem anderen als dem Default-Branch, `git worktree add -b`.

### 4.9 `NS-ANSAGE`: `feature-file` (TF2-D6)

`git commit` und `git push` in einem echten Repo sowie `gh pr create` → Rückfrage. Im Wegwerf-Repo frei.

### 4.10 Prosa (TF2-D8)

- Jede übernommene Regel steht nur noch als ein Satz mit Regel-ID: `auto-feature` (`NS-ROLLE`, `NS-CODE`), `pr-review-loop` („Harte Grenzen“ → `NS-NURLESEN`; Agent-Beschreibung → `NS-ROLLE`), `fix-findings` (`NS-PROBE`, `NS-PUSH`, `NS-BASIS`, `NS-MERGE`, `NS-ROLLE`), `feature-file` (`NS-ANSAGE`). Was ein Urteil verlangt (Befehlswort erkennen, ob ein Merge deployt), bleibt Prosa.
- **Startbefehl** als erster Schritt jedes Skills; zusätzlich `auto-feature` Start-Schritt 0 (Fortsetzung, auch nach Kompaktierung oder `/clear`), `fix-findings` bei jeder Folgeliste, `pr-review-loop` bei jeder vom User freigegebenen Fortsetzung nach Stillstand oder Rundengrenze.
- **Endbefehl** an den Endpunkten aus § 4.2.
- **Lesehinweis** (§ 11 B1): Jeder Verweis auf das Statistikformat (`auto-feature/SKILL.md:291`, `pr-review-loop/SKILL.md:246`, `fix-findings/SKILL.md:96`, `feature-file/SKILL.md:52`, `architektur-rat/SKILL.md:56`) und auf Regeln aus `auto-feature` (`fix-findings/SKILL.md:19,67,72`, `pr-review-loop/SKILL.md:104,200,201`) sagt: „`~/.claude/skills/auto-feature/SKILL.md` lesen (Read), nicht per Skill-Werkzeug laden“. Für die globale `CLAUDE.md` steht derselbe Wortlaut als `[Ops]` im PR-Body.
- `auto-feature` „Agent-Statistik“: Rollen-Namen verweisen auf `ROLLEN`; `Recherche` kommt dazu.
- `README.md`: Skill-Hooks, Lauf-Marke (Ablage, Start, Ende, schwache Marke, 48 h, Ausweg), Regel-IDs `NS-ROLLE`, `NS-CODE`, `NS-NURLESEN`, `NS-PROBE`, `NS-PUSH`, `NS-BASIS`, `NS-MERGE`, `NS-ANSAGE`, `NS-MARKE`.

### 4.11 Pfadtest (Erweiterung TF1-D9)

`test_hookpfade.py` akzeptiert `once: true` und gequotete Matcher und prüft zusätzlich: Die vier Skills tragen genau die Modi aus § 4.1; jeder `hauptsession.py`-Befehl nennt als erstes Argument den eigenen Skillnamen; `onFailure` ist `continue`; `ROLLEN` ist ein Tupel aus String-Literalen und `PRAEFIX` ein `re.compile` mit String-Literal (beide per `ast` lesbar).

### 4.12 Vorgeschriebene Befehle der Hauptsession (TF2-D9)

`test_hauptsession_befehle.py` nach dem Muster von TF1 § 4.10: sammelt Inline-Code und Codeblöcke aus den ganzen Rümpfen von `auto-feature`, `pr-review-loop`, `fix-findings` und `feature-file`; ersetzt zuerst Platzhalter `<…>`; behält danach die Stücke mit `git`, `gh`, `tee`, `sed`, `marke.py`, `agent-stats.py` oder einem Umleitungsoperator. Jedes Stück braucht einen Tabelleneintrag: **vorgeschrieben** (konkreter Befehl mit Beispielwerten und erwartetes Ergebnis „frei“ oder „Rückfrage <Regel-ID>“) oder **nicht** (Grund). Vorgeschriebene Befehle laufen bei aktiver Startmarke ihres Skills durch `hauptsession.py <skill> bash` (cwd = echtes Fixture-Repo, mit `origin` und Default-Branch, wo nötig). Ausdrücklich dabei: das Statistik-Rezept aus `pr-review-loop` (`{ …; } > "$f"` mit Ziel unter `~/.claude/agent-stats/`), `agent-stats.py import … self --tf PR<n>`, `git worktree add --detach <scratchpad>/rev-1-1 <sha>`, `git checkout -b <tmp> origin/<branch>`, `git push origin <tmp>:<branch>`, `git merge origin/<basis>`, `git worktree add -b`, Start- und Endbefehle.

### 4.13 Live-Probe (TF2-D7)

`auto-feature/evals/hooks/live_probe_skill.py <worktree>` (nicht in der Suite, Muster TF1 `live_probe.py`):
1. Probe-Repo per `mktemp -d` mit `git init` und einem Commit; darin `.claude/skills/probe-auto-feature/SKILL.md`: Frontmatter von `<worktree>/auto-feature/SKILL.md` ohne `model` und `effort`, Name umbenannt, `$HOME/.claude/skills/auto-feature/` in Hook-Befehlen auf `<worktree>/auto-feature/` umgeschrieben; kurzer Probe-Rumpf mit Start- und Endbefehl (umgeschrieben).
2. `claude -p` im Probe-Repo (`--model haiku`, `--output-format stream-json --verbose`, Werkzeuge `Skill`, `Agent`, `Bash`, `Write` freigegeben), Auftrag der Reihe nach:
   1. Skill aufrufen, Startbefehl ausführen;
   2. Subagent mit Beschreibung `probe ohne praefix` (erwartet: `NS-ROLLE`);
   3. Endbefehl, derselbe Aufruf (erwartet: Subagent läuft, antwortet `OK`);
   4. Skill erneut aufrufen **ohne** Startbefehl, dann Bash `true`, dann derselbe Aufruf (erwartet: `NS-ROLLE` über die schwache Marke aus `once`);
   5. Subagent `TF9 Impl T1` (`general-purpose`, `model` `haiku`) legt per Write `probe.py` im Probe-Repo an (erwartet: angelegt, kein `NS-`).
3. Auswertung nur aus `tool_result`-Ereignissen (TF1 § 9 W1): je Schritt `bestanden`, `nicht bestanden`, `nicht auswertbar` mit Beleg; Exit 0 nur, wenn alle bestanden. Die Probe räumt ihren Sitzungsordner unter `~/.claude/state/generalskills/marken/` danach.
4. Eintrag per `agent-stats.py add`, Rolle `Hook-Probe`.

## 5. Testebenen

| Ebene | Schnittstelle | Mocks | Für |
|---|---|---|---|
| **Hook-Prozess** (vorhanden aus TF1, zweiter Einstieg) | `/usr/bin/python3 auto-feature/hooks/hauptsession.py <skill> <modus>`, Hook-JSON auf stdin; Ergebnis = Exit-Code, stderr, stdout-JSON | keine; Git-Fixtures in `mktemp`-Repos, `HOME`/`TMPDIR` auf Testordner, `NS_HOOK_ECHT` für Repos und Schreibziele | TF2-D1 bis D6, D9 |
| **Marke-CLI** | `/usr/bin/python3 auto-feature/hooks/marke.py start|ende …` als Kindprozess, danach der Hook-Prozess | Uhr: Markendatei mit zurückgesetzter mtime (`os.utime`) bzw. altem `start` (Systemgrenze Zeit) | TF2-D2, D10 |
| **Modul-API für TF3/TF4** | `marke.verlange_daten` | keine | TF2-D10 (Aufrufer entstehen erst in TF3/TF4) |
| **Repo-Dateien** | Frontmatter und Text der Skills, `agent-stats.py` | keine | § 4.11, D9-Einstufung |
| **Live-Lauf** | `claude -p` mit Projektkopie des Skills | Modell `haiku` | TF2-D7 (nicht in der Suite) |

Interne Funktionen (Parser, Positivlisten) bekommen keine eigenen Tests; jeder Fall lässt sich über einen Befehl am Hook-Prozess auslösen. Testbefehl wie TF1: `/usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'`; ganze Suite zusätzlich `python3 auto-feature/scripts/test_agent_stats.py` und `cd security-audit && python3 -m pytest -q`.

## 6. Abnahmekriterien (DoD aus dem Feature-File)

| ID | Nachweis | Kriterium (Kurzform) | Wo |
|---|---|---|---|
| TF2-D1 | [Test] | Agent-Aufruf ohne Präfix, mit Rolle außerhalb `ROLLEN` oder ohne passendes `model` geblockt; korrekte Aufrufe (`Repro`, `Korrektheit+Verträge-AF`, `PR12 Fix R2`, `audit Fix R1`) frei | § 4.5 |
| TF2-D2 | [Test] | ohne aktive Marke (vorher, nach Ende, nach 48 h, andere Session, anderer Workflow-Skill gestartet) und mit `agent_id` weder Block noch Rückfrage; Lauf vor > 48 h begonnen, vor 1 h aktiv → wirkt | § 4.2, § 4.3 |
| TF2-D3 | [Test] | `auto-feature`: Edit, Write, Umleitung, `tee`, `sed -i` auf Code-Dateien geblockt; Spec, Plan, Stand-Datei, Statistik frei | § 4.6 |
| TF2-D4 | [Test] | `pr-review-loop`: Schreiben außerhalb Statistik/Scratchpad, schreibende git-Befehle, `gh pr merge` geblockt; `gh pr review`/`comment` Rückfrage; Lesebefehle, Worktree `--detach`/`remove` im Scratchpad, Temp-Ziele, `/dev/null` frei | § 4.7 |
| TF2-D5 | [Test] | `fix-findings`: `checkout --`/`restore` auf geänderte Datei, Force-Push, Commit auf Default-Branch geblockt; `gh pr merge` Rückfrage; PR-Branch, `pull --ff-only`, normaler Push frei | § 4.8 |
| TF2-D6 | [Test] | `feature-file`: `git commit`, `git push`, `gh pr create` → Rückfrage | § 4.9 |
| TF2-D7 | [Test] | Live-Probe: blockt ohne Präfix, nach Endbefehl frei, nach erneutem Aufruf wieder geblockt; Subagent schreibt Code-Datei ungehindert | § 4.13 |
| TF2-D8 | [Code] | übernommene Regeln als Satz mit Regel-ID; Endpunkte mit Endbefehl, Start und Fortsetzung mit Startbefehl | § 4.10 |
| TF2-D9 | [Test] | jeder vorgeschriebene Befehl der Hauptsession frei oder mit genau der vorgesehenen Rückfrage | § 4.12 |
| TF2-D10 | [Test] | Startbefehl von `auto-feature` legt Marke mit Feature-File-Pfad an; ohne Startbefehl legt `once` eine Marke ohne Daten an, und `verlange_daten` blockt mit Aufforderung zum Startbefehl | § 4.2 |
| TF2-D11 | [Ops] | Nikolaus macht nach dem Merge je einen normalen Lauf von `auto-feature`, `pr-review-loop`, `fix-findings` | PR-Checkliste |

## 7. Entscheidungen/Annahmen

- **E1 Startbefehl mit gequotetem Heredoc** nur bei `auto-feature` (die einzigen gebrauchten Startdaten); die Shell wertet den Argumenttext nicht aus.
- **E2 Marke je Skill und Session als eigene Datei,** letzte Aktivität als mtime: Start und Ende eines Skills berühren nur seine Datei und das `ende`-Feld der anderen.
- **E3 Gemischtes Fehlerverhalten** (§ 4.3 Punkt 7), `onFailure: continue`: ohne aktive Marke fail-open (TF2-D2, und ein Absturz beim Import sperrt keine Session); mit aktiver Marke in `bash`/`agent` fail-closed wie TF1-D6, denn gerade dann ginge sonst ein `git checkout --` auf eine geänderte Datei bei einem git-Timeout durch; Start und Ende immer frei, damit sich ein Lauf mit kaputtem Hook beenden lässt; `edit` fail-open wie TF1 § 9 W4. Abweichung vom TF1-Default `onFailure: block` (die Entscheidung trifft der Hook selbst, nicht die CLI).
- **E4 Rückfrage statt Block** dort, wo der Skill eine Ausnahme auf Bitte des Users kennt (Feature-File-Default). `gh pr merge` in `pr-review-loop` bleibt Block, weil TF2-D4 es verlangt; ein Merge auf Befehl des Users (`pr-review-loop/SKILL.md:258`) geht nach dem Endbefehl.
- **E5 `Recherche` in `ROLLEN`:** Die Hauptsession startet für Nachschlagearbeit Subagenten, die keiner Skillrolle entsprechen; ohne Eintrag blockte `NS-ROLLE` sie oder zwänge sie unter eine falsche Rolle. Abweichung von der Feature-File-Liste der Rollenquellen.
- **E6 Memory-Ordner des Projekts frei in `pr-review-loop`:** Das Auto-Memory verlangt Write in `<dirname(transcript_path)>/memory/`; das ändert kein Repo. Abweichung vom Wortlaut von TF2-D4.
- **E7 `ROLLEN` und `PRAEFIX` per `ast`:** `agent-stats.py` hat keinen Vertrag mit Python 3.9, die Hooks schon; der Pfadtest hält die Literal-Form fest.
- **E8 Code nach Endung:** `*.config.ts` zählt als Code (die Skillregel schließt Config ein), `*.config.json` nicht.
- **E9 Endungen, nicht Inhalte:** Shell-Skripte, JSON- und YAML-Config schreibt die Hauptsession weiter; dafür bleibt die Prosa zuständig.
- **E10 Positivlisten in `pr-review-loop`** (git und gh) statt der Sperrliste aus TF2-D4: Der Reviewer-Thread liest nur; jeder nicht gelistete Unterbefehl (`revert`, `am`, `add`, `rm`, `mv`, `update-ref`, `gh pr edit`, `gh api -X POST` …) ändert etwas. TF2-D9 sichert ab, dass jeder vorgeschriebene Befehl auf der Liste steht.
- **E11 `NS-PROBE` über TF2-D5 hinaus** (`checkout -f`, `reset --hard|--merge|--keep`, `stash`, `clean -f` bei uncommitteten Änderungen): verlieren den Fix wie `checkout --`, kein Schritt von `fix-findings` verlangt sie.
- **E12 Marke von `fix-findings` aus einem Reviewer-Thread endet erst nach dem Merge:** Abweichung vom Default „mit der Abschlusstabelle“; Folgelisten kommen ohne neuen Skill-Aufruf, `once` registriert sich nicht neu, und gerade späte Runden brauchen `NS-PROBE`.
- **E13 Schwache Marke:** siehe § 4.2, § 11 und § 12.

## 8. Grenzen (bleibt Prosa oder ungeprüft)

- `security-audit` setzt bis TF4 keine Marke. Ein per Skill-Werkzeug gestartetes Audit beendet die Marke des laufenden Skills (`skill`-Modus); ein getipptes `/security-audit` nach einem abgebrochenen `pr-review-loop` nicht: Dann blocken dessen Wächter das Schreiben des Audits bis zum Endbefehl (Ausweg in der Meldung), 48 h oder `/clear`.
- Ein getipptes `/<skill>` löst kein PreToolUse aus; den Wechsel zwischen den vier Skills leistet allein der Startbefehl des neuen Skills Fehlt bei einem getippten `/auto-feature` nach `feature-file` der Endbefehl von `feature-file` (Freigabe ohne Ende) **und** überspringt `auto-feature` seinen Startbefehl, bleibt die `feature-file`-Marke aktiv und `NS-ANSAGE` fragt bei Commit und Push nach; der Ausweg steht in der Meldung (§ 12 B1).
- Lädt eine Session `auto-feature` trotz Lesehinweis per Skill-Werkzeug, entsteht eine schwache Marke: wirksam, wenn kein anderer Lauf aktiv ist (Ausweg in jeder Meldung, Ende mit dem nächsten Endbefehl eines Skills).
- Schreiben per `cp`, `mv`, `python -c`, Skripten und git-Aliasse sieht kein Hook.
- Eine Argumentzeile, die genau `NS_ARGUMENTE` lautet, beendet den Heredoc des Startbefehls vorzeitig.
- Der erste Werkzeugaufruf nach einem Skill-Aufruf kann laufen, bevor `once` die Marke angelegt hat (Hooks laufen parallel); im Normalfall ist er der Startbefehl.
- Nach `/clear`, `/resume` oder einem Neustart der App sind die Skill-Hooks fort; die Marke bleibt liegen und wirkt bis zum nächsten Skill-Aufruf nicht.
- Verdacht, vor TF2 vorhanden: Claude Code ersetzt `$N` im Skill-Rumpf (Recherche); dann wären `$1`/`$3` in den awk-Befehlen von `auto-feature` (Binär-Check, „Tests im Diff“) im gerenderten Text verändert. TF2-D9 liest die Dateien, nicht den gerenderten Text; offener Punkt im Abschlussbericht.
- Ob `ask` unter `bypassPermissions` und `acceptEdits` erhalten bleibt, ist nicht abschließend belegt (§ 9).

## 9. Recherche CLI 2.1.337

Programmtext der installierten CLI und Doku (skills, hooks, sub-agents; abgerufen 2026-12-06), Rolle `Recherche`:

- **Registrierung:** Slash-Befehl und Skill-Werkzeug laufen durch dieselbe Funktion; sie registriert die Hooks nach dem Rendern des Rumpfs unter der Session-ID. Sie bleiben bis Session-Ende, `/clear` oder `/resume`; Kompaktierung löscht nichts. Ein zweiter Aufruf ersetzt gleiche Einträge. Ein fehlerhafter PreToolUse-Eintrag lässt den Skill ohne Hooks laden (Pfadtest § 4.11). (hoch; Kompaktierung mittel)
- **`once: true`:** nach dem ersten erfolgreichen Lauf entfernt, beim nächsten Skill-Aufruf neu registriert; Exit 2 und Timeout lassen ihn stehen. (hoch)
- **Subagenten:** Skill-Hooks hängen an der Session-ID, Hooks für Subagenten-Aufrufe sucht die CLI unter der `agent_id`; Skill-Hooks feuern dort wahrscheinlich nicht. (mittel)
- **Eingabe in der Hauptsession:** `session_id`, `transcript_path`, `cwd`, `scratchpad_dir` (falls vorhanden), `permission_mode`, `hook_event_name`, `tool_name`, `tool_input`, `tool_use_id`; `agent_id` nur in Subagenten. Skill-Werkzeug: `tool_input` = `{skill, args?}`.
- **`ask`:** Rückfrage an den User, eine Allow-Regel hebt sie nicht auf; im Auto-Modus fragt der User, nicht der Klassifikator; unter `claude -p` abgelehnt, Grund im Werkzeugergebnis. Unter `bypassPermissions`/`acceptEdits` deutet der Programmtext auf eine bleibende Rückfrage, nicht abschließend belegt. (hoch für default, auto, `-p`)
- **Platzhalter:** `$ARGUMENTS`, `${CLAUDE_SESSION_ID}`, `${CLAUDE_SKILL_DIR}` werden im Rumpf ersetzt, auch in Symlink-Ordnern; in `command`-Strings der Hooks nicht (dort wirkt die Shell). (hoch)
- **Inline-Shell** liefe bei jedem Laden; ein Fehlschlag bricht den Skill-Aufruf ab, die Hooks sind währenddessen nicht registriert.
- **`claude -p`:** lädt Projekt-Skills aus `<cwd>/.claude/skills` ohne Trust-Dialog und registriert ihre Hooks (nicht mit `--ignore-persisted-trust`). (mittel)
- **Ereignisse:** Ein getipptes `/name` löst kein PreToolUse aus (wohl aber `UserPromptSubmit`/`UserPromptExpansion`; ob Skill-Hooks diese bekommen, ist unbelegt).

## 10. Verlauf Spec-Review-H R1 (1/6/14, alle angenommen)

B1 Skill nur gelesen → Lesehinweis, schwache Marke, Ausweg; W1 Probe prüft `once`; W2 Folgelisten `fix-findings` → E12; W3 Heredoc nur `auto-feature`, ganzer Argumenttext; W4 gemischtes Fehlerverhalten → E3; W5 Skill-Wechsel-Hook; W6 `NS-PROBE` erweitert → E11; Klein: mtime statt `aktiv`, Parser (`&>>`, `>&ziel`, ohne Kommando), E4 neu begründet, `subagent_type` fehlt, `PRAEFIX`, gh-Schreibbefehle, `worktree remove` nur Temp, Probe ohne `model`/`effort`, E8 präzisiert, `NS-BASIS` mit merge/cherry-pick/revert/am, Grenze erster Werkzeugaufruf, E6 begrenzt.

## 11. Verlauf Spec-Review-H R2 (1/9/11)

- **B1** (W5 hob die schwache Marke auf: ein Fixer, der `auto-feature` zum Lesen lädt, beendete seine eigene Marke) → angenommen: `skill`-Modus beendet die eigene Marke nur noch beim Aufruf von `security-audit`; der Wechsel zwischen den vier Skills läuft über den Startbefehl. `UserPromptExpansion` als Wechsel-Signal abgelehnt: ob Skill-Hooks es bekommen, ist unbelegt, und die Probe kann nur einen Prompt senden.
- **W1** schwache Marken leben nach dem Endbefehl weiter → angenommen: Endbefehl beendet alle schwachen Marken der Session.
- **W2** `feature-file` → getipptes `/auto-feature` ohne Startbefehl ließe `NS-ANSAGE` den autonomen Lauf an Rückfragen hängen → zunächst als Folge-Skill-Regel angenommen, in Plan-Review R1 wieder gestrichen (§ 12 B1).
- **W3** Start/Ende frei ließ Folgezeilen durch → angenommen: exakte Formen (§ 4.3 Punkt 2).
- **W4** Testnaht für Schreibziele → angenommen (§ 4.4).
- **W5** Umleitungen nach Gruppen/Schleifen → angenommen (§ 4.4, Andockpunkt Parser).
- **W6** Wettrennen in Probe-Schritt 4 → angenommen (Bash `true` davor).
- **W7** mehrere PRs in einem Reviewer-Thread → angenommen (Ende nach dem letzten PR).
- **W8** Persistenz der `fix-findings`-Marke nur für Listen aus einem Reviewer-Thread → angenommen.
- **W9** Positivliste statt Sperrliste in `pr-review-loop` → angenommen (E10), für gh ebenso.
- **Klein** alle angenommen: § 10 eingearbeitet; `PRAEFIX` aus `re.compile` per `ast`; `once`/`"*"` im Frontmatter-Leser; Platzhalter vor dem Filter ersetzen; `worktree add --detach` wie `remove` nur unter Temp-Wurzeln; echte `session_id` im Ausweg; Warnung bei fehlendem Feature-File; `$N`-Verdacht als Grenze; `/resume`/Neustart als Grenze; Zeilenbelege korrigiert; Lesehinweis auch in `architektur-rat` und `feature-file`.

## 12. Verlauf Plan-Review-H R1 (Befunde gegen die Spec)

- **B1** Die Folge-Skill-Regel öffnete R2-B1 in `feature-file` wieder (eine `feature-file`-Session, die `auto-feature` zum Lesen lädt, bekäme dessen Wächter und verlöre `NS-ANSAGE`) → Regel gestrichen. Der Normalfall endet `feature-file` mit dem Endbefehl bei der Freigabe; der Doppelfehler (kein Ende, kein Startbefehl) steht in § 8.
- **W2** `once` muss eine beendete oder abgelaufene Marke ersetzen können → § 4.2 (`once`-Modus) präzisiert; `O_EXCL` entfällt.
- **W4** Umleitungen tragen den Wortlaut des Ziels → Tripel `(operator, ziel, roh)` (§ 4.4), nur Ausgabe-Umleitungen.
