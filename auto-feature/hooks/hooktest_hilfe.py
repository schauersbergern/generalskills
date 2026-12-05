"""Hilfe für die Hook-Tests: startet `subagent.py` als Kindprozess, wie Claude Code es tut.

Keine Mocks: Der Hook läuft unter `/usr/bin/python3` (dem Interpreter der Hook-Befehle) mit Hook-JSON auf
stdin; das Ergebnis sind Exit-Code, stdout und stderr. `HOME` und `TMPDIR` zeigen je Aufruf auf eigene,
danach gelöschte Testordner, `NS_HOOK_ECHT` ist aus der Umgebung des Testläufers entfernt.
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile

PYTHON = "/usr/bin/python3"
SKRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "subagent.py")
TIMEOUT = 30


def starte(modus, eingabe, env=None, cwd=None):
    """Startet `subagent.py <modus>` mit `eingabe` auf stdin und liefert (Exit-Code, stdout, stderr).

    `eingabe`: dict (wird zu JSON), str (UTF-8) oder bytes (roh, z. B. ungültiges UTF-8).
    `env`: zusätzliche oder überschreibende Umgebungsvariablen; der Wert `None` entfernt die Variable.
    `cwd`: Arbeitsverzeichnis des Hook-Prozesses.
    """
    if isinstance(eingabe, dict):
        roh = json.dumps(eingabe).encode("utf-8")
    elif isinstance(eingabe, str):
        roh = eingabe.encode("utf-8")
    else:
        roh = eingabe
    with tempfile.TemporaryDirectory() as wurzel:
        home = os.path.join(wurzel, "home")
        tmp = os.path.join(wurzel, "tmp")
        os.makedirs(home)
        os.makedirs(tmp)
        umgebung = dict(os.environ)
        umgebung.pop("NS_HOOK_ECHT", None)
        umgebung["HOME"] = home
        umgebung["TMPDIR"] = tmp
        for name, wert in (env or {}).items():
            if wert is None:
                umgebung.pop(name, None)
            else:
                umgebung[name] = wert
        lauf = subprocess.run([PYTHON, SKRIPT, modus], input=roh, capture_output=True, env=umgebung,
                              cwd=cwd, timeout=TIMEOUT)
    return (lauf.returncode, lauf.stdout.decode("utf-8", "replace"), lauf.stderr.decode("utf-8", "replace"))
