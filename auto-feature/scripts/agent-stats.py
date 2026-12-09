#!/usr/bin/env python3
"""Agent-Statistik: Zeilen eintragen, auswerten, Thread-Tokens aus Transkripten holen.

Format und Spalten: Skill auto-feature, Abschnitt „Agent-Statistik“. Nur Standardbibliothek. Schreibende Befehle
(add, import, bewerte, stamp, summarize --write) schreiben nicht über eine Datei, die ein anderer Prozess seit dem
Lesen geändert hat (Abbruch mit Meldung, Befehl wiederholen); Skripte aus der Zeit davor prüfen das nicht.

  agent-stats.py add <datei> --rolle "Review R1 Korrektheit" --typ opus-xhigh --tokens 254691 \
      --dauer 500731 --tool-uses 57 [--tf 171] [--bwk 0/1/3] [--angenommen 2] \
      [--betrieb "1: Stichwort"] [--fix-runden 1] [--status fertig] [--fortsetzung-von 3] \
      [--kopf "Repo: …" --kopf "PR: …"]
  agent-stats.py import <datei> <local_…|cli-uuid|self> [--tf TF2 …] [--kopf "Repo: …"]
  agent-stats.py bewerte <datei>  < JSON-Zeilen {"tf": "TF2", "rolle": "Spec-Review R1", "bwk": "0/1/3", …}
  agent-stats.py summarize <datei> [--write]
  agent-stats.py summarize-all [--root ~/.claude/agent-stats] [--repos ~/Projects …] [--seit 2026-10-22]
      [--nach-version]
  agent-stats.py stamp <datei> [--stand "generalskills@abc1234 (…)"] [--hinweis "…"] [--ersetzen]
  agent-stats.py threads <local_…|cli-uuid|self> … [--subagents] [--md]
  agent-stats.py tests-im-diff --owner <owner>[:<konto>] [--owner …] [--stichtag YYYY-MM-DD]
  agent-stats.py typ <rolle> --tf TF<n> [--task T<n>] [--runde <r>] [--korrektur <k>] [--bereiche db,sperre,…]
      [--mechanisch] [--impl Impl-M|Impl-V | --impl-typ sonnet-high|sonnet-xhigh] [--kontext <tokens>] [--neue-logik]

typ liefert Agent-Typ und Rolle nach der Effort-Regel des Skills auto-feature (Spec TF3 § 4.6) in einer Zeile:
`typ=<agent-typ> model=<opus|sonnet> rolle="<Rolle>" beschreibung="<TF> <Rolle>"`, bei fix zusätzlich `weg=` und
`danach=` (und `hinweis=`). `<rolle>`: spec-review, plan-review, impl, task-review, re-review, fix, haertung,
fix-haertung, design-pass, abnahme (--runde 1 oder 2), fix-abnahme. Fehlende Pflichtargumente und Widersprüche
enden mit Exit 2 und Meldung.

Umgebung: AGENT_STATS_GIT_TIMEOUT (Sekunden je git-Aufruf, Standard 10; gültig 0 < t <= 86400, sonst gilt git als
nicht verfügbar); AGENT_STATS_REPOS (Ordner für summarize-all wie --repos, mit : getrennt); AGENT_STATS_GH
(gh-Programm für tests-im-diff, Standard gh); AGENT_STATS_GH_TIMEOUT (Sekunden je gh-Aufruf, Standard 120; gültig
0 < t <= 86400, sonst Standard mit Hinweis).

tests-im-diff liest das Testverhältnis aus den Bodies der auto-feature-PRs (`gh search prs "Tests im Diff"` je
Owner; mit :<konto> läuft die Suche mit dem Token aus `gh auth token --user <konto>`, nur für die Suche dieses Owners). Es
liest erst alle Owner, zählt dann und gibt zuletzt die Tabelle aus: n, Median und gepooltes Verhältnis
(Σ Test / Σ Code) je Repo und gesamt, mit --stichtag getrennt nach Erstellung vor und ab dem Datum (UTC). Jeder
Fehler (gh fehlt, hängt, scheitert, Konto nicht angemeldet, Limit, geändertes Format) endet mit Exit 1, Owner und
Konto in der Meldung und ohne Tabelle. Grenzen: Die Suche liefert höchstens 1000 Treffer je Owner (bei 1000 Abbruch,
nicht gekürzt). Das Ergebnis ist eine Momentaufnahme (PR-Bodies sind nachträglich änderbar, offene PRs können
später geschlossen werden): Basiszeilen mit dem Datum der Abfrage festhalten. Ein Konto ohne Zugriff (auch ohne SSO-Freigabe) filtert private Repos still weg, deshalb nennt stderr
je Owner und Konto die Trefferzahl. `incomplete_results` der Search-API gibt `gh search prs --json` vermutlich nicht
weiter, eine serverseitig abgebrochene Suche wäre dann still unvollständig (Verdacht, nicht belegt).
"""
import argparse
import datetime as dt
import glob
import json
import os
import re
import stat
import statistics
import subprocess
import sys
import tempfile
import time

SPALTEN = ["#", "Zeitpunkt", "TF", "Rolle", "Agent-Typ", "Modell", "Effort", "tokens",
           "Δ tokens", "duration_ms", "tool_uses", "B/W/K", "angenommen", "betriebsrelevant",
           "Fix-Runden", "Status", "gekoppelt", "frueher"]
# Frühere Stände des Standardkopfs: 16 Spalten (vor „gekoppelt“) und 17 (vor „frueher“, die Fassung seit TF1).
# add, import und bewerte heben Dateien mit diesen Köpfen beim Schreiben auf SPALTEN an (hebe_an).
SPALTEN_ALT = SPALTEN[:16]
SPALTEN_17 = SPALTEN[:17]
TYPEN = {"opus-xhigh": ("opus", "xhigh"), "opus-high": ("opus", "high"),
         "sonnet-xhigh": ("sonnet", "xhigh"), "sonnet-high": ("sonnet", "high")}
# Laufende Messphasen (Skill auto-feature): Gruppe A gegen Vergleichsgruppe B, je Gruppe Rolle (erstes
# Wort) und Agent-Typ, gezählt ab „seit“ (Zeitpunkt der Zeile). Ziel = bewertete Zeilen je Gruppe bzw.
# bei art „impl“ Tasks mit bewertetem Task-Review. Danach entscheidet der User über die Regel.
MESSPHASEN = [
    {"name": "Opus-Effort Spec-Review", "seit": "2026-12-01", "ziel": 20, "art": "review",
     "a": ("Spec-Review-H", "opus-high"), "b": ("Spec-Review", "opus-xhigh")},
    {"name": "Opus-Effort Plan-Review", "seit": "2026-12-01", "ziel": 20, "art": "review",
     "a": ("Plan-Review-H", "opus-high"), "b": ("Plan-Review", "opus-xhigh")},
    {"name": "Implementierer", "seit": "2026-12-01", "ziel": 20, "art": "impl",
     "a": ("Impl-M", "sonnet-high"), "b": ("Impl-V", "sonnet-xhigh")},
]
# Ordner, die die Suche nach Statistik-Dateien in Repos überspringt (Abhängigkeiten, Build). Worktree-Kopien
# sind Kandidaten wie jede andere Datei: die Dubletten-Auswahl entscheidet.
OHNE_ORDNER = {"node_modules", ".git", ".venv", "venv", "dist", "build", ".next", "__pycache__"}
# Preisverhältnisse relativ zu frischem Input desselben Modells (Anthropic-Listenpreise, für Opus und
# Sonnet gleich). Cache-Writes: 5-min-Cache ×1,25, 1-h-Cache ×2. Modelle nicht untereinander verrechnen.
FAKTOR = {"input": 1.0, "cache_write_5m": 1.25, "cache_write_1h": 2.0, "cache_read": 0.1, "output": 5.0}
MARKE, MARKE_ENDE = "<!-- agent-stats:auswertung -->", "<!-- /agent-stats:auswertung -->"
APP_SESSIONS =os.path.expanduser("~/Library/Application Support/Claude/claude-code-sessions")
PROJECTS = os.path.expanduser("~/.claude/projects")


FORTS = re.compile(r"\(Forts\. #(\d+)\)")
# Kopfzeilen des Skill-Stands: „- Skills: …“ gilt ab der ersten Zeile, „- Skills ab #n: …“ ab Zeile n.
STAND = re.compile(r"^- Skills(?: ab #(\d+))?: (.+)$")


def zellen(zeile):
    # „\|“ ist ein Strich im Zelltext, kein Spaltentrenner.
    return [z.strip().replace("\\|", "|") for z in re.split(r"(?<!\\)\|", zeile.strip().strip("|"))]


def forts_von(rolle):
    m = FORTS.search(rolle)
    return int(m.group(1)) if m else None


def ist_datenzeile(zeile):
    if not zeile.lstrip().startswith("|"):
        return False
    z = zellen(zeile)
    return len(z) >= len(SPALTEN_ALT) and z[0].isdigit()


ZIFFERN = re.compile(r"[0-9]+")  # nur die Ziffern 0–9: str.isdigit() ließe „²“ durch, und int("²") wirft


def zahl(text):
    t = text.replace("(kum.)", "").replace(".", "").replace(",", "").replace(" ", "").strip()
    return int(t) if t.isdigit() else None


def stempel(pfad):
    """Identität der Datei (Inode, Änderungszeit in ns, Größe); None, wenn es sie nicht gibt. `schreibe` ersetzt die
    Datei jedes Mal durch eine neue (neuer Inode), also fällt jede Änderung durch einen anderen Prozess auf."""
    try:
        s = os.stat(pfad)
    except FileNotFoundError:
        return None
    return s.st_ino, s.st_mtime_ns, s.st_size


def lies_datei(pfad):
    """(Zeilen, Stempel) der Datei, ohne Datei ([], None). Der Stempel wird vor dem Lesen genommen: eine Änderung
    zwischen beiden Schritten fällt beim Schreiben auf, die umgekehrte Reihenfolge ließe sie durch."""
    vorher = stempel(pfad)
    if vorher is None:
        return [], None
    with open(pfad, encoding="utf-8") as f:
        return f.read().splitlines(), vorher


def schreibe(pfad, zeilen, vorher):
    """Schreibt die Datei neu, aber nur, wenn sie noch so ist wie beim Lesen (`vorher` = Stempel aus lies_datei).
    Hat ein anderer Prozess sie seither geändert, endet der Befehl ohne zu schreiben: Zwei Sessions auf einer Datei
    überschrieben sich sonst gegenseitig ohne Hinweis. Die Prüfung liegt unmittelbar vor dem Ersetzen; ganz
    ausschließen kann das Fenster dazwischen nur eine Sperre, und ältere Skripte prüfen nicht."""
    # Über eine Temp-Datei, damit ein Abbruch keine gekürzte Datei hinterlässt.
    ordner = os.path.dirname(pfad) or "."
    os.makedirs(ordner, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=ordner, prefix=".agent-stats-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("\n".join(zeilen).rstrip() + "\n")
        if os.path.exists(pfad):
            os.chmod(tmp, stat.S_IMODE(os.stat(pfad).st_mode))
        if stempel(pfad) != vorher:
            sys.exit(f"{pfad}: wurde während des Befehls von einem anderen Prozess geändert, nichts geschrieben. "
                     "Befehl wiederholen.")
        os.replace(tmp, pfad)
    except BaseException:
        os.unlink(tmp)
        raise


def agenten_ende(zeilen):
    """Index hinter dem Standardblock der Agenten-Tabelle (vor einem folgenden Kopf im selben Tabellenblock): Ziel ist
    der erste Standardkopf, Fremdköpfe überspringt die Suche. Ohne Standardkopf gilt der Block der ersten Datenzeile
    (auch ein kopfloser). Wäre das Ziel dann ein Fremdkopf-Block (Kopf mit den 16 Standardspalten und eigener Spalte
    oder anderer Kopf mit Datenzeilen), endet der Befehl mit Exit ≠ 0 und die Datei bleibt, wie sie ist. Ohne Tabelle
    und ohne Datenzeile None."""
    bl = bloecke(zeilen)
    ziel = next((b for b in bl if b[2] == STANDARD), None)
    if ziel is None:
        ziel = next((b for b in bl if b[3] is not None and zellen(zeilen[b[3]])[:len(SPALTEN_ALT)] == SPALTEN_ALT), None)
    if ziel is None:
        erste = next((i for i, z in enumerate(zeilen) if ist_datenzeile(z)), None)
        if erste is None:
            return None
        ziel = next(b for b in bl if b[0] <= erste < b[1])
    if ziel[2] == FREMD:
        sys.exit(fremdkopf_meldung(zeilen, ziel[3], "das Eintragen einer neuen Zeile"))
    return ziel[1]


# Alles, was str.splitlines() als Zeilenende wertet: in einem Wert würde es die Tabellenzeile zerreißen.
ZEILENENDE = re.compile(r"[\r\n\v\f\x1c-\x1e\x85\u2028\u2029]+")


def einzeilig(text):
    return ZEILENENDE.sub(" ", str(text))


def zeile_md(werte):
    return "| " + " | ".join(einzeilig(w).replace("|", "\\|") for w in werte) + " |"


TRENN_ZELLE = re.compile(r":?-+:?")

# Block-Status (Spec TF7 § 4.4). Tabellenblock: zusammenhängende Zeilen, die mit „|“ beginnen. Kopf: die Tabellenzeile
# direkt vor einer Trennzeile. Der Block einer Zeile reicht vom letzten Kopf darüber im selben Tabellenblock bis vor den
# nächsten Kopf; ohne Kopf darüber ist die Zeile kopflos.
STANDARD, FREMD, SONSTIG, KOPFLOS = "standard", "fremd", "sonstig", "kopflos"


def ist_trennzeile(zeile):
    return all(TRENN_ZELLE.fullmatch(x) for x in zellen(zeile))


def block_datenzeile(c):
    """Datenzeile für Block-Status und Anhebung: mindestens 16 Zellen, die erste beginnt mit einer Ziffer (auch „14b“).
    `ist_datenzeile` (ganze erste Zelle aus Ziffern) bleibt die Grundlage für `int(...)`; sie ist die engere der beiden."""
    return len(c) >= len(SPALTEN_ALT) and c[0][:1].isdigit()


def bloecke(zeilen):
    """Zerlegt die Tabellenblöcke in Blöcke je Kopf: Liste von (start, ende, status, kopf) mit ende exklusiv und kopf =
    Index der Kopfzeile (None bei kopflosen Blöcken). Status: STANDARD bei Kopf = SPALTEN_ALT, SPALTEN_17 oder SPALTEN;
    FREMD bei anderem Kopf, der mit den 16 Standardspalten beginnt (Handformat mit eigener Spalte) oder unter dem
    Datenzeilen stehen; SONSTIG bei jedem übrigen Kopf (Threads, Auswertung, Runden, Liste: ohne Datenzeilen, ändert
    und blockiert nichts); KOPFLOS ohne Kopf darüber."""
    out, i, n = [], 0, len(zeilen)
    while i < n:
        if not zeilen[i].lstrip().startswith("|"):
            i += 1
            continue
        ende = i
        while ende < n and zeilen[ende].lstrip().startswith("|"):
            ende += 1
        koepfe = [k for k in range(i, ende - 1) if ist_trennzeile(zeilen[k + 1]) and not ist_trennzeile(zeilen[k])]
        if not koepfe or koepfe[0] > i:
            out.append((i, koepfe[0] if koepfe else ende, KOPFLOS, None))
        for pos, k in enumerate(koepfe):
            bis = koepfe[pos + 1] if pos + 1 < len(koepfe) else ende
            kopf = zellen(zeilen[k])
            if kopf in (SPALTEN_ALT, SPALTEN_17, SPALTEN):
                status = STANDARD
            elif kopf[:len(SPALTEN_ALT)] == SPALTEN_ALT or any(block_datenzeile(zellen(z)) for z in zeilen[k + 2:bis]):
                status = FREMD
            else:
                status = SONSTIG
            out.append((k, bis, status, k))
        i = ende
    return out


def block_status(zeilen):
    """Je Zeilenindex der Status des Blocks (STANDARD, FREMD, SONSTIG, KOPFLOS), None außerhalb von Tabellen."""
    out = [None] * len(zeilen)
    for start, ende, status, _ in bloecke(zeilen):
        out[start:ende] = [status] * (ende - start)
    return out


FREMD_AUSWEG = ("Ausweg: den Kopf auf die Standardspalten bringen oder die eigene Spalte in eine eigene Tabelle "
                "verschieben.")


def fremdkopf_meldung(zeilen, zeile, was):
    """Meldung für den Abbruch, wenn `was` (Nennform, z. B. „das Aktualisieren von #3“) in einen Block mit Fremdkopf
    schriebe; zeile = Index einer Zeile dieses Blocks."""
    kopf = next(b[3] for b in bloecke(zeilen) if b[0] <= zeile < b[1])
    return (f"Der Kopf in Zeile {kopf + 1} hat eigene Spalten oder gehört zu einer fremden Tabelle mit Datenzeilen; "
            f"{was} würde dort schreiben. Nichts geschrieben. {FREMD_AUSWEG}")


def hebe_an(zeilen):
    """Hebt Standardblöcke auf 18 Spalten an, in place; True, wenn sich etwas geändert hat. Ein Standardkopf (16, 17 oder
    18 Zellen, auch mitten in einem Tabellenblock) wird zu SPALTEN, seine Trennzeile zu 18 × „---“. Jede Datenzeile
    (block_datenzeile) mit 16 oder 17 Zellen außerhalb von Fremdkopf-Blöcken wird mit „–“ auf 18 aufgefüllt: auch
    kopflose Zeilen, die kopflose 17er-Zeile aus der Zeit vor „frueher“ und Zeilen, die ein älterer Skriptstand unter
    einen 18er-Kopf geschrieben hat. Fremdköpfe und ihre Blöcke bleiben unverändert (ebenso Zeilen mit 18 oder mehr
    Zellen). Nur im Speicher: die Datei schreibt der Befehl, der ohnehin schreibt."""
    geaendert = False
    for start, ende, status, kopf in bloecke(zeilen):
        if status in (FREMD, SONSTIG):
            continue
        for i in range(start, ende):
            c = zellen(zeilen[i])
            if status == STANDARD and i == kopf and c != SPALTEN:
                neu = SPALTEN
            elif status == STANDARD and i == kopf + 1 and len(c) != len(SPALTEN):
                neu = ["---"] * len(SPALTEN)
            elif block_datenzeile(c) and len(c) in (len(SPALTEN_ALT), len(SPALTEN_17)):
                neu = c + ["–"] * (len(SPALTEN) - len(c))
            else:
                continue
            zeilen[i] = zeile_md(neu)
            geaendert = True
    return geaendert


# ---------- Skill-Stand ----------

# Obergrenze für Timeouts aus der Umgebung (Sekunden): darüber bricht subprocess mit OverflowError ab (select()
# rechnet in Millisekunden und kennt nur etwa 25 Tage), auch wenn das Programm sofort antwortet.
TIMEOUT_MAX = 86400.0


def timeout_wert(roh):
    """Sekunden als Zahl, wenn roh eine Zahl mit 0 < t <= TIMEOUT_MAX ist (nan und inf fallen heraus), sonst None."""
    try:
        t = float(roh)
    except ValueError:
        return None
    return t if 0 < t <= TIMEOUT_MAX else None


class GitAusfall(Exception):
    """git fehlt oder hängt: weitere Aufrufe lohnen nicht."""


def git(ordner, *args):
    """Ausgabe des Aufrufs, None bei Exit != 0; wirft GitAusfall, wenn git fehlt oder hängt."""
    timeout = timeout_wert(os.environ.get("AGENT_STATS_GIT_TIMEOUT", 10))
    if timeout is None:
        raise GitAusfall(f"AGENT_STATS_GIT_TIMEOUT ungültig (Zahl in Sekunden, größer 0 und höchstens {TIMEOUT_MAX:g})")
    try:
        r = subprocess.run(["git", "-C", ordner, *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        raise GitAusfall(str(e)) from e
    return r.stdout.strip() if r.returncode == 0 else None


def skills_stand():
    """Stand des Checkouts, aus dem dieses Skript läuft (Symlinks aufgelöst), z. B.
    „generalskills@99dafea (2026-10-24 14:08, main)“; uncommittete Änderungen an versionierten Dateien
    als „-dirty“ (unversionierte zählen nicht). Scheitert ein dafür nötiger git-Aufruf, ist der ganze
    Stand unbekannt (None), nie ein Teilstand; nach dem ersten Ausfall (git fehlt, Timeout) folgt kein
    weiterer Aufruf."""
    if os.environ.get("AGENT_STATS_SKILLS_STAND"):  # Tests und Sonderfälle
        return os.environ["AGENT_STATS_SKILLS_STAND"]
    ordner = os.path.dirname(os.path.realpath(__file__))
    try:
        wurzel = git(ordner, "rev-parse", "--show-toplevel")
        log = git(wurzel, "log", "-1", "--format=%h %cd", "--date=format-local:%Y-%m-%d %H:%M") if wurzel else None
        if not log:
            return None
        dirty = git(wurzel, "status", "--porcelain", "--untracked-files=no")
        zweig = git(wurzel, "rev-parse", "--abbrev-ref", "HEAD")
        if dirty is None or not zweig:
            return None
        url = git(wurzel, "remote", "get-url", "origin") or wurzel  # ohne origin: Ordnername
    except GitAusfall:
        return None
    sha, datum = log.split(" ", 1)
    name = os.path.basename(url.rstrip("/"))
    name = name[:-4] if name.endswith(".git") else name
    return f"{name}@{sha}{'-dirty' if dirty else ''} ({datum}, {'detached' if zweig == 'HEAD' else zweig})"


def stand_kern(stand):
    """Repo@SHA(-dirty) und Branch ohne Commit-Zeit: derselbe Stand mit und ohne Uhrzeit im Stempel."""
    m = re.match(r"^(\S+@\S+) \([^,]*, (.*)\)$", stand)
    return m.groups() if m else stand


def staende(zeilen):
    """[(ab_zeile, stand)] aus dem Kopf, nach Zeilennummer sortiert; Hinweise hinter „ · “ bleiben weg."""
    out = []
    for z in zeilen:
        m = STAND.match(z.strip())
        if m:
            out.append((int(m.group(1) or 1), m.group(2).split(" · ")[0].strip()))
    return sorted(out, key=lambda x: x[0])


def listenende(zeilen, i):
    """Index der letzten Zeile des Listenblocks, der in Zeile i beginnt (samt eingerückter Unterpunkte)."""
    while i + 1 < len(zeilen) and (zeilen[i + 1].startswith("- ")
                                   or (zeilen[i + 1][:1] in (" ", "\t") and zeilen[i + 1].strip())):
        i += 1
    return i


def stand_einfuegen(zeilen, text):
    """Stand-Zeile hinter die letzte vorhandene, sonst ans Ende der ersten Kopf-Liste (die erste
    „- “-Liste vor der ersten Überschrift oder Tabelle). Gibt es keine, steht sie mit Leerzeile
    als eigener Kopf vor dem Dateiinhalt, hinter einem Titel („# …“) in Zeile 0."""
    idx = [i for i, z in enumerate(zeilen) if STAND.match(z.strip())]
    if idx:
        pos = listenende(zeilen, idx[-1]) + 1
    else:
        titel = 1 if zeilen and zeilen[0].startswith("# ") else 0
        start = next((i for i in range(titel, len(zeilen))
                      if zeilen[i].startswith(("#", "|")) or zeilen[i].startswith("- ")), None)
        if start is not None and zeilen[start].startswith("- "):
            pos = listenende(zeilen, start) + 1
        else:
            pos = titel
            while pos < len(zeilen) and not zeilen[pos].strip():
                pos += 1
            zeilen[pos:pos] = ["", text, ""] if titel and pos == titel else [text, ""]
            return
    zeilen.insert(pos, text)
    if pos + 1 < len(zeilen) and zeilen[pos + 1].strip() and not zeilen[pos + 1].startswith(("- ", " ", "\t")):
        zeilen.insert(pos + 1, "")  # Fließtext nicht an die Listenzeile kleben


# ---------- add ----------

def cmd_add(a):
    pfad = os.path.expanduser(a.datei)
    zeilen, vorher = lies_datei(pfad)
    hebe_an(zeilen)  # nur im Speicher; geschrieben wird erst am Ende, ein Abbruch lässt die Datei, wie sie ist
    daten = [(i, zellen(z)) for i, z in enumerate(zeilen) if ist_datenzeile(z)]

    modell, effort = TYPEN.get(a.typ, (a.modell, a.effort))
    modell, effort = a.modell or modell, a.effort or effort
    if not modell:
        sys.exit(f"Agent-Typ {a.typ!r} unbekannt: --modell angeben (und --effort, sonst „n/a“).")

    if a.tokens == "n/a":
        tokens = delta = "n/a"  # fehlende <usage>-Angabe: nicht schätzen
    else:
        a.tokens = zahl(a.tokens)
        if a.tokens is None:
            sys.exit("--tokens: keine Zahl. Fehlt die <usage>-Angabe, „n/a“ angeben.")
        tokens, delta = str(a.tokens), a.tokens
    erst = a.fortsetzung_von
    if erst is not None:
        vor = [z for _, z in daten if z[0] == str(erst)]
        if not vor:
            sys.exit(f"Zeile #{erst} nicht gefunden.")
        # Fortsetzung einer Fortsetzung: auf die Erstzeile des Agenten normalisieren.
        erst = forts_von(vor[-1][3]) or erst
    if erst is not None and delta != "n/a":
        # Vorwert = zuletzt gemeldeter Wert desselben Agenten (Erstzeile oder eine ihrer Fortsetzungen).
        werte = [zahl(z[7]) for _, z in daten if z[0] == str(erst) or forts_von(z[3]) == erst]
        werte = [w for w in werte if w is not None]
        if werte and a.tokens >= werte[-1]:
            tokens, delta = f"{a.tokens} (kum.)", a.tokens - werte[-1]

    nr = max([int(z[0]) for _, z in daten], default=0) + 1
    stand = skills_stand()
    if stand is None:
        print("Skill-Stand nicht ermittelbar (kein git-Checkout, git fehlt oder ein git-Aufruf scheiterte).",
              file=sys.stderr)
    rolle = a.rolle + (f" (Forts. #{erst})" if erst is not None else "")
    neu = zeile_md([nr, a.zeit or dt.datetime.now().strftime("%Y-%m-%d %H:%M"), a.tf, rolle, a.typ,
                    modell, effort or "n/a", tokens, delta,
                    a.dauer if a.dauer is not None else "n/a",
                    a.tool_uses if a.tool_uses is not None else "n/a",
                    a.bwk, a.angenommen, a.betrieb, a.fix_runden, a.status, "–", "–"])

    ende = agenten_ende(zeilen)
    if ende is not None:
        zeilen.insert(ende, neu)
    else:
        if not zeilen:
            zeilen = [f"# Agent-Statistik · {os.path.splitext(os.path.basename(pfad))[0]}", ""]
            kopf = [f"- {einzeilig(k)}" for k in a.kopf] + ([f"- Skills: {stand}"] if stand else [])
            zeilen += kopf + ([""] if kopf else [])
        else:
            zeilen.append("")
        zeilen += ["## Agenten", "", zeile_md(SPALTEN), zeile_md(["---"] * len(SPALTEN)), neu]
    bisher = staende(zeilen)
    jetzt = stand or "unbekannt"
    wechsel = None
    if (bisher and stand_kern(bisher[-1][1]) != stand_kern(jetzt)) or (not bisher and stand):
        # Wechsel mitten im Lauf (oder Datei aus der Zeit vor dem Stempel): ab dieser Zeile gilt der neue
        # Stand, auch „unbekannt“, damit die Zeile nicht unter dem vorigen Stand zählt.
        stand_einfuegen(zeilen, f"- Skills ab #{nr}: {jetzt}")
        wechsel = f"Skill-Stand ab #{nr}: {jetzt}"
    schreibe(pfad, zeilen, vorher)
    if wechsel:  # erst nach dem Schreiben: bei Abbruch (Datei parallel geändert) wäre die Meldung falsch
        print(wechsel, file=sys.stderr)
    print(f"#{nr} eingetragen: {rolle} · {a.typ} · Δ {delta}")


# ---------- summarize ----------

def gruppe(rolle):
    r = re.sub(r"\s*\(.*?\)", "", rolle).strip()
    if r.startswith("Review R1"):
        # Fokus mitführen (erstes Wort), damit sich die Fokusse vergleichen lassen.
        fokus = r[len("Review R1"):].split()
        return "Review R1 " + fokus[0].split("/")[0] if fokus else "Review R1"
    return r.split()[0] if r else "?"


PRUEFROLLEN = ("Spec-Review", "Plan-Review", "Task-Review", "Re-Review", "Review", "Delta-Review",
               "Härtung", "Builder-Check", "Druckprobe", "Abnahme")

# Erlaubte Rollen im Agent-Aufruf (erstes Wort nach dem Präfix). Einzige Quelle: Der Hook `hauptsession.py` (NS-ROLLE)
# liest dieses Tupel per `ast`; es muss ein Literal aus Strings bleiben. Vertrag mit dem Hook: Die ganze Datei muss unter
# `/usr/bin/python3` (3.9) parsebar bleiben (keine 3.10+-Syntax wie `match`, sonst sperrt der Hook jeden Agent-Aufruf). Nach jeder Änderung an
# dieser Datei laufen die Hook-Tests `auto-feature/hooks/test_hauptsession_rolle.py` unter `/usr/bin/python3`; `test_agent_stats.py`
# (neueres `python3`) merkt es nicht.
ROLLEN = ("Spec-Review", "Plan-Review", "Spec-Review-H", "Plan-Review-H", "Impl", "Impl-M", "Impl-V",
          "Task-Review", "Task-Review-M", "Re-Review", "Fix", "Härtung", "Design-Pass", "Builder-Check",
          "Druckprobe", "Druckprobe-alt", "Review", "Delta-Review", "Repro", "Audit-Review", "Audit-Prüfer",
          "Injection-Replay", "Pentest-Agent", "Rat-Pragmatiker", "Rat-Risiko", "Hook-Probe", "Recherche", "Abnahme")


def lies_zeilen(pfad, uebersprungen=None):
    """Datenzeilen mit Δ als Zahl; die übrigen landen als „#n“ in uebersprungen."""
    out = []
    for z in open(pfad, encoding="utf-8"):
        if ist_datenzeile(z):
            c = zellen(z)
            delta = zahl(c[8])
            if delta is None:
                if uebersprungen is not None:
                    uebersprungen.append(f"#{c[0]} (Δ {c[8]})")
                continue
            bwk = re.search(r"(\d+)/(\d+)/(\d+)", c[11])
            betr = re.match(r"\s*(\d+)", c[13])  # „–“ = nicht erhoben
            gek = ZIFFERN.fullmatch(c[16]) if len(c) > 16 else None  # nur reine Ziffern, sonst nicht erhoben
            frueher = ZIFFERN.fullmatch(c[17]) if len(c) > 17 else None  # Index, nicht „letzte Zelle“ (Spec TF7 § 4.4)
            angenommen = ZIFFERN.fullmatch(c[12])
            out.append({"nr": int(c[0]), "gruppe": gruppe(c[3]), "typ": c[4], "delta": delta,
                        "zeit": c[1][:10], "tf": c[2], "rolle": c[3], "fix": zahl(c[14]) or 0,
                        "ms": zahl(c[9]), "bwk": tuple(map(int, bwk.groups())) if bwk else None,
                        "betr": int(betr.group(1)) if betr else None,
                        "gek": int(gek.group()) if gek else None,
                        "frueher": int(frueher.group()) if frueher else None,
                        "angenommen": int(angenommen.group()) if angenommen else None,
                        "abgebrochen": c[15].strip().lower().startswith("abgebrochen")})
    return out


def auswertung(rows):
    gruppen = {}
    for r in rows:
        gruppen.setdefault((r["gruppe"], r["typ"]), []).append(r)
    # Raten je 100k nur über Läufe mit erhobenem Wert („–“ = nicht erhoben, nicht 0); dahinter
    # steht, wie viele Läufe der Gruppe erhoben sind.
    kopf = ["Rolle", "Agent-Typ", "Läufe", "Σ Δ tokens", "Median Δ tokens", "Dauer-Median",
            "B/W/K", "B+W je 100k (erhoben)", "betriebsrelevant je 100k (erhoben)",
            "gekoppelt Σ", "gekoppelt je Lauf (erhoben)"]
    out = [zeile_md(kopf), zeile_md(["---"] * len(kopf))]
    for (g, t), v in sorted(gruppen.items(), key=lambda kv: -sum(r["delta"] for r in kv[1])):
        s = sum(r["delta"] for r in v)
        ms = [r["ms"] for r in v if r["ms"]]
        mit_bwk = [r for r in v if r["bwk"]]
        b, w, k = (sum(r["bwk"][i] for r in mit_bwk) for i in range(3))
        mit_betr = [r for r in v if r["betr"] is not None]
        mit_gek = [r for r in v if r["gek"] is not None]  # „–“ = nicht erhoben, nicht 0

        def je(n, erhoben):
            nenner = sum(r["delta"] for r in erhoben)
            if not nenner:
                return "–"
            return f"{100000 * n / nenner:.2f}".replace(".", ",") + f" ({len(erhoben)} von {len(v)})"

        out.append(zeile_md([g, t, len(v), f"{s:,}".replace(",", "."),
                             f"{int(statistics.median(r['delta'] for r in v)):,}".replace(",", "."),
                             f"{int(statistics.median(ms) / 1000)} s" if ms else "n/a",
                             f"{b}/{w}/{k}" if mit_bwk else "–",
                             je(b + w, mit_bwk), je(sum(r["betr"] for r in mit_betr), mit_betr),
                             sum(r["gek"] for r in mit_gek) if mit_gek else "–",
                             f"{sum(r['gek'] for r in mit_gek) / len(mit_gek):.2f}".replace(".", ",")
                             + f" ({len(mit_gek)} von {len(v)})" if mit_gek else "–"]))
    return out


def herkunft_auto_feature(pfad):
    """True, wenn vor der ersten Tabelle genau die Zeile „- Herkunft: auto-feature“ steht (Kopfformat aus pr-review-loop)."""
    for z in open(pfad, encoding="utf-8"):
        if z.lstrip().startswith("|"):
            return False
        if z.strip() == "- Herkunft: auto-feature":
            return True
    return False


def kopf_repo(pfad):
    """Repo aus der Kopfzeile „- Repo: …“ vor der ersten Tabelle, klein und ohne Owner; None ohne Zeile. Der Ordnername
    der Ablage taugt nicht: dasselbe GitHub-Repo liegt unter mehreren (generalskills/, nikskills/). Es gilt das erste
    Token der Zeile (bis Leerzeichen, „(“, „,“ oder „·“) ohne `owner/`. Hat das Token keinen Owner und steht dahinter
    in Klammern genau „owner/name“, gilt der Name aus der Klammer („nikskills (schauersbergern/generalskills)“). Pfade,
    Branches und Anlass hinter dem ersten Token zählen nie (Review R2-1)."""
    for z in open(pfad, encoding="utf-8"):
        if z.lstrip().startswith("|"):
            return None
        m = re.match(r"\s*-\s*Repo:\s*(.+?)\s*$", z)
        if m:
            wert = m.group(1).replace("`", "")
            token = (re.match(r"[^\s(,·]+", wert) or re.match("", ""))[0]
            klammer = re.search(r"\(\s*[A-Za-z0-9_.-]+/([A-Za-z0-9_.-]+)\s*\)", wert)
            name = klammer.group(1) if klammer and "/" not in token else token.rsplit("/", 1)[-1]
            return name.lower() or None
    return None


def ist_review_r1(r):
    """Rolle „Review R1 …“ (nicht „Delta-Review“, nicht „Review R10“); geprüft an der vollen Rolle, denn gruppe()
    macht aus „Review R10 Tests“ „Review R1 0“."""
    return re.match(r"Review R1(?![0-9])", r["rolle"]) is not None


def cmd_summarize(a):
    pfad = os.path.expanduser(a.datei)
    weg = []
    rows = lies_zeilen(pfad, weg)
    if weg:
        print(f"Nicht ausgewertet: {', '.join(weg)}", file=sys.stderr)
    if not rows:
        sys.exit("Keine auswertbaren Zeilen (Spalten wie im Format, Δ tokens als Zahl).")
    # Unbewertete Prüfläufe verzerren die Raten je 100k (Cockpit-Lauf 2026-11-13: 44 von 60
    # Task-Reviews ohne Urteil); fehlende Threads machen Kostenaussagen unmöglich.
    # Auch Prüfrollen außerhalb der Skills („Test-Review“ der Test-Entrümpelung 2026-11-28: 54 Opus-
    # Läufe ohne ein Urteil) zählen: jede Rolle mit „Review“ im Namen.
    offen = [f"#{r['nr']}" for r in rows
             if (r["gruppe"].startswith(PRUEFROLLEN) or "Review" in r["gruppe"])
             and r["bwk"] is None and r["betr"] is None
             and not r["abgebrochen"]]  # ein abgebrochener Lauf hat kein Urteil und braucht keins
    if offen:
        print(f"{len(offen)} Prüfläufe ohne bewerte (B/W/K und betriebsrelevant leer): "
              f"{', '.join(offen)}", file=sys.stderr)
    # Ohne frueher fiele eine Zeile still aus der Selbstbewertung (Spec TF7 § 4.5a): nur bei Herkunft auto-feature,
    # nur Rolle „Review R1 …“, nicht für abgebrochene Läufe.
    if herkunft_auto_feature(pfad):
        fehlt = [f"#{r['nr']}" for r in rows if ist_review_r1(r) and r["frueher"] is None and not r["abgebrochen"]]
        if fehlt:
            print(f"Warnung: frueher fehlt bei {', '.join(fehlt)} (Herkunft auto-feature) – mit bewerte nachtragen.",
                  file=sys.stderr)
    # `bewerte` lässt kein frueher ohne passendes angenommen zu, ein Handeintrag schon: Mit angenommen als Freitext
    # fiele die Zeile still aus der Selbstbewertung (summarize-all zählt nur Zeilen mit beiden Feldern als Ziffern), mit
    # angenommen unter frueher zählte sie und triebe die Quote über 100 %. Nicht nur bei Herkunft auto-feature.
    unpassend = [f"#{r['nr']}" for r in rows
                 if r["frueher"] is not None and (r["angenommen"] is None or r["angenommen"] < r["frueher"])]
    if unpassend:
        print(f"Warnung: frueher passt nicht zu angenommen (Ganzzahl ≥ frueher nötig) bei {', '.join(unpassend)} – "
              "die Zeile fehlt in der Selbstbewertung oder verfälscht ihre Quote; mit bewerte korrigieren.",
              file=sys.stderr)
    # Zusätze in der Überschrift sind erlaubt („## Threads (Stand …)“), andere Wörter nicht.
    if not any(re.match(r"##\s+Threads\b", z.strip()) for z in open(pfad, encoding="utf-8")):
        print("Abschnitt „## Threads“ fehlt: threads … --subagents --md nachtragen, bevor "
              "Threads archiviert werden.", file=sys.stderr)
    tabelle = auswertung(rows)
    if not a.write:
        print("\n".join(tabelle))
        return
    text, vorher = lies_datei(pfad)
    # Nur den eigenen, markierten Block ersetzen; fremder Text und Datenzeilen bleiben stehen.
    block = [MARKE, *tabelle, MARKE_ENDE]
    starts = [i for i, z in enumerate(text) if z.strip() == MARKE]
    enden = [i for i, z in enumerate(text) if z.strip() == MARKE_ENDE]
    if not starts and not enden:
        text += ["", "## Auswertung je Rolle", "", *block]
    elif len(starts) == 1 and len(enden) == 1 and starts[0] < enden[0]:
        text[starts[0]:enden[0] + 1] = block
    else:
        # Verwaiste oder doppelte Marker: raten hieße womöglich fremden Text überschreiben.
        sys.exit(f"Marker der Auswertung unvollständig oder doppelt (Start in Zeile "
                 f"{', '.join(str(i + 1) for i in starts) or '–'}, Ende in Zeile "
                 f"{', '.join(str(i + 1) for i in enden) or '–'}). Bitte von Hand reparieren.")
    schreibe(pfad, text, vorher)
    print(f"Auswertung geschrieben: {pfad}")


def repo_name(ordner, cache):
    """Name des Repos, zu dem ordner gehört; Worktrees (auch außerhalb des Repos) ergeben den Namen des
    Haupt-Checkouts, damit ihre Kopien derselben Datei als Dublette erkannt werden."""
    if ordner not in cache:
        name = None
        try:
            common = git(ordner, "rev-parse", "--path-format=absolute", "--git-common-dir")
        except GitAusfall:
            common = None
        if common:
            common = common.rstrip("/")
            name = os.path.basename(os.path.dirname(common)) if os.path.basename(common) == ".git" \
                else os.path.basename(common)
        cache[ordner] = name
    return cache[ordner]


def repo_dateien(start):
    """Statistik-Dateien (*-agent-stats.md) unter start, ohne Abhängigkeiten; je Datei (Repo-Name, Pfad).
    Worktree-Kopien gehören dazu (Dubletten löst cmd_summarize_all auf)."""
    cache, out = {}, []
    start = os.path.expanduser(start)
    for ordner, unter, dateien in os.walk(start):
        unter[:] = [u for u in unter if u not in OHNE_ORDNER]
        for d in dateien:
            if d.endswith("-agent-stats.md"):
                name = repo_name(ordner, cache) or os.path.relpath(ordner, start).split(os.sep)[0]
                out.append((name, os.path.join(ordner, d)))
    return out


def thread_ie(text):
    """Input-Äquivalent je Subagent aus dem Abschnitt „Threads“ („↳ <typ>: <Beschreibung>“);
    mehrdeutige Beschreibungen fallen weg."""
    out = {}
    for z in text.splitlines():
        if not z.lstrip().startswith("|"):
            continue
        c = zellen(z)
        if not c or "↳" not in c[0]:
            continue
        name = c[0].split("↳", 1)[1].strip()
        name = name.split(":", 1)[1].strip() if ":" in name else name
        tf, rolle, _ = beschreibung_teilen(name)
        schluessel = f"{tf} {rolle}" if tf != "–" else rolle
        out[schluessel] = None if schluessel in out else zahl(c[-1])
    return out


def median_text(werte, teiler=1, einheit=""):
    werte = [w for w in werte if w is not None]
    if not werte:
        return "–"
    return f"{statistics.median(werte) / teiler:,.0f}".replace(",", ".") + einheit


def je_lauf(n, nenner):
    return f"{n / nenner:.2f}".replace(".", ",") if nenner else "–"


def messphasen(rows):
    """Stand der laufenden Messphasen aus MESSPHASEN."""
    def tasknr(rolle):
        """Identität des Tasks aus der vollen Kennung: T6a und T6b sind zwei Tasks, T1+2 und T1+T2 einer."""
        m = re.search(r"\bT(\d+[a-z]*(?:\+T?\d+[a-z]*)*)", rolle, re.I)
        return m.group(1).lower().replace("+t", "+") if m else None

    if not any(r["gruppe"] == m["a"][0] for m in MESSPHASEN for r in rows):
        return ["Messphasen: noch keine Zeilen der Messgruppen ("
                + ", ".join(m["a"][0] for m in MESSPHASEN) + ")."]
    kopf = ["Messphase", "Gruppe", "Agent-Typ", "n (Ziel)", "B+W je Lauf bzw. Task",
            "betriebsrelevant je Lauf bzw. Task", "Fix-Runden je Task", "Median Δ tokens",
            "Median Input-Äquivalent"]
    out, status = ["## Messphasen", "", zeile_md(kopf), zeile_md(["---"] * len(kopf))], []
    for m in MESSPHASEN:
        ns = []
        for g, t in (m["a"], m["b"]):
            v = [r for r in rows if r["gruppe"] == g and r["typ"] == t and not r["abgebrochen"]
                 and re.fullmatch(r"\d{4}-\d{2}-\d{2}", r["zeit"]) and r["zeit"] >= m["seit"]]
            if m["art"] == "review":
                bew = [r for r in v if r["bwk"]]
                betr = [r for r in v if r["betr"] is not None]
                n = len(bew)
                werte = [je_lauf(sum(sum(r["bwk"][:2]) for r in bew), n),
                         je_lauf(sum(r["betr"] for r in betr), len(betr)), "–"]
                basis = v
            else:
                # Ein Task (Datei, TF, volle Kennung) zählt einmal, sobald sein Task-Review bewertet ist;
                # B+W und betriebsrelevant zählen auch die Re-Reviews. Fix-Runden = Fortsetzungen der
                # Implementierer-Zeilen plus frische Fixer desselben Tasks.
                je_task = {}
                for r in v:
                    nr = tasknr(r["rolle"])
                    if nr is not None:
                        je_task.setdefault((r["datei"], r["tf"], nr), []).append(r)
                tasks = []
                for (datei, tf, nr), impl in je_task.items():
                    gleich = [x for x in rows if x["datei"] == datei and x["tf"] == tf
                              and tasknr(x["rolle"]) == nr]
                    if any(x["gruppe"] == "Task-Review" and x["bwk"] for x in gleich):
                        rev = [x for x in gleich if x["gruppe"] in ("Task-Review", "Re-Review") and x["bwk"]]
                        fixer = sum(1 for x in gleich if x["gruppe"] == "Fix")
                        tasks.append((sum(sum(x["bwk"][:2]) for x in rev),
                                      sum(x["betr"] or 0 for x in rev), sum(x["fix"] for x in impl) + fixer))
                n = len(tasks)
                werte = [je_lauf(sum(x[0] for x in tasks), n), je_lauf(sum(x[1] for x in tasks), n),
                         je_lauf(sum(x[2] for x in tasks), n)]
                basis = v
            ns.append(n)
            out.append(zeile_md([m["name"], g, t, f"{n} ({m['ziel']})", *werte,
                                 median_text([r["delta"] for r in basis]),
                                 median_text([r.get("ie") for r in basis])]))
        if min(ns) >= m["ziel"]:
            status.append(f"**{m['name']}: Abbruchkriterium erreicht ({ns[0]} und {ns[1]}), "
                          f"Entscheidung des Users fällig.**")
        else:
            status.append(f"{m['name']}: läuft ({ns[0]} und {ns[1]} von je {m['ziel']}, seit {m['seit']}).")
    return out + [""] + status


SELBST_ZIEL = 20  # Abbruchkriterium: geprüfte auto-feature-PRs (Spec TF7 Entscheidung 11)


def selbstbewertung(rows):
    """Block „Selbstbewertung“ (Spec TF7 § 4.6): Dateien mit „- Herkunft: auto-feature“, Zeilen „Review R1 …“ mit
    frueher und angenommen als Ziffern (Delta-Review und Repro haben „–“); n zählt PRs (Repo aus der Kopfzeile, PR-Nummer über tf_norm), nicht Dateien oder Zeilen."""
    zeilen = [r for r in rows if r["auto"] and ist_review_r1(r) and r["frueher"] is not None
              and r["angenommen"] is not None]
    kopf = ["## Selbstbewertung", ""]
    if not zeilen:
        return kopf + ["Selbstbewertung: – (noch kein auto-feature-PR mit erhobenem frueher)."]
    n = len({(r["repo"], tf_norm(r["tf"])) for r in zeilen})
    geliefert = sum(r["angenommen"] for r in zeilen)
    frueher = sum(r["frueher"] for r in zeilen)
    quote = f"{100 * frueher / geliefert:.1f}".replace(".", ",") + " %" if geliefert else "–"  # 0 ausgeliefert: „–“
    tabelle = ["geprüfte auto-feature-PRs", "ausgelieferte Befunde", "davon früher abgelehnt", "Quote"]
    status = (f"**Selbstbewertung: Abbruchkriterium erreicht ({n} PRs), Entscheidung des Users fällig.**"
              if n >= SELBST_ZIEL else f"Selbstbewertung: läuft ({n} von {SELBST_ZIEL} PRs).")
    return kopf + [zeile_md(tabelle), zeile_md(["---"] * 4), zeile_md([n, geliefert, frueher, quote]), "", status]


def cmd_summarize_all(a):
    root = os.path.expanduser(a.root)
    rows, je_repo, dateien, ohne, weg = [], {}, 0, [], 0
    # Kandidaten: alle Dateien unter root, dazu *-agent-stats.md aus Repos (--repos, AGENT_STATS_REPOS).
    # Dieselbe Datei aus Haupt-Checkout, Worktree oder beiden Ablagen zählt einmal: Schlüssel Repo und
    # Dateiname, es gilt die Fassung mit den meisten Datenzeilen.
    kandidaten = []
    for pfad in sorted(glob.glob(os.path.join(root, "**", "*.md"), recursive=True)):
        kandidaten.append((os.path.relpath(pfad, root).split(os.sep)[0], pfad))
    starts = list(a.repos or []) + [s for s in os.environ.get("AGENT_STATS_REPOS", "").split(os.pathsep) if s]
    for s in starts:
        kandidaten += repo_dateien(s)
    gewaehlt, betrachtet = {}, 0
    for repo, pfad in kandidaten:
        name = os.path.basename(pfad)
        if a.seit and name[:10] < a.seit:
            continue
        betrachtet += 1
        uebersprungen = []
        r = lies_zeilen(pfad, uebersprungen)
        schluessel = (kopf_repo(pfad) or repo.lower(), name)  # Kopfzeile vor Ordnername (siehe kopf_repo)
        alt = gewaehlt.get(schluessel)
        with open(pfad, encoding="utf-8") as f:
            inhalt = f.read()
        # Meiste Zeilen; bei Gleichstand mehr Urteile und Threads, dann Datei außerhalb eines Worktree-Ordners
        # (Haupt-Checkout), zuletzt die jüngere. Die mtime allein entscheidet nie: bewerte, Re-Import und
        # Threads ändern die Zeilenzahl nicht.
        urteile = sum(1 for x in r if x["bwk"] or x["betr"] is not None or x["gek"] is not None) + inhalt.count("↳")
        im_worktree = any(f"{os.sep}{o}{os.sep}" in pfad for o in (".worktrees", os.path.join(".claude", "worktrees")))
        wert = (len(r), urteile, not im_worktree, os.path.getmtime(pfad))
        if alt is None or wert > alt[0]:
            gewaehlt[schluessel] = (wert, repo, pfad, r, uebersprungen)
    doppelt = betrachtet - len(gewaehlt)
    for _, repo, pfad, r, uebersprungen in sorted(gewaehlt.values(), key=lambda g: g[2]):
        weg += len(uebersprungen)
        with open(pfad, encoding="utf-8") as f:
            text = f.read()
        st = staende(text.splitlines())
        ies = thread_ie(text)
        auto = herkunft_auto_feature(pfad)
        for x in r:
            x["stand"] = next((t for ab, t in reversed(st) if x["nr"] >= ab), "unbekannt")
            x["datei"] = pfad
            x["repo"], x["auto"] = kopf_repo(pfad) or repo.lower(), auto  # für selbstbewertung(); Kopfzeile, sonst Ordner
            x["ie"] = ies.get(f"{x['tf']} {x['rolle']}" if x["tf"] not in ("", "–", "-") else x["rolle"])
        if r:
            dateien += 1
            # Gleicher Repo-Name in anderer Schreibweise (Ablage gegen Checkout) ist ein Repo.
            name, s = je_repo.get(repo.lower(), (repo, 0))
            je_repo[repo.lower()] = (name, s + sum(x["delta"] for x in r))
            rows += r
        else:
            ohne.append(os.path.relpath(pfad, root) if pfad.startswith(root + os.sep) else pfad)
    if doppelt > 0:
        print(f"{doppelt} Dubletten (Worktree-Kopien, beide Ablagen) nicht doppelt gezählt.", file=sys.stderr)
    if ohne:
        print(f"Ohne auswertbare Zeilen (nicht im Standardformat?), {len(ohne)} Dateien: {', '.join(ohne)}",
              file=sys.stderr)
    if weg:
        print(f"{weg} Datenzeilen ohne Δ als Zahl nicht ausgewertet.", file=sys.stderr)
    if not rows:
        sys.exit("Keine auswertbaren Zeilen gefunden.")
    gesamt = f"{sum(r['delta'] for r in rows):,}".replace(",", ".")
    print(f"{dateien} Dateien, {len(rows)} Läufe, Σ Δ tokens {gesamt}\n")
    if a.nach_version:
        je_stand = {}
        for r in rows:
            je_stand.setdefault(r["stand"], []).append(r)
        # Nach Commit-Zeit im Stand sortieren, „unbekannt“ zuerst. Ältere Stempel haben nur das Datum;
        # bei gleicher Minute entscheidet die SHA, also zufällig; ein nur datierter Stempel steht vor jedem
        # Stempel mit Uhrzeit desselben Tages.
        def datum(t):
            m = re.search(r"\((\d{4}-\d{2}-\d{2}(?: \d{2}:\d{2})?)", t)
            return m.group(1) if m else ""
        for t in sorted(je_stand, key=lambda t: (t != "unbekannt", datum(t), t)):
            print(f"### Skills: {t} ({len(je_stand[t])} Läufe)\n")
            print("\n".join(auswertung(je_stand[t])) + "\n")
    else:
        print("\n".join(auswertung(rows)))
    print("\n| Repo | Σ Δ tokens |\n| --- | --- |")
    for repo, s in sorted(je_repo.values(), key=lambda kv: -kv[1]):
        print(f"| {repo} | {s:,} |".replace(",", "."))
    print("\n" + "\n".join(messphasen(rows)))
    print("\n" + "\n".join(selbstbewertung(rows)))  # außerhalb von messphasen(): das endet ohne Messgruppen vorzeitig


def cmd_stamp(a):
    pfad = os.path.expanduser(a.datei)
    if not os.path.isfile(pfad):
        sys.exit(f"{pfad}: keine Datei.")
    zeilen, vorher = lies_datei(pfad)
    stand = a.stand or skills_stand()
    if not stand:
        sys.exit("Skill-Stand unbekannt: --stand angeben.")
    text = f"- Skills: {stand}" + (f" · {a.hinweis}" if a.hinweis else "")
    vorhanden = [i for i, z in enumerate(zeilen) if STAND.match(z.strip())]
    if vorhanden and not a.ersetzen:
        sys.exit(f"{pfad}: hat schon einen Skill-Stand (Zeile {vorhanden[0] + 1}); --ersetzen zum Überschreiben.")
    for i in reversed(vorhanden):
        del zeilen[i]
    stand_einfuegen(zeilen, text)
    schreibe(pfad, zeilen, vorher)
    print(f"{pfad}: {text}")


# ---------- threads ----------

def cli_id(ref):
    if ref == "self":
        ref = os.environ.get("CLAUDE_CODE_HOST_SESSION_ID") or os.environ.get("CLAUDE_CODE_SESSION_ID")
        if not ref:
            sys.exit("self: weder CLAUDE_CODE_HOST_SESSION_ID noch CLAUDE_CODE_SESSION_ID gesetzt.")
    if ref.startswith("local_"):
        treffer = glob.glob(os.path.join(APP_SESSIONS, "*", "*", f"{ref}.json"))
        if not treffer:
            return None, f"{ref}: keine Sitzungsdatei der Desktop-App (gelöscht oder andere Maschine)"
        d = json.load(open(treffer[0], encoding="utf-8"))
        return d.get("cliSessionId"), d.get("title") or ref
    return ref, ref


def summe(pfad):
    je_msg = {}
    for zeile in open(pfad, encoding="utf-8"):
        try:
            e = json.loads(zeile)
        except ValueError:
            continue
        m = e.get("message") if isinstance(e, dict) else None
        if not isinstance(m, dict) or not isinstance(m.get("usage"), dict):
            continue
        if m.get("model") == "<synthetic>":  # lokal erzeugt, kein API-Aufruf
            continue
        # Gestreamte Antworten stehen mehrfach im Transkript: je Message-ID nur einmal zählen.
        je_msg[m.get("id") or e.get("uuid")] = (m.get("model", "?"), m["usage"], m.get("stop_reason"))
    s = {k: 0 for k in FAKTOR}
    s["je_modell"], s["ohne_stop"] = {}, 0
    for modell, u, stop in je_msg.values():
        cc = u.get("cache_creation") if isinstance(u.get("cache_creation"), dict) else {}
        if "ephemeral_1h_input_tokens" in cc or "ephemeral_5m_input_tokens" in cc:
            w5m, w1h = cc.get("ephemeral_5m_input_tokens") or 0, cc.get("ephemeral_1h_input_tokens") or 0
        else:  # ältere Transkripte ohne Aufteilung: als 5-min-Cache werten
            w5m, w1h = u.get("cache_creation_input_tokens") or 0, 0
        werte = {"input": u.get("input_tokens") or 0, "cache_write_5m": w5m, "cache_write_1h": w1h,
                 "cache_read": u.get("cache_read_input_tokens") or 0, "output": u.get("output_tokens") or 0}
        for k in FAKTOR:
            s[k] += werte[k]
        name = modell.replace("claude-", "")
        s["je_modell"][name] = s["je_modell"].get(name, 0) + sum(werte[k] * f for k, f in FAKTOR.items())
        if stop is None:
            s["ohne_stop"] += 1
    s["aufrufe"] = len(je_msg)
    s["modell"] = ",".join(sorted(s["je_modell"]))
    s["äquivalent"] = int(sum(s["je_modell"].values()))
    return s


def cmd_threads(a):
    kopf = ["Thread", "Modell", "API-Aufrufe", "input", "cache_write_5m", "cache_write_1h", "cache_read",
            "output", "Input-Äquivalent"]
    zeilen, je_modell, fehlt = [], {}, []
    for ref in a.ids:
        sid, titel = cli_id(ref)
        dateien = glob.glob(os.path.join(PROJECTS, "*", f"{sid}.jsonl")) if sid else []
        if not dateien:
            grund = titel if not sid else f"Transkript {sid}.jsonl nicht gefunden"
            print(grund, file=sys.stderr)
            fehlt.append(ref)
            zeilen.append([f"{ref}: fehlt ({grund})"] + ["–"] * (len(kopf) - 1))
            continue
        # Nach einem Worktree-Wechsel liegt das Transkript in mehreren Projektordnern; die älteren
        # Kopien sind Präfixe der aktuellen, also die längste nehmen.
        transkript = max(dateien, key=os.path.getsize)
        teile = [(f"{titel} ({ref})", transkript)]
        if a.subagents:
            for p in sorted(glob.glob(os.path.join(os.path.splitext(transkript)[0], "subagents", "agent-*.jsonl"))):
                meta = os.path.splitext(p)[0] + ".meta.json"
                m = json.load(open(meta, encoding="utf-8")) if os.path.exists(meta) else {}
                teile.append((f"  ↳ {m.get('agentType', '?')}: {m.get('description', os.path.basename(p))}", p))
        for name, p in teile:
            s = summe(p)
            for modell, x in s["je_modell"].items():
                je_modell[modell] = je_modell.get(modell, 0) + x
            if s["ohne_stop"]:
                print(f"{name.strip()}: {s['ohne_stop']} von {s['aufrufe']} Aufrufen ohne stop_reason "
                      "(nur Stream-Anfang im Transkript), output dort unterschätzt", file=sys.stderr)
            zeilen.append([name, s["modell"], s["aufrufe"], *(s[k] for k in FAKTOR), s["äquivalent"]])
    tausend = lambda x: f"{int(x):,}".replace(",", ".") if isinstance(x, (int, float)) else x
    if a.md:
        print(zeile_md(kopf))
        print(zeile_md(["---"] * len(kopf)))
        for z in zeilen:
            print(zeile_md([z[0], z[1]] + [tausend(x) for x in z[2:]]))
    else:
        for z in zeilen:
            print("\t".join(str(x) for x in z))
    print()
    for modell, x in sorted(je_modell.items()):
        print(f"Σ Input-Äquivalent {modell}: {tausend(x)}")
    print("(relativ zum Input-Preis des jeweiligen Modells: cache_write_5m ×1,25, cache_write_1h ×2, "
          "cache_read ×0,1, output ×5; Modelle nicht addieren)")
    if fehlt:
        sys.exit(f"Fehlend: {', '.join(fehlt)}")


# ---------- import ----------

IMPORTIERT = re.compile(r"^<!-- agent-stats:importiert(.*?)-->$")
# Präfix der Agent-Beschreibung: „TF2 Spec-Review R1“, „FF Builder-Check“, „PR12 Review R1 Tests“, „audit Fix R1“.
# Vertrag mit `hauptsession.py` (NS-ROLLE, liest dies per `ast`): ein `re.compile("<Literal>", …)`-Aufruf (`re.I` setzt der Hook
# fest), Gruppe 1 das Präfixwort, Gruppe 2 die PR-Nummer (nur bei `PR`), Gruppe 3 der Rest, so setzt es `_praefix_art` voraus;
# die Datei muss unter `/usr/bin/python3` (3.9) parsebar bleiben (Test: `test_hauptsession_rolle.py`).
PRAEFIX = re.compile(r"^(TF\d+\w*|FF|audit|PR ?#?(\d+))[\s:]+(.+)$", re.I)
# Wartezeiten über 10 min innerhalb eines Laufs (Hintergrundarbeit) und die Zeit zwischen Abschluss und
# Fortsetzung zählen nicht zur Dauer: nur die Arbeitssegmente, wie sie auch <usage> je Aufruf meldet.
PAUSE_MS = 600_000
# Ein Agent ohne `finished`, dessen Transkript so lange unverändert ist, läuft nicht mehr (abgebrochen).
STILL_S = 1800


def tf_norm(tf):
    """TF-Angaben vergleichbar machen: „PR12“, „#12“ und „12“ meinen dasselbe; „TF2“ bleibt „tf2“."""
    return re.sub(r"^(?:PR\s*#?|#)", "", str(tf).strip(), flags=re.I).casefold()


def beschreibung_teilen(beschr):
    """Agent-Beschreibung in (TF, Rolle, Präfix erkannt); gleiche Schreibweise wie die Zeilen aus `import`:
    „PR12“ wird „12“, „TF2a“ und „tf6:“ werden „TF2A“ und „TF6“."""
    m = PRAEFIX.match(beschr)
    tf, rolle = ((m.group(2) or m.group(1)), m.group(3)) if m else ("–", beschr)
    if m and not tf.isdigit():
        tf = "audit" if tf.lower() == "audit" else tf.upper()
    return tf, rolle, bool(m)


def zeitstempel(text):
    try:
        return dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None


def subagent_werte(pfad):
    """Kennzahlen eines Subagenten aus seinem Transkript, wie sie <usage> meldet: tokens = Kontext des
    letzten API-Aufrufs plus dessen Output; dazu Werkzeugaufrufe, aktive Dauer und Fortsetzungen."""
    je_msg, werkzeuge, zeiten, forts = {}, set(), [], 0
    for zeile in open(pfad, encoding="utf-8"):
        try:
            e = json.loads(zeile)
        except ValueError:
            continue
        if not isinstance(e, dict):
            continue
        koord = e.get("type") == "user" and isinstance(e.get("origin"), dict) \
            and e["origin"].get("kind") == "coordinator"
        t = zeitstempel(e.get("timestamp"))
        if t:
            zeiten.append((t, koord))
        if koord:
            forts += 1  # Nachricht der Hauptsession per SendMessage
        m = e.get("message")
        if e.get("type") != "assistant" or not isinstance(m, dict) or m.get("model") == "<synthetic>":
            continue
        if isinstance(m.get("usage"), dict):
            # Die Blöcke einer gestreamten Antwort stehen als eigene Einträge mit derselben Message-ID:
            # Usage und stop_reason vom letzten, „Werkzeugaufruf dabei“ über alle.
            mid = m.get("id") or e.get("uuid")
            je_msg[mid] = (m["usage"], m.get("stop_reason"), je_msg.get(mid, (0, 0, False))[2])
        for b in m.get("content") or []:
            if isinstance(b, dict) and b.get("type") == "tool_use":
                werkzeuge.add(b.get("id"))
                if isinstance(m.get("usage"), dict):
                    je_msg[mid] = (*je_msg[mid][:2], True)
    if not je_msg:
        return None
    u, stop, mit_werkzeug = list(je_msg.values())[-1]
    tokens = sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens",
                                         "cache_read_input_tokens", "output_tokens"))
    dauer = 0.0
    zeiten.sort(key=lambda x: x[0])  # attachment-Einträge tragen teils frühere Zeiten als der vorige Eintrag
    for (a, _), (b, koord) in zip(zeiten, zeiten[1:]):
        luecke = (b - a).total_seconds() * 1000
        # Lücke vor einer Nachricht der Hauptsession (Warten auf die Fortsetzung) und Pausen über der
        # Schwelle fallen ganz weg, sie werden nicht auf die Schwelle gekappt.
        if not koord and 0 <= luecke <= PAUSE_MS:
            dauer += luecke
    ende = zeiten[-1][0].astimezone().strftime("%Y-%m-%d %H:%M") if zeiten else "n/a"
    return {"tokens": tokens, "tool_uses": len(werkzeuge), "dauer": int(dauer), "ende": ende,
            "forts": forts, "beendet": stop == "end_turn" or not mit_werkzeug}


def lies_marke(zeilen):
    """Marker der importierten Agenten: `<id>:<Zeilen-#>:<Transkriptgröße>`; eine nackte ID (älterer Stand)
    gilt als importiert, ohne Zeile zum Aktualisieren."""
    marke = next((i for i, z in enumerate(zeilen) if IMPORTIERT.match(z.strip())), None)
    bekannt = {}
    if marke is not None:
        for t in IMPORTIERT.match(zeilen[marke].strip()).group(1).split():
            aid, _, rest = t.partition(":")
            nr, _, groesse = rest.partition(":")
            bekannt[aid] = (int(nr), int(groesse)) if nr.isdigit() and groesse.isdigit() else None
    return marke, bekannt


def cmd_import(a):
    sid, titel = cli_id(a.session)
    dateien = glob.glob(os.path.join(PROJECTS, "*", f"{sid}.jsonl")) if sid else []
    if not dateien:
        sys.exit(titel if not sid else f"Transkript {sid}.jsonl nicht gefunden")
    ordner = os.path.join(os.path.splitext(max(dateien, key=os.path.getsize))[0], "subagents")

    pfad = os.path.expanduser(a.datei)
    zeilen, vorher = lies_datei(pfad)
    hebe_an(zeilen)  # nur im Speicher: bei „Nichts Neues zu importieren“ bleibt die Datei, wie sie ist
    status_bloecke = block_status(zeilen)  # hebe_an ändert keine Zeilenzahl: die Indizes gelten weiter
    _, bekannt = lies_marke(zeilen)
    nur_tf = {tf_norm(t) for t in a.tf}

    neu, geaendert, offen, geschachtelt, ohne_praefix = [], [], 0, 0, []
    for p in sorted(glob.glob(os.path.join(ordner, "agent-*.jsonl")), key=os.path.getmtime):
        aid = os.path.basename(p)[len("agent-"):-len(".jsonl")]
        groesse = os.path.getsize(p)
        alt = bekannt.get(aid)
        if aid in bekannt and (alt is None or alt[1] == groesse):
            continue  # unverändert seit dem Import (eine Fortsetzung vergrößert das Transkript)
        meta_pfad = os.path.splitext(p)[0] + ".meta.json"
        meta = json.load(open(meta_pfad, encoding="utf-8")) if os.path.exists(meta_pfad) else {}
        if meta.get("parentAgentId") or (meta.get("spawnDepth") or 1) > 1:
            geschachtelt += 1  # läuft unter einem Subagenten; dessen <usage> enthält ihn nicht, die Statistik führt nur die Agenten der Hauptsession
            continue
        beschr = einzeilig((meta.get("description") or aid).strip())
        tf, rolle, m = beschreibung_teilen(beschr)
        if nur_tf and tf_norm(tf) not in nur_tf:
            if not m:
                ohne_praefix.append(beschr)
            continue
        w = subagent_werte(p)
        if w is None:
            continue
        if meta.get("finished"):
            status = "fertig"
        elif time.time() - os.path.getmtime(p) < STILL_S:
            offen += 1  # Transkript wächst noch: läuft, beim nächsten Import
            continue
        else:  # nie `finished` gesetzt und still: regulär beendet (end_turn) oder abgebrochen (TaskStop, Absturz)
            status = "fertig" if w["beendet"] else "abgebrochen"
        typ = meta.get("agentType") or "?"
        modell, effort = TYPEN.get(typ, (meta.get("model") or "?", "n/a"))
        werte = [w["ende"], tf, rolle, typ, modell, effort, w["tokens"], w["tokens"], w["dauer"],
                 w["tool_uses"], "–", "–", "–", w["forts"] or "–", status]
        # Die Zeile gehört dem Agenten nur, wenn TF und Rolle noch passen (von Hand gelöscht oder ersetzt: neue Zeile).
        zeile = next((i for i, z in enumerate(zeilen)
                      if alt and ist_datenzeile(z) and zellen(z)[0] == str(alt[0])
                      and zellen(z)[2:4] == [str(tf), rolle]), None)
        if zeile is not None:
            if status_bloecke[zeile] == FREMD:
                sys.exit(fremdkopf_meldung(zeilen, zeile, f"das Aktualisieren von #{alt[0]}"))
            geaendert.append((aid, groesse, zeile, werte))
        else:
            neu.append((aid, groesse, werte))
    if offen:
        print(f"{offen} Subagenten noch nicht fertig, nicht importiert.", file=sys.stderr)
    if ohne_praefix:  # mit --tf nie stumm verwerfen, was sich keinem TF zuordnen lässt
        print(f"{len(ohne_praefix)} Agenten ohne erkanntes Präfix (TF<n>, PR<n>, FF, audit) übersprungen: "
              + "; ".join(ohne_praefix[:5]) + (" …" if len(ohne_praefix) > 5 else ""), file=sys.stderr)
    if geschachtelt:
        print(f"{geschachtelt} verschachtelte Subagenten übersprungen (laufen unter einem Subagenten).",
              file=sys.stderr)
    if not neu and not geaendert:
        print("Nichts Neues zu importieren.")
        return

    ids = dict(bekannt)
    meldungen = []  # erst nach dem Schreiben ausgeben: bei Abbruch (Datei parallel geändert) wären sie falsch
    for aid, groesse, zeile, werte in geaendert:
        c = zellen(zeilen[zeile])[:len(SPALTEN)]
        # Neu aus dem Transkript: Zeit, Werte, Fortsetzungen; Urteilsspalten (auch „gekoppelt“) und Rolle bleiben stehen.
        for spalte in (1, 7, 8, 9, 10, 14):
            c[spalte] = str(werte[spalte - 1])
        if c[15] in ("fertig", "abgebrochen"):
            c[15] = werte[14]
        zeilen[zeile] = zeile_md(c)
        ids[aid] = (int(c[0]), groesse)
        meldungen.append(f"#{c[0]} aktualisiert: {c[2]} {c[3]} · {c[4]} · {c[7]} tokens")

    daten = [zellen(z) for z in zeilen if ist_datenzeile(z)]
    # Auch Nummern aus dem Marker zählen: eine von Hand gelöschte letzte Zeile wird nicht neu vergeben.
    nr = max([int(z[0]) for z in daten] + [v[0] for v in ids.values() if v], default=0)
    if neu:
        stand = skills_stand()
        tabelle = [zeile_md([nr + i + 1, *werte, "–", "–"]) for i, (_, _, werte) in enumerate(neu)]
        ende = agenten_ende(zeilen)
        if ende is not None:
            zeilen[ende:ende] = tabelle
        else:
            if not zeilen:
                zeilen = [f"# Agent-Statistik · {os.path.splitext(os.path.basename(pfad))[0]}", ""]
                kopf = [f"- {einzeilig(k)}" for k in a.kopf] + ([f"- Skills: {stand}"] if stand else [])
                zeilen += kopf + ([""] if kopf else [])
            else:
                zeilen.append("")
            zeilen += ["## Agenten", "", zeile_md(SPALTEN), zeile_md(["---"] * len(SPALTEN)), *tabelle]
        bisher = staende(zeilen)
        jetzt = stand or "unbekannt"
        if (bisher and stand_kern(bisher[-1][1]) != stand_kern(jetzt)) or (not bisher and stand):
            stand_einfuegen(zeilen, f"- Skills ab #{nr + 1}: {jetzt}")
        for i, (aid, groesse, werte) in enumerate(neu):
            ids[aid] = (nr + i + 1, groesse)
            meldungen.append(f"#{nr + i + 1} {werte[1]} {werte[2]} · {werte[3]} · {werte[6]} tokens · {werte[14]}")
    text = " ".join(f"{aid}:{v[0]}:{v[1]}" if v else aid for aid, v in sorted(ids.items()))
    marke = next((i for i, z in enumerate(zeilen) if IMPORTIERT.match(z.strip())), None)
    if marke is None:
        zeilen += ["", f"<!-- agent-stats:importiert {text} -->"]
    else:
        zeilen[marke] = f"<!-- agent-stats:importiert {text} -->"
    schreibe(pfad, zeilen, vorher)
    print("\n".join(meldungen))


# ---------- bewerte ----------

# „Fix-Runden“ fehlt hier: Die Spalte führt `import` aus den Fortsetzungen im Transkript (bei Handeinträgen `add --fix-runden`).
BEWERTBAR = {"bwk": 11, "angenommen": 12, "betrieb": 13, "status": 15, "gekoppelt": 16, "frueher": 17}
# Felder mit Ganzzahl ≥ 0 oder „–“ (U+2013) als Wert; jede Prüfung nennt das Feld.
ZAHLFELDER = ("gekoppelt", "frueher")


def cmd_bewerte(a):
    """Urteilsspalten mehrerer Zeilen in einem Aufruf; erst alles prüfen, dann schreiben."""
    pfad = os.path.expanduser(a.datei)
    zeilen, vorher = lies_datei(pfad)
    hebe_an(zeilen)  # nur im Speicher; geschrieben wird erst nach der Prüfung aller Eingabezeilen
    status_bloecke = block_status(zeilen)  # hebe_an ändert keine Zeilenzahl: die Indizes gelten weiter
    eintraege = []
    for n, roh in enumerate(sys.stdin, 1):
        if not roh.strip():
            continue
        try:
            e = json.loads(roh)
        except ValueError as ex:
            sys.exit(f"Eingabezeile {n}: kein JSON ({ex}).")
        if not isinstance(e, dict):
            sys.exit(f"Eingabezeile {n}: JSON-Objekt erwartet.")
        unbekannt = set(e) - set(BEWERTBAR) - {"nr", "tf", "rolle"}
        if unbekannt:
            sys.exit(f"Eingabezeile {n}: unbekannte Felder {sorted(unbekannt)}.")
        for feld in ZAHLFELDER:
            if feld in e:
                v = e[feld]  # JSON-Ganzzahl ≥ 0 (kein Boolean, keine Dezimalzahl, kein String) oder „–“ (U+2013)
                if not ((type(v) is int and v >= 0) or v == "–"):
                    sys.exit(f"Eingabezeile {n}: „{feld}“ muss eine Ganzzahl ≥ 0 oder „–“ sein, nicht "
                             f"{json.dumps(v, ensure_ascii=False)}. Nichts geschrieben.")
        # „tf“ vergleicht tf_norm: „PR12“ trifft die Zeile mit TF „12“.
        passt = lambda c: ("rolle" not in e or c[3] == e["rolle"]) and ("tf" not in e or tf_norm(c[2]) == tf_norm(e["tf"]))
        if "nr" in e:
            treffer = [i for i, z in enumerate(zeilen) if ist_datenzeile(z) and zellen(z)[0] == str(e["nr"])]
            if len(treffer) == 1 and not passt(zellen(zeilen[treffer[0]])):
                c = zellen(zeilen[treffer[0]])
                sys.exit(f"Eingabezeile {n}: „nr“ {e['nr']} ist Zeile {c[2]} {c[3]}, passt nicht zu "
                         f"„tf“/„rolle“ der Eingabe. Nichts geschrieben.")
        elif "rolle" in e:
            treffer = [i for i, z in enumerate(zeilen) if ist_datenzeile(z) and passt(zellen(z))]
        else:
            sys.exit(f"Eingabezeile {n}: „nr“ oder „rolle“ (mit „tf“) angeben.")
        if len(treffer) != 1:
            sys.exit(f"Eingabezeile {n}: {len(treffer)} passende Zeilen statt genau einer.")
        if status_bloecke[treffer[0]] == FREMD:
            nr = zellen(zeilen[treffer[0]])[0]
            sys.exit(f"Eingabezeile {n}: " + fremdkopf_meldung(zeilen, treffer[0], f"das Urteil für #{nr}"))
        eintraege.append((treffer[0], e, n))
    if not eintraege:
        sys.exit("Keine Eingabe auf stdin.")
    zuletzt = {}  # Zeile → Nummer der letzten Eingabezeile, die sie ändert
    for i, e, n in eintraege:
        c = zellen(zeilen[i])[:len(SPALTEN)]
        for feld, spalte in BEWERTBAR.items():
            if feld in e:
                c[spalte] = str(e[feld])
        zeilen[i] = zeile_md(c)
        zuletzt[i] = n
    # Nenner-Prüfung (Spec TF7 § 4.5) auf dem Ergebnis nach allen Eingabezeilen: eine spätere Eingabe, die nur
    # „angenommen“ senkt, darf kein „frueher“ darüber stehen lassen (Quote ≤ 100 %).
    for i, n in zuletzt.items():
        c = zellen(zeilen[i])
        if ZIFFERN.fullmatch(c[17]) and not (ZIFFERN.fullmatch(c[12]) and int(c[12]) >= int(c[17])):
            sys.exit(f"Eingabezeile {n}: „frueher“ braucht „angenommen“ als Ganzzahl ≥ frueher, in #{c[0]} steht "
                     f"angenommen „{c[12]}“ und frueher {c[17]}. Nichts geschrieben.")
    schreibe(pfad, zeilen, vorher)
    print(f"{len(eintraege)} Zeilen bewertet.")


# ---------- tests-im-diff ----------

GH_TIMEOUT_STANDARD = 120.0
GH_LIMIT = 1000
GH_FELDER = "repository,number,state,createdAt,body"
HERKUNFT = re.compile(r"#*\s*Herkunft:\s*auto-feature")
WERT = re.compile(r"Test \+([0-9]+)\s*·\s*Code \+([0-9]+)\s*·\s*Verhältnis")
KEIN_KONTO = "keins angegeben (gh-Umgebung)"


class GhFehler(Exception):
    """gh fehlt, hängt, scheitert oder liefert ein unerwartetes Format; der Text nennt den Grund."""


def gh_timeout():
    roh = os.environ.get("AGENT_STATS_GH_TIMEOUT")
    if roh is None:
        return GH_TIMEOUT_STANDARD
    t = timeout_wert(roh)
    if t is None:
        print(f"AGENT_STATS_GH_TIMEOUT={roh!r} ungültig (Zahl in Sekunden, größer 0 und höchstens {TIMEOUT_MAX:g} "
              f"erwartet): Standard {GH_TIMEOUT_STANDARD:g} s.", file=sys.stderr)
        return GH_TIMEOUT_STANDARD
    return t


def gh_aufruf(args, timeout, token=None):
    """stdout eines gh-Aufrufs. Die Umgebung wird je Aufruf kopiert, das Token steht nur dort (nie in os.environ
    und nie in einer Meldung)."""
    programm = os.environ.get("AGENT_STATS_GH") or "gh"
    env = dict(os.environ)
    if token is not None:
        env["GH_TOKEN"] = token
    try:
        r = subprocess.run([programm, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        raise GhFehler(f"gh {' '.join(args[:2])} antwortet nicht innerhalb von {timeout:g} s "
                       f"(AGENT_STATS_GH_TIMEOUT)") from None
    except OSError as e:
        raise GhFehler(f"gh nicht ausführbar ({programm}): {e.strerror or e}") from None
    if r.returncode != 0:
        # Der Grund steht oft erst in Zeile 2: alle Zeilen, einzeilig, gekürzt. Ein Token, das gh selbst
        # ausgäbe, wird vorher geschwärzt (nach dem Kürzen könnte ein Rest davon stehen bleiben).
        grund = " ".join(r.stderr.split())
        if token:
            grund = grund.replace(token, "***")
        grund = grund[:300] or "ohne Meldung"
        raise GhFehler(f"gh {' '.join(args[:2])} endete mit Exit {r.returncode}: {grund}")
    return r.stdout


def pr_eintrag(e):
    """Prüft einen Treffer von `gh search prs --json …` und gibt (Repo, Nummer, Status, Datum UTC, Body) zurück."""
    if not isinstance(e, dict):
        raise ValueError("kein JSON-Objekt")
    repo = e.get("repository")
    name = repo.get("nameWithOwner") if isinstance(repo, dict) else None
    if not isinstance(name, str) or not name:
        raise ValueError("repository.nameWithOwner fehlt oder ist kein Text")
    if type(e.get("number")) is not int:  # kein Boolean, kein Text
        raise ValueError("number ist keine Ganzzahl")
    status = e.get("state")
    if not isinstance(status, str) or status.lower() not in ("open", "merged", "closed"):
        raise ValueError(f"state {status!r} unbekannt (open, merged, closed erwartet)")
    erstellt = e.get("createdAt")
    if not isinstance(erstellt, str):
        raise ValueError("createdAt fehlt oder ist kein Text")
    try:
        zeit = dt.datetime.fromisoformat(erstellt[:-1] + "+00:00" if erstellt.endswith("Z") else erstellt)
    except ValueError:
        raise ValueError(f"createdAt {erstellt!r} ist kein ISO-8601-Datum") from None
    # Datum immer in UTC, nie in der Ortszeit (ohne Zeitzone gilt UTC).
    datum = (zeit.astimezone(dt.timezone.utc) if zeit.tzinfo is not None else zeit).date()
    body = e.get("body")
    if body is not None and not isinstance(body, str):
        raise ValueError("body ist weder Text noch null")
    return name, e["number"], status.lower(), datum, body or ""


def lies_owner(owner, konto, timeout):
    """Alle Treffer eines Owners als geprüfte Einträge; GhFehler bei jedem Problem."""
    token = None
    if konto:
        token = gh_aufruf(["auth", "token", "--user", konto], timeout).strip()
        if not token:  # GH_TOKEN="" ließe gh im aktiven Konto weitersuchen
            raise GhFehler("gh auth token lieferte keinen Token (leere Ausgabe)")
    ausgabe = gh_aufruf(["search", "prs", "Tests im Diff", "--owner", owner, "--limit", str(GH_LIMIT),
                         "--json", GH_FELDER], timeout, token)
    try:
        treffer = json.loads(ausgabe)
    except ValueError:
        raise GhFehler("Ausgabe ist kein JSON (Format von gh geändert?)") from None
    if not isinstance(treffer, list):
        raise GhFehler("Ausgabe ist kein JSON-Array (Format von gh geändert?)")
    if len(treffer) >= GH_LIMIT:
        raise GhFehler(f"Limit {GH_LIMIT} erreicht, Ergebnis unvollständig")
    out = []
    for i, e in enumerate(treffer, 1):
        try:
            out.append(pr_eintrag(e))
        except ValueError as ex:
            raise GhFehler(f"Treffer {i}: {ex} (Format von gh geändert?)") from None
    return out


def zahl_text(x):
    return "–" if x is None else f"{x:.2f}".replace(".", ",")


def stichtag_datum(text):
    """YYYY-MM-DD als gültiges Datum; fromisoformat allein ließe in neueren Pythons auch „20261202“ zu."""
    try:
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
            raise ValueError(text)
        return dt.date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"Stichtag {text!r} ungültig: gültiges Datum als YYYY-MM-DD erwartet") from None


def owner_konto(text):
    """„owner“ oder „owner:konto“ (Konto leer = keins); der Owner darf nicht leer sein, sonst suchte gh überall."""
    owner, _, konto = text.partition(":")
    if not owner.strip():
        raise argparse.ArgumentTypeError(f"{text!r}: Owner fehlt (Form <owner>[:<konto>])")
    return owner.strip(), konto.strip()


def zaehle(gelesen, stichtag):
    """(gezaehlt, gruende): gezaehlt = [(Repo, Zeitraum, Test, Code)]. Je PR genau ein Grund, in dieser
    Reihenfolge: Dublette (Repo und Nummer schon gesehen, auch über einen anderen Owner), geschlossen (nicht
    gemergt), ohne Herkunft (erste nicht leere Zeile des Bodies), ohne Wertzeile. Code +0 zählt mit, aber ohne
    Verhältnis."""
    gesehen, gezaehlt = set(), []
    gruende = {"geschlossen": 0, "ohne Herkunft auto-feature": 0, "ohne Wertzeile": 0, "Dubletten": 0}
    for _, treffer in gelesen:
        for repo, nr, status, datum, body in treffer:
            if (repo.lower(), nr) in gesehen:
                gruende["Dubletten"] += 1
                continue
            gesehen.add((repo.lower(), nr))
            erste = next((z.strip() for z in body.splitlines() if z.strip()), "")
            wert = WERT.search(body)  # der erste im ganzen Body; das Verhältnis wird neu gerechnet, nicht gelesen
            if status == "closed":
                gruende["geschlossen"] += 1
            elif not HERKUNFT.fullmatch(erste):
                gruende["ohne Herkunft auto-feature"] += 1
            elif not wert:
                gruende["ohne Wertzeile"] += 1
            else:
                zeitraum = "alle" if stichtag is None else ("vor " if datum < stichtag else "ab ") + str(stichtag)
                gezaehlt.append((repo, zeitraum, int(wert.group(1)), int(wert.group(2))))
    return gezaehlt, gruende


def kennzahlen(paare):
    """n (nur Code > 0), Median, gepoolt (Σ Test / Σ Code) und Anzahl Code +0 aus (Test, Code)-Paaren."""
    mit = [(t, c) for t, c in paare if c > 0]
    median = statistics.median(t / c for t, c in mit) if mit else None
    gepoolt = sum(t for t, _ in mit) / sum(c for _, c in mit) if mit else None
    return len(mit), median, gepoolt, len(paare) - len(mit)


def cmd_tests_im_diff(a):
    stichtag = a.stichtag
    timeout = gh_timeout()
    gelesen = []  # erst alle Owner lesen: bei einem Fehler gibt es keine Teil-Tabelle
    for owner, konto in a.owner:
        wer = f"Owner {owner}, Konto: {konto or KEIN_KONTO}"
        try:
            gelesen.append((wer, lies_owner(owner, konto, timeout)))
        except GhFehler as e:
            sys.exit(f"tests-im-diff abgebrochen, keine Tabelle. {wer}: {e}")
    gezaehlt, gruende = zaehle(gelesen, stichtag)
    zeitraeume = ["alle"] if stichtag is None else [f"vor {stichtag}", f"ab {stichtag}"]
    kopf = ["Repo", "Zeitraum", "n", "Median Verhältnis", "gepoolt (Σ Test / Σ Code)", "Code +0"]
    zeilen = [zeile_md(kopf), zeile_md(["---"] * len(kopf))]
    for repo in [*sorted({r for r, *_ in gezaehlt}), "gesamt"]:
        for zeitraum in zeitraeume:
            paare = [(t, c) for r, z, t, c in gezaehlt if z == zeitraum and repo in (r, "gesamt")]
            n, median, gepoolt, code0 = kennzahlen(paare)
            zeilen.append(zeile_md([repo, zeitraum, n, zahl_text(median), zahl_text(gepoolt), code0]))
    for wer, treffer in gelesen:
        # Ein Konto ohne Zugriff filtert still: die Trefferzahl je Owner und Konto zeigt es.
        print(f"{wer}: {len(treffer)} Treffer.", file=sys.stderr)
    print("Nicht gezählt: " + ", ".join(f"{n} {grund}" for grund, n in gruende.items()) + ".", file=sys.stderr)
    if not any(c > 0 for *_, c in gezaehlt):
        print("Gesamt n = 0: Owner, Zugriff des Kontos (private Repos, SSO) und Suchbegriff prüfen.", file=sys.stderr)
    print("\n".join(zeilen))


# ---- typ: Agent-Typ und Rolle nach der Effort-Regel (Spec TF3 § 4.6) -------------------------------------------------

TYP_ROLLEN = ("spec-review", "plan-review", "impl", "task-review", "re-review", "fix", "haertung", "fix-haertung",
              "design-pass", "abnahme", "fix-abnahme")
TYP_BEREICHE = ("db", "sperre", "job", "zustandsautomat", "migration", "rawsql")
# Pflichtargumente je Rolle (`--tf` steht in der Beschreibung jeder Rolle)
TYP_PFLICHT = {"spec-review": ("tf", "runde"), "plan-review": ("tf", "runde"), "impl": ("tf", "task"),
               "task-review": ("tf", "task"), "re-review": ("tf", "task", "korrektur"),
               "fix": ("tf", "task", "kontext"), "haertung": ("tf",), "fix-haertung": ("tf",),
               "design-pass": ("tf",), "abnahme": ("tf",), "fix-abnahme": ("tf",)}
ABNAHME_MAX_RUNDE = 2  # eine Abnahme und höchstens eine erneute (Spec TF6 § 4.8)
# Impl in diesen Bereichen bleibt `Impl` auf sonnet-xhigh, außerhalb der Messphase Implementierer; derselbe Satz
# entscheidet, ob ein Fix die Messfähigkeit eines `Impl-M`-Tasks bricht.
BEREICHE_OHNE_MESSUNG = {"sperre", "migration", "zustandsautomat"}
BEREICHE_TASK_REVIEW_XHIGH = {"sperre", "migration"}
FIX_KONTEXT_GRENZE = 250000  # „etwa 250k“ der Effort-Regel; darüber schreibt ein frischer Fixer
TYP_ID = re.compile(r"[A-Za-z0-9+._-]+(?: [A-Za-z0-9+._-]+)*")  # ohne Anführungszeichen: die Ausgabezeile quotet


class TypFehler(Exception):
    """Pflichtargument fehlt oder Widerspruch: Exit 2 mit Meldung."""


def typ_tf(text):
    if not re.fullmatch(r"TF\d+[A-Za-z0-9_]*", text):
        raise argparse.ArgumentTypeError(f"{text!r}: TF<n> mit Ziffer erwartet (z. B. TF3, TF2a)")
    return text


def typ_task(text):
    if not TYP_ID.fullmatch(text) or not re.search(r"\d", text):
        raise argparse.ArgumentTypeError(f"{text!r}: Task-ID mit Ziffer ohne Sonderzeichen erwartet "
                                         "(z. B. T2, T2a, T1+T2)")
    return text


def typ_zahl(minimum, maximum=None):
    """Ganzzahl-Typ für argparse mit Grenzen; außerhalb endet `typ` mit Exit 2."""
    def pruefe(text):
        try:
            wert = int(text)
        except ValueError:
            raise argparse.ArgumentTypeError(f"{text!r}: Ganzzahl erwartet") from None
        if wert < minimum or (maximum is not None and wert > maximum):
            bereich = f"mindestens {minimum}" if maximum is None else f"{minimum} bis {maximum}"
            raise argparse.ArgumentTypeError(f"{wert}: {bereich} erwartet")
        return wert
    return pruefe


def typ_bereiche(text):
    liste = [b for b in text.split(",") if b]
    unbekannt = [b for b in liste if b not in TYP_BEREICHE]
    if unbekannt:
        raise argparse.ArgumentTypeError(f"{', '.join(unbekannt)}: unbekannter Bereich "
                                         f"(erlaubt: {', '.join(TYP_BEREICHE)})")
    return liste


def erste_zahl(text):
    """Erste Ziffernfolge („TF2a“ → 2, „T1+T2“ → 1, „TF10“ → 10), die Parität der Messphasen."""
    return int(re.search(r"\d+", text).group())


def typ_fuer(a):
    """Agent-Typ und Rolle nach der Effort-Regel; `a` trägt die Argumente von `typ`. Wirft `TypFehler`."""
    for name in TYP_PFLICHT[a.rolle]:
        if getattr(a, name) is None:
            raise TypFehler(f"typ {a.rolle}: --{name.replace('_', '-')} fehlt")
    bereiche = set(a.bereiche or ())
    if a.mechanisch and bereiche:
        raise TypFehler("--mechanisch widerspricht --bereiche: ein Task mit Bereich ist nicht mechanisch "
                        "(Zweifelsregel der Effort-Regel); --mechanisch oder --bereiche weglassen")
    if a.impl and a.impl_typ:
        raise TypFehler("--impl widerspricht --impl-typ: Messphasen-Rolle (--impl) oder Typ außerhalb der "
                        "Messphase (--impl-typ) angeben, nicht beides")
    ergebnis = {}
    if a.rolle in ("spec-review", "plan-review"):
        gerade = erste_zahl(a.tf) % 2 == 0  # Messphase Opus-Effort: gerade TF-Nummer opus-high mit Rolle …-H
        titel = "Spec-Review" if a.rolle == "spec-review" else "Plan-Review"
        typ = "opus-high" if gerade else "opus-xhigh"
        name = f"{titel}{'-H' if gerade else ''} R{a.runde}"
    elif a.rolle == "impl":
        if a.mechanisch:
            typ, name = "sonnet-high", f"Impl {a.task}"
        elif bereiche & BEREICHE_OHNE_MESSUNG:
            typ, name = "sonnet-xhigh", f"Impl {a.task}"
        elif erste_zahl(a.task) % 2 == 0:  # Messphase Implementierer: gerade Impl-M auf sonnet-high
            typ, name = "sonnet-high", f"Impl-M {a.task}"
        else:
            typ, name = "sonnet-xhigh", f"Impl-V {a.task}"
    elif a.rolle == "task-review":
        typ = "sonnet-xhigh" if bereiche & BEREICHE_TASK_REVIEW_XHIGH else "sonnet-high"
        name = f"Task-Review {a.task}"
    elif a.rolle == "re-review":
        typ, name = "sonnet-high", f"Re-Review {a.task} R{a.korrektur}"
    elif a.rolle == "fix":
        typ, name, ergebnis = typ_fuer_fix(a, bereiche)
    elif a.rolle == "abnahme":
        if a.runde is not None and a.runde > ABNAHME_MAX_RUNDE:
            raise TypFehler(f"typ abnahme: --runde {a.runde} nicht erlaubt, höchstens {ABNAHME_MAX_RUNDE} "
                            "(eine Abnahme und höchstens eine erneute)")
        typ, name = "sonnet-high", f"Abnahme R{a.runde}" if a.runde and a.runde > 1 else "Abnahme"
    else:  # haertung, fix-haertung, design-pass, fix-abnahme: immer sonnet-xhigh
        typ, name = "sonnet-xhigh", {"haertung": "Härtung", "fix-haertung": "Fix Härtung",
                                     "design-pass": "Design-Pass", "fix-abnahme": "Fix Abnahme"}[a.rolle]
    return {"typ": typ, "model": TYPEN[typ][0], "rolle": name, "beschreibung": f"{a.tf} {name}", **ergebnis}


def typ_fuer_fix(a, bereiche):
    """(Typ, Rolle, weg/danach/hinweis) eines Fixes: Fortsetzung des Implementierers bis 250k Kontext, sonst frischer
    Fixer mit dessen Typ; Ausnahme mit frischem sonnet-xhigh-Fixer und vollem Task-Review."""
    if a.impl is None and a.impl_typ is None:
        raise TypFehler("typ fix: --impl Impl-M|Impl-V oder --impl-typ sonnet-high|sonnet-xhigh fehlt")
    if a.impl == "Impl":
        raise TypFehler("typ fix: --impl Impl nennt keinen Typ; --impl-typ sonnet-high|sonnet-xhigh angeben")
    impl_rolle, impl_typ = ({"Impl-M": ("Impl-M", "sonnet-high"), "Impl-V": ("Impl-V", "sonnet-xhigh")}[a.impl]
                            if a.impl else ("Impl", a.impl_typ))
    if impl_rolle == "Impl-M":  # in der Messphase gilt die Ausnahme nur bei Sperren, Migrationen, Zustandsautomaten
        ausnahme = bool(bereiche & BEREICHE_OHNE_MESSUNG)
    else:  # nur ein sonnet-high-Implementierer wird für neue Logik oder einen xhigh-Bereich ersetzt
        ausnahme = impl_typ == "sonnet-high" and (a.neue_logik or bool(bereiche))
    if ausnahme:
        ergebnis = {"weg": "frisch", "danach": "task-review"}
        if impl_rolle == "Impl-M":
            ergebnis["hinweis"] = "Impl-M-Zeile auf abgebrochen setzen"
        return "sonnet-xhigh", f"Fix {a.task}", ergebnis
    if a.kontext <= FIX_KONTEXT_GRENZE:
        return impl_typ, f"{impl_rolle} {a.task}", {"weg": "fortsetzung", "danach": "re-review"}
    return impl_typ, f"Fix {a.task}", {"weg": "frisch", "danach": "re-review"}


def cmd_typ(a):
    try:
        t = typ_fuer(a)
    except TypFehler as e:
        print(f"agent-stats.py: {e}", file=sys.stderr)
        sys.exit(2)
    zeile = [f"typ={t['typ']}", f"model={t['model']}", f'rolle="{t["rolle"]}"', f'beschreibung="{t["beschreibung"]}"']
    for schluessel in ("weg", "danach"):
        if schluessel in t:
            zeile.append(f"{schluessel}={t[schluessel]}")
    if "hinweis" in t:
        zeile.append(f'hinweis="{t["hinweis"]}"')
    print(" ".join(zeile))


def main():
    # Ein- und Ausgabe immer UTF-8, nicht nach Locale: Tabellen und Meldungen tragen „–“, „Σ“ und „Δ“, und `bewerte`
    # liest UTF-8 von stdin. Unter einer Nicht-UTF-8-Locale bräche die Ausgabe sonst mit UnicodeEncodeError ab, und
    # Umlaute aus stdin landeten als Zeichensalat in der Datei. Dateien öffnet das Skript ohnehin mit UTF-8.
    for strom in (sys.stdin, sys.stdout, sys.stderr):
        strom.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("add", help="eine Zeile eintragen (legt die Datei bei Bedarf an)")
    s.add_argument("datei")
    s.add_argument("--rolle", required=True)
    s.add_argument("--typ", required=True, help="Agent-Typ, z. B. opus-xhigh, sonnet-high")
    s.add_argument("--tokens", required=True, help="subagent_tokens aus <usage>, sonst n/a")
    s.add_argument("--dauer", type=int, help="duration_ms")
    s.add_argument("--tool-uses", type=int)
    s.add_argument("--tf", default="–")
    s.add_argument("--zeit")
    s.add_argument("--modell")
    s.add_argument("--effort")
    s.add_argument("--bwk", default="–")
    s.add_argument("--angenommen", default="–")
    s.add_argument("--betrieb", default="–", help="betriebsrelevant, Format „n: Stichwort; …“")
    s.add_argument("--fix-runden", default="–")
    s.add_argument("--status", default="fertig")
    s.add_argument("--fortsetzung-von", type=int, help="# der Erstzeile bei SendMessage-Fortsetzung")
    s.add_argument("--kopf", action="append", default=[], help="Kopfzeile bei neuer Datei (mehrfach)")
    s.set_defaults(fn=cmd_add)

    s = sub.add_parser("summarize", help="Auswertung je Rolle einer Datei")
    s.add_argument("datei")
    s.add_argument("--write", action="store_true", help="eigenen markierten Block schreiben bzw. ersetzen; ein alter, unmarkierter Abschnitt bleibt stehen")
    s.set_defaults(fn=cmd_summarize)

    s = sub.add_parser("summarize-all", help="Auswertung über alle Dateien")
    s.add_argument("--root", default="~/.claude/agent-stats")
    s.add_argument("--seit", help="nur Dateien ab diesem Datum (Dateiname YYYY-MM-DD-…)")
    s.add_argument("--nach-version", action="store_true", help="je Skill-Stand eine eigene Auswertung")
    s.add_argument("--repos", action="append", default=[],
                   help="Ordner, unter dem *-agent-stats.md aus Repos (auto-feature) gesucht werden; mehrfach. "
                        "Zusätzlich AGENT_STATS_REPOS (mit : getrennt). Worktree-Kopien zählen einmal")
    s.set_defaults(fn=cmd_summarize_all)

    s = sub.add_parser("stamp", help="Skill-Stand in den Kopf schreiben (Nachtrag, Handdateien)")
    s.add_argument("datei")
    s.add_argument("--stand", help="Stand-Text; ohne Angabe der aktuelle Checkout")
    s.add_argument("--hinweis", help="Zusatz hinter „ · “, z. B. „nachgetragen aus dem Reflog“")
    s.add_argument("--ersetzen", action="store_true", help="vorhandene Stand-Zeilen ersetzen")
    s.set_defaults(fn=cmd_stamp)

    s = sub.add_parser("threads", help="Tokens von Threads aus ihren Transkripten")
    s.add_argument("ids", nargs="+", help="local_…-ID der Desktop-App, CLI-Session-UUID oder self")
    s.add_argument("--subagents", action="store_true", help="Subagenten je Thread einzeln aufführen")
    s.add_argument("--md", action="store_true", help="als Markdown-Tabelle")
    s.set_defaults(fn=cmd_threads)

    s = sub.add_parser("import", help="fertige Subagenten einer Session aus den Transkripten eintragen")
    s.add_argument("datei")
    s.add_argument("session", help="local_…-ID der Desktop-App, CLI-Session-UUID oder self")
    s.add_argument("--tf", action="append", default=[],
                   help="nur Agenten dieses TF (TF2, 12 bzw. PR12, FF, audit; mehrfach): Pflicht, wenn die "
                        "Session mehrere Statistik-Dateien führt")
    s.add_argument("--kopf", action="append", default=[], help="Kopfzeile bei neuer Datei (mehrfach)")
    s.set_defaults(fn=cmd_import)

    s = sub.add_parser("bewerte", help="B/W/K, angenommen, betriebsrelevant u. a. aus JSON-Zeilen (stdin)")
    s.add_argument("datei")
    s.set_defaults(fn=cmd_bewerte)

    s = sub.add_parser("tests-im-diff", help="Testverhältnis aus den PR-Bodies der auto-feature-PRs (gh)")
    s.add_argument("--owner", action="append", required=True, type=owner_konto, metavar="OWNER[:KONTO]",
                   help="GitHub-Owner, optional mit gh-Konto (Token aus `gh auth token --user`); mehrfach")
    s.add_argument("--stichtag", type=stichtag_datum, metavar="YYYY-MM-DD", help="getrennt nach Erstellung vor und ab diesem Datum (UTC)")
    s.set_defaults(fn=cmd_tests_im_diff)

    s = sub.add_parser("typ", help="Agent-Typ und Rolle nach der Effort-Regel (eine Zeile, Spec TF3 § 4.6)")
    s.add_argument("rolle", choices=TYP_ROLLEN)
    s.add_argument("--tf", type=typ_tf, metavar="TF<n>")
    s.add_argument("--task", type=typ_task, metavar="T<n>", help="Task-ID unverändert (T2a, T1+T2); die Parität gilt für die erste Ziffernfolge")
    s.add_argument("--runde", type=typ_zahl(1), help="Review-Runde (spec-review, plan-review); Abnahme-Runde 1 oder 2 (abnahme, ab 2 mit R<r>)")
    s.add_argument("--korrektur", type=typ_zahl(1, 2), help="Korrekturdurchlauf 1 oder 2 (re-review)")
    s.add_argument("--bereiche", type=typ_bereiche, metavar=",".join(TYP_BEREICHE),
                   help="Bereiche des Tasks, bei fix die des Fixes (mit , getrennt)")
    s.add_argument("--mechanisch", action="store_true", help="Task ohne neue Verzweigung, Invariante oder Abfrage")
    s.add_argument("--impl", choices=("Impl", "Impl-M", "Impl-V"), help="Messphasen-Rolle des Implementierers (fix)")
    s.add_argument("--impl-typ", choices=("sonnet-high", "sonnet-xhigh"), help="Typ des Implementierers außerhalb der Messphase (fix)")
    s.add_argument("--kontext", type=typ_zahl(0), help="subagent_tokens der letzten Notification des Implementierers (fix)")
    s.add_argument("--neue-logik", action="store_true", help="der Fix bringt eine neue Verzweigung, Invariante oder Abfrage")
    s.set_defaults(fn=cmd_typ)

    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
