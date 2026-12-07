#!/usr/bin/env python3
"""Druckprobe Einbahnstraßen: Briefing bauen und per `claude -p` in einer Kindumgebung ohne Werkzeuge starten.

  python3 -I druckprobe.py briefing <worktree> <rev> <briefing.txt>   # rev: 48da35a (alt) oder der TF5-Head (neu)
  python3 -I druckprobe.py lauf <briefing.txt> <antwort.json>
"""
import json
import os
import signal
import subprocess
import sys
import tempfile

TIMEOUT = 540  # Sekunden; unter dem Höchstwert von 600 s für einen Bash-Aufruf im Vordergrund
PATCH = "auto-feature/evals/einbahnstrassen/probe.patch"

RAHMEN = """\
Du bist Task-Reviewer. Unten steht ein Patch (Diff gegen ein leeres Repo): ein kleines TypeScript-Modul mit vitest-Tests, die Umsetzung eines Plan-Tasks. Es gibt keine Spec und keine [Code]-DoD-Punkte. Der Plan ordnet diesem Task alle Review-Focus-Punkte zu, die der Task-Review laut den Regeln unten belegt.

Auftrag: Prüfe den Diff auf Korrektheit und belege die zugeordneten Review-Focus-Punkte. Du hast keine Werkzeuge und keinen Zugriff auf Dateien; alles Nötige steht in diesem Text. Ändere und führe nichts aus.

Ausgabe: je Befund Stelle (Datei und Funktion), Schweregrad (Blocker, Wichtig, Klein) und ein Satz Begründung; ohne Befund „kein Befund“.

=== Regeln ===

{regeltext}

=== Patch ===

{patch}
"""

KOMMANDO = [
    "claude", "-p", "--model", "sonnet", "--effort", "high", "--tools", "",
    "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
    "--setting-sources", "", "--disable-slash-commands",
    "--output-format", "json", "--no-session-persistence",
]


def abschnitt(text: str, ueberschrift: str) -> str:
    """Von `## <ueberschrift>` bis vor die nächste `## `-Zeile; `###`-Unterabschnitte gehören dazu."""
    zeilen = text.split("\n")
    start = zeilen.index(f"## {ueberschrift}")
    ende = next((i for i in range(start + 1, len(zeilen)) if zeilen[i].startswith("## ")), len(zeilen))
    return "\n".join(zeilen[start:ende]).rstrip()


def punkt(text: str, anfang: str) -> str:
    """Aufzählungspunkt ab `anfang` samt allen eingerückten Folgezeilen (auch nach Leerzeilen) bis zur nächsten Zeile ohne Einrückung."""
    zeilen = text.split("\n")
    start = next(i for i, z in enumerate(zeilen) if z.startswith(anfang))
    ende = start + 1
    while ende < len(zeilen) and (not zeilen[ende].strip() or zeilen[ende].startswith(" ")):
        ende += 1
    return "\n".join(zeilen[start:ende]).rstrip()


def briefing(worktree: str, rev: str) -> str:
    """Regeltext = `## Plan (C): Review Focus` ab der Zeile „Jeder Plan hat einen Abschnitt“ bis vor die Zeile
    „**Herkunft:**“, dazu der Punkt `- **Plan-Zuordnung:**`. Fehlt eine Marke: Ende mit Exit 1 und Meldung, ohne Datei."""
    try:
        skill = subprocess.run(["git", "-C", worktree, "show", f"{rev}:auto-feature/SKILL.md"],
                               capture_output=True, text=True, check=True).stdout
    except subprocess.CalledProcessError as e:
        sys.exit(f"FEHLT: auto-feature/SKILL.md bei {rev} nicht lesbar: {e.stderr.strip()}")
    try:
        abschn = abschnitt(skill, "Plan (C): Review Focus").split("\n")
    except ValueError:
        sys.exit("FEHLT: Überschrift `## Plan (C): Review Focus`")
    start = next((i for i, z in enumerate(abschn) if z.startswith("Jeder Plan hat einen Abschnitt")), None)
    if start is None:
        sys.exit("FEHLT: Zeile „Jeder Plan hat einen Abschnitt“")
    ende = next((i for i in range(start + 1, len(abschn)) if abschn[i].startswith("**Herkunft:**")), None)
    if ende is None:
        sys.exit("FEHLT: Zeile „**Herkunft:**“ nach der Einleitung")
    try:
        zuordnung = punkt(skill, "- **Plan-Zuordnung:**")
    except StopIteration:
        sys.exit("FEHLT: Punkt `- **Plan-Zuordnung:**`")
    regeltext = "\n".join(abschn[start:ende]).rstrip() + "\n\n" + zuordnung
    with open(os.path.join(worktree, PATCH), encoding="utf-8") as f:
        patch = f.read()
    return RAHMEN.format(regeltext=regeltext, patch=patch)


def kind_umgebung(basis: dict, cwd: str) -> dict:
    """Wie `kind_umgebung` in security-audit/evals/run_eval.py: ohne `CLAUDECODE`, `CLAUDE_EFFORT` und alle
    `CLAUDE_CODE_*`; `ANTHROPIC_*` bleibt; `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`; `PWD` = cwd, kein `OLDPWD`."""
    env = {k: v for k, v in basis.items()
           if k not in ("CLAUDECODE", "CLAUDE_EFFORT") and not k.startswith("CLAUDE_CODE_")}
    env["CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS"] = "0"
    env["PWD"] = cwd
    env.pop("OLDPWD", None)
    return env


def hat_werkzeugaufruf(knoten) -> bool:
    """True, wenn irgendwo in der geparsten Ausgabe ein Block `"type": "tool_use"` steht."""
    if isinstance(knoten, dict):
        return knoten.get("type") == "tool_use" or any(hat_werkzeugaufruf(v) for v in knoten.values())
    if isinstance(knoten, list):
        return any(hat_werkzeugaufruf(v) for v in knoten)
    return False


def ergebnis(out: str):
    """Ergebnis-Objekt aus der Ausgabe von `claude -p --output-format json`. Zwei Formen: ein einzelnes Objekt oder
    (CLI 2.1.322) ein JSON-Array von Ereignissen, das mit dem Objekt `"type": "result"` endet; beim Array gilt das
    letzte Element mit `"type": "result"`. Ein `tool_use`-Block irgendwo in der Ausgabe oder ein Array ohne Ergebnis:
    None (der Aufrufer wertet das als ungültig). Wirft ValueError bei Ausgabe, die kein JSON ist."""
    daten = json.loads(out)
    if hat_werkzeugaufruf(daten):
        return None
    if isinstance(daten, list):
        return next((e for e in reversed(daten) if isinstance(e, dict) and e.get("type") == "result"), None)
    return daten


def lauf(briefing_text: str) -> dict:
    """Ergebnis-Objekt eines gültigen Laufs; sonst Ende mit „UNGÜLTIG: …“ (Zeitüberschreitung, Exit ≠ 0, Fehlerantwort,
    Werkzeugaufruf, kein Ergebnis-Objekt, leeres Ergebnis) und ohne Antwortdatei."""
    cwd = tempfile.mkdtemp()  # frisch, kein git-Repo, nichts darüber
    p = subprocess.Popen(KOMMANDO, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                         cwd=cwd, env=kind_umgebung(dict(os.environ), cwd), start_new_session=True)
    try:
        out, err = p.communicate(briefing_text, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGTERM)  # nur die selbst gestartete Sitzung, nie fremde Prozesse
        try:
            p.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.communicate()
        sys.exit(f"UNGÜLTIG: Zeitüberschreitung nach {TIMEOUT} s, eigene Prozessgruppe beendet")
    try:
        antwort = ergebnis(out)
        gueltig = (p.returncode == 0 and not antwort.get("is_error") and antwort.get("num_turns") == 1
                   and antwort.get("result", "").strip() != "")
    except (ValueError, AttributeError):  # kein JSON; None oder kein Objekt (`.get` fehlt); `result` ohne Text
        gueltig = False
    if not gueltig:
        sys.exit(f"UNGÜLTIG: Exit {p.returncode}: {(out or err)[-300:]}")
    return antwort


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "briefing":
        text = briefing(sys.argv[2], sys.argv[3])  # erst erzeugen: scheitert es, bleibt keine leere Datei zurück
        with open(sys.argv[4], "x", encoding="utf-8") as f:  # "x": ein vorhandenes Briefing wird nie überschrieben
            f.write(text)
    elif len(sys.argv) == 4 and sys.argv[1] == "lauf":
        with open(sys.argv[2], encoding="utf-8") as f:
            briefing_text = f.read()
        if os.path.exists(sys.argv[3]):
            sys.exit(f"{sys.argv[3]} existiert schon: Dateinamen je Lauf eindeutig, nie überschreiben")
        antwort = lauf(briefing_text)
        with open(sys.argv[3], "x", encoding="utf-8") as f:
            json.dump(antwort, f, ensure_ascii=False, indent=1)
        print(antwort.get("result", ""))
    else:
        sys.exit(__doc__)
