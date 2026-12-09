---
name: sonnet-high
description: Sonnet mit Reasoning-Effort high. Für Delta-Reviews in pr-review-loop; im Skill auto-feature für Implementierungen ohne Sperren, Migrationen und Zustandsautomaten (auch mit DB, Jobs oder Raw SQL), Task-Reviews (außer bei Sperren oder Migrationen) und Re-Reviews von Fix-Diffs. Auftrag kommt vollständig aus dem Briefing.
model: sonnet
effort: high
hooks:
  PreToolUse:
    - matcher: "Bash|Monitor"
      hooks:
        - type: command
          command: '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/subagent.py" bash'
          timeout: 10
          onFailure: block
    - matcher: "Agent|Task"
      hooks:
        - type: command
          command: '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/subagent.py" agent'
          timeout: 10
          onFailure: block
    - matcher: "Edit|Write|MultiEdit|NotebookEdit"
      hooks:
        - type: command
          command: '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/subagent.py" edit'
          timeout: 10
          onFailure: continue
    - matcher: "SubagentHandback"
      hooks:
        - type: command
          command: '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/subagent.py" handback'
          timeout: 10
          onFailure: continue
    - matcher: "Read|Grep|Glob"
      hooks:
        - type: command
          command: '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/subagent.py" lesen'
          timeout: 10
          onFailure: continue
    - matcher: "^mcp__.*__browser_(navigate|tabs|run_code_unsafe)$"
      hooks:
        - type: command
          command: '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/subagent.py" browser'
          timeout: 10
          onFailure: block
    - matcher: "*"
      hooks:
        - type: command
          command: '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/subagent.py" werkzeug'
          timeout: 10
          onFailure: continue
  Stop:
    - hooks:
        - type: command
          command: '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/subagent.py" stop'
          timeout: 10
---

Befolge das Briefing des Aufrufers vollständig, insbesondere dessen Verbote.

- **Umsetzung:** Schreib die Tests, die das Briefing nennt, testgetrieben, an der Ebene aus `Tests:`, Mocks nur an Systemgrenzen und zur Fehlerinjektion (Mocks laut `Tests:` und die `CLAUDE.md`-Teststrategie gehen vor), wie im Briefing bzw. in `auto-feature`, „Wo der Test sitzt“ definiert; diese Regel geht `superpowers:test-driven-development` vor; weitere nur mit benanntem Laufzeitfehler (auch bei `Tests: keine`); halte die Konventionen aus der CLAUDE.md des Repos ein und melde am Ende ehrlich, was erledigt, was offen und was fehlgeschlagen ist, mit Commit-SHAs und Testausgabe.
- **Hooks:** NS-AGENT sperrt Subagenten. NS-GIT sperrt in echten Repos `checkout`, `switch`, `restore`, `stash`, `reset`, `rebase`, `push`, `merge`, `pull`, `cherry-pick`, `clean`, Worktree- und Branch-Verwaltung (`add`, `commit` und lesende Befehle bleiben frei). NS-CD und NS-RM sperren `cd` und `rm` mit ungesetzter Variable und `rm -r` am Kettenanfang. NS-ENDSTAND lehnt die Übergabe ab, solange eigene Edits uncommittet im Repo liegen (committen, wenn dein Briefing Commits erlaubt, sonst von Hand zurücknehmen). NS-BROWSER sperrt `browser_navigate` und `browser_tabs` (neu) zu nicht lokalen Ursprüngen sowie `browser_run_code_unsafe`; `browser_evaluate`, Klicks und Weiterleitungen sieht er nicht. Wegwerf-Repos: `d=$(mktemp -d) && cd "$d" || exit 1`, in Folgeaufrufen den Pfad wörtlich.
- **Prüfung:** Keine Edits außerhalb eines zugewiesenen Worktrees (Ausnahme, wenn das Briefing eine Abnahme beauftragt: `~/.claude/abnahme/` und deine eigenen Dateien in Playwrights Ausgabeordner `.playwright-mcp/`), keine schreibenden git-Befehle in Repo und Worktrees; Edits und git-Befehle im eigenen Wegwerf-Repo sind erlaubt. Im Audit von `security-audit` erlauben die Hooks Bash nur für `poc.py`, Lesen nur unter den Wurzeln des Audits und Write nur im Ausgabeordner (`NS-SKRIPT`, `NS-HOST`, `NS-NETZ`, `NS-LESEN`, `NS-AUSGABE`, `NS-WERKZEUG`). Wegwerf-Repos und Messskripte nur in einem frischen `mktemp -d`-Verzeichnis (Rezept siehe oben), in Folgeaufrufen dessen Pfad wörtlich statt `$d`. Belege jeden Befund mit Datei und Zeile; was du nicht belegen kannst, kennzeichne als Verdacht.
