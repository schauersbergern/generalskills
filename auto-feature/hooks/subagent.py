"""Einstieg der PreToolUse-/Stop-Hooks der Workflow-Subagenten: `subagent.py <modus>`, Hook-JSON auf stdin.

Modi: `bash`, `agent`, `edit`, `handback`, `stop`. Exit 2 + stderr sperrt den Aufruf, Exit 0 ohne Ausgabe trifft
keine Entscheidung. Nur Standardbibliothek, läuft unter `/usr/bin/python3` 3.9.

`bash` und `agent` sperren auch bei jedem eigenen Fehler (`NS-HOOK`, TF1-D6): Ein kaputter Hook ließe sonst
still alles durch, denn jeder andere Exit-Code ist für Claude Code kein Block. `edit`, `handback` und `stop`
sind noch Gerüst (Exit 0); ihre Fehlerbehandlung ohne Sperre (Spec § 9 W4) folgt mit ihrer Prüfung.
"""
from __future__ import annotations

import os
import re
import sys

import hookbasis
import shellzerlegung
from hookbasis import Blockiert, EingabeFehler, GitLaeufer

TEXT_AGENT = (
    "Subagenten dürfen keine weiteren Subagenten starten. "
    "Stattdessen: die Aufgabe selbst erledigen oder im Bericht als offen melden."
)


def _stdin_text() -> str:
    """stdin als strikt dekodiertes UTF-8 (`sys.stdin.read()` läse unter der C-Locale ungültige Bytes als Ersatzzeichen)."""
    roh = sys.stdin.buffer.read()
    try:
        return roh.decode("utf-8")
    except UnicodeDecodeError as fehler:
        raise EingabeFehler("ungültiges UTF-8") from fehler


# Nicht zerlegbare Befehle blocken nur mit einem dieser Wörter (Spec E9); sonst gäbe es Reibung ohne Regel.
REGELWORT = re.compile(r"\b(?:git|cd|pushd|rm)\b", re.I)


def _ort(verz) -> str:
    return verz or "unbekanntes Verzeichnis"


ERSATZ_WERT = "Wert direkt einsetzen, den Pfad wörtlich (Variablen gelten nur im selben Bash-Aufruf)"
# `$NAME`, `${NAME}`, `${NAME:-…}` usw.; Positions- und Sonderparameter (`$1`, `$@`, `$?`) zählen nicht (Spec § 8).
VARIABLE = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)([^}]*)\}|([A-Za-z_][A-Za-z0-9_]*))")
ABSICHERUNG = re.compile(r":?[-?]|:=")        # `${N:-x}`, `${N-x}`, `${N:=x}`, `${N:?x}`, `${N?x}` (Spec § 4.5)


def _ungesetzte_variable(wort: str, gesetzt: set):
    """Name der ersten Variablen in `wort`, die weder gesetzt noch abgesichert ist, sonst None."""
    for m in VARIABLE.finditer(wort):
        name = m.group(1) or m.group(3)
        if name not in gesetzt and not (m.group(1) and ABSICHERUNG.match(m.group(2))):
            return name
    return None


def _pruefe_variablen(befehle: list, gesetzt: set) -> None:
    """`NS-CD`/`NS-RM` (Spec § 4.5): `cd`/`pushd` mit leerem Ziel, `cd`/`pushd`/`rm` mit ungesetzter Variable im Ziel.
    Ein leeres oder ungesetztes Wort fällt weg: `cd` bleibt im Repo, `rm "$x/y"` trifft `/y`."""
    for b in befehle:
        if b.name in ("cd", "pushd"):
            regel = "NS-CD"
            if "" in b.args_roh:
                raise Blockiert(regel, f"{b.name} mit leerem Ziel ({_ort(b.verz)}). Stattdessen: {ERSATZ_WERT}.")
        elif b.name == "rm":
            regel = "NS-RM"
        else:
            continue
        for ziel in b.args_roh:
            name = _ungesetzte_variable(ziel, gesetzt)
            if name is not None:
                raise Blockiert(regel, (
                    f"{b.name} mit ungesetzter Variable ${name} ({_ort(b.verz)}). Stattdessen: {ERSATZ_WERT}."))


def _rekursiv(args: list) -> bool:
    """rm-Optionen vor `--`: `-r`, `-R`, `--recursive`, auch kombiniert (`-rf`, `-fr`)."""
    for a in args:
        if a == "--":
            return False
        if a == "--recursive" or (a.startswith("-") and not a.startswith("--") and ("r" in a or "R" in a)):
            return True
    return False


def _pruefe_rm_kettenanfang(befehle: list) -> None:
    """`rm -r` als erster Befehl einer Kette (Spec § 4.5): ein einzelnes `rm -r <pfad>` bleibt frei."""
    for b in befehle:
        if b.name == "rm" and b.kette_erster and b.kette_mehrere and _rekursiv(b.args_roh):
            raise Blockiert("NS-RM", (
                f"rm -r als erster Befehl einer Kette ({_ort(b.verz)}). Stattdessen: erst "
                "`cd <absoluter Pfad> &&`, oder `rm -r` als eigenen Aufruf mit absolutem Pfad."))


# ---- NS-GIT (Spec § 4.4, § 9 W9, § 10) ------------------------------------------------------------------

ERSATZ_DATEI = ("Datei von Hand zurücknehmen (Edit); alten Inhalt nur zum Lesen per `git show HEAD:<pfad>`, "
                "die eigenen Zeilen per Edit zurücknehmen, nie in die Datei umleiten")
ERSATZ_REV_DATEI = ("eine gelöschte oder fehlende Datei stellt `git show <rev>:<pfad> > <pfad>` wieder her (nur wenn "
                    "die Datei fehlt), einen eigenen Commit nimmt `git revert` zurück")
ERSATZ_BRANCH = "Branch nicht wechseln, die Hauptsession legt Worktrees an"
ERSATZ_STASH = "von Hand zurücknehmen oder alten Stand per `git show HEAD:<pfad>` lesen (nur lesen, nie in die Datei umleiten)"
ERSATZ_REBASE = "Verlauf nicht umschreiben, Fehler mit neuem Commit korrigieren"
ERSATZ_RESET = "Verlauf nicht umschreiben; Prüfer nehmen von Hand zurück, Implementierer korrigieren mit neuem Commit"
ERSATZ_PUSH = "nicht pushen, das macht die Hauptsession"
ERSATZ_EINSPIELEN = "nicht einspielen, das entscheidet die Hauptsession"
ERSATZ_CLEAN = "nichts Unversioniertes löschen; eigene Dateien einzeln entfernen"
ERSATZ_WORKTREE = "Worktrees legt die Hauptsession an"
ERSATZ_BRANCHES = "Branches verwaltet die Hauptsession"
ERSATZ_VERZEICHNIS = "absoluten Pfad mit `git -C <pfad>` angeben"
GIT_FREI = "In einem Wegwerf-Repo unter `mktemp -d` sind diese Befehle erlaubt."
UNBESTIMMT_WORT = "\0"          # ersetzt ein nicht bestimmbares Argument (kein Optionszeichen, kein Pfad)

# Globale git-Optionen mit eigenem Argument (`-C x`, `--git-dir x` oder `--git-dir=x`).
GLOBAL_MIT_ARGUMENT = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--super-prefix"}
BRANCH_AENDERT = {"--delete", "--move", "--force"}      # Kurzformen (`-d -D -m -M -f`, auch gebündelt): `_kurz`
GIT_OPTION_MIT_WERT = re.compile(r"^--(git-dir|work-tree)=")      # die übrigen `--opt=wert` sind ein Wort wie jede Option


def _kurz(arg: str, buchstaben: str) -> bool:
    """Gebündelte Kurzoptionen (`-fd`) mit einem der Buchstaben."""
    return arg.startswith("-") and not arg.startswith("--") and any(c in arg[1:] for c in buchstaben)


def _vor_doppelstrich(rest: list) -> list:
    return rest[:rest.index("--")] if "--" in rest else rest


def _restore_nur_index(rest: list) -> bool:
    """`restore --staged` ohne `-W`/`--worktree` ändert nur den Index (Spec § 9)."""
    opts = _vor_doppelstrich(rest)
    index = any(a == "--staged" or _kurz(a, "S") for a in opts)
    arbeitsbaum = any(_kurz(a, "W") or (a.startswith("--w") and "--worktree".startswith(a)) for a in opts)
    return index and not arbeitsbaum


def _reset_nur_pfade(rest: list) -> bool:
    """`reset [-q] [HEAD] -- <pfad>…` ohne Modus-Option ändert nur den Index (Spec § 9)."""
    i = 0
    while i < len(rest) and rest[i] in ("-q", "--quiet"):
        i += 1
    if rest[i:i + 1] == ["HEAD"]:
        i += 1
    return rest[i:i + 1] == ["--"] and len(rest) > i + 1


def _branch_aendert(rest: list) -> bool:
    for a in _vor_doppelstrich(rest):
        if a in BRANCH_AENDERT or _kurz(a, "dDmMf"):
            return True
    return False


def _ersatz_git(sub: str, rest: list):
    """Ersatztext, wenn `git <sub> <rest>` in einem echten Repo gesperrt ist; None, wenn der Aufruf frei ist."""
    if sub == "restore":
        return None if _restore_nur_index(rest) else ERSATZ_DATEI
    if sub == "switch":
        return ERSATZ_BRANCH
    if sub == "checkout":
        if "--" not in rest:
            return f"{ERSATZ_BRANCH}; eine Datei: {ERSATZ_DATEI}"
        vor = [a for a in rest[:rest.index("--")] if not a.startswith("-")]
        return f"{ERSATZ_DATEI}; {ERSATZ_REV_DATEI}" if vor else ERSATZ_DATEI
    if sub == "stash":
        return None if rest[:1] in (["list"], ["show"]) else ERSATZ_STASH
    if sub == "reset":
        return None if _reset_nur_pfade(rest) else ERSATZ_RESET
    if sub == "rebase":
        return ERSATZ_REBASE
    if sub == "push":
        return ERSATZ_PUSH
    if sub in ("merge", "pull", "cherry-pick"):
        return ERSATZ_EINSPIELEN
    if sub == "clean":
        return ERSATZ_CLEAN
    if sub == "worktree":
        return ERSATZ_WORKTREE if rest[:1] in (["add"], ["remove"], ["move"], ["prune"]) else None
    if sub == "branch":
        return ERSATZ_BRANCHES if _branch_aendert(rest) else None
    return None


def _git_aufruf(args: list):
    """Zerlegt die Argumente von `git`: (`-C`-Pfade, `--git-dir`, `--work-tree`, Unterbefehl, Rest).

    Werte, die nicht bestimmbar sind, bleiben `None`; ein unbestimmbarer Unterbefehl ist `None` (frei, Spec § 8).
    """
    c_pfade, git_dir, work_tree = [], None, None
    i = 0
    while i < len(args):
        a = args[i]
        if a is None or not a.startswith("-"):
            break
        wert = args[i + 1] if i + 1 < len(args) else ""
        if a in GLOBAL_MIT_ARGUMENT:
            if a == "-C":
                c_pfade.append(wert)
            elif a == "--git-dir":
                git_dir = (wert,)
            elif a == "--work-tree":
                work_tree = (wert,)
            i += 2
            continue
        m = GIT_OPTION_MIT_WERT.match(a)
        if m and m.group(1) == "git-dir":
            git_dir = (a[len("--git-dir="):],)
        elif m and m.group(1) == "work-tree":
            work_tree = (a[len("--work-tree="):],)
        i += 1
    unterbefehl = args[i] if i < len(args) else None
    rest = [UNBESTIMMT_WORT if a is None else a for a in args[i + 1:]]
    return c_pfade, git_dir, work_tree, unterbefehl, rest


def _aufloesen(pfad, basis):
    """Absoluter Pfad von `pfad` (relativ zu `basis`); None, wenn nicht bestimmbar."""
    if pfad is None:
        return None
    if os.path.isabs(pfad):
        return os.path.normpath(pfad)
    return None if basis is None else os.path.normpath(os.path.join(basis, pfad))


def _wirksam(verz, c_pfade: list):
    """Verzeichnis nach den `-C`-Pfaden in Reihenfolge (`-C ""` ändert nichts)."""
    for pfad in c_pfade:
        verz = _aufloesen(pfad, verz)
    return verz


def _umgebungswert(b, name: str):
    """(gesetzt, Wert) von `name` für diesen Befehl: Zuweisung davor vor einem früheren `export`.
    Leer gilt als nicht gesetzt; Wert None = nicht bestimmbar."""
    if name in b.env_zuw:
        wert = b.env_zuw[name]
    elif name in b.exportiert:
        wert = b.exportiert[name]
    else:
        return False, None
    if wert is None:
        return True, None
    if "$" in wert or shellzerlegung.MARKE_AUF in wert:
        return True, None
    return wert != "", wert


def _git_umgebung(b, git_dir, work_tree, verz):
    """(git_opts, env_extra) für `repo_art`, oder None, wenn `--git-dir`/`--work-tree`/`GIT_*` nicht bestimmbar sind.
    Die Optionen gehen vor die Umgebungsvariablen; relative Pfade gelten ab dem wirksamen Verzeichnis."""
    git_opts, env_extra = [], {}
    for opt, name, wert in (("--git-dir", "GIT_DIR", git_dir), ("--work-tree", "GIT_WORK_TREE", work_tree)):
        if wert is not None:
            roh = wert[0]
        else:
            gesetzt, roh = _umgebungswert(b, name)
            if not gesetzt:
                continue
        pfad = _aufloesen(roh, verz)
        if pfad is None:
            return None
        if wert is not None:
            git_opts.append(f"{opt}={pfad}")
        else:
            env_extra[name] = pfad
    return git_opts, env_extra


def _pruefe_git(befehle: list, eingabe: dict, laeufer: GitLaeufer) -> None:
    """`NS-GIT`: gesperrte Unterbefehle in echten Repos und bei unbestimmbarem Verzeichnis. Freie Aufrufe brauchen kein git."""
    gemerkt = {}
    for b in befehle:
        if b.name != "git":
            continue
        c_pfade, git_dir, work_tree, sub, rest = _git_aufruf(b.args)
        if sub is None:
            continue
        ersatz = _ersatz_git(sub, rest)
        if ersatz is None:
            continue
        orte = [_wirksam(b.verz, c_pfade)]
        if b.alt_verz is not None:                  # ein gescheitertes cd davor: der Befehl läuft dort
            orte.append(_wirksam(b.alt_verz, c_pfade))
        for ort in dict.fromkeys(orte):
            umgebung = ([], {}) if ort is None else _git_umgebung(b, git_dir, work_tree, ort)
            if umgebung is None:
                art = "unbestimmt"
            else:
                schluessel = (ort, tuple(umgebung[0]), tuple(sorted(umgebung[1].items())))
                if schluessel not in gemerkt:
                    gemerkt[schluessel] = hookbasis.repo_art(ort, umgebung[0], umgebung[1], eingabe, laeufer)
                art = gemerkt[schluessel]
            if art == "echt":
                raise Blockiert("NS-GIT", f"git {sub} ist in einem echten Repo gesperrt ({_ort(ort)}). "
                                          f"Stattdessen: {ersatz}. {GIT_FREI}")
            if art == "unbestimmt":
                raise Blockiert("NS-GIT", f"git {sub} bei nicht bestimmbarem Verzeichnis oder Repo ({_ort(ort)}). "
                                          f"Stattdessen: {ERSATZ_VERZEICHNIS}. {GIT_FREI}")


def _pruefe_bash(befehl: str, eingabe: dict) -> int:
    """Zerlegt den Befehl und wendet die Regeln an (`NS-CD`, `NS-RM`, `NS-GIT`); eine Regel wirft `Blockiert`."""
    verz = hookbasis.start_verzeichnis(eingabe)
    laeufer = GitLaeufer()
    try:
        befehle = shellzerlegung.zerlege(befehl, verz, dict(os.environ))
        gesetzt = shellzerlegung.gesetzte_variablen(befehl) | set(os.environ)
    except shellzerlegung.NichtZerlegbar as grund:
        wort = REGELWORT.search(befehl)
        if wort is None:
            return 0
        raise Blockiert("NS-HOOK", (
            f"Befehl nicht sicher zerlegbar ({grund}) und enthält {wort.group(0)!r} ({_ort(verz)}). "
            "Stattdessen: in einfachere Einzelbefehle aufteilen, Anführungszeichen schließen."))
    _pruefe_variablen(befehle, gesetzt)
    _pruefe_rm_kettenanfang(befehle)
    _pruefe_git(befehle, eingabe, laeufer)
    return 0


def _modus_bash(eingabe: dict) -> int:
    befehl = eingabe.get("tool_input", {}).get("command")
    if not isinstance(befehl, str):
        raise EingabeFehler("command ist kein String")
    return _pruefe_bash(befehl, eingabe)


def _modus_agent(eingabe: dict) -> int:
    # Ohne agent_id läuft der Agent-Typ als Hauptthread; dort gehört der Agent-Aufruf zur Arbeit.
    if eingabe.get("agent_id") is None:
        return 0
    raise Blockiert("NS-AGENT", TEXT_AGENT)


SPERRENDE_MODI = {"bash": _modus_bash, "agent": _modus_agent}
GERUEST_MODI = ("edit", "handback", "stop")


def _melde(text: str) -> None:
    print(text, file=sys.stderr)


def main(argv: list[str]) -> int:
    modus = argv[0] if argv else ""
    if modus in GERUEST_MODI:
        return 0
    if modus not in SPERRENDE_MODI:
        _melde(str(hookbasis.hook_fehler(f"unbekannter Modus {modus!r}")))
        return 2
    try:
        return SPERRENDE_MODI[modus](hookbasis.lies_eingabe(_stdin_text()))
    except Blockiert as block:
        _melde(str(block))
        return 2
    except Exception as fehler:
        art = str(fehler) if isinstance(fehler, EingabeFehler) else type(fehler).__name__
        _melde(str(hookbasis.hook_fehler(art)))
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
