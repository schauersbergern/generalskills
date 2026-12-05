"""Gemeinsame Basis der Hook-Modi (Spec § 4.2): Eingabe lesen, Block-Meldungen, wirksames Startverzeichnis.

Nur Standardbibliothek, läuft unter `/usr/bin/python3` 3.9.
"""
from __future__ import annotations

import json
import os


class Blockiert(Exception):
    """Eine Regel sperrt den Aufruf. `regel` ist die volle ID (`NS-AGENT`), `text` der Rest der Meldung.

    Meldungsform: `NS-<REGEL>: <was gesperrt ist> (<Ort>). Stattdessen: <Ersatz>.`
    """

    def __init__(self, regel: str, text: str):
        super().__init__(f"{regel}: {text}")
        self.regel = regel
        self.text = text


class EingabeFehler(Exception):
    """Die Hook-Eingabe ist unbrauchbar; der Text nennt die Art des Fehlers für die Meldung `NS-HOOK`."""


def hook_fehler(art: str) -> Blockiert:
    """Block wegen eines eigenen Fehlers des Hooks (TF1-D6): ein kaputter Hook darf nicht still alles durchlassen."""
    return Blockiert(
        "NS-HOOK",
        f"Prüfung fehlgeschlagen ({art}). Der Aufruf bleibt gesperrt, bis der Hook läuft; "
        "melde das im Bericht.",
    )


def lies_eingabe(text: str) -> dict:
    """Hook-JSON als Objekt; `tool_input` ist, wenn vorhanden, ebenfalls ein Objekt."""
    try:
        eingabe = json.loads(text)
    except ValueError as fehler:
        raise EingabeFehler("ungültiges JSON") from fehler
    if not isinstance(eingabe, dict):
        raise EingabeFehler("Eingabe ist kein Objekt")
    if "tool_input" in eingabe and not isinstance(eingabe["tool_input"], dict):
        raise EingabeFehler("tool_input ist kein Objekt")
    return eingabe


def start_verzeichnis(eingabe: dict) -> str:
    """Wirksames Startverzeichnis des Befehls: `cwd` der Eingabe als absoluter `realpath`, sonst das des Hooks."""
    cwd = eingabe.get("cwd")
    return os.path.realpath(cwd) if cwd is not None else os.getcwd()
