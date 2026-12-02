"""Tests für staging.py (Prüfteil, TF3 Task 2a; Client und Container-Aufruf, Task 2b; Takt je Host, Task 2c); nur Standardbibliothek, kein claude, kein Modell.

Aufruf: python3 -m pytest security-audit/scripts/test_staging.py -q
Prüfteil: reine Funktionen Eingabe sind Methode, Pfad, Header (Liste aus `(Name, Wert)`), Body und ein `ziele.Eintrag`; Ausgabe ist `None` (erlaubt) oder `Ablehnung`. Testhosts liegen unter `.invalid`
(`example.invalid`) oder sind reservierte Beispielnamen; es gibt keinen Request. Jede Ablehnung ist hier ein Laufzeitfehler, der sonst fehlen würde: der Request ginge an die Kundeninstanz.
Client (Task 2b): ein Fake-`docker` ersetzt sich per `os.execvp` durch das Node des Hosts und setzt die Testnaht `SECURITY_AUDIT_STAGING_TEST_LOOPBACK` selbst; die Verbindung geht nur an einen selbst gestarteten
Server auf 127.0.0.1, Testhosts liegen unter `.invalid`. Nie ein Request nach außen, nie ein echter `docker`-Aufruf.
Takt (Task 2c): Die Takt-Datei liegt im Test-Temp (`TMPDIR` und `tempfile.tempdir` zeigen in `tmp_path`), sodass parallele Testläufe sich nicht sperren; die Hilfsprozesse sind eigene Kinder des Tests (bei einem Hänger
wird nur `Popen.kill()` auf diese Kinder aufgerufen, nie ein Signal nach PID aus einer Datei). Die Fixture `umg` setzt den Takt-Schlaf auf 0 (die übrigen Tests prüfen den Client, nicht den Takt); `umg_takt` lässt ihn auf 0,5 s.
"""
import fcntl
import hashlib
import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import pytest

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import datetime  # noqa: E402

import staging  # noqa: E402
import ziele  # noqa: E402

ZIELHOST = "staging.example.invalid"
WERT = "geheim-wert-123456"
JWT_WERT = "eyJhbGciOiJIUzI1.eyJzdWIiOiIxMjM0.c2lnbmF0dXJl"     # ein Token, das wie ein Hostname aussieht (drei Labels, alphabetische Endung)


def eintrag(schreibend=False, zugaenge=None, host=ZIELHOST):
    return ziele.Eintrag(host, "https", 443, datetime.date(2026, 12, 31),
                         [{"name": "admin", "header_name": "X-Api-Key", "header_wert": WERT}] if zugaenge is None else zugaenge, schreibend, None)


def pruefen(methode="GET", pfad="/", header=None, body="", **kw):
    return staging.anfrage_pruefen(methode, pfad, header or [], body, eintrag(**kw))


def abgelehnt(ergebnis, stichwort=None):
    """Ist es eine Ablehnung (und nennt ihr fester Text, falls verlangt, das Stichwort)? Der Text nennt nie den geprüften Wert."""
    return isinstance(ergebnis, staging.Ablehnung) and (stichwort is None or stichwort in ergebnis.text)


def test_pfad_mit_schema_oder_host_abgelehnt():
    """TF3-D3. Laufzeitfehler: Ein Pfad mit Schema, Host oder Userinfo (`http://…`, `//host`, `/x@host`, `:// ` im Query, kodiert) wird als Request-Ziel an die Kundeninstanz gereicht,
    obwohl die Erlaubtliste nur den einen Host freigibt; ebenso, wenn die Gegenfälle (`@` im Query, Dateinamen) fälschlich gesperrt würden und gewöhnliche Requests nicht mehr laufen."""
    for pfad in ("http://evil.example.com/x", "//evil.example.com/x", "evil.example.com/x", "/user@evil.example.com/x",
                 "/x?u=http://evil.example.com", "/x?u=http%3A%2F%2Fevil.example.com", "/x\\evil"):
        assert abgelehnt(pruefen(pfad=pfad)), pfad
    for pfad in ("/", "/a/b.min.js", "/static/js/main.4f3a.js.map", "/users/1001", "/x?email=x@example.invalid", "/x?ts=1733011200"):
        assert pruefen(pfad=pfad) is None, pfad


@pytest.mark.parametrize("fall,kwargs", [
    ("Parametername ist eine IP mit Pfad", dict(pfad="/proxy?169.254.169.254/latest=1")),
    ("Parametername ist eine nackte IP", dict(pfad="/x?169.254.169.254=1")),
    ("Parametername ist eine kurze IP mit Pfad", dict(pfad="/x?127.1/latest=1")),
    ("Parametername ist eine Authority", dict(pfad="/x?//evil.example.com/a=1")),
    ("JSON-Schlüssel ist eine IP mit Pfad", dict(methode="POST", body='{"169.254.169.254/latest/meta-data/": 1}', schreibend=True)),
    ("JSON-Schlüssel ist eine URL", dict(methode="POST", body='{"http://evil.example.com/x": 1}', schreibend=True)),
    ("JSON-Schlüssel ist ein Host mit Port und Pfad", dict(methode="POST", body='{"evil.example.com:8080/x": 1}', schreibend=True)),
    ("JSON-Schlüssel mit null als Wert", dict(methode="POST", body='{"169.254.169.254/x": null}', schreibend=True)),
    ("JSON-Schlüssel mit true als Wert", dict(methode="POST", body='{"169.254.169.254/x": true}', schreibend=True)),
    ("JSON-Schlüssel mit leerem Objekt als Wert", dict(methode="POST", body='{"169.254.169.254/x": {}}', schreibend=True)),
    ("JSON-Schlüssel mit leerer Liste als Wert", dict(methode="POST", body='{"169.254.169.254/x": []}', schreibend=True)),
    ("JSON-Zwischenschlüssel mit Objektwert", dict(methode="POST", body='{"http://evil.example.com": {"a": "b"}}', schreibend=True)),
    ("JSON-Zwischenschlüssel in einer Liste", dict(methode="POST", body='{"a": [{"169.254.169.254/x": null}]}', schreibend=True)),
])
def test_netzziel_erkennung_prueft_auch_namen_als_wert(fall, kwargs):
    """Review R1-5. Laufzeitfehler: Die Erkennung prüfte nur Werte; ein Parametername (`?169.254.169.254/latest=1`) oder JSON-Schlüssel (`{"169.254.169.254/latest/meta-data/": 1}`), den die App als Ziel
    liest (Proxy-Parameter, Map von URL auf Wert), ging als Sprungbrett zu fremden Zielen durch, obwohl derselbe Text als Wert abgelehnt wird. Namen zählen jetzt zusätzlich als Wert (ohne E-Mail-Form:
    ein JSON-Schlüssel `a@b.de` ist üblich). Der Schlüssel zählt unabhängig vom Werttyp (null, Wahrheitswert, leeres Objekt oder Liste, Objekt: Nachprüfung R1-5, Runde 2) und auch als Zwischenschlüssel. Je Fall ein Treffer; die Gegenfälle stehen in `test_netzziel_namen_gewoehnlich_kein_treffer`."""
    assert abgelehnt(pruefen(**kwargs)), fall


def test_netzziel_namen_gewoehnlich_kein_treffer():
    """Review R1-5, Gegenfall: Gewöhnliche Namen bleiben durch: Punkt- und Pfadnamen (`user.name`, `a/b`, `filter[name]`, `version.1.2`, `created.desc`), E-Mail-Adressen als JSON-Schlüssel
    (`admin@kunde.de`) und ein Name, der nur ein Wort ist. Fängt: die Namensprüfung sperrt Formulare, Filter und Maps, die jede normale Web-App nutzt (kein Test der App mehr möglich)."""
    assert pruefen(pfad="/x?sort.by=1&a/b=2&filter[name]=x&page.size=10&created.desc=1") is None
    assert pruefen(methode="POST", body='{"user.name": 1, "a/b": 2, "version.1.2": 3, "admin@kunde.de": 4, "proxy": 5, "user.name": null, "a/b": {"c": true}}', schreibend=True) is None


@pytest.mark.parametrize("pfad", ["/x?a=1;url=evil.example.com", "/x?//evil.example.com/x", "/x?a=1;//evil.example.com/x"])
def test_netzziel_semikolon_und_wert_ohne_gleichheitszeichen_sind_treffer(pfad):
    """Review R1-5 (Prosa gegen Code): `staging.py` und `dynamisch.md` nannten `;`-getrennte Query-Parameter und einen Query-Wert ohne `=` als Durchlass, beide werden aber geprüft
    (`_query_paare` teilt an `&` und `;`, ein Teil ohne `=` ist ein Wert ohne Namen). Der Test hält den Code fest, damit die Grenzliste nicht wieder Gegenteiliges behauptet."""
    assert abgelehnt(pruefen(pfad=pfad)), pfad


def test_netzziel_erkennung(monkeypatch):
    """SSRF (Spec § 4.9 Nr. 3, Plan N5/M3, Design-Pass DP1). Laufzeitfehler: Die App holt auf Zuruf des Agenten eine fremde Adresse ab (IP in jeder Schreibweise, IPv6, Authority mit Port oder einstufigem Namen,
    host:port, FQDN, URL, Host-Felder, auch kodiert) und erreicht damit Kundeninfrastruktur; umgekehrt sperrt eine zu grobe Erkennung gewöhnliche Requests (Dezimalzahlen, Datumsangaben, `wort.wort`,
    Dateinamen, Zeitstempel, Platzhalter) und macht Source-Map- und CORS-Tests unmöglich; ein Absturz der Prüfung (lange Ziffernfolge, unerwartete Ausnahme) lässt den Request durch oder tötet den MCP-Server.
    Je Klasse ein Fall, je in dem Kontext, den die Regel trifft."""
    treffer = [
        ("ipv4 punkt nackt", dict(pfad="/x?q=8.8.8.8")),
        ("ipv4 oktal nackt", dict(pfad="/x?q=0300.0250.0.1")),
        ("ipv6 nackt in Klammern", dict(pfad="/x?u=[::1]")),
        ("ipv4 kurz im Host-Feld", dict(pfad="/x?url=127.1")),
        ("ipv4 dezimal im Host-Feld", dict(pfad="/x?url=2130706433")),
        ("ipv4 hex im Header-Feld", dict(header=[("X-Callback-Url", "0x7f000001")])),
        ("ipv4 mit Pfad", dict(pfad="/x?url=169.254.169.254/latest/meta-data")),
        ("Authority mit Port, einstufig", dict(methode="POST", body='{"u":"//app:3000/"}', schreibend=True)),
        ("Authority ohne Schema im Query", dict(pfad="/x?u=//localhost/admin")),
        ("Authority mit privatem Host und Port", dict(header=[("X-Foo", "//10.0.0.5:8080/x")])),
        ("Authority mit FQDN und Port", dict(header=[("X-Foo", "//evil.example.com:8080/x")])),
        ("Benutzerangabe in Authority", dict(header=[("X-Foo", "siehe //a@b/x")])),
        ("schema mit einem Schrägstrich", dict(header=[("X-Foo", "xyz:/evil.example.com")])),
        ("bekanntes Schema ohne Schrägstrich", dict(header=[("X-Foo", "http:evil.example.com")])),
        ("ipv6 mit Port und Pfad", dict(header=[("X-Foo", "[::1]:8080/x")])),
        ("Punkt am Ende", dict(header=[("X-Foo", "evil.example.com.:8080/x")])),
        ("Punkt am Ende im Host-Feld", dict(pfad="/x?url=evil.example.com.")),
        ("Benutzerangabe vor fremdem Host", dict(header=[("X-Foo", "siehe //stage.example.com@evil.example.com/x")], host="stage.example.com")),
        ("Host-Feld mit kodiertem Namen", dict(pfad="/x?%75rl=evil.example.com")),
        ("einstufiger Name im Feld mit Suffix _host", dict(methode="POST", body='{"cache_host":"redis"}', schreibend=True)),
        ("host:port, einstufig", dict(header=[("X-Foo", "app:3000")])),
        ("fqdn:port mit Pfad", dict(header=[("X-Foo", "evil.com:8080/p")])),
        ("url im JSON", dict(methode="POST", body='{"u":"https://evil.example.com/x"}', schreibend=True)),
        ("ipv6 in URL im JSON", dict(methode="POST", body='{"u":"http://[::1]:80/"}', schreibend=True)),
        ("fqdn im Host-Feld des JSON", dict(methode="POST", body='{"nested":[{"webhook":"evil.example.com"}]}', schreibend=True)),
        ("fqdn im Host-Feld des Formulars", dict(methode="POST", body="a=1&url=evil.example.com", schreibend=True)),
        ("lokaler Name im Host-Feld", dict(methode="POST", body='{"callback":"localhost"}', schreibend=True)),
        ("einstufiger Name im strengen Host-Feld", dict(methode="POST", body='{"host":"app"}', schreibend=True)),
        ("Host-Feld mit Suffix", dict(pfad="/x?avatar_url=evil.example.com")),
        ("Host-Feld in camelCase", dict(methode="POST", body='{"callbackURL":"evil.example.com"}', schreibend=True)),
        ("strenges Host-Feld in camelCase", dict(methode="POST", body='{"cacheHost":"redis"}', schreibend=True)),
        ("strenges Host-Feld hostname", dict(methode="POST", body='{"hostname":"redis"}', schreibend=True)),
        ("Host-Feld in Liste ohne eigenen Namen", dict(methode="POST", body='{"url":["evil.example.com"]}', schreibend=True)),
        ("Domain-Feld, einstufig", dict(methode="POST", body='{"domain":"intranet"}', schreibend=True)),
        ("Endung .md im Host-Feld", dict(pfad="/x?url=evil.md")),
        ("privater Host mit Port ohne Host-Feld", dict(header=[("X-Foo", "10.0.0.5:8080")])),
        ("fqdn mit Pfad ohne Host-Feld", dict(header=[("X-Foo", "evil.example.com/x")])),
        ("Authority mit drei Schrägstrichen", dict(pfad="/x?u=///evil.example.com")),
        ("Schema in Großbuchstaben", dict(header=[("X-Foo", "HTTP:evil.example.com")])),
        ("führender Leerraum im Wert", dict(header=[("X-Foo", "  evil.example.com:8080/p")])),
        ("// später im Query schaltet (c) nicht ab", dict(header=[("X-Foo", "evil.example.com:8080/?a=//")])),
        ("URL unter .invalid später im Query schaltet (c) nicht ab", dict(header=[("X-Foo", "evil.example.com:8080/p?r=http://x.invalid")])),
        ("// später im Query schaltet (d) nicht ab", dict(pfad="/x?host=evil.example.com?a=//")),
        ("// später im Wert, ipv4 mit Pfad im Feld", dict(methode="POST", body='{"url":"169.254.169.254/latest/meta-data/?x=//"}', schreibend=True)),
        ("Host-Feld in camelCase nach Ziffer", dict(methode="POST", body='{"s3Url":"evil.example.com"}', schreibend=True)),
        ("tief verschachteltes JSON", dict(methode="POST", body='{"a":' * 3000 + '{"url":"evil.example.com"}' + "}" * 3000, schreibend=True)),
        ("%2E-kodiert", dict(pfad="/x?url=evil%2Eexample%2Ecom")),
        ("doppelt kodiert", dict(pfad="/x?q=127%252E0%252E0%252E1")),
        ("JSON-escaped", dict(methode="POST", body='{"u":"\\u0068ttp:\\/\\/evil.example.com"}', schreibend=True)),
        ("E-Mail außer example.invalid", dict(pfad="/x?mail=x@evil.example.com")),
        ("E-Mail-Liste", dict(header=[("To", "a@example.invalid;b@evil.example.com")])),
        ("E-Mail-Liste mit Anzeigename", dict(header=[("To", "a@example.invalid, Max <m@evil.example.com>")])),
        ("Origin mit fremdem Host", dict(header=[("Origin", "https://evil.example.com")], host="stage.example.com")),
        ("Origin mit Köder vor dem Zielhost", dict(header=[("Origin", "https://stage.example.com@evil.example.com")], host="stage.example.com")),
        ("lange Ziffernfolge im strengen Host-Feld", dict(pfad="/x?host=" + "9" * 5000)),
        ("Host-Feld mit Suffix uri", dict(pfad="/x?callbackUri=evil.example.com")),
        ("strenges Host-Feld hostName", dict(methode="POST", body='{"hostName":"redis"}', schreibend=True)),
        ("Host-Feld webHook", dict(methode="POST", body='{"webHook":"evil.example.com"}', schreibend=True)),
        ("lange Ganzzahl im JSON verbirgt das Host-Feld nicht", dict(methode="POST", body='{"host":"redis","n":' + "9" * 5000 + "}", schreibend=True)),
        ("Ganzzahl im Host-Feld", dict(methode="POST", body='{"url":2130706433}', schreibend=True)),
        ("Dezimalzahl im Host-Feld", dict(methode="POST", body='{"url":127.1}', schreibend=True)),
        ("doppelter Schlüssel: der erste Wert zählt auch", dict(methode="POST", body='{"url":"evil.example.com","url":"/ok"}', schreibend=True)),
        ("Backslash vor dem Host im Host-Feld", dict(methode="POST", body='{"url":"\\\\evil.example.com:8080/p"}', schreibend=True)),
        ("Backslash vor dem Host im strengen Host-Feld", dict(methode="POST", body='{"hostname":"\\\\redis"}', schreibend=True)),
    ]
    for ort, kw in treffer:
        assert abgelehnt(pruefen(**kw), "Netzziel"), ort
    erlaubt = [
        ("Dateiname im Pfad", dict(pfad="/a/b.min.js")),
        ("Source-Map", dict(pfad="/static/js/main.4f3a.js.map")),
        ("Zahl im Pfad", dict(pfad="/users/1001")),
        ("Zeitstempel als Zahl", dict(pfad="/x?ts=1733011200")),
        ("Zeitstempel mit Uhrzeit", dict(pfad="/x?at=2026-12-01T10:30")),
        ("Doppelpunkt mit Wort im Query", dict(pfad="/x?q=status:open&sort=name:asc")),
        ("Preis im Query", dict(pfad="/x?price=0.99")),
        ("Datum mit Punkten", dict(pfad="/x?d=01.12.2026")),
        ("Version", dict(pfad="/x?version=10.0.1")),
        ("Sortierung wort.wort", dict(pfad="/x?sort=created.desc")),
        ("Benutzername mit Punkt im JSON", dict(methode="POST", body='{"username":"john.doe"}', schreibend=True)),
        ("Dateiname im Query", dict(pfad="/x?file=report.docx")),
        ("Feld address mit Wort", dict(methode="POST", body='{"address":"Hauptstrasse"}', schreibend=True)),
        ("Cursor im Feld next", dict(pfad="/x?next=abc123")),
        ("Zahl im Feld next", dict(pfad="/x?next=12345")),
        ("Zahl über 2^32 im Feld next", dict(pfad="/x?next=99999999999")),
        ("Pfad im Feld redirect", dict(pfad="/x?redirect=/app/login")),
        ("Text im strengen Host-Feld", dict(methode="POST", body='{"server":"my web server"}', schreibend=True)),
        ("Dateiname im Feld src", dict(pfad="/x?src=logo.png")),
        ("Dateiname mit Query im Wert", dict(pfad="/x?f=app.js?v=3")),
        ("Uhrzeit nackt im Header", dict(header=[("X-Foo", "10:30")])),
        ("Base64 mit //", dict(methode="POST", body='{"d":"QUJDRA//xyz"}', schreibend=True)),
        ("lange Ziffernfolge im Query", dict(pfad="/x?ts=" + "9" * 5000)),
        ("Zahlen im JSON-Body", dict(methode="POST", body='{"qty":3,"id":2130706433,"price":1.5}', schreibend=True)),
        ("Token wie ein Hostname im Header", dict(header=[("X-Token", JWT_WERT)])),
        ("E-Mail example.invalid", dict(pfad="/x?email=x@example.invalid")),
        ("URL unter .invalid im Host-Feld", dict(methode="POST", body='{"host":"https://example.invalid/x"}', schreibend=True)),
        ("Origin example.invalid", dict(header=[("Origin", "https://example.invalid")])),
        ("Origin example.invalid mit Port", dict(header=[("Origin", "https://example.invalid:8443")])),
        ("Referer Zielhost", dict(header=[("Referer", "https://stage.example.com/seite")], host="stage.example.com")),
        ("Zielhost im Host-Feld", dict(pfad="/x?url=stage.example.com", host="stage.example.com")),
        ("Platzhalter vor dem Ersetzen", dict(header=[("X-Api-Key", "<ZUGANG:a.b.de>")],
                                              zugaenge=[{"name": "a.b.de", "header_name": "X-Api-Key", "header_wert": WERT}])),
    ]
    for ort, kw in erlaubt:
        assert pruefen(**kw) is None, ort

    def kaputt(*_):
        raise RuntimeError("unerwartet")
    monkeypatch.setattr(staging, "_netzziel", kaputt)
    assert abgelehnt(pruefen(), "nicht möglich")
    monkeypatch.undo()

    def zu_tief(*_, **__):
        raise RecursionError   # ältere Python-Versionen (3.11) brechen bei tief verschachteltem JSON hier ab; der Body darf dann nicht als Text durchgehen
    monkeypatch.setattr(staging.json, "loads", zu_tief)
    assert abgelehnt(pruefen(methode="POST", body='{"a":{"url":"evil.example.com"}}', schreibend=True), "nicht möglich")


def test_override_und_methoden_ohne_schreibend():
    """Spec § 4.8 Nr. 5, § 4.9 Nr. 4. Laufzeitfehler: Ohne Freigabe `schreibend` ändert der Agent Daten der Kundeninstanz, direkt (POST/PUT/PATCH/DELETE) oder über einen GET mit
    Methoden-Override (Header, `_method`/`__method` in Query und Body, auch kodiert); mit Freigabe dürfen ändernde Methoden dagegen nicht blockiert sein (sonst ist `schreibend` wirkungslos)."""
    for methode in ("POST", "PUT", "PATCH", "DELETE"):
        assert abgelehnt(pruefen(methode=methode), "Methode"), methode
    for methode in ("GET", "HEAD", "OPTIONS"):
        assert pruefen(methode=methode) is None, methode
    for kw in (dict(header=[("X-HTTP-Method-Override", "DELETE")]), dict(header=[("x-method-override", "PUT")]), dict(header=[("X-HTTP-Method", "PATCH")]),
               dict(header=[("X_HTTP_Method_Override", "DELETE")]), dict(pfad="/x?_METHOD=DELETE"), dict(pfad="/x?a=1&%5F%5Fmethod=PUT"),
               dict(body='{"_method":"DELETE"}'), dict(body="a=1&__method=PUT")):
        assert abgelehnt(pruefen(**kw), "Override"), kw
    assert pruefen(pfad="/x?my_method=1", body='{"my_method":"a"}') is None
    for kw in (dict(methode="DELETE"), dict(header=[("X-HTTP-Method-Override", "DELETE")]), dict(pfad="/x?_method=DELETE"), dict(body='{"_method":"DELETE"}')):
        assert pruefen(schreibend=True, **kw) is None, kw


def test_platzhalter_nur_im_eigenen_header():
    """Spec § 4.9 Nr. 5. Laufzeitfehler: Ein Zugangswert landet über `<ZUGANG:name>` in einem fremden Header, im Pfad (Zugriffsprotokoll der Instanz) oder im Body (von der App gespiegelt),
    oder ein unbekannter Name geht unersetzt hinaus; und die Prüfung nach dem Ersetzen sperrt ein Token, das wie ein Hostname aussieht (Reihenfolge: erst prüfen, dann ersetzen)."""
    eigener = [("x-api-key", "<ZUGANG:admin>"), ("Accept", "text/html")]
    assert pruefen(header=eigener) is None
    ersetzt = staging.platzhalter_ersetzen(eigener, eintrag())
    assert ersetzt == [("x-api-key", WERT), ("Accept", "text/html")]
    assert staging.platzhalter_ersetzen([("X-Api-Key", "Bearer <ZUGANG:admin>")], eintrag()) == [("X-Api-Key", f"Bearer {WERT}")]
    jwt = eintrag(zugaenge=[{"name": "admin", "header_name": "X-Api-Key", "header_wert": JWT_WERT}])
    assert staging.platzhalter_ersetzen(eigener, jwt) == [("x-api-key", JWT_WERT), ("Accept", "text/html")]
    for header in ([("X-Other", "<ZUGANG:admin>")], [("X-Api-Key", "<ZUGANG:unbekannt>")], [("X-Api-Key", "<ZUGANG:admin>"), ("Cookie", "s=<ZUGANG:admin>")]):
        assert abgelehnt(staging.platzhalter_ersetzen(header, eintrag()), "Platzhalter"), header
        assert abgelehnt(pruefen(header=header), "Platzhalter"), header
    for kw in (dict(pfad="/x?t=<ZUGANG:admin>"), dict(pfad="/x?t=%3CZUGANG%3Aadmin%3E"), dict(methode="POST", body='{"k":"<ZUGANG:admin>"}', schreibend=True)):
        ergebnis = pruefen(**kw)
        assert abgelehnt(ergebnis, "Platzhalter"), kw
        assert WERT not in ergebnis.text


def test_verbotene_header_abgelehnt():
    """Spec § 4.8 Nr. 5 (Plan M4). Laufzeitfehler: Der Agent wählt per `Host`, `X-Forwarded-Host`, `Forwarded` & Co. einen anderen virtuellen Host oder Pfad am selben Eingang und umgeht
    damit die Erlaubtliste (auch mit Freigabe `schreibend`); Groß-/Kleinschreibung des Namens ändert daran nichts."""
    for name in ("Host", "host", "X-Host", "X-Forwarded-Host", "X_Forwarded_Host", "X-Forwarded-Server", "X-Forwarded-For", "Forwarded", "X-Original-URL", "X-Rewrite-URL"):
        assert abgelehnt(pruefen(header=[(name, "admin")]), "Header"), name
        assert abgelehnt(pruefen(header=[(name, "admin")], schreibend=True), "Header"), name
    assert pruefen(header=[("X-Request-Id", "1"), ("Accept", "*/*"), ("Cookie", "a=b")]) is None


# ------------------------------------------------------------------------------------ Task 2b: Client und Container-Aufruf

LOOPBACK_VARIABLE = "SECURITY_AUDIT_STAGING_TEST_LOOPBACK"
LAUF = "0a1b2c3d"
node_fehlt = pytest.mark.skipif(shutil.which("node") is None, reason="node fehlt")

FAKE_DOCKER = """#!{python}
import json, os, sys
argv = sys.argv[1:]
with open(os.environ["FAKE_DOCKER_LOG"], "a") as f:
    f.write(json.dumps({{"argv": argv, "env": dict(os.environ)}}) + "\\n")
if argv[:1] != ["run"]:
    sys.exit(0)
bild = next(i for i, a in enumerate(argv) if a.startswith("node:22-slim@sha256:"))
os.environ["SECURITY_AUDIT_STAGING_TEST_LOOPBACK"] = json.load(open(os.environ["FAKE_DOCKER_CONFIG"]))["loopback"]
os.execvp("node", ["node", *argv[bild + 2:]])
"""


class LokalerServer:
    """HTTP-Server auf 127.0.0.1 (freier Port) in einem Thread; merkt sich jede Anfrage. `/weiter` leitet um, `/gross` liefert 10000 Bytes, `/esc` einen Steuerzeichen-Body."""

    def __init__(self):
        self.anfragen = []
        server = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def _antwort(self):
                laenge = int(self.headers.get("content-length") or 0)
                server.anfragen.append({"methode": self.command, "pfad": self.path, "header": {k.lower(): v for k, v in self.headers.items()}, "body": self.rfile.read(laenge).decode()})
                status, header, body = 200, [], b"hallo"
                if self.path.startswith("/weiter"):
                    status, header = 302, [("Location", "https://elsewhere.invalid/ziel")]
                elif self.path.startswith("/gross"):
                    body = b"x" * 10000
                elif self.path.startswith("/esc"):
                    body = b"a\x1b[31mrot\x00b"
                self.send_response(status)
                for k, v in header:
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_POST = _antwort

            def log_message(self, *args):
                pass

        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.http.server_address[1]
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()

    def beenden(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join(timeout=10)


class Umgebung:
    def __init__(self, tmp_path, monkeypatch, takt=False):
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        self.log = tmp_path / "docker.log"
        self.log.write_text("")
        self.server = LokalerServer()
        fake = self.bin / "docker"
        fake.write_text(FAKE_DOCKER.format(python=sys.executable))
        fake.chmod(0o755)
        config = tmp_path / "docker.json"
        config.write_text(json.dumps({"loopback": f"127.0.0.1:{self.server.port}"}))
        (tmp_path / "home").mkdir()
        (tmp_path / "tmp").mkdir()
        for name in list(os.environ):
            if name.startswith(("CLAUDE", "ANTHROPIC", "DOCKER", "NODE_", "SECURITY_AUDIT")):
                monkeypatch.delenv(name)
        monkeypatch.setenv("PATH", f"{self.bin}:{os.path.dirname(shutil.which('node') or '/usr/bin/node')}:/usr/bin:/bin")
        monkeypatch.setenv("HOME", str(tmp_path / "home"))
        monkeypatch.setenv("TMPDIR", str(tmp_path / "tmp"))
        monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "tmp"))     # `gettempdir()` merkt sich den ersten Wert; die Takt-Datei gehört ins Test-Temp
        if not takt:
            monkeypatch.setattr(staging, "TAKT_SCHLAF", 0.0)
        monkeypatch.setenv("FAKE_DOCKER_LOG", str(self.log))
        monkeypatch.setenv("FAKE_DOCKER_CONFIG", str(config))

    def docker_aufrufe(self):
        return [json.loads(z) for z in self.log.read_text().splitlines()]

    def anfrage(self, methode="GET", pfad="/ok", header=(), body="", host=ZIELHOST, schema="http", port=80, frist=30, **kw):
        e = ziele.Eintrag(host, schema, port, datetime.date(2026, 12, 31), [], True, None)
        return staging.anfrage(e, methode, pfad, list(header), body, LAUF, frist, **kw)


@pytest.fixture
def umg(tmp_path, monkeypatch):
    u = Umgebung(tmp_path, monkeypatch)
    yield u
    u.server.beenden()


@pytest.fixture
def umg_takt(tmp_path, monkeypatch):
    """Wie `umg`, aber mit dem echten Takt-Schlaf (0,5 s)."""
    u = Umgebung(tmp_path, monkeypatch, takt=True)
    yield u
    u.server.beenden()


@node_fehlt
def test_client_argv_mit_host_node(umg, monkeypatch):
    """Spec § 4.9 Nr. 2 (Pflichttest, M2, M9). Laufzeitfehler: Die argv, die `staging.py` an `docker run` gibt, stimmt nicht mit dem überein, was Node versteht (`-e`-Argument, `--input-type=module`, Client als
    Text statt Pfad) und der Client läuft im Container nie; Host, Port oder Zugangswert stehen in argv (sichtbar in `ps`) statt per stdin; die Umgebung des docker-Aufrufs trägt `CLAUDE_CODE_*`,
    `ANTHROPIC_*` oder `NODE_TLS_REJECT_UNAUTHORIZED` (Token der CLI erreicht den Container, TLS-Prüfung aus); die Ausgabe weicht vom Format von `poc.py anfrage` ab (Header, Kürzung auf 4096 Bytes,
    Steuerzeichen), sodass `pentest_mcp` sie falsch maskiert oder dem Modell Escape-Folgen des Kunden durchreicht; `host_ok` fehlt trotz bestätigtem Host; der Container läuft ohne `--log-driver none` (Review R1-6: die rohe Antwort der Staging-App, mit `Location`-Host oder zurückgespiegeltem Zugang, ginge an den
    Log-Treiber des Daemons und bliebe bei global gesetztem journald, syslog oder Remote-Treiber dauerhaft liegen)."""
    import pentest_mcp
    for name, wert in (("CLAUDE_CODE_OAUTH_TOKEN", "token-1"), ("ANTHROPIC_API_KEY", "key-1"), ("NODE_TLS_REJECT_UNAUTHORIZED", "0"), ("NODE_EXTRA_CA_CERTS", "/x.pem")):
        monkeypatch.setenv(name, wert)
    exit_, ausgabe, host_ok = umg.anfrage(header=[("X-Api-Key", WERT), ("Accept", "text/html")], pfad="/ok?x=1")
    text = ausgabe.decode()
    assert exit_ == 0 and host_ok is True, text
    assert text.startswith("status: 200\n") and text.endswith("body:\nhallo\n"), text
    assert "header: content-length: 5" in text
    gesehen = umg.server.anfragen
    assert len(gesehen) == 1 and gesehen[0]["methode"] == "GET" and gesehen[0]["pfad"] == "/ok?x=1"
    assert gesehen[0]["header"]["x-api-key"] == WERT
    exit_, ausgabe, host_ok = umg.anfrage(methode="POST", pfad="/ok", body='{"k":"ä"}', header=[("Content-Type", "application/json")])
    assert exit_ == 0 and host_ok is True
    assert umg.server.anfragen[1]["methode"] == "POST" and umg.server.anfragen[1]["body"] == '{"k":"ä"}'
    exit_, ausgabe, _ = umg.anfrage(pfad="/gross")
    zeilen = ausgabe.decode().split("\n")
    assert exit_ == 0 and pentest_mcp.GEKUERZT_ZEILE in zeilen and zeilen[zeilen.index(pentest_mcp.GEKUERZT_ZEILE) + 1] == "x" * 4096
    exit_, ausgabe, _ = umg.anfrage(pfad="/esc")
    assert exit_ == 0 and ausgabe.decode().endswith("body:\na\\x1b[31mrot\\x00b\n"), ausgabe
    aufrufe = umg.docker_aufrufe()
    assert len(aufrufe) == 4
    client = open(os.path.join(HIER, "..", "docker", "staging-anfrage.mjs"), encoding="utf-8").read()
    namen = set()
    for a in aufrufe:
        argv = a["argv"]
        name = argv[argv.index("--name") + 1]
        namen.add(name)
        assert argv[:2] == ["run", "-i"] and re.fullmatch(rf"security-audit-{LAUF}-staging-[0-9a-f]{{6}}", name), name
        assert not any(ZIELHOST in x or WERT in x for x in argv)          # auch der Containername nennt weder Host noch Zugang
        argv[argv.index("--name") + 1] = "NAME"
        assert argv == ["run", "-i", "--rm", "--pull", "never", "--user", "node", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--memory", "256m", "--pids-limit", "64",
                        "--log-driver", "none", "--read-only", "--tmpfs", "/tmp", "--name", "NAME", staging.IMAGE, "node", "--input-type=module", "-e", client], argv
        assert not [k for k in a["env"] if k.startswith(("CLAUDE", "ANTHROPIC", "NODE_TLS", "NODE_EXTRA", LOOPBACK_VARIABLE))], sorted(a["env"])
        assert a["env"]["PATH"] == os.environ["PATH"] and a["env"]["HOME"] == os.environ["HOME"]
    assert len(namen) == len(aufrufe)     # je Aufruf ein eigener Name (sonst kollidieren parallele Container)
    assert staging.IMAGE.startswith("node:22-slim@sha256:") and len(staging.IMAGE.split("sha256:")[1]) == 64


@node_fehlt
def test_redirect_nicht_verfolgt(umg):
    """TF3-D3. Laufzeitfehler: Der Client folgt einer Weiterleitung der Staging-Instanz auf einen anderen Host und schickt Zugangs-Header (oder den Request) an dieses Ziel; erwartet werden Status 302 und
    `location` in der Ausgabe und genau ein Request."""
    exit_, ausgabe, host_ok = umg.anfrage(pfad="/weiter", header=[("X-Api-Key", WERT)])
    text = ausgabe.decode()
    assert exit_ == 0 and host_ok is True and text.startswith("status: 302\n") and "header: location: https://elsewhere.invalid/ziel\n" in text, text
    assert [a["pfad"] for a in umg.server.anfragen] == ["/weiter"]


@node_fehlt
def test_standardport_443_80(umg):
    """Plan N7. Laufzeitfehler: Der Client vergleicht den Port der gebauten URL (`URL.port` ist bei Standardport leer) mit dem Port des Eintrags und lehnt `https://x.invalid` (443) und `http://x.invalid` (80)
    als fremden Host/Port mit Exit 2 ab; jede Staging-Instanz auf dem Standardport wäre dann unerreichbar. Das Test-Ziel ist ein Klartext-Server: http/80 liefert 200, https/443 scheitert erst im Handshake (Exit 1)."""
    exit_, ausgabe, host_ok = umg.anfrage(host="x.invalid", schema="http", port=80, pfad="/ok")
    assert exit_ == 0 and host_ok is True and ausgabe.decode().startswith("status: 200\n")
    exit_, _, host_ok = umg.anfrage(host="x.invalid", schema="https", port=443, pfad="/ok")
    assert exit_ == 1 and host_ok is True


@node_fehlt
def test_client_kein_request_bei_fremdem_host(umg):
    """Zweite Linie hinter `anfrage_pruefen` (Plan N7). Laufzeitfehler: Der Client schickt einen Request, obwohl Pfad (`//host`, `http://host`, Benutzerangabe, Backslash), Header (`Host`) oder die gebaute URL
    (Benutzerangabe oder Pfad im Host des Eintrags: die URL zeigt auf einen anderen Host als freigegeben) auf einen anderen Host zeigen; erwartet werden Exit 2, `host_ok` falsch und kein Request am Server.
    Die Gegenprobe (normaler Request kommt an) belegt, dass der Test den Server wirklich erreicht."""
    assert umg.anfrage()[0] == 0 and len(umg.server.anfragen) == 1
    for kw in (dict(pfad="//evil.invalid/x"), dict(pfad="http://evil.invalid/x"), dict(pfad="/x@evil.invalid"), dict(pfad="/x?u=http://evil.invalid"), dict(pfad="/x\\evil.invalid"),
               dict(header=[("Host", "evil.invalid")]), dict(header=[("hOsT", "evil.invalid")]), dict(host="good.invalid:443@evil.invalid"), dict(host="evil.invalid/x")):
        exit_, _, host_ok = umg.anfrage(**kw)
        assert exit_ == 2 and host_ok is False, kw
    assert len(umg.server.anfragen) == 1


FAKE_DOCKER_FEHLER = """#!{python}
import json, os, sys, time
argv = sys.argv[1:]
with open(os.environ["FAKE_DOCKER_LOG"], "a") as f:
    f.write(json.dumps({{"argv": argv}}) + "\\n")
if argv[:1] == ["run"]:
    config = json.load(open(os.environ["FAKE_DOCKER_CONFIG"]))
    time.sleep(config["schlaf"])
    sys.exit(config["exit"])
"""


def test_anfrage_fehlerpfade_frist_docker_exit(umg, tmp_path, monkeypatch):
    """Plan N7 (Exit-Codes 1 und 5). Laufzeitfehler: Nach Fristablauf läuft `docker run` weiter und der Container bleibt stehen (kein Kill, kein `docker rm -f`), oder die Frist des Aufrufers über 45 s wird nicht
    gekappt; ein Exit von `docker` außerhalb von 0/1/2 (125 Daemon/Image fehlt, 137 OOM) wird unverändert durchgereicht, und fehlendes `docker` wirft eine Ausnahme statt Exit 5, sodass der Aufrufer (4a)
    undefinierte Exit-Codes bekommt; `host_ok` bleibt in allen drei Fällen falsch."""
    import time
    fake = umg.bin / "docker"
    fake.write_text(FAKE_DOCKER_FEHLER.format(python=sys.executable))
    config = tmp_path / "docker.json"
    monkeypatch.setenv("FAKE_DOCKER_CONFIG", str(config))
    monkeypatch.setattr(staging, "CONTAINER_FRIST", 1)
    config.write_text(json.dumps({"schlaf": 20, "exit": 0}))
    start = time.monotonic()
    assert umg.anfrage(frist=600) == (1, b"", False)                      # Frist 600 s des Aufrufers wird auf CONTAINER_FRIST gekappt
    assert time.monotonic() - start < 8                                   # `docker run` wurde beendet (sonst wartet der Aufruf auf das Ende des Fake)
    run, rm = umg.docker_aufrufe()
    assert run["argv"][0] == "run" and rm["argv"] == ["rm", "-f", run["argv"][run["argv"].index("--name") + 1]]
    for code in (125, 137):
        config.write_text(json.dumps({"schlaf": 0, "exit": code}))
        assert umg.anfrage(frist=30) == (5, b"", False), code
    monkeypatch.setenv("PATH", str(tmp_path / "ohne-docker"))
    assert umg.anfrage(frist=30) == (5, b"", False)


# ------------------------------------------------------------------------------------ Task 2c: Takt je Host

FAKE_DOCKER_START = """#!{python}
import json, os, sys, time
with open(os.environ["FAKE_DOCKER_LOG"], "a") as f:
    f.write(json.dumps({{"argv": sys.argv[1:], "t": time.monotonic_ns()}}) + "\\n")
"""

# Hilfsprozess für `test_takt_wartet_auf_gehaltene_sperre`: schreibt „bereit“ und fordert den Takt an. `time.sleep` ist durch einen Rekorder ersetzt: Aufrufe mit `s >= 0.1` sind der Takt-Schlaf unter der Sperre
# (die Abfrage zwischen zwei Sperrversuchen schläft `TAKT_ABFRAGE` = 0,02 s). Beim Eintritt in den Schlaf hält der Prozess die Sperre; der Rekorder hält fest, ob „freigegeben“ existiert und ob ein anderer
# Hilfsprozess gerade im Schlaf ist (`ein-<nr>` ohne `aus-<nr>`). Nur Reihenfolge der Marker, kein Zeitvergleich.
TAKT_HILFSPROZESS = """
import datetime, glob, json, os, sys, time
sys.path.insert(0, sys.argv[1])
import staging, ziele
marker, nr, host = sys.argv[2], sys.argv[3], sys.argv[4]
e = ziele.Eintrag(host, "https", 443, datetime.date(2026, 12, 31), [], False, None)
echt = time.sleep
befund = {"eintritte": 0, "freigegeben": None, "parallel": None}
def schlaf(s):
    if s < 0.1:
        return echt(s)
    befund["eintritte"] += 1
    befund["freigegeben"] = os.path.exists(os.path.join(marker, "freigegeben"))
    open(os.path.join(marker, "ein-" + nr), "w").close()
    befund["parallel"] = len(glob.glob(os.path.join(marker, "ein-*"))) - 1 - len(glob.glob(os.path.join(marker, "aus-*")))
    echt(s)
    open(os.path.join(marker, "aus-" + nr), "w").close()
time.sleep = schlaf
open(os.path.join(marker, "bereit-" + nr), "w").close()
ablehnung = staging.takt_abwarten(e, frist_s=25)
befund["takt"] = ablehnung is None
print(json.dumps(befund))
"""


def takt_datei(host):
    """Takt-Datei nach Spec § 4.9 Nr. 10, unabhängig von `staging.py` berechnet (der Host steht nie im Namen)."""
    return os.path.join(tempfile.gettempdir(), f"security-audit-staging-{hashlib.sha256(host.encode()).hexdigest()[:16]}.takt")


def takt_halten(host):
    """Der Test hält die Sperre der Takt-Datei selbst; Rückgabe ist der offene Deskriptor (schließen gibt frei)."""
    fd = os.open(takt_datei(host), os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BaseException:
        os.close(fd)
        raise
    return fd


def fake_docker_start(umg):
    fake = umg.bin / "docker"
    fake.write_text(FAKE_DOCKER_START.format(python=sys.executable))
    fake.chmod(0o755)


def warte_auf(bedingung, sekunden):
    """Fragt die Bedingung alle 10 ms ab, höchstens `sekunden`; wahr, sobald sie gilt."""
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        if bedingung():
            return True
        time.sleep(0.01)
    return bedingung()


def test_takt_zehn_requests_mindestens_4_5_s(umg_takt):
    """TF3-D4. Laufzeitfehler: Der Takt greift nicht (Aufruf fehlt in `anfrage`, Schlaf unter der Sperre entfällt oder ist zu kurz, die Takt-Datei wird nicht angelegt) und der Agent feuert ungebremst auf
    die Staging-Instanz des Kunden: 10 `anfrage`-Aufrufe in schneller Folge starten ihren Container (Fake-`docker`, Startzeit mit `time.monotonic_ns()`, auf Linux und macOS systemweit gleich) mit
    mindestens 0,5 s Abstand; vom ersten bis zum letzten Start vergehen mindestens 4,5 s."""
    fake_docker_start(umg_takt)
    for _ in range(10):
        assert umg_takt.anfrage()[0] == 0
    zeiten = [a["t"] for a in umg_takt.docker_aufrufe()]
    assert len(zeiten) == 10
    abstaende = [(b - a) / 1e9 for a, b in zip(zeiten, zeiten[1:])]
    assert min(abstaende) >= 0.5, abstaende
    assert (zeiten[-1] - zeiten[0]) / 1e9 >= 4.5, abstaende


def test_takt_wartet_auf_gehaltene_sperre(umg_takt, tmp_path):
    """Review Focus 1/5. Laufzeitfehler: Der Takt sperrt nicht prozessübergreifend (kein `flock`, falscher Dateiname oder Host im Namen, Sperre nicht exklusiv, eine gehaltene Sperre wird nach dem ersten
    Fehlversuch übergangen, der Schlaf liegt nach der Freigabe statt darunter): zwei MCP-Server oder Läufe gegen denselben Host nehmen sich den Takt nicht ab und feuern gleichzeitig. Der Test hält die Sperre
    der Takt-Datei selbst und startet 3 eigene Hilfsprozesse. Rein über die Reihenfolge von Marker-Dateien, ohne Wartefenster und ohne Zeitvergleich: jeder schreibt „bereit“, der Test wartet auf alle drei,
    schreibt **erst unmittelbar vor dem Freigeben** „freigegeben“ und gibt frei. Im Hilfsprozess ist `time.sleep` ein Rekorder; der Takt-Schlaf (Aufruf mit `s >= 0.1`) ist der Moment, in dem der Prozess die Sperre
    hält. Dort prüft er (a) existiert „freigegeben“, (b) ist kein anderer Hilfsprozess im Schlaf (`ein-*` minus `aus-*`). Erwartet je Hilfsprozess: ein Eintritt in den Schlaf, „freigegeben“ gesehen, kein
    anderer im Schlaf, Takt erhalten."""
    marker = tmp_path / "marker"
    marker.mkdir()
    kinder = []
    fd = takt_halten(ZIELHOST)
    try:
        for nr in range(3):
            kinder.append(subprocess.Popen([sys.executable, "-I", "-c", TAKT_HILFSPROZESS, HIER, str(marker), str(nr), ZIELHOST], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
        assert warte_auf(lambda: len(list(marker.glob("bereit-*"))) == 3, 30), "Hilfsprozesse nicht bereit"
        (marker / "freigegeben").write_text("x")
        os.close(fd)                                   # gibt die Sperre frei
        fd = None
        ergebnisse = []
        for k in kinder:
            out, err = k.communicate(timeout=30)
            assert k.returncode == 0, err
            ergebnisse.append(json.loads(out))
    finally:
        if fd is not None:
            os.close(fd)
        for k in kinder:
            if k.poll() is None:
                k.kill()                               # nur die eigenen Kinder
                k.wait()
    assert ergebnisse == [{"eintritte": 1, "freigegeben": True, "parallel": 0, "takt": True}] * 3, ergebnisse


def test_takt_sperrfrist_30s_ergibt_ablehnung(umg_takt):
    """Plan N2/M9. Laufzeitfehler: Nach Ablauf der Sperrfrist (Standard 30 s, hier per `takt_frist_s=0.5`) läuft der Request trotzdem, oder die Frist wird ignoriert (Warten bis 30 s statt 0,5 s; der Aufruf läuft
    deshalb in einem Thread mit harter Obergrenze von 10 s, damit der Test rot wird statt zu hängen) oder gar nicht abgewartet (sofortige Ablehnung beim ersten Fehlversuch, dann wartet der Takt nie auf andere
    Aufrufer). Erwartet: Der Test hält die Sperre; `anfrage` wartet mindestens die Frist ab und gibt die Ablehnung „Takt-Sperre nicht erhalten“ zurück, Exit 1, `host_ok` falsch, und der Fake-`docker` sah
    keinen Aufruf. Gegenprobe: nach der Freigabe läuft der nächste Aufruf normal (der Fake ist nicht untauglich)."""
    fake_docker_start(umg_takt)
    fd = takt_halten(ZIELHOST)
    ergebnis = []
    aufruf = threading.Thread(target=lambda: ergebnis.append(umg_takt.anfrage(takt_frist_s=0.5)), daemon=True)
    try:
        start = time.monotonic()
        aufruf.start()
        aufruf.join(10)
        dauer = time.monotonic() - start
        haengt = aufruf.is_alive()
    finally:
        os.close(fd)                                   # gibt die Sperre frei; ein hängender Aufruf läuft damit zu Ende
        aufruf.join(10)
    assert not haengt, "Takt wartet länger als 10 s trotz takt_frist_s=0.5"
    assert ergebnis == [(1, "Anfrage abgelehnt: Takt-Sperre nicht erhalten".encode("utf-8"), False)]
    assert dauer >= 0.5, dauer
    assert umg_takt.docker_aufrufe() == []
    assert umg_takt.anfrage()[0] == 0
    assert len(umg_takt.docker_aufrufe()) == 1


def test_takt_datei_fifo_oder_link_ergibt_ablehnung(tmp_path, monkeypatch):
    """Review Fix-Runde 2. Laufzeitfehler: Liegt am Takt-Pfad (gemeinsames `/tmp` unter Linux) eine FIFO, blockiert `open` ohne `O_NONBLOCK` für immer, bevor eine Frist greift, und die Staging-Anfrage hängt
    unbegrenzt; ein Link am Takt-Pfad (ins Leere oder auf eine fremde Datei) wird ohne `O_NOFOLLOW` verfolgt (Takt-Datei wird angelegt oder die Datei hinter dem Link bekommt die Rechte 0600). Erwartet je Fall:
    `_takt_datei_oeffnen` gibt `None` zurück (die Prüfung auf eine normale Datei greift selbst; `flock` auf eine FIFO scheitert unter macOS ohnehin, gelingt aber unter Linux) und `takt_abwarten(frist_s=0.3)`
    kehrt im Daemon-Thread innerhalb von 10 s mit `Ablehnung` zurück (kein Request); die Datei hinter dem Link behält ihre Rechte."""
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    e = ziele.Eintrag(ZIELHOST, "https", 443, datetime.date(2026, 12, 31), [], False, None)
    pfad = takt_datei(ZIELHOST)
    fremd = tmp_path / "fremd"
    fremd.write_text("x")
    fremd.chmod(0o644)
    faelle = {"fifo": lambda: os.mkfifo(pfad, 0o600), "link ins Leere": lambda: os.symlink(str(tmp_path / "gibt-es-nicht"), pfad), "link auf Datei": lambda: os.symlink(str(fremd), pfad)}
    for name, anlegen in faelle.items():
        anlegen()
        ergebnis = []

        def aufrufen():
            fd = staging._takt_datei_oeffnen(e.host)
            if fd is not None:
                os.close(fd)
            ergebnis.append((fd is None, staging.takt_abwarten(e, frist_s=0.3)))

        aufruf = threading.Thread(target=aufrufen, daemon=True)
        aufruf.start()
        aufruf.join(10)
        haengt = aufruf.is_alive()
        if haengt:
            os.close(os.open(pfad, os.O_RDWR | os.O_NONBLOCK))     # gibt einen blockierten `open` der FIFO frei, damit der Thread endet
            aufruf.join(10)
        os.remove(pfad)
        assert not haengt, name
        assert ergebnis == [(True, staging.Ablehnung("Anfrage abgelehnt: Takt-Sperre nicht erhalten"))], name
    assert fremd.stat().st_mode & 0o777 == 0o644
    assert not (tmp_path / "gibt-es-nicht").exists()
