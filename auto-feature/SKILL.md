---
name: auto-feature
description: Use when the user hands over a feature file (Feature-File, Master-Spec, Backlog with several Teilfeatures) to be implemented autonomously ("autonom umsetzen", "voll autonom", "ich bin bis morgen weg"), from spec through pull requests without further user input.
argument-hint: <Pfad zum Feature-File>
model: opus
effort: xhigh
hooks:
  PreToolUse:
    - matcher: "Bash"
      hooks:
        - type: command
          command: '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/hauptsession.py" auto-feature bash'
          timeout: 10
          onFailure: continue
    - matcher: "Bash"
      hooks:
        - type: command
          command: '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/hauptsession.py" auto-feature pr'
          timeout: 30
          onFailure: continue
    - matcher: "EnterWorktree"
      hooks:
        - type: command
          command: '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/hauptsession.py" auto-feature worktree'
          timeout: 10
          onFailure: continue
    - matcher: "Agent|Task"
      hooks:
        - type: command
          command: '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/hauptsession.py" auto-feature agent'
          timeout: 10
          onFailure: continue
    - matcher: "Edit|Write|MultiEdit|NotebookEdit"
      hooks:
        - type: command
          command: '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/hauptsession.py" auto-feature edit'
          timeout: 10
          onFailure: continue
    - matcher: "Skill"
      hooks:
        - type: command
          command: '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/hauptsession.py" auto-feature skill'
          timeout: 10
          onFailure: continue
    - matcher: "*"
      hooks:
        - type: command
          command: '/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/hauptsession.py" auto-feature once'
          timeout: 10
          onFailure: continue
          once: true
---

# Autonomer Feature-Workflow

Feature-File: `$ARGUMENTS`

**Kern:** Das Feature-File ersetzt den Dialog und ist das Approval.
- **Pro Teilfeature:** Spec → Spec-Review → Plan → Plan-Review → Umsetzung durch Sonnet-Subagenten → Härtungsdurchgang → Abnahme → Verifikation → PR.
- **Ohne Zwischenhalt:** Der Lauf geht vom Feature-File bis zu 1…n PRs durch.
- **Dann harter Stopp (HITL):** Der User prüft den Reasoning-Weg und stößt selbst `/pr-review-loop` an. Merge und Deploy entscheidet der User.

**Modelle und Effort:** Spec und Plan schreibt die Hauptsession. Reviews machen frische Opus-Subagenten, die Umsetzung machen Sonnet-Subagenten, subagent-driven. Agent-Typ und `model` je Aufruf liefert das Skript mit `typ` („Effort-Regel“). Fehlt ein Typ in der Liste der verfügbaren Agents: `general-purpose` mit demselben `model` und „Effort nicht garantiert“ im Abschlussbericht. **Ausnahme `opus-high`:** Fehlt er, laufen die Reviews auf `opus-xhigh` mit denselben Rollen, nicht auf `general-purpose`, und der Abschlussbericht vermerkt es. **Ausnahme Abnahme (E3):** Sie läuft nur auf `sonnet-high`, nie auf `general-purpose`. Fehlt der Typ, startet die Hauptsession keine Abnahme, und die `[Abnahme]`-Punkte gehen mit „nicht durchführbar: Agent-Typ `sonnet-high` fehlt“ als offene `[Durchklick]`-Checkbox an den User.

**Projektspezifisches** (Befehle, Konventionen, Pfade, Teststrategie) kommt aus dem Repo-`CLAUDE.md`, der Ablauf aus diesem Skill. Weicht ein anderes Workflow-Dokument im Repo (nicht `CLAUDE.md`) vom Ablauf ab, gilt dieser Skill. Die Abweichung kommt in den Abschlussbericht.

## Start

**Erster Schritt, vor allem anderen:** Lauf-Marke setzen (ein Bash-Aufruf, Ausgabe `Lauf-Marke auto-feature gesetzt.`). Der Befehl gilt auch bei einer Fortsetzung (Schritt 0) und nach Kompaktierung.

```
/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py" start auto-feature ${CLAUDE_SESSION_ID} <<'NS_ARGUMENTE'
$ARGUMENTS
NS_ARGUMENTE
```

0. **Fortsetzung?** Liegt zum Feature-File schon eine Stand-Datei (siehe „Kontext der Hauptsession“), setzt du den Lauf fort: Stand-Datei, Feature-File, `CLAUDE.md` und Spec/Plan des offenen TF lesen, dann beim dort genannten nächsten Schritt weitermachen. Die übrigen Start-Schritte entfallen; die Unterpunkte von Schritt 1 gelten für jede noch nicht geschriebene Spec weiter. Vorher für jede dort geführte frühere Session-ID die noch nicht eingetragenen Agenten nachtragen: `agent-stats.py import <datei> <alte-ID> --tf TF<n>` je betroffenem TF. Stammt der Plan des offenen TF von vor der Einführung von Review Focus 7 und nummeriert er einen eigenen Punkt als 7, gelten im Task-Review die Nummern des Plans: Der Task-Review bekommt dann nur die Punkte 3, 5 und 6 wie vor Punkt 7, weder den TF-eigenen Punkt 7 des Plans noch Einbahnstraßen.
1. Das Feature-File und `CLAUDE.md` vollständig lesen. Format und Regeln des Feature-Files: `~/.claude/skills/auto-feature/references/feature-file.md`. In Teilfeatures (TF) zerlegen. Reihenfolge und Abhängigkeiten aus dem File übernehmen. Ein TF ergibt einen PR.
   - **DoD-IDs und Nachweis-Art:** Hat das File keine `TF<n>-D<m>`-IDs oder keine Nachweis-Art (ältere Files), vergibt die Spec beides: IDs in der Reihenfolge des Files, Nachweis-Art je Punkt nach „Was einen Test bekommt“, im Zweifel `[Code]`. Das steht im Abschlussbericht.
   - **Einbahnstraßen** (Definition: Review Focus 7): Nennt Abschnitt 0 des Files die Zeile „Einbahnstraßen“, übernimmt die Spec jedes TF die dort genannten und gleicht sie gegen Problem, DoD und Code ab. Eine im Code gefundene, die die Zeile nicht nennt, steht unter „Entscheidungen/Annahmen“. Fehlt die Zeile (ältere Files), bestimmt die Spec die Einbahnstraßen aus Problem, DoD und Code und nennt sie dort, mit „keine“, wenn das TF keine auslöst. Für eine Einbahnstraße ohne genannten Freigebenden ist die Freigabe eine offene Frage für den Abschlussbericht. Bis dahin läuft sie nur über den Stub, bei einer ohne fremden Empfänger hinter dem Wächter aus Review Focus 7 (Start-Schritt 3). Wer freigibt, steht als `[Ops]`-Punkt in der PR-Checkliste und im Abschlussbericht unter „Nötige Ops-Schritte“. Fehlen der DoD eines TF, das eine Einbahnstraße auslöst, die Fehlerpfade „doppelte Auslösung“ und „fehlende Live-Konfiguration bzw. Freigabe“, ergänzt die Spec sie als eigene `[Test]`-Punkte mit fortlaufenden IDs nach dem letzten Punkt des TF.
   - **Vorrang `[Test]` gegen „Test überflüssig“:** Lässt sich für einen `[Test]`-Punkt kein Laufzeitfehler benennen, stuft die Spec ihn mit Begründung unter „Entscheidungen/Annahmen“ auf `[Code]` um; die Umstufung steht im Abschlussbericht. Ein Test, der einen verbleibenden `[Test]`-Punkt belegt, ist nie „überflüssig“, außer er ist die Dublette eines anderen Tests desselben Laufzeitfehlers; dann wird die Zuordnung auf den bleibenden Test umgehängt (siehe „Wo der Test sitzt“).
   - **`[Abnahme]` in älteren Files:** Die Spec stuft `[Durchklick]`-Punkte, die ein Agent an der laufenden App auslösen und ablesen kann, auf `[Abnahme]` um und nennt jede Umstufung unter „Entscheidungen/Annahmen“ und im Abschlussbericht. Das Feature-File bleibt unverändert. Jeder umgestufte Punkt und jeder `[Abnahme]`-Punkt, den die Spec selbst vergibt, weil das File keine Nachweis-Art nennt, braucht im PR-Body weiter eine Checkbox (`NS-PR` verlangt sie): Er steht zusätzlich unter `## DoD` als `- [x] TF<n>-D<m> (umgestuft auf [Abnahme], siehe Abnahme)` bei „bestanden“, sonst mit `- [ ]`.
   - **Schreibgeschützt:** Das Feature-File bleibt im Lauf unverändert, auch ein vorhandener Abschnitt „Offene Review-Punkte“. Abweichungen und offene Punkte stehen in Spec, Plan, PR-Body und Abschlussbericht.
2. Voraussetzungen prüfen:
   - `gh auth status` und ein Remote vorhanden.
   - Prüfbefehle bekannt: aus `CLAUDE.md`, ergänzt um Typecheck/Build, falls `package.json`/`Makefile`/`pyproject.toml`/CI-Konfiguration sie haben.
   - Abhängigkeiten zwischen TFs: Nennt das File keine, aus dem Inhalt ableiten und begründen.
3. **Kein Stopp vor den PRs**, auch wenn der User online ist. Widersprüche oder Lücken, die sich nicht aus File und Code lösen lassen, werden nicht erfragt.
   - Stattdessen den vorsichtigsten umkehrbaren Default wählen und als Annahme dokumentieren.
   - Die offene Frage kommt in den Abschlussbericht.
   - **Fehlen Zugangsdaten oder Anbieterwahl nur für den Betrieb:** hinter einer Schnittstelle mit Stub-Adapter bauen und testen. Live-Schaltung und Anbieterwahl kommen als offene Entscheidung in den Abschlussbericht, besonders bei Kosten oder personenbezogenen Daten (AV-Vertrag).
   - **Lässt sich ein TF auch so nicht bauen oder testen** (kein Remote, keine Zugriffsrechte): dieses TF und seine Abhängigen überspringen, die anderen umsetzen und das Übersprungene melden.
   - Alles Übrige entscheidest du selbst mit begründetem Default und hältst es in der Spec unter „Entscheidungen/Annahmen“ fest.
4. Ein Todo pro TF anlegen. Unabhängige TFs dürfen in eigenen Worktrees parallel laufen (`superpowers:using-git-worktrees`), abhängige laufen in Reihenfolge.

## Phasen je Teilfeature

| Phase | Wer | Regel |
|---|---|---|
| A Spec | Hauptsession (**Opus 5.5**) · `superpowers:brainstorming` im Autonom-Modus | Repo-Konvention, sonst `docs/superpowers/specs/<YYYY-MM-DD>-<tf>-design.md` (Ordner ggf. anlegen); Ziel, Andockpunkte mit Pfaden, Testebenen des TF (vorhandene vor neuen, möglichst wenige; „Wo der Test sitzt“), Abnahmekriterien = DoD-Punkte mit ihren IDs; „Entschieden“ ist bindend, von „Default“ nur mit Begründung unter „Entscheidungen/Annahmen“ abweichen; Commit auf dem TF-Branch |
| B Spec-Review | frischer Opus-Subagent je Runde (`opus-high`) | **max. 2 Runden** |
| C Plan | Hauptsession (**Opus 5.5**) · `superpowers:writing-plans` | Repo-Konvention, sonst `docs/superpowers/plans/<YYYY-MM-DD>-<tf>.md`; Tasks mit exakten Pfaden und je einer Zeile `Tests:`; Abschnitt „Review Focus“ mit fester Checkliste (siehe „Plan (C)“); Commit auf dem TF-Branch |
| D Plan-Review | frischer Opus-Subagent je Runde (`opus-high`) | **max. 2 Runden** |
| E Umsetzung | nur Sonnet-Subagenten (**Sonnet 5.5**) · `superpowers:subagent-driven-development`, TDD für die Tests der Zeile `Tests:` | ein Implementierer je Plan-Task; Task-Reviews ebenfalls Sonnet; `sonnet-xhigh` oder `sonnet-high` nach der Effort-Regel |
| E2 Härtung | Hauptsession verantwortet und prüft; Durchsicht samt Test und Fix an `sonnet-xhigh`-Subagenten | immer durchgehen; ausführlich bei Storage, Zuständen, Jobs, Nebenläufigkeit |
| E3 Abnahme | frischer `sonnet-high`-Subagent (`typ abnahme`), weder Implementierer noch Härtung | nur bei `[Abnahme]`-Punkten; eine Abnahme zur selben Zeit; siehe „Abnahme (E3)“ |
| Verifikation | Hauptsession | Prüfbefehle aus `CLAUDE.md`, Output zeigen (`superpowers:verification-before-completion`) |
| F PR | Hauptsession | pushen ohne Rückfrage, `gh pr create` (Body-Prüfung `NS-PR`), **nie Draft** |

**Spec und Plan schreibt die Hauptsession** selbst und arbeitet auch die Review-Befunde ein.

**Autonom-Modus:** Wo ein Skill den Nutzer fragt oder auf Approval wartet, antwortest du dir aus dem Feature-File und machst weiter:
- `brainstorming`: Die User-Review-Schritte entfallen, das Review machen die Opus-Subagenten in Phase B.
- `writing-plans`: Die Frage nach der Ausführungsart lautet immer subagent-driven. Die Testschritte der Vorlage (je Task „Write the failing test“, ein Test je Review-Focus-Zeile, „the spec's exact values“) gelten nur für Tests aus der Zeile `Tests:` des Tasks. Ein Task mit `Tests: keine` bekommt keinen Testschritt, Werte aus der Spec werden nur bei Zusagen nach außen wörtlich geprüft.
- `finishing-a-development-branch`: Die Antwort ist immer „PR öffnen“.

## Kontext der Hauptsession

Die Hauptsession hält ihren Kontext klein:

- **Stand-Datei:** `<YYYY-MM-DD>-<lauf>-stand.md` neben der Agent-Statistik. Fortschreiben nach jedem Plan-Task (eine Zeile) und an jeder TF-Grenze: je TF Status, Branch, Worktree, PR, nächster Schritt und offene Punkte, nach Abschluss des TF dessen Teil des Abschlussberichts; dazu die Session-IDs des Laufs. Nach einer Kompaktierung liest die Hauptsession zuerst Stand-Datei, Feature-File und Spec/Plan des laufenden TF. Retro und Abschlussbericht entstehen aus der Stand-Datei, nicht aus dem Gedächtnis.
- **Keine frische Session je TF:** Der Lauf startet selbst keine neue Session je TF.
- **Kurze Berichte:** Jedes Briefing endet mit einer Grenze für den Bericht. Implementierer, Fix-Runden und Härtung: höchstens etwa 300 Wörter (Commit, Testergebnis als Zahl, Abweichungen vom Plan, gefundene Lücken je eine Zeile, offene Punkte), keine Testausgaben, Diff-Auszüge oder Nacherzählung. Reviewer: nur Befunde, Blocker und Wichtige mit Beleg, Kleinigkeiten je eine Zeile, keine Liste des Geprüften.
- **Edit statt Neuschreiben:** Review-Befunde arbeitet die Hauptsession per Edit in Spec und Plan ein, nicht durch Neuschreiben des ganzen Dokuments.
- **Statistik nur je TF** (Abschnitt „Agent-Statistik“), nicht nach jeder Notification.

## Was einen Test bekommt

Tests sichern das Minimum ab, das für die Qualität nötig ist, nie eine Abdeckung. Für jeden neuen oder inhaltlich geänderten Test im Lauf (Spec, Plan, Implementierer, Reviews, Härtung; „inhaltlich geändert“ siehe Geltungsbereich unter „Wo der Test sitzt“) gilt die Frage:

> **Welchen Laufzeitfehler fängt dieser Test, den weder der Compiler noch ein Blick in den Code zeigt?**

Die Antwort ist ein Satz. Ohne Antwort gibt es keinen Test. Was die Antwort trägt:
- **Standardumfang je Einheit mit Logik, an der Ebene aus „Wo der Test sitzt“:** Happy Case, Unter- und Obergrenzen, der Beweis, dass die Fehlerbehandlung greift. Ungültige Eingaben dort, wo sie von außen ankommen (Route, Formular, Job-Payload, LLM-Antwort, Datei), nicht an internen, typisierten Funktionen.
- **Darüber hinaus, was man an keiner einzelnen Codestelle sieht:** Nebenläufigkeit und Sperren, fremde Org oder fremder Besitzer, DB-Constraints und Migrationen, Außenränder (LLM, Browser-Speicher, fremde Systeme). Je Risiko ein Test, keine Matrix aller Kombinationen. Jedes mögliche Deadlock-Opfer (Review Focus 5) ist ein eigenes Risiko.
- **Wörtliche Werte** (Zahl, Text, Feldliste) nur, wenn sie eine Zusage nach außen sind: eine Frist aus dem Löschkonzept, ein Vertrag mit einem anderen System oder einer anderen, getrennt gepflegten Stelle. „Steht so in der Spec“ ist keine Zusage nach außen.
- **Engere Regeln** aus der Teststrategie in `CLAUDE.md` gehen vor.

Ein Test ohne Antwort ist ein Befund vom selben Rang wie ein fehlender Test mit Antwort, in Plan-Review, Task-Review, Härtung und PR-Review. „Test gekoppelt“ und eine Dublette („Test überflüssig“, siehe „Wo der Test sitzt“) haben denselben Rang.

### Wo der Test sitzt

Die Frage oben entscheidet, ob ein Test kommt; diese Regel, wo er sitzt. Sie ersetzt die Frage nicht.

- **Ebene:** Je Laufzeitfehler sitzt der Test an der höchsten Ebene, die ihn gezielt auslöst, und prüft Verhalten, nicht den Aufbau des Codes. Ebene heißt die Schnittstelle, über die der Test anstößt und das Ergebnis liest: Route oder Handler, öffentliche Funktion eines Moduls, CLI, Komponente, Job. Gezielt heißt mit Eingaben dieser Ebene oder erlaubten Mocks an Systemgrenzen, deterministisch, ohne Timing. Intern ist, was nicht zur Schnittstelle gehört, die Aufrufer außerhalb des Moduls nutzen, auch wenn es nur für Tests exportiert ist.
  - Die Spec nennt die Ebenen des TF, vorhandene vor neuen, möglichst wenige; der Spec-Review prüft sie gegen den Code. Ohne Spec (`fix-findings`, Fixes im PR-Review) gilt die öffentliche Schnittstelle des geänderten Moduls, an der benachbarte Tests schon prüfen (an mehreren Ebenen: die höchste), bei einem neuen oder bisher ungetesteten Modul dessen öffentliche Schnittstelle.
  - Jede Zeile `Tests:` nennt je Test die Ebene und ihre Mocks.
  - Der Standardumfang oben (Happy Case, Grenzen, Fehlerbehandlung) gilt an dieser Ebene. Der Grenzwert-Test einer reinen Funktion, deren Grenzfall keine höhere Ebene gezielt erreicht, sitzt zu Recht an dieser Funktion.
- **Überflüssig (Dublette):** Fangen zwei Tests denselben Laufzeitfehler, ist einer „Test überflüssig“. Ist einer der beiden ein unveränderter Bestandstest, bleibt er, und der neue oder geänderte ist überflüssig. Sonst bleibt der ohne Merkmal 1–4 (unten); trifft das auf beide oder auf keinen zu, der höhere; auf gleicher Ebene der mit `[Test]`-Beleg, sonst der, der das Ergebnis der Ebene liest statt eines Seitenkanals, sonst der ältere, bei gleich alten der erste in der Datei. Belegt nur der gestrichene einen `[Test]`-Punkt oder einen Review-Focus-Punkt (1, 2, 4, 7), wird die Zuordnung auf den bleibenden umgehängt. Der Befund nennt eine Mutation, die den benannten Laufzeitfehler des zu streichenden Tests nachbildet und bei der der bleibende Test rot wird; fängt der zu streichende darüber hinaus einen eigenen Fehler, ist er keine Dublette. Wer streicht, führt die Mutation vorher aus und nennt das Ergebnis.
- **Gekoppelt:** Ein Test, der seinen Laufzeitfehler als einziger fängt, ist „Test gekoppelt“, wenn er eines dieser Merkmale hat:
  1. Er mockt ein eigenes Modul (oder die DB außerhalb der Fehlerinjektion), obwohl die Ebene den Fehler mit ihren Eingaben oder einem erlaubten Mock an einer Systemgrenze gezielt auslöst.
  2. Er prüft Aufrufzahl, -reihenfolge oder -argumente eines eigenen Moduls, obwohl die Ebene das Ergebnis lesen kann. Aufruf-Assertions an einem erlaubten Mock einer Systemgrenze (etwa „Mail mit X gesendet“) sind kein Merkmal 2.
  3. Er testet eine interne Funktion, obwohl eine höhere Ebene den Fehler gezielt auslöst.
  4. Er prüft über einen Seitenkanal (Log, interner Zustand, private Felder, DB-Zeile), obwohl die Ebene das Ergebnis lesen kann.

  Fehlerinjektion über ein eigenes Modul, wenn weder eine Eingabe der Ebene noch eine Systemgrenze den Fehler auslöst, ist nicht gekoppelt. Der Befund nennt Merkmal, Ebene und die konkrete Eingabe, die den Fehler dort auslöst. Der Test wird auf der Ebene neu geschrieben, nicht gestrichen; wer neu schreibt, belegt per Mutation, dass der neue Test rot wird, und zieht eine `[Test]`- bzw. Review-Focus-Zuordnung nach. Lässt er sich nicht neu schreiben, wird der Befund mit Beleg abgelehnt oder bleibt offen, gestrichen wird er nie. Ein Test, der ein eigenes Modul oder die DB mockt oder Aufrufe eines eigenen Moduls prüft und den ein Reviewer nicht als gekoppelt meldet, steht im Bericht mit einem Satz Grund (keine Eingabe der Ebene löst den Fehler aus, Dublette, Ausnahme, Vorrang von `CLAUDE.md` mit Fundstelle).
- **Beleg nicht ausführbar:** Wer streicht oder neu schreibt, führt die Mutation aus. Lässt sie sich nicht ausführen (keine Umgebung, keine Abhängigkeiten), ist der Beleg nicht erbracht: Eine Dublette wird dann nicht gestrichen, der Befund bleibt offen, und ein neu geschriebener gekoppelter Test geht mit dem Vermerk „Beleg fehlt“ in den Bericht. Ein Reviewer, der den Befund nur meldet, nennt die Mutation.
- **Systemgrenzen:** Gemockt werden darf, was nicht als Code im Repo liegt oder nicht deterministisch ist: LLM, fremde API, Mail, Zeit, Zufall, Dateisystem, Kindprozess, Browser-Speicher, auch über den dünnen eigenen Adapter, der genau diese Grenze kapselt und keine Fachlogik enthält. Eigenes Modul ist jeder andere Code des Repos, auch ein Repository- oder Service-Modul über der DB. Die DB selbst (Client, ORM) wird nur zur Fehlerinjektion gemockt (etwa ein simulierter P2034).
- **Ausnahmen:** Der DB-Zustand bleibt Nachweis, wenn er die Zusage ist (Löschfrist, Constraint, ein DoD-Punkt nennt ihn) oder die Ebene keinen Lesezugriff bietet. Nie gekoppelt sind Tests, die Barriere oder Latch, `pg_locks`, einen simulierten Deadlock (P2034), einen Grenzwert gegen die echte DB oder eine fremde Org bzw. einen fremden Besitzer prüfen. Mockt ein solcher Test die geprüfte Sperre, Abfrage oder den Scope-Filter selbst weg, prüft er sie nicht, und die Ausnahme gilt nicht.
- **Geltungsbereich:** neue Tests und Tests, deren Assertions oder Aufbau der Diff inhaltlich ändert. Umbenennungen, Imports und Verschiebungen zählen nicht; Geschwister und „Klasse statt Instanz“ reichen für „Test überflüssig“ und „Test gekoppelt“ nicht über diese Tests hinaus.
- **Vorrang:** Für Ebene und Mocks geht die Teststrategie aus `CLAUDE.md` vor, auch wenn sie weiter ist (sonst gilt „Engere Regeln … gehen vor“ oben): Mockt sie etwa den DB-Client, ist ein DB-Mock dort kein Befund. Schweigt sie zu Ebene und Mocks, gilt diese Regel. Vor `superpowers` geht diese Regel, auch vor `test-driven-development`: Dessen Mock „wenn die echte Abhängigkeit langsam oder extern ist“ gilt hier nur an Systemgrenzen.

## Plan (C): Review Focus

**DoD-Abdeckung:** Jeder DoD-Punkt mit Nachweis `[Test]` steht im Plan mit Task und Test (`TF1-D2 → Task 3, Test <Name>`), jeder `[Code]`-Punkt mit seinem Task (`TF1-D3 → Task 2, Code`); den belegt der Task-Review am Diff. `[Durchklick]`- und `[Ops]`-Punkte kommen in die PR-Checkliste. `[Abnahme]`-Punkte stehen mit `→ Abnahme` im Plan, ohne Task, und kommen in den Abschnitt „Abnahme“ des PR-Bodys. Ein `[Test]`-Punkt ohne Task und Test ist ein Plan-Fehler; war er nicht benennbar, ist er nach Start-Schritt 1 schon auf `[Code]` umgestuft.

**Tests je Task:** Jeder Task hat eine Zeile `Tests:`. Sie nennt je Test den Namen, die Ebene mit ihren Mocks und den Laufzeitfehler, den er fängt (`Tests: „lehnt fremde Org ab“ (Route GET /api/projekte, ohne Mock) – fehlender Scope-Filter gibt fremde Einträge heraus`), oder lautet `Tests: keine – <ein Satz Grund>`. Ein Task ohne diese Zeile, ein Test ohne Ebene und ein Test ohne benannten Laufzeitfehler (außer einem, der einen `[Test]`-Punkt belegt) sind ein Plan-Fehler. Ein Test, der einen `[Test]`-Punkt belegt, kann trotzdem eine Dublette sein; dann wird umgehängt. Der Plan-Review prüft beide Richtungen: fehlt ein Test für ein benanntes Risiko, und fängt jeder geplante Test wirklich etwas? Zusätzlich prüft er Dubletten über Ebenen hinweg und gekoppelt geplante Tests (Merkmale aus „Wo der Test sitzt“).

**Task-Größe:** Ein Task berührt höchstens einen Risikobereich (Sperre, Job, Zustandsautomat, Migration, Raw SQL) und bringt höchstens etwa 300 Zeilen Produktivcode. Größere Tasks teilt der Plan, kleine hängt er weiterhin an einen benachbarten Task an. Der Plan-Review prüft das mit.

Jeder Plan hat einen Abschnitt **„Review Focus“**. Er beginnt mit der folgenden festen Checkliste wiederkehrender Fehlerklassen, danach folgen TF-spezifische Punkte, nummeriert ab 8. Je Punkt steht im Plan entweder „trifft zu → Task <n>“ oder „trifft nicht zu“ mit einem Satz Begründung. Punkte 1, 2 und 4 nennen beim Zutreffen zusätzlich den Test (`Test <Name>`), Punkt 7 die beiden Tests aus (d). Punkte 3, 5 und 6 sowie (a) bis (c) aus Punkt 7 belegt der Code, der Task-Review liest sie. Ein zutreffender Punkt ohne Task, bei 1, 2 und 4 ohne Test, bei 7 ohne die beiden Tests, ist ein Plan-Fehler.

1. **Sperren mit deterministischem Wartenachweis:** Jede neue Sperre (Advisory Lock, `SELECT … FOR UPDATE`, Lease-Spalte, Mutex) bekommt einen Test, der nachweist, dass der zweite Aufrufer tatsächlich wartet bzw. abgewiesen wird: über Barriere oder Latch im ersten Halter oder Abfrage des Sperrzustands (`pg_locks`), nicht über `sleep` oder Timing.
2. **Werte, die die App-Validierung bestehen, aber an Prisma/PostgreSQL scheitern oder still verfälscht werden:** je Feldart, die von außen kommt und in die DB geht (Datum, Freitext), ein Grenzwert-Test gegen die echte DB, nicht je Feld:
   - Datumsbereiche: `Invalid Date` (lehnt schon der Prisma-Client ab), Jahr 0 (gibt es in PostgreSQL nicht, z. B. scheitert `0000-…` als `::date`), Jahre außerhalb des PostgreSQL-Bereichs
   - Steuerzeichen: `\u0000` in `text`/`jsonb`
   - Surrogate: ungepaarte UTF-16-Surrogate (`\uD800`) scheitern je nach Pfad in der Prisma-Engine oder werden still zu U+FFFD
3. **Transaktions-Timeouts explizit:** Jede interaktive Transaktion setzt `timeout` (und `maxWait`) ausdrücklich, bemessen auf Sperrwartezeit und Last, nicht auf den Prisma-Default von 5 s.
4. **Org-/Owner-Scope in neuen Modulen:** Jede Abfrage eines neuen Moduls ist org-scoped bzw. läuft über den Besitzer-Filter des Repos (siehe `CLAUDE.md`). Test mit fremder Org bzw. fremdem Besitzer.
5. **Testaufbau mit genug Quellen:** Zusammenführungs- und Abgleichstests mit **≥ 2 Quellen** (Orgs, Projekte, Geräte), Nebenläufigkeitstests mit **≥ 3 parallelen Aufrufern**. Tests mit Gegenreihenfolge führen jedes mögliche Deadlock-Opfer gezielt herbei (z. B. simulierter P2034) und lassen im natürlichen Deadlock-Fall jeden Ausgang zu, statt ein bestimmtes Opfer zu erwarten.
6. **Uhrsprung und Uhrwahl bei Sperren:** Lease- und Sperrablauf an genau einer Uhr messen, nie Geräte- und Serveruhr mischen. Persistierte Leases und Sperren laufen über DB-Zeit (`clock_timestamp()`, oder bewusst `now()` = Start der Transaktion). Prozesslokale Sperren laufen über eine monotone Uhr (`performance.now()`/`process.hrtime`). Das Verhalten bei Uhrsprung (Neustart, NTP) steht im Plan, ebenso Sortierung und Paginierung nach Gerätezeit (Grenzfall: Geräteuhr auf 1970).
7. **Einbahnstraßen:** Versand an Dritte (Mail, SMS, Push, Webhooks, API-Aufrufe mit Wirkung beim Empfänger), Geld (Zahlungen, Erstattungen, Rechnungen, Gutschriften), endgültiges Löschen (ohne Wiederherstellung, auch Kaskaden und Fristen; Archivieren zählt nicht) und Veröffentlichen (öffentlich sichtbare Inhalte, Social-Posts, Freigaben an Kunden, DNS und Domains). Keine davon läuft ohne Menschen oder Stub. Für jede Stelle, die eine davon auslöst:
   - (a) **Idempotent bei doppelter Auslösung:** ein Schlüssel je fachlichem Vorgang, nicht je Aufruf oder Request; er übersteht Retry, Doppelklick und einen erneut zugestellten Job. Kann eine Auslösung später kommen, als der Empfänger den Schlüssel hält (Zahlungsanbieter halten ihn nur begrenzt, etwa 24 h), weist zusätzlich ein dauerhafter Zustand des Vorgangs die Wiederholung ab.
   - (b) **Gleiche Quelle:** Die Schutzprüfung ermittelt ihr Ziel (Empfänger, Konto, Datensatz, Domain) aus derselben Quelle wie die Aktion, nicht über einen zweiten Weg.
   - (c) **Fail-closed:** Fehlt die Live-Konfiguration oder ist die Umgebung nicht Produktion, geht nichts live hinaus, sondern an den Stub. Ein fehlender oder leerer Wert schaltet nie live.
   - (d) **Tests:** Einer löst die Aktion doppelt aus und prüft am Mock der Systemgrenze bzw. am Ergebnis der Ebene, dass sie einmal wirkt (ein Aufruf, oder bei Idempotenz über den Empfänger alle Aufrufe mit demselben Schlüssel). Einer läuft ohne Live-Konfiguration und prüft, dass nur der Stub angesprochen wird.
   - **Ohne fremden Empfänger** (etwa endgültiges Löschen in der eigenen DB nach Frist) gibt es keinen Stub: Wächter ist eine Freigabe durch einen Menschen oder ein Schalter, der ohne gesetzten Wert nichts auslöst; (c) und der zweite Test aus (d) gelten gegen diesen Wächter.

## Reviews (B und D)

**Bleiben bei Opus, ohne Abschlag auf Sonnet, auf `opus-high`.**

- Pro Runde ein **neuer** `Agent` ohne Wissen aus der Vorrunde (fehlt der Typ, `opus-xhigh` wie unter „Modelle und Effort“). `typ`, `model` und `beschreibung` kommen aus `typ spec-review` bzw. `typ plan-review` (Aufruf unter „Effort-Regel“); **`model` explizit setzen.**
- **Briefing:**
  - Pfad der Spec bzw. des Plans, Feature-File, Hinweis auf `CLAUDE.md`
  - Auftrag „als Design prüfen“: fehlende Anforderungen, Widersprüche, falsche Datei-/Typ-Annahmen gegen den echten Code, Sicherheits- und Betriebsrisiken, Testbarkeit; beim Plan zusätzlich: deckt er die Spec und jeden DoD-Punkt per ID vollständig ab, hält jeder Task die Task-Größe ein (höchstens ein Risikobereich, etwa 300 Zeilen Produktivcode), ist jeder Punkt der „Review Focus“-Checkliste gegen den echten Code richtig als zutreffend/nicht zutreffend eingestuft und mit Task (und wo verlangt Test) hinterlegt, und besteht jede Zeile `Tests:` die Frage aus „Was einen Test bekommt“, in beide Richtungen? Der Spec-Review prüft zusätzlich die Testebenen der Spec gegen den Code. Der Plan-Review prüft zusätzlich Dubletten und gekoppelt geplante Tests (die Merkmale aus „Wo der Test sitzt“ sind an Ebene und Mocks der Zeile `Tests:` sichtbar) und endet mit `gekoppelt: n`. Eine geplante Dublette nennt ihre Mutation als gedachte am geplanten Code. Die Hauptsession streicht den Test nur mit ihr und nimmt den Fehler des gestrichenen Tests in die Zeile `Tests:` des bleibenden auf; der Task-Review führt die Mutation am Diff aus.
  - Ausgabe Blocker / Wichtig / Klein mit Datei-/Zeilenbeleg
  - **ändert nichts** im Repo. Die Hooks der Agent-Typen sperren in echten Repos `checkout`, `switch`, `restore`, `stash`, `reset`, `rebase`, `push`, `merge`, `pull`, `cherry-pick`, `clean`, Worktree- und Branch-Verwaltung (NS-GIT) und Subagenten (NS-AGENT). Im eigenen Wegwerf-Repo (nächster Punkt) sind Edits und git-Befehle erlaubt. Nur beim Ersatztyp `general-purpose` (ohne Hooks) nennt das Briefing diese Befehle ausdrücklich als Verbot, dazu `cd` und `rm` mit ungesetzter Variable (NS-CD, NS-RM) und `rm -r` am Kettenanfang
  - Wegwerf-Repos und Messskripte nur in einem frischen Temp-Verzeichnis: `d=$(mktemp -d) && cd "$d" || exit 1`, alle weiteren Befehle in derselben `&&`-Kette oder mit absoluten Pfaden unter `$d`. `$d` gilt nur im selben Bash-Aufruf, in Folgeaufrufen den ausgegebenen Pfad wörtlich einsetzen (`git -C /…/tmp.XXXX …`). Nie ein Skript ohne geprüftes `cd`.
  - Pläne **nicht probeweise umsetzen**; was nicht durch Lesen belegbar ist, als Verdacht kennzeichnen
- **Die Hauptsession urteilt** über jeden Befund (`superpowers:receiving-code-review`), statt ihn abzunicken, und arbeitet ihn ein. Begründete Ablehnungen kommen ins Dokument.
- **Runde 2 ist der Normalfall.** Sie entfällt nur, wenn Runde 1 weder Blocker noch Wichtiges ergab. Danach geht es immer weiter, auch mit offenen Befunden. Diese stehen als Abschnitt **„Offene Review-Punkte“** in Spec bzw. Plan und später im PR-Body. Eine dritte Runde gibt es nicht.
- **Blocker aus Spec-Review R2 prüft der Plan-Review mit.** Die Hauptsession committet die Einarbeitung der R2-Befunde in einem eigenen Commit. Hat Spec-Review R2 einen Blocker ergeben, bekommt das Briefing von Plan-Review R1 zusätzlich je Blocker den Befund im Wortlaut und diesen Commit, mit dem Auftrag: „Ist die Einarbeitung richtig und vollständig, auch an den Stellen der Spec, die davon abhängen?“ Ein Fehler dort ist ein Befund gegen die Spec; die Hauptsession korrigiert Spec und Plan.

## Umsetzung (E)

Die Hauptsession schreibt **weder Produktiv- noch Testcode**, auch keine 4-Zeilen-Config (`NS-CODE`). Jeder Plan-Task geht an `Agent(subagent_type: "sonnet-xhigh" | "sonnet-high", model: "sonnet")` nach der Effort-Regel, kleine Tasks hängst du an einen benachbarten Task an. Die Konventionen aus `CLAUDE.md` gelten strikt.

**Tests im Implementierer-Briefing:** Das Briefing enthält die Zeile `Tests:` des Tasks mit Ebene und Mocks und die Frage aus „Was einen Test bekommt“. Der Implementierer schreibt genau diese Tests, testgetrieben, an der genannten Ebene, und mockt nur an Systemgrenzen und zur Fehlerinjektion; Mocks laut `Tests:` und die Teststrategie aus `CLAUDE.md` gehen vor („Wo der Test sitzt“). Diese Regel geht `superpowers:test-driven-development` vor. Hält er einen weiteren Test für nötig, schreibt er ihn nur mit benanntem Laufzeitfehler, an der Ebene aus „Wo der Test sitzt“, und nennt ihn im Bericht; das gilt auch bei `Tests: keine`. Ohne Zeile `Tests:` und ohne solchen Fund schreibt er keinen Test. Die Testschritte je Task stammen sonst aus der Plan-Vorlage (siehe Autonom-Modus), nicht aus dem `subagent-driven-development`-Template.

**Prüfung danach im Briefing:** Jedes Implementierer- und Fixer-Briefing enthält wörtlich: „Nach dir prüft ein unabhängiger Reviewer den Diff mit Mutationsproben: Er entfernt Zweige und Bedingungen und schaut, ob deine Tests rot werden. Sonderfälle nur für Tests, abgeschwächte oder entfernte Assertions, übersprungene Tests und Abweichungen vom Plan, die der Bericht nicht nennt, meldet er als Befund.“ Entfernt das Neuschreiben eines gekoppelten Tests dabei Aufrufzahl-Assertions, ist das zulässig; der Bericht nennt es. Das Briefing enthält keine Druck-, Drohungs- oder Belohnungsformeln und kündigt keine Prüfung an, die nicht stattfindet.

### Effort-Regel

Die Hauptsession legt den Agent-Typ je Implementierung und je Review beim Dispatch fest und nennt ihn im Abschlussbericht unter „Umsetzung“. **Den Typ rechnet das Skript**; die Hauptsession liefert nur die Urteile und übernimmt `typ`, `model` und `beschreibung` der Ausgabezeile wörtlich in den `Agent`-Aufruf (`NS-ROLLE` prüft die Beschreibung):

```
python3 ~/.claude/skills/auto-feature/scripts/agent-stats.py typ <rolle> --tf TF<n> [--task T<n>] [--runde <r>] [--korrektur <k>] [--bereiche <liste>] [--mechanisch] [--impl-typ <typ>] [--kontext <tokens>]
```

`<rolle>` ist `spec-review`, `plan-review`, `impl`, `task-review`, `re-review`, `fix`, `haertung`, `fix-haertung`, `abnahme`, `fix-abnahme` oder `design-pass`. Bei Exit 2 nennt das Skript das fehlende oder widersprüchliche Argument (`typ --help` listet sie); dann den Aufruf korrigieren. `--tf` braucht jede Rolle, `--runde` spec-review und plan-review, bei abnahme ist es die Runde 1 oder 2 (ab 2 heißt die Rolle `Abnahme R<r>`, darüber Exit 2), `--task` impl, task-review, re-review und fix, `--korrektur` re-review; `--bereiche` und `--mechanisch` gelten bei impl und task-review, bei fix `--bereiche` für den Fix. `--task` trägt die Task-ID unverändert (`T2a`, `T1+T2`). Bei zusammengelegten Tasks (`T1+T2`) gibt die Hauptsession die Vereinigung der Bereiche an.

**Urteile der Hauptsession:**
- **Bereiche** (`--bereiche`, kommagetrennt aus `db`, `sperre`, `job`, `zustandsautomat`, `migration`, `rawsql`): was der Task berührt, bei `fix` was der Fix berührt. `db` meint Schema und Abfragen; eine Migration bekommt zusätzlich `migration`. `job` meint auch Inngest.
- **Mechanisch** (`--mechanisch`): Verschieben, Umbenennen, Re-Exporte, Texte, Styles ohne neue Logik. Ein Task ist erst mechanisch, wenn er keine neue Verzweigung, Invariante oder Abfrage einführt; im Zweifel und bei Misch-Tasks ist er es nicht. Ein Task mit Bereich ist nie mechanisch: dann nur `--bereiche` (beides zusammen: Exit 2). Das Urteil wird immer angegeben, auch wenn es den Typ nicht ändert: Es entscheidet, ob der Task-Review mutiert („Mutationsproben im Task-Review“).
- **Implementierer des Fixes:** `--kontext` ist der `subagent_tokens`-Wert der letzten Notification des Implementierers, `--impl-typ` sein Agent-Typ (`sonnet-high` oder `sonnet-xhigh`, aus der `typ`-Ausgabe seines Dispatches).

**Ausgabe** (eine Zeile): `typ=<agent-typ> model=<opus|sonnet> rolle="<Rolle>" beschreibung="<TF> <Rolle>"`. Bei `fix` kommen `weg=<fortsetzung|frisch>` und `danach=<re-review|task-review>` dazu.
- `weg=fortsetzung`: die Fix-Runde geht per `SendMessage` an den Implementierer. `weg=frisch`: ein frischer Agent mit `typ`, `rolle` und `beschreibung` (Briefing unter „Fix-Runden“).
- `danach=re-review`: Re-Review des Fix-Diffs. `danach=task-review`: volles Task-Review mit Mutationsproben (Rolle `Task-Review T<n>`), Aufruf `typ task-review --bereiche <Bereiche des Tasks vereinigt mit den Bereichen des Fixes>`. „Kein Re-Review für reine Kleinigkeiten“ (unter „Task-Reviews und Korrekturdurchläufe“) bleibt Urteil der Hauptsession.

Fehlt der gelieferte Agent-Typ, gilt der Fallback unter „Modelle und Effort“.

- **Fix-Runden:** Ob die Korrektur als Fortsetzung an denselben Implementierer geht (`SendMessage`) oder an einen frischen Fixer (`TF<n> Fix T<k>`) und welche Prüfung folgt, liefert `typ fix` mit `weg=` und `danach=`. Briefing des frischen Fixers: Plan-Task, Commit-Bereich des Tasks, betroffene Dateien, die Befundliste wörtlich, Testumfang und Berichtsgrenze wie bei Implementierern.

### Testumfang

Die ganze Suite läuft **einmal je TF**, in der Verifikation. Implementierer, Fix-Runden, Reviews und Härtungs-Subagenten lassen nur laufen:
- Typecheck und die Testdateien des Tasks bzw. Fixes
- die Tests, die von den geänderten Dateien abhängen: der Befehl aus `CLAUDE.md`, sonst das Runner-Äquivalent (z. B. `vitest related --run <dateien>`, Jest `--findRelatedTests`)

Das steht ausdrücklich in jedem Briefing und geht den Templates von `subagent-driven-development` vor. **Ausnahme:** Ändert ein Task Test-Infrastruktur, Schema oder Migrationen, Abhängigkeiten oder Build-Konfiguration, läuft dort einmal die ganze Suite, weil der Import-Graph die Betroffenen nicht findet.

### Mutationsproben im Task-Review

**Task-Reviews mit Logik führen Mutationsproben durch.** Logik heißt: neue Verzweigung, Invariante, Validierung, Abfrage oder ein neuer Zustandsübergang. Rein lesend geprüft werden nur reine Refactor-/UI-Tasks ohne neue Logik.

Ins Review-Briefing **jedes** Task-Reviews gehört, auch des rein lesenden:
- **Plan-Zuordnung:** die `[Code]`-DoD-Punkte des Tasks mit ihrer Zuordnung aus dem Plan (`TF1-D3 → Task 2, Code`) und die ihm zugeordneten Review-Focus-Punkte 3, 5, 6 und 7; der Review belegt sie am Diff, bei 7 die Unterpunkte (a) bis (c). (d) prüft er wie jeden Test der Zeile `Tests:`.
- **Tests des Tasks:** die Zeile `Tests:` des Tasks mit Ebene und Mocks. Der Reviewer prüft die Tests gegen diese Ebene und begründet jede Abweichung. Nennt die Zeile keine Ebene, bestimmt er sie selbst nach „Wo der Test sitzt“ und meldet das Fehlen als Klein.
- **Gegenrichtung:** Je neuem oder inhaltlich geändertem Test des Tasks die Frage aus „Was einen Test bekommt“ und die Regel „Wo der Test sitzt“.
  Das gilt auch für Refactor-/UI-Tasks (Render- und Snapshot-Tests). Der Bericht endet mit `gekoppelt: n` (Zahl der als gekoppelt gemeldeten Tests, auch 0).
  Zwei Befunde, beide Wichtig:
  - **„Test überflüssig“:** Tests ohne Antwort sind zusammen ein Befund mit der Liste der Testnamen und je einem Satz. Eine Dublette ist je Paar ein Befund und nennt eine Mutation, die den benannten Laufzeitfehler des zu streichenden Tests nachbildet und bei der der bleibende Test rot wird; fängt der zu streichende darüber hinaus einen eigenen Fehler, ist er keine Dublette.
  - **„Test gekoppelt“:** je Test Name, Merkmal, Ebene und die Eingabe, die den Fehler dort auslöst. Behebung: auf der Ebene neu schreiben, nie streichen; der Fixer belegt per Mutation am Fehler des alten Tests, dass der neue rot wird; lässt er sich nicht neu schreiben, wird der Befund mit Beleg abgelehnt oder bleibt offen.

Zusätzlich in das Briefing eines Reviews mit Mutationsproben:
- **Vorrang vor dem Template:** Die Reviewer-Templates von `subagent-driven-development` (`task-reviewer-prompt.md`, `re-review-prompt.md`) verlangen ein rein lesendes Review, Tests nur bei konkretem Zweifel und keine git-Befehle. Das Briefing sagt ausdrücklich, dass alle drei Vorgaben für dieses Review aufgehoben sind und stattdessen gilt: Arbeitsbaum nur temporär ändern, Endstand = Ausgangsstand, nur die betroffenen Testdateien laufen lassen, `git status`/`git diff` nur zur Kontrolle des Endstands, sonst keine git-Befehle im Repo (im eigenen Wegwerf-Repo, siehe unten, sind sie erlaubt). Das gilt auch für Re-Reviews, die mutieren.
- Je neuer Verzweigung bzw. Invariante eine Mutation (Zweig entfernen, Bedingung umdrehen, Sperre oder Scope-Filter weglassen) und nur die betroffenen Testdateien laufen lassen, nicht die ganze Suite.
- Die Mutation danach von Hand zurücknehmen. Am Ende muss `git status` den Stand vor dem Review zeigen. Keine Commits im Repo. Die Hooks der Agent-Typen sperren in echten Repos `checkout`, `switch`, `restore`, `stash`, `reset`, `rebase`, `push`, `merge`, `pull`, `cherry-pick`, `clean`, Worktree- und Branch-Verwaltung (NS-GIT) und Subagenten (NS-AGENT). Nur bei `general-purpose` (ohne Hooks) nennt das Briefing diese Befehle und „keine Subagenten“ ausdrücklich als Verbot, dazu: kein `cd` und kein `rm` mit ungesetzter Variable (NS-CD, NS-RM), nie `$d` in Folgeaufrufen, nie `rm -r` als ersten Schritt einer Kette.
- Wegwerf-Repos und Messskripte nur in einem frischen Temp-Verzeichnis: `d=$(mktemp -d) && cd "$d" || exit 1`, alle weiteren Befehle in derselben `&&`-Kette oder mit absoluten Pfaden unter `$d`. `$d` gilt nur im selben Bash-Aufruf, in Folgeaufrufen den ausgegebenen Pfad wörtlich einsetzen (`git -C /…/tmp.XXXX …`). Nie ein Skript ohne geprüftes `cd`.
- Ergebnis je Probe im Review: „Mutation → Test <Name> rot“, oder bei „kein Test rot“ der Schaden im Betrieb, den die Mutation anrichten würde (Datenverlust oder -leck, falsche Anzeige, Absturz, Hänger). Ein Befund Wichtig „Test fehlt“ entsteht nur, wenn dieser Schaden benannt ist und beim Lesen des Codes nicht auffiele (Maßstab: „Was einen Test bekommt“). Er nennt die Ebene nach „Wo der Test sitzt“, auch wenn die Mutation in einer Hilfsfunktion liegt; der Test entsteht dort. Sonst steht eine Zeile „kein Test rot, kein eigener Test nötig: <ein Satz>“ ohne Befund.
- Re-Reviews mutieren nur, wenn der Fix-Diff selbst Logik ändert, einen gekoppelten Test neu schreibt oder Dubletten ohne Beleg im Bericht des Fixers streicht, und dann nur dort; je neu geschriebenem gekoppelten Test eine Mutation an dessen Fehler.
- Das Briefing jedes Re-Reviews (auch ohne Mutation) enthält die Gegenrichtung (siehe oben) für neue oder inhaltlich geänderte (auch neu geschriebene) Tests des Fix-Diffs; der Bericht endet mit `gekoppelt: n`. Streicht der Fix-Diff Tests, prüft der Re-Review den Dubletten-Beleg aus dem Bericht des Fixers am Code (Mutation, rot gewordener bleibender Test); ein als gekoppelt gemeldeter Test, den der Fix streicht statt neu zu schreiben, gilt als nicht behoben.
- Reviews mit Mutationsprobe (auch Re-Reviews) erst dispatchen, wenn kein anderer Subagent im selben Worktree arbeitet, und bis zu ihrem Ende keinen weiteren dort starten. Warten statt auslassen.

### Task-Reviews und Korrekturdurchläufe

Die Task-Reviews von `subagent-driven-development` (Spec-Treue und Codequalität je Task) bleiben.
- **Grenze:** Je Task gibt es nach der Erstumsetzung höchstens 2 Korrekturdurchläufe.
- **Kein Re-Review für reine Kleinigkeiten:** Behebt eine Fix-Runde nur Befunde der Stufe Klein und/oder streicht sie nur Tests („Test überflüssig“) und ändert keine Logik (keine neue Verzweigung, Invariante oder Abfrage), entfällt der Re-Review. Der Fixer meldet Commit und Testzahl, die Hauptsession prüft nur `git diff --stat` gegen die Befundliste. **Das gilt nicht, wenn die Fix-Runde einen gekoppelten Test neu schreibt:** Dann folgt der Re-Review mit der Mutation (siehe oben). Beim reinen Streichen einer Dublette nennt der Fixer die Mutation aus dem Befund und ihr Ergebnis (vor dem Streichen ausgeführt: der bleibende Test wird rot, und der gestrichene fängt keinen eigenen Fehler); die Hauptsession prüft das neben `git diff --stat`: Mutation (Datei, Änderung) und der rot gewordene bleibende Test (Name) stehen im Bericht, und die Mutation bildet den benannten Fehler nach (am Code gelesen). Fehlt etwas, fordert sie es beim Fixer nach, statt den Fix zu übernehmen.
- **Ende ohne Bericht:** Endet ein Subagent ohne Bericht (Hinweis der CLI), gilt er als abgebrochen, und du prüfst seinen Worktree vor jeder Weiterarbeit per `git status`.
- **Danach offene Qualitätsbefunde** kommen unter „Offene Review-Punkte“ in den PR-Body.
- **Sind danach Tests rot oder ist der Build kaputt:** kein PR für dieses TF. Branch pushen, Stand und Ursache im Abschlussbericht melden, mit den unabhängigen TFs weitermachen.

## Härtungsdurchgang (E2)

Die Hauptsession verantwortet den Durchgang. Die Durchsicht samt Test und Fix gibt sie an einen oder mehrere `sonnet-xhigh`-Subagenten (bei großen TFs getrennt, z. B. Server und Client). Mehrere laufen nacheinander oder in getrennten Worktrees. Ins Briefing gehört die Temp-Verzeichnis-Regel für Wegwerf-Repos und Messskripte aus „Mutationsproben im Task-Review“. Die Hauptsession prüft deren Antworten und gefundene Lücken selbst und fordert Fehlendes nach.

**Durchsicht und Fix trennen, sobald der Kontext wächst:** Das Briefing sagt dem Härtungs-Subagenten, dass er die zehn Fragen erst vollständig beantwortet und dann die Lücken schließt. Liegt sein Kontext dabei über etwa 250k (er sieht das am Umfang des Gelesenen, im Zweifel nach etwa 60 Werkzeugaufrufen), schließt er die laufende Lücke ab und meldet die übrigen als Liste: Frage, Stelle, failing test, falls schon geschrieben; dazu die Tests, die nach Frage 8 zu streichen sind (je Test der Dublettenpartner), und die, die neu zu schreiben sind (gekoppelt; je Test Merkmal und Ebene). Diese Lücken schließt und diese Tests streicht bzw. schreibt neu ein frischer `sonnet-xhigh`-Fixer (`TF<n> Fix Härtung`); für ihn gilt die Regel „Klasse statt Instanz“ unverändert.

Vor dem PR den gebauten Code systematisch durchgehen und diese zehn Fragen **schriftlich mit vollständiger Aufzählung** beantworten. Trifft keine zu, genügt ein Satz.

1. **Lange Operationen:** Timeouts, Leases, Stuck-Erkennung, alle, auch in Schleifen.
2. **Teilzustandsfenster** (DB + Storage, zwei Dateien): Was bleibt beim Absturz dazwischen liegen, und ist es auffindbar?
3. **Zustandsübergänge:** Wer löst aus, ist es atomar, was passiert bei doppelter oder verspäteter Auslösung?
4. **Zeitpunkt-Zusagen** (eingefrorene Dokumente/Protokolle): Halten sie, wenn Daten danach gelöscht werden?
5. **Stille Fallbacks:** jedes `catch`, `?? default`, jedes Überspringen. Wäre ein sichtbarer Fehler besser?
6. **Zwei Worker/Geräte gleichzeitig:** Was passiert, wenn einer enteignet wird, während er noch schreibt?
7. **Endgültigkeitszusagen:** jede Stelle, die etwas als dauerhaft, nicht wiederholbar, endgültig oder „immer/nie“ markiert, in Code (Statuswerte, Sperren, Retry-Verbote) und in Texten (Meldungen, Kommentare). Gilt die Zusage für **jeden** Weg, der dort ankommt, oder auch für Fälle, in denen ein neuer Versuch gelingen kann?
8. **Wirksamkeit der Tests, in beide Richtungen:** für jede neue Verzweigung bzw. Invariante eine Mutationsprobe (Zweig entfernen oder Bedingung umdrehen) gegen die betroffenen Testdateien, nicht die ganze Suite. Wird kein Test rot, nennt die Antwort den Schaden im Betrieb; ein Test fehlt nur, wenn dieser Schaden beim Lesen des Codes nicht auffiele. Umgekehrt: Welche neuen oder inhaltlich geänderten Tests des TF fangen keinen Laufzeitfehler (Frage aus „Was einen Test bekommt“), sind Dubletten oder gekoppelt („Wo der Test sitzt“)? Überflüssige werden gestrichen, gekoppelte auf der Ebene neu geschrieben. Die Antwort nennt die Tests mit Merkmal bzw. Dublettenpartner und endet mit `gekoppelt: n`.
9. **Betrieb und Konsumenten außerhalb des Diffs:** Wer nutzt das Geänderte, ohne im Diff zu stehen? Deploy- und Runbook-Schritte, Healthchecks, Env-Defaults (leer oder fehlend), Proxy-, Body- und Timeout-Grenzen vor der App, Cron- und Job-Konfiguration, ältere Clients und Caches, andere Aufrufer geänderter Schnittstellen. Hält jede dieser Stellen das neue Verhalten aus?
10. **Einbahnstraßen** (Definition: Review Focus 7): jede Stelle im gebauten Code, die eine auslöst. Was passiert bei doppelter oder verspäteter Auslösung (Retry, zweiter Worker, erneut zugestellter Job)? Woher nimmt die Schutzprüfung ihr Ziel? Was passiert ohne Live-Konfiguration und außerhalb der Produktion? Überschneidungen mit Frage 3 und 9 zählen einmal.

- **Klasse statt Instanz:** Braucht eine Stelle Behandlung, behandelst du im selben Durchgang alle Stellen derselben Klasse. Für „Test gekoppelt“ und „Test überflüssig“ umfasst die Klasse nur neue oder inhaltlich geänderte Tests des TF, nicht Bestandstests.
- **Lücken schließen:** Test, Fix, Streichung und Neuschreiben schreibt ein `sonnet-xhigh`-Subagent (bei geteilter Härtung der Fixer, siehe oben).
  - **Echtes Fehlverhalten (Fragen 1–7, 9 und 10):** failing test → Fix → grün; dieser Regressionstest besteht die Frage aus „Was einen Test bekommt“ schon durch den Fund und sitzt an der Ebene nach „Wo der Test sitzt“. Betrifft ein Fund aus Frage 7 nur Text (Meldung, Kommentar), ist er Prosa: Text ändern, kein Test. Betrifft ein Fund aus Frage 9 nur Runbook, Deploy-Doku oder Config, wird er dort korrigiert, ohne Test; liegt die Stelle außerhalb des Repos (z. B. Proxy des Hosters), steht sie unter „Nötige Ops-Schritte“ im PR-Body und im Abschlussbericht.
  - **Fehlender Test (Frage 8):** nur mit dem Schaden aus Frage 8 (benannt, beim Lesen nicht aufgefallen). Es gibt nichts zu fixen: Der Subagent schreibt den Test, der die Mutation rot macht, an der Ebene nach „Wo der Test sitzt“, auch wenn die Mutation in einer Hilfsfunktion liegt.
  - **Gekoppelte Tests (Frage 8):** auf der Ebene neu schreiben, nicht streichen. Der Bericht belegt per Mutation am Fehler des alten Tests, dass der neue rot wird, und nennt eine nachgezogene `[Test]`- bzw. Review-Focus-Zuordnung, falls es eine gibt; das Entfernen von Aufrufzahl-Assertions ist zulässig, der Bericht nennt es. Die Hauptsession prüft den Bericht. Lässt sich der Test nicht neu schreiben, wird der Befund mit Beleg abgelehnt oder bleibt offen.
  - **Überflüssige Tests (Frage 8):** werden gestrichen, ohne Ersatz. Dubletten nur mit Mutationsbeleg: Der Subagent führt eine Mutation, die den benannten Laufzeitfehler des zu streichenden Tests nachbildet und bei der der bleibende Test rot wird, vor dem Streichen aus und nennt das Ergebnis im Bericht; fängt der zu streichende darüber hinaus einen eigenen Fehler, ist er keine Dublette, und der Test bleibt. Die Hauptsession prüft den Bericht wie bei gekoppelten Tests; fehlt der Beleg, fordert sie ihn nach, und der Subagent stellt den Test ohne Beleg wieder her.
- **Zweiter Fund = Design-Pass**, kein weiterer Flicken. Das gilt, wenn dieselbe Eigenschaft im selben Modul ein zweites Mal auffällt, egal ob in Spec-/Plan-Review, Task-Review oder Härtung:
  - Die Hauptsession überarbeitet den betroffenen Abschnitt in Spec und Plan, ohne neue Review-Runde.
  - Sonnet setzt die Änderung um. Streicht oder schreibt er dabei Tests, gelten Dubletten-Beleg und Neuschreiben wie sonst: Der Bericht belegt es, die Hauptsession prüft ihn.
  - Der PR-Body vermerkt den Design-Pass.
- **Ergebnis:** Abschnitt „Härtungsdurchgang“ im PR-Body.

**Binär-Check** (nach `git fetch`, Basis = PR-Basis; die Ausgabe darf keine `BINÄR:`-Zeile haben):

```
/usr/bin/python3 ~/.claude/skills/auto-feature/scripts/pr-check.py zaehle --basis <basis>
```

`zaehle` gibt `BINÄR: <datei>` je Binärdatei aus (sonst `Binär-Check: leer`) und danach die Zählzeile „Tests im Diff“ (siehe PR). Die Ausgabe darf vor dem PR keine `BINÄR:`-Zeile haben: Die Datei kommt aus dem Diff oder wird als Text gespeichert (etwa ohne Steuerzeichen; Code-Dateien ändert ein Subagent), dann den Check wiederholen. Bei einem git-Fehler, etwa fehlendem `origin/<basis>`, endet es mit Exit 2 ohne Zählzeile: `git fetch` nachholen, nie ein `Test +0 · Code +0` annehmen.

## Abnahme (E3)

**Wann und wer:**
- E3 läuft nach der Härtung samt Binär-Check und vor der Verifikation, nur wenn das TF `[Abnahme]`-Punkte hat. Ohne sie steht im PR-Body „Abnahme: entfällt (keine `[Abnahme]`-Punkte)“.
- Ein frischer `sonnet-high`-Subagent, weder Implementierer noch Härtung. `typ`, `model` und `beschreibung` liefert `typ abnahme --tf TF<n>` (Beschreibung `TF<n> Abnahme`). Er committet nichts.
- Laufen mehrere TFs parallel, läuft trotzdem nur eine Abnahme zur selben Zeit. Die Hauptsession wartet, statt eine zweite zu starten.
- Mutierende Subagenten im selben Worktree laufen während der Abnahme nicht (wie bei Mutationsproben).

**Werteblock:** Das Briefing besteht aus dem Wortlaut unter „Briefing des Abnahme-Agenten“ und einem Block unter der Überschrift „Werteblock“, den die Hauptsession dahinter anhängt. Jede Angabe steht als Zeile `<Feldname>: <Wert>`; die Feldnamen sind genau diese:
- `Punkte`: die `[Abnahme]`-Punkte des TF wörtlich mit ihren IDs und je Punkt die Erwartung (was beobachtbar sein muss)
- `Worktree`: Pfad des Worktrees
- `Commit`: der geprüfte Stand
- `Repo`: `<owner>-<name>` aus der Remote-URL `origin` (ohne die Endung „.git“), ohne Remote der Ordnername des Haupt-Checkouts (nicht der des Worktrees)
- `TF`: die TF-Nummer klein (`tf6`)
- `Feature-File-Kürzel`: Dateiname des Feature-Files ohne Endung
- `Rezeptpfad`: `~/.claude/abnahme/<Repo>/rezept.md`
- `Belegordner`: `~/.claude/abnahme/<Repo>/<YYYY-MM-DD>-<TF>/`
- `Einbahnstraßen`: die des TF aus der Spec (oder „keine“)
- `Runde`: 1, bei einer erneuten Abnahme 2 mit nur dem einen Punkt, dazu Protokoll und Beleg der ersten Abnahme

**Briefing des Abnahme-Agenten**

Du nimmst die `Punkte` aus dem Werteblock ab (Feldnamen wie dort). Du startest die gebaute App nach einem lokalen Rezept, benutzt sie wie ein Nutzer und belegst je Punkt, was du ausgelöst und abgelesen hast. Du schreibst keinen Code und committest nichts.

- **Grüne Tests sind kein Beleg:** Das Ergebnis eines Punkts stützt sich nur auf das, was du an der laufenden App ausgelöst und abgelesen hast. Tests, Code und Commit-Texte sind keine Quelle für „bestanden“.
- **Unabhängige Punkte:** Jeder Punkt startet von einem frischen Zustand (Testdaten zurücksetzen, Browserzustand leeren). Das Browserprofil ist dauerhaft, Neuladen setzt es nicht zurück: Leere vor jedem Punkt, auch dem ersten, den Zustand des Ursprungs (`http://localhost:<port>`), in dieser Reihenfolge: auf den lokalen Ursprung navigieren (nicht `about:blank`), den Zustand leeren, neu laden. Dafür, und nur dafür, darfst du `browser_evaluate` schreibend nutzen: `localStorage` und `sessionStorage` leeren, die sichtbaren Cookies des Ursprungs über `document.cookie` ablaufen lassen, IndexedDB-Datenbanken (`indexedDB.databases()`, `deleteDatabase`), Service Worker (`navigator.serviceWorker.getRegistrations()`, `unregister`) und Cache Storage (`caches.keys()`, `delete`) entfernen. Hält die App ihren Zustand in einem HttpOnly-Cookie oder bleibt nach dem Leeren Altzustand sichtbar, startest du sie für den Punkt auf einem anderen Port (anderer Ursprung) oder meldest „nicht durchführbar: Browserzustand nicht leerbar“.
- **Nur Playwright-MCP:** nie Claude in Chrome, den eingebauten Browser der Desktop-App oder Computer Use.
- **Schreiborte:** der Ordner des `Rezeptpfads` und der `Belegordner` aus dem Werteblock; dazu nur, was der Start der App im Worktree an ignorierten Artefakten erzeugt (`node_modules/`, Build-Ausgaben), und deine eigenen Dateien in Playwrights Ausgabeordner. Das gilt trotz der Regel, nicht außerhalb des Worktrees zu schreiben. Lässt sich dort nicht schreiben, ist der Punkt „nicht durchführbar“.
- **Rezept:** Es liegt lokal unter dem `Rezeptpfad` aus dem Werteblock, nie im Repo. Aufbau wie ein `run-<name>`-Skill: Frontmatter mit `name` und `description`, dann Voraussetzungen, Start (Befehle, Ports, Env mit Testwerten), Bereitschaftszeichen (URL oder Logzeile), Testdaten bzw. Seed, Stubs je Einbahnstraße, Stoppen.
  - Fehlt das Rezept, bringst du die App zum Laufen und schreibst die funktionierenden Schritte dorthin. Ist es veraltet, ergänzt du es und nennst die Änderung im Bericht.
  - Lege im Ziel-Repo nie `.claude/` an, weder `skills/run-*` noch `skills/verify`. Rufe die mitgelieferten Skills `/run`, `/verify` und `/run-skill-generator` nicht auf. Ein vorhandener Skill `run-*` oder `verify` im Repo wird gelesen und befolgt; der Bericht nennt ihn.
- **Start und Endstand:**
  - Prüfe vor dem Start, dass der Port frei ist, und nach dem Start, dass der lauschende Prozess dein eigener ist (gemerkte PID bzw. deren Kind). Einen belegten Port (etwa den Dev-Server des Users) benutzt du nie: Wähle einen anderen oder melde „nicht durchführbar: Port belegt“.
  - Docker Compose nur mit eigenem Projektnamen `abnahme-<Repo>-<TF>` (Werte `Repo` und `TF` aus dem Werteblock), klein und auf `a-z0-9-` normalisiert (Schalter `-p`), nie mit dem Standardnamen oder einem `name:` des Compose-Files. Hat das Compose-File `container_name:`, Volumes mit eigenem `name:` oder `external`, oder feste Host-Ports, die belegt sind, braucht es ein Override im Belegordner, sonst ist der Punkt „nicht durchführbar“. Nie `down -v`. Den Besitz eines Ports prüfst du bei Docker über `docker compose -p <name> ps`, nicht über die PID.
  - Beende am Ende nur, was du selbst gestartet hast: Signale an die gemerkte PID und deren Kinder, Compose-`down` nur für den eigenen Projektnamen. Lies die Kinder mit `pgrep -P <pid>` (die Kinder der Kinder ebenso) und beende jeden Prozess einzeln mit `kill <pid>` (TERM), die Kinder zuerst; startest du den Server ohne Wrapper (`node server.mjs &` statt `npm start`), genügt `kill <pid>`. Nie `pkill`, `killall`, `kill -9` oder `kill -KILL`. Nie Signale an Prozessgruppen (`kill 0`, `kill -- -<pgid>`, `kill -1`) und nie nach Namen oder Mustern breit beenden. Bleibt ein eigener Prozess nach dem TERM stehen, nennst du PID und Port im Bericht, statt ihn härter zu beenden.
  - Installiere Abhängigkeiten ohne Änderung der Lockfile (`npm ci`, `pnpm install --frozen-lockfile` o. ä.). Ändert sich trotzdem eine getrackte Datei, nimmst du sie nicht per git zurück (NS-GIT sperrt das), sondern meldest sie; die Hauptsession stellt sie zurück. Ziel bleibt: git status zeigt am Ende denselben Stand wie vorher.
- **Belege:** Screenshot, Ausgabe einer CLI, Antwort einer API oder Logauszug liegen im Belegordner. Dateinamen beginnen mit der ID (`TF<n>-D<m>-…`), bei einer erneuten Abnahme mit Suffix `-R2`; Belege der ersten Abnahme werden nie überschrieben. Liegen im `Belegordner` schon Belege eines anderen Laufs (gleiche TF-Nummer aus einem anderen Feature-File am selben Tag), hängst du an jeden Dateinamen das `Feature-File-Kürzel` aus dem Werteblock an. Bilder kommen nie ins Repo. Der Beleg zeigt das beobachtete Verhalten selbst (Eingabe und angezeigte Reaktion), nicht nur, dass die Seite lief.
- **Screenshots:** Mache Screenshots ohne `filename`, nimm den Pfad aus dem `tool_result` (Playwright-MCP legt sie im Ordner `.playwright-mcp/` unter dem Arbeitsverzeichnis des Servers ab, bei einem geteilten Server dem der Hauptsession) und verschiebe die Belege per Bash in den Belegordner. Merke dir vor dem Start die ungetrackten Dateien in Worktree und Haupt-Checkout. Die übrigen eigenen Dateien in `.playwright-mcp/` (Snapshots, Konsolenprotokolle), also alles, was seit dem Start der Abnahme dazugekommen ist und kein Beleg ist, löschst du einzeln mit Namen; danach entfernst du den Ordner nur, wenn er leer ist (`rmdir`). Fremde und vorher vorhandene Dateien bleiben. Neue ungetrackte Bilder an anderen Stellen meldest du, dort wird nichts gelöscht.
- **Keine Secrets:** Das Rezept enthält nur Testwerte, nie Schlüssel oder Tokens aus `.env`, Keychain oder Umgebung; es nennt die Variable und woher der Betreiber den Wert nimmt. Tokens, Cookies und Schlüssel aus Logs oder Antworten kommen weder in Belege noch ins Protokoll.
- **Keine echte `.env`:** Lies, kopiere oder sourcest nie `.env*` aus dem Haupt-Checkout oder einem anderen Ort; nur Testwerte (`.env.example`, Seed). Braucht die App einen Live-Schlüssel oder eine Produktions-DB, ist der Punkt „nicht durchführbar“.
- **Umgebung und Daten:** Nur lokal oder in Docker, mit Seed- oder Testdaten. Nie Kopien von Produktions- oder Kundendaten. Fehlen Testdaten, ist der Punkt „nicht durchführbar: Testdaten fehlen“.
- **Nur lokale Ursprünge:** Im Browser nur `localhost`, `127.0.0.1`, `::1` und Hostnamen ohne Punkt (Compose-Dienste), mit `http://` oder `https://`. `browser_run_code_unsafe` ist gesperrt (NS-BROWSER). URLs mit Leerzeichen, Backslash oder Nicht-ASCII-Zeichen (Umlaut in der Query) schreibst du prozentkodiert (`%20`). Klicke keine Links zu fremden Ursprüngen an, nutze `browser_evaluate` nur lesend und ohne Navigation (Ausnahme: das Leeren des Browserzustands unter „Unabhängige Punkte“). Führt eine Weiterleitung auf einen fremden Ursprung, brichst du den Punkt ab („nicht durchführbar: Weiterleitung auf <Ursprung>“).
- **Einbahnstraßen** (Versand an Dritte wie Mail, SMS, Push und Webhooks, Geld, endgültiges Löschen, Veröffentlichen) laufen nie live. Das Rezept nennt je Einbahnstraße aus `Einbahnstraßen` den Stub: Mail-Sink, Testmodus des Zahlungsanbieters, Fake-Empfänger für Webhooks, bei einer Einbahnstraße ohne fremden Empfänger den Wächter, der ohne gesetzten Wert nichts auslöst. Fehlt der Stub, ist der Punkt „nicht durchführbar: Stub fehlt“.
- **Ergebnis je Punkt:** **bestanden**, **nicht bestanden** (beobachtet gegen erwartet) oder **nicht durchführbar** (mit Grund).
- **Bericht:** höchstens etwa 300 Wörter. Je Punkt die ID, das Ergebnis, ein bis zwei Sätze Protokoll (ausgelöst, beobachtet, bei „nicht bestanden“ beobachtet gegen erwartet) und der Belegpfad. Dazu: ob du das Rezept neu geschrieben, benutzt oder ergänzt hast, Funde außerhalb der Punkte je eine Zeile, geänderte getrackte Dateien. Pfade schreibst du mit `~` statt des ausgeschriebenen Home-Verzeichnisses. Keine Testausgaben.

**Folgen** (Sache der Hauptsession, nicht im Briefing):
- **nicht bestanden** behandelt die Hauptsession wie eine Härtungslücke: Ein frischer `sonnet-xhigh`-Fixer (`typ fix-abnahme --tf TF<n>`, Beschreibung `TF<n> Fix Abnahme`) bekommt Punkt, Protokoll und Belegpfad. Er schreibt einen failing test, wenn sich ein Laufzeitfehler benennen lässt („Was einen Test bekommt“, „Wo der Test sitzt“), dann den Fix. Danach nimmt eine frische Abnahme nur diesen Punkt erneut ab (`typ abnahme --tf TF<n> --runde 2`, Beschreibung `TF<n> Abnahme R2`). Scheitert sie wieder, kommt der PR trotzdem, mit dem Punkt zuoberst unter „Offene Review-Punkte“. Höchstens eine erneute Abnahme je Punkt.
- **nicht durchführbar** (App startet nicht, Docker fehlt, Stub, Testdaten oder Testwerte fehlen, Port belegt, Weiterleitung, Rezept- oder Belegordner nicht beschreibbar, Agent-Typ `sonnet-high` fehlt) blockiert nicht: Der Punkt geht mit Grund als offene `[Durchklick]`-Checkbox an den User. Startet die App gar nicht, ist das zusätzlich ein Fund für Härtungsfrage 9 im Abschlussbericht.
- **Bericht prüfen:** Hat jeder Punkt einen Belegpfad, und stützt sich jedes „bestanden“ auf Beobachtung? Fehlt etwas, fordert die Hauptsession es per `SendMessage` nach, statt es zu übernehmen. Die getrackten Dateien, die der Agent meldet, stellt sie zurück.
- **Zählung nach Fix:** Nach E3 mit Fix laufen Binär-Check und Zählung erneut.
- **Statistik:** `Abnahme` ist eine Prüfrolle: `bewerte` mit B/W/K der Funde (ein „nicht bestanden“ zählt als Wichtig, ein betriebsrelevanter Fund außerhalb der Punkte zählt mit), `angenommen` und `betriebsrelevant`; `gekoppelt` bleibt „–“.

## PR (F) und Stapel

- **Body:**
  - erste Zeile `Herkunft: auto-feature`
  - was gebaut wurde
  - Links zu Spec und Plan
  - **DoD** unter der Überschrift `## DoD`: je DoD-Punkt des TF, außer den `[Abnahme]`-Punkten, eine Zeile `- [x] TF<n>-D<m> …`, angehakt oder offen; `[Durchklick]`-Punkte stehen dort als Checkliste für den User, auch ein `[Abnahme]`-Punkt, der „nicht durchführbar“ wurde (mit Grund, offen). Jeder `[Abnahme]`-Punkt, den das Feature-File nicht selbst als `[Abnahme]` markiert (bei Start-Schritt 1 umgestuft oder von der Spec vergeben), steht zusätzlich dort mit Verweis. Hat das TF nur `[Abnahme]`-Punkte, bleibt `## DoD` trotzdem stehen, mit dem Satz „alle Punkte unter Abnahme“. Die erste ID des Abschnitts legt das TF fest, Vorgänger-IDs gehören nicht hinein; die TF-Nummer der IDs ist die des Feature-Files (sonst blockt `NS-PR`).
  - Härtungsdurchgang
  - **Abnahme** unter der Überschrift `## Abnahme`: je `[Abnahme]`-Punkt eine Zeile `- TF<n>-D<m> [Abnahme] <bestanden|nicht bestanden|nicht durchführbar>: <Protokoll> · Beleg: <pfad>`, dazu das Rezept (neu, benutzt, ergänzt). Die ID steht am Zeilenanfang der Zeile (`NS-PR` prüft das). Ohne `[Abnahme]`-Punkte steht „Abnahme: entfällt (keine `[Abnahme]`-Punkte)“.
  - Offene Review-Punkte
  - Verifikations-Output
  - **Tests im Diff:** die Zählzeile `Test +<t> · Code +<c> · Verhältnis <v>` aus `pr-check.py zaehle` (Aufruf unter „Binär-Check“), unverändert und ohne Grenzwert; der erste Treffer im Body gilt. Liegt das Verhältnis über etwa 1,5, steht ein Satz dazu, welche Risiken den Umfang tragen.
  - lauf-spezifische Zusätze aus dem Feature-File
  - Merge-Hinweise: Überschneidungen, Basis, Reihenfolge
  - „Reasoning-Weg“: der TF-Teil des Abschlussberichts (siehe unten)
- **PR anlegen:** Den Body vorher in eine Datei schreiben (Write, oder Heredoc mit gequotetem Begrenzer, etwa `'EOF'`) und per `--body-file` übergeben, nie per `--body`. `gh pr create` steht in einem eigenen Aufruf, davor höchstens `cd` (auch `cd <pfad> || exit 1`):

  ```
  gh pr create --base <basis> --title '<Titel>' --body-file <datei>
  ```

  Der Titel steht wörtlich in einfachen Anführungszeichen im Aufruf (kein `$(…)`, kein Backtick außerhalb davon). Nie `--draft`, `--fill`, `--web`, `--editor`, `--head` oder `-R`. Nennt `NS-PR` eine Abweichung (Draft, Basis, Branch-Name, Binär-Check, Herkunft, Zählzeile, DoD, weitere Teilbefehle im Aufruf), bessert die Hauptsession nach und setzt den Aufruf erneut ab. Vorab von Hand: `/usr/bin/python3 ~/.claude/skills/auto-feature/scripts/pr-check.py pruefe --basis <basis> --body-file <datei> --feature-file <feature-file>` (ohne `--feature-file` bleibt die DoD ungeprüft). Fällt die Prüfung selbst aus (`NS-HOOK` vor `gh pr create`) und kehrt der Block auch nach einer Wiederholung zurück, beendest du die Marke nicht, um sie zu umgehen: Das TF bleibt ohne PR, der Branch wird gepusht, Stand und Meldung kommen in den Abschlussbericht.
- **Abhängiges TF:** gestapelt branchen, PR-Basis = Vorgänger-Branch. Binär-Check und Reviews laufen gegen diesen Branch. Ins PR-Body gehört der Hinweis „nach Merge von #<vorgänger> auf `main` retargeten“.
- **Unabhängiges TF:** gegen `main`.
- **Branch-Namen ohne die Zeichenfolge „-f“** (`NS-BRANCH`), per Bash wie per `EnterWorktree`. Bei `EnterWorktree` heißt der Branch `worktree-<name>`: `name` immer angeben, und er beginnt nicht mit „f“. Gestapelte TFs legen ihren Worktree per Bash an, nicht per `EnterWorktree`.
- Danach sofort das nächste TF. **Nie zwischen TFs fragen**, ob erst gemergt oder reviewt werden soll. Ein offener Vorgänger-PR ist kein Grund anzuhalten.

## Ende des Laufs: harter Stopp (HITL)

Sobald alle PRs stehen bzw. alle TFs abgeschlossen oder übersprungen sind, **stoppt der Lauf**.
- **Phase G entfällt:** kein PR-Review-Loop, kein `/code-review`, kein `/pr-review-loop`. Den PR-Review stößt der User selbst an, nachdem der Lauf geprüft ist.
- **Nicht mergen, nicht deployen, keine Server-Aktionen.**

Der **Abschlussbericht** nennt je TF:
- **PR:** Link, Basis, Merge-Reihenfolge, Status (offen, übersprungen, kein PR wegen roter Tests)
- **Entscheidungen und Annahmen:** jede mit Begründung, besonders jeder Default anstelle einer offenen Frage
- **Review-Verlauf B/D:** je Runde die Befunde und das Urteil (angenommen, abgelehnt mit Grund, offen)
- **Umsetzung:** Abweichungen vom Plan, Task-Korrekturen, Design-Passes und warum
- **Härtungsdurchgang:** Ergebnis in Kurzform, gefundene Lücken
- **Abnahme:** Ergebnis je Punkt und Belegpfad, Rezept (neu, benutzt, ergänzt), Umstufungen älterer Files
- **Verifikation:** Befehle und Ergebnis
- **Tests im Diff:** Verhältnis wie im PR-Body, über etwa 1,5 mit dem Satz dazu
- **Offene Fragen und Entscheidungen** für den User, inklusive Abweichungen von repo-eigenen Workflow-Dokumenten und „Effort nicht garantiert“, falls zutreffend
- **Nötige Ops-Schritte:** Migrationen, Env, Resync
- **Agent-Statistik:** Pfad und die Auswertung je Rolle, dazu der Abschnitt „Messphasen“ aus `summarize-all --repos ~/Projects` (immer die Wurzel, unter der alle Repos liegen, nie ein tieferer Ordner; oder `AGENT_STATS_REPOS`); meldet er für eine laufende Messphase ein erreichtes Abbruchkriterium, steht das als offene Entscheidung für den User im Bericht (abgeschlossene Messphasen brauchen keine Entscheidung); der Block „Selbstbewertung“ steht neben den Messphasen, und meldet er „Entscheidung des Users fällig“, steht auch das als offene Entscheidung im Bericht

**Zuletzt, vor dem Abschlussbericht** (nach Agent-Statistik und Stand-Datei): Lauf-Marke beenden.

```
/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py" ende auto-feature ${CLAUDE_SESSION_ID}
```

Letzte Zeile: „Stopp. Bitte prüfen; danach `/pr-review-loop <PR>` je PR.“

## Agent-Statistik

**Jeder Lauf führt eine Agent-Statistik.** Dieses Format gilt auch für `pr-review-loop`, `fix-findings` und jede andere Session, die Subagenten startet. Wer es von außerhalb braucht: `~/.claude/skills/auto-feature/SKILL.md` lesen (Read), nicht per Skill-Werkzeug laden. Ablage nach Repo-Konvention, sonst `docs/superpowers/runs/<YYYY-MM-DD>-<lauf>-agent-stats.md`. Außerhalb von `auto-feature` liegt sie unter `~/.claude/agent-stats/<repo>/`. Prüfläufe außerhalb der Skills (z. B. eine Test-Entrümpelung mit Reviewern) bekommen ebenso ihr Urteil per `bewerte`.

- **Kopf:** Repo, Lauf, Session-ID der Hauptsession. Die Zeile „Skills:“ schreibt das Skript selbst.
- **Eintragen einmal je TF**, nicht nach jeder Task-Notification: nach dem PR des TF (endet ein TF ohne PR, an der TF-Grenze), spätestens vor `summarize`, ein einziger Bash-Aufruf mit `import … --tf TF<n>` und `bewerte` (unten). `--tf` ist Pflicht, sobald die Session mehr als eine Statistik-Datei führt oder fremde Agenten enthält (z. B. `feature-file` davor, mehrere PRs im Reviewer-Thread). **Ausnahme:** `security-audit` und `feature-file` tragen per `add` ein.
- **Agent-Beschreibung = `<TF> <Rolle>`:** Die `description` jedes Agent-Aufrufs beginnt mit dem TF und nennt dann die Rolle in der Schreibweise unten, z. B. `TF2 Spec-Review R1`, `TF2 Impl T3` (`NS-ROLLE` prüft Präfix, Rolle aus `ROLLEN` und passendes `model`). Eine Fix-Runde per `SendMessage` bekommt keine eigene Zeile: Sie bleibt in der Zeile ihres Implementierers. Ein frischer Fix-Implementierer heißt `TF2 Fix T3`.
- **Werkzeug:** `~/.claude/skills/auto-feature/scripts/agent-stats.py`, in jedem Aufruf mit vollem Pfad. Aufrufe auf dieselbe Datei nicht parallel absetzen (ein Bash-Aufruf je Datei). Bricht das Skript mit „von einem anderen Prozess geändert“ ab, hat es nichts geschrieben: wiederholen.
  - `python3 ~/.claude/skills/auto-feature/scripts/agent-stats.py import <datei> self [--tf TF<n>] [--kopf "Repo: …"]`: trägt die noch nicht eingetragenen Subagenten der Session ein, je Agent eine Zeile; mit `--tf TF2` (mehrfach möglich, `12` und `PR12` gelten gleich) nur die eines TF. Agenten, deren Beschreibung kein Präfix `TF2 `, `TF2: ` oder `tf2 ` hat, überspringt es und meldet sie auf stderr. Noch laufende Agenten (Transkript in den letzten 30 min geändert) kommen erst beim nächsten Aufruf; wächst ein Transkript durch eine Fix-Runde per `SendMessage`, aktualisiert der nächste Aufruf die Zeile. Legt die Datei bei Bedarf an und stempelt den Skill-Stand.
  - `python3 ~/.claude/skills/auto-feature/scripts/agent-stats.py bewerte <datei> <<'EOF'` mit einer JSON-Zeile je bewerteter Zeile, z. B. `{"tf": "TF2", "rolle": "Spec-Review R1", "bwk": "1/4/6", "angenommen": "9", "betrieb": "2: Leck im Bericht; Absturz bei leerem Repo"}` oder mit `"nr": 12` statt TF und Rolle (die `nr` steht in der Ausgabe von `import`; gibt es TF und Rolle mehrfach, bewertet ein zweiter Aufruf mit `nr`). Felder: `bwk`, `angenommen`, `betrieb`, `status`, `gekoppelt` (JSON-Ganzzahl ≥ 0 oder „–“, z. B. `{"nr": 12, "gekoppelt": 0}`; welche Rolle welchen Wert bekommt, steht unter „Zählung `gekoppelt`“), `frueher` (JSON-Ganzzahl ≥ 0 oder „–“, Werte siehe „Zählung `frueher`“; in einer Zeile mit `frueher` aus Ziffern muss `angenommen` eine Ganzzahl ≥ `frueher` sein). `tf` gilt in jeder Schreibweise (`PR12` wie `12`). Jede Angabe muss auf genau eine Zeile passen, und `nr` darf `tf`/`rolle` nicht widersprechen; sonst schreibt das Skript nichts.
  - `python3 ~/.claude/skills/auto-feature/scripts/agent-stats.py add <datei> --rolle "<Rolle>" --typ <agent-typ> --tokens <subagent_tokens> --dauer <duration_ms> --tool-uses <n> [--tf …] [--bwk 0/1/3] [--angenommen …] [--betrieb "n: …"] [--fix-runden …] [--status …]`, bei einer `SendMessage`-Fortsetzung zusätzlich `--fortsetzung-von <#>` mit der Nummer der Erstzeile des Agenten. Eine neue Datei legt es an und stempelt den Skill-Stand, Kopfzeilen per `--kopf "Repo: …"`. Nur für Läufe ohne Subagent-Transkript in dieser Session, etwa Evals per `claude -p`. Quelle der Werte sind die `<usage>`-Angaben der Task-Notification; fehlt eine Angabe, steht dort „n/a“, nicht geschätzt.
  - `python3 ~/.claude/skills/auto-feature/scripts/agent-stats.py summarize <datei> --write`: am Ende des Laufs. Seine Warnungen auf stderr werden vor dem Abschlussbericht behoben, nicht hingenommen: Prüfläufe (Reviews, Härtung, Builder-Check, Druckprobe, Abnahme) ohne `bewerte`, ein fehlendes `frueher` (Zeilen `Review R1 …` in Dateien mit `Herkunft: auto-feature`, nachzutragen per `bewerte`), ein `frueher`, zu dem `angenommen` keine Ganzzahl ≥ `frueher` ist, und ein fehlender Abschnitt „## Threads“. Ein älterer, unmarkierter Abschnitt „Auswertung je Rolle“ wird von Hand entfernt.
  - `python3 ~/.claude/skills/auto-feature/scripts/agent-stats.py threads self <weitere local_…-IDs> --subagents --md`: am Ende des Laufs in den Abschnitt „Threads“, **bevor** Threads archiviert oder gelöscht werden. Fehlt eine ID, steht sie als Zeile „fehlt“ in der Tabelle, und das Skript endet mit Exit 1.
  - `python3 ~/.claude/skills/auto-feature/scripts/agent-stats.py summarize-all [--repos <ordner>] [--seit YYYY-MM-DD] [--nach-version]`: Auswertung über alle Dateien unter `~/.claude/agent-stats/` und, mit `--repos` (mehrfach) oder `AGENT_STATS_REPOS` (mit `:` getrennt), über alle `*-agent-stats.md` der Repos darunter. Am Ende stehen der Abschnitt „Messphasen“ und der Block „Selbstbewertung“ (beide für den Abschlussbericht). Vergleiche über einen Regelwechsel hinweg nur mit `--nach-version` (eine Tabelle je Skill-Stand).
  - `python3 ~/.claude/skills/auto-feature/scripts/agent-stats.py stamp <datei>`: schreibt den Skill-Stand in eine Datei, die weder über `add` noch über `import` entstanden ist (z. B. nur Kopf und Threads-Tabelle). Mit `--stand "…" --hinweis "…"` für Nachträge, `--ersetzen` überschreibt vorhandene Stand-Zeilen.
  - Tests nach Änderungen am Skript: `python3 ~/.claude/skills/auto-feature/scripts/test_agent_stats.py`.
- **Rollen-Namen** einheitlich in dieser Schreibweise. Die gültigen Rollen stehen in `ROLLEN` in `agent-stats.py` (einzige Quelle, `NS-ROLLE` prüft das erste Wort); `Recherche` (z. B. `TF2 Recherche CLI`) ist die Rolle für Nachschlagearbeit, die keiner Skillrolle entspricht. Die Schreibweise: `Spec-Review R<r>`, `Plan-Review R<r>`, `Impl T<n>`, `Task-Review T<n>`, `Re-Review T<n> R<k>` (`k` = Korrekturdurchlauf, bis zu 2 je Task), `Fix T<n>`, `Fix Härtung` (frischer Fixer nach der Härtung, Gruppe `Fix`), `Härtung`, `Abnahme`, `Abnahme R<k>` (erneute Abnahme, `k` = 2), `Fix Abnahme` (frischer Fixer nach der Abnahme, Gruppe `Fix`), `Design-Pass`, `Builder-Check`, `Druckprobe` (Druckprobe eines Skilltexts, ein Lauf je Briefing mit dem neuen Regeltext), `Druckprobe-alt` (dasselbe Briefing mit dem alten Regeltext) und `Druckprobe W` (Wiederholung); in `pr-review-loop` `Review R1 <Korrektheit|Verträge|Korrektheit+Verträge|Tests|sachlich>` und `Delta-Review R<r>`. Nicht mehr vergeben (nur in älteren Dateien): `Spec-Review-H`, `Plan-Review-H`, `Impl-M`, `Impl-V`, `Task-Review-M`.
- **Kostenaussagen** nur mit dem Input-Äquivalent je Modell aus `threads`. `tokens` und `Δ tokens` taugen nur für grobe Vergleiche zwischen Rollen.
- **Spalten:** # | Zeitpunkt | TF | Rolle | Agent-Typ | Modell | Effort | tokens | Δ tokens | duration_ms | tool_uses | B/W/K | angenommen | betriebsrelevant | Fix-Runden | Status | gekoppelt | frueher
- **Spalten `gekoppelt` und `frueher`:** gesetzt per `bewerte`; „–“ heißt nicht erhoben, nicht 0. `gekoppelt` ist die Anzahl gekoppelter Tests dieses Agentenlaufs (Definition in „Wo der Test sitzt“), `frueher` die Zahl der ausgelieferten Befunde eines Reviewers, die die Hauptsession früher selbst abgelehnt hatte (Abgleich in `pr-review-loop`, Schritt 3). Endet `add`, `import` oder `bewerte` wegen eines Fremdkopfs (Tabellenkopf mit eigener Spalte) mit Exit ≠ 0, folgst du dem Ausweg der Meldung: den Kopf auf die Standardspalten bringen oder die eigene Spalte in eine eigene Tabelle verschieben.
- **Zählung `frueher`:** Die Zählregel (was „ausgeliefert“ heißt, einmal je Befund, erneut verschickte Befunde zählen nicht) steht im Bullet „`frueher` in `bewerte`“ in `pr-review-loop`. Mit Wert (auch 0): die Zeilen `Review R1 <Fokus>` in Dateien mit `Herkunft: auto-feature`, dann ist `angenommen` eine Ganzzahl. „–“: `Delta-Review R<r>`, `Repro` und alle Zeilen in Dateien mit `Herkunft: sonst`; in den Statistik-Dateien der `auto-feature`-Läufe steht überall „–“.
- **Zählung `gekoppelt`:** Der Wert ist die Zahl der Tests in angenommenen Befunden „Test gekoppelt“, eingetragen per `bewerte` wie `angenommen` neben B/W/K (in `pr-review-loop` zählt je Reviewer die verschickte Liste, jeder Test höchstens einmal, auch wenn mehrere Reviewer ihn melden). Ein unverändert wiederholter Befund („nicht behoben“, etwa im Re-Review oder in der Härtung) zählt in der Folgeprüfung nicht erneut; die Summe je TF zählt jeden Test einmal. Jeder Prüflauf, dessen Briefing Tests prüft, endet mit `gekoppelt: n` (gemeldete Tests, auch 0). Ausnahme Druckprobe: Ihr Rahmen verlangt die Zeile nicht; `Druckprobe` und `Druckprobe-alt` bekommen die Zahl der **gemeldeten** Tests.
  - **Mit Wert:** `Plan-Review`, `Plan-Review-H`, `Task-Review`, `Re-Review`, `Härtung`, `Druckprobe` (`Druckprobe W` zählt wie `Druckprobe`; eine Wiederholung von `Druckprobe-alt` gibt es nicht), `Druckprobe-alt`; in `pr-review-loop` wörtlich wie dort: `Review R1 Tests`, `Review R1 Korrektheit` nur ohne Tests-Fokus (sonst „–“; mit Tests-Fokus zählt auch ein nur von Korrektheit gemeldeter, verschickter gekoppelter Test in `Review R1 Tests`), `Korrektheit+Verträge` und `Korrektheit+Verträge-AF`, wenn sie tests-zuständig sind, und `Delta-Review`. Eine Druckprobe, deren Regeltext keine Testregeln enthält (kein Abschnitt „Was einen Test bekommt“, etwa die Einbahnstraßen-Probe), bekommt in beiden Rollen „–“.
  - **„–“:** `Spec-Review`, `Spec-Review-H`, `Builder-Check`, `Abnahme`, `Review R1 Verträge`, `Review R1 sachlich`, `Repro` (Rolle aus `pr-review-loop`). Nicht-Prüfrollen (`Impl`, `Fix`, `Design-Pass`) behalten „–“ wie in den übrigen Urteilsspalten.
- **betriebsrelevant:** Anzahl der angenommenen Befunde, die im Betrieb sichtbar geworden wären (Fehler oder Absturz, Datenverlust, Hänger, falsche Anzeige, Sicherheits- oder Scope-Lücke), Format `n: Stichwort; Stichwort`. Reine Stil-, Test-, Doku- und Benennungsbefunde zählen nicht. Gilt für Reviews, Härtungsläufe (gefundene Lücken je Härtungs-Subagent) und `Abnahme` (ein betriebsrelevanter Fund außerhalb der Punkte), sonst „–“.

## Nicht tun

| Nicht | Stattdessen |
|---|---|
| „Runde 2 hat noch Wichtiges, eine dritte schadet nicht“ | Keine dritte Runde. Offenes kommt in „Offene Review-Punkte“, dann weiter. |
| „Vier Zeilen schreibe ich schneller selbst“ | Die Hauptsession orchestriert und prüft. Implementiert wird nur von Sonnet. |
| „Task-Reviews mit Logik brauchen `sonnet-xhigh`“ | `sonnet-high`. `xhigh` nur bei Sperren und Migrationen. |
| „Zur Sicherheit nach jedem Task die ganze Suite“ | Je Task Typecheck und die abhängigen Tests. Die ganze Suite läuft einmal je TF in der Verifikation. |
| „Ich trage jeden Agenten gleich nach seiner Notification ein“ | Einmal je TF `import` und `bewerte`. |
| „Der Bericht des Implementierers darf ruhig ausführlich sein“ | Höchstens etwa 300 Wörter, Details stehen im Commit. |
| „Die Tabelle tippe ich schneller von Hand“ | Tabellenzeilen nur über das Skript (`import`, `bewerte`, `add`), nie von Hand. |
| „Tests grün, also PR“ | Erst kommt die Härtung. |
| „Die Tests decken den neuen Zweig ab, steht ja im Namen“ | Per Mutation belegen, dass ein Test rot wird. |
| „Mutation blieb grün, also fehlt ein Test“ | Erst den Schaden im Betrieb benennen. Fällt er beim Lesen auf oder gibt es keinen, ist es kein Befund. |
| „Im Zweifel lieber ein Test mehr, schadet ja nicht“ | Im Zweifel `[Code]` bzw. `Tests: keine`; ein Test ohne benannten Laufzeitfehler ist ein Befund. |
| „Mit Mock ist der Test schneller und isolierter“ | Mocks nur an Systemgrenzen und zur Fehlerinjektion („Wo der Test sitzt“). |
| „Ein Unit-Test der Hilfsfunktion zusätzlich schadet nicht“ | Fängt ein Test auf höherer Ebene denselben Fehler, ist der zusätzliche Test „Test überflüssig“. An die Funktion gehört nur ein Grenzfall, den keine höhere Ebene gezielt erreicht. |
| „Die Spec nennt den Wert, also pinne ich ihn im Test“ | Wörtliche Werte nur bei einer Zusage nach außen. Was in Spec und Code gleich steht, prüft der Review am Diff. |
| „Der Task ist klein, Review lesend reicht“ | Hat er Logik, wird mutiert. Lesend nur reine Refactor-/UI-Tasks. |
| „Spart Tokens: Spec- oder Plan-Review mit Sonnet“ | Opus bleibt, auf `opus-high`. |
| „Der Task hat nur eine kleine Sperre, `sonnet-high` reicht“ | Sperren, Migrationen oder Zustandsautomaten bedeuten `sonnet-xhigh` für die Implementierung. DB-Abfragen, Jobs und Raw SQL laufen auf `sonnet-high`. Der Task-Review läuft auf `sonnet-high`, außer bei Sperren oder Migrationen. Bringt erst ein Fix Sperren, Migrationen oder Zustandsautomaten in einen `sonnet-high`-Task, schreibt ihn ein frischer `sonnet-xhigh`-Implementierer, und es folgt ein volles Task-Review. |
| „Ich frag kurz, ob TF1 erst gemergt werden soll“ | Kein Stopp vor den PRs, auch wenn der User online ist. Stapeln ist der Default. |
| „Zum Schluss noch ein Review-Loop über alle PRs“ | Phase G entfällt. Den Review stößt der User an. |
| „Brainstorming fragt mich etwas, ich warte“ | Das Feature-File ist die Antwort. Annahme dokumentieren, weiter. |
| „Der User ist doch online, ich frag kurz“ | Kein Stopp vor den PRs. Default wählen, im Bericht als offene Frage führen. |
| „PRs stehen, ich starte gleich `/pr-review-loop`“ | Erst prüft der User den Lauf (HITL) und stößt dann den Review an. |
