"""PR-Prüfung für `auto-feature` (TF3, Spec § 4): Zählung „Tests im Diff“ und Binär-Check.

Gemeinsame Logik des Hook-Modus `pr` und der CLI `scripts/pr-check.py`. Nur Standardbibliothek, läuft unter
`/usr/bin/python3` 3.9.

Beide Funktionen rechnen gegen `origin/<basis>...HEAD` und lesen `git diff --numstat -z`: `-z` liefert die Pfade
ungequotet (wie `core.quotePath=false` im awk-Rezept; `GitLaeufer._vorspann` reicht `-c <wert>` nicht durch). Scheitert git,
gibt es nie eine leere Zählung, sondern `GitFehler`.
"""
from __future__ import annotations

import re

from hookbasis import GitLaeufer


class GitFehler(Exception):
    """git konnte den Diff gegen `origin/<basis>` nicht liefern (z. B. Ref fehlt lokal); der Text nennt den Grund."""


def neuer_laeufer() -> GitLaeufer:
    """Läufer des Modus `pr`: Budget 25 s, Grenze je git-Aufruf = Restbudget (ein großer Diff braucht länger als 5 s)."""
    return GitLaeufer(budget_s=25.0, je_aufruf_s=25.0)


# Wörtliche Portierung der awk-Regexe aus `SKILL.md` („Befehl für Tests im Diff“), Groß-/Kleinschreibung unterschieden.
# `\Z` statt `$`: Python-`$` passt auch vor einem abschließenden Zeilenumbruch, awk-`$` nur am Ende.
_CONFIG = re.compile(r"\.config\.[^/]+\Z")
_CODE = re.compile(r"\.(ts|tsx|mts|cts|js|jsx|mjs|cjs|py|go|rb|java|kt|rs|cs|php|swift)\Z")
_TEST = re.compile(r"(^|/)(tests?|__tests__|testing|__mocks__|__fixtures__|fixtures)/"
                   r"|test-(helpers|fixtures|utils)"
                   r"|(^|/)conftest\.py\Z"
                   r"|[._-](test|spec|testdaten|setup)\.[^/]+\Z"
                   r"|_test\.(go|py)\Z"
                   r"|(^|/)test_[^/]*\.py\Z")


def _numstat(laeufer: GitLaeufer, repo: str, basis: str, optionen: list) -> list:
    """Einträge `(hinzugefügt, pfad)` von `git diff --numstat -z <optionen> origin/<basis>...HEAD`.

    `hinzugefügt` ist `-` bei Binärdateien. Bei Umbenennung und Kopie steht der neue Pfad im Eintrag (`-z`: ein Kopf
    `<+>\\t<->\\t` mit leerem Pfad, danach alter und neuer Pfad als eigene Felder)."""
    bereich = f"origin/{basis}...HEAD"
    lauf = laeufer.git(["diff", "--numstat", "-z", *optionen, bereich], repo)
    if lauf.returncode != 0:
        zeile = (lauf.stderr.strip().splitlines() or ["kein Text"])[0][:200]
        raise GitFehler(f"git diff {bereich} fehlgeschlagen: {zeile}")
    felder = lauf.stdout.split("\0")
    eintraege = []
    i = 0
    while i < len(felder):
        if not felder[i]:                       # Rest hinter dem letzten NUL
            i += 1
            continue
        hinzu, _, pfad = felder[i].split("\t", 2)
        if pfad:
            i += 1
        else:
            pfad = felder[i + 2]
            i += 3
        eintraege.append((hinzu, pfad))
    return eintraege


def diff_zaehlung(laeufer: GitLaeufer, repo: str, basis: str) -> str:
    """Die Zeile `Test +<t> · Code +<c> · Verhältnis <v>` (Spec § 4.5), Portierung des awk-Rezepts aus `SKILL.md`.

    Zeile für Zeile in dieser Reihenfolge: Binärdatei, Config, keine Code-Endung zählen nicht; Testmuster → Test, sonst Code.
    Umbenennungen zählen als neue Datei (`--no-renames`). Verhältnis `%.1f`, bei Code +0 `–`."""
    test = code = 0
    for hinzu, pfad in _numstat(laeufer, repo, basis, ["--no-renames"]):
        if hinzu == "-" or _CONFIG.search(pfad) or not _CODE.search(pfad):
            continue
        if _TEST.search(pfad):
            test += int(hinzu)
        else:
            code += int(hinzu)
    verhaeltnis = "%.1f" % (test / code) if code else "–"
    return f"Test +{test} · Code +{code} · Verhältnis {verhaeltnis}"


def binaer_dateien(laeufer: GitLaeufer, repo: str, basis: str) -> list:
    """Pfade der Binärdateien im Diff (bei Umbenennung der neue). Ein Steuerzeichen macht eine Datei für git binär,
    ihr Diff wäre im Review unsichtbar (Spec § 4.4 Nr. 4). Mit Umbenennungserkennung wie das bisherige Rezept."""
    return [pfad for hinzu, pfad in _numstat(laeufer, repo, basis, []) if hinzu == "-"]
