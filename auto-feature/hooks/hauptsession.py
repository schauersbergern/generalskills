"""Einstieg der Skill-Hooks der Hauptsession (TF2 Spec § 4.3): `hauptsession.py <skill> <modus>`, Hook-JSON auf stdin.

Skills: `auto-feature`, `pr-review-loop`, `fix-findings`, `feature-file` (und `security-audit` ab TF4). Modi: `bash`,
`agent`, `edit` (Prüfer des Skills), `skill` und `once` (Lauf-Marke, `marke.py`). Exit 2 + stderr sperrt den Aufruf, Exit 0
ohne Ausgabe trifft keine Entscheidung, Exit 0 + `{"systemMessage": "NS-HOOK: …"}` ist ein Fehler ohne Sperre.
Nur Standardbibliothek, läuft unter `/usr/bin/python3` 3.9.

Ablauf: Eingabe lesen; Eingaben mit `agent_id` (Subagenten) enden sofort mit Exit 0; ein Start- oder Endbefehl der Lauf-Marke
(`bash`, genau die Formen aus Spec § 4.2) ist vor jeder anderen Prüfung frei; `once` und `skill` arbeiten nur an der
Marke; sonst die aktive Marke des Skills suchen (keine: Exit 0), ihre Aktivität auffrischen und die Prüfer des Skills
für den Modus laufen lassen. Ein Verstoß ist Exit 2 mit `NS-<REGEL>: <was> (<Ort>). Stattdessen: <Ersatz>.` und dem
Ausweg für eine Session, in der kein Lauf läuft. Eine Rückfrage (und kein Verstoß) ist Exit 0 mit der `ask`-Entscheidung
auf stdout.

Fehler vor dem Fund einer aktiven Marke lassen den Aufruf durch (Exit 0 mit `NS-HOOK`-Meldung und Log). Mit aktiver Marke
sperrt `agent` bei jedem eigenen Fehler (ein kaputter Hook ließe sonst die Rollenregel still aus), `bash` nur, wenn der
Befehl ein Regelwort enthält (`REGELWORT_BASH`), `edit` nie; `once` und `skill` enden immer mit Exit 0, `once` ohne jede
Ausgabe (nur dann gilt der Hook als erfolgreich und wird entfernt).
"""
from __future__ import annotations

import ast
import collections
import json
import os
import re
import sys

import hookbasis
import marke
import shellzerlegung
import subagent                     # nur die Zerlegung von git-Aufrufen (`_git_aufruf`, `_wirksam`, `_git_umgebung`)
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
FAIL_CLOSED = ("agent",)        # Modi, die mit aktiver Marke bei jedem eigenen Fehler sperren; `bash` nur mit Regelwort:
# Ein Befehl ohne eines dieser Wörter (`git`, `gh`, `tee`, `sed`, ein Umleitungsoperator) berührt keine Regel eines Skills.
REGELWORT_BASH = re.compile(r"\b(?:git|gh|tee|sed)\b|>", re.I)
MARKE_PFAD = ".claude/skills/auto-feature/hooks/marke.py"


# ---- Start und Ende der Lauf-Marke sind immer frei (Spec § 4.3 Punkt 2) ------------------------------------------------

def ist_start_oder_ende(befehl: str) -> bool:
    """Genau ein Start- oder Endbefehl aus Spec § 4.2: `<python> <marke.py> start|ende <skill> <session_id>`, mit dem Pfad als
    `"$HOME/…"`, `~/…` oder ausgeschrieben; Startbefehle mit angehängtem ` </dev/null`; `auto-feature` im Heredoc (genau drei
    Zeilen, die zweite ist der Argumenttext, die dritte `NS_ARGUMENTE`). Alles andere, auch jede Folgezeile, ist keiner."""
    home = os.path.expanduser("~")
    pfade = "|".join(re.escape(p) for p in (f'"$HOME/{MARKE_PFAD}"', f"~/{MARKE_PFAD}", f"{home}/{MARKE_PFAD}",
                                              f'"{home}/{MARKE_PFAD}"'))
    kopf = f"/usr/bin/python3 (?:{pfade})"
    ident = "(?:" + "|".join(marke.WORKFLOW_SKILLS) + ") [A-Za-z0-9_-]+"
    return (re.fullmatch(f"{kopf} (?:start|ende) {ident}(?: </dev/null)?", befehl) is not None
            or re.fullmatch(f"{kopf} start auto-feature [A-Za-z0-9_-]+ <<'NS_ARGUMENTE'\n[^\n]*\nNS_ARGUMENTE", befehl) is not None)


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

# ---- Schreibziele (Spec § 4.4) ---------------------------------------------------------------------------------

DEV_FD = re.compile(r"/dev/fd/\d+")
NIE_GESCHUETZT = ("/dev/null", "/dev/stdout", "/dev/stderr")


def _tee_ziele(befehl) -> list:
    """`tee`: jedes Nicht-Options-Argument (nach `--` alle) ist eine Datei. Liefert `(Wert, Wortlaut)`."""
    ziele, nur_dateien = [], False
    for wert, roh in zip(befehl.args, befehl.args_roh):
        if not nur_dateien and roh == "--":
            nur_dateien = True
        elif nur_dateien or not roh.startswith("-"):
            ziele.append((wert, roh))
    return ziele


def _sed_ziele(befehl) -> list:
    """`sed -i`, `-i<suffix>`, `--in-place[=…]` (auch gebündelt, `-Ei`): die Dateiargumente. Ohne `-e`/`-f` ist das
    erste Nicht-Options-Argument das Skript, mit `-e`/`-f` sind es alle. Die BSD-Form `-i ''` verbraucht ihren leeren
    Suffix. Ohne `-i` schreibt `sed` keine Datei."""
    args = list(zip(befehl.args, befehl.args_roh))
    in_place = skript_option = False
    positional, i = [], 0
    while i < len(args):
        wert, roh = args[i]
        i += 1
        if roh == "--":
            positional += args[i:]
            break
        if roh.startswith("--"):
            name, gleich, _wert = roh[2:].partition("=")
            if name and "in-place".startswith(name):
                in_place = True
            elif name and ("expression".startswith(name) or "file".startswith(name)):
                skript_option = True
                i += 0 if gleich else 1             # `--expression SKRIPT`: das Argument folgt getrennt
            elif name and "line-length".startswith(name):
                i += 0 if gleich else 1
        elif roh.startswith("-") and len(roh) > 1:
            for stelle, zeichen in enumerate(roh[1:], 1):
                am_ende = stelle == len(roh) - 1
                if zeichen == "i":                  # der Rest des Bündels ist der Suffix
                    in_place = True
                    if am_ende and i < len(args) and args[i][1] == "":
                        i += 1                      # BSD: `-i ''`
                    break
                if zeichen in "efl":                # der Rest des Bündels oder das nächste Argument gehört dazu
                    skript_option = skript_option or zeichen != "l"
                    i += 1 if am_ende else 0
                    break
        else:
            positional.append((wert, roh))
    if not in_place:
        return []
    return positional if skript_option else positional[1:]


def _aufgeloest(wert, verz):
    """Absoluter Pfad des Ziels (relativ zum wirksamen Verzeichnis); None = nicht bestimmbar (Variable ohne Wert,
    Glob, Substitution, unbekanntes Verzeichnis)."""
    if wert is None or shellzerlegung.hat_glob(wert):
        return None
    if not os.path.isabs(wert):
        if verz is None:
            return None
        wert = os.path.join(verz, wert)
    return os.path.normpath(wert)


def schreibziele(befehl, eingabe: dict) -> list:
    """Schreibziele eines Befehls als `(Ziel, Wortlaut)`: die Ziele seiner Ausgabe-Umleitungen, bei `tee` jede Datei, bei
    `sed -i` jede Dateiangabe. `Ziel` ist der absolute Pfad oder None (nicht bestimmbar), `Wortlaut` der Text nach der
    Quote-Entfernung. Nie geschützt und darum nicht enthalten sind `/dev/null`, `/dev/stdout`, `/dev/stderr`,
    `/dev/fd/<n>` und Ziele unter einer Temp-Wurzel (`hookbasis.ist_temp`, `NS_HOOK_ECHT` hat Vorrang)."""
    kandidaten = [(ziel, roh) for _operator, ziel, roh in befehl.umleitungen]
    if befehl.name == "tee":
        kandidaten += _tee_ziele(befehl)
    elif befehl.name == "sed":
        kandidaten += _sed_ziele(befehl)
    ziele = []
    for wert, roh in kandidaten:
        pfad = _aufgeloest(wert, befehl.verz)
        if pfad is not None and (pfad in NIE_GESCHUETZT or DEV_FD.fullmatch(pfad) or hookbasis.ist_temp(pfad, eingabe)):
            continue
        ziele.append((pfad, roh))
    return ziele


# ---- NS-CODE: auto-feature schreibt in der Hauptsession keinen Code (Spec § 4.6) ----------------------------------

CODE_ENDUNG = re.compile(r"\.(?:ts|tsx|mts|cts|js|jsx|mjs|cjs|py|go|rb|java|kt|rs|cs|php|swift)", re.I)
ERSATZ_CODE = "Code schreibt ein Implementierer-Subagent (Plan-Task oder Fix)"


def ist_code(text: str) -> bool:
    return CODE_ENDUNG.fullmatch(os.path.splitext(text)[1]) is not None


def _anzeige(wortlaut: str) -> str:
    """Wortlaut ohne die Marken der Substitutionen (private Zeichen) für die Meldung."""
    return shellzerlegung.MARKE.sub("$(…)", wortlaut)


def pruefe_code_edit(eingabe: dict, kontext: Kontext) -> list:
    """`NS-CODE` für Edit/Write/MultiEdit (`file_path`) und NotebookEdit (`notebook_path`) auf eine Code-Datei außerhalb
    der Temp-Wurzeln. Ein Pfad, der kein String ist, wirft (`edit` meldet das nur, Spec § 4.3 Punkt 7)."""
    werkzeug = eingabe.get("tool_input", {})
    ergebnisse = []
    for feld in ("file_path", "notebook_path"):
        if feld not in werkzeug:
            continue
        pfad = werkzeug[feld]
        if not isinstance(pfad, str):
            raise hookbasis.EingabeFehler(f"{feld} ist kein String")
        if not ist_code(pfad):
            continue
        absolut = pfad if os.path.isabs(pfad) else os.path.join(hookbasis.start_verzeichnis(eingabe), pfad)
        if not hookbasis.ist_temp(absolut, eingabe):
            ergebnisse.append(Ergebnis(
                "block", "NS-CODE",
                f"Die Hauptsession schreibt keinen Code: {eingabe.get('tool_name') or 'Schreiben'} auf {pfad!r} ({feld}). "
                f"Stattdessen: {ERSATZ_CODE}."))
    return ergebnisse


def pruefe_code_bash(eingabe: dict, kontext: Kontext) -> list:
    """`NS-CODE` für Bash: ein Schreibziel (Umleitung, `tee`, `sed -i`) mit Code-Endung außerhalb der Temp-Wurzeln, oder ein
    nicht bestimmbares Ziel, dessen Wortlaut auf eine Code-Endung endet. Ein nicht zerlegbarer Befehl wirft."""
    befehl = eingabe.get("tool_input", {}).get("command")
    if not isinstance(befehl, str):
        raise hookbasis.EingabeFehler("command ist kein String")
    befehle = shellzerlegung.zerlege(befehl, hookbasis.start_verzeichnis(eingabe), dict(os.environ))
    ergebnisse = []
    for b in befehle:
        for ziel, wortlaut in schreibziele(b, eingabe):
            if not ist_code(wortlaut if ziel is None else ziel):
                continue
            was = "Schreibziel" if ziel is not None else "nicht bestimmbares Schreibziel"
            ergebnisse.append(Ergebnis(
                "block", "NS-CODE",
                f"Die Hauptsession schreibt keinen Code: {was} {_anzeige(wortlaut)!r} mit Code-Endung (command). "
                f"Stattdessen: {ERSATZ_CODE}."))
    return ergebnisse


# ---- NS-NURLESEN: pr-review-loop hält die Hauptsession lesend (Spec § 4.7) --------------------------------------------

ERSATZ_SCHREIBEN = ("nur lesen und Befunde in der Review-Meldung nennen; frei sind `~/.claude/agent-stats/`, Temp-Ordner "
                    "(Scratchpad, `mktemp -d`) und der Memory-Ordner des Projekts")
LESE_GIT = frozenset("status diff log show fetch rev-parse rev-list cat-file ls-remote ls-files ls-tree merge-base blame grep "
                     "describe shortlog name-rev for-each-ref show-ref diff-tree range-diff cherry check-ignore check-attr "
                     "count-objects var version help".split())
ERSATZ_GIT = ("nur lesende git-Befehle (status, diff, log, show, fetch, rev-parse …, `git worktree add --detach "
              "<Scratchpad-Pfad> <sha>`); Änderungen macht der Fixer-Thread; ein Wegwerf-Repo unter `mktemp -d` ist frei")
ERSATZ_GH = ("nur lesende gh-Befehle (`pr view|diff|checks|list|status`, `run view|list|watch`, `issue view|list`, `repo view`, "
             "`search …`, `auth status`, `release view|list`, `api` ohne `-X`, `-f`, `-F`, `--input`); ein Merge nur auf Befehl "
             "des Users nach dem Endbefehl")
GH_FREI = frozenset({("pr", "view"), ("pr", "diff"), ("pr", "checks"), ("pr", "list"), ("pr", "status"), ("run", "view"),
                     ("run", "list"), ("run", "watch"), ("issue", "view"), ("issue", "list"), ("repo", "view"),
                     ("auth", "status"), ("release", "view"), ("release", "list")})
GH_FRAGE = frozenset({("pr", "review"), ("pr", "comment")})
AUSGABE_GIT = frozenset({"diff", "log", "show", "diff-tree", "range-diff"})      # nehmen `--output=<datei>`
BRANCH_LANG = frozenset({"--all", "--remotes", "--verbose", "--list", "--show-current", "--contains", "--no-contains",
                         "--merged", "--no-merged", "--points-at"})
BRANCH_LISTE = frozenset({"--list", "--contains", "--no-contains", "--merged", "--no-merged", "--points-at"})


def _schreiben_frei(pfad: str, eingabe: dict) -> bool:
    """Frei sind Temp-Ziele, `~/.claude/agent-stats/` und der Memory-Ordner des Projekts (`<dirname(transcript_path)>/memory`),
    jeweils nach `realpath` (ein Link aus der Statistik ins Repo zählt nicht, `..` auch nicht)."""
    if hookbasis.ist_temp(pfad, eingabe):
        return True
    wurzeln = [os.path.join(os.path.expanduser("~"), ".claude", "agent-stats")]
    transcript = eingabe.get("transcript_path")
    if isinstance(transcript, str) and os.path.isabs(transcript):          # relativ läge `memory/` im Arbeitsverzeichnis
        wurzeln.append(os.path.join(os.path.dirname(transcript), "memory"))
    return hookbasis.unter(pfad, [os.path.realpath(w) for w in wurzeln])


def pruefe_nurlesen_edit(eingabe: dict, kontext: Kontext) -> list:
    """`NS-NURLESEN` für Edit/Write/MultiEdit (`file_path`) und NotebookEdit (`notebook_path`). Ein Pfad, der kein String ist,
    wirft (`edit` meldet das nur, Spec § 4.3 Punkt 7)."""
    werkzeug = eingabe.get("tool_input", {})
    ergebnisse = []
    for feld in ("file_path", "notebook_path"):
        if feld not in werkzeug:
            continue
        pfad = werkzeug[feld]
        if not isinstance(pfad, str):
            raise hookbasis.EingabeFehler(f"{feld} ist kein String")
        absolut = pfad if os.path.isabs(pfad) else os.path.join(hookbasis.start_verzeichnis(eingabe), pfad)
        if not _schreiben_frei(absolut, eingabe):
            ergebnisse.append(Ergebnis(
                "block", "NS-NURLESEN",
                f"Der Reviewer-Thread ändert keine Dateien: {eingabe.get('tool_name') or 'Schreiben'} auf {pfad!r} ({feld}). "
                f"Stattdessen: {ERSATZ_SCHREIBEN}."))
    return ergebnisse


def _nur_kurz(arg: str, buchstaben: str) -> bool:
    return set(arg[1:]) <= set(buchstaben)


def _branch_liest(rest: list) -> bool:
    """Nur Lese-Optionen; ein Argument ist nur im Listen-Modus ein Muster oder Commit, sonst legte es einen Branch an."""
    liste = positional = nach_doppelstrich = False
    for arg in rest:
        if nach_doppelstrich or not arg.startswith("-"):
            positional = True
        elif arg == "--":
            nach_doppelstrich = True
        elif arg.startswith("--"):
            name = arg.split("=", 1)[0]
            if name not in BRANCH_LANG:
                return False
            liste = liste or name in BRANCH_LISTE
        elif not _nur_kurz(arg, "arv"):
            return False
    return liste or not positional


def _symbolic_ref_liest(rest: list) -> bool:
    argumente = [a for a in rest if not a.startswith("-")]
    return len(argumente) == 1 and all(a in ("-q", "--quiet", "--short", "--no-recurse") for a in rest if a.startswith("-"))


def _temp_pfad(pfad: str, ort, eingabe: dict) -> bool:
    if subagent.UNBESTIMMT_WORT in pfad:
        return False
    absolut = subagent._aufloesen(pfad, ort)
    return absolut is not None and hookbasis.ist_temp(absolut, eingabe)


def _worktree_liest(rest: list, ort, eingabe: dict) -> bool:
    """`list`, `prune`, `add --detach <pfad> [<commit>]` und `remove [--force] <pfad>`, `<pfad>` unter einer Temp-Wurzel."""
    if rest[:1] in (["list"], ["prune"]):
        return True
    optionen = [a for a in rest[1:] if a.startswith("-")]
    argumente = [a for a in rest[1:] if not a.startswith("-")]
    if "--" in optionen:
        return False
    if rest[:1] == ["add"]:
        return ("--detach" in optionen and all(o in ("--detach", "-q", "--quiet") for o in optionen)
                and 1 <= len(argumente) <= 2 and _temp_pfad(argumente[0], ort, eingabe))
    if rest[:1] == ["remove"]:
        return all(o in ("--force", "-f") for o in optionen) and len(argumente) == 1 and _temp_pfad(argumente[0], ort, eingabe)
    return False


def _schreibt_ausgabe(rest: list) -> bool:
    """`--output=<datei>` oder `--output <datei>` (auch als eindeutiger Anfang ab `--out`): `diff`, `log` und `show` schrieben
    eine Datei. `--output-indicator-*` ist eine andere Option."""
    for arg in subagent._vor_doppelstrich(rest):
        name = arg.split("=", 1)[0]
        if arg.startswith("--") and len(name) >= 5 and "--output".startswith(name):
            return True
    return False


def _git_liest(sub: str, rest: list, ort, eingabe: dict) -> bool:
    """Steht `git <sub> <rest>` auf der Positivliste von Spec § 4.7 (`ort`: wirksames Verzeichnis für Worktree-Pfade)?"""
    if sub in LESE_GIT:
        return not (sub in AUSGABE_GIT and _schreibt_ausgabe(rest))
    if sub == "config":
        return any(a in ("--list", "-l") or a.startswith("--get") for a in rest)
    if sub == "remote":
        argumente = [a for a in rest if not a.startswith("-")]
        return not argumente or argumente[0] in ("show", "get-url")
    if sub == "branch":
        return _branch_liest(rest)
    if sub == "tag":
        return not rest or rest[0] in ("-l", "--list")
    if sub == "symbolic-ref":
        return _symbolic_ref_liest(rest)
    if sub == "stash":
        return rest[:1] in (["list"], ["show"])
    if sub == "worktree":
        return _worktree_liest(rest, ort, eingabe)
    return False


def _nurlesen_git(b, eingabe: dict, laeufer: GitLaeufer) -> list:
    """Ein git-Aufruf außerhalb der Positivliste ist in einem echten Repo (und bei unbestimmbarem Verzeichnis) gesperrt;
    Wegwerf-Repos und Verzeichnisse ohne Repo sind frei, lesende Aufrufe brauchen kein git."""
    c_pfade, git_dir, work_tree, sub, rest = subagent._git_aufruf(b.args)
    if sub is None and None not in b.args:
        return []                                       # kein Unterbefehl (`git`, `git --version`): ändert nichts
    bezeichnung = ("git mit nicht bestimmbarem Unterbefehl" if sub is None
                   else f"git {sub} --output" if sub in AUSGABE_GIT and _schreibt_ausgabe(rest) else f"git {sub}")
    orte = [subagent._wirksam(b.verz, c_pfade)]
    if b.alt_verz is not None:                          # ein gescheitertes cd davor: der Befehl läuft dort
        orte.append(subagent._wirksam(b.alt_verz, c_pfade))
    ergebnisse = []
    for ort in dict.fromkeys(orte):
        if sub is not None and _git_liest(sub, rest, ort, eingabe):
            continue
        umgebung = ([], {}) if ort is None else subagent._git_umgebung(b, git_dir, work_tree, ort)
        art = "unbestimmt" if umgebung is None else hookbasis.repo_art(ort, umgebung[0], umgebung[1], eingabe, laeufer)
        wo = subagent._ort(ort)
        if art == "echt" and ort != orte[0]:
            text = (f"{bezeichnung} liefe in einem echten Repo ({wo}), falls das `cd` davor scheitert. "
                    "Stattdessen: das `cd` prüfen: `cd <pfad> && …` oder `cd <pfad> || exit 1`.")
        elif art == "echt":
            text = f"{bezeichnung} ist im echten Repo gesperrt ({wo}). Stattdessen: {ERSATZ_GIT}."
        elif art == "unbestimmt":
            text = (f"{bezeichnung} bei nicht bestimmbarem Verzeichnis oder Repo ({wo}). Stattdessen: den Pfad wörtlich als "
                    "`git -C <absoluter Pfad>` angeben, ohne Variable, `$(…)` oder Glob.")
        else:
            continue
        ergebnisse.append(Ergebnis("block", "NS-NURLESEN", text))
    return ergebnisse


def _ist_get(wert) -> bool:
    return isinstance(wert, str) and wert.upper() == "GET"


def _gh_api_liest(rest: list) -> bool:
    """`gh api` ohne Methode außer GET und ohne Felder oder Eingabedatei (die machten daraus ein POST). Kurzoptionen mit
    Wert (`-X -f -F -H -p -q -t`) auch gebündelt (`-iX POST`, `-if a=b`) und mit angehängtem Wert (`-XPOST`)."""
    i = 0
    while i < len(rest):
        arg = rest[i]
        i += 1
        if arg is None:
            continue
        if arg == "--method":
            if not _ist_get(rest[i] if i < len(rest) else None):
                return False
            i += 1
        elif arg.startswith("--method="):
            if not _ist_get(arg.split("=", 1)[1]):
                return False
        elif arg.startswith("--"):
            if arg.startswith(("--field", "--raw-field", "--input")):
                return False
        elif arg.startswith("-"):
            for stelle, zeichen in enumerate(arg[1:], 1):
                if zeichen not in "XfFHpqt":
                    continue
                angehaengt = arg[stelle + 1:]
                if zeichen in "fF" or (zeichen == "X" and not _ist_get(angehaengt or (rest[i] if i < len(rest) else None))):
                    return False
                i += 0 if angehaengt else 1             # sonst ist das nächste Argument der Wert
                break
    return True


def _nurlesen_gh(b) -> list:
    """`gh` nach der Positivliste von Spec § 4.7 (unabhängig von der Repo-Art: gh wirkt auf den Remote). Gruppe und
    Unterbefehl müssen die ersten beiden Argumente sein (ein Optionswert davor verschöbe sie, `gh pr -R view merge`)."""
    args = b.args
    if not any(a is None or not a.startswith("-") for a in args):
        return []                                       # `gh`, `gh --version`: ändert nichts
    kopf = tuple(args[:2])
    name = " ".join("…" if a is None else a for a in args[:2])
    if kopf in GH_FRAGE:
        return [Ergebnis("frage", "NS-NURLESEN",
                         f"gh {name} postet in den PR (command). Stattdessen: Befunde in der Abschlussmeldung nennen, nur auf "
                         "Bitte des Users posten; diese Rückfrage beantwortet der User.")]
    if kopf in GH_FREI or kopf[:1] in (("search",),) or (kopf[:1] == ("api",) and _gh_api_liest(args[1:])):
        return []
    return [Ergebnis("block", "NS-NURLESEN",
                     f"gh {name} ist für den Reviewer-Thread gesperrt (command). Stattdessen: {ERSATZ_GH}.")]


def pruefe_nurlesen_bash(eingabe: dict, kontext: Kontext) -> list:
    """`NS-NURLESEN` für Bash: Schreibziele außerhalb der freien Orte, git nach der Positivliste in echten Repos, gh nach
    der Positivliste. Ein nicht zerlegbarer Befehl wirft."""
    befehl = eingabe.get("tool_input", {}).get("command")
    if not isinstance(befehl, str):
        raise hookbasis.EingabeFehler("command ist kein String")
    ergebnisse = []
    for b in shellzerlegung.zerlege(befehl, hookbasis.start_verzeichnis(eingabe), dict(os.environ)):
        if b.name == "git":
            ergebnisse += _nurlesen_git(b, eingabe, kontext.laeufer)
        elif b.name == "gh":
            ergebnisse += _nurlesen_gh(b)
        for ziel, wortlaut in schreibziele(b, eingabe):
            if ziel is not None and _schreiben_frei(ziel, eingabe):
                continue
            was = "Schreibziel" if ziel is not None else "nicht bestimmbares Schreibziel"
            ergebnisse.append(Ergebnis(
                "block", "NS-NURLESEN",
                f"Der Reviewer-Thread ändert keine Dateien: {was} {_anzeige(wortlaut)!r} (command). "
                f"Stattdessen: {ERSATZ_SCHREIBEN}."))
    return ergebnisse


# (skill, modus) -> Prüfer(eingabe, kontext) -> Liste von `Ergebnis`; Task 5 ersetzt die übrigen leeren Einträge.
PRUEFER = {(skill, modus): _kein_pruefer for skill, modi in PRUEFMODI.items() for modus in modi}
for _skill in PRAEFIX_ARTEN:
    PRUEFER[(_skill, "agent")] = pruefe_agent
PRUEFER[("auto-feature", "edit")] = pruefe_code_edit
PRUEFER[("auto-feature", "bash")] = pruefe_code_bash
PRUEFER[("pr-review-loop", "edit")] = pruefe_nurlesen_edit
PRUEFER[("pr-review-loop", "bash")] = pruefe_nurlesen_bash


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
    befehl = eingabe.get("tool_input", {}).get("command") if modus == "bash" else None
    if isinstance(befehl, str):
        if ist_start_oder_ende(befehl):             # frei vor jeder anderen Prüfung, auch bei kaputter Marke
            return 0
        zustand["befehl"] = befehl                  # für das Regelwort beim Fehlerverhalten von `bash`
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
    fragen = [e for e in ergebnisse if e.art == "frage"]
    if fragen:                                  # ein Verstoß ging vor: gefragt wird nur, wenn nichts gesperrt ist
        grund = "\n".join(f"{e.regel}: {e.text}" for e in fragen) + " " + ausweg(skill, sitzung)
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                                 "permissionDecisionReason": grund}}), flush=True)
    return 0


def _fehler(skill: str, modus: str, fehler: Exception, zustand: dict) -> int:
    art = hookbasis.fehler_art(fehler)
    sitzung = zustand.get("sitzung")
    if modus == "once":
        hookbasis.fehler_loggen(f"once: Lauf-Marke {skill} nicht angelegt ({art}).")
        return 0
    if sitzung is not None and (modus in FAIL_CLOSED or (modus == "bash" and REGELWORT_BASH.search(zustand.get("befehl", "")))):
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
