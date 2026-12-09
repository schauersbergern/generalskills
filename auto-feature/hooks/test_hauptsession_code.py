"""Tests von `NS-CODE` (Spec § 4.6, TF2-D3) und den Schreibzielen aus Umleitung, `tee` und `sed -i` (Spec § 4.4), keine Mocks.

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'

Jeder Test startet `hauptsession.py auto-feature edit|bash` als Kindprozess mit gesetzter Lauf-Marke. Das Arbeitsverzeichnis
der Eingabe liegt unter dem System-Temp und steht in `NS_HOOK_ECHT`: Nur so zählen seine Ziele als echt (Spec § 4.4,
Testnaht), während `TMPDIR` des Hooks (`<home>/tmp`) außerhalb davon bleibt und die Temp-Ausnahme trägt.
"""
from __future__ import annotations

import json
import os
import unittest

import marke
from hooktest_hilfe import starte_haupt
from test_hauptsession_marke import SITZUNG
from test_hauptsession_rolle import RolleTestBasis

AF = "auto-feature"
# Die Endungen der Code-Liste aus Spec § 4.6.
CODE_ENDUNGEN = ("ts", "tsx", "mts", "cts", "js", "jsx", "mjs", "cjs", "py", "go", "rb", "java", "kt", "rs", "cs",
                 "php", "swift")


class CodeTestBasis(RolleTestBasis):
    def setUp(self):
        super().setUp()
        self.laeuft(AF)
        self.env = {"NS_HOOK_ECHT": self.arbeit}

    def bash(self, befehl):
        return starte_haupt(AF, "bash", self.eingabe(tool_input={"command": befehl}), self.home, env=self.env)

    def werkzeug(self, name, **eingabe):
        """Edit-Modus mit `tool_name` und `tool_input` (`file_path` bzw. `notebook_path`)."""
        return starte_haupt(AF, "edit", self.eingabe(tool_name=name, tool_input=eingabe), self.home, env=self.env)

    def pfad(self, name):
        return os.path.join(self.arbeit, name)

    def assertCodeGesperrt(self, ergebnis, *teile):
        err = self.assertGesperrt(ergebnis, "NS-CODE", *teile)
        self.assertIn("Stattdessen: Code schreibt ein Implementierer-Subagent", err)
        self.assertIn(f"`{marke.endbefehl(AF, SITZUNG)}`.", err)      # der Ausweg mit dem Endbefehl
        return err


class CodePerEdit(CodeTestBasis):
    def test_code_per_edit_write_gesperrt(self):
        """Schriebe die Hauptsession Code per Edit/Write/MultiEdit/NotebookEdit selbst, hätte die Regel kein Gewicht."""
        faelle = (("Edit", "file_path", "src/a.ts"), ("Write", "file_path", "x.config.ts"),
                  ("MultiEdit", "file_path", "b.PY"), ("NotebookEdit", "notebook_path", "n.py"))
        for name, feld, ziel in faelle:
            with self.subTest(werkzeug=name, ziel=ziel):
                self.assertCodeGesperrt(self.werkzeug(name, **{feld: self.pfad(ziel)}), ziel, f"({feld})")

    def test_doku_und_notebook_frei(self):
        """Ein Fehlblock auf Spec, Plan oder Stand-Datei hielte den Lauf an (vorgeschriebene Schritte)."""
        faelle = (("Write", "file_path", "docs/superpowers/specs/2026-01-01-x-design.md"),
                  ("Edit", "file_path", "docs/superpowers/plans/plan.md"), ("Write", "file_path", ".auto-feature/stand.md"),
                  ("Edit", "file_path", "x.config.json"), ("Write", "file_path", "ci.yml"),
                  ("Write", "file_path", "scripts/lauf.sh"), ("NotebookEdit", "notebook_path", "analyse.ipynb"),
                  # Endungen zählen am Ende des Namens, nicht irgendwo darin:
                  ("Write", "file_path", "results"), ("Write", "file_path", "notes.ts.md"), ("Write", "file_path", "a.pyc"))
        for name, feld, ziel in faelle:
            with self.subTest(werkzeug=name, ziel=ziel):
                self.assertFrei(self.werkzeug(name, **{feld: self.pfad(ziel)}))

    def test_relativer_pfad_gilt_im_cwd_der_eingabe(self):
        """Ein relatives `file_path` meint das Arbeitsverzeichnis der Eingabe, nicht das des Hook-Prozesses: Mal ist es
        Temp (frei), mal Arbeitsverzeichnis (gesperrt), je nach `cwd` der Eingabe."""
        tmp = os.path.join(self.home, "tmp")
        os.makedirs(tmp, exist_ok=True)
        werkzeug = {"tool_name": "Write", "tool_input": {"file_path": "x.ts"}}
        self.assertFrei(starte_haupt(AF, "edit", self.eingabe(cwd=tmp, **werkzeug), self.home, env=self.env, cwd=self.arbeit))
        self.assertCodeGesperrt(starte_haupt(AF, "edit", self.eingabe(**werkzeug), self.home, env=self.env, cwd=tmp),
                                "x.ts", "(file_path)")

    def test_write_unter_tmpdir_frei(self):
        """Ein Wegwerf-Skript im Temp-Ordner (Scratchpad, `mktemp`) ist keine Arbeit an der Codebasis."""
        tmp = os.path.join(self.home, "tmp")
        self.assertFrei(self.werkzeug("Write", file_path=os.path.join(tmp, "x.ts")))


class Fehler(CodeTestBasis):
    def test_edit_fehler_fail_open(self):
        """Ein kaputter Edit-Prüfer sperrte Spec und Plan (vorgeschriebene Schritte); `edit` meldet nur."""
        code, out, err = self.werkzeug("Edit", file_path=[self.pfad("src/a.ts")])
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(json.loads(out)["systemMessage"].startswith("NS-HOOK: "), out)


class CodePerBash(CodeTestBasis):
    def test_code_per_bash_gesperrt(self):
        """Jede dieser Schreibformen umginge die Regel (Umleitung, Gruppe, Schleife, ohne Kommando, tee, sed -i)."""
        faelle = (("echo x > src/a.ts", "src/a.ts"), ("cat <<'E' >> lib/b.py\nx\nE", "lib/b.py"),
                  ("{ echo; } > c.go", "c.go"), ("for f in 1; do echo; done > d.rs", "d.rs"), ("> e.js", "e.js"),
                  ("echo x &>> f.ts", "f.ts"), ("echo | tee -a g.kt", "g.kt"),
                  ("sed -i '' 's/a/b/' h.swift", "h.swift"), ("sed -Ei 's/a/b/' i.php", "i.php"),
                  ('echo > "$X/j.ts"', "$X/j.ts"),      # unbestimmt, der Wortlaut endet auf eine Code-Endung
                  ("echo x > $(pwd)/k.ts", "$(…)/k.ts"),      # die Meldung zeigt die Substitution, nicht ihre interne Marke
                  # Ein escaptes Operatorzeichen ist ein Wort und verschluckt die echte Umleitung dahinter nicht (das quotierte
                  # `'<'` und `'>'` deckt `test_audit_hauptsession`, `test_positivliste`, an derselben Zerlegung):
                  ("echo \\< > n.ts", "n.ts"))
        for befehl, ziel in faelle:
            with self.subTest(befehl=befehl):
                self.assertCodeGesperrt(self.bash(befehl), ziel, "(command)")

    def test_weitere_schreibformen_gesperrt(self):
        """Jeder dieser Operatoren und Kontexte fehlte sonst in der Erkennung (Spec § 4.4)."""
        faelle = ("echo x >| a.ts", "echo x 2> b.jsx", "echo x &> c.mts", "echo x >&d.tsx", "( echo ) > e.rb",
                  "if :; then :; fi > f.java", "case x in a) :;; esac > g.cs", "echo | tee notes.md h.cjs",
                  "sed -i s/a/b/ notes.md i.mjs", "sed -i -e s/a/b/ j.kt", "sed --in-place=.bak s/a/b/ k.go",
                  "bash -c 'echo x > l.py'", "echo 'x' | sudo tee m.rs",
                  # Die Shell zerlegt Klammerlisten vor dem Aufruf: `tee` schriebe `a.md` und `a.ts`, `sed -i` jede Datei der Liste.
                  "echo | tee notes.md a.{md,ts}", "sed -i s/a/b/ src/*.{ts,tsx}", "echo | tee dir/{x,y.go}",
                  # Lange Optionen von `sed`: das Skript steht in `--expression`, nicht unter den Dateien.
                  "sed --in-place --expression=s/a/b/ n.ts", "sed -i --file x.sed o.py",
                  # Die Shell gibt `--` weiter: Danach ist jedes Wort eine Datei, auch eines mit `-` am Anfang. Lange Optionen
                  # gelten auch abgekürzt, und GNU-`sed` nimmt `-e` nach den Dateien.
                  "echo | tee -- -p.ts", "sed --in-pl s/a/b/ q.ts", "sed -i r.ts -e s/a/b/")
        for befehl in faelle:
            with self.subTest(befehl=befehl):
                self.assertCodeGesperrt(self.bash(befehl), "(command)")

    def test_alle_code_endungen_gesperrt(self):
        """Eine fehlende Endung in der Liste ließe ein Stück Code durch: ein Befehl mit einem Schreibziel je Endung."""
        befehl = "; ".join(f"echo x > f.{endung}" for endung in CODE_ENDUNGEN)
        err = self.assertCodeGesperrt(self.bash(befehl))
        for endung in CODE_ENDUNGEN:
            self.assertIn(f"f.{endung}", err)

    def test_doku_und_nichtschreibende_befehle_frei(self):
        """Ein Fehlblock hielte den Lauf an: Doku, Statistik, Descriptor-Umleitung, Temp-Ziele, Lesen von Code."""
        faelle = ("> stats.md", "> x.config.json", "echo x > /dev/null", "echo x 2>&1", "echo x >&2",
                  "echo x &>/dev/null", "echo x 2>/dev/null", "ls > listing.txt", "echo x > results",
                  'd=$(mktemp -d); echo > "$d/x.py"', "echo > /tmp/x.ts", 'echo x > "$TMPDIR/y.go"',
                  'd=$(mktemp -d); echo | tee "$d/g.kt"', 'd=$(mktemp -d); sed -i "" s/a/b/ "$d/h.swift"',
                  "cat a.ts", "cat < a.ts", "cat <<'E' > x.json\nconst a = 1\nE", "sed 's/a/b/' a.ts",
                  "sed -n p a.ts > out.md", "echo | tee out.md", "echo | tee", "sed -i '' 's/a/b/' notes.md",
                  # Ein unbestimmtes Verzeichnis (`cd "$X"`) macht ein Ziel ohne Code-Endung nicht zum Fehler; Klammerlisten ohne Code:
                  'cd "$UNGESETZT" && echo x > notes.md', "echo | tee notes.{md,txt}", "sed -i -e s/a/b.ts/ notes.md",
                  # Das Skript zählt nicht als Datei (GNU: erstes Argument, BSD: nach dem leeren Suffix von `-i ''`):
                  "sed -i s/a/b.ts/ notes.md", "sed -i '' s/a/b.ts/ notes.md", "grep -rn foo src > hits.txt", "echo a.ts > b.md",
                  # Operatorzeichen in Quotes, nach Backslash und in `[[ ]]`/`(( ))` sind keine Umleitung (Review R1-4):
                  "[[ $a > b.ts ]] && echo y", "(( a > b.ts ))")
        for befehl in faelle:
            with self.subTest(befehl=befehl):
                self.assertFrei(self.bash(befehl))


if __name__ == "__main__":
    unittest.main()
