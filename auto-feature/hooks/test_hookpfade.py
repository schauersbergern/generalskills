"""Pfadtest der Hook-Befehle im Frontmatter (TF1-D9, Spec § 4.9, § 9 W13, § 10 R2-W1): Repo-Dateien und Kindprozesse
unter `/usr/bin/python3`, keine Mocks.

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'

Ein falscher Pfad, Modus, Matcher oder `onFailure` im Frontmatter sperrt jede Session eines Agent-Typs (Exit 2 des
Hooks bei `bash`/`agent`) oder lässt den Rückfall still ausfallen (`edit`, `handback`, `stop`). Kein anderer Test
sieht das: Die Hook-Tests rufen `subagent.py` direkt auf, nie über den Befehl aus dem Frontmatter.
"""
from __future__ import annotations

import glob
import os
import re
import subprocess
import unittest

import frontmatter
from hooktest_hilfe import PYTHON, starte

HOOKS = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HOOKS))
AGENTEN = sorted(glob.glob(os.path.join(REPO, "agents", "*.md")))
SKILLS = sorted(glob.glob(os.path.join(REPO, "*", "SKILL.md")))
BEFEHL = re.compile(r'/usr/bin/python3 "\$HOME/\.claude/skills/([A-Za-z0-9_-]+)/((?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+)\.py"'
                    r'((?: [A-Za-z0-9_-]+)*)')
HOOK_SKRIPT = "auto-feature/hooks/subagent.py"

# Matcher -> (Modus, onFailure); `Stop` hat keinen Matcher und kein onFailure (Spec § 4.1, § 10 R2-W1).
PRE_TOOL_USE = {
    "Bash": ("bash", "block"),
    "Agent|Task": ("agent", "block"),
    "Edit|Write|MultiEdit|NotebookEdit": ("edit", "continue"),
    "SubagentHandback": ("handback", "continue"),
}
# Kleinste Eingabe je Modus, die Exit 0 liefert: `agent`, `edit`, `handback`, `stop` ohne `agent_id` (Hauptthread)
# tun nichts, `bash` braucht einen Befehl.
KLEINSTE_EINGABE = {"bash": {"tool_input": {"command": "ls"}}, "agent": {}, "edit": {}, "handback": {}, "stop": {}}

LADE_SKRIPT = (
    "import importlib.util, sys\n"
    "pfad = sys.argv[1]\n"
    "sys.path.insert(0, sys.argv[2])\n"
    "spec = importlib.util.spec_from_file_location('hook_pfadtest_modul', pfad)\n"
    "modul = importlib.util.module_from_spec(spec)\n"
    "assert modul.__name__ != '__main__'\n"
    "spec.loader.exec_module(modul)\n"
)


def lies(pfad):
    with open(pfad, encoding="utf-8") as datei:
        return frontmatter.lies_hooks(datei.read())


def befehle(hooks):
    """Alle (Ereignis, Matcher oder None, Hook-Eintrag) eines gelesenen `hooks:`-Blocks."""
    for ereignis, eintraege in hooks.items():
        for eintrag in eintraege:
            for hook in eintrag["hooks"]:
                yield ereignis, eintrag.get("matcher"), hook


def alle_befehle():
    for pfad in AGENTEN + SKILLS:
        for ereignis, matcher, hook in befehle(lies(pfad)):
            yield os.path.relpath(pfad, REPO), ereignis, matcher, hook


class HookBefehleZeigenAufLadbareSkripte(unittest.TestCase):
    def test_python_vorhanden(self):
        self.assertTrue(os.access(PYTHON, os.X_OK), f"{PYTHON} fehlt: die Hooks liefen nicht")

    def test_jeder_befehl_hat_die_form_und_ein_ladbares_skript(self):
        gesehen = 0
        for datei, _ereignis, _matcher, hook in alle_befehle():
            gesehen += 1
            with self.subTest(datei=datei, befehl=hook["command"]):
                treffer = BEFEHL.fullmatch(hook["command"])
                self.assertIsNotNone(treffer, "Form /usr/bin/python3 \"$HOME/.claude/skills/<skill>/<pfad>.py\" [args]")
                self.assertNotIn("..", treffer.group(2).split("/"))
                skript = os.path.join(REPO, treffer.group(1), treffer.group(2) + ".py")
                self.assertTrue(os.path.isfile(skript), f"{skript} fehlt")
                lauf = subprocess.run([PYTHON, "-I", "-c", LADE_SKRIPT, skript, os.path.dirname(skript)],
                                      capture_output=True, text=True, timeout=30)
                self.assertEqual(lauf.returncode, 0, lauf.stderr)
        self.assertGreater(gesehen, 0, "kein Hook-Befehl im Repo: der Test prüfte nichts")

    def test_matcher_nur_erlaubte_zeichen(self):
        for datei, _ereignis, matcher, hook in alle_befehle():
            if matcher is not None:
                with self.subTest(datei=datei, matcher=matcher):
                    self.assertRegex(matcher, r"\A[A-Za-z0-9_|]+\Z")

    def test_agent_typen_tragen_denselben_block_mit_matcher_modus_und_onfailure(self):
        self.assertEqual([os.path.basename(p) for p in AGENTEN],
                         ["opus-high.md", "opus-xhigh.md", "sonnet-high.md", "sonnet-xhigh.md"])
        bloecke = {os.path.basename(pfad): lies(pfad) for pfad in AGENTEN}
        erster = next(iter(bloecke.values()))
        for name, block in bloecke.items():
            self.assertEqual(block, erster, f"{name} weicht von den anderen Agent-Typen ab")
        self.assertEqual(sorted(erster), ["PreToolUse", "Stop"])
        pre = erster["PreToolUse"]
        self.assertEqual([e["matcher"] for e in pre], list(PRE_TOOL_USE))
        for eintrag in pre:
            matcher = eintrag["matcher"]
            modus, ausfall = PRE_TOOL_USE[matcher]
            with self.subTest(matcher=matcher):
                self.assertEqual(len(eintrag["hooks"]), 1)
                self.assertEqual(eintrag["hooks"][0], {
                    "type": "command", "timeout": 10, "onFailure": ausfall,
                    "command": f'/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/subagent.py" {modus}'})
        self.assertEqual(erster["Stop"], [{"hooks": [{
            "type": "command", "timeout": 10,
            "command": '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/subagent.py" stop'}]}])

    def test_jeder_modus_der_agent_typen_liefert_exit_0(self):
        modi = set()
        for pfad in AGENTEN:
            for _ereignis, _matcher, hook in befehle(lies(pfad)):
                treffer = BEFEHL.fullmatch(hook["command"])
                self.assertIsNotNone(treffer, hook["command"])
                self.assertEqual(f"{treffer.group(1)}/{treffer.group(2)}.py", HOOK_SKRIPT)
                modi.add(treffer.group(3).strip())
        self.assertEqual(modi, set(KLEINSTE_EINGABE))
        for modus in sorted(modi):
            with self.subTest(modus=modus):
                code, _out, err = starte(modus, KLEINSTE_EINGABE[modus])
                self.assertEqual((code, err), (0, ""))


class FrontmatterLeser(unittest.TestCase):
    """Der Leser ist die Grundlage des Pfadtests und der Live-Probe: Läse er eine kaputte Form still als leer oder
    falsch, prüfte der Pfadtest ein Phantom (ein Frontmatter ohne Hooks bestünde „mindestens ein Befehl“ nicht,
    ein halb gelesener Block aber käme durch)."""

    GUT = (
        "---\nname: x\ndescription: >\n  Text\n  hooks: kein Block\nhooks:\n  PreToolUse:\n    - matcher: \"Bash\"\n"
        "      hooks:\n        - type: command\n          command: 'a \"b\" c'\n          timeout: 10\n"
        "          onFailure: block\n  Stop:\n    - hooks:\n        - type: command\n          command: 'd'\nmodel: opus\n"
        "---\nText\n"
    )

    def test_gueltige_struktur(self):
        self.assertEqual(frontmatter.lies_hooks(self.GUT), {
            "PreToolUse": [{"matcher": "Bash", "hooks": [
                {"type": "command", "command": 'a "b" c', "timeout": 10, "onFailure": "block"}]}],
            "Stop": [{"hooks": [{"type": "command", "command": "d"}]}],
        })

    def test_ohne_hooks_leer(self):
        self.assertEqual(frontmatter.lies_hooks("---\nname: x\n---\nhooks:\n  A:\n"), {})
        self.assertEqual(frontmatter.lies_hooks("kein Frontmatter\n"), {})

    def test_jede_andere_form_ist_ein_fehler(self):
        def mit(ersatz_von, ersatz_nach):
            return self.GUT.replace(ersatz_von, ersatz_nach, 1)

        faelle = {
            "Frontmatter nicht geschlossen": "---\nname: x\nhooks:\n  Stop:\n    - hooks:\n",
            "hooks inline": mit("hooks:\n  PreToolUse", "hooks: {}\n  PreToolUse"),
            "hooks leer": "---\nhooks:\nname: x\n---\n",
            "hooks doppelt": mit("model: opus", "hooks:\n  Stop:\n    - hooks:\n        - type: command\n"
                                                "          command: 'x'"),
            "Tabulator": mit("      hooks:\n        - type", "\thooks:\n        - type"),
            "Kommentar": mit("          timeout: 10", "          # timeout\n          timeout: 10"),
            "Eintrag ohne hooks": mit("      hooks:\n        - type: command\n          command: 'a \"b\" c'",
                                      "      matcher: \"Edit\"\n"),
            "unbekannter Schlüssel": mit("timeout: 10", "timeouts: 10"),
            "doppelter Schlüssel": mit("timeout: 10", "timeout: 10\n          timeout: 11"),
            "Typ nicht command": mit("type: command", "type: prompt"),
            "timeout kein Integer": mit("timeout: 10", "timeout: zehn"),
            "onFailure unbekannt": mit("onFailure: block", "onFailure: ignore"),
            "command leer": mit("command: 'a \"b\" c'", "command: ''"),
            "command nicht in Anführungszeichen mit Doppelpunkt": mit("command: 'a \"b\" c'", "command: a: b"),
            "Text hinter Anführungszeichen": mit("command: 'a \"b\" c'", "command: 'a' x"),
            "Flow-Liste": mit("      hooks:\n        - type: command\n          command: 'a \"b\" c'\n"
                              "          timeout: 10\n          onFailure: block\n", "      hooks: []\n"),
            "Boolean als Wert": mit("onFailure: block", "onFailure: true"),
            "Listeneintrag ohne Schlüssel": mit("- matcher: \"Bash\"", "- Bash"),
            "Einrückung nicht tiefer": mit("  PreToolUse:\n    - matcher", "  PreToolUse:\n  - matcher"),
        }
        for name, text in faelle.items():
            with self.subTest(fall=name):
                with self.assertRaises(ValueError):
                    frontmatter.lies_hooks(text)


if __name__ == "__main__":
    unittest.main()
