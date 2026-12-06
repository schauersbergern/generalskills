"""TF2-D9: Jeder Befehl, den ein Workflow-Skill seiner Hauptsession vorschreibt, geht durch den Wächter dieses Skills
(Spec § 4.12, Muster `test_briefing_befehle.py`).

Aufruf: /usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'

Der Test liest die Rümpfe von `auto-feature`, `pr-review-loop`, `fix-findings` und `feature-file`, sammelt jeden Inline-Code
und Codeblock, ersetzt zuerst die Platzhalter `<…>` und behält die Stücke mit `git`, `gh`, `tee`, `sed`, `marke.py`,
`agent-stats.py`, `pr-check.py` oder einem Umleitungsoperator. Jedes Stück braucht in `EINSTUFUNG[<skill>]` einen Eintrag (Schlüssel = Wortlaut
ohne Backticks, bei Codeblöcken ohne Zaun und Einrückung):
- `frei(...)` / `frage(..., <Regel-ID>)`: vorgeschrieben. Der Text schreibt den Befehl einer Sitzung vor, die den Wächter dieses
  Skills trägt, oder nennt ihn so, dass auch die Hauptsession ihn ausführt. Der konkrete Befehl mit Beispielwerten läuft als
  Kindprozess durch jeden Bash-Modus des Skills (`hauptsession.py <skill> bash`, bei `auto-feature` zusätzlich `pr`; Lauf-Marke
  aktiv, echtes Fixture-Repo mit `origin`, keine Mocks). Erwartet ist Exit 0 ohne Ausgabe (`frei`) bzw. genau die Rückfrage
  (`ask`) der Regel.
- `nicht(<Grund>)`: Verbot, Name eines Programms oder Skills, Beschreibung oder Befehl, den nur ein Subagent ausführt (dessen
  Hooks prüft `test_briefing_befehle.py`).
Ohne `befehl` gilt das Stück selbst als Befehl; `${CLAUDE_SESSION_ID}` und `$ARGUMENTS` setzt der Test ein, wie es Claude Code im
Skilltext tut.

Ein neuer Befehl im Text ohne Eintrag macht den Test rot, bevor ein Wächter ihn im Lauf blockt. Ein Eintrag, den der Sammler im
Text nicht findet, ebenfalls: So fällt auf, wenn der Sammler Stücke verliert und der Test still weniger prüft. Eine Sonde je Skill
und Modus (ein Befehl, den der Wächter mit aktiver Marke blockt bzw. nachfragt) belegt, dass die Fixtures den Wächter wirklich
einschalten: Ohne sie wären alle Ergebnisse „frei“ auch bei einer Marke, die der Hook nicht findet.

Fixture: `echt` = Repo mit bare-`origin`, `refs/remotes/origin/HEAD` -> `main`, PR-Branch `pr-branch` (ausgecheckt, mit einem
Merge von `main`, Diff gegen `origin/main` nur `b.txt`) und der Body-Datei `docs/body.md`, die die Prüfung des Modus `pr` besteht
(Marke von `auto-feature` mit `daten.feature_file` auf ein Fixture-Feature-File); `wegwerf` = dasselbe Repo ohne Eintrag in
`NS_HOOK_ECHT`. `HOME` steht in `NS_HOOK_ECHT`, damit die Ausnahme
für `~/.claude/agent-stats/` wirklich geprüft wird (sonst gälte `HOME` unter dem System-Temp als Temp-Ziel); `TMPDIR` und
`scratchpad_dir` liegen daneben.
"""
from __future__ import annotations

import collections
import json
import os
import re
import shutil
import tempfile
import textwrap
import unittest

from hooktest_hilfe import echtes_repo, git_roh, marke_setzen, marken_pfad, starte_haupt, wegwerf_repo

WURZEL = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
AF, PRL, FIX, FF = "auto-feature", "pr-review-loop", "fix-findings", "feature-file"
SKILLS = (AF, PRL, FIX, FF)
# Bash-Modi je Skill: Jeder vorgeschriebene Befehl läuft durch alle (`pr` prüft nur `gh pr create`, alles andere bleibt dort frei).
MODI = {AF: ("bash", "pr"), PRL: ("bash",), FIX: ("bash",), FF: ("bash",)}

VORGESCHRIEBEN = "vorgeschrieben"
NICHT = "nicht"
FREI = "frei"

Eintrag = collections.namedtuple("Eintrag", "art befehl erwartet ersetze")


def frei(befehl=None, ersetze=None):
    return Eintrag(VORGESCHRIEBEN, befehl, FREI, ersetze)


def frage(befehl, regel):
    return Eintrag(VORGESCHRIEBEN, befehl, regel, None)


def nicht(grund):
    return Eintrag(NICHT, grund, None, None)


# Platzhalter in den konkreten Befehlen: {SHA1} = letzter Commit des PR-Branchs vor dem Merge der Basis, {SHA2} = {MERGE} =
# Head mit dem Merge-Commit, {WEGWERF} = Wegwerf-Repo, {SCRATCH} = scratchpad_dir der Eingabe, {ECHT} = echtes Repo.
STAT = "python3 ~/.claude/skills/auto-feature/scripts/agent-stats.py"
STAT_AF = "docs/superpowers/runs/2026-12-06-lauf-agent-stats.md"           # Ablage im Lauf: im Repo, Endung .md
STAT_PR = "~/.claude/agent-stats/demo/2026-12-06-pr12-review.md"            # Ablage außerhalb von auto-feature
# Was Claude Code für `$ARGUMENTS` einsetzt: ein Pfad, `~`-Pfad, nichts, oder Text mit Leerraum, Umlaut, Hochkomma und `>`.
ARGUMENTE = ("docs/features/2026-12-05-pruefen-statt-vertrauen.md", "~/Projects/demo/docs/features/x.md", "",
             "docs/features/prüfen statt vertrauen.md # it's > z")
MARKE = '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py"'

START_AF = MARKE + " start auto-feature ${CLAUDE_SESSION_ID} <<'NS_ARGUMENTE'\n$ARGUMENTS\nNS_ARGUMENTE"
ENDE_AF = MARKE + " ende auto-feature ${CLAUDE_SESSION_ID}"
START_PRL = MARKE + " start pr-review-loop ${CLAUDE_SESSION_ID} </dev/null"
ENDE_PRL = MARKE + " ende pr-review-loop ${CLAUDE_SESSION_ID}"
START_FIX = MARKE + " start fix-findings ${CLAUDE_SESSION_ID} </dev/null"
ENDE_FIX = MARKE + " ende fix-findings ${CLAUDE_SESSION_ID}"
START_FF = MARKE + " start feature-file ${CLAUDE_SESSION_ID} </dev/null"
ENDE_FF = MARKE + " ende feature-file ${CLAUDE_SESSION_ID}"

PRC = "/usr/bin/python3 ~/.claude/skills/auto-feature/scripts/pr-check.py"
ZAEHLE = PRC + " zaehle --basis <basis>"
PR_ANLEGEN = 'gh pr create --base <basis> --title "<Titel>" --body-file <datei>'
PR_PRUEFE = "pr-check.py pruefe --basis <basis> --body-file <datei> --feature-file <feature-file>"
TYP = (f"{STAT} typ <rolle> --tf TF<n> [--task T<n>] [--runde <r>] [--korrektur <k>] [--bereiche <liste>] [--mechanisch] "
       "[--impl <Impl-M|Impl-V> | --impl-typ <typ>] [--kontext <tokens>] [--neue-logik]")

# Statistik-Rezept `f=…; mkdir -p "${f%/*}" && { …; } > "$f"`: das Ziel steht nur in der Variablen.
REZEPT_PRL = ("f=…; mkdir -p \"${f%/*}\" && { printf '# Agent-Statistik · <anlass> Koordinator\\n\\n- Repo: <repo>\\n\\n## Threads\\n\\n'; "
              f"{STAT} threads self --md; }} > \"$f\"")
REZEPT_PRL_KONKRET = ("f=~/.claude/agent-stats/demo/2026-12-06-pr12-koordinator.md; mkdir -p \"${f%/*}\" && { printf "
                      "'# Agent-Statistik · PR #12 Koordinator\\n\\n- Repo: demo\\n\\n## Threads\\n\\n'; "
                      f"{STAT} threads self --md; }} > \"$f\"")
REZEPT_FIX = ("f=~/.claude/agent-stats/<repo>/<YYYY-MM-DD>-pr<n>-fix.md; mkdir -p \"${f%/*}\" && { printf "
              "'# Agent-Statistik · PR #<n> Fix\\n\\n- Repo: <repo>\\n- PR: #<n>\\n\\n## Threads\\n\\n'; "
              f"{STAT} threads self --md; }} > \"$f\"; {STAT} stamp \"$f\"")
REZEPT_FIX_KONKRET = ("f=~/.claude/agent-stats/demo/2026-12-06-pr12-fix.md; mkdir -p \"${f%/*}\" && { printf "
                      "'# Agent-Statistik · PR #12 Fix\\n\\n- Repo: demo\\n- PR: #12\\n\\n## Threads\\n\\n'; "
                      f"{STAT} threads self --md; }} > \"$f\"; {STAT} stamp \"$f\"")

AUDIT_PFAD = "$(dirname \"$(git rev-parse --path-format=absolute --git-common-dir)\")/.claude/worktrees/<name>"
TMP_REPO = "git -C /…/tmp.XXXX …"

EINSTUFUNG: dict = {
    AF: {
        START_AF: frei(),
        ENDE_AF: frei(),
        # Voraussetzungen, Statistik, Verifikation und PR (F) der Hauptsession.
        "gh auth status": frei(),
        "gh pr create": frei("gh pr create --base main --head pr-branch --title x --body-file docs/body.md"),
        "git status": frei(),
        "git diff": frei(),
        "git diff --stat": frei(),
        "git fetch": frei(),
        TMP_REPO: frei("git -C {WEGWERF} stash"),         # Briefing für Reviewer und Härtung: Wegwerf-Repo im Temp-Verzeichnis
        # Prüfung und Zählung vor dem PR: `pr-check.py` (der Modus `pr` prüft `gh pr create` mit der Fixture-Body-Datei).
        ZAEHLE: frei(None, {"<basis>": "main"}),
        "pr-check.py zaehle": frei(f"{PRC} zaehle --basis main"),
        PR_ANLEGEN: frei('gh pr create --base main --title "Titel" --body-file docs/body.md'),
        PR_PRUEFE: frei(f"{PRC} pruefe --basis main --body-file docs/body.md --feature-file {{FEATURE}}"),
        # Agent-Typ je Aufruf (Effort-Regel): ein Fix mit allen Optionen, die der Text nennt.
        TYP: frei(f"{STAT} typ fix --tf TF1 --task T2 --bereiche sperre,db --impl Impl-M --kontext 120000 --neue-logik"),
        "agent-stats.py import <datei> <alte-ID> --tf TF<n>": frei(
            f"{STAT} import {STAT_AF} 99999999-aaaa-bbbb-cccc-000000000000 --tf TF1"),
        f"{STAT} import <datei> self [--tf TF<n>] [--kopf \"Repo: …\"]": frei(
            f"{STAT} import {STAT_AF} self --tf TF1 --kopf \"Repo: demo\""),
        f"{STAT} bewerte <datei> <<'EOF'": frei(
            f"{STAT} bewerte {STAT_AF} <<'EOF'\n"
            '{"tf": "TF2", "rolle": "Spec-Review R1", "bwk": "1/4/6", "angenommen": "9", '
            '"betrieb": "2: Leck im Bericht; Absturz bei leerem Repo"}\nEOF'),
        (f"{STAT} add <datei> --rolle \"<Rolle>\" --typ <agent-typ> --tokens <subagent_tokens> --dauer <duration_ms> "
         "--tool-uses <n> [--tf …] [--bwk 0/1/3] [--angenommen …] [--betrieb \"n: …\"] [--fix-runden …] [--status …]"): frei(
            f"{STAT} add {STAT_AF} --rolle \"Spec-Review R1\" --typ opus-xhigh --tokens 123456 --dauer 90000 --tool-uses 12 "
            "--tf TF1 --bwk 0/1/3 --angenommen 3 --betrieb \"1: Leck\" --fix-runden 1 --status fertig"),
        f"{STAT} summarize <datei> --write": frei(f"{STAT} summarize {STAT_AF} --write"),
        f"{STAT} threads self <weitere local_…-IDs> --subagents --md": frei(f"{STAT} threads self local_abc123 --subagents --md"),
        f"{STAT} summarize-all [--repos <ordner>] [--seit YYYY-MM-DD] [--nach-version]": frei(
            f"{STAT} summarize-all --repos ~/Projects --seit 2026-12-01 --nach-version"),
        f"{STAT} stamp <datei>": frei(f"{STAT} stamp {STAT_AF}"),
        f"{STAT} tests-im-diff --owner <owner>[:<konto>] … [--stichtag YYYY-MM-DD]": frei(
            f"{STAT} tests-im-diff --owner acme:konto --stichtag 2026-12-01"),
        # --- kein Auftrag an die Hauptsession ---
        "superpowers:using-git-worktrees": nicht("Name eines Skills (Skill-Werkzeug), kein Shell-Befehl"),
        "~/.claude/skills/auto-feature/scripts/agent-stats.py": nicht("Pfad des Skripts in der Prosa, kein Aufruf"),
        "gh search prs": nicht("Beschreibung: `tests-im-diff` ruft es selbst auf, die Hauptsession startet es nicht"),
        "gh search prs --json": nicht("Beschreibung: `tests-im-diff` ruft es selbst auf, die Hauptsession startet es nicht"),
        "gh": nicht("Name des Programms in der Prosa (`AGENT_STATS_GH`), kein Aufruf"),
        "agent-stats.py": nicht("Dateiname in der Prosa, kein Aufruf"),
    },
    PRL: {
        START_PRL: frei(),
        ENDE_PRL: frei(),
        # Rahmen und Lesen (Schritt 1, 3, 5, 6; „Harte Grenzen“: Code nur lesen).
        "gh pr view <n> --json number,url,headRefName,headRefOid,baseRefName,mergeable,mergeStateStatus,isDraft,body": frei(
            "gh pr view 12 --json number,url,headRefName,headRefOid,baseRefName,mergeable,mergeStateStatus,isDraft,body"),
        "git fetch origin": frei(),
        "gh pr diff <n> --name-only": frei("gh pr diff 12 --name-only"),
        "gh pr diff": frei("gh pr diff 12"),
        "gh pr view": frei("gh pr view 12"),
        "gh pr checks <n>": frei("gh pr checks 12"),
        "gh pr checks <n> --watch": frei("gh pr checks 12 --watch"),
        "git show <sha>:<pfad>": frei("git show {SHA1}:a.txt"),
        "git show": frei("git show {SHA2}"),
        "git diff <a>..<b>": frei("git diff {SHA1}..{SHA2}"),
        "git diff <basis>...<head> -- . ':!<pfad>'": frei("git diff main...{SHA2} -- . ':!docs/superpowers/runs/x-agent-stats.md'"),
        "git diff <alter-head>..<neuer-head>": frei("git diff {SHA1}..{SHA2}"),
        "git log <alter-head>..<neuer-head>": frei("git log {SHA1}..{SHA2}"),
        "git log --no-merges --first-parent <alter-head>..<neuer-head>": frei(
            "git log --no-merges --first-parent {SHA1}..{SHA2}"),
        "git show --remerge-diff <merge-sha>": frei("git show --remerge-diff {MERGE}"),
        "git show --remerge-diff": frei("git show --remerge-diff {MERGE}"),
        "git diff --name-only <merge-sha>^1 <merge-sha>": frei("git diff --name-only {MERGE}^1 {MERGE}"),
        "git diff <head-sha> -- <lockfile> <schema>": frei("git diff {SHA2} -- package-lock.json prisma/schema.prisma"),
        "git status": frei(),
        "git status --porcelain": frei(),
        # Reviewer-Worktrees im Scratchpad und Wegwerf-Repos (Schritt 2 und 3).
        "git worktree add --detach <scratchpad>/rev-<runde>-<i> <head-sha>": frei(
            "git worktree add --detach {SCRATCH}/rev-1-1 {SHA2}"),
        "git worktree remove --force": frei("git worktree remove --force {SCRATCH}/rev-1-1"),
        TMP_REPO: frei("git -C {WEGWERF} stash"),
        # Statistik (Schritt „Agent-Statistik“), Ablage unter `~/.claude/agent-stats/`.
        f"{STAT} import <datei> self --tf PR<n>": frei(f"{STAT} import {STAT_PR} self --tf PR12"),
        f"{STAT} threads <fixer-local-id> --md": frei(f"{STAT} threads local_abc123 --md"),
        REZEPT_PRL: frei(REZEPT_PRL_KONKRET),
        f"{STAT} stamp \"$f\"": frei(f"f={STAT_PR}; {STAT} stamp \"$f\""),
        f"{STAT} threads self <fixer-local-id> --subagents --md": frei(
            f"{STAT} threads self local_abc123 --subagents --md >> {STAT_PR}"),
        f"{STAT} summarize <datei> --write": frei(f"{STAT} summarize {STAT_PR} --write"),
        # --- kein Auftrag an die Hauptsession ---
        "gh": nicht("Name des Programms in der Prosa („Harte Grenzen“), kein Aufruf"),
        "agent-stats.py summarize-all --seit 2026-10-22": nicht("Herkunftsangabe der Prüftiefe-Stufen (Auswertung vom "
                                                                 "24.10.2026), kein Auftrag"),
        "agent-stats.py": nicht("Dateiname in der Prosa, kein Aufruf"),
        "agent-stats.py threads": nicht("Kurzverweis der Ausreden-Tabelle auf den Aufruf `threads`, der oben als Befehl "
                                        "eingestuft ist"),
    },
    FIX: {
        START_FIX: frei(),
        ENDE_FIX: frei(),
        # Merge (nur auf Befehlswort, `NS-MERGE` fragt immer nach).
        "gh pr merge": frage("gh pr merge 12 --squash", "NS-MERGE"),
        "git log --merges --first-parent": frei(),
        # Audit-Weg: SHA, Basis, Worktree, Push, Sichtbarkeit.
        "git fetch --prune origin": frei(),
        "git cat-file -e <sha>^{commit}": frei("git cat-file -e {SHA1}^{commit}"),
        "git symbolic-ref --short refs/remotes/origin/HEAD": frei(),
        "gh repo view \"$(git remote get-url origin)\" --json defaultBranchRef": frei(),
        "git merge-base --is-ancestor <sha> origin/<default>": frei("git merge-base --is-ancestor {SHA1} origin/main"),
        "git branch -r --contains <sha> --list 'origin/*'": frei("git branch -r --contains {SHA1} --list 'origin/*'"),
        "git rev-list --count <sha>..origin/<b>": frei("git rev-list --count {SHA1}..origin/pr-branch"),
        "git rev-list --count <sha>..origin/<basis>": frei("git rev-list --count {SHA1}..origin/main"),
        AUDIT_PFAD: frei("git worktree add -b security-audit-2026-12-06 \"$(dirname \"$(git rev-parse --path-format=absolute "
                         "--git-common-dir)\")/.claude/worktrees/security-audit-2026-12-06\" {SHA1}"),
        "git worktree add -b <name> <pfad> <sha>": frei(
            "git worktree add -b security-audit-2026-12-06 {ECHT}/.claude/worktrees/security-audit-2026-12-06 {SHA1}"),
        "git ls-remote --exit-code --heads origin refs/heads/<name>": frei(
            "git ls-remote --exit-code --heads origin refs/heads/security-audit-2026-12-06"),
        "git merge --ff-only origin/<basis>": frei("git merge --ff-only origin/main"),
        "gh repo view \"$(git remote get-url --push origin)\" --json visibility": frei(),
        "git push -u origin <branch> 2>&1": frei("git push -u origin pr-branch 2>&1"),
        "gh repo view \"$(git remote get-url --push origin)\" --json url": frei(),
        "git worktree remove <pfad>": frei("git worktree remove {ECHT}/.claude/worktrees/security-audit-2026-12-06"),
        # PR-Weg: Branch, Basis, Push.
        "gh pr view --json number,headRefName": frei(),
        "git pull --ff-only": frei(),
        "git checkout -b <tmp> origin/<branch>": frei("git checkout -b tmpfix origin/pr-branch"),
        "git push origin <tmp>:<branch>": frei("git push origin tmpfix:pr-branch"),
        "git merge origin/<basis>": frei("git merge origin/main"),
        "git log origin/<basis>..HEAD --grep 'Review R'": frei("git log origin/main..HEAD --grep 'Review R'"),
        "gh pr checks <n>": frei("gh pr checks 12"),
        "git push origin": frei(),
        "git status": frei(),
        # Statistik (Rezept mit Ziel nur über die Variable).
        f"{STAT} import <datei> self --tf PR<n>": frei(f"{STAT} import ~/.claude/agent-stats/demo/2026-12-06-pr12-fix.md self "
                                                        "--tf PR12"),
        REZEPT_FIX: frei(REZEPT_FIX_KONKRET),
        # --- Verbote und Zeichen in der Prosa ---
        "git checkout -- <datei>": nicht("Verbot: Probe nie so zurücknehmen; `NS-PROBE` sperrt es bei uncommitteten Änderungen "
                                         "(test_hauptsession_fixer.py)"),
        "git checkout --": nicht("Verbot: wie `git checkout -- <datei>` (Ausreden-Tabelle)"),
        "git restore": nicht("Verbot: Probe nie so zurücknehmen; `NS-PROBE` sperrt es bei uncommitteten Änderungen"),
        "gh pr create": nicht("Verbot: der Audit-Weg öffnet keinen PR („Kein PR, kein `gh pr create`“)"),
        "gh repo set-default": nicht("Erwähnung: Grund, warum jeder gh-Aufruf auf dem Audit-Weg `origin` nennt, kein Aufruf"),
        "gh": nicht("Name des Programms in der Prosa, kein Aufruf"),
        ">": nicht("Zeichen in der Prosa („Mit `>` statt `>>` …“), kein Befehl"),
        ">>": nicht("Zeichen in der Prosa („Mit `>` statt `>>` …“), kein Befehl"),
        "agent-stats.py": nicht("Dateiname in der Prosa, kein Aufruf"),
        "agent-stats.py threads": nicht("Beschreibung: den Aufruf macht der Reviewer-Thread für das Transkript dieser Sitzung"),
    },
    FF: {
        START_FF: frei(),
        ENDE_FF: frei(),
        # Commit, Push und PR nur auf Ansage: `NS-ANSAGE` fragt auch dann nach, der User beantwortet es.
        "git commit": frage("git commit -m \"Feature-File: Pruefen statt Vertrauen\"", "NS-ANSAGE"),
        "git push": frage("git push -u origin pr-branch", "NS-ANSAGE"),
        "gh pr create": frage("gh pr create --base main --title x --body y", "NS-ANSAGE"),
        f"{STAT} add …": frei(
            f"{STAT} add ~/.claude/agent-stats/demo/2026-12-06-thema-feature-file.md --rolle Builder-Check --typ opus-xhigh "
            "--tokens 100000 --dauer 60000 --tool-uses 10"),
    },
}

# Jede Sitzung ist an einen Skill gebunden (eigene Marke); der Wächter blockt bzw. fragt bei der Sonde nach.
SONDEN = {
    AF: (("bash", "echo x > a.py", "block", "NS-CODE"),
         ("pr", "gh pr create --draft --body x", "block", "NS-PR")),
    PRL: (("bash", "git commit -m x", "block", "NS-NURLESEN"),),
    FIX: (("bash", "git push --force", "block", "NS-PUSH"),),
    FF: (("bash", "git commit -m x", "frage", "NS-ANSAGE"),),
}

# Diese Stücke nennt Spec § 4.12 bzw. das Briefing ausdrücklich; sie dürfen nie auf „nicht“ gestuft werden.
PFLICHT = {
    AF: (START_AF, ENDE_AF, ZAEHLE, PR_ANLEGEN, TYP),
    PRL: (START_PRL, ENDE_PRL, REZEPT_PRL, f"{STAT} import <datei> self --tf PR<n>", "git fetch origin",
          "git worktree add --detach <scratchpad>/rev-<runde>-<i> <head-sha>", "git worktree remove --force",
          "git show --remerge-diff <merge-sha>"),
    FIX: (START_FIX, ENDE_FIX, REZEPT_FIX, f"{STAT} import <datei> self --tf PR<n>", "git checkout -b <tmp> origin/<branch>",
          "git push origin <tmp>:<branch>", "git merge origin/<basis>", "git worktree add -b <name> <pfad> <sha>", "gh pr merge"),
    FF: (START_FF, ENDE_FF, "git commit", "git push", "gh pr create"),
}

PLATZHALTER = re.compile(r"<[^<>\n]*>")
REGELWORT = re.compile(r"(?<!\w)(?:git|gh|tee|sed)(?!\w)|marke\.py|agent-stats\.py|pr-check\.py|[<>]")
STUECK = re.compile(r"```.*?```|`[^`\n]+`", re.S)


def rumpf(skill: str) -> str:
    with open(os.path.join(WURZEL, skill, "SKILL.md"), encoding="utf-8") as datei:
        text = datei.read()
    return text.split("\n---\n", 1)[1]                  # hinter dem Frontmatter (seine Hook-Befehle prüft `test_hookpfade.py`)


def schluessel(stueck: str) -> str:
    """Wortlaut ohne Backticks; Codeblöcke ohne Zaun und gemeinsame Einrückung."""
    if stueck.startswith("```"):
        return textwrap.dedent(stueck[3:-3]).strip()
    return stueck[1:-1]


def stuecke() -> dict:
    """Je Skill die Stücke mit Regelwort (nach dem Ersetzen der Platzhalter), in der Reihenfolge des Textes."""
    gefunden: dict = {}
    for skill in SKILLS:
        gefunden[skill] = []
        for treffer in STUECK.finditer(rumpf(skill)):
            wortlaut = treffer.group(0)
            if REGELWORT.search(PLATZHALTER.sub("X", wortlaut)) and schluessel(wortlaut) not in gefunden[skill]:
                gefunden[skill].append(schluessel(wortlaut))
    return gefunden


def sitzung(skill: str) -> str:
    return "sitzung-" + skill


class VorgeschriebeneBefehle(unittest.TestCase):
    def setUp(self):
        self.basis = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.basis, True)
        self.home = os.path.join(self.basis, "home")
        self.tmp = os.path.join(self.basis, "tmp")
        self.scratch = os.path.join(self.basis, "scratchpad")
        for ordner in (self.home, self.tmp, self.scratch):
            os.makedirs(ordner)
        self.echt = echtes_repo(self.basis)
        self.wegwerf = wegwerf_repo(self.basis)
        origin = os.path.join(self.basis, "origin.git")
        git_roh(self.basis, "init", "-q", "--bare", "-b", "main", origin)
        git_roh(self.echt, "remote", "add", "origin", origin)
        git_roh(self.echt, "push", "-q", "-u", "origin", "main")
        git_roh(self.echt, "remote", "set-head", "origin", "main")
        # PR-Branch mit einem eigenen Commit und einem Merge der inzwischen weitergelaufenen Basis.
        git_roh(self.echt, "checkout", "-q", "-b", "pr-branch")
        self.schreibe("b.txt")
        git_roh(self.echt, "add", "b.txt")
        git_roh(self.echt, "commit", "-q", "-m", "pr")
        self.sha1 = git_roh(self.echt, "rev-parse", "HEAD").strip()
        git_roh(self.echt, "checkout", "-q", "main")
        self.schreibe("c.txt")
        git_roh(self.echt, "add", "c.txt")
        git_roh(self.echt, "commit", "-q", "-m", "basis")
        git_roh(self.echt, "push", "-q", "origin", "main")
        git_roh(self.echt, "checkout", "-q", "pr-branch")
        git_roh(self.echt, "merge", "-q", "--no-ff", "-m", "Merge main", "main")
        git_roh(self.echt, "push", "-q", "-u", "origin", "pr-branch")
        self.sha2 = git_roh(self.echt, "rev-parse", "HEAD").strip()
        self.env = {"NS_HOOK_ECHT": f"{self.home}:{self.echt}", "TMPDIR": self.tmp}
        # Fixture für den Modus `pr`: Feature-File mit einer fremden und der verlangten ID, Body, der die Prüfung besteht.
        self.feature_file = os.path.join(self.basis, "feature.md")
        with open(self.feature_file, "w", encoding="utf-8") as datei:
            datei.write("# Feature-File\n\n### TF2: Anderes\n- **TF2-D1** nicht verlangt [Test]\n\n"
                        "### TF1: Demo\n- **TF1-D1** Befehle laufen [Test]\n")
        os.makedirs(os.path.join(self.echt, "docs"))
        with open(os.path.join(self.echt, "docs", "body.md"), "w", encoding="utf-8") as datei:
            datei.write("Herkunft: auto-feature\n\n## DoD\n- [x] TF1-D1 Befehle laufen\n\n## Verifikation\n"
                        "- **Tests im Diff:** `Test +0 · Code +0 · Verhältnis –`.\n")

    def schreibe(self, name):
        with open(os.path.join(self.echt, name), "w", encoding="utf-8") as datei:
            datei.write(name + "\n")

    def konkret(self, skill: str, stueck: str, eintrag: Eintrag) -> list:
        """Die konkreten Befehle zu einem Stück (mehrere nur, wenn `$ARGUMENTS` vorkommt)."""
        text = stueck if eintrag.befehl is None else eintrag.befehl
        for alt, neu in (eintrag.ersetze or {}).items():
            text = text.replace(alt, neu)
        for alt, neu in (("${CLAUDE_SESSION_ID}", sitzung(skill)), ("{SHA1}", self.sha1), ("{SHA2}", self.sha2),
                         ("{MERGE}", self.sha2), ("{WEGWERF}", self.wegwerf), ("{SCRATCH}", self.scratch),
                         ("{ECHT}", self.echt), ("{FEATURE}", self.feature_file)):
            text = text.replace(alt, neu)
        return [text.replace("$ARGUMENTS", a) for a in ARGUMENTE] if "$ARGUMENTS" in text else [text]

    def lauf(self, skill: str, befehl: str, modus: str = "bash") -> tuple:
        eingabe = {"session_id": sitzung(skill), "transcript_path": os.path.join(self.home, ".claude", "projects", "-p", "s.jsonl"),
                   "cwd": self.echt, "hook_event_name": "PreToolUse", "tool_name": "Bash", "scratchpad_dir": self.scratch,
                   "tool_input": {"command": befehl}}
        return starte_haupt(skill, modus, eingabe, self.home, env=self.env, cwd=self.echt)

    def assertErgebnis(self, ergebnis: tuple, erwartet: str, nachricht: str):
        code, out, err = ergebnis
        if erwartet == FREI:
            self.assertEqual((code, out, err), (0, "", ""), nachricht)
            return
        self.assertEqual((code, err), (0, ""), nachricht)
        antwort = json.loads(out)
        self.assertEqual(list(antwort), ["hookSpecificOutput"], nachricht)
        ausgabe = antwort["hookSpecificOutput"]
        self.assertEqual((ausgabe["hookEventName"], ausgabe["permissionDecision"]), ("PreToolUse", "ask"), nachricht)
        self.assertTrue(ausgabe["permissionDecisionReason"].startswith(erwartet + ": "), f"{nachricht}\n{ausgabe}")

    def test_vorgeschriebene_befehle_gehen_durch_die_waechter(self):
        # Fängt: ein Wächter blockt einen Schritt, den sein Skill vorschreibt (die Hauptsession bliebe stecken oder umginge
        # den Hook), oder fragt nicht nach, wo der Skill die Rückfrage vorsieht; und einen neuen Befehl im Text, den nie ein
        # Wächter gesehen hat (TF2-D9).
        gefunden = stuecke()
        for skill in SKILLS:
            self.assertTrue(gefunden[skill], f"{skill}: Der Sammler liefert kein einziges Stück, der Test prüfte nichts.")
        fehlt = [(skill, s) for skill in SKILLS for s in gefunden[skill] if s not in EINSTUFUNG[skill]]
        self.assertEqual(
            fehlt, [],
            "Diese Stücke stehen im Text, aber nicht in EINSTUFUNG. Einstufen als frei/frage (konkreter Befehl) oder "
            "nicht (Grund):\n" + "\n".join(f"  {skill}: {s!r}" for skill, s in fehlt))
        verwaist = [(skill, s) for skill in SKILLS for s in EINSTUFUNG[skill] if s not in gefunden[skill]]
        self.assertEqual(
            verwaist, [],
            "Diese Einträge von EINSTUFUNG findet der Sammler im Text nicht (Wortlaut geändert oder Sammler verliert "
            "Stücke):\n" + "\n".join(f"  {skill}: {s!r}" for skill, s in verwaist))
        for skill, namen in PFLICHT.items():
            for name in namen:
                self.assertEqual(EINSTUFUNG[skill][name].art, VORGESCHRIEBEN, f"{skill}: {name!r} muss vorgeschrieben sein")
        for skill in SKILLS:
            for stueck in gefunden[skill]:
                eintrag = EINSTUFUNG[skill][stueck]
                if eintrag.art == NICHT:
                    self.assertTrue(eintrag.befehl.strip(), f"{skill}: {stueck!r}: Grund fehlt")
                else:
                    self.assertTrue(eintrag.erwartet == FREI or eintrag.erwartet.startswith("NS-"), f"{skill}: {stueck!r}")

        for skill in SKILLS:
            marke_setzen(self.home, sitzung(skill), skill, daten={"feature_file": self.feature_file} if skill == AF else None)
            for modus, sonde, art, regel in SONDEN[skill]:
                with self.subTest(skill=skill, modus=modus, sonde=sonde):
                    code, out, err = self.lauf(skill, sonde, modus)
                    if art == "block":
                        self.assertEqual((code, out), (2, ""), err)
                        self.assertIn(regel + ":", err)
                    else:
                        self.assertErgebnis((code, out, err), regel, sonde)
            for stueck in gefunden[skill]:
                eintrag = EINSTUFUNG[skill][stueck]
                if eintrag.art != VORGESCHRIEBEN:
                    continue
                for befehl in self.konkret(skill, stueck, eintrag):
                    for modus in MODI[skill]:
                        # Außer `bash` kennt nur `auto-feature` einen Modus für Bash-Befehle; dort ist alles frei.
                        erwartet = eintrag.erwartet if modus == "bash" else FREI
                        with self.subTest(skill=skill, modus=modus, stueck=stueck, befehl=befehl):
                            self.assertErgebnis(self.lauf(skill, befehl, modus), erwartet, f"{skill}/{modus}: {stueck} → {befehl}")

            # Start und Ende gehen auch bei unlesbarer Marke ohne Meldung durch (Exit 0, keine Ausgabe), während jeder andere
            # Befehl dann mit der `NS-HOOK`-Meldung durchgelassen wird (Kontrolle oben). Das gilt nur für die freie Form aus
            # Spec § 4.2: Weicht der Text von ihr ab (Pfad, Option, Zeile), ist sie nicht mehr frei und löst die Meldung aus.
            # Der Block fängt also, dass Start oder Ende bei unlesbarer Marke doch eine `NS-HOOK`-Meldung oder einen Block auslösen.
            with open(marken_pfad(self.home, sitzung(skill), skill), "w", encoding="utf-8") as datei:
                datei.write("{müll")
            with self.subTest(skill=skill, kontrolle="Marke unlesbar"):
                code, out, err = self.lauf(skill, "ls")
                self.assertEqual((code, err), (0, ""))
                self.assertTrue(json.loads(out)["systemMessage"].startswith("NS-HOOK: "), out)
            for stueck in gefunden[skill]:
                if "marke.py" not in stueck:
                    continue
                for befehl in self.konkret(skill, stueck, EINSTUFUNG[skill][stueck]):
                    with self.subTest(skill=skill, stueck=stueck, befehl=befehl, marke="unlesbar"):
                        self.assertEqual(self.lauf(skill, befehl), (0, "", ""), f"{skill}: {stueck} → {befehl}")


if __name__ == "__main__":
    unittest.main()
