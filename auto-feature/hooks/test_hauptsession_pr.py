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
import shlex
import shutil
import tempfile
import unittest

from hooktest_hilfe import git_roh, marke_setzen, marken_pfad, starte_haupt, tmp_von, echtes_repo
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


def body(herkunft="Herkunft: auto-feature", zaehlzeile=ZAEHLZEILE, dod=None, vorher="", nachher="", ticks=True):
    """Ein PR-Body nach `SKILL.md`: Herkunft in der ersten Zeile, `## DoD`, Zählzeile, danach der Reasoning-Weg.
    `ticks=False`: ohne Backticks (ein `--body`-Text mit Backtick wäre eine Expansion und unlesbar)."""
    if dod is None:
        dod = "- [x] TF3-D1 Hook sperrt unvollständige PRs\n- [ ] TF3-D2 Zählung stimmt [Durchklick]\n"
    tick = "`" if ticks else ""
    zaehl = f"- **Tests im Diff:** {tick}{zaehlzeile}{tick}.\n" if zaehlzeile else ""   # wie die Hauptsession sie schreibt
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

    def body_datei(self, text, verzeichnis=None, name="body.md"):
        """Schreibt `text` als Body-Datei (Standard unter `TMPDIR` des Tests) und liefert den Pfad."""
        datei = os.path.join(verzeichnis or tmp_von(self.home), name)
        self.schreibe_abs(datei, text)
        return datei

    def lauf(self, befehl, cwd=None, env=None):
        """Der Hook-Modus `pr` für einen Bash-Befehl, im Repo, sofern `cwd` nichts anderes sagt."""
        eingabe = self.eingabe(cwd=cwd or self.repo, tool_input={"command": befehl})
        return starte_haupt(AF, "pr", eingabe, self.home, env=env)

    def pr(self, text, optionen="", befehl=None):
        """`gh pr create <optionen> --body-file <datei>` im Repo; `text` ist der Body."""
        datei = self.body_datei(text)
        return self.lauf(befehl or f"gh pr create {optionen} --body-file {datei}")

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


class PrBodyQuellen(PrTestBasis):
    def test_body_quellen_frei(self):
        """Jede Quelle, die der Hook nicht liest, blockte jeden korrekten PR (Body „nicht lesbar“): `--body`, `-b<text>`,
        `--body=<text>`, der Heredoc in `$(cat <<'EOF' …)`, `-F<pfad>` und `--body-file=<pfad>` gehören dazu, ebenso
        `cd <repo> && gh pr create --body-file body.md` aus einem Verzeichnis außerhalb des Repos (der Pfad gilt relativ zum
        Repo, nicht zum `cwd` des Hooks). Der ungequotete Heredoc ohne Expansion ist wörtlich lesbar; bei `<<-` entfernt
        bash die führenden Tabs: mit ihnen stünde `## DoD` nicht am Zeilenanfang."""
        voll = body()
        text = shlex.quote(body(ticks=False))                   # ein Backtick im `--body`-Text wäre eine Expansion
        datei = self.body_datei(voll)
        self.body_datei(voll, self.repo)
        faelle = {
            "--body <text>": (f"gh pr create --body {text}", None),
            "-b<text>": (f"gh pr create -b{text}", None),
            "--body=<text>": (f"gh pr create --body={text}", None),
            "--body \"$(cat <<'EOF' …)\"": (f"gh pr create --body \"$(cat <<'EOF'\n{voll}\nEOF\n)\"", None),
            "--body \"$(cat <<EOF …)\" ohne Expansion": (
                f"gh pr create --body \"$(cat <<EOF\n{body(ticks=False)}\nEOF\n)\"", None),
            "--body \"$(cat <<-'EOF' …)\" mit Tabs": (
                "gh pr create --body \"$(cat <<-'EOF'\n" + "\n".join("\t" + z for z in voll.splitlines()) + "\n\tEOF\n)\"", None),
            "-F<pfad>": (f"gh pr create -F{datei}", None),
            "--body-file=<pfad>": (f"gh pr create --body-file={datei}", None),
            "cd <repo> && … --body-file body.md": (f"cd {self.repo} && gh pr create --body-file body.md", self.aussen),
        }
        for name, (befehl, cwd) in faelle.items():
            with self.subTest(quelle=name):
                self.assertEqual(self.lauf(befehl, cwd=cwd), (0, "", ""))

    def test_unlesbarer_body_blockt(self):
        """Ein Body, den der Hook nicht sicher kennt, darf nicht „geprüft“ durchgehen: ein ungeprüfter oder alter Body ginge
        sonst durch. Jeder Fall liefert sonst einen vollständigen, korrekten Body (die Datei, der Heredoc), damit nur der
        Grund „unlesbar“ ihn sperrt. Ein Optionswort, das der Hook nicht sicher kennt (`$FLAG` mit `FLAG=--draft`, `--$N`,
        eine ungesetzte Variable, `--{draft,x}`, `{--draft,--title}`), kann `--draft` oder `--fill` sein: es ginge sonst als
        Positionsargument durch."""
        voll = body()
        datei = self.body_datei(voll)
        self.body_datei(voll, self.repo, "-")                   # eine Datei „-“: `--body-file -` meint stdin, nicht sie
        fehlt = os.path.join(tmp_von(self.home), "gibtsnicht.md")
        faelle = {
            "kein Body": ("gh pr create", "kein Body"),
            "--body-file -": ("gh pr create --body-file -", "stdin"),
            "Datei fehlt": (f"gh pr create --body-file {fehlt}", "gibtsnicht.md"),
            "zwei Quellen": (f"gh pr create --body x --body-file {datei}", "mehr als eine Body-Quelle"),
            "Datei erst im Aufruf geschrieben": (
                f"cat > {datei} <<'EOF' && gh pr create --body-file {datei}\n{body(herkunft='Herkunft: manuell')}\nEOF",
                "weiteren Teilbefehlen"),
            "ungequoteter Heredoc mit $VAR": (
                f"gh pr create --body \"$(cat <<EOF\n{body(vorher='Der Wert ist $VAR.' + chr(10))}\nEOF\n)\"", "Expansion"),
            "Heredoc nicht von cat": (
                f"gh pr create --body \"$(sed 's/Herkunft/X/' <<'EOF'\n{voll}\nEOF\n)\"", "Expansion"),
            "Heredoc mit Pipe": (f"gh pr create --body \"$(cat <<'EOF' | tr a b\n{voll}\nEOF\n)\"", "Expansion"),
            "Option aus Variable": (f"FLAG=--draft; gh pr create $FLAG --body-file {datei}", "nicht bestimmbar"),
            "Option mit Variable im Namen": (f"N=draft; gh pr create --$N --body-file {datei}", "nicht bestimmbar"),
            "Option aus Brace-Expansion": (f"gh pr create --{{draft,x}} --body-file {datei}", "nicht bestimmbar"),
            "Brace-Expansion über den Optionsnamen": (f"gh pr create {{--draft,--title}} --body-file {datei}", "nicht bestimmbar"),
            "Brace-Sequenz im Optionswort": (f"gh pr create --{{a..b}} --body-file {datei}", "nicht bestimmbar"),
            "unbestimmte Variable als Option": (f"gh pr create $NS_PR_UNGESETZT --body-file {datei}", "nicht bestimmbar"),
            "Variable im Pfad": ('gh pr create --body-file "$NS_PR_UNGESETZT/body.md"', "nicht bestimmbar"),
            "unbestimmter Unterbefehl": (f'gh pr "$NS_PR_UNGESETZT" --body-file {datei}', "nicht bestimmbar"),
            "cd mit $X": ('cd "$NS_PR_UNGESETZT" && gh pr create --body-file body.md', "Verzeichnis nicht bestimmbar"),
        }
        for option, lang in (("--fill", "--fill"), ("--fill-first", "--fill-first"), ("--fill-verbose", "--fill-verbose"),
                             ("-f", "--fill"), ("--web", "--web"), ("-w", "--web"), ("--editor", "--editor"),
                             ("-e", "--editor"), ("--template t", "--template"), ("-T t", "--template"),
                             ("--recover x", "--recover")):
            faelle[option] = (f"gh pr create {option} --body-file {datei}", lang)
        for name, (befehl, teil) in faelle.items():
            with self.subTest(fall=name):
                zeilen = self.meldungen(self.lauf(befehl))
                self.assertEqual(len(zeilen), 1, zeilen)
                self.assertIn("--body-file", zeilen[0])          # der Ausweg
                self.assertIn(teil, zeilen[0])

    def test_werte_mit_expansion_frei(self):
        """Der Wert einer Option (Titel, Label) geht den Hook nichts an: ein Titel wie `"Fix $X"` ist üblich, und die Prüfung der
        Optionswörter auf Expansion darf ihn nicht mitlesen, sonst sperrte der Hook korrekte PRs („Option … nicht bestimmbar“).
        Der Wert steht in drei Formen: `--name=wert`, `-xwert` und als eigenes Wort hinter `--name`/`-x`."""
        for option in ('--title="Fix $X"', '-t"$T"', '--title "$T"', '-t "$T"', '--label "bug,$X"', "--title=$X"):
            with self.subTest(option=option):
                self.assertEqual(self.pr(body(), option), (0, "", ""))

    def test_draft_blockt(self):
        """Ein Draft-PR entgeht dem Review-Ablauf. `-dB main` (Bündel), `--draft=1` und `--draft=true` sind Drafts; `--draft=false`
        und der Wert einer anderen Option (`--title -d`) nicht, sonst sperrte der Hook korrekte PRs."""
        for option in ("--draft", "-d", "-dB main", "--draft=1", "--draft=true"):
            with self.subTest(option=option):
                zeilen = self.meldungen(self.pr(body(), option))
                self.assertEqual(len(zeilen), 1, zeilen)
                self.assertIn("nie Draft", zeilen[0])
        for option in ("--draft=false", "--draft=0", "--title -d", "-t -d", "-Bmain"):
            with self.subTest(frei=option):
                self.assertEqual(self.pr(body(), option), (0, "", ""))

    def test_r_und_fremder_head_blocken(self):
        """`gh` rechnete gegen ein anderes Repo oder einen anderen Branch als die Prüfung (`origin/<basis>...HEAD` des
        Worktrees): `-R`, `--repo` und ein fremder `--head` (auch `owner:branch`) sind „nicht bestimmbar“, ein losgelöstes
        HEAD ebenso; der eigene Branch als `--head` ist frei. `gh pr new` ist derselbe Befehl."""
        for option in ("-R owner/repo", "--repo owner/repo", "-Rowner/repo", "--head andere", "-H andere",
                       "--head=owner:skills/x"):
            with self.subTest(option=option):
                zeilen = self.meldungen(self.pr(body(), option))
                self.assertEqual(len(zeilen), 1, zeilen)
                self.assertIn("nicht bestimmbar", zeilen[0])
        datei = self.body_datei(body())
        with self.subTest(option="-R vor create"):
            zeilen = self.meldungen(self.lauf(f"gh -R owner/repo pr create --body-file {datei}"))
            self.assertIn("nicht bestimmbar", "\n".join(zeilen))
        for option in ("--head skills/x", "-H skills/x"):
            with self.subTest(frei=option):
                self.assertEqual(self.pr(body(), option), (0, "", ""))
        with self.subTest(fall="losgelöstes HEAD"):
            self.git("checkout", "-q", "--detach")
            zeilen = self.meldungen(self.pr(body()))
            self.assertEqual(len(zeilen), 1, zeilen)
            self.assertIn("losgelöst", zeilen[0])
        with self.subTest(fall="gh pr new, unvollständiger Body"):
            self.git("checkout", "-q", "skills/x")
            self.body_datei(body(herkunft="Herkunft: manuell"))
            zeilen = self.meldungen(self.lauf(f"gh pr new --body-file {datei}"))
            self.assertIn("Herkunft", "\n".join(zeilen))


class PrFehlerverhalten(PrTestBasis):
    def test_ohne_marke_oder_nach_ende_frei(self):
        """Ein `feature-file`-PR nach dem Lauf (oder ohne Lauf) hat keinen `auto-feature`-Body: eine Prüfung ohne aktive Marke
        sperrte ihn. Die Gegenprobe zeigt, dass der Body mit Marke gesperrt ist."""
        unvollstaendig = body(herkunft="Herkunft: manuell")
        self.meldungen(self.pr(unvollstaendig))
        marke_setzen(self.home, SITZUNG, AF, ende="2026-01-01T00:10:00Z", daten={"feature_file": self.feature_file})
        self.assertEqual(self.pr(unvollstaendig), (0, "", ""))
        os.remove(marken_pfad(self.home, SITZUNG, AF))
        self.assertEqual(self.pr(unvollstaendig), (0, "", ""))

    def test_ohne_gh_pr_create_kein_markenzugriff(self):
        """Jeder Bash-Aufruf liefe durch den Modus `pr`: ein Befehl ohne `gh pr create` (auch Start und Ende) darf die Marke
        nicht berühren, sonst bekäme er mit kaputter Marke eine zweite `NS-HOOK`-Meldung. Die Gegenprobe: `gh pr create`
        liest sie."""
        with open(marken_pfad(self.home, SITZUNG, AF), "w", encoding="utf-8") as datei:
            datei.write("{müll")
        for befehl in ("ls", "gh pr view 1", "git push", "gh pr merge 1"):
            with self.subTest(befehl=befehl):
                self.assertEqual(self.lauf(befehl), (0, "", ""))
        self.assertNotEqual(self.pr(body()), (0, "", ""))

    def test_git_nicht_startbar_ns_hook(self):
        """Startet git nicht (kein git im `PATH`), meldet der Hook `NS-HOOK` mit dem Handaufruf: ein Fehler der Prüfung ließe den
        PR sonst still durch. `ls` bleibt frei (kein Treffer des Vorfilters)."""
        leer = os.path.join(self.aussen, "leer")
        os.makedirs(leer)
        env = {"PATH": leer}
        datei = self.body_datei(body())
        code, out, err = self.lauf(f"gh pr create --body-file {datei}", env=env)
        self.assertEqual((code, out), (2, ""), err)
        self.assertIn("NS-HOOK:", err)
        self.assertIn("pr-check.py pruefe --basis <b> --body-file <f> --feature-file <pfad>", err)
        self.assertEqual(self.lauf("ls", env=env), (0, "", ""))

    def test_unzerlegbarer_befehl_im_modus_pr_still(self):
        """Ein Befehl mit offenem Anführungszeichen meldet schon `bash` (und sperrt `gh` über das Regelwort): der Modus `pr`
        bliebe still, sonst gäbe es eine zweite `NS-HOOK`-Meldung oder (fail-open) eine Meldung in jeder Session nach dem Lauf."""
        for befehl in ('gh pr create --body "x', "ls 'x"):
            with self.subTest(befehl=befehl):
                self.assertEqual(self.lauf(befehl), (0, "", ""))


if __name__ == "__main__":
    unittest.main()
