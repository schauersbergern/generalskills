"""TF1-D10: Jeder Befehl, den Briefings und Skills einem Agenten vorschreiben, geht durch den Hook (Spec § 4.10).

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'

Der Test liest die Repo-Dateien, sammelt jeden Inline-Code und Codeblock mit einem der Wörter `git`, `cd`, `rm` oder `pr-check.py`
(Spec § 10: jedes Stück mit diesen Wörtern, nicht nur nach dem ersten Wort) und verlangt für jedes einen Eintrag in
`EINSTUFUNG`. Vorgeschriebene Befehle laufen als Kindprozess durch `subagent.py bash`, ohne Mock, und müssen Exit 0
ohne Ausgabe ergeben. So fällt ein neuer Befehl im Text auf, bevor ein Hook ihn im Lauf blockt.

Quellen (Spec § 4.10 plus `pr-review-loop` Schritt 2 und 5, ohne `agenten-briefings.md`):
- `auto-feature/SKILL.md`: von „Reviews (B und D)“ bis vor „PR (F) und Stapel“ (also bis „Härtungsdurchgang (E2)“ einschließlich),
- `pr-review-loop/SKILL.md`: Reviewer-Briefing, Ablauf Schritt 2 und Schritt 5,
- `architektur-rat/SKILL.md`: Ablauf,
- `security-audit/references/agenten-briefings.md` und `feature-file/SKILL.md` ganz (Prüfer-Briefings und Builder-Check
  laufen als `opus-xhigh` unter denselben Hooks; `agenten-briefings.md` enthält heute kein Stück mit `git`, `cd`, `rm`,
  `feature-file/SKILL.md` nur die Hauptsession-Sätze `NS-ANSAGE` (TF2), die der Test als „nicht“ einstuft; neue Stücke
  melden sich, sobald ein Befehl dort steht),
- der Rumpf aller `agents/*.md`.
"""
from __future__ import annotations

import glob
import os
import re
import shutil
import tempfile
import unittest

from hooktest_hilfe import echtes_repo, git_roh, starte, wegwerf_repo

WURZEL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

VORGESCHRIEBEN = "vorgeschrieben"
NICHT = "nicht"

# Platzhalter in den konkreten Befehlen: {WEGWERF} = Wegwerf-Repo unter einem Temp-Ordner (für `git -C /…/tmp.XXXX`),
# {SHA1}/{SHA2} = zwei Commits des echten Fixture-Repos. cwd jedes Befehls ist das echte Fixture-Repo (der Worktree
# des Agenten); dass `git -C` bzw. `mktemp` es verlässt, entscheidet der Hook.
#
# Einstufung je Stück (Schlüssel = Wortlaut des Stücks im Text, einschließlich der Backticks):
#   ("vorgeschrieben", konkreter Befehl) oder ("nicht", Grund).
EINSTUFUNG: dict = {
    # --- Nennung von Befehlen in Verboten und Hook-Beschreibungen, nie ein Auftrag zum Ausführen ---
    "`cd`": (NICHT, "Name des Befehls in der Beschreibung der Hooks NS-CD und in Verboten, kein Aufruf"),
    "`rm`": (NICHT, "Name des Befehls in der Beschreibung der Hooks NS-RM und in Verboten, kein Aufruf"),
    "`rm -r`": (NICHT, "Verbot: `rm -r` am Kettenanfang sperrt NS-RM, der Text verbietet es"),
    '`cd ""`': (NICHT, "Warnbeispiel: so gerät der Agent ungewollt ins Repo (`$d` in Folgeaufrufen), verboten"),

    # --- Rezept für Wegwerf-Repos: Agenten, Prüfer wie Implementierer, führen es aus ---
    '`d=$(mktemp -d) && cd "$d" || exit 1`': (
        VORGESCHRIEBEN, 'd=$(mktemp -d) && cd "$d" || exit 1 && git init -q && git stash'),
    "`git -C /…/tmp.XXXX …`": (VORGESCHRIEBEN, "git -C {WEGWERF} stash"),

    # --- Endstand-Kontrolle des Reviewers bzw. Berichtszeile des Reviewers (cwd = sein Worktree) ---
    "`git status`": (VORGESCHRIEBEN, "git status"),
    "`git diff`": (VORGESCHRIEBEN, "git diff"),
    "`git status --porcelain`": (VORGESCHRIEBEN, "git status --porcelain"),

    # --- Delta-Reviewer (pr-review-loop Schritt 5): die Hauptsession reicht ihm diese Aufrufe, er führt sie selbst aus ---
    "`git diff <alter-head>..<neuer-head>`": (VORGESCHRIEBEN, "git diff {SHA1}..{SHA2}"),
    "`git log <alter-head>..<neuer-head>`": (VORGESCHRIEBEN, "git log {SHA1}..{SHA2}"),
    "`git log --no-merges --first-parent <alter-head>..<neuer-head>`": (
        VORGESCHRIEBEN, "git log --no-merges --first-parent {SHA1}..{SHA2}"),
    "`git show`": (VORGESCHRIEBEN, "git show {SHA2}"),
    "`git show --remerge-diff <merge-sha>`": (VORGESCHRIEBEN, "git show --remerge-diff {SHA2}"),

    # --- Binär-Check am Ende von E2: der Text lässt offen, ob ein E2-Subagent ihn ausführt, also vorgeschrieben ---
    "`git fetch`": (VORGESCHRIEBEN, "git fetch"),
    "```\n/usr/bin/python3 ~/.claude/skills/auto-feature/scripts/pr-check.py zaehle --basis <basis>\n```": (
        VORGESCHRIEBEN, "/usr/bin/python3 ~/.claude/skills/auto-feature/scripts/pr-check.py zaehle --basis main"),

    # --- Befehle der Hauptsession bzw. des Reviewer-Threads, nie eines Subagenten mit Hooks ---
    "`git diff --stat`": (NICHT, "Hauptsession prüft den Fix-Diff gegen die Befundliste (auto-feature, Task-Reviews)"),
    "`git worktree add --detach <scratchpad>/rev-<runde>-<i> <head-sha>`": (
        NICHT, "legt nur die Hauptsession an (\"nur du legst ihn an\"); NS-GIT sperrt es für Subagenten bewusst"),
    "`git worktree remove --force`": (
        NICHT, "räumt nur die Hauptsession auf; NS-GIT sperrt es für Subagenten bewusst"),
    "`git diff <head-sha> -- <lockfile> <schema>`": (
        NICHT, "Prüfung der Hauptsession im Haupt-Checkout, bevor sie den Reviewer startet"),
    "`git diff --name-only <merge-sha>^1 <merge-sha>`": (
        NICHT, "Prüfung der Hauptsession im Delta ohne Subagent (\"Dafür prüfst du\")"),

    # --- Sätze mit Regel-ID aus TF2 (NS-ANSAGE in feature-file): Befehle der Hauptsession, kein Subagent führt sie aus ---
    "`git commit`": (NICHT, "Hauptsession, prüft `test_hauptsession_befehle.py`: Nennung in `NS-ANSAGE`"),
    "`git push`": (NICHT, "Hauptsession, prüft `test_hauptsession_befehle.py`: Nennung in `NS-ANSAGE`"),
}

WORT = re.compile(r"(?<!\w)(git|cd|rm)(?!\w)|pr-check\.py")
STUECK = re.compile(r"```.*?```|`[^`\n]+`", re.S)


def lies(pfad: str) -> str:
    with open(os.path.join(WURZEL, pfad), encoding="utf-8") as datei:
        return datei.read()


def abschnitt(text: str, von: str, bis: str) -> str:
    """Text ab der ersten Zeile `von` bis vor der folgenden `bis`; fehlt eine Marke, scheitert der Test laut."""
    anfang = text.index(von)
    ende = text.index(bis, anfang + len(von))
    return text[anfang:ende]


def quellen() -> list:
    """Liste (Name, Text) der Abschnitte, aus denen die Stücke stammen."""
    af = lies("auto-feature/SKILL.md")
    pr = lies("pr-review-loop/SKILL.md")
    ar = lies("architektur-rat/SKILL.md")
    liste = [
        ("auto-feature: Reviews (B und D) bis Härtungsdurchgang (E2)",
         abschnitt(af, "## Reviews (B und D)", "## PR (F) und Stapel")),
        ("pr-review-loop: Reviewer-Briefing", abschnitt(pr, "## Reviewer-Briefing", "## Format der Befundliste")),
        ("pr-review-loop: Ablauf Schritt 2", abschnitt(pr, "2. **Runde starten.**", "3. **Befunde selbst")),
        ("pr-review-loop: Ablauf Schritt 5", abschnitt(pr, "5. **Re-Review nur", "6. **Ende:**")),
        ("architektur-rat: Ablauf", abschnitt(ar, "## Ablauf", "## Modellwahl")),
        ("security-audit: Prüfer-Briefings", lies("security-audit/references/agenten-briefings.md")),
        ("feature-file: Builder-Check", lies("feature-file/SKILL.md")),
    ]
    for pfad in sorted(glob.glob(os.path.join(WURZEL, "agents", "*.md"))):
        name = os.path.relpath(pfad, WURZEL)
        text = lies(name)
        kopf, rumpf = text.split("\n---\n", 1)       # Frontmatter (mit den Hook-Befehlen) ist kein Briefingtext
        liste.append((name + " (Rumpf)", rumpf))
    return liste


def stuecke() -> dict:
    """Jedes Stück mit `git`, `cd` oder `rm` → Liste der Quellen, in denen es vorkommt."""
    gefunden: dict = {}
    for name, text in quellen():
        for treffer in STUECK.finditer(text):
            if WORT.search(treffer.group(0)):
                gefunden.setdefault(treffer.group(0), []).append(name)
    return gefunden


class VorgeschriebeneBefehle(unittest.TestCase):
    def setUp(self):
        self.basis = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.basis, True)
        self.echt = echtes_repo(self.basis)
        self.wegwerf = wegwerf_repo(self.basis)
        with open(os.path.join(self.echt, "b.txt"), "w", encoding="utf-8") as datei:
            datei.write("b\n")
        git_roh(self.echt, "add", "b.txt")
        git_roh(self.echt, "commit", "-q", "-m", "zwei")
        self.sha1 = git_roh(self.echt, "rev-parse", "HEAD~1").strip()
        self.sha2 = git_roh(self.echt, "rev-parse", "HEAD").strip()

    def konkret(self, befehl: str) -> str:
        return (befehl.replace("{WEGWERF}", self.wegwerf).replace("{SHA1}", self.sha1)
                .replace("{SHA2}", self.sha2))

    def test_vorgeschriebene_befehle_gehen_durch(self):
        # Fängt: ein Hook sperrt einen Schritt, den ein Briefing vorschreibt (der Agent bliebe stecken oder umginge
        # den Hook), und einen neuen Befehl im Text, der nie gegen die Hooks geprüft wurde (TF1-D10).
        gefunden = stuecke()
        self.assertTrue(gefunden, "Die Quellen liefern kein einziges Stück: Der Sammler prüft nichts.")

        fehlt = [(s, q) for s, q in gefunden.items() if s not in EINSTUFUNG]
        self.assertEqual(
            fehlt, [],
            "Diese Stücke stehen im Text, aber nicht in EINSTUFUNG. Einstufen als (\"vorgeschrieben\", konkreter "
            "Befehl) oder (\"nicht\", Grund):\n" + "\n".join(f"  {s!r}  in {q}" for s, q in fehlt))

        for stueck in gefunden:
            art, wert = EINSTUFUNG[stueck]
            self.assertIn(art, (VORGESCHRIEBEN, NICHT), stueck)
            self.assertTrue(wert.strip(), f"{stueck}: Befehl bzw. Grund fehlt")

        vorgeschrieben = [s for s in gefunden if EINSTUFUNG[s][0] == VORGESCHRIEBEN]
        self.assertTrue(vorgeschrieben, "Kein Stück ist vorgeschrieben: Der Test führte keinen Befehl aus.")
        for stueck in vorgeschrieben:
            befehl = self.konkret(EINSTUFUNG[stueck][1])
            with self.subTest(stueck=stueck):
                code, out, err = starte(
                    "bash", {"tool_input": {"command": befehl}, "cwd": self.echt},
                    env={"NS_HOOK_ECHT": self.echt}, cwd=self.echt)
                self.assertEqual((code, out, err), (0, "", ""), f"{stueck} → {befehl}")


if __name__ == "__main__":
    unittest.main()
