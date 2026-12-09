"""Tests der Lauf-Marke (`marke.py`) und des Gerüsts von `hauptsession.py`, keine Mocks.

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'

Marke-CLI und Hook laufen als Kindprozess (`hooktest_hilfe`), mit festem `HOME` je Test, damit die Marken über mehrere
Aufrufe bestehen bleiben. Ob ein Wächter wirkt, liest `wirkt` am Hook-Prozess ab (Sonde: ein Agent-Aufruf ohne Präfix ist
mit aktiver Marke gesperrt, sonst frei), nie am Innenleben des Moduls. Nur die Modul-API für TF3/TF4 (`verlange_daten`,
`aktive_marke` mit ihrem `ValueError`-Vertrag) wird direkt aufgerufen; dafür steht `HOME` auch im Testprozess auf dem
Testordner, sonst läsen sie den echten `~/.claude/state`.
"""
from __future__ import annotations

import glob
import json
import os
import shutil
import stat
import tempfile
import time
import unittest

import marke
from hookbasis import Blockiert
from hooktest_hilfe import marke_setzen, marken_pfad, starte_haupt, starte_marke

SITZUNG = "11111111-2222-3333-4444-555555555555"
STUNDE = 3600
TAG = 24 * STUNDE
NS_MARKE = "NS-MARKE: Lauf-Marke von auto-feature ohne feature_file. Stattdessen: den Startbefehl aus dem Skill ausführen:"


class MarkeTestBasis(unittest.TestCase):
    def setUp(self):
        self.home = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home, ignore_errors=True)
        alt = os.environ.get("HOME")
        os.environ["HOME"] = self.home
        self.addCleanup(self._home_zurueck, alt)
        self.arbeit = os.path.join(self.home, "arbeit")
        os.makedirs(self.arbeit)

    @staticmethod
    def _home_zurueck(alt):
        if alt is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = alt

    def eingabe(self, sitzung=SITZUNG, **zusatz):
        eingabe = {"session_id": sitzung, "cwd": self.arbeit, "tool_name": "Bash",
                   "tool_input": {"command": "true"}}
        eingabe.update(zusatz)
        return eingabe

    def haupt(self, skill, modus, sitzung=SITZUNG, **zusatz):
        return starte_haupt(skill, modus, self.eingabe(sitzung, **zusatz), self.home)

    def start(self, skill, sitzung=SITZUNG, stdin="", cwd=None):
        code, out, err = starte_marke("start", skill, sitzung, home=self.home, stdin=stdin, cwd=cwd or self.arbeit)
        self.assertEqual((code, err), (0, ""), out)
        return out

    def ende(self, skill, sitzung=SITZUNG):
        code, out, err = starte_marke("ende", skill, sitzung, home=self.home, cwd=self.arbeit)
        self.assertEqual((code, err), (0, ""), out)
        return out

    def once(self, skill, sitzung=SITZUNG):
        # `once` endet immer mit Exit 0 ohne Ausgabe: nur dann gilt der Hook als erfolgreich und wird entfernt.
        self.assertEqual(self.haupt(skill, "once", sitzung), (0, "", ""))

    SONDE = {"description": "ohne praefix", "subagent_type": "sonnet-high", "model": "sonnet"}

    def wirkt(self, skill, sitzung=SITZUNG):
        """Wirkt der Wächter des Skills in der Sitzung? Ein Agent-Aufruf ohne Präfix sperrt `NS-ROLLE` nur bei aktiver Marke."""
        code, out, err = self.haupt(skill, "agent", sitzung, tool_name="Agent", tool_input=self.SONDE)
        if code == 2:
            self.assertIn("NS-ROLLE", err)
            return True
        self.assertEqual((code, out, err), (0, "", ""))
        return False


class Startbefehl(MarkeTestBasis):
    def test_startbefehl_speichert_feature_file(self):
        """Ein falscher Pfad (erstes Wort, `~` nicht expandiert, relativ gelassen) gäbe TF3 eine falsche Datei."""
        abfrage = {"session_id": SITZUNG}
        # Leerraum um den Text, ein Leerzeichen im Pfad, `~` am Anfang; die Datei fehlt: Marke trotzdem, mit Warnung.
        ziel = os.path.join(self.home, "x", "mein ff.md")
        ausgabe = self.start("auto-feature", stdin=" ~/x/mein ff.md \n")
        self.assertIn("Lauf-Marke auto-feature gesetzt.", ausgabe)
        self.assertIn(f"Warnung: Feature-File {ziel} nicht gefunden.", ausgabe)
        self.assertEqual(marke.verlange_daten(abfrage, "auto-feature", "feature_file"), ziel)
        # Der Sitzungsordner trägt Pfade des Users und gehört nur ihm (Spec § 4.2: 0o700).
        self.assertEqual(stat.S_IMODE(os.stat(marke.marken_ordner(SITZUNG)).st_mode), 0o700)

        # Relativer Pfad gilt zum Arbeitsverzeichnis des Befehls; existiert die Datei, gibt es keine Warnung.
        os.makedirs(os.path.join(self.arbeit, "docs"))
        with open(os.path.join(self.arbeit, "docs", "ff.md"), "w", encoding="utf-8") as datei:
            datei.write("x\n")
        ausgabe = self.start("auto-feature", stdin="docs/ff.md\n")
        self.assertIn("Lauf-Marke auto-feature gesetzt.", ausgabe)
        self.assertNotIn("Warnung", ausgabe)
        self.assertEqual(marke.verlange_daten(abfrage, "auto-feature", "feature_file"),
                         os.path.join(self.arbeit, "docs", "ff.md"))

        # Ohne Argument bleiben die Daten leer: `verlange_daten` fragt nach dem Startbefehl, statt das Arbeitsverzeichnis als
        # Feature-File zu liefern.
        self.start("auto-feature", stdin=" \n")
        with self.assertRaises(Blockiert):
            marke.verlange_daten(abfrage, "auto-feature", "feature_file")

    def test_once_ohne_daten_und_verlange_daten_blockt(self):
        """Eine Marke ohne Startdaten ließe TF3/TF4 still ohne Feature-File laufen."""
        self.once("auto-feature")
        self.assertTrue(self.wirkt("auto-feature"))         # die Marke gibt es; nur ihre Daten fehlen
        with self.assertRaises(Blockiert) as ctx:
            marke.verlange_daten({"session_id": SITZUNG}, "auto-feature", "feature_file")
        self.assertEqual(ctx.exception.regel, "NS-MARKE")
        meldung = str(ctx.exception)
        self.assertTrue(meldung.startswith(NS_MARKE), meldung)
        # Der Startbefehl in der Meldung trägt die echte session_id aus der Eingabe.
        self.assertIn(f'marke.py" start auto-feature {SITZUNG} <<\'NS_ARGUMENTE\'', meldung)

    def test_once_laesst_laufende_startmarke_unberuehrt(self):
        """Ein zweiter Skill-Aufruf (Fortsetzung) registriert `once` neu; es darf die Startdaten nicht überschreiben."""
        self.start("auto-feature", stdin="ff.md\n")
        self.once("auto-feature")
        self.assertEqual(marke.verlange_daten({"session_id": SITZUNG}, "auto-feature", "feature_file"),
                         os.path.join(self.arbeit, "ff.md"))


class WechselUndEnde(MarkeTestBasis):
    def test_once_nach_ende_legt_schwache_marke_an(self):
        """Ohne neue Marke fiele der Rückfall nach einem beendeten Lauf still aus (Live-Probe Schritt 4)."""
        self.start("auto-feature")
        # Der Wortlaut ist eine Zusage: `live_probe_skill` erwartet ihn im Ergebnis des Endbefehls.
        self.assertIn("Lauf-Marke auto-feature beendet.", self.ende("auto-feature"))
        self.assertFalse(self.wirkt("auto-feature"))
        self.once("auto-feature")
        self.assertTrue(self.wirkt("auto-feature"))
        with self.assertRaises(Blockiert):                  # die neue Marke trägt keine Startdaten
            marke.verlange_daten({"session_id": SITZUNG}, "auto-feature", "feature_file")

        # Ebenso nach 49 h ohne Aktivität: Die Marke zählt nicht mehr, `once` ersetzt sie.
        marke_setzen(self.home, "alt", "auto-feature", alter_s=49 * STUNDE)
        self.assertFalse(self.wirkt("auto-feature", "alt"))
        self.once("auto-feature", "alt")
        self.assertTrue(self.wirkt("auto-feature", "alt"))

    def test_endbefehl_raeumt_schwache_marken(self):
        """Eine nur gelesene Skill-Datei wirkte sonst nach dem Lauf bis zu 48 h weiter."""
        self.start("pr-review-loop")
        self.once("auto-feature")
        self.assertFalse(self.wirkt("auto-feature"))      # ruht
        self.assertIn("Lauf-Marke pr-review-loop beendet.", self.ende("pr-review-loop"))
        self.assertFalse(self.wirkt("pr-review-loop"))
        self.assertFalse(self.wirkt("auto-feature"))      # sonst jetzt aktiv: keine fremde Startmarke läuft mehr

    def test_zwei_nur_gelesene_skills_wirken_beide(self):
        """Ruhte eine schwache Marke schon wegen einer anderen schwachen, wirkte in einer Session, die zwei Skills nur geladen
        hat, gar kein Wächter."""
        self.once("auto-feature")
        self.once("pr-review-loop")
        self.assertTrue(self.wirkt("auto-feature"))
        self.assertTrue(self.wirkt("pr-review-loop"))

    def test_ende_eines_skills_beendet_keinen_fremden_lauf(self):
        """Ein verspäteter oder doppelter Endbefehl eines Skills beendete sonst den laufenden Lauf eines anderen."""
        self.start("fix-findings")
        self.assertIn("Hinweis: keine laufende Lauf-Marke pr-review-loop", self.ende("pr-review-loop"))
        self.assertTrue(self.wirkt("fix-findings"))

    def test_skill_modus_nur_bei_security_audit(self):
        """Der Fixer verlöre seine Wächter, sobald er `auto-feature` zum Lesen lädt."""
        self.start("fix-findings")
        for ziel, bleibt in (("auto-feature", True), ("security-audit", False)):
            with self.subTest(skill=ziel):
                eingabe = {"tool_name": "Skill", "tool_input": {"skill": ziel}}
                self.assertEqual(self.haupt("fix-findings", "skill", **eingabe), (0, "", ""))
                self.assertEqual(self.wirkt("fix-findings"), bleibt)


class NurHauptsession(MarkeTestBasis):
    def test_eingaben_mit_agent_id_lassen_die_marke_unberuehrt(self):
        """Feuerte ein Skill-Hook doch in einem Subagenten (Spec § 4.1: laut Programmtext wohl nicht), legte `once` dort
        eine Marke an oder ein `security-audit`-Aufruf des Subagenten beendete den Lauf der Hauptsession."""
        self.assertEqual(self.haupt("auto-feature", "once", agent_id="a1"), (0, "", ""))
        self.assertFalse(self.wirkt("auto-feature"))

        self.start("fix-findings")
        eingabe = {"agent_id": "a1", "tool_name": "Skill", "tool_input": {"skill": "security-audit"}}
        self.assertEqual(self.haupt("fix-findings", "skill", **eingabe), (0, "", ""))
        self.assertTrue(self.wirkt("fix-findings"))


class Fehlerverhalten(MarkeTestBasis):
    def test_unlesbare_marke_fail_open_mit_meldung(self):
        """Eine unlesbare Marke sperrte sonst die Session oder verschwiege den Fehler."""
        pfad = marke_setzen(self.home, SITZUNG, "auto-feature")
        with open(pfad, "w", encoding="utf-8") as datei:
            datei.write("{müll")
        for modus in ("bash", "agent", "edit"):
            with self.subTest(modus=modus):
                code, out, err = self.haupt("auto-feature", modus)
                self.assertEqual((code, err), (0, ""))
                self.assertTrue(json.loads(out)["systemMessage"].startswith("NS-HOOK: "), out)
        log = os.path.join(self.home, ".claude", "state", "generalskills", "hookfehler.log")
        with open(log, encoding="utf-8") as datei:
            self.assertIn("NS-HOOK: ", datei.read())

    def test_ungueltiger_markeninhalt_ist_value_error(self):
        """TF3 und TF4 fangen laut Vertrag das `ValueError` einer unlesbaren Marke; jede andere Ausnahme (KeyError,
        TypeError) stürzte sie ab. Das ist die einzige Stelle, an der die Ausnahmeklasse sichtbar wird: Der Hook meldet jede."""
        pfad = marke_setzen(self.home, SITZUNG, "auto-feature")
        for inhalt in ("5", "[]", '{"quelle": "start"}', '{"ende": null}', '{"ende": null, "quelle": "x"}',
                       '{"ende": 5, "quelle": "start"}', '{"ende": null, "quelle": "start", "daten": [1]}'):
            with self.subTest(inhalt=inhalt):
                with open(pfad, "w", encoding="utf-8") as datei:
                    datei.write(inhalt)
                with self.assertRaises(ValueError):
                    marke.aktive_marke("auto-feature", SITZUNG)


class Aktivitaet(MarkeTestBasis):
    def test_aktivitaet_wird_hoechstens_alle_60_s_aufgefrischt(self):
        """Ohne Auffrischen verlöre ein Lauf mit Aktivität nach 48 h seine Wächter; ein Auffrischen vor der Prüfung
        weckte eine abgelaufene Marke mit dem nächsten Aufruf wieder auf."""
        lang = marke_setzen(self.home, SITZUNG, "auto-feature", alter_s=47 * STUNDE)
        frisch = marke_setzen(self.home, SITZUNG, "pr-review-loop", alter_s=10)
        frisch_vorher = os.stat(frisch).st_mtime
        abgelaufen = marke_setzen(self.home, SITZUNG, "fix-findings", alter_s=49 * STUNDE)
        abgelaufen_vorher = os.stat(abgelaufen).st_mtime
        # Gültige Agent-Aufrufe je Skill, damit der Prüfer (`NS-ROLLE`) nichts beanstandet; es geht hier nur um die Marke.
        for skill, beschreibung in (("auto-feature", "TF2 Impl T1"), ("pr-review-loop", "PR12 Review R1"),
                                    ("fix-findings", "PR12 Fix R1")):
            agent = {"description": beschreibung, "subagent_type": "sonnet-high", "model": "sonnet"}
            self.assertEqual(self.haupt(skill, "agent", tool_name="Agent", tool_input=agent), (0, "", ""))
        self.assertLess(time.time() - os.stat(lang).st_mtime, 60)
        self.assertEqual(os.stat(frisch).st_mtime, frisch_vorher)
        self.assertEqual(os.stat(abgelaufen).st_mtime, abgelaufen_vorher)
        self.assertFalse(self.wirkt("fix-findings"))


class Ablage(MarkeTestBasis):
    def test_aufraeumen_loescht_nur_sitzungen_ohne_aktivitaet_seit_7_tagen(self):
        """Ohne Aufräumen wüchse der Zustand ohne Grenze; ein zu grobes verlöre die Marke einer laufenden Sitzung."""
        marke_setzen(self.home, "alt", "auto-feature", alter_s=8 * TAG)
        marke_setzen(self.home, "jung", "auto-feature", alter_s=6 * TAG)
        self.start("pr-review-loop", sitzung="neu")
        marken = os.path.dirname(os.path.dirname(marken_pfad(self.home, "alt", "auto-feature")))
        self.assertEqual(sorted(os.listdir(marken)), ["jung", "neu"])

    def test_cli_lehnt_ungueltige_sitzung_und_skill_ab(self):
        """Eine nicht ersetzte oder leere `${CLAUDE_SESSION_ID}` darf keine Datei außerhalb der Marken anlegen."""
        for argumente in (("start", "auto-feature", "../x"), ("start", "auto-feature", ""),
                          ("ende", "auto-feature", "a/b"), ("start", "unbekannt", SITZUNG),
                          ("start", "auto-feature"), ("umbenennen", "auto-feature", SITZUNG)):
            with self.subTest(argumente=argumente):
                code, _out, err = starte_marke(*argumente, home=self.home, cwd=self.arbeit)
                self.assertEqual(code, 1)
                self.assertNotEqual(err, "")
        self.assertEqual(glob.glob(os.path.join(self.home, "**", "*.json"), recursive=True), [])
        self.assertFalse(os.path.exists(os.path.join(self.home, ".claude", "state", "generalskills", "x")))


if __name__ == "__main__":
    unittest.main()
