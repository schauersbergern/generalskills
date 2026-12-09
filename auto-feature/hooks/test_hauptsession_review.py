"""Tests von `NS-NURLESEN` (Spec § 4.7, TF2-D4) und den gemeinsamen Teilen von § 4.3 (Start/Ende frei, Fehlerverhalten
von `bash`, `ask`-Ausgabe), keine Mocks.

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'

Jeder Test startet `hauptsession.py pr-review-loop edit|bash` als Kindprozess mit gesetzter Lauf-Marke. Fixtures:
- `echt`: Repo mit einem Commit, per `NS_HOOK_ECHT` als echt eingestuft; auch `HOME` steht in `NS_HOOK_ECHT`, damit die
  Ausnahmen für Statistik und Memory wirklich geprüft werden (sonst gälte `HOME` unter dem System-Temp als Temp-Ziel).
- `wegwerf`: dasselbe Repo ohne Eintrag, unter dem System-Temp.
- `scratch`: `scratchpad_dir` der Eingabe, bewusst außerhalb jeder festen Temp-Wurzel (neben dem Hook-Code), damit nur
  die Eingabe es zur Temp-Wurzel macht; `TMPDIR` des Hooks liegt in einem eigenen Ordner außerhalb von `HOME`.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest

import marke
from hooktest_hilfe import HOOKS, echtes_repo, git_roh, marke_setzen, marken_pfad, starte_haupt, wegwerf_repo
from test_hauptsession_marke import SITZUNG
from test_hauptsession_rolle import RolleTestBasis

PRL = "pr-review-loop"
MARKE_PY = ".claude/skills/auto-feature/hooks/marke.py"


class ReviewTestBasis(RolleTestBasis):
    def setUp(self):
        super().setUp()
        self.laeuft(PRL)
        self.aussen = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.aussen, ignore_errors=True)
        self.scratch = os.path.realpath(tempfile.mkdtemp(dir=HOOKS, prefix=".hooktest-"))
        self.addCleanup(shutil.rmtree, self.scratch, ignore_errors=True)
        self.echt = echtes_repo(self.aussen)
        self.wegwerf = wegwerf_repo(self.aussen)
        self.tmp = os.path.join(self.aussen, "tmp")
        os.makedirs(self.tmp)
        projekt = os.path.join(self.home, ".claude", "projects", "-projekt")
        self.transcript = os.path.join(projekt, "sitzung.jsonl")
        self.memory = os.path.join(projekt, "memory")
        self.statistik = os.path.join(self.home, ".claude", "agent-stats")
        self.env = {"NS_HOOK_ECHT": f"{self.home}:{self.echt}", "TMPDIR": self.tmp}

    def ein(self, cwd=None, **zusatz):
        eingabe = self.eingabe(cwd=cwd or self.echt, scratchpad_dir=self.scratch, transcript_path=self.transcript)
        eingabe.update(zusatz)
        return eingabe

    def bash(self, befehl, cwd=None, env=None, **zusatz):
        eingabe = self.ein(cwd, tool_input={"command": befehl}, **zusatz)
        return starte_haupt(PRL, "bash", eingabe, self.home, env=dict(self.env, **(env or {})))

    def werkzeug(self, name, ohne_transcript=False, **eingabe):
        voll = self.ein(tool_name=name, tool_input=eingabe)
        if ohne_transcript:
            del voll["transcript_path"]
        return starte_haupt(PRL, "edit", voll, self.home, env=self.env)

    def assertNurlesen(self, ergebnis, *teile):
        err = self.assertGesperrt(ergebnis, "NS-NURLESEN", *teile)
        self.assertIn(f"`{marke.endbefehl(PRL, SITZUNG)}`.", err)         # der Ausweg mit dem Endbefehl
        return err

    def sha(self):
        return git_roh(self.echt, "rev-parse", "HEAD").strip()


class Schreiben(ReviewTestBasis):
    def test_schreiben_ausserhalb_gesperrt(self):
        """Der Reviewer änderte sonst Dateien im Repo oder im Home (Edit/Write, Umleitung, tee, sed -i, unbestimmt)."""
        for name, feld in (("Write", "file_path"), ("Edit", "file_path"), ("MultiEdit", "file_path"),
                           ("NotebookEdit", "notebook_path")):
            with self.subTest(werkzeug=name):
                self.assertNurlesen(self.werkzeug(name, **{feld: os.path.join(self.echt, "a.md")}), "a.md", f"({feld})")
        faelle = ((f"echo x > {self.echt}/b", "b"), (f"echo x | tee {self.home}/x", "x"), ("echo x > rel.md", "rel.md"),
                  ('cd "$UNGESETZT" && echo x > notes.md', "notes.md"),
                  (f"sed -i s/a/b/ {self.echt}/a.txt", "a.txt"), ("echo x > $UNGESETZT/f", "$UNGESETZT/f"),
                  ("echo x > docs/*.md", "docs/*.md"), (f"echo x >> {self.echt}/log && echo y", "log"))
        for befehl, ziel in faelle:
            with self.subTest(befehl=befehl):
                self.assertNurlesen(self.bash(befehl), ziel, "(command)")

    def test_operatorzeichen_in_quotes_und_tests_sind_keine_umleitung(self):
        """`>` in Quotes, nach Backslash und in `[[ ]]`/`(( ))` ist keine Ausgabe-Umleitung (Review R1-4): Ein Fehlblock hielte
        den Reviewer beim Lesen an; ein Durchlass echter Umleitungen daneben verlöre den Schutz."""
        frei = ("grep -n '>' m.ts", 'grep -n ">" m.ts', "grep -n \\> m.ts", "grep -n '>>' m.ts", "grep -c ';' m.ts",
                "[[ $a > $b ]] && echo y", "if [[ $a > $b ]]; then echo y; fi", "(( a > 1 ))", "(( m = 1 << n ))",
                "! [[ $a > $b ]]", "{ [[ $a > $b ]]; }", "x=1; [[ $a > $b ]]", "while (( a > 1 )); do :; done",
                "if ! (( a > 1 )); then :; fi",
                '[ "$a" \\> "$b" ]', "find . -name x -exec grep y {} \\;", "echo 'a > b' | wc -c", "echo $'>'")
        for befehl in frei:
            with self.subTest(frei=befehl):
                self.assertFrei(self.bash(befehl))
        gesperrt = (("echo a > m.ts", "m.ts"), ("grep '>' m.ts > out.txt", "out.txt"), ("echo a > '>'", "'>'"),
                    ("echo a > \\>", "'>'"), ("[[ $a > $b ]]; echo x > o.txt", "o.txt"), ("(( a > 1 )); echo x > o.txt", "o.txt"),
                    ("echo '>' > o.txt", "o.txt"),
                    ("echo [[ a > f.ts ]]", "f.ts"), ("printf x [[ > f.ts ]]", "f.ts"), ("echo [[ a ]] > f.ts", "f.ts"), ("((echo a > o.txt; echo b) | wc)", "o.txt"))
        for befehl, ziel in gesperrt:
            with self.subTest(gesperrt=befehl):
                self.assertNurlesen(self.bash(befehl), ziel)

    def test_tilde_in_quotes_ist_ein_relativer_pfad(self):
        """Bash expandiert `~` in Quotes und nach Backslash nicht: `> "$f"` mit `f="~/.claude/agent-stats/x.md"` schreibt nach
        `<repo>/~/.claude/…` (Review R1-5), nicht in die Statistik."""
        gesperrt = ('f="~/.claude/agent-stats/demo/x.md"; { echo a; } > "$f"', "echo a > '~/.claude/agent-stats/x.md'",
                    'echo a > "~/.claude/agent-stats/x.md"', "echo a > \\~/.claude/agent-stats/x.md",
                    "f='~/.claude/agent-stats/x.md'; echo a > $f")
        for befehl in gesperrt:
            with self.subTest(gesperrt=befehl):
                self.assertNurlesen(self.bash(befehl), "~/.claude/agent-stats")
        # Ein Kind-Skript (`bash -c`, `eval`) expandiert die Tilde selbst: dort ist sie nicht wörtlich.
        for befehl in ("echo a > ~/.claude/agent-stats/x.md", 'f=~/.claude/agent-stats/x.md; echo a > "$f"',
                       'echo a > "$HOME/.claude/agent-stats/x.md"', "bash -c 'echo a > ~/.claude/agent-stats/x.md'",
                       "eval 'echo a > ~/.claude/agent-stats/x.md'", 'bash -c "echo a > ~/.claude/agent-stats/x.md"'):
            with self.subTest(frei=befehl):
                self.assertFrei(self.bash(befehl))

    def test_statistik_scratchpad_und_memory_frei(self):
        """Ein Fehlblock auf diese Ziele hielte den Reviewer an (Statistik, Wegwerf-Dateien, Memory vorgeschrieben)."""
        self.assertFrei(self.werkzeug("Write", file_path=os.path.join(self.statistik, "r", "f.md")))
        self.assertFrei(self.werkzeug("Edit", file_path=os.path.join(self.scratch, "notiz.md")))
        self.assertFrei(self.werkzeug("Write", file_path=os.path.join(self.memory, "MEMORY.md")))
        faelle = (f"{{ echo x; }} > {self.statistik}/r/f.md", 'echo x > "$HOME/.claude/agent-stats/r/g.md"',
                  f"echo x > {self.scratch}/y", "echo x > /dev/null", "echo x 2>&1 >/dev/null", "echo x >&2",
                  'd=$(mktemp -d) && echo x > "$d/x"', f"echo x | tee -a {self.memory}/MEMORY.md",
                  # Nie geschützt (Spec § 4.4): Ausgabekanäle, auch als Ziel von `tee`; ein Deskriptor oder `>(…)` ist kein Ziel.
                  "echo x > /dev/stderr", "echo x | tee /dev/stdout", "echo x > /dev/fd/2", "echo x >&-", "echo x > >(cat)")
        for befehl in faelle:
            with self.subTest(befehl=befehl):
                self.assertFrei(self.bash(befehl))

    def test_fremdes_memory_und_umwege_gesperrt(self):
        """Schlupflöcher: andere Projekte, der Projektordner selbst, `..` und ein Link aus der Statistik ins Repo."""
        projekte = os.path.join(self.home, ".claude", "projects")
        os.makedirs(os.path.join(self.statistik, "r"))
        os.symlink(self.echt, os.path.join(self.statistik, "link"))
        ziele = (os.path.join(projekte, "-anderes", "memory", "x.md"), os.path.join(projekte, "-projekt", "x.md"),
                 os.path.join(projekte, "-projekt", "memory-x.md"), os.path.join(self.statistik, "..", "x.md"),
                 os.path.join(self.statistik, "link", "b.md"), os.path.join(self.home, ".claude", "agent-stats-x", "a"))
        for ziel in ziele:
            with self.subTest(ziel=ziel):
                self.assertNurlesen(self.werkzeug("Write", file_path=ziel), "(file_path)")
                self.assertNurlesen(self.bash(f"echo x > {ziel}"), "(command)")
        # Ohne transcript_path gibt es keinen Memory-Ordner.
        self.assertNurlesen(self.werkzeug("Write", ohne_transcript=True, file_path=os.path.join(self.memory, "x.md")))
        # Ein relativer transcript_path ist keine Wurzel (sonst läge `memory/` im Arbeitsverzeichnis).
        relativ = self.ein(tool_name="Write", tool_input={"file_path": os.path.join(self.echt, "memory", "x.md")},
                           transcript_path="sitzung.jsonl")
        self.assertNurlesen(starte_haupt(PRL, "edit", relativ, self.home, env=self.env, cwd=self.echt))


    def test_verlinkte_ausnahmen_bleiben_frei(self):
        """Dotfile-Setups verlinken `~/.claude/agent-stats` und `~/.claude/projects`: Der Zielpfad löst sich auf, die Wurzeln der
        Ausnahmen müssen es auch, sonst sperrte jede Statistik- und Memory-Datei. Die Ziele liegen unter `HOME` (in
        `NS_HOOK_ECHT`), damit sie nicht als Temp-Ziel gelten."""
        for name in ("agent-stats", "projects"):
            echt = os.path.join(self.home, "dotfiles", name)
            os.makedirs(echt)
            if name == "projects":
                os.makedirs(os.path.join(echt, "-projekt"))
            os.symlink(echt, os.path.join(self.home, ".claude", name))
        self.assertFrei(self.werkzeug("Write", file_path=os.path.join(self.statistik, "r", "f.md")))
        self.assertFrei(self.werkzeug("Write", file_path=os.path.join(self.memory, "MEMORY.md")))
        self.assertFrei(self.bash(f"echo x > {self.statistik}/r/g.md"))
        self.assertNurlesen(self.werkzeug("Write", file_path=os.path.join(self.home, "dotfiles", "x.md")), "(file_path)")


class GitAenderndGesperrt(ReviewTestBasis):
    def test_aendernde_git_befehle_gesperrt(self):
        """Ein änderndes git im echten Repo änderte Repo oder Arbeitsverzeichnis des Reviewers."""
        wt = os.path.join(self.echt, "wt")
        faelle = (("commit", "git commit -m x"), ("push", "git push origin main"), ("checkout", "git checkout main"),
                  ("switch", "git switch main"), ("stash", "git stash"), ("reset", "git reset --hard"),
                  ("rebase", "git rebase main"), ("merge", "git merge main"), ("revert", "git revert HEAD"),
                  ("add", "git add a.txt"), ("branch", "git branch -D x"), ("branch", "git branch neu"),
                  ("branch", "git branch -r -d origin/x"), ("branch", "git branch -v neu"),
                  ("worktree", f"git worktree add -b x {self.scratch}/w"),
                  ("worktree", f"git worktree add {self.scratch}/w"),
                  ("worktree", f"git worktree add --detach {wt}"), ("worktree", f"git worktree remove {wt}"),
                  ("worktree", f"git worktree move {wt} {self.scratch}/v"),
                  ("worktree", f"git worktree add --detach {self.scratch}/a b c"),
                  ("stash", "git stash drop"), ("stash", "git stash pop"),
                  ("config", "git config user.name x"), ("config", "git config --unset user.name"),
                  ("remote", "git remote add o u"), ("remote", "git remote -v set-url o u"),
                  ("tag", "git tag v1"), ("tag", "git tag -d v1"), ("symbolic-ref", "git symbolic-ref HEAD refs/heads/x"),
                  ("symbolic-ref", "git symbolic-ref -d HEAD"), ("clean", "git clean -fd"), ("rm", "git rm a.txt"),
                  ("update-ref", "git update-ref -d refs/heads/x"), ("pull", "git pull"), ("restore", "git restore a.txt"),
                  ("cherry-pick", "git cherry-pick abc"), ("am", "git am p.patch"), ("apply", "git apply p.patch"),
                  ("commit", "git status && git commit -m x"), ("commit", "echo x; git -c a=b commit -m x"),
                  ("commit", f"git -C {self.echt} commit -m x"), ("diff", "git diff --output=x.patch"),
                  ("log", "git log --output x.txt"), ("show", "git show HEAD --out=x"), ("diff", "git -c a=b diff HEAD --output=p"),
                  ("stash", "git stash show -p --output=x.patch"), ("stash", "git stash show --output x.patch"),
                  ("diff-tree", "git diff-tree --output=x.patch HEAD"), ("shortlog", "git shortlog --output=s.txt"),
                  ("rev-list", "git rev-list --output=r.txt HEAD"), ("stash", "git stash list -p --output=x"))
        for sub, befehl in faelle:
            with self.subTest(befehl=befehl):
                self.assertNurlesen(self.bash(befehl), f"git {sub}", "echten Repo")

    def test_verzeichnis_entscheidet(self):
        """Das Repo kommt aus `-C` und `cd`, nicht aus dem Startverzeichnis; ein gescheitertes `cd` läuft im alten."""
        self.assertNurlesen(self.bash(f"git -C {self.echt} commit -m x", cwd=self.wegwerf), "git commit")
        self.assertNurlesen(self.bash(f"cd {self.echt} && git commit -m x", cwd=self.wegwerf), "git commit")
        # `cd` auf ein fehlendes Verzeichnis scheitert, der Befehl nach `;` läuft im Startverzeichnis.
        self.assertNurlesen(self.bash(f"cd {self.wegwerf}/fehlt; git commit -m x"), "git commit", "scheitert")
        # Unbestimmtes Verzeichnis oder Unterbefehl: nichts erlaubt die Positivliste.
        self.assertNurlesen(self.bash('git -C "$UNGESETZT" commit -m x', cwd=self.wegwerf), "git commit", "nicht bestimmbar")
        self.assertNurlesen(self.bash("git $UNGESETZT x"), "git ", "nicht bestimmbar")


class GitLesenFrei(ReviewTestBasis):
    def test_lesebefehle_frei(self):
        """Ein Fehlblock auf lesende git-Befehle (jeder Eintrag der Positivliste) hielte die Review an; sie brauchen kein git."""
        sha = self.sha()
        wt = os.path.join(self.scratch, "rev-1-1")
        frei = ["status", "diff HEAD~1", "log --oneline", f"show {sha}", "fetch origin", "rev-parse HEAD", "rev-list HEAD",
                f"cat-file -p {sha}", "ls-remote origin", "ls-files", "ls-tree HEAD", "merge-base HEAD main", "blame a.txt",
                "grep x", "describe --always", "shortlog -s", "name-rev HEAD", "for-each-ref", "show-ref", "diff-tree HEAD",
                "range-diff a b", "cherry main", "check-ignore a", "check-attr -a a", "count-objects", "var GIT_EDITOR",
                "version", "help log", "config --get user.name", "config --list", "config -l", "config --get-all x",
                "remote", "remote -v", "remote show origin", "remote get-url origin", "branch", "branch -a", "branch -r",
                "branch -v", "branch -vv", "branch -av", "branch --list 'f*'", "branch --show-current",
                "branch --contains HEAD", "branch --merged main", "branch --no-merged main", "tag", "tag -l", "tag --list 'v*'",
                "symbolic-ref HEAD", "symbolic-ref --short HEAD", "stash list", "stash show", "worktree list",
                "stash show -p", "stash show --output-indicator-new=+", "worktree prune",
                f"worktree add --detach {wt} {sha}", f"worktree add --detach {wt}",
                f"worktree remove {wt}", f"worktree remove --force {wt}", "-c core.pager=cat log", "diff --output-indicator-new=+", "diff -- --output=x", f"-C {self.echt} status",
                "--version", "status && git log -1 | cat", "diff --stat"]
        for befehl in frei:
            with self.subTest(befehl=befehl):
                self.assertFrei(self.bash("git " + befehl, env={"PATH": "/nichtda"}))     # kein git-Aufruf nötig

    def test_dieselben_befehle_im_wegwerf_repo_frei(self):
        """Ein Fehlblock im Wegwerf-Repo hielte Prüfarbeit an, die nur dort probiert (Spec § 4.7)."""
        for befehl in ("git commit -m x", "git checkout -b x", "git stash", "git reset --hard", "git push o x",
                       "git branch -D x", "git worktree add -b x w", "git add a.txt", "git merge main", "git diff --output=x.patch"):
            with self.subTest(befehl=befehl):
                self.assertFrei(self.bash(befehl, cwd=self.wegwerf))
                self.assertFrei(self.bash(f"git -C {self.wegwerf} {befehl[4:]}"))      # Startverzeichnis ist das echte Repo
        self.assertFrei(self.bash(f"cd {self.wegwerf} && git commit -m x"))


class StartEnde(ReviewTestBasis):
    def pfade(self):
        return ('"$HOME/%s"' % MARKE_PY, "~/" + MARKE_PY, os.path.join(self.home, MARKE_PY))

    def befehle(self):
        for pfad in self.pfade():
            yield f"/usr/bin/python3 {pfad} ende {PRL} {SITZUNG}"
            yield f"/usr/bin/python3 {pfad} start {PRL} {SITZUNG} </dev/null"
            yield f"/usr/bin/python3 {pfad} start fix-findings {SITZUNG} </dev/null"
            yield f"/usr/bin/python3 {pfad} start auto-feature {SITZUNG} <<'NS_ARGUMENTE'\n/pfad/ff.md\nNS_ARGUMENTE"
        yield f"/usr/bin/python3 \"{self.home}/{MARKE_PY}\" ende {PRL} {SITZUNG}"
        yield marke.endbefehl(PRL, SITZUNG)
        yield marke.startbefehl("auto-feature", SITZUNG)

    def test_start_und_ende_frei_bei_unlesbarer_marke(self):
        """Mit kaputter Markendatei sperrte oder meldete der Hook sonst das Beenden des Laufs selbst."""
        with open(marken_pfad(self.home, SITZUNG, PRL), "w", encoding="utf-8") as datei:
            datei.write("{müll")
        for befehl in self.befehle():
            with self.subTest(befehl=befehl):
                self.assertFrei(self.bash(befehl))
        code, out, err = self.bash("ls")
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(json.loads(out)["systemMessage"].startswith("NS-HOOK: "), out)

    def test_angehaengtes_wird_geprueft(self):
        """Hinge an Start oder Ende eine zweite Zeile oder ein Operator, liefe sie ungeprüft mit."""
        ende = marke.endbefehl(PRL, SITZUNG)
        start = marke.startbefehl("auto-feature", SITZUNG)
        anhang = ("\ngit commit -m x", " && git commit -m x", "; git commit -m x", " || git commit -m x", " & git commit",
                  " $(git commit -m x)", " `git commit -m x`")
        # Hinter dem Heredoc-Begrenzer derselben Zeile ginge alles in den Heredoc (kein Befehl); nur eine neue Zeile läuft.
        faelle = [ende + zusatz for zusatz in anhang] + [start + anhang[0]]
        faelle += [f"{ende} > {self.echt}/b", f"{ende} </dev/null > {self.echt}/b", f"{ende} | tee {self.echt}/b",
                   f"{ende} </dev/null </dev/null && git commit -m x", f"{ende}  </dev/null; git commit",
                   # Das Argument ist selbst der Begrenzer: der Heredoc endet früh, die Folgezeile läuft als Befehl.
                   start.replace("<Pfad des Feature-Files>", "NS_ARGUMENTE\ngit commit -m x")]
        for befehl in faelle:
            with self.subTest(befehl=befehl):
                code, out, err = self.bash(befehl, env={"PATH": "/nichtda"})
                self.assertEqual((code, out), (2, ""), err)
                # Ein angehängtes git ist ohne git im PATH nicht prüfbar (NS-HOOK), eine Umleitung ein Verstoß.
                self.assertIn("NS-NURLESEN:" if f"> {self.echt}" in befehl or "tee" in befehl else "NS-HOOK: Prüfung fehlgeschlagen", err)


class BashFehler(ReviewTestBasis):
    def test_bash_fehler_nur_mit_regelwort_gesperrt(self):
        """Die Mischregel (Spec § 4.3 Punkt 7) kippte: ein kaputter Hook sperrte jedes `ls` oder ließe `git commit` durch."""
        kein_git = {"PATH": "/nichtda"}
        code, out, err = self.bash("git commit -m x", env=kein_git)
        self.assertEqual((code, out), (2, ""), err)
        self.assertIn("NS-HOOK: Prüfung fehlgeschlagen", err)
        self.assertIn(f"`{marke.endbefehl(PRL, SITZUNG)}`.", err)
        # Ohne Lauf (andere Session ohne Marke) ruft der Hook weder git noch eine Prüfung auf.
        self.assertFrei(self.bash("git commit -m x", env=kein_git, session_id="andere-sitzung"))
        # Nicht zerlegbar: nur mit Regelwort (git, gh, tee, sed, Umleitungsoperator) gesperrt.
        for befehl in ("git status 'x", "gh pr view 'x", "echo | tee 'x", "sed -i 'x", "echo 'x > y", "echo x >'y"):
            with self.subTest(befehl=befehl):
                code, out, err = self.bash(befehl)
                self.assertEqual((code, out), (2, ""), err)
                self.assertIn("NS-HOOK: Prüfung fehlgeschlagen", err)
                # Der Fehler liegt im Befehl, nicht im Hook: Ein geschlossenes Anführungszeichen geht durch. „Bleibt gesperrt“ wäre falsch.
                self.assertIn("Anführungszeichen schließen", err)
                self.assertNotIn("bleibt gesperrt", err)
        for befehl in ("echo 'x", "ls \"x", "echo 'digital", "echo 'Sedan"):
            with self.subTest(befehl=befehl):
                code, out, err = self.bash(befehl)
                self.assertEqual((code, err), (0, ""))
                self.assertTrue(json.loads(out)["systemMessage"].startswith("NS-HOOK: "), out)
        # Ein Befehl, der kein String ist, hat kein Regelwort.
        code, out, err = starte_haupt(PRL, "bash", self.ein(tool_input={"command": 12}), self.home, env=self.env)
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(json.loads(out)["systemMessage"].startswith("NS-HOOK: "), out)


class Gh(ReviewTestBasis):
    def test_gh_schreibende_aufrufe_gesperrt(self):
        """Der Reviewer mergte oder änderte PRs und Issues ohne Bitte (auch im Wegwerf-Repo: gh wirkt auf den Remote)."""
        faelle = ("gh pr merge 12", "gh pr edit 12", "gh pr close 12", "gh pr checkout 12", "gh issue create",
                  "gh api -X POST repos/o/r/issues", "gh api --method=PATCH repos/o/r", "gh api -XPUT repos/o/r",
                  "gh api --method DELETE repos/o/r", "gh api repos/o/r -f a=b", "gh api repos/o/r -F a=b",
                  "gh api repos/o/r -fa=b", "gh api repos/o/r --field a=b", "gh api repos/o/r --raw-field a=b",
                  "gh api repos/o/r --input f.json", "gh api -iX POST repos/o/r/issues", "gh api -iXPOST repos/o/r",
                  "gh api -if a=b repos/o/r", "gh api -H x -F a=b repos/o/r", "gh api -X GET -i -f a=b repos/o/r", "gh api -X GET repos/o/r -f a=b", "gh api -X $M repos/o/r",
                  "gh repo create x", "gh repo clone o/r", "gh auth login", "gh auth token", "gh release create v1",
                  "gh run rerun 5", "gh workflow run x", "gh extension exec x", "gh $UNGESETZT view 1", "gh pr $V 12",
                  "gh pr -R view merge 12",         # `-R` verbraucht `view`: gh führt `merge` aus
                  "gh pr view 12 && gh pr merge 12")
        for befehl in faelle:
            with self.subTest(befehl=befehl):
                self.assertNurlesen(self.bash(befehl), "gh ", "(command)")
                self.assertNurlesen(self.bash(befehl, cwd=self.wegwerf), "gh ")

    def test_gh_lesende_aufrufe_frei(self):
        """Ein Fehlblock auf Lesebefehle von gh (jeder Eintrag der Positivliste) hielte die Review an."""
        frei = ("pr view 12", "pr diff 12", "pr checks 12", "pr list", "pr status", "run view 5", "run list", "run watch 5",
                "issue view 1", "issue list", "repo view", "search prs x", "search code x", "auth status",
                "release view v1", "release list", "api repos/o/r/pulls/12", "api -X GET repos/o/r",
                "api --method get repos/o/r", "api --method=GET repos/o/r", "api -XGET repos/o/r", "api -i repos/o/r", "api -iX GET repos/o/r", "api -iXGET repos/o/r",
                "api -H -f repos/o/r", "api -q .x repos/o/r", "pr view 12 --json x",
                "pr view 12 -R o/r", "api repos/o/r --paginate -H 'a: b'", "--version", "", "pr view 12 > /dev/null")
        for befehl in frei:
            with self.subTest(befehl=befehl):
                self.assertFrei(self.bash(("gh " + befehl).strip()))

    def test_rueckfrage_fuer_review_und_kommentar(self):
        """Ohne Rückfrage postete der Reviewer Kommentare; sie dürfen nur auf Bitte des Users erscheinen."""
        for befehl in ("gh pr review 12 --comment", "gh pr comment 12", "gh pr review 12 --approve -b x",
                       "gh pr comment 12 -b x && gh pr view 12"):
            with self.subTest(befehl=befehl):
                code, out, err = self.bash(befehl)
                self.assertEqual((code, err), (0, ""))
                antwort = json.loads(out)
                self.assertEqual(list(antwort), ["hookSpecificOutput"])
                ausgabe = antwort["hookSpecificOutput"]
                self.assertEqual((ausgabe["hookEventName"], ausgabe["permissionDecision"]), ("PreToolUse", "ask"))
                self.assertEqual(sorted(ausgabe), ["hookEventName", "permissionDecision", "permissionDecisionReason"])
                grund = ausgabe["permissionDecisionReason"]
                self.assertTrue(grund.startswith("NS-NURLESEN: "), grund)
                self.assertIn(f"`{marke.endbefehl(PRL, SITZUNG)}`.", grund)

    def test_verstoss_geht_der_rueckfrage_vor(self):
        """Ein Befehl mit Verstoß und Rückfrage fragte den User nach dem Teil, der ohnehin gesperrt ist."""
        for befehl in ("gh pr comment 12 && git commit -m x", "git commit -m x; gh pr review 12 --comment",
                       "gh pr comment 12 && gh pr merge 12"):
            with self.subTest(befehl=befehl):
                self.assertNurlesen(self.bash(befehl))
