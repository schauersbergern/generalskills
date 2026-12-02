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

### 4.8 Nachträge aus Spec-Review R1 (gehen § 3–4.7 vor)

1. **Kein `poc.py`-Unterbefehl, sondern eigenes Skript mit Abstammungsprüfung (R1-B1):** Der Staging-Client heißt `scripts/staging.py anfrage …` (kein Session-Bash-Recht deckt ihn: die Eval-Regel `poc.py *` greift nicht; SKILL.md nennt ihn nie als Aufrufzeile). Er läuft nur, wenn (a) `<zustand>/pentest-staging/runner.lock` gehalten wird (lebender Runner), (b) `start.json` dort genau diesen Host nennt, (c) der Aufrufer über die PPID-Kette vom Runner abstammt (PID **und** Startzeit von `runner.pid` abgeglichen, höchstens 6 Ebenen: Runner → claude → MCP-Server → staging.py). Sonst Exit 2 „nicht im Staging-Lauf“ ohne Request. Die Probe von `starten` ist eine interne Funktion von `pentest.py` unter der Sperre (keine Abstammungsprüfung nötig, gleicher Prozess). Abweichung vom Ist-Text des Feature-Files („neues Unterkommando“): Sicherheitsgrund, kein „Entschieden“-Punkt. Netzregel/`test_skill_text`: Ein Session-Bash-Befehl mit `staging.py` ist ein Verstoß (Eval `pruefe_netz` und Vertragstest).
2. **Zugänge nie an das Modell (R1-W1):** Der Datenblock der Nutzernachricht nennt Zugänge nur als Platzhalter `<ZUGANG:name>` (mit `header_name`); der MCP-Server ersetzt Platzhalter in Header-Werten vor dem Client-Aufruf durch die Werte aus dem MCP-Auftrag. Damit stehen die Werte weder im Stream noch in Kandidaten. Zusätzlich maskiert der Runner `agent.stream.jsonl` und die Kandidatendatei beim Schreiben mit derselben `Maskierung` (Host + Zugänge + `--env`), und das Aufrufprotokoll ebenso. Gilt nur für Staging; TF2-Docker bleibt unverändert.
3. **Kein Host-Mount (R1-W2):** Das Client-Skript geht als `node --input-type=module -e <inhalt>` in den Container (Inhalt aus `docker/staging-anfrage.mjs` gelesen, Body weiter per stdin). `poc.py:8`/`test_poc.py:1876-1881` bleiben gültig.
4. **Standardport (R1-W3):** Der Client vergleicht den effektiven Port (`url.port || (schema == "https" ? 443 : 80)`). Test mit 443/80.
5. **Staging-Modus schreibt nur mit Freigabe, keine SSRF-Ziele (R1-W4):** Eintragsfeld `schreibend` (Standard `false`): ohne Freigabe nur GET, HEAD, OPTIONS (andere Methoden → Werkzeugfehler, zählt nicht). Im Staging-Modus ist **jede** Host-Angabe in Pfad, Header oder Body (auch `app`, `db`, `localhost`, Loopback, `{"host": …}`-Felder nach Erkennungsregel, E-Mail-Adressen außer `@example.invalid`) ein Werkzeugfehler. Header `Host`, `X-Forwarded-Host`, `X-Forwarded-For`, `Forwarded`, `X-Original-URL`, `X-Rewrite-URL` werden abgelehnt. Prompt (Staging-Text): keine Mails, Webhooks, Zahlungen; E-Mail-Adressen nur `@example.invalid`; keine Daten löschen.
6. **Kundenbericht getrennt (R1-W5):** Zwei Regexe (Docker/Staging). Der Docker-Satz nur bei Docker-Zählhinweis mit r ≥ 1; der Staging-Satz nur bei Staging-Zählhinweis mit r ≥ 1. Der Staging-Lauf startet nur, wenn `p1` läuft (`rolle-p1.json` + Probe wie TF2); sonst Exit 3 `keine-instanz` mit Hinweis „Pentest-Agent (Staging) entfällt: keine Docker-Instanz zum Nachprüfen“.
7. **Status von Staging-Befunden (R1-W6):**

| Lage | Status |
|---|---|
| Staging-Kandidat ohne Route | `verdacht`, `beschreibung` mit „nur auf Staging beobachtet“ |
| mit Route, Prüfer bestätigt in Docker | `bestätigt` (Beleg aus Docker) |
| mit Route, Prüfer widerlegt oder nicht nachstellbar, `quelle` nur `pentest-agent-staging` | `unbestätigt` mit Vermerk „nur auf Staging beobachtet“ (nie „Verworfen“), `code_pfad` aus der Zuordnung |
| mit Route, gemischte `quelle` (auch Reviewer/Docker-Agent) | Prüferurteil wie bisher; wird es „verworfen“, steht der Vermerk „auf Staging beobachtet“ in `grund` |

8. **Host nie im Bericht — mit Mechanismus (R1-W7):** `bericht.py rendern` und `kundenbericht.py erstellen` lesen die Hosts der Erlaubtliste (falls lesbar; fehlt sie, keine Prüfung) und lehnen jedes Befund- und Kundenfeld sowie jeden Hinweis ab, der einen davon enthält (Groß-/Kleinschreibung egal): Schemafehler „Staging-Host im Bericht“ ohne Wert, Exit 2 bzw. Kundenbericht-Kategorie `inhalt`. Testbar.
9. **Kleinere Festlegungen (R1-Klein):**
   - Host und Zugangswerte unter 6 Zeichen → `starten` Exit 3 `maskierung`; Host wird ohne Beachtung der Schreibweise maskiert.
   - `SECURITY_AUDIT_ZIELE` entfällt; Tests setzen `HOME` (wie `test_poc.py:86-93`).
   - Tests: End-zu-End mit Fake-`docker` prüft „kein `docker run`“ bei abgelehntem Ziel (TF3-D1); Redirect- und Pfadtests laufen mit Node auf dem Host gegen 127.0.0.1 über eine Testnaht des Clients, die die Host-Regeln für den Test lockert (`--test-loopback`, nur vom Testcode gesetzt, nie von `staging.py`).
   - Rate-Limit: Sperrdatei je Host-Hash im Temp-Ordner (`<tmp>/security-audit-staging-<sha256(host)[:16]>.takt`), `flock` mit Frist 30 s, 0,5 s schlafen **unter** der Sperre, freigeben, dann Request. Gilt prozess- und laufübergreifend je Host.
   - `node:22-slim` per explizitem `docker pull` mit `PULL_TIMEOUT` in `starten` (Probe), danach `--pull never`; Container mit `--user node`.
   - `ziele.py` lehnt alle IP-Literale ab (auch `2130706433`, `0x7f.1`, `127.1`), einstufige Namen, `.local`, `.lan`, `.home.arpa`, `.internal`, `metadata`; DNS-Antworten auf private IPs bleiben ungeprüft (Grenze in `dynamisch.md`).
   - Alle Staging-Hinweise mit Präfix „Pentest-Agent (Staging)“; Zählhinweis „Pentest-Agent (Staging): <n> Kandidaten, <r> Requests“.
   - `pentest_mcp.py`: eigene Fehlertexte je Exit-Code im Staging-Modus; Exit 3 des Clients mitten im Lauf (Eintrag abgelaufen) beendet die Sitzung (Runner erkennt es im Protokoll, Kategorie `ziel-abgelaufen`).
   - Reihenfolge in `starten --ziel`: Erlaubtliste zuerst (vor `claude`), damit TF3-D1 unabhängig von der CLI ist. Kategorie `ziel-nicht-freigegeben` (Exit 2) unterscheidet sich von `argumente`/`auftrag` nur über die Kategoriezeile; SKILL.md trennt danach.
   - Body-Grenze: Request-Body ≤ 64 KiB (wie TF2), Antwort-Body ≤ 4096 Bytes. Client-Pfadregel = `poc._typ_pfad` plus: kein `://` irgendwo, kein `@`.
   - Kategorie `ziele-rechte` für Rechteverstoß.
   - `warten`/`stoppen`/`kandidaten` nehmen `--staging` (entschieden).
   - Zugänge der Erlaubtliste **ersetzen** im Staging-Lauf die Seed-Zugänge des Auftrags.
   - TLS: keine eigene CA; `NODE_TLS_REJECT_UNAUTHORIZED` und `NODE_EXTRA_CA_CERTS` werden nie in den Container gereicht; interne CA → `keine-instanz` (Grenze in `dynamisch.md`).
   - Erlaubte TF2-Teständerungen (abschließend): `test_pentest_mcp.py` (Auftragsschlüssel `ziel`), `test_pentest.py` (Rahmen-Parameter, `--ziel`/`--staging`), `test_pentest_runner.py` (Sitzung mit Ziel), `test_bericht.py`/`test_kundenbericht.py` (dritte `quelle`, getrennte Regexe), `test_skill_text.py` (Verträge), `test_poc.py` (`RUNNER_ORDNER`). Alle übrigen TF1/TF2-Tests unverändert grün.
   - Protokoll: der Ordner `pentest-staging/` ist das Ziel; `agent.anfragen.jsonl` bekommt kein Zielfeld (TF3-D8 prüft Nikolaus über den Ordner).
   - Token: gemeinsamer Teil `agent` 1,5 Mio.; der Docker-Lauf darf höchstens 1,0 Mio. davon nutzen, wenn `ziel=` gesetzt ist (`--reserve-staging` intern), damit 0,5 Mio. für Staging bleiben. Grenze in `dynamisch.md`.

### 4.9 Nachträge aus Spec-Review R2 (gehen allem Vorherigen vor, auch § 2 und § 6)

1. **`staging.py` ist eine reine Bibliothek, kein CLI (R2-W7, ersetzt § 4.8 Nr. 1):** `scripts/staging.py` hat keinen `__main__`-Einstieg; `pentest_mcp.py` (im MCP-Server-Prozess) und die Probe in `pentest.py starten` rufen `staging.anfrage(…)` im eigenen Prozess auf. Damit gibt es keinen Aufrufweg für die Session; die PPID-Abstammungsprüfung entfällt. Bedrohungsmodell (ehrlich, in `dynamisch.md`): Die Grenze gegen eine manipulierte Hauptsession sind deren Rechte (Eval: keine Regel für Netzwerkwerkzeuge); der Skill verhindert, dass ein **Skript-Aufruf** der Session Staging erreicht, und verhindert durch die Erlaubtliste, dass der Agent fremde Hosts erreicht. Session-Bash-Befehle mit `staging` bleiben ein Netzregel-Verstoß (Eval).
2. **Client-Übergabe per stdin (R2-B1, ersetzt Argumente in § 4.2):** `docker run -i … node:22-slim@sha256:<digest> node --input-type=module -e <inhalt von docker/staging-anfrage.mjs>` ohne weitere Argumente; Schema, Host, Port, Methode, Pfad, Header und Body gehen als ein JSON-Objekt über stdin (Host und Zugänge nie in argv, nie in `ps`). Pflichttest: genau die argv, die `staging.py` baut (ohne das Präfix bis einschließlich Image), läuft mit Host-Node gegen einen lokalen Test-Server (Fake-`docker` startet per `execvp` echtes Node, Muster `test_poc.py:3459-3462`); die Loopback-Lockerung kommt dabei über die Umgebungsvariable `SECURITY_AUDIT_STAGING_TEST_LOOPBACK=1`, die `staging.py` nie an `docker run` weitergibt (Test dafür). Digest von `node:22-slim` wird in `staging.py` als Konstante festgelegt (Plan-Phase misst ihn ohne Netz aus dem lokalen Image oder lässt ihn offen mit `--pull never` + Hinweis bei fehlendem Image).
3. **SSRF im Staging-Modus ausgeschlossen (R2-W1):** Der Staging-Prompt verbietet SSRF-Tests ganz (kein Abruf fremder Adressen über die App). `staging.py`/`pentest_mcp.py` lehnen im Staging-Modus jeden Wert in Pfad/Query/Header/Body ab, der wie ein Netzziel aussieht: IPv4 in jeder Schreibweise (Punkt, Dezimal-Ganzzahl, Hex, Oktal, Kurzform), IPv6-Literale, `host:port`, jeder FQDN-artige Token (`[a-z0-9-]+(\.[a-z0-9-]+)+\.[a-z]{2,}`) außer dem Staging-Host selbst (der dem Modell ohnehin unbekannt ist) und `example.invalid`, URLs jeder Art. Die Regel ist Erkennung; Grenze in `dynamisch.md` (Staging hat kein internes Netz; ein dennoch gefundener SSRF-Weg kann in die Kundeninfrastruktur reichen).
4. **Methoden-Override gesperrt (R2-W2):** Ohne `schreibend` werden zusätzlich Header `X-HTTP-Method-Override`, `X-HTTP-Method`, `X-Method-Override` und Parameter `_method`/`__method` (Query, Body) abgelehnt; „GET mit Seiteneffekt“ ist Grenze in `dynamisch.md`.
5. **Platzhalter gebunden (R2-W3):** `<ZUGANG:name>` wird nur im Header mit genau dem `header_name` dieses Zugangs ersetzt (Groß-/Kleinschreibung egal); anderswo (andere Header, Pfad, Body) → Werkzeugfehler. Reihenfolge: erst alle Prüfungen (Netzregel, Override, Methoden), dann ersetzen. Antworten maskieren Zugangswerte als `<ZUGANG:name>` (zusätzlich zu den bisherigen Formen auch Base64 der Werte).
6. **Synthetische Maskennamen (R2-W4):** Maskierpaare für Zugänge heißen `ZUGANG_1` … (bestehen `poc.ENV_NAME_RE`), der Host `ZIEL`; die Anzeige im Datenblock bleibt `<ZUGANG:name>`.
7. **Host-Prüfung nur bei Staging-Bericht (R2-W5, ersetzt § 4.8 Nr. 8 teilweise):** `rendern`/`erstellen` prüfen gegen die Hosts der Erlaubtliste nur, wenn der Bericht eine `quelle` `pentest-agent-staging` oder einen Staging-Zählhinweis enthält. Tests setzen `HOME` auf ein Temp-Verzeichnis.
8. **Gesamtbudget für `starten --ziel` (R2-W6):** 540 s; jeder Schritt (Anmeldung, p1-Probe, Pull, Staging-Probe, Docker-Version) bekommt den Rest; Ablauf → Exit 3 `zeitgrenze-start` mit Hinweis.
9. **Andockpunkte ergänzt (R2-W8):** `laufrahmen.py` (Schema von `start.json` bekommt optional `ziel_art`; Runner-Einstieg mit Ziel), `pentest.py` (Argumente `--ziel`/`--staging`, `RAHMEN` je Ziel, `pentest_ordner`/`beleg_ordner` je Ziel), `replay_kind.py:317` (Stream-Maskierung als optionaler Parameter der Sitzung, Standard aus → TF1/TF2 unverändert), `pentest_mcp.py:552` (Kandidatendatei im Staging-Modus maskiert). Erlaubte Teständerungen zusätzlich: `test_laufrahmen.py`, `test_replay_kind.py` (nur neue Fälle; bestehende unverändert grün).
10. **Kleinere Festlegungen (R2-Klein):**
    - Eigene Kategorie `keine-instanz-staging` mit eigenem Hinweis; `keine-instanz` bleibt für p1.
    - Client-Exit-Codes: 0 Antwort, 1 Fehler/Zeit, 2 ungültig, 4 Ziel abgelaufen/entzogen (Liste beim Aufruf erneut geprüft), 5 Docker; mitten im Lauf beendet Exit 4 die Sitzung → `warten` Exit 4 Kategorie `ziel-abgelaufen`.
    - Prompt-Varianten für Staging: Netz („freigegebene Staging-Umgebung, nicht isoliert“), Platzhalter-Nutzung, ändernde Anfragen nur bei `schreibend`.
    - Token-Reserve: `start.json` des Docker-Laufs trägt `reserve_agent: 500000`, wenn `ziel=` gesetzt ist; `replay_budget.Budget` bekommt einen optionalen Parameter `reserve`, der `rest()` entsprechend kürzt.
    - TF3-D8 prüfbar: `agent.anfragen.jsonl` im Staging-Lauf mit festem Feld `ziel: "staging"` und `host_ok: true` (vom Client bestätigt, Host selbst nicht).
    - Takt-Datei: `O_NOFOLLOW`, Besitzerprüfung, Rechte 0600; auch die Probe nimmt den Takt.
    - Tests mit „falschem Runner“ nutzen eigene Hilfsprozesse, nie die PID von pytest.
    - Kundensatz Staging ohne Rückbezug: „Zusätzlich hat ein KI-Angreifer-Agent (Claude Sonnet 5.5) eine freigegebene Staging-Umgebung mit synthetischen Testdaten untersucht; Beobachtungen dort wurden ausschließlich in der isolierten Testinstanz nachgeprüft.“
    - Vermerk „nur auf Staging beobachtet (Stand der Staging-Umgebung kann vom geprüften Commit abweichen)“; Grenze in `dynamisch.md`.
    - `ziele.py` lehnt zusätzlich `.localhost` und Hosts mit Punkt am Ende ab; optionales Feld `repo` je Eintrag (gesetzt → nur für Audits dieses Repos, Vergleich mit `kontext.repo`).
    - Hinweis „Pentest-Agent (Staging): Kandidaten ohne Route in pentest-staging/kandidaten.jsonl“ (fester Text, ohne Inhalt), wenn es Kandidaten mit `route: null` gibt.
    - SKILL.md: bei `ziel-nicht-freigegeben` kein zweiter Versuch, keine Host-Variante.
    - § 2 und § 6 sind durch § 4.8/4.9 überholt, wo sie widersprechen (CLI-Unterbefehl, Zugänge an Anthropic, `--pull missing`).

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

R1 (opus-xhigh): 1 Blocker, 7 Wichtig, 19 Klein; alle angenommen (§ 4.8). Abweichung vom Ist-Text des Feature-Files: eigenes Skript `staging.py` statt `poc.py`-Unterbefehl (Sicherheit, R1-B1). R2 (opus-xhigh, frisch): 1 Blocker, 8 Wichtig, 18 Klein; alle angenommen (§ 4.9; `staging.py` wird reine Bibliothek ohne CLI).
