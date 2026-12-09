"""Gemeinsame Basis der Hook-Modi (Spec § 4.2): Eingabe lesen, Block-Meldungen, wirksames Startverzeichnis.

Nur Standardbibliothek, läuft unter `/usr/bin/python3` 3.9.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time


class Blockiert(Exception):
    """Eine Regel sperrt den Aufruf. `regel` ist die volle ID (`NS-AGENT`), `text` der Rest der Meldung.

    Meldungsform: `NS-<REGEL>: <was gesperrt ist> (<Ort>). Stattdessen: <Ersatz>.`
    """

    def __init__(self, regel: str, text: str, art: str = ""):
        super().__init__(f"{regel}: {text}")
        self.regel = regel
        self.text = text
        self.art = art          # nur bei `NS-HOOK`: die Art des eigenen Fehlers, ohne den Satz zur Sperre


class EingabeFehler(Exception):
    """Die Hook-Eingabe ist unbrauchbar; der Text nennt die Art des Fehlers für die Meldung `NS-HOOK`."""


def hook_fehler(art: str, wiederholbar: bool = False) -> Blockiert:
    """Block wegen eines eigenen Fehlers des Hooks (TF1-D6): ein kaputter Hook darf nicht still alles durchlassen.

    `wiederholbar`: Der Fehler kann beim nächsten Versuch ausbleiben (git zu langsam, Zeitbudget aufgebraucht). Der Rat
    lautet dann „noch einmal“; bei allen anderen Fehlern („bleibt gesperrt“) hilft ein Wiederholen nicht.
    """
    folge = ("Der Aufruf wurde nicht ausgeführt. Versuche ihn noch einmal; scheitert er erneut, melde das im Bericht."
             if wiederholbar else
             "Der Aufruf bleibt gesperrt, bis der Hook läuft; melde das im Bericht.")
    return Blockiert("NS-HOOK", f"Prüfung fehlgeschlagen ({art}). {folge}", art)


def lies_eingabe(text: str) -> dict:
    """Hook-JSON als Objekt; `tool_input` ist, wenn vorhanden, ebenfalls ein Objekt."""
    try:
        eingabe = json.loads(text)
    except ValueError as fehler:
        raise EingabeFehler("ungültiges JSON") from fehler
    if not isinstance(eingabe, dict):
        raise EingabeFehler("Eingabe ist kein Objekt")
    if "tool_input" in eingabe and not isinstance(eingabe["tool_input"], dict):
        raise EingabeFehler("tool_input ist kein Objekt")
    return eingabe


def stdin_text() -> str:
    """stdin als strikt dekodiertes UTF-8 (`sys.stdin.read()` läse unter der C-Locale ungültige Bytes als Ersatzzeichen)."""
    roh = sys.stdin.buffer.read()
    try:
        return roh.decode("utf-8")
    except UnicodeDecodeError as fehler:
        raise EingabeFehler("ungültiges UTF-8") from fehler


def fehler_art(fehler: Exception) -> str:
    """Die Art eines eigenen Fehlers für die Meldung `NS-HOOK` (ohne den Satz zur Sperre)."""
    if isinstance(fehler, Blockiert):
        return fehler.art or fehler.text
    if isinstance(fehler, EingabeFehler):
        return str(fehler)
    return f"{type(fehler).__name__}: {fehler}"[:200]


def start_verzeichnis(eingabe: dict) -> str:
    """Wirksames Startverzeichnis des Befehls: `cwd` der Eingabe als absoluter `realpath`, sonst das des Hooks."""
    cwd = eingabe.get("cwd")
    return os.path.realpath(cwd) if cwd is not None else os.getcwd()


# ---- Zustand und eigene Fehler (Spec § 4.7, § 9 W4, § 10) --------------------------------------------------------

LOG_NAME = "hookfehler.log"
LOG_MAX_ZEILEN = 1000


def zustand_ordner() -> str:
    """`~/.claude/state/generalskills`: Vormerkungen der Agenten und das Fehlerlog (`HOME` des Hooks)."""
    return os.path.join(os.path.expanduser("~"), ".claude", "state", "generalskills")


def _log_anhaengen(zeile: str) -> None:
    ordner = zustand_ordner()
    os.makedirs(ordner, exist_ok=True)
    pfad = os.path.join(ordner, LOG_NAME)
    fd = os.open(pfad, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, (zeile + "\n").encode("utf-8"))
    finally:
        os.close(fd)
    with open(pfad, encoding="utf-8", errors="replace") as datei:
        zeilen = datei.read().splitlines()
    if len(zeilen) > LOG_MAX_ZEILEN:
        rest = pfad + f".{os.getpid()}.neu"
        with open(rest, "w", encoding="utf-8") as datei:
            datei.write("\n".join(zeilen[-LOG_MAX_ZEILEN:]) + "\n")
        os.replace(rest, pfad)


def fehler_loggen(text: str) -> None:
    """Eigener Fehler ohne jede Ausgabe: nur eine Zeile in `hookfehler.log` (höchstens 1000), nie eine Ausnahme."""
    meldung = "NS-HOOK: " + " ".join(text.split())
    try:
        _log_anhaengen(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {meldung}")
    except Exception:
        pass


def fehler_melden(text: str) -> None:
    """Eigener Fehler eines nie sperrenden Modus (`edit`, `handback`, `stop`): sichtbar, aber ohne Block.

    stdout bekommt `{"systemMessage": "NS-HOOK: <text>"}` (Exit 0 des Aufrufers), `hookfehler.log` eine Zeile
    (höchstens 1000). Scheitert das Log (z. B. nicht beschreibbares `HOME`), bleibt die Meldung auf stdout.
    """
    try:
        print(json.dumps({"systemMessage": "NS-HOOK: " + " ".join(text.split())}), flush=True)
    except (OSError, ValueError):
        pass
    fehler_loggen(text)


# ---- Sitzungsordner (Agenten-Vormerkungen und Lauf-Marken) -----------------------------------------------------

ID_MUSTER = re.compile(r"[A-Za-z0-9_-]+")
AUFRAEUM_TAGE = 7


def juengste_mtime(ordner: str) -> float:
    """Jüngste mtime der Dateien im Ordner; ohne Dateien die des Ordners."""
    zeiten = [e.stat(follow_symlinks=False).st_mtime for e in os.scandir(ordner)]
    return max(zeiten) if zeiten else os.stat(ordner).st_mtime


def aufraeumen(wurzel: str) -> None:
    """Löscht Sitzungsordner, deren jüngste Datei älter als 7 Tage ist; nur Ordner mit passendem Namen, keine Links (auch nicht die Wurzel).

    Nebensache nach der Vormerkung (`subagent.py`) und dem Anlegen eines Markenordners (`marke.py`): Ein Ordner, den
    ein anderer Hook gerade abräumt oder den dieser Hook nicht löschen kann, bleibt liegen. Er meldet sich nicht als
    Fehler der Vormerkung und hält das Aufräumen der übrigen nicht auf."""
    if os.path.islink(wurzel):                       # ein Link auf einen fremden Ordner: dort nichts löschen
        return
    grenze = time.time() - AUFRAEUM_TAGE * 86400
    for eintrag in os.scandir(wurzel):
        try:
            if ID_MUSTER.fullmatch(eintrag.name) and eintrag.is_dir(follow_symlinks=False):
                if juengste_mtime(eintrag.path) < grenze:
                    shutil.rmtree(eintrag.path)
        except OSError:
            continue


# ---- Temp-Wurzeln und Repo-Art (Spec § 4.2, § 9 W5/W7, § 10) ----------------------------------------------------

FESTE_TEMP_WURZELN = ("/tmp", "/private/tmp", "/var/folders", "/private/var/folders")


def _realpaths(pfade) -> list:
    """Die Pfade als `realpath` (`unter` vergleicht ebenfalls nur `realpath`s, also zählt die Rohform nicht).
    Die Wurzel `/` trifft nur sich selbst: `unter` verlangt `<wurzel>/` als Anfang, `//` kommt nie vor."""
    aus = []
    for pfad in pfade:
        p = os.path.realpath(pfad)
        if p not in aus:
            aus.append(p)
    return aus


def temp_wurzeln(eingabe: dict) -> list:
    """Temp-Wurzeln: die festen, `$TMPDIR` des Hooks und `scratchpad_dir` der Eingabe, als `realpath`
    (`/var/folders` und `/private/var/folders` ergeben dieselbe Wurzel).

    `$TMPDIR` und `scratchpad_dir` zählen nur, wenn sie nicht leer und absolut sind: `realpath("")` oder
    `realpath(".")` wäre das Arbeitsverzeichnis und machte jedes Repo darunter zum Wegwerf-Repo.
    """
    kandidaten = list(FESTE_TEMP_WURZELN)
    for roh in (os.environ.get("TMPDIR"), eingabe.get("scratchpad_dir")):
        if isinstance(roh, str) and os.path.isabs(roh):
            kandidaten.append(roh)
    return _realpaths(kandidaten)


def echt_wurzeln() -> list:
    """Testnaht `NS_HOOK_ECHT` (mit `:` getrennte Pfade; leere Elemente fallen weg): Repos darunter gelten als echt."""
    roh = os.environ.get("NS_HOOK_ECHT") or ""
    return _realpaths([p for p in roh.split(":") if p])


def unter(pfad: str, wurzeln: list) -> bool:
    """`realpath(pfad)` liegt in oder unter einer der Wurzeln (die Wurzeln stehen schon als `realpath` da)."""
    p = os.path.realpath(pfad)
    return any(p == w or p.startswith(w + os.sep) for w in wurzeln)


def ist_temp(pfad: str, eingabe: dict) -> bool:
    """`pfad` liegt unter einer Temp-Wurzel (`temp_wurzeln`) und nicht unter einer `NS_HOOK_ECHT`-Wurzel (TF2 Spec § 4.4).

    Der Vorrang von `NS_HOOK_ECHT` ist die Testnaht: Fixtures liegen unter `mkdtemp`, gelten aber als echt."""
    return unter(pfad, temp_wurzeln(eingabe)) and not unter(pfad, echt_wurzeln())


GIT_SICHER = ["-c", "core.fsmonitor=false", "--no-optional-locks"]
# Von der Umgebung des Hooks geerbt würden diese Variablen das Repo des Agenten verbergen oder verfälschen.
GIT_GEERBT = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_CEILING_DIRECTORIES")
FILTER_EINTRAG = re.compile(r"^filter\.(.+)\.(clean|smudge|process|required)$", re.I)


def _vorspann(args: list) -> list:
    """Die führenden globalen Optionen (`--git-dir=…`, `--work-tree=…`) vor dem Unterbefehl."""
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 1
    return args[:i]


class GitLaeufer:
    """Startet git für den Hook: gehärtet, mit Zeitgrenze (`min(je_aufruf_s, Restbudget)`, Budget je Hook-Lauf).

    Standard: Budget 7 s, höchstens 5 s je Aufruf. Der Modus `pr` rechnet länger (Budget und Grenze je Aufruf 25 s)."""

    def __init__(self, budget_s: float = 7.0, je_aufruf_s: float = 5.0):
        self._ende = time.monotonic() + budget_s
        self._je_aufruf_s = je_aufruf_s

    def git(self, args: list, cwd: str, env_extra: dict = None) -> subprocess.CompletedProcess:
        """`git -c core.fsmonitor=false --no-optional-locks <Filter aus> <args>` in `cwd`.

        `env_extra` (nur `GIT_DIR`/`GIT_WORK_TREE` aus dem Befehl des Agenten) kommt zur bereinigten Umgebung.
        Timeout und erschöpftes Budget sperren mit `NS-HOOK` (kein Zustand, nicht durchlassen).
        """
        env = {k: v for k, v in os.environ.items() if k not in GIT_GEERBT}
        env.update(LC_ALL="C", GIT_TERMINAL_PROMPT="0")
        env.update(env_extra or {})
        filter_opts = self._filter_optionen(args, cwd, env)
        return self._lauf([*GIT_SICHER, *filter_opts, *args], cwd, env)

    def _lauf(self, argv: list, cwd: str, env: dict) -> subprocess.CompletedProcess:
        rest = min(self._je_aufruf_s, self._ende - time.monotonic())
        if rest <= 0:
            raise hook_fehler("git: Zeitbudget des Hooks erschöpft", wiederholbar=True)
        try:
            return subprocess.run(["git", *argv], cwd=cwd, env=env, capture_output=True, encoding="utf-8",
                                  errors="replace", stdin=subprocess.DEVNULL, timeout=rest)
        except subprocess.TimeoutExpired:
            raise hook_fehler("git nicht rechtzeitig fertig", wiederholbar=True) from None
        except OSError as fehler:
            raise hook_fehler(f"git nicht startbar: {type(fehler).__name__}") from fehler

    def _filter_optionen(self, args: list, cwd: str, env: dict) -> list:
        """`-c`-Optionen, die alle Filter-Treiber des Repos (z. B. LFS) ohne Kommando laufen lassen (`bash-guard.py:916`)."""
        lauf = self._lauf([*GIT_SICHER, *_vorspann(args), "config", "-z", "--get-regexp", r"^filter\."], cwd, env)
        namen = set()                               # ohne Treffer (oder kein Repo) ist die Ausgabe leer
        for eintrag in lauf.stdout.split("\0"):
            m = FILTER_EINTRAG.match(eintrag.split("\n", 1)[0])
            if m:
                namen.add(m.group(1))
        opts = []
        for n in sorted(namen):
            opts += ["-c", f"filter.{n}.clean=", "-c", f"filter.{n}.process=", "-c", f"filter.{n}.required=false"]
        return opts


def existierender_vorfahre(verz: str) -> str:
    while not os.path.isdir(verz):
        eltern = os.path.dirname(verz)
        if eltern == verz:
            break
        verz = eltern
    return verz


def _art_im_verzeichnis(ort: str, git_opts: list, env_extra: dict, wurzeln: list, laeufer: GitLaeufer) -> str:
    lauf = laeufer.git([*git_opts, "rev-parse", "--path-format=absolute", "--git-common-dir"], ort, env_extra)
    if lauf.returncode != 0:
        if "not a git repository" in lauf.stderr:
            return "kein"
        zeile = (lauf.stderr.strip().splitlines() or ["kein Text"])[0][:120]
        raise hook_fehler(f"git rev-parse in {ort}: {zeile}")
    gemeinsam = lauf.stdout.strip()
    if not gemeinsam:
        raise hook_fehler(f"git rev-parse in {ort}: leere Ausgabe")
    if unter(gemeinsam, echt_wurzeln()):
        return "echt"
    return "wegwerf" if unter(gemeinsam, wurzeln) else "echt"


def _work_tree(git_opts: list, env_extra: dict):
    for opt in git_opts:
        if opt.startswith("--work-tree="):
            return opt[len("--work-tree="):]
    return env_extra.get("GIT_WORK_TREE") or None


def repo_art(verz, git_opts: list, env_extra: dict, eingabe: dict, laeufer: GitLaeufer) -> str:
    """Art des Repos, in dem ein git-Befehl in `verz` läuft: `echt`, `wegwerf`, `kein` oder `unbestimmt`.

    `git_opts`: `--git-dir=<abs>`, `--work-tree=<abs>` aus dem Befehl; `env_extra`: `GIT_DIR`, `GIT_WORK_TREE`.
    Ein nicht existierendes Verzeichnis wird über den nächsten existierenden Elternordner eingestuft; ohne Repo
    gilt es unter einer Temp-Wurzel als Wegwerf-Repo (frisches `mktemp -d` ohne `git init`). Ein Work-Tree wird
    getrennt eingestuft (Spec § 10): außerhalb der Temp-Wurzeln oder in einem echten Repo ist der Befehl echt.
    """
    if verz is None:
        return "unbestimmt"
    wurzeln = temp_wurzeln(eingabe)
    existiert = os.path.isdir(verz)
    art = _art_im_verzeichnis(verz if existiert else existierender_vorfahre(verz), git_opts, env_extra,
                              wurzeln, laeufer)
    if art == "kein" and not existiert and unter(verz, wurzeln):
        art = "wegwerf"
    work_tree = _work_tree(git_opts, env_extra)
    if work_tree is not None:
        if not unter(work_tree, wurzeln) or repo_art(work_tree, [], {}, eingabe, laeufer) == "echt":
            return "echt"
    return art
