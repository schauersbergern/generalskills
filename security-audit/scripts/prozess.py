#!/usr/bin/env python3
"""Prozesshilfe für das Injection-Replay des Skills security-audit (nur Standardbibliothek; Bibliotheksmodul, kein Aufruf von Hand).

Sicherheitsgrenze: Ein Signal geht nur an eine Prozessgruppe, die der Aufrufer selbst gestartet hat (Popen mit `start_new_session=True`,
Leader-PID = PGID) oder die er über eine PID-Datei samt Startzeit wiedererkennt. Nie `pkill`, `killall`, Namens- oder Mustersuche.
Nie ein Ziel mit PID <= 1, nie die eigene PID, die eigene Prozessgruppe oder die Eltern-PID (`killpg(0)` träfe die Hauptsession,
`kill(-1)` alle Prozesse des Users); diese Prüfung steht vor jedem Signal und vor jeder Abfrage per Signal 0.

- `startzeit(pid)`: `ps -o lstart= -p <pid>` mit `LC_ALL=C` und `TZ=UTC0` (die Ausgabe hängt sonst von Sprache und Zeitzone der
  aufrufenden Umgebung ab), gestrippt, Budget 5 s. `None`, wenn es den Prozess nicht gibt oder `ps` scheitert. Der Text wird nur auf
  Gleichheit verglichen, nie gerechnet (kein Uhrsprung-Problem).
- `pid_datei_schreiben(pfad, pid, befehl)` / `pid_datei_lesen(pfad)`: `{"pid", "start", "befehl"}`, atomar (Temp-Datei, `fsync`,
  `os.replace`), 0600. `start` ist die Startzeit von `pid` zum Zeitpunkt des Schreibens. Ist sie nicht ermittelbar (`ps` scheitert oder der Prozess fehlt),
  wird nichts geschrieben (`OSError`): Ohne Startzeit ließe sich der Prozess nie mehr beenden (`beenden_wenn_eigen` meldet für einen lebenden Prozess ohne Startzeit
  `fehler`), und das sollen `starten` und `versuch` beim Start erfahren, nicht erst beim `stoppen`.
- `gruppe_beenden(pgid, proc=None, gnade=5.0, sofort=False)`: SIGTERM an die Gruppe, bis zur Gnade auf das Ende warten, dann SIGKILL;
  mit `sofort=True` gleich SIGKILL ohne SIGTERM (ein Kind, das nach einer verletzten Init-Prüfung nichts mehr senden soll: SIGTERM ließe
  die Anfrage noch hinaus). Der erste Schuss
  fällt immer vor dem Abholen des Leaders (`wait`/`poll`): Solange er nicht abgeholt ist, kann die PGID nicht neu vergeben sein. Ein
  Leader, der schon beendet, aber noch nicht abgeholt ist (Zombie), hält die Gruppe nicht am Leben: Auf macOS meldet `killpg` für eine
  Gruppe, die nur noch aus ihm besteht, EPERM (und `getpgid` ESRCH), auf Linux dauert `killpg(pgid, 0)` bis zum Abholen an; mit `proc` wird
  er deshalb abgeholt. Ein lebender Enkel in der Gruppe bekommt das Signal trotz Zombie-Leader.
- `beenden_wenn_eigen(pfad, gnade=5.0)`: beendet die Gruppe aus einer PID-Datei nur, wenn der Prozess lebt, seine Startzeit zur Datei
  passt und er Leader seiner Gruppe ist (`getpgid(pid) == pid`); sonst kein Signal. Rückgabe `beendet`, `nichts` (Datei fehlt, Prozess
  tot oder Startzeit passt nicht; die veraltete Datei wird entfernt) oder `fehler` (Datei unlesbar, Ziel unzulässig, `ps` liefert für einen
  lebenden Prozess nichts, die Datei trägt für einen lebenden Prozess keine Startzeit, Prozess ist kein Gruppenleiter, Gruppe nicht
  beendet; die Datei bleibt).
- `eigener_ordner(pfad)`: echter Ordner (kein Symlink) des aufrufenden Users. Gemeinsame Prüfung von `replay.py`, `poc.py` und `stoppen_fuer`.
- `stoppen_fuer(zustand_dynamisch)`: `runner.pid`, danach `kind.pid` per `beenden_wenn_eigen` (Gnade Runner 15 s, damit er sein Kind
  selbst beendet und den Endstatus schreibt; Gnade Kind 5 s). Gemeinsame Funktion von `replay.py stoppen` und `poc.py aufraeumen`. Vorher
  müssen `dynamisch/` und sein Elternordner (der Zustandsordner) echte Ordner des Users sein, sonst `fehler` ohne Signal: Auf einem gemeinsamen
  /tmp könnte jemand sonst einen Ordner (oder einen Symlink darauf) mit einer PID-Datei unterschieben, die PID und Startzeit eines
  fremden Gruppenleiters trägt. Fehlt `dynamisch/`, gibt es nichts zu beenden (`nichts`).
"""
from __future__ import annotations

import json
import os
import signal
import stat
import subprocess
import tempfile
import time

PS_TIMEOUT = 5                 # Sekunden für `ps -o lstart=`
PID_DATEI_MAX = 4096           # größere PID-Dateien gelten als unlesbar
PID_MAX = 2**31 - 1            # pid_t ist 32 Bit mit Vorzeichen
RUNNER_GNADE = 15.0            # `stoppen_fuer`: der Runner beendet sein Kind selbst und schreibt den Endstatus
KIND_GNADE = 5.0
KILL_WARTEN = 5.0              # Wartezeit nach SIGKILL
POLL = 0.02                    # Abstand der Abfragen beim Warten auf das Ende der Gruppe


def startzeit(pid: int) -> str | None:
    """Startzeit des Prozesses als Text von `ps` (nur zum Gleichheitsvergleich) oder `None`, wenn er fehlt oder `ps` scheitert."""
    if type(pid) is not int or not 0 < pid <= PID_MAX:
        return None
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TZ": "UTC0"}
    try:
        r = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           errors="replace", env=env, timeout=PS_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return r.stdout.strip() or None


def pid_datei_schreiben(pfad: str, pid: int, befehl: str) -> None:
    """PID, Startzeit und Befehl atomar (Temp-Datei im selben Ordner, `os.replace`) mit Modus 0600 schreiben; `OSError`, wenn die Startzeit nicht ermittelbar ist."""
    start = startzeit(pid)
    if start is None:
        raise OSError("Startzeit des Prozesses nicht ermittelbar: keine PID-Datei ohne Startzeit")
    daten = {"pid": pid, "start": start, "befehl": befehl}
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(pfad)), prefix=".tmp-pid-", suffix=".json")   # mkstemp: 0600
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(daten, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, pfad)
    except BaseException:
        if os.path.lexists(tmp):
            os.unlink(tmp)
        raise


def pid_datei_lesen(pfad: str) -> dict | None:
    """`{"pid": int, "start": str | None, "befehl": str}` oder `None`, wenn die Datei fehlt oder nicht in dieser Form lesbar ist."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        fd = os.open(pfad, flags)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        roh = os.read(fd, PID_DATEI_MAX + 1)
    except OSError:
        return None
    finally:
        os.close(fd)
    if len(roh) > PID_DATEI_MAX:
        return None
    try:
        daten = json.loads(roh.decode("utf-8"))
    except (ValueError, RecursionError):
        return None
    if not isinstance(daten, dict):
        return None
    pid, start, befehl = daten.get("pid"), daten.get("start"), daten.get("befehl")
    if type(pid) is not int or not (start is None or isinstance(start, str)) or not isinstance(befehl, str):
        return None
    return {"pid": pid, "start": start, "befehl": befehl}


def _ziel_zulaessig(pid) -> bool:
    """Nur echte, fremde Ziele: nie PID <= 1 (0 und -1 meinen Gruppen bzw. alle Prozesse), nie die eigene PID, die eigene Gruppe oder
    die Eltern-PID. Gilt für PIDs und PGIDs."""
    if type(pid) is not int or not 1 < pid <= PID_MAX:
        return False
    return pid not in (os.getpid(), os.getpgrp(), os.getppid())


def _lebt(pid: int) -> bool:
    """Gibt es einen Prozess mit dieser PID (Signal 0, kein Signal; nur nach `_ziel_zulaessig` aufrufen)?"""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True            # EPERM: es gibt ihn, er gehört nur nicht uns
    return True


def _warten_bis_weg(pgid: int, proc: subprocess.Popen | None, ende: float) -> bool:
    """Bis `ende` (monotone Uhr) warten, bis es in der Gruppe keinen Prozess mehr gibt. Den Leader holt dabei nur `proc` ab: nach dem
    ersten Signal, nie davor (siehe Modul-Docstring)."""
    while True:
        try:
            os.killpg(pgid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            # macOS: nur noch ein nicht abgeholter Zombie-Leader (oder eine Gruppe, die wir nicht signalisieren dürfen).
            if proc is not None and proc.returncode is None:
                try:
                    proc.wait(timeout=max(ende - time.monotonic(), 0.0))
                except subprocess.TimeoutExpired:
                    return False
                continue
        except OSError:
            return False
        else:
            if proc is not None:
                proc.poll()    # Linux: ein beendeter, nicht abgeholter Leader hält `killpg(pgid, 0)` am Erfolg, bis er abgeholt ist
        if time.monotonic() >= ende:
            return False
        time.sleep(POLL)


def gruppe_beenden(pgid: int, proc: subprocess.Popen | None = None, gnade: float = 5.0, sofort: bool = False) -> bool:
    """Prozessgruppe `pgid` beenden: SIGTERM, bis zu `gnade` Sekunden auf das Ende warten, dann SIGKILL (höchstens 5 s Wartezeit).
    Mit `sofort=True` entfällt SIGTERM samt Gnade: gleich SIGKILL.

    True, wenn es in der Gruppe keinen Prozess mehr gibt (auch wenn sie schon weg war oder nur noch der Zombie-Leader übrig war, den
    `proc` dann abholt); False bei unzulässigem Ziel (kein Signal), nicht signalisierbarer oder nicht beendbarer Gruppe. `proc` ist das
    Popen-Objekt des Leaders, falls der Aufrufer es hat (`proc.pid == pgid`); ohne `proc` kann ein Zombie-Leader nur der Eltern-Prozess
    abholen. Zeiten laufen auf `time.monotonic()`."""
    if not _ziel_zulaessig(pgid):
        return False
    stufen = ((signal.SIGKILL, KILL_WARTEN),) if sofort else ((signal.SIGTERM, gnade), (signal.SIGKILL, KILL_WARTEN))
    for sig, frist in stufen:
        try:
            os.killpg(pgid, sig)
        except ProcessLookupError:
            return True
        except PermissionError:
            pass               # macOS: nur noch ein nicht abgeholter Zombie-Leader; `_warten_bis_weg` holt ihn ab
        except OSError:
            return False
        if _warten_bis_weg(pgid, proc, time.monotonic() + frist):
            return True
    return False


def _datei_entfernen(pfad: str) -> bool:
    try:
        os.unlink(pfad)
    except FileNotFoundError:
        pass
    except OSError:
        return False
    return True


def beenden_wenn_eigen(pfad: str, gnade: float = 5.0) -> str:
    """Prozessgruppe aus der PID-Datei beenden, aber nur, wenn es unser Prozess ist; `beendet`, `nichts` oder `fehler`."""
    if not os.path.lexists(pfad):
        return "nichts"
    datei = pid_datei_lesen(pfad)
    if datei is None:
        return "fehler"
    pid = datei["pid"]
    if not _ziel_zulaessig(pid):
        return "fehler"
    start = startzeit(pid)
    if start is None:
        if _lebt(pid):         # `ps` scheitert, der Prozess lebt: nicht als veraltet entfernen, sonst bliebe er unbeendbar
            return "fehler"
        return "nichts" if _datei_entfernen(pfad) else "fehler"
    if datei["start"] is None:    # die Datei kennt die Startzeit nicht (ps scheiterte beim Schreiben): nicht prüfbar, aber er lebt
        return "fehler"
    if start != datei["start"]:
        return "nichts" if _datei_entfernen(pfad) else "fehler"
    try:
        pgid = os.getpgid(pid)
    except ProcessLookupError:
        return "nichts" if _datei_entfernen(pfad) else "fehler"
    except OSError:
        return "fehler"
    if pgid != pid:
        return "fehler"
    if not gruppe_beenden(pid, gnade=gnade):
        return "fehler"
    _datei_entfernen(pfad)
    return "beendet"


def eigener_ordner(pfad: str) -> bool:
    """Ist `pfad` ein echter Ordner (kein Symlink; `lstat`, nie dem Link folgen) des aufrufenden Users?"""
    try:
        st = os.lstat(pfad)
    except OSError:
        return False
    return stat.S_ISDIR(st.st_mode) and (not hasattr(os, "getuid") or st.st_uid == os.getuid())


def stoppen_fuer(zustand_dynamisch: str) -> str:
    """Runner (`runner.pid`) und danach dessen Kindgruppe (`kind.pid`) im Ordner `<zustand>/dynamisch/` beenden, soweit sie unsere sind.

    Fehlt der Ordner, ist nichts zu beenden (`nichts`). Sind er oder sein Elternordner (der Zustandsordner) keine echten Ordner des Users
    (`eigener_ordner`: Symlink, Datei, fremder Besitzer), gelten die PID-Dateien darin nicht: `fehler`, ohne Signal.

    `fehler`, wenn einer der beiden Schritte `fehler` meldet (beide werden versucht); sonst `beendet`, wenn einer beendet hat, sonst
    `nichts`."""
    if not os.path.lexists(zustand_dynamisch):
        return "nichts"
    if not (eigener_ordner(zustand_dynamisch) and eigener_ordner(os.path.dirname(os.path.abspath(zustand_dynamisch)))):
        return "fehler"
    ergebnisse = (beenden_wenn_eigen(os.path.join(zustand_dynamisch, "runner.pid"), gnade=RUNNER_GNADE),
                  beenden_wenn_eigen(os.path.join(zustand_dynamisch, "kind.pid"), gnade=KIND_GNADE))
    if "fehler" in ergebnisse:
        return "fehler"
    return "beendet" if "beendet" in ergebnisse else "nichts"
