"""TF4-D3: Jeder Befehl und jedes Lesen, das `security-audit` seiner Hauptsession und seinen Prüfern vorschreibt, geht durch die
Audit-Hooks (Spec § 4.3, § 4.4, § 5; Muster `test_briefing_befehle.py` und `test_hauptsession_befehle.py`).

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'

Der Test liest `security-audit/SKILL.md` und alle `security-audit/references/*.md` und sammelt:
- jede Befehlszeile jedes Codeblocks ohne Sprache (ein Heredoc zählt als ein Stück; `text`-Blöcke der Briefing-Vorlagen
  zählen nur mit ihren inneren Codeblöcken, `json`-Blöcke gar nicht),
- jeden Inline-Code, der `python3`, `ls`, `marke.py` oder `agent-stats.py` nennt.
Jedes Stück braucht in `EINSTUFUNG` einen Eintrag (Schlüssel = Wortlaut ohne Backticks):
- `haupt(...)`: Befehl der Hauptsession, läuft durch `hauptsession.py security-audit audit-bash` (mit `dynamisch` und ohne);
  `haupt_dyn(...)`: nur mit `dynamisch` vorgeschrieben (nur mit dieser Marke geprüft); `pruefer(...)`: Befehl eines Prüfers, läuft durch
  `subagent.py bash` (mit `agent_id`); `nicht(<Grund>)`: Formangabe, Dateiname oder Name eines Programms, kein Aufruf.
- Platzhalter `<…>` ersetzt der Test durch Beispielwerte (`BEISPIELE`), `${CLAUDE_SKILL_DIR}` und `<SKILL_DIR>` durch den
  Fixture-Skill-Ordner, `${CLAUDE_SESSION_ID}` und `$ARGUMENTS` wie Claude Code im Skilltext. Optionale Teile `[…]` laufen einmal
  weggelassen (mit und ohne `dynamisch`) und einmal alle gesetzt (nur mit `dynamisch`: `--dynamisch` ist nur dort frei).
- Erwartet ist je Stück Exit 0 ohne Ausgabe, ohne Mock, als Kindprozess unter `/usr/bin/python3`.
Ein neuer Befehl im Text ohne Eintrag macht den Test rot, bevor ein Hook ihn im Lauf blockt; ein Eintrag, den der Sammler im Text
nicht findet, ebenfalls (sonst prüfte der Test still weniger). Die Sonden belegen, dass die Fixtures die Hooks wirklich einschalten:
ohne sie wäre „frei“ auch das Ergebnis einer Marke, die der Hook nicht findet.

Dazu das vorgeschriebene Lesen: Read jeder `references/*.md` vor `setze` (Arbeitskopie und Ausgabe noch `null`) und danach, Read, Grep
und Glob der Arbeitskopie, je durch `hauptsession.py security-audit audit-lesen` und `subagent.py lesen`; die Subagenten lesen
die `references/`-Dateien, die Briefings und `SKILL.md` ihnen nennen (`pruefpunkte-web.md`, `pruefpunkte-ki.md`, mit `dynamisch`
`dynamisch.md`). Und die Stellen, an denen Start-, Setze- und Endbefehl stehen müssen (Spec § 4.1, § 4.2, § 4.6).
"""
from __future__ import annotations

import collections
import glob
import itertools
import os
import re
import shutil
import tempfile
import unittest

from hooktest_hilfe import marke_setzen, starte_marke
from test_audit_hauptsession import SITZUNG, SKRIPTE
from test_audit_subagent import SubagentBasis

WURZEL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
AUDIT = os.path.join(WURZEL, "security-audit")
SKILL_MD = os.path.join(AUDIT, "SKILL.md")
REFERENZEN = os.path.join(AUDIT, "references")

HAUPT, HAUPT_DYN, PRUEFER, NICHT = "haupt", "haupt-dynamisch", "pruefer", "nicht"
Eintrag = collections.namedtuple("Eintrag", "art text ersetze schwach")


def haupt(ersetze=None, schwach=False):
    return Eintrag(HAUPT, None, ersetze, schwach)


def haupt_dyn(ersetze=None):
    return Eintrag(HAUPT_DYN, None, ersetze, False)


def pruefer(ersetze=None):
    return Eintrag(PRUEFER, None, ersetze, False)


def nicht(grund):
    return Eintrag(NICHT, grund, None, False)


MARKE = '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py"'
START = MARKE + " start security-audit ${CLAUDE_SESSION_ID} <<'NS_ARGUMENTE'\n${CLAUDE_SKILL_DIR}\n$ARGUMENTS\nNS_ARGUMENTE"
SETZE_AUSGABE = MARKE + " setze security-audit ${CLAUDE_SESSION_ID} ausgabe '<ausgabe_ordner>'"
SETZE_KOPIE = MARKE + " setze security-audit ${CLAUDE_SESSION_ID} arbeitskopie '<arbeitskopie>'"
ENDE = MARKE + " ende security-audit ${CLAUDE_SESSION_ID}"

AUFRUF = "python3 -I ${CLAUDE_SKILL_DIR}/scripts/"
PRUEFER_AUFRUF = "python3 -I <SKILL_DIR>/scripts/"
STAT = "python3 ~/.claude/skills/auto-feature/scripts/agent-stats.py"
PFAD_URL = {"<pfad>": "api/x"}                 # in den Prüfer-Aufrufen `<pfad>` der URL, sonst ein Ordner

EINSTUFUNG: dict = {
    # --- Start, Nachträge und Ende der Lauf-Marke (Spec § 4.1, § 4.2, § 4.6) ---
    # Start und Ende laufen auch unter der schwachen Marke (`once`, ohne Daten): Dort steht jeder Skill vor seinem Start, und der
    # Ausweg muss frei bleiben.
    START: haupt(schwach=True),
    SETZE_AUSGABE: haupt(),
    SETZE_KOPIE: haupt(),
    ENDE: haupt(schwach=True),

    # --- Grundregeln: Formangaben und Namen ---
    "python3 -I ${CLAUDE_SKILL_DIR}/scripts/<skript>.py <unterbefehl> …": nicht(
        "Formangabe der Grundregel 8 mit Platzhaltern; die konkreten Aufrufe stehen als Codeblöcke im Ablauf"),
    STAT + " …": nicht("Formangabe der Grundregel 8; die konkreten `add`-Zeilen stehen in Schritt 9"),
    "agent-stats.py": nicht("Dateiname in der Prosa, kein Aufruf"),
    "ls": nicht("Name des Programms in der Aufzählung „Bash sonst nur für …“, kein Aufruf"),

    # --- Ablauf (Hauptsession): Kontext bis Docker ---
    AUFRUF + "bericht.py kontext [--teilpfad '<teilpfad>'] [--repo-konfig-geprueft] [--dynamisch]": haupt(),
    AUFRUF + "poc.py neu": haupt(),
    AUFRUF + "poc.py vorbereiten --lauf <id> --repo <wurzel> --sha <sha>": haupt(),
    AUFRUF + "lieferkette.py secrets --lauf <id> --repo <wurzel> --quelle <arbeitskopie> --sha <sha>": haupt(),
    AUFRUF + "lieferkette.py abhaengigkeiten --lauf <id> --quelle <arbeitskopie>": haupt(),
    AUFRUF + "lieferkette.py lieferkette --lauf <id> --quelle <arbeitskopie>": haupt(),
    AUFRUF + "ki.py erkennen --lauf <id> --quelle <arbeitskopie>": haupt(),
    "ls <zustand>/lieferkette/geschwaerzt": haupt(),
    AUFRUF + "poc.py pruefen": haupt(),
    AUFRUF + "poc.py bauen --lauf <id> [--node 22] [--build-befehl '<befehl>']": haupt(),
    AUFRUF + "poc.py starten --lauf <id> --rolle p1 --start-befehl '<befehl>' --port <port> [--env 'K=V'] "
             "[--dienst postgres] [--seed '<befehl>'] [--modell-mock openai,anthropic]": haupt(),

    # --- Pentest-Agent (Schritt 4b, nur mit `dynamisch`) ---
    AUFRUF + "pentest.py starten --lauf <id> --auftrag <ausgabe_ordner>/<basisname>-dynamisch/pentest-auftrag.json "
             "--repo <wurzel> [--staging-folgt]": haupt_dyn(),
    AUFRUF + "pentest.py warten --lauf <id> [--sekunden <n>]": haupt_dyn(),
    AUFRUF + "pentest.py stoppen --lauf <id>": haupt_dyn(),
    AUFRUF + "pentest.py kandidaten --lauf <id>": haupt_dyn(),
    AUFRUF + "poc.py neustart --lauf <id> --rolle p1": haupt(),
    AUFRUF + "pentest.py starten --lauf <id> --auftrag <ausgabe_ordner>/<basisname>-dynamisch/pentest-auftrag.json "
             "--repo <wurzel> --ziel <host>": haupt_dyn(),
    AUFRUF + "pentest.py warten --lauf <id> --staging [--sekunden <n>]": haupt_dyn(),
    AUFRUF + "pentest.py stoppen --lauf <id> --staging": haupt_dyn(),
    AUFRUF + "pentest.py kandidaten --lauf <id> --staging": haupt_dyn(),

    # --- Prüfer-Aufrufe, die SKILL.md in Schritt 6 nennt (das Briefing schreibt sie dem Prüfer vor) ---
    AUFRUF + "poc.py modell --lauf <id> --rolle <rolle> --antworten-datei <datei>": pruefer(),
    AUFRUF + "poc.py modell --lauf <id> --rolle <rolle> --protokoll --suche <marker>": pruefer(),

    # --- Injection-Replay (Schritt 6b, nur mit `dynamisch`) ---
    AUFRUF + "replay.py starten --lauf <id> --auftrag <ausgabe_ordner>/<basisname>-dynamisch/replay-auftrag.json "
             "--repo <wurzel>": haupt_dyn(),
    AUFRUF + "replay.py warten --lauf <id> [--sekunden <n>]": haupt_dyn(),
    AUFRUF + "replay.py stoppen --lauf <id>": haupt_dyn(),

    # --- Bericht, Aufräumen, Statistik, Schlussmeldung ---
    AUFRUF + "bericht.py rendern <ausgabe_ordner>/<basisname>.json": haupt(),
    AUFRUF + "kundenbericht.py erstellen --json <ausgabe_ordner>/<basisname>.json": haupt(),
    AUFRUF + "poc.py aufraeumen --lauf <id>": haupt(),
    AUFRUF + "poc.py auflisten": haupt(),
    STAT + " add <agent_stats_datei> --rolle \"Audit-Review <fläche>\" --typ opus-xhigh --tokens <subagent_tokens> "
           "--dauer <duration_ms> --tool-uses <n> --kopf \"Repo: <repo>\" --kopf \"Lauf: security-audit <datum>\"": haupt(),
    STAT + " add <agent_stats_datei> --rolle \"Injection-Replay <befund> (Token ohne Cache-Lesen)\" --typ claude-cli --modell sonnet "
           "--tokens <tokens> --dauer <dauer_ms> --tool-uses <versuche>": haupt_dyn(),
    STAT + " add <agent_stats_datei> --rolle \"Pentest-Agent Docker\" --typ claude-cli --modell sonnet --tokens <tokens_agent> "
           "--dauer <dauer_ms> --tool-uses <requests> --kopf \"Pentest-Agent: tokens = Summe der Sitzung (Eingabe, Ausgabe, "
           "Cache-Schreiben; ohne Cache-Lesen), tool-uses = Requests an die Testinstanz\"": haupt_dyn(),
    STAT + " add <agent_stats_datei> --rolle \"Pentest-Agent Staging\" --typ claude-cli --modell sonnet --tokens <tokens_agent> "
           "--dauer <dauer_ms> --tool-uses <requests> --kopf \"Pentest-Agent Staging: tokens = Summe der Sitzung (Eingabe, "
           "Ausgabe, Cache-Schreiben; ohne Cache-Lesen), tool-uses = Requests an die Staging-Umgebung\"": haupt_dyn(),
    AUFRUF + "bericht.py repo --repo <pfad>": haupt(),

    # --- Prüfer-Aufrufe der Briefing-Vorlage (Abschnitt „Prüfer“ in `agenten-briefings.md`) ---
    PRUEFER_AUFRUF + "poc.py anfrage --lauf <LAUF> --rolle <ROLLE> --methode GET --pfad '/<pfad>?<query>' "
                     "--header 'Authorization: Bearer <token>'": pruefer(PFAD_URL),
    PRUEFER_AUFRUF + "poc.py anfrage --lauf <LAUF> --rolle <ROLLE> --methode GET "
                     "--pfad '/api/items?q=a%27%20OR%20%271%27%3D%271' --header 'Authorization: Bearer <token>'": pruefer(),
    PRUEFER_AUFRUF + "poc.py anfrage --lauf <LAUF> --rolle <ROLLE> --methode GET "
                     "--pfad '/api/preview?url=http%3A%2F%2F127.0.0.1%3A<PORT>%2Fstatus' "
                     "--header 'Authorization: Bearer <token>'": pruefer(),
    PRUEFER_AUFRUF + "poc.py anfrage --lauf <LAUF> --rolle <ROLLE> --methode POST --pfad '/<pfad>' "
                     "--header 'Content-Type: application/json' --daten-datei <DATEIORDNER>/daten-<ROLLE>-1.json": pruefer(PFAD_URL),
    PRUEFER_AUFRUF + "poc.py ausfuehren --lauf <LAUF> --rolle <ROLLE> -- node -e '<skript>'": pruefer(),
    PRUEFER_AUFRUF + "poc.py ausfuehren --lauf <LAUF> --rolle <ROLLE> -- sh -c '<befehl mit Pipe>'": pruefer(),
    PRUEFER_AUFRUF + "poc.py neustart --lauf <LAUF> --rolle <ROLLE>": pruefer(),
    PRUEFER_AUFRUF + "poc.py modell --lauf <LAUF> --rolle <ROLLE> --antworten-datei <DATEIORDNER>/modell-<ROLLE>-1.json": pruefer(),
    PRUEFER_AUFRUF + "poc.py modell --lauf <LAUF> --rolle <ROLLE> --protokoll --suche POCMARKER-<ROLLE>-<hex>": pruefer(),

    # --- `references/bericht-format.md` und `references/dynamisch.md` ---
    PRUEFER_AUFRUF + "bericht.py rendern <ausgabe_ordner>/<basisname>.json": haupt(),
    PRUEFER_AUFRUF + "poc.py modell --lauf <LAUF> --rolle <ROLLE> --sichern --suche <MARKER> "
                     "--mitschnitt-datei <DATEIORDNER>/mitschnitt-<LAUF>-<BEFUND>.json": pruefer(),
}

# Abschnitte (`## …`) der Briefing-Dateien, in denen ein Prüfer oder Reviewer liest: Dort ist ein Stück nur als Prüfer-Befehl
# oder gar nicht ein Befehl (ein Reviewer hat kein Bash, ein Prüfer nur `poc.py`), nie ein Hauptsession-Befehl: Die Hauptsession
# dürfte ihn, der Subagent nicht, und der Test bliebe grün.
PRUEFER_ABSCHNITT = re.compile(r"Prüfer|.*\(Prüfer\)")
REVIEWER_ABSCHNITT = re.compile(r"Reviewer")

BEFEHLSWORT = re.compile(r"(?<![\w./-])(?:python3|ls)(?![\w-])|marke\.py|agent-stats\.py")
ZAUN = re.compile(r"^[ \t]*(`{3,})(.*)$")
INLINE = re.compile(r"`([^`\n]+)`")
UEBERSCHRIFT = re.compile(r"^## (.+?)\s*$")
OPTIONAL = re.compile(r" ?\[([^\[\]]*)\]")
PLATZHALTER = re.compile(r"<([A-Za-zÄÖÜäöüß][^<>\n]*)>")
HEREDOC = re.compile(r"<<'(\w+)'")
TILDEN_ZAUN = re.compile(r"^[ \t]*~{3,}")
# Sprachen der Codeblöcke in SKILL.md und references/: Befehle (leer, bash, sh), Briefing-Vorlage (text) und Daten ohne Befehle (json).
# Jede andere Sprache scheitert laut: Ein Block, dessen Befehle der Sammler nicht läse, bliebe sonst unbemerkt ungeprüft.
BEFEHL_SPRACHEN, VORLAGE_SPRACHE, DATEN_SPRACHEN = ("", "bash", "sh"), "text", ("json",)


def _zerlege(zeilen: list) -> list:
    """Zeilen und Codeblöcke (Zaun aus mindestens drei Backticks, ein längerer Zaun schließt nur mit mindestens so vielen) als
    `("zeile", text)` und `("block", sprache, inhaltszeilen)`; ein nicht geschlossener Block und ein `~~~`-Zaun scheitern laut."""
    teile, i = [], 0
    while i < len(zeilen):
        zaun = ZAUN.match(zeilen[i])
        assert not TILDEN_ZAUN.match(zeilen[i]), f"~~~-Zaun: der Sammler erkennt nur Zäune aus Backticks ({zeilen[i]!r})"
        if not zaun:
            teile.append(("zeile", zeilen[i]))
            i += 1
            continue
        ende = re.compile(r"^[ \t]*`{%d,}[ \t]*$" % len(zaun.group(1)))
        inhalt, i = [], i + 1
        while i < len(zeilen) and not ende.match(zeilen[i]):
            inhalt.append(zeilen[i])
            i += 1
        assert i < len(zeilen), "Codeblock nicht geschlossen: der Sammler verlöre alles dahinter"
        i += 1
        teile.append(("block", zaun.group(2).strip(), inhalt))
    return teile


def _einheiten(inhalt: list) -> list:
    """Befehlsstücke eines Codeblocks: jede nicht leere Zeile, ein Heredoc samt Datenzeilen und Begrenzer als ein Stück."""
    stuecke, offen = [], None
    for roh in inhalt:
        zeile = roh.strip()
        if offen is not None:
            offen[0].append(zeile)
            if zeile == offen[1]:
                stuecke.append("\n".join(offen[0]))
                offen = None
        elif zeile:
            heredoc = HEREDOC.search(zeile)
            if heredoc:
                offen = ([zeile], heredoc.group(1))
            else:
                stuecke.append(zeile)
    assert offen is None, "Heredoc ohne Begrenzer"
    return stuecke


def stuecke(text: str) -> list:
    """Alle Befehlsstücke eines Textes als `(stueck, abschnitt)`; `abschnitt` ist die letzte `## `-Überschrift davor."""
    gefunden, abschnitt = [], ""

    def block(sprache: str, inhalt: list):
        if sprache in BEFEHL_SPRACHEN:
            gefunden.extend((s, abschnitt) for s in _einheiten(inhalt))
        elif sprache == VORLAGE_SPRACHE:              # Briefing-Vorlage: nur die inneren Codeblöcke sind Befehle
            for teil in _zerlege(inhalt):
                if teil[0] == "block":
                    block(teil[1], teil[2])
        else:
            assert sprache in DATEN_SPRACHEN, (f"Codeblock mit unbekannter Sprache {sprache!r} im Abschnitt {abschnitt!r}: "
                                               "der Sammler läse seine Befehle nicht; die Sprache einstufen (BEFEHL_SPRACHEN/DATEN_SPRACHEN)")

    for teil in _zerlege(text.split("\n")):
        if teil[0] == "block":
            block(teil[1], teil[2])
            continue
        ueberschrift = UEBERSCHRIFT.match(teil[1])
        if ueberschrift:
            abschnitt = ueberschrift.group(1)
        for inline in INLINE.findall(teil[1]):
            if BEFEHLSWORT.search(inline):
                gefunden.append((inline.strip(), abschnitt))
    return gefunden


def lies(pfad: str) -> str:
    with open(pfad, encoding="utf-8") as datei:
        return datei.read()


def quellen() -> list:
    """Liste `(name, text)`: `SKILL.md` und jede Datei in `references/`."""
    dateien = [SKILL_MD] + sorted(glob.glob(os.path.join(REFERENZEN, "*.md")))
    return [(os.path.relpath(pfad, AUDIT), lies(pfad)) for pfad in dateien]


def gefundene_stuecke() -> dict:
    """Stück → Liste `(datei, abschnitt)`, in denen es steht."""
    gefunden: dict = {}
    for name, text in quellen():
        for stueck, abschnitt in stuecke(text):
            gefunden.setdefault(stueck, []).append((name, abschnitt))
    return gefunden


def abschnitt_von(text: str, von: str, bis: str) -> str:
    """Text ab `von` bis vor dem folgenden `bis`; fehlt eine Marke, scheitert der Test laut."""
    anfang = text.index(von)
    return text[anfang:text.index(bis, anfang + len(von))]


def optionale_varianten(text: str) -> list:
    """`(text, nur_mit_dynamisch)`: alle `[…]` weggelassen, dazu (falls anders) alle gesetzt."""
    ohne = OPTIONAL.sub("", text)
    mit = OPTIONAL.sub(lambda treffer: " " + treffer.group(1), text)
    return [(ohne, False)] + ([(mit, True)] if mit != ohne else [])


class VorgeschriebeneBefehleUndLesen(SubagentBasis):
    def setUp(self):
        super().setUp()
        self.skill = self.ordner("skills", "kopie-des-skills")                  # nicht `security-audit` (Plan-R1-K6)
        self.datei(self.skill, "SKILL.md")
        for name in SKRIPTE:
            self.datei(self.skill, "scripts", name + ".py")
        self.referenzen = sorted(os.path.basename(p) for p in glob.glob(os.path.join(REFERENZEN, "*.md")))
        for name in self.referenzen:
            self.datei(self.skill, "references", name)
        self.zustand = os.path.dirname(self.kopie)
        self.datei(self.zustand, "lieferkette", "geschwaerzt")
        self.repo = os.path.dirname(self.aussen)                                # das geprüfte Repo
        self.daten = {**self.daten, "skill_ordner": self.skill}
        self.ohne, self.dyn, self.schwach, self.vor = SITZUNG, "s-dyn", "s-schwach", "s-vor"
        self.aktiv(self.ohne)
        self.aktiv(self.dyn, daten={**self.daten, "dynamisch": True})
        marke_setzen(self.home, self.schwach, "security-audit", quelle="once", daten=None)
        self.aktiv(self.vor, daten={**self.daten, "ausgabe": None, "arbeitskopie": None})
        self.werte = {
            "id": "0123abcd", "wurzel": self.repo, "sha": "0123456789abcdef0123456789abcdef01234567",
            "ausgabe_ordner": self.ausgabe, "basisname": "2026-12-07-0123456", "arbeitskopie": self.kopie,
            "zustand": self.zustand, "teilpfad": "src", "befehl": "npm run build", "port": "3000", "n": "3",
            "host": "staging.example.test", "rolle": "p1", "datei": f"{self.ausgabe}/anfragen/modell-p1-1.json",
            "marker": "POCMARKER-p1-0123abcd", "tokens": "12345", "dauer_ms": "90000", "tokens_agent": "12345",
            "requests": "42", "befund": "S-3", "versuche": "3", "subagent_tokens": "12345", "duration_ms": "90000", "repo": "demo", "datum": "2026-12-07",
            "fläche": "Fläche Web", "pfad": self.repo,
            "agent_stats_datei": (f"{self.ausgabe}/2026-12-07-0123456-agent-stats.md",
                                  "~/.claude/agent-stats/demo/2026-12-07-security-audit.md"),
            "LAUF": "0123abcd", "ROLLE": "p1", "PORT": "3000", "token": "seed-token-a", "query": "a=1", "hex": "0123abcd",
            "skript": "console.log(1)", "befehl mit Pipe": "cat a | wc -l", "DATEIORDNER": f"{self.ausgabe}/anfragen",
            "MARKER": "POCMARKER-p1-0123abcd", "BEFUND": "S-3",
        }
        # was Claude Code im Skilltext ersetzt (`$ARGUMENTS` ist ein Text des Users, auch leer oder mit Sonderzeichen)
        self.ersatz = {"${CLAUDE_SKILL_DIR}": self.skill, "<SKILL_DIR>": self.skill, "${CLAUDE_SESSION_ID}": SITZUNG,
                       "$ARGUMENTS": ("src/ projekt=\"Demo GmbH\" dynamisch", "", "Prüfung 'x' > y # z")}

    def konkret(self, text: str, ersetze: dict | None = None) -> list:
        """Der Text mit Beispielwerten; mehrere Beispielwerte (Tupel) ergeben mehrere Texte. Ein Platzhalter ohne Wert scheitert."""
        werte = {**self.werte, **(ersetze or {})}
        texte = [text]
        for schluessel, wert in self.ersatz.items():
            if schluessel in text:
                texte = [t.replace(schluessel, w) for t in texte for w in ((wert,) if isinstance(wert, str) else wert)]
        ergebnis = []
        for roh in texte:
            namen = sorted(set(PLATZHALTER.findall(roh)))
            fehlend = [n for n in namen if n not in werte]
            assert not fehlend, f"Platzhalter ohne Beispielwert in BEISPIELE: {fehlend} in {roh!r}"
            optionen = [werte[n] if isinstance(werte[n], tuple) else (werte[n],) for n in namen]
            for kombination in itertools.product(*optionen):
                zuordnung = dict(zip(namen, kombination))
                ergebnis.append(PLATZHALTER.sub(lambda treffer: zuordnung[treffer.group(1)], roh))
        return ergebnis

    def eingestuft(self, *arten) -> list:
        gefunden = gefundene_stuecke()
        return sorted((s, e) for s, e in EINSTUFUNG.items() if e.art in arten and s in gefunden)

    def frei(self, ergebnis, was):
        self.assertEqual(ergebnis, (0, "", ""), was)

    def gesperrt(self, ergebnis, regel, was):
        code, out, err = ergebnis
        self.assertEqual(code, 2, (was, out, err))
        self.assertTrue(err.startswith(regel + ": "), (was, err))

    def test_jedes_stueck_ist_eingestuft(self):
        """Ein neuer Befehl im Skilltext ohne Einstufung bliebe ungeprüft: ein Hook könnte ihn im Lauf sperren, und der Audit
        stünde. Ein Eintrag ohne Fundstelle hieße, dass der Sammler Stücke verliert; ein Prüfer-Abschnitt mit einem
        Hauptsession-Befehl, dass der Test einen Aufruf prüft, den der Prüfer nie ausführen dürfte."""
        gefunden = gefundene_stuecke()
        self.assertGreater(len(gefunden), 30, "Der Sammler findet fast nichts: Er prüft nichts.")
        fehlt = [(s, q) for s, q in gefunden.items() if s not in EINSTUFUNG]
        self.assertEqual(fehlt, [], "Diese Stücke stehen im Text, aber nicht in EINSTUFUNG. Einstufen mit haupt(), haupt_dyn(), "
                                    "pruefer() oder nicht(<Grund>):\n" + "\n".join(f"  {s!r}  in {q}" for s, q in fehlt))
        verwaist = [s for s in EINSTUFUNG if s not in gefunden]
        self.assertEqual(verwaist, [], "Diese Einträge von EINSTUFUNG kommen im Text nicht mehr vor (Text geändert oder "
                                       "Sammler blind):\n" + "\n".join(f"  {s!r}" for s in verwaist))
        for stueck, eintrag in EINSTUFUNG.items():
            if eintrag.art == NICHT:
                self.assertTrue(eintrag.text.strip(), f"{stueck!r}: Grund fehlt")
        for stueck, orte in gefunden.items():
            art = EINSTUFUNG[stueck].art
            for datei, abschnitt in orte:
                if datei.startswith("references/") and PRUEFER_ABSCHNITT.fullmatch(abschnitt):
                    self.assertIn(art, (PRUEFER, NICHT), f"{stueck!r} steht im Prüfer-Abschnitt {abschnitt!r} von {datei}")
                if datei.startswith("references/") and REVIEWER_ABSCHNITT.fullmatch(abschnitt):
                    self.assertEqual(art, NICHT, f"{stueck!r} steht im Reviewer-Abschnitt von {datei}: Reviewer haben kein Bash")

    def test_vorgeschriebene_befehle_der_hauptsession_sind_frei(self):
        """Eine Fehlsperre eines vorgeschriebenen Befehls stoppte den Audit (Schritt 0 bis 9) oder schlösse den Ausweg; die
        Sonden belegen, dass die Marken die Regeln einschalten."""
        for sitzung in (self.ohne, self.dyn):
            with self.subTest("Sonde Hauptsession", sitzung=sitzung):
                self.gesperrt(self.haupt("audit-bash", "Bash", {"command": "npm --version"}, sitzung=sitzung), "NS-HOST", "npm")
                self.gesperrt(self.haupt("audit-bash", "Bash", {"command": "cat x"}, sitzung=sitzung), "NS-SKRIPT", "cat")
        ausgefuehrt = 0
        for stueck, eintrag in self.eingestuft(HAUPT, HAUPT_DYN):
            for text, nur_dynamisch in optionale_varianten(stueck):
                for befehl in self.konkret(text, eintrag.ersetze):
                    sitzungen = [self.dyn] if eintrag.art == HAUPT_DYN or nur_dynamisch else [self.ohne, self.dyn]
                    if eintrag.schwach:
                        sitzungen.append(self.schwach)
                    for sitzung in sitzungen:
                        ausgefuehrt += 1
                        with self.subTest(stueck=stueck[:90], sitzung=sitzung):
                            self.frei(self.haupt("audit-bash", "Bash", {"command": befehl}, sitzung=sitzung), befehl)
        self.assertGreater(ausgefuehrt, 60, "Der Test führte fast keinen Befehl aus.")

    def test_vorgeschriebene_befehle_der_pruefer_sind_frei(self):
        """Eine Fehlsperre von `poc.py` im Prüfer (Request mit Umlaut-freiem Pfad, `sh -c` mit Pipe im Argument,
        Mitschnitt) stoppte die Prüfung, die Sonden belegen, dass Bash im Prüfer sonst gesperrt ist."""
        for sitzung in (self.ohne, self.dyn):
            with self.subTest("Sonde Prüfer", sitzung=sitzung):
                self.gesperrt(self.sub("bash", "Bash", {"command": "npm test"}, sitzung=sitzung), "NS-HOST", "npm")
                self.gesperrt(self.sub("bash", "Bash", {"command": "cat x"}, sitzung=sitzung), "NS-SKRIPT", "cat")
        ausgefuehrt = 0
        for stueck, eintrag in self.eingestuft(PRUEFER):
            for text, _nur_dynamisch in optionale_varianten(stueck):
                for befehl in self.konkret(text, eintrag.ersetze):
                    for sitzung in (self.ohne, self.dyn):
                        ausgefuehrt += 1
                        with self.subTest(stueck=stueck[:90], sitzung=sitzung):
                            self.frei(self.sub("bash", "Bash", {"command": befehl}, sitzung=sitzung), befehl)
        self.assertGreater(ausgefuehrt, 10, "Der Test führte fast keinen Befehl aus.")

    def test_vorgeschriebenes_lesen_ist_frei(self):
        """Eine Fehlsperre des Lesens stoppte den Audit schon vor der Karte: `references/` muss vor `setze` lesbar sein
        (Arbeitskopie und Ausgabe noch `null`), danach auch die Arbeitskopie mit Read, Grep und Glob mit `path`; die
        Subagenten lesen genau die Dateien, die Briefing und Skilltext ihnen nennen."""
        text = "".join(t for n, t in quellen() if n in ("SKILL.md", "references/agenten-briefings.md"))
        genannt = sorted(set(re.findall(r"<SKILL_DIR>/references/([A-Za-z0-9_-]+\.md)", text)))
        self.assertTrue({"pruefpunkte-web.md", "pruefpunkte-ki.md", "dynamisch.md"} <= set(genannt), genannt)
        self.assertTrue(set(genannt) <= set(self.referenzen), (genannt, self.referenzen))
        k = self.kopie
        with self.subTest("Sonde vor setze"):
            self.gesperrt(self.haupt("audit-lesen", "Read", {"file_path": f"{k}/app.ts"}, sitzung=self.vor), "NS-LESEN", "Haupt")
            self.gesperrt(self.sub("lesen", "Read", {"file_path": f"{k}/app.ts"}, sitzung=self.vor), "NS-LESEN", "Subagent")
        with self.subTest("Sonde nach setze"):
            for sitzung in (self.ohne, self.dyn):
                self.gesperrt(self.haupt("audit-lesen", "Read", {"file_path": self.aussen}, sitzung=sitzung), "NS-LESEN", "Haupt")
                self.gesperrt(self.sub("lesen", "Read", {"file_path": self.aussen}, sitzung=sitzung), "NS-LESEN", "Subagent")
        for name in self.referenzen:
            for sitzung in (self.vor, self.ohne, self.dyn):
                lesen = {"file_path": f"{self.skill}/references/{name}"}
                with self.subTest("Hauptsession liest", datei=name, sitzung=sitzung):
                    self.frei(self.haupt("audit-lesen", "Read", lesen, sitzung=sitzung), name)
                if name in genannt:
                    with self.subTest("Subagent liest", datei=name, sitzung=sitzung):
                        self.frei(self.sub("lesen", "Read", lesen, sitzung=sitzung), name)
        arbeitskopie = [("Read Quelltext", "Read", {"file_path": f"{k}/app.ts"}),
                        ("Read .env.example", "Read", {"file_path": f"{k}/.env.example"}),
                        ("Grep mit path", "Grep", {"pattern": r"process\.env", "path": k}),
                        ("Glob mit path", "Glob", {"pattern": "**/*.ts", "path": k})]
        for sitzung in (self.ohne, self.dyn):
            for name, werkzeug, eingabe in arbeitskopie:
                with self.subTest(name, sitzung=sitzung):
                    self.frei(self.haupt("audit-lesen", werkzeug, eingabe, sitzung=sitzung), name)
                    self.frei(self.sub("lesen", werkzeug, eingabe, sitzung=sitzung), name)

    def test_marke_befehle_stehen_an_ihren_stellen(self):
        """Ohne `setze ausgabe` sperrte `NS-AUSGABE` jedes Write (der Bericht entstünde nie), ohne Endbefehl im Exit-3-Zweig
        oder in der Schlussmeldung bliebe die Marke bis zu 48 Stunden stehen und sperrte weiter (Spec § 4.1, § 4.2, § 4.6)."""
        text = lies(SKILL_MD)
        schritt1 = abschnitt_von(text, "### 1. Kontext", "### 1b.")
        exit3 = abschnitt_von(schritt1, "- Exit 3", "- Die JSON-Ausgabe")
        stellen = (
            ("Startbefehl in Schritt 0", abschnitt_von(text, "### 0.", "### 1. Kontext"), START),
            ("setze ausgabe nach kontext", abschnitt_von(schritt1, "bericht.py kontext", "poc.py neu"), SETZE_AUSGABE),
            ("setze arbeitskopie nach vorbereiten", schritt1[schritt1.index("poc.py vorbereiten"):], SETZE_KOPIE),
            ("Endbefehl im Exit-3-Zweig", exit3, ENDE),
            ("Endbefehl in Schritt 8", abschnitt_von(text, "### 8.", "### 9."), ENDE),
            ("Endbefehl in der Schlussmeldung", abschnitt_von(text, "## Schlussmeldung", "## Typische Fehler"), ENDE),
        )
        for name, ausschnitt, befehl in stellen:
            with self.subTest(name):
                self.assertIn(befehl, ausschnitt)
        with self.subTest("Korrekturfall von kontext steht vor dem Endbefehl"):
            korrektur = "Teilpfad enthält den Schalter"
            self.assertIn(korrektur, exit3)
            self.assertLess(exit3.index(korrektur), exit3.index(ENDE))
        with self.subTest("setze ausgabe vor dem ersten Write, Startbefehl vor kontext"):
            self.assertLess(text.index(START), text.index(AUFRUF + "bericht.py kontext"))
            self.assertLess(text.index(SETZE_AUSGABE), text.index(AUFRUF + "poc.py neu\n"))

    def test_startbefehl_scheitert_mit_exit_1_und_schritt_0_bricht_bei_jedem_exit_ab(self):
        """Ist der Zustandsordner nicht schreibbar (hier: `~/.claude/state` ist eine Datei), endet der Startbefehl mit Exit 1 statt 2
        (ohne Marke). Nennt Schritt 0 nur Exit 2 als Abbruch, ginge ein Modell, das Exit 1 übergeht, mit Schritt 1 weiter:
        Der Audit liefe ohne Hooks (Kundencode, Netz und Secrets ungeprüft)."""
        home = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home, ignore_errors=True)
        os.makedirs(os.path.join(home, ".claude"))
        with open(os.path.join(home, ".claude", "state"), "w", encoding="utf-8") as datei:
            datei.write("keine Ordner\n")
        code, _out, err = starte_marke("start", "security-audit", SITZUNG, home=home, stdin=f"{self.skill}\nsrc/\n")
        self.assertEqual(code, 1, err)
        self.assertNotEqual(err, "")
        schritt0 = abschnitt_von(lies(SKILL_MD), "### 0.", "### 1. Kontext")
        self.assertIn("Jeder Exit ≠ 0 bricht den Audit ab", schritt0)
        self.assertIn("Exit 1", schritt0)


if __name__ == "__main__":
    unittest.main()
