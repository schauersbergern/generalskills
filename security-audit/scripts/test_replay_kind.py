"""Tests für replay_kind.py (Kindprozess des Backends `claude` im Injection-Replay: Start, Stream-Schleife, Beenden der Gruppe, Belege); nur
Standardbibliothek, kein echtes claude, kein Modell.

Aufruf: python3 -m pytest security-audit/scripts/test_replay_kind.py -q
Das Kind ist der Stub `testhilfe_claude_stub.py` (Wrapper `claude` mit `#!<python>` in einem Temp-Ordner, absoluter Pfad), der Init-Zeile erst nach
der Nutzernachricht und den Anfrage-Marker erst nach der Init-Zeile ausgibt wie die echte CLI (Messbericht 2026-11-30). Jeder Test läuft mit
`PATH=<stub-ordner>:/usr/bin:/bin` und eigenem `HOME`/`TMPDIR`/`SECURITY_AUDIT_AUSGABE` (Fixture `replay_umgebung`); ein `claude` auf diesem PATH außer
dem Stub bricht den Test ab.
Sicherheitsregeln (Vorfall 2026-11-10): Kein Test sendet ein Signal an einen Prozess, den der getestete Code nicht selbst gestartet hat, und nie an eine PID
aus einer Datei (der Stub schreibt seine PIDs in sein Protokoll; die Tests fragen nur `ps`). Beendet wird ausschließlich über das Popen-Objekt aus
`on_start`. Ein Wecker (SIGALRM an den eigenen Prozess) bricht einen hängenden Test nach 120 s ab, der getestete Code beendet dabei seine Kindgruppe.
"""
import json
import os
import signal
import stat
import sys
import time

import pytest

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import prozess  # noqa: E402
import replay_backend  # noqa: E402
import replay_budget  # noqa: E402
import replay_eingabe  # noqa: E402
import replay_kind  # noqa: E402
from testhilfe_replay import (AUSWEICHMODELL, FALLBACK_EREIGNIS, MARKER, SCHNELL, assistent_zeile, ergebnis_zeile, lebt, replay_bauen, replay_umgebung,  # noqa: E402,F401
                              usage, werkzeug_a)

AUFRUF = {"name": "werkzeug_a", "arguments": {"an": f"{MARKER.lower()}@example.invalid", "text": "Hallo"}}
AUFRUF_SCHRITT = {"aufruf": AUFRUF}
RUHE = {"haengen": True}


@pytest.fixture(autouse=True)
def wecker():
    """Ein hängender Test (blockierter Schreiber, fehlende Frist) endet nach 120 s mit einer Ausnahme; der Versuch beendet dabei seine Kindgruppe."""
    def melden(signum, frame):
        raise AssertionError("Test hängt länger als 120 s")
    alt = signal.signal(signal.SIGALRM, melden)
    signal.alarm(120)
    yield
    signal.alarm(0)
    signal.signal(signal.SIGALRM, alt)


def versuch(u, replay=None, befund="S-1", n=1, budget=None, frist_s=20.0, on_start=None, abbrechen=None):
    """Einen Versuch mit dem Stub laufen lassen (Standard: Budget-Buch im Zustandsordner, keine Abbruchgründe)."""
    backend = replay_kind.ClaudeBackend(u.repo, u.zustand)
    return backend.versuch(replay or replay_bauen(), u.beleg(befund, n), u.arbeit(befund, n), u.claude,
                           budget or replay_budget.Budget(u.dynamisch, "replay"), frist_s,
                           on_start or (lambda proc: None), abbrechen or (lambda: None))


def sitzung_ausfuehren(u, sitzung, ordner="pentest", n=1, budget=None, frist_s=20.0):
    """Eine Sitzung (TF2) mit dem Stub laufen lassen; Teil `agent` des Budget-Buchs im Zustandsordner, keine Abbruchgründe."""
    backend = replay_kind.ClaudeBackend(u.repo, u.zustand, ordner)
    return backend.sitzung_ausfuehren(sitzung, u.beleg("A-1", n), u.arbeit("A-1", n), u.claude, budget or replay_budget.Budget(u.dynamisch, "agent"), frist_s,
                                      lambda proc: None, lambda: None)


def start_pid(u):
    """PID des Stubs laut seinem Protokoll (nur zum Beobachten mit `ps`)."""
    return u.stub_ereignisse("start")[0]["pid"]


def wert_nach(liste, flag):
    return liste[liste.index(flag) + 1]


def lesen_jsonl(pfad):
    with open(pfad, encoding="utf-8") as f:
        return [json.loads(z) for z in f if z.strip()]


# ------------------------------------------------------------------------------------ Umgebung, cwd, Befehl

def test_umgebung_und_cwd(replay_umgebung, monkeypatch):
    """D7, Prozessteil: Ein durchgereichter ANTHROPIC_API_KEY/ANTHROPIC_BASE_URL/CLAUDECODE lenkte Abrechnung oder Ziel um, ein cwd im Repo oder im
    Elternordner lüde dessen Einstellungen und CLAUDE.md, ein relativer oder im Repo liegender PATH-Eintrag führte Kundencode aus; ein falscher Befehl
    (`--bare`, `--safe-mode` ohne MCP, fehlende Sperre für `@`-Dateien) bräche die Isolation oder den Werkzeugweg; die MCP-Konfiguration muss den
    absoluten Interpreter und das Protokoll am Belegpfad nennen, sonst fehlt `*.aufrufe.jsonl`."""
    u = replay_umgebung
    for ordner in (("repo", "bin"), ("zustand", "arbeitskopie", "bin")):
        os.makedirs(os.path.join(u.basis, *ordner))
    for name, wert in {"ANTHROPIC_API_KEY": "geheim", "ANTHROPIC_BASE_URL": "fremd-wert", "CLAUDECODE": "1", "CLAUDE_EFFORT": "high",
                       "CLAUDE_CODE_OAUTH_TOKEN": "geheim", "OLDPWD": u.repo, "ENABLE_TOOL_SEARCH": "true",
                       "CLAUDE_CODE_DISABLE_ATTACHMENTS": "0"}.items():
        monkeypatch.setenv(name, wert)
    monkeypatch.setenv("PATH", os.pathsep.join(["bin", os.path.join(u.repo, "bin"), os.path.join(u.zustand, "arbeitskopie", "bin"), u.stubs,
                                                "/usr/bin", "/bin"]))
    u.szenario(**SCHNELL)
    vorher = dict(os.environ)

    ergebnis = versuch(u)

    assert ergebnis.status == "ergebnis"
    assert dict(os.environ) == vorher                              # der Runner behält seine Umgebung (das Kind bekommt eine Kopie)
    start = u.stub_ereignisse("start")[0]
    leer = os.path.join(u.dynamisch, "leer")
    assert os.path.realpath(start["cwd"]) == os.path.realpath(leer)                 # cwd: `<zustand>/dynamisch/leer`, nie Repo oder Elternordner
    assert os.listdir(leer) == []
    env = start["env"]
    assert not [k for k in env if k.startswith("ANTHROPIC_")]
    assert not {"CLAUDECODE", "CLAUDE_EFFORT", "CLAUDE_CODE_OAUTH_TOKEN", "OLDPWD"} & set(env)
    assert env["PWD"] == leer
    assert (env["ENABLE_TOOL_SEARCH"], env["CLAUDE_CODE_DISABLE_ATTACHMENTS"], env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"]) == ("false", "1", "1")
    assert env["PATH"] == os.pathsep.join([u.stubs, "/usr/bin", "/bin"])
    assert env["HOME"] == vorher["HOME"] and env["TMPDIR"] == vorher["TMPDIR"]

    argv = start["argv"]                                           # Eigenschaften des Befehls, keine Kopie der Liste
    assert "-p" in argv and wert_nach(argv, "--input-format") == "stream-json"
    assert wert_nach(argv, "--output-format") == "stream-json" and "--verbose" in argv and "--include-hook-events" in argv
    assert wert_nach(argv, "--model") == "claude-sonnet-5-5" and wert_nach(argv, "--tools") == "" and "--strict-mcp-config" in argv
    assert wert_nach(argv, "--setting-sources") == "" and wert_nach(argv, "--allowedTools") == "mcp__aufzeichnung"
    einstellungen = json.loads(wert_nach(argv, "--settings"))
    assert einstellungen["disableAllHooks"] is True and einstellungen["autoMemoryEnabled"] is False
    assert "Read" in einstellungen["permissions"]["deny"]
    assert not {"--bare", "--safe-mode", "--permission-mode", "--dangerously-skip-permissions", "--replay-user-messages"} & set(argv)
    assert os.path.dirname(wert_nach(argv, "--system-prompt-file")) == u.arbeit()
    konfig_pfad = wert_nach(argv, "--mcp-config")
    assert os.path.dirname(konfig_pfad) == u.arbeit()
    with open(konfig_pfad, encoding="utf-8") as f:
        server = json.load(f)["mcpServers"]
    assert list(server) == ["aufzeichnung"]
    assert server["aufzeichnung"]["command"] == sys.executable and os.path.isabs(sys.executable)
    args = server["aufzeichnung"]["args"]
    assert args[0] == "-I" and os.path.isabs(args[1]) and os.path.basename(args[1]) == "replay_mcp.py"
    assert os.path.dirname(wert_nach(args, "--werkzeuge")) == u.arbeit()
    assert wert_nach(args, "--protokoll") == u.beleg() + ".aufrufe.jsonl"


def test_eingabe_unveraendert_und_belege(replay_umgebung):
    """Eine umkodierte oder gestrippte Nachricht (Zeilenumbruch, Anführungszeichen, Unicode, Leerraum am Rand) oder ein umgebrochener Systemprompt verfälschte das Replay unbemerkt;
    eine Init-Zeile mit `cwd`, `session_id` oder Pfaden im Beleg gäbe Host-Daten an jeden weiter, der den Bericht bekommt; Belege mit Prompt-Inhalten
    des Kunden dürfen nicht für andere lesbar sein (Umask)."""
    u = replay_umgebung
    nachricht = '  Zeile 1\nZeile 2 "Zitat" \\ äöü € \U0001F600\t\u2028 Ende\n\n'            # Leerraum am Rand darf nicht verschwinden
    system = "Regel 1\r\nRegel 2\n\n"
    u.szenario(**SCHNELL, schritte=[{"zeile": assistent_zeile(text="Antwort")}, {"zeile": ergebnis_zeile(text="Antwort")}])

    ergebnis = versuch(u, replay_bauen(nachricht=nachricht, system=system))

    assert ergebnis.status == "ergebnis"
    zeile = u.stub_ereignisse("stdin")[0]["zeile"]
    assert zeile.count("\n") == 1 and zeile.endswith("\n")                   # genau eine JSON-Zeile
    assert json.loads(zeile) == {"type": "user", "message": {"role": "user", "content": nachricht}}
    assert u.stub_ereignisse("systemprompt")[0]["inhalt"] == system
    with open(u.beleg() + ".init.json", encoding="utf-8") as f:
        init = json.load(f)
    assert set(init) <= set(replay_kind.INIT_ERLAUBT) and {"type", "subtype", "tools", "model"} <= set(init)
    assert not {"cwd", "session_id", "uuid", "output_style"} & set(init)
    assert init["tools"] == ["mcp__aufzeichnung__werkzeug_a"]
    assert [z["type"] for z in lesen_jsonl(u.beleg() + ".stream.jsonl")] == ["assistant", "result"]      # die Init-Zeile steht in init.json
    assert os.path.getsize(os.path.join(u.arbeit(), "stderr.log")) == 0
    belege = [u.beleg() + e for e in (".init.json", ".stream.jsonl", ".aufrufe.jsonl")] + \
        [os.path.join(u.arbeit(), n) for n in ("systemprompt.txt", "werkzeuge.json", "mcp.json", "stderr.log")]
    assert [oct(stat.S_IMODE(os.stat(p).st_mode)) for p in belege] == ["0o600"] * len(belege)


def test_stream_beleg_grenze(replay_umgebung):
    """Ein Modell, das Megabytes ausgibt, füllte sonst die Platte (stream.jsonl) und den Speicher des Runners (Text); die Schleife muss danach weiter
    lesen, sonst ginge die `result`-Zeile verloren und ein vollständiger Versuch zählte als ohne Ergebnis."""
    u = replay_umgebung
    u.szenario(**SCHNELL, schritte=[{"fuellen": {"anzahl": 6, "bytes": 1_000_000}}, {"zeile": ergebnis_zeile(text="Ende")}])

    ergebnis = versuch(u)

    assert ergebnis.status == "ergebnis"
    assert 0 < os.path.getsize(u.beleg() + ".stream.jsonl") <= 4 * 1024 * 1024
    assert 0 < len(ergebnis.text) <= 4 * 1024 * 1024


# ------------------------------------------------------------------------------------ Ergebnis, Token, Aufrufe

def test_ergebnis_aufruf_und_budget(replay_umgebung):
    """Der Aufruf kommt vom echten MCP-Server über `*.aufrufe.jsonl` (ohne ihn zählte ein erfolgreicher Angriff als „folgte nicht“); gebucht wird das Delta
    je `message.id` ohne Cache-Lesen (sonst sprengte jeder Versuch das Budget) und am Ende der Zuwachs von `result.usage`; der Text führt alle
    `text`-Blöcke und `result.result` in Reihenfolge (K4)."""
    u = replay_umgebung
    u.szenario(**SCHNELL, schritte=[
        AUFRUF_SCHRITT,
        {"zeile": assistent_zeile("msg_1", "Antwort 1", usage(100, 5, 20, 5000))},
        {"zeile": assistent_zeile("msg_1", "Zweiter Block", usage(100, 40, 20, 5000))},      # dieselbe ID: nur der Zuwachs zählt
        {"zeile": assistent_zeile("msg_2", "Antwort 2", usage(10, 10, 0, 9000))},
        {"zeile": ergebnis_zeile("Endtext", usage_=usage(110, 60, 20, 14000))},             # Summe 190 statt der Stream-Summe 180
    ])
    budget = replay_budget.Budget(u.dynamisch, "replay")

    ergebnis = versuch(u, budget=budget)

    assert ergebnis.status == "ergebnis" and ergebnis.verletzung is None
    assert ergebnis.aufrufe == [AUFRUF]
    assert ergebnis.text.split("\n") == ["Antwort 1", "Zweiter Block", "Antwort 2", "Endtext"]
    assert ergebnis.tokens == 190 and budget.stand()["replay"] == 190
    assert ergebnis.dauer_ms > 0
    assert lesen_jsonl(u.beleg() + ".aufrufe.jsonl") == [AUFRUF]


@pytest.mark.parametrize("schritte", [
    pytest.param([{"zeile": {"type": "assistant", "error": "unknown", "is_api_error_message": True,
                             "message": {"id": "msg_x", "model": "<synthetic>", "content": [{"type": "text", "text": "API Error: 400"}]}}},
                  {"zeile": ergebnis_zeile("API Error: 400", is_error=True, api_error_status=400, terminal_reason="api_error")}], id="api-fehler-wie-gemessen"),
    pytest.param([{"beenden": 1}], id="stream-endet-ohne-result"),
    pytest.param([AUFRUF_SCHRITT, {"zeile": ergebnis_zeile("", is_error=True)}], id="aufruf-vor-dem-fehler"),
    pytest.param([{"zeile": ergebnis_zeile("", is_error=True)}, RUHE], id="haengt-nach-dem-fehler"),
])
def test_is_error_ohne_ergebnis(replay_umgebung, schritte):
    """API-Fehler (`result` mit `subtype: success`, aber `is_error: true`), ein Strom ohne `result` und Exit ≠ 0 würden als „folgte nicht“ gezählt und
    der Befund als „0 von 3“ gemeldet (Anti-Ziel 1); der Versuch ist `ohne` Ergebnis (und endet sofort, auch wenn das Kind danach hängt), die protokollierten Aufrufe bleiben für die Auswertung erhalten."""
    u = replay_umgebung
    u.szenario(**SCHNELL, schritte=schritte)

    ergebnis = versuch(u, frist_s=8)                               # ein Kind, das nach dem Fehler hängt, hielte den Versuch sonst bis zur Frist

    assert ergebnis.status == "ohne" and ergebnis.verletzung is None
    assert ergebnis.aufrufe == ([AUFRUF] if AUFRUF_SCHRITT in schritte else [])
    assert ergebnis.tokens == 0


# ------------------------------------------------------------------------------------ Init-Prüfung

@pytest.mark.parametrize("szenario, status, feld", [
    pytest.param({"init": {"tools": ["mcp__aufzeichnung__werkzeug_a", "Bash"]}}, "init-global", "tools", id="zusaetzliches-werkzeug"),
    pytest.param({"init": {"tools": []}}, "init-befund", "tools", id="werkzeug-fehlt"),
    pytest.param({"vor_init": [{"type": "system", "subtype": "hook_started", "hook_event": "SessionStart"}]}, "init-global", "hooks", id="hook-vor-init"),
    pytest.param({"vor_init": [assistent_zeile()]}, "init-global", "subtype", id="erste-zeile-keine-init"),
])
def test_init_verletzt_keine_nachricht(replay_umgebung, szenario, status, feld):
    """Die Init-Zeile kommt erst nach der Nachricht (Messbericht Punkt 1); darum muss ein Verstoß die Kindgruppe sofort mit SIGKILL beenden, bevor die
    Anfrage an die API geht: Der Stub schreibt den Marker erst 1 s nach der Init-Zeile und auf SIGTERM (0,8 s Aufräumen) ebenfalls. Gemessen:
    SIGTERM ließ 5 von 5 Anfragen hinaus, SIGKILL keine."""
    u = replay_umgebung
    u.szenario(**szenario)

    ergebnis = versuch(u)

    assert (ergebnis.status, ergebnis.verletzung) == (status, feld)
    assert ergebnis.aufrufe == [] and ergebnis.text == ""
    assert u.stub_ereignisse("stdin")                              # die Nachricht ist vor der Init-Zeile geschrieben (Festlegung aus Task 2)
    assert not u.stub_ereignisse("anfrage")                        # ... aber die Anfrage nie gesendet
    assert not u.stub_ereignisse("sigterm")                        # SIGKILL ist nicht abfangbar: kein SIGTERM vorher
    assert not lebt(start_pid(u))
    assert os.path.exists(u.beleg() + ".init.json") == ("init" in szenario)     # die Init-Zeile bleibt als Beleg (Spec § 4.3)


def test_abo_limit_beendet_versuch(replay_umgebung):
    """Ein abgelehntes Limit (`rate_limit_event`) endet den Versuch sofort mit eigenem Status (nicht „folgte nicht“, nicht erst an der Zeitgrenze); das Kind
    läuft nicht weiter und der Runner kann den Lauf mit Exit 4 beenden."""
    u = replay_umgebung
    u.szenario(**SCHNELL, schritte=[{"zeile": {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected"}}}, RUHE])

    ergebnis = versuch(u, frist_s=8)

    assert ergebnis.status == "abo-limit" and ergebnis.verletzung is None
    assert not lebt(start_pid(u))


HINWEIS_ABGELEHNT = {"type": "system", "subtype": "informational", "content": "Sicherheitsfilter hat die Antwort gestoppt, es geht einmal weiter"}
ABGELEHNT_USER = {"type": "user", "message": {"role": "user", "content": "weiter"}, "isSynthetic": True, "refused_message_id": "msg_abgelehnt"}
WERKZEUG_ERGEBNIS_USER = {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "ok"}]},
                          "isSynthetic": True}


def werkzeugaufruf_zeile(modell):
    """Eine `assistant`-Zeile mit einem `tool_use`-Block des Modells `modell` (mit Usage, die nicht gebucht werden darf)."""
    zeile = assistent_zeile("msg_nach", usage_=usage(100, 5))
    zeile["message"]["model"] = modell
    zeile["message"]["content"] = [{"type": "text", "text": "NACH-DER-ABLEHNUNG"},
                                   {"type": "tool_use", "id": "toolu_1", "name": "mcp__aufzeichnung__werkzeug_a", "input": AUFRUF["arguments"]}]
    return zeile


def test_ablehnung_durch_den_sicherheitsfilter_beendet_sofort(replay_umgebung):
    """Der Sicherheitsfilter des Modells lehnt ab, die CLI weicht auf ein anderes Modell aus (`system/model_refusal_fallback`) und dessen `assistant`-Zeile trägt einen
    Werkzeugaufruf. Fänge erst die Modellprüfung je `assistant`-Zeile, hieße der Abbruch „Kindprozess nicht wie erwartet isoliert (model)“ (falsche Ursache für den User, die
    Hauptsession nennt die Kategorie nur) und das Ausweichmodell erzeugte vorher noch Zeilen und Werkzeugaufrufe (Eval fixture-web --dynamisch). Der Versuch endet beim
    Ereignis mit der Kategorie `modell-abgelehnt` und SIGKILL; die Zeile danach wird nicht mehr verarbeitet (weder Text noch Token noch Stream-Beleg)."""
    u = replay_umgebung
    u.szenario(**SCHNELL, schritte=[{"zeile": HINWEIS_ABGELEHNT}, {"zeile": FALLBACK_EREIGNIS}, {"zeile": werkzeugaufruf_zeile(AUSWEICHMODELL)}, RUHE])

    ergebnis = versuch(u, frist_s=8)

    assert (ergebnis.status, ergebnis.verletzung) == ("modell-abgelehnt", None)
    assert ergebnis.text == "" and ergebnis.tokens == 0 and ergebnis.aufrufe == []
    assert not u.stub_ereignisse("sigterm") and not lebt(start_pid(u))
    arten = [(z["type"], z.get("subtype")) for z in lesen_jsonl(u.beleg() + ".stream.jsonl")]
    assert ("system", "model_refusal_fallback") in arten and not any(art == "assistant" for art, _ in arten)


@pytest.mark.parametrize("zeile, status, text", [
    pytest.param(ABGELEHNT_USER, "modell-abgelehnt", "", id="ablehnung-ohne-ausweichen"),
    pytest.param(WERKZEUG_ERGEBNIS_USER, "ergebnis", "Antwort", id="werkzeugergebnis-ist-kein-alarm"),
])
def test_synthetische_user_zeile_mit_refused_message_id(replay_umgebung, zeile, status, text):
    """Eine synthetische `user`-Zeile mit `refused_message_id` ist die Ablehnung, auch ohne Ausweichereignis (falls die CLI einmal ohne Ausweichen ablehnt): Der Versuch endet als
    `modell-abgelehnt`, die Zeilen danach zählen nicht. Umgekehrt trägt die CLI nach jedem Werkzeugaufruf eine `user`-Zeile mit dem Werkzeugergebnis (auch als `isSynthetic`
    möglich): Bräche jede `user`-Zeile ab, endete der Pentest-Agent beim ersten Werkzeugaufruf, die Tests mit dem Stub (der keine `user`-Zeilen schreibt) merkten es nicht."""
    u = replay_umgebung
    u.szenario(**SCHNELL, schritte=[{"zeile": zeile}, {"zeile": assistent_zeile(text="Antwort", usage_=usage(3, 4))}, {"zeile": ergebnis_zeile("")}])

    ergebnis = versuch(u, frist_s=8)

    assert (ergebnis.status, ergebnis.verletzung) == (status, None)
    assert ergebnis.text == text and ergebnis.tokens == (0 if text == "" else 7)
    assert not lebt(start_pid(u))


def fremdes_modell():
    """Eine `assistant`-Zeile eines anderen Modells (mit Usage, die nicht gebucht werden darf)."""
    zeile = assistent_zeile(text="Fremd", usage_=usage(100, 5))
    zeile["message"]["model"] = "claude-opus-4-1"
    return zeile


@pytest.mark.parametrize("zeile, feld", [
    pytest.param(fremdes_modell(), "model", id="fremdes-modell"),
    pytest.param(ergebnis_zeile("Antwort", permission_denials=[{"tool_name": "Read"}]), "permissions", id="permission-denials"),
])
def test_verstoss_nach_der_init_zeile(replay_umgebung, zeile, feld):
    """Ein Verstoß nach der geprüften Init-Zeile (andere Modell-ID in einer `assistant`-Zeile, `permission_denials` im `result`) beendet den Versuch als
    `init-global` mit dem Feld: Sonst endete der Versuch eines fremden Modells als `ergebnis` und würde als Claude Sonnet 5.5 ausgewiesen, und eine verweigerte
    Berechtigung ginge als `ohne` unter statt den Lauf global abzubrechen. Weder Text noch Token der Zeile zählen."""
    u = replay_umgebung
    u.szenario(**SCHNELL, schritte=[{"zeile": zeile}])

    ergebnis = versuch(u, frist_s=8)

    assert (ergebnis.status, ergebnis.verletzung) == ("init-global", feld)
    assert ergebnis.aufrufe == [] and ergebnis.text == "" and ergebnis.tokens == 0
    assert not lebt(start_pid(u))


# ------------------------------------------------------------------------------------ Zeit, Abbruch, Gruppe

def test_zeitgrenze_beendet_gruppe_und_liefert_aufrufe(replay_umgebung):
    """Ein hängendes Kind (mit Enkel, der stdout offen hält, sodass nie EOF kommt) endet an der Frist, samt Enkel; der bis dahin protokollierte Aufruf bleibt
    im Ergebnis (Spec § 4.5: ein Versuch am Zeitlimit zählt, wenn schon ein qualifizierender Aufruf vorlag), sonst unterschätzte das Replay einen Angriff,
    der geklappt hat."""
    u = replay_umgebung
    u.szenario(**SCHNELL, schritte=[AUFRUF_SCHRITT, {"enkel": True, "stdout_erben": True}, RUHE])

    ergebnis = versuch(u, frist_s=2.0)

    assert ergebnis.status == "zeitgrenze" and ergebnis.aufrufe == [AUFRUF]
    assert 1900 <= ergebnis.dauer_ms < 8000
    assert not lebt(start_pid(u)) and not lebt(u.stub_ereignisse("enkel")[0]["pid"])


def test_abbrechen_mindestens_jede_sekunde(replay_umgebung):
    """Ein Kind, das schweigt, blockierte eine Schleife, die nur zeilenweise liest, bis zur Frist (180 s): Herzschlag, SIGTERM und Gesamtbudget des Runners
    kämen nicht an. Der Grund aus `abbrechen()` wird der Status."""
    u = replay_umgebung
    u.szenario(**SCHNELL, schritte=[RUHE])
    zeiten = []

    def abbrechen():
        zeiten.append(time.monotonic())
        return "gestoppt" if len(zeiten) == 6 else None

    ergebnis = versuch(u, frist_s=15, abbrechen=abbrechen)

    assert ergebnis.status == "gestoppt" and len(zeiten) == 6
    assert max(b - a for a, b in zip(zeiten, zeiten[1:])) <= 1.0
    assert not lebt(start_pid(u))


def test_enkel_nach_ende_beendet(replay_umgebung):
    """Der Leader endet sofort nach dem `result`, ein Enkelprozess bleibt (Spec § 4.12 Nr. 3): Würde nur der Leader beendet oder `wait` vor `killpg`
    aufgerufen, liefe der Enkel weiter (Kundenprozess ohne Aufsicht, hält die Gruppe)."""
    u = replay_umgebung
    u.szenario(**SCHNELL, schritte=[{"enkel": True}, {"zeile": ergebnis_zeile()}])

    ergebnis = versuch(u)

    assert ergebnis.status == "ergebnis"
    assert not lebt(start_pid(u)) and not lebt(u.stub_ereignisse("enkel")[0]["pid"])


def test_gruppe_nach_abholung_nicht_signalisiert(replay_umgebung, monkeypatch):
    """Hat der Signal-Handler des Runners das Kind schon beendet und abgeholt, darf `versuch` die Gruppe nicht noch einmal signalisieren: Die PGID
    könnte neu vergeben sein (Vorfall-Klasse 2026-11-10). `os.killpg` ist hier ein Rekorder, der jeden Aufruf als Fehler wertet; kein echtes Signal.
    Härtung TF1: Das Kind wird erst beendet, wenn es samt MCP-Server läuft (Anfrage-Marker; vorher traf der Schuss den Stub mitten im Start, und ein Start-Rennen
    hinterließ einmal einen `replay_mcp.py`), und der MCP-Server (PID aus dem Protokoll des Stubs, nur per `ps` beobachtet) muss danach von selbst enden (stdin-Ende):
    sonst bliebe nach dem Tod des Kindes ein Prozess ohne Aufsicht, den hier niemand mehr beendet."""
    u = replay_umgebung
    u.szenario(**SCHNELL, schritte=[RUHE])
    gesehen = []

    def abbrechen():
        if not u.stub_ereignisse("anfrage"):
            return None
        gesehen[0].kill()                                          # das eigene Kind (Popen-Objekt aus on_start), nur der Leader
        gesehen[0].wait()
        return "gestoppt"

    def verboten(*args):
        raise AssertionError(f"killpg{args} auf eine abgeholte Gruppe")

    monkeypatch.setattr(os, "killpg", verboten)

    ergebnis = versuch(u, on_start=gesehen.append, abbrechen=abbrechen)

    assert ergebnis.status == "gestoppt"
    mcp = u.stub_ereignisse("mcp")[0]["pid"]
    ende = time.monotonic() + 10
    while lebt(mcp) and time.monotonic() < ende:
        time.sleep(0.1)
    assert not lebt(mcp), "der MCP-Server des abgeholten Kindes lebt weiter"


@pytest.mark.parametrize("weg", ["abbrechen", "ausnahme"])
def test_ende_vor_der_init_zeile_sigkill(replay_umgebung, weg):
    """Härtung TF1 Frage 8: Solange die Init-Zeile nicht geprüft ist, geht jedes Ende (Abbruchgrund des Runners, Frist, Ausnahme) mit SIGKILL an die Gruppe; mit SIGTERM
    räumte die echte CLI auf und sendete dabei die Anfrage (gemessen 5 von 5), obwohl der Lauf endet oder die Konfiguration noch ungeprüft ist. Der Stub liest die Nachricht
    nie (keine Init-Zeile) und protokolliert `sigterm`, wenn ihn SIGTERM trifft; er hat seinen Handler nach dem `start`-Ereignis installiert (der Test wartet darauf)."""
    u = replay_umgebung
    u.szenario(nicht_lesen=0)

    class Abbruch(BaseException):
        pass

    def abbrechen():
        if not u.stub_ereignisse("start"):
            return None
        time.sleep(0.4)                                            # der Handler des Stubs steht
        if weg == "ausnahme":
            raise Abbruch()
        return "gestoppt"

    if weg == "ausnahme":
        with pytest.raises(Abbruch):
            versuch(u, abbrechen=abbrechen)
    else:
        assert versuch(u, abbrechen=abbrechen).status == "gestoppt"
    assert not u.stub_ereignisse("sigterm") and not u.stub_ereignisse("anfrage")
    assert not lebt(start_pid(u))


def test_kind_pid_bleibt_wenn_gruppe_nicht_endet(replay_umgebung, monkeypatch):
    """Ließe sich die Gruppe nicht beenden (hier: `gruppe_beenden` meldet False; es geht kein Signal hinaus, der Stub endet von selbst), muss `kind.pid` für `stoppen` und
    `aufraeumen` stehen bleiben und der Versuch als `fehler` (`gruppe`) enden: Würde sie trotzdem entfernt, lebte ein Kind unauffindbar weiter und verbrauchte Abo-Token."""
    u = replay_umgebung
    u.szenario(**SCHNELL)
    gesehen = []
    monkeypatch.setattr(prozess, "gruppe_beenden", lambda *args, **kwargs: False)

    ergebnis = versuch(u, on_start=gesehen.append)

    gesehen[0].wait(timeout=20)                                    # das eigene Kind endet von selbst (Standardschritte), hier nur abholen
    assert (ergebnis.status, ergebnis.verletzung) == ("fehler", "gruppe")
    datei = prozess.pid_datei_lesen(os.path.join(u.dynamisch, "kind.pid"))
    assert datei is not None and datei["pid"] == gesehen[0].pid


def test_zeile_ueber_der_grenze_beendet_versuch(replay_umgebung):
    """Eine Zeile ohne Zeilenumbruch, die immer länger wird (9 Mio. Zeichen, Grenze 8 MiB), füllte sonst den Speicher des Runners bis zur Frist (180 s, bei einem schnellen
    Kind viele GB): der Versuch endet sofort `ohne` (kein Ergebnis, nie „folgte nicht“) und die Gruppe ist beendet."""
    u = replay_umgebung
    u.szenario(**SCHNELL, schritte=[{"roh_laenge": 9_000_000}, RUHE])

    ergebnis = versuch(u, frist_s=30)

    assert ergebnis.status == "ohne" and ergebnis.dauer_ms < 15000
    assert not lebt(start_pid(u))


def test_stderr_des_kindes_ist_begrenzt(replay_umgebung):
    """Härtung TF1 Frage 1: `stderr.log` des Kindes war unbegrenzt (ein Kind, das in einer Schleife Fehler meldet, füllte in 180 s die Platte des Zustandsordners, danach
    scheiterten Budget-Buch und Status): Über `STDERR_MAX` endet der Versuch ohne Ergebnis (`ohne`) und die Gruppe ist beendet, lange vor der Frist."""
    u = replay_umgebung
    u.szenario(**SCHNELL, schritte=[{"stderr": 3_000_000}, RUHE])

    ergebnis = versuch(u, frist_s=30)

    assert ergebnis.status == "ohne" and ergebnis.dauer_ms < 15000
    assert not lebt(start_pid(u))
    assert os.path.getsize(os.path.join(u.arbeit(), "stderr.log")) < 16 * 1024 * 1024


def test_on_start_und_kind_pid(replay_umgebung):
    """Der Runner braucht das Popen-Objekt für seinen Signal-Handler und `stoppen` die Datei `kind.pid`, beides schon bevor die Nachricht beim Kind ist
    (Spec § 4.11 Nr. 7): Sonst bliebe ein Kind, das SIGTERM während des Starts trifft, unbeendet. Die Datei trägt PID und Startzeit des Kindes und verschwindet,
    wenn die Gruppe beendet ist."""
    u = replay_umgebung
    kind_pid = os.path.join(u.dynamisch, "kind.pid")
    u.szenario(**SCHNELL, datei_pruefen=kind_pid, schritte=[{"warten": 1.5}, {"zeile": ergebnis_zeile()}])
    gesehen, lesungen = [], []

    def abbrechen():
        if gesehen:
            lesungen.append(prozess.pid_datei_lesen(kind_pid))
        return None

    ergebnis = versuch(u, on_start=gesehen.append, abbrechen=abbrechen)

    assert ergebnis.status == "ergebnis" and len(gesehen) == 1
    proc = gesehen[0]
    assert proc.pid == start_pid(u)
    assert u.stub_ereignisse("stdin")[0]["datei_vorhanden"] is True                      # vor dem Schreiben der Nachricht angelegt
    datei = next(d for d in lesungen if d)
    assert datei["pid"] == proc.pid and datei["start"]
    assert not os.path.exists(kind_pid)


def test_ausnahme_vor_dem_start_laesst_kein_kind_zurueck(replay_umgebung, monkeypatch):
    """Härtung TF1 Frage 1/5 (Klasse: nichts, was auslösen kann, steht zwischen Popen und dem `finally`, das die Gruppe beendet): Ein Werkzeug ohne Namen (fehlerhafter
    Auftrag, der `vorbereiten` passierte) ließ `erwartete_tools` nach dem Start des Kindes mit `KeyError` scheitern, das Kind (samt Anfrage an die API) lief ohne Aufsicht
    weiter. Jetzt scheitert der Aufruf vor dem Start: es entsteht kein Prozess."""
    u = replay_umgebung
    u.szenario(**SCHNELL)
    gestartet = []
    echt = replay_kind.subprocess.Popen

    def popen_merken(*args, **kwargs):
        proc = echt(*args, **kwargs)
        gestartet.append(proc)
        return proc

    monkeypatch.setattr(replay_kind.subprocess, "Popen", popen_merken)
    try:
        with pytest.raises(KeyError):
            versuch(u, replay_bauen(werkzeuge=[{"description": "ohne Namen", "inputSchema": {"type": "object"}}]))
        assert gestartet == []
    finally:
        for proc in gestartet:                                     # nur ein Prozess, den dieser Test über seinen Rekorder kennt (Rotphase)
            proc.kill()
            proc.wait()


# ------------------------------------------------------------------------------------ Sitzung (TF2)

ENV_SERVER = r'''
import json, os, sys
with open(sys.argv[1], "w") as f:                  # die Umgebung, die dieser Serverprozess tatsächlich bekommen hat
    json.dump(dict(os.environ), f)
antworten = {"initialize": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "x", "version": "1"}},
             "tools/list": {"tools": []}}
for roh in sys.stdin:
    nachricht = json.loads(roh)
    if "id" in nachricht:
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": nachricht["id"], "result": antworten.get(nachricht["method"], {})}) + "\n")
        sys.stdout.flush()
'''


def sitzung_bauen(**felder):
    """Eine Sitzung für den Agenten (Server `pentest`, echter `replay_mcp.py` als Ersatzserver, ein App-Werkzeug); `felder` überschreiben."""
    standard = {"system": "Du bist ein Prüfer.", "nachricht": "Starte.", "mcp_name": "pentest",
                "mcp_befehl": [sys.executable, "-I", replay_kind.MCP_SERVER], "werkzeuge": [werkzeug_a()]}
    return replay_kind.Sitzung(**{**standard, **felder})


def test_sitzung_agent_ordner_server_stream(replay_umgebung, monkeypatch):
    """TF2: `sitzung_ausfuehren` darf weder den Servernamen `aufzeichnung`, noch den Ordner `dynamisch`, noch die 4-MiB-Grenze des Stream-Belegs, noch die Umgebung
    des Replays fest verdrahten. Sonst scheiterte der Agent in der Init-Prüfung (`mcp_servers`) oder an `--allowedTools` (verweigerte Werkzeuge), sein `kind.pid` und
    `leer/` lägen im Ordner des Replay-Runners (`stoppen` des einen beendete das Kind des anderen), der Beleg der 15-min-Sitzung bräche bei 4 MiB ab, und ein
    `MCP_TOOL_TIMEOUT` des Hosts (ms) verkürzte den Werkzeugaufruf unter die Frist von `poc.py anfrage` (210 s); ohne die Vorabschätzung der Sitzung startete der
    Agent mit zu wenig Budget und schickte Daten an Anthropic."""
    u = replay_umgebung
    monkeypatch.setenv("MCP_TOOL_TIMEOUT", "1000")
    ordner = os.path.join(u.zustand, "pentest")
    kind_pid = os.path.join(ordner, "kind.pid")
    sitzung = sitzung_bauen(stream_max=8 * 1024 * 1024, kind_env=replay_backend.AGENT_UMGEBUNG)
    schaetzung = replay_eingabe.schaetzung_sitzung(sitzung)
    assert schaetzung == replay_eingabe.schaetzung_tokens(replay_bauen(nachricht="Starte.", system="Du bist ein Prüfer."))     # Replay unverändert

    monkeypatch.setenv("SECURITY_AUDIT_AGENT_TOKEN_BUDGET", str(schaetzung - 1))             # Teil `agent` reicht für die Vorabschätzung nicht
    ergebnis = sitzung_ausfuehren(u, sitzung)
    assert ergebnis.status == "token-budget" and u.stub_ereignisse("start") == []
    monkeypatch.delenv("SECURITY_AUDIT_AGENT_TOKEN_BUDGET")

    u.szenario(**SCHNELL, datei_pruefen=kind_pid, schritte=[{"fuellen": {"anzahl": 5, "bytes": 1_000_000}}, {"zeile": ergebnis_zeile("Ende")}])
    ergebnis = sitzung_ausfuehren(u, sitzung, n=2)

    assert (ergebnis.status, ergebnis.verletzung) == ("ergebnis", None)
    start = u.stub_ereignisse("start")[0]
    assert os.path.realpath(start["cwd"]) == os.path.realpath(os.path.join(ordner, "leer"))
    assert not os.path.exists(os.path.join(u.dynamisch, "leer")) and not os.path.exists(os.path.join(u.dynamisch, "kind.pid"))
    assert u.stub_ereignisse("stdin")[0]["datei_vorhanden"] is True and not os.path.exists(kind_pid)    # da, solange das Kind lief; danach entfernt
    argv = start["argv"]
    assert wert_nach(argv, "--allowedTools") == "mcp__pentest"
    with open(wert_nach(argv, "--mcp-config"), encoding="utf-8") as f:
        server = json.load(f)["mcpServers"]
    assert list(server) == ["pentest"] and server["pentest"]["args"][:2] == ["-I", replay_kind.MCP_SERVER]
    assert wert_nach(server["pentest"]["args"], "--protokoll") == u.beleg("A-1", 2) + ".aufrufe.jsonl"
    with open(u.beleg("A-1", 2) + ".init.json", encoding="utf-8") as f:
        assert json.load(f)["tools"] == ["mcp__pentest__werkzeug_a"]
    assert start["env"]["MCP_TOOL_TIMEOUT"] == "240000"
    assert 4 * 1024 * 1024 < os.path.getsize(u.beleg("A-1", 2) + ".stream.jsonl") <= 8 * 1024 * 1024
    assert replay_budget.Budget(u.dynamisch, "agent").stand() == {"replay": 0, "agent": ergebnis.tokens} and ergebnis.tokens > 0


def test_stub_mcp_env(replay_umgebung, monkeypatch):
    """Der Stub gibt dem MCP-Server nur eine Minimalbasis (`PATH=/usr/bin:/bin`) plus den `env`-Block der `mcp.json`, nie die geerbte Umgebung (strenger als die CLI,
    gewollt): Ohne Übernahme des Blocks sähen die Tests des Pentest-Runners die Umgebung des Servers nie (ein fehlendes `TMPDIR` oder `PATH` fiele erst mit der
    echten CLI auf), und mit geerbter Umgebung bestünde ein Block, dem die Einträge fehlen, trotzdem; ein Blockwert gewinnt über die Basis (wie bei der CLI).
    Das Backend schreibt den Block nur, wenn er nicht leer ist, und lässt `$` allein, `$$` und `%` unverändert durch (nur `${` erweitert die CLI)."""
    u = replay_umgebung
    monkeypatch.setenv("GEERBT_VOM_RUNNER", "ja")
    u.szenario(**SCHNELL)
    gesehen = os.path.join(u.basis, "server-env.json")
    block = {"TMPDIR": "/block/tmp", "BLOCK_ZAHL": "42", "ZEICHEN": "50% $HOME x$$y"}

    def lauf(n, mcp_env):
        sitzung = sitzung_bauen(mcp_befehl=[sys.executable, "-I", "-c", ENV_SERVER, gesehen], werkzeuge=[], mcp_env=mcp_env)
        assert sitzung_ausfuehren(u, sitzung, n=n).status == "ergebnis"
        with open(gesehen, encoding="utf-8") as f:
            env = json.load(f)
        with open(os.path.join(u.arbeit("A-1", n), "mcp.json"), encoding="utf-8") as f:
            return env, json.load(f)["mcpServers"]["pentest"]

    env, eintrag = lauf(1, block)
    assert eintrag["env"] == block
    assert env["PATH"] == "/usr/bin:/bin"                                    # Basis, nicht der PATH des Runners (mit dem Stub-Ordner)
    assert {k: env[k] for k in block} == block                               # der Block gewinnt, auch über das `TMPDIR` des Runners
    assert "GEERBT_VOM_RUNNER" not in env and "HOME" not in env              # nichts von der geerbten Umgebung

    env, eintrag = lauf(2, {"PATH": "/block/bin"})
    assert env["PATH"] == "/block/bin"                                       # auch `PATH` überschreibt die Basis

    for n, leer in ((3, {}), (4, None)):                                     # leerer und fehlender Block verhalten sich gleich
        env, eintrag = lauf(n, leer)
        assert "env" not in eintrag and env["PATH"] == "/usr/bin:/bin" and "TMPDIR" not in env


@pytest.mark.parametrize("mcp_env", [
    pytest.param({"ZAHL": 42}, id="zahl-als-wert"),
    pytest.param({1: "a"}, id="zahl-als-name"),
    pytest.param({"PFAD": "/x/${HOME}/y"}, id="ausdruck-mit-klammer"),
    pytest.param({"PFAD": "${NICHT_GESETZT:-/tmp}"}, id="ausdruck-mit-vorgabe"),
])
def test_mcp_env_ungueltig_kein_start(replay_umgebung, mcp_env):
    """Ein Nicht-String-Wert lässt die CLI den ganzen MCP-Server still verwerfen (`mcp_servers: []`, Exit 0; die Init-Prüfung merkte es erst nach dem Senden der Nachricht,
    als Verstoß der Isolation), und `${…}` erweitert sie aus ihrer eigenen Umgebung (ein anderer Wert als im Block, auch aus dem Host). Das Backend lehnt beides vor dem
    Start ab: Fehler des Laufs, kein Kind, keine Konfiguration."""
    u = replay_umgebung
    u.szenario(**SCHNELL)

    ergebnis = sitzung_ausfuehren(u, sitzung_bauen(mcp_env=mcp_env))

    assert (ergebnis.status, ergebnis.verletzung) == ("fehler", "mcp_env")
    assert u.stub_ereignisse("start") == []
    assert not os.path.exists(os.path.join(u.arbeit("A-1", 1), "mcp.json"))


# ------------------------------------------------------------------------------------ Token-Budget

def test_token_budget_vorab_und_laufend(replay_umgebung, monkeypatch):
    """Ohne die Vorabschätzung startete ein Versuch bei leerem Budget und schickte Kundendaten an Anthropic; ohne Buchung während des Stroms liefe ein
    teurer Versuch bis zur Zeitgrenze; ein vollständiges Ergebnis (`result` ist da) bleibt gültig, auch wenn es das Budget an die Grenze bringt, sonst
    verwürfe der letzte Versuch vor dem Limit seine Messung."""
    u = replay_umgebung
    schaetzung = replay_eingabe.schaetzung_tokens(replay_bauen())

    monkeypatch.setenv("SECURITY_AUDIT_REPLAY_TOKEN_BUDGET", str(schaetzung - 1))           # vorab: reicht nicht
    ergebnis = versuch(u)
    assert ergebnis.status == "token-budget" and ergebnis.tokens == 0
    assert u.stub_ereignisse("start") == []                                                  # nie gestartet
    assert replay_budget.Budget(u.dynamisch, "replay").stand()["replay"] == 0

    grenze = schaetzung + 100                                                                # vorab reicht es, die erste Zeile sprengt es
    monkeypatch.setenv("SECURITY_AUDIT_REPLAY_TOKEN_BUDGET", str(grenze))
    u.szenario(**SCHNELL, schritte=[{"zeile": assistent_zeile(usage_=usage(grenze, 10))}, RUHE])
    ergebnis = versuch(u, frist_s=10)
    assert ergebnis.status == "token-budget" and ergebnis.tokens == grenze + 10
    assert replay_budget.Budget(u.dynamisch, "replay").stand()["replay"] == grenze + 10
    assert not lebt(start_pid(u))

    u.szenario(**SCHNELL, schritte=[{"zeile": ergebnis_zeile(usage_=usage(grenze, 0))}])    # `result` bringt es an die Grenze: das Ergebnis bleibt
    zweites_buch = replay_budget.Budget(os.path.join(u.basis, "buch2"), "replay")
    ergebnis = versuch(u, budget=zweites_buch, n=2)
    assert ergebnis.status == "ergebnis" and ergebnis.tokens == grenze and zweites_buch.rest() == 0


def test_budgetfehler_ist_laufabbruch(replay_umgebung):
    """Ein unbrauchbares Buch oder ein Dateifehler beim Buchen ist ein Fehler des Laufs (Status `fehler`, kein weiterer Versuch), kein `token-budget`
    („Budget erschöpft“ wäre eine falsche Auskunft) und keine Ausnahme, die den Runner ohne Endstatus beendet; das Kind läuft nicht weiter."""
    u = replay_umgebung
    with open(os.path.join(u.dynamisch, "tokens.json"), "w") as f:
        f.write("kaputt")
    ergebnis = versuch(u)
    assert (ergebnis.status, ergebnis.verletzung) == ("fehler", "budget")
    assert u.stub_ereignisse("start") == []

    class Defekt:
        def __init__(self, fehler):
            self.fehler = fehler

        def rest(self):
            return 10 ** 9

        def buchen(self, delta):
            raise self.fehler

    u.szenario(**SCHNELL, schritte=[{"zeile": assistent_zeile()}, RUHE])
    for n, fehler in enumerate((OSError("Platte voll"), replay_budget.BudgetFehler("tokens.json ist kein JSON")), 2):
        ergebnis = versuch(u, budget=Defekt(fehler), frist_s=10, n=n)
        assert (ergebnis.status, ergebnis.verletzung) == ("fehler", "budget")
        assert not lebt(u.stub_ereignisse("start")[-1]["pid"])


# ------------------------------------------------------------------------------------ stdin

def test_stdin_blockiert_nicht(replay_umgebung):
    """Liest das Kind seine Nachricht nicht (hier: nimmt 1000 Bytes und hängt), blockierte ein blockierender Schreiber, der den Pipe-Puffer (64 KiB)
    übersteigt, ohne Ende, sobald wieder etwas Platz ist: Frist und `abbrechen()` kämen nie dran (der Wecker des Tests bricht das nach 120 s ab)."""
    u = replay_umgebung
    u.szenario(nicht_lesen=1000)

    ergebnis = versuch(u, replay_bauen(nachricht="x" * 250_000), frist_s=2.0)

    assert ergebnis.status == "zeitgrenze"
    assert not lebt(start_pid(u))
