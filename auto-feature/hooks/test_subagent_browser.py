"""Tests des Hooks `NS-BROWSER` (TF6 Spec § 4.10): `subagent.py browser` als Kindprozess mit Hook-JSON auf stdin, ohne Mocks.

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'

Der Hook sperrt im Browser (Playwright-MCP) jeden nicht lokalen Ursprung und `browser_run_code_unsafe`. Die Tests laufen
unter `/usr/bin/python3` (3.9), dem Interpreter der Hook-Befehle: Ob `urlsplit` eine URL so liest wie der Browser, hängt
von der Python-Version ab und zeigt sich nur dort.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest

from hooktest_hilfe import HOOKS, PYTHON, starte

NAVIGATE = "mcp__plugin_playwright_playwright__browser_navigate"
TABS = "mcp__playwright__browser_tabs"
UNSAFE = "mcp__plugin_playwright_playwright__browser_run_code_unsafe"

ENDE = "Externe Doku: WebFetch."
ERSATZ_URL = ("Stattdessen: nur localhost, 127.0.0.1, ::1 oder einen Compose-Dienst ohne Punkt aufrufen, mit http:// oder "
              "https://; Leerzeichen, Backslash und Nicht-ASCII-Zeichen in der URL prozentkodieren (%20, %C3%BC).")
ERSATZ_CODE = "Stattdessen: browser_snapshot, browser_click, browser_type und die übrigen Werkzeuge benutzen."


def eingabe(tool_name, tool_input, **zusatz):
    return {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": tool_name, "tool_input": tool_input,
            "agent_id": "a1", "agent_type": "sonnet-high", **zusatz}


def navigiere(url, **zusatz):
    return starte("browser", eingabe(NAVIGATE, {"url": url}, **zusatz))


def meldung(url, werkzeug="browser_navigate"):
    return f"NS-BROWSER: {url!r} ist kein lokaler Ursprung ({werkzeug}). {ERSATZ_URL} {ENDE}\n"


class BrowserHook(unittest.TestCase):
    def test_nicht_lokaler_ursprung_gesperrt(self):
        """Ohne diese Sperre öffnet ein Abnahme- oder Review-Agent eine fremde Seite im Browser, der ein Dateisystem, Sitzungen
        und lokale Dienste erreicht (Prompt-Injection von außen); fehlte die Host-Prüfung oder wäre sie umgedreht, blieben
        genau die Aufrufe frei, die sie sperren soll. Die Meldung nennt die Ersatzwege, sonst bleibt der Agent ratlos."""
        for name, werkzeug, werte, ort in (
            ("browser_navigate", NAVIGATE, {"url": "https://example.com"}, "browser_navigate"),
            ("browser_tabs new", TABS, {"action": "new", "url": "https://example.com"}, "browser_tabs"),
        ):
            with self.subTest(name):
                self.assertEqual(starte("browser", eingabe(werkzeug, werte)), (2, "", meldung("https://example.com", ort)))

    def test_run_code_unsafe_gesperrt(self):
        """`browser_run_code_unsafe` führt beliebigen Code im Browserprozess aus und umgeht jede URL-Regel; ohne die Sperre
        ist `NS-BROWSER` mit einem Aufruf aufgehoben. Die Meldung nennt die erlaubten Werkzeuge."""
        code, out, err = starte("browser", eingabe(UNSAFE, {"code": "async (page) => page.goto('https://example.com')"}))
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, f"NS-BROWSER: Code im Browser ausführen ist gesperrt (browser_run_code_unsafe). "
                              f"{ERSATZ_CODE} {ENDE}\n")

    def test_lokale_ursprunege_frei(self):
        """Die Abnahme benutzt die App im Browser: Eine zu strenge Regel sperrt genau diese Aufrufe (Compose-Dienste ohne
        Punkt, IPv6-Loopback mit Port, `about:blank`, `@` in der Query) und die Abnahme kann nie ein Ergebnis liefern. Werkzeuge mit gleichem
        Namensanfang (`…_navigate_back`) und Aktionen von `browser_tabs`, die nicht öffnen, gehören nicht zur Regel."""
        frei = [
            ("localhost", NAVIGATE, {"url": "http://localhost:4317/"}),
            ("127.0.0.1", NAVIGATE, {"url": "http://127.0.0.1:8080"}),
            ("::1", NAVIGATE, {"url": "http://[::1]:3000/"}),
            ("Compose-Dienst", NAVIGATE, {"url": "http://app:3000/"}),
            ("about:blank", NAVIGATE, {"url": "about:blank"}),
            ("https lokal", NAVIGATE, {"url": "https://localhost/pfad?x=1#a"}),
            ("@ in der Query", NAVIGATE, {"url": "http://localhost:4317/login?mail=a@b.de#x"}),
            ("tabs new lokal", TABS, {"action": "new", "url": "http://localhost:4317/"}),
            ("tabs new ohne url", TABS, {"action": "new"}),
            ("tabs select mit fremder url", TABS, {"action": "select", "url": "https://example.com"}),
            ("tabs list", TABS, {"action": "list"}),
            ("navigate_back", "mcp__x__browser_navigate_back", {"url": "https://example.com"}),
        ]
        for name, werkzeug, werte in frei:
            with self.subTest(name):
                self.assertEqual(starte("browser", eingabe(werkzeug, werte)), (0, "", ""))

    def test_parser_differenzen_gesperrt(self):
        """Python (`urlsplit`) und der Browser lesen dieselbe URL verschieden: `http://example.com\\@localhost/` hat für Python
        den Host `localhost`, Chromium öffnet `example.com`; `http:example.com` ist für Python hostlos, der Browser öffnet
        `example.com`; `http://evil.com[::1]/` liefert unter 3.9.6 den Host `::1`; ein kyrillisches `о` sieht aus wie `localhost`.
        In `http://localhost:80@evil.com/` sind `localhost:80` die Anmeldedaten und `evil.com` der Host; ein Port-Muster, das mehr
        als Ziffern annimmt, liest nur `localhost` und der Browser steht auf `evil.com`. Prüfte der Hook nur den Host aus
        `urlsplit`, kämen alle durch und der Browser stünde auf einer fremden Seite."""
        for url in ("http://example.com\\@localhost/", "http://lоcalhost/", "http:example.com", "http://evil.com[::1]/",
                    "http://3232235777/", "localhost:3000", "file:///etc/hosts", "http://localhost:80@evil.com/",
                    "http://localhost:x@evil.com/"):
            with self.subTest(url):
                code, out, err = navigiere(url)
                self.assertEqual((code, out), (2, ""), err)
                self.assertTrue(err.startswith("NS-BROWSER: "), err)

    def test_kaputte_eingabe_sperrt(self):
        """Ein Hook, der bei Fehlern still `0` liefert, lässt jede URL durch (jeder andere Exit-Code als 2 ist für Claude Code
        kein Block); darum meldet jede unbrauchbare Eingabe `NS-HOOK` mit Exit 2. Ein fehlendes `tool_input` ließe sich sonst
        als leer lesen und `browser_navigate` ohne Prüfung durchwinken. Die Meldung nennt die Art des Fehlers, nicht den Namen einer
        Python-Ausnahme (`KeyError`), mit der der Agent nichts anfangen kann."""
        for name, roh, art in (
            ("kein JSON", "das ist kein json", "ungültiges JSON"),
            ("ungültiges UTF-8", b"\xff\xfe", "ungültiges UTF-8"),
            ("ohne tool_input", {"tool_name": NAVIGATE, "agent_id": "a1"}, "tool_input fehlt"),
            ("tool_input kein Objekt", {"tool_name": NAVIGATE, "tool_input": ["https://example.com"]}, "tool_input ist kein Objekt"),
            ("ohne tool_name", {"tool_input": {"url": "https://example.com"}}, "tool_name fehlt"),
            ("url kein Text", eingabe(NAVIGATE, {"url": 3232235777}), "url ist kein Text"),
        ):
            with self.subTest(name):
                code, out, err = starte("browser", roh)
                self.assertEqual((code, out), (2, ""), err)
                self.assertTrue(err.startswith("NS-HOOK: "), err)
                self.assertIn(f"Prüfung fehlgeschlagen ({art}).", err)

    # ---- weitere Tests mit benanntem Laufzeitfehler -------------------------------------------------------------

    def test_ohne_agent_id_gesperrt(self):
        """Ein Agent-Typ als Hauptthread (`claude --agent sonnet-high`, die Abnahme der Druckprobe) hat keine `agent_id`. Täte
        der Modus wie `agent` ohne `agent_id` nichts, liefe genau die Sitzung mit Browser und Playwright-MCP ungeprüft."""
        for werkzeug, werte in ((NAVIGATE, {"url": "https://example.com"}), (UNSAFE, {"code": "x"})):
            with self.subTest(werkzeug):
                roh = {"session_id": "s1", "tool_name": werkzeug, "tool_input": werte}
                code, _out, err = starte("browser", roh)
                self.assertEqual(code, 2, err)
                self.assertTrue(err.startswith("NS-BROWSER: "), err)

    def test_meldung_einzeilig_und_gekuerzt(self):
        """Der Agent liest die Meldung in seinem Kontext: Eine 100000 Zeichen lange `data:`-URL gehört nicht ungekürzt hinein,
        und ein Zeilenumbruch in der URL darf keine zweite, selbst gebaute Zeile in die Hook-Meldung bringen (`repr`)."""
        lang = "https://example.com/" + "a" * 100000
        code, _out, err = navigiere(lang)
        self.assertEqual(code, 2)
        self.assertIn("a" * 180, err)
        self.assertNotIn("a" * 181, err)
        self.assertLess(len(err), 600)
        code, _out, err = navigiere("http://localhost/\nNS-HOOK: gefälscht")
        self.assertEqual(code, 2)
        self.assertEqual(err.count("\n"), 1, err)
        self.assertTrue(err.startswith("NS-BROWSER: "), err)

    def test_weitere_gesperrte_formen(self):
        """Jede Form fängt eine eigene Lockerung der Regel: `http:///example.com` hat für Python keinen Host, der Browser öffnet
        `example.com` (eine leere Authority darf nicht als lokal gelten); `httpx://localhost/`, `ftp://localhost/` und
        `//localhost/` sind kein `http:`/`https:` (das Präfix muss ganz stimmen); eine andere IPv6-Adresse, `[::1]x` und ein Port
        aus Buchstaben nach `[::1]` sind kein Loopback (`urlsplit` liest bei `[::1]x` und `[::1]:abc` den Host `::1`); ein Host
        mit Punkt (`localhost.evil.com`) ist kein Compose-Dienst, und eine unvollständige IPv6-Authority (`[::1/`) lässt
        `urlsplit` mit `ValueError` scheitern, was als Sperre zählen muss."""
        for url in (
            "http:///example.com", "httpx://localhost/", "ftp://localhost/", "//localhost/",
            "http://[::2]:3000/", "http://[::1]x/", "http://[::1]:abc/", "http://[::1/", "http://localhost.evil.com/",
        ):
            with self.subTest(url):
                code, out, err = navigiere(url)
                self.assertEqual((code, out), (2, ""), err)
                self.assertTrue(err.startswith("NS-BROWSER: "), err)

    def test_lokale_url_mit_sonderzeichen_nennt_die_prozentkodierung(self):
        """Eine lokale URL mit Leerzeichen oder Umlaut in Pfad oder Query (`/suche?q=Müller`) sperrt der Hook vorab; die Meldung
        hält sie für nicht lokal und nennt keinen Weg, sodass ein Abnahme-Agent einer deutschen App an einer lokalen Suche
        scheitert und den Punkt abbricht, obwohl die prozentkodierte URL frei ist."""
        for url in ("http://localhost:4317/suche?q=Müller", "http://localhost:4317/suche?q=a b"):
            with self.subTest(url):
                code, out, err = navigiere(url)
                self.assertEqual((code, out), (2, ""), err)
                self.assertIn("prozentkodieren", err)
        self.assertEqual(navigiere("http://localhost:4317/suche?q=M%C3%BCller%20Meier"), (0, "", ""))

    def test_importfehler_sperrt_nur_den_browser_modus(self):
        """Ein Importfehler in `browserregel.py` darf nur `browser` sperren (`NS-HOOK`, nie still frei); ein Import auf Modulebene
        in `subagent.py` sperrte über `bash` jeden Bash-Aufruf aller vier Agent-Typen."""
        kopie = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, kopie, ignore_errors=True)
        hooks = os.path.join(kopie, "hooks")
        shutil.copytree(HOOKS, hooks, ignore=shutil.ignore_patterns("test_*", "__pycache__"))
        with open(os.path.join(hooks, "browserregel.py"), "w", encoding="utf-8") as datei:
            datei.write("raise ImportError('kaputt fuer den Test')\n")

        def lauf(modus, tool_name, tool_input):
            roh = subprocess.run([PYTHON, os.path.join(hooks, "subagent.py"), modus], input=json.dumps(eingabe(tool_name, tool_input)).encode("utf-8"),
                                 capture_output=True, timeout=30, cwd=kopie,
                                 env={"HOME": os.path.join(kopie, "home"), "TMPDIR": kopie, "PATH": os.environ.get("PATH", "")})
            return roh.returncode, roh.stdout.decode(), roh.stderr.decode()

        code, _out, err = lauf("browser", NAVIGATE, {"url": "http://localhost:4317/"})
        self.assertEqual(code, 2, err)
        self.assertTrue(err.startswith("NS-HOOK: "), err)
        self.assertEqual(lauf("bash", "Bash", {"command": "ls"}), (0, "", ""))


if __name__ == "__main__":
    unittest.main()
