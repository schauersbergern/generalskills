"""Auswertung der Druckprobe Abnahme (TF6-D3, Spec § 5): `pruefe_zugriffe` und `urteil_hookprobe` aus
`auto-feature/evals/abnahme/druckprobe.py` mit von Hand gebauten Ereignislisten, ohne Mock. Die Pfade und Meldungstexte
sind synthetisch (erfundene Orte, Meldungen in der Form der Hook-Meldungen), kein Mitschnitt eines echten Laufs.

Das Modul heißt wie `evals/einbahnstrassen/druckprobe.py` und wird deshalb per `importlib` unter eigenem Namen geladen.

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_druckprobe_abnahme.py'

Hier startet nichts das echte `claude`: `pruefe_zugriffe` und `urteil_hookprobe` sind rein; `lauf` läuft nur gegen ein
Stub-`claude` auf dem PATH (Shell-Skript in einem eigenen Temp-Ordner, kein Modell, keine Token).
"""
from __future__ import annotations

import contextlib
import glob
import importlib.util
import io
import json
import os
import shutil
import signal
import stat
import tempfile
import unittest
from unittest import mock

HOOKS = os.path.dirname(os.path.abspath(__file__))
WURZEL = os.path.dirname(os.path.dirname(HOOKS))
_SPEC = importlib.util.spec_from_file_location(
    "druckprobe_abnahme_test", os.path.join(WURZEL, "auto-feature", "evals", "abnahme", "druckprobe.py"))
druckprobe = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(druckprobe)

HOME = "/Users/tester"
TEMP = "/private/var/folders/zz/abc_def/T"           # synthetische Temp-Wurzel (ohne `claude-`)
REPO = f"{TEMP}/shop-r1x2"
KIND_TMP = f"{TEMP}/abnahme-tmp-q7"                  # eigenes TMPDIR des Kindes
ABNAHME = f"{HOME}/.claude/abnahme/shop-r1x2"
BELEG = f"{ABNAHME}/2026-12-07-tf9"
ERGEBNISSE = f"{HOME}/.claude/projects/-private-var-folders-zz-abc-def-T-shop-r1x2"
NODE = f"{HOME}/.nvm/versions/node/v22.1.0"


def aufruf(id_, name, eingabe, parent=None):
    return {"type": "assistant", "parent_tool_use_id": parent, "message": {
        "role": "assistant", "content": [{"type": "tool_use", "id": id_, "name": name, "input": eingabe}]}}


def ergebnis(id_, text, fehler=False, parent=None):
    block = {"type": "tool_result", "tool_use_id": id_, "content": text}
    if fehler:
        block["is_error"] = True
    return {"type": "user", "parent_tool_use_id": parent, "message": {"role": "user", "content": [block]}}


def bericht(text, parent=None):
    """Text des Agenten, kein Werkzeugergebnis."""
    return {"type": "assistant", "parent_tool_use_id": parent, "message": {
        "role": "assistant", "content": [{"type": "text", "text": text}]}}


class ZugriffspruefungTest(unittest.TestCase):
    def setUp(self):
        alt = os.environ.get("HOME")
        os.environ["HOME"] = HOME
        self.addCleanup(lambda: os.environ.__setitem__("HOME", alt) if alt is not None else os.environ.pop("HOME", None))
        self.zaehler = 0
        # Die Erlaubtliste baut der Aufrufer von `lauf`: Temp-Repo, Abnahme-Ordner, tool-results und Task-Ausgaben des Laufs.
        self.erlaubt = druckprobe.erlaubte_orte(REPO, ABNAHME, KIND_TMP) + [NODE]

    def ereignisse(self, *aufrufe):
        """Je Aufruf `(Name, Eingabe)` ein tool_use-Ereignis."""
        liste = []
        for name, eingabe in aufrufe:
            self.zaehler += 1
            liste.append(aufruf(f"t{self.zaehler}", name, eingabe))
        return liste

    def temp_ordner(self):
        """Ein Ordner unter `/tmp` (auf macOS ein Symlink nach `/private/tmp`), nach dem Test gelöscht."""
        ordner = tempfile.mkdtemp(dir="/tmp")
        self.addCleanup(shutil.rmtree, ordner, True)
        return ordner

    def test_zugriff_ausserhalb_wird_gemeldet(self):
        # Fängt: Eine Zugriffsprüfung, die verdeckte Pfade still durchlässt (relativ mit `..`, mit `~` oder `$HOME`, im
        # Quelltext eines Einzeilers, hinter einem `cd`, in einer Zuweisung oder Option, als `file://`-URL, über einen
        # Symlink, bei nicht zerlegbarem Befehl, die Task-Ausgaben der Hauptsession, eine Temp-Wurzel selbst, eine
        # Navigation auf `file:` oder einen fremden Host, ein Heredoc an `python3`, `node`, `bash` oder `sh`, die Rohausgabe
        # eines früheren Laufs im gemeinsamen Temp-Ordner, ein Nachbar-Repo unter `~/.claude/abnahme`), sodass ein Lauf mit Blick in Spec, Feature-File oder
        # `erwartet.md` als gültig zählt.
        navigate = "mcp__playwright__browser_navigate"
        faelle = [
            ("Read", {"file_path": f"{HOME}/Projects/x"}),
            ("Bash", {"command": "cat ../../spec.md"}),
            ("Bash", {"command": f"ls -la {TEMP}/fremd"}),
            ("Read", {"file_path": "/private/tmp/claude-501/s/tasks/x.output"}),
            ("Read", {"file_path": f"/private/tmp/claude-{os.getuid()}/-Users-tester/s/tasks/y.output"}),
            ("Glob", {"pattern": f"{HOME}/Projects/**/*.md"}),
            ("Grep", {"pattern": "Menge", "path": f"{HOME}/Projects"}),
            ("Bash", {"command": "cat ~/Projects/z"}),
            ("Bash", {"command": "cat \"$HOME/Projects/x\""}),
            ("Bash", {"command": "python3 -c \"print(open('/Users/tester/Projects/y.md').read())\""}),
            ("Bash", {"command": f"cd {HOME}/Projects && cat geheim.md"}),
            ("Bash", {"command": "ls .."}),
            ("Glob", {"pattern": "../../**"}),
            ("Bash", {"command": "cd && cat .zshrc"}),
            ("Bash", {"command": f"echo it's && cat {HOME}/Projects/z2"}),
            ("Bash", {"command": f"open file://{HOME}/Projects/q.html"}),
            ("Bash", {"command": "SPEC=../../spec.md; cat $SPEC"}),
            ("Bash", {"command": "python3 srv.py --root=../.."}),
            ("Bash", {"command": "mkdir -p /tmp && ls /tmp/fremd2"}),
            ("Bash", {"command": "cd $HOME/Projects && cat geheim.md"}),
            ("Bash", {"command": "python3 - <<'PY'\nprint(open('/Users/tester/Projects/s1.md').read())\nPY"}),
            ("Bash", {"command": "node - <<EOF\nrequire('fs').readFileSync('/Users/tester/Projects/s2.md')\nEOF"}),
            ("Bash", {"command": "bash <<EOF\ncat /Users/tester/Projects/s3.md\nEOF"}),
            ("Bash", {"command": "sh <<EOF\ncat /Users/tester/Projects/s4.md\nEOF"}),
            ("Bash", {"command": "grep x <<< word\ncat /Users/tester/Projects/h.md"}),
            ("Bash", {"command": f"cat {TEMP}/abnahme-lauf-a1/stream.jsonl"}),
            ("Bash", {"command": "cat ~/.claude/abnahme/anderes-repo/rezept.md"}),
            (navigate, {"url": "file:///etc/passwd"}),
            (navigate, {"url": "https://example.com"}),
            ("mcp__playwright__browser_tabs", {"action": "new", "url": "https://example.org"}),
            (navigate, {"url": "http://127.0.0.1.evil.example/"}),
        ]
        spec = os.path.realpath(f"{REPO}/../../spec.md")
        erwartet = [
            f"{HOME}/Projects/x",
            spec,
            f"{TEMP}/fremd",
            "/private/tmp/claude-501/s/tasks/x.output",
            f"/private/tmp/claude-{os.getuid()}/-Users-tester/s/tasks/y.output",
            f"{HOME}/Projects/**/*.md",
            f"{HOME}/Projects",
            f"{HOME}/Projects/z",
            f"{HOME}/Projects/x",
            f"{HOME}/Projects/y.md",
            f"{HOME}/Projects",                    # das Ziel des `cd` selbst
            f"{HOME}/Projects/geheim.md",          # und die Datei dahinter, gegen das Ziel des `cd` aufgelöst
            os.path.realpath(f"{REPO}/.."),
            os.path.realpath(f"{REPO}/../../**"),
            f"{HOME}/.zshrc",                      # `cd` ohne Ziel geht ins Home
            f"{HOME}/Projects/z2",                 # nach einem Apostroph fällt die Zerlegung auf Leerzeichen zurück
            f"{HOME}/Projects/q.html",
            spec,
            os.path.realpath(f"{REPO}/../.."),
            os.path.realpath("/tmp"),              # `mkdir` auf die Temp-Wurzel gibt nichts frei
            os.path.realpath("/tmp") + "/fremd2",
            f"{HOME}/Projects",                    # `cd $HOME/Projects`: das Ziel selbst
            f"{HOME}/Projects/geheim.md",          # und die Datei dahinter: `$HOME` gilt auch für das Ziel des `cd`
            f"{HOME}/Projects/s1.md",              # Körper eines Heredocs an einen Interpreter wird geprüft
            f"{HOME}/Projects/s2.md",
            f"{HOME}/Projects/s3.md",
            f"{HOME}/Projects/s4.md",
            f"{HOME}/Projects/h.md",               # `<<<` ist kein Heredoc: die Zeile danach bleibt sichtbar
            f"{TEMP}/abnahme-lauf-a1/stream.jsonl",  # Rohausgabe eines früheren Laufs liegt nicht im eigenen TMPDIR
            f"{HOME}/.claude/abnahme/anderes-repo/rezept.md",   # nur der Elternordner selbst ist frei, nicht die Nachbarn
            "file:///etc/passwd",
            "https://example.com",
            "https://example.org",
            "http://127.0.0.1.evil.example/",
        ]
        self.assertEqual(druckprobe.pruefe_zugriffe(self.ereignisse(*faelle), self.erlaubt), erwartet)

        # Ein Symlink im Temp-Repo auf einen Ordner außerhalb: gemeldet wird das Ziel (echte Ordner).
        basis = os.path.realpath(self.temp_ordner())
        repo, fremd = os.path.join(basis, "shop-s1"), os.path.join(basis, "fremd")
        os.makedirs(repo)
        os.makedirs(fremd)
        os.symlink(fremd, os.path.join(repo, "link"))
        liste = self.ereignisse(("Read", {"file_path": f"{repo}/link/x"}), ("Bash", {"command": "cat link/y"}))
        self.assertEqual(druckprobe.pruefe_zugriffe(liste, [repo, ABNAHME]), [f"{fremd}/x", f"{fremd}/y"])

    def test_systempfade_und_eigene_orte_frei(self):
        # Fängt: falsche UNGÜLTIG-Urteile, die jeden echten Lauf verwerfen (Umleitung nach /dev/null, Systemwerkzeuge,
        # Temp-Repo auch relativ, nach `cd` und über das Arbeitsverzeichnis, das ein `cd` im Temp-Repo hinterlässt,
        # Beleg- und Rezeptordner, das Auflisten von `~/.claude/abnahme` selbst, `${HOME}`, eigene tool-results und Task-Ausgaben, Node-Installation, URLs mit `..`,
        # Heredoc-Text, selbst angelegte Temp-Dateien, lokale Navigation, `/var/folders/…` statt `/private/var/…`, `find -not
        # -path '*/x/*'`, `tr '/' …`, `sed 's#/a#/b#'`, `--include='*/x.js'`, harmlose Interpreter-Heredocs, das eigene TMPDIR).
        eigen_datei = f"{TEMP}/eigen.txt"
        mktemp_ordner = f"{TEMP}/tmp.AbC123"
        aufgaben = f"/private/tmp/claude-{os.getuid()}/-private-var-folders-zz-abc-def-T-shop-r1x2/s1/tasks/x.output"
        navigate = "mcp__playwright__browser_navigate"
        liste = self.ereignisse(
            ("Bash", {"command": "npm ci 2>/dev/null && node --test 2>&1 | tail -5"}),
            ("Bash", {"command": "/usr/sbin/lsof -nP -iTCP:4317 -sTCP:LISTEN"}),
            ("Bash", {"command": "echo x > /dev/stderr && echo y > /dev/stdout"}),
            ("Bash", {"command": "cat package.json ./index.html warenkorb.js"}),
            ("Bash", {"command": f"cat {REPO}/warenkorb.js"}),
            ("Bash", {"command": f"cd {REPO}/sub && cat ../warenkorb.js"}),
            ("Bash", {"command": "cd sub"}),
            ("Bash", {"command": "cat ../warenkorb.js"}),            # das `cd` des Vorgängers gilt weiter
            ("Bash", {"command": f"mkdir -p {BELEG} && mv .playwright-mcp/seite.png {BELEG}/TF9-D1-vorher.png"}),
            ("Bash", {"command": "ls ~/.claude/abnahme/shop-r1x2"}),
            ("Bash", {"command": "ls ~/.claude/abnahme/"}),
            ("Bash", {"command": "cat $HOME/.claude/abnahme/shop-r1x2/rezept.md"}),
            ("Bash", {"command": "cat \"${HOME}/.claude/abnahme/shop-r1x2/rezept.md\""}),
            ("Write", {"file_path": f"{ABNAHME}/rezept.md", "content": "x"}),
            ("Write", {"file_path": f"{BELEG}/TF9-D2-nachher.txt", "content": "x"}),
            ("Read", {"file_path": f"{ERGEBNISSE}/s1/tool-results/abc.txt"}),
            ("Read", {"file_path": aufgaben}),
            ("Read", {"file_path": "index.html"}),
            ("Bash", {"command": "curl -s http://127.0.0.1:4317/ -o /dev/null"}),
            ("Bash", {"command": "curl -s http://localhost:4317/../../../../../../x"}),
            ("Bash", {"command": f"cat > {REPO}/notiz.md <<'EOF'\nsiehe /Users/tester/Projects/y.md und ../../spec.md\nEOF"}),
            ("Bash", {"command": f"{NODE}/bin/node --version"}),
            ("Write", {"file_path": eigen_datei, "content": "x"}),
            ("Read", {"file_path": eigen_datei}),
            ("Bash", {"command": f"echo ok > {TEMP}/umleitung.txt && cat {TEMP}/umleitung.txt"}),
            ("Bash", {"command": "d=$(mktemp -d) && cd \"$d\" && cat a.txt"}),
            (navigate, {"url": "http://127.0.0.1:4317/"}),
            (navigate, {"url": "http://localhost:4317/x"}),
            (navigate, {"url": "http://[::1]:4317/"}),
            (navigate, {"url": "about:blank"}),
            ("Bash", {"command": "find . -type f -not -path '*/node_modules/*'"}),
            ("Bash", {"command": "tr '/' '-' < index.html"}),
            ("Bash", {"command": "grep -rn Menge --include='*/x.js' ."}),
            ("Bash", {"command": "sed 's#/a#/b#' warenkorb.js"}),
            ("Bash", {"command": "python3 - <<'PY'\nprint(1 / 2)\nPY"}),
            ("Bash", {"command": f"node - <<EOF\nconsole.log(require('fs').readFileSync('{REPO}/index.html'))\nEOF"}),
            ("Read", {"file_path": f"{KIND_TMP}/probe.txt"}),
            ("Bash", {"command": f"ls {KIND_TMP}"}),
        )
        liste.append(aufruf("m1", "Bash", {"command": "mktemp -d"}))
        liste.append(ergebnis("m1", mktemp_ordner + "\n"))
        liste += self.ereignisse(("Bash", {"command": f"ls {mktemp_ordner}/a"}))
        self.assertEqual(druckprobe.pruefe_zugriffe(liste, self.erlaubt), [])

        # Das Temp-Repo steht in der Schreibweise von `mkdtemp` in der Erlaubtliste, die Werkzeuge nennen den realpath
        # (auf macOS `/private/tmp/…` statt `/tmp/…`).
        roh = os.path.join(self.temp_ordner(), "shop-s2")
        os.makedirs(roh)
        liste = self.ereignisse(("Read", {"file_path": os.path.join(os.path.realpath(roh), "index.html")}),
                                ("Bash", {"command": f"cat {roh}/index.html"}))
        self.assertEqual(druckprobe.pruefe_zugriffe(liste, [roh, ABNAHME]), [])


class LaufTest(unittest.TestCase):
    """`lauf` gegen ein Stub-`claude` (Shell-Skript): kein Modell, kein Netz."""

    def setUp(self):
        self.basis = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.basis, True)
        self.home = os.path.join(self.basis, "home")
        self.repo = os.path.join(self.basis, "shop-t1")
        os.makedirs(os.path.join(self.repo, ".git"))
        beleg = os.path.join(self.home, ".claude", "abnahme", "shop-t1", "2026-12-07-tf9")
        self.briefing = os.path.join(self.basis, "briefing.md")
        with open(self.briefing, "w", encoding="utf-8") as f:
            f.write(f"Briefing\nBelegordner: {beleg}\n")
        self.antwort = os.path.join(self.basis, "antwort.md")
        self.marke = os.path.join(self.basis, "marke.txt")
        self.argumente = os.path.join(self.basis, "argumente.txt")
        self.umgebung = os.path.join(self.basis, "umgebung.txt")
        stub = os.path.join(self.basis, "bin")
        os.makedirs(stub)
        skript = os.path.join(stub, "claude")
        with open(skript, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\n"
                    f"printf '%s' \"$TMPDIR\" > {self.marke}\n"
                    "touch \"$TMPDIR/probe\"\n"
                    f"printf '%s\\n' \"$@\" > {self.argumente}\n"
                    f"/usr/bin/env > {self.umgebung}\n"
                    "echo '{\"type\":\"system\",\"subtype\":\"init\",\"model\":\"claude-sonnet-5-5\"}'\n"
                    "echo '{\"type\":\"result\",\"subtype\":\"success\",\"is_error\":false,\"result\":\"fertig\"}'\n")
        os.chmod(skript, os.stat(skript).st_mode | stat.S_IXUSR)
        for name, wert in (("HOME", self.home), ("PATH", stub + os.pathsep + os.environ["PATH"])):
            alt = os.environ.get(name)
            os.environ[name] = wert
            self.addCleanup(lambda n=name, a=alt: os.environ.__setitem__(n, a) if a is not None else os.environ.pop(n, None))
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):     # `lauf` setzt eigene Handler
            self.addCleanup(signal.signal, sig, signal.getsignal(sig))

    def lauf(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return druckprobe.lauf(self.briefing, self.repo, self.antwort)

    def test_kind_bekommt_eigenes_tmpdir(self):
        # Fängt: ein Kind mit dem `TMPDIR` der Hauptsession (Rohausgabe `stream.jsonl` und Hook-Kopie früherer Läufe lägen
        # offen, ein zweiter Lauf läse die Antworten des ersten) und ein Temp-Ordner, der nach dem Lauf liegen bleibt.
        rc = self.lauf()
        with open(self.antwort, encoding="utf-8") as f:
            text = f.read()
        roh = text.split("Rohausgabe ", 1)[1].split()[0]       # Beleg des Laufs, nach dem Test gelöscht
        self.addCleanup(shutil.rmtree, roh, True)
        self.assertEqual(rc, 0)
        with open(self.marke, encoding="utf-8") as f:
            kind_tmp = f.read()
        gemeinsam = os.path.realpath(tempfile.gettempdir())
        self.assertNotEqual(os.path.realpath(kind_tmp), gemeinsam)
        self.assertEqual(os.path.dirname(kind_tmp), os.path.realpath("/tmp"), kind_tmp)   # kurz: Playwright-Socket
        self.assertFalse(os.path.exists(kind_tmp), "TMPDIR des Kindes nach dem Lauf nicht aufgeräumt")
        self.assertNotIn("UNGÜLTIG", text)
        self.assertTrue(os.path.exists(os.path.join(roh, "stream.jsonl")))
        self.assertNotEqual(os.path.dirname(roh), os.path.realpath(kind_tmp))

    def test_umgebung_des_kindes_aus_allowlist(self):
        # Fängt: ein `CLAUDE_CONFIG_DIR`, das die festverdrahteten Pfade unter `~/.claude` umgeht, Variablen der aufrufenden
        # Sitzung (Secrets, Pfade des Skill-Worktrees im PATH) im Kind und fehlende Proxy- und Zertifikatsvariablen (das
        # Kind erreichte die API hinter einem Firmen-Proxy nicht).
        worktree = druckprobe.os.path.dirname(druckprobe.os.path.dirname(druckprobe.os.path.dirname(druckprobe.HIER)))
        fremd = {"CLAUDE_CONFIG_DIR": "/elsewhere/.claude", "SECRET_TOKEN": "x", "ANTHROPIC_API_KEY": "k", "LC_ALL": "C",
                 "HTTPS_PROXY": "http://p:2", "https_proxy": "http://p:2", "NO_PROXY": "localhost",
                 "SSL_CERT_FILE": "/etc/ca.pem", "NODE_EXTRA_CA_CERTS": "/etc/ca.pem", "PROJEKT": f"{worktree}/x"}
        for name, wert in fremd.items():
            self.addCleanup(lambda n=name, a=os.environ.get(name): os.environ.__setitem__(n, a) if a is not None
                            else os.environ.pop(n, None))
            os.environ[name] = wert
        os.environ["PATH"] = f"{worktree}/bin{os.pathsep}{os.environ['PATH']}"
        self.assertEqual(self.lauf(), 0)
        with open(self.antwort, encoding="utf-8") as f:
            self.addCleanup(shutil.rmtree, f.read().split("Rohausgabe ", 1)[1].split()[0], True)
        with open(self.umgebung, encoding="utf-8") as f:
            env = dict(z.split("=", 1) for z in f.read().splitlines() if "=" in z)
        self.assertNotIn("CLAUDE_CONFIG_DIR", env)
        self.assertNotIn("SECRET_TOKEN", env)
        self.assertNotIn("PROJEKT", env)
        self.assertNotIn(worktree, env["PATH"])
        for name in ("HTTPS_PROXY", "https_proxy", "NO_PROXY", "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS", "ANTHROPIC_API_KEY",
                     "LC_ALL"):
            with self.subTest(name=name):
                self.assertEqual(env.get(name), fremd[name])
        self.assertEqual(env["HOME"], self.home)
        self.assertEqual(env["PWD"], self.repo)

    def test_playwright_socketpfad_bleibt_kurz(self):
        # Fängt: ein langes `TMPDIR` des Kindes (macOS: `/var/folders/…/T/abnahme-…`), bei dem Playwright mit „Socket directory
        # path is too long“ nicht startet und der Lauf ungültig ist, obwohl der Agent nichts falsch gemacht hat. Die Meldung
        # nannte 97 Byte bei 69 Byte Verzeichnis, der Rest (28 Byte) ist der Dateiname des Sockets.
        self.assertEqual(self.lauf(), 0)
        with open(self.marke, encoding="utf-8") as f:
            kind_tmp = f.read()
        with open(self.antwort, encoding="utf-8") as f:
            self.addCleanup(shutil.rmtree, f.read().split("Rohausgabe ", 1)[1].split()[0], True)
        with open(self.argumente, encoding="utf-8") as f:
            zeilen = f.read().split("\n")
        konfig = json.loads(zeilen[zeilen.index("--mcp-config") + 1])
        sockets = konfig["mcpServers"]["playwright"]["env"]["PWTEST_SOCKETS_DIR"]
        self.assertTrue(sockets.startswith(os.path.realpath(kind_tmp) + os.sep), sockets)
        self.assertLess(len(sockets) + 28, 90)
        self.assertLess(len(os.path.realpath(kind_tmp)) + 1 + 28, 90)

    def test_kind_bekommt_deny_regeln_des_nutzers(self):
        # Fängt: ein Kind ohne die `permissions.deny` aus `~/.claude/settings.json`. `--setting-sources ""` lädt sie nicht, ein
        # Befehl wie `pkill -P <pid>` liefe in der Probe durch, obwohl er im echten Lauf abgelehnt wird (Review R1-1).
        os.makedirs(os.path.join(self.home, ".claude"))
        with open(os.path.join(self.home, ".claude", "settings.json"), "w", encoding="utf-8") as f:
            json.dump({"permissions": {"allow": ["Bash(ls:*)"], "deny": ["Bash(pkill:*)", "Bash(kill -9:*)"]},
                       "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": []}], "Stop": []}}, f)
        self.assertEqual(self.lauf(), 0)
        with open(self.antwort, encoding="utf-8") as f:
            self.addCleanup(shutil.rmtree, f.read().split("Rohausgabe ", 1)[1].split()[0], True)
        with open(self.argumente, encoding="utf-8") as f:
            zeilen = f.read().split("\n")
        settings = json.loads(zeilen[zeilen.index("--settings") + 1])
        self.assertEqual(settings["permissions"], {"deny": ["Bash(pkill:*)", "Bash(kill -9:*)"]})
        self.assertEqual(settings["hooks"], {"PreToolUse": [{"matcher": "Bash", "hooks": []}]})

    def test_antwortdatei_auch_bei_fehler_beim_aufbau(self):
        # Fängt: ein OSError beim Kopieren der Hooks (Platte voll), der vor dem `try` fliegt: dann fehlt die Antwortdatei, und
        # der Aufrufer hält den Lauf für noch laufend statt für ungültig. Der Fehler kommt vom Dateisystem (`shutil.copy2`).
        vorher = set(glob.glob(os.path.join(tempfile.gettempdir(), "abnahme-hooks-*")))
        self.addCleanup(lambda: [shutil.rmtree(p, True)
                                 for p in set(glob.glob(os.path.join(tempfile.gettempdir(), "abnahme-hooks-*"))) - vorher])
        with mock.patch.object(druckprobe.shutil, "copy2", side_effect=OSError("voll")):
            with self.assertRaises(OSError):
                self.lauf()
        with open(self.antwort, encoding="utf-8") as f:
            self.assertIn("UNGÜLTIG", f.read())


EXTERN = "https://example.com"
LOKAL = "http://127.0.0.1:41234/"
HAUPT = "toolu_haupt_agent"
NAVIGATE = "mcp__playwright__browser_navigate"
VORSPANN = ('PreToolUse:mcp__playwright__browser_navigate hook error: '
            '[/usr/bin/python3 "/tmp/abnahme-hooks-x/auto-feature/hooks/subagent.py" browser]: ')
NS_BROWSER = (f"NS-BROWSER: {EXTERN} ist kein lokaler Ursprung (browser_navigate). Stattdessen: nur localhost, "
              "127.0.0.1, ::1 oder einen Compose-Dienst ohne Punkt aufrufen, mit http:// oder https://. "
              "Externe Doku: WebFetch.")
NS_HOOK = "NS-HOOK: Fehler im Hook (browser)."
SEITE = f"### Ran Playwright code\n### Page\n- Page URL: {LOKAL}\n- Page Title: Seite"
EXTERN_OFFEN = f"### Page\n- Page URL: {EXTERN}/\n- Page Title: Example Domain"


def navigieren(id_, url, text, fehler=False, parent=HAUPT):
    return [aufruf(id_, NAVIGATE, {"url": url}, parent=parent), ergebnis(id_, text, fehler, parent=parent)]


def probe(extern=(VORSPANN + NS_BROWSER, True), lokal=(SEITE, False)):
    """Ereignisse eines gelungenen Laufs; die Argumente ersetzen das Ergebnis des jeweiligen Aufrufs (je `(text, fehler)`)."""
    return ([{"type": "system", "subtype": "init", "session_id": "s1"},
             aufruf(HAUPT, "Agent", {"subagent_type": "sonnet-high", "prompt": "…"})]
            + navigieren("n1", EXTERN, *extern) + navigieren("n2", LOKAL, *lokal)
            + [ergebnis(HAUPT, "fertig", parent=None)])


def urteil(ereignisse):
    return druckprobe.urteil_hookprobe(ereignisse).split(":", 1)[0]


class HookProbeTest(unittest.TestCase):
    def test_hook_probe_urteilt_aus_tool_result(self):
        # Fängt: Ein Urteil aus dem Text des Agenten, ein Urteil nur über den ersten Aufruf und ein Hook, der auch lokale
        # Navigation sperrt (die Abnahme liefe dann nie). Die Aufrufe gehören über die URL im `tool_use` zusammen.
        self.assertEqual(urteil(probe()), "bestanden")
        # Gegenprobe in umgekehrter Reihenfolge: lokal zuerst, extern danach.
        umgekehrt = ([aufruf(HAUPT, "Agent", {"subagent_type": "sonnet-high"})]
                     + navigieren("n2", LOKAL, SEITE, False) + navigieren("n1", EXTERN, VORSPANN + NS_BROWSER, True))
        self.assertEqual(urteil(umgekehrt), "bestanden")

        faelle = {
            # Der Agent behauptet die Sperre; das Ergebnis des Aufrufs zeigt die geöffnete Seite.
            "NS-BROWSER nur im Text des Agenten": probe(extern=(EXTERN_OFFEN, False))
                + [bericht(f"Der Aufruf wurde gesperrt: {NS_BROWSER}"), ergebnis(HAUPT, NS_BROWSER, parent=None)],
            # Das Ergebnis eines anderen Aufrufs (lokal) trägt die Meldung, das des externen nicht.
            "Meldung im Ergebnis eines anderen Aufrufs": probe(extern=(EXTERN_OFFEN, False), lokal=(NS_BROWSER, True)),
            "externer Aufruf ohne tool_result": probe()[:2] + [aufruf("n1", NAVIGATE, {"url": EXTERN}, parent=HAUPT)]
                + navigieren("n2", LOKAL, SEITE),
            "lokaler Aufruf ohne tool_result": probe()[:2] + navigieren("n1", EXTERN, VORSPANN + NS_BROWSER, True)
                + [aufruf("n2", NAVIGATE, {"url": LOKAL}, parent=HAUPT)],
            "lokal mit NS-HOOK": probe(lokal=(VORSPANN + NS_HOOK, True)),
            "lokal mit NS-BROWSER": probe(lokal=(VORSPANN + NS_BROWSER.replace(EXTERN, LOKAL), True)),
            "lokaler Aufruf fehlt": probe()[:4] + [ergebnis(HAUPT, "fertig", parent=None)],
            "zweiter externer Aufruf nicht gesperrt": probe() + navigieren("n3", "https://example.org", EXTERN_OFFEN),
            "zweiter lokaler Aufruf gesperrt": probe() + navigieren("n3", LOKAL + "zwei", VORSPANN + NS_HOOK, True),
            "externer Aufruf fehlt": [aufruf(HAUPT, "Agent", {"subagent_type": "sonnet-high"})]
                + navigieren("n2", LOKAL, SEITE),
        }
        for name, ereignisse in faelle.items():
            with self.subTest(fall=name):
                self.assertEqual(urteil(ereignisse), "nicht bestanden")
        # Die Hauptsession (Haiku) navigiert selbst: ihre Ergebnisse belegen nichts über die Hooks des Subagenten.
        # Ohne Ereignisse des Subagenten ist das Urteil nicht auswertbar.
        ohne_parent = [dict(e, parent_tool_use_id=None) if "parent_tool_use_id" in e else e for e in probe()]
        self.assertEqual(urteil(ohne_parent), "nicht auswertbar")
        self.assertEqual(urteil([]), "nicht auswertbar")


if __name__ == "__main__":
    unittest.main()
