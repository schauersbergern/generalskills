"""Tests für replay_budget.py (Budget-Buch des Injection-Replays: Token-Zählung je Lauf mit Datei-Sperre); nur Standardbibliothek, kein claude, kein Modell.

Aufruf: python3 -m pytest security-audit/scripts/test_replay_budget.py -q
Die Sperrtests starten Buchungsprozesse (`python3 -I -c`), die dasselbe Buch im Temp-Ordner beschreiben. Sicherheitsregeln (Vorfall 2026-11-10:
eine Mutation hat alle User-Prozesse beendet): Der Test signalisiert nur Prozesse, die er selbst gestartet hat, und nur über das eigene
Popen-Objekt (`kill` im Teardown); nie eine PID aus einer Datei, nie eine Gruppe, nie nach Namen oder Mustern.
"""
import fcntl
import json
import os
import signal
import subprocess
import sys
import time

import pytest

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import replay_budget  # noqa: E402

FRIST = 30            # Sekunden, bis ein Kindprozess den erwarteten Zustand erreicht haben muss
WARTEZEIT = 0.5       # Sekunden, die ein Kindprozess hinter der gehaltenen Sperre Zeit hätte, trotzdem zu buchen
BUCHUNGEN = 50        # Buchungen je Prozess im Parallel-Test
GESAMT = 2_000_000
REPLAY = 500_000
AGENT = 1_500_000

# Kindprozess des Wartetests: Marker „vor-sperre“ unmittelbar vor `buchen` (das als Erstes `flock` aufruft), danach „gebucht“.
BUCHER_MIT_VERMERK = r'''
import os, sys
hier, ordner, marker, nr = sys.argv[1:5]
sys.path.insert(0, hier)
import replay_budget

def vermerk(art):
    fd = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        os.write(fd, f"{art} {nr}\n".encode())
    finally:
        os.close(fd)

vermerk("vor-sperre")
replay_budget.Budget(ordner, "replay").buchen(100)
vermerk("gebucht")
'''

# Kindprozess des Parallel-Tests: meldet sich bereit, wartet auf das gemeinsame Startzeichen und bucht dann `anzahl` mal `delta`.
BUCHER_PARALLEL = r'''
import os, sys, time
hier, ordner, teil, delta, anzahl, bereit, los = sys.argv[1:8]
sys.path.insert(0, hier)
import replay_budget

buch = replay_budget.Budget(ordner, teil)
open(bereit, "w").close()
while not os.path.exists(los):
    time.sleep(0.001)
for _ in range(int(anzahl)):
    buch.buchen(int(delta))
'''


class Kinder:
    """Startet Buchungsprozesse und beendet im Teardown nur diese über das eigene Popen-Objekt."""

    def __init__(self, tmp_path):
        self.tmp_path = tmp_path
        self.liste = []        # (Popen, offene stderr-Datei)

    def starten(self, code, *args):
        fehler = open(self.tmp_path / f"stderr-{len(self.liste)}.log", "wb")
        proc = subprocess.Popen([sys.executable, "-I", "-c", code, HIER, *map(str, args)],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=fehler)
        self.liste.append((proc, fehler))

    def fehlerausgabe(self):
        return "\n".join((self.tmp_path / f"stderr-{nr}.log").read_text(errors="replace") for nr in range(len(self.liste)))

    def enden_mit_null(self):
        return [proc.wait(timeout=FRIST) for proc, _ in self.liste]

    def beenden(self):
        for proc, fehler in self.liste:
            if proc.poll() is None:
                proc.kill()
            proc.wait()
            fehler.close()


@pytest.fixture
def kinder(tmp_path):
    k = Kinder(tmp_path)
    yield k
    k.beenden()


@pytest.fixture(autouse=True)
def standardgrenzen(monkeypatch):
    """Die Grenzen kommen aus der Umgebung des Entwicklers nicht in die Tests (auch nicht in die Kindprozesse)."""
    monkeypatch.delenv("SECURITY_AUDIT_TOKEN_BUDGET", raising=False)
    monkeypatch.delenv("SECURITY_AUDIT_REPLAY_TOKEN_BUDGET", raising=False)


def _warten_bis(bedingung, frist=FRIST):
    ende = time.monotonic() + frist
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.01)
    return bedingung()


def _vermerke(marker, art):
    """Nummern der Kindprozesse, die `art` in die Marker-Datei geschrieben haben."""
    try:
        zeilen = marker.read_text().splitlines()
    except FileNotFoundError:
        return []
    return [int(z.split()[1]) for z in zeilen if z.split()[0] == art]


# ------------------------------------------------------------------------------------ Sperre

def test_buchen_wartet_auf_gehaltene_sperre(tmp_path, kinder):
    """Ohne Sperre gingen Buchungen paralleler Prozesse verloren und das Budget würde überschritten."""
    ordner = tmp_path / "dynamisch"
    ordner.mkdir()
    marker = tmp_path / "marker.txt"
    sperre = os.open(ordner / "tokens.lock", os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(sperre, fcntl.LOCK_EX)
    try:
        for nr in range(3):
            kinder.starten(BUCHER_MIT_VERMERK, ordner, marker, nr)
        # Barriere: alle drei stehen unmittelbar vor `flock` (oder darin)
        assert _warten_bis(lambda: sorted(_vermerke(marker, "vor-sperre")) == [0, 1, 2]), kinder.fehlerausgabe()
        time.sleep(WARTEZEIT)
        assert _vermerke(marker, "gebucht") == []
        assert not (ordner / "tokens.json").exists()
    finally:
        os.close(sperre)
    assert kinder.enden_mit_null() == [0, 0, 0], kinder.fehlerausgabe()
    assert sorted(_vermerke(marker, "gebucht")) == [0, 1, 2]
    assert replay_budget.Budget(str(ordner), "replay").stand() == {"replay": 300, "agent": 0}


@pytest.fixture
def wecker():
    """Ein Test, der ohne Frist an der Sperre hängt, endet nach 60 s mit einer Ausnahme (nur der eigene Prozess, kein Kindprozess)."""
    def melden(signum, frame):
        raise AssertionError("Test hängt an der Sperre (keine Frist)")
    alt = signal.signal(signal.SIGALRM, melden)
    signal.alarm(60)
    yield
    signal.alarm(0)
    signal.signal(signal.SIGALRM, alt)


def test_sperre_gibt_nach_frist_auf(tmp_path, monkeypatch, wecker):
    """Härtung TF1 Frage 1: Hält ein Prozess `tokens.lock` ohne Ende (angehalten, hängt am Dateisystem), blockierte `buchen` den Runner für immer: Er fragt dann weder
    `abbrechen()` (Versuchsfrist, Gesamtbudget, Herzschlag) noch kommt `warten` je über Exit 5 hinaus, und die Hauptsession wartet ohne Obergrenze. Nach `SPERR_FRIST`
    wirft jeder Zugriff `BudgetFehler` (der Runner endet mit `runner-abgebrochen`, `starten` mit Exit 1); das Buch bleibt unverändert, und danach arbeitet es normal."""
    ordner = tmp_path / "dynamisch"
    ordner.mkdir()
    monkeypatch.setattr(replay_budget, "SPERR_FRIST", 0.3)
    buch = replay_budget.Budget(str(ordner), "replay")
    sperre = os.open(ordner / "tokens.lock", os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(sperre, fcntl.LOCK_EX)
    try:
        for aufruf in (lambda: buch.buchen(5), buch.rest, buch.stand):
            beginn = time.monotonic()
            with pytest.raises(replay_budget.BudgetFehler):
                aufruf()
            assert 0.2 <= time.monotonic() - beginn < 10
        assert not (ordner / "tokens.json").exists()
    finally:
        os.close(sperre)
    assert buch.buchen(5) is True and buch.stand() == {"replay": 5, "agent": 0}


def test_parallele_buchungen_ergeben_exakte_summe(tmp_path, kinder):
    """Ein Lesen-Ändern-Schreiben ohne Sperre verliert Buchungen (auch die des anderen Teils): die Summe wäre zu klein. Ein Leser neben den
    Schreibern sieht `tokens.json` nie leer oder halb geschrieben (sonst bräche `warten` oder TF2 beim Lesen ab)."""
    ordner = tmp_path / "dynamisch"       # fehlt zu Beginn: die drei Prozesse legen ihn gleichzeitig an
    los = tmp_path / "los"
    plan = (("replay", 1), ("replay", 10), ("agent", 100))
    for nr, (teil, delta) in enumerate(plan):
        kinder.starten(BUCHER_PARALLEL, ordner, teil, delta, BUCHUNGEN, tmp_path / f"bereit-{nr}", los)
    assert _warten_bis(lambda: all((tmp_path / f"bereit-{nr}").exists() for nr in range(3))), kinder.fehlerausgabe()
    los.touch()
    ende = time.monotonic() + FRIST
    while any(proc.poll() is None for proc, _ in kinder.liste) and time.monotonic() < ende:
        try:
            roh = (ordner / "tokens.json").read_bytes()
        except FileNotFoundError:
            continue                      # noch nicht die erste Buchung
        assert set(json.loads(roh)) == {"replay", "agent"}, roh
    assert kinder.enden_mit_null() == [0, 0, 0], kinder.fehlerausgabe()
    assert replay_budget.Budget(str(ordner), "replay").stand() == {"replay": BUCHUNGEN * (1 + 10), "agent": BUCHUNGEN * 100}


# ------------------------------------------------------------------------------------ Grenzen

def test_grenze_teil_und_gesamt(tmp_path):
    """TF2 bucht `agent`; die Gesamtgrenze muss auch das Replay stoppen, die Replay-Grenze nur das Replay."""
    ordner = str(tmp_path / "dynamisch")
    replay, agent = replay_budget.Budget(ordner, "replay"), replay_budget.Budget(ordner, "agent")

    # Teilgrenze: bei `replay` 500 000 erreicht; gebucht wird trotzdem, `agent` läuft weiter
    assert replay.buchen(REPLAY - 1) is True
    assert replay.rest() == 1
    assert replay.buchen(1) is False
    assert replay.rest() == 0
    assert replay.buchen(7) is False
    assert replay.stand() == {"replay": REPLAY + 7, "agent": 0}
    assert agent.rest() == GESAMT - REPLAY - 7
    assert agent.buchen(1) is True
    with open(os.path.join(ordner, "tokens.json"), encoding="utf-8") as f:
        assert json.load(f) == {"replay": REPLAY + 7, "agent": 1}

    # Teilgrenze `agent` (TF2): 1,5 Mio.; ohne sie verbrauchte der Agent die 0,5 Mio. Reserve des Replays, und `agent.buchen` meldete „weiter“ bis 2 Mio.
    ordner = str(tmp_path / "agent-buch")
    replay, agent = replay_budget.Budget(ordner, "replay"), replay_budget.Budget(ordner, "agent")
    assert agent.rest() == AGENT
    assert agent.buchen(AGENT - 1) is True
    assert agent.buchen(1) is False and agent.rest() == 0
    assert replay.rest() == REPLAY                                   # die Reserve des Replays bleibt unberührt

    # Gesamtgrenze: ein Agent, der über seine Teilgrenze hinaus gebucht hat (gebucht wird immer), lässt dem Replay weniger als dessen eigene Grenze
    ordner = str(tmp_path / "zweites-buch")
    replay, agent = replay_budget.Budget(ordner, "replay"), replay_budget.Budget(ordner, "agent")
    assert agent.buchen(1_700_000) is False
    assert replay.rest() == GESAMT - 1_700_000                       # Gesamtrest 300 000 < Replay-Rest 500 000
    assert replay.buchen(299_999) is True
    assert replay.buchen(1) is False                                 # Gesamtsumme 2 000 000, `replay` erst bei 300 000
    assert replay.stand()["replay"] == 300_000 < REPLAY
    assert (replay.rest(), agent.rest()) == (0, 0)
    assert agent.buchen(1) is False


def test_reserve_kuerzt_rest_und_buchen(tmp_path, monkeypatch):
    """TF3 (Spec § 4.9 Nr. 10, Token-Reserve): Der Docker-Agent läuft mit `reserve=500 000`, damit dem Staging-Agenten (gleicher Teil `agent`, ohne Reserve) der Rest bleibt. Fängt: die Reserve
    kürzt nur `rest()` (die Vorprüfung), nicht die Rückgabe von `buchen()` (der Agent liefe bis zur vollen Teilgrenze und verbrauchte das Budget des Staging-Agenten); sie wird nur von der
    Teilgrenze abgezogen, nicht von der Gesamtgrenze (bindet die Gesamtgrenze, bliebe die Reserve unberücksichtigt); eine Reserve über dem Rest macht `rest()` negativ; eine negative oder
    unechte Reserve (`-1`, `True`, `1.5`) erhöht den Rest über die Grenze."""
    ordner = str(tmp_path / "dynamisch")
    docker, staging = replay_budget.Budget(ordner, "agent", reserve=500_000), replay_budget.Budget(ordner, "agent")
    assert docker.rest() == AGENT - 500_000 and staging.rest() == AGENT
    assert docker.buchen(AGENT - 500_000 - 1) is True
    assert docker.buchen(1) is False and docker.rest() == 0                       # `buchen` meldet das Ende der Grenze abzüglich Reserve, nicht erst die Teilgrenze
    assert staging.rest() == 500_000 and staging.buchen(1) is True                # die Reserve bleibt dem Staging-Agenten
    assert docker.buchen(7) is False and docker.stand() == {"replay": 0, "agent": AGENT - 500_000 + 8}      # gebucht wird immer
    assert replay_budget.Budget(ordner, "agent", reserve=AGENT).rest() == 0       # nie negativ

    monkeypatch.setenv("SECURITY_AUDIT_TOKEN_BUDGET", "1000000")                  # die Gesamtgrenze bindet (1 Mio. < Teilgrenze 1,5 Mio.): auch sie wird um die Reserve gekürzt
    assert replay_budget.Budget(str(tmp_path / "zweites-buch"), "agent", reserve=300_000).rest() == 700_000

    for reserve in (-1, True, 1.5):
        with pytest.raises(replay_budget.BudgetFehler):
            replay_budget.Budget(ordner, "agent", reserve=reserve)


@pytest.mark.parametrize("variable, wert, teil, erwartet", [
    ("SECURITY_AUDIT_TOKEN_BUDGET", "1000", "agent", 1000),
    ("SECURITY_AUDIT_TOKEN_BUDGET", "1000", "replay", 1000),
    ("SECURITY_AUDIT_TOKEN_BUDGET", "3000000", "agent", AGENT),
    ("SECURITY_AUDIT_TOKEN_BUDGET", "abc", "agent", AGENT),
    ("SECURITY_AUDIT_TOKEN_BUDGET", "0", "agent", AGENT),
    ("SECURITY_AUDIT_TOKEN_BUDGET", "-5", "agent", AGENT),
    ("SECURITY_AUDIT_REPLAY_TOKEN_BUDGET", "300000", "replay", 300_000),
    ("SECURITY_AUDIT_REPLAY_TOKEN_BUDGET", "900000", "replay", REPLAY),
    ("SECURITY_AUDIT_REPLAY_TOKEN_BUDGET", "300000", "agent", AGENT),
    ("SECURITY_AUDIT_AGENT_TOKEN_BUDGET", "300000", "agent", 300_000),
    ("SECURITY_AUDIT_AGENT_TOKEN_BUDGET", "2000000", "agent", AGENT),
    ("SECURITY_AUDIT_AGENT_TOKEN_BUDGET", "300000", "replay", REPLAY),
])
def test_umgebung_nur_verkuerzbar(tmp_path, monkeypatch, variable, wert, teil, erwartet):
    """Eine hochgesetzte, kaputte oder nicht positive Umgebungsvariable hebt die Abo-Schutzgrenze nicht auf; `agent` kennt keine Replay-Grenze."""
    monkeypatch.setenv(variable, wert)
    assert replay_budget.Budget(str(tmp_path / "dynamisch"), teil).rest() == erwartet


# ------------------------------------------------------------------------------------ Eingaben

@pytest.mark.parametrize("inhalt", [b"{", b"[1]", b'{"replay": -1}'])
def test_kaputtes_buch_wird_nicht_zurueckgesetzt(tmp_path, inhalt):
    """Ein als 0 gelesenes, unbrauchbares Buch würde beim nächsten Buchen überschrieben: das Budget wäre zurückgesetzt."""
    ordner = tmp_path / "dynamisch"
    ordner.mkdir()
    (ordner / "tokens.json").write_bytes(inhalt)
    buch = replay_budget.Budget(str(ordner), "replay")
    for aufruf in (lambda: buch.buchen(1), buch.rest, buch.stand):
        with pytest.raises(replay_budget.BudgetFehler):
            aufruf()
    assert (ordner / "tokens.json").read_bytes() == inhalt


@pytest.mark.parametrize("delta", [-1, 1.5])
def test_ungueltiges_delta_aendert_das_buch_nicht(tmp_path, delta):
    """Ein negatives Delta erstattete Budget zurück, ein Bruch (z. B. `1.0` aus einer Usage-Zeile) machte `tokens.json` für alle unlesbar."""
    buch = replay_budget.Budget(str(tmp_path / "dynamisch"), "replay")
    assert buch.buchen(10) is True
    with pytest.raises(replay_budget.BudgetFehler):
        buch.buchen(delta)
    assert buch.stand() == {"replay": 10, "agent": 0}
