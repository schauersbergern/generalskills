"""Hilfe für die Hook-Tests: startet `subagent.py` als Kindprozess, wie Claude Code es tut.

Keine Mocks: Der Hook läuft unter `/usr/bin/python3` (dem Interpreter der Hook-Befehle) mit Hook-JSON auf
stdin; das Ergebnis sind Exit-Code, stdout und stderr. `HOME` und `TMPDIR` zeigen je Aufruf auf eigene,
danach gelöschte Testordner, `NS_HOOK_ECHT` ist aus der Umgebung des Testläufers entfernt.

`echtes_repo` und `wegwerf_repo` legen Fixture-Repos an; ob eines „echt“ gilt, entscheidet allein `NS_HOOK_ECHT`
(Spec § 9 W7).
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile

PYTHON = "/usr/bin/python3"
SKRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "subagent.py")
TIMEOUT = 30
GIT = "/usr/bin/git"


def git_roh(cwd, *args):
    """Führt echtes git für ein Fixture aus (kein Hook-Aufruf); Fehler lassen den Test scheitern."""
    umgebung = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    umgebung.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull, GIT_TERMINAL_PROMPT="0")
    lauf = subprocess.run([GIT, "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, env=umgebung,
                          capture_output=True, text=True, timeout=TIMEOUT)
    if lauf.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {lauf.stderr}")
    return lauf.stdout


def _repo(basis, name):
    pfad = os.path.join(basis, name)
    os.makedirs(pfad)
    git_roh(pfad, "init", "-q", "-b", "main")
    with open(os.path.join(pfad, "a.txt"), "w", encoding="utf-8") as datei:
        datei.write("a\n")
    git_roh(pfad, "add", "a.txt")
    git_roh(pfad, "commit", "-q", "-m", "start")
    return pfad


def echtes_repo(basis):
    """Repo mit einem Commit (`a.txt`), Branch `main`, unter `basis/echt`; der Pfad gehört in `NS_HOOK_ECHT`."""
    return _repo(basis, "echt")


def wegwerf_repo(basis):
    """Dasselbe Repo unter `basis/wegwerf`; es steht nie in `NS_HOOK_ECHT`."""
    return _repo(basis, "wegwerf")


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
