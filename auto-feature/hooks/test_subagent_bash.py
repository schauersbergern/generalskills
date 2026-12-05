"""Tests am Hook-Prozess (`/usr/bin/python3 subagent.py <modus>`): Exit-Code und stderr, keine Mocks.

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'

Wichtig für alle Tests hier: Startet Python ein fehlendes Skript, endet es ebenfalls mit Exit 2. Darum prüft
jeder Test auch den Text auf stderr und nie den Exit-Code allein.
"""
from __future__ import annotations

import unittest

from hooktest_hilfe import starte

NS_HOOK = "NS-HOOK: Prüfung fehlgeschlagen ("
MODI = ("bash", "agent", "edit", "handback", "stop")


class NsHookBeiKaputterEingabe(unittest.TestCase):
    """Ein kaputter oder abstürzender Hook ließe still alles durch (Exit 1 ist für Claude Code kein Block)."""

    def gesperrt(self, modus, eingabe, env=None):
        code, _out, err = starte(modus, eingabe, env=env)
        self.assertEqual(code, 2, err)
        self.assertIn(NS_HOOK, err)
        self.assertNotIn("NS-AGENT", err)

    def test_bash_ungueltiges_json(self):
        self.gesperrt("bash", "{kaputt")

    def test_bash_tool_input_als_liste(self):
        self.gesperrt("bash", {"tool_input": ["ls"]})

    def test_bash_cwd_als_liste_stuerzt_im_inneren_ab(self):
        self.gesperrt("bash", {"tool_input": {"command": "ls"}, "cwd": ["x"]})

    def test_bash_ungueltige_utf8_bytes(self):
        roh = b'{"tool_input":{"command":"ls \xff"}}'
        self.gesperrt("bash", roh)
        # Unter der C-Locale liest Python stdin mit surrogateescape: Die Bytes kämen als Ersatzzeichen durch.
        self.gesperrt("bash", roh, env={"LC_ALL": "C", "LANG": "C", "PYTHONUTF8": None, "PYTHONIOENCODING": None})

    def test_agent_ungueltiges_json(self):
        self.gesperrt("agent", "{kaputt")

    def test_agent_tool_input_kein_objekt(self):
        # Der Agent-Modus liest tool_input nie; nur die gemeinsame Eingabeprüfung fängt den Fehler (bash fängt ihn
        # zufällig auch über den Zugriff auf `command`).
        for eingabe in ({"tool_input": ["x"]}, {"tool_input": None}):
            with self.subTest(eingabe=eingabe):
                self.gesperrt("agent", eingabe)

    def test_unbekannter_modus(self):
        self.gesperrt("unbekannt", {})
        self.gesperrt("", {})

    def test_bash_command_ist_kein_string(self):
        # Sonst ginge ein fehlendes oder falsch typisiertes `command` ungeprüft durch.
        for eingabe in ({}, {"tool_input": {}}, {"tool_input": {"command": None}},
                        {"tool_input": {"command": 5}}, {"tool_input": {"command": ["ls"]}}):
            with self.subTest(eingabe=eingabe):
                self.gesperrt("bash", eingabe)


class AgentGesperrt(unittest.TestCase):
    def test_mit_agent_id_gesperrt(self):
        # Jede agent_id sperrt, auch eine, die als Pfadteil ungültig wäre (die Modi mit Zustand ignorieren sie).
        for agent_id in ("a1", "", "../x", "a b"):
            with self.subTest(agent_id=agent_id):
                code, _out, err = starte("agent", {"agent_id": agent_id, "tool_name": "Agent"})
                self.assertEqual(code, 2, err)
                self.assertIn("NS-AGENT", err)
                self.assertNotIn("NS-HOOK", err)

    def test_ohne_agent_id_durchgelassen(self):
        # Ohne agent_id läuft der Agent-Typ als Hauptthread; dort ist ein Agent-Aufruf Aufgabe des Hauptthreads.
        code, _out, err = starte("agent", {"tool_name": "Agent", "tool_input": {"prompt": "x"}})
        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")


class KleinsteGueltigeEingabe(unittest.TestCase):
    """Positivkontrolle: Ohne sie bestünden die Sperr-Tests auch mit einem Hook, der alles blockt."""

    def test_jeder_modus_laesst_durch(self):
        eingaben = {"bash": {"tool_input": {"command": ""}}}
        for modus in MODI:
            with self.subTest(modus=modus):
                code, out, err = starte(modus, eingaben.get(modus, {}))
                self.assertEqual((code, out, err), (0, "", ""))


if __name__ == "__main__":
    unittest.main()
