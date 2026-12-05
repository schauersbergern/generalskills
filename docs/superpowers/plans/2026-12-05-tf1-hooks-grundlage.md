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
1. Sperren mit Wartenachweis: trifft nicht zu, TF1 führt keine Sperre ein; das Anhängen an die Vormerkung (`O_APPEND`, eine Zeile) ist keine Sperre und am Code lesbar.
2. Werte an Prisma/PostgreSQL: trifft nicht zu, keine DB.
3. Transaktions-Timeouts: trifft nicht zu, keine Transaktion. (Analog, kein Review-Focus-Punkt: git-Timeouts siehe Punkt 6/TF-Punkt c.)
4. Org-/Owner-Scope: trifft nicht zu, kein Mandantenmodell.
5. Testaufbau mit genug Quellen: trifft zu → Task 3: NS-ENDSTAND führt Pfade aus **zwei** Worktrees eines Repos und aus einem Wegwerf-Repo zusammen (Test „zwei Worktrees“). Nebenläufigkeitstest: trifft nicht zu (kein Wettlauf mit Schaden: parallele Edits hängen je eine Zeile an, die erste je Pfad gilt).
6. Uhrsprung und Uhrwahl: trifft zu → Task 1 (Budget per `time.monotonic()`, nie Wanduhr) und Task 3 (Aufräumen nach mtime älter als 7 Tage; ein Uhrsprung löscht höchstens früher oder später eine Vormerkung, dokumentiert im Modulkopf).

**TF-spezifisch:**
- a. Fail-closed gegen fail-open je Modus (Global Constraints) und `onFailure` je Matcher (Task 4).
- b. Wegwerf-Erkennung über `--git-common-dir` mit `realpath` (`/var/folders` gegen `/private/var/folders`), Work-Tree getrennt eingestuft (Task 2).
- c. Kein Block für vorgeschriebene Befehle (Task 6) und für freie git-Befehle ohne git-Aufruf (Task 2).
- d. Nicht existierendes `cd`-Ziel nach `;`/`||`/Zeilenumbruch (Task 2).

## DoD-Abdeckung

| DoD | Task | Nachweis |
|---|---|---|
| TF1-D1 | Task 2 | Tests „acht Befehle gesperrt“, „Formen gesperrt“ |
| TF1-D2 | Task 2 | Tests „Wegwerf frei“, „echtes Wegwerf ohne Naht“, „freie Befehle im echten Repo“ |
| TF1-D3 | Task 1 | Tests „cd leer und ungesetzt“, „gesetzte Variablen frei“, „rm -r am Kettenanfang“ |
| TF1-D4 | Task 3 | Test „Agent gesperrt“ |
| TF1-D5 | Task 3 (Hook), Task 5 (Skilltext, Code) | Tests „Übergabe mit eigener Änderung abgelehnt“, „nicht zählende Dateien“, „zwei Worktrees“, „Stop-Rückfall“ |
| TF1-D6 | Task 1 | Test „NS-HOOK bei kaputter Eingabe“ |
| TF1-D7 | Task 7 | Live-Probe in der Verifikation |
| TF1-D8 | Task 5 | Code |
| TF1-D9 | Task 4 | Test „Hook-Befehle zeigen auf ladbare Skripte“ |
| TF1-D10 | Task 6 | Test „vorgeschriebene Befehle gehen durch“ |
| TF1-D11 | PR-Checkliste | Ops |

## Dateien

- Create `auto-feature/hooks/hookbasis.py`: Eingabe, Fehlerausgabe, Temp-Wurzeln, git-Läufer, Repo-Art, Zustandsordner, Fehlerlog.
- Create `auto-feature/hooks/shellzerlegung.py`: Parser (Kopie aus `~/Projects/tools/agentic-guardrails/vorlagen/claude/hooks/bash-guard.py` mit Herkunftsvermerk, ohne SQL/DB/rm-Ziel-Logik).
- Create `auto-feature/hooks/subagent.py`: Einstieg `main(argv) -> int`, Modi.
- Create `auto-feature/hooks/test_subagent_bash.py` (Task 1, 2), `test_subagent_endstand.py` (Task 3), `test_hookpfade.py` (Task 4), `test_briefing_befehle.py` (Task 6), gemeinsame Testhilfe `auto-feature/hooks/hooktest_hilfe.py` (Task 1: `starte(modus, eingabe: dict|str, env: dict) -> (exit, stdout, stderr)`, `echtes_repo(basis) -> str`, `wegwerf_repo() -> str`).
- Create `auto-feature/evals/hooks/live_probe.py` (Task 7).
- Modify `agents/*.md` (Task 4 Frontmatter, Task 5 Rumpf), `auto-feature/SKILL.md`, `pr-review-loop/SKILL.md`, `architektur-rat/SKILL.md`, `README.md` (Task 5).

---

### Task 1: Basis, Parser, NS-CD/NS-RM, NS-HOOK

**Files:** Create `hookbasis.py`, `shellzerlegung.py`, `subagent.py` (Modus `bash` mit NS-CD/NS-RM; übrige Modi als Gerüst, das Exit 0 liefert), `hooktest_hilfe.py`, `test_subagent_bash.py` (alle unter `auto-feature/hooks/`).

**Interfaces (Produces):**
- `hookbasis.Blockiert(regel: str, text: str)`; `hookbasis.lies_eingabe(text: str) -> dict` (wirft `EingabeFehler`); `hookbasis.temp_wurzeln(eingabe: dict) -> list[str]`; `hookbasis.unter(pfad: str, wurzeln: list[str]) -> bool` (mit `realpath`); `hookbasis.GitLaeufer(budget_s=7.0)` mit `.git(args: list[str], cwd: str, env_extra: dict | None = None) -> subprocess.CompletedProcess` (gehärtet, Restbudget; wirft `Blockiert("NS-HOOK", …)` bei Timeout/Budget); `hookbasis.repo_art(verz: str | None, git_opts: list[str], env_extra: dict, eingabe: dict, laeufer: GitLaeufer) -> str` mit Werten `"echt" | "wegwerf" | "kein" | "unbestimmt"` (Regeln Spec § 4.2, § 9 W7, § 10: nur „not a git repository“ = `kein`, anderer Fehler → `Blockiert NS-HOOK`; `NS_HOOK_ECHT` geht vor); `hookbasis.zustand_ordner() -> str`; `hookbasis.fehler_melden(text: str) -> None` (stdout-JSON `systemMessage` + Log ≤ 1000 Zeilen).
- `shellzerlegung.zerlege(befehl: str, cwd: str | None, env: dict) -> list[Befehl]`; `Befehl` mit `name: str`, `args: list[str | None]` (expandiert, `None` = unbekannt), `args_roh: list[str]`, `verz: str | None`, `alt_verz: str | None` (vorheriges Verzeichnis, gesetzt wenn ein `cd` auf ein nicht existierendes Ziel nicht ausschließlich per `&&`/`|| exit`/`|| return` mit diesem Befehl verbunden ist, Spec § 10 R2-W2), `kette_erster: bool`, `kette_mehrere: bool`, `env_zuw: dict[str, str]`; `shellzerlegung.NichtZerlegbar`; `shellzerlegung.gesetzte_variablen(befehl: str) -> set[str]` (Spec § 4.5 und § 10: Zuweisungen inkl. `export/local/declare/typeset/readonly`, `for/select`, `read`, `mapfile/readarray`, `printf -v`, `getopts`, Bash-eigene Liste). mktemp-Platzhalter nach § 9 W6 und § 10.
- `subagent.main(argv: list[str], stdin_text: str) -> int` plus `if __name__ == "__main__"`.

**Tests:**
- „cd leer und ungesetzt“ (Hook-Prozess, ohne Mock) – `cd ""`, `cd "$nichtda/x"`, `rm -f "$nichtda/y"` und `bash -c 'cd "$q"'` → Exit 2 mit `NS-CD` bzw. `NS-RM`: leeres Wort oder ungesetzte Variable fällt beim Zerlegen weg und `cd` bleibt still im Repo bzw. `rm` trifft `/y`.
- „gesetzte Variablen frei“ (Hook-Prozess) – je einmal: `d=$(mktemp -d) && cd "$d" || exit 1`, `cd "$TMPDIR/x"` (TMPDIR in env), `for f in a b; do rm "$f"; done`, `read -r z; rm "$z"`, `rm "${u:?}/a"`, `cd "$OLDPWD"` → Exit 0: Fehlalarm sperrt vorgeschriebene oder übliche Befehle.
- „rm -r am Kettenanfang“ (Hook-Prozess) – `rm -rf a && ls`, `x=1; rm -fr a; ls` → Exit 2 `NS-RM`; `cd /abs && rm -rf a`, `rm -r a` allein, `rm a && ls` → Exit 0: falsche Kettenposition sperrt übliche Befehle oder lässt den gefährlichen durch.
- „NS-HOOK bei kaputter Eingabe“ (Hook-Prozess) – ungültiges JSON, `tool_input` als Liste, unbekannter Modus, nicht zerlegbarer Befehl mit `git` (`git status 'x`) → Exit 2 mit `NS-HOOK`; nicht zerlegbar ohne `git/cd/pushd/rm` (`echo 'x`) → Exit 0: ein kaputter Hook ließe still alles durch (TF1-D6).

- [ ] Step 1: Testhilfe und die vier Tests schreiben; laufen lassen, rot.
- [ ] Step 2: `hookbasis.py`, `shellzerlegung.py` (Parser aus `bash-guard.py` kopieren, Herkunft im Modulkopf, SQL/DB/rm-Ziel-Teile entfernen), `subagent.py` mit NS-CD/NS-RM; grün.
- [ ] Step 3: `/usr/bin/python3 -m unittest auto-feature/hooks/test_subagent_bash.py` grün; Commit `feat(hooks): Basis, Parser, NS-CD, NS-RM, NS-HOOK`.

### Task 2: NS-GIT

**Files:** Modify `auto-feature/hooks/subagent.py` (Regel NS-GIT im Modus `bash`), `auto-feature/hooks/test_subagent_bash.py`.

**Interfaces:** Consumes `zerlege`, `Befehl.verz/alt_verz/env_zuw`, `repo_art`, `GitLaeufer`. Produces Tabelle `GESPERRT` in `subagent.py` (Unterbefehl → Prädikat über Argumente → Ersatztext) nach Spec § 4.4, § 9 W9/Klein, § 10 (Ersatz `checkout <rev> -- <pfad>`). Frei ohne git-Aufruf: jeder Unterbefehl, der nicht gesperrt ist; `stash list/show`, `worktree list`, `restore --staged` ohne `-W/--worktree`, `reset [-q] [HEAD] -- <pfad>…` ohne Modus-Option. An `repo_art` gehen nur `-C`, `--git-dir`, `--work-tree`, `GIT_DIR`, `GIT_WORK_TREE` (auch aus `export` im selben Aufruf); Work-Tree getrennt eingestuft (§ 10). Gesperrt bei `echt` oder `unbestimmt` für `verz` oder `alt_verz`.

**Tests:**
- „acht Befehle gesperrt“ (Hook-Prozess, echtes Fixture-Repo per `NS_HOOK_ECHT`) – `git checkout -- a.txt`, `git checkout main`, `git switch main`, `git restore a.txt`, `git stash`, `git reset --hard`, `git rebase main`, `git push --dry-run`, dazu `git merge x`, `git clean -fd`, `git worktree add ../w`, `git branch -D x` → Exit 2, stderr enthält `NS-GIT`, `Stattdessen:` und den Repo-Pfad: Tabellenlücke oder falsche Unterbefehl-Erkennung lässt ihn durch.
- „Formen gesperrt“ (Hook-Prozess, cwd außerhalb des Repos wo nötig) – je einmal: `bash -c 'git stash'`, `true && git stash`, `true; git push`, `env A=1 git reset --hard`, `cd <repo> && git restore a.txt`, `git -C <repo> checkout -- a.txt`, `git -C <worktree im Temp-Ordner, angelegt per git worktree add aus dem echten Repo> stash`, `cd <fehlt>; git stash` (cwd = echtes Repo), `cd "$(pwd)" && git stash` (unbestimmt), `GIT_WORK_TREE=<echtes Repo> git --git-dir=<wegwerf>/.git checkout -- a.txt` → Exit 2 `NS-GIT`: Parser verliert Verzeichnis oder Unterbefehl in dieser Form.
- „Wegwerf frei“ (Hook-Prozess, Wegwerf-Repo unter Temp-Wurzel, ohne Naht) – die acht Grundformen per `git -C <wegwerf> …` und `d=$(mktemp -d) && cd "$d" || exit 1; git init -q && git stash` → Exit 0: Wegwerf-Erkennung scheitert an `/var/folders` gegen `/private/var/folders` oder am mktemp-Platzhalter und sperrt vorgeschriebene Proben.
- „freie Befehle im echten Repo“ (Hook-Prozess, echtes Fixture-Repo) – `git add a.txt`, `git commit -m x`, `git status`, `git diff`, `git log`, `git show HEAD`, `git stash list`, `git restore --staged a.txt`, `git reset -- a.txt` → Exit 0: Implementierer könnten nicht committen.

- [ ] Step 1: Tests schreiben, rot.
- [ ] Step 2: NS-GIT implementieren, grün; Commit `feat(hooks): NS-GIT`.

### Task 3: NS-AGENT und NS-ENDSTAND

**Files:** Modify `auto-feature/hooks/subagent.py` (Modi `agent`, `edit`, `handback`, `stop`); Create `auto-feature/hooks/test_subagent_endstand.py`.

**Interfaces:** Consumes `repo_art`, `GitLaeufer`, `zustand_ordner`, `fehler_melden`. Verhalten nach Spec § 4.6, § 4.7, § 9 (W4, W8, W9, Klein), § 10 (Gruppierung nach `realpath` und `--show-toplevel`, `--literal-pathspecs`, kein Satz „drei Übergaben“). Meldung im Modus `stop` endet mit „Gib danach deinen vollständigen Bericht erneut als letzte Antwort aus.“ Modulkopf dokumentiert das Aufräumen (> 7 Tage nach jüngster mtime, nur passende Unterordner) und das Uhr-Verhalten.

**Tests:**
- „Agent gesperrt“ (Hook-Prozess) – Modus `agent` mit `agent_id` → Exit 2 `NS-AGENT`; ohne `agent_id` → Exit 0: Sperre greift nicht bzw. sperrt einen Agent-Typ als Hauptthread.
- „Übergabe mit eigener Änderung abgelehnt“ (Hook-Prozess, echtes Fixture-Repo) – `edit` auf `a.txt`, Datei ändern, `handback` → Exit 2, stderr nennt `a.txt`, „committen“ und „von Hand zurücknehmen“; nach Commit bzw. nach Rücknahme → Exit 0; neue Datei per `edit` + Anlegen → Exit 2 mit Hinweis `rm <absoluter Pfad>`: Prüfung verfehlt geänderte oder neue Dateien.
- „nicht zählende Dateien“ (Hook-Prozess) – geänderte, nie per `edit` vorgemerkte `package-lock.json`; Datei, die vor dem ersten `edit` schon geändert war und unverändert bleibt; vorgemerkte Datei in einem Wegwerf-Repo → `handback` Exit 0: fremde Änderungen sperrten die Übergabe.
- „zwei Worktrees“ (Hook-Prozess) – vorgemerkte, geänderte Dateien in zwei Worktrees desselben echten Repos → Exit 2 nennt beide: ein gemeinsames `git status` scheitert mit „outside repository“ und ließe nach W4 still durch (Review Focus 5).
- „Stop-Rückfall“ (Hook-Prozess) – ohne `.handback`, geänderte vorgemerkte Datei: `stop` → Exit 2 mit „Bericht erneut“; mit `stop_hook_active: true` → Exit 0; nach `handback` → Exit 0; ungültiges JSON im Modus `stop` → Exit ≠ 2: Schleife oder fehlender Rückfall.
- „eigener Fehler lässt durch“ (Hook-Prozess, Fehlerinjektion über nicht beschreibbares `HOME`) – `edit` → Exit 0 mit `systemMessage` `NS-HOOK`: ein Fehler sperrte jedes Edit (W4).

- [ ] Step 1: Tests schreiben, rot.
- [ ] Step 2: Modi implementieren, grün; Commit `feat(hooks): NS-AGENT, NS-ENDSTAND`.

### Task 4: Frontmatter der Agent-Typen und Pfadtest

**Files:** Modify `agents/opus-xhigh.md`, `agents/opus-high.md`, `agents/sonnet-high.md`, `agents/sonnet-xhigh.md` (nur Frontmatter); Create `auto-feature/hooks/test_hookpfade.py`.

**Interfaces:** Block nach Spec § 4.1 mit `onFailure: block` für `Bash` und `Agent|Task`, `onFailure: continue` für `Edit|Write|MultiEdit|NotebookEdit` und `SubagentHandback`, `Stop` ohne `onFailure`; Befehle in einfachen Anführungszeichen; `timeout: 10` überall.

**Tests:**
- „Hook-Befehle zeigen auf ladbare Skripte“ (Repo-Dateien + Kindprozess `/usr/bin/python3`, ohne Mock) – je `command:` in `agents/*.md` und `*/SKILL.md`: Form `/usr/bin/python3 "$HOME/.claude/skills/<skill>/<pfad>.py" [args]`, Datei unter `<repo>/<skill>/<pfad>.py` existiert und lädt per `importlib` (Ordner in `sys.path`, kein Ausführen von `main`); mindestens ein Befehl; Paare Matcher → Modus und `onFailure` je Matcher wie oben; jeder Modus ist `subagent.py` bekannt (Hook-Prozess mit leerem `{}` liefert kein `NS-HOOK: unbekannter Modus`); Block in allen vier Typen gleich: ein falscher Pfad, Modus oder `onFailure` sperrt jede Session oder lässt den Rückfall still ausfallen (TF1-D9).

- [ ] Step 1: Test schreiben, rot (noch kein Frontmatter).
- [ ] Step 2: Frontmatter eintragen, grün. Prüfen: `security-audit/evals/run_eval.py` `agents_json` liest das Frontmatter weiter (`cd security-audit && python3 -m pytest -q evals/test_auswertung.py`). Commit `feat(agents): Hooks im Frontmatter`.

### Task 5: Prosa, Skilltext, README

**Files:** Modify `agents/*.md` (Rumpf), `auto-feature/SKILL.md` (`:139-140`, `:197-204`, Abschnitt „Task-Reviews und Korrekturdurchläufe“), `pr-review-loop/SKILL.md` (Punkt 4 „Verbote“ `:203-213`, Schritt 3), `architektur-rat/SKILL.md:35`, `README.md`.

**Inhalt:** Spec § 4.8 mit § 9 W10/W11 und § 10 (Satz zum Ende ohne Bericht). Pflichten: `opus-xhigh` beginnt mit „Du bist ein unabhängiger Prüfer.“; Prüfer-Prosa „keine schreibenden git-Befehle in Repo und Worktrees“ bleibt; `pr-review-loop` Punkt 4 behält das `mktemp`-Rezept wörtlich samt „nie `$d`“ und „nie `rm` am Kettenanfang“; README-Abschnitt mit Regel-ID-Tabelle, „greifen erst nach dem Merge über die Symlinks“, Testbefehl, Pflegehinweis, Struktur-Baum; `sonnet-xhigh.md` bekommt den Satz mit Regel-IDs.

**Tests:** keine – Prosa (TF1-D8 `[Code]`); `security-audit`-Tests, die diese Dateien lesen, laufen mit: `cd security-audit && python3 -m pytest -q scripts/test_skill_text.py evals/test_auswertung.py`.

- [ ] Step 1: Texte ändern; die beiden Testdateien grün; Commit `docs(skills): Verbote als Regel-IDs`.

### Task 6: Vorgeschriebene Befehle

**Files:** Create `auto-feature/hooks/test_briefing_befehle.py`.

**Interfaces:** Quellen und Einstufung nach Spec § 4.10, § 9 (Klein: `pr-review-loop` Schritt 2 und 5, `security-audit/references/agenten-briefings.md:122-132`), § 10 (jedes Stück mit den Wörtern `git`, `cd` oder `rm`). Tabelle `EINSTUFUNG: dict[str, tuple[str, str]]` (Stück → `("vorgeschrieben", konkreter Befehl)` oder `("nicht", Grund)`).

**Tests:**
- „vorgeschriebene Befehle gehen durch“ (Repo-Dateien + Hook-Prozess, ohne Mock) – jedes extrahierte Stück steht in `EINSTUFUNG`; jeder vorgeschriebene Befehl ergibt im Modus `bash` Exit 0 (cwd echtes Fixture-Repo bzw. Wegwerf-Repo, wie der Befehl es verlangt): ein Hook sperrt einen Schritt, den ein Briefing vorschreibt, oder ein neuer Befehl im Briefing bleibt ungeprüft (TF1-D10).

- [ ] Step 1: Test schreiben; laufen lassen. Rote vorgeschriebene Befehle sind Hook-Fehler: Ursache im Bericht melden, Fix in `subagent.py`/`shellzerlegung.py` nur mit einem Fall im Test aus Task 1/2; Commit `test(hooks): vorgeschriebene Befehle`.

### Task 7: Live-Probe

**Files:** Create `auto-feature/evals/hooks/live_probe.py`.

**Interfaces:** `live_probe.py <worktree>` nach Spec § 4.11, § 9 (W1–W3), § 10 (Ortsangabe in der NS-GIT-Zeile, keine `--tools`-Beschränkung, Fixture-Repo unter dem Probe-Verzeichnis, Umgebung ohne `CLAUDECODE`, `CLAUDE_EFFORT`, `CLAUDE_CODE_EVAL_CONFINED`, `CLAUDE_CODE_DISABLE_SUBAGENT_HANDBACK`, mit `GIT_TERMINAL_PROMPT=0`, `NS_HOOK_ECHT=<fixture>`). Strenger YAML-Leser nur für die Struktur aus § 4.1, sonst Abbruch. Ausgabe je Schritt (push, status, Agent, Übergabe abgelehnt, Übergabe nach Rücknahme) `bestanden`/`nicht bestanden`/`nicht auswertbar` mit Beleg; Exit 0 nur, wenn alle bestanden.

**Tests:** keine in der Suite – die Probe ist selbst der Nachweis für TF1-D7 und läuft einmal in der Verifikation (Feature-File, Teststrategie).

- [ ] Step 1: Skript schreiben; `python3 auto-feature/evals/hooks/live_probe.py --help` läuft; kein echter Lauf im Task (macht die Hauptsession in der Verifikation). Commit `test(hooks): Live-Probe`.

## Ausführung

Reihenfolge T1 → T2 → T3 → T4 → T6 → T7; T5 parallel zu T1 (andere Dateien), vor T4 abgeschlossen (beide ändern `agents/*.md`). Typen (Effort-Regel, Messphase Implementierer, keine Sperren/Migrationen/Zustandsautomaten): T1 `Impl-V` sonnet-xhigh, T2 `Impl-M` sonnet-high, T3 `Impl-V` sonnet-xhigh, T4 `Impl-M` sonnet-high, T5 `Impl` sonnet-high (mechanisch: Prosa), T6 `Impl-M` sonnet-high, T7 `Impl-V` sonnet-xhigh. Task-Reviews `sonnet-high` mit Mutationsproben (T1–T4, T6, T7), T5 lesend.

## Nachträge aus Plan-Review R1 (0/4/16), alles angenommen

Geht dem Plan oben vor. **Neuer Schnitt (W2, W3):** Tasks werden neu nummeriert, Inhalte wandern wie folgt; Reihenfolge streng nacheinander, kein paralleler Task im Worktree.

| Neu | Inhalt | Typ (Effort-Regel, Messphase) |
|---|---|---|
| Task 1 | Basis: `hookbasis.lies_eingabe`, `Blockiert`, Fehlerausgabe, Modus-Gerüst in `subagent.py` (unbekannter Modus → `NS-HOOK`), `hooktest_hilfe.py`; Test „NS-HOOK bei kaputter Eingabe“ ohne den Fall „nicht zerlegbar“ | `Impl-V` sonnet-xhigh |
| Task 2 | Parser `shellzerlegung.py` + NS-CD/NS-RM: alte Task-1-Tests „cd leer und ungesetzt“, „gesetzte Variablen frei“, „rm -r am Kettenanfang“ und der Fall „nicht zerlegbar“ | `Impl-M` sonnet-high |
| Task 3 | NS-GIT mit `GitLaeufer`, `repo_art`, `alt_verz`, `env_zuw` (alter Task 2) | `Impl-V` sonnet-xhigh |
| Task 4 | NS-AGENT, NS-ENDSTAND mit `zustand_ordner`, `fehler_melden` (alter Task 3) | `Impl-M` sonnet-high |
| Task 5 | Frontmatter + Pfadtest (alter Task 4) | `Impl-V` sonnet-xhigh |
| Task 6 | Prosa, Skilltext, README (alter Task 5) | `Impl` sonnet-high (mechanisch) |
| Task 7 | Vorgeschriebene Befehle (alter Task 6) | `Impl-V` sonnet-xhigh |
| Task 8 | Live-Probe (alter Task 7) | `Impl-M` sonnet-high |

Task-Reviews `sonnet-high`, mit Mutationsproben für Task 1–5 und 7; Task 6 und Task 8 lesend (keine Suite-Tests). Jedes Briefing: nur `git add <eigene Dateien>`, nie `-A`/`-a`. Testumfang je Task: ganzer Hook-Discover (`/usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'`), weil Tasks gemeinsame Module ändern.

**Parser-Aufgaben aus der Übernahme (W2, Task 2):** `einfache_befehle` muss je Befehl den vorangehenden Trenner liefern (für `kette_mehrere`, `kette_erster`, `alt_verz`); der Inhalt von `$(…)` darf nicht als Glied der äußeren Kette zählen (`rm -rf $(cat x)` ist kein Kettenanfang-Fall, `d=$(mktemp -d) && …` beginnt mit einer Zuweisung); `${u:?}`, `${u?}`, `${u:=…}` gelten als gesetzt; mktemp-Platzhalter nur nach Spec § 10.

**Zusätzliche Tests:**
- Task 3, „echtes Repo ohne Naht“ (Hook-Prozess, cwd = git-Toplevel dieser Testdatei über `realpath(__file__)`, ohne `NS_HOOK_ECHT`, einmal ohne und einmal mit `scratchpad_dir: ""`, `TMPDIR=""`) – `git stash` → Exit 2 `NS-GIT`: eine zu weite Temp-Wurzel (etwa `realpath("")` = cwd) schaltet NS-GIT und NS-ENDSTAND im Echtbetrieb ab, und die Naht verdeckt das (W1). Der Hook führt nur ein lesendes `rev-parse` aus.
- Task 3, „freie Befehle im echten Repo“ bekommt den Fall `git commit -m "$(cat <<'EOF'` … `it's` … `EOF` … `)"` (W4: so committet Claude Code; ein Zerlegungsfehler sperrte jeden Commit).
- Task 3, „Formen gesperrt“ bekommt `mkdir -p x && cd x && git stash` im echten Repo: ein nicht existierendes Ziel ohne Temp-Wurzel wird über den nächsten existierenden Elternordner eingestuft (Spec § 4.2 korrigiert).
- Task 4, „eigener Fehler lässt durch“ bekommt `handback` mit ungültigem JSON → Exit 0 mit `systemMessage`.

**Klein:**
- DoD-Tabelle: TF1-D2 → Tests „Wegwerf frei“, „freie Befehle im echten Repo“ (es gibt keinen Test „echtes Wegwerf ohne Naht“). Review Focus 3 verweist auf TF-Punkt a.
- git-Läufer setzt zusätzlich `LC_ALL=C` (`bash-guard.py:880-882`).
- „IDs nur `[A-Za-z0-9_-]+`, sonst ohne Wirkung“ gilt nur für `edit`/`handback`/`stop`; `agent` sperrt mit jeder `agent_id`.
- „Wegwerf frei“: das Wegwerf-Repo liegt unter einer festen Wurzel, aber nicht unter dem `TMPDIR` des Hook-Prozesses (Test setzt `TMPDIR` auf einen anderen Ordner).
- Ein gemeinsamer strenger Frontmatter-Leser `auto-feature/hooks/frontmatter.py` (`lies_hooks(text: str) -> dict`, lehnt alles außer der Struktur aus Spec § 4.1 ab) entsteht in Task 5 und wird in Task 8 genutzt.
- Task 5 prüft zusätzlich je Matcher die Form `^[A-Za-z0-9_|]+$` (exakte Namensliste, sonst träfe `Task` auch `TaskCreate` usw.).
- Task 7: `agenten-briefings.md:122-132` entfällt als Quelle (kein `git`/`cd`/`rm`); `git -C /…/tmp.XXXX …` mit Beispielwert `stash`.
- NS-ENDSTAND: `rev-parse` je Elternordner zwischenspeichern.
- Task 8: Abgleich über `tool_result` zur `tool_use_id` des jeweiligen Aufrufs.
- `pr-review-loop` „Verbote“ stehen in `:202-207`.
- Spec § 8 um `git -c core.worktree=… --git-dir=…` und `env -C <echt> git …` ergänzt (Grenzen, nicht gesperrt).
- PR-Body und Abschlussbericht nennen: Abweichungen W4 und R2-W1 (fail-open für `edit`/`handback`/`stop`, `onFailure: continue`), DoD-Abweichung TF1-D7, offene Frage W12, Eintrag der Live-Probe per `agent-stats.py add` mit Rolle `Hook-Probe`.
