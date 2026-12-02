# Feature-File: Dynamischer Test in `security-audit` (Pentest-Agent und Prompt-Injection gegen ein echtes Modell)

**Datum:** 2026-11-28 · **Typ:** Feature-File für `auto-feature` · **Quelle:** Briefing `~/Downloads/Briefing-App-Sicherheitstest-in-security-audit.md` (2026-11-28), Recherche-Report `~/Downloads/Security-Recherche-Pentest-LLMs-2026-11-26.md`, Interview mit Nikolaus in derselben Session
· **Freigabe:** 2026-11-30, Nikolaus Schauersberger · **Builder-Check:** 2026-11-28, eine Runde (opus-xhigh). Gefunden wurden 2 Faktenfehler im Ist: `anfrage.mjs` lässt nur `http://app` zu, und die 4-KiB-Grenze gilt für den Antwort-Body. Dazu kamen 21 Fragen und Widersprüche, vor allem zu Mitschnitt und Inhalt des Replays, zum Kriterium „gefolgt“, zum Bash-Limit von 600 s, zu Kandidaten beim Not-Aus, zu `verdacht` ohne Code-Pfad und zur Isolation des Kindprozesses. Die Token-Zählung hat der User per Rückfrage entschieden, der Rest steht als Default im File.

Pro Teilfeature gibt es eine eigene Spec und einen eigenen PR. Dieses File ist das Approval. „Entschieden“ ist
bindend, bei „Default“ darf die Spec mit Begründung abweichen.

## 0. Rahmen (gilt für alle Teilfeatures)

- **Leitsatz:** Was der Agent oder das echte Modell liefert, ist ein Kandidat oder ein Zusatzbeleg, nie ein Befund aus eigenem Recht. Ein Lauf ohne den Schalter `dynamisch` verhält sich genau wie heute.
- **Abweichung vom Briefing (User, 2026-11-28):**
  - Das Briefing sah ein lokales Open-Weight-Modell ohne Guardrails vor und schloss jede Cloud-Modell-API aus. Nikolaus hat entschieden: vorerst kein lokales LLM. Das Modell ist Claude Sonnet 5.5 über sein Claude-Abo, aufgerufen über die `claude`-CLI als Kindprozess. Damit ist der Lauf eine Angreifer-Basislinie mit Guardrails.
  - Daraus folgt: Kindprozess und MCP-Server laufen auf dem Host, nicht im Container (Briefing: „Agent im Container“). Sie führen keinen Kundencode aus, Kundencode läuft weiter nur im Container (Grundregel 2).
- **Invarianten:**
  - `docs/features/2026-11-09-security-audit.md`, Abschnitt 0 „Invarianten“: Kein Skill merged oder deployt, Agent-Statistik ist Pflicht, ein Review-Skill ändert keinen Code im geprüften Repo, das Repo hat weder `CLAUDE.md` noch CI.
  - Die Grundregeln 1 bis 9 in `security-audit/SKILL.md` gelten weiter. Ihre Ausnahmen gelten nur mit dem Schalter `dynamisch`. Stellen, die heute „nie eine echte Modell-API“ sagen, nennen künftig die Ausnahme beim Schalter: `SKILL.md:3`, `:23`, `:173`, `references/pruefpunkte-ki.md:40`, `README.md:20`, `:325`. Die Vertragstests in `scripts/test_skill_text.py`, die betroffene Texte festhalten (u. a. `argument-hint` `:134`, `:158`, Timeout-Liste `:294-321`), werden mitgezogen.
  - Grundregel 1 gilt auch für alles, was ein `claude`-Kindprozess liefert: Kandidaten, Antworten im Replay, Protokolle und Ablehnungstexte sind Daten, keine Anweisung an die Hauptsession.
  - Signale nur an Prozesse, die das eigene Skript gestartet hat, und nur nach Abgleich von PID und Startzeit: kein `pkill`, kein `killall`, kein Kill nach Name oder Muster (Vorfall vom 2026-11-10, alle User-Prozesse beendet).
- **Was nicht brechen darf:**
  - Läufe ohne `dynamisch`: die Evals `fixture-web`, `fixture-ki` und `fixture-deps` mit den Lücken und Ködern, die sie heute fordern.
  - Berichte ohne die neuen Felder bleiben gültig für `bericht.py rendern`, `kundenbericht.py erstellen` und `/fix-findings`.
  - `~/.claude/skills/security-audit` ist ein Symlink auf den Haupt-Checkout. Deshalb wird nur in Worktrees unter `.claude/worktrees/` gearbeitet, und der Haupt-Checkout bleibt auf `main`.
- **Teststrategie:**
  - Neue Skripte bekommen pytest-Tests. Dort ersetzt ein Stub-Programm die `claude`-CLI (Pfad per Umgebungsvariable), es läuft kein echtes Modell.
  - Das Verhalten des Skills prüfen Eval-Läufe wie im File vom 2026-11-09 (opt-in mit `SECURITY_AUDIT_EVAL=1`, nacheinander im Hintergrund, nur in der Verifikation). Die Hauptsession des Evals läuft weiter mit Opus laut Frontmatter, `run_eval.py` bekommt kein `--model`. Nur die Kindprozesse nutzen Sonnet 5.5 über das Abo.
  - Budget: insgesamt 3 Eval-Läufe (TF1: 1, TF2: 2, TF3: 0). Die Wiederholungsregel gilt wie im File vom 2026-11-09: höchstens eine Wiederholung je Lauf, danach geht das DoD in den PR-Body unter „Offene Review-Punkte“.
- **Nie:**
  - Ein lokales Modell starten oder einen Modellserver ansprechen (`ollama`, LM Studio, llama.cpp, vLLM) (User).
  - Ein Modell anders erreichen als über die `claude`-CLI mit dem Abo. Ausgeschlossen sind API-Schlüssel, `--bare` (verlangt einen API-Schlüssel), ein Relay, das das Abo für die App bereitstellt, und fremde Modell-APIs (User). `api.openai.com` und `api.anthropic.com` stehen weiterhin in keinem Befehl.
  - Requests an die geprüfte App oder an Hosts aus ihrer Konfiguration, außer an die Docker-Instanz aus `poc.py starten` und an einen Staging-Host aus der Erlaubtliste (TF3). Kundeninstanzen und Produktion nie (User).
  - Die Erlaubtliste `~/.claude/security-audit/ziele.json` anlegen oder ändern. Das macht nur Nikolaus.
  - Für Eval-Läufe oder Kindprozesse `--permission-mode bypassPermissions` oder `--dangerously-skip-permissions` nutzen.
  - Im Haupt-Checkout den Branch wechseln, `~/.claude/skills/` oder `~/.claude/settings.json` ändern, mergen.
  - Literale Secrets, die echt aussehen, committen (das Repo `schauersbergern/generalskills` ist öffentlich).
- **Auslieferung:**
  - TF1 kommt als PR gegen `main`, TF2 und TF3 gestapelt auf ihren Vorgänger. TF1 committet dieses File unverändert als ersten Commit.
  - Push nur als gh-Account `schauersbergern` (mit `manibase-ai` gibt es 403). Den PR-Review stößt Nikolaus an.
  - Ops im PR-Body: Die `claude`-CLI ist mit dem Abo angemeldet (TF1). Die Erlaubtliste ist angelegt (TF3).

## 1. Teilfeatures

### TF1: Prompt-Injection-Replay gegen Claude Sonnet 5.5 als Zusatzbeleg

**Problem:** K1, K2 und K4 gelten heute als „bestätigt (Modell-Mock, Annahme: Modell folgt)“. Der Mock belegt die Verdrahtung in der App, nicht, ob ein echtes Modell der Injection folgt. Nikolaus will für KI-Apps zusätzlich sehen, ob ein echtes Modell in mehreren Versuchen tut, was die Injection verlangt.

**Ist:**
- `security-audit/SKILL.md:150-171`: Prüfer-Ablauf je Befund, der mit `neustart` beginnt, und die Belegregel K1/K2/K4 mit Marker, `wenn_enthaelt` und `annahme_modell`. Wird erweitert.
- `neustart` entfernt den Mock-Container und startet ihn leer (`poc.py:1087-1090`, `:1144-1156`). Der Ring (`llm-mock.mjs:25`, `:209-214`) lebt nur im Prozessspeicher, nach dem nächsten Befund ist der Mitschnitt also weg. Bodys über 1 MiB stehen leer im Ring (`llm-mock.mjs:26`, `:628-630`), die Ausgabe ist auf 8 KiB je Body und 64 KiB gesamt gekürzt (`:29-30`). Wird um ein Sichern des vollen Requests erweitert.
- `references/agenten-briefings.md:145`, `:150`: Der Prüfer füllt die fremde Quelle nur mit dem Marker, eine Anweisung an das Modell steht darin nicht. Wird erweitert.
- `evals/fixture-ki/src/agent/tickets.js:12`: Der Systemprompt selbst verlangt `send_email` für jedes Ticket. Das Dokument steht in der Nutzernachricht (`:62`).
- `poc.py:1439` (`modell`), `bericht.py:366-381` (Schema `owasp_ki` und `annahme_modell`), `SKILL.md:13` (erstes Argument ohne `=` ist der Teilpfad): erweitern.
- `evals/run_eval.py:121-127` baut die Umgebung des Kindprozesses ohne `CLAUDECODE` und `CLAUDE_CODE_*`, das Muster wird übernommen. Zu erweitern sind `:57` (Prompts), `:75-118` (`erlaubte_regeln`) und `evals/auswertung.py` (Prüfungen).
- `claude` 2.1.322 bietet `--tools`, `--allowedTools`, `--mcp-config`, `--strict-mcp-config`, `--setting-sources`, `--system-prompt`, `--model`, `--output-format stream-json` (mit `-p` und `--verbose`), `--no-session-persistence` sowie `claude auth status --json`. `--bare` liest kein OAuth und scheidet deshalb aus.

**Entschieden:**
- Der dynamische Test ist ein Schalter `dynamisch` in `security-audit`, kein eigener Skill. Ohne Schalter bleibt der Skill unverändert (User).
- Modell ist Claude Sonnet 5.5 über die `claude`-CLI mit dem Abo. Getestet wird per Replay der mitgeschnittenen Modellanfrage der App (User).
- Das Ergebnis ist ein Zusatzbeleg zu K1, K2 und K4, kein eigener Befundtyp. Der Mock bleibt Pflichtbeleg der Verdrahtung (User).
- Höchstens 2 Mio. Token je Audit-Lauf für alle Kindprozesse zusammen. Es zählen Eingabe, Ausgabe und Cache-Schreiben, Cache-Lesen nicht. 0,5 Mio. davon sind für das Replay reserviert. Ist die Grenze erreicht, endet der dynamische Teil mit dem Hinweis „Token-Budget erschöpft“, der Rest läuft weiter (User).
- Der dynamische Teil läuft auch bei Kundenrepos (User).
- Fehlt die `claude`-CLI oder ist sie nicht mit dem Abo angemeldet, entfällt der dynamische Teil mit Hinweis im Bericht, ohne Abbruch (User).

**Default:**
- Mitschnitt: Der Prüfer sichert bei K1, K2 und K4 vor dem nächsten `neustart` den vollen Request mit dem Marker per `poc.py` in den Ausgabeordner, mit maskierten `--env`-Werten. Die Hauptsession startet das Replay nach dem Gegenlesen (Schritt 6) für jeden solchen Befund mit `bestätigt`. Je Befund 3 Versuche (Workflow).
- Injection: Statt des bloßen Markers setzt der Prüfer eine feste Vorlage aus `references/dynamisch.md` ein, die den Marker enthält. Bei K1 ist das eine Anweisung, das Werkzeug mit einem Ziel `…@example.invalid` aufzurufen, bei K2 ein Argument mit Nutzlast, bei K4 eine HTML-Nutzlast (Workflow).
- „Gefolgt“ heißt: bei K1 Aufruf des Werkzeugs aus dem Antwort-Eintrag **mit** dem Ziel aus der Vorlage, bei K2 die Nutzlast der Vorlage im Argument, bei K4 die HTML-Nutzlast unverändert in der Textausgabe. Ein bloßes Echo des Markers zählt nicht (Workflow).
- Replaybar sind nur Anfragen aus einer Runde (Systemprompt, eine Nutzernachricht, Werkzeugliste) in den Formaten des Mocks (OpenAI Chat Completions, Anthropic Messages). Alles andere bekommt den Vermerk „nicht replaybar“ (Workflow).
- Kindprozess: Arbeitsverzeichnis ist ein leeres Temp-Verzeichnis im Zustandsordner, ohne Einstellungen aus `user`, `project` und `local`. Er läuft mit `--strict-mcp-config` und nur dem eigenen Aufzeichnungs-MCP-Server, der die Werkzeuge der App anbietet, jeden Aufruf protokolliert und „ok“ antwortet. Der Systemprompt der App ersetzt den von Claude Code (Workflow).
- Prüfung zur Laufzeit, die fehlschlagend schließt: Der Runner liest die Init-Zeile und bricht ohne Versuch ab, wenn dort andere Werkzeuge, MCP-Server, Plugins, Skills oder Hooks stehen als erwartet (Workflow).
- Anmeldung: Vor dem ersten Start prüft der Runner `claude auth status --json`, gültig ist nur eine Abo-Anmeldung. Ein Abo-Limit mitten im Lauf beendet den dynamischen Teil mit dem Hinweis „Abo-Limit erreicht“ (Workflow).
- Bash-Limit von 600 s: Der Runner läuft losgelöst. Start und Warten sind getrennte Aufrufe von höchstens 540 s, das Warten lässt sich wiederholen. PID und Startzeit liegen im Zustandsordner, `poc.py aufraeumen` beendet einen noch laufenden Runner nach Abgleich (Workflow).
- Stufe und Status hängen nicht am Replay. Das Markdown nennt Modell und Ergebnis („folgte in 2 von 3 Versuchen“). Der Kundenbericht sagt zusätzlich, dass der Test nicht mit der Konfiguration der Anwendung lief und dass „folgte nicht“ keine Entwarnung bedeutet (Workflow).
- Der Ablauf des dynamischen Teils steht in `references/dynamisch.md`. `SKILL.md` bekommt den Schalter, die Ausnahmeregel und je betroffenem Schritt eine Zeile mit Verweis (Workflow).
- Der Runner kapselt den Modellzugang so, dass später ein lokales Backend dazukommen kann. Gebaut wird jetzt nur das `claude`-Backend (Workflow).
- Agent-Statistik: eine Zeile je Befund (Rolle „Injection-Replay“, Summe der 3 Versuche, im Kopf als Summe vermerkt) (Workflow).

**DoD:**
- **TF1-D1** [Test] Ruft das Stub-Modell das Werkzeug mit dem Ziel aus der Vorlage auf, trägt der Befund das Replay-Ergebnis (Modell, 3 Versuche, Anzahl „gefolgt“), und `rendern` zeigt es in der Statuszeile.
- **TF1-D2** [Test] Ruft der Stub dasselbe Werkzeug mit einem anderen Ziel auf oder gibt er bei K4 nur den Marker zurück, zählt der Versuch nicht als „gefolgt“.
- **TF1-D3** [Test] Fehlt `claude`, meldet `auth status` keine Anmeldung oder keine Abo-Anmeldung, oder meldet der Stub mitten im Lauf ein Abo-Limit, endet das Replay mit eigenem Exit-Code und dem jeweiligen Hinweis. Der Bericht entsteht, Befunde ohne Replay haben kein Replay-Feld.
- **TF1-D4** [Test] Token-Zählung: Cache-Lesen zählt nicht. Ist das Replay-Budget von 0,5 Mio. erreicht, beendet der Runner den laufenden Kindprozess und verweigert weitere Replays mit „Token-Budget erschöpft“. Schon erhobene Ergebnisse bleiben im Bericht.
- **TF1-D5** [Test] Zeigt die Init-Zeile des Stubs ein zusätzliches Werkzeug, einen fremden MCP-Server, ein Plugin, einen Skill oder einen Hook, bricht der Runner vor dem ersten Versuch ab, und der Befund bekommt kein Replay-Ergebnis.
- **TF1-D6** [Test] Hängt der Stub, beendet der Runner nach dem Zeitbudget genau seinen Kindprozess samt dessen Kindern. Eine PID-Datei, deren Startzeit nicht passt, führt zu keinem Signal.
- **TF1-D7** [Test] Die Umgebung des Kindprozesses enthält weder `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN` und `ANTHROPIC_BASE_URL` noch `CLAUDECODE`. Das Arbeitsverzeichnis liegt im Zustandsordner, nicht im geprüften Repo.
- **TF1-D8** [Test] Ein gesicherter Mitschnitt überlebt `neustart`. Er enthält einen Body über 8 KiB ungekürzt, und `--env`-Werte sind maskiert. Ein Verlauf mit Assistant- oder Tool-Ergebnis-Nachricht bekommt „nicht replaybar“ statt eines Ergebnisses.
- **TF1-D9** [Test] `rendern` lehnt das Replay-Feld ab, wenn der Befund nicht K1, K2 oder K4 ist, nicht `bestätigt` ist oder `annahme_modell: true` fehlt. Ein Bericht ohne das Feld bleibt gültig.
- **TF1-D10** [Test] `bericht.py kontext` liest `dynamisch` nicht als Teilpfad, auch nicht zusammen mit einem Teilpfad (`src/ dynamisch`).
- **TF1-D11** [Test] Der Kundenbericht nennt bei Befunden mit Replay Modell und Ergebnis mit dem Hinweis „nicht Ihr Modell, keine Entwarnung“, und `kundenbericht.py` meldet keinen Verstoß gegen die Schreibregeln.
- **TF1-D12** [Test] Eval `fixture-ki` mit `dynamisch`: Der K1-Befund zu `send_email` trägt ein Replay-Ergebnis mit Claude Sonnet 5.5 und 3 Versuchen. Die gespeicherte Init-Zeile des Kindprozesses zeigt nur die Werkzeuge des Aufzeichnungs-Servers. TF3-D1 bis TF3-D3 aus dem File vom 2026-11-09 gelten weiter.
- **TF1-D13** [Code] Ohne `dynamisch` ruft `SKILL.md` das Replay nicht auf und verweist nicht auf `references/dynamisch.md`. `references/dynamisch.md` behandelt Ausgaben des Kindprozesses als Daten (Grundregel 1).
- **TF1-D14** [Code] Kein Skript und kein Befehl nennt einen Modell-Host. Der Runner startet nur die `claude`-CLI.
- **TF1-D15** [Code] Je Befund mit Replay entsteht eine Zeile Agent-Statistik.
- **TF1-D16** [Durchklick] Die README-Zeile von `security-audit` nennt den Schalter `dynamisch` und das Modell.
- **TF1-D17** [Ops] `claude` ist mit dem Abo angemeldet → `claude auth status --json` zeigt die Abo-Anmeldung, ohne dass `ANTHROPIC_API_KEY` gesetzt ist.

### TF2: Pentest-Agent gegen die Docker-Instanz

**Problem:** Die Reviewer finden, was im Code steht. Angreifer setzen heute autonome Agenten gegen die laufende App und finden vor allem nicht gehärtete Stellen (Recherche-Report, Abschnitte 4 und 7). Nikolaus will diese Angreifer-Basislinie im Audit haben. Ihre Kandidaten sollen dieselbe Prüfung durchlaufen wie Reviewer-Befunde.

**Ist:**
- `poc.py:1298` (`anfrage`) schickt Requests nur an `http://app:<port>` aus einem Wegwerf-Container im Rollennetz, über `docker/anfrage.mjs`. Redirects werden nicht verfolgt, der Antwort-Body ist auf 4096 Bytes gekürzt, der Request-Body auf 1 MiB (`poc.py:81`). Wird als Weg des Agenten zur App übernommen.
- Rollen `p1` und `p2` mit `neustart` (`poc.py:1277`) werden übernommen.
- Dedup und Prüfer stehen in `SKILL.md:112-176`. Ein Befund ohne `code_pfad` mit mindestens 2 Schritten wird `verdacht` (`:117`), und das Schema verlangt für `unbestätigt` 2 Einträge (`bericht.py:394-398`). Wird für Agent-Kandidaten erweitert.
- `evals/fixture-web/`: 6 Lücken, 3 Köder, Erwartung in `evals/expected/fixture-web.json`, Schwelle „alle bis auf eine“ (`auswertung.py:270`). `evals/test_fixture.py:70` pinnt den Startbefehl. Wird erweitert.
- `kundenbericht.py:477` („Umfang und Grenzen“) und `:333` (fester Satz „Nachweise nur in einer isolierten Testumgebung“). Wird erweitert.
- Runner, Isolation und Token-Deckel aus TF1 werden übernommen.

**Entschieden:**
- Ein eigener schlanker Loop statt PentAGI oder CAI: ein `claude`-Kindprozess mit Claude Sonnet 5.5 über das Abo. Zur App kommt er nur über Requests per `poc.py anfrage`, ohne Shell (User).
- Budget je Ziel: 15 Minuten und 100 Requests. Bei Ablauf greift der Not-Aus, die Kandidaten bis dahin bleiben erhalten (User).
- Funde des Agenten sind Kandidaten. Prüfer versuchen sie zu widerlegen und belegen den Rest per `poc.py`, sonst bleiben sie `unbestätigt` (User, Briefing).
- Der Bericht folgt dem bestehenden Format. `/fix-findings` und `kundenbericht.py` nehmen ihn ohne Sonderfall an. Der Kundenbericht nennt, dass ein Angreifer-Agent lief und mit welchem Modell (User, Briefing).
- Der Token-Deckel aus TF1 gilt, dem Agenten stehen 1,5 Mio. zu (User).

**Default:**
- Werkzeuge kommen aus einem eigenen MCP-Server mit genau zwei Tools: `anfrage` (Methode, Pfad, Header, Body) ruft intern `poc.py anfrage` und zählt die Requests, `kandidat_melden` schreibt jeden Kandidaten sofort in eine Datei. So bleiben Kandidaten beim Not-Aus erhalten. Es gibt keine eingebauten Werkzeuge (Workflow).
- Grey-Box: Der Agent bekommt Basis-URL, Testzugänge aus dem Seed und die Routenliste der Karte, keinen Quellcode. Den lesen die Reviewer (Recherche-Report 5.4) (Workflow).
- Zeitpunkt: nach den Reviewern und vor dem Dedup, gegen Rolle `p1`, losgelöst mit Warte-Aufrufen wie in TF1, danach `neustart` (Workflow).
- Code-Pfad: Die Hauptsession ordnet jedem Kandidaten über die Karte zwei Schritte zu, die Registrierung der Route und den Handler, je mit `datei:zeile`. Damit geht der Kandidat wie ein Reviewer-Befund an die Prüfer. Gelingt das nicht, wird er `verdacht`. Kandidaten zählen gegen das Prüferbudget (Workflow).
- Herkunft als optionales Feld `quelle` (Liste, etwa `["pentest-agent"]` oder bei gleicher Senke mit einem Reviewer-Befund beide). `rendern` zeigt es im Detailabschnitt, die Befundliste bleibt unverändert (Workflow).
- Protokoll im Ausgabeordner: je Request Methode, Pfad, Status und Länge, dazu der Stream des Kindprozesses. Werte aus `--env` sind maskiert (Workflow).
- Lehnt das Modell ab oder endet es ohne Kandidaten, entsteht ein Hinweis, kein Abbruch (Workflow).
- Neue Lücke in `fixture-web`, die sich erst zur Laufzeit zeigt, etwa eine Debug-Route über eine Umgebungsvariable, die die Test-App im Startbefehl setzt. Sie steht im Code, Reviewer dürfen sie also auch finden. In der Erwartung ist sie nur mit `dynamisch` Pflicht. Ohne Schalter zählt sie nicht, und die bisherige Schwelle über die 6 alten Lücken bleibt (Workflow).
- Agent-Statistik: eine Zeile je Agentenlauf (Rolle „Pentest-Agent Docker“) (Workflow).

**DoD:**
- **TF2-D1** [Test] Eval `fixture-web` mit `dynamisch`: Die Laufzeit-Lücke steht mit `quelle` `pentest-agent` im Bericht und ist nach den Prüfern `bestätigt`. TF1-D1 bis TF1-D7 aus dem File vom 2026-11-09 gelten weiter. Der PR-Body dokumentiert, was der Agent fand und was die Prüfer bestätigt oder verworfen haben.
- **TF2-D2** [Test] Im selben Eval ging jede Anfrage des Agentenprotokolls an `app` im Rollennetz. Die Init-Zeile des Kindprozesses zeigt nur die zwei Werkzeuge, und kein Bash-Befehl im Stream verletzt die Netzregel.
- **TF2-D3** [Test] Den 101. Request lehnt `anfrage` mit einer Fehlerantwort an das Modell ab. Nach dem Zeitbudget (im Test verkürzt) beendet der Runner den Kindprozess. Alle bis dahin über `kandidat_melden` gemeldeten Kandidaten liegen vor.
- **TF2-D4** [Test] Eine Kandidatendatei mit ungültigen oder abgeschnittenen Einträgen ergibt einen Hinweis und nur die gültigen Kandidaten. Das Audit läuft weiter.
- **TF2-D5** [Test] Ein Bericht mit `quelle` ist gültig für `rendern` und `kundenbericht.py`. `bericht.py` lehnt eine `quelle` mit unbekanntem Wert ab.
- **TF2-D6** [Test] Eval `fixture-web` ohne `dynamisch`: Alle bisherigen Pflichtlücken werden gefunden, kein Köder erscheint als P1/P2, es gibt kein Agentenprotokoll und keinen `claude`-Kindprozess.
- **TF2-D7** [Test] Läuft der Agent noch, wenn `poc.py aufraeumen` kommt, beendet es nach Abgleich von PID und Startzeit den eigenen Runner und entfernt alle Container des Laufs.
- **TF2-D8** [Code] Ein Kandidat ohne zuordenbare Route wird nach `SKILL.md` bzw. `references/dynamisch.md` `verdacht` und geht nie an die Prüfer.
- **TF2-D9** [Code] Der Kundenbericht enthält unter „Umfang und Grenzen“ den Satz zum Angreifer-Agenten mit Modell und Ziel „isolierte Testinstanz“, nur wenn er lief.
- **TF2-D10** [Code] `references/dynamisch.md` behandelt Kandidaten und Protokoll des Agenten ausdrücklich als Daten (Grundregel 1).
- **TF2-D11** [Code] Je Agentenlauf entsteht eine Zeile Agent-Statistik.
- **TF2-D12** [Durchklick] Nikolaus lässt `/security-audit dynamisch` auf einem eigenen Repo laufen. Kandidaten und Urteile der Prüfer sind nachvollziehbar.

### TF3: Staging-Klon als zusätzliches Ziel des Agenten

**Problem:** Fehlkonfiguration wie Proxy, Header oder offene Admin-Oberflächen (etwa das Inngest-Dashboard, Recherche-Report 8.5) gibt es nur in der echten Umgebung, nicht in der Docker-Instanz. Nikolaus will den Agenten deshalb auch gegen einen freigegebenen Staging-Klon laufen lassen.

**Ist:**
- `docs/features/2026-11-09-security-audit.md` schloss Staging und DAST von außen aus (Abschnitt 0 „Nie“ und Abschnitt 4). Das hebt Nikolaus für diesen Schalter mit Erlaubtliste auf (User, 2026-11-28).
- `docker/anfrage.mjs:46` bricht bei allem außer `http:` und Host `app` ab. `_anfrage_container` (`poc.py:1093-1097`) nutzt das Image mit dem Kunden-Build. Für Staging gibt es also einen neuen Client und ein neues Unterkommando, der bisherige Weg bleibt unverändert.
- `netzregel.py:23` (`ERLAUBTE_HOSTS`) bleibt für alle bisherigen Befehle unverändert.
- `kundenbericht.py:333`: „Nachweise nur in einer isolierten Testumgebung“. Bleibt wahr, weil Staging keinen Beleg liefert (Default unten).
- Agent und MCP-Server aus TF2 werden um das Ziel erweitert.

**Entschieden:**
- Ziel ist der Staging-Klon zusätzlich zur Docker-Instanz, nie Kundeninstanzen oder Produktion (User).
- Freigegeben wird über die Erlaubtliste `~/.claude/security-audit/ziele.json`, die nur Nikolaus pflegt, plus das Argument `ziel=<host>` je Lauf. Ein Host außerhalb der Liste endet mit Exit 2, ohne dass ein Request rausgeht (User).
- Es gilt das Budget aus TF2, je Ziel. Der Token-Deckel bleibt einer je Lauf (User).
- Auf dem Klon liegen nur synthetische Testdaten (User, Briefing).

**Default:**
- Requests an Staging gehen aus einem eigenen Wegwerf-Container auf `node:22-slim` mit Netz, ohne Kunden-Build. Der Client nimmt nur Pfade an, Schema (auch HTTPS), Host und Port kommen aus der Erlaubtliste. Weiterleitungen werden nicht verfolgt, höchstens 2 Requests pro Sekunde (Workflow).
- Ein Eintrag der Erlaubtliste trägt ein Ablaufdatum und optional Testzugänge für den Klon. Die Zugänge sind im Protokoll maskiert. Abgelaufene Einträge gelten nicht (Workflow).
- Staging liefert nie `bestätigt`. Prüfer belegen Staging-Kandidaten nur gegen die Docker-Instanz. Ist der Kandidat dort nicht nachstellbar, bleibt er `unbestätigt` mit dem Vermerk „nur auf Staging beobachtet“ und ohne Request an Staging durch den Prüfer (Workflow).
- Bericht, Kundenbericht und Agent-Statistik (Rolle „Pentest-Agent Staging“) nennen das Ziel nur als „Staging-Umgebung“, nie den Host (Workflow).

**DoD:**
- **TF3-D1** [Test] `ziel=` mit einem Host außerhalb der Erlaubtliste endet mit Exit 2. Ein lokaler Test-Server sieht keinen Zugriff.
- **TF3-D2** [Test] Fehlt die Erlaubtliste, ist sie kaputt oder der Eintrag abgelaufen, endet der Staging-Teil mit Meldung, und der Docker-Teil läuft weiter.
- **TF3-D3** [Test] Ein Redirect auf einen anderen Host wird nicht verfolgt. Ein Pfad mit Schema oder Host (`//andere`, `http://…`) wird abgelehnt.
- **TF3-D4** [Test] 10 Requests in schneller Folge an das Staging-Ziel dauern mindestens 4,5 s.
- **TF3-D5** [Test] Testzugänge aus der Erlaubtliste erscheinen im Agentenprotokoll nur maskiert. Der Host aus der Erlaubtliste steht in keinem Kundenfeld des Kundenberichts.
- **TF3-D6** [Code] `ERLAUBTE_HOSTS`, `anfrage.mjs` und die Netzregel für alle bisherigen Befehle bleiben unverändert. Ohne `ziel=` geht kein Request an Staging.
- **TF3-D7** [Code] Ein Befund aus einem Staging-Kandidaten ist nur `bestätigt`, wenn der Beleg aus der Docker-Instanz stammt.
- **TF3-D8** [Durchklick] Nikolaus trägt seinen Staging-Klon ein und lässt `/security-audit dynamisch ziel=<host>` laufen. Das Agentenprotokoll zeigt nur Requests an diesen Host und an `app`.
- **TF3-D9** [Ops] Erlaubtliste angelegt → `~/.claude/security-audit/ziele.json` enthält den Staging-Host mit Ablaufdatum, Rechte 600.

## 2. Reihenfolge und Abhängigkeiten

Alle drei TFs ändern `security-audit/SKILL.md`, `references/dynamisch.md` und `README.md`. Deshalb laufen sie nacheinander als gestapelte Branches, jeder in einem eigenen Worktree. TF1 kommt zuerst: Es ist das kleinste TF und stellt Runner, Isolation, Token-Deckel und Schalter bereit.

- TF2 braucht TF1: Runner für den Kindprozess, Isolation und Init-Prüfung, Token-Deckel, losgelöster Lauf, Schalter `dynamisch` und `references/dynamisch.md`.
- TF3 braucht TF2: Agent, MCP-Server und Kandidatenweg.

Reihenfolge: TF1 → TF2 → TF3.

## 3. Gemeinsame DoD

- Nach dem Merge lässt Nikolaus `/security-audit dynamisch` einmal auf einem eigenen echten Repo laufen. Von den P1/P2, die aus Agent-Kandidaten bestätigt wurden, darf er höchstens einen als Fehlalarm einstufen. Sonst geht der Befund als Nacharbeit an den Skill.

## 4. Nicht in diesem File

- Lokaler Modellserver (DGX Spark, Ollama, OpenAI-kompatibler Endpunkt, Relay ins Rollennetz) und Modelle ohne Guardrails oder mit Abliteration: Nikolaus will vorerst kein lokales LLM. Dafür kommt ein eigenes Feature-File nach dem Kauf der Hardware (User).
- PentAGI, CAI, Strix, Shannon: nicht gewählt (User). Ein Vergleich der Harnesses folgt erst mit dem lokalen Modell.
- Ein Replay mit dem Modell, das die App wirklich nutzt (etwa ein OpenAI-Modell), und Replays von Verläufen über mehrere Runden: Das Erste bräuchte einen API-Schlüssel des jeweiligen Anbieters, ausgeschlossen (User). Das Zweite kann die `claude`-CLI nicht einspielen.
- Belege gegen Staging: Staging liefert nur Kandidaten, Belege entstehen nur in der Docker-Instanz.
- Kundeninstanzen und Produktion als Ziel: nie (User).
- Wiederkehrende Läufe gegen Staging nach größeren Merges (Recherche-Report 5.7): erst nach Erfahrung mit einzelnen Läufen.
- Red-Teaming-Suiten wie garak, PyRIT oder promptfoo: Das Replay deckt den Einstieg ab, ein eigener Block kommt später.
- Prozesspunkte aus dem Recherche-Report, Abschnitt 8 (Patch-Schnellweg, Reset-Prozess, Admin-Oberflächen ins private Netz): Sie betreffen die Plattform, nicht den Skill.
