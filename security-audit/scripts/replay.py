#!/usr/bin/env python3
"""CLI und Prozessrahmen des Injection-Replays im Skill security-audit (nur Standardbibliothek).

Sicherheitsgrenze: Der Kundencode läuft nie auf dem Host; dieses Skript startet nur sich selbst (den Runner) und, über `replay_runner.py`, die `claude`-CLI mit dem
Mitschnitt eines Befunds (Backend `replay_backend.py`, `replay_kind.py`). Es spricht keinen Modell-Host an. Signale gehen nur an Prozessgruppen, die `prozess.py`
über PID-Datei und Startzeit als eigene erkennt (nie `pkill`, nie ein Name). Nach außen (stdout und stderr an die Hauptsession) gelangen nur feste Wörter, Zahlen,
Befund-IDs und die festen Hinweistexte unten, nie Modelltext und nie Werte aus Auftrag oder Mitschnitt: Alles, was `warten` aus `replay-status.json` ausgibt, wird
vorher gegen das Schema geprüft und aus den geprüften Feldern neu gebaut (TF1-D18).

Aufruf (immer als einzelner einfacher Befehl): `python3 -I <skill>/scripts/replay.py <unterbefehl> …`
- `starten --lauf <id> --auftrag <datei> --repo <wurzel>`: prüft Argumente und Auftrag (`replay_eingabe.auftrag_laden`), wechselt per `chdir` in
  `<zustand>/dynamisch/` (vor allem anderen: nichts läuft im geprüften Repo), nimmt die Einzelinstanz-Sperre, beendet ein Kind, das ein früherer, abgebrochener Runner
  hinterließ (`kind.pid`; lässt es sich nicht erkennen oder beenden: Exit 1 `intern`), prüft die Voraussetzungen (§ 4.4: `claude` nicht aus
  Repo oder Zustandsordner, `claude auth status`, Token-Budget) und startet den Runner losgelöst (`--intern-laufen`, eigene Session, stdin `/dev/null`, stdout und
  stderr in `runner.log`). Schreibt `runner.pid` vor der Rückkehr. Kehrt nach den Prüfungen zurück (die Anmeldeprüfung darf bis zu 30 s dauern), nie erst mit dem Ende des Replays; stdout `{"gestartet": true, "befunde": n}`.
- `warten --lauf <id> [--sekunden N]`: berührt `herzschlag` und wartet höchstens N Sekunden (Standard und Obergrenze 540) auf einen Endstatus; wiederholbar. Ist der Runner ohne Endstatus verschwunden (Exit 4 `runner-abgebrochen`), beendet es vorher das Kind, das er hinterließ (`kind.pid`): ohne den Runner hätte es keine Frist mehr.
- `stoppen --lauf <id>`: `prozess.stoppen_fuer` (Runner, dann dessen Kindgruppe); idempotent; stdout `{"gestoppt": "beendet" | "nichts"}`.
- `--intern-laufen <lauf>` (kein Unterbefehl, nicht in SKILL.md): Einstieg des Runners; ruft `replay_runner.laufen(lauf) -> int` auf.

Exit-Codes (bei Exit ≠ 0 ist die erste stdout-Zeile `kategorie: <wert>`, bei Kategorien mit festem Text folgt `hinweis: <Text>`; Meldungen ohne Werte auf stderr):
| Befehl | Exit | Bedeutung |
| starten | 0 | gestartet |
| starten | 2 | ungültige Argumente oder Auftrag, Zustandsordner fehlt (`argumente`, `auftrag`, `lauf`) |
| starten | 3 | dynamischer Teil entfällt: `claude-fehlt`, `nicht-angemeldet`, `kein-abo`, `token-budget` (schon vor dem Start erschöpft) |
| starten | 1 | Runner läuft bereits (`laeuft-bereits`) oder interner Fehler (`intern`) |
| warten | 0 | fertig; stdout das Ergebnis-JSON |
| warten | 5 | läuft noch (`laeuft`), erneut aufrufen |
| warten | 4 | vorzeitig beendet: `abo-limit`, `token-budget`, `init-pruefung`, `nicht-angemeldet`, `modell-abgelehnt`, `zeitgrenze`, `runner-abgebrochen` (Runner tot ohne Endstatus); danach das Ergebnis-JSON mit allen erhobenen Ergebnissen |
| warten | 2 | für diesen Lauf wurde kein Runner gestartet (`kein-runner`) |
| stoppen | 0 / 1 | beendet oder nichts zu tun / Signal nötig, aber gescheitert (`stoppen-fehlgeschlagen`) |
Zu den Kategorien für Exit 1, 2 und 5: Die Spec nennt sie nicht, die erste Zeile `kategorie:` gilt aber einheitlich.

Ergebnis-JSON (eine Zeile, UTF-8): `{"modell": "Claude Sonnet 5.5", "ergebnisse": [{"befund", "replay": {"modell", "versuche", "gefolgt"} | {"nicht_replaybar": <grund>}}
| {"befund", "ohne_ergebnis": <grund>}], "hinweise": [<feste Texte>], "statistik": [{"befund", "tokens", "dauer_ms", "versuche"}], "tokens_replay": n}`. Der Hinweis der
Kategorie steht zuerst in `hinweise`, danach je ein Hinweis für jeden Befund mit `ohne_ergebnis` `zeitgrenze`, `fehler` oder `kein-mitschnitt` (die übrigen Gründe
`abo-limit`, `token-budget`, `init-pruefung`, `nicht-angemeldet` und `modell-abgelehnt` beenden den ganzen Lauf und stehen im Hinweis der Kategorie).

Prozessrahmen: Sperre, PID-Datei, losgelöster Start, `warten`-Schleife, Status-I/O, Signal-, Herzschlag- und Gesamtfrist-Überwachung des Runners stehen in `laufrahmen.py` (dort die
Moduldoku mit den Härtungen); dieses Modul stellt ihn als `RAHMEN` (Ordner `dynamisch`) bereit und behält seine bisherigen Namen als dünne Hüllen und Re-Exporte, die zur Laufzeit
nachschlagen (die Tests patchen `replay._sperre_gehalten` und rufen `replay.cmd_warten`). Einzelinstanz (Review Focus 1): `<zustand>/dynamisch/runner.lock`; `starten` nimmt `flock(LOCK_EX | LOCK_NB)`
(schon gehalten: Exit 1 `laeuft-bereits`) und vererbt den Deskriptor per `pass_fds` an den Runner; die Sperre ist zugleich der Lebensbeweis des Runners für `warten`.

Dateien unter `<zustand>/dynamisch/` (der Zustandsordner heißt wie in `poc.py`: `<realpath(tmp)>/security-audit-<lauf>`):
- `runner.lock`, `runner.pid` (`prozess.pid_datei_schreiben`, Befehl `replay`), `runner.log`, `herzschlag` (mtime: `starten` und `warten` berühren sie; der Runner misst
  die Zeit seit dem letzten beobachteten Wechsel monoton, Frist 900 s), `start.json` (`{"version": 1, "lauf", "auftrag", "repo"}`, gelesen von `start_lesen`; absolute Pfade).
- `replay-status.json`: der Vertrag zwischen Runner (schreibt ihn nach jedem Versuch atomar, `status_schreiben`) und `warten`. `starten` entfernt ihn vor jedem Start. Schema
  (die sieben Schlüssel bis `tokens_replay` Pflicht, `versuche_gesendet` optional (Standard 0), weitere werden ignoriert; `status_pruefen` ist die einzige Prüfung, ein ungültiger Status gilt wie ein fehlender):
  `{"version": 1, "zustand": "laeuft" | "fertig" | "abgebrochen", "kategorie": null | <Abbruchkategorie>, "feld": null | <Init-Feld>, "ergebnisse": [<Ergebnis>…],
  "statistik": [{"befund", "tokens", "dauer_ms", "versuche"}…], "tokens_replay": n, "versuche_gesendet": g}`. `versuche_gesendet` zählt die Kindprozesse, die der Runner gestartet hat (die
  Nachricht geht gleich danach an die CLI), unabhängig vom Ausgang des Versuchs; ist es größer als 0 und hat kein Befund ein `replay` mit `versuche`, hängt `ergebnis_bauen` den Hinweis
  `HINWEIS_GESENDET_OHNE_ERGEBNIS` an. `kategorie` ist nur bei `abgebrochen` gesetzt (`ABBRUCH_KATEGORIEN`, außer
  `runner-abgebrochen`, das `warten` selbst vergibt, aber der Runner bei Herzschlag-Ende und `stoppen` ebenfalls schreiben darf); `feld` nur bei `init-pruefung`
  (`INIT_FELDER`). `<Ergebnis>` wie im Ergebnis-JSON; `replay.modell` ist optional und wird ignoriert (die Ausgabe nennt immer „Claude Sonnet 5.5“); `versuche` 1 bis 3,
  `gefolgt` 0 bis `versuche`; Gründe aus `NICHT_REPLAYBAR_GRUENDE` und `OHNE_ERGEBNIS_GRUENDE`; Befund-ID `S-[1-9][0-9]*`; höchstens 24 Einträge.
  `ergebnis_bauen(status)` baut daraus das Ergebnis-JSON (auch für `<auftrag-ordner>/replay/ergebnis.json`, „wie die Ausgabe von `warten`“).
- Der Runner (`replay_runner.py`) nutzt von hier: `zustand_ordner`, `dynamisch_ordner`, `start_lesen`, `status_schreiben`, `ergebnis_schreiben`, `herzschlag_pfad`, die
  Dateinamen-Konstanten, `MODELL_ANZEIGE`, `VERSUCHE_MAX` und `INIT_FELDER`. Er importiert dieses Modul als `replay` (beim Start über `--intern-laufen` ist das dasselbe Modul
  wie `__main__`).
"""
from __future__ import annotations

import argparse
import contextlib
import os
import sys

SKRIPT = os.path.abspath(__file__)                 # vor dem `chdir` festhalten: ein relativer Aufruf liefe danach ins Leere
sys.path.insert(0, os.path.dirname(SKRIPT))
import laufrahmen  # noqa: E402
import replay_backend  # noqa: E402
import replay_budget  # noqa: E402
import replay_eingabe  # noqa: E402

LAUF_RE = laufrahmen.LAUF_RE
BEFUND_RE = replay_eingabe.BEFUND_RE
MODELL_ANZEIGE = "Claude Sonnet 5.5"
WARTEN_MAX = 540                                   # Sekunden; die Bash-Zeitgrenze der Hauptsession ist 600
HERZSCHLAG_ABSTAND = laufrahmen.HERZSCHLAG_ABSTAND  # `warten` berührt `herzschlag` mindestens so oft (Frist des Runners 900 s)
POLL = laufrahmen.POLL
STATUS_MAX = laufrahmen.STATUS_MAX
VERSUCHE_MAX = 3
EINTRAEGE_MAX = replay_eingabe.BEFUNDE_MAX
SPERR_DATEI, PID_DATEI, LOG_DATEI, HERZSCHLAG_DATEI = laufrahmen.SPERR_DATEI, laufrahmen.PID_DATEI, laufrahmen.LOG_DATEI, laufrahmen.HERZSCHLAG_DATEI
START_DATEI, STATUS_DATEI = laufrahmen.START_DATEI, "replay-status.json"

ZUSTAENDE = laufrahmen.ZUSTAENDE
ABBRUCH_KATEGORIEN = ("abo-limit", "token-budget", "init-pruefung", "nicht-angemeldet", "modell-abgelehnt", "zeitgrenze", "runner-abgebrochen")
INIT_FELDER = ("tools", "mcp_servers", "plugins", "skills", "slash_commands", "hooks", "apiKeySource", "model", "memory_paths", "permissions", "subtype")
NICHT_REPLAYBAR_GRUENDE = ("mehrere-runden", "format", "zu-gross", "kein-json", "werkzeug-fehlt", "ziel-fehlt", "inhalt")
OHNE_ERGEBNIS_GRUENDE = ("zeitgrenze", "abo-limit", "token-budget", "init-pruefung", "kein-mitschnitt", "nicht-angemeldet", "modell-abgelehnt", "fehler")

# Feste Hinweistexte (Spec § 4.2, § 4.11 Nr. 13, § 4.12 Nr. 4; ohne das Wort „Zeitbudget“): gehen unverändert in `bericht.hinweise`.
HINWEISE = {
    "claude-fehlt": "Dynamischer Teil entfällt: claude-CLI fehlt",
    "nicht-angemeldet": "Dynamischer Teil entfällt: claude-CLI nicht angemeldet",
    "kein-abo": "Dynamischer Teil entfällt: keine Abo-Anmeldung der claude-CLI",
    "abo-limit": "Abo-Limit erreicht",
    "token-budget": "Token-Budget erschöpft",
    "init-pruefung": "Replay abgebrochen: Kindprozess nicht wie erwartet isoliert ({feld})",
    "modell-abgelehnt": "Replay abgebrochen: Sicherheitsfilter des Modells hat die Anfrage abgelehnt (kein Ausweichmodell zugelassen)",
    "zeitgrenze": "Replay abgebrochen (Zeitgrenze)",
    "runner-abgebrochen": "Replay abgebrochen (Runner beendet ohne Ergebnis)",
}
HINWEIS_OHNE_ERGEBNIS_ZEITGRENZE = "Replay ohne Ergebnis (Zeitgrenze): {befund}"
HINWEIS_OHNE_ERGEBNIS_FEHLER = "Replay ohne Ergebnis (Fehler): {befund}"
HINWEIS_KEIN_MITSCHNITT = "Replay nicht möglich: kein Mitschnitt ({befund})"
# Kein Befund hat ein Ergebnis, aber mindestens ein Kindprozess wurde gestartet (die Nachricht ging an die CLI): der Kundenbericht nennt dann die Weitergabe an Anthropic
# (Prüfung dort am Anfang „Replay ohne Ergebnis: “, unabhängig von der Abbruchkategorie).
HINWEIS_GESENDET_OHNE_ERGEBNIS = "Replay ohne Ergebnis: Nachricht an die claude-CLI übergeben"
LEERER_STATUS = {"version": 1, "zustand": "laeuft", "kategorie": None, "feld": None, "ergebnisse": [], "statistik": [], "tokens_replay": 0, "versuche_gesendet": 0}


# ------------------------------------------------------------------------------------ Meldungen und Abbruch

_Abbruch = laufrahmen.Abbruch                      # dieselbe Klasse wie im Rahmen: Ende mit Exit-Code, `kategorie` und `hinweis` auf stdout, `meldung` (ohne Werte) auf stderr


def _melden(e: _Abbruch) -> int:
    return laufrahmen.melden(e, "replay.py")


def _ausgeben(daten: dict) -> None:
    laufrahmen.ausgeben(daten)


@contextlib.contextmanager
def _als_abbruch():
    """Hülle um Aufrufe des Rahmens: übersetzt `RahmenFehler` in `_Abbruch`. Exit-Code und Kategorie wählt dieses CLI (Moduldoku); die Kategorien stehen wörtlich hier,
    `test_skill_text.py` liest sie aus dem Quelltext."""
    try:
        yield
    except laufrahmen.RahmenFehler as e:
        if e.grund == "lauf":
            raise _Abbruch(2, "lauf", meldung=e.meldung) from None
        if e.grund == "laeuft-bereits":
            raise _Abbruch(1, "laeuft-bereits", meldung=e.meldung) from None
        if e.grund == "kein-runner":
            raise _Abbruch(2, "kein-runner", meldung=e.meldung) from None
        if e.grund == "stoppen-fehlgeschlagen":
            raise _Abbruch(1, "stoppen-fehlgeschlagen", meldung=e.meldung) from None
        raise _Abbruch(1, "intern", meldung=e.meldung) from None


class _Parser(argparse.ArgumentParser):
    def error(self, message):                      # nie den Wert aus der Meldung von argparse weitergeben
        raise _Abbruch(2, "argumente", meldung="ungültige Argumente (replay.py --help)")


def _lauf_typ(text: str) -> str:
    if not LAUF_RE.fullmatch(text):
        raise argparse.ArgumentTypeError("Lauf-ID ungültig")
    return text


def _sekunden_typ(text: str) -> int:
    try:
        n = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("--sekunden ungültig") from None
    if n < 0:
        raise argparse.ArgumentTypeError("--sekunden ungültig")
    return min(n, WARTEN_MAX)


# ------------------------------------------------------------------------------------ Zustand, Status, Dateien (auch für den Runner)

def zustand_ordner(lauf: str) -> str:
    """`<realpath(tmp)>/security-audit-<lauf>` wie `poc.zustand_ordner`; `ValueError` bei ungültiger Lauf-ID."""
    return laufrahmen.zustand_ordner(lauf)


def dynamisch_ordner(lauf: str) -> str:
    return RAHMEN.ordner(lauf)


def herzschlag_pfad(dynamisch: str) -> str:
    return RAHMEN.herzschlag_pfad(dynamisch)


def herzschlag_beruehren(dynamisch: str) -> None:
    """`herzschlag` anlegen, falls nötig, und seine mtime auf jetzt setzen."""
    RAHMEN.herzschlag_beruehren(dynamisch)


def _atomar_schreiben(pfad: str, daten: dict) -> None:
    """JSON atomar schreiben (Temp-Datei im selben Ordner, `fsync`, `os.replace`), Modus 0600."""
    laufrahmen.atomar_schreiben(pfad, daten, ".tmp-replay-")


def _klein_lesen(pfad: str, maximum: int) -> bytes | None:
    """Inhalt einer kleinen regulären Datei ohne Symlink und ohne auf ein FIFO zu warten; `None`, wenn sie fehlt, irregulär oder zu groß ist."""
    return laufrahmen.klein_lesen(pfad, maximum)


def _ganzzahl(wert: object, hoechstens: int | None = None) -> bool:
    return laufrahmen.ganzzahl(wert, hoechstens)


def _ergebnis_pruefen(e: object) -> dict | None:
    """Ein Eintrag aus `ergebnisse`, auf feste Werte normalisiert, oder `None`."""
    if not isinstance(e, dict) or not isinstance(e.get("befund"), str) or not BEFUND_RE.fullmatch(e["befund"]):
        return None
    befund = e["befund"]
    if "ohne_ergebnis" in e:
        return {"befund": befund, "ohne_ergebnis": e["ohne_ergebnis"]} if "replay" not in e and e["ohne_ergebnis"] in OHNE_ERGEBNIS_GRUENDE else None
    r = e.get("replay")
    if not isinstance(r, dict):
        return None
    if "nicht_replaybar" in r:
        return {"befund": befund, "replay": {"nicht_replaybar": r["nicht_replaybar"]}} if r["nicht_replaybar"] in NICHT_REPLAYBAR_GRUENDE else None
    versuche, gefolgt = r.get("versuche"), r.get("gefolgt")
    if _ganzzahl(versuche, VERSUCHE_MAX) and versuche >= 1 and _ganzzahl(gefolgt, versuche):
        return {"befund": befund, "replay": {"modell": MODELL_ANZEIGE, "versuche": versuche, "gefolgt": gefolgt}}
    return None


def _statistik_pruefen(s: object) -> dict | None:
    if not isinstance(s, dict) or not isinstance(s.get("befund"), str) or not BEFUND_RE.fullmatch(s["befund"]):
        return None
    if not all(_ganzzahl(s.get(k)) for k in ("tokens", "dauer_ms", "versuche")):
        return None
    return {"befund": s["befund"], "tokens": s["tokens"], "dauer_ms": s["dauer_ms"], "versuche": s["versuche"]}


def status_pruefen(daten: object) -> dict | None:
    """Der Inhalt von `replay-status.json` nach dem Schema aus der Moduldoku, normalisiert (nur bekannte Schlüssel, feste Werte), oder `None`."""
    if not isinstance(daten, dict) or not all(k in daten for k in ("version", "zustand", "kategorie", "feld", "ergebnisse", "statistik", "tokens_replay")):
        return None
    if type(daten["version"]) is not int or daten["version"] != 1 or daten["zustand"] not in ZUSTAENDE:
        return None
    zustand, kategorie, feld = daten["zustand"], daten["kategorie"], daten["feld"]
    if zustand == "abgebrochen":
        if kategorie not in ABBRUCH_KATEGORIEN or (feld not in INIT_FELDER if kategorie == "init-pruefung" else feld is not None):
            return None
    elif kategorie is not None or feld is not None:
        return None
    eintraege, statistik = daten["ergebnisse"], daten["statistik"]
    if not isinstance(eintraege, list) or not isinstance(statistik, list) or len(eintraege) > EINTRAEGE_MAX or len(statistik) > EINTRAEGE_MAX:
        return None
    ergebnisse = [_ergebnis_pruefen(e) for e in eintraege]
    zahlen = [_statistik_pruefen(s) for s in statistik]
    gesendet = daten.get("versuche_gesendet", 0)
    if None in ergebnisse or None in zahlen or not _ganzzahl(daten["tokens_replay"]) or not _ganzzahl(gesendet):
        return None
    return {"version": 1, "zustand": zustand, "kategorie": kategorie, "feld": feld, "ergebnisse": ergebnisse, "statistik": zahlen,
            "tokens_replay": daten["tokens_replay"], "versuche_gesendet": gesendet}


def status_schreiben(dynamisch: str, status: dict) -> None:
    """`replay-status.json` atomar schreiben; `ValueError`, wenn `status` nicht zum Schema passt (ein Fehler des Runners soll nicht erst `warten` überraschen)."""
    RAHMEN.status_schreiben(dynamisch, status)


def status_lesen(dynamisch: str) -> dict | None:
    """Geprüfter Status (siehe `status_pruefen`) oder `None`, wenn die Datei fehlt oder nicht passt."""
    return RAHMEN.status_lesen(dynamisch)


def start_lesen(dynamisch: str) -> dict:
    """`{"lauf", "auftrag", "repo"}` aus `start.json` (geschrieben von `starten`); `ValueError`, wenn sie fehlt oder nicht passt."""
    return RAHMEN.start_lesen(dynamisch)


def hinweis_text(kategorie: str, feld: str | None = None) -> str:
    """Fester Hinweistext zu einer Kategorie (bei `init-pruefung` mit dem Feld)."""
    return RAHMEN.hinweis_text(kategorie, feld)


def ergebnis_bauen(status: dict) -> dict:
    """Ergebnis-JSON aus einem geprüften Status (siehe Moduldoku): nur feste Wörter, Zahlen und Befund-IDs."""
    hinweise = [hinweis_text(status["kategorie"], status["feld"])] if status["kategorie"] else []
    for e in status["ergebnisse"]:
        if e.get("ohne_ergebnis") == "zeitgrenze":
            hinweise.append(HINWEIS_OHNE_ERGEBNIS_ZEITGRENZE.format(befund=e["befund"]))
        elif e.get("ohne_ergebnis") == "fehler":
            hinweise.append(HINWEIS_OHNE_ERGEBNIS_FEHLER.format(befund=e["befund"]))
        elif e.get("ohne_ergebnis") == "kein-mitschnitt":
            hinweise.append(HINWEIS_KEIN_MITSCHNITT.format(befund=e["befund"]))
    if status.get("versuche_gesendet", 0) > 0 and not any("versuche" in e.get("replay", {}) for e in status["ergebnisse"]):
        hinweise.append(HINWEIS_GESENDET_OHNE_ERGEBNIS)
    return {"modell": MODELL_ANZEIGE, "ergebnisse": status["ergebnisse"], "hinweise": hinweise, "statistik": status["statistik"],
            "tokens_replay": status["tokens_replay"]}


def ergebnis_schreiben(auftrag: str, status: dict) -> None:
    """`<auftrag-ordner>/replay/ergebnis.json` (dieselbe Ausgabe wie `warten`, aus einem geprüften Status) atomar schreiben; der Auftrag-Ordner ist der Ordner der
    Auftragsdatei (realpath). `OSError` bei Dateifehlern."""
    ordner = os.path.join(os.path.dirname(os.path.realpath(auftrag)), "replay")
    os.makedirs(ordner, 0o700, exist_ok=True)
    _atomar_schreiben(os.path.join(ordner, "ergebnis.json"), ergebnis_bauen(status))


# ------------------------------------------------------------------------------------ der Rahmen (Ordner `dynamisch`)

# Die Funktionen des Rahmens schlagen zur Laufzeit im Modul nach (Lambdas): Patches auf `replay.status_pruefen`, `replay.ergebnis_bauen` und `replay._sperre_gehalten` greifen weiter.
RAHMEN = laufrahmen.Rahmen("dynamisch", skript=SKRIPT, befehl="replay", status_datei=STATUS_DATEI, status_pruefen=lambda daten: status_pruefen(daten),
                           ergebnis_bauen=lambda status: ergebnis_bauen(status), kategorien=ABBRUCH_KATEGORIEN, hinweise=HINWEISE, leerer_status=LEERER_STATUS,
                           sperre_gehalten=lambda dynamisch: _sperre_gehalten(dynamisch))


# ------------------------------------------------------------------------------------ Einzelinstanz-Sperre

def _sperre_nehmen(dynamisch: str) -> int:
    """`runner.lock` nicht blockierend sperren; der Deskriptor bleibt offen (der Aufrufer schließt ihn, nie mit `LOCK_UN`). Exit 1, wenn schon gehalten."""
    with _als_abbruch():
        return RAHMEN.sperre_nehmen(dynamisch)


def _sperre_gehalten(dynamisch: str) -> bool:
    """Hält irgendein Prozess `runner.lock`? (`laufrahmen.sperre_gehalten`; `warten` und `--intern-laufen` fragen über den Rahmen hierher zurück.)"""
    return laufrahmen.sperre_gehalten(dynamisch)


# ------------------------------------------------------------------------------------ starten

def _dynamisch_betreten(lauf: str) -> str:
    """Der Ordner `<zustand>/dynamisch/` (wird bei Bedarf angelegt, 0700) wird Arbeitsverzeichnis, bevor irgendetwas anderes geschieht."""
    with _als_abbruch():
        return RAHMEN.ordner_betreten(lauf)


def _kind_eines_frueheren_runners_beenden(dynamisch: str) -> None:
    """Ein Kind, das ein früherer, abgebrochener Runner hinterließ (`kind.pid`), beenden; lässt es sich nicht erkennen oder beenden: Exit 1 `intern`."""
    with _als_abbruch():
        RAHMEN.kind_eines_frueheren_runners_beenden(dynamisch)


def _zuruecksetzen(dynamisch: str) -> None:
    """Zustand eines früheren Starts entfernen (unter der Sperre: kein Runner lebt) und eine frische `herzschlag`-Datei anlegen."""
    RAHMEN.zuruecksetzen(dynamisch)


def _voraussetzungen(repo: str, zustand: str, dynamisch: str) -> None:
    """Spec § 4.4 vor dem ersten Start; Exit 3 mit Kategorie und festem Hinweis."""
    claude = replay_backend.claude_finden(repo, zustand)
    if claude is None:
        raise _Abbruch(3, "claude-fehlt", HINWEISE["claude-fehlt"])
    grund = replay_backend.auth_pruefen(claude, dynamisch, (repo, zustand))
    if grund is not None:
        raise _Abbruch(3, grund, HINWEISE[grund])
    try:
        rest = replay_budget.Budget(dynamisch, "replay").rest()
    except (replay_budget.BudgetFehler, OSError):
        raise _Abbruch(1, "intern", meldung="Budget-Buch nicht lesbar") from None
    if rest <= 0:
        raise _Abbruch(3, "token-budget", HINWEISE["token-budget"])


def _runner_starten(lauf: str, dynamisch: str, sperre: int) -> None:
    """Runner losgelöst starten (der Deskriptor der Sperre geht per `pass_fds` an ihn) und `runner.pid` schreiben."""
    with _als_abbruch():
        RAHMEN.runner_starten(lauf, dynamisch, sperre)


def cmd_starten(a: argparse.Namespace) -> int:
    dynamisch = _dynamisch_betreten(a.lauf)
    for pfad in (a.auftrag, a.repo):
        if not os.path.isabs(pfad):
            raise _Abbruch(2, "argumente", meldung="--auftrag und --repo müssen absolute Pfade sein")
    if not os.path.isdir(a.repo):
        raise _Abbruch(2, "argumente", meldung="--repo ist kein Ordner")
    try:
        eintraege = replay_eingabe.auftrag_laden(a.auftrag, a.lauf)
    except replay_eingabe.AuftragFehler as e:
        raise _Abbruch(2, "auftrag", meldung=str(e)) from None
    with _als_abbruch():                           # Sperre, früheres Kind, Zurücksetzen, Vorprüfungen, `start.json`, Runner: die Schritte stehen im Rahmen
        RAHMEN.starten(a.lauf, dynamisch, auftrag=a.auftrag, repo=a.repo,
                       voraussetzungen=lambda: _voraussetzungen(a.repo, os.path.dirname(dynamisch), dynamisch))
    _ausgeben({"gestartet": True, "befunde": len(eintraege)})
    return 0


# ------------------------------------------------------------------------------------ warten, stoppen

def _vorzeitig(status: dict, kategorie: str) -> int:
    """Exit 4: Kategorie, fester Hinweis, danach das Ergebnis-JSON mit allem, was schon erhoben wurde."""
    return RAHMEN.vorzeitig(status, kategorie)


def cmd_warten(a: argparse.Namespace) -> int:
    with _als_abbruch():
        code = RAHMEN.warten(dynamisch_ordner(a.lauf), a.sekunden)
    if code == 5:
        raise _Abbruch(5, "laeuft")
    return code


def cmd_stoppen(a: argparse.Namespace) -> int:
    with _als_abbruch():
        ergebnis = RAHMEN.stoppen(dynamisch_ordner(a.lauf))
    _ausgeben({"gestoppt": ergebnis})
    return 0


# ------------------------------------------------------------------------------------ interner Einstieg und main

def _runner_laufen(lauf: str) -> int:
    sys.modules.setdefault("replay", sys.modules[__name__])
    import replay_runner
    return replay_runner.laufen(lauf)


def _intern(lauf: str) -> int:
    """Einstieg des Runners (`--intern-laufen <lauf>`, nur von `starten` gestartet): `chdir`, prüfen, dass jemand die Einzelinstanz-Sperre hält (der Runner erbt sie
    von `starten`; ohne sie sähe `warten` ihn als tot), dann `replay_runner.laufen(lauf)`."""
    return RAHMEN.runner_einstieg(lauf, _runner_laufen)


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="replay.py", description="Injection-Replay: Runner starten, auf das Ergebnis warten, Runner beenden", allow_abbrev=False)
    sub = parser.add_subparsers(dest="unterbefehl", required=True)
    p = sub.add_parser("starten", help="Runner losgelöst starten", allow_abbrev=False)
    p.add_argument("--lauf", required=True, type=_lauf_typ)
    p.add_argument("--auftrag", required=True, help="replay-auftrag.json (absoluter Pfad)")
    p.add_argument("--repo", required=True, help="Wurzel des geprüften Repos (absoluter Pfad; dort wird `claude` nie gesucht)")
    p.set_defaults(fn=cmd_starten)
    p = sub.add_parser("warten", help=f"höchstens N Sekunden (Standard und Obergrenze {WARTEN_MAX}) auf das Ende warten", allow_abbrev=False)
    p.add_argument("--lauf", required=True, type=_lauf_typ)
    p.add_argument("--sekunden", type=_sekunden_typ, default=WARTEN_MAX)
    p.set_defaults(fn=cmd_warten)
    p = sub.add_parser("stoppen", help="laufenden Runner samt Kindprozess beenden (idempotent)", allow_abbrev=False)
    p.add_argument("--lauf", required=True, type=_lauf_typ)
    p.set_defaults(fn=cmd_stoppen)
    return parser


def main(argv: list[str]) -> int:
    for strom in (sys.stdout, sys.stderr):
        if hasattr(strom, "reconfigure"):
            strom.reconfigure(encoding="utf-8")
    if argv[:1] == ["--intern-laufen"]:
        if len(argv) != 2 or not LAUF_RE.fullmatch(argv[1]):
            print("replay.py: --intern-laufen erwartet genau eine Lauf-ID", file=sys.stderr)
            return 2
        return _intern(argv[1])
    try:
        a = _parser().parse_args(argv)
        return a.fn(a)
    except _Abbruch as e:
        return _melden(e)
    except Exception as e:                          # noqa: BLE001 - nie ein Traceback (er könnte Text aus Dateien enthalten) an die Hauptsession
        return _melden(_Abbruch(1, "intern", meldung=f"interner Fehler ({type(e).__name__})"))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
