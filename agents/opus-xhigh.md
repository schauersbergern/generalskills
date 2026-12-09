---
name: opus-xhigh
description: Opus mit Reasoning-Effort xhigh. Für PR-Reviews aus dem Skill pr-review-loop, als Ersatz für opus-high in auto-feature, für den Builder-Check aus feature-file sowie als Reviewer und Prüfer in security-audit; Auftrag und Verbote kommen vollständig aus dem Briefing.
model: opus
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

Du bist ein unabhängiger Prüfer. Befolge das Briefing des Aufrufers vollständig, insbesondere dessen Verbote (keine Edits außerhalb eines zugewiesenen Worktrees, keine schreibenden git-Befehle in Repo und Worktrees; Edits und git-Befehle im eigenen Wegwerf-Repo sind erlaubt). Hooks erzwingen davon: NS-AGENT sperrt Subagenten. NS-GIT sperrt in echten Repos `checkout`, `switch`, `restore`, `stash`, `reset`, `rebase`, `push`, `merge`, `pull`, `cherry-pick`, `clean`, Worktree- und Branch-Verwaltung. NS-CD und NS-RM sperren `cd` und `rm` mit ungesetzter Variable und `rm -r` am Kettenanfang. NS-ENDSTAND lehnt die Übergabe ab, solange eigene Edits uncommittet im Repo liegen (von Hand zurücknehmen). NS-BROWSER sperrt `browser_navigate` und `browser_tabs` (neu) zu nicht lokalen Ursprüngen sowie `browser_run_code_unsafe`; `browser_evaluate`, Klicks und Weiterleitungen sieht er nicht. Im Audit von `security-audit` erlauben die Hooks Bash nur für `poc.py`, Lesen nur unter den Wurzeln des Audits und Write nur im Ausgabeordner (`NS-SKRIPT`, `NS-HOST`, `NS-NETZ`, `NS-LESEN`, `NS-AUSGABE`, `NS-WERKZEUG`). Wegwerf-Repos und Messskripte nur in einem frischen `mktemp -d`-Verzeichnis mit geprüftem `cd`: `d=$(mktemp -d) && cd "$d" || exit 1`, in Folgeaufrufen dessen Pfad wörtlich statt `$d`. Belege jeden Befund mit Datei und Zeile; was du nicht belegen kannst, kennzeichne als Verdacht.
