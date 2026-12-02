#!/usr/bin/env python3
"""Staging-Anfragen des Pentest-Agenten im Skill security-audit (TF3; nur Standardbibliothek; Bibliotheksmodul ohne `__main__`, kein Aufruf von Hand, Spec § 4.9 Nr. 1).

Der **Prüfteil** (Task 2a) ist rein: keine Datei, kein Prozess, kein Netz. Der **Aufrufteil** (Task 2b, `anfrage` unten) startet den Wegwerf-Container mit dem Client `docker/staging-anfrage.mjs`; davor nimmt
`anfrage` den Takt je Host (Task 2c, `takt_abwarten`); die Maskierung (Task 4a, `maskierung`) baut die Fabrik am Ende des Moduls. `pentest_mcp.py` ruft die Prüfungen im MCP-Server-Prozess auf, bevor eine Anfrage an die Kundeninstanz geht; `staging.py` importiert `pentest_mcp` nie auf Modulebene (`pentest_mcp` importiert
`_lesarten` von hier; `anfrage` holt sich `POC_UMGEBUNG` per Funktions-Import).

API (Eingaben: `methode` und `pfad` als `str`, `header` als Liste aus `(Name, Wert)`, `body` als `str`, `eintrag` ein `ziele.Eintrag`):
- `anfrage_pruefen(methode, pfad, header, body, eintrag) -> None | Ablehnung`: `None` heißt erlaubt. Der Text einer `Ablehnung` ist fest und nennt nie den geprüften Wert, den Host oder einen Zugangswert.
  Reihenfolge, die erste Verletzung gewinnt: (1) Methode (ohne `eintrag.schreibend` nur GET, HEAD, OPTIONS), (2) Header (verbotene Namen, ohne `schreibend` zusätzlich Override-Header), (3) Pfad
  (`poc._typ_pfad` plus: kein `://` und kein `@` im Pfadteil, kein `//` am Anfang, auch URL-/JSON-dekodiert), (4) Override-Parameter `_method`/`__method` in Query und Body (nur ohne `schreibend`),
  (5) Platzhalter `<ZUGANG:name>` (nur im Header mit genau dem `header_name` des Zugangs), (6) Netzziel (SSRF-Erkennung, unten).
- `platzhalter_ersetzen(header, eintrag) -> list | Ablehnung`: ersetzt `<ZUGANG:name>` im Wert des Headers, dessen Name (Groß-/Kleinschreibung egal) der `header_name` des Zugangs ist; ein Platzhalter in einem
  anderen Header oder mit unbekanntem Namen ist eine Ablehnung. Reihenfolge: **erst** `anfrage_pruefen` (sieht nur Platzhalter), **dann** ersetzen; ein ersetzter Wert wird nie erneut geprüft (ein Token kann wie ein
  Hostname aussehen) und taucht nie in einer Ablehnung auf.
- `anfrage(eintrag, methode, pfad, header, body, lauf, frist, *, takt_frist_s=TAKT_FRIST) -> (exit, ausgabe, host_ok)`: genau ein Request über den Container (Spec § 4.9 Nr. 2); keine Prüfung und kein Zugriff auf die
  Erlaubtliste (das macht der Aufrufer: `anfrage_pruefen`, `platzhalter_ersetzen`, Neuprüfung des Eintrags). Erste Anweisung ist der Takt (`takt_abwarten`); `takt_frist_s` ist nur die Testnaht dafür. `header` trägt
  schon die ersetzten Werte. `exit`: 0 Antwort (jeder Status), 1 Fehler oder Frist (`frist` Sekunden, höchstens 45), 2 vom Client abgelehnt (fremder Host/Port/Schema, Pfadregel), 5 Docker (nicht startbar, `docker run`
  selbst gescheitert). Ist der Takt nicht zu bekommen, gibt `anfrage` `(1, TEXT_TAKT.encode(), False)` zurück und startet **keinen** Container (kein Request; zählt nicht als Request). `ausgabe` (`bytes`, wie
  `poc.py anfrage` auf stdout: `status:`, `header:`, `body:`, entschärft, höchstens `poc.AUSGABE_MAX`); `host_ok` ist wahr, wenn der Client Host, Port und Schema bestätigt hat (Zeile `host_ok` auf seinem stderr; der
  Host steht nie in der Ausgabe).
- `takt_abwarten(eintrag, frist_s=TAKT_FRIST) -> None | Ablehnung`: Takt je Host, prozess- und laufübergreifend (Spec § 4.8 Nr. 9, § 4.9 Nr. 10). Sperrdatei `<tempfile.gettempdir()>/security-audit-staging-<sha256(host)[:16]>.takt`
  (der Host steht nie im Namen; `O_NOFOLLOW`, normale Datei, Besitzer = aktueller User, sonst Ablehnung; Rechte 0600), `flock` exklusiv mit Frist `frist_s` (Standard 30 s, danach `Ablehnung(TEXT_TAKT)`), darunter `TAKT_SCHLAF`
  (0,5 s, gemessen mit `time.monotonic()` im sperrenden Prozess; kein Zeitstempel in der Datei, kein Zeitvergleich über Prozesse), dann Freigabe. Erst danach darf der Request starten: Vergaben des Takts je Host liegen
  mindestens 0,5 s auseinander (2 Requests/s im Mittel; der Container startet nach der Vergabe, die Requests selbst können wegen unterschiedlicher Startzeiten näher zusammenrücken). `None` heißt Takt erhalten. Auch die Staging-Probe (3c) ruft diese Funktion auf, bevor sie einen Request stellt.
- `maskierung(ziel, zugaenge, weitere=()) -> pentest_mcp.Maskierung` (Task 4a): die gemeinsame Fabrik für MCP-Server (Antworten, Protokolle, Kandidatendatei) und Runner (Stream). `ziel` ist ein `ziele.Eintrag` oder das `ziel`-Objekt
  des MCP-Auftrags (`host`), `zugaenge` die Liste `{name, header_name, header_wert}`, `weitere` zusätzliche Paare `(Name, Wert)` (die `--env`-Werte der Rolle; sie haben Vorrang bei gleicher Schreibweise). Paare: `ZIEL` für den
  Host (ohne Beachtung der Groß-/Kleinschreibung, Ersatz `<ENV:ZIEL>`), `ZUGANG_1` … je Zugang in der Reihenfolge der Liste (Ersatz `<ZUGANG:name>`, auch für den Teil nach dem letzten Leerzeichen des Werts: `Bearer <token>`).
  Schreibweisen je Wert: roh, JSON, URL und Base64 (normal und URL-sicher, ohne Auffüllzeichen, in allen drei Ausrichtungen, die ein Base64-Text im Fließtext haben kann; je Ausrichtung nur der Teil, der allein vom Wert abhängt).
  Werte unter `poc.MASKIER_WERT_MIN` Zeichen werden nicht maskiert (`starten` und `pentest_mcp.auftrag_lesen` lehnen sie vorher ab).
- `Ablehnung(text)`: `NamedTuple` mit dem festen Text (für `isError` des MCP-Werkzeugs; zählt nicht als Request).
- `_lesarten(text)`: der Text roh und dekodiert (URL, JSON-Escapes, beides hintereinander, bis zu drei Runden). Aus `pentest_mcp.py` hierher verschoben (Plan N5/M3); Verhalten unverändert.

Netzziel-Erkennung (Spec § 4.9 Nr. 3, Plan M3, Design-Pass DP1): Erkennung nach Kontext, keine Sperre des Netzes. Geprüft wird jeder **ganze Wert** (Query-/Formularwert, JSON-String, Header-Wert; Name und Wert
in allen `_lesarten`). Host = Authority ohne Benutzerangabe, Port, Klammern und Punkt am Ende, klein geschrieben; ausgenommen sind der Zielhost und `*.invalid`. Ein Wert ist Treffer, wenn
- (a) er mit einem Schema beginnt, auf das `/` oder `\\` folgt (auch `http:/x`) oder das ein bekanntes Netzschema ist (`http:x`): jeder Host, auch einstufig oder leer (`file:///`);
- (b) er eine Authority nach `//` enthält (nicht hinter Buchstabe, Ziffer, `+` oder `/`, damit Base64 kein Treffer ist; `://` zählt mit): jeder Host, auch einstufig (`//app:3000/`, `?u=//localhost/admin`, `//a@b`);
- (c) er die Form `host[:port][/…|?…|#…]` hat: mit Port oder Pfad jede IPv4-Schreibweise (Punkt, kurz, hex, oktal, Dezimal über 255), IPv6, ein FQDN (außer mit Dateiendung ohne Port) und, nur mit Port, ein
  einstufiger Name mit Buchstabe am Anfang; **nackt** (ohne Port und Pfad) nur vierteilige Punkt-IPv4 in jeder Zahlenform und IPv6 (`8.8.8.8`, `0300.0250.0.1`, `[::1]`);
- (d) er in einem Host-Feld steht (Name des Parameters oder JSON-Schlüssels, Groß-/Kleinschreibung, `-`/`_` und camelCase egal, auch Suffix `url`/`uri`/`host`: `imageURL`, `cacheHost`, `returnTo`): `HOST_FELDER_STRENG` (host, hostname, ip, addr,
  server, domain): jeder Host; die übrigen (`HOST_FELDER`: url, uri, link, src, href, callback, webhook, redirect, next, dest, proxy, endpoint, feed, …): ein lokaler Name (`localhost`, `app`, `db`, `llm`,
  `metadata`), IPv4 in jeder Schreibweise (Dezimal ab 2^24), IPv6, ein FQDN (außer mit Dateiendung);
- (e) er nur aus E-Mail-Adressen besteht (Liste mit `,`/`;`, `Name <a@b>`), außer `@example.invalid`.
Auch der **Name** (Parameter, JSON-Schlüssel, Header) wird als eigener Wert ohne Feldnamen und ohne (e) geprüft (`?169.254.169.254/latest=1`, `{"169.254.169.254/x": 1}`; Review R1-5).
Keine Treffer: Pfadsegmente und Dateinamen im Pfad, Zahlen, Dezimalzahlen und Datumsangaben (`0.99`, `01.12.2026`, `version=10.0.1`), Zeitstempel (`2026-12-01T10:30`), `sort=created.desc`, `john.doe`, der Platzhalter
vor dem Ersetzen (`<ZUGANG:a.b.de>`), `@` im Query. Robust: keine Zahlumwandlung ohne Längengrenze (Teile über 39 Zeichen sind keine IP); im JSON-Body zählen Zahlen als Text (`{"url": 2130706433}`; eine Ganzzahl über 4300 Ziffern lässt `json.loads` sonst scheitern und die Feldnamen gehen verloren) und bei einem doppelten Schlüssel jeder Wert; jede unerwartete Ausnahme in `anfrage_pruefen` ist eine Ablehnung (auch zu tief verschachteltes JSON).
Grenzen (gehören in `dynamisch.md`): einstufige Namen in url-artigen Feldern (`proxy=redis`), Unicode-Punkte (`evil。com`), `url=0`; Namen (Parameter, JSON-Schlüssel) zählen nur in den Formen (a) bis (c), ein nackter FQDN als Name geht durch; multipart- und XML-Bodies werden nicht zerlegt (ein Ziel im multipart-Feld `url` oder im Text eines XML-Elements geht durch); ein nackter FQDN oder eine kurze/Dezimal-IP in einem Feld ohne Host-Namen, ein Ziel mitten in Fließtext, ein einstufiger Name mit Port (`id:123`) als Fehlalarm,
`@` im Pfad (sperrt `/@vite/…`); die echte Grenze ist das fehlende interne Netz des Staging-Ziels.
"""
from __future__ import annotations

import argparse
import base64
import errno
import fcntl
import hashlib
import ipaddress
import json
import os
import re
import secrets
import stat
import subprocess
import sys
import tempfile
import time
import urllib.parse
from typing import NamedTuple

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import poc  # noqa: E402

# ------------------------------------------------------------------------------------ Texte und Konstanten

TEXT_PFAD = "Anfrage abgelehnt: Pfad ungültig (nur ein Pfad, kein Schema, kein Host, keine Benutzerangabe)"
TEXT_METHODE = "Anfrage abgelehnt: Methode nicht freigegeben (ohne Freigabe nur GET, HEAD, OPTIONS)"
TEXT_OVERRIDE = "Anfrage abgelehnt: Methoden-Override nicht freigegeben"
TEXT_HEADER = "Anfrage abgelehnt: Header nicht erlaubt"
TEXT_PLATZHALTER = "Anfrage abgelehnt: Platzhalter nur im Header des eigenen Zugangs"
TEXT_NETZ = "Anfrage abgelehnt: Netzziel im Request (keine Hosts, IP-Adressen oder URLs)"
TEXT_FEHLER = "Anfrage abgelehnt: Prüfung nicht möglich"
TEXT_TAKT = "Anfrage abgelehnt: Takt-Sperre nicht erhalten"

# Image des Clients: Multi-Arch-Index von `node:22-slim`, am 2026-12-01 aus `RepoDigests` des lokalen Images gelesen (`docker image inspect node:22-slim --format '{{json .RepoDigests}}'`, Image zuvor einmal von Docker
# Hub gezogen). Der Code zieht nie selbst (`--pull never`); fehlt das Image, scheitert `docker run` (Exit 5) und `starten` weist darauf hin (Task 3c).
IMAGE = "node:22-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb"
CLIENT_DATEI = os.path.join(HIER, "..", "docker", "staging-anfrage.mjs")
CONTAINER_FRIST = 45                                                                                                  # Sekunden je Container (der Client selbst: 20 s Timeout)
TAKT_SCHLAF = 0.5                                                                                                     # Sekunden unter der Sperre: 2 Requests/s je Host (Spec § 4.8 Nr. 9)
TAKT_FRIST = 30.0                                                                                                     # Sekunden, die ein Aufrufer auf die Sperre wartet
TAKT_ABFRAGE = 0.02                                                                                                   # Sekunden zwischen zwei Versuchen, die Sperre zu nehmen
CLIENT_HOST_OK = "host_ok"                                                                                            # Zeile auf stderr des Clients, wenn Host, Port und Schema stimmen

LESEMETHODEN = ("GET", "HEAD", "OPTIONS")
VERBOTENE_HEADER = ("host", "x-host", "x-forwarded-host", "x-forwarded-server", "x-forwarded-for", "forwarded", "x-original-url", "x-rewrite-url")     # Spec § 4.8 Nr. 5, DP1 Nr. 6
OVERRIDE_HEADER = ("x-http-method-override", "x-http-method", "x-method-override")                                      # Spec § 4.9 Nr. 4
HOST_FELDER_STRENG = ("host", "hostname", "ip", "addr", "server", "domain")
HOST_FELDER = HOST_FELDER_STRENG + ("url", "uri", "link", "src", "href", "callback", "webhook", "redirect", "redirect_uri", "return_to", "next", "dest", "destination", "proxy", "endpoint", "feed")
LOKALE_NAMEN = ("localhost", "app", "db", "llm", "metadata")
BEKANNTE_SCHEMATA = ("http", "https", "ftp", "ftps", "sftp", "tftp", "ws", "wss", "file", "gopher", "ldap", "ldaps", "dict")
KEIN_NETZZIEL = ("example.invalid",)                                                                                  # nur für E-Mail-Adressen; Hosts: Zielhost und `*.invalid`
DATEIENDUNGEN = frozenset((
    "js", "mjs", "cjs", "map", "css", "json", "html", "htm", "txt", "xml", "csv", "png", "jpg", "jpeg", "gif", "svg", "ico", "webp", "woff", "woff2", "ttf", "eot", "pdf",
    "yml", "yaml", "log", "ts", "tsx", "jsx", "php", "ini", "conf", "lock", "doc", "docx", "xls", "xlsx", "pptx", "rtf", "mp3", "mp4", "wav"))
_ZAHL_MAX = 39                                                                                                        # Zeichen je IPv4-Teil; länger ist keine IP (keine `int()`-Umwandlung über der Grenze)

_OVERRIDE_PARAM_RE = re.compile(r"(?<![A-Za-z0-9])_{1,2}method(?![A-Za-z0-9_])", re.I)     # `_method`/`__method` als Name; nicht `my_method`
_PLATZHALTER_RE = re.compile(r"<ZUGANG:([^<>\r\n]*)>", re.I)
_PLATZHALTER_ANFANG_RE = re.compile(r"<ZUGANG:", re.I)
_AUTHORITY_RE = re.compile(r"(?<![A-Za-z0-9+/\\])[/\\]{2,}(?P<auth>[^/\\?#\s\"'<>]*)")        # `//auth`, `://auth` (nicht mitten in Base64)
_SCHEMA_RE = re.compile(r"(?P<schema>[a-z][a-z0-9+.-]*):(?P<rest>.*)", re.S)
_FQDN_RE = re.compile(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}")           # mindestens zwei Labels (auch `evil.com`); die Spec nennt `+` statt `*` (dann nur ab drei Labels)
_HOST_PORT_RE = re.compile(r"(?P<host>\[[^\]\s]+\]|[^:/?#\s\[\]]+)(?::(?P<port>[0-9]{1,5}))?(?P<rest>[/?#]\S*)?")
_ADRESSE_RE = re.compile(r"[^@\s<>,;]+@(?P<domain>[^@\s<>,;]+)")
_ANZEIGE_ADRESSE_RE = re.compile(r"[^<>]*<(?P<adresse>[^<>\s]+)>")
_ZAHL_TEIL_RE = re.compile(r"0x[0-9a-f]+|[0-9]+")
_LABEL_RE = re.compile(r"[a-z][a-z0-9-]*")
_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")                # `imageURL` -> `image_url`, `returnTo` -> `return_to`
_FELD_SUFFIX_RE = re.compile(r"(?:^|_)(?:url|uri|host)$")
_FELDER_FLACH = frozenset(f.replace("_", "") for f in HOST_FELDER)            # `hostName` -> `host_name`, aber `hostname`; `webHook` -> `web_hook`, aber `webhook`: der Vergleich läuft ohne `_`
_FELDER_STRENG_FLACH = frozenset(f.replace("_", "") for f in HOST_FELDER_STRENG)


class Ablehnung(NamedTuple):
    """Feste Ablehnung einer Anfrage (`text` nennt nie Wert, Host oder Zugangswert)."""
    text: str


# ------------------------------------------------------------------------------------ Lesarten

_JSON_U_RE = re.compile(r"\\u([0-9a-fA-F]{4})")


def _json_dekodiert(text: str) -> str:
    """`\\uXXXX` und `\\/` aus einem JSON-Text aufgelöst (ein Body, der `\\u0068ttp://…` enthält, ist ein URL-Ziel)."""
    return _JSON_U_RE.sub(lambda m: chr(int(m.group(1), 16)), text).replace("\\/", "/")


def _lesarten(text: str) -> list[str]:
    """Der Text roh und dekodiert: URL-dekodiert, JSON-dekodiert und beides hintereinander, bis nichts Neues mehr entsteht (höchstens drei Runden: `%252E` ist `%2E` ist `.`)."""
    lesarten = [text]
    for _ in range(3):
        neu = []
        for t in lesarten:
            for dekodiert in (urllib.parse.unquote(t), _json_dekodiert(t)):
                if dekodiert not in lesarten and dekodiert not in neu:
                    neu.append(dekodiert)
        if not neu:
            break
        lesarten += neu
    return lesarten


# ------------------------------------------------------------------------------------ Netzziel-Erkennung

def _teil(t: str) -> int | None:
    """Ein Teil einer IPv4-Schreibweise: `0x7f` (hex), `0177` (oktal, nur Ziffern 0 bis 7), sonst dezimal; über `_ZAHL_MAX` Zeichen oder anders aufgebaut `None`."""
    if len(t) > _ZAHL_MAX or not _ZAHL_TEIL_RE.fullmatch(t):
        return None
    if t.startswith("0x"):
        return int(t, 16)
    if len(t) > 1 and t.startswith("0") and set(t) <= set("01234567"):
        return int(t, 8)
    return int(t)


def _ipv4(host: str) -> list | None:
    """Die Werte der Teile, wenn `host` eine IPv4-Adresse in einer Schreibweise von `inet_aton` ist (1 bis 4 Teile, hex/oktal/dezimal, Wertgrenzen je Teilezahl), sonst `None`."""
    teile = host.split(".")
    if not 1 <= len(teile) <= 4:
        return None
    werte = [_teil(t) for t in teile]
    grenzen = {1: (2 ** 32 - 1,), 2: (255, 2 ** 24 - 1), 3: (255, 255, 65535), 4: (255, 255, 255, 255)}[len(teile)]
    if None in werte or any(w > g for w, g in zip(werte, grenzen)):
        return None
    return werte


def _ipv6(text: str) -> bool:
    try:
        ipaddress.IPv6Address(text.strip("[]").split("%", 1)[0])
    except ValueError:
        return False
    return True


def _ausgenommen(host: str, host_ok: tuple) -> bool:
    return host in host_ok or host == "invalid" or host.endswith(".invalid")


def _authority_host(text: str) -> str:
    """Der Host am Anfang von `text` (nach Schema und Schrägstrichen): Authority bis `/`, `\\`, `?`, `#` oder Leerraum, ohne Benutzerangabe, Klammern, Port und Punkt am Ende, klein."""
    auth = re.split(r"[/\\?#\s]", text.lstrip("/\\"), maxsplit=1)[0].rsplit("@", 1)[-1]
    host = auth[1:auth.find("]")] if auth.startswith("[") and "]" in auth else re.sub(r":[0-9]*$", "", auth)
    return host.lower().rstrip(".")


def _adressen_treffer(w: str) -> bool:
    """(e): der Wert besteht nur aus E-Mail-Adressen (auch `Name <a@b>`, Liste mit `,`/`;`), und eine davon hat eine andere Domain als `example.invalid`."""
    domains = []
    for teil in re.split(r"[,;]", w):
        teil = teil.strip()
        anzeige = _ANZEIGE_ADRESSE_RE.fullmatch(teil)
        m = _ADRESSE_RE.fullmatch(anzeige.group("adresse") if anzeige else teil)
        if not m:
            return False
        domains.append(m.group("domain"))
    return any(d not in KEIN_NETZZIEL for d in domains)


def _host_feld(name: str) -> tuple:
    """`(ist Host-Feld, streng)`: Name aus `HOST_FELDER` oder mit Suffix `url`/`uri`/`host` (Groß-/Kleinschreibung, `-`, `_` und camelCase egal: `imageURL`, `X-Callback-Url`, `cacheHost`, `returnTo`,
    `hostName`, `webHook`: die Namen der Listen zusätzlich ohne `_` verglichen); streng nur für `HOST_FELDER_STRENG` und das Suffix `host`."""
    klein = _CAMEL_RE.sub("_", name.strip().replace("-", "_")).lower()
    flach = klein.replace("_", "")
    return flach in _FELDER_FLACH or bool(_FELD_SUFFIX_RE.search(klein)), flach in _FELDER_STRENG_FLACH or klein.endswith("_host")


def _feld_treffer(w: str, host_ok: tuple, streng: bool) -> bool:
    """(d): der Wert in einem Host-Feld (Moduldoku); ein Wert mit Leerraum oder ein Pfad mit nur einem `/` am Anfang ist kein Host."""
    if re.search(r"\s", w) or (w.startswith("/") and not w.startswith("//")):
        return False
    host = _authority_host(w)
    if not host or _ausgenommen(host, host_ok):
        return False
    if streng or host in LOKALE_NAMEN or _ipv6(host):
        return True
    ip = _ipv4(host)
    if ip is not None:
        return len(ip) > 1 or ip[0] >= 2 ** 24 or host.startswith("0x")
    return bool(_FQDN_RE.fullmatch(host)) and host.rsplit(".", 1)[1] not in DATEIENDUNGEN


def _form_treffer(w: str, host_ok: tuple) -> bool:
    """(c): `host[:port][/…|?…|#…]`; nackt nur vierteilige Punkt-IPv4 und IPv6, mit Port oder Pfad mehr (Moduldoku)."""
    if _ipv6(w):
        return True
    m = _HOST_PORT_RE.fullmatch(w)
    if not m:
        return False
    host, port, rest = m.group("host").lower().rstrip("."), m.group("port"), m.group("rest")
    if _ausgenommen(host, host_ok):
        return False
    ip = _ipv4(host)
    if port is None and not rest:
        return ip is not None and len(host.split(".")) == 4
    if host.startswith("["):
        return _ipv6(host)
    if ip is not None:
        return len(ip) > 1 or ip[0] > 255 or host.startswith("0x")
    if _FQDN_RE.fullmatch(host):
        return port is not None or host.rsplit(".", 1)[1] not in DATEIENDUNGEN
    return port is not None and bool(_LABEL_RE.fullmatch(host))


def _wert_treffer(wert: str, feld: str, host_ok: tuple, adressen: bool = True) -> bool:
    """Ist der ganze Wert (in dieser Lesart) ein Netzziel? Reihenfolge: (e) Adressen, (b) Authority irgendwo im Wert, (a) Schema am Anfang; beginnt der Wert selbst mit einem Schema oder `//`, zählt nur dessen
    Host, sonst folgen (d) Host-Feld und (c) Form (ein `//` später im Wert, etwa im Query, schaltet sie nie ab)."""
    w = wert.strip().lower()
    if not w:
        return False
    if adressen and _adressen_treffer(w):          # `adressen=False` für Namen: ein JSON-Schlüssel `a@b.de` ist üblich
        return True
    beginnt_url = re.match(r"[/\\]{2}", w) is not None            # zwei Trenner: Authority; ein einzelner `\` ist kein Marker (`\redis` im Host-Feld bleibt ein Host)
    for m in _AUTHORITY_RE.finditer(w):
        host = _authority_host(m.group("auth"))
        if host and not _ausgenommen(host, host_ok):
            return True
    schema = _SCHEMA_RE.match(w)
    if schema and (schema.group("rest").startswith(("/", "\\")) or (schema.group("schema") in BEKANNTE_SCHEMATA and schema.group("rest"))):
        beginnt_url = True
        if not _ausgenommen(_authority_host(schema.group("rest")), host_ok):
            return True
    if beginnt_url:
        return False
    ist_feld, streng = _host_feld(feld)
    return (ist_feld and _feld_treffer(w, host_ok, streng)) or _form_treffer(w, host_ok)


def _query_paare(query: str):
    """`(Name, Wert)` aus `a=b&c=d` (auch `;`); ein Teil ohne `=` ist ein Wert ohne Namen."""
    for teil in re.split(r"[&;]", query):
        if teil:
            name, gleich, wert = teil.partition("=")
            yield (name, wert) if gleich else ("", teil)


class _Objekt(list):
    """Ein JSON-Objekt als Liste seiner `(Schlüssel, Wert)`-Paare: auch bei einem doppelten Schlüssel zählt jeder Wert (`json.loads` behielte nur den letzten, die App läse vielleicht den ersten)."""


def _json_blaetter(daten):
    """`(Feldname, Text)` aller Strings eines JSON-Werts (Feldname leer in Listen)."""
    stapel = [("", daten)]
    while stapel:
        name, wert = stapel.pop()
        if isinstance(wert, str):
            yield name, wert
        elif isinstance(wert, _Objekt):
            for k, v in wert:
                yield str(k), ""                 # der Schlüssel zählt als Name, auch wenn sein Wert kein String ist (null, Wahrheitswert, Objekt, Liste; Review R1-5)
                stapel.append((str(k), v))
        elif isinstance(wert, list):
            stapel.extend((name, v) for v in wert)


def _body_paare(body: str):
    """`(Feldname, Text)`: bei JSON jeder String, sonst der ganze Text und die Formularwerte. Zahlen zählen als Text (`parse_int`/`parse_float` `str`: `{"url": 2130706433}` ist ein Host, und eine Ganzzahl über
    4300 Ziffern ließe `json.loads` mit `ValueError` scheitern, sodass die Feldnamen des Bodys verloren gingen)."""
    try:
        daten = json.loads(body, parse_int=str, parse_float=str, object_pairs_hook=_Objekt)
    except ValueError:                  # kein JSON; ein `RecursionError` (zu tief verschachtelt) bleibt unbehandelt: `anfrage_pruefen` lehnt ab
        yield "", body
        yield from _query_paare(body)
        return
    yield from _json_blaetter(daten)


def _paare_treffer(paare, host_ok: tuple) -> bool:
    """Treffer, wenn ein Wert (im Kontext seines Namens) oder ein Name (als eigener Wert ohne Feldnamen, ohne E-Mail-Form; Review R1-5) wie ein Netzziel aussieht."""
    for name, wert in paare:
        for n in _lesarten(name):
            if _wert_treffer(n, "", host_ok, adressen=False) or any(_wert_treffer(w, n, host_ok) for w in _lesarten(wert)):
                return True
    return False


def _netzziel(pfad: str, header: list, body: str, host: str) -> bool:
    host_ok = (host.lower(),)
    query = pfad.partition("?")[2].partition("#")[0]
    return _paare_treffer(_query_paare(query), host_ok) or _paare_treffer(header, host_ok) or (bool(body) and _paare_treffer(_body_paare(body), host_ok))


# ------------------------------------------------------------------------------------ übrige Prüfungen

def _pfad_ungueltig(pfad: str) -> bool:
    try:
        poc._typ_pfad(pfad)
    except argparse.ArgumentTypeError:
        return True
    for lesart in _lesarten(pfad):
        if "://" in lesart or lesart.startswith(("//", "/\\")) or "@" in re.split(r"[?#]", lesart, maxsplit=1)[0]:
            return True
    return False


def _override_parameter(pfad: str, body: str) -> bool:
    query = pfad.partition("?")[2].partition("#")[0]
    return any(_OVERRIDE_PARAM_RE.search(l) for text in (query, body) if text for l in _lesarten(text))


def _platzhalter_header_ungueltig(header: list, eintrag) -> bool:
    """Ein Platzhalter in einem Header, der nicht der `header_name` des benannten Zugangs ist, oder mit unbekanntem Namen."""
    for name, wert in header:
        for m in _PLATZHALTER_RE.finditer(wert):
            if not any(z["name"] == m.group(1) and z["header_name"].lower() == name.lower() for z in eintrag.zugaenge):
                return True
    return False


def anfrage_pruefen(methode: str, pfad: str, header: list, body: str, eintrag) -> Ablehnung | None:
    """Die Anfrage gegen die Regeln der Moduldoku prüfen: `None` (erlaubt) oder die erste `Ablehnung`. Die Werte werden nie verändert. Jede unerwartete Ausnahme ist eine Ablehnung (fail-closed)."""
    try:
        return _anfrage_pruefen(methode, pfad, header, body, eintrag)
    except Exception:
        return Ablehnung(TEXT_FEHLER)


def _anfrage_pruefen(methode: str, pfad: str, header: list, body: str, eintrag) -> Ablehnung | None:
    namen = [n.strip().lower().replace("_", "-") for n, _ in header]
    if not eintrag.schreibend and methode not in LESEMETHODEN:
        return Ablehnung(TEXT_METHODE)
    if any(n in VERBOTENE_HEADER for n in namen):
        return Ablehnung(TEXT_HEADER)
    if not eintrag.schreibend and (any(n in OVERRIDE_HEADER for n in namen) or _override_parameter(pfad, body)):
        return Ablehnung(TEXT_OVERRIDE)
    if _pfad_ungueltig(pfad):
        return Ablehnung(TEXT_PFAD)
    if any(_PLATZHALTER_ANFANG_RE.search(l) for text in (pfad, body) for l in _lesarten(text)) or _platzhalter_header_ungueltig(header, eintrag):
        return Ablehnung(TEXT_PLATZHALTER)
    if _netzziel(pfad, header, body, eintrag.host):
        return Ablehnung(TEXT_NETZ)
    return None


def platzhalter_ersetzen(header: list, eintrag) -> list | Ablehnung:
    """`<ZUGANG:name>` durch den Wert des Zugangs ersetzen, nur im Header mit dessen `header_name`; sonst `Ablehnung`. Nach `anfrage_pruefen` aufrufen, nie davor."""
    if _platzhalter_header_ungueltig(header, eintrag):
        return Ablehnung(TEXT_PLATZHALTER)
    werte = {z["name"]: z["header_wert"] for z in eintrag.zugaenge}
    return [(name, _PLATZHALTER_RE.sub(lambda m: werte[m.group(1)], wert)) for name, wert in header]


# ------------------------------------------------------------------------------------ Aufrufteil (Task 2b): Request über den Wegwerf-Container

def _docker_umgebung() -> dict:
    """Umgebung für `docker`: nur die Allowlist `pentest_mcp.POC_UMGEBUNG`, nie `os.environ` (kein `CLAUDE_CODE_*`, kein `NODE_TLS_REJECT_UNAUTHORIZED`, keine Testnaht). Funktions-Import:
    `pentest_mcp` importiert beim Laden `_lesarten` aus diesem Modul."""
    import pentest_mcp
    return {name: os.environ[name] for name in pentest_mcp.POC_UMGEBUNG if name in os.environ}


def _container_argv(name: str, client: str) -> list:
    """argv von `docker run` (ohne `docker`): Client als `-e <Text>`, sonst keine Argumente; `--log-driver none` (Review R1-6: die rohe Antwort der Staging-App erreicht nie den Log-Treiber des Daemons); Host und Zugänge gehen per stdin (Spec § 4.9 Nr. 2), keine `--env`, kein `--network`."""
    return ["run", "-i", "--rm", "--pull", "never", "--user", "node", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--memory", "256m", "--pids-limit", "64",
            "--log-driver", "none", "--read-only", "--tmpfs", "/tmp", "--name", name, IMAGE, "node", "--input-type=module", "-e", client]


def _takt_pfad(host: str) -> str:
    """Takt-Datei je Host im Temp-Ordner (Spec § 4.9 Nr. 10); der Host steht nur als Hash im Namen."""
    return os.path.join(tempfile.gettempdir(), f"security-audit-staging-{hashlib.sha256(host.lower().encode('utf-8')).hexdigest()[:16]}.takt")


def _takt_datei_oeffnen(host: str) -> int | None:
    """Öffnet die Takt-Datei (`O_NOFOLLOW`, `O_NONBLOCK`, Rechte 0600 beim Anlegen) und prüft sie am offenen Deskriptor: normale Datei (keine FIFO, kein Gerät) und Besitzer ist der aktuelle User (sonst `None`); abweichende Rechte der eigenen Datei
    (anderer Modus, ungewöhnliche umask) werden auf 0600 gesetzt (Härtung: andere Nutzer können die Datei nicht lesen; `flock` selbst braucht die Rechte nicht)."""
    try:
        fd = os.open(_takt_pfad(host), os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0), 0o600)       # nur lesend (`flock` braucht kein Schreibrecht); `O_NONBLOCK`: `open` einer FIFO am Takt-Pfad blockiert sonst ohne Frist
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid():
            if stat.S_IMODE(st.st_mode) != 0o600:
                os.fchmod(fd, 0o600)
            return fd
    except OSError:
        pass
    os.close(fd)
    return None


def takt_abwarten(eintrag, frist_s: float = TAKT_FRIST) -> Ablehnung | None:
    """Takt je Host (Moduldoku): `flock` auf die Takt-Datei, höchstens `frist_s` Sekunden warten, unter der Sperre `TAKT_SCHLAF` Sekunden schlafen, freigeben. `None`: Takt erhalten, der Request darf starten.
    `Ablehnung(TEXT_TAKT)`: Sperre nicht erhalten oder Takt-Datei nicht verwendbar (fremder Besitzer, Link, keine normale Datei; Grenze: im gemeinsamen `/tmp` unter Linux sperrt die Takt-Datei eines anderen Nutzers Staging aus); dann kein Request. Gemessen wird nur mit `time.monotonic()` innerhalb dieses Prozesses."""
    fd = _takt_datei_oeffnen(eintrag.host)
    if fd is None:
        return Ablehnung(TEXT_TAKT)
    try:
        ende = time.monotonic() + frist_s
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as ex:
                if ex.errno not in (errno.EWOULDBLOCK, errno.EAGAIN) or time.monotonic() >= ende:
                    return Ablehnung(TEXT_TAKT)
            time.sleep(TAKT_ABFRAGE)
        schlaf_ende = time.monotonic() + TAKT_SCHLAF
        while (rest := schlaf_ende - time.monotonic()) > 0:
            time.sleep(rest)
        return None
    finally:
        os.close(fd)                                       # gibt die Sperre frei


def _container_entfernen(name: str, umgebung: dict) -> None:
    """Nach einer Zeitüberschreitung den eigenen Container entfernen (best effort); der abgebrochene `docker run` hält ihn sonst am Leben."""
    try:
        subprocess.run(["docker", "rm", "-f", name], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=umgebung, timeout=30)
    except (OSError, subprocess.SubprocessError):
        pass


def anfrage(eintrag, methode: str, pfad: str, header: list, body: str, lauf: str, frist: float, *, takt_frist_s: float = TAKT_FRIST) -> tuple:
    """Ein Request an das Staging-Ziel über `docker run` mit dem Client `docker/staging-anfrage.mjs` (Moduldoku: Rückgabe `(exit, ausgabe, host_ok)`, Exit 0/1/2/5). Keine Prüfung hier, kein Listenzugriff.
    Zuerst der Takt je Host; ohne Takt (Sperre nicht erhalten) kein Container: `(1, TEXT_TAKT als bytes, False)`."""
    ablehnung = takt_abwarten(eintrag, takt_frist_s)
    if ablehnung is not None:
        return 1, ablehnung.text.encode("utf-8"), False
    try:
        with open(CLIENT_DATEI, encoding="utf-8") as f:
            client = f.read()
    except OSError:
        return 5, b"", False
    stdin = json.dumps({"schema": eintrag.schema, "host": eintrag.host, "port": eintrag.port, "methode": methode, "pfad": pfad, "header": [list(h) for h in header], "body": body}).encode("utf-8")
    name = f"security-audit-{lauf}-staging-{secrets.token_hex(3)}"
    umgebung = _docker_umgebung()
    try:
        p = subprocess.Popen(["docker", *_container_argv(name, client)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=umgebung)
    except OSError:
        return 5, b"", False
    try:
        out, err = p.communicate(stdin, timeout=min(frist, CONTAINER_FRIST))
    except subprocess.TimeoutExpired:
        p.kill()                                           # nur der eigene Kindprozess
        try:
            p.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        _container_entfernen(name, umgebung)
        return 1, b"", False
    exit_ = p.returncode if p.returncode in (0, 1, 2) else 5
    host_ok = exit_ in (0, 1) and CLIENT_HOST_OK in err.decode("utf-8", "replace").splitlines()
    text = poc._entschaerfen(out[:poc.AUSGABE_MAX].decode("utf-8", "replace"))[:poc.AUSGABE_MAX]
    return exit_, text.encode("utf-8"), host_ok


# ------------------------------------------------------------------------------------ Maskierung (Task 4a)

def _base64_formen(wert: str) -> list:
    """Base64-Schreibweisen eines Werts (normal und URL-sicher, ohne `=`): je Ausrichtung 0, 1, 2 (Zahl der Bytes, die im Fließtext davor kodiert sind) nur die Zeichen, die allein von den Bytes des Werts
    abhängen (die Randzeichen tragen Bits der Nachbarbytes). Zu kurze Stücke filtert `Maskierung` (unter `poc.MASKIER_WERT_MIN`)."""
    daten = wert.encode("utf-8")
    formen = []
    for versatz in range(3):
        roh = base64.b64encode(b"\0" * versatz + daten).decode("ascii").rstrip("=")
        stueck = roh[-(-versatz * 8 // 6):(versatz + len(daten)) * 8 // 6]
        if stueck:
            formen += [stueck, stueck.replace("+", "-").replace("/", "_")]
    return formen


def maskierung(ziel, zugaenge: list, weitere=()):
    """Die `Maskierung` des Staging-Laufs (Moduldoku). Funktions-Import von `pentest_mcp` (es importiert beim Laden `_lesarten` von hier)."""
    import pentest_mcp
    host = ziel["host"] if isinstance(ziel, dict) else ziel.host
    quellen = [("ZIEL", host, None)] + [(f"ZUGANG_{i}", z["header_wert"], z["name"]) for i, z in enumerate(zugaenge, 1)]
    paare = [tuple(p) for p in weitere]
    ersatztexte = {}
    for name, wert, zugang in quellen:
        for variante in [wert] + ([wert.rsplit(" ", 1)[1]] if zugang is not None and " " in wert else []):         # `Bearer <token>`: auch das Token allein
            paare += [(name, form) for form in [variante] + _base64_formen(variante)]
        if zugang is not None:
            ersatztexte[name] = f"<ZUGANG:{zugang}>"
    return pentest_mcp.Maskierung(paare, ("ZIEL",), ersatztexte)
