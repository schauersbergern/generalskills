#!/usr/bin/env python3
"""PLATZHALTER des Runners für das Injection-Replay (Task 8a; Task 8b ersetzt diese Datei vollständig durch die Runner-Schleife; nur Standardbibliothek; kein Aufruf von Hand).

Schnittstelle, die `replay.py --intern-laufen <lauf>` aufruft: `laufen(lauf: str) -> int` (Exit-Code des Runners). Beim Aufruf ist das Arbeitsverzeichnis
`<zustand>/dynamisch/`, und der Prozess hält die Einzelinstanz-Sperre `runner.lock` (geerbt von `starten`, bis zum Ende offen lassen). Den Vertrag mit `warten` (Schema von
`replay-status.json`, `start.json`, `herzschlag`) beschreibt die Moduldoku von `replay.py`; `replay.status_schreiben` prüft den Status schon beim Schreiben.

Dieser Platzhalter bearbeitet keinen Befund: Er schreibt den Endstatus „fertig, keine Befunde“. Testschalter (Umgebung des Tests, nur hier gelesen):
- `SECURITY_AUDIT_REPLAY_TEST_ABSTURZ=1`: endet sofort per `os._exit(1)` ohne Endstatus (Test `test_warten_toter_runner_exit4`: ein Test darf nie ein Signal auf eine PID aus einer Datei
  senden; der Runner stirbt stattdessen selbst).
- `SECURITY_AUDIT_REPLAY_TEST_HAENGEN=1` (nur Platzhalter, 8b stellt `test_runner_haelt_sperre` auf einen hängenden Stub um): bleibt am Leben, bis ihn `stoppen` beendet, höchstens 60 s.
"""
from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import replay  # noqa: E402

HAENGEN_MAX = 60.0     # Sekunden: ein vergessener Platzhalter beendet sich selbst


def laufen(lauf: str) -> int:
    """Platzhalter: Endstatus „fertig, keine Befunde“ (siehe Moduldoku)."""
    if os.environ.get("SECURITY_AUDIT_REPLAY_TEST_ABSTURZ") == "1":
        os._exit(1)
    if os.environ.get("SECURITY_AUDIT_REPLAY_TEST_HAENGEN") == "1":
        ende = time.monotonic() + HAENGEN_MAX
        while time.monotonic() < ende:
            time.sleep(0.2)
        os._exit(1)
    replay.status_schreiben(replay.dynamisch_ordner(lauf), {"version": 1, "zustand": "fertig", "kategorie": None, "feld": None, "ergebnisse": [], "statistik": [],
                                                           "tokens_replay": 0})
    return 0
