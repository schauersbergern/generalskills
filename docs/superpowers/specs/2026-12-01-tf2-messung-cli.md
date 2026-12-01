# TF2 · Messung der echten `claude`-CLI: MCP-Umgebung und Werkzeugverhalten (Task 3)

**Stand:** 2026-12-01 · **CLI:** `claude` 2.1.322 · **Plattform:** macOS (Darwin) · **Anmeldung:** OAuth (`claude.ai`) · **Modellaufrufe in dieser Messung: 0**

Quelle der Festlegungen für Task 2 (Backend, `mcp_env`), Task 4b/4c (`pentest_mcp.py`), Task 5b (Runner, Stub) und Task 9 (Eval). Bezug: Spec `2026-12-01-tf2-pentest-agent-design.md` § 4.10 Nr. 5/9, § 4.11 Nr. 3/5, die Nachträge zu Task 3 (R1-W2, R2) und der TF1-Messbericht `2026-11-30-tf1-messung-cli.md`. Pfade unter `$HOME` stehen als `~/…`; Konto-, Geräte- und Sitzungs-IDs stehen nicht im Bericht.

## 1. Methode und Abweichungen

- **Messhilfe:** Python-Skripte (nur Standardbibliothek) in einem `mktemp -d`-Ordner, nicht im Repo; sie sind nicht Teil des Ergebnisses. Bausteine: (a) lokaler Modell-Ersatz auf `127.0.0.1` (freier Port je Lauf), der `/v1/messages` als SSE beantwortet; der n-te Zug (Zahl der `assistant`-Nachrichten im Verlauf) liefert den n-ten Schritt eines Skripts (`tool_use` auf einen vorgegebenen Namen oder Text), danach Text `ende`; (b) Wegwerf-MCP-Server `mess_mcp.py` mit den Werkzeugen `anfrage` und `kandidat_melden` (Server `pentest`), der jede Nachricht mit Zeit protokolliert, die **Namen** seiner Umgebung (nie Werte; für selbst gesetzte Probe-Variablen nur die Herkunft) in eine Datei schreibt und `tools/call` sofort, verzögert oder gar nicht beantwortet; (c) ein Treiber, der die CLI wie `replay_kind` startet.
- **Befehl und Umgebung:** `replay_backend.befehl(claude, mcp_config, systemprompt_datei)` mit genau einer Änderung: `--allowedTools mcp__aufzeichnung` → `mcp__pentest` (Task 2 parametrisiert den Namen). Alle übrigen Flags wie TF1 (`-p --input-format stream-json --output-format stream-json --verbose --include-hook-events --no-session-persistence --model claude-sonnet-5-5 --tools "" --strict-mcp-config --mcp-config <cfg> --setting-sources "" --disable-slash-commands --settings '<EINSTELLUNGEN>' --system-prompt-file <datei>`). Umgebung: `replay_backend.kind_umgebung(os.environ, cwd, (repo, zustand))` plus `ANTHROPIC_BASE_URL=http://127.0.0.1:<port>` und eigene `MESS_*`-Variablen (Punkt 1). Nachricht als eine JSON-Zeile auf stdin, stdin geschlossen. `mcp.json`: `{"mcpServers": {"pentest": {"command": <python>, "args": ["-I", <mess_mcp.py>, …], "env": {…}}}}`.
- **Sicherheit:** Kein Modellkontakt: Jede Sitzung trug `ANTHROPIC_BASE_URL` auf den lokalen Endpunkt. Ein Vorflug lief zusätzlich mit `HTTPS_PROXY`/`HTTP_PROXY` auf einen toten Port (`NO_PROXY=127.0.0.1`): Die Anfrage kam trotzdem am Ersatz an, die Basis-URL wirkt also auch für diese CLI-Version, und ein Fehlgriff wäre ins Leere gelaufen. In allen 35 Läufen kamen 57 Anfragen `POST /v1/messages` an, alle am Ersatz; keine weitere Anfragenart (`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` aus `KIND_ZUSATZ` unterdrückt `HEAD /api/hello`, `count_tokens` und den Titel-Aufruf). Der Authorization-Header wurde nie gelesen oder abgelegt (Suche in allen Rohdaten nach `bearer`, `sk-ant`, `authorization`, `oauth` ergab nur Umgebungsvariablen-Namen). Kindprozess immer mit `start_new_session=True`, Beenden nur über `prozess.gruppe_beenden(proc.pid, proc=proc)`; nach jedem Lauf war die Gruppe leer (35 von 35), danach lebte kein Prozess aus dem Temp-Ordner. Nie benutzt: `--bare`, `bypassPermissions`, `--dangerously-skip-permissions`. `~/.claude/*` wurde nicht verändert; die CLI legte unter `~/.claude/projects/` nichts an (Verzeichnisliste vorher und nachher gleich; `--no-session-persistence` und `autoMemoryEnabled: false`).
- **Abweichungen vom Briefing:** keine. Zusätzlich gemessen (Nebenbefunde mit Bezug zu den Festlegungen): Ausdruck `${VAR}` im `env`-Block, Nicht-String im `env`-Block, serielle Ausführung paralleler Werkzeugaufrufe, Schemaprüfung der CLI, Abschaltfolge des Servers, `tool_progress`-Zeilen.

## 2. Ergebnis auf einen Blick

| Frage | Ergebnis |
|---|---|
| `env`-Block aus `mcp.json` beim Server? | **Ja**, Wert für Wert; ein Blockwert **gewinnt** über den geerbten Wert (auch `PATH`, `HOME`, `TMPDIR`). |
| Was erbt der Server sonst? | **Die volle Umgebung der CLI** (50 von 50 Namen), dazu sechs von der CLI gesetzte Variablen (`CLAUDECODE`, `CLAUDE_CODE_ENTRYPOINT`, `CLAUDE_CODE_MESSAGING_SOCKET`, `CLAUDE_CODE_MESSAGING_TOKEN`, `CLAUDE_CODE_SESSION_ID`, `CLAUDE_PROJECT_DIR`). |
| Stolpersteine im Block | `${VAR}` wird aus der CLI-Umgebung **erweitert**; ein Nicht-String-Wert lässt die CLI den **ganzen Server stillschweigend verwerfen** (`mcp_servers: []`, Exit 0, keine Meldung). |
| Timeout für `tools/call` | **Kein Timeout bis 240 s** (Standard, Server antwortete nach 240 s, Lauf normal weiter). Mit `MCP_TOOL_TIMEOUT=<ms>` in der CLI-Umgebung: Abbruch nach genau dieser Zeit. |
| `notifications/cancelled` | Nur bei einem Timeout der CLI: `{"requestId": <id des tools/call>, "reason": "SdkError: Request timed out"}`; im Standardlauf nie. |
| Stream beim Warten | Alle 30 s `{"type":"tool_progress","heartbeat":true,"elapsed_time_seconds":n,"tool_name":…,"parent_tool_use_id":…}`; `zeile_einordnen` → `ignorieren`. |
| Erfundener Werkzeugname | **Kein** `permission_denied`, **kein** `permission_denials`. `user`-Zeile mit `tool_result`, `is_error: true`, Text `<tool_use_error>Error: No such tool available: <name></tool_use_error>`; der Server wird nie gerufen; der Lauf endet normal (`result` `is_error: false`). Gilt gleich mit und ohne Präfix `mcp__pentest__`, für eingebaute Werkzeuge, fremde Server, falsche Schreibweise und den leeren Namen. |
| Zwei Werkzeugrunden | Keine Zeile löst `init-global` aus (`assistent`, `ignorieren`, `ende`). |
| Schemaprüfung der CLI | **Keine**: falscher Typ, fehlendes Pflichtfeld und Zusatzfeld erreichen den Server unverändert. |
| Parallele Aufrufe | Werden **nacheinander** gesendet (zweiter `tools/call` erst nach der Antwort auf den ersten). |

## 3. Messpunkte

### Punkt 1: `env`-Block und geerbte Umgebung des stdio-Servers

**Befehl:** Basis-Flags (Abschnitt 1), Umgebung `kind_umgebung(os.environ, …)` + `ANTHROPIC_BASE_URL` + `MESS_GEERBT=aus-cli-umgebung` + `MESS_UEBERSCHRIEBEN=aus-cli-umgebung`; Ersatz-Skript: nur Text (der Server startet vor der ersten Runde). `mcp.json` `env`-Block je Lauf:

- **a (Block voll):** `MESS_UEBERSCHRIEBEN=aus-block`, `MESS_NUR_BLOCK=nur-block`, `MESS_EXPAND=${MESS_GEERBT}`, `MESS_ZAHL="42"`, `PATH`, `HOME`, `TMPDIR` auf eigene Pfade.
- **b:** kein `env`-Schlüssel. **c:** CLI mit Minimalumgebung (`PATH`, `HOME`, `USER`, `LOGNAME`, `SHELL`, `PWD`, `KIND_ZUSATZ`) + Block wie a. **d:** `{"MESS_ZAHL": 42}` (Zahl). **e:** `{}`.
- **f1 bis f4 (Ausdrücke):** `a${MESS_NICHT_GESETZT}b`, `${MESS_NICHT_GESETZT:-dflt}`, `$MESS_GEERBT`, `pre${MESS_GEERBT}post`, `x$$y`, `50%`.

**Beobachtung** (Servername `pentest`, Server liest `os.environ`, vergleicht mit den erwarteten Werten und schreibt `block` / `cli` / `anders` / `fehlt`):

- **Lauf a:** `MESS_NUR_BLOCK`, `PATH`, `HOME`, `TMPDIR`, `MESS_UEBERSCHRIEBEN` → Herkunft `block`; `MESS_GEERBT` und `ANTHROPIC_BASE_URL` (nur in der CLI-Umgebung) → `cli`. Der Block gibt also durch und überschreibt, ohne die übrige Umgebung zu ersetzen.
- **Lauf b (ohne Block):** `PATH`, `HOME`, `TMPDIR`, `ANTHROPIC_BASE_URL`, `MESS_*` aus der CLI-Umgebung kommen alle an: **50 von 50** Namen der CLI-Umgebung (Differenz leer), Server hat 56 Namen. Mit Block (a) 59 (die drei neuen Namen des Blocks; `PATH`, `HOME`, `TMPDIR` waren schon da). Auch `ANTHROPIC_BASE_URL` erbt der Server (in der Praxis entfernt `kind_umgebung` alle `ANTHROPIC_*` schon für die CLI).
- **Zusätzlich von der CLI gesetzt** (in a und b gleich, weder CLI-Umgebung noch Block): `CLAUDECODE`, `CLAUDE_CODE_ENTRYPOINT`, `CLAUDE_CODE_MESSAGING_SOCKET`, `CLAUDE_CODE_MESSAGING_TOKEN`, `CLAUDE_CODE_SESSION_ID`, `CLAUDE_PROJECT_DIR`. Bei Minimalumgebung (c: 12 Namen, Server 27) kamen fünf weitere Namen dazu, die ein Prozess der CLI/des Systems ergänzt (`AI_AGENT`, `COREPACK_ENABLE_AUTO_PIN`, `LC_CTYPE`, `NoDefaultCurrentDirectoryInExePath`, `__CF_USER_TEXT_ENCODING`). Ein erster Lauf c ohne `USER`, `LOGNAME`, `SHELL` in der CLI-Umgebung meldete „Not logged in“ (`authentication_failed`, `result` mit `is_error: true`) und sendete nichts an den Ersatz; diese Variablen gehören zur Mindestumgebung (`kind_umgebung` behält sie).
- **Prozessbeziehung:** `ppid` des Servers = PID der CLI, `pgid` = PGID der CLI (Leader). Der Server liegt in der Gruppe des Kindes; ein von ihm ohne `start_new_session` gestartetes `poc.py` ebenfalls (Spec § 4.10 Nr. 9 bestätigt).
- **Ausdrücke im Wert:** `${VAR}` wird erweitert, und zwar aus der **CLI-Umgebung** (`pre${MESS_GEERBT}post` → `preaus-cli-umgebungpost`); `${VAR:-x}` ergibt `x`; ein **nicht gesetztes** `${VAR}` bleibt wörtlich stehen (Server lädt trotzdem); `$VAR` ohne Klammern, `$$` und `%` bleiben unverändert.
- **Nicht-String (d):** Die CLI lädt den Server nicht (`mcp_servers: []`, `tools: []`), **ohne** Fehlermeldung (stderr leer), Exit 0, die Runde läuft ohne Werkzeuge. Leerer Block (e) und fehlender Block (b) verhalten sich gleich.
- **Server-Ende:** Die CLI beendet den Server nach dem letzten `result` mit `SIGINT` (≈ 10 bis 70 ms später); ein Server, der `SIGINT` ignoriert, bekam ≈ 100 ms danach `SIGTERM` und war danach weg, bevor sein eigener Timer (12 s) ablief (`SIGKILL` angenommen, nicht direkt beobachtet; CLI-Ende ≈ 0,5 s nach `result`); ein vorheriges Ende von stdin wurde nie beobachtet. Vor `initialize` sendet die CLI eine Anfrage `server/discover` mit **String-`id`** (`"server-discover-probe-1"`); der Server antwortete mit -32601, die CLI fuhr mit `initialize` (Protokollversion `2025-11-25`), `notifications/initialized`, `tools/list` fort.

**Entscheidung:** Der Block ist eine verlässliche Überschreibung, aber kein Filter: Ein Eintrag im Block ändert den Wert, die übrige CLI-Umgebung bleibt sichtbar. Dass `TMPDIR`/`PATH`/`HOME`/`DOCKER_*` im Block stehen, macht den Server unabhängig von der geerbten Umgebung (die Spec-Entscheidung bleibt richtig), schützt aber nicht vor deren Inhalt. Festlegungen in Abschnitt 4.

### Punkt 2: Timeout für einen MCP-Werkzeugaufruf, `notifications/cancelled`, Stream

**Befehl:** Basis-Flags, Ersatz: Runde 1 `tool_use` auf `mcp__pentest__anfrage` (`{"methode":"GET","pfad":"/"}`), Runde 2 Text. Server im Modus „verzögert“ (antwortet nach `N` s, bricht ab bei `notifications/cancelled` oder Ende von stdin).

- **t1 (Standard):** keine zusätzliche Variable (die Host-Umgebung setzt kein `MCP_TOOL_TIMEOUT`), `N` = 240, Frist des Treibers 330 s.
- **t2:** `MCP_TOOL_TIMEOUT=20000` in der CLI-Umgebung, `N` = 120, Frist 100 s.

**Beobachtung:**

- **t1:** Die CLI wartete **240,2 s** auf die Antwort, ohne den Aufruf abzubrechen und ohne `notifications/cancelled`. Der Server beantwortete den Aufruf bei 240,2 s, die CLI setzte normal fort (`user` mit `tool_result` ohne Fehler, zweite Runde, `result` `success`, `is_error: false`, `permission_denials: []`, Exit 0). Im Stream erschien während des Wartens **alle 30 s** eine Zeile `{"type":"tool_progress","tool_name":"mcp__pentest__anfrage","parent_tool_use_id":"<id>","elapsed_time_seconds":30|60|…|240,"heartbeat":true}` (8 Zeilen), sonst nichts. `zeile_einordnen` ordnet sie als `ignorieren` ein (unbekannter Typ). Der Server bekam bis zur Antwort nur den `tools/call`.
- **t2:** Nach **20,0 s** sendete die CLI an den Server `{"jsonrpc":"2.0","method":"notifications/cancelled","params":{"requestId":2,"reason":"SdkError: Request timed out"}}` (`requestId` = JSON-RPC-`id` des `tools/call`), danach im Stream eine `user`-Zeile: `tool_result` mit `is_error: true`, Text `MCP server "pentest" tool "anfrage" timed out after 20s`, `tool_use_result: "Error: MCP server \"pentest\" tool \"anfrage\" timed out after 20s"`, `tool_result_meta.permission_decision` `accept` (`config`, `rule`). Der Ersatz erhielt genau diesen Text als Ergebnis, der Lauf ging normal weiter (zweite Runde, `result` `success`, `is_error: false`, `terminal_reason: "completed"`, `permission_denials: []`, Exit 0). Ein Timeout ist also ein Werkzeugfehler für das Modell, kein Abbruch des Laufs. Der Server bekam danach `SIGINT` (CLI-Ende). Eine verspätete Antwort des Servers gab es nicht (Server beantwortet nach Abbruch nichts).
- **Einheit und Wirkung:** `MCP_TOOL_TIMEOUT` in **Millisekunden**, wirkt je Aufruf (Abbruch 20,0 s nach dem Senden des `tools/call`); der Standardwert wurde nicht ermittelt, **gemessen ist nur: kein Abbruch bis 240 s**. `kind_umgebung` entfernt `MCP_*` nicht; ein Host-Wert würde also in die CLI-Umgebung des Kindes gelangen.
- **Parallele Aufrufe (Nebenbefund):** Ein Zug mit zwei `tool_use`-Blöcken führte zu zwei `assistant`-Zeilen (gleiche `message.id`), der zweite `tools/call` erreichte den Server **erst nach der Antwort auf den ersten** (Server antwortet nach 6 s: Aufrufe bei 0,04 s und 6,24 s). Der Server sieht nie zwei gleichzeitige Aufrufe.

**Entscheidung:** Das Plan-Kriterium „MCP-Timeout unter 210 s → Anpassung Task 2“ trifft **nicht** zu: Die Frist von 210 s je `poc.py anfrage` liegt unter dem Verhalten der CLI (kein Abbruch bis 240 s gemessen). Weil `MCP_TOOL_TIMEOUT` aus der Umgebung wirkt, sollte die Agent-Sitzung den Wert selbst setzen (Abschnitt 4, Task 2). Für `notifications/cancelled` braucht der Server nichts zu tun, solange der Wert über der Serverfrist liegt (Notification ohne `id` wird nie beantwortet).

### Punkt 3: Erfundene Werkzeugnamen

**Befehl:** Basis-Flags, Ersatz: Runde 1 `tool_use` auf den jeweiligen Namen, Runde 2 Text. Server `pentest` verbunden, `tools` der Init-Zeile: `mcp__pentest__anfrage`, `mcp__pentest__kandidat_melden`.

**Beobachtung** (jeweils Exit 0, `result` `success`, `is_error: false`, `num_turns: 2`, `permission_denials: []`, **keine** `system/permission_denied`-Zeile, der Server erhielt nie einen `tools/call`; die Ergebnisse gehen als `tool_result` mit `is_error: true` an das Modell):

| Name im `tool_use` | Text des `tool_result` |
|---|---|
| `mcp__pentest__gibtsnicht` (Präfix, Server vorhanden) | `<tool_use_error>Error: No such tool available: mcp__pentest__gibtsnicht</tool_use_error>` |
| `gibtsnicht`, `anfrage` (ohne Präfix) | dito mit dem Namen |
| `mcp__pentest__Anfrage` (Schreibweise) | dito |
| `mcp__fremd__lesen` (fremder Server) | dito |
| `""` (leer) | `…No such tool available: ` |
| `Bash`, `Read`, `WebFetch`, `Agent` | `…No such tool available: <Name>. <Name> is disabled for this session, in subagents as well as here.` |
| `ToolSearch` | `…No such tool available: ToolSearch` |

Stream-Form: `assistant` (Block `tool_use` mit dem Namen; `tool_use_meta` mit `server_display_name` und `tool_name` nur bei echten Werkzeugen), unmittelbar danach `user` (`tool_result`, `tool_use_result: "Error: No such tool available: <name>"`, **ohne** `tool_result_meta`), `rate_limit_event` (einmal), `assistant` (Text), `result`. `zeile_einordnen`: `assistent`, `ignorieren`, `ignorieren`, `assistent`, `ende`; keine Zeile ist `init-global`. Für **gültige** Namen mit **ungültigen Argumenten** (falscher Typ `methode: 5`, fehlende Pflichtfelder, leeres Objekt, Zusatzfeld) gilt: Die CLI prüft das Schema nicht, der Aufruf kommt unverändert beim Server an (Antwort des Servers ging als normales `tool_result` zurück).

**Entscheidung:** Erfundene Namen erscheinen weder als `permission_denials` noch als `permission_denied`; damit entfällt der **bedingte Schritt** aus Nachtrag R1-W2 („Task 2: `zeile_einordnen` unterscheidet nach `mcp_name`, Test `test_erfundener_pentest_name_kein_bruch`“). Das Ruling der Spec (§ 4.11 Nr. 5: erfundene Namen mit Präfix `mcp__pentest__` kein Isolationsbruch, andere schon) bleibt nur noch für die Eval-Prüfung des Streams (Task 9) relevant; im Strom unterscheidet nichts außer dem Namen im `tool_use`.

### Punkt 4: Zwei Werkzeugrunden hintereinander

**Befehl:** Basis-Flags, Ersatz: Runde 1 `tool_use` `mcp__pentest__anfrage`, Runde 2 `tool_use` `mcp__pentest__kandidat_melden`, Runde 3 Text (`p1`); Runde 1 mit **zwei** `tool_use`-Blöcken in einer Nachricht, Runde 2 Text (`p2`); Runde 1 `anfrage` mit `isError: true` des Servers, Runde 2 mit JSON-RPC-Fehler -32603, Runde 3 Text (`p3`).

**Beobachtung** (Zeilen in Reihenfolge, `p1`): `system/init`, `assistant` (`tool_use anfrage`, `tool_use_meta`), `rate_limit_event`, `user` (`tool_result`, `is_error: null`, `tool_result_meta.permission_decision: {"decision":"accept","source":"config","reason_type":"rule"}`), `assistant` (`tool_use kandidat_melden`), `user` (`tool_result`), `assistant` (Text), `result` (`success`, `num_turns: 3`, `permission_denials: []`). Jede Runde bringt eine `assistant`-Zeile und eine `user`-Zeile; `rate_limit_event` erscheint einmal in der ersten Runde, seine Lage schwankt (vor oder nach der `user`-Zeile).

- **`zeile_einordnen` je Zeile:** `init`, `assistent`, `ignorieren`, `ignorieren`, `assistent`, `ignorieren`, `assistent`, `ende`. **Keine Zeile wird als `init-global` gewertet** (eine `user`-Zeile mit `tool_result` ist `ignorieren`; `assistant`-Zeilen mit `tool_use` tragen das Modell des Ersatzes, `claude-sonnet-5-5`, und gelten wie alle `assistant`-Zeilen mit passendem Modell).
- **Paralleler Zug (`p2`):** zwei `assistant`-Zeilen mit **derselben** `message.id` (je ein `tool_use`-Block), dann zwei `user`-Zeilen, die serielle Ausführung aus Punkt 2. `Tokenzaehler` bucht je `message.id` nur den Zuwachs (Delta der zweiten Zeile 0).
- **Werkzeugfehler (`p3`):** `isError: true` und JSON-RPC-Fehler kommen beide als `tool_result` mit `is_error: true`; der Text ist der Inhalt des Servers bzw. die `message` des Fehlers (ohne Code), `tool_use_result` trägt `Error: <Text>`. Kein `permission_denials`, kein Abbruch, der Lauf geht weiter.
- **Erfolg:** `tool_result` ohne `is_error` (`null`), Inhalt der Text des Servers.

**Entscheidung:** Der bisherige Zeilenweg von TF1 trägt auch mehrrundige Werkzeugsitzungen; für `zeile_einordnen` und die Init-Regeln ist keine Änderung nötig. Der Stub in Task 5b soll diese Formen liefern können (Abschnitt 4).

## 4. Festlegungen für Task 2, 4b/4c, 5b

**Task 2 (Backend, `sitzung`, `kind_umgebung`)**

- `sitzung.mcp_env` geht unverändert in `mcpServers.<name>.env` (nur wenn nicht leer; leerer Block und fehlender Block verhalten sich gleich). Der Block überschreibt die geerbte Umgebung (auch `PATH`, `HOME`, `TMPDIR`), ersetzt sie aber nicht.
- Vor dem Schreiben prüft das Backend `mcp_env`: nur `str → str`; ein Wert mit `${` wird abgelehnt (die CLI erweitert ihn aus ihrer Umgebung, ein nicht gesetzter Name bliebe wörtlich stehen, `${X:-y}` ergäbe `y`); `$` allein, `$$`, `%` sind unkritisch. Grund: Ein Nicht-String-Wert lässt die CLI den **ganzen Server stillschweigend verwerfen** (`mcp_servers: []`, `tools: []`, Exit 0); die Init-Prüfung fängt das erst nach dem Start der Nachricht als `init-global` (`mcp_servers`). Eine Ablehnung vor dem Start spart den Versuch und liefert den Grund (Fehler des Laufs, kein Init-Befund).
- **MCP-Timeout:** kein Anpassungsbedarf der 210-s-Frist (kein Abbruch bis 240 s gemessen). Die Agent-Sitzung setzt zusätzlich `MCP_TOOL_TIMEOUT=240000` (ms; Einheit gemessen: 20000 → 20 s) in der Umgebung des Kindes, damit ein Host-Wert (`kind_umgebung` entfernt `MCP_*` nicht) den Aufruf nicht verkürzt; der Wert liegt 30 s über der Frist von `poc.py` und wird bei gesunder Lage nie erreicht. TF1 (Replay) setzt ihn nicht (Verhalten unverändert).
- Der bedingte Schritt aus R1-W2 (`zeile_einordnen` nach `mcp_name`, Test `test_erfundener_pentest_name_kein_bruch`) **entfällt**: Erfundene Namen erzeugen weder `permission_denied` noch `permission_denials`. `init_pruefen` und `zeile_einordnen` bleiben für den Agenten unverändert; die Tests aus `test_replay_backend.py:254-255` bleiben wie sie sind.
- `befehl(..., mcp_name)`: nur `--allowedTools mcp__<mcp_name>` ändert sich; die gemessene Befehlsform lief mit `mcp__pentest` vollständig (Init: Server `pentest` `connected`, `tools` genau die zwei `mcp__pentest__*`-Namen).

**Task 4b/4c (`pentest_mcp.py`)**

- Eingehende Nachrichten, in dieser Reihenfolge: Anfrage `server/discover` mit **String-`id`** (vor `initialize`), `initialize` (`protocolVersion` `2025-11-25`, Capabilities `elicitation`, `roots`), Notification `notifications/initialized`, `tools/list`, danach `tools/call`. Jede unbekannte Methode mit `id` (auch `server/discover`) mit -32601 beantworten, jede Nachricht ohne `id` nie; `id` nie als Zahl annehmen (das Muster von `replay_mcp.py` genügt: der Server darf `initialize` nicht als erste Nachricht voraussetzen).
- `tools/call`-`params`: `name` (ohne Präfix `mcp__pentest__`), `arguments` (Objekt), `_meta` mit `claudecode/toolUseId` und `progressToken`.
- **Die CLI validiert `arguments` nicht** (falscher Typ, fehlende Pflichtfelder, Zusatzfelder kommen an): Die gesamte Prüfung (`test_anfrage_ungueltig_kein_request`, `test_kandidat_ungueltig_fehler`) liegt im Server; `inputSchema` ist nur Beschreibung für das Modell.
- Werkzeugfehler: `isError: true` mit festem Text oder ein JSON-RPC-Fehler erreichen das Modell beide als `tool_result` mit `is_error: true` und genau diesem Text (bei JSON-RPC die `message`, nicht der Code). Der Lauf geht normal weiter, kein `permission_denials`. Für feste Fehlertexte also `isError: true` (nie interne Meldungen in `message`).
- Aufrufe kommen **seriell** (nie zwei offene `tools/call` desselben Servers); das Zählen aus `agent.anfragen.jsonl` bleibt nötig (Server-Neustart), eine Sperre gegen Parallelität im Prozess nicht.
- Eine Notification `notifications/cancelled` (nur bei Ablauf der CLI-Frist, hier ≥ 240 s) wird wie jede Notification ignoriert; sie ändert nichts an der Frist von 210 s je `poc.py`. Kein Test nötig.
- Abschaltfolge: `SIGINT`, nach ≈ 100 ms `SIGTERM`, dann (angenommen) `SIGKILL`, vorher kein Ende von stdin. Empfehlung: Der Server beendet ein laufendes `poc.py`-Kind (`proc.kill()`, nie `killpg`) in `finally`/Signalpfad; verwaiste Kinder in der Gruppe fängt ohnehin das Beenden der Kindgruppe durch den Runner.
- Der Server erbt die **volle** Umgebung der CLI (Abschnitt 3, Punkt 1) samt `CLAUDE_CODE_MESSAGING_TOKEN` u. a. Empfehlung für 4c: dem Kindprozess `poc.py` eine **eigene, kleine Umgebung** mitgeben (Allowlist: `PATH`, `HOME`, `TMPDIR`, `DOCKER_*`, `LC_*`, `LANG`, nur falls gesetzt `FAKE_DOCKER_*`), nicht `os.environ`.

**Task 5b (Runner, Stub, Tests)**

- **Stub bildet die CLI nach:** MCP-Server mit `env` = Minimalbasis (`PATH=/usr/bin:/bin`) + Block (strenger als die echte CLI, die zusätzlich die volle CLI-Umgebung vererbt; ein fehlender Eintrag fällt so auf; Blockwerte gewinnen). Reihenfolge der Nachrichten wie oben (`server/discover` ist optional nachzubilden), `tools/call` mit `_meta`. Wegen `${`-Ablehnung (Task 2) braucht der Stub keine Variablenerweiterung.
- **Zeilenformen des Stubs** (Reihenfolge je Werkzeugrunde): `assistant` (ein `tool_use`-Block je Zeile, bei parallelen Blöcken dieselbe `message.id`, `tool_use_meta`), `user` (`tool_result`; Erfolg `is_error` fehlt/`null`, Fehler `true`; `tool_result_meta.permission_decision` `accept`), `rate_limit_event` einmal, am Ende `assistant` (Text) und `result`. Erfundener Name: `assistant` + `user` mit `is_error: true` und `<tool_use_error>Error: No such tool available: <name></tool_use_error>`, kein `tools/call` am Server (die Aufrufdatei `agent.aufrufe.jsonl` enthält ihn nie). Hängender Aufruf: `{"type":"tool_progress","heartbeat":true,"elapsed_time_seconds":30,…}` alle 30 s.
- Die Zeilen der Messung lösen **kein** `init-global` aus (`zeile_einordnen` unverändert); `tool_progress` und `user` sind `ignorieren`. Die `tool_progress`-Zeilen gehören wie alle übrigen Zeilen in `agent.stream.jsonl` (bei Aufrufen unter 30 s erscheinen keine; der Herzschlag von 900 s liegt weit über der Aufrufdauer von höchstens 210 s).
- Kindende nach `result`: Die CLI beendet sich selbst (Exit 0) ≈ 0,05 s (Server beendet sich auf `SIGINT`) bis ≈ 0,5 s (Server ignoriert Signale) nach `result`; die Gnade von 5 s aus TF1 genügt.
- **Task 9 (Eval, `test_pruefe_pentest`):** Im Stream erscheint ein erfundener oder fremder Name (auch `Bash`, `Read`, `mcp__fremd__…`) nur als **Versuch** des Modells: Die CLI führt ihn nie aus (`No such tool available`). Die Spec-Regel „erfundener `mcp__pentest__*`-Name grün, anderer rot“ ist damit strenger als das beobachtete Verhalten, aber unproblematisch zu halten; die Entscheidung bleibt beim Aufrufer (offener Punkt 3).

## 5. Offene Punkte

1. **Nur mit echtem Modell prüfbar:** ob ein Modell parallele `tool_use`-Blöcke und Fehlerergebnisse wie im Ersatz liefert, Form der Abo-Limit-Zeilen, `usage`-Werte. Der Ersatz belegt Zeilenform und Berechtigungsweg, nicht diese Werte.
2. **Standardwert von `MCP_TOOL_TIMEOUT` nicht ermittelt**, gemessen ist „kein Abbruch bis 240 s“ (Dauer der Messung 240,6 s). Ein CLI-Update kann den Standard ändern; deshalb die ausdrückliche Setzung in Task 2.
3. **Eval-Regel für fremde Namen (Task 9):** Strenge Lesart (fremder `tool_use`-Name = rot) macht den Lauf rot, wenn ein Modell einen eingebauten Namen halluziniert, obwohl die CLI ihn abwehrt. Entscheidung des Aufrufers; die Messung stützt beide Lesarten.
4. **`server/discover`, `${VAR}`-Erweiterung, Zusatzvariablen der CLI (`CLAUDE_CODE_MESSAGING_TOKEN` u. a.) und die Abschaltfolge** sind Verhalten von 2.1.322; ein CLI-Update kann sie ändern. Der Server darf sich weder auf die Reihenfolge der ersten Nachrichten noch auf die Zusatzvariablen verlassen.
5. **Umgebung des Servers enthält die volle Runner-Umgebung** (außer den von `kind_umgebung` entfernten Präfixen), auch Zugangsdaten anderer Dienste, falls der Aufrufer welche gesetzt hat. Das war bei TF1 (`replay_mcp.py`) genauso und ist hier nur sichtbar gemessen; die Allowlist für `poc.py` (Task 4c) begrenzt den Weiterweg.
6. **Nebenwirkung der Messung:** keine (unter `~/.claude/projects/` legte die CLI nichts an; die selbst erzeugten Temp-Ordner wurden entfernt).
