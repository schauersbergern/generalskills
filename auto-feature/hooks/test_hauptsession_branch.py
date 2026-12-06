"""Tests von `NS-BRANCH` (`auto-feature`, Modi `bash` und `worktree`, TF3-D3, Spec § 4.7), keine Mocks.

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'

Jeder Test startet `hauptsession.py auto-feature bash|worktree` als Kindprozess mit gesetzter Lauf-Marke. Fixture: echtes Repo
`echt` (per `NS_HOOK_ECHT` als echt eingestuft) mit bare-`origin`, lokalem Branch `vorhanden-f` (auch als `origin/vorhanden-f`) und `origin/r-f`; `wegwerf` ist
dasselbe Repo ohne Eintrag (Wegwerf-Repo unter dem System-Temp). Der Hook prüft den Namen im Befehl und fragt git nur nach dem
Repo und dem Branch `vorhanden-f`; kein Befehl der Tests wird ausgeführt.
"""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest

import marke
from hooktest_hilfe import git_roh, starte_haupt, echtes_repo, wegwerf_repo
from test_hauptsession_marke import SITZUNG
from test_hauptsession_rolle import RolleTestBasis

AF = "auto-feature"


class BranchTestBasis(RolleTestBasis):
    def setUp(self):
        super().setUp()
        self.laeuft(AF)
        self.aussen = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.aussen, ignore_errors=True)
        self.echt = echtes_repo(self.aussen)
        self.wegwerf = wegwerf_repo(self.aussen)
        origin = os.path.join(self.aussen, "origin.git")
        git_roh(self.aussen, "init", "-q", "--bare", "-b", "main", origin)
        git_roh(self.echt, "remote", "add", "origin", origin)
        git_roh(self.echt, "push", "-q", "-u", "origin", "main")
        git_roh(self.echt, "remote", "set-head", "origin", "main")
        git_roh(self.echt, "branch", "vorhanden-f")
        git_roh(self.echt, "push", "-q", "origin", "main:r-f")
        git_roh(self.echt, "push", "-q", "origin", "vorhanden-f")
        git_roh(self.echt, "fetch", "-q", "origin")
        self.env = {"NS_HOOK_ECHT": self.echt}

    def bash(self, befehl, cwd=None, **zusatz):
        eingabe = self.eingabe(cwd=cwd or self.echt, tool_input={"command": befehl}, **zusatz)
        return starte_haupt(AF, "bash", eingabe, self.home, env=self.env)

    def worktree(self, werkzeug):
        eingabe = self.eingabe(cwd=self.echt, tool_name="EnterWorktree", tool_input=werkzeug)
        return starte_haupt(AF, "worktree", eingabe, self.home, env=self.env)

    def assertBranch(self, ergebnis, *teile):
        err = self.assertGesperrt(ergebnis, "NS-BRANCH", *teile)
        self.assertIn(f"`{marke.endbefehl(AF, SITZUNG)}`.", err)           # der Ausweg mit dem Endbefehl
        return err


class BranchBash(BranchTestBasis):
    def test_branch_mit_f_blockt_beim_anlegen(self):
        """Ein Branch mit „-f“ im Namen entsteht, und ein lokaler Wrapper hielte spätere Pushes für Force; jede Form, die
        einen Branch anlegt, muss blocken, auch die aus `superpowers:using-git-worktrees` und der Name aus einer Variable."""
        for befehl in ("git checkout -b a-f", "git checkout -qb a-f", "git switch -c a-f", "git switch --orphan a-f",
                       "git worktree add -b a-f ../w", "git worktree add ../w2 -b a-f", "git worktree add ../neu-f",
                       "git branch a-f", "git branch -m alt a-f", "git branch --copy alt a-f", "git checkout -t origin/r-f",
                       'git checkout -b "$N"', "git checkout --orphan a-f", "git branch -v a-f", "git branch --verbose a-f",
                       "git branch -vv a-f", "git checkout -t refs/remotes/origin/r-f", "git checkout -t remotes/origin/r-f"):
            with self.subTest(befehl=befehl):
                self.assertBranch(self.bash(befehl))

    def test_ohne_anlage_oder_ohne_f_frei(self):
        """Ein Fehlblock auf den vorgeschriebenen Branch-Namen oder auf Lese-, Lösch- und Upstream-Befehle brächte den Lauf zum
        Stehen: ohne „-f“, ohne Anlage, ein vorhandener Branch (git checkt ihn aus), ein `<commit-ish>` (losgelöstes HEAD) und
        das Wegwerf-Repo."""
        for befehl in ("git checkout -b skills/abc", "git branch -d x-f", "git branch --unset-upstream x-f",
                       "git branch -u origin/x x-f", "git branch --list '*-f*'", "git worktree add ../w-f HEAD",
                       "git worktree add ../vorhanden-f", "git branch -v", "git branch -vv --list '*-f*'",
                       "git checkout -t origin/vorhanden-f", "git checkout -t remotes/mein-f/x"):
            with self.subTest(befehl=befehl):
                self.assertFrei(self.bash(befehl))
        with self.subTest(befehl="git checkout -b a-f im Wegwerf-Repo"):
            self.assertFrei(self.bash("git checkout -b a-f", cwd=self.wegwerf))

    def test_ort_bestimmt_die_ausnahme(self):
        """Die Wegwerf-Ausnahme gilt für das Repo, in dem der Befehl läuft (`-C`, `cd`), nicht für das Startverzeichnis."""
        self.assertFrei(self.bash(f"git -C {self.wegwerf} checkout -b a-f"))
        self.assertBranch(self.bash(f"git -C {self.echt} checkout -b a-f", cwd=self.wegwerf))
        self.assertBranch(self.bash(f"cd {self.echt} && git switch -c a-f", cwd=self.wegwerf))

    def test_optionsformen_mit_angehaengtem_wert(self):
        """`-ba-f`, `--orphan=a-f` und `-fb a-f` legen denselben Branch an wie die getrennten Formen; ein Wert, der als
        Positionsangabe gelesen würde, ließe sie durch."""
        for befehl in ("git checkout -ba-f", "git switch --create=a-f", "git switch --orphan=a-f", "git checkout -fb a-f",
                       "git branch --force a-f", "git checkout --track=direct origin/r-f", "git worktree add --orphan ../o-f",
                       "git branch -f a-f main", "git branch -t a-f origin/main", "git worktree add -B a-f ../w3"):
            with self.subTest(befehl=befehl):
                self.assertBranch(self.bash(befehl))

    def test_detach_legt_keinen_branch_an(self):
        """`worktree add --detach <pfad>` (der Prüf-Worktree der Reviewer) legt keinen Branch an, auch wenn der Ordnername „-f“
        enthält; ein Fehlblock sperrte jeden solchen Worktree."""
        for befehl in ("git worktree add --detach ../w-f", "git worktree add -d ../w-f", "git worktree add ../w-f --detach"):
            with self.subTest(befehl=befehl):
                self.assertFrei(self.bash(befehl))

    def test_abgekuerzte_langoptionen(self):
        """git nimmt jeden eindeutigen Anfang einer Langoption (`--orph`, `--cre`, `--mov`): ein Hook, der nur die volle Form
        kennt, ließe `git checkout --orph a-f` durch; umgekehrt wäre `--del a-f` ein Löschen des Branchs und `--det ../w-f` der
        Prüf-Worktree der Reviewer, beides kein Anlegen."""
        for befehl in ("git checkout --orph a-f", "git switch --cre a-f", "git switch --cr=a-f",
                       "git switch --force-c a-f", "git switch --orph a-f", "git branch --mov alt a-f", "git branch --cop alt a-f",
                       "git branch --verb a-f", "git worktree add --orph ../o-f"):
            with self.subTest(blockt=befehl):
                self.assertBranch(self.bash(befehl))
        for befehl in ("git branch --del a-f", "git branch --lis a-f", "git worktree add --det ../w-f",
                       "git worktree add --det --reas x ../w-f"):
            with self.subTest(frei=befehl):
                self.assertFrei(self.bash(befehl))

    def test_brace_expansion_im_namen_blockt(self):
        """`git checkout -b feat{-,x}f` legt für die Shell `feat-f` an: der Name steht nicht wörtlich im Befehl, also ist er wie
        eine Variable nicht bestimmbar. Eine Klammerliste an anderer Stelle (Startpunkt) betrifft den Namen nicht."""
        for befehl in ("git checkout -b feat{-,x}f", "git switch -c {x,y}", "git branch feat{-,}f", "git branch -m alt x{-,y}f",
                       "git checkout -b feat{1..3}"):
            with self.subTest(blockt=befehl):
                err = self.assertBranch(self.bash(befehl), "nicht bestimmbarem Namen")
                self.assertIn("Klammerliste", err)
        self.assertFrei(self.bash("git checkout -b ok-1 origin/{main,x}"))
        err = self.assertBranch(self.bash("git worktree add ../w{-,x}f"), "Pfad")
        self.assertIn("Klammerliste", err)

    def test_worktree_pfad_unbestimmbar_nennt_den_pfad(self):
        """Bei `git worktree add <pfad>` ergibt sich der Name des Branchs aus dem Pfad: die Meldung muss den Pfad nennen und `-b`
        als Ausweg, sonst sucht der Aufrufer einen Branch-Namen, den er nie angegeben hat."""
        err = self.assertBranch(self.bash('git worktree add "$P"'), "Pfad", "-b <name>")
        self.assertNotIn("Branch mit nicht bestimmbarem Namen", err)
        self.assertBranch(self.bash('git worktree add -b "$N" ../w'), "Branch mit nicht bestimmbarem Namen")


class BranchEnterWorktree(BranchTestBasis):
    def test_enterworktree(self):
        """`EnterWorktree` legt `worktree-<name>` an: Namen, die mit „f“ beginnen, enthalten „-f“; ohne `name` wählt das
        Werkzeug einen Zufallsnamen, der „-f“ enthalten kann; ein vorhandener Worktree (`path`) legt nichts an."""
        self.assertBranch(self.worktree({"name": "fx"}), "worktree-fx", "`name` angeben", "mit „f“ beginnt")
        self.assertFrei(self.worktree({"name": "abc"}))
        self.assertFrei(self.worktree({"path": "/x/y-f"}))
        self.assertBranch(self.worktree({}), "`name` angeben")


if __name__ == "__main__":
    unittest.main()
