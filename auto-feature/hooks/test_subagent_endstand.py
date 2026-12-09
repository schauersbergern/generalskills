"""Tests am Hook-Prozess für NS-ENDSTAND (`subagent.py edit|handback|stop`), echte Fixture-Repos, keine Mocks.

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'

Der Zustand liegt unter `$HOME/.claude/state/generalskills`. Jeder Test hat ein eigenes `HOME` (`mkdtemp`, danach
gelöscht); die Aufrufe eines Tests teilen es, denn `edit`, `handback` und `stop` hängen über den Zustand zusammen.
Ein „echtes“ Repo ist nur, was in `NS_HOOK_ECHT` steht; das Wegwerf-Repo daneben liegt unter derselben Temp-Wurzel.

Exit 2 gibt auch ein fehlendes Skript; darum prüft jeder Sperr-Test den Text auf stderr.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import tempfile
import time
import unittest

from hooktest_hilfe import GIT, echtes_repo, git_roh, starte, wegwerf_repo

NS_ENDSTAND = "NS-ENDSTAND: uncommittete eigene Änderungen an"
BERICHT_ERNEUT = "Gib danach deinen vollständigen Bericht erneut als letzte Antwort aus."
TAG = 86400


def schreibe(pfad, text):
    os.makedirs(os.path.dirname(pfad), exist_ok=True)
    with open(pfad, "w", encoding="utf-8") as datei:
        datei.write(text)


def lies(pfad):
    with open(pfad, encoding="utf-8") as datei:
        return datei.read()


def lies_roh(pfad):
    with open(pfad, "rb") as datei:
        return datei.read()


def real(pfad):
    return os.path.realpath(pfad)


class EndstandBasis(unittest.TestCase):
    """Fixture: echtes Repo (`NS_HOOK_ECHT`) und Wegwerf-Repo unter `mkdtemp()`, eigenes `HOME`."""

    SESSION = "sess1"

    def setUp(self):
        self.basis = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.basis, True)
        self.home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.home, True)
        self.echt = echtes_repo(self.basis)
        self.wegwerf = wegwerf_repo(self.basis)
        self.a = os.path.join(self.echt, "a.txt")

    def zustand(self, *teile):
        return os.path.join(self.home, ".claude", "state", "generalskills", *teile)

    def hook(self, modus, eingabe=None, agent="agent1", env=None, roh=None):
        daten = {"session_id": self.SESSION, "agent_id": agent, "cwd": self.echt}
        daten.update(eingabe or {})
        umgebung = {"HOME": self.home, "NS_HOOK_ECHT": self.echt}
        umgebung.update(env or {})
        return starte(modus, daten if roh is None else roh, env=umgebung)

    def edit(self, pfad, agent="agent1", schluessel="file_path", **kw):
        code, out, err = self.hook("edit", {"tool_name": "Edit", "tool_input": {schluessel: pfad}}, agent, **kw)
        self.assertEqual((code, out, err), (0, "", ""), "der Modus edit sperrt nie und meldet nichts")

    def uebergabe(self, agent="agent1", **kw):
        return self.hook("handback", {"tool_name": "SubagentHandback", "tool_input": {}}, agent, **kw)

    def stop(self, agent="agent1", eingabe=None, **kw):
        return self.hook("stop", eingabe or {}, agent, **kw)

    def frei(self, ergebnis):
        self.assertEqual(ergebnis, (0, "", ""))

    def gesperrt(self, ergebnis, *enthalten):
        code, _out, err = ergebnis
        self.assertEqual(code, 2, err)
        self.assertIn(NS_ENDSTAND, err)
        self.assertNotIn("NS-HOOK", err)
        for text in enthalten:
            self.assertIn(text, err)
        return err

    def kaputtes_repo(self, datei="config"):
        """Ein Repo, in dem git scheitert, ohne „not a git repository“ zu melden: ein Gruppenfehler. `config`: schon
        `rev-parse` scheitert; `index`: nur `git status`."""
        kaputt = os.path.join(self.basis, "kaputt-" + datei)
        os.makedirs(kaputt)
        git_roh(kaputt, "init", "-q")
        schreibe(os.path.join(kaputt, ".git", datei), "das ist keine gültige Datei\n")
        return kaputt

    def commit(self):
        git_roh(self.echt, "add", "-A")
        git_roh(self.echt, "commit", "-q", "-m", "arbeit")

    def meldung(self, ergebnis):
        """Exit 0 mit `systemMessage` `NS-HOOK` auf stdout und leerem stderr; liefert den Text."""
        code, out, err = ergebnis
        self.assertEqual((code, err), (0, ""))
        text = json.loads(out)["systemMessage"]
        self.assertTrue(text.startswith("NS-HOOK: "), text)
        self.assertNotIn("Bericht", text)            # die `systemMessage` sieht nur der User, nicht der Subagent
        return text


class UebergabeAbgelehnt(EndstandBasis):
    """Prüfung verfehlt geänderte oder neue Dateien: Der Subagent gäbe ihren Bericht mit uncommitteter Arbeit ab."""

    def test_uebergabe_mit_eigener_aenderung_abgelehnt(self):
        self.edit(self.a)
        schreibe(self.a, "geändert\n")
        err = self.gesperrt(self.uebergabe(), real(self.a), "committen", "von Hand zurücknehmen")
        self.assertNotIn(BERICHT_ERNEUT, err)             # der Zusatz gilt nur im Modus stop
        self.commit()
        self.frei(self.uebergabe())

    def test_neue_datei_nennt_bin_rm_mit_absolutem_pfad(self):
        neu = os.path.join(self.echt, "unter", "neu.txt")
        self.edit(neu)                                      # Write legt die Datei erst danach an
        schreibe(neu, "neu\n")
        self.gesperrt(self.uebergabe(), f"`/bin/rm {real(neu)}`")
        os.remove(neu)
        self.frei(self.uebergabe())

    def test_notebook_path_wird_vorgemerkt(self):
        # NotebookEdit trägt den Pfad unter `notebook_path`, nicht `file_path`.
        nb = os.path.join(self.echt, "n.ipynb")
        schreibe(nb, "{}\n")
        self.commit()
        self.edit(nb, schluessel="notebook_path")
        schreibe(nb, '{"cells": []}\n')
        self.gesperrt(self.uebergabe(), real(nb))

    def test_umbenennung_nennt_beide_pfade(self):
        # Ohne `--no-renames` steht ein Rename als ein Eintrag mit zwei Pfaden da; der alte Pfad ginge verloren.
        neu = os.path.join(self.echt, "c.txt")
        self.edit(self.a)
        self.edit(neu)
        git_roh(self.echt, "mv", "a.txt", "c.txt")
        # Ein Edit legt eine fehlende Datei nicht an: Der Rat für die gelöschte Datei nennt Write.
        self.gesperrt(self.uebergabe(), f"{real(self.a)} (gelöscht; ohne Commit wiederherstellen per Write", real(neu))

    def test_gestagte_neue_datei_bleibt_nach_bin_rm_gesperrt(self):
        # Rückweg laut Rat: `git add`, Ratschlag `/bin/rm`, Datei weg; der Index hält die Datei weiter (`AD`) und das
        # nächste `git commit` der Hauptsession nähme sie mit.
        neu = os.path.join(self.echt, "neu.txt")
        self.edit(neu)
        schreibe(neu, "neu\n")
        git_roh(self.echt, "add", "neu.txt")
        self.gesperrt(self.uebergabe(), f"`/bin/rm {real(neu)}`")
        os.remove(neu)
        err = self.gesperrt(self.uebergabe(), real(neu), f"git restore --staged {real(neu)}")
        self.assertIn("gestagt", err)
        git_roh(self.echt, "restore", "--staged", "neu.txt")
        self.frei(self.uebergabe())

    def test_gestagte_aenderung_nach_handarbeit_bleibt_gesperrt(self):
        # `MM`: Inhalt von Hand zurückgenommen, die gestagte Änderung steht noch im Index.
        self.edit(self.a)
        schreibe(self.a, "geändert\n")
        git_roh(self.echt, "add", "a.txt")
        schreibe(self.a, "a\n")
        err = self.gesperrt(self.uebergabe(), real(self.a), f"git restore --staged {real(self.a)}")
        self.assertIn("gestagt", err)
        git_roh(self.echt, "restore", "--staged", "a.txt")
        self.frei(self.uebergabe())

    def test_commit_nach_add_ist_frei(self):
        self.edit(self.a)
        schreibe(self.a, "geändert\n")
        git_roh(self.echt, "add", "a.txt")
        self.commit()
        self.frei(self.uebergabe())

    def test_fremd_vorgestagter_stand_sperrt_nicht(self):
        # Vor dem ersten Edit schon gestagt (etwa vom User): Der Index-Stand der Vormerkung ist der Vergleich.
        schreibe(self.a, "fremd\n")
        git_roh(self.echt, "add", "a.txt")
        self.edit(self.a)
        schreibe(self.a, "fremd\n")                         # der Edit änderte nichts am Inhalt
        self.frei(self.uebergabe())

    def test_neue_datei_zaehlt_auch_bei_show_untracked_files_no(self):
        # Ohne `--untracked-files=all` im `git status` verbärge die Konfiguration (global oder im Repo) neue Dateien.
        git_roh(self.echt, "config", "status.showUntrackedFiles", "no")
        neu = os.path.join(self.echt, "neu.txt")
        self.edit(neu)
        schreibe(neu, "neu\n")
        self.gesperrt(self.uebergabe(), real(neu))

    def test_commit_und_handarbeit_auf_den_alten_stand_ist_nicht_gestagt(self):
        # Review R2-4: Der Index entspricht nach dem Commit HEAD; `git restore --staged` hülfe nicht. Der Inhalt ist der
        # vom ersten Edit: Es zählt der normale Inhaltsvergleich, und der sagt „unverändert“.
        self.edit(self.a)
        schreibe(self.a, "geändert\n")
        self.commit()
        schreibe(self.a, "a\n")
        self.frei(self.uebergabe())

    def test_commit_und_andere_handarbeit_nennt_nur_den_inhalt(self):
        self.edit(self.a)
        schreibe(self.a, "geändert\n")
        self.commit()
        schreibe(self.a, "weiter\n")
        err = self.gesperrt(self.uebergabe(), real(self.a))
        self.assertIn(f"{real(self.a)} (geändert)", err)          # keine Zeile mit „gestagt“: der Index entspricht HEAD
        self.assertNotIn("; gestagt:", err)

    def test_vormerkung_ohne_index_zaehlt_den_index_nicht(self):
        # Review R2-5: Eine Vormerkung ohne Index-Stand (alt, oder `ls-files` scheiterte beim Edit) darf eine versionierte
        # Datei mit unverändertem Inhalt nicht sperren, nur weil sie im Index steht.
        schreibe(self.a, "fremd\n")
        git_roh(self.echt, "add", "a.txt")
        sha = hashlib.sha256("fremd\n".encode("utf-8")).hexdigest()
        schreibe(self.zustand("agenten", self.SESSION, "agent1.jsonl"), json.dumps({"pfad": real(self.a), "vorher": sha}) + "\n")
        self.frei(self.uebergabe())

    def test_wieder_geloeschtes_neues_verzeichnis_zaehlt_nicht(self):
        # Der Ordner der Datei ist weg: Eingestuft wird der nächste existierende Elternordner, nicht der fehlende.
        neu = os.path.join(self.echt, "neu", "x.txt")
        self.edit(neu)
        schreibe(neu, "x\n")
        shutil.rmtree(os.path.dirname(neu))
        self.frei(self.uebergabe())

    def test_sperre_geht_vor_einem_fehler_beim_merken(self):
        self.edit(self.a)
        schreibe(self.a, "geändert\n")
        os.mkdir(self.zustand("agenten", self.SESSION, "agent1.handback"))     # `.handback` nicht schreibbar
        self.gesperrt(self.uebergabe(), real(self.a))

    def test_unlesbare_zeilen_der_vormerkung_fallen_weg(self):
        # Ein abgebrochener Schreibvorgang oder ein fremder Eintrag darf die Prüfung der übrigen Dateien nicht kosten.
        zeilen = ['{"pfad": "/x"', "[]", '{"x": 1}', '{"pfad": 5, "vorher": null}', '{"pfad": "/y", "vorher": 3}',
                  json.dumps({"pfad": real(self.a), "vorher": None})]
        schreibe(self.zustand("agenten", self.SESSION, "agent1.jsonl"), "".join(z + "\n" for z in zeilen))
        schreibe(self.a, "geändert\n")
        self.gesperrt(self.uebergabe(), real(self.a))

    def test_dateiname_mit_pathspec_magie(self):
        # `:x.txt` als Pfadfilter wäre „Unimplemented pathspec magic“: git scheitert, die Änderung ginge durch.
        pfad = os.path.join(self.echt, ":x.txt")
        self.edit(pfad)
        schreibe(pfad, "neu\n")
        self.gesperrt(self.uebergabe(), real(pfad))

    def test_bei_mehreren_zeilen_zur_selben_datei_gilt_die_erste(self):
        # Zwei parallele Edits derselben Datei können beide „erste“ sein; der zweite sah schon den Zwischenstand.
        def sha(text):
            return hashlib.sha256(text.encode("utf-8")).hexdigest()

        zeilen = [{"pfad": real(self.a), "vorher": sha("a\n")}, {"pfad": real(self.a), "vorher": sha("zwischen\n")}]
        schreibe(self.zustand("agenten", self.SESSION, "agent1.jsonl"), "".join(json.dumps(z) + "\n" for z in zeilen))
        schreibe(self.a, "zwischen\n")
        self.gesperrt(self.uebergabe(), real(self.a))


class NichtZaehlendeDateien(EndstandBasis):
    """Fremde Änderungen sperrten sonst die Übergabe (Spec § 4.7, Schritt 2 und 3, E6)."""

    def test_nie_vorgemerkte_datei_zaehlt_nicht(self):
        lock = os.path.join(self.echt, "package-lock.json")
        schreibe(lock, "{}\n")
        self.commit()
        self.edit(self.a)                                   # ohne Vormerkung stiege die Prüfung gar nicht ein
        schreibe(self.a, "eigene Änderung, committet\n")   # sauber, aber ≠ Stand vor dem Edit: zählt nur mit Eintrag
        self.commit()
        schreibe(lock, '{"lockfileVersion": 3}\n')          # `npm install` per Bash, nie per Edit
        self.frei(self.uebergabe())

    def test_schon_vorher_geaenderte_datei_zaehlt_nicht(self):
        schreibe(self.a, "schon vor dem Subagenten geändert\n")
        self.edit(self.a)
        self.frei(self.uebergabe())                         # vorher == jetzt
        self.edit(self.a)                                   # Fortsetzung: der Stand von eben ist der neue „vorher“
        schreibe(self.a, "jetzt auch vom Subagenten geändert\n")
        self.gesperrt(self.uebergabe(), real(self.a))       # Gegenprobe: dieselbe Datei, Inhalt ≠ vorher

    def test_wegwerf_repo_zaehlt_nicht(self):
        weg = os.path.join(self.wegwerf, "a.txt")
        self.edit(weg)
        schreibe(weg, "geändert\n")
        self.frei(self.uebergabe())
        self.edit(self.a)
        schreibe(self.a, "geändert\n")
        err = self.gesperrt(self.uebergabe(), real(self.a))
        self.assertNotIn(real(weg), err)

    def test_kein_repo_zaehlt_nicht(self):
        datei = os.path.join(self.basis, "ohne-repo", "x.txt")
        self.edit(datei)
        schreibe(datei, "x\n")
        self.frei(self.uebergabe())


class EinFehlerVerwirftNichts(EndstandBasis):
    """Spec § 13.4: Pfade im Git-Verzeichnis zählen nicht, ein Gruppenfehler lässt die übrigen Funde stehen."""

    def test_pfad_im_git_verzeichnis_wird_uebersprungen(self):
        # `git rev-parse --show-toplevel` scheitert in `.git/`; das verwürfe die Prüfung der anderen Dateien.
        ausschluss = os.path.join(self.echt, ".git", "info", "exclude")
        self.edit(ausschluss)
        self.edit(self.a)
        schreibe(ausschluss, "*.log\n")
        schreibe(self.a, "geändert\n")
        code, out, err = self.uebergabe()
        self.gesperrt((code, out, err), real(self.a))
        self.assertNotIn(real(ausschluss), err)
        self.assertEqual(out, "")                          # kein Fehler: der Pfad zählt schlicht nicht

    def test_gruppenfehler_laesst_andere_funde_stehen(self):
        # Je Phase einer: `rev-parse` (Ort bestimmen) und `git status` (Funde suchen).
        for datei in ("config", "index"):
            with self.subTest(scheitert=datei):
                agent = "agent-" + datei
                kaputt = self.kaputtes_repo(datei)
                self.edit(os.path.join(kaputt, "x.txt"), agent=agent)
                self.edit(self.a, agent=agent)
                schreibe(self.a, f"geändert für {datei}\n")
                code, out, err = self.uebergabe(agent=agent, env={"NS_HOOK_ECHT": f"{self.echt}:{kaputt}"})
                self.gesperrt((code, out, err), real(self.a))
                self.assertTrue(json.loads(out)["systemMessage"].startswith("NS-HOOK: "))   # der Fehler kommt zusätzlich

    def test_teilweise_geprueft_gilt_nicht_als_uebergeben(self):
        # Mit `ok` oder einer Löschung der Vormerkung entginge die ungeprüfte Datei dem Rückfall für immer.
        self.edit(os.path.join(self.kaputtes_repo(), "x.txt"))
        self.edit(self.a)
        self.meldung(self.uebergabe())
        self.meldung(self.stop())                          # prüft erneut: `.handback` ist nicht `ok`
        self.assertTrue(os.path.exists(self.zustand("agenten", self.SESSION, "agent1.jsonl")))


class ZweiAgentenEinerSitzung(EndstandBasis):
    def test_sauberer_stop_raeumt_nur_die_eigenen_dateien_ab(self):
        # A hat eine geänderte Datei, B eine saubere: B darf A weder sperren noch deren Vormerkung löschen.
        b = os.path.join(self.echt, "b.txt")
        self.edit(self.a, agent="agentA")
        schreibe(self.a, "geändert von A\n")
        self.edit(b, agent="agentB")
        self.frei(self.uebergabe(agent="agentB"))
        self.edit(b, agent="agentB")                      # Fortsetzung: `.handback` weg, der Stop prüft wieder
        self.frei(self.stop(agent="agentB"))
        self.gesperrt(self.uebergabe(agent="agentA"), real(self.a))


class Schreibweise(EndstandBasis):
    """APFS unterscheidet Groß- und Kleinschreibung nicht und speichert Namen in anderer Normalisierung als `git status`
    sie liefert: Ein Textvergleich der Pfade verfehlte die Datei, die Änderung ginge durch."""

    def setUp(self):
        super().setUp()
        schreibe(os.path.join(self.basis, "Gross.tmp"), "")
        if not os.path.exists(os.path.join(self.basis, "gross.tmp")):
            self.skipTest("das Dateisystem unterscheidet Groß- und Kleinschreibung")

    def test_pfad_in_anderer_schreibweise(self):
        schreibe(os.path.join(self.echt, "sub", "b.txt"), "b\n")
        self.commit()
        for agent, name, geaendert in (("a1", "A.TXT", "a.txt"), ("a2", os.path.join("SUB", "B.TXT"), os.path.join("sub", "b.txt"))):
            with self.subTest(name=name):
                pfad = os.path.join(self.echt, name)
                self.edit(pfad, agent=agent)
                schreibe(os.path.join(self.echt, geaendert), "geändert\n")
                self.gesperrt(self.uebergabe(agent=agent), real(pfad))

    def test_falsch_geschriebene_repo_wurzel(self):
        # Der Pfad liegt unter `ECHT/` statt `echt/`: Relativ zum `realpath` des Toplevels wäre er „outside repository“,
        # `git status` scheiterte, und die Änderung ginge als Fehlerfall (Exit 0) durch. Zweiter Fall: Ein Ziffern-
        # Ordner hat keine Schreibweise; den Namen `F.TXT` gegen `f.txt` erkennt nur `samefile`.
        schreibe(os.path.join(self.echt, "2024", "f.txt"), "f\n")
        self.commit()
        faelle = (("w1", os.path.join(self.basis, "ECHT", "a.txt"), self.a),
                  ("w2", os.path.join(self.echt, "2024", "F.TXT"), os.path.join(self.echt, "2024", "f.txt")))
        for agent, pfad, geaendert in faelle:
            with self.subTest(pfad=pfad):
                self.edit(pfad, agent=agent)
                schreibe(geaendert, "geändert\n")
                self.gesperrt(self.uebergabe(agent=agent), real(pfad))

    def test_geloeschte_datei_in_anderer_schreibweise(self):
        # Zu einer gelöschten Datei gibt es kein `samefile`: der Ordner und der Name entscheiden.
        pfad = os.path.join(self.echt, "A.TXT")
        self.edit(pfad)
        os.remove(self.a)
        self.gesperrt(self.uebergabe(), real(pfad), "gelöscht")

    def test_geloeschte_datei_mit_anderer_unicode_normalisierung(self):
        nfc, nfd = "\u00fc.txt", "u\u0308.txt"
        schreibe(os.path.join(self.echt, nfc), "ü\n")
        if not os.path.exists(os.path.join(self.echt, nfd)):
            self.skipTest("das Dateisystem unterscheidet Unicode-Normalisierungen")
        self.commit()
        pfad = os.path.join(self.echt, nfd)
        self.edit(pfad)
        os.remove(os.path.join(self.echt, nfc))
        self.gesperrt(self.uebergabe(), real(pfad), "gelöscht")


class ZweiWorktrees(EndstandBasis):
    def test_geaenderte_dateien_in_zwei_worktrees_werden_beide_genannt(self):
        # Ein gemeinsames `git status` scheitert mit „outside repository“ (ein eigener Fehler, also Exit 0 nach W4).
        wt = os.path.join(self.basis, "wt")
        git_roh(self.echt, "worktree", "add", "-q", wt, "-b", "wt")
        b = os.path.join(wt, "a.txt")
        for pfad in (self.a, b):
            self.edit(pfad)
            schreibe(pfad, f"geändert in {pfad}\n")
        self.gesperrt(self.uebergabe(), real(self.a), real(b))


class StopRueckfall(EndstandBasis):
    def test_stop_hook_active_laesst_durch(self):
        self.edit(self.a)
        schreibe(self.a, "geändert\n")
        self.frei(self.stop(eingabe={"stop_hook_active": True}))        # sonst Schleife

    def test_gesperrter_stop_loescht_die_vormerkung_nicht(self):
        self.edit(self.a)
        schreibe(self.a, "geändert\n")
        self.gesperrt(self.stop(), real(self.a))
        self.gesperrt(self.stop(), real(self.a))            # nach einer Löschung wäre der zweite Stop frei

    def test_nach_abgelehnter_uebergabe_prueft_stop_weiter(self):
        self.edit(self.a)
        schreibe(self.a, "geändert\n")
        self.gesperrt(self.uebergabe())                     # `.handback` = abgelehnt
        self.gesperrt(self.stop(), BERICHT_ERNEUT)

    def test_nach_erfolgreicher_uebergabe_frei(self):
        self.edit(self.a)
        schreibe(self.a, "geändert\n")
        self.commit()
        self.frei(self.uebergabe())
        schreibe(self.a, "erneut geändert, ohne neuen Edit\n")
        self.frei(self.stop())                              # `.handback` = ok: die Übergabe war schon geprüft

    def test_sauberer_stop_raeumt_den_zustand_ab(self):
        vormerkung = self.zustand("agenten", self.SESSION, "agent1.jsonl")
        self.edit(self.a)
        self.assertTrue(os.path.exists(vormerkung))
        schreibe(self.a, "geändert\n")
        self.gesperrt(self.uebergabe())                     # `.handback` = abgelehnt
        schreibe(self.a, "a\n")
        self.frei(self.stop())
        self.assertFalse(os.path.exists(os.path.dirname(vormerkung)), "leerer Sitzungsordner bleibt liegen")
        schreibe(self.a, "geändert\n")
        self.frei(self.stop())                              # nichts mehr vorgemerkt

    def test_edit_nach_uebergabe_ist_neue_arbeit(self):
        # Fortsetzung per SendMessage: Bliebe `.handback` = ok stehen, sähe `stop` die neue Arbeit nie.
        self.edit(self.a)
        schreibe(self.a, "erste Runde\n")
        self.commit()
        self.frei(self.uebergabe())
        self.edit(self.a)
        schreibe(self.a, "zweite Runde\n")
        self.gesperrt(self.stop(), real(self.a), BERICHT_ERNEUT)


class FortsetzungNachUebergabe(EndstandBasis):
    """Fortsetzung per SendMessage (dieselbe `agent_id`): Eine angenommene Übergabe schließt den Lauf ab, der nächste
    beginnt mit neuem Stand."""

    def test_fremde_aenderung_an_datei_aus_dem_vorigen_lauf_zaehlt_nicht(self):
        # Hielte die Vormerkung `a` mit dem Stand vor dem Edit des ersten Laufs fest, sperrte sie die Übergabe des zweiten
        # wegen einer Datei, die der Agent nicht angefasst hat und nicht committen kann, ohne Fremdes mitzunehmen.
        b = os.path.join(self.echt, "b.txt")
        self.edit(self.a)
        schreibe(self.a, "Lauf 1\n")
        self.commit()
        self.frei(self.uebergabe())
        schreibe(self.a, "fremde Änderung, uncommittet\n")
        self.edit(b)
        schreibe(b, "Lauf 2\n")
        err = self.gesperrt(self.uebergabe(), real(b))
        self.assertNotIn(real(self.a), err)
        git_roh(self.echt, "add", "b.txt")
        git_roh(self.echt, "commit", "-q", "-m", "b")
        self.frei(self.uebergabe())


class EigenerFehlerLaesstDurch(EndstandBasis):
    """Spec W4: Edit und Übergabe sind vorgeschriebene Schritte; ein eigener Fehler kostete sonst Edit oder Bericht."""

    def test_nicht_beschreibbares_home_im_modus_edit(self):
        kaputt = os.path.join(self.basis, "home-ist-datei")
        schreibe(kaputt, "keine Verzeichnis\n")
        ergebnis = starte("edit", {"session_id": "s", "agent_id": "a", "tool_input": {"file_path": self.a},
                                   "cwd": self.echt}, env={"HOME": kaputt})
        self.meldung(ergebnis)

    def test_ungueltige_eingabe_laesst_in_jedem_modus_durch(self):
        # Ein Exit 2 sperrte den Edit oder den Bericht, in `stop` hielte er den Subagenten in einer Schleife fest.
        for modus in ("edit", "handback", "stop"):
            for roh in ("{kaputt", "[]", b'{"x": "\xff"}'):
                with self.subTest(modus=modus, roh=roh):
                    self.meldung(self.hook(modus, roh=roh))
        with self.subTest(fall="edit ohne Pfadfeld"):       # heißt es in einer neuen CLI anders, sperrt das kein Edit
            self.meldung(self.hook("edit", {"tool_input": {}}))

    def test_git_nicht_startbar_sperrt_die_uebergabe_nicht(self):
        self.edit(self.a)
        schreibe(self.a, "geändert\n")
        text = self.meldung(self.uebergabe(env={"PATH": "/nichtda"}))
        self.assertIn("git nicht startbar", text)

    def test_meldung_landet_im_log_das_auf_1000_zeilen_begrenzt_ist(self):
        log = self.zustand("hookfehler.log")
        schreibe(log, "".join(f"alt {i}\n" for i in range(1, 1001)))
        text = self.meldung(self.uebergabe(roh="{kaputt"))
        zeilen = lies(log).splitlines()
        self.assertEqual(len(zeilen), 1000)
        self.assertEqual(zeilen[0], "alt 2")
        self.assertIn(text, zeilen[-1])

    def test_log_legt_sich_selbst_an(self):
        text = self.meldung(self.uebergabe(roh="{kaputt"))
        zeilen = lies(self.zustand("hookfehler.log")).splitlines()
        self.assertEqual(len(zeilen), 1)
        self.assertIn(text, zeilen[0])


class ZustandsdateienUnterbrochen(EndstandBasis):
    """Ein abgebrochener Schreibvorgang (Platte voll) oder ein Ordner, den der Hook nicht löschen kann, dürfen weder
    eine spätere Vormerkung kosten noch als Fehler der Vormerkung erscheinen."""

    def test_abgebrochene_zeile_verschluckt_die_naechste_nicht(self):
        # Eine Zeile ohne Zeilenende (der Schreibvorgang brach ab): Hinge der nächste Eintrag direkt daran, ginge er
        # mit der kaputten Zeile verloren, und die Datei bliebe unvermerkt (die Änderung ginge durch).
        schreibe(self.zustand("agenten", self.SESSION, "agent1.jsonl"), '{"pfad": "/x", "vorher"')
        self.edit(self.a)
        schreibe(self.a, "geändert\n")
        self.gesperrt(self.uebergabe(), real(self.a))

    def test_unloeschbarer_alter_ordner_ist_kein_hookfehler(self):
        # Das Aufräumen kommt nach der Vormerkung: Scheitert es an einem Ordner, war der Edit vorgemerkt, und die übrigen
        # alten Ordner gehören trotzdem gelöscht. `edit` meldet nichts (Exit 0, leere Ausgabe).
        agenten = self.zustand("agenten")
        alt = time.time() - 8 * TAG
        sperre = os.path.join(agenten, "alt-sperre", "tief")
        os.makedirs(sperre)
        gut = []
        for name in ("alt-gut-1", "alt-gut-2", "alt-gut-3", "alt-gut-4"):
            gut.append(os.path.join(agenten, name))
            schreibe(os.path.join(gut[-1], "x.jsonl"), "")
        for pfad in (sperre, os.path.dirname(sperre), *gut, *(os.path.join(g, "x.jsonl") for g in gut)):
            os.utime(pfad, (alt, alt))
        os.chmod(sperre, 0)                       # `rmtree` scheitert mit PermissionError beim Lesen von `tief`
        self.addCleanup(os.chmod, sperre, 0o700)
        self.edit(self.a, agent="neu")
        self.assertTrue(os.path.exists(self.zustand("agenten", self.SESSION, "neu.jsonl")))
        for ordner in gut:
            self.assertFalse(os.path.exists(ordner), f"{ordner}: das Aufräumen brach am unlöschbaren Ordner ab")


class UngueltigeIds(EndstandBasis):
    """IDs sind Pfadteile: `..` oder `/` legten Zustand außerhalb des Zustandsordners an oder lasen fremde Dateien."""

    def test_agent_ohne_edits_hinterlaesst_keinen_zustand(self):
        # Prüfer schreiben nie; ihre Übergabe und ihr Stop dürfen nichts anlegen.
        self.frei(self.uebergabe())
        self.frei(self.stop())
        self.assertEqual(self.dateien_unter_home(), [])

    def dateien_unter_home(self):
        return [os.path.join(w, f) for w, _d, fs in os.walk(self.home) for f in fs]

    def test_ungueltige_oder_fehlende_ids_ohne_wirkung(self):
        faelle = (
            {"agent_id": "../boese"}, {"agent_id": "a/b"}, {"agent_id": ""}, {"agent_id": 5}, {"agent_id": "a\n"},
            {"agent_id": None}, {"session_id": "../x"}, {"session_id": "a b"}, {"session_id": ""},
            {"session_id": None},
        )
        for modus in ("edit", "handback", "stop"):
            for fall in faelle:
                with self.subTest(modus=modus, fall=fall):
                    eingabe = {"tool_input": {"file_path": self.a}, **fall}
                    self.frei(self.hook(modus, eingabe))
        ohne_agent = {"session_id": "s", "tool_input": {"file_path": self.a}, "cwd": self.echt}
        ohne_session = {"agent_id": "a", "tool_input": {"file_path": self.a}, "cwd": self.echt}
        for modus in ("edit", "handback", "stop"):
            self.frei(starte(modus, ohne_agent, env={"HOME": self.home}))
            self.frei(starte(modus, ohne_session, env={"HOME": self.home}))
        self.assertEqual(self.dateien_unter_home(), [])


class Aufraeumen(EndstandBasis):
    def test_alte_sitzungsordner_werden_beim_anlegen_geloescht(self):
        agenten = self.zustand("agenten")
        jetzt = time.time()

        def ordner(name, alter_tage, ordner_alter_tage=None):
            pfad = os.path.join(agenten, name)
            schreibe(os.path.join(pfad, "x.jsonl"), "")
            os.utime(os.path.join(pfad, "x.jsonl"), (jetzt - alter_tage * TAG,) * 2)
            os.utime(pfad, (jetzt - (ordner_alter_tage or alter_tage) * TAG,) * 2)
            return pfad

        alt = ordner("alt", 8)
        jung = ordner("jung", 6)
        frisch_im_alten = ordner("frisch-im-alten-ordner", 1, ordner_alter_tage=30)   # zählt die jüngste Datei, nicht der Ordner
        schreibe(os.path.join(frisch_im_alten, "alter-agent.jsonl"), "")              # ein alter Agent derselben Sitzung
        os.utime(os.path.join(frisch_im_alten, "alter-agent.jsonl"), (jetzt - 30 * TAG,) * 2)
        os.utime(frisch_im_alten, (jetzt - 30 * TAG,) * 2)
        fremd = ordner("a b", 30)                                                     # kein passender Name
        ziel = os.path.join(self.basis, "fremder-ordner")                             # Link auf einen Ordner außerhalb
        schreibe(os.path.join(ziel, "x.txt"), "bleibt\n")
        os.utime(os.path.join(ziel, "x.txt"), (jetzt - 30 * TAG,) * 2)
        os.symlink(ziel, os.path.join(agenten, "link"))
        self.edit(self.a, agent="neu")                                                # (code, out, err) = (0, "", "")
        self.assertFalse(os.path.exists(alt), "älter als 7 Tage (jüngste Datei darin)")
        for bleibt in (jung, frisch_im_alten, fremd, ziel):
            self.assertTrue(os.path.isdir(bleibt), bleibt)
        self.assertTrue(os.path.exists(self.zustand("agenten", self.SESSION, "neu.jsonl")))
        # Nur das Anlegen der Vormerkung räumt auf, nicht jedes weitere Edit.
        alt2 = ordner("alt2", 8)
        self.edit(os.path.join(self.echt, "b.txt"), agent="neu")
        self.assertTrue(os.path.isdir(alt2))


    def test_ist_die_wurzel_ein_link_wird_nicht_aufgeraeumt(self):
        # `~/.claude/state/generalskills/agenten` als Link auf einen fremden Ordner: Das Aufräumen löschte dort alte
        # Unterordner mit passendem Namen.
        ziel = os.path.join(self.basis, "fremd")
        fremd = os.path.join(ziel, "projekt-alt")
        schreibe(os.path.join(fremd, "x.txt"), "bleibt\n")
        alt = time.time() - 30 * TAG
        os.utime(os.path.join(fremd, "x.txt"), (alt, alt))
        os.utime(fremd, (alt, alt))
        os.makedirs(self.zustand())
        os.symlink(ziel, self.zustand("agenten"))
        self.edit(self.a)
        self.assertTrue(os.path.isdir(fremd))


class GitGehaertet(EndstandBasis):
    """Die Härtung der git-Aufrufe ist erst bei `git status` beobachtbar (Spec § 13.3, Zusatz aus Review T4)."""

    def skript(self, name, inhalt):
        pfad = os.path.join(self.basis, name)
        schreibe(pfad, "#!/bin/sh\n" + inhalt)
        os.chmod(pfad, os.stat(pfad).st_mode | stat.S_IXUSR)
        return pfad

    def test_status_fuehrt_keine_skripte_des_repos_aus(self):
        # Ein Repo-eigenes `core.fsmonitor`-, `clean`- oder `process`-Skript liefe sonst im Hook (Code-Ausführung,
        # Hänger). `required = true` (so setzt es git-lfs) ließe `git status` mit „clean filter failed“ sterben,
        # sobald der Hook den Filter abschaltet: Die Änderung ginge durch.
        marke_fs, marke_clean, marke_process = (os.path.join(self.basis, f"marke-{n}") for n in ("fs", "clean", "process"))
        fsmonitor = self.skript("fsmonitor.sh", f': > "{marke_fs}"\nprintf "token\\0"\n')
        clean = self.skript("clean.sh", f': > "{marke_clean}"\ncat\n')
        prozess = self.skript("process.sh", f': > "{marke_process}"\n')
        b = os.path.join(self.echt, "b.txt")
        schreibe(b, "b\n")
        schreibe(os.path.join(self.echt, ".gitattributes"), "a.txt filter=x\nb.txt filter=y\n")
        self.commit()
        for name, wert in (("core.fsmonitor", fsmonitor), ("filter.x.clean", clean), ("filter.x.required", "true"),
                           ("filter.y.process", prozess)):
            git_roh(self.echt, "config", name, wert)
        # Gleicher Inhalt, neue mtime: git muss die Dateien durch ihre Filter lesen, um das zu wissen.
        for pfad, inhalt in ((self.a, "a\n"), (b, "b\n")):
            self.edit(pfad)
            schreibe(pfad, inhalt)
            os.utime(pfad, (time.time() + 60,) * 2)
        index = os.path.join(self.echt, ".git", "index")
        vorher = lies_roh(index)
        self.frei(self.uebergabe())
        self.assertEqual(lies_roh(index), vorher, "der Hook hat den Index des Repos aufgefrischt und geschrieben")
        for marke, was in ((marke_fs, "core.fsmonitor"), (marke_clean, "filter.x.clean"), (marke_process, "filter.y.process")):
            self.assertFalse(os.path.exists(marke), f"{was} des Repos lief im Hook")
        # Gegenprobe: ohne Härtung laufen alle drei (sonst prüfte der Test nichts). Sie kommt zuletzt, denn ein
        # erfolgreicher `git status` frischt den Index auf. Das Skript `process.sh` spricht das Protokoll nicht:
        # git stirbt daran, nachdem es gestartet ist, darum läuft der Teil für `filter.y` ohne Erfolgsprüfung.
        subprocess.run([GIT, "-c", "core.fsmonitor=false", "-c", "filter.x.clean=", "-c", "filter.x.required=false",
                        "status", "--porcelain"], cwd=self.echt, capture_output=True, timeout=30,
                       env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull})
        git_roh(self.echt, "-c", "filter.y.process=", "status", "--porcelain")
        for marke, was in ((marke_fs, "core.fsmonitor"), (marke_clean, "filter.x.clean"), (marke_process, "filter.y.process")):
            self.assertTrue(os.path.exists(marke), f"Fixture: git status ruft {was} nicht auf")
        self.assertNotEqual(lies_roh(index), vorher, "Fixture: git status frischt den Index nicht auf")

    def test_geerbte_git_umgebung_verfaelscht_den_status_nicht(self):
        # GIT_INDEX_FILE auf einen leeren Index: die eingecheckte Datei erschiene als unversioniert (falscher Block).
        # GIT_WORK_TREE anderswo: `--show-toplevel` zeigte dorthin, `git status` scheitert, die Änderung ginge durch.
        self.edit(self.a)
        schreibe(self.a, "geändert und committet\n")
        self.commit()
        leer = os.path.join(self.basis, "leerer-index")
        self.frei(self.uebergabe(env={"GIT_INDEX_FILE": leer}))
        self.edit(self.a, agent="agent2")
        schreibe(self.a, "ungecommittet\n")
        self.gesperrt(self.uebergabe(agent="agent2", env={"GIT_WORK_TREE": self.wegwerf}), real(self.a))


if __name__ == "__main__":
    unittest.main()
