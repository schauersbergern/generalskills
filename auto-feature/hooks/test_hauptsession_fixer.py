"""Tests von `NS-PROBE`, `NS-PUSH`, `NS-BASIS`, `NS-MERGE` (`fix-findings`, Spec § 4.8, TF2-D5) und `NS-ANSAGE`
(`feature-file`, Spec § 4.9, TF2-D6), keine Mocks.

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'

Jeder Test startet `hauptsession.py fix-findings|feature-file bash` als Kindprozess mit gesetzter Lauf-Marke. Fixture:
echtes Repo `echt` (per `NS_HOOK_ECHT` als echt eingestuft) mit bare-`origin`, `refs/remotes/origin/HEAD` -> `main`, PR-Branch
`feat` (ausgecheckt, `b.txt` zusätzlich); `wegwerf` ist dasselbe Repo ohne Eintrag (Wegwerf-Repo unter dem System-Temp).
Der Hook liest den Zustand mit echtem git (Status, Branch, `origin/HEAD`); ob eine Änderung vorliegt, bestimmt der Test mit
einer Datei im Fixture, nicht mit einem Mock.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import tempfile
import time
import unittest

import marke
from hooktest_hilfe import GIT, git_roh, starte_haupt, echtes_repo, wegwerf_repo
from test_hauptsession_marke import SITZUNG
from test_hauptsession_rolle import RolleTestBasis

FIX, FF = "fix-findings", "feature-file"


class FixerTestBasis(RolleTestBasis):
    SKILL = FIX

    def setUp(self):
        super().setUp()
        self.laeuft(self.SKILL)
        self.aussen = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.aussen, ignore_errors=True)
        self.echt = echtes_repo(self.aussen)
        self.wegwerf = wegwerf_repo(self.aussen)
        self.origin = os.path.join(self.aussen, "origin.git")
        git_roh(self.aussen, "init", "-q", "--bare", "-b", "main", self.origin)
        self.git("remote", "add", "origin", self.origin)
        self.git("push", "-q", "-u", "origin", "main")
        self.git("remote", "set-head", "origin", "main")
        self.git("checkout", "-q", "-b", "feat")
        self.schreibe("b.txt", "b\n")
        self.git("add", "b.txt")
        self.git("commit", "-q", "-m", "feat")
        self.git("push", "-q", "-u", "origin", "feat")
        self.env = {"NS_HOOK_ECHT": self.echt}

    def git(self, *args, cwd=None):
        return git_roh(cwd or self.echt, *args)

    def schreibe(self, name, inhalt, cwd=None):
        with open(os.path.join(cwd or self.echt, name), "w", encoding="utf-8") as datei:
            datei.write(inhalt)

    def sha(self, rev="feat"):
        return self.git("rev-parse", rev).strip()

    def bash(self, befehl, cwd=None, env=None, **zusatz):
        eingabe = self.eingabe(cwd=cwd or self.echt, tool_input={"command": befehl}, **zusatz)
        return starte_haupt(self.SKILL, "bash", eingabe, self.home, env=dict(self.env, **(env or {})))

    def assertRegel(self, ergebnis, regel, *teile):
        err = self.assertGesperrt(ergebnis, regel, *teile)
        self.assertIn(f"`{marke.endbefehl(self.SKILL, SITZUNG)}`.", err)          # der Ausweg mit dem Endbefehl
        return err

    def assertFrage(self, ergebnis, regel, *teile):
        code, out, err = ergebnis
        self.assertEqual((code, err), (0, ""))
        antwort = json.loads(out)
        self.assertEqual(list(antwort), ["hookSpecificOutput"])
        ausgabe = antwort["hookSpecificOutput"]
        self.assertEqual(sorted(ausgabe), ["hookEventName", "permissionDecision", "permissionDecisionReason"])
        self.assertEqual((ausgabe["hookEventName"], ausgabe["permissionDecision"]), ("PreToolUse", "ask"))
        grund = ausgabe["permissionDecisionReason"]
        self.assertTrue(grund.startswith(regel + ": "), grund)
        for teil in teile:
            self.assertIn(teil, grund)
        self.assertIn(f"`{marke.endbefehl(self.SKILL, SITZUNG)}`.", grund)
        return grund


class Probe(FixerTestBasis):
    # Aufrufe, die eine geänderte `a.txt` verlören (Spec § 4.8 und E11); `git clean` und die Fälle mit `feat` stehen unten.
    VERLUST = ("git checkout -- a.txt", "git checkout a.txt", "git checkout HEAD -- .", "git restore a.txt",
               "git restore --source HEAD a.txt", "git reset --hard", "git checkout -f feat", "git stash",
               "git checkout feat -- a.txt", "git checkout HEAD a.txt", "git checkout --force feat", "git checkout -fq feat",
               "git restore --staged --worktree a.txt", "git restore -s HEAD a.txt", "git reset --hard HEAD~1",
               "git reset --merge", "git reset --keep", "git stash push -m x", "git stash save x", "git stash -u",
               "git switch -f feat", "git switch --discard-changes feat",
               "git status && git checkout -- a.txt", "echo x; git restore a.txt")

    def test_ruecknahme_bei_aenderung_gesperrt(self):
        """Eine Probe-Rücknahme löschte den uncommitteten Fix mit (so geschehen im Bundle-Lauf Passwort-Login)."""
        self.schreibe("a.txt", "fix\n")
        for befehl in self.VERLUST:
            with self.subTest(befehl=befehl):
                self.assertRegel(self.bash(befehl), "NS-PROBE", "uncommittete Änderungen", "a.txt", "von Hand")
        # `-C` und `cd` bestimmen das Repo, nicht das Startverzeichnis; ein gescheitertes `cd` lässt den Befehl im alten laufen.
        self.assertRegel(self.bash(f"git -C {self.echt} restore a.txt", cwd=self.wegwerf), "NS-PROBE")
        self.assertRegel(self.bash(f"cd {self.echt} && git restore a.txt", cwd=self.wegwerf), "NS-PROBE")
        self.assertRegel(self.bash(f"cd {self.wegwerf}/fehlt; git restore a.txt"), "NS-PROBE", "scheitert")
        # Ein Pfad aus einer ungesetzten Variable lässt sich nicht an git geben: dann gilt das ganze Repo.
        for befehl in ('git checkout -- "$UNGESETZT"', 'git restore "$UNGESETZT"'):
            with self.subTest(befehl=befehl):
                self.assertRegel(self.bash(befehl), "NS-PROBE", "a.txt")
        # Die Shell zerlegt Klammerlisten vor dem Aufruf (`a.{txt,md}` → `a.txt a.md`): git bekäme sonst den Namen mit Klammern,
        # fände keine Änderung und ließe die Rücknahme durch. Eine Zahlenfolge lässt sich nicht bestimmen: dann gilt das Repo.
        for befehl in ("git checkout -- a.{txt,md}", "git checkout a.{txt,md}", "git restore {a,b}.txt", "git restore -- b.txt a.{md,txt}",
                       "git restore f{1..2}.txt", "git checkout -- {x,{a,y}}.txt"):
            with self.subTest(klammern=befehl):
                self.assertRegel(self.bash(befehl), "NS-PROBE", "a.txt")
        # `git clean` zählt nur Unversioniertes: erst mit einer unversionierten Datei gesperrt.
        self.schreibe("neu.txt", "n\n")
        for befehl in ("git clean -fd", "git clean -f", "git clean -fdx", "git clean --force -d", "git clean -d -f",
                       'git clean -fd "$UNGESETZT"', "git clean -fd -e '*.log'", "git clean -fd neu.{txt,md}"):
            with self.subTest(befehl=befehl):
                self.assertRegel(self.bash(befehl), "NS-PROBE", "neu.txt")

    def test_ohne_aenderung_oder_nur_index_frei(self):
        """Ein Fehlblock auf Rücknahmen ohne Verlust hielte den Fixer an (sauberer Baum, Änderung nur woanders, Index)."""
        for befehl in self.VERLUST + ("git clean -fd", "git clean -f", 'git checkout -- "$UNGESETZT"', 'git restore "$UNGESETZT"',
                                      'git checkout "$UNGESETZT"', 'git clean -fd "$UNGESETZT"'):
            with self.subTest(sauber=befehl):
                self.assertFrei(self.bash(befehl))
        # Geändert ist nur `b.txt`: die Pfad-Formen berühren `a.txt` nicht, die Repo-weiten Formen schon.
        self.schreibe("b.txt", "fix\n")
        for befehl in ("git checkout -- a.txt", "git checkout a.txt", "git restore a.txt", "git restore --source HEAD a.txt",
                       "git checkout HEAD -- a.txt", "git checkout -- a.{txt,md}", "git restore a.{md,txt}"):
            with self.subTest(andere_datei=befehl):
                self.assertFrei(self.bash(befehl))
        self.assertRegel(self.bash("git reset --hard"), "NS-PROBE", "b.txt")
        # Geändert ist `a.txt`: der Index allein, Lesen, Branch-Wechsel und Neuanlage verlieren nichts.
        self.git("checkout", "-q", "b.txt")
        self.schreibe("a.txt", "fix\n")
        frei = ("git restore --staged a.txt", "git stash list", "git stash show", "git stash pop", "git stash apply",
                "git stash drop", "git reset a.txt", "git reset HEAD -- a.txt", "git reset --soft HEAD~1", "git reset -q",
                "git checkout feat", "git switch feat", "git checkout -b tmp origin/feat", "git switch -c tmp origin/feat",
                "git checkout -B tmp", "git status", "git diff")
        for befehl in frei:
            with self.subTest(aenderung=befehl):
                self.assertFrei(self.bash(befehl))
        # Die Änderung an `a.txt` allein verliert `git clean` nicht; mit einer unversionierten Datei gilt Probelauf, Pfadgrenze.
        self.assertFrei(self.bash("git clean -fd"))
        self.schreibe("neu.txt", "n\n")
        for befehl in ("git clean -n", "git clean -nd", "git clean -n -f", "git clean --dry-run -f", "git clean -fd sub",
                       "git clean -fd -- sub", "git clean -d", "git clean -fd sub.{a,b}"):
            with self.subTest(unversioniert=befehl):
                self.assertFrei(self.bash(befehl))
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "alles")
        self.assertFrei(self.bash("git clean -fd"))

    def test_branch_mit_namen_eines_geaenderten_pfads_frei(self):
        """`git checkout docs` wechselt auf den Branch `docs`, auch wenn `docs/` uncommittete Änderungen hat (git löst ein Argument
        ohne `--` zuerst als Branch auf); ein Fehlblock hielte den Fixer beim Branch-Wechsel an."""
        os.makedirs(os.path.join(self.echt, "docs"))
        self.schreibe("docs/x.md", "x\n")
        self.git("add", "docs")
        self.git("commit", "-q", "-m", "docs")
        self.git("branch", "docs")
        self.schreibe("docs/x.md", "fix\n")
        for befehl in ("git checkout docs", "git checkout -b neu docs", "git checkout -q docs"):
            with self.subTest(frei=befehl):
                self.assertFrei(self.bash(befehl))
        # Ein Tag oder Commit gleichen Namens löst git ebenfalls zuerst als Ref auf (Detach, nichts verworfen; Review R2-4).
        self.git("tag", "a.txt")
        self.schreibe("a.txt", "fix\n")
        for befehl in ("git checkout a.txt", "git checkout -b neu a.txt", f"git checkout {self.sha()[:12]}"):
            with self.subTest(frei=befehl):
                self.assertFrei(self.bash(befehl))
        # Nur das erste Argument ist ein Ref, jedes weitere ein Pfad: `git checkout HEAD a.txt` stellt `a.txt` aus HEAD wieder her
        # und verwirft die Änderung, auch wenn `a.txt` zugleich ein Tag ist (Review R3-2).
        for befehl in ("git checkout HEAD a.txt", "git checkout feat a.txt", "git checkout HEAD~1 a.txt",
                       "git checkout feat a.txt b.txt", "git checkout HEAD a.{txt,md}"):
            with self.subTest(gesperrt=befehl):
                self.assertRegel(self.bash(befehl), "NS-PROBE", "a.txt")
        # `-b`, `-B` und `--orphan` nehmen keine Pfade, nur einen Start-Ref: nichts geht verloren.
        for befehl in ("git checkout -b neu a.txt", "git checkout -B neu HEAD", "git checkout -bq neu feat",
                       "git checkout --orphan neu a.txt"):
            with self.subTest(frei=befehl):
                self.assertFrei(self.bash(befehl))
        # Mit `--` ist es ein Pfad, und neben dem Branch bleibt ein weiterer Pfad ein Pfad.
        for befehl in ("git checkout -- docs", "git checkout docs -- docs/x.md", "git checkout docs docs/x.md"):
            with self.subTest(gesperrt=befehl):
                self.assertRegel(self.bash(befehl), "NS-PROBE", "docs/x.md")

    def test_unversioniertes_und_ignoriertes(self):
        """Reset, Stash, `checkout -f` und `clean` lassen nicht Gemeintes liegen: ein Fehlblock auf Unversioniertem hielte den
        Fixer an, ein Durchlass bei `stash -u`, `clean -x` verlöre es."""
        self.schreibe(".gitignore", "*.log\n")
        self.git("add", ".gitignore")
        self.git("commit", "-q", "-m", "ignore")
        self.schreibe("neu.txt", "n\n")
        # Nur eine unversionierte Datei: diese Befehle fassen sie nicht an (auch nicht die Pfadformen).
        for befehl in ("git reset --hard", "git stash", "git stash push -m x", "git stash save x", "git checkout -f feat",
                       "git switch -f feat", "git switch --discard-changes feat", "git checkout -- .", "git restore .",
                       "git checkout neu.txt", "git clean -fdX", "git reset --merge"):
            with self.subTest(unversioniert_frei=befehl):
                self.assertFrei(self.bash(befehl))
        # `stash -u` nimmt sie mit, `-a` auch; ein Stash im Reflog ist kein Verlust, aber kein Schritt von `fix-findings`.
        for befehl in ("git stash -u", "git stash --include-untracked", "git stash push -u -m x", "git stash -ku",
                       "git stash -a", "git stash --all", "git stash save -u x"):
            with self.subTest(unversioniert_gesperrt=befehl):
                self.assertRegel(self.bash(befehl), "NS-PROBE", "neu.txt")
        # Eine Repo-Config, die Unversioniertes ausblendet, schaltet den Check von `clean` nicht ab.
        self.git("config", "status.showUntrackedFiles", "no")
        self.assertRegel(self.bash("git clean -fd"), "NS-PROBE", "neu.txt")
        self.git("config", "--unset", "status.showUntrackedFiles")
        # Nur eine ignorierte Datei: `clean -fd` und `stash -u` lassen sie liegen, `clean -x|-X` und `stash -a` nicht.
        os.remove(os.path.join(self.echt, "neu.txt"))
        self.schreibe("ign.log", "i\n")
        for befehl in ("git clean -fd", "git stash -u", "git reset --hard", "git stash"):
            with self.subTest(ignoriert_frei=befehl):
                self.assertFrei(self.bash(befehl))
        for befehl in ("git clean -fdx", "git clean -fdX", "git clean -xfd", "git clean -fd -x", "git clean -fd -X",
                       "git stash -a", "git stash --all"):
            with self.subTest(ignoriert_gesperrt=befehl):
                self.assertRegel(self.bash(befehl), "NS-PROBE", "ign.log")

    def test_git_dir_work_tree_und_git_dir_variable_bestimmen_das_repo(self):
        """`--git-dir`/`--work-tree`/`GIT_DIR` treffen vom Wegwerf-Cwd aus das echte Repo: ohne ihre Weitergabe an Repo-Art und
        Statusabfrage ginge ein `reset --hard` dort durch; ein Wegwerf-Repo daneben bliebe vom echten Cwd aus gesperrt."""
        self.schreibe("a.txt", "fix\n")
        e, w = self.echt, self.wegwerf
        for befehl in (f"git --git-dir={e}/.git --work-tree={e} reset --hard",
                       f"git --git-dir {e}/.git --work-tree {e} reset --hard",
                       f"GIT_DIR={e}/.git GIT_WORK_TREE={e} git reset --hard",
                       f"export GIT_DIR={e}/.git GIT_WORK_TREE={e}; git reset --hard"):
            with self.subTest(echt_vom_wegwerf_aus=befehl):
                self.assertRegel(self.bash(befehl, cwd=w), "NS-PROBE", "a.txt")
        for befehl in (f"git --git-dir={w}/.git --work-tree={w} reset --hard",
                       f"GIT_DIR={w}/.git GIT_WORK_TREE={w} git reset --hard"):
            with self.subTest(wegwerf_vom_echten_aus=befehl):
                self.assertFrei(self.bash(befehl, cwd=e))

    def test_kurzoption_mit_wert_im_buendel(self):
        """Hinter `stash -m`, `clean -e` steht in einem Bündel der Wert (`-mfixau`, `-exX`): als Buchstaben gelesen sperrte es
        bei Ignoriertem oder Unversioniertem fälschlich (Fehlblock), ein `n` im Wert (`-e.env`) hielte es für einen
        Probelauf und der Wert hinter `-fde` zählte als Pfad statt als Muster (beides Durchlass)."""
        self.schreibe(".gitignore", "*.log\n")
        self.git("add", ".gitignore")
        self.git("commit", "-q", "-m", "ignore")
        self.schreibe("neu.txt", "n\n")
        # Nur eine unversionierte Datei: das `u` in der Nachricht macht aus `stash -m` kein `stash -u`; ohne `-f` räumt
        # `clean` nichts auf (git verweigert), auch wenn der Wert ein `f` trägt.
        for befehl in ("git stash -mfixu", "git stash -m'fix auth'", "git stash push -mfixu", "git clean -d -efoo"):
            with self.subTest(frei=befehl):
                self.assertFrei(self.bash(befehl))
        # Der Wert ist kein Pfad und kein `n`: diese Aufrufe räumen `neu.txt` ab.
        for befehl in ("git clean -fd -e.env", "git clean -fd -en", "git clean -fde '*.log'", "git clean -fd -e '*.log'",
                       "git clean -fd --exclude '*.log'", "git clean -fd -exX -e y"):
            with self.subTest(gesperrt=befehl):
                self.assertRegel(self.bash(befehl), "NS-PROBE", "neu.txt")
        # Nur eine ignorierte Datei: `-a`/`-x`/`-X` im Wert sind keine Optionen, davor stehende bleiben es.
        os.remove(os.path.join(self.echt, "neu.txt"))
        self.schreibe("ign.log", "i\n")
        for befehl in ("git stash -mfixau", "git stash -m'fix auth'", "git stash push -mfixa", "git clean -fd -exX",
                       "git clean -fd -eX", "git clean -fd -ex"):
            with self.subTest(ignoriert_frei=befehl):
                self.assertFrei(self.bash(befehl))
        for befehl in ("git stash -amfix", "git stash -a -m x", "git clean -fXe x", "git clean -fx -e y",
                       "git clean -Xfd -eb"):
            with self.subTest(ignoriert_gesperrt=befehl):
                self.assertRegel(self.bash(befehl), "NS-PROBE", "ign.log")

    def test_wegwerf_repo_frei(self):
        """Im Wegwerf-Repo geht beim Rücksetzen nichts Echtes verloren; ein Fehlblock hielte Prüfarbeit an."""
        self.schreibe("a.txt", "probe\n", cwd=self.wegwerf)
        self.schreibe("neu.txt", "n\n", cwd=self.wegwerf)
        for befehl in ("git restore a.txt", "git checkout -- a.txt", "git reset --hard", "git stash", "git clean -fd"):
            with self.subTest(befehl=befehl):
                self.assertFrei(self.bash(befehl, cwd=self.wegwerf))
                self.assertFrei(self.bash(f"git -C {self.wegwerf} {befehl[4:]}"))      # Startverzeichnis ist das echte Repo

    def spion(self, status, bei="*status*"):
        """Ein `git` im PATH, das bei Aufrufen nach dem Muster `bei` den Shell-Befehl `status` ausführt und sonst das echte git
        (Repo-Art und Filter laufen durch)."""
        verz = os.path.join(self.aussen, "spion")
        os.makedirs(verz, exist_ok=True)
        skript = os.path.join(verz, "git")
        with open(skript, "w", encoding="utf-8") as datei:
            datei.write(f'#!/bin/sh\ncase "$*" in {bei}) {status};; esac\nexec {GIT} "$@"\n')
        os.chmod(skript, os.stat(skript).st_mode | stat.S_IXUSR)
        return {"PATH": verz + os.pathsep + os.environ["PATH"]}

    def test_git_timeout_blockt(self):
        """Ein Timeout oder Fehler von `git status` ließe die Rücknahme durch (kein Befund = sauberer Baum); der Hook sperrt."""
        self.schreibe("a.txt", "fix\n")
        start = time.monotonic()
        err = self.assertRegel(self.bash("git restore a.txt", env=self.spion("exec sleep 60")), "NS-HOOK")
        self.assertIn("Prüfung fehlgeschlagen (git nicht rechtzeitig fertig)", err)
        self.assertIn("Versuche ihn noch einmal", err)              # ein Timeout kann beim nächsten Mal ausbleiben
        self.assertLess(time.monotonic() - start, 20)
        err = self.assertRegel(self.bash("git restore a.txt", env=self.spion('echo "fatal: kaputt" >&2; exit 128')), "NS-HOOK")
        self.assertIn("Prüfung fehlgeschlagen (git status in", err)
        self.assertIn("bleibt gesperrt", err)                       # ein Fehler von git bleibt beim Wiederholen derselbe

    def test_aufrufe_ohne_regel_brauchen_kein_git(self):
        """Lesende Aufrufe und der normale Push berühren die Regeln nicht; ein hängendes oder kaputtes git bei der Repo-Art
        sperrte sie sonst mit `NS-HOOK`, obwohl nichts zu prüfen ist."""
        env = self.spion("exit 99", bei="*")
        for befehl in ("git log -1", "git status", "git diff", "git push", "git push origin feat", "git fetch",
                       f"git -C {self.echt} log"):
            with self.subTest(befehl=befehl):
                self.assertFrei(self.bash(befehl, env=env))
        self.assertRegel(self.bash("git restore a.txt", env=env), "NS-HOOK")      # Kontrolle: mit Regel braucht der Hook git

    def test_unbestimmtes_repo_gesperrt(self):
        """Ein Verzeichnis, das sich nicht bestimmen lässt, ließe `git -C "$X" restore` durch: ob etwas verloren ginge, ist offen."""
        self.schreibe("a.txt", "fix\n")
        for regel, befehl in (("NS-PROBE", 'git -C "$UNGESETZT" restore a.txt'), ("NS-PROBE", 'git -C "$UNGESETZT" reset --hard'),
                              ("NS-PUSH", 'git -C "$UNGESETZT" push --force'), ("NS-BASIS", 'git -C "$UNGESETZT" commit -m x'),
                              ("NS-PROBE", 'cd "$UNGESETZT" && git stash')):
            with self.subTest(befehl=befehl):
                self.assertRegel(self.bash(befehl), regel, "nicht bestimmbar", "git -C <absoluter Pfad>",
                                 'd=$(mktemp -d) && cd "$d" || exit 1')
        for befehl in ('git -C "$UNGESETZT" status', 'git -C "$UNGESETZT" push', 'git -C "$UNGESETZT" checkout "$ZWEIG"'):
            with self.subTest(frei=befehl):
                self.assertFrei(self.bash(befehl))


class Push(FixerTestBasis):
    def test_force_push_gesperrt(self):
        """Ein Force-Push überschriebe Commits, die ein anderer auf den PR-Branch gepusht hat."""
        for befehl in ("git push -f", "git push --force", "git push --force-with-lease", "git push --force-with-lease=feat:abc",
                       "git push --force-if-includes", "git push origin +feat", "git push origin +feat:feat",
                       "git push -fu origin feat", "git push origin feat -f", "git push origin feat --force",
                       "git push origin HEAD:feat --force-with-lease=feat", "git add . && git push --force",
                       "git push -fofoo origin feat"):
            with self.subTest(befehl=befehl):
                self.assertRegel(self.bash(befehl), "NS-PUSH", "überschrieb", "normaler `git push`")
        self.assertRegel(self.bash(f"git -C {self.echt} push -f", cwd=self.wegwerf), "NS-PUSH")
        # `--git-dir` und `GIT_DIR` bestimmen das Repo wie `-C`; im Wegwerf-Repo daneben (Cwd echt) ist Force frei.
        for befehl in (f"git --git-dir={self.echt}/.git push -f", f"git --git-dir {self.echt}/.git push -f",
                       f"GIT_DIR={self.echt}/.git git push -f", f"export GIT_DIR={self.echt}/.git; git push --force"):
            with self.subTest(befehl=befehl):
                self.assertRegel(self.bash(befehl, cwd=self.wegwerf), "NS-PUSH", "überschrieb")
        for befehl in (f"git --git-dir={self.wegwerf}/.git push -f", f"GIT_DIR={self.wegwerf}/.git git push -f"):
            with self.subTest(wegwerf=befehl):
                self.assertFrei(self.bash(befehl))

    def test_normaler_push_und_wegwerf_frei(self):
        """Ein Fehlblock auf dem normalen Push hielte jede Lieferung an; im Wegwerf-Repo trifft Force nichts Fremdes."""
        for befehl in ("git push", "git push origin feat", "git push -u origin feat", "git push origin tmp:feat",
                       "git push --follow-tags origin feat", "git push -o ci.skip origin feat", "git push -n origin feat",
                       "git push --dry-run -u origin feat", "git push -ofoo origin feat",
                       "git push -uofoo origin feat"):
            with self.subTest(befehl=befehl):
                self.assertFrei(self.bash(befehl))
        for befehl in ("git push -f", "git push --force-with-lease origin x", "git push origin +x"):
            with self.subTest(wegwerf=befehl):
                self.assertFrei(self.bash(befehl, cwd=self.wegwerf))


class Basis(FixerTestBasis):
    def test_commit_auf_default_branch_gesperrt(self):
        """Ein Fix-Commit auf `main` landete am PR vorbei auf dem Default-Branch."""
        sha = self.sha("feat")
        self.git("checkout", "-q", "main")
        befehle = ("git commit -m x", "git merge feat", f"git cherry-pick {sha}", f"git revert {sha}", "git am p.patch",
                   "git commit --amend --no-edit", "git status && git commit -am x", f"git -C {self.echt} commit -m x")
        for befehl in befehle:
            with self.subTest(befehl=befehl):
                self.assertRegel(self.bash(befehl, cwd=self.echt if "-C" not in befehl else self.wegwerf), "NS-BASIS",
                                 "Default-Branch main", "PR-Branch wechseln")
        # Ohne `origin/HEAD` gilt das lokale `main`.
        self.git("remote", "set-head", "origin", "-d")
        for befehl in befehle[:5]:
            with self.subTest(ohne_origin_head=befehl):
                self.assertRegel(self.bash(befehl), "NS-BASIS", "Default-Branch main")
        # Wegwerf-Repo auf `main`: frei.
        self.assertFrei(self.bash("git commit -m x", cwd=self.wegwerf))
        # Ohne `origin/HEAD` und ohne lokales `main` gilt `master`.
        self.git("branch", "-m", "main", "master")
        self.assertRegel(self.bash("git commit -m x"), "NS-BASIS", "Default-Branch master")
        self.git("checkout", "-q", "feat")
        self.assertFrei(self.bash("git commit -m x"))

    def test_cd_in_neues_verzeichnis_wird_im_vorfahren_geprueft(self):
        """`mkdir -p sub && cd sub && git commit` startete git in einem fehlenden Verzeichnis: NS-HOOK statt Regeltreffer oder Freigabe."""
        befehl = "mkdir -p sub && cd sub && git commit -m y"
        self.assertFrei(self.bash(befehl))                                  # auf `feat`
        self.git("checkout", "-q", "main")
        self.assertRegel(self.bash(befehl), "NS-BASIS", "Default-Branch main")

    def test_default_branch_folgt_origin_head(self):
        """Ein hartkodiertes `main` sperrte den PR-Branch-Default `develop` nicht und sperrte `main` fälschlich."""
        self.git("push", "-q", "origin", "main:develop")
        self.git("fetch", "-q", "origin")
        self.git("remote", "set-head", "origin", "develop")
        self.git("checkout", "-q", "-b", "develop", "origin/develop")
        self.assertRegel(self.bash("git commit -m x"), "NS-BASIS", "Default-Branch develop")
        self.git("checkout", "-q", "main")
        self.assertFrei(self.bash("git commit -m x"))
        self.git("checkout", "-q", "--detach", "develop")           # losgelöstes HEAD ist auf keinem Branch
        self.assertFrei(self.bash("git commit -m x"))


class BranchArbeit(FixerTestBasis):
    def test_arbeit_auf_dem_pr_branch_frei(self):
        """Ein Fehlblock auf den Schritten von `fix-findings` (Spec § 4.8 „Frei“) hielte die Arbeit am PR an."""
        self.schreibe("a.txt", "fix\n")                             # ein Branch-Wechsel mit geändertem Baum bleibt frei
        for befehl in ("git commit -m x", "git commit -am x", "git pull --ff-only", "git push", "git checkout feat",
                       "git switch feat", "git checkout -b tmp origin/feat", "git push origin tmp:feat",
                       "git merge origin/main", "git merge --ff-only origin/main", "git worktree add -b x ../w origin/feat",
                       "git fetch --prune origin", "git add a.txt", "git cherry-pick --abort", "git log origin/main..HEAD"):
            with self.subTest(befehl=befehl):
                self.assertFrei(self.bash(befehl))


class Merge(FixerTestBasis):
    def test_pr_merge_fragt_nach(self):
        """Ohne Rückfrage mergte der Fixer von sich aus; „mergen“ bestimmt allein der User."""
        for befehl in ("gh pr merge 12 --squash", "gh pr merge", "gh pr -R o/r merge 12", "gh pr --repo o/r merge 12",
                       "gh pr view 12 && gh pr merge 12 --squash", "gh pr $UNGESETZT 12"):
            with self.subTest(befehl=befehl):
                self.assertFrage(self.bash(befehl), "NS-MERGE", "merge")
        # Wegwerf-Repo oder nicht: gh wirkt auf den Remote.
        self.assertFrage(self.bash("gh pr merge 12", cwd=self.wegwerf), "NS-MERGE")
        for befehl in ("gh pr view 12", "gh pr checks 12", "gh pr comment 12 -b merge", "gh pr -R o/r view 12",
                       "gh repo view", "gh pr create", "gh api repos/o/r/pulls/12/merge"):
            with self.subTest(frei=befehl):
                self.assertFrei(self.bash(befehl))


class Ansage(FixerTestBasis):
    SKILL = FF

    def test_commit_push_und_pr_fragen_nach(self):
        """Ohne Rückfrage committete oder pushte `feature-file` das Feature-File, bevor der User es angesagt hat."""
        for befehl, was in (("git commit -m x", "git commit"), ("git push", "git push"), ("gh pr create", "gh pr create"),
                            ("git commit -am x && git push", "git commit"), ("git push -u origin feat", "git push"),
                            ("gh pr create --title x", "gh pr create"), ("gh pr -R o/r create", "gh pr create"),
                            (f"git -C {self.echt} commit -m x", "git commit"), ("git push --force", "git push")):
            with self.subTest(befehl=befehl):
                self.assertFrage(self.bash(befehl, cwd=self.wegwerf if "-C" in befehl else None), "NS-ANSAGE", was, "Ansage")
        # Auch auf `main` bleibt es eine Rückfrage, kein Block (`NS-BASIS` gehört zu `fix-findings`).
        self.git("checkout", "-q", "main")
        self.assertFrage(self.bash("git commit -m x"), "NS-ANSAGE")

    def test_wegwerf_und_lesen_frei(self):
        """Ein Fehlblock im Wegwerf-Repo oder auf Lesebefehlen und `git add` hielte das Schreiben des Files an."""
        self.assertFrei(self.bash("git commit -m x", cwd=self.wegwerf))
        self.assertFrei(self.bash(f"cd {self.wegwerf} && git commit -m x && git push"))
        self.schreibe("a.txt", "fix\n")                             # die Regeln von `fix-findings` gelten hier nicht
        for befehl in ("git status", "git diff", "git log -1", "git add a.txt", "git checkout -b x", "git restore a.txt",
                       "git reset --hard", "git stash", "gh pr view 1", "gh pr merge 1", "gh repo view"):
            with self.subTest(befehl=befehl):
                self.assertFrei(self.bash(befehl))

    def test_unbestimmtes_repo_fragt_nach(self):
        """Ein nicht bestimmbares Verzeichnis ließe `git -C "$X" commit` ohne Rückfrage durch."""
        self.assertFrage(self.bash('git -C "$UNGESETZT" commit -m x'), "NS-ANSAGE", "nicht bestimmbar")
        self.assertFrei(self.bash('git -C "$UNGESETZT" status'))


if __name__ == "__main__":
    unittest.main()
