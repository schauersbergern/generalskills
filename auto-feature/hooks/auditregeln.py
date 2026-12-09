"""Gemeinsame Audit-Regeln von `security-audit` für Hauptsession und Subagenten (TF4 Spec § 4.3, § 4.4).

Reine Prüffunktionen ohne Zustand: Sie bekommen Eingabe und `daten` der Lauf-Marke (`skill_ordner`, `ausgabe`, `arbeitskopie`)
und liefern `(regel, text)` bei einem Verstoß, sonst `None`. `text` ist der Rest der Meldung nach `<REGEL>: `
(`<was> (<Ort>). Stattdessen: <Ersatz>.`). Ob eine Audit-Marke aktiv ist, die Meldung am Ende und das fail-closed
`NS-HOOK` bei eigenen Fehlern entscheiden `hauptsession.py` und `subagent.py`; dieses Modul wird erst nach dem Fund einer aktiven
Marke importiert, damit ein Importfehler nur den Audit sperrt (Spec § 4.4, R1-K8).

Nur Standardbibliothek, läuft unter `/usr/bin/python3` 3.9.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import unicodedata
from urllib.parse import unquote

import marke
import shellzerlegung

# NS-WERKZEUG: Werkzeuge der Hauptsession, die ein Audit braucht; alles andere ist gesperrt (Spec § 4.3 `audit-werkzeug`).
WERKZEUGE_HAUPT = frozenset({"Bash", "Monitor", "Read", "Grep", "Glob", "Write", "Edit", "MultiEdit", "Agent", "Task", "Skill",
                             "TodoWrite", "TaskCreate", "TaskUpdate", "TaskList", "TaskGet", "ToolSearch"})
PRAEFIX_HAUPT = ("mcp__ccd_turn__",)       # Aufgabenliste der App, keine Shell
WERKZEUGE_SUB = frozenset({"Read", "Grep", "Glob", "Bash", "Write", "Edit", "MultiEdit", "TodoWrite", "ToolSearch",
                           "SubagentHandback"})
NETZ_WERKZEUGE = frozenset({"WebFetch", "WebSearch"})
# NS-HOST (Grundregel 2): Befehle, die Kundencode auf dem Host ausführen.
HOST_BEFEHLE = frozenset({"npm", "npx", "pnpm", "yarn", "bun", "node", "tsc", "prisma", "deno", "corepack"})
# NS-SKRIPT: die Skripte des Skills, mit `dynamisch` zusätzlich `replay` und `pentest`; ein einzelner einfacher Befehl sind
# nur die, die Kundencode oder Netz anfassen (`bericht.py … && ls` bleibt frei).
SKILL_SKRIPTE = ("bericht", "kundenbericht", "lieferkette", "ki", "poc")
DYNAMISCHE_SKRIPTE = ("replay", "pentest")
EINZEL_SKRIPTE = ("poc", "lieferkette", "ki", "replay", "pentest")
MODELL_APIS = ("api.openai.com", "api.anthropic.com")
# Zeichenregel von `netzregel.ist_poc_aufruf` für einen einfachen Befehl: außerhalb von `'…'` kein Operator, keine Substitution.
_UNSICHER = frozenset(";&|<>$`(){}#\\\"!*")
_BASH_ERSATZ = "Bash nur für die Skripte des Skills, `agent-stats.py add` und `ls`"
# Obergrenze der Befehlslänge: Die Zerlegung wächst über `shlex` und ungeschlossene `$((` überlinear (1 MB in einem Wort: über 30 s,
# 64 KiB `$((1+…`: 10 s), und ein Hook, der in sein Zeitbudget läuft (`timeout: 10`, `onFailure: continue`), lässt den Aufruf
# ungeprüft durch. Bei 16 KiB braucht der schlimmste gemessene Fall unter 1 s. Kein vorgeschriebener Befehl kommt auch nur in die
# Nähe (`poc.py anfrage` bekommt Request-Dateien statt langer Argumente).
MAX_BEFEHL = 16 * 1024
# Pfadteil `.env…` (außer `.env.example`) am Anfang, nach `/` oder in einer Klammer-Alternative (`{a,.env}`, `[…]`).
_ENV_MUSTER = re.compile(r"(?:^|[/{,\[(|])\.env(?!\.example(?:$|[/,}\])|]))")


def _text(wert) -> str | None:
    """Der Wert, wenn er ein nichtleerer String ist, sonst `None`."""
    return wert if isinstance(wert, str) and wert else None


def _echt(pfad: str, eingabe: dict) -> str:
    """realpath; `~` am Anfang wird expandiert (ein Werkzeug, das es tut, läse oder schriebe sonst unbemerkt in `$HOME`), ein
    relativer Pfad gilt vom `cwd` der Eingabe (sonst vom Hook-Prozess) aus."""
    if pfad.startswith("~"):
        pfad = os.path.expanduser(pfad)
    basis = _text(eingabe.get("cwd")) or os.getcwd()
    return os.path.realpath(os.path.join(basis, pfad))


def _in_wurzel(pfad: str, wurzel: str) -> bool:
    """`pfad` ist `wurzel` oder liegt darunter (Grenze an `/`); beide sind realpaths."""
    return pfad == wurzel or pfad.startswith(wurzel.rstrip("/") + "/")


def _echt_unter(pfad: str, wurzel: str) -> bool:
    return pfad != wurzel and _in_wurzel(pfad, wurzel)


def _env_name(name: str) -> bool:
    """Beginnt der Name mit `.env` und ist nicht `.env.example`? (wie `gitkopie.py`: Secrets liest der Audit nie)"""
    return name.startswith(".env") and name != ".env.example"


# ---- NS-LESEN (Grundregel 4) -------------------------------------------------------------------------------------

def wurzeln(daten: dict, eingabe: dict) -> list:
    """Lese-Wurzeln als realpaths: `arbeitskopie` und `ausgabe` (sobald gesetzt), `<skill_ordner>/references`, die Datei
    `<skill_ordner>/SKILL.md` und `<dirname(transcript_path)>/<session_id>/tool-results` (die CLI legt große Werkzeugausgaben
    dort ab und verlangt ein Read). Ein Eintrag ist ein Ordner oder die eine Datei."""
    ergebnis = []
    for feld in ("arbeitskopie", "ausgabe"):
        pfad = _text((daten or {}).get(feld))
        if pfad:
            ergebnis.append(os.path.realpath(pfad))
    skill = _text((daten or {}).get("skill_ordner"))
    if skill:
        ergebnis.append(os.path.realpath(os.path.join(skill, "references")))
        ergebnis.append(os.path.realpath(os.path.join(skill, "SKILL.md")))
    transkript, sitzung = _text(eingabe.get("transcript_path")), _text(eingabe.get("session_id"))
    if transkript and sitzung:
        ergebnis.append(os.path.realpath(os.path.join(os.path.dirname(transkript), sitzung, "tool-results")))
    return ergebnis


def _muster_verstoss(muster: str, feld: str) -> str | None:
    """Pfadmuster (Glob `pattern`, Grep `glob`): `..`, absoluter Pfad oder `~` umgehen `path`, ein `.env…`-Teil liest Secrets."""
    teile = re.split(r"[/\\]", muster)
    if muster.startswith(("/", "\\", "~")) or ".." in teile:
        return f"Pfadmuster {muster!r} verlässt den Suchpfad ({feld})"
    if _ENV_MUSTER.search(muster):
        return f"Pfadmuster {muster!r} trifft `.env`-Dateien ({feld})"
    return None


def pruefe_lesen(eingabe: dict, daten: dict):
    """NS-LESEN für Read (`file_path`), Grep und Glob (`path`, immer gesetzt)."""
    werkzeug = eingabe.get("tool_input") or {}
    name = eingabe.get("tool_name")
    feld = "file_path" if name == "Read" else "path"
    erlaubt = wurzeln(daten, eingabe)
    ersatz = "nur unter " + ", ".join(erlaubt) + " lesen, Grep und Glob immer mit `path`"
    pfad = _text(werkzeug.get(feld))
    if pfad is None:
        return "NS-LESEN", f"{feld} fehlt ({feld}). Stattdessen: {ersatz}."
    echt = _echt(pfad, eingabe)
    if not any(_in_wurzel(echt, wurzel) for wurzel in erlaubt):
        return "NS-LESEN", f"Lesen außerhalb der erlaubten Wurzeln: {echt} ({feld}). Stattdessen: {ersatz}."
    if _env_name(os.path.basename(pfad.rstrip("/"))) or _env_name(os.path.basename(echt)):
        return "NS-LESEN", (f".env-Datei {echt} ({feld}). Stattdessen: Secrets nie lesen; `.env.example` zeigt die Schlüssel.")
    schluessel = {"Glob": "pattern", "Grep": "glob"}.get(name)     # Greps `pattern` ist ein Inhalts-Regex und bleibt ungeprüft
    muster = werkzeug.get(schluessel) if schluessel else None
    if isinstance(muster, str):
        grund = _muster_verstoss(muster, schluessel)
        if grund:
            return "NS-LESEN", f"{grund}. Stattdessen: ein Muster ohne `..`, absolute Pfade und `.env…` unter `path`."
    return None


# ---- NS-AUSGABE, NS-TYP, NS-NETZ, NS-WERKZEUG --------------------------------------------------------------------

def pruefe_schreiben(pfad, daten: dict, eingabe: dict | None = None):
    """NS-AUSGABE: das Ziel muss (nach realpath) echt unter `daten.ausgabe` liegen."""
    ersatz = "Write nur im Ausgabeordner; vorher `setze … ausgabe` (Schritt 1 von `security-audit`)"
    ausgabe = _text((daten or {}).get("ausgabe"))
    ziel = _text(pfad)
    if ziel is None:
        return "NS-AUSGABE", f"Schreibziel fehlt (file_path). Stattdessen: {ersatz}."
    if ausgabe is None:
        return "NS-AUSGABE", f"Schreiben vor `setze ausgabe` (file_path). Stattdessen: {ersatz}."
    echt = _echt(ziel, eingabe or {})
    if not _echt_unter(echt, os.path.realpath(ausgabe)):
        return "NS-AUSGABE", f"Schreiben außerhalb des Ausgabeordners: {echt} (file_path). Stattdessen: {ersatz}."
    return None


def pruefe_agent(tool_input: dict):
    """NS-TYP: nur `opus-xhigh`, ohne `isolation` (`worktree` legte einen Worktree im geprüften Repo an, `remote` liefe in
    der Cloud)."""
    typ = tool_input.get("subagent_type")
    ersatz = "nur `opus-xhigh` ohne `isolation`; fehlt der Typ, den Audit abbrechen"
    if typ != "opus-xhigh":
        return "NS-TYP", f"Agent-Typ {typ!r} (subagent_type). Stattdessen: {ersatz}."
    if tool_input.get("isolation") not in (None, ""):
        return "NS-TYP", f"Agent mit isolation {tool_input['isolation']!r} (isolation). Stattdessen: {ersatz}."
    return None


def pruefe_netz(tool_name) -> tuple:
    """NS-NETZ für `WebFetch` und `WebSearch`: im Audit immer gesperrt."""
    return "NS-NETZ", (f"Netzwerkzeug {tool_name} ({tool_name}). Stattdessen: kein Netz im Audit; Wissen steht in `references/`, "
                       "was fehlt, als Lücke im Bericht nennen.")


def pruefe_werkzeug(tool_name, tool_input: dict, rolle: str):
    """NS-WERKZEUG (`rolle` `haupt` oder `sub`): nur die Werkzeuge des Audits; `Skill` nur mit einem der fünf Workflow-Skills
    (ein anderer liefe als Subagent ohne Audit-Hooks); Netzwerkzeuge melden `NS-NETZ`."""
    if tool_name in NETZ_WERKZEUGE:
        return pruefe_netz(tool_name)
    if rolle == "sub":
        frei = tool_name in WERKZEUGE_SUB
    else:
        frei = tool_name in WERKZEUGE_HAUPT or (isinstance(tool_name, str) and tool_name.startswith(PRAEFIX_HAUPT))
        if frei and tool_name == "Skill":
            frei = (tool_input or {}).get("skill") in marke.WORKFLOW_SKILLS
    if frei:
        return None
    # Aus den Konstanten statt von Hand: Eine Liste, der `Agent` oder `SubagentHandback` fehlt, hielte die Session von ihrem Auftrag ab.
    # `Monitor` bleibt aus der Liste: Es passiert diesen Modus, `audit-bash` sperrt es aber immer (NS-SKRIPT).
    erlaubt = ", ".join(sorted((WERKZEUGE_HAUPT - {"Monitor"}) if rolle == "haupt" else WERKZEUGE_SUB))
    if rolle == "haupt":
        erlaubt += " (Skill nur mit den Workflow-Skills, Agent nur `opus-xhigh`) und die Aufgabenliste der App"
    return "NS-WERKZEUG", f"Werkzeug {tool_name!r} (tool_name). Stattdessen: im Audit nur {erlaubt}."


# ---- NS-HOST, NS-NETZ, NS-SKRIPT für Bash (Spec § 4.3, § 4.4) -------------------------------------------------------

_NETZREGEL: dict = {}


def lade_netzregel():
    """`netzregel` aus `<hooks>/../../security-audit/scripts/netzregel.py`, per Dateipfad geladen (kein `sys.path`: ein
    gleichnamiges Modul im Arbeitsverzeichnis des Hooks bliebe ohne Wirkung). Läuft unter `/usr/bin/python3` 3.9."""
    if "modul" not in _NETZREGEL:
        pfad = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "security-audit", "scripts", "netzregel.py")
        spec = importlib.util.spec_from_file_location("netzregel", pfad)
        modul = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modul)
        _NETZREGEL["modul"] = modul
    return _NETZREGEL["modul"]


def _kurz(text) -> str:
    """Text für Meldungen: gekürzt, Steuerzeichen als Escape."""
    return json.dumps(str(text)[:80], ensure_ascii=True)


def _skript(grund: str):
    """Block `NS-SKRIPT` mit dem Grund (`<was> (<Ort>)`) und dem Ersatz."""
    return "NS-SKRIPT", f"{grund} (command). Stattdessen: {_BASH_ERSATZ}."


def pruefe_host(befehle):
    """NS-HOST: ein Teilbefehl in Befehlsposition (nach den Wrappern von `shellzerlegung`) mit einem Host-Befehl; Argumente
    eines anderen Befehls (`poc.py ausfuehren -- node -e …`) sind keine Befehlsposition."""
    for b in befehle:
        if b.name in HOST_BEFEHLE:
            return "NS-HOST", (f"Host-Befehl {b.name!r} (command). Stattdessen: Kundencode nur im Container über "
                               "`poc.py ausfuehren -- <befehl>`, nie auf dem Host.")
    return None


def _nennt_modell_api(befehl: str) -> bool:
    text = unquote(befehl).lower()
    for zeichen in "\\'\"":
        text = text.replace(zeichen, "")
    return any(api in text for api in MODELL_APIS)


def pruefe_netz_bash(befehl: str, skriptaufruf):
    """NS-NETZ (Grundregel 3) auf dem ganzen Rohtext. Ist der Befehl ein einfacher `poc.py`-Aufruf (`skriptaufruf` `poc`),
    zählen nur nicht erlaubte Hosts, sonst ist jede URL ein Verstoß (`netzregel.verstoesse_bash`). Eine echte Modell-API
    steht in keinem Befehl."""
    netzregel = lade_netzregel()
    if skriptaufruf == "poc":
        verstoesse = [f"poc.py-Aufruf mit nicht erlaubtem Host: {_kurz(host)}" for host in netzregel.verstoesse_poc(befehl)]
    else:
        verstoesse = list(netzregel.verstoesse_bash(befehl, []))
    if not verstoesse and _nennt_modell_api(befehl):
        verstoesse = ["Modell-API (api.openai.com, api.anthropic.com) im Befehl"]
    if not verstoesse:
        return None
    return "NS-NETZ", (f"{verstoesse[0]} (command). Stattdessen: kein Netz außer über `poc.py` zu app, db, llm, localhost, "
                       "127.0.0.1, ::1, 0.0.0.0; keine echte Modell-API.")


def _text_zeichen(zeichen: str) -> bool:
    """Darf `zeichen` (nicht druckbares ASCII) in `'…'` stehen? Buchstaben, Zahlen, Marken (zerlegte Umlaute), Satz- und
    Sonderzeichen aller Schriften (`Kunden/Müller`): ja. Steuer- und Formatzeichen (Zeilenumbruch, Null-Breite, Bidi-Umschaltung),
    Leerzeichen anderer Art und Zeichen, die Unicode (NFKC) zu ASCII faltet (Vollbreite `ａ`, `²`): nein, denn ein Werkzeug, das
    normalisiert, läse dort ASCII-Operatoren oder Hosts, die die Netzregel nicht sieht. In `'…'` gibt es sonst keine Syntax."""
    if ord(zeichen) <= 0x7F or unicodedata.category(zeichen)[0] not in "LMNPS":
        return False
    return not unicodedata.normalize("NFKC", zeichen).isascii()


def einfacher_skriptaufruf(befehl, skill_ordner, skripte):
    """Name des Skripts (aus `skripte`), wenn `befehl` ganz ein einfacher Aufruf `python3 -I <skill_ordner>/scripts/<s>.py …`
    ist, sonst `None`. Einfach heißt: nur druckbares ASCII (in `'…'` zusätzlich Nicht-ASCII-Text, siehe `_text_zeichen`) und
    außerhalb von `'…'` keines der Zeichen `; & | < > $ ` ( ) { } #
    \\ " ! *` (Zeichenregel von `netzregel.ist_poc_aufruf`, also kein `&&`, `|`, `;`, keine Umleitung, `$(…)`, Backtick). Der
    Skriptpfad ist absolut (oder `~/`) und gleicht nach realpath dem Skript unter `<skill_ordner>/scripts/` (kein `_POC_ANFANG`:
    der Ordner heißt nicht zwingend `security-audit`)."""
    if not isinstance(befehl, str) or _text(skill_ordner) is None:
        return None
    in_einfach = False
    for zeichen in befehl:
        if not 0x20 <= ord(zeichen) <= 0x7E and not (in_einfach and _text_zeichen(zeichen)):
            return None
        if zeichen == "'":
            in_einfach = not in_einfach
        elif not in_einfach and zeichen in _UNSICHER:
            return None
    if in_einfach:
        return None
    try:
        woerter = shlex.split(befehl)
    except ValueError:
        return None
    if len(woerter) < 3 or woerter[0] != "python3" or woerter[1] != "-I":
        return None
    pfad = os.path.expanduser(woerter[2]) if woerter[2].startswith("~/") else woerter[2]
    if not os.path.isabs(pfad):
        return None
    echt = os.path.realpath(pfad)
    for skript in skripte:
        if echt == os.path.realpath(os.path.join(skill_ordner, "scripts", skript + ".py")):
            return skript
    return None


def zuweisung_in_expansion(befehl: str):
    """Die erste Expansion im Befehlstext, die eine Variable setzen kann: `$((…))`, `$[…]` und `${…=…}` (auch `:=`, `::=` und
    `${a[X=1]}`), sonst `None`. `reine_zuweisungen` sieht nur `NAME=wert`; `$((PATH=0))` im Argument setzt `PATH` bzw. `HOME`
    ebenso, und die Shell löst danach `python3` über `./0/python3` im Repo auf. Ein vorgeschriebener Befehl braucht nichts davon.
    Darum gilt eine Zeichenregel auf dem GANZEN Text, ohne Quote-Zustand: `$((` und `$[` überall, `${` mit einem `=` irgendwo
    dahinter. Ein nachgebauter Quote-Automat (`"…"`, `$'…'`, Kommentare, Heredocs, verschachtelte `}`) hätte jede Abweichung von
    der Shell als Lücke: ein `'`, das die Shell nicht als Quote liest, blendete den Rest aus (Review R1-1, Runde 2)."""
    for muster in ("$((", "$["):
        stelle = befehl.find(muster)
        if stelle >= 0:
            return muster
    stelle = befehl.find("${")
    if stelle >= 0 and "=" in befehl[stelle:]:
        return _kurz(befehl[stelle:stelle + 12])
    return None


def _statistik_skripte() -> set:
    """realpaths der erlaubten `agent-stats.py`: `~/.claude/skills/auto-feature/scripts/` und das neben dem Hook-Skript."""
    heim = os.path.join(os.path.expanduser("~"), ".claude", "skills", "auto-feature", "scripts", "agent-stats.py")
    neben = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "agent-stats.py")
    return {os.path.realpath(heim), os.path.realpath(neben)}


def _echt_in(pfad: str, verz):
    """realpath von `pfad` (relativ vom Verzeichnis des Befehls aus); `None`, wenn ein relativer Pfad kein Verzeichnis hat."""
    if not os.path.isabs(pfad) and not verz:
        return None
    return os.path.realpath(os.path.join(verz or "/", pfad))


def _umleitung_frei(ziel, verz, ausgabe) -> bool:
    """Umleitungen nur nach `/dev/null` oder echt unter der Ausgabe."""
    if ziel is None:
        return False
    if ziel == "/dev/null":
        return True
    echt = _echt_in(ziel, verz)
    return echt is not None and ausgabe is not None and _echt_unter(echt, os.path.realpath(ausgabe))


def _ls_pruefen(b, daten: dict, eingabe: dict):
    """`ls [optionen] <pfad>…`: mindestens ein Pfad, jeder gleich einer Lese-Wurzel oder darunter oder unter
    `<zustand>/lieferkette/` (`<zustand>` = Elternordner der Arbeitskopie), ohne `{`, `*`, `?`, `[`, `..`, Variable."""
    wurzeln_ = wurzeln(daten, eingabe)
    kopie = _text(daten.get("arbeitskopie"))
    if kopie:
        wurzeln_.append(os.path.join(os.path.dirname(os.path.realpath(kopie)), "lieferkette"))
    pfade, optionen_ende = [], False
    for arg in b.args:
        if arg is None:
            return _skript("`ls` mit einem Argument, das sich nicht statisch bestimmen lässt")
        if not optionen_ende and arg == "--":
            optionen_ende = True
        elif not optionen_ende and arg.startswith("-") and arg != "-":
            continue
        else:
            pfade.append(arg)
    if not pfade:
        return _skript("`ls` ohne Pfad")
    for pfad in pfade:
        if any(zeichen in pfad for zeichen in "{*?[") or ".." in pfad:
            return _skript(f"`ls` mit Muster oder `..` im Pfad {_kurz(pfad)}")
        echt = _echt_in(pfad, b.verz)
        if echt is None or not any(_in_wurzel(echt, os.path.realpath(wurzel)) for wurzel in wurzeln_):
            return _skript(f"`ls` außerhalb der Lese-Wurzeln: {_kurz(pfad)}")
    return None


def _statistik_pruefen(b, daten: dict):
    """`agent-stats.py add <datei> …`: `add` schreibt die ganze Datei neu, also muss sie echt unter der Ausgabe oder unter
    `~/.claude/agent-stats/` liegen (sonst umginge sie NS-AUSGABE)."""
    if len(b.args) < 3 or b.args[1] != "add" or b.args[2] is None:
        return _skript("`agent-stats.py` nur mit dem Unterbefehl `add` und einer Datei")
    echt = _echt_in(b.args[2], b.verz)
    wurzeln_ = [os.path.realpath(os.path.join(os.path.expanduser("~"), ".claude", "agent-stats"))]
    if _text(daten.get("ausgabe")):
        wurzeln_.append(os.path.realpath(daten["ausgabe"]))
    if echt is None or not any(_echt_unter(echt, wurzel) for wurzel in wurzeln_):
        return _skript(f"`agent-stats.py add` schreibt außerhalb des Ausgabeordners und von `~/.claude/agent-stats/`: "
                       f"{_kurz(b.args[2])}")
    return None


def _python_pruefen(b, befehl: str, daten: dict):
    """`python3 -I <skill>/scripts/<s>.py …` oder `python3 <agent-stats> add …`."""
    skill = daten["skill_ordner"]
    if len(b.args) < 2 or b.args[0] is None or b.args[1] is None:
        return _skript("`python3` ohne Skript")
    if b.args[0] != "-I":
        if os.path.realpath(_echt_in(b.args[0], b.verz) or "/") in _statistik_skripte():
            return _statistik_pruefen(b, daten)
        return _skript(f"`python3` ohne `-I` vor dem Skript des Skills ({_kurz(b.args[0])})")
    echt = _echt_in(b.args[1], b.verz)
    erlaubt = SKILL_SKRIPTE + (DYNAMISCHE_SKRIPTE if daten.get("dynamisch") is True else ())
    skript = next((s for s in SKILL_SKRIPTE + DYNAMISCHE_SKRIPTE
                   if echt == os.path.realpath(os.path.join(skill, "scripts", s + ".py"))), None)
    if skript is None:
        return _skript(f"Skript {_kurz(b.args[1])} liegt nicht unter `<Skill-Ordner>/scripts/` oder ist keines seiner Skripte")
    if skript not in erlaubt:
        return _skript(f"`{skript}.py` nur mit dem Schalter `dynamisch` (Argument des Skills)")
    if skript == "bericht" and b.args[2:3] == ["kontext"] and not daten.get("dynamisch") is True and any(
            arg is not None and arg.startswith("--d") for arg in b.args[3:]):
        return _skript("`bericht.py kontext --dynamisch` ohne den Schalter `dynamisch` (Argument des Skills)")
    if skript in EINZEL_SKRIPTE and einfacher_skriptaufruf(befehl, skill, (skript,)) != skript:
        return _skript(f"`{skript}.py` nur als einzelner einfacher Befehl (ohne `&&`, `||`, `|`, `;`, Umleitung, `$(…)`, "
                       "Backtick, Nicht-ASCII außerhalb von '…'; Pfad absolut)")
    return None


def _teilbefehl_pruefen(b, befehl: str, daten: dict, eingabe: dict):
    if b.env_zuw:
        return _skript(f"Zuweisung vor dem Kommando ({', '.join(sorted(b.env_zuw))})")
    for _operator, ziel, _roh in b.umleitungen:
        if not _umleitung_frei(ziel, b.verz, _text(daten.get("ausgabe"))):
            return _skript(f"Umleitung nach {_kurz(ziel if ziel is not None else _roh)} außerhalb von `/dev/null` und des "
                           "Ausgabeordners")
    if b.roh_name == "ls":
        return _ls_pruefen(b, daten, eingabe)
    if b.roh_name == "python3":
        return _python_pruefen(b, befehl, daten)
    return _skript(f"Kommando {_kurz(b.roh_name or '(keines)')} (nur wörtlich `python3` oder `ls`, ohne Pfad und Wrapper)")


def pruefe_audit_bash(befehl, cwd, daten: dict, eingabe: dict):
    """Modus `audit-bash` (Spec § 4.3): `Monitor` immer `NS-SKRIPT`; Bash: NS-HOST je Teilbefehl, NS-NETZ auf dem Rohtext,
    dann NS-SKRIPT: jeder Teilbefehl muss ein Skript des Skills (`python3 -I …`), `agent-stats.py add` oder `ls` sein, ohne
    Zuweisung, Wrapper und fremde Umleitung, und kein Name darf eine reine Zuweisung setzen. Nicht zerlegbar: `NS-SKRIPT`."""
    if eingabe.get("tool_name") == "Monitor":
        return _skript("Monitor startet Shells (tool_name)")
    if not isinstance(befehl, str) or not befehl.strip():
        return _skript("Befehl fehlt")
    if len(befehl) > MAX_BEFEHL:
        return _skript(f"Befehl länger als {MAX_BEFEHL} Zeichen: die Prüfung liefe in das Zeitbudget des Hooks")
    try:
        befehle = shellzerlegung.zerlege(befehl, cwd if cwd is not None else os.getcwd(), dict(os.environ))
        zuweisungen = shellzerlegung.reine_zuweisungen(befehl)
    except shellzerlegung.NichtZerlegbar:
        befehle = zuweisungen = None
    if befehle is not None:
        treffer = pruefe_host(befehle)
        if treffer:
            return treffer
    skill = daten["skill_ordner"]
    treffer = pruefe_netz_bash(befehl, einfacher_skriptaufruf(befehl, skill, ("poc",)))
    if treffer:
        return treffer
    if "\\\n" in befehl:
        # Die Shell entfernt Backslash + Zeilenumbruch vor der Expansion: `$\<NL>[PATH=0]` enthält kein Muster von
        # `zuweisung_in_expansion` und setzt trotzdem `PATH`. Kein vorgeschriebener Befehl braucht sie; ganz sperren, wie
        # `einfacher_skriptaufruf` und der Subagent es schon tun, statt noch ein Muster zu erkennen.
        return _skript("Zeilenfortsetzung (Backslash vor einem Zeilenumbruch; die Shell entfernt sie vor der Expansion)")
    if befehle is None:
        return _skript("Befehl lässt sich nicht zerlegen")
    expansion = zuweisung_in_expansion(befehl)
    if expansion:
        return _skript(f"Expansion {expansion}, die eine Variable setzen kann (Arithmetik, `${{…=…}}`; `PATH` und `HOME` ändern, was "
                       "`python3` startet)")
    if zuweisungen:
        return _skript(f"Zuweisung als eigener Teilbefehl ({', '.join(sorted(zuweisungen))}; `HOME` und `PYTHONPATH` "
                       "ändern, was Python lädt)")
    for b in befehle:
        treffer = _teilbefehl_pruefen(b, befehl, daten, eingabe)
        if treffer:
            return treffer
    return None
