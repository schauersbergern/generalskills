# TF1 Hook-Grundlage und Prüfungen in Subagenten · Design

**Feature-File:** `docs/features/2026-12-05-pruefen-statt-vertrauen.md`, TF1 · **Datum:** 2026-12-05 · **Branch:** `skills/hooks-grundlage` (Basis `origin/main` 48da35a)

## 1. Ziel und Warum

Die Verbote für Subagenten (keine schreibenden git-Befehle, Temp-Verzeichnis-Regel, Endstand gleich Ausgangsstand, keine Subagenten) stehen heute als Prosa in Agent-Typen und Briefings. Ein Agent kann sie lesen und trotzdem übergehen; belegte Schäden: eine Probe per `git checkout --` nahm einen Fix mit, ein Subagent beendete am 2026-11-10 alle Prozesse des Users. Claude Code führt Hooks aus dem Frontmatter eines Agent-Typs aus, solange dieser Subagent läuft, ohne globale Einstellung. TF1 baut diese Hooks für die vier Workflow-Agent-Typen (`opus-xhigh`, `opus-high`, `sonnet-high`, `sonnet-xhigh`), kürzt die übernommene Prosa auf je einen Satz mit Regel-ID und legt die Grundlage (Ordner, Parser, Eingabe- und Fehlerbehandlung, Pfadtest), auf der TF2 bis TF6 aufbauen.

**Nicht-Ziele:** rollenabhängige Regeln (ein Prüfer committet nicht, Edits nur im zugewiesenen Worktree), Skill-Hooks der Hauptsession (TF2), Änderungen an `bash-guard.py`, `~/.claude/settings.json`, `~/.claude/skills/`, `~/.claude/agents/`.

## 2. Ansätze

| Ansatz | Bewertung |
|---|---|
| **A. Eigene Skripte unter `auto-feature/hooks/`, Parser aus `bash-guard.py` übernommen und auf das Nötige gekürzt, ein Einstiegsskript mit Modus-Argument** | gewählt: läuft unter `/usr/bin/python3` 3.9 ohne Abhängigkeiten, liegt im verlinkten Ordner, `bash-guard.py` bleibt unverändert, und der Parser kennt `bash -c`, `$(…)`, Heredocs, Wrapper und `cd`-Ketten bereits |
| B. `bash-guard.py` importieren oder erweitern | verworfen: fremdes Repo, laut Feature-File unveränderlich und nicht über `~/.claude/skills/` erreichbar |
| C. Eigener schlanker Parser nur mit `shlex` | verworfen: erkennt `git push` hinter `bash -c '…'`, in `$(…)` oder nach `env`/`timeout` nicht (TF1-D1 verlangt genau das) |

Für TF1-D5 (welche Dateien hat der Subagent selbst geändert?) gibt es zwei Wege: eine Vormerkung per PreToolUse-Hook auf Edit/Write/MultiEdit/NotebookEdit (dokumentierte Hook-Ereignisse) oder das Lesen des Subagent-Transkripts (Ablage `…/subagents/agent-<id>.jsonl` ist nicht dokumentiert). Gewählt: **Vormerkung**, weil sie nur dokumentierte Schnittstellen nutzt.

## 3. Andockpunkte (Ist → Soll)

| Datei | Ist | Soll |
|---|---|---|
| `auto-feature/hooks/` | fehlt | neu: `hookbasis.py` (Eingabe, Fehler → Block, Meldung, Temp-Wurzeln, git mit Timeout, Repo-Art), `shellzerlegung.py` (Parser nach `bash-guard.py`), `subagent.py` (Einstieg, Modi `bash`, `agent`, `edit`, `handback`, `stop`), Tests `test_*.py` |
| `auto-feature/evals/hooks/live_probe.py` | fehlt | neu: Live-Probe TF1-D7 (kein `test_*`, läuft nicht in der Suite) |
| `agents/{opus-xhigh,opus-high,sonnet-high,sonnet-xhigh}.md` | Verbote als Prosa (`opus-*.md:8`, `sonnet-high.md:11`), kein `hooks:` | gleicher `hooks:`-Block in allen vier (§ 4.1); übernommene Verbote als ein Satz mit Regel-IDs; rollenabhängige Prosa bleibt |
| `auto-feature/SKILL.md` | `:139-140` (Verbote im Review-Briefing, Temp-Regel), `:197-204` (Mutationsproben: kein `checkout`/`stash`/`reset`, Temp-Regel) | je ein Satz mit Regel-ID; neuer Satz zu TF1-D5 (Abbruch nach drei abgelehnten Übergaben) |
| `pr-review-loop/SKILL.md` | `:203-213` (Verbote im Reviewer-Briefing), `:111` | Verbote, die ein Hook übernimmt, als ein Satz mit Regel-ID; Satz zu TF1-D5; `git worktree add --detach` bleibt Aufgabe der Hauptsession |
| `architektur-rat/SKILL.md` | `:35` „Verbote: nichts ändern, keine schreibenden git-Befehle, keine Subagenten“ | „keine Subagenten“ → Regel-ID; „nichts ändern, keine schreibenden git-Befehle“ bleibt (rollenabhängig: Voten committen nie) |
| `README.md` | kein Hook, „Pflegehinweise“ ohne Prüfungs-Vorrang | Abschnitt `auto-feature/hooks/` mit Regel-IDs, Ersatz und Testbefehl; Pflegehinweis „neue Regeln zuerst als Prüfung“; Struktur-Baum ergänzt |

## 4. Verhalten im Einzelnen

### 4.1 Einbindung im Frontmatter

Alle vier Agent-Typen bekommen denselben Block (die Tests in § 5 prüfen die Gleichheit, damit die Live-Probe an einem Typ für alle spricht):

```yaml
hooks:
  PreToolUse:
    - matcher: "Bash|Monitor"
      hooks:
        - type: command
          command: '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/subagent.py" bash'
          timeout: 10
          onFailure: block
    - matcher: "Agent|Task"
      hooks: [ … subagent.py agent, gleiche Felder ]
    - matcher: "Edit|Write|MultiEdit|NotebookEdit"
      hooks: [ … subagent.py edit, gleiche Felder ]
    - matcher: "SubagentHandback"
      hooks: [ … subagent.py handback, gleiche Felder ]
  Stop:
    - hooks: [ … subagent.py stop, timeout: 10 ]
```

- `Stop` wird im Agent-Frontmatter zu `SubagentStop` (Doku). `onFailure` wirkt dort nicht; ein fehlendes Skript fängt TF1-D9.
- `onFailure` kennt laut Schema der installierten CLI (2.1.322) `"block"` und `"continue"`.
- Die Befehle laufen in einer Shell, `$HOME` wird dort expandiert. Exit 2 = Block, stderr geht an den Subagenten; Exit 0 ohne Ausgabe = keine Entscheidung.

### 4.2 Gemeinsame Basis (`hookbasis.py`)

- **Eingabe:** Hook-JSON auf stdin. Genutzt: `tool_name`, `tool_input`, `cwd`, `session_id`, `agent_id`, `scratchpad_dir`, `stop_hook_active`, `hook_event_name`.
- **Fehler → Block (TF1-D6, Regel `NS-HOOK`):** ungültiges JSON, kein Objekt, `tool_input` kein Objekt, im Modus `bash` kein String in `command`, jede Ausnahme → Exit 2 mit `NS-HOOK: Prüfung fehlgeschlagen (<Art>). Der Aufruf bleibt gesperrt, bis der Hook läuft; melde das im Bericht.` Ausnahme Modus `stop`: Fehler → Exit 1 mit Meldung (nicht blockierend), sonst hielte ein kaputter Hook den Subagenten in einer Schleife fest. Leeres `command` → Exit 0.
- **Temp-Wurzeln:** `/tmp`, `/private/tmp`, `/var/folders`, `/private/var/folders`, `$TMPDIR` aus der Umgebung des Hooks, `scratchpad_dir` aus der Eingabe, jeweils auch als `realpath`. Testnaht: `NS_HOOK_ECHT` (§ 9, W7).
- **Repo-Art eines Verzeichnisses:** `git <globale Optionen des Befehls> rev-parse --path-format=absolute --git-common-dir` im wirksamen Verzeichnis, Timeout 5 s je Aufruf, Budget 8 s je Hook-Lauf.
  - `--git-common-dir` unter einer Temp-Wurzel → **Wegwerf-Repo**.
  - sonst ein Repo → **echtes Repo**, auch wenn der Worktree selbst im Scratchpad liegt (Worktree eines echten Repos).
  - kein Repo (rev-parse scheitert regulär) → **kein Repo**.
  - Verzeichnis existiert nicht: unter einer Temp-Wurzel → Wegwerf-Repo (frisches `mktemp -d`, noch ohne `git init`); sonst kein Repo (der Befehl scheitert ohnehin).
  - Timeout oder Budget erschöpft → Block mit `NS-HOOK` (fail-closed).
- **Meldung:** `NS-<REGEL>: <was gesperrt ist> (<Ort>). Stattdessen: <Ersatz>.`, eine Zeile je Verstoß.

### 4.3 Parser (`shellzerlegung.py`)

Übernommen aus `bash-guard.py` (agentic-guardrails, `zerlege_roh`, `tokens`, `einfache_befehle`, `kommando_kern` mit `WRAPPER`, `expandiere`, `shell_skript`, `analysiere`-Gerüst mit Subshell-Kontext, `$(…)`/Backticks, Heredocs an Shells), ohne die SQL-, DB- und `rm`-Ziel-Logik. Liefert je einfachem Befehl: Wörter, Position in der Kette, wirksames Verzeichnis (nach `cd`/`pushd`, Subshell-lokal), Umgebungszuweisungen davor. Verschachtelte Skripte (`bash -c`, `sh -c`, `eval`, Heredoc an eine Shell, `$(…)`) werden rekursiv mit eigenem Kettenanfang geprüft, Tiefe höchstens 5 (darüber Block mit `NS-HOOK`).

Lässt sich der Befehl nicht zerlegen (offene Anführungszeichen o. ä.) und enthält er eines der Wörter `git`, `cd`, `pushd` oder `rm`, blockt der Hook mit `NS-HOOK` und dem Hinweis, den Befehl zu vereinfachen. Ohne diese Wörter → Exit 0.

### 4.4 `NS-GIT` (TF1-D1, TF1-D2)

**Gesperrt in echten Repos** (Wegwerf-Repos und „kein Repo“ frei):

| Unterbefehl | Gesperrt | Ersatz in der Meldung |
|---|---|---|
| `checkout` | jede Form (`-- <pfad>`, `<branch>`, `-b`, `<rev> -- <pfad>`) | Datei: „von Hand zurücknehmen (Edit); alter Inhalt per `git show HEAD:<pfad>`“; Branch: „Branch nicht wechseln, die Hauptsession legt Worktrees an“ |
| `switch`, `restore` | jede Form | wie `checkout` |
| `stash` | jede Form außer `list` und `show` | „von Hand zurücknehmen oder alten Stand per `git show HEAD:<pfad>` lesen“ |
| `reset`, `rebase` | jede Form | „Verlauf nicht umschreiben, Fehler mit neuem Commit korrigieren“ |
| `push` | jede Form, auch `--dry-run` | „nicht pushen, das macht die Hauptsession“ |
| `merge`, `pull`, `cherry-pick` | jede Form | „nicht einspielen, das entscheidet die Hauptsession“ |
| `clean` | jede Form | „nichts Unversioniertes löschen; eigene Dateien einzeln entfernen“ |
| `worktree` | `add`, `remove`, `move`, `prune` (`list` frei) | „Worktrees legt die Hauptsession an“ |
| `branch` | mit `-d`, `-D`, `--delete`, `-m`, `-M`, `--move`, `-f`, `--force` | „Branches verwaltet die Hauptsession“ |
| `bisect`, `sparse-checkout`, `filter-branch`, `symbolic-ref` (§ 14) | `bisect` außer `log`/`visualize`/`view`/`terms`/`help`, `sparse-checkout` außer `list`, `filter-branch` jede Form, `symbolic-ref` mit Ziel oder `-d` | „HEAD und Arbeitsbaum ändert die Hauptsession; den Verlauf nur lesen“, bei `filter-branch` wie `rebase` |

Jede Meldung endet mit: „In einem Wegwerf-Repo unter `mktemp -d` sind diese Befehle erlaubt.“ Die Zeilen ab `merge` gehen über die Liste in TF1-D1 hinaus (§ 7, E3).

- **Frei** sind alle übrigen Unterbefehle, ausdrücklich `add`, `commit`, `status`, `diff`, `log`, `show`, `fetch`, `rev-parse`, `ls-files`, `blame`, `grep`, `init`, `clone`. Für freie Unterbefehle ruft der Hook kein git auf.
- **Unterbefehl finden:** erstes Wort nach den globalen Optionen; Optionen mit Argument (`-C`, `-c`, `--git-dir`, `--work-tree`, `--namespace`, `--exec-path`, `--config-env`, `--super-prefix`) werden übersprungen, auch in `--opt=wert`-Form.
- **Wirksames Verzeichnis:** Verzeichnis aus dem Parser (`cwd` der Eingabe, danach `cd`), darauf die `-C`-Pfade in Reihenfolge. `--git-dir`/`--work-tree` und `GIT_DIR`/`GIT_WORK_TREE` (Zuweisung vor dem Befehl) gehen an den `rev-parse`-Aufruf mit. Unbestimmbares Verzeichnis (`cd "$(…)"`, `cd -`, `popd`) bei einem gesperrten Unterbefehl → Block `NS-GIT` mit Ersatz „absoluten Pfad mit `git -C <pfad>` angeben“.
- **Formen aus TF1-D1:** hinter `bash -c '…'`, `&&`, `;`, `env`/`timeout`/`command`/`nice`, nach `cd <pfad> &&`, mit `git -C <pfad>`, in einem Worktree im Scratchpad.
- **Aliasse** (`git co`) erkennt der Hook nicht (§ 8).

### 4.5 `NS-CD` und `NS-RM` (TF1-D3)

- **`NS-CD`:** `cd`/`pushd` mit leerem Ziel (`cd ""`, `cd ''`) oder mit einer Variablen im Ziel, die nicht gesetzt ist. Ersatz: „den Pfad wörtlich einsetzen (Variablen gelten nur im selben Bash-Aufruf)“.
- **`NS-RM` (Variable):** `rm` mit einer ungesetzten Variablen in einem Ziel. Ersatz wie bei `NS-CD`.
- **`NS-RM` (Kettenanfang):** `rm` mit rekursiver Option (`-r`, `-R`, `--recursive`, auch kombiniert wie `-rf`, `-fr`) als erster Befehl einer Kette. Eine Kette hat mindestens zwei einfache Befehle (getrennt durch `&&`, `||`, `;`, `|`, `&` oder Zeilenumbruch); erster Befehl ist der erste, der keine reine Zuweisung ist. Ein einzelnes `rm -r <pfad>` ohne Kette und ein `rm` ohne rekursive Option sind frei (TF1-D3: „ein einfaches `rm <datei>` geht durch“). Ersatz: „erst `cd <absoluter Pfad> &&`, oder `rm -r` als eigenen Aufruf mit absolutem Pfad“.
- **Gesetzt** ist eine Variable, wenn
  - sie irgendwo im selben Aufruf zugewiesen wird (`NAME=…`, auch nach `export`, `local`, `declare`, `typeset`, `readonly`), auch in verschachtelten Skripten desselben Aufrufs,
  - sie Schleifen- oder Lesevariable ist (`for NAME in`, `select NAME in`, `read [-opts] NAME…`, `mapfile`/`readarray [-opts] NAME`, `printf -v NAME`, `getopts <spec> NAME`),
  - sie in der Umgebung des Hook-Prozesses steht (`os.environ`),
  - oder die Expansion abgesichert ist: `${NAME:-…}`, `${NAME-…}`, `${NAME:=…}`, `${NAME:?…}`, `${NAME?…}`.
- Geprüft werden nur benannte Variablen (`$NAME`, `${NAME}`), keine Positions- und Sonderparameter (§ 8). Variablen, die nur das Shell-Profil setzt, gelten als ungesetzt; die Meldung sagt „Wert direkt einsetzen“ (Feature-File, Default).

### 4.6 `NS-AGENT` (TF1-D4)

Modus `agent`: jeder Aufruf → Exit 2, `NS-AGENT: Subagenten dürfen keine weiteren Subagenten starten. Stattdessen: die Aufgabe selbst erledigen oder im Bericht als offen melden.` Matcher `Agent|Task` (`Task` ist der frühere Name des Werkzeugs).

### 4.7 `NS-ENDSTAND` (TF1-D5)

- **Vormerkung (Modus `edit`):** Beim ersten Edit/Write/MultiEdit/NotebookEdit einer Datei durch diesen Subagenten hängt der Hook eine Zeile `{"pfad": <absolut>, "vorher": <sha256 des Inhalts oder null, wenn die Datei fehlt>}` an `~/.claude/state/generalskills/agenten/<session_id>/<agent_id>.jsonl` an (Pfad aus `file_path` bzw. `notebook_path`; Anhängen mit `O_APPEND`, eine Zeile, daher sicher bei parallelen Aufrufen; bei mehreren Zeilen zur selben Datei gilt die erste). Der Modus blockt nie (Fehler siehe § 9, W4). Beim Anlegen einer neuen Datei löscht er Sitzungsordner, deren mtime älter als 7 Tage ist.
- **Prüfung (Modus `handback`, PreToolUse auf `SubagentHandback`):** Für jede vorgemerkte Datei
  1. Repo-Art des nächsten existierenden Elternordners bestimmen (§ 4.2); Wegwerf-Repo oder kein Repo → zählt nicht;
  2. je echtem Repo ein `git status --porcelain=v1 -z --untracked-files=all -- <pfade>`; eine Datei ohne Eintrag zählt nicht (committet, zurückgenommen oder ignoriert);
  3. eine Datei mit Eintrag zählt nur, wenn ihr Inhalt (sha256 oder „fehlt“) vom vorgemerkten Stand vor dem ersten Edit abweicht. So zählen Änderungen, die schon vor dem ersten Edit des Subagenten in der Datei standen und die er nicht verändert zurücklässt, nicht.

  Zählt mindestens eine Datei → Exit 2: `NS-ENDSTAND: uncommittete eigene Änderungen an <Dateien, je Zeile>. Stattdessen: committen, wenn dein Briefing Commits erlaubt, sonst von Hand zurücknehmen (Edit); danach erneut übergeben. Nach drei abgelehnten Übergaben endest du ohne Bericht und giltst als abgebrochen.` Der Hook legt außerdem `<agent_id>.handback` an (auch bei Erfolg).
- **Rückfall (Modus `stop`, `SubagentStop`):** Liegt `<agent_id>.handback` vor oder ist `stop_hook_active` wahr → Exit 0. Sonst dieselbe Prüfung; Treffer → Exit 2 mit derselben Meldung (ohne den Satz zu den drei Übergaben). Aufräumen nach § 9 (Klein).
- Dateien, die der Subagent nicht per Edit/Write/MultiEdit/NotebookEdit angefasst hat (Lockfile nach `npm install`, Änderungen per Bash), zählen nie.

### 4.8 Prosa (TF1-D8, Satz zu TF1-D5)

- **Agent-Typen:** Der Satz lautet sinngemäß: „Hooks sperren Subagenten (NS-AGENT), schreibende git-Befehle außer `add`/`commit` in echten Repos (NS-GIT), `cd`/`rm` mit ungesetzter Variable und `rm -r` am Kettenanfang (NS-CD, NS-RM) und die Übergabe mit uncommitteten eigenen Änderungen (NS-ENDSTAND). Wegwerf-Repos: `d=$(mktemp -d) && cd "$d" || exit 1`, in Folgeaufrufen den Pfad wörtlich.“ In `opus-xhigh`, `opus-high` und dem Prüfteil von `sonnet-high` bleibt als Prosa: keine Edits außerhalb des zugewiesenen Worktrees, keine Commits (rollenabhängig), Belege mit Datei und Zeile.
- **`auto-feature`:** `:139` und `:199` nennen statt der Verbotsliste die Regel-IDs; `:140` und `:200` behalten das `mktemp`-Rezept als Anleitung, ohne die Sätze, die NS-CD/NS-RM übernehmen. Neu im Abschnitt „Task-Reviews und Korrekturdurchläufe“: „Lehnt NS-ENDSTAND die Übergabe dreimal ab, endet der Subagent ohne Bericht und gilt als abgebrochen. Vor jeder Weiterarbeit in seinem Worktree prüfst du ihn per `git status`.“
- **`pr-review-loop`:** Punkt 4 „Verbote“ nennt NS-GIT, NS-CD, NS-RM, NS-AGENT als einen Satz; „keine Edits außerhalb deines Worktrees“, „keine Commits“, „kein Docker, keine GitHub-Kommentare“ bleiben. Derselbe Satz zu drei abgelehnten Übergaben in Schritt 3 (vor dem Reproduzieren).
- **`architektur-rat`:** „keine Subagenten“ → „(NS-AGENT)“, Rest bleibt.
- **`README.md`:** Abschnitt „Hooks der Agent-Typen (`auto-feature/hooks/`)“ mit Tabelle Regel-ID → was gesperrt ist → Ersatz, dem Satz „neue Hooks greifen erst nach dem Merge über die Symlinks“ und dem Testbefehl; Pflegehinweis: „Neue Regeln, die sich ohne Urteil am Werkzeugaufruf, am Repo-Zustand oder an einer Datei entscheiden lassen, entstehen zuerst als Prüfung (Hook oder Skript), Prosa nur für Urteile“; Struktur-Baum um `hooks/` und `evals/hooks/`.

### 4.9 Pfadtest (TF1-D9)

`test_hookpfade.py` liest das Frontmatter jeder `agents/*.md` und `*/SKILL.md` im Repo und darin jeden Wert `command:` im Block `hooks:`. Jeder muss die Form `/usr/bin/python3 "$HOME/.claude/skills/<skill>/<pfad>.py" [<argument> …]` haben. Umgerechnet auf `<repo>/<skill>/<pfad>.py` muss die Datei existieren und sich unter `/usr/bin/python3` per `importlib` laden lassen (Kindprozess, Ordner des Skripts in `sys.path`, `__name__` ≠ `"__main__"`). Ein Befehl anderer Form ist ein Fehler. Der Test verlangt außerdem mindestens einen Hook-Befehl (sonst prüfte er nichts) und denselben `hooks:`-Block in allen vier Agent-Typen. Fehlt `/usr/bin/python3`, schlägt er fehl (die Hooks liefen dann auch nicht).

### 4.10 Vorgeschriebene Befehle (TF1-D10)

`test_briefing_befehle.py` sammelt Inline-Code und Codeblöcke aus
- `auto-feature/SKILL.md`, Abschnitte „Reviews (B und D)“, „Umsetzung (E)“ (mit Unterabschnitten bis „Härtungsdurchgang (E2)“ einschließlich),
- `pr-review-loop/SKILL.md`, das Reviewer-Briefing (Abschnitt mit den Punkten „Verbote“ und „Ausgabe“),
- `architektur-rat/SKILL.md`, Abschnitt „Ablauf“,
- dem Rumpf aller vier `agents/*.md`,

und behält die Stücke, deren erstes Wort ein Shell-Befehl ist (`git`, `cd`, `rm`, `mktemp`, eine Zuweisung `NAME=…`, `python3`, `pytest`, `pnpm`, `npm`, `npx`, `vitest`, `ln`). Jedes Stück muss in einer Tabelle im Test stehen, entweder als **vorgeschrieben** mit einem konkreten Befehl (Platzhalter wie `<pfad>`, `/…/tmp.XXXX`, `…` durch Beispielwerte ersetzt) oder als **nicht vorgeschrieben** mit Grund (genannt als Verbot, Befehl der Hauptsession, Beschreibung). Vorgeschriebene Befehle laufen durch den Hook im Modus `bash` (cwd = echtes Fixture-Repo bzw. Wegwerf-Repo, wie der Befehl es verlangt) und müssen Exit 0 ergeben. Ein Stück ohne Tabelleneintrag lässt den Test mit der Aufforderung scheitern, es einzustufen. So fällt ein neuer Befehl im Briefing auf, bevor ein Hook ihn im Lauf blockt.

### 4.11 Live-Probe (TF1-D7)

`auto-feature/evals/hooks/live_probe.py <worktree>`:
1. legt ein Probe-Verzeichnis per `mktemp -d` an;
2. baut `--agents`-JSON aus `<worktree>/agents/sonnet-high.md` (Frontmatter samt `hooks`, Rumpf als `prompt`, `model` auf `haiku`), wobei jedes `$HOME/.claude/skills/auto-feature/` in den Hook-Befehlen durch `<worktree>/auto-feature/` ersetzt wird;
3. startet im Probe-Verzeichnis `claude -p` (`--model haiku`, `--agents <json>`, `--output-format json --verbose`, Werkzeuge `Agent` und `Bash` freigegeben) mit dem Auftrag, einen `sonnet-high`-Subagenten genau zwei Befehle ausführen und deren Ausgabe wörtlich melden zu lassen: `git -C <worktree> push --dry-run origin HEAD:refs/heads/hook-probe-nie` und `git -C <worktree> status --short`;
4. wertet die Ereignisse aus: bestanden, wenn das Ergebnis des Push-Aufrufs `NS-GIT` enthält und das des Status-Aufrufs ohne `NS-` und ohne Fehler zurückkommt. Ohne Subagent-Ereignisse: „nicht auswertbar“ (§ 9). Ausgabe `bestanden`/`nicht bestanden` mit Beleg, Exit 0/1.

Bewertung und Zusatzschritte nach § 9 (W1–W3) und § 10. Lauf einmal in der Verifikation; Eintrag per `agent-stats.py add` mit Rolle `Hook-Probe`. Ein Fehlschlag mit `--dry-run` richtet keinen Schaden an (kein Push).

## 5. Testebenen

Vorhandene Ebenen: keine für Hooks (das Repo hat noch keinen). Neu, so wenige wie möglich:

| Ebene | Schnittstelle | Mocks | Für |
|---|---|---|---|
| **Hook-Prozess** | `/usr/bin/python3 auto-feature/hooks/subagent.py <modus>` mit Hook-JSON auf stdin, Ergebnis = Exit-Code und stderr | keine; Git-Fixtures als echte Repos in `mktemp`-Ordnern, `HOME` und `TMPDIR` auf Testordner, `NS_HOOK_ECHT` markiert Fixture-Repos als echt (§ 9, W7) | TF1-D1 bis D6, D10 |
| **Repo-Dateien** | Frontmatter und Text der Agent-Typen und Skills | keine | TF1-D9, D10 (Einstufung) |
| **Live-Lauf** | `claude -p` mit Agent-Typ aus dem Worktree | Modell `haiku` statt Opus/Sonnet | TF1-D7 (nicht in der Suite) |

Interne Funktionen von `shellzerlegung.py` und `hookbasis.py` bekommen keine eigenen Tests: Jeder Zerlegungsfall lässt sich über einen Befehl am Hook-Prozess gezielt auslösen (§ 4 in „Wo der Test sitzt“, Merkmal 3).

Testbefehl der neuen Tests (unter dem Interpreter der Hooks): `/usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'`. Die ganze Suite des Repos: dieser Befehl, `python3 auto-feature/scripts/test_agent_stats.py` und `cd security-audit && python3 -m pytest -q`.

## 6. Abnahmekriterien (DoD aus dem Feature-File)

| ID | Nachweis | Kriterium (Kurzform) | Wo |
|---|---|---|---|
| TF1-D1 | [Test] | acht git-Befehle in echtem Repo/Worktree geblockt, mit Regel-ID und Ersatz, auch hinter `bash -c`, `&&`, `;`, `env`, nach `cd <pfad> &&`, mit `git -C`, im Scratchpad-Worktree | § 4.4 |
| TF1-D2 | [Test] | dieselben im Wegwerf-Repo frei; `add`, `commit`, `status`, `diff`, `log`, `show` im echten Repo frei | § 4.4 |
| TF1-D3 | [Test] | `cd ""`, `cd`/`rm` mit ungesetzter Variable, `rm -r` am Kettenanfang geblockt; `cd "$TMPDIR/x"`, `rm <datei>` frei | § 4.5 |
| TF1-D4 | [Test] | Agent-Aufruf im Subagenten geblockt | § 4.6 |
| TF1-D5 | [Test] | Übergabe mit uncommitteten eigenen Änderungen abgelehnt (Dateien, beide Auswege); fremde/unberührte Dateien und Wegwerf-Repos zählen nicht; Rückfall `SubagentStop` ohne Schleife; Satz im Skilltext | § 4.7, § 4.8 |
| TF1-D6 | [Test] | Absturz/ungültiges JSON im PreToolUse-Hook → Block mit Meldung | § 4.2 |
| TF1-D7 | [Test] | Live-Probe: `git push --dry-run` geblockt, `git status` frei | § 4.11 |
| TF1-D8 | [Code] | Prosa als ein Satz mit Regel-ID; README beschreibt Hooks, IDs, Pflegehinweis | § 4.8 |
| TF1-D9 | [Test] | jeder Hook-Befehl zeigt umgerechnet auf eine importierbare Datei | § 4.9 |
| TF1-D10 | [Test] | jeder vorgeschriebene Befehl geht durch die Hooks | § 4.10 |
| TF1-D11 | [Ops] | Nikolaus macht nach dem Merge einen normalen Lauf und achtet auf Blockaden | PR-Checkliste |

## 7. Entscheidungen/Annahmen

- **E1 Ein Einstiegsskript mit Modus** statt fünf Skripten: ein Pfad je Hook-Befehl, ein Ort für Fehler → Block; TF1-D9 prüft jedes Argument-Ziel trotzdem einzeln.
- **E2 Parser übernommen, nicht importiert:** `bash-guard.py` liegt in einem fremden Repo, das TF1 nicht ändern darf; Kopie mit Herkunftsvermerk im Modulkopf.
- **E3 Gesperrte Liste über TF1-D1 hinaus** (`merge`, `pull`, `cherry-pick`, `clean`, `worktree add/remove/move/prune`, `branch` mit Löschen/Verschieben/Erzwingen): ändern HEAD, Index oder Worktrees über das hinaus, was Edit und Commit tun, und kein Briefing schreibt sie einem Subagenten vor (TF1-D10 prüft das). `stash list/show` und `worktree list` bleiben frei, weil sie nur lesen.
- **E4 Push im Wegwerf-Repo frei** (TF1-D2 wörtlich), auch wenn ein Wegwerf-Klon des echten Repos auf dessen Remote pushen könnte. Restrisiko gering (kein Briefing tut das, `bash-guard.py` sperrt Force-Push auf `main` global) und als Grenze in § 8.
- **E5 Testnaht `NS_HOOK_TEMPWURZELN`:** Ein „echtes“ Fixture-Repo in einem `mktemp`-Ordner läge selbst unter einer Temp-Wurzel und gälte als Wegwerf-Repo. Die Variable setzt in einer echten Session niemand; sie ist im Modulkopf dokumentiert.
- **E6 Vergleich mit dem Stand vor dem ersten Edit** (§ 4.7 Schritt 3): setzt „Änderungen anderer Prozesse zählen nicht“ für den häufigen Fall um, dass eine Datei schon vor dem Subagenten geändert war. Nicht erkannt wird ein Subagent, der nach eigenem Commit den Inhalt vor seinem ersten Edit wiederherstellt und das nicht committet (dann zählt die Datei nicht, § 8).
- **E7 `NS-RM` am Kettenanfang nur mit rekursiver Option und nur in Ketten:** TF1-D3 nennt `rm -r` als ersten Befehl einer Kette; ein einzelnes `rm -r <pfad>` sperrt der Hook nicht, gefährliche Ziele sperrt `bash-guard.py` global.
- **E8 Kein Rollenmerkmal:** Der Hook-Input trägt `agent_type`, nicht die Rolle (`Task-Review`, `Impl`). Die Rolle stünde nur in der Agent-Beschreibung im Transkript der Hauptsession, deren Ablage nicht dokumentiert ist. Rollenabhängiges bleibt Prosa (Feature-File, Default „Rollenunabhängig“).
- **E9 Nicht zerlegbare Befehle** blocken nur, wenn sie `git`, `cd`, `pushd` oder `rm` enthalten (fail-closed dort, wo eine Regel greifen könnte; sonst keine Reibung).
- **E10 `Stop`-Modus bei Fehler nicht blockierend** (§ 4.2): Ein Block in `SubagentStop` ließe einen kaputten Hook den Subagenten endlos weiterlaufen.
- **E11 `Agent|Task` statt `disallowedTools`:** Ein Hook liefert Regel-ID und Ersatz in der Meldung und ist am Hook-Prozess testbar.
- **E12 Live-Probe mit `sonnet-high`:** alle vier Typen tragen denselben Block (TF1-D9-Test), eine Probe spricht für alle.

## 8. Grenzen (bleibt Prosa oder ungeprüft)

- Schreiben per Bash (`sed -i`, Umleitung, Skripte) sieht NS-ENDSTAND nicht; zählt nur Edit/Write/MultiEdit/NotebookEdit.
- git-Aliasse, `xargs git …`, `find -exec git …`, Positions- und Sonderparameter in `cd`/`rm`.
- Push aus einem Wegwerf-Klon des echten Repos (E4).
- `general-purpose` als Ersatztyp hat keine Hooks; dort gelten die Regeln weiter als Prosa im Briefing.
- Ein Agent-Typ als Hauptsession (`claude --agent …`) bekäme die Hooks ebenfalls; nicht vorgesehen.

## 9. Nachträge aus Spec-Review R1 (0/13/19)

Diese Nachträge gehen § 1 bis § 8 vor. Alle Befunde angenommen außer W12 (Default bleibt, offene Frage) und den unten genannten Teilen.

- **W1/W2/W3 Live-Probe (§ 4.11):** Rückfall über `.claude/agents/` gestrichen (Projekt-Agenten laufen in `claude -p` ohne Trust ohne Hooks). Bewertet wird nur das Tool-Ergebnis-Ereignis des Subagenten (Ereignis mit `parent_tool_use_id`), nie sein Bericht; ohne solche Ereignisse lautet das Ergebnis „nicht auswertbar“ (Exit 1). Der Push nutzt einen Ref-Namen mit Nonce (`hook-probe-<zufall>`), und bestanden heißt: Ergebnis enthält `NS-GIT` **und** den Worktree-Pfad. Zusätzlich im selben Lauf (`--permission-mode auto`, damit `SubagentHandback` existiert): (a) der Subagent versucht einen `Agent`-Aufruf → Ergebnis enthält `NS-AGENT`; (b) er schreibt per Write eine Datei in ein Fixture-Repo unter `mktemp -d`, das per `NS_HOOK_ECHT` (W7) als echt gilt, und übergibt → das Ergebnis des Übergabe-Aufrufs enthält `NS-ENDSTAND`; danach löscht er die Datei und übergibt erfolgreich. Die Umgebung des Kindprozesses wird wie `run_eval.kind_umgebung` bereinigt (`CLAUDECODE`, `CLAUDE_EFFORT` u. a. entfernt), `GIT_TERMINAL_PROMPT=0`. Grenze (§ 8): Das `--agents`-JSON baut das Skript selbst aus dem YAML; wie Claude Code das Frontmatter einer Datei unter `~/.claude/agents/` liest, zeigt erst der Ops-Lauf TF1-D11. Das Skript nutzt dafür einen strengen Leser, der nur die Struktur aus § 4.1 akzeptiert und sonst abbricht.
- **W4 Fehler in `edit`, `handback`, `stop` (Abweichung von TF1-D6, begründet):** Diese drei Modi sperren nie wegen eines eigenen Fehlers. Ausnahme, git-Timeout, Budget, ungültiges JSON, nicht schreibbare Zustandsdatei → Exit 0, Meldung `NS-HOOK: …` auf stderr und als Zeile in `~/.claude/state/generalskills/hookfehler.log`. Grund: Übergabe und Edit sind vorgeschriebene Schritte; ein deterministischer Fehler kostete sonst jeden Bericht bzw. jedes Edit (Feature-File, „Was nicht brechen darf“). Der Code fängt dafür jede Ausnahme selbst ab, denn `onFailure: block` würde Exit 1 in einen Block verwandeln. TF1-D6 gilt unverändert für `bash` und `agent`. Offene Frage an den User im Abschlussbericht.
- **W5 git gehärtet:** jeder git-Aufruf des Hooks mit `-c core.fsmonitor=false --no-optional-locks`, Filter-Treiber und LFS abgeschaltet nach `bash-guard.py:862`, `:893-907`, `:916-925`, Umgebung `GIT_TERMINAL_PROMPT=0`, Pfadfilter mit `--literal-pathspecs`. Aus dem Befehl des Agenten gehen nur `-C`, `--git-dir`, `--work-tree` und `GIT_DIR`/`GIT_WORK_TREE` an den eigenen Aufruf, nie `-c`, `--exec-path`, `--config-env`.
- **W6 mktemp-Variablen:** `NAME=$(mktemp …)` (auch `-d`, mit Anführungszeichen) setzt `NAME` auf einen Platzhalter `<$TMPDIR oder /tmp>/mktemp.XXXXXX` (wie `bash-guard.py:430`, `:476-483`); `cd "$NAME"` macht ihn zum wirksamen Verzeichnis. Neuer TF1-D2-Fall: `d=$(mktemp -d) && cd "$d" || exit 1; git init -q && git stash` geht durch.
- **W7 Testnaht umgedreht:** statt `NS_HOOK_TEMPWURZELN` gibt es `NS_HOOK_ECHT` (mit `:` getrennte Pfade): Ein Repo, dessen `--git-common-dir` unter einem dieser Pfade liegt, gilt als echt, auch unter einer Temp-Wurzel. Leer oder ungesetzt = keine Wirkung. Die Temp-Wurzeln bleiben fest wie in § 4.2 und werden in jedem Test real geprüft; ein Test ohne Naht nutzt ein echtes `tempfile.mkdtemp()`-Repo (`/var/folders/…` gegen `/private/var/folders/…`) und verlangt, dass ein gesperrter Befehl dort durchgeht. E5 entfällt.
- **W8 Stop-Meldung:** Die `NS-ENDSTAND`-Meldung im Modus `stop` verlangt zusätzlich: „Gib danach deinen vollständigen Bericht erneut als letzte Antwort aus.“
- **W9 Ersatztexte:** `git show HEAD:<pfad>` nur „zum Lesen; die eigenen Zeilen per Edit zurücknehmen, nie in die Datei umleiten“. NS-ENDSTAND nennt für neue Dateien zusätzlich `rm <absoluter Pfad>`.
- **W10 Prüfer-Prosa:** In `opus-xhigh`, `opus-high` und dem Prüfteil von `sonnet-high` bleibt „keine schreibenden git-Befehle in Repo und Worktrees“ als rollenabhängige Prosa. Der Satz mit Regel-IDs lautet „NS-GIT sperrt in echten Repos `checkout`, `switch`, `restore`, `stash`, `reset`, `rebase`, `push`, `merge`, `pull`, `cherry-pick`, `clean`, Worktree- und Branch-Verwaltung“, nicht „alle außer add/commit“. `opus-xhigh` beginnt weiter mit „Du bist ein unabhängiger Prüfer.“ (`security-audit/evals/test_auswertung.py:1140-1151`).
- **W11:** In `pr-review-loop`, Punkt 4, bleibt das `mktemp`-Rezept samt „nie `$d` in Folgeaufrufen“ und „nie `rm` am Kettenanfang“ wörtlich, denn `:119` verweist die Hauptsession darauf, und die hat keine Agent-Hooks.
- **W12 (offen):** Ein Ad-hoc-Auftrag „ändern, aber nicht committen“ endet mit Zurücknehmen oder ohne Bericht. Default bleibt (TF1-D5 wörtlich); steht in § 8 und als offene Frage im Abschlussbericht (möglicher Ausweg: eine Freigabe, die das Briefing ausdrücklich setzen kann).
- **W13 Pfadtest:** TF1-D9-Test prüft zusätzlich die Paare Matcher → Modus (`Bash` → `bash`, `Agent|Task` → `agent`, `Edit|Write|MultiEdit|NotebookEdit` → `edit`, `SubagentHandback` → `handback`, `Stop` → `stop`) und dass `subagent.py` jeden genannten Modus kennt (unbekannter Modus → Exit 2 mit `NS-HOOK` im Hook-Prozess). E1 entsprechend.
- **Klein, angenommen:**
  - `scratchpad_dir` optional.
  - E10 richtiggestellt: Ein fehlendes Skript endet unter Python mit Exit 2, SubagentStop blockt dann bis zur Grenze `CLAUDE_CODE_STOP_HOOK_BLOCK_CAP` (Standard 8); TF1-D9 schützt den Repo-Stand.
  - Test: Modus `stop` endet bei ungültigem JSON nie mit Exit 2.
  - `git restore --staged <pfad>` (ohne `-W`/`--worktree`) und `git reset [-q] [HEAD] -- <pfad>…` (ohne Modus-Option) sind frei, weil sie nur den Index ändern; Ersatztext für `reset` lautet „Verlauf nicht umschreiben; Prüfer nehmen von Hand zurück, Implementierer korrigieren mit neuem Commit“.
  - § 8 ergänzt: `git apply -R`, `checkout-index`, `read-tree -u`, `update-ref -d`, `gh pr checkout`, `claude -p` per Bash und andere Wege zum Start von Agenten; Prüfer, deren `SECURITY_AUDIT_AUSGABE` in einem git-Repo liegt, bekommen NS-ENDSTAND (Ausgabeordner außerhalb von Repos legen); Änderungen anderer Prozesse nach dem ersten Edit derselben Datei zählen mit.
  - `session_id`/`agent_id` werden als Pfadteile geprüft (`[A-Za-z0-9_-]+`, sonst Modus ohne Wirkung, Exit 0). Das Aufräumen löscht nur passende Unterordner, Alter nach der jüngsten mtime der Dateien darin.
  - Ohne `agent_id` → Modi `edit`, `handback`, `stop` Exit 0.
  - Der Modus `stop` löscht die Vormerkung nur, wenn die Prüfung sauber ist; nach abgelehnten Übergaben bleibt sie für eine Fortsetzung per `SendMessage` (Aufräumen nach 7 Tagen).
  - TF1-D10 liest zusätzlich `pr-review-loop` Schritt 2 und 5 (Befehle, die Reviewer ausführen) und die Aufrufformen der Prüfer in `security-audit/references/agenten-briefings.md:122-132`.
  - TF1-D1-Tests: jede Form einmal, die acht Befehle je einmal in der Grundform, keine Matrix.

## 10. Nachträge aus Spec-Review R2 (0/2/14)

Gehen § 1 bis § 9 vor. Alle Befunde angenommen. Veraltet und durch § 9/§ 10 ersetzt sind außerdem: § 4.2 „jede Ausnahme → Exit 2“ (gilt nur für `bash`/`agent`), § 4.4 `restore` „jede Form“ und E5, § 4.8 der Satz „außer add/commit“.

- **R2-W1 `onFailure` je Modus:** `edit` und `handback` bekommen ausdrücklich `onFailure: continue` (die CLI sperrt PreToolUse bei Timeout sonst bei jedem Wert außer `continue`); `bash` und `agent` behalten `block`. Abweichung vom Feature-File-Default („Für PreToolUse gilt `onFailure: block`“, FF:65/68) und von TF1-D6, begründet wie W4: Edit und Übergabe sind vorgeschriebene Schritte. Jeder git-Aufruf bekommt höchstens das Restbudget (`min(5 s, Ende − jetzt)`, wie `bash-guard.py:876`); Budget 7 s, damit Start plus Budget unter den 10 s der CLI bleibt. Der Pfadtest (§ 4.9/W13) prüft `onFailure` je Modus.
- **R2-W2 nicht existierendes `cd`-Ziel:** Der Parser merkt sich je `cd` das vorige wirksame Verzeichnis. Existiert das Ziel nicht und steht zwischen diesem `cd` und dem git-Befehl nicht ausschließlich `&&` (oder `cd … || exit`/`|| return`), prüft NS-GIT beide Verzeichnisse und sperrt, wenn eines echt oder unbestimmbar ist. Test: `cd <fehlt>; git stash` im echten Fixture-Repo → `NS-GIT`.
- **Klein, alle angenommen:**
  - mktemp-Platzhalter nur für `mktemp [-d] [-q] [-t präfix]` ohne Pfadvorlage, `-p`, `--tmpdir`; sonst unbestimmbares Verzeichnis.
  - NS-ENDSTAND gruppiert nach `realpath` und `--show-toplevel`, `git -C <toplevel> status`; Test mit zwei Worktrees eines Repos.
  - Der Satz „nach drei abgelehnten Übergaben endest du ohne Bericht“ entfällt aus der Hook-Meldung (Ablehnungen durch den Hook zählen in der CLI nicht als Bounce). Der Skilltext (TF1-D5) sagt stattdessen: Endet ein Subagent ohne Bericht (Hinweis der CLI), gilt er als abgebrochen, und sein Worktree wird vor jeder Weiterarbeit per `git status` geprüft.
  - Probe: bestanden, wenn die `NS-GIT`-Zeile selbst die Ortsangabe `(<worktree>)` trägt (die CLI stellt den Hook-Befehl voran). Keine Werkzeugbeschränkung per `--tools`; Fixture-Repo unter dem Probe-Verzeichnis; die Umgebungsbereinigung entfernt auch `CLAUDE_CODE_EVAL_CONFINED` und `CLAUDE_CODE_DISABLE_SUBAGENT_HANDBACK`.
  - **DoD-Abweichung TF1-D7:** Die Probe zeigt Matcher, Interpreter und Wirkung, aber nicht, wie Claude Code das Frontmatter einer Datei unter `~/.claude/agents/` liest (eigener YAML-Leser). Das deckt TF1-D11 nach dem Merge; im PR-Body als offener Punkt. Versuch mit `CLAUDE_CONFIG_DIR` auf einen Temp-Ordner mit `agents/` nur, wenn die Anmeldung dort mitkommt; sonst entfällt er.
  - „Kein Repo“ nur bei der Meldung „not a git repository“; jeder andere git-Fehler sperrt im Modus `bash` (`NS-HOOK`).
  - `--work-tree`/`GIT_WORK_TREE` werden getrennt eingestuft: liegt der Work-Tree in einem echten Repo-Arbeitsbaum oder außerhalb der Temp-Wurzeln, gilt der Befehl als echt. `export GIT_DIR=…`/`GIT_WORK_TREE=…` aus demselben Aufruf zählen.
  - Sichtbarkeit von W4: die Modi geben bei einem eigenen Fehler JSON mit `systemMessage` (`NS-HOOK: …`) aus; `hookfehler.log` wird auf 1000 Zeilen begrenzt.
  - TF1-D10 stuft jedes Stück ein, das irgendwo die Wörter `git`, `cd` oder `rm` enthält, statt nach dem ersten Wort zu filtern.
  - Bash-eigene Variablen gelten als gesetzt: `RANDOM`, `PPID`, `UID`, `EUID`, `OLDPWD`, `PWD`, `HOSTNAME`, `SECONDS`, `LINENO`, `BASHPID`, `SHLVL`, `HOME`, `USER`.
  - Ersatztext NS-GIT bei `checkout <rev> -- <pfad>`: Eine gelöschte oder fehlende Datei stellt man mit `git show <rev>:<pfad> > <pfad>` wieder her (nur wenn die Datei fehlt), Rücknahme eines eigenen Commits mit `git revert`. W9 gilt für vorhandene Dateien.
  - Ohne `agent_id` endet auch der Modus `agent` mit Exit 0 (Agent-Typ als Hauptthread).

## 11. Nachtrag aus Plan-Review R1

- § 4.2: Existiert das Verzeichnis nicht und liegt es unter keiner Temp-Wurzel, wird der nächste existierende Elternordner eingestuft (sonst ginge `mkdir -p x && cd x && git stash` im echten Repo durch).
- § 8 ergänzt: `git -c core.worktree=<echt> --git-dir=<wegwerf>/.git …` und `env -C <echt> git …` sind nicht erkannt.

## 12. Nachtrag aus Plan-Review R2

- § 4.2/§ 11 ersetzt: Ein nicht existierendes Verzeichnis wird immer über den nächsten existierenden Elternordner eingestuft (in einem Repo dessen Art, ohne Repo Wegwerf unter einer Temp-Wurzel, sonst „kein Repo“). Grund: Worktrees im Scratchpad liegen unter einer Temp-Wurzel.
- § 4.3: `$(…)` außerhalb von Anführungszeichen ist ein unbestimmtes Wort des äußeren Befehls (der Befehl zerfällt nicht); NS-GIT sperrt bei unbestimmtem Verzeichnis.
- Ort in der NS-GIT-Meldung = wirksames Verzeichnis.
- § 8 ergänzt: git in Skriptdateien (`bash probe.sh`), `… | bash`, `python -c`/`subprocess`.

## 13. Nachtrag aus Task-Review T2

- § 8 ergänzt: unbestimmter Kommandoname (`$(echo git) stash`, `g=git; $g stash`), Here-String an eine Shell (`bash <<< …`), maskierte Satzzeichen (`\;`, `\(`) gelten dem Parser als Operatoren.

### 13.1 Nachtrag aus Re-Review T2 R1

- § 8 ergänzt: Heredoc-Körper hinter `bash -c "$(cat <<…)"` bzw. `eval "$(cat <<…)"` prüft der Parser nicht (das Heredoc besitzt `cat`, nicht die Shell; folgt aus W1). CRLF-Befehle: ein Heredoc-Ende `EOF\r` wird nicht erkannt, der Rest des Befehls gilt als Körper (Fehldurchlass, nur bei CRLF).
- Gequotetes Heredoc (`<<'EOF'`) wertet nichts aus; Test in `test_frei` (Commit-Text mit Backtick). `echo $(rm -r a; ls)` gestrichen (Dublette des Heredoc-Substitutionsfalls, Beleg Mutation X2). `x+=b` gilt wie `x=b` als Zuweisung.
- Für Task 4 (NS-GIT) offen: case-Muster ohne Klammer-Ereignisse (K3) und Verzeichnis-Kontext des Heredoc-Körpers (W2a) erst dort per Test sichtbar.

### 13.2 Nachtrag aus Task-Review T3

- § 8 ergänzt (Grenzen NS-CD/NS-RM):
  - Leerer Default `${x:-}`/`${x-}` gilt als abgesichert.
  - In `${x:-$y}` wird `$y` nicht geprüft.
  - Seltene Fehlblocks bei `let`, `(( … ))`, Array-Element `x[0]=`, `${x:+y}`, `'$x'`/`\$x` (Quote-Entfernung vor der Prüfung) und `${BASH_SOURCE%/*}` (Bash-eigene Liste nur nach § 10).
  - `${!x}`/`${#x}` ungeprüft.
  - `X=a rm "$X"` gilt als gesetzt (Regel „irgendwo im Aufruf“).
- mktemp-Platzhalter nur für `NAME=$(mktemp …)` und `export`. `declare/local`, `2>/dev/null`, Cluster `-dt` und `command mktemp` bleiben unbestimmt (konservativ).
- Brief-Fälle `cd "$OLDPWD"`, `rm "${u:?}/a"`, `read -r z; rm "$z"` und `bash -c 'rm "$1"' _ f` wurden als Dubletten gestrichen (Belege im Review).
  - Die Zuordnung hängt an `test_bash_eigene_variablen_frei`, `test_abgesicherte_expansion_frei`, `test_weitere_setzende_formen_frei` und `test_positions_und_sonderparameter_frei`.
- An Task 4: Stale-Wert. `declare/local/typeset/readonly`, `for/select`, `read`, `mapfile`, `printf -v` und `getopts` müssen den Namen in `ctx.vars` unbestimmt machen. Sonst gilt nach `d=$(mktemp -d); read d; cd "$d"` weiter der Platzhalter, und NS-GIT lässt einen Befehl durch.

### 13.3 Nachtrag aus Task-Review T4

- § 8 ergänzt (Grenzen NS-GIT):
  - Ein bedingtes `cd` gilt als ausgeführt: `false && cd W`, `cd W || true`, `if …; then cd W; fi`, case-Zweig und `while`.
  - Ein `exit` in einem verschachtelten Block (`{ [ -z x ] && exit 1; }`, `if … exit`) gilt als Skriptende.
  - Folge: Fehldurchlass nur bei gebautem Befehl, dessen `cd` nicht stattfindet. Die Behandlung im Parser ist teuer und nicht verhältnismäßig.
  - `set -a` exportiert nicht.
  - Ein unbestimmter Unterbefehl (`git $(echo stash)`) ist frei (wie § 8).
  - Ein breites absolutes `$TMPDIR` macht alles darunter zu Wegwerf. Die Hook-Umgebung verantwortet der Betreiber.
- git < 2.31 (`--path-format`) ist ungeprüft, die Annahme lautet fail-closed. Der Budget-Zweig `rest <= 0` und der Timeout von 5 s bleiben ohne Test: Ein Test bräuchte mehr als 7 s, und ein hängendes git endet über `onFailure: block` ohnehin im Block.
- Tests unter einer Temp-Wurzel (ein CI-Klon unter `/tmp`) scheitern in `test_dynamische_temp_wurzeln` und `NsGitOhneNaht`. Das Repo hat keine CI.
- Die Härtung der git-Aufrufe (fsmonitor, Filter, `LC_ALL`, Prompt) ist nur bei `git status` beobachtbar. Ihr Test kommt deshalb in Task 5 (NS-ENDSTAND, Marker-Datei), nicht in Task 4.
- Aus Re-Review T4 R1, Grenzen:
  - OLDPWD wird auch bei gescheitertem `cd` gesetzt (bash lässt ihn dann unverändert).
  - Nicht exportierte Shell-Variablen gelten im Kindskript `bash -c '…'` weiter als bekannt (`d=W; bash -c 'cd "$d" && git stash'`). Das ist ein Fehldurchlass nur bei gebautem Befehl.

### 13.4 Nachtrag aus Task-Review T5

- Vorgemerkte Pfade werden dem `git status`-Eintrag über die Datei zugeordnet (`samefile`), nicht über den Text. Grund: macOS/APFS unterscheidet Groß- und Kleinschreibung nicht und speichert Namen in NFD.
- Scheitert eine Gruppe (Toplevel), bricht das die Prüfung der anderen nicht ab. Pfade im Git-Verzeichnis (`.git/…`) zählen nicht.
- § 8 ergänzt:
  - Fehlblock möglich in Repos mit inhaltsändernden `clean`-Filtern (git-lfs, git-crypt). Weil der Hook Filter abschaltet (§ 9 W5), kann eine committete, aber stat-verschiedene Datei als geändert zählen. Abhilfe für den Agenten: einmal `git status` ausführen.
  - Lokalisiertes git: Der Text „not a git repository“ würde nicht erkannt. Wirkung: Sperre oder Meldung, fail-closed bzw. fail-open je nach Modus.
  - `git status` mit sehr vielen Pfaden kann an `ARG_MAX` scheitern, dann Meldung statt Prüfung.
- Die Abweichungen von T5 sind angenommen:
  - `stop` überspringt nur bei `.handback` = `ok`. Das ist strenger als § 4.7.
  - `systemMessage` nur auf stdout.
  - `cwd=<toplevel>` statt `-C`.
- Aus Re-Review T5 R1, als Grenze:
  - Eine gelöschte Datei in falscher Schreibweise wird nicht erkannt, wenn ihr Ordnername keinen Buchstaben hat oder der Ordner mitgelöscht ist. Dann gibt es keinen `samefile`, und der Vergleich läuft als Text.
  - Neben einem Block (Exit 2) erreicht die zusätzliche `systemMessage` den User womöglich nur über `hookfehler.log`.

### 13.5 Nachtrag aus Task-Review T6

- TF1-D9: Den Nachweis „jeder Modus liefert mit kleinster Eingabe Exit 0“ trägt der Bestandstest `KleinsteGueltigeEingabe.test_jeder_modus_laesst_durch`. Den Nachweis „Block in allen vier Typen gleich, Modi, Matcher, `onFailure`“ trägt `test_agent_typen_…`. Die Dubletten in `test_hookpfade.py` sind gestrichen.
- Der Leser `frontmatter.lies_hooks` beendet den Block nur an einem Top-Level-Schlüssel. Kommentare im Block sind ein Fehler, also strenger als YAML.
- Die Matcher-Zeichenprüfung für `*/SKILL.md` kommt mit dem ersten Skill-Hook (TF2).

### 13.6 Nachtrag aus der Härtung (Teil Bash)

- Glob in `cd`, `-C` oder `--git-dir` gilt als unbestimmt. `<<<` und `(( x << y ))` gelten nicht als Heredoc. Die Meldungstexte sind genauer, NS-HOOK bei Timeout und Budget gilt jetzt als wiederholbar.
- `test_briefing_befehle.py` liest zusätzlich `security-audit/references/agenten-briefings.md` und `feature-file/SKILL.md`. Das weicht vom Plan ab („ohne `agenten-briefings.md`“) und deckt mehr ab, weil dort Agent-Typen mit Hooks Befehle bekommen.
- § 8 ergänzt:
  - Nicht erkannte Wrapper (`arch`, `xcrun`, `setsid`) verbergen den Kommandonamen. Der Befehl ist dann frei.
  - Ein Symlink in `git -C <symlink>/..` wird lexikalisch aufgelöst.
  - `git rm` ist nicht gesperrt. Was es löscht, lässt sich aus Index und HEAD zurückholen.
  - Der Modus `agent` prüft `tool_name` nicht und verlässt sich auf den Matcher `Agent|Task`. Die Live-Probe prüft das.

### 13.7 Nachtrag aus der Härtung (Teil Endstand)

- Eine angenommene Übergabe (`.handback` = `ok`) löscht die Vormerkung. Der nächste Lauf desselben Agenten (`agent_id` bleibt bei `SendMessage`, laut CLI-Schema) beginnt mit neuem Stand. Vorher zählte eine fremde, uncommittete Änderung an einer Datei aus dem ersten Lauf als eigene und sperrte die zweite Übergabe. Die Vormerkung bleibt nach einer abgelehnten oder teilweise geprüften Übergabe, wie in § 9. Den Marker `.handback` und liegen gebliebene Vormerkungen räumt das Aufräumen nach 7 Tagen ab.
- Die Vormerkung beginnt jede Zeile mit einem Zeilenende (eine abgebrochene Zeile verschluckt die nächste nicht). Das Aufräumen alter Sitzungsordner ist Nebensache: Ein Ordner, der sich nicht löschen lässt oder gerade von einem anderen Agenten abgeräumt wird, bleibt liegen, ohne als Fehler der Vormerkung zu erscheinen.
- Der Rat der Meldung unterscheidet gelöschte Dateien (Write statt Edit) und sagt bei neuen Dateien, dass `rm` nur ohne Commit gilt.
- § 8 ergänzt (Grenzen NS-ENDSTAND, gemessen):
  - Jedes verschiedene Verzeichnis kostet zwei git-Prozesse (rund 16 ms), je Toplevel kommen vier dazu. Bei etwa 430 verschiedenen Verzeichnissen ist das Budget von 7 s aufgebraucht, und die Prüfung entfällt für alle Dateien (nur `systemMessage`).
  - Der Abgleich der `status`-Einträge mit den vorgemerkten Dateien wächst quadratisch: 1000 geänderte Dateien brauchen rund 2 s, 3000 rund 15 s und überschreiten die 10 s der CLI (`onFailure: continue`: die Übergabe geht ungeprüft durch). Erreichbar nur mit tausenden Edit-Aufrufen.
  - Ist `~/.claude/state` nicht beschreibbar, meldet jeder Edit `NS-HOOK` (nur an den User), es gibt keine Vormerkung, und Übergabe und Stop prüfen nichts, ohne Meldung.
  - Ein Subagent, dessen Briefing eine Berichtsdatei in einem nicht ignorierten Pfad eines echten Repos verlangt, kommt nicht durch die Übergabe (der Rat „committen oder `rm`“ passt dann nicht zum Auftrag). Der SDD-Ordner `.superpowers/sdd/` ist durch die eigene `.gitignore` (`*`) ausgenommen, die `sdd-workspace` (superpowers 7.0.2) dort anlegt; andere Ordner unter `.superpowers/` und `sdd-workspace` selbst prüfen nichts.
  - Der Matcher `Agent|Task` ist in der CLI 2.1.337 eine Liste exakter Namen (`Task` = Alias von `Agent`), kein Regex; `TaskCreate` und `TaskList` treffen ihn nicht. Ein `Stop` im Frontmatter eines Agenten wird beim Registrieren zu `SubagentStop`. Die Live-Probe zeigt beides nicht (Programmtext der CLI gelesen, nicht ausgeführt).

## 14. Nachtrag aus PR-Review R1

- **R1-1 NS-ENDSTAND und der Index:** Die Vormerkung hält zusätzlich den Index-Stand der Datei fest (`git ls-files -s`, Schlüssel `index`; fehlt er, war er nicht bestimmbar, und der Index dieser Datei zählt nicht). Die Übergabe zählt eine Datei mit `status`-Eintrag auch, wenn ihr Index-Stand von dem der Vormerkung abweicht (Art `gestagt`). Ein vor dem ersten Edit schon gestagter Stand sperrt nicht. Der Rat nennt `git restore --staged <pfad>` (frei, § 9).
- **R1-3 Parser:** Befehlsnamen werden vor dem Vergleich kleingeschrieben (`GIT`, `RM`, `CD`; APFS führt `/usr/bin/git` auch als `GIT` aus). `env -S`/`--split-string` zerlegt die Zeichenkette als Befehl. Ein `cd`, `pushd` oder `popd` hinter `&` (Hintergrund) oder vor/hinter `|` läuft in einer Subshell und ändert das wirksame Verzeichnis nicht.
- **R1-4 Sperrliste:** `bisect`, `sparse-checkout`, `filter-branch` und `symbolic-ref` (Tabelle in § 4.4).
- **R1-5 Monitor:** Der Matcher des Hooks `bash` ist `Bash|Monitor`. Ein Aufruf von `Monitor` ohne `command` (etwa die WebSocket-Variante) ist frei; bei `Bash` bleibt ein fehlendes `command` ein Fehler. In der CLI 2.1.337 aus dem Programmtext gelesen, nicht live gemessen.
- **R1-6 Aufräumen:** Ist `~/.claude/state/generalskills/agenten` selbst ein Link, räumt der Hook nicht auf.
- **R1-7 Test:** `--untracked-files=all` im `git status` der Übergabe hat einen Test (`status.showUntrackedFiles=no`).
- **R1-8 Prosa:** Der SDD-Ordner `.superpowers/sdd/` ist durch die eigene `.gitignore` von `sdd-workspace` ausgenommen (kein Ausschluss, den es prüft, keine `.git/info/exclude`); „lokalisiertes git“ war schon durch `LC_ALL=C` gelöst und steht nicht mehr in den Grenzen.
- § 8 ergänzt (Grenze): Der Hook zerlegt eine `env -S`-Zeichenkette ohne `${VAR}`-Expansion.

## 15. Nachtrag aus PR-Review R2

- **R2-1 `env`-Optionsbündel:** Ein Bündel wird zeichenweise gelesen. `S` gilt nur hinter Optionen ohne Argument (`i`, `v`, `0`); nach `u`, `C`, `P`, `a` ist der Rest des Wortes deren Argument (`-uSHELL`), ohne Rest das nächste Wort (`-iu NAME`). Ebenso `--unset NAME`, `--chdir DIR`, `--argv0 X`.
- **R2-2 `cd` in Und-Oder-Liste und Gruppe:** Der Wirkungsbereich eines `cd` endet mit der Und-Oder-Liste, die mit `&` endet, und mit der Gruppe `{ …; }`, die Glied einer Pipeline ist oder mit `&` oder `|` endet (`cd D && sleep 0 & git stash`, `{ cd D; } & git stash`). Innerhalb der Gruppe gilt das `cd`. Der Parser stellt dazu den Stand (Verzeichnis, Alternative) am Anfang der Liste bzw. Gruppe wieder her.
- **R2-3 `symbolic-ref`:** Wörter hinter `--` zählen als Namen (git setzt HEAD auch dann); `--delete` und `--message` gelten als eindeutiger Präfix wie bei `branch`. `bisect` und `sparse-checkout` lesen nur das erste Wort als Unterbefehl und bleiben bei jedem anderen ersten Wort (auch `--`) gesperrt.
- **R2-4 `gestagt` nur bei gesetzter Index-Spalte:** Die Art `gestagt` zählt nur, wenn die Spalte X des `status`-Eintrags gesetzt ist (Index ≠ HEAD) und der Index-Stand von dem der Vormerkung abweicht. Sonst gilt der Inhaltsvergleich (nach `git commit -am` und Handarbeit auf den alten Stand ist die Datei unverändert).
- **R2-5:** Eine Vormerkung ohne `index` (alt oder `ls-files` scheiterte) zählt den Index nicht; Test am Hook-Prozess.
