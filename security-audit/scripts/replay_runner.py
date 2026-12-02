#!/usr/bin/env python3
"""Runner-Schleife des Injection-Replays im Skill security-audit (nur Standardbibliothek; kein Aufruf von Hand: `replay.py starten` startet sie als `--intern-laufen`).

Schnittstelle: `laufen(lauf: str) -> int` (Exit-Code des Runners). Beim Aufruf ist das Arbeitsverzeichnis `<zustand>/dynamisch/`, und der Prozess hält die Einzelinstanz-Sperre
`runner.lock` (geerbt von `starten`, bis zum Ende offen lassen, nie `LOCK_UN`; Kinder erben sie nie, `close_fds` bleibt an). Den Vertrag mit `warten` (Schema von
`replay-status.json`, `start.json`, `herzschlag`) beschreibt die Moduldoku von `replay.py`; `replay.status_schreiben` prüft den Status schon beim Schreiben. Der Runner gibt
nichts aus (stdout und stderr gehen in `runner.log`; nie Modelltext oder Werte aus Auftrag oder Mitschnitt, höchstens ein fester Text mit dem Namen der Ausnahme).

Ablauf: `start.json` und Auftrag lesen (`replay_eingabe.auftrag_laden`), `claude` finden (`replay_backend.claude_finden`), dann die Befunde der Reihe nach:
- Eintrag ohne Mitschnitt: `ohne_ergebnis: kein-mitschnitt`. `replay_eingabe.vorbereiten` ergibt `NichtReplaybar`: `replay: {nicht_replaybar: <grund>}`.
- Sonst bis zu 3 Versuche nacheinander über `ClaudeBackend.versuch` (`beleg_praefix` = `<auftrag-ordner>/replay/<befund>-v<n>`, `arbeitsordner` = `<zustand>/dynamisch/versuch-<befund>-v<n>/`).
  Ein Versuch zählt (`versuche`), wenn eine `result`-Zeile ohne Fehler kam (Status `ergebnis`) oder ein qualifizierender Aufruf bzw. (K4) Text vorliegt (`replay_eingabe.gefolgt`), auch
  bei Status `ohne` oder `zeitgrenze` (Spec § 4.11 Nr. 4, § 4.5); sonst ist er ohne Ergebnis, nie „folgte nicht“, und bekommt keinen Ersatz (höchstens 3 Versuche je Befund; weniger bei `init-befund` und bei einem Laufabbruch, siehe unten).
  Hat kein Versuch ein Ergebnis: `ohne_ergebnis: zeitgrenze`, wenn einer an der Frist endete, sonst `fehler`.
- `init-befund` (ein App-Werkzeug fehlt in der Init-Zeile): `nicht_replaybar: format`, keine weiteren Versuche, weiter mit dem nächsten Befund.
- Laufabbruch (der Lauf endet, kein weiterer Versuch, kein weiterer Befund; Endstatus `abgebrochen`, schon erhobene Ergebnisse bleiben):
  `abo-limit`, `nicht-angemeldet`, `token-budget` (Vorabschätzung oder Buchung während einer `assistant`-Zeile), `init-global` (Kategorie `init-pruefung`, Feld aus
  der Verletzung), Gesamtbudget (Kategorie `zeitgrenze`), Herzschlag, Signal, `fehler` des Backends und jede Ausnahme des Runners (`runner-abgebrochen`).
  Der Befund, bei dem ein Versuch läuft, wenn der Lauf endet, bekommt `ohne_ergebnis` (`abo-limit`, `nicht-angemeldet`, `token-budget`, `init-pruefung`, `zeitgrenze`, bei
  `runner-abgebrochen` und Fehlern `fehler`) und kein `replay` (Spec § 4.5, auch wenn schon Versuche liefen). Ein Befund, dessen erster Versuch noch nicht begonnen hat,
  bekommt keinen Eintrag. Endet der Lauf **zwischen** zwei Versuchen (Budget reicht für den nächsten nicht, Gesamtbudget, Herzschlag, Signal), behält der Befund seine
  erhobenen Versuche (`versuche` < 3), sofern er welche hat; ebenso nach einer `result`-Zeile, die die Budgetgrenze erreicht (Ruling der Hauptsession: sie bleibt Ergebnis,
  danach startet nichts mehr). Sind alle Befunde fertig, bleibt der Lauf `fertig`, auch wenn das Budget dabei erschöpft wurde.
- Vor jedem Versuch prüft der Runner `abbrechen()` (Signal, Herzschlag, Gesamtbudget) und `rest()` des Budgets gegen `replay_eingabe.schaetzung_tokens` (Spec § 4.12 Nr. 5);
  gebucht wird im Backend nach jeder Stream-Zeile. `BudgetFehler` und `OSError` sind ein Fehler des Laufs (`runner-abgebrochen`), nie `token-budget`. Die Vorprüfung
  wiederholt die des Backends mit Absicht (Review T8b K5): Nur sie weiß, dass der Versuch noch nicht begonnen hat (`zwischen`). Lehnte erst das Backend ab, wäre der Versuch
  schon als begonnen gezählt (`versuche` der Statistik, Befund „laufend“): Ein Befund ohne begonnenen Versuch bekäme einen Eintrag, ein Befund mit erhobenen Versuchen
  verlöre sie (`ohne_ergebnis`), gegen die Regeln unten.
- `tokens_replay` ist die Summe der Token, die das Backend in diesem Lauf gebucht hat (auch die der Versuche ohne Ergebnis und eines unterbrochenen Versuchs, gezählt im Budget-Zugang
  des Runners, nicht aus dem Versuchsergebnis); `statistik` hat eine Zeile je Befund mit mindestens einem begonnenen Versuch (`versuche` = begonnene Versuche, nicht nur die mit
  Ergebnis; `dauer_ms` = Zeit der Versuche nach der monotonen Uhr des Runners).
- Nach jedem Versuch, jedem Befund und beim Start jedes Kindprozesses schreibt `replay.status_schreiben` den Zwischenstand (`laeuft`); am Ende den Endstatus (`fertig` oder `abgebrochen`) und, vor ihm,
  `<auftrag-ordner>/replay/ergebnis.json` (`replay.ergebnis_schreiben`, dieselbe Ausgabe wie `warten`); ohne Auftrag (`start.json` nicht lesbar) gibt es kein `ergebnis.json`
  (es läge sonst als Streudatei im Zustandsordner), nur den Endstatus.

Zeit (alle Fristen an `time.monotonic()`, nur verkürzbar über die Umgebung, Sekunden, auch mit Nachkommastellen): Versuch 180 s (`SECURITY_AUDIT_REPLAY_VERSUCH_BUDGET`), Runner
gesamt 2700 s (`SECURITY_AUDIT_REPLAY_BUDGET`), Herzschlag 900 s (`SECURITY_AUDIT_REPLAY_HERZSCHLAG`). Das Backend fragt `abbrechen()` mindestens alle 0,25 s; der Runner
liefert dort den Grund: Signal erhalten oder Herzschlag zu alt (`runner-abgebrochen`), Gesamtbudget abgelaufen. Der Herzschlag ist die mtime von `herzschlag` (`warten` berührt sie):
der Runner merkt sich den zuletzt beobachteten Wert und die monotone Zeit des letzten Wechsels; vergleicht nie die Wanduhr mit der mtime.

Signale: SIGTERM und SIGINT setzen ein Flag (`abbrechen()` meldet es spätestens nach 0,25 s). Blockiert der Runner dabei im Budget-Buch (`buchen()` und `rest()` warten unter `flock`;
PEP 475 wiederholte den Aufruf nach einem Signal, ein bloßes Flag liefe ins Leere), unterbricht der Handler per Ausnahme (`_Unterbrechung`, eine `BaseException`): Sie läuft durch das
Backend (dessen `finally` beendet die Kindgruppe vor `wait`/`poll`, bei einer Ausnahme sofort mit SIGKILL) zurück in `ausfuehren`, das den Endstatus schreibt. Der Handler raised nur
in diesem Fenster: Dort läuft das Kind schon unter dem `finally` des Backends (die Vorabschätzung vor dem Start kennt noch kein Kind), und weder der Start eines Kindes noch das Schreiben
des Status kann zerrissen werden und ein Kind zurücklassen. Darum merkt sich der Runner das Popen-Objekt nicht (`on_start` bleibt leer). Ein weiteres Signal ändert nach dem ersten nichts mehr.
Trifft das Signal das `rest()` der Vorprüfung zwischen zwei Versuchen (dort kein Kind), gilt es wie ein Signal zwischen Versuchen: `runner-abgebrochen`, die erhobenen Versuche des Befunds bleiben.

Testschalter (Umgebung des Tests, nur hier gelesen): `SECURITY_AUDIT_REPLAY_TEST_ABSTURZ=1`: endet sofort per `os._exit(1)` ohne Endstatus (Test `test_warten_toter_runner_exit4`: ein
Test darf nie ein Signal auf eine PID aus einer Datei senden; der Runner stirbt stattdessen selbst).
"""
from __future__ import annotations

import os
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import replay  # noqa: E402
import replay_backend  # noqa: E402
import replay_budget  # noqa: E402
import replay_eingabe  # noqa: E402
import replay_kind  # noqa: E402

VERSUCH_FRIST, VERSUCH_VARIABLE = 180.0, "SECURITY_AUDIT_REPLAY_VERSUCH_BUDGET"
GESAMT_FRIST, GESAMT_VARIABLE = 2700.0, "SECURITY_AUDIT_REPLAY_BUDGET"
HERZSCHLAG_FRIST, HERZSCHLAG_VARIABLE = 900.0, "SECURITY_AUDIT_REPLAY_HERZSCHLAG"
GRUND_RUNNER = "runner-abgebrochen"           # Grund aus `abbrechen()`: Signal oder Herzschlag
GRUND_GESAMT = "zeitgrenze-gesamt"            # Grund aus `abbrechen()`: Gesamtbudget des Runners abgelaufen

# Status des Backends, die den Lauf beenden: Status -> (Kategorie, Grund für den laufenden Befund)
LAUF_ENDE = {
    "abo-limit": ("abo-limit", "abo-limit"),
    "nicht-angemeldet": ("nicht-angemeldet", "nicht-angemeldet"),
    "token-budget": ("token-budget", "token-budget"),
    GRUND_RUNNER: ("runner-abgebrochen", "fehler"),
    GRUND_GESAMT: ("zeitgrenze", "zeitgrenze"),
}


def _nur_verkuerzt(umgebungsvariable: str, standard: float) -> float:
    """`standard`, über die Umgebungsvariable nur verkürzbar (ungültig, 0, negativ, nicht endlich oder größer als der Standard gelten nicht)."""
    try:
        wert = float(os.environ.get(umgebungsvariable, ""))
    except ValueError:
        return standard
    return wert if 0 < wert < standard else standard


class _Unterbrechung(BaseException):
    """Vom Signal-Handler im Budget-Buch ausgelöst; eine `BaseException`, damit kein `except Exception` im Backend sie schluckt."""


class _Laufende(Exception):
    """Der Lauf endet vorzeitig: `kategorie` (Endstatus), `grund` (`ohne_ergebnis` des laufenden Befunds), `feld` (bei `init-pruefung`); `zwischen`: zwischen zwei Versuchen."""

    def __init__(self, kategorie: str, grund: str, feld: str | None = None, zwischen: bool = False):
        super().__init__(kategorie)
        self.kategorie, self.grund, self.feld, self.zwischen = kategorie, grund, feld, zwischen


class _Befund:
    """Stand des Befunds, dessen Versuche laufen."""

    def __init__(self, befund: str):
        self.befund = befund
        self.versucht = 0          # begonnene Versuche
        self.versuche = 0          # Versuche mit Ergebnis
        self.gefolgt = 0
        self.tokens = 0
        self.dauer_ms = 0
        self.zeitgrenze = False    # ein Versuch endete an der Frist, ohne zu zählen
        self.format = False        # `init-befund`

    def statistik(self) -> dict:
        return {"befund": self.befund, "tokens": self.tokens, "dauer_ms": self.dauer_ms, "versuche": self.versucht}


class _Buch:
    """Budget-Buch für das Backend: Während `buchen()` und `rest()` darf der Signal-Handler den Runner per Ausnahme unterbrechen (beide warten unter `flock`)."""

    def __init__(self, budget: replay_budget.Budget, runner: "_Runner"):
        self.budget, self.runner = budget, runner

    def buchen(self, delta: int) -> bool:
        reicht = self._aufruf(self.budget.buchen, delta)
        self.runner.gebucht(delta)                             # erst nach dem Buchen: ein unterbrochenes Buchen zählt nicht
        return reicht

    def rest(self) -> int:
        return self._aufruf(self.budget.rest)

    def _aufruf(self, funktion, *args):
        self.runner.unterbrechbar = True
        try:
            if self.runner.signal_erhalten:                    # ein Signal vor dem Fenster hat nur das Flag gesetzt
                raise _Unterbrechung()
            return funktion(*args)
        finally:
            self.runner.unterbrechbar = False


class _Runner:
    def __init__(self, lauf: str):
        self.lauf = lauf
        self.dynamisch = replay.dynamisch_ordner(lauf)
        self.zustand = replay.zustand_ordner(lauf)
        self.start = time.monotonic()
        self.gesamt_ende = self.start + _nur_verkuerzt(GESAMT_VARIABLE, GESAMT_FRIST)
        self.herzschlag_frist = _nur_verkuerzt(HERZSCHLAG_VARIABLE, HERZSCHLAG_FRIST)
        self.versuch_frist = _nur_verkuerzt(VERSUCH_VARIABLE, VERSUCH_FRIST)
        self.signal_erhalten = False
        self.unterbrechbar = False
        self.herzschlag_mtime = self._mtime()
        self.herzschlag_wechsel = self.start
        self.ergebnisse: list[dict] = []
        self.statistik: list[dict] = []
        self.tokens_replay = 0
        self.gesendet = 0                                       # gestartete Kindprozesse: die Nachricht geht gleich nach dem Start an die CLI
        self.aktuell: _Befund | None = None
        self.auftrag = ""
        self.eintraege: list[dict] = []
        self.claude = ""
        self.backend = None
        self.buch = None

    # -------------------------------------------------------------------------------- Signale, Herzschlag, Abbruch

    def _bei_signal(self, signum, frame) -> None:
        self.signal_erhalten = True
        if self.unterbrechbar:
            self.unterbrechbar = False
            raise _Unterbrechung()

    def _mtime(self) -> int | None:
        try:
            return os.stat(replay.herzschlag_pfad(self.dynamisch)).st_mtime_ns
        except OSError:
            return None

    def _abbrechen(self) -> str | None:
        """Grund, warum der Lauf jetzt enden muss (Signal, Herzschlag, Gesamtbudget), sonst `None`; vom Backend mindestens alle 0,25 s gefragt."""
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

    def gebucht(self, delta: int) -> None:
        """Token, die das Backend ins Buch gebucht hat: für `tokens_replay` und die Statistik des laufenden Befunds (auch wenn der Versuch später unterbrochen wird)."""
        self.tokens_replay += delta
        if self.aktuell is not None:
            self.aktuell.tokens += delta

    # -------------------------------------------------------------------------------- Status

    def _stand(self, zustand: str, kategorie: str | None = None, feld: str | None = None) -> dict:
        statistik = list(self.statistik)
        if self.aktuell is not None and self.aktuell.versucht:
            statistik.append(self.aktuell.statistik())
        return {"version": 1, "zustand": zustand, "kategorie": kategorie, "feld": feld, "ergebnisse": list(self.ergebnisse), "statistik": statistik,
                "tokens_replay": self.tokens_replay, "versuche_gesendet": self.gesendet}

    def _zwischenstand(self) -> None:
        replay.status_schreiben(self.dynamisch, self._stand("laeuft"))

    def _befund_schliessen(self, bf: _Befund, ohne: str | None = None) -> None:
        """Eintrag des Befunds anhängen (`ohne`: `ohne_ergebnis` mit diesem Grund, sonst das Ergebnis der Versuche) und seine Statistik."""
        if ohne is not None:
            eintrag = {"befund": bf.befund, "ohne_ergebnis": ohne}
        elif bf.format:
            eintrag = {"befund": bf.befund, "replay": {"nicht_replaybar": "format"}}
        elif bf.versuche:
            eintrag = {"befund": bf.befund, "replay": {"modell": replay.MODELL_ANZEIGE, "versuche": bf.versuche, "gefolgt": bf.gefolgt}}
        else:
            eintrag = {"befund": bf.befund, "ohne_ergebnis": "zeitgrenze" if bf.zeitgrenze else "fehler"}
        self.ergebnisse.append(eintrag)
        if bf.versucht:
            self.statistik.append(bf.statistik())
        self.aktuell = None

    def _aktuellen_befund_schliessen(self, grund: str, zwischen: bool) -> None:
        """Der Lauf endet: Der Befund, dessen Versuche begonnen haben, bekommt `ohne_ergebnis: <grund>`, zwischen zwei Versuchen behält er seine erhobenen Versuche."""
        bf = self.aktuell
        if bf is None or not bf.versucht:
            self.aktuell = None
            return
        self._befund_schliessen(bf, None if zwischen and bf.versuche else grund)

    # -------------------------------------------------------------------------------- Schleife

    def _vorbereiten(self) -> None:
        start = replay.start_lesen(self.dynamisch)
        self.auftrag = os.path.realpath(start["auftrag"])
        self.eintraege = replay_eingabe.auftrag_laden(start["auftrag"], self.lauf)
        claude = replay_backend.claude_finden(start["repo"], self.zustand)
        if claude is None:
            raise _Laufende("runner-abgebrochen", "fehler")
        self.claude = claude
        self.backend = replay_kind.ClaudeBackend(start["repo"], self.zustand)
        self.buch = _Buch(replay_budget.Budget(self.dynamisch, "replay"), self)

    def _schleife(self) -> None:
        for eintrag in self.eintraege:
            self._befund(eintrag)

    def _befund(self, eintrag: dict) -> None:
        befund, pruefpunkt = eintrag["befund"], eintrag["pruefpunkt"]
        if eintrag["daten"] is None:
            self.ergebnisse.append({"befund": befund, "ohne_ergebnis": "kein-mitschnitt"})
            return
        vorbereitet = replay_eingabe.vorbereiten(eintrag["daten"], pruefpunkt)
        if isinstance(vorbereitet, replay_eingabe.NichtReplaybar):
            self.ergebnisse.append({"befund": befund, "replay": {"nicht_replaybar": vorbereitet.grund}})
            return
        bf = self.aktuell = _Befund(befund)
        for n in range(1, replay.VERSUCHE_MAX + 1):
            self._vor_versuch(vorbereitet)
            beleg = os.path.join(os.path.dirname(self.auftrag), "replay", f"{befund}-v{n}")
            arbeit = os.path.join(self.dynamisch, f"versuch-{befund}-v{n}")
            bf.versucht += 1                                    # vor dem Aufruf: wird der Versuch unterbrochen, ist der Befund „laufend“
            beginn = time.monotonic()
            try:
                v = self.backend.versuch(vorbereitet, beleg, arbeit, self.claude, self.buch, self.versuch_frist, self._kind_gestartet, self._abbrechen)
            finally:
                bf.dauer_ms += int((time.monotonic() - beginn) * 1000)
            if self._bewerten(bf, v, vorbereitet, pruefpunkt):
                break
            self._zwischenstand()
        self._befund_schliessen(bf)
        self._zwischenstand()

    def _kind_gestartet(self, proc: object) -> None:
        """Kind gestartet (die Nachricht geht gleich an die CLI): Zähler und Status sofort festhalten, damit ein hart sterbender Runner nie `versuche_gesendet: 0` hinterlässt
        (Review R2-1). Ein Schreibfehler kippt den Versuch nicht; der Zwischenstand danach schreibt erneut."""
        self.gesendet += 1
        try:
            self._zwischenstand()
        except (OSError, ValueError):
            pass

    def _vor_versuch(self, vorbereitet: replay_eingabe.Replay) -> None:
        """Endet der Lauf, bevor der nächste Versuch beginnt (Abbruchgrund, Budget reicht nicht)? Dann `_Laufende` mit `zwischen`."""
        grund = self._abbrechen()
        if grund:
            raise _Laufende(*LAUF_ENDE[grund], zwischen=True)
        try:
            rest = self.buch.rest()
        except _Unterbrechung:                                  # das Signal kam im Budget-Buch: ein Abbruch zwischen Versuchen, die erhobenen Versuche bleiben
            raise _Laufende(*LAUF_ENDE[GRUND_RUNNER], zwischen=True) from None
        except (OSError, replay_budget.BudgetFehler):
            raise _Laufende("runner-abgebrochen", "fehler", zwischen=True) from None
        if rest <= 0 or replay_eingabe.schaetzung_tokens(vorbereitet) > rest:
            raise _Laufende("token-budget", "token-budget", zwischen=True)

    def _bewerten(self, bf: _Befund, v: replay_kind.Versuchsergebnis, vorbereitet: replay_eingabe.Replay, pruefpunkt: str) -> bool:
        """Den Versuch dem Befund anrechnen; True, wenn der Befund keine weiteren Versuche bekommt. `_Laufende`, wenn der Lauf endet."""
        if v.status in ("ergebnis", "ohne", "zeitgrenze"):
            folgte = replay_eingabe.gefolgt(vorbereitet, pruefpunkt, v.aufrufe, v.text)
            if v.status == "ergebnis" or folgte:                # nur ein Ergebnis oder ein qualifizierender Aufruf zählt, ein Fehler nie als „folgte nicht“
                bf.versuche += 1
                bf.gefolgt += int(folgte)
            elif v.status == "zeitgrenze":
                bf.zeitgrenze = True
            return False
        if v.status == "init-befund":
            bf.format = True
            return True
        if v.status == "init-global":
            raise _Laufende("init-pruefung", "init-pruefung", v.verletzung if v.verletzung in replay.INIT_FELDER else "subtype")
        raise _Laufende(*LAUF_ENDE.get(v.status, ("runner-abgebrochen", "fehler")))

    # -------------------------------------------------------------------------------- Ende

    def _abschliessen(self, kategorie: str | None, feld: str | None) -> bool:
        """Endstatus schreiben (zuerst `ergebnis.json`, damit es vorliegt, wenn `warten` den Endstatus sieht); False, wenn er sich nicht schreiben ließ."""
        status = self._stand("fertig" if kategorie is None else "abgebrochen", kategorie, feld)
        if self.auftrag:                                        # ohne Auftrag kein Ordner, in den es gehört
            try:
                replay.ergebnis_schreiben(self.auftrag, status)
            except (OSError, ValueError):
                print("replay_runner: ergebnis.json nicht schreibbar", file=sys.stderr)
        try:
            replay.status_schreiben(self.dynamisch, status)
        except (OSError, ValueError):
            try:                                                # ein Fehler beim Schreiben darf `warten` nicht ohne Endstatus lassen
                replay.status_schreiben(self.dynamisch, {**self._stand("abgebrochen", "runner-abgebrochen"), "ergebnisse": [], "statistik": [], "tokens_replay": 0})
            except (OSError, ValueError):
                return False
        return True

    def ausfuehren(self) -> int:
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, self._bei_signal)
        kategorie, feld = None, None
        try:
            self._vorbereiten()
            self._schleife()
        except _Laufende as e:
            kategorie, feld = e.kategorie, e.feld
            self._aktuellen_befund_schliessen(e.grund, e.zwischen)
        except (_Unterbrechung, Exception) as e:               # noqa: BLE001 - jede Ausnahme endet den Lauf mit Endstatus (nie ein Traceback mit Texten aus Dateien)
            kategorie = GRUND_RUNNER
            if not isinstance(e, _Unterbrechung):
                print(f"replay_runner: Lauf abgebrochen ({type(e).__name__})", file=sys.stderr)
            self._aktuellen_befund_schliessen("fehler", False)
        finally:
            self.unterbrechbar = False
        geschrieben = self._abschliessen(kategorie, feld)
        return 0 if geschrieben and kategorie != GRUND_RUNNER else 1


def laufen(lauf: str) -> int:
    """Einstieg des Runners (Moduldoku): alle Befunde des Auftrags abarbeiten, Endstatus schreiben; Exit-Code 0 bei `fertig` und bei einem gemeldeten Abbruch, 1 bei
    `runner-abgebrochen` oder wenn sich der Endstatus nicht schreiben ließ."""
    if os.environ.get("SECURITY_AUDIT_REPLAY_TEST_ABSTURZ") == "1":
        os._exit(1)
    return _Runner(lauf).ausfuehren()
