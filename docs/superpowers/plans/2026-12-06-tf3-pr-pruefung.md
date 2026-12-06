# TF3 PR-Prüfung und Agent-Typ per Skript – Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `gh pr create` im `auto-feature`-Lauf wird vor dem Absenden per Skript geprüft (Binär-Check, Body, „Tests im Diff“, DoD), `agent-stats.py typ` liefert Agent-Typ und Rolle, und Branch-Namen mit „-f“ werden beim Anlegen gesperrt.

**Architecture:** Logik in `auto-feature/hooks/prpruefung.py` (Python 3.9, Standardbibliothek), dünne CLI `auto-feature/scripts/pr-check.py`; `hauptsession.py` bekommt die Modi `pr` (Bash) und `worktree` (`EnterWorktree`) sowie `NS-BRANCH` im `bash`-Prüfer von `auto-feature`. `typ` ist ein Unterbefehl von `agent-stats.py`.

**Tech Stack:** Python 3.9 (`/usr/bin/python3`) für Hooks und `pr-check.py`, `python3` für `agent-stats.py` (muss unter 3.9 parsebar bleiben), unittest, git.

**Spec:** `docs/superpowers/specs/2026-12-06-tf3-pr-pruefung-design.md` (Stand nach Plan-Review R2). Jeder Implementierer liest die dort genannten Abschnitte; der Plan wiederholt die Spec nicht.

## Global Constraints

- Hooks und `pr-check.py`: nur Standardbibliothek, lauffähig unter `/usr/bin/python3` 3.9; keine `X | None`-Annotationen ohne `from __future__ import annotations`, kein `match`.
- `agent-stats.py` bleibt unter 3.9 parsebar (`hauptsession.py:87` parst es per `ast`); `ROLLEN` bleibt ein Literal aus Strings.
- Regel-IDs wörtlich: `NS-PR`, `NS-BRANCH`, `NS-HOOK`, `NS-MARKE`. Meldungsform wie TF2: `<was> (<Ort>). Stattdessen: <Ersatz>.`
- Ausgabezeile der Zählung wörtlich: `Test +<t> · Code +<c> · Verhältnis <v>` (`%.1f`, bei Code +0 `–`).
- Frontmatter `auto-feature`: `pr` mit `timeout: 30`, `onFailure: continue`; `worktree` mit `matcher: "EnterWorktree"`, `timeout: 10`, `onFailure: continue`.
- Modus `pr`: `GitLaeufer` mit Budget 25 s und Grenze je git-Aufruf = Restbudget.
- Tests: `/usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'`; `agent-stats`-Tests `python3 -m unittest discover -s auto-feature/scripts -p 'test_*.py'` nur in Task 5. Tests setzen `HOME` auf Testordner (Helfer `hooktest_hilfe.py`).
- Keine Namen privater Repos oder Kunden in Code, Tests, Commits.

## DoD-Abdeckung

- TF3-D1 [Test] → Task 2, Tests „vollständiger PR frei“ und „jede Abweichung genannt“; Task 3, Tests „Body-Quellen frei“, „unlesbarer Body blockt“, „Draft blockt“.
- TF3-D2 [Test] → Task 1, Test „zaehle gleich awk“.
- TF3-D3 [Test] → Task 4, Tests „Branch mit -f blockt beim Anlegen“, „ohne Anlage oder ohne -f frei“, „EnterWorktree“.
- TF3-D4 [Test] → Task 5, Test „typ gleich Prosa-Tabelle“.
- TF3-D5 [Code] → Task 6, Code (Task-Review liest den Diff von `auto-feature/SKILL.md`).

## Review Focus

Feste Checkliste:
1. Sperren mit Wartenachweis: trifft nicht zu – TF3 bringt keine Sperre (Marken-Dateien sind aus TF2 und unverändert).
2. Werte an Prisma/PostgreSQL: trifft nicht zu – keine DB.
3. Transaktions-Timeouts: trifft nicht zu – keine DB-Transaktion.
4. Org-/Owner-Scope: trifft nicht zu – keine mandantenfähigen Daten.
5. Testaufbau mit genug Quellen: trifft zu → Task 2 – der DoD-Abgleich liest Marken aus einem File mit mehreren TFs; das Fixture-Feature-File enthält neben `TF3` auch `TF2`- und `TF3a`-Marken, die nicht verlangt werden dürfen (Test „vollständiger PR frei“).
6. Uhrsprung und Uhrwahl: trifft nicht zu – das Zeitbudget nutzt schon `time.monotonic` (`hookbasis.py:227`), keine Sperre.

TF-spezifisch:
7. **Der Modus `pr` darf keinen anderen Bash-Befehl stören** (Vorfilter vor Markenzugriff; Start/Ende, kaputte Marke): Task 3, Test „ohne gh pr create kein Markenzugriff“; Task 6, Lauf aller vorgeschriebenen Befehle durch `pr`.
8. **Heredoc ohne Quotes mit Expansion** muss unlesbar sein, nicht wörtlich geprüft: Task 3, Test „unlesbarer Body blockt“.
9. **Erster Treffer bei „Tests im Diff“**, Erwähnungen ohne Wert stören nicht: Task 2, Fixture-Body von „vollständiger PR frei“ enthält die Reasoning-Weg-Zeile vor dem Wert nicht, aber danach; „jede Abweichung genannt“ hat einen falschen ersten Wert.
10. **NS-BRANCH darf lesende und Upstream-Optionen nicht sperren**: Task 4, Test „ohne Anlage oder ohne -f frei“.
11. **Fail-closed nur für `gh pr create`**: Task 3, Tests „git nicht startbar“ und „unzerlegbarer Befehl im Modus pr still“.
12. **git-Fehler bei der Zählung** dürfen nie als `Test +0 · Code +0` durchgehen: Task 1, Test „git-Fehler Exit 2“; Task 2, Test „origin/<basis> fehlt“.

## Effort und Rollen (Messphase Implementierer; TF3 ungerade → Reviews opus-xhigh)

| Task | Rolle | Typ |
|---|---|---|
| 1 | Impl-V T1 | sonnet-xhigh |
| 2 | Impl-M T2 | sonnet-high |
| 3 | Impl-V T3 | sonnet-xhigh |
| 4 | Impl-M T4 | sonnet-high |
| 5 | Impl-V T5 | sonnet-xhigh |
| 6 | Impl-M T6 | sonnet-high |
| 7 | Impl-V T7 | sonnet-xhigh |

Task-Reviews: `sonnet-high` (keine Sperren, keine Migrationen).

---

### Task 1: Zählung, Binär-Check und `pr-check.py zaehle`

**Files:**
- Create: `auto-feature/hooks/prpruefung.py`
- Create: `auto-feature/scripts/pr-check.py`
- Modify: `auto-feature/hooks/hookbasis.py:222-245` (`GitLaeufer.__init__(self, budget_s: float = 7.0, je_aufruf_s: float = 5.0)`; `_lauf` nutzt `min(self._je_aufruf_s, Rest)`)
- Test: `auto-feature/hooks/test_prpruefung_zaehle.py`

**Interfaces:**
- Produces: `prpruefung.diff_zaehlung(laeufer: GitLaeufer, repo: str, basis: str) -> str` (die Zeile `Test +… · Code +… · Verhältnis …`); `prpruefung.binaer_dateien(laeufer, repo, basis) -> list` (Pfade, bei Umbenennung der neue); `prpruefung.neuer_laeufer() -> GitLaeufer` (Budget 25, je Aufruf 25). Beide rechnen gegen `origin/<basis>...HEAD`, mit `git diff --numstat -z` (Zählung zusätzlich `--no-renames`), Spec § 4.4 Nr. 4, § 4.5. Ein git-Exit ≠ 0 (`GitLaeufer` wirft dann nicht, `hookbasis.py:242-252`) wirft `prpruefung.GitFehler(meldung)`; nie eine leere Zählung.
- Produces: CLI `pr-check.py zaehle --basis <b> [--repo <pfad>]` (Standard `--repo .`): Zeilen `BINÄR: <datei>` je Binärdatei oder `Binär-Check: leer`, danach die Zählzeile; Exit 0; Bedienfehler und `GitFehler` Exit 2 mit Meldung auf stderr. `pr-check.py` fügt `../hooks` in `sys.path` ein und importiert `prpruefung`; `__main__`-Schutz.

Tests: „zaehle gleich awk“ (CLI `pr-check.py zaehle` unter `/usr/bin/python3`, Fixture-Repo mit bare-`origin`, ohne Mock; Orakel: der awk-Befehl aus `SKILL.md:304` wörtlich als Konstante im Test, auf demselben Repo ausgeführt) – Portierung weicht von der Zusage ab (Regelreihenfolge, Anker, Groß-/Kleinschreibung, Rundung `0.25` → `0.2`, Code +0 → `–`); Fixture-Stände: (a) `src/a.py`, `tests/test_a.py`, `tests/prüf.py` (Nicht-ASCII, fängt fehlendes `-z`), `vite.config.ts`, `README.md`, `x.PY`, `pkg/b_test.go`, `conftest.py`, Umbenennung `src/alt.py` → `tests/alt.py`, eine neue und eine umbenannte und geänderte Binärdatei (Umbenennung im Diff vor der Binärdatei); (b) nur Testdateien; (c) Testzeilen : Codezeilen = 1 : 4 (Rundung `0.25` → `0.2`). „Binär-Check meldet Binärdatei“ (dieselbe Ebene, Fixture (a)) – eine Datei mit NUL-Byte erscheint nicht als `BINÄR:` (bei Umbenennung mit neuem Namen) und bliebe im Review unsichtbar; Gegenfall ohne Binärdatei → `Binär-Check: leer`. „git-Fehler Exit 2“ (dieselbe Ebene) – `zaehle --basis fehlt` → Exit 2, keine Zählzeile – leere Zählung ginge als `Test +0 · Code +0` in den Body.

- [ ] **Step 1:** Fixture-Helfer im Test (bare-`origin`, Basis-Commit gepusht, Feature-Commit lokal) und Test „zaehle gleich awk“ mit beiden Ständen schreiben; awk-Ausgabe und `pr-check.py`-Zählzeile müssen gleich sein.
- [ ] **Step 2:** Test „Binär-Check meldet Binärdatei“ schreiben.
- [ ] **Step 3:** Laufen lassen: `/usr/bin/python3 -m unittest auto-feature/hooks/test_prpruefung_zaehle.py` → FAIL (Skript fehlt).
- [ ] **Step 4:** `GitLaeufer`-Parameter, `prpruefung.diff_zaehlung`, `binaer_dateien`, `neuer_laeufer` und `pr-check.py zaehle` umsetzen. Regex und Reihenfolge exakt nach Spec § 4.5 (awk-Regex groß/klein unterschieden).
- [ ] **Step 5:** Hook-Suite laufen lassen → alles grün.
- [ ] **Step 6:** Commit `feat(auto-feature): pr-check zaehlt Tests im Diff und Binärdateien (TF3-D2)`.

### Task 2: Body-Prüfung und Modus `pr` mit `--body-file`

**Files:**
- Modify: `auto-feature/hooks/prpruefung.py`
- Modify: `auto-feature/hooks/hauptsession.py` (`MODI`, `PRUEFMODI["auto-feature"]`, `PRUEFER[("auto-feature", "pr")]`, `_lauf`)
- Modify: `auto-feature/SKILL.md:7-39` (Frontmatter-Eintrag `pr`)
- Modify: `auto-feature/hooks/test_hookpfade.py:38-67` (Pin auf den neuen Eintrag, Kommentar „continue überall“ bleibt richtig)
- Test: `auto-feature/hooks/test_hauptsession_pr.py`

**Interfaces:**
- Consumes: Task 1 (`diff_zaehlung`, `binaer_dateien`, `neuer_laeufer`).
- Produces: `prpruefung.Pruefung = namedtuple("Pruefung", "abweichungen hinweise")` (Listen von Strings); `prpruefung.pruefe(laeufer, repo: str, basis: str, body: str, feature_pfad: Optional[str], draft: bool) -> Pruefung` (Prüfungen Spec § 4.4 Nr. 1–7, Feature-File erst nach dem TF-Fund lesen, fehlt es → Abweichung nach Spec § 4.2; `feature_pfad=None` → Hinweis „DoD nicht geprüft“); `prpruefung.default_basis(laeufer, repo) -> Optional[str]` (nur aus `origin/HEAD`, ohne Rückfall auf `main`/`master`; None → Abweichung „Basis nicht bestimmbar: `--base` angeben“); `GitFehler` in `pruefe` → Abweichung mit der Meldung (z. B. `origin/<basis>` fehlt lokal, Spec § 4.4 Nr. 2); `hauptsession.pruefe_pr(eingabe, kontext) -> list` mit `Ergebnis`-Art `"hinweis"` zusätzlich zu `block`/`frage`.
- Modus `pr` in `_lauf`: Vorfilter vor `aktive_marke` (Zerlegung, Teilbefehl `gh` mit `_gh_kopf == ("pr", "create")`; sonst `return 0`), dann Marke wie heute; Feature-File nur über `marke.verlange_daten(eingabe, "auto-feature", "feature_file")` (nie `None` an `pruefe` aus dem Hook); `Kontext.laeufer = prpruefung.neuer_laeufer()`; `prpruefung` erst hier importieren. Hinweise ohne Block → stdout `{"systemMessage": "<hinweise>"}`, Exit 0. In diesem Task nur die Quelle `--body-file <pfad>`/`-F <pfad>`; Basis aus `--base`/`-B` oder `default_basis`.

Tests: alle als Hook-Prozess `hauptsession.py auto-feature pr` (`starte_haupt`), aktive Marke mit `daten={"feature_file": <fixture>}` (`marke_setzen`), Fixture-Repo mit bare-`origin`, Branch `skills/x`, Body-Datei unter `$TMPDIR` des Tests, Fixture-Feature-File mit `### TF2: …` (`**TF2-D1**`), `### TF3: …` (`**TF3-D1**`, `**TF3-D2**`, eine Zeile `- ~~**TF3-D8**~~`, eine Zeile `- **TF3-D9** gestrichen`) und `### TF3a: …` (`**TF3a-D1**`), ohne Mock.
„vollständiger PR frei“ (TF3-D1) – ein korrekter Body (Herkunft, `## DoD` mit `- [x] TF3-D1 …` und offenem `- [ ] TF3-D2 …`, Zählzeile, danach Reasoning-Weg mit „Tests im Diff: Verhältnis wie im PR-Body“ und „was gebaut wurde“ mit `TF2-D10`) würde gesperrt; Erwartung `(0, "", "")`.
„jede Abweichung genannt“ (TF3-D1) – Branch `skills/x-fix`, Binärdatei im Diff, erste Zeile `Herkunft: manuell`, erst ein falscher, danach der richtige Zählwert, `TF3-D2` fehlt: Exit 2, stderr enthält `NS-PR` und je eine Meldung zu Branch, `BINÄR`, Herkunft, „Tests im Diff“ (mit beiden Werten) und `TF3-D2` – Meldung verschweigt Abweichungen, die Hauptsession bessert in mehreren Runden nach. Zweiter subTest: Body ohne jede Zählzeile und `TF3-D2` nur in der Prosa (keine Checkbox) → Meldungen „fehlt“ und `TF3-D2`.
„ohne ## DoD keine Vorgänger-ID“ – Body ohne `## DoD`, aber mit `TF2-D10` im Text: Exit 2 mit „Abschnitt `## DoD` fehlt“ – Rückfall auf den ganzen Body prüfte das falsche TF.
„Feature-File ohne IDs: Hinweis“ – Feature-File ohne `TF3`-Marken: Exit 0, stdout `systemMessage` mit „nicht geprüft“ – älterer Lauf wäre ohne Ausweg gesperrt.
„Feature-File fehlt: NS-PR“ – `feature_file` zeigt auf eine fehlende Datei: Exit 2 mit `NS-PR` und „Startbefehl“, nicht `NS-HOOK` – Lauf bliebe ohne Ausweg außer dem Endbefehl.
„ohne Startdaten NS-MARKE“ – `marke_setzen(daten=None)`, vollständiger Body: Exit 2 mit `NS-MARKE` – PR aus einer schwachen Marke ginge ohne DoD-Prüfung durch (TF2-D10).
„origin/<basis> fehlt“ – `--base gibtsnicht`: Exit 2 mit `NS-PR` und „fehlt lokal“ – leere Zählung würde als korrekt angenommen.

- [ ] **Step 1:** Fixture-Helfer und die fünf Tests schreiben.
- [ ] **Step 2:** Laufen lassen → FAIL (unbekannter Modus `pr`).
- [ ] **Step 3:** `prpruefung.pruefe`, `default_basis`, `hauptsession.pruefe_pr`, Modus `pr` in `_lauf`, Frontmatter-Eintrag und Pin in `test_hookpfade.py` umsetzen.
- [ ] **Step 4:** Hook-Suite → grün.
- [ ] **Step 5:** Commit `feat(auto-feature): Hook prüft PR-Body vor gh pr create (TF3-D1)`.

### Task 3: Body-Quellen, unlesbare Bodies, Draft, Fehlerverhalten, `pr-check.py pruefe`

**Files:**
- Modify: `auto-feature/hooks/shellzerlegung.py` (neuer Einstieg, `zerlege()` unverändert)
- Modify: `auto-feature/hooks/hauptsession.py` (`pruefe_pr`, `_fehler`)
- Modify: `auto-feature/scripts/pr-check.py` (Unterbefehl `pruefe`)
- Test: `auto-feature/hooks/test_hauptsession_pr.py`, `auto-feature/hooks/test_prpruefung_zaehle.py` (CLI-Fall)

**Interfaces:**
- Consumes: Task 2 (`prpruefung.pruefe`, `pruefe_pr`).
- Produces: `shellzerlegung.zerlege_mit_text(befehl, cwd, env) -> Zerlegung`, `Zerlegung = namedtuple` mit `.befehle` (wie `zerlege`) und `.cat_heredoc(roh_wort: str) -> Optional[str]`: Ist `roh_wort` (ein Eintrag aus `Befehl.args_roh`) genau eine Substitution `$(cat <<…)` mit einem Heredoc, liefert es den Körper (gequotetes Ende wörtlich; ungequotet nur ohne `$`/Backtick-Expansion), sonst None.
- Body-Quellen und „unlesbar“ nach Spec § 4.3 vollständig, inkl. pflag-Formen (`-b<text>`, `-F<pfad>`, Bündel `-dB main`, `--draft=<bool>`), `-R`/`--head` nach § 4.4 Nr. 2.
- Vorfilter: `_gh_kopf` ∈ `{("pr", "create"), ("pr", "new")}`, ein unbestimmtes Wort (`None`) im Kopf hinter `gh` zählt als Treffer und ist unlesbar (wie `hauptsession.py:815`); ein Fehler der Zerlegung im Vorfilter (`NichtZerlegbar` und `Blockiert("NS-HOOK")` bei zu tiefer Verschachtelung) → Exit 0 ohne Ausgabe (`bash` meldet beides schon).
- Repo-Verzeichnis = `befehl.verz`; ist es None → `NS-PR` „Verzeichnis nicht bestimmbar“.
- `NS-HOOK`-Text im Modus `pr` nennt den Handaufruf `pr-check.py pruefe --basis <b> --body-file <f> --feature-file <pfad>`.
- Fehlerverhalten: `zustand["pr_create"] = True` nach dem Vorfilter; `_fehler` sperrt im Modus `pr` mit `NS-HOOK`, wenn `sitzung` gesetzt und `pr_create` wahr ist (Spec § 4.2).
- CLI: `pr-check.py pruefe --basis <b> --body-file <f> [--feature-file <pfad>] [--draft] [--repo <pfad>]`: Abweichungen je Zeile auf stdout, Exit 0 ok (`pr-check: ok` plus Hinweise), 1 Abweichungen, 2 Bedienfehler.

Tests: Hook-Prozess wie Task 2, ohne Mock.
„Body-Quellen frei“ (TF3-D1) – `--body <text>`, `-b<text>`, `--body=<text>`, `--body "$(cat <<'EOF' … EOF)"`, `-F <f>` und `cd <repo> && gh pr create --body-file body.md` (Eingabe-`cwd` außerhalb von `<repo>`, Body-Pfad relativ zu `<repo>`) mit vollständigem Body: je subTest `(0, "", "")` – eine Quelle wird nicht gelesen und blockt jeden korrekten PR.
„unlesbarer Body blockt“ (TF3-D1) – je subTest Exit 2 mit `NS-PR` und `--body-file`-Hinweis: kein Body; `--body-file -`; Datei fehlt; `--body x --body-file f`; `cat > f <<'EOF' … EOF && gh pr create --body-file f`; ungequoteter Heredoc mit `$VAR`; `--fill`, `-f`, `-w`, `--template t` je zusätzlich zu einem sonst vollständigen `--body-file f` (sonst prüfte der Fall nur „kein Body“); `gh pr "$S" …` (unbestimmtes Wort im Kopf); `cd "$X" && gh pr create --body-file body.md` (Verzeichnis nicht bestimmbar) – ein ungeprüfter oder alter Body ginge durch.
„Draft blockt“ (TF3-D1) – `--draft`, `-dB main`, `--draft=1` → Exit 2 mit „nie Draft“; `--draft=false` mit vollständigem Body → frei – Draft-PR entgeht dem Review-Ablauf.
„-R und fremder --head blocken“ – `-R owner/repo`, `--head andere`, losgelöstes HEAD → Exit 2 „nicht bestimmbar“ bzw. „losgelöst“ – Prüfung rechnete gegen den falschen Branch. Dazu `gh pr new` (Alias) mit unvollständigem Body → Exit 2 – der Alias ginge ungeprüft durch.
„ohne Marke oder nach Ende frei“ – unvollständiger Body, keine Marke bzw. Marke mit `ende`: `(0, "", "")` – `feature-file`-PR nach dem Lauf würde gesperrt.
„ohne gh pr create kein Markenzugriff“ – Marke unlesbar (`{müll`), Befehl `ls`: `(0, "", "")` – jeder Bash-Aufruf bekäme eine zweite `NS-HOOK`-Meldung.
„git nicht startbar“ – `PATH` ohne git (`env={"PATH": <leerer Ordner>}`), aktive Marke: `gh pr create --body-file f` → Exit 2 mit `NS-HOOK` – ein Fehler der Prüfung ließe den PR still durch.
„unzerlegbarer Befehl im Modus pr still“ – aktive Marke, `gh pr create --body "x` (offenes Quote) → `(0, "", "")` – zweite `NS-HOOK`-Meldung neben `bash` bzw. Meldung in jeder Session nach dem Lauf (der Vorfilter endet bei Zerlegungsfehlern mit Exit 0 ohne Ausgabe; `bash` sperrt `gh` dann über das Regelwort).
„pr-check pruefe Exit-Codes“ (CLI, Repo-Stand (b) aus Task 1, ohne Binärdateien) – vollständiger Body Exit 0 `pr-check: ok`, Body mit falscher Herkunft Exit 1 – Handaufruf meldet Erfolg trotz Abweichung. `pr-check.py` bildet `GitFehler` und `Blockiert` aus `GitLaeufer` (git fehlt, Timeout) auf Exit 2 ab, nie auf 1 oder einen Traceback.

- [ ] **Step 1:** Tests schreiben, laufen lassen → FAIL.
- [ ] **Step 2:** `zerlege_mit_text` umsetzen (Körper aus `_Lauf.store`; bestehende Tests von `zerlege` bleiben grün).
- [ ] **Step 3:** Quellen, „unlesbar“, Draft, `-R`/`--head`, Fehlerverhalten und CLI `pruefe` umsetzen.
- [ ] **Step 4:** Hook-Suite → grün.
- [ ] **Step 5:** Commit `feat(auto-feature): PR-Prüfung liest Body aus allen Quellen, blockt Unlesbares und Drafts (TF3-D1)`.

### Task 4: `NS-BRANCH` für Bash und `EnterWorktree`

**Files:**
- Modify: `auto-feature/hooks/hauptsession.py` (neuer `pruefe_branch_bash`, kombiniert mit `pruefe_code_bash` im Prüfer `("auto-feature", "bash")`; Modus `worktree` mit `pruefe_branch_worktree`)
- Modify: `auto-feature/SKILL.md:7-39` (Frontmatter-Eintrag `worktree`), `auto-feature/hooks/test_hookpfade.py` (Pin)
- Test: `auto-feature/hooks/test_hauptsession_branch.py`

**Interfaces:**
- Consumes: `_git_orte`, `_git_art`, `_buendel`, `_positionale` (TF2) für Ort, Wegwerf-Ausnahme und Optionen.
- Produces: `pruefe_branch_bash(eingabe, kontext) -> list`, `pruefe_branch_worktree(eingabe, kontext) -> list`; Regel `NS-BRANCH`, Formen und Ausnahmen exakt nach Spec § 4.7 (Liste und Grenzen § 8). `worktree add <pfad>` prüft `refs/heads/<basename>` per `kontext.laeufer`. git (Ort, Wegwerf-Art, Ref) wird nur für Befehle aufgerufen, die nach den Argumenten einen Branch anlegen und deren Name „-f“ enthält oder unbestimmbar ist; alle übrigen git-Befehle starten keinen Kindprozess.

Tests: Hook-Prozess, aktive Marke, Fixture-Repo (`echtes_repo`) mit bare-`origin` und einem Branch `vorhanden-f` sowie `origin/r-f`, ohne Mock.
„Branch mit -f blockt beim Anlegen“ (TF3-D3) – je subTest Exit 2 mit `NS-BRANCH`: `checkout -b a-f`, `checkout -qb a-f`, `switch -c a-f`, `switch --orphan a-f`, `worktree add -b a-f ../w`, `worktree add ../w2 -b a-f` (Form aus `superpowers:using-git-worktrees`), `worktree add ../neu-f`, `branch a-f`, `branch -m alt a-f`, `branch --copy alt a-f`, `checkout -t origin/r-f`, `checkout -b "$N"` (unbestimmbar) – ein Branch mit „-f“ entsteht und ein lokaler Wrapper hält spätere Pushes für Force.
„ohne Anlage oder ohne -f frei“ (TF3-D3) – je subTest `(0, "", "")`: `checkout -b skills/abc`, `branch -d x-f`, `branch --unset-upstream x-f`, `branch -u origin/x x-f`, `branch --list '*-f*'`, `worktree add ../w-f HEAD`, `worktree add ../vorhanden-f`, `checkout -b a-f` im Wegwerf-Repo – Fehlblock auf vorgeschriebene oder harmlose Befehle.
„EnterWorktree“ (TF3-D3) – Modus `worktree`: `{"name": "fx"}` → Exit 2 `NS-BRANCH`; `{"name": "abc"}` → frei; `{"path": "/x/y-f"}` → frei; `{}` → Exit 2 mit „`name` angeben“; ohne Marke `{"name": "fx"}` → frei – falsche Ableitung oder Zufallsname mit „-f“.

- [ ] **Step 1:** Tests schreiben, laufen lassen → FAIL.
- [ ] **Step 2:** `pruefe_branch_bash`, `pruefe_branch_worktree`, Modus `worktree`, Frontmatter und Pin umsetzen.
- [ ] **Step 3:** Hook-Suite → grün.
- [ ] **Step 4:** Commit `feat(auto-feature): NS-BRANCH sperrt Branch-Namen mit -f (TF3-D3)`.

### Task 5: `agent-stats.py typ`

**Files:**
- Modify: `auto-feature/scripts/agent-stats.py` (Unterbefehl `typ`, Funktion `typ_fuer(args) -> dict`)
- Test: `auto-feature/scripts/test_agent_stats.py`

**Interfaces:**
- Produces: CLI `agent-stats.py typ <rolle> …` mit Argumenten, Ausgabezeile, Pflichtargumenten, Exit-2-Fällen und Entscheidungstabelle exakt nach Spec § 4.6 (inkl. E4-Festlegungen, Task-ID unverändert im Namen).

Tests: CLI als Kindprozess (wie die übrigen `test_agent_stats.py`-Tests), ohne Mock.
„typ gleich Prosa-Tabelle“ (TF3-D4) – Testdaten aus `SKILL.md:174`, `:195-214` des Basis-Stands abgeschrieben (nicht aus dem Code), je Zeile der Tabelle in Spec § 4.6 mindestens ein Fall, darunter `TF2a`, `T2a`, `T1+T2`, `--kontext 250000` und `250001`, `Impl-M` mit und ohne `sperre`; zusätzlich je Ausgabe: erstes Wort der Rolle ∈ `ROLLEN` (per `ast` gelesen) – falscher Typ (Kosten oder Effort-Messung verfälscht) oder eine Rolle, die `NS-ROLLE` sperrt.
„typ Widerspruch Exit 2“ – `typ impl --task T1 --tf TF3 --mechanisch --bereiche db` → Exit 2 – mechanische Einstufung mit DB liefe auf `sonnet-high`.

- [ ] **Step 1:** Tests schreiben, laufen lassen → FAIL.
- [ ] **Step 2:** `typ` umsetzen (ohne 3.10-Syntax).
- [ ] **Step 3:** `python3 -m unittest discover -s auto-feature/scripts -p 'test_*.py'` und Hook-Suite → grün.
- [ ] **Step 4:** Commit `feat(auto-feature): agent-stats typ liefert Agent-Typ und Rolle (TF3-D4)`.

### Task 6: Prosa und Befehlstests

**Files:**
- Modify: `auto-feature/SKILL.md` (Binär-Check `:286-287`, PR-Body `:291-302` mit Pflicht-Überschrift `## DoD`, „Tests im Diff“ `:304`, Effort-Regel `:174`, `:195-214`, Branch-Regel `:307`, Satz zu wiederholtem `NS-HOOK`), `README.md` (Regel-IDs `NS-PR`, `NS-BRANCH`, Modi `pr`, `worktree`; `:22`), `agents/opus-high.md`, `agents/opus-xhigh.md`, `agents/sonnet-high.md`, `agents/sonnet-xhigh.md` (Zeile 3, nur der `auto-feature`-Teil)
- Modify: `auto-feature/hooks/test_hauptsession_befehle.py` (`:84-87`, `:114`, `REGELWORT` `:282` um `pr-check\.py`, Lauf `:367ff`), `auto-feature/hooks/test_briefing_befehle.py` (`:67-70`, Sammler)

**Interfaces:**
- Consumes: alle CLI-Aufrufe aus Task 1, 3, 5 im Wortlaut.
- Prosa nach Spec § 4.9, mit dem E4-Satz (Festlegungen der Effort-Regel) und dem Hinweis, den Body per Heredoc oder `--body-file` zu übergeben (ein `--body` mit `$` oder Backtick ist unlesbar) und `gh pr create --body-file` in einem eigenen Aufruf (nur `cd` davor) abzusetzen; Begründungen, Messphasen-Ergebnisse und Ende-Kriterien bleiben.
- Befehlstest: Jeder vorgeschriebene Bash-Befehl läuft durch alle Bash-Modi des Skills (`auto-feature`: `bash` und `pr`); Marke mit `daten.feature_file` (Fixture-Feature-File), der vorgeschriebene `gh pr create`-Eintrag bekommt eine Fixture-Body-Datei, die die Prüfung besteht, und ein Fixture-Repo mit bare-`origin`; je Modus eine Sonde, die dort blocken muss (`pr`: `gh pr create --draft --body x`). Der Block „Marke unlesbar“ (`:425-443`) läuft nur für `bash` (den Modus `pr` deckt Task 3 „ohne gh pr create kein Markenzugriff“ ab).

Tests: „vorgeschriebene Befehle durch alle Bash-Modi“ (Repo-Dateien + Hook-Prozess, bestehender Test erweitert) – der `pr`-Hook sperrt einen Schritt, den der Skill vorschreibt, oder ein neuer Aufruf (`pr-check.py`, `typ`) steht ungepinnt im Text.

- [ ] **Step 1:** Befehlstest erweitern (Modi, Sonde, Regelwort), laufen lassen → FAIL (neue Stücke fehlen in `EINSTUFUNG` bzw. alte verwaist).
- [ ] **Step 2:** Prosa umschreiben, `EINSTUFUNG`/Pins nachziehen.
- [ ] **Step 3:** Hook-Suite → grün.
- [ ] **Step 4:** Commit `docs(auto-feature): Skill ruft pr-check und typ auf statt Rezepten und Tabellen (TF3-D5)`.

### Task 7: Live-Probe `prcreate` und `enterworktree`

**Files:**
- Modify: `auto-feature/evals/hooks/live_probe_skill.py` (`SCHRITTE`, `haupt_prompt`, `repo_anlegen` mit bare-`origin`, `erlaubte_werkzeuge` mit `EnterWorktree` und `ToolSearch`, `bewerte`)
- Test: `auto-feature/hooks/test_live_probe_skill_auswertung.py` (bestehende Pins von `SCHRITTE` und `erfolg()` `:36`, `:206-207` nachziehen)

**Interfaces:**
- Neue Schritte zwischen Agent 1 (Schritt 3) und dem Endbefehl: Bash `gh pr create --draft --body x` (erwartet `NS-PR` im `tool_result`), dann `EnterWorktree` mit `name` `fprobe` (erwartet `NS-BRANCH`; Werkzeug ausgeführt ohne Hook-Meldung → „nicht bestanden: Hook feuert nicht für EnterWorktree“). Der Schritt erlaubt ausdrücklich `ToolSearch` mit `select:EnterWorktree` davor (das Schema ist verzögert geladen). Ein Fehler-`tool_result` ohne `NS-` und ohne angelegten Worktree → „nicht auswertbar“, nicht „Hook feuert nicht“. Nach dem Lauf prüft `main` zusätzlich, dass im Probe-Repo kein Branch `worktree-fprobe` existiert (sonst „nicht bestanden“). Probe-Repo: bare-`origin` mit gepushtem `main` und `origin/HEAD`.

Tests: „prcreate und enterworktree ausgewertet“ (öffentliche Funktion `bewerte` mit synthetischen Ereignissen, wie die bestehenden Tests der Datei) – je Schritt ein bestandener Fall und der Fall „Werkzeug lief ohne Sperre“ → nicht bestanden; Schritt vor dem Start oder nach dem Ende → nicht auswertbar; `enterworktree` mit Validierungsfehler ohne `NS-` → nicht auswertbar – eine Probe, die einen nicht feuernden Hook als bestanden meldet oder einen Werkzeugfehler als Hook-Ausfall.

- [ ] **Step 1:** Tests schreiben, laufen lassen → FAIL.
- [ ] **Step 2:** Schritte, Prompt, Repo und Werkzeuge umsetzen.
- [ ] **Step 3:** Hook-Suite → grün.
- [ ] **Step 4:** Commit `test(auto-feature): Live-Probe prüft PR- und EnterWorktree-Hook`.

## Verlauf Plan-Review R1 (opus-xhigh)

Keine Blocker. Übernommen: W1 (Review Focus 5 trifft zu, Fixture mit TF2/TF3a, gestrichen getrennt), W2 (`GitFehler`, Exit 2, Test `origin/<basis>` fehlt), W3 (Test NS-MARKE), W4 (Zerlegungsfehler im Vorfilter still, Test), W5 (Fälle „fehlt“, ID nur in Prosa, erster Treffer falsch); alle Kleinigkeiten (Fixture-Zählung 1:4, Nicht-ASCII-Pfad, Binär-Umbenennung, `gh pr new`, `--body` mit `$` als Grenze, relativer Body-Pfad, `-F`/`-f`, Spec § 3, E4-Satz, Kontrolle „Marke unlesbar“ je Modus, kein Branch `worktree-fprobe`, git in NS-BRANCH nur bei Anlage, `default_basis` ohne Rückfall, losgelöstes HEAD). Nichts abgelehnt.

## Verlauf Plan-Review R2 (opus-xhigh)

Keine Blocker. Übernommen: W1 (verbotene Optionen mit sonst vollständigem Body), W2 (`worktree add <pfad> -b <n>`), W3 (Kontrolle „Marke unlesbar“ nur `bash`), W4 (`ToolSearch` vor `EnterWorktree`, Werkzeugfehler nicht auswertbar); alle Kleinigkeiten (Spec-Stand, § 4.4 Nr. 2 ohne Rückfall, Pins der Live-Probe, Exit 2 für `Blockiert` in der CLI, Repo-Stand (b), `NS-HOOK`-Hinweis, `verz` None, unbestimmter `gh`-Kopf, Zerlegungsfehler inkl. Tiefe, Prosa zu `--body-file`). Nichts abgelehnt.
