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
Keine Treffer: Pfadsegmente und Dateinamen im Pfad, Zahlen, Dezimalzahlen und Datumsangaben (`0.99`, `01.12.2026`, `version=10.0.1`), Zeitstempel (`2026-12-01T10:30`), `sort=created.desc`, `john.doe`, der Platzhalter
vor dem Ersetzen (`<ZUGANG:a.b.de>`), `@` im Query. Robust: keine Zahlumwandlung ohne Längengrenze (Teile über 39 Zeichen sind keine IP); jede unerwartete Ausnahme in `anfrage_pruefen` ist eine Ablehnung (auch zu tief verschachteltes JSON).
Grenzen (gehören in `dynamisch.md`): einstufige Namen in url-artigen Feldern (`proxy=redis`), Unicode-Punkte (`evil。com`), `url=0`, `;`-getrennte Query-Parameter, ein Query-Wert ohne `=`; ein nackter FQDN oder eine kurze/Dezimal-IP in einem Feld ohne Host-Namen, ein Ziel mitten in Fließtext, ein einstufiger Name mit Port (`id:123`) als Fehlalarm,
`@` im Pfad (sperrt `/@vite/…`); die echte Grenze ist das fehlende interne Netz des Staging-Ziels.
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
TEXT_FEHLER = "Anfrage abgelehnt: Prüfung nicht möglich"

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
    """`(ist Host-Feld, streng)`: Name aus `HOST_FELDER` oder mit Suffix `url`/`uri`/`host` (Groß-/Kleinschreibung, `-`, `_` und camelCase egal: `imageURL`, `X-Callback-Url`, `cacheHost`, `returnTo`);
    streng nur für `HOST_FELDER_STRENG` und das Suffix `host`."""
    klein = _CAMEL_RE.sub("_", name.strip().replace("-", "_")).lower()
    return klein in HOST_FELDER or bool(_FELD_SUFFIX_RE.search(klein)), klein in HOST_FELDER_STRENG or klein.endswith("_host")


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


def _wert_treffer(wert: str, feld: str, host_ok: tuple) -> bool:
    """Ist der ganze Wert (in dieser Lesart) ein Netzziel? Reihenfolge: (e) Adressen, (b) Authority irgendwo im Wert, (a) Schema am Anfang; beginnt der Wert selbst mit einem Schema oder `//`, zählt nur dessen
    Host, sonst folgen (d) Host-Feld und (c) Form (ein `//` später im Wert, etwa im Query, schaltet sie nie ab)."""
    w = wert.strip().lower()
    if not w:
        return False
    if _adressen_treffer(w):
        return True
    beginnt_url = w.startswith(("//", "\\"))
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
    except ValueError:                  # kein JSON; ein `RecursionError` (zu tief verschachtelt) bleibt unbehandelt: `anfrage_pruefen` lehnt ab
        yield "", body
        yield from _query_paare(body)
        return
    yield from _json_blaetter(daten)


def _paare_treffer(paare, host_ok: tuple) -> bool:
    for name, wert in paare:
        for n in _lesarten(name):
            if any(_wert_treffer(w, n, host_ok) for w in _lesarten(wert)):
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
