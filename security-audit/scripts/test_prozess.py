"""Tests für prozess.py (Startzeit, PID-Dateien, Beenden eigener Prozessgruppen); nur Standardbibliothek, kein claude, kein Modell.

Aufruf: python3 -m pytest security-audit/scripts/test_prozess.py -q
Sicherheitsregeln (Vorfall 2026-11-10: eine Mutation hat alle User-Prozesse beendet): Die Tests signalisieren nur Prozesse, die sie selbst
gestartet haben (`sleep`, `sh`, je als eigene Sitzung), nie eine PID, die der getestete Code aus einer Datei liest oder geschrieben hat
(die PID-Dateien tragen die PID eines vom Test gestarteten Prozesses), nie die Eltern-PID, nie PID <= 1, nie die eigene Gruppe. Der
Guard-Test ersetzt `os.kill` und `os.killpg` durch einen Rekorder und sendet gar kein Signal. Jeder gestartete Prozess endet im Teardown
über das eigene Popen-Objekt (`killpg` auf die eigene Gruppe vor dem Abholen, dann `wait`). Nach Namen oder Mustern wird nie gesucht.
"""
import json
import os
import shlex
import signal
import stat
import subprocess
import sys
import threading
import time

import pytest

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import prozess  # noqa: E402

PS_FRIST = 10        # Sekunden, bis ein Beobachter (`ps`) den erwarteten Zustand sehen muss


class Prozesse:
    """Startet Testprozesse als eigene Sitzung (Leader-PID = PGID) und beendet sie im Teardown über das eigene Popen-Objekt."""

    def __init__(self):
        self.liste = []        # (Popen, hat eine eigene Gruppe)
        self.enkel = []        # (PID, Leader-PID) von Prozessen, die ein vom Test gestarteter `sh` selbst gestartet hat

    def starten(self, args, eigene_sitzung=True, **kw):
        kw.setdefault("stdout", subprocess.DEVNULL)
        proc = subprocess.Popen(args, start_new_session=eigene_sitzung, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)
        self.liste.append((proc, eigene_sitzung))
        return proc

    def aufraeumen(self):
        for pid, leader in self.enkel:
            try:
                if os.getpgid(pid) == leader:          # nur der Enkel unserer eigenen Sitzung
                    os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        for proc, eigene_gruppe in self.liste:
            if proc.returncode is None:                # noch nicht abgeholt: die PGID kann nicht neu vergeben sein
                try:
                    if eigene_gruppe:
                        os.killpg(proc.pid, signal.SIGKILL)
                    else:
                        proc.kill()
                except OSError:
                    pass
            try:
                proc.wait(timeout=PS_FRIST)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            for strom in (proc.stdout, proc.stderr):
                if strom:
                    strom.close()


@pytest.fixture
def prozesse():
    p = Prozesse()
    try:
        yield p
    finally:
        p.aufraeumen()


def _ps_status(pid):
    """Zustand laut `ps` (reine Beobachtung, kein Signal); leer, wenn es den Prozess nicht gibt."""
    r = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, timeout=10)
    return r.stdout.strip()


def _warte_bis_zombie(pid):
    ende = time.monotonic() + PS_FRIST
    while not _ps_status(pid).startswith("Z"):
        assert time.monotonic() < ende, f"Prozess {pid} wurde kein Zombie"
        time.sleep(0.05)


def _warte_bis_weg(pid):
    """True, sobald `ps` den Prozess nicht mehr oder nur noch als Zombie kennt (der Eltern-Prozess `launchd`/`init` holt ihn ab)."""
    ende = time.monotonic() + PS_FRIST
    while time.monotonic() < ende:
        status = _ps_status(pid)
        if not status or status.startswith("Z"):
            return True
        time.sleep(0.05)
    return False


def _abholer(proc):
    """Holt `proc` ab, sobald es endet: so verhält sich der Eltern-Prozess eines losgelösten Runners (`launchd`/`init`). Ohne ihn bliebe ein
    vom Test gestarteter, per Signal beendeter Prozess als Zombie des Tests stehen, und `killpg(pgid, 0)` meldete die Gruppe weiter."""
    t = threading.Thread(target=proc.wait, daemon=True)
    t.start()
    return t


def _pid_datei_mit(pfad, pid, start, befehl="replay"):
    with open(pfad, "w", encoding="utf-8") as f:
        json.dump({"pid": pid, "start": start, "befehl": befehl}, f)


def test_falsche_startzeit_kein_signal(prozesse, tmp_path):
    """Eine wiederverwendete PID würde einen fremden Prozess beenden: Der `sleep` ist Gruppenleiter (`getpgid == pid`), nur die Startzeit
    in der PID-Datei hält das Signal ab."""
    fremd = prozesse.starten(["sleep", "600"])
    pfad = str(tmp_path / "runner.pid")
    prozess.pid_datei_schreiben(pfad, fremd.pid, "replay")
    daten = json.loads((tmp_path / "runner.pid").read_text(encoding="utf-8"))
    assert daten["start"], daten                                    # die Datei trägt die echte Startzeit, die der Test jetzt fälscht
    daten["start"] = "Thu Jan  1 00:00:00 1970"
    (tmp_path / "runner.pid").write_text(json.dumps(daten), encoding="utf-8")
    assert prozess.beenden_wenn_eigen(pfad, gnade=1.0) == "nichts"
    assert not os.path.exists(pfad)                                 # veraltete Datei wird entfernt
    time.sleep(0.3)
    assert fremd.poll() is None, "der fremde Prozess wurde trotz falscher Startzeit beendet"


@pytest.mark.parametrize("ziel_name", ["null", "minus-eins", "eins", "eigene-pid", "eigene-gruppe", "eltern-pid"])
def test_pid_eins_und_eigene_gruppe_kein_signal(monkeypatch, tmp_path, ziel_name):
    """`killpg(0)` träfe die eigene Gruppe (die Hauptsession), `kill(-1)` alle User-Prozesse, PID 1 das Init-System. Auch mit passender
    Startzeit in der Datei darf kein Signal gehen; der Test sendet selbst keins: `os.kill` und `os.killpg` sind Rekorder, die jeden
    Aufruf als Fehler werten."""
    ziel = {"null": 0, "minus-eins": -1, "eins": 1, "eigene-pid": os.getpid(), "eigene-gruppe": os.getpgrp(),
            "eltern-pid": os.getppid()}[ziel_name]
    start = prozess.startzeit(ziel) if ziel > 1 else None
    pfad = str(tmp_path / "ziel.pid")
    _pid_datei_mit(pfad, ziel, start if start else "Thu Jan  1 00:00:00 1970")
    aufrufe = []

    def rekorder(*args):
        aufrufe.append(args)
        raise AssertionError(f"Signal gesendet: {args}")

    monkeypatch.setattr(os, "kill", rekorder)
    monkeypatch.setattr(os, "killpg", rekorder)
    assert prozess.beenden_wenn_eigen(pfad, gnade=0.2) == "fehler"
    assert os.path.exists(pfad)                                     # die Datei bleibt: nichts wurde geprüft oder beendet
    assert prozess.gruppe_beenden(ziel, gnade=0.2) is False
    assert aufrufe == []


def test_pid_datei_ohne_startzeit_wird_nicht_geschrieben(monkeypatch, tmp_path):
    """Härtung TF1 Frage 5: Scheitert `ps` beim Schreiben (Zeitüberschreitung unter Last), stünde `start: null` in der Datei, und `beenden_wenn_eigen` liefe für den lebenden
    Prozess immer auf `fehler`: ein Runner (oder Kind), der sich nie mehr beenden ließe, ohne dass `starten` es gemeldet hätte. Ohne Startzeit entsteht keine Datei
    (OSError, die Aufrufer `starten` und `versuch` melden sie und beenden den eben gestarteten Prozess), auch keine Temp-Datei."""
    monkeypatch.setattr(prozess, "startzeit", lambda pid: None)
    pfad = tmp_path / "runner.pid"
    with pytest.raises(OSError):
        prozess.pid_datei_schreiben(str(pfad), os.getpid(), "replay")
    assert list(tmp_path.iterdir()) == []


def test_zombie_leader_gruppe_beendet(prozesse):
    """Auf macOS liefert `getpgid` für einen Zombie-Leader ESRCH und `killpg` EPERM; der Enkel lebt weiter und überlebte jede Logik, die
    daraus „Gruppe weg“ schließt. Der Leader wird nicht abgeholt, bis `gruppe_beenden` ihn per `proc` abholt."""
    leader = prozesse.starten(["sh", "-c", "sleep 60 >/dev/null 2>&1 & echo $!; exit 0"], stdout=subprocess.PIPE)
    enkel = int(leader.stdout.readline())
    prozesse.enkel.append((enkel, leader.pid))
    _warte_bis_zombie(leader.pid)
    assert leader.returncode is None and not _ps_status(enkel).startswith("Z")
    assert prozess.gruppe_beenden(leader.pid, proc=leader, gnade=5.0) is True
    assert _warte_bis_weg(enkel), "der Enkel lebt noch"
    assert leader.returncode is not None                            # der Leader wurde dabei abgeholt


@pytest.mark.parametrize("zustand", ["lebt", "zombie"])
def test_leader_beendet_ohne_enkel_sofort_true(prozesse, zustand):
    """Jeder normal beendete Versuch (Leader ohne Enkel, noch nicht abgeholt) kostete sonst die volle Gnade oder eine Ausnahme: auf
    macOS meldet `killpg` für den Zombie-Leader EPERM, auf Linux ginge `killpg(pgid, 0)` bis zum Abholen weiter durch."""
    leader = prozesse.starten(["sh", "-c", "exit 0"] if zustand == "zombie" else ["sleep", "600"])
    if zustand == "zombie":
        _warte_bis_zombie(leader.pid)
        assert leader.returncode is None
    t0 = time.monotonic()
    assert prozess.gruppe_beenden(leader.pid, proc=leader, gnade=30.0) is True
    assert time.monotonic() - t0 < 5.0, "gruppe_beenden wartete die Gnade ab"
    assert leader.returncode is not None


def test_beenden_wenn_eigen_beendet_eigene_gruppe(prozesse, tmp_path):
    """Der Weg, den `stoppen` und `aufraeumen` gehen: Dateiformat und Startzeit müssen in beiden Aufrufen von `ps` gleich ausfallen
    (Leerraum, Zeitzone), sonst bliebe der Runner stehen und jeder Aufruf meldete „nichts“."""
    leader = prozesse.starten(["sleep", "600"])
    pfad = str(tmp_path / "runner.pid")
    prozess.pid_datei_schreiben(pfad, leader.pid, "replay")
    assert stat.S_IMODE(os.stat(pfad).st_mode) == 0o600
    daten = prozess.pid_datei_lesen(pfad)
    assert daten["pid"] == leader.pid and daten["befehl"] == "replay" and daten["start"] == prozess.startzeit(leader.pid)
    _abholer(leader)
    assert prozess.beenden_wenn_eigen(pfad, gnade=10.0) == "beendet"
    assert leader.wait(timeout=PS_FRIST) == -signal.SIGTERM
    assert not os.path.exists(pfad)
    assert prozess.beenden_wenn_eigen(pfad) == "nichts"             # Datei fehlt
    assert prozess.pid_datei_lesen(pfad) is None


def test_stoppen_fuer_runner_und_kind(prozesse, tmp_path):
    """Nach dem Runner bliebe sonst die Kindgruppe stehen (oder ein fehlendes `runner.pid` bräche den Kind-Teil ab); der Rückgabewert
    fasst beide Schritte zusammen."""
    runner = prozesse.starten(["sleep", "600"])
    kind = prozesse.starten(["sleep", "600"])
    prozess.pid_datei_schreiben(str(tmp_path / "runner.pid"), runner.pid, "replay")
    prozess.pid_datei_schreiben(str(tmp_path / "kind.pid"), kind.pid, "replay")
    _abholer(runner)
    _abholer(kind)
    assert prozess.stoppen_fuer(str(tmp_path)) == "beendet"
    assert runner.wait(timeout=PS_FRIST) == -signal.SIGTERM and kind.wait(timeout=PS_FRIST) == -signal.SIGTERM
    assert not (tmp_path / "runner.pid").exists() and not (tmp_path / "kind.pid").exists()
    assert prozess.stoppen_fuer(str(tmp_path)) == "nichts"


def test_ps_scheitert_lebender_prozess_nicht_als_veraltet_entfernt(monkeypatch, prozesse, tmp_path):
    """Scheitert `ps` (Zeitüberschreitung unter Last), lebt der Runner aber: Wäre die PID-Datei dann „veraltet“, bliebe er unbeendbar
    und `aufraeumen` löschte den Zustand unter ihm. Kein Signal, Datei bleibt, Ergebnis `fehler`."""
    lebend = prozesse.starten(["sleep", "600"])
    pfad = str(tmp_path / "runner.pid")
    prozess.pid_datei_schreiben(pfad, lebend.pid, "replay")
    monkeypatch.setattr(prozess, "startzeit", lambda pid: None)
    assert prozess.beenden_wenn_eigen(pfad, gnade=1.0) == "fehler"
    assert os.path.exists(pfad)
    time.sleep(0.3)
    assert lebend.poll() is None


def test_kein_gruppenleiter_kein_signal(prozesse, tmp_path):
    """Passende Startzeit, aber der Prozess führt keine eigene Gruppe (der Runner und sein Kind sind es immer): Die Datei meint dann nicht,
    was wir geschrieben haben; `killpg(pid)` träfe keine oder eine fremde Gruppe. Kein Signal, Datei bleibt, Ergebnis `fehler`."""
    mitglied = prozesse.starten(["sleep", "600"], eigene_sitzung=False)       # bleibt in der Gruppe des Tests
    assert os.getpgid(mitglied.pid) != mitglied.pid
    pfad = str(tmp_path / "kind.pid")
    prozess.pid_datei_schreiben(pfad, mitglied.pid, "replay")
    assert prozess.beenden_wenn_eigen(pfad, gnade=1.0) == "fehler"
    assert os.path.exists(pfad)
    time.sleep(0.3)
    assert mitglied.poll() is None


def test_startzeit_unabhaengig_von_zeitzone_und_sprache(monkeypatch):
    """`startzeit` erbt Zeitzone und Sprache der aufrufenden Umgebung nicht: Runner und `stoppen` laufen in verschiedenen Umgebungen, und
    eine geerbte Zeitzone verschöbe den Text, sodass die Startzeit in der PID-Datei nie zum Vergleich passte und kein Runner sich beenden
    ließe. Gebunden ist nur „Umgebung nicht erben“; dass der feste Wert gerade `UTC0` und `C` heißt, prüft der Test nicht."""
    vorher = prozess.startzeit(os.getpid())
    assert vorher
    for name, wert in (("TZ", "Pacific/Auckland"), ("LC_ALL", "de_DE.UTF-8"), ("LANG", "de_DE.UTF-8")):
        monkeypatch.setenv(name, wert)
    assert prozess.startzeit(os.getpid()) == vorher


def test_term_ignorierender_leader_bekommt_sigkill(prozesse):
    """Ein Kind, das SIGTERM ignoriert, bliebe bei einer Gruppe ohne SIGKILL-Stufe für immer: `gruppe_beenden` liefert False oder hängt."""
    leader = prozesse.starten(["sh", "-c", "trap '' TERM; echo bereit; exec sleep 600"], stdout=subprocess.PIPE)
    assert leader.stdout.readline().strip() == b"bereit"
    t0 = time.monotonic()
    assert prozess.gruppe_beenden(leader.pid, proc=leader, gnade=0.3) is True
    assert leader.returncode == -signal.SIGKILL
    assert time.monotonic() - t0 < 4.0


def test_gnade_wird_abgewartet(prozesse):
    """Ein Kind, das auf SIGTERM aufräumt (0,6 s), muss seine Gnade bekommen: Kam SIGKILL früher, schriebe der Runner bei `stoppen` keinen
    Endstatus mehr."""
    # Kein Hintergrund-Enkel: Ein eben gestarteter `sleep &` ist beim ersten Signal womöglich noch nicht per exec ersetzt und überlebte es
    # (gemessen), dann liefe die Gruppe bis zur Gnade weiter und der Test bewiese nichts über deren Ablauf.
    leader = prozesse.starten(["sh", "-c", "trap 'sleep 0.6; exit 0' TERM; echo bereit; while :; do sleep 0.05; done"],
                              stdout=subprocess.PIPE)
    assert leader.stdout.readline().strip() == b"bereit"
    t0 = time.monotonic()
    assert prozess.gruppe_beenden(leader.pid, proc=leader, gnade=5.0) is True
    assert leader.returncode == 0, "SIGKILL kam vor Ablauf der Gnade"
    assert time.monotonic() - t0 < 3.0, "gruppe_beenden wartete die ganze Gnade ab"


def test_sofort_sendet_sigkill_ohne_sigterm(prozesse, tmp_path):
    """Nach einer verletzten Init-Prüfung darf das Kind nichts mehr senden (gemessen: SIGTERM ließ die Anfrage noch hinaus, SIGKILL
    nicht): Mit `sofort=True` läuft der TERM-Handler des Kindes nie."""
    marker = tmp_path / "term-handler"
    leader = prozesse.starten(["sh", "-c", f"trap 'echo x > {shlex.quote(str(marker))}; exit 0' TERM; sleep 600 & echo bereit; wait"],
                              stdout=subprocess.PIPE)
    assert leader.stdout.readline().strip() == b"bereit"
    assert prozess.gruppe_beenden(leader.pid, proc=leader, gnade=5.0, sofort=True) is True
    assert leader.returncode == -signal.SIGKILL
    assert not marker.exists()


def test_gruppe_schon_weg_true(monkeypatch):
    """Eine Gruppe, die beim ersten Schuss schon verschwunden ist (ESRCH), ist erreicht, was verlangt war: True, keine Ausnahme, keine
    Wartezeit. `killpg` ist ersetzt; es geht kein echtes Signal."""
    aufrufe = []

    def killpg(pgid, sig):
        aufrufe.append((pgid, sig))
        raise ProcessLookupError(3, "No such process")

    monkeypatch.setattr(os, "killpg", killpg)
    t0 = time.monotonic()
    assert prozess.gruppe_beenden(424242, gnade=5.0) is True
    assert time.monotonic() - t0 < 1.0 and aufrufe == [(424242, signal.SIGTERM)]


def test_toter_prozess_alte_datei_nichts_und_entfernt(prozesse, tmp_path):
    """Eine PID-Datei eines längst beendeten Runners: `nichts` und Datei weg, sonst bliebe `aufraeumen` für immer auf Exit 1. Die
    Startzeit der Datei kann zu keinem Prozess passen, auch wenn die PID inzwischen neu vergeben wäre."""
    tot = prozesse.starten(["sh", "-c", "exit 0"])
    tot.wait()
    pfad = tmp_path / "runner.pid"
    _pid_datei_mit(pfad, tot.pid, "Thu Jan  1 00:00:00 1970")
    assert prozess.beenden_wenn_eigen(str(pfad)) == "nichts"
    assert not pfad.exists()


def test_unlesbare_datei_fehler_und_bleibt(tmp_path):
    """Eine PID-Datei, die nicht lesbar ist: `fehler` und die Datei bleibt; `nichts` hieße „kein Runner“, und `aufraeumen` löschte den
    Zustand unter einem Runner, den es nicht identifizieren konnte."""
    pfad = tmp_path / "runner.pid"
    pfad.write_text("{kein json", encoding="utf-8")
    assert prozess.beenden_wenn_eigen(str(pfad)) == "fehler"
    assert pfad.exists()


def test_stoppen_fuer_fehler_vor_beendet_und_kind_trotzdem(prozesse, tmp_path):
    """Ein nicht lesbares `runner.pid` darf den Kind-Teil nicht abbrechen (das Kind liefe weiter), und `fehler` hat Vorrang vor
    `beendet` (sonst meldete `stoppen` Erfolg über einen Runner, den es nicht erreicht hat)."""
    kind = prozesse.starten(["sleep", "600"])
    (tmp_path / "runner.pid").write_text("{kein json", encoding="utf-8")
    prozess.pid_datei_schreiben(str(tmp_path / "kind.pid"), kind.pid, "replay")
    _abholer(kind)
    assert prozess.stoppen_fuer(str(tmp_path)) == "fehler"
    assert kind.wait(timeout=PS_FRIST) == -signal.SIGTERM
    assert not (tmp_path / "kind.pid").exists()


@pytest.mark.parametrize("fall", ["dynamisch-symlink", "zustand-symlink", "dynamisch-datei", "fremder-besitzer"])
def test_stoppen_fuer_unechter_ordner_fehler_ohne_signal(prozesse, monkeypatch, tmp_path, fall):
    """Auf einem gemeinsamen /tmp könnte jemand einen Ordner (oder einen Symlink darauf) mit einer `runner.pid` unterschieben, die PID und Startzeit eines
    fremden Gruppenleiters trägt: `stoppen` und `aufraeumen` schickten ihm SIGTERM. Symlink als `dynamisch/`, Symlink als Zustandsordner, `dynamisch` als
    Datei und ein Ordner mit fremdem Besitzer (`os.getuid` gefälscht) müssen `fehler` liefern, ohne Signal (`os.kill` und `os.killpg` sind Rekorder, die jeden
    Aufruf als Fehler werten; der `sleep` ist Gruppenleiter mit passender Startzeit, ohne die Prüfung ginge das Signal an ihn)."""
    ziel = prozesse.starten(["sleep", "600"])
    echt = tmp_path / "echt"
    (echt / "dynamisch").mkdir(parents=True)
    pid_datei = echt / "dynamisch" / "runner.pid"
    prozess.pid_datei_schreiben(str(pid_datei), ziel.pid, "replay")
    zustand = echt
    if fall == "zustand-symlink":
        zustand = tmp_path / "link"
        os.symlink(echt, zustand)
    elif fall != "fremder-besitzer":
        zustand = tmp_path / "zustand"
        zustand.mkdir()
        if fall == "dynamisch-symlink":
            os.symlink(echt / "dynamisch", zustand / "dynamisch")
        else:
            (zustand / "dynamisch").write_text("", encoding="utf-8")
    aufrufe = []

    def rekorder(*args):
        aufrufe.append(args)
        raise AssertionError(f"Signal gesendet: {args}")

    fremder_uid = os.getuid() + 1
    monkeypatch.setattr(os, "kill", rekorder)
    monkeypatch.setattr(os, "killpg", rekorder)
    if fall == "fremder-besitzer":
        monkeypatch.setattr(os, "getuid", lambda: fremder_uid)
    assert prozess.stoppen_fuer(str(zustand / "dynamisch")) == "fehler"
    assert aufrufe == []
    assert pid_datei.exists()
    assert ziel.poll() is None


def test_stoppen_fuer_ohne_ordner_nichts(tmp_path):
    """Ein Lauf ohne `dynamisch/` (nie gestartet oder schon aufgeräumt) ist kein Fehler: `stoppen` bliebe sonst nach `aufraeumen` bei Exit 1."""
    assert prozess.stoppen_fuer(str(tmp_path / "gibt-es-nicht" / "dynamisch")) == "nichts"


def test_datei_ohne_startzeit_lebender_prozess_fehler(prozesse, tmp_path):
    """`start: null` (ps scheiterte beim Schreiben) bei lebendem Prozess: nicht prüfbar, also kein Signal und kein Entfernen der Datei
    (als „Startzeit passt nicht“ gälte der Runner sonst als weg und bliebe unbeendbar)."""
    lebend = prozesse.starten(["sleep", "600"])
    pfad = tmp_path / "runner.pid"
    _pid_datei_mit(pfad, lebend.pid, None)
    assert prozess.beenden_wenn_eigen(str(pfad), gnade=1.0) == "fehler"
    assert pfad.exists()
    time.sleep(0.3)
    assert lebend.poll() is None
