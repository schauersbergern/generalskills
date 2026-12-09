"""Tests der Audit-Regeln in den Subagenten (TF4 Spec § 4.4): `subagent.py <modus>` als Kindprozess mit Hook-JSON auf stdin
(mit `agent_id`), aktive Marke der Sitzung per `marke_setzen`, Fixture-Skill-Ordner, Arbeitskopie und Ausgabe unter Testordnern,
keine Mocks.

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile

from hooktest_hilfe import HOOKS, MARKE, PYTHON, marken_pfad, marke_setzen, starte, tmp_von
from test_audit_hauptsession import ABBRUCH, ANDERE, SITZUNG, AuditBasis

POC = "python3 -I {skill}/scripts/poc.py ausfuehren --lauf 0123abcd --rolle p1 -- node -e 'x'"


class SubagentBasis(AuditBasis):
    def sub(self, modus, tool_name, tool_input, sitzung=SITZUNG, **zusatz):
        eingabe = self.eingabe(tool_name, tool_input, sitzung, **{"agent_id": "a1", "agent_type": "opus-xhigh", **zusatz})
        return starte(modus, eingabe, env={"HOME": self.home, "TMPDIR": tmp_von(self.home)})


class SubagentAuditRegeln(SubagentBasis):
    def test_subagent_audit_regeln(self):
        """Ohne diese Sperren läsen Prüfer Kundencode und Secrets, öffneten ein Netz, führten Kundencode auf dem Host aus,
        beendeten die Marke oder schrieben ins geprüfte Repo; die vorgeschriebenen Aufrufe (`poc.py`, Read der Arbeitskopie,
        Request-Dateien unter `anfragen/`, Übergabe) dürfen dabei nicht blocken."""
        self.aktiv()
        k = self.kopie
        sperren = [
            ("Read .env.local", "lesen", "Read", {"file_path": f"{k}/.env.local"}, "NS-LESEN"),
            ("Read außerhalb", "lesen", "Read", {"file_path": self.aussen}, "NS-LESEN"),
            ("Grep ohne path", "lesen", "Grep", {"pattern": "x"}, "NS-LESEN"),
            ("Glob mit .env*", "lesen", "Glob", {"path": k, "pattern": "**/.env*"}, "NS-LESEN"),
            ("WebFetch", "werkzeug", "WebFetch", {"url": "https://example.test/", "prompt": "x"}, "NS-NETZ"),
            ("WebSearch", "werkzeug", "WebSearch", {"query": "x"}, "NS-NETZ"),
            ("Monitor", "werkzeug", "Monitor", {"command": "ls"}, "NS-WERKZEUG"),
            ("Skill", "werkzeug", "Skill", {"skill": "security-audit"}, "NS-WERKZEUG"),
            ("Write ins Repo", "edit", "Write", {"file_path": f"{k}/x", "content": "x"}, "NS-AUSGABE"),
            ("Edit außerhalb", "edit", "Edit", {"file_path": self.aussen, "old_string": "a", "new_string": "b"}, "NS-AUSGABE"),
            ("Bash cat .env", "bash", "Bash", {"command": f"cat {k}/.env"}, "NS-SKRIPT"),
            ("Bash npm test", "bash", "Bash", {"command": "npm test"}, "NS-HOST"),
            ("Bash curl", "bash", "Bash", {"command": "curl x"}, "NS-NETZ"),
            ("Bash marke ende", "bash", "Bash",
             {"command": f"python3 {MARKE} ende security-audit {SITZUNG}"}, "NS-SKRIPT"),
            ("Bash poc mit Zuweisung davor", "bash", "Bash",
             {"command": "HOME=/tmp " + POC.format(skill=self.skill)}, "NS-SKRIPT"),
            ("Bash poc mit env-Wrapper", "bash", "Bash", {"command": "env " + POC.format(skill=self.skill)}, "NS-SKRIPT"),
            ("Bash poc mit Umleitung", "bash", "Bash", {"command": POC.format(skill=self.skill) + f" > {k}/x"}, "NS-SKRIPT"),
            ("Bash poc mit Folgebefehl", "bash", "Bash", {"command": POC.format(skill=self.skill) + " && ls"}, "NS-SKRIPT"),
            ("Bash reine Zuweisung vor poc", "bash", "Bash", {"command": "PYTHONPATH=/x; " + POC.format(skill=self.skill)},
             "NS-SKRIPT"),
        ]
        for name, modus, werkzeug, eingabe, regel in sperren:
            with self.subTest(name):
                code, out, err = self.sub(modus, werkzeug, eingabe)
                self.assertEqual(code, 2, (out, err))
                self.assertTrue(err.startswith(regel + ": "), err)
                self.assertIn(ABBRUCH, err)
                self.assertNotIn('marke.py" ende', err)
        frei = [
            ("poc ausfuehren", "bash", "Bash", {"command": POC.format(skill=self.skill)}),
            ("poc ausfuehren mit sh -c und Pipe", "bash", "Bash",
             {"command": f"python3 -I {self.skill}/scripts/poc.py ausfuehren --lauf 0123abcd --rolle p1 -- sh -c 'cat a | wc -l'"}),
            ("poc vorbereiten mit Umlaut-Repo-Pfad in einfachen Anführungszeichen", "bash", "Bash",
             {"command": f"python3 -I {self.skill}/scripts/poc.py vorbereiten --lauf 0123abcd --repo '/Users/x/Kunden/Müller' --sha abc"}),
            ("Read Arbeitskopie", "lesen", "Read", {"file_path": f"{k}/app.ts"}),
            ("Read references", "lesen", "Read", {"file_path": f"{self.skill}/references/x.md"}),
            ("Grep Arbeitskopie", "lesen", "Grep", {"pattern": r"process\.env", "path": k}),
            ("Write Request-Datei", "edit", "Write", {"file_path": f"{self.ausgabe}/anfragen/daten-p1-1.json", "content": "{}"}),
            ("Übergabe", "werkzeug", "SubagentHandback", {}),
            ("Read über werkzeug", "werkzeug", "Read", {"file_path": f"{k}/app.ts"}),
            ("Bash über werkzeug", "werkzeug", "Bash", {"command": "ls"}),
        ]
        for name, modus, werkzeug, eingabe in frei:
            with self.subTest(name):
                self.assertEqual(self.sub(modus, werkzeug, eingabe), (0, "", ""))

    def test_schwache_marke_ohne_skill_ordner(self):
        """Eine schwache Marke (`once`, ohne `daten`) heißt, dass der Startbefehl fehlt: Lesen blockt mit `NS-MARKE` (nicht
        mit dem Folgefehler `NS-LESEN`), die Übergabe bleibt frei, sonst käme der Bericht nie an."""
        marke_setzen(self.home, SITZUNG, "security-audit", quelle="once", daten=None)
        code, _out, err = self.sub("lesen", "Read", {"file_path": f"{self.kopie}/app.ts"})
        self.assertEqual(code, 2, err)
        self.assertTrue(err.startswith("NS-MARKE: "), err)
        self.assertNotIn('marke.py" start', err)
        self.assertEqual(self.sub("werkzeug", "SubagentHandback", {}), (0, "", ""))


class SubagentOhneAudit(SubagentBasis):
    def test_subagent_ohne_audit_unveraendert(self):
        """Audit-Sperren, die ohne aktive Audit-Marke (keine Marke, andere Session, beendet, Hauptthread ohne `agent_id`) im
        Subagenten wirkten, sperrten jeden anderen Workflow; mit aktiver Marke müssen dieselben Aufrufe sperren, sonst ist
        der Test wertlos."""
        faelle = [("lesen", "Read", {"file_path": self.aussen}), ("werkzeug", "WebSearch", {"query": "x"}),
                  ("edit", "Write", {"file_path": self.aussen, "content": "x"}), ("bash", "Bash", {"command": "ls"})]

        def alle(erwartet_frei, **zusatz):
            for modus, werkzeug, eingabe in faelle:
                code, out, err = self.sub(modus, werkzeug, eingabe, **zusatz)
                if erwartet_frei:
                    self.assertEqual((code, out, err), (0, "", ""), modus)
                else:
                    self.assertEqual(code, 2, (modus, err))

        with self.subTest("ohne Marke"):
            alle(True)
        with self.subTest("mit aktiver Marke sperren dieselben Aufrufe"):
            self.aktiv("s-aktiv")
            alle(False, sitzung="s-aktiv")
        with self.subTest("Marke einer anderen Session"):
            self.aktiv(ANDERE)
            alle(True)
        with self.subTest("Marke beendet"):
            self.aktiv("s-ende", ende="2026-01-02T00:00:00Z")
            alle(True, sitzung="s-ende")
        with self.subTest("Marke älter als 48 h"):
            self.aktiv("s-alt", alter_s=49 * 3600)
            alle(True, sitzung="s-alt")
        with self.subTest("Hauptthread ohne agent_id"):
            self.aktiv("s-haupt")
            eingabe = self.eingabe("Read", {"file_path": self.aussen}, "s-haupt")
            self.assertEqual(starte("lesen", eingabe, env={"HOME": self.home, "TMPDIR": tmp_von(self.home)}), (0, "", ""))

    def test_kaputte_marke_gilt_als_aktiv(self):
        """Eine unlesbare Audit-Marke darf nicht still öffnen (TF2-Semantik „aktiv“), die Marke eines anderen Skills nicht
        sperren."""
        pfad = marken_pfad(self.home, SITZUNG, "security-audit")
        os.makedirs(os.path.dirname(pfad), exist_ok=True)
        with open(pfad, "w", encoding="utf-8") as datei:
            datei.write("{kaputt")
        for modus, werkzeug, eingabe in (("lesen", "Read", {"file_path": f"{self.kopie}/app.ts"}),
                                         ("werkzeug", "WebSearch", {"query": "x"}),
                                         ("edit", "Write", {"file_path": f"{self.ausgabe}/x.json", "content": "x"})):
            with self.subTest(modus):
                code, _out, err = self.sub(modus, werkzeug, eingabe)
                self.assertEqual(code, 2, err)
                self.assertTrue(err.startswith("NS-HOOK: "), err)
        os.remove(pfad)
        with self.subTest("kaputte Marke eines anderen Skills"):
            fremd = marken_pfad(self.home, SITZUNG, "feature-file")
            os.makedirs(os.path.dirname(fremd), exist_ok=True)
            with open(fremd, "w", encoding="utf-8") as datei:
                datei.write("{kaputt")
            self.assertEqual(self.sub("lesen", "Read", {"file_path": self.aussen}), (0, "", ""))


class SubagentImportfehler(SubagentBasis):
    def test_importfehler_blockt_im_subagenten(self):
        """Ein Importfehler von `auditregeln` darf mit aktiver Audit-Marke nicht still durchlassen (der schonende Modus
        `edit` verschluckte ihn, Writes gingen überallhin) und ohne Marke nichts sperren."""
        kopie = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, kopie, ignore_errors=True)
        hooks = os.path.join(kopie, "hooks")
        shutil.copytree(HOOKS, hooks, ignore=shutil.ignore_patterns("test_*", "__pycache__"))
        with open(os.path.join(hooks, "auditregeln.py"), "w", encoding="utf-8") as datei:
            datei.write("raise ImportError('kaputt')\n")
        umgebung = dict(os.environ, HOME=self.home, TMPDIR=tmp_von(self.home))
        umgebung.pop("NS_HOOK_ECHT", None)

        def lauf(modus, tool_name, tool_input, sitzung):
            eingabe = self.eingabe(tool_name, tool_input, sitzung, agent_id="a1", agent_type="opus-xhigh")
            erg = subprocess.run([PYTHON, os.path.join(hooks, "subagent.py"), modus], input=json.dumps(eingabe).encode(),
                                 capture_output=True, env=umgebung, timeout=30)
            return erg.returncode, erg.stdout.decode(), erg.stderr.decode()

        self.aktiv("s-aktiv")
        for modus, werkzeug, eingabe in (("edit", "Write", {"file_path": self.aussen, "content": "x"}),
                                         ("lesen", "Read", {"file_path": self.aussen}),
                                         ("werkzeug", "Read", {"file_path": self.aussen})):
            with self.subTest(modus=modus, marke="aktiv"):
                code, _out, err = lauf(modus, werkzeug, eingabe, "s-aktiv")
                self.assertEqual(code, 2, err)
                self.assertTrue(err.startswith("NS-HOOK: "), err)
            with self.subTest(modus=modus, marke="keine"):
                self.assertEqual(lauf(modus, werkzeug, eingabe, "s-ohne"), (0, "", ""))
