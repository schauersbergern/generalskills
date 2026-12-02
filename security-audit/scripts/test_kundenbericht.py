"""Tests für kundenbericht.py (TF4, Teil 2a: CLI, Exit-Codes, Eingabe, Prüfung, Ablage; Teil 2b: Inhalt des Markdowns, Escaping;
Teil 3: PDF-Kette mit pandoc und weasyprint).

Aufruf: python3 -m pytest security-audit/scripts/test_kundenbericht.py -q
Alle Berichte sind synthetisch und liegen in tmp_path. Ein autouse-Fixture und der Helfer `lauf` setzen standardmäßig
SECURITY_AUDIT_OHNE=pandoc,weasyprint: es läuft nie ein echtes PDF-Werkzeug, und jeder Lauf, der bis zur PDF-Stufe kommt, endet mit
Exit 3. Die PDF-Tests (Teil 3) nutzen Attrappen als Skripte im PATH, die ihre Argumente und ihre Umgebung protokollieren. Echte
Werkzeuge laufen nur mit SECURITY_AUDIT_PDF=1.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import types
import zlib

import pytest

SKRIPTE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SKRIPTE)
import bericht  # noqa: E402
import gitkopie  # noqa: E402
import kundenbericht  # noqa: E402
import pentest  # noqa: E402
import pentest_eingabe  # noqa: E402
import replay  # noqa: E402

KUNDENBERICHT = os.path.join(SKRIPTE, "kundenbericht.py")
BASIS = "2026-11-11-abc1234"

POC = ("poc.py anfrage --rolle p1 --methode GET --pfad /api/orders/9 --header 'Authorization: Bearer <TOKEN_A>' "
       "-> 200, Body enthält die Bestellung 9 mit org_id 2 (Organisation B)")
ZUSAMMENFASSUNG = ("Fremde Organisationen können Bestellungen anderer Kunden einsehen. "
                   "Dadurch drohen Datenabfluss und ein Vertrauensverlust.")
MASSNAHME = "Wir empfehlen, die Zugriffsprüfung für Bestellungen zu ergänzen."
VORSPANN = "Wir empfehlen, den Zugriff zu begrenzen. "


@pytest.fixture(autouse=True)
def _ohne_pdf_werkzeuge(monkeypatch):
    """R1-W2: Standard ohne echte PDF-Werkzeuge (auch für In-Process-Aufrufe); die Tests der PDF-Kette überschreiben das gezielt."""
    monkeypatch.setenv("SECURITY_AUDIT_OHNE", "pandoc,weasyprint")


@pytest.fixture(autouse=True)
def home(tmp_path_factory, monkeypatch):
    """TF3: Ein Bericht mit Staging-Beleg wird gegen `~/.claude/security-audit/ziele.json` geprüft; `HOME` zeigt immer auf ein leeres Temp-Verzeichnis (die echte Liste wird nie gelesen)."""
    h = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(h))
    return h


def befund(nr=1, **kw):
    b = {"id": f"S-{nr}", "stufe": "P1", "status": "bestätigt", "datei": "src/api/orders.ts", "zeile": 11,
         "kategorie": "A01", "titel": "Fremde Bestellungen einsehbar", "beschreibung": "Erste Zeile\nZweite Zeile",
         "szenario": "Nutzer A liest Bestellung von B", "erwartet": "Mandanten-Scope prüfen", "klasse": "keine weiteren",
         "ohne_anmeldung": False, "mandantenuebergreifend": True, "poc": POC,
         "code_pfad": ["src/api/orders.ts:11", "src/lib/fetch.ts:18"],
         "zusammenfassung": ZUSAMMENFASSUNG, "massnahme": MASSNAHME}
    b.update(kw)
    return b


def bericht_daten(*befunde, **kopf):
    d = {"version": 1, "repo": "portal-repo", "sha": "a" * 40, "datum": "2026-11-11", "teilpfad": None, "projekt": "Portal",
         "karte": [{"flaeche": "API", "dateien": ["src/api/orders.ts"]}], "hinweise": [],
         "befunde": list(befunde) if befunde else [befund()]}
    d.update(kopf)
    return d


def schreibe(ordner, daten, name=BASIS + ".json"):
    ordner.mkdir(exist_ok=True)
    pfad = ordner / name
    pfad.write_text(json.dumps(daten, ensure_ascii=False), encoding="utf-8")
    return pfad


def lauf(pfad, env=None, argumente=None):
    """Aufruf als Kindprozess; SECURITY_AUDIT_OHNE=pandoc,weasyprint (R1-W2) ist der Standard."""
    umgebung = {**os.environ, "SECURITY_AUDIT_OHNE": "pandoc,weasyprint", **(env or {})}
    return subprocess.run([sys.executable, "-I", KUNDENBERICHT, *(["erstellen", "--json", str(pfad)] if argumente is None else argumente)],
                          capture_output=True, text=True, env=umgebung)


def zeilen(p):
    return p.stdout.splitlines()


def inhalt(ordner):
    return sorted(os.listdir(ordner))


def kunde_pfad(pfad, endung):
    return str(pfad)[:-len(".json")] + "-kunde." + endung


# ------------------------------------------------------------------------------------ TF4-D3: Exploit-Spuren

def test_poc_text_exit2_keine_datei(tmp_path):
    pfad = schreibe(tmp_path / "out", bericht_daten(befund(massnahme=VORSPANN + "Die Stelle /api/orders/9 wird geändert.")))
    p = lauf(pfad)
    assert p.returncode == 2, p.stdout + p.stderr
    assert zeilen(p)[0] == "kategorie: inhalt"
    assert "S-1 massnahme: Regel a (/api/orders/9)" in zeilen(p)
    assert inhalt(tmp_path / "out") == [BASIS + ".json"], "bei Exit 2 entstehen keine Kundendateien"


def test_titel_mit_exploit_text_exit2_keine_datei(tmp_path):
    """TF4 Review 2 (I1): der Titel steht in jeder Befundüberschrift und darf keinen Exploit-Text tragen (Regeln a, b, c)."""
    pfad = schreibe(tmp_path / "out", bericht_daten(befund(titel="Fehlende Prüfung bei GET /api/orders/9 mit org_id und `X-Token`")))
    p = lauf(pfad)
    assert p.returncode == 2, p.stdout + p.stderr
    assert zeilen(p)[0] == "kategorie: inhalt"
    regeln = [z.split(": Regel ")[1][0] for z in zeilen(p)[1:] if z.startswith("S-1 titel: Regel ")]
    assert sorted(set(regeln)) == ["a", "b", "c"], zeilen(p)
    assert inhalt(tmp_path / "out") == [BASIS + ".json"], "bei Exit 2 entstehen keine Kundendateien"


@pytest.mark.parametrize("titel", ["Verwundbare Abhängigkeit name@1.2.3", "Zugangsschlüssel in der Versionsgeschichte (generic-api-key)",
                                   "Version < 2.0 und Größe > 5 nicht geprüft"])
def test_werkzeugtitel_bleiben_erlaubt(tmp_path, titel):
    pfad = schreibe(tmp_path / "out", bericht_daten(befund(titel=titel)))
    p = lauf(pfad)
    assert p.returncode == 3, p.stdout + p.stderr          # Titelprüfung ohne Treffer: weiter bis zur PDF-Stufe (ohne Werkzeuge: Exit 3)
    assert os.path.isfile(kunde_pfad(pfad, "md"))


def test_5100_poc_token_mit_leck_exit2(tmp_path):
    """TF4 Review 2 (N-1): auch bei mehr als 5000 Token im poc wird das Leck gemeldet (früher fiel Regel a still aus)."""
    poc = " ".join(f"/api/pfad/{i}" for i in range(5100)) + " /api/orders/9"
    pfad = schreibe(tmp_path / "out", bericht_daten(befund(poc=poc, massnahme=VORSPANN + "Die Stelle /api/orders/9 wird geändert.")))
    p = lauf(pfad)
    assert p.returncode == 2, p.stdout + p.stderr
    assert zeilen(p) == ["kategorie: inhalt", "S-1 massnahme: Regel a (/api/orders/9)",
                         "S-1 massnahme: Regel b (Request oder Pfad mit führendem Schrägstrich)"] and p.stderr == ""
    assert inhalt(tmp_path / "out") == [BASIS + ".json"]


def test_zu_viele_poc_token_fail_closed_exit2(tmp_path, monkeypatch, capsys):
    pfad = schreibe(tmp_path / "out", bericht_daten(befund(poc=" ".join(f"/api/pfad/{i}" for i in range(11)))))
    monkeypatch.setattr(bericht, "_MAX_TOKEN", 10)
    assert kundenbericht.main(["erstellen", "--json", str(pfad)]) == 2
    aus = capsys.readouterr()
    assert aus.out.splitlines() == ["kategorie: inhalt", "S-1 zusammenfassung: Regel a (zu viele Token zum Prüfen)",
                                    "S-1 massnahme: Regel a (zu viele Token zum Prüfen)", "S-1 titel: Regel a (zu viele Token zum Prüfen)",
                                    "Kopf projekt: Regel a (zu viele Token zum Prüfen)"]          # auch der Projektname ist dann nicht prüfbar
    assert aus.err == "" and inhalt(tmp_path / "out") == [BASIS + ".json"]


def test_code_pfad_exit2_keine_datei(tmp_path):
    pfad = schreibe(tmp_path / "out", bericht_daten(befund(massnahme=VORSPANN + "Ändern Sie die Datei src/lib/fetch.ts im Projekt.")))
    p = lauf(pfad)
    assert p.returncode == 2, p.stdout + p.stderr
    assert zeilen(p)[0] == "kategorie: inhalt"
    assert any(z.startswith("S-1 massnahme: Regel e") for z in zeilen(p))
    assert inhalt(tmp_path / "out") == [BASIS + ".json"]


@pytest.mark.parametrize("satz", ["Passen Sie Dockerfile:6 an.", "Passen Sie Dockerfile Zeile 6 an.", "Prüfen Sie Zeile 42 der Datei.",
                                  "Prüfen Sie lib/util.ts:18 im Projekt.", "Prüfen Sie die Stelle bei #L42 im Projekt."])
def test_datei_zahl_exit2_keine_datei(tmp_path, satz):
    pfad = schreibe(tmp_path / "out", bericht_daten(befund(datei="Dockerfile", zeile=6, code_pfad=["Dockerfile:6", "src/lib/fetch.ts:18"],
                                                          massnahme=VORSPANN + satz)))
    p = lauf(pfad)
    assert p.returncode == 2, p.stdout + p.stderr
    assert zeilen(p)[0] == "kategorie: inhalt"
    assert any(z.startswith("S-1 massnahme: Regel d") for z in zeilen(p)), zeilen(p)
    assert inhalt(tmp_path / "out") == [BASIS + ".json"]


# ------------------------------------------------------------------------------------ TF4-D4: Du-Anrede

def test_du_exit2(tmp_path):
    pfad = schreibe(tmp_path / "out", bericht_daten(befund(massnahme="Prüfe, ob du Zugriff auf die Bestellungen hast.")))
    p = lauf(pfad)
    assert p.returncode == 2, p.stdout + p.stderr
    assert zeilen(p) == ["kategorie: inhalt", "S-1 massnahme: Regel du (du)"]
    assert inhalt(tmp_path / "out") == [BASIS + ".json"]


def test_datei_mit_dir_loest_nichts_aus(tmp_path):
    """R2-K-10: `dir` im Dateipfad löst nichts aus; der Lauf kommt bis zur PDF-Stufe (ohne Werkzeuge: Exit 3)."""
    pfad = schreibe(tmp_path / "out", bericht_daten(befund(datei="src/dir/x.ts", code_pfad=["src/dir/x.ts:3", "src/lib/fetch.ts:18"])))
    p = lauf(pfad)
    assert p.returncode == 3, p.stdout + p.stderr
    assert os.path.isfile(kunde_pfad(pfad, "md"))


# ------------------------------------------------------------------------------------ Meldungen und Fehler

TREFFER = "GEHEIMTEXT"


@pytest.mark.parametrize("feld,wert,regel", [
    ("massnahme", VORSPANN + f"Sperren Sie GET /api/{TREFFER}/x.", "b"),
    ("zusammenfassung", ZUSAMMENFASSUNG + f" Betrifft x={TREFFER}.", "c"),
    ("massnahme", VORSPANN + f"Ändern Sie `{TREFFER}` im Projekt.", "c"),
    ("massnahme", VORSPANN + f"Prüfen Sie {TREFFER}/lib.ts:18 im Projekt.", "d"),
    ("massnahme", VORSPANN + f"Prüfen Sie {TREFFER} Zeile 18 im Projekt.", "d"),
    ("massnahme", VORSPANN + "Ändern Sie src/lib/fetch.ts im Projekt.", "e"),
    ("titel", "Fehler in src/api/orders.ts", "e"),
    ("massnahme", VORSPANN + f"Lesen Sie https://{TREFFER.lower()}.example/x nach.", "url"),
    ("massnahme", VORSPANN + f"Schreiben Sie an {TREFFER.lower()}@example.org im Haus.", "email"),
])
def test_meldung_ohne_treffertext(tmp_path, feld, wert, regel):
    """W6: bei b bis e, url und email nennt die Meldung nur ID, Feld und Regel (und einen festen Text), nie den Treffertext."""
    pfad = schreibe(tmp_path / "out", bericht_daten(befund(**{feld: wert})))
    p = lauf(pfad)
    assert p.returncode == 2, p.stdout + p.stderr
    treffer = [z for z in zeilen(p)[1:] if z.startswith(f"S-1 {feld}: Regel {regel}")]
    assert treffer, zeilen(p)
    for z in zeilen(p)[1:]:
        assert re.fullmatch(r"S-1 (zusammenfassung|massnahme|titel): Regel [a-z]+( \([^()]*\))?", z), z
    ausgabe = (p.stdout + p.stderr).lower()
    for geheim in (TREFFER.lower(), "fetch.ts", "orders.ts", "/api/", "example"):
        assert geheim not in ausgabe, (geheim, ausgabe)


def test_fehlendes_feld_exit2(tmp_path):
    d = bericht_daten(befund(1), befund(2))
    del d["befunde"][0]["zusammenfassung"]
    del d["befunde"][1]["massnahme"]
    pfad = schreibe(tmp_path / "out", d)
    p = lauf(pfad)
    assert p.returncode == 2, p.stdout + p.stderr
    assert zeilen(p) == ["kategorie: inhalt", "S-1 zusammenfassung: Regel fehlt", "S-2 massnahme: Regel fehlt"]
    assert inhalt(tmp_path / "out") == [BASIS + ".json"]


def test_feld_fehlt_und_zu_kurz_exit2(tmp_path):
    """R2-K-1: `fehlt` und `schema`; Detail der Schemameldung ohne den Wert."""
    d = bericht_daten(befund(1, massnahme="Zu kurz."), befund(2), befund(3))
    del d["befunde"][1]["massnahme"]
    d["befunde"][2]["zusammenfassung"] = "x" * 601
    pfad = schreibe(tmp_path / "out", d)
    p = lauf(pfad)
    assert p.returncode == 2, p.stdout + p.stderr
    assert zeilen(p) == ["kategorie: inhalt", "S-1 massnahme: Regel schema (kürzer als 20 Zeichen)", "S-2 massnahme: Regel fehlt",
                         "S-3 zusammenfassung: Regel schema (länger als 600 Zeichen)"]


def test_verworfen_und_verdacht_brauchen_keine_kundenfelder(tmp_path):
    verworfen = befund(2, status="verworfen", grund="nur im Testmodus aktiv", massnahme="kurz")
    verdacht = befund(3, status="verdacht")
    del verdacht["zusammenfassung"]
    pfad = schreibe(tmp_path / "out", bericht_daten(befund(1), verworfen, verdacht))
    p = lauf(pfad)
    assert p.returncode == 3, p.stdout + p.stderr


def test_meldungen_hoechstens_30(tmp_path):
    pfad = schreibe(tmp_path / "out", bericht_daten(*[befund(i, massnahme="Prüfe, ob du Zugriff auf die Daten hast.")
                                                      for i in range(1, 41)]))
    p = lauf(pfad)
    assert p.returncode == 2, p.stdout + p.stderr
    z = zeilen(p)
    assert z[0] == "kategorie: inhalt"
    assert len(z) == 1 + 30 + 1
    assert z[1] == "S-1 massnahme: Regel du (du)" and z[30] == "S-30 massnahme: Regel du (du)"
    assert z[-1] == "… und 10 weitere"


@pytest.mark.parametrize("n,weitere", [(29, None), (30, None), (31, 1), (32, 2)])
def test_meldungszeilen_grenze_30_ohne_kategorie_zeile(tmp_path, n, weitere):
    """TF4 Review 2 (I3): höchstens 30 Meldungszeilen, ohne `kategorie:` (und `kunde-md:`/`kunde-pdf:`); der Rest wird zu `… und <n> weitere`.
    Genau 30 Treffer erscheinen vollständig, ohne `… und 0 weitere`."""
    pfad = schreibe(tmp_path / "out", bericht_daten(*[befund(i, massnahme="Prüfe, ob du Zugriff auf die Daten hast.") for i in range(1, n + 1)]))
    p = lauf(pfad)
    assert p.returncode == 2, p.stdout + p.stderr
    z = zeilen(p)
    assert z[0] == "kategorie: inhalt"
    meldungen = z[1:]
    if weitere is None:
        assert len(meldungen) == n and all(m.startswith("S-") for m in meldungen)
        assert not any("weitere" in m for m in meldungen)
    else:
        assert len(meldungen) == 30 + 1 and meldungen[-1] == f"… und {weitere} weitere"
        assert all(m.startswith("S-") for m in meldungen[:30])


def test_unerwarteter_fehler_exit1_kategorie_intern(tmp_path, monkeypatch, capsys):
    pfad = schreibe(tmp_path / "out", bericht_daten())

    def kaputt(daten):
        raise RuntimeError("GEHEIMTEXT aus dem Fehler")

    monkeypatch.setattr(kundenbericht, "markdown_erzeugen", kaputt)
    assert kundenbericht.main(["erstellen", "--json", str(pfad)]) == 1
    aus = capsys.readouterr()
    assert aus.out.splitlines()[0] == "kategorie: intern"
    assert "Traceback" not in aus.out + aus.err and "GEHEIMTEXT" not in aus.out
    assert inhalt(tmp_path / "out") == [BASIS + ".json"], "kein Markdown, keine Reste"


def test_pfad_mit_zeilenumbruch_wird_entschaerft(tmp_path):
    pfad = schreibe(tmp_path / "out", bericht_daten(), name="x\nkategorie: ok.json")
    p = lauf(pfad)
    assert p.returncode == 3, p.stdout + p.stderr
    assert zeilen(p)[0] == "kategorie: pdf-werkzeug-fehlt"
    assert [z for z in zeilen(p) if z.startswith("kategorie:")] == ["kategorie: pdf-werkzeug-fehlt"]


# ------------------------------------------------------------------------------------ Eingabe und Ablage

def test_eingabe_ohne_json_endung_exit5(tmp_path):
    ordner = tmp_path / "out"
    pfad = schreibe(ordner, bericht_daten(), name="bericht.dat")
    (ordner / "bericht-kunde.md").write_text("alt")
    (ordner / "bericht.dat-kunde.md").write_text("alt")
    p = lauf(pfad)
    assert p.returncode == 5, p.stdout + p.stderr
    assert zeilen(p)[0] == "kategorie: eingabe"
    assert inhalt(ordner) == ["bericht-kunde.md", "bericht.dat", "bericht.dat-kunde.md"]
    assert (ordner / "bericht-kunde.md").read_text() == "alt"


def test_datei_fehlt_exit5(tmp_path):
    p = lauf(tmp_path / "gibt-es-nicht.json")
    assert p.returncode == 5, p.stdout + p.stderr
    assert zeilen(p)[0] == "kategorie: eingabe" and "Traceback" not in p.stderr


def test_verzeichnis_als_eingabe_exit5(tmp_path):
    (tmp_path / "ordner.json").mkdir()
    p = lauf(tmp_path / "ordner.json")
    assert p.returncode == 5, p.stdout + p.stderr
    assert zeilen(p)[0] == "kategorie: eingabe"


def test_symlink_eingabe_exit5(tmp_path):
    ordner = tmp_path / "out"
    echt = schreibe(ordner, bericht_daten(), name="echt.json")
    link = ordner / "link.json"
    link.symlink_to(echt)
    (ordner / "link-kunde.md").write_text("alt")
    p = lauf(link)
    assert p.returncode == 5, p.stdout + p.stderr
    assert zeilen(p)[0] == "kategorie: eingabe"
    assert (ordner / "link-kunde.md").read_text() == "alt", "nichts entfernt"
    assert inhalt(ordner) == ["echt.json", "link-kunde.md", "link.json"]


def _kollision(tmp_path, endung):
    """R2-K-5 und R1-K8: `<basis>-kunde.json` und `<basis>-kunde.reserviert` gehören einem Audit mit Teilpfad `kunde`."""
    ordner = tmp_path / "out"
    pfad = schreibe(ordner, bericht_daten())
    (ordner / f"{BASIS}-kunde.{endung}").write_text("{}")
    (ordner / f"{BASIS}-kunde.md").write_text("alt")
    (ordner / f"{BASIS}-kunde.pdf").write_text("alt")
    p = lauf(pfad)
    assert p.returncode == 5, p.stdout + p.stderr
    assert zeilen(p)[0] == "kategorie: eingabe"
    assert (ordner / f"{BASIS}-kunde.md").read_text() == "alt" and (ordner / f"{BASIS}-kunde.pdf").read_text() == "alt"
    assert (ordner / f"{BASIS}-kunde.{endung}").read_text() == "{}"


def test_kunde_json_kollision_exit5(tmp_path):
    _kollision(tmp_path, "json")


def test_kunde_reserviert_kollision_exit5(tmp_path):
    _kollision(tmp_path, "reserviert")


def test_alte_kundendateien_entfernt(tmp_path):
    """W8/K-6: direkt nach der Pfadprüfung, vor dem Lesen; nur diese zwei Pfade."""
    ordner = tmp_path / "out"
    pfad = schreibe(ordner, bericht_daten(befund(massnahme="Prüfe, ob du Zugriff hast.")))
    (ordner / f"{BASIS}-kunde.md").write_text("alt")
    (ordner / f"{BASIS}-kunde.pdf").write_text("alt")
    (ordner / f"{BASIS}.md").write_text("technischer Bericht")
    (ordner / "fremd-kunde.md").write_text("anderer Lauf")
    p = lauf(pfad)                                   # Exit 2: danach gibt es keine Kundendateien
    assert p.returncode == 2, p.stdout + p.stderr
    assert inhalt(ordner) == sorted(["fremd-kunde.md", f"{BASIS}.json", f"{BASIS}.md"])
    assert (ordner / f"{BASIS}.md").read_text() == "technischer Bericht"
    schreibe(ordner, bericht_daten())
    (ordner / f"{BASIS}-kunde.md").write_text("alt")
    (ordner / f"{BASIS}-kunde.pdf").write_text("alt")
    p = lauf(pfad)                                   # Exit 3: nur das neue Markdown, kein altes PDF
    assert p.returncode == 3, p.stdout + p.stderr
    assert inhalt(ordner) == sorted(["fremd-kunde.md", f"{BASIS}-kunde.md", f"{BASIS}.json", f"{BASIS}.md"])
    assert (ordner / f"{BASIS}-kunde.md").read_text(encoding="utf-8").startswith("# Manibase · Sicherheitsprüfung Portal")


@pytest.mark.parametrize("ziel", ["md", "pdf"])
@pytest.mark.parametrize("art", ["symlink", "verzeichnis"])
def test_symlink_ziel_exit5_nichts_entfernt(tmp_path, ziel, art):
    ordner = tmp_path / "out"
    pfad = schreibe(ordner, bericht_daten())
    anderes = "pdf" if ziel == "md" else "md"
    (ordner / f"{BASIS}-kunde.{anderes}").write_text("alt")
    fremd = tmp_path / "fremd.txt"
    fremd.write_text("fremd")
    ort = ordner / f"{BASIS}-kunde.{ziel}"
    if art == "symlink":
        ort.symlink_to(fremd)
    else:
        ort.mkdir()
    p = lauf(pfad)
    assert p.returncode == 5, p.stdout + p.stderr
    assert zeilen(p)[0] == "kategorie: eingabe"
    assert (ordner / f"{BASIS}-kunde.{anderes}").read_text() == "alt", "auch die reguläre Datei bleibt"
    assert os.path.islink(ort) if art == "symlink" else os.path.isdir(ort)
    assert fremd.read_text() == "fremd"


def test_ablage_atomar(tmp_path, monkeypatch, capsys):
    """Temp-Datei im Zielordner, dann `os.replace`; vorher gibt es das Ziel nicht, nach einem Fehler keine Reste."""
    ordner = tmp_path / "out"
    pfad = schreibe(ordner, bericht_daten())
    ziel = kunde_pfad(pfad, "md")
    echt = os.replace
    aufrufe = []

    def replace(quelle, nach, *a, **kw):
        aufrufe.append((quelle, nach, os.path.exists(nach), open(quelle, encoding="utf-8").read()))
        return echt(quelle, nach, *a, **kw)

    monkeypatch.setattr(kundenbericht.os, "replace", replace)
    assert kundenbericht.main(["erstellen", "--json", str(pfad)]) == 3
    assert len(aufrufe) == 1
    quelle, nach, gab_es, text = aufrufe[0]
    assert nach == ziel and os.path.dirname(quelle) == str(ordner) and quelle != ziel
    assert gab_es is False and text.startswith("# Manibase")
    assert inhalt(ordner) == [os.path.basename(ziel), BASIS + ".json"], "keine Temp-Reste"
    capsys.readouterr()

    os.unlink(ziel)

    def kaputt(quelle, nach, *a, **kw):
        raise OSError("Platte voll")

    monkeypatch.setattr(kundenbericht.os, "replace", kaputt)
    assert kundenbericht.main(["erstellen", "--json", str(pfad)]) == 5
    aus = capsys.readouterr().out.splitlines()
    assert aus[0] == "kategorie: eingabe"
    assert inhalt(ordner) == [BASIS + ".json"], "weder Markdown noch Temp-Datei"


# ------------------------------------------------------------------------------------ Schema und Ablage ohne Werkzeuge

def test_schema_fehler_ausserhalb_kundenfelder_exit5(tmp_path):
    ordner = tmp_path / "out"
    d = bericht_daten()
    d["datum"] = "morgenGEHEIM"
    pfad = schreibe(ordner, d)
    p = lauf(pfad)
    assert p.returncode == 5, p.stdout + p.stderr
    assert zeilen(p)[0] == "kategorie: eingabe"
    assert inhalt(ordner) == [BASIS + ".json"]
    # Kundenfelder allein ändern daran nichts: die Prüfung läuft auf einer Kopie ohne beide Felder
    d = bericht_daten(befund(massnahme="kurz"))
    d["befunde"][0]["stufe"] = "P9"
    pfad = schreibe(ordner, d)
    p = lauf(pfad)
    assert p.returncode == 5 and zeilen(p)[0] == "kategorie: eingabe"


def test_schema_meldungen_exit5_nur_id_und_feld(tmp_path):
    """TF4 Review 2 (Minor): Exit 5 nennt ID und Feld, nie einen Datenwert."""
    d = bericht_daten(befund(1, stufe="P9GEHEIM"), befund(2), befund(3, kategorie="Z99GEHEIM"))
    d["datum"] = "morgenGEHEIM"
    d["repo"] = "repo GEHEIM"
    del d["befunde"][1]["titel"]
    d["befunde"][2]["poc"] = "poc.py anfrage --pfad http://GEHEIM.example/x"
    p = lauf(schreibe(tmp_path / "out", d))
    assert p.returncode == 5, p.stdout + p.stderr
    z = zeilen(p)
    assert z[0] == "kategorie: eingabe" and re.fullmatch(r"Schemafehler außerhalb der Kundenfelder \(\d+\):", z[1]), z
    assert sorted(z[2:]) == sorted(["- datum", "- repo", "- S-1 stufe", "- S-2 titel", "- S-3 kategorie", "- S-3 poc"]), z
    assert "GEHEIM" not in p.stdout + p.stderr


def test_schema_stelle_hilfsfunktion():
    f = kundenbericht._stelle
    assert f("Pflichtfeld fehlt: repo") == "repo"
    assert f("S-4: Pflichtfeld fehlt: titel") == "S-4 titel"
    assert f("befunde[2]: id muss S-<Zahl> sein, ist 'x'") == "befunde[2] id"
    assert f("befunde[3] muss ein Objekt sein") == "befunde[3]"
    assert f("S-1: code_pfad[0] muss datei:zeile sein, ist 'x'") == "S-1 code_pfad[0]"
    assert f("Wurzel muss ein JSON-Objekt sein") == "Schemafehler"


def test_stellen_ohne_datenwerte_und_ohne_doppelte():
    meldungen = ["S-1: poc enthält nicht erlaubten Host: GEHEIM.example", "S-1: poc enthält nicht erlaubten Host: ANDERER.example", "datum ungültig: ist 'GEHEIM'"]
    assert kundenbericht._stellen(meldungen) == ["- S-1 poc", "- datum"]


def test_schema_meldungen_der_zweiten_pruefung_ohne_datenwerte(tmp_path, monkeypatch, capsys):
    """Der Zweig `fremd` (Schemameldung außerhalb der Kundenfelder erst bei der zweiten Prüfung) nennt ebenfalls nur ID und Feld."""
    pfad = schreibe(tmp_path / "out", bericht_daten())
    aufrufe = []

    def schema(daten):
        aufrufe.append(1)
        return [] if len(aufrufe) == 1 else ["S-1: poc enthält nicht erlaubten Host: GEHEIM.example"]

    monkeypatch.setattr(bericht, "pruefe_schema", schema)
    assert kundenbericht.main(["erstellen", "--json", str(pfad)]) == 5
    assert capsys.readouterr().out.splitlines() == ["kategorie: eingabe", "Schemafehler:", "- S-1 poc"]


def test_json_nicht_lesbar_exit5(tmp_path):
    ordner = tmp_path / "out"
    ordner.mkdir()
    pfad = ordner / (BASIS + ".json")
    pfad.write_text("{kein json", encoding="utf-8")
    p = lauf(pfad)
    assert p.returncode == 5, p.stdout + p.stderr
    assert zeilen(p)[0] == "kategorie: eingabe" and "Traceback" not in p.stdout + p.stderr
    pfad.write_bytes(b"\xff\xfe\x00")
    assert lauf(pfad).returncode == 5
    pfad.write_text("[" * 100000, encoding="utf-8")        # RecursionError im Parser
    p = lauf(pfad)
    assert p.returncode == 5 and "Traceback" not in p.stdout + p.stderr


def test_json_zu_gross_exit5(tmp_path, monkeypatch, capsys):
    pfad = schreibe(tmp_path / "out", bericht_daten())
    monkeypatch.setattr(bericht, "MAX_JSON_BYTES", 100)
    assert kundenbericht.main(["erstellen", "--json", str(pfad)]) == 5
    assert capsys.readouterr().out.splitlines()[0] == "kategorie: eingabe"
    assert inhalt(tmp_path / "out") == [BASIS + ".json"]


def test_ohne_werkzeuge_exit3_markdown_liegt(tmp_path):
    ordner = tmp_path / "out"
    pfad = schreibe(ordner, bericht_daten())
    p = lauf(pfad)
    assert p.returncode == 3, p.stdout + p.stderr
    assert zeilen(p) == ["kategorie: pdf-werkzeug-fehlt", "kunde-md: " + kunde_pfad(pfad, "md"), "Werkzeug fehlt: pandoc, weasyprint"]
    md = open(kunde_pfad(pfad, "md"), encoding="utf-8").read()
    assert md.startswith("# Manibase · Sicherheitsprüfung Portal\n")
    assert "S-1" in md and "Fremde Bestellungen einsehbar" in md
    assert inhalt(ordner) == [BASIS + "-kunde.md", BASIS + ".json"], "kein PDF, keine Temp-Reste"


def test_pdf_erstellen_signatur_und_rueckgabe_ohne_werkzeuge(monkeypatch):
    """Rückgabe (Exit-Code, Kategorie, Meldungen), nie stdout; ohne Werkzeuge startet kein Kindprozess."""
    def nie(*a, **kw):
        raise AssertionError("kein Kindprozess ohne Werkzeuge")

    monkeypatch.setattr(kundenbericht.gitkopie, "werkzeug_ausfuehren", nie)
    assert kundenbericht.pdf_erstellen("a.md", "a.pdf", "Titel", time.monotonic() + 5) == (3, "pdf-werkzeug-fehlt", ["Werkzeug fehlt: pandoc, weasyprint"])


def test_main_gibt_zeilen_in_reihenfolge_aus(tmp_path, monkeypatch, capsys):
    pfad = schreibe(tmp_path / "out", bericht_daten())
    md = kunde_pfad(pfad, "md")
    monkeypatch.setattr(kundenbericht, "pdf_erstellen", lambda *a: (4, "pdf-fehler", ["Tag img nicht erlaubt", "zweite"]))
    assert kundenbericht.main(["erstellen", "--json", str(pfad)]) == 4
    assert capsys.readouterr().out.splitlines() == ["kategorie: pdf-fehler", "kunde-md: " + md, "Tag img nicht erlaubt", "zweite"]
    monkeypatch.setattr(kundenbericht, "pdf_erstellen", lambda *a: (0, None, []))
    assert kundenbericht.main(["erstellen", "--json", str(pfad)]) == 0
    assert capsys.readouterr().out.splitlines() == ["kunde-md: " + md, "kunde-pdf: " + kunde_pfad(pfad, "pdf")]
    monkeypatch.setattr(kundenbericht, "pdf_erstellen", lambda *a: (4, "pdf-fehler", [f"m{i}" for i in range(35)]))
    assert kundenbericht.main(["erstellen", "--json", str(pfad)]) == 4
    z = capsys.readouterr().out.splitlines()
    assert z[:2] == ["kategorie: pdf-fehler", "kunde-md: " + md] and len(z) == 2 + 30 + 1 and z[-1] == "… und 5 weitere"


def test_pdf_erstellen_bekommt_pfade_titel_und_frist(tmp_path, monkeypatch):
    pfad = schreibe(tmp_path / "out", bericht_daten())
    gesehen = []
    monkeypatch.setattr(kundenbericht, "pdf_erstellen", lambda *a: gesehen.append(a) or (3, "pdf-werkzeug-fehlt", []))
    vorher = time.monotonic()
    kundenbericht.main(["erstellen", "--json", str(pfad)])
    (md, pdf, titel, ende), = gesehen
    assert md == kunde_pfad(pfad, "md") and pdf == kunde_pfad(pfad, "pdf") and titel == "Manibase · Sicherheitsprüfung Portal"
    assert vorher < ende <= time.monotonic() + kundenbericht.KUNDE_BUDGET


def test_pdf_erstellen_wirft_markdown_bleibt_und_wird_genannt(tmp_path, monkeypatch, capsys):
    """TF4 Review 2 (Minor): scheitert die PDF-Stufe mit einer unerwarteten Ausnahme, bleibt das Markdown liegen und stdout nennt es."""
    pfad = schreibe(tmp_path / "out", bericht_daten())

    def kaputt(*a):
        raise RuntimeError("GEHEIMTEXT aus dem Fehler")

    monkeypatch.setattr(kundenbericht, "pdf_erstellen", kaputt)
    assert kundenbericht.main(["erstellen", "--json", str(pfad)]) == 1
    aus = capsys.readouterr()
    assert aus.out.splitlines() == ["kategorie: intern", "kunde-md: " + kunde_pfad(pfad, "md"), "Unerwarteter Fehler (RuntimeError)."]
    assert "GEHEIMTEXT" not in aus.out + aus.err and "Traceback" not in aus.out + aus.err
    assert os.path.isfile(kunde_pfad(pfad, "md")) and inhalt(tmp_path / "out") == [BASIS + "-kunde.md", BASIS + ".json"]


@pytest.mark.parametrize("maske,modus", [(0o022, 0o644), (0o077, 0o600), (0o002, 0o644)])
def test_kundendateien_haben_die_rechte_des_json(tmp_path, maske, modus):
    """TF4 Review 2 (Minor): `-kunde.md` und `-kunde.pdf` bekommen 0644 maskiert mit der umask (mkstemp legt sonst 0600 an), wie das JSON."""
    alt = os.umask(maske)
    try:
        ordner = tmp_path / "out"
        pfad = schreibe(ordner, bericht_daten())
        kundenbericht._ablegen(kunde_pfad(pfad, "md"), "# Text\n")
        kundenbericht._pdf_ablegen(b"%PDF-1.7\n", kunde_pfad(pfad, "pdf"))
    finally:
        os.umask(alt)
    assert os.stat(kunde_pfad(pfad, "md")).st_mode & 0o777 == modus
    assert os.stat(kunde_pfad(pfad, "pdf")).st_mode & 0o777 == modus
    assert os.stat(pfad).st_mode & 0o777 == 0o666 & ~maske, "das JSON dient als Vergleich"


def test_erstellen_lauf_markdown_hat_rechte_644(tmp_path):
    pfad = schreibe(tmp_path / "out", bericht_daten())
    assert lauf(pfad).returncode == 3
    assert os.stat(kunde_pfad(pfad, "md")).st_mode & 0o777 == 0o644 & ~_prozess_umask()


def _prozess_umask():
    alt = os.umask(0)
    os.umask(alt)
    return alt


# ------------------------------------------------------------------------------------ CLI

def test_hilfe_nennt_unterbefehl_erstellen():
    p = subprocess.run([sys.executable, "-I", KUNDENBERICHT, "--help"], capture_output=True, text=True)
    assert p.returncode == 0
    assert re.search(r"\{erstellen\}", p.stdout)


@pytest.mark.parametrize("argumente", [["--help"], ["erstellen", "--help"], ["erstellen", "-h"], ["erstellen", "--json", "x.json", "--help"]])
def test_help_endet_mit_0_ohne_dateien_und_ohne_pfadzeilen_r1_7(tmp_path, argumente):
    """R1-7: Exit 0 heißt sonst „Markdown und PDF erstellt“. `--help` ist die einzige Ausnahme; `bericht-format.md` und das Skript-Docstring nennen sie.
    Sie schreibt nichts und gibt weder `kunde-md:` noch `kunde-pdf:` aus (auch nicht neben einer vorhandenen JSON)."""
    pfad = schreibe(tmp_path / "out", bericht_daten(), name="x.json")
    p = subprocess.run([sys.executable, "-I", KUNDENBERICHT, *argumente], capture_output=True, text=True, cwd=tmp_path / "out")
    assert p.returncode == 0 and "kunde-md:" not in p.stdout and "kunde-pdf:" not in p.stdout, p.stdout + p.stderr
    assert inhalt(tmp_path / "out") == ["x.json"]
    doku = open(os.path.join(os.path.dirname(KUNDENBERICHT), "..", "references", "bericht-format.md"), encoding="utf-8").read()
    assert "nur `--help` endet ebenfalls mit Exit 0" in doku and "auch `--help`" in open(KUNDENBERICHT, encoding="utf-8").read()


@pytest.mark.parametrize("argumente", [[], ["erstellen"], ["unbekannt"], ["erstellen", "--json"], ["erstellen", "--json", "x.json", "y"]])
def test_argumentfehler_exit5_nicht_exit2(tmp_path, argumente):
    """argparse würde mit 2 enden und damit eine Feldkorrektur auslösen; Eingabefehler sind Exit 5."""
    p = lauf(None, argumente=argumente)
    assert p.returncode == 5, p.stdout + p.stderr
    assert zeilen(p) == ["kategorie: eingabe"] and p.stderr.strip()


def test_escape_k1_menge():
    for zeichen in "\\`*_{}[]<>!$^~@&|#":
        assert kundenbericht.escape(zeichen) == "\\" + zeichen
    assert kundenbericht.escape("Fremde Bestellungen") == "Fremde Bestellungen"


# ------------------------------------------------------------------------------------ 2b: Inhalt des Markdowns

def md_von(*befunde, **kopf):
    return kundenbericht.markdown_erzeugen(bericht_daten(*befunde, **kopf))


def md_zeilen(text):
    return text.splitlines()


def abschnitt(text, kopf):
    """Zeilen zwischen der Überschrift `kopf` und der nächsten `## `-Überschrift."""
    z = md_zeilen(text)
    i = z.index(kopf)
    j = next((k for k in range(i + 1, len(z)) if z[k].startswith("## ")), len(z))
    return z[i + 1:j]


def tabelle(text):
    return {m.group(1): int(m.group(2)) for m in re.finditer(r"^\| (Kritisch|Hoch|Mittel|Niedrig) \| (\d+) \|$", text, re.M)}


# --- TF4-D1: Kopf

def test_kopf_mit_projekt():
    md = md_von(befund(), datum="2026-11-03", sha="1234567" + "a" * 33)
    z = md_zeilen(md)
    assert z[0] == "# Manibase · Sicherheitsprüfung Portal"
    kopf = "\n".join(z[:abschnitt_ende(md)])
    assert "03.11.2026" in kopf and "1234567" in kopf and "1234567a" not in kopf
    assert "**Geprüfter Stand (Commit):** 1234567" in z and "Geprüfter Commit" not in md
    assert "kein Projektname" not in md
    assert "Teilbereich" not in kopf


def abschnitt_ende(text):
    z = md_zeilen(text)
    return next(i for i, x in enumerate(z) if x.startswith("## "))


def test_kopf_ohne_projekt_ordner_hinweis():
    md = md_von(befund(), projekt=None, ordner="kundenordner", repo="repo-name")
    assert md.startswith("# Manibase · Sicherheitsprüfung kundenordner\n")
    assert "Hinweis: Es wurde kein Projektname angegeben; verwendet wird der Name des Repository-Ordners." in md
    assert "Name des Repositorys" not in md


def test_kopf_ohne_ordner_repo_hinweis():
    for kopf in ({"projekt": None}, {"projekt": None, "ordner": None}):
        md = md_von(befund(), repo="repo-name", **kopf)
        assert md.startswith("# Manibase · Sicherheitsprüfung repo-name\n")
        assert "Hinweis: Es wurde kein Projektname angegeben; verwendet wird der Name des Repositorys." in md
        assert "Repository-Ordners" not in md


def test_kopf_ohne_projekt_ordner_und_repo_name_projekt_mit_hinweis_r1_10():
    """R1-10 (Punkt 11): ohne `projekt`, `ordner` und `repo` (fehlend, null oder nur Leerraum) steht „Projekt“ im Kopf, mit dem Hinweissatz."""
    for kopf in ({"ordner": None, "repo": None}, {"ordner": "  ", "repo": ""}, {"ordner": None, "repo": 5}):
        md = md_von(befund(), projekt=None, **kopf)
        assert md.startswith("# Manibase · Sicherheitsprüfung Projekt\n"), kopf
        assert "Hinweis: Es wurde kein Projektname angegeben; verwendet wird der Name des Repositorys." in md, kopf


def test_kopf_name_und_teilpfad_escaped():
    md = md_von(befund(), projekt="Mein_Portal [neu]", teilpfad="apps/web_ui")
    assert md.startswith("# Manibase · Sicherheitsprüfung Mein\\_Portal \\[neu\\]\n")
    kopf = md_zeilen(md)[:abschnitt_ende(md)]
    assert any("nur der Teilbereich apps/web\\_ui" in x for x in kopf), kopf


def test_pagetitle_unescaped():
    assert kundenbericht.pagetitle(bericht_daten(projekt="Mein_Portal [x]")) == "Manibase · Sicherheitsprüfung Mein_Portal [x]"
    assert kundenbericht.pagetitle(bericht_daten(projekt=None, ordner=None, repo="r_1")) == "Manibase · Sicherheitsprüfung r_1"
    assert kundenbericht.pagetitle(bericht_daten(projekt=None, ordner="o", repo="r")) == "Manibase · Sicherheitsprüfung o"


# --- TF4-D2: Stufen und Filter

def stufe_von(md, nr=1):
    m = re.search(rf"^### S-{nr} · (Kritisch|Hoch|Mittel|Niedrig) · ", md, re.M)
    assert m, md
    return m.group(1)


def test_stufe_p1_ohne_anmeldung_kritisch():
    assert stufe_von(md_von(befund(ohne_anmeldung=True, mandantenuebergreifend=False))) == "Kritisch"


def test_stufe_p1_mandantenuebergreifend_kritisch():
    assert stufe_von(md_von(befund(ohne_anmeldung=False, mandantenuebergreifend=True))) == "Kritisch"


def test_stufe_p1_hoch():
    assert stufe_von(md_von(befund(ohne_anmeldung=False, mandantenuebergreifend=False))) == "Hoch"


def test_stufe_p2_mittel():
    assert stufe_von(md_von(befund(stufe="P2", ohne_anmeldung=True, mandantenuebergreifend=True))) == "Mittel"


def test_stufe_p3_niedrig():
    assert stufe_von(md_von(befund(stufe="P3", ohne_anmeldung=True, mandantenuebergreifend=True))) == "Niedrig"


def test_stufe_status_nfc_normalisiert():
    """M05: auch Tabelle, Sätze und Nachweis beruhen auf dem NFC-normalisierten Status, nicht nur die Überschrift."""
    import unicodedata
    unb = unicodedata.normalize("NFD", "unbestätigt")
    md = md_von(befund(status=unb, poc=None, code_pfad=["src/a.ts:1", "src/b.ts:2"]))
    assert "### S-1 · " in md and "im Test nicht bestätigt (mögliche Schwachstelle)" in md
    assert tabelle(md) == {"Kritisch": 1, "Hoch": 0, "Mittel": 0, "Niedrig": 0}
    assert "Es besteht eine mögliche Schwachstelle der Stufe Kritisch" in zus(md) and "ausnutzbar" not in zus(md)
    best = unicodedata.normalize("NFD", "bestätigt")
    md = md_von(befund(status=best))
    assert tabelle(md) == {"Kritisch": 1, "Hoch": 0, "Mittel": 0, "Niedrig": 0}
    assert "Es besteht eine Schwachstelle der Stufe Kritisch, die ohne Anmeldung" in zus(md)
    assert "**Nachweis:** im Test nachgestellt" in md_zeilen(md)


def test_verworfen_und_verdacht_fehlen():
    md = md_von(befund(1, titel="Gelistet eins"),
                befund(2, status="verworfen", titel="Verworfener Titel", grund="Kein Fehler"),
                befund(3, status="verdacht", titel="Verdacht Titel"),
                befund(4, status="unbestätigt", titel="Gelistet vier", poc=None, code_pfad=["src/a.ts:1", "src/b.ts:2"]))
    assert "Gelistet eins" in md and "Gelistet vier" in md
    assert "Verworfener Titel" not in md and "Verdacht Titel" not in md and "S-2" not in md and "S-3" not in md
    assert tabelle(md) == {"Kritisch": 2, "Hoch": 0, "Mittel": 0, "Niedrig": 0}


def test_sortierung_stufe_dann_id_numerisch():
    md = md_von(befund(10, titel="Zehn"), befund(2, titel="Zwei"), befund(3, stufe="P3", titel="Drei"),
                befund(4, stufe="P2", titel="Vier"), befund(5, ohne_anmeldung=False, mandantenuebergreifend=False, titel="Fünf"))
    ids = re.findall(r"^### (S-\d+) · ", md, re.M)
    assert ids == ["S-2", "S-10", "S-5", "S-4", "S-3"]


# --- Nachweis, Titel, Datei

def test_nachweis_je_herkunft():
    def nachweis(**kw):
        md = md_von(befund(**kw))
        m = re.search(r"^\*\*Nachweis:\*\* (.+)$", md, re.M)
        assert m, md
        return m.group(1)

    assert nachweis() == "im Test nachgestellt"
    assert nachweis(annahme_modell=True) == "im Test nachgestellt unter der Annahme, dass das KI-Modell einer eingeschleusten Anweisung folgt"
    assert nachweis(status="unbestätigt", poc=None, code_pfad=["src/a.ts:1", "src/b.ts:2"]) == \
        "aus dem Quellcode abgeleitet, im Test nicht bestätigt (mögliche Schwachstelle)"
    assert nachweis(werkzeug="osv-scanner") == "aus der Abhängigkeitsliste mit bekannten Sicherheitslücken abgeglichen"
    assert nachweis(werkzeug="gitleaks") == "Zugangsschlüssel in der Versionsgeschichte gefunden (Wert nicht wiedergegeben)"
    assert nachweis(werkzeug="lieferkette") == "aus der Build- und Installationskonfiguration abgeleitet"


KI = dict(klasse="K1 Tool mit Wirkung", annahme_modell=True)
NACHWEIS_ANNAHME = "im Test nachgestellt unter der Annahme, dass das KI-Modell einer eingeschleusten Anweisung folgt"
DATEN_AN_ANTHROPIC = "Für den Zusatztest haben wir Inhalte der Anwendung an ein Sprachmodell von Anthropic übermittelt."      # allgemein seit TF2 (Spec § 4.7)
AGENT_SATZ = ("Zusätzlich hat ein KI-Angreifer-Agent (Claude Sonnet 5.5) die Anwendung in einer isolierten Testinstanz angegriffen; "
              "Funde, die sich einer Stelle im Code zuordnen ließen, wurden wie alle anderen geprüft.")


def zusatz(g, v=3, modell="Claude Sonnet 5.5"):
    return (f"Zusätzlich haben wir den Angriff mit einem echten Sprachmodell ({modell}) nachgestellt: Es folgte der eingeschleusten Anweisung "
            f"in {g} von {v} Versuchen. Der Test lief nicht mit der Konfiguration Ihrer Anwendung; folgt das Modell nicht, ist das keine Entwarnung.")


def test_kundenbericht_replay_satz(tmp_path):
    """TF1-D11: Der Kunde läse „folgte nicht“ als Entwarnung; der feste Zusatz sagt das Gegenteil. Der Satz zur Weitergabe an Anthropic steht unter „Umfang
    und Grenzen“ nur, wenn ein Befund ein Replay-Ergebnis hat (bei `nicht_replaybar` ging nichts an das Modell). Beide Sätze bestehen die Schreibregeln."""
    def nachweis(md):
        return re.search(r"^\*\*Nachweis:\*\* (.+)$", md, re.M).group(1)

    for g in (3, 0):
        md = md_von(befund(**KI, replay={"modell": "Claude Sonnet 5.5", "versuche": 3, "gefolgt": g}))
        assert nachweis(md) == f"{NACHWEIS_ANNAHME}. {zusatz(g)}"
        assert f"- {DATEN_AN_ANTHROPIC}" in abschnitt(md, "## Umfang und Grenzen")
    for b in (befund(**KI, replay={"nicht_replaybar": "format"}), befund(**KI)):          # kein Ergebnis: keine Zusätze
        md = md_von(b)
        assert nachweis(md) == NACHWEIS_ANNAHME
        assert "Zusätzlich haben wir" not in md and "Anthropic" not in md
    md = md_von(befund(1, **KI, replay={"modell": "Claude Sonnet 5.5", "versuche": 2, "gefolgt": 1}), befund(2, **KI, replay={"nicht_replaybar": "inhalt"}))
    assert md.count(DATEN_AN_ANTHROPIC) == 1 and md.count("Zusätzlich haben wir") == 1, "der Datensatz steht einmal je Bericht, der Zusatz je Befund mit Ergebnis"
    for text in (zusatz(0), zusatz(3), DATEN_AN_ANTHROPIC, md):
        assert bericht.text_verstoesse(text) == [], text
    for zeile in md_zeilen(md):
        assert bericht.text_verstoesse(zeile) == [], zeile
    # Ende zu Ende: das Schema lässt `replay` durch `erstellen` (Exit 3 = weiter bis zur PDF-Stufe, ohne Werkzeuge)
    pfad = schreibe(tmp_path / "out", bericht_daten(befund(**KI, replay={"modell": "Claude Sonnet 5.5", "versuche": 3, "gefolgt": 1})))
    p = lauf(pfad)
    assert p.returncode == 3, p.stdout + p.stderr
    with open(kunde_pfad(pfad, "md"), encoding="utf-8") as fh:
        assert zusatz(1) in fh.read()


def test_kundenbericht_daten_an_anthropic_auch_ohne_ergebnis():
    """Hat ein Lauf einen Kindprozess gestartet, ohne dass ein Befund ein Ergebnis bekam, schickte er Prompt und Werkzeuge an Anthropic: Der Kunde liest den Satz dann
    trotzdem. Er hängt an dem einen Hinweis aus `replay.py` (Zähler gestarteter Kindprozesse), nicht an der Abbruchkategorie (Review R1-1): Token-Budget und Init-Prüfung
    nach dem Start lösen ihn über diesen Hinweis aus, ein Lauf ohne Start (CLI fehlt, nicht angemeldet, kein Abo, Runner beendet vor dem ersten Versuch, Fehler beim Start,
    kein Mitschnitt) nicht. Der Text kommt aus `replay.py` (nicht als Kopie)."""
    gesendet = [replay.HINWEIS_GESENDET_OHNE_ERGEBNIS]
    nichts = [replay.HINWEIS_OHNE_ERGEBNIS_ZEITGRENZE.format(befund="S-1"), replay.HINWEIS_OHNE_ERGEBNIS_FEHLER.format(befund="S-1"),
              replay.HINWEISE["abo-limit"], replay.HINWEISE["zeitgrenze"], replay.HINWEISE["runner-abgebrochen"], replay.HINWEISE["modell-abgelehnt"],
              replay.HINWEISE["claude-fehlt"], replay.HINWEISE["nicht-angemeldet"], replay.HINWEISE["kein-abo"], replay.HINWEISE["token-budget"],
              replay.HINWEISE["init-pruefung"].format(feld="tools"), replay.HINWEIS_KEIN_MITSCHNITT.format(befund="S-1")]
    for text in gesendet:
        assert f"- {DATEN_AN_ANTHROPIC}" in abschnitt(md_von(befund(**KI), hinweise=[replay.HINWEISE["token-budget"], text]), "## Umfang und Grenzen"), text
    for text in nichts:
        assert "Anthropic" not in md_von(befund(**KI), hinweise=[text]), text
    md = md_von(befund(**KI, replay={"modell": "Claude Sonnet 5.5", "versuche": 3, "gefolgt": 1}), hinweise=gesendet)
    assert md.count(DATEN_AN_ANTHROPIC) == 1, "der Satz steht einmal, auch mit Ergebnis und Hinweis"


def grenzen_saetze(md):
    """Die Aufzählungspunkte unter „Umfang und Grenzen“ (ohne Satz zur eingeschränkten Prüfung)."""
    return [x[2:] for x in abschnitt(md, "## Umfang und Grenzen") if x.startswith("- ")]


def test_kundenbericht_mit_quelle(tmp_path):
    """TF2-D5: `kundenbericht.py` ruft das Schema von `bericht.py`: Ein Bericht mit `quelle` (auch an einem Verdacht) erreicht die PDF-Stufe (Exit 3 = ohne
    Werkzeuge bis dorthin gekommen), ein ungültiger Wert endet mit Exit 5 `eingabe` und nennt nur ID und Feld, nie den Wert, ohne Kundendateien. Die Herkunft steht
    nicht im Kundenbericht, und `quelle` allein löst keinen Satz zum Angreifer-Agenten aus (der hängt am Hinweis des Runners, Spec § 4.7)."""
    daten = bericht_daten(befund(1, quelle=["reviewer"]), befund(2, stufe="P2", quelle=["pentest-agent"]), befund(3, stufe="P3", quelle=["reviewer", "pentest-agent"]),
                          befund(4, stufe="P2", status="verdacht", datei=None, zeile=None, quelle=["pentest-agent"]))
    pfad = schreibe(tmp_path / "out", daten)
    p = lauf(pfad)
    assert p.returncode == 3, p.stdout + p.stderr
    with open(kunde_pfad(pfad, "md"), encoding="utf-8") as fh:
        md = fh.read()
    assert md == kundenbericht.markdown_erzeugen(daten)
    assert all(wort not in md for wort in ("Reviewer", "Pentest", "Angreifer", "Anthropic", "quelle")), "Herkunft und Agentensatz fehlen ohne Hinweis des Runners"
    ungueltig = schreibe(tmp_path / "ungueltig", bericht_daten(befund(1, quelle=["wert-xyz"])))
    p = lauf(ungueltig)
    assert p.returncode == 5 and zeilen(p) == ["kategorie: eingabe", "Schemafehler außerhalb der Kundenfelder (1):", "- S-1 quelle"], p.stdout + p.stderr
    assert "wert-xyz" not in p.stdout + p.stderr
    assert inhalt(tmp_path / "ungueltig") == [BASIS + ".json"], "bei Exit 5 durch das Schema entstehen keine Kundendateien"


def test_agent_satz_nur_bei_requests():
    """TF2-D9, Spec § 4.10 Nr. 7, § 4.11 Nr. 5: Der Satz zum Angreifer-Agenten steht nur, wenn der Zählhinweis des Runners mit mindestens einem Request vorliegt:
    nicht ohne Hinweis, nicht bei r = 0, nicht bei einem Hinweis, nach dem der Agent nicht lief (Vorprüfungen), nicht bei einem Text, der den Zählhinweis nur
    enthält oder ihm ähnelt (`fullmatch`, ASCII-Ziffern, Zahlen bis 999 999 999). Er steht einmal, hinter „Methode“ und vor dem Satz zu Anthropic, und besteht
    mit dem Rest des Berichts die Schreibregeln."""
    basis = kundenbericht._GRENZEN
    for n, r in ((0, 1), (3, 1), (2, 100), (0, 999_999_999)):
        md = md_von(befund(), hinweise=[pentest_eingabe.zaehlhinweis(n, r)])
        assert grenzen_saetze(md) == [*basis[:2], AGENT_SATZ, DATEN_AN_ANTHROPIC, *basis[2:]], (n, r)
    doppelt = [pentest_eingabe.zaehlhinweis(1, 5), pentest_eingabe.zaehlhinweis(2, 7)]
    assert md_von(befund(), hinweise=doppelt).count(AGENT_SATZ) == 1, "der Satz steht einmal je Bericht"
    gemischt = [pentest_eingabe.zaehlhinweis(0, 0), pentest_eingabe.zaehlhinweis(1, 1)]
    assert grenzen_saetze(md_von(befund(), hinweise=gemischt)) == [*basis[:2], AGENT_SATZ, DATEN_AN_ANTHROPIC, *basis[2:]]

    zaehl = pentest_eingabe.zaehlhinweis(3, 5)
    ohne = [None, pentest_eingabe.zaehlhinweis(0, 0), pentest_eingabe.zaehlhinweis(4, 0)]
    ohne += [text.format(feld="tools") for text in pentest_eingabe.HINWEISE.values()]
    ohne += [pentest_eingabe.HINWEIS_ZEITGRENZE, pentest_eingabe.HINWEIS_REQUEST_BUDGET, pentest_eingabe.ungueltig_hinweis(3)]       # ohne Zählhinweis kein Lauf belegt
    ohne += [zaehl + " ", zaehl + "\n", " " + zaehl, f"Außerhalb des Teilpfads: {zaehl}", zaehl.replace("5 Requests", "05 Requests"),
             zaehl.replace("5 Requests", "1000000000 Requests"), zaehl.replace("5 Requests", "-1 Requests"), zaehl.replace("5 Requests", "\uff15 Requests"),
             zaehl.replace("Pentest-Agent", "pentest-agent"), zaehl.replace("Docker-Instanz", "Docker")]
    for text in ohne:
        md = md_von(befund(), hinweise=[] if text is None else [text])
        assert AGENT_SATZ not in md, text
    for text in ohne[3:]:                                       # nach diesen Texten ging nichts an Anthropic (kein Zählhinweis, auch nicht bei Text, der ihm ähnelt)
        assert "Anthropic" not in md_von(befund(), hinweise=[text]), text
    nur_quelle = md_von(befund(quelle=["pentest-agent"]))
    assert AGENT_SATZ not in nur_quelle and "Anthropic" not in nur_quelle, "die Erkennung hängt am Hinweis, nicht an `quelle`"

    md = md_von(befund(), hinweise=[pentest_eingabe.zaehlhinweis(2, 40), pentest_eingabe.HINWEIS_ZEITGRENZE])
    for text in (AGENT_SATZ, DATEN_AN_ANTHROPIC, md):
        assert bericht.text_verstoesse(text) == [], text
    for zeile in md_zeilen(md):
        assert bericht.text_verstoesse(zeile) == [], zeile


STAGING_SATZ = ("Zusätzlich hat ein KI-Angreifer-Agent (Claude Sonnet 5.5) eine freigegebene Staging-Umgebung mit synthetischen Testdaten untersucht; "
                "Beobachtungen dort wurden ausschließlich in der isolierten Testinstanz nachgeprüft.")
STAGING_ZAEHL = lambda n, r: pentest_eingabe.zaehlhinweis(n, r, staging=True)  # noqa: E731


def test_staging_satz_nur_bei_staging_requests():
    """TF3, Spec § 4.6, § 4.9 Nr. 10: Der feste Satz zur Staging-Umgebung ist eine Zusage nach außen und steht nur, wenn der Staging-Zählhinweis des Runners (ganzer Text,
    `fullmatch`) mindestens einen Request meldet. Ohne Request (etwa `ziel-abgelaufen` gleich nach dem Start: Zählhinweis mit 0 Requests), bei einem Docker-Zählhinweis, bei
    einem Text, der dem Staging-Hinweis nur ähnelt, bei `quelle` allein und bei den Vorprüfungshinweisen des Staging-Laufs würde der Bericht sonst behaupten, eine Staging-Umgebung
    sei untersucht worden. Er steht einmal, hinter „Methode“, nach dem Satz zum Docker-Agenten und vor dem Satz zu Anthropic; der Wortlaut besteht die Schreibregeln."""
    basis = kundenbericht._GRENZEN
    for n, r in ((0, 1), (3, 1), (2, 100), (0, 999_999_999)):
        md = md_von(befund(), hinweise=[STAGING_ZAEHL(n, r)])
        assert grenzen_saetze(md) == [*basis[:2], STAGING_SATZ, DATEN_AN_ANTHROPIC, *basis[2:]], (n, r)
    doppelt = md_von(befund(), hinweise=[STAGING_ZAEHL(1, 5), STAGING_ZAEHL(2, 7)])
    assert doppelt.count(STAGING_SATZ) == 1 and doppelt.count(DATEN_AN_ANTHROPIC) == 1, "je Satz einmal je Bericht"
    beide = md_von(befund(), hinweise=[pentest_eingabe.zaehlhinweis(1, 5), STAGING_ZAEHL(1, 5)])
    assert grenzen_saetze(beide) == [*basis[:2], AGENT_SATZ, STAGING_SATZ, DATEN_AN_ANTHROPIC, *basis[2:]]

    # Ziel entzogen: der Runner meldet den Zählhinweis auch ohne Request; ohne Request keine Zusage, mit Requests schon
    for requests, erwartet in ((0, False), (4, True)):
        status = agent_status(zustand="abgebrochen", kategorie="ziel-abgelaufen", kind_gestartet=True, requests=requests)
        md = md_von(befund(), hinweise=pentest.ergebnis_bauen(status, "staging")["hinweise"])
        assert (STAGING_SATZ in md) is erwartet and DATEN_AN_ANTHROPIC in md, requests

    zaehl = STAGING_ZAEHL(3, 5)
    ohne = [None, STAGING_ZAEHL(0, 0), STAGING_ZAEHL(4, 0), pentest_eingabe.zaehlhinweis(3, 5)]
    ohne += list(pentest_eingabe.HINWEISE_STAGING.values()) + [pentest_eingabe.HINWEIS_ZEITGRENZE_STAGING, pentest_eingabe.HINWEIS_REQUEST_BUDGET_STAGING,
                                                              pentest_eingabe.ungueltig_hinweis(3, staging=True)]
    ohne += [zaehl + " ", zaehl + "\n", " " + zaehl, f"Außerhalb des Teilpfads: {zaehl}", zaehl.replace("5 Requests", "05 Requests"),
             zaehl.replace("5 Requests", "1000000000 Requests"), zaehl.replace("5 Requests", "-1 Requests"), zaehl.replace("5 Requests", "\uff15 Requests"),
             zaehl.replace("(Staging)", "(staging)"), zaehl.replace("(Staging)", ""), zaehl + " (Docker-Instanz)"]
    for text in ohne:
        assert STAGING_SATZ not in md_von(befund(), hinweise=[] if text is None else [text]), text
    nur_quelle = md_von(befund(quelle=["pentest-agent-staging"]))
    assert STAGING_SATZ not in nur_quelle and "Anthropic" not in nur_quelle, "die Erkennung hängt am Hinweis, nicht an `quelle`"
    for text in (STAGING_SATZ, md_von(befund(), hinweise=[STAGING_ZAEHL(2, 40)])):
        assert bericht.text_verstoesse(text) == [], text


BERICHT = os.path.join(SKRIPTE, "bericht.py")
HOST_AKTUELL = "stg-alpha.kunde.invalid"
HOST_ABGELAUFEN = "alt-beta.kunde.invalid"


def ziele_schreiben(home, modus=0o600):
    """Erlaubtliste mit einem gültigen und einem abgelaufenen Eintrag (Testhosts unter `.invalid`)."""
    pfad = home / ".claude" / "security-audit" / "ziele.json"
    pfad.parent.mkdir(parents=True, exist_ok=True)
    liste = {"version": 1, "ziele": [{"host": HOST_AKTUELL, "schema": "https", "port": 443, "ablauf": "2999-01-01"},
                                     {"host": HOST_ABGELAUFEN, "schema": "https", "port": 443, "ablauf": "2000-01-01"}]}
    pfad.write_text(json.dumps(liste), encoding="utf-8")
    pfad.chmod(modus)


def test_host_in_kundenfeld_abgelehnt(tmp_path, home):
    """TF3-D5, Spec § 4.8 Nr. 8, § 4.9 Nr. 7: Der Host einer Staging-Umgebung steht nie im Bericht. Hat der Agent oder die Hauptsession ihn in ein Kundenfeld, einen anderen
    Befundtext oder einen Hinweis geschrieben, lehnen `kundenbericht.py erstellen` (Exit 2, Kategorie `inhalt`) und `bericht.py rendern` (Exit 2) ab, ohne den Wert zu nennen und
    ohne Datei: sonst ginge der Name der Kundenumgebung in einen Bericht an Dritte. Geprüft wird gegen alle Einträge der Liste (auch abgelaufene, auch bei zu offenen Rechten),
    ohne Beachtung der Schreibweise, und nur bei einem Staging-Bericht (`quelle` `pentest-agent-staging` oder Staging-Zählhinweis); ohne Liste entfällt die Prüfung."""
    ziele_schreiben(home)
    zaehl = STAGING_ZAEHL(2, 5)
    for modus in (0o600, 0o644):
        ziele_schreiben(home, modus)
        faelle = [("kundenfeld", befund(zusammenfassung=ZUSAMMENFASSUNG + f" Betroffen ist {HOST_AKTUELL.upper()}.", quelle=["pentest-agent-staging"]), []),
                  ("befundtext", befund(beschreibung=f"Erste Zeile\nauf {HOST_AKTUELL}", quelle=["reviewer", "pentest-agent-staging"]), []),
                  ("hinweis-abgelaufener-host", befund(), [zaehl, f"Notiz zu {HOST_ABGELAUFEN}"]),
                  ("hinweis-mit-quelle", befund(quelle=["pentest-agent-staging"]), [f"Notiz zu {HOST_AKTUELL.title()}"])]
        for name, b, hinweise in faelle:
            ordner = tmp_path / f"e-{modus}-{name}"
            pfad = schreibe(ordner, bericht_daten(b, hinweise=hinweise))
            p = lauf(pfad)
            assert p.returncode == 2 and zeilen(p)[0] == "kategorie: inhalt", (name, p.stdout + p.stderr)
            assert "Staging-Host im Bericht" in p.stdout, (name, p.stdout)
            assert "kunde.invalid" not in (p.stdout + p.stderr).lower(), "die Meldung nennt den Host nie"
            assert inhalt(ordner) == [BASIS + ".json"], "keine Kundendateien"
            r = subprocess.run([sys.executable, "-I", BERICHT, "rendern", str(pfad)], capture_output=True, text=True)
            assert r.returncode == 2 and "Staging-Host im Bericht" in r.stderr, (name, r.stderr)
            assert "kunde.invalid" not in (r.stdout + r.stderr).lower() and inhalt(ordner) == [BASIS + ".json"], name

    # ohne Staging-Beleg keine Prüfung (Docker-Bericht mit Docker-Zählhinweis), ohne Liste ebenfalls
    ohne_beleg = schreibe(tmp_path / "docker", bericht_daten(befund(), hinweise=[pentest_eingabe.zaehlhinweis(1, 2), f"Notiz zu {HOST_AKTUELL}"]))
    assert lauf(ohne_beleg).returncode == 3
    assert subprocess.run([sys.executable, "-I", BERICHT, "rendern", str(ohne_beleg)], capture_output=True, text=True).returncode == 0
    (home / ".claude" / "security-audit" / "ziele.json").unlink()
    ohne_liste = schreibe(tmp_path / "ohne-liste", bericht_daten(befund(quelle=["pentest-agent-staging"]), hinweise=[zaehl, f"Notiz zu {HOST_AKTUELL}"]))
    assert lauf(ohne_liste).returncode == 3
    assert subprocess.run([sys.executable, "-I", BERICHT, "rendern", str(ohne_liste)], capture_output=True, text=True).returncode == 0


def test_host_pruefung_wortgrenze(home):
    """TF3 Härtung B, Spec § 4.8 Nr. 8: Die Prüfung vergleicht den Host als Namen, nicht als beliebigen Teilstring. Ohne Wortgrenze lehnte sie jeden Staging-Bericht ab, dessen Text einen
    anderen Namen mit demselben Ende oder Anfang nennt (`webapp.dev` enthält `app.de`; ein kurzer Host-Name trifft so fast jeden Bericht), und die Meldung nennt weder Wert noch Ort: Die
    Hauptsession fände nichts zu korrigieren, und der Kundenbericht entstünde nie. Umgekehrt muss jede Schreibweise des Hosts treffen, die ihn zeigt: in einer URL, mit Port, in Klammern,
    in Großbuchstaben, als Teil eines längeren Namens (`api.<host>`), mit angehängtem Bindestrich-Wort (`<host>-Umgebung`), mit Punkt am Ende, mit Wort davor und Bindestrich."""
    ziele_schreiben(home)
    host = HOST_AKTUELL

    def fehler(text):
        return bericht.staging_host_fehler(bericht_daten(befund(quelle=["pentest-agent-staging"], zusammenfassung=text)))

    for text in (f"my{host}", f"1{host}", f"{host}x", f"{host}2", f"Eine andere Seite: web{host}.", f"{host[1:]} und {host[:-1]}", host.replace(".", "-")):        # der Punkt im Namen ist kein Platzhalter
        assert fehler(text) == [], text
    for text in (f"https://{host}/x", f"{host.upper()}:8443", f"({host})", f"api.{host}", f"{host}-Umgebung", f"{host}.", f"Test-{host}", f"host={host};", host,
                 f"zuerst my{host}, dann {host}"):
        assert fehler(text) == [bericht.STAGING_HOST_MELDUNG], text
    mit_schluessel = bericht_daten(befund(quelle=["pentest-agent-staging"]))
    mit_schluessel["befunde"][0][host] = 1               # das Schema lässt unbekannte Felder zu und der Kundenbericht zeigt sie nie, das JSON des Berichts trägt sie
    assert bericht.staging_host_fehler(mit_schluessel) == [bericht.STAGING_HOST_MELDUNG]


def test_host_meldung_steht_vor_den_gekappten_zeilen(tmp_path, home):
    """TF3 Härtung B: `kundenbericht.py` meldet höchstens `MAX_ZEILEN` Zeilen und kappt den Rest. Stünde die Meldung „Staging-Host im Bericht“ hinter den Treffern der Kundenregeln, ginge sie
    bei vielen Treffern verloren: Die Hauptsession korrigierte die Treffer, bekäme in der nächsten Runde wieder 30 Zeilen und nie die Meldung, und nach den zwei Korrekturrunden aus SKILL.md
    endete der Lauf mit „Kundenbericht nicht erstellt (inhalt)“, ohne dass sie je vom Host erfuhr."""
    ziele_schreiben(home)
    befunde = [befund(nr=i, massnahme=VORSPANN + "Die Stelle /api/orders/9 wird geändert.", **({"quelle": ["pentest-agent-staging"]} if i == 1 else {})) for i in range(1, 17)]
    pfad = schreibe(tmp_path / "out", bericht_daten(*befunde, hinweise=[f"Notiz zu {HOST_AKTUELL}"]))
    p = lauf(pfad)
    assert p.returncode == 2 and zeilen(p)[0] == "kategorie: inhalt", p.stdout + p.stderr
    assert "Staging-Host im Bericht" in zeilen(p), zeilen(p)
    assert any(z.startswith("… und ") and z.endswith(" weitere") for z in zeilen(p)), "die Treffer der Kundenregeln wurden gekappt"
    assert HOST_AKTUELL not in p.stdout + p.stderr


@pytest.mark.parametrize("daten", [
    pytest.param([], id="bericht-ist-liste"),
    pytest.param("text", id="bericht-ist-text"),
    pytest.param({"befunde": [5, None, "S-1"], "hinweise": []}, id="befunde-keine-objekte"),
    pytest.param({"befunde": [{"quelle": "pentest-agent-staging"}, {"quelle": [["pentest-agent-staging"]]}], "hinweise": []}, id="quelle-keine-textliste"),
    pytest.param({"befunde": [], "hinweise": [5, None, ["x"], {"a": 1}]}, id="hinweise-keine-texte"),
    pytest.param({"befunde": "S-1", "hinweise": "x"}, id="befunde-und-hinweise-kein-listentyp"),
    pytest.param({}, id="ohne-befunde-und-hinweise"),
    pytest.param({"befunde": None, "hinweise": 5}, id="befunde-none-hinweise-zahl"),
])
def test_host_pruefung_wirft_bei_kaputtem_bericht_nie(daten, home):
    """TF3 Härtung B: `bericht.py rendern` ruft die Host-Prüfung neben `pruefe_schema` auf, auch wenn das Schema den Bericht schon beanstandet (beide Ergebnisse werden zusammengeführt). Ein Wert
    von falschem Typ (`hinweise: [5]`, ein Befund, der kein Objekt ist) darf dort keinen `TypeError` oder `AttributeError` werfen: `rendern` stürbe mit einem Traceback statt mit Exit 2 und der
    Schemameldung, und `kundenbericht.py` bräche mit einer Ausnahme statt mit seinem Protokoll ab."""
    ziele_schreiben(home)
    assert bericht.staging_host_fehler(daten) == []


def test_anthropic_satz_bei_agent_ohne_requests():
    """Plan-Review R1 (W8): Mit dem Zählhinweis steht der Satz zu Anthropic bei jedem gestarteten Agenten, auch bei r = 0 (der Auftrag mit Routen und Zugängen ging
    an das Modell), der Satz zum Angreifer-Agenten nicht (nichts angegriffen). Er steht einmal, auch mit Replay-Ergebnis und Replay-Hinweis. Der Wortlaut ist allgemein
    (Spec § 4.7): Er nennt weder Prompt noch Werkzeugbeschreibungen, weil beim Agenten Antworten der Testinstanz gehen."""
    for hinweise in ([pentest_eingabe.zaehlhinweis(0, 0)], [pentest_eingabe.zaehlhinweis(4, 0)],
                     [pentest_eingabe.zaehlhinweis(0, 0), pentest_eingabe.HINWEISE["agent-fehler"]],
                     [pentest_eingabe.zaehlhinweis(0, 0), pentest_eingabe.HINWEIS_ZEITGRENZE]):
        md = md_von(befund(), hinweise=hinweise)
        assert grenzen_saetze(md) == [*kundenbericht._GRENZEN[:2], DATEN_AN_ANTHROPIC, *kundenbericht._GRENZEN[2:]], hinweise
        assert AGENT_SATZ not in md and "Angreifer" not in md, hinweise
    assert "Prompt" not in DATEN_AN_ANTHROPIC and "Werkzeug" not in DATEN_AN_ANTHROPIC
    md = md_von(befund(**KI, replay={"modell": "Claude Sonnet 5.5", "versuche": 3, "gefolgt": 1}),
                hinweise=[pentest_eingabe.zaehlhinweis(1, 9), replay.HINWEISE["abo-limit"]])
    assert md.count(DATEN_AN_ANTHROPIC) == 1 and md.count(AGENT_SATZ) == 1, "beide Sätze je einmal, auch wenn Agent, Replay-Ergebnis und Replay-Hinweis zusammenkommen"
    assert grenzen_saetze(md)[2:4] == [AGENT_SATZ, DATEN_AN_ANTHROPIC]


def agent_status(**kw):
    status = {**pentest.LEERER_STATUS, "zustand": "fertig", **kw}
    assert pentest.status_pruefen(status) == status, status          # der Fall ist ein Status, den `warten` wirklich liest
    return status


def test_agent_hinweise_vertrag():
    """Spec § 4.10 Nr. 7, Plan-Review R1 (W8): Der Kundenbericht erkennt den Agenten am Text des Runners. Ändert sich der Wortlaut in `pentest_eingabe.py` ohne den
    Regex im Kundenbericht, schwiege der Bericht über einen Lauf, bei dem Antworten der Testinstanz an Anthropic gingen. Die Hinweise kommen aus `pentest.ergebnis_bauen`
    (nicht als Kopie) für jeden Endzustand: Kind gestartet (Zählhinweis) ↔ Satz zu Anthropic, mit mindestens einem Request ↔ Satz zum Angreifer-Agenten. Kein Hinweis
    des Agenten lässt den Bericht als eingeschränkt erscheinen (kein Eintrag aus `_EINGESCHRAENKT` greift: etwa „Zeitbudget“), und das Schema nimmt jeden an."""
    faelle = [agent_status(kind_gestartet=True, requests=7, kandidaten=2), agent_status(kind_gestartet=True, requests=0, kandidaten=0),
              agent_status(kind_gestartet=True, requests=12, kandidaten=1, ende="zeitgrenze"), agent_status(kind_gestartet=True, requests=0, ende="zeitgrenze"),
              agent_status(kind_gestartet=True, requests=100, kandidaten=4, ende="request-budget"),
              agent_status(kind_gestartet=True, requests=5, kandidaten=3, ungueltig=2), agent_status(kind_gestartet=True, requests=999_999_999, kandidaten=30)]
    for kategorie in pentest_eingabe.KATEGORIEN:
        for felder in (pentest.INIT_FELDER if kategorie == "init-pruefung" else (None,)):
            for gestartet, requests in ((True, 3), (True, 0), (False, 0)):          # False: abgebrochen vor dem Kind (Token-Vorabschätzung, toter Runner)
                faelle.append(agent_status(zustand="abgebrochen", kategorie=kategorie, feld=felder, kind_gestartet=gestartet, requests=requests))
    assert len(faelle) > 3 * len(pentest_eingabe.KATEGORIEN)
    for status in faelle:
        hinweise = pentest.ergebnis_bauen(status)["hinweise"]
        daten = bericht_daten(befund(), hinweise=hinweise)
        assert bericht.pruefe_schema(daten) == [], hinweise
        md = kundenbericht.markdown_erzeugen(daten)
        assert md.count(DATEN_AN_ANTHROPIC) == (1 if status["kind_gestartet"] else 0), hinweise
        assert md.count(AGENT_SATZ) == (1 if status["kind_gestartet"] and status["requests"] >= 1 else 0), hinweise
        assert kundenbericht._eingeschraenkt(daten) == [] and "Die Prüfung war eingeschränkt" not in md, hinweise
    for kategorie in (*pentest_eingabe.VORPRUEFUNG_KATEGORIEN, "bereits-gelaufen"):          # Exit 3 und 1 von `starten`: der Agent lief nicht
        daten = bericht_daten(befund(), hinweise=[pentest_eingabe.HINWEISE[kategorie]])
        md = kundenbericht.markdown_erzeugen(daten)
        assert AGENT_SATZ not in md and "Anthropic" not in md and kundenbericht._eingeschraenkt(daten) == [], kategorie
    # TF3 (N10): auch die Hinweise des Staging-Laufs (Präfix „Pentest-Agent (Staging)“) lassen den Bericht nie als eingeschränkt erscheinen; der Zählhinweis erzeugt den Satz zu Anthropic
    for kategorie in pentest_eingabe.KATEGORIEN:
        for felder in (pentest.INIT_FELDER if kategorie == "init-pruefung" else (None,)):
            for gestartet, requests in ((True, 3), (True, 0), (False, 0)):
                status = agent_status(zustand="abgebrochen", kategorie=kategorie, feld=felder, kind_gestartet=gestartet, requests=requests)
                hinweise = pentest.ergebnis_bauen(status, "staging")["hinweise"]
                daten = bericht_daten(befund(), hinweise=hinweise)
                md = kundenbericht.markdown_erzeugen(daten)
                assert bericht.pruefe_schema(daten) == [] and kundenbericht._eingeschraenkt(daten) == [] and "Die Prüfung war eingeschränkt" not in md, hinweise
                assert md.count(DATEN_AN_ANTHROPIC) == (1 if gestartet else 0) and md.count(STAGING_SATZ) == (1 if gestartet and requests >= 1 else 0) and AGENT_SATZ not in md, hinweise
    for text in pentest_eingabe.HINWEISE_STAGING.values():          # Exit 3 von `starten --ziel`: der Agent lief nicht
        daten = bericht_daten(befund(), hinweise=[text])
        md = kundenbericht.markdown_erzeugen(daten)
        assert "Anthropic" not in md and STAGING_SATZ not in md and kundenbericht._eingeschraenkt(daten) == [], text
    # derselbe Regex wie `pentest_eingabe.ZAEHLHINWEIS_RE`: gleiche Treffer, gleiche Zahlen, auch an den Grenzen
    zaehl = pentest_eingabe.zaehlhinweis(3, 5)
    proben = [pentest_eingabe.zaehlhinweis(n, r) for n in (0, 9, 999_999_999) for r in (0, 1, 999_999_999)]
    proben += [zaehl.replace("5 Requests", z + " Requests") for z in ("05", "1000000000", "-1", "x", "", "\uff15", "1\uff15", "1 ")] + [zaehl + "\n", "x" + zaehl]
    proben += [zaehl.replace("3 Kandidaten", "3\uff15 Kandidaten"), zaehl.replace(", ", ","), zaehl.replace(": ", ":"), zaehl[:-1], zaehl.replace("Requests", "Request"),
               zaehl.replace("Kandidaten", "Kandidat"), pentest_eingabe.ungueltig_hinweis(2)]
    for text in proben:
        erwartet = pentest_eingabe.ZAEHLHINWEIS_RE.fullmatch(text)
        gefunden = kundenbericht._AGENT_ZAEHLHINWEIS.fullmatch(text)
        assert (erwartet is None) == (gefunden is None), text
        if erwartet:
            assert gefunden.groups() == erwartet.groups(), text


def test_gitleaks_titel_fest():
    md = md_von(befund(werkzeug="gitleaks", titel="Geheimer Schlüssel sk_live_abc im Commit"))
    assert "### S-1 · Kritisch · Zugangsschlüssel in der Versionsgeschichte\n" in md
    assert "sk\\_live" not in md and "Geheimer Schlüssel" not in md
    md2 = md_von(befund(werkzeug="osv-scanner", titel="Bekannte Lücke in einem Paket"))
    assert "· Bekannte Lücke in einem Paket\n" in md2


def test_titel_gekuerzt():
    lang = "x" * 130
    md = md_von(befund(titel=lang))
    assert f"### S-1 · Kritisch · {'x' * 119}…\n" in md and "x" * 120 not in md
    genau = "y" * 120
    assert f"· {genau}\n" in md_von(befund(titel=genau))
    kurz = md_von(befund(titel="z" * 119 + "_" * 5))
    assert "z" * 119 + "…\n" in kurz and "\\_" not in kurz, "Kürzung auf dem Rohwert, danach Escaping"


def test_datei_null_gesamtes_projekt():
    md = md_von(befund(datei=None, zeile=None, code_pfad=["a/b.ts:1", "c/d.ts:2"]))
    assert "**Betroffene Datei:** gesamtes Projekt" in md_zeilen(md)
    md2 = md_von(befund(datei="src/api/orders.ts"))
    assert "**Betroffene Datei:** src/api/orders.ts" in md_zeilen(md2)
    assert "orders.ts:" not in md2 and "11" not in re.search(r"\*\*Betroffene Datei:\*\* (.+)", md2).group(1)


def test_befund_felder_in_fester_reihenfolge_ohne_exploit_details():
    md = md_von(befund())
    block = md[md.index("### S-1"):]
    pos = [block.index(x) for x in ("**Risiko:** ", "**Maßnahme:** ", "**Betroffene Datei:** ", "**Nachweis:** ")]
    assert pos == sorted(pos)
    assert ZUSAMMENFASSUNG in block and MASSNAHME in block
    for geheim in ("Bearer", "poc.py", "org_id", "/api/orders/9", "Erste Zeile", "Nutzer A liest", "Mandanten-Scope", "src/lib/fetch.ts"):
        assert geheim not in md


# --- Zusammenfassung

EINORDNUNG = ("- Kritisch: von außen ohne Anmeldung oder über Kundengrenzen ausnutzbar.", "- Hoch: ausnutzbar mit Anmeldung.",
              "- Mittel: begrenzte Auswirkung.", "- Niedrig: geringe Auswirkung oder nur in Entwicklungsumgebungen.")
UNB = dict(status="unbestätigt", poc=None, code_pfad=["src/a.ts:1", "src/b.ts:2"])
HOCH = dict(ohne_anmeldung=False, mandantenuebergreifend=False)


def zus(md):
    """Management-Zusammenfassung als Fließtext, ohne die feste Einordnung der Stufen (sie nennt „ausnutzbar“ unabhängig vom Status)."""
    return " ".join(x for x in abschnitt(md, "## Management-Zusammenfassung") if x not in EINORDNUNG)


def test_zusammenfassung_singular_plural():
    md1 = md_von(befund(1))
    assert tabelle(md1) == {"Kritisch": 1, "Hoch": 0, "Mittel": 0, "Niedrig": 0}
    assert "Es besteht eine Schwachstelle der Stufe Kritisch" in zus(md1) and "bestehen" not in zus(md1)
    md3 = md_von(befund(1), befund(2), befund(3, stufe="P2"), befund(4, stufe="P2"), befund(5, stufe="P3"),
                 befund(6, stufe="P3"), befund(7, stufe="P3"), befund(8, **HOCH), befund(9, **HOCH))
    assert tabelle(md3) == {"Kritisch": 2, "Hoch": 2, "Mittel": 2, "Niedrig": 3}
    z = zus(md3)
    assert "Es bestehen zwei Schwachstellen der Stufe Kritisch" in z and "Es bestehen zwei Schwachstellen der Stufe Hoch" in z
    assert "Es bestehen zwei Schwachstellen der Stufe Mittel" in z and "Es bestehen drei Schwachstellen der Stufe Niedrig" in z
    assert "Es besteht eine Schwachstelle der Stufe Niedrig" in zus(md_von(befund(1, stufe="P3")))
    assert "Es besteht eine Schwachstelle der Stufe Hoch" in zus(md_von(befund(1, **HOCH)))
    assert "Es besteht eine Schwachstelle der Stufe Mittel" in zus(md_von(befund(1, stufe="P2")))
    for alt in ("hohe", "kritische", "mittlere", "niedrige", "1 Schwachstelle", "2 Schwachstellen"):
        assert alt not in z, alt


def test_zusammenfassung_zahlwoerter():
    """„eine“ für 1, Zahlwort für 2 bis 12, ab 13 die Ziffer."""
    woerter = ["zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn", "elf", "zwölf"]
    for n, wort in zip(range(2, 13), woerter):
        assert f"Es bestehen {wort} Schwachstellen der Stufe Kritisch" in zus(md_von(*[befund(i) for i in range(1, n + 1)])), n
    assert "Es bestehen 13 Schwachstellen der Stufe Kritisch" in zus(md_von(*[befund(i) for i in range(1, 14)]))
    assert "Es bestehen drei mögliche Schwachstellen der Stufe Hoch, die im Test nicht nachgestellt werden konnten." in \
        zus(md_von(*[befund(i, **HOCH, **UNB) for i in range(1, 4)]))


def test_zusammenfassung_kritisch_umgehend():
    assert "Lassen Sie die betroffene Stelle umgehend beheben." in zus(md_von(befund(1)))
    z = zus(md_von(befund(1, **UNB)))
    assert "Lassen Sie diese Stelle umgehend prüfen und, falls sie sich bestätigt, beheben." in z
    assert "umgehend beheben" not in z
    assert "umgehend" not in zus(md_von(befund(1, stufe="P2")))
    assert "Lassen Sie die betroffenen Stellen umgehend beheben." in zus(md_von(befund(1), befund(2)))
    assert "Lassen Sie diese Stellen umgehend prüfen und, falls sie sich bestätigen, beheben." in zus(md_von(befund(1, **UNB), befund(2, **UNB)))


def test_empfehlung_singular_nur_bei_genau_einer_schwachstelle_review2_n5_5():
    """TF4 Review 2 (N5-5): „die betroffene Stelle“ bei genau einer Schwachstelle der Stufe, sonst (auch bei bestätigt plus unbestätigt)
    „die betroffenen Stellen“."""
    for stufe, extra, sg, pl in (
            ("P1", {}, "die betroffene Stelle umgehend beheben", "die betroffenen Stellen umgehend beheben"),
            ("P1", HOCH, "die betroffene Stelle vor dem nächsten Release zu beheben", "die betroffenen Stellen vor dem nächsten Release zu beheben"),
            ("P2", {}, "die betroffene Stelle zeitnah einzuplanen und zu beheben", "die betroffenen Stellen zeitnah einzuplanen und zu beheben"),
            ("P3", {}, "die betroffene Stelle bei nächster Gelegenheit zu beheben", "die betroffenen Stellen bei nächster Gelegenheit zu beheben")):
        assert sg in zus(md_von(befund(1, stufe=stufe, **extra))), (stufe, sg)
        assert pl in zus(md_von(befund(1, stufe=stufe, **extra), befund(2, stufe=stufe, **extra))), (stufe, pl)
        assert pl in zus(md_von(befund(1, stufe=stufe, **extra), befund(2, stufe=stufe, **extra, **UNB))), (stufe, "gemischt")
    for stufe, extra, sg, pl in (
            ("P1", HOCH, "die betroffene Stelle vor dem nächsten Release zu prüfen und bei Bestätigung zu beheben",
             "die betroffenen Stellen vor dem nächsten Release zu prüfen und bei Bestätigung zu beheben"),
            ("P2", {}, "die betroffene Stelle zeitnah zu prüfen und bei Bestätigung zu beheben",
             "die betroffenen Stellen zeitnah zu prüfen und bei Bestätigung zu beheben"),
            ("P3", {}, "die betroffene Stelle bei nächster Gelegenheit zu prüfen und bei Bestätigung zu beheben",
             "die betroffenen Stellen bei nächster Gelegenheit zu prüfen und bei Bestätigung zu beheben")):
        assert sg in zus(md_von(befund(1, stufe=stufe, **extra, **UNB))), (stufe, sg)
        assert pl in zus(md_von(befund(1, stufe=stufe, **extra, **UNB), befund(2, stufe=stufe, **extra, **UNB))), (stufe, pl)


def test_zusammenfassung_ausnutzbar_nur_bestaetigt():
    z = zus(md_von(befund(1, **UNB), befund(2, stufe="P2", **UNB)))
    assert "ausnutzbar" not in z
    assert "eine mögliche Schwachstelle der Stufe Kritisch" in z and "eine mögliche Schwachstelle der Stufe Mittel" in z
    z = zus(md_von(befund(1)))
    assert "ausnutzbar" in z and "mögliche Schwachstelle" not in z
    for stufe in ("P2", "P3"):
        assert "ausnutzbar" in zus(md_von(befund(1, stufe=stufe)))
    # gemischter Status in einer Stufe: ein Satz je Status (R1-K11), danach die Empfehlung für die bestätigte Lage (N15/N16)
    z = zus(md_von(befund(1), befund(2), befund(3, **UNB)))
    assert "Es bestehen zwei Schwachstellen der Stufe Kritisch" in z and "ausnutzbar" in z
    assert "Es besteht eine mögliche Schwachstelle der Stufe Kritisch" in z
    assert z.count("umgehend beheben") == 1 and "umgehend prüfen" not in z


def test_zusammenfassung_empfehlung_je_stufe_und_status():
    """N15/N16: je Stufe gilt bei gemischtem Status die Empfehlung für bestätigte Lagen, bei nur unbestätigt die zum Prüfen."""
    for stufe, extra, best, unbest in (
            ("P1", HOCH, "vor dem nächsten Release zu beheben", "vor dem nächsten Release zu prüfen und bei Bestätigung zu beheben"),
            ("P2", {}, "zeitnah einzuplanen und zu beheben", "zeitnah zu prüfen und bei Bestätigung zu beheben"),
            ("P3", {}, "bei nächster Gelegenheit zu beheben", "bei nächster Gelegenheit zu prüfen und bei Bestätigung zu beheben")):
        nur_best = zus(md_von(befund(1, stufe=stufe, **extra)))
        nur_unb = zus(md_von(befund(1, stufe=stufe, **extra, **UNB)))
        gemischt = zus(md_von(befund(1, stufe=stufe, **extra), befund(2, stufe=stufe, **extra, **UNB)))
        assert best in nur_best and unbest not in nur_best
        assert unbest in nur_unb and best not in nur_unb
        assert best in gemischt and unbest not in gemischt, (stufe, gemischt)


def test_zusammenfassung_ton_der_bausteine():
    z = zus(md_von(befund(1), befund(2), befund(3, stufe="P2"), befund(4, stufe="P2"), befund(5, stufe="P3"), befund(6, stufe="P3")))
    assert "Mandanten" not in z
    assert "die ohne Anmeldung oder über die Grenzen zwischen Kundenkonten hinweg ausnutzbar sind" in z
    assert "deren Auswirkungen aber begrenzt bleiben" in z and "deren Auswirkungen aber gering sind" in z
    assert "deren Auswirkung aber begrenzt bleibt" in zus(md_von(befund(1, stufe="P2")))
    assert "deren Auswirkung aber gering ist" in zus(md_von(befund(1, stufe="P3")))
    assert "die ohne Anmeldung oder über die Grenzen zwischen Kundenkonten hinweg ausnutzbar ist" in zus(md_von(befund(1)))


def test_empfehlungen_in_sie_form():
    """Jede Empfehlung enthält „Sie“ oder beginnt mit „Wir empfehlen“; Du-Imperative („Prüfe“, „Plane“) erkennt text_verstoesse nicht."""
    for stufe, (_auswirkung, best, unbest) in kundenbericht._STUFE_TEXT.items():
        for satz in (*best, *unbest):                     # je Empfehlung Singular und Plural
            assert satz.startswith("Wir empfehlen") or re.search(r"\bSie\b", satz), (stufe, satz)
        assert len(best) == 2 and len(unbest) == 2
    assert set(kundenbericht._STUFE_TEXT) == set(kundenbericht.KUNDENSTUFEN)


def test_einordnung_der_stufen_nach_der_tabelle():
    for md in (md_von(befund(1)), md_von(befund(1, status="verdacht"))):          # auch ohne gelistete Befunde
        z = abschnitt(md, "## Management-Zusammenfassung")
        gefunden = [x for x in z if x in EINORDNUNG]
        assert gefunden == list(EINORDNUNG), z
        letzte_tabellenzeile = max(i for i, x in enumerate(z) if x.startswith("| "))
        assert z.index(EINORDNUNG[0]) > letzte_tabellenzeile
    md = md_von(befund(1))
    z = abschnitt(md, "## Management-Zusammenfassung")
    assert z.index(EINORDNUNG[-1]) < next(i for i, x in enumerate(z) if x.startswith("Es besteht"))


def test_befunde_nach_dringlichkeit_sortiert_satz():
    md = md_von(befund(1))
    assert abschnitt(md, "## Befunde")[:2] == ["", "Die Befunde sind nach Dringlichkeit sortiert."]
    ohne = md_von(befund(1, status="verdacht"))
    assert "nach Dringlichkeit sortiert" not in ohne


def test_zusammenfassung_ohne_befunde_entwarnung():
    md = md_von(befund(1, status="verworfen", grund="Kein Fehler"))
    assert tabelle(md) == {"Kritisch": 0, "Hoch": 0, "Mittel": 0, "Niedrig": 0}
    assert "In der geprüften Version wurden keine ausnutzbaren Schwachstellen gefunden." in zus(md)
    assert "Die Prüfung war eingeschränkt" not in md


# --- Eingeschränkte Prüfung

EINGESCHRAENKT = [
    ("gitleaks fehlt (Standardausnahmen)", "die Suche nach Zugangsschlüsseln war nicht möglich"),
    ("osv-scanner fehlt", "der Abgleich der Abhängigkeiten war nicht möglich"),
    ("abhaengigkeiten fehlgeschlagen (Exit 2)", "der Abgleich der Abhängigkeiten war nicht möglich"),
    ("lieferkette fehlgeschlagen (Exit 1)", "die Prüfung der Build-Konfiguration war nicht möglich"),
    ("docker-fehlt", "die Nachstellung in einer Testumgebung war nicht möglich"), ("build-fehler", "die Nachstellung in einer Testumgebung war nicht möglich"),
    ("build-timeout", "die Nachstellung in einer Testumgebung war nicht möglich"),
    ("start-fehler", "die Nachstellung in einer Testumgebung war nicht möglich"), ("lockfile-fehlt", "die Nachstellung in einer Testumgebung war nicht möglich"),
    ("lockfile-fremde-quelle", "die Nachstellung in einer Testumgebung war nicht möglich"), ("nicht-npm", "die Nachstellung in einer Testumgebung war nicht möglich"),
    ("Zeitbudget von bericht.py kontext erschöpft", "einzelne Prüfungen konnten wegen des Zeitlimits nicht abgeschlossen werden"),
    ("ki.py erkennen fehlgeschlagen (Exit 1)", "die Prüfung der KI-Funktionen war nicht möglich"),
    ("Modell-Mock nicht möglich: kein Modell", "die Prüfung der KI-Funktionen war nicht möglich"),
    ("Prüfung nicht abgeschlossen (Zwischenstand vor dem Pentest-Agenten)", "einzelne Funde waren noch nicht abschließend geprüft"),
]
SATZ_ENDE = ". Das Ergebnis ist deshalb nicht vollständig."


def einschraenkung(text):
    """Der Satz zur eingeschränkten Prüfung (TF4 Review 2, N5-5: keine verschachtelte Klammer; jeder Eintrag sagt, was eingeschränkt war)."""
    return f"Die Prüfung war eingeschränkt: {text}{SATZ_ENDE}"


@pytest.mark.parametrize("hinweis,text", EINGESCHRAENKT)
def test_eingeschraenkt_tabelle(hinweis, text):
    md = md_von(befund(), hinweise=[hinweis])
    satz = [x for x in abschnitt(md, "## Umfang und Grenzen") if x.startswith("Die Prüfung war eingeschränkt")]
    assert satz == [einschraenkung(text)]
    assert "(" not in satz[0] and ")" not in satz[0], "keine Klammer im Satz (auch keine verschachtelte)"


def test_eingeschraenkt_mehrere_hinweise():
    md = md_von(befund(), hinweise=["KI-Prüfpunkte: angewendet (sdk)", "gitleaks fehlt (nicht im PATH)", "osv-scanner fehlt", "docker-fehlt",
                                    "build-fehler", "Zeitbudget erschöpft", "ki.py erkennen fehlgeschlagen (Exit 1)", "Modell-Mock nicht möglich: x",
                                    "gitleaks-Standardausnahmen nicht geprüft: abc", "native-module"], teilpfad="apps/web")
    satz = next(x for x in abschnitt(md, "## Umfang und Grenzen") if x.startswith("Die Prüfung war eingeschränkt"))
    teile = ["geprüft wurde nur der Teilbereich apps/web", "die Suche nach Zugangsschlüsseln war nicht möglich", "der Abgleich der Abhängigkeiten war nicht möglich",
             "die Nachstellung in einer Testumgebung war nicht möglich", "einzelne Prüfungen konnten wegen des Zeitlimits nicht abgeschlossen werden",
             "die Prüfung der KI-Funktionen war nicht möglich"]
    for text in teile:
        assert satz.count(text) == 1, (text, satz)
    assert "Build-Konfiguration" not in satz
    assert satz == einschraenkung("; ".join(teile)), "Reihenfolge der Tabelle, getrennt mit Semikolon"
    assert "(" not in satz
    # nichts zutreffend: kein Satz (auch kein Treffer auf bloße Erwähnung ähnlicher Hinweise)
    ohne = md_von(befund(), hinweise=["KI-Prüfpunkte: nicht anwendbar (kein LLM- oder Agenten-SDK in package.json)", "native-module"])
    assert "Die Prüfung war eingeschränkt" not in ohne


def test_replay_hinweise_schraenken_nicht_ein():
    """§ 4.12 Nr. 4: `_eingeschraenkt` wertet Teilstrings der Hinweise (u. a. „zeitbudget“). Ein Replay-Hinweis, der einen Eintrag der Tabelle auslöste, ließe die
    Management-Zusammenfassung als eingeschränkt erscheinen, obwohl das Replay nur ein Zusatzbeleg ist. Die Texte kommen aus den Konstanten von `replay.py`
    (nicht als Kopie), `init-pruefung` mit jedem Feld; sie gehen unverändert in `bericht.hinweise`, das Schema muss sie also annehmen."""
    texte = [h.format(feld=f) for h in replay.HINWEISE.values() for f in replay.INIT_FELDER]
    texte += [replay.HINWEIS_OHNE_ERGEBNIS_ZEITGRENZE.format(befund="S-1"), replay.HINWEIS_OHNE_ERGEBNIS_FEHLER.format(befund="S-2"),
              replay.HINWEIS_KEIN_MITSCHNITT.format(befund="S-12")]
    texte += ["Injection-Replay: kein bestätigter K1-, K2- oder K4-Befund, nichts nachgestellt", "replay.py starten fehlgeschlagen (Exit 1)"]      # feste Texte der Hauptsession
    texte = list(dict.fromkeys(texte))
    assert len(texte) > len(replay.HINWEISE), "init-pruefung nennt das Feld"
    for text in texte:
        assert kundenbericht._eingeschraenkt(bericht_daten(hinweise=[text])) == [], text
    daten = bericht_daten(befund(**KI, replay={"modell": "Claude Sonnet 5.5", "versuche": 3, "gefolgt": 3}), hinweise=texte)
    assert bericht.pruefe_schema(daten) == []
    md = kundenbericht.markdown_erzeugen(daten)
    assert "Die Prüfung war eingeschränkt" not in md and "In der geprüften Version wurden keine" not in md


def test_eingeschraenkt_keine_befunde_kein_entwarnungssatz():
    md = md_von(befund(1, status="verworfen", grund="Kein Fehler"), hinweise=["gitleaks fehlt (nicht im PATH)"])
    z = zus(md)
    assert "keine ausnutzbaren Schwachstellen" not in md and "keine Schwachstellen" not in md
    assert einschraenkung("die Suche nach Zugangsschlüsseln war nicht möglich") in z
    assert "Die Prüfung war eingeschränkt" in "\n".join(abschnitt(md, "## Umfang und Grenzen"))
    assert tabelle(md) == {"Kritisch": 0, "Hoch": 0, "Mittel": 0, "Niedrig": 0}


def test_teilpfad_eingeschraenkt():
    md = md_von(befund(1, status="verworfen", grund="Kein Fehler"), teilpfad="apps/web")
    assert "In der geprüften Version wurden keine ausnutzbaren Schwachstellen gefunden." not in md
    assert einschraenkung("geprüft wurde nur der Teilbereich apps/web") in md
    kopf = md_zeilen(md)[:abschnitt_ende(md)]
    assert any("nur der Teilbereich apps/web" in x for x in kopf)
    mit = md_von(befund(), teilpfad="apps/web")
    assert einschraenkung("geprüft wurde nur der Teilbereich apps/web") in abschnitt(mit, "## Umfang und Grenzen")


def test_teilpfad_im_eingeschraenkt_satz_escaped():
    """M22: der Teilpfad im Satz „Die Prüfung war eingeschränkt“ geht wie im Kopf durch escape()."""
    md = md_von(befund(), teilpfad="apps/web_ui")
    satz = einschraenkung("geprüft wurde nur der Teilbereich apps/web\\_ui")
    assert satz in abschnitt(md, "## Umfang und Grenzen")
    assert satz in abschnitt(md, "## Management-Zusammenfassung")


def test_eingeschraenkt_satz_auch_am_ende_der_zusammenfassung_mit_befunden():
    """TF4 Review 2 (I4): bei eingeschränkter Prüfung steht der Satz am Ende der Management-Zusammenfassung und unter „Umfang und Grenzen“."""
    md = md_von(befund(), hinweise=["osv-scanner fehlt"])
    satz = einschraenkung("der Abgleich der Abhängigkeiten war nicht möglich")
    z = [x for x in abschnitt(md, "## Management-Zusammenfassung") if x]
    assert z[-1] == satz and z.count(satz) == 1
    assert abschnitt(md, "## Umfang und Grenzen").count(satz) == 1
    assert md.count(satz) == 2
    assert md_von(befund(), hinweise=[]).count("Die Prüfung war eingeschränkt") == 0


# --- Aufbau

def test_abschnittsfolge_und_fuss():
    md = md_von(befund(1), befund(2, stufe="P3"))
    ueberschriften = [x for x in md_zeilen(md) if x.startswith("#") and not x.startswith("###")]
    assert ueberschriften == ["# Manibase · Sicherheitsprüfung Portal", "## Management-Zusammenfassung", "## Befunde", "## Umfang und Grenzen"]
    assert md_zeilen(md).index("## Befunde") < md.splitlines().index("### S-1 · Kritisch · Fremde Bestellungen einsehbar") < md_zeilen(md).index("## Umfang und Grenzen")
    assert md.endswith("\n\nManibase · vertraulich\n") and md.count("Manibase · vertraulich") == 1
    grenzen = "\n".join(abschnitt(md, "## Umfang und Grenzen"))
    for satz in ("Geprüft wurde der oben unter „Geprüfter Stand (Commit)“ genannte Stand.", "Code-Analyse durch KI-Agenten", "isolierten Testumgebung ohne Zugriff auf Produktivsysteme",
                 "keine Garantie auf Vollständigkeit", "Der technische Bericht mit Details liegt Manibase vor.",
                 "Nach Umsetzung der Maßnahmen empfehlen wir eine erneute Prüfung."):
        assert satz in grenzen, satz


def test_ohne_befunde_befunde_abschnitt_bleibt():
    md = md_von(befund(1, status="verdacht"))
    assert "## Befunde" in md and "### " not in md


# --- Escaping (nur escape() und die Ausgabe; kein pandoc)

SONDER = ("Titel [Klick](http://x.example/a)", "![Bild](http://x.example/b.png)", "<img src=x onerror=1> <b>fett</b>",
          "Titel {.klasse width=10}", "[Text]{.klasse}", "Titel ##", "# Überschrift", "*kursiv* _kursiv_ `code` ~~weg~~ $x$ ^hoch^ @quelle &amp; a|b")


def test_escaping_link():
    e = kundenbericht.escape("Titel [Klick](http://x.example/a)")
    assert e == "Titel \\[Klick\\](http://x.example/a)"
    assert not re.search(r"(?<!\\)\[|(?<!\\)\]", e)


def test_escaping_bild():
    e = kundenbericht.escape("![Bild](http://x.example/b.png)")
    assert e.startswith("\\!\\[") and not re.search(r"(?<!\\)[!\[\]]", e)


def test_escaping_html():
    e = kundenbericht.escape("<img src=x onerror=1> <b>fett</b>")
    assert not re.search(r"(?<!\\)[<>]", e) and e.startswith("\\<img")


def test_escaping_attribut_klammer():
    e = kundenbericht.escape("Titel {.klasse width=10}")
    assert not re.search(r"(?<!\\)[{}]", e)


def test_escaping_span():
    e = kundenbericht.escape("[Text]{.klasse}")
    assert e == "\\[Text\\]\\{.klasse\\}"


def test_escaping_atx_schluss():
    assert kundenbericht.escape("Titel ##") == "Titel \\#\\#"
    assert kundenbericht.escape("# Überschrift").startswith("\\#")


def test_escaping_in_ausgabe_und_daten_nie_am_zeilenanfang():
    daten = bericht_daten(befund(titel="Tit [a](b) {.c} <i> #", zusammenfassung="ZQX " + "[Link](http://x.example) " * 3 + "ende ende ende ende",
                                 massnahme="Wir empfehlen, ZQX _fett_ und `code` zu entfernen.", datei="src/a_b/c*.ts"),
                          projekt="ZQX_Projekt [x]", teilpfad="ZQX/dir_1")
    md = kundenbericht.markdown_erzeugen(daten)
    assert "### S-1 · Kritisch · Tit \\[a\\](b) \\{.c\\} \\<i\\> \\#\n" in md
    assert "**Betroffene Datei:** src/a\\_b/c\\*.ts" in md_zeilen(md)
    assert "**Maßnahme:** Wir empfehlen, ZQX \\_fett\\_ und \\`code\\` zu entfernen." in md_zeilen(md)          # M19
    assert md.startswith("# Manibase · Sicherheitsprüfung ZQX\\_Projekt \\[x\\]\n")
    for zeile in md_zeilen(md):
        assert not zeile.startswith("ZQX"), zeile
        assert not zeile.startswith(("[", "!", "<", "{", ">", "`", "~", "ZQX")), zeile
    assert not re.search(r"(?<![\\])\[[^\]]*\]\(", md.replace("\\[", "")), "kein Link aus Daten"
    assert "<" not in md.replace("\\<", "") and ">" not in md.replace("\\>", "")


# --- Feste Texte

NEUTRAL = "Platzhalter"


def neutral_daten(n=2, status=("bestätigt", "unbestätigt"), **kopf):
    """Berichte über alle Stufen, Singular und Plural, je `status` (Standard: beide); Datenfelder sind neutrale Platzhalter."""
    unb = dict(status="unbestätigt", poc=None, code_pfad=["src/a.ts:1", "src/b.ts:2"])
    bef = []
    nr = 0
    for stufe, kritisch in (("P1", True), ("P1", False), ("P2", False), ("P3", False)):
        for extra in ({"bestätigt": {}, "unbestätigt": unb}[st] for st in status):
            for _ in range(n):
                nr += 1
                bef.append(befund(nr, stufe=stufe, ohne_anmeldung=kritisch, mandantenuebergreifend=False, titel=NEUTRAL,
                                  zusammenfassung=NEUTRAL * 5, massnahme=NEUTRAL * 3, datei=NEUTRAL, **extra))
    d = bericht_daten(*bef, projekt=NEUTRAL, hinweise=[h for h, _ in EINGESCHRAENKT], teilpfad=NEUTRAL)
    d.update(kopf)
    return d


def feste_texte_faelle():
    yield neutral_daten(1)
    yield neutral_daten(2)
    for status in (("bestätigt",), ("unbestätigt",)):          # reiner Status je Stufe: sonst läuft die jeweils andere Empfehlung nie (N01 bis N03, M45)
        yield neutral_daten(1, status=status)
        yield neutral_daten(2, status=status)
    yield neutral_daten(befunde=[], hinweise=[], teilpfad=None)
    yield neutral_daten(befunde=[], hinweise=[], teilpfad=NEUTRAL)
    yield neutral_daten(befunde=[], hinweise=["gitleaks fehlt"], teilpfad=None)
    yield neutral_daten(projekt=None, ordner=NEUTRAL, hinweise=[], teilpfad=None)
    yield neutral_daten(projekt=None, ordner=None, hinweise=[], teilpfad=None)
    for h, _ in EINGESCHRAENKT:
        yield neutral_daten(hinweise=[h], teilpfad=None)
    b = [befund(1, titel=NEUTRAL, zusammenfassung=NEUTRAL * 5, massnahme=NEUTRAL * 3, datei=None, werkzeug=w) for w in ("gitleaks", "osv-scanner", "lieferkette")]
    for i, x in enumerate(b, 1):
        x["id"] = f"S-{i}"
    yield neutral_daten(befunde=b, hinweise=[], teilpfad=None)
    yield neutral_daten(befunde=[befund(1, annahme_modell=True, titel=NEUTRAL, zusammenfassung=NEUTRAL * 5, massnahme=NEUTRAL * 3, datei=NEUTRAL)])


def test_feste_texte_ohne_du_und_spuren():
    anzahl = 0
    for daten in feste_texte_faelle():
        md = kundenbericht.markdown_erzeugen(daten)
        anzahl += 1
        # text_verstoesse prüft höchstens die ersten 5000 Zeichen eines Textes; bei langen Berichten trägt die zeilenweise Prüfung unten die Last
        assert bericht.text_verstoesse(md) == [], (anzahl, bericht.text_verstoesse(md))
        for zeile in md_zeilen(md):
            assert not re.search(r"\b(GET|POST|PUT|PATCH|DELETE)\s+/", zeile)
    assert anzahl >= 24
    # Bausteine einzeln: jede Zeile aus allen Fällen auch ohne Markdown-Zeichen geprüft
    texte = {z for d in feste_texte_faelle() for z in md_zeilen(kundenbericht.markdown_erzeugen(d))}
    assert any("Es bestehen zwei Schwachstellen der Stufe Kritisch" in t for t in texte)
    for stufe in kundenbericht.KUNDENSTUFEN:               # alle Empfehlungen sind in den Fällen enthalten und bestehen die Prüfung
        for satz in (*kundenbericht._STUFE_TEXT[stufe][1], *kundenbericht._STUFE_TEXT[stufe][2]):
            assert bericht.text_verstoesse(satz) == [], satz
            if "Stellen" in satz:                              # der Plural steht in den Fällen, der Singular in `test_empfehlung_singular_…`
                assert any(satz in t for t in texte), satz
    for t in texte:
        assert bericht.text_verstoesse(t) == [], t


def test_feste_texte_enthalten_keine_nachtraeglichen_datenwerte():
    """Mit Platzhalter-Daten besteht jede Zeile entweder aus festem Text oder trägt den Platzhalter hinter einem festen Präfix."""
    md = kundenbericht.markdown_erzeugen(neutral_daten())
    for zeile in md_zeilen(md):
        if NEUTRAL in zeile:
            assert zeile.startswith(("# Manibase · Sicherheitsprüfung ", "### S-", "**Risiko:** ", "**Maßnahme:** ", "**Betroffene Datei:** ",
                                     "**Geprüfter Bereich:** ", "Die Prüfung war eingeschränkt: ", "**Geprüfter Bereich:** ")), zeile


def test_erstellen_schreibt_neues_markdown(tmp_path):
    pfad = schreibe(tmp_path / "out", bericht_daten(befund(1), befund(2, stufe="P3")), name=BASIS + ".json")
    p = lauf(pfad)
    assert p.returncode == 3, p.stdout + p.stderr
    md = open(kunde_pfad(pfad, "md"), encoding="utf-8").read()
    assert "## Management-Zusammenfassung" in md and "## Umfang und Grenzen" in md and md.endswith("Manibase · vertraulich\n")


# ====================================================================================== Teil 3: PDF-Kette

SHIM = '''#!@@PYTHON@@
import json, os, sys, time
cfg = json.load(open("@@CFG@@"))
with open(cfg["log"], "a") as f:
    f.write(json.dumps({"name": cfg["name"], "argv": sys.argv, "cwd": os.getcwd(), "env": dict(os.environ)}) + "\\n")
if cfg.get("schlaf"):
    time.sleep(cfg["schlaf"])
args = sys.argv[1:]
if cfg["name"] == "pandoc":
    ziel = args[args.index("-o") + 1]
    vorlage = open(args[args.index("--template") + 1], encoding="utf-8").read()
    html = cfg["html"] if "html" in cfg else vorlage.replace("$pagetitle$", "Titel").replace("$body$", cfg.get("body", "<h1>Kopf</h1>"))
    if cfg.get("schreiben", True):
        open(ziel, "w", encoding="utf-8").write(html)
elif cfg.get("pdf") is not None:
    open(args[-1], "wb").write(cfg["pdf"].encode("latin-1"))
sys.stderr.write(cfg.get("stderr", ""))
sys.exit(cfg.get("rc", 0))
'''
PDF_OK = "%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n"


def attrappen(tmp_path, pandoc=None, weasyprint=None, name="shim"):
    """Legt Attrappen als Skripte in einen eigenen Ordner (nur dieser steht im PATH). None = das Werkzeug fehlt, dict = Verhalten
    der Attrappe. Sie protokollieren Argumente, cwd und Umgebung in einer Logdatei. Gibt (Umgebung für `lauf`, Logdatei) zurück."""
    ordner = tmp_path / name
    ordner.mkdir(exist_ok=True)
    log = ordner / "log.jsonl"
    for werkzeug, cfg in (("pandoc", pandoc), ("weasyprint", weasyprint)):
        if cfg is None:
            continue
        cfgdatei = ordner / f"{werkzeug}.cfg.json"
        cfgdatei.write_text(json.dumps({"pdf": PDF_OK, **cfg, "name": werkzeug, "log": str(log)}), encoding="utf-8")
        skript = ordner / werkzeug
        skript.write_text(SHIM.replace("@@PYTHON@@", sys.executable).replace("@@CFG@@", str(cfgdatei)), encoding="utf-8")
        skript.chmod(0o755)
    return {"SECURITY_AUDIT_OHNE": "", "PATH": str(ordner)}, log


def protokoll(log):
    return [json.loads(z) for z in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


def aufruf(log, name):
    treffer = [e for e in protokoll(log) if e["name"] == name]
    assert len(treffer) == 1, treffer
    return treffer[0]


def real(pfad):
    """macOS: /var ist ein Link auf /private/var; getcwd() im Kindprozess liefert die aufgelöste Form."""
    return os.path.realpath(pfad)


def beide(**kw):
    return {"pandoc": kw.get("pandoc", {}), "weasyprint": kw.get("weasyprint", {})}


@pytest.fixture
def bericht_pfad(tmp_path):
    return schreibe(tmp_path / "out", bericht_daten())


# ------------------------------------------------------------------------------------ Template

def test_template_aufbau():
    text = open(kundenbericht.TEMPLATE, encoding="utf-8").read()
    assert '<html lang="de">' in text and text.count("<style>") == 1 and text.count("</style>") == 1
    css = text.split("<style>")[1].split("</style>")[0]
    assert "$" not in css, "pandoc-Template-Syntax im CSS"
    assert "size: A4" in css and "counter(page)" in css and "@bottom-center" in css
    assert not re.search(r"url\(|@import|https?:|//", css), "keine externen Ressourcen"
    assert "$pagetitle$" in text and "$body$" in text and text.count("$") == 4


def test_template_style_ist_der_sollwert_der_html_pruefung():
    assert kundenbericht.html_pruefen(html_mit("<p>x</p>")) == []


# ------------------------------------------------------------------------------------ Aufruf der Werkzeuge

def test_erfolg_beide_werkzeuge_in_reihenfolge(tmp_path, bericht_pfad):
    env, log = attrappen(tmp_path, **beide())
    p = lauf(bericht_pfad, env=env)
    assert p.returncode == 0, p.stdout + p.stderr
    assert zeilen(p) == ["kunde-md: " + kunde_pfad(bericht_pfad, "md"), "kunde-pdf: " + kunde_pfad(bericht_pfad, "pdf")]
    assert [e["name"] for e in protokoll(log)] == ["pandoc", "weasyprint"]
    assert open(kunde_pfad(bericht_pfad, "pdf"), "rb").read() == PDF_OK.encode()
    assert inhalt(tmp_path / "out") == [BASIS + "-kunde.md", BASIS + "-kunde.pdf", BASIS + ".json"]


PANDOC_ERWEITERUNGEN = ("markdown-smart-auto_identifiers-yaml_metadata_block-pandoc_title_block-citations-tex_math_dollars-implicit_figures"
                        "-raw_html-raw_attribute-raw_tex-header_attributes-bracketed_spans-fenced_divs-link_attributes"
                        "-native_spans-native_divs-fenced_code_attributes-inline_code_attributes-footnotes-inline_notes")


def test_pandoc_args(tmp_path, bericht_pfad):
    env, log = attrappen(tmp_path, **beide())
    assert lauf(bericht_pfad, env=env).returncode == 0
    e = aufruf(log, "pandoc")
    argv = e["argv"]
    assert os.path.isabs(argv[0]) and os.path.basename(argv[0]) == "pandoc", "absoluter Werkzeugpfad"
    assert "--sandbox" in argv
    assert argv[argv.index("--from") + 1] == PANDOC_ERWEITERUNGEN
    assert argv[argv.index("--to") + 1] == "html5"
    assert argv[argv.index("--template") + 1] == kundenbericht.TEMPLATE and os.path.isabs(kundenbericht.TEMPLATE)
    assert argv[argv.index("--metadata") + 1] == "pagetitle=Manibase · Sicherheitsprüfung Portal"
    assert not {"-V", "--variable", "--title"} & set(argv) and not any(a.startswith(("--variable", "--metadata=title", "title=")) for a in argv)
    assert "--columns=1000" in argv
    assert argv[-1] == kunde_pfad(bericht_pfad, "md") and os.path.isabs(argv[-1]), "Eingabe per absolutem Pfad, nicht per stdin"
    ausgabe = argv[argv.index("-o") + 1]
    assert real(os.path.dirname(ausgabe)) == real(e["cwd"]) and ausgabe.endswith(".html")


def test_weasyprint_args(tmp_path, bericht_pfad):
    env, log = attrappen(tmp_path, **beide())
    assert lauf(bericht_pfad, env=env).returncode == 0
    e, pe = aufruf(log, "weasyprint"), aufruf(log, "pandoc")
    argv = e["argv"]
    assert os.path.isabs(argv[0]) and os.path.basename(argv[0]) == "weasyprint"
    assert argv[1:3] == ["--allowed-protocols", ""], "kein Protokoll erlaubt"
    eingabe, ausgabe = argv[3:]
    assert eingabe == pe["argv"][pe["argv"].index("-o") + 1], "weasyprint liest genau die von pandoc geschriebene Datei"
    assert real(os.path.dirname(eingabe)) == real(os.path.dirname(ausgabe)) == real(e["cwd"]) == real(pe["cwd"])


def test_cwd_ist_eigener_tempordner_und_wird_aufgeraeumt(tmp_path, bericht_pfad):
    env, log = attrappen(tmp_path, **beide())
    assert lauf(bericht_pfad, env=env).returncode == 0
    cwd = aufruf(log, "pandoc")["cwd"]
    assert os.path.basename(cwd).startswith("kunde-pdf-")
    assert os.path.realpath(os.path.dirname(cwd)) == os.path.realpath(tempfile.gettempdir())
    assert cwd not in (str(tmp_path / "out"), os.getcwd())
    assert not os.path.exists(cwd), "Temp-Ordner entfernt"


@pytest.mark.parametrize("pandoc,weasyprint", [({"rc": 1}, {}), ({"body": "<img src=x>"}, {}), ({}, {"rc": 1}), ({}, {"stderr": "Error: x"}),
                                               ({}, {"pdf": None}), ({"schlaf": 30}, {})])
def test_tempordner_aufgeraeumt(tmp_path, bericht_pfad, pandoc, weasyprint):
    """Auch nach jedem Fehlerpfad: der eigene Temp-Ordner ist weg, im Zielordner bleibt kein Rest."""
    env, log = attrappen(tmp_path, pandoc=pandoc, weasyprint=weasyprint)
    p = lauf(bericht_pfad, env={**env, "SECURITY_AUDIT_KUNDE_BUDGET": "3" if pandoc.get("schlaf") else "90"})
    assert p.returncode == 4, p.stdout + p.stderr
    cwds = {e["cwd"] for e in protokoll(log)}
    assert len(cwds) == 1 and not os.path.exists(cwds.pop())
    assert inhalt(tmp_path / "out") == [BASIS + "-kunde.md", BASIS + ".json"]


def test_werkzeug_umgebung_ohne_proxy(tmp_path, monkeypatch, bericht_pfad):
    """R1-W6/K3: die Umgebung der Werkzeuge ist eine Whitelist; Proxy, PYTHONPATH und fremde Variablen kommen nicht an."""
    for k, v in (("HTTPS_PROXY", "http://p:1"), ("http_proxy", "http://p:1"), ("ALL_PROXY", "http://p:1"), ("NO_PROXY", "x"),
                 ("PYTHONPATH", "/nirgends"), ("PYTHONSTARTUP", "/nirgends"), ("GEHEIMNIS_X", "wert"), ("LANG", "de_DE.UTF-8")):
        monkeypatch.setenv(k, v)
    env, log = attrappen(tmp_path, **beide())
    assert lauf(bericht_pfad, env=env).returncode == 0
    for name in ("pandoc", "weasyprint"):
        e = aufruf(log, name)
        umgebung = e["env"]
        assert not [k for k in umgebung if "PROXY" in k.upper()] and not any(k.startswith("PYTHON") for k in umgebung)
        assert "GEHEIMNIS_X" not in umgebung
        assert umgebung["PATH"] == env["PATH"] and umgebung["LANG"] == "de_DE.UTF-8"
        assert real(umgebung["HOME"]) == real(umgebung["TMPDIR"]) == real(e["cwd"])
        assert set(umgebung) <= {"PATH", "LANG", "LC_ALL", "HOME", "TMPDIR", "LC_CTYPE", "PWD", "__CF_USER_TEXT_ENCODING", "__PYVENV_LAUNCHER__"}, sorted(umgebung)


def test_werkzeug_env_funktion(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "x")
    monkeypatch.delenv("LC_ALL", raising=False)
    assert kundenbericht._werkzeug_env("/t") == {"PATH": os.environ["PATH"], "HOME": "/t", "TMPDIR": "/t", **({"LANG": os.environ["LANG"]} if "LANG" in os.environ else {})}


# ------------------------------------------------------------------------------------ TF4-D5: Werkzeug fehlt

def test_weasyprint_fehlt_exit3_markdown_liegt(tmp_path, bericht_pfad):
    env, log = attrappen(tmp_path, pandoc={})
    p = lauf(bericht_pfad, env=env)
    assert p.returncode == 3, p.stdout + p.stderr
    assert zeilen(p) == ["kategorie: pdf-werkzeug-fehlt", "kunde-md: " + kunde_pfad(bericht_pfad, "md"), "Werkzeug fehlt: weasyprint"]
    assert protokoll(log) == [], "pandoc wurde nicht aufgerufen: Werkzeuge werden vor dem ersten Kindprozess geprüft"
    assert inhalt(tmp_path / "out") == [BASIS + "-kunde.md", BASIS + ".json"]


def test_pandoc_fehlt_exit3(tmp_path, bericht_pfad):
    env, log = attrappen(tmp_path, weasyprint={})
    p = lauf(bericht_pfad, env=env)
    assert p.returncode == 3, p.stdout + p.stderr
    assert zeilen(p) == ["kategorie: pdf-werkzeug-fehlt", "kunde-md: " + kunde_pfad(bericht_pfad, "md"), "Werkzeug fehlt: pandoc"]
    assert protokoll(log) == []
    assert inhalt(tmp_path / "out") == [BASIS + "-kunde.md", BASIS + ".json"]


def test_werkzeug_ausgeschlossen_per_umgebung_exit3(tmp_path, bericht_pfad):
    env, log = attrappen(tmp_path, **beide())
    p = lauf(bericht_pfad, env={**env, "SECURITY_AUDIT_OHNE": "WeasyPrint"})
    assert p.returncode == 3 and zeilen(p)[-1] == "Werkzeug fehlt: weasyprint" and protokoll(log) == []


@pytest.mark.parametrize("kaputt", ["pandoc", "weasyprint"])
def test_werkzeug_nicht_startbar_exit3(tmp_path, bericht_pfad, kaputt):
    env, log = attrappen(tmp_path, **beide())
    (tmp_path / "shim" / kaputt).write_text("#!/nicht/vorhanden/interpreter\n")
    p = lauf(bericht_pfad, env=env)
    assert p.returncode == 3, p.stdout + p.stderr
    assert zeilen(p) == ["kategorie: pdf-werkzeug-fehlt", "kunde-md: " + kunde_pfad(bericht_pfad, "md"), f"Werkzeug nicht startbar: {kaputt}"]
    assert inhalt(tmp_path / "out") == [BASIS + "-kunde.md", BASIS + ".json"]


def test_nul_im_titel_exit4(tmp_path, monkeypatch):
    """M-2: `Popen` wirft bei einem NUL im Argument ValueError (nicht OSError); `pdf_erstellen` meldet Exit 4 und räumt auf."""
    env, log = attrappen(tmp_path, **beide())
    monkeypatch.setenv("SECURITY_AUDIT_OHNE", "")
    monkeypatch.setenv("PATH", env["PATH"])
    eigener_tmp = tmp_path / "eigener-tmp"                                       # R1-10: nicht im gemeinsamen Temp-Ordner suchen (parallele Läufe)
    eigener_tmp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(eigener_tmp))
    md, pdf = md_datei(tmp_path)
    code, kategorie, meldungen = kundenbericht.pdf_erstellen(md, pdf, "Ti\x00tel", time.monotonic() + 30)
    assert (code, kategorie) == (4, "pdf-fehler") and meldungen == ["Werkzeug nicht aufrufbar: pandoc"], (code, kategorie, meldungen)
    assert protokoll(log) == [] and not os.path.exists(pdf)
    assert os.listdir(eigener_tmp) == []


@pytest.mark.parametrize("name", ["kunde.html", "kunde.pdf"])
def test_datei_nicht_lesbar_exit4(tmp_path, monkeypatch, name):
    """M-3: ein OSError beim Lesen von HTML oder PDF aus dem eigenen Temp-Ordner ergibt Exit 4 statt eines internen Fehlers."""
    env, log = attrappen(tmp_path, **beide())
    monkeypatch.setenv("SECURITY_AUDIT_OHNE", "")
    monkeypatch.setenv("PATH", env["PATH"])
    echtes_open = open

    def open_(pfad, *a, **kw):
        if os.path.basename(str(pfad)) == name:
            raise PermissionError(13, "Zugriff verweigert")
        return echtes_open(pfad, *a, **kw)

    monkeypatch.setattr(kundenbericht, "open", open_, raising=False)
    md, pdf = md_datei(tmp_path)
    code, kategorie, meldungen = kundenbericht.pdf_erstellen(md, pdf, "T", time.monotonic() + 30)
    assert (code, kategorie) == (4, "pdf-fehler") and len(meldungen) == 1 and "nicht lesbar" in meldungen[0], (code, kategorie, meldungen)
    assert not os.path.exists(pdf)
    cwd = aufruf(log, "pandoc")["cwd"]
    assert not os.path.exists(cwd), "Temp-Ordner entfernt"


def test_datei_nicht_lesbar_ende_zu_ende_exit4(tmp_path, bericht_pfad, monkeypatch):
    """M-3 über die CLI: Exit 4 mit Kategorie pdf-fehler, das Markdown liegt, nichts Weiteres."""
    env, _ = attrappen(tmp_path, **beide())
    echtes_lstat = kundenbericht._lstat

    def lstat(pfad):
        if pfad.endswith(".html"):
            raise PermissionError(13, "Zugriff verweigert")
        return echtes_lstat(pfad)

    monkeypatch.setattr(kundenbericht, "_lstat", lstat)
    monkeypatch.setenv("SECURITY_AUDIT_OHNE", "")
    monkeypatch.setenv("PATH", env["PATH"])
    assert kundenbericht.main(["erstellen", "--json", str(bericht_pfad)]) == 4
    assert inhalt(tmp_path / "out") == [BASIS + "-kunde.md", BASIS + ".json"]


# ------------------------------------------------------------------------------------ HTML-Prüfung

def html_mit(body, kopf=""):
    """Das Template mit eingesetztem Text, wie pandoc es erzeugt (`kopf` ergänzt den Kopf für Tests der Prüfung)."""
    text = open(kundenbericht.TEMPLATE, encoding="utf-8").read()
    return text.replace("$pagetitle$", "Titel").replace("$body$", body).replace("</head>", kopf + "</head>")


@pytest.mark.parametrize("body", [
    "<h1>Kopf</h1>\n<p><strong>a</strong> <em>b</em> <code>c</code><br />\n<span class=\"x\" id=\"y\">d</span></p>",
    "<table>\n<thead>\n<tr>\n<th>A</th>\n</tr>\n</thead>\n<tbody>\n<tr>\n<td>1</td>\n</tr>\n</tbody>\n</table>\n<hr />\n<ul>\n<li>x</li>\n</ul>",
    "<p>Titel &lt;img src=x onerror=y&gt; url(file:///etc/hosts) ![x](/etc/hosts) &amp; &#60;link&#62;</p>",
    "<header><main><section><div><h2>x</h2><h3>y</h3></div></section></main></header><footer>f</footer>",
])
def test_html_pruefung_erlaubt(body):
    assert kundenbericht.html_pruefen(html_mit(body)) == []


def test_html_pruefung_escapter_text_ist_erlaubt():
    assert kundenbericht.html_pruefen(html_mit("<p>&lt;img src=&quot;http://x/a.png&quot;&gt; &lt;script&gt;</p>")) == []


def test_html_pruefung_img():
    m = kundenbericht.html_pruefen(html_mit('<p><img src="http://x.example/a.png"></p>'))
    assert "Tag nicht erlaubt: img" in m and "x.example" not in " ".join(m), "Tagname, nie der Wert"


def test_html_pruefung_link():
    m = kundenbericht.html_pruefen(html_mit("", kopf='<link rel="stylesheet" href="http://x.example/a.css">'))
    assert "Tag nicht erlaubt: link" in m and "x.example" not in " ".join(m)


def test_html_pruefung_object():
    assert "Tag nicht erlaubt: object" in kundenbericht.html_pruefen(html_mit('<object data="file:///etc/hosts"></object>'))


@pytest.mark.parametrize("body,erwartet", [('<p href="http://x.example/">a</p>', "href"), ('<p src="x">a</p>', "src"), ('<p onclick="x">a</p>', "onclick"),
                                           ('<td colspan="2">a</td>', "colspan"), ('<span data-x="1">a</span>', "data-x")])
def test_html_pruefung_href_extern(body, erwartet):
    m = kundenbericht.html_pruefen(html_mit(body))
    assert any(z.startswith(f"Attribut nicht erlaubt: {erwartet} an ") for z in m) and "x.example" not in " ".join(m)


@pytest.mark.parametrize("tag,body,kopf", [
    ("svg", '<svg><image href="file:///etc/hosts"/></svg>', ""),
    ("math", "<math><mi>x</mi></math>", ""),
    ("base", "", '<base href="http://x.example/">'),
    ("script", "<script>alert(1)</script>", ""),
    ("iframe", '<iframe src="file:///etc/hosts"></iframe>', ""),
    ("textarea", "<textarea>x</textarea>", ""),
    ("template", "<template><p>x</p></template>", ""),
    ("form", '<form action="http://x.example/"></form>', ""),
    ("noscript", "<noscript>x</noscript>", ""),
    ("embed", '<embed src="file:///etc/hosts">', ""),
    ("image", '<image href="file:///etc/hosts">', ""),
    ("use", '<use href="#x">', ""),
])
def test_html_pruefung_verbotene_tags(tag, body, kopf):
    """Die Erlaubtliste ist festgenagelt: jeder dieser Tags wird mit Namen gemeldet, nie mit Werten."""
    m = kundenbericht.html_pruefen(html_mit(body, kopf))
    assert f"Tag nicht erlaubt: {tag}" in m and "x.example" not in " ".join(m) and "etc/hosts" not in " ".join(m)


def test_html_pruefung_meta_http_equiv_ist_verboten():
    m = kundenbericht.html_pruefen(html_mit("", kopf='<meta http-equiv="refresh" content="0;url=http://x.example/">'))
    assert m == ["Attribut nicht erlaubt: http-equiv an meta"]


@pytest.mark.parametrize("attribut", ["onload", "xmlns", "style", "href", "dir"])
def test_html_pruefung_html_tag_nur_lang(attribut):
    m = kundenbericht.html_pruefen(html_mit("<p>a</p>").replace('<html lang="de">', f'<html lang="de" {attribut}="x">'))
    assert m == [f"Attribut nicht erlaubt: {attribut} an html"]


def test_html_pruefung_body_onload():
    m = kundenbericht.html_pruefen(html_mit("<p>a</p>").replace("<body>", '<body onload="x">'))
    assert m == ["Attribut nicht erlaubt: onload an body"]


def test_html_pruefung_a_tag():
    m = kundenbericht.html_pruefen(html_mit('<p><a href="http://x.example/">y</a></p>'))
    assert "Tag nicht erlaubt: a" in m and "x.example" not in " ".join(m)


def test_html_pruefung_style_attribut():
    m = kundenbericht.html_pruefen(html_mit('<h3 style="background:url(http://x.example/a.png)">x</h3>'))
    assert "Attribut nicht erlaubt: style an h3" in m and "x.example" not in " ".join(m)


def test_html_pruefung_zweites_style():
    m = kundenbericht.html_pruefen(html_mit("<p>a</p><style>p { color: red; }</style>"))
    assert m == ["style: genau ein Element erlaubt"]


def test_html_pruefung_style_inhalt_geaendert():
    html = html_mit("<p>a</p>").replace("size: A4;", "size: A4; background: url(http://x.example/a.png);")
    m = kundenbericht.html_pruefen(html)
    assert m and any("style" in z for z in m) and "x.example" not in " ".join(m)


def test_html_pruefung_ohne_style():
    html = re.sub(r"<style>.*?</style>", "", html_mit("<p>a</p>"), flags=re.S)
    assert "style: genau ein Element erlaubt" in kundenbericht.html_pruefen(html)


def test_html_pruefung_zwei_style_elemente_r1_10():
    """R1-10: genau ein `<style>`; null und zwei melden dasselbe (nicht nur „Inhalt weicht ab“ bei null)."""
    doppelt = html_mit("<p>a</p>").replace("</head>", "<style>p{}</style></head>")
    assert "style: genau ein Element erlaubt" in kundenbericht.html_pruefen(doppelt)
    assert not any("genau ein Element" in z for z in kundenbericht.html_pruefen(html_mit("<p>a</p>")))


def test_datei_lesen_nur_regulaere_dateien_r1_10(tmp_path):
    """R1-10: `_datei_lesen` liefert für Ordner, Symlinks und fehlende Dateien None; ohne die Prüfung würde ein Symlink gelesen und ein Ordner
    ein Exit 4 („nicht lesbar“)."""
    ziel = tmp_path / "echt.html"
    ziel.write_bytes(b"inhalt")
    (tmp_path / "ordner.html").mkdir()
    os.symlink(ziel, tmp_path / "link.html")
    assert kundenbericht._datei_lesen(str(ziel), 100) == b"inhalt"
    assert kundenbericht._datei_lesen(str(tmp_path / "ordner.html"), 100) is None
    assert kundenbericht._datei_lesen(str(tmp_path / "link.html"), 100) is None
    assert kundenbericht._datei_lesen(str(tmp_path / "fehlt.html"), 100) is None


def test_html_pruefung_kommentar():
    assert kundenbericht.html_pruefen(html_mit("<p>a</p><!-- <img src=x> -->"))


def test_html_pruefung_pi_und_deklarationen():
    assert kundenbericht.html_pruefen(html_mit('<?xml-stylesheet href="x.css"?>'))
    assert kundenbericht.html_pruefen(html_mit("<![CDATA[ x ]]>"))
    assert kundenbericht.html_pruefen(html_mit("<p>a</p>").replace("<!DOCTYPE html>", '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0//EN" "http://x.example/dtd">'))


def test_html_pruefung_doctype_html_ist_erlaubt():
    assert kundenbericht.html_pruefen(html_mit("<p>a</p>").replace("<!DOCTYPE html>", "<!doctype HTML>")) == []


def test_html_pruefung_kommentar_und_pi():
    """K4: Kommentare und Processing Instructions ergeben Exit 4."""
    html = html_mit("<p>a</p>")
    assert kundenbericht.html_pruefen(html.replace("<body>", "<body><!--x-->"))
    assert kundenbericht.html_pruefen(html.replace("<body>", "<body><?php x ?>"))


def test_html_pruefung_lang_nur_de_nur_an_html():
    html = html_mit("<p>a</p>")
    assert any("lang" in z for z in kundenbericht.html_pruefen(html.replace('lang="de"', 'lang="en"')))
    assert any("lang" in z for z in kundenbericht.html_pruefen(html.replace("<body>", '<body lang="de">')))


def test_html_pruefung_meta_attribute():
    assert kundenbericht.html_pruefen(html_mit("", kopf='<meta name="viewport" content="width=device-width">')) == []
    m = kundenbericht.html_pruefen(html_mit("", kopf='<meta http-equiv="refresh" content="0;url=http://x.example/">'))
    assert "Attribut nicht erlaubt: http-equiv an meta" in m and "x.example" not in " ".join(m)


def test_html_pruefung_endtag_ohne_starttag():
    assert "Tag nicht erlaubt: img" in kundenbericht.html_pruefen(html_mit("<p>a</p></img>"))


def test_html_pruefung_meldung_ohne_steuerzeichen_und_begrenzt():
    m = kundenbericht.html_pruefen(html_mit("<" + "x" * 500 + ' a="b">'))
    assert m and all(len(z) < 200 and "\n" not in z for z in m)


def test_html_pruefung_ende_zu_ende_exit4(tmp_path, bericht_pfad):
    env, log = attrappen(tmp_path, pandoc={"body": '<p><img src="http://x.example/a.png"></p>'}, weasyprint={})
    p = lauf(bericht_pfad, env=env)
    assert p.returncode == 4, p.stdout + p.stderr
    assert zeilen(p) == ["kategorie: pdf-fehler", "kunde-md: " + kunde_pfad(bericht_pfad, "md"), "Tag nicht erlaubt: img"]
    assert [e["name"] for e in protokoll(log)] == ["pandoc"], "weasyprint startet nach einem Verstoß nicht"
    assert inhalt(tmp_path / "out") == [BASIS + "-kunde.md", BASIS + ".json"]


# ------------------------------------------------------------------------------------ Fehlerpfade von pandoc und weasyprint

@pytest.mark.parametrize("stderr", ["ERROR: Failed to load image at 'file:///x'", "WARNING: disallowed protocol 'file' in url", "Failed to load stylesheet",
                                    "Error: boom", "error", "DISALLOWED PROTOCOL"])
@pytest.mark.parametrize("rc", [0, 1])
def test_weasyprint_stderr_fehler_exit4(tmp_path, bericht_pfad, stderr, rc):
    env, log = attrappen(tmp_path, pandoc={}, weasyprint={"stderr": stderr, "rc": rc})
    p = lauf(bericht_pfad, env=env)
    assert p.returncode == 4, p.stdout + p.stderr
    assert zeilen(p)[:2] == ["kategorie: pdf-fehler", "kunde-md: " + kunde_pfad(bericht_pfad, "md")]
    assert "file:///x" not in p.stdout, "stderr wird nicht wiedergegeben"
    assert not os.path.exists(kunde_pfad(bericht_pfad, "pdf")), "ein PDF mit Ladefehler wird nicht abgelegt"
    assert inhalt(tmp_path / "out") == [BASIS + "-kunde.md", BASIS + ".json"]


def test_weasyprint_warnung_ist_kein_fehler(tmp_path, bericht_pfad):
    env, _ = attrappen(tmp_path, pandoc={}, weasyprint={"stderr": "WARNING: Ignored `x: y` at 3:5, unknown property.\n"})
    p = lauf(bericht_pfad, env=env)
    assert p.returncode == 0, p.stdout + p.stderr


@pytest.mark.parametrize("pdf", [None, "", "<html>kein pdf</html>", " %PDF-1.7"])
def test_weasyprint_kein_pdf_exit4(tmp_path, bericht_pfad, pdf):
    env, _ = attrappen(tmp_path, pandoc={}, weasyprint={"pdf": pdf})
    p = lauf(bericht_pfad, env=env)
    assert p.returncode == 4, p.stdout + p.stderr
    assert zeilen(p)[:2] == ["kategorie: pdf-fehler", "kunde-md: " + kunde_pfad(bericht_pfad, "md")]
    assert not os.path.exists(kunde_pfad(bericht_pfad, "pdf"))


@pytest.mark.parametrize("werkzeug", ["pandoc", "weasyprint"])
def test_werkzeug_rc_ungleich_null_exit4(tmp_path, bericht_pfad, werkzeug):
    env, _ = attrappen(tmp_path, **{**beide(), werkzeug: {"rc": 3}})
    p = lauf(bericht_pfad, env=env)
    assert p.returncode == 4, p.stdout + p.stderr
    assert zeilen(p)[:2] == ["kategorie: pdf-fehler", "kunde-md: " + kunde_pfad(bericht_pfad, "md")]
    assert not os.path.exists(kunde_pfad(bericht_pfad, "pdf"))


def test_pandoc_schreibt_keine_datei_exit4(tmp_path, bericht_pfad):
    env, log = attrappen(tmp_path, pandoc={"schreiben": False}, weasyprint={})
    p = lauf(bericht_pfad, env=env)
    assert p.returncode == 4 and [e["name"] for e in protokoll(log)] == ["pandoc"]


def test_pandoc_timeout_exit4(tmp_path, bericht_pfad):
    """Die Attrappe schläft; das kleine Budget lässt `werkzeug_ausfuehren` nach Ablauf die eigene Gruppe beenden (nichts sonst)."""
    env, log = attrappen(tmp_path, pandoc={"schlaf": 30}, weasyprint={})
    vorher = time.monotonic()
    p = lauf(bericht_pfad, env={**env, "SECURITY_AUDIT_KUNDE_BUDGET": "2"})
    assert p.returncode == 4, p.stdout + p.stderr
    assert zeilen(p)[:2] == ["kategorie: pdf-fehler", "kunde-md: " + kunde_pfad(bericht_pfad, "md")]
    assert time.monotonic() - vorher < 25
    assert [e["name"] for e in protokoll(log)] == ["pandoc"], "nach dem Timeout startet weasyprint nicht"
    assert not os.path.exists(kunde_pfad(bericht_pfad, "pdf"))
    assert "Zeitüberschreitung bei pandoc." in zeilen(p)                    # R1-10: die Meldung, nicht nur der Exit-Code


# ------------------------------------------------------------------------------------ Budget (kein Kindprozess: werkzeug_ausfuehren ist ersetzt)

class Uhr:
    def __init__(self, start=1000.0):
        self.jetzt = start

    def monotonic(self):
        return self.jetzt


def falsche_werkzeuge(monkeypatch, tmp_path, verbrauch=None):
    """Ersetzt `werkzeug_ausfuehren` und die Uhr des Moduls; protokolliert die Timeouts. Schreibt wie die Attrappen HTML bzw. PDF."""
    env, _ = attrappen(tmp_path, **beide(), name="fake")
    monkeypatch.setenv("SECURITY_AUDIT_OHNE", "")
    monkeypatch.setenv("PATH", env["PATH"])
    uhr = Uhr()
    monkeypatch.setattr(kundenbericht, "time", types.SimpleNamespace(monotonic=uhr.monotonic))
    aufrufe = []

    def fake(args, timeout, cwd, env=None, ausgabe_max=0):
        name = os.path.basename(args[0])
        aufrufe.append({"name": name, "timeout": timeout, "cwd": cwd, "args": args})
        uhr.jetzt += (verbrauch or {}).get(name, 0)
        if name == "pandoc":
            vorlage = open(args[args.index("--template") + 1], encoding="utf-8").read()
            open(args[args.index("-o") + 1], "w", encoding="utf-8").write(vorlage.replace("$pagetitle$", "T").replace("$body$", "<p>x</p>"))
        else:
            open(args[-1], "wb").write(PDF_OK.encode())
        return gitkopie.Lauf(0, b"", b"")

    monkeypatch.setattr(kundenbericht.gitkopie, "werkzeug_ausfuehren", fake)
    return uhr, aufrufe


def md_datei(tmp_path):
    (tmp_path / "out").mkdir(exist_ok=True)
    md = tmp_path / "out" / "x-kunde.md"
    md.write_text("# x\n", encoding="utf-8")
    return str(md), str(tmp_path / "out" / "x-kunde.pdf")


def test_budget_konstanten():
    assert (kundenbericht.KUNDE_BUDGET, kundenbericht.PANDOC_MAX, kundenbericht.WEASYPRINT_MAX) == (90, 20, 60)


def test_budget_anteile(monkeypatch, tmp_path):
    uhr, aufrufe = falsche_werkzeuge(monkeypatch, tmp_path)
    md, pdf = md_datei(tmp_path)
    assert kundenbericht.pdf_erstellen(md, pdf, "T", uhr.jetzt + 90) == (0, None, [])
    assert [(a["name"], a["timeout"]) for a in aufrufe] == [("pandoc", 20), ("weasyprint", 60)]


def test_budget_rest_kuerzt_weasyprint(monkeypatch, tmp_path):
    uhr, aufrufe = falsche_werkzeuge(monkeypatch, tmp_path, verbrauch={"pandoc": 10})
    md, pdf = md_datei(tmp_path)
    assert kundenbericht.pdf_erstellen(md, pdf, "T", uhr.jetzt + 25)[0] == 0
    assert [(a["name"], a["timeout"]) for a in aufrufe] == [("pandoc", 20), ("weasyprint", 15)]


def test_budget_rest_kuerzt_pandoc(monkeypatch, tmp_path):
    uhr, aufrufe = falsche_werkzeuge(monkeypatch, tmp_path)
    md, pdf = md_datei(tmp_path)
    kundenbericht.pdf_erstellen(md, pdf, "T", uhr.jetzt + 7)
    assert aufrufe[0]["timeout"] == 7 and aufrufe[1]["timeout"] == 7


def test_budget_rest_null_exit4(monkeypatch, tmp_path):
    """Ist der Rest ≤ 0, startet kein Werkzeug."""
    uhr, aufrufe = falsche_werkzeuge(monkeypatch, tmp_path)
    md, pdf = md_datei(tmp_path)
    for ende in (uhr.jetzt, uhr.jetzt - 5):
        code, kategorie, meldungen = kundenbericht.pdf_erstellen(md, pdf, "T", ende)
        assert (code, kategorie) == (4, "pdf-fehler") and meldungen and "pandoc" in meldungen[0]
    assert aufrufe == [] and not os.path.exists(pdf)


def test_budget_erschoepft_vor_weasyprint_exit4(monkeypatch, tmp_path):
    uhr, aufrufe = falsche_werkzeuge(monkeypatch, tmp_path, verbrauch={"pandoc": 10})
    md, pdf = md_datei(tmp_path)
    code, kategorie, meldungen = kundenbericht.pdf_erstellen(md, pdf, "T", uhr.jetzt + 10)
    assert (code, kategorie) == (4, "pdf-fehler") and "weasyprint" in meldungen[0]
    assert [a["name"] for a in aufrufe] == ["pandoc"] and not os.path.exists(pdf)


def test_budget_override_nur_kuerzer(monkeypatch, tmp_path):
    pfad = schreibe(tmp_path / "o", bericht_daten())
    gesehen = []
    monkeypatch.setattr(kundenbericht, "pdf_erstellen", lambda md, pdf, titel, ende: gesehen.append(ende - time.monotonic()) or (3, "pdf-werkzeug-fehlt", []))
    for wert, erwartet in (("5", 5), ("1000", 90), ("0", 90), ("-3", 90), ("abc", 90), ("", 90), (None, 90)):
        if wert is None:
            monkeypatch.delenv("SECURITY_AUDIT_KUNDE_BUDGET", raising=False)
        else:
            monkeypatch.setenv("SECURITY_AUDIT_KUNDE_BUDGET", wert)
        gesehen.clear()
        kundenbericht.main(["erstellen", "--json", str(pfad)])
        assert erwartet - 5 < gesehen[0] <= erwartet, (wert, gesehen)


# ------------------------------------------------------------------------------------ Ablage des PDFs

def test_pdf_atomar(tmp_path, monkeypatch, capsys, bericht_pfad):
    """Das PDF entsteht über eine Temp-Datei im Zielordner und `os.replace`; nach einem Fehler bleibt kein Rest."""
    env, _ = attrappen(tmp_path, **beide())
    monkeypatch.setenv("SECURITY_AUDIT_OHNE", "")
    monkeypatch.setenv("PATH", env["PATH"])
    ordner = tmp_path / "out"
    ziel = kunde_pfad(bericht_pfad, "pdf")
    original = os.replace
    aufrufe = []

    def replace(quelle, nach, *a, **kw):
        if str(nach).endswith(".pdf"):
            aufrufe.append((quelle, nach, os.path.exists(nach), open(quelle, "rb").read()))
        return original(quelle, nach, *a, **kw)

    monkeypatch.setattr(kundenbericht.os, "replace", replace)
    assert kundenbericht.main(["erstellen", "--json", str(bericht_pfad)]) == 0
    (quelle, nach, gab_es, inh), = aufrufe
    assert nach == ziel and os.path.dirname(quelle) == str(ordner) and quelle != ziel
    assert gab_es is False and inh == PDF_OK.encode()
    assert inhalt(ordner) == [BASIS + "-kunde.md", BASIS + "-kunde.pdf", BASIS + ".json"]
    capsys.readouterr()

    def kaputt(quelle, nach, *a, **kw):
        if str(nach).endswith(".pdf"):
            raise OSError("Platte voll")
        return original(quelle, nach, *a, **kw)

    monkeypatch.setattr(kundenbericht.os, "replace", kaputt)
    assert kundenbericht.main(["erstellen", "--json", str(bericht_pfad)]) == 5
    aus = capsys.readouterr().out.splitlines()
    assert aus[:2] == ["kategorie: eingabe", "kunde-md: " + kunde_pfad(bericht_pfad, "md")]
    assert inhalt(ordner) == [BASIS + "-kunde.md", BASIS + ".json"], "kein PDF, keine Temp-Datei"


def test_pdf_altes_ziel_bleibt_nicht_liegen(tmp_path, bericht_pfad):
    """Scheitert weasyprint, bleibt vom vorigen Lauf nichts liegen (die alten Kundendateien werden vor jedem Lauf entfernt)."""
    ziel = kunde_pfad(bericht_pfad, "pdf")
    open(ziel, "wb").write(b"%PDF-1.7 alt")
    env, _ = attrappen(tmp_path, pandoc={}, weasyprint={"rc": 1})
    assert lauf(bericht_pfad, env=env).returncode == 4
    assert not os.path.exists(ziel)


# ------------------------------------------------------------------------------------ TF4 Härtung: Fehlerpfade

def test_pruefung_scheitert_exit1_intern_ohne_dateien_haertung(tmp_path, monkeypatch, capsys):
    """Eine Ausnahme in der Inhaltsprüfung (früher als „keine Verstöße“ verschluckt) endet mit Exit 1 `intern`: kein Markdown, kein PDF."""
    def kaputt(*_a, **_k):
        raise RuntimeError("geheimer Text")
    monkeypatch.setattr(bericht, "_regex_treffer", kaputt)
    pfad = schreibe(tmp_path / "out", bericht_daten())
    assert kundenbericht.main(["erstellen", "--json", str(pfad)]) == 1
    aus = capsys.readouterr()
    assert aus.out.splitlines() == ["kategorie: intern", "Unerwarteter Fehler (RuntimeError)."] and "geheimer Text" not in aus.out + aus.err
    assert inhalt(tmp_path / "out") == [BASIS + ".json"]


def test_pdf_ueber_der_grenze_exit4_nicht_abgeschnitten_haertung(tmp_path, monkeypatch, capsys, bericht_pfad):
    """Ein PDF über der Lesegrenze wurde bisher still auf die Grenze gekürzt und als beschädigtes PDF abgelegt; jetzt Exit 4."""
    env, _ = attrappen(tmp_path, **beide())
    monkeypatch.setenv("SECURITY_AUDIT_OHNE", "")
    monkeypatch.setenv("PATH", env["PATH"])
    assert kundenbericht._PDF_MAX == 256 * 1024 * 1024
    monkeypatch.setattr(kundenbericht, "_PDF_MAX", len(PDF_OK))
    assert kundenbericht.main(["erstellen", "--json", str(bericht_pfad)]) == 0                  # genau die Grenze: abgelegt, vollständig
    assert open(kunde_pfad(bericht_pfad, "pdf"), "rb").read() == PDF_OK.encode()
    capsys.readouterr()
    monkeypatch.setattr(kundenbericht, "_PDF_MAX", len(PDF_OK) - 1)
    assert kundenbericht.main(["erstellen", "--json", str(bericht_pfad)]) == 4
    aus = capsys.readouterr().out.splitlines()
    assert aus[:2] == ["kategorie: pdf-fehler", "kunde-md: " + kunde_pfad(bericht_pfad, "md")] and aus[2:] == ["weasyprint hat ein zu großes PDF geschrieben."]
    assert inhalt(tmp_path / "out") == [BASIS + "-kunde.md", BASIS + ".json"]


def test_html_pruefung_meldungen_hoechstens_10_review3_m41(tmp_path, bericht_pfad):
    """TF4 Review 3 (M41): jede Meldung ist ein anderer verbotener Tag; die Prüfung nennt höchstens 10 (mehr hilft nicht, es gibt keine Korrektur)."""
    body = "".join(f"<tag{i:02d}>x</tag{i:02d}>" for i in range(15))
    env, _ = attrappen(tmp_path, pandoc={"body": body}, weasyprint={})
    p = lauf(bericht_pfad, env=env)
    assert p.returncode == 4, p.stdout + p.stderr
    assert zeilen(p)[2:] == [f"Tag nicht erlaubt: tag{i:02d}" for i in range(10)]


def test_html_pruefung_parserfehler_ist_nicht_pruefbar_review3_m55(monkeypatch):
    """TF4 Review 3 (M55): wirft der Parser, gilt das HTML als nicht prüfbar (nie als in Ordnung)."""
    def kaputt(self, daten):
        raise RuntimeError("Parser kaputt")
    monkeypatch.setattr(kundenbericht._HtmlPruefer, "feed", kaputt)
    assert kundenbericht.html_pruefen(html_mit("<p>x</p>")) == ["HTML nicht prüfbar"]


def test_pandoc_bekommt_den_absoluten_pfad_des_markdowns_review3_m43(tmp_path, monkeypatch):
    """TF4 Review 3 (M43): `pdf_erstellen` ist öffentlich; pandoc läuft im eigenen Temp-Ordner, ein relativer Pfad liefe ins Leere."""
    env, log = attrappen(tmp_path, **beide())
    monkeypatch.setenv("SECURITY_AUDIT_OHNE", "")
    monkeypatch.setenv("PATH", env["PATH"])
    md, pdf = md_datei(tmp_path)
    monkeypatch.chdir(os.path.dirname(md))
    assert kundenbericht.pdf_erstellen("x-kunde.md", "x-kunde.pdf", "T", time.monotonic() + 30) == (0, None, [])
    argv = aufruf(log, "pandoc")["argv"]
    assert os.path.isabs(argv[-1]) and argv[-1] == os.path.join(os.getcwd(), "x-kunde.md")


# ------------------------------------------------------------------------------------ TF4 Härtung: Kopfangaben

@pytest.mark.parametrize("feld,wert,regel", [
    ("projekt", "/api/orders/9", "a"), ("projekt", "Portal org_id", "a"), ("projekt", "GET /api/orders", "b"),
    ("teilpfad", "GET /status", "b"), ("ordner", "poc.py", "a"), ("repo", "org_id", "a"),
])
def test_kopfangabe_mit_exploit_text_exit5_keine_datei_haertung(tmp_path, feld, wert, regel):
    """Projektname, Ordner, Repo-Name und Teilpfad stehen im Kopf des Kundenberichts. Ein Token aus einem `poc` oder ein Request darin
    (Regel a, b) ist eine Eingabe, die sich nicht durch Feldkorrektur beheben lässt: Exit 5, nie der Wert in der Meldung."""
    kopf = {"projekt": None, "ordner": None, feld: wert}
    daten = bericht_daten(befund(1, datei="apps/web/src/orders.ts"), **kopf)
    if feld == "teilpfad":
        daten["befunde"][0]["datei"] = wert + "/orders.ts"
    pfad = schreibe(tmp_path / "out", daten)
    p = lauf(pfad)
    assert p.returncode == 5, p.stdout + p.stderr
    assert zeilen(p) == ["kategorie: eingabe", "Kopfangaben verstoßen gegen die Kundenregeln (1):", f"- {feld}: Regel {regel}"]
    assert wert not in p.stdout and inhalt(tmp_path / "out") == [BASIS + ".json"]


def test_kopfangabe_nur_die_angezeigte_wird_geprueft_haertung(tmp_path):
    """Der Kopf zeigt `projekt`, sonst `ordner`, sonst `repo` (R1-W10); ein verdächtiger Ordnername unter einem gesetzten `projekt` steht nirgends."""
    pfad = schreibe(tmp_path / "out", bericht_daten(projekt="Portal", ordner="poc.py"))
    assert lauf(pfad).returncode == 3                                                             # weiter bis zur PDF-Stufe (ohne Werkzeuge: Exit 3)
    md = open(kunde_pfad(pfad, "md"), encoding="utf-8").read()
    assert md.startswith("# Manibase · Sicherheitsprüfung Portal\n") and "poc.py" not in md


def test_kopfangabe_und_befundfelder_beides_gemeldet_exit5_zuerst_haertung(tmp_path):
    """Exit 5 (Eingabe) geht vor Exit 2 (Feldkorrektur): erst die Kopfangabe, dann erst die Befundfelder."""
    daten = bericht_daten(befund(1, massnahme=VORSPANN + "Bring dir den Zugriff."), projekt="GET /status")
    p = lauf(schreibe(tmp_path / "out", daten))
    assert p.returncode == 5 and zeilen(p)[2] == "- projekt: Regel b"


def test_kopfangabe_nicht_pruefbar_ohne_gelistete_befunde_exit2_haertung(tmp_path, monkeypatch, capsys):
    """Ist die Prüfung wegen zu vieler Token nicht möglich und es gibt keinen gelisteten Befund, der es meldet, meldet es der Kopf (sonst
    ginge der Projektname ungeprüft durch)."""
    monkeypatch.setattr(bericht, "_MAX_TOKEN", 10)
    verworfen = befund(1, status="verworfen", grund="Kein Fehler", poc=" ".join(f"/api/pfad/{i}" for i in range(11)))
    pfad = schreibe(tmp_path / "out", bericht_daten(verworfen))
    assert kundenbericht.main(["erstellen", "--json", str(pfad)]) == 2
    assert capsys.readouterr().out.splitlines() == ["kategorie: inhalt", "Kopf projekt: Regel a (zu viele Token zum Prüfen)"]
    assert inhalt(tmp_path / "out") == [BASIS + ".json"]


def test_pruefen_ohne_kopfverstoss_aendert_nichts_haertung(tmp_path):
    pfad = schreibe(tmp_path / "out", bericht_daten(projekt="Portal 2.0", teilpfad=None))
    assert lauf(pfad).returncode == 3


# ------------------------------------------------------------------------------------ TF4 Härtung: zwei Läufe gleichzeitig

def test_zweiter_lauf_auf_dieselbe_json_endet_mit_exit5_und_entfernt_nichts_haertung(tmp_path):
    """Zwei `erstellen` auf dieselbe JSON: der zweite würde die frischen Kundendateien des ersten entfernen (das Entfernen vor dem Lesen) und
    mit ihm um `-kunde.md` und `-kunde.pdf` streiten. Eine Sperre (flock auf die Eingabe-JSON, bis zum Ende des Laufs gehalten) macht ihn
    zu Exit 5; sein Entfernen kommt nach der Sperre, also nie vor dem Ende des ersten."""
    import fcntl
    pfad = schreibe(tmp_path / "out", bericht_daten())
    for endung in ("md", "pdf"):
        open(kunde_pfad(pfad, endung), "w").write("Stand des ersten Laufs")
    fd = os.open(pfad, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)                      # so hält ein laufender erster Lauf die Datei
        p = lauf(pfad)
        assert p.returncode == 5, p.stdout + p.stderr
        assert zeilen(p) == ["kategorie: eingabe", "Ein anderer Lauf von erstellen bearbeitet diese Datei gerade."]
        assert [open(kunde_pfad(pfad, e)).read() for e in ("md", "pdf")] == ["Stand des ersten Laufs"] * 2, "nichts entfernt, nichts überschrieben"
        assert inhalt(tmp_path / "out") == [BASIS + "-kunde.md", BASIS + "-kunde.pdf", BASIS + ".json"]
    finally:
        os.close(fd)
    p = lauf(pfad)                                                           # Sperre frei: der Lauf geht durch (ohne Werkzeuge bis Exit 3)
    assert p.returncode == 3, p.stdout + p.stderr
    assert "Stand des ersten Laufs" not in open(kunde_pfad(pfad, "md"), encoding="utf-8").read()


def test_altes_pdf_nicht_entfernbar_exit5_nichts_geschrieben_r1_11(tmp_path, monkeypatch, capsys):
    """R1-11: Scheitert `unlink` einer alten Kundendatei, endet der Lauf mit Exit 5 `eingabe` (ohne den Dateinamen-Wert des Systems), bevor
    etwas Neues geschrieben wird. Mit `except OSError: pass` liefe er weiter und ließe bei einem späteren PDF-Fehler ein altes PDF liegen."""
    pfad = schreibe(tmp_path / "out", bericht_daten())
    for endung in ("md", "pdf"):
        open(kunde_pfad(pfad, endung), "w").write("alt")
    echt = os.unlink

    def kaputt(p, *a, **k):
        if str(p).endswith("-kunde.pdf"):
            raise PermissionError(13, "Operation not permitted", str(p))
        return echt(p, *a, **k)
    monkeypatch.setattr(os, "unlink", kaputt)
    assert kundenbericht.main(["erstellen", "--json", str(pfad)]) == 5
    assert capsys.readouterr().out.splitlines() == ["kategorie: eingabe", f"{BASIS}-kunde.pdf konnte nicht entfernt werden."]
    assert open(kunde_pfad(pfad, "pdf")).read() == "alt"
    assert inhalt(tmp_path / "out") == [BASIS + "-kunde.pdf", BASIS + ".json"]               # das Markdown war schon entfernt, nichts Neues geschrieben


def test_sperre_wird_nach_jedem_lauf_frei_haertung(tmp_path):
    """Auch nach Exit 2 (Inhaltsfehler) und Exit 5 (Eingabe) bleibt die Sperre nicht hängen."""
    import fcntl
    pfad = schreibe(tmp_path / "out", bericht_daten(befund(1, massnahme=VORSPANN + "Bring dir den Zugriff.")))
    assert lauf(pfad).returncode == 2
    fd = os.open(pfad, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)                      # wirft, wenn der Lauf sie behalten hätte
    finally:
        os.close(fd)


def test_sperre_nicht_moeglich_exit5_haertung(tmp_path, monkeypatch, capsys):
    """Lässt sich die Datei nicht sperren (andere Ursache als ein zweiter Lauf), endet der Lauf mit Exit 5 statt ohne Schutz weiterzulaufen."""
    import fcntl

    def kaputt(fd, art):
        raise OSError(errno_enolck, "keine Sperren")
    errno_enolck = __import__("errno").ENOLCK
    monkeypatch.setattr(fcntl, "flock", kaputt)
    pfad = schreibe(tmp_path / "out", bericht_daten())
    assert kundenbericht.main(["erstellen", "--json", str(pfad)]) == 5
    assert capsys.readouterr().out.splitlines() == ["kategorie: eingabe", "Die Eingabedatei lässt sich nicht sperren."]
    assert inhalt(tmp_path / "out") == [BASIS + ".json"]


def test_sperre_ist_exklusiv_auch_gegen_geteilte_sperre_r1_4(tmp_path):
    """R1-4: Hält ein anderer Lauf die Datei nur geteilt (LOCK_SH), muss `erstellen` trotzdem mit Exit 5 enden. Mit LOCK_SH statt LOCK_EX
    im Skript kämen zwei Läufe sich nicht in die Quere; der frühere Test hielt selbst LOCK_EX und bemerkte das nicht."""
    import fcntl
    pfad = schreibe(tmp_path / "out", bericht_daten())
    fd = os.open(pfad, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        p = lauf(pfad)
        assert p.returncode == 5, p.stdout + p.stderr
        assert zeilen(p) == ["kategorie: eingabe", "Ein anderer Lauf von erstellen bearbeitet diese Datei gerade."]
        assert inhalt(tmp_path / "out") == [BASIS + ".json"]
    finally:
        os.close(fd)


def test_sperre_json_nach_dem_sperren_ersetzt_exit5_nichts_geschrieben_r1_4(tmp_path, monkeypatch, capsys):
    """R1-4: Die Sperre hängt an der Inode. Wird die JSON zwischen Öffnen und Sperren atomar ersetzt, sperrt ein anderer Lauf die neue
    Inode ohne Konflikt; darum Exit 5, wenn der Pfad nicht mehr auf die gesperrte Inode zeigt."""
    import fcntl
    pfad = schreibe(tmp_path / "out", bericht_daten())
    for endung in ("md", "pdf"):
        open(kunde_pfad(pfad, endung), "w").write("Stand des anderen Laufs")
    echt = fcntl.flock

    def sperren_und_ersetzen(fd, art):
        echt(fd, art)
        neu = tmp_path / "out" / "neu.tmp"
        neu.write_text(pfad.read_text(encoding="utf-8"), encoding="utf-8")
        os.replace(neu, pfad)
    monkeypatch.setattr(fcntl, "flock", sperren_und_ersetzen)
    assert kundenbericht.main(["erstellen", "--json", str(pfad)]) == 5
    assert capsys.readouterr().out.splitlines() == ["kategorie: eingabe", "Die Eingabedatei wurde während des Laufs ersetzt oder entfernt."]
    assert [open(kunde_pfad(pfad, e)).read() for e in ("md", "pdf")] == ["Stand des anderen Laufs"] * 2     # nichts entfernt
    assert inhalt(tmp_path / "out") == [BASIS + "-kunde.md", BASIS + "-kunde.pdf", BASIS + ".json"]


def test_json_wird_ueber_den_gesperrten_deskriptor_gelesen_r1_4(tmp_path, monkeypatch):
    """R1-4: Wird der Pfad nach dem Sperren durch eine andere Datei ersetzt, steht im Bericht dennoch der Inhalt der gesperrten (und der
    Lauf endet mit Exit 5, weil sich der Pfad geändert hat; vor dem Schreiben)."""
    pfad = schreibe(tmp_path / "out", bericht_daten(befund(1, titel="Titel der gesperrten Datei")))
    echt = kundenbericht._alte_dateien_entfernen

    def entfernen_und_ersetzen(md, pdf):
        echt(md, pdf)
        andere = tmp_path / "out" / "andere.tmp"
        andere.write_text(json.dumps(bericht_daten(befund(1, titel="Titel der Ersatzdatei")), ensure_ascii=False), encoding="utf-8")
        os.replace(andere, pfad)
    gelesen = []
    echt_lesen = kundenbericht._lesen
    monkeypatch.setattr(kundenbericht, "_alte_dateien_entfernen", entfernen_und_ersetzen)
    monkeypatch.setattr(kundenbericht, "_lesen", lambda p: gelesen.append(echt_lesen(p)) or gelesen[-1])
    code, kategorie, _z = kundenbericht._erstellen(str(pfad), time.monotonic() + 60)
    assert (code, kategorie) == (5, "eingabe")
    assert isinstance(gelesen[0]["befunde"][0]["titel"], str) and gelesen[0]["befunde"][0]["titel"] == "Titel der gesperrten Datei"
    assert not os.path.exists(kunde_pfad(pfad, "md"))


def test_eingabe_namens_nur_endung_exit5_nichts_geschrieben_r1_6(tmp_path):
    """R1-6: `<ordner>/.json` hat keinen Basisnamen; der Lauf schriebe `<ordner>/-kunde.md`. Geprüft wird der Dateiname, nicht der ganze Pfad."""
    pfad = schreibe(tmp_path / "out", bericht_daten(), name=".json")
    p = lauf(pfad)
    assert p.returncode == 5 and zeilen(p) == ["kategorie: eingabe", "Die Eingabedatei muss auf .json enden."], p.stdout + p.stderr
    assert inhalt(tmp_path / "out") == [".json"]


def test_projekt_ueber_200_zeichen_exit5_nichts_geschrieben_r2_5(tmp_path):
    """R2-5: Ein überlanger Projektname ist ein Schemafehler außerhalb der Kundenfelder (Exit 5, ohne den Wert), keine Prüfung über Megabytes."""
    pfad = schreibe(tmp_path / "out", bericht_daten(projekt="P" * 201))
    p = lauf(pfad)
    assert p.returncode == 5, p.stdout + p.stderr
    assert zeilen(p) == ["kategorie: eingabe", "Schemafehler außerhalb der Kundenfelder (1):", "- projekt"]
    assert inhalt(tmp_path / "out") == [BASIS + ".json"]
    pfad = schreibe(tmp_path / "ok", bericht_daten(projekt="P" * 200))
    assert lauf(pfad).returncode == 3


def _halte_ordner(ordner, art=None):
    import fcntl
    fd = os.open(ordner, os.O_RDONLY)
    fcntl.flock(fd, (art or fcntl.LOCK_EX) | fcntl.LOCK_NB)
    return fd


def test_ordnersperre_ist_exklusiv_auch_gegen_geteilte_sperre_r2_4(tmp_path, monkeypatch, capsys):
    """Wie bei der JSON (R1-4): hält jemand den Ordner nur geteilt, muss die exklusive Sperre trotzdem warten bzw. scheitern."""
    import fcntl
    pfad = schreibe(tmp_path / "out", bericht_daten())
    fd = _halte_ordner(tmp_path / "out", fcntl.LOCK_SH)
    try:
        monkeypatch.setattr(kundenbericht, "_ORDNER_WARTEN", 0.2)
        assert kundenbericht.main(["erstellen", "--json", str(pfad)]) == 5
        assert capsys.readouterr().out.splitlines() == ["kategorie: eingabe", "Ein anderer Lauf von erstellen belegt den Ausgabeordner gerade."]
    finally:
        os.close(fd)


def test_ersetzte_json_umgeht_die_sperre_nicht_ordnersperre_r2_4(tmp_path, monkeypatch, capsys):
    """R2-4: Lauf A hält die Sperre auf Inode 1 und steckt in der PDF-Kette; die JSON wird per rename ersetzt; Lauf B sperrt Inode 2 ohne
    Konflikt und entfernte bisher As Kundendateien. Jetzt sperrt jeder Lauf den Ausgabeordner (stabil beim rename): B endet mit Exit 5
    und lässt As Dateien liegen."""
    import fcntl
    pfad = schreibe(tmp_path / "out", bericht_daten())
    for endung in ("md", "pdf"):
        open(kunde_pfad(pfad, endung), "w").write("Stand von A")
    a_json = os.open(pfad, os.O_RDONLY)
    fcntl.flock(a_json, fcntl.LOCK_EX | fcntl.LOCK_NB)
    a_ordner = _halte_ordner(tmp_path / "out")
    try:
        neu = tmp_path / "out" / "neu.tmp"
        neu.write_text(pfad.read_text(encoding="utf-8"), encoding="utf-8")
        os.replace(neu, pfad)                                                      # Inode 2
        monkeypatch.setattr(kundenbericht, "_ORDNER_WARTEN", 0.3)
        assert kundenbericht.main(["erstellen", "--json", str(pfad)]) == 5
        assert capsys.readouterr().out.splitlines() == ["kategorie: eingabe", "Ein anderer Lauf von erstellen belegt den Ausgabeordner gerade."]
        assert [open(kunde_pfad(pfad, e)).read() for e in ("md", "pdf")] == ["Stand von A"] * 2
    finally:
        os.close(a_json)
        os.close(a_ordner)


def test_lauf_wartet_auf_den_ordner_und_laeuft_danach_r2_4(tmp_path, monkeypatch):
    """Ein Lauf für eine andere JSON im selben Ordner wartet (statt mit Exit 5 zu enden), bis der andere fertig ist."""
    import threading
    monkeypatch.setenv("SECURITY_AUDIT_OHNE", "pandoc,weasyprint")
    pfad = schreibe(tmp_path / "out", bericht_daten(), name="zweite.json")
    fd = _halte_ordner(tmp_path / "out")
    ergebnis = []
    t = threading.Thread(target=lambda: ergebnis.append(kundenbericht._erstellen(str(pfad), time.monotonic() + 60)))
    t.start()
    time.sleep(0.5)
    assert ergebnis == [] and t.is_alive(), "der Lauf wartet"
    os.close(fd)
    t.join(10)
    assert ergebnis and ergebnis[0][0] == 3, ergebnis                               # ohne Werkzeuge: Markdown liegt, Exit 3


def test_ordner_nicht_lesbar_oder_nicht_sperrbar_exit5_r2_4(tmp_path, monkeypatch, capsys):
    import fcntl
    pfad = schreibe(tmp_path / "out", bericht_daten())
    echt = fcntl.flock
    zaehler = []

    def zweiter_schlaegt_fehl(fd, art):
        zaehler.append(1)
        if len(zaehler) == 2:                                                      # der erste ist die Sperre auf die JSON
            raise OSError(__import__("errno").ENOLCK, "keine Sperren")
        return echt(fd, art)
    monkeypatch.setattr(fcntl, "flock", zweiter_schlaegt_fehl)
    assert kundenbericht.main(["erstellen", "--json", str(pfad)]) == 5
    assert capsys.readouterr().out.splitlines() == ["kategorie: eingabe", "Der Ausgabeordner lässt sich nicht sperren."]
    assert inhalt(tmp_path / "out") == [BASIS + ".json"]


# ------------------------------------------------------------------------------------ TF4 Härtung: Mutationsproben (Lücken geschlossen)

@pytest.mark.parametrize("abkuerzung", ["--js", "--jso"])
def test_optionen_nicht_abkuerzbar_haertung(tmp_path, abkuerzung):
    pfad = schreibe(tmp_path / "out", bericht_daten())
    p = lauf(None, argumente=["erstellen", abkuerzung, str(pfad)])
    assert p.returncode == 5 and zeilen(p) == ["kategorie: eingabe"], p.stdout + p.stderr
    assert inhalt(tmp_path / "out") == [BASIS + ".json"]


def test_json_nicht_lesbar_rechte_exit5_nichts_entfernt_haertung(tmp_path):
    """Eine JSON ohne Leserechte endet mit Exit 5 (die Sperre öffnet sie zuerst); alte Kundendateien bleiben liegen."""
    pfad = schreibe(tmp_path / "out", bericht_daten())
    open(kunde_pfad(pfad, "md"), "w").write("alt")
    os.chmod(pfad, 0)
    try:
        p = lauf(pfad)
    finally:
        os.chmod(pfad, 0o644)
    assert p.returncode == 5, p.stdout + p.stderr
    assert zeilen(p) == ["kategorie: eingabe", "Die Eingabedatei ist nicht lesbar."]
    assert open(kunde_pfad(pfad, "md")).read() == "alt"


def test_lesen_fehlerfaelle_haertung(tmp_path, monkeypatch):
    """`_lesen` einzeln: fehlt die Datei, ist sie eine FIFO oder scheitert das Lesen, ist das Exit 5 `nicht lesbar` bzw. `reguläre Datei`."""
    with pytest.raises(kundenbericht.Abbruch) as ex:
        kundenbericht._lesen(str(tmp_path / "fehlt.json"))
    assert (ex.value.code, ex.value.zeilen) == (5, ["Die Eingabedatei ist nicht lesbar."])
    os.mkfifo(tmp_path / "fifo.json")
    with pytest.raises(kundenbericht.Abbruch) as ex:
        kundenbericht._lesen(str(tmp_path / "fifo.json"))
    assert (ex.value.code, ex.value.zeilen) == (5, ["Die Eingabedatei muss eine reguläre Datei sein (kein Symlink)."])
    ok = tmp_path / "ok.json"
    ok.write_text("{}")
    echtes = os.fstat

    def kaputt(fd):
        raise OSError(5, "E/A-Fehler")
    monkeypatch.setattr(kundenbericht.os, "fstat", kaputt)
    with pytest.raises(kundenbericht.Abbruch) as ex:
        kundenbericht._lesen(str(ok))
    assert (ex.value.code, ex.value.zeilen) == (5, ["Die Eingabedatei ist nicht lesbar."])
    monkeypatch.setattr(kundenbericht.os, "fstat", echtes)
    schlossen = []
    echtes_close = os.close
    monkeypatch.setattr(kundenbericht.os, "close", lambda fd: (schlossen.append(fd), echtes_close(fd))[1])
    assert kundenbericht._lesen(str(ok)) == {}
    assert schlossen == [], "nach dem Lesen gehört der Deskriptor der Datei (kein zweites close auf einen schon freigegebenen Deskriptor)"


def test_lesen_grenze_genau_haertung(tmp_path, monkeypatch):
    """Genau `MAX_JSON_BYTES` Bytes sind erlaubt, ein Byte mehr nicht; die Meldung nennt die Grenze in MiB."""
    monkeypatch.setattr(bericht, "MAX_JSON_BYTES", 2 * 1024 * 1024)
    inhalt_ = b"[" + b" " * (2 * 1024 * 1024 - 2) + b"]"
    ziel = tmp_path / "g.json"
    ziel.write_bytes(inhalt_)
    assert kundenbericht._lesen(str(ziel)) == []
    ziel.write_bytes(inhalt_ + b" ")
    with pytest.raises(kundenbericht.Abbruch) as ex:
        kundenbericht._lesen(str(ziel))
    assert (ex.value.code, ex.value.zeilen) == (5, ["Die Eingabedatei ist größer als 2 MiB."])


def test_ohne_kundenfelder_nicht_dict_und_ohne_befundliste_haertung():
    assert kundenbericht._ohne_kundenfelder([]) == [] and kundenbericht._ohne_kundenfelder("x") == "x"
    assert kundenbericht._ohne_kundenfelder({"befunde": "x"}) == {"befunde": "x"}
    assert kundenbericht._ohne_kundenfelder({"a": 1}) == {"a": 1}


def test_meldungen_je_befund_nach_feld_nicht_nach_regel_sortiert_haertung(tmp_path):
    """`fehlt` (massnahme) steht früher in der Trefferliste als der Verstoß in `zusammenfassung`; die Ausgabe folgt trotzdem der Feldreihenfolge."""
    b = befund(1, zusammenfassung=ZUSAMMENFASSUNG + " Bring dir den Nachweis.")
    del b["massnahme"]
    p = lauf(schreibe(tmp_path / "out", bericht_daten(b, befund(2, massnahme=VORSPANN + "Setzen Sie {a} ein."))))
    assert p.returncode == 2, p.stdout + p.stderr
    assert zeilen(p)[1:] == ["S-1 zusammenfassung: Regel du (dir)", "S-1 massnahme: Regel fehlt", "S-2 massnahme: Regel c (Sonderzeichen oder Backtick)"]


def test_html_grenze_und_konstante_haertung(tmp_path, bericht_pfad, monkeypatch):
    env, _ = attrappen(tmp_path, **beide())
    monkeypatch.setenv("SECURITY_AUDIT_OHNE", "")
    monkeypatch.setenv("PATH", env["PATH"])
    assert kundenbericht._HTML_MAX == 16 * 1024 * 1024
    html = open(kundenbericht.TEMPLATE, encoding="utf-8").read().replace("$pagetitle$", "Titel").replace("$body$", "<h1>Kopf</h1>")
    n = len(html.encode("utf-8"))
    env, _ = attrappen(tmp_path, pandoc={"html": html}, weasyprint={}, name="gross")
    monkeypatch.setenv("PATH", env["PATH"])
    md, pdf = md_datei(tmp_path)
    monkeypatch.setattr(kundenbericht, "_HTML_MAX", n)
    assert kundenbericht.pdf_erstellen(md, pdf, "T", time.monotonic() + 30) == (0, None, [])
    monkeypatch.setattr(kundenbericht, "_HTML_MAX", n - 1)
    assert kundenbericht.pdf_erstellen(md, pdf, "T", time.monotonic() + 30) == (4, "pdf-fehler", ["pandoc hat kein HTML geschrieben."])


def test_html_nicht_utf8_ist_nicht_pruefbar_exit4_haertung(tmp_path, monkeypatch):
    env, _ = attrappen(tmp_path, **beide())
    monkeypatch.setenv("SECURITY_AUDIT_OHNE", "")
    monkeypatch.setenv("PATH", env["PATH"])
    echtes = kundenbericht._datei_lesen
    monkeypatch.setattr(kundenbericht, "_datei_lesen", lambda pfad, grenze: b"\xff\xfe<p>" if pfad.endswith(".html") else echtes(pfad, grenze))
    md, pdf = md_datei(tmp_path)
    assert kundenbericht.pdf_erstellen(md, pdf, "T", time.monotonic() + 30) == (4, "pdf-fehler", ["HTML nicht prüfbar."])
    assert not os.path.exists(pdf)


def test_meldungen_der_html_pruefung_kuerzen_namen_auf_40_haertung():
    lang = "x" * 500
    erwartet = f"Tag nicht erlaubt: {gitkopie._t(lang, 40)}"
    assert len(erwartet) < 80
    assert kundenbericht.html_pruefen(html_mit(f"<{lang}>a</{lang}>")) == [erwartet]
    m = kundenbericht.html_pruefen(html_mit(f"<p {lang}=1>a</p>"))
    assert m == [f"Attribut nicht erlaubt: {gitkopie._t(lang, 40)} an p"]


def test_werkzeug_which_liefert_nichts_exit3_haertung(tmp_path, monkeypatch):
    """Meldet `poc.werkzeug_fehlt` „vorhanden“, findet `shutil.which` aber eines nicht, endet es mit Exit 3 (kein Start mit `None`)."""
    env, _ = attrappen(tmp_path, pandoc={}, weasyprint=None)
    monkeypatch.setenv("PATH", env["PATH"])
    monkeypatch.setattr(kundenbericht.poc, "werkzeug_fehlt", lambda name: False)
    md, pdf = md_datei(tmp_path)
    assert kundenbericht.pdf_erstellen(md, pdf, "T", time.monotonic() + 30) == (3, "pdf-werkzeug-fehlt", ["Werkzeug fehlt: pandoc, weasyprint"])
    env, _ = attrappen(tmp_path, pandoc=None, weasyprint={}, name="nur_weasy")
    monkeypatch.setenv("PATH", env["PATH"])
    assert kundenbericht.pdf_erstellen(md, pdf, "T", time.monotonic() + 30)[:2] == (3, "pdf-werkzeug-fehlt")


def test_tempordner_nicht_anlegbar_exit4_haertung(tmp_path, monkeypatch):
    env, log = attrappen(tmp_path, **beide())
    monkeypatch.setenv("SECURITY_AUDIT_OHNE", "")
    monkeypatch.setenv("PATH", env["PATH"])

    def kaputt(**_kw):
        raise OSError(28, "Platte voll")
    monkeypatch.setattr(kundenbericht.tempfile, "mkdtemp", kaputt)
    md, pdf = md_datei(tmp_path)
    assert kundenbericht.pdf_erstellen(md, pdf, "T", time.monotonic() + 30) == (4, "pdf-fehler", ["Temporärer Ordner nicht anlegbar."])
    assert protokoll(log) == []


# ------------------------------------------------------------------------------------ Opt-in: echte Werkzeuge (SECURITY_AUDIT_PDF=1)

nur_echt = pytest.mark.skipif(os.environ.get("SECURITY_AUDIT_PDF") != "1", reason="echte pandoc und weasyprint nur mit SECURITY_AUDIT_PDF=1")


def entpackte_streams(pdf: bytes) -> list[bytes]:
    daten = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", pdf, re.S):
        try:
            daten.append(zlib.decompress(m.group(1)))
        except zlib.error:
            continue
    return daten


def seitenzahl(pdf: bytes) -> int:
    """R1-K12: alle Streams per zlib entpacken (Fehler überspringen), dann `/Type /Pages … /Count n` suchen."""
    zahlen = [int(m.group(1)) for d in [pdf, *entpackte_streams(pdf)] for m in re.finditer(rb"/Type\s*/Pages\b.*?/Count\s+(\d+)", d, re.S)]
    return max(zahlen, default=0)


def test_seitenzahl_helfer():
    objekt = zlib.compress(b"<< /Type /Pages /Kids [3 0 R] /Count 4 >>")
    assert seitenzahl(b"%PDF-1.7\n5 0 obj\n<<>>\nstream\n" + objekt + b"\nendstream\nendobj\n") == 4
    assert seitenzahl(b"%PDF-1.7\n<< /Type /Pages /Count 2 >>\n") == 2
    assert seitenzahl(b"%PDF-1.7\nstream\nkein zlib\nendstream\n") == 0


@nur_echt
def test_pdf_echt(tmp_path):
    pfad = schreibe(tmp_path / "out", bericht_daten(befund(1), befund(2, stufe="P3", titel="Zweiter Befund")))
    p = lauf(pfad, env={"SECURITY_AUDIT_OHNE": ""})
    assert p.returncode == 0, p.stdout + p.stderr
    assert zeilen(p) == ["kunde-md: " + kunde_pfad(pfad, "md"), "kunde-pdf: " + kunde_pfad(pfad, "pdf")]
    pdf = open(kunde_pfad(pfad, "pdf"), "rb").read()
    assert pdf.startswith(b"%PDF") and seitenzahl(pdf) >= 1
    assert inhalt(tmp_path / "out") == [BASIS + "-kunde.md", BASIS + "-kunde.pdf", BASIS + ".json"]


@nur_echt
def test_pdf_echt_ohne_dateizugriff(tmp_path):
    """Escapte Ladeversuche im Titel bleiben Text: das PDF entsteht ohne Ladefehler, und /etc/hosts wird nicht gelesen."""
    titel = "Probe url(file:///etc/hosts) und ![x](file:///etc/hosts) und <img src:file:///etc/hosts>"     # ohne `=`: Titelregel c lässt es sonst nicht durch
    pfad = schreibe(tmp_path / "out", bericht_daten(befund(1, titel=titel)))
    p = lauf(pfad, env={"SECURITY_AUDIT_OHNE": ""})
    assert p.returncode == 0, p.stdout + p.stderr
    assert zeilen(p) == ["kunde-md: " + kunde_pfad(pfad, "md"), "kunde-pdf: " + kunde_pfad(pfad, "pdf")]
    pdf = open(kunde_pfad(pfad, "pdf"), "rb").read()
    assert pdf.startswith(b"%PDF") and seitenzahl(pdf) >= 1
    inhalte = [t for z in open("/etc/hosts", encoding="utf-8", errors="replace").read().splitlines() if not z.lstrip().startswith("#")
               for t in z.split() if "." in t or "::" in t or t == "localhost"]
    assert inhalte, "Erwartung: /etc/hosts hat Einträge"
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        gelaufen = gitkopie.werkzeug_ausfuehren([pdftotext, kunde_pfad(pfad, "pdf"), "-"], 30, str(tmp_path), {"PATH": os.environ["PATH"]})
        assert gelaufen.rc == 0
        text = "".join(gelaufen.out.decode("utf-8", "replace").split())
        assert "url(file:///etc/hosts)" in text, "der Titel steht als Text im PDF"
        assert not any(t in text for t in inhalte), "Inhalt von /etc/hosts steht nicht im PDF"
    else:
        roh = b"\n".join([pdf, *entpackte_streams(pdf)])
        assert not any(t.encode() in roh for t in inhalte)


@nur_echt
@pytest.mark.parametrize("markdown,meldung", [
    ("![x](file:///etc/hosts)\n", "Tag nicht erlaubt: img"),
    ("[a](http://poc-fremd.invalid/)\n", "Tag nicht erlaubt: a"),
    ("<http://poc-fremd.invalid/>\n", "Tag nicht erlaubt: a"),
    ("Text[^1]\n\n[^1]: http://poc-fremd.invalid/\n", "Tag nicht erlaubt: a"),
])
def test_pdf_echt_schichten_greifen(tmp_path, monkeypatch, markdown, meldung):
    """Feindliches Markdown ohne Escaping direkt an `pdf_erstellen`: die Kette bricht mit Exit 4 ab und schreibt kein PDF.
    Gegenprobe: ohne die Schichten (`--sandbox`, `raw_html` aus, HTML-Prüfung) ergäbe das Exit 0, ein PDF und beim Rendern einen
    Zugriff auf Datei bzw. Host. `poc-fremd.invalid` wird nie aufgelöst, weil die Kette vorher abbricht; es braucht kein Netz."""
    monkeypatch.setenv("SECURITY_AUDIT_OHNE", "")
    md, pdf = tmp_path / "feind.md", tmp_path / "feind.pdf"
    md.write_text(markdown, encoding="utf-8")
    code, kategorie, meldungen = kundenbericht.pdf_erstellen(str(md), str(pdf), "Titel", time.monotonic() + 90)
    assert (code, kategorie) == (4, "pdf-fehler") and meldung in meldungen, (code, kategorie, meldungen)
    assert not pdf.exists() and sorted(os.listdir(tmp_path)) == ["feind.md"], "kein PDF und keine Reste"


@nur_echt
@pytest.mark.parametrize("markdown", [
    '<span style="background:url(http://poc-fremd.invalid/)">x</span>\n',
    '<div style="background:url(http://poc-fremd.invalid/)">x</div>\n',
    '`a`{style="background:url(http://poc-fremd.invalid/)"}\n',
    '```{style="background:url(http://poc-fremd.invalid/)"}\nx\n```\n',
    "Text^[Notiz]\n",
])
def test_pdf_echt_erweiterungen_erzeugen_keine_attribute(tmp_path, monkeypatch, markdown):
    """Die Erweiterungsliste (`-native_spans-native_divs-fenced_code_attributes-inline_code_attributes-footnotes-inline_notes`) ist
    die erste Schicht gegen Attribute: pandoc macht aus diesen Konstrukten Text, die HTML-Prüfung findet nichts (Exit 0). Fehlte
    eine der Erweiterungen im Ausschluss, entstünde ein `span`/`div`/`code` mit `style` bzw. ein Link `a`, und die HTML-Prüfung
    ergäbe Exit 4."""
    monkeypatch.setenv("SECURITY_AUDIT_OHNE", "")
    md, pdf = tmp_path / "x.md", tmp_path / "x.pdf"
    md.write_text(markdown, encoding="utf-8")
    assert kundenbericht.pdf_erstellen(str(md), str(pdf), "Titel", time.monotonic() + 90) == (0, None, [])
    assert open(pdf, "rb").read(4) == b"%PDF"
