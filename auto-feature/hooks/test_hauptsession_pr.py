"""Tests des Hook-Modus `pr` von `auto-feature` (TF3-D1, Spec § 4.2 bis § 4.4), keine Mocks.

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'

Jeder Test startet `hauptsession.py auto-feature pr` als Kindprozess mit aktiver Lauf-Marke (`marke_setzen`, `daten` mit dem
Feature-File). Fixture: Repo mit bare-`origin`, `refs/remotes/origin/HEAD` -> `main`, Basis-Commit nach `origin/main` gepusht,
Branch `skills/x` mit `src/a.py` (3 Zeilen Code) und `tests/test_a.py` (2 Zeilen Test): Zählzeile
`Test +2 · Code +3 · Verhältnis 0.7`. Die Body-Datei liegt unter dem `TMPDIR` des Tests. Das Fixture-Feature-File hat neben
`TF3` auch `TF2`- und `TF3a`-Marken und zwei gestrichene `TF3`-Punkte, die der PR nicht verlangen darf.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest

from hooktest_hilfe import git_roh, marke_setzen, starte_haupt, tmp_von, echtes_repo
from test_hauptsession_marke import SITZUNG
from test_hauptsession_rolle import RolleTestBasis

AF = "auto-feature"
ZAEHLZEILE = "Test +2 · Code +3 · Verhältnis 0.7"

FEATURE_FILE = """# Feature-File

## 1. Teilfeatures

### TF2: Wächter
- **TF2-D1** Rolle geprüft [Test]
- **TF2-D10** Marke mit Startdaten [Test]

### TF3: PR-Prüfung
- **TF3-D1** Hook sperrt unvollständige PRs [Test]
- **TF3-D2** Zählung stimmt [Test]
- ~~**TF3-D8**~~ entfallen
- **TF3-D9** gestrichen

### TF3a: Nachtrag
- **TF3a-D1** Hinweis im Skill [Code]
"""

FEATURE_FILE_OHNE_TF3 = """# Feature-File

### TF2: Wächter
- **TF2-D1** Rolle geprüft [Test]
"""


def body(herkunft="Herkunft: auto-feature", zaehlzeile=ZAEHLZEILE, dod=None, vorher="", nachher=""):
    """Ein PR-Body nach `SKILL.md`: Herkunft in der ersten Zeile, `## DoD`, Zählzeile, danach der Reasoning-Weg."""
    if dod is None:
        dod = "- [x] TF3-D1 Hook sperrt unvollständige PRs\n- [ ] TF3-D2 Zählung stimmt [Durchklick]\n"
    zaehl = f"- **Tests im Diff:** `{zaehlzeile}`.\n" if zaehlzeile else ""   # wie die Hauptsession sie schreibt
    return (f"{herkunft}\n\n## Zusammenfassung\n{vorher}Der PR bringt die Prüfung.\n\n## DoD\n{dod}\n"
            f"## Verifikation\n{zaehl}\n## Reasoning-Weg\n- Tests im Diff: Verhältnis wie im PR-Body\n"
            f"- was gebaut wurde: aufbauend auf TF2-D10\n{nachher}")


class PrTestBasis(RolleTestBasis):
    def setUp(self):
        super().setUp()
        self.aussen = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.aussen, ignore_errors=True)
        self.repo = echtes_repo(self.aussen)
        origin = os.path.join(self.aussen, "origin.git")
        git_roh(self.aussen, "init", "-q", "--bare", "-b", "main", origin)
        self.git("remote", "add", "origin", origin)
        self.git("push", "-q", "-u", "origin", "main")
        self.git("remote", "set-head", "origin", "main")
        self.git("checkout", "-q", "-b", "skills/x")
        self.schreibe("src/a.py", "a = 1\nb = 2\nc = 3\n")
        self.schreibe("tests/test_a.py", "def test_a():\n    assert True\n")
        self.git("add", "src/a.py", "tests/test_a.py")
        self.git("commit", "-q", "-m", "feat")
        self.feature_file = os.path.join(self.aussen, "feature.md")
        self.schreibe_abs(self.feature_file, FEATURE_FILE)
        self.laeuft_mit(self.feature_file)

    def git(self, *args):
        return git_roh(self.repo, *args)

    def schreibe(self, name, inhalt):
        pfad = os.path.join(self.repo, name)
        os.makedirs(os.path.dirname(pfad), exist_ok=True)
        self.schreibe_abs(pfad, inhalt)

    @staticmethod
    def schreibe_abs(pfad, inhalt):
        with open(pfad, "w", encoding="utf-8") as datei:
            datei.write(inhalt)

    def laeuft_mit(self, feature_file):
        marke_setzen(self.home, SITZUNG, AF, daten={"feature_file": feature_file})

    def pr(self, text, optionen="", befehl=None):
        """`gh pr create <optionen> --body-file <datei>` im Repo; `text` ist der Body."""
        datei = os.path.join(tmp_von(self.home), "body.md")
        self.schreibe_abs(datei, text)
        befehl = befehl or f"gh pr create {optionen} --body-file {datei}"
        eingabe = self.eingabe(cwd=self.repo, tool_input={"command": befehl})
        return starte_haupt(AF, "pr", eingabe, self.home)

    def meldungen(self, ergebnis):
        """stderr eines Blocks `NS-PR` ohne den Ausweg am Ende, je Meldung eine Zeile."""
        code, out, err = ergebnis
        self.assertEqual((code, out), (2, ""), err)
        zeilen = err.splitlines()
        for zeile in zeilen:
            self.assertTrue(zeile.startswith("NS-PR: "), zeile)
        return zeilen


class PrPruefung(PrTestBasis):
    def test_vollstaendiger_pr_frei(self):
        """Eine Prüfung, die Vorgänger-IDs (`TF2-D10` im Reasoning-Weg), `TF3a`-Marken, gestrichene Punkte oder die Zeile
        „Tests im Diff“ ohne Wert verlangt oder als Wert nimmt, sperrte jeden korrekten PR; offene Checkboxen gelten wie
        angehakte. Die Zählzeile steht in Backticks mit Punkt dahinter (so schreibt die Hauptsession sie). `-F` steht für die
        Kurzform."""
        for name, befehl in (("--body-file", None), ("-F", "gh pr create -F {datei}")):
            with self.subTest(form=name):
                if befehl:
                    datei = os.path.join(tmp_von(self.home), "body.md")
                    befehl = befehl.format(datei=datei)
                self.assertEqual(self.pr(body(), "", befehl), (0, "", ""))

    def test_jede_abweichung_genannt(self):
        """Die Hauptsession bessert nach, was die Meldung nennt: verschwiege sie eine Abweichung, bräuchte der PR mehrere
        Runden. Der erste Zählwert im Body ist der falsche, der richtige steht danach: beide Werte stehen in der Meldung."""
        self.git("checkout", "-q", "-b", "skills/x-fix")
        with open(os.path.join(self.repo, "bild.bin"), "wb") as datei:
            datei.write(b"\x00\x01\x02binaer")
        self.git("add", "bild.bin")
        self.git("commit", "-q", "-m", "binaer")
        falsch = "Test +9 · Code +9 · Verhältnis 1.0"
        text = body(herkunft="Herkunft: manuell", zaehlzeile=falsch, nachher=f"- nochmal: {ZAEHLZEILE}\n",
                    dod="- [x] TF3-D1 Hook sperrt unvollständige PRs\n")
        zeilen = self.meldungen(self.pr(text))
        err = "\n".join(zeilen)
        self.assertEqual(len([z for z in zeilen if "-fix" in z]), 1, err)               # Branch
        self.assertEqual(len([z for z in zeilen if "BINÄR" in z and "bild.bin" in z]), 1, err)
        self.assertEqual(len([z for z in zeilen if "Herkunft" in z]), 1, err)
        tests = [z for z in zeilen if "Tests im Diff" in z]
        self.assertEqual(len(tests), 1, err)
        self.assertIn(falsch, tests[0])
        self.assertIn(ZAEHLZEILE, tests[0])
        dod = [z for z in zeilen if "TF3-D2" in z]
        self.assertEqual(len(dod), 1, err)
        self.assertIn("TF3", dod[0])
        self.assertEqual(len(zeilen), 5, err)                 # nichts sonst: TF3-D1, TF2-D10, TF3a-D1 und gestrichene fehlen nicht
        for fremd in ("TF3-D1", "TF3-D8", "TF3-D9", "TF3a-D1", "TF2-D1"):
            self.assertNotIn(fremd, dod[0])
        with self.subTest(fall="ohne Zählzeile, TF3-D2 nur in der Prosa"):
            text = body(zaehlzeile="", dod="- [x] TF3-D1 Hook sperrt unvollständige PRs\n",
                        vorher="Das Verhalten von TF3-D2 steht hier nur im Text.\n")
            self.git("checkout", "-q", "skills/x")
            zeilen = self.meldungen(self.pr(text))
            err = "\n".join(zeilen)
            self.assertEqual(len([z for z in zeilen if "Tests im Diff fehlt" in z]), 1, err)
            self.assertEqual(len([z for z in zeilen if "TF3-D2" in z]), 1, err)
            self.assertEqual(len(zeilen), 2, err)

    def test_ohne_dod_abschnitt_keine_vorgaenger_id(self):
        """Ohne `## DoD` auf den ganzen Body zurückzufallen, fände `TF2-D10` aus „was gebaut wurde“ und prüfte das falsche TF."""
        text = body().replace("## DoD\n", "## Fertig\n")
        zeilen = self.meldungen(self.pr(text))
        self.assertEqual(len(zeilen), 1, zeilen)
        self.assertIn("Abschnitt `## DoD` fehlt", zeilen[0])
        self.assertNotIn("TF2", zeilen[0])

    def test_feature_file_ohne_ids_hinweis(self):
        """Ein älteres Feature-File ohne `TF3`-Marken sperrte den Lauf ohne Ausweg: es gibt einen Hinweis, keinen Block."""
        self.schreibe_abs(self.feature_file, FEATURE_FILE_OHNE_TF3)
        code, out, err = self.pr(body())
        self.assertEqual((code, err), (0, ""))
        meldung = json.loads(out)
        self.assertEqual(list(meldung), ["systemMessage"])
        self.assertIn("nicht geprüft", meldung["systemMessage"])
        self.assertIn("TF3", meldung["systemMessage"])

    def test_feature_file_fehlt_ns_pr(self):
        """`marke.py` nimmt jedes Argument als Pfad: ein falscher Pfad ist eine Abweichung mit Ausweg (Startbefehl), nicht
        `NS-HOOK`, sonst bliebe nur der Endbefehl."""
        self.laeuft_mit(os.path.join(self.aussen, "gibtsnicht.md"))
        zeilen = self.meldungen(self.pr(body()))
        self.assertEqual(len(zeilen), 1, zeilen)
        self.assertIn("gibtsnicht.md", zeilen[0])
        self.assertIn("Startbefehl", zeilen[0])

    def test_ohne_startdaten_ns_marke(self):
        """Eine schwache Marke ohne Feature-File ließe den PR ohne DoD-Prüfung durch (TF2-D10)."""
        marke_setzen(self.home, SITZUNG, AF, quelle="once", daten=None)
        code, out, err = self.pr(body())
        self.assertEqual((code, out), (2, ""), err)
        self.assertIn("NS-MARKE:", err)
        self.assertNotIn("NS-PR:", err)

    def test_origin_basis_fehlt(self):
        """Fehlt `origin/<basis>` lokal, liefert git keinen Diff: als leere Zählung `Test +0 · Code +0` wäre sie „korrekt“.
        `main` ist zugleich `origin/HEAD`; eine ignorierte Option fiele darum nur mit einer fehlenden Basis auf."""
        for option in ("--base", "--base=", "-B"):
            with self.subTest(option=option):
                optionen = "--base=gibtsnicht" if option == "--base=" else f"{option} gibtsnicht"
                zeilen = self.meldungen(self.pr(body(), optionen))
                fehlt = [z for z in zeilen if "fehlt lokal" in z]
                self.assertEqual(len(fehlt), 1, zeilen)
                self.assertIn("origin/gibtsnicht", fehlt[0])
                self.assertFalse([z for z in zeilen if "Tests im Diff" in z or "BINÄR" in z], zeilen)

    def test_git_fehler_bei_der_zaehlung_ns_pr(self):
        """Ein Branch ohne gemeinsamen Vorfahren mit `origin/main` lässt `git diff origin/main...HEAD` scheitern: ein
        ignorierter Fehler ließe den PR ohne Zählung und Binär-Check durch."""
        self.git("checkout", "-q", "--orphan", "skills/orph")
        self.git("commit", "-q", "-m", "waise")
        zeilen = self.meldungen(self.pr(body()))
        fehler = [z for z in zeilen if "nicht möglich" in z]
        self.assertEqual(len(fehler), 1, zeilen)
        self.assertIn("git diff", fehler[0])
        self.assertFalse([z for z in zeilen if "Tests im Diff" in z or "BINÄR" in z], zeilen)


if __name__ == "__main__":
    unittest.main()
