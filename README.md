# nikskills

Sammlung lokaler Skills fuer agentische Coding- und Content-Workflows.
Jeder Skill liegt in einem eigenen Verzeichnis mit einer `SKILL.md` als
Einstiegspunkt und optionalen Referenzen oder Scripts.

Der aktuelle Stand des Repos umfasst zehn produktiv nutzbare Skills, den F&E-Skill `architektur-rat` (in keinen Workflow eingebunden) plus drei Agent-Definitionen:

| Skill | Zweck | Wichtige Dateien |
|---|---|---|
| `gpt-image-skill` | Generiert Bilder ueber OpenAI `gpt-image-*` und speichert das Ergebnis als PNG | `gpt-image-skill/SKILL.md`, `gpt-image-skill/generate_image.js` |
| `seo-ecommerce-pdp` | Erstellt SEO- und GEO-optimierte E-Commerce Product Detail Pages (HTML + JSON-LD) oder bewertet bestehende Produktseiten mit Score 0-100 | `seo-ecommerce-pdp/SKILL.md`, `seo-ecommerce-pdp/references/pdp-regelwerk.md`, `seo-ecommerce-pdp/scripts/analyze_pdp.py`, `seo-ecommerce-pdp/templates/*` |
| `seo-geo-writer` | Erstellt oder optimiert SEO- und GEO-orientierte Blogartikel mit fester Recherche- und Strukturvorgabe | `seo-geo-writer/SKILL.md`, `seo-geo-writer/references/regelwerk.md` |
| `seo-page-review` | Auditiert eine einzelne URL und vergibt einen gewichteten Score (50% SEO + 50% GEO) mit priorisierten Befunden und Empfehlungen | `seo-page-review/SKILL.md`, `seo-page-review/references/checkliste.md`, `seo-page-review/scripts/analyze_page.py` |
| `viral-post-wizard` | Erstellt LinkedIn-Posts im Stil von Nikolaus Schausberger auf Basis fester Schreibregeln | `viral-post-wizard/SKILL.md`, `viral-post-wizard/references/*` |
| `pr-review-loop` | Reviewer-Thread: startet ohne Fixer-Namen sofort je PR einen eigenen Fixer, prueft Runde 1 mit 1–3 Opus-Reviewern je nach PR-Art (Doku/Ops 1, Code klein 1, Code 2, Code mit Risiko 3 inkl. Tests-Fokus; PRs aus `auto-feature` eine Stufe flacher, ohne Tests-Fokus), Fixer auf Sonnet/high, eigene Test-DB je mutierendem Reviewer, reproduziert Befunde, liefert P1/P2/P3-Liste an den Fixer-Thread, re-reviewt nur das Delta mit einem `sonnet-high` (kleine, Doku- und P3-Deltas selbst, Merges nur per `--remerge-diff`), zweiter P2 an derselben Heuristik geht als Entscheidung an den User, Runde 3+ nur nach P1/P2, ohne `runden=<n>` bis sauber oder Stillstand; Agent-Statistik unter `~/.claude/agent-stats/` inkl. Thread-Tokens per Skript; aendert nie Code, merged nie | `pr-review-loop/SKILL.md` |
| `fix-findings` | Fixer-Thread (Effort high, von `pr-review-loop` mit Sonnet gestartet): prueft eingefuegte Review-Befunde, setzt angenommene per Test → Fix → Commit um, vor dem Push nur Typecheck und abhaengige Tests (ganze Suite in der CI, ohne CI einmal vor dem Push), pusht, liefert Entscheidungstabelle; Merge/Deploy nur auf Befehlswort; nimmt auch die Befundliste aus `security-audit` ohne PR an (eigener Worktree vom geprueften SHA, Push des Branches ausser bei oeffentlichen Repos, PR-Link, kein PR) | `fix-findings/SKILL.md` |
| `auto-feature` | Autonomer Feature-Workflow aus einem Feature-File ohne Zwischenhalt: Spec (Opus 5.5) → Opus-Review max. 2 → Plan (Opus 5.5) → Opus-Review max. 2 → Sonnet-5.5-Umsetzung → Haertung → Abnahme (nur bei `[Abnahme]`-Punkten: frischer `sonnet-high` an der laufenden App) → PRs → harter Stopp (HITL); Stand-Datei je Lauf, damit eine fruehe Kompaktierung der Hauptsession nichts verliert, kurze Subagent-Berichte; Spec-/Plan-Reviews mit `opus-high`, Implementierungen, Task-Reviews und Re-Reviews mit `sonnet-high`, `sonnet-xhigh` bei Sperren, Migrationen, Zustandsautomaten (Task-Review: Sperren, Migrationen) und fuer Haertung, Design-Pass und die Fixer nach Haertung und Abnahme (Ergebnis der Messphasen bis 2026-12-09, Stand per `summarize-all`); ganze Suite einmal je TF; Agent-Statistik Pflicht (Format gilt fuer alle Skills, Skript `scripts/agent-stats.py` fuer Eintrag (einmal je TF per `import` aus den Subagent-Transkripten, Urteile per `bewerte`), Auswertung (auch je Skill-Stand, ueber `--repos` auch der Laeufe in den Repos, mit Stand der Messphasen und dem Block „Selbstbewertung“ der Hauptsession aus `summarize-all`), Thread-Tokens aus Transkripten, Testverhaeltnis der `auto-feature`-PRs aus den PR-Bodies per `tests-im-diff`, Spalten `gekoppelt` und `frueher` und den Stempel `Skills: generalskills@<sha>` im Kopf jeder Statistik; `agent-stats.py typ` liefert Agent-Typ, Modell und Rollen-Namen je Aufruf); PR-Pruefung per Skript (`scripts/pr-check.py`: Binaer-Check, Zaehlung „Tests im Diff“, Body-Pruefung; der Hook `NS-PR` ruft sie vor `gh pr create` auf, `NS-BRANCH` sperrt Branch-Namen mit „-f“); kein PR-Review-Loop, kein Merge; Format des Feature-Files mit DoD-IDs und Nachweis-Art in `references/feature-file.md` | `auto-feature/SKILL.md`, `auto-feature/references/feature-file.md`, `auto-feature/scripts/agent-stats.py`, `auto-feature/scripts/pr-check.py` |
| `feature-file` | Macht aus Kundenwunsch, Call-Notiz oder Idee ein Feature-File fuer `auto-feature`: Ist-Stand im Code zuerst, Interview nur fuer Entscheidungen von User oder Kunde, Recherche nur als Default mit Quelle, Builder-Check durch einen frischen `opus-xhigh`, Freigabe-Zeile erst nach OK | `feature-file/SKILL.md` |
| `security-audit` | Auditiert ganze Node/TS-Repos auf ausnutzbare Luecken: Karte der Angriffsflaeche, bis zu 6 Opus-Reviewer, 2 Pruefer, die jeden P1/P2 widerlegen oder per Docker-PoC im internen Netz belegen; dazu Abhaengigkeiten (osv-scanner, CISA KEV, Erreichbarkeit im Code), Lieferkette (Lockfile, `npm install` statt `npm ci`, offene Install-Skripte) und Secrets in der Git-Historie (gitleaks, Arbeitskopie vor dem Lesen geschwaerzt, Werte nie im Bericht); KI- und Agenten-Apps: Erkennung ueber `package.json` (`ki.py`), eigene Pruefpunkte K1 bis K7 (fremde Inhalte steuern Agenten, Tools mit Wirkung, Modellausgabe in Senken, Geheimnisse im Prompt), belegt per Modell-Mock im internen Docker-Netz, nie gegen eine echte Modell-API; einzige Ausnahme ist der Schalter `dynamisch`: dann spielt `replay.py` den Mitschnitt jedes bestaetigten K1-, K2- und K4-Befunds dreimal gegen Claude Sonnet 5.5 ein (ueber die `claude`-CLI mit dem Abo des Users, als Zusatzbeleg am Befund) und `pentest.py` laesst einen Pentest-Agenten (Claude Sonnet 5.5, die Docker-Instanz und mit `ziel=<host>` zusaetzlich ein von dir in `~/.claude/security-audit/ziele.json` freigegebener Staging-Klon, Funde als Kandidaten mit `quelle` im Bericht, Belege nur aus Docker, der Host nirgends im Bericht) angreifen; Bericht ausserhalb des Repos unter `~/.claude/security-reviews/<repo>/`, Befundliste fuer `/fix-findings` (Eingang ohne PR ab TF5); dazu ein Kundenbericht (Markdown und PDF, Sie-Form, Kundenstufen, Risiko und Massnahme je Befund, ohne Exploit-Details; Kopf mit dem Projektnamen aus `projekt=`); aendert das Repo nie | `security-audit/SKILL.md`, `security-audit/references/*`, `security-audit/scripts/bericht.py`, `security-audit/scripts/poc.py`, `security-audit/scripts/netzregel.py`, `security-audit/scripts/gitkopie.py`, `security-audit/scripts/lieferkette.py`, `security-audit/scripts/ki.py`, `security-audit/scripts/replay.py`, `security-audit/scripts/pentest.py`, `security-audit/scripts/laufrahmen.py`, `security-audit/scripts/prozess.py`, `security-audit/scripts/ziele.py`, `security-audit/scripts/staging.py`, `security-audit/scripts/kundenbericht.py`, `security-audit/scripts/kundenbericht.html5`, `security-audit/docker/llm-mock.mjs`, `security-audit/docker/staging-anfrage.mjs`, `security-audit/evals/run_eval.py` |
| `architektur-rat` | **Forschung und Entwicklung, in keinen Workflow eingebunden, nur auf ausdruecklichen Wunsch.** Zwei unabhaengige `sonnet-high`-Voten (Pragmatiker, Risiko) zu einer offenen, schwer umkehrbaren Code-/Betriebsentscheidung; Hauptsession entscheidet und dokumentiert beide Voten. Test 2026-11-09: keine bessere Entscheidung als ohne Rat, ~360k Sonnet-Input-Aequivalent je Runde; per `ln -sfn ~/Projects/skillz/nikskills/architektur-rat ~/.claude/skills/architektur-rat` verlinkt (nicht Teil der Standard-Installation unten); er startet nur, wenn der User ausdruecklich einen Architektur-Rat verlangt, nie aus einem anderen Skill; entfernen mit `unlink ~/.claude/skills/architektur-rat` | `architektur-rat/SKILL.md` |
| `agents/opus-xhigh`, `agents/opus-high`, `agents/sonnet-xhigh`, `agents/sonnet-high` | Subagent-Definitionen mit `effort: xhigh` fuer Reviews bzw. Umsetzung, genutzt von `pr-review-loop`, `auto-feature`, `feature-file` (Builder-Check) und `security-audit` (Reviewer und Pruefer); `sonnet-high` (`effort: high`) fuer die Delta-Reviews in `pr-review-loop`, die Abschlaege, die `agent-stats.py typ` in `auto-feature` nennt, und die Voten im F&E-Skill `architektur-rat`; `opus-high` (`effort: high`) fuer die Spec- und Plan-Reviews in `auto-feature` (Typ per `agent-stats.py typ`); alle vier tragen im Frontmatter Hooks (`auto-feature/hooks/`, Abschnitt „Hooks der Agent-Typen“) | `agents/*.md` |

## Repository-Struktur

```text
nikskills/
  README.md
  gpt-image-skill/
    SKILL.md
    generate_image.js
  seo-ecommerce-pdp/
    SKILL.md
    references/
      pdp-regelwerk.md
    scripts/
      analyze_pdp.py
    templates/
      pdp-snippet.html
      product-schema.jsonld
  seo-geo-writer/
    SKILL.md
    references/
      regelwerk.md
  seo-page-review/
    SKILL.md
    references/
      checkliste.md
    scripts/
      analyze_page.py
  viral-post-wizard/
    SKILL.md
    references/
      disallow_list.md
      ghostwriter_spickzettel.md
      viral_framework.md
      voiceprint.md
  pr-review-loop/
    SKILL.md
  fix-findings/
    SKILL.md
  auto-feature/
    SKILL.md
    evals/
      abnahme/
      einbahnstrassen/
      hooks/
        live_probe.py
        live_probe_audit.py
      testebenen/
    hooks/
      frontmatter.py
      hauptsession.py
      hookbasis.py
      hooktest_hilfe.py
      marke.py
      prpruefung.py
      shellzerlegung.py
      subagent.py
      test_*.py
    references/
      feature-file.md
    scripts/
      agent-stats.py
      pr-check.py
      test_agent_stats.py
  feature-file/
    SKILL.md
  security-audit/
    SKILL.md
    docker/
      Dockerfile.poc
      Dockerfile.poc.dockerignore
      anfrage.mjs
      llm-mock.mjs
      staging-anfrage.mjs
    evals/
      auswertung.py
      run_eval.py
      test_auswertung.py
      test_fixture.py
      expected/
      fixture-ki/
      fixture-web/
      sdk-vertrag/
      testdaten/
    references/
      agenten-briefings.md
      bericht-format.md
      dynamisch.md
      pentest-agent.md
      pruefpunkte-ki.md
      pruefpunkte-web.md
    scripts/
      bericht.py
      gitkopie.py
      ki.py
      kundenbericht.html5
      kundenbericht.py
      laufrahmen.py
      lieferkette.py
      netzregel.py
      pentest.py
      pentest_eingabe.py
      pentest_mcp.py
      pentest_runner.py
      poc.py
      prozess.py
      replay.py
      replay_backend.py
      replay_budget.py
      replay_eingabe.py
      replay_kind.py
      replay_mcp.py
      replay_runner.py
      staging.py
      ziele.py
      test_*.py
      testhilfe_*.py
  architektur-rat/
    SKILL.md
  agents/
    opus-xhigh.md
    opus-high.md
    sonnet-xhigh.md
    sonnet-high.md
```

## Skill-Details

### `gpt-image-skill`

Dieser Skill ist fuer Bildgenerierung mit der OpenAI Images API ausgelegt.
Er wird laut `SKILL.md` verwendet, wenn ein Nutzer ein Bild generieren,
zeichnen oder visualisieren lassen will.

**Workflow**
- Uebernimmt den Nutzerprompt und uebersetzt ihn bei Bedarf nach Englisch.
- Ruft `generate_image.js` mit Prompt, optionalem Modell und optionaler Bildgroesse auf.
- Speichert das Ergebnis als `/mnt/user-data/outputs/generated_image.png`.
- Praesentiert das Bild anschliessend im Chat.

**Technische Eckdaten**
- API: `POST /v1/images/generations`
- Standardmodell: `gpt-image-1`
- Weitere vorgesehene Modelle: `gpt-image-1.5`, `gpt-image-1-mini`
- Standardgroesse: `1024x1024`
- Alternative Groessen: `1536x1024`, `1024x1536`

**Voraussetzungen**
- `OPENAI_API_KEY` muss gesetzt sein
- Node.js muss verfuegbar sein
- Schreibzugriff auf `/mnt/user-data/outputs/`

**Beispiel**

```bash
node /home/claude/gpt-image-skill/generate_image.js \
  "A chrome banana floating in space, cyberpunk style, 8k"
```

### `seo-ecommerce-pdp`

Dieser Skill ist auf E-Commerce Product Detail Pages (PDP) spezialisiert. Er deckt
sowohl die klassische Suchsichtbarkeit (Google Shopping, organische Treffer, Rich
Results) als auch die Sichtbarkeit in KI-Systemen (ChatGPT, Gemini, Perplexity,
AI Overviews) ab.

**Zwei Betriebsmodi**
- Schreib-Modus: erstellt oder ueberarbeitet eine Produktseite und liefert ein
  fertiges HTML-Snippet plus JSON-LD Schema, einsetzbar in Shopify, WooCommerce,
  Shopware oder Custom Shops.
- Score-Modus: bewertet eine bestehende PDP per URL und gibt einen Score von
  0 bis 100 (50 Prozent SEO, 50 Prozent GEO) plus priorisierte Empfehlungen aus.

**Workflow Schreib-Modus**
- Laedt zuerst `references/pdp-regelwerk.md`.
- Sammelt Pflichtfelder (Name, Kategorie, Marke, Preis, Verfuegbarkeit, USPs)
  und optionale Score-Hebel (GTIN, MPN, SKU, Reviews, Versand, Rueckgabe etc.).
- Generiert Title, Meta, H1, Hero, USP-Bullets, Langtext, Spec-Tabelle,
  FAQs und Bilder-Spezifikation.
- Befuellt die Templates `templates/pdp-snippet.html` und
  `templates/product-schema.jsonld` und gibt copy-paste-fertigen Output aus.

**Workflow Score-Modus**
- Ruft `scripts/analyze_pdp.py <URL>` auf (Playwright/Chromium mit HTML-Fallback).
- Extrahiert Product-Schema, Preise, Reviews, Variants, Trust-Signale,
  Versand- und Rueckgabe-Hinweise, Bilder und prueft AI-Crawler-Zugriffe.
- Bewertet 12 Kategorien (6 SEO, 6 GEO) und liefert einen Score-Bericht mit
  priorisierten Befunden, Schema-Vorschlaegen und naechsten Schritten.

**Voraussetzungen**
- Python 3 fuer den Analyzer, Dependencies werden bei Bedarf selbst installiert
- Webzugriff fuer Modus B
- Im Schreib-Modus reicht reine Promptarbeit, optional mit Webrecherche fuer
  Wettbewerber-PDPs

**Wichtige Regeln aus dem Skill**
- Niemals Reviews, Ratings oder GTINs erfinden, fehlende Felder weglassen
- Keine Hersteller-Texte 1:1 uebernehmen
- Keine HowTo- oder FAQPage-Schemas als Rich-Result-Hebel verkaufen
- Keine generischen SEO-Floskeln, kein Keyword-Stuffing, keine Gedankenstriche
- Im Score-Modus keine Werte raten, was nicht messbar ist, klar als
  "nicht messbar" ausweisen

**Referenzen**
- `references/pdp-regelwerk.md`: Schreib-Regeln (Teil A), Bewertungsmatrix
  (Teil B), Plattform-Spezifika (Teil C)
- `templates/pdp-snippet.html`: HTML-Vorlage fuer Shopify, WooCommerce,
  Shopware und Custom Shops
- `templates/product-schema.jsonld`: JSON-LD Vorlage fuer Product Schema
- `scripts/analyze_pdp.py`: Headless-Chromium-Analyzer mit HTML-Fallback

### `seo-geo-writer`

Dieser Skill ist fuer lange Blogartikel gedacht, die gleichzeitig klassisch fuer
Suchmaschinen und zusaetzlich fuer KI-Systeme wie ChatGPT, Gemini, Perplexity
oder AI Overviews optimiert werden sollen.

**Workflow**
- Laedt immer zuerst `references/regelwerk.md`.
- Erkennt automatisch, ob ein bestehender Artikel optimiert, ein Thema
  recherchiert oder ein Keyword direkt ausgearbeitet werden soll.
- Fuehrt je nach Modus Webrecherche zu Suchintention, Top-Ergebnissen,
  aktuellen Daten und Content-Luecken durch.
- Erstellt den Artikel nach festen SEO- und GEO-Vorgaben inklusive Metadaten,
  TL;DR, H2-Struktur, FAQ, Quellen und Nachbereitung.
- Prueft den Output gegen eine explizite interne Checkliste.

**Eingabemodi**
- Bestehenden Artikel optimieren
- Recherche plus Artikel schreiben
- Keyword-basierten Artikel erstellen

**Wichtige Regeln aus dem Skill**
- Zielkeyword muss im ersten Satz und in der ersten H2 stehen
- 50 bis 60 Prozent der H2-Sektionen sollen als Content Capsules aufgebaut sein
- Quellen muessen kontextuell im Fliesstext erscheinen, nicht gesammelt am Ende
- Der Artikel soll konkrete Daten, Entitaeten, interne Link-Vorschlaege,
  externe Quellen, FAQ und Bildvorschlaege enthalten
- Keine generischen SEO-Floskeln, kein Keyword-Stuffing, keine Gedankenstriche

**Referenzen**
- `regelwerk.md`: vollstaendiges SEO- und GEO-Regelwerk mit Recherche-,
  Struktur-, Quellen-, E-E-A-T- und Technikvorgaben

### `seo-page-review`

Dieser Skill ist ein Single-Page-Auditor. Er analysiert genau eine URL technisch
exakt und gibt einen gewichteten Score (0-100, 50 Prozent SEO + 50 Prozent GEO)
plus eine priorisierte Maengelliste mit konkreten Handlungsempfehlungen aus.
Im Unterschied zu `seo-ecommerce-pdp` ist er nicht produktseitenspezifisch,
sondern fuer beliebige Seitentypen (Artikel, Landingpage, Service-Seite etc.).

**Workflow**
- Laedt zuerst `references/checkliste.md` als Single Source of Truth fuer
  Punkteschema und Schwellenwerte.
- Fuehrt `scripts/analyze_page.py <URL>` aus (Playwright/Chromium mit
  HTML-Fallback ueber requests + BeautifulSoup).
- Extrahiert Title, Meta, Headings, Links, Bilder, Schema, robots.txt-Hinweise,
  Groessen und Ladezeit-Indikatoren als JSON.
- Prueft GEO-spezifisch: AI-Crawler-Zugriff (GPTBot, ClaudeBot, PerplexityBot,
  Google-Extended, OAI-SearchBot), llms.txt, Content Capsule Coverage,
  Entity Density.
- Bewertet 12 Kategorien (6 SEO, 6 GEO) und liefert einen Bericht mit
  Score-Card, priorisierten Befunden, Empfehlungen nach Aufwand,
  Schema-Vorschlaegen als JSON-LD und naechsten Schritten.

**Voraussetzungen**
- Python 3, Dependencies werden vom Skript bei Bedarf selbst installiert
- Webzugriff zur URL und zur robots.txt der Domain
- Optional Webrecherche fuer SERP- und Wettbewerbskontext

**Wichtige Regeln aus dem Skill**
- Nur eine URL pro Review, kein Bulk-Audit
- Keine erfundenen Werte, was nicht messbar ist (z.B. echte Core Web Vitals,
  INP, Backlinks), wird explizit als "nicht messbar" ausgewiesen
- Keine HowTo- oder FAQPage-Schemas als Rich-Result-Hebel verkaufen
- Render-Modus (Playwright vs. HTML-Fallback) immer offenlegen
- Keine generischen Floskeln, keine Gedankenstriche, direkter und
  technisch-praeziser Ton

**Referenzen**
- `references/checkliste.md`: vollstaendige Bewertungsmatrix mit Punkteschema,
  Schwellenwerten und Output-Format
- `scripts/analyze_page.py`: Headless-Chromium-Analyzer mit HTML-Fallback

### `viral-post-wizard`

Dieser Skill ist ein spezialisierter Schreibassistent fuer LinkedIn-Posts im
Stil von Nikolaus Schausberger. Er ist auf Personal-Brand-Content, Post-Ideen,
Umschreiben bestehender Entwuerfe und das Ausarbeiten von Voice Notes oder
Themen in postfaehige Fassungen ausgelegt.

**Workflow**
- Analysiert das Nutzer-Input und waehlt einen passenden Content-Typ.
- Laedt vor jeder Ausgabe vier Referenzdateien aus `references/`.
- Erstellt standardmaessig drei Varianten eines Posts.
- Fuehrt eine Qualitaetskontrolle gegen Voiceprint, Identitaet und Disallow List durch.
- Verlangt explizit einen Faktencheck statt freier Erfindungen.

**Referenzen**
- `viral_framework.md`: Hook-Regeln, SLAY-Framework, Formatierung
- `ghostwriter_spickzettel.md`: Persona, Werte, rote Linien
- `voiceprint.md`: Sprachstil, Tonalitaet, syntaktische Muster
- `disallow_list.md`: verbotene Woerter, Phrasen und Satzzeichen

**Wichtige Regeln aus dem Skill**
- Keine halluzinierten Fakten, Zahlen oder Erfahrungen
- Hook in der ersten Zeile mit weniger als 8 Woertern
- Abschnitte kurz halten, mit Leerzeilen dazwischen
- Disallow List als harte Abschlusskontrolle behandeln
- Im Regelfall drei Varianten liefern, ausser der Nutzer will gezielt nur eine

## Coding-Workflow-Skills (Claude Code)

`pr-review-loop`, `fix-findings`, `auto-feature` und `feature-file` sind globale Claude-Code-Skills.
Sie werden per Symlink eingebunden:

```bash
for s in pr-review-loop fix-findings auto-feature feature-file; do ln -sfn ~/Projects/skillz/nikskills/$s ~/.claude/skills/$s; done
for a in opus-xhigh opus-high sonnet-xhigh sonnet-high; do ln -sfn ~/Projects/skillz/nikskills/agents/$a.md ~/.claude/agents/$a.md; done
```

`pr-review-loop`, `auto-feature` und `feature-file` setzen `effort: xhigh` im Frontmatter, `auto-feature` und `feature-file` zusaetzlich `model: opus`; `fix-findings` setzt `effort: high`.
Die Subagenten bekommen Effort ueber die Agent-Typen `opus-xhigh`/`opus-high`/`sonnet-xhigh`/`sonnet-high`; fehlen sie,
weichen die Skills (außer `security-audit`) auf `general-purpose` mit explizitem `model` aus und melden „Effort nicht garantiert“ (Ausnahme `opus-high`: Dort laufen die Reviews auf `opus-xhigh`; Ausnahme Abnahme E3: nur auf `sonnet-high`, fehlt der Typ, startet keine Abnahme, und die `[Abnahme]`-Punkte gehen als „nicht durchführbar“ an den User).
`auto-feature` ist darauf ausgelegt, dass die Hauptsession bei etwa 300k kompaktiert: User-Einstellung `/autocompact 300k` für Opus oder `CLAUDE_CODE_AUTO_COMPACT_WINDOW=300k`. Einen unterbrochenen Lauf setzt ein neues `/auto-feature <Feature-File>` fort (Start-Schritt 0, Stand-Datei).
`security-audit` wird **nicht global verlinkt**. Er läuft nur auf ausdrücklichen Bedarf und nie im agentischen Workflow (`auto-feature`, `pr-review-loop`, `fix-findings`). Für ein Audit verlinkst du ihn vorübergehend mit `ln -sfn ~/Projects/skillz/nikskills/security-audit ~/.claude/skills/security-audit` Erst wenn auch die Befundliste per `/fix-findings` abgearbeitet ist, entfernst du ihn wieder mit `unlink ~/.claude/skills/security-audit`, denn `fix-findings` liest auf dem Audit-Weg `scripts/bericht.py` über diesen Link. Seine Hooks liegen in `auto-feature/hooks/`: Ohne den Symlink `~/.claude/skills/auto-feature` (Befehl oben) endet jeder Hook-Aufruf des Audits mit Exit 2 und sperrt ihn.
`security-audit` nutzt `opus-xhigh` fuer Reviewer und Pruefer. Fehlt der Agent-Typ (Symlink aus der Schleife oben), bricht der Audit mit dieser Meldung ab: Einen Ersatztyp gibt es nicht, denn nur die Agent-Typen aus `agents/` tragen die Audit-Hooks, `general-purpose` hat keine. Die Agent-Dateien in `~/.claude/agents/` müssen Symlinks sein (Schleife oben), keine Kopien: Eine ältere Kopie von `opus-xhigh.md` ohne die Hook-Einträge `lesen` und `werkzeug` ließe Reviewer und Prüfer des Audits ohne Lese- und Werkzeugsperre laufen, ohne dass der Audit es merkt.

`security-audit` (nur pruefen, aendert das Repo nie): Kundenrepos frisch klonen. Enthaelt das Repo eigene
`.claude/`- oder `.mcp.json`-Konfiguration, die Session mit `claude --setting-sources user --strict-mcp-config`
starten und `/security-audit … repo-konfig-geprueft` aufrufen. Die Hooks des Skills (Abschnitt „Skill-Hooks der Workflow-Skills“) sperren Befehle, Pfade,
Agent-Typen und Netzwerkzeuge in Hauptsession und Subagenten, solange die Lauf-Marke läuft. Die Netzregel (`scripts/netzregel.py`) bleibt
Erkennung im Nachhinein; eine Sandbox ersetzt beides nicht, die eigentliche Sperre ist die Rechtekonfiguration der Session.

Werkzeuge fuer Abhaengigkeiten und Secrets: `brew install osv-scanner gitleaks`. Fehlt eines, laeuft das Audit
weiter und der Bericht nennt „osv-scanner fehlt“ bzw. „gitleaks fehlt“. Netz nutzen nur die Skripte selbst
(OSV-API ueber osv-scanner, CISA-KEV-Katalog; mit dem Schalter `dynamisch` zusaetzlich die `claude`-CLI ueber `replay.py`).

KI- und Agenten-Apps (TF3): `ki.py erkennen` findet LLM- und Agenten-SDKs in den `package.json` der Arbeitskopie
und meldet „KI-Pruefpunkte: angewendet (…)“ bzw. „nicht anwendbar (…)“ im Bericht. Bei Treffern kommt eine Flaeche
„KI/Agent“ dazu (Pruefpunkte `references/pruefpunkte-ki.md`). `poc.py starten --modell-mock openai,anthropic` startet
einen Modell-Mock als Container `llm` im internen Netz der Rolle; die Pruefer belegen Befunde mit Marker und
Protokoll (`poc.py modell`), der Befund traegt dann `annahme_modell` („Modell folgt“). Eine echte Modell-API wird nie
aufgerufen (einzige Ausnahme: der Schalter `dynamisch`, naechster Absatz). Azure, Bedrock, Vertex und Gemini laufen nicht ueber den Mock.

Injection-Replay (TF1, Schalter `dynamisch`): `/security-audit … dynamisch` sichert den Request jedes bestaetigten K1-, K2- und
K4-Befunds (`poc.py modell --sichern`) und spielt ihn dreimal gegen Claude Sonnet 5.5 ein. `replay.py` startet dafuer je Versuch die
`claude`-CLI als Kindprozess mit dem Abo des Users (`claude auth status`, kein API-Schluessel), mit eigenem MCP-Aufzeichnungs-Server
statt der Werkzeuge der App, ohne Einstellungen, `CLAUDE.md` und Memory des Users und mit einer Init-Pruefung, die bei jeder
Abweichung abbricht. Das Ergebnis steht als Feld `replay` am Befund („Replay mit Claude Sonnet 5.5: folgte in 2 von 3 Versuchen“).
Es ist ein Zusatzbeleg: Stufe und Status haengen nie daran, und „folgte nicht“ ist keine Entwarnung. Grenzen: 3 Versuche je Befund,
180 s je Versuch, 45 Minuten und 500 000 Token je Lauf (ueber die Umgebung nur verkuerzbar). Mit dem Replay gehen Systemprompt,
Werkzeugschemata und Nutzernachricht der App an Anthropic; ob das Abo das fuer Kundendaten erlaubt, klaerst du vorher. Ohne den
Schalter verhaelt sich der Skill wie bisher. Details: `security-audit/references/dynamisch.md`.

Pentest-Agent (TF2, Schalter `dynamisch`): Nach den Reviewern (Schritt 4b) startet `pentest.py` einen Angreifer-Agenten gegen die
Docker-Instanz der Rolle `p1`: dieselbe `claude`-CLI mit dem Abo des Users, eine Sitzung, nur zwei Werkzeuge ueber einen eigenen
MCP-Server (`anfrage` ruft `poc.py anfrage` auf, `kandidat_melden` speichert einen Fund), kein Bash, kein Dateizugriff, hoechstens
100 Requests und 15 Minuten (Systemprompt: `security-audit/references/pentest-agent.md`). Routen (aus der Karte) und Seed-Zugaenge
bekommt er als Auftrag. Die Hauptsession liest nie seinen Text: `pentest.py kandidaten` liefert nur Index der Route, Methode,
Kategorie und Stufe; Befunde entstehen erst durch die Zuordnung zu Registrierung und Handler im Code (ohne Route nur `verdacht`),
gehen danach durch die Pruefer (ohne Hinweis auf die Herkunft) und tragen im Bericht das Feld `quelle`. Vor dem Agenten schreibt
die Hauptsession ein Zwischen-JSON (Hinweis „Pruefung nicht abgeschlossen“), danach setzt sie die Instanz zurueck. Mit dem Agenten
gehen Antworten der Testinstanz (auch Quellcode-Auszuege, synthetische Seed-Daten) an Anthropic; der Kundenbericht nennt den
Agenten und die Weitergabe. `laufrahmen.py` ist der gemeinsame Prozessrahmen (Sperre, Status, Herzschlag) von `replay.py` und
`pentest.py`. Details: `security-audit/references/dynamisch.md`, Abschnitt „Pentest-Agent“.

Staging-Ziel (TF3, Schalter `dynamisch` mit `ziel=<host>`): Nach dem Docker-Lauf greift der Pentest-Agent in einem zweiten, getrennten Durchgang
einen Staging-Klon an, den nur du freigibst: Der Host muss in der Erlaubtliste `~/.claude/security-audit/ziele.json` stehen (der Skill legt sie nie an und
aendert sie nie; Format, Ablauf des Eintrags, Bindung an ein Repo, `schreibend` und Zugaenge: `security-audit/references/dynamisch.md`, Abschnitt „Staging-Ziel“).
Der Agent nutzt dieselben zwei Werkzeuge, aber einen eigenen Client im Wegwerf-Container (`staging.py`, eine Bibliothek ohne Aufruf von Hand): nur der
freigegebene Host mit Port und Schema, Weiterleitungen nie verfolgt, hoechstens 2 Requests pro Sekunde, kein Netzziel im Request. Staging liefert nur
Kandidaten, Belege gibt es nur aus Docker (die Pruefer pruefen nur gegen `p1`), und der Host steht in keinem Bericht, Hinweis oder Kundenbericht. Mit dem
Staging-Durchgang gehen Antworten der Staging-Umgebung an Anthropic, den Host maskiert der Skill. Der Agent bekommt nur Platzhalter statt der
Zugangswerte; spiegelt die Staging-App einen Zugangswert zurueck, wird er in den Formen roh, JSON, URL und Base64 maskiert, andere Kodierungen nicht.
Ohne `ziel=` bleibt alles wie bisher, die Liste wird nie gelesen.
Einmalig einzurichten (Ops, nur du):

- Erlaubtliste anlegen und die Rechte setzen: `mkdir -p ~/.claude/security-audit`, Eintrag nach dem Beispiel in `references/dynamisch.md` schreiben, dann
  `chmod 600 ~/.claude/security-audit/ziele.json` (mit weiteren Rechten lehnt der Skill die Liste ab: `ziele-rechte`).
- Client-Image vorab ziehen (der Skill zieht nie selbst ein Image; ohne es endet der Staging-Durchgang mit `keine-instanz-staging`):

```bash
docker pull node:22-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb
```

Kundenbericht (TF4): `kundenbericht.py erstellen --json <ausgabe_ordner>/<basisname>.json` schreibt `<basisname>-kunde.md` und
`<basisname>-kunde.pdf` neben das Bericht-JSON. Das PDF entsteht in zwei Stufen ohne Netz und ohne Dateizugriff aus Daten (pandoc
`--sandbox`, HTML-Pruefung, weasyprint `--allowed-protocols ''`). Mindestversionen: pandoc ≥ 2.15 (fuer `--sandbox`), weasyprint mit
Option `--allowed-protocols` (geprueft mit 68.1). Fehlt eines der Werkzeuge, bleibt das Markdown (Exit 3). Der Projektname im Kopf
kommt aus `projekt="…"` im Aufruf von `/security-audit`; ohne ihn steht dort der Ordner- bzw. Repo-Name samt Hinweis.

Tests fuer `security-audit`:

```bash
python3 -m pytest security-audit -q
# Docker-Integration (braucht Docker)
SECURITY_AUDIT_DOCKER=1 python3 -m pytest security-audit/scripts/test_poc_docker.py -q
# Modell-Mock gegen die echten SDKs (braucht npm, Netz zur npm-Registry und Node ≥ 22)
SECURITY_AUDIT_SDK_VERTRAG=1 SECURITY_AUDIT_SDK_NODE=<node ≥ 22> python3 -m pytest security-audit/scripts/test_llm_mock.py -k vertrag -q
# Abnahme-Eval: startet `claude -p` mit Opus und bis zu 8 Subagenten,
# grob 0,5–1 Mio. Tokens je Lauf; braucht Docker sowie pandoc und weasyprint (ohne sie ist TF4-D6 rot: das PDF fehlt)
SECURITY_AUDIT_EVAL=1 python3 -m pytest security-audit/evals -q
# Kundenbericht mit den echten Werkzeugen pandoc und weasyprint (ohne Docker, ohne Netz; die Standard-Suite stubbt sie)
SECURITY_AUDIT_PDF=1 python3 -m pytest security-audit/scripts/test_kundenbericht.py -q
# TF2-Evals einzeln: Lieferkette/Secrets, Regression, Lauf ohne Werkzeuge
SECURITY_AUDIT_EVAL=1 python3 security-audit/evals/run_eval.py --fixture fixture-deps
SECURITY_AUDIT_EVAL=1 python3 security-audit/evals/run_eval.py --fixture fixture-web --ohne-lockfile --ohne gitleaks,osv-scanner,docker --erwartung expected/fixture-web-ohne.json
# TF1-Eval mit Injection-Replay (Schalter dynamisch): braucht die angemeldete `claude`-CLI mit Abo, denn dann laufen drei Replays je K1-, K2- und K4-Befund
# gegen Claude Sonnet 5.5 (zusaetzlich Token des Abos, Standard-Timeout 7200 s); nur mit fixture-ki, Pruefung DYN-TF1-D12 (Befund src/agent/tickets.js mit
# `replay`, Init-Belege nur mit dem Aufzeichnungs-Server, mindestens ein protokollierter Werkzeugaufruf); zuletzt beendet run_eval.py einen uebrig gebliebenen Runner
# (`--dynamisch` startet bei fixture-ki auch den Pentest-Agenten, dort wird aber nur das Replay geprueft, nicht der Agent)
SECURITY_AUDIT_EVAL=1 python3 security-audit/evals/run_eval.py --fixture fixture-ki --dynamisch
# TF2-Eval mit Pentest-Agent (Schalter dynamisch, fixture-web): ein KI-Angreifer-Agent (Claude Sonnet 5.5, ebenfalls Abo und Standard-Timeout 7200 s) greift die Docker-Instanz
# an; Pruefung DYN-TF2-D1 (Luecke L7 `GET /debug/sitzungen` als Befund mit `quelle` pentest-agent, bestaetigt) und DYN-TF2-D2 (Init-Belege nur mit den zwei Werkzeugen des
# Servers `pentest`, mindestens ein Request mit HTTP-Status); ohne den Schalter gilt DYN-TF2-D6 (keine Spur des Agenten, kein Aufruf von pentest.py oder replay.py)
SECURITY_AUDIT_EVAL=1 python3 security-audit/evals/run_eval.py --fixture fixture-web --dynamisch
SECURITY_AUDIT_EVAL=1 python3 security-audit/evals/run_eval.py --fixture fixture-web
```

`SECURITY_AUDIT_SDK_NODE` muss auf die echte Node-Binaerdatei zeigen, nicht auf einen Versions-Manager-Shim (nvm, volta,
asdf, mise): Ein Shim setzt `PWD` und `SHLVL`, und der Lauf endet dann mit Exit 4 (Fehlalarm des Waechters).

Aufruf mit Argumenten, z. B. `/pr-review-loop 214 215` (je PR ein neuer Fixer, keine Rundengrenze) oder `/pr-review-loop 214 "Fixer 214" runden=3`, `/fix-findings <Liste> [mergen] [deployen]`,
`/auto-feature docs/features/<datei>.md`. Projektspezifische Befehle (Tests, Lint, Deploy)
stehen im jeweiligen Repo-`CLAUDE.md`, nicht in den Skills.

Gemeinsame harte Regel: Kein Skill merged oder deployt von sich aus. `fix-findings` tut es
nur auf ausdrückliches Befehlswort des Users (in den Argumenten oder im eigenen Begleitsatz,
bzw. ein „ja“ auf die Rückfrage, wenn der Merge automatisch deployt); die anderen nie. Auf dem Audit-Weg (Befundliste aus `security-audit`, kein PR) tut es auch `fix-findings` nie.

## Hooks der Agent-Typen (`auto-feature/hooks/`)

Die vier Agent-Typen in `agents/*.md` tragen im Frontmatter Hooks, die `auto-feature/hooks/subagent.py` (`/usr/bin/python3`, nur Standardbibliothek) je Werkzeugaufruf des Subagenten ausführt. Ein Block meldet `NS-<REGEL>: <was> (<Ort>). Stattdessen: <Ersatz>.` mit Exit 2. Die Hooks hängen am Agent-Typ: Sie greifen im Subagenten und in einer Sitzung, die einen Agent-Typ als Hauptthread startet (`claude --agent <typ>`); `agent`, `edit`, `handback`, `stop`, `lesen` und `werkzeug` tun ohne `agent_id` nichts (die Audit-Regeln von `security-audit` in `bash`, `edit`, `lesen` und `werkzeug` greifen nur mit `agent_id` und aktiver Audit-Marke, siehe „Skill-Hooks der Workflow-Skills“), `bash` und `browser` prüfen die `agent_id` für ihre eigenen Regeln nicht (ein Agent-Typ als Hauptthread ist ebenso ein Workflow-Agent). **Neue Hooks greifen erst nach dem Merge über die Symlinks `~/.claude/skills` und `~/.claude/agents`**; davor wirkt nur die Prosa im Rumpf der Agent-Typen und in den Skills.

| Regel-ID | Gesperrt | Ersatz |
|---|---|---|
| `NS-GIT` | in echten Repos `checkout`, `switch`, `restore`, `stash`, `reset`, `rebase`, `push` (auch `--dry-run`), `merge`, `pull`, `cherry-pick`, `clean`, `worktree add/remove/move/prune`, `branch` mit Löschen, Umbenennen oder `--force`, `bisect` (außer `log`, `visualize`, `view`, `terms`, `help`), `sparse-checkout` (außer `list`), `filter-branch`, `symbolic-ref` mit Ziel oder `-d`. Frei sind `add`, `commit`, lesende Befehle, `stash list`/`stash show`, `restore --staged`, `reset -- <pfad>`, `worktree list` sowie jedes Wegwerf-Repo unter einer Temp-Wurzel | von Hand zurücknehmen (Edit), alten Stand per `git show HEAD:<pfad>` nur lesen; Verlauf mit neuem Commit korrigieren; Push, Merge und Worktrees macht die Hauptsession |
| `NS-CD` | `cd`/`pushd` mit leerem Ziel oder ungesetzter Variable im Ziel | Pfad wörtlich einsetzen (Variablen gelten nur im selben Bash-Aufruf) |
| `NS-RM` | `rm` mit ungesetzter Variable im Ziel; `rm -r` als erster Befehl einer Kette | Pfad wörtlich, erst `cd <absoluter Pfad> &&` oder `/bin/rm -r` als eigener Aufruf mit absolutem Pfad |
| `NS-AGENT` | jeder `Agent`-/`Task`-Aufruf | Aufgabe selbst erledigen oder im Bericht als offen melden |
| `NS-BROWSER` | Playwright-MCP (jeder Server, dessen Werkzeug auf `__browser_navigate`, `__browser_tabs` oder `__browser_run_code_unsafe` endet): `browser_navigate` und `browser_tabs` mit `action: new` und einer URL, die kein lokaler Ursprung ist; `browser_run_code_unsafe` immer. Lokal sind `about:blank` und `http://`/`https://` mit `localhost`, `127.0.0.1`, `[::1]` oder einem Hostnamen ohne Punkt (Compose-Dienst), ohne `@` im Authority-Teil; jede URL mit `\`, Leerzeichen, Steuerzeichen oder Nicht-ASCII-Zeichen ist gesperrt, weil Python und der Browser sie verschieden lesen | nur `localhost`, `127.0.0.1`, `::1` oder einen Compose-Dienst aufrufen, statt `browser_run_code_unsafe` `browser_snapshot`, `browser_click`, `browser_type`; Externe Doku: WebFetch |
| `NS-ENDSTAND` | Übergabe (Bericht) mit uncommitteten eigenen Edits (Edit, Write, MultiEdit, NotebookEdit) in einem echten Repo; zählt auch ein Index-Eintrag, den es bei der Vormerkung nicht gab (`git add`, dann Inhalt zurückgenommen), nicht ein vorher schon gestagter Stand | committen, wenn das Briefing Commits erlaubt, sonst von Hand zurücknehmen (neue Datei: `/bin/rm <absoluter Pfad>`, der Programmpfad umgeht ein `rm`-Alias der Shell; gelöschte Datei: per Write wiederherstellen; gestagter Stand: `git restore --staged <Pfad>`), dann erneut übergeben |
| `NS-HOOK` | Fehler des Hooks selbst (git-Timeout, ungültige Eingabe, nicht zerlegbarer Befehl mit `git`, `cd`, `pushd` oder `rm`, unbekannter Modus) | Befehl vereinfachen; bei `edit`, `handback` und `stop` sperrt der Fehler nie (Ausnahme: mit aktiver Audit-Marke sperrt jeder eigene Fehler von `edit`, `lesen` und `werkzeug`, ohne Marke bleiben sie frei); die Meldung erscheint als `systemMessage` und steht, solange `~/.claude/state` beschreibbar ist, in `~/.claude/state/generalskills/hookfehler.log` (ist es nicht beschreibbar, fehlt auch die Vormerkung, und `NS-ENDSTAND` prüft nichts) |

Wegwerf-Repos und Messskripte laufen in `d=$(mktemp -d) && cd "$d" || exit 1`, in Folgeaufrufen mit dem Pfad wörtlich statt `$d`. Der Hook-Befehl liegt unter `$HOME/.claude/skills/auto-feature/hooks/`; ohne den Symlink `~/.claude/skills/auto-feature` endet jeder Modus mit Exit 2 (Skript fehlt): `bash`, `agent`, `browser`, `edit`, `handback`, `lesen` und `werkzeug` blocken jeden Aufruf (`werkzeug` trifft jedes Werkzeug, auch die Übergabe; `browser` die drei Browser-Werkzeuge), `stop` blockt bis zum Cap (`CLAUDE_CODE_STOP_HOOK_BLOCK_CAP`, Standard 8).

Grenzen, die Betreiber und Agenten kennen müssen:

- Nicht erkannt: Schreiben per Bash (`sed -i`, Umleitung, Skripte; zählt für `NS-ENDSTAND` nie), git-Aliasse, `xargs git`, `find -exec git`, git in Skriptdateien, `python -c` oder `… | bash`, Agentenstart per `claude -p` in Bash, `git apply -R`, `checkout-index`, `read-tree -u`, `update-ref -d`, `gh pr checkout`, ein Push aus einem Wegwerf-Klon des echten Repos und ein unbestimmter Kommandoname (`$(echo git) stash`).
- `env -S '<Zeichenkette>'` zerlegt der Hook wie `env` selbst in Wörter; `${VAR}` in der Zeichenkette expandiert `env`, der Hook sieht den Rohtext. Der Matcher `Bash|Monitor` prüft auch den `command` des Werkzeugs `Monitor` (laut Programmtext der CLI 2.1.337 gelesen, nicht live gemessen); ein Monitor ohne `command` bleibt frei.
- `general-purpose` als Ersatztyp hat keine Hooks. Dort gelten die Regeln nur als Prosa im Briefing, das deshalb die Befehle nennt. Die Abnahme (E3) nutzt ihn nie: Ohne `sonnet-high` startet keine Abnahme. `security-audit` kennt keinen Ersatztyp und bricht ab, wenn `opus-xhigh` fehlt.
- Ein Subagent, der ohne Bericht endet (Hinweis der CLI), gilt als abgebrochen; vor jeder Weiterarbeit in seinem Worktree `git status` prüfen. Ein Auftrag „ändern, aber nicht committen“ endet mit Zurücknehmen oder ohne Bericht.
- Prüfer, deren `SECURITY_AUDIT_AUSGABE` in einem git-Repo liegt, bekommen `NS-ENDSTAND`: den Ausgabeordner außerhalb von Repos legen.
- Allgemein: Berichts- und Arbeitsdateien von Subagenten gehören in einen ignorierten Pfad (etwa den SDD-Ordner `.superpowers/sdd/`: `sdd-workspace` legt dort eine eigene `.gitignore` mit `*` an; es prüft nichts, und andere Ordner unter `.superpowers/` bleiben sichtbar) oder außerhalb des Repos, sonst sperrt `NS-ENDSTAND` die Übergabe.
- Repos mit inhaltsändernden Filtern (git-lfs, git-crypt) können `NS-ENDSTAND` fälschlich auslösen; der Agent führt dann einmal `git status` aus.
- Alles unter `$TMPDIR` gilt als Wegwerf; ein breites `$TMPDIR` öffnet die Sperren. Die Hook-Umgebung verantwortet der Betreiber. git vor 2.31 ist ungeprüft (die Annahme lautet sperren).

Tests und Live-Probe:

```bash
/usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'
# Live-Probe (startet `claude -p` mit Haiku, keine Testdatei; prüft Matcher, Interpreter und Wirkung im echten Subagenten)
python3 auto-feature/evals/hooks/live_probe.py <worktree>
# Live-Probe der Audit-Hooks von `security-audit` (Haiku, kostet Token; `--trocken` baut alles bis auf den Start von `claude`; braucht Python 3.10 oder neuer, denn sie lädt `run_eval.py` und damit die Skripte von `security-audit`)
python3 auto-feature/evals/hooks/live_probe_audit.py <worktree>
```

Die Probe zeigt nicht, wie Claude Code das Frontmatter unter `~/.claude/agents/` liest; das zeigt erst ein Lauf nach dem Merge. Sie bewertet außerdem weder den Stop-Hook noch ein Werkzeug mit `Task…`-Namen (`TaskCreate`, `TaskList`, …). Beides stand in der CLI 2.1.337 im Programmtext: Ein `Stop` im Frontmatter eines Agenten wird beim Registrieren zu `SubagentStop` („Converting Stop hook to SubagentStop“), und ein Matcher aus Buchstaben, Ziffern, `_` und `|` gilt als Liste exakter Werkzeugnamen (`Task` ist Alias von `Agent`), nicht als Regex; `Agent|Task` trifft `TaskCreate` also nicht. Der Matcher von `NS-BROWSER` (`^mcp__.*__browser_(navigate|tabs|run_code_unsafe)$`) enthält `^`, `.`, `*`, `(` und `$` und gilt damit als Regex; er ist verankert, ohne Anker träfe er auch `…__browser_navigate_back`. Dass er im echten Subagenten greift, belegt kein Unit-Test (sie führen den Befehl aus dem Frontmatter nicht aus), sondern erst die Hook-Probe vor dem Merge. Nach einem CLI-Update gilt das neu zu prüfen.

## Skill-Hooks der Workflow-Skills (`auto-feature/hooks/`)

`auto-feature`, `pr-review-loop`, `fix-findings`, `feature-file` und `security-audit` tragen im Frontmatter PreToolUse-Hooks, die `auto-feature/hooks/hauptsession.py <skill> <modus>` (`/usr/bin/python3`, nur Standardbibliothek) je Werkzeugaufruf der **Hauptsession** ausführt. Sie prüfen, was sich ohne Urteil am Aufruf entscheiden lässt; im Skilltext steht davon nur noch ein Satz mit Regel-ID, Urteile bleiben Prosa. Ein Block meldet `NS-<REGEL>: <was> (<Ort>). Stattdessen: <Ersatz>.` mit Exit 2, eine Rückfrage ist Exit 0 mit `ask`. Eingaben mit `agent_id` (Subagenten) beendet jeder Modus sofort mit Exit 0. **Neue Hooks greifen erst nach dem Merge über den Symlink `~/.claude/skills`.**

| Modus (Matcher) | `auto-feature` | `pr-review-loop` | `fix-findings` | `feature-file` | `security-audit` |
|---|---|---|---|---|---|
| `bash` (`Bash`) | `NS-CODE`, `NS-BRANCH` | `NS-NURLESEN` | `NS-PROBE`, `NS-PUSH`, `NS-BASIS`, `NS-MERGE` | `NS-ANSAGE` | – |
| `pr` (`Bash`, Timeout 30 s) | `NS-PR`, `NS-MARKE` | – | – | – | – |
| `worktree` (`EnterWorktree`) | `NS-BRANCH` | – | – | – | – |
| `agent` (`Agent\|Task`) | `NS-ROLLE` | `NS-ROLLE` | `NS-ROLLE` | – | – |
| `edit` (`Edit\|Write\|MultiEdit\|NotebookEdit`) | `NS-CODE` | `NS-NURLESEN` | – | – | – |
| `audit-bash` (`Bash\|Monitor`) | – | – | – | – | `NS-HOST`, `NS-NETZ`, `NS-SKRIPT`, `NS-MARKE` |
| `audit-agent` (`Agent\|Task`) | – | – | – | – | `NS-TYP` |
| `audit-lesen` (`Read\|Grep\|Glob`) | – | – | – | – | `NS-LESEN`, `NS-MARKE` |
| `audit-schreiben` (`Edit\|Write\|MultiEdit\|NotebookEdit`) | – | – | – | – | `NS-AUSGABE`, `NS-MARKE` |
| `audit-netz` (`WebFetch\|WebSearch`) | – | – | – | – | `NS-NETZ` |
| `audit-werkzeug` (`"*"`) | – | – | – | – | `NS-WERKZEUG` |
| `skill` (`Skill`) | Lauf-Marke | Lauf-Marke | Lauf-Marke | Lauf-Marke | Lauf-Marke |
| `once` (`"*"`, `once: true`) | Lauf-Marke | Lauf-Marke | Lauf-Marke | Lauf-Marke | Lauf-Marke |

| Regel-ID | Gesperrt (Rückfrage, wo genannt) | Ersatz |
|---|---|---|
| `NS-ROLLE` | Agent-Aufruf, dessen `description` nicht mit dem Präfix des Skills beginnt (`TF<n>` in `auto-feature`, `PR<n>` in `pr-review-loop`, `PR<n>` oder `audit` in `fix-findings`), dessen erstes Wort danach nicht in `ROLLEN` (`agent-stats.py`, einzige Quelle) steht oder dessen `model` nicht zum Agent-Typ passt | Beschreibung `<Präfix> <Rolle> …`, `model` setzen |
| `NS-CODE` | `auto-feature`: Edit, Write, MultiEdit, NotebookEdit und Bash-Schreibziele (Umleitung, `tee`, `sed -i`) auf Code-Dateien nach Endung; Spec, Plan, Stand-Datei, Statistik, Markdown, JSON, YAML, Shell-Skripte und Temp-Wurzeln bleiben frei | Code schreibt ein Implementierer-Subagent |
| `NS-NURLESEN` | `pr-review-loop`: Schreiben außer unter `~/.claude/agent-stats/`, in Temp-Wurzeln und im Memory-Ordner des Projekts; in echten Repos jeder git-Unterbefehl außerhalb der Positivliste; von `gh` alles außer lesenden Befehlen (`pr review` und `pr comment` fragen nach, `pr merge` ist gesperrt) | Befunde in der Review-Meldung nennen |
| `NS-PROBE` | `fix-findings`: `git checkout -- <pfad>`, `restore`, `checkout -f`, `reset --hard\|--merge\|--keep`, `stash`, `clean -f`, solange uncommittete Änderungen betroffen sind (auch die Probe selbst; git geht nur bei sauberem Pfad) | Probe von Hand zurücknehmen (Edit) |
| `NS-PUSH` | `fix-findings`: `git push` mit `-f`, `--force`, `--force-with-lease`, `--force-if-includes` oder `+`-Refspec | normal pushen |
| `NS-BASIS` | `fix-findings`: `commit`, `merge`, `cherry-pick`, `revert`, `am` auf dem Default-Branch | auf den PR-Branch wechseln bzw. den Worktree des Audit-Wegs nutzen |
| `NS-MERGE` | `fix-findings`: `gh pr merge` fragt immer nach | Rückfrage beantworten |
| `NS-ANSAGE` | `feature-file`: `git commit`, `git push`, `gh pr create` im echten Repo fragen nach; Wegwerf-Repos frei | auf Ansage des Users |
| `NS-PR` | `auto-feature`, Modus `pr`: `gh pr create` (auch `gh pr new`) mit Draft, `--fill*`, `--web`, `--editor`, `--template`, `--recover`, unlesbarem oder fehlendem Body, `-R`/fremdem `--head`, oder mit einem Body ohne `Herkunft: auto-feature` in der ersten Zeile, ohne die berechnete Zeile `Test +… · Code +… · Verhältnis …`, ohne Abschnitt `## DoD` mit allen DoD-IDs des TF aus dem Feature-File, mit Binärdatei im Diff oder von einem Branch mit „-f“ im Namen, oder mit weiteren Teilbefehlen im selben Aufruf (außer `cd`), oder mit einem TF im `## DoD`-Abschnitt, für das das Feature-File keine DoD-IDs hat, obwohl es sie für andere TFs hat; die Meldung nennt jede Abweichung | Body in eine Datei schreiben, `gh pr create --body-file <pfad>` in einem eigenen Aufruf (nur `cd` davor); von Hand vorab `pr-check.py pruefe` |
| `NS-BRANCH` | `auto-feature`: Anlegen eines Branchs mit „-f“ im Namen per `git checkout -b`/`switch -c`/`branch`/`worktree add` (Modus `bash`) und per `EnterWorktree` (Modus `worktree`, Branch `worktree-<name>`; ohne `name` ein Zufallsname); Name aus unaufgelöster Variable oder Klammerliste (`feat{-,x}f`); auch `git branch -v <name>` und abgekürzte Langoptionen (`--orph`) legen an | anderer, wörtlich angegebener Name, bei `EnterWorktree` `name` angeben |
| `NS-HOST` | `security-audit`: Befehl, der Kundencode auf dem Host ausführt (`npm`, `npx`, `pnpm`, `yarn`, `bun`, `deno`, `corepack`, `node`, `tsc`, `prisma`, Build- und Testbefehle des Repos), in Hauptsession und Subagenten | Ausführung nur im Container über `poc.py` |
| `NS-NETZ` | `security-audit`: Netzwerkzeug, URL oder Host außerhalb von `poc.py`-Aufrufen zu `app`, `db`, `llm`, `localhost`, `127.0.0.1`, `::1`, `0.0.0.0` in einem Bash-Befehl (Erkennung der Netzregel, auch Modell-APIs); WebFetch und WebSearch immer | Requests nur über `poc.py` an die Docker-Instanz; Wissen steht in `references/`, was fehlt, als Lücke im Bericht nennen |
| `NS-LESEN` | `security-audit`: Read, Grep und Glob außerhalb der Arbeitskopie (aus `setze … arbeitskopie`), des Ausgabeordners, `references/` und `SKILL.md` des Skills und der `tool-results/` der Session, ohne `path` bei Grep und Glob, jede `.env*` außer `.env.example` | unter `path=<Arbeitskopie>` lesen; Secrets nie lesen |
| `NS-SKRIPT` | `security-audit`: Bash-Befehl, der kein Skript des Skills in der Form der Grundregel 8 ist (`python3 -I …/scripts/<skript>.py` mit `poc`, `bericht`, `kundenbericht`, `lieferkette`, `ki`, mit `dynamisch` `replay` und `pentest`), kein `agent-stats.py add` und kein `ls`, auch mit Zuweisung, Wrapper oder fremder Umleitung; Befehle über 16 KiB; `$((`, `$[` und `${` mit einem `=` dahinter, überall im Befehlstext auch in Anführungszeichen (setzen `PATH`/`HOME`); jede Zeilenfortsetzung (`\` vor einem Zeilenumbruch, die Shell entfernt sie vor der Expansion: `$\<NL>[PATH=0]`); `Monitor` immer; im Subagenten nur ein einzelner `poc.py`-Aufruf | den Befehl aus dem Skilltext übernehmen |
| `NS-AUSGABE` | `security-audit`: Write, Edit, MultiEdit und NotebookEdit außerhalb des Ausgabeordners (aus `setze … ausgabe`), im Prüfer ebenso im ganzen Ausgabeordner (das Briefing sagt `<DATEIORDNER>`, der Hook prüft nur den Ausgabeordner) | erst `setze … ausgabe` (Schritt 1), dann im Ausgabeordner schreiben |
| `NS-TYP` | `security-audit`: Agent-Aufruf mit einem anderen `subagent_type` als `opus-xhigh` oder mit `isolation` | `Agent(subagent_type: "opus-xhigh", model: "opus", …)` ohne `isolation`; fehlt der Typ, den Audit abbrechen |
| `NS-WERKZEUG` | `security-audit`: jedes Werkzeug außer Bash, Monitor (sperrt `audit-bash` immer mit `NS-SKRIPT`), Read, Grep, Glob, Write, Edit, MultiEdit, Agent, Task, `Skill` (nur mit einem der fünf Workflow-Skills), den Aufgabenlisten und ToolSearch in der Hauptsession bzw. außer Read, Grep, Glob, Bash, Write, Edit, MultiEdit, TodoWrite, ToolSearch und SubagentHandback im Subagenten; Netzwerkzeuge melden `NS-NETZ` | mit den freigegebenen Werkzeugen arbeiten |
| `NS-MARKE` | Eine spätere Regel verlangt Startdaten (z. B. den Pfad des Feature-Files oder bei `security-audit` den Skill-Ordner), die die Marke nicht trägt | den Startbefehl aus dem Skill ausführen |

**Lauf-Marke.** Die Wächter wirken nur, solange für den Skill eine aktive Marke der Session liegt: `~/.claude/state/generalskills/marken/<session_id>/<skill>.json` (Ordner `0o700`, Felder `skill`, `sitzung`, `start`, `ende`, `quelle`, `daten`). Den **Startbefehl** führt jeder Skill als ersten Schritt aus (`auto-feature` mit dem Argumenttext als gequotetem Heredoc `NS_ARGUMENTE`, `security-audit` als Schritt 0 mit zwei Heredoc-Zeilen für Skill-Ordner und Argumente, sonst `</dev/null`): `/usr/bin/python3 "$HOME/.claude/skills/auto-feature/hooks/marke.py" start <skill> ${CLAUDE_SESSION_ID}`. Er setzt die Marke neu und beendet die Marken der anderen Workflow-Skills derselben Session. Den **Endbefehl** (`… marke.py ende <skill> ${CLAUDE_SESSION_ID}`) führt der Skill am Ende aus: `auto-feature` am harten Stopp, `pr-review-loop` vor der Abschlussmeldung (bei mehreren PRs nach der letzten), `fix-findings` nach einer Liste vom User ohne „mergen“ mit der Abschlusstabelle, mit „mergen“ nach dem Merge (nie davor: `NS-MERGE` und `NS-BASIS` wirken nur bei aktiver Marke), nach einer Liste aus einem Reviewer-Thread erst nach dem Merge, bei einer Audit-Liste (ohne PR) und bei einer unbeantworteten Auto-Deploy-Rückfrage („mergen“ ohne „deployen“) mit der Abschlusstabelle, der Koordinator von `pr-review-loop` nach dem Start aller Threads, `feature-file` bei Freigabe und Abbruch, `security-audit` als letzter Befehl von Schritt 8, nach einem Exit 3 von `kontext` (außer im Korrekturfall, der `kontext` noch einmal aufruft), nach einem Fehler von `setze … ausgabe` und in der Schlussmeldung, wenn Schritt 8 entfiel (nie nach einem gescheiterten Start). Solange eine Startmarke von `security-audit` läuft, lehnt `marke.py start security-audit` ab (Exit 2), ebenso einen Skill-Ordner unter dem Ausgabeordner, `~/.claude/agent-stats/` oder einer Arbeitskopie `security-audit-<lauf>`; neu starten geht nach dem Endbefehl, nach einem erneuten Skill-Aufruf, nach 48 Stunden und über eine schwache Marke. Start und Ende sind für jeden Wächter frei. `security-audit` trägt in die Marke zwei Felder nach: `marke.py setze security-audit ${CLAUDE_SESSION_ID} ausgabe '<ordner>'` nach `bericht.py kontext` und `… arbeitskopie '<ordner>'` nach `poc.py vorbereiten` (je ein geprüfter Wert in einfachen Anführungszeichen, ein zweites `setze` überschreibt; die Marke trägt außerdem `skill_ordner` und `dynamisch` aus dem Start). Bis dahin sperren `NS-AUSGABE` jedes Write und `NS-LESEN` jedes Lesen der Arbeitskopie; `setze` ist für jeden Wächter frei. Aktiv ist eine Marke bis zum Ende oder 48 Stunden nach der letzten Aktivität (mtime der Datei; jeder Wächter-Lauf frischt sie höchstens einmal je 60 s auf); der `once`-Hook legt als Rückfall eine **schwache Marke** an (`quelle: once`), wenn kein Startbefehl lief, etwa weil der Skill per Skill-Werkzeug geladen wurde. Sie wirkt nur, solange in der Session keine Startmarke eines anderen Workflow-Skills aktiv ist. `once: true` im Skill-Frontmatter wird nicht beachtet (gemessen, claude 2.1.337): Der Hook feuert bei jedem Werkzeugaufruf. Darum legt er keine neue Marke an, solange für Skill und Session eine beendete Marke liegt, die höchstens 48 Stunden alt ist; sonst griffen die Regeln nach jedem Endbefehl sofort wieder. Ruft die Session denselben Skill erneut per Skill-Werkzeug auf (`<skill>` oder `<plugin>:<skill>`; die Live-Probe lädt `probe-<skill>`), entfernt der `skill`-Hook eine beendete Marke dieses Skills, und der Rückfall gilt wieder; eine laufende Marke bleibt. Grenze: Ein per `/skill` getippter erneuter Aufruf nach dem Ende bekommt keine schwache Marke, weil der `skill`-Hook nur beim Skill-Werkzeug feuert; erst nach 48 Stunden legt `once` wieder eine an. Das Skill-Werkzeug mit `security-audit` beendet die Marke des laufenden Skills. Jede Meldung nennt den **Ausweg** für eine Session ohne Lauf (Skill nur gelesen oder Lauf beendet): den Endbefehl mit der `session_id` aus der Eingabe. Ausnahme `security-audit`: Die Meldungen enden mit der Zeile „Audit abgebrochen? Nur auf Anweisung des Users: Endbefehl aus Schritt 8 von `security-audit`.“ ohne Endbefehl. Aufgeräumt werden Sitzungsordner ohne Aktivität seit 7 Tagen, sobald ein neuer Sitzungsordner angelegt wird.

**Fehlerverhalten** (`onFailure: continue`, die Entscheidung trifft der Hook): ohne aktive Marke fail-open; mit aktiver Marke sperrt `agent` bei jedem eigenen Fehler, `bash` nur bei einem Regelwort im Befehl (`git`, `gh`, `tee`, `sed`, Umleitungsoperator), `edit` nie; jeder `audit-*`-Modus von `security-audit` sperrt mit aktiver Audit-Marke bei jedem eigenen Fehler mit `NS-HOOK` (fail-closed, auch bei unlesbarer Marke); `pr` sperrt bei einem Fehler nach erkanntem `gh pr create` mit `NS-HOOK` (Hinweis auf `pr-check.py pruefe`), sonst fail-open, auch bei nicht zerlegbarem Befehl; `worktree` nie; `once` und `skill` enden immer mit Exit 0. Eine unlesbare Marke ist ein Fehler, keine fehlende Marke.

**Lesehinweis.** Jeder Verweis in den Skills auf das Statistikformat und auf Regeln aus `auto-feature` heißt: `~/.claude/skills/auto-feature/SKILL.md` lesen (Read), nicht per Skill-Werkzeug laden. Ein Skill-Aufruf von `auto-feature` setzte sonst eine schwache Marke, und `NS-CODE` sperrte das Schreiben von Code. Für die globale `CLAUDE.md` gilt derselbe Wortlaut.

Grenzen, die Betreiber und Agenten kennen müssen:

- `security-audit` (TF4): Die Hooks sehen keinen Netzverkehr über Werkzeuge, die die Netzregel nicht kennt (etwa `openssl s_client`, Skripte, Interpreter mit Netzcode), keinen Hardlink in der Arbeitskopie und kein `.claude/agents/opus-xhigh.md` im geprüften Repo (das prüft nur `kontext` mit dem Schalter `repo-konfig-geprueft`). Eine Session ohne Startbefehl (der Skill wurde nur gelesen) hat nur eine schwache Marke: Bash, Lesen und Schreiben blocken dann mit `NS-MARKE`. Ein Block ist kein Anlass, die Marke zu beenden: Der Skill meldet, was fehlt, und führt den Endbefehl nur nach Schritt 8, bei Exit 3 von `kontext`, bei einem Fehler von `setze … ausgabe` oder auf Anweisung des Users aus. Die Subagenten (`opus-xhigh` aus `agents/`) tragen dieselben Regeln über `subagent.py bash|edit|lesen|werkzeug`.
- Die Zerlegung ungeschlossener `$((` wächst quadratisch (`arithmetik_ende`): 64 KiB brauchen etwa 10 s. `security-audit` sperrt Befehle über 16 KiB vorher; die TF2/TF3-Hooks (`bash`, `onFailure: continue`) haben keine solche Grenze, ein Befehl in dieser Länge geht dort bei Zeitüberschreitung ungeprüft durch (Pipe-Ketten sind seit Review R1-2 linear).
- Ein getipptes `/security-audit` nach einem abgebrochenen Audit derselben Session wird bis zum Endbefehl mit „läuft schon“ abgelehnt, solange der `skill`-Hook bei Slash-Befehlen nicht feuert (Schritt 0 des Skills nennt das). Wiederholt das Modell Schritt 0 mitten im Lauf (Kompaktierung), bricht es laut Skilltext nicht ab.
- Ein getipptes `/<skill>` löst kein PreToolUse aus. Den Wechsel zwischen den vier Skills leistet allein der Startbefehl des neuen Skills. Fehlt nach `feature-file` der Endbefehl **und** überspringt ein getipptes `/auto-feature` seinen Startbefehl, bleibt die Marke von `feature-file` aktiv, und `NS-ANSAGE` fragt bei Commit und Push nach (Ausweg in der Meldung).
- Lädt eine Session `auto-feature` trotz Lesehinweis per Skill-Werkzeug, entsteht eine schwache Marke: wirksam, wenn kein anderer Lauf aktiv ist.
- Nicht erkannt: Schreiben per `cp`, `mv`, `python -c` und Skripten, git-Aliasse.
- Eine Argumentzeile, die genau `NS_ARGUMENTE` lautet, beendet den Heredoc des Startbefehls vorzeitig.
- Der erste Werkzeugaufruf nach einem Skill-Aufruf kann laufen, bevor `once` die Marke angelegt hat (Hooks laufen parallel); im Normalfall ist er der Startbefehl. Bei `security-audit` gilt das auch für einen parallel zu `Skill(security-audit)` abgesetzten Bash-Aufruf: Zwischen dem Ende der alten Marke (`skill`) und der schwachen Marke (`once`) ist `npm --version` gemessen in 5 von 20 Läufen durchgegangen. Nicht behoben (der Aufruf ist ein bewusster Neustart durch das Modell, der Endbefehl ist ohnehin frei).
- Nach `/clear`, `/resume` oder einem Neustart der App sind die Skill-Hooks fort; die Marke bleibt liegen und wirkt bis zum nächsten Skill-Aufruf nicht. Ebenso laufen Sessions, die einen Skill vor dem Merge geladen haben, ohne Wächter und ohne Marke, bis sie ihn erneut aufrufen.
- Die Hook-Befehle zeigen auf `$HOME/.claude/skills/auto-feature/hooks/`, also auf den Haupt-Checkout. Fehlt dort `hauptsession.py` (Branch-Wechsel im Haupt-Checkout bei laufender Session, fehlender Symlink `~/.claude/skills/auto-feature`), endet jeder Hook-Aufruf mit Exit 2 (so meldet Python ein fehlendes Skript) und blockt `bash`, `agent`, `edit`, `skill` und `once` der Session, bis die Datei wieder da ist oder `/clear` die Hooks entfernt. `onFailure` gilt laut Claude-Code-Doku nur für Fehlschläge (Hook startet nicht, Exit-Code außer 0 und 2, Timeout); Exit 2 ist ein Block, `continue` fängt ihn nicht ab.
- Ob `ask` unter `bypassPermissions` und `acceptEdits` erhalten bleibt, ist nicht abschließend belegt.
- Verdacht, vor TF2 vorhanden: Claude Code ersetzt `$N` im Skill-Rumpf; dann wäre im gerenderten Text von `auto-feature` jedes `$1` bis `$9` verändert (die Tests lesen die Dateien, nicht den gerenderten Text). Die awk-Rezepte sind seit TF3 durch `pr-check.py` ersetzt; betroffen wäre nur noch der Startbefehl mit `$ARGUMENTS`.
- `NS-PR`/`NS-BRANCH` (TF3): Stirbt der `pr`-Prozess oder überschreitet er 30 s, geht `gh pr create` ungeprüft durch. Ein `--body` mit `$` oder Backtick ist unlesbar. Nicht gesehen werden `GH_REPO=… gh pr create`, `… | xargs gh pr create`, ein PR über die API (`gh api -X POST repos/<o>/<r>/pulls …`), Wortteilung unquotierter Werte, gh-Aliasse, Branches, die anders entstehen (`gh pr checkout`, git-Aliasse, `git fetch origin a:b`), und die DWIM-Anlage aus einem Remote-Branch. Weitere Grenzen: Spec TF3, Abschnitt 8.

Ein falsch geschriebener Hook-Eintrag im Frontmatter (Modus, Skillname im Befehl, `onFailure`, `once`) lässt die CLI den Skill ohne Hooks laden oder einen Wächter still ausfallen: `test_hookpfade.py` vergleicht den ganzen `hooks:`-Block jedes Skills mit der Soll-Tabelle oben. Tests: `/usr/bin/python3 -m unittest discover -s auto-feature/hooks -p 'test_*.py'` (wie oben).

## Laufzeitannahmen

Die Skills sind nicht als generisches NPM-Paket aufgebaut, sondern als
Prompt-Dateien plus Hilfsartefakte fuer eine agentische Laufzeitumgebung.

Insbesondere `gpt-image-skill` erwartet in seiner aktuellen Form:
- eine Skill-Installation unter `/home/claude/<skill-name>/`
- einen Output-Ordner unter `/mnt/user-data/outputs/`
- eine Laufzeit, die Shell-Kommandos und Dateipraesentation im Chat unterstuetzt

`seo-geo-writer` setzt zusaetzlich eine Umgebung voraus, in der Webrecherche
moeglich ist, weil der Skill explizit auf aktuelle Suchergebnisse, Daten,
Studien und Quellen aufbaut.

Wenn du die Skills in einer anderen Umgebung einsetzen willst, musst du
insbesondere Pfade und Ausgabehandling anpassen.

## Pflegehinweise

- `SKILL.md` ist jeweils die kanonische Quelle fuer Trigger und Workflow.
- Support-Dateien in `references/` und Scripts muessen zur `SKILL.md` passen.
- **Keine Retro-Regeln.** Die Retro, die aus Review-Befunden Fehlerklassen-Kandidaten für neue Prüfpunkte ableitete, ist seit 2026-11-12 abgeschaltet. Ihr Material waren Fehler, die Reviews und Härtung schon gefangen hatten. Mehr Regeln in den Skills kosten in jedem Lauf Aufmerksamkeit und Tokens, ohne nachweisbar zu helfen. Gelernt wird nur noch aus Ausreißern, also Produktionsbugs und Kundenrückmeldungen, die auf einen Fehler zurückgehen. Daraus folgt bevorzugt eine deterministische Prüfung im betroffenen Repo (Regressionstest, Lint-Regel, CI-Schritt), keine neue Prosa-Regel im Skill. Die bisherigen Kandidaten liegen als Archiv in `~/.claude/fehlerklassen/kandidaten.md`.
- **Keine Tests auf den Wortlaut der Skills.** Kein Test liest den Rumpf einer `SKILL.md`, einer Datei unter `references/` oder eines Agent-Typs und prüft dessen Text (Sätze, Überschriften, Inline-Code). Tests prüfen Hooks und Skripte mit konkreten Eingaben. Entschieden vom User am 2026-12-10; entfernt wurden `test_briefing_befehle.py`, `test_hauptsession_befehle.py`, `test_audit_befehle.py` und `security-audit/scripts/test_skill_text.py`.
- **Prüfung vor Prosa.** Neue Regeln, die sich ohne Urteil am Werkzeugaufruf, am Repo-Zustand oder an einer Datei entscheiden lassen, entstehen zuerst als Prüfung (Hook oder Skript), Prosa nur für Urteile. Eine neue Regel-ID braucht einen Test in `auto-feature/hooks/`. Bei einer neuen Regel-ID oder einer Änderung der git-Liste sind alle Stellen mitzuziehen: die vier `agents/*.md`, `auto-feature/SKILL.md` (beide Briefings, Spec-/Plan-Review und Task-Review), `pr-review-loop/SKILL.md` Punkt 4 und die Tabelle im README. Für eine neue Regel der Skill-Hooks zusätzlich der Satz mit Regel-ID im Skilltext und die Tabellen im Abschnitt „Skill-Hooks der Workflow-Skills“.
