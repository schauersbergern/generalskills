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
from hooktest_hilfe import marke_setzen, marken_pfad, starte_haupt, starte_marke, tmp_von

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

    # Startdaten der Marken, die ein Test per `marke_setzen` als laufenden Start anlegt (`security-audit` braucht den Skill-Ordner).
    START_DATEN = {"auto-feature": {"feature_file": "/x/ff.md"},
                   "security-audit": {"skill_ordner": "/x/skill", "dynamisch": False, "ausgabe": None, "arbeitskopie": None}}

    def sperrt(self, skill, sitzung=SITZUNG):
        """Greift eine Marke des Skills in der Sitzung? `auto-feature`: Sonde des Agent-Aufrufs, `security-audit`: `npm --version`."""
        return self.wirkt(skill, sitzung) if skill == "auto-feature" else self.audit_sperrt(sitzung)

    def audit_sperrt(self, sitzung=SITZUNG):
        """Sperrt `audit-bash` den Befehl `npm --version` der Live-Probe in der Sitzung? Nur eine Marke (hier ohne Daten, also
        eine schwache) lässt ihn mit `NS-MARKE` sperren; ohne Marke ist er frei."""
        code, out, err = self.haupt("security-audit", "audit-bash", sitzung, tool_input={"command": "npm --version"})
        if code == 2:
            self.assertTrue(err.startswith("NS-MARKE: "), err)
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
    def test_once_legt_nur_ohne_laufende_oder_junge_beendete_marke_eine_an(self):
        """Die Skill-Hooks feuern `once` bei jedem Werkzeugaufruf (`once: true` im Frontmatter wird nicht beachtet, gemessen mit
        claude 2.1.337): Legte `once` auch nach dem Endbefehl eine Marke an, griffen die Regeln nach jedem Lauf wieder (Live-Probe
        TF4: der nächste Bash-Aufruf nach `marke.py ende security-audit` sperrte mit `NS-MARKE`). Fehlende, unlesbare und
        veraltete Marken (laufend oder beendet, älter als 48 h) ersetzt `once` weiter."""
        self.start("auto-feature")
        # Der Wortlaut ist eine Zusage: `live_probe_skill` erwartet ihn im Ergebnis des Endbefehls.
        self.assertIn("Lauf-Marke auto-feature beendet.", self.ende("auto-feature"))
        self.assertFalse(self.wirkt("auto-feature"))
        self.once("auto-feature")
        self.assertFalse(self.wirkt("auto-feature"))        # beendet und jung: keine neue Marke
        for werkzeug in ("Read", "Agent"):                  # der Hook feuert bei jedem Werkzeug
            self.assertEqual(self.haupt("auto-feature", "once", tool_name=werkzeug), (0, "", ""))
        self.assertFalse(self.wirkt("auto-feature"))

        # Ebenso nach einem Audit: Der nächste Aufruf (die Live-Probe führt `npm --version` aus) sperrt nicht mit `NS-MARKE`.
        marke_setzen(self.home, "audit", "security-audit", daten=self.START_DATEN["security-audit"])
        self.assertIn("Lauf-Marke security-audit beendet.", self.ende("security-audit", "audit"))
        for werkzeug in ("Bash", "Read", "Agent"):
            self.assertEqual(self.haupt("security-audit", "once", "audit", tool_name=werkzeug), (0, "", ""))
        self.assertFalse(self.audit_sperrt("audit"))

        # Nach 49 h ohne Aktivität zählt eine laufende Marke nicht mehr, `once` ersetzt sie.
        marke_setzen(self.home, "alt", "auto-feature", alter_s=49 * STUNDE)
        self.assertFalse(self.wirkt("auto-feature", "alt"))
        self.once("auto-feature", "alt")
        self.assertTrue(self.wirkt("auto-feature", "alt"))

        # Ebenso eine beendete Marke, die älter als 48 h ist: Der Lauf von vorgestern schützt die neue Sitzung nicht vor Regeln.
        marke_setzen(self.home, "alt-beendet", "auto-feature", ende="2026-01-02T00:00:00Z", alter_s=49 * STUNDE)
        self.once("auto-feature", "alt-beendet")
        self.assertTrue(self.wirkt("auto-feature", "alt-beendet"))
        marke_setzen(self.home, "jung-beendet", "auto-feature", ende="2026-01-02T00:00:00Z", alter_s=47 * STUNDE)
        self.once("auto-feature", "jung-beendet")
        self.assertFalse(self.wirkt("auto-feature", "jung-beendet"))

        # Eine unlesbare Marke gilt als fehlend: `once` ersetzt sie, statt am Lesen zu scheitern.
        pfad = marke_setzen(self.home, "kaputt", "auto-feature")
        with open(pfad, "w", encoding="utf-8") as datei:
            datei.write("{müll")
        self.once("auto-feature", "kaputt")
        self.assertTrue(self.wirkt("auto-feature", "kaputt"))

    def test_erneuter_skill_aufruf_nach_dem_ende_aktiviert_once_wieder(self):
        """Ohne diese Rückkehr bliebe ein zweiter Lauf in derselben Sitzung ohne Startbefehl ganz ohne Regel."""
        proben = (("auto-feature", "auto-feature"),
                  ("auto-feature", "nikskills:auto-feature"),
                  ("security-audit", "security-audit"))
        for skill, aufgerufen in proben:
            with self.subTest(skill=skill, aufgerufen=aufgerufen):
                sitzung = f"erneut-{skill}-{aufgerufen.replace(':', '_')}"
                marke_setzen(self.home, sitzung, skill, daten=self.START_DATEN[skill])
                self.ende(skill, sitzung)
                eingabe = {"tool_name": "Skill", "tool_input": {"skill": aufgerufen}}
                self.assertEqual(self.haupt(skill, "skill", sitzung, **eingabe), (0, "", ""))
                self.once(skill, sitzung)
                self.assertTrue(self.sperrt(skill, sitzung))
        with self.subTest("security-audit: schwache Marke sperrt mit NS-MARKE"):
            code, _out, err = self.haupt("security-audit", "audit-bash", "erneut-security-audit-security-audit",
                                         tool_input={"command": "npm --version"})
            self.assertEqual(code, 2)
            self.assertTrue(err.startswith("NS-MARKE: "), err)

    def test_erneuter_audit_aufruf_bei_laufender_marke_laesst_den_audit_nicht_offen(self):
        """Der erneute Aufruf von `security-audit` beendet die laufende Marke (`beende_eigene`). Bliebe sie beendet, legte `once`
        wegen der jungen beendeten Marke keine schwache an, und der Audit wäre bis zum Startbefehl ohne jede Regel offen; mit der
        Entfernung nach dem Beenden sperrt `NS-MARKE` wie vor dem Fix."""
        marke_setzen(self.home, SITZUNG, "security-audit", daten=self.START_DATEN["security-audit"])
        eingabe = {"tool_name": "Skill", "tool_input": {"skill": "security-audit"}}
        self.assertEqual(self.haupt("security-audit", "skill", **eingabe), (0, "", ""))
        self.once("security-audit")
        self.assertTrue(self.audit_sperrt())               # Exit 2, `NS-MARKE`

    def test_skill_aufruf_nach_dem_ende_nur_des_eigenen_skills(self):
        """Ein Aufruf irgendeines Skills (`superpowers:brainstorming`) belebte sonst die Regeln eines längst beendeten Laufs
        wieder, und ein Aufruf des eigenen Skills bei laufender Marke dürfte deren Startdaten nicht löschen."""
        marke_setzen(self.home, SITZUNG, "auto-feature", ende="2026-01-02T00:00:00Z")
        for fremd in ("superpowers:brainstorming", "fix-findings", "auto-feature-extra", "x:auto-feature:y", ""):
            with self.subTest(fremd=fremd):
                eingabe = {"tool_name": "Skill", "tool_input": {"skill": fremd}}
                self.assertEqual(self.haupt("auto-feature", "skill", **eingabe), (0, "", ""))
                self.once("auto-feature")
                self.assertFalse(self.wirkt("auto-feature"))
        with self.subTest("laufende Marke"):
            daten = {"feature_file": os.path.join(self.arbeit, "ff.md")}
            marke_setzen(self.home, "laufend", "auto-feature", daten=daten)
            eingabe = {"tool_name": "Skill", "tool_input": {"skill": "auto-feature"}}
            self.assertEqual(self.haupt("auto-feature", "skill", "laufend", **eingabe), (0, "", ""))
            self.assertEqual(marke.verlange_daten({"session_id": "laufend"}, "auto-feature", "feature_file"),
                             daten["feature_file"])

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


class AuditMarke(MarkeTestBasis):
    """Marke von `security-audit` mit Startdaten und `setze` (TF4 Spec § 4.1, § 4.2): Die Daten öffnen den Hooks Lese- und
    Schreib-Wurzeln, darum prüft jeder Test am CLI-Kindprozess, was nach einem Aufruf in der Markendatei steht."""

    def setUp(self):
        super().setUp()
        self.skill = os.path.join(self.home, "skills", "security-audit")
        os.makedirs(os.path.join(self.skill, "scripts"))
        for datei in ("SKILL.md", os.path.join("scripts", "poc.py")):
            with open(os.path.join(self.skill, datei), "w", encoding="utf-8") as ziel:
                ziel.write("x\n")
        self.tmp = tmp_von(self.home)
        self.repo = os.path.join(self.home, "repo")
        os.makedirs(self.repo)
        self.reviews = os.path.join(self.home, ".claude", "security-reviews")
        os.makedirs(self.reviews)

    def audit_start(self, sitzung=SITZUNG):
        return self.start("security-audit", sitzung=sitzung, stdin=f"{self.skill}\nsrc/\n")

    def daten(self, sitzung=SITZUNG):
        with open(marken_pfad(self.home, sitzung, "security-audit"), encoding="utf-8") as datei:
            return json.load(datei)["daten"]

    def setze(self, feld, wert, env=None, sitzung=SITZUNG, skill="security-audit"):
        return starte_marke("setze", skill, sitzung, feld, wert, home=self.home, cwd=self.arbeit, env=env)

    def marke_roh(self, sitzung=SITZUNG, skill="security-audit"):
        """Inhalt der Markendatei (Bytes) oder `None`, wenn es sie nicht gibt."""
        try:
            with open(marken_pfad(self.home, sitzung, skill), "rb") as datei:
                return datei.read()
        except FileNotFoundError:
            return None

    def ordner(self, *teile):
        pfad = os.path.join(*teile)
        os.makedirs(pfad, exist_ok=True)
        return pfad

    def datei(self, pfad):
        os.makedirs(os.path.dirname(pfad), exist_ok=True)
        with open(pfad, "w", encoding="utf-8") as ziel:
            ziel.write("x\n")
        return pfad

    def test_audit_start_speichert_daten(self):
        """Ein Skill-Ordner ohne realpath (Symlink) oder ein falsch gelesener Schalter öffnete die Lese-Wurzeln falsch bzw.
        sperrte `replay.py` und `pentest.py` mit `dynamisch` oder gäbe sie ohne frei; ein `shlex`-Fehler bei einem
        ungeschlossenen Anführungszeichen in den Argumenten stürzte den Start ab."""
        link = os.path.join(self.home, "link-skill")
        os.symlink(self.skill, link)
        faelle = (("mit dynamisch", "src/ dynamisch", True), ("ohne Schalter", "src/", False),
                  ("leere Argumente", "", False), ("Wort nur enthalten", "src/dynamischer nicht-dynamisch", False),
                  ("gequotet", "src/ 'dynamisch'", True), ("shlex-Fehler", 'src/ "offen dynamisch', True),
                  ("dynamisch erst in Zeile 3", "src/\ndynamisch", False))
        for nr, (name, zweite, dynamisch) in enumerate(faelle):
            with self.subTest(name):
                sitzung = f"start-daten-{nr}"          # eine Sitzung je Fall: ein zweiter Start bei laufender Marke ist abgelehnt
                ausgabe = self.start("security-audit", sitzung=sitzung, stdin=f"{link}\n{zweite}\n")
                self.assertIn("Lauf-Marke security-audit gesetzt.", ausgabe)
                self.assertEqual(self.daten(sitzung), {"skill_ordner": self.skill, "dynamisch": dynamisch,
                                                "ausgabe": None, "arbeitskopie": None})

    def test_audit_start_mit_ungueltigem_skill_ordner_ohne_marke(self):
        """Falsche Startdaten öffneten Lese-Wurzeln oder sperrten `replay.py`; die alte Form `</dev/null` legte sonst eine
        Marke ohne Skill-Ordner an, mit der jede Regel blockt."""
        ohne_poc = self.datei(os.path.join(self.home, "ohne-poc", "SKILL.md"))
        ohne_skill = self.datei(os.path.join(self.home, "ohne-skill", "scripts", "poc.py"))
        faelle = (("ohne scripts/poc.py", f"{os.path.dirname(ohne_poc)}\nsrc/\n", self.arbeit),
                  ("ohne SKILL.md", f"{os.path.dirname(os.path.dirname(ohne_skill))}\nsrc/\n", self.arbeit),
                  ("nicht vorhanden", f"{self.home}/gibt-es-nicht\nsrc/\n", self.arbeit),
                  ("leere Eingabe", "", self.arbeit),
                  ("leere Zeile im Skill-Ordner als Arbeitsverzeichnis", "\nsrc/\n", self.skill))
        for name, stdin, cwd in faelle:
            with self.subTest(name):
                code, _out, err = starte_marke("start", "security-audit", SITZUNG, home=self.home, stdin=stdin, cwd=cwd)
                self.assertEqual(code, 2)
                self.assertNotEqual(err, "")
                self.assertIsNone(self.marke_roh())

    def test_setze_speichert_realpath_und_ueberschreibt(self):
        """Ein nicht aufgelöster Pfad in der Marke liefe an den Hooks vorbei (Symlinks, `/var` gegen `/private/var`), ein
        zweites `setze` nach neuem `vorbereiten` muss die alte Arbeitskopie ersetzen, und das Setzen eines Felds darf die
        übrigen nicht löschen."""
        self.audit_start()
        x = self.ordner(self.reviews, "x")
        y = self.ordner(self.reviews, "y")
        os.symlink(y, os.path.join(self.reviews, "alias"))
        k1 = self.ordner(self.tmp, "security-audit-0123abcd", "quelle")
        k2 = self.ordner(self.tmp, "security-audit-89abcdef", "quelle")

        self.assertEqual(self.setze("ausgabe", x)[0], 0)
        self.assertEqual(self.setze("arbeitskopie", k1)[0], 0)
        self.assertEqual(self.daten(), {"skill_ordner": self.skill, "dynamisch": False, "ausgabe": x, "arbeitskopie": k1})
        self.assertEqual(self.setze("ausgabe", os.path.join(self.reviews, "alias"))[0], 0)       # Alias gespeichert als `y`
        self.assertEqual(self.setze("arbeitskopie", k2)[0], 0)
        self.assertEqual(self.daten(), {"skill_ordner": self.skill, "dynamisch": False, "ausgabe": y, "arbeitskopie": k2})

        # Die Wurzeln selbst werden per realpath verglichen: Variable und TMPDIR als Symlink (macOS: /var ist einer).
        echt = self.ordner(self.home, "aus-echt")
        os.symlink(echt, os.path.join(self.home, "aus-link"))
        sub = self.ordner(echt, "sub")
        code, _out, err = self.setze("ausgabe", sub, env={"SECURITY_AUDIT_AUSGABE": os.path.join(self.home, "aus-link")})
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.daten()["ausgabe"], sub)
        tmp_echt = self.ordner(self.home, "tmp-echt")
        os.symlink(tmp_echt, os.path.join(self.home, "tmp-link"))
        k3 = self.ordner(tmp_echt, "security-audit-fedcba98", "quelle")
        code, _out, err = self.setze("arbeitskopie", k3, env={"TMPDIR": os.path.join(self.home, "tmp-link")})
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.daten()["arbeitskopie"], k3)

    def test_setze_prueft_pfade(self):
        """Ein beliebiger Pfad in der Marke öffnete Lesen und Schreiben überall (Repo, Home, Wurzel selbst)."""
        self.audit_start()
        self.assertEqual(self.setze("ausgabe", self.ordner(self.reviews, "x"))[0], 0)
        vorher = self.marke_roh()
        wurzel = self.ordner(self.home, "aus-wurzel")
        gueltig = self.ordner(self.tmp, "security-audit-01234567", "quelle")      # als `arbeitskopie` zulässig
        faelle = [
            ("ausgabe Wurzel selbst", "ausgabe", self.reviews, None),
            ("ausgabe nicht vorhanden", "ausgabe", os.path.join(self.reviews, "fehlt"), None),
            ("ausgabe Datei statt Ordner", "ausgabe", self.datei(os.path.join(self.reviews, "datei")), None),
            ("ausgabe Symlink nach außen", "ausgabe", os.path.join(self.reviews, "aus"), None),
            ("ausgabe außerhalb der Wurzel", "ausgabe", self.ordner(self.home, "anderswo"), None),
            ("ausgabe Geschwister mit gleichem Präfix", "ausgabe", self.ordner(self.reviews + "-x", "y"), None),
            ("ausgabe Wurzel selbst per Variable", "ausgabe", wurzel, {"SECURITY_AUDIT_AUSGABE": wurzel}),
            ("ausgabe unter cwd bei leerer Variable", "ausgabe", self.ordner(self.arbeit, "x"), {"SECURITY_AUDIT_AUSGABE": ""}),
            ("arbeitskopie Symlink nach außen", "arbeitskopie", os.path.join(self.tmp, "security-audit-aaaaaaaa", "quelle"), None),
            ("arbeitskopie falscher Ordnername", "arbeitskopie", self.ordner(self.tmp, "security-audit-xyz", "quelle"), None),
            ("arbeitskopie zu lange ID", "arbeitskopie", self.ordner(self.tmp, "security-audit-0123abcdef", "quelle"), None),
            ("arbeitskopie im Repo statt im Temp-Ordner", "arbeitskopie",
             self.ordner(self.repo, "security-audit-0123abcd", "quelle"), None),
            ("arbeitskopie ohne quelle", "arbeitskopie", self.ordner(self.tmp, "security-audit-0123abcd"), None),
            ("arbeitskopie anderer Ordner im Lauf-Ordner", "arbeitskopie",
             self.ordner(self.tmp, "security-audit-0123abcd", "lieferkette"), None),
            ("arbeitskopie nicht vorhanden", "arbeitskopie", os.path.join(self.tmp, "security-audit-bbbbbbbb", "quelle"), None),
            ("arbeitskopie Datei statt Ordner", "arbeitskopie",
             self.datei(os.path.join(self.tmp, "security-audit-cccccccc", "quelle")), None),
            ("Feld skill_ordner", "skill_ordner", gueltig, None),
            ("Feld dynamisch", "dynamisch", gueltig, None),
        ]
        os.symlink(self.repo, os.path.join(self.reviews, "aus"))
        os.makedirs(os.path.join(self.tmp, "security-audit-aaaaaaaa"))
        os.symlink(self.repo, os.path.join(self.tmp, "security-audit-aaaaaaaa", "quelle"))
        for name, feld, wert, env in faelle:
            with self.subTest(name):
                code, _out, err = self.setze(feld, wert, env=env)
                self.assertEqual(code, 2)
                self.assertNotEqual(err, "")
                self.assertEqual(self.marke_roh(), vorher)

    def test_setze_nur_auf_aktive_startmarke_von_security_audit(self):
        """Ein `setze` auf eine beendete, abgelaufene oder schwache Marke, ohne Marke, für einen anderen Skill oder mit
        falscher Argumentzahl legte Wurzeln für einen Lauf an, der keiner ist (oder aus einer Marke, die nicht zu ihm gehört)."""
        ziel = self.ordner(self.reviews, "x")
        daten = {"skill_ordner": self.skill, "dynamisch": False, "ausgabe": None, "arbeitskopie": None}
        marke_setzen(self.home, "s-beendet", "security-audit", ende="2026-01-02T00:00:00Z", daten=daten)
        marke_setzen(self.home, "s-alt", "security-audit", daten=daten, alter_s=49 * STUNDE)
        marke_setzen(self.home, "s-schwach", "security-audit", quelle="once")
        marke_setzen(self.home, "s-fremd", "auto-feature", daten={"feature_file": "x"})
        faelle = (("beendet", "s-beendet", "security-audit"), ("49 h alt", "s-alt", "security-audit"),
                  ("schwach", "s-schwach", "security-audit"), ("keine Marke", "s-keine", "security-audit"),
                  ("anderer Skill", "s-fremd", "auto-feature"), ("anderer Skill ohne Marke", "s-keine", "auto-feature"))
        for name, sitzung, skill in faelle:
            with self.subTest(name):
                vorher = (self.marke_roh(sitzung, "security-audit"), self.marke_roh(sitzung, skill))
                code, _out, err = self.setze("ausgabe", ziel, sitzung=sitzung, skill=skill)
                self.assertEqual(code, 2)
                self.assertNotEqual(err, "")
                self.assertEqual((self.marke_roh(sitzung, "security-audit"), self.marke_roh(sitzung, skill)), vorher)

        self.audit_start()
        vorher = self.marke_roh()
        for name, argumente in (("ohne Wert", ("ausgabe",)), ("zwei Werte", ("ausgabe", ziel, ziel))):
            with self.subTest(name):
                code, _out, err = starte_marke("setze", "security-audit", SITZUNG, *argumente, home=self.home,
                                               cwd=self.arbeit)
                self.assertEqual(code, 2)
                self.assertNotEqual(err, "")
                self.assertEqual(self.marke_roh(), vorher)

    def test_abgelehnter_start_laesst_keine_marke_zurueck(self):
        """Der `once`-Hook legt auf demselben Aufruf wie der Startbefehl eine schwache Marke an. Lehnt der Start ab (Exit 2), sagt
        der Skilltext „kein Start, keine Marke, kein Endbefehl“; bliebe die schwache liegen, sperrte `NS-MARKE` jeden Bash-, Lese-
        und Schreibaufruf der Session bis zu 48 h, und der genannte Startbefehl scheiterte wieder."""
        sitzung = "abgelehnt-once"
        marke_setzen(self.home, sitzung, "security-audit", quelle="once", daten=None)
        self.assertTrue(self.audit_sperrt(sitzung))
        code, _out, err = starte_marke("start", "security-audit", sitzung, home=self.home,
                                       stdin="${CLAUDE_SKILL_DIR}\nsrc/\n", cwd=self.arbeit)
        self.assertEqual(code, 2)
        self.assertNotEqual(err, "")
        self.assertFalse(self.audit_sperrt(sitzung))

    def test_abgelehnter_start_beendet_keine_laufende_audit_marke(self):
        """Der Startbefehl ist eine freie Form (jeder Audit-Hook lässt ihn durch), sein Argument kommt vom Modell. Beendete ein
        abgelehnter Start (falscher Skill-Ordner, fehlende Platzhalter-Ersetzung) auch eine LAUFENDE Startmarke, wäre ein
        fehlerhafter Start ein zweiter Ausweg aus dem Audit, ohne den Endbefehl, den die Meldungen bewusst nicht nennen: Danach
        liefe jeder Bash-Befehl, jedes Lesen und Schreiben ohne Regeln."""
        ohne_poc = self.datei(os.path.join(self.home, "ohne-poc", "SKILL.md"))
        daten = {"skill_ordner": self.skill, "dynamisch": False, "ausgabe": None, "arbeitskopie": None}
        faelle = (("Platzhalter nicht ersetzt", "${CLAUDE_SKILL_DIR}\nsrc/\n"),
                  ("Ordner ohne scripts/poc.py", f"{os.path.dirname(ohne_poc)}\nsrc/\n"),
                  ("Ordner nicht vorhanden", f"{self.home}/gibt-es-nicht\nsrc/\n"), ("leere Eingabe", ""))
        for name, stdin in faelle:
            with self.subTest(name):
                sitzung = "abgelehnt-laufend-" + name.split()[0].lower()
                marke_setzen(self.home, sitzung, "security-audit", quelle="start", daten=daten)
                code, _out, err = starte_marke("start", "security-audit", sitzung, home=self.home, stdin=stdin, cwd=self.arbeit)
                self.assertEqual(code, 2)
                self.assertNotEqual(err, "")
                code, _out, err = self.haupt("security-audit", "audit-bash", sitzung, tool_input={"command": "npm --version"})
                self.assertEqual(code, 2)
                self.assertTrue(err.startswith("NS-HOST: "), err)

    def fake_skill(self, *teile):
        """Ein Ordner, der wie der Skill aussieht (`SKILL.md`, `scripts/poc.py`), an einem Ort, den das Modell oder das geprüfte
        Repo beschreiben kann."""
        ordner = os.path.join(*teile)
        self.datei(os.path.join(ordner, "SKILL.md"))
        self.datei(os.path.join(ordner, "scripts", "poc.py"))
        return ordner

    def test_neustart_bei_laufender_startmarke_wird_abgelehnt(self):
        """Der Startbefehl ist frei vor jeder Prüfung. Überschriebe ein zweiter Start die laufende Marke, könnte das Modell mitten im
        Audit einen selbst geschriebenen Ordner (`<ausgabe>/fake/{SKILL.md,scripts/poc.py}`, Write ist im Ausgabeordner erlaubt)
        als `skill_ordner` eintragen: `python3 -I <ausgabe>/fake/scripts/poc.py` liefe dann als vorgeschriebener Befehl, und `dynamisch`
        in Zeile 2 schaltete `replay`/`pentest` frei. Neu starten geht nur ohne laufende Startmarke: nach dem Endbefehl, nach einem
        erneuten Skill-Aufruf (`beende_eigene`), nach 48 h und über eine schwache Marke."""
        fake = self.fake_skill(self.reviews, "lauf", "fake")
        self.audit_start()
        vorher = self.marke_roh()
        for name, stdin in (("selbst geschriebener Ordner mit dynamisch", f"{fake}\nsrc/ dynamisch\n"),
                            ("derselbe Skill-Ordner", f"{self.skill}\nsrc/\n")):
            with self.subTest(name):
                code, _out, err = starte_marke("start", "security-audit", SITZUNG, home=self.home, stdin=stdin, cwd=self.arbeit)
                self.assertEqual(code, 2)
                self.assertIn("läuft schon", err)
                self.assertEqual(self.marke_roh(), vorher)
        with self.subTest("nach dem Endbefehl"):
            self.ende("security-audit")
            self.audit_start()
            self.assertEqual(self.daten()["skill_ordner"], self.skill)
        with self.subTest("nach dem erneuten Skill-Aufruf"):
            eingabe = {"tool_name": "Skill", "tool_input": {"skill": "security-audit"}}
            self.assertEqual(self.haupt("security-audit", "skill", **eingabe), (0, "", ""))
            self.audit_start()
        with self.subTest("schwache Marke"):
            marke_setzen(self.home, "s-schwach", "security-audit", quelle="once")
            self.audit_start("s-schwach")
        with self.subTest("Marke älter als 48 h"):
            marke_setzen(self.home, "s-alt", "security-audit", daten=self.START_DATEN["security-audit"], alter_s=49 * STUNDE)
            self.audit_start("s-alt")
        with self.subTest("andere Sitzung"):
            self.audit_start("s-andere")

    def test_skill_ordner_im_beschreibbaren_bereich_wird_abgelehnt(self):
        """`SKILL.md` und `scripts/poc.py` weisen keinen Ordner als den Skill aus: Die Arbeitskopie (Inhalt des geprüften Repos) und
        der Ausgabe-Ordner (Write des Modells) enthalten beliebige Dateien. Ein Ordner dort als `skill_ordner` gäbe dem Inhalt den
        Rang eines vorgeschriebenen Skripts. Auch über einen Symlink (realpath)."""
        aussen = os.path.join(self.home, "andere-ausgabe")
        orte = (("Ausgabe-Wurzel", self.fake_skill(self.reviews, "lauf", "fake"), None),
                ("Arbeitskopie", self.fake_skill(self.tmp, "security-audit-01234567", "quelle", "fake"), None),
                ("Agent-Statistik", self.fake_skill(self.home, ".claude", "agent-stats", "fake"), None),
                ("Ausgabe-Wurzel aus der Umgebung", self.fake_skill(aussen, "lauf", "fake"), {"SECURITY_AUDIT_AUSGABE": aussen}))
        for name, ordner, env in orte:
            with self.subTest(name):
                sitzung = "fake-" + name.split()[0].lower()
                code, _out, err = starte_marke("start", "security-audit", sitzung, home=self.home, stdin=f"{ordner}\nsrc/\n",
                                               cwd=self.arbeit, env=env)
                self.assertEqual(code, 2)
                self.assertIn("beschreibbar", err)
                self.assertIsNone(self.marke_roh(sitzung))
        with self.subTest("abweichende Groß-/Kleinschreibung (APFS ist case-insensitiv, realpath normalisiert sie nicht)"):
            self.fake_skill(self.reviews, "lauf", "grossklein")
            varianten = (("Ausgabe-Wurzel", os.path.join(self.home, ".CLAUDE", "Security-Reviews", "lauf", "grossklein")),
                         ("Agent-Statistik", os.path.join(self.home, ".Claude", "Agent-Stats", "fake")),
                         ("Arbeitskopie", os.path.join(self.tmp, "SECURITY-AUDIT-0123ABCD", "quelle", "fake")))
            self.fake_skill(self.home, ".claude", "agent-stats", "fake")
            self.fake_skill(self.tmp, "security-audit-0123abcd", "quelle", "fake")
            gesehen = 0
            for name, pfad in varianten:
                if not os.path.isfile(os.path.join(pfad, "SKILL.md")):
                    continue                            # case-sensitives Dateisystem: die Variante ist ein anderer Ordner
                gesehen += 1
                code, _out, err = starte_marke("start", "security-audit", "fake-case-" + name.split()[0].lower(), home=self.home,
                                               stdin=f"{pfad}\nsrc/\n", cwd=self.arbeit)
                self.assertEqual(code, 2, name)
                self.assertIn("beschreibbar", err, name)
            if not gesehen:
                self.skipTest("case-sensitives Dateisystem: keine Variante zeigt auf den echten Ordner")
        with self.subTest("Symlink in die Ausgabe"):
            link = os.path.join(self.home, "link-fake")
            os.symlink(os.path.join(self.reviews, "lauf", "fake"), link)
            code, _out, err = starte_marke("start", "security-audit", "fake-link", home=self.home, stdin=f"{link}\nsrc/\n",
                                           cwd=self.arbeit)
            self.assertEqual(code, 2)
            self.assertIsNone(self.marke_roh("fake-link"))
        with self.subTest("echter Skill-Ordner bleibt möglich"):
            self.audit_start("fake-echt")


if __name__ == "__main__":
    unittest.main()
