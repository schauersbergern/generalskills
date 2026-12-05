"""Einstieg der PreToolUse-/Stop-Hooks der Workflow-Subagenten: `subagent.py <modus>`, Hook-JSON auf stdin.

Modi: `bash`, `agent`, `edit`, `handback`, `stop`. Exit 2 + stderr sperrt den Aufruf, Exit 0 ohne Ausgabe trifft
keine Entscheidung. Nur Standardbibliothek, läuft unter `/usr/bin/python3` 3.9.

`bash` und `agent` sperren auch bei jedem eigenen Fehler (`NS-HOOK`, TF1-D6): Ein kaputter Hook ließe sonst
still alles durch, denn jeder andere Exit-Code ist für Claude Code kein Block. `edit`, `handback` und `stop`
sind noch Gerüst (Exit 0); ihre Fehlerbehandlung ohne Sperre (Spec § 9 W4) folgt mit ihrer Prüfung.
"""
from __future__ import annotations

import os
import re
import sys

import hookbasis
import shellzerlegung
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


# Nicht zerlegbare Befehle blocken nur mit einem dieser Wörter (Spec E9); sonst gäbe es Reibung ohne Regel.
REGELWORT = re.compile(r"\b(?:git|cd|pushd|rm)\b", re.I)


def _ort(verz) -> str:
    return verz or "unbekanntes Verzeichnis"


ERSATZ_WERT = "Wert direkt einsetzen, den Pfad wörtlich (Variablen gelten nur im selben Bash-Aufruf)"
# `$NAME`, `${NAME}`, `${NAME:-…}` usw.; Positions- und Sonderparameter (`$1`, `$@`, `$?`) zählen nicht (Spec § 8).
VARIABLE = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)([^}]*)\}|([A-Za-z_][A-Za-z0-9_]*))")
ABSICHERUNG = re.compile(r":?[-?]|:=")        # `${N:-x}`, `${N-x}`, `${N:=x}`, `${N:?x}`, `${N?x}` (Spec § 4.5)


def _ungesetzte_variable(wort: str, gesetzt: set):
    """Name der ersten Variablen in `wort`, die weder gesetzt noch abgesichert ist, sonst None."""
    for m in VARIABLE.finditer(wort):
        name = m.group(1) or m.group(3)
        if name not in gesetzt and not (m.group(1) and ABSICHERUNG.match(m.group(2))):
            return name
    return None


def _pruefe_variablen(befehle: list, gesetzt: set) -> None:
    """`NS-CD`/`NS-RM` (Spec § 4.5): `cd`/`pushd` mit leerem Ziel, `cd`/`pushd`/`rm` mit ungesetzter Variable im Ziel.
    Ein leeres oder ungesetztes Wort fällt weg: `cd` bleibt im Repo, `rm "$x/y"` trifft `/y`."""
    for b in befehle:
        if b.name in ("cd", "pushd"):
            regel = "NS-CD"
            if "" in b.args_roh:
                raise Blockiert(regel, f"{b.name} mit leerem Ziel ({_ort(b.verz)}). Stattdessen: {ERSATZ_WERT}.")
        elif b.name == "rm":
            regel = "NS-RM"
        else:
            continue
        for ziel in b.args_roh:
            name = _ungesetzte_variable(ziel, gesetzt)
            if name is not None:
                raise Blockiert(regel, (
                    f"{b.name} mit ungesetzter Variable ${name} ({_ort(b.verz)}). Stattdessen: {ERSATZ_WERT}."))


def _rekursiv(args: list) -> bool:
    """rm-Optionen vor `--`: `-r`, `-R`, `--recursive`, auch kombiniert (`-rf`, `-fr`)."""
    for a in args:
        if a == "--":
            return False
        if a == "--recursive" or (a.startswith("-") and not a.startswith("--") and ("r" in a or "R" in a)):
            return True
    return False


def _pruefe_rm_kettenanfang(befehle: list) -> None:
    """`rm -r` als erster Befehl einer Kette (Spec § 4.5): ein einzelnes `rm -r <pfad>` bleibt frei."""
    for b in befehle:
        if b.name == "rm" and b.kette_erster and b.kette_mehrere and _rekursiv(b.args_roh):
            raise Blockiert("NS-RM", (
                f"rm -r als erster Befehl einer Kette ({_ort(b.verz)}). Stattdessen: erst "
                "`cd <absoluter Pfad> &&`, oder `rm -r` als eigenen Aufruf mit absolutem Pfad."))


def _pruefe_bash(befehl: str, verz: str) -> int:
    """Zerlegt den Befehl und wendet die Regeln an (`NS-CD`, `NS-GIT` hängen hier an); eine Regel wirft `Blockiert`."""
    try:
        befehle = shellzerlegung.zerlege(befehl, verz, dict(os.environ))
        gesetzt = shellzerlegung.gesetzte_variablen(befehl) | set(os.environ)
    except shellzerlegung.NichtZerlegbar as grund:
        wort = REGELWORT.search(befehl)
        if wort is None:
            return 0
        raise Blockiert("NS-HOOK", (
            f"Befehl nicht sicher zerlegbar ({grund}) und enthält {wort.group(0)!r} ({_ort(verz)}). "
            "Stattdessen: in einfachere Einzelbefehle aufteilen, Anführungszeichen schließen."))
    _pruefe_variablen(befehle, gesetzt)
    _pruefe_rm_kettenanfang(befehle)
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
