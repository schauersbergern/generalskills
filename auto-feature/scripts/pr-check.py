#!/usr/bin/env python3
"""PR-Prüfung für `auto-feature`, von Hand aufrufbar (Spec TF3 § 4.8). Nur Standardbibliothek, läuft unter /usr/bin/python3 3.9.

  pr-check.py zaehle --basis <b> [--repo <pfad>]
  pr-check.py pruefe --basis <b> --body-file <f> [--feature-file <pfad>] [--draft] [--repo <pfad>]

zaehle: Binär-Check (Zeilen `BINÄR: <datei>` je Binärdatei oder `Binär-Check: leer`) und die Zeile
`Test +<t> · Code +<c> · Verhältnis <v>`, gerechnet gegen `origin/<b>...HEAD` (vorher `git fetch`). Exit 0; Bedienfehler und
git-Fehler (z. B. `origin/<b>` fehlt lokal) Exit 2 mit Meldung auf stderr, ohne Zählzeile.

pruefe: dieselbe Prüfung wie der Hook vor `gh pr create` (Draft, Basis und Kopf, Branch-Name, Binär-Check, Herkunft, Tests im
Diff, DoD): jede Abweichung eine Zeile auf stdout, Exit 1; ohne Abweichung `pr-check: ok` (plus Hinweise, z. B. „DoD nicht
geprüft“ ohne `--feature-file`), Exit 0. Bedienfehler (Body nicht lesbar, git nicht startbar, `--repo` fehlt) Exit 2 mit
Meldung auf stderr.

Die Logik steht in `../hooks/prpruefung.py`; der Hook-Modus `pr` nutzt dieselbe.
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "hooks"))
import prpruefung  # noqa: E402
from hookbasis import Blockiert  # noqa: E402


def zaehle(args) -> int:
    laeufer = prpruefung.neuer_laeufer()
    try:
        dateien = prpruefung.binaer_dateien(laeufer, args.repo, args.basis)
        zeile = prpruefung.diff_zaehlung(laeufer, args.repo, args.basis)
    except prpruefung.GitFehler as fehler:
        print(f"pr-check: {fehler}", file=sys.stderr)
        return 2
    except Blockiert as fehler:                 # git nicht startbar, Timeout, `--repo` fehlt: ein Bedienfehler, kein Traceback
        print(f"pr-check: {fehler.art or fehler.text}", file=sys.stderr)
        return 2
    ausgabe = [f"BINÄR: {datei}" for datei in dateien] or ["Binär-Check: leer"]
    print("\n".join([*ausgabe, zeile]))
    return 0


def pruefe(args) -> int:
    try:
        with open(args.body_file, encoding="utf-8") as datei:
            body = datei.read()
    except (OSError, UnicodeDecodeError) as fehler:
        print(f"pr-check: Body {args.body_file} nicht lesbar ({type(fehler).__name__})", file=sys.stderr)
        return 2
    try:
        ergebnis = prpruefung.pruefe(prpruefung.neuer_laeufer(), args.repo, args.basis, body, args.feature_file, args.draft)
    except Blockiert as fehler:
        print(f"pr-check: {fehler.art or fehler.text}", file=sys.stderr)
        return 2
    if ergebnis.abweichungen:
        print("\n".join([*ergebnis.abweichungen, *ergebnis.hinweise]))
        return 1
    print("\n".join(["pr-check: ok", *ergebnis.hinweise]))
    return 0


def main(argv=None) -> int:
    # Ausgabe immer UTF-8, nicht nach Locale: „Binär“, „·“ und „–“ stehen in jeder Zeile.
    for strom in (sys.stdout, sys.stderr):
        strom.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    z = sub.add_parser("zaehle", help="Binär-Check und „Tests im Diff“ gegen origin/<basis>")
    z.add_argument("--basis", required=True, help="PR-Basis (Branch ohne `origin/`)")
    z.add_argument("--repo", default=".", help="Repo oder Worktree (Standard: aktuelles Verzeichnis)")
    z.set_defaults(func=zaehle)
    p = sub.add_parser("pruefe", help="PR-Body und Repo-Stand wie der Hook vor gh pr create prüfen")
    p.add_argument("--basis", required=True, help="PR-Basis (Branch ohne `origin/`)")
    p.add_argument("--body-file", required=True, help="Datei mit dem PR-Body")
    p.add_argument("--feature-file", help="Feature-File für die DoD-Prüfung (ohne: Hinweis, DoD nicht geprüft)")
    p.add_argument("--draft", action="store_true", help="der PR würde als Draft angelegt (immer eine Abweichung)")
    p.add_argument("--repo", default=".", help="Repo oder Worktree (Standard: aktuelles Verzeichnis)")
    p.set_defaults(func=pruefe)
    args = parser.parse_args(argv)
    if not os.path.isdir(args.repo):                # sonst „git nicht startbar“: git scheitert am Start im Verzeichnis
        print(f"pr-check: --repo {args.repo} ist kein vorhandenes Verzeichnis", file=sys.stderr)
        return 2
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
