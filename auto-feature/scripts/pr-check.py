#!/usr/bin/env python3
"""PR-Prüfung für `auto-feature`, von Hand aufrufbar (Spec TF3 § 4.8). Nur Standardbibliothek, läuft unter /usr/bin/python3 3.9.

  pr-check.py zaehle --basis <b> [--repo <pfad>]

zaehle: Binär-Check (Zeilen `BINÄR: <datei>` je Binärdatei oder `Binär-Check: leer`) und die Zeile
`Test +<t> · Code +<c> · Verhältnis <v>`, gerechnet gegen `origin/<b>...HEAD` (vorher `git fetch`). Exit 0; Bedienfehler und
git-Fehler (z. B. `origin/<b>` fehlt lokal) Exit 2 mit Meldung auf stderr, ohne Zählzeile.

Die Logik steht in `../hooks/prpruefung.py`; der Hook-Modus `pr` nutzt dieselbe.
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "hooks"))
import prpruefung  # noqa: E402


def zaehle(args) -> int:
    laeufer = prpruefung.neuer_laeufer()
    try:
        dateien = prpruefung.binaer_dateien(laeufer, args.repo, args.basis)
        zeile = prpruefung.diff_zaehlung(laeufer, args.repo, args.basis)
    except prpruefung.GitFehler as fehler:
        print(f"pr-check: {fehler}", file=sys.stderr)
        return 2
    ausgabe = [f"BINÄR: {datei}" for datei in dateien] or ["Binär-Check: leer"]
    print("\n".join([*ausgabe, zeile]))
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
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
