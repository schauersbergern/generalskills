"""Einstieg der Skill-Hooks der Hauptsession (TF2 Spec § 4.3): `hauptsession.py <skill> <modus>`, Hook-JSON auf stdin.

Skills: `auto-feature`, `pr-review-loop`, `fix-findings`, `feature-file` und `security-audit` (TF4: Modi `audit-*`, Regeln in
`auditregeln.py`, erst nach dem Fund der aktiven Marke importiert). Modi: `bash`,
`agent`, `edit` (Prüfer des Skills), `pr` (`gh pr create`) und `worktree` (`EnterWorktree`), beide nur für `auto-feature`
(TF3), sowie `skill` und `once` (Lauf-Marke, `marke.py`). Exit 2 + stderr sperrt den Aufruf, Exit 0 ohne Ausgabe trifft keine
Entscheidung, Exit 0 + `{"systemMessage": "…"}` ist ein Hinweis ohne Sperre: ein Fehler (`NS-HOOK: …`) oder ein Hinweis der
Regeln, etwa „DoD nicht geprüft“ von `NS-PR`.
Nur Standardbibliothek, läuft unter `/usr/bin/python3` 3.9.

Ablauf: Eingabe lesen; Eingaben mit `agent_id` (Subagenten) enden sofort mit Exit 0; ein Start- oder Endbefehl der Lauf-Marke
(`bash`, genau die Formen aus Spec § 4.2) ist vor jeder anderen Prüfung frei; `once` und `skill` arbeiten nur an der
Marke; sonst die aktive Marke des Skills suchen (keine: Exit 0), ihre Aktivität auffrischen und die Prüfer des Skills
für den Modus laufen lassen. Ein Verstoß ist Exit 2 mit `NS-<REGEL>: <was> (<Ort>). Stattdessen: <Ersatz>.` und dem
Ausweg für eine Session, in der kein Lauf läuft. Eine Rückfrage (und kein Verstoß) ist Exit 0 mit der `ask`-Entscheidung
auf stdout. `skill`: Lädt die Session `security-audit`, endet die eigene Marke; lädt sie den eigenen Skill erneut, entfernt der Modus
eine beendete Marke (bei `security-audit` selbst auch die eben beendete), damit `once` wieder eine schwache anlegt (`marke.once`: `once: true` wird nicht beachtet, der Hook feuert
bei jedem Aufruf und legt sonst nach dem Endbefehl sofort wieder eine Marke an).

Fehler vor dem Fund einer aktiven Marke lassen den Aufruf durch (Exit 0 mit `NS-HOOK`-Meldung und Log). Mit aktiver Marke
sperrt `agent` bei jedem eigenen Fehler (ein kaputter Hook ließe sonst die Rollenregel still aus), `bash` nur, wenn der
Befehl ein Regelwort enthält (`REGELWORT_BASH`), `pr` nur nach erkanntem `gh pr create` (der Vorfilter läuft vor dem Markenzugriff;
TF3 Spec § 4.2), `edit` nie; `once` und `skill` enden immer mit Exit 0, `once` ohne jede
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

# `art` ist `block` (Verstoß, Exit 2), `frage` (Rückfrage) oder `hinweis` (kein Verstoß: `systemMessage`, Exit 0). `regel` ist die volle ID (`NS-ROLLE`), `text` der Rest
# der Meldung: `<was> (<Ort>). Stattdessen: <Ersatz>.`
Ergebnis = collections.namedtuple("Ergebnis", "art regel text")
# Was ein Prüfer außer der Eingabe braucht: Skill, Modus, Sitzung, die aktive Marke und den git-Läufer mit Zeitbudget.
Kontext = collections.namedtuple("Kontext", "skill modus sitzung marke laeufer")

AUDIT_MODI = ("audit-bash", "audit-lesen", "audit-netz", "audit-agent", "audit-schreiben", "audit-werkzeug")   # nur `security-audit` (TF4)
MODI = ("bash", "agent", "edit", "skill", "once", "pr", "worktree") + AUDIT_MODI
# Modi mit Prüfern je Skill (Spec § 4.1); `skill` und `once` hängen nur an der Marke.
PRUEFMODI = {
    "auto-feature": ("bash", "agent", "edit", "pr", "worktree"),
    "pr-review-loop": ("bash", "agent", "edit"),
    "fix-findings": ("bash", "agent"),
    "feature-file": ("bash",),
}
FAIL_CLOSED = ("agent",) + AUDIT_MODI   # Modi, die mit aktiver Marke bei jedem eigenen Fehler sperren; `bash` nur mit Regelwort:
# Ein Befehl ohne eines dieser Wörter (`git`, `gh`, `tee`, `sed`, ein Umleitungsoperator) berührt keine Regel eines Skills.
REGELWORT_BASH = re.compile(r"\b(?:git|gh|tee|sed)\b|>", re.I)
MARKE_PFAD = ".claude/skills/auto-feature/hooks/marke.py"


# ---- Start und Ende der Lauf-Marke sind immer frei (Spec § 4.3 Punkt 2) ------------------------------------------------

def _marke_pfade() -> list:
    """Schreibweisen des Pfads von `marke.py` in Start-, Setze- und Endbefehl: `"$HOME/…"`, `~/…`, `<home>/…` (auch in
    Anführungszeichen) und das `marke.py` neben diesem Hook-Skript (ausgeschrieben, auch als realpath): Eval und Live-Probe
    schreiben die Hookpfade auf den Worktree um (TF4 Spec § 4.3)."""
    home = os.path.expanduser("~")
    neben = os.path.join(os.path.dirname(os.path.abspath(__file__)), "marke.py")
    pfade = [f'"$HOME/{MARKE_PFAD}"', f"~/{MARKE_PFAD}", f"{home}/{MARKE_PFAD}", f'"{home}/{MARKE_PFAD}"']
    for ort in dict.fromkeys((neben, os.path.realpath(neben))):
        pfade += [ort, f'"{ort}"']
    return pfade


def ist_start_oder_ende(befehl: str) -> bool:
    """Genau ein Start-, Setze- oder Endbefehl aus Spec § 4.2: `<python> <marke.py> start|ende <skill> <session_id>`, mit dem
    Pfad als `"$HOME/…"`, `~/…`, ausgeschrieben oder als `marke.py` neben dem Hook-Skript; Startbefehle mit angehängtem
    ` </dev/null`; `auto-feature` im Heredoc (genau drei Zeilen, die zweite ist der Argumenttext, die dritte `NS_ARGUMENTE`);
    `security-audit` im Heredoc mit genau vier Zeilen (zwei Datenzeilen, keine davon der Begrenzer: sonst liefe, was danach
    steht, als Befehl) und `setze security-audit <sid> ausgabe|arbeitskopie '<wert>'` (genau ein Wert in einfachen
    Anführungszeichen). Alles andere, auch jede Folgezeile und jeder angehängte Befehl, ist keiner (`fullmatch`)."""
    pfade = "|".join(re.escape(p) for p in _marke_pfade())
    kopf = f"/usr/bin/python3 (?:{pfade})"
    ident = "(?:" + "|".join(marke.WORKFLOW_SKILLS) + ") [A-Za-z0-9_-]+"
    sitzung = "[A-Za-z0-9_-]+"
    daten = "(?!NS_ARGUMENTE\n)[^\n]*"
    return (re.fullmatch(f"{kopf} (?:start|ende) {ident}(?: </dev/null)?", befehl) is not None
            or re.fullmatch(f"{kopf} start auto-feature {sitzung} <<'NS_ARGUMENTE'\n[^\n]*\nNS_ARGUMENTE", befehl) is not None
            or re.fullmatch(f"{kopf} start security-audit {sitzung} <<'NS_ARGUMENTE'\n{daten}\n{daten}\nNS_ARGUMENTE", befehl)
            is not None
            or re.fullmatch(f"{kopf} setze security-audit {sitzung} (?:ausgabe|arbeitskopie) '[^'\n]*'", befehl) is not None)


def _kein_pruefer(eingabe: dict, kontext: Kontext) -> list:
    return []


# ---- Audit-Modi von `security-audit` (TF4 Spec § 4.3): die Regeln stehen in `auditregeln.py` --------------------------

AUDIT_ABBRUCH = "Audit abgebrochen? Nur auf Anweisung des Users: Endbefehl aus Schritt 8 von `security-audit`."


def pruefe_audit(eingabe: dict, kontext: Kontext) -> list:
    """Prüfer der Modi `audit-*`. `auditregeln` wird erst hier importiert (nach dem Fund der aktiven Marke): ein Importfehler
    sperrt dann über das fail-closed `NS-HOOK` nur den Audit, nicht jede Session (`onFailure: continue`, Spec § 4.4)."""
    import auditregeln
    name = eingabe.get("tool_name")
    werkzeug = eingabe.get("tool_input", {})
    modus = kontext.modus
    if modus in ("audit-bash", "audit-lesen", "audit-schreiben"):
        marke.verlange_daten(eingabe, "security-audit", "skill_ordner")      # schwache Marke: `NS-MARKE` mit Startbefehl
    daten = kontext.marke.get("daten") or {}
    if modus == "audit-bash":
        treffer = auditregeln.pruefe_audit_bash(werkzeug.get("command"), eingabe.get("cwd"), daten, eingabe)
    elif modus == "audit-lesen":
        treffer = auditregeln.pruefe_lesen(eingabe, daten)
    elif modus == "audit-schreiben":
        treffer = auditregeln.pruefe_schreiben(werkzeug.get("file_path") or werkzeug.get("notebook_path"), daten, eingabe)
    elif modus == "audit-agent":
        treffer = auditregeln.pruefe_agent(werkzeug)
    elif modus == "audit-netz":
        treffer = auditregeln.pruefe_netz(name)
    else:
        treffer = auditregeln.pruefe_werkzeug(name, werkzeug, "haupt")
    return [Ergebnis("block", *treffer)] if treffer else []


# ---- NS-ROLLE: Agent-Aufrufe (Spec § 4.5) ----------------------------------------------------------------------

STATISTIK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "agent-stats.py")
# Welche Präfix-Arten je Skill gelten: `TF` (TF-Nummer), `PR` (PR-Nummer), `audit`.
PRAEFIX_ARTEN = {"auto-feature": ("TF",), "pr-review-loop": ("PR",), "fix-findings": ("PR", "audit")}
_STATISTIK_WERTE: dict = {}


def _statistik_werte() -> tuple:
    """`(PRAEFIX, ROLLEN)` aus `agent-stats.py`, per `ast` gelesen (die Datei muss unter `/usr/bin/python3` 3.9 nicht
    lauffähig, aber parsebar sein: eine 3.10+-Syntax darin wirft `SyntaxError` und sperrt jeden Agent-Aufruf). `PRAEFIX` ist ein `re.compile("<muster>", …)`-Aufruf; `re.I` setzt der Hook fest."""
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


BRACE_LISTE = re.compile(r"\{([^{}]*,[^{}]*)\}")      # `{a,b}`; geschachtelt wird von innen nach außen aufgelöst
BRACE_FOLGE = re.compile(r"\{[^{}]*\.\.[^{}]*\}")        # `{1..3}`
MAX_FORMEN = 64


def _brace_formen(wort: str) -> list:
    """Die Wörter, in die die Shell `wort` vor dem Aufruf zerlegt (Brace-Expansion: `a.{x,y}` → `a.x`, `a.y`); ohne Klammerliste
    `[wort]`. Eine Zahlen- oder Buchstabenfolge (`{1..3}`) bleibt unverändert, ebenso ein Wort mit mehr als 64 Formen."""
    formen = [wort]
    while len(formen) <= MAX_FORMEN:
        for i, form in enumerate(formen):
            treffer = BRACE_LISTE.search(form)
            if treffer:
                formen[i:i + 1] = [form[:treffer.start()] + teil + form[treffer.end():] for teil in treffer.group(1).split(",")]
                break
        else:
            return formen
    return [wort]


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
    `sed -i` jede Dateiangabe, je Form einer Klammerliste (`a.{x,y}`) ein Ziel. `Ziel` ist der absolute Pfad oder None (nicht
    bestimmbar), `Wortlaut` der Text nach der Quote-Entfernung (bei einer Klammerliste die einzelne Form). Nie geschützt und
    darum nicht enthalten sind `/dev/null`, `/dev/stdout`, `/dev/stderr`, `/dev/fd/<n>` und Ziele unter einer Temp-Wurzel
    (`hookbasis.ist_temp`, `NS_HOOK_ECHT` hat Vorrang)."""
    kandidaten = [(ziel, roh) for _operator, ziel, roh in befehl.umleitungen]
    if befehl.name == "tee":
        kandidaten += _tee_ziele(befehl)
    elif befehl.name == "sed":
        kandidaten += _sed_ziele(befehl)
    ziele = []
    for wert, roh in kandidaten:
        formen = _brace_formen(roh if wert is None else wert)         # `tee a.{x,y}` schreibt `a.x` und `a.y`
        for form in formen:
            pfad = None if wert is None else _aufgeloest(form, befehl.verz)
            if pfad is not None and (pfad in NIE_GESCHUETZT or DEV_FD.fullmatch(pfad) or hookbasis.ist_temp(pfad, eingabe)):
                continue
            ziele.append((pfad, roh if len(formen) == 1 else form))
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


# ---- git-Orte (Spec § 4.7 bis § 4.9): wo ein git-Aufruf läuft und welcher Art das Repo dort ist ------------------------

ERSATZ_CD = "das `cd` prüfen: `cd <pfad> && …` oder `cd <pfad> || exit 1`"


def _git_orte(b, c_pfade: list):
    """Je wirksamem Ort eines git-Aufrufs `(ort, nur_falls_cd_scheitert)`: der Startort (None = nicht bestimmbar) und, nach
    einem `cd` auf ein fehlendes Verzeichnis, der Ort davor."""
    orte = [subagent._wirksam(b.verz, c_pfade)]
    if b.alt_verz is not None:
        orte.append(subagent._wirksam(b.alt_verz, c_pfade))
    for ort in dict.fromkeys(orte):
        yield ort, ort != orte[0]


def _git_art(b, ort, git_dir, work_tree, eingabe: dict, laeufer: GitLaeufer) -> tuple:
    """`(art, umgebung)` des Repos, in dem `b` an `ort` läuft: `echt`, `wegwerf`, `kein` oder `unbestimmt`;
    `umgebung` (`git_opts`, `env_extra`) ist bei `unbestimmt` None."""
    umgebung = ([], {}) if ort is None else subagent._git_umgebung(b, git_dir, work_tree, ort)
    if umgebung is None:
        return "unbestimmt", None
    return hookbasis.repo_art(ort, umgebung[0], umgebung[1], eingabe, laeufer), umgebung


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
AUSGABE_GIT = frozenset({"diff", "log", "show", "diff-tree", "range-diff", "shortlog", "rev-list"})   # nehmen `--output=<datei>`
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


def _ausgabe_nach_datei(sub: str, rest: list) -> bool:
    """Schreibt `git <sub> <rest>` per `--output` eine Datei? `stash show` nimmt wie `diff`, `stash list` wie `log` deren
    Optionen."""
    if sub == "stash":
        return rest[:1] in (["show"], ["list"]) and _schreibt_ausgabe(rest[1:])
    return sub in AUSGABE_GIT and _schreibt_ausgabe(rest)


def _schreibt_ausgabe(rest: list) -> bool:
    """`--output=<datei>` oder `--output <datei>` (auch als eindeutiger Anfang ab `--out`): `diff`, `log`, `show`, `shortlog`,
    `rev-list` und Verwandte schrieben eine Datei. `--output-indicator-*` ist eine andere Option."""
    for arg in subagent._vor_doppelstrich(rest):
        name = arg.split("=", 1)[0]
        if arg.startswith("--") and len(name) >= 5 and "--output".startswith(name):
            return True
    return False


def _git_liest(sub: str, rest: list, ort, eingabe: dict) -> bool:
    """Steht `git <sub> <rest>` auf der Positivliste von Spec § 4.7 (`ort`: wirksames Verzeichnis für Worktree-Pfade)?"""
    if sub in LESE_GIT:
        return not _ausgabe_nach_datei(sub, rest)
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
        return rest[:1] in (["list"], ["show"]) and not _ausgabe_nach_datei(sub, rest)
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
                   else f"git {sub} --output" if _ausgabe_nach_datei(sub, rest) else f"git {sub}")
    ergebnisse = []
    for ort, spaeter in _git_orte(b, c_pfade):          # `spaeter`: ein gescheitertes cd davor, der Befehl läuft dort
        if sub is not None and _git_liest(sub, rest, ort, eingabe):
            continue
        art = _git_art(b, ort, git_dir, work_tree, eingabe, laeufer)[0]
        wo = subagent._ort(ort)
        if art == "echt" and spaeter:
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
                return False                            # der Wert `GET` selbst trifft keinen Zweig und braucht kein Überspringen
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


# ---- Hilfen für fix-findings und feature-file (Spec § 4.8, § 4.9) ------------------------------------------------------

ERSATZ_VERZEICHNIS = ("den Pfad wörtlich als `git -C <absoluter Pfad>` angeben, ohne Variable, `$(…)` oder Glob; ein Wegwerf-Repo "
                      "legt `d=$(mktemp -d) && cd \"$d\" || exit 1` an (ohne `-p` und Vorlage)")


def _text(was: str, ort, ersatz: str, nur_falls_cd_scheitert: bool) -> str:
    """`<was> (<Ort>). Stattdessen: <Ersatz>.`; nach einem gescheiterten `cd` mit dem Hinweis darauf statt des Ersatzes."""
    if nur_falls_cd_scheitert:
        return f"{was}, falls das `cd` davor scheitert ({subagent._ort(ort)}). Stattdessen: {ERSATZ_CD}."
    return f"{was} ({subagent._ort(ort)}). Stattdessen: {ersatz}."


def _gh_kopf(args: list, args_roh: list = None) -> tuple:
    """Die ersten beiden Wörter von `gh` (Gruppe, Unterbefehl), ohne `-R`/`--repo` samt Wert (`gh pr -R o/r merge`);
    None steht für ein nicht bestimmbares Wort. Mit `args_roh` zählt ein unbestimmtes Wort, das roh mit `-` beginnt
    (`--repo="$R"`, `-R"$R"`), als Option mit angehängtem Wert und nicht als Unterbefehl."""
    worte, i = [], 0
    while i < len(args) and len(worte) < 2:
        arg = args[i]
        roh = args_roh[i] if args_roh is not None and i < len(args_roh) else None
        i += 1
        if arg is None and roh is not None and roh.startswith("-"):
            continue
        if arg is None or not arg.startswith("-"):
            worte.append(arg)
        elif arg in ("-R", "--repo"):
            i += 1
    return tuple(worte)


def _buendel(arg: str, mit_wert: str) -> tuple:
    """Zerlegt ein Bündel von Kurzoptionen (`-fd`) in `(Buchstaben, wert_folgt)`. Die erste Option aus `mit_wert` beendet das
    Bündel: was hinter ihr steht, ist ihr Wert (`-mfixau`, `-uofoo`, `-exX`), kein weiteres Bündel; steht nichts dahinter,
    ist das nächste Argument ihr Wert (`-fde x`). Eine Langoption oder ein Wort ohne `-` ist kein Bündel."""
    if not arg.startswith("-") or arg.startswith("--"):
        return "", False
    buchstaben = arg[1:]
    for i, zeichen in enumerate(buchstaben):
        if zeichen in mit_wert:
            return buchstaben[:i], i == len(buchstaben) - 1
    return buchstaben, False


def _positionale(rest: list, kurz_mit_wert: str = "", lang_mit_wert: tuple = ()) -> list:
    """Die Nicht-Optionen von `rest` (nach `--` alle); der Wert einer Option mit Wert (`--exclude x`, `-e x`, `-fde x`) ist
    keine."""
    ergebnis, nur_pfade, i = [], False, 0
    while i < len(rest):
        arg = rest[i]
        i += 1
        if nur_pfade:
            ergebnis.append(arg)
        elif arg == "--":
            nur_pfade = True
        elif arg.startswith("-") and len(arg) > 1:
            i += 1 if arg in lang_mit_wert or _buendel(arg, kurz_mit_wert)[1] else 0
        else:
            ergebnis.append(arg)
    return ergebnis


# ---- NS-PROBE, NS-PUSH, NS-BASIS, NS-MERGE: fix-findings (Spec § 4.8) -------------------------------------------------

ERSATZ_PROBE = "Probe von Hand zurücknehmen (Edit)"
ERSATZ_FORCE = ("normaler `git push` ohne force und ohne Lease; wird er abgelehnt, den Remote-Stand mit `git pull --ff-only` "
                "hereinholen und erneut pushen")
ERSATZ_BASIS = "auf den PR-Branch wechseln bzw. den Worktree des Audit-Wegs nutzen"
ERSATZ_MERGE = ("nur auf ausdrücklichen Befehl des Users mergen („mergen“ nach Push und Tabelle, CI grün, PR konfliktfrei); "
                "diese Rückfrage beantwortet der User")
BASIS_GIT = frozenset({"commit", "merge", "cherry-pick", "revert", "am"})
KURZ_MIT_WERT = {"stash": "m", "clean": "e", "push": "o"}      # Kurzoptionen mit Wert je Unterbefehl (`_buendel`)
RESET_VERLUST = frozenset({"--hard", "--merge", "--keep"})
# Was `git status --porcelain` als Verlust zählt: (Optionen, Zeilenanfänge oder None = alle Zeilen). `--untracked-files=` ist
# immer gesetzt: `status.showUntrackedFiles=no` in der Repo-Config schaltete sonst den Check von `clean` ab.
VERSIONIERT = (("--untracked-files=no",), None)                   # reset, checkout, restore, switch, stash: Unversioniertes bleibt
MIT_UNVERSIONIERTEM = (("--untracked-files=all",), None)          # stash -u
MIT_IGNORIERTEM = (("--untracked-files=all", "--ignored"), None)  # stash -a
NUR_UNVERSIONIERT = (("--untracked-files=all",), ("??",))         # clean
UNVERSIONIERT_UND_IGNORIERT = (("--untracked-files=all", "--ignored"), ("??", "!!"))     # clean -x
NUR_IGNORIERT = (("--untracked-files=all", "--ignored"), ("!!",))                         # clean -X


def _pfade_formen(pfade: list) -> list:
    """Die Pfade, wie git sie nach der Brace-Expansion der Shell bekommt (`a.{x,y}` → `a.x`, `a.y`): Git selbst kennt keine
    Klammerlisten und fände zu `a.{x,y}` keine Änderung. Eine Zahlenfolge (`{1..3}`) ist nicht bestimmbar."""
    formen = []
    for pfad in pfade:
        formen += [subagent.UNBESTIMMT_WORT] if BRACE_FOLGE.search(pfad) else _brace_formen(pfad)
    return formen


def _ohne_unbestimmt(pfade: list) -> list:
    """Ein nicht bestimmbarer Pfad (`git checkout -- "$F"`) lässt sich nicht an git geben: dann gilt das ganze Repo."""
    pfade = _pfade_formen(pfade)
    return [] if any(subagent.UNBESTIMMT_WORT in p for p in pfade) else pfade


def _probe_umfang(sub: str, rest: list):
    """None, wenn `git <sub> <rest>` keine uncommittete Änderung verwerfen kann; sonst `(pfade, zaehlung)`:
    die betroffenen Pfade (leer = das ganze Repo) und was als Verlust zählt (VERSIONIERT usw.; Unversioniertes nur bei `clean`,
    `stash -u`, `stash -a`).

    `checkout <x>…` ohne `--` gilt als Pfad-Rücknahme, wenn ein Argument bei `git status -- <x>` eine Änderung zeigt. Nur das
    erste Argument kann ein Ref (Branch, Tag, Commit) sein, alle weiteren sind Pfade (`checkout HEAD a.txt` stellt `a.txt` wieder
    her); ist das erste ein Ref, nimmt `_ohne_refs` es wieder heraus (git löst es ohne `--` zuerst als Ref auf, auch wenn ein
    Pfad gleichen Namens geändert ist). Ein nicht bestimmbares erstes Argument gilt als Ref. `-b`, `-B` und `--orphan` nehmen
    keine Pfade (neuer Name und Start-Ref), sie verwerfen nichts, solange `-f` fehlt."""
    optionen = subagent._vor_doppelstrich(rest)
    kurz_mit_wert = KURZ_MIT_WERT.get(sub, "")
    kurz = "".join(_buendel(a, kurz_mit_wert)[0] for a in optionen)           # die Kurzoptionen, ohne Werte von Optionen
    erzwungen = "--force" in optionen or "f" in kurz
    if sub == "checkout":
        if erzwungen:
            return [], VERSIONIERT
        if "--" in rest:
            return _ohne_unbestimmt(rest[rest.index("--") + 1:]), VERSIONIERT
        if "b" in kurz or "B" in kurz or any(a.split("=", 1)[0] == "--orphan" for a in optionen):
            return None
        pfade = [p for p in _pfade_formen(_positionale(rest)) if subagent.UNBESTIMMT_WORT not in p]
        return (pfade, VERSIONIERT) if pfade else None
    if sub == "switch":
        return ([], VERSIONIERT) if erzwungen or "--discard-changes" in optionen else None
    if sub == "restore":
        if subagent._restore_nur_index(rest):
            return None
        return _ohne_unbestimmt(_positionale(rest)), VERSIONIERT
    if sub == "reset":
        return ([], VERSIONIERT) if any(a in RESET_VERLUST for a in optionen) else None
    if sub == "stash":
        wort = rest[0] if rest and not rest[0].startswith("-") else None
        if wort not in (None, "push", "save"):
            return None
        if "--all" in optionen or "a" in kurz:
            return [], MIT_IGNORIERTEM
        if "--include-untracked" in optionen or "u" in kurz:
            return [], MIT_UNVERSIONIERTEM
        return [], VERSIONIERT
    if sub == "clean":
        if not erzwungen or "--dry-run" in optionen or "n" in kurz:
            return None
        zaehlung = NUR_IGNORIERT if "X" in kurz else UNVERSIONIERT_UND_IGNORIERT if "x" in kurz else NUR_UNVERSIONIERT
        return _ohne_unbestimmt(_positionale(rest, kurz_mit_wert, ("--exclude",))), zaehlung
    return None


def _ohne_refs(git, sub: str, rest: list, probe: tuple):
    """`probe` von `_probe_umfang` ohne das erste Argument von `checkout` (ohne `--`), wenn es ein Commit-Ref ist (Branch, Tag,
    Commit: `git rev-parse --verify --quiet <x>^{commit}`); die weiteren Argumente bleiben Pfade. Bleibt kein Pfad übrig,
    None."""
    pfade, zaehlung = probe
    if sub != "checkout" or "--" in rest or not pfade:
        return probe
    erste = _pfade_formen(_positionale(rest)[:1])[0]          # das erste Wort nach der Brace-Expansion
    if subagent.UNBESTIMMT_WORT in erste:                     # gilt als Ref und steht schon nicht in `pfade`
        return probe
    if git(["rev-parse", "--verify", "--quiet", f"{erste}^{{commit}}"]).returncode == 0:
        pfade = pfade[1:]
    return (pfade, zaehlung) if pfade else None


def _push_erzwingt(rest: list) -> bool:
    """`-f` (auch gebündelt), `--force`, `--force-with-lease[=…]`, `--force-if-includes` oder ein Refspec mit führendem `+`."""
    for arg in subagent._vor_doppelstrich(rest):
        if arg in ("--force", "--force-if-includes") or arg.startswith("--force-with-lease") \
                or "f" in _buendel(arg, KURZ_MIT_WERT["push"])[0]:
            return True
    return any(a.startswith("+") for a in rest)


def _aenderungen(git, pfade: list, zaehlung: tuple, ort) -> list:
    """Zeilen von `git status --porcelain <Optionen> [-- <pfade>]`, die nach `zaehlung` als Verlust gelten. Ein Fehler von git
    wirft `NS-HOOK`: ohne Befund wäre jede Rücknahme frei."""
    optionen, praefixe = zaehlung
    lauf = git(["status", "--porcelain", *optionen, *(["--", *pfade] if pfade else [])])
    if lauf.returncode != 0:
        zeile = (lauf.stderr.strip().splitlines() or ["kein Text"])[0][:120]
        raise hookbasis.hook_fehler(f"git status in {subagent._ort(ort)}: {zeile}")
    zeilen = [z.strip() for z in lauf.stdout.splitlines() if z.strip()]
    return [z for z in zeilen if z.startswith(praefixe)] if praefixe else zeilen


def _default_branch(git) -> str:
    """Default-Branch: `origin/HEAD` ohne `origin/`; fehlt der Verweis, `main`, falls lokal vorhanden, sonst `master`."""
    lauf = git(["symbolic-ref", "--short", "refs/remotes/origin/HEAD"])
    name = lauf.stdout.strip() if lauf.returncode == 0 else ""
    if name:
        return name[len("origin/"):] if name.startswith("origin/") else name
    return "main" if git(["show-ref", "--verify", "--quiet", "refs/heads/main"]).returncode == 0 else "master"


def _aktueller_branch(git) -> str:
    """Name des ausgecheckten Branches; leer bei losgelöstem HEAD (`-q`: Exit 1 ohne Ausgabe)."""
    return git(["symbolic-ref", "--short", "-q", "HEAD"]).stdout.strip()


def _fixer_git(b, eingabe: dict, laeufer: GitLaeufer) -> list:
    """`NS-PROBE`, `NS-PUSH`, `NS-BASIS` für einen git-Aufruf in echten Repos und bei unbestimmbarem Verzeichnis oder Repo.
    Aufrufe ohne diese Regeln brauchen kein git."""
    c_pfade, git_dir, work_tree, sub, rest = subagent._git_aufruf(b.args)
    if sub is None:
        return []
    probe = _probe_umfang(sub, rest)
    erzwingt = sub == "push" and _push_erzwingt(rest)
    regeln = [r for r, gilt in (("NS-PROBE", probe is not None), ("NS-PUSH", erzwingt), ("NS-BASIS", sub in BASIS_GIT)) if gilt]
    if not regeln:
        return []
    ergebnisse = []
    for ort, spaeter in _git_orte(b, c_pfade):
        art, umgebung = _git_art(b, ort, git_dir, work_tree, eingabe, laeufer)
        if art == "unbestimmt":
            ergebnisse += [Ergebnis("block", r, _text(f"git {sub} bei nicht bestimmbarem Verzeichnis oder Repo", ort,
                                                      ERSATZ_VERZEICHNIS, spaeter)) for r in regeln]
        elif art == "echt":
            git_opts, env_extra = umgebung
            # Ein Verzeichnis, das erst der Befehl anlegt (`mkdir -p sub && cd sub`, `worktree add`), gibt es noch nicht: git
            # läuft im nächsten vorhandenen Elternordner, dem auch `repo_art` das Repo entnimmt.
            wo_git = hookbasis.existierender_vorfahre(ort)

            def git(args, wo_git=wo_git, git_opts=git_opts, env_extra=env_extra):
                return laeufer.git([*git_opts, *args], wo_git, env_extra)

            befunde = []
            umfang = _ohne_refs(git, sub, rest, probe) if probe is not None else None
            if umfang is not None:
                zeilen = _aenderungen(git, umfang[0], umfang[1], ort)
                if zeilen:
                    befunde.append(("NS-PROBE", f"git {sub} verwürfe uncommittete Änderungen (z. B. `{zeilen[0]}`)",
                                    ERSATZ_PROBE))
            if erzwingt:
                befunde.append(("NS-PUSH", f"git {sub} mit force überschriebe fremde Commits auf dem Remote", ERSATZ_FORCE))
            if sub in BASIS_GIT:
                aktuell = _aktueller_branch(git)
                if aktuell and aktuell == _default_branch(git):
                    befunde.append(("NS-BASIS", f"git {sub} auf dem Default-Branch {aktuell}", ERSATZ_BASIS))
            ergebnisse += [Ergebnis("block", r, _text(was, ort, ersatz, spaeter)) for r, was, ersatz in befunde]
    return ergebnisse


def pruefe_fixer_bash(eingabe: dict, kontext: Kontext) -> list:
    """`fix-findings`, Bash: `NS-PROBE`, `NS-PUSH`, `NS-BASIS` (git) und die Rückfrage `NS-MERGE` (`gh pr merge`). Ein nicht
    zerlegbarer Befehl wirft."""
    befehl = eingabe.get("tool_input", {}).get("command")
    if not isinstance(befehl, str):
        raise hookbasis.EingabeFehler("command ist kein String")
    ergebnisse = []
    for b in shellzerlegung.zerlege(befehl, hookbasis.start_verzeichnis(eingabe), dict(os.environ)):
        if b.name == "git":
            ergebnisse += _fixer_git(b, eingabe, kontext.laeufer)
        elif b.name == "gh":
            kopf = _gh_kopf(b.args, b.args_roh)
            if kopf[:1] == ("pr",) and kopf[1:] in (("merge",), (None,)):
                ergebnisse.append(Ergebnis("frage", "NS-MERGE",
                                           f"gh {' '.join('…' if a is None else a for a in kopf)} mergt den PR (command). "
                                           f"Stattdessen: {ERSATZ_MERGE}."))
    return ergebnisse


# ---- NS-ANSAGE: feature-file committet und pusht nur auf Ansage (Spec § 4.9) ------------------------------------------

ERSATZ_ANSAGE = "Commit, Push und PR nur auf Ansage des Users; diese Rückfrage beantwortet der User"


def pruefe_ansage_bash(eingabe: dict, kontext: Kontext) -> list:
    """`feature-file`, Bash: `git commit`, `git push` in einem echten Repo (oder bei unbestimmbarem Verzeichnis oder Repo) und
    `gh pr create` fragen nach; im Wegwerf-Repo sind sie frei. Ein nicht zerlegbarer Befehl wirft."""
    befehl = eingabe.get("tool_input", {}).get("command")
    if not isinstance(befehl, str):
        raise hookbasis.EingabeFehler("command ist kein String")
    ergebnisse = []
    for b in shellzerlegung.zerlege(befehl, hookbasis.start_verzeichnis(eingabe), dict(os.environ)):
        if b.name == "gh" and _gh_kopf(b.args, b.args_roh) == ("pr", "create"):
            ergebnisse.append(Ergebnis("frage", "NS-ANSAGE", f"gh pr create öffnet einen PR ohne Ansage (command). "
                                                              f"Stattdessen: {ERSATZ_ANSAGE}."))
        elif b.name == "git":
            c_pfade, git_dir, work_tree, sub, _rest = subagent._git_aufruf(b.args)
            if sub not in ("commit", "push"):
                continue
            for ort, spaeter in _git_orte(b, c_pfade):
                art = _git_art(b, ort, git_dir, work_tree, eingabe, kontext.laeufer)[0]
                if art == "echt":
                    was = f"git {sub} im echten Repo ohne Ansage"
                elif art == "unbestimmt":
                    was = f"git {sub} bei nicht bestimmbarem Verzeichnis oder Repo, ohne Ansage"
                else:
                    continue
                ergebnisse.append(Ergebnis("frage", "NS-ANSAGE", _text(was, ort, ERSATZ_ANSAGE, spaeter)))
    return ergebnisse


# ---- NS-BRANCH: Branch-Namen ohne „-f“ (TF3-D3, Spec § 4.7) --------------------------------------------------------------

ERSATZ_BRANCH = "einen Branch-Namen ohne „-f“ wählen"
ERSATZ_BRANCH_NAME = "den Branch-Namen wörtlich angeben, ohne Variable, `$(…)` oder Klammerliste `{a,b}`, und ohne „-f“"
ERSATZ_WORKTREE_PFAD = ("den Pfad wörtlich angeben, ohne Variable, `$(…)` oder Klammerliste `{a,b}` (der Branch heißt wie der "
                        "letzte Pfadteil, ohne „-f“), oder den Branch mit `-b <name>` benennen")
ERSATZ_WORKTREE_NAME = ("`name` angeben, ohne „-f“; der Branch heißt `worktree-<name>`, damit ist jeder Name gesperrt, der mit „f“ "
                        "beginnt")
BRANCH_ANLEGEN_KURZ = {"checkout": "bB", "switch": "cC", "worktree": "bB"}   # Kurzoptionen, deren Wert ein neuer Branch ist
BRANCH_ANLEGEN_LANG = {"checkout": ("--orphan",), "switch": ("--create", "--force-create", "--orphan"), "worktree": ()}
# Optionen mit Wert, die Positionsangaben verfälschen (`--conflict merge`); Lang-Optionen mit optionalem Wert (`--track`) nehmen
# nur den angehängten.
BRANCH_LANG_MIT_WERT = {"checkout": ("--conflict", "--pathspec-from-file", "--unified"), "switch": ("--conflict",),
                        "worktree": ("--reason",)}
# Lösch-, Lese- und Upstream-Optionen von `git branch`; nicht `-v`/`--verbose`: `git branch -v a-f` legt `a-f` an (gemessen).
BRANCH_KEIN_ANLEGEN_KURZ = frozenset("dDlaru")
BRANCH_KEIN_ANLEGEN_LANG = frozenset({"--delete", "--list", "--all", "--remotes", "--contains", "--no-contains",
                                      "--merged", "--no-merged", "--points-at", "--show-current", "--set-upstream-to",
                                      "--unset-upstream", "--edit-description"})
BRANCH_VERSCHIEBEN = (frozenset("mMcC"), frozenset({"--move", "--copy"}))
# Alle Langoptionen je Unterbefehl (`git <sub> --git-completion-helper`, git 2.54, dazu `--force` und die von `worktree add`):
# git nimmt jeden eindeutigen Anfang (`--orph`); `_lang_voll` löst ihn damit auf.
BRANCH_LANG_BEKANNT = {
    "branch": ("--verbose", "--quiet", "--track", "--set-upstream-to", "--unset-upstream", "--color", "--remotes", "--contains",
               "--no-contains", "--abbrev", "--all", "--delete", "--move", "--omit-empty", "--copy", "--list", "--show-current",
               "--create-reflog", "--edit-description", "--merged", "--no-merged", "--column", "--sort", "--points-at",
               "--ignore-case", "--recurse-submodules", "--format", "--force"),
    "checkout": ("--guess", "--overlay", "--auto-advance", "--quiet", "--recurse-submodules", "--progress", "--merge", "--conflict",
                 "--detach", "--track", "--orphan", "--ignore-other-worktrees", "--ours", "--theirs", "--patch", "--unified",
                 "--inter-hunk-context", "--ignore-skip-worktree-bits", "--pathspec-from-file", "--pathspec-file-nul", "--force"),
    "switch": ("--create", "--force-create", "--guess", "--discard-changes", "--quiet", "--recurse-submodules", "--progress",
               "--merge", "--conflict", "--detach", "--track", "--orphan", "--ignore-other-worktrees", "--force"),
    "worktree": ("--force", "--detach", "--checkout", "--lock", "--reason", "--orphan", "--quiet", "--guess-remote", "--track",
                 "--relative-paths"),
}


def _lang_voll(name: str, bekannt: tuple) -> str:
    """Die volle Langoption zu einem eindeutigen Anfang (`--orph` → `--orphan`). Die volle Form gilt vor jedem Anfang; ein
    mehrdeutiger Anfang bricht in git ab (nichts entsteht) und bleibt unverändert."""
    if name in bekannt or len(name) <= 2:
        return name
    treffer = [option for option in bekannt if option.startswith(name)]
    return treffer[0] if len(treffer) == 1 else name


def _optionen(rest: list, kurz_mit_wert: str = "", lang_mit_wert: tuple = (), lang_bekannt: tuple = ()) -> tuple:
    """`(optionen, positionale)` der Argumente eines git-Unterbefehls. `optionen` sind `(name, wert)`: `name` ist der Buchstabe
    einer Kurzoption (auch gebündelt, `-qb x`, `-bx`) oder die Langoption mit `--`; `wert` kommt aus `--name=wert`, dem Rest
    des Bündels hinter einer Kurzoption mit Wert oder dem nächsten Argument (nur bei `kurz_mit_wert`/`lang_mit_wert`), sonst
    None. Ein Anfang einer Langoption aus `lang_bekannt` steht mit der vollen Form (`_lang_voll`). Nach `--` sind alle
    Argumente Positionsangaben."""
    optionen, positionale, nur_pfade, i = [], [], False, 0
    while i < len(rest):
        arg = rest[i]
        i += 1
        if nur_pfade:
            positionale.append(arg)
        elif arg == "--":
            nur_pfade = True
        elif arg.startswith("--"):
            name, gleich, wert = arg.partition("=")
            name = _lang_voll(name, lang_bekannt)
            if not gleich:
                wert = None
                if name in lang_mit_wert and i < len(rest):
                    wert, i = rest[i], i + 1
            optionen.append((name, wert))
        elif arg.startswith("-") and len(arg) > 1:
            for j, zeichen in enumerate(arg[1:]):
                if zeichen not in kurz_mit_wert:
                    optionen.append((zeichen, None))
                    continue
                wert = arg[j + 2:]
                if not wert and i < len(rest):
                    wert, i = rest[i], i + 1
                optionen.append((zeichen, wert or None))
                break
        else:
            positionale.append(arg)
    return optionen, positionale


def _dwim_name(ref: str) -> str:
    """Der Name, den `git checkout --track <ref>` anlegt: wie git ohne `refs/` und `remotes/`, hinter dem ersten `/`
    (`origin/x` und `refs/remotes/origin/x` → `x`; ein Remote mit `/` im Namen bleibt zum Teil im Branch-Namen, wie in git)."""
    for vorsilbe in ("refs/", "remotes/"):
        if ref.startswith(vorsilbe):
            ref = ref[len(vorsilbe):]
    return ref.split("/", 1)[-1]


def _branch_anlegen(sub: str, rest: list) -> tuple:
    """`(namen, nur_ohne_ref)`: die Namen der Branches, die der Aufruf anlegt oder umbenennt (Spec § 4.7); `nur_ohne_ref` heißt:
    der Name entsteht nur, wenn `refs/heads/<name>` noch fehlt (`worktree add <pfad>` und `checkout --track <remote>/<x>`, sonst
    checkt git den vorhandenen Branch aus bzw. bricht ab). Ein nicht bestimmbarer Name enthält `\0`."""
    if sub == "branch":
        optionen, positionale = _optionen(rest, "u", ("--set-upstream-to", "--sort", "--format", "--points-at"),
                                          BRANCH_LANG_BEKANNT["branch"])
        namen = {n for n, _ in optionen}
        if namen & BRANCH_KEIN_ANLEGEN_KURZ or namen & BRANCH_KEIN_ANLEGEN_LANG:
            return [], False
        verschieben = bool(namen & BRANCH_VERSCHIEBEN[0] or namen & BRANCH_VERSCHIEBEN[1])
        return (positionale[-1:] if verschieben else positionale[:1]), False
    if sub == "worktree":
        if rest[:1] != ["add"]:
            return [], False
        rest = rest[1:]
    elif sub not in BRANCH_ANLEGEN_KURZ:
        return [], False
    optionen, positionale = _optionen(rest, BRANCH_ANLEGEN_KURZ[sub], BRANCH_ANLEGEN_LANG[sub] + BRANCH_LANG_MIT_WERT[sub],
                                      BRANCH_LANG_BEKANNT[sub])
    namen = [w for n, w in optionen if w is not None and (n in BRANCH_ANLEGEN_KURZ[sub] or n in BRANCH_ANLEGEN_LANG[sub])]
    gesetzt = {n for n, _ in optionen}
    if sub == "worktree" and not namen and not gesetzt & {"d", "--detach"} and len(positionale) == 1:
        return [positionale[0].rstrip("/").rsplit("/", 1)[-1]], True
    if sub == "checkout" and not namen and gesetzt & {"t", "--track"} and positionale:
        return [_dwim_name(positionale[0])], True                         # DWIM: `<remote>/<x>` legt `<x>` an, falls es fehlt
    return namen, False


def _name_unbestimmt(name: str) -> bool:
    """Steht der Name nicht wörtlich im Befehl: Variable oder Substitution (`\0`) oder Klammerliste (`feat{-,x}f` wird zu
    `feat-f`; die Shell expandiert sie vor git)?"""
    return subagent.UNBESTIMMT_WORT in name or _brace(name)


def pruefe_branch_bash(eingabe: dict, kontext: Kontext) -> list:
    """`NS-BRANCH` für Bash (Spec § 4.7): ein Aufruf, der einen Branch anlegt, kopiert oder umbenennt, dessen Name „-f“ enthält
    oder nicht bestimmbar ist; frei im Wegwerf-Repo. Aufrufe ohne solchen Namen starten kein git. Ein nicht zerlegbarer Befehl
    wirft."""
    befehl = eingabe.get("tool_input", {}).get("command")
    if not isinstance(befehl, str):
        raise hookbasis.EingabeFehler("command ist kein String")
    ergebnisse = []
    for b in shellzerlegung.zerlege(befehl, hookbasis.start_verzeichnis(eingabe), dict(os.environ)):
        if b.name != "git":
            continue
        c_pfade, git_dir, work_tree, sub, rest = subagent._git_aufruf(b.args)
        if sub is None:
            continue
        namen, nur_ohne_ref = _branch_anlegen(sub, rest)
        namen = [n for n in namen if "-f" in n or _name_unbestimmt(n)]
        if not namen:
            continue
        name = namen[0]
        for ort, spaeter in _git_orte(b, c_pfade):
            art, umgebung = _git_art(b, ort, git_dir, work_tree, eingabe, kontext.laeufer)
            if art in ("wegwerf", "kein"):
                continue
            if art == "echt" and nur_ohne_ref and not _name_unbestimmt(name):
                git_opts, env_extra = umgebung
                ref = kontext.laeufer.git([*git_opts, "show-ref", "--verify", "--quiet", f"refs/heads/{name}"],
                                          hookbasis.existierender_vorfahre(ort), env_extra)
                if ref.returncode == 0:                 # der Branch gibt es schon: git checkt ihn aus
                    continue
            if "-f" in name:
                was = (f"git {sub} legt den Branch {name.replace(subagent.UNBESTIMMT_WORT, '…')!r} an; „-f“ im Namen lässt "
                       f"einen lokalen Wrapper spätere Pushes für Force halten")
                ersatz = ERSATZ_BRANCH
            elif sub == "worktree" and nur_ohne_ref:
                was = "git worktree add legt einen Branch an, dessen Name sich aus dem nicht bestimmbaren Pfad ergibt"
                ersatz = ERSATZ_WORKTREE_PFAD
            else:
                was, ersatz = f"git {sub} legt einen Branch mit nicht bestimmbarem Namen an", ERSATZ_BRANCH_NAME
            ergebnisse.append(Ergebnis("block", "NS-BRANCH", _text(was, ort, ersatz, spaeter)))
    return ergebnisse


def pruefe_branch_worktree(eingabe: dict, kontext: Kontext) -> list:
    """`NS-BRANCH` für `EnterWorktree` (Spec § 4.7): der Branch heißt `worktree-<name>`; ohne `name` und `path` wählt das
    Werkzeug einen Zufallsnamen aus Wörtern. Mit `path` (vorhandener Worktree) entsteht kein Branch."""
    werkzeug = eingabe.get("tool_input", {})
    if not isinstance(werkzeug, dict):
        raise hookbasis.EingabeFehler("tool_input ist kein Objekt")
    name, pfad = werkzeug.get("name"), werkzeug.get("path")
    if isinstance(name, str) and name:
        if "-f" not in f"worktree-{name}":
            return []
        return [Ergebnis("block", "NS-BRANCH",
                         f"EnterWorktree legt den Branch `worktree-{name}` an; „-f“ im Namen lässt einen lokalen Wrapper "
                         f"spätere Pushes für Force halten (tool_input.name). Stattdessen: {ERSATZ_WORKTREE_NAME}.")]
    if isinstance(pfad, str) and pfad:
        return []
    return [Ergebnis("block", "NS-BRANCH",
                     "EnterWorktree ohne `name` wählt einen Zufallsnamen, der „-f“ enthalten kann (tool_input). "
                     f"Stattdessen: {ERSATZ_WORKTREE_NAME}.")]


def pruefe_auto_bash(eingabe: dict, kontext: Kontext) -> list:
    """`auto-feature`, Bash: `NS-CODE` und `NS-BRANCH`."""
    return pruefe_code_bash(eingabe, kontext) + pruefe_branch_bash(eingabe, kontext)


# ---- NS-PR: `gh pr create` im auto-feature-Lauf (Spec § 4.2 bis § 4.4) ------------------------------------------------

ERSATZ_BODY = ("den Body in eine Datei schreiben und `--body-file <pfad>` in einem eigenen Aufruf nutzen; Pfad und Optionen "
                "wörtlich angeben, ohne Variable oder `$(…)`")
ERSATZ_EIGENER_AUFRUF = ("`gh pr create` in einem eigenen Aufruf absetzen, davor höchstens `cd`; `git commit`, `git push` und "
                         "alles andere in einem eigenen Aufruf davor (der Hook rechnet sonst mit dem Stand vor diesem Aufruf)")
ERSATZ_VERZ = "das `cd` mit festem, wörtlich angegebenem Pfad (ohne Variable), danach `gh pr create --body-file <pfad>`"
ERSATZ_VERZ_FEHLT = "das `cd` auf das vorhandene Verzeichnis (den Worktree des PR-Branchs) richten"
MAX_BODY_BYTES = 1_000_000
# Optionen von `gh pr create` (pflag): Kurz- auf Langform; mit Wert (auch `-R`), ohne Wert; ohne Wert und unlesbar, weil der
# PR dann nicht (nur) aus dem geprüften Body entsteht.
_PR_KURZ = {"a": "assignee", "B": "base", "b": "body", "F": "body-file", "d": "draft", "e": "editor", "f": "fill",
            "H": "head", "l": "label", "m": "milestone", "p": "project", "r": "reviewer", "R": "repo", "T": "template",
            "t": "title", "w": "web"}
_PR_WERT = frozenset({"assignee", "base", "body", "body-file", "head", "label", "milestone", "project", "recover",
                      "reviewer", "repo", "template", "title"})
_PR_UNLESBAR = frozenset({"editor", "fill", "fill-first", "fill-verbose", "web"})
_PR_WAHR = frozenset({"1", "t", "T", "true", "TRUE", "True"})


def _ist_pr_kopf(args: list, args_roh: list = None) -> bool:
    """`gh pr create`, `gh pr new` oder `gh pr <unbestimmt>` (das Wort kann `create` sein)."""
    kopf = _gh_kopf(args, args_roh)
    return kopf[:1] == ("pr",) and kopf[1:] in (("create",), ("new",), (None,))


def _pr_create_befehle(befehl: str, eingabe: dict) -> tuple:
    """`(Zerlegung, Teilbefehle nach `_ist_pr_kopf`)` eines Aufrufs."""
    zerlegung = shellzerlegung.zerlege_mit_text(befehl, hookbasis.start_verzeichnis(eingabe), dict(os.environ))
    return zerlegung, [b for b in zerlegung.befehle if b.name == "gh" and _ist_pr_kopf(b.args, b.args_roh)]


_MARKE_LESBAR = re.compile(shellzerlegung.MARKE_AUF + r"\d*" + shellzerlegung.MARKE_ZU)


def _brace(text: str) -> bool:
    """Brace-Expansion (`{a,b}`, `{1..3}`, verschachtelt): zwischen dem ersten `{` und dem letzten `}` steht `,` oder `..`."""
    auf, zu = text.find("{"), text.rfind("}")
    return 0 <= auf < zu and ("," in text[auf + 1:zu] or ".." in text[auf + 1:zu])


def _expandiert(text: str) -> bool:
    """Steht in `text` eine Expansion (`$`, Backtick, Substitution, Brace-Expansion `{a,b}`/`{1..3}`)? Dann kennt der Hook das
    Wort nicht sicher. Ob die Klammern in Anführungszeichen stehen (dann wörtlich), weiß er nicht: `args_roh` hat sie schon
    entfernt, ein Optionswort `"--{a,b}"` zählt wie `$` in Hochkommas als unklar."""
    return any(z in text for z in ("$", "`", shellzerlegung.MARKE_AUF)) or _brace(text)


def _lesbar(wort: str) -> str:
    """Das Rohwort für eine Meldung: die Marke einer Substitution (private Zeichen, Index) als `$(…)`."""
    return _MARKE_LESBAR.sub("$(…)", wort)


def _pr_optionswoerter(args: list, args_roh: list) -> tuple:
    """`(Optionen, unklare Wörter)`. Die Optionen hinter `gh` stehen als `(Name, roh, wert)` nach pflag: `--name wert`,
    `--name=wert`, `-xwert`, `-x wert`, `-x=wert`, Kurzbündel (`-dB main`); ein Wert-Wort gehört der Option, auch wenn es mit
    `-` beginnt (`--title -d`). Optionen ohne Wert haben `"true"` oder den Wert hinter `=`. `roh` ist der Wert vor, `wert` nach
    der Expansion (None = nicht bestimmbar). Unklar ist jedes Wort, dessen Optionsteil (ohne Wert) oder dessen Positionswort eine
    Expansion enthält: `$FLAG` kann `--draft` sein, der Hook liest es nicht als Option."""
    aus, unklar, i = [], [], 0
    while i < len(args_roh):
        roh, wort = args_roh[i], args[i]
        i += 1
        teil = roh                                                              # das Wort ohne den Wert seiner Option
        if roh.startswith("--"):
            name = roh[2:].split("=", 1)[0]
            ab = len(name) + 3 if "=" in roh else None                          # Index des Werts im Wort
            schritte = [(name, ab)]
            teil = roh if ab is None else roh[:ab]
        elif roh.startswith("-") and roh != "-":
            schritte, j = [], 1
            while j < len(roh) and roh[j] in _PR_KURZ:
                name, rest = _PR_KURZ[roh[j]], roh[j + 1:]
                gleich = rest[:1] == "=" and len(rest) > 1
                if name in _PR_WERT or gleich:                                  # der Rest des Worts ist der Wert
                    schritte.append((name, j + 1 + gleich if rest else None))
                    teil = roh[:j + 1 + gleich] if rest else roh
                    break
                schritte.append((name, None))
                j += 1
        else:
            schritte = []
        if _expandiert(teil):
            unklar.append(_lesbar(roh))
        for name, ab in schritte:
            if ab is not None:
                aus.append((name, roh[ab:], None if wort is None else wort[ab:]))
            elif name in _PR_WERT:                                              # das nächste Wort ist der Wert
                aus.append((name, *((args_roh[i], args[i]) if i < len(args_roh) else (None, None))))
                i += 1
            else:
                aus.append((name, "true", "true"))
    return aus, unklar


def _pr_optionen(args: list, args_roh: list, cat_heredoc) -> dict:
    """Was die Prüfung von den Optionen von `gh pr create` braucht: `quellen` (je `--body`/`-b` und `--body-file`/`-F` ein Paar
    `(Option, Wert)`; Wert None = unlesbar), `base` (letzter Wert, None = nicht bestimmbar, Eintrag fehlt = nicht gesetzt),
    `head` (Liste), `repo` (`-R` gesetzt), `draft` und `unlesbar` (Gründe: `Option --fill`, `Option --web`, nicht bestimmbare Optionswörter …)."""
    woerter, unklar = _pr_optionswoerter(args, args_roh)
    o: dict = {"quellen": [], "head": [], "repo": False, "draft": False,
               "unlesbar": [f"Option {wort} nicht bestimmbar" for wort in unklar]}
    for name, roh, wert in woerter:
        if name == "body":
            o["quellen"].append(("--body", wert if wert is not None else cat_heredoc(roh)))
        elif name == "body-file":
            o["quellen"].append(("--body-file", wert))
        elif name == "base":
            o["base"] = wert
        elif name == "head":
            o["head"].append(wert)
        elif name == "repo":
            o["repo"] = True
        elif name in ("template", "recover"):
            o["unlesbar"].append(f"Option --{name}")
        elif name == "draft" or name in _PR_UNLESBAR:
            if wert is None:
                o["unlesbar"].append(f"Option --{name} mit nicht bestimmbarem Wert")
            elif name == "draft":
                o["draft"] = wert in _PR_WAHR
            elif wert in _PR_WAHR:
                o["unlesbar"].append(f"Option --{name}")
    return o


def _pr_body(b, optionen: dict) -> tuple:
    """`(Text, None)` des Bodys oder `(None, Grund)`, wenn er unlesbar ist (Spec § 4.3). Dass `gh pr create` allein im Aufruf
    steht (sonst könnte ein früherer Teilbefehl die Datei erst schreiben), prüft `_weitere_teilbefehle` vorher."""
    quellen = optionen["quellen"]
    if _gh_kopf(b.args, b.args_roh)[1:] == (None,):
        return None, "Unterbefehl von gh pr nicht bestimmbar"
    if optionen["unlesbar"]:
        return None, ", ".join(optionen["unlesbar"])
    if len(quellen) != 1:
        return None, "kein Body" if not quellen else "mehr als eine Body-Quelle"
    option, wert = quellen[0]
    if option == "--body":
        return (wert, None) if wert is not None else (None, "Body mit nicht bestimmbarer Expansion ($, Backtick, `cat`)")
    if wert is None:
        return None, "Pfad von --body-file nicht bestimmbar"
    if wert == "-":
        return None, "--body-file - liest stdin"
    pfad = os.path.normpath(os.path.join(b.verz, wert))
    echt = os.path.realpath(pfad)                                               # ein Symlink auf die Datei ist dieselbe Datei
    if any(ziel is None for _, ziel, _ in b.umleitungen):
        return None, "Umleitungsziel nicht bestimmbar (`gh … > $VAR`)"
    if any(os.path.realpath(os.path.join(b.verz, ziel)) == echt for _, ziel, _ in b.umleitungen):
        return None, f"{pfad} ist Ausgabe-Ziel desselben Aufrufs (`gh … > datei`)"
    try:
        if not os.path.exists(pfad):
            return None, f"{pfad} (Datei fehlt)"
        if not os.path.isfile(pfad):                                            # FIFO oder `/dev/zero`: Größe 0, nie zu Ende
            return None, f"{pfad} (keine reguläre Datei)"
        with open(pfad, "rb") as datei:
            roh = datei.read(MAX_BODY_BYTES + 1)
        if len(roh) > MAX_BODY_BYTES:
            return None, f"{pfad} (größer als 1 MB)"
        return roh.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n"), None
    except (OSError, UnicodeDecodeError) as fehler:
        return None, f"{pfad} ({type(fehler).__name__})"


def _weitere_teilbefehle(zerlegung, pr_befehle: list) -> list:
    """Die Teilbefehle des Aufrufs außer `gh pr create` (auch mehrere), `cd` samt `|| exit [n]` und dem `cat` eines
    Heredoc-Bodys (`--body "$(cat <<'EOF' …)"`, auch `--body="$(…)"` und `-b"$(…)"`: es gehört zum Body und schreibt nichts)."""
    heredocs = sum(1 for b in pr_befehle for _, roh, _ in _pr_optionswoerter(b.args, b.args_roh)[0]
                   if zerlegung.cat_heredoc(roh) is not None)
    weitere = []
    for x in zerlegung.befehle:
        if any(x is b for b in pr_befehle) or x.name == "cd" or x.cd_fehlerzweig:
            continue
        if x.name == "cat" and not x.args and not x.kette_mehrere and heredocs:
            heredocs -= 1
            continue
        weitere.append(x)
    return weitere


def pruefe_pr(eingabe: dict, kontext: Kontext) -> list:
    """`NS-PR` für `gh pr create` und `gh pr new`: liest den Body aus `--body`, `-b`, dem Heredoc `$(cat <<…)`, `--body-file` oder
    `-F` und prüft ihn mit `prpruefung.pruefe`; ein unlesbarer Body (Spec § 4.3) blockt. Das Feature-File kommt nur aus den
    Startdaten der Marke (ohne sie `NS-MARKE`). Hinweise (kein Block) sind `Ergebnis`se der Art `hinweis`."""
    import prpruefung                                   # erst hier: ein Importfehler trifft nur den Modus `pr`
    befehl = eingabe.get("tool_input", {}).get("command")
    feature_pfad = marke.verlange_daten(eingabe, "auto-feature", "feature_file")
    zerlegung, pr_befehle = _pr_create_befehle(befehl, eingabe)
    weitere = _weitere_teilbefehle(zerlegung, pr_befehle)
    ergebnisse = []
    for b in pr_befehle:
        if b.verz is None:
            ergebnisse.append(Ergebnis("block", "NS-PR", f"Verzeichnis nicht bestimmbar für gh pr create (cd). "
                                                         f"Stattdessen: {ERSATZ_VERZ}."))
            continue
        if not os.path.isdir(b.verz):               # git scheiterte sonst am Start mit `NS-HOOK` („git nicht startbar“): ein Fehler des Befehls
            ergebnisse.append(Ergebnis("block", "NS-PR", f"Verzeichnis {b.verz} für gh pr create existiert nicht (cd). "
                                                         f"Stattdessen: {ERSATZ_VERZ_FEHLT}."))
            continue
        optionen = _pr_optionen(b.args, b.args_roh, zerlegung.cat_heredoc)
        text, grund = _pr_body(b, optionen)
        if text is None:
            ergebnisse.append(Ergebnis("block", "NS-PR", f"Body nicht lesbar: {grund} (command). Stattdessen: {ERSATZ_BODY}."))
            continue
        if weitere:
            # Der Hook rechnet mit dem Stand vor dem Aufruf; ein Teilbefehl davor (`git commit`, `git checkout`, ein Schreiben der
            # Body-Datei) ändert ihn. Der erste macht die Ursache sichtbar (oft `$(…)` oder Backtick in einem Argument).
            erster = weitere[0].name
            if erster:
                welcher = f"`{erster}`"
            elif weitere[0].umleitungen:                # Befehl ohne Namen aus einer Umleitung hinter einer Gruppe
                welcher = "Umleitung hinter einer Gruppe (`{ … } > datei`, `( … ) > datei`)"
            else:
                welcher = "Substitution `$(…)`/Backtick in einem Argument"
            ergebnisse.append(Ergebnis(
                "block", "NS-PR", f"gh pr create steht nicht in einem eigenen Aufruf: weitere Teilbefehle, erster: {welcher} "
                                  f"(command). Stattdessen: {ERSATZ_EIGENER_AUFRUF}."))
            break                                       # einmal je Aufruf, auch bei mehreren `gh pr create`
        basis = optionen["base"] if "base" in optionen else prpruefung.default_basis(kontext.laeufer, b.verz)
        head = (optionen["head"][-1] or "?") if optionen["head"] else None      # "?" ist kein Branch-Name: nicht bestimmbar
        ergebnis = prpruefung.pruefe(kontext.laeufer, b.verz, basis, text, feature_pfad, optionen["draft"],
                                     head=head, fremdes_repo=optionen["repo"], basis_angegeben="base" in optionen)
        ergebnisse += [Ergebnis("block", "NS-PR", a) for a in ergebnis.abweichungen]
        ergebnisse += [Ergebnis("hinweis", "NS-PR", h) for h in ergebnis.hinweise]
    return ergebnisse


# (skill, modus) -> Prüfer(eingabe, kontext) -> Liste von `Ergebnis`; jeder Eintrag hat einen Prüfer.
PRUEFER = {(skill, modus): _kein_pruefer for skill, modi in PRUEFMODI.items() for modus in modi}
for _skill in PRAEFIX_ARTEN:
    PRUEFER[(_skill, "agent")] = pruefe_agent
PRUEFER[("auto-feature", "edit")] = pruefe_code_edit
PRUEFER[("auto-feature", "bash")] = pruefe_auto_bash
PRUEFER[("auto-feature", "pr")] = pruefe_pr
PRUEFER[("auto-feature", "worktree")] = pruefe_branch_worktree
PRUEFER[("pr-review-loop", "edit")] = pruefe_nurlesen_edit
PRUEFER[("pr-review-loop", "bash")] = pruefe_nurlesen_bash
PRUEFER[("fix-findings", "bash")] = pruefe_fixer_bash
PRUEFER[("feature-file", "bash")] = pruefe_ansage_bash
for _modus in AUDIT_MODI:
    PRUEFER[("security-audit", _modus)] = pruefe_audit


def ausweg(skill: str, sitzung: str) -> str:
    """Ende jeder Meldung: der Weg heraus, wenn gar kein Lauf läuft (Skill nur gelesen, Lauf beendet). Bei `security-audit` statt
    des Endbefehls die Abbruch-Zeile: er nennte einer gesteuerten Hauptsession den Weg aus dem Audit (Spec § 4.3)."""
    if skill == "security-audit":
        return AUDIT_ABBRUCH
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


def _ist_pr_create(befehl, eingabe: dict) -> bool:
    """Vorfilter des Modus `pr`: enthält der Aufruf einen Teilbefehl `gh pr create` (oder `new`, oder ein unbestimmtes Wort an
    dieser Stelle)? Kein String und Zerlegungsfehler (`bash` sperrt `gh` dann über das Regelwort) sind kein Treffer."""
    if not isinstance(befehl, str):
        return False
    try:
        return bool(_pr_create_befehle(befehl, eingabe)[1])
    except (shellzerlegung.NichtZerlegbar, Blockiert):
        return False


PROBE_SKILL_PRAEFIX = "probe-"        # Name der Projektkopie, die die Live-Probe aus dem Skill baut (`live_probe_skill`, `live_probe_audit`)


def _ist_eigener_skill(aufgerufen, skill: str) -> bool:
    """Lädt das Skill-Werkzeug diesen Skill erneut? `tool_input.skill` ist `<skill>`, `<plugin>:<skill>` oder `probe-<skill>` (die
    Projektkopie der Live-Probe trägt die Hooks des echten Skills unter diesem Namen). Alles andere, auch kein String, nicht."""
    if not isinstance(aufgerufen, str):
        return False
    name = aufgerufen.rsplit(":", 1)[-1]
    return name in (skill, PROBE_SKILL_PRAEFIX + skill)


def _lauf(skill: str, modus: str, zustand: dict) -> int:
    eingabe = hookbasis.lies_eingabe(hookbasis.stdin_text())
    if eingabe.get("agent_id") is not None:
        return 0
    befehl = eingabe.get("tool_input", {}).get("command") if (
        modus in ("bash", "pr") or (modus in ("audit-werkzeug", "audit-bash") and eingabe.get("tool_name") == "Bash")) else None
    if isinstance(befehl, str):
        if ist_start_oder_ende(befehl):             # frei vor jeder anderen Prüfung, auch bei kaputter Marke
            return 0
        zustand["befehl"] = befehl                  # für das Regelwort beim Fehlerverhalten von `bash`
    if modus == "pr":
        if not _ist_pr_create(befehl, eingabe):
            return 0                                # Vorfilter vor jedem Markenzugriff (Spec § 4.2)
        zustand["pr_create"] = True                 # ab hier sperrt `_fehler` mit aktiver Marke (fail-closed)
    sitzung = marke.sitzung_aus(eingabe)
    if modus == "once":
        marke.once(skill, sitzung)
        return 0
    if modus == "skill":
        aufgerufen = eingabe.get("tool_input", {}).get("skill")
        if aufgerufen == "security-audit":
            marke.beende_eigene(skill, sitzung)
        if _ist_eigener_skill(aufgerufen, skill):       # nach `beende_eigene`: lädt `security-audit` sich selbst, ist die Marke
            marke.entferne_beendete(skill, sitzung)     # eben beendet und fiele sonst weg; `once` legt dann eine schwache an
        return 0                                        # (eine laufende Marke eines anderen Skills bleibt unberührt)
    if modus in AUDIT_MODI:
        zustand["sitzung"] = sitzung            # auch eine unlesbare Audit-Marke sperrt (fail-closed); andere Skills: TF2
    lauf_marke = marke.aktive_marke(skill, sitzung)
    if lauf_marke is None:
        return 0
    zustand["sitzung"] = sitzung                # ab hier gilt der Lauf als festgestellt (Fehlerverhalten)
    marke.auffrischen(skill, sitzung)
    laeufer = GitLaeufer()
    if modus == "pr":
        import prpruefung                           # erst hier: Budget 25 s, ein Importfehler trifft nur diesen Modus
        laeufer = prpruefung.neuer_laeufer()
    ergebnisse = _pruefe(skill, modus, eingabe, Kontext(skill, modus, sitzung, lauf_marke, laeufer))
    verstoesse = [e for e in ergebnisse if e.art == "block"]
    if verstoesse:
        _melde("\n".join(f"{e.regel}: {e.text}" for e in verstoesse) + " " + ausweg(skill, sitzung))
        return 2
    fragen = [e for e in ergebnisse if e.art == "frage"]
    if fragen:                                  # ein Verstoß ging vor: gefragt wird nur, wenn nichts gesperrt ist
        grund = "\n".join(f"{e.regel}: {e.text}" for e in fragen) + " " + ausweg(skill, sitzung)
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                                 "permissionDecisionReason": grund}}), flush=True)
    elif any(e.art == "hinweis" for e in ergebnisse):
        text = " ".join(e.text for e in ergebnisse if e.art == "hinweis")
        print(json.dumps({"systemMessage": text}), flush=True)
    return 0


HANDAUFRUF = "Von Hand prüfen: `pr-check.py pruefe --basis <b> --body-file <f> --feature-file <pfad>` (auto-feature/scripts)."


def _fehler_text(fehler: Exception, art: str, modus: str = "") -> str:
    """Meldung eines eigenen Fehlers mit aktiver Marke. Ein `NS-HOOK` aus dem Prüfer trägt seinen Rat selbst (`wiederholbar`);
    ein Befehl, den der Parser nicht zerlegt, ist ein Fehler des Befehls (ein geschlossenes Anführungszeichen geht durch); bei
    jedem anderen Fehler ändert ein Wiederholen nichts. Im Modus `pr` folgt der Handaufruf der Prüfung."""
    if isinstance(fehler, Blockiert) and fehler.regel == "NS-HOOK":
        text = str(fehler)
    elif isinstance(fehler, shellzerlegung.NichtZerlegbar):
        text = (f"NS-HOOK: Prüfung fehlgeschlagen ({art}). Der Befehl lässt sich nicht sicher zerlegen. "
                "Stattdessen: in einfachere Einzelbefehle aufteilen, Anführungszeichen schließen.")
    else:
        text = str(hookbasis.hook_fehler(art))
    return f"{text} {HANDAUFRUF}" if modus == "pr" else text


def _fehler(skill: str, modus: str, fehler: Exception, zustand: dict) -> int:
    art = hookbasis.fehler_art(fehler)
    sitzung = zustand.get("sitzung")
    if modus == "once":
        hookbasis.fehler_loggen(f"once: Lauf-Marke {skill} nicht angelegt ({art}).")
        return 0
    # Fail-closed: `agent`, `bash` mit Regelwort und `pr` nach erkanntem `gh pr create` (Spec § 4.2), jeweils mit aktiver Marke.
    if sitzung is not None and (modus in FAIL_CLOSED or (modus == "pr" and zustand.get("pr_create"))
                                or (modus == "bash" and REGELWORT_BASH.search(zustand.get("befehl", "")))):
        _melde(f"{_fehler_text(fehler, art, modus)} {ausweg(skill, sitzung)}")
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
