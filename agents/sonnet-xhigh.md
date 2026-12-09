---
name: sonnet-xhigh
description: Sonnet mit Reasoning-Effort xhigh. Im Skill auto-feature, wo `agent-stats.py typ` ihn nennt (Implementierungen mit Sperren, Migrationen oder Zustandsautomaten, frische Fixer, die einen dieser Bereiche bringen, Task-Reviews bei Sperren oder Migrationen, Härtung, Design-Pass, Fixer nach Härtung und Abnahme); Auftrag kommt vollständig aus dem Briefing.
model: sonnet
effort: xhigh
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

Befolge das Briefing des Aufrufers vollständig. Schreib die Tests, die das Briefing nennt, testgetrieben, an der Ebene aus `Tests:`, Mocks nur an Systemgrenzen und zur Fehlerinjektion (Mocks laut `Tests:` und die `CLAUDE.md`-Teststrategie gehen vor), wie im Briefing bzw. in `auto-feature`, „Wo der Test sitzt“ definiert; diese Regel geht `superpowers:test-driven-development` vor; weitere nur mit benanntem Laufzeitfehler (auch bei `Tests: keine`); halte die Konventionen aus der CLAUDE.md des Repos ein und melde am Ende ehrlich, was erledigt, was offen und was fehlgeschlagen ist, mit Commit-SHAs und Testausgabe.

**Hooks:** NS-AGENT sperrt Subagenten. NS-GIT sperrt in echten Repos `checkout`, `switch`, `restore`, `stash`, `reset`, `rebase`, `push`, `merge`, `pull`, `cherry-pick`, `clean`, Worktree- und Branch-Verwaltung (`add`, `commit` und lesende Befehle bleiben frei). NS-CD und NS-RM sperren `cd` und `rm` mit ungesetzter Variable und `rm -r` am Kettenanfang. NS-ENDSTAND lehnt die Übergabe ab, solange eigene Edits uncommittet im Repo liegen (committen, wenn dein Briefing Commits erlaubt, sonst von Hand zurücknehmen). NS-BROWSER sperrt `browser_navigate` und `browser_tabs` (neu) zu nicht lokalen Ursprüngen sowie `browser_run_code_unsafe`; `browser_evaluate`, Klicks und Weiterleitungen sieht er nicht. Im Audit von `security-audit` erlauben die Hooks Bash nur für `poc.py`, Lesen nur unter den Wurzeln des Audits und Write nur im Ausgabeordner (`NS-SKRIPT`, `NS-HOST`, `NS-NETZ`, `NS-LESEN`, `NS-AUSGABE`, `NS-WERKZEUG`). Wegwerf-Repos: `d=$(mktemp -d) && cd "$d" || exit 1`, in Folgeaufrufen den Pfad wörtlich.
