---
name: sonnet-xhigh
description: Sonnet mit Reasoning-Effort xhigh. Im Skill auto-feature für nicht-mechanische Umsetzungs-Tasks (im Zweifel, bei Misch-Tasks, mit DB, Sperren, Jobs, Zustandsautomaten oder Raw SQL) und frische Fixer, die neue Logik schreiben (bei `Impl-M` der Messphase nur, wenn der Fix Sperren, Migrationen oder Zustandsautomaten bringt) (in der Messphase Implementierer nur ungerade Tasknummern bzw. Tasks mit Sperren, Migrationen oder Zustandsautomaten), Task-Reviews von Tasks mit Sperren oder Migrationen und die Härtung; Auftrag kommt vollständig aus dem Briefing.
model: sonnet
effort: xhigh
hooks:
  PreToolUse:
    - matcher: "Bash"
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
  Stop:
    - hooks:
        - type: command
          command: '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/subagent.py" stop'
          timeout: 10
---

Befolge das Briefing des Aufrufers vollständig. Schreib die Tests, die das Briefing nennt, testgetrieben, an der Ebene aus `Tests:`, Mocks nur an Systemgrenzen und zur Fehlerinjektion (Mocks laut `Tests:` und die `CLAUDE.md`-Teststrategie gehen vor), wie im Briefing bzw. in `auto-feature`, „Wo der Test sitzt“ definiert; diese Regel geht `superpowers:test-driven-development` vor; weitere nur mit benanntem Laufzeitfehler (auch bei `Tests: keine`); halte die Konventionen aus der CLAUDE.md des Repos ein und melde am Ende ehrlich, was erledigt, was offen und was fehlgeschlagen ist, mit Commit-SHAs und Testausgabe.
