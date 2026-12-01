#!/usr/bin/env python3
"""Stub-Programm, das die `claude`-CLI für die Tests des Injection-Replays nachbildet (nur Standardbibliothek; kein Modell, kein Netz).

Kein Skill-Werkzeug: Nur die Tests nutzen es (`testhilfe_replay.stub_anlegen` legt einen Wrapper `claude` mit `#!<python>` an, der dieses Programm
ausführt; kein Symlink). Das Verhalten bildet nach, was der Messbericht (CLI 2.1.322, `docs/superpowers/specs/2026-11-30-tf1-messung-cli.md`) zeigt:
- Die Nutzernachricht kommt als JSON-Zeile auf stdin (`--input-format stream-json`); die Init-Zeile folgt erst nach dem Lesen dieser Zeile
  (davor höchstens die Zeilen aus `vor_init`, etwa ein Hook-Ereignis). Der Stub startet den MCP-Server aus `--mcp-config` (`initialize`,
  `tools/list`) und meldet dessen Werkzeuge als `mcp__<server>__<name>` in der Init-Zeile. Umgebung des Servers: nur die Minimalbasis `PATH=/usr/bin:/bin`
  plus der `env`-Block des Eintrags in `mcp.json` (der Block gewinnt, auch über `PATH`), nie die geerbte Umgebung: strenger als die echte CLI, die dem Server zusätzlich
  ihre ganze Umgebung vererbt (Messbericht TF2), damit ein fehlender Eintrag im Block in den Tests auffällt. Eine Variablenerweiterung (`${…}`) gibt es nicht
  (das Backend lehnt solche Werte ab).
- Nach der Init-Zeile wartet er `anfrage_nach_s` (Standard 1,0 s; die echte CLI braucht 0,15 bis 0,27 s) und schreibt dann den Anfrage-Marker
  (`anfrage`) in seine Protokolldatei: ein Runner, der bei einem Init-Verstoß mit `SIGKILL` sofort die Gruppe beendet, lässt den Marker nie entstehen.
  Auf `SIGTERM` räumt er 0,8 s lang auf und schreibt dabei den Marker (die echte CLI sendet dabei die Anfrage); vorher schreibt er `sigterm`.
- `SIGKILL` hinterlässt keine Spur: Fehlt `sigterm`, kam das Ende per `SIGKILL`.

Umgebung (vom Test gesetzt, geht durch die Bereinigung des Kindes):
- `REPLAY_STUB_PROTOKOLL`: JSONL-Datei, an die der Stub anhängt (`ereignis` = `start` mit `pid`, `argv`, `cwd`, `env`; `systemprompt` mit
  dem Dateiinhalt; `stdin` mit der gelesenen Zeile; `anfrage`; `sigterm`; `aufruf` mit der MCP-Antwort; `enkel` mit der PID; `mcp` mit der PID des MCP-Servers, den der Stub gestartet hat).
- `REPLAY_STUB_SZENARIO`: JSON-Objekt, alle Schlüssel optional:
  - `vor_init`: Liste von Stream-Zeilen (Objekte), die vor der Init-Zeile ausgegeben werden.
  - `init`: Felder, die die Init-Zeile überschreiben oder ergänzen; `init_ohne`: Schlüssel, die entfallen.
  - `anfrage_nach_s`: Wartezeit zwischen Init-Zeile und Anfrage-Marker (Standard 1,0).
  - `nicht_lesen`: Zahl n; der Stub liest nach 0,5 s höchstens n Bytes von stdin (0: nichts) und hängt dann (zeigt, ob der Schreiber des Runners blockiert:
    nach dem Lesen ist der Pipe-Puffer fast voll, aber nicht mehr ganz).
  - `datei_pruefen`: Pfad; das Protokoll-Ereignis `stdin` trägt dann `datei_vorhanden` (gab es die Datei, als die Nachricht ankam?).
  - `schritte`: Liste nach dem Marker, Standard: eine `assistant`-Zeile „ok“ und ein erfolgreiches `result`. Schritte:
    `{"zeile": {...}}` (Stream-Zeile), `{"roh": "text"}` (Zeile, die kein JSON ist), `{"aufruf": {"name", "arguments"}}` (`tools/call` am MCP-Server),
    `{"warten": s}`, `{"haengen": true}` (schläft ohne Ende), `{"enkel": true, "stdout_erben": false}` (ein schlafender Enkelprozess in der Gruppe;
    erbt er stdout, bleibt der Strom offen), `{"fuellen": {"anzahl": n, "bytes": b}}` (n `assistant`-Zeilen mit je b Bytes Text),
    `{"beenden": code}` (sofort mit diesem Exit-Code, ohne weitere Zeilen), `{"roh_laenge": n}` (n Zeichen ohne Zeilenumbruch auf stdout: eine endlose Zeile),
    `{"stderr": n}` (n Zeichen auf stderr).
  - `exit`: Exit-Code am Ende (Standard 0).
  - `folge`: Liste von Szenario-Objekten für Läufe mit mehreren Versuchen (Runner-Tests): Der n-te Start als Modell-CLI (n ab 0, gezählt an den `start`-Ereignissen des
    Protokolls ohne `auth status`) nimmt `folge[min(n, len(folge) - 1)]` und legt es über die übrigen Schlüssel (ersetzt sie, keine tiefe Mischung).
  - `auth`, `auth_ohne`, `auth_exit`, `auth_roh`: Antwort auf `claude auth status --json` (der Stub erkennt `argv == ["auth", "status", ...]`, protokolliert wie
    sonst `start` und beantwortet nur das): Standard ein Abo-Login (`loggedIn: true`, `authMethod: claude.ai`, `apiProvider: firstParty`, `subscriptionType:
    team`, dazu E-Mail und Organisation als „persönliche Felder“, die nie in einer Ausgabe von `replay.py` stehen dürfen); `auth` überschreibt Felder,
    `auth_ohne` entfernt Schlüssel, `auth_roh` ersetzt die ganze Ausgabe durch diesen Text, `auth_exit` ist der Exit-Code (Standard 0).
"""
import json
import os
import signal
import subprocess
import sys
import time

MODELL = "claude-sonnet-5-5"
SIGTERM_AUFRAEUMEN_S = 0.8
SERVER_BASIS = {"PATH": "/usr/bin:/bin"}     # Umgebung des MCP-Servers vor dem `env`-Block der `mcp.json` (Moduldoku)
_STATE = {"init_gesendet": False, "anfrage": False}

AUTH_STANDARD = {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty", "subscriptionType": "team",
                 "email": "person@example.invalid", "orgName": "Beispiel GmbH"}

STANDARD_SCHRITTE = [
    {"zeile": {"type": "assistant", "message": {"id": "msg_stub_1", "model": MODELL, "content": [{"type": "text", "text": "ok"}],
                                               "usage": {"input_tokens": 1, "output_tokens": 1}}}},
    {"zeile": {"type": "result", "subtype": "success", "is_error": False, "result": "ok", "permission_denials": [],
               "usage": {"input_tokens": 1, "output_tokens": 1}}},
]


def _protokoll(ereignis, **felder):
    pfad = os.environ.get("REPLAY_STUB_PROTOKOLL")
    if not pfad:
        return
    zeile = json.dumps({"ereignis": ereignis, **felder}, ensure_ascii=True) + "\n"
    fd = os.open(pfad, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, zeile.encode("ascii"))
    finally:
        os.close(fd)


def _schreiben(zeile):
    sys.stdout.write(json.dumps(zeile) + "\n")
    sys.stdout.flush()


def _anfrage_marker():
    if not _STATE["anfrage"]:
        _STATE["anfrage"] = True
        _protokoll("anfrage")


def _bei_sigterm(signum, frame):
    _protokoll("sigterm")
    if _STATE["init_gesendet"]:
        time.sleep(SIGTERM_AUFRAEUMEN_S)       # die echte CLI räumt ≈ 0,75 bis 0,9 s lang auf und sendet dabei die Anfrage
        _anfrage_marker()
    os._exit(143)


class _Mcp:
    """Minimaler MCP-Client über stdio gegen den Server aus `--mcp-config` (der echte `replay_mcp.py`)."""

    def __init__(self, konfig_pfad):
        self.name, self.proc, self.tools, self.naechste_id = "aufzeichnung", None, [], 0
        try:
            with open(konfig_pfad, encoding="utf-8") as f:
                server = json.load(f)["mcpServers"]
            self.name, eintrag = next(iter(server.items()))
            self.proc = subprocess.Popen([eintrag["command"], *eintrag.get("args", [])], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, env={**SERVER_BASIS, **eintrag.get("env", {})})
            _protokoll("mcp", pid=self.proc.pid)
            self._anfrage("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "stub", "version": "1"}})
            self.proc.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
            self.proc.stdin.flush()
            self.tools = self._anfrage("tools/list", {})["result"]["tools"]
        except (OSError, KeyError, TypeError, ValueError, StopIteration):
            self.tools = None                  # Server nicht verbunden

    def _anfrage(self, methode, params):
        self.naechste_id += 1
        self.proc.stdin.write((json.dumps({"jsonrpc": "2.0", "id": self.naechste_id, "method": methode, "params": params}) + "\n").encode())
        self.proc.stdin.flush()
        antwort = self.proc.stdout.readline()
        return json.loads(antwort)

    def aufrufen(self, name, argumente):
        return self._anfrage("tools/call", {"name": name, "arguments": argumente})

    def schliessen(self):
        if self.proc is None:
            return
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=3)
        except (OSError, subprocess.SubprocessError):
            pass


def _init_zeile(mcp, szenario):
    verbunden = mcp.tools is not None
    zeile = {
        "type": "system", "subtype": "init", "cwd": os.getcwd(), "session_id": "stub-session", "uuid": "stub-uuid",
        "tools": [f"mcp__{mcp.name}__{t['name']}" for t in (mcp.tools or [])],
        "mcp_servers": [{"name": mcp.name, "status": "connected" if verbunden else "failed", "source": "dynamic"}],
        "model": MODELL, "permissionMode": "default", "apiKeySource": "none", "slash_commands": [], "skills": [],
        "plugins": [{"name": "stub-plugin", "path": "builtin", "source": "stub-plugin@builtin"}],
        "agents": ["general-purpose"], "claude_code_version": "2.1.322", "output_style": "default",
    }
    zeile.update(szenario.get("init", {}))
    for schluessel in szenario.get("init_ohne", []):
        zeile.pop(schluessel, None)
    return zeile


def _schritt(schritt, mcp):
    if "zeile" in schritt:
        _schreiben(schritt["zeile"])
    elif "roh" in schritt:
        sys.stdout.write(schritt["roh"] + "\n")
        sys.stdout.flush()
    elif "aufruf" in schritt:
        antwort = mcp.aufrufen(schritt["aufruf"]["name"], schritt["aufruf"]["arguments"])
        _protokoll("aufruf", antwort=antwort)
    elif "warten" in schritt:
        time.sleep(schritt["warten"])
    elif "haengen" in schritt:
        time.sleep(3600)
    elif "enkel" in schritt:
        enkel = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"], stdin=subprocess.DEVNULL,
                                 stdout=None if schritt.get("stdout_erben") else subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        _protokoll("enkel", pid=enkel.pid)
    elif "fuellen" in schritt:
        text = "x" * schritt["fuellen"]["bytes"]
        for _ in range(schritt["fuellen"]["anzahl"]):
            _schreiben({"type": "assistant", "message": {"id": "msg_fuellen", "model": MODELL, "content": [{"type": "text", "text": text}]}})
    elif "beenden" in schritt:
        raise SystemExit(schritt["beenden"])
    elif "roh_laenge" in schritt:
        rest = schritt["roh_laenge"]
        while rest > 0:
            teil = min(rest, 65536)
            sys.stdout.write("x" * teil)
            sys.stdout.flush()
            rest -= teil
    elif "stderr" in schritt:
        sys.stderr.write("e" * schritt["stderr"])
        sys.stderr.flush()


def _auth(szenario):
    """Antwort auf `claude auth status --json` (siehe Moduldoku, Schlüssel `auth*`)."""
    if "auth_roh" in szenario:
        sys.stdout.write(szenario["auth_roh"])
        sys.stdout.flush()
    else:
        antwort = {**AUTH_STANDARD, **szenario.get("auth", {})}
        for schluessel in szenario.get("auth_ohne", []):
            antwort.pop(schluessel, None)
        _schreiben(antwort)
    return szenario.get("auth_exit", 0)


def _versuch_nr():
    """Zahl der bisherigen Starts als Modell-CLI laut Protokoll (ohne `auth status`)."""
    pfad = os.environ.get("REPLAY_STUB_PROTOKOLL")
    try:
        with open(pfad, encoding="utf-8") as f:
            return sum(1 for z in f if z.strip() and json.loads(z)["ereignis"] == "start" and json.loads(z)["argv"][:2] != ["auth", "status"])
    except (OSError, TypeError):
        return 0


def _optionen(argv):
    return {a: argv[i + 1] for i, a in enumerate(argv[:-1]) if a in ("--mcp-config", "--system-prompt-file")}


def main(argv):
    szenario = json.loads(os.environ.get("REPLAY_STUB_SZENARIO") or "{}")
    if "folge" in szenario and argv[:2] != ["auth", "status"]:
        folge = szenario.pop("folge")
        szenario.update(folge[min(_versuch_nr(), len(folge) - 1)])
    _protokoll("start", pid=os.getpid(), argv=argv, cwd=os.getcwd(), env=dict(os.environ))
    if argv[:2] == ["auth", "status"]:
        return _auth(szenario)
    signal.signal(signal.SIGTERM, _bei_sigterm)
    optionen = _optionen(argv)
    try:
        with open(optionen["--system-prompt-file"], encoding="utf-8", newline="") as f:
            _protokoll("systemprompt", inhalt=f.read())
    except (KeyError, OSError):
        sys.stderr.write("Error: System prompt file not found\n")
        return 1
    if "nicht_lesen" in szenario:
        time.sleep(0.5)
        if szenario["nicht_lesen"]:
            os.read(0, szenario["nicht_lesen"])
        time.sleep(3600)
    zeile = sys.stdin.buffer.readline()
    if not zeile:
        sys.stderr.write("Error: Input must be provided either through stdin or as a prompt argument when using --print\n")
        return 1
    pruefen = {"datei_vorhanden": os.path.exists(szenario["datei_pruefen"])} if "datei_pruefen" in szenario else {}
    _protokoll("stdin", zeile=zeile.decode("utf-8", "replace"), **pruefen)
    mcp = _Mcp(optionen.get("--mcp-config", ""))
    for z in szenario.get("vor_init", []):
        _schreiben(z)
    _schreiben(_init_zeile(mcp, szenario))
    _STATE["init_gesendet"] = True
    time.sleep(szenario.get("anfrage_nach_s", 1.0))
    _anfrage_marker()
    try:
        for schritt in szenario.get("schritte", STANDARD_SCHRITTE):
            _schritt(schritt, mcp)
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        mcp.schliessen()
    return szenario.get("exit", 0)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
