"""Shell-Parser der Hook-Regeln (Spec § 4.3): zerlegt einen Bash-Befehl in einfache Befehle.

Herkunft: `bash-guard.py` (agentic-guardrails, `vorlagen/claude/hooks/`): `zerlege_roh`, `tokens`,
`einfache_befehle`, `kommando_kern` mit `WRAPPER`, `expandiere`, `shell_skript` und das `analysiere`-Gerüst mit
Subshell-Kontext. Weggelassen sind die SQL-, DB-, `rm`-Ziel- und git-Teile. Geändert gegenüber dem Vorbild:

- `einfache_befehle` merkt sich je Befehl den vorangehenden Trenner (`&&`, `||`, `;`, `|`, `&`, Zeilenumbruch).
- `$(…)`, Backticks und `$((…))` zerlegen den äußeren Befehl nicht mehr: Die Substitution wird im Text durch eine
  Marke ersetzt und ist ein unbestimmtes Wort (`None`) des äußeren Befehls. Ihr Inhalt läuft als eigenes Skript
  (eigener Kettenanfang, zählt nicht zur äußeren Kette), mit dem Verzeichnis des Befehls, in dem sie steht.
- `<(…)`/`>(…)` ist eine Subshell, kein Umleitungsziel.
- Je Befehl: `kette_erster`, `kette_mehrere` und `alt_verz` (Spec § 10, R2-W2).
- Je Befehl `umleitungen`: die Ausgabe-Umleitungen `(operator, ziel, roh)` (TF2 Spec § 4.4). Eine Umleitung ohne Kommando
  (`> x.py`) oder nach einer Gruppe oder Schleife (`{ …; } > f`, `( … ) > f`, `done > f`, `fi > f`, `esac > f`) ergibt
  einen `Befehl` mit leerem Namen. Er zählt weder für `kette_erster` noch für `kette_mehrere` (TF1 unverändert).
- Operator ist nur ein unquotiertes Operatorzeichen (`Operator` aus `tokens`): `'<'`, `"|"` und `\\;` sind Wörter und
  verschlucken keine echte Umleitung dahinter.
- `gesetzte_variablen` liefert die Namen, die irgendwo im Aufruf gesetzt werden (Spec § 4.5); `NAME=$(mktemp …)` ohne
  Pfadvorlage setzt `NAME` auf einen Platzhalter unter `$TMPDIR` oder `/tmp` (Spec § 9 W6, § 10).

Nur Standardbibliothek, läuft unter `/usr/bin/python3` 3.9.
"""
from __future__ import annotations

import os
import re
import shlex
from collections import namedtuple
from dataclasses import dataclass, field
from typing import Optional

from hookbasis import Blockiert

MAX_TIEFE = 5
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
RESERVIERT = {"{", "}", "if", "then", "else", "elif", "fi", "do", "done", "while", "until", "!"}
ZUWEISUNG = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)(\+?)=(.*)$", re.S)
KURZOPT = re.compile(r"^-[a-zA-Z]+$")
# Wörter, vor denen das eigentliche Kommando steht, mit ihren Optionen, die ein Argument nehmen.
WRAPPER = {
    "sudo": {"-u", "-g", "-p", "-C", "-D", "-h", "-U", "-r", "-t", "-T", "-R"},
    "doas": {"-u", "-C"},
    "command": set(),
    "builtin": set(),
    "exec": {"-a"},
    "nohup": set(),
    "nice": {"-n"},
    "time": set(),
    "caffeinate": {"-t", "-w"},
    "stdbuf": {"-i", "-o", "-e"},
    "env": {"-u", "-C", "-S", "-P"},
    "timeout": {"-s", "-k", "--signal", "--kill-after"},
}

# Bash-eigene Variablen: gelten immer als gesetzt (Spec § 10).
BASH_EIGENE = frozenset({"RANDOM", "PPID", "UID", "EUID", "OLDPWD", "PWD", "HOSTNAME", "SECONDS", "LINENO", "BASHPID",
                         "SHLVL", "HOME", "USER"})
KURZ_X = re.compile(r"^-[A-Za-z]*x")             # `declare/typeset/local -x`, `-gx`, `-xr`: exportiert wie `export`
DEKLARIERER = {"export", "local", "declare", "typeset", "readonly"}
BEZEICHNER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
MKTEMP_PRAEFIX = re.compile(r"[A-Za-z0-9._][A-Za-z0-9._-]*")

# Marke einer Substitution im Text: private Zeichen, die in keinem Befehl vorkommen und für shlex gewöhnliche
# Wortzeichen sind. Die Zahl indiziert die Liste der Skripte, die die Substitution ausführt.
MARKE_AUF = ""
MARKE_ZU = ""
MARKE = re.compile(MARKE_AUF + r"(\d+)" + MARKE_ZU)


class NichtZerlegbar(Exception):
    """Der Befehl lässt sich nicht zerlegen (offene Anführungszeichen, ungeschlossene Substitution o. ä.)."""


@dataclass
class Befehl:
    """Ein einfacher Befehl. `verz` und `alt_verz` gelten vor seiner Ausführung (bei `cd`: vor dem Wechsel)."""
    name: str                       # Basisname des Kommandos nach Zuweisungen und Wrappern
    args: list                      # expandierte Argumente, None = nicht statisch bestimmbar
    args_roh: list                  # Argumente nach Quote-Entfernung, unexpandiert
    verz: Optional[str]             # wirksames Verzeichnis, None = unbestimmbar
    alt_verz: Optional[str]         # Verzeichnis, falls ein davor gescheitertes `cd` nicht gewirkt hat
    kette_erster: bool              # erster Befehl des Skripts, der keine reine Zuweisung ist
    kette_mehrere: bool             # das Skript hat mindestens zwei einfache Befehle
    env_zuw: dict                   # `NAME=wert` vor dem Kommando
    exportiert: dict = field(default_factory=dict)   # vorher exportierte Variablen; None = Wert unbestimmbar
    # Ausgabe-Umleitungen `(operator, ziel, roh)`: `ziel` expandiert (None = nicht bestimmbar), `roh` nach der Quote-
    # Entfernung; `>`, `>>`, `>|`, `&>`, `&>>`, `n>`, `n<>`, `>&ziel` (Ziel kein Deskriptor), keine Eingabe-Umleitungen.
    umleitungen: list = field(default_factory=list)
    # Erstes Kommando- oder Wrapper-Wort unverändert (nach der Quote-Entfernung, mit Pfad, vor der Wrapper-Auflösung; `name` ist
    # der Basisname danach): `./bin/python3` und `env python3` sind hier nicht `python3` (TF4 Spec § 4.3). Leer ohne Kommando.
    roh_name: str = ""
    # `exit [n]` unmittelbar hinter `cd … ||`: der Fehlerzweig des `cd`; das Skript endet dort, später folgende Befehle
    # laufen nur nach einem gelungenen `cd`.
    cd_fehlerzweig: bool = False


# ---- Kontext und Pfade ----------------------------------------------------------------------------

class Kontext:
    """Was über den Befehl hinweg bekannt ist: Arbeitsverzeichnis, Variablen, Verzeichnis-Alternative."""

    def __init__(self, cwd, home, env):
        self.cwd = cwd              # str oder None (unbekannt)
        self.home = home
        self.env = env              # Umgebung des Hooks (für $TMPDIR, $USER …)
        self.vars = {"OLDPWD": None}    # Zuweisungen im selben Befehl; OLDPWD ist bis zum ersten cd unbestimmt (nicht der Wert des Hooks)
        self.alt = None             # Verzeichnis vor einem `cd` auf ein nicht existierendes Ziel
        self.alt_aktiv = False      # zwischen diesem `cd` und dem aktuellen Befehl stand mehr als `&&`
        self.nach_cd = False        # der vorige Befehl war dieses `cd`
        self.alt_tiefe = 0          # Klammertiefe in `cd … || { … }` (Befehle, die nur nach einem gescheiterten cd laufen)
        self.exportiert = {}        # per `export` ausgeführte Variablen (für Kindprozesse); None = Wert unbestimmbar
        self.cd_davor = False       # der vorige einfache Befehl war ein `cd` (auch auf ein vorhandenes Ziel)

    def kopie(self):
        k = Kontext(self.cwd, self.home, dict(self.env))
        k.vars = dict(self.vars)
        k.alt, k.alt_aktiv, k.nach_cd = self.alt, self.alt_aktiv, self.nach_cd
        k.exportiert = dict(self.exportiert)
        return k


VAR = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)(?::?-([^}]*))?\}|([A-Za-z_][A-Za-z0-9_]*))")


def expandiere(wort, ctx):
    """Expandiert ~ und $VAR. None, wenn etwas nicht statisch bestimmbar ist. Eine geschützte Tilde (`SCHUTZ_TILDE`: in Quotes
    oder nach Backslash geschrieben) wird nicht expandiert: am Wortanfang ist das Wort der relative Pfad `./~…`, sonst `~`."""
    wert = _expandiere(wort, ctx)
    if wert is not None and SCHUTZ_TILDE in wert:
        wert = ("./~" + wert[1:] if wert.startswith(SCHUTZ_TILDE) else wert).replace(SCHUTZ_TILDE, "~")
    return wert


def ohne_schutz(wort):
    """Der Text eines Worts mit der Tilde statt `SCHUTZ_TILDE`: für `args_roh`, Umleitungsziele und Skripte (`bash -c`, `eval`),
    die ein Kindprozess selbst expandiert."""
    return wort.replace(SCHUTZ_TILDE, "~")


def _expandiere(wort, ctx):
    if MARKE_AUF in wort or "`" in wort or "$(" in wort:
        return None
    if wort == "~" or wort.startswith("~/"):
        wort = ctx.home + wort[1:]
    elif wort.startswith("~"):
        return None
    fehlt = []

    def ersetze(m):
        name = m.group(1) or m.group(3)
        if name in ctx.vars:
            if ctx.vars[name] is None:              # Wert nicht bestimmbar (auch kein Standardwert `${x:-…}`)
                fehlt.append(name)
                return ""
            return ctx.vars[name]
        if name == "PWD" and ctx.cwd:
            return ctx.cwd
        if name == "HOME":
            return ctx.home
        if name in ctx.env:
            return ctx.env[name]
        if m.group(2) is not None:
            return m.group(2)
        fehlt.append(name)
        return ""

    wort = VAR.sub(ersetze, wort)
    if fehlt or "$" in wort or MARKE_AUF in wort:       # Marke: der Wert war selbst unbestimmt (X=$(…) vor bash -c)
        return None
    return wort


GLOB = re.compile(r"[*?\[]")


def hat_glob(pfad):
    """True, wenn der Pfad Glob-Zeichen (`*`, `?`, `[`) trägt: Welchen Ordner die Shell trifft, steht dann nicht fest.
    Ein Pfad in Anführungszeichen mit diesen Zeichen gilt ebenfalls als unbestimmt (die Quote-Entfernung kommt vorher)."""
    return GLOB.search(pfad) is not None


def absolut(pfad, ctx):
    p = expandiere(pfad, ctx)
    if p is None or hat_glob(p):
        return None
    if not os.path.isabs(p):
        if ctx.cwd is None:
            return None
        p = os.path.join(ctx.cwd, p)
    return os.path.normpath(p)


# ---- Zerlegen -------------------------------------------------------------------------------------

HEREDOC = re.compile(r"<<-?[ \t]*(\\?)(['\"]?)([A-Za-z_][A-Za-z0-9_.-]*)\2")   # <<EOF, <<'EOF', <<\EOF
ANSI_ESCAPES = {"a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f", "n": "\n", "r": "\r",
                "t": "\t", "v": "\v", "\\": "\\", "'": "'", '"': '"', "?": "?"}
ANSI_ZAHL = re.compile(r"x([0-9A-Fa-f]{1,2})|u([0-9A-Fa-f]{1,4})|U([0-9A-Fa-f]{1,8})|([0-7]{1,3})")


# Körper eines Heredocs: `skript` ist der Text, den eine Shell als Skript läse (bei ungequotetem Trennwort mit den
# Substitutionen als Marken), `marken` der Text, in dem die auszuwertenden Substitutionen stehen (leer bei
# gequotetem Trennwort, dort wertet bash nichts aus), `strich` ob das Trennwort mit `<<-` steht (bash strippt dann die
# führenden Tabs der Körperzeilen).
Heredoc = namedtuple("Heredoc", "skript marken strich", defaults=(False,))


def marke(index):
    return f"{MARKE_AUF}{index}{MARKE_ZU}"


def ansi_c(text, i):
    """text[i:] beginnt mit $'. Liefert (dekodierter Inhalt, Index hinter dem schließenden ')."""
    j, aus = i + 2, []
    while j < len(text):
        c = text[j]
        if c == "'":
            return "".join(aus), j + 1
        if c == "\\" and j + 1 < len(text):
            if text[j + 1] in ANSI_ESCAPES:
                aus.append(ANSI_ESCAPES[text[j + 1]])
                j += 2
                continue
            m = ANSI_ZAHL.match(text, j + 1)
            if m:
                zahl = int(m.group(1) or m.group(2) or m.group(3) or m.group(4),
                           8 if m.group(4) else 16)
                try:
                    aus.append(chr(zahl) if zahl else "")
                except (ValueError, OverflowError):
                    aus.append("?")
                j = m.end()
                continue
            aus.append(text[j:j + 2])
            j += 2
            continue
        aus.append(c)
        j += 1
    raise ValueError("$'…' nicht geschlossen")


def arithmetik_ende(text, j):
    """Index des schließenden `))` einer `$((…))`-Arithmetik, deren Inhalt bei j beginnt. None, wenn die Klammern
    nicht so enden (dann ist es ein `$(` mit Subshell, z. B. `$((cd x; ls) | wc)`)."""
    tiefe = 0
    for k in range(j, len(text)):
        if text[k] == "(":
            tiefe += 1
        elif text[k] == ")":
            if tiefe:
                tiefe -= 1
            elif text.startswith("))", k):
                return k
            else:
                return None
    return None


def in_arithmetik(text, i):
    """True, wenn in der Zeile vor `i` ein `((` ohne passendes `))` offen ist: In `(( m = 1 << n ))` ist `<<` die
    Verschiebung, kein Heredoc (dessen Trennwort `n` verschlänge sonst die folgenden Zeilen)."""
    zeile = text[text.rfind("\n", 0, i) + 1:i]
    return zeile.count("((") > zeile.count("))")


# Operatorzeichen, die in Quotes, nach Backslash und in `[[ ]]`/`(( ))` keine Operatoren sind, ersetzt `zerlege_roh` durch
# Zeichen des Privatbereichs; `tokens` setzt sie zurück. Sonst hielte `tokens` (shlex entfernt die Quotes vor der Operatorerkennung)
# `grep '>' f` für eine Umleitung nach `f`. Ebenso die Tilde am Wortanfang: Bash expandiert sie in Quotes nicht.
SCHUTZ_ZEICHEN = ";&|()<>"
SCHUTZ = {c: chr(0xE010 + k) for k, c in enumerate(SCHUTZ_ZEICHEN)}
SCHUTZ_TILDE = chr(0xE018)
ENTSCHUETZT = {ord(v): k for k, v in SCHUTZ.items()}      # `SCHUTZ_TILDE` bleibt im Wort, bis `expandiere` oder `ohne_schutz` es liest
WORTANFANG = " \t\r\n;&|(){="


def schuetze(c, aus):
    """Das Zeichen `c` in Quotes oder nach Backslash: Operatorzeichen und Tilde am Wortanfang (der Text davor in `aus`
    endet in Wortgrenze, Zuweisungs-`=` und/oder der öffnenden Quote) als Schutzzeichen, sonst unverändert."""
    if c in SCHUTZ:
        return SCHUTZ[c]
    if c == "~":
        j = len(aus) - 1
        while j >= 0 and aus[j] in ("'", '"', "\\"):
            j -= 1
        if j < 0 or aus[j] in WORTANFANG:
            return SCHUTZ_TILDE
    return c


def schuetze_text(text):
    aus = []
    for c in text:
        aus.append(schuetze(c, aus))
    return "".join(aus)


BEFEHLSWORTE_DAVOR = frozenset({"!", "then", "do", "else", "elif", "if", "while", "until", "time"})


def befehlsposition(text, i):
    """True, wenn bei `i` ein Befehl beginnen kann: Textanfang, nach Trenner, `{` oder `(` oder nach `!`, `then`, `do`, `else`,
    `elif`, `if`, `while`, `until`, `time`. Sonst ist `[[ ` bzw. `((` ein gewöhnliches Argument (`echo [[ a > f ]]`)."""
    vorn = text[:i].rstrip(" \t")
    if not vorn or vorn[-1] in ";&|({\r\n":
        return True
    wort = re.search(r"(\S+)$", vorn)
    return wort is not None and wort.group(1) in BEFEHLSWORTE_DAVOR


def klammer_ende(text, i):
    """Index von `]]`, das ein `[[` ab `i` schließt (vor ihm Leerraum), sonst None."""
    m = re.compile(r"\s\]\]").search(text, i + 2)
    return None if m is None else m.start() + 1


def arithmetik_region(text, i):
    """True, wenn `((` bei `i` eine Arithmetik-Auswertung beginnt: sie endet mit `))` und enthält kein `;` und kein
    einzelnes `|` (sonst sind es verschachtelte Subshells `((cd x; ls) | wc)`)."""
    ende = arithmetik_ende(text, i + 2)
    if ende is None:
        return False
    inhalt = text[i + 2:ende]
    return ";" not in inhalt and "|" not in inhalt.replace("||", "")


def zerlege_roh(text, store, anfang="T"):
    """Ein Durchlauf mit Quote-Zustand, wie die Shell ihn sieht.

    Liefert den Text ohne Heredoc-Körper und ohne äußere Substitutionen. Jede äußere `$(…)`/`…`-Substitution steht im
    Text als Marke und ihr Inhalt als Skript in `store[Marke]`; `$((…))` wird eine Marke ohne Skript (plus Marken der
    Substitutionen darin); `<<WORT` wird `<<` und eine Marke, hinter der `store` den `Heredoc` trägt. Heredocs und
    Substitutionen zählen nur außerhalb einfacher Quotes; in doppelten Quotes nur Substitutionen (und Heredocs
    darin). Escapte Zeichen (\\`, \\$) sind wörtlich. `anfang="H"`: `text` ist ein Heredoc-Körper, in dem nur
    Substitutionen und Backslashes zählen.
    """
    aus = []
    stapel = [anfang]        # T oben, S '…', D "…", C $(…), P ( in C, B `…`, H Heredoc-Körper
    starts = []              # Startindex in aus je C/B
    offen = []               # wartende Heredocs: (Ende, Index im store, mit <<-, gequotet)
    region = None            # `["[[", 0]` bzw. `["((", Klammertiefe]` zwischen `[[ ` und ` ]]` bzw. `((` und `))`
    i, n = 0, len(text)

    def schliessen():
        """Schließt C/B. Die äußerste Substitution wird zur Marke (True); verschachtelte bleiben Text (False)."""
        start = starts.pop()
        stapel.pop()
        if any(k in ("C", "B") for k in stapel):
            return False
        inhalt = "".join(aus[start:])
        del aus[start - 1:]                     # samt öffnendem $( bzw. Backtick
        store.append([inhalt])
        aus.append(marke(len(store) - 1))
        return True

    while i < n:
        c = text[i]
        art = stapel[-1]
        if art == "S":
            aus.append(c if c == "'" else schuetze(c, aus))
            i += 1
            if c == "'":
                stapel.pop()
            continue
        if c == "\\" and i + 1 < n:
            if art in ("D", "H") and text[i + 1] in "$`":
                aus.append(text[i + 1])     # in "…" entfernt bash den Backslash vor $ und ` (wie vor
            elif art != "H" and (text[i + 1] in SCHUTZ or text[i + 1] == "~"):
                aus.append(c + schuetze(text[i + 1], aus))      # `\>`, `\~`: wörtlich, kein Operator, keine Tilde-Expansion
            else:                           # " und \, das shlex schon kann): das Kind-Skript von
                aus.append(text[i:i + 2])   # bash -c "…" enthält dann das $ bzw. ` wirklich
            i += 2
            continue
        if text.startswith("$((", i):
            ende = arithmetik_ende(text, i + 3)
            if ende is not None:
                innen = zerlege_roh(text[i + 3:ende], store)
                store.append([])
                aus.append(marke(len(store) - 1) + "".join(m.group(0) for m in MARKE.finditer(innen)))
                i = ende + 2
                continue
        if text.startswith("$(", i):
            aus.append("$(")
            stapel.append("C")
            starts.append(len(aus))
            i += 2
            continue
        if c == "`":
            if art == "B":
                if schliessen():
                    i += 1
                    continue
            else:
                stapel.append("B")
                aus.append(c)
                starts.append(len(aus))
                i += 1
                continue
            aus.append(c)
            i += 1
            continue
        if art in ("D", "H"):
            if art == "D" and c == '"':
                stapel.pop()
            aus.append(schuetze(c, aus) if art == "D" and c != '"' else c)
            i += 1
            continue
        # T, C, P, B
        if region is not None:                   # in `[[ … ]]` oder `(( … ))` (nur im Zustand T, Review R1-4)
            if region[0] == "[[" and text.startswith("]]", i) and text[i - 1] in " \t\n":
                region = None
            elif region[0] == "((" and c in "()" and art == "T":
                region[1] += 1 if c == "(" else -1
                if region[1] == 0:
                    region = None
            elif c in "<>" and art == "T":
                aus.append(SCHUTZ[c])
                i += 1
                continue
        elif art == "T" and text.startswith(("[[", "(("), i) and befehlsposition(text, i):
            if text.startswith("[[", i) and text[i + 2:i + 3] in (" ", "\t") and klammer_ende(text, i) is not None:
                region = ["[[", 0]
            elif text.startswith("((", i) and arithmetik_region(text, i):
                region = ["((", 1]               # das erste `(` ist hier gelesen, das zweite zählt in der nächsten Runde
                aus.append("(")
                i += 1
                continue
        if text.startswith("$'", i):              # ANSI-C-Quoting: als einfach gequoteten Text weiter
            inhalt, i = ansi_c(text, i)
            aus.append("'" + schuetze_text(inhalt).replace("'", "'\\''") + "'")
            continue
        if c == "#" and (i == 0 or text[i - 1] in " \t\r\n;&|()"):
            j = text.find("\n", i)                # Kommentar bis Zeilenende weglassen
            i = n if j == -1 else j
            continue
        if c == "'":
            stapel.append("S")
        elif c == '"':
            stapel.append("D")
        elif c == "(" and art in ("C", "P"):
            stapel.append("P")
        elif c == ")" and art == "P":
            stapel.pop()
        elif c == ")" and art == "C":
            if schliessen():
                i += 1
                continue
        elif text.startswith("<<<", i):           # Here-String: das Wort dahinter ist kein Heredoc-Trennwort
            aus.append("<<<")
            i += 3
            continue
        elif text.startswith("<<", i) and not in_arithmetik(text, i):
            m = HEREDOC.match(text, i)
            if m:
                store.append(None)              # füllt sich, sobald der Körper gelesen ist
                offen.append((m.group(3), len(store) - 1, m.group(0).startswith("<<-"),
                              bool(m.group(1) or m.group(2))))
                aus.append("<<" + marke(len(store) - 1))
                i = m.end()
                continue
        elif c == "\n" and offen:
            aus.append("\n")
            i += 1
            for ende, index, mit_strich, gequotet in offen:
                koerper = []
                while i < n:
                    j = text.find("\n", i)
                    zeile = text[i:] if j == -1 else text[i:j]
                    i = n if j == -1 else j + 1
                    if (zeile.lstrip("\t") if mit_strich else zeile) == ende:
                        break
                    koerper.append(zeile)
                inhalt = "\n".join(koerper)
                if gequotet:
                    store[index] = Heredoc(inhalt, "", mit_strich)
                else:                           # bash wertet $(…) und Backticks im Körper aus
                    verarbeitet = zerlege_roh(inhalt, store, "H")
                    store[index] = Heredoc(verarbeitet, verarbeitet, mit_strich)
            offen = []
            continue
        aus.append(c)
        i += 1
    if any(k in ("C", "P", "B") for k in stapel):
        raise ValueError("$(…), ( oder ` nicht geschlossen")
    return "".join(aus)


OPERATOREN = ["<<<", "&>>", "&&", "||", ";;", "|&", ">>", "<<", ">&", "<&", "&>", ">|", "<>", ";", "&", "|", "(",
              ")", "<", ">", "\n"]
TRENNER = {"&&", "||", ";;", "|&", ";", "&", "|", "\n"}
FORTSETZUNG = {"&&", "||", "|", "|&"}      # nach diesen Operatoren setzt ein Zeilenumbruch den Befehl fort
UMLEITUNG = {"<<<", "&>>", ">>", "<<", ">&", "<&", "&>", ">|", "<>", "<", ">"}
AUSGABE = {"&>>", ">>", ">&", "&>", ">|", "<>", ">"}      # Umleitungen, die in eine Datei schreiben (`<>` legt sie an)
DESKRIPTOR = re.compile(r"^(?:\d+-?|-)$")           # `>&2`, `>&1-`, `>&-`: Dateideskriptor, kein Ziel


OPERATORZEICHEN = ";&|()<>\n"
# Quotierte und escapte Operatorzeichen stehen für shlex als private Zeichen im Text (wie `MARKE`, in keinem Befehl): Sie
# gelten dort als Wortzeichen und kommen nach dem Zerlegen als die echten Zeichen in ein Wort zurück.
MASKE = {c: chr(0xE100 + i) for i, c in enumerate(OPERATORZEICHEN)}
ENTMASKE = {ord(v): k for k, v in MASKE.items()}


class Operator(str):
    """Ein unquotierter Operator aus `tokens`. Ein Wort mit demselben Text (`'<'`, `"|"`, `\\;`) ist ein einfaches `str`: Wer
    ein Token als Operator liest, prüft vorher `ist_op`, sonst gälte das quotierte Zeichen als Umleitung oder Trenner."""
    __slots__ = ()


def ist_op(tok, *ops):
    """True, wenn `tok` ein unquotierter Operator aus `ops` ist."""
    return isinstance(tok, Operator) and tok in ops


def maskiere(text):
    """Ersetzt Operatorzeichen in einfachen und doppelten Quotes und hinter einem Backslash (außerhalb einfacher Quotes)
    durch private Zeichen, wie die Shell sie als Wortzeichen liest. Die Quotes bleiben stehen, `shlex` entfernt sie."""
    aus = []
    quote = ""                                 # "" außerhalb, sonst das offene Quote-Zeichen
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if quote == "'":
            if c == "'":
                quote = ""
            aus.append(MASKE.get(c, c))
        elif c == "\\" and i + 1 < n:           # escaptes Zeichen, auch in "…": nicht als Operator, nicht als Quote
            aus.append(c + MASKE.get(text[i + 1], text[i + 1]))
            i += 2
            continue
        elif quote == '"':
            if c == '"':
                quote = ""
            aus.append(MASKE.get(c, c))
        else:
            if c in "'\"":
                quote = c
            aus.append(c)
        i += 1
    return "".join(aus)


def operatoren_teilen(tok):
    aus = []
    i = 0
    while i < len(tok):
        for op in OPERATOREN:
            if tok.startswith(op, i):
                aus.append(op)
                i += len(op)
                break
        else:
            return [tok]
    return aus


class Zitat(str):
    """Ein Wort aus nur Operatorzeichen, das gequotet oder mit Backslash geschrieben war (`'>'`, `\\;`): ein Argument, kein
    Operator. Es ist keinem String gleich, so trifft es kein `t in TRENNER`, `t == ")"` usw."""
    __slots__ = ()

    def __eq__(self, andere):
        return self is andere

    def __ne__(self, andere):
        return self is not andere

    __hash__ = object.__hash__


def tokens(text):
    """Wörter (`str`) und unquotierte Operatoren (`Operator`) des Texts."""
    text = maskiere(text.replace("\\\n", " "))
    lex = shlex.shlex(text, posix=True, punctuation_chars=OPERATORZEICHEN)
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    lex.commenters = ""
    aus = []
    for t in lex:
        if t and all(c in OPERATORZEICHEN for c in t):
            aus.extend(Operator(o) for o in operatoren_teilen(t))
        else:
            echt = t.translate(ENTMASKE).translate(ENTSCHUETZT)     # TF4 (`maskiere`) und #28 (`zerlege_roh`) schützen beide
            aus.append(Zitat(echt) if echt != t and all(c in ";&|()<>\n" for c in echt) else echt)
    return aus


ARRAY_ZUWEISUNG = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*\+?=$")


def case_kopf(woerter):
    """True, wenn `woerter` ein `case WORT` (nach Schlüsselwörtern wie `then`) ist, hinter dem `in` folgt."""
    k = 0
    while k < len(woerter) and woerter[k] in RESERVIERT:
        k += 1
    return len(woerter) - k == 2 and woerter[k] == "case"


def einfache_befehle(toks):
    """Liefert Ereignisse: ('cmd', wörter, here_strings, umleitungsziele, trenner davor, ausgaben), ('(',), (')',).

    `ausgaben`: die Ausgabe-Umleitungen `(operator, ziel)` des Befehls. Ein Befehl nur aus Ausgabe-Umleitungen (`> x`,
    `} > x`, `done > x`) ist ebenfalls ein Ereignis, mit leeren Wörtern.

    Die Muster eines `case` (`a|b)`) sind weder Befehle noch Subshell-Klammern; eine Array-Zuweisung
    `NAME=(a b)` ist ein Wort (unbestimmt), keine Subshell. Operator ist nur ein `Operator` aus `tokens`: ein
    quotiertes oder escaptes Zeichen (`'<'`, `\\;`) ist ein Wort, auch wenn es wie ein Operator aussieht.
    """
    ereignisse = []
    woerter, here, ziele, ausgaben = [], [], [], []
    letzter = ""                                   # Trenner vor dem Befehl, der gerade gesammelt wird
    cases = []                                     # je offenes case: "muster" oder "rumpf"
    i = 0

    def abschliessen():
        nonlocal woerter, here, ziele, ausgaben
        if woerter or here or ausgaben:
            ereignisse.append(("cmd", woerter, here, ziele, letzter, ausgaben))
        woerter, here, ziele, ausgaben = [], [], [], []

    while i < len(toks):
        t = toks[i]
        op = t if isinstance(t, Operator) else ""
        if cases and cases[-1] == "muster":
            if op == ")":
                cases[-1] = "rumpf"
            elif t == "esac":
                cases.pop()
        elif cases and op == ";;":
            abschliessen()
            letzter = str(t)
            cases[-1] = "muster"
        elif cases and t == "esac" and not woerter:
            cases.pop()
        elif t == "in" and case_kopf(woerter):
            abschliessen()
            cases.append("muster")
        elif op == "(" and woerter and ARRAY_ZUWEISUNG.match(woerter[-1]):
            j = i + 1                              # Array-Zuweisung: bis zur schließenden Klammer ein Wort
            while j < len(toks) and not ist_op(toks[j], ")"):
                j += 1
            innen = "".join(toks[i + 1:j])
            woerter[-1] += MARKE_AUF + MARKE_ZU + "".join(m.group(0) for m in MARKE.finditer(innen))
            i = j
        elif op in ("(", ")"):
            abschliessen()
            ereignisse.append((str(op),))
        elif op in TRENNER:
            hatte_befehl = bool(woerter or here)
            abschliessen()
            if not (op == "\n" and not hatte_befehl and letzter in FORTSETZUNG):
                letzter = str(op)
        elif op in UMLEITUNG:
            if woerter and woerter[-1].isdigit():
                woerter.pop()                      # 2>&1: Dateideskriptor gehört zur Umleitung
            if i + 1 < len(toks) and not ist_op(toks[i + 1], "("):    # `<(cmd)`: Subshell, kein Umleitungsziel
                if op == "<<<":
                    here.append(toks[i + 1])
                else:
                    ziele.append(toks[i + 1])
                    if op in AUSGABE and not (op == ">&" and DESKRIPTOR.match(toks[i + 1])) \
                            and not isinstance(toks[i + 1], Operator):      # ein Zitat (`'>'`) ist ein Ziel, kein Operator
                        ausgaben.append((str(op), toks[i + 1]))
                i += 1                             # Ziel der Umleitung überspringen
        else:
            woerter.append(t)
        i += 1
    abschliessen()
    return ereignisse


def zuweisungswert(m):
    """Wert einer `NAME=wert`-Zuweisung; bei `NAME+=wert` ist der Gesamtwert unbestimmt."""
    return MARKE_AUF + MARKE_ZU if m.group(2) else m.group(3)


ENV_LANG_MIT_ARGUMENT = {"--unset", "--chdir", "--argv0"}
ENV_KURZ_OHNE_ARGUMENT = "iv0"          # `-i`, `-v`, `-0`: ein Bündel liest man zeichenweise, `S` nur hinter solchen
ENV_KURZ_MIT_ARGUMENT = "uCPa"          # der Rest des Bündels ist ihr Argument (`-uSHELL`), sonst das nächste Wort


def env_befehlskette(opt, naechstes):
    """Eine Option von `env` mit Argument oder `-S`, die die Zeilenzerlegung kennen muss. Liefert
      * `(Zeichenkette, n)`: `env -S <str>`, `-S<str>`, `-iS <str>`, `--split-string[=]<str>`: `env` zerlegt die Zeichenkette
        selbst in Wörter; `n` Wörter hinter `opt` gehören dazu (0 oder 1);
      * `(None, 1)`: Option mit Argument im nächsten Wort (`-u NAME`, `-iu NAME`, `--unset NAME`, `--chdir DIR`);
      * None: sonst (auch `-uSHELL`, `--unset=SHELL`: Das Argument steckt im selben Wort).
    Ein Bündel `-xyz` wird zeichenweise gelesen: Nach `u`, `C`, `P`, `a` ist der Rest das Argument, kein `S`."""
    if opt.startswith("--"):
        if opt.startswith("--split-string="):
            return opt[len("--split-string="):], 0
        if opt == "--split-string":
            return (naechstes, 1) if naechstes is not None else None
        return (None, 1) if opt in ENV_LANG_MIT_ARGUMENT else None
    if not opt.startswith("-"):
        return None
    for nr, c in enumerate(opt[1:], 1):
        rest = opt[nr + 1:]
        if c == "S":
            if rest:
                return rest, 0
            return (naechstes, 1) if naechstes is not None else None
        if c in ENV_KURZ_MIT_ARGUMENT:
            return None if rest else (None, 1)
        if c not in ENV_KURZ_OHNE_ARGUMENT:
            return None                  # unbekannte Option: wie bisher als Option ohne Argument lesen
    return None


def kommando_kern(woerter):
    """Entfernt Zuweisungen, Schlüsselwörter und Wrapper.

    Liefert (zuweisungen, kern oder None, echt). `echt` ist False bei einer reinen Zuweisung (oder nur
    Schlüsselwörtern); `command -v x` hat keinen Kern, ist aber ein echter Befehl.
    """
    zuw = {}
    wrapper = False
    woerter = list(woerter)                        # `env -S` ersetzt Wörter; die Zeile des Aufrufers bleibt, wie sie ist
    i = 0
    while i < len(woerter):
        w = woerter[i]
        m = ZUWEISUNG.match(w)
        if m:
            zuw[m.group(1)] = zuweisungswert(m)
            i += 1
            continue
        if w in RESERVIERT:
            i += 1
            continue
        if w == "function":                        # function f { …; }: Name überspringen
            i += 2
            continue
        name = os.path.basename(w).casefold()       # APFS führt `/usr/bin/git` auch als `GIT` aus
        if name in WRAPPER:
            if name == "command" and i + 1 < len(woerter) and woerter[i + 1] in ("-v", "-V"):
                return zuw, None, True             # nur Nachschlagen, keine Ausführung
            mit_arg = WRAPPER[name]
            wrapper = True
            i += 1
            while i < len(woerter) and woerter[i].startswith("-"):
                opt = woerter[i]
                i += 1
                if name == "env":
                    teilung = env_befehlskette(opt, woerter[i] if i < len(woerter) else None)
                    if teilung is not None:
                        zeichenkette, verbraucht = teilung
                        if zeichenkette is None:   # `env -u NAME`: das nächste Wort ist das Argument
                            i += verbraucht
                        else:                      # `env -S 'git stash'`: die Zeichenkette ist der Befehl, kein Argument
                            woerter[i - 1:i + verbraucht] = shlex.split(zeichenkette)
                            i -= 1
                        continue
                if opt in mit_arg:
                    i += 1
            if name == "timeout" and i < len(woerter):
                i += 1                             # Dauer
            continue
        break
    kern = woerter[i:]
    if not kern:
        return zuw, None, wrapper
    return zuw, [os.path.basename(kern[0]).casefold()] + kern[1:], True


def roh_kommando(woerter):
    """Das erste Wort, das ein Kommando oder Wrapper ist: nach Zuweisungen, Schlüsselwörtern und `function <name>` (wie die
    Schleife von `kommando_kern`), unverändert, mit Pfad, vor der Wrapper-Auflösung. Leer, wenn kein Kommando folgt."""
    i = 0
    while i < len(woerter):
        w = woerter[i]
        if ZUWEISUNG.match(w) or w in RESERVIERT:
            i += 1
        elif w == "function":
            i += 2
        else:
            return w
    return ""


def shell_skript(args):
    """bash -c 'skript' / bash -lc 'skript' / bash -euo pipefail -c 'skript' → skript; sonst None."""
    i = 0
    while i < len(args):
        a = args[i]
        if a == "-c" or (KURZOPT.match(a) and "c" in a):
            return args[i + 1] if i + 1 < len(args) else None
        if a in ("-O", "+O", "-o", "+o", "--rcfile", "--init-file") or re.match(r"^[-+][a-zA-Z]*o$", a):
            i += 2                                 # Option mit Argument (-o pipefail, -euo pipefail)
        elif a.startswith(("-", "+")) and a not in ("-", "--"):
            i += 1
        else:
            return None
    return None


# ---- Gesetzte Variablen ---------------------------------------------------------------------------

def setzende_namen(name, args):
    """Namen, die das Kommando `name` ohne vorangestelltes `NAME=wert` setzt (Spec § 4.5): Zuweisungen nach
    `export`/`local`/`declare`/`typeset`/`readonly`, Schleifenvariable, `read`, `mapfile`/`readarray`, `printf -v`,
    `getopts`. Bei `read`/`mapfile` zählt jedes Wort, das ein Name sein kann, auch ein Optionsargument (`-p text`): Das
    macht höchstens mehr Namen „gesetzt“. Ohne Namen setzen `read` und `mapfile` `REPLY` bzw. `MAPFILE`, `getopts`
    immer `OPTARG` und `OPTIND`."""
    if name in DEKLARIERER:
        return {m.group(1) for m in map(ZUWEISUNG.match, args) if m}
    namen = []
    if name in ("for", "select"):
        namen = args[:1]
    elif name in ("read", "mapfile", "readarray"):
        namen = list(args)
        if not any(map(BEZEICHNER.fullmatch, namen)):
            namen = ["REPLY" if name == "read" else "MAPFILE"]
    elif name == "printf" and len(args) >= 2 and args[0] == "-v":
        namen = args[1:2]
    elif name == "getopts":
        namen = ["OPTARG", "OPTIND"] + args[1:2]
    return {n for n in namen if BEZEICHNER.fullmatch(n)}


def mktemp_ohne_vorlage(woerter):
    """`mktemp [-d] [-q] [-t präfix]` legt unter `$TMPDIR` oder `/tmp` an. Mit Pfadvorlage, `-p`, `--tmpdir` oder
    anderen Optionen steht der Pfad nicht fest (Spec § 10)."""
    if woerter[:1] != ["mktemp"]:
        return False
    i = 1
    while i < len(woerter):
        if woerter[i] in ("-d", "-q"):
            i += 1
        elif woerter[i] == "-t" and i + 1 < len(woerter) and MKTEMP_PRAEFIX.fullmatch(woerter[i + 1]):
            i += 2
        else:
            return False
    return True


# ---- Analyse --------------------------------------------------------------------------------------

def setze_var(ctx, name, roh):
    wert = expandiere(roh, ctx)
    if wert is None:                                # nicht bestimmbar: einen alten Wert nicht weiterverwenden
        setze_unbestimmt(ctx, name)
        return
    ctx.vars[name] = wert


def setze_unbestimmt(ctx, name):
    """Der Wert von `name` steht nicht mehr fest; der Marker `None` gilt auch gegenüber `${name:-standard}`
    und der Umgebung des Hooks."""
    ctx.vars[name] = None


class _Lauf:
    """Ein `zerlege`-Aufruf: sammelt die Befehle aller Skripte (äußeres, Substitutionen, `bash -c`, Heredocs)."""

    def __init__(self):
        self.store = []             # Marke → Skripte der Substitution
        self.erledigt = set()       # bereits analysierte Marken
        self.befehle = []
        self.gesetzt = set(BASH_EIGENE)     # Variablen, die irgendwo im Aufruf gesetzt werden
        self.reine = set()                  # Namen, die eine reine Zuweisung (ohne Kommando) setzt: sie gelten für den Rest

    def analysiere(self, text, ctx, tiefe, vor=""):
        """`vor`: Trenner vor dem Befehl, in dem dieses Skript steht (für `alt_verz` im ersten Befehl)."""
        if tiefe > MAX_TIEFE:
            raise Blockiert("NS-HOOK", (
                f"Befehl zu tief verschachtelt (mehr als {MAX_TIEFE} Ebenen bash -c, eval oder $(…)) "
                f"({ctx.cwd or 'unbekanntes Verzeichnis'}). Stattdessen: in einfachere Einzelaufrufe aufteilen."))
        ohne_koerper = zerlege_roh(text, self.store)
        start = ctx.kopie()
        ereignisse = []
        for e in einfache_befehle(tokens(ohne_koerper)):
            ereignisse.append(e + kommando_kern(e[1]) if e[0] == "cmd" else e)
        befehle = [e for e in ereignisse if e[0] == "cmd"]
        mehrere = sum(1 for e in befehle if e[1] or e[2]) >= 2     # Umleitungen allein zählen nicht (nur `Befehl` ohne Namen)
        erster = next((nr for nr, e in enumerate(befehle) if e[8]), None)
        zu_shell = [False] * len(befehle)           # Befehl nr speist über `|` eine Shell (cat <<EOF | bash)
        for nr in range(len(befehle) - 2, -1, -1):  # von hinten: linear statt je Befehl die Kette erneut abzulaufen
            folge = befehle[nr + 1]
            if folge[4] in ("|", "|&"):
                zu_shell[nr] = (bool(folge[7]) and folge[7][0] in SHELLS) or zu_shell[nr + 1]
        stapel = []
        liste = None                                # Stand am Anfang der aktuellen Und-Oder-Liste
        gruppen = []                                # (Stand am Anfang, Glied einer Pipeline?) je offener Gruppe `{`
        nr = -1
        for e in ereignisse:
            if e[0] == "(":                         # Subshell: cd wirkt nur innen
                stapel.append(ctx)
                ctx = ctx.kopie()
            elif e[0] == ")":
                if stapel:
                    ctx = stapel.pop()
            else:
                nr += 1
                _, woerter, here, ziele, trenner, ausgaben, zuw, kern, echt = e
                if nr == 0 and not trenner:
                    trenner = vor
                danach = befehle[nr + 1][4] if nr + 1 < len(befehle) else ""
                auf = len(woerter) - len(woerter_ohne(woerter, "{"))
                zu = len(woerter) - len(woerter_ohne(woerter, "}"))
                # Hinter `&` und vor oder hinter `|` läuft ein Befehl in einer Subshell: ein `cd` dort gilt nicht weiter.
                # Öffnet der Befehl eine Gruppe `{`, gehört sein `cd` zur Gruppe (sie ist das Pipeline-Glied).
                subshell = (trenner in PIPE and not auf) or danach in ("&",) + PIPE
                if trenner not in LISTE_FORTSETZUNG:
                    liste = _stand(ctx)
                gruppen += [(_stand(ctx), trenner in PIPE)] * auf
                self.befehl(woerter, here, ziele, ausgaben, trenner, zuw, kern, echt,
                            nr == erster, mehrere, zu_shell[nr], ctx, tiefe, subshell)
                # Eine Und-Oder-Liste, die mit `&` endet, und eine Gruppe, die Pipeline-Glied ist oder mit `&` oder `|`
                # endet, laufen in einer Subshell: Ihr `cd` gilt danach nicht mehr.
                if danach == "&" and liste is not None:
                    _setze_stand(ctx, liste)
                for _ in range(zu):
                    if gruppen:
                        stand, in_pipeline = gruppen.pop()
                        if in_pipeline or danach in ("&",) + PIPE:
                            _setze_stand(ctx, stand)
        self.kinder([ohne_koerper], start, tiefe, vor)      # Substitutionen außerhalb von Befehlswörtern

    def kinder(self, texte, ctx, tiefe, trenner, shell=False):
        """Analysiert die Substitutionen und Heredocs, deren Marken in `texte` stehen (je Marke einmal).

        `shell`: Der Befehl, dem die Heredocs gehören, ist eine Shell oder speist eine; dann läuft ihr Körper als
        Skript. Sonst zählen nur die Substitutionen im Körper (bei ungequotetem Trennwort).
        """
        for text in texte:
            for m in MARKE.finditer(text):
                index = int(m.group(1))
                if index in self.erledigt or index >= len(self.store) or self.store[index] is None:
                    continue
                self.erledigt.add(index)
                eintrag = self.store[index]
                if isinstance(eintrag, Heredoc):
                    self.kinder([eintrag.marken], ctx, tiefe, trenner)
                    if shell:
                        self.analysiere(eintrag.skript, ctx.kopie(), tiefe + 1, trenner)
                    continue
                for skript in eintrag:
                    self.analysiere(skript, ctx.kopie(), tiefe + 1, trenner)

    def cat_heredoc(self, roh):
        """Der Körper des Heredocs, wenn `roh` (ein Eintrag aus `Befehl.args_roh`) genau eine Substitution `$(cat <<…)` ist,
        sonst None. Gequotetes Trennwort: der Körper wörtlich. Ungequotet nur ohne `$`, Backtick, Backslash und Substitution
        (bash würde sie auswerten): sonst None. Bei `<<-` ohne die führenden Tabs der Zeilen, wie bash sie liefert."""
        m = MARKE.fullmatch(roh) if isinstance(roh, str) else None
        eintrag = self.store[int(m.group(1))] if m and int(m.group(1)) < len(self.store) else None
        if not isinstance(eintrag, list) or len(eintrag) != 1:              # `$((…))` hat `[]`, ein Heredoc ist ein `Heredoc`
            return None
        lokal = list(self.store)                    # der Heredoc steht im `store`; die Zerlegung des Skripts legt nur Neues an
        try:
            ereignisse = einfache_befehle(tokens(zerlege_roh(eintrag[0], lokal)))
        except ValueError:
            return None
        if len(ereignisse) != 1 or ereignisse[0][0] != "cmd":
            return None
        _, woerter, here, ziele, _, ausgaben = ereignisse[0]
        koerper = MARKE.fullmatch(ziele[0]) if len(ziele) == 1 else None
        koerper = lokal[int(koerper.group(1))] if koerper else None
        if woerter != ["cat"] or here or ausgaben or not isinstance(koerper, Heredoc):
            return None
        if koerper.marken and any(z in koerper.skript for z in ("$", "`", "\\", MARKE_AUF)):
            return None
        if koerper.strich:
            return "\n".join(zeile.lstrip("\t") for zeile in koerper.skript.split("\n"))
        return koerper.skript

    def ist_mktemp(self, roh):
        """True, wenn der Wert genau `$(mktemp …)` ist und der Pfad nach `mktemp_ohne_vorlage` feststeht."""
        m = MARKE.fullmatch(roh)
        if not m:
            return False
        skripte = self.store[int(m.group(1))]       # `$((…))` hat `[]`, ein Heredoc ist ein `Heredoc`
        return len(skripte) == 1 and mktemp_ohne_vorlage(tokens(skripte[0]))

    def setze(self, ctx, name, roh):
        """`setze_var`; `NAME=$(mktemp …)` ohne Pfadvorlage gibt `NAME` den Platzhalter (Spec § 9 W6)."""
        if self.ist_mktemp(roh):
            tmp = ctx.vars["TMPDIR"] if "TMPDIR" in ctx.vars else ctx.env.get("TMPDIR")   # `export TMPDIR=…` davor
            if tmp is None and "TMPDIR" in ctx.vars:
                setze_unbestimmt(ctx, name)         # TMPDIR steht nicht fest, der Platzhalter auch nicht
            else:
                ctx.vars[name] = os.path.join(tmp or "/tmp", "mktemp.XXXXXX")
        else:
            setze_var(ctx, name, roh)

    def befehl(self, woerter, here, ziele, ausgaben, trenner, zuw, kern, echt, erster, mehrere, zu_shell, ctx, tiefe,
               subshell=False):
        shell = bool(kern) and (kern[0] in SHELLS or zu_shell)
        cd_davor, ctx.cd_davor = ctx.cd_davor, False
        self.kinder(woerter + here + ziele, ctx, tiefe, trenner, shell)
        umleitungen = [(op, expandiere(roh, ctx), ohne_schutz(roh)) for op, roh in ausgaben]     # vor den Zuweisungen dieses Befehls
        self.gesetzt.update(zuw)
        if ctx.alt is not None:
            eintritt = not ctx.alt_aktiv and trenner == "||" and ctx.nach_cd and woerter[:1] == ["{"]
            if eintritt:
                ctx.alt_aktiv = True                # `cd … || { … }`: der Block läuft am alten Ort
            if eintritt or ctx.alt_tiefe:
                ctx.alt_tiefe += next((i for i, w in enumerate(woerter) if w != "{"), len(woerter))
                if kern and kern[0] in ("exit", "return") and ctx.alt_tiefe == 1:
                    ctx.alt, ctx.alt_aktiv, ctx.alt_tiefe = None, False, 0   # der Block endet das Skript
                elif woerter[:1] == ["}"]:
                    ctx.alt_tiefe -= 1
            elif not ctx.alt_aktiv:
                if kern and kern[0] in ("exit", "return") and trenner == "||" and ctx.nach_cd:
                    ctx.alt = None                  # cd … || exit: scheitert das cd, endet das Skript
                elif trenner != "&&":
                    ctx.alt_aktiv = True
        ctx.nach_cd = False
        if kern is None:
            if umleitungen:                         # Umleitung ohne Kommando oder nach einer Gruppe: Befehl ohne Namen
                self.befehle.append(Befehl(
                    name="", args=[], args_roh=[], verz=ctx.cwd, alt_verz=ctx.alt if ctx.alt_aktiv else None,
                    kette_erster=False, kette_mehrere=mehrere, env_zuw={}, exportiert=dict(ctx.exportiert),
                    umleitungen=umleitungen))
            if not echt:                            # reine Zuweisung gilt für den Rest
                self.reine.update(zuw)
                for k, v in zuw.items():
                    self.setze(ctx, k, v)
            return
        name, args_schutz = ohne_schutz(kern[0]), kern[1:]
        args_roh = [ohne_schutz(a) for a in args_schutz]
        namen = setzende_namen(name, args_roh)
        self.gesetzt.update(namen)
        for n in namen:                             # ein früherer Wert gilt nicht mehr (`d=$(mktemp -d); read d`)
            setze_unbestimmt(ctx, n)
        env_zuw = {}
        for k, v in zuw.items():                    # nur die Umgebung des Kindprozesses, nicht die Expansion
            wert = expandiere(v, ctx)               # seiner Argumente: X=a cmd "$X" sieht das alte X
            env_zuw[k] = ohne_schutz(v) if wert is None else wert
        self.befehle.append(Befehl(
            name=name, args=[expandiere(a, ctx) for a in args_schutz], args_roh=args_roh,
            verz=ctx.cwd, alt_verz=ctx.alt if ctx.alt_aktiv else None,
            kette_erster=erster, kette_mehrere=mehrere, env_zuw=env_zuw, exportiert=dict(ctx.exportiert),
            umleitungen=umleitungen, roh_name=roh_kommando(woerter),
            cd_fehlerzweig=name == "exit" and trenner == "||" and cd_davor))
        ctx.cd_davor = name == "cd"

        if name == "export" or (name in ("declare", "typeset", "local") and any(KURZ_X.match(a) for a in args_roh)):
            for a in args_schutz:
                m = ZUWEISUNG.match(a)
                if m:
                    self.setze(ctx, m.group(1), zuweisungswert(m))
                    ctx.exportiert[m.group(1)] = ctx.vars.get(m.group(1))
                elif BEZEICHNER.fullmatch(a):       # `export NAME` exportiert den bisherigen Wert
                    ctx.exportiert[a] = ctx.vars.get(a)
        elif subshell and name in ("cd", "pushd", "popd"):
            pass                                    # wirkt nur in der Subshell
        elif name in ("cd", "pushd"):
            self.wechsle_verzeichnis(args_schutz, trenner, ctx)
        elif name == "popd":
            ctx.vars["OLDPWD"] = ctx.cwd            # das Verzeichnis vor `popd`
            ctx.cwd, ctx.alt = None, None
        elif name in SHELLS:
            skript = shell_skript(args_roh)
            if skript is not None:
                self.analysiere(skript, self.kind_umgebung(ctx, env_zuw), tiefe + 1, trenner)
        elif name == "eval":
            self.analysiere(" ".join(args_roh), self.kind_umgebung(ctx, env_zuw), tiefe + 1, trenner)

    @staticmethod
    def kind_umgebung(ctx, env_zuw):
        """Kontext für ein Skript, das das Kommando selbst ausführt (bash -c, eval): Es sieht die Zuweisungen
        vor dem Kommando (X=a bash -c '… "$X"'). Die Argumente der äußeren Zeile sehen sie nicht."""
        k = ctx.kopie()
        k.vars.update(env_zuw)
        k.exportiert.update(env_zuw)                # die Umgebung des Kindprozesses, wie ein `export` davor
        return k

    @staticmethod
    def wechsle_verzeichnis(args_roh, trenner, ctx):
        """`cd`/`pushd`: neues wirksames Verzeichnis und, bei nicht existierendem Ziel, die Alternative (R2-W2)."""
        ziele = [a for a in args_roh if not a.startswith("-") or a == "-"]
        vorher = ctx.cwd
        if not ziele:
            neu = ctx.home
        elif ziele[0] == "-":
            neu = None
        else:
            neu = absolut(ziele[0], ctx)
        if ctx.alt is not None:
            # Ein offenes, gescheitertes `cd`: Läuft dieser Wechsel sicher (nicht hinter `&&` ohne weiteren
            # Trenner), gilt er auch auf der Alternative; sonst bleibt die Alternative, wie sie ist.
            laeuft = trenner != "&&" or ctx.alt_aktiv
            if neu is None:
                ctx.alt = None
            elif laeuft:
                if not ziele or os.path.isabs(expandiere(ziele[0], ctx) or ""):
                    ctx.alt = None
                else:
                    alt = Kontext(ctx.alt, ctx.home, ctx.env)
                    alt.vars = ctx.vars
                    ctx.alt = absolut(ziele[0], alt)
        elif neu is not None and not os.path.isdir(neu):
            ctx.alt, ctx.alt_aktiv, ctx.nach_cd = vorher, False, True
        ctx.vars["OLDPWD"] = vorher                 # erst jetzt: `cd "$OLDPWD"` expandiert den alten Wert
        ctx.cwd = neu


PIPE = ("|", "|&")
LISTE_FORTSETZUNG = ("&&", "||") + PIPE      # Trenner innerhalb einer Und-Oder-Liste (und einer Pipeline)


def woerter_ohne(woerter, zeichen):
    """`woerter` ohne die führenden Wörter `zeichen` (`{`, `}`)."""
    i = 0
    while i < len(woerter) and woerter[i] == zeichen:
        i += 1
    return woerter[i:]


def _stand(ctx):
    return (ctx.cwd, ctx.alt, ctx.alt_aktiv, ctx.alt_tiefe, ctx.nach_cd)


def _setze_stand(ctx, stand):
    ctx.cwd, ctx.alt, ctx.alt_aktiv, ctx.alt_tiefe, ctx.nach_cd = stand


def _analysiere(befehl, cwd, env):
    env = dict(env)
    home = os.path.normpath(env.get("HOME") or os.path.expanduser("~"))
    ctx = Kontext(os.path.normpath(cwd) if cwd else None, home, env)
    lauf = _Lauf()
    try:
        lauf.analysiere(befehl, ctx, 0)
    except (ValueError, IndexError, RecursionError) as fehler:
        raise NichtZerlegbar(str(fehler) or type(fehler).__name__) from fehler
    return lauf


def zerlege(befehl, cwd, env):
    """Zerlegt `befehl` in einfache Befehle (alle Skripte, auch verschachtelte, in Ausführungsreihenfolge je Skript).

    `cwd`: Startverzeichnis (None = unbekannt), `env`: Umgebung des Hooks. Wirft `NichtZerlegbar`, wenn der Text
    sich nicht zerlegen lässt, und `Blockiert("NS-HOOK")` bei mehr als `MAX_TIEFE` Verschachtelungsebenen.
    """
    return _analysiere(befehl, cwd, env).befehle


# `befehle` wie bei `zerlege`; `cat_heredoc(roh_wort)` liefert den Heredoc-Körper eines Worts `$(cat <<…)` (`_Lauf.cat_heredoc`).
Zerlegung = namedtuple("Zerlegung", "befehle cat_heredoc")


def zerlege_mit_text(befehl, cwd, env):
    """Wie `zerlege`, dazu `Zerlegung.cat_heredoc` für Wörter, die der Befehl als `"$(cat <<'EOF' … EOF)"` übergibt
    (`Befehl.args_roh`). Wirft wie `zerlege`."""
    lauf = _analysiere(befehl, cwd, env)
    return Zerlegung(lauf.befehle, lauf.cat_heredoc)


def gesetzte_variablen(befehl):
    """Namen, die irgendwo im Aufruf gesetzt werden, auch in verschachtelten Skripten (Spec § 4.5), samt den
    Bash-eigenen Variablen. Die Umgebung des Hooks und abgesicherte Expansionen (`${N:-…}`) prüft der Aufrufer.
    Wirft wie `zerlege`."""
    return set(_analysiere(befehl, None, {}).gesetzt)


def reine_zuweisungen(befehl):
    """Namen, die der Aufruf mit einer reinen Zuweisung (`NAME=wert` ohne Kommando, auch in Unterschalen) setzt. Sie bleiben
    ohne `Befehl` in der Zerlegung und gelten für alle folgenden Befehle (`HOME=/x; python3 …`: `HOME` ist immer exportiert).
    Wirft wie `zerlege`."""
    return set(_analysiere(befehl, None, {}).reine)
