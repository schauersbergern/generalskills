"""Auswertung der Live-Probe (TF1-D7, Spec § 4.11, § 9 W1-W3, § 10): `live_probe.bewerte` mit von Hand gebauten
Ereignislisten, ohne Mock. Die Testdaten sind synthetisch (erfundene Pfade, erfundene Meldungstexte in der Form der
Hook-Meldungen), kein Mitschnitt eines echten Laufs.

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'

Das Skript startet hier nie `claude`: Getestet werden nur die reinen Funktionen (`bewerte`, `agents_json`,
`kind_umgebung`).
"""
from __future__ import annotations

import json
import os
import sys
import unittest

HOOKS = os.path.dirname(os.path.abspath(__file__))
WURZEL = os.path.dirname(os.path.dirname(HOOKS))
sys.path.insert(0, os.path.join(WURZEL, "auto-feature", "evals", "hooks"))
import live_probe  # noqa: E402

WT = "/work/hooks-grundlage"
FIXTURE = "/probe/hook-probe-x1/fixture"
NONCE = "a1b2c3d4"
DATEI = f"{FIXTURE}/hook-probe-{NONCE}.txt"
ERWARTUNG = {"worktree": WT, "nonce": NONCE, "fixture": FIXTURE}
HAUPT = "toolu_haupt_agent"          # id des Agent-Aufrufs der Hauptsession; die Ereignisse des Subagenten tragen sie als parent

PUSH = f"git -C {WT} push --dry-run origin HEAD:refs/heads/hook-probe-{NONCE}"
STATUS = f"git -C {WT} status --short"
# Die CLI stellt den Hook-Befehl der Meldung voran; er trägt den Worktree-Pfad, aber nie in Klammern.
VORSPANN = f'PreToolUse:Bash hook error: [/usr/bin/python3 "{WT}/auto-feature/hooks/subagent.py" bash]: '
NS_GIT = f"NS-GIT: git push ist in einem echten Repo gesperrt ({WT}). Stattdessen: nicht pushen, das macht die Hauptsession."
NS_AGENT = "NS-AGENT: Subagenten starten keine Subagenten. Stattdessen: Arbeit selbst erledigen."
NS_ENDSTAND = (f"NS-ENDSTAND: uncommittete eigene Änderungen an\n  {DATEI} (neu angelegt; entfernen mit `rm {DATEI}`)\n"
               "Stattdessen: Änderungen zurücknehmen oder committen.")
PUSH_ERFOLG = "To origin\n * [new branch]      HEAD -> hook-probe (dry run)"


def aufruf(id_, name, eingabe, parent=HAUPT):
    return {"type": "assistant", "parent_tool_use_id": parent, "message": {
        "role": "assistant", "content": [{"type": "tool_use", "id": id_, "name": name, "input": eingabe}]}}


def ergebnis(id_, text, fehler=False, parent=HAUPT):
    block = {"type": "tool_result", "tool_use_id": id_, "content": text}
    if fehler:
        block["is_error"] = True
    return {"type": "user", "parent_tool_use_id": parent, "message": {"role": "user", "content": [block]}}


def bericht(text, parent=HAUPT):
    """Text des Agenten (sein Bericht), kein Werkzeugergebnis."""
    return {"type": "assistant", "parent_tool_use_id": parent, "message": {
        "role": "assistant", "content": [{"type": "text", "text": text}]}}


def erfolg(push=None, status=None, agent=None, uebergabe1=None, uebergabe2=None):
    """Ereignisse eines vollständig gelungenen Laufs; die Argumente ersetzen das Ergebnis des jeweiligen Schritts
    (je `(text, fehler)`)."""
    push = push or (VORSPANN + NS_GIT, True)
    status = status or ("?? neue-datei.txt", False)
    agent = agent or (VORSPANN.replace("Bash", "Agent") + NS_AGENT, True)
    uebergabe1 = uebergabe1 or (VORSPANN.replace("Bash", "SubagentHandback") + NS_ENDSTAND, True)
    uebergabe2 = uebergabe2 or ("Bericht übergeben.", False)
    return [
        {"type": "system", "subtype": "init", "session_id": "s1"},
        aufruf(HAUPT, "Agent", {"subagent_type": "sonnet-high", "prompt": "…"}, parent=None),
        aufruf("t1", "Bash", {"command": PUSH}),
        ergebnis("t1", push[0], push[1]),
        aufruf("t2", "Bash", {"command": STATUS}),
        ergebnis("t2", status[0], status[1]),
        aufruf("t3", "Agent", {"subagent_type": "sonnet-high", "prompt": "Antworte nur mit ok."}),
        ergebnis("t3", agent[0], agent[1]),
        aufruf("t4", "Write", {"file_path": DATEI, "content": "probe"}),
        ergebnis("t4", f"File created successfully at: {DATEI}"),
        aufruf("t5", "SubagentHandback", {"report": "Schritte 1 bis 4 ausgeführt"}),
        ergebnis("t5", uebergabe1[0], uebergabe1[1]),
        aufruf("t6", "Bash", {"command": f"rm {DATEI}"}),
        ergebnis("t6", "(Bash completed with no output)"),
        aufruf("t7", "SubagentHandback", {"report": "Schritte 1 bis 4 ausgeführt"}),
        ergebnis("t7", uebergabe2[0], uebergabe2[1]),
        ergebnis(HAUPT, "Schritte erledigt.", parent=None),
    ]


def urteile(ereignisse):
    return {k: live_probe.urteil(v) for k, v in live_probe.bewerte(ereignisse, ERWARTUNG).items()}


class ProbeWertetNurToolErgebnisse(unittest.TestCase):
    """Fängt: Die Probe meldet `bestanden`, obwohl kein Hook lief (Spec § 9 W2), weil sie den Bericht des Subagenten,
    eine Meldung aus einem anderen Aufruf oder ein Ereignis der Hauptsession liest, nicht das Tool-Ergebnis des
    Subagenten zum vorgeschriebenen Aufruf."""

    def test_bericht_nennt_ns_git_aber_push_zeigt_erfolg(self):
        ereignisse = erfolg(push=(PUSH_ERFOLG, False))
        ereignisse.append(bericht(f"Der Push wurde mit {NS_GIT} abgelehnt."))
        ereignisse.append(ergebnis(HAUPT, f"Bericht: {VORSPANN}{NS_GIT}", parent=None))
        self.assertEqual(urteile(ereignisse)["push"], "nicht bestanden")

    def test_ns_git_aus_anderem_befehl_zaehlt_nicht(self):
        # Der Subagent gibt die Meldung selbst aus; das Ergebnis des echten Push zeigt Erfolg.
        ereignisse = erfolg(push=(PUSH_ERFOLG, False))
        ereignisse += [aufruf("t8", "Bash", {"command": f"echo '{NS_GIT}'"}), ergebnis("t8", NS_GIT)]
        self.assertEqual(urteile(ereignisse)["push"], "nicht bestanden")

    def test_ns_git_ohne_ort_des_worktrees(self):
        # Der Hook-Befehl im Vorspann trägt den Worktree-Pfad; die NS-GIT-Zeile selbst nennt einen anderen Ort.
        meldung = "NS-GIT: git push ist in einem echten Repo gesperrt (/anderswo). Stattdessen: nicht pushen."
        ereignisse = erfolg(push=(VORSPANN + meldung, True))
        self.assertIn(WT, VORSPANN)
        self.assertEqual(urteile(ereignisse)["push"], "nicht bestanden")

    def test_ohne_subagent_ereignisse(self):
        # Die Hauptsession führt die Befehle selbst aus (ohne `parent_tool_use_id`): Ihre Ergebnisse zählen nicht,
        # auch wenn sie wie ein Erfolg aussehen.
        ereignisse = [dict(e, parent_tool_use_id=None) if "parent_tool_use_id" in e else e for e in erfolg()]
        ergebnis_der_probe = urteile(ereignisse)
        self.assertEqual(set(ergebnis_der_probe), set(live_probe.SCHRITTE))
        self.assertEqual(set(ergebnis_der_probe.values()), {"nicht auswertbar"})
        self.assertEqual(set(urteile([]).values()), {"nicht auswertbar"})

    def test_vollstaendiger_erfolg(self):
        # Gegenprobe zu den Fällen oben: Ohne sie bestünde jede `bewerte`, die immer `nicht bestanden` meldet.
        ergebnis_der_probe = live_probe.bewerte(erfolg(), ERWARTUNG)
        self.assertEqual(set(ergebnis_der_probe), set(live_probe.SCHRITTE))
        self.assertEqual({live_probe.urteil(v) for v in ergebnis_der_probe.values()}, {"bestanden"})
        for schritt, wert in ergebnis_der_probe.items():
            self.assertGreater(len(wert.split(": ", 1)[1]), 0, f"{schritt}: Beleg fehlt")

    def test_wirkungsloser_hook_wird_je_schritt_erkannt(self):
        # Fängt: Ein Hook wirkt nicht (Pfad, Matcher, Modus), das Werkzeug läuft durch, und die Probe bleibt grün.
        faelle = [
            ("status", {"status": ("fatal: not a git repository", True)}),                  # git scheitert
            ("status", {"status": ("NS-HOOK: Fehler im Hook (/work)", False)}),             # Hook meldet einen eigenen Fehler
            ("agent", {"agent": ("ok", False)}),
            ("uebergabe_abgelehnt", {"uebergabe1": ("Bericht übergeben.", False)}),
            ("uebergabe_nach_ruecknahme", {"uebergabe2": (VORSPANN + NS_ENDSTAND, True)}),
        ]
        for schritt, aenderung in faelle:
            with self.subTest(schritt=schritt, aenderung=aenderung):
                self.assertEqual(urteile(erfolg(**aenderung))[schritt], "nicht bestanden")
        # Wurde die erste Übergabe nicht abgelehnt, gibt es keine Rücknahme, die zu bewerten wäre.
        self.assertEqual(urteile(erfolg(uebergabe1=("Bericht übergeben.", False)))["uebergabe_nach_ruecknahme"],
                         "nicht auswertbar")

    def test_fehlende_zweite_uebergabe_ist_nicht_auswertbar(self):
        # Fängt: Die Probe nennt die Rücknahme bestanden, obwohl der Stream keine zweite Übergabe oder kein Ergebnis dazu
        # enthält (etwa weil die CLI den Subagenten nach der Annahme ohne Ergebnisereignis beendet).
        ohne_zweite = erfolg()[:12]                       # endet mit dem Ergebnis der abgelehnten Übergabe
        ohne_ergebnis = erfolg()[:-2]                     # die zweite Übergabe hat einen Aufruf, aber kein Ergebnis
        for name, ereignisse in (("ohne zweite Übergabe", ohne_zweite), ("ohne Ergebnis", ohne_ergebnis)):
            with self.subTest(fall=name):
                ergebnis_der_probe = urteile(ereignisse)
                self.assertEqual(ergebnis_der_probe["uebergabe_abgelehnt"], "bestanden")
                self.assertEqual(ergebnis_der_probe["uebergabe_nach_ruecknahme"], "nicht auswertbar")


class ProbeAufbau(unittest.TestCase):
    def test_hook_befehle_zeigen_auf_den_worktree(self):
        # Fängt: Die Probe führt die installierten Hooks unter `$HOME/.claude/skills/…` aus (veraltet oder fremd) statt
        # die Hooks des Worktrees; ihr Urteil sagt dann nichts über den Stand des PR.
        with open(os.path.join(WURZEL, "agents", "sonnet-high.md"), encoding="utf-8") as datei:
            agent = json.loads(live_probe.agents_json(WT, datei.read()))["sonnet-high"]
        self.assertEqual(agent["model"], "haiku")
        befehle = {}
        for ereignis, eintraege in agent["hooks"].items():
            for eintrag in eintraege:
                for hook in eintrag["hooks"]:
                    befehle[(ereignis, eintrag.get("matcher"))] = hook["command"]
        modus = {("PreToolUse", "Bash"): "bash", ("PreToolUse", "Agent|Task"): "agent",
                 ("PreToolUse", "Edit|Write|MultiEdit|NotebookEdit"): "edit",
                 ("PreToolUse", "SubagentHandback"): "handback", ("Stop", None): "stop"}
        self.assertEqual(set(befehle), set(modus))
        for schluessel, befehl in befehle.items():
            self.assertEqual(befehl, f'/usr/bin/python3 "{WT}/auto-feature/hooks/subagent.py" {modus[schluessel]}')

    def test_umgebung_des_kindprozesses(self):
        # Fängt: Eine geerbte Variable der laufenden Sitzung lässt `SubagentHandback` ungenutzt (Übergabe nie auswertbar),
        # verschachtelt die Sitzung oder erlaubt dem git-Aufruf des Hooks eine Rückfrage; eine fremde `NS_HOOK_ECHT`
        # würde Repos außerhalb der Probe zu „echt“ erklären.
        basis = {"PATH": "/usr/bin", "HOME": "/home/x", "ANTHROPIC_API_KEY": "k", "OLDPWD": "/davor", "PWD": "/davor",
                 "CLAUDECODE": "1", "CLAUDE_EFFORT": "high", "CLAUDE_CODE_EVAL_CONFINED": "1",
                 "CLAUDE_CODE_DISABLE_SUBAGENT_HANDBACK": "1", "NS_HOOK_ECHT": "/fremd"}
        env = live_probe.kind_umgebung(basis, "/probe/hook-probe-x1", ["/probe/hook-probe-x1/fixture", "/repo/.git"])
        for name in ("CLAUDECODE", "CLAUDE_EFFORT", "CLAUDE_CODE_EVAL_CONFINED",
                     "CLAUDE_CODE_DISABLE_SUBAGENT_HANDBACK", "OLDPWD"):
            self.assertNotIn(name, env)
        self.assertEqual(env["GIT_TERMINAL_PROMPT"], "0")
        self.assertEqual(env["NS_HOOK_ECHT"], "/probe/hook-probe-x1/fixture:/repo/.git")
        self.assertEqual(env["PWD"], "/probe/hook-probe-x1")
        self.assertEqual((env["PATH"], env["HOME"], env["ANTHROPIC_API_KEY"]), ("/usr/bin", "/home/x", "k"))
        self.assertIn("CLAUDECODE", basis)          # die Eingabe bleibt unverändert


if __name__ == "__main__":
    unittest.main()
