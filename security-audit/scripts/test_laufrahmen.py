"""Tests für laufrahmen.py (gemeinsamer Prozessrahmen von Injection-Replay und Pentest-Agent); nur Standardbibliothek, kein echtes claude, kein Modell.

Aufruf: python3 -m pytest security-audit/scripts/test_laufrahmen.py -q
Das Verhalten des Rahmens belegen die unveränderten TF1-Tests (`test_replay.py`, `test_replay_runner.py`, `test_prozess.py`): `replay.py` und `replay_runner.py` laufen auf ihm.
Hier steht nur, was erst mit einem zweiten Rahmen entsteht: Die Zustandsordner und Sperren von Replay und Pentest-Agent sind getrennt.
Sicherheitsregeln (Vorfall 2026-11-10): Kein Test sendet ein Signal. Den losgelösten Runner beendet der Teardown von `replay_lauf` über `replay.py stoppen`.
"""
import fcntl
import os
import sys
import tempfile

import pytest

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import laufrahmen  # noqa: E402
from testhilfe_replay import LAUF, replay_lauf, replay_umgebung  # noqa: E402,F401


def _pentest_rahmen() -> laufrahmen.Rahmen:
    """Ein Rahmen mit Ordner `pentest` und eigenen (hier beliebigen) Parametern, wie ihn `pentest.py` später baut."""
    return laufrahmen.Rahmen("pentest", skript=os.path.join(HIER, "pentest.py"), befehl="pentest", status_datei="status.json", status_pruefen=lambda daten: daten,
                             ergebnis_bauen=lambda status: status, kategorien=("runner-abgebrochen",), hinweise={"runner-abgebrochen": "Abbruch"},
                             leerer_status={})


def test_zwei_rahmen_getrennte_sperren(replay_lauf, monkeypatch):
    """Review Focus 1: Ein hart verdrahteter Ordner ließe Replay und Agent sich gegenseitig blockieren (der zweite `starten` fände `runner.lock` des ersten belegt)
    bzw. dieselbe `runner.pid` überschreiben. Der Test hält die Sperre des Ordners `pentest` selbst (kein Runner, kein `sleep`): Der Rahmen `pentest` wird über
    die API abgewiesen, `replay.py starten` gelingt trotzdem und legt seine PID-Datei nur unter `dynamisch/` ab; danach lässt sich die Sperre von `pentest` wieder
    nehmen, obwohl der Replay-Runner die seine hält."""
    monkeypatch.setattr(tempfile, "tempdir", os.environ["TMPDIR"])         # `tempfile` merkt sich den Ordner beim ersten Aufruf; `replay.py` läuft als Kindprozess
    pentest = _pentest_rahmen()
    ordner = pentest.ordner(LAUF)
    dynamisch = replay_lauf.dynamisch
    assert ordner == os.path.join(replay_lauf.zustand, "pentest") and ordner != dynamisch
    os.makedirs(ordner, 0o700)
    halter = os.open(os.path.join(ordner, "runner.lock"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(halter, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(laufrahmen.RahmenFehler) as fehler:
            pentest.sperre_nehmen(ordner)
        assert fehler.value.grund == "laeuft-bereits"
        assert pentest.sperre_gehalten(ordner)
        assert not laufrahmen.sperre_gehalten(dynamisch)                 # die Sperre von `pentest` ist nicht die von `dynamisch`

        replay_lauf.haengender_stub()
        r = replay_lauf.starten()

        assert r.returncode == 0, r
        assert os.path.exists(os.path.join(dynamisch, "runner.pid"))
        assert not os.path.exists(os.path.join(ordner, "runner.pid"))
        assert laufrahmen.sperre_gehalten(dynamisch)
    finally:
        os.close(halter)

    frei = pentest.sperre_nehmen(ordner)                                   # der laufende Replay-Runner blockiert den Rahmen `pentest` nicht
    os.close(frei)
    assert laufrahmen.sperre_gehalten(dynamisch)
