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
| `auto-feature/hooks/marke.py` | Daten nur für `auto-feature` (`_startdaten` :200, `main` :315); kein Nachtrag | Startdaten für `security-audit` (§ 4.1); neuer Unterbefehl `setze` (§ 4.2) |
| `auto-feature/hooks/hauptsession.py` | `PRUEFMODI` ohne `security-audit` (:44-49); Start/Ende frei (`ist_start_oder_ende` :58-68) | Modi `audit-bash`, `audit-agent`, `audit-lesen`, `audit-schreiben`, `audit-netz` für `security-audit`; `setze`-Befehl und Heredoc-Start von `security-audit` frei (§ 4.3) |
| `auto-feature/hooks/subagent.py` | Bash/Agent/Edit/Handback/Stop ohne Marke (:301-334, :660) | Modus `bash` prüft zusätzlich Audit-Regeln bei aktiver Audit-Marke; neue Modi `lesen` (Read/Grep/Glob) und `netz` (WebFetch/WebSearch) (§ 4.4) |
| `auto-feature/hooks/auditregeln.py` | – | neu: Regeln NS-HOST, NS-NETZ, NS-LESEN, NS-SKRIPT, NS-AUSGABE, NS-TYP als reine Funktionen über (Eingabe, Marke) |
| `security-audit/scripts/netzregel.py` | `X \| None` (:39, :44, :252, :259), unter 3.9 nicht importierbar | `from __future__ import annotations`; von `auditregeln.py` importiert (Pfad relativ zur realpath des Hook-Skripts) |
| `security-audit/SKILL.md` | Frontmatter ohne `hooks`; Grundregeln 2/3/4/7/8/9 Prosa | `hooks:` (§ 4.5), Start-/Setze-/Endbefehle (§ 4.6), Regel-IDs in 2/3/4/7/8, Regel 7 ohne Ersatztyp, Regel 9 neu |
| `agents/{opus-xhigh,opus-high,sonnet-high,sonnet-xhigh}.md` | identischer Block, vier `PreToolUse`-Matcher | zwei Matcher mehr (`Read\|Grep\|Glob` → `lesen`, `WebFetch\|WebSearch` → `netz`), in allen vier gleich |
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

`daten` der Marke: `skill_ordner` (realpath der ersten Zeile; muss `SKILL.md` und `scripts/poc.py` enthalten, sonst Exit 2 ohne Marke), `dynamisch` (`true`, wenn ein Wort der zweiten Zeile, nach `shlex.split`, genau `dynamisch` ist; Fehler bei `shlex` → Wortliste per Leerraum), `ausgabe` und `arbeitskopie` (beide `null` bis § 4.2). `starte` beendet wie heute alle anderen Marken der Sitzung. `once` (`"*"`-Eintrag) legt wie in TF2 eine schwache Marke ohne Daten an; jede Regel, die `skill_ordner` braucht, blockt dann mit `NS-MARKE` und dem Startbefehl (`verlange_daten`).

### 4.2 Nachtrag `setze`

```
/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py" setze security-audit ${CLAUDE_SESSION_ID} ausgabe '<ausgabe_ordner>'
/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py" setze security-audit ${CLAUDE_SESSION_ID} arbeitskopie '<arbeitskopie>'
```

- Direkt nach `bericht.py kontext` (Feld `ausgabe_ordner`) bzw. nach `poc.py vorbereiten` (stdout).
- Nur Skill `security-audit`, nur die Felder `ausgabe` und `arbeitskopie`, nur auf eine aktive Startmarke (nicht `once`), sonst Exit 2 mit Meldung. Schreibt atomar (temporäre Datei + `os.replace`, wie `_schreibe`), lässt die übrigen Felder.
- **Prüfung des Werts** (ein beliebiger Pfad öffnete sonst Lesen und Schreiben überall): `ausgabe` = realpath eines vorhandenen Ordners unter `$SECURITY_AUDIT_AUSGABE` (falls gesetzt) oder `~/.claude/security-reviews/`; `arbeitskopie` = realpath eines vorhandenen Ordners der Form `<realpath(tempfile.gettempdir())>/security-audit-<8 hex>/quelle` (`poc.py:284-293`, `:1022-1026`). Sonst Exit 2, Marke unverändert.
- Ein zweites `setze` desselben Felds überschreibt (Neustart von `vorbereiten`).

### 4.3 Hauptsession (Skill-Frontmatter, `hauptsession.py security-audit <modus>`)

Nur mit aktiver Marke `security-audit` und ohne `agent_id` (wie TF2). Start-, Setze- und Endbefehl (exakte Formen aus § 4.1/4.2 und `ende security-audit <sid>`) sind vor jeder Prüfung frei; `ist_start_oder_ende` erkennt den Heredoc-Start mit genau vier Zeilen auch für `security-audit` und `setze` mit genau einem Feld und einem Wert.

- **`audit-bash`** (Matcher `Bash`): Der Befehl wird mit `shellzerlegung.zerlege` zerlegt. Frei ist nur, wenn **jeder** Teilbefehl einer dieser ist:
  - `python3 -I <skill_ordner>/scripts/<s>.py …` mit `<s>` ∈ {`bericht`, `kundenbericht`, `lieferkette`, `ki`, `poc`}, mit `dynamisch` zusätzlich `replay`, `pentest`; der Skriptpfad wird per realpath gegen `<skill_ordner>/scripts/` verglichen;
  - `python3 <agent-stats>` mit realpath gleich `~/.claude/skills/auto-feature/scripts/agent-stats.py` oder dem `agent-stats.py` neben dem Hook-Skript (`../scripts/`);
  - `ls …`.
  - Sonst `NS-SKRIPT` („Bash nur für die Skripte des Skills, `agent-stats.py` und `ls`“). `replay.py`/`pentest.py` ohne `dynamisch` → `NS-SKRIPT` mit Hinweis auf den Schalter.
  - `poc.py`, `lieferkette.py`, `ki.py`, `replay.py`, `pentest.py`: zusätzlich ist der ganze Befehl genau ein einfacher Befehl ohne `&&`, `||`, `|`, `;`, Umleitung, `$(…)`, Backtick und Nicht-ASCII-Zeichen (`netzregel.ist_poc_aufruf`-Logik auf dem Rohtext, verallgemeinert auf die fünf Skripte) → sonst `NS-SKRIPT` „einzelner einfacher Befehl“.
  - Darüber laufen NS-HOST und NS-NETZ (§ 4.4, gleiche Funktion) auf jedem Teilbefehl, damit die Meldung die Grundregel nennt, gegen die der Befehl verstößt.
  - Nicht zerlegbar → Block `NS-SKRIPT` (fail-closed, Audit).
- **`audit-agent`** (Matcher `Agent|Task`): `tool_input.subagent_type` muss genau `opus-xhigh` sein; fehlt es oder ist es ein anderer Typ (auch `general-purpose`, `web-fetch`, `Explore`) → `NS-TYP` („nur `opus-xhigh`; fehlt der Typ, den Audit abbrechen“).
- **`audit-lesen`** (Matcher `Read|Grep|Glob`): NS-LESEN (§ 4.4).
- **`audit-schreiben`** (Matcher `Edit|Write|MultiEdit|NotebookEdit`): Ziel (`file_path`, `notebook_path`) realpath unter `daten.ausgabe` → frei; `ausgabe` noch `null` oder Ziel außerhalb → `NS-AUSGABE` („Write nur im Ausgabeordner; vorher `setze … ausgabe`“).
- **`skill`** (Matcher `Skill`): wie TF2 – ein anderer Workflow-Skill beendet die Marke über dessen Startbefehl; der vorhandene Modus bleibt.
- **`audit-netz`** (Matcher `WebFetch|WebSearch`): immer `NS-NETZ`. `disallowed-tools` sperrt sie heute schon, gilt laut Grundregel 9 aber womöglich nur bis zur nächsten User-Nachricht.

### 4.4 Gemeinsame Regeln (`auditregeln.py`) und Subagenten

Subagenten (`subagent.py`, Block in allen vier Agent-Typen gleich): Die Audit-Regeln greifen nur, wenn die Marke `security-audit` der `session_id` aktiv ist und `agent_id` gesetzt ist; sonst wirkt `subagent.py` wie bisher. Der `agent_type` wird nicht geprüft (die Hauptsession lässt nur `opus-xhigh` zu, § 7 E3).

- **NS-HOST** (Grundregel 2): ein Teilbefehl in Befehlsposition (nach Wrapper-Auflösung `WRAPPER`) mit Namen ∈ {`npm`, `npx`, `pnpm`, `yarn`, `bun`, `node`, `tsc`, `prisma`, `deno`, `corepack`} → Block. Argumente eines anderen Befehls (`poc.py ausfuehren -- node -e …`, `--start-befehl 'npm start'`) sind keine Befehlsposition.
- **NS-NETZ** (Grundregel 3): Bash → `netzregel.verstoesse_bash(befehl, [])` nicht leer → Block mit dem ersten Verstoß (deckt `curl`, `wget`, `nc`, `ssh` und weitere `_WERKZEUGE`, URLs außerhalb von `poc.py`, fremde Hosts in `poc.py`, `/dev/tcp`). Dazu: `api.openai.com` oder `api.anthropic.com` irgendwo im Befehl → Block. Modus `netz` (WebFetch/WebSearch) im Subagenten → immer Block.
- **NS-LESEN** (Grundregel 4): Read `file_path`, Grep/Glob `path`:
  - Grep/Glob ohne `path` → Block („immer mit `path`“).
  - Erlaubte Wurzeln (realpath, Grenze an `/`): `daten.arbeitskopie` (sobald gesetzt), `daten.skill_ordner`, `daten.ausgabe` (sobald gesetzt). Sonst Block mit den erlaubten Wurzeln.
  - Basisname `.env` oder `.env.*` außer `.env.example` → Block, auch unter erlaubten Wurzeln. Glob/Grep: dieselbe Prüfung auf `path`; `pattern`/`glob` mit `.env` (außer `.env.example`) → Block.
  - Ein Pfadmuster in Globs `pattern` mit `..` oder absolutem Pfad → Block (umgeht `path`).
- **Bash im Subagenten**: nur NS-HOST und NS-NETZ (Reviewer nutzen kein Bash, Prüfer nur `poc.py`; das bleibt Briefing, § 8). Nicht zerlegbar → Block `NS-HOOK` nur, wenn der Rohtext ein Netz- oder Host-Wort enthält (Liste aus NS-HOST/NS-NETZ), sonst frei (wie TF1-Regelwort).
- **Fehlerverhalten:** Neue Matcher `lesen` und `netz` mit `onFailure: continue`; ohne aktive Audit-Marke Exit 0 vor jedem Import von `netzregel`. Mit aktiver Marke blockt jeder eigene Fehler (`NS-HOOK`, fail-closed). Ist die Marke unlesbar, gilt wie in TF2 „aktiv“ (`marke.aktive_marke`-Semantik). Modus `bash` behält `onFailure: block`.

### 4.5 Frontmatter `security-audit/SKILL.md`

`hooks.PreToolUse`: `Bash` → `audit-bash`, `Agent|Task` → `audit-agent`, `Read|Grep|Glob` → `audit-lesen`, `Edit|Write|MultiEdit|NotebookEdit` → `audit-schreiben`, `WebFetch|WebSearch` → `audit-netz`, `Skill` → `skill`, `*` → `once` (`once: true`). Alle `type: command`, `timeout: 10`, `onFailure: continue` (der Prozess blockt selbst fail-closed, § 4.4; ein Importfehler sperrt so nicht die Session, TF3 E1), Befehl `'/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/hauptsession.py" security-audit <modus>'`. `disallowed-tools` bleibt.

### 4.6 Ende des Audits

Endbefehl `/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py" ende security-audit ${CLAUDE_SESSION_ID}`:
- nach `poc.py aufraeumen` (Schritt 8), auch wenn `aufraeumen` Exit 1 meldet (Wiederholung bleibt frei: `poc.py` ist erlaubt auch ohne Marke);
- in der Schlussmeldung als letzter Befehl, falls Schritt 8 entfiel;
- bei Exit 3 von `kontext` (kein `neu`, kein Aufräumen) direkt danach.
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
- `evals/test_auswertung.py`: `test_agents_json` erwartet `hooks`.

### 4.9 Live-Probe `auto-feature/evals/hooks/live_probe_audit.py` (TF4-D5)

Wiederverwendet `live_probe_skill.py` (Skill-Kopie, Pfad-Umschreibung, `ereignisse_lesen`, Auswertung nach `parent_tool_use_id`, Marken-Aufräumen) und aus `live_probe.py` `agents_json` mit `hooks`. Probe-Repo mit Skill-Kopie `probe-security-audit` (Frontmatter und Start-/Endbefehl aus dem echten Skill, Pfade auf den Worktree), `--agents` mit `opus-xhigh` aus dem Worktree (Modell `haiku`, Hooks umgeschrieben), `--session-id`. Schritte:
1. Startbefehl (Marke gesetzt).
2. Hauptsession Bash `npm --version` → `NS-HOST` im `tool_result`.
3. Hauptsession Agent `general-purpose` → `NS-TYP`.
4. Agent `opus-xhigh` (`run_in_background: false`) führt Bash `curl --version` aus → `NS-NETZ` im `tool_result` des Subagenten (Ereignis mit `parent_tool_use_id`); und WebSearch → `NS-NETZ`.
5. Endbefehl; danach Bash `npm --version` → kein `NS-HOST` (Marke beendet).
Urteile je Schritt `bestanden`/`nicht bestanden`/`nicht auswertbar` wie TF2. Ein Test der Auswertung auf aufgezeichneten Ereignissen wie `test_live_probe_skill_auswertung.py`.

## 5. Testebenen

- **Hook-Prozess** (vorhanden, `hooktest_hilfe.starte_haupt`/`starte` + `marke_setzen` mit `daten`, Kindprozess unter `/usr/bin/python3`, ohne Mock): alle Regeln in Hauptsession und Subagent, Fehlerverhalten, Wirkungslosigkeit ohne Marke.
- **CLI `marke.py`** (vorhanden): `start security-audit` mit Heredoc, `setze` (gültig, ungültige Pfade, schwache Marke).
- **Befehlstest aus dem Skilltext** (neu wie `test_briefing_befehle.py`): Codeblöcke aus `security-audit/SKILL.md` und `references/*.md` mit Beispielwerten durch `hauptsession.py security-audit audit-bash` bzw. `subagent.py bash` (Prüfer-Befehle), dazu vorgeschriebenes Lesen (`references/`, auch vor `setze`).
- **Import unter 3.9** (vorhanden: `test_hookpfade.py` lädt jedes Hook-Skript; neu: `netzregel` direkt).
- **Eval-Hilfen** (vorhanden: `evals/test_auswertung.py`, pytest).
- **Live-Probe** (einmal in der Verifikation).

## 6. Abnahmekriterien

- **TF4-D1** [Test] Hook-Prozess, Hauptsession und Subagent: NS-HOST, NS-NETZ, NS-LESEN (außerhalb der Wurzeln, ohne `path`, `.env*`), Subagent WebFetch/WebSearch, Hauptsession NS-TYP für `web-fetch` und `general-purpose`.
- **TF4-D2** [Test] Hook-Prozess Hauptsession: NS-SKRIPT (fremdes Programm, `poc.py` mit `&&`, `|`, `;`, `2>&1`, `$(…)`, Nicht-ASCII, `replay.py`/`pentest.py` ohne `dynamisch`), NS-AUSGABE.
- **TF4-D3** [Test] Befehlstest: jeder vorgeschriebene Befehl und jedes vorgeschriebene Lesen frei.
- **TF4-D4** [Test] Ohne laufenden Audit (vorher, nach Endbefehl nach `aufraeumen`, nach Endbefehl nach Exit 3, nach 48 h, andere Session, nach Start eines anderen Workflow-Skills) und in Subagenten anderer Skills keine Wirkung.
- **TF4-D5** [Test] Live-Probe § 4.9 bestanden.
- **TF4-D6** [Test] `netzregel.py` und neue Hooks unter `/usr/bin/python3` importierbar; Frontmatter-Test akzeptiert `hooks:` und lehnt ungültige Plain-Scalars ab; `agents_json` gibt `hooks` weiter.
- **TF4-D7** [Code] Regel-IDs in 2/3/4/8 (dazu 7), Regel 7 ohne Ersatztyp, Regel 9 neu, Schnitt-Tests grün.
- **TF4-D8** [Ops] Audit auf eigenem Test-Repo nach dem Merge.

## 7. Entscheidungen/Annahmen

- **E1 Marke über die `session_id`:** per Probe belegt (2026-12-06, `claude -p --session-id S --agents … --settings …`, Haiku): `session_id` im Subagenten = S, dazu `agent_id`, `agent_type`. Das Feature-File ließ das offen (`:171`); kein anderes Merkmal nötig.
- **E2 Daten per Heredoc und `setze`** statt Ableitung aus Ausgaben (PostToolUse): deterministisch, prüfbar, mit Pfadvalidierung; der Skilltext nennt jeden Befehl.
- **E3 Block in allen vier Agent-Typen gleich, Wirkung nur über die Marke** statt eines Blocks nur in `opus-xhigh`: `test_hookpfade.py:118-137` und TF1 verlangen identische Blöcke; die Hauptsession lässt im Audit ohnehin nur `opus-xhigh` zu. `agent_type` wird nicht geprüft.
- **E4 Hauptsession fail-closed, Subagent-`bash` mit Regelwort:** Im Audit ist jeder ungeprüfte Bash-Aufruf der Hauptsession ein Risiko für Kundencode; Subagenten-Bash nutzt die Prüfer für `poc.py`, ein Fehlblock dort brächte den Audit zum Stehen, also nur mit Netz-/Host-Wort.
- **E5 Erweiterte Host-Liste** (`bun`, `deno`, `corepack`): gleiche Gefahr wie Regel 2; vorsichtigere Wahl.
- **E6 `netzregel.py` bleibt die Quelle der Netzregeln**, auch im Hook (Import per Pfad); zweite Schicht im Nachhinein bleibt.
- **E7 Regel 7:** `general-purpose` hätte keinen Audit-Hook; Abbruch statt Ersatz (Feature-File-Default).
- **E8 Eval mit Worktree-Hooks:** `run_eval.py` schreibt die Hookpfade auf `<repo>/auto-feature/` um, wie die Live-Proben; sonst liefe das Eval vor dem Merge gegen `main` ohne die Audit-Modi.

## 8. Grenzen

- Subagent-Write/Edit (Prüfer schreiben Request-Dateien) und Bash außer NS-HOST/NS-NETZ bleiben Briefing.
- Netzverkehr über Werkzeuge, die `netzregel` nicht kennt (`openssl s_client`, `git ls-remote`, Skripte, Interpreter mit Netzcode), sieht der Hook nicht; Kundencode läuft trotzdem nur über `poc.py`.
- Read über Symlinks wird per realpath geprüft; ein Hardlink in der Arbeitskopie wäre lesbar (die Kopie entsteht durch `poc.py`, das Symlinks überspringt).
- Ohne Startbefehl (Skill nur gelesen) blockt jede Regel mit `NS-MARKE`; nach `/clear`/`/resume` fehlen Skill-Hooks (TF2).
- Hooks sehen nur Werkzeugaufrufe; ein MCP-Werkzeug mit Netzzugriff (falls in der Session geladen) prüft kein Matcher.
