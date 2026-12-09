"""Tests von `NS-ROLLE` (Spec § 4.5, TF2-D1) und der Marken-Wirkung (TF2-D2) am ersten echten Prüfer, keine Mocks.

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'

Jeder Test startet `hauptsession.py <skill> agent` als Kindprozess mit gesetzter Lauf-Marke (`marke_setzen`). Als Sonde für
die Marken-Wirkung dient ein Aufruf ohne Präfix: Er ist mit aktiver Marke gesperrt und ohne sie frei.
"""
from __future__ import annotations

import json
import os
import subprocess
import unittest

import marke
from hooktest_hilfe import HOOKS, marke_setzen, marken_pfad, starte_haupt, starte_marke
from test_hauptsession_marke import MarkeTestBasis, SITZUNG, STUNDE

AF, PRL, FIX = "auto-feature", "pr-review-loop", "fix-findings"
OHNE_PRAEFIX = "Spec-Review R1"           # Sonde: mit aktiver Marke gesperrt, sonst frei


class RolleTestBasis(MarkeTestBasis):
    def agent(self, skill, beschreibung, subagent_type="sonnet-high", model="sonnet", sitzung=SITZUNG, **zusatz):
        werkzeug = {"description": beschreibung, "prompt": "x"}
        if subagent_type is not None:
            werkzeug["subagent_type"] = subagent_type
        if model is not None:
            werkzeug["model"] = model
        return self.haupt(skill, "agent", sitzung=sitzung, tool_name="Agent", tool_input=werkzeug, **zusatz)

    def laeuft(self, skill, **marke_args):
        marke_setzen(self.home, SITZUNG, skill, **marke_args)

    def assertFrei(self, ergebnis):
        self.assertEqual(ergebnis, (0, "", ""))

    def assertGesperrt(self, ergebnis, regel, *teile):
        code, out, err = ergebnis
        self.assertEqual((code, out), (2, ""), err)
        self.assertIn(regel + ":", err)
        for teil in teile:
            self.assertIn(teil, err)
        return err


class Praefix(RolleTestBasis):
    def test_falsches_oder_fehlendes_praefix_gesperrt(self):
        """Ein Agent ohne passendes Präfix liefe durch und fehlte in der Statistik."""
        for skill, beschreibung in ((AF, "PR12 Impl T1"), (AF, "FF Impl T1"), (AF, "audit Fix R1"),
                                    (PRL, "TF2 Review R1"), (PRL, "audit Fix R1"),
                                    (FIX, "Fix R1"), (FIX, "TF2 Fix R1"), (FIX, "FF Fix R1")):
            with self.subTest(skill=skill, beschreibung=beschreibung):
                self.laeuft(skill)
                err = self.assertGesperrt(self.agent(skill, beschreibung), "NS-ROLLE", "description")
                # Das Ziel der Meldung: der Ausweg mit dem Endbefehl, in Backticks, damit der Satzpunkt außerhalb steht.
                self.assertIn(f"`{marke.endbefehl(skill, SITZUNG)}`.", err)

    def test_rolle_ausserhalb_rollen_gesperrt(self):
        """Eine Tippfehler-Rolle fiele aus der Gruppierung der Statistik."""
        for skill, beschreibung in ((AF, "TF2 Spec-Reveiw R1"), (PRL, "PR12 Reveiw R1"), (FIX, "audit Fixx R1"),
                                    (AF, "TF2 spec-review R1")):
            with self.subTest(beschreibung=beschreibung):
                self.laeuft(skill)
                self.assertGesperrt(self.agent(skill, beschreibung), "NS-ROLLE", "ROLLEN")


class StatistikQuelle(unittest.TestCase):
    def test_agent_stats_ist_unter_dem_hook_interpreter_lesbar(self):
        """Der Hook läuft unter `/usr/bin/python3` (3.9) und parst `agent-stats.py` per `ast`; eine 3.10+-Syntax dort (`match`,
        gleiche Quotes im f-String) sperrte fail-closed jeden Agent-Aufruf, ohne dass `test_agent_stats.py` (läuft mit dem
        neueren `python3`) es merkt. Der Test liest die Werte deshalb im Kindprozess mit `/usr/bin/python3`."""
        code = ("import json, sys; sys.path.insert(0, sys.argv[1]); import hauptsession; "
                "muster, rollen = hauptsession._statistik_werte(); "
                "print(json.dumps([muster.pattern, list(rollen), [hauptsession._praefix_art(muster.match(b)) "
                "for b in ('TF2a Impl', 'PR12 Fix', 'PR #12 Fix', 'audit Fix')]]))")
        lauf = subprocess.run(["/usr/bin/python3", "-I", "-c", code, HOOKS], capture_output=True, text=True, timeout=30)
        self.assertEqual(lauf.returncode, 0, lauf.stderr)
        muster, rollen, arten = json.loads(lauf.stdout)
        self.assertIn("Impl", rollen)
        self.assertEqual(arten, ["TF", "PR", "PR", "audit"])         # Gruppenstruktur, die `_praefix_art` voraussetzt


class Modell(RolleTestBasis):
    def test_modell_passt_nicht_gesperrt(self):
        """Ein Agent mit dem falschen Modell liefe auf der falschen Stufe (Kosten, Reviewtiefe)."""
        faelle = (("opus-xhigh", None), ("opus-xhigh", "sonnet"), ("opus-high", "sonnet"),
                  ("sonnet-high", "opus"), ("sonnet-xhigh", None),
                  ("general-purpose", None), (None, None), ("general-purpose", ""), (None, ""))
        for subagent_type, model in faelle:
            with self.subTest(subagent_type=subagent_type, model=model):
                self.laeuft(AF)
                self.assertGesperrt(self.agent(AF, "TF2 Impl T1", subagent_type, model), "NS-ROLLE", "model")

    def test_passendes_modell_frei(self):
        for subagent_type, model in (("opus-xhigh", "opus"), ("sonnet-high", "sonnet"), ("general-purpose", "sonnet"),
                                     (None, "opus"), ("Explore", None), ("codex:codex-rescue", None)):
            with self.subTest(subagent_type=subagent_type, model=model):
                self.laeuft(AF)
                self.assertFrei(self.agent(AF, "TF2 Impl T1", subagent_type, model))


class Fehler(RolleTestBasis):
    def test_fehler_mit_marke_gesperrt(self):
        """Ein kaputter Agent-Prüfer ließe bei aktivem Lauf alles durch (Rollenregel still aus)."""
        self.laeuft(AF)
        err = self.assertGesperrt(self.agent(AF, 12), "NS-HOOK", "Prüfung fehlgeschlagen")
        self.assertIn(f"`{marke.endbefehl(AF, SITZUNG)}`.", err)

    def test_fehler_ohne_marke_frei(self):
        """Ohne Lauf läuft die Prüfung gar nicht; ein Fehler darf dann nichts sperren."""
        self.assertFrei(self.agent(AF, 12))


class KorrekteAufrufe(RolleTestBasis):
    def test_vorgeschriebene_aufrufe_frei(self):
        """Würde ein vorgeschriebener Schritt gesperrt, bliebe der Lauf stecken."""
        faelle = ((FIX, "PR12 Repro"), (PRL, "PR12 Review R1 Korrektheit+Verträge-AF"), (FIX, "PR 12 Fix R2"),
                  (FIX, "audit Fix R1"), (AF, "TF2: Impl-V T1"), (AF, "TF2 Recherche CLI"),
                  (PRL, "PR #12 Delta-Review R2"), (AF, "tf2 Task-Review-M T3"), (AF, "TF2a Spec-Review-H R1"))
        for skill, beschreibung in faelle:
            with self.subTest(skill=skill, beschreibung=beschreibung):
                self.laeuft(skill)
                self.assertFrei(self.agent(skill, beschreibung))


class MarkenWirkung(RolleTestBasis):
    def sonde(self, skill=AF, sitzung=SITZUNG, **zusatz):
        return self.agent(skill, OHNE_PRAEFIX, sitzung=sitzung, **zusatz)

    def test_ohne_marke_frei(self):
        self.assertFrei(self.sonde())

    def test_nach_ende_frei(self):
        """Ohne Endbefehl-Wirkung bliebe die Session nach dem Lauf gesperrt."""
        self.laeuft(AF)
        self.assertGesperrt(self.sonde(), "NS-ROLLE")
        code, out, err = starte_marke("ende", AF, SITZUNG, home=self.home)
        self.assertEqual((code, err), (0, ""), out)
        self.assertFrei(self.sonde())

    def test_48h_ohne_aktivitaet_frei(self):
        self.laeuft(AF, alter_s=49 * STUNDE)
        self.assertFrei(self.sonde())

    def test_lange_aktiv_wirkt(self):
        """Ein Lauf, vor Tagen begonnen und vor 1 h noch aktiv, darf nicht ablaufen (die Marke startet am 1.1.)."""
        self.laeuft(AF, alter_s=STUNDE)
        self.assertGesperrt(self.sonde(), "NS-ROLLE")

    def test_andere_session_wirkungslos(self):
        self.laeuft(AF)
        self.assertFrei(self.sonde(sitzung="99999999-aaaa-bbbb-cccc-dddddddddddd"))

    def test_anderer_workflow_skill_gestartet(self):
        """Der Start eines anderen Workflow-Skills beendet den alten Lauf, sonst sperrte er weiter."""
        self.laeuft(AF)
        self.assertGesperrt(self.sonde(), "NS-ROLLE")
        code, out, err = starte_marke("start", FIX, SITZUNG, home=self.home, stdin="")
        self.assertEqual((code, err), (0, ""), out)
        self.assertFrei(self.sonde(AF))
        self.assertGesperrt(self.agent(FIX, "Fix R1"), "NS-ROLLE")

    def test_subagent_unberuehrt(self):
        """Subagenten tragen `agent_id`; die Wächter der Hauptsession gelten für sie nicht, und `once` legt nichts an."""
        self.laeuft(AF)
        self.assertFrei(self.sonde(agent_id="a1"))
        code, out, err = starte_haupt(AF, "once", self.eingabe(SITZUNG + "x", agent_id="a1"), self.home)
        self.assertEqual((code, out, err), (0, "", ""))
        self.assertFalse(os.path.exists(os.path.dirname(marken_pfad(self.home, SITZUNG + "x", AF))))

    def test_gelesener_skill_neben_laufendem_review(self):
        """Wird `auto-feature` nur gelesen (`once`), darf er den laufenden Review nicht lahmlegen und selbst nicht sperren."""
        self.laeuft(PRL)
        code, out, err = starte_haupt(AF, "once", self.eingabe(), self.home)
        self.assertEqual((code, out, err), (0, "", ""))
        self.assertFrei(self.agent(PRL, "PR12 Delta-Review R2"))
        self.assertFrei(self.sonde(AF))
        self.assertGesperrt(self.sonde(PRL), "NS-ROLLE")
        # `once` hat eine schwache Marke angelegt: Sie ruht nur, solange die fremde Startmarke läuft, und wirkt danach.
        marke_setzen(self.home, SITZUNG, PRL, ende="2026-01-02T00:00:00Z")
        self.assertFrei(self.sonde(PRL))
        self.assertGesperrt(self.sonde(AF), "NS-ROLLE")


if __name__ == "__main__":
    unittest.main()
