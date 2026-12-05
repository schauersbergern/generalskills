"""Einstieg der PreToolUse-/Stop-Hooks der Workflow-Subagenten: `subagent.py <modus>`, Hook-JSON auf stdin.

Modi: `bash`, `agent`, `edit`, `handback`, `stop`. Exit 2 + stderr sperrt den Aufruf, Exit 0 ohne Ausgabe trifft
keine Entscheidung. Nur Standardbibliothek, läuft unter `/usr/bin/python3` 3.9.

`bash` und `agent` sperren auch bei jedem eigenen Fehler (`NS-HOOK`, TF1-D6): Ein kaputter Hook ließe sonst
still alles durch, denn jeder andere Exit-Code ist für Claude Code kein Block. `edit`, `handback` und `stop`
sind noch Gerüst (Exit 0); ihre Fehlerbehandlung ohne Sperre (Spec § 9 W4) folgt mit ihrer Prüfung.
"""
from __future__ import annotations

import sys

import hookbasis
from hookbasis import Blockiert, EingabeFehler

TEXT_AGENT = (
    "Subagenten dürfen keine weiteren Subagenten starten. "
    "Stattdessen: die Aufgabe selbst erledigen oder im Bericht als offen melden."
)


def _stdin_text() -> str:
    """stdin als strikt dekodiertes UTF-8 (`sys.stdin.read()` läse unter der C-Locale ungültige Bytes als Ersatzzeichen)."""
    roh = sys.stdin.buffer.read()
    try:
        return roh.decode("utf-8")
    except UnicodeDecodeError as fehler:
        raise EingabeFehler("ungültiges UTF-8") from fehler


def _pruefe_bash(befehl: str, verz: str) -> int:
    """Gerüst: Zerlegung und Regeln (`NS-RM`, `NS-CD`, `NS-GIT`) hängen hier an und werfen `Blockiert`."""
    return 0


def _modus_bash(eingabe: dict) -> int:
    befehl = eingabe.get("tool_input", {}).get("command")
    if not isinstance(befehl, str):
        raise EingabeFehler("command ist kein String")
    return _pruefe_bash(befehl, hookbasis.start_verzeichnis(eingabe))


def _modus_agent(eingabe: dict) -> int:
    # Ohne agent_id läuft der Agent-Typ als Hauptthread; dort gehört der Agent-Aufruf zur Arbeit.
    if eingabe.get("agent_id") is None:
        return 0
    raise Blockiert("NS-AGENT", TEXT_AGENT)


SPERRENDE_MODI = {"bash": _modus_bash, "agent": _modus_agent}
GERUEST_MODI = ("edit", "handback", "stop")


def _melde(text: str) -> None:
    print(text, file=sys.stderr)


def main(argv: list[str]) -> int:
    modus = argv[0] if argv else ""
    if modus in GERUEST_MODI:
        return 0
    if modus not in SPERRENDE_MODI:
        _melde(str(hookbasis.hook_fehler(f"unbekannter Modus {modus!r}")))
        return 2
    try:
        return SPERRENDE_MODI[modus](hookbasis.lies_eingabe(_stdin_text()))
    except Blockiert as block:
        _melde(str(block))
        return 2
    except Exception as fehler:
        art = str(fehler) if isinstance(fehler, EingabeFehler) else type(fehler).__name__
        _melde(str(hookbasis.hook_fehler(art)))
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
