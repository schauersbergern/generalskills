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

Nur Standardbibliothek, läuft unter `/usr/bin/python3` 3.9.
"""
from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass
from typing import Optional

from hookbasis import Blockiert

MAX_TIEFE = 5
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
RESERVIERT = {"{", "}", "if", "then", "else", "elif", "fi", "do", "done", "while", "until", "!"}
ZUWEISUNG = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.*)$", re.S)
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


# ---- Kontext und Pfade ----------------------------------------------------------------------------

class Kontext:
    """Was über den Befehl hinweg bekannt ist: Arbeitsverzeichnis, Variablen, Verzeichnis-Alternative."""

    def __init__(self, cwd, home, env):
        self.cwd = cwd              # str oder None (unbekannt)
        self.home = home
        self.env = env              # Umgebung des Hooks (für $TMPDIR, $USER …)
        self.vars = {}              # Zuweisungen im selben Befehl
        self.alt = None             # Verzeichnis vor einem `cd` auf ein nicht existierendes Ziel
        self.alt_aktiv = False      # zwischen diesem `cd` und dem aktuellen Befehl stand mehr als `&&`
        self.nach_cd = False        # der vorige Befehl war dieses `cd`

    def kopie(self):
        k = Kontext(self.cwd, self.home, dict(self.env))
        k.vars = dict(self.vars)
        k.alt, k.alt_aktiv, k.nach_cd = self.alt, self.alt_aktiv, self.nach_cd
        return k


VAR = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)(?::?-([^}]*))?\}|([A-Za-z_][A-Za-z0-9_]*))")


def expandiere(wort, ctx):
    """Expandiert ~ und $VAR. None, wenn etwas nicht statisch bestimmbar ist."""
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
    if fehlt or "$" in wort:
        return None
    return wort


def absolut(pfad, ctx):
    p = expandiere(pfad, ctx)
    if p is None:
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


def zerlege_roh(text, store):
    """Ein Durchlauf mit Quote-Zustand, wie die Shell ihn sieht.

    Liefert (Text ohne Heredoc-Körper und ohne äußere Substitutionen, [(Kopfzeile, Körper)]). Jede äußere
    `$(…)`/`…`-Substitution steht im Text als Marke und ihr Inhalt als Skript in `store[Marke]`; `$((…))` wird
    eine Marke ohne Skript (plus Marken der Substitutionen darin). Heredocs und Substitutionen zählen nur außerhalb
    einfacher Quotes; in doppelten Quotes nur Substitutionen (und Heredocs darin). Escapte Zeichen (\\`, \\$) sind
    wörtlich.
    """
    aus, heredocs = [], []
    stapel = ["T"]           # T oben, S '…', D "…", C $(…), P ( in C, B `…`
    starts = []              # Startindex in aus je C/B
    offen = []               # wartende Heredoc-Enden
    zeilenstart = 0
    i, n = 0, len(text)

    def schliessen():
        """Schließt C/B. Die äußerste Substitution wird zur Marke (True); verschachtelte bleiben Text (False)."""
        nonlocal zeilenstart
        start = starts.pop()
        stapel.pop()
        if any(k in ("C", "B") for k in stapel):
            return False
        inhalt = "".join(aus[start:])
        del aus[start - 1:]                     # samt öffnendem $( bzw. Backtick
        store.append([inhalt])
        aus.append(marke(len(store) - 1))
        zeilenstart = min(zeilenstart, len(aus))
        return True

    while i < n:
        c = text[i]
        art = stapel[-1]
        if art == "S":
            aus.append(c)
            i += 1
            if c == "'":
                stapel.pop()
            continue
        if c == "\\" and i + 1 < n:
            if art == "D" and text[i + 1] in "$`":
                aus.append(text[i + 1])     # in "…" entfernt bash den Backslash vor $ und ` (wie vor
            else:                           # " und \, das shlex schon kann): das Kind-Skript von
                aus.append(text[i:i + 2])   # bash -c "…" enthält dann das $ bzw. ` wirklich
            i += 2
            continue
        if text.startswith("$((", i):
            ende = arithmetik_ende(text, i + 3)
            if ende is not None:
                innen, _ = zerlege_roh(text[i + 3:ende], store)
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
        if art == "D":
            if c == '"':
                stapel.pop()
            aus.append(c)
            i += 1
            continue
        # T, C, P, B
        if text.startswith("$'", i):              # ANSI-C-Quoting: als einfach gequoteten Text weiter
            inhalt, i = ansi_c(text, i)
            aus.append("'" + inhalt.replace("'", "'\\''") + "'")
            continue
        if c == "#" and (i == 0 or text[i - 1] in " \t\n;&|()"):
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
        elif text.startswith("<<", i) and not text.startswith("<<<", i):
            m = HEREDOC.match(text, i)
            if m:
                offen.append(m.group(3))
                aus.append(m.group(0))
                i = m.end()
                continue
        elif c == "\n" and offen:
            kopf = "".join(aus[zeilenstart:])
            aus.append("\n")
            i += 1
            for ende in offen:
                koerper = []
                while i < n:
                    j = text.find("\n", i)
                    zeile = text[i:] if j == -1 else text[i:j]
                    i = n if j == -1 else j + 1
                    if zeile.strip() == ende:
                        break
                    koerper.append(zeile)
                heredocs.append((kopf, "\n".join(koerper)))
            offen = []
            zeilenstart = len(aus)
            continue
        aus.append(c)
        i += 1
        if c == "\n":
            zeilenstart = len(aus)
    if any(k in ("C", "P", "B") for k in stapel):
        raise ValueError("$(…), ( oder ` nicht geschlossen")
    return "".join(aus), heredocs


OPERATOREN = ["<<<", "&&", "||", ";;", "|&", ">>", "<<", ">&", "<&", "&>", ">|", ";", "&", "|", "(",
              ")", "<", ">", "\n"]
TRENNER = {"&&", "||", ";;", "|&", ";", "&", "|", "\n"}
FORTSETZUNG = {"&&", "||", "|", "|&"}      # nach diesen Operatoren setzt ein Zeilenumbruch den Befehl fort
UMLEITUNG = {"<<<", ">>", "<<", ">&", "<&", "&>", ">|", "<", ">"}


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


def tokens(text):
    text = text.replace("\\\n", " ")
    lex = shlex.shlex(text, posix=True, punctuation_chars=";&|()<>\n")
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    lex.commenters = ""
    aus = []
    for t in lex:
        if t and all(c in ";&|()<>\n" for c in t):
            aus.extend(operatoren_teilen(t))
        else:
            aus.append(t)
    return aus


def einfache_befehle(toks):
    """Liefert Ereignisse: ('cmd', wörter, here_strings, umleitungsziele, trenner davor), ('(',), (')',)."""
    ereignisse = []
    woerter, here, ziele = [], [], []
    letzter = ""                                   # Trenner vor dem Befehl, der gerade gesammelt wird
    i = 0

    def abschliessen():
        nonlocal woerter, here, ziele
        for j, w in enumerate(woerter):            # Kommentar abschneiden
            if w.startswith("#"):
                woerter = woerter[:j]
                break
        if woerter or here:
            ereignisse.append(("cmd", woerter, here, ziele, letzter))
        woerter, here, ziele = [], [], []

    while i < len(toks):
        t = toks[i]
        if t in ("(", ")"):
            abschliessen()
            ereignisse.append((t,))
        elif t in TRENNER:
            hatte_befehl = bool(woerter or here)
            abschliessen()
            if not (t == "\n" and not hatte_befehl and letzter in FORTSETZUNG):
                letzter = t
        elif t in UMLEITUNG:
            if woerter and woerter[-1].isdigit():
                woerter.pop()                      # 2>&1: Dateideskriptor gehört zur Umleitung
            if i + 1 < len(toks) and toks[i + 1] != "(":    # `<(cmd)`: Subshell, kein Umleitungsziel
                if t == "<<<":
                    here.append(toks[i + 1])
                else:
                    ziele.append(toks[i + 1])
                i += 1                             # Ziel der Umleitung überspringen
        else:
            woerter.append(t)
        i += 1
    abschliessen()
    return ereignisse


def kommando_kern(woerter):
    """Entfernt Zuweisungen, Schlüsselwörter und Wrapper.

    Liefert (zuweisungen, kern oder None, echt). `echt` ist False bei einer reinen Zuweisung (oder nur
    Schlüsselwörtern); `command -v x` hat keinen Kern, ist aber ein echter Befehl.
    """
    zuw = {}
    wrapper = False
    i = 0
    while i < len(woerter):
        w = woerter[i]
        m = ZUWEISUNG.match(w)
        if m:
            zuw[m.group(1)] = m.group(2)
            i += 1
            continue
        if w in RESERVIERT:
            i += 1
            continue
        if w == "function":                        # function f { …; }: Name überspringen
            i += 2
            continue
        name = os.path.basename(w)
        if name in WRAPPER:
            if name == "command" and i + 1 < len(woerter) and woerter[i + 1] in ("-v", "-V"):
                return zuw, None, True             # nur Nachschlagen, keine Ausführung
            mit_arg = WRAPPER[name]
            wrapper = True
            i += 1
            while i < len(woerter) and woerter[i].startswith("-"):
                opt = woerter[i]
                i += 1
                if opt in mit_arg:
                    i += 1
            if name == "timeout" and i < len(woerter):
                i += 1                             # Dauer
            continue
        break
    kern = woerter[i:]
    if not kern:
        return zuw, None, wrapper
    return zuw, [os.path.basename(kern[0])] + kern[1:], True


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


# ---- Analyse --------------------------------------------------------------------------------------

def setze_var(ctx, name, roh):
    wert = expandiere(roh, ctx)
    if wert is None:                                # nicht bestimmbar: einen alten Wert nicht weiterverwenden
        ctx.vars.pop(name, None)
        ctx.env.pop(name, None)
        return
    ctx.vars[name] = wert


class _Lauf:
    """Ein `zerlege`-Aufruf: sammelt die Befehle aller Skripte (äußeres, Substitutionen, `bash -c`, Heredocs)."""

    def __init__(self):
        self.store = []             # Marke → Skripte der Substitution
        self.erledigt = set()       # bereits analysierte Marken
        self.befehle = []

    def analysiere(self, text, ctx, tiefe, vor=""):
        """`vor`: Trenner vor dem Befehl, in dem dieses Skript steht (für `alt_verz` im ersten Befehl)."""
        if tiefe > MAX_TIEFE:
            raise Blockiert("NS-HOOK", (
                f"Befehl zu tief verschachtelt (mehr als {MAX_TIEFE} Ebenen bash -c, eval oder $(…)) "
                f"({ctx.cwd or 'unbekanntes Verzeichnis'}). Stattdessen: in einfachere Einzelaufrufe aufteilen."))
        ohne_koerper, koerper = zerlege_roh(text, self.store)
        start = ctx.kopie()
        for kopf, inhalt in koerper:
            self.heredoc(kopf, inhalt, start.kopie(), tiefe)
        ereignisse = []
        for e in einfache_befehle(tokens(ohne_koerper)):
            ereignisse.append(e + kommando_kern(e[1]) if e[0] == "cmd" else e)
        befehle = [e for e in ereignisse if e[0] == "cmd"]
        mehrere = len(befehle) >= 2
        erster = next((nr for nr, e in enumerate(befehle) if e[7]), None)
        stapel = []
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
                _, woerter, here, ziele, trenner, zuw, kern, echt = e
                if nr == 0 and not trenner:
                    trenner = vor
                self.befehl(woerter, here, ziele, trenner, zuw, kern, echt,
                            nr == erster, mehrere, ctx, tiefe)
        self.kinder([ohne_koerper], start, tiefe, vor)      # Substitutionen außerhalb von Befehlswörtern

    def kinder(self, texte, ctx, tiefe, trenner):
        """Analysiert die Substitutionen, deren Marken in `texte` stehen (je Marke einmal)."""
        for text in texte:
            for m in MARKE.finditer(text):
                index = int(m.group(1))
                if index in self.erledigt or index >= len(self.store):
                    continue
                self.erledigt.add(index)
                for skript in self.store[index]:
                    self.analysiere(skript, ctx.kopie(), tiefe + 1, trenner)

    def heredoc(self, kopf, inhalt, ctx, tiefe):
        """Heredoc-Körper, die eine Shell ausführt, als eigenes Skript prüfen."""
        woerter = {os.path.basename(w) for w in re.split(r"[\s;|&()<>'\"$`]+", kopf) if w}
        if woerter & SHELLS:
            self.analysiere(inhalt, ctx, tiefe + 1)

    def befehl(self, woerter, here, ziele, trenner, zuw, kern, echt, erster, mehrere, ctx, tiefe):
        self.kinder(woerter + here + ziele, ctx, tiefe, trenner)
        if ctx.alt is not None and not ctx.alt_aktiv:
            if kern and kern[0] in ("exit", "return") and trenner == "||" and ctx.nach_cd:
                ctx.alt = None                      # cd … || exit: scheitert das cd, endet das Skript
            elif trenner != "&&":
                ctx.alt_aktiv = True
        ctx.nach_cd = False
        if kern is None:
            if not echt:                            # reine Zuweisung gilt für den Rest
                for k, v in zuw.items():
                    setze_var(ctx, k, v)
            return
        name, args_roh = kern[0], kern[1:]
        env_zuw = {}
        for k, v in zuw.items():                    # nur die Umgebung des Kindprozesses, nicht die Expansion
            wert = expandiere(v, ctx)               # seiner Argumente: X=a cmd "$X" sieht das alte X
            env_zuw[k] = v if wert is None else wert
        self.befehle.append(Befehl(
            name=name, args=[expandiere(a, ctx) for a in args_roh], args_roh=list(args_roh),
            verz=ctx.cwd, alt_verz=ctx.alt if ctx.alt_aktiv else None,
            kette_erster=erster, kette_mehrere=mehrere, env_zuw=env_zuw))

        if name == "export":
            for a in args_roh:
                m = ZUWEISUNG.match(a)
                if m:
                    setze_var(ctx, m.group(1), m.group(2))
        elif name in ("cd", "pushd"):
            self.wechsle_verzeichnis(args_roh, trenner, ctx)
        elif name == "popd":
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
        ctx.cwd = neu


def zerlege(befehl, cwd, env):
    """Zerlegt `befehl` in einfache Befehle (alle Skripte, auch verschachtelte, in Ausführungsreihenfolge je Skript).

    `cwd`: Startverzeichnis (None = unbekannt), `env`: Umgebung des Hooks. Wirft `NichtZerlegbar`, wenn der Text
    sich nicht zerlegen lässt, und `Blockiert("NS-HOOK")` bei mehr als `MAX_TIEFE` Verschachtelungsebenen.
    """
    env = dict(env)
    home = os.path.normpath(env.get("HOME") or os.path.expanduser("~"))
    ctx = Kontext(os.path.normpath(cwd) if cwd else None, home, env)
    lauf = _Lauf()
    try:
        lauf.analysiere(befehl, ctx, 0)
    except (ValueError, IndexError, RecursionError) as fehler:
        raise NichtZerlegbar(str(fehler) or type(fehler).__name__) from fehler
    return lauf.befehle
