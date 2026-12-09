"""Lauf-Marke der Workflow-Skills (TF2 Spec § 4.2): Bibliothek für `hauptsession.py`, TF3 und TF4 und CLI.

    marke.py start <skill> <sitzung>   Startbefehl; der Argumenttext kommt von stdin (nur bei `auto-feature` und
                                       `security-audit` gelesen; bei `security-audit` zwei Zeilen: Skill-Ordner, Argumente)
    marke.py ende <skill> <sitzung>    Endbefehl
    marke.py setze security-audit <sitzung> <feld> <wert>   Nachtrag `ausgabe` bzw. `arbeitskopie` (TF4 Spec § 4.2)

Die CLI antwortet auf stdout mit der Meldung (`Lauf-Marke <skill> gesetzt.` bzw. `beendet.`, danach höchstens eine Warnung oder
ein Hinweis) und Exit 0; jeder Fehler (ungültige ID, unbekannter Skill, nicht
schreibbarer Ordner) ist Exit 1 mit der Meldung auf stderr. Die neuen Fehler von `security-audit` (ungültiger Skill-Ordner,
ungültiges `setze`) sind Exit 2 (`Abgelehnt`). Nur Standardbibliothek, läuft unter `/usr/bin/python3` 3.9.

Eine Marke je Skill und Sitzung unter `<Zustandsordner>/marken/<session_id>/<skill>.json`. Letzte Aktivität ist die
mtime der Datei (`auffrischen` setzt sie per `os.utime`, ohne die Datei neu zu schreiben, damit ein paralleles
Auffrischen kein gerade gesetztes `ende` überschreibt). `start` zählt für das Alter nicht.
"""
from __future__ import annotations

import contextlib
import datetime
import json
import os
import re
import shlex
import sys
import tempfile
import time
import unicodedata

import hookbasis
from hookbasis import Blockiert, EingabeFehler

WORKFLOW_SKILLS = ("auto-feature", "pr-review-loop", "fix-findings", "feature-file", "security-audit")
MAX_ALTER_S = 48 * 3600       # so lange nach der letzten Aktivität gilt eine nicht beendete Marke als aktiv
AUFFRISCHEN_S = 60            # die mtime wird höchstens einmal in dieser Zeit neu gesetzt
QUELLEN = ("start", "once")   # Startbefehl oder Rückfall des `once`-Hooks (schwache Marke)
BEFEHL = '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py"'
SETZBARE_FELDER = ("ausgabe", "arbeitskopie")   # Nachtrag `setze` von `security-audit` (TF4 Spec § 4.2)
LAUF_ORDNER = re.compile(r"security-audit-[0-9a-f]{8}")   # `poc.py`: `<tmp>/security-audit-<lauf>/quelle`


class Abgelehnt(ValueError):
    """Neuer Fehler der CLI für `security-audit` (ungültiger Skill-Ordner, ungültiges `setze`): Exit 2 statt 1."""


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


def _ausgabe_wurzel() -> str:
    """realpath der Wurzel der Ausgabeordner: `$SECURITY_AUDIT_AUSGABE` (gesetzt und nicht leer, wie in `bericht.py`), sonst
    `~/.claude/security-reviews/`."""
    basis = os.environ.get("SECURITY_AUDIT_AUSGABE")
    return os.path.realpath(basis if basis else os.path.join(os.path.expanduser("~"), ".claude", "security-reviews"))


def _vergleichsform(pfad: str) -> str:
    """Pfad für den Vergleich ohne Groß-/Kleinschreibung und Unicode-Normalform: APFS (macOS) ist case- und
    normalisierungs-insensitiv, `realpath` gleicht beides nicht an (`.CLAUDE/Security-Reviews` ist derselbe Ordner)."""
    return unicodedata.normalize("NFC", pfad).casefold()


def _beschreibbarer_bereich(ordner: str):
    """Der Grund (Text), wenn `ordner` (realpath) dort liegt, wo das Modell oder das geprüfte Repo Dateien anlegt, sonst `None`:
    unter der Ausgabe-Wurzel (Write des Modells), unter `~/.claude/agent-stats/` (`agent-stats.py add`) oder unter einem Ordner
    `security-audit-<8 hex>` (Arbeitskopie, Inhalt des geprüften Repos). `SKILL.md` und `scripts/poc.py` weisen nichts aus. Der
    Vergleich ignoriert Groß-/Kleinschreibung (`_vergleichsform`); auf einem case-sensitiven Dateisystem lehnt er damit auch
    einen anderen Ordner ab, was hier nur ein Fehlalarm ist."""
    echt = _vergleichsform(ordner)
    for name, wurzel in (("dem Ausgabeordner", _ausgabe_wurzel()),
                         ("~/.claude/agent-stats/", os.path.realpath(os.path.join(os.path.expanduser("~"), ".claude", "agent-stats")))):
        if _echt_unter(echt, _vergleichsform(wurzel)):
            return name
    if any(LAUF_ORDNER.fullmatch(teil) for teil in echt.split(os.sep)):
        return "einer Arbeitskopie (security-audit-<lauf>)"
    return None


def _audit_startdaten(argumente: str, cwd: str) -> dict:
    """Startdaten von `security-audit`: erste Zeile = Skill-Ordner (realpath; muss `SKILL.md` und `scripts/poc.py` enthalten und darf nicht
    unter einem beschreibbaren Ort liegen, sonst `Abgelehnt`), die zweite Zeile = Argumente des Aufrufs; `dynamisch`, wenn eines ihrer Wörter genau so heißt (weitere Zeilen zählen nicht)."""
    erste, _trenner, rest = argumente.partition("\n")
    erste = erste.strip()
    if not erste:
        raise Abgelehnt("Skill-Ordner fehlt: die erste Datenzeile des Startbefehls ist leer.")
    ordner = os.path.realpath(os.path.join(cwd, erste))
    for datei in ("SKILL.md", os.path.join("scripts", "poc.py")):
        if not os.path.isfile(os.path.join(ordner, datei)):
            raise Abgelehnt(f"Skill-Ordner {ordner} ist kein Ordner von security-audit ({datei} fehlt).")
    ort = _beschreibbarer_bereich(ordner)
    if ort:
        raise Abgelehnt(f"Skill-Ordner {ordner} liegt unter {ort}: dort ist er beschreibbar, kein Ordner des Skills.")
    argumente_zeile = rest.partition("\n")[0]              # `dynamisch` gilt nur aus der zweiten Zeile (Spec § 4.1)
    try:
        woerter = shlex.split(argumente_zeile)
    except ValueError:
        woerter = argumente_zeile.split()
    return {"skill_ordner": ordner, "dynamisch": "dynamisch" in woerter, "ausgabe": None, "arbeitskopie": None}


def _startdaten(skill: str, argumente: str, cwd: str):
    """(daten, Warnung). `security-audit`: siehe `_audit_startdaten`. Sonst braucht nur `auto-feature` Startdaten: der ganze
    Argumenttext ohne Leerraum an den Enden ist der Pfad des Feature-Files, `~` am Anfang expandiert, ein relativer Pfad
    vom Arbeitsverzeichnis des Befehls aus absolut."""
    if skill == "security-audit":
        return _audit_startdaten(argumente, cwd), None
    text = argumente.strip()
    if skill != "auto-feature" or not text:
        return {}, None
    pfad = os.path.expanduser(text) if text == "~" or text.startswith("~/") else text
    pfad = os.path.abspath(os.path.join(cwd, pfad))
    warnung = None if os.path.isfile(pfad) else f"Warnung: Feature-File {pfad} nicht gefunden."
    return {"feature_file": pfad}, warnung


def _lehne_neustart_ab(skill: str, sitzung: str) -> None:
    """`Abgelehnt`, solange in der Sitzung eine Startmarke von `skill` läuft (`quelle` `start`, nicht beendet, höchstens 48 h
    alt). Der Startbefehl ist frei vor jeder Hook-Prüfung; ein zweiter Start überschriebe sonst mitten im Audit die Startdaten
    (`skill_ordner`, `dynamisch`). Weiter geht es nach dem Endbefehl, einem erneuten Skill-Aufruf (`beende_eigene`), nach 48 h
    oder über eine schwache Marke (`quelle` `once`)."""
    try:
        laufend = aktive_marke(skill, sitzung)
    except ValueError:
        return                              # unlesbare Marke gilt als kein Lauf (wie `_beende_datei`)
    if laufend is not None and laufend["quelle"] == "start":
        raise Abgelehnt(f"Lauf-Marke {skill} läuft schon in dieser Session (Start {laufend['start']}): kein zweiter Start mitten im "
                        f"Audit. Der laufende Audit endet mit seinem Endbefehl, auf Anweisung des Users.")


def starte(skill: str, sitzung: str, argumente: str, cwd: str) -> str:
    """Startbefehl: schreibt die Marke neu (`quelle` `start`, `ende` `null`) und beendet die Marken aller anderen
    Workflow-Skills der Sitzung, auch die schwachen. Liefert den Ausgabetext. Ein abgelehnter Start (`Abgelehnt`, nur
    `security-audit`) schreibt keine neue Marke und beendet nur eine schwache (`quelle` `once`), nie eine laufende Startmarke."""
    _pruefe(skill, sitzung)
    try:
        if skill == "security-audit":
            _lehne_neustart_ab(skill, sitzung)
        daten, warnung = _startdaten(skill, argumente, cwd)
    except Abgelehnt:
        # Der `once`-Hook hat auf demselben Aufruf schon eine schwache Marke angelegt; der Skilltext sagt „kein Start, keine Marke“,
        # und sie sperrte die Session bis zu 48 h. Eine LAUFENDE Startmarke (ein früherer Audit der Session) bleibt: Der Startbefehl
        # ist eine freie Form, ein fehlerhafter Start wäre sonst ein zweiter Ausweg aus dem Audit, am Endbefehl vorbei.
        with contextlib.suppress(OSError):
            _beende_datei(skill, sitzung, nur_schwache=True)
        raise
    _schreibe(skill, sitzung, _neue_marke(skill, sitzung, "start", daten))
    for anderer in WORKFLOW_SKILLS:
        if anderer != skill:
            _beende_datei(anderer, sitzung)
    zeilen = [f"Lauf-Marke {skill} gesetzt."]
    if warnung:
        zeilen.append(warnung)
    return "\n".join(zeilen)


def _echt_unter(pfad: str, wurzel: str) -> bool:
    """`pfad` liegt echt unter `wurzel` (nie gleich); beide sind realpaths."""
    return pfad != wurzel and os.path.commonpath([wurzel, pfad]) == wurzel


def _pruefe_ausgabe(wert: str) -> str:
    """realpath eines vorhandenen Ordners echt unter `$SECURITY_AUDIT_AUSGABE` (gesetzt und nicht leer, wie in `bericht.py`)
    bzw. `~/.claude/security-reviews/`; sonst `Abgelehnt`."""
    wurzel = _ausgabe_wurzel()
    echt = os.path.realpath(wert)
    if not os.path.isdir(echt) or not _echt_unter(echt, wurzel):
        raise Abgelehnt(f"ausgabe {wert!r} ist kein vorhandener Ordner echt unter {wurzel}.")
    return echt


def _pruefe_arbeitskopie(wert: str) -> str:
    """realpath eines vorhandenen Ordners `<realpath(tmp)>/security-audit-<8 hex>/quelle` (die Form von `poc.py`); sonst
    `Abgelehnt`."""
    echt = os.path.realpath(wert)
    lauf = os.path.dirname(echt)
    if not (os.path.isdir(echt) and os.path.basename(echt) == "quelle" and LAUF_ORDNER.fullmatch(os.path.basename(lauf))
            and os.path.dirname(lauf) == os.path.realpath(tempfile.gettempdir())):
        raise Abgelehnt(f"arbeitskopie {wert!r} ist kein vorhandener Ordner <Temp-Ordner>/security-audit-<8 hex>/quelle.")
    return echt


def setze(skill: str, sitzung: str, feld: str, wert: str) -> str:
    """Nachtrag `setze` (TF4 Spec § 4.2): trägt `ausgabe` oder `arbeitskopie` in die aktive Startmarke von `security-audit`
    ein (realpath des geprüften Werts), schreibt atomar und lässt die übrigen Felder. Jeder andere Fall ist `Abgelehnt`,
    die Marke bleibt unverändert; ein zweites `setze` desselben Felds überschreibt."""
    if skill != "security-audit":
        raise Abgelehnt(f"setze gibt es nur für security-audit, nicht für {skill!r}.")
    _pruefe_sitzung(sitzung)
    if feld not in SETZBARE_FELDER:
        raise Abgelehnt(f"setze kennt nur die Felder {', '.join(SETZBARE_FELDER)}, nicht {feld!r}.")
    try:
        aktiv = aktive_marke(skill, sitzung)
    except ValueError as fehler:
        raise Abgelehnt(f"Lauf-Marke security-audit nicht lesbar: {fehler}") from fehler
    if aktiv is None or aktiv["quelle"] != "start":
        raise Abgelehnt("keine aktive Startmarke security-audit: erst den Startbefehl aus Schritt 0 des Skills ausführen.")
    echt = _pruefe_ausgabe(wert) if feld == "ausgabe" else _pruefe_arbeitskopie(wert)
    aktiv["daten"] = {**(aktiv.get("daten") or {}), feld: echt}
    _schreibe(skill, sitzung, aktiv)
    return f"Lauf-Marke {skill}: {feld} gesetzt."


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
    """Rückfall des `once`-Hooks: Besteht keine Marke des Skills, schreibt er eine neue mit `quelle` `once` und `daten` `null`.
    Als vorhanden zählen eine aktive Marke (auch eine schwache, die nur wegen einer fremden Startmarke ruht) und eine
    beendete, die höchstens 48 h alt ist; fehlend, unlesbar oder älter als 48 h bleibt es beim Anlegen. Er beendet keine
    anderen Marken.

    Der `once`-Hook feuert bei jedem Werkzeugaufruf: `once: true` im Skill-Frontmatter wird nicht beachtet (gemessen,
    claude 2.1.337). Ohne die Ausnahme für beendete Marken legte jeder Aufruf nach dem Endbefehl sofort wieder eine schwache
    Marke an, und die Regeln des Skills griffen nach seinem Ende weiter. Ein erneuter Aufruf des Skills entfernt die beendete
    Marke (`entferne_beendete`), dann gilt der Rückfall wieder."""
    _pruefe(skill, sitzung)
    try:
        marke, mtime = _lies(skill, sitzung)
    except ValueError:
        marke, mtime = None, 0.0
    if marke is not None and (_laeuft(marke, mtime) or (marke["ende"] is not None and time.time() - mtime <= MAX_ALTER_S)):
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


def entferne_beendete(skill: str, sitzung: str) -> bool:
    """`skill`-Modus bei erneutem Aufruf desselben Skills: entfernt eine beendete Marke (`ende` gesetzt), damit der nächste
    `once` wieder eine schwache Marke anlegt; `True`, wenn sie entfernt wurde. Eine laufende, fehlende oder unlesbare Marke
    bleibt unberührt (`once` ersetzt eine unlesbare selbst)."""
    _pruefe(skill, sitzung)
    try:
        marke, _mtime = _lies(skill, sitzung)
    except ValueError:
        return False
    if marke is None or marke["ende"] is None:
        return False
    try:
        os.remove(_pfad(skill, sitzung))
    except OSError:
        return False
    return True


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
    """Der Startbefehl wie im Skilltext, mit echter `session_id`; bei `auto-feature` mit dem Feature-File als Heredoc, bei
    `security-audit` mit Skill-Ordner und Argumenten (genau vier Zeilen), die aus dem Skill zu übernehmen sind."""
    if skill == "auto-feature":
        return f"{BEFEHL} start auto-feature {sitzung} <<'NS_ARGUMENTE'\n<Pfad des Feature-Files>\nNS_ARGUMENTE"
    if skill == "security-audit":
        return (f"{BEFEHL} start security-audit {sitzung} <<'NS_ARGUMENTE'\n"
                "<Skill-Ordner: aus Schritt 0 von security-audit übernehmen>\n"
                "<Argumente: aus Schritt 0 von security-audit übernehmen>\nNS_ARGUMENTE")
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
            text = hookbasis.stdin_text() if skill in ("auto-feature", "security-audit") else ""
            print(starte(skill, sitzung, text, os.getcwd()))
        elif len(argv) == 3 and argv[0] == "ende":
            print(beende(argv[1], argv[2]))
        elif argv[:1] == ["setze"]:
            if len(argv) != 5:
                raise Abgelehnt("Aufruf: marke.py setze security-audit <sitzung> ausgabe|arbeitskopie '<pfad>'")
            print(setze(*argv[1:]))
        else:
            raise ValueError("Aufruf: marke.py start|ende <skill> <sitzung>")
    except Abgelehnt as fehler:
        print(f"marke.py: {fehler}", file=sys.stderr)
        return 2
    except (ValueError, OSError, EingabeFehler) as fehler:
        print(f"marke.py: {fehler}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
