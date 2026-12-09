"""TF3-D2: `pr-check.py zaehle` (Zählung „Tests im Diff“ und Binär-Check, Spec § 4.5, § 4.8), keine Mocks. Dazu die
Exit-Codes von `pr-check.py pruefe` (TF3-D1, `PruefeTest`, Repo-Stand (b)).

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'

Jeder Test startet `auto-feature/scripts/pr-check.py zaehle` als Kindprozess (`/usr/bin/python3`) auf einem echten
Fixture-Repo: bare-`origin`, Basis-Commit nach `origin/main` gepusht, Feature-Commit nur lokal. Der Orakel-Befehl ist der
awk-Befehl aus `SKILL.md` („Befehl für Tests im Diff“) als Konstante; er läuft im selben Repo, denn er ist die Zusage nach
außen (Spec § 5): Die Portierung in Python muss dieselbe Zeile liefern.

Fixture-Stände:
- (a) viele Dateien, je mit Klasse (Test, Code, zählt nicht); jede Regel und jeder Anker der Portierung hat eine Datei, die
  bei einem Fehler in die falsche Klasse fiele. Dazu eine Umbenennung (Text) und drei Binärdateien, darunter eine umbenannte
  und geänderte, alle nach der Umbenennung der Textdatei im Diff.
- (b) nur Testdateien (Code +0).
- (c) Testzeilen : Codezeilen = 1 : 4 (Verhältnis 0.25, awk und Python runden auf 0.2).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest

from hooktest_hilfe import HOOKS, PYTHON, TIMEOUT, git_roh

PR_CHECK = os.path.join(os.path.dirname(HOOKS), "scripts", "pr-check.py")

# Der Befehl aus `auto-feature/SKILL.md` („Befehl für Tests im Diff“), wörtlich; `<basis>` setzt der Test ein.
AWK_BEFEHL = r"""git -c core.quotePath=false diff --numstat --no-renames origin/<basis>...HEAD | awk -F'\t' '$1=="-"{next} $3 ~ /\.config\.[^\/]+$/ {next} $3 !~ /\.(ts|tsx|mts|cts|js|jsx|mjs|cjs|py|go|rb|java|kt|rs|cs|php|swift)$/ {next} $3 ~ /(^|\/)(tests?|__tests__|testing|__mocks__|__fixtures__|fixtures)\// || $3 ~ /test-(helpers|fixtures|utils)|(^|\/)conftest\.py$|[._-](test|spec|testdaten|setup)\.[^\/]+$|_test\.(go|py)$|(^|\/)test_[^\/]*\.py$/ {t+=$1; next} {c+=$1} END {printf "Test +%d · Code +%d · Verhältnis %s\n", t, c, (c ? sprintf("%.1f", t/c) : "–")}'"""

# (Pfad, Zeilen, Klasse): T = zählt als Test, C = zählt als Code, S = zählt nicht. Jeder Pfad ist neu im Feature-Commit.
DATEIEN_A = [
    ("src/a.py", 3, "C"),
    ("tests/test_a.py", 2, "T"),
    ("tests/prüf.py", 4, "T"),                  # Nicht-ASCII: ohne `-z` quotiert git den Pfad, `.py"` passt nicht mehr
    ("vite.config.ts", 5, "S"),                 # Config
    ("README.md", 6, "S"),                      # keine Code-Endung
    ("x.PY", 7, "S"),                           # Groß-/Kleinschreibung der Endung
    ("pkg/b_test.go", 2, "T"),
    ("conftest.py", 3, "T"),
    ("tests/alt.py", 3, "T"),                   # Ziel der Umbenennung von `src/alt.py`; ohne --no-renames fehlten die Zeilen
    # Reihenfolge der Regeln: Config und Endung gehen vor dem Testmuster
    ("tests/app.config.ts", 2, "S"),
    ("tests/data.json", 3, "S"),
    # Anker und Zeichenklassen
    ("pkg.config.d/loader.ts", 2, "C"),         # `.config.` nur am Ende des Pfads ohne weiteren Schrägstrich
    ("src/mod.pyi", 2, "S"),                    # Endung am Pfadende verankert
    ("latest/x.py", 2, "C"),                    # `test/` nur nach Anfang oder Schrägstrich
    ("src/contest.py", 2, "C"),                 # `[._-]` vor `test`
    ("src/xconfig.ts", 2, "C"),                 # `.config.`: erster Punkt ist ein Punkt, kein Platzhalter
    ("src/y.configx.ts", 2, "C"),               # dito der zweite
    ("src/mars", 2, "S"),                       # Endungs-Punkt ist ein Punkt (`rs` ohne Punkt davor ist keine Endung)
    ("src/a.testing.py", 2, "C"),               # Punkt hinter `test` im Suffix-Muster ist ein Punkt
    ("src/a.test.d/b.ts", 2, "C"),              # Suffix-Muster reicht nicht über einen Schrägstrich
    ("test_dir/y.py", 2, "C"),                  # dito `test_*.py`
    ("conftest.py.ts", 2, "C"),                 # `conftest.py` am Pfadende verankert
    ("pkg/test_x.py.ts", 2, "C"),               # `test_*.py` am Pfadende verankert
    ("myconftest.py", 2, "C"),                  # `conftest.py` nur nach Anfang oder Schrägstrich
    ("src/latest_x.py", 2, "C"),                # `test_*.py` nur nach Anfang oder Schrägstrich
    # jede Alternative des Testmusters
    ("test/h.js", 2, "T"),
    ("src/__tests__/u.ts", 2, "T"),
    ("testing/t.go", 2, "T"),
    ("src/__mocks__/m.ts", 2, "T"),
    ("__fixtures__/d.ts", 2, "T"),
    ("fixtures/f.py", 2, "T"),
    ("lib/test-helpers.ts", 2, "T"),
    ("lib/test-fixtures.js", 2, "T"),
    ("lib/test-utils.js", 2, "T"),
    ("sub/conftest.py", 2, "T"),
    ("src/a.test.ts", 2, "T"),
    ("src/b-spec.js", 2, "T"),
    ("src/c_testdaten.py", 2, "T"),
    ("src/d.setup.ts", 2, "T"),
    ("pkg/test_util.py", 2, "T"),
    ("test_root.py", 2, "T"),
]
ALT_TEXT = "src/alt.py"                         # in der Basis; im Feature-Commit nach `tests/alt.py` verschoben
ALT_BIN = "bin/alt.bin"                         # in der Basis; im Feature-Commit nach `zbin/umbenannt.bin`, geändert
BINAER_ALT = b"\0" + bytes((i * 31 + 7) % 256 for i in range(8192))
BINAER_NEU = bytearray(BINAER_ALT)
BINAER_NEU[100], BINAER_NEU[4000] = 1, 2        # gut 99 % gleich: git erkennt die Umbenennung trotz Änderung
BINAERE = {"zbin/blob.ts": b"\0\6\7",                 # Binärdatei mit Code-Endung: die Zählung muss das `-` überspringen
           "zbin/neu.bin": b"\0\1\2", "zbin/umbenannt.bin": bytes(BINAER_NEU), "zbin/zuletzt.bin": b"\0\3\4\5"}

DATEIEN_B = [("tests/test_x.py", 3, "T"), ("src/y.test.ts", 2, "T")]
DATEIEN_C = [("src/x.py", 4, "C"), ("tests/test_x.py", 1, "T")]


def text(pfad, zeilen):
    return "".join(f"{pfad} Zeile {i}\n" for i in range(zeilen)).encode("utf-8")


def erwartet(dateien):
    """Die Zeile, die der Zusage nach herauskommen muss (Klassen nach Absicht der Tabelle, nicht nach awk)."""
    t = sum(z for _, z, k in dateien if k == "T")
    c = sum(z for _, z, k in dateien if k == "C")
    return f"Test +{t} · Code +{c} · Verhältnis " + ("%.1f" % (t / c) if c else "–")


def umgebung(home):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.pop("NS_HOOK_ECHT", None)
    env.update(HOME=home, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
    return env


def schreibe(repo, pfad, inhalt):
    ziel = os.path.join(repo, pfad)
    os.makedirs(os.path.dirname(ziel) or repo, exist_ok=True)
    with open(ziel, "wb") as datei:
        datei.write(inhalt)


def baue_repo(wurzel, name, dateien, mit_umbenennung=False):
    """Repo `<wurzel>/<name>` mit bare-`origin`; die Basis liegt auf `origin/main`, der Feature-Commit nur lokal."""
    origin = os.path.join(wurzel, name + ".git")
    repo = os.path.join(wurzel, name)
    git_roh(wurzel, "init", "-q", "--bare", "-b", "main", origin)
    os.makedirs(repo)
    git_roh(repo, "init", "-q", "-b", "main")
    schreibe(repo, "README.md", b"basis\n")
    if mit_umbenennung:
        schreibe(repo, ALT_TEXT, text(ALT_TEXT, 3))
        schreibe(repo, ALT_BIN, BINAER_ALT)
    git_roh(repo, "add", "-A")
    git_roh(repo, "commit", "-q", "-m", "basis")
    git_roh(repo, "remote", "add", "origin", origin)
    git_roh(repo, "push", "-q", "-u", "origin", "main")
    if mit_umbenennung:
        os.makedirs(os.path.join(repo, "tests"))
        git_roh(repo, "mv", ALT_TEXT, "tests/alt.py")
        git_roh(repo, "rm", "-q", ALT_BIN)
        for pfad, inhalt in BINAERE.items():
            schreibe(repo, pfad, inhalt)
    for pfad, zeilen, _ in dateien:
        if pfad != "tests/alt.py":
            schreibe(repo, pfad, text(pfad, zeilen))
    git_roh(repo, "add", "-A")
    git_roh(repo, "commit", "-q", "-m", "feature")
    return repo


class ZaehleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wurzel = os.path.realpath(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.wurzel, ignore_errors=True)
        cls.home = os.path.join(cls.wurzel, "home")
        os.makedirs(cls.home)
        cls.repo_a = baue_repo(cls.wurzel, "a", DATEIEN_A, mit_umbenennung=True)
        cls.repo_b = baue_repo(cls.wurzel, "b", DATEIEN_B)
        cls.repo_c = baue_repo(cls.wurzel, "c", DATEIEN_C)

    def awk(self, repo):
        lauf = subprocess.run(["/bin/sh", "-c", AWK_BEFEHL.replace("<basis>", "main")], cwd=repo,
                              env=umgebung(self.home), capture_output=True, timeout=TIMEOUT)
        self.assertEqual(lauf.returncode, 0, lauf.stderr)
        return lauf.stdout.decode("utf-8").strip()

    def zaehle(self, repo, basis="main", mit_repo_option=False):
        """`pr-check.py zaehle`; mit `mit_repo_option` aus einem fremden Verzeichnis und `--repo`, sonst im Repo ohne."""
        args = ["zaehle", "--basis", basis] + (["--repo", repo] if mit_repo_option else [])
        lauf = subprocess.run([PYTHON, PR_CHECK, *args], cwd=self.wurzel if mit_repo_option else repo,
                              env=umgebung(self.home), capture_output=True, timeout=TIMEOUT)
        return lauf.returncode, lauf.stdout.decode("utf-8"), lauf.stderr.decode("utf-8")

    def test_zaehle_gleich_awk(self):
        staende = [("a", self.repo_a, DATEIEN_A, True), ("b", self.repo_b, DATEIEN_B, False),
                   ("c", self.repo_c, DATEIEN_C, False)]
        for name, repo, dateien, mit_repo_option in staende:
            with self.subTest(stand=name):
                orakel = self.awk(repo)
                self.assertEqual(orakel, erwartet(dateien), "Fixture entspricht nicht der Absicht der Tabelle")
                code, aus, fehler = self.zaehle(repo, mit_repo_option=mit_repo_option)
                self.assertEqual(code, 0, fehler)
                self.assertEqual(aus.splitlines()[-1], orakel)

    def test_binaer_check_meldet_binaerdatei(self):
        code, aus, fehler = self.zaehle(self.repo_a)
        self.assertEqual(code, 0, fehler)
        zeilen = aus.splitlines()
        self.assertEqual(zeilen[:-1], ["BINÄR: zbin/blob.ts", "BINÄR: zbin/neu.bin", "BINÄR: zbin/umbenannt.bin",
                                       "BINÄR: zbin/zuletzt.bin"])
        code, aus, fehler = self.zaehle(self.repo_b)                        # Gegenfall: keine Binärdatei
        self.assertEqual(code, 0, fehler)
        self.assertEqual(aus.splitlines()[:-1], ["Binär-Check: leer"])

    def test_git_fehler_exit_2(self):
        code, aus, fehler = self.zaehle(self.repo_b, basis="fehlt")
        self.assertEqual(code, 2)
        self.assertEqual(aus, "")                                           # keine Zählzeile, auch keine mit `+0`
        self.assertIn("origin/fehlt", fehler)
        self.assertIn("unknown revision", fehler)                           # der Grund von git, nicht seine Hilfezeile dahinter


BODY_B = f"""Herkunft: auto-feature

## DoD
- [x] TF3-D1 Hook sperrt unvollständige PRs

## Verifikation
- **Tests im Diff:** `{erwartet(DATEIEN_B)}`.
"""
FEATURE_FILE_B = "### TF3: PR-Prüfung\n- **TF3-D1** Hook sperrt unvollständige PRs [Test]\n- **TF3-D2** Zählung stimmt [Test]\n"


class PruefeTest(unittest.TestCase):
    """`pr-check.py pruefe` und die Exit-Codes beider Unterbefehle: 0 ok, 1 Abweichungen, 2 Bedienfehler. Ein Handaufruf, der
    bei einer Abweichung Erfolg meldet (oder bei einem Bedienfehler 1 statt 2 mit Traceback), führte die Hauptsession in die Irre."""

    @classmethod
    def setUpClass(cls):
        cls.wurzel = os.path.realpath(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.wurzel, ignore_errors=True)
        cls.home = os.path.join(cls.wurzel, "home")
        os.makedirs(cls.home)
        cls.repo = baue_repo(cls.wurzel, "b", DATEIEN_B)
        cls.feature_file = os.path.join(cls.wurzel, "feature.md")
        with open(cls.feature_file, "w", encoding="utf-8") as datei:
            datei.write(FEATURE_FILE_B)

    def body_datei(self, text, name="body.md"):
        pfad = os.path.join(self.wurzel, name)
        with open(pfad, "w", encoding="utf-8") as datei:
            datei.write(text)
        return pfad

    def pruefe(self, text, *zusatz, repo=None, unterbefehl="pruefe"):
        args = [unterbefehl, "--basis", "main", "--repo", repo or self.repo]
        if unterbefehl == "pruefe":
            args += ["--body-file", self.body_datei(text)]
        lauf = subprocess.run([PYTHON, PR_CHECK, *args, *zusatz], cwd=self.wurzel, env=umgebung(self.home),
                              capture_output=True, timeout=TIMEOUT)
        return lauf.returncode, lauf.stdout.decode("utf-8"), lauf.stderr.decode("utf-8")

    def test_pruefe_exit_codes(self):
        code, aus, fehler = self.pruefe(BODY_B)
        self.assertEqual((code, fehler), (0, ""), aus)
        self.assertEqual(aus.splitlines()[0], "pr-check: ok")
        self.assertIn("DoD nicht geprüft", aus)                             # ohne --feature-file: Hinweis, kein Fehler
        with self.subTest(fall="falsche Herkunft"):
            code, aus, fehler = self.pruefe(BODY_B.replace("Herkunft: auto-feature", "Herkunft: manuell"))
            self.assertEqual((code, fehler), (1, ""), aus)
            self.assertIn("Herkunft", aus)
            self.assertNotIn("pr-check: ok", aus)
        with self.subTest(fall="--draft"):
            code, aus, fehler = self.pruefe(BODY_B, "--draft")              # die Option wird sonst nicht durchgereicht
            self.assertEqual((code, fehler), (1, ""), aus)
            self.assertIn("nie Draft", aus)
        with self.subTest(fall="--feature-file mit fehlendem DoD-Punkt"):
            code, aus, fehler = self.pruefe(BODY_B, "--feature-file", self.feature_file)
            self.assertEqual((code, fehler), (1, ""), aus)                  # TF3-D2 steht im Feature-File, nicht im Body
            self.assertIn("TF3-D2", aus)

    def test_bedienfehler_exit_2(self):
        fehlt = os.path.join(self.wurzel, "gibtsnicht")
        for unterbefehl in ("pruefe", "zaehle"):
            with self.subTest(unterbefehl=unterbefehl, fall="Repo-Pfad fehlt"):
                code, aus, fehler = self.pruefe(BODY_B, repo=fehlt, unterbefehl=unterbefehl)   # git nicht startbar: `Blockiert`
                self.assertEqual(code, 2, aus)
                self.assertEqual(aus, "")                                   # kein Traceback, keine Zählzeile
                self.assertIn("pr-check:", fehler)
                self.assertNotIn("Traceback", fehler)
                self.assertIn(fehlt, fehler)                                # die Meldung nennt den Pfad, nicht „git nicht startbar“
                self.assertNotIn("git nicht startbar", fehler)
        with self.subTest(fall="Body-Datei fehlt"):
            lauf = subprocess.run([PYTHON, PR_CHECK, "pruefe", "--basis", "main", "--repo", self.repo, "--body-file",
                                   os.path.join(self.wurzel, "gibtsnicht.md")], cwd=self.wurzel, env=umgebung(self.home),
                                  capture_output=True, timeout=TIMEOUT)
            self.assertEqual((lauf.returncode, lauf.stdout), (2, b""))
            self.assertNotIn(b"Traceback", lauf.stderr)
        with self.subTest(fall="Body-Datei kein UTF-8"):                    # Exit 1 hieße „Abweichung“, dazu ein Traceback
            kaputt = os.path.join(self.wurzel, "kaputt.md")
            with open(kaputt, "wb") as datei:
                datei.write(b"\xff\xfe" + BODY_B.encode("utf-8"))
            lauf = subprocess.run([PYTHON, PR_CHECK, "pruefe", "--basis", "main", "--repo", self.repo, "--body-file", kaputt],
                                  cwd=self.wurzel, env=umgebung(self.home), capture_output=True, timeout=TIMEOUT)
            self.assertEqual((lauf.returncode, lauf.stdout), (2, b""))
            self.assertNotIn(b"Traceback", lauf.stderr)
            self.assertIn(b"nicht lesbar", lauf.stderr)


if __name__ == "__main__":
    unittest.main()
