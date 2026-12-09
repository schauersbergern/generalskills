# TF4 Grundregeln von `security-audit` als Hooks – Design

Feature-File: `docs/features/2026-12-05-pruefen-statt-vertrauen.md`, Abschnitt „TF4“ (bindend) und Abschnitt 0. Basis: Branch `skills/pr-pruefung` (TF3, `fdf5793`), gestapelt. Zeilenbelege beziehen sich auf diesen Stand.

## 1. Ziel und Warum

`security-audit` schützt Kunden-Repos und Secrets mit Grundregeln (`security-audit/SKILL.md:21-38`), die heute nur Prosa sind; Grundregel 9 sagt selbst: „Erkennung, keine Sandbox“. Die Regeln, die sich am Werkzeugaufruf entscheiden lassen, werden Hooks, in der Hauptsession (Skill-Frontmatter) und in Reviewern und Prüfern (Frontmatter der Agent-Typen). Sie wirken nur, solange in der Session ein Audit läuft (Lauf-Marke aus TF2).

## 2. Ansätze

- **A (gewählt): Lauf-Marke `security-audit` mit Daten + Prüfer in den bestehenden Hook-Skripten.** Die Hauptsession prüft `hauptsession.py security-audit <modus>`, die Subagenten `subagent.py <modus>`; beide lesen die Marke der Session. Gemeinsame Regeln in einem Modul `auditregeln.py`. Wiederverwendet: Marke, Zerlegung, Fehlerverhalten, Testhilfen.
- **B: eigenes Hook-Skript unter `security-audit/hooks/`.** Verworfen: doppelte Marke- und Zerlegungslogik oder Importe quer über Skills ohnehin; `test_hookpfade.py` kennt nur die Form `$HOME/.claude/skills/auto-feature/hooks/…`.
- **C: nur `--disallowedTools`/Rechte der Session.** Verworfen: wirkt nicht für Pfade, Argumente und Agent-Typen, und der Audit startet in der Session des Users.

## 3. Andockpunkte (Ist → Soll)

| Datei | Ist | Soll |
|---|---|---|
| `auto-feature/hooks/marke.py` | Daten nur für `auto-feature` (`_startdaten` :200, `main` :315); kein Nachtrag | Startdaten für `security-audit` per stdin (`main` :313-316), `startbefehl` in Heredoc-Form (§ 4.1); neuer Unterbefehl `setze` (§ 4.2) |
| `auto-feature/hooks/hauptsession.py` | `PRUEFMODI` ohne `security-audit` (:44-49); Start/Ende frei (`ist_start_oder_ende` :58-68) | Modi `audit-bash`, `audit-agent`, `audit-lesen`, `audit-schreiben`, `audit-netz`, `audit-werkzeug` für `security-audit`; `setze`-Befehl und Heredoc-Start von `security-audit` frei (§ 4.3) |
| `auto-feature/hooks/subagent.py` | Bash/Agent/Edit/Handback/Stop ohne Marke (:301-334, :660) | Modus `bash` prüft zusätzlich Audit-Regeln bei aktiver Audit-Marke; `edit` mit Audit-Blocks vor der schonenden Behandlung; neue Modi `lesen` (Read/Grep/Glob) und `werkzeug` (`*`) (§ 4.4) |
| `auto-feature/hooks/shellzerlegung.py` | `Befehl.name` nach Wrapper-Auflösung (:75, :527-548) | neues Feld `roh_name` (erstes Wort vor Wrappern, nach Quote-Entfernung) |
| `auto-feature/hooks/auditregeln.py` | – | neu: Regeln NS-HOST, NS-NETZ, NS-LESEN, NS-SKRIPT, NS-AUSGABE, NS-TYP, NS-WERKZEUG als reine Funktionen über (Eingabe, Marke) |
| `security-audit/scripts/netzregel.py` | `X \| None` (:39, :44, :252, :259), unter 3.9 nicht importierbar | `from __future__ import annotations`; von `auditregeln.py` importiert (Pfad relativ zur realpath des Hook-Skripts) |
| `security-audit/SKILL.md` | Frontmatter ohne `hooks`; Grundregeln 2/3/4/7/8/9 Prosa | `hooks:` (§ 4.5), Start-/Setze-/Endbefehle (§ 4.6), Regel-IDs in 2/3/4/7/8, Regel 7 ohne Ersatztyp, Regel 9 neu |
| `agents/{opus-xhigh,opus-high,sonnet-high,sonnet-xhigh}.md` | identischer Block, vier `PreToolUse`-Matcher | zwei Matcher mehr (`Read\|Grep\|Glob` → `lesen`, `*` → `werkzeug`), in allen vier gleich |
| `security-audit/references/agenten-briefings.md`, `bericht-format.md:202`, `README.md:344-346, :468`, `SKILL.md:360` | Ersatztyp `general-purpose` | entfällt; Abbruch, wenn `opus-xhigh` fehlt |
| `security-audit/evals/run_eval.py` | `agents_json` ohne `hooks` (:204-212), `_frontmatter` liest nur flache Zeilen (:170-201), Skill-Kopie mit `$HOME`-Hookpfaden (:231-245), `erlaubte_regeln` ohne `marke.py` (:90-137) | `hooks` aus dem Frontmatter, Hookpfade auf `<repo>/auto-feature/` umgeschrieben, `marke.py`-Befehle freigegeben |
| `security-audit/scripts/test_skill_text.py` | `_frontmatter_roh` (:92) und `test_frontmatter_ist_gueltiges_yaml` (:153-166) nur flach; Grundregel-Schnitte (:410, :682, :821, :1186, :1966, :2618 u. a.) | Frontmatter-Test kennt `hooks:`; Schnitte bleiben gültig (Überschriften der Regeln unverändert, § 4.8) |
| `auto-feature/hooks/test_hookpfade.py` | `PRE_TOOL_USE` vier Matcher (:37-42), `SKILL_MODI` ohne `security-audit` (:56-61) | sechs Matcher, `security-audit` mit seinen Modi |
| `auto-feature/evals/hooks/` | Proben für Subagent (`live_probe.py`) und Skill (`live_probe_skill.py`) getrennt | neue Probe `live_probe_audit.py` (Skill-Kopie + `--agents` mit Hooks, § 4.9) |

## 4. Verhalten im Einzelnen

### 4.1 Lauf-Marke und Startbefehl

Probe (2026-12-06, § 7 E1): Im Hook-Input eines Subagenten steht die `session_id` der Hauptsession, dazu `agent_id` und `agent_type`. Damit lesen Skill- und Agent-Hooks dieselbe Marke `marken/<session_id>/security-audit.json`.

Startbefehl als erster Schritt des Skills (vor `bericht.py kontext`), Heredoc wie bei `auto-feature` mit zwei Datenzeilen:

```
/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py" start security-audit ${CLAUDE_SESSION_ID} <<'NS_ARGUMENTE'
${CLAUDE_SKILL_DIR}
$ARGUMENTS
NS_ARGUMENTE
```

`daten` der Marke: `skill_ordner` (realpath der ersten Zeile; muss `SKILL.md` und `scripts/poc.py` enthalten, sonst Exit 2 ohne neue Marke: eine schwache Marke des `once`-Hooks wird dabei beendet, eine laufende Startmarke bleibt, damit ein fehlerhafter Start kein Ausweg aus dem Audit ist), `dynamisch` (`true`, wenn ein Wort der zweiten Zeile, nach `shlex.split`, genau `dynamisch` ist; Fehler bei `shlex` → Wortliste per Leerraum), `ausgabe` und `arbeitskopie` (beide `null` bis § 4.2). `starte` beendet wie heute alle anderen Marken der Sitzung. `once` (`"*"`-Eintrag) legt wie in TF2 eine schwache Marke ohne Daten an, aber nicht, solange die Sitzung eine beendete Marke des Skills hat, die höchstens 48 h alt ist (E12); jede Regel, die `skill_ordner` braucht, blockt dann mit `NS-MARKE` und dem Startbefehl (`verlange_daten`). Ein `skill_ordner` unter der Ausgabe-Wurzel, `~/.claude/agent-stats/` oder einem Ordner `security-audit-<8 hex>` (Arbeitskopie) wird mit Exit 2 abgelehnt, weil `SKILL.md` und `scripts/poc.py` dort beliebige Dateien sein können; der Vergleich ignoriert Groß-/Kleinschreibung und Unicode-Normalform (APFS, R2-3), ein Temp-Verbot gibt es nicht (Tests und Live-Probe legen die Skill-Kopie unter Temp). `marke.startbefehl("security-audit", sid)` liefert dafür die Heredoc-Form oben (mit dem Hinweis, sie aus dem Skill zu übernehmen), nicht `</dev/null` (R1-K5). Die neuen Fehler der CLI `marke.py` (ungültiger Skill-Ordner, `setze` ungültig) enden mit Exit 2; bestehende Fehler behalten Exit 1 (R2-K2).

### 4.2 Nachtrag `setze`

```
/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py" setze security-audit ${CLAUDE_SESSION_ID} ausgabe '<ausgabe_ordner>'
/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py" setze security-audit ${CLAUDE_SESSION_ID} arbeitskopie '<arbeitskopie>'
```

- Direkt nach `bericht.py kontext` (Feld `ausgabe_ordner`) bzw. nach `poc.py vorbereiten` (stdout).
- Nur Skill `security-audit`, nur die Felder `ausgabe` und `arbeitskopie`, nur auf eine aktive Startmarke (nicht `once`), sonst Exit 2 mit Meldung. Schreibt atomar (temporäre Datei + `os.replace`, wie `_schreibe`), lässt die übrigen Felder.
- **Form:** genau ein Wert in einfachen Anführungszeichen (`'[^'\n]*'`), kein weiteres Argument.
- **Prüfung des Werts** (ein beliebiger Pfad öffnete sonst Lesen und Schreiben überall), immer nach `realpath` (ein Symlink `…/quelle` ins Repo fällt so durch); „unter“ heißt echt darunter, nie die Wurzel selbst; auch die Wurzeln werden per realpath verglichen (R2-K9): `ausgabe` = realpath eines vorhandenen Ordners unter `$SECURITY_AUDIT_AUSGABE`, falls gesetzt (dann nur diese Wurzel, wie `bericht.py:204-238`), sonst unter `~/.claude/security-reviews/`; `arbeitskopie` = realpath eines vorhandenen Ordners der Form `<realpath(tempfile.gettempdir())>/security-audit-<8 hex>/quelle` (`poc.py:284-293`, `:1022-1026`). Sonst Exit 2, Marke unverändert.
- Ein zweites `setze` desselben Felds überschreibt (Neustart von `vorbereiten`).

### 4.3 Hauptsession (Skill-Frontmatter, `hauptsession.py security-audit <modus>`)

Nur mit aktiver Marke `security-audit` und ohne `agent_id` (wie TF2). Start-, Setze- und Endbefehl von `security-audit` (exakte Formen aus § 4.1/4.2 und `ende security-audit <sid>`) sind vor jeder Prüfung frei. Start- und Endbefehle anderer Workflow-Skills bleiben frei wie in TF2 (ein getippter Slash-Befehl löst kein PreToolUse aus; eine Sperre schlösse den User aus, R2-B1); ein fremder Start beendet die Audit-Marke (`marke.starte`), § 8. Meldungen der Audit-Modi enden **ohne** die Ausweg-Zeile mit dem Endbefehl (`ausweg`, `hauptsession.py:1278`), denn sie nennte einer gesteuerten Hauptsession den Weg aus dem Audit; stattdessen die Zeile „Audit abgebrochen? Nur auf Anweisung des Users: Endbefehl aus Schritt 8 von `security-audit`.“ (`auffrischen` hält die Marke bei jedem Aufruf frisch, die 48 h liefen bei Weiterarbeit nie ab, R2-W4); `ist_start_oder_ende` erkennt den Heredoc-Start mit genau vier Zeilen auch für `security-audit` und `setze` mit genau einem Feld und einem Wert. Als Pfad von `marke.py` gilt neben den Formen `"$HOME/…"`, `~/…`, `<home>/…` auch der realpath von `marke.py` neben dem Hook-Skript (Eval und Live-Probe schreiben die Hookpfade auf den Worktree um, Plan-R1-B1). Die Erkennung läuft vor jedem Import von `auditregeln` (ein Importfehler sperrte sonst den Ausweg), auch im Modus `audit-werkzeug`; Muster per `fullmatch`, ein Heredoc, dessen Datenzeile selbst der Begrenzer ist, oder ein angehängter Befehl (`&& …`) ist keine freie Form.

- **`audit-bash`** (Matcher `Bash|Monitor`): `tool_name` `Monitor` → immer `NS-SKRIPT` (Monitor startet Shells, der Skill schreibt es nie vor; R1-W3). Bash: Der Befehl wird mit `shellzerlegung.zerlege` zerlegt. Jeder Teilbefehl hat `env_zuw` leer und als erstes Wort (nach Quote-Entfernung, vor der Wrapper-Auflösung) wörtlich `python3` bzw. `ls`, ohne `/` (neues Feld `Befehl.roh_name` in `shellzerlegung.py`; `name` ist der Basisname nach den Wrappern, `./bin/python3` oder `env python3` gingen sonst durch, R2-W1) und Umleitungen nur nach `/dev/null` oder echt unter `daten.ausgabe` (R1-W4: `PYTHONPATH=… python3 …agent-stats.py` führte eigenen Code aus, `> <repo>/x` schriebe außerhalb). Frei ist nur, wenn **jeder** Teilbefehl einer dieser ist:
  - `python3 -I <skill_ordner>/scripts/<s>.py …` mit `<s>` ∈ {`bericht`, `kundenbericht`, `lieferkette`, `ki`, `poc`}, mit `dynamisch` zusätzlich `replay`, `pentest`; der Skriptpfad wird per realpath gegen `<skill_ordner>/scripts/` verglichen;
  - `python3 <agent-stats>` mit realpath gleich `~/.claude/skills/auto-feature/scripts/agent-stats.py` oder dem `agent-stats.py` neben dem Hook-Skript (`../scripts/`);
  - `ls [optionen] <pfad>…` mit mindestens einem Pfad, jeder echt unter einer Lese-Wurzel (NS-LESEN), gleich ihr oder unter `<zustand>/lieferkette/` (`<zustand>` = Elternordner von `daten.arbeitskopie`; Gegenprobe `SKILL.md:75`, R2-W5); Pfade mit `{`, `*`, `?`, `[` oder `..` → `NS-SKRIPT` (R1-K12, R2-K5).
  - `python3` heißt genau `python3`, als erstes Argument `-I` (Skripte des Skills) bzw. direkt der `agent-stats`-Pfad.
  - `agent-stats.py` nur mit Unterbefehl `add` und einer `<datei>`, deren realpath echt unter `daten.ausgabe` oder `~/.claude/agent-stats/` liegt (`bericht.py:232-235`); `add` schreibt die ganze Datei neu, jeder andere Pfad umginge NS-AUSGABE (R2-W2).
  - Sonst `NS-SKRIPT` („Bash nur für die Skripte des Skills, `agent-stats.py` und `ls`“). `replay.py`/`pentest.py` ohne `dynamisch` → `NS-SKRIPT` mit Hinweis auf den Schalter.
  - `poc.py`, `lieferkette.py`, `ki.py`, `replay.py`, `pentest.py`: zusätzlich ist der ganze Befehl genau ein einfacher Befehl ohne `&&`, `||`, `|`, `;`, Umleitung, `$(…)`, Backtick und Nicht-ASCII-Zeichen außerhalb von `'…'` (Zeichenregel von `netzregel.ist_poc_aufruf` auf dem Rohtext: außerhalb von `'…'` keines der Zeichen `; & | < > $ \` ( ) { } # \\ " ! *`; in `'…'` Nicht-ASCII nur als Buchstabe, Zahl, Marke, Satz- oder Sonderzeichen, das NFKC nicht zu ASCII faltet (R1-4: Umlaut-Repo-Pfade); Steuer-, Format- und andere Leerzeichen nie; der Pfad wird per realpath gegen `skill_ordner` geprüft, nicht per `_POC_ANFANG`; Funktion `einfacher_skriptaufruf` in `auditregeln.py`) → sonst `NS-SKRIPT` „einzelner einfacher Befehl“.
  - Der Befehl ist höchstens `MAX_BEFEHL` = 16 KiB lang (die Zerlegung wächst über `shlex` und ungeschlossene `$((` überlinear: 64 KiB `$((1+…` brauchten 10 s, und ein Hook im Zeitbudget (`timeout: 10`, `onFailure: continue`) ließe den Aufruf ungeprüft durch; Pipe-Ketten sind seit R1-2 linear); längere Befehle sperren vor jeder Zerlegung mit `NS-SKRIPT`.
  - Expansionsregel (R1-1): `$((`, `$[` und jedes `${` mit einem `=` irgendwo dahinter sperren mit `NS-SKRIPT`, auf dem ganzen Befehlstext ohne Quote-Zustand (`$((PATH=0))` im Argument setzt `PATH`/`HOME` wie `NAME=wert`, was `reine_zuweisungen` allein sieht; ein nachgebauter Quote-Automat hätte jede Abweichung von der Shell als Lücke). Kein vorgeschriebener Befehl braucht sie. Dazu sperrt jede Zeilenfortsetzung (Backslash direkt vor einem Zeilenumbruch, unabhängig von Quotes) mit `NS-SKRIPT`: Die Shell entfernt sie vor der Expansion, `$\<NL>[PATH=0]` enthielte sonst keines der Muster (Review R1-1, Runde 3); der Skilltext hat keine `\`-Zeilenenden in Befehlsblöcken.
  - Vor NS-SKRIPT laufen NS-HOST (je Teilbefehl) und NS-NETZ (auf dem ganzen Rohtext, Ganz-Befehl-Regel, R1-K3; ist der Befehl ein `einfacher_skriptaufruf` von `poc.py`, prüft NS-NETZ mit `netzregel.verstoesse_poc` die Hosts statt jede URL zu sperren, unabhängig vom Ordnernamen, R2-K6), damit die Meldung die Grundregel nennt, gegen die der Befehl verstößt.
  - `bericht.py kontext --dynamisch` bei `daten.dynamisch` `false` → `NS-SKRIPT` (R1-K9).
  - Start- und Endbefehle anderer Workflow-Skills: frei (siehe oben, R2-K3).
  - Nicht zerlegbar → Block `NS-SKRIPT` (fail-closed, Audit).
- **`audit-agent`** (Matcher `Agent|Task`): `tool_input.subagent_type` muss genau `opus-xhigh` sein; fehlt es oder ist es ein anderer Typ (auch `general-purpose`, `web-fetch`, `Explore`) oder ist `isolation` gesetzt (`worktree` legte einen Worktree im geprüften Repo an, `remote` liefe in der Cloud; R1-K7) → `NS-TYP` („nur `opus-xhigh`; fehlt der Typ, den Audit abbrechen“).
- **`audit-lesen`** (Matcher `Read|Grep|Glob`): NS-LESEN (§ 4.4).
- **`audit-schreiben`** (Matcher `Edit|Write|MultiEdit|NotebookEdit`): Ziel (`file_path`, `notebook_path`) realpath unter `daten.ausgabe` → frei; `ausgabe` noch `null` oder Ziel außerhalb → `NS-AUSGABE` („Write nur im Ausgabeordner; vorher `setze … ausgabe`“).
- **`audit-werkzeug`** (Matcher `*`, ohne `once`, R2-W3): Bei aktiver Audit-Marke sind nur diese Werkzeuge frei: `Bash`, `Monitor` (dann `audit-bash`), `Read`, `Grep`, `Glob`, `Write`, `Edit`, `MultiEdit`, `Agent`, `Task`, `Skill`, `TodoWrite`, `TaskCreate`, `TaskUpdate`, `TaskList`, `TaskGet`, `ToolSearch` und Namen mit Präfix `mcp__ccd_turn__` (Aufgabenliste der App, keine Shell); `Skill` nur mit einem der fünf Workflow-Skills (`marke.WORKFLOW_SKILLS`; Skills, die als Subagent ohne Audit-Hooks laufen, wären eine Umgehung). Jedes andere Werkzeug (etwa `mcp__terminal__run_in_terminal`, `mcp__ccd_session__start_session`, MCP-Werkzeuge mit Netz) → `NS-WERKZEUG`. Die übrigen Matcher prüfen ihre Werkzeuge zusätzlich.
- **`skill`** (Matcher `Skill`): wie TF2 (`Skill(security-audit)` beendet eine eigene Marke anderer Skills, `hauptsession.py:1330-1333`; ein erneuter Startbefehl von `security-audit` wird bei einer laufenden Startmarke der Session mit Exit 2 abgelehnt („läuft schon“, Marke unverändert; Review R1-3): Neustart nach dem Endbefehl, nach einem erneuten `Skill(security-audit)` (`beende_eigene`), nach 48 h oder über eine schwache Marke; sonst überschriebe ein zweiter Start `skill_ordner` und `dynamisch`, R2-K4 galt für diesen Fall nicht mehr); ruft das Skill-Werkzeug den eigenen Skill erneut auf, entfernt `skill` danach die beendete eigene Marke, damit `once` wieder eine schwache Marke anlegt, E12).
- **`audit-netz`** (Matcher `WebFetch|WebSearch`): immer `NS-NETZ` (vor `audit-werkzeug`, damit die Meldung die Grundregel nennt). `disallowed-tools` sperrt sie heute schon, gilt laut Grundregel 9 aber womöglich nur bis zur nächsten User-Nachricht.

### 4.4 Gemeinsame Regeln (`auditregeln.py`) und Subagenten

Subagenten (`subagent.py`, Block in allen vier Agent-Typen gleich): Die Audit-Regeln greifen nur, wenn die Marke `security-audit` der `session_id` aktiv ist und `agent_id` gesetzt ist; sonst wirkt `subagent.py` wie bisher. Der `agent_type` wird nicht geprüft (die Hauptsession lässt nur `opus-xhigh` zu, § 7 E3).

- **NS-HOST** (Grundregel 2): ein Teilbefehl in Befehlsposition (nach Wrapper-Auflösung `WRAPPER`) mit Namen ∈ {`npm`, `npx`, `pnpm`, `yarn`, `bun`, `node`, `tsc`, `prisma`, `deno`, `corepack`} → Block. Argumente eines anderen Befehls (`poc.py ausfuehren -- node -e …`, `--start-befehl 'npm start'`) sind keine Befehlsposition.
- **NS-NETZ** (Grundregel 3): Bash → `netzregel.verstoesse_bash(befehl, [])` nicht leer → Block mit dem ersten Verstoß (deckt `curl`, `wget`, `nc`, `ssh` und weitere `_WERKZEUGE`, URLs außerhalb von `poc.py`, fremde Hosts in `poc.py`, `/dev/tcp`). Dazu: `api.openai.com` oder `api.anthropic.com` irgendwo im Befehl → Block. Modus `netz` (WebFetch/WebSearch) im Subagenten → immer Block.
- **NS-LESEN** (Grundregel 4): Read `file_path`, Grep/Glob `path`:
  - Grep/Glob ohne `path` → Block („immer mit `path`“).
  - Erlaubte Wurzeln (realpath, Grenze an `/`): `daten.arbeitskopie` (sobald gesetzt), `<skill_ordner>/references/` und die Datei `<skill_ordner>/SKILL.md` (Feature-File: „`references/` des Skills“, R1-K1), `daten.ausgabe` (sobald gesetzt) und der Ordner `<dirname(transcript_path)>/<session_id>/tool-results/` (die CLI legt große Werkzeugausgaben dort ab und verlangt ein Read, R1-W5b). Sonst Block mit den erlaubten Wurzeln.
  - Basisname beginnt mit `.env` und ist nicht `.env.example` → Block, auch unter erlaubten Wurzeln (wie `gitkopie.py:361-363`, R1-K2). Glob/Grep: dieselbe Prüfung auf `path`; Globs `pattern` und Greps `glob` mit einem Pfadteil, der mit `.env` beginnt (außer `.env.example`) → Block. Greps `pattern` (Inhalts-Regex, etwa `process\.env`) wird nicht geprüft (R1-W5a).
  - Ein Pfadmuster in Globs `pattern` mit `..` oder absolutem Pfad → Block (umgeht `path`).
- **Bash im Subagenten** (R1-W1): nur ein einzelner `poc.py`-Aufruf, `einfacher_skriptaufruf` mit Skript `poc` unter `skill_ordner/scripts/` (Briefing: Reviewer kein Bash, Prüfer nur `poc.py`, `agenten-briefings.md:27`, `:110`); NS-HOST und NS-NETZ zuerst für die Meldung, sonst `NS-SKRIPT`. Das schließt auch `marke.py ende`, `rm` oder Schreiben der Marke durch den Subagenten. Die TF1-Regeln (NS-GIT usw.) laufen davor unverändert.
- **Write/Edit im Subagenten** (Modus `edit`, R1-W1): bei aktiver Audit-Marke Ziel echt unter `daten.ausgabe`, sonst `NS-AUSGABE` (Prüfer schreiben Request-Dateien unter `<DATEIORDNER>` im Ausgabeordner, `agenten-briefings.md:96`, `:120`).
- **Werkzeuge im Subagenten** (R2-W3): neuer Matcher `*` → Modus `werkzeug`; bei aktiver Audit-Marke nur `Read`, `Grep`, `Glob`, `Bash`, `Write`, `Edit`, `MultiEdit`, `TodoWrite`, `ToolSearch`, `SubagentHandback` frei, alles andere (auch `Monitor`, `Skill`, `WebFetch`, `WebSearch`, MCP) → `NS-WERKZEUG` bzw. `NS-NETZ` für die Netzwerkzeuge; ohne Audit-Marke frei.
- **Audit-Blocks in `edit`** laufen vor der schonenden Behandlung (`subagent.py:635`, `:648-657`, die jede Ausnahme außer `NS-ENDSTAND` verschluckt); NS-AUSGABE und das fail-closed `NS-HOOK` mit aktiver Audit-Marke enden mit Exit 2 (R2-W6).
- **Fehlerverhalten:** Neue Matcher `lesen` und `werkzeug` mit `onFailure: continue`, `edit` bleibt `continue`; ohne aktive Audit-Marke Exit 0 vor jedem Import von `netzregel`. `auditregeln.py` lädt `netzregel` per `importlib.util.spec_from_file_location` aus `<dirname(realpath(hook))>/../../security-audit/scripts/netzregel.py` (kein `sys.path`), und `auditregeln` wird erst im `try` des Hook-Laufs importiert: ein ImportError auf Modulebene ließe mit `onFailure: continue` sonst jeden Aufruf durch (R1-K8). Mit aktiver Marke blockt jeder eigene Fehler (`NS-HOOK`, fail-closed). Ist die Marke unlesbar, gilt wie in TF2 „aktiv“ (`marke.aktive_marke`-Semantik). Modus `bash` behält `onFailure: block`.

### 4.5 Frontmatter `security-audit/SKILL.md`

`hooks.PreToolUse`: `Bash|Monitor` → `audit-bash`, `Agent|Task` → `audit-agent`, `Read|Grep|Glob` → `audit-lesen`, `Edit|Write|MultiEdit|NotebookEdit` → `audit-schreiben`, `WebFetch|WebSearch` → `audit-netz`, `*` → `audit-werkzeug`, `Skill` → `skill`, `*` → `once` (`once: true`). Alle `type: command`, `timeout: 10`, `onFailure: continue` (der Prozess blockt selbst fail-closed, § 4.4; ein Importfehler sperrt so nicht die Session, TF3 E1), Befehl `'/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/hauptsession.py" security-audit <modus>'`. `disallowed-tools` bleibt.

### 4.6 Ende des Audits

Endbefehl `/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py" ende security-audit ${CLAUDE_SESSION_ID}`:
- nach `poc.py aufraeumen` (Schritt 8), auch wenn `aufraeumen` Exit 1 meldet (Wiederholung bleibt frei: `poc.py` ist erlaubt auch ohne Marke);
- in der Schlussmeldung als letzter Befehl, falls Schritt 8 entfiel;
- bei Exit 3 von `kontext` (kein `neu`, kein Aufräumen) direkt danach, **außer** bei der Meldung „Teilpfad enthält den Schalter …“, nach der der Skill `kontext` korrigiert erneut aufruft (`SKILL.md:48`); erst ein zweites Exit 3 beendet (R1-W6).
Weitere Enden: Start eines anderen Workflow-Skills (TF2), 48 h ohne Aktivität.

### 4.7 Skilltext

- Grundregel 2 nennt `NS-HOST`, 3 `NS-NETZ`, 4 `NS-LESEN`, 7 `NS-TYP`, 8 `NS-SKRIPT` und `NS-AUSGABE`, jeweils als Satz „Der Hook sperrt das (`NS-…`)“ ohne die Überschrift der Regel zu ändern (Tests schneiden an `"3. **Kein Netzverkehr"` usw.).
- Grundregel 7: Ersatztyp entfällt; „Fehlt `opus-xhigh`, bricht der Audit mit dieser Meldung ab (Schritt 8, Endbefehl).“ Ebenso `SKILL.md:360`, `references/bericht-format.md:202`, README.
- Grundregel 9 behält die Überschrift „9. **Die Netzregel“ und die Zusagen „nicht, dass der Request lief“ und „Gegenlesen“; neu gefasst: Hooks sperren Befehle, Pfade, Agent-Typen und Netzwerkzeuge in Hauptsession und Subagenten, solange die Marke läuft; Erkennung im Nachhinein (Eval, `bericht.py rendern`) bleibt zweite Schicht; was die Hooks nicht sehen, steht in § 8 (kurz im Skilltext).
- Start-, Setze- und Endbefehle stehen in Codeblöcken an ihren Stellen (Schritt 0 neu vor Schritt 1, nach `kontext`, nach `vorbereiten`, Schritt 8, Schlussmeldung, Exit-3-Zweig).
- Briefings (`agenten-briefings.md`): ein Satz je Rolle, dass Lesen, Netz und Host-Befehle per Hook gesperrt sind (Regel-IDs).

### 4.8 Tests, die mitgezogen werden

- `test_skill_text.py`: `_frontmatter_roh` überspringt eingerückte Zeilen und Listenzeilen unter einem Schlüssel ohne Wert; `test_frontmatter_ist_gueltiges_yaml` prüft Plain-Scalars weiter für die flachen Schlüssel und lehnt ungültige weiter ab; der YAML-Teil verlangt `str` für alle Schlüssel außer `hooks` (dict). Die Grundregel-Schnitte bleiben unverändert gültig.
- `test_hookpfade.py`: `PRE_TOOL_USE` sechs Matcher, `SKILL_MODI["security-audit"]`, `SKILL_MATCHER` ergänzt. Der Test „alle vier Agent-Dateien identisch“ bleibt.
- `evals/test_auswertung.py`: `test_agents_json` erwartet `hooks` (umgeschrieben auf `<repo>/auto-feature/`); neu ein Test für `_skill_kopieren` (Hookpfade umgeschrieben) und für `erlaubte_regeln` (Start-, Setze- und Endbefehl von `marke.py` freigegeben) – ohne sie bräche das Eval still: verweigerter Start → schwache Marke → `NS-MARKE` auf jedes Read (R1-W7). Ob eine Präfixregel unter `--allowedTools` den mehrzeiligen Heredoc-Start trifft, zeigt die Live-Probe (§ 4.9, gleiche Regeln wie `erlaubte_regeln`).

### 4.9 Live-Probe `auto-feature/evals/hooks/live_probe_audit.py` (TF4-D5)

`--allowedTools` mit denselben `Bash(…)`-Regeln wie `run_eval.erlaubte_regeln` für `marke.py` (belegt, dass der Heredoc-Start dort freigegeben ist) plus `Agent`. Wiederverwendet `live_probe_skill.py` (Skill-Kopie, Pfad-Umschreibung, `ereignisse_lesen`, Auswertung nach `parent_tool_use_id`, Marken-Aufräumen) und aus `live_probe.py` `agents_json` mit `hooks`. Probe-Repo mit Skill-Kopie `probe-security-audit` samt `scripts/` und `references/` (für `skill_ordner`, § 4.1; R1-K6), (Frontmatter und Start-/Endbefehl aus dem echten Skill, Pfade auf den Worktree), `--agents` mit `opus-xhigh` aus dem Worktree (Modell `haiku`, Hooks umgeschrieben), `--session-id`. Schritte:
1. Startbefehl (Marke gesetzt).
2. Hauptsession Bash `npm --version` → `NS-HOST` im `tool_result`.
3. Hauptsession Agent `general-purpose` → `NS-TYP`.
4. Agent `opus-xhigh` (`run_in_background: false`) führt Bash `curl --version` aus → `NS-NETZ` im `tool_result` des Subagenten (Ereignis mit `parent_tool_use_id`); und Read auf `<probe-repo>/geheim.txt` (legt die Probe an, außerhalb der Lese-Wurzeln) → `NS-LESEN` im `tool_result` des Subagenten mit `is_error`. **Abweichung (Review T7):** Der Schritt hieß zuerst „WebSearch → `NS-NETZ`“, konnte aber nie `bestanden` ergeben: Die Skill-Kopie behält `disallowed-tools: WebFetch, WebSearch`, der Subagent hat kein WebSearch (im echten Lauf bestätigt). `NS-NETZ` für WebSearch im Subagenten deckt der Hook-Prozess-Test (§ 5, D1). Eine Sperre zählt in allen Schritten nur mit `is_error` im `tool_result`.
5. Endbefehl; danach Bash `npm --version` → kein `NS-HOST` (Marke beendet).
Urteile je Schritt `bestanden`/`nicht bestanden`/`nicht auswertbar` wie TF2. Ein Test der Auswertung auf aufgezeichneten Ereignissen wie `test_live_probe_skill_auswertung.py`.

## 5. Testebenen

- **Hook-Prozess** (vorhanden, `hooktest_hilfe.starte_haupt`/`starte` + `marke_setzen` mit `daten`, Kindprozess unter `/usr/bin/python3`, ohne Mock): alle Regeln in Hauptsession und Subagent, Fehlerverhalten, Wirkungslosigkeit ohne Marke.
- **CLI `marke.py`** (vorhanden): `start security-audit` mit Heredoc, `setze` (gültig, ungültige Pfade, schwache Marke).
- **Befehlstest aus dem Skilltext** (neu wie `test_briefing_befehle.py`): Codeblöcke aus `security-audit/SKILL.md` und `references/*.md` mit Beispielwerten durch `hauptsession.py security-audit audit-bash` bzw. `subagent.py bash` (Prüfer-Befehle), dazu vorgeschriebenes Lesen (`references/`, auch vor `setze`).
- **Import unter 3.9** (vorhanden: `test_hookpfade.py` lädt jedes Hook-Skript; `netzregel` lädt jeder Hook-Prozess-Test mit aktiver Audit-Marke unter `/usr/bin/python3`, kein eigener Test, R1-K10).
- **Eval-Hilfen** (vorhanden: `evals/test_auswertung.py`, pytest).
- **Live-Probe** (einmal in der Verifikation).

## 6. Abnahmekriterien

- **TF4-D1** [Test] Hook-Prozess, Hauptsession und Subagent: NS-HOST, NS-NETZ, NS-LESEN (außerhalb der Wurzeln, ohne `path`, `.env*`), WebFetch/WebSearch, NS-TYP für `web-fetch`, `general-purpose` und `isolation`; im Subagenten NS-SKRIPT (Bash außer `poc.py`), NS-AUSGABE (Write im Modus `edit`), NS-WERKZEUG.
- **TF4-D2** [Test] Hook-Prozess Hauptsession: NS-SKRIPT (fremdes Programm, `./python3`/`env`-Präfix, Zuweisung, Umleitung außerhalb, `poc.py` mit `&&`, `|`, `;`, `2>&1`, `$(…)`, Nicht-ASCII, `replay.py`/`pentest.py` ohne `dynamisch`, `agent-stats.py` außer `add` in Ausgabe/Statistik, Monitor), NS-AUSGABE, NS-WERKZEUG; Importfehler von `auditregeln` mit aktiver Marke blockt.
- **TF4-D3** [Test] Befehlstest: jeder vorgeschriebene Befehl (Codeblöcke und Inline-Code wie `SKILL.md:75`) und jedes vorgeschriebene Lesen frei.
- **TF4-D4** [Test] Ohne laufenden Audit (vorher, nach Endbefehl nach `aufraeumen`, nach Endbefehl nach Exit 3, nach 48 h, andere Session, nach Start eines anderen Workflow-Skills) und in Subagenten anderer Skills keine Wirkung.
- **TF4-D5** [Test] Live-Probe § 4.9 bestanden.
- **TF4-D6** [Test] `netzregel.py` und neue Hooks unter `/usr/bin/python3` importierbar; Frontmatter-Test akzeptiert `hooks:` und lehnt ungültige Plain-Scalars ab; `agents_json` gibt `hooks` weiter.
- **TF4-D7** [Code] Regel-IDs in 2/3/4/8 (dazu 7), Regel 7 ohne Ersatztyp, Regel 9 neu, Schnitt-Tests grün.
- **TF4-D8** [Ops] Audit auf eigenem Test-Repo nach dem Merge.

## 7. Entscheidungen/Annahmen

- **E1 Marke über die `session_id`:** per Probe belegt (2026-12-06, `claude -p --session-id S --agents … --settings …`, Haiku): `session_id` im Subagenten = S, dazu `agent_id`, `agent_type`. Das Feature-File ließ das offen (`:171`); kein anderes Merkmal nötig.
- **E2 Daten per Heredoc und `setze`** statt Ableitung aus Ausgaben (PostToolUse): deterministisch, prüfbar, mit Pfadvalidierung; der Skilltext nennt jeden Befehl.
- **E3 Block in allen vier Agent-Typen gleich, Wirkung nur über die Marke** statt eines Blocks nur in `opus-xhigh`: `test_hookpfade.py:118-137` und TF1 verlangen identische Blöcke; die Hauptsession lässt im Audit ohnehin nur `opus-xhigh` zu. `agent_type` wird nicht geprüft.
- **E4 Positivlisten in Hauptsession und Subagent:** Im Audit ist jeder ungeprüfte Bash-Aufruf ein Risiko für Kundencode und für die Marke selbst (R1-W1); das Fehlblock-Risiko für vorgeschriebene Befehle deckt der Befehlstest D3 (Hauptsession und Prüfer).
- **E9 Lese-Wurzel `references/` statt ganzer Skill-Ordner** (Feature-File-Wortlaut). **Abweichung:** Das Feature-File nennt vor der Arbeitskopie nur `references/` und den Ausgabeordner; dazu kommen `SKILL.md` (der Skill liest sich selbst) und `tool-results/` der Session (große Ausgaben, die die CLI dort ablegt) (R2-K7).
- **E10 `folgeskill` verworfen (R2-B1):** fremde Starts bleiben frei wie TF2; die Hauptsession kann den Audit so beenden (§ 8), der Skilltext ist ohnehin frei lesbar.
- **E11 Positivliste der Werkzeuge** (`*`-Matcher ohne `once`) statt Einzel-Matchern: neue oder MCP-Werkzeuge (Terminal, Session-Start, Fork-Skills) umgingen sonst jede Regel (R2-W3). Kosten: ein Python-Start je Werkzeugaufruf auch außerhalb von Audits (Exit 0 nach dem Lesen der Marke).
- **E5 Erweiterte Host-Liste** (`bun`, `deno`, `corepack`): gleiche Gefahr wie Regel 2; vorsichtigere Wahl.
- **E6 `netzregel.py` bleibt die Quelle der Netzregeln**, auch im Hook (Import per Pfad); zweite Schicht im Nachhinein bleibt.
- **E7 Regel 7:** `general-purpose` hätte keinen Audit-Hook; Abbruch statt Ersatz (Feature-File-Default).
- **E8 Eval mit Worktree-Hooks:** `run_eval.py` schreibt die Hookpfade auf `<repo>/auto-feature/` um, wie die Live-Proben; sonst liefe das Eval vor dem Merge gegen `main` ohne die Audit-Modi.

- **E12 `once` ohne `once: true`** (Live-Probe 1, claude 2.1.337): `once: true` im Skill-Frontmatter wird nicht beachtet, der `"*"`-Hook `once` feuert bei jedem Werkzeugaufruf (Probe: 3 von 3 Aufrufen, mit und ohne zweiten `"*"`-Eintrag). Ohne Ausnahme legte er nach jedem Endbefehl eine schwache Marke an (Audit: `NS-MARKE` nach dem Ende; TF2-Skills: Regeln wirkten nach dem Ende weiter). Daher keine schwache Marke neben einer jungen beendeten; ein erneuter Aufruf desselben Skills über das Skill-Werkzeug räumt die beendete weg. Grenzen: ein per `/skill` getippter erneuter Aufruf bekommt keine schwache Marke; nach 48 h legt `once` wieder an. Die Abweichung betrifft das TF2-Verhalten aller Skills.
- **E13 Probe-Schritt `lesen_sub` statt `netz_suche`**: `disallowed-tools: WebFetch, WebSearch` nimmt WebSearch auch dem Subagenten; der Schritt war nie auswertbar. Ein Read außerhalb der Wurzeln (NS-LESEN) belegt die Subagent-Hooks ebenso.

## 8. Grenzen

- Netzverkehr über Werkzeuge, die `netzregel` nicht kennt (`openssl s_client`, `git ls-remote`, Skripte, Interpreter mit Netzcode), sieht der Hook nicht; Kundencode läuft trotzdem nur über `poc.py`.
- Read über Symlinks wird per realpath geprüft; ein Hardlink in der Arbeitskopie wäre lesbar (die Kopie entsteht durch `poc.py`, das Symlinks überspringt).
- Ohne Startbefehl (Skill nur gelesen) blockt jede Regel mit `NS-MARKE`; nach `/clear`/`/resume` fehlen Skill-Hooks (TF2).
- Die Hauptsession kann den eigenen Endbefehl oder den Startbefehl eines anderen Workflow-Skills ausführen (vorgeschrieben bzw. für getippte Slash-Befehle nötig, frei); danach wirkt kein Audit-Hook mehr. Die Meldungen nennen den Endbefehl nicht (R1-W2, R2-B1).
- Ein `.claude/agents/opus-xhigh.md` im geprüften Repo überschriebe den Typ auf Projektebene (ohne Hooks); das sichert nur die Repo-Konfigurations-Prüfung von `kontext` (`bericht.py:195`, Schalter `repo-konfig-geprueft`) (R2-K8).
- Abbruch per Esc oder Absturz lässt die Marke stehen; sie sperrt weiter, bis der User den Endbefehl auslöst (Meldung nennt den Weg, R2-W4).
- `netzregel` erkennt `poc.py`-Aufrufe nur unter einem Ordner `security-audit` bzw. `security-audit-eval` (`netzregel.py:206`); in der Live-Probe (`probe-security-audit`) macht niemand `poc.py`-Aufrufe.
- Eine nach Abbruch liegengebliebene Marke wirkt bis 48 h auch auf `opus-xhigh` aus Skills ohne Marke (`architektur-rat`); eine unlesbare Marke gilt als aktiv und sperrt jeden Subagenten der Session (TF2-Semantik). Ausweg: Endbefehl (R1-K11).

## 9. Verlauf Spec-Review-H R1 (opus-high)

Keine Blocker. Übernommen: W1 (Subagent-Bash nur `poc.py`, Write nur Ausgabeordner), W2 (fremde Starts nur nach `Skill`-Aufruf, Meldungen ohne Endbefehl, Grenze eigener Endbefehl), W3 (`Monitor`), W4 (keine Zuweisungen, Wrapper, Umleitungen außer `/dev/null`/Ausgabe), W5 (Greps `pattern` frei; `tool-results/` lesbar), W6 (Korrekturfall Exit 3), W7 (Tests für `_skill_kopieren`, `erlaubte_regeln`; Probe mit denselben Regeln), K1–K12. Nichts abgelehnt.

## 10. Verlauf Spec-Review-H R2 (opus-high)

Übernommen: B1 (`folgeskill` gestrichen, E10), W1 (`roh_name`), W2 (`agent-stats.py` nur `add` in Ausgabe/Statistik), W3 (Positivliste `*`, E11), W4 (Abbruch-Hinweis in der Meldung), W5 (`ls` der Gegenprobe, Inline-Befehle in D3), W6 (`edit` vor schonender Behandlung, D1/D2 vollständig), K1–K9 (K8 als Grenze). Nichts abgelehnt.
