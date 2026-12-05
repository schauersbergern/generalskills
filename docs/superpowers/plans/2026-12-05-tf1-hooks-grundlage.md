# TF1 Hook-Grundlage Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** PreToolUse-/Stop-Hooks im Frontmatter der vier Workflow-Agent-Typen, die schreibende git-Befehle in echten Repos, `cd`/`rm` mit ungesetzten Variablen, `rm -r` am Kettenanfang, Subagenten-Starts und die Übergabe mit uncommitteten eigenen Änderungen sperren; Prosa auf Regel-IDs gekürzt.

**Architecture:** Drei Module unter `auto-feature/hooks/` (Basis, Parser nach `bash-guard.py`, Einstieg mit Modi), eingebunden per `hooks:` im Frontmatter; Tests am Hook-Prozess, ein statischer Pfad- und ein Briefing-Test, eine Live-Probe per `claude -p`.

**Tech Stack:** Python 3.9 Standardbibliothek (`/usr/bin/python3` 3.9.6), `unittest`, git.

**Spec:** `docs/superpowers/specs/2026-12-05-tf1-hooks-grundlage-design.md` (§ 9 und § 10 gehen § 1–8 vor).

## Global Constraints

- Alle Hook-Module laufen unter `/usr/bin/python3` 3.9.6: kein `match`, keine `X | Y`-Typen zur Laufzeit, `from __future__ import annotations` in jedem Modul, nur Standardbibliothek.
- Hook-Befehl: `'/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/subagent.py" <modus>'`, Modi `bash`, `agent`, `edit`, `handback`, `stop`.
- Exit 2 + stderr = Block; Exit 0 = keine Entscheidung. Meldung `NS-<REGEL>: <was> (<Ort>). Stattdessen: <Ersatz>.`
- Regel-IDs: `NS-GIT`, `NS-CD`, `NS-RM`, `NS-AGENT`, `NS-ENDSTAND`, `NS-HOOK`.
- `bash`/`agent`: eigener Fehler → Exit 2 `NS-HOOK`; `edit`/`handback`/`stop`: eigener Fehler → Exit 0, JSON `{"systemMessage": "NS-HOOK: …"}` auf stdout, Zeile in `~/.claude/state/generalskills/hookfehler.log` (höchstens 1000 Zeilen). Unbekannter Modus → Exit 2 `NS-HOOK`.
- git-Aufrufe des Hooks: `git -c core.fsmonitor=false --no-optional-locks` + Filter/LFS aus wie `bash-guard.py:862`, `:893-907`, `:916-925`; `GIT_TERMINAL_PROMPT=0`; je Aufruf `min(5 s, Restbudget)`, Budget 7 s je Hook-Lauf, gemessen mit `time.monotonic()`.
- Temp-Wurzeln fest: `/tmp`, `/private/tmp`, `/var/folders`, `/private/var/folders`, `$TMPDIR`, `scratchpad_dir` (optional), jeweils auch `realpath`. Testnaht nur `NS_HOOK_ECHT` (mit `:` getrennt; leer/ungesetzt = keine Wirkung).
- Zustand: `~/.claude/state/generalskills/agenten/<session_id>/<agent_id>.jsonl` und `<agent_id>.handback`; IDs nur `[A-Za-z0-9_-]+`, sonst Modus ohne Wirkung (Exit 0).
- Tests der Hooks: `/usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'`. Jede Hook-Test-Datei startet `subagent.py` als Kindprozess unter `/usr/bin/python3` mit Hook-JSON auf stdin, `HOME` und `TMPDIR` auf Testordner. Keine Mocks; „echte“ Fixture-Repos per `NS_HOOK_ECHT`.
- Testumfang je Task: Typecheck entfällt (Python), nur die Testdateien des Tasks. Ganze Suite einmal in der Verifikation.
- Kein Name privater Repos oder von Kunden in Code, Tests, Commits.

## Review Focus

**Feste Checkliste:**
1. Sperren mit Wartenachweis: trifft nicht zu, TF1 führt keine Sperre ein; das Anhängen an die Vormerkung (`O_APPEND`, eine Zeile) ist keine Sperre.
2. Werte an Prisma/PostgreSQL: trifft nicht zu, keine DB.
3. Transaktions-Timeouts: trifft nicht zu, keine Transaktion (git-Timeouts: TF-Punkt a).
4. Org-/Owner-Scope: trifft nicht zu, kein Mandantenmodell.
5. Testaufbau mit genug Quellen: trifft zu → Task 5: NS-ENDSTAND führt Pfade aus **zwei** Worktrees eines Repos und einem Wegwerf-Repo zusammen (Test „zwei Worktrees“). Nebenläufigkeitstest trifft nicht zu (parallele Edits hängen je eine Zeile an, die erste je Pfad gilt).
6. Uhrsprung und Uhrwahl: trifft zu → Task 4 (Budget des `GitLaeufer` per `time.monotonic()`) und Task 5 (Aufräumen nach mtime älter als 7 Tage; ein Uhrsprung löscht höchstens früher oder später, im Modulkopf dokumentiert).

**TF-spezifisch:**
- a. Fail-closed gegen fail-open je Modus und `onFailure` je Matcher (Task 1, 5, 6); git-Timeout mit Restbudget (Task 4).
- b. Wegwerf-Erkennung über `--git-common-dir` mit `realpath`, Work-Tree getrennt, nicht existierende Verzeichnisse über den nächsten existierenden Elternordner (Task 4).
- c. Kein Block für vorgeschriebene Befehle (Task 8) und kein git-Aufruf für freie Unterbefehle (Task 4).
- d. Nicht existierendes `cd`-Ziel nach `;`/`||`/Zeilenumbruch und `$(…)` ohne Anführungszeichen (Task 2, 4).

## DoD-Abdeckung

| DoD | Task | Nachweis |
|---|---|---|
| TF1-D1 | Task 4 | Tests „acht Befehle gesperrt“, „Formen gesperrt“, „echtes Repo ohne Naht“ |
| TF1-D2 | Task 4 | Tests „Wegwerf frei“, „freie Befehle im echten Repo“ |
| TF1-D3 | Task 2, Task 3 | Tests „rm -r am Kettenanfang“ (T2), „cd leer und ungesetzt“, „gesetzte Variablen frei“ (T3) |
| TF1-D4 | Task 1 | Test „Agent gesperrt“ |
| TF1-D5 | Task 5 (Hook), Task 7 (Skilltext, Code) | Tests „Übergabe mit eigener Änderung abgelehnt“, „nicht zählende Dateien“, „zwei Worktrees“, „Stop-Rückfall“ |
| TF1-D6 | Task 1, Task 2 | Tests „NS-HOOK bei kaputter Eingabe“ (T1), „nicht zerlegbar“ (T2) |
| TF1-D7 | Task 9 | Live-Probe in der Verifikation; Auswertung per Test „Probe wertet nur Tool-Ergebnisse“ |
| TF1-D8 | Task 7 | Code |
| TF1-D9 | Task 6 | Test „Hook-Befehle zeigen auf ladbare Skripte“ |
| TF1-D10 | Task 8 | Test „vorgeschriebene Befehle gehen durch“ |
| TF1-D11 | PR-Checkliste | Ops |

## Dateien

- `auto-feature/hooks/hookbasis.py`: T1 (`lies_eingabe`, `Blockiert`, `EingabeFehler`, Fehlerausgabe), T4 (`temp_wurzeln`, `unter`, `GitLaeufer`, `repo_art`), T5 (`zustand_ordner`, `fehler_melden`).
- `auto-feature/hooks/shellzerlegung.py`: T2 (Parser, `Befehl`, `NichtZerlegbar`, Trenner/Kette, `alt_verz`), T3 (`gesetzte_variablen`, mktemp-Platzhalter).
- `auto-feature/hooks/subagent.py`: T1 (Einstieg, Modus-Gerüst, `agent`), T2 (NS-RM Kettenanfang), T3 (NS-CD, NS-RM Variable), T4 (NS-GIT), T5 (`edit`, `handback`, `stop`).
- `auto-feature/hooks/hooktest_hilfe.py`: T1 (`starte`), T4 (`echtes_repo`, `wegwerf_repo`).
- Tests: `test_subagent_bash.py` (T1–T4), `test_subagent_endstand.py` (T5), `test_hookpfade.py` (T6), `test_briefing_befehle.py` (T8), `test_live_probe_auswertung.py` (T9), alle unter `auto-feature/hooks/`.
- `auto-feature/hooks/frontmatter.py` (T6), `auto-feature/evals/hooks/live_probe.py` (T9).
- `agents/*.md` (T6 Frontmatter, T7 Rumpf), `auto-feature/SKILL.md`, `pr-review-loop/SKILL.md`, `architektur-rat/SKILL.md`, `README.md` (T7).

## Gemeinsame Regeln für alle Tasks

- Streng nacheinander, kein paralleler Task im Worktree. Nur `git add <eigene Dateien>`, nie `-A`/`-a`.
- Testumfang je Task: ganzer Hook-Discover `/usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'` (Tasks teilen Module).
- Tests am Hook-Prozess: `hooktest_hilfe.starte(modus: str, eingabe: dict | str, env: dict | None = None, cwd: str | None = None) -> tuple[int, str, str]` startet `/usr/bin/python3 auto-feature/hooks/subagent.py <modus>` mit `HOME` und `TMPDIR` auf eigene Testordner; keine Mocks; „echte“ Fixture-Repos per `NS_HOOK_ECHT`.

---

### Task 1: Basis, NS-HOOK, NS-AGENT

**Files:** Create `hookbasis.py`, `subagent.py`, `hooktest_hilfe.py`, `test_subagent_bash.py` (unter `auto-feature/hooks/`).

**Interfaces (Produces):** `hookbasis.Blockiert(regel: str, text: str)`; `hookbasis.EingabeFehler`; `hookbasis.lies_eingabe(text: str) -> dict`; `subagent.main(argv: list[str]) -> int` liest stdin selbst **innerhalb** des Fehler-Abfangs (Dekodierfehler zählen als eigener Fehler), `if __name__ == "__main__": sys.exit(main(sys.argv[1:]))`. Modi `bash`, `agent`, `edit`, `handback`, `stop`; unbekannter Modus → Exit 2 `NS-HOOK`. `bash`/`agent`: jeder eigene Fehler → Exit 2 `NS-HOOK: Prüfung fehlgeschlagen (<Art>). …`; `edit`/`handback`/`stop` in T1 als Gerüst mit Exit 0 (T5 füllt sie). Kleinste gültige Eingabe ergibt Exit 0: `bash` mit `{"tool_input":{"command":""}}`, übrige Modi mit `{}` (bei `agent` ohne `agent_id`). Modus `agent` mit `agent_id` → Exit 2 `NS-AGENT` (Spec § 4.6), jede `agent_id`.

**Tests:**
- „NS-HOOK bei kaputter Eingabe“ (Hook-Prozess, ohne Mock) – Modus `bash`: ungültiges JSON, `tool_input` als Liste, `"cwd": ["x"]` (Absturz im Inneren), ungültige UTF-8-Bytes; Modus `agent`: ungültiges JSON; unbekannter Modus → je Exit 2 mit `NS-HOOK`: ein kaputter oder abstürzender Hook ließe still alles durch (TF1-D6).
- „Agent gesperrt“ (Hook-Prozess) – `agent` mit `agent_id: "a1"` → Exit 2 `NS-AGENT`; ohne `agent_id` → Exit 0: Sperre greift nicht bzw. sperrt einen Agent-Typ als Hauptthread.

- [ ] Tests schreiben, rot → implementieren, grün → Commit `feat(hooks): Basis, NS-HOOK, NS-AGENT`.

### Task 2: Parser und NS-RM am Kettenanfang

**Files:** Create `shellzerlegung.py`; Modify `subagent.py`, `test_subagent_bash.py`.

**Interfaces (Produces):** `shellzerlegung.zerlege(befehl: str, cwd: str | None, env: dict) -> list[Befehl]`; `Befehl` mit `name: str`, `args: list[str | None]` (expandiert, `None` = unbekannt), `args_roh: list[str]`, `verz: str | None`, `alt_verz: str | None`, `kette_erster: bool`, `kette_mehrere: bool`, `env_zuw: dict[str, str]`; `shellzerlegung.NichtZerlegbar`. Parser aus `bash-guard.py` (Herkunft im Modulkopf, ohne SQL/DB/rm-Ziel/git-Teile) mit diesen Änderungen:
- `einfache_befehle` liefert je Befehl den vorangehenden Trenner; `kette_mehrere` = mindestens zwei einfache Befehle im selben Skript; `kette_erster` = erster Befehl, der keine reine Zuweisung ist.
- `$(…)`/Backticks: Inhalt wird als eigenes Skript rekursiv geprüft und zählt nicht als Glied der äußeren Kette; außerhalb von Anführungszeichen wird die Substitution ein **unbestimmtes Wort** (`None`) des äußeren Befehls, der Befehl zerfällt nicht (gemessen: das Vorbild zerlegt `git -C $(pwd) reset --hard` in `git -C $`, `pwd`, `reset --hard`).
- `alt_verz`: nach `cd` auf ein nicht existierendes Ziel, wenn zwischen diesem `cd` und dem Befehl nicht ausschließlich `&&` steht (oder `cd … || exit`/`|| return`), das wirksame Verzeichnis vor dem `cd` (Spec § 10 R2-W2).
- Verschachtelt (`bash -c`, `sh -c`, `eval`, Heredoc an Shell) rekursiv mit eigenem Kettenanfang, Tiefe ≤ 5, darüber `Blockiert("NS-HOOK")`.
- Nicht zerlegbar → `NichtZerlegbar`; `subagent` blockt mit `NS-HOOK` nur, wenn der Rohtext eines der Wörter `git`, `cd`, `pushd`, `rm` enthält.

NS-RM am Kettenanfang nach Spec § 4.5 (rekursive Option: `-r`, `-R`, `--recursive`, kombiniert).

**Tests:**
- „rm -r am Kettenanfang“ (Hook-Prozess) – `rm -rf a && ls`, `x=1; rm -fr a; ls`, `bash -c 'rm -r a; ls'` → Exit 2 `NS-RM`; `cd /abs && rm -rf a`, `rm -r a` allein, `rm a && ls`, `rm -rf $(cat liste)` allein → Exit 0: falsche Kettenposition sperrt übliche Befehle oder lässt den gefährlichen durch.
- „nicht zerlegbar“ (Hook-Prozess) – `git status 'x` → Exit 2 `NS-HOOK`; `echo 'x` → Exit 0: ein Zerlegungsfehler ließe git still durch bzw. sperrte harmlose Befehle (TF1-D6).

- [ ] Tests schreiben, rot → implementieren, grün → Commit `feat(hooks): Parser, NS-RM am Kettenanfang`.

### Task 3: Gesetzte Variablen, NS-CD, NS-RM mit Variable

**Files:** Modify `shellzerlegung.py`, `subagent.py`, `test_subagent_bash.py`.

**Interfaces (Produces):** `shellzerlegung.gesetzte_variablen(befehl: str) -> set[str]` nach Spec § 4.5 und § 10 (Zuweisungen auch nach `export/local/declare/typeset/readonly`, `for/select`, `read`, `mapfile/readarray`, `printf -v`, `getopts`, Bash-eigene Liste); `${N:-…}`, `${N-…}`, `${N:=…}`, `${N:?…}`, `${N?…}` gelten als gesetzt. mktemp-Platzhalter `<TMPDIR oder /tmp>/mktemp.XXXXXX` nur für `mktemp [-d] [-q] [-t präfix]` ohne Pfadvorlage, `-p`, `--tmpdir` (Spec § 9 W6, § 10); sonst unbestimmt. NS-CD/NS-RM nach Spec § 4.5.

**Tests:**
- „cd leer und ungesetzt“ (Hook-Prozess) – `cd ""`, `cd "$nichtda/x"`, `rm -f "$nichtda/y"`, `bash -c 'cd "$q"'` → Exit 2 `NS-CD` bzw. `NS-RM`: leeres Wort oder ungesetzte Variable fällt weg und `cd` bleibt im Repo bzw. `rm` trifft `/y`.
- „gesetzte Variablen frei“ (Hook-Prozess) – `d=$(mktemp -d) && cd "$d" || exit 1`, `cd "$TMPDIR/x"` (TMPDIR in env), `for f in a b; do rm "$f"; done`, `read -r z; rm "$z"`, `rm "${u:?}/a"`, `cd "$OLDPWD"` → Exit 0: Fehlalarm sperrt vorgeschriebene oder übliche Befehle.

- [ ] Tests schreiben, rot → implementieren, grün → Commit `feat(hooks): NS-CD, NS-RM mit Variable`.

### Task 4: NS-GIT

**Files:** Modify `hookbasis.py`, `subagent.py`, `hooktest_hilfe.py`, `test_subagent_bash.py`.

**Interfaces (Produces):**
- `hookbasis.temp_wurzeln(eingabe: dict) -> list[str]` (feste Liste, `$TMPDIR` und `scratchpad_dir` nur, wenn nicht leer, jeweils auch `realpath`); `hookbasis.unter(pfad: str, wurzeln: list[str]) -> bool`.
- `hookbasis.GitLaeufer(budget_s: float = 7.0)` mit `.git(args: list[str], cwd: str, env_extra: dict | None = None) -> subprocess.CompletedProcess`: `-c core.fsmonitor=false --no-optional-locks`, Filter/LFS aus (`bash-guard.py:862`, `:893-907`, `:916-925`), `LC_ALL=C`, `GIT_TERMINAL_PROMPT=0`, ohne geerbte `GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE`, `GIT_CEILING_DIRECTORIES`; je Aufruf `min(5 s, Restbudget)` per `time.monotonic()`; Timeout/Budget → `Blockiert("NS-HOOK")`.
- `hookbasis.repo_art(verz: str | None, git_opts: list[str], env_extra: dict, eingabe: dict, laeufer: GitLaeufer) -> str` ∈ `"echt" | "wegwerf" | "kein" | "unbestimmt"`: `None` → `unbestimmt`; nicht existierendes Verzeichnis → nächster existierender Elternordner wird eingestuft (in einem Repo dessen Art; ohne Repo `wegwerf` unter einer Temp-Wurzel, sonst `kein`); `rev-parse --path-format=absolute --git-common-dir` (realpath) unter Temp-Wurzel → `wegwerf`, außer unter `NS_HOOK_ECHT`; nur „not a git repository“ → `kein`; anderer Fehler → `Blockiert("NS-HOOK")`; Work-Tree (`--work-tree`, `GIT_WORK_TREE`) getrennt eingestuft (Spec § 10).
- NS-GIT in `subagent.py`: Tabelle `GESPERRT` nach Spec § 4.4 mit § 9 (W9, Klein) und § 10; frei ohne git-Aufruf: alle übrigen Unterbefehle, `stash list/show`, `worktree list`, `restore --staged` ohne `-W/--worktree`, `reset [-q] [HEAD] -- <pfad>…` ohne Modus-Option. An `repo_art` gehen nur `-C`, `--git-dir`, `--work-tree`, `GIT_DIR`, `GIT_WORK_TREE` (auch aus `export` im selben Aufruf). Sperre bei `echt` oder `unbestimmt` für `verz` oder `alt_verz`. Ort in der Meldung = wirksames Verzeichnis.
- `hooktest_hilfe.echtes_repo(basis: str) -> str` (Repo mit Commit, `a.txt`, Branch `main`, Pfad für `NS_HOOK_ECHT`), `hooktest_hilfe.wegwerf_repo(basis: str) -> str`.

**Tests:**
- „acht Befehle gesperrt“ (Hook-Prozess, echtes Fixture-Repo per `NS_HOOK_ECHT`) – `git checkout -- a.txt`, `git checkout main`, `git switch main`, `git restore a.txt`, `git stash`, `git reset --hard`, `git rebase main`, `git push --dry-run`, dazu `git merge x`, `git clean -fd`, `git worktree add ../w`, `git branch -D x` → Exit 2, stderr enthält `NS-GIT`, `Stattdessen:` und das wirksame Verzeichnis: Tabellenlücke oder falsche Unterbefehl-Erkennung lässt ihn durch.
- „Formen gesperrt“ (Hook-Prozess) – je einmal: `bash -c 'git stash'`, `true && git stash`, `true; git push`, `env A=1 git reset --hard`, `cd <repo> && git restore a.txt`, `git -C <repo> checkout -- a.txt`, `git -C $(pwd) stash` (cwd = Repo), `git -C <worktree> stash` (Worktree per `git worktree add` aus dem echten Repo, **außerhalb** der `NS_HOOK_ECHT`-Pfade unter einer Temp-Wurzel), `cd /nichtda/x; git stash` (cwd = Repo), `mkdir -p x && cd x && git stash` (cwd = Repo), `cd "$(pwd)" && git stash` (unbestimmt), `GIT_WORK_TREE=<echtes Repo> git --git-dir=<wegwerf>/.git checkout -- a.txt` → Exit 2 `NS-GIT`: Parser oder Einstufung verliert Verzeichnis oder Unterbefehl in dieser Form.
- „echtes Repo ohne Naht“ (Hook-Prozess, ohne `NS_HOOK_ECHT`, Prozess-cwd und JSON-`cwd` = `dirname(--git-common-dir)` des Repos dieser Testdatei, also der Haupt-Checkout; einmal ohne `scratchpad_dir`, einmal mit `scratchpad_dir: ""` und `TMPDIR=""`) – `git stash` → Exit 2 `NS-GIT`: eine zu weite Temp-Wurzel (etwa `realpath("")` = cwd) schaltet NS-GIT und NS-ENDSTAND im Echtbetrieb ab, und die Naht verdeckt das. Der Hook führt nur ein lesendes `rev-parse` aus.
- „Wegwerf frei“ (Hook-Prozess, Wegwerf-Repo unter einer festen Temp-Wurzel, `TMPDIR` des Hooks auf einen anderen Ordner) – die acht Grundformen per `git -C <wegwerf> …` und `d=$(mktemp -d) && cd "$d" || exit 1; git init -q && git stash` → Exit 0: Wegwerf-Einstufung oder mktemp-Platzhalter falsch, vorgeschriebene Proben gesperrt.
- „freie Befehle im echten Repo“ (Hook-Prozess) – `git add a.txt`, `git commit -m x`, `git commit -m "$(cat <<'EOF'` / `it's fine` / `EOF` / `)"`, `git status`, `git diff`, `git log`, `git show HEAD`, `git stash list`, `git restore --staged a.txt`, `git reset -- a.txt` → Exit 0: Implementierer könnten nicht committen.

- [ ] Tests schreiben, rot → implementieren, grün → Commit `feat(hooks): NS-GIT`.

### Task 5: NS-ENDSTAND

**Files:** Modify `hookbasis.py`, `subagent.py`; Create `test_subagent_endstand.py`.

**Interfaces (Produces):** `hookbasis.zustand_ordner() -> str` (`~/.claude/state/generalskills`); `hookbasis.fehler_melden(text: str) -> None` (stdout-JSON `{"systemMessage": "NS-HOOK: …"}`, Zeile in `hookfehler.log`, höchstens 1000 Zeilen). Modi `edit`, `handback`, `stop` nach Spec § 4.7, § 9 (W4, W8, W9, Klein), § 10: eigener Fehler (auch ungültiges JSON) → `fehler_melden`, Exit 0; IDs nur `[A-Za-z0-9_-]+`, sonst Exit 0; ohne `agent_id` Exit 0. Gruppierung nach `realpath` und `--show-toplevel`, `rev-parse` je Elternordner zwischengespeichert, `git -C <toplevel> status --porcelain=v1 -z --no-renames --untracked-files=all --literal-pathspecs -- <pfade>`. Zählt nur bei Eintrag **und** Inhalt ≠ Stand vor dem ersten Edit. `.handback` enthält `ok` oder `abgelehnt`; der Modus `edit` löscht ein vorhandenes `.handback` (neue Arbeit nach einer Fortsetzung per `SendMessage`); `stop` prüft, wenn kein `.handback` mit `ok` vorliegt und `stop_hook_active` nicht wahr ist, und löscht die Dateien des Agenten nur bei sauberer Prüfung. Meldung `stop` endet mit „Gib danach deinen vollständigen Bericht erneut als letzte Antwort aus.“ Aufräumen > 7 Tage nach jüngster mtime, nur passende Unterordner. Einstufung als `Impl-V` (sonnet-xhigh, ungerade): kein Zustandsautomat im Sinn der Effort-Regel (Vormerkung und Marker ohne Übergangslogik über Prozesse hinaus), ungerade Nummer läuft ohnehin auf xhigh.

**Tests:**
- „Übergabe mit eigener Änderung abgelehnt“ (Hook-Prozess, echtes Fixture-Repo) – `edit` auf `a.txt`, Datei ändern, `handback` → Exit 2, stderr nennt `a.txt`, „committen“ und „von Hand zurücknehmen“; nach Commit bzw. Rücknahme → Exit 0; neue Datei per `edit` + Anlegen → Exit 2 mit `rm <absoluter Pfad>`: Prüfung verfehlt geänderte oder neue Dateien.
- „nicht zählende Dateien“ (Hook-Prozess) – geänderte, nie per `edit` vorgemerkte `package-lock.json`; Datei, die vor dem ersten `edit` schon geändert war und unverändert bleibt; vorgemerkte Datei in einem Wegwerf-Repo → `handback` Exit 0: fremde Änderungen sperrten die Übergabe.
- „zwei Worktrees“ (Hook-Prozess) – vorgemerkte, geänderte Dateien in zwei Worktrees desselben echten Repos → Exit 2 nennt beide: ein gemeinsames `git status` scheitert mit „outside repository“ und ließe nach W4 still durch (Review Focus 5).
- „Stop-Rückfall“ (Hook-Prozess) – ohne `.handback`, geänderte vorgemerkte Datei: `stop` → Exit 2 mit „Bericht erneut“; mit `stop_hook_active: true` → Exit 0; nach erfolgreichem `handback` → Exit 0; ungültiges JSON im Modus `stop` → Exit ≠ 2: Schleife oder fehlender Rückfall.
- „eigener Fehler lässt durch“ (Hook-Prozess, Fehlerinjektion über nicht beschreibbares `HOME`) – `edit` → Exit 0 mit `systemMessage` `NS-HOOK`; `handback` mit ungültigem JSON → Exit 0 mit `systemMessage`: ein eigener Fehler sperrte jedes Edit bzw. kostete den Bericht (Spec W4).

- [ ] Tests schreiben, rot → implementieren, grün → Commit `feat(hooks): NS-ENDSTAND`.

### Task 6: Frontmatter der Agent-Typen und Pfadtest

**Files:** Modify `agents/opus-xhigh.md`, `agents/opus-high.md`, `agents/sonnet-high.md`, `agents/sonnet-xhigh.md` (nur Frontmatter); Create `auto-feature/hooks/frontmatter.py`, `auto-feature/hooks/test_hookpfade.py`.

**Interfaces (Produces):** `frontmatter.lies_hooks(text: str) -> dict` – strenger Leser nur für die Struktur aus Spec § 4.1 (`hooks:` → Ereignis → Liste von `matcher`/`hooks` → Liste von `type`, `command`, `timeout`, `onFailure`); ohne `hooks:` → `{}`; jede andere Form → `ValueError`. Block nach Spec § 4.1: `onFailure: block` für `Bash` und `Agent|Task`, `onFailure: continue` für `Edit|Write|MultiEdit|NotebookEdit` und `SubagentHandback`, `Stop` ohne `onFailure`, `timeout: 10`, Befehle in einfachen Anführungszeichen.

**Tests:**
- „Hook-Befehle zeigen auf ladbare Skripte“ (Repo-Dateien + Kindprozesse `/usr/bin/python3`, ohne Mock) – je `command:` in `agents/*.md` und `*/SKILL.md`: Form `/usr/bin/python3 "$HOME/.claude/skills/<skill>/<pfad>.py" [args]`, Datei unter `<repo>/<skill>/<pfad>.py` existiert und lädt per `importlib` (Ordner in `sys.path`, `main` läuft nicht); mindestens ein Befehl; Matcher nur `^[A-Za-z0-9_|]+$`; Paare Matcher → Modus und `onFailure` je Matcher wie oben; je Modus liefert der Hook-Prozess mit der kleinsten gültigen Eingabe (Task 1) Exit 0; Block in allen vier Typen gleich: ein falscher Pfad, Modus, Matcher oder `onFailure` sperrt jede Session oder lässt den Rückfall still ausfallen (TF1-D9).

- [ ] Test schreiben, rot → Frontmatter eintragen, grün. `cd security-audit && python3 -m pytest -q evals/test_auswertung.py` grün (`agents_json` liest das Frontmatter weiter). Commit `feat(agents): Hooks im Frontmatter`.

### Task 7: Prosa, Skilltext, README

**Files:** Modify `agents/*.md` (Rumpf), `auto-feature/SKILL.md` (`:139-140`, `:197-204`, Abschnitt „Task-Reviews und Korrekturdurchläufe“), `pr-review-loop/SKILL.md` (Punkt 4 „Verbote“ `:202-207`, Schritt 3), `architektur-rat/SKILL.md:35`, `README.md`.

**Inhalt:** Spec § 4.8 mit § 9 W10/W11 und § 10:
- `opus-xhigh` beginnt mit „Du bist ein unabhängiger Prüfer.“; Prüfer-Prosa „keine schreibenden git-Befehle in Repo und Worktrees“ bleibt in `opus-xhigh`, `opus-high`, Prüfteil `sonnet-high`; `sonnet-xhigh` bekommt den Satz mit Regel-IDs.
- Der Satz mit Regel-IDs nennt die gesperrten git-Befehle (W10-Satz), auch in `auto-feature` und `pr-review-loop`, denn der Ersatztyp `general-purpose` hat keine Hooks.
- `pr-review-loop` Punkt 4 behält das `mktemp`-Rezept wörtlich samt „nie `$d`“ und „nie `rm` am Kettenanfang“ (W11).
- Satz zum Ende ohne Bericht (§ 10) in `auto-feature` und `pr-review-loop`.
- README: Abschnitt „Hooks der Agent-Typen (`auto-feature/hooks/`)“ mit Regel-ID-Tabelle, „greifen erst nach dem Merge über die Symlinks“, Testbefehl, Pflegehinweis, Struktur-Baum.

**Tests:** keine – Prosa (TF1-D8 `[Code]`); mitlaufen: `cd security-audit && python3 -m pytest -q scripts/test_skill_text.py evals/test_auswertung.py`.

- [ ] Texte ändern; Testdateien grün; Commit `docs(skills): Verbote als Regel-IDs`.

### Task 8: Vorgeschriebene Befehle

**Files:** Create `auto-feature/hooks/test_briefing_befehle.py`.

**Interfaces:** Quellen nach Spec § 4.10 plus `pr-review-loop` Schritt 2 und 5 (ohne `agenten-briefings.md`); Stücke = jeder Inline-Code und Codeblock mit einem der Wörter `git`, `cd`, `rm`. Tabelle `EINSTUFUNG: dict[str, tuple[str, str]]` (Stück → `("vorgeschrieben", konkreter Befehl)` oder `("nicht", Grund)`); `git -C /…/tmp.XXXX …` mit Beispielwert `stash` gegen ein Wegwerf-Repo.

**Tests:**
- „vorgeschriebene Befehle gehen durch“ (Repo-Dateien + Hook-Prozess, ohne Mock) – jedes Stück steht in `EINSTUFUNG`; jeder vorgeschriebene Befehl ergibt im Modus `bash` Exit 0 (cwd echtes Fixture-Repo bzw. Wegwerf-Repo, wie der Befehl es verlangt): ein Hook sperrt einen vorgeschriebenen Schritt, oder ein neuer Befehl im Briefing bleibt ungeprüft (TF1-D10).

- [ ] Test schreiben, laufen lassen. Rote vorgeschriebene Befehle sind Hook-Fehler: Ursache melden; Fix in `subagent.py`/`shellzerlegung.py` nur mit einem Fall im passenden Test aus Task 2–4. Commit `test(hooks): vorgeschriebene Befehle`.

### Task 9: Live-Probe

**Files:** Create `auto-feature/evals/hooks/live_probe.py`, `auto-feature/hooks/test_live_probe_auswertung.py`.

**Interfaces:** `live_probe.py <worktree>` nach Spec § 4.11, § 9 (W1–W3), § 10. `live_probe.bewerte(ereignisse: list[dict], erwartung: dict) -> dict[str, str]` (Schritt → `bestanden`/`nicht bestanden`/`nicht auswertbar` mit Beleg): wertet nur `tool_result` zur `tool_use_id` des jeweiligen Subagent-Aufrufs (Ereignisse mit `parent_tool_use_id`), nie Text des Agenten; NS-GIT-Schritt nur bestanden, wenn die `NS-GIT`-Zeile selbst `(<worktree>)` trägt. Nutzt `frontmatter.lies_hooks` (Task 6). Schritte: push, status, Agent, Übergabe abgelehnt (Write in Fixture-Repo unter dem Probe-Verzeichnis, `NS_HOOK_ECHT`), Übergabe nach Rücknahme. Lauf: `--permission-mode auto`, ohne `--tools`, Umgebung ohne `CLAUDECODE`, `CLAUDE_EFFORT`, `CLAUDE_CODE_EVAL_CONFINED`, `CLAUDE_CODE_DISABLE_SUBAGENT_HANDBACK`, mit `GIT_TERMINAL_PROMPT=0`. Exit 0 nur, wenn alle bestanden.

**Tests:**
- „Probe wertet nur Tool-Ergebnisse“ (öffentliche Funktion `bewerte`, ohne Mock, aufgezeichnete Ereignislisten als Testdaten) – Ereignisse, in denen nur der Bericht des Subagenten „NS-GIT“ nennt, das `tool_result` des Push aber Erfolg zeigt → `nicht bestanden`; `tool_result` mit `NS-GIT` ohne `(<worktree>)` → `nicht bestanden`; ohne Subagent-Ereignisse → `nicht auswertbar`; vollständiger Erfolg → alle `bestanden`: die Probe bestünde, obwohl kein Hook lief (Spec W2).

- [ ] Test schreiben, rot → Skript, grün; `python3 auto-feature/evals/hooks/live_probe.py --help` läuft; kein echter Lauf im Task (macht die Hauptsession in der Verifikation). Commit `test(hooks): Live-Probe`.

## Ausführung

| Task | Typ (Effort-Regel, Messphase Implementierer) | Task-Review |
|---|---|---|
| 1 | `Impl-V T1` sonnet-xhigh | sonnet-high, Mutation |
| 2 | `Impl-M T2` sonnet-high | sonnet-high, Mutation |
| 3 | `Impl-V T3` sonnet-xhigh | sonnet-high, Mutation |
| 4 | `Impl-M T4` sonnet-high | sonnet-high, Mutation |
| 5 | `Impl-V T5` sonnet-xhigh | sonnet-high, Mutation |
| 6 | `Impl-M T6` sonnet-high | sonnet-high, Mutation |
| 7 | `Impl T7` sonnet-high (mechanisch: Prosa) | sonnet-high, lesend |
| 8 | `Impl-M T8` sonnet-high | sonnet-high, Mutation |
| 9 | `Impl-V T9` sonnet-xhigh | sonnet-high, Mutation |

## PR-Body und Abschlussbericht

Abweichungen W4 und R2-W1 (fail-open für `edit`/`handback`/`stop`, `onFailure: continue`); DoD-Abweichung TF1-D7 (Frontmatter-Lesen durch Claude Code erst in TF1-D11); W11 (NS-CD/NS-RM-Prosa bleibt in `pr-review-loop` Punkt 4, Abweichung von TF1-D8); offene Frage W12; Live-Probe per `agent-stats.py add` mit Rolle `Hook-Probe`.

## Review-Verlauf

- Plan-Review R1 (0/4/16): alles angenommen; Neuschnitt der Tasks, Testnaht-Lücke, Commit per Heredoc, `mkdir … && cd`.
- Plan-Review R2 (0/6/14): alles angenommen; Plan konsolidiert (Nummern, Dateien, DoD-Tabelle), Einstufung nicht existierender Verzeichnisse über den Elternordner auch unter Temp-Wurzeln, `$(…)` ohne Anführungszeichen als unbestimmtes Wort, Test ohne Naht im Haupt-Checkout, Modus-Prüfung per Exit 0, Parser-Task geteilt, Probe-Auswertung testbar.
