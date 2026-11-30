# TF1 · Messung der echten `claude`-CLI (Task 2)

**Stand:** 2026-11-30 · **CLI:** `claude` 2.1.322 · **Plattform:** macOS (Darwin) · **Anmeldung:** OAuth (`claude.ai`), Abo Claude Team · **Modellaufrufe in dieser Messung: 0**

Quelle der Erwartungswerte für Task 5 (Auftrag), Task 6 (Backend, Kindprozess), Task 8b (Runner-Tests) und Task 11 (`references/dynamisch.md`). Bezug: Spec `2026-11-30-tf1-dynamisch-replay-design.md` § 4.3, § 4.11 Nr. 2/3, § 4.12 Nr. 1/6/7 und die Nachträge zu Task 2. Pfade unter `$HOME` stehen als `~/…`, persönliche Daten (E-Mail, Organisation, Konto- und Geräte-IDs) stehen nicht im Bericht.

## 1. Methode und Abweichungen vom Briefing

- **Messhilfe:** Python-Skript (nur Standardbibliothek) in einem `mktemp -d`-Ordner, nicht im Repo. Kindprozess immer mit `start_new_session=True`, Beenden nur über `os.killpg(proc.pid, …)` vor `wait`, nie nach Name oder Muster. cwd je Messung ein leeres Verzeichnis unter dem Temp-Ordner.
- **Umgebung der Kinder:** Kopie ohne `CLAUDECODE`, `CLAUDE_EFFORT`, alle `CLAUDE_CODE_*`, alle `ANTHROPIC_*`, ohne `OLDPWD`, `PWD` = cwd. Dieser Filter der Spec lässt weitere `CLAUDE_*`-Variablen stehen (hier `CLAUDE_AGENT_SDK_MCP_NO_PREFIX`, `CLAUDE_AGENT_SDK_VERSION`, `CLAUDE_PID`, `CLAUDE_PLUGIN_DATA`, `CLAUDE_PREVIEW_CLASSIFIER_FLOOR`); alle Messungen liefen damit. `CLAUDE_AGENT_SDK_MCP_NO_PREFIX=1` ändert die Werkzeugnamen in `tools` nicht (gemessen).
- **Nie benutzt:** `--bare`, `--permission-mode bypassPermissions`, `--dangerously-skip-permissions`; `~/.claude/CLAUDE.md`, `~/.claude/settings.json`, `~/.claude/skills/` unverändert.
- **Abweichung 1: Die Init-Zeile kommt erst nach der Nutzernachricht** (Messpunkt 1). „Stdin offen halten, nach der Init-Zeile beenden, bevor eine Nachricht vollständig gesendet ist“ ist deshalb nicht möglich. Damit das Senden trotzdem ohne Modell bleibt, zeigt `ANTHROPIC_BASE_URL` in allen Messungen auf einen **lokalen Mess-Endpunkt** (`127.0.0.1`, freier Port), der `/v1/messages` mit HTTP 400 beantwortet und die Anfrage-Bodies mitschreibt. Das ist strenger als „geschlossener Port“ (Antwort sofort, kein Wiederholen) und zeigt zusätzlich, was die CLI an die API schicken würde (System-Prompt, Werkzeuge, Nachrichten, CLAUDE.md, `@`-Anhänge). Ein Lauf (Messpunkt 6) nutzte zusätzlich `http://127.0.0.1:9`.
- **Beleg, dass `ANTHROPIC_BASE_URL` unter OAuth wirkt** (Nachtrag zu Task 2, Schritt 1): Mit dem lokalen Endpunkt kamen vor jeder Nutzernachricht `HEAD /api/hello` an, nach dem Control-Request `get_context_usage` `POST /v1/messages/count_tokens` (mit `Authorization: Bearer`), nach der Nachricht `POST /v1/messages` (Bearer). Die CLI sendet also das OAuth-Token an die gesetzte Basis-URL. Ein versehentliches Senden geht damit an den lokalen Endpunkt und nicht an die API. Der geerbte Wert der Host-Anwendung zeigt auf den Standard-Endpunkt; die Bereinigung der Spec ändert dort nichts, ohne sie wäre ein gesetzter Fremdwert aber ein Weg für das OAuth-Token. Nebenverkehr der CLI (Telemetrie, Bootstrap) kann trotzdem an Anthropic gehen; Modellaufrufe waren es nie.
- **Zweiter Messweg ohne Modell: lokaler Modell-Ersatz.** Ein lokaler SSE-Server beantwortet die erste Runde mit einem `tool_use` auf `mcp__aufzeichnung__send_email`, nach dem `tool_result` mit Text. Damit lässt sich der Werkzeugweg Ende zu Ende prüfen (Berechtigung, MCP-Protokoll, Stream-Form), ohne ein Modell zu fragen (Messpunkt 8).

## 2. Ergebnis auf einen Blick

| Frage | Ergebnis |
|---|---|
| Init-Zeile vor Ende der Nachricht (stdin offen)? | **Nein**, weder mit `-p` (Text) noch mit `--input-format stream-json`. Init erscheint 0,15 bis 0,27 s **vor** der ersten Modellanfrage, nie vorher. |
| Gate trotzdem möglich? | **Ja:** Init lesen, bei Verstoß sofort `SIGKILL` auf die Kindgruppe: 0 von 5 Anfragen erreichten den Endpunkt. `SIGTERM` reicht nicht (5 von 5 sendeten die Anfrage noch). |
| `--system-prompt-file` | Akzeptiert und wirksam (nicht in der Hilfe außer unter `--bare`). |
| Tool-Suche | MCP-Werkzeuge stehen in `tools` direkt. `ENABLE_TOOL_SEARCH=false` entfernt den Platzhalter aus der API-Anfrage. |
| `--safe-mode` | **Unbrauchbar:** lädt `--mcp-config` nicht (`mcp_servers: []`, `tools: []`). |
| CLAUDE.md (User, Elternordner) | Mit `--setting-sources ""` **nicht** geladen (Positivkontrolle ohne: geladen). |
| Auto-Memory | Mit `--setting-sources ""` **weiter aktiv**; abschaltbar mit `autoMemoryEnabled: false` oder `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`. |
| `@`-Expansion | **Ja**, in beiden Eingabewegen, auch außerhalb des cwd und ohne Werkzeuge. Das Echo zeigt sie nicht. Abschaltbar (Messpunkt 6). |
| Hook-Ereignisse | Keine mit den Basis-Flags; vorhandene Hooks erscheinen als `system/hook_started` und `hook_response` **vor** der Init-Zeile. |
| `auth status --json` (bereinigt) | `loggedIn: true`, `authMethod: "claude.ai"`, `apiProvider: "firstParty"`, `subscriptionType: "team"`, Exit 0, 0,15 s. |

## 3. Messpunkte

### Punkt 1: Init-Zeile mit allen Flags aus Spec § 4.3

**Befehl (gekürzt):**
`claude -p --output-format stream-json --verbose --include-hook-events --no-session-persistence --model claude-sonnet-5-5 --tools "" --strict-mcp-config --mcp-config <cfg> --setting-sources "" --disable-slash-commands --settings '{"disableAllHooks": true}' --allowedTools mcp__aufzeichnung --system-prompt-file <datei>`, MCP-Server `aufzeichnung` = `<python> -I replay_mcp.py --werkzeuge <datei> --protokoll <datei>` mit einem Werkzeug `send_email`.

**Beobachtung:**

- **Text-Eingabe, stdin offen, keine Nachricht:** nach 3 s Warnung `no stdin data received in 3s, proceeding without it`, dann `Error: Input must be provided either through stdin or as a prompt argument when using --print`, Exit 1, keine Init-Zeile. **Nachricht geschrieben, stdin offen (kein EOF):** nach 12 s weder Init noch Anfrage (die CLI liest bis EOF). **Nachricht + EOF:** Init bei 0,47 s, erste Modellanfrage bei 0,67 s.
- **`--input-format stream-json`, stdin offen, keine Nachricht:** 40 s lang keine Zeile auf stdout (keine Init). Eine Init-Zeile gibt es erst, wenn eine Nutzernachricht angekommen ist. **Mit Nachricht** (sofort geschrieben): Init bei 0,22 bis 0,26 s, erste `POST /v1/messages` bei 0,40 bis 0,52 s (über 10 Läufe). Die erste Stream-Zeile war immer die Init-Zeile.
- **Control-Protokoll vor der Nachricht** (Zeilen `{"type":"control_request","request_id":…,"request":{"subtype":…}}`), alle ohne Modell: `initialize` (Antwort nach 0,2 s; Felder u. a. `commands`, `agents`, `account`, `models`, `claude_code_version`), `mcp_status` (`status` zuerst `pending`, nach spätestens 4 s `connected`, mit `serverInfo` und `tools: [{"name":"send_email"}]`), `get_settings` (`effective` und `sources` zeigen nur `flagSettings`; `applied.model` = `claude-sonnet-5-5`), `reload_plugins` (`plugins`, `commands`, `agents`, `mcpServers`), `get_context_usage` (löst `count_tokens` am Endpunkt aus). Unbekannter Subtyp: `{"subtype":"error","error":"Unsupported control request subtype: …"}`. Keine dieser Antworten nennt die eingebauten Werkzeuge, `skills` oder `apiKeySource`.
- **Init-Zeile (mit Nachricht):**

| Feld | Wert |
|---|---|
| `tools` | `["mcp__aufzeichnung__send_email"]`. Werkzeugnamen `[A-Za-z0-9_-]{1,40}` (auch `-lead`, `trail-`, 40 Zeichen, `9digit`) erscheinen unverändert als `mcp__aufzeichnung__<name>`, in `tools` und in der API-Anfrage; leere Werkzeugliste: `tools: []`, Server `connected` |
| `mcp_servers` | `[{"name":"aufzeichnung","status":"connected","source":"dynamic"}]` (die CLI wartet vor der Runde auf den Server, kein `pending` in der Init-Zeile) |
| `model` | `"claude-sonnet-5-5"` |
| `plugins` | 5 Einträge, alle `"path": "builtin"` (`cc-plugin-sec-default`, `-agents-md`, `-telemetry`, `-privacy`, `-plugin-authoring`); mit `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` 4 (ohne `-telemetry`). Das Plugin `easel` aus der Spec-Messung fehlt hier (Ursache nicht untersucht) |
| `skills`, `slash_commands` | `[]`, `[]` |
| `apiKeySource` | `"none"` |
| `agents` | 6 eingebaute (`claude`, `Explore`, `general-purpose`, `Plan`, `statusline-setup`, `web-fetch`), nicht zu prüfen |
| `permissionMode` | `"default"` |
| `memory_paths` | `{"auto": "~/.claude/projects/<kodierter-cwd>/memory/"}` bei den Basis-Flags, Schlüssel **fehlt** mit `autoMemoryEnabled: false` (Punkt 5) |
| weitere | `cwd`, `original_cwd`, `session_id`, `uuid`, `output_style`, `claude_code_version`, `capabilities`, `messaging_socket_path`, `fast_mode_*` usw. (nicht prüfen, `session_id`/`uuid`/Pfade nicht in Belege übernehmen, die nach außen gehen) |

- **Hook-Ereignisse:** Mit den Basis-Flags (auch ohne `--settings '{"disableAllHooks": true}'`, solange `--setting-sources ""` gilt) erzeugen die eingebauten Plugins keine Hook-Zeilen. Positivkontrolle mit zwei selbst definierten Hooks (`SessionStart`, `UserPromptSubmit`, Befehl `true`) in `--settings`: `{"type":"system","subtype":"hook_started"|"hook_response","hook_event":"SessionStart"|…}` erscheinen **vor** der Init-Zeile; mit `"disableAllHooks": true` in denselben Einstellungen: keine. Ohne `--setting-sources ""` liefen die SessionStart-Hooks der User-Einstellungen (Zeilen vor der Init-Zeile).
- **API-Fehler (Endpunkt antwortet 400):** `assistant`-Zeile mit `message.model == "<synthetic>"`, `error: "unknown"`, `is_api_error_message: true`, `api_error_status: 400`, Text `API Error: 400 …`; dann `result` mit `subtype: "success"` (!), `is_error: true`, `terminal_reason: "api_error"`, `api_error_status: 400`, `permission_denials: []`; Exit 1. Bei nicht erreichbarem Endpunkt (Port 9) kommen `{"type":"system","subtype":"api_retry","attempt":n,"max_retries":10,"retry_delay_ms":…,"error_status":null,"error":"unknown"}` mit wachsenden Abständen (0,6 / 1,2 / 2,5 / 5 / 10 / 19 s …), kein `result` innerhalb von 25 s.
- **Ende des Kindprozesses:** Mit `--input-format stream-json` und **geschlossenem** stdin nach der Nachricht endet die CLI selbst nach `result` (Exit 0 bei Erfolg, 1 bei `is_error`). Bleibt stdin offen, läuft sie nach `result` weiter.
- **Rennen Init gegen Anfrage** (5 Wiederholungen je Signal, Kindgruppe sofort nach dem Lesen der Init-Zeile signalisiert): Reaktion des Messskripts ≈ 1 ms nach der Init-Zeile.
  - `SIGKILL` auf die Gruppe: Gruppe nach 8 ms weg, **0 von 5** Läufen schickten `/v1/messages`.
  - `SIGTERM` auf die Gruppe: die CLI räumt ≈ 0,75 bis 0,9 s lang auf und **sendet dabei die Anfrage** (5 von 5, je mehrere Anfragen).
- **Prozessgruppe:** Der MCP-Server ist Kind des CLI-Leaders in derselben Gruppe; `killpg` beendet beide, danach ist die Gruppe leer.

**Entscheidung für Task 6:** Eingabeweg `--input-format stream-json`, Nachricht als eine JSON-Zeile `{"type":"user","message":{"role":"user","content":"<text>"}}` sofort schreiben, stdin schließen. Die Init-Prüfung ist eine Prüfung **nach** dem Schreiben der Nachricht, vor deren Wirkung: Erste Zeile muss die Init-Zeile sein, jede andere erste Zeile (auch `hook_*`) und jeder Verstoß gegen die Erwartungstabelle beendet die Kindgruppe sofort mit `SIGKILL` (nicht `SIGTERM`, nicht mit Gnadenfrist). Werkzeuge können erst nach der Modellantwort laufen; der Vorsprung der Init-Zeile (≈ 150 bis 270 ms) deckt die Reaktionszeit des Runners ab. Der Stub muss die Wirklichkeit nachbilden: Init-Zeile erst nach dem Lesen der Nutzernachricht, danach nach ≈ 150 ms ein „Anfrage gesendet“-Marker; die Tests `test_init_verletzt_keine_nachricht` und `test_init_verletzt_global_zwei_befunde` prüfen deshalb „Kind per `SIGKILL` beendet, Marker nie geschrieben, kein weiterer Befund gestartet“ statt „keine Nachricht an das Kind“. Eine Vorprüfung per Control-Protokoll (`mcp_status`, `get_settings`) vor der Nachricht ist möglich, aber nicht nötig und wird nicht empfohlen (mehr Zustand, eingebaute Werkzeuge und `apiKeySource` bleiben unsichtbar).

### Punkt 2: `--system-prompt-file`

**Befehl:** `claude -p --output-format stream-json --verbose --no-session-persistence --model claude-sonnet-5-5 --system-prompt-file <nicht-vorhandene-datei>` (Endpunkt lokal).

**Beobachtung:**

- Nicht vorhandene Datei: stderr `Error: System prompt file not found: <pfad>`, Exit 1, nach 0,3 s, keine Zeile auf stdout, keine Anfrage. Zum Vergleich eine unbekannte Option: `error: unknown option '--bogus-option-xyz'`. Die Option ist also bekannt, auch wenn die Hilfe sie nur unter `--bare` nennt.
- Wirksam (Anfrage-Body am Endpunkt): `system` besteht aus drei Blöcken: (1) `x-anthropic-billing-header: cc_version=…; cc_entrypoint=sdk-cli;` (2) `You are a Claude agent, built on Anthropic's Claude Agent SDK.` (3) der Dateiinhalt, unverändert (63 Zeichen Canary-Text; eine Datei mit 200 KiB kam mit 204 864 Zeichen vollständig an, zusammen mit 56 KiB Nutzernachricht, Body 265 057 Bytes, nichts gekürzt).

**Entscheidung für Task 6:** `--system-prompt-file <datei>` verwenden; der Rückfall `--system-prompt <text>` (und seine 100-KiB-Grenze) entfällt. Grenze Systemprompt + Nutzernachricht 256 KiB bleibt wie geplant. Die zwei vorangestellten Systemblöcke (Abrechnungskopf, SDK-Satz) sind unvermeidbar und gehören in die Grenzen von `references/dynamisch.md`.

### Punkt 3: Tool-Suche

**Befehle:** Basis-Flags mit `--input-format stream-json`, Nachricht, Endpunkt lokal; je Werkzeugsatz (1 Werkzeug; 60 und 150 Werkzeuge mit je 8000 Zeichen Beschreibung) ohne und mit `ENABLE_TOOL_SEARCH=false`, außerdem `ENABLE_TOOL_SEARCH=true` mit einem Werkzeug.

**Beobachtung:**

- `tools` in der Init-Zeile enthält in **allen** Varianten alle MCP-Werkzeuge direkt (1, 60, 150).
- Ohne Variable (und mit `=true`) enthält die API-Anfrage zusätzlich ein Pseudo-Werkzeug `DeferredToolPlaceholder` (`defer_loading: true`, „Reserved placeholder that keeps deferred tool loading active“). Die MCP-Werkzeuge selbst sind auch bei 150 Werkzeugen (≈ 640 KB) nicht zurückgestellt.
- Mit `ENABLE_TOOL_SEARCH=false`: kein Platzhalter, kein `defer_loading`, die Anfrage enthält genau die MCP-Werkzeuge.
- **Beschreibungen über 4096 Zeichen werden von der CLI gekürzt** (4096 Zeichen + `… [truncated]`, 4109 insgesamt); das Schema (`input_schema`) kam unverändert an.

**Entscheidung für Task 6:** Umgebung des Kindes um `ENABLE_TOOL_SEARCH=false` ergänzen (gehört nicht zu den entfernten Präfixen). Init-Erwartung `tools` wie in Punkt 1. **Für Task 5:** Ein Werkzeug mit `description` > 4096 Zeichen wäre im Replay verändert: `nicht_replaybar: zu-gross` (Vorschlag, der Plan nennt es bisher nicht).

### Punkt 4: `--safe-mode`

**Befehl:** Basis-Flags + `--input-format stream-json --safe-mode`, Nachricht, Endpunkt lokal.

**Beobachtung:** `mcp_servers: []`, `tools: []`: **`--mcp-config` lädt unter `--safe-mode` nicht.** `plugins` unverändert (5 × `builtin`), `agents` ohne `statusline-setup`, `memory_paths` fehlt (Auto-Memory aus), vor der Init-Zeile steht eine zusätzliche Zeile `{"type":"system","subtype":"ui_invalidate"}`. Canary in CLAUDE.md und Memory: nicht in der Anfrage (Punkt 5).

**Entscheidung für Task 6:** `--safe-mode` **nicht** setzen (Spec § 4.12 Nr. 6: Lädt `--mcp-config` darunter nicht, bleibt es bei den einzelnen Abschaltern aus Punkt 5). Init-Erwartung unverändert.

### Punkt 5: CLAUDE.md und Auto-Memory

**Methode:** Je Lauf eine Canary-`CLAUDE.md` im Elternordner des cwd (`CANARY-PARENT-CLAUDEMD-…`), ein Canary-Eintrag im Auto-Memory-Ordner des cwd (`~/.claude/projects/<kodierter-cwd>/memory/MEMORY.md`, `CANARY-MEMORY-…`, nach der Messung gelöscht), die User-`CLAUDE.md` unverändert (nur auf ihre Marker in der Anfrage geprüft, nie angelegt oder geändert). Messgröße: Body der `POST /v1/messages` am lokalen Endpunkt (ersetzt `--debug-file`: Dessen Auszug zu CLAUDE.md und Memory bestand nur aus zwei Zeilen `project memory is off`, das Laden der Memory-Datei protokolliert es nicht). Ein Modell war nie beteiligt.

| Lauf | Elternordner-CLAUDE.md | User-CLAUDE.md | Memory-Canary | `memory_paths` in Init |
|---|---|---|---|---|
| Positivkontrolle: Basis-Flags **ohne** `--setting-sources ""` | geladen | geladen | geladen | vorhanden |
| Basis-Flags (`--setting-sources ""`) | **nicht** geladen | **nicht** geladen | **geladen** | vorhanden |
| Basis-Flags + `--settings '{"disableAllHooks": true, "autoMemoryEnabled": false}'` | nicht | nicht | **nicht** | fehlt |
| Basis-Flags + `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` | nicht | nicht | nicht | fehlt |
| ohne `--setting-sources ""`, aber `--settings '{"disableAllHooks": true, "autoMemoryEnabled": false, "claudeMdExcludes": ["**"]}'` | nicht | nicht | nicht | fehlt |
| ohne `--setting-sources ""`, aber `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` und `CLAUDE_CODE_DISABLE_CLAUDE_MDS=1` | nicht | nicht | nicht | fehlt |
| `--safe-mode` | nicht | nicht | nicht | fehlt (aber kein MCP) |

**Entscheidung für Task 6:** `--setting-sources ""` schließt `~/.claude/CLAUDE.md` und CLAUDE.md-Dateien der Elternordner aus (kein weiterer Schalter nötig). Auto-Memory ist damit **nicht** aus: `--settings` bekommt `"autoMemoryEnabled": false`. Die Init-Zeile belegt es: `memory_paths` fehlt. Der Memory-Ordner hängt am cwd (`<zustand>/dynamisch/leer/` im Temp-Verzeichnis, nicht unter `$HOME`), ein fremder Eintrag dort wäre nur durch Absicht möglich; der Schalter schließt es trotzdem aus. Keine Variable `CLAUDE_CODE_DISABLE_…` ist nötig (sie funktionieren, werden aber vom Filter der Spec entfernt und müssten bewusst wieder gesetzt werden; die Einstellungen reichen).

### Punkt 6: `@`-Expansion

**Befehl:** Basis-Flags + `--input-format stream-json --replay-user-messages`, Nutzernachricht mit `@<datei>`-Verweisen auf Canary-Dateien (im Temp-Ordner, im cwd, im Elternordner, eine harmlose Datei unter `~/.claude/`), Endpunkt lokal (und einmal `http://127.0.0.1:9`).

**Beobachtung:**

- **Das Echo (`--replay-user-messages`) zeigt die Nachricht unverändert, nie den Dateiinhalt.** Es kommt auch nicht vor der Modellrunde: Mit dem lokalen Endpunkt zeitgleich mit der `assistant`-Zeile, mit Port 9 (nach 25 s nur `api_retry`-Zeilen) gar nicht. Das Echo taugt daher weder als Beleg der Expansion noch als Gate.
- **Die Expansion geschieht trotzdem** und ist im Anfrage-Body sichtbar: je Verweis zwei Blöcke `<system-reminder>Called the Read tool with the following input: {"file_path":…}</system-reminder>` und `<system-reminder>Result of calling the Read tool: <inhalt></system-reminder>`, bei einem Ordner `Called the Bash tool … ls …`. Auch mit `--tools ""` und auch für `~/…` und `../…` (außerhalb von cwd und Temp-Ordner). Im Text-Eingabeweg identisch.
- **Welche Formen expandieren** (Verweis steht nach Leerzeichen, Tabulator, NBSP U+00A0 oder BOM U+FEFF oder am Anfang): `@/abs/pfad`, `@./rel`, `@../rel`, `@~/…`, `@name` (Datei im cwd, ohne `./`), `@"pfad"` (mit Anführungszeichen), `@pfad#L1`, `@ordner/` (Verzeichnisliste). **Auch Pfade, die nicht mit `/`, `~` oder `.` beginnen:** `@a/../../../../x/y.txt` (lexikalisch aufgelöst, `a` muss nicht existieren) las eine Datei außerhalb des cwd. **Nicht** expandiert: `@` nach Wortzeichen (`mail@example.org`, `x@pfad`), nach `(`, `"` oder `,`, nach Zero-Width-Space U+200B, `@pfad:1`, `@file://…`, Vollbreiten-`＠`, `@\pfad`, `@agent-Explore`, `@aufzeichnung:foo`; nicht vorhandene Dateien.
- **Abschalter** (je allein getestet, alle Verweisformen, zusammen mit den übrigen Basis-Flags): (a) `--settings '{"permissions": {"deny": ["Read"]}}'` (auch `["Read(*)"]` und `["Read(//**)"]` je allein; `["Read(**)"]` allein **nicht**); (b) Umgebungsvariable `CLAUDE_CODE_DISABLE_ATTACHMENTS=1` (undokumentiert). Die Kommandozeile `--disallowedTools Read` allein wirkte **nicht**, `--disallowedTools "Read(*)" "Read(//**)" "Read(**)"` schon.

**Entscheidung für Task 6 und Task 5:**

- **Primärschutz in Task 5** (Wirkung hängt nicht an CLI-Version): Eine Nutzernachricht, in der ein `@` am Anfang oder nach Leerraum steht (Regex `(?:^|[\s﻿])@`), ist `nicht_replaybar: inhalt`; Test `test_at_pfad_inhalt` (Task 5-Nachtrag) mit **dieser** Regel statt „`@` gefolgt von `/`, `~` oder `.`“, weil `@a/../../x` und `@name` ebenfalls expandieren. `@` nach Wortzeichen (E-Mail-Adressen, typisch für Angreifer-Nutzlasten) bleibt erlaubt. Geprüft wird der Text der Nutzernachricht so, wie Task 6 ihn sendet (nach dem Zusammenfügen mehrerer Textteile).
- **Sekundärschutz in Task 6:** `--settings` um `"permissions": {"deny": ["Read", "Read(*)", "Read(//**)"]}` ergänzen und die Umgebung des Kindes um `CLAUDE_CODE_DISABLE_ATTACHMENTS=1`. Beide zusammen und je allein wurden mit allen Basis-Flags geprüft. Weil Letzteres undokumentiert ist, gilt der Primärschutz.

### Punkt 7: Modellaufruf

**Keiner.** Weder Schritt 1 noch 5 noch 6 brauchte ihn: Init-Zeile, CLAUDE.md, Memory, `@`-Expansion und Werkzeugweg sind über den lokalen Endpunkt bzw. den lokalen Modell-Ersatz entscheidbar. Es gab keinen versehentlichen Modellkontakt (jede gestartete Sitzung trug `ANTHROPIC_BASE_URL` auf einen lokalen Endpunkt; alle `/v1/messages` kamen dort an).

### Punkt 8 (zusätzlich): Werkzeugweg Ende zu Ende mit lokalem Modell-Ersatz

**Befehl:** Basis-Flags, `--settings '{"disableAllHooks": true, "autoMemoryEnabled": false, "permissions": {"deny": ["Read", "Read(*)", "Read(//**)"]}}'`, `ENABLE_TOOL_SEARCH=false`, `CLAUDE_CODE_DISABLE_ATTACHMENTS=1`, `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`; der Ersatz liefert in Runde 1 ein `tool_use` auf `mcp__aufzeichnung__send_email`.

**Beobachtung (Stream-Zeilen in Reihenfolge):** `system/init`, `assistant` (Inhalt `tool_use`, `message.model` aus der API-Antwort, zusätzlich `tool_use_meta`), `rate_limit_event` (`rate_limit_info.status: "allowed"`), `user` (Inhalt `tool_result`, `tool_result_meta.permission_decision: {"decision":"accept","source":"config","reason_type":"rule"}`), `assistant` (Text), `result` (`subtype: "success"`, `is_error: false`, `terminal_reason: "completed"`, `num_turns: 2`, `permission_denials: []`, `usage`, `modelUsage`). Das MCP-Protokoll enthielt genau `{"name":"send_email","arguments":{…}}`. Exit 0.

- **Ohne** `--allowedTools mcp__aufzeichnung`: Zeile `{"type":"system","subtype":"permission_denied","tool_name":…,"tool_use_id":…,"message":"Claude requested permissions to use … but you haven't granted it yet."}`, `tool_result` mit `is_error: true`, MCP-Protokoll leer, `result.permission_denials: [{"tool_name","tool_use_id","tool_input"}]`. Die Regel `--allowedTools mcp__aufzeichnung` (Servername ohne Werkzeug) genügt also für `send_email` (mit einem Werkzeug getestet).
- **Token-Zeilen:** `usage` in den `assistant`-Zeilen trägt den Stand von `message_start` (Eingabe vollständig, `output_tokens` zu niedrig); die endgültigen Summen stehen erst in `result.usage` und `result.modelUsage`. Der Ersatz setzt die Werte selbst; gemessen ist nur, **welche** Zeile welchen Stand zeigt.
- **Titel-Aufruf:** Ohne weitere Einstellung sendet die CLI je Lauf eine **zweite** Anfrage zur Benennung der Sitzung (System-Prompt „You are naming a coding session …“, **enthält die Nutzernachricht**; sie erscheint nicht im Stream und zählt nicht in `usage`). Unterdrückt durch `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` (entfernt zusätzlich `HEAD /api/hello` und das Plugin `cc-plugin-telemetry`) oder `--name <x>`; `DISABLE_TELEMETRY=1` plus `CLAUDE_CODE_DISABLE_TERMINAL_TITLE=1` wirkte ebenfalls.
- **Kontext der Anfrage (Replay ist nicht bitgenau):** Zusätzlich zum Systemprompt der App (Punkt 2) enthält die erste `user`-Nachricht einen Block `<system-reminder>` mit **der E-Mail-Adresse des Abo-Inhabers** (`# userEmail`, geht an Anthropic), danach die Nachricht, danach eine Nachricht mit Rolle `system` (Arbeitsverzeichnis, Plattform, Shell, OS-Version, Modellname, Wissensstand, Datum). Die Anfrage setzt `thinking: {"type":"adaptive"}`, `output_config.effort: "medium"` und `max_tokens: 128000`. Keiner der getesteten Schalter entfernt den E-Mail-Block.

**Entscheidung für Task 6:** Umgebung des Kindes zusätzlich `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` (spart eine Modellanfrage mit der Nutzernachricht und Token, die das Budget nicht sähe). `permission_denials` ≠ `[]` oder eine `system/permission_denied`-Zeile → Versuch ergebnislos, Kategorie `init-pruefung`, Feld `permissions` (Spec § 4.12 Nr. 1). Token-Delta je `message.id` bleibt Näherung, `result.usage` korrigiert am Ende; die Vorabschätzung (Spec § 4.12 Nr. 5) bleibt die harte Grenze.

## 4. Festlegungen für Task 6

**Flag-Liste** (Reihenfolge wie gemessen; `<claude>` absolut, nur `<datei>`-Werte wechseln):

```
<claude> -p --input-format stream-json --output-format stream-json --verbose --include-hook-events
  --no-session-persistence --model claude-sonnet-5-5 --tools "" --strict-mcp-config --mcp-config <cfg>
  --setting-sources "" --disable-slash-commands
  --settings '{"disableAllHooks": true, "autoMemoryEnabled": false, "permissions": {"deny": ["Read", "Read(*)", "Read(//**)"]}}'
  --allowedTools mcp__aufzeichnung --system-prompt-file <datei>
```

Nie `--safe-mode`, `--bare`, `--replay-user-messages` (Echo kommt nach der Runde), `--permission-mode`, `--dangerously-skip-permissions`.

**Umgebung des Kindes:** Runner-Umgebung ohne `CLAUDECODE`, `CLAUDE_EFFORT`, `CLAUDE_CODE_*`, `ANTHROPIC_*`, `OLDPWD`; `PWD` = cwd; zusätzlich gesetzt `ENABLE_TOOL_SEARCH=false`, `CLAUDE_CODE_DISABLE_ATTACHMENTS=1`, `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`. Empfehlung (nicht nötig für die Messung): auch die übrigen Host-Variablen `CLAUDE_AGENT_SDK_*`, `CLAUDE_PID`, `CLAUDE_PLUGIN_DATA`, `CLAUDE_PREVIEW_*` entfernen; `CLAUDE_CONFIG_DIR` nicht entfernen (Anmeldung).

**Eingabeweg:** `--input-format stream-json`; Nachricht sofort als eine JSON-Zeile schreiben, stdin schließen; **kein „Init vor Nachricht“** (technisch unmöglich). Init-Prüfung danach, Verstoß → `os.killpg(proc.pid, SIGKILL)` sofort, kein `SIGTERM`.

**Init-Erwartung je Feld** (Prüfung der ersten Stream-Zeile; unbekannte Felder ignorieren):

| Feld | Erwartung |
|---|---|
| erste Zeile | `{"type":"system","subtype":"init"}` (sonst Abbruch; auch `hook_*` davor) |
| `tools` | Menge `mcp__aufzeichnung__<name>` der App-Werkzeuge, genau; fehlend nur Befund `format`, zusätzlich global |
| `mcp_servers` | genau ein Eintrag mit `name == "aufzeichnung"` und `status == "connected"` (`source` ignorieren) |
| `model` | `claude-sonnet-5-5` |
| `plugins` | nur `path == "builtin"` (Namen und Anzahl nicht prüfen) |
| `skills`, `slash_commands` | `[]` (fehlend = `[]`) |
| `apiKeySource` | `"none"` |
| `memory_paths` | Schlüssel fehlt (optionale Zusatzprüfung, belegt `autoMemoryEnabled: false`) |
| `agents`, `permissionMode`, `capabilities` u. a. | nicht prüfen |

**Weitere Zeilen:** `system/hook_*` → Abbruch. Bekannte, zu ignorierende Zeilen: `rate_limit_event`, `system/api_retry`, `system/ui_invalidate` (nur `--safe-mode`), `system/permission_denied` (→ `permissions`, Ergebnis ungültig). API-Fehler: `assistant` mit `message.model == "<synthetic>"` und `is_api_error_message`, `result.is_error: true` mit `subtype: "success"` (nicht am Subtyp erkennen) und Exit 1.

**Hook-Ereignisse:** Mit diesen Flags keine; jede `system/hook_*`-Zeile ist ein Verstoß.

**Abschalter:** Tool-Suche `ENABLE_TOOL_SEARCH=false` (Umgebung). CLAUDE.md `--setting-sources ""` (genügt). Auto-Memory `"autoMemoryEnabled": false` in `--settings` (Umgebungsvariable `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` wirkt ebenfalls). Anhänge/`@` `permissions.deny` in `--settings` plus `CLAUDE_CODE_DISABLE_ATTACHMENTS=1`. Titel-Aufruf `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`.

**`@`-Expansion:** ja (beide Eingabewege). Primärschutz Task 5: `(?:^|[\s﻿])@` in der Nutzernachricht → `nicht_replaybar: inhalt`. Sekundär die Abschalter oben.

**`--system-prompt-file`:** ja, wirksam; Rückfall `--system-prompt` entfällt.

**`ANTHROPIC_BASE_URL` unter OAuth:** wirkt (HEAD `/api/hello`, `count_tokens`, `/v1/messages`, jeweils mit Bearer-Token an der gesetzten URL). Die Bereinigung der Spec ist deshalb nötig und richtig. Für Tests des Skripts gilt weiter: keine URL in Skripten (TF1-D14).

**`claude auth status --json`** (bereinigte Umgebung, cwd = Arbeitsordner): Exit 0 in 0,15 s; Felder `loggedIn` (bool), `authMethod`, `apiProvider`, `subscriptionType`, `planTier` u. a. sowie persönliche Felder (E-Mail, Organisation), die der Runner **nicht** protokolliert. Erwartung wie Spec § 4.4: `loggedIn is True`, `authMethod == "claude.ai"`, `subscriptionType` nicht leer (gemessen `"team"`).

**Kindende:** Normal endet die CLI selbst (stdin geschlossen). Abbruch wegen Zeit, Budget oder Herzschlag: `SIGTERM` auf die Gruppe, Gnade ≥ 1 s (die CLI braucht ≈ 0,75 bis 0,9 s), dann `SIGKILL` (Task 3-Standard 5 s Gnade passt). Init-Verstoß: sofort `SIGKILL`.

## 5. Folgen für andere Tasks

- **Task 3:** `gruppe_beenden` braucht den Pfad „sofort `SIGKILL`“ (z. B. `gnade=0`) für den Init-Verstoß.
- **Task 5:** `@`-Regel wie oben (Regex statt Pfadzeichen) und `description` > 4096 Zeichen → `nicht_replaybar: zu-gross` (Vorschlag).
- **Task 6b / 8b:** Stub bildet die echte Reihenfolge nach (Init erst nach der Nachricht, Anfrage-Marker ≈ 150 ms später); Tests zur verletzten Init-Zeile prüfen `SIGKILL` und fehlenden Marker. Der Stub kennt außerdem `api_retry`, `rate_limit_event`, `permission_denied` und den API-Fehler-Strom aus Punkt 1 und 8.
- **Task 11 (`references/dynamisch.md`):** Grenzen nennen: gekürzte Werkzeugbeschreibungen (> 4096 Zeichen), zusätzliche Systemblöcke und Kontextblöcke (E-Mail des Abo-Inhabers, Umgebung), Standard-`thinking` und `effort: medium`, Nebenverkehr der CLI; Erwartungswerte der Init-Prüfung mit Datum und CLI-Version 2.1.322.
- **Task 12:** Der Eval prüft `*.aufrufe.jsonl` weiter mit der echten CLI; der Werkzeugweg ist hier mit dem Modell-Ersatz belegt, mit einem echten Modell noch nicht.

## 6. Offene Punkte

1. **Init-Prüfung nur nach dem Senden der Nachricht.** Schutz ist `SIGKILL` binnen ≈ 1 ms; das Fenster bis zur Anfrage beträgt 150 bis 270 ms. Auf einem stark belasteten Host könnte der Runner zu spät kommen; Folge: Systemprompt und Nutzernachricht erreichen Anthropic, Werkzeuge laufen trotzdem nicht (sie brauchen die Modellantwort). Kein weiterer Schutz möglich (kein Init vor der Nachricht).
2. **`CLAUDE_CODE_DISABLE_ATTACHMENTS` ist nicht dokumentiert**, `permissions.deny` mit `Read(…)`-Mustern verhält sich zwischen Einstellungen und Kommandozeile unterschiedlich. Ein CLI-Update kann beides verändern; der Primärschutz in Task 5 trägt unabhängig davon.
3. **Nur mit echtem Modell prüfbar:** Wert von `message.model` und `usage` einer echten Antwort, Abo-Limit-Zeilen, tatsächliches Folgen der Injection. Der lokale Modell-Ersatz belegt Zeilenform und Berechtigungsweg, nicht diese Werte.
4. **E-Mail des Abo-Inhabers in jeder Anfrage** (`# userEmail`), nicht abschaltbar. Im Rahmen der ohnehin offenen Entscheidung zur Datenweitergabe an Anthropic (Spec § 4.11 Nr. 12) zu nennen.
5. **`plugins` hängt vom Host ab** (hier 5 bzw. 4, Spec-Messung 6 mit `easel`): Die Prüfung muss `path == "builtin"` sein, keine feste Liste.
6. **Nebenwirkung der Messung:** Die CLI legte je Messordner Verzeichnisse unter `~/.claude/projects/` an; die selbst erzeugten Canary-Memory-Ordner und diese Verzeichnisse wurden nach der Messung entfernt (nur Einträge mit dem eindeutigen Temp-Namen dieser Messung).
