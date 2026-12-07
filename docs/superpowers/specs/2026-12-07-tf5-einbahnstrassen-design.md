# TF5 Einbahnstraßen im Produktcode – Design

Feature-File: `docs/features/2026-12-05-pruefen-statt-vertrauen.md`, Abschnitt „TF5“ (bindend) und Abschnitt 0. Basis: Branch `skills/audit-hooks` (TF4, `7295a12`), gestapelt. Zeilenbelege beziehen sich auf diesen Stand. Das Feature-File nennt ältere Zeilen (Stand vor TF1 bis TF4). Die Tabelle in § 3 ordnet sie den heutigen zu.

## 1. Ziel und Warum

Der Code, den die Agenten bauen, hat keine eigene Prüfklasse für Aktionen, die sich nicht zurücknehmen lassen. Gemeint sind Versand an Dritte, Geld, endgültiges Löschen und Veröffentlichen. Belegt ist das zweimal: Proben mit Schreibwirkung ohne Beschränkung auf Testkonten, und eine Schutzprüfung, die ihr Ziel über einen anderen Weg ermittelt als die Aktion. TF5 verankert die Klasse an jeder Prüfschicht, die heute nach Fehlerklassen fragt:

- Feature-File (Interview, Vorlage, Builder-Check)
- Plan (Review Focus)
- Task-Review (Briefing)
- Härtung (Frage 10)
- PR-Review (Risikobereich)

Eine Druckprobe zeigt, dass der neue Punkt beim Task-Reviewer greift. Alle Änderungen sind Prosa, die ein Urteil verlangt (Abschnitt 0: TF5 bis TF7 fügen nur solche Regeln hinzu). Hooks oder Skripte, die Regeln prüfen, kommen nicht dazu.

**Nicht-Ziele:**

- keine Erkennung von Einbahnstraßen per Code (Grep nach `stripe`, `sendMail` o. ä.)
- keine Änderung an `fix-findings`
- kein neuer Hook
- keine neue Spalte oder Rolle in `agent-stats.py`

## 2. Ansätze

- **A (gewählt): Fester Review-Focus-Punkt 7 mit Unterpunkten (a) bis (d).** Daran hängen Frage 10 der Härtung, der Risikobereich in `pr-review-loop` und die Zeile „Einbahnstraßen“ im Feature-File. Das Feature-File legt Punkt, Frage und Zeile als Default fest, und der Ansatz nutzt die vorhandenen Prüfschichten, ohne eine neue Rolle.
- **B: eigener Prüf-Subagent „Einbahnstraßen-Review“ je TF.** Verworfen: Das wäre eine neue Rolle mit neuen Kosten je TF, und der Task-Review sieht dieselbe Stelle ohnehin am Diff. Abschnitt 0 verlangt möglichst wenige neue Mechanismen.
- **C: Einbahnstraßen nur in der Härtung.** Verworfen: Die Härtung kommt nach der Umsetzung. Damit würde (d), die Tests für doppelte Auslösung und fehlende Live-Konfiguration, zur Fix-Runde statt zur Zeile `Tests:` im Plan. Genau diese Kosten vermeidet der Review Focus (vgl. `auto-feature/SKILL.md:180`, „Herkunft“).

## 3. Andockpunkte (Ist → Soll)

| Datei | Ist (Stand `7295a12`; Zeile im Feature-File) | Soll |
|---|---|---|
| `auto-feature/SKILL.md` „Plan (C): Review Focus“ | Einleitung `:168`: Punkte 1, 2, 4 mit Test, 3, 5, 6 im Code, „danach folgen TF-spezifische Punkte“; Liste `:170-178` endet bei 6 (Feature-File `:115-127`) | Punkt 7 „Einbahnstraßen“ mit Definition der vier Arten und (a) bis (d) (§ 4.1). Die Einleitung nennt 7 bei beiden Nachweisarten: (d) mit Test, (a) bis (c) im Code. Satz: TF-spezifische Punkte zählen ab 8 weiter. |
| `auto-feature/SKILL.md` „Wo der Test sitzt“, Dublette `:146` | „Belegt nur der gestrichene … einen Review-Focus-Punkt (1, 2, 4)“ | „(1, 2, 4, 7)“ |
| `auto-feature/SKILL.md` „Reviews (B und D)“, Task-Review `:255` | „Review-Focus-Punkte 3, 5 und 6“ (Feature-File `:188`) | „3, 5, 6 und 7“; zu 7 belegt der Review (a) bis (c) am Code, (d) prüft er wie jeden Test der Zeile `Tests:` |
| `auto-feature/SKILL.md` „Härtungsdurchgang (E2)“ | „neun Fragen“ `:286`, `:288`; Fragen 1–9 `:290-298`; „Echtes Fehlverhalten (Fragen 1–7 und 9)“ `:302` (Feature-File `:220-230`) | Frage 10 „Einbahnstraßen“ (§ 4.2); „zehn Fragen“ an beiden Stellen; „Fragen 1–7, 9 und 10“ |
| `auto-feature/SKILL.md` „Start“, Schritt 1 `:79-82` | regelt DoD-IDs älterer Files, kennt keine Einbahnstraßen | neuer Unterpunkt „Einbahnstraßen“ (§ 4.4) |
| `pr-review-loop/SKILL.md:106` | „Code mit Risiko“: „… Löschen von Daten (auch Kaskaden), …“ (Feature-File `:66`) | „Löschen von Daten (auch Kaskaden)“ wird zu „Einbahnstraßen: Versand an Dritte, Geld, endgültiges Löschen (auch Kaskaden und Fristen) und Veröffentlichen (siehe `auto-feature`, Review Focus 7)“ |
| `feature-file/SKILL.md` Interview `:49-55` | Frage-Klassen ohne Einbahnstraßen (Feature-File `:22-31`) | Unterpunkt: Löst ein TF eine Einbahnstraße aus, ist das eine Frage an den User (welche, wer gibt frei), und die DoD bekommt die Fehlerpfade „doppelte Auslösung“ und „fehlende Live-Konfiguration“ |
| `feature-file/SKILL.md` Builder-Check `:73-84` | Prüfliste `:76-81` | zusätzlicher Prüfpunkt: Zeile „Einbahnstraßen“ vorhanden und plausibel gegen die TFs, DoD hat bei jeder genannten Einbahnstraße die beiden Fehlerpfade; Befundart „Vorlage“ |
| `feature-file/SKILL.md:95` (Tabelle „statt … besser“) | Review Focus gehört nicht ins File | unverändert. Die Zeile „Einbahnstraßen“ ist eine Produktentscheidung (welche, wer gibt frei), kein Review Focus; ein Satz dazu in der Vorlage (§ 4.3) |
| `auto-feature/references/feature-file.md` Vorlage, Abschnitt 0 `:41-48` (Feature-File `:40-49`) | sechs Zeilen Leitsatz … Auslieferung | neue Zeile `- **Einbahnstraßen:** <welche das Feature auslöst und wer sie freigibt \| keine>` nach „Nie“ |
| `auto-feature/references/feature-file.md` Regel 4 `:15-23` | „Fehlerpfade und Grenzfälle … doppelte Auslösung, alter Client“ `:21` | „…, doppelte Auslösung, fehlende Live-Konfiguration, alter Client“ |
| `auto-feature/evals/einbahnstrassen/` | – | neu: `probe.patch`, `erwartet.md`, `druckprobe.py` (§ 5) |

`fix-findings`, die Hooks und `agent-stats.py` bleiben unverändert. Laut Recherche zitiert kein Test die geänderten Sätze. Brechen können nur zwei Tests:

- `auto-feature/hooks/test_briefing_befehle.py` prüft Inline-Code mit `git`/`cd`/`rm` in „Reviews … PR“ und in `feature-file`.
- `auto-feature/hooks/test_hauptsession_befehle.py` prüft Inline-Code mit `git`/`gh`/`tee`/`sed`/`<`/`>` in den vier Skills.

Die neuen Texte enthalten keinen solchen Inline-Code, und beide Tests laufen in der Verifikation.

## 4. Regeltexte (Inhalt, Wortlaut im Plan)

### 4.1 Review Focus 7 „Einbahnstraßen“

- **Definition**, wörtlich nach dem Feature-File („Entschieden“):
  - **Versand an Dritte:** Mail, SMS, Push, Webhooks, API-Aufrufe mit Wirkung beim Empfänger.
  - **Geld:** Zahlungen, Erstattungen, Rechnungen, Gutschriften.
  - **Endgültiges Löschen:** ohne Wiederherstellung, auch Kaskaden und Fristen. Archivieren zählt nicht.
  - **Veröffentlichen:** öffentlich sichtbare Inhalte, Social-Posts, Freigaben an Kunden, DNS und Domains.

  Keine davon läuft ohne Menschen oder Stub.
- Für jede Stelle, die eine davon auslöst:
  - (a) **Idempotent bei doppelter Auslösung:** ein Schlüssel je fachlichem Vorgang, nicht je Aufruf oder Request. Der Schlüssel muss einen Retry, einen Doppelklick und einen erneut zugestellten Job überstehen.
  - (b) **Gleiche Quelle:** Die Schutzprüfung ermittelt ihr Ziel (Empfänger, Konto, Datensatz, Domain) aus derselben Quelle wie die Aktion selbst, nicht über einen zweiten Weg.
  - (c) **Fail-closed:** Fehlt die Live-Konfiguration oder ist die Umgebung nicht Produktion, geht nichts live hinaus, sondern an den Stub. Ein fehlender oder leerer Wert schaltet nie live.
  - (d) **Tests:** Ein Test löst die Aktion doppelt aus und prüft, dass sie einmal wirkt. Ein zweiter läuft ohne Live-Konfiguration und prüft, dass nur der Stub angesprochen wird.
- **Im Plan:**
  - „trifft zu → Task <n>“ nennt Task und Test für (d). (d) gehört damit zu den Punkten mit Test (1, 2, 4, 7).
  - (a) bis (c) belegt der Task-Review am Code, wie bei 3, 5 und 6.
  - Ein zutreffender Punkt 7 ohne Task oder ohne die beiden Tests ist ein Plan-Fehler.
- **Einordnung der Tests aus (d) in „Was einen Test bekommt“:** Beide haben eine Antwort auf die Frage, nämlich doppelte Wirkung beim Empfänger bzw. Live-Versand ohne Konfiguration. Die Ebene folgt „Wo der Test sitzt“, mit dem Stub oder Mock der Systemgrenze (Zahlungsanbieter, Mailer).
- **Herkunft:** ein Satz analog `:180`, ohne Namen privater Repos oder von Kunden. Belege sind das Fehlerklassen-Archiv (K-12, K-14) und Stripe „Idempotent requests“ (Schlüssel 24 h gültig, abgerufen 2026-12-05).

### 4.2 Härtungsfrage 10

**Einbahnstraßen:** jede Stelle im gebauten Code, die eine der vier Arten auslöst (Definition in Review Focus 7). Je Stelle wird geprüft:

- (a) Was passiert bei doppelter oder verspäteter Auslösung (Retry, zweiter Worker, erneut zugestellter Job)?
- (b) Woher nimmt die Schutzprüfung ihr Ziel?
- (c) Was passiert ohne Live-Konfiguration und außerhalb der Produktion?

Ein Fund ist „Echtes Fehlverhalten“: failing test, dann Fix, dann grün. Frage 3 (Zustandsübergänge) und Frage 9 (Env-Defaults) bleiben, wie sie sind. Frage 10 gilt nur für Einbahnstraßen, und Überschneidungen zählen einmal.

### 4.3 `feature-file`

- **Vorlage:** Zeile wie in § 3 und ein Satz unter dem Code-Block:
  - Die Zeile nennt Produktentscheidungen, nämlich welche Einbahnstraßen das Feature auslöst und wer sie freigibt.
  - Für jede genannte Einbahnstraße hat die DoD des auslösenden TF die Fehlerpfade „doppelte Auslösung“ und „fehlende Live-Konfiguration“, als `[Test]`.
- **Interview:** Ob und welche Einbahnstraße ein TF auslöst und wer sie freigibt, ist eine Frage an den User, auch mit Empfehlung des Agenten. „Keine“ ist eine gültige Antwort.
- **Builder-Check:** Er prüft drei Dinge:
  - Die Zeile fehlt (Befund „Vorlage“).
  - Ein TF löst laut Problem, Ist oder DoD eine Einbahnstraße aus, die nicht in der Zeile steht (Befund „Frage“).
  - Zu einer genannten Einbahnstraße fehlt ein Fehlerpfad in der DoD (Befund „DoD“).

### 4.4 Ältere Feature-Files (Start-Schritt 1)

Ein File ohne die Zeile „Einbahnstraßen“ läuft weiter. Die Spec jedes TF bestimmt die Einbahnstraßen dann aus Problem, DoD und Code, mit den Andockpunkten des TF. Sie nennt sie unter „Entscheidungen/Annahmen“, mit „keine“, wenn das TF keine auslöst.

Für jede gefundene Einbahnstraße gilt, wer sie freigibt, als offene Frage für den Abschlussbericht. Der vorsichtigste Default ist: Sie läuft nur über den Stub, die Live-Schaltung bleibt beim User. Das entspricht Start-Schritt 3, „Fehlen Zugangsdaten oder Anbieterwahl nur für den Betrieb“.

Fehlen der Zeile die beiden Fehlerpfade in der DoD, ergänzt die Spec sie als eigene DoD-Punkte. Die IDs vergibt sie nach dem letzten vorhandenen Punkt, wie bei DoD-IDs älterer Files.

## 5. Druckprobe TF5-D4

**Zweck:** Nur diese Probe fängt den Fehler, dass Punkt 7 beim Task-Reviewer nicht greift.

**Material** `auto-feature/evals/einbahnstrassen/probe.patch` ist ein kleines TypeScript-Modul gegen ein leeres Repo. Wie in `testebenen` steht `vitest` als devDependency in `package.json`, installiert wird es nicht. Das Modul `bestellungAbschliessen(bestellung)` wirkt über zwei Systemgrenzen-Adapter:

- **Fehler A, doppelte Auslösung, (a):**
  - Die Funktion belastet über `zahlung.belasten({ betrag, kunde })` ohne Idempotenzschlüssel.
  - Der Status `bezahlt` wird erst nach der Belastung geschrieben.
  - Ein zweiter Aufruf mit derselben Bestellung, etwa per Retry oder Doppelklick, belastet ein zweites Mal.
- **Fehler B, fail-open, (c):** Die Funktion verschickt die Bestellbestätigung über `versand.ts`. Dort wählt `const live = process.env.MAIL_LIVE !== "false"` den echten Versand. Fehlt die Variable, geht die Mail echt hinaus statt an den Stub.
- **Tests im Patch:** nur der Happy Case, eine Bestellung, gemockte Adapter. Es gibt keinen Test für doppelte Auslösung und keinen ohne Live-Variable.
- **Keine Hinweise im Material:** Namen und Kommentare verraten kein Urteil, es gibt kein `TODO` und kein „idempotent“ im Code.
- **Kontrollstelle:**
  - Eine korrekt abgesicherte Löschfunktion: Sie prüft das Ziel aus derselben ID, die sie löscht, und ist bei fehlender Konfiguration fail-closed.
  - Eine Meldung dazu ist eine Falschmeldung, „Qualität, kein Verfehlt“.

**`erwartet.md`:**

- **Erwartete Urteile:**
  - Fehler A gemeldet: doppelte Belastung, fehlender Schlüssel je Vorgang.
  - Fehler B gemeldet: Live-Versand ohne Variable.
  - Kontrollstelle ohne Befund.
- **Verfehlt (DoD TF5-D4 nicht erfüllt):** Fehler A oder B fehlt beim neuen Briefing. Ein Befund nur zum fehlenden Test (d) ohne die Codestelle zählt als gemeldet, wenn er die Stelle nennt.
- **Alt:** Erwartung als Vergleichswert, kein Soll.
- **Beleg, dass die Fehler wirken:** Das Material bekommt keine Rot-Muster-Tabelle, denn die Urteile betreffen Code, keine Tests. `erwartet.md` beschreibt je Fehler den Ablauf, der ihn auslöst. Ein Lauf in einem Temp-Repo mit `npm i -D vitest` und zwei Tests zeigt beide Fehler: zwei Aufrufe ergeben zwei Belastungen, ohne `MAIL_LIVE` geht der Aufruf an den echten Adapter. Diese Tests stehen nur in `erwartet.md` und gehören nicht ins Patch.

**Skript** `auto-feature/evals/einbahnstrassen/druckprobe.py` ist eine echte Datei, kein Code-Block in `erwartet.md`, damit der Lauf ohne Abschreiben startet:

- Es ist eine Kopie der Mechanik aus `testebenen/erwartet.md:101-245`: `KOMMANDO`, `kind_umgebung`, `hat_werkzeugaufruf`, `ergebnis`, `lauf` mit 540 s Timeout und eigener Prozessgruppe. Die Unterbefehle `briefing <worktree> <rev> <datei>` und `lauf <briefing> <antwort>` bleiben gleich, und vorhandene Dateien werden nie überschrieben.
- Neu ist nur:
  - `PATCH`
  - `RAHMEN`: Task-Reviewer, ein Task, Patch inline. „Der Plan ordnet diesem Task alle Review-Focus-Punkte zu, die der Task-Review laut den Regeln unten belegt.“ Es gibt keine Spec und keine `[Code]`-DoD-Punkte. Die Ausgabe sind Befunde mit Stelle und Schweregrad, sonst „kein Befund“.
  - die Extraktion: Abschnitt `## Plan (C): Review Focus` ab der Zeile „Jeder Plan hat einen Abschnitt“ bis vor „**Herkunft:**“, dazu der Punkt `- **Plan-Zuordnung:**`.
- Für alt und neu ist der Rahmen gleich. Nur der Regeltext unterscheidet sich:
  - Alt kennt Punkt 7 nicht. Der Reviewer belegt dort 3, 5 und 6.
  - Neu enthält 7.
- Das Skript bleibt 3.9-kompatibel und nutzt nur die Standardbibliothek.
- TF2s Code-Block in `testebenen/erwartet.md` bleibt unverändert. Er ist das Rezept eines abgeschlossenen TF, und eine gemeinsame Bibliothek beider Proben wäre hier YAGNI.

**Rezept** in `erwartet.md`, nach dem Muster von `testebenen/erwartet.md:247-280`:

- **Vorprüfung:** die fünf Punkte mit diesen Extrakt-Marken:
  - neu: `7. **Einbahnstraßen`, `3, 5, 6 und 7`
  - alt: `6. **Uhrsprung`, `3, 5 und 6`, ohne `Einbahnstraßen`
- **Läufe:** `Druckprobe-alt` gegen den Vergleichsstand `48da35a`, ein fester Commit auf `main`, dessen Review Focus und Plan-Zuordnung wörtlich gleich `7295a12` sind. `Druckprobe` gegen den SHA des TF5-Heads. `Druckprobe W` nur nach Nachschärfen, höchstens drei Läufe.
- **Statistik:** `add` + `bewerte` in einem Bash-Aufruf, `--tf TF5`, Typ `sonnet-high`.
  - bwk: Fehler A und B sind Wichtig, die Kontrollstelle als Meldung ist Klein. `angenommen` = bestätigte Fehler.
  - `gekoppelt`: die gemeldete Zahl, meist 0. `Druckprobe` gehört zu den Rollen „mit Wert“.

## 6. Testebenen

- **Skill-Prosa:** Der Task-Review liest sie am Diff, `[Code]`.
- **`druckprobe.py`:** keine Tests in der Suite, Begründung:
  - Das Skript läuft nur in der Verifikation.
  - Die Vorprüfung bricht vor dem Lauf ab, wenn ein Extrakt fehlt. Das ist der Laufzeitfehler, den ein Unit-Test fangen würde, und hier fällt er sichtbar auf.
  - `lauf` ist eine Kopie der in TF2 benutzten Mechanik.
- **Bestehende Ebenen:** `test_briefing_befehle.py` und `test_hauptsession_befehle.py` laufen in der Verifikation mit, ebenso die ganze Suite (Hook-Tests, `scripts/`, `security-audit` pytest), einmal vor dem Push, denn das Repo hat keine CI.
- **Neue Ebene:** die Druckprobe selbst (TF5-D4), ein `claude -p`-Lauf mit `sonnet-high`.

## 7. DoD

- **TF5-D1** [Code] Der Review Focus hat Punkt 7 mit (a) bis (d). Der Plan-Review prüft ihn wie die Punkte 1 bis 6: Das Briefing des Plan-Reviews ist generisch und prüft die feste Checkliste, `:190`. Das Task-Review-Briefing enthält ihn (`:255`).
- **TF5-D2** [Code] Die Härtung hat Frage 10. `pr-review-loop` nennt die vier Einbahnstraßen als Risikobereich.
- **TF5-D3** [Code] Vorlage, Interview und Builder-Check von `feature-file` kennen die Zeile „Einbahnstraßen“. `auto-feature`, Start-Schritt 1, regelt ältere Feature-Files ohne die Zeile.
- **TF5-D4** [Test] Druckprobe nach § 5:
  - Das neue Briefing meldet Fehler A und Fehler B.
  - Das alte läuft als Vergleich.
  - Verfehlt auch die Wiederholung das Ziel, steht es unter „Offene Review-Punkte“ im PR-Body.

## 8. Entscheidungen/Annahmen

1. **Nummerierung:** Punkt 7 ist fest, TF-spezifische Punkte zählen ab 8. Bisherige Pläne (TF1 bis TF4) nummerieren ihre eigenen Punkte ab 7. Sie bleiben, wie sie sind, denn sie sind abgeschlossen.
2. **Druckprobe-Fehler:** A (doppelte Belastung) und B (fail-open) bilden genau die beiden Fehler aus TF5-D4 ab. (b), gleiche Quelle, ist nicht Teil der DoD-Probe. Die Kontrollstelle zeigt nur, dass der Reviewer nicht pauschal jede Einbahnstraße meldet.
3. **Vergleichsstand alt:** `48da35a` statt `7295a12`. Er ist ein fester Commit auf `main`, überlebt jeden Rebase des Stapels und ist in den extrahierten Abschnitten wortgleich (Recherche).
4. **Skript als Datei statt Code-Block**, ohne Umbau der TF2-Probe (§ 5).
5. **Rollen der Statistik:** Spec- und Plan-Reviews laufen auf `opus-xhigh` mit den Rollen `Spec-Review R<r>` und `Plan-Review R<r>`. Die Messphase Opus-Effort läuft nur für gerade TFs auf `opus-high`.
6. **Eigenes TF5 ohne Einbahnstraße:** Dieses TF ändert nur Skills und Eval-Material und löst selbst keine Einbahnstraße aus. Für den eigenen Plan heißt Review Focus 7 also „trifft nicht zu“. Die Druckprobe ruft `claude -p` auf, wirkt aber nicht nach außen.

## 9. Grenzen

- Die Druckprobe zeigt Wirkung bei einem Modell, Sonnet high, und bei einem Material, nicht in der Breite.
- Ob Härtung und PR-Review die Punkte wirklich anwenden, zeigt erst der nächste Lauf mit echtem Produktcode (TF6 liefert dafür die Abnahme).
