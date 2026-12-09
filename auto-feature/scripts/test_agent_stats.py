#!/usr/bin/env python3
"""Tests für agent-stats.py. Aufruf: python3 auto-feature/scripts/test_agent_stats.py"""
import ast
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock

SKRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent-stats.py")


def lauf(*args, home=None, stand=None, skript=SKRIPT, env_extra=None, input=None):
    env = dict(os.environ)
    env.pop("AGENT_STATS_REPOS", None)  # R1-4: sonst lesen die Tests echte Statistikdateien
    for k, v in (env_extra or {}).items():  # None entfernt die Variable aus der geerbten Umgebung
        if v is None:
            env.pop(k, None)
        else:
            env[k] = v
    if home:
        env["HOME"] = home
    env.pop("CLAUDE_CODE_HOST_SESSION_ID", None)
    env.pop("CLAUDE_CODE_SESSION_ID", None)
    env.pop("AGENT_STATS_SKILLS_STAND", None)
    if stand:
        env["AGENT_STATS_SKILLS_STAND"] = stand
    return subprocess.run([sys.executable, "-I", skript, *args], capture_output=True, text=True, env=env,
                          input=input)


class Basis(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        self.datei = os.path.join(self.d, "stats.md")

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, rolle, tokens, *extra):
        r = lauf("add", self.datei, "--rolle", rolle, "--typ", "opus-xhigh", "--tokens", str(tokens),
                 "--zeit", "2026-10-24 10:00", *extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def fake_git(self, koerper):
        """Verzeichnis mit einem `git`, das vor dem echten im PATH liegt; $@ steht als Argumente bereit."""
        echt = shutil.which("git")
        bin_ = os.path.join(self.d, "fakebin")
        os.makedirs(bin_, exist_ok=True)
        pfad = os.path.join(bin_, "git")
        with open(pfad, "w", encoding="utf-8") as f:
            f.write(f'#!/bin/sh\n{koerper}\nexec "{echt}" "$@"\n')
        os.chmod(pfad, 0o755)
        return {"PATH": bin_ + os.pathsep + os.environ["PATH"]}

    def zeilen(self):
        out = {}
        for z in open(self.datei, encoding="utf-8"):
            c = [x.strip() for x in z.strip().strip("|").split("|")]
            if z.startswith("|") and c[0].isdigit():
                out[int(c[0])] = c
        return out


class Fortsetzung(Basis):
    def test_exakter_abgleich_statt_teilstring(self):  # R1-1
        self.add("Fix 1", 1000)
        for i in range(2, 12):
            self.add(f"Agent {i}", 500)
        self.add("Agent 11", 60000, "--fortsetzung-von", "11")
        self.add("Fix 1", 70000, "--fortsetzung-von", "1")
        z = self.zeilen()[13]
        self.assertEqual(z[7], "70000 (kum.)")
        self.assertEqual(z[8], "69000")

    def test_fortsetzung_einer_fortsetzung(self):  # R1-1 Klasse
        self.add("Fix 1", 1000)
        self.add("Fix 1", 2000, "--fortsetzung-von", "1")
        self.add("Fix 1", 3000, "--fortsetzung-von", "2")
        self.add("Fix 1", 4000, "--fortsetzung-von", "1")
        z = self.zeilen()
        self.assertIn("(Forts. #1)", z[3][3])
        self.assertEqual([z[i][8] for i in (2, 3, 4)], ["1000", "1000", "1000"])

    def test_tokens_mit_tausenderpunkt(self):  # R1-16c
        self.add("Review", "254.691")
        self.assertEqual(self.zeilen()[1][8], "254691")

    def test_tokens_unlesbar_bricht_ab(self):  # R1-16c
        r = lauf("add", self.datei, "--rolle", "X", "--typ", "opus-xhigh", "--tokens", "viel")
        self.assertNotEqual(r.returncode, 0)

    def test_pipe_in_rolle(self):  # R1-16b
        self.add("Review a|b", 1000)
        self.add("Review a|b", 3000, "--fortsetzung-von", "1")
        r = lauf("summarize", self.datei)
        self.assertEqual(r.returncode, 0, r.stderr)
        text = open(self.datei, encoding="utf-8").read()
        self.assertIn("a\\|b", text)
        self.assertIn("| 2000 |", text)


class Schreiben(Basis):
    def test_write_laesst_fremden_text_und_datenzeilen_stehen(self):  # R1-2
        self.add("Review R1 Korrektheit", 1000)
        with open(self.datei, "a", encoding="utf-8") as f:
            f.write("\n## Auswertung je Rolle (von Hand)\n\nWanduhr 40 min\n\n"
                    "| 9 | 2026-10-24 11:00 | – | Nachtrag | opus-xhigh | opus | xhigh | 500 | 500 | n/a | n/a"
                    " | – | – | – | – | fertig |\n\n### Lehren\n\nNotiz\n")
        for _ in range(2):
            r = lauf("summarize", self.datei, "--write")
            self.assertEqual(r.returncode, 0, r.stderr)
        text = open(self.datei, encoding="utf-8").read()
        for teil in ("Wanduhr 40 min", "| 9 |", "### Lehren", "Notiz", "(von Hand)"):
            self.assertIn(teil, text)
        self.assertEqual(text.count("<!-- agent-stats:auswertung -->"), 1)

    def test_marker_ohne_ende_bricht_ab(self):  # R2-1
        self.add("A", 1000)
        self.assertEqual(lauf("summarize", self.datei, "--write").returncode, 0)
        text = open(self.datei, encoding="utf-8").read()
        text = text.replace("<!-- /agent-stats:auswertung -->\n", "") + "\n## Notizen\n\nNotiz\n"
        open(self.datei, "w", encoding="utf-8").write(text)
        for _ in range(2):
            r = lauf("summarize", self.datei, "--write")
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("Marker", r.stderr)
        self.assertEqual(open(self.datei, encoding="utf-8").read(), text)

    def test_add_fuegt_in_agenten_tabelle_ein(self):  # R1-2
        self.add("A", 1000)
        with open(self.datei, "a", encoding="utf-8") as f:
            f.write("\n## Notizen\n\n| 7 | x | – | Nachtrag | opus-xhigh | opus | xhigh | 5 | 5 | n/a | n/a"
                    " | – | – | – | – | fertig |\n")
        self.add("B", 2000)
        zeilen = open(self.datei, encoding="utf-8").read().splitlines()
        b = next(i for i, z in enumerate(zeilen) if "| B |" in z)
        self.assertLess(b, zeilen.index("## Notizen"))
        self.assertTrue(zeilen[b].startswith("| 8 |"))

    def test_leere_vorbereitete_tabelle(self):  # R1-16a
        kopf = ("| # | Zeitpunkt | TF | Rolle | Agent-Typ | Modell | Effort | tokens | Δ tokens | duration_ms"
                " | tool_uses | B/W/K | angenommen | betriebsrelevant | Fix-Runden | Status |")
        with open(self.datei, "w", encoding="utf-8") as f:
            f.write("# Stats\n\n## Agenten\n\n" + kopf + "\n|" + "---|" * 16 + "\n\n## Threads\n")
        self.add("A", 1000)
        text = open(self.datei, encoding="utf-8").read()
        self.assertEqual(text.count("## Agenten"), 1)
        self.assertLess(text.index("| 1 |"), text.index("## Threads"))


class Auswertung(Basis):
    def test_nenner_nur_erhobene_laeufe(self):  # R1-5
        self.add("Review R1 Korrektheit", 100000, "--bwk", "0/1/0", "--betrieb", "1: x")
        self.add("Review R1 Korrektheit", 100000)
        r = lauf("summarize", self.datei)
        self.assertEqual(r.returncode, 0, r.stderr)
        zeile = next(z for z in r.stdout.splitlines() if z.startswith("| Review R1 Korrektheit"))
        self.assertIn("1,00 (1 von 2)", zeile)
        self.assertNotIn("0,50", zeile)

    def test_warnt_vor_unbewerteten_prueflaeufen(self):
        self.add("Task-Review T1", 1000)                      # #1 Prüfrolle, unbewertet
        self.add("Impl T1", 1000)                             # #2 keine Prüfrolle
        self.add("Härtung", 1000, "--betrieb", "1: x")        # #3 bewertet
        self.add("Review R1 Korrektheit", 1000, "--bwk", "0/0/1")  # #4 bewertet
        self.add("Delta-Review R2", 1000)                     # #5 Prüfrolle, unbewertet
        r = lauf("summarize", self.datei)
        self.assertEqual(r.returncode, 0, r.stderr)
        warnung = next(z for z in r.stderr.splitlines() if "ohne bewerte" in z)
        self.assertIn("#1", warnung)
        self.assertIn("#5", warnung)
        for nr in ("#2", "#3", "#4"):
            self.assertNotIn(nr, warnung)

    def test_warnt_vor_jeder_pruefrolle(self):  # R1-9
        rollen = ["Spec-Review R1", "Plan-Review R1", "Task-Review T1", "Task-Review-M T2", "Re-Review T1 R1",
                  "Review R1 Korrektheit", "Delta-Review R2", "Härtung", "Builder-Check", "Druckprobe T1",
                  "Abnahme R2"]
        for rolle in rollen:
            self.add(rolle, 1000)
        self.add("Impl T1", 1000)
        r = lauf("summarize", self.datei)
        warnung = next(z for z in r.stderr.splitlines() if "ohne bewerte" in z)
        self.assertIn(f"{len(rollen)} Prüfläufe", warnung)
        self.assertNotIn(f"#{len(rollen) + 1}", warnung)

    def test_messphasen_review_bildet_eigene_gruppe(self):  # R1-1
        self.add("Task-Review T1", 1000, "--bwk", "0/1/0")
        self.add("Task-Review-M T2", 1000, "--bwk", "0/0/1")
        r = lauf("summarize", self.datei)
        zeilen = [z for z in r.stdout.splitlines() if z.startswith("| Task-Review")]
        self.assertEqual(len(zeilen), 2)
        self.assertTrue(any(z.startswith("| Task-Review-M |") for z in zeilen))
        self.assertTrue(any(z.startswith("| Task-Review |") for z in zeilen))

    def test_abgebrochene_pruefzeile_wird_nicht_gewarnt(self):  # R1-6
        self.add("Task-Review T1", 1000, "--status", "abgebrochen")  # #1
        self.add("Task-Review T2", 1000)                              # #2 unbewertet
        r = lauf("summarize", self.datei)
        warnung = next(z for z in r.stderr.splitlines() if "ohne bewerte" in z)
        self.assertIn("#2", warnung)
        self.assertNotIn("#1", warnung)
        self.assertIn("1 Prüfläufe", warnung)

    def test_warnt_bei_fehlendem_frueher_nur_bei_herkunft_auto_feature(self):
        # Ohne die Warnung fiele ein vergessenes „frueher“ still aus der Zählung (TF7-D2). Gewarnt wird nur für
        # Rollen „Review R1 …“ in Dateien mit „- Herkunft: auto-feature“ vor der ersten Tabelle, nicht für
        # „Delta-Review“, nicht für abgebrochene Zeilen, nicht bei gesetztem Wert.
        def stand(herkunft, zeilen):
            datei = os.path.join(self.d, "w.md")
            if os.path.exists(datei):
                os.remove(datei)
            self.datei = datei
            for rolle, extra in zeilen:
                self.add(rolle, 1000, *extra, *(["--kopf", herkunft] if herkunft else []))
            return lauf("summarize", datei)

        zeilen = [("Review R1 Korrektheit", ["--bwk", "0/1/0", "--angenommen", "1"]),  # #1 ohne frueher
                  ("Review R1 Tests", ["--bwk", "0/0/1"]),                             # #2 ohne frueher
                  ("Delta-Review R2", ["--bwk", "0/0/0"]),                             # #3 Delta: nie
                  ("Review R1 Architektur", ["--bwk", "0/0/0", "--status", "abgebrochen"]),  # #4 abgebrochen
                  ("Review R1 Sicherheit", ["--bwk", "0/0/0"])]                        # #5 bekommt gleich einen Wert
        r = stand("Herkunft: auto-feature", zeilen)
        self.assertEqual(r.returncode, 0, r.stderr)
        warnung = next(z for z in r.stderr.splitlines() if "frueher fehlt" in z)
        self.assertEqual(warnung, "Warnung: frueher fehlt bei #1, #2, #5 (Herkunft auto-feature) – mit bewerte "
                                  "nachtragen.")
        r = lauf("bewerte", self.datei, input=json.dumps({"nr": 5, "angenommen": 0, "frueher": 0}))
        self.assertEqual(r.returncode, 0, r.stderr)
        r = lauf("summarize", self.datei)
        warnung = next(z for z in r.stderr.splitlines() if "frueher fehlt" in z)
        self.assertIn("#1, #2 ", warnung)
        self.assertNotIn("#5", warnung)
        r = stand("Herkunft: sonst", zeilen)
        self.assertNotIn("frueher fehlt", r.stderr)
        r = stand(None, zeilen)
        self.assertNotIn("frueher fehlt", r.stderr)
        # nur Delta- und abgebrochene Zeilen: keine Warnung, auch bei Herkunft auto-feature
        r = stand("Herkunft: auto-feature", [zeilen[2], zeilen[3]])
        self.assertNotIn("frueher fehlt", r.stderr)
        # Härtung TF7, Frage 8: Nur die Zeile „- Herkunft: auto-feature“ zählt, nicht jede Kopfzeile, die das Wort nennt
        # (ein von Hand geöffneter PR gegen den Skill selbst, „feat(auto-feature): …“, hat Herkunft sonst). Sonst
        # warnte summarize dort vor einem frueher, das „–“ sein soll, und summarize-all zählte den PR mit.
        datei = os.path.join(self.d, "skill-pr.md")
        self.datei = datei
        self.add("Review R1 Korrektheit", 1000, "--bwk", "0/1/0", "--kopf", "Herkunft: sonst", "--kopf",
                 "PR: feat(auto-feature): Spalte frueher")
        self.assertNotIn("frueher fehlt", lauf("summarize", datei).stderr)
        # „auto-feature“ nur im Kopf zählt: dieselbe Zeile hinter der ersten Tabelle ist keine Herkunft
        datei = os.path.join(self.d, "spaet.md")
        self.datei = datei
        self.add("Review R1 Korrektheit", 1000, "--bwk", "0/1/0")
        with open(datei, "a", encoding="utf-8") as f:
            f.write("\n- Herkunft: auto-feature\n")
        self.assertNotIn("frueher fehlt", lauf("summarize", datei).stderr)

    def test_warnt_bei_frueher_ohne_passendes_angenommen(self):
        # Härtung TF7, Frage 5: `bewerte` lässt das nicht zu, ein Handeintrag schon. Ein „frueher“ mit „angenommen“
        # als Freitext fällt still aus der Selbstbewertung von summarize-all (sie zählt nur Zeilen mit beiden als
        # Ziffern), eines über „angenommen“ treibt die Quote über 100 %. Der Reviewer-Thread merkt es sonst nie.
        for rolle in ("Review R1 Korrektheit", "Review R1 Verträge", "Review R1 Tests"):
            self.add(rolle, 1000, "--bwk", "0/1/0")
        zeilen = lies(self.datei).splitlines()
        for i, z in enumerate(zeilen):
            c = zell(z)
            if z.startswith("|") and c[0].isdigit():
                c[12], c[17] = {"1": ("8/8", "2"), "2": ("1", "2"), "3": ("3", "2")}[c[0]]
                zeilen[i] = "| " + " | ".join(c) + " |"
        with open(self.datei, "w", encoding="utf-8") as f:
            f.write("\n".join(zeilen) + "\n")
        r = lauf("summarize", self.datei)
        self.assertEqual(r.returncode, 0, r.stderr)
        warnung = next(z for z in r.stderr.splitlines() if "frueher passt nicht" in z)
        self.assertIn("#1, #2 ", warnung)  # Freitext und Nenner unter frueher; #3 (angenommen 3, frueher 2) passt
        self.assertNotIn("#3", warnung)
        # Mit passendem angenommen (Ganzzahl ≥ frueher) keine Warnung.
        r = lauf("bewerte", self.datei, input=json.dumps({"nr": 1, "angenommen": 2}))
        self.assertEqual(r.returncode, 0, r.stderr)
        r = lauf("bewerte", self.datei, input=json.dumps({"nr": 2, "angenommen": 2}))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("frueher passt nicht", lauf("summarize", self.datei).stderr)

    def test_warnt_ohne_threads_abschnitt(self):
        self.add("Impl T1", 1000)
        r = lauf("summarize", self.datei)
        self.assertIn("## Threads", r.stderr)
        with open(self.datei, "a", encoding="utf-8") as f:
            f.write("\n## Threads\n\n| Thread | x |\n")
        r = lauf("summarize", self.datei)
        self.assertNotIn("## Threads", r.stderr)

    def test_threads_abschnitt_mit_zusatz_in_der_ueberschrift(self):  # R1-5
        self.add("Impl T1", 1000)
        with open(self.datei, "a", encoding="utf-8") as f:
            f.write("\n## Threads (Stand 11.11.2026, vor PR TF2)\n\n| Thread | x |\n")
        r = lauf("summarize", self.datei)
        self.assertNotIn("## Threads", r.stderr)

    def test_andere_ueberschrift_gilt_nicht_als_threads(self):  # R1-5
        self.add("Impl T1", 1000)
        with open(self.datei, "a", encoding="utf-8") as f:
            f.write("\n## Threadsammlung\n\n## Notizen zu Threads\n")
        r = lauf("summarize", self.datei)
        self.assertIn("## Threads", r.stderr)

    def test_uebersprungene_zeilen_werden_genannt(self):  # R1-16e
        self.add("A", 1000)
        self.add("B", "n/a")
        r = lauf("summarize", self.datei)
        self.assertIn("#2", r.stderr)

    def test_summarize_all_nennt_dateien_ohne_zeilen(self):  # R1-16e
        root = os.path.join(self.d, "root", "repo")
        os.makedirs(root)
        self.datei = os.path.join(root, "2026-10-24-a.md")
        self.add("A", 1000)
        open(os.path.join(root, "2026-10-24-hand.md"), "w").write("| Rolle | tokens |\n|---|---|\n| A | 5 |\n")
        r = lauf("summarize-all", "--root", os.path.join(self.d, "root"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("2026-10-24-hand.md", r.stderr)


class SkillStand(Basis):
    A, B = "generalskills@aaaaaaa (2026-10-24, main)", "generalskills@bbbbbbb (2026-10-25, main)"

    def add_mit(self, stand, rolle="Review R1 Korrektheit", tokens=1000):
        r = lauf("add", self.datei, "--rolle", rolle, "--typ", "opus-xhigh", "--tokens", str(tokens),
                 "--zeit", "2026-10-24 10:00", stand=stand)
        self.assertEqual(r.returncode, 0, r.stderr)

    def text(self):
        with open(self.datei, encoding="utf-8") as f:
            return f.read()

    def kopf(self):
        return [z.strip() for z in self.text().splitlines() if z.startswith("- Skills")]

    def test_neue_datei_stempelt_stand_einmal(self):
        self.add_mit(self.A)
        self.add_mit(self.A)
        self.assertEqual(self.kopf(), [f"- Skills: {self.A}"])

    def test_wechsel_im_lauf_gilt_ab_der_zeile(self):
        self.add_mit(self.A)
        self.add_mit(self.A)
        self.add_mit(self.B)
        self.add_mit(self.B)
        self.assertEqual(self.kopf(), [f"- Skills: {self.A}", f"- Skills ab #3: {self.B}"])

    def test_datei_ohne_stempel_bekommt_ab_zeile(self):
        with open(self.datei, "w", encoding="utf-8") as f:
            f.write("# Alt\n\nRepo x, ohne Stempel.\n\n## Agenten\n\n")
        self.add_mit(self.A)
        self.assertEqual(self.kopf(), [f"- Skills ab #1: {self.A}"])
        self.assertEqual(self.text().splitlines()[2], f"- Skills ab #1: {self.A}")

    def test_summarize_all_trennt_nach_stand(self):
        self.add_mit(self.A, tokens=1000)
        self.add_mit(self.B, tokens=3000)
        alt = os.path.join(self.d, "alt.md")
        with open(alt, "w", encoding="utf-8") as f:  # Datei ohne Stempel
            f.write(self.text().replace("- Skills", "- Notiz"))
        r = lauf("summarize-all", "--root", self.d, "--nach-version")
        self.assertEqual(r.returncode, 0, r.stderr)
        teile = r.stdout.split("### Skills: ")
        self.assertTrue(teile[1].startswith("unbekannt (2 Läufe)"), r.stdout)
        self.assertTrue(teile[2].startswith(f"{self.A} (1 Läufe)") and "| 1.000 |" in teile[2], r.stdout)
        self.assertTrue(teile[3].startswith(f"{self.B} (1 Läufe)") and "| 3.000 |" in teile[3], r.stdout)

    def test_nach_version_gekoppelt_je_stand(self):
        # Stand A: #1-#3 Task-Review (gekoppelt 2, 1, „–“), #4 Spec-Review ohne Wert; Stand B: #5 Task-Review (0), #6 Spec-Review.
        for rolle in ("Task-Review T1", "Task-Review T2", "Task-Review T3", "Spec-Review R1"):
            self.add_mit(self.A, rolle=rolle)
        for rolle in ("Task-Review T4", "Spec-Review R2"):
            self.add_mit(self.B, rolle=rolle)
        eingabe = "".join(json.dumps(e) + "\n" for e in ({"nr": 1, "gekoppelt": 2}, {"nr": 2, "gekoppelt": 1},
                                                          {"nr": 3, "gekoppelt": "–"}, {"nr": 5, "gekoppelt": 0}))
        self.assertEqual(lauf("bewerte", self.datei, input=eingabe).returncode, 0)
        alt = os.path.join(self.d, "alt16.md")  # 16 Spalten, ohne Stand-Stempel: eigene Gruppe „unbekannt“
        with open(alt, "w", encoding="utf-8") as f:
            f.write(ALT16.replace("- Skills", "- Notiz"))
        r = lauf("summarize-all", "--root", self.d, "--nach-version")
        self.assertEqual(r.returncode, 0, r.stderr)

        def neue_spalten(abschnitt, rolle):
            zeilen = [zell(z) for z in abschnitt.splitlines() if z.startswith(f"| {rolle} |")]
            self.assertEqual(len(zeilen), 1, abschnitt)
            self.assertEqual(len(zeilen[0]), 11, zeilen[0])
            return zeilen[0][9:]

        teile = {t.splitlines()[0].rsplit(" (", 1)[0]: t for t in r.stdout.split("### Skills: ")[1:]}
        self.assertEqual(set(teile), {"unbekannt", self.A, self.B}, r.stdout)
        self.assertEqual(neue_spalten(teile[self.A], "Task-Review"), ["3", "1,50 (2 von 3)"])
        self.assertEqual(neue_spalten(teile[self.A], "Spec-Review"), ["–", "–"])
        self.assertEqual(neue_spalten(teile[self.B], "Task-Review"), ["0", "0,00 (1 von 1)"])
        self.assertEqual(neue_spalten(teile[self.B], "Spec-Review"), ["–", "–"])
        self.assertEqual(neue_spalten(teile["unbekannt"], "Task-Review"), ["–", "–"])

    def test_summarize_all_dublette_mit_gekoppelt_gewinnt(self):
        # Zwei Kopien derselben Datei (gleiche Zeilenzahl): nur die ältere trägt ein „gekoppelt“-Urteil. Ohne Zählung in
        # `urteile` entschiede die Änderungszeit für die jüngere Kopie, und das Urteil fehlte in der Auswertung.
        self.add_mit(self.A, rolle="Task-Review T1")
        os.makedirs(os.path.join(self.d, "beispiel-a", "kopie"))
        neu, alt = (os.path.join(self.d, "beispiel-a", n) for n in ("x.md", os.path.join("kopie", "x.md")))
        shutil.copy(self.datei, neu)
        shutil.copy(self.datei, alt)
        os.remove(self.datei)
        lauf("bewerte", alt, input=json.dumps({"nr": 1, "gekoppelt": 4}) + "\n")
        os.utime(alt, (1, 1))
        r = lauf("summarize-all", "--root", self.d)
        self.assertEqual(r.returncode, 0, r.stderr)
        zeile = next(z for z in r.stdout.splitlines() if z.startswith("| Task-Review |"))
        self.assertEqual(zell(zeile)[9:], ["4", "4,00 (1 von 1)"])

    def test_stamp_schreibt_verweigert_und_ersetzt(self):
        self.add_mit(self.A)
        r = lauf("stamp", self.datei, "--stand", self.B)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.kopf(), [f"- Skills: {self.A}"])
        r = lauf("stamp", self.datei, "--stand", self.B, "--hinweis", "nachgetragen", "--ersetzen")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.kopf(), [f"- Skills: {self.B} · nachgetragen"])
        r = lauf("summarize-all", "--root", self.d, "--nach-version")
        self.assertIn(f"### Skills: {self.B} (1 Läufe)", r.stdout)  # Hinweis gehört nicht zum Stand

    def checkout(self):
        """Skript in einem echten git-Checkout hinter einem Symlink; liefert (repo, skript-pfad, sha)."""
        repo = os.path.join(self.d, "generalskills")
        os.makedirs(os.path.join(repo, "auto-feature", "scripts"))
        ziel = os.path.join(repo, "auto-feature", "scripts", "agent-stats.py")
        with open(SKRIPT, encoding="utf-8") as q, open(ziel, "w", encoding="utf-8") as z:
            z.write(q.read())
        g = lambda *a: subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True, check=True).stdout
        g("init", "-q", "-b", "main")
        g("add", ".")
        g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "init")
        link = os.path.join(self.d, "skills-link")
        os.symlink(os.path.join(repo, "auto-feature"), link)  # wie ~/.claude/skills/auto-feature
        return repo, os.path.join(link, "scripts", "agent-stats.py"), g("log", "-1", "--format=%h").strip()

    def add_skript(self, skript, rolle, **kw):
        return lauf("add", self.datei, "--rolle", rolle, "--typ", "sonnet-xhigh", "--tokens", "1",
                    "--zeit", "2026-10-24 10:00", skript=skript, **kw)

    def test_stand_aus_dem_git_checkout_des_skripts(self):
        repo, skript, sha = self.checkout()
        r = self.add_skript(skript, "Impl T1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(self.kopf()[0], rf"^- Skills: generalskills@{sha} \(\d{{4}}-\d{{2}}-\d{{2}} \d{{2}}:\d{{2}}, main\)$")
        with open(os.path.join(repo, "neu.txt"), "w", encoding="utf-8") as f:  # unversioniert: kein -dirty  # R1-4
            f.write("x\n")
        self.assertEqual(self.add_skript(skript, "Impl T2").returncode, 0)
        self.assertEqual(len(self.kopf()), 1, self.text())
        with open(os.path.join(repo, "auto-feature", "scripts", "agent-stats.py"), "a", encoding="utf-8") as z:
            z.write("# lokal geändert\n")
        r = self.add_skript(skript, "Impl T3")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(self.kopf()[1], rf"^- Skills ab #3: generalskills@{sha}-dirty ")

    def test_scheiternder_git_aufruf_stempelt_keinen_teilstand(self):  # R1-2 a, b
        _, skript, _ = self.checkout()
        for befehl in ("rev-parse", "log", "status"):
            with self.subTest(befehl=befehl):
                if os.path.exists(self.datei):
                    os.remove(self.datei)
                env = self.fake_git(f'for a in "$@"; do [ "$a" = {befehl} ] && exit 128; done')
                r = self.add_skript(skript, "Impl T1", env_extra=env)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn("nicht ermittelbar", r.stderr)
                self.assertEqual(self.kopf(), [], self.text())

    def test_stand_unbekannt_nach_bekanntem_schreibt_ab_zeile(self):  # R1-2 c
        _, skript, _ = self.checkout()
        self.assertEqual(self.add_skript(skript, "Impl T1", stand=self.A).returncode, 0)
        env = self.fake_git('[ "$1" = "-C" ] && exit 128')
        self.assertEqual(self.add_skript(skript, "Impl T2", env_extra=env).returncode, 0)
        self.assertEqual(self.add_skript(skript, "Impl T3", env_extra=env).returncode, 0)  # bleibt eine Zeile
        self.assertEqual(self.kopf(), [f"- Skills: {self.A}", "- Skills ab #2: unbekannt"])
        r = lauf("summarize-all", "--root", self.d, "--nach-version")
        self.assertIn("### Skills: unbekannt (2 Läufe)", r.stdout)
        self.assertIn(f"### Skills: {self.A} (1 Läufe)", r.stdout)

    def test_nach_timeout_kein_weiterer_git_aufruf(self):  # R1-2 Klasse
        _, skript, _ = self.checkout()
        log = os.path.join(self.d, "git.log")
        env = self.fake_git(f'echo "$@" >> "{log}"; exec sleep 5')
        env["AGENT_STATS_GIT_TIMEOUT"] = "1"
        t0 = time.monotonic()
        r = self.add_skript(skript, "Impl T1", env_extra=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertLess(time.monotonic() - t0, 4)
        self.assertEqual(len(open(log, encoding="utf-8").read().splitlines()), 1)
        self.assertEqual(self.kopf(), [])

    def test_hang_bei_spaeterem_aufruf_liefert_keinen_teilstand(self):  # R2-1
        _, skript, _ = self.checkout()
        for befehl, aufrufe in (("remote", 5), ("status", 3)):
            with self.subTest(befehl=befehl):
                if os.path.exists(self.datei):
                    os.remove(self.datei)
                log = os.path.join(self.d, f"git-{befehl}.log")
                env = self.fake_git(f'echo "$@" >> "{log}"; for a in "$@"; do [ "$a" = {befehl} ] && exec sleep 5; done')
                env["AGENT_STATS_GIT_TIMEOUT"] = "1"
                r = self.add_skript(skript, "Impl T1", env_extra=env)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(self.kopf(), [], self.text())  # kein Teilstand mit Ordnernamen als Repo
                with open(log, encoding="utf-8") as f:
                    gerufen = f.read().splitlines()
                self.assertEqual(len(gerufen), aufrufe, gerufen)  # der hängende Aufruf war der letzte
                self.assertIn(befehl, gerufen[-1])

    def test_git_timeout_oberhalb_der_grenze_ist_kein_traceback(self):
        # Ab etwa 25 Tagen bricht select() mit OverflowError ab, auch wenn git sofort antwortet: statt Traceback gilt
        # der Stand wie bei jedem anderen git-Ausfall als unbekannt.
        _, skript, _ = self.checkout()
        self.assertEqual(self.add_skript(skript, "Impl T1").returncode, 0)
        self.assertEqual(len(self.kopf()), 1, self.text())  # Gegenprobe: im Checkout ist der Stand ermittelbar
        os.remove(self.datei)
        r = self.add_skript(skript, "Impl T1", env_extra={"AGENT_STATS_GIT_TIMEOUT": "99999999"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("nicht ermittelbar", r.stderr)
        self.assertEqual(self.kopf(), [], self.text())

    def test_parallel_geaenderte_datei_wird_nicht_ueberschrieben(self):
        # Zwei Sessions auf einer Datei: Die andere ersetzt sie, während dieser Befehl auf git wartet (der Stand wird
        # nach dem Lesen der Datei abgefragt). Ohne Prüfung schriebe er seinen älteren Stand über ihren, und deren
        # Urteil (auch „gekoppelt“, dessen Fehlen keine Warnung auslöst) wäre ohne Hinweis weg.
        _, skript, _ = self.checkout()  # echter Checkout: stamp ohne --stand braucht einen ermittelbaren Stand
        self.add_mit(self.A, rolle="Impl T1")
        basis = self.text()
        fremd = basis.replace("Impl T1", "Impl TX")  # gleich lang: die Größe allein verriete die Änderung nicht
        quelle = os.path.join(self.d, "fremd.md")
        with open(quelle, "w", encoding="utf-8") as f:
            f.write(fremd)
        env = self.fake_git(f'cp "{quelle}" "{self.datei}.neu" && mv "{self.datei}.neu" "{self.datei}"')
        for befehl in (["add", self.datei, "--rolle", "Impl T2", "--typ", "sonnet-xhigh", "--tokens", "1",
                        "--zeit", "2026-10-24 10:00"],
                       ["stamp", self.datei, "--ersetzen"]):
            with self.subTest(befehl=befehl[0]):
                with open(self.datei, "w", encoding="utf-8") as f:
                    f.write(basis)
                r = lauf(*befehl, env_extra=env, skript=skript)
                self.assertNotEqual(r.returncode, 0, r.stdout)
                self.assertIn("anderen Prozess", r.stderr)
                self.assertNotIn("Traceback", r.stderr)
                self.assertNotIn("Skill-Stand ab", r.stderr)  # keine Meldung über Geschriebenes, das nicht geschrieben ist
                self.assertNotIn("eingetragen", r.stdout)
                self.assertEqual(self.text(), fremd)
                self.assertEqual([n for n in os.listdir(self.d) if n.startswith(".agent-stats-")], [])  # kein Rest

    def test_parallel_angelegte_datei_wird_nicht_ueberschrieben(self):
        # Zwei Sessions legen dieselbe Datei an: Die andere ist zuerst fertig, während dieser Befehl auf git wartet.
        fremd = "# andere Session\n"
        quelle = os.path.join(self.d, "fremd.md")
        with open(quelle, "w", encoding="utf-8") as f:
            f.write(fremd)
        env = self.fake_git(f'cp "{quelle}" "{self.datei}.neu" && mv "{self.datei}.neu" "{self.datei}"')
        r = lauf("add", self.datei, "--rolle", "Impl T1", "--typ", "sonnet-xhigh", "--tokens", "1",
                 "--zeit", "2026-10-24 10:00", env_extra=env)
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertIn("anderen Prozess", r.stderr)
        self.assertEqual(self.text(), fremd)

    def test_gleicher_stand_mit_und_ohne_uhrzeit_ist_kein_wechsel(self):  # R2-2
        alt = "generalskills@aaaaaaa (2026-10-24, main)"
        neu = "generalskills@aaaaaaa (2026-10-24 10:00, main)"
        with open(self.datei, "w", encoding="utf-8") as f:
            f.write(f"# Alt\n\n- Skills: {alt} · nachgetragen\n\n## Agenten\n\n")
        self.add_mit(neu)
        self.assertEqual(self.kopf(), [f"- Skills: {alt} · nachgetragen"])
        self.add_mit("generalskills@aaaaaaa-dirty (2026-10-24 10:00, main)")  # -dirty und Branch zählen
        self.add_mit("generalskills@aaaaaaa-dirty (2026-10-24 10:00, andere)")
        self.assertEqual(len(self.kopf()), 3, self.text())

    def test_sortierung_nach_commit_zeit_nicht_alphabetisch(self):  # R1-3
        staende = ["generalskills@9999999 (2026-10-20, main)",            # älter, aber alphabetisch zuletzt
                   "generalskills@1111111 (2026-10-24 14:08, main)",
                   "generalskills@5555555 (2026-10-24 09:00, main)"]      # selber Tag, früher
        for st in staende:
            self.add_mit(st)
        r = lauf("summarize-all", "--root", self.d, "--nach-version")
        self.assertEqual(r.returncode, 0, r.stderr)
        reihe = [m for m in re.findall(r"### Skills: generalskills@(\w+)", r.stdout)]
        self.assertEqual(reihe, ["9999999", "5555555", "1111111"], r.stdout)


class Stempel(Basis):
    S = "generalskills@aaaaaaa (2026-10-24 10:00, main)"

    def stamp(self, inhalt):
        with open(self.datei, "w", encoding="utf-8") as f:
            f.write(inhalt)
        r = lauf("stamp", self.datei, "--stand", self.S)
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(self.datei, encoding="utf-8") as f:
            return f.read().splitlines()

    def test_datei_die_mit_tabelle_beginnt(self):  # R1-1
        tabelle = ["| Thread | Modell |", "| --- | --- |", "| a | opus |"]
        z = self.stamp("\n".join(tabelle) + "\n")
        self.assertEqual(z, [f"- Skills: {self.S}", ""] + tabelle)

    def test_verschachtelte_kopfliste(self):  # R1-1 Klasse
        z = self.stamp("# T\n\n- Runden:\n  - R1 x\n  - R2 y\n\n## Threads\n")
        self.assertEqual(z, ["# T", "", "- Runden:", "  - R1 x", "  - R2 y", f"- Skills: {self.S}", "",
                             "## Threads"])

    def test_kopf_ohne_leerzeile_vor_fliesstext(self):  # R1-1 Klasse
        z = self.stamp("# T\n- Repo: x\nFließtext\n")
        self.assertEqual(z, ["# T", "- Repo: x", f"- Skills: {self.S}", "", "Fließtext"])

    def test_titel_ohne_liste_bekommt_eigenen_kopf(self):  # R1-1 Klasse
        self.assertEqual(self.stamp("# T\nFließtext\n"), ["# T", "", f"- Skills: {self.S}", "", "Fließtext"])
        self.assertEqual(self.stamp(""), [f"- Skills: {self.S}"])


class Threads(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name
        self.proj = os.path.join(self.home, ".claude", "projects")

    def tearDown(self):
        self.tmp.cleanup()

    def transkript(self, ordner, sid, nachrichten):
        p = os.path.join(self.proj, ordner)
        os.makedirs(p, exist_ok=True)
        with open(os.path.join(p, f"{sid}.jsonl"), "w", encoding="utf-8") as f:
            for i, (modell, usage, stop) in enumerate(nachrichten):
                f.write(json.dumps({"uuid": str(i), "message": {"id": f"m{i}", "model": modell,
                                                                "stop_reason": stop, "usage": usage}}) + "\n")

    def test_cache_write_1h_doppelt_gewichtet(self):  # R1-4
        u = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0,
             "cache_creation_input_tokens": 1000,
             "cache_creation": {"ephemeral_1h_input_tokens": 1000, "ephemeral_5m_input_tokens": 0}}
        self.transkript("p", "s1", [("claude-opus-5-5", u, "end_turn")])
        r = lauf("threads", "s1", home=self.home)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("2000", r.stdout.splitlines()[0])
        self.assertIn("opus-5-5", r.stdout.split("Σ")[1])

    def test_synthetic_zaehlt_nicht(self):  # R1-16d
        u = {"input_tokens": 10, "output_tokens": 1}
        self.transkript("p", "s1", [("claude-opus-5-5", u, "end_turn"), ("<synthetic>", {"input_tokens": 0}, None)])
        r = lauf("threads", "s1", home=self.home)
        self.assertEqual(r.stdout.splitlines()[0].split("\t")[2], "1")

    def test_unvollstaendiger_stream_wird_gemeldet(self):  # R1-16f
        self.transkript("p", "s1", [("claude-opus-5-5", {"input_tokens": 10, "output_tokens": 3}, None)])
        r = lauf("threads", "s1", home=self.home)
        self.assertIn("stop_reason", r.stderr)

    def test_laengste_kopie(self):  # R1-6
        u = {"input_tokens": 10, "output_tokens": 1}
        for kurz, lang in (("a", "b"), ("d", "c")):  # beide Reihenfolgen, glob ist unsortiert
            self.transkript(kurz, f"s{kurz}", [("claude-opus-5-5", u, "end_turn")] * 1)
            self.transkript(lang, f"s{kurz}", [("claude-opus-5-5", u, "end_turn")] * 3)
            r = lauf("threads", f"s{kurz}", home=self.home)
            self.assertEqual(r.stdout.splitlines()[0].split("\t")[2], "3")

    def test_fehlende_id_sichtbar_und_exit(self):  # R1-7
        self.transkript("p", "s1", [("claude-opus-5-5", {"input_tokens": 10}, "end_turn")])
        r = lauf("threads", "s1", "fehlt-uuid", "--md", home=self.home)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("fehlt-uuid", r.stdout)


class Import(Basis):
    """import liest fertige Subagenten aus den Transkripten, bewerte trägt Urteile gebündelt nach."""

    def setUp(self):
        super().setUp()
        self.home = os.path.join(self.d, "home")
        self.sub = os.path.join(self.home, ".claude", "projects", "p", "s1", "subagents")
        os.makedirs(self.sub)
        open(os.path.join(self.home, ".claude", "projects", "p", "s1.jsonl"), "w").close()

    def agent(self, aid, beschr, typ="sonnet-xhigh", fertig=True, aufrufe=None, coordinator=0, nach=(),
              synthetic=False, still=False, meta_extra=None, stop="end_turn"):
        """nach: Fortsetzungen (Zeit der Nachricht, Zeit der Antwort, usage, Werkzeuge); still: Transkript
        seit Stunden unverändert; synthetic: lokale <synthetic>-Nachricht am Ende."""
        with open(os.path.join(self.sub, f"agent-{aid}.meta.json"), "w", encoding="utf-8") as f:
            json.dump({"agentType": typ, "description": beschr, "model": "sonnet", "finished": fertig,
                       **(meta_extra or {})}, f)
        aufrufe = aufrufe or [("2026-11-10T10:00:00Z", {"input_tokens": 2, "cache_read_input_tokens": 1000,
                                                          "cache_creation_input_tokens": 98, "output_tokens": 50}, 2)]
        with open(os.path.join(self.sub, f"agent-{aid}.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"type": "user", "timestamp": aufrufe[0][0], "message": {"content": "Auftrag"}}) + "\n")
            for i, (ts, u, werkzeuge) in enumerate(aufrufe):
                inhalt = [{"type": "tool_use", "id": f"{aid}-{i}-{k}"} for k in range(werkzeuge)]
                # gestreamt: dieselbe Message-ID steht zweimal im Transkript
                for _ in range(2):
                    f.write(json.dumps({"type": "assistant", "timestamp": ts, "message": {
                        "id": f"{aid}-m{i}", "model": "claude-sonnet-5-5", "usage": u, "content": inhalt,
                        "stop_reason": stop}}) + "\n")
            for k in range(coordinator):
                f.write(json.dumps({"type": "user", "timestamp": aufrufe[-1][0], "isMeta": True,
                                    "origin": {"kind": "coordinator"}, "message": {"content": "Fix"}}) + "\n")
            for k, (t_msg, t_antwort, u, werkzeuge) in enumerate(nach):
                f.write(json.dumps({"type": "user", "timestamp": t_msg, "isMeta": True,
                                    "origin": {"kind": "coordinator"}, "message": {"content": "Fix"}}) + "\n")
                f.write(json.dumps({"type": "assistant", "timestamp": t_antwort, "message": {
                    "id": f"{aid}-n{k}", "model": "claude-sonnet-5-5", "usage": u, "stop_reason": "end_turn",
                    "content": [{"type": "tool_use", "id": f"{aid}-n{k}-{j}"} for j in range(werkzeuge)]}}) + "\n")
            if synthetic:
                f.write(json.dumps({"type": "assistant", "timestamp": aufrufe[-1][0], "message": {
                    "id": f"{aid}-syn", "model": "<synthetic>", "stop_reason": "stop_sequence",
                    "usage": {"input_tokens": 0, "output_tokens": 0}, "content": []}}) + "\n")
        if still:
            alt = time.time() - 3 * 3600
            os.utime(os.path.join(self.sub, f"agent-{aid}.jsonl"), (alt, alt))

    def importiere(self, *extra, stand="gs@abc (2026-11-12 10:00, main)"):
        r = lauf("import", self.datei, "s1", "--kopf", "Repo: x", *extra, home=self.home, stand=stand)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def test_zeile_aus_transkript(self):
        self.agent("a1", "TF2 Spec-Review R1", typ="opus-xhigh", coordinator=1, aufrufe=[
            ("2026-11-10T10:00:00Z", {"input_tokens": 1, "cache_read_input_tokens": 500, "output_tokens": 9}, 1),
            ("2026-11-10T10:05:00Z", {"input_tokens": 2, "cache_read_input_tokens": 1000,
                                      "cache_creation_input_tokens": 98, "output_tokens": 50}, 2)])
        self.importiere()
        z = self.zeilen()[1]
        self.assertEqual(z[2:7], ["TF2", "Spec-Review R1", "opus-xhigh", "opus", "xhigh"])
        self.assertEqual(z[7:11], ["1150", "1150", "300000", "3"])  # letzter Aufruf, Dauer, 3 Werkzeuge
        self.assertEqual(z[14], "1")  # eine Fortsetzung per SendMessage
        self.assertIn("- Repo: x", open(self.datei, encoding="utf-8").read())

    def test_praefix_pr_und_ohne(self):
        self.agent("a1", "PR12 Review R1 Tests")
        self.agent("a2", "freie Beschreibung")
        self.importiere()
        z = self.zeilen()
        self.assertEqual({(z[i][2], z[i][3]) for i in z}, {("12", "Review R1 Tests"), ("–", "freie Beschreibung")})

    def test_pausen_zaehlen_nicht_zur_dauer(self):  # R1-3
        u = {"input_tokens": 1, "output_tokens": 1}
        self.agent("a1", "TF1 Impl T1", aufrufe=[("2026-11-10T10:00:00Z", u, 0), ("2026-11-10T10:01:00Z", u, 0),
                                                 ("2026-11-10T13:00:00Z", u, 0)])
        self.importiere()
        self.assertEqual(self.zeilen()[1][9], "60000")  # 3 h Pause fällt weg, wird nicht auf 10 min gekappt

    def test_wartezeit_auf_fortsetzung_zaehlt_nicht(self):  # R1-3
        u = {"input_tokens": 1, "output_tokens": 1}
        self.agent("a1", "TF1 Impl T1", aufrufe=[("2026-11-10T10:00:00Z", u, 0), ("2026-11-10T10:01:00Z", u, 0)],
                   nach=[("2026-11-10T10:08:00Z", "2026-11-10T10:09:00Z", u, 0)])
        self.importiere()
        self.assertEqual(self.zeilen()[1][9], "120000")  # 60 s + 60 s, nicht 9 min

    def test_fortsetzung_nach_dem_import_aktualisiert_die_zeile(self):  # R1-1
        self.agent("a1", "TF2 Impl T1", aufrufe=[("2026-11-10T10:00:00Z", {"input_tokens": 10, "output_tokens": 1000}, 1)])
        self.agent("a2", "TF2 Task-Review T1")
        self.importiere()
        eingabe = json.dumps({"nr": 1, "bwk": "0/1/0", "angenommen": 1})
        subprocess.run([sys.executable, "-I", SKRIPT, "bewerte", self.datei], input=eingabe, text=True)
        self.assertEqual(self.zeilen()[1][7:11], ["1010", "1010", "0", "1"])
        self.agent("a1", "TF2 Impl T1", aufrufe=[("2026-11-10T10:00:00Z", {"input_tokens": 10, "output_tokens": 1000}, 1)],
                   nach=[("2026-11-10T10:30:00Z", "2026-11-10T10:31:00Z",
                          {"input_tokens": 10, "cache_read_input_tokens": 49000, "output_tokens": 1000}, 7)])
        r = self.importiere()
        self.assertIn("#1 aktualisiert", r.stdout)
        z = self.zeilen()
        self.assertEqual(len(z), 2)  # keine neue Zeile
        self.assertEqual(z[1][7:11], ["50010", "50010", "60000", "8"])
        self.assertEqual(z[1][11:13], ["0/1/0", "1"])  # Urteile bleiben
        self.assertEqual(z[1][14], "1")  # Fix-Runden aus der Fortsetzung
        self.assertIn("Nichts Neues", self.importiere().stdout)  # danach wieder stabil

    def test_filter_tf_trennt_dateien_einer_session(self):  # R1-2
        self.agent("a1", "PR12 Review R1 Korrektheit")
        self.agent("a2", "PR13 Review R1 Korrektheit")
        self.agent("a3", "FF Builder-Check")
        self.importiere("--tf", "PR12")
        self.assertEqual([z[2] for z in self.zeilen().values()], ["12"])
        datei2 = self.datei
        self.datei = os.path.join(self.d, "pr13.md")
        self.importiere("--tf", "13")
        self.assertEqual([z[2] for z in self.zeilen().values()], ["13"])
        self.datei = datei2
        self.importiere("--tf", "TF9", "--tf", "ff")  # mehrfach; Groß/Klein egal; TF9 gibt es nicht
        self.assertEqual(sorted(z[2] for z in self.zeilen().values()), ["12", "FF"])

    def test_abgebrochener_agent_wird_als_abgebrochen_eingetragen(self):  # R1-4
        self.agent("a1", "TF1 Härtung", fertig=False, still=True, stop="tool_use")
        self.agent("a2", "TF1 Task-Review T1", fertig=False, still=True)  # regulär beendet, nur ohne finished
        self.agent("a3", "TF1 Impl T2", fertig=False)  # läuft (Transkript frisch)
        r = self.importiere()
        self.assertIn("1 Subagenten noch nicht fertig", r.stderr)
        z = self.zeilen()
        self.assertEqual([(z[i][3], z[i][15]) for i in sorted(z)], [("Härtung", "abgebrochen"), ("Task-Review T1", "fertig")])
        self.assertNotIn("noch nicht fertig", self.importiere().stderr.replace("1 Subagenten noch nicht fertig", ""))

    def test_verschachtelte_agenten_werden_uebersprungen(self):  # R1-4
        self.agent("a1", "TF1 Impl T1")
        self.agent("a2", "TF1 Sucher", fertig=False, still=True, meta_extra={"spawnDepth": 2, "parentAgentId": "a1"})
        r = self.importiere()
        self.assertIn("1 verschachtelte Subagenten übersprungen", r.stderr)
        self.assertEqual([z[3] for z in self.zeilen().values()], ["Impl T1"])

    def test_zeilenumbruch_in_description_zerreisst_die_tabelle_nicht(self):  # R1-5
        self.agent("a1", "TF1 Impl T1\nzweite Zeile\u2028dritte")
        self.agent("a2", "TF1 Task-Review T1")
        self.importiere()
        self.assertEqual([z[3] for z in self.zeilen().values()], ["Impl T1 zweite Zeile dritte", "Task-Review T1"])
        eingabe = json.dumps({"nr": 1, "betrieb": "2: Leck\nAbsturz\r\nAus"})
        r = subprocess.run([sys.executable, "-I", SKRIPT, "bewerte", self.datei], input=eingabe,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.zeilen()[1][13], "2: Leck Absturz Aus")
        self.assertEqual(lauf("summarize", self.datei).returncode, 0)

    def test_stand_wechsel_beim_import_steht_in_der_datei(self):  # R1-7a
        self.add("Eval fixture-web", 1000, "--tf", "x")
        # add schreibt ohne Stand nichts; Stand per Stempel, dann Import unter neuem Stand
        lauf("stamp", self.datei, "--stand", "gs@alt (2026-11-01 10:00, main)", home=self.home)
        self.agent("a1", "TF1 Impl T1")
        self.importiere(stand="gs@neu (2026-11-12 10:00, main)")
        text = open(self.datei, encoding="utf-8").read()
        self.assertIn("- Skills ab #2: gs@neu", text)
        self.agent("a2", "TF1 Impl T2")
        self.importiere(stand="gs@neu (2026-11-12 11:00, main)")  # gleicher Kern: kein weiterer Eintrag
        self.assertEqual(open(self.datei, encoding="utf-8").read().count("- Skills ab #"), 1)

    def test_import_nach_summarize_write_landet_in_der_tabelle(self):  # R1-7b
        self.agent("a1", "TF1 Impl T1")
        self.importiere()
        self.assertEqual(lauf("summarize", self.datei, "--write").returncode, 0)
        self.agent("a2", "TF1 Task-Review T1")
        self.importiere()
        zeilen = open(self.datei, encoding="utf-8").read().splitlines()
        marke = next(i for i, z in enumerate(zeilen) if "agent-stats:auswertung" in z)
        zeile2 = next(i for i, z in enumerate(zeilen) if z.startswith("| 2 |"))
        self.assertLess(zeile2, marke)

    def test_synthetic_nachricht_verfaelscht_tokens_nicht(self):  # R1-7c
        self.agent("a1", "TF1 Impl T1", synthetic=True)
        self.importiere()
        self.assertEqual(self.zeilen()[1][7], "1150")

    def test_idempotent_und_unfertige_spaeter(self):
        self.agent("a1", "TF1 Impl T1")
        self.agent("a2", "TF1 Task-Review T1", fertig=False)
        r = self.importiere()
        self.assertIn("1 Subagenten noch nicht fertig", r.stderr)
        self.assertEqual(len(self.zeilen()), 1)
        self.agent("a2", "TF1 Task-Review T1")
        self.importiere()
        r = self.importiere()
        self.assertIn("Nichts Neues", r.stdout)
        self.assertEqual([z[3] for z in self.zeilen().values()], ["Impl T1", "Task-Review T1"])

    def test_haengt_an_add_zeilen_an(self):
        self.add("Eval fixture-web", 1000)
        self.agent("a1", "TF1 Impl T1")
        self.importiere()
        self.assertEqual(sorted(self.zeilen()), [1, 2])

    def test_fertig_ohne_stop_reason_bei_reiner_textantwort(self):  # R1-4 (Runde 2)
        u = {"input_tokens": 1, "output_tokens": 1}
        self.agent("a1", "TF1 Impl T1", fertig=False, still=True, stop=None,
                   aufrufe=[("2026-11-10T10:00:00Z", u, 2), ("2026-11-10T10:01:00Z", u, 0)])  # letzte Antwort nur Text
        self.agent("a2", "TF1 Impl T2", fertig=False, still=True, stop=None,
                   aufrufe=[("2026-11-10T10:00:00Z", u, 2)])  # endet mit tool_use: abgebrochen
        self.importiere()
        z = self.zeilen()
        self.assertEqual([(z[i][3], z[i][15]) for i in sorted(z)], [("Impl T1", "fertig"), ("Impl T2", "abgebrochen")])

    def test_rueckwaerts_laufende_zeitstempel_zaehlen_einmal(self):  # R2-1
        u = {"input_tokens": 1, "output_tokens": 1}
        self.agent("a1", "TF1 Impl T1", aufrufe=[("2026-11-10T10:00:00Z", u, 0), ("2026-11-10T10:00:10Z", u, 0),
                                                 ("2026-11-10T10:00:20Z", u, 0)])
        pfad = os.path.join(self.sub, "agent-a1.jsonl")
        zeilen = open(pfad, encoding="utf-8").read().splitlines()
        zeilen.insert(5, json.dumps({"type": "attachment", "timestamp": "2026-11-10T10:00:07Z"}))  # vor dem Eintrag davor
        open(pfad, "w", encoding="utf-8").write("\n".join(zeilen) + "\n")
        self.importiere()
        self.assertEqual(self.zeilen()[1][9], "20000")

    def test_tf_filter_praefix_variationen_und_hinweis(self):  # R2-2
        self.agent("a1", "TF2: Spec-Review R1")
        self.agent("a2", "tf2 Plan-Review R1")
        self.agent("a3", "Freitext ohne Präfix")
        r = self.importiere("--tf", "TF2")
        z = self.zeilen()
        self.assertEqual(sorted((z[i][2], z[i][3]) for i in z), [("TF2", "Plan-Review R1"), ("TF2", "Spec-Review R1")])
        self.assertIn("1 Agenten ohne erkanntes Präfix", r.stderr)
        self.assertIn("Freitext ohne Präfix", r.stderr)

    def test_import_ueberschreibt_keine_fix_runden_von_hand(self):  # R2-3
        self.agent("a1", "TF2 Impl T1")
        self.importiere()
        r = subprocess.run([sys.executable, "-I", SKRIPT, "bewerte", self.datei],
                           input=json.dumps({"nr": 1, "fix_runden": "2"}), capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)  # Spalte führt der Import, nicht bewerte
        self.assertIn("unbekannte Felder", r.stderr)
        self.agent("a1", "TF2 Impl T1", nach=[("2026-11-10T10:30:00Z", "2026-11-10T10:31:00Z", {"input_tokens": 5, "output_tokens": 5}, 0)])
        self.importiere()
        self.assertEqual(self.zeilen()[1][14], "1")

    def test_update_ueberschreibt_fremde_zeile_nicht(self):  # R2-4
        self.agent("a1", "TF1 Impl T1")
        self.agent("a2", "TF1 Impl T2")
        self.importiere()
        text = open(self.datei, encoding="utf-8").read()
        zeilen = text.splitlines()
        i = next(k for k, z in enumerate(zeilen) if z.startswith("| 2 |"))
        del zeilen[i]  # letzte Zeile von Hand gelöscht, Marker bleibt
        open(self.datei, "w", encoding="utf-8").write("\n".join(zeilen) + "\n")
        self.agent("a3", "TF1 Impl T3")
        self.importiere()
        self.assertEqual(sorted(self.zeilen()), [1, 3])  # #2 wird nicht neu vergeben (a3 → #3)
        z = open(self.datei, encoding="utf-8").read().replace("| Impl T1 |", "| Fremde Rolle |")
        open(self.datei, "w", encoding="utf-8").write(z)
        self.agent("a1", "TF1 Impl T1", nach=[("2026-11-10T10:30:00Z", "2026-11-10T10:31:00Z", {"input_tokens": 5, "output_tokens": 5}, 0)])
        self.importiere()
        z = self.zeilen()
        self.assertEqual(z[1][3], "Fremde Rolle")  # nicht überschrieben
        self.assertEqual(z[1][14], "–")
        self.assertEqual(sorted(z), [1, 3, 4])
        self.assertEqual(z[4][3], "Impl T1")  # stattdessen neue Zeile

    def test_alter_marker_mit_nackter_id_bleibt_uebersprungen(self):  # Hinweis Runde 2
        self.agent("a1", "TF1 Impl T1")
        self.importiere()
        text = open(self.datei, encoding="utf-8").read()
        text = re.sub(r"<!-- agent-stats:importiert .*? -->", "<!-- agent-stats:importiert a1 -->", text)
        open(self.datei, "w", encoding="utf-8").write(text)
        self.agent("a1", "TF1 Impl T1", nach=[("2026-11-10T10:30:00Z", "2026-11-10T10:31:00Z", {"input_tokens": 5, "output_tokens": 5}, 0)])
        self.assertIn("Nichts Neues", self.importiere().stdout)

    def test_bewerte_ueberschreibt_parallel_geaenderte_datei_nicht(self):
        # bewerte liest die Datei vor stdin. Der blockierende Schreibzugriff auf die Pipe kehrt erst zurück, wenn
        # bewerte stdin liest, also nach dem Lesen der Datei; dort ersetzt die andere Session sie.
        self.add("Task-Review T1", 1000)
        basis = lies(self.datei)
        fremd = basis.replace("Task-Review T1", "Task-Review TX")
        p = subprocess.Popen([sys.executable, "-I", SKRIPT, "bewerte", self.datei], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            p.stdin.write("\n" * 1_000_000)
            p.stdin.flush()
            with open(self.datei + ".neu", "w", encoding="utf-8") as f:
                f.write(fremd)
            os.replace(self.datei + ".neu", self.datei)
            out, err = p.communicate('{"nr": 1, "gekoppelt": 2}\n', timeout=30)
        finally:
            p.kill()
            p.wait()
        self.assertNotEqual(p.returncode, 0, out)
        self.assertIn("anderen Prozess", err)
        self.assertEqual(out, "")
        self.assertEqual(lies(self.datei), fremd)

    def test_bewerte_gebuendelt(self):
        self.agent("a1", "TF2 Spec-Review R1", typ="opus-xhigh")
        self.agent("a2", "TF3 Spec-Review R1", typ="opus-xhigh")
        self.importiere()
        eingabe = "\n".join([json.dumps({"tf": "TF2", "rolle": "Spec-Review R1", "bwk": "1/2/3",
                                         "angenommen": 3, "betrieb": "1: Leck | Pfad"}),
                             json.dumps({"nr": 2, "bwk": "0/0/1"})])
        r = subprocess.run([sys.executable, "-I", SKRIPT, "bewerte", self.datei], input=eingabe,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        z = self.zeilen()
        self.assertEqual(z[1][11:13], ["1/2/3", "3"])
        self.assertIn("| 1: Leck \\| Pfad |", open(self.datei, encoding="utf-8").read())  # Strich maskiert
        self.assertEqual(z[2][11], "0/0/1")
        r = lauf("summarize", self.datei)
        self.assertIn("| Spec-Review | opus-xhigh | 2 |", r.stdout)
        self.assertIn("1/2/4", r.stdout)

    def test_bewerte_mehrdeutig_schreibt_nichts(self):
        self.agent("a1", "TF2 Spec-Review R1")
        self.agent("a2", "TF3 Spec-Review R1")
        self.importiere()
        vorher = open(self.datei, encoding="utf-8").read()
        eingabe = json.dumps({"nr": 1, "bwk": "0/0/1"}) + "\n" + json.dumps({"rolle": "Spec-Review R1", "bwk": "1/1/1"})
        r = subprocess.run([sys.executable, "-I", SKRIPT, "bewerte", self.datei], input=eingabe,
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("2 passende Zeilen", r.stderr)
        self.assertEqual(open(self.datei, encoding="utf-8").read(), vorher)

    def test_bewerte_nr_widerspricht_rolle_schreibt_nichts(self):  # R1-14
        self.agent("a1", "TF2 Spec-Review R1")
        self.agent("a2", "TF3 Spec-Review R1")
        self.importiere()
        vorher = open(self.datei, encoding="utf-8").read()
        for falsch in ({"nr": 1, "rolle": "Spec-Review R1", "tf": "TF3", "bwk": "1/1/1"},
                       {"nr": 1, "rolle": "Plan-Review R1", "bwk": "1/1/1"}):
            r = subprocess.run([sys.executable, "-I", SKRIPT, "bewerte", self.datei], input=json.dumps(falsch),
                               capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("passt nicht", r.stderr)
            self.assertEqual(open(self.datei, encoding="utf-8").read(), vorher)

    def test_bewerte_tf_pr_schreibweise(self):  # R1-12b
        self.agent("a1", "PR12 Review R1 Korrektheit")
        self.importiere()
        eingabe = json.dumps({"tf": "PR12", "rolle": "Review R1 Korrektheit", "bwk": "0/1/0"})
        r = subprocess.run([sys.executable, "-I", SKRIPT, "bewerte", self.datei], input=eingabe,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.zeilen()[1][11], "0/1/0")

    def test_import_ueberschreibt_parallel_geaenderte_datei_nicht(self):
        # Wie bei add: Der Skill-Stand wird nach dem Lesen der Datei abgefragt, dort ersetzt die andere Session sie.
        self.agent("a1", "TF1 Impl T1")
        self.importiere()
        basis = lies(self.datei)
        fremd = basis.replace("Impl T1", "Impl TX")  # gleich lang: die Größe allein verriete die Änderung nicht
        quelle = os.path.join(self.d, "fremd.md")
        with open(quelle, "w", encoding="utf-8") as f:
            f.write(fremd)
        self.agent("a2", "TF1 Impl T2")
        env = self.fake_git(f'cp "{quelle}" "{self.datei}.neu" && mv "{self.datei}.neu" "{self.datei}"')
        r = lauf("import", self.datei, "s1", home=self.home, env_extra=env)
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertIn("anderen Prozess", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(r.stdout, "")  # keine "#2 … eingetragen" für eine Zeile, die nicht geschrieben ist
        self.assertEqual(lies(self.datei), fremd)
        r = self.importiere()  # ohne die Störung geht derselbe Import durch und trägt den zweiten Agenten ein
        self.assertEqual(len(self.zeilen()), 2, r.stdout)

    def test_neue_datei_aus_import_hat_18_spalten(self):
        self.agent("a1", "TF1 Impl T1")
        self.importiere()
        kopf, trenn, zeile = tabellen(lies(self.datei))[0]
        self.assertEqual((zell(kopf), len(zell(trenn)), len(zell(zeile))), (KOPF18, 18, 18))

    def test_kopf_mit_eigener_17_spalte_bleibt_die_tabelle(self):
        # Ein von Hand um eine Spalte erweiterter Kopf (die ersten 16 Zellen Standard) ist ein Fremdkopf (Spec TF7
        # § 4.4) und wird nie beschrieben: add, import (neuer Agent und Update einer Zeile) und bewerte enden mit
        # einer Meldung samt Ausweg, die Datei bleibt byte-gleich. Sonst überschriebe `bewerte gekoppelt` die eigene
        # 17. Spalte, und `add` schriebe 18 Zellen unter einen Kopf mit 17. Dasselbe gilt für eine noch leere
        # Handformat-Tabelle (sonst legte `add` dort die erste Zeile an) und für einen anderen Kopf mit Datenzeilen
        # (16 eigene Spalten, Zahl vorn: `add` setzte seine Zeile dorthin, `bewerte` brächte einen IndexError).
        kopf = "| " + " | ".join(KOPF16 + ["Notiz"]) + " |"
        leer = "# Stats\n\n## Agenten\n\n" + kopf + "\n|" + "---|" * 17 + "\n\n## Threads\n"
        eigen = ("# Stats\n\n## Eigene Tabelle\n\n| " + " | ".join(f"s{n}" for n in range(16)) + " |\n|" + "---|" * 16
                 + "\n| 1 | " + " | ".join(f"w{n}" for n in range(15)) + " |\n")
        add_args = ("add", self.datei, "--rolle", "Impl T2", "--typ", "sonnet-xhigh", "--tokens", "1000", "--tf", "TF1",
                    "--zeit", "2026-12-02 10:00")
        zeile = ("| 1 | 2026-11-02 09:00 | TF1 | Impl T1 | sonnet-xhigh | sonnet | xhigh | 100 | 100 | 1000 | 1 | – | – "
                 "| – | – | fertig | meine Notiz |")
        hand = "# Stats\n\n## Agenten\n\n" + kopf + "\n|" + "---|" * 17 + "\n" + zeile + "\n\n## Threads\n"
        marke = "\n<!-- agent-stats:importiert a1:1:1 -->\n"  # a1 ist bekannt, das Transkript ist größer: Update
        self.agent("a1", "TF1 Impl T1")
        bewerte = {"input": json.dumps({"nr": 1, "gekoppelt": 2})}
        faelle = {
            "add": (hand, add_args, {}),
            "import neuer Agent": (hand, ("import", self.datei, "s1"), {"home": self.home}),
            "import Update einer Zeile": (hand + marke, ("import", self.datei, "s1"), {"home": self.home}),
            "bewerte": (hand, ("bewerte", self.datei), bewerte),
            "add in leere Handformat-Tabelle": (leer, add_args, {}),
            "add, anderer Kopf mit Datenzeilen": (eigen, add_args, {}),
            "bewerte, anderer Kopf mit Datenzeilen": (eigen, ("bewerte", self.datei), bewerte),
        }
        for name, (inhalt, args, extra) in faelle.items():
            with self.subTest(befehl=name):
                with open(self.datei, "w", encoding="utf-8") as f:
                    f.write(inhalt)
                r = lauf(*args, stand=ALT16_STAND, **extra)
                self.assertNotEqual(r.returncode, 0, r.stdout)
                self.assertNotIn("Traceback", r.stderr)
                self.assertIn("Standardspalten", r.stderr)  # der Ausweg steht in der Meldung
                self.assertIn("eigene Tabelle", r.stderr)
                self.assertEqual(lies(self.datei), inhalt)

    def test_alte_datei_import_zweimal(self):
        # Zusage TF1-D5: Eine Datei mit 16 Spalten wird beim Import angehoben, ohne dass die Tabelle sich
        # teilt, ein Agent doppelt eingetragen oder ein Urteil („gekoppelt“) beim Aktualisieren überschrieben wird.
        with open(self.datei, "w", encoding="utf-8") as f:
            f.write(ALT16)
        # Nichts zu importieren: nichts geschrieben, die Datei bleibt bei 16 Spalten.
        r = lauf("import", self.datei, "s1", home=self.home, stand=ALT16_STAND)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Nichts Neues", r.stdout)
        self.assertEqual(lies(self.datei), ALT16)
        # Neuer Agent: Zeile im Block der alten Tabelle (Nummer 96: 95 steht weiter unten), alles auf 18 Spalten.
        self.agent("a1", "TF1 Impl T9")
        self.importiere(stand=ALT16_STAND)
        text = lies(self.datei)
        b0, b1, b2 = [[zell(z) for z in b] for b in tabellen(text)]
        self.assertEqual(len(tabellen(text)), 3, text)  # keine zweite Agenten-Tabelle
        self.assertEqual([c[0] for c in b0], ["#", "---", "1", "2", "3", "4", "5", "6", "14b", "96"])
        self.assertEqual([c[0] for c in b1], ["#", "---", "90", "91"])
        self.assertEqual((b0[-1][2:4], b0[-1][16], b0[-1][17]), (["TF1", "Impl T9"], "–", "–"))
        self.assertEqual(len([z for b in tabellen(text) for z in b if z.startswith("| # |")]), 2)
        self.assertEqual(text.count("agent-stats:importiert"), 1)
        for c in b0[2:-1]:  # die alten Zeilen zählen unverändert weiter
            self.assertEqual(c[:16], zell(next(z for z in ALT16.splitlines() if z.startswith(f"| {c[0]} |"))))
        for c in b0 + b1 + b2:  # auch die kopflosen Zeilen 95 und 14c
            self.assertEqual(len(c), 18, c)
        # Zweiter Import: nichts doppelt, Datei byte-gleich.
        nach_erstem = text
        self.assertIn("Nichts Neues", self.importiere(stand=ALT16_STAND).stdout)
        self.assertEqual(lies(self.datei), nach_erstem)
        # Urteil „gekoppelt“ von Hand, danach wächst das Transkript: Import-Update lässt Spalte 17 und 18 stehen.
        r = lauf("bewerte", self.datei, input=json.dumps({"nr": 96, "gekoppelt": 3}))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.agent("a1", "TF1 Impl T9", nach=[("2026-11-10T10:30:00Z", "2026-11-10T10:31:00Z",
                                               {"input_tokens": 5, "output_tokens": 5}, 0)])
        r = self.importiere(stand=ALT16_STAND)
        self.assertIn("#96 aktualisiert", r.stdout)
        zeilen = [zell(z) for bl in tabellen(lies(self.datei)) for z in bl]
        z96 = [c for c in zeilen if c[0] == "96"]
        self.assertEqual(len(z96), 1)  # aktualisiert, keine zweite Zeile
        self.assertEqual((len(z96[0]), z96[0][14], z96[0][16], z96[0][17]), (18, "1", "3", "–"))
        self.assertEqual(next(c for c in zeilen if c[0] == "2")[16], "–")  # nur die eigene Zeile
        self.assertEqual({len(c) for c in zeilen}, {18})  # keine Zeile zweimal angehoben, keine blieb zurück
        self.assertIn("Nichts Neues", self.importiere(stand=ALT16_STAND).stdout)


KOPF16 = ["#", "Zeitpunkt", "TF", "Rolle", "Agent-Typ", "Modell", "Effort", "tokens", "Δ tokens", "duration_ms",
          "tool_uses", "B/W/K", "angenommen", "betriebsrelevant", "Fix-Runden", "Status"]
KOPF17 = KOPF16 + ["gekoppelt"]
KOPF18 = KOPF17 + ["frueher"]
ALT16_STAND = "gs@aaa (2026-11-01 10:00, main)"


def alt_zeile(nr, zeit, rolle, typ, tokens, ms, tools, bwk="–", angenommen="–", betrieb="–", fix="–"):
    modell, effort = typ.split("-")
    werte = [nr, zeit, "TF1", rolle, typ, modell, effort, tokens, tokens, ms, tools, bwk, angenommen, betrieb,
             fix, "fertig"]
    return "| " + " | ".join(str(w) for w in werte) + " |"


# Eine Statistikdatei aus der Zeit vor „gekoppelt“ (16 Spalten), erfundene Namen. Drei Tabellen:
# 1. die Agenten-Tabelle mit Standardkopf, Nummer „14b“ (für `ist_datenzeile` keine Datenzeile, eine Zelle nur „-“;
#    für Block-Status und Anhebung eine, weil die erste Zelle mit einer Ziffer beginnt) und dem Marker des Imports
#    dahinter,
# 2. eine zweite Tabelle mit Standardkopf außerhalb des Blocks (Nummern ab 90, die im Block fehlen),
# 3. ein Block ohne Kopf: Datenzeile 95 und „14c“ (beide werden mit angehoben).
ALT16 = "\n".join([
    "# Agent-Statistik · alt16", "",
    "- Repo: beispiel-a/alpha",
    f"- Skills: {ALT16_STAND}", "",
    "## Agenten", "",
    "| " + " | ".join(KOPF16) + " |", "|" + "---|" * 16,
    alt_zeile(1, "2026-11-02 09:00", "Spec-Review R1", "opus-xhigh", 120000, 300000, 12, "0/1/2", 2),
    alt_zeile(2, "2026-11-02 09:30", "Spec-Review R2", "opus-xhigh", 90000, 240000, 9, "0/0/1", 0),
    alt_zeile(3, "2026-11-02 10:00", "Impl T1", "sonnet-xhigh", 200000, 600000, 30, fix=1),
    alt_zeile(4, "2026-11-02 10:30", "Task-Review T1", "sonnet-high", 150000, 400000, 20, "1/2/0", 3, "1: Leck"),
    alt_zeile(5, "2026-11-02 11:00", "Impl T2", "sonnet-xhigh", 250000, 700000, 33, fix=2),
    alt_zeile(6, "2026-11-02 11:30", "Task-Review T2", "sonnet-high", 110000, 350000, 18, "0/1/0", 1, "2: Absturz"),
    alt_zeile("14b", "2026-11-02 12:00", "Nachtrag", "sonnet-high", 1000, "n/a", "n/a", bwk="-"),  # ASCII-„-“: keine Trennzeile
    "",
    "<!-- agent-stats:importiert alt1:1:100 alt2:2:100 -->",
    "",
    "## Notizen", "",
    "| " + " | ".join(KOPF16) + " |", "|---|---|---|---|---|---|---|---:|---:|---:|---:|:---:|---:|---|---:|---|",
    alt_zeile(90, "2026-11-03 10:00", "Impl T1", "sonnet-xhigh", 180000, 500000, 25),
    alt_zeile(91, "2026-11-03 10:30", "Task-Review T1", "sonnet-high", 130000, 380000, 19, "0/0/0", 0),
    "",
    "## Nachtrag", "",
    alt_zeile(95, "2026-11-04 10:00", "Spec-Review R3", "opus-xhigh", 70000, 200000, 7, "0/1/0", 1),
    alt_zeile("14c", "2026-11-04 10:30", "Nachtrag", "sonnet-high", 2000, "n/a", "n/a"),
    ""])
NEUE_ZEILE_ADD = ["96", "2026-12-02 10:00", "TF1", "Impl T9", "sonnet-xhigh", "sonnet", "xhigh", "n/a", "n/a",
                  "n/a", "n/a", "–", "–", "–", "–", "fertig", "–", "–"]
# Ausgabe von `summarize` und `summarize-all --root …` auf ALT16, einmal erzeugt mit dem Skript von origin/main
# (3ab323c, vor dem Umbau): `git show origin/main:auto-feature/scripts/agent-stats.py`. Die Zahlen stehen für
# die Zusage „alte Dateien liefern dieselben Zahlen“ und dürfen sich nicht mit dem Code ändern.
SUMMARIZE_ALT = """\
| Rolle | Agent-Typ | Läufe | Σ Δ tokens | Median Δ tokens | Dauer-Median | B/W/K | B+W je 100k (erhoben) | betriebsrelevant je 100k (erhoben) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Impl | sonnet-xhigh | 3 | 630.000 | 200.000 | 600 s | – | – | – |
| Task-Review | sonnet-high | 3 | 390.000 | 130.000 | 380 s | 1/3/0 | 1,03 (3 von 3) | 1,15 (2 von 3) |
| Spec-Review | opus-xhigh | 3 | 280.000 | 90.000 | 240 s | 0/2/3 | 0,71 (3 von 3) | – |
"""
SUMMARIZE_ALL_ALT = """\
1 Dateien, 9 Läufe, Σ Δ tokens 1.300.000

| Rolle | Agent-Typ | Läufe | Σ Δ tokens | Median Δ tokens | Dauer-Median | B/W/K | B+W je 100k (erhoben) | betriebsrelevant je 100k (erhoben) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Impl | sonnet-xhigh | 3 | 630.000 | 200.000 | 600 s | – | – | – |
| Task-Review | sonnet-high | 3 | 390.000 | 130.000 | 380 s | 1/3/0 | 1,03 (3 von 3) | 1,15 (2 von 3) |
| Spec-Review | opus-xhigh | 3 | 280.000 | 90.000 | 240 s | 0/2/3 | 0,71 (3 von 3) | – |

| Repo | Σ Δ tokens |
| --- | --- |
| beispiel-a | 1.300.000 |

Messphasen: noch keine Zeilen der Messgruppen (Spec-Review-H, Plan-Review-H, Impl-M).

## Selbstbewertung

Selbstbewertung: – (noch kein auto-feature-PR mit erhobenem frueher).
"""
# ALT16 nach einem `bewerte {"nr": 2, "gekoppelt": 1}` des Skripts von d6321fc (vor TF7), einmal erzeugt mit
# `git show d6321fc:auto-feature/scripts/agent-stats.py`: die Standardfassung mit 17 Spalten, samt der kopflosen
# 17er-Zeile 95 (14c bleibt bei 16 Zellen), wie sie seit TF1 in den Dateien steht.
ALT17 = """\
# Agent-Statistik · alt16

- Repo: beispiel-a/alpha
- Skills: gs@aaa (2026-11-01 10:00, main)

## Agenten

| # | Zeitpunkt | TF | Rolle | Agent-Typ | Modell | Effort | tokens | Δ tokens | duration_ms | tool_uses | B/W/K | angenommen | betriebsrelevant | Fix-Runden | Status | gekoppelt |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 2026-11-02 09:00 | TF1 | Spec-Review R1 | opus-xhigh | opus | xhigh | 120000 | 120000 | 300000 | 12 | 0/1/2 | 2 | – | – | fertig | – |
| 2 | 2026-11-02 09:30 | TF1 | Spec-Review R2 | opus-xhigh | opus | xhigh | 90000 | 90000 | 240000 | 9 | 0/0/1 | 0 | – | – | fertig | 1 |
| 3 | 2026-11-02 10:00 | TF1 | Impl T1 | sonnet-xhigh | sonnet | xhigh | 200000 | 200000 | 600000 | 30 | – | – | – | 1 | fertig | – |
| 4 | 2026-11-02 10:30 | TF1 | Task-Review T1 | sonnet-high | sonnet | high | 150000 | 150000 | 400000 | 20 | 1/2/0 | 3 | 1: Leck | – | fertig | – |
| 5 | 2026-11-02 11:00 | TF1 | Impl T2 | sonnet-xhigh | sonnet | xhigh | 250000 | 250000 | 700000 | 33 | – | – | – | 2 | fertig | – |
| 6 | 2026-11-02 11:30 | TF1 | Task-Review T2 | sonnet-high | sonnet | high | 110000 | 110000 | 350000 | 18 | 0/1/0 | 1 | 2: Absturz | – | fertig | – |
| 14b | 2026-11-02 12:00 | TF1 | Nachtrag | sonnet-high | sonnet | high | 1000 | 1000 | n/a | n/a | - | – | – | – | fertig | – |

<!-- agent-stats:importiert alt1:1:100 alt2:2:100 -->

## Notizen

| # | Zeitpunkt | TF | Rolle | Agent-Typ | Modell | Effort | tokens | Δ tokens | duration_ms | tool_uses | B/W/K | angenommen | betriebsrelevant | Fix-Runden | Status | gekoppelt |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 90 | 2026-11-03 10:00 | TF1 | Impl T1 | sonnet-xhigh | sonnet | xhigh | 180000 | 180000 | 500000 | 25 | – | – | – | – | fertig | – |
| 91 | 2026-11-03 10:30 | TF1 | Task-Review T1 | sonnet-high | sonnet | high | 130000 | 130000 | 380000 | 19 | 0/0/0 | 0 | – | – | fertig | – |

## Nachtrag

| 95 | 2026-11-04 10:00 | TF1 | Spec-Review R3 | opus-xhigh | opus | xhigh | 70000 | 70000 | 200000 | 7 | 0/1/0 | 1 | – | – | fertig | – |
| 14c | 2026-11-04 10:30 | TF1 | Nachtrag | sonnet-high | sonnet | high | 2000 | 2000 | n/a | n/a | – | – | – | – | fertig |
"""
# Volle Ausgabe von `summarize` auf ALT17, einmal erzeugt mit demselben Skript (d6321fc), inklusive der Spalten
# „gekoppelt“. Die Zusage „17er-Dateien liefern dieselben Zahlen“ hängt daran und darf sich nicht mit dem Code ändern.
SUMMARIZE_ALT17 = """\
| Rolle | Agent-Typ | Läufe | Σ Δ tokens | Median Δ tokens | Dauer-Median | B/W/K | B+W je 100k (erhoben) | betriebsrelevant je 100k (erhoben) | gekoppelt Σ | gekoppelt je Lauf (erhoben) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Impl | sonnet-xhigh | 3 | 630.000 | 200.000 | 600 s | – | – | – | – | – |
| Task-Review | sonnet-high | 3 | 390.000 | 130.000 | 380 s | 1/3/0 | 1,03 (3 von 3) | 1,15 (2 von 3) | – | – |
| Spec-Review | opus-xhigh | 3 | 280.000 | 90.000 | 240 s | 0/2/3 | 0,71 (3 von 3) | – | 1 | 1,00 (1 von 3) |
"""


def lies(pfad, modus="r"):
    with open(pfad, modus, **({} if "b" in modus else {"encoding": "utf-8"})) as f:
        return f.read()


def zell(zeile):
    return [c.strip() for c in zeile.strip().strip("|").split("|")]


def tabellen(text):
    """Blöcke aufeinanderfolgender Tabellenzeilen (Zeile beginnt mit „|“), je Block die Zeilen."""
    bloecke, akt = [], []
    for z in text.splitlines():
        if z.lstrip().startswith("|"):
            akt.append(z)
        elif akt:
            bloecke.append(akt)
            akt = []
    return bloecke + ([akt] if akt else [])


def ohne_tabellen(text):
    return [z for z in text.splitlines() if not z.lstrip().startswith("|")]


def neun(text):
    """Jede Tabellenzeile auf die ersten neun Zellen gekürzt: die neuen Spalten der Auswertung kommen dahinter."""
    return [("| " + " | ".join(z[2:-2].split(" | ")[:9]) + " |") if z.startswith("|") else z
            for z in text.splitlines()]


def angehoben(neu=(), gek=None, frueher=None):
    """Zellen der drei Tabellen von ALT16 nach der Anhebung auf 18 Spalten; neu: Zeilen am Ende der ersten Tabelle,
    gek / frueher: (Nummer, Wert) für die Zelle „gekoppelt“ (Index 16) bzw. „frueher“ (Index 17) einer Zeile."""
    b0, b1, b2 = [[zell(z) for z in b] for b in tabellen(ALT16)]
    auf = ["–", "–"]  # „gekoppelt“ und „frueher“ nicht erhoben
    soll = [[KOPF18, ["---"] * 18] + [c + auf for c in b0[2:]] + [list(n) for n in neu],
            [KOPF18, ["---"] * 18] + [c + auf for c in b1[2:]],
            [c + auf for c in b2]]  # kopflos; „14c“ beginnt mit einer Ziffer und zählt als Datenzeile
    for block in soll:
        for c in block:
            if gek and c[0] == str(gek[0]):
                c[16] = str(gek[1])
            if frueher and c[0] == str(frueher[0]):
                c[17] = str(frueher[1])
    return soll


def latin1_locale():
    """Name einer Nicht-UTF-8-Locale, die dieses System kennt (sonst fiele Python auf UTF-8 zurück), sonst None."""
    name = "en_SG.ISO8859-1"
    r = subprocess.run([sys.executable, "-c", "import sys; print(sys.stdout.encoding)"], capture_output=True,
                       text=True, env=dict(os.environ, LC_ALL=name))
    return name if r.returncode == 0 and "utf" not in r.stdout.lower() else None


LATIN1 = latin1_locale()


class Locale(Basis):
    @unittest.skipUnless(LATIN1, "keine Nicht-UTF-8-Locale installiert")
    def test_ein_und_ausgabe_sind_utf8_unabhaengig_von_der_locale(self):
        # Unter einer Latin-1-Locale bräche jede Ausgabe mit „–“, „Σ“ oder „Δ“ mit UnicodeEncodeError ab, und das
        # UTF-8 aus stdin (Heredoc von `bewerte`) landete als Zeichensalat in der Datei.
        env = {"LC_ALL": LATIN1}
        r = lauf("add", self.datei, "--rolle", "Task-Review T1", "--typ", "sonnet-high", "--tokens", "1000",
                 "--zeit", "2026-12-02 10:00", stand="gs@aaa (2026-11-01 10:00, main)", env_extra=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        r = lauf("bewerte", self.datei, input='{"nr": 1, "betrieb": "1: Härtung", "gekoppelt": "–"}\n', env_extra=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("| 1: Härtung |", lies(self.datei))
        r = lauf("summarize", self.datei, env_extra=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Σ Δ tokens", r.stdout)
        r = lauf("bewerte", self.datei, input='{"nr": 1, "gekoppelt": -1}\n', env_extra=env)  # Meldung mit „…“ auf stderr
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("„gekoppelt“ muss eine Ganzzahl", r.stderr)


class Anhebung(Basis):
    """Dateien mit 16 oder 17 Spalten (vor „gekoppelt“ bzw. „frueher“) bleiben les- und schreibbar und werden beim
    Schreiben auf 18 Spalten angehoben."""

    def alt(self, name="alt.md"):
        pfad = os.path.join(self.d, name)
        with open(pfad, "w", encoding="utf-8") as f:
            f.write(ALT16)
        return pfad

    def alt17(self, name="alt17.md"):
        pfad = os.path.join(self.d, name)
        with open(pfad, "w", encoding="utf-8") as f:
            f.write(ALT17)
        return pfad

    def struktur(self, pfad):
        return [[zell(z) for z in b] for b in tabellen(lies(pfad))]

    def test_alte_datei_zahlen_und_anhebung(self):
        datei = self.alt()
        r = lauf("summarize", datei)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(neun(r.stdout), SUMMARIZE_ALT.splitlines())
        root = os.path.join(self.d, "root")
        os.makedirs(os.path.join(root, "beispiel-a"))
        shutil.copy(datei, os.path.join(root, "beispiel-a", "2026-11-02-alt16.md"))
        r = lauf("summarize-all", "--root", root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(neun(r.stdout), SUMMARIZE_ALL_ALT.splitlines())
        self.assertEqual(lies(datei), ALT16)  # Lesen schreibt nichts
        # add: die neue Zeile ohne Δ zählt nicht, alle alten Tabellenzeilen haben danach 18 Zellen
        mit_add = self.alt("add.md")
        for fehler in (["--tokens", "viel"], ["--tokens", "n/a", "--fortsetzung-von", "999"]):  # Abbruch: nichts geschrieben
            with self.subTest(fehler=fehler):
                r = lauf("add", mit_add, "--rolle", "Impl T9", "--typ", "sonnet-xhigh", *fehler, stand=ALT16_STAND)
                self.assertNotEqual(r.returncode, 0)
                self.assertEqual(lies(mit_add), ALT16)
        r = lauf("add", mit_add, "--rolle", "Impl T9", "--typ", "sonnet-xhigh", "--tokens", "n/a", "--tf", "TF1",
                 "--zeit", "2026-12-02 10:00", stand=ALT16_STAND)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.struktur(mit_add), angehoben(neu=[NEUE_ZEILE_ADD]))
        self.assertEqual(ohne_tabellen(lies(mit_add)), ohne_tabellen(ALT16))
        r = lauf("summarize", mit_add)
        self.assertEqual(neun(r.stdout), SUMMARIZE_ALT.splitlines())
        self.assertIn("Nicht ausgewertet: #96", r.stderr)
        # ein zweites add auf der angehobenen Datei hebt nichts noch einmal an (keine 19 Zellen)
        r = lauf("add", mit_add, "--rolle", "Impl T10", "--typ", "sonnet-xhigh", "--tokens", "n/a", "--tf", "TF1",
                 "--zeit", "2026-12-02 10:00", stand=ALT16_STAND)
        self.assertEqual(r.returncode, 0, r.stderr)
        zweite = ["97", *NEUE_ZEILE_ADD[1:3], "Impl T10", *NEUE_ZEILE_ADD[4:]]
        self.assertEqual(self.struktur(mit_add), angehoben(neu=[NEUE_ZEILE_ADD, zweite]))
        # bewerte: gekoppelt auf einer alten 16-Zellen-Zeile
        mit_bewerte = self.alt("bewerte.md")
        r = lauf("bewerte", mit_bewerte, input=json.dumps({"nr": 2, "gekoppelt": 1}))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.struktur(mit_bewerte), angehoben(gek=(2, 1)))
        self.assertEqual(ohne_tabellen(lies(mit_bewerte)), ohne_tabellen(ALT16))
        r = lauf("summarize", mit_bewerte)
        self.assertEqual(neun(r.stdout), SUMMARIZE_ALT.splitlines())

    def test_17er_standarddatei_zahlen_und_anhebung(self):
        # Die Standardfassung seit TF1 (17 Spalten, samt kopfloser 17er-Zeile 95) liefert dieselben Zahlen wie vor
        # TF7, auch die Spalten „gekoppelt“, und wird beim Schreiben auf 18 Spalten angehoben.
        datei = self.alt17()
        b0, b1, b2 = self.struktur(datei)
        self.assertEqual((b0[0], b1[0], b2[0][0], len(b2[0])), (KOPF17, KOPF17, "95", 17))  # Fixture wie erzeugt
        r = lauf("summarize", datei)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout, SUMMARIZE_ALT17)  # volle Ausgabe: ein Lesen, das c[16] verlöre, ließe „1“ fallen
        root = os.path.join(self.d, "root")
        os.makedirs(os.path.join(root, "beispiel-a"))
        shutil.copy(datei, os.path.join(root, "beispiel-a", "2026-11-02-alt17.md"))
        r = lauf("summarize-all", "--root", root)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(neun(r.stdout), SUMMARIZE_ALL_ALT.splitlines())
        self.assertEqual(lies(datei), ALT17)  # Lesen schreibt nichts

        def gekoppelt(bloecke):  # Nummer → Zelle „gekoppelt“ aller Datenzeilen; prüft nebenbei: 18 Zellen, „frueher“ „–“
            zeilen = [c for b in bloecke for c in b if c[0][:1].isdigit()]
            self.assertEqual({len(c) for c in zeilen}, {18}, zeilen)
            self.assertEqual({c[17] for c in zeilen}, {"–"})
            return {c[0]: c[16] for c in zeilen}

        # add: Kopf und Trennzeile 18 Zellen, jede Datenzeile 18 Zellen (auch die kopflose 95), „gekoppelt“ bleibt
        mit_add = self.alt17("add.md")
        r = lauf("add", mit_add, "--rolle", "Impl T9", "--typ", "sonnet-xhigh", "--tokens", "n/a", "--tf", "TF1",
                 "--zeit", "2026-12-02 10:00", stand=ALT16_STAND)
        self.assertEqual(r.returncode, 0, r.stderr)
        nach_add = self.struktur(mit_add)
        self.assertEqual((nach_add[0][0], nach_add[1][0]), (KOPF18, KOPF18))
        self.assertEqual((len(nach_add[0][1]), len(nach_add[1][1])), (18, 18))
        self.assertEqual(nach_add[0][-1], NEUE_ZEILE_ADD)  # am Ende des Standardblocks
        soll = {"1": "–", "2": "1", "3": "–", "4": "–", "5": "–", "6": "–", "14b": "–", "90": "–", "91": "–",
                "95": "–", "14c": "–", "96": "–"}
        self.assertEqual(gekoppelt(nach_add), soll)
        self.assertEqual(ohne_tabellen(lies(mit_add)), ohne_tabellen(ALT17))
        self.assertEqual(lauf("summarize", mit_add).stdout, SUMMARIZE_ALT17)
        # bewerte auf der kopflosen 17er-Zeile 95: kein Traceback, der Wert landet dort, die Zeile hat danach 18 Zellen
        mit_bewerte = self.alt17("bewerte.md")
        r = lauf("bewerte", mit_bewerte, input=json.dumps({"nr": 95, "gekoppelt": 2}))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        soll_bewerte = {k: v for k, v in soll.items() if k != "96"}  # ohne die Zeile aus dem add
        self.assertEqual(gekoppelt(self.struktur(mit_bewerte)), {**soll_bewerte, "95": "2"})
        self.assertEqual(neun(lauf("summarize", mit_bewerte).stdout), SUMMARIZE_ALT.splitlines())
        # dasselbe mit „frueher“ auf der kopflosen 17er-Zeile 95 (angenommen 1): der Wert landet in Zelle 18
        mit_frueher = self.alt17("frueher.md")
        r = lauf("bewerte", mit_frueher, input=json.dumps({"nr": 95, "frueher": 1}))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        nach_frueher = [c for b in self.struktur(mit_frueher) for c in b if c[0][:1].isdigit()]
        self.assertEqual({c[0]: c[17] for c in nach_frueher}, {**{k: "–" for k in soll_bewerte}, "95": "1"})
        self.assertEqual({len(c) for c in nach_frueher}, {18})
        self.assertEqual(neun(lauf("summarize", mit_frueher).stdout), SUMMARIZE_ALT.splitlines())
        # Ein älterer Skriptstand schreibt unter einen 18er-Kopf Zeilen mit 17 Zellen: das nächste bewerte füllt
        # sie auf, ohne etwas zu verschieben.
        zeilen = lies(mit_add).splitlines()
        for i, z in enumerate(zeilen):
            if z.startswith(("| 3 |", "| 96 |")):
                zeilen[i] = z[:-len(" – |")]
        unter18 = os.path.join(self.d, "unter18.md")
        with open(unter18, "w", encoding="utf-8") as f:
            f.write("\n".join(zeilen) + "\n")
        vorher = self.struktur(unter18)
        self.assertEqual([len(c) for c in vorher[0] if c[0] in ("3", "96")], [17, 17])  # Fixture wie gedacht
        r = lauf("bewerte", unter18, input=json.dumps({"nr": 96, "gekoppelt": 4}))
        self.assertEqual(r.returncode, 0, r.stderr)
        erwartet = [[c + ["–"] if c[0] in ("3", "96") else c for c in b] for b in vorher]
        for b in erwartet:
            for c in b:
                if c[0] == "96":
                    c[16] = "4"
        self.assertEqual(self.struktur(unter18), erwartet)
        # und „frueher“ landet auf einer solchen 17er-Zeile in Zelle 18 (Zeile 3 hat angenommen „–“, also „–“ als Wert)
        zeilen = lies(mit_add).splitlines()
        for i, z in enumerate(zeilen):
            if z.startswith(("| 4 |", "| 96 |")):
                zeilen[i] = z[:-len(" – |")]
        unter18b = os.path.join(self.d, "unter18b.md")
        with open(unter18b, "w", encoding="utf-8") as f:
            f.write("\n".join(zeilen) + "\n")
        self.assertEqual([len(c) for b in self.struktur(unter18b) for c in b if c[0] in ("4", "96")], [17, 17])
        r = lauf("bewerte", unter18b, input=json.dumps({"nr": 4, "frueher": 3}))  # Zeile 4 hat angenommen 3
        self.assertEqual(r.returncode, 0, r.stderr)
        nach = {c[0]: c for b in self.struktur(unter18b) for c in b if c[0] in ("4", "96")}
        self.assertEqual((len(nach["4"]), nach["4"][17], nach["4"][16]), (18, "3", "–"))
        self.assertEqual((len(nach["96"]), nach["96"][17]), (18, "–"))

    def test_add_schreibt_in_den_standardblock_und_laesst_fremde_tabellen_stehen(self):
        # Zwei Tabellen mit eigenem Kopf liegen vor dem Standardkopf: eine mit 16 eigenen Spalten und Zahlen vorn
        # (fremd, weil Datenzeilen darunter stehen), eine im Handformat (Standardspalten plus „Notiz“). Hinter dem
        # Standardblock folgt im selben Tabellenblock eine weitere Tabelle. Ein Ziel „erster Treffer auf die
        # 16 Standardspalten“ bräche ab oder schriebe in die Handformat-Tabelle; ein Ende „Tabellenblock“ legte die neue
        # Zeile unter den fremden Kopf dahinter; eine Anhebung nach Zellenzahl allein hängte „–“ an fremde Zeilen.
        eigen = ["| " + " | ".join(f"s{n}" for n in range(16)) + " |", "|" + "---|" * 16,
                 "| 1 | " + " | ".join(f"w{n}" for n in range(15)) + " |"]
        hand = ["| " + " | ".join(KOPF16 + ["Notiz"]) + " |", "|" + "---|" * 17,
                "| 7 | " + " | ".join(["x"] * 15) + " | meine Notiz |"]
        zeile1 = ("| 1 | 2026-11-02 09:00 | TF1 | Impl T1 | sonnet-xhigh | sonnet | xhigh | 100 | 100 | 1000 | 1 | – | – "
                  "| – | – | fertig | – |")
        standard = ["| " + " | ".join(KOPF17) + " |", "|" + "---|" * 17, zeile1]
        runden = ["| Runde | Befunde |", "| --- | --- |", "| 1 | 3 |"]
        vorne = "\n".join(["# Stats", "", f"- Skills: {ALT16_STAND}", "", "## Eigene Tabelle", "", *eigen, "",
                           "## Handformat", "", *hand, "", "## Agenten", ""])
        with open(self.datei, "w", encoding="utf-8") as f:
            f.write(vorne + "\n" + "\n".join(standard + runden) + "\n")
        r = lauf("add", self.datei, "--rolle", "Impl T2", "--typ", "sonnet-xhigh", "--tokens", "n/a", "--tf", "TF1",
                 "--zeit", "2026-12-02 10:00", stand=ALT16_STAND)
        self.assertEqual(r.returncode, 0, r.stderr)
        text = lies(self.datei)
        self.assertTrue(text.startswith(vorne + "\n"), text)  # fremde Tabellen und Text davor byte-gleich
        # Nummer 8: die Zählung läuft wie bisher über alle Datenzeilen der Datei (die Handformat-Zeile hat 7)
        neu = ["8", "2026-12-02 10:00", "TF1", "Impl T2", "sonnet-xhigh", "sonnet", "xhigh", "n/a", "n/a", "n/a", "n/a",
               "–", "–", "–", "–", "fertig", "–", "–"]
        self.assertEqual([zell(z) for z in tabellen(text)[2]],
                         [KOPF18, ["---"] * 18, zell(zeile1) + ["–"], neu, *[zell(z) for z in runden]])

    def test_bewerte_gekoppelt_typen(self):
        # Typ- und Nenner-Prüfung für „gekoppelt“ und „frueher“ (TF7-D2). Datei danach jeweils byte-gleich.
        datei = self.alt()
        vorher = lies(datei, "rb")
        # Nicht als Zahl oder „–“ (U+2013) gültig: die Meldung nennt Feld und Eingabezeile, „gekoppelt“ wörtlich.
        for feld in ("gekoppelt", "frueher"):
            for roh in ("-1", "2.0", '"3"', "true", "null", '"-"'):
                with self.subTest(feld=feld, wert=roh):
                    r = lauf("bewerte", datei, input=f'{{"nr": 2, "{feld}": {roh}}}')
                    self.assertNotEqual(r.returncode, 0)
                    self.assertIn("Eingabezeile 1", r.stderr)
                    self.assertIn(f"„{feld}“ muss eine Ganzzahl ≥ 0 oder „–“ sein, nicht {roh}. Nichts geschrieben.",
                                  r.stderr)
                    self.assertNotIn("Traceback", r.stderr)
                    self.assertEqual(lies(datei, "rb"), vorher)
        # Eine gültige Zeile rettet die ungültige dahinter nicht: erst alles prüfen, dann schreiben.
        for feld in ("gekoppelt", "frueher"):
            with self.subTest(feld=feld):
                r = lauf("bewerte", datei, input=f'{{"nr": 1, "{feld}": 2}}\n{{"nr": 2, "{feld}": -1}}\n')
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("Eingabezeile 2", r.stderr)
                self.assertEqual(lies(datei, "rb"), vorher)
        # Gültig: nur die adressierte Zeile ändert sich, alle anderen haben „–“. Zeile 1 hat angenommen 2.
        for nr, wert, erwartet in ((2, 2, 2), (2, "–", "–"), (5, 0, 0)):
            with self.subTest(feld="gekoppelt", nr=nr, wert=wert):
                r = lauf("bewerte", datei, input=json.dumps({"nr": nr, "gekoppelt": wert}, ensure_ascii=False))
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(self.struktur(datei), angehoben(gek=(nr, erwartet) if erwartet != "–" else None))
        for wert in (0, 1, 2):  # nr 1: angenommen 2, also ist jedes frueher bis 2 gültig
            with self.subTest(feld="frueher", wert=wert):
                frisch = self.alt(f"frueher{wert}.md")
                r = lauf("bewerte", frisch, input=json.dumps({"nr": 1, "frueher": wert}))
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(self.struktur(frisch), angehoben(frueher=(1, wert)))  # richtige Spalte, sonst nichts
        frisch = self.alt("frueher-strich.md")
        r = lauf("bewerte", frisch, input=json.dumps({"nr": 3, "frueher": "–"}, ensure_ascii=False))
        self.assertEqual(r.returncode, 0, r.stderr)  # „–“ braucht keinen Nenner: angenommen von #3 ist „–“
        self.assertEqual(self.struktur(frisch), angehoben(frueher=(3, "–")))
        # Nenner-Prüfung: frueher aus Ziffern braucht angenommen aus Ziffern und mindestens so groß. Zeile 6 hat
        # angenommen 1, Zeile 3 „–“. Frische Datei: die gültigen Läufe oben haben `datei` verändert.
        datei = self.alt("nenner-ungueltig.md")
        vorher = lies(datei, "rb")
        for eingabe in ('{"nr": 6, "frueher": 2}', '{"nr": 3, "frueher": 0}'):
            with self.subTest(eingabe=eingabe):
                r = lauf("bewerte", datei, input=eingabe)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("„frueher“ braucht „angenommen“ als Ganzzahl ≥ frueher", r.stderr)
                self.assertNotIn("Traceback", r.stderr)
                self.assertEqual(lies(datei, "rb"), vorher)
        nenner = self.alt("nenner.md")
        r = lauf("bewerte", nenner, input='{"nr": 6, "angenommen": "8/8"}')  # „8/8“ ist keine Ganzzahl
        self.assertEqual(r.returncode, 0, r.stderr)
        mit_bruch = lies(nenner, "rb")
        for eingabe in ('{"nr": 6, "frueher": 2}', '{"nr": 6, "angenommen": "8/8", "frueher": 2}'):
            with self.subTest(eingabe=eingabe):
                r = lauf("bewerte", nenner, input=eingabe)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("„frueher“ braucht „angenommen“ als Ganzzahl ≥ frueher", r.stderr)
                self.assertEqual(lies(nenner, "rb"), mit_bruch)
        # angenommen 3 und frueher 2 in einer Zeile sind gültig (Zeile 2 hat angenommen 0).
        frisch = self.alt("gleichzeitig.md")
        r = lauf("bewerte", frisch, input='{"nr": 2, "angenommen": 3, "frueher": 2}')
        self.assertEqual(r.returncode, 0, r.stderr)
        soll = angehoben(frueher=(2, 2))
        next(c for c in soll[0] if c[0] == "2")[12] = "3"
        self.assertEqual(self.struktur(frisch), soll)
        # In einem Aufruf: die spätere Eingabe senkt angenommen unter frueher. Die Prüfung gilt dem Ergebnis nach
        # allen Eingabezeilen, nicht jeder Eingabezeile einzeln (die erste ist für sich gültig).
        r = lauf("bewerte", datei, input='{"nr": 2, "angenommen": 3, "frueher": 2}\n{"nr": 2, "angenommen": 1}\n')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("„frueher“ braucht „angenommen“ als Ganzzahl ≥ frueher", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(lies(datei, "rb"), vorher)
        # Härtung TF7, Frage 8: Steht frueher schon in der Datei und ändert die Eingabe nur angenommen (in einem späteren
        # Aufruf, etwa beim Nachzählen), gilt die Prüfung auch: Freitext und ein Nenner unter frueher gehen nicht durch.
        mit_frueher = lies(frisch, "rb")  # Zeile 2: angenommen 3, frueher 2
        for eingabe in ('{"nr": 2, "angenommen": 1}', '{"nr": 2, "angenommen": "8/8"}'):
            with self.subTest(eingabe=eingabe):
                r = lauf("bewerte", frisch, input=eingabe)
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("„frueher“ braucht „angenommen“ als Ganzzahl ≥ frueher", r.stderr)
                self.assertEqual(lies(frisch, "rb"), mit_frueher)

    def test_neue_datei_aus_add_hat_18_spalten(self):
        # Sonst stünde über den 18-Zellen-Zeilen ein kürzerer Kopf, bis ein späteres Schreiben ihn anhebt; eine
        # gerenderte Tabelle blendet die überzählige Zelle aus, „frueher“ wäre in der Ansicht nicht zu sehen.
        self.add("Impl T1", 1000)
        kopf, trenn, zeile = tabellen(lies(self.datei))[0]
        self.assertEqual((zell(kopf), len(zell(trenn)), len(zell(zeile))), (KOPF18, 18, 18))

    def test_gekoppelt_zelle_zaehlt_nur_reine_ziffern(self):
        # Von Hand eingetragene Zellen zählen nur, wenn sie ganz aus den Ziffern 0–9 bestehen. „²“ ist für
        # str.isdigit() eine Ziffer, int("²") wirft ValueError (summarize bräche mit Traceback ab); „2,5“ und
        # „3 offen“ zählten bei einem bloßen Präfix-Treffer als 2 und 3 und verfälschten die Summe ohne Hinweis.
        # Das gilt auch für „frueher“ und „angenommen“ (TF7-D2): dort bricht „²“ die Auswertung ebenso ab; ein
        # Präfix-Treffer bei „frueher“ fängt der Test der Selbstbewertung in summarize-all, denn summarize gibt es nicht aus.
        zellen_ = ["²", "2,5", "3 offen", "4"]
        for n in range(len(zellen_)):
            self.add("Impl T1", 1000 * (n + 1))
        zeilen = lies(self.datei).splitlines()
        for i, z in enumerate(zeilen):
            c = zell(z)
            if z.startswith("|") and c[0].isdigit():
                c[16] = zellen_[int(c[0]) - 1]  # Spalte „gekoppelt“ nach Index, die letzte Zelle ist „frueher“
                c[17] = zellen_[-int(c[0])]  # „frueher“ dieselben Werte in umgekehrter Reihenfolge
                c[12] = zellen_[int(c[0]) - 1]  # und „angenommen“: auch dort darf „²“ nichts abbrechen
                zeilen[i] = "| " + " | ".join(c) + " |"
        with open(self.datei, "w", encoding="utf-8") as f:
            f.write("\n".join(zeilen) + "\n")
        self.assertIn("| ² |", lies(self.datei))
        r = lauf("summarize", self.datei)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        zeile = next(z for z in r.stdout.splitlines() if z.startswith("| Impl |"))
        self.assertEqual([zell(zeile)[2], *zell(zeile)[9:]], ["4", "4", "4,00 (1 von 4)"])


def zeile_add(datei, rolle, typ, tf="TF1", zeit="2026-12-02 10:00", *extra):
    r = lauf("add", datei, "--rolle", rolle, "--typ", typ, "--tokens", "100000", "--tf", tf,
             "--zeit", zeit, *extra)
    assert r.returncode == 0, r.stderr
    return r


class Messphasen(Basis):
    def test_impl_teiltasks_sind_eigene_tasks(self):  # R1-1, R1-9, R1-6b
        for t in ("T6a", "T6b", "T6c"):
            zeile_add(self.datei, f"Impl-M {t}", "sonnet-high")
            zeile_add(self.datei, f"Task-Review {t}", "sonnet-high", "TF1", "2026-12-02 10:10", "--bwk", "0/1/0")
        zeile_add(self.datei, "Impl-M T6d", "sonnet-high")  # ohne Review: zählt nicht
        zeile_add(self.datei, "Impl-M T8", "sonnet-high")
        zeile_add(self.datei, "Impl-M T8", "sonnet-high", "TF1", "2026-12-02 10:05")  # zweite Zeile desselben Tasks
        zeile_add(self.datei, "Task-Review T8", "sonnet-high", "TF1", "2026-12-02 10:10", "--bwk", "0/2/0")
        zeile_add(self.datei, "Impl-M T10", "sonnet-high")  # nur Re-Review bewertet: zählt nicht
        zeile_add(self.datei, "Re-Review T10 R1", "sonnet-high", "TF1", "2026-12-02 10:10", "--bwk", "0/1/0")
        zeile_add(self.datei, "Impl-M T12", "sonnet-high", "TF1", "Start")  # ohne gültiges Datum: zählt nicht
        zeile_add(self.datei, "Task-Review T12", "sonnet-high", "TF1", "2026-12-02 10:10", "--bwk", "0/1/0")
        r = lauf("summarize-all", "--root", self.d)
        self.assertEqual(r.returncode, 0, r.stderr)
        m = next(z for z in r.stdout.splitlines() if z.startswith("| Implementierer | Impl-M"))
        self.assertIn("| 4 (20) | 1,25 |", m)

    def test_thread_zeile_mit_pfeil_im_betrieb_stuerzt_nicht_ab(self):  # R1-7
        zeile_add(self.datei, "Spec-Review-H R1", "opus-high", "TF2", "2026-12-02 10:00", "--bwk", "0/1/0",
                  "--betrieb", "1: Retry ↳ doppelte Buchung")
        r = lauf("summarize-all", "--root", self.d)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_ie_trifft_normalisiertes_tf(self):  # R1-8
        zeile_add(self.datei, "Spec-Review-H R1", "opus-high", "TF2A", "2026-12-02 10:00", "--bwk", "0/1/0")
        zeile_add(self.datei, "Spec-Review-H R1", "opus-high", "TF6", "2026-12-02 10:00", "--bwk", "0/1/0")
        with open(self.datei, "a", encoding="utf-8") as f:
            f.write("\n## Threads\n\n| Thread | Modell | Input-Äquivalent |\n| --- | --- | --- |\n"
                    "|   ↳ opus-high: TF2a Spec-Review-H R1 | opus-5-5 | 1.000.000 |\n"
                    "|   ↳ opus-high: tf6: Spec-Review-H R1 | opus-5-5 | 3.000.000 |\n")
        r = lauf("summarize-all", "--root", self.d)
        a = next(z for z in r.stdout.splitlines() if z.startswith("| Opus-Effort Spec-Review | Spec-Review-H"))
        self.assertTrue(a.rstrip().endswith("| 2.000.000 |"), a)

    def test_review_messphase_zaehlt_ab_beginn_und_meldet_ziel(self):
        for i in range(20):
            zeile_add(self.datei, "Spec-Review-H R1", "opus-high", f"TF{2 * i + 2}", "2026-12-02 10:00",
                      "--bwk", "0/2/1", "--betrieb", "1: x")
            zeile_add(self.datei, "Spec-Review R1", "opus-xhigh", f"TF{2 * i + 1}", "2026-12-02 10:00",
                      "--bwk", "1/1/0", "--betrieb", "2: x; y")
        # vor Beginn der Messphase: zählt nicht
        zeile_add(self.datei, "Spec-Review R1", "opus-xhigh", "TF99", "2026-11-20 10:00", "--bwk", "9/9/9")
        r = lauf("summarize-all", "--root", self.d)
        self.assertEqual(r.returncode, 0, r.stderr)
        a = next(z for z in r.stdout.splitlines() if z.startswith("| Opus-Effort Spec-Review | Spec-Review-H"))
        b = next(z for z in r.stdout.splitlines() if z.startswith("| Opus-Effort Spec-Review | Spec-Review |"))
        self.assertIn("| 20 (20) | 2,00 | 1,00 |", a)
        self.assertIn("| 20 (20) | 2,00 | 2,00 |", b)
        self.assertIn("Opus-Effort Spec-Review: abgeschlossen am 2026-12-09 (20 und 20)", r.stdout)
        self.assertIn("Opus-Effort Plan-Review: abgeschlossen am 2026-12-09 (0 und 0)", r.stdout)
        self.assertNotIn("Entscheidung des Users fällig", r.stdout)

    def test_abgeschlossene_messphase_zaehlt_bis_ende(self):
        # Fängt: Zeilen nach dem Tag der Entscheidung zählen weiter (fehlende oder falsche Grenze „ende“)
        zeile_add(self.datei, "Spec-Review-H R1", "opus-high", "TF2", "2026-12-09 23:59", "--bwk", "0/1/0")
        zeile_add(self.datei, "Spec-Review-H R1", "opus-high", "TF4", "2026-12-10 00:01", "--bwk", "0/1/0")
        r = lauf("summarize-all", "--root", self.d)
        self.assertEqual(r.returncode, 0, r.stderr)
        a = next(z for z in r.stdout.splitlines() if z.startswith("| Opus-Effort Spec-Review | Spec-Review-H"))
        self.assertIn("| 1 (20) |", a)

    def test_laufende_messphase_meldet_ziel_und_offene_entscheidung(self):  # R1-2
        # MESSPHASEN ist eine Konstante und hat heute nur abgeschlossene Einträge, die CLI erreicht den Zweig
        # ohne „ende“ nicht: Der Test ruft messphasen(rows) mit einem Eintrag ohne „ende“ auf. Fängt: die
        # Meldung „Abbruchkriterium erreicht … Entscheidung des Users fällig“ fehlt oder kommt zu früh.
        spec = importlib.util.spec_from_file_location("agent_stats_modul", SKRIPT)
        modul = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modul)
        laufend = {"name": "Testphase", "seit": "2026-12-01", "ziel": 2, "art": "review",
                   "a": ("Spec-Review-H", "opus-high"), "b": ("Spec-Review", "opus-xhigh")}
        for i in range(2):
            zeile_add(self.datei, "Spec-Review-H R1", "opus-high", f"TF{2 * i + 2}", "2026-12-02 10:00",
                      "--bwk", "0/1/0")
            zeile_add(self.datei, "Spec-Review R1", "opus-xhigh", f"TF{2 * i + 1}", "2026-12-02 10:00",
                      "--bwk", "0/1/0")
        zeile_add(self.datei, "Spec-Review R1", "opus-xhigh", "TF9", "2026-12-20 10:00", "--bwk", "0/1/0")
        rows = modul.lies_zeilen(self.datei)
        with unittest.mock.patch.object(modul, "MESSPHASEN", [laufend]):
            erreicht = "\n".join(modul.messphasen(rows))
            nur_eine = "\n".join(modul.messphasen([r for r in rows if r["tf"] != "TF2"]))
        self.assertIn("Abbruchkriterium erreicht (2 und 3), Entscheidung des Users fällig", erreicht)
        self.assertNotIn("abgeschlossen", erreicht)
        self.assertIn("Testphase: läuft (1 und 3 von je 2, seit 2026-12-01).", nur_eine)
        self.assertNotIn("Entscheidung des Users fällig", nur_eine)

    def test_impl_messphase_verbindet_task_review_und_fixer(self):
        zeile_add(self.datei, "Impl-M T2", "sonnet-high", "TF1", "2026-12-02 10:00", "--fix-runden", "1")
        zeile_add(self.datei, "Task-Review T2", "sonnet-high", "TF1", "2026-12-02 10:10",
                  "--bwk", "0/2/1", "--betrieb", "1: x")
        zeile_add(self.datei, "Fix T2", "sonnet-high", "TF1", "2026-12-02 10:20")
        zeile_add(self.datei, "Re-Review T2 R1", "sonnet-high", "TF1", "2026-12-02 10:30", "--bwk", "0/1/0")
        zeile_add(self.datei, "Impl-M T4", "sonnet-high", "TF1", "2026-12-02 11:00")  # ohne Review: zählt nicht
        zeile_add(self.datei, "Impl-V T3", "sonnet-xhigh", "TF1", "2026-12-02 12:00")
        zeile_add(self.datei, "Task-Review T3", "sonnet-high", "TF1", "2026-12-02 12:10", "--bwk", "0/0/2",
                  "--betrieb", "0")
        zeile_add(self.datei, "Task-Review T2", "sonnet-high", "TF2", "2026-12-02 12:20", "--bwk", "5/5/5")  # anderes TF
        r = lauf("summarize-all", "--root", self.d)
        self.assertEqual(r.returncode, 0, r.stderr)
        m = next(z for z in r.stdout.splitlines() if z.startswith("| Implementierer | Impl-M"))
        v = next(z for z in r.stdout.splitlines() if z.startswith("| Implementierer | Impl-V"))
        self.assertIn("| 1 (20) | 3,00 | 1,00 | 2,00 |", m)
        self.assertIn("| 1 (20) | 0,00 | 0,00 | 0,00 |", v)

    def test_ie_aus_threads_abschnitt(self):
        zeile_add(self.datei, "Spec-Review-H R1", "opus-high", "TF2", "2026-12-02 10:00", "--bwk", "0/1/0")
        with open(self.datei, "a", encoding="utf-8") as f:
            f.write("\n## Threads\n\n| Thread | Modell | Input-Äquivalent |\n| --- | --- | --- |\n"
                    "|   ↳ opus-high: TF2 Spec-Review-H R1 | opus-5-5 | 1.234.000 |\n")
        r = lauf("summarize-all", "--root", self.d)
        a = next(z for z in r.stdout.splitlines() if z.startswith("| Opus-Effort Spec-Review | Spec-Review-H"))
        self.assertTrue(a.rstrip().endswith("| 1.234.000 |"), a)


class Selbstbewertung(Basis):
    """Block „Selbstbewertung“ von summarize-all (Spec TF7 § 4.6): das CLI mit Dateien unter --root, ohne Mocks."""

    def pr_datei(self, repo, name, zeilen, herkunft="auto-feature", repo_kopf=None):
        """<root>/<repo>/<name> im 18-Spalten-Format; zeilen: (TF, Rolle, angenommen, frueher) je Datenzeile.
        repo_kopf: Wert der Kopfzeile „- Repo:“ (Standard „beispiel/<repo>“, „“ = keine Zeile)."""
        ordner = os.path.join(self.d, repo)
        os.makedirs(ordner, exist_ok=True)
        repo_kopf = f"beispiel/{repo}" if repo_kopf is None else repo_kopf
        text = [f"# Agent-Statistik · {name}", ""] + ([f"- Repo: {repo_kopf}"] if repo_kopf else []) + [
                f"- Herkunft: {herkunft}", "",
                "## Agenten", "", "| " + " | ".join(KOPF18) + " |", "|" + "---|" * 18]
        for nr, (tf, rolle, angenommen, frueher) in enumerate(zeilen, 1):
            werte = [nr, "2026-12-02 10:00", tf, rolle, "sonnet-high", "sonnet", "high", 1000, 1000, "n/a", "n/a",
                     "–", angenommen, "–", "–", "fertig", "–", frueher]
            text.append("| " + " | ".join(str(w) for w in werte) + " |")
        with open(os.path.join(ordner, name), "w", encoding="utf-8") as f:
            f.write("\n".join(text) + "\n")

    def ausgabe(self, *args):
        r = lauf("summarize-all", "--root", self.d, *args)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        return r.stdout

    def block(self, stdout):
        """Zeilen ab der Überschrift; der Block steht einmal und am Ende der Ausgabe."""
        z = stdout.splitlines()
        self.assertEqual(z.count("## Selbstbewertung"), 1)
        return z[z.index("## Selbstbewertung"):]

    def status(self, stdout):
        """Die Statuszeile des Blocks; der Satz „Abbruchkriterium erreicht“ steht auch in den Messphasen."""
        z = [x for x in stdout.splitlines() if x.startswith(("Selbstbewertung:", "**Selbstbewertung:"))]
        self.assertEqual(len(z), 1, z)
        return z[0]

    def test_zaehlt_pr_summen_und_quote(self):
        # Fängt: falsche PR-Zählung (Dateien statt PRs, Repo oder tf_norm vergessen), Freitext und Präfix-Treffer
        # im Nenner oder bei frueher, Zahlen in einer Delta-Review-Zeile (zählt nur Review R1), Dateien ohne Herkunft auto-feature, falsches Quote-Format, eine Summe, die
        # nur den größten oder die Zahl der Zeilen mit Wert nimmt (TF7-D4).
        self.pr_datei("alpha", "2026-12-01-pr12-a.md", [("PR12", "Review R1 Korrektheit", 3, 1),
                                                         ("PR12", "Review R1 Verträge", 1, 0)])
        self.pr_datei("alpha", "2026-12-02-pr12-b.md", [("12", "Review R1 Korrektheit", 2, 2)])  # derselbe PR
        self.pr_datei("beta", "2026-12-03-pr12.md", [("#12", "Review R1 Korrektheit", 2, 0)])  # zweites Repo
        self.pr_datei("alpha", "2026-12-04-sonst.md", [("PR20", "Review R1 Korrektheit", 100, 50)], herkunft="sonst")
        self.pr_datei("alpha", "2026-12-05-ungueltig.md", [("PR13", "Review R1 Korrektheit", "8/8", 3),
                                                            ("PR13", "Review R1 Verträge", 5, "3 offen"),
                                                            ("PR13", "Delta-Review R2", 7, 4)])  # Zahlen in einer Delta-Zeile: zählt nicht (nur Review R1)
        erwartet = ["## Selbstbewertung", "",
                    "| geprüfte auto-feature-PRs | ausgelieferte Befunde | davon früher abgelehnt | Quote |",
                    "| --- | --- | --- | --- |",
                    "| 2 | 8 | 3 | 37,5 % |", "",
                    "Selbstbewertung: läuft (2 von 20 PRs)."]
        self.assertEqual(self.block(self.ausgabe()), erwartet)
        # --nach-version filtert nicht: derselbe Block, einmal
        self.assertEqual(self.block(self.ausgabe("--nach-version")), erwartet)
        # --seit gilt: nur noch die Dateien ab dem 3.12. (beta, sonst, ungueltig); 0 früher bei 2 ausgelieferten
        # ist „0,0 %“, nicht „–“
        seit = self.block(self.ausgabe("--seit", "2026-12-03"))
        self.assertEqual(seit[4], "| 1 | 2 | 0 | 0,0 % |")
        self.assertEqual(seit[-1], "Selbstbewertung: läuft (1 von 20 PRs).")

    def test_summe_null_ergibt_strich_statt_division(self):
        # Fängt: ZeroDivisionError und „0“ oder „0,0 %“ statt „–“ bei n ≥ 1 und 0 ausgelieferten Befunden (TF7-D4).
        self.pr_datei("alpha", "2026-12-01-pr1.md", [("PR1", "Review R1 Korrektheit", 0, 0)])
        z = self.block(self.ausgabe())
        self.assertEqual(z[4], "| 1 | 0 | 0 | – |")
        self.assertEqual(z[-1], "Selbstbewertung: läuft (1 von 20 PRs).")

    def test_schwelle_20_prs(self):
        # Fängt: eine um eins verschobene Schwelle (19 oder 21), „>“ statt „>=“, Zählung der Zeilen statt der PRs
        # (zwei Zeilen je PR) (TF7-D4).
        def pr(i):
            self.pr_datei("alpha", f"2026-12-01-pr{i}.md", [(f"PR{100 + i}", "Review R1 Korrektheit", 1, 0),
                                                             (f"PR{100 + i}", "Review R1 Verträge", 1, 0)])
        for i in range(19):
            pr(i)
        self.assertEqual(self.status(self.ausgabe()), "Selbstbewertung: läuft (19 von 20 PRs).")
        pr(19)
        self.assertEqual(self.status(self.ausgabe()),
                         "**Selbstbewertung: Abbruchkriterium erreicht (20 PRs), Entscheidung des Users fällig.**")
        pr(20)
        self.assertEqual(self.status(self.ausgabe()),
                         "**Selbstbewertung: Abbruchkriterium erreicht (21 PRs), Entscheidung des Users fällig.**")

    def test_repo_unter_zwei_ablagenamen_ist_ein_repo(self):
        # Fängt: dasselbe GitHub-Repo unter zwei Ordnernamen der Ablage (generalskills/ und nikskills/) zählt einen PR
        # doppelt, wenn das Repo am Ordnernamen statt an der Kopfzeile „- Repo:“ erkannt wird (Review R1-3).
        zeilen = [("PR11", "Review R1 Korrektheit", 3, 1)]
        self.pr_datei("generalskills", "2026-11-10-pr11-review.md", zeilen, repo_kopf="schauersbergern/generalskills")
        self.pr_datei("nikskills", "2026-11-10-pr11-review.md", zeilen,
                      repo_kopf="schauersbergern/generalskills (nikskills)")
        out = self.ausgabe()
        self.assertEqual(self.block(out)[4], "| 1 | 3 | 1 | 33,3 % |")  # n=1, Dublette nicht doppelt summiert

    def test_repo_schreibweisen_der_kopfzeile(self):
        # Fängt: eine Schreibweise der Kopfzeile, die als eigenes Repo zählt (nur Name, mit Owner, Backticks, Alias in
        # Klammern, Name hinter dem Alias, Groß-/Kleinschreibung) oder fehlende Kopfzeile ohne Rückfall auf den
        # Ordnernamen. Die Dateien haben verschiedene Namen, ihre Zeilen addieren sich (Review R1-3).
        for i, kopf in enumerate(["generalskills", "schauersbergern/generalskills", "`schauersbergern/Generalskills`",
                                  "generalskills (nikskills)", "nikskills (schauersbergern/generalskills)",
                                  "generalskills, PR #33, Basis skills/abnahme",  # Slash hinter dem ersten Token (R2-1)
                                  "generalskills (lokal ~/Projects/skillz/nikskills)",
                                  "schauersbergern/generalskills · Lauf x, Branch skills/retro", "generalskills,"]):
            self.pr_datei(f"ordner{i}", f"2026-11-1{i}-pr7.md", [("PR7", "Review R1 Korrektheit", 1, 0)], repo_kopf=kopf)
        self.assertEqual(self.block(self.ausgabe())[4], "| 1 | 9 | 0 | 0,0 % |")
        self.pr_datei("ohne-a", "2026-11-20-pr7.md", [("PR7", "Review R1 Korrektheit", 1, 0)], repo_kopf="")
        self.pr_datei("ohne-b", "2026-11-21-pr7.md", [("PR7", "Review R1 Korrektheit", 1, 0)], repo_kopf="")
        self.assertEqual(self.block(self.ausgabe())[4], "| 3 | 11 | 0 | 0,0 % |")  # ohne Kopfzeile: Ordnername

class RepoSuche(Basis):
    def git(self, *args, cwd):
        r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_worktree_kopien_und_ablage_zaehlen_einmal(self):
        proj = os.path.join(self.d, "proj")
        repo = os.path.join(proj, "app")
        runs = os.path.join(repo, "docs", "superpowers", "runs")
        os.makedirs(runs)
        datei = os.path.join(runs, "2026-12-02-lauf-agent-stats.md")
        zeile_add(datei, "Impl T1", "sonnet-xhigh")
        zeile_add(datei, "Impl T2", "sonnet-xhigh")
        self.git("init", "-q", cwd=repo)
        self.git("add", "-A", cwd=repo)
        self.git("commit", "-qm", "x", cwd=repo)
        self.git("worktree", "add", "-q", os.path.join(proj, "app-tf2"), cwd=repo)      # Geschwister-Worktree
        self.git("worktree", "add", "-q", os.path.join(repo, ".claude", "worktrees", "w"), cwd=repo)
        kopie = os.path.join(repo, "node_modules", "x")
        os.makedirs(kopie)
        shutil.copy(datei, kopie)
        ablage = os.path.join(self.d, "ablage", "App")                                   # andere Schreibweise
        os.makedirs(ablage)
        shutil.copy(datei, ablage)
        zeile_add(os.path.join(ablage, "2026-12-02-pr5-review.md"), "Review R1 Korrektheit", "opus-xhigh")
        r = lauf("summarize-all", "--root", os.path.join(self.d, "ablage"), "--repos", proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("2 Dateien, 3 Läufe", r.stdout)
        self.assertIn("3 Dubletten", r.stderr)
        repos = [z for z in r.stdout.splitlines() if z.lower().startswith("| app |")]
        self.assertEqual(len(repos), 1, r.stdout)
        r = lauf("summarize-all", "--root", os.path.join(self.d, "leer"), env_extra={"AGENT_STATS_REPOS": proj})
        self.assertIn("1 Dateien, 2 Läufe", r.stdout)

    def repo_mit_datei(self, *rollen, **kw):
        proj = os.path.join(self.d, "proj")
        repo = os.path.join(proj, "app")
        runs = os.path.join(repo, "docs", "runs")
        os.makedirs(runs)
        datei = os.path.join(runs, "2026-12-02-lauf-agent-stats.md")
        for rolle in rollen:
            zeile_add(datei, rolle, "opus-high", "TF2", "2026-12-02 10:00", *kw.get("extra", []))
        self.git("init", "-q", cwd=repo)
        self.git("add", "-A", cwd=repo)
        self.git("commit", "-qm", "x", cwd=repo)
        return proj, repo, datei

    def test_laengere_kopie_im_app_worktree_gewinnt(self):  # R1-3 a
        proj, repo, datei = self.repo_mit_datei("Spec-Review-H R1")
        wt = os.path.join(repo, ".claude", "worktrees", "x")
        self.git("worktree", "add", "-q", wt, cwd=repo)
        kopie = os.path.join(wt, "docs", "runs", os.path.basename(datei))
        for i in (2, 3, 4):
            zeile_add(kopie, f"Spec-Review-H R{i}", "opus-high", "TF2", "2026-12-02 10:00")
        r = lauf("summarize-all", "--root", os.path.join(self.d, "leer"), "--repos", proj)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("1 Dateien, 4 Läufe", r.stdout)

    def test_gleichstand_entscheidet_nach_urteilen_nicht_nach_mtime(self):  # R1-3 b
        proj, repo, datei = self.repo_mit_datei("Spec-Review-H R1", "Spec-Review-H R2")
        self.git("worktree", "add", "-q", os.path.join(proj, "app-tf2"), cwd=repo)  # neuer, ohne Urteile
        os.remove(datei)
        for rolle in ("Spec-Review-H R1", "Spec-Review-H R2"):
            zeile_add(datei, rolle, "opus-high", "TF2", "2026-12-02 10:00", "--bwk", "0/1/0")
        os.utime(datei, (1, 1))  # älteste mtime: darf nicht entscheiden
        r = lauf("summarize-all", "--root", os.path.join(self.d, "leer"), "--repos", proj)
        a = next(z for z in r.stdout.splitlines() if z.startswith("| Opus-Effort Spec-Review | Spec-Review-H"))
        self.assertIn("| 2 (20) |", a)


# ---------- tests-im-diff ----------

# Ersatz für `gh` an der Systemgrenze (AGENT_STATS_GH). Die Daten stehen in der JSON-Datei STUB_DATEN:
#   konten {konto: token}, owner {owner: {"konto": konto|None, "treffer": [...] | "roh": text}},
#   fehler {owner: stderr-Text, „@@kein-utf8“ = Bytes, die kein UTF-8 sind}, haengen "auth"|"suche", log Pfad (jeder Aufruf eine JSON-Zeile).
# Wie gh: `auth token --user K` kennt nur angemeldete Konten; die Suche antwortet je Owner nur, wenn GH_TOKEN
# zum Konto des Owners passt (Owner ohne Konto: GH_TOKEN fehlt); --limit fehlt = 30, ohne --json eine
# Textliste, nur die verlangten Felder, unbekannte Felder und fehlender --owner sind Fehler.
GH_STUB = r"""#!@PY@
import json, os, sys

daten = json.load(open(os.environ["STUB_DATEN"], encoding="utf-8"))
args = sys.argv[1:]
FELDER = {"assignees", "author", "body", "closedAt", "commentsCount", "createdAt", "id", "isDraft", "isLocked",
          "isPullRequest", "labels", "locked", "number", "repository", "state", "title", "updatedAt", "url"}


def opt(name):
    return args[args.index(name) + 1] if name in args else None


def aus(text):
    sys.stdout.buffer.write(text.encode("utf-8"))  # UTF-8 unabhängig von der Locale


def fehler(text, code=1):
    sys.stderr.write(text + "\n")
    sys.exit(code)


if daten.get("log"):
    with open(daten["log"], "a", encoding="utf-8") as f:
        f.write(json.dumps(args, ensure_ascii=False) + "\n")
phase = "auth" if args[:2] == ["auth", "token"] else "suche"
if daten.get("haengen") == phase:
    os.execvp("sleep", ["sleep", "5"])
if phase == "auth":
    konto = opt("--user")
    if konto not in daten["konten"]:
        fehler("no oauth token found for github.com account " + str(konto))
    aus(daten["konten"][konto] + "\n")
    sys.exit(0)
if args[:3] != ["search", "prs", "Tests im Diff"]:
    fehler("unerwartete Argumente: " + " ".join(args), 2)
owner = opt("--owner")
if owner is None:
    fehler("--owner fehlt", 2)
if owner in daten.get("fehler", {}):
    if daten["fehler"][owner] == "@@kein-utf8":
        sys.stderr.buffer.write(b"HTTP 502 \xff\xfe Bad Gateway\n")
        sys.exit(1)
    fehler(daten["fehler"][owner])
eintrag = daten["owner"][owner]
erwartet = daten["konten"][eintrag["konto"]] if eintrag.get("konto") else None
if os.environ.get("GH_TOKEN") != erwartet:
    fehler("HTTP 401: Bad credentials")
if "roh" in eintrag:
    aus(eintrag["roh"])
    sys.exit(0)
if opt("--json") is None:
    aus("Showing %d pull requests\n" % len(eintrag["treffer"]))
    sys.exit(0)
felder = opt("--json").split(",")
if set(felder) - FELDER:
    fehler("Unknown JSON field: " + ", ".join(sorted(set(felder) - FELDER)))
treffer = eintrag["treffer"][:int(opt("--limit") or 30)]
aus(json.dumps([{k: e[k] for k in felder if k in e} if isinstance(e, dict) else e for e in treffer],
               ensure_ascii=False))
"""
TOKEN_A, TOKEN_B = "TOKEN-A-beispiel-0001", "TOKEN-B-beispiel-0002"
KEIN_KONTO = "keins angegeben (gh-Umgebung)"


def pr(repo, nr, state, erstellt, body):
    return {"repository": {"nameWithOwner": repo, "name": repo.split("/")[1]}, "number": nr, "state": state,
            "createdAt": erstellt, "body": body}


def wert(t, c, v):
    return f"Test +{t} · Code +{c} · Verhältnis {v}"


KOPF_TID = "Herkunft: auto-feature\n\n## Tests im Diff\n\n"


class TestsImDiff(Basis):
    """tests-im-diff über die CLI; gh ersetzt der Stub GH_STUB, nirgends ein Netzaufruf."""

    TABELLENKOPF = ["Repo", "Zeitraum", "n", "Median Verhältnis", "gepoolt (Σ Test / Σ Code)", "Code +0"]

    def tid(self, *args, daten=None, env_extra=None):
        """Startet `tests-im-diff`. AGENT_STATS_GH zeigt immer auf den Stub oder, ohne daten, ins Leere; ein
        geerbtes GH_TOKEN oder GITHUB_TOKEN gibt es nicht."""
        env = {"GH_TOKEN": None, "GITHUB_TOKEN": None, "AGENT_STATS_GH": os.path.join(self.d, "gibt-es-nicht")}
        if daten is not None:
            stub, pfad = os.path.join(self.d, "gh"), os.path.join(self.d, "stub-daten.json")
            with open(stub, "w", encoding="utf-8") as f:
                f.write(GH_STUB.replace("@PY@", sys.executable))
            os.chmod(stub, 0o755)
            with open(pfad, "w", encoding="utf-8") as f:
                json.dump(daten, f, ensure_ascii=False)
            env.update(AGENT_STATS_GH=stub, STUB_DATEN=pfad)
        env.update(env_extra or {})
        return lauf("tests-im-diff", *args, env_extra=env)

    def tabelle(self, r):
        """Zeilen der Ergebnistabelle (ohne Kopf und Trennzeile); prüft Exit 0 und den Kopf."""
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        zeilen = [zell(z) for z in r.stdout.splitlines()]
        self.assertEqual(zeilen[0], self.TABELLENKOPF)
        self.assertEqual(set(zeilen[1]), {"---"})
        return zeilen[2:]

    def kein_token(self, r, daten):
        for token in daten.get("konten", {}).values():
            if token:
                self.assertNotIn(token, r.stdout + r.stderr)

    def abbruch(self, r, daten, *muss):
        """Fehlerfall: Exit ≠ 0, keine Tabelle, kein Token, kein Traceback, die Meldung nennt `muss`."""
        self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertNotIn("|", r.stdout)
        self.assertNotIn("Traceback", r.stderr)
        self.kein_token(r, daten)
        for m in muss:
            self.assertIn(m, r.stderr)

    def aufrufe(self, daten):
        if not os.path.exists(daten["log"]):
            return []
        return [json.loads(z) for z in lies(daten["log"]).splitlines()]

    def drei_owner(self):
        konten = {"konto-a": TOKEN_A, "konto-b": TOKEN_B}
        owner = {
            "beispiel-a": {"konto": "konto-a", "treffer": [
                pr("beispiel-a/alpha", 1, "merged", "2026-12-01T23:59:59Z",
                   KOPF_TID + f"`{wert(30, 20, '1.5')}` – nur Python-Tests, kein Schema.\n"),
                pr("beispiel-a/alpha", 2, "open", "2026-12-02T00:00:00Z",
                   "## Herkunft: auto-feature\n\n## Tests im Diff\n\n```\n" + wert(10, 10, "1.0") + "\n```\n")]},
            "beispiel-b": {"konto": "konto-b", "treffer": [
                pr("beispiel-b/beta", 7, "merged", "2026-12-03T10:00:00Z", KOPF_TID + wert(40, 10, "4.0") + "\n")]},
            "beispiel-c": {"konto": None, "treffer": [
                pr("beispiel-c/gamma", 3, "merged", "2026-11-20T08:00:00Z",
                   "\n" + KOPF_TID + wert(5, 10, "0.5") + "\n")]}}
        return {"konten": konten, "owner": owner}

    OWNER3 = ("--owner", "beispiel-a:konto-a", "--owner", "beispiel-b:konto-b", "--owner", "beispiel-c")

    def test_tests_im_diff_format_owner_stichtag(self):
        daten = self.drei_owner()
        # Zeitzone fern von UTC: das Datum des Stichtags kommt aus createdAt in UTC, nie aus der Ortszeit.
        env = {"TZ": "Pacific/Kiritimati"}
        r = self.tid(*self.OWNER3, daten=daten, env_extra=env)
        self.assertEqual(self.tabelle(r), [
            ["beispiel-a/alpha", "alle", "2", "1,25", "1,33", "0"],
            ["beispiel-b/beta", "alle", "1", "4,00", "4,00", "0"],
            ["beispiel-c/gamma", "alle", "1", "0,50", "0,50", "0"],
            ["gesamt", "alle", "4", "1,25", "1,70", "0"]])
        self.kein_token(r, daten)
        for zeile in ("Owner beispiel-a, Konto: konto-a: 2 Treffer.", "Owner beispiel-b, Konto: konto-b: 1 Treffer.",
                      f"Owner beispiel-c, Konto: {KEIN_KONTO}: 1 Treffer.",
                      "Nicht gezählt: 0 geschlossen, 0 ohne Herkunft auto-feature, 0 ohne Wertzeile, 0 Dubletten."):
            self.assertIn(zeile, r.stderr.splitlines())
        r = self.tid(*self.OWNER3, "--stichtag", "2026-12-02", daten=daten, env_extra=env)
        vor, ab = "vor 2026-12-02", "ab 2026-12-02"
        self.assertEqual(self.tabelle(r), [
            ["beispiel-a/alpha", vor, "1", "1,50", "1,50", "0"], ["beispiel-a/alpha", ab, "1", "1,00", "1,00", "0"],
            ["beispiel-b/beta", vor, "0", "–", "–", "0"], ["beispiel-b/beta", ab, "1", "4,00", "4,00", "0"],
            ["beispiel-c/gamma", vor, "1", "0,50", "0,50", "0"], ["beispiel-c/gamma", ab, "0", "–", "–", "0"],
            ["gesamt", vor, "2", "1,00", "1,17", "0"], ["gesamt", ab, "2", "2,50", "2,50", "0"]])
        self.kein_token(r, daten)

    def test_tests_im_diff_zaehlt_nicht(self):
        konten = {"konto-x": TOKEN_A, "konto-y": TOKEN_B}
        zaehlt = pr("beispiel-x/delta", 5, "merged", "2026-12-01T10:00:00Z", KOPF_TID + wert(10, 5, "2.0") + "\n")
        owner = {
            "beispiel-x": {"konto": "konto-x", "treffer": [
                zaehlt,
                pr("beispiel-x/delta", 6, "merged", "2026-12-01T10:00:00Z",   # Herkunft erst in Zeile 2
                   "\nNotiz\nHerkunft: auto-feature\n\n## Tests im Diff\n\n" + wert(10, 10, "1.0") + "\n"),
                pr("beispiel-x/delta", 7, "merged", "2026-12-01T10:00:00Z",   # keine Wertzeile
                   KOPF_TID + "Nur Prosa, kein Verhältnis.\n"),
                pr("beispiel-x/delta", 8, "merged", "2026-12-01T10:00:00Z",   # Code +0: kein Verhältnis
                   KOPF_TID + f"`{wert(5, 0, '–')}`\n"),
                pr("beispiel-x/delta", 9, "closed", "2026-12-01T10:00:00Z",   # geschlossen, sonst gültig
                   KOPF_TID + wert(20, 10, "2.0") + "\n")]},
            "beispiel-y": {"konto": "konto-y", "treffer": [zaehlt]}}      # derselbe PR über das zweite Konto
        daten = {"konten": konten, "owner": owner}
        r = self.tid("--owner", "beispiel-x:konto-x", "--owner", "beispiel-y:konto-y", daten=daten)
        self.assertEqual(self.tabelle(r), [["beispiel-x/delta", "alle", "1", "2,00", "2,00", "1"],
                                           ["gesamt", "alle", "1", "2,00", "2,00", "1"]])
        self.assertIn("Nicht gezählt: 1 geschlossen, 1 ohne Herkunft auto-feature, 1 ohne Wertzeile, 1 Dubletten.",
                      r.stderr.splitlines())
        self.kein_token(r, daten)
        # Zählt gar nichts, steht trotzdem die Gesamtzeile (n 0, ohne Median), sonst bräche median([]) ab.
        leer = {"konten": {}, "owner": {"beispiel-z": {"konto": None, "treffer": []}}}
        r = self.tid("--owner", "beispiel-z", daten=leer)
        self.assertEqual(self.tabelle(r), [["gesamt", "alle", "0", "–", "–", "0"]])
        self.assertIn("n = 0", r.stderr)

    def test_tests_im_diff_gh_fehler(self):
        konten = {"konto-a": TOKEN_A, "konto-b": TOKEN_B}
        gut = {"konto": "konto-a", "treffer": [pr("beispiel-a/alpha", 1, "merged", "2026-12-01T10:00:00Z",
                                                  KOPF_TID + wert(3, 2, "1.5") + "\n")]}
        zwei = ("--owner", "beispiel-a:konto-a", "--owner", "beispiel-b:konto-b")
        log = os.path.join(self.d, "gh.log")
        # Die Suche des zweiten Owners scheitert, nachdem der erste samt Token gelesen ist: der Grund steht erst
        # in Zeile 2 von gh-stderr, der Rest ist lang, und gh gibt in Zeile 1 selbst das Token aus (nie in einer Meldung).
        lang = f"gh: Suche mit {TOKEN_B} fehlgeschlagen\nHTTP 422: Validation Failed\n" + "x" * 500
        daten = {"konten": konten, "fehler": {"beispiel-b": lang},
                 "owner": {"beispiel-a": gut, "beispiel-b": {"konto": "konto-b", "treffer": []}}}
        r = self.tid(*zwei, daten=daten)
        self.abbruch(r, daten, "beispiel-b", "konto-b", "Validation Failed")
        self.assertNotIn("x" * 300, r.stderr)
        # stderr von gh ist kein gültiges UTF-8: die Meldung kommt trotzdem, kein UnicodeDecodeError
        daten["fehler"]["beispiel-b"] = "@@kein-utf8"
        self.abbruch(self.tid(*zwei, daten=daten), daten, "beispiel-b", "konto-b", "502")
        # Konto des zweiten Owners nicht angemeldet
        daten = {"konten": {"konto-a": TOKEN_A}, "owner": {"beispiel-a": gut}}
        self.abbruch(self.tid(*zwei, daten=daten), daten, "beispiel-b", "konto-b", "no oauth token found")
        # Token leer: gh liefe mit GH_TOKEN="" im aktiven Konto weiter, also keine Suche
        daten = {"konten": {"konto-a": ""}, "owner": {"beispiel-a": gut}}
        self.abbruch(self.tid("--owner", "beispiel-a:konto-a", daten=daten), daten, "beispiel-a", "konto-a")
        # gh fehlt: AGENT_STATS_GH zeigt ins Leere
        self.abbruch(self.tid("--owner", "beispiel-a:konto-a"), {}, "Owner beispiel-a, Konto: konto-a")
        # Limit: genau 1000 Treffer sind womöglich abgeschnitten, 999 sind ein vollständiges Ergebnis
        for anzahl in (999, 1000):
            with self.subTest(treffer=anzahl):
                viele = [pr("beispiel-a/alpha", n, "merged", "2026-12-01T10:00:00Z", KOPF_TID + wert(3, 2, "1.5"))
                         for n in range(1, anzahl + 1)]
                daten = {"konten": konten, "owner": {"beispiel-a": {"konto": "konto-a", "treffer": viele}}}
                r = self.tid("--owner", "beispiel-a:konto-a", daten=daten)
                if anzahl == 999:
                    self.assertEqual(self.tabelle(r), [["beispiel-a/alpha", "alle", "999", "1,50", "1,50", "0"],
                                                       ["gesamt", "alle", "999", "1,50", "1,50", "0"]])
                else:
                    self.abbruch(r, daten, "beispiel-a", "konto-a", "1000")
        # Ungültiger Stichtag, leerer oder fehlender Owner: Abbruch, bevor gh aufgerufen wird
        daten = {"konten": konten, "owner": {"beispiel-a": gut}, "log": log}
        for args, muss in ((("--owner", "beispiel-a:konto-a", "--stichtag", "2026-12-2"), "Stichtag"),
                           (("--owner", "beispiel-a:konto-a", "--stichtag", "2026-13-45"), "Stichtag"),
                           (("--owner", ":konto-a"), "Owner"), ((), "--owner")):
            with self.subTest(args=args):
                if os.path.exists(log):
                    os.remove(log)
                self.abbruch(self.tid(*args, daten=daten), daten, muss)
                self.assertEqual(self.aufrufe(daten), [])

    def test_tests_im_diff_timeout(self):
        konten = {"konto-a": TOKEN_A}
        gut = {"konto": "konto-a", "treffer": [pr("beispiel-a/alpha", 1, "merged", "2026-12-01T10:00:00Z",
                                                  KOPF_TID + wert(3, 2, "1.5") + "\n")]}
        # gh hängt in der Suche: nach dem Timeout Abbruch mit Owner und Konto
        daten = {"konten": konten, "owner": {"beispiel-a": gut}, "haengen": "suche"}
        t0 = time.monotonic()
        r = self.tid("--owner", "beispiel-a:konto-a", daten=daten, env_extra={"AGENT_STATS_GH_TIMEOUT": "1"})
        self.assertLess(time.monotonic() - t0, 4)
        self.abbruch(r, daten, "beispiel-a", "konto-a", "AGENT_STATS_GH_TIMEOUT")
        # gh hängt schon bei `auth token` (etwa ein Keychain-Dialog): derselbe Timeout, derselbe Abbruch
        daten = {"konten": konten, "owner": {"beispiel-a": gut}, "haengen": "auth"}
        t0 = time.monotonic()
        r = self.tid("--owner", "beispiel-a:konto-a", daten=daten, env_extra={"AGENT_STATS_GH_TIMEOUT": "1"})
        self.assertLess(time.monotonic() - t0, 4)
        self.abbruch(r, daten, "beispiel-a", "konto-a", "AGENT_STATS_GH_TIMEOUT")
        # Ungültiger Wert: Standard 120 s mit Hinweis, der Lauf geht weiter
        daten = {"konten": konten, "owner": {"beispiel-a": gut}}
        for roh in ("nan", "0", "abc", "99999999"):  # 99999999: über der Grenze bräche select() mit OverflowError ab
            with self.subTest(timeout=roh):
                r = self.tid("--owner", "beispiel-a:konto-a", daten=daten, env_extra={"AGENT_STATS_GH_TIMEOUT": roh})
                self.assertEqual(self.tabelle(r)[-1], ["gesamt", "alle", "1", "1,50", "1,50", "0"])
                hinweis = next(z for z in r.stderr.splitlines() if "AGENT_STATS_GH_TIMEOUT" in z)
                self.assertIn(roh, hinweis)
                self.assertIn("120", hinweis)

    def test_tests_im_diff_formatfehler(self):
        konten = {"konto-a": TOKEN_A}
        gut = pr("beispiel-a/alpha", 1, "merged", "2026-12-01T10:00:00Z", KOPF_TID + wert(3, 2, "1.5") + "\n")
        ABWESEND = object()

        def mit(**aenderung):
            eintrag = {**gut, "number": 2, **aenderung}
            return {"treffer": [gut, {k: v for k, v in eintrag.items() if v is not ABWESEND}]}

        # Je Fall der Grund, der in der Meldung stehen muss: sonst scheiterte der Lauf aus einem anderen Grund.
        faelle = {
            "repository ohne nameWithOwner": (mit(repository={"name": "alpha"}), "nameWithOwner"),
            "repository fehlt": (mit(repository=ABWESEND), "nameWithOwner"),
            "number als String": (mit(number="5"), "number"),
            "state unbekannt": (mit(state="draft"), "state"),
            "createdAt fehlt": (mit(createdAt=ABWESEND), "createdAt"),
            "createdAt kein Datum": (mit(createdAt="gestern"), "createdAt"),
            "body kein Text": (mit(body=5), "body"),
            "Eintrag kein Objekt": ({"treffer": [gut, 5]}, "Treffer 2"),
            "kein JSON": ({"roh": "Showing 1 of 1 pull requests"}, "kein JSON"),
            "Objekt statt Array": ({"roh": '{"total_count": 1, "items": []}'}, "Array"),
        }
        for name, (eintrag, grund) in faelle.items():
            with self.subTest(fall=name):
                daten = {"konten": konten, "owner": {"beispiel-a": dict(eintrag, konto="konto-a")}}
                self.abbruch(self.tid("--owner", "beispiel-a:konto-a", daten=daten), daten,
                             "beispiel-a", "konto-a", grund)
        # Gegenprobe: body null gilt als leer (ohne Herkunft) und bricht nicht ab
        daten = {"konten": konten, "owner": {"beispiel-a": dict(mit(body=None), konto="konto-a")}}
        r = self.tid("--owner", "beispiel-a:konto-a", daten=daten)
        self.assertEqual(self.tabelle(r)[-1][:3], ["gesamt", "alle", "1"])


def rollen_aus_skript():
    """`ROLLEN` aus agent-stats.py, per `ast` gelesen wie der Hook `NS-ROLLE` (nicht per Import)."""
    with open(SKRIPT, encoding="utf-8") as f:
        baum = ast.parse(f.read())
    for knoten in baum.body:
        if isinstance(knoten, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "ROLLEN"
                                                  for t in knoten.targets):
            return ast.literal_eval(knoten.value)
    raise AssertionError("ROLLEN steht nicht als Literal in agent-stats.py")


TYP_ZEILE = re.compile(r'typ=(\S+) model=(\S+) rolle="([^"]*)" beschreibung="([^"]*)"'
                       r'(?: weg=(\S+) danach=(\S+))?(?: hinweis="([^"]*)")?')

# Erwartungen aus der heutigen Prosa abgeschrieben (SKILL.md, Reviews (B und D) und Effort-Regel mit Fix-Runden,
# Stand nach dem Ende der Messphasen am 2026-12-09), nicht aus dem Code von `typ`:
# (Fall, Rolle, Argumente, Typ, Rolle im Namen, weg, danach, Hinweis)
OHNE = None
TYP_FAELLE = [
    # Spec- und Plan-Review: immer opus-high mit der gewohnten Rolle, unabhängig von der TF-Nummer
    ("Spec gerade", "spec-review", "--tf TF2 --runde 1", "opus-high", "Spec-Review R1", OHNE, OHNE, OHNE),
    ("Plan gerade, Buchstabe", "plan-review", "--tf TF2a --runde 2", "opus-high", "Plan-Review R2", OHNE, OHNE, OHNE),
    ("Spec ungerade", "spec-review", "--tf TF1 --runde 2", "opus-high", "Spec-Review R2", OHNE, OHNE, OHNE),
    ("Plan ungerade", "plan-review", "--tf TF3 --runde 1", "opus-high", "Plan-Review R1", OHNE, OHNE, OHNE),
    # Implementierung: sonnet-high mit Rolle Impl, mechanisch oder nicht, jede Tasknummer
    ("mechanisch ungerade", "impl", "--tf TF3 --task T5 --mechanisch", "sonnet-high", "Impl T5", OHNE, OHNE, OHNE),
    ("mechanisch gerade", "impl", "--tf TF3 --task T2 --mechanisch", "sonnet-high", "Impl T2", OHNE, OHNE, OHNE),
    ("DB", "impl", "--tf TF3 --task T2 --bereiche db", "sonnet-high", "Impl T2", OHNE, OHNE, OHNE),
    ("Job ungerade", "impl", "--tf TF3 --task T3 --bereiche job", "sonnet-high", "Impl T3", OHNE, OHNE, OHNE),
    ("Raw SQL", "impl", "--tf TF3 --task T6 --bereiche rawsql", "sonnet-high", "Impl T6", OHNE, OHNE, OHNE),
    ("Zweifel ungerade", "impl", "--tf TF3 --task T1", "sonnet-high", "Impl T1", OHNE, OHNE, OHNE),
    ("Task-ID mit Buchstabe unverändert", "impl", "--tf TF3 --task T2a", "sonnet-high", "Impl T2a", OHNE, OHNE, OHNE),
    ("Task-ID mit Leerzeichen", "impl", "--tf TF3 --task Task 9a", "sonnet-high", "Impl Task 9a", OHNE, OHNE, OHNE),
    # Sperren, Migrationen, Zustandsautomaten: sonnet-xhigh, auch zusammen mit anderen Bereichen
    ("Sperre", "impl", "--tf TF3 --task T2 --bereiche sperre", "sonnet-xhigh", "Impl T2", OHNE, OHNE, OHNE),
    ("Migration mit DB", "impl", "--tf TF3 --task T3 --bereiche db,migration", "sonnet-xhigh", "Impl T3",
     OHNE, OHNE, OHNE),
    ("Zustandsautomat", "impl", "--tf TF3 --task T4 --bereiche zustandsautomat", "sonnet-xhigh", "Impl T4",
     OHNE, OHNE, OHNE),
    ("zusammengelegt mit Sperre", "impl", "--tf TF3 --task T1+T2 --bereiche job,sperre", "sonnet-xhigh",
     "Impl T1+T2", OHNE, OHNE, OHNE),
    # Task-Review: xhigh nur bei Sperren oder Migrationen (nicht bei Zustandsautomaten)
    ("Task-Review Sperre", "task-review", "--tf TF3 --task T2 --bereiche sperre", "sonnet-xhigh", "Task-Review T2",
     OHNE, OHNE, OHNE),
    ("Task-Review Migration", "task-review", "--tf TF3 --task T3 --bereiche db,migration", "sonnet-xhigh",
     "Task-Review T3", OHNE, OHNE, OHNE),
    ("Task-Review übrige Bereiche", "task-review", "--tf TF3 --task T2 --bereiche db,job,zustandsautomat,rawsql",
     "sonnet-high", "Task-Review T2", OHNE, OHNE, OHNE),
    ("Task-Review ohne Bereich", "task-review", "--tf TF3 --task T2a", "sonnet-high", "Task-Review T2a",
     OHNE, OHNE, OHNE),
    # Re-Review: immer sonnet-high
    ("Re-Review R1", "re-review", "--tf TF3 --task T2 --korrektur 1", "sonnet-high", "Re-Review T2 R1", OHNE, OHNE, OHNE),
    ("Re-Review R2", "re-review", "--tf TF3 --task T3a --korrektur 2", "sonnet-high", "Re-Review T3a R2",
     OHNE, OHNE, OHNE),
    # Fix: bis 250k Fortsetzung in der Zeile des Implementierers, darüber frischer Fixer mit dessen Typ
    ("Fix sonnet-high 250000", "fix", "--tf TF3 --task T2a --kontext 250000 --impl-typ sonnet-high", "sonnet-high",
     "Impl T2a", "fortsetzung", "re-review", OHNE),
    ("Fix sonnet-high 250001", "fix", "--tf TF3 --task T2a --kontext 250001 --impl-typ sonnet-high", "sonnet-high",
     "Fix T2a", "frisch", "re-review", OHNE),
    ("Fix sonnet-xhigh 250000", "fix", "--tf TF3 --task T3 --kontext 250000 --impl-typ sonnet-xhigh", "sonnet-xhigh",
     "Impl T3", "fortsetzung", "re-review", OHNE),
    ("Fix sonnet-xhigh 250001", "fix", "--tf TF3 --task T3 --kontext 250001 --impl-typ sonnet-xhigh", "sonnet-xhigh",
     "Fix T3", "frisch", "re-review", OHNE),
    # DB, Jobs, Raw SQL im Fix eines sonnet-high-Tasks: keine Ausnahme (so lief Impl-M in der Messphase)
    ("Fix sonnet-high mit DB, Job, Raw SQL", "fix",
     "--tf TF3 --task T2 --kontext 100000 --impl-typ sonnet-high --bereiche db,job,rawsql", "sonnet-high", "Impl T2",
     "fortsetzung", "re-review", OHNE),
    # Ausnahme: Sperre, Migration oder Zustandsautomat im Fix eines sonnet-high-Tasks, auch bei großem Kontext
    ("Fix sonnet-high mit Sperre", "fix", "--tf TF3 --task T2 --kontext 100000 --impl-typ sonnet-high --bereiche sperre",
     "sonnet-xhigh", "Fix T2", "frisch", "task-review", OHNE),
    ("Fix sonnet-high mit Migration, großer Kontext", "fix",
     "--tf TF3 --task T2 --kontext 300000 --impl-typ sonnet-high --bereiche db,migration", "sonnet-xhigh", "Fix T2",
     "frisch", "task-review", OHNE),
    ("Fix sonnet-high mit Zustandsautomat", "fix",
     "--tf TF3 --task T2 --kontext 100000 --impl-typ sonnet-high --bereiche zustandsautomat", "sonnet-xhigh", "Fix T2",
     "frisch", "task-review", OHNE),
    # ein sonnet-xhigh-Implementierer bleibt auch mit xhigh-Bereich im Fix
    ("Fix sonnet-xhigh mit Sperre, kein Ausnahmefall", "fix",
     "--tf TF3 --task T3 --kontext 100000 --impl-typ sonnet-xhigh --bereiche sperre", "sonnet-xhigh", "Impl T3",
     "fortsetzung", "re-review", OHNE),
    # Härtung, Fix der Härtung, Design-Pass: immer sonnet-xhigh
    ("Härtung", "haertung", "--tf TF3", "sonnet-xhigh", "Härtung", OHNE, OHNE, OHNE),
    ("Fix Härtung", "fix-haertung", "--tf TF3", "sonnet-xhigh", "Fix Härtung", OHNE, OHNE, OHNE),
    ("Design-Pass", "design-pass", "--tf TF3", "sonnet-xhigh", "Design-Pass", OHNE, OHNE, OHNE),
    # Abnahme (TF6): sonnet-high, ohne Runde und in Runde 1 ohne R1, erst die erneute Abnahme trägt R2; Fix Abnahme xhigh
    ("Abnahme ohne Runde", "abnahme", "--tf TF6", "sonnet-high", "Abnahme", OHNE, OHNE, OHNE),
    ("Abnahme Runde 1 ohne R1", "abnahme", "--tf TF6 --runde 1", "sonnet-high", "Abnahme", OHNE, OHNE, OHNE),
    ("Abnahme Runde 2", "abnahme", "--tf TF6 --runde 2", "sonnet-high", "Abnahme R2", OHNE, OHNE, OHNE),
    ("Fix Abnahme", "fix-abnahme", "--tf TF6", "sonnet-xhigh", "Fix Abnahme", OHNE, OHNE, OHNE),
]


class Typ(Basis):
    """`agent-stats.py typ` als Kindprozess, ohne Mock (TF3-D4)."""

    def lauf_typ(self, rolle, argumente):
        # Aufteilung an Leerzeichen, nur der Wert von --task darf eines enthalten („Task 9a“)
        teile = re.split(r" (?=--)", argumente)
        args = []
        for teil in teile:
            name, _, wert = teil.partition(" ")
            args.extend([name, wert] if wert else [name])
        return lauf("typ", rolle, *args)

    @staticmethod
    def meldung(r):
        """Die Fehlerzeile: die „usage“-Zeilen von argparse nennen jede Option, beweisen also nichts."""
        return r.stderr.strip().splitlines()[-1]

    def test_typ_gleich_prosa_tabelle(self):
        rollen = rollen_aus_skript()
        for fall, rolle, argumente, typ, name, weg, danach, hinweis in TYP_FAELLE:
            with self.subTest(fall=fall):
                r = self.lauf_typ(rolle, argumente)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(r.stderr, "")
                self.assertEqual(len(r.stdout.splitlines()), 1, r.stdout)
                m = TYP_ZEILE.fullmatch(r.stdout.rstrip("\n"))
                self.assertIsNotNone(m, r.stdout)
                tf = re.search(r"--tf (\S+)", argumente).group(1)
                modell = "opus" if typ.startswith("opus-") else "sonnet"
                self.assertEqual(m.groups(), (typ, modell, name, f"{tf} {name}", weg, danach, hinweis))
                # NS-ROLLE sperrte den Agent-Aufruf, wenn das erste Wort der Rolle nicht in ROLLEN steht
                self.assertIn(name.split()[0], rollen)

    def test_typ_widerspruch_exit_2(self):
        faelle = {
            "mechanisch mit Bereich": ("impl", "--tf TF3 --task T1 --mechanisch --bereiche db",
                                       ("--mechanisch", "--bereiche")),
        }
        for fall, (rolle, argumente, worte) in faelle.items():
            with self.subTest(fall=fall):
                r = self.lauf_typ(rolle, argumente)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertEqual(r.stdout, "")
                for wort in worte:  # die Meldung nennt beide Seiten
                    self.assertIn(wort, self.meldung(r))

    def test_typ_pflichtargumente_und_ungueltige_werte_exit_2(self):
        # Fall: (Rolle, Argumente, Wort in der Meldung) mit dem Fehler, den ein stiller Durchlass im Betrieb auslöste
        faelle = {
            # Name `Impl T<n>` ohne TF: NS-ROLLE sperrt den Agent-Aufruf (Präfix fehlt)
            "tf fehlt": ("impl", "--task T2", "--tf"),
            "task fehlt": ("task-review", "--tf TF3", "--task"),
            # Name `Spec-Review R` ohne Runde: `bewerte` findet die Zeile nicht
            "runde fehlt": ("spec-review", "--tf TF3", "--runde"),
            "korrektur fehlt": ("re-review", "--tf TF3 --task T2", "--korrektur"),
            # ohne Typ des Implementierers fehlt die Grundlage für Fortsetzung und Ausnahme
            "impl-typ fehlt": ("fix", "--tf TF3 --task T2 --kontext 1000", "--impl-typ"),
            # Optionen aus der Messphase gibt es nicht mehr: ein alter Aufruf endet laut statt still anders
            "alte Option --impl": ("fix", "--tf TF3 --task T2 --kontext 1000 --impl Impl-M", "--impl"),
            "alte Option --neue-logik": ("fix", "--tf TF3 --task T2 --kontext 1000 --impl-typ sonnet-high --neue-logik",
                                         "--neue-logik"),
            # ein Tippfehler im Bereich ließe den xhigh-Zwang still fallen (Impl ohne xhigh)
            "Bereich unbekannt": ("impl", "--tf TF3 --task T2 --bereiche datenbank", "datenbank"),
            # Anführungszeichen zerbrächen die Zeile rolle="…"
            "task mit Anführungszeichen": ("impl", '--tf TF3 --task T2"x', "--task"),
            # eine dritte Abnahme gibt es nicht (Spec TF6 § 4.8: höchstens eine erneute); mit --tf, damit nicht
            # dessen Fehlen den Exit 2 auslöst
            "Abnahme Runde 3": ("abnahme", "--tf TF6 --runde 3", "--runde"),
        }
        for fall, (rolle, argumente, wort) in faelle.items():
            with self.subTest(fall=fall):
                r = self.lauf_typ(rolle, argumente)
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertEqual(r.stdout, "")
                self.assertIn(wort, self.meldung(r))


if __name__ == "__main__":
    unittest.main()
