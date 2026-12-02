#!/usr/bin/env python3
"""Gemeinsamer Prozessrahmen von Injection-Replay (`replay.py`) und Pentest-Agent (`pentest.py`) im Skill security-audit (nur Standardbibliothek; Bibliotheksmodul, kein Aufruf von Hand).

Der Rahmen ist aus TF1 (`replay.py`, `replay_runner.py`) herausgelöst und verhält sich dort bis auf eine Ergänzung unverändert (`warten` beendet jetzt das Kind eines toten Runners, `kind_eines_toten_runners_beenden`); TF2 nutzt ihn ein zweites Mal. Er kennt weder Auftrag noch Befund noch Kind:
Er startet einen Runner losgelöst, hält die Einzelinstanz-Sperre, schreibt und liest den Status, lässt `warten` auf den Endstatus warten, beendet Runner und Kind und gibt dem
Runner Signal-, Herzschlag- und Gesamtfrist-Überwachung. Den Ablauf des Runners (was er je Befund bzw. je Sitzung tut) und die Form von Auftrag und Ergebnis bringt das CLI mit.
Sicherheitsgrenze wie `prozess.py`: Signale gehen nur über `prozess.py` an Gruppen, die der Aufrufer selbst gestartet hat oder über PID-Datei und Startzeit als eigene erkennt
(nie `pkill`, nie ein Name). Nach außen (stdout und stderr an die Hauptsession) gelangen nur feste Wörter, Zahlen und die festen Hinweistexte des CLI, nie Text aus Auftrag, Modell
oder Mitschnitt: `warten` gibt nur aus, was `status_pruefen` geprüft und `ergebnis_bauen` neu aufgebaut hat.

Schnittstelle: `Rahmen(ordnername, *, skript, befehl, status_datei, status_pruefen, ergebnis_bauen, kategorien, hinweise, leerer_status, sperre_gehalten=None, intern_argument=None)`
- `ordnername`: Unterordner des Zustandsordners (`<realpath(tmp)>/security-audit-<lauf>/<ordnername>/`): `dynamisch` (Replay), `pentest` (Agent, Docker-Instanz) oder `pentest-staging` (Agent,
  Staging-Ziel, TF3); erlaubt sind `[a-z]+` und `[a-z]+-[a-z]+` (`ORDNER_RE`: kein Punkt, kein Schrägstrich). Alle Dateien des Rahmens liegen darin;
  zwei Rahmen mit verschiedenem Namen teilen weder Sperre noch PID-Datei noch Herzschlag noch Status (`test_laufrahmen.py::test_zwei_rahmen_getrennte_sperren`).
- `skript`: absoluter Pfad des CLI; `starten` startet es als `<python> -I <skript> --intern-laufen <lauf> [<intern_argument>]` (der Name steht auch in den Meldungen auf stderr).
  `intern_argument` (optional, `[a-z]+`): das dritte Argument des internen Einstiegs, das dem CLI die Zielart des Rahmens nennt (`staging`; ohne Angabe nur zwei Argumente, wie `replay.py`).
  `befehl`: Name in `runner.pid`.
- `status_datei`: Dateiname des Status (`replay-status.json`). `status_pruefen(daten) -> dict | None` ist die **einzige** Prüfung des Status (Schema und Normalisierung gehören dem CLI;
  ein ungültiger Status gilt wie ein fehlender), `ergebnis_bauen(status) -> dict` baut daraus die Ausgabe von `warten`. Beide sind Funktionen, kein Schema-Dict: Wer die Rahmen von
  `replay.py` baut, übergibt `lambda daten: status_pruefen(daten)` usw., die beim Aufruf im Modul nachschlagen (so greifen Patches auf `replay.*` weiter).
- `kategorien`: die Abbruchkategorien des Status (Exit 4 von `warten`; muss `runner-abgebrochen` enthalten, das `warten` selbst vergibt, wenn der Runner ohne Endstatus endet),
  `hinweise`: fester Hinweistext je Kategorie (muss alle `kategorien` abdecken; bei `init-pruefung` mit Platzhalter `{feld}`; weitere Schlüssel, z. B. für Exit 3 des CLI, sind erlaubt),
  `leerer_status`: der Status, aus dem `warten` das Ergebnis eines toten Runners ohne Status baut.
- `sperre_gehalten(ordner) -> bool` (optional): ersetzt die eigentliche Sperrprüfung `laufrahmen.sperre_gehalten` (nur als Testhaken: `replay._sperre_gehalten`).
- Vertrag mit dem Status (der Rahmen liest nur diese drei Schlüssel, alles übrige gehört dem CLI): `zustand` (`laeuft` | `fertig` | `abgebrochen`), `kategorie` (nur bei `abgebrochen`, eine
  der `kategorien`), `feld` (nur bei Kategorie `init-pruefung`).
- Ordner und Dateien: `ordner(lauf)`, `ordner_betreten(lauf)` (legt `<zustand>/<ordnername>/` an, 0700, und wechselt per `chdir` dorthin, bevor irgendetwas anderes geschieht),
  `herzschlag_pfad/herzschlag_beruehren(ordner)`, `status_schreiben/status_lesen(ordner)` (`status_schreiben` prüft vorher mit `status_pruefen`, `ValueError` bei Verstoß: ein Fehler des
  Runners soll nicht erst `warten` überraschen; atomar), `start_lesen(ordner)` (`start.json`: `{"version": 1, "lauf", "auftrag", "repo"}`, absolute Pfade, dazu optional `reserve_agent`
  (ganze Zahl >= 0: Token des Teils `agent`, die der Runner nicht verbrauchen darf, `Budget(…, reserve=…)`; Standard 0, nur bei einem Wert > 0 in der Datei) und `ziel_host` (Staging: der Host
  des Ziels, ein Wort aus druckbaren ASCII-Zeichen ohne Leerraum; nur in der Datei 0600 des Staging-Rahmens, nie in einer Ausgabe); `start_lesen` gibt immer beide Schlüssel zurück, `0` und
  `None` ohne Eintrag; `ValueError` bei fehlender oder ungültiger Datei). Die Zielart steht nicht in der Datei, sondern nur im dritten Argument des Einstiegs (`intern_argument`).
- Sperre: `sperre_nehmen(ordner) -> int`, `sperre_gehalten(ordner) -> bool`. `runner_pid_schreiben(ordner, pid)`.
- Ablauf von `starten`: `starten(lauf, ordner, *, auftrag, repo, voraussetzungen)` nimmt die Sperre, beendet das Kind eines früheren Runners (`kind_eines_frueheren_runners_beenden`), räumt den
  Zustand eines früheren Starts weg (`zuruecksetzen`: Status, `runner.pid`, `start.json`, frischer `herzschlag`), ruft `voraussetzungen()` (Vorprüfungen des CLI, hier dürfen
  `Abbruch`-Ausnahmen entstehen), schreibt `start.json` (mit `reserve_agent` und `ziel_host`, wenn der Aufrufer sie übergibt) und startet den Runner (`runner_starten`); danach schließt es
  seinen Deskriptor der Sperre. Der Aufrufer prüft Argumente und Auftrag vorher (ohne Sperre) und gibt danach seine Ausgabe.
- `warten(ordner, sekunden) -> int`: 0 (fertig: `ergebnis_bauen(status)` als JSON-Zeile), 4 (vorzeitig: `kategorie: <k>`, `hinweis: <Text>`, danach das Ergebnis-JSON mit allem, was schon erhoben wurde;
  ist der Runner ohne Endstatus verschwunden, beendet `warten` zuvor das Kind, das er hinterließ: `kind_eines_toten_runners_beenden`) oder 5 (läuft noch; der Aufrufer meldet `laeuft`); die Ausgabe für Exit 4 steht auch einzeln als `vorzeitig(status, kategorie)` bereit. `RahmenFehler("kein-runner")`, wenn für den Lauf nie ein Runner gestartet wurde. `stoppen(ordner) -> "beendet" | "nichts"`
  (`prozess.stoppen_fuer`; `RahmenFehler("stoppen-fehlgeschlagen")`, wenn ein Signal nötig war und scheiterte).
- Runner: `runner_einstieg(lauf, laufen)` (der interne Einstieg `--intern-laufen`: `chdir` in den Ordner dieses Rahmens, prüfen, dass jemand die Sperre hält, dann `laufen(lauf) -> int`; welcher
  Rahmen es ist, wählt das CLI aus dem dritten Argument),
  `abbruch_ueberwachung(ordner, frist_s, herzschlag_s) -> Ueberwachung`; `Ueberwachung.signal_handler_installieren()`, `.abbrechen() -> str | None`, `.im_fenster(funktion, *args)`.
- Fehler: Der Rahmen wirft `RahmenFehler(grund, meldung)` mit `grund` aus `GRUENDE` (`lauf`, `laeuft-bereits`, `intern`, `kein-runner`, `stoppen-fehlgeschlagen`) und einer Meldung ohne
  Werte. Exit-Code und Kategorie wählt das CLI (die Kategorien der Ausgabe stehen in seiner Moduldoku und, wörtlich als `_Abbruch(<n>, "<kategorie>")`, in seinem Code: `test_skill_text.py`
  liest sie dort). Die Klasse `Abbruch` (Exit-Code, Kategorie, fester Hinweis, Meldung), `melden(e, skript)` und `ausgeben(daten)` sind die gemeinsame Ausgabeform beider CLIs.
- Beispiel für ein zweites CLI (TF2): `RAHMEN = laufrahmen.Rahmen("pentest", skript=SKRIPT, befehl="pentest", status_datei="status.json", status_pruefen=lambda d: status_pruefen(d),
  ergebnis_bauen=lambda s: ergebnis_bauen(s), kategorien=ABBRUCH_KATEGORIEN, hinweise=HINWEISE, leerer_status=LEERER_STATUS)`; `cmd_starten` ruft `ordner_betreten`, prüft Auftrag und
  Argumente, ruft `starten` mit seinen Vorprüfungen als `voraussetzungen`, übersetzt `RahmenFehler` in `Abbruch`; der Runner (`pentest_runner.laufen(lauf)`) nutzt `status_schreiben`,
  `start_lesen` und `abbruch_ueberwachung`; der interne Einstieg `--intern-laufen` geht über `runner_einstieg`.

Einzelinstanz (Review Focus 1): `<ordner>/runner.lock`. `starten` nimmt `flock(LOCK_EX | LOCK_NB)` (Sperre schon gehalten: `RahmenFehler("laeuft-bereits")`), vererbt den Deskriptor per
`pass_fds` an den Runner und schließt seinen eigenen nach dem Start; nie `LOCK_UN` (es gäbe die Sperre auch für den Runner frei: beide teilen die Dateibeschreibung). Der Runner hält die Sperre
bis zu seinem Ende; `runner_einstieg` verweigert den Start, wenn niemand sie hält. Die Sperre ist zugleich der Lebensbeweis des Runners für `warten` (sie ist frei, sobald der Prozess endet,
auch als Zombie oder nach `SIGKILL`; die PID-Datei dient nur `stoppen`): `warten` prüft sie zuerst, liest danach den Status; ein Runner, der seinen Endstatus schreibt und endet, wird so nie als
abgebrochen gemeldet. `sperre_gehalten` fragt mit einer eigenen Dateibeschreibung eine geteilte Sperre nicht blockierend an (sie scheitert an der exklusiven des Halters) und gibt sie beim
Schließen wieder frei; fehlt die Datei, hält sie niemand.

Prozesse: Der Runner startet losgelöst (eigene Session, stdin `/dev/null`, stdout und stderr in `runner.log`, `close_fds` bleibt an, `PWD` gesetzt, Arbeitsverzeichnis der Ordner), und `runner.pid`
entsteht vor der Rückkehr von `starten` über `prozess.pid_datei_schreiben`: nie eine PID-Datei ohne Startzeit (ließe sich der Prozess nicht ermitteln, beendet `starten` die Gruppe sofort und
meldet `intern`). Ein `kind.pid`, das ein mit SIGKILL beendeter Runner hinterließ, gehört einem Kind, das noch Abo-Token verbraucht; `starten` beendet es vor dem neuen Runner
(`prozess.beenden_wenn_eigen`, nur bei passender PID und Startzeit); ließe es sich nicht erkennen oder beenden, startet nichts (`intern`).

Zeit und Signale des Runners (`Ueberwachung`; alle Fristen an `time.monotonic()`, nie die Wanduhr): Die Gesamtfrist läuft ab Erzeugung. Der Herzschlag ist die mtime von `herzschlag` (`starten` und `warten`
berühren sie, `warten` mindestens alle 30 s): Die Überwachung merkt sich den zuletzt beobachteten Wert und die monotone Zeit des letzten Wechsels (auch ein Wechsel rückwärts zählt) und
vergleicht nie die Wanduhr mit der mtime. `abbrechen()` liefert den Grund (`GRUND_RUNNER`: Signal erhalten oder Herzschlag zu alt; `GRUND_GESAMT`: Gesamtfrist abgelaufen) oder `None`; das Backend
fragt es mindestens alle 0,25 s. SIGTERM und SIGINT setzen ein Flag. Blockiert der Runner dabei im Budget-Buch (`buchen()` und `rest()` warten unter `flock`; PEP 475 wiederholte den Aufruf nach einem
Signal, ein bloßes Flag liefe ins Leere), unterbricht der Handler per Ausnahme (`Unterbrechung`, eine `BaseException`, damit kein `except Exception` im Backend sie schluckt). Der Handler raised nur
im Fenster von `im_fenster`: Dort läuft das Kind schon unter dem `finally` des Backends, und weder der Start eines Kindes noch das Schreiben des Status kann zerrissen werden und ein Kind
zurücklassen. Ein weiteres Signal ändert nach dem ersten nichts mehr. `nur_verkuerzt(umgebungsvariable, standard)` liefert eine Frist, die die Umgebung nur verkürzen kann (Sekunden, auch mit
Nachkommastellen).
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import prozess  # noqa: E402

LAUF_RE = re.compile(r"[0-9a-f]{8}")
ORDNER_RE = re.compile(r"[a-z]+(-[a-z]+)?")        # Ordnername eines Rahmens: `dynamisch`, `pentest`, `pentest-staging`
INTERN_RE = re.compile(r"[a-z]+")                  # drittes Argument von `--intern-laufen` (`staging`)
HOST_RE = re.compile(r"[!-~]{1,255}")              # `ziel_host` in `start.json`: ein Wort aus druckbaren ASCII-Zeichen (die Prüfung gegen die Erlaubtliste gehört `ziele.py`)
SPERR_DATEI, PID_DATEI, LOG_DATEI, HERZSCHLAG_DATEI = "runner.lock", "runner.pid", "runner.log", "herzschlag"
START_DATEI, KIND_PID_DATEI = "start.json", "kind.pid"
HERZSCHLAG_ABSTAND = 30.0                          # `warten` berührt `herzschlag` mindestens so oft (die Frist des Runners ist deutlich länger)
POLL = 0.25
STATUS_MAX = 1024 * 1024
START_MAX = 64 * 1024
ZUSTAENDE = ("laeuft", "fertig", "abgebrochen")
INIT_PRUEFUNG = "init-pruefung"                    # die einzige Kategorie mit `feld`
GRUND_RUNNER = "runner-abgebrochen"                # Kategorie und Grund aus `abbrechen()`: Signal oder Herzschlag
GRUND_GESAMT = "zeitgrenze-gesamt"                 # Grund aus `abbrechen()`: Gesamtfrist abgelaufen
GRUENDE = ("lauf", "laeuft-bereits", "intern", "kein-runner", "stoppen-fehlgeschlagen")


# ------------------------------------------------------------------------------------ Ausnahmen und Ausgabe

class Abbruch(Exception):
    """Ende mit Exit-Code: `kategorie` und `hinweis` gehen auf stdout, `meldung` (ohne Werte) auf stderr."""

    def __init__(self, code: int, kategorie: str, hinweis: str | None = None, meldung: str | None = None):
        super().__init__(kategorie)
        self.code, self.kategorie, self.hinweis, self.meldung = code, kategorie, hinweis, meldung


class RahmenFehler(Exception):
    """Ein Fehler des Rahmens: `grund` (einer von `GRUENDE`) und `meldung` ohne Werte; Exit-Code und Kategorie der Ausgabe wählt das CLI."""

    def __init__(self, grund: str, meldung: str):
        super().__init__(grund)
        self.grund, self.meldung = grund, meldung


class Unterbrechung(BaseException):
    """Vom Signal-Handler im Fenster von `Ueberwachung.im_fenster` ausgelöst; eine `BaseException`, damit kein `except Exception` im Backend sie schluckt."""


def melden(e: Abbruch, skript: str) -> int:
    """`kategorie:` und `hinweis:` auf stdout, die Meldung mit dem Namen des CLI (`skript`, z. B. `replay.py`) auf stderr; Rückgabe: der Exit-Code."""
    print(f"kategorie: {e.kategorie}")
    if e.hinweis:
        print(f"hinweis: {e.hinweis}")
    if e.meldung:
        print(f"{skript}: {e.meldung}", file=sys.stderr)
    return e.code


def ausgeben(daten: dict) -> None:
    print(json.dumps(daten, ensure_ascii=False))


# ------------------------------------------------------------------------------------ Hilfen ohne Rahmen

def zustand_ordner(lauf: str) -> str:
    """`<realpath(tmp)>/security-audit-<lauf>` wie `poc.zustand_ordner`; `ValueError` bei ungültiger Lauf-ID."""
    if not isinstance(lauf, str) or not LAUF_RE.fullmatch(lauf):
        raise ValueError("ungültige Lauf-ID")
    basis = os.path.realpath(tempfile.gettempdir())
    pfad = os.path.join(basis, f"security-audit-{lauf}")
    if os.path.commonpath([basis, pfad]) != basis or os.path.dirname(pfad) != basis:
        raise ValueError("Zustandsordner liegt nicht unter dem Temp-Ordner")
    return pfad


def atomar_schreiben(pfad: str, daten: dict, praefix: str = ".tmp-") -> None:
    """JSON atomar schreiben (Temp-Datei im selben Ordner, `fsync`, `os.replace`), Modus 0600."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(pfad)), prefix=praefix, suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(daten, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, pfad)
    except BaseException:
        if os.path.lexists(tmp):
            os.unlink(tmp)
        raise


def klein_lesen(pfad: str, maximum: int) -> bytes | None:
    """Inhalt einer kleinen regulären Datei ohne Symlink und ohne auf ein FIFO zu warten; `None`, wenn sie fehlt, irregulär oder zu groß ist."""
    try:
        fd = os.open(pfad, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        roh = os.read(fd, maximum + 1)
    except OSError:
        return None
    finally:
        os.close(fd)
    return roh if len(roh) <= maximum else None


def ganzzahl(wert: object, hoechstens: int | None = None) -> bool:
    """Eine echte ganze Zahl (kein `bool`) von 0 bis `hoechstens`?"""
    return type(wert) is int and wert >= 0 and (hoechstens is None or wert <= hoechstens)


def nur_verkuerzt(umgebungsvariable: str, standard: float) -> float:
    """`standard`, über die Umgebungsvariable nur verkürzbar (ungültig, 0, negativ, nicht endlich oder größer als der Standard gelten nicht)."""
    try:
        wert = float(os.environ.get(umgebungsvariable, ""))
    except ValueError:
        return standard
    return wert if 0 < wert < standard else standard


def sperre_gehalten(ordner: str) -> bool:
    """Hält irgendein Prozess `<ordner>/runner.lock`? Eine eigene Dateibeschreibung versucht eine geteilte Sperre nicht blockierend (sie scheitert an der exklusiven des
    Halters) und gibt sie beim Schließen wieder frei. Fehlt die Datei, hält sie niemand."""
    try:
        fd = os.open(os.path.join(ordner, SPERR_DATEI), os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC)
    except FileNotFoundError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    finally:
        os.close(fd)
    return False


_sperre_direkt = sperre_gehalten                   # der Parameter `sperre_gehalten` von `Rahmen` verdeckt den Namen im Konstruktor


# ------------------------------------------------------------------------------------ Überwachung im Runner

class Ueberwachung:
    """Signal-Flag, Herzschlag und Gesamtfrist eines Runners (Moduldoku, „Zeit und Signale des Runners“); erzeugt über `Rahmen.abbruch_ueberwachung`."""

    def __init__(self, herzschlag_pfad: str, frist_s: float, herzschlag_s: float):
        self.herzschlag_pfad = herzschlag_pfad
        self.start = time.monotonic()
        self.gesamt_ende = self.start + frist_s
        self.herzschlag_frist = herzschlag_s
        self.signal_erhalten = False
        self.unterbrechbar = False
        self.herzschlag_mtime = self._mtime()
        self.herzschlag_wechsel = self.start

    def signal_handler_installieren(self) -> None:
        """SIGTERM und SIGINT setzen das Flag und unterbrechen im Fenster von `im_fenster` per `Unterbrechung`."""
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, self._bei_signal)

    def _bei_signal(self, signum, frame) -> None:
        self.signal_erhalten = True
        if self.unterbrechbar:
            self.unterbrechbar = False
            raise Unterbrechung()

    def im_fenster(self, funktion, *args):
        """`funktion(*args)` ausführen; nur solange sie läuft, darf der Signal-Handler den Runner per `Unterbrechung` unterbrechen (ein Signal vor dem Fenster hat nur das Flag
        gesetzt und unterbricht sofort beim Eintritt). Für Aufrufe, die unter `flock` blockieren können (das Budget-Buch)."""
        self.unterbrechbar = True
        try:
            if self.signal_erhalten:
                raise Unterbrechung()
            return funktion(*args)
        finally:
            self.unterbrechbar = False

    def _mtime(self) -> int | None:
        try:
            return os.stat(self.herzschlag_pfad).st_mtime_ns
        except OSError:
            return None

    def abbrechen(self) -> str | None:
        """Grund, warum der Lauf jetzt enden muss (Signal, Herzschlag, Gesamtfrist), sonst `None`; vom Backend mindestens alle 0,25 s gefragt."""
        if self.signal_erhalten:
            return GRUND_RUNNER
        jetzt = time.monotonic()
        if jetzt >= self.gesamt_ende:
            return GRUND_GESAMT
        mtime = self._mtime()
        if mtime != self.herzschlag_mtime:                     # ein Wechsel (auch rückwärts: jemand hat die Datei berührt)
            self.herzschlag_mtime, self.herzschlag_wechsel = mtime, jetzt
        elif jetzt - self.herzschlag_wechsel >= self.herzschlag_frist:
            return GRUND_RUNNER
        return None


# ------------------------------------------------------------------------------------ der Rahmen

class Rahmen:
    """Der Prozessrahmen eines CLI mit Runner (Moduldoku): Ordner, Sperre, Status, `starten`, `warten`, `stoppen`, Überwachung des Runners."""

    def __init__(self, ordnername: str, *, skript: str, befehl: str, status_datei: str, status_pruefen, ergebnis_bauen, kategorien, hinweise: dict, leerer_status: dict,
                 sperre_gehalten=None, intern_argument: str | None = None):
        if not ORDNER_RE.fullmatch(ordnername) or os.path.basename(status_datei) != status_datei or not status_datei:
            raise ValueError("Ordnername oder Statusdatei ungültig")
        if intern_argument is not None and not INTERN_RE.fullmatch(intern_argument):
            raise ValueError("intern_argument ungültig")
        if GRUND_RUNNER not in kategorien or any(k not in hinweise for k in kategorien):
            raise ValueError("kategorien muss runner-abgebrochen enthalten und hinweise muss alle kategorien abdecken")
        self.ordnername, self.skript, self.skript_name, self.befehl = ordnername, skript, os.path.basename(skript), befehl
        self.intern_argument = intern_argument
        self.status_datei, self._status_pruefen, self._ergebnis_bauen = status_datei, status_pruefen, ergebnis_bauen
        self.kategorien, self.hinweise, self.leerer_status = kategorien, hinweise, leerer_status
        self._sperre_gehalten = sperre_gehalten if sperre_gehalten is not None else _sperre_direkt
        self._praefix = f".tmp-{befehl}-"

    # -------------------------------------------------------------------------------- Ordner und Dateien

    def ordner(self, lauf: str) -> str:
        """`<zustand>/<ordnername>`; `ValueError` bei ungültiger Lauf-ID."""
        return os.path.join(zustand_ordner(lauf), self.ordnername)

    def ordner_betreten(self, lauf: str) -> str:
        """Der Ordner `<zustand>/<ordnername>/` (wird bei Bedarf angelegt, 0700) wird Arbeitsverzeichnis, bevor irgendetwas anderes geschieht (nichts läuft im geprüften Repo).
        `RahmenFehler("lauf")`, wenn der Zustandsordner oder der Ordner fehlt bzw. nicht dem User gehört."""
        zustand = zustand_ordner(lauf)
        ordner = os.path.join(zustand, self.ordnername)
        if not prozess.eigener_ordner(zustand):
            raise RahmenFehler("lauf", "Zustandsordner des Laufs fehlt oder ist unbrauchbar (poc.py neu)")
        try:
            os.mkdir(ordner, 0o700)
        except FileExistsError:
            pass
        if not prozess.eigener_ordner(ordner):
            raise RahmenFehler("lauf", f"Ordner {self.ordnername}/ ist unbrauchbar")
        os.chdir(ordner)
        return ordner

    def herzschlag_pfad(self, ordner: str) -> str:
        return os.path.join(ordner, HERZSCHLAG_DATEI)

    def herzschlag_beruehren(self, ordner: str) -> None:
        """`herzschlag` anlegen, falls nötig, und seine mtime auf jetzt setzen."""
        fd = os.open(self.herzschlag_pfad(ordner), os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            os.utime(fd)
        finally:
            os.close(fd)

    # -------------------------------------------------------------------------------- Status und Start

    def status_pruefen(self, daten: object) -> dict | None:
        """Der Status nach dem Schema des CLI, normalisiert, oder `None`."""
        return self._status_pruefen(daten)

    def status_schreiben(self, ordner: str, status: dict) -> None:
        """Die Statusdatei atomar schreiben; `ValueError`, wenn `status` nicht zum Schema passt (ein Fehler des Runners soll nicht erst `warten` überraschen)."""
        if self.status_pruefen(status) is None:
            raise ValueError("Status passt nicht zum Schema")
        atomar_schreiben(os.path.join(ordner, self.status_datei), status, self._praefix)

    def status_lesen(self, ordner: str) -> dict | None:
        """Geprüfter Status (siehe `status_pruefen`) oder `None`, wenn die Datei fehlt oder nicht passt."""
        roh = klein_lesen(os.path.join(ordner, self.status_datei), STATUS_MAX)
        if roh is None:
            return None
        try:
            return self.status_pruefen(json.loads(roh.decode("utf-8")))
        except (ValueError, RecursionError):
            return None

    def start_schreiben(self, ordner: str, lauf: str, auftrag: str, repo: str, *, reserve_agent: int = 0, ziel_host: str | None = None) -> None:
        """`start.json` (0600) schreiben; `reserve_agent` und `ziel_host` nur, wenn sie gesetzt sind (ohne sie bleibt die Datei wie in TF1/TF2)."""
        daten = {"version": 1, "lauf": lauf, "auftrag": auftrag, "repo": repo}
        if reserve_agent:
            daten["reserve_agent"] = reserve_agent
        if ziel_host is not None:
            daten["ziel_host"] = ziel_host
        atomar_schreiben(os.path.join(ordner, START_DATEI), daten, self._praefix)

    def start_lesen(self, ordner: str) -> dict:
        """`{"lauf", "auftrag", "repo", "reserve_agent", "ziel_host"}` aus `start.json` (geschrieben von `starten`; `reserve_agent` 0 und `ziel_host` `None` ohne Eintrag); `ValueError`,
        wenn sie fehlt oder nicht passt."""
        roh = klein_lesen(os.path.join(ordner, START_DATEI), START_MAX)
        try:
            daten = json.loads(roh.decode("utf-8")) if roh is not None else None
        except (ValueError, RecursionError):
            daten = None
        if not (isinstance(daten, dict) and daten.get("version") == 1 and isinstance(daten.get("lauf"), str) and LAUF_RE.fullmatch(daten["lauf"])
                and all(isinstance(daten.get(k), str) and os.path.isabs(daten[k]) for k in ("auftrag", "repo"))
                and ganzzahl(daten.get("reserve_agent", 0)) and (daten.get("ziel_host") is None or (isinstance(daten["ziel_host"], str) and HOST_RE.fullmatch(daten["ziel_host"])))):
            raise ValueError("start.json fehlt oder ist ungültig")
        return {"lauf": daten["lauf"], "auftrag": daten["auftrag"], "repo": daten["repo"], "reserve_agent": daten.get("reserve_agent", 0), "ziel_host": daten.get("ziel_host")}

    def hinweis_text(self, kategorie: str, feld: str | None = None) -> str:
        """Fester Hinweistext zu einer Kategorie (bei `init-pruefung` mit dem Feld)."""
        return self.hinweise[kategorie].format(feld=feld) if kategorie == INIT_PRUEFUNG else self.hinweise[kategorie]

    def ergebnis_bauen(self, status: dict) -> dict:
        """Die Ausgabe von `warten` aus einem geprüften Status (die Funktion des CLI)."""
        return self._ergebnis_bauen(status)

    # -------------------------------------------------------------------------------- Einzelinstanz-Sperre

    def sperre_nehmen(self, ordner: str) -> int:
        """`runner.lock` nicht blockierend sperren; der Deskriptor bleibt offen (der Aufrufer schließt ihn, nie mit `LOCK_UN`). `RahmenFehler("laeuft-bereits")`, wenn schon gehalten."""
        fd = os.open(os.path.join(ordner, SPERR_DATEI), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(fd)
            raise RahmenFehler("laeuft-bereits", "für diesen Lauf läuft schon ein Runner") from None
        except BaseException:
            os.close(fd)
            raise
        return fd

    def sperre_gehalten(self, ordner: str) -> bool:
        """Hält irgendein Prozess die Sperre dieses Ordners (Parameter `sperre_gehalten` des Rahmens, sonst `laufrahmen.sperre_gehalten`)?"""
        return self._sperre_gehalten(ordner)

    # -------------------------------------------------------------------------------- starten

    def kind_eines_frueheren_runners_beenden(self, ordner: str) -> None:
        """Unter der Sperre läuft kein Runner mehr; ein `kind.pid`, das ein mit SIGKILL beendeter Runner hinterließ, gehört einem Kind, das noch Abo-Token verbraucht und in ein
        `*.aufrufe.jsonl` schreiben kann, das der neue Runner gleich neu anlegt. Es wird vorher beendet (nur wenn PID und Startzeit stimmen, `prozess.beenden_wenn_eigen`); ließe
        es sich nicht erkennen oder beenden, startet nichts (`RahmenFehler("intern")`): Der neue Runner überschriebe sonst die einzige Spur."""
        if prozess.beenden_wenn_eigen(os.path.join(ordner, KIND_PID_DATEI), gnade=prozess.KIND_GNADE) == "fehler":
            raise RahmenFehler("intern", "kind.pid eines früheren Runners nicht erkennbar oder das Kind ließ sich nicht beenden (poc.py aufraeumen oder von Hand prüfen)")

    def zuruecksetzen(self, ordner: str) -> None:
        """Zustand eines früheren Starts entfernen (unter der Sperre: kein Runner lebt) und eine frische `herzschlag`-Datei anlegen."""
        for name in (self.status_datei, PID_DATEI, START_DATEI):
            try:
                os.unlink(os.path.join(ordner, name))
            except FileNotFoundError:
                pass
        self.herzschlag_beruehren(ordner)

    def runner_pid_schreiben(self, ordner: str, pid: int) -> None:
        """`runner.pid` mit PID, Startzeit und Befehl (`prozess.pid_datei_schreiben`); `OSError`, wenn die Startzeit nicht ermittelbar ist (nie eine PID-Datei ohne Startzeit)."""
        prozess.pid_datei_schreiben(os.path.join(ordner, PID_DATEI), pid, self.befehl)

    def runner_starten(self, lauf: str, ordner: str, sperre: int) -> None:
        """Runner losgelöst starten (der Deskriptor der Sperre geht per `pass_fds` an ihn) und `runner.pid` schreiben."""
        env = dict(os.environ)
        env["PWD"] = ordner
        log = os.open(os.path.join(ordner, LOG_DATEI), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        try:
            argv = [sys.executable, "-I", self.skript, "--intern-laufen", lauf, *([self.intern_argument] if self.intern_argument else [])]
            proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=log, stderr=log, cwd=ordner, env=env, pass_fds=(sperre,), start_new_session=True, close_fds=True)
        except OSError:
            raise RahmenFehler("intern", "Runner nicht startbar") from None
        finally:
            os.close(log)
        try:
            self.runner_pid_schreiben(ordner, proc.pid)
        except OSError:
            prozess.gruppe_beenden(proc.pid, proc=proc)
            raise RahmenFehler("intern", "runner.pid nicht schreibbar") from None

    def starten(self, lauf: str, ordner: str, *, auftrag: str, repo: str, voraussetzungen, reserve_agent: int = 0, ziel_host: str | None = None) -> None:
        """Die Schritte von `starten` unter der Sperre (Moduldoku); `voraussetzungen()` sind die Vorprüfungen des CLI; `reserve_agent` und `ziel_host` landen in `start.json`. `RahmenFehler`,
        wenn die Sperre schon gehalten wird, ein Kind eines früheren Runners bleibt oder der Runner nicht startet; Ausnahmen aus `voraussetzungen` gehen unverändert durch (die Sperre wird in
        jedem Fall geschlossen)."""
        sperre = self.sperre_nehmen(ordner)
        try:
            self.kind_eines_frueheren_runners_beenden(ordner)
            self.zuruecksetzen(ordner)
            voraussetzungen()
            self.start_schreiben(ordner, lauf, auftrag, repo, reserve_agent=reserve_agent, ziel_host=ziel_host)
            self.runner_starten(lauf, ordner, sperre)
        finally:
            os.close(sperre)                           # nur schließen, nie `LOCK_UN`: der Runner hält dieselbe Sperre

    # -------------------------------------------------------------------------------- warten, stoppen

    def vorzeitig(self, status: dict, kategorie: str) -> int:
        """Exit 4: Kategorie, fester Hinweis, danach das Ergebnis-JSON mit allem, was schon erhoben wurde."""
        feld = status["feld"] if kategorie == INIT_PRUEFUNG else None
        ergebnis = self.ergebnis_bauen({**status, "kategorie": kategorie, "feld": feld})
        print(f"kategorie: {kategorie}")
        print(f"hinweis: {self.hinweis_text(kategorie, feld)}")
        ausgeben(ergebnis)
        return 4

    def warten(self, ordner: str, sekunden: float) -> int:
        """Höchstens `sekunden` auf einen Endstatus warten (berührt `herzschlag`); 0 und 4 mit Ausgabe (Moduldoku), 5, wenn der Runner noch läuft. `RahmenFehler("kein-runner")`."""
        if not os.path.lexists(os.path.join(ordner, PID_DATEI)) and not os.path.lexists(os.path.join(ordner, self.status_datei)):
            raise RahmenFehler("kein-runner", "für diesen Lauf wurde kein Runner gestartet")
        ende = time.monotonic() + sekunden
        letzter_schlag = None
        while True:
            jetzt = time.monotonic()
            if letzter_schlag is None or jetzt - letzter_schlag >= HERZSCHLAG_ABSTAND:
                self.herzschlag_beruehren(ordner)
                letzter_schlag = jetzt
            lebt = self.sperre_gehalten(ordner)        # zuerst die Sperre, dann der Status: was der Runner vor seinem Ende schrieb, sieht der Leser sicher
            status = self.status_lesen(ordner)
            if status is not None and status["zustand"] == "fertig":
                ausgeben(self.ergebnis_bauen(status))
                return 0
            if status is not None and status["zustand"] == "abgebrochen":
                return self.vorzeitig(status, status["kategorie"])
            if not lebt:
                self.kind_eines_toten_runners_beenden(ordner)
                return self.vorzeitig(status or self.leerer_status, GRUND_RUNNER)
            if jetzt >= ende:
                return 5
            time.sleep(min(POLL, max(ende - jetzt, 0.0)))

    def kind_eines_toten_runners_beenden(self, ordner: str) -> None:
        """Der Runner ist ohne Endstatus verschwunden (SIGKILL, Absturz): Ein Kind, das er hinterließ (`kind.pid`, nur in einem echten Ordner des Users und bei passender PID und Startzeit, `prozess.beenden_wenn_eigen`), hat
        keine Frist und keine Token-Zählung mehr und läuft weiter, bis es von selbst endet; die Hauptsession fährt nach Exit 4 mit `neustart` fort. Es wird hier beendet. Gelingt das nicht,
        steht eine Zeile ohne Werte auf stderr; `warten` meldet trotzdem."""
        eigen = prozess.eigener_ordner(ordner) and prozess.eigener_ordner(os.path.dirname(os.path.abspath(ordner)))        # wie `prozess.stoppen_fuer`: nie über einen Symlink oder fremden Ordner
        if not eigen or prozess.beenden_wenn_eigen(os.path.join(ordner, KIND_PID_DATEI), gnade=prozess.KIND_GNADE) == "fehler":
            print(f"{self.skript_name}: Kindprozess des beendeten Runners ließ sich nicht beenden ({self.skript_name} stoppen oder poc.py aufraeumen)", file=sys.stderr)

    def stoppen(self, ordner: str) -> str:
        """Runner und danach dessen Kindgruppe beenden (`prozess.stoppen_fuer`, nur eigene Prozesse); `beendet` oder `nichts`, `RahmenFehler("stoppen-fehlgeschlagen")` bei `fehler`."""
        ergebnis = prozess.stoppen_fuer(ordner)
        if ergebnis == "fehler":
            raise RahmenFehler("stoppen-fehlgeschlagen", "Runner oder Kindprozess ließ sich nicht beenden")
        return ergebnis

    # -------------------------------------------------------------------------------- Runner

    def runner_einstieg(self, lauf: str, laufen) -> int:
        """Interner Einstieg des Runners (`--intern-laufen <lauf> [<intern_argument>]`, nur von `starten` gestartet): `chdir` in den Ordner dieses Rahmens, prüfen, dass jemand die Einzelinstanz-Sperre hält (der Runner erbt sie von
        `starten`; ohne sie sähe `warten` ihn als tot), dann `laufen(lauf) -> int`; Exit 1 ohne Sperre."""
        ordner = self.ordner(lauf)
        os.chdir(ordner)
        if not self.sperre_gehalten(ordner):
            print(f"{self.skript_name}: --intern-laufen gehört zu `starten` (die Sperre {SPERR_DATEI} wird nicht gehalten)", file=sys.stderr)
            return 1
        return laufen(lauf)

    def abbruch_ueberwachung(self, ordner: str, frist_s: float, herzschlag_s: float) -> Ueberwachung:
        """Die Überwachung des Runners: Gesamtfrist `frist_s` ab jetzt, Herzschlag-Frist `herzschlag_s` (beide in Sekunden, von der monotonen Uhr)."""
        return Ueberwachung(self.herzschlag_pfad(ordner), frist_s, herzschlag_s)
