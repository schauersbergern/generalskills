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
    # `repr` ist fest und nennt weder Host noch Zugangswert (eine Umstellung, z. B. auf eine Dataclass, ließe sie sonst still in Log oder Assert laufen).
    assert repr(erster) == repr(zweiter) == "Eintrag(<maskiert>)" and repr(liste) == "Liste(<maskiert>)"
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
        "ablauf ohne Striche": liste_dict(eintrag_dict(ablauf="20261201")),
        "ablauf Wochenform": liste_dict(eintrag_dict(ablauf="2026-W49-1")),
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
    # IPv4 in jeder Schreibweise (Loopback, Link-Local/Metadaten, Dezimal, Hex, Oktal, Kurzform, Zahl als Endung) und IPv6: sonst bliebe ein Umweg auf den Host oder in die Cloud freigegeben.
    "127.0.0.1", "169.254.169.254", "2130706433", "0x7f.0x0.0x0.0x1", "0177.0.0.1", "127.1", "staging.example.123", "::1", "::ffff:127.0.0.1",
    # Namen: einstufig (`localhost`, `metadata`), lokale Endung, `home.arpa` (eigener Zweig: Domäne selbst und darunter).
    "localhost", "app.localhost", "x.local", "metadata", "x.home.arpa", "home.arpa",
    # Form: Punkt am Ende, Leerzeichen, Port im Host, Großschreibung (die Endung ist klein: trifft nur die Kleinbuchstaben-Regel), Nicht-String.
    "staging.example.invalid.", "staging example.invalid", "staging.example.invalid:443", "Staging.example.invalid", None,
]
GUELTIGE_HOSTS = [HOST, "a.xn--p1ai"]                       # die zweite Endung trifft den `xn--`-Zweig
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
    # Gegenprobe: bis zu 6 gültige Zugänge laden, Werte kommen unverändert zurück.
    sechs = [_zugang(name=f"zugang {n}", header_name=f"X-Zugang-{n}") for n in range(6)]
    assert laden_ok(home, eintrag_dict(zugaenge=sechs)).eintraege[0].zugaenge == sechs
    # Zu kurze Werte (unter 6 Zeichen) lädt `ziele.py`; die Maskierung scheitert erst in `starten` (Exit 3 `maskierung`, Task 3b).
    kurz = [_zugang(header_wert="abc")]
    assert laden_ok(home, eintrag_dict(host="a.bb", zugaenge=kurz)).eintraege[0].zugaenge == kurz

    # Jeder Verstoß macht die ganze Liste `ungueltig` (die Regeln selbst prüft TF2 in `test_pentest_eingabe.py`; hier: sie gelten auf dem Ladeweg). Ein Zugangsname mit Dateiverweis oder
    # Zeilenumbruch, ein Headername mit Backtick würde im Datenblock der Nachricht zum Dateiverweis oder zur Anweisung an das Modell, ein Wert mit `@` am Anfang zum Dateiverweis
    # (die CLI schickte die Datei an Anthropic); mehr als 6 Zugänge sprengen die Grenze.
    falsch = {
        "Name mit @": [_zugang(name="@/etc/passwd")],
        "Name mit Zeilenumbruch": [_zugang(name="a\nb")],
        "Headername mit Backtick": [_zugang(header_name="X-`a`")],
        "Wert mit @ am Anfang": [_zugang(header_wert="@/etc/passwd")],
        "sieben Zugänge": sechs + [_zugang(name="sieben")],
    }
    for fall, zugaenge in falsch.items():
        schreiben(home, liste_dict(eintrag_dict(zugaenge=zugaenge)))
        ergebnis = ziele.laden()
        assert grund_von(ergebnis) == "ungueltig", fall
        assert HOST not in str(ergebnis), fall
        assert ziele.alle_hosts_lesen() == [], fall


@pytest.mark.parametrize("zugaenge", [
    [_zugang(name="admin", header_name="Authorization"), _zugang(name="admin", header_name="X-Api-Key")],            # Review R1-3: der Platzhalter passt auf den ersten, der Wert käme vom letzten
    [_zugang(name="admin", header_name="Authorization"), _zugang(name="ADMIN", header_name="X-Api-Key")],
], ids=["gleicher-name", "gleicher-name-gross-klein"])
def test_doppelte_zugangsnamen_machen_die_liste_ungueltig(home, zugaenge):
    """Review R1-3 (Ladeweg): `ziele.laden` lehnt doppelte Zugangsnamen ab (Groß-/Kleinschreibung egal). Fängt: ein Eintrag mit zwei Zugängen `admin` lädt, und `<ZUGANG:admin>` im Header
    `Authorization` bekommt den Wert des Zugangs mit `X-Api-Key` (der Wert eines Zugangs in einem fremden Header)."""
    schreiben(home, liste_dict(eintrag_dict(zugaenge=zugaenge)))

    ergebnis = ziele.laden()

    assert grund_von(ergebnis) == "ungueltig" and HOST not in str(ergebnis)


@pytest.mark.parametrize("feld,wert", [("name", f"Admin {HOST}"), ("name", f"ADMIN-{HOST.upper()}"), ("header_name", f"X-{HOST}"), ("header_name", f"X-{HOST.upper()}"), ("name", HOST.split(".")[0] + "." + HOST.split(".", 1)[1])])
def test_zugangsname_mit_host_macht_die_liste_ungueltig(home, feld, wert):
    """Review R1-4: Der Name und der Headername eines Zugangs gehen als Text in die Nachricht an das Modell (`<ZUGANG:name>` wird nicht erneut maskiert) und in `agent.anfragen`; ein Name wie
    `Admin staging.kunde.example` brächte den Host an das Modell, an Anthropic und in den Stream. `ziele.laden` lehnt Namen und Headernamen ab, die den Host enthalten (ohne Groß-/Kleinschreibung).
    Fängt: der Host im Klartext in Nachricht, Stream und Protokoll des Staging-Agenten, an `<ENV:ZIEL>` vorbei."""
    schreiben(home, liste_dict(eintrag_dict(zugaenge=[_zugang(**{feld: wert})])))

    ergebnis = ziele.laden()

    assert grund_von(ergebnis) == "ungueltig" and HOST not in str(ergebnis)


def test_zugangsname_ohne_host_bleibt_gueltig(home):
    """Gegenprobe zu R1-4: Ein Name, der nur einen Teil des Hosts nennt (`staging` ohne die Domain), ist erlaubt; die Regel prüft den ganzen Host."""
    zugaenge = [_zugang(name="staging-admin", header_name="X-Staging-Key")]
    assert laden_ok(home, eintrag_dict(zugaenge=zugaenge)).eintraege[0].zugaenge == zugaenge
