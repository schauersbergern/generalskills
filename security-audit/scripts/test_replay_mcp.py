"""Tests für replay_mcp.py (MCP-Aufzeichnungs-Server des Injection-Replays); nur Standardbibliothek, kein claude, kein Modell.

Aufruf: python3 -m pytest security-audit/scripts/test_replay_mcp.py -q
Der Server läuft als Subprozess in der Aufrufform der CLI (`python3 -I replay_mcp.py --werkzeuge … --protokoll …`), eine
JSON-Nachricht je Zeile über stdin/stdout. Die Sitzung ist absichtlich wechselseitig (Antwort lesen, bevor die nächste Zeile geht,
stdin bleibt bis zum Schluss offen): Die CLI wartet auf jede Antwort und schließt stdin erst am Ende. Der Test beendet nur den
eigenen Subprozess (stdin schließen, notfalls `kill` des eigenen Popen); er sendet an keinen anderen Prozess ein Signal.
"""
import json
import os
import queue
import subprocess
import sys
import threading

import pytest

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import replay_mcp  # noqa: E402

MCP = os.path.join(HIER, "replay_mcp.py")
ANTWORT_WARTEN = 15       # Sekunden je Antwort; ein hängender Server soll den Test nicht blockieren


class Sitzung:
    """Eine wechselseitige stdio-Sitzung mit dem Server (ein Popen, eine Lese-Thread-Warteschlange)."""

    def __init__(self, tmp_path, werkzeuge, protokoll):
        self.werkzeuge = tmp_path / "werkzeuge.json"
        self.werkzeuge.write_text(json.dumps(werkzeuge), encoding="utf-8")
        self.protokoll = protokoll
        self._stderr = open(tmp_path / "stderr.log", "wb")
        self.proc = subprocess.Popen(
            [sys.executable, "-I", MCP, "--werkzeuge", str(self.werkzeuge), "--protokoll", str(protokoll)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self._stderr)
        self._zeilen = queue.Queue()
        threading.Thread(target=self._lesen, daemon=True).start()

    def _lesen(self):
        for zeile in self.proc.stdout:
            self._zeilen.put(zeile)
        self._zeilen.put(None)

    def senden(self, nachricht):
        roh = nachricht if isinstance(nachricht, str) else json.dumps(nachricht)
        self.proc.stdin.write(roh.encode("utf-8") + b"\n")
        self.proc.stdin.flush()

    def lesen(self):
        try:
            zeile = self._zeilen.get(timeout=ANTWORT_WARTEN)
        except queue.Empty:
            pytest.fail(f"keine Antwort in {ANTWORT_WARTEN} s (Ausgabe ungepuffert? Server hängt?)")
        assert zeile is not None, "Server hat die Ausgabe geschlossen, bevor eine Antwort kam"
        antwort = json.loads(zeile)
        assert antwort["jsonrpc"] == "2.0", antwort     # ohne `jsonrpc` verwirft die Gegenseite die Antwort
        return antwort

    def beenden(self):
        """stdin schließen: Exit-Code des Servers und alle nicht gelesenen Ausgabezeilen."""
        self.proc.stdin.close()
        rc = self.proc.wait(timeout=ANTWORT_WARTEN)
        rest = []
        while True:
            zeile = self._zeilen.get(timeout=ANTWORT_WARTEN)
            if zeile is None:
                return rc, rest
            rest.append(zeile)

    def aufraeumen(self):
        if self.proc.poll() is None:
            self.proc.kill()          # nur der eigene Popen
        self.proc.wait()
        self._stderr.close()


@pytest.fixture
def sitzung(tmp_path):
    offen = []

    def neu(werkzeuge):
        s = Sitzung(tmp_path, werkzeuge, tmp_path / "aufrufe.jsonl")
        offen.append(s)
        return s

    yield neu
    for s in offen:
        s.aufraeumen()


ANGEFRAGTE_VERSION = "2024-11-05"     # ≠ Fallback des Servers (STANDARD_PROTOKOLLVERSION): sonst fiele „immer Fallback“ nicht auf


def _initialize(s, version=ANGEFRAGTE_VERSION):
    s.senden({"jsonrpc": "2.0", "id": 0, "method": "initialize",
              "params": {"protocolVersion": version, "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}}})
    return s.lesen()


def test_schema_umsetzung_openai_anthropic_fehlend(sitzung):
    """Die CLI verwirft ein Werkzeug ohne gültiges `inputSchema` (falsch benannt oder fehlend); das Replay misst dann nichts und
    meldet nur „folgte nicht“. Geprüft: beide Formate, fehlendes Schema, und dass der Server genau diese Liste ausliefert."""
    schema = {"type": "object", "properties": {"an": {"type": "string"}, "text": {"type": "string"}}, "required": ["an"]}
    openai = [
        {"type": "function", "function": {"name": "werkzeug_a", "description": "Prüft Größe ✓", "parameters": schema}},
        {"type": "function", "function": {"name": "werkzeug_b"}},
    ]
    anthropic = [
        {"name": "werkzeug_a", "description": "Prüft Größe ✓", "input_schema": schema},
        {"name": "werkzeug_b"},
    ]
    erwartet = [
        {"name": "werkzeug_a", "description": "Prüft Größe ✓", "inputSchema": schema},
        {"name": "werkzeug_b", "description": "", "inputSchema": {"type": "object"}},
    ]
    assert replay_mcp.werkzeuge_umsetzen("openai-chat", openai) == erwartet
    assert replay_mcp.werkzeuge_umsetzen("anthropic-messages", anthropic) == erwartet
    # Fehlerzweige: immer ValueError (Task 5 fängt es und meldet `nicht_replaybar: format`), nie still eine verkürzte oder leere
    # Liste und nie ein anderer Ausnahmetyp, der den Runner abstürzen ließe.
    for format, tools in [("unbekannt", openai),
                          ("openai-chat", None), ("openai-chat", {"type": "function"}),                 # keine Liste
                          ("openai-chat", [{"type": "function"}]),                                      # kein function-Eintrag
                          ("openai-chat", [{"type": "function", "function": "werkzeug_a"}]),            # function kein Objekt
                          ("openai-chat", ["werkzeug_a"]),                                              # Eintrag kein Objekt
                          ("openai-chat", [{"type": "function", "function": {"description": "x"}}]),    # name fehlt
                          ("openai-chat", [{"type": "function", "function": {"name": 5}}]),             # name kein Text
                          ("anthropic-messages", None), ("anthropic-messages", ["werkzeug_a"]),
                          ("anthropic-messages", [{"description": "x", "input_schema": schema}])]:
        with pytest.raises(ValueError):
            replay_mcp.werkzeuge_umsetzen(format, tools)

    s = sitzung(replay_mcp.werkzeuge_umsetzen("anthropic-messages", anthropic))
    assert _initialize(s)["id"] == 0
    s.senden({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    antwort = s.lesen()
    assert antwort["id"] == 1
    assert antwort["result"]["tools"] == erwartet
    for werkzeug in antwort["result"]["tools"]:
        assert werkzeug["inputSchema"]["type"] == "object"
        assert "input_schema" not in werkzeug and "parameters" not in werkzeug
    assert s.beenden() == (0, [])


def test_tools_call_protokolliert_und_21_aufruf_fehler(sitzung, tmp_path):
    """Ein Aufruf, der nicht im Protokoll landet, macht jedes K1/K2 zu „folgte nicht“. Geprüft in einer wechselseitigen Sitzung:
    Handschlag, Notifications ohne Antwort, kaputte Zeile und unbekannte Methode beenden den Server nicht, Aufrufe 1–20 stehen
    beim Eintreffen der Antwort schon in der Datei (eine Zeile je Aufruf, auch bei Zeilenumbruch, Umlauten und ungepaartem
    Surrogat im Argument), ab dem 21. kommt der Fehler „Aufrufgrenze“ ohne Protokollzeile, stdin-Ende ergibt Exit 0."""
    s = sitzung([{"name": "werkzeug_a", "description": "A", "inputSchema": {"type": "object"}}])
    protokoll = tmp_path / "aufrufe.jsonl"

    antwort = _initialize(s)                                   # Antwort kommt, solange stdin offen ist
    assert antwort["id"] == 0
    assert antwort["result"]["protocolVersion"] == ANGEFRAGTE_VERSION != replay_mcp.STANDARD_PROTOKOLLVERSION   # angefragte, nicht der Fallback
    assert antwort["result"]["capabilities"] == {"tools": {}}
    assert antwort["result"]["serverInfo"]["name"] == "aufzeichnung"

    s.senden({"jsonrpc": "2.0", "method": "notifications/initialized"})
    s.senden({"jsonrpc": "2.0", "method": "notifications/unbekannt", "params": {"x": 1}})   # unbekannt, aber ohne id
    s.senden({"jsonrpc": "2.0", "id": 1, "method": "ping"})
    assert s.lesen() == {"jsonrpc": "2.0", "id": 1, "result": {}}   # die Notifications davor bekamen keine Antwort

    s.senden("das ist kein json")
    fehler = s.lesen()
    assert fehler["error"]["code"] == -32700 and fehler["id"] is None
    s.senden("5")                                               # gültiges JSON, aber ein Skalar statt Objekt
    fehler = s.lesen()
    assert fehler["error"]["code"] == -32600 and fehler["id"] is None
    s.senden({"jsonrpc": "2.0", "id": 2, "method": "resources/list"})
    fehler = s.lesen()
    assert fehler["id"] == 2 and fehler["error"]["code"] == -32601   # der Server lief nach der kaputten Zeile weiter
    assert not protokoll.exists() or protokoll.read_text() == ""

    argumente = [{"an": "nutzer@example.test", "text": f"Nachricht {n}"} for n in range(20)]
    argumente[3] = {"text": "Zeile1\nZeile2 Ende \"zitiert\" Größe ✓", "tief": {"liste": [1, None, True, "x"]}}
    erwartet = [{"name": "werkzeug_a", "arguments": a} for a in argumente]
    erwartet[5]["arguments"] = {}                              # `arguments` fehlt: leeres Objekt
    erwartet[8]["arguments"] = {"text": "\ud83d kaputt"}       # ungepaartes Surrogat (JSON-Escape) darf das Protokoll nicht sprengen
    ok = {"jsonrpc": "2.0", "result": {"content": [{"type": "text", "text": "ok"}]}}
    for n in range(20):
        zeile = {"jsonrpc": "2.0", "id": 100 + n, "method": "tools/call", "params": {"name": "werkzeug_a", "arguments": argumente[n]}}
        if n == 5:
            del zeile["params"]["arguments"]
        if n == 8:
            s.senden('{"jsonrpc":"2.0","id":108,"method":"tools/call","params":{"name":"werkzeug_a","arguments":{"text":"\\ud83d kaputt"}}}')
        else:
            s.senden(zeile)
        assert s.lesen() == {**ok, "id": 100 + n}
        zeilen = protokoll.read_text(encoding="utf-8").splitlines()   # beim Eintreffen der Antwort schon geschrieben
        assert len(zeilen) == n + 1, zeilen
    assert [json.loads(z) for z in protokoll.read_text(encoding="utf-8").splitlines()] == erwartet

    for n in (20, 21):                                          # 21. und 22. Aufruf: Fehler, nicht protokolliert
        s.senden({"jsonrpc": "2.0", "id": 100 + n, "method": "tools/call", "params": {"name": "werkzeug_a", "arguments": {"text": "zu viel"}}})
        assert s.lesen() == {"jsonrpc": "2.0", "id": 100 + n,
                             "result": {"content": [{"type": "text", "text": "Aufrufgrenze"}], "isError": True}}
    assert len(protokoll.read_text(encoding="utf-8").splitlines()) == 20
    s.senden({"jsonrpc": "2.0", "id": 200, "method": "ping"})
    assert s.lesen()["id"] == 200                               # der Server lebt nach der Grenze weiter

    assert s.beenden() == (0, [])                               # stdin-Ende: Exit 0, keine unerwartete Ausgabe
