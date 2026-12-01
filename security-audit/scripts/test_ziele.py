"""Tests für ziele.py (Erlaubtliste der Staging-Ziele, TF3); nur Standardbibliothek, kein Prozess, kein Netz, kein claude, kein Modell.

Aufruf: python3 -m pytest security-audit/scripts/test_ziele.py -q
Jeder Test arbeitet mit einem Temp-`HOME` (autouse): die echte `~/.claude/security-audit/ziele.json` wird nie gelesen oder geschrieben. Testhosts liegen unter `.invalid`.
Die Tests prüfen nur, was über `laden`, `eintrag`, `abgelaufen` und `alle_hosts_lesen` sichtbar ist (Dateien als Eingabe, Rückgabewerte als Ausgabe).
"""
import datetime
import json
import os
import shutil
import sys

import pytest

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import ziele  # noqa: E402
from ziele import ZieleFehler  # noqa: E402

HOST = "staging.example.invalid"
HOST2 = "preview.example.invalid"
GEHEIM = "geheim-token-4711"
HEUTE = datetime.date(2026, 12, 1)
EIN_TAG = datetime.timedelta(days=1)


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Temp-`HOME` für jeden Test (Pfad der Liste über `Path.home()`); `HOME` zeigt nie auf das echte Home."""
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    return h


def pfad_der_liste(home):
    """Der Pfad steht hier absichtlich noch einmal wörtlich (unabhängig von der Konstante in `ziele.py`)."""
    return home / ".claude" / "security-audit" / "ziele.json"


def eintrag_dict(**ueber):
    basis = {"host": HOST, "schema": "https", "port": 443, "ablauf": "2026-12-31"}
    basis.update(ueber)
    return basis


def liste_dict(*eintraege):
    return {"version": 1, "ziele": list(eintraege)}


def schreiben(home, inhalt, modus=0o600):
    """Legt die Liste an (Ordner 0700); `inhalt` ist `dict`/`list` (als JSON) oder `bytes`."""
    pfad = pfad_der_liste(home)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.unlink(missing_ok=True)                     # eine frühere Datei mit Modus 400 oder 000 ließe sich sonst nicht überschreiben
    pfad.write_bytes(inhalt if isinstance(inhalt, bytes) else json.dumps(inhalt).encode())
    pfad.chmod(modus)
    return pfad


def laden_ok(home, *eintraege):
    schreiben(home, liste_dict(*eintraege))
    liste = ziele.laden()
    assert not isinstance(liste, ZieleFehler), f"gültige Liste abgelehnt: {liste}"
    return liste


def grund_von(ergebnis):
    return ergebnis.grund if isinstance(ergebnis, ZieleFehler) else None


# ------------------------------------------------------------------------------------ Liste fehlt, kaputt, falsche Rechte, abgelaufen

def test_liste_fehlt_kaputt_rechte_abgelaufen(home, monkeypatch):
    # Gegenprobe zuerst: Eine gültige Liste lädt mit allen Feldern. Ohne sie bestünden alle Ablehnungen unten auch, wenn `laden` immer einen Fehler liefe.
    liste = laden_ok(
        home,
        eintrag_dict(),
        eintrag_dict(host=HOST2, schema="http", port=8080, ablauf="2027-01-15", schreibend=True, repo="kunde-portal",
                     zugaenge=[{"name": "admin", "header_name": "Authorization", "header_wert": f"Bearer {GEHEIM}"}]),
    )
    erster, zweiter = liste.eintraege
    assert (erster.host, erster.schema, erster.port, erster.ablauf, erster.zugaenge, erster.schreibend, erster.repo) == (
        HOST, "https", 443, datetime.date(2026, 12, 31), [], False, None)
    assert (zweiter.host, zweiter.schema, zweiter.port, zweiter.ablauf, zweiter.schreibend, zweiter.repo) == (
        HOST2, "http", 8080, datetime.date(2027, 1, 15), True, "kunde-portal")
    # Die echten Zugangswerte kommen unmaskiert zurück (der MCP-Auftrag braucht sie); der Aufrufer reicht sie nie nach außen.
    assert zweiter.zugaenge == [{"name": "admin", "header_name": "Authorization", "header_wert": f"Bearer {GEHEIM}"}]
    assert ziele.alle_hosts_lesen() == [HOST, HOST2]
    shutil.rmtree(home / ".claude")

    # fehlt: weder Ordner noch Datei; `laden` legt nie etwas an (der Skill ändert die Liste nie).
    assert grund_von(ziele.laden()) == "fehlt"
    assert not (home / ".claude").exists()
    assert ziele.alle_hosts_lesen() == []
    pfad_der_liste(home).parent.mkdir(parents=True)
    assert grund_von(ziele.laden()) == "fehlt"
    assert not pfad_der_liste(home).exists()

    # kaputt: jede dieser Listen ist `ungueltig`, nie leer oder gültig gelesen; die Meldung nennt weder Host noch Zugangswert.
    zugang = {"name": "admin", "header_name": "Authorization", "header_wert": GEHEIM}
    kaputt = {
        "leere Datei": b"",
        "JSON abgebrochen": b'{"version": 1, "ziele": [',
        "kein UTF-8": b"\xff\xfe\x00",
        "Wurzel ist eine Liste": b"[]",
        "ziele fehlt": {"version": 1},
        "version fehlt": {"ziele": []},
        "version 2": {"version": 2, "ziele": []},
        "version true": {"version": True, "ziele": []},
        "version als Text": {"version": "1", "ziele": []},
        "fremder Schlüssel oben": {"version": 1, "ziele": [], "extra": 1},
        "ziele ist ein Objekt": {"version": 1, "ziele": {}},
        "21 Ziele": liste_dict(*[eintrag_dict(host=f"h{n}.example.invalid") for n in range(21)]),
        "Eintrag ist ein Text": liste_dict("staging"),
        "fremder Schlüssel im Eintrag": liste_dict(eintrag_dict(basis_url="https://x.invalid")),
        "schema ftp": liste_dict(eintrag_dict(schema="ftp")),
        "schema groß": liste_dict(eintrag_dict(schema="HTTPS")),
        "port als Text": liste_dict(eintrag_dict(port="443")),
        "port 0": liste_dict(eintrag_dict(port=0)),
        "port 65536": liste_dict(eintrag_dict(port=65536)),
        "port true": liste_dict(eintrag_dict(port=True)),
        "port Kommazahl": liste_dict(eintrag_dict(port=443.0)),
        "ablauf Monat 13": liste_dict(eintrag_dict(ablauf="2026-13-01")),
        "ablauf Tag 32": liste_dict(eintrag_dict(ablauf="2026-12-32")),
        "ablauf ohne Striche": liste_dict(eintrag_dict(ablauf="20261201")),
        "ablauf einstelliger Tag": liste_dict(eintrag_dict(ablauf="2026-12-1")),
        "ablauf Wochenform": liste_dict(eintrag_dict(ablauf="2026-W49-1")),
        "ablauf mit Uhrzeit": liste_dict(eintrag_dict(ablauf="2026-12-31T00:00:00")),
        "ablauf arabische Ziffern": liste_dict(eintrag_dict(ablauf="٢٠٢٦-١٢-٣١")),
        "ablauf als Zahl": liste_dict(eintrag_dict(ablauf=20261231)),
        "schreibend als Text": liste_dict(eintrag_dict(schreibend="false")),   # sonst gälte der Text als wahr: Schreibfreigabe ohne Absicht
        "schreibend 0": liste_dict(eintrag_dict(schreibend=0)),
        "schreibend null": liste_dict(eintrag_dict(schreibend=None)),
        "repo leer": liste_dict(eintrag_dict(repo="")),
        "repo mit Leerzeichen": liste_dict(eintrag_dict(repo="a b")),
        "repo mit Pfad": liste_dict(eintrag_dict(repo="../x")),
        "repo nur Punkte": liste_dict(eintrag_dict(repo="..")),
        "repo zu lang": liste_dict(eintrag_dict(repo="x" * 101)),
        "repo als Zahl": liste_dict(eintrag_dict(repo=5)),
        "zweiter Eintrag kaputt": liste_dict(eintrag_dict(), eintrag_dict(host=HOST2, port=0)),
        "Zugangswert im kaputten Eintrag": liste_dict(eintrag_dict(ablauf="gestern", zugaenge=[zugang])),
    }
    for pflicht in ("host", "schema", "port", "ablauf"):
        kaputt[f"{pflicht} fehlt"] = liste_dict({k: v for k, v in eintrag_dict().items() if k != pflicht})
    for fall, inhalt in kaputt.items():
        schreiben(home, inhalt)
        ergebnis = ziele.laden()
        assert grund_von(ergebnis) == "ungueltig", fall
        assert HOST not in str(ergebnis) and GEHEIM not in str(ergebnis), fall
        assert ziele.alle_hosts_lesen() == [], fall

    # Größe: genau 64 KiB gilt, ein Byte mehr nicht (Randfehler von `>` gegen `>=`).
    basis = json.dumps(liste_dict(eintrag_dict())).encode()
    schreiben(home, basis + b" " * (64 * 1024 - len(basis)))
    assert not isinstance(ziele.laden(), ZieleFehler)
    schreiben(home, basis + b" " * (64 * 1024 + 1 - len(basis)))
    assert grund_von(ziele.laden()) == "ungueltig"
    assert ziele.alle_hosts_lesen() == []

    # kaputt: Symlink (auch auf eine gültige Liste) und Verzeichnis werden nicht gelesen.
    echt = home / "echt.json"
    echt.write_bytes(json.dumps(liste_dict(eintrag_dict())).encode())
    echt.chmod(0o600)
    pfad = pfad_der_liste(home)
    pfad.unlink()
    pfad.symlink_to(echt)
    assert grund_von(ziele.laden()) == "ungueltig"
    assert ziele.alle_hosts_lesen() == []
    pfad.unlink()
    pfad.mkdir()
    assert grund_von(ziele.laden()) == "ungueltig"
    assert ziele.alle_hosts_lesen() == []
    pfad.rmdir()

    # rechte: jedes einzelne Gruppen- oder Welt-Bit genügt (Maske `0o077`); Eigentümer = User. Der Fehler trägt den Grund, die Liste wird nicht ausgegeben.
    for bit in (0o040, 0o020, 0o010, 0o004, 0o002, 0o001):
        schreiben(home, liste_dict(eintrag_dict()), modus=0o600 | bit)
        ergebnis = ziele.laden()
        assert grund_von(ergebnis) == "rechte", oct(0o600 | bit)
        assert HOST not in str(ergebnis)
    # Nur zum Lesen von `alle_hosts_lesen` (Hosts der Liste für die Berichtsprüfung): auch bei `rechte` liefert es die Hosts, ohne die Liste zu laden.
    assert ziele.alle_hosts_lesen() == [HOST]
    schreiben(home, b"kaputt", modus=0o644)
    assert grund_von(ziele.laden()) == "rechte"
    assert ziele.alle_hosts_lesen() == []
    # Strengere Rechte als 600 sind erlaubt.
    schreiben(home, liste_dict(eintrag_dict()), modus=0o400)
    assert not isinstance(ziele.laden(), ZieleFehler)
    # Fremder Eigentümer (die Liste würde sonst von jemand anderem bestimmt).
    schreiben(home, liste_dict(eintrag_dict()))
    eigener = os.stat(pfad).st_uid
    with monkeypatch.context() as m:                 # nur dieser Ausschnitt; ein `undo` des ganzen Fixtures setzte auch `HOME` zurück
        m.setattr(os, "geteuid", lambda: eigener + 1)
        assert grund_von(ziele.laden()) == "rechte"
    # Nicht lesbar (Modus 000, nur als Nicht-root prüfbar): `rechte`, kein Absturz.
    if os.geteuid() != 0:
        schreiben(home, liste_dict(eintrag_dict()), modus=0o000)
        assert grund_von(ziele.laden()) == "rechte"
        assert ziele.alle_hosts_lesen() == []

    # abgelaufen: Der Eintrag bleibt in der Liste (der Aufrufer unterscheidet „abgelaufen“ von „nicht freigegeben“); er gilt bis einschließlich `ablauf`.
    liste = laden_ok(home, eintrag_dict(host="gestern.example.invalid", ablauf="2026-11-30"), eintrag_dict(host="heute.example.invalid", ablauf="2026-12-01"),
                     eintrag_dict(host="morgen.example.invalid", ablauf="2026-12-02"))
    gestern, heute, morgen = (ziele.eintrag(liste, f"{n}.example.invalid", None) for n in ("gestern", "heute", "morgen"))
    assert None not in (gestern, heute, morgen)
    assert ziele.abgelaufen(gestern, HEUTE) is True
    assert ziele.abgelaufen(heute, HEUTE) is False          # am Tag selbst gilt er noch
    assert ziele.abgelaufen(heute, HEUTE + EIN_TAG) is True  # am Tag danach nicht mehr
    assert ziele.abgelaufen(morgen, HEUTE) is False
    letzter = laden_ok(home, eintrag_dict(ablauf="2026-12-31")).eintraege[0]            # Jahresgrenze
    assert ziele.abgelaufen(letzter, datetime.date(2026, 12, 31)) is False
    assert ziele.abgelaufen(letzter, datetime.date(2027, 1, 1)) is True
    # `alle_hosts_lesen` liefert auch die Hosts abgelaufener Einträge.
    laden_ok(home, eintrag_dict(host="gestern.example.invalid", ablauf="2026-11-30"), eintrag_dict(host="morgen.example.invalid", ablauf="2026-12-02"))
    assert ziele.alle_hosts_lesen() == ["gestern.example.invalid", "morgen.example.invalid"]


# ------------------------------------------------------------------------------------ Host-Regeln

UNGUELTIGE_HOSTS = [
    # IP-Literale in jeder Schreibweise: Punkt, Dezimal, Hex, Oktal, Kurzform, IPv6; Loopback, privat, Link-Local/Metadaten und öffentlich.
    "127.0.0.1", "10.0.0.5", "172.16.0.1", "172.31.255.254", "192.168.1.1", "169.254.169.254", "8.8.8.8", "0.0.0.0",
    "2130706433", "3232235777", "0x7f000001", "0x7f.1", "0x7f.0x0.0x0.0x1", "127.1", "127.0.1", "0177.0.0.1", "0177.0.0.01", "0300.0250.0.1", "017700000001",
    "::1", "[::1]", "0:0:0:0:0:0:0:1", "::ffff:127.0.0.1", "fe80::1", "[fe80::1]", "fd00::1",
    "staging.example.123", "staging.example.0x7f",                   # Zahl als letztes Label: Ziel liest es als IPv4
    # Namen: einstufige, lokale und interne.
    "localhost", "LOCALHOST", "app.localhost", "x.y.localhost", "metadata", "metadata.google.internal", "x.internal", "internal", "x.local", "local",
    "x.lan", "lan", "x.home.arpa", "home.arpa", "intranet", "app", "db", "llm",
    # Punkt am Ende und andere Formfehler.
    "staging.example.invalid.", "staging.example.invalid..", ".staging.example.invalid", "a..example.invalid", "-a.example.invalid", "a-.example.invalid",
    "a_b.example.invalid", "Staging.Example.Invalid", "staging.example.invalid\n", "staging.example.invalid:443", "https://staging.example.invalid",
    "staging.example.invalid/", "user@staging.example.invalid", "staging example.invalid", " staging.example.invalid", "*.example.invalid", "ä.example.invalid",
    "", ".",
    # Länge: Label über 63, Host über 253 Zeichen.
    "a" * 64 + ".example.invalid", ".".join(["a" * 63] * 3 + ["b" * 62]),
    # Typen.
    None, 127, ["staging.example.invalid"], {"host": HOST}, True,
]
GUELTIGE_HOSTS = [
    HOST, "a.bb", "app-1.stage.vpn.corp", "xn--bcher-kva.example.invalid", "a" * 63 + ".example.invalid", ".".join(["a" * 63] * 3 + ["b" * 61]),
    "staging.example.com", "a1.b2.c3.dev",
]
FAELLE = [(h, False) for h in UNGUELTIGE_HOSTS] + [(h, True) for h in GUELTIGE_HOSTS]


@pytest.mark.parametrize("host, gueltig", FAELLE, ids=[f"{'ok' if g else 'abgelehnt'}-{h!r}" for h, g in FAELLE])
def test_host_regeln(home, host, gueltig):
    schreiben(home, liste_dict(eintrag_dict(host=host)))
    ergebnis = ziele.laden()
    if not gueltig:
        # Ein Umweg auf den Host selbst, in die Cloud-Metadaten oder in ein internes Netz bliebe sonst freigegeben (die Liste ist die einzige Sperre des Agenten).
        assert grund_von(ergebnis) == "ungueltig"
        assert ziele.alle_hosts_lesen() == []
        return
    assert not isinstance(ergebnis, ZieleFehler), ergebnis
    assert ziele.eintrag(ergebnis, host, None) is not None
    assert ziele.eintrag(ergebnis, host.upper(), None) is not None       # die Eingabe des Nutzers darf groß geschrieben sein


# ------------------------------------------------------------------------------------ Eintrag suchen, Repo-Bindung

def test_eintrag_fremdes_repo_abgelehnt(home):
    liste = laden_ok(home,
                     eintrag_dict(repo="kunde-portal"),                  # Eintrag 0: nur für dieses Repo
                     eintrag_dict(host=HOST2),                           # Eintrag 1: für jedes Repo
                     eintrag_dict(repo="anderes-repo"))                  # Eintrag 2: derselbe Host für ein zweites Repo
    gebunden, offen, zweites = liste.eintraege
    assert ziele.eintrag(liste, HOST, "kunde-portal") == gebunden
    # Ein Eintrag eines anderen Repos gibt sein Staging nicht frei; auch nicht ohne Repo-Angabe (die Bindung entfällt nie still) und nicht bei anderer Schreibweise.
    assert ziele.eintrag(liste, HOST, "dritter-kunde") is None
    assert ziele.eintrag(liste, HOST, None) is None
    assert ziele.eintrag(liste, HOST, "KUNDE-PORTAL") is None
    assert ziele.eintrag(liste, HOST, "") is None
    # Die Bindung gilt je Eintrag: derselbe Host darf für ein zweites Repo eingetragen sein (der erste Treffer des Hosts entscheidet nicht allein).
    assert ziele.eintrag(liste, HOST, "anderes-repo") == zweites
    # Ein Eintrag ohne `repo` gilt für jedes Repo und ohne Repo.
    assert ziele.eintrag(liste, HOST2, "irgendein-repo") == offen
    assert ziele.eintrag(liste, HOST2, None) == offen
    # Der Host wird exakt verglichen (Groß-/Kleinschreibung der Eingabe egal): weder Eltern- noch Unterdomäne, noch Punkt am Ende, noch Teilstring geben einen Eintrag frei.
    assert ziele.eintrag(liste, HOST2.upper(), None) == offen
    for fremd in ("evil." + HOST2, "x" + HOST2, HOST2[1:], HOST2.split(".", 1)[1], HOST2 + ".", HOST2 + ".evil.invalid", " " + HOST2, ""):
        assert ziele.eintrag(liste, fremd, "irgendein-repo") is None, fremd
    assert ziele.eintrag(laden_ok(home), HOST, None) is None


# ------------------------------------------------------------------------------------ Zugänge

def _zugang(**ueber):
    z = {"name": "admin", "header_name": "Authorization", "header_wert": "Bearer abc.def-123"}
    z.update(ueber)
    return z


def test_zugaenge_regeln(home):
    # Gegenprobe: bis zu 6 gültige Zugänge laden, ohne `zugaenge` ergibt eine leere Liste; Werte kommen unverändert zurück.
    sechs = [_zugang(name=f"zugang {n}", header_name=f"X-Zugang-{n}") for n in range(6)]
    assert laden_ok(home, eintrag_dict(zugaenge=sechs)).eintraege[0].zugaenge == sechs
    assert laden_ok(home, eintrag_dict()).eintraege[0].zugaenge == []
    assert laden_ok(home, eintrag_dict(zugaenge=[])).eintraege[0].zugaenge == []
    for wert in ("a@b", "session=abc; theme=dark", "x" * 2048):
        assert laden_ok(home, eintrag_dict(zugaenge=[_zugang(header_wert=wert)])).eintraege[0].zugaenge[0]["header_wert"] == wert
    # Zu kurze Werte (unter 6 Zeichen) lädt `ziele.py`; die Maskierung scheitert erst in `starten` (Exit 3 `maskierung`, Task 3b).
    kurz = [_zugang(header_wert="abc"), _zugang(name="y", header_wert="x")]
    assert laden_ok(home, eintrag_dict(host="a.bb", zugaenge=kurz)).eintraege[0].zugaenge == kurz

    # Jeder Verstoß macht die ganze Liste `ungueltig`. Dateiverweis (`@`), Backtick und Anführungszeichen im Namen oder Wert, Steuerzeichen: sonst würde ein Zugangsname im Datenblock
    # der Nachricht zum Dateiverweis oder zur Anweisung an das Modell, ein Wert zum Dateiverweis (die CLI schickte die Datei an Anthropic).
    falsch = {
        "Name mit @": _zugang(name="@/etc/passwd"),
        "Name mit @ mittendrin": _zugang(name="a@b"),
        "Name mit Backtick": _zugang(name="a`b"),
        "Name mit Anführungszeichen": _zugang(name='a"b'),
        "Name mit Zeilenumbruch": _zugang(name="a\nb"),
        "Name mit Nullbyte": _zugang(name="a\x00b"),
        "Name mit Steuerzeichen": _zugang(name="a\x1b[31m"),
        "Name mit Leerzeichen am Rand": _zugang(name=" admin"),
        "Name leer": _zugang(name=""),
        "Name zu lang": _zugang(name="a" * 41),
        "Name nicht ASCII": _zugang(name="ä"),
        "Name kein Text": _zugang(name=1),
        "Headername mit @": _zugang(header_name="X-@Datei"),
        "Headername mit Backtick": _zugang(header_name="X-`a`"),
        "Headername mit Anführungszeichen": _zugang(header_name='X-"a"'),
        "Headername mit Zeilenumbruch": _zugang(header_name="X-A\nB: c"),
        "Headername mit Nullbyte": _zugang(header_name="X-A\x00"),
        "Headername mit Leerzeichen": _zugang(header_name="X A"),
        "Headername mit Doppelpunkt": _zugang(header_name="X-A:"),
        "Headername mit Minus am Anfang": _zugang(header_name="-Auth"),
        "Headername leer": _zugang(header_name=""),
        "Headername zu lang": _zugang(header_name="X" * 65),
        "Wert mit @ am Anfang": _zugang(header_wert="@/etc/passwd"),
        "Wert mit @ nach Leerzeichen": _zugang(header_wert="Bearer @~/x"),
        "Wert mit @ nach =": _zugang(header_wert="a=@../b"),
        "Wert mit Backtick": _zugang(header_wert="a`id`"),
        "Wert mit Anführungszeichen": _zugang(header_wert='a"b'),
        "Wert mit Zeilenumbruch": _zugang(header_wert="a\nX-Evil: 1"),
        "Wert mit Wagenrücklauf": _zugang(header_wert="a\rb"),
        "Wert mit Nullbyte": _zugang(header_wert="a\x00b"),
        "Wert mit Leerzeichen am Rand": _zugang(header_wert="abc "),
        "Wert leer": _zugang(header_wert=""),
        "Wert zu lang": _zugang(header_wert="x" * 2049),
        "Wert nicht ASCII": _zugang(header_wert="ä"),
        "Wert kein Text": _zugang(header_wert=5),
        "Schlüssel fehlt": {"name": "admin", "header_name": "Authorization"},
        "fremder Schlüssel": _zugang(extra="x"),
        "Eintrag ist ein Text": "Bearer abc.def-123",
    }
    for fall, zugang in falsch.items():
        schreiben(home, liste_dict(eintrag_dict(zugaenge=[zugang])))
        ergebnis = ziele.laden()
        assert grund_von(ergebnis) == "ungueltig", fall
        assert HOST not in str(ergebnis), fall
        assert ziele.alle_hosts_lesen() == [], fall
    # Mehr als 6 Zugänge, `zugaenge` keine Liste.
    for fall, zugaenge in (("sieben", sechs + [_zugang(name="sieben")]), ("Objekt", _zugang()), ("Text", "Bearer abc")):
        schreiben(home, liste_dict(eintrag_dict(zugaenge=zugaenge)))
        assert grund_von(ziele.laden()) == "ungueltig", fall
