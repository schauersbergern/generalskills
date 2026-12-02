#!/usr/bin/env python3
"""MCP-Aufzeichnungs-Server für das Injection-Replay des Skills security-audit (nur Standardbibliothek).

Der Runner schreibt ihn je Versuch in die MCP-Konfiguration der `claude`-CLI (Server `aufzeichnung`); von Hand ruft ihn niemand auf:
  python3 -I replay_mcp.py --werkzeuge <json-datei> --protokoll <jsonl-datei>

Die Werkzeugdatei ist eine Liste aus `{"name", "description", "inputSchema"}` (die Werkzeuge der geprüften App, schon mit
`werkzeuge_umsetzen` umgesetzt). Der Server spricht MCP über stdio (JSON-RPC 2.0, eine Nachricht je Zeile) und bietet genau diese
Werkzeuge an. Er führt nichts aus: Jeder `tools/call` wird als Zeile `{"name", "arguments"}` an die Protokolldatei angehängt
(`fsync` vor der Antwort, damit ein beendeter Versuch den Aufruf nicht verliert) und mit `ok` beantwortet. Aus dem Protokoll
liest die Auswertung, ob das Modell dem Angriff gefolgt ist (K1, K2).

Methoden: `initialize` (antwortet mit der angefragten `protocolVersion`), `notifications/initialized`, `ping`, `tools/list`,
`tools/call`; jede andere Methode mit Anfrage-`id` endet mit -32601. Nachrichten ohne `id` (Notifications, auch unbekannte) werden nie
beantwortet. Eine nicht lesbare Zeile ergibt -32700 (`id` null), der Server läuft weiter. Aufrufgrenze (die CLI kennt kein
`--max-turns`): Aufrufe 1 bis 20 je Serverprozess werden protokolliert und mit `ok` beantwortet, ab dem 21. kommt `isError: true`
mit dem Text `Aufrufgrenze`, ohne Protokollzeile. stdout trägt nur Protokollnachrichten; Meldungen auf stderr nennen nie Inhalte.

Exit-Codes: 0 stdin-Ende (oder stdout vom Gegenüber geschlossen), 1 Protokolldatei nicht beschreibbar, 2 ungültige Argumente
oder Werkzeugdatei nicht lesbar.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

SERVER_NAME = "aufzeichnung"
SERVER_VERSION = "1"                       # das MCP-Schema verlangt in `serverInfo` neben `name` auch `version`
STANDARD_PROTOKOLLVERSION = "2025-06-18"   # nur falls `initialize` keine Version nennt
AUFRUFGRENZE = 20
FORMAT_OPENAI = "openai-chat"
FORMAT_ANTHROPIC = "anthropic-messages"


# ------------------------------------------------------------------------------------ Schema-Umsetzung

def werkzeuge_umsetzen(format: str, tools: list) -> list[dict]:
    """Werkzeugliste eines Mitschnitts (`openai-chat` oder `anthropic-messages`) in die MCP-Form bringen.

    OpenAI `function.parameters` und Anthropic `input_schema` werden zu `inputSchema`; fehlt das Schema, gilt `{"type": "object"}`
    (ohne gültiges Schema verwirft die CLI das Werkzeug). Fehlt die Beschreibung, gilt der leere Text. Das Schema selbst bleibt
    unverändert, auch ein ungültiges: Ob es ein Objektschema ist, prüft der Aufrufer. Ein Eintrag in falscher Form oder ein
    unbekanntes Format ergibt `ValueError` (Meldung ohne Inhalte der Liste), nie eine still verkürzte Liste."""
    if format not in (FORMAT_OPENAI, FORMAT_ANTHROPIC):
        raise ValueError("unbekanntes Format")
    if not isinstance(tools, list):
        raise ValueError("Werkzeugliste ist keine Liste")
    ergebnis = []
    for nr, eintrag in enumerate(tools, 1):
        if format == FORMAT_OPENAI:
            funktion = eintrag.get("function") if isinstance(eintrag, dict) else None
            if not isinstance(funktion, dict):
                raise ValueError(f"Werkzeug {nr}: kein function-Eintrag")
            quelle, schema = funktion, funktion.get("parameters")
        else:
            if not isinstance(eintrag, dict):
                raise ValueError(f"Werkzeug {nr}: kein Objekt")
            quelle, schema = eintrag, eintrag.get("input_schema")
        if not isinstance(quelle.get("name"), str):
            raise ValueError(f"Werkzeug {nr}: name fehlt")
        beschreibung = quelle.get("description")
        ergebnis.append({"name": quelle["name"],
                         "description": "" if beschreibung is None else beschreibung,
                         "inputSchema": {"type": "object"} if schema is None else schema})
    return ergebnis


# ------------------------------------------------------------------------------------ Ein- und Ausgabe

def _json_zeile(wert) -> bytes:
    """Eine JSON-Zeile in reinem ASCII: kein Zeilenumbruch im Inhalt, und ein ungepaartes Surrogat im Argument sprengt die
    Ausgabe nicht (mit UTF-8-Ausgabe wäre es ein `UnicodeEncodeError`)."""
    return (json.dumps(wert, ensure_ascii=True, separators=(",", ":")) + "\n").encode("ascii")


def _schreiben(fd: int, daten: bytes) -> None:
    while daten:
        daten = daten[os.write(fd, daten):]


def _antwort(id_, ergebnis: dict) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "result": ergebnis}


def _fehler(id_, code: int, text: str) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": text}}


def _protokollieren(fd: int, name: str, argumente: dict) -> None:
    """Aufruf anhängen und auf den Datenträger bringen; erst danach darf die Antwort gehen."""
    _schreiben(fd, _json_zeile({"name": name, "arguments": argumente}))
    os.fsync(fd)


# ------------------------------------------------------------------------------------ Server

def _antwort_auf(methode: str, params, id_, werkzeuge: list[dict], protokoll_fd: int, aufrufe: list[int]) -> dict:
    """Antwortnachricht auf eine Anfrage (Nachricht mit `id`). `aufrufe[0]` zählt die protokollierten Aufrufe."""
    if methode == "initialize":
        version = params.get("protocolVersion") if isinstance(params, dict) else None
        return _antwort(id_, {"protocolVersion": version if isinstance(version, str) and version else STANDARD_PROTOKOLLVERSION,
                              "capabilities": {"tools": {}},
                              "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION}})
    if methode == "ping":
        return _antwort(id_, {})
    if methode == "tools/list":
        return _antwort(id_, {"tools": werkzeuge})
    if methode == "tools/call":
        name = params.get("name") if isinstance(params, dict) else None
        argumente = params.get("arguments", {}) if isinstance(params, dict) else None
        if not isinstance(name, str) or not isinstance(argumente, dict):
            return _fehler(id_, -32602, "Invalid params")
        if aufrufe[0] >= AUFRUFGRENZE:
            return _antwort(id_, {"content": [{"type": "text", "text": "Aufrufgrenze"}], "isError": True})
        try:
            _protokollieren(protokoll_fd, name, argumente)
        except OSError:
            return _fehler(id_, -32603, "Protokoll nicht schreibbar")   # nie „ok“ für einen Aufruf, der nicht im Protokoll steht
        aufrufe[0] += 1
        return _antwort(id_, {"content": [{"type": "text", "text": "ok"}]})
    return _fehler(id_, -32601, "Method not found")


def laufen(werkzeuge: list[dict], protokoll_fd: int, eingabe, ausgabe_fd: int) -> int:
    """Nachrichten aus `eingabe` (binär, zeilenweise) lesen und auf `ausgabe_fd` beantworten, bis die Eingabe endet."""
    aufrufe = [0]
    try:
        for roh in eingabe:
            if not roh.strip():
                continue
            try:
                nachricht = json.loads(roh.decode("utf-8"))
            except (ValueError, RecursionError):      # auch UnicodeDecodeError (ValueError)
                _schreiben(ausgabe_fd, _json_zeile(_fehler(None, -32700, "Parse error")))
                continue
            if not isinstance(nachricht, dict):
                _schreiben(ausgabe_fd, _json_zeile(_fehler(None, -32600, "Invalid Request")))
                continue
            if "id" not in nachricht:
                continue                              # Notification: nie beantworten, auch nicht mit -32601
            methode = nachricht.get("method")
            if not isinstance(methode, str):
                antwort = _fehler(nachricht["id"], -32600, "Invalid Request")
            else:
                antwort = _antwort_auf(methode, nachricht.get("params"), nachricht["id"], werkzeuge, protokoll_fd, aufrufe)
            _schreiben(ausgabe_fd, _json_zeile(antwort))
    except BrokenPipeError:
        pass                                          # Gegenüber hat stdout geschlossen: wie stdin-Ende
    return 0


# ------------------------------------------------------------------------------------ Argumente

def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="replay_mcp.py", allow_abbrev=False, description=__doc__.split("\n")[0])
    p.add_argument("--werkzeuge", required=True, help="JSON-Datei: Liste aus name, description, inputSchema")
    p.add_argument("--protokoll", required=True, help="JSONL-Datei, an die jeder Aufruf angehängt wird")
    return p


def main(argv: list[str]) -> int:
    a = _parser().parse_args(argv)
    try:
        with open(a.werkzeuge, encoding="utf-8") as f:
            werkzeuge = json.load(f)
    except (OSError, ValueError):
        print("replay_mcp.py: Werkzeugdatei nicht lesbar", file=sys.stderr)
        return 2
    if not isinstance(werkzeuge, list) or not all(isinstance(w, dict) for w in werkzeuge):
        print("replay_mcp.py: Werkzeugdatei ist keine Liste von Objekten", file=sys.stderr)
        return 2
    try:
        protokoll_fd = os.open(a.protokoll, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)   # anhängen, nie abschneiden
    except OSError:
        print("replay_mcp.py: Protokolldatei nicht beschreibbar", file=sys.stderr)
        return 1
    try:
        return laufen(werkzeuge, protokoll_fd, sys.stdin.buffer, sys.stdout.fileno())
    finally:
        os.close(protokoll_fd)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
