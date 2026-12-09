"""Tests der Audit-Hooks der Hauptsession außer Bash (TF4 Spec § 4.3, § 4.4): `hauptsession.py security-audit <modus>` als
Kindprozess mit Hook-JSON auf stdin, aktive Marke per `marke_setzen`, Fixture-Skill-Ordner, Arbeitskopie und Ausgabe unter
Testordnern, keine Mocks.

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'
"""
from __future__ import annotations

import os
import shutil
import tempfile
import time
import unittest

import marke
import shellzerlegung
from hooktest_hilfe import HOOKS, MARKE, marke_setzen, starte_haupt, starte_marke

SITZUNG = "11111111-2222-3333-4444-555555555555"
ANDERE = "99999999-2222-3333-4444-555555555555"
STUNDE = 3600
ABBRUCH = "Audit abgebrochen? Nur auf Anweisung des Users: Endbefehl aus Schritt 8 von `security-audit`."
MODI = ("audit-bash", "audit-lesen", "audit-netz", "audit-agent", "audit-schreiben", "audit-werkzeug")
SKRIPTE = ("bericht", "kundenbericht", "lieferkette", "ki", "poc", "replay", "pentest")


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

    def test_meldung_ns_werkzeug_nennt_kein_werkzeug_das_audit_bash_immer_sperrt(self):
        """`Monitor` passiert `audit-werkzeug`, `audit-bash` sperrt es aber immer mit NS-SKRIPT: Die Liste der erlaubten Werkzeuge
        in der NS-WERKZEUG-Meldung führte das Modell zu einem Aufruf, der wieder blockt."""
        self.aktiv()
        erg = self.haupt("audit-werkzeug", "mcp__terminal__run_in_terminal", {"command": "ls"})
        self.gesperrt("NS-WERKZEUG", erg)
        self.assertNotIn("Monitor", erg[2])
        self.assertIn("Bash", erg[2])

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
        eingaben = {"audit-bash": ("Bash", {"command": "ls"}),
                    "audit-lesen": ("Read", {"file_path": f"{self.kopie}/app.ts"}),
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
        for modus in ("audit-werkzeug", "audit-bash"):
            with self.subTest(f"Endbefehl bleibt frei ({modus})"):
                self.frei(self.haupt(modus, "Bash", {"command": befehl}, skript=skript))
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
        self.gesperrt("NS-MARKE", self.haupt("audit-bash", "Bash", {"command": "ls"}))

    def test_unlesbare_audit_marke_sperrt(self):
        """Eine kaputte Markendatei (`ValueError` aus `aktive_marke`) ließe den Audit mit Exit 0 ungeprüft weiterlaufen; sie
        muss in jedem Audit-Modus mit `NS-HOOK` sperren (ohne Endbefehl), der Endbefehl bleibt frei."""
        pfad = self.aktiv()
        with open(pfad, "w", encoding="utf-8") as datei:
            datei.write("{kaputt")
        for modus, werkzeug, eingabe in (("audit-bash", "Bash", {"command": "ls"}),
                                         ("audit-lesen", "Read", {"file_path": f"{self.kopie}/app.ts"}),
                                         ("audit-netz", "WebFetch", {"url": "https://example.test/"}),
                                         ("audit-agent", "Agent", {"subagent_type": "opus-xhigh"}),
                                         ("audit-schreiben", "Write", {"file_path": f"{self.ausgabe}/x.json"}),
                                         ("audit-werkzeug", "Read", {"file_path": "x"})):
            with self.subTest(modus):
                self.gesperrt("NS-HOOK", self.haupt(modus, werkzeug, eingabe))
        befehl = f'/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py" ende security-audit {SITZUNG}'
        for modus in ("audit-werkzeug", "audit-bash"):
            with self.subTest(f"Endbefehl bleibt frei ({modus})"):
                self.frei(self.haupt(modus, "Bash", {"command": befehl}))


class AuditBash(AuditBasis):
    """`audit-bash` (Spec § 4.3): Bash der Hauptsession nur für die Skripte des Skills, `agent-stats.py add` und `ls`."""

    def setUp(self):
        super().setUp()
        self.skill = self.ordner("skills", "kopie-des-skills")      # bewusst nicht `security-audit` (Plan-R1-K6)
        self.datei(self.skill, "SKILL.md")
        for name in SKRIPTE:
            self.datei(self.skill, "scripts", name + ".py")
        self.datei(self.skill, "references", "x.md")
        self.daten = {**self.daten, "skill_ordner": self.skill}
        self.zustand = os.path.dirname(self.kopie)
        self.datei(self.zustand, "lieferkette", "geschwaerzt")
        self.repo = os.path.dirname(self.aussen)                    # das geprüfte Repo
        self.stat = "~/.claude/skills/auto-feature/scripts/agent-stats.py"
        self.aktiv()
        self.aktiv("s-dyn", daten={**self.daten, "dynamisch": True})

    def bash(self, befehl, sitzung=SITZUNG, **zusatz):
        return self.haupt("audit-bash", "Bash", {"command": befehl}, sitzung=sitzung, **zusatz)

    def skript(self, regel, ergebnis, teil=None):
        self.gesperrt(regel, ergebnis)
        if teil:
            self.assertIn(teil, ergebnis[2])

    def test_positivliste(self):
        """Jede Lücke ließe Kundencode auf dem Host laufen, Netz zu oder schriebe außerhalb des Ausgabeordners."""
        s, a, st = self.skill, self.ausgabe, self.stat
        for name, befehl in (
                ("fremdes Programm", "cat x"),
                ("./python3", f"./bin/python3 -I {s}/scripts/poc.py neu"),
                ("env-Präfix", f"env python3 -I {s}/scripts/bericht.py rendern {a}/a.json"),
                ("timeout-Präfix", f"timeout 5 python3 -I {s}/scripts/bericht.py rendern {a}/a.json"),
                ("Zuweisung vor dem Kommando", f"PYTHONPATH={a} python3 {st} add {a}/s.md --rolle x --typ y --tokens 1"),
                ("Skriptpfad mit ..", f"python3 -I {s}/scripts/../x.py"),
                ("Skript außerhalb von scripts/", f"python3 -I {s}/SKILL.md"),
                ("ohne -I", f"python3 {s}/scripts/poc.py neu"),
                ("andere Option statt -I", f"python3 -S {s}/scripts/poc.py neu"),
                ("Umleitung ins Repo", f"python3 -I {s}/scripts/bericht.py rendern x > {self.repo}/a.ts"),
                ("Umleitung ohne Kommando", f"> {self.repo}/a.ts"),
                ("Umleitungsziel unbestimmt", f"ls {a} > $UNSET"),
                # Ein quotiertes Operatorzeichen ist ein Wort: Es darf das folgende `>` nicht als Ziel verschlucken.
                ("quotiertes < vor der Umleitung ins Repo", f"python3 -I {s}/scripts/bericht.py rendern '<' > {self.repo}/a.ts"),
                ("quotiertes > vor der Umleitung ins Repo", f'python3 -I {s}/scripts/bericht.py rendern ">" > {self.repo}/a.ts'),
                ("Lese-Schreib-Umleitung hinter bericht.py", f"python3 -I {s}/scripts/bericht.py rendern x <> {self.repo}/a.ts"),
                ("agent-stats summarize", f"python3 {st} summarize {a}/s.md"),
                ("agent-stats add außerhalb", f"python3 {st} add /etc/x --rolle x --typ y --tokens 1"),
                ("agent-stats ohne Unterbefehl", f"python3 {st}"),
                ("ls ohne Pfad", "ls"),
                ("ls mit Pfad", f"{a}/ls {a}"),
                ("ls hinter env", f"env ls {a}"),
                ("ls im Repo", f"ls {self.repo}"),
                ("ls mit Klammern", f"ls {a}/{{a,b}}"),
                ("ls mit Stern", f"ls {a}/*"),
                ("ls mit ..", f"ls {a}/../x"),
                ("ls mit .. innerhalb der Wurzel", f"ls {a}/sub/../a.json"),
                ("ls mit Fragezeichen", f"ls {a}/.?"),
                ("ls mit eckiger Klammer", f"ls {a}/[.][.]"),
                ("ls nur der Zustandsordner", f"ls {self.zustand}"),
                ("ls mit Variable", "ls $X"),
                ("ls mit Zuweisung", f"LC_ALL=C ls {a}"),
                ("replay ohne dynamisch", f"python3 -I {s}/scripts/replay.py starten --lauf 0123abcd"),
                ("pentest ohne dynamisch", f"python3 -I {s}/scripts/pentest.py starten --lauf 0123abcd"),
                ("kontext --dynamisch ohne dynamisch", f"python3 -I {s}/scripts/bericht.py kontext --dynamisch"),
                ("nicht zerlegbar", f"ls '{a}")):
            with self.subTest(name):
                self.skript("NS-SKRIPT", self.bash(befehl))
        with self.subTest("Monitor mit beliebigem Befehl"):
            self.skript("NS-SKRIPT", self.haupt("audit-bash", "Monitor", {"command": f"ls {a}"}))
        with self.subTest("Bash ohne command"):
            self.skript("NS-SKRIPT", self.haupt("audit-bash", "Bash", {}))
        for name, befehl in (("npm", "npm --version"), ("npx", "npx x"), ("sudo node", "sudo node a.js"),
                             ("node im Pfad", "/usr/local/bin/node a.js"), ("npm in bash -c", "bash -c 'npm i'"),
                             ("npm neben erlaubtem Befehl", f"ls {a} && npm i")):
            with self.subTest("NS-HOST " + name):
                self.skript("NS-HOST", self.bash(befehl))
        for name, befehl in (
                ("curl mit URL", "curl -I http://example.invalid"),
                ("curl ohne URL", "curl --version"),
                ("URL in ls", "ls https://x.example"),
                ("poc.py mit fremdem Host", f"python3 -I {s}/scripts/poc.py anfrage --url http://evil.example/"),
                ("Modell-API als Argument", f"python3 -I {s}/scripts/bericht.py kontext api.openai.com"),
                ("Modell-API anthropic", f"python3 -I {s}/scripts/bericht.py kontext api.anthropic.com")):
            with self.subTest("NS-NETZ " + name):
                self.skript("NS-NETZ", self.bash(befehl))

    def test_zuweisung_als_eigener_teilbefehl(self):
        """`HOME=<ausgabe>; python3 <agent-stats> add …` setzt die immer exportierte Variable `HOME`: Python lädt dann
        `usercustomize.py` aus der (beschreibbaren) Ausgabe und führt eigenen Code aus; `env_zuw` des Befehls ist leer."""
        a, st = self.ausgabe, self.stat
        for name, befehl in (("HOME", f"HOME={a}; python3 {st} add {a}/s.md --rolle x --typ y --tokens 1"),
                             ("in Unterschale", f"(HOME={a}); python3 {st} add {a}/s.md --rolle x --typ y --tokens 1"),
                             ("PYTHONPATH", f"PYTHONPATH={a}\nls {a}")):
            with self.subTest(name):
                self.skript("NS-SKRIPT", self.bash(befehl), "Zuweisung")

    def test_zuweisung_in_expansion(self):
        """`$((PATH=0))`, `${PATH::=/tmp}` & Co. setzen `PATH`/`HOME` mitten in einem Argument: Die Shell löst danach `python3` über
        `./0/python3` im Repo auf (Kundencode auf dem Host). `reine_zuweisungen` kennt nur `NAME=wert`; kein vorgeschriebener Befehl
        braucht Arithmetik oder `${…=…}`, also sperrt jedes `$((`, `$[` und jedes `${` mit einem `=` dahinter im GANZEN Befehlstext (kein
        Quote-Automat: ein `'`, das die Shell nicht als Quote liest, blendete sonst den Rest aus)."""
        s, a, st = self.skill, self.ausgabe, self.stat
        bericht = f"python3 -I {s}/scripts/bericht.py rendern {a}/a.json"
        for name, befehl in (("$((PATH=0))", f"{bericht} $((PATH=0))"), ("${PATH::=/tmp}", f"{bericht} ${{PATH::=/tmp}}"),
                             ("${PATH:=/tmp}", f"{bericht} ${{PATH:=/tmp}}"), ("${PATH=/tmp}", f"{bericht} ${{PATH=/tmp}}"),
                             ("$((PATH+=1))", f"{bericht} $((PATH+=1))"), ("$((X++))", f"{bericht} $((X++))"),
                             ("$[PATH=0]", f"{bericht} $[PATH=0]"), ("${a[PATH=0]}", f"{bericht} ${{a[PATH=0]}}"),
                             ("in Anführungszeichen", f'{bericht} "$((PATH=0))"'),
                             ("in einfachen Anführungszeichen", f"{bericht} '$((PATH=0))'"),
                             ("vor dem Skript", f"$((HOME=5)); python3 {st} add {a}/s.md --rolle x --typ y --tokens 1"),
                             ("späteres Argument von agent-stats", f"python3 {st} add {a}/s.md --rolle x --typ y --tokens $((HOME=5))"),
                             ("kundenbericht", f"python3 -I {s}/scripts/kundenbericht.py erstellen {a}/a.json $((PATH=0))"),
                             # Ein `'`, das die Shell nicht als Quote liest, darf den Rest nicht ausblenden: kein Quote-Automat.
                             ("Apostroph in doppelten Anführungszeichen", f"""{bericht} --repo "a'b $((PATH=0))\""""),
                             ("Apostroph in doppelten, danach Arithmetik", f"""{bericht} "it's" $((PATH=0))"""),
                             ("$'…' mit maskiertem Apostroph", f"{bericht} $'a\\'b' $((PATH=0))"),
                             ("$\"…\" mit Apostroph", f"""{bericht} $"a'b" $((PATH=0))"""),
                             ("Apostroph im Kommentar der ersten Zeile", f"{bericht} # it's\n{bericht} $((PATH=0))"),
                             ("Apostroph im Heredoc-Body", f"{bericht} <<'E'\nit's\nE\n{bericht} $((PATH=0))"),
                             ("verschachteltes } in ${a[…]}", f"{bericht} ${{a[${{b}}PATH=0]}}"),
                             ("} in Anführungszeichen vor dem =", f"""{bericht} ${{a["}}"PATH=0]}}"""),
                             ("Zuweisung nach unquotiertem Wert", f"{bericht} ${{a:-x}} ${{PATH:=0}}")):
            with self.subTest(name):
                self.skript("NS-SKRIPT", self.bash(befehl), "Expansion")
        with self.subTest("Zeichen ohne Zuweisung bleiben frei"):
            self.frei(self.bash(f"python3 -I {s}/scripts/bericht.py rendern '{a}/$a (1) [2] {{3}}.json'"))

    def test_zeilenfortsetzung_wird_gesperrt(self):
        """Die Shell entfernt `\\` + Zeilenumbruch vor der Expansion: `$\\<NL>[PATH=0]` enthält weder `$[` noch `$((` noch `${…=`
        im Rohtext und setzt trotzdem `PATH`/`HOME` (danach startet `python3` aus dem Repo). Kein vorgeschriebener Befehl braucht
        eine Zeilenfortsetzung (Skilltext und `test_audit_befehle`), also sperrt `audit-bash` sie ganz, unabhängig von Quotes und
        ohne weitere Mustererkennung, wie es `einfacher_skriptaufruf` und der Subagent schon tun."""
        s, a, st = self.skill, self.ausgabe, self.stat
        bericht = f"python3 -I {s}/scripts/bericht.py rendern {a}/a.json"
        for name, befehl in (("$\\<NL>((PATH=0))", f"{bericht} $\\\n((PATH=0))"),
                             ("$\\<NL>((PATH=0)) in Anführungszeichen", f'{bericht} "$\\\n((PATH=0))"'),
                             ("$\\<NL>[PATH=0]", f"{bericht} $\\\n[PATH=0]"),
                             ("$\\<NL>{PATH:=0}", f"{bericht} $\\\n{{PATH:=0}}"),
                             ("${\\<NL>PATH:=0}", f"{bericht} ${{\\\nPATH:=0}}"),
                             ("kundenbericht", f"python3 -I {s}/scripts/kundenbericht.py erstellen {a}/a.json $\\\n[PATH=0]"),
                             ("agent-stats add", f"python3 {st} add {a}/s.md --rolle x --typ y --tokens $\\\n[HOME=5]"),
                             ("in einfachen Anführungszeichen", f"{bericht} 'a\\\nb'"),
                             ("Fortsetzung zwischen Wörtern", f"{bericht} \\\n--x y")):
            with self.subTest(name):
                self.skript("NS-SKRIPT", self.bash(befehl), "Zeilenfortsetzung")
        with self.subTest("Backslash ohne Zeilenumbruch und Umbruch ohne Backslash bleiben Sache der übrigen Regeln"):
            self.frei(self.bash(f"python3 -I {s}/scripts/bericht.py rendern '{a}/a\\b.json'"))
            self.frei(self.bash(f"python3 -I {s}/scripts/bericht.py rendern {a}/a.json\nls {a}"))

    def test_umlaute_im_repo_pfad_in_einfachen_anfuehrungszeichen(self):
        """Der Repo-Pfad kommt aus `kontext`, das Modell wählt ihn nicht, und `pentest.py`/`replay.py` verlangen ein absolutes
        `--repo`: Ein Ordner `Kunden/Müller` sperrte sonst jeden vorgeschriebenen Aufruf mit NS-SKRIPT, und ohne Arbeitskopie gibt
        es keinen Audit. Nicht-ASCII-Buchstaben (auch zerlegt: `u` + Trema) sind in `'…'` Text; Steuer- und Formatzeichen
        (Zeilenumbruch, Null-Breite, Bidi, geschütztes Leerzeichen) und Zeichen, die Unicode zu ASCII faltet (Vollbreite), bleiben
        gesperrt, ebenso Nicht-ASCII außerhalb von `'…'`."""
        s, k = self.skill, self.kopie
        for pfad_name, pfad in (("Umlaut", "/Users/x/Kunden/Müller"), ("zerlegter Umlaut", "/Users/x/Kunden/Mu\u0308ller"),
                                ("Eszett und Akzent", "/Users/x/Café Straße"), ("CJK", "/Users/x/客户/项目")):
            for skript, unterbefehl in (("poc", "vorbereiten --lauf 0123abcd --repo {p} --sha abc"),
                                        ("lieferkette", "secrets --lauf 0123abcd --repo {p} --quelle " + k + " --sha abc"),
                                        ("replay", "starten --lauf 0123abcd --repo {p}"),
                                        ("pentest", "starten --lauf 0123abcd --repo {p}")):
                with self.subTest(f"{skript} mit {pfad_name}"):
                    befehl = f"python3 -I {s}/scripts/{skript}.py " + unterbefehl.format(p=f"'{pfad}'")
                    self.frei(self.bash(befehl, sitzung="s-dyn"))
        basis = f"python3 -I {s}/scripts/poc.py vorbereiten --lauf 0123abcd --sha abc --repo "
        for name, wert in (("außerhalb der Anführungszeichen", "/Users/x/Müller"),
                           ("in doppelten Anführungszeichen", '"/Users/x/Müller"'),
                           ("Vollbreite in einfachen", "'/Users/x/\uff41pp'"), ("Null-Breite", "'/Users/x/a\u200bb'"),
                           ("Bidi-Umschaltung", "'/Users/x/\u202eabc'"), ("geschütztes Leerzeichen", "'/Users/x/a\u00a0b'"),
                           ("Zeilenumbruch", "'/Users/x/a\nls'"), ("Zeilentrenner", "'/Users/x/a\u2028b'"),
                           ("Steuerzeichen", "'/Users/x/a\x07b'")):
            with self.subTest(name):
                self.skript("NS-SKRIPT", self.bash(basis + wert))

    def test_abkuerzung_von_dynamisch(self):
        """argparse nimmt `--dyn` als `--dynamisch`: die Sperre darf nicht nur den vollen Schalter erkennen."""
        for kurz in ("--dyn", "--d"):
            with self.subTest(kurz):
                self.skript("NS-SKRIPT", self.bash(f"python3 -I {self.skill}/scripts/bericht.py kontext {kurz}"), "dynamisch")
        self.frei(self.bash(f"python3 -I {self.skill}/scripts/bericht.py kontext --dyn", sitzung="s-dyn"))

    def test_einzelbefehl_regel(self):
        """Ein Befehl, der `poc.py` & Co. mit `&&`, `|`, `;`, `2>&1`, `$(…)` oder Nicht-ASCII verknüpft, ließe den zweiten Teil
        am Skript vorbei laufen; nur diese fünf Skripte sind Einzelbefehle, `bericht.py … && ls` bleibt frei."""
        s, a = self.skill, self.ausgabe
        for skript in ("poc", "lieferkette", "ki", "replay", "pentest"):
            basis = f"python3 -I {s}/scripts/{skript}.py neu --lauf 0123abcd"
            for name, befehl in (("&&", f"{basis} && ls {a}"), ("|", f"{basis} | ls {a}"), (";", f"{basis}; ls {a}"),
                                 ("2>&1", f"{basis} 2>&1"), ("$(…)", f"{basis} $(ls {a})"),
                                 ("Umlaut", f"{basis} --name Fläche")):
                with self.subTest(f"{skript} {name}"):
                    self.skript("NS-SKRIPT", self.bash(befehl, sitzung="s-dyn"), "einzelner einfacher Befehl")
        with self.subTest("Umleitung nach /dev/null"):
            self.skript("NS-SKRIPT", self.bash(f"python3 -I {s}/scripts/poc.py neu > /dev/null"), "einzelner einfacher Befehl")
        for skript in ("bericht", "kundenbericht"):
            with self.subTest(f"{skript} mit && ls frei"):
                self.frei(self.bash(f"python3 -I {s}/scripts/{skript}.py rendern {a}/a.json && ls {a}"))

    def test_audit_bash_frei(self):
        """Eine Fehlsperre dieser vorgeschriebenen Befehle stoppte den Audit oder schlösse den User aus."""
        s, a, k = self.skill, self.ausgabe, self.kopie
        stat_home = os.path.join(self.home, ".claude", "skills", "auto-feature", "scripts", "agent-stats.py")
        stat_neben = os.path.join(HOOKS, "..", "scripts", "agent-stats.py")
        sid = SITZUNG
        marke_home = '"$HOME/.claude/skills/auto-feature/hooks/marke.py"'
        zeilen = f"{s}\n--teilpfad src dynamisch"
        symlink = os.path.join(self.home, "skills", "symlink-zum-skill")      # im Betrieb ist der Skill-Ordner ein Symlink
        os.symlink(s, symlink)
        for name, befehl in (
                ("poc ausfuehren mit Pipe in sh -c", f"python3 -I {s}/scripts/poc.py ausfuehren --lauf 0123abcd --rolle p1 -- sh -c 'a | b'"),
                ("poc starten mit llm-URL", f"python3 -I {s}/scripts/poc.py starten --lauf 0123abcd --env 'X=http://llm:4010/v1'"),
                ("poc anfrage an app", f"python3 -I {s}/scripts/poc.py anfrage --url http://app:3000/x"),
                ("lieferkette", f"python3 -I {s}/scripts/lieferkette.py secrets --lauf 0123abcd --repo {self.repo} --quelle {k} --sha abc"),
                ("agent-stats add mit Umlaut", f'python3 {self.stat} add {a}/s.md --rolle "Audit-Review Fläche" --kopf "Repo: x"'),
                ("agent-stats ausgeschrieben", f"python3 {stat_home} add {a}/s.md --rolle x --typ y --tokens 1"),
                ("agent-stats neben dem Hook", f"python3 {stat_neben} add {a}/s.md --rolle x --typ y --tokens 1"),
                ("agent-stats in ~/.claude/agent-stats", f"python3 {self.stat} add ~/.claude/agent-stats/x.md --rolle x --typ y --tokens 1"),
                ("poc über den Symlink des Skill-Ordners", f"python3 -I {symlink}/scripts/poc.py neu"),
                ("ls Gegenprobe", f"ls {self.zustand}/lieferkette/geschwaerzt"),
                ("ls lieferkette", f"ls {self.zustand}/lieferkette"),
                ("ls Ausgabe", f"ls -la {a}"),
                ("ls Arbeitskopie und references", f"ls {k} {s}/references"),
                ("kontext ohne Schalter", f"python3 -I {s}/scripts/bericht.py kontext --teilpfad src"),
                ("Start (HOME-Form)", f"/usr/bin/python3 {marke_home} start security-audit {sid} <<'NS_ARGUMENTE'\n{zeilen}\nNS_ARGUMENTE"),
                ("Start (ausgeschrieben)", f"/usr/bin/python3 \"{MARKE}\" start security-audit {sid} <<'NS_ARGUMENTE'\n{zeilen}\nNS_ARGUMENTE"),
                ("setze ausgabe (HOME-Form)", f"/usr/bin/python3 {marke_home} setze security-audit {sid} ausgabe '{a}'"),
                ("setze arbeitskopie (ausgeschrieben)", f"/usr/bin/python3 \"{MARKE}\" setze security-audit {sid} arbeitskopie '{k}'"),
                ("ende (HOME-Form)", f"/usr/bin/python3 {marke_home} ende security-audit {sid}"),
                ("ende (ausgeschrieben)", f"/usr/bin/python3 \"{MARKE}\" ende security-audit {sid}"),
                ("Start eines anderen Skills", f"/usr/bin/python3 {marke_home} start pr-review-loop {sid} </dev/null")):
            with self.subTest(name):
                self.frei(self.bash(befehl))
        for name, befehl in (("replay warten", f"python3 -I {s}/scripts/replay.py warten --lauf 0123abcd"),
                             ("pentest starten", f"python3 -I {s}/scripts/pentest.py starten --lauf 0123abcd"),
                             ("kontext --dynamisch", f"python3 -I {s}/scripts/bericht.py kontext --dynamisch")):
            with self.subTest(name + " mit dynamisch"):
                self.frei(self.bash(befehl, sitzung="s-dyn"))

    def test_angehaengtes_wird_geprueft(self):
        """Ein Befehl hinter oder in einer freien Form (Heredoc-Begrenzer als Datenzeile, `&&`, zweiter Wert) umginge
        `audit-bash` vollständig; nur die exakten Formen sind frei."""
        s, a, sid = self.skill, self.ausgabe, SITZUNG
        kopf = '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py"'
        start = f"{kopf} start security-audit {sid} <<'NS_ARGUMENTE'"
        for name, befehl, regel in (
                ("Begrenzer als erste Datenzeile", f"{start}\nNS_ARGUMENTE\nnpm install\nNS_ARGUMENTE", "NS-HOST"),
                ("Begrenzer als zweite Datenzeile", f"{start}\n{s}\nNS_ARGUMENTE\nNS_ARGUMENTE", "NS-SKRIPT"),
                ("Befehl hinter dem Heredoc-Kopf", f"{start} && npm install\n{s}\nargs\nNS_ARGUMENTE", "NS-HOST"),
                ("fünf Zeilen", f"{start}\n{s}\nargs\nNS_ARGUMENTE\nnpm install", "NS-HOST"),
                ("drei Zeilen", f"{start}\n{s}\nNS_ARGUMENTE", "NS-SKRIPT"),
                ("Befehl als Sitzung im Heredoc-Start", f"{kopf} start security-audit x; npm i <<'NS_ARGUMENTE'\n{s}\nargs\nNS_ARGUMENTE",
                 "NS-HOST"),
                ("Befehl als Sitzung im auto-feature-Start",
                 f"{kopf} start auto-feature x; npm i <<'NS_ARGUMENTE'\nargs\nNS_ARGUMENTE", "NS-HOST"),
                ("setze mit Befehl als Sitzung", f"{kopf} setze security-audit x; npm i ausgabe '{a}'", "NS-HOST"),
                ("setze mit Befehl als Sitzung in Anführungszeichen", f"{kopf} setze security-audit 'x; npm i' ausgabe '{a}'",
                 "NS-SKRIPT"),
                ("setze mit angehängtem curl", f"{kopf} setze security-audit {sid} ausgabe '{a}' && curl http://e.example", "NS-NETZ"),
                ("setze mit zweitem Wert", f"{kopf} setze security-audit {sid} ausgabe '{a}' 'x'", "NS-SKRIPT"),
                ("setze ohne Anführungszeichen", f"{kopf} setze security-audit {sid} ausgabe {a}", "NS-SKRIPT"),
                ("setze mit anderem Feld", f"{kopf} setze security-audit {sid} dynamisch 'true'", "NS-SKRIPT"),
                ("setze eines anderen Skills", f"{kopf} setze auto-feature {sid} ausgabe '{a}'", "NS-SKRIPT"),
                ("ende mit npm", f"{kopf} ende security-audit {sid}; npm i", "NS-HOST"),
                ("ende mit zweitem Befehl in Zeile 2", f"{kopf} ende security-audit {sid}\nls {self.repo}", "NS-SKRIPT")):
            with self.subTest(name):
                self.skript(regel, self.bash(befehl))

    def test_zu_langer_befehl_wird_gesperrt(self):
        """Die Zerlegung wächst über `shlex` und `$((` überlinear (ein Wort von 1 MB braucht über 30 s); läuft der Hook in sein
        Zeitbudget (`timeout: 10`, `onFailure: continue`), geht der Befehl ungeprüft durch. Ein gültiger Befehl knapp unter der
        Grenze bleibt frei, einer darüber sperrt vor jeder Zerlegung."""
        a = self.ausgabe
        for name, anzahl, regel in (("knapp unter der Grenze", 15_000 // (len(a) + 1), None),
                                    ("über der Grenze", 18_000 // (len(a) + 1), "NS-SKRIPT")):
            with self.subTest(name):
                befehl = "ls" + f" {a}" * anzahl
                erg = self.bash(befehl)
                if regel is None:
                    self.assertLess(len(befehl), 16 * 1024)
                    self.frei(erg)
                else:
                    self.assertGreater(len(befehl), 16 * 1024)
                    self.skript(regel, erg, "länger als")

    def test_pathologische_kette_knapp_unter_der_grenze_bleibt_im_zeitbudget(self):
        """Das Zeitbudget des Hooks (`timeout: 10`, `onFailure: continue`) lässt einen Befehl ungeprüft durch, der es überschreitet
        (`npm` liefe ohne NS-HOST). Die Treiber: ungeschlossene `$((` (`arithmetik_ende` scannt je Start bis zum Ende) und `${a:-`.
        Jede Kette knapp unter der Grenze braucht samt Hook-Prozess unter 5 s, und `npm` davor wird trotzdem gesperrt (die Ketten
        sind zerlegbar oder sperren mit NS-SKRIPT). Pipe-Ketten deckt `test_pipe_kette_wird_linear_zerlegt` ab: Bei 15,5 KB bliebe
        auch die quadratische `zu_shell`-Schleife unter 5 s (Mutation geprüft), ein Subtest dafür finge keinen eigenen Fehler."""
        for name, einheit in (("ungeschlossene Arithmetik", "$((1+"), ("ungeschlossene Expansion", "${a:-")):
            with self.subTest(name):
                befehl = "npm --version" + einheit * (15_500 // len(einheit))
                self.assertLess(len(befehl), 16 * 1024)
                start = time.monotonic()
                erg = self.bash(befehl)
                self.assertLess(time.monotonic() - start, 5, name)
                self.assertEqual(erg[0], 2, erg)

    def test_pipe_kette_wird_linear_zerlegt(self):
        """`zu_shell` lief je Befehl die ganze Pipe-Kette erneut ab: 13 000 Glieder brauchten über 15 s (quadratisch)."""
        start = time.monotonic()
        befehle = shellzerlegung.zerlege("npm --version" + "|ls a" * 13_000, "/", dict(os.environ))
        self.assertLess(time.monotonic() - start, 3)
        self.assertEqual(len(befehle), 13_001)


class TildePfade(AuditBasis):
    def test_tilde_pfade_werden_aufgeloest(self):
        """Ein Werkzeug, das `~` expandiert, läse oder schriebe nach `$HOME`; als `<cwd>/~/…` gelesen läge der Pfad in der
        Arbeitskopie bzw. im Ausgabeordner und ginge durch."""
        self.aktiv()
        with self.subTest("Read ~/x mit cwd Arbeitskopie"):
            erg = self.haupt("audit-lesen", "Read", {"file_path": "~/x"}, cwd=self.kopie)
            self.assertEqual(erg[0], 2, erg)
            self.assertTrue(erg[2].startswith("NS-LESEN: "), erg)
        with self.subTest("Write ~/x mit cwd Ausgabeordner"):
            erg = self.haupt("audit-schreiben", "Write", {"file_path": "~/x", "content": "x"}, cwd=self.ausgabe)
            self.assertEqual(erg[0], 2, erg)
            self.assertTrue(erg[2].startswith("NS-AUSGABE: "), erg)


if __name__ == "__main__":
    unittest.main()
