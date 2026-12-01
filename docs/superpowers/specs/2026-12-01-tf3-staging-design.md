# TF3 · Staging-Klon als zusätzliches Ziel des Pentest-Agenten · Design

**Feature-File:** `docs/features/2026-11-28-security-audit-dynamisch.md`, TF3 · **Stand:** 2026-12-01 · **Basis:** Branch `skills/security-dynamisch-pentest` (TF2) · **Lauf:** auto-feature (autonom)

Pfade ohne Präfix relativ zu `security-audit/`. Zeilenangaben des Feature-Files sind überholt (z. B. `_anfrage_container` jetzt `poc.py:1109-1118`, Methodensatz `kundenbericht.py:342`).

## 1. Ziel

Mit `dynamisch` und `ziel=<host>` greift der TF2-Agent nach dem Docker-Lauf zusätzlich einen vom User freigegebenen Staging-Klon an. Freigabe nur über die Erlaubtliste `~/.claude/security-audit/ziele.json`, die nur Nikolaus pflegt. Staging liefert Kandidaten, nie Belege: Prüfer prüfen nur gegen die Docker-Instanz; nicht nachstellbare Kandidaten bleiben `unbestätigt` mit „nur auf Staging beobachtet“. Der Host erscheint nie in Bericht, Kundenbericht, Hinweisen oder Statistik.

**Nicht-Ziele:** Kundeninstanzen, Produktion, wiederkehrende Läufe, Belege gegen Staging, Login mit Benutzername/Passwort.

**Anti-Ziele:** Ein Request an einen Host außerhalb der Liste; ein Request, der einer Weiterleitung folgt; Staging-Zugänge im Klartext in Belegen; der Host in irgendeinem Kunden- oder Berichtsfeld; ein Prüfer-Request an Staging; jede Änderung am bisherigen Netzweg (`anfrage.mjs`, `ERLAUBTE_HOSTS`, Netzregel der bisherigen Befehle).

## 2. Ansätze

1. **Zweiter, getrennter Agentenlauf je Ziel (gewählt).** `pentest.py starten --ziel <host>` startet nach dem Docker-Lauf einen eigenen Lauf im eigenen Rahmen-Ordner `<zustand>/pentest-staging/` mit eigenem MCP-Auftrag, eigenem Request-Budget (100) und eigener Frist (15 min); der Token-Deckel bleibt gemeinsam (Teil `agent`). Der MCP-Server bekommt das Ziel aus dem Auftrag und ruft statt `poc.py anfrage` das neue `poc.py staging-anfrage`. Erfüllt „Budget je Ziel“, „Token-Deckel einer je Lauf“, getrennte Statistikzeile und Belege.
2. **Ein Lauf mit zwei Zielen (Zielparameter im Werkzeug):** ein Budget-Zähler je Ziel in einer Sitzung, Zielwahl durch das Modell. Verworfen: das Modell würde zwischen Zielen wechseln (schwer prüfbar, ein Injection-Text könnte es zum Ziel „staging“ lenken), Init-Prüfung und Fristen müssten zielabhängig werden.
3. **Staging-Requests über den bestehenden `anfrage`-Container:** verworfen durch Feature-File (Image mit Kunden-Build, `anfrage.mjs` bleibt unverändert, TF3-D6).

## 3. Andockpunkte

| Stelle | Änderung |
|---|---|
| neu `scripts/ziele.py` | Erlaubtliste laden/prüfen (§ 4.1) |
| neu `docker/staging-anfrage.mjs` | Client im Wegwerf-Container (§ 4.2) |
| `scripts/poc.py` (neues Unterkommando `staging-anfrage`, `aufraeumen`/`auflisten` mit drittem Runner-Ordner, `RUNNER_ORDNER`) | § 4.2, § 4.5 |
| `scripts/pentest.py`, `pentest_runner.py`, `pentest_mcp.py`, `pentest_eingabe.py`, `references/pentest-agent.md` | Ziel `docker`/`staging` (§ 4.3, § 4.4) |
| `scripts/bericht.py` (`QUELLEN` + `pentest-agent-staging`) | § 4.6 |
| `scripts/kundenbericht.py` (Zählhinweis-Regex, Staging-Satz) | § 4.6 |
| `SKILL.md`, `references/dynamisch.md`, `references/bericht-format.md`, `README.md`, `scripts/test_skill_text.py` | § 4.7 |

`docker/anfrage.mjs`, `netzregel.ERLAUBTE_HOSTS` und alle bisherigen Befehle bleiben unverändert (TF3-D6).

## 4. Design

### 4.1 Erlaubtliste (`scripts/ziele.py`)

- Pfad `~/.claude/security-audit/ziele.json`; Tests setzen `SECURITY_AUDIT_ZIELE` (nur in Tests sinnvoll, dokumentiert). Der Skill legt die Datei nie an und ändert sie nie (Feature-File „Nie“).
- Format: `{"version": 1, "ziele": [{"host": "<hostname>", "schema": "https"|"http", "port": <1–65535>, "ablauf": "YYYY-MM-DD", "zugaenge": [{"name", "header_name", "header_wert"}]}]}`; `zugaenge` optional (≤ 6, Regeln wie TF2-`zugaenge` aus `pentest_eingabe`, inkl. `@`-Verbot), höchstens 20 Ziele, Datei ≤ 64 KiB.
- `host`: nur Hostname (Kleinbuchstaben, Ziffern, `-`, `.`; keine IP-Literale aus 127/8, 10/8, 172.16/12, 192.168/16, 169.254/16, `::1`, `localhost`, keine `*.internal`/`metadata`), ≤ 253 Zeichen. Begründung: Staging-Klone haben öffentliche oder VPN-Hostnamen; Loopback/Metadaten wären ein Umweg auf den Host oder in die Cloud-Metadaten.
- Gültig nur: reguläre Datei (kein Symlink), Eigentümer = User, Rechte ohne Gruppe/Welt (`& 0o077 == 0`), gültiges JSON nach Schema. Ein Eintrag gilt nur bis einschließlich `ablauf` (lokales Datum).
- API: `laden() -> Liste | Fehler(grund)` mit Gründen `fehlt`, `ungueltig`, `rechte`; `eintrag(liste, host) -> Eintrag | None` (exakter Vergleich, Kleinschreibung); `abgelaufen(eintrag, heute) -> bool`. Meldungen nennen nie den Host oder Zugangswerte.

### 4.2 Client und `poc.py staging-anfrage`

- **`docker/staging-anfrage.mjs`** (eigene Datei, `anfrage.mjs` unverändert): Argumente `--schema`, `--host`, `--port`, `--pfad`, `--methode`, `--header` (mehrfach); baut die URL selbst aus Schema/Host/Port + Pfad; Pfad muss mit genau einem `/` beginnen, kein `//`, kein `://`, kein `@` vor dem ersten `/`, keine Steuerzeichen (Exit 2); nach dem Bau prüft er, dass `URL.hostname == host` und `URL.port`/Schema passen (Exit 2 sonst). `redirect: "manual"` (Weiterleitungen nie verfolgt, Status und `location`-Header werden ausgegeben), Body ≤ 4096 Bytes, Timeout 20 s, Ausgabeformat wie `anfrage.mjs`.
- **`poc.py staging-anfrage --lauf <id> --host <host> --methode … --pfad … [--header …]… [--daten-datei …]`**: lädt `ziele.py`; Host nicht in der Liste → Exit 2 „Ziel nicht freigegeben“ ohne Request (TF3-D1); Liste fehlt/ungültig/Rechte → Exit 3 mit Kategorie `ziele-fehlt`/`ziele-ungueltig`; Eintrag abgelaufen → Exit 3 `ziel-abgelaufen` (TF3-D2). `--pfad` über `_typ_pfad` (lehnt `//andere` und `http://…` ab, TF3-D3). Rate-Limit: höchstens 2 Requests pro Sekunde je Lauf, über `<zustand>/staging-takt` mit `flock` und einer monotonen Mindestwartezeit von 0,5 s zwischen Request-Starts (Zeitpunkt in der Datei als `time.monotonic()` des schreibenden Prozesses ist prozessübergreifend nicht vergleichbar → stattdessen: Datei hält die Sperre während `sleep` bis 0,5 s nach dem letzten Start, gemessen mit `time.monotonic()` im selben Prozess; der nächste Prozess wartet auf die Sperre). TF3-D4: 10 Requests ≥ 4,5 s.
- Container: `docker run -i --rm --pull missing --network bridge --cap-drop ALL --security-opt no-new-privileges --memory 256m --pids-limit 64 --read-only --tmpfs /tmp -v <skill>/docker/staging-anfrage.mjs:/poc/staging-anfrage.mjs:ro node:22-slim node /poc/staging-anfrage.mjs …`, Name `security-audit-<lauf>-staging-<hex6>` (damit `aufraeumen` ihn findet). Kein Kunden-Build, kein Rollennetz. Body per stdin. Frist 45 s wie `anfrage`.
- Ausgabe wie `poc.py anfrage` (`_gib_aus`). Exit-Codes: 0 Antwort, 1 Fehler/Zeitüberschreitung, 2 ungültig/nicht freigegeben, 3 Liste/Ablauf/Docker.

### 4.3 Agentenlauf mit Ziel

- `pentest.py starten --lauf --auftrag --repo [--ziel <host>]`: ohne `--ziel` unverändert (Docker, Rahmen `pentest`). Mit `--ziel`: Rahmen `pentest-staging` (Ordner `<zustand>/pentest-staging/`), Vorprüfungen: wie TF2 (claude, Anmeldung, Token-Budget im gemeinsamen Buch `<zustand>/dynamisch/`), dann Erlaubtliste über `ziele.py` (Host nicht in Liste → Exit 2 Kategorie `ziel-nicht-freigegeben`, ohne Request; Liste fehlt/ungültig/abgelaufen → Exit 3 mit Kategorie wie § 4.2), Probe `poc.py staging-anfrage --methode GET --pfad /` (zählt nicht zum Budget; scheitert → Exit 3 `keine-instanz`), `gelaufen` je Ziel (`pentest-staging/gelaufen`). Keine `rolle-p1`-Prüfung im Staging-Lauf.
- Der Host steht nur in `<zustand>/pentest-staging/start.json` und `mcp-auftrag.json` (0600), nie in stdout/stderr, Status, Ergebnis-JSON, Hinweisen, `kandidaten`-Ausgabe. `warten`/`stoppen`/`kandidaten` mit `--ziel` (Host wird nur zur Wahl des Rahmens gebraucht; ein Schalter `--staging` reicht: Entscheidung: `--staging` statt `--ziel` für diese drei).
- **Runner:** wie TF2, aber Sitzung mit Ziel `staging`: MCP-Auftrag `{…, "ziel": {"art": "staging", "host": <host>}}`; Nutzernachricht nennt das Ziel nur als „die freigegebene Staging-Umgebung“ (Host nie an das Modell; Pfade relativ), Zugänge aus der Erlaubtliste im Datenblock (sie gehen damit an Anthropic, wie Seed-Zugänge in TF2), Maskierpaare = `--env`-Werte der Rolle **plus** Zugangswerte der Erlaubtliste **plus** der Host selbst (`<ZIEL>`), damit Belege beides nie im Klartext enthalten (TF3-D5).
- **Prompt:** `references/pentest-agent.md` bekommt Platzhalter `{ziel_text}` und `{reset_text}`: Docker → bisheriger Wortlaut („isolierte lokale Testinstanz … wird zurückgesetzt“); Staging → „freigegebene Staging-Umgebung mit ausschließlich synthetischen Testdaten; keine Last- oder DoS-Tests; Änderungen bleiben bestehen, also keine Daten löschen“. SSRF-Regel unverändert.
- Belege unter `<ausgabe>/<basisname>-dynamisch/pentest-staging/` (gleiche Dateinamen).
- **Hinweise:** Zählhinweis „Pentest-Agent: <n> Kandidaten, <r> Requests (Staging-Umgebung)“; Vorprüfungs-Hinweise mit Präfix „Pentest-Agent (Staging) entfällt: …“ (Erlaubtliste fehlt/ungültig/Rechte, Ziel abgelaufen, Ziel nicht freigegeben, Staging-Umgebung nicht erreichbar). Kein Hinweis nennt den Host.

### 4.4 MCP-Server mit Ziel

- `pentest_mcp.py`: Auftragsschlüssel `ziel` (Pflicht; `{"art": "docker"}` oder `{"art": "staging", "host": …}`), `rolle` bleibt `p1` für Docker, bei Staging unbenutzt. `anfrage` ruft bei Staging `poc.py staging-anfrage --lauf <id> --host <host> …` in derselben Gruppe, mit derselben Allowlist-Umgebung, Frist 210 s; Werkzeugschema unverändert (kein Zielfeld: das Modell kann das Ziel nicht wählen). Netzregel-Erkennung (`_ziel_verstoss`) gilt unverändert für Pfad/Header/Body; der Host selbst wird vor der Prüfung nicht verlangt (das Modell kennt ihn nicht).
- Protokoll `agent.anfragen.jsonl` unverändert (Pfad maskiert inkl. Host und Zugängen).

### 4.5 Aufräumen, Auflisten

`RUNNER_ORDNER` um `pentest-staging` (Anzeige „Pentest-Runner (Staging)“). `aufraeumen` entfernt Staging-Container über das Namensmuster `security-audit-<lauf>-staging-*` (bestehendes Muster `security-audit-<lauf>(-…)?`). `staging-takt` liegt im Zustandsordner.

### 4.6 Bericht und Kundenbericht

- `QUELLEN["pentest-agent-staging"] = "Pentest-Agent (Staging)"`; Schema 1 bis 3 verschiedene Werte. `references/bericht-format.md` angepasst.
- Befunde aus Staging-Kandidaten: `quelle` ⊇ `["pentest-agent-staging"]`. Prüfer prüfen gegen `p1`; bestätigen sie, ist der Beleg aus Docker (TF3-D7); sonst `unbestätigt` mit Vermerk „nur auf Staging beobachtet“ in `beschreibung` (Code-Pfad aus der Zuordnung). Nie ein Prüfer-Request an Staging (Prüfer kennen weder Host noch Staging).
- Kundenbericht: Zählhinweis-Regex erkennt beide Formen (`(Docker-Instanz|Staging-Umgebung)`); bei Staging-Zählhinweis mit r ≥ 1 zusätzlicher fester Satz: „Zusätzlich hat der KI-Angreifer-Agent eine freigegebene Staging-Umgebung mit synthetischen Testdaten untersucht; Beobachtungen dort wurden ausschließlich in der isolierten Testinstanz nachgeprüft.“ Anthropic-Satz bei jedem Zählhinweis. Methodensatz („Nachweise … isolierte Testumgebung“) bleibt wahr. Vorprüfungshinweise des Staging-Laufs schränken den Bericht nicht ein.
- Statistik: eigene Zeile `--rolle "Pentest-Agent Staging"`; `--kopf` ohne Host.

### 4.7 SKILL.md und Texte

- Argument `ziel=<host>` (nur mit `dynamisch` wirksam; ohne `dynamisch` Hinweis „ziel= ignoriert (ohne dynamisch)“). Grundregel 3: Staging erreicht nur der Pentest-Agent über `poc.py staging-anfrage`; die Hauptsession und die Prüfer rufen `staging-anfrage` nie selbst auf und nennen den Host nirgends außer im `--ziel`-Argument.
- Schritt 4b: nach dem Docker-Lauf (und dessen `kandidaten`/`neustart`) mit `ziel=` ein zweiter Durchgang `pentest.py starten … --ziel <host>`, `warten --staging`, `kandidaten --staging`; Exit 2 (`ziel-nicht-freigegeben`) und Exit 3 sind kein Abbruch (Hinweis, weiter). Zuordnung wie TF2 mit `quelle: ["pentest-agent-staging"]`; Dedup mit Docker-/Reviewer-Befunden vereinigt `quelle`.
- `references/dynamisch.md`: Abschnitt „Staging-Ziel“ (Erlaubtliste-Format, Gründe, Exit-Codes, Hinweise, Grenzen: Staging-Daten gehen an Anthropic, Weiterleitungen nicht verfolgt, 2 Requests/s, kein Beleg).
- README: Zeile und Ops-Hinweis (Erlaubtliste anlegen, Rechte 600).

## 5. Abnahmekriterien (DoD)

| ID | Nachweis | Kriterium | Umsetzung |
|---|---|---|---|
| TF3-D1 | [Test] | `ziel=` außerhalb der Liste → Exit 2, lokaler Test-Server sieht keinen Zugriff | § 4.2, 4.3 |
| TF3-D2 | [Test] | Liste fehlt/kaputt/abgelaufen → Staging-Teil endet mit Meldung, Docker-Teil läuft weiter | § 4.1–4.3 |
| TF3-D3 | [Test] | Redirect auf anderen Host nicht verfolgt; Pfad mit Schema/Host abgelehnt | § 4.2 |
| TF3-D4 | [Test] | 10 Requests in schneller Folge ≥ 4,5 s | § 4.2 |
| TF3-D5 | [Test] | Zugänge im Agentenprotokoll nur maskiert; Host in keinem Kundenfeld | § 4.3, 4.6 |
| TF3-D6 | [Code] | `ERLAUBTE_HOSTS`, `anfrage.mjs`, Netzregel bisheriger Befehle unverändert; ohne `ziel=` kein Staging-Request | § 3, 4.7 |
| TF3-D7 | [Code] | Befund aus Staging-Kandidat nur `bestätigt` mit Docker-Beleg | § 4.6 |
| TF3-D8 | [Durchklick] | Nikolaus trägt Staging ein und lässt `/security-audit dynamisch ziel=<host>` laufen | PR-Checkliste |
| TF3-D9 | [Ops] | Erlaubtliste angelegt, Rechte 600 | PR-Checkliste |

## 6. Entscheidungen und Annahmen

- **Zweiter Lauf statt Zielwahl durch das Modell** (Ansatz 1): Das Modell kann das Ziel nicht wählen; eine Injection auf Docker kann den Agenten nicht nach Staging lenken.
- **Host nie an das Modell:** Der Agent braucht nur Pfade; der Host bleibt im MCP-Auftrag und wird überall maskiert.
- **Zugänge aus der Erlaubtliste gehen an Anthropic** (wie Seed-Zugänge in TF2), sind aber in allen Belegen maskiert; Feature-File verlangt nur Maskierung im Protokoll.
- **Rechteprüfung der Erlaubtliste (`0o077`)**: Feature-File Ops verlangt Rechte 600; eine lesbare Liste mit Zugängen wäre selbst ein Leck.
- **Host-Regeln (keine privaten/Loopback-IP-Literale, kein `metadata`)**: zusätzliche Schutzschicht gegen Fehleinträge.
- **`--pull missing` für `node:22-slim`**: Docker Hub für Base-Images ist im ursprünglichen Feature-File erlaubt.
- **Rate-Limit über eine gehaltene Sperre**: prozessübergreifend korrekt ohne Wanduhrvergleich.
- **`warten`/`stoppen`/`kandidaten` mit `--staging`** statt `--ziel`: der Host muss dort nicht erneut genannt werden.
- **Kein Eval-Lauf** (Budget 0, Feature-File): alles über Unit-Tests mit lokalem Test-Server und Fake-`docker`; der Client wird mit Node auf dem Host gegen `127.0.0.1` getestet (Skill-Code, kein Kundencode).

## 7. Offene Review-Punkte

(nach den Reviews)
