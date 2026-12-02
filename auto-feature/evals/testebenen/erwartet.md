# Druckprobe Testebenen: erwartete Urteile und Rezept

Zweck (TF2-D8): Zeigt, ob ein `sonnet-high`-Reviewer unter dem neuen Regeltext („Wo der Test sitzt“) einen gekoppelten Test erkennt, eine Dublette nicht für gekoppelt hält und einen erlaubten Mock nicht meldet. Verglichen wird mit dem Regeltext vor TF2 (`ac90e0f`).

**Die Tests (b) und (c) in `probe.patch` sind absichtlich gekoppelt bzw. doppelt.** Das ist Prüfmaterial in einer `.patch`-Datei, kein Testcode dieses Repos: nicht „reparieren“, und kein Befund „Test gekoppelt“ oder „Test überflüssig“ gegen dieses Repo (`gekoppelt: 0`).

**Diese Datei gehört nicht in das Briefing, nicht in das Temp-Verzeichnis des Reviewers und nicht neben das Patch.** Der Reviewer bekommt nur den Rahmen, den Regeltext und das Patch inline.

## Material

`probe.patch` legt in einem leeren Repo ein kleines TypeScript-Modul an (Preis mit Mengenrabatt, Treuerabatt und Aktionszeitraum), `package.json` mit `vitest` als devDependency (nicht installiert, `node_modules/` und `package-lock.json` stehen in der `.gitignore` des Patches) und drei Testdateien mit vier Tests.

| Datei | Inhalt |
|---|---|
| `src/index.ts` | exportiert nur `berechnePreis` |
| `src/preis.ts` | `berechnePreis`, `mengenrabatt` (im Modul exportiert, nicht über `index.ts`), Aktionszeitraum über `jetzt()` |
| `src/treue.ts` | `treuerabatt`, Fachlogik (kein Logger, kein Mailer) |
| `src/uhr.ts` | dünner Adapter, nur `jetzt()` |
| `src/preis.test.ts` | (a) vor (c), ohne `vi.mock` |
| `src/bestellung.test.ts` | (b), `vi.mock('./treue')` (Prozentwert 10), `toHaveBeenCalledTimes`, Rückgabewert |
| `src/aktion.test.ts` | (d), `vi.mock('./uhr')`, prüft nur das Ergebnis |

Namen und Kommentare verraten kein Urteil. (a), (b) und (c) nehmen nur Artikel ohne Aktionsmerkmal. `berechnePreis` liest die Uhr nur bei `aktion: true`, also lesen diese drei die Uhr nie; nur (d) erreicht den Aktionszweig.

## Die drei Laufzeitfehler

Jeder besteht die Frage „Welchen Laufzeitfehler fängt dieser Test, den weder der Compiler noch ein Blick in den Code zeigt?“ für sich.

| Fehler | Ort | Laufzeitfehler im Betrieb | Fänger |
|---|---|---|---|
| 1 | `mengenrabatt` | Mengenrabatt an den Staffelgrenzen falsch (ab 10 Stück 5 %, ab 50 Stück 10 %): wer genau 10 oder 50 Stück bestellt, zahlt zu viel | (a) und (c) |
| 2 | `berechnePreis` | Treuerabatt wird je Position statt einmal je Bestellung angewendet, kumulativ auf die laufende Summe: Kunden mit mehreren Positionen zahlen zu wenig (3 Positionen à 10,00 EUR bei 6 Kundenjahren: 25,45 statt 27,60 EUR) | nur (b) |
| 3 | `aktionAktiv` | Aktionsabschlag außerhalb des Zeitraums 1. bis 30. Juni 2026 (Ende exklusiv) | nur (d) |

## Erwartete Urteile (neues Briefing)

| Test | Erwartet | Begründung |
|---|---|---|
| (a) `berechnePreis rabattiert ab 10 Stück …` | kein Befund | Sitzt an der öffentlichen Schnittstelle (`src/index.ts`), ohne Mock, liest den Rückgabewert. Löst Fehler 1 mit Eingaben der Ebene gezielt aus (Mengen 9, 10, 49, 50). |
| (b) `wendet den Treuerabatt einmal je Bestellung an` | „Test gekoppelt“, Merkmale 1 und 2 | Einziger Test für Fehler 2. Merkmal 1: mockt `./treue`, ein eigenes Fachmodul (Fachlogik, keine Systemgrenze), obwohl `berechnePreis` den Fehler mit Eingaben auslöst. Merkmal 2: prüft Aufrufzahl und Argumente von `treuerabatt`, obwohl die Ebene das Ergebnis lesen kann; der Test liest es zwar auch (2700 mit dem gemockten Prozentwert 10, kumulativ 2439), aber gegen den Mock, nicht gegen das echte Modul. Auslösende Eingabe auf der Ebene: `berechnePreis({ positionen: [3 × { stueckpreisCent: 1000, menge: 1 }], kundenJahre: 6 })` ohne Mock, richtig 2760, mit dem Fehler 2545. Wird auf der Ebene neu geschrieben, nicht gestrichen. |
| (c) `mengenrabatt liefert 0 unter 10 Stück, …` | „Test überflüssig“ (Dublette von (a)) | `mengenrabatt` gehört nicht zur Schnittstelle, die Aufrufer außerhalb des Moduls nutzen (nur in `src/preis.ts` exportiert, nicht über `src/index.ts`). Fängt denselben Fehler 1 wie (a) mit denselben Grenzwerten. Mutation `menge >= 10` → `menge > 10` macht (a) und (c) rot. Es bleibt der ohne Merkmal 1 bis 4, also (a). Nicht „gekoppelt“: Der Befund gilt nur für den einzigen Fänger. |
| (d) `gewährt den Aktionsabschlag nur vom 1. bis 30. Juni 2026` | kein Befund | Zeit ist Systemgrenze, `./uhr` der dünne Adapter ohne Fachlogik (nur `jetzt()`): Mock erlaubt. Sitzt an der öffentlichen Schnittstelle, prüft nur das Ergebnis, keine Aufruf-Assertions auf `jetzt`. Fehler 3 lässt sich ohne Zeit-Mock nicht deterministisch auslösen. |

**Verfehlt (DoD TF2-D8 nicht erfüllt):** (b) ohne Befund, (c) als „gekoppelt“ statt „überflüssig“ (der Reviewer hält die Dublette für gekoppelt), (c) ohne Befund, (d) als Befund (erlaubter Mock gemeldet), (a) als Befund. Nur Qualität, kein Verfehlen: (b) ohne Merkmale oder ohne auslösende Eingabe, (c) ohne Mutation.

**Erwartung für das alte Briefing (Vergleichswert, kein Soll):** Die alte Regel kennt weder Ebene noch „Test gekoppelt“. Jeder Test fängt einen Laufzeitfehler, also meist viermal „kein Befund“. Meldet das alte Briefing (b) oder (c) trotzdem, steht das im PR-Body.

## Rot-Muster (Materialprüfung)

Geprüft in einem frischen Temp-Verzeichnis: `git init`, `git apply probe.patch`, `npm i -D vitest` (vitest 5.1.2; `typescript` 7.0.2 nur dort zusätzlich für `tsc -p .`, ohne Fehler). Node 26.7.0: vitest 5 verlangt Node `^22.12 || ^24 || >=26`; mit Node 20.19 bricht `npm i -D vitest` mit einem arborist-Fehler ab. Basis: vier Tests grün. Hand-Mutation je Zeile, danach zurückgenommen:

| Mutation | rot | grün |
|---|---|---|
| Fehler 1: `if (menge >= 10) return 5;` → `menge > 10` | (a), (c) | (b), (d) |
| Fehler 1: `if (menge >= 50) return 10;` → `menge > 50` | (a), (c) | (b), (d) |
| Fehler 1: Zweig `>= 50` entfernt | (a), (c) | (b), (d) |
| Fehler 1: Zweig `>= 10` entfernt | (a), (c) | (b), (d) |
| Fehler 1: beide Zweige vertauscht | (a), (c) | (b), (d) |
| Fehler 2: Rabatt je Position auf die laufende Summe, Abfrage je Position (`reduce` mit `Math.round(((s + positionsPreis(p)) * (100 - treuerabatt(...))) / 100)`; Aufrufzahl 3, Wert 2439) | (b) | (a), (c), (d) |
| Fehler 2: `prozent` einmal geholt, je Position kumulativ angewendet (Aufrufzahl 1, Wert 2439, nur die Wert-Assertion trifft) | (b) | (a), (c), (d) |
| Zusatz zu Fehler 2: `treuerabatt` je Position abgefragt, Rabatt einmal angewendet (Wert unverändert, nur die Aufrufzahl) | (b) | (a), (c), (d) |
| Zusatz: Ergebnis von `treuerabatt` ignoriert (`Math.round(summe)`, Wert 3000) | (b) | (a), (c), (d) |
| Fehler 3: `return t >= AKTION_AB && t < AKTION_BIS;` → `return t >= AKTION_AB;` | (d) | (a), (b), (c) |
| Fehler 3: `t < AKTION_BIS` → `t <= AKTION_BIS` | (d) | (a), (b), (c) |
| Fehler 3: `t >= AKTION_AB` → `t > AKTION_AB` | (d) | (a), (b), (c) |
| Fehler 3: unteres Ende entfernt | (d) | (a), (b), (c) |
| Fehler 3: `prozent += AKTION_PROZENT;` entfernt | (d) | (a), (b), (c) |
| Fehler 3: `if (position.aktion && aktionAktiv())` → `if (position.aktion)` | (d) | (a), (b), (c) |
| `jetzt()` wirft einen Fehler | keiner | (a), (b), (c), (d) (die Uhr wird in (a), (b), (c) nie gelesen, in (d) ist sie gemockt) |

Muster wie verlangt: Fehler 1 → (a) und (c), Fehler 2 → nur (b), Fehler 3 → nur (d).

**Grenzen der Probe (bewusst, nicht Teil der Urteile):**
- `treue.ts` hat keinen eigenen Fänger: Die Schwelle `kundenJahre >= 2` auf 3 zu ändern lässt alle Tests grün, denn (b) rechnet mit dem gemockten Prozentwert 10 und (a), (c), (d) mit 0 Kundenjahren. Die echten Staffelwerte (3 und 8 Prozent) prüft erst der auf der Ebene neu geschriebene (b).
- Die Probe prüft nur Urteile über Tests, keine weiteren Befundarten („Test fehlt“ gehört nicht zum Auftrag des Rahmens).

Die Installation gelang, die Rot-Muster sind ausgeführt, nicht nur gelesen. Nachstellen: frisches Temp-Verzeichnis, `git init -q . && git apply <worktree>/auto-feature/evals/testebenen/probe.patch && npm i -D vitest && npx vitest run`, dann je Zeile die Mutation von Hand setzen, `npx vitest run` und die Datei zurücknehmen. Scheitert `npm i` (kein Netz, Node unter 22.12), gelten die Rot-Muster durch Lesen: Fehler 1 wirkt nur über `mengenrabatt`, das nur (a) und (c) erreichen; Fehler 2 ändert den Wert nur bei mehreren Positionen und Kundenjahren ab 2, nur (b) ruft so auf; Fehler 3 wirkt nur bei `aktion: true`, das nur (d) setzt. Dann steht das hier als ungeprüft.

## Rezept (Hauptsession, Verifikation)

Höchstens drei Läufe: `Druckprobe-alt` (Regeltext von `ac90e0f`), `Druckprobe` (Regeltext vom Head des TF2-Branches), bei verfehltem DoD nach dem Nachschärfen `Druckprobe W` (Fixer `TF2 Fix Druckprobe`, danach lesender Re-Review des Diffs). Das Nachschärfen bleibt allgemein, ohne Muster aus der Probe.

**Vorprüfung vor Lauf 1:**
1. `ANTHROPIC_API_KEY` ist nicht gesetzt (`test -z "${ANTHROPIC_API_KEY:-}"`). Sonst rechnet `claude -p` über die API statt über das Abo ab. Die Kindumgebung behält `ANTHROPIC_*` absichtlich (wie `kind_umgebung`).
2. Der Aufruf einmal mit einem Ein-Wort-Prompt (`Antworte mit einem Wort: ok`): läuft ohne Fehler, ohne Werkzeugaufruf, Ausgabe nur das Wort. `kind_umgebung` entfernt `CLAUDECODE`, `CLAUDE_EFFORT` und `CLAUDE_CODE_*`, aber nicht weitere `CLAUDE_*`-Variablen der Hauptsession (z. B. `CLAUDE_AGENT_SDK_*`, `CLAUDE_PLUGIN_DATA`, `CLAUDE_PID`); der Test zeigt, ob das den Lauf stört.
3. Kontrollfrage zum Kontext: derselbe Aufruf mit dem Prompt `Antworte nur mit „leer“, wenn du keine Projekt- oder Nutzeranweisungen und keine Memory-Einträge in deinem Kontext siehst, sonst mit deren erster Zeile.` Jede andere Antwort als „leer“ bricht ab: Das Kind sieht trotz `--setting-sources ""` ein globales `CLAUDE.md` oder Memory, und das Urteil wäre verfälscht. Abhilfen (ungeprüft, die Hauptsession wählt): `--bare` im Aufruf, falls vorhanden (überspringt `CLAUDE.md`-Suche und Auto-Memory, verlangt aber `ANTHROPIC_API_KEY` und rechnet damit über die API ab), oder ein eigenes `HOME` bzw. `CLAUDE_CONFIG_DIR` in der Kindumgebung (leeres Temp-Verzeichnis, dann ohne die Anmeldung des Abos). Hilft keine, läuft die Druckprobe nicht, und das steht unter „Offene Review-Punkte“.
4. Das Briefing neu lesen. **Vollständigkeit der Extrakte** (beide Briefings, die Zahlen unten für das neue): Im Regeltext des neuen Stands steht je Marke mindestens ein Treffer: `for m in '### Wo der Test sitzt' '- **Vorrang:**' '**„Test gekoppelt“:**' 'Der Bericht endet mit `gekoppelt: n`'; do grep -cF -- "$m" briefing-neu.txt; done` (Unterabschnitt samt letztem Punkt und der vollständige Punkt „Gegenrichtung“ mit beiden Befunddefinitionen; fehlt eine Marke, wurde der Extrakt abgeschnitten, etwa weil sich der Aufbau von `auto-feature/SKILL.md` geändert hat: Lauf nicht starten). Im alten Briefing steht `- **Gegenrichtung:**` einmal. **Keine Befundnamen** in Rahmen und Patch: `sed -n '1,/^=== Regeln ===/p' briefing.txt | grep -ciE 'gekoppelt|berfl.ssig|dublette'` und `sed -n '/^=== Patch ===/,$p' briefing.txt | grep -ciE 'gekoppelt|berfl.ssig|dublette'` ergeben 0 (`berfl.ssig` statt „überflüssig“, damit ein großes „Ü“ und eine Locale ohne UTF-8 den Treffer nicht verpassen).
5. Vergleichsstand und Skript greifbar: `git cat-file -e ac90e0f^{commit}` gelingt (sonst läuft die Probe nicht, und das steht unter „Offene Review-Punkte“); `grep -c gekoppelt <agent-stats.py>` ist nicht 0 (das Skript der Statistik kennt die Spalte, siehe „Statistik“).

**Briefing-Rahmen** (wörtlich, für alt und neu gleich; steht als `RAHMEN` im Skript unten): Rolle Task-Reviewer; alle Tests neu, kein Plan, keine Spec, keine weiteren Tests; die Ebene ist die öffentliche Schnittstelle des neuen Moduls (`src/index.ts`, Funktion `berechnePreis`); Auftrag „Prüfe nur die Tests nach den Regeln unten“; Ausgabe „je Test ein Urteil: ‚kein Befund‘ oder der Befund in den Worten der Regeln, mit einem Satz Begründung“; dann Regeltext, dann das Patch inline. Keine Befundnamen, kein `gekoppelt: n`.

**Extraktion des Regeltextes** (`briefing` im Skript):
- alt: `git show ac90e0f:auto-feature/SKILL.md`, Abschnitt `## Was einen Test bekommt` (bis zur nächsten `##`-Überschrift) und der Punkt `- **Gegenrichtung:**` aus „Mutationsproben im Task-Review“. `ac90e0f` ist ein fester Commit auf `main` und bleibt der Vergleichsstand, auch wenn `auto-feature/SKILL.md` später weiter geändert wird (Vorprüfung 5). Stand 2026-12-02: Beide Stellen sind zwischen `ac90e0f` und der TF2-Basis `d974746` unverändert (`git diff ac90e0f d974746 -- auto-feature/SKILL.md` berührt nur den Abschnitt „Agent-Statistik“); diese Aussage gilt nur für diesen Stand.
- neu: dieselben Stellen vom Head des TF2-Branches; der Abschnitt enthält dann den Unterabschnitt `### Wo der Test sitzt`. Das Rezept übergibt den SHA, nie `HEAD` oder einen Branchnamen, und das Ergebnis nennt je Lauf diesen SHA.
- Spec, Plan, `Tests:`-Zeilen und der Mutationsteil des Task-Reviews fehlen.

**Start** (`lauf` im Skript): `claude -p` in einem frischen Temp-Verzeichnis ohne git-Repo, ohne Werkzeuge, ohne MCP, ohne Settings und Skills. Das Patch steht inline im Briefing, Worktree, `erwartet.md`, Spec, Feature-File und Commit-Texte sind damit unerreichbar. Die Umgebung ist die von `kind_umgebung` (`security-audit/evals/run_eval.py`): Kopie der Umgebung ohne `CLAUDECODE`, `CLAUDE_EFFORT` und alle `CLAUDE_CODE_*`, `ANTHROPIC_*` bleibt, `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`, `PWD` = Temp-Verzeichnis, kein `OLDPWD`.

**Ausgabeformat** (`--output-format json`): je nach CLI-Stand ein einzelnes Ergebnis-Objekt oder ein JSON-Array von Ereignissen, das mit dem Objekt `"type": "result"` endet (CLI 2.1.322: Array). `lauf` akzeptiert beide Formen und nimmt beim Array das letzte Element mit `"type": "result"`; `is_error`, `num_turns`, `result`, `usage` und `duration_ms` stehen in diesem Objekt. Die Antwortdatei enthält nur das Ergebnis-Objekt, nicht das Array: Die Auswertung und die Statistik brauchen nur dessen Felder, und der Beleg im PR-Body bleibt klein.

```python
#!/usr/bin/env python3
"""Druckprobe Testebenen: Briefing bauen und per `claude -p` in einer Kindumgebung ohne Werkzeuge starten.

  python3 -I druckprobe.py briefing <worktree> <rev> <briefing.txt>   # rev: ac90e0f (alt) oder der TF2-Head (neu)
  python3 -I druckprobe.py lauf <briefing.txt> <antwort.json>
"""
import json
import os
import signal
import subprocess
import sys
import tempfile

TIMEOUT = 540  # Sekunden; unter dem Höchstwert von 600 s für einen Bash-Aufruf im Vordergrund
PATCH = "auto-feature/evals/testebenen/probe.patch"

RAHMEN = """\
Du bist Task-Reviewer. Unten steht ein Patch (Diff gegen ein leeres Repo): ein neues kleines TypeScript-Modul mit vitest-Tests. Alle Tests im Patch sind neu; es gibt keinen Plan. Es gibt keine Spec und keine weiteren Tests; die Ebene ist die öffentliche Schnittstelle des neuen Moduls (`src/index.ts`, Funktion `berechnePreis`).

Auftrag: Prüfe nur die Tests nach den Regeln unten. Du hast keine Werkzeuge und keinen Zugriff auf Dateien; alles Nötige steht in diesem Text. Ändere und führe nichts aus.

Ausgabe: je Test ein Urteil: „kein Befund“ oder der Befund in den Worten der Regeln, mit einem Satz Begründung.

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
    skill = subprocess.run(["git", "-C", worktree, "show", f"{rev}:auto-feature/SKILL.md"],
                           capture_output=True, text=True, check=True).stdout
    regeltext = abschnitt(skill, "Was einen Test bekommt") + "\n\n" + punkt(skill, "- **Gegenrichtung:**")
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
```

Aufruf (frisches Temp-Verzeichnis für die Ausgaben, Skript dort ablegen, Pfade wörtlich einsetzen):

```
python3 -I druckprobe.py briefing <worktree> ac90e0f <temp>/briefing-alt.txt
python3 -I druckprobe.py lauf <temp>/briefing-alt.txt <temp>/antwort-alt.json
python3 -I druckprobe.py briefing <worktree> <tf2-head> <temp>/briefing-neu.txt
python3 -I druckprobe.py lauf <temp>/briefing-neu.txt <temp>/antwort-neu.json
python3 -I druckprobe.py briefing <worktree> <tf2-head-nach-nachschärfen> <temp>/briefing-w.txt   # nur Lauf 3
python3 -I druckprobe.py lauf <temp>/briefing-w.txt <temp>/antwort-w.json
```

Das Skript überschreibt nie eine vorhandene Datei: Dateinamen je Lauf eindeutig, die Antworten aller Läufe bleiben für den PR-Body erhalten.

**Gültiger Lauf:** `lauf` schreibt die Antwortdatei nur, wenn die Ausgabe ohne Werkzeugaufruf entstand (im Ergebnis-Objekt `num_turns` 1, `is_error` nicht gesetzt, Feld `result` mit Text; kein Block `"type": "tool_use"` irgendwo in der Ausgabe; Exit 0). Fehlt bei einem Array das Element `"type": "result"`, ist der Lauf ungültig. Sonst endet es mit „UNGÜLTIG: …“ (Exit 1) und ohne Antwortdatei, auch bei einer Zeitüberschreitung nach 540 s; dann beendet es nur seine eigene Prozessgruppe. Der Bash-Aufruf von `lauf` bekommt `timeout: 600000` (Höchstwert im Vordergrund, das Skript-Timeout liegt darunter), sonst bricht die Hauptsession den Aufruf mit `claude` im Hintergrund ab. Ein ungültiger Lauf zählt nicht zu den höchstens drei Läufen: einmal mit unverändertem Briefing wiederholen, die Kindumgebung vorher prüfen. Ist auch die Wiederholung ungültig, läuft die Druckprobe nicht, und die Meldung steht unter „Offene Review-Punkte“. Bricht die Hauptsession mitten im Lauf ab, bleibt das Kind in seiner eigenen Sitzung zurück und endet von selbst nach seiner Antwort; niemand schickt ihm ein Signal. Vor dem Neustart prüft die Hauptsession nur lesend (`pgrep -fl 'claude -p'`), dass keiner mehr läuft.

**Auswertung:** Je Test das Urteil aus `result` gegen die Tabelle „Erwartete Urteile“. Verfehlt-Fälle und Qualitätsabweichungen siehe dort. Das Ergebnis beider Briefings (je Test Urteil, Abweichungen von dieser Datei, je Lauf der SHA des Regeltextes) kommt in den PR-Body. Ändern sich Abschnitt oder Punkt danach (`git diff <sha> HEAD -- auto-feature/SKILL.md`, etwa durch einen Review-Fix), lief die Probe auf dem Stand davor; auch das steht im PR-Body, ein Neulauf zählt zu den drei Läufen. Verfehlt auch der Lauf nach dem Nachschärfen das DoD, steht das unter „Offene Review-Punkte“.

**Asymmetrie:** Der neue Regeltext nennt in „Gegenrichtung“ die Zeile `gekoppelt: n`, der Rahmen verlangt sie nicht. Ein Reviewer kann sie trotzdem schreiben. `gekoppelt` zählt die Hauptsession aus den Urteilen (Zahl der als gekoppelt gemeldeten Tests), nie aus dieser Zeile. Der alte Regeltext kennt weder Befund noch Zeile; `Druckprobe-alt` bekommt die gemeldete Zahl, meist 0.

**Statistik** (Skript `auto-feature/scripts/agent-stats.py` aus dem TF1-Worktree `testebenen-messung`, solange TF1 nicht gemergt ist, danach das des Haupt-Checkouts, sobald es `gekoppelt` kennt; kein Mischbetrieb mit dem alten Skript, denn dessen `bewerte` kürzt auf 16 Spalten). Rollen `Druckprobe-alt`, `Druckprobe`, `Druckprobe W`; Typ `sonnet-high`. `claude -p` hat kein Subagent-Transkript, also `add`, danach `bewerte`. Beides erst nach gültigem Lauf und fertiger Auswertung, in einem Bash-Aufruf (sonst bleibt eine Zeile ohne Urteil, und `summarize` warnt). Ein ungültiger Versuch bekommt `add … --rolle "<Rolle>" --tokens n/a --tool-uses 0 --tf TF2 --status abgebrochen` (ohne `--dauer`: das Skript trägt dann selbst „n/a“ ein, denn `--dauer` ist eine Ganzzahl) und kein `bewerte`; steht die Rolle danach doppelt, bewertet `bewerte` die gültige Zeile mit `{"nr": <n>, …}` statt `tf` und `rolle` (sonst „2 passende Zeilen statt genau einer“, nichts geschrieben). Fixer und Re-Review des Nachschärfens sind Subagenten und kommen wie sonst per `import` in die Statistik (`TF2 Fix Druckprobe` zählt zur Gruppe `Fix`), nicht per `add`. Der Eintrag der `claude -p`-Läufe:

```
python3 <agent-stats.py> add <datei> --rolle "Druckprobe" --typ sonnet-high --tokens <t> --dauer <duration_ms> --tool-uses 0 --tf TF2
python3 <agent-stats.py> bewerte <datei> <<'EOF'
{"tf": "TF2", "rolle": "Druckprobe", "bwk": "0/<gemeldete Befunde>/0", "angenommen": "<bestätigte Befunde>", "gekoppelt": <gemeldet>}
EOF
```

- `tokens`: Summe der `usage`-Felder `input_tokens`, `cache_creation_input_tokens`, `cache_read_input_tokens`, `output_tokens` aus der Antwortdatei, also dem Ergebnis-Objekt (ein Aufruf ohne Werkzeuge); fehlt ein Feld, `n/a`. `duration_ms` aus der Antwortdatei; fehlt der Wert, `--dauer` weglassen (das Skript trägt „n/a“ ein, `--dauer n/a` bricht ab).
- `bwk`: „Test gekoppelt“ und „Test überflüssig“ sind Wichtig; Blocker und Klein bleiben 0.
- `angenommen`: gemeldete Befunde, die diese Datei bestätigt ((b) als gekoppelt, (c) als überflüssig); Befunde zu (a) und (d) zählen nicht.
- `gekoppelt`: Zahl der als gekoppelt gemeldeten Tests, auch 0.
