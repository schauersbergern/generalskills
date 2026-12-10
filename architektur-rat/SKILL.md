---
name: architektur-rat
description: Use only when the user explicitly asks for an "Architektur-Rat" or for two independent agent opinions (Pragmatiker, Risiko) on an open, hard-to-reverse code or operations decision. Research and development skill, not part of any workflow; never invoke it on your own from auto-feature, pr-review-loop or another skill.
argument-hint: <Frage oder Spec-Abschnitt>
---

# Architektur-Rat

Starte den Rat nur auf ausdrücklichen Wunsch des Users, nie von dir aus, auch nicht aus einem anderen Skill oder Workflow heraus.

**Kern:** Zwei frische Subagenten bewerten dieselbe offene Entscheidung unabhängig: **Pragmatiker** und **Risiko**. Die Hauptsession entscheidet und dokumentiert beide Voten. Die Voten sind keine Abstimmung und ersetzen kein Spec-Review.

## Auslöser

Der Rat tritt nur auf Wunsch des Users zusammen. Sinnvoll ist er, wenn **alle drei** Bedingungen gelten:

1. **Offen:** Die Frage ist weder im Feature-File (`Entschieden`, falls es eins gibt) noch durch `CLAUDE.md` oder Vorgaben des Users vorgegeben.
2. **Code oder Betrieb:** Was Kunden oder Nutzer sehen oder bemerken, entscheidet der User, nie der Rat. Dazu gehören auch Anmeldewege und Rechte, die Nutzer bemerken, sowie Kosten und Anbieterwahl.
3. **Schwer umkehrbar:** Die Option, die du ohne Rat wählen würdest, fällt in eine dieser Klassen:

| Klasse | Löst aus | Löst nicht aus |
|---|---|---|
| Bestandsdaten | Migration, die vorhandene Zeilen umschreibt, löscht oder einschränkt: Backfill, NOT NULL auf Bestand, Typ- oder Schlüsselwechsel, Spalte oder Tabelle entfernen, neuer Unique-/Check-/FK-Constraint auf Bestand, Umzug von Daten oder Dateien | neue Tabelle; neue Spalte, nullable oder mit konstantem Default |
| Vertrag nach außen | Schnittstelle oder persistiertes Format, das außerhalb des Deploys gelesen wird: öffentliche API, Webhook, Offline-Queue oder IndexedDB-Schema, Storage-Key-Schema, Export-Format | rein additive, optionale Felder |
| Auth und Rechte | Anmeldeweg, Sitzungsart, Rollen- oder Scope-Modell (Org, Besitzer) | Bibliothekswahl hinter unverändertem Modell |
| Datenhaltung | wie Nutzerdaten gelöscht oder überschrieben werden: Hard- oder Soft-Delete, Kaskaden, Aufbewahrung im Log | interne Caches, abgeleitete Daten, die sich neu erzeugen lassen |

## Ablauf

1. **Briefing** (für beide wörtlich gleich, ohne eigene Vorliebe der Hauptsession):
   - Frage in einem Satz
   - 2–3 Optionen, „weitere sind erlaubt“
   - Vorgaben wörtlich aus dem Feature-File (`Entschieden`, `Default`, betroffene DoD-IDs), sonst aus Spec oder Vorgaben des Users; Pfad der Repo-`CLAUDE.md`
   - Ist-Stand mit Pfaden und Repo-Pfad
   - Verbote: nichts ändern, keine schreibenden git-Befehle, keine Subagenten (NS-AGENT)
2. **Beide in einer Nachricht parallel starten**, jeweils `Agent(subagent_type: "sonnet-high", model: "sonnet")`, Briefing plus Rolle:
   - **Pragmatiker:** „Empfiehl die einfachste Option, die alle DoD-Punkte und Vorgaben erfüllt. Prüfe gegen den Code, was sie wirklich kostet und was eine spätere Änderung kosten würde.“
   - **Risiko:** „Prüfe jede Option gegen den Code auf Fehlermodi, Datenverlust, Sicherheit, Lock-in und Migrationspfad: Wie käme man zurück? Lies dafür auch die Quellen der beteiligten Bibliotheken.“
3. **Ausgabe je Votum**, höchstens 25 Zeilen:
   ```
   **Empfehlung:** <Option> – <ein Satz>
   **Gründe:** 1. … 2. … 3. … (je mit Datei:Zeile; Unbelegtes als „Verdacht“)
   **Umkehrbar machen:** <was einen späteren Wechsel billig hält: Adapter, Flag, erst additiv migrieren, Doppelschreiben …>
   **Knackpunkt:** <die Annahme, an der die Empfehlung scheitert, und wie man sie prüft>
   **Nutzersichtbar:** <Folgen, die Kunden oder Nutzer bemerken, oder „keine“>
   ```
4. **Entscheiden:** Die Hauptsession prüft die Belege der Voten gegen den Code (`superpowers:receiving-code-review`) und entscheidet. Bei Dissens begründet sie, welcher Knackpunkt schwerer wiegt. Übernommene Maßnahmen zur Umkehrbarkeit und Knackpunkte werden Anforderungen der Spec bzw. des Entscheidungsdokuments des Aufrufers. Ein Punkt unter „Nutzersichtbar“, den Feature-File und Vorgaben des Users nicht decken, wird nicht entschieden. Gibt es ein Entscheidungsdokument (z. B. die Spec), steht er dort als Default mit `offen: <Frage>` und geht als offene Frage an den User. Ohne Entscheidungsdokument geht er nur als offene Frage an den User. Das Feature-File selbst wird nicht geändert.
5. **Dokumentieren** in der Spec bzw. dem Entscheidungsdokument des Aufrufers, Abschnitt „Entscheidungen/Annahmen“ falls vorhanden, sonst im Bericht an den User:
   ```
   - **<Frage>** (Architektur-Rat, Klasse <…>): gewählt <Option>, weil <…>.
     - Pragmatiker: <Empfehlung> – Knackpunkt <…>
     - Risiko: <Empfehlung> – Knackpunkt <…>
     - Übernommen: <Maßnahmen>; verworfen: <Punkt> (<Grund>)
     - Wirkung: <eine oder mehrere, mit `+` verbunden: Wahl geändert | Anforderung ergänzt | offen: ergänzt | keine>
   ```
6. **Agent-Statistik** nach `auto-feature`, Abschnitt „Agent-Statistik“ (`~/.claude/skills/auto-feature/SKILL.md` lesen (Read), nicht per Skill-Werkzeug laden): Rollen `Rat-Pragmatiker` und `Rat-Risiko`. In die Spalte `angenommen` kommt die Wirkung aus Schritt 5 als Freitext (`--angenommen "<Text>"`), bei mehreren mit `+` verbunden.
