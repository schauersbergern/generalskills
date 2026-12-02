#!/usr/bin/env python3
"""Erlaubtliste der Staging-Ziele des Skills security-audit (TF3; nur Standardbibliothek; Bibliotheksmodul, kein Aufruf von Hand).

Mit `dynamisch ziel=<host>` greift der Pentest-Agent nach dem Docker-Lauf zusätzlich einen Staging-Klon an. Die Liste `~/.claude/security-audit/ziele.json` ist die einzige Quelle dafür,
welche Hosts das sein dürfen: Das Modell wählt kein Ziel, und ein Host außerhalb der Liste wird nie angefragt. Der Skill legt die Datei nie an und ändert sie nie (reines Lesen); der
Pfad folgt `Path.home()` (also `HOME`), damit Tests ein Temp-`HOME` setzen. Nach außen (stdout, stderr, Berichte) gelangen nur feste Wörter: `ZieleFehler` nennt nie Host oder Zugangswerte,
höchstens die Nummer des Eintrags und den Namen des Feldes.

Format (Spec § 4.1, § 4.8 Nr. 9, § 4.9 Nr. 10): `{"version": 1, "ziele": [{"host", "schema", "port", "ablauf", "zugaenge"?, "schreibend"?, "repo"?}]}`, höchstens 20 Ziele, genau diese Schlüssel.
- `host`: nur Hostname, höchstens 253 Zeichen, Kleinbuchstaben, Ziffern, `-` und `.`; Labels 1 bis 63 Zeichen ohne `-` am Rand, mindestens zwei Labels (einstufige Namen wie `localhost`,
  `metadata`, `intranet` sind damit abgelehnt), kein Punkt am Ende. Das letzte Label (die Endung) besteht nur aus Buchstaben (oder ist ein `xn--`-Label): Damit ist jedes IP-Literal abgelehnt, in
  jeder Schreibweise (Punkt, Dezimal-Ganzzahl, Hex, Oktal, Kurzform wie `127.1`; IPv6 enthält `:`), auch öffentliche. Dazu `*.localhost`, `*.local`, `*.lan`, `*.internal`, `home.arpa` und
  `*.home.arpa`. Begründung: Staging-Klone haben öffentliche oder VPN-Hostnamen; Loopback, private Netze und Cloud-Metadaten wären ein Umweg auf den Host oder in die Cloud. DNS-Antworten auf
  private Adressen bleiben ungeprüft (Grenze in `dynamisch.md`).
- `schema` `https`|`http`, `port` Ganzzahl 1 bis 65535, `ablauf` `YYYY-MM-DD` (lokales Datum; der Eintrag gilt bis einschließlich diesem Tag), `schreibend` Wahrheitswert (Standard `False`),
  `repo` (optional: nur für Audits dieses Repos, Name wie `bericht._repo_name`, höchstens 100 Zeichen aus `[A-Za-z0-9._-]`, nicht nur Punkte).
- `zugaenge` (optional, Standard leer): dieselben Regeln wie im Auftrag des Pentest-Agenten (`pentest_eingabe._zugaenge_pruefen`: höchstens 6, `name`, `header_name`, `header_wert`, kein `@`
  als Dateiverweis, kein Backtick, keine Steuerzeichen, Namen ohne Beachtung der Groß-/Kleinschreibung eindeutig); dazu darf weder `name` noch `header_name` den Host des Eintrags enthalten (beide gehen
  als Text an das Modell und werden nicht erneut maskiert). Zu kurze Werte (unter 6 Zeichen) lädt dieses Modul; `pentest.py starten` endet dafür mit der Kategorie `maskierung`.
- Gültig nur: reguläre Datei (kein Symlink), Eigentümer = User, Rechte ohne Gruppe und Welt (`mode & 0o077 == 0`), höchstens 64 KiB, UTF-8, gültiges JSON nach diesem Schema.

API:
- `laden() -> Liste | ZieleFehler`: **gibt** den Fehler zurück (wirft nicht); `ZieleFehler.grund` ist `fehlt` (keine Datei), `rechte` (Eigentümer, Gruppen-/Weltrechte oder nicht lesbar) oder
  `ungueltig` (alles andere: Symlink, keine reguläre Datei, zu groß, kein JSON, Schema, Host-, Zugangs- oder Datumsregel). Eine fehlerhafte Liste ist nie leer oder teilweise gültig:
  ein einziger ungültiger Eintrag macht die ganze Liste ungültig. Abgelaufene Einträge bleiben in der Liste (der Aufrufer unterscheidet „abgelaufen“ von „nicht freigegeben“).
- `eintrag(liste, host, repo) -> Eintrag | None`: der erste Eintrag, dessen `host` gleich `host.lower()` ist (exakt: weder Teilstring noch Ober- oder Unterdomäne) und dessen `repo`
  entweder nicht gesetzt oder gleich `repo` ist (Groß-/Kleinschreibung zählt). Ein gebundener Eintrag gibt sein Ziel für `repo=None` nie frei (die Bindung entfällt nie still).
- `abgelaufen(eintrag, heute: datetime.date) -> bool`: `ablauf < heute`; am Tag `ablauf` selbst gilt der Eintrag noch, am Tag danach nicht. `heute` ist das lokale Datum des Aufrufers.
- `alle_hosts_lesen() -> list[str]`: nur lesend; die Hosts **aller** Einträge, auch abgelaufener und auch bei einem `rechte`-Fehler (für die Prüfung, dass kein Host in einem Bericht steht);
  bei `fehlt` und `ungueltig` leer. Die Liste wird dafür nicht als gültig behandelt: Nichts an der Freigabe hängt daran.
- `Eintrag(host, schema, port, ablauf, zugaenge, schreibend, repo)`: `ablauf` ist ein `datetime.date`, `zugaenge` eine Liste von `{"name", "header_name", "header_wert"}` (echte Werte, nur für den
  MCP-Auftrag; nie ausgeben), `repo` `None` oder der Name. `repr`/`str`/f-String von `Eintrag` und `Liste` sind fest (`Eintrag(<maskiert>)`) und nennen nie Host oder Zugangswerte.

`pentest_eingabe` darf `ziele` nicht importieren (dieses Modul nutzt dessen Zugangsregeln).
"""
from __future__ import annotations

import datetime
import json
import os
import re
import stat
import sys
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pentest_eingabe  # noqa: E402

# ------------------------------------------------------------------------------------ Grenzen und Muster

VERSION = 1
ZIELE_MAX = 20
DATEI_MAX = 64 * 1024
HOST_MAX = 253
REPO_MAX = 100
PORT_MAX = 65535
SCHEMATA = ("https", "http")
PFLICHT = ("host", "schema", "port", "ablauf")
OPTIONAL = ("zugaenge", "schreibend", "repo")

_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_ENDUNG = r"(?:[a-z]{2,63}|xn--[a-z0-9-]{1,59}[a-z0-9])"      # keine Ziffer als Endung: kein IP-Literal (127.1, 0x7f.1, 2130706433)
HOST_RE = re.compile(rf"(?:{_LABEL}\.)+{_ENDUNG}")           # mindestens zwei Labels, kein Punkt am Ende
LOKALE_ENDUNGEN = ("localhost", "local", "lan", "internal")
LOKALE_DOMAENE = "home.arpa"
DATUM_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
REPO_RE = re.compile(r"[A-Za-z0-9._-]{1,100}")

MELDUNGEN = {
    "fehlt": "Erlaubtliste der Staging-Ziele fehlt",
    "ungueltig": "Erlaubtliste der Staging-Ziele ungültig",
    "rechte": "Erlaubtliste der Staging-Ziele: Eigentümer oder Rechte unzulässig (erwartet: eigene Datei, keine Rechte für Gruppe und Welt)",
}


class ZieleFehler(Exception):
    """Erlaubtliste nicht verwendbar; `grund` ist `fehlt`, `ungueltig` oder `rechte`. Die Meldung ist fest, nennt nie Host oder Zugangswerte, höchstens `ort` (Nummer des Eintrags, Name des Feldes)."""

    def __init__(self, grund: str, ort: str = ""):
        super().__init__(MELDUNGEN[grund] + (f" ({ort})" if ort else ""))
        self.grund = grund
        self.ort = ort


class Eintrag(NamedTuple):
    host: str
    schema: str
    port: int
    ablauf: datetime.date
    zugaenge: list          # je {"name", "header_name", "header_wert"}
    schreibend: bool
    repo: str | None

    def __repr__(self) -> str:
        """Fest ohne Host und Zugangswerte: ein f-String, Log oder fehlgeschlagener Assert gibt sie nie aus."""
        return "Eintrag(<maskiert>)"


class Liste(NamedTuple):
    eintraege: tuple        # Eintrag, in der Reihenfolge der Datei

    def __repr__(self) -> str:
        return "Liste(<maskiert>)"


class _Ungueltig(Exception):
    """Interner Abbruch der Schemaprüfung; `ort` ist fest (Nummer, Feldname)."""


# ------------------------------------------------------------------------------------ Datei lesen

def liste_pfad() -> Path:
    """`~/.claude/security-audit/ziele.json` (über `Path.home()`, also `HOME`)."""
    return Path.home() / ".claude" / "security-audit" / "ziele.json"


def _einlesen() -> tuple[bytes | None, str | None]:
    """`(Inhalt, Grund)`: `Grund` ist `None` (gültig lesbar), `fehlt`, `ungueltig` oder `rechte`. Der Inhalt fehlt (`None`) bei `fehlt`, `ungueltig` und wenn die Datei nicht lesbar ist; bei `rechte`
    wegen Eigentümer oder Gruppen-/Weltrechten ist er vorhanden (nur `alle_hosts_lesen` nutzt ihn). Ohne einem Symlink zu folgen und ohne auf ein FIFO zu warten; nur lesend."""
    try:
        fd = os.open(liste_pfad(), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except (FileNotFoundError, NotADirectoryError):
        return None, "fehlt"
    except PermissionError:
        return None, "rechte"
    except OSError:                       # ELOOP: Symlink am Ende des Pfads
        return None, "ungueltig"
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            return None, "ungueltig"
        with os.fdopen(fd, "rb", closefd=False) as f:
            roh = f.read(DATEI_MAX + 1)
    finally:
        os.close(fd)
    if len(roh) > DATEI_MAX:
        return None, "ungueltig"
    if info.st_uid != os.geteuid() or info.st_mode & 0o077:
        return roh, "rechte"
    return roh, None


# ------------------------------------------------------------------------------------ Prüfung

def _host_gueltig(host: object) -> bool:
    if not (isinstance(host, str) and len(host) <= HOST_MAX and HOST_RE.fullmatch(host)):
        return False
    if host.rsplit(".", 1)[1] in LOKALE_ENDUNGEN:
        return False
    return host != LOKALE_DOMAENE and not host.endswith("." + LOKALE_DOMAENE)


def _eintrag_pruefen(nr: int, z: object) -> Eintrag:
    def falsch(feld: str) -> _Ungueltig:
        return _Ungueltig(f"Eintrag {nr}: {feld}")

    if not (isinstance(z, dict) and set(PFLICHT) <= set(z) <= set(PFLICHT + OPTIONAL)):
        raise falsch("Form")
    if not _host_gueltig(z["host"]):
        raise falsch("host")
    if z["schema"] not in SCHEMATA:
        raise falsch("schema")
    port = z["port"]
    if not (type(port) is int and 1 <= port <= PORT_MAX):
        raise falsch("port")
    ablauf = z["ablauf"]
    try:
        if not (isinstance(ablauf, str) and DATUM_RE.fullmatch(ablauf)):
            raise ValueError
        datum = datetime.date.fromisoformat(ablauf)
    except ValueError:
        raise falsch("ablauf") from None
    schreibend = z.get("schreibend", False)
    if type(schreibend) is not bool:
        raise falsch("schreibend")
    repo = z.get("repo")
    if "repo" in z and not (isinstance(repo, str) and REPO_RE.fullmatch(repo) and repo.strip(".")):     # nicht nur Punkte (`..`)
        raise falsch("repo")
    try:
        zugaenge = pentest_eingabe._zugaenge_pruefen(z.get("zugaenge", []))
    except pentest_eingabe.AuftragFehler:
        raise falsch("zugaenge") from None
    host = z["host"].casefold()
    if any(host in f"{zg['name']}\n{zg['header_name']}".casefold() for zg in zugaenge):     # Review R1-4: Name und Headername gehen als Text an das Modell, `<ZUGANG:…>` wird nicht erneut maskiert
        raise falsch("zugaenge")
    return Eintrag(z["host"], z["schema"], port, datum, zugaenge, schreibend, repo)


def _pruefen(roh: bytes) -> Liste | ZieleFehler:
    try:
        daten = json.loads(roh.decode("utf-8"))
    except (ValueError, RecursionError):                       # ValueError auch für Dekodierfehler
        return ZieleFehler("ungueltig", "kein gültiges JSON")
    if not (isinstance(daten, dict) and set(daten) == {"version", "ziele"}):
        return ZieleFehler("ungueltig", "Form")
    if not (type(daten["version"]) is int and daten["version"] == VERSION):
        return ZieleFehler("ungueltig", "version")
    if not (isinstance(daten["ziele"], list) and len(daten["ziele"]) <= ZIELE_MAX):
        return ZieleFehler("ungueltig", "ziele")
    try:
        return Liste(tuple(_eintrag_pruefen(nr, z) for nr, z in enumerate(daten["ziele"], 1)))
    except _Ungueltig as err:
        return ZieleFehler("ungueltig", str(err))


# ------------------------------------------------------------------------------------ API

def laden() -> Liste | ZieleFehler:
    """Liest und prüft die Erlaubtliste (siehe Moduldoku). Gibt `ZieleFehler` zurück, wirft ihn nicht."""
    roh, grund = _einlesen()
    if grund:
        return ZieleFehler(grund)
    return _pruefen(roh)


def eintrag(liste: Liste, host: str, repo: str | None) -> Eintrag | None:
    """Erster Eintrag zu `host` (exakt, Kleinschreibung der Eingabe) und `repo` (siehe Moduldoku), sonst `None`."""
    gesucht = host.lower()
    for e in liste.eintraege:
        if e.host == gesucht and (e.repo is None or e.repo == repo):
            return e
    return None


def abgelaufen(eintrag: Eintrag, heute: datetime.date) -> bool:
    """True, wenn `ablauf` vor `heute` liegt (am Tag `ablauf` selbst gilt der Eintrag noch)."""
    return eintrag.ablauf < heute


def alle_hosts_lesen() -> list[str]:
    """Hosts aller Einträge der Liste, auch abgelaufener und auch bei `rechte`-Fehler; leer bei `fehlt` und `ungueltig`. Nur lesend, keine Freigabe."""
    roh, _ = _einlesen()
    if roh is None:
        return []
    liste = _pruefen(roh)
    return [] if isinstance(liste, ZieleFehler) else [e.host for e in liste.eintraege]
