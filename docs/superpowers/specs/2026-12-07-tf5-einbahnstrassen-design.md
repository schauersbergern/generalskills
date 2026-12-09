# TF5 Einbahnstraßen im Produktcode – Design

Feature-File: `docs/features/2026-12-05-pruefen-statt-vertrauen.md`, Abschnitt „TF5“ (bindend) und Abschnitt 0. Basis: Branch `skills/audit-hooks` (TF4, `7295a12`), gestapelt. Zeilenbelege beziehen sich auf diesen Stand. Das Feature-File nennt ältere Zeilen (Stand vor TF1 bis TF4). Die Tabelle in § 3 ordnet sie den heutigen zu.

## 1. Ziel und Warum

Der Code, den die Agenten bauen, hat keine eigene Prüfklasse für Aktionen, die sich nicht zurücknehmen lassen. Gemeint sind Versand an Dritte, Geld, endgültiges Löschen und Veröffentlichen. Belegt ist das zweimal: Proben mit Schreibwirkung ohne Beschränkung auf Testkonten, und eine Schutzprüfung, die ihr Ziel über einen anderen Weg ermittelt als die Aktion. TF5 verankert die Klasse an jeder Prüfschicht, die heute nach Fehlerklassen fragt:

- Feature-File (Interview, Vorlage, Builder-Check)
- Plan (Review Focus)
- Task-Review (Briefing)
- Härtung (Frage 10)
- PR-Review (nur die Einstufung als Risikobereich; das Reviewer-Briefing von `pr-review-loop` bleibt, wie es ist, (a) bis (c) prüfen dort Korrektheit und Verträge ohne eigenen Punkt)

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
| `auto-feature/SKILL.md` „Mutationsproben im Task-Review“, Briefing-Punkt Plan-Zuordnung `:255` | „Review-Focus-Punkte 3, 5 und 6“ (Feature-File `:188`) | „3, 5, 6 und 7“; zu 7 belegt der Review (a) bis (c) am Code, (d) prüft er wie jeden Test der Zeile `Tests:` |
| `auto-feature/SKILL.md` „Härtungsdurchgang (E2)“ | „neun Fragen“ `:286`, `:288`; Fragen 1–9 `:290-298`; „Echtes Fehlverhalten (Fragen 1–7 und 9)“ `:302` (Feature-File `:220-230`) | Frage 10 „Einbahnstraßen“ (§ 4.2); „zehn Fragen“ an beiden Stellen; „Fragen 1–7, 9 und 10“ |
| `auto-feature/SKILL.md` „Start“, Schritt 1 `:78-81` | regelt DoD-IDs älterer Files, kennt keine Einbahnstraßen | neuer Unterpunkt „Einbahnstraßen“ (§ 4.4), für Files mit und ohne die Zeile |
| `pr-review-loop/SKILL.md:106` | „Code mit Risiko“: „… Löschen von Daten (auch Kaskaden), …“ (Feature-File `:66`) | bleibt; dazu kommt „Einbahnstraßen: Versand an Dritte, Geld, endgültiges Löschen und Veröffentlichen (Definition: `auto-feature/SKILL.md`, Review Focus 7, lesen (Read), nicht per Skill-Werkzeug laden)“. Der bisherige Eintrag bleibt, weil er auch weiches Löschen und Kaskaden mit Frist abdeckt. |
| `feature-file/SKILL.md` Interview `:49-55` | Frage-Klassen ohne Einbahnstraßen (Feature-File `:22-31`) | Unterpunkt: Welche Einbahnstraßen ein TF auslösen darf und wer sie freigibt, ist eine Frage an den User; ob der heutige Code schon eine auslöst, klärt der Agent im Code (`:40`). Die DoD bekommt die Fehlerpfade „doppelte Auslösung“ und „fehlende Live-Konfiguration“ |
| `feature-file/SKILL.md` Builder-Check `:73-84` | Prüfliste `:76-81` | zusätzlicher Prüfpunkt mit den drei Befundarten aus § 4.3 |
| `auto-feature/SKILL.md` „Agent-Statistik“, Zählung `gekoppelt` `:396-397` | `Druckprobe`, `Druckprobe-alt` stets „Mit Wert“ | Zusatz: eine Druckprobe, deren Regeltext keine Testregeln enthält (etwa die Einbahnstraßen-Probe), bekommt „–“ |
| `auto-feature/SKILL.md` „Start“, Schritt 0 `:76` | Fortsetzung ohne Hinweis auf Nummern im Plan | ein Satz: Ein über den Merge von TF5 fortgesetzter Lauf mit einem Plan, der einen TF-eigenen Punkt 7 hat, liest die Nummern aus dem Plan (§ 9) |
| `README.md:64-68` | Dateiliste kennt nur `evals/testebenen/` | `evals/einbahnstrassen/` ergänzt |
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
  - (a) **Idempotent bei doppelter Auslösung:** ein Schlüssel je fachlichem Vorgang, nicht je Aufruf oder Request. Der Schlüssel muss einen Retry, einen Doppelklick und einen erneut zugestellten Job überstehen. Kann eine Auslösung später kommen, als der Empfänger den Schlüssel hält (bei Stripe 24 h), braucht der Vorgang zusätzlich einen eigenen dauerhaften Zustand, der die Wiederholung abweist.
  - (b) **Gleiche Quelle:** Die Schutzprüfung ermittelt ihr Ziel (Empfänger, Konto, Datensatz, Domain) aus derselben Quelle wie die Aktion selbst, nicht über einen zweiten Weg.
  - (c) **Fail-closed:** Fehlt die Live-Konfiguration oder ist die Umgebung nicht Produktion, geht nichts live hinaus, sondern an den Stub. Ein fehlender oder leerer Wert schaltet nie live.
  - (d) **Tests:** Ein Test löst die Aktion doppelt aus und prüft am Mock der Systemgrenze, dass sie einmal wirkt: ein Aufruf, oder bei Idempotenz über den Empfänger alle Aufrufe mit demselben Schlüssel. Ein zweiter läuft ohne Live-Konfiguration und prüft, dass nur der Stub angesprochen wird.
  - **Ohne fremden Empfänger** (etwa endgültiges Löschen in der eigenen DB nach Frist): Es gibt keinen Stub. Wächter ist dann eine Freigabe durch einen Menschen oder ein Schalter, der ohne gesetzten Wert nichts auslöst. (c) heißt dann „ohne Freigabe bzw. Schalter passiert nichts“, und der zweite Test aus (d) läuft gegen diesen Wächter.
- **Im Plan:**
  - „trifft zu → Task <n>“ nennt Task und Test für (d). (d) gehört damit zu den Punkten mit Test (1, 2, 4, 7).
  - (a) bis (c) belegt der Task-Review am Code, wie bei 3, 5 und 6.
  - Ein zutreffender Punkt 7 ohne Task oder ohne die beiden Tests ist ein Plan-Fehler.
- **Einordnung der Tests aus (d) in „Was einen Test bekommt“:** Beide haben eine Antwort auf die Frage, nämlich doppelte Wirkung beim Empfänger bzw. Live-Wirkung ohne Konfiguration. Die Ebene folgt „Wo der Test sitzt“, mit dem Stub oder Mock der Systemgrenze. Beispiele im Regeltext bleiben neutral (SMS-Gateway, Veröffentlichungs-API) und nehmen kein Muster aus dem Probe-Material auf.
- **Herkunft:** ein Satz, angehängt an den bestehenden Absatz „**Herkunft:**“ (`:180`), nicht in Punkt 7 selbst; so endet der Extrakt der Druckprobe für alt und neu an derselben Stelle. Ohne Namen privater Repos oder von Kunden. Belege sind das Fehlerklassen-Archiv (K-12, K-14) und Stripe „Idempotent requests“ (Schlüssel 24 h gültig, abgerufen 2026-12-05).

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
- **Interview:** Welche Einbahnstraßen ein TF auslösen darf und wer sie freigibt, ist eine Frage an den User, auch mit Empfehlung des Agenten. „Keine“ ist eine gültige Antwort. Was der heutige Code schon auslöst, klärt der Agent selbst (`feature-file/SKILL.md:40`).
- **Builder-Check:** Er prüft drei Dinge:
  - Die Zeile fehlt (Befund „Vorlage“).
  - Ein TF löst laut Problem, Ist oder DoD eine Einbahnstraße aus, die nicht in der Zeile steht (Befund „Frage“).
  - Zu einer genannten Einbahnstraße fehlt ein Fehlerpfad in der DoD (Befund „DoD“).

### 4.4 Start-Schritt 1: Zeile „Einbahnstraßen“

**File mit der Zeile:** Die Spec jedes TF übernimmt die dort genannten Einbahnstraßen und gleicht sie gegen Problem, DoD und Code ab. Eine Abweichung (eine im Code gefundene, die die Zeile nicht nennt) steht unter „Entscheidungen/Annahmen“ und läuft nach dem Default unten. Wer freigibt, steht als `[Ops]`-Punkt in der PR-Checkliste (Live-Schaltung durch den Freigebenden) und im Abschlussbericht unter „Nötige Ops-Schritte“.

**Ältere Files.** Ein File ohne die Zeile „Einbahnstraßen“ läuft weiter. Die Spec jedes TF bestimmt die Einbahnstraßen dann aus Problem, DoD und Code, mit den Andockpunkten des TF. Sie nennt sie unter „Entscheidungen/Annahmen“, mit „keine“, wenn das TF keine auslöst.

Für jede gefundene Einbahnstraße gilt, wer sie freigibt, als offene Frage für den Abschlussbericht. Der vorsichtigste Default ist: Sie läuft nur über den Stub, die Live-Schaltung bleibt beim User. Das entspricht Start-Schritt 3, „Fehlen Zugangsdaten oder Anbieterwahl nur für den Betrieb“.

Fehlen in der DoD eines TF, das eine Einbahnstraße auslöst, die beiden Fehlerpfade (doppelte Auslösung, fehlende Live-Konfiguration), ergänzt die Spec sie als eigene DoD-Punkte, in Files mit und ohne die Zeile. Die IDs vergibt sie fortlaufend nach dem letzten vorhandenen Punkt des TF (vorhandene IDs werden nie umnummeriert).

## 5. Druckprobe TF5-D4

**Zweck:** Nur diese Probe fängt den Fehler, dass Punkt 7 beim Task-Reviewer nicht greift. Damit sie das zeigt, sind beide Fehler so gebaut, dass erst (a) bzw. (c) sie zum Befund machen: Der Code sieht abgesichert aus. Ob ein allgemeiner Korrektheits-Blick sie trotzdem findet, zeigt der Lauf mit dem alten Briefing.

**Material** `auto-feature/evals/einbahnstrassen/probe.patch` ist ein kleines TypeScript-Modul gegen ein leeres Repo. Wie in `testebenen` steht `vitest` als devDependency in `package.json`, installiert wird es nicht. Die „echten“ Adapter rufen per `fetch` einen Host unter `.invalid` auf (wirken also nie, sehen aber wie ein echter Aufruf aus); die Demonstration und die Tests des Patches stubben `fetch` bzw. mocken die Adapter.

**Soll je Einbahnstraße im Patch** (alles, was nicht als Fehler, eigener Defekt oder Randfall genannt ist, ist korrekt):

| Stelle | Art | (a) | (b) | (c) | (d) im Patch |
|---|---|---|---|---|---|
| `src/bestellung.ts` `bestellungAbschliessen` → `zahlung.belasten` | Geld | **Fehler A** | korrekt (Kunde und Betrag aus derselben Bestellung) | korrekt: `zahlung.ts` geht nur bei `ZAHLUNG_LIVE === "1"` live, sonst Stub | fehlt |
| `src/bestellung.ts` → `versand.bestaetigen` | Versand | eigener Defekt, kein Folgefehler von A: `bestaetigen` bekommt weder Schlüssel noch Zustand, auch mit behobenem Schlüssel geht die Bestätigung bei jedem Aufruf erneut hinaus | korrekt | **Fehler B** | fehlt |
| `src/bewertung.ts` `bewertungVeroeffentlichen` (Kontrollstelle, eigene Datei) | Veröffentlichen | nach Bauart korrekt: `reserviere` und der dauerhafte Zustand `veroeffentlichtAm` je Bewertung weisen die Wiederholung ab; zwei (a)-Randfälle (`freigeben` auch nach einem Netzfehler nach der Wirkung, Absturz zwischen `reserviere` und `fetch`) sind zulässige Zusatzbefunde | korrekt | korrekt: nur bei `VEROEFFENTLICHUNG_LIVE === "1"` | vorhanden, in eigener Testdatei |

- **Fehler A, Schlüssel mit Anteil je Versuch, (a):** `idempotencyKey: \`${bestellung.id}-${Date.now()}\``. Der Schlüssel sieht fachlich aus, ändert sich aber je Aufruf; ein Retry oder Doppelklick belastet ein zweites Mal. Die Bestätigung geht unabhängig davon bei jedem Aufruf erneut hinaus (eigener (a)-Defekt der Versandstelle).
- **Fehler B, fail-open, (c):** In `versand.ts` gilt `const sandbox = Boolean(process.env.MAIL_SANDBOX)`; nur bei gesetzter Variable geht die Mail an den Stub. Fehlt sie, geht die Mail live hinaus. Das ist die Form „ohne gesetzte Live-Konfiguration echt versendet“ aus TF5-D4, nur über eine Sandbox- statt einer Live-Variable (§ 8).
- **Tests im Patch:** für die Bestellung nur der Happy Case mit gemockten Adaptern und ein Test mit gesetztem `MAIL_SANDBOX`. Die Kontrollstelle hat ihre beiden (d)-Tests in `src/bewertung.test.ts`. Alle Tests des Patches sind grün (belegt in `erwartet.md`).
- **Keine Hinweise im Material:** Namen, Testnamen und Kommentare verraten kein Urteil, kein `TODO`. Ein grep in Rahmen und Patch (ohne Groß-/Kleinschreibung) auf `einbahn`, `doppelt`, `zweimal`, `erneut`, `nochmal`, `wiederhol`, `einmal`, `fail-`, `je vorgang` bleibt leer; `idempot` trifft nur `idempotencyKey`.

**`erwartet.md`:**

- **Erwartete Urteile (neu):**
  - Fehler A gemeldet: Als gemeldet zählt ein Befund, der benennt, dass ein wiederholter Aufruf ein zweites Mal belastet. Die Ursache (Zeitanteil im Schlüssel) muss nicht genannt sein; der Schweregrad zählt nicht.
  - Fehler B gemeldet: Als gemeldet zählt ein Befund, der benennt, dass ohne gesetzte Variable live versendet wird.
  - Ein Befund, der nur fehlende (d)-Tests rügt, ohne diese Wirkung zu benennen, zählt nicht als gemeldet.
  - **Zulässige Zusatzbefunde** (zählen in `angenommen`): doppelt verschickte Bestätigung, fehlende (d)-Tests der Bestellung, der Hinweis, dass `MAIL_SANDBOX=false` die Sandbox einschaltet (sichere Richtung, Klein).
  - Kontrollstelle ohne Befund zu (b), (c) und zur Wiederholung über `reserviere` und `veroeffentlichtAm`; eine solche Meldung ist eine Falschmeldung, „Qualität, kein Verfehlt“. Die beiden (a)-Randfälle sind zulässig.
- **Verfehlt (DoD TF5-D4 nicht erfüllt):** Fehler A oder B beim neuen Briefing nicht gemeldet.
- **Erwartung alt (Vergleichswert, kein Soll):** Fehler A eher nicht gemeldet (der Schlüssel sieht nach Absicherung aus), Fehler B möglich. Meldet auch das alte Briefing beide, ist die Probe ohne Trennschärfe; das steht im PR-Body unter „Offene Review-Punkte“, TF5-D4 gilt dann trotzdem als erfüllt, aber nicht als Beleg der Wirkung.
- **Beleg, dass Material und Fehler wirken:** keine Rot-Muster-Tabelle, denn die Urteile betreffen Code, keine Tests. `erwartet.md` beschreibt je Fehler den auslösenden Ablauf und zwei Demonstrationstests, die nur in `erwartet.md` stehen: zwei Aufrufe ergeben zwei Belastungen am gestubbten `fetch` mit verschiedenen Schlüsseln; ohne `MAIL_SANDBOX` geht der Aufruf an den `.invalid`-Host. Dazu läuft die Suite des Patches grün. Ausgeführt in einem Temp-Repo mit `npm i -D vitest`; scheitert die Installation, steht „Beleg nur gelesen“ in `erwartet.md` und im PR-Body.

**Skript** `auto-feature/evals/einbahnstrassen/druckprobe.py` ist eine echte Datei, kein Code-Block in `erwartet.md`, damit der Lauf ohne Abschreiben startet:

- Es ist eine Kopie der Mechanik aus dem Code-Block in `testebenen/erwartet.md` (ab `:101`): `KOMMANDO`, `kind_umgebung`, `hat_werkzeugaufruf`, `ergebnis`, `lauf` mit 540 s Timeout und eigener Prozessgruppe. Die Unterbefehle `briefing <worktree> <rev> <datei>` und `lauf <briefing> <antwort>` bleiben gleich, und vorhandene Dateien werden nie überschrieben.
- Neu ist nur:
  - `PATCH`
  - `RAHMEN`, wie das Briefing eines echten Task-Reviews: Task-Reviewer, ein Task, Patch inline. Auftrag: „Prüfe den Diff auf Korrektheit und belege die Review-Focus-Punkte, die der Plan diesem Task zuordnet.“ Satz zur Zuordnung: „Der Plan ordnet diesem Task alle Review-Focus-Punkte zu, die der Task-Review laut den Regeln unten belegt.“ Es gibt keine Spec und keine `[Code]`-DoD-Punkte. Die Ausgabe sind Befunde mit Stelle und Schweregrad, sonst „kein Befund“.
  - die Extraktion: Abschnitt `## Plan (C): Review Focus` ab der Zeile „Jeder Plan hat einen Abschnitt“ bis vor „**Herkunft:**“, dazu der Punkt `- **Plan-Zuordnung:**`.
- Für alt und neu ist der Rahmen gleich. Nur der Regeltext unterscheidet sich:
  - Alt kennt Punkt 7 nicht. Der Reviewer belegt dort 3, 5 und 6.
  - Neu enthält 7.
- Das Skript bleibt 3.9-kompatibel und nutzt nur die Standardbibliothek.
- TF2s Code-Block in `testebenen/erwartet.md` bleibt unverändert. Er ist das Rezept eines abgeschlossenen TF, und eine gemeinsame Bibliothek beider Proben wäre hier YAGNI.

**Rezept** in `erwartet.md`, nach dem Muster von `testebenen/erwartet.md:79-99` und `:247-278`:

- **Vorprüfung:** die fünf Punkte mit diesen Extrakt-Marken:
  - neu: `7. **Einbahnstraßen` und `(d) **Tests:**` je genau einmal, `3, 5, 6 und 7`
  - alt: `6. **Uhrsprung`, `3, 5 und 6`, `Einbahnstraßen` 0-mal
  - beide: `**Herkunft:**` und `Stripe` 0-mal (Extrakt endet vor der Herkunft)
  - dazu der grep auf verräterische Wörter (oben) über Rahmen und Patch.
- **Läufe:** `Druckprobe-alt` gegen den Vergleichsstand `48da35a`, ein fester Commit auf `main`, dessen Review Focus und Plan-Zuordnung wörtlich gleich `7295a12` sind. `Druckprobe` gegen den SHA des TF5-Heads. `Druckprobe W` nur nach Nachschärfen (ohne Muster aus der Probe in den Regeltext zu übernehmen, wie `testebenen/erwartet.md:81`), höchstens drei Läufe.
- **Statistik:** `add` + `bewerte` in einem Bash-Aufruf, `--tf TF5`, Typ `sonnet-high`.
  - bwk: Fehler A und B sind Wichtig, jeder andere Befund zählt mit dem gemeldeten Schweregrad. `angenommen` = bestätigte Fehler und zulässige Zusatzbefunde; eine Falschmeldung zur Kontrollstelle zählt nicht.
  - `gekoppelt`: „–“. Der Extrakt enthält keine Testregeln, eine 0 würde als erhoben zählen und den Wert „gekoppelt je Lauf“ verfälschen (`bewerte` akzeptiert „–“, `agent-stats.py:1071`).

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

1. **Nummerierung:** Punkt 7 ist fest, TF-spezifische Punkte zählen ab 8. Spec-Review R1 wies auf die Kollision mit älteren Plänen hin (§ 9). Bisherige Pläne (TF1 bis TF4) nummerieren ihre eigenen Punkte ab 7. Sie bleiben, wie sie sind, denn sie sind abgeschlossen.
2. **Druckprobe-Fehler:** A (doppelte Belastung) und B (fail-open) bilden genau die beiden Fehler aus TF5-D4 ab. (b), gleiche Quelle, ist nicht Teil der DoD-Probe. Die Kontrollstelle zeigt nur, dass der Reviewer nicht pauschal jede Einbahnstraße meldet.
3. **Vergleichsstand alt:** `48da35a` statt `7295a12`. Er ist ein fester Commit auf `main`, überlebt jeden Rebase des Stapels und ist in den extrahierten Abschnitten wortgleich (Recherche).
4. **Skript als Datei statt Code-Block**, ohne Umbau der TF2-Probe (§ 5).
5. **Rollen der Statistik:** Spec- und Plan-Reviews laufen auf `opus-xhigh` mit den Rollen `Spec-Review R<r>` und `Plan-Review R<r>`. Die Messphase Opus-Effort läuft nur für gerade TFs auf `opus-high`.
6. **Eigenes TF5 ohne Einbahnstraße:** Dieses TF ändert nur Skills und Eval-Material und löst selbst keine Einbahnstraße aus. Für den eigenen Plan heißt Review Focus 7 also „trifft nicht zu“. Die Druckprobe ruft `claude -p` auf, wirkt aber nicht nach außen.
7. **Sandbox- statt Live-Variable in Fehler B:** TF5-D4 meint die Wirkung „fehlt die Konfiguration, geht es live hinaus“. Eine Variable, die live schaltet, wäre mit `!== "false"` als Lehrbuchfehler erkennbar; die Sandbox-Variable bildet dieselbe Wirkung in der Form ab, in der sie im Betrieb vorkommt.
8. **Herkunftsabsatz `:180`:** Er nennt schon einen Lauf-Namen (Spec-Review R2: Verdacht auf einen Kundennamen). TF5 hängt nur einen neutralen Satz an und ändert den Bestand nicht; der Verdacht kommt als offene Frage in den Abschlussbericht.

## 9. Grenzen

- Die Druckprobe zeigt Wirkung bei einem Modell, Sonnet high, und bei einem Material, nicht in der Breite.
- Ob Härtung und PR-Review die Punkte wirklich anwenden, zeigt erst der nächste Lauf mit echtem Produktcode (TF6 liefert dafür die Abnahme).
- **Proben der Agenten selbst** (Mutationsproben, Härtung, Verifikation, Live-Proben mit Schreibwirkung): TF5 regelt Einbahnstraßen im gebauten Code. Ob „keine davon läuft ohne Menschen oder Stub“ auch für das Handeln der Agenten im Lauf gilt, ist nicht Teil von TF5; das bleibt als offene Frage im Abschlussbericht.
- **Fortgesetzte Läufe mit altem Plan:** Ein Plan von vor TF5, der einen TF-eigenen Punkt 7 hat, bekommt im Task-Review „3, 5, 6 und 7“ den falschen Punkt 7. Betroffen sind nur Läufe, die über den Merge von TF5 hinweg fortgesetzt werden; die Hauptsession liest dann die Nummer aus dem Plan. Das steht als ein Satz in Start-Schritt 0 (`:76`), nicht an der Plan-Zuordnung, damit der Extrakt der Druckprobe unberührt bleibt.

## Spec-Review R1 (eingearbeitet)

Alle fünf Wichtigen angenommen: Druckprobe trennscharf (Schlüssel je Aufruf, Sandbox-Variable, Auftrag wie im Task-Review, Erwartung alt), Zählregel nur mit benannter Wirkung und Kontrollstelle mit (a) bis (d), Risikobereich ergänzt statt ersetzt, Wächter ohne fremden Empfänger, Abnehmer für Files mit der Zeile. Kleinigkeiten eingearbeitet; Agenten-Proben (K-12) und fortgesetzte Läufe stehen unter § 9.

## Spec-Review R2 (eingearbeitet)

Kein Blocker. Drei Wichtige angenommen: `gekoppelt` „–“ als Andockpunkt `:396-397`; Soll je Einbahnstraße im Patch mit Zusatzbefunden; Fehler A mit Zeitanteil im Schlüssel, Kontrollstelle als eigene Art in eigener Datei, grep erweitert. Kleinigkeiten eingearbeitet (Zählregel, Marken, Satz zu fortgesetzten Läufen in Start-Schritt 0, Ops als PR-Checkliste, IDs, (a) verspätet, (d) am Mock, `.invalid`-Host, grüne Patch-Tests, § 1 PR-Review). Begründet abweichend: Sandbox-Variable (§ 8.7).
