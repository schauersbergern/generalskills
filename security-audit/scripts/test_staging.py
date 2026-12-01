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

    def zu_tief(*_):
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
