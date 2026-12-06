"""Einstieg der Skill-Hooks der Hauptsession (TF2 Spec § 4.3): `hauptsession.py <skill> <modus>`, Hook-JSON auf stdin.

Skills: `auto-feature`, `pr-review-loop`, `fix-findings`, `feature-file` (und `security-audit` ab TF4). Modi: `bash`,
`agent`, `edit` (Prüfer des Skills), `skill` und `once` (Lauf-Marke, `marke.py`). Exit 2 + stderr sperrt den Aufruf, Exit 0
ohne Ausgabe trifft keine Entscheidung, Exit 0 + `{"systemMessage": "NS-HOOK: …"}` ist ein Fehler ohne Sperre.
Nur Standardbibliothek, läuft unter `/usr/bin/python3` 3.9.

Ablauf: Eingabe lesen; Eingaben mit `agent_id` (Subagenten) enden sofort mit Exit 0; `once` und `skill` arbeiten nur an
der Marke; sonst die aktive Marke des Skills suchen (keine: Exit 0), ihre Aktivität auffrischen und die Prüfer des Skills
für den Modus laufen lassen. Ein Verstoß ist Exit 2 mit `NS-<REGEL>: <was> (<Ort>). Stattdessen: <Ersatz>.` und dem
Ausweg für eine Session, in der kein Lauf läuft.

Fehler vor dem Fund einer aktiven Marke lassen den Aufruf durch (Exit 0 mit `NS-HOOK`-Meldung und Log). Mit aktiver Marke
sperrt `agent` bei jedem eigenen Fehler (ein kaputter Hook ließe sonst die Rollenregel still aus), `edit` nie; `once` und
`skill` enden immer mit Exit 0, `once` ohne jede Ausgabe (nur dann gilt der Hook als erfolgreich und wird entfernt).
"""
from __future__ import annotations

import ast
import collections
import os
import re
import sys

import hookbasis
import marke
from hookbasis import Blockiert, GitLaeufer

# `art` ist `block` (Verstoß, Exit 2) oder `frage` (Rückfrage). `regel` ist die volle ID (`NS-ROLLE`), `text` der Rest
# der Meldung: `<was> (<Ort>). Stattdessen: <Ersatz>.`
Ergebnis = collections.namedtuple("Ergebnis", "art regel text")
# Was ein Prüfer außer der Eingabe braucht: Skill, Modus, Sitzung, die aktive Marke und den git-Läufer mit Zeitbudget.
Kontext = collections.namedtuple("Kontext", "skill modus sitzung marke laeufer")

MODI = ("bash", "agent", "edit", "skill", "once")
# Modi mit Prüfern je Skill (Spec § 4.1); `skill` und `once` hängen nur an der Marke.
PRUEFMODI = {
    "auto-feature": ("bash", "agent", "edit"),
    "pr-review-loop": ("bash", "agent", "edit"),
    "fix-findings": ("bash", "agent"),
    "feature-file": ("bash",),
}
FAIL_CLOSED = ("agent",)        # Modi, die mit aktiver Marke bei einem eigenen Fehler sperren (`bash` ergänzt Task 4)


def _kein_pruefer(eingabe: dict, kontext: Kontext) -> list:
    return []


# ---- NS-ROLLE: Agent-Aufrufe (Spec § 4.5) ----------------------------------------------------------------------

STATISTIK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "agent-stats.py")
# Welche Präfix-Arten je Skill gelten: `TF` (TF-Nummer), `PR` (PR-Nummer), `audit`.
PRAEFIX_ARTEN = {"auto-feature": ("TF",), "pr-review-loop": ("PR",), "fix-findings": ("PR", "audit")}
_STATISTIK_WERTE: dict = {}


def _statistik_werte() -> tuple:
    """`(PRAEFIX, ROLLEN)` aus `agent-stats.py`, per `ast` gelesen (die Datei muss unter `/usr/bin/python3` 3.9 nicht
    lauffähig sein). `PRAEFIX` ist ein `re.compile("<muster>", …)`-Aufruf; `re.I` setzt der Hook fest."""
    if not _STATISTIK_WERTE:
        with open(STATISTIK, encoding="utf-8") as datei:
            baum = ast.parse(datei.read())
        zuweisungen = {ziel.id: knoten.value for knoten in baum.body if isinstance(knoten, ast.Assign)
                       for ziel in knoten.targets if isinstance(ziel, ast.Name)}
        muster = ast.literal_eval(zuweisungen["PRAEFIX"].args[0])
        rollen = ast.literal_eval(zuweisungen["ROLLEN"])
        _STATISTIK_WERTE["werte"] = (re.compile(muster, re.I), tuple(rollen))
    return _STATISTIK_WERTE["werte"]


def _praefix_art(treffer) -> str:
    wort = treffer.group(1)
    if treffer.group(2) is not None:
        return "PR"
    return "audit" if wort.lower() == "audit" else wort[:2].upper()


def _modell_verstoss(werkzeug: dict) -> str:
    """Passt `model` zu `subagent_type` (fehlt er, gilt `general-purpose`)? Sonst die Beschreibung des Fehlers."""
    typ = werkzeug.get("subagent_type") or "general-purpose"
    modell = werkzeug.get("model")
    for vorsilbe, soll in (("opus-", "opus"), ("sonnet-", "sonnet")):
        if typ.startswith(vorsilbe):
            return "" if modell == soll else f"subagent_type {typ} braucht model \"{soll}\", gesetzt ist {modell!r}"
    if typ == "general-purpose":
        return "" if isinstance(modell, str) and modell else "general-purpose braucht ein gesetztes model"
    return ""


def pruefe_agent(eingabe: dict, kontext: Kontext) -> list:
    """`NS-ROLLE`: Präfix der Beschreibung (Art je Skill), Rolle aus `ROLLEN`, Modell zum Agententyp."""
    werkzeug = eingabe.get("tool_input", {})
    beschreibung = werkzeug.get("description")
    praefix, rollen = _statistik_werte()
    ergebnisse = []
    treffer = praefix.match(beschreibung)           # kein String: TypeError, mit Marke gesperrt (`NS-HOOK`)
    arten = PRAEFIX_ARTEN[kontext.skill]
    if treffer is None or _praefix_art(treffer) not in arten:
        erlaubt = " oder ".join({"TF": "`TF<n> `", "PR": "`PR<n> `", "audit": "`audit `"}[a] for a in arten)
        ergebnisse.append(Ergebnis(
            "block", "NS-ROLLE",
            f"Agent-Beschreibung {beschreibung!r} ohne passendes Präfix (description). "
            f"Stattdessen: {erlaubt}, Rolle und Rest voranstellen (z. B. {_BEISPIELE[arten[0]]})."))
    else:
        rolle = treffer.group(3).split()[0]
        if rolle not in rollen:
            ergebnisse.append(Ergebnis(
                "block", "NS-ROLLE",
                f"Rolle {rolle!r} steht nicht in ROLLEN von agent-stats.py (description). "
                f"Stattdessen: eine Rolle aus ROLLEN als erstes Wort nach dem Präfix ({', '.join(rollen)})."))
    verstoss = _modell_verstoss(werkzeug)
    if verstoss:
        ergebnisse.append(Ergebnis(
            "block", "NS-ROLLE",
            f"Agent mit unpassendem Modell: {verstoss} (model). "
            "Stattdessen: bei opus-*/sonnet-* model \"opus\"/\"sonnet\" setzen, bei general-purpose ein model angeben."))
    return ergebnisse


_BEISPIELE = {"TF": "`TF2 Impl T1`", "PR": "`PR12 Review R1 Tests`", "audit": "`audit Fix R1`"}

# (skill, modus) -> Prüfer(eingabe, kontext) -> Liste von `Ergebnis`; die Tasks 3–5 ersetzen die leeren Einträge.
PRUEFER = {(skill, modus): _kein_pruefer for skill, modi in PRUEFMODI.items() for modus in modi}
for _skill in PRAEFIX_ARTEN:
    PRUEFER[(_skill, "agent")] = pruefe_agent


def ausweg(skill: str, sitzung: str) -> str:
    """Ende jeder Meldung: der Weg heraus, wenn gar kein Lauf läuft (Skill nur gelesen, Lauf beendet)."""
    return (f"Läuft kein {skill}-Lauf (Skill nur gelesen oder Lauf beendet): "
            f"`{marke.endbefehl(skill, sitzung)}`.")


def _melde(text: str) -> None:
    print(text, file=sys.stderr)


def _pruefe(skill: str, modus: str, eingabe: dict, kontext: Kontext) -> list:
    """Ergebnisse des Prüfers. Eine Regelsperre, die der Prüfer als `Blockiert` wirft (z. B. `NS-MARKE` aus
    `marke.verlange_daten`), zählt als Verstoß; `NS-HOOK` ist ein eigener Fehler und geht an `_fehler`."""
    pruefer = PRUEFER.get((skill, modus))
    if pruefer is None:
        return []
    try:
        return list(pruefer(eingabe, kontext))
    except Blockiert as block:
        if block.regel == "NS-HOOK":
            raise
        return [Ergebnis("block", block.regel, block.text)]


def _lauf(skill: str, modus: str, zustand: dict) -> int:
    eingabe = hookbasis.lies_eingabe(hookbasis.stdin_text())
    if eingabe.get("agent_id") is not None:
        return 0
    sitzung = marke.sitzung_aus(eingabe)
    if modus == "once":
        marke.once(skill, sitzung)
        return 0
    if modus == "skill":
        if eingabe.get("tool_input", {}).get("skill") == "security-audit":
            marke.beende_eigene(skill, sitzung)
        return 0
    lauf_marke = marke.aktive_marke(skill, sitzung)
    if lauf_marke is None:
        return 0
    zustand["sitzung"] = sitzung                # ab hier gilt der Lauf als festgestellt (Fehlerverhalten)
    marke.auffrischen(skill, sitzung)
    ergebnisse = _pruefe(skill, modus, eingabe, Kontext(skill, modus, sitzung, lauf_marke, GitLaeufer()))
    verstoesse = [e for e in ergebnisse if e.art == "block"]
    if verstoesse:
        _melde("\n".join(f"{e.regel}: {e.text}" for e in verstoesse) + " " + ausweg(skill, sitzung))
        return 2
    return 0                                    # Rückfragen (`frage`) gibt Task 4 aus


def _fehler(skill: str, modus: str, fehler: Exception, zustand: dict) -> int:
    art = hookbasis.fehler_art(fehler)
    sitzung = zustand.get("sitzung")
    if modus == "once":
        hookbasis.fehler_loggen(f"once: Lauf-Marke {skill} nicht angelegt ({art}).")
        return 0
    if sitzung is not None and modus in FAIL_CLOSED:
        eigener = isinstance(fehler, Blockiert) and fehler.regel == "NS-HOOK"
        _melde(f"{fehler if eigener else hookbasis.hook_fehler(art)} {ausweg(skill, sitzung)}")
        return 2
    hookbasis.fehler_melden(f"{modus}: Prüfung fehlgeschlagen ({art}); die Prüfung entfällt, der Aufruf läuft weiter.")
    return 0


def main(argv: list) -> int:
    if len(argv) != 2 or argv[0] not in marke.WORKFLOW_SKILLS or argv[1] not in MODI:
        hookbasis.fehler_melden(f"hauptsession.py: unbekannte Argumente {' '.join(argv)!r}; die Prüfung entfällt.")
        return 0
    skill, modus = argv
    zustand: dict = {}
    try:
        return _lauf(skill, modus, zustand)
    except Exception as fehler:
        return _fehler(skill, modus, fehler, zustand)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
