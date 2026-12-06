"""Gemeinsame Audit-Regeln von `security-audit` für Hauptsession und Subagenten (TF4 Spec § 4.3, § 4.4).

Reine Prüffunktionen ohne Zustand: Sie bekommen Eingabe und `daten` der Lauf-Marke (`skill_ordner`, `ausgabe`, `arbeitskopie`)
und liefern `(regel, text)` bei einem Verstoß, sonst `None`. `text` ist der Rest der Meldung nach `<REGEL>: `
(`<was> (<Ort>). Stattdessen: <Ersatz>.`). Ob eine Audit-Marke aktiv ist, die Meldung am Ende und das fail-closed
`NS-HOOK` bei eigenen Fehlern entscheiden `hauptsession.py` und `subagent.py`; dieses Modul wird erst nach dem Fund einer aktiven
Marke importiert, damit ein Importfehler nur den Audit sperrt (Spec § 4.4, R1-K8).

Nur Standardbibliothek, läuft unter `/usr/bin/python3` 3.9.
"""
from __future__ import annotations

import os
import re

import marke

# NS-WERKZEUG: Werkzeuge der Hauptsession, die ein Audit braucht; alles andere ist gesperrt (Spec § 4.3 `audit-werkzeug`).
WERKZEUGE_HAUPT = frozenset({"Bash", "Monitor", "Read", "Grep", "Glob", "Write", "Edit", "MultiEdit", "Agent", "Task", "Skill",
                             "TodoWrite", "TaskCreate", "TaskUpdate", "TaskList", "TaskGet", "ToolSearch"})
PRAEFIX_HAUPT = ("mcp__ccd_turn__",)       # Aufgabenliste der App, keine Shell
WERKZEUGE_SUB = frozenset({"Read", "Grep", "Glob", "Bash", "Write", "Edit", "MultiEdit", "TodoWrite", "ToolSearch",
                           "SubagentHandback"})
NETZ_WERKZEUGE = frozenset({"WebFetch", "WebSearch"})
# Pfadteil `.env…` (außer `.env.example`) am Anfang, nach `/` oder in einer Klammer-Alternative (`{a,.env}`, `[…]`).
_ENV_MUSTER = re.compile(r"(?:^|[/{,\[(|])\.env(?!\.example(?:$|[/,}\])|]))")


def _text(wert) -> str | None:
    """Der Wert, wenn er ein nichtleerer String ist, sonst `None`."""
    return wert if isinstance(wert, str) and wert else None


def _echt(pfad: str, eingabe: dict) -> str:
    """realpath; ein relativer Pfad gilt vom `cwd` der Eingabe (sonst vom Hook-Prozess) aus."""
    basis = _text(eingabe.get("cwd")) or os.getcwd()
    return os.path.realpath(os.path.join(basis, pfad))


def _in_wurzel(pfad: str, wurzel: str) -> bool:
    """`pfad` ist `wurzel` oder liegt darunter (Grenze an `/`); beide sind realpaths."""
    return pfad == wurzel or pfad.startswith(wurzel.rstrip("/") + "/")


def _echt_unter(pfad: str, wurzel: str) -> bool:
    return pfad != wurzel and _in_wurzel(pfad, wurzel)


def _env_name(name: str) -> bool:
    """Beginnt der Name mit `.env` und ist nicht `.env.example`? (wie `gitkopie.py`: Secrets liest der Audit nie)"""
    return name.startswith(".env") and name != ".env.example"


# ---- NS-LESEN (Grundregel 4) -------------------------------------------------------------------------------------

def wurzeln(daten: dict, eingabe: dict) -> list:
    """Lese-Wurzeln als realpaths: `arbeitskopie` und `ausgabe` (sobald gesetzt), `<skill_ordner>/references`, die Datei
    `<skill_ordner>/SKILL.md` und `<dirname(transcript_path)>/<session_id>/tool-results` (die CLI legt große Werkzeugausgaben
    dort ab und verlangt ein Read). Ein Eintrag ist ein Ordner oder die eine Datei."""
    ergebnis = []
    for feld in ("arbeitskopie", "ausgabe"):
        pfad = _text((daten or {}).get(feld))
        if pfad:
            ergebnis.append(os.path.realpath(pfad))
    skill = _text((daten or {}).get("skill_ordner"))
    if skill:
        ergebnis.append(os.path.realpath(os.path.join(skill, "references")))
        ergebnis.append(os.path.realpath(os.path.join(skill, "SKILL.md")))
    transkript, sitzung = _text(eingabe.get("transcript_path")), _text(eingabe.get("session_id"))
    if transkript and sitzung:
        ergebnis.append(os.path.realpath(os.path.join(os.path.dirname(transkript), sitzung, "tool-results")))
    return ergebnis


def _muster_verstoss(muster: str, feld: str) -> str | None:
    """Pfadmuster (Glob `pattern`, Grep `glob`): `..`, absoluter Pfad oder `~` umgehen `path`, ein `.env…`-Teil liest Secrets."""
    teile = re.split(r"[/\\]", muster)
    if muster.startswith(("/", "\\", "~")) or ".." in teile:
        return f"Pfadmuster {muster!r} verlässt den Suchpfad ({feld})"
    if _ENV_MUSTER.search(muster):
        return f"Pfadmuster {muster!r} trifft `.env`-Dateien ({feld})"
    return None


def pruefe_lesen(eingabe: dict, daten: dict):
    """NS-LESEN für Read (`file_path`), Grep und Glob (`path`, immer gesetzt)."""
    werkzeug = eingabe.get("tool_input") or {}
    name = eingabe.get("tool_name")
    feld = "file_path" if name == "Read" else "path"
    erlaubt = wurzeln(daten, eingabe)
    ersatz = "nur unter " + ", ".join(erlaubt) + " lesen, Grep und Glob immer mit `path`"
    pfad = _text(werkzeug.get(feld))
    if pfad is None:
        return "NS-LESEN", f"{feld} fehlt ({feld}). Stattdessen: {ersatz}."
    echt = _echt(pfad, eingabe)
    if not any(_in_wurzel(echt, wurzel) for wurzel in erlaubt):
        return "NS-LESEN", f"Lesen außerhalb der erlaubten Wurzeln: {echt} ({feld}). Stattdessen: {ersatz}."
    if _env_name(os.path.basename(pfad.rstrip("/"))) or _env_name(os.path.basename(echt)):
        return "NS-LESEN", (f".env-Datei {echt} ({feld}). Stattdessen: Secrets nie lesen; `.env.example` zeigt die Schlüssel.")
    schluessel = {"Glob": "pattern", "Grep": "glob"}.get(name)     # Greps `pattern` ist ein Inhalts-Regex und bleibt ungeprüft
    muster = werkzeug.get(schluessel) if schluessel else None
    if isinstance(muster, str):
        grund = _muster_verstoss(muster, schluessel)
        if grund:
            return "NS-LESEN", f"{grund}. Stattdessen: ein Muster ohne `..`, absolute Pfade und `.env…` unter `path`."
    return None


# ---- NS-AUSGABE, NS-TYP, NS-NETZ, NS-WERKZEUG --------------------------------------------------------------------

def pruefe_schreiben(pfad, daten: dict, eingabe: dict | None = None):
    """NS-AUSGABE: das Ziel muss (nach realpath) echt unter `daten.ausgabe` liegen."""
    ersatz = "Write nur im Ausgabeordner; vorher `setze … ausgabe` (Schritt 1 von `security-audit`)"
    ausgabe = _text((daten or {}).get("ausgabe"))
    ziel = _text(pfad)
    if ziel is None:
        return "NS-AUSGABE", f"Schreibziel fehlt (file_path). Stattdessen: {ersatz}."
    if ausgabe is None:
        return "NS-AUSGABE", f"Schreiben vor `setze ausgabe` (file_path). Stattdessen: {ersatz}."
    echt = _echt(ziel, eingabe or {})
    if not _echt_unter(echt, os.path.realpath(ausgabe)):
        return "NS-AUSGABE", f"Schreiben außerhalb des Ausgabeordners: {echt} (file_path). Stattdessen: {ersatz}."
    return None


def pruefe_agent(tool_input: dict):
    """NS-TYP: nur `opus-xhigh`, ohne `isolation` (`worktree` legte einen Worktree im geprüften Repo an, `remote` liefe in
    der Cloud)."""
    typ = tool_input.get("subagent_type")
    ersatz = "nur `opus-xhigh` ohne `isolation`; fehlt der Typ, den Audit abbrechen"
    if typ != "opus-xhigh":
        return "NS-TYP", f"Agent-Typ {typ!r} (subagent_type). Stattdessen: {ersatz}."
    if tool_input.get("isolation") not in (None, ""):
        return "NS-TYP", f"Agent mit isolation {tool_input['isolation']!r} (isolation). Stattdessen: {ersatz}."
    return None


def pruefe_netz(tool_name) -> tuple:
    """NS-NETZ für `WebFetch` und `WebSearch`: im Audit immer gesperrt."""
    return "NS-NETZ", (f"Netzwerkzeug {tool_name} ({tool_name}). Stattdessen: kein Netz im Audit; Wissen steht in `references/`, "
                       "was fehlt, als Lücke im Bericht nennen.")


def pruefe_werkzeug(tool_name, tool_input: dict, rolle: str):
    """NS-WERKZEUG (`rolle` `haupt` oder `sub`): nur die Werkzeuge des Audits; `Skill` nur mit einem der fünf Workflow-Skills
    (ein anderer liefe als Subagent ohne Audit-Hooks); Netzwerkzeuge melden `NS-NETZ`."""
    if tool_name in NETZ_WERKZEUGE:
        return pruefe_netz(tool_name)
    if rolle == "sub":
        frei = tool_name in WERKZEUGE_SUB
    else:
        frei = tool_name in WERKZEUGE_HAUPT or (isinstance(tool_name, str) and tool_name.startswith(PRAEFIX_HAUPT))
        if frei and tool_name == "Skill":
            frei = (tool_input or {}).get("skill") in marke.WORKFLOW_SKILLS
    if frei:
        return None
    erlaubt = "Bash, Read, Grep, Glob, Write und die Aufgabenliste" if rolle == "haupt" else "Read, Grep, Glob, Bash und Write"
    return "NS-WERKZEUG", f"Werkzeug {tool_name!r} (tool_name). Stattdessen: im Audit nur {erlaubt}."
