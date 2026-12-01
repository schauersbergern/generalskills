"""Tests für staging.py (Prüfteil, TF3 Task 2a); nur Standardbibliothek, kein Prozess, kein Netz, kein claude, kein Modell.

Aufruf: python3 -m pytest security-audit/scripts/test_staging.py -q
Reine Funktionen: Eingabe sind Methode, Pfad, Header (Liste aus `(Name, Wert)`), Body und ein `ziele.Eintrag`; Ausgabe ist `None` (erlaubt) oder `Ablehnung`. Testhosts liegen unter `.invalid`
(`example.invalid`) oder sind reservierte Beispielnamen; es gibt keinen Request. Jede Ablehnung ist hier ein Laufzeitfehler, der sonst fehlen würde: der Request ginge an die Kundeninstanz.
"""
import os
import sys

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


def test_netzziel_erkennung():
    """SSRF (Spec § 4.9 Nr. 3, Plan N5/M3). Laufzeitfehler: Die App holt auf Zuruf des Agenten eine fremde Adresse ab (IPv4 in jeder Schreibweise, IPv6, host:port, FQDN, URL, auch kodiert)
    und erreicht damit Kundeninfrastruktur; umgekehrt sperrt eine zu grobe Erkennung gewöhnliche Requests (Dateinamen, Zeitstempel, Preise, Platzhalter) und macht Source-Map- und CORS-Tests unmöglich.
    Je Schreibweise ein Fall, je in dem Kontext, den die Regel trifft (ganzer Wert eines Parameters, Headers oder JSON-Strings; Authority)."""
    treffer = [
        ("ipv4 punkt, Query", dict(pfad="/x?target=127.0.0.1")),
        ("ipv4 dezimal, Authority im Body", dict(methode="POST", body='{"u":"//2130706433/x"}', schreibend=True)),
        ("ipv4 hex, Header", dict(header=[("X-Foo", "0x7f000001")])),
        ("ipv4 kurz, Query", dict(pfad="/x?target=127.1")),
        ("ipv4 oktal, Header", dict(header=[("X-Foo", "0177.0.0.1")])),
        ("ipv6, Query", dict(pfad="/x?next=::1")),
        ("ipv6 in URL, Body", dict(methode="POST", body='{"u":"http://[::1]:80/"}', schreibend=True)),
        ("host:port, Header", dict(header=[("X-Foo", "app:3000")])),
        ("ipv4 kurz hex, Header", dict(header=[("X-Foo", "0xa.1")])),
        ("fqdn, Query", dict(pfad="/x?next=evil.com")),
        ("fqdn, JSON-String", dict(methode="POST", body='{"nested":[{"k":"evil.example.com"}]}', schreibend=True)),
        ("url, Header", dict(header=[("X-Foo", "https://evil.example.com/x")])),
        ("Benutzerangabe in Authority", dict(header=[("X-Foo", "siehe //a@b/x")])),
        ("nach @ in Authority", dict(header=[("X-Foo", "//user@evil.example.com")])),
        ("%2E-kodiert, Query", dict(pfad="/x?target=evil%2Eexample%2Ecom")),
        ("doppelt kodiert, Query", dict(pfad="/x?target=127%252E0%252E0%252E1")),
        ("JSON-escaped, Body", dict(methode="POST", body='{"u":"\\u0068ttp:\\/\\/evil.example.com"}', schreibend=True)),
        ("Host-Feld im JSON", dict(methode="POST", body='{"host":"app"}', schreibend=True)),
        ("E-Mail außer example.invalid", dict(pfad="/x?mail=x@evil.example.com")),
        ("Origin mit fremdem Host", dict(header=[("Origin", "https://evil.example.com")], host="stage.example.com")),
        ("Origin mit Köder vor dem Zielhost", dict(header=[("Origin", "https://stage.example.com@evil.example.com")], host="stage.example.com")),
    ]
    for ort, kw in treffer:
        assert abgelehnt(pruefen(**kw), "Netzziel"), ort
    erlaubt = [
        ("Dateiname im Pfad", dict(pfad="/a/b.min.js")),
        ("Source-Map", dict(pfad="/static/js/main.4f3a.js.map")),
        ("Zahl im Pfad", dict(pfad="/users/1001")),
        ("Zeitstempel als Zahl", dict(pfad="/x?ts=1733011200")),
        ("Zeitstempel mit Uhrzeit", dict(pfad="/x?at=2026-12-01T10:30")),
        ("Dezimalzahl im JSON", dict(methode="POST", body='{"p":19.99}', schreibend=True)),
        ("Preis im Query", dict(pfad="/x?p=19.99")),
        ("Dateiname im Query", dict(pfad="/x?file=report.pdf")),
        ("E-Mail example.invalid", dict(pfad="/x?email=x@example.invalid")),
        ("Origin example.invalid", dict(header=[("Origin", "https://example.invalid")])),
        ("Referer Zielhost", dict(header=[("Referer", "https://stage.example.com/seite")], host="stage.example.com")),
        ("Zielhost als Wert", dict(pfad="/x?h=stage.example.com", host="stage.example.com")),
        ("Platzhalter vor dem Ersetzen", dict(header=[("X-Api-Key", "<ZUGANG:a.b.de>")],
                                                  zugaenge=[{"name": "a.b.de", "header_name": "X-Api-Key", "header_wert": WERT}])),
    ]
    for ort, kw in erlaubt:
        assert pruefen(**kw) is None, ort


def test_override_und_methoden_ohne_schreibend():
    """Spec § 4.8 Nr. 5, § 4.9 Nr. 4. Laufzeitfehler: Ohne Freigabe `schreibend` ändert der Agent Daten der Kundeninstanz, direkt (POST/PUT/PATCH/DELETE) oder über einen GET mit
    Methoden-Override (Header, `_method`/`__method` in Query und Body, auch kodiert); mit Freigabe dürfen ändernde Methoden dagegen nicht blockiert sein (sonst ist `schreibend` wirkungslos)."""
    for methode in ("POST", "PUT", "PATCH", "DELETE"):
        assert abgelehnt(pruefen(methode=methode), "Methode"), methode
    for methode in ("GET", "HEAD", "OPTIONS"):
        assert pruefen(methode=methode) is None, methode
    for kw in (dict(header=[("X-HTTP-Method-Override", "DELETE")]), dict(header=[("x-method-override", "PUT")]), dict(header=[("X-HTTP-Method", "PATCH")]),
               dict(pfad="/x?_method=DELETE"), dict(pfad="/x?a=1&%5F%5Fmethod=PUT"),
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
    for name in ("Host", "host", "X-Forwarded-Host", "X-Forwarded-For", "Forwarded", "X-Original-URL", "X-Rewrite-URL"):
        assert abgelehnt(pruefen(header=[(name, "admin")]), "Header"), name
        assert abgelehnt(pruefen(header=[(name, "admin")], schreibend=True), "Header"), name
    assert pruefen(header=[("X-Request-Id", "1"), ("Accept", "*/*"), ("Cookie", "a=b")]) is None
