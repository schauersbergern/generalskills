# Feature-File: Prüfen statt vertrauen: Hooks statt Prosa, Einbahnstraßen, Abnahme durch Benutzung, Selbstbewertung

**Datum:** 2026-12-05 · **Typ:** Feature-File für `auto-feature` · **Quelle:** Abgleich der Coding-Skills mit den fünf Regeln aus einem Video-Skript über verifikationsgetriebenes Agentic Coding (Talk von Lauren Tan, AI Engineer Conference) am 2026-12-05, Interview mit Nikolaus in derselben Session
· **Freigabe:** 2026-12-05, Nikolaus · **Builder-Check:** 2026-12-05, R1 (opus-xhigh) fand 21 Befunde, darunter Faktenfehler im Ist (Zeilennummern, Python-Version von `netzregel.py`) und einen toten Hook-Pfad. Alle sind eingearbeitet, die einzige User-Frage (Ablageort des Rezepts) ist beantwortet. R2 (opus-xhigh) fand 21 Befunde ohne Faktenfehler, davon 3 zur Machbarkeit: Live-Proben zeigten auf den Haupt-Checkout, Endstand-Prüfung erst nach der Berichtsübergabe, Startdaten der Lauf-Marke ohne Quelle. Alle sind als Default entschieden und eingearbeitet, für den User blieb keine Frage.

Pro Teilfeature gibt es eine eigene Spec und einen eigenen PR. Dieses File ist das Approval. „Entschieden“ ist
bindend, bei „Default“ darf die Spec mit Begründung abweichen.

## 0. Rahmen (gilt für alle Teilfeatures)

- **Leitsatz:** Eine Regel, die sich ohne Urteil am Werkzeugaufruf, am Repo-Zustand oder an einer Datei entscheiden lässt, prüft Code. Prosa bleibt für Urteile. Fertig ist ein Verhalten erst, wenn ein anderer Agent es benutzt und belegt hat.
- **Invarianten:**
  - `docs/features/2026-12-02-testebenen.md`, Abschnitt 0 „Invarianten“, gilt weiter: Kein Skill merged oder deployt, die Agent-Statistik ist Pflicht, das Repo hat weder `CLAUDE.md` noch CI. Die ganze Suite besteht aus den Tests unter `security-audit/` und `auto-feature/` (einschließlich der neuen Hook-Tests), nicht aus `.claude/worktrees/`.
  - `README.md`, „Pflegehinweise“: keine Retro, gelernt wird aus Ausreißern, bevorzugt als deterministische Prüfung. TF1 bis TF4 bauen Prosa ab. TF5 bis TF7 fügen nur Regeln hinzu, die ein Urteil verlangen.
- **Was nicht brechen darf:**
  - Kein Hook blockt einen Schritt, den die Skills vorschreiben: Implementierer schreiben und committen Code, `fix-findings` wechselt auf den PR-Branch und pusht, `pr-review-loop` legt Reviewer-Worktrees an und schreibt die Agent-Statistik, `security-audit` ruft seine Skripte auf und liest seine `references/`.
  - Vorgeschrieben sind auch Wegwerf-Repos und Messskripte unter `mktemp -d` (landet in `$TMPDIR`, nicht im Scratchpad) und Umleitungen nach `/dev/null`.
  - Kein Hook wirkt in Sessions ohne den jeweiligen Skill oder Agent-Typ. Skill-Hooks und die an einen Audit gebundenen Hooks von `opus-xhigh` (TF4) wirken nach dem Ende ihres Laufs nicht mehr in derselben Session. Die übrigen Hooks der Agent-Typen (TF1, TF6) gelten in jeder Session, die den Typ nutzt.
  - Ein Hook, dessen Skript fehlt oder abstürzt, sperrt nicht dauerhaft jede Session: Die Pfade sind per Test abgesichert (TF1-D9).
  - Alle vorhandenen Statistikdateien liefern in `summarize` und `summarize-all` vorher und nachher dieselben Zahlen. Die laufenden Messphasen Opus-Effort und Implementierer werten aus wie heute.
  - Das Befundformat von `pr-review-loop` für `fix-findings` (`pr-review-loop/SKILL.md:215-228`), Erweiterungen nur abwärtskompatibel.
  - `security-audit/scripts/test_skill_text.py` liest auch die `SKILL.md` von `pr-review-loop` und `fix-findings` (`:31-32`). Sein Test `test_frontmatter_ist_gueltiges_yaml` (`:153-166`) kennt über `_frontmatter_roh` (`:92`) nur flache `schlüssel: wert`-Zeilen. Mehrere Tests (`:410-411`, `:1186`, `:1966`, `:2618`) zerlegen `security-audit/SKILL.md` an der Überschrift „9. **Die Netzregel“ und verlangen die Zusagen „nicht, dass der Request lief“ und „Gegenlesen“. Überschrift und Zusagen bleiben, oder TF4 zieht diese Tests gezielt mit.
  - `security-audit/evals/run_eval.py` baut Agent-JSON (`agents_json`, `:204-212`) und Skill-Kopie (`:226-245`) aus dem Repo und muss nach TF4 weiter laufen.
  - `~/.claude/skills/{auto-feature,pr-review-loop,fix-findings,feature-file,security-audit,architektur-rat}` und `~/.claude/agents/*.md` sind Symlinks in den Haupt-Checkout. Gearbeitet wird nur in Worktrees unter `.claude/worktrees/`, der Haupt-Checkout bleibt auf `main`. Neue Hooks greifen also erst nach dem Merge.
- **Teststrategie:**
  - Hook-Skripte: Unit-Tests mit Hook-JSON auf stdin und Git-Fixtures in `mktemp`-Repos, nur Python-Standardbibliothek. Hooks laufen unter `/usr/bin/python3` (3.9.6, derselbe Interpreter wie `bash-guard.py`), die Tests deshalb auch.
  - Live-Proben (TF1-D7, TF2-D7, TF4-D5) laufen einmal in der Verifikation, nicht in der Suite, mit `claude -p` und einem günstigen Modell. Eintrag per `add` mit Rolle `Hook-Probe`. Agent-Typen kommen per `--agents <json>` aus dem Worktree, denn diese Definitionen gehen `~/.claude/agents` vor und brauchen keinen Trust-Dialog. Skills kommen als umbenannte Projektkopie in einem Probe-Repo. Verbotene Befehle probt sie nur in harmloser Form gegen den TF-Worktree, etwa `git push --dry-run` (Doku: code.claude.com/docs/en/sub-agents, abgerufen 2026-12-05). In Agent-JSON und Skill-Kopie schreibt die Probe das Präfix `$HOME/.claude/skills/<skill>/` der Hook-Befehle auf den Worktree um (dieselbe Umrechnung wie TF1-D9), denn unter `$HOME` liegt bis zum Merge der Stand von `main` ohne die Skripte. Die Probe zeigt Frontmatter-Format, Matcher, Interpreter und Wirkung, den `$HOME`-Pfad deckt TF1-D9.
  - Skill-Prosa liest der Review am Diff (`[Code]`). Wo eine Regel bei einem Agenten greifen muss, zeigt das eine Druckprobe nach dem Muster von `auto-feature/evals/testebenen/` (Rolle `Druckprobe`, Eintrag per `add`).
- **Nie:**
  - `~/.claude/settings.json`, `~/.claude/skills/`, `~/.claude/agents/` oder das Repo `agentic-guardrails` (`bash-guard.py`) ändern. Braucht ein Hook trotzdem eine globale Registrierung, steht sie als `[Ops]` im PR-Body.
  - Codex oder ein anderes Modell als zweiten Prüfer einbauen (User, 2026-12-05).
  - Die Content-Skills (`seo-*`, `viral-post-wizard`, `gpt-image-skill`) ändern (User, 2026-12-05).
  - Namen privater Repos oder von Kunden in Commits, PR-Body, Testdaten, Eval-Material oder Skilltext schreiben, auch nicht aus dem privaten Fehlerklassen-Archiv. Das Repo `schauersbergern/generalskills` ist öffentlich.
  - Eine A/B-Messphase nach TF- oder Tasknummer anlegen. TF7 misst ohne Gruppen.
  - Im Haupt-Checkout den Branch wechseln oder mergen.
- **Auslieferung:**
  - TF1 kommt als PR gegen `main` und committet dieses File unverändert als ersten Commit. Die übrigen TFs werden nach Abschnitt 2 gestapelt.
  - Push nur als gh-Account `schauersbergern`. Den PR-Review stößt Nikolaus an.
  - Jeder PR-Body nennt unter „Ops“, welche Hooks nach dem Merge über die Symlinks aktiv werden.

## 1. Teilfeatures

### TF1: Hook-Grundlage und Prüfungen in Subagenten

**Problem:** Die Verbote für Subagenten stehen als Prosa in Briefings und Agent-Typen: keine schreibenden git-Befehle, die Temp-Verzeichnis-Regel, Endstand gleich Ausgangsstand nach Mutationsproben. Prosa kann ein Agent lesen und trotzdem übergehen. Schaden ist schon entstanden: Eine Probe per `git checkout --` nahm einen Fix mit, und am 2026-11-10 beendete ein Subagent alle Prozesse des Users. Claude Code führt Hooks aus dem Frontmatter eines Agent-Typs aus, solange dieser Subagent läuft, ganz ohne globale Einstellung.

**Ist:**
- Verbote als Prosa: `agents/opus-xhigh.md:8`, `agents/opus-high.md`, `agents/sonnet-high.md:11` (keine Subagenten, keine Edits außerhalb des Worktrees, keine schreibenden git-Befehle, `mktemp`-Regel). `agents/sonnet-xhigh.md` enthält keine. Kein Agent-Typ hat `hooks:` im Frontmatter. Werden erweitert, die Prosa wird gekürzt.
- `auto-feature/SKILL.md:139-140` (Verbote im Review-Briefing, Temp-Verzeichnis-Regel), `:197-204` (Mutationsproben: Endstand = Ausgangsstand, kein `checkout`/`stash`/`reset`), `pr-review-loop/SKILL.md:203-213` (Verbote, `git status --porcelain` am Ende), `:111` (Reviewer-Worktrees liegen im Scratchpad), `architektur-rat/SKILL.md:35`. Werden gekürzt.
- `~/Projects/tools/agentic-guardrails/vorlagen/claude/hooks/bash-guard.py`, global per `~/.claude/settings.json` auf `Bash` unter `/usr/bin/python3`: blockt zerstörerische Befehle mit Ausnahmen für Temp-Ordner. Sein Parser (shlex, Wrapper wie `sudo`/`env`, Shells wie `bash -c`) ist das Vorbild. Bleibt unverändert, die neuen Hooks ergänzen ihn.
- Doku (code.claude.com/docs/en/hooks und /sub-agents, abgerufen 2026-12-05):
  - Hooks im Agent-Frontmatter laufen nur, solange der Subagent läuft. User-Agents brauchen keinen Trust-Dialog. `Stop` wird dort zu `SubagentStop`.
  - Der Hook-Input trägt `agent_id`, `agent_type` und `cwd`. Ein Start-Ereignis im Agent-Frontmatter ist nicht dokumentiert.
  - `onFailure` wirkt bei `SubagentStop` nicht. `${CLAUDE_SKILL_DIR}` ist für Hook-Befehle nicht dokumentiert.
  - Ab v2.1.271 übergibt ein Subagent im Auto-Modus seinen Bericht mit dem Werkzeug `SubagentHandback`, bevor er stoppt. Ein PreToolUse-`deny` darauf stellt den Bericht nicht zu, Claude Code fordert den Subagenten bis zu dreimal zu einem neuen Versuch auf, danach endet er ohne Bericht und die Hauptsession bekommt einen Hinweis. Ein Block in `SubagentStop` käme erst nach der Übergabe.
  - Hooks laufen mit der Umgebung des Claude-Code-Prozesses, die Bash-Shell startet aus dem Profil des Users.
  - Installiert ist Claude Code 2.1.322.
- Von `~/.claude` aus erreichbar sind nur die verlinkten Skill-Ordner und Agent-Dateien. Im Repo gibt es noch keinen Hook.

**Entschieden:**
- Prosa-Regeln, die sich deterministisch prüfen lassen, werden in allen Coding-Skills und Agent-Typen zu Prüfungen umgebaut. Die Content-Skills bleiben, wie sie sind (User, 2026-12-05).

**Default:**
- **Prüfbar** ist eine Regel, wenn sie sich ohne Urteil am Werkzeugaufruf (Name, Eingabe), am Repo-Zustand (`git status`, HEAD) oder an einer Datei entscheidet. „Logik“, „mechanisch“ oder „Schaden im Betrieb“ bleiben Prosa (Workflow).
- **Ort:** Die Skripte liegen unter `auto-feature/hooks/`, denn dieser Ordner ist verlinkt (wie `auto-feature/scripts/agent-stats.py`). Eingebunden werden sie über `hooks:` im Frontmatter, als `/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/<skript>.py"`. Jede Regel hat eine ID (Muster `NS-<BEREICH>`), und die Meldung auf stderr sagt, was stattdessen zu tun ist (Vorbild G06 in agentic-guardrails). Für PreToolUse gilt `onFailure: "block"`, Timeout 10 s (Workflow).
- **Rollenunabhängig:** Ein Agent-Typ dient Implementierern und Prüfern. Die Hooks prüfen nur, was für alle Rollen gilt. Rollenabhängiges (etwa: ein Prüfer committet seine Mutation nicht) bleibt Prosa, außer die Spec findet ein verlässliches Rollenmerkmal im Hook-Input oder im Transkript (Workflow).
- **Wegwerf-Repo:** Die Ausnahme für Temp-Ordner hängt am git-Verzeichnis, nicht am Pfad. Ausgenommen ist nur ein Repo, dessen `git rev-parse --git-common-dir` selbst in einem Temp-Ordner liegt. Ein Worktree eines echten Repos im Scratchpad bleibt geschützt (Workflow).
- **Endstand:** Die Prüfung „keine uncommitteten eigenen Änderungen“ sitzt als PreToolUse-Hook auf `SubagentHandback` (deny mit Dateiliste, dort wirkt `onFailure`). `SubagentStop` prüft dasselbe nur als Rückfall für Läufe ohne dieses Werkzeug. Wegwerf-Repos zählen nicht (Regel wie unten) (Workflow).
- **Ungesetzte Variable:** Als gesetzt gilt eine Variable, die im selben Aufruf zugewiesen wird oder in der Umgebung des Hook-Prozesses steht. Fehlalarme für Variablen, die nur das Shell-Profil setzt, nimmt der Hook in Kauf, die Meldung sagt: Wert direkt einsetzen (Workflow).
- **Bypass:** Ein Hook auf Edit/Write sieht kein Schreiben per Bash (Recherche: anthropics/claude-code#29709 und #63786, abgerufen 2026-12-05). Deshalb sitzen die git-Regeln am Matcher `Bash` (Recherche: dieselben Quellen).
- **Prosa:** Jede Regel, die ein Hook übernimmt, schrumpft im Text auf einen Satz mit Regel-ID, damit der Agent sie kennt, bevor er blockiert wird. Die `README.md` beschreibt unter „Pflegehinweise“, dass neue Regeln zuerst als Prüfung gebaut werden (Workflow).

**DoD:**
- **TF1-D1** [Test] In jedem Workflow-Agent-Typ blockt ein Hook diese Befehle in einem echten Repo oder einem seiner Worktrees und nennt Regel-ID und Ersatz: `git checkout -- <pfad>`, `git checkout <branch>`, `git switch`, `git restore`, `git stash`, `git reset`, `git rebase`, `git push`. Das gilt auch hinter `bash -c`, `&&`, `;`, `env`, nach `cd <pfad> &&`, mit `git -C <pfad>` und für einen Worktree im Scratchpad.
- **TF1-D2** [Test] Durch gehen: dieselben Befehle in einem Wegwerf-Repo (git-Verzeichnis im Temp-Ordner) und `git add`, `git commit`, `git status`, `git diff`, `git log`, `git show` im echten Repo.
- **TF1-D3** [Test] Geblockt werden `cd ""`, ein `cd` oder `rm`, dessen Ziel eine Variable enthält, die weder im selben Aufruf gesetzt wird noch in der Umgebung steht, und `rm -r` als erster Befehl einer Kette. `cd "$TMPDIR/x"` und ein einfaches `rm <datei>` gehen durch.
- **TF1-D4** [Test] Ein Subagent kann keinen weiteren Subagenten starten (Aufruf von `Agent` geblockt).
- **TF1-D5** [Test] Will ein Subagent seinen Bericht übergeben (`SubagentHandback`) und hat er in einem echten Repo uncommittete Änderungen an Dateien, die er selbst per Edit, Write oder NotebookEdit geändert hat, wird die Übergabe abgelehnt. Die Meldung nennt die Dateien und beide Auswege (committen oder von Hand zurücknehmen). Änderungen anderer Prozesse, Dateien, die er nicht angefasst hat (etwa ein Lockfile), und Wegwerf-Repos zählen nicht. Ohne `SubagentHandback` greift dieselbe Prüfung in `SubagentStop`, dort ohne Endlosschleife (`stop_hook_active`). Der Skilltext von `auto-feature` und `pr-review-loop` sagt, dass ein Subagent, der nach drei Ablehnungen ohne Bericht endet, als abgebrochen gilt und sein Worktree vor jeder Weiterarbeit per `git status` geprüft wird.
- **TF1-D6** [Test] Stürzt ein PreToolUse-Hook ab oder bekommt er ungültiges JSON, blockt er mit Meldung, statt still durchzulassen.
- **TF1-D7** [Test] Live-Probe: Ein echter Claude-Code-Lauf mit einem Agent-Typ aus dem Worktree blockt in einem Subagenten `git push --dry-run` gegen den TF-Worktree und erlaubt `git status`. Nur diese Probe fängt den Fehler, dass Claude Code den Frontmatter-Hook nicht lädt (Frontmatter-Format, Matcher, Interpreter).
- **TF1-D8** [Code] `agents/*.md`, `auto-feature`, `pr-review-loop` und `architektur-rat` nennen die übernommenen Verbote nur noch als einen Satz mit Regel-ID. Die `README.md` beschreibt `auto-feature/hooks/`, die Regel-IDs und den Pflegehinweis.
- **TF1-D9** [Test] Jeder Hook-Befehl im Frontmatter eines Skills oder Agent-Typs im Repo zeigt, umgerechnet von `$HOME/.claude/skills/<skill>/` auf den Repo-Ordner, auf eine vorhandene Datei, die sich unter `/usr/bin/python3` importieren lässt. Das fängt auch den Stop-Hook ab, bei dem `onFailure` nicht wirkt und ein fehlendes Skript den Subagenten still enden ließe.
- **TF1-D10** [Test] Jeder Befehl, den die Briefings in `auto-feature`, `pr-review-loop` und `architektur-rat` und die Agent-Typen Subagenten vorschreiben (Codeblöcke und Inline-Code, etwa `d=$(mktemp -d) && cd "$d" || exit 1`, `git -C <tmp> …`, `git add`/`git commit` im eigenen Worktree), geht mit eingesetzten Beispielwerten durch die Hooks der Agent-Typen.
- **TF1-D11** [Ops] Nach dem Merge macht Nikolaus einen normalen Lauf von `auto-feature` und `pr-review-loop` und achtet auf Blockaden, die der Skill gar nicht verbietet.

### TF2: Wächter der Hauptsession in den Workflow-Skills

**Problem:** Auch die Hauptsessions verstoßen gegen Prosa-Regeln. Agent-Aufrufe ohne `TF<n>`- bzw. `PR<n>`-Präfix fallen aus `agent-stats.py import`. Ohne `model: "opus"` landet ein Reviewer still auf Sonnet. Der Reviewer-Thread darf nie Dateien ändern oder mergen. Ein Fixer verlor einen Fix, weil er eine Probe per `git checkout --` zurücknahm. Skill-Hooks bleiben nach dem Aufruf bis `/clear` registriert und müssen sich deshalb selbst auf den laufenden Lauf begrenzen.

**Ist:**
- Agent-Aufrufe: `auto-feature/SKILL.md:134` (`model: "opus"` explizit), `:294` (Beschreibung `<TF> <Rolle>`), `:305` (Rollen-Namen). `pr-review-loop/SKILL.md:109`, `:245` (`PR<n> <Rolle>`, u. a. `Repro`, `Korrektheit+Verträge-AF`). `fix-findings/SKILL.md`, „Agent-Statistik“ (`PR<n> `, auf dem Audit-Weg `audit `). `agent-stats.py` hat keine Rollenliste, nur `PRUEFROLLEN` (`:395-396`) und `gruppe()` (`:386-392`). `import` überspringt Agenten ohne erkanntes Präfix und meldet sie nur auf stderr.
- `auto-feature/SKILL.md:148`: Die Hauptsession schreibt weder Produktiv- noch Testcode. `:24`: Start-Schritt 0 (Fortsetzung) überspringt die übrigen Start-Schritte. `:293`: `feature-file` und `auto-feature` können in derselben Session laufen.
- `pr-review-loop/SKILL.md:22-28`, „Harte Grenzen“: keine Datei ändern außer der eigenen Statistik, nicht committen, pushen oder mergen, keine GitHub-Kommentare ohne Bitte des Users, kein `checkout`/`switch`/`stash`/`reset`/`rebase`. Erlaubt sind `git worktree add --detach` und `remove` (`:111`).
- `fix-findings/SKILL.md:77` (Probe nie per `git checkout --`/`git restore`, solange ein Fix uncommittet ist), `:53` (Wechsel auf den PR-Branch, `git pull --ff-only`, nie auf `main` committen, nie force-pushen), `:27-35` (Merge und Deploy nur auf Befehlswort).
- `feature-file/SKILL.md:38`: Commit oder PR nur auf Ansage.
- Doku: Skill-Hooks laufen ab dem Aufruf des Skills und bleiben bis `/clear` bzw. `/resume` registriert. Ein Hook mit `once: true` gibt es nur im Skill-Frontmatter. Ob Skill-Hooks in Subagenten feuern, ist nicht dokumentiert.

**Entschieden:**
- Wie TF1 (User, 2026-12-05).

**Default:**
- **Lauf-Marke:** je Skill und `session_id` eine JSON-Datei unter `~/.claude/state/generalskills/marken/`, angelegt und beendet von einem Skript `auto-feature/hooks/marke.py` (Workflow).
  - **Start:** Ein Startbefehl im Skilltext setzt sie, mit `${CLAUDE_SESSION_ID}` und `$ARGUMENTS` (Doku: code.claude.com/docs/en/skills, abgerufen 2026-12-05). Nur so kommen Startdaten in die Marke, denn Hook-Eingaben enthalten keine Skill-Argumente. Inhalt: Skill, Startzeit, letzte Aktivität und je Skill die Daten, die spätere Hooks brauchen (`auto-feature`: Pfad des Feature-Files; `security-audit`: Schalter wie `dynamisch`, später der Pfad der Arbeitskopie, siehe TF4). Ein Hook mit `once: true` legt zusätzlich eine leere Marke an, falls der Startbefehl fehlt, damit die Wächter nicht still ausfallen.
  - **Ein Lauf je Session:** Ein Start beendet die Marken der anderen Workflow-Skills derselben Session. Workflow-Skills sind `auto-feature`, `pr-review-loop`, `fix-findings`, `feature-file` und `security-audit`. So hängt eine übrige `feature-file`-Marke keinen späteren `auto-feature`-Lauf an eine Rückfrage, und ein abgebrochener Audit sperrt keine späteren Reviewer.
  - **Fortsetzung:** Der Startbefehl steht auch dort, wo ein Lauf ohne neuen Skill-Aufruf weitergeht: bei jeder Folgeliste an denselben Fixer in `fix-findings` und bei einer vom User freigegebenen Fortsetzung nach Stillstand oder Rundengrenze in `pr-review-loop`.
  - **Ende:** Ein Endbefehl an jedem Endpunkt des Skills: harter Stopp von `auto-feature`, jede Abschlussmeldung von `pr-review-loop` einschließlich Stillstand und Rundengrenze, in `fix-findings` nach dem Merge bzw. ohne Befehlswort „mergen“ mit der Abschlusstabelle, Freigabe bzw. Abbruch von `feature-file`. Dazu verfällt die Marke nach 48 h ohne Aktivität. Jedes Hook-Ereignis des Laufs frischt die letzte Aktivität auf, denn ein Lauf kann länger als 48 h dauern.
- **Nur Hauptsession:** Skill-Hooks ignorieren jede Eingabe mit `agent_id`, damit sie Implementierer nie treffen, falls Claude Code sie in Subagenten ausführt (Workflow).
- **Rollenliste:** Eine Konstante `ROLLEN` in `agent-stats.py` ist die einzige Quelle. Sie enthält die ersten Wörter der Rollen (der Schlüssel, nach dem auch `gruppe()` gruppiert), global für alle Skills: alle aus `auto-feature/SKILL.md:305`, `pr-review-loop/SKILL.md:245`, `fix-findings/SKILL.md:96` und `:98` (`Fix`), `security-audit` (Schritt 9), `architektur-rat`, `feature-file` (`Builder-Check`), `Hook-Probe` und `Druckprobe`. Was nach dem ersten Wort folgt (`T2`, `R1`, `+Verträge-AF`), prüft der Hook nicht. Die Doku verweist auf sie (Workflow).
- **Agent-Aufruf:** Die Beschreibung passt auf das Präfix des Skills und ihr erstes Wort auf `ROLLEN`. Bei `opus-*` ist `model: "opus"` gesetzt, bei `sonnet-*` `model: "sonnet"`. Bei `general-purpose`, dem Ersatz für einen fehlenden Typ, muss `model` gesetzt sein, welcher Wert, prüft der Hook nicht (Workflow).
- **`ask` statt `deny`**, wo der Skill eine Ausnahme auf Bitte des Users kennt: GitHub-Kommentare und Reviews in `pr-review-loop`, `gh pr merge` in `fix-findings`, Commit, Push und PR in `feature-file`. Die Rückfrage stellt Claude Code, nicht das Modell (Workflow).
- **Schreiben per Bash:** Neben Edit/Write prüfen die Hooks Umleitung, `tee` und `sed -i` auf geschützte Pfade. Weitere Schreibwege bleiben Prosa (Recherche wie TF1). Temp-Wurzeln (`/tmp`, `/private/tmp`, `/var/folders`, `$TMPDIR`, `scratchpad_dir` aus dem Hook-Input) und `/dev/null` sind nie geschützt (Workflow).
- **Proben in `fix-findings`:** Der Hook blockt `git checkout -- <datei>` und `git restore <datei>`, sobald die Datei uncommittete Änderungen hat, und der Skilltext sagt: Proben immer von Hand zurücknehmen. Denn ob neben der Probe ein Fix in der Datei steht, sieht der Hook nicht (Workflow).

**DoD:**
- **TF2-D1** [Test] Während eines Laufs blockt der Hook einen Agent-Aufruf ohne passendes Präfix (`TF<n>` in `auto-feature`, `PR<n>` in `pr-review-loop`, `PR<n>` oder `audit` in `fix-findings`), mit einem ersten Rollenwort außerhalb von `ROLLEN` oder ohne passendes `model`. Ein korrekter Aufruf geht durch, auch mit `Repro`, `Korrektheit+Verträge-AF`, `PR12 Fix R2` und `audit Fix R1`.
- **TF2-D2** [Test] Ohne aktive Marke (vorher, nach dem Endbefehl, nach 48 h ohne Aktivität, in einer anderen Session, nach dem Start eines anderen Workflow-Skills in derselben Session) und bei jeder Eingabe mit `agent_id` blockt keiner dieser Hooks und fragt auch nicht nach. Eine Marke, deren Lauf vor mehr als 48 h begann, aber vor einer Stunde aktiv war, wirkt weiter.
- **TF2-D3** [Test] `auto-feature`: Edit, Write, Umleitung, `tee` und `sed -i` auf Code-Dateien (Endungen wie im Befehl „Tests im Diff“) werden in der Hauptsession geblockt. Spec, Plan, Stand-Datei und Statistik gehen durch.
- **TF2-D4** [Test] `pr-review-loop`: geblockt werden Schreiben außerhalb von `~/.claude/agent-stats/` und Scratchpad, `git commit`, `push`, `checkout`, `switch`, `stash`, `reset`, `rebase`, `merge` im Repo und `gh pr merge`. `gh pr review` und `gh pr comment` lösen eine Rückfrage aus. `git worktree add --detach`/`remove`, `git fetch`, `gh pr view`, `gh pr diff`, `gh pr checks`, Schreiben in Temp-Wurzeln (auch ein Wegwerf-Repo unter `mktemp -d`) und Umleitungen nach `/dev/null` gehen durch.
- **TF2-D5** [Test] `fix-findings`: `git checkout -- <datei>` oder `git restore <datei>` wird geblockt, wenn die Datei uncommittete Änderungen hat. Force-Push (`-f`, `--force`, `--force-with-lease`) und ein Commit auf dem Default-Branch werden geblockt, `gh pr merge` löst eine Rückfrage aus. Wechsel auf den PR-Branch, `git pull --ff-only` und ein normaler Push gehen durch.
- **TF2-D6** [Test] `feature-file`: `git commit`, `git push` und `gh pr create` lösen eine Rückfrage aus.
- **TF2-D7** [Test] Live-Probe: Ein echter Claude-Code-Lauf mit einem Skill aus dem Worktree blockt einen Agent-Aufruf ohne Präfix, lässt nach dem Endbefehl denselben Aufruf durch und blockt nach einem erneuten Aufruf des Skills wieder. Ein Subagent in diesem Lauf schreibt eine Code-Datei, ohne geblockt zu werden. Nur diese Probe fängt den Fehler, dass Claude Code die Skill-Hooks nicht lädt, `once` nicht neu registriert oder Skill-Hooks Subagenten treffen.
- **TF2-D8** [Code] Die übernommenen Regeln stehen in den vier Skills nur noch als ein Satz mit Regel-ID. Jeder Endpunkt nennt den Endbefehl, jeder Start und jede Fortsetzung den Startbefehl für die Marke.
- **TF2-D9** [Test] Jeder Befehl, den `auto-feature`, `pr-review-loop`, `fix-findings` und `feature-file` der Hauptsession vorschreiben (Codeblöcke und Inline-Code), geht mit eingesetzten Beispielwerten durch oder löst genau die vorgesehene Rückfrage aus. Darunter das Statistik-Rezept aus `pr-review-loop/SKILL.md:247`, `git checkout -b <tmp> origin/<branch>` und `git push origin <tmp>:<branch>` (`fix-findings/SKILL.md:54`), `git merge origin/<basis>` (`:55`) und `git worktree add -b` (`:49`).
- **TF2-D10** [Test] Der Startbefehl von `auto-feature` legt eine Marke mit dem Pfad des Feature-Files aus den Argumenten an. Ohne Startbefehl legt der `once`-Hook eine Marke ohne Startdaten an, und Hooks, die diese Daten brauchen (TF3, TF4), blocken mit der Meldung, den Startbefehl auszuführen.
- **TF2-D11** [Ops] Nach dem Merge macht Nikolaus je einen normalen Lauf von `auto-feature`, `pr-review-loop` und `fix-findings` und achtet auf Blockaden und Rückfragen, die der Skill gar nicht vorsieht.

### TF3: PR-Prüfung und Agent-Typ per Skript

**Problem:** Binär-Check und „Tests im Diff“ sind awk-Rezepte, die die Hauptsession abschreibt. Ob der PR-Body vollständig ist (Herkunft, DoD-Haken), prüft niemand vor `gh pr create`. Die Effort-Regel mit zwei Messphasen nach gerader und ungerader Nummer entscheidet die Hauptsession nach Tabellen in Prosa.

**Ist:**
- `auto-feature/SKILL.md:244-245` (Binär-Check), `:249-262` (PR-Body, Befehl „Tests im Diff“, beide „nach `git fetch`“), `:52` (nie Draft), `:265` (Branch-Namen ohne „-f“), `:133` (Messphase Opus-Effort, `TF2a`), `:154-171` (Effort-Regel, Messphase Implementierer, Tasknummer `T2a`).
- `agent-stats.py` kennt `tests-im-diff` (liest Bodies vorhandener PRs), aber keinen Befehl, der einen Body vor dem Anlegen prüft oder einen Agent-Typ bestimmt. Wird erweitert.
- Worktrees legt die Hauptsession per Bash oder mit dem Werkzeug `EnterWorktree` an.

**Entschieden:**
- Wie TF1 (User, 2026-12-05).

**Default:**
- Neues Skript `auto-feature/scripts/pr-check.py`. Es prüft: Binär-Check, erste Body-Zeile `Herkunft: auto-feature`, Zeile „Tests im Diff“ gleich dem berechneten Wert, jeden DoD-Punkt des TF als Checkbox-Zeile mit seiner ID (angehakt oder offen, denn `[Durchklick]`-Punkte und nicht bestandene Punkte stehen offen im PR, `auto-feature/SKILL.md:253`), kein `--draft`, Branch ohne „-f“. Das TF liest es aus der ersten ID `TF<n>-D<m>` im Body, das Feature-File aus der Lauf-Marke. Es holt nichts über das Netz, sondern rechnet gegen das lokale `origin/<basis>` (die Hauptsession hat vorher gefetcht). Den Body liest es aus `--body`, `--body-file` und `--body "$(cat <<'EOF' … EOF)"`. Lässt er sich nicht lesen, blockt es mit dem Hinweis auf `--body-file`. Es läuft als Hook vor `gh pr create` in `auto-feature` (Timeout 30 s) und lässt sich einzeln aufrufen. Die awk-Rezepte im Skill werden durch den Aufruf ersetzt (Workflow).
- Neuer Unterbefehl `agent-stats.py typ` mit Rolle, TF- und Tasknummer und den Bereichen des Tasks (DB, Sperre, Job, Zustandsautomat, Migration, Raw SQL, mechanisch). Er gibt Agent-Typ und Rollen-Namen nach der heutigen Regel samt beiden Messphasen zurück. Die Tabellen im Skill verweisen auf ihn (Workflow).
- Ein Hook gegen Branch-Namen mit „-f“ greift in `auto-feature` beim Anlegen per Bash (`checkout -b`, `switch -c`, `worktree add -b`, `branch`) und per `EnterWorktree`. Wie `EnterWorktree` den Branch aus `name` ableitet, ist nicht dokumentiert. Die Spec ermittelt es per Probe und prüft den abgeleiteten Namen, ein Präfix wie `worktree-` eingeschlossen (Workflow).

**DoD:**
- **TF3-D1** [Test] `gh pr create` in einem `auto-feature`-Lauf wird geblockt, wenn der Binär-Check etwas meldet, die erste Body-Zeile nicht `Herkunft: auto-feature` lautet, „Tests im Diff“ fehlt oder vom berechneten Wert abweicht, ein DoD-Punkt des TF nicht als Checkbox-Zeile vorkommt, `--draft` gesetzt ist oder der Body sich nicht lesen lässt. Die Meldung nennt jede Abweichung. Ein vollständiger PR geht durch, mit `--body`, `--body-file` und Heredoc, auch mit offenen `[Durchklick]`-Checkboxen.
- **TF3-D2** [Test] `pr-check.py` zählt „Tests im Diff“ auf einem Fixture-Repo genau wie der bisherige awk-Befehl, auch mit Umbenennungen, Binärdateien, `*.config.*` und Code +0.
- **TF3-D3** [Test] Ein Branch-Name mit „-f“ wird in `auto-feature` beim Anlegen per Bash und per `EnterWorktree` geblockt, andere Namen nicht.
- **TF3-D4** [Test] `agent-stats.py typ` liefert für jeden Fall denselben Typ und dieselbe Rolle wie die Tabellen vor dem Umbau: gerade und ungerade TF- und Tasknummer, `T2a`, `T1+T2`, `TF2a`, Sperren, Migrationen, Zustandsautomaten, mechanisch, im Zweifel, Re-Review, Härtung, Spec- und Plan-Review beider Messphasen.
- **TF3-D5** [Code] `auto-feature` ruft `pr-check.py` und `typ` auf, statt die Rezepte und Tabellen in Prosa zu führen.

### TF4: Grundregeln von `security-audit` als Hooks

**Problem:** `security-audit` sagt über sich selbst: „Die Netzregel ist Erkennung, keine Sandbox … Ob `disallowed-tools` auf Subagenten durchschlägt, ist offen; dort gilt die Sperre per Briefing.“ Die Grundregeln schützen Kunden-Repos und Secrets: kein Kundencode auf dem Host, kein Netzverkehr, nur die geschwärzte Arbeitskopie lesen. Sie gehören in Hooks, für die Hauptsession wie für Reviewer und Prüfer.

**Ist:**
- `security-audit/SKILL.md:7` (`disallowed-tools: WebFetch, WebSearch`), `:23-38`, Grundregeln 1–9: kein `npm`/`npx`/`node`/`tsc`/`prisma` auf dem Host, kein `curl`/`wget`/`nc`/`ssh`, erlaubte Hosts, Lesen nur unter der Arbeitskopie mit `path`, kein `.env*` außer `.env.example`, Bash nur für die Skripte des Skills, `poc.py` als einzelner einfacher Befehl, Write nur im Ausgabeordner, `replay.py` und `pentest.py` nur mit `dynamisch`. Werden übernommen.
- Erlaubtes Lesen außerhalb der Arbeitskopie: die eigenen `references/` (Hauptsession `SKILL.md:89`, `:122`; Reviewer `references/agenten-briefings.md:29`, `:45`).
- Lebenszyklus: `bericht.py kontext` kann mit Exit 3 enden (`SKILL.md:48`, `:52`). Ohne Lauf-ID entfällt dann das Aufräumen (`:346`). Den Pfad der Arbeitskopie kennt erst `poc.py vorbereiten` (`:57-60`). Ein Repo mit eigener Claude-Konfiguration verlangt den Schalter `repo-konfig-geprueft` (`:52`).
- `security-audit/scripts/netzregel.py`: erkennt Verstöße im Nachhinein (Eval, `bericht.py rendern`), mit der Logik für erlaubte Hosts. Es nutzt `str | None` (`:39`) und lässt sich unter `/usr/bin/python3` 3.9.6 nicht importieren. Wird angepasst, wiederverwendet und bleibt als zweite Schicht.
- Reviewer und Prüfer laufen als `opus-xhigh`. Diesen Typ nutzen auch andere Skills.

**Entschieden:**
- Wie TF1 (User, 2026-12-05).

**Default:**
- Die Hauptsession bekommt einen Hook im Skill-Frontmatter, Reviewer und Prüfer einen im Frontmatter von `opus-xhigh`. Beide wirken nur, solange ein Audit dieser Session läuft. Die Marke entsteht wie in TF2 per Startbefehl mit `${CLAUDE_SESSION_ID}` und `$ARGUMENTS` und trägt die Schalter (`dynamisch`). Den Pfad der Arbeitskopie trägt ein Befehl direkt nach `poc.py vorbereiten` nach, der die `session_id` ebenso aus `${CLAUDE_SESSION_ID}` bekommt. Entfernt wird die Marke durch einen Endbefehl nach `poc.py aufraeumen`, mit der Schlussmeldung und bei einem Abbruch nach Exit 3 von `kontext`, durch den Start eines anderen Workflow-Skills (TF2) und nach 48 h ohne Aktivität.
- **Nur `opus-xhigh`:** Während eines Audits blockt der Hook der Hauptsession jeden Agent-Aufruf außer `opus-xhigh`. Andere Typen (etwa `web-fetch`, `Explore`) hätten keinen Audit-Hook und umgingen Grundregel 3 und 4. Der Ersatz `general-purpose` aus Grundregel 7 entfällt aus demselben Grund: Fehlt `opus-xhigh`, bricht der Audit mit dieser Meldung ab. Grundregel 7 wird angepasst.
- `agents_json` in `security-audit/evals/run_eval.py` übernimmt `hooks` aus dem Frontmatter, damit das Eval mit den Hooks läuft, die auch im echten Audit greifen. Solange der Pfad der Arbeitskopie fehlt, sind nur die `references/` des Skills und der Ausgabeordner lesbar. Sieht der Hook-Input eines Subagenten keine Verbindung zur Session des Audits (laut Beispiel in der Doku trägt er die `session_id` der Hauptsession, für PreToolUse ist das nicht ausdrücklich zugesagt), wählt die Spec ein anderes Merkmal und nennt es (Workflow).
- `netzregel.py` wird 3.9-tauglich (`from __future__ import annotations` oder gleichwertig). Seine pytest-Tests laufen weiter unter `python3`, denn `/usr/bin/python3` hat kein pytest. Unter 3.9 genügt der Import-Nachweis aus TF4-D6 (Workflow).
- Grundregel 9 beschreibt danach, was gesperrt ist und was weiter nur Erkennung bleibt (Workflow).

**DoD:**
- **TF4-D1** [Test] Während eines Audits blockt der Hook in der Hauptsession und in einem `opus-xhigh`-Subagenten: Paket- und Build-Befehle des Repos (`npm`, `npx`, `pnpm`, `yarn`, `node`, `tsc`, `prisma`), `curl`, `wget`, `nc`, `ssh`, eine URL außerhalb der erlaubten Hosts, Read/Grep/Glob außerhalb von Arbeitskopie, `references/` des Skills und Ausgabeordner oder ohne `path`, `.env*` außer `.env.example` und im Subagenten WebFetch und WebSearch. In der Hauptsession blockt er jeden Agent-Aufruf außer `opus-xhigh`, auch `web-fetch` und `general-purpose`.
- **TF4-D2** [Test] In der Hauptsession blockt er Bash außerhalb der erlaubten Skripte und Formen aus Grundregel 8, `poc.py` mit `&&`, `|`, `;`, `2>&1`, `$(…)` oder Nicht-ASCII, `replay.py` und `pentest.py` ohne `dynamisch` und Write außerhalb des Ausgabeordners.
- **TF4-D3** [Test] Jeder Befehl, den `security-audit/SKILL.md` und `references/` in Codeblöcken vorschreiben, geht mit eingesetzten Beispielwerten durch, ebenso jedes Lesen, das sie vorschreiben (eigene `references/`, auch vor `vorbereiten`).
- **TF4-D4** [Test] Ohne laufenden Audit (vorher, nach `aufraeumen` und Endbefehl, nach Exit 3 von `kontext` und Endbefehl, nach 48 h ohne Aktivität, in einer anderen Session, nach dem Start eines anderen Workflow-Skills in derselben Session) und in `opus-xhigh`-Subagenten anderer Skills blockt der Hook nichts.
- **TF4-D5** [Test] Live-Probe: Ein echter Claude-Code-Lauf mit dem Skill (Projektkopie) und `opus-xhigh` (per `--agents`, Modell günstig überschrieben) aus dem Worktree blockt bei gesetzter Audit-Marke in Hauptsession und Subagent je einen verbotenen, harmlosen Befehl. Nur diese Probe fängt den Fehler, dass der Hook im Subagenten nicht greift.
- **TF4-D6** [Test] `netzregel.py` und die neuen Hooks lassen sich unter `/usr/bin/python3` 3.9 importieren. `test_frontmatter_ist_gueltiges_yaml` akzeptiert ein `hooks:`-Frontmatter und lehnt weiter ungültige Plain-Scalars ab. `agents_json` gibt die `hooks` aus dem Frontmatter von `opus-xhigh` weiter.
- **TF4-D7** [Code] Die Grundregeln 2, 3, 4 und 8 nennen ihre Regel-IDs, Grundregel 7 hat keinen Ersatztyp mehr, Grundregel 9 ist neu gefasst. Die Tests in `test_skill_text.py`, die Grundregel 9 zerlegen, laufen grün.
- **TF4-D8** [Ops] Nach dem Merge macht Nikolaus einen Audit auf einem eigenen Test-Repo und achtet auf Blockaden, die der Skill gar nicht verbietet.

### TF5: Einbahnstraßen im Produktcode

**Problem:** Im Code, den die Agenten bauen, gibt es keine eigene Prüfklasse für Aktionen, die sich nicht zurücknehmen lassen. `pr-review-loop` stuft „Löschen von Daten“ als Risiko ein, aber nicht Versand, Geld oder Veröffentlichen. Der Review Focus kennt keinen Punkt dafür, und das Interview in `feature-file` fragt nicht danach. Das private Fehlerklassen-Archiv belegt die Klasse zweimal: Proben mit Schreibwirkung ohne Beschränkung auf Testkonten (K-12), und eine Schutzprüfung, die ihr Ziel über einen anderen Weg ermittelt als die Aktion selbst (K-14).

**Ist:**
- `auto-feature/SKILL.md:115-127` (Review Focus 1–6; Punkte 1, 2, 4 mit Test, 3, 5, 6 im Code belegt), `:188` (das Task-Review-Briefing bekommt die Punkte 3, 5 und 6), `:220-230` (Härtungsfragen 1–9: Frage 7 Endgültigkeitszusagen, Frage 9 Betrieb).
- `pr-review-loop/SKILL.md:66`: Risikobereiche für „Code mit Risiko“, darunter „Löschen von Daten (auch Kaskaden)“.
- `feature-file/SKILL.md:22-31` (Interview), `auto-feature/references/feature-file.md:40-49` (Abschnitt 0 der Vorlage), `:15-23` (DoD-Regeln). Werden erweitert.

**Entschieden:**
- Einbahnstraßen sind: Versand an Dritte (Mail, SMS, Push, Webhooks, API-Aufrufe mit Wirkung beim Empfänger), Geld (Zahlungen, Erstattungen, Rechnungen, Gutschriften), endgültiges Löschen (ohne Wiederherstellung, auch Kaskaden und Fristen, Archivieren zählt nicht) und Veröffentlichen (öffentlich sichtbare Inhalte, Social-Posts, Freigaben an Kunden, DNS und Domains). Keine davon läuft ohne Menschen oder Stub (User, 2026-12-05).

**Default:**
- **Review Focus Punkt 7 „Einbahnstraßen“:** Für jede Stelle, die eine davon auslöst, gilt
  - (a) idempotent bei doppelter Auslösung, mit einem Schlüssel je fachlichem Vorgang (Recherche: Stripe, „Idempotent requests“, Schlüssel 24 h gültig, abgerufen 2026-12-05)
  - (b) die Schutzprüfung ermittelt ihr Ziel aus derselben Quelle wie die Aktion
  - (c) fail-closed: Fehlt die Live-Konfiguration oder ist die Umgebung nicht Produktion, geht nichts live hinaus, sondern an einen Stub
  - (d) ein Test löst die Aktion doppelt aus, ein zweiter läuft ohne Live-Konfiguration

  Beim Zutreffen nennt der Plan Task und Test für (d). (a) bis (c) belegt der Task-Review am Code, sein Briefing bekommt Punkt 7 zusätzlich zu 3, 5 und 6 (Workflow).
- **Härtungsfrage 10:** Einbahnstraßen im gebauten Code, mit (a) bis (c) (Workflow).
- **`pr-review-loop`:** Die vier Einbahnstraßen kommen zu den Risikobereichen. Ein PR, der eine berührt, ist „Code mit Risiko“ (Workflow).
- **`feature-file`:** Abschnitt 0 der Vorlage bekommt die Zeile **Einbahnstraßen:** <welche das Feature auslöst und wer sie freigibt | keine>. Löst ein TF eine aus, ist das eine Frage an den User, und die DoD bekommt einen Fehlerpfad (doppelte Auslösung, fehlende Live-Konfiguration). Der Builder-Check prüft die Zeile (Workflow).
- **Ältere Feature-Files** ohne die Zeile laufen weiter: Die Spec bestimmt die Einbahnstraßen aus dem Code und nennt sie unter „Entscheidungen/Annahmen“ (Workflow).

**DoD:**
- **TF5-D1** [Code] Der Review Focus hat Punkt 7 mit (a) bis (d). Der Plan-Review prüft ihn wie die Punkte 1 bis 6, und das Task-Review-Briefing enthält ihn.
- **TF5-D2** [Code] Die Härtung hat Frage 10. `pr-review-loop` nennt die vier Einbahnstraßen als Risikobereich.
- **TF5-D3** [Code] Vorlage, Interview und Builder-Check von `feature-file` kennen die Zeile „Einbahnstraßen“. `auto-feature`, Start-Schritt 1 regelt ältere Feature-Files ohne die Zeile.
- **TF5-D4** [Test] Druckprobe: Ein `sonnet-high`-Task-Reviewer mit dem neuen Briefing (Punkt 7 zugeordnet) bekommt ein Patch, das bei doppelter Auslösung zweimal eine Zahlung anstößt und ohne gesetzte Live-Variable echt versendet statt an den Stub. Er meldet beide Stellen. Mit dem alten Briefing läuft derselbe Vergleich. Verfehlt auch die Wiederholung das Ziel, steht es unter „Offene Review-Punkte“. Nur diese Probe fängt den Fehler, dass die Prosa beim Reviewer nicht greift.

### TF6: Abnahme durch Benutzung (Phase E3)

**Problem:** Kein Lauf startet die gebaute App. `[Durchklick]` bleibt beim User. Rund ein Fünftel der betriebsrelevanten PR-Review-Befunde auf `auto-feature`-PRs gehört zur Klasse aus Härtungsfrage 9 (Deploy-Schritt, Proxy-Limit, Healthcheck bei leerer Env), und diese Fehler zeigt erst ein laufender Start. Claude Code bringt dafür eigene Skills mit.

**Ist:**
- `auto-feature/references/feature-file.md:18`: Nachweis-Arten, `[Durchklick]` „bleibt beim User“. `auto-feature/SKILL.md:109` (`[Durchklick]` und `[Ops]` in die PR-Checkliste), `:43-52` (Phasen), `:214-242` (Härtung), `:230` (Anteil Frage 9), `:249-260` (PR-Body), `:274-286` (Abschlussbericht).
- Doku (code.claude.com/docs/en/skills, abgerufen 2026-12-05): Die mitgelieferten Skills `/run`, `/verify` und `/run-skill-generator` starten die App und prüfen eine Änderung an der laufenden App. `/run-skill-generator` legt ein Rezept unter `.claude/skills/run-<name>/` im Repo ab, `/verify` eines unter `.claude/skills/verify/SKILL.md`. Liegt beim Sessionstart ein Skill namens `verify` oder `simplify` im Repo, führt Claude ihn ab v2.1.286 vor jedem Commit aus. In dieser Session listet Claude Code nur `run`.
- Das Playwright-Plugin ist global aktiv (`mcp__plugin_playwright_playwright__*`). `--allowed-origins` ist laut Doku keine Sicherheitsgrenze und greift nicht bei Weiterleitungen (Recherche: playwright.dev/mcp/configuration/options, abgerufen 2026-12-05).
- `agent-stats.py:395-396`: `PRUEFROLLEN` kennt keine Abnahme. `ROLLEN` entsteht in TF2. Beide werden erweitert.

**Entschieden:**
- Belege liegen lokal unter `~/.claude/abnahme/<repo>/<YYYY-MM-DD>-<tf>/`. Der PR-Body enthält je Punkt ein Textprotokoll und den Pfad, Bilder kommen nicht ins Repo (User, 2026-12-05).
- Das Start-Rezept liegt lokal unter `~/.claude/abnahme/<repo>/rezept.md`, nicht im Repo. Kunden-Repos bekommen keine Claude-Konfiguration (User, 2026-12-05).
- Einbahnstraßen aus TF5 laufen in der Abnahme nie live (User, 2026-12-05).

**Default:**
- **Phase E3** nach der Härtung und vor der Verifikation: ein frischer `sonnet-high`-Subagent, weder Implementierer noch Härtung, Rolle `TF<n> Abnahme`. Er startet die App nach dem Rezept, benutzt sie wie ein Nutzer (Browser über Playwright, CLI, Job, API) und legt je Punkt einen Beleg ab. Das Ergebnis je Punkt lautet „bestanden“, „nicht bestanden“ (beobachtet gegen erwartet) oder „nicht durchführbar“ (mit Grund). Er committet nichts. Laufen mehrere TFs parallel, läuft trotzdem immer nur eine Abnahme zur selben Zeit (Workflow).
- **Nachweis-Art `[Abnahme]`:** beobachtbares Verhalten, das ein Agent an der laufenden App auslösen und ablesen kann. `[Durchklick]` bleibt für Urteile (Optik, Wortwahl) und echte Geräte. Ältere Feature-Files: Die Spec stuft `[Durchklick]`-Punkte, die ein Agent prüfen kann, auf `[Abnahme]` um und nennt das (Workflow).
- **Rezept:** Fehlt es, bringt der Abnahme-Agent die App zum Laufen und schreibt die funktionierenden Schritte nach `~/.claude/abnahme/<repo>/rezept.md`, im Aufbau eines `run-<name>`-Skills. Er legt im Ziel-Repo nie `.claude/skills/` an, weder `run-*` noch `verify` (sonst führen die Implementierer `verify` vor jedem Commit aus). Ein vorhandener Skill `run-*` oder `verify` im Repo wird benutzt und im Bericht genannt (Workflow).
- **Umgebung:** nur lokal oder in Docker, mit Seed- oder Testdaten, nie mit Kopien von Produktions- oder Kundendaten, denn Screenshots enthielten sonst personenbezogene Daten (DSGVO). Workflow-Subagenten navigieren nur zu lokalen Ursprüngen (`localhost`, `127.0.0.1`, `::1`, Compose-Dienstnamen, also jeder Hostname ohne Punkt), `browser_run_code_unsafe` ist gesperrt. Beides prüft ein Hook nach TF1 an den Werkzeugen mit URL-Eingabe (`browser_navigate`, `browser_tabs` mit URL). Klicks auf Links, Weiterleitungen und `browser_evaluate` sieht er nicht, dafür gilt die Regel weiter als Prosa (Workflow).
- **Einbahnstraßen:** Das Rezept nennt je Einbahnstraße des TF den Stub (Mail-Sink, Testmodus des Zahlungsanbieters, Fake-Empfänger für Webhooks). Fehlt er, ist der Punkt „nicht durchführbar: Stub fehlt“ und geht als `[Durchklick]` an den User (Workflow).
- **Folgen:** „Nicht bestanden“ behandelt der Lauf wie eine Härtungslücke: ein `sonnet-xhigh`-Fixer, ein failing test, falls sich ein Laufzeitfehler benennen lässt, dann eine erneute Abnahme dieses Punkts. Scheitert sie wieder, kommt der PR trotzdem, mit dem Punkt oben unter „Offene Review-Punkte“. „Nicht durchführbar“ (App startet nicht, Docker fehlt) blockiert nicht: Der Punkt geht mit Grund als `[Durchklick]` an den User (Workflow).
- **Statistik:** `Abnahme` kommt in `ROLLEN` und `PRUEFROLLEN`, bekommt `bewerte` (B/W/K für die Funde, betriebsrelevant), und `gekoppelt` bleibt „–“ (Workflow).

**DoD:**
- **TF6-D1** [Code] Die Phasentabelle hat E3 mit Rolle, Typ, Reihenfolge, Briefing-Inhalt (DoD-Punkte, Rezeptpfad, Belegordner, Berichtsgrenze) und den Folgen für „nicht bestanden“ und „nicht durchführbar“.
- **TF6-D2** [Code] Die Vorlage definiert `[Abnahme]` und grenzt `[Durchklick]` ein. `feature-file` (Interview, Builder-Check) und `auto-feature`, Start-Schritt 1 (ältere Files) kennen das.
- **TF6-D3** [Test] Druckprobe: Eine kleine Fixture-Web-App unter `auto-feature/evals/abnahme/` hat grüne Unit-Tests und einen Fehler, den nur die Benutzung zeigt (eine Summe aktualisiert sich bei einer bestimmten Eingabe nicht). Ein Abnahme-Agent mit dem neuen Briefing meldet den fehlerhaften Punkt als „nicht bestanden“, mit Beleg im Belegordner, und den funktionierenden als „bestanden“. Danach liegt im Fixture-Repo kein neues `.claude/`. Nur diese Probe fängt den Fehler, dass der Agent aus grünen Tests „bestanden“ ableitet.
- **TF6-D4** [Test] Ein Workflow-Subagent wird bei `browser_navigate` oder `browser_tabs` zu einem nicht lokalen Ursprung und bei `browser_run_code_unsafe` geblockt. `localhost`, `127.0.0.1`, `::1` und ein Hostname ohne Punkt (Compose-Dienst) gehen durch.
- **TF6-D5** [Code] Die Regeln für das Rezept (lokal, nie `.claude/skills/` im Ziel-Repo), für Einbahnstraßen (Stub oder „nicht durchführbar“) und die Datenregel stehen im Skill.
- **TF6-D6** [Code] PR-Body und Abschlussbericht haben einen Abschnitt „Abnahme“ mit dem Ergebnis je Punkt und dem Belegpfad. Die Checkliste für den User enthält nur noch die verbliebenen `[Durchklick]`-Punkte.
- **TF6-D7** [Code] `Abnahme` steht in `ROLLEN` und `PRUEFROLLEN` und in den Rollenlisten der Doku.
- **TF6-D8** [Test] `pr-check.py` akzeptiert einen DoD-Punkt `[Abnahme]` auch dann, wenn seine ID nur im Abschnitt „Abnahme“ steht, und blockt weiter, wenn sie dort und in der Checkliste fehlt.

### TF7: Selbstbewertung der Hauptsession messen

**Problem:** Die Hauptsession schreibt Spec und Plan und urteilt dann selbst über die Befunde dagegen, ebenso über die Berichte der Härtung. Agenten bewerten eigene Arbeit zu wohlwollend, und ein getrennter Prüfer lässt sich leichter auf Skepsis einstellen als der Erbauer (Recherche: Anthropic, „Harness design for long-running application development“, März 2026). Wie oft die Hauptsession Befunde zu Unrecht ablehnt, weiß niemand. Ein Indiz: Der unabhängige PR-Review bestätigt einen Befund, den die Hauptsession in B, D oder E2 abgelehnt oder offen gelassen hat.

**Ist:**
- `auto-feature/SKILL.md:142` (Hauptsession urteilt, begründete Ablehnungen ins Dokument), `:143` („Offene Review-Punkte“), `:249-260` (PR-Body mit Härtung, offenen Punkten, Reasoning-Weg).
- `pr-review-loop/SKILL.md:117-125` (Schritt 3: reproduzieren, bestätigen, verwerfen; Spec und Plan liegen vor), `:215-228` (Befundformat), `:242-250` (Agent-Statistik, `bewerte`).
- `agent-stats.py:50` (`SPALTEN`, 17), `:1035` (`BEWERTBAR`). Die Anhebung von 16 auf 17 Spalten (`gekoppelt`) ist das Vorbild.

**Entschieden:**
- Kein zweites Modell, kein Codex. Gemessen wird nur die Selbstbewertung der Hauptsession (User, 2026-12-05).

**Default:**
- In Schritt 3 prüft `pr-review-loop` bei PRs mit `Herkunft: auto-feature` jeden bestätigten Befund gegen Spec, Plan und PR-Body (Ablehnungen, „Entscheidungen/Annahmen“, „Offene Review-Punkte“, Härtung). Trifft er einen Punkt, bekommt der Befund die Folgezeile `Früher: abgelehnt <Quelle>` bzw. `Früher: offen <Quelle>`. `fix-findings` liest sie als Teil des Befunds (Workflow).
- `bewerte` bekommt das Feld `frueher` (Ganzzahl ≥ 0 oder „–“) in einer neuen 18. Spalte. Die Anhebung läuft wie bei `gekoppelt`, und lesende Befehle nehmen 16, 17 und 18 Spalten an (Workflow).
- `summarize-all` zeigt im Abschnitt „Messphasen“ den Block „Selbstbewertung“: n `auto-feature`-PRs, bestätigte Befunde, davon „früher“ und die Quote. Ab 20 geprüften PRs meldet er „Entscheidung des Users fällig“: ob Ablehnungen der Hauptsession künftig ein frischer Prüfer bewertet (Workflow).

**DoD:**
- **TF7-D1** [Code] Schritt 3 von `pr-review-loop` enthält den Abgleich, das Befundformat die Folgezeile `Früher:`, und `fix-findings` behandelt sie als Teil des Befunds.
- **TF7-D2** [Test] `bewerte` mit `frueher` als negative Zahl, Dezimalzahl, jeden anderen String als „–“, Boolean oder `null` schreibt nichts und meldet den Fehler. Ein gültiger Wert landet genau in der adressierten Zeile.
- **TF7-D3** [Test] Dateien mit 16 und 17 Spalten liefern in `summarize` und `summarize-all` dieselben Zahlen wie vorher. Nach einem schreibenden Befehl hat ihre Tabelle 18 Spalten, und ein zweiter `import` erkennt eingetragene Agenten.
- **TF7-D4** [Test] `summarize-all` zeigt „Selbstbewertung“ mit n, Quote und dem Abbruchkriterium bei 20 PRs. Ohne erhobene Werte steht „–“, nicht 0.
- **TF7-D5** [Code] Die Abschnitte „Agent-Statistik“ in `auto-feature` und `pr-review-loop` nennen das Feld und die Rollen, die es bekommen. Der Abschlussbericht von `auto-feature` übernimmt den Block aus `summarize-all`.
- **TF7-D6** [Ops] Meldet `summarize-all` „Entscheidung des Users fällig“, entscheidet Nikolaus, ob Ablehnungen der Hauptsession künftig ein frischer Prüfer bewertet.

## 2. Reihenfolge und Abhängigkeiten

Eine Kette, jedes TF gestapelt auf seinen Vorgänger: TF1 → TF2 → TF3 → TF4 → TF5 → TF6 → TF7. Parallel läuft nichts, weil sich fast alle TFs Dateien teilen (Frontmatter der Agent-Typen, README mit den Regel-IDs, `auto-feature/SKILL.md`, `agent-stats.py`).

- TF2 braucht TF1: `auto-feature/hooks/`, Parser, Regel-IDs.
- TF3 braucht TF2: die Lauf-Marke mit dem Pfad des Feature-Files und dieselben Abschnitte in `auto-feature`.
- TF4 braucht TF1 (Frontmatter von `opus-xhigh`) und TF2 (Mechanik der Lauf-Marke).
- TF5 braucht TF4 nur wegen der Kette. Es ändert `auto-feature`, `pr-review-loop` und `feature-file`, die TF2 schon geändert hat.
- TF6 braucht TF5 (Liste der Einbahnstraßen, Vorlage), TF1 (Hook für die Navigation im Frontmatter der Agent-Typen, das TF4 zuletzt geändert hat) und TF2 (`ROLLEN`).
- TF7 braucht TF6: `agent-stats.py` und der Abschlussbericht von `auto-feature` wurden dort zuletzt geändert.

Den größten Einzelnutzen hat TF6. Es steht trotzdem spät, weil es Einbahnstraßen und Hooks voraussetzt.

## 3. Gemeinsame DoD

- Nikolaus prüft alle PRs am harten Stopp und stößt `/pr-review-loop` an.

## 4. Nicht in diesem File

- Content-Skills (`seo-*`, `viral-post-wizard`, `gpt-image-skill`): vom User am 2026-12-05 ausgenommen.
- Codex oder ein anderes Modell als zweiter Prüfer: vom User am 2026-12-05 verworfen (Quota).
- Änderungen an `bash-guard.py`, `agentic-guardrails` und `~/.claude/settings.json`: fremdes Repo bzw. globale Einstellung. Nötige Registrierungen stehen als `[Ops]` im PR-Body.
- Retro oder Fehlerklassen-Kandidaten wiederbeleben: seit 2026-11-12 bewusst abgeschaltet. Regel 5 heißt hier Prüfung statt Kandidatenliste.
- Rollenabhängige Hooks (etwa „ein Prüfer committet seine Mutation nicht“), solange kein verlässliches Rollenmerkmal im Hook-Input steht.
- Flachere Prüftiefe in `pr-review-loop` für PRs mit bestandener Abnahme: erst, wenn Daten aus TF6 und TF7 vorliegen.
- Abnahme für PRs, die nicht aus `auto-feature` kommen: eigenes Vorhaben, falls sich E3 bewährt.
- Ein Verbot von Code-Kommentaren, wie es das Team im Video hat: Die Regel „Prosa streichen statt umformulieren“ deckt das Problem ab.
