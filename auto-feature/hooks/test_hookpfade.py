"""Pfadtest der Hook-Befehle im Frontmatter (TF1-D9, Spec § 4.9, § 9 W13, § 10 R2-W1): Repo-Dateien und Kindprozesse
unter `/usr/bin/python3`, keine Mocks.

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'

Ein falscher Pfad, Modus, Matcher oder `onFailure` im Frontmatter sperrt jede Session eines Agent-Typs (Exit 2 des
Hooks bei `bash`/`agent`) oder lässt den Rückfall still ausfallen (`edit`, `handback`, `stop`). Kein anderer Test
sieht das: Die Hook-Tests rufen `subagent.py` bzw. `hauptsession.py` direkt auf, nie über den Befehl aus dem
Frontmatter. Für die vier Workflow-Skills (TF2, Spec § 4.1, § 4.11) kommt dazu: Ein fehlender Modus, ein fremder
Skillname im Befehl oder ein falsch gesetztes `once: true` ließe einen Wächter still ausfallen.
"""
from __future__ import annotations

import glob
import os
import re
import subprocess
import unittest

import frontmatter
from hooktest_hilfe import PYTHON

HOOKS = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HOOKS))
AGENTEN = sorted(glob.glob(os.path.join(REPO, "agents", "*.md")))
SKILLS = sorted(glob.glob(os.path.join(REPO, "*", "SKILL.md")))
BEFEHL = re.compile(r'/usr/bin/python3 "\$HOME/\.claude/skills/([A-Za-z0-9_-]+)/((?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+)\.py"'
                    r'((?: [A-Za-z0-9_-]+)*)')

# Matcher -> (Modus, onFailure); `Stop` hat keinen Matcher und kein onFailure (Spec § 4.1, § 10 R2-W1).
PRE_TOOL_USE = {
    "Bash|Monitor": ("bash", "block"),
    "Agent|Task": ("agent", "block"),
    "Edit|Write|MultiEdit|NotebookEdit": ("edit", "continue"),
    "SubagentHandback": ("handback", "continue"),
    "Read|Grep|Glob": ("lesen", "continue"),       # TF4 Spec § 4.4: Audit-Regeln der Subagenten, ohne aktive Marke wirkungslos
    "^mcp__.*__browser_(navigate|tabs|run_code_unsafe)$": ("browser", "block"),   # TF6 Spec § 4.10: verankerte Regex, vor `*`
    "*": ("werkzeug", "continue"),
}

# Skill-Hooks (Spec § 4.1): Skill -> Matcher -> Modus; die Reihenfolge von `SKILL_MATCHER` ist die Reihenfolge im Frontmatter,
# ein Skill trägt nur die Einträge seiner Modi (`SKILL_MODI`). `onFailure: continue` überall (die Entscheidung trifft der Hook
# selbst, § 4.3), `once: true` nur am Modus `once`, `timeout: 10`, nur der Modus `pr` (TF3 Spec § 4.1, Budget 25 s im Prozess)
# hat `timeout: 30`. Die `audit-*`-Modi gehören `security-audit` (TF4 Spec § 4.5, Reihenfolge wie dort); der Eintrag
# `audit-werkzeug` (`*`) trägt kein `once`.
SKILL_MATCHER = (
    ("Bash", "bash"),
    ("Bash", "pr"),
    ("EnterWorktree", "worktree"),
    ("Agent|Task", "agent"),
    ("Edit|Write|MultiEdit|NotebookEdit", "edit"),
    ("Bash|Monitor", "audit-bash"),
    ("Agent|Task", "audit-agent"),
    ("Read|Grep|Glob", "audit-lesen"),
    ("Edit|Write|MultiEdit|NotebookEdit", "audit-schreiben"),
    ("WebFetch|WebSearch", "audit-netz"),
    ("*", "audit-werkzeug"),
    ("Skill", "skill"),
    ("*", "once"),
)
SKILL_MODI = {
    "auto-feature": {"bash", "pr", "worktree", "agent", "edit", "skill", "once"},
    "pr-review-loop": {"bash", "agent", "edit", "skill", "once"},
    "fix-findings": {"bash", "agent", "skill", "once"},
    "feature-file": {"bash", "skill", "once"},
    "security-audit": {"audit-bash", "audit-agent", "audit-lesen", "audit-schreiben", "audit-netz", "audit-werkzeug", "skill",
                       "once"},
}


def skill_hooks_soll(skill):
    """Der ganze erwartete `hooks:`-Block eines Workflow-Skills, Eintrag für Eintrag ausgeschrieben."""
    eintraege = []
    for matcher, modus in SKILL_MATCHER:
        if modus not in SKILL_MODI[skill]:
            continue
        hook = {"type": "command", "timeout": 30 if modus == "pr" else 10, "onFailure": "continue",
                "command": f'/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/hauptsession.py" {skill} {modus}'}
        if modus == "once":
            hook["once"] = True
        eintraege.append({"matcher": matcher, "hooks": [hook]})
    return {"PreToolUse": eintraege}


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


class SkillHooksVollstaendigUndRichtigVerdrahtet(unittest.TestCase):
    """TF2 Spec § 4.1/§ 4.11. Fängt: ein Skill ohne Eintrag für einen Modus (der Wächter fiele still aus), ein
    Befehl mit fremdem Skillnamen (`hauptsession.py pr-review-loop …` in `fix-findings` prüfte die falsche Marke),
    `onFailure: block` (die CLI sperrte bei einem Hookfehler jedes Werkzeug, § 4.3) und `once: true` am falschen
    Eintrag (am `bash`-Eintrag schaltete es den Wächter nach dem ersten Aufruf ab). Die Fehlerform eines Eintrags
    selbst (Tippfehler im Frontmatter) lässt die CLI den Skill ganz ohne Hooks laden: `lies` wirft dann."""

    def test_ganzer_hooks_block_je_skill_wie_spec(self):
        for skill in SKILL_MODI:
            with self.subTest(skill=skill):
                ist = lies(os.path.join(REPO, skill, "SKILL.md"))
                soll = skill_hooks_soll(skill)
                self.assertEqual(ist, soll)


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

    def test_ohne_hooks_leer(self):
        self.assertEqual(frontmatter.lies_hooks("---\nname: x\n---\nhooks:\n  A:\n"), {})
        self.assertEqual(frontmatter.lies_hooks("kein Frontmatter\n"), {})

    def test_once_nur_true_und_matcher_stern_nur_gequotet(self):
        # Fängt: `once: false`/`yes`/`1` still als Wert gelesen (der Pfadtest verglich dann ein Phantom), ein
        # ungequoteter `*` (in YAML ein Alias, die CLI lädt den Skill ohne Hooks) und ein `once` ohne Wert.
        gut = self.GUT.replace("          onFailure: block\n  Stop",
                               "          onFailure: block\n          once: true\n  Stop").replace(
            'matcher: "Bash"', 'matcher: "*"')
        hook = frontmatter.lies_hooks(gut)["PreToolUse"][0]
        self.assertEqual(hook["matcher"], "*")
        self.assertIs(hook["hooks"][0]["once"], True)
        for name, wert in {"false": "false", "yes": "yes", "Zahl": "1", "Text": "'true'", "leer": ""}.items():
            with self.subTest(once=name):
                text = self.GUT.replace("          onFailure: block\n  Stop",
                                        f"          onFailure: block\n          once: {wert}\n  Stop")
                with self.assertRaises(ValueError):
                    frontmatter.lies_hooks(text)
        with self.assertRaises(ValueError):
            frontmatter.lies_hooks(self.GUT.replace('matcher: "Bash"', "matcher: *"))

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
            "Eintrag ohne hooks": "---\nhooks:\n  PreToolUse:\n    - matcher: \"Bash\"\n---\n",
            "Zeile in Spalte 0 mitten im Block": mit("  Stop:\n", "# Kommentar\n  Stop:\n"),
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
