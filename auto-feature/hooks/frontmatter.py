"""Strenger Leser für den Block `hooks:` im Frontmatter (Spec § 4.1, § 9 W1/W3, § 4.9).

Er akzeptiert nur die Struktur aus § 4.1: `hooks:` → Ereignis → Liste von Einträgen mit `matcher` (optional) und
`hooks` → Liste von Hooks mit `type`, `command`, `timeout`, `onFailure` und (TF2) `once: true`. Jede andere Form ist ein `ValueError`,
denn ein still falsch gelesener Block ließe den Pfadtest und die Live-Probe ein Phantom prüfen. Ohne `hooks:`
im Frontmatter (oder ohne Frontmatter) ist das Ergebnis `{}`.

Gelesen wird eine kleine YAML-Teilmenge: Block-Mappings und Block-Listen von Mappings, Einrückung nur mit
Leerzeichen, Werte als Zahl, in Anführungszeichen oder einfaches Wort. Kommentare, Tabulatoren, Flow-Syntax,
doppelte Schlüssel und Boolesche Werte lehnt er ab, mit einer Ausnahme: Das Feld `once` des Hooks kennt nur `true`. Nur Standardbibliothek, läuft unter `/usr/bin/python3` 3.9.
"""
from __future__ import annotations

import re

KOPF = re.compile(r"\A---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.S)
TOP_SCHLUESSEL = re.compile(r"[A-Za-z][A-Za-z0-9_-]*:")
ZEILE = re.compile(r"([A-Za-z][A-Za-z0-9_]*):(?: (.*))?\Z")
DOPPELT = re.compile(r'"((?:[^"\\]|\\["\\])*)"\Z')
EINFACH = re.compile(r"'((?:[^']|'')*)'\Z")
WORT = re.compile(r"[A-Za-z0-9_|./$-][^\s:#]*\Z")
GESPERRTE_WOERTER = {"true", "false", "yes", "no", "on", "off", "null", "y", "n"}

HOOK_FELDER = {"type", "command", "timeout", "onFailure", "once"}
EINTRAG_FELDER = {"matcher", "hooks"}
AUSFALL = {"block", "continue"}


def _fehler(nr: int, text: str) -> ValueError:
    return ValueError(f"Frontmatter, Zeile {nr}: {text}")


def _skalar(roh: str, nr: int):
    roh = roh.rstrip()
    m = DOPPELT.match(roh)
    if m:
        return re.sub(r'\\(["\\])', r"\1", m.group(1))
    m = EINFACH.match(roh)
    if m:
        return m.group(1).replace("''", "'")
    if re.fullmatch(r"[0-9]+", roh):
        return int(roh)
    if WORT.match(roh) and roh.lower() not in GESPERRTE_WOERTER:
        return roh
    raise _fehler(nr, f"Wert nicht lesbar: {roh!r}")


class _Leser:
    def __init__(self, zeilen: list):
        self.zeilen = zeilen            # (Zeilennummer, Einrückung, Text)
        self.pos = 0

    def vorschau(self):
        return self.zeilen[self.pos] if self.pos < len(self.zeilen) else None

    def block(self, mindest: int):
        zeile = self.vorschau()
        if zeile is None or zeile[1] < mindest:
            nr = zeile[0] if zeile else self.zeilen[-1][0] if self.zeilen else 0
            raise _fehler(nr, "Block erwartet (tiefer eingerückt)")
        if zeile[2].startswith("- ") or zeile[2] == "-":
            return self.liste(zeile[1])
        return self.mapping(zeile[1])

    def mapping(self, einzug: int, erste: tuple = None) -> dict:
        ergebnis: dict = {}
        while True:
            if erste is not None:
                nr, text = erste
                erste = None
            else:
                zeile = self.vorschau()
                if zeile is None or zeile[1] < einzug:
                    return ergebnis
                nr, tiefe, text = zeile
                if tiefe != einzug or text.startswith("-"):
                    raise _fehler(nr, "Einrückung oder Listenzeichen unerwartet")
                self.pos += 1
            m = ZEILE.match(text)
            if not m:
                raise _fehler(nr, f"`schlüssel: wert` erwartet: {text!r}")
            name, wert = m.group(1), m.group(2)
            if name in ergebnis:
                raise _fehler(nr, f"Schlüssel {name!r} doppelt")
            if wert is None or not wert.strip():
                ergebnis[name] = self.block(einzug + 1)
            elif name == "once" and wert.strip() == "true":
                ergebnis[name] = True                    # einziges Boolesches Feld (Spec § 4.1), nur `true`
            else:
                ergebnis[name] = _skalar(wert, nr)

    def liste(self, einzug: int) -> list:
        ergebnis: list = []
        while True:
            zeile = self.vorschau()
            if zeile is None or zeile[1] < einzug:
                return ergebnis
            nr, tiefe, text = zeile
            if tiefe != einzug or not text.startswith("- "):
                raise _fehler(nr, "Listeneintrag `- schlüssel: wert` erwartet")
            rest = text[2:]
            if not rest or rest[0] == " ":
                raise _fehler(nr, "genau ein Leerzeichen nach `-`")
            self.pos += 1
            ergebnis.append(self.mapping(einzug + 2, (nr, rest)))


def _pruefe(hooks: dict) -> None:
    for ereignis, eintraege in hooks.items():
        if not isinstance(eintraege, list) or not eintraege:
            raise ValueError(f"hooks.{ereignis}: nicht-leere Liste erwartet")
        for eintrag in eintraege:
            if not set(eintrag) <= EINTRAG_FELDER or "hooks" not in eintrag:
                raise ValueError(f"hooks.{ereignis}: Eintrag nur mit matcher und hooks, hooks ist Pflicht")
            if "matcher" in eintrag and not (isinstance(eintrag["matcher"], str) and eintrag["matcher"]):
                raise ValueError(f"hooks.{ereignis}: matcher ist kein Text")
            if not isinstance(eintrag["hooks"], list) or not eintrag["hooks"]:
                raise ValueError(f"hooks.{ereignis}: hooks ist keine nicht-leere Liste")
            for hook in eintrag["hooks"]:
                if not set(hook) <= HOOK_FELDER or hook.get("type") != "command":
                    raise ValueError(f"hooks.{ereignis}: Hook nur mit type: command, command, timeout, onFailure")
                if not (isinstance(hook.get("command"), str) and hook["command"]):
                    raise ValueError(f"hooks.{ereignis}: command fehlt oder ist leer")
                if "timeout" in hook and not isinstance(hook["timeout"], int):
                    raise ValueError(f"hooks.{ereignis}: timeout ist keine ganze Zahl")
                if "onFailure" in hook and hook["onFailure"] not in AUSFALL:
                    raise ValueError(f"hooks.{ereignis}: onFailure nur block oder continue")
                if "once" in hook and hook["once"] is not True:
                    raise ValueError(f"hooks.{ereignis}: once nur true")


def lies_hooks(text: str) -> dict:
    """Der Block `hooks:` des Frontmatters als dict (Ereignis → Liste von Einträgen); `{}` ohne `hooks:`."""
    if not text.startswith("---"):
        return {}
    m = KOPF.match(text)
    if not m:
        raise ValueError("Frontmatter nicht geschlossen")
    zeilen = m.group(1).split("\n")
    start = [i for i, z in enumerate(zeilen) if re.match(r"hooks:", z)]
    if not start:
        return {}
    if len(start) > 1:
        raise ValueError("hooks: kommt mehrfach vor")
    if zeilen[start[0]].strip() != "hooks:":
        raise ValueError("hooks: muss allein in der Zeile stehen")
    block = []
    for i in range(start[0] + 1, len(zeilen)):
        zeile = zeilen[i]
        if not zeile.strip():
            continue
        if zeile[0] not in " \t":
            if TOP_SCHLUESSEL.match(zeile):          # nur ein nächster Schlüssel beendet den Block
                break
            raise _fehler(i + 2, f"Zeile in Spalte 0, die kein Schlüssel ist, im Block hooks: {zeile!r}")
        if "\t" in zeile or zeile.lstrip().startswith("#"):
            raise _fehler(i + 2, "Tabulator oder Kommentar nicht erlaubt")
        block.append((i + 2, len(zeile) - len(zeile.lstrip(" ")), zeile.strip(" ")))
    if not block:
        raise ValueError("hooks: ohne Inhalt")
    leser = _Leser(block)
    hooks = leser.block(1)
    if leser.vorschau() is not None or not isinstance(hooks, dict):
        raise _fehler(leser.vorschau()[0] if leser.vorschau() else block[0][0], "hooks: Struktur unerwartet")
    _pruefe(hooks)
    return hooks
