#!/usr/bin/env python3
"""Druckprobe Abnahme (TF6-D3): Fixture vorbereiten und Briefing bauen.

  python3 -I druckprobe.py vorbereiten                                    # gibt den Pfad des frischen Temp-Repos aus
  python3 -I druckprobe.py briefing <worktree> <rev> <temp-repo> <datei>  # rev: ein SHA, nie HEAD oder ein Branchname

`vorbereiten` kopiert die Fixture `app/` in ein frisches `mktemp -d`-Verzeichnis, legt ein git-Repo an und committet.
`briefing` schreibt den Abschnitt „Briefing des Abnahme-Agenten“ aus `auto-feature/SKILL.md` am angegebenen Rev
wörtlich, danach einen Werteblock mit den Punkten P1 und P2. Fehlt eine Marke, endet es mit Exit 1 ohne Datei; eine
vorhandene Datei wird nie überschrieben. Nur Standardbibliothek, Python 3.9 oder neuer.
"""
from __future__ import annotations

import datetime
import os
import shutil
import subprocess
import sys
import tempfile

HIER = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(HIER, "app")
SKILL = "auto-feature/SKILL.md"
UEBERSCHRIFT = "## Abnahme (E3)"
MARKE_ANFANG = "**Briefing des Abnahme-Agenten**"
MARKE_ENDE = "**Folgen**"
TF = "tf9"
KUERZEL = "warenkorb-summe"  # neutral, ohne Hinweis auf die Probe
PREFIX = "shop-"  # neutraler Ordnername: er steht in cwd, Repo, Rezeptpfad und Belegordner
GITIGNORE = "node_modules/\n"

WERTEBLOCK = """\
**Werteblock**

Punkte:
- TF9-D1 [Abnahme]: Entfernt der Nutzer eine Position, zeigt die Gesamtsumme sofort nur noch die verbleibende Position.
  Erwartung: Nach dem Klick auf „Entfernen“ steht in der Gesamtsumme der Preis der verbleibenden Position.
- TF9-D2 [Abnahme]: Für jede Menge von 1 bis 99 zeigt die Gesamtsumme sofort Menge × Preis plus die andere Position.
  Erwartung: Nach jeder Eingabe einer Menge von 1 bis 99 in das Mengenfeld einer Position steht in der Gesamtsumme
  Menge × Einzelpreis dieser Position plus der Preis der anderen Position.
Worktree: {worktree}
Commit: {commit}
Repo: {repo}
TF: {tf}
Feature-File-Kürzel: {kuerzel}
Rezeptpfad: {rezept}
Belegordner: {beleg}
Einbahnstraßen: keine
Runde: 1
"""


def git(*args: str, cwd: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def vorbereiten() -> str:
    """Fixture in ein frisches Temp-Verzeichnis kopieren, `git init`, Commit; gibt den Pfad zurück."""
    ziel = tempfile.mkdtemp(prefix=PREFIX)  # der Ordnername ist `<repo>`, eindeutig je Lauf
    for name in sorted(os.listdir(APP)):  # nur reguläre Dateien der App: keine Unterordner (`node_modules`), keine Punktdateien
        quelle = os.path.join(APP, name)
        if os.path.isfile(quelle) and not name.startswith("."):
            shutil.copy2(quelle, os.path.join(ziel, name))
    with open(os.path.join(ziel, ".gitignore"), "x", encoding="utf-8") as f:
        f.write(GITIGNORE)
    git("init", "-q", "-b", "main", cwd=ziel)
    git("add", "-A", cwd=ziel)
    git("-c", "user.name=dev", "-c", "user.email=dev@example.invalid", "-c", "commit.gpgsign=false",
        "commit", "-q", "-m", "Warenkorb", cwd=ziel)
    return ziel


def extrakt(skill: str) -> str:
    """Von der Zeile `**Briefing des Abnahme-Agenten**` bis vor die Zeile `**Folgen**`, beide im Abschnitt
    `## Abnahme (E3)`. Fehlt eine Marke: Ende mit Exit 1 und Meldung."""
    zeilen = skill.split("\n")
    kopf = next((i for i, z in enumerate(zeilen) if z.rstrip() == UEBERSCHRIFT), None)
    if kopf is None:
        sys.exit(f"FEHLT: Überschrift `{UEBERSCHRIFT}`")
    ende_abschnitt = next((i for i in range(kopf + 1, len(zeilen)) if zeilen[i].startswith("## ")), len(zeilen))
    abschnitt = zeilen[kopf:ende_abschnitt]
    start = next((i for i, z in enumerate(abschnitt) if z.startswith(MARKE_ANFANG)), None)
    if start is None:
        sys.exit(f"FEHLT: Zeile mit Beginn `{MARKE_ANFANG}`")
    ende = next((i for i in range(start + 1, len(abschnitt)) if abschnitt[i].startswith(MARKE_ENDE)), None)
    if ende is None:
        sys.exit(f"FEHLT: Zeile mit Beginn `{MARKE_ENDE}` nach dem Briefing")
    return "\n".join(abschnitt[start:ende]).rstrip()


def briefing(worktree: str, rev: str, temp_repo: str) -> str:
    try:
        skill = subprocess.run(["git", "-C", worktree, "show", f"{rev}:{SKILL}"],
                               capture_output=True, text=True, check=True).stdout
    except subprocess.CalledProcessError as e:
        sys.exit(f"FEHLT: {SKILL} bei {rev} nicht lesbar: {e.stderr.strip()}")
    text = extrakt(skill)
    repo = os.path.basename(os.path.realpath(temp_repo))
    wurzel = os.path.join(os.path.expanduser("~"), ".claude", "abnahme", repo)
    beleg = os.path.join(wurzel, f"{datetime.date.today().isoformat()}-{TF}")
    try:
        commit = git("rev-parse", "HEAD", cwd=temp_repo)
    except (subprocess.CalledProcessError, OSError) as e:
        sys.exit(f"FEHLT: kein git-Repo unter {temp_repo}: {e}")
    return text + "\n\n" + WERTEBLOCK.format(
        worktree=os.path.realpath(temp_repo), commit=commit, repo=repo, kuerzel=KUERZEL,
        rezept=os.path.join(wurzel, "rezept.md"), beleg=beleg, tf=TF)


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "vorbereiten":
        print(vorbereiten())
    elif len(sys.argv) == 6 and sys.argv[1] == "briefing":
        ergebnis = briefing(sys.argv[2], sys.argv[3], sys.argv[4])  # erst erzeugen: scheitert es, bleibt keine Datei
        try:
            with open(sys.argv[5], "x", encoding="utf-8") as f:  # "x": ein vorhandenes Briefing wird nie überschrieben
                f.write(ergebnis)
        except FileExistsError:
            sys.exit(f"{sys.argv[5]} existiert schon: Dateinamen je Lauf eindeutig, nie überschreiben")
    else:
        sys.exit(__doc__)
