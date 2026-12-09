# TF2 Wächter der Hauptsession Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Skill-Frontmatter-Hooks für `auto-feature`, `pr-review-loop`, `fix-findings`, `feature-file`, die nur während eines Laufs (Lauf-Marke je Skill und Session) Agent-Aufrufe ohne Präfix/Rolle/Modell, Code-Edits der `auto-feature`-Hauptsession, Schreiben und Ändern im Reviewer-Thread, Proben-Rücknahmen, Force-Push und Commits auf dem Default-Branch im Fixer sperren bzw. Commit/Push/Merge zur Rückfrage machen.

**Architecture:** `marke.py` (Lauf-Marke, Bibliothek und CLI) und `hauptsession.py` (Einstieg `<skill> <modus>`) unter `auto-feature/hooks/`, auf der TF1-Basis (`hookbasis.py`, `shellzerlegung.py`). Tests am Hook-Prozess und an der Marke-CLI, ein Pfadtest, ein Test der vorgeschriebenen Befehle, eine Live-Probe per `claude -p`.

**Tech Stack:** Python 3.9 Standardbibliothek (`/usr/bin/python3` 3.9.6), `unittest`, git, `ast`.

**Spec:** `docs/superpowers/specs/2026-12-05-tf2-hauptsession-waechter-design.md` (konsolidiert; § 10/§ 11 sind nur Verlauf).

## Global Constraints

- Hook-Module unter `/usr/bin/python3` 3.9.6: `from __future__ import annotations`, kein `match`, keine `X | Y` zur Laufzeit, nur Standardbibliothek.
- Hook-Befehl: `'/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/hauptsession.py" <skill> <modus>'`, Modi `bash`, `agent`, `edit`, `skill`, `once`; Timeout 10, `onFailure: continue`. Matcher `"*"` gequotet, `once: true` nur am `once`-Eintrag.
- Startbefehl `auto-feature`: `/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py" start auto-feature ${CLAUDE_SESSION_ID} <<'NS_ARGUMENTE'` / `$ARGUMENTS` / `NS_ARGUMENTE`; übrige Skills: `… marke.py start <skill> ${CLAUDE_SESSION_ID} </dev/null`; Endbefehl `… marke.py ende <skill> ${CLAUDE_SESSION_ID}`.
- Marke: `~/.claude/state/generalskills/marken/<session_id>/<skill>.json`, Felder `skill`, `sitzung`, `start`, `ende`, `quelle` (`start`|`once`), `daten`; Aktivität = mtime (`os.utime`, höchstens alle 60 s); aktiv ≤ 48 h seit mtime; IDs `[A-Za-z0-9_-]+`; Ordner `0o700`; Aufräumen > 7 Tage.
- Workflow-Skills: `auto-feature`, `pr-review-loop`, `fix-findings`, `feature-file`, `security-audit`.
- Exit 2 + stderr = Block; Exit 0 + stdout `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask", "permissionDecisionReason": …}}` = Rückfrage; Exit 0 ohne Ausgabe = keine Entscheidung; Exit 0 + `{"systemMessage": "NS-HOOK: …"}` = fail-open mit Log (`hookfehler.log`, TF1).
- Meldung: `NS-<REGEL>: <was> (<Ort>). Stattdessen: <Ersatz>.` plus Ausweg `Läuft kein <skill>-Lauf (Skill nur gelesen oder Lauf beendet): <Endbefehl mit session_id aus der Eingabe>.`
- Regel-IDs neu: `NS-ROLLE`, `NS-CODE`, `NS-NURLESEN`, `NS-PROBE`, `NS-PUSH`, `NS-BASIS`, `NS-MERGE`, `NS-ANSAGE`, `NS-MARKE`; `NS-HOOK` aus TF1.
- Fehlerverhalten (Spec § 4.3 Punkt 7): ohne festgestellte aktive Marke fail-open; mit aktiver Marke `agent` fail-closed, `bash` fail-closed nur mit Regelwort (`git`, `gh`, `tee`, `sed`, Umleitungsoperator); `edit` immer fail-open; `once`/`skill` immer Exit 0.
- `subagent.py` (TF1) ändert sein Verhalten nicht; seine Tests bleiben grün.
- Tests: `/usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'`. Je Task nur die eigenen Testdateien plus die TF1-Testdateien der berührten Module (Parser: `test_subagent_bash.py`). Ganze Suite einmal in der Verifikation.
- Kein Name privater Repos oder von Kunden in Code, Tests, Commits.

## Review Focus

**Feste Checkliste:**
1. Sperren mit Wartenachweis: trifft nicht zu, keine Sperre; Marken schreibt `os.replace` atomar; der `once`-Modus liest unmittelbar vor dem Schreiben erneut und schreibt nicht, wenn eine Startmarke mit `ende` = `null` liegt (Restfenster zum parallelen Start im Modulkopf vermerkt: verliert der Start, wiederholt ihn die Meldung `NS-MARKE`).
2. Werte an Prisma/PostgreSQL: trifft nicht zu, keine DB.
3. Transaktions-Timeouts: trifft nicht zu (git-Timeouts: TF-Punkt c).
4. Org-/Owner-Scope: trifft nicht zu; das Gegenstück „fremde Session“ deckt Test „andere Session wirkungslos“ (Task 2).
5. Testaufbau mit genug Quellen: trifft zu → Task 1 und 2: Marken mehrerer Skills und zweier Sessions in einem Zustandsordner (Tests „Start beendet fremde, once nicht“ in Task 1, „anderer Workflow-Skill gestartet“, „andere Session wirkungslos“ in Task 2). Nebenläufigkeitstest trifft nicht zu (Neulesen vor dem Schreiben und `os.utime` belegt der Code).
6. Uhrsprung und Uhrwahl: trifft zu → Task 1 (Code): mtime und „jetzt“ beide aus der Systemuhr (`time.time()`), kein Mischen mit `monotonic`; ein Uhrsprung verlängert oder verkürzt nur die 48 h, im Modulkopf vermerkt.

**TF-spezifisch:**
- a. Start- und Endbefehl gehen immer durch, auch bei aktiver Marke und kaputter Prüfung, aber nur in exakter Form (Task 4, Test „Start und Ende immer frei“).
- b. Jeder vorgeschriebene Befehl der Hauptsession frei bzw. genau mit der vorgesehenen Rückfrage (Task 7), auch das Statistik-Rezept `{ …; } > "$f"`.
- c. Fail-closed nur mit aktiver Marke; git-Timeout im `NS-PROBE` blockt (Task 2–5, je Modus ein Fehlertest; Task 5 „git-Timeout in NS-PROBE blockt“).
- d. Skill nur gelesen: schwache Marke ohne Wirkung neben einer Startmarke, Endbefehl räumt sie, `skill`-Modus beendet nur bei `security-audit` (Task 1, Tests „Start beendet fremde, once nicht“, „Endbefehl räumt schwache Marken“, „skill-Modus nur bei security-audit“).
- e. Umleitungen nach Gruppen und Schleifen und ohne Kommando (Task 3).

## DoD-Abdeckung

| DoD | Task | Nachweis |
|---|---|---|
| TF2-D1 | Task 2 | Tests „Agent ohne Präfix gesperrt“, „Rolle außerhalb ROLLEN gesperrt“, „Modell passt nicht“, „korrekte Aufrufe frei“ |
| TF2-D2 | Task 2 (Task 1 Marke) | Tests „ohne Marke frei“, „lange aktiv wirkt“, „andere Session wirkungslos“, „anderer Workflow-Skill gestartet“, „Subagent unberührt“; Task 1 „Start beendet fremde, once nicht“, „nach Ende“ und „nach 48 h“ (`test_hauptsession_marke.py`: `test_once_nach_ende_legt_schwache_marke_an`, `test_aktivitaet_wird_hoechstens_alle_60_s_aufgefrischt`; die Dubletten am Prüfer entfielen, Review R1-3) |
| TF2-D3 | Task 3 | Tests „Code per Edit/Write gesperrt“, „Code per Bash gesperrt“, „Doku frei“ |
| TF2-D4 | Task 4, Task 7 (`worktree add --detach`/`remove` im Scratchpad, `fetch`) | Tests „Schreiben außerhalb gesperrt“, „ändernde git-Befehle gesperrt“, „gh gesperrt und Rückfrage“, „Lesebefehle frei“ |
| TF2-D5 | Task 5 | Tests „Probe-Rücknahme bei Änderung gesperrt“, „Force-Push gesperrt“, „Commit auf Default-Branch gesperrt“, „Merge-Rückfrage“, „Branch-Arbeit frei“ |
| TF2-D6 | Task 5 | Test „feature-file fragt nach“ |
| TF2-D7 | Task 8 | Live-Probe in der Verifikation; Auswertung per Test „Skill-Probe wertet nur Tool-Ergebnisse“ |
| TF2-D8 | Task 6 | Code |
| TF2-D9 | Task 7 | Test „vorgeschriebene Befehle der Hauptsession“ |
| TF2-D10 | Task 1 | Tests „Startbefehl speichert Feature-File“, „once ohne Daten und verlange_daten blockt“ |
| TF2-D11 | PR-Checkliste | Ops |

## Dateien

- Neu: `auto-feature/hooks/marke.py`, `auto-feature/hooks/hauptsession.py`, `auto-feature/hooks/test_hauptsession_marke.py`, `test_hauptsession_rolle.py`, `test_hauptsession_code.py`, `test_hauptsession_review.py`, `test_hauptsession_fixer.py`, `test_hauptsession_befehle.py`, `auto-feature/evals/hooks/live_probe_skill.py`, `auto-feature/hooks/test_live_probe_skill_auswertung.py`.
- Geändert: `auto-feature/hooks/shellzerlegung.py`, `hookbasis.py`, `frontmatter.py`, `hooktest_hilfe.py`, `test_hookpfade.py`, `auto-feature/scripts/agent-stats.py`, `auto-feature/SKILL.md`, `pr-review-loop/SKILL.md`, `fix-findings/SKILL.md`, `feature-file/SKILL.md`, `architektur-rat/SKILL.md`, `README.md`.

## Interfaces (für alle Tasks)

- `marke.py`:
  - `WORKFLOW_SKILLS: tuple`, `MAX_ALTER_S = 48 * 3600`, `AUFFRISCHEN_S = 60`.
  - `marken_ordner(sitzung: str) -> str`; `lies(skill, sitzung) -> dict | None` (fehlend → `None`, unlesbar → `ValueError`).
  - `aktive_marke(skill: str, sitzung: str) -> dict | None` (schwache Marke nach Spec § 4.2).
  - `starte(skill: str, sitzung: str, argumente: str, cwd: str) -> str` (Ausgabetext), `beende(skill: str, sitzung: str) -> str`, `once(skill: str, sitzung: str) -> None`, `beende_eigene(skill: str, sitzung: str) -> None` (für den `skill`-Modus), `auffrischen(skill: str, sitzung: str) -> None`.
  - `endbefehl(skill: str, sitzung: str) -> str`, `startbefehl(skill: str, sitzung: str) -> str` (Meldungstexte).
  - `verlange_daten(eingabe: dict, skill: str, feld: str)` → Wert oder `Blockiert` (`NS-MARKE`).
  - CLI: `marke.py start <skill> <sitzung>` (Argumente von stdin), `marke.py ende <skill> <sitzung>`; Fehler → Exit 1 mit Meldung.
- `hauptsession.py`:
  - `main(argv) -> int`; `Ergebnis = namedtuple("Ergebnis", "art regel text")` mit `art` ∈ {`"block"`, `"frage"`}.
  - `PRUEFER: dict[(skill, modus)] -> callable(eingabe: dict, kontext) -> list[Ergebnis]`; Task 1 legt das Gerüst mit leeren Prüfern an, Tasks 2–5 füllen sie.
  - `REGELWORT_BASH` (Regex für fail-closed in `bash`).
- `shellzerlegung.py`: `Befehl.umleitungen: list[tuple[str, str | None, str]]` = `(operator, ziel, roh)`, nur Ausgabe-Umleitungen (Task 3).
- `hauptsession.py` (Task 3): `schreibziele(befehl, eingabe: dict) -> list[tuple[str | None, str]]` (Ziel, Wortlaut; Verzeichnis aus `befehl.verz`; kein Laufzeit-Import von `shellzerlegung` in `hookbasis`, sonst Zirkelimport); `hookbasis.ist_temp(pfad: str, eingabe: dict) -> bool` mit `NS_HOOK_ECHT`-Vorrang.
- `agent-stats.py`: `ROLLEN: tuple[str, ...]` (Task 2).
- `hooktest_hilfe.py` (Task 1): `starte_haupt(skill, modus, eingabe, home, env=None, cwd=None)`, `starte_marke(*argumente, home, stdin="", cwd=None)`, `marke_setzen(home, sitzung, skill, quelle="start", ende=None, daten=None, alter_s=0)` (legt die Datei direkt an, setzt mtime per `os.utime`), alle mit festem `HOME` und festem `TMPDIR` über mehrere Aufrufe. `TMPDIR`, `scratchpad_dir` und damit `mktemp`-Ziele liegen außerhalb der `NS_HOOK_ECHT`-Wurzeln (sonst blockte der Vorrang die Temp-Ausnahme).

---

### Task 1: Lauf-Marke und Gerüst von `hauptsession.py` (Impl-V, sonnet-xhigh)

**Files:** Create `auto-feature/hooks/marke.py`, `auto-feature/hooks/hauptsession.py`, `auto-feature/hooks/test_hauptsession_marke.py`; Modify `auto-feature/hooks/hooktest_hilfe.py`, `auto-feature/hooks/hookbasis.py`, `auto-feature/hooks/subagent.py`.

**Inhalt:** Spec § 4.2 vollständig (Ablage, Inhalt, Aktivität per mtime, aktiv/schwach, Start mit Startdaten und Warnung, Ende mit schwachen Marken, `once` ersetzt beendete oder abgelaufene Marken, `skill`-Modus nur bei `security-audit`, Aufräumen, Bibliothek); Spec § 4.3 ohne Punkt 2 (Start/Ende frei), ohne `REGELWORT_BASH` und ohne die `ask`-Ausgabe (alle drei in Task 4, wo ihre Tests stehen): Ablauf, Agent-Filter, Dispatch, Block-Ausgabe mit Ausweg, fail-open vor der Markensuche, fail-closed in `agent` mit Marke; `PRUEFER`-Gerüst. Gemeinsame Teile aus `subagent.py` (`_stdin_text`, `ID_MUSTER`, `_aufraeumen`, `_fehler_art`) nach `hookbasis.py` verlegen, `subagent.py` nutzt sie von dort (TF1-Tests grün). Modultests setzen `HOME` im Testprozess auf einen Testordner (sonst läsen `aktive_marke`/`verlange_daten` den echten `~/.claude/state`).

**Tests:**
- Die D2-Tests (Wirkung mit und ohne aktive Marke) stehen in Task 2 am ersten echten Prüfer (`NS-ROLLE`); Task 1 hat noch keinen Prüfer, dessen Wirkung sichtbar wäre.
- „Startbefehl speichert Feature-File“ (Marke-CLI `start auto-feature` mit Heredoc-Text ` ~/x/mein ff.md \n` bzw. `docs/ff.md` mit `cwd`, gelesen über `marke.verlange_daten(…, "feature_file")`, ohne Mock) – falscher Pfad (erstes Wort, `~` nicht expandiert, relativ) gäbe TF3 eine falsche Datei.
- „once ohne Daten und verlange_daten blockt“ (Hook-Prozess `auto-feature once`, dann Modul `marke.verlange_daten`, ohne Mock) – Marke ohne Startdaten ließe TF3/TF4 still ohne Feature-File laufen.
- „Start beendet fremde, once nicht“ (Marke-CLI start `pr-review-loop`, Hook `auto-feature once`, CLI start `fix-findings`; danach `marke.aktive_marke` für `pr-review-loop` und `fix-findings`; die Wirkung der schwachen Marke prüft Task 2) – Start beendete fremde Läufe nicht bzw. eine gelesene Skill-Datei beendete den laufenden Review.
- „once nach Ende legt schwache Marke an“ (CLI `ende`, Hook `auto-feature once`, dann `marke.aktive_marke`; ebenso nach 49 h ohne Aktivität) – nach einem beendeten Lauf fiele der Rückfall still aus (Live-Probe Schritt 4).
- „Endbefehl räumt schwache Marken“ (Hook `auto-feature once` neben Startmarke `pr-review-loop`, CLI `ende pr-review-loop`, dann `aktive_marke("auto-feature", …)` → `None`) – eine nur gelesene Skill-Datei wirkte nach dem Lauf bis zu 48 h weiter.
- „skill-Modus nur bei security-audit“ (Hook `fix-findings skill` mit `tool_input.skill` = `auto-feature` → Marke bleibt; = `security-audit` → beendet) – der Fixer verlöre seine Wächter, sobald er `auto-feature` zum Lesen lädt (R2-B1).
- „unlesbare Marke fail-open mit Meldung“ (Hook-Prozess, Markendatei mit Müll) – unlesbare Marke sperrte die Session oder verschwiege den Fehler.

- [ ] Tests schreiben (rot), `marke.py` und Gerüst implementieren, grün; TF1-Tests grün.
- [ ] Commit `feat(hooks): Lauf-Marke und Gerüst der Hauptsession-Hooks`.

### Task 2: `NS-ROLLE` und `ROLLEN` (Impl-M, sonnet-high)

**Files:** Modify `auto-feature/hooks/hauptsession.py`, `auto-feature/scripts/agent-stats.py` (nur Konstante `ROLLEN` nahe `PRUEFROLLEN`); Create `auto-feature/hooks/test_hauptsession_rolle.py`.

**Inhalt:** Spec § 4.5; `ROLLEN` und `PRAEFIX` per `ast` aus `agent-stats.py` (Pfad relativ zu `hauptsession.py`: `../scripts/agent-stats.py`); Prüfer `agent` für die drei Skills. `agent-stats.py`: keine Verhaltensänderung, `test_agent_stats.py` grün.

**Tests** (alle Hook-Prozess `<skill> agent`, Marke per `marke_setzen`, ohne Mock):
- „Agent ohne Präfix gesperrt“ – je Skill falsches/fehlendes Präfix (`auto-feature` mit `PR12 …`, `pr-review-loop` mit `TF2 …`, `fix-findings` ohne Präfix) läuft durch und fehlt in der Statistik.
- „Rolle außerhalb ROLLEN gesperrt“ – Tippfehler-Rolle (`TF2 Spec-Reveiw R1`) fällt aus der Gruppierung.
- „Modell passt nicht“ – `opus-xhigh` ohne `model`/mit `sonnet`, `sonnet-high` mit `opus`, `general-purpose` und fehlender `subagent_type` ohne `model` laufen auf dem falschen Modell.
- „Fehler mit Marke gesperrt“ (`description` als Zahl löst eine Ausnahme aus; mit Marke Exit 2 `NS-HOOK`, ohne Marke Exit 0 ohne Ausgabe, weil die Prüfung gar nicht läuft) – ein kaputter Agent-Prüfer ließe bei aktivem Lauf alles durch bzw. sperrte ohne Lauf.
- „korrekte Aufrufe frei“ – `PR12 Repro`, `PR12 Review R1 Korrektheit+Verträge-AF`, `PR 12 Fix R2`, `audit Fix R1`, `TF2: Impl-V T1`, `TF2 Recherche CLI` gesperrt würden vorgeschriebene Schritte blockieren.
- D2 am echten Prüfer (Aufruf ohne Präfix als Sonde): „ohne Marke frei“, „lange aktiv wirkt“ (`start` vor 72 h, mtime vor 1 h → gesperrt), „andere Session wirkungslos“, „anderer Workflow-Skill gestartet“ (CLI `start fix-findings` → `auto-feature` frei), „Subagent unberührt“ (`agent_id` gesetzt: `auto-feature agent` frei, `auto-feature once` legt keine Marke an), „gelesener Skill neben laufendem Review“ (Startmarke `pr-review-loop`, Hook `auto-feature once`, dann `pr-review-loop agent` mit `PR12 Delta-Review R2` frei und `auto-feature agent` ohne Präfix frei).
- „ROLLEN-Literal lesbar“ entfällt hier (Pfadtest, Task 6).

- [ ] Tests (rot), Prüfer und Konstante, grün; `python3 auto-feature/scripts/test_agent_stats.py` grün.
- [ ] Commit `feat(hooks): NS-ROLLE prüft Präfix, Rolle und Modell der Agent-Aufrufe`.

### Task 3: Umleitungen im Parser, Schreibziele, `NS-CODE` (Impl-V, sonnet-xhigh)

**Files:** Modify `auto-feature/hooks/shellzerlegung.py`, `auto-feature/hooks/hookbasis.py`, `auto-feature/hooks/hauptsession.py`, `auto-feature/hooks/test_subagent_bash.py`; Create `auto-feature/hooks/test_hauptsession_code.py`.

**Inhalt:** Spec § 4.4 (Umleitungen inkl. `&>>`, `>&ziel`, nach `}`/`)`/`done`/`fi`/`esac`, ohne Kommando; Schreibziele für Umleitung, `tee`, `sed -i`; nie geschützte Ziele; `NS_HOOK_ECHT`-Vorrang) und § 4.6 (Prüfer `auto-feature` `edit` und `bash`).

**Tests** (Hook-Prozess `auto-feature edit|bash`, aktive Marke, Ziele unter `NS_HOOK_ECHT`-Wurzel, ohne Mock):
- „Code per Edit/Write gesperrt“ – Edit `src/a.ts`, Write `x.config.ts`, NotebookEdit nicht betroffen (`.ipynb`), MultiEdit `b.PY`: die Hauptsession schriebe Code selbst.
- „Code per Bash gesperrt“ – `echo x > src/a.ts`, `cat <<'E' >> lib/b.py`, `{ echo; } > c.go`, `for f in 1; do echo; done > d.rs`, `> e.js`, `echo x &>> f.ts`, `echo | tee -a g.kt`, `sed -i '' 's/a/b/' h.swift`, `sed -Ei 's/a/b/' i.php`, `echo > "$X/j.ts"` (unbestimmt mit Code-Endung): jede dieser Formen umginge die Regel.
- „Doku frei“ – Write Spec/Plan/Stand-Datei (`.md`), `> stats.md`, `> x.config.json`, `> /dev/null`, `2>&1`, `> "$d/x.py"` mit `d=$(mktemp -d)`, Write unter `TMPDIR`: Fehlblock hielte den Lauf an.
- „Edit-Fehler fail-open“ (`file_path` als Liste, aktive Marke → Exit 0 + `systemMessage`) – ein kaputter Edit-Prüfer sperrte Spec und Plan.
- `test_subagent_bash.py` (TF1, unter Files) bleibt grün und bekommt den Fall `> log; rm -rf x` mit dem vor der Änderung gemessenen Ergebnis: Ein neuer `Befehl` mit leerem Namen (Umleitung ohne Kommando, nach Gruppen) darf `kette_erster`/`kette_mehrere` für TF1 nicht verändern (`> log; rm -rf x` bleibt wie bisher); Eingabe-Umleitungen (`<`, `<<`, `<&`) bleiben außen vor.

- [ ] Tests (rot), Parser und Prüfer, grün.
- [ ] Commit `feat(hooks): NS-CODE und Schreibziele aus Umleitung, tee, sed -i`.

### Task 4: `NS-NURLESEN` für `pr-review-loop` (Impl-M, sonnet-high)

**Files:** Modify `auto-feature/hooks/hauptsession.py`; Create `auto-feature/hooks/test_hauptsession_review.py`.

**Inhalt:** Spec § 4.7 (Schreiben, git-Positivliste in echten Repos, gh-Positivliste und Rückfragen, Memory-Ordner aus `transcript_path`); aus § 4.3: Punkt 2 (Start/Ende frei in exakter Form), `REGELWORT_BASH` mit fail-closed in `bash`, `ask`-Ausgabe.

**Tests** (Hook-Prozess `pr-review-loop edit|bash`, aktive Marke, echtes Fixture-Repo und Wegwerf-Repo, `HOME` und Repos in `NS_HOOK_ECHT`, damit die Ausnahmen für Statistik und Memory wirklich geprüft werden, ohne Mock):
- „Schreiben außerhalb gesperrt“ – Write `<repo>/a.md`, `echo > <repo>/b`, `tee <home>/x`, unbestimmtes Ziel: der Reviewer änderte Dateien.
- „Statistik und Scratchpad frei“ – Write `~/.claude/agent-stats/r/f.md`, Ziel unter `scratchpad_dir`, `> /dev/null`, `> "$d/x"` nach `d=$(mktemp -d)`, Memory-Ordner aus `transcript_path`, fremder Memory-Ordner gesperrt: Fehlblock bzw. Schlupfloch über andere Projekte.
- „ändernde git-Befehle gesperrt“ – `commit`, `push`, `checkout`, `switch`, `stash`, `reset`, `rebase`, `merge`, `revert`, `add`, `branch -D x`, `worktree add -b x p`, `worktree add --detach <repo-pfad>`, `worktree remove <repo-pfad>` im echten Repo: Reviewer änderte Repo oder Arbeitsverzeichnis.
- „Lesebefehle frei“ – `stash list`, `branch --show-current`, `config --get user.name`, dieselben gesperrten Befehle im Wegwerf-Repo: Fehlblock lesender Befehle außerhalb der Skilltexte (die vorgeschriebenen prüft Task 7).
- „Start und Ende immer frei“ (unlesbare Markendatei des Skills: Start- und Endbefehl in drei Pfadformen und die Heredoc-Form → Exit 0 ohne `systemMessage`, ein anderer Befehl → `systemMessage`; aktive Marke und `PATH=/nichtda`: Endbefehl mit angehängter Zeile `git commit -m x` → `NS-HOOK` Exit 2) – ein kaputter Hook sperrte das Beenden, oder Folgezeilen liefen ungeprüft.
- „Bash-Fehler nur mit Regelwort gesperrt“ (`PATH=/nichtda`: `git commit -m x` im echten Repo mit Marke → Exit 2 `NS-HOOK`, ohne Marke Exit 0 ohne Ausgabe (kein git-Aufruf ohne Lauf); nicht zerlegbar `echo 'x` → Exit 0, `git status 'x` → Exit 2) – die Mischregel aus Spec § 4.3 Punkt 7 kippt in eine Richtung.
- „gh gesperrt und Rückfrage“ – `gh pr merge 12`, `gh pr edit 12`, `gh api -X POST repos/o/r/issues`, `gh api repos/o/r -f a=b` gesperrt; `gh pr review 12 --comment`, `gh pr comment 12` → `ask`; `gh pr view`, `gh pr diff`, `gh pr checks`, `gh api repos/o/r/pulls/12` frei: Reviewer postete oder mergte ohne Bitte.

- [ ] Tests (rot), Prüfer, grün.
- [ ] Commit `feat(hooks): NS-NURLESEN hält den Reviewer-Thread lesend`.

### Task 5: `fix-findings` und `feature-file` (Impl-V, sonnet-xhigh)

**Files:** Modify `auto-feature/hooks/hauptsession.py`; Create `auto-feature/hooks/test_hauptsession_fixer.py`.

**Inhalt:** Spec § 4.8 (`NS-PROBE` inkl. E11, `NS-PUSH`, `NS-BASIS`, `NS-MERGE`) und § 4.9 (`NS-ANSAGE`). Fixture: echtes Repo mit bare-`origin`, `refs/remotes/origin/HEAD` → `main`, PR-Branch `feat`.

**Tests** (Hook-Prozess `fix-findings bash` bzw. `feature-file bash`, aktive Marke, ohne Mock):
- „Probe-Rücknahme bei Änderung gesperrt“ – mit geänderter `a.txt`: `git checkout -- a.txt`, `git checkout a.txt`, `git checkout HEAD -- .`, `git restore a.txt`, `git restore --source HEAD a.txt`, `git reset --hard`, `git checkout -f feat`, `git stash`, `git clean -fd` (nur mit unversionierter Datei) gesperrt; dieselben ohne Änderung bzw. `git restore --staged a.txt` frei: der Fix ginge mit der Probe verloren / Fehlblock.
- „git-Timeout in NS-PROBE blockt“ – ein `git` im `PATH`, das schläft (wie TF1 `test_subagent_bash.py:570-577` Spion, `:597-603` Timeout; Systemgrenze Kindprozess) → `NS-HOOK`, Exit 2: ein Timeout ließe die Rücknahme durch.
- „Force-Push gesperrt“ – `-f`, `--force`, `--force-with-lease`, `--force-with-lease=feat:abc`, `--force-if-includes`, `origin +feat`: überschriebe fremde Commits.
- „Commit auf Default-Branch gesperrt“ – auf `main`: `commit -m x`, `merge feat`, `cherry-pick <sha>`, `revert <sha>`; Rückfall ohne `origin/HEAD` mit lokalem `main`: Fix landete auf `main`.
- „Merge-Rückfrage“ – `gh pr merge 12 --squash` → `ask` mit `NS-MERGE`.
- „Branch-Arbeit frei“ – auf `feat`: `commit`, `git pull --ff-only`, `git push`, `git checkout feat`, `git switch feat`: Fehlblock beim Arbeiten auf dem PR-Branch (die wörtlich vorgeschriebenen Befehle prüft Task 7).
- „feature-file fragt nach“ – `git commit -m x`, `git push`, `gh pr create` → `ask` mit `NS-ANSAGE`; `git commit` im Wegwerf-Repo frei.

- [ ] Tests (rot), Prüfer, grün.
- [ ] Commit `feat(hooks): Wächter für fix-findings und feature-file`.

### Task 6: Frontmatter, Skilltexte, README, Pfadtest (Impl-M, sonnet-high)

**Files:** Modify `auto-feature/SKILL.md`, `pr-review-loop/SKILL.md`, `fix-findings/SKILL.md`, `feature-file/SKILL.md`, `architektur-rat/SKILL.md`, `README.md`, `auto-feature/hooks/test_hookpfade.py`, `auto-feature/hooks/frontmatter.py` (Feld `once`, nur `true`; gequoteter Matcher `"*"`), `auto-feature/hooks/test_briefing_befehle.py` (neue Stücke mit `git`/`cd`/`rm` aus den Sätzen mit Regel-ID einstufen, Hauptsession-Befehle als „nicht (Hauptsession, prüft `test_hauptsession_befehle.py`)“; der Test läuft im Task).

**Inhalt:** `hooks:`-Blöcke nach Spec § 4.1; Prosa nach § 4.10 (Sätze mit Regel-ID, Start-/Endbefehle an den Stellen aus § 4.2 und § 4.10, Lesehinweis an allen genannten Stellen, `ROLLEN`-Verweis und `Recherche`); README; Pfadtest nach § 4.11. Bestehende Tests in `security-audit/scripts/test_skill_text.py`, die `pr-review-loop`/`fix-findings` lesen, müssen grün bleiben (gezielt: `cd security-audit && python3 -m pytest -q scripts/test_skill_text.py`).

**Tests:** „Skill-Hooks vollständig und richtig verdrahtet“ (Repo-Dateien, ohne Mock; Erweiterung von `test_hookpfade.py`, vergleicht das ganze Hook-Dict je Eintrag wie `test_hookpfade.py:97`) – ein fehlender Modus, ein fremder Skillname im Befehl, `onFailure: block` oder `once: true` am falschen Eintrag (am `bash`-Eintrag schaltete es den Wächter nach dem ersten Aufruf ab) ließe einen Wächter still ausfallen bzw. die CLI den Skill ohne Hooks laden. Der in Spec § 4.11 genannte Formtest für `ROLLEN`/`PRAEFIX` entfällt als Dublette: Eine Umformung macht Task 2 „korrekte Aufrufe frei“ rot (`NS-HOOK`).

- [ ] Frontmatter und Text, Pfadtest (rot → grün), `test_skill_text.py` grün.
- [ ] Commit `feat(skills): Wächter-Hooks und Lauf-Marke in den Workflow-Skills`.

### Task 7: Vorgeschriebene Befehle der Hauptsession (Impl-V, sonnet-xhigh)

**Files:** Create `auto-feature/hooks/test_hauptsession_befehle.py`.

**Inhalt:** Spec § 4.12, Muster `test_briefing_befehle.py` (TF1). Findet der Test einen vorgeschriebenen Befehl, den ein Wächter blockt, ist das ein Befund an Task 3–5 bzw. am Skilltext, keine Einstufung als „nicht“.

**Tests:** „vorgeschriebene Befehle der Hauptsession“ (Repo-Dateien + Hook-Prozess je Skill mit aktiver Startmarke, echtes Fixture-Repo mit `origin`, ohne Mock) – ein Wächter blockt einen Schritt, den der Skill vorschreibt, oder ein neuer Befehl im Text bleibt ungeprüft.

- [ ] Test schreiben, alle Stücke einstufen, grün.
- [ ] Commit `test(hooks): vorgeschriebene Befehle der Hauptsession gehen durch die Wächter`.

### Task 8: Live-Probe der Skill-Hooks (Impl-M, sonnet-high)

**Files:** Create `auto-feature/evals/hooks/live_probe_skill.py`, `auto-feature/hooks/test_live_probe_skill_auswertung.py`.

**Inhalt:** Spec § 4.13; Aufbau wie TF1 `live_probe.py` (Umgebung wie `run_eval`, `--trocken` zeigt Befehl und umgeschriebene Pfade, Auswertung nur aus `tool_result`, Aufräumen des Sitzungsordners). Läuft nicht in der Suite.

**Tests:** „Skill-Probe wertet nur Tool-Ergebnisse“ (öffentliche Auswertungsfunktion des Probe-Moduls mit aufgezeichneten Ereignislisten, ohne Mock) – ein Agententext mit `NS-ROLLE` ohne passendes `tool_result` ergäbe „bestanden“, ein fehlender Schritt nicht „nicht auswertbar“.

- [ ] Test (rot), Probe-Skript, grün; `--trocken` einmal ausführen. Der echte Lauf (alle Schritte bestanden, `add`-Eintrag `Hook-Probe`) gehört zur Verifikation der Hauptsession.
- [ ] Commit `test(hooks): Live-Probe der Skill-Hooks`.

## PR-Body und Abschlussbericht

Abweichungen E3 (gemischtes Fehlerverhalten statt `onFailure: block`), E5 (`Recherche`), E6 (Memory-Ordner), E10 (Positivlisten), E11 (`NS-PROBE` erweitert), E12 (Ende der `fix-findings`-Marke); `[Ops]`: globale `CLAUDE.md` Lesehinweis; Grenzen § 8 (`security-audit` bis TF4, `$N`-Verdacht); Live-Probe per `agent-stats.py add`, Rolle `Hook-Probe`.

## Verlauf Plan-Review-H R1 (1/7/9, gekoppelt 1)

Alle angenommen: B1 Folge-Skill-Regel gestrichen (Spec § 12); W1 entfällt damit; W2 `once` ersetzt beendete/abgelaufene Marken (Test in Task 1); W3 Fehlertests in die Tasks mit Prüfer verschoben (2 agent, 3 edit, 4 bash); W4 Umleitungs-Tripel; W5 Tests für `skill`-Modus und Endbefehl; W6 `HOME` in `NS_HOOK_ECHT`, `/dev/null` und `mktemp` in Task 4; W7 Dubletten zu Task 7 gestrichen; Klein: D10-Test über `verlange_daten` (gekoppelt, Merkmal 4) und mit relativem Pfad, DoD-Verweise, `frontmatter.py` nach Task 6, `schreibziele` ohne `Kontext`, TF1-Kettenlogik unverändert, nur Ausgabe-Umleitungen, `HOME` in Modultests, abgelaufene Marke für `once`.

## Verlauf Plan-Review-H R2 (0/4/11, gekoppelt 0)

Alle angenommen: W1 „ohne Marke“ erwartet Exit 0 ohne Ausgabe; W2 `test_briefing_befehle.py` in Task 6; W3 § 4.3 Punkt 2, Regelwort und `ask` nach Task 4; W4 Start/Ende-frei neben unlesbarer Marke; Klein: TF1-Fall `> log; rm -rf x`, `agent_id` mit `once`, Dubletten gestrichen (Task-1-Assertion, `ROLLEN`-Formtest), `once` am falschen Eintrag, Files, `schreibziele` in `hauptsession.py`, `TMPDIR` außerhalb `NS_HOOK_ECHT`, DoD D4 → Task 7, Spec § 3, Live-Probe in der Verifikation, Zeilenbelege.
