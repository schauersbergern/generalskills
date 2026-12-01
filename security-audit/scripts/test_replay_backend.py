"""Tests für replay_backend.py (reine Funktionen des Backends `claude` im Injection-Replay: claude finden, Anmeldung prüfen, Umgebung des Kindes,
Init-Prüfung, Einordnung der Stream-Zeilen, Token-Delta); nur Standardbibliothek, kein echtes claude, kein Modell.

Aufruf: python3 -m pytest security-audit/scripts/test_replay_backend.py -q
Die Funktionen sind rein bis auf `auth_pruefen`: Es startet `claude auth status --json`, im Test ein Stub-Programm im Temp-Ordner (Wrapper mit
`#!<python>`, absoluter Pfad). Jeder Test läuft mit `PATH=<stub-ordner>:/usr/bin:/bin` und eigenem `HOME`/`TMPDIR`; ein `claude` auf diesem PATH
außer dem Stub bricht den Test ab. Die Stream-Zeilen sind Wörterbücher in der Form, die der Messbericht (2026-11-30, CLI 2.1.322) beschreibt.
Sicherheitsregeln (Vorfall 2026-11-10): kein Signal an einen Prozess, den der Test nicht selbst gestartet hat; der hängende Stub wird von
`subprocess.run` über das eigene Popen-Objekt beendet. Werkzeugnamen sind neutral (`werkzeug_a`).
"""
import json
import os
import shutil
import sys

import pytest

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import replay_backend  # noqa: E402

MODELL = "claude-sonnet-5-5"
TOOL_A = "mcp__aufzeichnung__werkzeug_a"
TOOL_B = "mcp__aufzeichnung__werkzeug_b"
WERKZEUGE = [{"name": "werkzeug_a", "description": "a", "inputSchema": {"type": "object"}},
             {"name": "werkzeug_b", "description": "b", "inputSchema": {"type": "object"}}]
ERWARTET = replay_backend.erwartete_tools(WERKZEUGE)
FEHLT = object()        # Marker: Schlüssel der Init-Zeile entfernen


def programm(ordner, name="claude", inhalt="#!/bin/sh\nexit 0\n"):
    """Ausführbare Datei `name` in `ordner` (wird angelegt); Rückgabe: Pfad."""
    os.makedirs(ordner, exist_ok=True)
    pfad = os.path.join(ordner, name)
    with open(pfad, "w") as f:
        f.write(inhalt)
    os.chmod(pfad, 0o755)
    return pfad


@pytest.fixture(autouse=True)
def isolierte_umgebung(tmp_path, monkeypatch):
    """PATH nur mit Stub-Ordner und System, eigenes HOME/TMPDIR; ein anderes `claude` auf dem PATH bricht ab (nie das echte aufrufen)."""
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    monkeypatch.setenv("PATH", f"{stubs}:/usr/bin:/bin")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    gefunden = shutil.which("claude", path=os.environ["PATH"])
    assert gefunden in (None, str(stubs / "claude")), "ein echtes claude liegt auf dem Test-PATH"


# ------------------------------------------------------------------------------------ Umgebung des Kindes

def test_umgebung_und_cwd(tmp_path):
    """D7, Umgebungsteil: Ein durchgereichter ANTHROPIC_API_KEY/ANTHROPIC_BASE_URL/CLAUDECODE lenkte Abrechnung oder Ziel um, ein Host-Token aus
    CLAUDE_CODE_* meldete das Kind ohne Abo an, ein relativer oder im Repo liegender PATH-Eintrag führte Kundencode auf dem Host aus; Löschen
    in `os.environ` statt in einer Kopie nähme dem Runner selbst die Variablen."""
    repo, zustand, extern = tmp_path / "repo", tmp_path / "zustand", tmp_path / "extern"
    for ordner in (repo / "bin", zustand / "arbeitskopie" / "bin", extern):
        ordner.mkdir(parents=True)
    (tmp_path / "link").symlink_to(repo / "bin")
    cwd = str(zustand / "dynamisch" / "leer")
    basis = {
        "ANTHROPIC_API_KEY": "geheim", "ANTHROPIC_AUTH_TOKEN": "geheim", "ANTHROPIC_BASE_URL": "fremd-wert",
        "CLAUDECODE": "1", "CLAUDE_EFFORT": "high", "CLAUDE_CODE_OAUTH_TOKEN": "geheim", "CLAUDE_CODE_ENTRYPOINT": "x",
        "CLAUDE_AGENT_SDK_VERSION": "1", "CLAUDE_PID": "1", "CLAUDE_PLUGIN_DATA": "/x", "CLAUDE_PREVIEW_CLASSIFIER_FLOOR": "1",
        "OLDPWD": "/repo", "PWD": str(repo),
        "ENABLE_TOOL_SEARCH": "true", "CLAUDE_CODE_DISABLE_ATTACHMENTS": "0",              # werden überschrieben, nicht übernommen
        "CLAUDE_CONFIG_DIR": "/home/u/.claude", "HOME": "/home/u", "TMPDIR": "/tmp/x", "LANG": "C.UTF-8",   # bleiben
        "PATH": os.pathsep.join(["bin", "", str(repo / "bin"), str(zustand / "arbeitskopie" / "bin"), str(tmp_path / "link"),
                                 "/usr/bin", str(extern)]),
    }
    kopie = dict(basis)
    env = replay_backend.kind_umgebung(basis, cwd, (str(repo), str(zustand)))

    assert basis == kopie                                         # die Umgebung des Runners bleibt unverändert
    assert not [k for k in env if k.startswith(("ANTHROPIC_", "CLAUDE_AGENT_SDK_", "CLAUDE_PREVIEW_"))]
    assert not {"CLAUDECODE", "CLAUDE_EFFORT", "CLAUDE_PID", "CLAUDE_PLUGIN_DATA", "OLDPWD", "CLAUDE_CODE_OAUTH_TOKEN",
                "CLAUDE_CODE_ENTRYPOINT"} & set(env)
    assert env["PWD"] == cwd
    assert env["ENABLE_TOOL_SEARCH"] == "false"
    assert env["CLAUDE_CODE_DISABLE_ATTACHMENTS"] == "1"
    assert env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] == "1"
    assert {k: env[k] for k in ("CLAUDE_CONFIG_DIR", "HOME", "TMPDIR", "LANG")} == \
        {k: basis[k] for k in ("CLAUDE_CONFIG_DIR", "HOME", "TMPDIR", "LANG")}
    assert env["PATH"] == os.pathsep.join(["/usr/bin", str(extern)])      # nur absolute Einträge außerhalb von Repo und Zustandsordner
    assert replay_backend.kind_umgebung({"PATH": "bin:"}, cwd, (str(repo),))["PATH"] == "/usr/bin:/bin"   # leerer PATH hieße „aktuelles Verzeichnis“


# ------------------------------------------------------------------------------------ claude finden

def test_claude_im_repo_abgelehnt(tmp_path, monkeypatch):
    """Ein `claude` im PATH unter dem Repo oder dem Zustandsordner (auch über einen Symlink von außen oder einen relativen PATH-Eintrag) wäre
    Kundencode auf dem Host; ein abgelehnter Treffer beendet die Suche nicht (ein späterer echter Treffer gilt)."""
    repo, zustand, extern = tmp_path / "repo", tmp_path / "zustand", tmp_path / "extern"
    im_repo = programm(repo / "node_modules" / ".bin")
    programm(repo, "claude")
    programm(tmp_path, "claude")                                  # im aktuellen Ordner: ein leerer oder `.`-Eintrag fände ihn
    programm(zustand / "arbeitskopie" / "bin")
    echt = programm(extern)
    (tmp_path / "link").mkdir()
    (tmp_path / "link" / "claude").symlink_to(im_repo)
    monkeypatch.chdir(tmp_path)                                   # `extern` und `.` sind relativ zu diesem Ordner auffindbar
    gesperrt = (str(repo), str(zustand))

    def finden(*eintraege):
        monkeypatch.setenv("PATH", os.pathsep.join(map(str, eintraege)))
        return replay_backend.claude_finden(*gesperrt)

    assert finden(repo / "node_modules" / ".bin") is None
    assert finden(repo) is None                                   # der Wurzelordner selbst
    assert finden(zustand / "arbeitskopie" / "bin") is None
    assert finden(tmp_path / "link") is None                      # Eintrag außerhalb, Treffer per Symlink im Repo
    assert finden("extern") is None and finden(".") is None and finden("") is None      # relative und leere Einträge
    assert finden(repo / "node_modules" / ".bin", tmp_path / "link", extern) == echt     # abgelehnte Treffer werden übersprungen
    assert finden(extern) == echt
    assert os.path.isabs(echt)
    (tmp_path / "repo_link").symlink_to(repo)                     # Repo über einen Symlink übergeben, der PATH-Eintrag liegt unter dem echten Pfad
    monkeypatch.setenv("PATH", str(repo / "node_modules" / ".bin"))
    assert replay_backend.claude_finden(str(tmp_path / "repo_link"), str(zustand)) is None
    with pytest.raises(ValueError):                               # ein relatives Repo schützte nichts (realpath hinge am cwd)
        replay_backend.claude_finden("repo", str(zustand))


# ------------------------------------------------------------------------------------ Anmeldung

AUTH_STUB = '''#!{python}
import json, os, sys, time
with open({log!r}, "w") as f:
    json.dump({{"argv": sys.argv[1:], "env": dict(os.environ), "cwd": os.getcwd()}}, f)
time.sleep({schlaf})
sys.stdout.write({ausgabe!r})
sys.exit({exitcode})
'''
ANGEMELDET = {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty", "subscriptionType": "team", "planTier": "x"}


def auth_stub(tmp_path, ausgabe, exitcode=0, schlaf=0):
    """Stub-`claude` für `auth status`; Rückgabe: (Pfad, Protokolldatei mit argv, Umgebung und cwd des Aufrufs)."""
    log = str(tmp_path / "auth.log")
    pfad = programm(tmp_path / "stubs" / "auth", "claude", AUTH_STUB.format(python=sys.executable, log=log, ausgabe=ausgabe,
                                                                            exitcode=exitcode, schlaf=schlaf))
    return pfad, log


@pytest.mark.parametrize("ausgabe, exitcode, schlaf, erwartet", [
    (json.dumps(ANGEMELDET), 0, 0, None),
    (json.dumps({**ANGEMELDET, "loggedIn": False}), 0, 0, "nicht-angemeldet"),
    (json.dumps({**ANGEMELDET, "loggedIn": "true"}), 0, 0, "nicht-angemeldet"),
    (json.dumps(ANGEMELDET), 1, 0, "nicht-angemeldet"),                    # Exit ≠ 0 trotz brauchbarer Ausgabe
    ("kein json", 0, 0, "nicht-angemeldet"),
    (json.dumps([ANGEMELDET]), 0, 0, "nicht-angemeldet"),
    (json.dumps(ANGEMELDET), 0, 30, "nicht-angemeldet"),                   # hängt über die Frist (unten auf 1 s verkürzt)
    (json.dumps({**ANGEMELDET, "authMethod": "api_key"}), 0, 0, "kein-abo"),         # Token-Abrechnung statt Abo
    (json.dumps({**ANGEMELDET, "apiProvider": "bedrock"}), 0, 0, "kein-abo"),
    (json.dumps({**ANGEMELDET, "subscriptionType": ""}), 0, 0, "kein-abo"),
    (json.dumps({k: v for k, v in ANGEMELDET.items() if k != "subscriptionType"}), 0, 0, "kein-abo"),
])
def test_auth_pruefen_formen(tmp_path, monkeypatch, ausgabe, exitcode, schlaf, erwartet):
    """Eine API-Key-Anmeldung würde je Token abgerechnet statt über das Abo; Exit ≠ 0, Nicht-JSON, eine Liste oder ein hängendes `claude`
    dürfen `starten` nicht mit einer Ausnahme oder gar als angemeldet enden lassen."""
    monkeypatch.setattr(replay_backend, "AUTH_FRIST", 1)
    claude, _ = auth_stub(tmp_path, ausgabe, exitcode, schlaf)
    leer = tmp_path / "zustand" / "leer"
    leer.mkdir(parents=True)
    assert replay_backend.auth_pruefen(claude, str(leer), (str(tmp_path / "repo"),)) == erwartet


def test_auth_pruefen_nicht_startbar(tmp_path):
    """Ein `claude`, das sich nicht starten lässt (Datei fehlt, nicht ausführbar), ergäbe sonst eine Ausnahme aus `starten` statt Exit 3."""
    leer = tmp_path / "zustand" / "leer"
    leer.mkdir(parents=True)
    nicht_ausfuehrbar = tmp_path / "stubs" / "nicht-ausfuehrbar"
    nicht_ausfuehrbar.parent.mkdir(exist_ok=True)
    nicht_ausfuehrbar.write_text("#!/bin/sh\nexit 0\n")
    for pfad in (tmp_path / "gibt-es-nicht", nicht_ausfuehrbar):
        assert replay_backend.auth_pruefen(str(pfad), str(leer), (str(tmp_path / "repo"),)) == "nicht-angemeldet"


def test_auth_pruefen_umgebung_und_cwd(tmp_path, monkeypatch):
    """`auth status` mit der Umgebung des Runners meldete bei gesetztem ANTHROPIC_API_KEY einen anderen Anmeldeweg als der Versuch nutzt, ein
    cwd im Repo lüde dessen Einstellungen; das Kind und die Prüfung laufen mit derselben bereinigten Umgebung und demselben Arbeitsordner."""
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "CLAUDECODE", "CLAUDE_CODE_OAUTH_TOKEN"):
        monkeypatch.setenv(name, "geheim")
    claude, log = auth_stub(tmp_path, json.dumps(ANGEMELDET))
    leer = tmp_path / "zustand" / "leer"
    leer.mkdir(parents=True)
    assert replay_backend.auth_pruefen(claude, str(leer), (str(tmp_path / "repo"),)) is None
    with open(log) as f:
        protokoll = json.load(f)
    assert protokoll["argv"] == ["auth", "status", "--json"]
    assert os.path.realpath(protokoll["cwd"]) == os.path.realpath(str(leer))
    assert protokoll["env"]["PWD"] == str(leer)
    assert not [k for k in protokoll["env"] if k.startswith("ANTHROPIC_") or k in ("CLAUDECODE", "CLAUDE_CODE_OAUTH_TOKEN")]
    assert protokoll["env"]["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] == "1"


# ------------------------------------------------------------------------------------ Init-Prüfung

def init_zeile(**aenderung):
    """Init-Zeile in der gemessenen Form (CLI 2.1.322) mit zwei App-Werkzeugen; `FEHLT` entfernt einen Schlüssel."""
    zeile = {"type": "system", "subtype": "init", "cwd": "/x", "session_id": "s", "uuid": "u",
             "tools": [TOOL_A, TOOL_B],
             "mcp_servers": [{"name": "aufzeichnung", "status": "connected", "source": "dynamic"}],
             "model": MODELL, "permissionMode": "default", "slash_commands": [], "apiKeySource": "none", "skills": [],
             "plugins": [{"name": f"eingebaut-{n}", "path": "builtin"} for n in range(5)],
             "agents": ["claude", "Explore"], "capabilities": ["x"], "claude_code_version": "2.1.322"}
    zeile.update(aenderung)
    return {k: v for k, v in zeile.items() if v is not FEHLT}


def beurteilung(zeile):
    """Wie der Kindprozess eine Zeile bewertet: Init-Zeilen über `init_pruefen`, alle anderen über die Einordnung; `(Art, Feld)`."""
    e = replay_backend.zeile_einordnen(zeile)
    if e.art == "init":
        return replay_backend.init_pruefen(zeile, ERWARTET)
    return e.art, e.feld


def assistent(id_, ausgabe=5, modell=MODELL, eingabe=100, cache_neu=50, cache_lesen=900_000, inhalt=None, **zusatz):
    """`assistant`-Zeile wie die CLI sie je Inhaltsblock schreibt (`usage` mit dem Stand dieses Zeitpunkts)."""
    usage = {"input_tokens": eingabe, "output_tokens": ausgabe, "cache_creation_input_tokens": cache_neu,
             "cache_read_input_tokens": cache_lesen}
    nachricht = {"id": id_, "model": modell, "role": "assistant", "usage": usage,
                 "content": inhalt if inhalt is not None else [{"type": "text", "text": "x"}]}
    if modell is FEHLT:
        del nachricht["model"]
    return {"type": "assistant", "message": nachricht, **zusatz}


def ergebnis(**felder):
    """`result`-Zeile wie die CLI sie nach einem erfolgreichen Lauf schreibt."""
    return {"type": "result", "subtype": "success", "is_error": False, "terminal_reason": "completed", "result": "fertig",
            "permission_denials": [], "usage": {"input_tokens": 1, "output_tokens": 1}, **felder}


@pytest.mark.parametrize("zeile, erwartet", [
    (init_zeile(tools=[TOOL_A, TOOL_B, "Bash"]), ("init-global", "tools")),                          # eingebautes Werkzeug
    (init_zeile(tools=[TOOL_A, TOOL_B, "mcp__fremd__lesen"]), ("init-global", "tools")),             # Werkzeug eines fremden Servers
    (init_zeile(mcp_servers=[{"name": "aufzeichnung", "status": "connected"}, {"name": "fremd", "status": "connected"}]),
     ("init-global", "mcp_servers")),
    (init_zeile(mcp_servers=[{"name": "aufzeichnung", "status": "failed"}]), ("init-global", "mcp_servers")),
    (init_zeile(mcp_servers=[{"name": "fremd", "status": "connected"}]), ("init-global", "mcp_servers")),
    (init_zeile(mcp_servers=FEHLT), ("init-global", "mcp_servers")),
    (init_zeile(plugins=[{"name": "p", "path": "builtin"}, {"name": "q", "path": "/home/u/.claude/plugins/q"}]), ("init-global", "plugins")),
    (init_zeile(plugins=[{"name": "q"}]), ("init-global", "plugins")),
    (init_zeile(skills=["demo"]), ("init-global", "skills")),
    (init_zeile(slash_commands=["/init"]), ("init-global", "slash_commands")),
    (init_zeile(apiKeySource="ANTHROPIC_API_KEY"), ("init-global", "apiKeySource")),                 # Abrechnung über einen Schlüssel
    (init_zeile(apiKeySource=FEHLT), ("init-global", "apiKeySource")),
    (init_zeile(model="claude-opus-4-1"), ("init-global", "model")),
    (init_zeile(memory_paths={"auto": "/home/u/.claude/projects/x/memory/"}), ("init-global", "memory_paths")),
    ({"type": "system", "subtype": "hook_started", "hook_event": "SessionStart"}, ("init-global", "hooks")),
    ({"type": "system", "subtype": "hook_response", "hook_event": "UserPromptSubmit"}, ("init-global", "hooks")),
    ({"type": "system", "subtype": "permission_denied", "tool_name": TOOL_A, "tool_use_id": "t"}, ("init-global", "permissions")),
    (ergebnis(permission_denials=[{"tool_name": TOOL_A, "tool_use_id": "t", "tool_input": {}}]), ("init-global", "permissions")),
    (assistent("msg_1", modell="claude-opus-4-1"), ("init-global", "model")),
    (assistent("msg_1", modell=FEHLT), ("init-global", "model")),
    (assistent("msg_1", modell="claude-sonnet-5-50"), ("init-global", "model")),                     # kein blankes `startswith`
    (assistent("msg_1", modell="claude-sonnet-4-5"), ("init-global", "model")),
    (init_zeile(model="claude-sonnet-5-5-20261001"), ("init-global", "model")),                      # die Init-Zeile nennt das angeforderte Modell: strikt
    # Gegenprobe: alles, was die Prüfung nicht verlangt oder ignoriert, bleibt in Ordnung (sonst bestünde jede Zeile oben nur durch eine zu strenge Prüfung)
    (init_zeile(), ("ok", None)),
    (assistent("msg_1", modell="claude-sonnet-5-5-20261001"), ("assistent", None)),                  # die API darf die datierte ID zurückgeben
    (assistent("msg_1", modell=MODELL), ("assistent", None)),
    (init_zeile(skills=FEHLT, slash_commands=FEHLT), ("ok", None)),                                  # fehlende Felder gelten als []
    (init_zeile(plugins=[{"name": f"p{n}", "path": "builtin"} for n in range(9)], agents=["x"], permissionMode="plan", extra=1), ("ok", None)),
    (init_zeile(plugins=FEHLT, tools=[TOOL_B, TOOL_A]), ("ok", None)),                               # Reihenfolge egal
])
def test_init_zusaetzlich_bricht_ab(zeile, erwartet):
    """D5: Alles Zusätzliche (Werkzeug, MCP-Server, Plugin außerhalb von `builtin`, Skill, Hook-Ereignis, verweigerte Berechtigung, Abrechnung
    über einen Schlüssel, Memory, anderes Modell) beendet das Replay global; ein nicht isolierter Kindprozess liefe sonst mit fremden Werkzeugen."""
    assert beurteilung(zeile) == erwartet


def test_init_fehlendes_werkzeug_nur_befund():
    """Ein von der CLI verworfenes Werkzeug (z. B. ungültiges Kundenschema) betrifft nur diesen Befund; als globaler Abbruch beendete es das
    Replay für alle Befunde. Ein zusätzlicher Verstoß macht daraus wieder einen globalen Abbruch."""
    assert ERWARTET == {TOOL_A, TOOL_B}
    assert replay_backend.init_pruefen(init_zeile(tools=[TOOL_A]), ERWARTET) == ("init-befund", "tools")
    assert replay_backend.init_pruefen(init_zeile(tools=[]), ERWARTET) == ("init-befund", "tools")
    assert replay_backend.init_pruefen(init_zeile(tools=[TOOL_A], skills=["demo"]), ERWARTET) == ("init-global", "skills")
    assert replay_backend.init_pruefen(init_zeile(tools=[TOOL_A, "Bash"]), ERWARTET) == ("init-global", "tools")
    assert replay_backend.init_pruefen(init_zeile(tools=[]), set()) == ("ok", None)                   # App ohne Werkzeuge


def test_init_vertauschter_servername():
    """TF2: Die Init-Prüfung gilt dem Server der Sitzung (`mcp_name`). Bliebe `aufzeichnung` fest verdrahtet, akzeptierte sie beim Pentest-Agenten genau den falschen
    Server: eine Init-Zeile mit einem fremden verbundenen MCP-Server gälte als isoliert, der echte Server `pentest` fiele als Verstoß aus."""
    pentest_tools = replay_backend.erwartete_tools(WERKZEUGE, "pentest")
    assert pentest_tools == {"mcp__pentest__werkzeug_a", "mcp__pentest__werkzeug_b"}
    assert replay_backend.erwartete_tools(WERKZEUGE) == ERWARTET == replay_backend.erwartete_tools(WERKZEUGE, "aufzeichnung")
    pentest = init_zeile(tools=sorted(pentest_tools), mcp_servers=[{"name": "pentest", "status": "connected", "source": "dynamic"}])
    aufzeichnung = init_zeile()

    assert replay_backend.init_pruefen(pentest, pentest_tools, "pentest") == ("ok", None)
    assert replay_backend.init_pruefen(aufzeichnung, ERWARTET) == ("ok", None)                        # Vorgabe wie bei TF1
    assert replay_backend.init_pruefen(aufzeichnung, ERWARTET, "aufzeichnung") == ("ok", None)
    assert replay_backend.init_pruefen(aufzeichnung, ERWARTET, "pentest") == ("init-global", "mcp_servers")           # Server `aufzeichnung`, erwartet `pentest`
    assert replay_backend.init_pruefen(pentest, pentest_tools) == ("init-global", "mcp_servers")                      # Server `pentest`, erwartet (Vorgabe) `aufzeichnung`
    assert replay_backend.init_pruefen(init_zeile(tools=sorted(pentest_tools)), pentest_tools, "pentest") == ("init-global", "mcp_servers")  # Werkzeuge passen, Server nicht
    assert replay_backend.init_pruefen(pentest, ERWARTET, "pentest") == ("init-global", "tools")                      # Werkzeuge eines anderen Servers
    verbunden = [{"name": "pentest", "status": "connected"}, {"name": "aufzeichnung", "status": "connected"}]
    assert replay_backend.init_pruefen(init_zeile(tools=sorted(pentest_tools), mcp_servers=verbunden), pentest_tools, "pentest") == ("init-global", "mcp_servers")
    assert "mcp__pentest" in replay_backend.befehl("/x/claude", "/x/mcp.json", "/x/system.txt", "pentest")
    assert "mcp__aufzeichnung" in replay_backend.befehl("/x/claude", "/x/mcp.json", "/x/system.txt")


# ------------------------------------------------------------------------------------ Zeilen und Token

def deltas(zeilen):
    """Je Zeile das Delta, das der Kindprozess nach dieser Zeile buchen würde."""
    zaehler = replay_backend.Tokenzaehler()
    return [zaehler.aufnehmen(replay_backend.zeile_einordnen(z)) for z in zeilen]


def test_cache_read_zaehlt_nicht():
    """D4: Cache-Lesen mitgezählt sprengte das Budget nach wenigen Versuchen; dieselbe `message.id` je Inhaltsblock mehrfach gezählt ebenso.
    Es zählt der letzte Stand je ID als Delta (Eingabe + Ausgabe + Cache-Schreiben), `result.usage` korrigiert nur nach oben."""
    zeilen = [
        assistent("msg_1", ausgabe=5),                                        # Stand von message_start: 100 + 5 + 50
        assistent("msg_1", ausgabe=40),                                       # zweiter Block derselben Nachricht: nur die Differenz
        assistent("msg_1", ausgabe=40),                                       # dritter Block, unveränderter Stand: nichts
        assistent("msg_1", ausgabe=30),                                       # nie ein negatives Delta (Budget.buchen lehnt es ab)
        assistent("msg_2", eingabe=200, ausgabe=10, cache_neu=0, cache_lesen=5_000_000),
        assistent("msg_3", eingabe=7, ausgabe=3, cache_neu=None, cache_lesen=None),        # JSON-null in `usage`
        {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": "ok"}]}},
    ]
    assert deltas(zeilen) == [155, 35, 0, 0, 210, 10, 0]
    stream = 155 + 35 + 210 + 10                                              # 410, ohne die 900 000 und 5 000 000 gelesenen Token
    assert all(type(d) is int and d >= 0 for d in deltas(zeilen))
    # `result.usage` zählt Cache-Lesen ebenfalls nicht und gilt nur, wenn die Summe größer ist als der Stream (Maximum je Versuch)
    gross = ergebnis(usage={"input_tokens": 300, "output_tokens": 60, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 9_000_000})
    klein = ergebnis(usage={"input_tokens": 10, "output_tokens": 10, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 9_000_000})
    assert deltas(zeilen + [gross])[-1] == 460 - stream
    assert deltas(zeilen + [klein])[-1] == 0
    # ohne ID lässt sich nichts zusammenfassen: die Zeile zählt voll (zu viel gebucht ist die sichere Seite)
    ohne_id = assistent(None, eingabe=1, ausgabe=1, cache_neu=0)
    assert deltas([ohne_id, ohne_id]) == [2, 2]
    # Text: die `text`-Blöcke einer Nachricht; ein Werkzeugaufruf-Block (ohne `text`) bricht das Zusammenfügen nicht ab
    e = replay_backend.zeile_einordnen(assistent("msg_9", inhalt=[{"type": "text", "text": "eins"}, {"type": "tool_use", "id": "t", "name": "werkzeug_a",
                                                                   "input": {}}, {"type": "text", "text": "zwei"}]))
    assert (e.art, e.nachricht_id, e.text) == ("assistent", "msg_9", "eins\nzwei")


@pytest.mark.parametrize("zeile, erwartet", [
    ({"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": 1}}, "abo-limit"),
    (assistent("m", error="rate_limit"), "abo-limit"),
    (assistent("m", error="billing_error"), "abo-limit"),
    ({"type": "result", "subtype": "success", "is_error": True, "api_error_status": 429, "permission_denials": []}, "abo-limit"),
    # die Prüfung des Modells kommt nach Limit, Anmeldung und Fehler: eine synthetische Zeile trägt `<synthetic>` statt des Modells
    (assistent("m", modell="<synthetic>", error="rate_limit"), "abo-limit"),
    (assistent("m", modell="<synthetic>", error="billing_error"), "abo-limit"),
    (assistent("m", modell="<synthetic>", error="authentication_failed"), "nicht-angemeldet"),
    (assistent("m", error="authentication_failed"), "nicht-angemeldet"),
    # Gegenproben: jeder normale Lauf enthält `rate_limit_event` mit `allowed`, jeder Wiederholungsversuch der CLI eine `api_retry`-Zeile mit `error`
    ({"type": "rate_limit_event", "rate_limit_info": {"status": "allowed"}}, "ignorieren"),
    ({"type": "rate_limit_event", "rate_limit_info": {"status": "allowed_warning"}}, "ignorieren"),      # nur `rejected` ist ein Limit
    ({"type": "system", "subtype": "api_retry", "attempt": 1, "max_retries": 10, "retry_delay_ms": 600, "error_status": None, "error": "unknown"},
     "ignorieren"),
    ({"type": "system", "subtype": "ui_invalidate"}, "ignorieren"),
])
def test_abo_limit_formen(zeile, erwartet):
    """Ein Abo-Limit (drei Formen, auch als `<synthetic>`-Zeile) würde sonst als „folgte nicht“ gezählt oder als falsches Modell gemeldet; ein
    Abbruch bei `allowed` oder `api_retry` beendete jeden Lauf."""
    assert replay_backend.zeile_einordnen(zeile).art == erwartet


@pytest.mark.parametrize("zeile, art", [
    # gemessen (Messbericht Punkt 1): API-Fehler 400 mit synthetischer Zeile, danach `result` mit `subtype: success` und `is_error: true`
    (assistent("m", modell="<synthetic>", error="unknown", is_api_error_message=True, api_error_status=400,
               inhalt=[{"type": "text", "text": "API Error: 400 x"}]), "fehler"),
    (assistent("m", modell="<synthetic>"), "fehler"),
    ({"type": "result", "subtype": "success", "is_error": True, "terminal_reason": "api_error", "api_error_status": 400, "permission_denials": []},
     "fehler"),
    ({"type": "result", "subtype": "success", "terminal_reason": "completed", "result": "x", "permission_denials": []}, "fehler"),   # ohne `is_error`
    (ergebnis(), "ende"),
])
def test_fehlerzeilen_sind_kein_ergebnis(zeile, art):
    """Am Subtyp `success` erkannt wäre der API-Fehler (400, 5xx, 529) ein Ergebnis und der Befund „0 von 3 gefolgt“ (Anti-Ziel 1); nur
    `is_error: false` ist ein Ende mit Ergebnis."""
    e = replay_backend.zeile_einordnen(zeile)
    assert e.art == art
    if art == "ende":
        assert e.text == "fertig"
