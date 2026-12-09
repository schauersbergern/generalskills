"""Tests am Hook-Prozess (`/usr/bin/python3 subagent.py <modus>`): Exit-Code und stderr, keine Mocks.

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'

Wichtig für alle Tests hier: Startet Python ein fehlendes Skript, endet es ebenfalls mit Exit 2. Darum prüft
jeder Test auch den Text auf stderr und nie den Exit-Code allein.
"""
from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
import unittest

from hooktest_hilfe import GIT, echtes_repo, git_roh, starte, wegwerf_repo

NS_HOOK = "NS-HOOK: Prüfung fehlgeschlagen ("
MODI = ("bash", "agent", "edit", "handback", "stop")


class NsHookBeiKaputterEingabe(unittest.TestCase):
    """Ein kaputter oder abstürzender Hook ließe still alles durch (Exit 1 ist für Claude Code kein Block)."""

    def gesperrt(self, modus, eingabe, env=None):
        code, _out, err = starte(modus, eingabe, env=env)
        self.assertEqual(code, 2, err)
        self.assertIn(NS_HOOK, err)
        self.assertNotIn("NS-AGENT", err)

    def test_bash_ungueltiges_json(self):
        self.gesperrt("bash", "{kaputt")

    def test_bash_cwd_als_liste_stuerzt_im_inneren_ab(self):
        self.gesperrt("bash", {"tool_input": {"command": "ls"}, "cwd": ["x"]})

    def test_bash_ungueltige_utf8_bytes(self):
        roh = b'{"tool_input":{"command":"ls \xff"}}'
        self.gesperrt("bash", roh)
        # Unter der C-Locale liest Python stdin mit surrogateescape: Die Bytes kämen als Ersatzzeichen durch.
        self.gesperrt("bash", roh, env={"LC_ALL": "C", "LANG": "C", "PYTHONUTF8": None, "PYTHONIOENCODING": None})

    def test_agent_ungueltiges_json(self):
        self.gesperrt("agent", "{kaputt")

    def test_agent_tool_input_kein_objekt(self):
        # Der Agent-Modus liest tool_input nie; nur die gemeinsame Eingabeprüfung fängt den Fehler (bash fängt ihn
        # zufällig auch über den Zugriff auf `command`).
        for eingabe in ({"tool_input": ["x"]}, {"tool_input": None}):
            with self.subTest(eingabe=eingabe):
                self.gesperrt("agent", eingabe)

    def test_unbekannter_modus(self):
        self.gesperrt("unbekannt", {})
        self.gesperrt("", {})

    def test_bash_command_ist_kein_string(self):
        # Sonst ginge ein fehlendes oder falsch typisiertes `command` ungeprüft durch.
        for eingabe in ({}, {"tool_input": {}}, {"tool_input": {"command": None}},
                        {"tool_input": {"command": 5}}, {"tool_input": {"command": ["ls"]}}):
            with self.subTest(eingabe=eingabe):
                self.gesperrt("bash", eingabe)


class AgentGesperrt(unittest.TestCase):
    def test_mit_agent_id_gesperrt(self):
        # Jede agent_id sperrt, auch eine, die als Pfadteil ungültig wäre (die Modi mit Zustand ignorieren sie).
        for agent_id in ("a1", "", "../x"):
            with self.subTest(agent_id=agent_id):
                code, _out, err = starte("agent", {"agent_id": agent_id, "tool_name": "Agent"})
                self.assertEqual(code, 2, err)
                self.assertIn("NS-AGENT", err)
                self.assertNotIn("NS-HOOK", err)

    def test_ohne_agent_id_durchgelassen(self):
        # Ohne agent_id läuft der Agent-Typ als Hauptthread; dort ist ein Agent-Aufruf Aufgabe des Hauptthreads.
        code, _out, err = starte("agent", {"tool_name": "Agent", "tool_input": {"prompt": "x"}})
        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")


def bash(befehl, **kw):
    return starte("bash", {"tool_input": {"command": befehl}, "cwd": "/"}, **kw)


class RmAmKettenanfang(unittest.TestCase):
    """`rm -r` als erster Befehl einer Kette (Spec § 4.5): die falsche Kettenposition sperrt übliche Befehle oder
    lässt den gefährlichen durch. Ein Parser-Absturz endet ebenfalls mit Exit 2, darum prüft jeder Test den Text."""

    def gesperrt(self, befehl):
        code, _out, err = bash(befehl)
        self.assertEqual(code, 2, err)
        self.assertIn("NS-RM: rm -r als erster Befehl einer Kette", err)
        self.assertNotIn("NS-HOOK", err)

    def frei(self, befehl):
        code, out, err = bash(befehl)
        self.assertEqual((code, out, err), (0, "", ""), befehl)

    def test_gesperrt(self):
        for befehl in ("rm -rf a && ls", "x=1; rm -fr a; ls", "bash -c 'rm -r a; ls'",
                       "rm -R a || true", "rm --recursive a | cat", "rm -f -r a\nls",
                       "eval 'rm -r a; ls'", "bash <<'EOF'\nrm -r a; ls\nEOF",
                       "cat <<EOF\n$(rm -r a; ls)\nEOF", "cat <<'EOF' | bash\nrm -r a; ls\nEOF",
                       "rm -f \"#a\" -r b && ls", "files=(a b); rm -rf \"${files[@]}\"; ls",
                       "rm -r a <<-EOF\n\tx\n\tEOF\nls",
                       "x+=b; rm -rf a; ls",
                       "/bin/rm -rf a; ls",          # der Rat von NS-ENDSTAND: Kommandoname zählt als Basename
                       # Umleitungen ohne Kommando (TF2 Task 3) zählen weder als erster Befehl noch als weiterer:
                       "> log; rm -rf x; ls", "> log; > log2; rm -rf a; ls", "x=1 > log; rm -rf a; ls"):
            with self.subTest(befehl=befehl):
                self.gesperrt(befehl)

    def test_frei(self):
        for befehl in ("cd /abs && rm -rf a", "rm -r a", "rm a && ls", "rm -rf $(cat liste)",
                       "rm -rf a;", "rm -f -- -r && ls", "/bin/rm -r a", "/bin/rm a && ls",
                       "rm -r a <<'EOF'\n EOF\nls\nEOF",
                       "git commit -m \"docs: sh quoting\" -m \"$(cat <<'EOF'\nIt's git related\nEOF\n)\"",
                       "git commit -m \"$(cat <<'EOF'\nfix `rm -r a; ls` call\nEOF\n)\"",
                       # Ergebnisse vor der Parser-Änderung gemessen (TF2 Task 3): Ein Befehl mit leerem Namen
                       # (Umleitung ohne Kommando, nach Gruppen) lässt `kette_erster`/`kette_mehrere` unverändert.
                       "> log; rm -rf x", "> log\nrm -rf x", "> log && rm -rf x", "rm -rf a; > log",
                       "rm -rf a > log", "{ echo; } > log; rm -rf a; ls", "( : ) > l\nrm -rf a; ls",
                       "case x in a) :;; esac > f; rm -rf a; ls", "if :; then :; fi > f; rm -rf a; ls",
                       "cat < in; rm -rf a; ls"):          # Eingabe-Umleitungen bleiben außen vor
            with self.subTest(befehl=befehl):
                self.frei(befehl)


class NsCdUndNsRmMitVariable(unittest.TestCase):
    """`cd`/`pushd`/`rm` mit leerem Ziel oder ungesetzter Variable (Spec § 4.5): Das leere Wort fällt weg, `cd` bleibt
    im Repo, `rm` trifft den Wurzelpfad. Ein falsch erkannter Wert sperrt vorgeschriebene Befehle oder lässt den
    Fehler durch. Ein Parser-Absturz endet ebenfalls mit Exit 2, darum prüft jeder Test den Text."""

    def lauf(self, befehl, env=None):
        # Die benannten Variablen fehlen in der Hook-Umgebung (sonst gälten sie dort als gesetzt), außer TMPDIR,
        # das die Test-Hilfe setzt.
        umgebung = {n: None for n in re.findall(r"\$\{?([A-Za-z_]\w*)", befehl) if n != "TMPDIR"}
        umgebung.update(env or {})
        return bash(befehl, env=umgebung)

    def gesperrt(self, befehl, meldung):
        code, _out, err = self.lauf(befehl)
        self.assertEqual(code, 2, err)
        self.assertIn(meldung + ". Stattdessen: ", err)
        self.assertIn("Variablen gelten nur im selben Bash-Aufruf", err)
        self.assertNotIn("NS-HOOK", err)

    def frei(self, befehl):
        code, out, err = self.lauf(befehl)
        self.assertEqual((code, out, err), (0, "", ""), befehl)

    def test_leer_und_ungesetzt_gesperrt(self):
        for befehl, meldung in (
                # Ort ist das Startverzeichnis `/` (cwd der Eingabe).
                ('cd ""', "NS-CD: cd mit leerem Ziel (/)"),
                # `<<` ist hier kein Heredoc (Here-String, Verschiebung): Sonst verschluckte das vermeintliche Trennwort
                # `x` bzw. `n` die folgenden Zeilen, und das `cd` dort bliebe unsichtbar.
                ('cat <<< x\ncd ""', "NS-CD: cd mit leerem Ziel (/)"),
                ('(( m = 1 << n ))\ncd ""', "NS-CD: cd mit leerem Ziel (/)"),
                ('cd "$nichtda/x"', "NS-CD: cd mit ungesetzter Variable $nichtda (/)"),
                ('rm -f "$nichtda/y"', "NS-RM: rm mit ungesetzter Variable $nichtda (/)"),
                ('/bin/rm -f "$nichtda/y"', "NS-RM: rm mit ungesetzter Variable $nichtda (/)"),
                ("bash -c 'cd \"$q\"'", "NS-CD: cd mit ungesetzter Variable $q (/)"),
                # pushd wechselt wie cd; die Klammerform ${…} ist dieselbe Variable.
                ('pushd "$nichtda"', "NS-CD: pushd mit ungesetzter Variable $nichtda (/)"),
                ('rm -f "${nichtda}/y"', "NS-RM: rm mit ungesetzter Variable $nichtda (/)"),
                # Die zweite Variable im Wort zählt auch, wenn die erste gesetzt ist: `rm -rf` träfe `$TMPDIR/`.
                ('rm -rf "$TMPDIR/$nichtda"', "NS-RM: rm mit ungesetzter Variable $nichtda (/)")):
            with self.subTest(befehl=befehl):
                self.gesperrt(befehl, meldung)

    def test_gesetzte_variablen_frei(self):
        for befehl in (
                'd=$(mktemp -d) && cd "$d" || exit 1', 'cd "$TMPDIR/x"',
                'for f in a b; do rm "$f"; done'):
            with self.subTest(befehl=befehl):
                self.frei(befehl)

    def test_weitere_setzende_formen_frei(self):
        # Jede Form aus § 4.5 einmal: Eine nicht erkannte Form sperrt rm/cd auf einer gesetzten Variable.
        for befehl in (
                'export x=a; rm "$x"', 'f() { local x=a; rm "$x"; }; f', 'declare x=a; rm "$x"',
                'typeset x=a; rm "$x"', 'readonly x=a; rm "$x"',
                'select f in a b; do rm "$f"; break; done',
                'mapfile -t arr < liste; rm "${arr[0]}"',
                'readarray -t -n 2 lines < liste; rm "${lines[0]}"',
                'read -r -p "ok? " -a parts; rm "${parts[0]}"',
                # `$((…))` als Wert ist keine Substitution mit Skript; der mktemp-Test darf dort nicht abstürzen.
                'n=$((1+2)); rm "f$n"',
                'printf -v out %s x; rm "$out"',
                'while getopts ab o; do rm "$o" "$OPTARG"; done',
                'read; rm "$REPLY"', 'mapfile < liste; rm "${MAPFILE[0]}"'):
            with self.subTest(befehl=befehl):
                self.frei(befehl)

    def test_mktemp_platzhalter_ist_der_ort(self):
        # Der Ort der Meldung ist das wirksame Verzeichnis; `cd "$d"` nach `d=$(mktemp …)` landet im Platzhalter
        # `<TMPDIR oder /tmp>/mktemp.XXXXXX`. Dass `-p`, Pfadvorlage und `--tmpdir` keinen Platzhalter ergeben, prüft
        # `NsGitMktemp` (dort entscheidet es über NS-GIT).
        for befehl, env, ort in (
                ('d=$(mktemp -d) && cd "$d" && cd ""', {"TMPDIR": "/zz/tmpdir"}, "/zz/tmpdir/mktemp.XXXXXX"),
                ('d=$(mktemp -d) && cd "$d" && cd ""', {"TMPDIR": None}, "/tmp/mktemp.XXXXXX"),
                ('export d="$(mktemp -d -q -t pre)" && cd "$d" && cd ""', {"TMPDIR": "/zz/tmpdir"},
                 "/zz/tmpdir/mktemp.XXXXXX"),
                ('d=$(mktemp -t /x/y) && cd "$d" && cd ""', {}, "unbekanntes Verzeichnis"),
                ('d=$(mktemp -d -t) && cd "$d" && cd ""', {}, "unbekanntes Verzeichnis"),
                # Nur der Wert `$(mktemp …)` allein ist der Platzhalter, nicht jede Substitution oder ein Pfad davor.
                ('d=$(pwd) && cd "$d" && cd ""', {}, "unbekanntes Verzeichnis"),
                ('d=/x/$(mktemp -d) && cd "$d" && cd ""', {}, "unbekanntes Verzeichnis")):
            with self.subTest(befehl=befehl, env=env):
                code, _out, err = self.lauf(befehl, env)
                self.assertEqual(code, 2, err)
                self.assertIn(f"NS-CD: cd mit leerem Ziel ({ort}). Stattdessen: ", err)

    def test_abgesicherte_expansion_frei(self):
        # Die fünf Formen aus § 4.5 in einem Befehl: Jede nicht erkannte Form sperrt ihn.
        self.frei('rm "${a:-x}" "${b-x}" "${c:=x}" "${d:?}" "${e?}"')

    def test_positions_und_sonderparameter_frei(self):
        # Nur benannte Variablen zählen (Spec § 8); sonst sperrte jede Funktion mit `rm "$1"`.
        self.frei('rm -f "$1" "$@" "$?" "$$" "${1}"')

    def test_bash_eigene_variablen_frei(self):
        # Spec § 10: gelten als gesetzt, auch wenn die Umgebung des Hooks sie nicht kennt.
        namen = ("RANDOM", "PPID", "UID", "EUID", "OLDPWD", "PWD", "HOSTNAME", "SECONDS", "LINENO", "BASHPID",
                 "SHLVL", "HOME", "USER")
        self.frei("rm " + " ".join(f'"${n}"' for n in namen))


HIER = os.path.dirname(os.path.abspath(__file__))
UNBEKANNT = "unbekanntes Verzeichnis"
FREI_ENDE = "In einem Wegwerf-Repo unter `mktemp -d` sind diese Befehle erlaubt."


def haupt_checkout():
    """Haupt-Checkout des Repos dieser Testdatei (nur lesendes rev-parse)."""
    lauf = subprocess.run([GIT, "-C", HIER, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                          capture_output=True, text=True, timeout=30)
    return os.path.dirname(lauf.stdout.strip())


class NsGitBasis(unittest.TestCase):
    """Fixture: ein echtes (`NS_HOOK_ECHT`) und ein Wegwerf-Repo unter einem `tempfile.mkdtemp()`-Ordner, also unter
    `/var/folders/…` (der Hook löst `/private/var/folders/…` auf)."""

    def setUp(self):
        self.basis = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.basis, True)
        self.echt = echtes_repo(self.basis)
        self.wegwerf = wegwerf_repo(self.basis)

    def lauf(self, befehl, cwd="/", env=None, eingabe=None):
        umgebung = {"NS_HOOK_ECHT": self.echt}
        umgebung.update(env or {})
        daten = {"tool_input": {"command": befehl}, "cwd": cwd}
        daten.update(eingabe or {})
        return starte("bash", daten, env=umgebung)

    @staticmethod
    def orte(pfad):
        return {pfad, os.path.realpath(pfad)}

    def gesperrt(self, befehl, cwd="/", ort=None, ersatz=None, **kw):
        code, _out, err = self.lauf(befehl, cwd, **kw)
        self.assertEqual(code, 2, f"{befehl}: {err}")
        self.assertIn("NS-GIT: ", err, befehl)
        self.assertIn(". Stattdessen: ", err, befehl)
        self.assertIn(FREI_ENDE, err, befehl)
        self.assertNotIn("NS-HOOK", err, befehl)
        if ort is not None:
            orte = {ort} if ort == UNBEKANNT else self.orte(ort)
            self.assertTrue(any(f"({o})" in err for o in orte), f"{befehl}: Ort {ort} fehlt in {err}")
        if ersatz is not None:
            self.assertIn(ersatz, err, befehl)

    def frei(self, befehl, cwd="/", **kw):
        code, out, err = self.lauf(befehl, cwd, **kw)
        self.assertEqual((code, out, err), (0, "", ""), befehl)


class NsGitTildeImKindskript(NsGitBasis):
    def test_tilde_im_skript_von_bash_c_und_eval_wird_expandiert(self):
        """Das Kind-Skript expandiert `~` selbst (Review R2-1): `bash -c 'cd ~/echt && git reset --hard'` aus einem Wegwerf-Repo
        trifft das echte Repo unter `$HOME`; eine Tilde, die der Parser in Quotes für wörtlich hielte, ließe es durch."""
        env = {"HOME": self.basis}
        for befehl in ("bash -c 'cd ~/echt && git reset --hard'", "eval 'cd ~/echt && git reset --hard'",
                       "bash -c 'git -C ~/echt reset --hard'", 'bash -c "cd ~/echt && git reset --hard"',
                       "bash -c $'cd ~/echt && git reset --hard'"):
            with self.subTest(befehl=befehl):
                self.gesperrt(befehl, cwd=self.wegwerf, env=env)
        self.frei("git -C ~/wegwerf status", cwd=self.wegwerf, env=env)
        self.frei("bash -c 'cd ~/wegwerf && git reset --hard'", cwd=self.wegwerf, env=env)


class NsGitGesperrt(NsGitBasis):
    """Die Sperrtabelle (Spec § 4.4) und die Formen, in denen ein Befehl ankommt: Eine Lücke in der Tabelle, eine falsche
    Unterbefehl-Erkennung oder ein verlorenes Verzeichnis lässt den Befehl durch. Ein Parser-Absturz endet ebenfalls
    mit Exit 2, darum prüft jeder Fall den Text."""

    def test_befehle_gesperrt_mit_ersatz_und_ort(self):
        datei = "git show HEAD:<pfad>"
        branch = "Branch nicht wechseln"
        for befehl, ersatz in (
                ("git checkout -- a.txt", datei), ("git checkout main", branch), ("git switch main", branch),
                ("git restore a.txt", datei), ("git stash", datei),
                ("git reset --hard", "mit neuem Commit"), ("git rebase main", "mit neuem Commit"),
                ("git push --dry-run", "nicht pushen"), ("git merge x", "nicht einspielen"),
                ("git clean -fd", "nichts Unversioniertes"), ("git worktree add ../w", "Worktrees legt die Hauptsession"),
                ("git branch -D x", "Branches verwaltet die Hauptsession"),
                # Spec § 10: eine fehlende Datei stellt `git show <rev>:<pfad> > <pfad>` her, einen Commit `git revert`.
                ("git checkout HEAD -- a.txt", "git revert")):
            with self.subTest(befehl=befehl):
                self.gesperrt(befehl, self.echt, self.echt, ersatz)

    def test_formen_gesperrt(self):
        e = self.echt
        wt = os.path.join(self.basis, "wt")            # Worktree des echten Repos, selbst nicht in NS_HOOK_ECHT
        git_roh(e, "worktree", "add", "-q", wt, "-b", "wt")
        for befehl, cwd, ort in (
                ("env A=1 git reset --hard", e, e),
                (f"cd {e} && git restore a.txt", "/", e),
                (f"git -C {e} checkout -- a.txt", "/", e),
                ("git -C $(pwd) stash", e, UNBEKANNT),
                (f"git -C {wt} stash", "/", wt),
                ("cd /nichtda/x; git stash", e, e),
                ("mkdir -p x && cd x && git stash", e, os.path.join(os.path.realpath(e), "x")),
                ('cd "$(pwd)" && git stash', e, UNBEKANNT)):
            with self.subTest(befehl=befehl):
                self.gesperrt(befehl, cwd, ort)

    def test_glob_im_pfad_ist_unbestimmt(self):
        # `*`, `?` und `[…]` in `cd` oder `-C` stehen nicht fest. Als wörtlicher, nicht existierender Pfad gälte der Ort
        # als „kein Repo“ (frei), die Shell träfe aber das echte Repo.
        b = self.basis
        for muster in ("ec*", "ec?t", "[e]cht"):
            with self.subTest(muster=muster):
                self.gesperrt(f"git -C {b}/{muster}/ stash", "/", UNBEKANNT)
        self.gesperrt(f"cd {b}/ec*/ && git stash", "/", UNBEKANNT)

    def test_unterbefehl_hinter_globalen_optionen(self):
        # Eine Option mit Argument (`-c x=y`, `--git-dir X`) darf nicht als Unterbefehl gelten.
        e = self.echt
        for befehl, cwd, ort in (("git -c user.name=x --no-pager stash", e, e),
                                 (f"git --git-dir={e}/.git stash", "/", "/"),
                                 (f"git --git-dir {e}/.git stash", "/", "/"),
                                 (f"git -c core.x=y -C {e} stash", "/", e)):
            with self.subTest(befehl=befehl):
                self.gesperrt(befehl, cwd, ort)

    def test_globale_optionen_mit_eigenem_argument(self):
        # Jede dieser Optionen nimmt ein Argument (getrennt oder mit `=`); sonst gälte `x` als Unterbefehl.
        for opt in ("--namespace", "--config-env", "--super-prefix"):
            for befehl in (f"git {opt} x stash", f"git {opt}=x stash"):
                with self.subTest(befehl=befehl):
                    self.gesperrt(befehl, self.echt, self.echt)

    def test_git_dir_work_tree_und_export(self):
        e, w = self.echt, self.wegwerf
        for befehl, ort in (
                (f"export GIT_DIR={e}/.git; git stash", w),
                (f"GIT_DIR={e}/.git git stash", w),
                (f"git --git-dir={w}/.git --work-tree={e} checkout -- a.txt", w),
                (f"export GIT_WORK_TREE={e}; git --git-dir={w}/.git checkout -- a.txt", w),
                ('export GIT_DIR="$(pwd)/.git"; git stash', w),
                ('GIT_DIR="$(pwd)/.git" git stash', w), ("GIT_DIR=$nichtda/.git git stash", w),
                (f"GIT_DIR={w}/.git; export GIT_DIR; GIT_DIR={e}/.git; export GIT_DIR; git stash", w),
                (f"git --git-dir={w}/.git --work-tree {e} checkout -- a.txt", w),
                # Ein Work-Tree außerhalb der Temp-Wurzeln gilt als echt, auch ohne Repo.
                (f"git --git-dir={w}/.git --work-tree=/ stash", w),
                # Leeres GIT_DIR ist nicht gesetzt: es gilt das Verzeichnis (hier das echte Repo).
                # Relative Pfade gelten vom wirksamen Verzeichnis aus, nicht vom Verzeichnis des Hooks.
                ("git --git-dir=../echt/.git stash", w)):
            with self.subTest(befehl=befehl):
                self.gesperrt(befehl, w, ort)
        self.gesperrt("GIT_DIR= git stash", e, e)
        # Zuweisungen vor der Shell und `declare -x`/`typeset -x` wirken wie `export` im Kindskript.
        for befehl in (f"GIT_DIR={e}/.git bash -c 'git stash'", f"env GIT_DIR={e}/.git sh -c 'git stash'",
                       f"declare -x GIT_DIR={e}/.git; git stash", f"typeset -rx GIT_DIR={e}/.git; git stash"):
            with self.subTest(befehl=befehl):
                self.gesperrt(befehl, w, w)
        # Exporte gelten in Kindprozessen (bash -c, Subshell).
        self.gesperrt(f"export GIT_DIR={e}/.git; bash -c 'git stash'", w, w)
        self.gesperrt(f"export GIT_DIR={e}/.git; (git stash)", w, w)
        # Ein absolutes -C bestimmt das Verzeichnis auch nach einem unbestimmten cd.
        self.gesperrt(f'cd "$(pwd)" && git -C {e} stash', w, e)
        self.frei(f'cd "$(pwd)" && git -C {w} stash', e)
        for befehl in (f"export GIT_DIR={w}/.git; git stash",
                       f"git --git-dir={w}/.git --work-tree={w} checkout -- a.txt",
                       # Die Zuweisung vor dem Befehl geht dem früheren export vor.
                       f"export GIT_DIR={e}/.git; GIT_DIR={w}/.git git stash"):
            with self.subTest(befehl=befehl):
                self.frei(befehl, e)

    def test_grenzfaelle_der_tabelle(self):
        e = self.echt
        for befehl in ("git restore --staged --worktree a.txt", "git restore -SW a.txt",
                       "git restore --staged --work a.txt",           # Abkürzung von --worktree
                       "git reset -q --soft -- a.txt", "git reset HEAD~1 -- a.txt", "git reset HEAD --",
                       "git stash -u", "git stash push -m list",
                       "git worktree remove ../w", "git worktree move a b", "git worktree prune",
                       "git branch --delete x", "git branch --move a b", "git branch --force x", "git branch -fm a b",
                       # git nimmt jeden eindeutigen Präfix einer Langoption
                       "git branch --del x", "git branch --mov a b", "git branch --forc x",
                       "git branch -d x", "git branch -M a b", "git branch -m a b", "git branch -f x",
                       "git pull", "git cherry-pick x"):
            with self.subTest(befehl=befehl):
                self.gesperrt(befehl, e, e)
        for befehl in ("git stash show -p", "git worktree list", "git branch -a", "git branch neu",
                       "git reset -q HEAD -- a.txt", "git reset --quiet HEAD -- a.txt", "git restore -S a.txt",
                       "git restore --staged .", "git restore --staged -- -W",
                       # Buchstaben in langen Optionen (`--format`, `--merged`) sind keine Kurzoptionen.
                       "git branch --format=%(refname)", "git branch --merged",
                       # Nicht bestimmbare Wörter: ein Pfad aus $(…) bleibt ein Pfad, ein unbestimmter Unterbefehl
                       # ist frei (Spec § 8); ein anderes Kommando mit dem Argument `stash` ist kein git.
                       "git reset -- $(cat liste)", "git $(echo status)", "grep stash a.txt"):
            with self.subTest(befehl=befehl):
                self.frei(befehl, e)

    def test_freie_befehle_im_echten_repo(self):
        for befehl in ("git add a.txt", "git commit -m x", "git commit -m \"$(cat <<'EOF'\nit's fine\nEOF\n)\"",
                       "git status", "git diff", "git log", "git show HEAD", "git stash list",
                       "git restore --staged a.txt", "git reset -- a.txt"):
            with self.subTest(befehl=befehl):
                self.frei(befehl, self.echt)

    def test_case_muster_ohne_klammer_ereignis(self):
        # `a)` ist ein case-Muster, keine Klammer: Sonst endete die Subshell zu früh und das `cd /tmp` wirkte weiter.
        self.gesperrt("(case x in a) cd /tmp;; esac; git status); git stash", self.echt, self.echt)
        # git im Zweig: `;;` schließt den Befehl `ls` ab, `)` beendet das Muster.
        self.gesperrt("case x in a) ls;; b) git stash;; esac", self.echt, self.echt)

    def test_heredoc_koerper_laeuft_im_verzeichnis_des_befehls(self):
        w, e = self.wegwerf, self.echt
        self.frei(f"cd {w} && cat <<EOF | bash\ngit stash\nEOF", e)
        self.gesperrt(f"cd {e} && cat <<EOF | bash\ngit stash\nEOF", "/", e)

    def test_stale_wert_nach_read(self):
        # Nach `read d` gilt der Platzhalter von `d=$(mktemp -d)` nicht mehr.
        self.gesperrt('d=$(mktemp -d) && read d && cd "$d" && git stash', self.echt, UNBEKANNT)

    def test_unbestimmter_wert_vor_bash_c_und_standardwert(self):
        # `X=$(…)` vor `bash -c` und `${d:-/tmp/x}` mit unbestimmtem `d` ergäben sonst einen Pfad unter /tmp.
        self.gesperrt('X=$(pwd) bash -c \'cd "/tmp/$X" && git stash\'', self.echt, UNBEKANNT)
        self.gesperrt('d=$(pwd); cd "${d:-/tmp/zz}" && git stash', self.echt, UNBEKANNT)

    def test_oldpwd_kommt_nicht_aus_der_hook_umgebung(self):
        e, w = self.echt, self.wegwerf
        # OLDPWD der Hook-Umgebung zeigt auf das Wegwerf-Repo; nach `cd` gilt das vorige Verzeichnis (hier das echte).
        self.gesperrt(f'cd {w} && cd "$OLDPWD" && git stash', e, e, env={"OLDPWD": w})
        # Vor dem ersten cd ist OLDPWD unbestimmt.
        self.gesperrt('cd "$OLDPWD" && git stash', e, UNBEKANNT, env={"OLDPWD": w})
        # `popd` setzt OLDPWD auf das Verzeichnis davor: hier das echte, `pushd` merkte das Wegwerf-Repo.
        self.gesperrt(f'pushd {e} && popd && cd "$OLDPWD" && git stash', w, e)
        # Umgekehrt landet `cd "$OLDPWD"` im Wegwerf-Repo, aus dem das cd kam.
        self.frei(f'cd {e} && cd "$OLDPWD" && git stash', w)

    def test_alt_verzeichnis_bei_gescheitertem_cd(self):
        e = self.echt
        # Endet der Block hinter `||` mit exit, läuft der Rest nur nach einem gelungenen cd.
        self.frei('d=$(mktemp -d) && cd "$d" || { echo fail; exit 1; }; git init -q && git stash', e)
        # Im Block selbst und nach einem Block ohne exit gilt weiter das alte Verzeichnis.
        self.gesperrt("cd /nichtda || { git stash; exit 1; }", e, e)
        self.gesperrt("cd /nichtda || { echo x; }; git stash", e, e)
        # Ein innerer Block ändert nichts daran, dass das äußere exit das Skript beendet.
        self.frei('d=$(mktemp -d) && cd "$d" || { { echo a; }; exit 1; }; git stash', e)


class NsGitParserLuecken(NsGitBasis):
    """Review R1-3, R1-4: Formen, die der Parser als etwas anderes las, und Unterbefehle, die HEAD oder den Worktree
    ändern und in der Sperrliste fehlten (jeweils Exit 0 im echten Repo)."""

    def test_befehlsnamen_ohne_beachtung_der_schreibweise(self):
        # APFS führt /usr/bin/git auch als GIT aus.
        for befehl in ("GIT stash", "Git checkout -- a.txt", "/usr/bin/GIT reset --hard"):
            with self.subTest(befehl=befehl):
                self.gesperrt(befehl, self.echt, self.echt)

    def test_rm_und_cd_ohne_beachtung_der_schreibweise(self):
        for befehl, meldung in (("RM -rf x && ls", "NS-RM: rm -r als erster Befehl einer Kette"),
                                ('RM -rf "$UNGESETZT_R13/x"', "NS-RM: rm mit ungesetzter Variable $UNGESETZT_R13"),
                                ('CD "" && ls', "NS-CD: cd mit leerem Ziel")):
            with self.subTest(befehl=befehl):
                code, _out, err = self.lauf(befehl, self.echt, env={"UNGESETZT_R13": None})
                self.assertEqual(code, 2, err)
                self.assertIn(meldung, err)
                self.assertNotIn("NS-HOOK", err)

    def test_env_s_zerlegt_die_befehlszeichenkette(self):
        for befehl in ("env -S 'git stash'", "env -S'git stash'", "env --split-string='git stash'",
                       "env --split-string 'git stash'", "env -iS 'git stash'", "env -S 'FOO=1 git checkout -- a.txt'"):
            with self.subTest(befehl=befehl):
                self.gesperrt(befehl, self.echt, self.echt)
        self.frei("env -S 'git status'", self.echt)
        self.frei("env -S 'git stash list'", self.echt)

    def test_cd_im_hintergrund_oder_in_der_pipeline_wechselt_das_verzeichnis_nicht(self):
        d = self.wegwerf
        for befehl in (f"cd {d} & git stash", f"cd {d} | cat; git checkout -- a.txt", f"echo x | cd {d}; git stash",
                       f"cd {d} |& cat; git stash"):
            with self.subTest(befehl=befehl):
                self.gesperrt(befehl, self.echt, self.echt)
        # Vordergrund bleibt wirksam; `&` vor dem cd betrifft nur den vorigen Befehl.
        self.frei(f"cd {d} && git stash")
        self.frei(f"sleep 0 & cd {d}; git stash")

    def test_env_optionsbuendel_mit_argument_sind_kein_s(self):
        # Review R2-1: Das `S` in `-uSHELL` gehört zum Argument von `-u`; `HELL git stash` ließe git unerkannt.
        for befehl in ("env -uSHELL git stash", "env -uUSER git stash", "env -iuSHELL git stash",
                       "env -uSHELL FOO=1 git stash", "env -C/tmp/Stuff git stash", "env -u SHELL git stash",
                       "env -iu SHELL git stash", "env --unset SHELL git stash", "env --unset=SHELL git stash",
                       "env -iS 'git stash'", "env -vS 'git stash'"):
            with self.subTest(befehl=befehl):
                self.gesperrt(befehl, self.echt, self.echt)
        self.frei("env -uSHELL git status", self.echt)
        self.frei("env -iS 'git status'", self.echt)

    def test_cd_in_subshell_liste_oder_gruppe_gilt_nicht_weiter(self):
        # Review R2-2: Die ganze Und-Oder-Liste vor `&` und jedes Pipeline-Glied (auch `{ …; }`) läuft in einer Subshell.
        d = self.wegwerf
        for befehl in (f"cd {d} && sleep 0 & git stash", f"cd {d} || true & git stash", f"{{ cd {d}; }} & git stash",
                       f"{{ cd {d}; sleep 1; }} & git stash", f"{{ cd {d}; }} | cat; git stash",
                       f"echo x | {{ cd {d}; }}; git stash", f"true && cd {d} && sleep 0 & git stash"):
            with self.subTest(befehl=befehl):
                self.gesperrt(befehl, self.echt, self.echt)
        # Im Vordergrund und innerhalb der Gruppe gilt das cd.
        for befehl in (f"cd {d} && sleep 0; git stash", f"{{ cd {d}; }}; git stash", f"cat | {{ cd {d}; git stash; }}",
                       f"sleep 0 & cd {d} && git stash", f"cd {d} && foo | cat; git stash"):
            with self.subTest(befehl=befehl):
                self.frei(befehl, self.echt)

    def test_weitere_befehle_die_head_oder_worktree_aendern(self):
        for befehl in ("git bisect start HEAD HEAD~5", "git bisect reset", "git sparse-checkout set docs",
                       "git sparse-checkout disable", "git filter-branch --tree-filter true HEAD",
                       "git symbolic-ref HEAD refs/heads/x", "git symbolic-ref -d HEAD", "git symbolic-ref -m x HEAD refs/heads/x"):
            with self.subTest(befehl=befehl):
                self.gesperrt(befehl, self.echt, self.echt)

    def test_symbolic_ref_nach_doppelstrich_und_mit_kurzer_langoption(self):
        # Review R2-3: `--` beendet die Optionen, git setzt HEAD trotzdem; Langoptionen gelten auch als eindeutiger Präfix.
        for befehl in ("git symbolic-ref -- HEAD refs/heads/o", "git symbolic-ref --del refs/heads/x",
                       "git symbolic-ref --d HEAD", "git symbolic-ref --delete HEAD", "git symbolic-ref --message x HEAD refs/heads/o",
                       "git symbolic-ref --mess=x HEAD refs/heads/o"):
            with self.subTest(befehl=befehl):
                self.gesperrt(befehl, self.echt, self.echt)
        for befehl in ("git symbolic-ref -- HEAD", "git symbolic-ref --sh HEAD", "git symbolic-ref --quiet HEAD"):
            with self.subTest(befehl=befehl):
                self.frei(befehl, self.echt)

    def test_lesende_formen_bleiben_frei(self):
        for befehl in ("git bisect log", "git bisect visualize", "git bisect terms", "git sparse-checkout list",
                       "git symbolic-ref HEAD", "git symbolic-ref --short HEAD", "git symbolic-ref -q HEAD",
                       "git bisect help"):
            with self.subTest(befehl=befehl):
                self.frei(befehl, self.echt)


class MonitorWieBash(NsGitBasis):
    """Review R1-5: Das Werkzeug `Monitor` führt `command` in derselben Shell aus (Matcher `Bash|Monitor`); eine
    Monitor-Variante ohne `command` (etwa ein WebSocket-Monitor) darf der Modus `bash` nicht sperren."""

    def monitor(self, tool_input):
        return starte("bash", {"tool_name": "Monitor", "tool_input": tool_input, "cwd": self.echt},
                      env={"NS_HOOK_ECHT": self.echt})

    def test_monitor_mit_command_wird_geprueft(self):
        code, _out, err = self.monitor({"command": "git stash", "description": "x"})
        self.assertEqual(code, 2, err)
        self.assertIn("NS-GIT: ", err)
        self.assertEqual(self.monitor({"command": "git status"}), (0, "", ""))

    def test_monitor_ohne_command_bleibt_frei(self):
        self.assertEqual(self.monitor({"url": "wss://example.invalid/stream"}), (0, "", ""))

    def test_bash_ohne_command_sperrt_weiter(self):
        code, _out, err = starte("bash", {"tool_name": "Bash", "tool_input": {}, "cwd": self.echt})
        self.assertEqual(code, 2, err)
        self.assertIn(NS_HOOK, err)


class NsGitWegwerf(NsGitBasis):
    def test_wegwerf_frei(self):
        # cwd ist das echte Repo: Nur `-C` bzw. der mktemp-Ort macht die Befehle frei. Die Temp-Wurzel `/var/folders`
        # gilt unabhängig vom `TMPDIR` des Hooks (hier ein nicht existierender Ordner).
        # Das angelegte `mktemp`-Verzeichnis existiert, ist aber noch kein Repo („kein“ → frei, nicht „unbestimmt“).
        plain = os.path.join(self.basis, "plain")
        os.makedirs(plain)
        for befehl in (
                f"git -C {self.wegwerf} stash",
                'd=$(mktemp -d) && cd "$d" || exit 1; git init -q && git stash',
                'export d=$(mktemp -d -q -t pre) && cd "$d" && git stash',
                f"cd {plain} && git init -q && git stash"):
            with self.subTest(befehl=befehl):
                self.frei(befehl, self.echt, env={"TMPDIR": "/zz/nichtda"})

    def test_mktemp_unter_gesetztem_tmpdir(self):
        # `export TMPDIR=$PWD` legt mktemp -d im Repo an; der Platzhalter unter dem Hook-TMPDIR wäre falsch.
        self.gesperrt('export TMPDIR=$PWD; d=$(mktemp -d) && cd "$d" && git stash', self.echt,
                      os.path.join(os.path.realpath(self.echt), "mktemp.XXXXXX"))
        self.gesperrt('TMPDIR=$(pwd); d=$(mktemp -d) && cd "$d" && git stash', self.echt, UNBEKANNT)
        self.frei('export TMPDIR=/tmp; d=$(mktemp -d) && cd "$d" && git stash', self.echt)

    def test_leere_echt_liste_ohne_wirkung(self):
        # `"".split(":")` ergäbe `realpath("")` = Prozess-cwd; ein leeres Element darf nichts als echt markieren.
        for wert in ("", f"{self.echt}:", f":{self.echt}::"):
            with self.subTest(wert=wert):
                code, out, err = starte("bash", {"tool_input": {"command": "git stash"}, "cwd": self.wegwerf},
                                        env={"NS_HOOK_ECHT": wert}, cwd=self.wegwerf)
                self.assertEqual((code, out, err), (0, "", ""))

    def test_wegwerf_unter_tmp(self):
        # Die feste Wurzel /tmp (auf macOS ein Link nach /private/tmp), unabhängig vom TMPDIR des Hooks.
        d = tempfile.mkdtemp(dir="/tmp")
        self.addCleanup(shutil.rmtree, d, True)
        self.frei(f"git -C {wegwerf_repo(d)} stash", self.echt, env={"TMPDIR": "/zz/nichtda"})

    def test_anderer_git_fehler_sperrt(self):
        # Nur „not a git repository“ heißt „kein Repo“; ein kaputtes Repo darf nicht durchgehen.
        kaputt = os.path.join(self.basis, "kaputt")
        os.makedirs(kaputt)
        git_roh(kaputt, "init", "-q")
        with open(os.path.join(kaputt, ".git", "config"), "w", encoding="utf-8") as datei:
            datei.write("das ist keine Konfiguration\n")
        code, _out, err = self.lauf("git stash", kaputt)
        self.assertEqual(code, 2, err)
        self.assertIn("NS-HOOK: Prüfung fehlgeschlagen (", err)
        self.assertNotIn("NS-GIT", err)

    def test_dynamische_temp_wurzeln(self):
        # Ein Wegwerf-Repo außerhalb der festen Wurzeln gilt nur über `$TMPDIR` oder `scratchpad_dir`, auch über einen
        # Symlink dorthin (`realpath`); ein relativer Wert (cwd) darf keine Wurzel sein.
        d = tempfile.mkdtemp(dir=HIER, prefix=".hooktest-")
        self.addCleanup(shutil.rmtree, d, True)
        w = wegwerf_repo(d)
        link = os.path.join(self.basis, "link")
        os.symlink(d, link)
        self.gesperrt("git stash", w, w)
        # Ein Nachbarordner mit gleichem Namensanfang liegt nicht unter der Wurzel.
        d2 = d + "x"
        self.addCleanup(shutil.rmtree, d2, True)
        os.makedirs(d2)
        w2 = wegwerf_repo(d2)
        self.gesperrt("git stash", w2, w2, env={"TMPDIR": d})
        # TMPDIR=/ ist keine brauchbare Wurzel (alles läge darunter).
        self.gesperrt("git stash", w, w, env={"TMPDIR": "/"})
        for env, eingabe in (({"TMPDIR": d}, None), ({"TMPDIR": link}, None),
                             ({}, {"scratchpad_dir": d}), ({}, {"scratchpad_dir": link})):
            with self.subTest(env=env, eingabe=eingabe):
                self.frei("git stash", w, env=env, eingabe=eingabe)
        for env, eingabe in (({"TMPDIR": "."}, None), ({}, {"scratchpad_dir": "."})):
            with self.subTest(relativ=(env, eingabe)):
                code, _out, err = starte("bash", {"tool_input": {"command": "git stash"}, "cwd": w, **(eingabe or {})},
                                         env={"NS_HOOK_ECHT": self.echt, **env}, cwd=w)
                self.assertEqual(code, 2, err)
                self.assertIn("NS-GIT: ", err)


class NsGitMktemp(NsGitBasis):
    def test_mktemp_ohne_festen_pfad_ist_unbestimmt(self):
        # Mit `-p`, Pfadvorlage oder `--tmpdir` steht der Ort nicht fest; ein Platzhalter dafür ließe `git stash` im
        # echten Repo durch (cwd).
        for befehl in ('d=$(mktemp -d -p /x) && cd "$d" && git stash',
                       'd=$(mktemp -d /x/y.XXXX) && cd "$d" && git stash',
                       'd=$(mktemp --tmpdir -d) && cd "$d" && git stash'):
            with self.subTest(befehl=befehl):
                self.gesperrt(befehl, self.echt, UNBEKANNT)


class NsGitOhneNaht(unittest.TestCase):
    """Ohne `NS_HOOK_ECHT`: das echte Repo dieser Testdatei (Haupt-Checkout) bleibt gesperrt. Eine zu weite Temp-Wurzel
    (z. B. `realpath("")` = cwd bei leerem `TMPDIR`) schaltete NS-GIT im Echtbetrieb ab, und die Naht verdeckt das."""

    def test_git_stash_gesperrt(self):
        haupt = haupt_checkout()
        for env, eingabe in (({}, {}), ({"TMPDIR": ""}, {"scratchpad_dir": ""})):
            with self.subTest(env=env, eingabe=eingabe):
                code, _out, err = starte("bash", {"tool_input": {"command": "git stash"}, "cwd": haupt, **eingabe},
                                         env=env, cwd=haupt)
                self.assertEqual(code, 2, err)
                self.assertIn("NS-GIT: ", err)
                self.assertIn(f"({os.path.realpath(haupt)})", err)

    def test_worktree_unter_temp_wurzel_gilt_als_echt(self):
        # `--git-common-dir` des Worktrees liegt im echten Repo, auch wenn der Worktree selbst unter einer Temp-Wurzel
        # steht: Die Art folgt dem Repo, nicht dem Ort. Das echte Repo liegt hier ohne Naht außerhalb der Temp-Wurzeln.
        d = tempfile.mkdtemp(dir=HIER, prefix=".hooktest-")
        self.addCleanup(shutil.rmtree, d, True)
        wt_basis = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, wt_basis, True)
        wt = os.path.join(wt_basis, "wt")
        git_roh(echtes_repo(d), "worktree", "add", "-q", wt, "-b", "wt")
        code, _out, err = starte("bash", {"tool_input": {"command": f"git -C {wt} stash"}, "cwd": "/"})
        self.assertEqual(code, 2, err)
        self.assertIn("NS-GIT: ", err)
        self.assertTrue(any(f"({o})" in err for o in (wt, os.path.realpath(wt))), err)


class NsGitGehaertet(NsGitBasis):
    """Der Hook sperrt, wenn git nicht rechtzeitig antwortet oder nichts Brauchbares liefert."""

    def spion(self, inhalt):
        verz = os.path.join(self.basis, "spion")
        os.makedirs(verz)
        skript = os.path.join(verz, "git")
        with open(skript, "w", encoding="utf-8") as datei:
            datei.write("#!/bin/sh\n" + inhalt)
        os.chmod(skript, os.stat(skript).st_mode | stat.S_IXUSR)
        return {"PATH": verz + os.pathsep + os.environ["PATH"]}

    def test_geerbte_git_umgebung_verbirgt_das_repo_nicht(self):
        # Geerbte git-Umgebung würde das Ergebnis verfälschen: GIT_DIR zeigte auf das Wegwerf-Repo (frei),
        # GIT_CEILING_DIRECTORIES verbärge das echte Repo („kein Repo“ → frei). Die übrige Härtung der git-Aufrufe
        # (Filter, fsmonitor, Locale, GIT_WORK_TREE/GIT_INDEX_FILE) prüft Task 5 über `git status`.
        unter = os.path.join(self.echt, "unter")
        os.makedirs(unter)
        env = dict(GIT_DIR=f"{self.wegwerf}/.git", GIT_CEILING_DIRECTORIES=self.echt)
        self.gesperrt("git stash", unter, unter, env=env)

    def test_lokalisiertes_git_gilt_nicht_als_fehler(self):
        # Ohne `LC_ALL=C` im git-Aufruf meldete ein übersetztes git „kein Git-Repository“. „not a git repository“ bliebe
        # unerkannt, und jeder gesperrte Befehl in einem Ordner ohne Repo (frisches `mktemp -d`) endete im NS-HOOK.
        env = self.spion('case "$*" in *config*) exit 1;; esac\n'
                         'if [ "$LC_ALL" = C ]; then m="not a git repository (or any of the parent directories): .git"\n'
                         'else m="kein Git-Repository (oder irgendein Elternverzeichnis): .git"; fi\n'
                         'echo "fatal: $m" >&2\nexit 128\n')
        ordner = os.path.join(self.basis, "ohne-repo")
        os.makedirs(ordner)
        self.frei("git stash", ordner, env=env)

    def test_timeout_sperrt_mit_ns_hook(self):
        env = self.spion("exec sleep 60\n")
        start = time.monotonic()
        code, _out, err = self.lauf("git stash", self.echt, env=env)
        self.assertEqual(code, 2, err)
        self.assertIn("NS-HOOK: Prüfung fehlgeschlagen (git nicht rechtzeitig fertig)", err)
        self.assertLess(time.monotonic() - start, 20)

    def test_leere_ausgabe_sperrt_mit_ns_hook(self):
        # git meldet Erfolg ohne Pfad: Das ist kein Repo-Befund.
        code, _out, err = self.lauf("git stash", self.echt, env=self.spion("exit 0\n"))
        self.assertEqual(code, 2, err)
        self.assertIn("NS-HOOK: Prüfung fehlgeschlagen (git rev-parse in", err)

    def test_git_nicht_startbar_sperrt_mit_ns_hook(self):
        code, _out, err = self.lauf("git stash", self.echt, env={"PATH": "/nichtda"})
        self.assertEqual(code, 2, err)
        self.assertIn("NS-HOOK: Prüfung fehlgeschlagen (git nicht startbar", err)


class NichtZerlegbar(unittest.TestCase):
    """Ein Zerlegungsfehler darf git nicht still durchlassen und harmlose Befehle nicht sperren (TF1-D6)."""

    def test_mit_regelwort_gesperrt(self):
        code, _out, err = bash("git status 'x")
        self.assertEqual(code, 2, err)
        self.assertIn("NS-HOOK: Befehl nicht sicher zerlegbar (", err)
        self.assertIn("'git'", err)

    def test_ohne_regelwort_frei(self):
        code, out, err = bash("echo 'x")
        self.assertEqual((code, out, err), (0, "", ""))


class KleinsteGueltigeEingabe(unittest.TestCase):
    """Positivkontrolle: Ohne sie bestünden die Sperr-Tests auch mit einem Hook, der alles blockt."""

    def test_jeder_modus_laesst_durch(self):
        eingaben = {"bash": {"tool_input": {"command": ""}}}
        for modus in MODI:
            with self.subTest(modus=modus):
                code, out, err = starte(modus, eingaben.get(modus, {}))
                self.assertEqual((code, out, err), (0, "", ""))


if __name__ == "__main__":
    unittest.main()
