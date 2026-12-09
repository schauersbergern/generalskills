"""Hilfe für die Hook-Tests: startet `subagent.py`, `hauptsession.py` und `marke.py` als Kindprozess, wie Claude
Code es tut.

Keine Mocks: Der Hook läuft unter `/usr/bin/python3` (dem Interpreter der Hook-Befehle) mit Hook-JSON auf
stdin; das Ergebnis sind Exit-Code, stdout und stderr. `HOME` und `TMPDIR` zeigen je Aufruf auf eigene,
danach gelöschte Testordner, `NS_HOOK_ECHT` ist aus der Umgebung des Testläufers entfernt.

`echtes_repo` und `wegwerf_repo` legen Fixture-Repos an; ob eines „echt“ gilt, entscheidet allein `NS_HOOK_ECHT`
(Spec § 9 W7).

`starte_haupt`, `starte_marke` und `marke_setzen` nehmen ein festes `home` des Tests: Marken liegen unter `$HOME` und
müssen über mehrere Aufrufe eines Tests bestehen bleiben. `TMPDIR` ist dann `<home>/tmp`, also stets außerhalb der
`NS_HOOK_ECHT`-Wurzeln (die Fixture-Repos liegen woanders).
"""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time

PYTHON = "/usr/bin/python3"
HOOKS = os.path.dirname(os.path.abspath(__file__))
SKRIPT = os.path.join(HOOKS, "subagent.py")
HAUPTSESSION = os.path.join(HOOKS, "hauptsession.py")
MARKE = os.path.join(HOOKS, "marke.py")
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


def _roh(eingabe):
    """`eingabe`: dict (wird zu JSON), str (UTF-8) oder bytes (roh, z. B. ungültiges UTF-8)."""
    if isinstance(eingabe, dict):
        return json.dumps(eingabe).encode("utf-8")
    if isinstance(eingabe, str):
        return eingabe.encode("utf-8")
    return eingabe


def _umgebung(home, tmp, env):
    umgebung = dict(os.environ)
    umgebung.pop("NS_HOOK_ECHT", None)
    umgebung["HOME"] = home
    umgebung["TMPDIR"] = tmp
    for name, wert in (env or {}).items():
        if wert is None:
            umgebung.pop(name, None)
        else:
            umgebung[name] = wert
    return umgebung


def _lauf(skript, argumente, roh, umgebung, cwd):
    lauf = subprocess.run([PYTHON, skript, *argumente], input=roh, capture_output=True, env=umgebung,
                          cwd=cwd, timeout=TIMEOUT)
    return (lauf.returncode, lauf.stdout.decode("utf-8", "replace"), lauf.stderr.decode("utf-8", "replace"))


def starte(modus, eingabe, env=None, cwd=None):
    """Startet `subagent.py <modus>` mit `eingabe` auf stdin und liefert (Exit-Code, stdout, stderr).

    `eingabe`: dict (wird zu JSON), str (UTF-8) oder bytes (roh, z. B. ungültiges UTF-8).
    `env`: zusätzliche oder überschreibende Umgebungsvariablen; der Wert `None` entfernt die Variable.
    `cwd`: Arbeitsverzeichnis des Hook-Prozesses.
    """
    with tempfile.TemporaryDirectory() as wurzel:
        home = os.path.join(wurzel, "home")
        tmp = os.path.join(wurzel, "tmp")
        os.makedirs(home)
        os.makedirs(tmp)
        return _lauf(SKRIPT, [modus], _roh(eingabe), _umgebung(home, tmp, env), cwd)


def tmp_von(home):
    """`TMPDIR` der Aufrufe mit diesem `home` (wird bei Bedarf angelegt)."""
    tmp = os.path.join(home, "tmp")
    os.makedirs(tmp, exist_ok=True)
    return tmp


def starte_haupt(skill, modus, eingabe, home, env=None, cwd=None, skript=HAUPTSESSION):
    """Startet `hauptsession.py <skill> <modus>` mit festem `home`; liefert (Exit-Code, stdout, stderr).

    `eingabe`, `env` und `cwd` wie bei `starte`; `skript`: eine Kopie des Hooks (z. B. mit kaputtem Modul) statt des echten."""
    return _lauf(skript, [skill, modus], _roh(eingabe), _umgebung(home, tmp_von(home), env), cwd)


def starte_marke(*argumente, home, stdin="", cwd=None, env=None):
    """Startet `marke.py <argumente>` (`start <skill> <sitzung>`, `ende <skill> <sitzung>`, `setze <skill> <sitzung> <feld>
    <wert>`) mit festem `home` und `stdin` als Argumenttext; liefert (Exit-Code, stdout, stderr). `env` wie bei `starte`."""
    return _lauf(MARKE, list(argumente), _roh(stdin), _umgebung(home, tmp_von(home), env), cwd)


def marken_pfad(home, sitzung, skill):
    return os.path.join(home, ".claude", "state", "generalskills", "marken", sitzung, skill + ".json")


def marke_setzen(home, sitzung, skill, quelle="start", ende=None, daten=None, alter_s=0):
    """Legt die Markendatei direkt an (ohne `marke.py`); die letzte Aktivität (mtime) liegt `alter_s` Sekunden zurück."""
    pfad = marken_pfad(home, sitzung, skill)
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad, "w", encoding="utf-8") as datei:
        json.dump({"skill": skill, "sitzung": sitzung, "start": "2026-01-01T00:00:00Z", "ende": ende,
                   "quelle": quelle, "daten": daten}, datei)
    jetzt = time.time() - alter_s
    os.utime(pfad, (jetzt, jetzt))
    return pfad
