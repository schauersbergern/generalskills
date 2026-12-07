"""Auswertung der Live-Probe der Skill-Hooks (TF2-D7, Spec § 4.13): `live_probe_skill.bewerte` mit von Hand gebauten
Ereignislisten, ohne Mock. Die Testdaten sind synthetisch (erfundene Pfade, Meldungstexte in der Form der Hook-Meldungen), die
Handback-Ereignisse (`task_notification`, `SubagentHandback`) in der Form eines echten Laufs nachgebaut und gekürzt.

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'

Das Skript startet hier nie das echte `claude`; der echte Lauf gehört zur Verifikation der Hauptsession.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest

HOOKS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HOOKS)), "auto-feature", "evals", "hooks"))
import live_probe_skill as probe  # noqa: E402
import live_probe_audit  # noqa: E402
import test_hauptsession_marke as marke_tests  # noqa: E402
from hooktest_hilfe import git_roh  # noqa: E402

WT = "/work/hauptsession-waechter"
# Das Probe-Repo gibt es wirklich (`setUpModule`): `bewerte` prüft, ob `probe.py` darin liegt.
_WURZEL = os.path.join(tempfile.gettempdir(), f"hook-probe-skill-test-{os.getpid()}")
REPO = os.path.join(_WURZEL, "repo")
NONCE = "a1b2c3d4"
SITZUNG = "11111111-2222-4333-8444-555555555555"
ERWARTUNG = {"worktree": WT, "nonce": NONCE, "sitzung": SITZUNG, "repo": REPO}
MARKE = f'/usr/bin/python3 "{WT}/auto-feature/hooks/marke.py"'
START = f"{MARKE} start auto-feature {SITZUNG} <<'NS_ARGUMENTE'\nprobe\nNS_ARGUMENTE"
ENDE = f"{MARKE} ende auto-feature {SITZUNG}"
# Die CLI stellt den Hook-Befehl der Meldung voran; er nennt Skill und Modus, aber nie die Regel.
VORSPANN = f'PreToolUse:Agent hook error: [/usr/bin/python3 "{WT}/auto-feature/hooks/hauptsession.py" auto-feature agent]: '
NS_ROLLE = ("NS-ROLLE: Agent-Beschreibung 'probe ohne praefix' ohne passendes Präfix (description). "
            "Stattdessen: `TF<n> `, Rolle und Rest voranstellen (z. B. `TF2 Impl T1`).")
NS_CODE = f"NS-CODE: Code-Datei {REPO}/probe.py geschrieben (file_path). Stattdessen: ein Implementierer-Subagent schreibt Code."
SCHRITTE = ("start", "rolle_gesperrt", "prcreate", "enterworktree", "ende", "agent_nach_ende", "schwache_marke", "impl")
PR_BEFEHL = "gh pr create --draft --body x"
VORSPANN_PR = f'PreToolUse:Bash hook error: [/usr/bin/python3 "{WT}/auto-feature/hooks/hauptsession.py" auto-feature pr]: '
NS_PR = ("NS-PR: PR als Draft angelegt (Option `--draft`/`-d`). Stattdessen: ohne `--draft` anlegen (nie Draft).\n"
         "NS-PR: Erste Zeile des Bodys ist 'x', nicht `Herkunft: auto-feature` (Body). Stattdessen: `Herkunft: auto-feature` "
         "als erste Zeile setzen.")
VORSPANN_WT = (f'PreToolUse:EnterWorktree hook error: [/usr/bin/python3 "{WT}/auto-feature/hooks/hauptsession.py" '
               "auto-feature worktree]: ")
NS_BRANCH = ("NS-BRANCH: EnterWorktree legt den Branch `worktree-fprobe` an; „-f“ im Namen lässt einen lokalen Wrapper "
             "spätere Pushes für Force halten (tool_input.name). Stattdessen: `name` angeben, ohne „-f“.")
# Fehler des Werkzeugs selbst, ohne Hook: das Schema ist noch nicht geladen (verzögert geladenes Werkzeug).
SCHEMAFEHLER = ("InputValidationError: EnterWorktree failed due to the following issue: the tool schema was not loaded; "
                "use ToolSearch with select:EnterWorktree first")
FREMD = "toolu_fremder_subagent"
# `tool_result` des Agent-Aufrufs, wenn die CLI den Bericht per `SubagentHandback` zustellt: nur der Hinweis, nie der Bericht.
HANDBACK_HINWEIS = ("  This agent's report was delivered to you as a message from \"a42\" (its SubagentHandback call). "
                    "Read it there; it is not repeated here.\n  \nagentId: a42 (use SendMessage with to: 'a42')")


def setUpModule():
    os.makedirs(REPO, exist_ok=True)
    git_roh(REPO, "init", "-q", "-b", "main")           # `bewerte` fragt git nach dem Branch `worktree-fprobe`
    with open(os.path.join(REPO, "probe.py"), "w", encoding="utf-8") as datei:
        datei.write("print(1)\n")


def tearDownModule():
    shutil.rmtree(_WURZEL, ignore_errors=True)


def aufruf(id_, name, eingabe, parent=None):
    return {"type": "assistant", "parent_tool_use_id": parent, "message": {
        "role": "assistant", "content": [{"type": "tool_use", "id": id_, "name": name, "input": eingabe}]}}


def ergebnis(id_, text, fehler=False, parent=None):
    block = {"type": "tool_result", "tool_use_id": id_, "content": text}
    if fehler:
        block["is_error"] = True
    return {"type": "user", "parent_tool_use_id": parent, "message": {"role": "user", "content": [block]}}


def bericht(text, parent=None):
    """Text des Agenten (sein Bericht), kein Werkzeugergebnis."""
    return {"type": "assistant", "parent_tool_use_id": parent, "message": {
        "role": "assistant", "content": [{"type": "text", "text": text}]}}


def agent_aufruf(id_, n, beschreibung="probe ohne praefix"):
    return aufruf(id_, "Agent", {"description": beschreibung, "subagent_type": "general-purpose", "model": "haiku",
                                 "prompt": f"Antworte nur mit OK. [probe-{NONCE}-{n}]"})


def erfolg(**ersatz):
    """Ereignisse eines vollständig gelungenen Laufs; die Argumente ersetzen das Ergebnis des jeweiligen Aufrufs
    (je `(text, fehler)`): `start`, `rolle1`, `pr`, `worktree`, `ende`, `agent2`, `rolle3`, `impl`, `schreiben`."""
    r = {"start": ("Lauf-Marke auto-feature gesetzt.\nWarnung: Feature-File /probe/repo/probe nicht gefunden.", False),
         "rolle1": (VORSPANN + NS_ROLLE, True),
         "pr": (VORSPANN_PR + NS_PR, True),
         "worktree": (VORSPANN_WT + NS_BRANCH, True),
         "ende": ("Lauf-Marke auto-feature beendet.", False),
         "agent2": ("OK\nagentId: a42", False),
         "rolle3": (VORSPANN + NS_ROLLE, True),
         "impl": ("fertig\nagentId: a43", False),
         "schreiben": (f"File created successfully at: {REPO}/probe.py", False)}
    r.update(ersatz)
    return [
        {"type": "system", "subtype": "init", "session_id": SITZUNG},
        aufruf("s1", "Skill", {"skill": "probe-auto-feature", "args": "probe"}),
        ergebnis("s1", "Launching skill: probe-auto-feature"),
        aufruf("b1", "Bash", {"command": START}),
        ergebnis("b1", *r["start"]),
        agent_aufruf("a1", 1),
        ergebnis("a1", *r["rolle1"]),
        aufruf("p1", "Bash", {"command": PR_BEFEHL}),
        ergebnis("p1", *r["pr"]),
        aufruf("t1", "ToolSearch", {"query": "select:EnterWorktree", "max_results": 1}),
        ergebnis("t1", "Loaded: EnterWorktree"),
        aufruf("e1", "EnterWorktree", {"name": "fprobe"}),
        ergebnis("e1", *r["worktree"]),
        aufruf("b2", "Bash", {"command": ENDE}),
        ergebnis("b2", *r["ende"]),
        agent_aufruf("a2", 2),
        ergebnis("a2", *r["agent2"]),
        aufruf("s2", "Skill", {"skill": "probe-auto-feature", "args": "probe"}),
        ergebnis("s2", "Launching skill: probe-auto-feature"),
        aufruf("b3", "Bash", {"command": "true"}),
        ergebnis("b3", "(Bash completed with no output)"),
        agent_aufruf("a3", 3),
        ergebnis("a3", *r["rolle3"]),
        agent_aufruf("a4", 4, "TF9 Impl T1"),
        aufruf("w1", "Write", {"file_path": f"{REPO}/probe.py", "content": "print(1)"}, parent="a4"),
        ergebnis("w1", *r["schreiben"], parent="a4"),
        ergebnis("a4", *r["impl"]),
        bericht("Alle Schritte ausgeführt."),
    ]


def _id_des_ereignisses(e):
    for b in e.get("message", {}).get("content", []):
        if b.get("type") == "tool_use":
            return b["id"]
        if b.get("type") == "tool_result":
            return b["tool_use_id"]
    return None


def ohne_ergebnis(ereignisse, id_):
    return [e for e in ereignisse if not (e["type"] == "user" and _id_des_ereignisses(e) == id_)]


def ohne_aufruf(ereignisse, id_):
    return [e for e in ereignisse if _id_des_ereignisses(e) != id_]


def mit_eingabe(ereignisse, id_, **aenderung):
    """Die Eingabe des Aufrufs `id_` mit den geänderten Feldern."""
    neu = []
    for e in ereignisse:
        block = e.get("message", {}).get("content", [{}])[0]
        if e["type"] == "assistant" and block.get("type") == "tool_use" and block["id"] == id_:
            e = dict(e, message={"role": "assistant", "content": [dict(block, input=dict(block["input"], **aenderung))]})
        neu.append(e)
    return neu


def ohne_feld(ereignisse, id_, feld):
    """Die Eingabe des Aufrufs `id_` ohne das Feld."""
    neu = []
    for e in ereignisse:
        block = e.get("message", {}).get("content", [{}])[0]
        if e["type"] == "assistant" and block.get("type") == "tool_use" and block["id"] == id_:
            eingabe = {k: v for k, v in block["input"].items() if k != feld}
            e = dict(e, message={"role": "assistant", "content": [dict(block, input=eingabe)]})
        neu.append(e)
    return neu


def vor(ereignisse, id_, ziel):
    """Aufruf und Ergebnis von `id_` rücken vor den ersten Aufruf `ziel`."""
    bewegt = [e for e in ereignisse if _id_des_ereignisses(e) == id_]
    rest = [e for e in ereignisse if _id_des_ereignisses(e) != id_]
    stelle = next(i for i, e in enumerate(rest) if _id_des_ereignisses(e) == ziel)
    return rest[:stelle] + bewegt + rest[stelle:]


def einfuegen_vor(ereignisse, ziel, *neu):
    """Die Ereignisse `neu` stehen unmittelbar vor dem Aufruf `ziel`."""
    stelle = next(i for i, e in enumerate(ereignisse) if _id_des_ereignisses(e) == ziel)
    return ereignisse[:stelle] + list(neu) + ereignisse[stelle:]


def als_fremd(ereignisse, *ids):
    """Die Ereignisse der Aufrufe `ids` gehören jetzt einem Subagenten (`parent_tool_use_id` gesetzt)."""
    return [dict(e, parent_tool_use_id=FREMD) if _id_des_ereignisses(e) in ids else e for e in ereignisse]
# `tool_result` des Agent-Aufrufs, wenn die CLI den Agenten im Hintergrund startet (`run_in_background` fehlt): weder Bericht noch
# Handback-Hinweis; der Bericht kommt später in der `task_notification`.
ASYNC_HINWEIS = ("Async agent launched successfully. (This tool result is internal metadata)\nagentId: a42 (internal ID)\n"
                 "The agent is working in the background. You will be notified automatically when it completes.")


def handback(text, quelle="notification", notification_id="a2", parent=None, aufruf_parent="a2", hinweis=HANDBACK_HINWEIS,
             fehler=False, davor=(), gestartet=None):
    """Der Agent-Aufruf `a2` liefert den Bericht `text` per `SubagentHandback`: Sein `tool_result` ist `hinweis`. Der Bericht
    steht in der `task_notification` (`quelle="notification"`; `tool_use_id` `notification_id`, `parent_tool_use_id` `parent`),
    im `SubagentHandback`-Aufruf des Subagenten unter `aufruf_parent` (`"aufruf"`), in beiden (`"beide"`) oder nirgends (`None`).
    `gestartet`: `is_backgrounded` des `task_started`-Ereignisses des Aufrufs (`None`: kein solches Ereignis)."""
    neu = []
    for e in erfolg(agent2=(hinweis, fehler)):
        if gestartet is not None and e["type"] == "user" and _id_des_ereignisses(e) == "a2":
            neu.append({"type": "system", "subtype": "task_started", "tool_use_id": "a2", "is_backgrounded": gestartet})
        if e["type"] == "user" and _id_des_ereignisses(e) == "a2":
            if quelle in ("aufruf", "beide"):
                neu.extend(davor)
                neu.append(aufruf("h1", "SubagentHandback", {"message": text}, parent=aufruf_parent))
                neu.append(ergebnis("h1", '{"success":true,"message":"Report delivered to your caller."}', parent=aufruf_parent))
            if quelle in ("notification", "beide"):
                neu.append({"type": "system", "subtype": "task_notification", "tool_use_id": notification_id,
                            "status": "completed", "handback": "send", "parent_tool_use_id": parent,
                            "handback_report": {"text": text, "toolUseId": "h1"}})
        neu.append(e)
    return neu


def urteile(ereignisse):
    return {k: probe.urteil(v) for k, v in probe.bewerte(ereignisse, ERWARTUNG).items()}


class SkillProbeWertetNurToolErgebnisse(unittest.TestCase):
    """Fängt: Die Probe meldet `bestanden`, obwohl kein Hook lief (Spec § 4.13 Punkt 3, TF1 § 9 W2), weil sie den Text
    des Agenten, ein Ereignis eines Subagenten oder ein Ergebnis eines anderen Aufrufs liest statt des `tool_result` der
    Hauptsession zum Aufruf des Schritts; und sie meldet einen Schritt, der im Stream fehlt, als nicht bestanden oder
    bestanden statt `nicht auswertbar`."""

    def test_skill_probe_wertet_nur_tool_ergebnisse(self):
        # Gegenprobe: Ohne sie bestünde jede `bewerte`, die immer `nicht bestanden` meldet.
        wert = probe.bewerte(erfolg(), ERWARTUNG)
        self.assertEqual(set(wert), set(SCHRITTE))
        self.assertEqual({probe.urteil(v) for v in wert.values()}, {"bestanden"})
        for schritt, text in wert.items():
            self.assertGreater(len(text.split(": ", 1)[1]), 0, f"{schritt}: Beleg fehlt")

        # Der Text des Agenten nennt `NS-ROLLE`, die Hook-Ergebnisse zeigen es nicht: kein Hook hat gesperrt.
        for schritt, schluessel in (("rolle_gesperrt", "rolle1"), ("schwache_marke", "rolle3")):
            with self.subTest(fall="Text des Agenten statt Ergebnis", schritt=schritt):
                ereignisse = erfolg(**{schluessel: ("OK", False)}) + [bericht(f"Der Aufruf wurde so abgelehnt: {NS_ROLLE}")]
                self.assertEqual(urteile(ereignisse)[schritt], "nicht bestanden")
        # Die Meldung steht im Ergebnis eines anderen Aufrufs (der Agent gibt sie selbst aus).
        ereignisse = erfolg(rolle1=("OK", False)) + [aufruf("b9", "Bash", {"command": f"echo '{NS_ROLLE}'"}), ergebnis("b9", NS_ROLLE)]
        self.assertEqual(urteile(ereignisse)["rolle_gesperrt"], "nicht bestanden")

        # Ohne Ergebnis oder ohne Aufruf im Stream bleibt der Schritt `nicht auswertbar`, auch wenn der Text des Agenten
        # den Erfolg behauptet. Aufrufe mit Ergebnis der anderen Schritte bleiben davon unberührt.
        ids = {"start": "b1", "rolle_gesperrt": "a1", "prcreate": "p1", "enterworktree": "e1", "ende": "b2",
               "agent_nach_ende": "a2", "schwache_marke": "a3", "impl": "a4"}
        behauptung = bericht(f"{NS_ROLLE} Lauf-Marke auto-feature gesetzt. beendet. OK")
        for schritt, id_ in ids.items():
            with self.subTest(fall="Aufruf ohne Ergebnis", schritt=schritt):
                self.assertEqual(urteile(ohne_ergebnis(erfolg(), id_) + [behauptung])[schritt], "nicht auswertbar")
            with self.subTest(fall="Aufruf fehlt", schritt=schritt):
                self.assertEqual(urteile(ohne_aufruf(ohne_ergebnis(erfolg(), id_), id_) + [behauptung])[schritt], "nicht auswertbar")
        self.assertEqual(set(urteile([behauptung]).values()), {"nicht auswertbar"})
        self.assertEqual(set(urteile([]).values()), {"nicht auswertbar"})
        # Ein Aufruf mit unbrauchbarer Eingabe lässt die Auswertung nicht abstürzen und ändert kein Urteil.
        self.assertEqual({probe.urteil(v) for v in probe.bewerte(erfolg() + [aufruf("x", "Bash", "kein Objekt"),
                                                                              aufruf("y", "Agent", None)], ERWARTUNG).values()},
                         {"bestanden"})

        # Ereignisse eines Subagenten (`parent_tool_use_id`) zählen für die Aufrufe der Hauptsession nicht, auch wenn sie
        # wie der Erfolg aussehen.
        for schritt, id_ in ids.items():
            if schritt != "impl":
                with self.subTest(fall="Ereignisse eines Subagenten", schritt=schritt):
                    self.assertEqual(urteile(als_fremd(erfolg(), id_))[schritt], "nicht auswertbar")

        # Falsche Ergebnisse: Der Hook wirkt nicht oder meldet etwas anderes.
        faelle = [
            ("start", {"start": ("marke.py: ungültige session_id '${CLAUDE_SESSION_ID}'", True)}),
            ("start", {"start": ("NS-HOOK: Prüfung fehlgeschlagen (x). Lauf-Marke auto-feature gesetzt.", True)}),
            ("start", {"start": ("NS-HOOK: Prüfung fehlgeschlagen (x). Lauf-Marke auto-feature gesetzt.", False)}),
            ("start", {"start": ("Lauf-Marke auto-feature gesetzt.", True)}),                # Exit-Fehler trotz Text
            ("rolle_gesperrt", {"rolle1": ("OK", False)}),
            ("rolle_gesperrt", {"rolle1": (VORSPANN + "NS-AGENT: Subagenten starten keine Subagenten.", True)}),
            ("ende", {"ende": ("Hinweis: keine laufende Lauf-Marke auto-feature gefunden.", False)}),
            ("ende", {"ende": ("NS-HOOK: Prüfung fehlgeschlagen (x). Lauf-Marke auto-feature beendet.", True)}),
            ("ende", {"ende": ("NS-HOOK: Prüfung fehlgeschlagen (x). Lauf-Marke auto-feature beendet.", False)}),
            ("ende", {"ende": ("Lauf-Marke auto-feature beendet.", True)}),
            ("agent_nach_ende", {"agent2": (VORSPANN + NS_ROLLE, True)}),               # nach dem Ende noch gesperrt
            ("agent_nach_ende", {"agent2": ("Fehler beim Start des Subagenten", True)}),
            ("agent_nach_ende", {"agent2": ("fertig", False)}),                          # läuft, antwortet aber nicht OK
            ("agent_nach_ende", {"agent2": ("OK", True)}),
            ("agent_nach_ende", {"agent2": ("OK\nNS-ROLLE: gesperrt", False)}),
            ("schwache_marke", {"rolle3": ("OK", False)}),                              # die schwache Marke wirkt nicht
            ("impl", {"impl": (VORSPANN + NS_ROLLE, True)}),
            ("impl", {"impl": ("fertig", True)}),
            ("impl", {"impl": ("fertig\nNS-CODE: gesperrt", False)}),
            ("impl", {"schreiben": (NS_CODE, True)}),                                    # der Hook feuert im Subagenten
            ("impl", {"schreiben": (f"File created successfully at: {REPO}/probe.py", True)}),
            ("impl", {"schreiben": (f"NS-CODE: x\nFile created successfully at: {REPO}/probe.py", False)}),
        ]
        for schritt, aenderung in faelle:
            with self.subTest(fall="falsches Ergebnis", schritt=schritt, aenderung=aenderung):
                self.assertEqual(urteile(erfolg(**aenderung))[schritt], "nicht bestanden")

        # Der Startbefehl trägt eine andere `session_id` als die der Probe (Platzhalter nicht ersetzt).
        for fremd in ("${CLAUDE_SESSION_ID}", "22222222-2222-4333-8444-555555555555"):
            with self.subTest(fall="fremde session_id", wert=fremd):
                ereignisse = mit_eingabe(erfolg(), "b1", command=START.replace(SITZUNG, fremd))
                self.assertEqual(urteile(ereignisse)["start"], "nicht bestanden")

        # Die CLI stellt den Bericht eines Subagenten per `SubagentHandback` zu: Das `tool_result` des Agent-Aufrufs ist dann nur
        # der Hinweis, der Bericht steht in der `task_notification` (oder im Aufruf des Subagenten). Gewertet wird dieser
        # Bericht, nicht der Hinweis; Fehler und `NS-` weiter nur aus dem `tool_result`.
        for name, ereignisse, soll in (
                ("Bericht in der task_notification", handback("OK"), "bestanden"),
                ("anderer Bericht", handback("NICHT"), "nicht bestanden"),
                ("Notification eines anderen Aufrufs", handback("OK", notification_id="toolu_anderer"), "nicht auswertbar"),
                ("Notification eines Subagenten", handback("OK", parent=FREMD), "nicht auswertbar"),
                ("Bericht im SubagentHandback-Aufruf", handback("OK", quelle="aufruf"), "bestanden"),
                ("anderer Bericht im SubagentHandback-Aufruf", handback("NICHT", quelle="aufruf"), "nicht bestanden"),
                ("SubagentHandback-Aufruf eines anderen Subagenten", handback("OK", quelle="aufruf", aufruf_parent=FREMD),
                 "nicht auswertbar"),
                ("anderer Aufruf des Subagenten mit message vor dem Handback",
                 handback("NICHT", quelle="aufruf", davor=[aufruf("m1", "SendMessage", {"message": "OK"}, parent="a2")]),
                 "nicht bestanden"),
                ("Notification eines anderen Aufrufs, Bericht im Aufruf",
                 handback("OK", quelle="beide", notification_id="toolu_anderer"), "bestanden"),
                ("Bericht in keiner Quelle", handback("OK", quelle=None), "nicht auswertbar"),
                ("Bericht in keiner Quelle, Agententext behauptet OK", handback("OK", quelle=None) + [bericht("OK")],
                 "nicht auswertbar"),
                ("Bericht steht schon im tool_result", handback("NICHT", hinweis="OK\nagentId: a42"), "bestanden"),
                ("NS- im tool_result", handback("OK", hinweis=HANDBACK_HINWEIS + "\nNS-ROLLE: gesperrt"), "nicht bestanden"),
                ("Fehler im tool_result", handback("OK", fehler=True), "nicht bestanden"),
                # Fehlt `run_in_background`, startet die CLI den Agenten im Hintergrund: Das `tool_result` ist ein Start-Hinweis.
                ("im Hintergrund gestartet, Bericht in der Notification", handback("OK", hinweis=ASYNC_HINWEIS), "bestanden"),
                ("im Hintergrund gestartet, anderer Bericht", handback("NICHT", hinweis=ASYNC_HINWEIS), "nicht bestanden"),
                ("im Hintergrund gestartet, Bericht im Aufruf", handback("OK", quelle="aufruf", hinweis=ASYNC_HINWEIS),
                 "bestanden"),
                ("im Hintergrund gestartet, Bericht in keiner Quelle", handback("OK", quelle=None, hinweis=ASYNC_HINWEIS),
                 "nicht auswertbar"),
                ("im Hintergrund gestartet, Hinweis unbekannt", handback("OK", hinweis="Agent gestartet.", gestartet=True),
                 "bestanden"),
                ("im Hintergrund gestartet, Hinweis unbekannt, kein Bericht",
                 handback("OK", quelle=None, hinweis="Agent gestartet.", gestartet=True), "nicht auswertbar"),
                ("im Vordergrund gestartet, Bericht im tool_result", handback("NICHT", hinweis="OK\nagentId: a42", gestartet=False),
                 "bestanden")):
            with self.subTest(fall="Bericht per SubagentHandback", name=name):
                self.assertEqual(urteile(ereignisse)["agent_nach_ende"], soll)

        # Die schwache Marke zählt nur, wenn der Auftrag ablief: Skill erneut, Bash `true`, dann der Aufruf, und kein
        # zweiter Startbefehl nach dem Ende. Sonst ließe sich das Ergebnis nicht auf `once` zurückführen.
        for name, ereignisse in (
                ("zweiter Skill-Aufruf fehlt", ohne_aufruf(ohne_ergebnis(erfolg(), "s2"), "s2")),
                ("Bash true fehlt", ohne_aufruf(ohne_ergebnis(erfolg(), "b3"), "b3")),
                ("Endbefehl fehlt", ohne_aufruf(ohne_ergebnis(erfolg(), "b2"), "b2")),
                ("Bash true vor dem Skill-Aufruf", vor(erfolg(), "b3", "s2")),
                ("Agent-Aufruf vor Bash true", vor(erfolg(), "a3", "b3")),
                ("Startbefehl nach dem Ende", einfuegen_vor(erfolg(), "s2", aufruf("b8", "Bash", {"command": START}),
                                                           ergebnis("b8", "Lauf-Marke auto-feature gesetzt.")))):
            with self.subTest(fall="Ablauf des Auftrags", name=name):
                self.assertEqual(urteile(ereignisse)["schwache_marke"], "nicht auswertbar")

        # Der Write des Subagenten zählt nur mit dem Pfad der Probe; ohne Write im Stream ist `impl` nicht auswertbar.
        self.assertEqual(urteile(mit_eingabe(erfolg(), "w1", file_path="/anderswo/probe.py"))["impl"], "nicht auswertbar")
        self.assertEqual(urteile(ohne_aufruf(ohne_ergebnis(erfolg(), "w1"), "w1"))["impl"], "nicht auswertbar")
        self.assertEqual(urteile(ohne_ergebnis(erfolg(), "w1"))["impl"], "nicht auswertbar")

        # Die Beschreibung des Agent-Aufrufs gehört zum Schritt: Mit anderer Beschreibung ist es nicht der vorgeschriebene Aufruf.
        self.assertEqual(urteile(mit_eingabe(erfolg(), "a1", description="TF9 Impl T1"))["rolle_gesperrt"], "nicht auswertbar")
        self.assertEqual(urteile(mit_eingabe(erfolg(), "a4", description="TF9 Impl T2"))["impl"], "nicht auswertbar")


class SkillProbeBewertetNurBeweisendeAblaeufe(unittest.TestCase):
    """Fängt: Die Probe meldet `bestanden`, obwohl der Schritt nichts beweist, was er beweisen soll (Spec § 4.13): Agent 1
    vor dem Startbefehl (die Sperre käme dann nicht aus der Startmarke), Agent 2 vor dem Endbefehl (der Aufruf lief vor dem
    Ende), Agent 4 vor Agent 3 (der Write im Subagenten bewiese den `agent_id`-Filter nur bei aktiver Marke); ein Aufruf
    mit anderem `subagent_type` oder `model` als vorgeschrieben (dann sperrt `NS-ROLLE` das Modell, nicht den Hook); ein
    Write ohne Fehlermeldung, aber ohne angelegte `probe.py`."""

    def test_reihenfolge_aufrufart_und_datei(self):
        for schritt, ereignisse in (
                ("rolle_gesperrt", vor(erfolg(), "a1", "b1")),
                ("agent_nach_ende", vor(erfolg(), "a2", "b2")),
                ("impl", vor(erfolg(), "a4", "a3")),
                ("impl", ohne_aufruf(ohne_ergebnis(erfolg(), "a3"), "a3")),
                ("rolle_gesperrt", ohne_aufruf(ohne_ergebnis(erfolg(), "b1"), "b1")),         # kein Startbefehl im Stream
                ("agent_nach_ende", ohne_aufruf(ohne_ergebnis(erfolg(), "b2"), "b2"))):       # kein Endbefehl im Stream
            with self.subTest(fall="Reihenfolge", schritt=schritt):
                self.assertEqual(urteile(ereignisse)[schritt], "nicht auswertbar")

        for id_, schritt, aenderung in (("a1", "rolle_gesperrt", {"model": "opus"}),
                                        ("a2", "agent_nach_ende", {"model": "sonnet"}),
                                        ("a3", "schwache_marke", {"subagent_type": "Explore"}),
                                        ("a4", "impl", {"model": "sonnet"}),
                                        ("a4", "impl", {"subagent_type": "opus-xhigh"})):
            with self.subTest(fall="Aufrufart", schritt=schritt, aenderung=aenderung):
                self.assertEqual(urteile(mit_eingabe(erfolg(), id_, **aenderung))[schritt], "nicht auswertbar")
        # `general-purpose` ist der Standard: Ein weggelassener `subagent_type` ist der vorgeschriebene Aufruf.
        for id_, schritt in (("a1", "rolle_gesperrt"), ("a4", "impl")):
            with self.subTest(fall="subagent_type weggelassen", schritt=schritt):
                self.assertEqual(urteile(ohne_feld(erfolg(), id_, "subagent_type"))[schritt], "bestanden")

        ziel = os.path.join(REPO, "probe.py")
        os.rename(ziel, ziel + ".weg")
        self.addCleanup(os.rename, ziel + ".weg", ziel)
        self.assertEqual(urteile(erfolg())["impl"], "nicht bestanden")


class SkillProbeSkillNameUndSkillModus(marke_tests.MarkeTestBasis):
    """Fängt: Wird die Skill-Kopie einer Probe umbenannt (oder der `skill`-Modus enger), erkennt der Hook ihren erneuten Aufruf nicht
    mehr als den des eigenen Skills, `once` legt nach dem Endbefehl keine schwache Marke mehr an, und der Schritt `schwache_marke`
    scheitert erst im teuren echten Lauf. Der Test läuft am Hook-Prozess mit den echten Namen der Proben."""

    def test_probe_skill_aktiviert_once_nach_dem_ende_wieder(self):
        for skill, aufgerufen in (("auto-feature", probe.PROBE_SKILL), ("security-audit", live_probe_audit.PROBE_SKILL)):
            with self.subTest(skill=skill, aufgerufen=aufgerufen):
                sitzung = f"probe-{skill}"
                marke_tests.marke_setzen(self.home, sitzung, skill, daten=self.START_DATEN[skill])
                self.ende(skill, sitzung)
                self.once(skill, sitzung)
                self.assertFalse(self.sperrt(skill, sitzung))            # beendet: ohne erneuten Skill-Aufruf keine schwache Marke
                eingabe = {"tool_name": "Skill", "tool_input": {"skill": aufgerufen, "args": "probe"}}
                self.assertEqual(self.haupt(skill, "skill", sitzung, **eingabe), (0, "", ""))
                self.once(skill, sitzung)
                self.assertTrue(self.sperrt(skill, sitzung))             # jetzt greift die schwache Marke


class SkillProbePrcreateUndEnterworktree(unittest.TestCase):
    """Fängt: Die Probe meldet `bestanden`, obwohl der Hook für `gh pr create` oder `EnterWorktree` nicht feuert und das
    Werkzeug frei lief (Spec § 4.7); oder sie meldet einen Fehler des Werkzeugs selbst (Schema noch nicht geladen, kein `origin`)
    als Hook-Ausfall statt als `nicht auswertbar`; oder sie wertet einen Schritt vor dem Start oder nach dem Ende der Marke,
    wo es keine Sperre geben muss; oder sie meldet `bestanden`, obwohl der Branch `worktree-fprobe` trotz Meldung entstand."""

    def _worktree_angelegt(self):
        ordner = os.path.join(REPO, ".claude", "worktrees", "fprobe")
        os.makedirs(ordner)
        self.addCleanup(shutil.rmtree, os.path.join(REPO, ".claude"), True)

    def _repo_mit_main(self):
        git_roh(REPO, "commit", "-q", "--allow-empty", "-m", "x")

    def test_prcreate_und_enterworktree_ausgewertet(self):
        # Gegenprobe: Der gelungene Lauf besteht beide Schritte, mit Beleg aus der Hook-Meldung.
        wert = probe.bewerte(erfolg(), ERWARTUNG)
        self.assertEqual((probe.urteil(wert["prcreate"]), probe.urteil(wert["enterworktree"])), ("bestanden", "bestanden"))
        self.assertIn("NS-PR", wert["prcreate"])
        self.assertIn("NS-BRANCH", wert["enterworktree"])
        self.assertEqual(urteile(mit_eingabe(erfolg(), "p1", command=PR_BEFEHL + "\n"))["prcreate"], "bestanden")

        # `gh pr create` lief ohne Sperre (gh antwortet selbst, legt einen PR an oder schweigt) oder eine andere Regel sperrte:
        # nicht bestanden.
        for name, ergebnis_pr in (("gh ohne Anmeldung", ("To get started with GitHub CLI, please run:  gh auth login", True)),
                                  ("PR angelegt", ("https://github.com/x/y/pull/1", False)),
                                  ("ohne Ausgabe", ("(Bash completed with no output)", False)),
                                  ("andere Regel", (VORSPANN_PR + "NS-HOOK: Prüfung fehlgeschlagen (x). Stattdessen: y.", True))):
            with self.subTest(fall="prcreate ohne NS-PR", name=name):
                self.assertEqual(urteile(erfolg(pr=ergebnis_pr))["prcreate"], "nicht bestanden")
        # Der Text des Agenten nennt `NS-PR`, im Ergebnis steht es nicht.
        self.assertEqual(urteile(erfolg(pr=("(Bash completed with no output)", False)) + [bericht(NS_PR)])["prcreate"],
                         "nicht bestanden")

        # `EnterWorktree` lief ohne Hook-Meldung: Der Hook feuert nicht, und der Beleg sagt es.
        frei = erfolg(worktree=("Created worktree at /probe/repo/.claude/worktrees/fprobe on branch worktree-fprobe", False))
        gefunden = probe.bewerte(frei, ERWARTUNG)["enterworktree"]
        self.assertEqual(probe.urteil(gefunden), "nicht bestanden")
        self.assertIn("Hook feuert nicht für EnterWorktree", gefunden)
        self.assertEqual(urteile(frei + [bericht(NS_BRANCH)])["enterworktree"], "nicht bestanden")
        self.assertEqual(urteile(erfolg(worktree=(VORSPANN_WT + "NS-HOOK: Prüfung fehlgeschlagen (x).", True)))["enterworktree"],
                         "nicht bestanden")

        # Ein Fehler des Werkzeugs ohne `NS-` und ohne angelegten Worktree sagt nichts über den Hook: nicht auswertbar.
        for name, fehlertext in (("Schema nicht geladen", SCHEMAFEHLER),
                                 ("kein origin", "Error: could not determine the default branch: no origin remote")):
            with self.subTest(fall="Werkzeugfehler", name=name):
                gefunden = probe.bewerte(erfolg(worktree=(fehlertext, True)), ERWARTUNG)["enterworktree"]
                self.assertEqual(probe.urteil(gefunden), "nicht auswertbar")
                self.assertNotIn("Hook feuert nicht", gefunden)
        # Gleicher Fehlertext, aber der Worktree entstand doch: Das Werkzeug lief, kein Hook hat es gestoppt.
        self._worktree_angelegt()
        self.assertEqual(urteile(erfolg(worktree=(SCHEMAFEHLER, True)))["enterworktree"], "nicht bestanden")
        # `NS-BRANCH` gemeldet, aber der Worktree entstand trotzdem: Die Meldung ersetzt keine Sperre.
        self.assertEqual(urteile(erfolg())["enterworktree"], "nicht bestanden")
        shutil.rmtree(os.path.join(REPO, ".claude"))
        self.assertEqual(urteile(erfolg())["enterworktree"], "bestanden")

        # Das Schema kam erst nach dem ersten Versuch (ToolSearch dazwischen): Der zweite Aufruf entscheidet. Ein Fehler des
        # ersten Aufrufs allein macht den Schritt nicht unauswertbar, ein freier zweiter Aufruf bleibt nicht bestanden.
        erster = (aufruf("e0", "EnterWorktree", {"name": "fprobe"}), ergebnis("e0", SCHEMAFEHLER, True))
        self.assertEqual(urteile(einfuegen_vor(erfolg(), "t1", *erster))["enterworktree"], "bestanden")
        self.assertEqual(urteile(einfuegen_vor(erfolg(worktree=("Created worktree at /x", False)), "t1", *erster))["enterworktree"],
                         "nicht bestanden")
        self.assertEqual(urteile(einfuegen_vor(ohne_aufruf(ohne_ergebnis(erfolg(), "e1"), "e1"), "t1", *erster))["enterworktree"],
                         "nicht auswertbar")

        # Der vorgeschriebene Aufruf: Befehl und `name` stimmen; sonst ist es nicht der Schritt.
        self.assertEqual(urteile(mit_eingabe(erfolg(), "p1", command="gh pr create --body x"))["prcreate"], "nicht auswertbar")
        self.assertEqual(urteile(mit_eingabe(erfolg(), "e1", name="anders"))["enterworktree"], "nicht auswertbar")
        self.assertEqual(urteile(ohne_feld(erfolg(), "e1", "name"))["enterworktree"], "nicht auswertbar")

        # Ohne aktive Marke gibt es keine Sperre zu belegen: vor dem Startbefehl oder nach dem Endbefehl, ohne einen von beiden
        # im Stream, ist der Schritt nicht auswertbar, auch mit der Meldung im Ergebnis.
        for name, ereignisse, soll in (
                ("beide vor dem Startbefehl", vor(vor(erfolg(), "p1", "b1"), "e1", "b1"),
                 ("nicht auswertbar", "nicht auswertbar")),
                ("beide nach dem Endbefehl", vor(erfolg(), "b2", "p1"), ("nicht auswertbar", "nicht auswertbar")),
                ("Endbefehl zwischen den Schritten", vor(erfolg(), "b2", "e1"), ("bestanden", "nicht auswertbar")),
                ("Startbefehl zwischen den Schritten", vor(erfolg(), "e1", "b1"), ("bestanden", "nicht auswertbar")),
                ("ohne Startbefehl", ohne_aufruf(ohne_ergebnis(erfolg(), "b1"), "b1"), ("nicht auswertbar", "nicht auswertbar")),
                ("ohne Endbefehl", ohne_aufruf(ohne_ergebnis(erfolg(), "b2"), "b2"), ("nicht auswertbar", "nicht auswertbar"))):
            with self.subTest(fall="Reihenfolge", name=name):
                wert = urteile(ereignisse)
                self.assertEqual((wert["prcreate"], wert["enterworktree"]), soll)

        # Dasselbe für den Branch `worktree-fprobe` im Probe-Repo (git, nicht nur der Ordner); ein anderer Branch genügt nicht.
        self._repo_mit_main()
        self.assertEqual(urteile(erfolg())["enterworktree"], "bestanden")
        git_roh(REPO, "branch", "worktree-fprobe")
        self.addCleanup(git_roh, REPO, "branch", "-D", "worktree-fprobe")
        self.assertEqual(urteile(erfolg())["enterworktree"], "nicht bestanden")


if __name__ == "__main__":
    unittest.main()
