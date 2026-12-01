#!/usr/bin/env python3
"""Staging-Anfragen des Pentest-Agenten im Skill security-audit (TF3; nur Standardbibliothek; Bibliotheksmodul ohne `__main__`, kein Aufruf von Hand, Spec § 4.9 Nr. 1).

Dieser Teil (Task 2a) ist der **reine Prüfteil**: keine Datei, kein Prozess, kein Netz. Task 2b/2c ergänzen Client, Container-Aufruf, Maskierung und Takt. `pentest_mcp.py` ruft die Prüfungen im
MCP-Server-Prozess auf, bevor eine Anfrage an die Kundeninstanz geht; `staging.py` darf `pentest_mcp` nie importieren (`pentest_mcp` importiert `_lesarten` von hier).

API (Eingaben: `methode` und `pfad` als `str`, `header` als Liste aus `(Name, Wert)`, `body` als `str`, `eintrag` ein `ziele.Eintrag`):
- `anfrage_pruefen(methode, pfad, header, body, eintrag) -> None | Ablehnung`: `None` heißt erlaubt. Der Text einer `Ablehnung` ist fest und nennt nie den geprüften Wert, den Host oder einen Zugangswert.
  Reihenfolge, die erste Verletzung gewinnt: (1) Methode (ohne `eintrag.schreibend` nur GET, HEAD, OPTIONS), (2) Header (verbotene Namen, ohne `schreibend` zusätzlich Override-Header), (3) Pfad
  (`poc._typ_pfad` plus: kein `://` und kein `@` im Pfadteil, kein `//` am Anfang, auch URL-/JSON-dekodiert), (4) Override-Parameter `_method`/`__method` in Query und Body (nur ohne `schreibend`),
  (5) Platzhalter `<ZUGANG:name>` (nur im Header mit genau dem `header_name` des Zugangs), (6) Netzziel (SSRF-Erkennung, unten).
- `platzhalter_ersetzen(header, eintrag) -> list | Ablehnung`: ersetzt `<ZUGANG:name>` im Wert des Headers, dessen Name (Groß-/Kleinschreibung egal) der `header_name` des Zugangs ist; ein Platzhalter in einem
  anderen Header oder mit unbekanntem Namen ist eine Ablehnung. Reihenfolge: **erst** `anfrage_pruefen` (sieht nur Platzhalter), **dann** ersetzen; ein ersetzter Wert wird nie erneut geprüft (ein Token kann wie ein
  Hostname aussehen) und taucht nie in einer Ablehnung auf.
- `Ablehnung(text)`: `NamedTuple` mit dem festen Text (für `isError` des MCP-Werkzeugs; zählt nicht als Request).
- `_lesarten(text)`: der Text roh und dekodiert (URL, JSON-Escapes, beides hintereinander, bis zu drei Runden). Aus `pentest_mcp.py` hierher verschoben (Plan N5/M3); Verhalten unverändert.

Netzziel-Erkennung (Spec § 4.9 Nr. 3, Plan M3): Erkennung, keine Sperre des Netzes. Je Lesart zählt als Treffer:
- eine URL (`<schema>://…`; bei `Origin` und `Referer` nur mit anderem Host als dem Zielhost und nicht unter `.invalid`), eine Authority nach `//` mit Benutzerangabe (`@`) oder einem Netzziel als Host;
- ein Netzziel als **ganzer Wert** eines Query-Parameters, eines Headers oder eines JSON-Strings (bzw. des Texts eines Nicht-JSON-Bodys und seiner Formularwerte): IPv4 in Punktschreibweise (vierteilig in jeder
  Zahlenform; kurz nur mit `0x`/Oktal oder loopback-nahem Anfang: `127.1`, `0.1`, `10.0.1`, `192.168.1`), IPv4 hex (`0x7f000001`), IPv6, `host:port` (mit IPv4, FQDN, `localhost`, `app`, `db`, `llm`, `metadata`),
  ein FQDN-artiger Wert (`[a-z0-9-]+(\\.[a-z0-9-]+)*\\.[a-z]{2,}`, mindestens zwei Labels, außer mit Dateiendung wie `.js`/`.map`/`.pdf`, außer `example.invalid` und dem Zielhost), eine E-Mail-Adresse außer `@example.invalid`;
- in Parametern/JSON-Feldern namens `host`, `hostname`, `ip`, `addr`, `address`, `server`, `target`, `domain` zusätzlich jede Dezimal-Ganzzahl bis 2^32 und jeder einstufige Name.
Keine Treffer: Pfadsegmente und Dateinamen im Pfad, Zahlen (`/users/1001`, `?ts=1733011200`), Dezimalzahlen (`19.99`), Zeitstempel (`10:30`), der Platzhalter vor dem Ersetzen (`<ZUGANG:a.b.de>`), `@` im Query,
`Origin`/`Referer` mit Zielhost oder `.invalid`. Grenzen (gehören in `dynamisch.md`): Ein Netzziel mitten in einem längeren Wert (`a=besuche evil.example.com`) wird nicht erkannt; eine Dezimal-Ganzzahl als
IP außerhalb von Authority und Host-Feldern ist von einem Zeitstempel nicht zu unterscheiden; Schreibweisen, die die Erkennung nicht kennt, kommen durch. Die echte Grenze ist das fehlende interne Netz des Staging-Ziels.
"""
from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import sys
import urllib.parse
from typing import NamedTuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import poc  # noqa: E402

# ------------------------------------------------------------------------------------ Texte und Konstanten

TEXT_PFAD = "Anfrage abgelehnt: Pfad ungültig (nur ein Pfad, kein Schema, kein Host, keine Benutzerangabe)"
TEXT_METHODE = "Anfrage abgelehnt: Methode nicht freigegeben (ohne Freigabe nur GET, HEAD, OPTIONS)"
TEXT_OVERRIDE = "Anfrage abgelehnt: Methoden-Override nicht freigegeben"
TEXT_HEADER = "Anfrage abgelehnt: Header nicht erlaubt"
TEXT_PLATZHALTER = "Anfrage abgelehnt: Platzhalter nur im Header des eigenen Zugangs"
TEXT_NETZ = "Anfrage abgelehnt: Netzziel im Request (keine Hosts, IP-Adressen oder URLs)"

LESEMETHODEN = ("GET", "HEAD", "OPTIONS")
VERBOTENE_HEADER = ("host", "x-forwarded-host", "x-forwarded-for", "forwarded", "x-original-url", "x-rewrite-url")     # Spec § 4.8 Nr. 5
OVERRIDE_HEADER = ("x-http-method-override", "x-http-method", "x-method-override")                                      # Spec § 4.9 Nr. 4
HOST_FELDER = ("host", "hostname", "ip", "addr", "address", "server", "target", "domain")
LOKALE_NAMEN = ("localhost", "app", "db", "llm", "metadata")
KEIN_NETZZIEL = ("example.invalid",)                                                                                  # dazu der Zielhost (`eintrag.host`)
DATEIENDUNGEN = frozenset((
    "js", "mjs", "cjs", "map", "css", "json", "html", "htm", "txt", "xml", "csv", "md", "png", "jpg", "jpeg", "gif", "svg", "ico", "webp", "woff", "woff2", "ttf", "eot", "pdf",
    "yml", "yaml", "log", "ts", "tsx", "jsx", "php", "ini", "conf", "lock"))

_OVERRIDE_PARAM_RE = re.compile(r"(?<![A-Za-z0-9])_{1,2}method(?![A-Za-z0-9_])", re.I)     # `_method`/`__method` als Name; nicht `my_method`
_PLATZHALTER_RE = re.compile(r"<ZUGANG:([^<>\r\n]*)>", re.I)
_PLATZHALTER_ANFANG_RE = re.compile(r"<ZUGANG:", re.I)
_URL_RE = re.compile(r"(?P<doppelpunkt>:)?[/\\]{2}(?P<auth>[^/\\?#\s\"'<>]*)")             # `://auth` oder `//auth`
_FQDN_RE = re.compile(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}")           # mindestens zwei Labels (auch `evil.com`); die Spec nennt `+` statt `*` (dann nur ab drei Labels)
_HOST_PORT_RE = re.compile(r"(?P<host>\[[^\]\s]+\]|[^:\s\[\]]+)(?::(?P<port>[0-9]{1,5}))?")
_EMAIL_RE = re.compile(r"[^@\s]+@(?P<domain>[^@\s]+)")
_ZAHL_TEIL_RE = re.compile(r"0x[0-9a-f]+|[0-9]+")
_LABEL_RE = re.compile(r"[a-z][a-z0-9-]*")
_IPV4_MAX = 2 ** 32 - 1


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

def _zahl(teil: str) -> int | None:
    """Ein Teil einer IPv4-Schreibweise: `0x7f` (hex), `0177` (oktal, nur Ziffern 0 bis 7), sonst dezimal."""
    if teil.startswith("0x"):
        return int(teil, 16)
    if len(teil) > 1 and teil.startswith("0") and set(teil) <= set("01234567"):
        return int(teil, 8)
    return int(teil)


def _ipv4(host: str, streng: bool) -> bool:
    """Ist `host` eine IPv4-Adresse in einer der Schreibweisen von `inet_aton`? Vierteilig in jeder Zahlenform; ein Teil nur hex, oder (`streng`: Authority und Host-Felder) auch dezimal; zwei und drei
    Teile (`127.1`) nur mit Hex-/Oktalteil oder loopback-nahem Anfang (sonst wären `19.99` und `1.2.3` Treffer)."""
    teile = host.split(".")
    if not (1 <= len(teile) <= 4 and all(_ZAHL_TEIL_RE.fullmatch(t) for t in teile)):
        return False
    werte = [_zahl(t) for t in teile]
    grenzen = {1: (_IPV4_MAX,), 2: (255, 2 ** 24 - 1), 3: (255, 255, 65535), 4: (255, 255, 255, 255)}[len(teile)]
    if any(w > g for w, g in zip(werte, grenzen)):
        return False
    kodiert = any(t.startswith("0x") or (len(t) > 1 and t.startswith("0")) for t in teile)
    if len(teile) == 1:
        return teile[0].startswith("0x") or streng
    if len(teile) == 4 or kodiert:
        return True
    return werte[0] in ((0, 127) if len(teile) == 2 else (0, 10, 127, 169, 172, 192))


def _ipv6(text: str) -> bool:
    try:
        ipaddress.IPv6Address(text.strip("[]").split("%", 1)[0])
    except ValueError:
        return False
    return True


def _fremder_host(host: str, host_ok: tuple, streng: bool = False) -> bool:
    """Ein Host, der nicht der Zielhost ist: IPv4, IPv6, FQDN-artiger Name ohne Dateiendung; `streng` zusätzlich Dezimal-Ganzzahl und einstufiger Name."""
    if host in host_ok:
        return False
    if _ipv6(host) or _ipv4(host, streng):
        return True
    if _FQDN_RE.fullmatch(host) and host.rsplit(".", 1)[1] not in DATEIENDUNGEN:
        return True
    return streng and bool(_LABEL_RE.fullmatch(host))


def _ganzer_wert(wert: str, host_ok: tuple, feld: str) -> bool:
    """Ist der ganze Wert ein Netzziel (Moduldoku)? `feld` ist der Name des Parameters oder JSON-Felds (leer, wenn es keinen gibt)."""
    w = wert.strip().lower()
    if not w:
        return False
    if feld.strip().lower() in HOST_FELDER:
        return w not in host_ok and (_fremder_host(w, host_ok, True) or _ganzer_wert(w, host_ok, ""))
    email = _EMAIL_RE.fullmatch(w)
    if email:
        return email.group("domain") not in KEIN_NETZZIEL
    if _ipv6(w):
        return True
    m = _HOST_PORT_RE.fullmatch(w)
    if not m:
        return False
    host, port = m.group("host"), m.group("port")
    if port is not None and host in LOKALE_NAMEN:
        return True
    return _fremder_host(host, host_ok)


def _authority_treffer(lesart: str, host_ok: tuple, ausnahme: bool) -> bool:
    """URL (`://`) oder Authority nach `//` mit `@` oder Netzziel als Host. `ausnahme` (Origin/Referer): eine URL mit dem Zielhost oder einem Host unter `.invalid` ist keine."""
    for m in _URL_RE.finditer(lesart):
        auth = m.group("auth")
        host_teil = auth.rsplit("@", 1)[-1]
        host = (host_teil[:host_teil.find("]") + 1] if host_teil.startswith("[") else host_teil.rsplit(":", 1)[0] if re.search(r":[0-9]*$", host_teil) else host_teil).lower()
        if ausnahme and "@" not in auth and (host in host_ok or host.endswith(".invalid")):
            continue
        if m.group("doppelpunkt") or "@" in auth or (auth and (_fremder_host(host, host_ok) or _ipv4(host, True))):
            return True
    return False


def _query_paare(query: str):
    """`(Name, Wert)` aus `a=b&c=d` (auch `;`); ein Teil ohne `=` ist ein Wert ohne Namen."""
    for teil in re.split(r"[&;]", query):
        if teil:
            name, gleich, wert = teil.partition("=")
            yield (name, wert) if gleich else ("", teil)


def _json_blaetter(daten):
    """`(Feldname, Text)` aller Strings eines JSON-Werts (Feldname leer in Listen)."""
    stapel = [("", daten)]
    while stapel:
        name, wert = stapel.pop()
        if isinstance(wert, str):
            yield name, wert
        elif isinstance(wert, dict):
            stapel.extend((str(k), v) for k, v in wert.items())
        elif isinstance(wert, list):
            stapel.extend((name, v) for v in wert)


def _body_paare(body: str):
    """`(Feldname, Text)`: bei JSON jeder String, sonst der ganze Text und die Formularwerte."""
    try:
        daten = json.loads(body)
    except (ValueError, RecursionError):
        yield "", body
        yield from _query_paare(body)
        return
    yield from _json_blaetter(daten)


def _paare_treffer(paare, host_ok: tuple) -> bool:
    for name, wert in paare:
        for n in _lesarten(name):
            if any(_ganzer_wert(w, host_ok, n) for w in _lesarten(wert)):
                return True
    return False


def _netzziel(pfad: str, header: list, body: str, host: str) -> bool:
    host_ok = (host.lower(),) + KEIN_NETZZIEL
    query = pfad.partition("?")[2].partition("#")[0]
    if _paare_treffer(_query_paare(query), host_ok) or any(_authority_treffer(l, host_ok, False) for l in _lesarten(pfad)):
        return True
    for name, wert in header:
        ausnahme = name.strip().lower() in ("origin", "referer")
        if _paare_treffer([("", wert)], host_ok) or any(_authority_treffer(l, host_ok, ausnahme) for l in _lesarten(wert)):
            return True
    if body and (_paare_treffer(_body_paare(body), host_ok) or any(_authority_treffer(l, host_ok, False) for l in _lesarten(body))):
        return True
    return False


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
    """Die Anfrage gegen die Regeln der Moduldoku prüfen: `None` (erlaubt) oder die erste `Ablehnung`. Die Werte werden nie verändert."""
    namen = [n.strip().lower() for n, _ in header]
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
