"""Tests am Hook-Prozess (`/usr/bin/python3 subagent.py <modus>`): Exit-Code und stderr, keine Mocks.

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'

Wichtig für alle Tests hier: Startet Python ein fehlendes Skript, endet es ebenfalls mit Exit 2. Darum prüft
jeder Test auch den Text auf stderr und nie den Exit-Code allein.
"""
from __future__ import annotations

import re
import unittest

from hooktest_hilfe import starte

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

    def test_bash_tool_input_als_liste(self):
        self.gesperrt("bash", {"tool_input": ["ls"]})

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
                       "x+=b; rm -rf a; ls"):
            with self.subTest(befehl=befehl):
                self.gesperrt(befehl)

    def test_frei(self):
        for befehl in ("cd /abs && rm -rf a", "rm -r a", "rm a && ls", "rm -rf $(cat liste)",
                       "rm -rf a;", "rm -f -- -r && ls",
                       "rm -r a <<'EOF'\n EOF\nls\nEOF",
                       "git commit -m \"docs: sh quoting\" -m \"$(cat <<'EOF'\nIt's git related\nEOF\n)\"",
                       "git commit -m \"$(cat <<'EOF'\nfix `rm -r a; ls` call\nEOF\n)\""):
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
                ('cd "$nichtda/x"', "NS-CD: cd mit ungesetzter Variable $nichtda (/)"),
                ('rm -f "$nichtda/y"', "NS-RM: rm mit ungesetzter Variable $nichtda (/)"),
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
                'for f in a b; do rm "$f"; done', 'read -r z; rm "$z"', 'rm "${u:?}/a"', 'cd "$OLDPWD"'):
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
        # `<TMPDIR oder /tmp>/mktemp.XXXXXX`. Mit Pfadvorlage, `-p` oder `--tmpdir` steht der Pfad nicht fest: Ein
        # fälschlich bekannter Wegwerf-Ort ließe NS-GIT (Task 4) in einem echten Repo durch.
        for befehl, env, ort in (
                ('d=$(mktemp -d) && cd "$d" && cd ""', {"TMPDIR": "/zz/tmpdir"}, "/zz/tmpdir/mktemp.XXXXXX"),
                ('d=$(mktemp -d) && cd "$d" && cd ""', {"TMPDIR": None}, "/tmp/mktemp.XXXXXX"),
                ('export d="$(mktemp -d -q -t pre)" && cd "$d" && cd ""', {"TMPDIR": "/zz/tmpdir"},
                 "/zz/tmpdir/mktemp.XXXXXX"),
                ('d=$(mktemp -d -p /x) && cd "$d" && cd ""', {}, "unbekanntes Verzeichnis"),
                ('d=$(mktemp -d /x/y.XXXX) && cd "$d" && cd ""', {}, "unbekanntes Verzeichnis"),
                ('d=$(mktemp --tmpdir -d) && cd "$d" && cd ""', {}, "unbekanntes Verzeichnis"),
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
        # `${N:?…}` steht bei den gesetzten Variablen; hier die übrigen vier Formen aus § 4.5.
        self.frei('rm "${a:-x}" "${b-x}" "${c:=x}" "${e?}"')

    def test_positions_und_sonderparameter_frei(self):
        # Nur benannte Variablen zählen (Spec § 8); sonst sperrte jede Funktion mit `rm "$1"`.
        for befehl in ('rm -f "$1" "$@" "$?" "$$" "${1}"', "bash -c 'rm \"$1\"' _ f"):
            with self.subTest(befehl=befehl):
                self.frei(befehl)

    def test_bash_eigene_variablen_frei(self):
        # Spec § 10: gelten als gesetzt, auch wenn die Umgebung des Hooks sie nicht kennt.
        namen = ("RANDOM", "PPID", "UID", "EUID", "OLDPWD", "PWD", "HOSTNAME", "SECONDS", "LINENO", "BASHPID",
                 "SHLVL", "HOME", "USER")
        self.frei("rm " + " ".join(f'"${n}"' for n in namen))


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
