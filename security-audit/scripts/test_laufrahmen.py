"""Tests für laufrahmen.py (gemeinsamer Prozessrahmen von Injection-Replay und Pentest-Agent); nur Standardbibliothek, kein echtes claude, kein Modell.

Aufruf: python3 -m pytest security-audit/scripts/test_laufrahmen.py -q
Das Verhalten des Rahmens belegen die unveränderten TF1-Tests (`test_replay.py`, `test_replay_runner.py`, `test_prozess.py`): `replay.py` und `replay_runner.py` laufen auf ihm.
Hier steht nur, was erst mit einem zweiten Rahmen entsteht: Die Zustandsordner und Sperren von Replay und Pentest-Agent sind getrennt.
Sicherheitsregeln (Vorfall 2026-11-10): Kein Test sendet ein Signal an etwas, das er nicht selbst gestartet hat. Den losgelösten Runner beendet der Teardown von `replay_lauf` über
`replay.py stoppen`; im Test des Kindes eines toten Runners startet der Test das „Kind“ selbst (eigene Sitzung) und schreibt dessen `kind.pid` selbst: Das Signal des Rahmens trifft nur dieses Popen.
"""
import fcntl
import os
import signal
import subprocess
import sys
import tempfile

import pytest

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import laufrahmen  # noqa: E402
import prozess  # noqa: E402
from testhilfe_replay import LAUF, lebt, replay_lauf, replay_umgebung  # noqa: E402,F401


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


def _kind_starten() -> int:
    """Ein „Kind“ in eigener Sitzung, das nicht Kind des Testprozesses ist (wie `claude` nach dem Tod seines Runners): Ein Zwischenprozess startet es und endet, danach holt der Init-Prozess es ab.
    Ein Kind des Testprozesses bliebe als Zombie, bis der Test `wait` aufruft, und `prozess.gruppe_beenden` (ohne Popen-Objekt) könnte es nicht abholen."""
    zwischen = ("import subprocess, sys; p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'], stdin=subprocess.DEVNULL, "
                "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True); print(p.pid)")
    r = subprocess.run([sys.executable, "-c", zwischen], capture_output=True, text=True, timeout=30)
    return int(r.stdout)


def test_warten_beendet_kind_eines_toten_runners(tmp_path):
    """Ein Runner, den SIGKILL trifft (OOM, `kill -9`), hinterlässt ein lebendes Kind (`claude` samt MCP-Server): Die Kindfrist und die Zählung der Token lagen beim Runner, das Kind
    hat danach keine Frist mehr und läuft, bis es von selbst endet. `warten` ist der Weg, auf dem die Hauptsession den Tod des Runners erfährt (Exit 4), und sie fährt danach mit `neustart`
    fort; ohne `stoppen` liefe das Kind weiter Requests gegen die frisch gestartete Instanz, bis erst `aufraeumen` es fände. `starten` räumt es zwar weg, kommt für den Pentest-Agenten
    aber nie dazu (`gelaufen` weist das zweite `starten` vorher ab). Erwartet: `warten` beendet das Kind aus `kind.pid` (nur bei passender PID und Startzeit) und meldet Exit 4. Gegenprobe: Hält
    jemand die Sperre (der Runner lebt), rührt `warten` das Kind nicht an (Exit 5): Es gehört einem lebenden Runner. Der Test startet das „Kind“ selbst (eigene Sitzung) und schreibt dessen `kind.pid`."""
    ordner = str(tmp_path / "pentest")
    os.mkdir(ordner, 0o700)
    rahmen = _pentest_rahmen()
    with open(os.path.join(ordner, "runner.pid"), "w") as f:                # „der Runner wurde gestartet“ (kein Prozess dahinter)
        f.write("{}")
    kind = _kind_starten()
    try:
        prozess.pid_datei_schreiben(os.path.join(ordner, "kind.pid"), kind, "test-kind")
        halter = os.open(os.path.join(ordner, "runner.lock"), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(halter, fcntl.LOCK_EX | fcntl.LOCK_NB)
            assert rahmen.warten(ordner, 0) == 5 and lebt(kind)              # der Runner lebt (Sperre gehalten): das Kind bleibt
        finally:
            os.close(halter)

        assert rahmen.warten(ordner, 0) == 4                                 # die Sperre ist frei: der Runner ist tot
        assert not lebt(kind) and not os.path.exists(os.path.join(ordner, "kind.pid"))
    finally:
        if lebt(kind):
            os.kill(kind, signal.SIGKILL)                                    # nur der selbst gestartete Prozess (PID aus dem Zwischenprozess, nie aus einer Datei)


def test_warten_ohne_signal_bei_symlink_ordner(tmp_path, monkeypatch, capsys):
    """Wie `prozess.stoppen_fuer` darf `warten` kein Signal über einen Symlink oder einen Ordner eines anderen Users senden: `O_NOFOLLOW` schützt nur die letzte Komponente von `kind.pid`.
    Der Ordner `pentest` ist hier ein Symlink auf einen echten Ordner mit `runner.pid` und `kind.pid`. Erwartet: kein Aufruf von `prozess.beenden_wenn_eigen` (kein Prozess und
    kein Signal im Test: der Aufruf wird abgefangen), Exit 4 wie sonst, und die stderr-Zeile ohne Werte."""
    echt = tmp_path / "echt"
    echt.mkdir(mode=0o700)
    (echt / "runner.pid").write_text("{}")
    (echt / "kind.pid").write_text("{}")
    link = tmp_path / "pentest"
    link.symlink_to(echt)
    aufrufe = []
    monkeypatch.setattr(prozess, "beenden_wenn_eigen", lambda *a, **k: aufrufe.append(a) or "beendet")

    assert _pentest_rahmen().warten(str(link), 0) == 4
    assert aufrufe == []
    assert "Kindprozess des beendeten Runners ließ sich nicht beenden" in capsys.readouterr().err
