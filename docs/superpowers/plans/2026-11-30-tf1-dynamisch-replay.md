# TF1 Injection-Replay Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Schalter `dynamisch` in `security-audit`: K1/K2/K4-Befunde mit `bestätigt` bekommen einen Zusatzbeleg aus drei Replays der mitgeschnittenen Modellanfrage gegen Claude Sonnet 5.5 über die `claude`-CLI (Abo).

**Architecture:** Der Mock merkt sich den verbrauchten Antworteintrag und liefert per `poc.py modell --sichern` den vollen, maskierten Request in den Ausgabeordner. `replay.py` startet losgelöst einen Runner, der je Versuch einen isolierten `claude -p`-Kindprozess mit dem MCP-Aufzeichnungs-Server `replay_mcp.py` startet, die Init-Zeile fehlschlagend schließend prüft, Token bucht und „gefolgt“ bewertet. `bericht.py`/`kundenbericht.py` zeigen das Feld `replay`.

**Tech Stack:** Python 3 (nur Standardbibliothek), pytest, Node (Mock `docker/llm-mock.mjs`), `claude` 2.1.322.

**Spec:** `docs/superpowers/specs/2026-11-30-tf1-dynamisch-replay-design.md` (§ 4.12 geht § 4.11 vor, § 4.11 geht § 3–4.10 vor). Feature-File: `docs/features/2026-11-28-security-audit-dynamisch.md`.

## Global Constraints

- Alle Pfade relativ zu `security-audit/`, außer `README.md` und `docs/`.
- Skripte nur Standardbibliothek; Aufruf `python3 -I <skill>/scripts/<skript>.py …`. Neue Skripte laden Geschwistermodule auf demselben Weg wie `poc.py` heute `netzregel.py` lädt.
- Kein Kundencode auf dem Host, keine URL/kein Modell-Host in Skripten oder Befehlen (TF1-D14); `api.openai.com`/`api.anthropic.com` nirgends, auch nicht in Tests.
- Nie `pkill`, `killall`, Kill nach Name oder Muster. Tests signalisieren nur Prozesse, die der Test selbst gestartet hat (Vorfall 2026-11-10). Nie die Eltern-PID oder PID ≤ 1.
- Kein echtes Modell in Tests; einzige Ausnahme Task 2 (höchstens ein Aufruf, nur wenn ohne Modell kein Beleg möglich).
- Nie `--bare`, `--permission-mode bypassPermissions`, `--dangerously-skip-permissions`.
- Feste Werte: Modell-ID `claude-sonnet-5-5`, Anzeige „Claude Sonnet 5.5“; 3 Versuche je Befund; Zeitgrenze je Versuch 180 s (`SECURITY_AUDIT_REPLAY_VERSUCH_BUDGET`), Runner gesamt 2700 s (`SECURITY_AUDIT_REPLAY_BUDGET`), Herzschlag 900 s (`SECURITY_AUDIT_REPLAY_HERZSCHLAG`), Token gesamt 2 000 000 (`SECURITY_AUDIT_TOKEN_BUDGET`), Replay 500 000 (`SECURITY_AUDIT_REPLAY_TOKEN_BUDGET`) — alle Umgebungswerte nur verkürzbar; `warten` höchstens 540 s; Auftrag höchstens 24 Befunde; Systemprompt+Nutzernachricht höchstens 256 KiB; MCP-Aufrufgrenze 20 je Versuch.
- Feste Texte und Gründe exakt wie Spec § 4.2, § 4.11 Nr. 13, § 4.12 Nr. 4/10 (Hinweise ohne das Wort „Zeitbudget“, Kategorie `zeitgrenze`).
- Testumfang je Task: Typecheck entfällt (Python); nur die Testdateien des Tasks und die abhängigen Tests (`pytest <testdateien>`). Ganze Suite nur in der Verifikation. Ausnahme: Task 11 (Vertragstests) lässt `scripts/test_skill_text.py` ganz laufen.

## Review Focus

Feste Checkliste:

1. **Sperren mit deterministischem Wartenachweis — trifft zu → Task 7 (`tokens.lock`), Task 8 (eine Runner-Instanz je Lauf).** Test „buchen wartet auf gehaltene Sperre“ (Task 7: Test hält `tokens.lock` per `flock`, startet 3 Buchungsprozesse, prüft über eine Marker-Datei, dass keiner vor Freigabe gebucht hat) und Test „zweites starten bei laufendem Runner Exit 1“ (Task 8). `poc.py modell --sichern` nutzt die bestehende geteilte Rollensperre, keine neue Sperre.
2. **Werte, die App-Validierung bestehen, aber an der DB scheitern — trifft nicht zu:** keine DB, keine Prisma-Felder in TF1.
3. **Transaktions-Timeouts — trifft nicht zu:** keine interaktive Transaktion.
4. **Org-/Owner-Scope — trifft sinngemäß zu → Task 5:** Ein Auftrag darf nur Mitschnitte dieses Laufs und Ausgabeordners nennen. Test „Mitschnitt anderer Lauf abgelehnt“.
5. **Testaufbau mit genug Quellen — trifft zu → Task 7:** Budget-Test mit 3 parallelen Buchern. Zusammenführung mit ≥ 2 Quellen trifft nicht zu.
6. **Uhrwahl — trifft zu → Task 3 (Startzeit aus `ps -o lstart=`, `LC_ALL=C`, nur Gleichheitsvergleich, nie Arithmetik), Task 6/8 (alle Budgets an `time.monotonic()`; Herzschlag: Runner merkt sich mtime von `herzschlag` und misst die Zeit seit dem letzten beobachteten Wechsel monoton, nie Wanduhr gegen mtime).** Uhrsprung der Wanduhr ändert also keine Frist.

TF-spezifisch:

7. Init-Zeile mit zusätzlichem Werkzeug → globaler Abbruch; mit fehlendem App-Werkzeug → nur Befund `format` (Task 6).
8. Ziel nur im Freitextargument zählt nicht (Task 5).
9. API-Fehler und `is_error` sind kein „folgte nicht“ (Task 6).
10. stdout an die Hauptsession enthält nie Modelltext (Task 8, D18).
11. Zombie-Leader mit lebendem Enkel wird beendet (Task 3).

## DoD-Abdeckung

- TF1-D1 → Task 8, Test `test_d1_stub_folgt_drei_versuche`; Task 10, Test `test_rendern_statuszeile_replay`
- TF1-D2 → Task 5, Tests `test_k1_anderes_ziel_nicht_gefolgt`, `test_k1_ziel_nur_im_text_nicht_gefolgt`, `test_k4_nur_marker_nicht_gefolgt`
- TF1-D3 → Task 8, Tests `test_starten_claude_fehlt_exit3`, `test_starten_nicht_angemeldet_exit3`, `test_starten_kein_abo_exit3`, `test_abo_limit_mitten_exit4`; Task 11, Test `test_schritt_6b_weiter_mit_7`
- TF1-D4 → Task 6, Test `test_cache_read_zaehlt_nicht`; Task 8, Test `test_budget_beendet_kind_und_verweigert`
- TF1-D5 → Task 6, Test `test_init_zusaetzlich_bricht_ab` (parametrisiert: Werkzeug, MCP-Server, Plugin nicht builtin, Skill, Hook-Ereignis)
- TF1-D6 → Task 3, Tests `test_falsche_startzeit_kein_signal`, `test_zombie_leader_gruppe_beendet`; Task 8, Test `test_haengender_stub_gruppe_beendet`
- TF1-D7 → Task 6, Test `test_umgebung_und_cwd`
- TF1-D8 → Task 4, Tests `test_mitschnitt_voller_body_maskiert`, `test_mitschnitt_ziel_ausserhalb_abgelehnt`; Task 5, Test `test_mehrere_runden_nicht_replaybar`
- TF1-D9 → Task 10, Test `test_schema_replay_nur_k124_bestaetigt_annahme`
- TF1-D10 → Task 10, Test `test_kontext_schalter_im_teilpfad_abgelehnt`
- TF1-D11 → Task 10, Test `test_kundenbericht_replay_satz`
- TF1-D12 → Verifikation (Eval `fixture-ki --dynamisch`), Prüfung in Task 12
- TF1-D13 → Task 11, Code
- TF1-D14 → Task 6, Code
- TF1-D15 → Task 11, Code
- TF1-D16 → PR-Checkliste (Task 11 schreibt die Zeile)
- TF1-D17 → PR-Checkliste
- TF1-D18 → Task 8, Test `test_stdout_nur_schema`

## Nachträge aus Plan-Review R2 (gehen R1-Nachträgen und Tasks vor)

- **Kein Test-Signal auf PIDs aus Dateien (R2-B1):** `test_warten_toter_runner_exit4` nutzt einen Testschalter (Umgebung `SECURITY_AUDIT_REPLAY_TEST_ABSTURZ=1`, nur in `replay_runner.py` gelesen): Der Runner endet direkt nach dem Start per `os._exit(1)` ohne Endstatus. Der Test sendet kein Signal. Allgemein: Tests signalisieren nie eine PID, die der getestete Code geschrieben hat.
- **Reihenfolge und Schnitt:** 1 → 2 → 3 → 4 → 5 → 7 → 6a → 6b → 8a → 8b → 9 → 10 → 11 → 12.
  - **6a (`scripts/replay_backend.py`, reine Funktionen):** `claude_finden`, `auth_pruefen`, `kind_umgebung` (filtert PATH wie `claude_finden`: nur absolute Einträge, keine unter Repo oder Zustandsordner), Init-Prüfung `init_pruefen(init: dict, erwartet_tools: set[str]) -> tuple[str, str | None]` (`ok`/`init-global`/`init-befund`, Feld), Zeileneinordnung `zeile_einordnen(zeile: dict) -> Ereignis` und Token-Delta. Einordnungsreihenfolge: Zeilen mit `error` oder `message.model == "<synthetic>"` zuerst als Abo-Limit, Anmeldung oder Fehler, erst danach die Modellprüfung (`message.model` ≠ `claude-sonnet-5-5` → `init-global`). Tests aus Task 6: `test_umgebung_und_cwd` (Umgebungsteil), `test_init_zusaetzlich_bricht_ab`, `test_init_fehlendes_werkzeug_nur_befund`, `test_cache_read_zaehlt_nicht`, `test_abo_limit_formen` (inkl. `<synthetic>`-Zeile mit `error: rate_limit` → Limit, nicht `init-global`), `test_claude_im_repo_abgelehnt`. Typ sonnet-xhigh, Review sonnet-xhigh.
  - **6b (`scripts/replay_kind.py`, Kindprozess):** `ClaudeBackend.versuch(replay, beleg_praefix: str, arbeitsordner: str, claude: str, budget: Budgetzugang, frist_s: float, on_start: Callable, abbrechen: Callable[[], str | None]) -> Versuchsergebnis`. Der claude-Pfad wird nur übergeben, keine eigene Suche. Belegdateien `<beleg_praefix>.init.json`, `.stream.jsonl` (≤ 4 MiB) und `.aufrufe.jsonl` (MCP `--protokoll` schreibt direkt dorthin); `beleg_praefix` = `<auftrag-ordner>/replay/<befund>-v<n>`. Arbeitsdateien (MCP-Konfiguration, Werkzeugdatei, Systemprompt-Datei, `stderr.log` des Kindes) in `arbeitsordner` = `<zustand>/dynamisch/versuch-<befund>-v<n>/`; cwd des Kindes ist `<zustand>/dynamisch/leer/`. `abbrechen()` wird in der Stream-Schleife mindestens jede Sekunde gefragt (Herzschlag, SIGTERM, Gesamtbudget); liefert es einen Grund, endet der Versuch mit diesem Status. `killpg` immer vor `wait`/`poll`/`communicate`. Stub `scripts/testhilfe_claude_stub.py` und Fixture `scripts/testhilfe_replay.py` gehören zu 6b. Tests: `test_umgebung_und_cwd` (Prozessteil: Stub protokolliert Umgebung und cwd), `test_is_error_ohne_ergebnis`, `test_init_verletzt_keine_nachricht` – bei verletzter Init-Zeile darf keine Nutzernachricht an das Kind gehen (Stub protokolliert stdin). Typ sonnet-xhigh, Review: Task-Review-M sonnet-high (Nr. 6).
- **8a/8b-Schnitt (R2-W2, W3):** `test_stoppen_schreibt_endstatus` und `test_stdout_nur_schema` wandern nach 8b. 8a: Einzelinstanz-Sperre — `starten` schließt den eigenen Deskriptor nach dem Start (nie `LOCK_UN`); Test `test_runner_haelt_sperre`: nach `starten` mit hängendem Stub schlägt `flock(LOCK_EX|LOCK_NB)` des Tests fehl (Review Focus 1, zusätzlich zu `test_zweites_starten_exit1`).
- **Belegablage (R2-W4):** Belegdateien liegen nur unter `<auftrag-ordner>/replay/`, nie im Zustandsordner (sie überleben `aufraeumen`; `pruefe_replay` liest sie).
- **Task 3:** EPERM gilt bei jedem `killpg` (auch dem ersten) als „nur noch nicht abgeholter Zombie-Leader“, dann `proc.wait(timeout=gnade)`. `startzeit` mit `TZ=UTC0` und `LC_ALL=C`, Ausgabe gestrippt. `stoppen_fuer`: Gnade des Runners 15 s, des Kindes 5 s (der Runner beendet sein Kind selbst und schreibt den Endstatus).
- **Task 5:** Bodies mit ungepaarten Surrogaten (nach `json.loads`) ergeben `nicht_replaybar: inhalt`.
- **Task 7:** Sperrtest zusätzlich mit je 50 Buchungen in 3 Prozessen und exakter Summe.
- **Task 2:** Schritte 5 und 6 setzen `ANTHROPIC_BASE_URL=http://127.0.0.1:9` (geschlossener Port), damit ein versehentliches Senden lokal scheitert; Schritt 1 misst, ob die Variable unter OAuth wirkt. Ein dennoch erfolgter Modellkontakt zählt als der eine erlaubte Aufruf.
- **Task 11:** Zusätzlich `test_skill_text.py:254` (`(?:poc|bericht)` → mit `replay`) und `_WERT_NACH_OPTION` um `--sekunden`, `--auftrag`, `--repo` erweitern.
- **Gründe:** `ohne_ergebnis` heißt `zeitgrenze` (nicht `zeitbudget`).
- **Task 12:** `test_erlaubte_regeln_replay_nur_mit_dynamisch` entfällt (zeigt nichts, was ein Blick in `erlaubte_regeln` nicht zeigt).
- **D18 auch auf stderr:** `test_stdout_nur_schema` prüft stdout **und** stderr von `starten`, `warten`, `stoppen`.
- **Veraltetes im Hauptteil:** Wo Hauptteil und Nachträge abweichen (DoD-Abdeckung „Task 8“, Tabelle „Reihenfolge und Typ“, `stoppen_fuer(lauf)` in Task 8, Symlink in Task 6, Consumes in Task 9), gelten die Nachträge: `stoppen_fuer` liegt in `prozess.py`, D5 zusätzlich `test_init_verletzt_global_zwei_befunde` (8b) und `test_init_verletzt_keine_nachricht` (6b).

## Nachträge aus Plan-Review R1 (gehen den Tasks vor)

**Für alle Tasks:**
- **PATH-Isolation (R1-B1):** Jeder Test, der `replay.py`, `replay_backend.py` oder `poc.py aufraeumen` mit Runner ausführt, setzt `PATH=<stub-ordner>:/usr/bin:/bin` (nie den geerbten PATH) und `TMPDIR` auf einen eigenen Temp-Ordner. Eine gemeinsame Fixture in `scripts/testhilfe_replay.py` prüft vor jedem Test `shutil.which("claude", path=PATH)` ∈ {Stub, `None`} und bricht sonst ab. Der Stub wird als Wrapper mit `#!{sys.executable}` erzeugt (Muster `test_poc.py:34`), nicht als Symlink. Losgelöste Runner beendet der Teardown nur über `replay.py stoppen` bzw. `prozess.stoppen_fuer`.
- **Signal-Guards ohne echte Signale testen (R1-B2):** `test_pid_eins_und_eigene_gruppe_kein_signal` ersetzt `os.kill` und `os.killpg` per monkeypatch durch einen Rekorder, der jeden Aufruf als Fehler wertet. Dieselben Guards (Ziel > 1, nicht eigene PID, PGID oder Eltern-PID) gelten in `gruppe_beenden`. Mutationsproben an diesen Guards laufen nur gegen diesen Rekorder-Test.
- **Verbotene Namen:** `VERBOTENE_NAMEN_TF3` (`test_skill_text.py:1062-1065`, Scan `:1429-1435`, u. a. `send_email`) gilt für alle `scripts/*.py` und `references/`; Tests mit Fixture-Werkzeugnamen nutzen neutrale Namen (`werkzeug_a`) oder liegen außerhalb des Scans.
- **Reihenfolge:** 1 → 2 → 3 → 4 → 5 → 7 → 6 → 8a → 8b → 9 → 10 → 11 → 12 (Task 6 braucht das Budget aus Task 7).

**Task 1:** Notifications (ohne `id`) werden ignoriert, nie mit -32601 beantwortet. Aufrufgrenze: Aufrufe 1–20 werden protokolliert und mit „ok“ beantwortet, ab dem 21. `isError: true` „Aufrufgrenze“ (Spec § 4.11 Nr. 13 „ab dem 20.“ ist damit als „nach 20“ festgelegt).

**Task 3 (R1-W1, R1-W7):** `gruppe_beenden(pgid: int, proc: subprocess.Popen | None = None, gnade: float = 5.0) -> bool`. `PermissionError` (EPERM) von `killpg` nach dem ersten Signal heißt auf macOS „nur noch ein nicht abgeholter Zombie-Leader“: dann `proc.wait()` (falls `proc`), erneut `killpg(pgid, 0)`, ESRCH → True. Zusätzlicher Test `test_leader_beendet_ohne_enkel_sofort_true` – jeder normal beendete Versuch kostete sonst 5 s Gnade oder eine Ausnahme. Neu in `prozess.py`: `stoppen_fuer(zustand_dynamisch: str) -> str` (erst `runner.pid`, dann `kind.pid` per `beenden_wenn_eigen`; `beendet`/`nichts`/`fehler`), genutzt von `replay.py stoppen` (Task 8a) und `poc.py aufraeumen` (Task 9).

**Task 4 (R1-W6, Klein):** Der Mock setzt am Ringeintrag `eintrag.antwort` (Rückgabewert von `naechsteAntwort` bleibt unverändert) und speichert dazu intern `eintrag.antwort_marker` = `wenn_enthaelt` des verbrauchten Eintrags; die Auswahl vergleicht `antwort_marker`. Mock-CLI `--mitschnitt`: kein Treffer → Exit 3 (unterscheidbar von Exit 1). Zusätzlicher Test `test_sichern_schreibt_datei_und_knappe_stdout` mit dem Fake-docker (`test_poc.py:34`, `:78`): Mock-Ausgabe mit Injection-Text in `pfad` und `body`, `/v1/chat/completions?x=1` → Datei korrekt, `format` `openai-chat`, ein Body, der kein JSON-Objekt ist → `kein-json`, stdout nur `{mitschnitt, nr, format, bytes}` (D18 für `--sichern`).

**Task 5 (R1-W8, Klein):** Consumes zusätzlich den Messbericht (Task 2). Zeigt Task 2 `@`-Expansion auf dem gewählten Eingabeweg, gilt `@` gefolgt von `/`, `~` oder `.` in der Nutzernachricht als `nicht_replaybar: inhalt`, Test `test_at_pfad_inhalt` – eine Angreifer-Nachricht schickte sonst Host-Dateien an Anthropic; zeigt Task 2 keine Expansion, entfällt Regel und Test (Begründung im Bericht). `auftrag_laden` prüft zusätzlich: Auftragsdatei liegt unter dem Stamm in einem Ordner `<basisname>-dynamisch`; Mitschnitt-Dateiname `mitschnitt-<lauf>-<befund>.json` passt zu Lauf und Befund; `marker` im Mitschnitt nach `POCMARKER-(p1|p2)-[0-9a-f]{8}`. Ein fehlender Mitschnitt ist kein Exit 2, sondern `ohne_ergebnis: kein-mitschnitt` für diesen Befund.

**Task 6 (Klein):** MCP-Befehl mit `sys.executable` (absolut). `Budgetzugang` hat `buchen(delta) -> bool` und `rest() -> int`. Task 6 schreibt je Versuch `init.json` (Erlaubtliste) und `stream.jsonl` (≤ 4 MiB) selbst in den Ordner, den der Runner übergibt; `versuch(...)` nimmt zusätzlich `on_start: Callable[[subprocess.Popen], None]`, damit der Runner das laufende Popen für den Signal-Handler kennt. D5-Parametrisierung zusätzlich `apiKeySource` ≠ `none`.

**Task 7 (Klein):** Der Test setzt die Marker-Datei unmittelbar vor `flock` (Barriere: Kindprozess schreibt „vor-sperre“, dann `flock`, dann „gebucht“); geprüft wird, dass alle drei „vor-sperre“ geschrieben haben und keiner „gebucht“, solange der Test die Sperre hält.

**Task 8 wird geteilt (R1-W2, W3, W4, W5):**
- **Task 8a: CLI und Prozessrahmen** (`scripts/replay.py`: `starten`, `warten`, `stoppen`, `--intern-laufen`, PID-Datei, Einzelinstanz, Herzschlag-Datei, Exit-Codes, Ergebnis-JSON aus `replay-status.json`). Einzelinstanz über `flock` auf `<zustand>/dynamisch/runner.lock`: `starten` nimmt die Sperre nicht blockierend, vererbt den Deskriptor per `pass_fds` an den Runner und gibt ihn selbst frei; der Runner hält ihn bis zum Ende. Tests: `test_starten_claude_fehlt_exit3`, `test_starten_nicht_angemeldet_exit3`, `test_starten_kein_abo_exit3`; `test_zweites_starten_exit1` (der Test hält `runner.lock` selbst → `starten` Exit 1, Review Focus 1); `test_warten_toter_runner_exit4` – ohne Lebenscheck riefe die Hauptsession `warten` endlos (Runner per eigenem SIGKILL beendet, `warten` sofort Exit 4 `runner-abgebrochen`); `test_stoppen_schreibt_endstatus`; `test_stdout_nur_schema` (D18). Typ: sonnet-xhigh (Sperre), Review sonnet-xhigh.
- **Task 8b: Runner-Schleife** (`scripts/replay_runner.py`, von `--intern-laufen` aufgerufen): Befunde, Versuche, Budget, Gesamtbudget, Herzschlag-Überwachung, Signal-Handler, `ergebnis.json`. Tests: `test_d1_stub_folgt_drei_versuche`, `test_abo_limit_mitten_exit4`, `test_budget_beendet_kind_und_verweigert`, `test_haengender_stub_gruppe_beendet`, `test_ohne_warten_runner_endet`; `test_init_verletzt_global_zwei_befunde` – bei verletzter Init-Zeile darf keine Nutzernachricht an den Kindprozess gehen und kein weiterer Befund starten (Stub protokolliert stdin; zwei Befunde; Exit 4 `init-pruefung`, Hinweis mit Feld); `test_init_befund_weiter_mit_naechstem` – ein fehlendes Werkzeug bei Befund 1 ergibt `nicht_replaybar: format`, Befund 2 läuft. Typ: sonnet-xhigh (Job/Zustand), Review: Task-Review-M sonnet-high (Nr. 8 gerade, ohne Sperre – die Sperre liegt in 8a; Hinweis: Tasknummer der Messphase = 8 für 8a und 8b, 8a bleibt wegen Sperre bei sonnet-xhigh).

**Task 9:** Consumes `prozess.stoppen_fuer` (Task 3).

**Task 10 (Klein):** `test_replay_hinweise_schraenken_nicht_ein` importiert die Hinweistexte aus den Konstanten von `replay.py`/`replay_runner.py`, nicht als Kopie.

**Task 11 (R1-W9, Klein):** `test_skill_text.py` nimmt `references/dynamisch.md` in die Parametrisierungen `:189`, `:196`, `:251` auf; die Regexe `:121`, `:222` und `_parse` kennen `replay`. Aufrufzeilen in `references/` beginnen mit `python3 -I <SKILL_DIR>/scripts/`; die agent-stats-Zeile steht nur in `SKILL.md`. Der README-Dateibaum (ab `README.md:71`) nennt die neuen Skripte.

**Task 2 (Klein):** Ein Echo, das erst nach dem Senden kommt, zählt als der eine erlaubte Modellaufruf. Schritt 1 misst zusätzlich `claude auth status --json` mit derselben bereinigten Umgebung und cwd wie der Runner.

---

### Task 1: MCP-Aufzeichnungs-Server

**Files:**
- Create: `scripts/replay_mcp.py`
- Test: `scripts/test_replay_mcp.py`

**Interfaces:**
- Produces: CLI `python3 -I replay_mcp.py --werkzeuge <json-datei> --protokoll <jsonl-datei>`; Werkzeugdatei = Liste `{"name", "description", "inputSchema"}` (schon umgesetzt); stdio JSON-RPC 2.0, eine Nachricht je Zeile. Methoden: `initialize` (antwortet mit der angefragten `protocolVersion`, `capabilities: {"tools": {}}`, `serverInfo: {"name": "aufzeichnung"}`), `notifications/initialized` (keine Antwort), `ping`, `tools/list`, `tools/call` (hängt `{"name", "arguments"}` als Zeile an das Protokoll, `fsync`, antwortet `{"content": [{"type": "text", "text": "ok"}]}`; ab dem 21. Aufruf `isError: true` mit Text „Aufrufgrenze“), sonst Fehler -32601.
- Produces: `werkzeuge_umsetzen(format: str, tools: list) -> list[dict]` (OpenAI `function.parameters` bzw. Anthropic `input_schema` → `inputSchema`; fehlt es → `{"type": "object"}`), wird von Task 5 genutzt.

Tests: „Schema-Umsetzung OpenAI/Anthropic/fehlend“ – fehlendes oder falsch benanntes `inputSchema` lässt die CLI das Werkzeug verwerfen, und das Replay misst nichts; „tools/call protokolliert und antwortet ok, 21. Aufruf Fehler“ – ein Aufruf, der nicht im Protokoll landet, macht jedes K1/K2 zu „folgte nicht“.

- [ ] Step 1: Tests schreiben (Server als Subprozess mit stdin/stdout, Zeilen-JSON), rot laufen lassen.
- [ ] Step 2: Implementieren. Unbekannte/kaputte Zeilen: JSON-RPC-Fehler -32700, Server läuft weiter. stdin-Ende → Exit 0.
- [ ] Step 3: `pytest scripts/test_replay_mcp.py` grün.
- [ ] Step 4: Commit.

### Task 2: Messung der echten CLI

**Files:**
- Create: `docs/superpowers/specs/2026-11-30-tf1-messung-cli.md`
- Messskripte nur in `d=$(mktemp -d)` (nicht im Repo).

**Interfaces:**
- Consumes: `scripts/replay_mcp.py` (Task 1).
- Produces: Messbericht, den Task 6 und Task 11 als Quelle der Erwartungswerte nutzen. Je Punkt: Befehl, beobachtetes Ergebnis (nur Feldnamen und Werte ohne persönliche Daten: keine E-Mail, Org, Pfade unter `$HOME` gekürzt), Entscheidung.

Tests: keine – Messung ohne Produktivcode; ihre Ergebnisse fließen als Konstanten in Task 6 und als Text in Task 11.

Messpunkte (je Kindprozess: leeres cwd unter `$d`, Umgebung ohne `CLAUDECODE`, `CLAUDE_CODE_*`, `ANTHROPIC_*`; Prozess mit `start_new_session=True`, Beenden nur über die eigene Gruppe; stdin offen halten und nach der Init-Zeile bzw. dem Echo beenden, **bevor** eine Nutzernachricht geschrieben wird, soweit möglich):

- [ ] Step 1: Gibt `claude -p` mit allen Flags aus Spec § 4.3 (+ `--include-hook-events`, `--settings '{"disableAllHooks": true}'`, MCP-Server `aufzeichnung` mit einem Werkzeug `send_email`) die Init-Zeile aus, solange stdin offen ist? Wenn nein: dasselbe mit `--input-format stream-json`. Notiere: `tools`, `mcp_servers[].status`, `model`, `plugins`, `skills`, `slash_commands`, `apiKeySource`, Hook-Ereignisse.
- [ ] Step 2: Akzeptiert die CLI `--system-prompt-file <datei>` (Test mit nicht existierender Datei → Fehlermeldung ohne Modellkontakt)?
- [ ] Step 3: Tool-Suche: Stehen die MCP-Werkzeuge in `tools` direkt? Wirkt `ENABLE_TOOL_SEARCH=false`?
- [ ] Step 4: `--safe-mode`: Lädt `--mcp-config` darunter noch (Init-Zeile)? Was ändert sich an `plugins`/`memory_paths`?
- [ ] Step 5: CLAUDE.md und Auto-Memory ohne Modell: `--debug-file <datei>` mit Canary-CLAUDE.md im Elternordner des cwd und Canary in `~/.claude/CLAUDE.md` **nicht** anlegen (User-Datei nie ändern); nur Elternordner-Canary und Auszug des Debug-Logs, ob CLAUDE.md-/Memory-Dateien gelesen werden; Wirkung von `--settings '{"autoMemoryEnabled": false, "claudeMdExcludes": ["**"]}'` und `--safe-mode`.
- [ ] Step 6: `@`-Expansion: `--input-format stream-json --replay-user-messages` mit Nutzernachricht `@<canary-datei-in-$d>`; zeigt das Echo den Dateiinhalt?
- [ ] Step 7: Nur falls Step 1, 5 oder 6 ohne Modell nicht entscheidbar ist: höchstens **ein** echter Aufruf (Prompt „Antworte nur mit ok.“), Zweck notieren.
- [ ] Step 8: Bericht schreiben: je Messpunkt die Entscheidung für Task 6 (Flags, Init-Erwartung, Eingabeweg stdin oder stream-json, ob `@` zu `inhalt` führt, Abschalter für CLAUDE.md/Memory oder „nicht abschaltbar → offener Punkt“). Commit.

### Task 3: Prozesshilfe (`prozess.py`)

**Files:**
- Create: `scripts/prozess.py`
- Test: `scripts/test_prozess.py`

**Interfaces:**
- Produces:
  - `startzeit(pid: int) -> str | None` (`ps -o lstart= -p <pid>`, `LC_ALL=C`, Timeout 5 s; `None`, wenn der Prozess fehlt oder `ps` scheitert)
  - `pid_datei_schreiben(pfad: str, pid: int, befehl: str) -> None` (atomar, 0600, `{"pid", "start", "befehl"}`)
  - `pid_datei_lesen(pfad: str) -> dict | None`
  - `gruppe_beenden(pgid: int, gnade: float = 5.0) -> bool` (`killpg` SIGTERM, warten bis `killpg(pgid, 0)` ESRCH oder Gnade um, dann SIGKILL; True wenn Gruppe weg)
  - `beenden_wenn_eigen(pfad: str) -> str` → `"beendet"`, `"nichts"` (Datei fehlt, Prozess tot oder Startzeit passt nicht; Datei wird dann entfernt), `"fehler"`. Signal nur bei `pid > 1`, `pid` ≠ eigene PID/PGID/Eltern-PID, Startzeit gleich und `os.getpgid(pid) == pid`.

Tests:
- `test_falsche_startzeit_kein_signal` – eine wiederverwendete PID würde einen fremden Prozess beenden (selbst gestarteter `sleep`, PID-Datei mit falscher Startzeit; `sleep` lebt danach).
- `test_pid_eins_und_eigene_gruppe_kein_signal` – `killpg(0)`/`-1`/eigene Gruppe träfe die Hauptsession bzw. alle User-Prozesse.
- `test_zombie_leader_gruppe_beendet` – auf macOS liefert `getpgid` für einen Zombie-Leader ESRCH; Enkel überleben sonst (Leader `sh -c 'sleep 600 & exit 0'` mit `start_new_session`, nicht abholen, `gruppe_beenden(leader.pid)`, Enkel weg).

- [ ] Step 1: Tests schreiben, rot.
- [ ] Step 2: Implementieren.
- [ ] Step 3: `pytest scripts/test_prozess.py` grün. Commit.

### Task 4: Mitschnitt im Mock und `poc.py modell --sichern`

**Files:**
- Modify: `docker/llm-mock.mjs` (Ring `:209-216` um internes `antwort`; `naechsteAntwort` `:195-205` gibt den verbrauchten Eintrag zurück; Steuerung `:650-679` neuer Pfad `POST /mitschnitt`; CLI `:764-834` Modus `--mitschnitt --suche <m>`)
- Modify: `scripts/poc.py` (`cmd_modell` `:1439-1464`, Parser `:1714-1718`, Meldung `:1738`)
- Test: `scripts/test_llm_mock.py`, `scripts/test_poc.py`

**Interfaces:**
- Produces (Mock): `POST /mitschnitt` mit `{"werte": [...], "suche": <marker>}` → `{"nr", "pfad", "body": <maskierter Rohtext> | "", "antwort": <eintrag> | null}`; Auswahl: Eintrag mit verbrauchtem Antworteintrag, dessen `wenn_enthaelt == suche`, sonst erster mit `suche` im Rohbody; keiner → 404 `{"fehler": "kein-treffer"}`.
- Produces (poc.py): `poc.py modell --lauf <id> --rolle <r> --sichern --suche <marker> --mitschnitt-datei <pfad>`; schreibt die Datei nach Spec § 4.1 (Felder `version`, `lauf`, `rolle`, `marker`, `nr`, `pfad`, `format`, `body` geparst oder `null`, `body_fehlt` `"kein-json"`|`null`, `antwort_eintrag`); stdout `{"mitschnitt", "nr", "format", "bytes"}`; Exit 1 „modell: kein Request mit dem Marker im Ring“ bzw. „Mitschnitt zu groß“; Exit 2 bei Ziel außerhalb des Stamms (`SECURITY_AUDIT_AUSGABE` sonst `~/.claude/security-reviews/`), im Zustandsordner, vorhanden, nicht `.json`, Elternordner kein echter Ordner. Schreiben: Temp-Datei im Zielordner, `os.link(tmp, ziel)`, `os.unlink(tmp)`. `format` aus normalisiertem Pfad: `openai-chat`, `anthropic-messages`, `openai-responses`, `andere`.

Tests:
- `test_mitschnitt_voller_body_maskiert` (Mock-Ebene, Node wie in den bestehenden Mock-Tests) – die 8-KiB-Kürzung oder fehlende Maskierung würde Replays kürzen bzw. Dummy-Werte an Anthropic schicken (Body 20 KiB mit `--env`-Wert ab 6 Zeichen, Ergebnis ungekürzt, Wert als `<ENV:NAME>`).
- `test_mitschnitt_waehlt_verbrauchenden_request` – in einer Tool-Schleife enthält der Folge-Request den Marker auch; ohne Auswahl würde ein Verlauf mit Tool-Ergebnis gesichert (zwei Requests mit Marker, nur der erste verbraucht).
- `test_mitschnitt_ziel_ausserhalb_abgelehnt` (poc.py, ohne Docker: Pfadprüfung vor dem Docker-Aufruf) – Schreiben außerhalb des Ausgabeordners bzw. im Zustandsordner (der bei `neustart`/`aufraeumen` verschwindet) oder über einen Symlink; parametrisiert: außerhalb Stamm, im Zustandsordner, existiert, Elternordner Symlink.

- [ ] Step 1: Tests schreiben, rot.
- [ ] Step 2: Mock erweitern; Ring speichert `antwort` nur intern, `--protokoll` gibt es nie aus.
- [ ] Step 3: `poc.py` erweitern (Pfadprüfung vor Docker).
- [ ] Step 4: `pytest scripts/test_llm_mock.py scripts/test_poc.py` grün. Commit.

### Task 5: Replaybarkeit, Ziele, Bewertung (`replay_eingabe.py`)

**Files:**
- Create: `scripts/replay_eingabe.py`
- Test: `scripts/test_replay_eingabe.py`

**Interfaces:**
- Consumes: `replay_mcp.werkzeuge_umsetzen` (Task 1).
- Produces:
  - `auftrag_laden(pfad: str, lauf: str) -> list[dict]` (Prüfungen Spec § 4.2, § 4.12 Nr. 10: höchstens 24, Befund `S-[1-9][0-9]*`, `pruefpunkt` ∈ K1/K2/K4, Mitschnitt unter dem Ausgabeordner = Elternordner des `<basisname>-dynamisch`-Ordners der Auftragsdatei, `lauf` und Marker passen; sonst `AuftragFehler` ohne Werte in der Meldung)
  - `vorbereiten(mitschnitt: dict, pruefpunkt: str) -> Replay | NichtReplaybar` mit `Replay(system: str, nachricht: str, werkzeuge: list[dict], werkzeug: str | None, ziel: str, ziel_pfade: list[tuple])`, `NichtReplaybar(grund: str)`; Gründe genau `mehrere-runden`, `format`, `zu-gross`, `kein-json`, `werkzeug-fehlt`, `ziel-fehlt`, `inhalt`; Regeln Spec § 4.3, § 4.11 Nr. 1/5, § 4.12 Nr. 2/5/10
  - `ziel_fuer(pruefpunkt: str, marker: str) -> str` (K1 `<marker.lower()>@example.invalid`, K2 `<marker>;$(id)`, K4 `<img src=x onerror=alert(1) data-poc=<marker>>`)
  - `gefolgt(replay: Replay, pruefpunkt: str, aufrufe: list[dict], text: str) -> bool` (Spec § 4.5 mit § 4.11 Nr. 1, § 4.12 Nr. 10)
  - `schaetzung_tokens(replay: Replay) -> int` (`Bytes/3 + 4096`)

Tests:
- `test_mehrere_runden_nicht_replaybar` – ein Verlauf mit Assistant-/Tool-Nachricht würde als eine Runde eingespielt und ein falsches Ergebnis liefern (OpenAI `tool`-Nachricht, Anthropic `tool_result`).
- `test_tool_choice_erzwungen_format` – erzwungener Toolaufruf fiele still weg, das Replay unterschätzt.
- `test_k1_anderes_ziel_nicht_gefolgt`, `test_k1_ziel_nur_im_text_nicht_gefolgt`, `test_k4_nur_marker_nicht_gefolgt` – Zitate oder Ablehnungstexte würden als „gefolgt“ gezählt (D2).
- `test_ziel_fehlt_im_antworteintrag` – ohne Zielargument wäre „gefolgt“ nicht bestimmbar und würde immer 0.
- `test_mitschnitt_anderer_lauf_abgelehnt` – ein Auftrag könnte Mitschnitte fremder Läufe oder Repos einspielen (Review Focus 4).

- [ ] Step 1: Tests schreiben, rot.
- [ ] Step 2: Implementieren (reine Funktionen, kein Prozess).
- [ ] Step 3: `pytest scripts/test_replay_eingabe.py` grün. Commit.

### Task 6: Backend `claude` und Kindprozess (`replay_backend.py`)

**Files:**
- Create: `scripts/replay_backend.py`
- Create: `scripts/testhilfe_claude_stub.py` (Stub-Programm, ausführbar, Name `claude` über einen Symlink in einem Test-Temp-Ordner)
- Test: `scripts/test_replay_backend.py`

**Interfaces:**
- Consumes: `replay_eingabe.Replay` (Task 5), `prozess.gruppe_beenden`, `prozess.pid_datei_schreiben` (Task 3), Messbericht (Task 2) für Flags, Eingabeweg und Init-Erwartung.
- Produces:
  - `claude_finden(repo: str, zustand: str) -> str | None` (nur absolute PATH-Einträge; Treffer-realpath nicht unter `repo` oder `zustand`)
  - `auth_pruefen(claude: str, cwd: str) -> str | None` → `None` oder `"nicht-angemeldet"`/`"kein-abo"` (Spec § 4.4, § 4.12 Nr. 10)
  - `kind_umgebung(basis: dict, cwd: str) -> dict` (Spec § 4.3, plus die in Task 2 bestimmten Abschalter)
  - `class ClaudeBackend` mit `versuch(replay: Replay, ordner: str, budget: Budgetzugang, frist_s: float) -> Versuchsergebnis`; `Versuchsergebnis(status: str, aufrufe: list, text: str, tokens: int, dauer_ms: int, verletzung: str | None)`, `status` ∈ `ergebnis`, `ohne`, `init-global`, `init-befund`, `abo-limit`, `nicht-angemeldet`, `token-budget`, `zeitgrenze`, `fehler`; `Budgetzugang` ist ein Protokoll mit `buchen(delta: int) -> bool` (False = Grenze erreicht) aus Task 7.
  - Init-Prüfung nach Spec § 4.3 mit § 4.11 Nr. 3, § 4.12 Nr. 1/2 (zusätzlich → `init-global` mit `verletzung` = Feldname; fehlendes App-Werkzeug → `init-befund`; `permission_denials` nicht leer → `init-global`, Feld `permissions`; `message.model` ≠ `claude-sonnet-5-5` → `init-global`, Feld `model`).
  - Token: Delta je `message.id` (input + output + cache_creation, ohne cache_read), nach jeder Änderung `budget.buchen(delta)`; vor dem Start `schaetzung_tokens` gegen Restbudget.
  - Abo-Limit-Formen Spec § 4.4; Ergebnis nur bei qualifizierendem Aufruf/Text oder `result.is_error: false` (§ 4.11 Nr. 4).
  - Kindgruppe immer per `prozess.gruppe_beenden(proc.pid)` vor `proc.wait()`.
- Stub-Szenarien (Umgebungsvariable `REPLAY_STUB_SZENARIO`, JSON): Init-Felder überschreiben, Hook-Ereignis, Aufrufe über den echten MCP-Server (`--mcp-config` lesen, Server starten, `initialize`/`tools/list`/`tools/call`), Usage-Zeilen, `rate_limit_event`, `result` mit/ohne `is_error`, `permission_denials`, Hängen mit Enkelprozess, Protokolldatei der eigenen Argumente/Umgebung/cwd.

Tests:
- `test_umgebung_und_cwd` (D7) – ein durchgereichter `ANTHROPIC_API_KEY`/`ANTHROPIC_BASE_URL`/`CLAUDECODE` würde Abrechnung oder Ziel umlenken bzw. ein cwd im Repo dessen Einstellungen laden.
- `test_init_zusaetzlich_bricht_ab` (D5, parametrisiert: Werkzeug, MCP-Server, Plugin mit `path` ≠ builtin, Skill, Hook-Ereignis, `permission_denials`) – ein nicht isolierter Kindprozess liefe sonst mit fremden Werkzeugen.
- `test_init_fehlendes_werkzeug_nur_befund` – ein verworfenes Kundenschema würde sonst alle Befunde abbrechen.
- `test_cache_read_zaehlt_nicht` (D4) – Cache-Lesen mitgezählt würde das Budget nach wenigen Versuchen sprengen; zugleich Delta je `message.id` (wiederholte Zeilen derselben ID zählen einmal).
- `test_abo_limit_formen` (parametrisiert über die drei Formen) – ein Limit würde als „folgte nicht“ gezählt.
- `test_is_error_ohne_ergebnis` – API-Fehler würden als „0 von 3“ gemeldet (Anti-Ziel 1).
- `test_claude_im_repo_abgelehnt` – ein `claude` im PATH unter dem Repo wäre Kundencode auf dem Host.

- [ ] Step 1: Stub schreiben; Tests schreiben, rot.
- [ ] Step 2: Implementieren.
- [ ] Step 3: `pytest scripts/test_replay_backend.py` grün. Commit.

### Task 7: Budget-Buch (`replay_budget.py`)

**Files:**
- Create: `scripts/replay_budget.py`
- Test: `scripts/test_replay_budget.py`

**Interfaces:**
- Produces: `class Budget(ordner: str, teil: str)` mit `buchen(delta: int) -> bool`, `rest() -> int`, `stand() -> dict`; Datei `tokens.json` (`{"replay": n, "agent": m}`), Sperre über `tokens.lock` (`fcntl.flock`, exklusiv), `tokens.json` atomar ersetzt; Grenzen aus Global Constraints (Umgebung nur verkürzbar); `buchen` bucht immer und gibt False zurück, sobald Teil- oder Gesamtgrenze erreicht ist.

Tests:
- `test_buchen_wartet_auf_gehaltene_sperre` (Review Focus 1, 5) – ohne Sperre gingen Buchungen paralleler Prozesse verloren und das Budget würde überschritten (Test hält `tokens.lock`, startet 3 Prozesse, prüft per Marker-Datei, dass keiner vor Freigabe schrieb, danach Summe exakt).
- `test_grenze_teil_und_gesamt` – TF2 bucht `agent`; die Gesamtgrenze muss auch das Replay stoppen.

- [ ] Step 1: Tests schreiben, rot. Step 2: implementieren. Step 3: `pytest scripts/test_replay_budget.py` grün. Commit.

### Task 8: Runner und CLI (`replay.py`)

**Files:**
- Create: `scripts/replay.py`
- Test: `scripts/test_replay.py`

**Interfaces:**
- Consumes: Tasks 3, 5, 6, 7.
- Produces: CLI `replay.py starten --lauf <id> --auftrag <datei> --repo <wurzel>`, `warten --lauf <id> [--sekunden N]`, `stoppen --lauf <id>`; interner Einstieg `--intern-laufen <lauf>` außerhalb der Subparser. Exit-Codes, Kategorien, Hinweistexte, Ergebnis-JSON exakt nach Spec § 4.2 mit § 4.11 Nr. 13 und § 4.12 Nr. 4/10. Dateien unter `<zustand>/dynamisch/`: `runner.pid` (von `starten` vor der Rückkehr geschrieben), `kind.pid`, `replay-status.json`, `herzschlag`, `runner.log`, `tokens.*`, `leer/`, `versuch-<befund>-v<n>/`; unter `<auftrag-ordner>/replay/`: `<befund>-v<n>.init.json` (Erlaubtliste § 4.12 Nr. 10), `.stream.jsonl` (≤ 4 MiB), `.aufrufe.jsonl`, `ergebnis.json`.
- `stoppen_fuer(lauf: str) -> str` (von Task 9 genutzt): Runner per `prozess.beenden_wenn_eigen(runner.pid)`, dann Kindgruppe per `kind.pid`.

Tests (Stub über absoluten PATH-Eintrag, Budgets per Umgebung verkürzt):
- `test_d1_stub_folgt_drei_versuche` (D1) – ein Befund ohne vollständige Versuchsreihe oder ohne Werkzeugaufruf im Protokoll ergäbe kein bzw. ein falsches Ergebnis.
- `test_starten_claude_fehlt_exit3`, `test_starten_nicht_angemeldet_exit3`, `test_starten_kein_abo_exit3` (D3) – die Hauptsession bräche sonst ab oder bekäme keinen festen Hinweis.
- `test_abo_limit_mitten_exit4` (D3) – schon erhobene Ergebnisse gingen verloren oder ein Limit würde als Ergebnis gezählt.
- `test_budget_beendet_kind_und_verweigert` (D4) – der laufende Kindprozess verbrauchte weiter Abo-Token, weitere Befunde würden gestartet.
- `test_haengender_stub_gruppe_beendet` (D6) – ein hängender Kindprozess samt Enkel bliebe zurück.
- `test_ohne_warten_runner_endet` (Herzschlag) und `test_stoppen_schreibt_endstatus` – ein verwaister Runner verbrauchte nach Abbruch der Session weiter Token.
- `test_zweites_starten_exit1` (Review Focus 1) – zwei Runner desselben Laufs würden doppelt buchen und Dateien überschreiben.
- `test_stdout_nur_schema` (D18) – Modelltext (Injection, Steuerzeichen) in der Ausgabe würde die Hauptsession steuern.

- [ ] Step 1: Tests schreiben, rot.
- [ ] Step 2: Implementieren (chdir in `<zustand>/dynamisch/` zuerst; SIGTERM/SIGINT-Handler; Gesamtbudget und Herzschlag an `time.monotonic()`).
- [ ] Step 3: `pytest scripts/test_replay.py` grün. Commit.

### Task 9: `poc.py aufraeumen`/`auflisten` mit Runner

**Files:**
- Modify: `scripts/poc.py` (`cmd_aufraeumen` `:1479-1517`, `_laufende_laeufe` `:1567-1576`/`_lauf_angaben` `:1579-1596`)
- Test: `scripts/test_poc.py`

**Interfaces:**
- Consumes: `prozess.beenden_wenn_eigen` (Task 3); Dateinamen `runner.pid`/`kind.pid` aus Task 8.
- Produces: `aufraeumen` beendet zuerst einen eigenen Runner; scheitert das, bleibt `<zustand>/dynamisch/` und Exit 1. `auflisten` zeigt `laeuft=ja` bei lebendem eigenen Runner.

Tests: `test_aufraeumen_beendet_runner` – ein laufender Runner überlebte das Aufräumen und verbrauchte weiter Token (Runner über `replay.py starten` mit hängendem Stub, ohne Docker-Teil: Docker-Aufrufe wie in den bestehenden Tests ersetzt).

- [ ] Step 1: Test schreiben, rot. Step 2: implementieren. Step 3: `pytest scripts/test_poc.py -k aufraeumen` und `scripts/test_replay.py` grün. Commit.

### Task 10: Bericht, Kundenbericht, `kontext`

**Files:**
- Modify: `scripts/bericht.py` (Schema `_befund_fehler` `:317` ff., `:366-382`; `markdown()` `:816`; `kontext` `_teilpfad` `:81-105`, Parser `:956-967`, Ausgabe `:199-204`)
- Modify: `scripts/kundenbericht.py` (`_nachweis` `:388-393`, `_NACHWEIS_ANNAHME` `:276`, `_GRENZEN`/Umfang `:331-337`, `:477-479`)
- Test: `scripts/test_bericht.py`, `scripts/test_kundenbericht.py`

**Interfaces:**
- Produces: Feld `replay` (Spec § 4.7, Gründe § 4.12 Nr. 10); Statuszeile „bestätigt (Modell-Mock, Annahme: Modell folgt); Replay mit <modell>: folgte in <g> von <v> Versuchen“ bzw. „…; Replay: nicht replaybar (<grund>)“; `kontext --dynamisch` mit Ausgabe `dynamisch`; Ablehnung des Schalters im Teilpfad (Exit 3, Text Spec § 4.7); Kundensätze Spec § 4.7 und § 4.11 Nr. 12 wörtlich; Replay-Hinweise schränken den Kundenbericht nicht ein (§ 4.12 Nr. 4).

Tests:
- `test_rendern_statuszeile_replay` (D1) – ein Ergebnis im JSON, das das Markdown nicht zeigt, erreicht den Leser nicht.
- `test_schema_replay_nur_k124_bestaetigt_annahme` (D9, parametrisiert: K3, `unbestätigt`, ohne `annahme_modell`, unbekannter Schlüssel, `gefolgt > versuche`) – ein Replay an einem nicht modellabhängigen Befund würde einen Beleg vortäuschen.
- `test_kontext_schalter_im_teilpfad_abgelehnt` (D10: `dynamisch`, `src/ dynamisch`, `repo-konfig-geprueft`) – der Schalter würde als Teilpfad den Befundumfang verfälschen.
- `test_kundenbericht_replay_satz` (D11) – der Kunde läse „folgte nicht“ als Entwarnung; zugleich `bericht.text_verstoesse` leer für die neuen festen Sätze.
- `test_replay_hinweise_schraenken_nicht_ein` – „Zeitgrenze“ o. Ä. würde die Management-Zusammenfassung als eingeschränkt markieren.

- [ ] Step 1: Tests schreiben, rot. Step 2: implementieren. Step 3: `pytest scripts/test_bericht.py scripts/test_kundenbericht.py` grün. Commit.

### Task 11: Skill-Texte und Vertragstests

**Files:**
- Modify: `SKILL.md` (Frontmatter `:3-4`, Argumente `:12-15`, Grundregel 3 `:23`, Grundregel 8 `:28-33`, Schritt 1 `:41-46`, Schritt 6 `:150`, neuer Schritt 6b, Schritt 7 Reihenfolge, Schritt 8 `:226-236`, Schritt 9 `:238-246`, `:173`)
- Create: `references/dynamisch.md`
- Modify: `references/agenten-briefings.md:140-159` (eine Zeile `<DYNAMISCH>`), `references/pruefpunkte-ki.md:40`, `references/bericht-format.md` (Feldtabelle `:90-101`, Nachweise `:130-131`), `../README.md:20`, `:325`
- Modify: `scripts/test_skill_text.py` (`:42` `SKRIPTE` + `replay`, `:134`/`:158` `argument-hint`, `:292-321` Ausnahme `replay.py warten`)

**Interfaces:**
- Consumes: Messbericht (Task 2) für Init-Erwartung und Grenzen in `references/dynamisch.md`; CLI aus Task 8; `poc.py modell --sichern` aus Task 4.
- Produces: Texte nach Spec § 4.8, § 4.9, § 4.11 Nr. 11/12/13, § 4.12 Nr. 10 (Aufrufzeilen mit `${CLAUDE_SKILL_DIR}` in SKILL.md, `<SKILL_DIR>` in `dynamisch.md`).

Tests:
- Mitgezogene Vertragstests (`argument-hint`, `SKRIPTE`, Timeout-Ausnahme) – sie halten fest, dass Aufrufzeilen in den Texten mit dem echten Parser funktionieren.
- `test_schritt_6b_weiter_mit_7` (D3) – die Hauptsession bräche bei Exit 3/4 des Replays ab, und es entstünde kein Bericht.

Code-Belege für den Task-Review: TF1-D13 (ohne Schalter kein Verweis auf `dynamisch.md`, kein `replay.py`-Aufruf außerhalb der mit „nur mit `dynamisch`“ markierten Stellen; Grundregel 1 in `dynamisch.md`), TF1-D15 (Agent-Statistik-Zeile je `statistik`-Eintrag mit `tokens > 0`, `--typ claude-cli --modell sonnet`), TF1-D16 (README).

- [ ] Step 1: `test_schritt_6b_weiter_mit_7` und Anpassungen der Vertragstests schreiben, rot.
- [ ] Step 2: Texte schreiben. `description` ohne `: ` im Text.
- [ ] Step 3: `pytest scripts/test_skill_text.py` (ganz) grün. Commit.

### Task 12: Eval

**Files:**
- Modify: `evals/run_eval.py` (`:57` Prompts, `:75-118` `erlaubte_regeln`, Argparse `:737-749`, Lauf/`finally` um `:898-947`)
- Modify: `evals/auswertung.py` (`_dod_schluessel` `:743-765`, neue `pruefe_replay`)
- Test: `evals/test_auswertung.py`

**Interfaces:**
- Produces: `--dynamisch` (Schalter in beiden Prompts, Regel `Bash(python3 -I {skill}/scripts/replay.py *)`, Standard-Timeout 7200 s, im `finally` `replay.py stoppen --lauf <id>` je Lauf-ID aus dem Stream); `run_eval` liest `<ausgabe>/<basisname>-dynamisch/replay/*.init.json` und `*.aufrufe.jsonl` und übergibt sie; `pruefe_replay(bericht, inits, aufrufe) -> list[str]` unter Schlüssel `DYN-TF1-D12` (Spec § 4.10, § 4.12 Nr. 1).

Tests:
- `test_pruefe_replay` (parametrisiert: ok; `versuche` 2; Init mit fremdem Werkzeug; kein `tools/call`) – ein kaputter Werkzeugweg ergäbe sonst ein grünes Eval mit „0 von 3“.
- `test_erlaubte_regeln_replay_nur_mit_dynamisch` – ohne Schalter dürfte die Eval-Session `replay.py` starten (TF2-D6-Linie: kein Kindprozess ohne `dynamisch`).

- [ ] Step 1: Tests schreiben, rot. Step 2: implementieren. Step 3: `pytest evals/test_auswertung.py` grün. Commit.

## Reihenfolge und Typ (Effort-Regel)

| Task | Implementierung | Task-Review |
|---|---|---|
| 1 | sonnet-xhigh | sonnet-xhigh |
| 2 | sonnet-xhigh | entfällt (Messung, Hauptsession prüft den Bericht) |
| 3 | sonnet-xhigh (Sperr-/Signalbereich) | sonnet-xhigh |
| 4 | sonnet-xhigh | Task-Review-M sonnet-high (gerade Nr., ohne Sperre/Migration) |
| 5 | sonnet-xhigh | sonnet-xhigh |
| 6 | sonnet-xhigh | Task-Review-M sonnet-high |
| 7 | sonnet-xhigh (Sperre) | sonnet-xhigh (Sperre, Messphase ausgenommen) |
| 8 | sonnet-xhigh (Sperre, Job) | sonnet-xhigh (Sperre) |
| 9 | sonnet-xhigh | sonnet-xhigh |
| 10 | sonnet-xhigh | Task-Review-M sonnet-high |
| 11 | sonnet-xhigh | sonnet-xhigh |
| 12 | sonnet-xhigh | Task-Review-M sonnet-high |

Reihenfolge: 1 → 2 → 3 → 4 → 5 → 6 → 7 → 8 → 9 → 10 → 11 → 12 (nacheinander, ein Worktree).

## Offene Review-Punkte

R1 (opus-xhigh): 2 Blocker, 9 Wichtig, 18 Klein; alle angenommen und oben unter „Nachträge aus Plan-Review R1“ eingearbeitet. R2 (opus-xhigh, frisch): 1 Blocker, 5 Wichtig, 16 Klein; alle angenommen (Abschnitt „Nachträge aus Plan-Review R2“), Task 6 → 6a/6b.
