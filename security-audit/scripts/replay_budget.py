#!/usr/bin/env python3
"""Budget-Buch für die Token-Zählung des Skills security-audit (nur Standardbibliothek; Bibliotheksmodul, kein Aufruf von Hand).

Ein Buch je Lauf im Ordner `<zustand>/dynamisch/`: `tokens.json` (`{"replay": n, "agent": m}`) zählt die verbrauchten Token (Eingabe,
Ausgabe, Cache-Schreiben; ohne Cache-Lesen), getrennt nach Teil: `replay` bucht der Replay-Runner, `agent` der Pentest-Agent (TF2). Mehrere Prozesse
schreiben dasselbe Buch; jeder Zugriff (Buchen wie Lesen) läuft deshalb unter einer exklusiven Sperre (`fcntl.flock` auf `tokens.lock`,
einer eigenen Datei, die nie ersetzt wird: die Sperre bliebe an einer ersetzten `tokens.json` am alten Inode hängen). Wer die Sperre
nicht bekommt, wartet (nicht blockierend in Schritten von 5 ms, damit ein Signal-Handler sofort unterbricht); jeder Halter hält sie nur
für ein Lesen und Ersetzen. Nach `SPERR_FRIST` (30 s) gibt der Wartende auf: `BudgetFehler`, das Buch bleibt unverändert (ein Halter, der
sie nie freigibt, etwa ein angehaltener Prozess, ließe den Runner sonst ohne Frist im Buchen hängen). `tokens.json` wird atomar ersetzt (Temp-Datei im selben Ordner,
`fsync`, `os.replace`, 0600): Ein Leser sieht nie eine halbe Datei. Fehlt `tokens.json`, steht jeder Teil auf 0.

- `Budget(ordner, teil, reserve=0)`: `teil` ist `replay` oder `agent`. Der Ordner wird bei Bedarf angelegt (eine Ebene, 0700; der Elternordner muss
  existieren). Die Grenzen werden einmal beim Anlegen gelesen: gesamt 2 000 000 (`SECURITY_AUDIT_TOKEN_BUDGET`), `replay` 500 000
  (`SECURITY_AUDIT_REPLAY_TOKEN_BUDGET`), `agent` 1 500 000 (`SECURITY_AUDIT_AGENT_TOKEN_BUDGET`; ohne eigene Teilgrenze verbrauchte der Agent die
  Reserve des Replays). Eine Umgebungsvariable darf die Grenze nur verkürzen: ungültig, 0, negativ oder größer als der Standard ergibt den Standard.
  Die Teilgrenzen summieren sich auf die Gesamtgrenze; der Rest eines Teils ist nie größer als der Gesamtrest.
  `reserve` (TF3, ganze Zahl >= 0, sonst `BudgetFehler`): Token, die dieser Zugang nicht verbrauchen darf, weil sie einem anderen Zugang desselben Teils bleiben (der Docker-Agent mit
  `ziel=` lässt 500 000 für den Staging-Agenten, den `reserve_agent` der `start.json` des Runners vorgibt); sie kürzt `rest()` und damit auch die Rückgabe von `buchen()`. Das Buch kennt die
  Reserve nicht (kein Eintrag in `tokens.json`): Der Zugang ohne Reserve sieht den ganzen Rest.
- `buchen(delta)`: addiert `delta` (int >= 0) zum eigenen Teil und schreibt das Buch. Es bucht immer, auch über die Grenze hinaus (der Verbrauch
  ist schon geschehen). Rückgabe: `False`, sobald die Teilgrenze oder die Gesamtgrenze (abzüglich `reserve`) erreicht ist (`rest() == 0`), sonst `True`.
- `rest()`: Token, die dem eigenen Teil noch bleiben, `min(Teilgrenze - Teil, Gesamtgrenze - Summe) - reserve`, nie negativ.
- `stand()`: `{"replay": n, "agent": m}`.

Fehler: `BudgetFehler` bei unbrauchbarem Buch (kein JSON-Objekt, Wert kein int >= 0, größer als 4 KiB, kein reguläres File), bei einer
Sperre, die länger als `SPERR_FRIST` gehalten wird, und bei ungültigem Aufruf (unbekannter Teil, `delta` kein int oder negativ; ein Buch wird in beiden Fällen nicht verändert, nie als 0 gelesen und
überschrieben). Dateifehler (Platte, Rechte) bleiben `OSError`. Die Meldungen nennen nie Dateiinhalte.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import stat
import tempfile
import time

TOKENS_DATEI = "tokens.json"
SPERR_DATEI = "tokens.lock"
DATEI_MAX = 4096                        # größere Bücher gelten als unbrauchbar
SPERR_FRIST = 30.0                      # Sekunden, die ein Zugriff auf die Sperre wartet (monotone Uhr)
SPERR_ABSTAND = 0.005                   # Sekunden zwischen zwei Versuchen, die Sperre zu nehmen
TEILE = ("replay", "agent")
GESAMT_STANDARD = 2_000_000
REPLAY_STANDARD = 500_000
AGENT_STANDARD = 1_500_000
GESAMT_VARIABLE = "SECURITY_AUDIT_TOKEN_BUDGET"
REPLAY_VARIABLE = "SECURITY_AUDIT_REPLAY_TOKEN_BUDGET"
AGENT_VARIABLE = "SECURITY_AUDIT_AGENT_TOKEN_BUDGET"


class BudgetFehler(Exception):
    """Unbrauchbares Buch oder ungültiger Aufruf; die Meldung nennt nie Dateiinhalte."""


def _nur_verkuerzt(umgebungsvariable: str, standard: int) -> int:
    """`standard`, über die Umgebungsvariable nur verkürzbar (nie verlängerbar; ungültig, 0 und negativ gelten nicht)."""
    try:
        wert = int(os.environ.get(umgebungsvariable, ""))
    except ValueError:
        return standard
    return wert if 0 < wert < standard else standard


class Budget:
    """Zugang eines Teils (`replay` oder `agent`) zum Buch im Ordner `ordner`; hält keinen Zustand außer den Grenzen und der Reserve (jeder Aufruf liest neu)."""

    def __init__(self, ordner: str, teil: str, reserve: int = 0):
        if teil not in TEILE:
            raise BudgetFehler("unbekannter Teil")
        if type(reserve) is not int or reserve < 0:
            raise BudgetFehler("reserve muss eine ganze Zahl >= 0 sein")
        self.ordner = ordner
        self.teil = teil
        self.reserve = reserve
        self.gesamt_grenze = _nur_verkuerzt(GESAMT_VARIABLE, GESAMT_STANDARD)
        self.teil_grenze = (_nur_verkuerzt(REPLAY_VARIABLE, REPLAY_STANDARD) if teil == "replay"
                            else _nur_verkuerzt(AGENT_VARIABLE, AGENT_STANDARD))

    def buchen(self, delta: int) -> bool:
        """`delta` Token auf den eigenen Teil buchen; False, sobald Teil- oder Gesamtgrenze erreicht ist (gebucht wird immer)."""
        if type(delta) is not int or delta < 0:
            raise BudgetFehler("delta muss eine ganze Zahl >= 0 sein")
        with self._gesperrt():
            stand = self._lesen()
            stand[self.teil] += delta
            if delta:
                self._schreiben(stand)
            return self._rest(stand) > 0

    def rest(self) -> int:
        """Token, die dem eigenen Teil noch bleiben (0: Grenze erreicht)."""
        with self._gesperrt():
            return self._rest(self._lesen())

    def stand(self) -> dict:
        """`{"replay": n, "agent": m}`."""
        with self._gesperrt():
            return self._lesen()

    def _rest(self, stand: dict) -> int:
        return max(0, min(self.teil_grenze - stand[self.teil], self.gesamt_grenze - sum(stand.values())) - self.reserve)

    @contextlib.contextmanager
    def _gesperrt(self):
        """Exklusive Sperre auf `tokens.lock` (wartet höchstens `SPERR_FRIST`, sonst `BudgetFehler`); der Deskriptor wird je Zugriff neu geöffnet, damit
        sich auch zwei Threads eines Prozesses ausschließen (flock hängt am offenen Deskriptor)."""
        try:
            os.mkdir(self.ordner, 0o700)
        except FileExistsError:
            pass
        fd = os.open(os.path.join(self.ordner, SPERR_DATEI), os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            ende = time.monotonic() + SPERR_FRIST
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= ende:
                        raise BudgetFehler("tokens.lock blieb länger als 30 s gesperrt") from None
                    time.sleep(SPERR_ABSTAND)
            yield
        finally:
            os.close(fd)

    def _lesen(self) -> dict:
        """Das Buch (unter der Sperre) lesen; fehlt `tokens.json`, steht jeder Teil auf 0, ein fehlender Teil gilt als 0."""
        try:
            fd = os.open(os.path.join(self.ordner, TOKENS_DATEI), os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0))   # O_NONBLOCK: ein FIFO hängt das Öffnen nicht
        except FileNotFoundError:
            return dict.fromkeys(TEILE, 0)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise BudgetFehler("tokens.json ist keine reguläre Datei")
            roh = os.read(fd, DATEI_MAX + 1)
        finally:
            os.close(fd)
        if len(roh) > DATEI_MAX:
            raise BudgetFehler("tokens.json ist zu groß")
        try:
            daten = json.loads(roh.decode("utf-8"))
        except (ValueError, RecursionError):
            raise BudgetFehler("tokens.json ist kein JSON") from None
        if not isinstance(daten, dict):
            raise BudgetFehler("tokens.json ist kein Objekt")
        stand = {}
        for teil in TEILE:
            wert = daten.get(teil, 0)
            if type(wert) is not int or wert < 0:
                raise BudgetFehler(f"tokens.json: {teil} ist keine ganze Zahl >= 0")
            stand[teil] = wert
        return stand

    def _schreiben(self, stand: dict) -> None:
        """Das Buch atomar ersetzen (Temp-Datei im selben Ordner, `fsync`, `os.replace`, 0600)."""
        fd, tmp = tempfile.mkstemp(dir=self.ordner, prefix=".tmp-tokens-", suffix=".json")      # mkstemp: 0600
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump({teil: stand[teil] for teil in TEILE}, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, os.path.join(self.ordner, TOKENS_DATEI))
        except BaseException:
            if os.path.lexists(tmp):
                os.unlink(tmp)
            raise
