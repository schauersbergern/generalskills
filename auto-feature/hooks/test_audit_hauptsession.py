"""Tests der Audit-Hooks der Hauptsession außer Bash (TF4 Spec § 4.3, § 4.4): `hauptsession.py security-audit <modus>` als
Kindprozess mit Hook-JSON auf stdin, aktive Marke per `marke_setzen`, Fixture-Skill-Ordner, Arbeitskopie und Ausgabe unter
Testordnern, keine Mocks.

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'
"""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest

import marke
from hooktest_hilfe import HOOKS, marke_setzen, starte_haupt, starte_marke

SITZUNG = "11111111-2222-3333-4444-555555555555"
ANDERE = "99999999-2222-3333-4444-555555555555"
STUNDE = 3600
ABBRUCH = "Audit abgebrochen? Nur auf Anweisung des Users: Endbefehl aus Schritt 8 von `security-audit`."
MODI = ("audit-lesen", "audit-netz", "audit-agent", "audit-schreiben", "audit-werkzeug")


class AuditBasis(unittest.TestCase):
    def setUp(self):
        self.home = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.home, ignore_errors=True)
        alt = os.environ.get("HOME")
        os.environ["HOME"] = self.home
        self.addCleanup(self._home_zurueck, alt)
        self.skill = self.ordner("skills", "security-audit")
        self.datei(self.skill, "SKILL.md")
        self.datei(self.skill, "scripts", "poc.py")
        self.datei(self.skill, "references", "x.md")
        self.datei(self.skill, "scripts", "geheim.txt")
        self.kopie = self.ordner("tmp", "security-audit-01234567", "quelle")
        for name in (".env.local", ".envrc", ".env.example", "app.ts"):
            self.datei(self.kopie, name)
        self.ausgabe = self.ordner(".claude", "security-reviews", "lauf")
        self.aussen = self.datei(self.home, "aussen", "kunde.txt")
        self.transkript = os.path.join(self.home, "transkripte", "proj", "sitzung.jsonl")
        self.tool_results = os.path.join(self.home, "transkripte", "proj", SITZUNG, "tool-results")
        self.datei(self.tool_results, "a.txt")
        self.daten = {"skill_ordner": self.skill, "dynamisch": False, "ausgabe": self.ausgabe, "arbeitskopie": self.kopie}

    @staticmethod
    def _home_zurueck(alt):
        if alt is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = alt

    def ordner(self, *teile):
        pfad = os.path.join(self.home, *teile)
        os.makedirs(pfad, exist_ok=True)
        return pfad

    def datei(self, *teile):
        pfad = os.path.join(*teile) if os.path.isabs(teile[0]) else os.path.join(self.home, *teile)
        os.makedirs(os.path.dirname(pfad), exist_ok=True)
        with open(pfad, "w", encoding="utf-8") as ziel:
            ziel.write("x\n")
        return pfad

    def aktiv(self, sitzung=SITZUNG, daten=None, **optionen):
        return marke_setzen(self.home, sitzung, "security-audit", daten=self.daten if daten is None else daten, **optionen)

    def eingabe(self, tool_name, tool_input, sitzung=SITZUNG, **zusatz):
        eingabe = {"session_id": sitzung, "cwd": self.kopie, "transcript_path": self.transkript, "tool_name": tool_name,
                   "tool_input": tool_input}
        eingabe.update(zusatz)
        return eingabe

    def haupt(self, modus, tool_name, tool_input, sitzung=SITZUNG, home=None, skript=None, **zusatz):
        eingabe = self.eingabe(tool_name, tool_input, sitzung, **zusatz)
        if skript:
            return starte_haupt("security-audit", modus, eingabe, home or self.home, skript=skript)
        return starte_haupt("security-audit", modus, eingabe, home or self.home)

    def gesperrt(self, regel, ergebnis):
        code, out, err = ergebnis
        self.assertEqual(code, 2, (out, err))
        self.assertTrue(err.startswith(regel + ": "), err)
        self.assertIn(ABBRUCH, err)
        self.assertNotIn('marke.py" ende', err)

    def frei(self, ergebnis):
        self.assertEqual(ergebnis, (0, "", ""))


class LesenNetzTyp(AuditBasis):
    def test_lesen_netz_typ(self):
        """Jede Lücke ließe Kundendaten oder Secrets lesen oder einen Agenten mit Netz oder fremdem Typ starten, jede
        Fehlsperre stoppte den Audit (Read der Referenzen, `.env.example`, `tool-results/`, Grep nach `process.env`)."""
        self.aktiv()
        k = self.kopie
        faelle = [
            ("Read außerhalb", "audit-lesen", "Read", {"file_path": self.aussen}, "NS-LESEN"),
            ("Read .env.local", "audit-lesen", "Read", {"file_path": f"{k}/.env.local"}, "NS-LESEN"),
            ("Read .envrc", "audit-lesen", "Read", {"file_path": f"{k}/.envrc"}, "NS-LESEN"),
            ("Read Geschwister der Wurzel mit gleichem Präfix", "audit-lesen", "Read",
             {"file_path": k + "-x/app.ts"}, "NS-LESEN"),
            ("Read Skript des Skills", "audit-lesen", "Read", {"file_path": f"{self.skill}/scripts/geheim.txt"}, "NS-LESEN"),
            ("Read ohne file_path", "audit-lesen", "Read", {}, "NS-LESEN"),
            ("Read relativ aus der Arbeitskopie hinaus", "audit-lesen", "Read", {"file_path": "../../../aussen/kunde.txt"},
             "NS-LESEN"),
            ("Grep ohne path", "audit-lesen", "Grep", {"pattern": "x"}, "NS-LESEN"),
            ("Grep path außerhalb", "audit-lesen", "Grep", {"pattern": "x", "path": os.path.dirname(self.aussen)}, "NS-LESEN"),
            ("Grep glob .env*", "audit-lesen", "Grep", {"pattern": "x", "path": k, "glob": ".env*"}, "NS-LESEN"),
            ("Glob path ohne", "audit-lesen", "Glob", {"pattern": "**/*.ts"}, "NS-LESEN"),
            ("Glob pattern ..", "audit-lesen", "Glob", {"path": k, "pattern": "../**"}, "NS-LESEN"),
            ("Glob pattern absolut", "audit-lesen", "Glob", {"path": k, "pattern": f"{os.path.dirname(self.aussen)}/*"},
             "NS-LESEN"),
            ("Glob pattern .env*", "audit-lesen", "Glob", {"path": k, "pattern": "**/.env*"}, "NS-LESEN"),
            ("Glob pattern in Klammern", "audit-lesen", "Glob", {"path": k, "pattern": "**/{app.ts,.env.local}"}, "NS-LESEN"),
            ("WebFetch", "audit-netz", "WebFetch", {"url": "https://example.test/", "prompt": "x"}, "NS-NETZ"),
            ("WebSearch", "audit-netz", "WebSearch", {"query": "x"}, "NS-NETZ"),
            ("Agent general-purpose", "audit-agent", "Agent", {"subagent_type": "general-purpose", "prompt": "x"}, "NS-TYP"),
            ("Agent ohne subagent_type", "audit-agent", "Agent", {"prompt": "x"}, "NS-TYP"),
            ("Agent web-fetch", "audit-agent", "Agent", {"subagent_type": "web-fetch", "prompt": "x"}, "NS-TYP"),
            ("Agent Task-Name", "audit-agent", "Task", {"subagent_type": "Explore", "prompt": "x"}, "NS-TYP"),
            ("Agent opus-xhigh mit Worktree", "audit-agent", "Agent",
             {"subagent_type": "opus-xhigh", "isolation": "worktree", "prompt": "x"}, "NS-TYP"),
            ("Agent opus-xhigh remote", "audit-agent", "Agent",
             {"subagent_type": "opus-xhigh", "isolation": "remote", "prompt": "x"}, "NS-TYP"),
        ]
        for name, modus, werkzeug, eingabe, regel in faelle:
            with self.subTest(name):
                self.gesperrt(regel, self.haupt(modus, werkzeug, eingabe))

        frei = [
            ("Read .env.example", "audit-lesen", "Read", {"file_path": f"{k}/.env.example"}),
            ("Read Quelltext", "audit-lesen", "Read", {"file_path": f"{k}/app.ts"}),
            ("Read relativ zur Arbeitskopie", "audit-lesen", "Read", {"file_path": "app.ts"}),
            ("Read references vor setze", "audit-lesen", "Read", {"file_path": f"{self.skill}/references/x.md"}),
            ("Read SKILL.md", "audit-lesen", "Read", {"file_path": f"{self.skill}/SKILL.md"}),
            ("Read tool-results", "audit-lesen", "Read", {"file_path": f"{self.tool_results}/a.txt"}),
            ("Read im Ausgabeordner", "audit-lesen", "Read", {"file_path": f"{self.ausgabe}/bericht.md"}),
            ("Grep process.env", "audit-lesen", "Grep", {"pattern": r"process\.env", "path": k}),
            ("Grep glob .env.example", "audit-lesen", "Grep", {"pattern": "x", "path": k, "glob": "**/.env.example"}),
            ("Glob Quelltext", "audit-lesen", "Glob", {"path": k, "pattern": "**/*.ts"}),
            ("Agent opus-xhigh", "audit-agent", "Agent", {"subagent_type": "opus-xhigh", "prompt": "x"}),
            ("Agent opus-xhigh Task-Name", "audit-agent", "Task", {"subagent_type": "opus-xhigh", "prompt": "x"}),
        ]
        for name, modus, werkzeug, eingabe in frei:
            with self.subTest(name):
                self.frei(self.haupt(modus, werkzeug, eingabe))

    def test_lesen_ohne_arbeitskopie_und_ausgabe(self):
        """Vor `setze` sind Arbeitskopie und Ausgabe `null`: sie dürfen keine Lese-Wurzel sein (nur `references/` und
        `SKILL.md` bleiben lesbar)."""
        self.aktiv(daten={**self.daten, "ausgabe": None, "arbeitskopie": None})
        self.gesperrt("NS-LESEN", self.haupt("audit-lesen", "Read", {"file_path": f"{self.kopie}/app.ts"}))
        self.gesperrt("NS-LESEN", self.haupt("audit-lesen", "Grep", {"pattern": "x", "path": self.kopie}))
        self.frei(self.haupt("audit-lesen", "Read", {"file_path": f"{self.skill}/references/x.md"}))

    def test_lesen_folgt_symlinks(self):
        """Ein Symlink in der Arbeitskopie auf Kundendaten oder `.env` umgeht den Pfadvergleich ohne realpath."""
        os.symlink(self.aussen, os.path.join(self.kopie, "link-aussen.txt"))
        os.symlink(os.path.join(self.kopie, ".env.local"), os.path.join(self.kopie, "harmlos.txt"))
        self.aktiv()
        self.gesperrt("NS-LESEN", self.haupt("audit-lesen", "Read", {"file_path": f"{self.kopie}/link-aussen.txt"}))
        self.gesperrt("NS-LESEN", self.haupt("audit-lesen", "Read", {"file_path": f"{self.kopie}/harmlos.txt"}))


class SchreibenWerkzeug(AuditBasis):
    def test_ns_ausgabe(self):
        """Ein Write außerhalb des Ausgabeordners (oder vor `setze ausgabe`) schriebe ins geprüfte Repo oder in Home; der
        Request-Ordner `anfragen/` der Prüfer muss frei bleiben."""
        self.aktiv()
        a = self.ausgabe
        for name, modus, werkzeug, eingabe in (
                ("Write außerhalb", "audit-schreiben", "Write", {"file_path": f"{self.kopie}/app.ts", "content": "x"}),
                ("Edit außerhalb", "audit-schreiben", "Edit", {"file_path": self.aussen, "old_string": "a", "new_string": "b"}),
                ("Write in die Ausgabe-Wurzel selbst", "audit-schreiben", "Write", {"file_path": a, "content": "x"}),
                ("Write Geschwister mit gleichem Präfix", "audit-schreiben", "Write", {"file_path": a + "-x/f.json"}),
                ("Write über ..", "audit-schreiben", "Write", {"file_path": f"{a}/../x.json"}),
                ("NotebookEdit außerhalb", "audit-schreiben", "NotebookEdit", {"notebook_path": self.aussen}),
                ("Write ohne Pfad", "audit-schreiben", "Write", {"content": "x"})):
            with self.subTest(name):
                self.gesperrt("NS-AUSGABE", self.haupt(modus, werkzeug, eingabe))
        os.symlink(self.aussen, os.path.join(a, "link.json"))
        with self.subTest("Symlink in der Ausgabe nach außen"):
            self.gesperrt("NS-AUSGABE", self.haupt("audit-schreiben", "Write", {"file_path": f"{a}/link.json"}))
        for name, werkzeug, eingabe in (
                ("Request-Datei", "Write", {"file_path": f"{a}/anfragen/daten-p1-1.json", "content": "{}"}),
                ("Bericht", "Edit", {"file_path": f"{a}/bericht.md"}),
                ("NotebookEdit", "NotebookEdit", {"notebook_path": f"{a}/n.ipynb"})):
            with self.subTest(name):
                self.frei(self.haupt("audit-schreiben", werkzeug, eingabe))

    def test_ns_ausgabe_vor_setze(self):
        """Mit `ausgabe` `null` darf kein Write durch: ein Vergleich mit `None` öffnete das Schreiben überall."""
        self.aktiv(daten={**self.daten, "ausgabe": None})
        self.gesperrt("NS-AUSGABE", self.haupt("audit-schreiben", "Write", {"file_path": f"{self.kopie}/app.ts"}))
        self.gesperrt("NS-AUSGABE", self.haupt("audit-schreiben", "Write", {"file_path": f"{self.ausgabe}/x.json"}))

    def test_ns_werkzeug(self):
        """Ein Terminal- oder Session-Werkzeug oder ein fremder Skill führte Befehle oder Agenten außerhalb der Hooks aus;
        die Aufgabenliste und die Workflow-Skills müssen frei bleiben."""
        self.aktiv()
        for name, werkzeug, eingabe, regel in (
                ("run_in_terminal", "mcp__terminal__run_in_terminal", {"command": "ls"}, "NS-WERKZEUG"),
                ("start_session", "mcp__ccd_session__start_session", {"prompt": "x"}, "NS-WERKZEUG"),
                ("Skill codex:rescue", "Skill", {"skill": "codex:rescue"}, "NS-WERKZEUG"),
                ("Skill ohne Namen", "Skill", {}, "NS-WERKZEUG"),
                ("NotebookEdit", "NotebookEdit", {"notebook_path": "x"}, "NS-WERKZEUG"),
                ("MCP Präfix nur ähnlich", "mcp__ccd_turnx__x", {}, "NS-WERKZEUG"),
                ("WebFetch", "WebFetch", {"url": "https://example.test/"}, "NS-NETZ"),
                ("WebSearch", "WebSearch", {"query": "x"}, "NS-NETZ")):
            with self.subTest(name):
                self.gesperrt(regel, self.haupt("audit-werkzeug", werkzeug, eingabe))
        frei = [("TodoWrite", "TodoWrite", {}), ("update_plan", "mcp__ccd_turn__update_plan", {}),
                ("Skill pr-review-loop", "Skill", {"skill": "pr-review-loop"}),
                ("Skill security-audit", "Skill", {"skill": "security-audit"}),
                ("Bash (prüft audit-bash)", "Bash", {"command": "ls"}), ("Read", "Read", {"file_path": "x"}),
                ("Agent", "Agent", {"subagent_type": "opus-xhigh"}), ("ToolSearch", "ToolSearch", {"query": "x"})]
        for name, werkzeug, eingabe in frei:
            with self.subTest(name):
                self.frei(self.haupt("audit-werkzeug", werkzeug, eingabe))


class OhneAuditKeineWirkung(AuditBasis):
    def test_ohne_audit_keine_wirkung(self):
        """Audit-Hooks, die nach dem Audit, in einer anderen Session oder in einem Subagenten weiterwirkten, sperrten
        jede spätere Arbeit; mit aktiver Marke müssen sie sperren, sonst ist der Test wertlos."""
        lesen = {"file_path": self.aussen}

        def sperrt(sitzung=SITZUNG, **zusatz):
            self.gesperrt("NS-LESEN", self.haupt("audit-lesen", "Read", lesen, sitzung=sitzung, **zusatz))

        def frei(sitzung=SITZUNG, **zusatz):
            self.frei(self.haupt("audit-lesen", "Read", lesen, sitzung=sitzung, **zusatz))

        with self.subTest("nach marke.py ende"):
            self.aktiv()
            sperrt()
            self.assertEqual(starte_marke("ende", "security-audit", SITZUNG, home=self.home)[0], 0)
            frei()
            self.assertEqual(starte_marke("ende", "security-audit", SITZUNG, home=self.home)[0], 0)    # Wiederholung
            frei()
        with self.subTest("nach Start eines anderen Workflow-Skills"):
            self.aktiv(ANDERE)
            sperrt(ANDERE)
            self.assertEqual(starte_marke("start", "feature-file", ANDERE, home=self.home)[0], 0)
            frei(ANDERE)
        with self.subTest("Marke älter als 48 h"):
            self.aktiv("s-47h", alter_s=47 * STUNDE)
            sperrt("s-47h")
            self.aktiv("s-49h", alter_s=49 * STUNDE)
            frei("s-49h")
        with self.subTest("Marke einer anderen Session"):
            self.aktiv("s-eigen")
            sperrt("s-eigen")
            frei("s-fremd")
        with self.subTest("Subagent (agent_id)"):
            self.aktiv("s-sub")
            sperrt("s-sub")
            frei("s-sub", agent_id="a1", agent_type="opus-xhigh")
        with self.subTest("beendete Marke"):
            self.aktiv("s-ende", ende="2026-01-02T00:00:00Z")
            frei("s-ende")
        for modus, werkzeug, eingabe in (("audit-netz", "WebFetch", {"url": "https://example.test/"}),
                                        ("audit-agent", "Agent", {"subagent_type": "general-purpose"}),
                                        ("audit-schreiben", "Write", {"file_path": self.aussen}),
                                        ("audit-werkzeug", "mcp__terminal__run_in_terminal", {"command": "ls"})):
            with self.subTest(f"{modus} ohne Marke"):
                self.frei(self.haupt(modus, werkzeug, eingabe, sitzung="s-keine"))


class Fehlerverhalten(AuditBasis):
    def kaputte_kopie(self):
        """Kopie der Hook-Dateien, deren `auditregeln.py` beim Import wirft."""
        ziel = os.path.join(self.home, "hook-kopie")
        shutil.copytree(HOOKS, ziel, ignore=shutil.ignore_patterns("__pycache__", "test_*"))
        with open(os.path.join(ziel, "auditregeln.py"), "w", encoding="utf-8") as datei:
            datei.write("raise ImportError('kaputt fuer den Test')\n")
        return os.path.join(ziel, "hauptsession.py")

    def test_importfehler_blockt(self):
        """Ein Importfehler von `auditregeln` ließe mit `onFailure: continue` jeden Aufruf durch; mit aktiver Marke muss er
        mit `NS-HOOK` sperren (ohne den Endbefehl zu nennen), ohne Marke darf er nichts sperren, und der Endbefehl bleibt frei,
        sonst gäbe es keinen Ausweg."""
        skript = self.kaputte_kopie()
        eingaben = {"audit-lesen": ("Read", {"file_path": f"{self.kopie}/app.ts"}),
                    "audit-netz": ("WebFetch", {"url": "https://example.test/"}),
                    "audit-agent": ("Agent", {"subagent_type": "opus-xhigh"}),
                    "audit-schreiben": ("Write", {"file_path": f"{self.ausgabe}/x.json"}),
                    "audit-werkzeug": ("Read", {"file_path": "x"})}
        self.assertEqual(set(eingaben), set(MODI))
        self.aktiv()
        befehl = f'/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py" ende security-audit {SITZUNG}'
        for modus, (werkzeug, eingabe) in eingaben.items():
            with self.subTest(modus):
                self.gesperrt("NS-HOOK", self.haupt(modus, werkzeug, eingabe, skript=skript))
            with self.subTest(modus + " ohne Marke"):
                self.frei(self.haupt(modus, werkzeug, eingabe, sitzung="s-keine", skript=skript))
        with self.subTest("Endbefehl bleibt frei"):
            self.frei(self.haupt("audit-werkzeug", "Bash", {"command": befehl}, skript=skript))
        with self.subTest("Endbefehl nur als Bash frei"):
            self.gesperrt("NS-HOOK", self.haupt("audit-werkzeug", "mcp__terminal__run_in_terminal",
                                                {"command": befehl}, skript=skript))

    def test_schwache_marke_nennt_den_startbefehl_als_heredoc(self):
        """Eine schwache Marke (`once`, ohne Daten) hat keinen Skill-Ordner: jede Lese-Regel blockt mit `NS-MARKE`, und der
        genannte Startbefehl muss die Heredoc-Form sein, `</dev/null` führte in Exit 2 und nie zu einer brauchbaren Marke."""
        marke_setzen(self.home, SITZUNG, "security-audit", quelle="once", daten=None)
        code, out, err = self.haupt("audit-lesen", "Read", {"file_path": f"{self.kopie}/app.ts"})
        self.assertEqual(code, 2, (out, err))
        self.assertTrue(err.startswith("NS-MARKE: "), err)
        self.assertIn(marke.startbefehl("security-audit", SITZUNG), err)
        self.assertIn(f"start security-audit {SITZUNG} <<'NS_ARGUMENTE'\n", err)
        self.assertIn("\nNS_ARGUMENTE", err)
        self.assertNotIn("</dev/null", err)
        self.assertNotIn('marke.py" ende', err)
        self.gesperrt("NS-MARKE", self.haupt("audit-schreiben", "Write", {"file_path": f"{self.ausgabe}/x.json"}))

    def test_unlesbare_audit_marke_sperrt(self):
        """Eine kaputte Markendatei (`ValueError` aus `aktive_marke`) ließe den Audit mit Exit 0 ungeprüft weiterlaufen; sie
        muss in jedem Audit-Modus mit `NS-HOOK` sperren (ohne Endbefehl), der Endbefehl bleibt frei, und andere Skills behalten
        das TF2-Verhalten (fail-open mit Meldung)."""
        pfad = self.aktiv()
        with open(pfad, "w", encoding="utf-8") as datei:
            datei.write("{kaputt")
        for modus, werkzeug, eingabe in (("audit-lesen", "Read", {"file_path": f"{self.kopie}/app.ts"}),
                                         ("audit-netz", "WebFetch", {"url": "https://example.test/"}),
                                         ("audit-agent", "Agent", {"subagent_type": "opus-xhigh"}),
                                         ("audit-schreiben", "Write", {"file_path": f"{self.ausgabe}/x.json"}),
                                         ("audit-werkzeug", "Read", {"file_path": "x"})):
            with self.subTest(modus):
                self.gesperrt("NS-HOOK", self.haupt(modus, werkzeug, eingabe))
        with self.subTest("Endbefehl bleibt frei"):
            befehl = f'/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py" ende security-audit {SITZUNG}'
            self.frei(self.haupt("audit-werkzeug", "Bash", {"command": befehl}))


if __name__ == "__main__":
    unittest.main()
