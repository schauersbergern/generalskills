"""Lauf-Marke der Workflow-Skills (TF2 Spec § 4.2): Bibliothek für `hauptsession.py`, TF3 und TF4 und CLI.

    marke.py start <skill> <sitzung>   Startbefehl; der Argumenttext kommt von stdin (nur bei `auto-feature` gelesen)
    marke.py ende <skill> <sitzung>    Endbefehl

Die CLI antwortet auf stdout mit der Meldung (`Lauf-Marke <skill> gesetzt.` bzw. `beendet.`, danach höchstens eine Warnung oder
ein Hinweis) und Exit 0; jeder Fehler (ungültige ID, unbekannter Skill, nicht
schreibbarer Ordner) ist Exit 1 mit der Meldung auf stderr. Nur Standardbibliothek, läuft unter `/usr/bin/python3` 3.9.

Eine Marke je Skill und Sitzung unter `<Zustandsordner>/marken/<session_id>/<skill>.json`. Letzte Aktivität ist die
mtime der Datei (`auffrischen` setzt sie per `os.utime`, ohne die Datei neu zu schreiben, damit ein paralleles
Auffrischen kein gerade gesetztes `ende` überschreibt). `start` zählt für das Alter nicht.
"""
from __future__ import annotations

import contextlib
import datetime
import json
import os
import sys
import tempfile
import time

import hookbasis
from hookbasis import Blockiert, EingabeFehler

WORKFLOW_SKILLS = ("auto-feature", "pr-review-loop", "fix-findings", "feature-file", "security-audit")
MAX_ALTER_S = 48 * 3600       # so lange nach der letzten Aktivität gilt eine nicht beendete Marke als aktiv
AUFFRISCHEN_S = 60            # die mtime wird höchstens einmal in dieser Zeit neu gesetzt
QUELLEN = ("start", "once")   # Startbefehl oder Rückfall des `once`-Hooks (schwache Marke)
BEFEHL = '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py"'


# ---- Ablage ----------------------------------------------------------------------------------------------------

def sitzung_aus(eingabe: dict) -> str:
    """`session_id` der Hook-Eingabe; ohne gültige ID (`[A-Za-z0-9_-]+`) kein Pfadteil, also `ValueError`."""
    sitzung = eingabe.get("session_id")
    if not isinstance(sitzung, str) or not hookbasis.ID_MUSTER.fullmatch(sitzung):
        raise ValueError("session_id fehlt oder ist ungültig")
    return sitzung


def _pruefe_sitzung(sitzung: str) -> None:
    if not isinstance(sitzung, str) or not hookbasis.ID_MUSTER.fullmatch(sitzung):
        raise ValueError(f"ungültige session_id {sitzung!r}")


def _pruefe(skill: str, sitzung: str) -> None:
    if skill not in WORKFLOW_SKILLS:
        raise ValueError(f"unbekannter Workflow-Skill {skill!r}")
    _pruefe_sitzung(sitzung)


def _wurzel() -> str:
    return os.path.join(hookbasis.zustand_ordner(), "marken")


def marken_ordner(sitzung: str) -> str:
    """`<Zustandsordner>/marken/<session_id>` (`ValueError` bei ungültiger ID)."""
    _pruefe_sitzung(sitzung)
    return os.path.join(_wurzel(), sitzung)


def _pfad(skill: str, sitzung: str) -> str:
    _pruefe(skill, sitzung)
    return os.path.join(marken_ordner(sitzung), skill + ".json")


def _jetzt() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _pruefe_inhalt(marke, pfad: str) -> None:
    if not isinstance(marke, dict):
        raise ValueError(f"Marke {pfad} ist kein Objekt")
    if "ende" not in marke or "quelle" not in marke:
        raise ValueError(f"Marke {pfad} hat nicht alle Pflichtfelder")
    if marke.get("quelle") not in QUELLEN:
        raise ValueError(f"Marke {pfad} hat keine gültige quelle")
    if marke.get("ende") is not None and not isinstance(marke["ende"], str):
        raise ValueError(f"Marke {pfad} hat kein gültiges ende")
    if marke.get("daten") is not None and not isinstance(marke["daten"], dict):
        raise ValueError(f"Marke {pfad} hat keine gültigen daten")


def _lies(skill: str, sitzung: str):
    """(Marke, mtime); fehlt die Datei, (None, 0.0); unlesbar oder ungültig: `ValueError`."""
    pfad = _pfad(skill, sitzung)
    try:
        with open(pfad, encoding="utf-8") as datei:
            roh = datei.read()
            mtime = os.fstat(datei.fileno()).st_mtime
    except FileNotFoundError:
        return None, 0.0
    except (OSError, ValueError) as fehler:
        raise ValueError(f"Marke {pfad} nicht lesbar ({type(fehler).__name__})") from fehler
    try:
        marke = json.loads(roh)
    except ValueError as fehler:
        raise ValueError(f"Marke {pfad} ist kein JSON") from fehler
    _pruefe_inhalt(marke, pfad)
    return marke, mtime


def lies(skill: str, sitzung: str):
    """Die Marke als dict; fehlt sie, `None`; ist sie nicht lesbar oder kein gültiges JSON, `ValueError`."""
    return _lies(skill, sitzung)[0]


def _laeuft(marke: dict, mtime: float) -> bool:
    """Nicht beendet und die letzte Aktivität höchstens 48 h her."""
    return marke["ende"] is None and time.time() - mtime <= MAX_ALTER_S


def _fremde_startmarke_laeuft(skill: str, sitzung: str) -> bool:
    for anderer in WORKFLOW_SKILLS:
        if anderer == skill:
            continue
        marke, mtime = _lies(anderer, sitzung)
        if marke is not None and marke["quelle"] == "start" and _laeuft(marke, mtime):
            return True
    return False


def aktive_marke(skill: str, sitzung: str):
    """Die aktive Marke des Skills in der Sitzung oder `None`.

    Aktiv: `ende` ist `null`, die letzte Aktivität höchstens 48 h her und, bei `quelle` `once` (schwache Marke), keine
    Startmarke eines anderen Workflow-Skills derselben Sitzung aktiv. Eine unlesbare Marke ist ein Fehler
    (`ValueError`), keine fehlende."""
    marke, mtime = _lies(skill, sitzung)
    if marke is None or not _laeuft(marke, mtime):
        return None
    if marke["quelle"] == "once" and _fremde_startmarke_laeuft(skill, sitzung):
        return None
    return marke


# ---- Schreiben -------------------------------------------------------------------------------------------------

def _ordner_anlegen(sitzung: str) -> None:
    """Legt den Sitzungsordner (`0o700`) an; ein neuer Ordner räumt die Sitzungen ohne Aktivität seit 7 Tagen weg."""
    ordner = marken_ordner(sitzung)
    if os.path.isdir(ordner):
        return
    os.makedirs(_wurzel(), mode=0o700, exist_ok=True)
    os.makedirs(ordner, mode=0o700, exist_ok=True)
    with contextlib.suppress(OSError):          # Nebensache: ein nicht löschbarer Ordner bleibt liegen
        hookbasis.aufraeumen(_wurzel())


def _neue_marke(skill: str, sitzung: str, quelle: str, daten) -> dict:
    return {"skill": skill, "sitzung": sitzung, "start": _jetzt(), "ende": None, "quelle": quelle, "daten": daten}


def _temp_datei(sitzung: str, marke: dict) -> str:
    """Schreibt die Marke in eine Temp-Datei im Sitzungsordner (`0o600`) und liefert ihren Pfad."""
    _ordner_anlegen(sitzung)
    fd, temp = tempfile.mkstemp(dir=marken_ordner(sitzung), prefix=".neu-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as datei:
            json.dump(marke, datei, ensure_ascii=False)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(temp)
        raise
    return temp


def _schreibe(skill: str, sitzung: str, marke: dict) -> None:
    temp = _temp_datei(sitzung, marke)
    try:
        os.replace(temp, _pfad(skill, sitzung))
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(temp)
        raise


def _beende_datei(skill: str, sitzung: str, nur_schwache: bool = False) -> bool:
    """Setzt `ende` einer laufenden Marke (mit `nur_schwache` nur bei `quelle` `once`); `True`, wenn sie beendet wurde.

    Eine unlesbare Marke gilt als kein Lauf: Die Datei wird entfernt, damit sie nicht jeden Hook-Aufruf stört."""
    try:
        marke, _mtime = _lies(skill, sitzung)
    except ValueError:
        with contextlib.suppress(OSError):
            os.remove(_pfad(skill, sitzung))
        return False
    if marke is None or marke["ende"] is not None:
        return False
    if nur_schwache and marke["quelle"] != "once":
        return False
    marke["ende"] = _jetzt()
    _schreibe(skill, sitzung, marke)
    return True


def _startdaten(skill: str, argumente: str, cwd: str):
    """(daten, Warnung). Nur `auto-feature` braucht Startdaten: der ganze Argumenttext ohne Leerraum an den Enden ist der
    Pfad des Feature-Files, `~` am Anfang expandiert, ein relativer Pfad vom Arbeitsverzeichnis des Befehls aus absolut."""
    text = argumente.strip()
    if skill != "auto-feature" or not text:
        return {}, None
    pfad = os.path.expanduser(text) if text == "~" or text.startswith("~/") else text
    pfad = os.path.abspath(os.path.join(cwd, pfad))
    warnung = None if os.path.isfile(pfad) else f"Warnung: Feature-File {pfad} nicht gefunden."
    return {"feature_file": pfad}, warnung


def starte(skill: str, sitzung: str, argumente: str, cwd: str) -> str:
    """Startbefehl: schreibt die Marke neu (`quelle` `start`, `ende` `null`) und beendet die Marken aller anderen
    Workflow-Skills der Sitzung, auch die schwachen. Liefert den Ausgabetext."""
    _pruefe(skill, sitzung)
    daten, warnung = _startdaten(skill, argumente, cwd)
    _schreibe(skill, sitzung, _neue_marke(skill, sitzung, "start", daten))
    for anderer in WORKFLOW_SKILLS:
        if anderer != skill:
            _beende_datei(anderer, sitzung)
    zeilen = [f"Lauf-Marke {skill} gesetzt."]
    if warnung:
        zeilen.append(warnung)
    return "\n".join(zeilen)


def beende(skill: str, sitzung: str) -> str:
    """Endbefehl: setzt `ende` der Marke und beendet zusätzlich alle schwachen Marken der Sitzung (`quelle` `once`, auch
    anderer Skills). Fehlt die laufende Marke, ist das kein Fehler, nur ein Hinweis."""
    _pruefe(skill, sitzung)
    beendet = _beende_datei(skill, sitzung)
    schwache = [a for a in WORKFLOW_SKILLS if a != skill and _beende_datei(a, sitzung, nur_schwache=True)]
    zeilen = [f"Lauf-Marke {skill} beendet." if beendet else f"Hinweis: keine laufende Lauf-Marke {skill} gefunden."]
    if schwache:
        zeilen.append("Schwache Marken beendet: " + ", ".join(schwache) + ".")
    return "\n".join(zeilen)


def once(skill: str, sitzung: str) -> None:
    """Rückfall des `once`-Hooks: Besteht keine aktive Marke des Skills (fehlend, beendet, älter als 48 h oder unlesbar;
    eine schwache Marke, die nur wegen einer fremden Startmarke ruht, zählt als vorhanden), schreibt er eine neue mit
    `quelle` `once` und `daten` `null`. Er beendet keine anderen Marken."""
    _pruefe(skill, sitzung)
    try:
        marke, mtime = _lies(skill, sitzung)
    except ValueError:
        marke, mtime = None, 0.0
    if marke is not None and _laeuft(marke, mtime):
        return
    temp = _temp_datei(sitzung, _neue_marke(skill, sitzung, "once", None))
    try:
        # Unmittelbar vor dem Ersetzen noch einmal lesen: Ein Startbefehl, der inzwischen läuft, hat Vorrang.
        try:
            jetzt, jetzt_mtime = _lies(skill, sitzung)
        except ValueError:
            jetzt, jetzt_mtime = None, 0.0
        if jetzt is not None and jetzt["quelle"] == "start" and _laeuft(jetzt, jetzt_mtime):
            return
        os.replace(temp, _pfad(skill, sitzung))
    finally:
        with contextlib.suppress(OSError):
            os.remove(temp)             # nach dem Ersetzen gibt es die Temp-Datei nicht mehr


def beende_eigene(skill: str, sitzung: str) -> None:
    """`skill`-Modus: setzt `ende` der eigenen Marke, falls sie läuft."""
    _pruefe(skill, sitzung)
    _beende_datei(skill, sitzung)


def auffrischen(skill: str, sitzung: str) -> None:
    """Setzt die letzte Aktivität (mtime) auf jetzt, höchstens einmal je 60 s. Nebensache: ein Fehler (Datei gerade
    beendet und ersetzt, Ordner nicht schreibbar) lässt die Marke einfach altern."""
    pfad = _pfad(skill, sitzung)
    jetzt = time.time()
    with contextlib.suppress(OSError):
        if jetzt - os.stat(pfad).st_mtime >= AUFFRISCHEN_S:
            os.utime(pfad, (jetzt, jetzt))


# ---- Meldungstexte und Startdaten für die Prüfer ---------------------------------------------------------------

def endbefehl(skill: str, sitzung: str) -> str:
    return f"{BEFEHL} ende {skill} {sitzung}"


def startbefehl(skill: str, sitzung: str) -> str:
    """Der Startbefehl wie im Skilltext, mit echter `session_id`; bei `auto-feature` mit dem Feature-File als Heredoc."""
    if skill == "auto-feature":
        return f"{BEFEHL} start auto-feature {sitzung} <<'NS_ARGUMENTE'\n<Pfad des Feature-Files>\nNS_ARGUMENTE"
    return f"{BEFEHL} start {skill} {sitzung} </dev/null"


def verlange_daten(eingabe: dict, skill: str, feld: str):
    """`daten[feld]` der aktiven Marke des Skills in der Sitzung der Eingabe (für TF3/TF4).

    Fehlt der Wert (schwache Marke, Start ohne Argument, keine aktive Marke), `Blockiert` (`NS-MARKE`) mit dem
    Startbefehl samt echter `session_id`."""
    sitzung = sitzung_aus(eingabe)
    marke = aktive_marke(skill, sitzung)
    wert = ((marke or {}).get("daten") or {}).get(feld)
    if wert is None or wert == "":
        raise Blockiert("NS-MARKE", f"Lauf-Marke von {skill} ohne {feld}. "
                                    f"Stattdessen: den Startbefehl aus dem Skill ausführen: `{startbefehl(skill, sitzung)}`.")
    return wert


# ---- CLI -------------------------------------------------------------------------------------------------------

def main(argv: list) -> int:
    try:
        if len(argv) == 3 and argv[0] == "start":
            skill, sitzung = argv[1], argv[2]
            _pruefe(skill, sitzung)
            text = hookbasis.stdin_text() if skill == "auto-feature" else ""
            print(starte(skill, sitzung, text, os.getcwd()))
        elif len(argv) == 3 and argv[0] == "ende":
            print(beende(argv[1], argv[2]))
        else:
            raise ValueError("Aufruf: marke.py start|ende <skill> <sitzung>")
    except (ValueError, OSError, EingabeFehler) as fehler:
        print(f"marke.py: {fehler}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
