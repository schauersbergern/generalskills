"""Einstieg der PreToolUse-/Stop-Hooks der Workflow-Subagenten: `subagent.py <modus>`, Hook-JSON auf stdin.

Modi: `bash`, `agent`, `browser` (TF6 Spec § 4.10), `edit`, `handback`, `stop`, dazu `lesen` und `werkzeug` (nur Audit-Regeln, TF4 Spec § 4.4). Exit 2 +
stderr sperrt den Aufruf, Exit 0 ohne Ausgabe trifft keine Entscheidung. Nur Standardbibliothek, läuft unter
`/usr/bin/python3` 3.9.

Audit-Regeln von `security-audit` (TF4): Sie greifen nur mit `agent_id` und aktiver Marke `security-audit` der `session_id`
(eine unlesbare Marke gilt wie in TF2 als aktiv); sonst wirkt jeder Modus wie vor TF4. `auditregeln` wird erst nach dem Fund der
aktiven Marke importiert. Mit aktiver Marke sperrt jeder eigene Fehler (`NS-HOOK`, fail-closed), auch in `edit` und den neuen Modi
`lesen` und `werkzeug`; der Audit-Block in `edit` läuft vor der schonenden Behandlung, die jede andere Ausnahme verschluckt.

`bash`, `agent` und `browser` sperren auch bei jedem eigenen Fehler (`NS-HOOK`, TF1-D6): Ein kaputter Hook ließe sonst
still alles durch, denn jeder andere Exit-Code ist für Claude Code kein Block. `edit`, `handback` und `stop`
(NS-ENDSTAND) sperren nie wegen eines eigenen Fehlers (Spec § 9 W4; einzige Ausnahme der Audit-Block von `edit`, siehe oben): Edit und
Übergabe sind vorgeschriebene Schritte, ein deterministischer Fehler kostete sonst jedes Edit oder jeden Bericht. Sie fangen darum jede Ausnahme
selbst ab (`onFailure: block` machte aus Exit 1 einen Block) und melden sie über `hookbasis.fehler_melden`.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shlex
import sys
import unicodedata

import hookbasis
import shellzerlegung
from hookbasis import Blockiert, EingabeFehler, GitLaeufer

TEXT_AGENT = (
    "Subagenten dürfen keine weiteren Subagenten starten. "
    "Stattdessen: die Aufgabe selbst erledigen oder im Bericht als offen melden."
)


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
                "`cd <absoluter Pfad> &&`, oder `/bin/rm -r` als eigenen Aufruf mit absolutem Pfad."))


# ---- NS-GIT (Spec § 4.4, § 9 W9, § 10) ------------------------------------------------------------------

ERSATZ_DATEI = ("Datei von Hand zurücknehmen (Edit); alten Inhalt nur zum Lesen per `git show HEAD:<pfad>`, "
                "die eigenen Zeilen per Edit zurücknehmen, nie in die Datei umleiten")
ERSATZ_REV_DATEI = ("eine gelöschte oder fehlende Datei stellt `git show <rev>:<pfad> > <pfad>` wieder her (nur wenn "
                    "die Datei fehlt), einen eigenen Commit nimmt `git revert` zurück")
ERSATZ_BRANCH = "Branch nicht wechseln, die Hauptsession legt Worktrees an"
ERSATZ_STASH = "von Hand zurücknehmen oder alten Stand per `git show HEAD:<pfad>` lesen (nur lesen, nie in die Datei umleiten)"
ERSATZ_REBASE = "Verlauf nicht umschreiben, Fehler mit neuem Commit korrigieren"
ERSATZ_RESET = ("Verlauf nicht umschreiben; Prüfer nehmen von Hand zurück, Implementierer korrigieren mit neuem Commit; "
                "nur Dateien aus dem Index nehmen geht mit `git reset -- <pfad>`")
ERSATZ_PUSH = "nicht pushen, das macht die Hauptsession"
ERSATZ_EINSPIELEN = "nicht einspielen, das entscheidet die Hauptsession"
ERSATZ_CLEAN = "nichts Unversioniertes löschen; eigene Dateien einzeln entfernen, Unversioniertes ansehen mit `git status --short`"
ERSATZ_WORKTREE = "Worktrees legt die Hauptsession an"
ERSATZ_HEAD_UMSTELLEN = "HEAD und Arbeitsbaum ändert die Hauptsession; den Verlauf nur lesen (`git log`, `git show`)"
ERSATZ_BRANCHES = "Branches verwaltet die Hauptsession"
ERSATZ_VERZEICHNIS = ("den Pfad wörtlich als `git -C <absoluter Pfad>` angeben, ohne Variable, `$(…)` oder Glob; ein Wegwerf-Repo legt "
                      "`d=$(mktemp -d) && cd \"$d\" || exit 1` an (ohne `-p` und Vorlage)")
ERSATZ_CD_PRUEFEN = "das `cd` prüfen: `cd <pfad> && …` oder `cd <pfad> || exit 1`"
GIT_FREI = "In einem Wegwerf-Repo unter `mktemp -d` sind diese Befehle erlaubt."
UNBESTIMMT_WORT = "\0"          # ersetzt ein nicht bestimmbares Argument (kein Optionszeichen, kein Pfad)

# Globale git-Optionen mit eigenem Argument (`-C x`, `--git-dir x` oder `--git-dir=x`).
GLOBAL_MIT_ARGUMENT = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env", "--super-prefix"}
BRANCH_AENDERT = ("--delete", "--move", "--force")      # Kurzformen (`-d -D -m -M -f`, auch gebündelt): `_kurz`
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
    """Git nimmt jeden eindeutigen Präfix einer Langoption (`--del`, `--mov`); `--format` ist kein Präfix davon."""
    for a in _vor_doppelstrich(rest):
        if _kurz(a, "dDmMf") or (a.startswith("--") and len(a) > 2 and any(o.startswith(a) for o in BRANCH_AENDERT)):
            return True
    return False


BISECT_LESEND = ("log", "visualize", "view", "terms", "help")
SYMBOLIC_REF_MIT_WERT = ("-m", "--message")


def _lang_praefix(arg: str, option: str) -> bool:
    """Git nimmt jeden eindeutigen Präfix einer Langoption (`--del`); `--opt=wert` zählt ohne den Wert."""
    name = arg.split("=", 1)[0]
    return arg.startswith("--") and len(name) > 2 and option.startswith(name)


def _symbolic_ref_aendert(rest: list) -> bool:
    """`symbolic-ref <name> <ziel>` setzt, `-d`/`--delete` löscht; `symbolic-ref [--short] [-q] <name>` liest nur.
    Hinter `--` stehen nur noch Namen (git setzt auch dann)."""
    positional, i, nach_doppelstrich = 0, 0, False
    while i < len(rest):
        a = rest[i]
        if nach_doppelstrich or not a.startswith("-"):
            positional += 1
        elif a == "--":
            nach_doppelstrich = True
        elif _lang_praefix(a, "--delete") or _kurz(a, "d"):
            return True
        elif a in SYMBOLIC_REF_MIT_WERT or (_lang_praefix(a, "--message") and "=" not in a):
            i += 1                                  # `-m`/`--message` nimmt ein Argument
        i += 1
    return positional > 1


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
    # Ändern HEAD, Index oder Worktree über Edit und Commit hinaus (Spec E3): `bisect` (checkt Commits aus),
    # `sparse-checkout` (ändert den Worktree), `filter-branch` (schreibt den Verlauf um), `symbolic-ref` (setzt HEAD).
    if sub == "bisect":
        return None if rest[:1] and rest[0] in BISECT_LESEND else ERSATZ_HEAD_UMSTELLEN
    if sub == "sparse-checkout":
        return None if rest[:1] == ["list"] else ERSATZ_HEAD_UMSTELLEN
    if sub == "filter-branch":
        return ERSATZ_REBASE
    if sub == "symbolic-ref":
        return ERSATZ_HEAD_UMSTELLEN if _symbolic_ref_aendert(rest) else None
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
    """Absoluter Pfad von `pfad` (relativ zu `basis`); None, wenn nicht bestimmbar (auch mit Glob-Zeichen)."""
    if pfad is None or shellzerlegung.hat_glob(pfad):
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
            nur_falls_cd_scheitert = ort != orte[0]
            umgebung = ([], {}) if ort is None else _git_umgebung(b, git_dir, work_tree, ort)
            art = "unbestimmt" if umgebung is None else hookbasis.repo_art(ort, umgebung[0], umgebung[1], eingabe, laeufer)
            if art == "echt" and nur_falls_cd_scheitert:
                raise Blockiert("NS-GIT", f"git {sub} liefe in einem echten Repo ({_ort(ort)}), falls das `cd` davor "
                                          f"scheitert. Stattdessen: {ERSATZ_CD_PRUEFEN}. {GIT_FREI}")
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
        if eingabe.get("tool_name") == "Monitor" and befehl is None:
            return 0                  # eine Monitor-Variante ohne Shell-Befehl (etwa ein WebSocket-Monitor)
        raise EingabeFehler("command ist kein String")
    _pruefe_bash(befehl, eingabe)
    _audit_pruefung("bash", eingabe, {})              # nach den TF1-Regeln; ein Fehler sperrt hier ohnehin (`main`)
    return 0


def _modus_agent(eingabe: dict) -> int:
    # Ohne agent_id läuft der Agent-Typ als Hauptthread; dort gehört der Agent-Aufruf zur Arbeit.
    if eingabe.get("agent_id") is None:
        return 0
    raise Blockiert("NS-AGENT", TEXT_AGENT)


# ---- NS-ENDSTAND (Spec § 4.7, § 9 W4/W8/W9/Klein, § 10) ---------------------------------------------------------

ERSATZ_ENDSTAND = ("committen, wenn dein Briefing Commits erlaubt, sonst von Hand zurücknehmen (Edit; "
                   "gestagte Stände mit `git restore --staged <pfad>`); danach erneut übergeben.")
ZUSATZ_STOP = "Gib danach deinen vollständigen Bericht erneut als letzte Antwort aus."


def _ids(eingabe: dict):
    """(session_id, agent_id), wenn beide als Pfadteile taugen; sonst None (Modus ohne Wirkung, Spec § 9).
    Ohne `agent_id` läuft der Agent-Typ als Hauptthread."""
    ids = (eingabe.get("session_id"), eingabe.get("agent_id"))
    if all(isinstance(i, str) and hookbasis.ID_MUSTER.fullmatch(i) for i in ids):
        return ids
    return None


def _inhalt_hash(pfad: str):
    """sha256 des Inhalts, None wenn die Datei fehlt (oder keine reguläre Datei ist)."""
    if not os.path.isfile(pfad):
        return None
    h = hashlib.sha256()
    try:
        with open(pfad, "rb") as datei:
            for block in iter(lambda: datei.read(1 << 20), b""):
                h.update(block)
    except FileNotFoundError:
        return None
    return h.hexdigest()


class AgentenZustand:
    """Die Dateien eines Agenten unter `<Zustandsordner>/agenten/<session_id>/`: `<agent_id>.jsonl` (Vormerkung)
    und `<agent_id>.handback` (`ok` oder `abgelehnt`)."""

    def __init__(self, session: str, agent: str):
        self.wurzel = os.path.join(hookbasis.zustand_ordner(), "agenten")
        self.ordner = os.path.join(self.wurzel, session)
        self.vormerkung = os.path.join(self.ordner, agent + ".jsonl")
        self.handback = os.path.join(self.ordner, agent + ".handback")

    def _lies(self):
        """(Pfad -> sha256 vor dem ersten Edit, Pfad -> Index-Stand zur selben Zeit). Bei mehreren Zeilen zur selben
        Datei gilt die erste; eine nicht lesbare Zeile (abgebrochener Schreibvorgang) fällt weg. Ohne Schlüssel `index`
        (Index nicht bestimmbar) fehlt der Pfad in der zweiten Tabelle."""
        try:
            with open(self.vormerkung, encoding="utf-8", errors="replace") as datei:
                zeilen = datei.read().splitlines()
        except FileNotFoundError:
            return {}, {}
        hashes, indexe = {}, {}
        for zeile in zeilen:
            try:
                eintrag = json.loads(zeile)
                pfad, vorher = eintrag["pfad"], eintrag["vorher"]
            except (ValueError, KeyError, TypeError):
                continue
            if isinstance(pfad, str) and (vorher is None or isinstance(vorher, str)) and pfad not in hashes:
                hashes[pfad] = vorher
                if isinstance(eintrag.get("index"), str):
                    indexe[pfad] = eintrag["index"]
        return hashes, indexe

    def eintraege(self) -> dict:
        """Pfad -> sha256 vor dem ersten Edit (None: fehlte)."""
        return self._lies()[0]

    def indexe(self) -> dict:
        """Pfad -> Index-Stand vor dem ersten Edit (`_index_staende`; leer: nicht im Index)."""
        return self._lies()[1]

    def merke(self, pfad: str, vorher, index=None) -> None:
        """Hängt eine Zeile an (`O_APPEND`, ein `write`: sicher bei parallelen Aufrufen). Das führende Zeilenende trennt
        sie von einer Zeile, deren Schreibvorgang ohne Zeilenende abbrach (Platte voll); sonst ginge die neue mit der
        kaputten verloren. Leere Zeilen liest `eintraege` als unlesbar und lässt sie weg."""
        os.makedirs(self.ordner, exist_ok=True)
        eintrag = {"pfad": pfad, "vorher": vorher}
        if index is not None:
            eintrag["index"] = index
        zeile = "\n" + json.dumps(eintrag) + "\n"
        fd = os.open(self.vormerkung, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, zeile.encode("utf-8"))
        finally:
            os.close(fd)

    def handback_wert(self):
        try:
            with open(self.handback, encoding="utf-8", errors="replace") as datei:
                return datei.read().strip()
        except FileNotFoundError:
            return None

    def setze_handback(self, wert: str) -> None:
        os.makedirs(self.ordner, exist_ok=True)
        with open(self.handback, "w", encoding="utf-8") as datei:
            datei.write(wert + "\n")

    def loesche_handback(self) -> None:
        with contextlib.suppress(FileNotFoundError):
            os.remove(self.handback)

    def loesche_vormerkung(self) -> None:
        with contextlib.suppress(FileNotFoundError):
            os.remove(self.vormerkung)

    def loesche_alles(self) -> None:
        for pfad in (self.vormerkung, self.handback):
            with contextlib.suppress(FileNotFoundError):
                os.remove(pfad)
        with contextlib.suppress(OSError):           # leer, wenn dies der letzte Agent der Sitzung war
            os.rmdir(self.ordner)


def _bearbeiteter_pfad(eingabe: dict) -> str:
    """`file_path` (Edit/Write/MultiEdit) oder `notebook_path` (NotebookEdit) als absoluter `realpath`."""
    werkzeug = eingabe.get("tool_input", {})
    roh = werkzeug.get("file_path") or werkzeug.get("notebook_path")
    if not isinstance(roh, str) or not roh:
        raise EingabeFehler("kein file_path oder notebook_path in tool_input")
    return os.path.realpath(os.path.join(hookbasis.start_verzeichnis(eingabe), roh))


def _modus_edit(eingabe: dict) -> int:
    """Vormerkung (Spec § 4.7): beim ersten Edit einer Datei ihren Stand vor dem Edit festhalten. Sperrt nie."""
    ids = _ids(eingabe)
    if ids is None:
        return 0
    pfad = _bearbeiteter_pfad(eingabe)
    zustand = AgentenZustand(*ids)
    zustand.loesche_handback()                        # neue Arbeit, etwa nach einer Fortsetzung per SendMessage
    if pfad in zustand.eintraege():
        return 0
    neu = not os.path.exists(zustand.vormerkung)
    zustand.merke(pfad, _inhalt_hash(pfad), _index_vormerken(pfad))
    if neu:
        hookbasis.aufraeumen(zustand.wurzel)
    return 0


def _git_ort(eltern: str, laeufer: GitLaeufer):
    """(Toplevel, Präfix) des Work-Trees, in dem der existierende Ordner liegt; None im Git-Verzeichnis (`.git/…`,
    auch das Worktree-gitdir) oder ohne Repo. Toplevel und Präfix kommen von git, nie aus dem Text des Pfads:
    Schreibweise (APFS) und `..` im relativen Pfad ließen `git status` sonst scheitern."""
    lauf = laeufer.git(["rev-parse", "--is-inside-git-dir", "--show-toplevel", "--show-prefix"], eltern)
    zeilen = lauf.stdout.split("\n")
    if zeilen[0] == "true":                        # `--show-toplevel` scheitert dort, die erste Zeile steht schon da
        return None
    if lauf.returncode != 0:
        if "not a git repository" in lauf.stderr:
            return None
        zeile = (lauf.stderr.strip().splitlines() or ["kein Text"])[0][:120]
        raise hookbasis.hook_fehler(f"git rev-parse in {eltern}: {zeile}")
    if len(zeilen) < 3 or not zeilen[1]:
        raise hookbasis.hook_fehler(f"git rev-parse in {eltern}: leere Ausgabe")
    return os.path.realpath(zeilen[1]), zeilen[2]


def _gross_klein_egal(ordner: str) -> bool:
    """Das Dateisystem unterscheidet Groß- und Kleinschreibung im Ordner nicht (APFS-Standard)."""
    eltern, name = os.path.split(ordner)
    getauscht = name.swapcase()
    if not name or getauscht == name:
        return False
    try:
        return os.path.samefile(ordner, os.path.join(eltern, getauscht))
    except OSError:
        return False


def _gleiche_datei(toplevel: str, eintrag: str, pfad: str) -> bool:
    """Meint der status-Eintrag (relativ zum Toplevel) die vorgemerkte Datei? Über die Datei, nicht über den Text:
    `samefile` kennt Groß-/Kleinschreibung und Unicode-Normalisierung des Dateisystems. Fehlt eine der Dateien
    (gelöscht), zählt derselbe Ordner und ein Name gleich nach NFC (ohne Groß-/Kleinschreibung, wo das Dateisystem sie
    nicht unterscheidet)."""
    kandidat = os.path.join(toplevel, eintrag)
    try:
        return os.path.samefile(kandidat, pfad)
    except OSError:
        pass
    k_ordner, k_name = os.path.split(kandidat)
    p_ordner, p_name = os.path.split(pfad)
    try:
        gleicher_ordner = os.path.samefile(k_ordner, p_ordner)
    except OSError:
        gleicher_ordner = os.path.realpath(k_ordner) == os.path.realpath(p_ordner)
    if not gleicher_ordner:
        return False
    k_name, p_name = (unicodedata.normalize("NFC", n) for n in (k_name, p_name))
    if _gross_klein_egal(p_ordner):
        k_name, p_name = k_name.casefold(), p_name.casefold()
    return k_name == p_name


def _index_staende(toplevel: str, dateien: list, laeufer: GitLaeufer) -> dict:
    """Pfad -> Index-Stand (`<Modus> <Blob> <Stufe>`, bei Konflikten mehrere, mit `;` verbunden; leer: nicht im Index).
    `dateien` und der Filter wie bei `_mit_eintrag`."""
    lauf = laeufer.git(["ls-files", "-s", "-z", "--", *(f":(literal,icase){relativ}" for _pfad, relativ in dateien)],
                       toplevel)
    if lauf.returncode != 0:
        zeile = (lauf.stderr.strip().splitlines() or ["kein Text"])[0][:120]
        raise hookbasis.hook_fehler(f"git ls-files in {toplevel}: {zeile}")
    eintraege = [e.split("\t", 1)[::-1] for e in lauf.stdout.split("\0") if "\t" in e]      # (Name, Meta)
    return {pfad: ";".join(sorted(meta for name, meta in eintraege if _gleiche_datei(toplevel, name, pfad)))
            for pfad, _relativ in dateien}


def _index_vormerken(pfad: str):
    """Index-Stand der Datei bei der Vormerkung; None, wenn er sich nicht bestimmen lässt (kein Repo, git scheitert):
    Dann zählt der Index dieser Datei bei der Übergabe nicht, und die Vormerkung bleibt eine Nebensache."""
    try:
        laeufer = GitLaeufer()
        eltern = hookbasis.existierender_vorfahre(os.path.dirname(pfad))
        ort = _git_ort(eltern, laeufer)
        if ort is None:
            return None
        toplevel, praefix = ort
        return _index_staende(toplevel, [(pfad, praefix + os.path.relpath(pfad, eltern))], laeufer)[pfad]
    except Exception:
        return None


def _mit_eintrag(toplevel: str, dateien: list, laeufer: GitLaeufer) -> dict:
    """Die vorgemerkten Pfade, zu denen `git status` einen Eintrag hat (geändert, gelöscht, neu; nicht: sauber oder
    ignoriert), mit der Index-Spalte X des Eintrags (` `, `?` oder ein Buchstabe: der Index weicht von HEAD ab).
    `dateien`: (Pfad, Pfadfilter relativ zum Toplevel). Der Filter ist `literal` (kein Glob, keine Magie
    im Dateinamen) und `icase` (APFS); zugeordnet wird über die Datei."""
    lauf = laeufer.git(["status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all", "--",
                        *(f":(literal,icase){relativ}" for _pfad, relativ in dateien)], toplevel)
    if lauf.returncode != 0:
        zeile = (lauf.stderr.strip().splitlines() or ["kein Text"])[0][:120]
        raise hookbasis.hook_fehler(f"git status in {toplevel}: {zeile}")
    eintraege = [(e[3:], e[0]) for e in lauf.stdout.split("\0") if len(e) > 3]
    aus = {}
    for pfad, _relativ in dateien:
        spalte = next((x for e, x in eintraege if _gleiche_datei(toplevel, e, pfad)), None)
        if spalte is not None:
            aus[pfad] = spalte
    return aus


def _zaehlende_dateien(zustand: AgentenZustand, eingabe: dict):
    """(zaehlend, fehler): Vorgemerkte Dateien in echten Repos mit uncommitteter Änderung gegenüber dem Stand vor dem
    ersten Edit, als (Pfad, Art, gestagt) mit Art `neu`, `gelöscht`, `geändert` oder `gestagt` (Inhalt wie vor dem Edit,
    aber ein Index-Eintrag, den es bei der Vormerkung nicht gab), und die Arten der Fehler.

    Gruppiert nach `realpath` und `--show-toplevel`: Ein gemeinsames `git status` über Dateien aus zwei Worktrees
    scheitert mit „outside repository“. Ein Fehler in einer Gruppe verwirft die übrigen Funde nicht (Spec § 13.4).
    """
    eintraege, indexe = zustand._lies()
    laeufer = GitLaeufer()
    fehler = []
    orte = {}                    # existierender Elternordner -> (Toplevel, Präfix) oder None
    echt = {}                    # Toplevel -> gilt als echtes Repo?
    je_toplevel = {}

    def merke_fehler(f: Exception) -> None:
        art = hookbasis.fehler_art(f)
        if art not in fehler:
            fehler.append(art)

    for pfad in eintraege:
        eltern = hookbasis.existierender_vorfahre(os.path.dirname(pfad))
        try:
            if eltern not in orte:
                orte[eltern] = None
                orte[eltern] = _git_ort(eltern, laeufer)
            if orte[eltern] is None:
                continue
            toplevel, praefix = orte[eltern]
            if toplevel not in echt:
                echt[toplevel] = False
                echt[toplevel] = hookbasis.repo_art(toplevel, [], {}, eingabe, laeufer) == "echt"
        except Exception as f:
            merke_fehler(f)
            continue
        if echt[toplevel]:
            relativ = praefix + os.path.relpath(pfad, eltern)
            je_toplevel.setdefault(toplevel, []).append((pfad, relativ))
    zaehlend = []
    for toplevel, dateien in je_toplevel.items():
        try:
            mit_eintrag = _mit_eintrag(toplevel, dateien, laeufer)
        except Exception as f:
            merke_fehler(f)
            continue
        relativ = dict(dateien)
        try:                                              # Index-Stände jetzt (Vergleich mit der Vormerkung unten)
            index_jetzt = _index_staende(toplevel, [(p, relativ[p]) for p in mit_eintrag], laeufer) if mit_eintrag else {}
        except Exception as f:
            merke_fehler(f)
            index_jetzt = {}
        for pfad in mit_eintrag:
            try:                                          # eine unlesbare Datei verwirft keinen Fund einer anderen
                jetzt = _inhalt_hash(pfad)
            except OSError as f:
                merke_fehler(f)
                continue
            # Der Index zählt nur, wenn er von HEAD abweicht (Spalte X; sonst hülfe `git restore --staged` nicht) und von
            # dem bei der Vormerkung mitgemerkten Stand: ein fremd vorgestagter bleibt frei.
            gestagt = (pfad in indexe and pfad in index_jetzt and mit_eintrag[pfad] not in " ?"
                       and index_jetzt[pfad] != indexe[pfad])
            if jetzt != eintraege[pfad]:
                art = "gelöscht" if jetzt is None else "neu" if eintraege[pfad] is None else "geändert"
            elif gestagt:
                art = "gestagt"
            else:
                continue
            zaehlend.append((pfad, art, gestagt))
    return zaehlend, fehler


def _endstand_block(zaehlend: list, stop: bool) -> Blockiert:
    zeilen = ["uncommittete eigene Änderungen an"]
    for pfad, art, gestagt in zaehlend:
        q = shlex.quote(pfad)
        # Ein gestagter Eintrag bleibt nach dem Zurücknehmen des Inhalts im Index (`AD`, `MM`) und käme mit dem
        # nächsten `git commit` der Hauptsession mit; `git restore --staged` ändert nur den Index (frei, Spec § 9).
        index = f"; gestagt: Index mit `git restore --staged {q}` zurücknehmen"
        if art == "neu":        # `/bin/rm` stellt den Stand vor dem ersten Edit her (die Datei fehlte); mit Commit gilt es nicht.
                                # Der Programmpfad umgeht ein `rm`-Alias oder eine Funktion in der Shell des Betreibers.
            zusatz = f" (neu angelegt; ohne Commit entfernen mit `/bin/rm {q}`{index if gestagt else ''})"
        elif art == "gelöscht":  # ein Edit kann eine fehlende Datei nicht anlegen
            zusatz = (" (gelöscht; ohne Commit wiederherstellen per Write, alten Inhalt zum Lesen per `git show HEAD:<pfad>`"
                      f"{index if gestagt else ''})")
        elif art == "gestagt":
            zusatz = f" (gestagt; ohne Commit Index mit `git restore --staged {q}` zurücknehmen)"
        else:
            zusatz = f" ({art}{index if gestagt else ''})"
        zeilen.append(f"  {pfad}{zusatz}")
    text = "\n".join(zeilen) + f"\nStattdessen: {ERSATZ_ENDSTAND}"
    return Blockiert("NS-ENDSTAND", text + (f" {ZUSATZ_STOP}" if stop else ""))


def _modus_handback(eingabe: dict) -> int:
    """Prüfung bei der Übergabe (`SubagentHandback`): uncommittete eigene Änderungen sperren sie."""
    ids = _ids(eingabe)
    if ids is None:
        return 0
    zustand = AgentenZustand(*ids)
    zaehlend, fehler = _zaehlende_dateien(zustand, eingabe)
    if fehler:
        _melde_fehler("handback", fehler)
    if zaehlend:
        with contextlib.suppress(OSError):            # die Sperre geht vor einem Fehler beim Merken
            zustand.setze_handback("abgelehnt")
        raise _endstand_block(zaehlend, stop=False)
    if not fehler and os.path.exists(zustand.vormerkung):
        zustand.setze_handback("ok")                  # nach einer teilweisen Prüfung prüft `stop` noch einmal
        zustand.loesche_vormerkung()                  # der Lauf ist abgeschlossen; eine Fortsetzung beginnt mit neuem Stand
    return 0


def _modus_stop(eingabe: dict) -> int:
    """Rückfall (`SubagentStop`): ohne geprüfte Übergabe dieselbe Prüfung. Räumt die Dateien nur bei sauberem Stand ab."""
    ids = _ids(eingabe)
    if ids is None:
        return 0
    zustand = AgentenZustand(*ids)
    if zustand.handback_wert() == "ok" or eingabe.get("stop_hook_active"):
        return 0
    zaehlend, fehler = _zaehlende_dateien(zustand, eingabe)
    if fehler:
        _melde_fehler("stop", fehler)
    if zaehlend:
        raise _endstand_block(zaehlend, stop=True)
    if not fehler:
        zustand.loesche_alles()
    return 0


# ---- Audit-Regeln von `security-audit` (TF4 Spec § 4.4) ---------------------------------------------------------

AUDIT = "security-audit"
AUDIT_ABBRUCH = "Audit abgebrochen? Nur auf Anweisung des Users: Endbefehl aus Schritt 8 von `security-audit`."


def _audit_marke(eingabe: dict, zustand: dict):
    """Die aktive Audit-Marke, wenn ein Subagent (`agent_id`) in einer Sitzung mit aktiver Marke läuft, sonst `None`. Eine
    unlesbare Marke wirft `ValueError`; `zustand["audit"]` ist dann schon gesetzt (der Fehler sperrt, fail-closed)."""
    if eingabe.get("agent_id") is None:
        return None
    import marke
    try:
        sitzung = marke.sitzung_aus(eingabe)
    except ValueError:
        return None
    zustand["audit"] = True
    try:
        lauf = marke.aktive_marke(AUDIT, sitzung)
    except ValueError as fehler:
        if not isinstance(fehler.__cause__, NotADirectoryError):
            raise                                     # unlesbare oder kaputte Marke: gilt als aktiv
        lauf = None                                   # ein Pfadteil ist eine Datei (Zustandsordner unmöglich): keine Marke
    return lauf


def _audit_bash(befehl: str, eingabe: dict, daten: dict):
    """Bash im Audit: nur ein einzelner einfacher `poc.py`-Aufruf (ohne Wrapper, Zuweisung, Umleitung, Verkettung); NS-HOST und
    NS-NETZ zuerst, damit die Meldung die Grundregel nennt, sonst `NS-SKRIPT`. Das schließt auch `marke.py ende` aus."""
    import auditregeln
    verz = hookbasis.start_verzeichnis(eingabe)
    try:
        befehle = shellzerlegung.zerlege(befehl, verz, dict(os.environ))
    except shellzerlegung.NichtZerlegbar:
        befehle = None
    treffer = auditregeln.pruefe_host(befehle) if befehle is not None else None
    skript = auditregeln.einfacher_skriptaufruf(befehl, daten["skill_ordner"], ("poc",))
    treffer = treffer or auditregeln.pruefe_netz_bash(befehl, skript)
    if treffer or skript == "poc":
        return treffer
    return "NS-SKRIPT", ("Bash im Audit nur als einzelner einfacher `poc.py`-Aufruf (command). Stattdessen: "
                         "`python3 -I <Skill-Ordner>/scripts/poc.py …` ohne Wrapper, Zuweisung, Umleitung und Verkettung; "
                         "Lesen mit Read, Grep und Glob.")


def _audit_pruefung(modus: str, eingabe: dict, zustand: dict) -> None:
    """Wendet die Audit-Regeln des Modus (`bash`, `edit`, `lesen`, `werkzeug`) an; eine Sperre wirft `Blockiert`."""
    lauf = _audit_marke(eingabe, zustand)
    if lauf is None:
        return
    import auditregeln
    daten = lauf.get("daten") or {}
    werkzeug = eingabe.get("tool_input") or {}
    if modus != "werkzeug" and not daten.get("skill_ordner"):         # schwache Marke (`once`): der Start im Skill fehlt
        raise Blockiert("NS-MARKE", ("Lauf-Marke von security-audit ohne skill_ordner (Marke). Stattdessen: den Audit "
                                     f"abbrechen und der Hauptsession melden, dass sein Startbefehl fehlt. {AUDIT_ABBRUCH}"))
    if modus == "bash":
        treffer = _audit_bash(werkzeug.get("command"), eingabe, daten)
    elif modus == "edit":
        treffer = auditregeln.pruefe_schreiben(werkzeug.get("file_path") or werkzeug.get("notebook_path"), daten, eingabe)
    elif modus == "lesen":
        treffer = auditregeln.pruefe_lesen(eingabe, daten)
    else:
        treffer = auditregeln.pruefe_werkzeug(eingabe.get("tool_name"), werkzeug, "sub")
    if treffer:
        raise Blockiert(treffer[0], f"{treffer[1]} {AUDIT_ABBRUCH}")


def _audit_tor(modus: str, eingabe: dict) -> int:
    """Audit-Regeln für `edit`, `lesen`, `werkzeug`: 0 frei, 2 gesperrt. Ein eigener Fehler sperrt mit aktiver Marke
    (`NS-HOOK`), ohne Marke wird er nur gemeldet (der Aufruf läuft weiter)."""
    zustand: dict = {}
    try:
        _audit_pruefung(modus, eingabe, zustand)
    except Blockiert as block:
        _melde(str(block))
        return 2
    except Exception as fehler:
        if zustand.get("audit"):
            _melde(f"{hookbasis.hook_fehler(hookbasis.fehler_art(fehler))} {AUDIT_ABBRUCH}")
            return 2
        _melde_fehler(modus, [hookbasis.fehler_art(fehler)])
    return 0


def _modus_audit(modus: str) -> int:
    """`lesen` und `werkzeug`: nur Audit-Regeln; ohne Audit-Marke Exit 0, auch bei unlesbarer Eingabe."""
    try:
        eingabe = hookbasis.lies_eingabe(hookbasis.stdin_text())
    except Exception as fehler:
        _melde_fehler(modus, [hookbasis.fehler_art(fehler)])
        return 0
    return _audit_tor(modus, eingabe)


# ---- NS-BROWSER (TF6 Spec § 4.10) --------------------------------------------------------------------------------

def _modus_browser(eingabe: dict) -> int:
    """`browser`: nur lokale Ursprünge in `browser_navigate` und `browser_tabs` (`new`), kein `browser_run_code_unsafe`.
    Unabhängig von `agent_id`: Ein Agent-Typ als Hauptthread (`claude --agent`) ist ebenso ein Workflow-Agent. Die Regeln
    (`browserregel`) werden erst hier importiert, damit ein Importfehler nicht über `bash` jeden Bash-Aufruf sperrt."""
    if "tool_input" not in eingabe:
        raise EingabeFehler("tool_input fehlt")
    if not isinstance(eingabe.get("tool_name"), str):
        raise EingabeFehler("tool_name fehlt")
    import browserregel
    browserregel.pruefe(eingabe["tool_name"], eingabe["tool_input"])
    return 0


SPERRENDE_MODI = {"bash": _modus_bash, "agent": _modus_agent, "browser": _modus_browser}
SCHONENDE_MODI = {"edit": _modus_edit, "handback": _modus_handback, "stop": _modus_stop}


def _melde(text: str) -> None:
    print(text, file=sys.stderr)


def _melde_fehler(modus: str, arten: list) -> None:
    """Eigener Fehler eines nie sperrenden Modus. Die `systemMessage` sieht nur der User, nicht der Subagent."""
    hookbasis.fehler_melden(f"{modus}: Prüfung fehlgeschlagen ({'; '.join(arten)}); die Prüfung entfällt "
                            "(für die betroffenen Dateien), der Aufruf läuft weiter.")


def _schonender_modus(modus: str) -> int:
    """`edit`, `handback`, `stop`: nur `NS-ENDSTAND` sperrt (Exit 2); jeder eigene Fehler wird gemeldet, Exit 0."""
    try:
        eingabe = hookbasis.lies_eingabe(hookbasis.stdin_text())
        if modus == "edit":                               # Audit-Block vor der schonenden Behandlung, die Fehler verschluckt
            sperre = _audit_tor("edit", eingabe)
            if sperre:
                return sperre
        return SCHONENDE_MODI[modus](eingabe)
    except Exception as fehler:
        if isinstance(fehler, Blockiert) and fehler.regel == "NS-ENDSTAND":
            _melde(str(fehler))
            return 2
        _melde_fehler(modus, [hookbasis.fehler_art(fehler)])
    return 0


def main(argv: list[str]) -> int:
    modus = argv[0] if argv else ""
    if modus in SCHONENDE_MODI:
        return _schonender_modus(modus)
    if modus in ("lesen", "werkzeug"):
        return _modus_audit(modus)
    if modus not in SPERRENDE_MODI:
        _melde(str(hookbasis.hook_fehler(f"unbekannter Modus {modus!r}")))
        return 2
    try:
        return SPERRENDE_MODI[modus](hookbasis.lies_eingabe(hookbasis.stdin_text()))
    except Blockiert as block:
        _melde(str(block))
        return 2
    except Exception as fehler:
        art = str(fehler) if isinstance(fehler, EingabeFehler) else type(fehler).__name__
        _melde(str(hookbasis.hook_fehler(art)))
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
