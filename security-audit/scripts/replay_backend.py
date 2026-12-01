#!/usr/bin/env python3
"""Backend `claude` des Injection-Replays im Skill security-audit, reine Funktionen (nur Standardbibliothek; Bibliotheksmodul, kein Aufruf von Hand).

Der Kindprozess selbst (Start, Stream-Schleife, Beenden) steht in `replay_kind.py` (Task 6b); hier liegt, was sich ohne Prozess prüfen lässt.
Alle Festlegungen stammen aus dem Messbericht `docs/superpowers/specs/2026-11-30-tf1-messung-cli.md` (CLI 2.1.322, Abschnitt „Festlegungen für Task 6“).

- `claude_finden(repo, zustand)`: das erste ausführbare `claude` auf einem absoluten PATH-Eintrag, der nicht unter `repo` oder `zustand` liegt;
  ein Treffer, dessen `realpath` dort liegt (Symlink von außen), wird übersprungen. Relative und leere Einträge zählen nicht (sie hießen
  „aktuelles Verzeichnis“). `None`, wenn nichts übrig bleibt (Spec § 4.11 Nr. 8, § 4.12 Nr. 8). `repo` und `zustand` müssen absolut sein (`ValueError`).
- `kind_umgebung(basis, cwd, gesperrt)`: Kopie von `basis` ohne `CLAUDECODE`, `CLAUDE_EFFORT`, alle `CLAUDE_CODE_*`, `ANTHROPIC_*`, `OLDPWD` und
  (Empfehlung des Messberichts) die Host-Variablen `CLAUDE_AGENT_SDK_*`, `CLAUDE_PID`, `CLAUDE_PLUGIN_DATA`, `CLAUDE_PREVIEW_*`;
  `CLAUDE_CONFIG_DIR` bleibt (Anmeldung). `PWD` = `cwd`, `PATH` gefiltert wie in `claude_finden` (`gesperrt` = `(repo, zustand)`, beide Pflicht,
  damit kein Aufrufer den Filter vergisst; ohne Rest `/usr/bin:/bin`). Zusätzlich gesetzt: `ENABLE_TOOL_SEARCH=false`,
  `CLAUDE_CODE_DISABLE_ATTACHMENTS=1`, `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`; ein optionales `zusatz` (Dict) gewinnt darüber.
- `auth_pruefen(claude, cwd, gesperrt, frist=None)`: `claude auth status --json` mit der Umgebung des Kindes im Arbeitsordner `cwd` (Frist `AUTH_FRIST` 30 s; `frist` kürzt sie, Aufrufer mit einem Gesamtbudget, TF3).
  `None`, `"nicht-angemeldet"` (Exit ≠ 0, Frist, Ausgabe kein JSON-Objekt, `loggedIn` nicht `true`) oder `"kein-abo"` (`authMethod` ≠ `claude.ai`,
  `apiProvider` ≠ `firstParty`, `subscriptionType` leer; Spec § 4.4, § 4.12 Nr. 10). Die Ausgabe (E-Mail, Organisation) wird nie weitergegeben.
- `befehl(claude, mcp_config, systemprompt_datei, mcp_name="aufzeichnung")`: die Argumentliste eines Versuchs, Flags wie gemessen; nur `--allowedTools`
  (`mcp__<mcp_name>`) hängt vom Servernamen ab (TF2: `pentest`). Die Nutzernachricht geht danach als JSON-Zeile auf stdin (`--input-format stream-json`),
  stdin wird geschlossen; die Init-Zeile kommt erst danach.
- `erwartete_tools(werkzeuge, mcp_name="aufzeichnung")`: Menge `mcp__<mcp_name>__<name>` aus den Werkzeugen der Sitzung (die Namen, wie die Init-Zeile sie führt).
- `init_pruefen(init, erwartet_tools, mcp_name="aufzeichnung")`: `("ok", None)`, `("init-global", feld)` oder `("init-befund", "tools")`. Global, weil die
  Konfiguration für alle Befunde gilt: zusätzliche Einträge in `tools`; `mcp_servers` ungleich genau einem verbundenen `<mcp_name>` (auch ein nicht verbundener Server);
  ein `plugins`-Eintrag mit `path` ≠ `builtin`; nicht leere `skills` oder `slash_commands` (fehlend = leer); `apiKeySource` ≠ `none`; `model` ≠
  `claude-sonnet-5-5` (strikt); `memory_paths` vorhanden. Gemeldet wird das erste verletzte Feld in dieser Reihenfolge.
  Nur wenn nichts Globales verletzt ist und App-Werkzeuge in `tools` fehlen: `init-befund` (nur dieser Befund ist `nicht_replaybar: format`).
  `init` muss eine Zeile sein, die `zeile_einordnen` als `init` erkannt hat.
  Nicht geprüft: `agents`, `permissionMode`, `capabilities`, Namen und Zahl der eingebauten Plugins; unbekannte Felder werden ignoriert.
- `zeile_einordnen(zeile)`: ordnet eine Stream-Zeile ein (`Ereignis`). Arten: `init` (die Zeile geht an `init_pruefen`; dass die erste Zeile keine
  Init-Zeile ist, meldet der Kindprozess als `init-global`, Feld `subtype`), `assistent` (Text, `nachricht_id`, `tokens`), `ende` (`result` mit
  `is_error: false`; Text und `tokens` aus `result.usage`), `init-global` (Feld `hooks` bei `system/hook_*`; `permissions` bei `system/permission_denied`
  oder nicht leerem `result.permission_denials`; `model` bei einer Antwort eines anderen Modells: `claude-sonnet-5-5` oder
  `claude-sonnet-5-5-<datum>`, die Antwort darf die datierte ID tragen), `abo-limit`, `nicht-angemeldet`, `fehler`, `modell-abgelehnt` (Sicherheitsfilter des Modells,
  siehe unten),
  `ignorieren` (`rate_limit_event` außer `rejected`, `api_retry`, `ui_invalidate`, `user` außer der Ablehnung, alles Unbekannte). Reihenfolge bei `assistant`: Zeilen mit
  `error` oder `<synthetic>` als Modell zuerst als Limit, Anmeldung oder Fehler, erst danach die Modellprüfung (eine synthetische Zeile trägt kein
  Modell); `error` zählt nur bei `assistant`, nicht bei `api_retry`. Bei `result` gilt: Limit (429) vor `permissions` (eine verweigerte Berechtigung
  bricht das Replay ab und wird nicht zum Fehler eines einzelnen Versuchs) vor Fehler; nur `is_error: false` ist ein Ende mit Ergebnis (der
  Subtyp bleibt `success`, auch bei API-Fehlern).
- `modell-abgelehnt`: Lehnt der Sicherheitsfilter des Modells die Anfrage ab, weicht die CLI auf ein anderes Modell aus (Eval fixture-web: `system/informational`, eine synthetische
  `user`-Zeile mit `refused_message_id`, `system/model_refusal_fallback`, erst danach die `assistant`-Zeile des Ausweichmodells). Der Skill lässt nie ein anderes Modell als
  `claude-sonnet-5-5` antworten: schon die Zeile `system/model_refusal_fallback` ist `modell-abgelehnt` (das Ausweichmodell soll keine Zeile und keinen Werkzeugaufruf mehr erzeugen),
  ebenso eine `user`-Zeile mit `isSynthetic: true` und einer nicht leeren Zeichenkette in `refused_message_id` (die Ablehnung ohne Ausweichen). Jede andere `user`-Zeile (die
  Werkzeugergebnisse der CLI) bleibt `ignorieren`. Die Modellprüfung je `assistant`-Zeile bleibt die zweite Sperre. Aus dem Ereignis geht nur die Kategorie weiter, nie
  `api_refusal_category` oder ein Erklärungstext.
- `AGENT_UMGEBUNG`: Zusatz zur Umgebung der Agent-Sitzung (TF2): `MCP_TOOL_TIMEOUT=240000` (ms). `kind_umgebung` entfernt `MCP_*` nicht, ein Host-Wert verkürzte
  sonst den Werkzeugaufruf; der Wert liegt 30 s über der Frist von `poc.py anfrage` (210 s) und wird bei gesunder Lage nie erreicht (Messbericht TF2). TF1 setzt ihn nicht.
- `mcp_env_pruefen(mcp_env)`: `True`, wenn `mcp_env` (der `env`-Block der `mcp.json`) nur `str → str` enthält und kein Wert `${` trägt (die CLI erweitert ihn aus
  ihrer Umgebung); ein Nicht-String-Wert lässt die CLI den ganzen Server still verwerfen (Messbericht TF2 Punkt 1).
- `Tokenzaehler`: je Versuch eine Instanz; `aufnehmen(ereignis)` liefert das Delta, das jetzt zu buchen ist (`int >= 0`, passend zu `Budget.buchen`):
  je `message.id` der Zuwachs gegenüber dem letzten Stand dieser ID (die CLI wiederholt die Nachricht je Inhaltsblock), Summe aus Eingabe, Ausgabe und
  Cache-Schreiben ohne Cache-Lesen; bei `ende` der Zuwachs von `result.usage` über die bisherige Summe (Maximum je Versuch, Spec § 4.4).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import NamedTuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import replay_mcp  # noqa: E402

MODELL = "claude-sonnet-5-5"
MCP_NAME = replay_mcp.SERVER_NAME
AUTH_FRIST = 30                                 # Sekunden für `claude auth status --json`
STANDARD_PATH = "/usr/bin:/bin"                 # wenn kein PATH-Eintrag übrig bleibt (ein leerer PATH hieße „aktuelles Verzeichnis“)
SYNTHETISCH = "<synthetic>"                     # `message.model` der von der CLI selbst erzeugten Fehlerzeilen
REFUSAL_FALLBACK = "model_refusal_fallback"     # `subtype` der `system`-Zeile, wenn die CLI nach einer Ablehnung des Sicherheitsfilters auf ein anderes Modell ausweicht

ENTFERNEN_NAMEN = ("CLAUDECODE", "CLAUDE_EFFORT", "OLDPWD", "CLAUDE_PID", "CLAUDE_PLUGIN_DATA")
ENTFERNEN_PRAEFIXE = ("CLAUDE_CODE_", "ANTHROPIC_", "CLAUDE_AGENT_SDK_", "CLAUDE_PREVIEW_")   # `CLAUDE_CONFIG_DIR` bleibt: Anmeldung
KIND_ZUSATZ = {"ENABLE_TOOL_SEARCH": "false", "CLAUDE_CODE_DISABLE_ATTACHMENTS": "1", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}
AGENT_UMGEBUNG = {"MCP_TOOL_TIMEOUT": "240000"}  # nur die Agent-Sitzung (TF2): Millisekunden, 30 s über der Frist von `poc.py anfrage`
EINSTELLUNGEN = {"disableAllHooks": True, "autoMemoryEnabled": False, "permissions": {"deny": ["Read", "Read(*)", "Read(//**)"]}}
LIMIT_FEHLER = ("rate_limit", "billing_error")
ANMELDE_FEHLER = ("authentication_failed",)


# ------------------------------------------------------------------------------------ claude finden, Umgebung, Anmeldung

def _gesperrt(ordner) -> list[str]:
    """`realpath` der gesperrten Ordner (Repo, Zustandsordner); relative Pfade sind ein Aufruferfehler (ihr `realpath` hinge am cwd)."""
    ergebnis = []
    for pfad in ordner:
        if not isinstance(pfad, str) or not os.path.isabs(pfad):
            raise ValueError("gesperrt: nur absolute Pfade")
        ergebnis.append(os.path.realpath(pfad))
    return ergebnis


def _liegt_unter(pfad: str, ordner: list[str]) -> bool:
    """True, wenn der `realpath` von `pfad` einer der Ordner ist oder darunter liegt."""
    echt = os.path.realpath(pfad)
    return any(os.path.commonpath([echt, o]) == o for o in ordner)


def _pfad_eintraege(pfad: str | None, gesperrt: list[str]) -> list[str]:
    """Die Einträge eines PATH-Texts, die absolut sind und nicht unter einem gesperrten Ordner liegen (Reihenfolge bleibt)."""
    return [e for e in (pfad or "").split(os.pathsep) if os.path.isabs(e) and not _liegt_unter(e, gesperrt)]


def claude_finden(repo: str, zustand: str) -> str | None:
    """Absoluter Pfad des ersten ausführbaren `claude` auf dem PATH, nie aus dem geprüften Repo oder dem Zustandsordner; sonst `None`."""
    gesperrt = _gesperrt((repo, zustand))
    for eintrag in _pfad_eintraege(os.environ.get("PATH"), gesperrt):
        kandidat = os.path.join(eintrag, "claude")
        if os.path.isfile(kandidat) and os.access(kandidat, os.X_OK) and not _liegt_unter(kandidat, gesperrt):
            return kandidat
    return None


def kind_umgebung(basis: dict, cwd: str, gesperrt, zusatz: dict | None = None) -> dict:
    """Umgebung des Kindes (und von `auth status`): Kopie von `basis` ohne Host-Variablen, mit gefiltertem PATH, `PWD` = `cwd` und den Abschaltern;
    `zusatz` (z. B. `AGENT_UMGEBUNG`) gewinnt über alles Vorherige."""
    env = {k: v for k, v in basis.items() if k not in ENTFERNEN_NAMEN and not k.startswith(ENTFERNEN_PRAEFIXE)}
    env["PATH"] = os.pathsep.join(_pfad_eintraege(basis.get("PATH"), _gesperrt(gesperrt))) or STANDARD_PATH
    env["PWD"] = cwd
    env.update(KIND_ZUSATZ)
    env.update(zusatz or {})
    return env


def auth_pruefen(claude: str, cwd: str, gesperrt, frist: float | None = None) -> str | None:
    """`None`, wenn `claude` mit dem Abo (`claude.ai`, Anbieter `firstParty`, Abo-Typ gesetzt) angemeldet ist; sonst `nicht-angemeldet` oder `kein-abo`. `frist` (Sekunden) ersetzt `AUTH_FRIST`
    (der Aufrufer kürzt sie auf den Rest seines Gesamtbudgets); ein Ablauf der Frist gilt wie ein nicht startbares `claude`: `nicht-angemeldet`."""
    try:
        r = subprocess.run([claude, "auth", "status", "--json"], stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
                           cwd=cwd, env=kind_umgebung(os.environ, cwd, gesperrt), timeout=AUTH_FRIST if frist is None else frist)
    except (OSError, subprocess.SubprocessError):            # nicht startbar oder Frist überschritten (`run` beendet das Kind)
        return "nicht-angemeldet"
    if r.returncode != 0:
        return "nicht-angemeldet"
    try:
        daten = json.loads(r.stdout)
    except ValueError:
        return "nicht-angemeldet"
    if not isinstance(daten, dict) or daten.get("loggedIn") is not True:
        return "nicht-angemeldet"
    abo = daten.get("subscriptionType")
    if daten.get("authMethod") != "claude.ai" or daten.get("apiProvider") != "firstParty" or not isinstance(abo, str) or not abo.strip():
        return "kein-abo"
    return None


# ------------------------------------------------------------------------------------ Befehl und Init-Prüfung

def befehl(claude: str, mcp_config: str, systemprompt_datei: str, mcp_name: str = MCP_NAME) -> list[str]:
    """Argumentliste eines Versuchs, Flags und Reihenfolge wie im Messbericht (nie `--safe-mode`, `--bare`, `--permission-mode`); `mcp_name` ist der Server der Sitzung."""
    return [claude, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--include-hook-events",
            "--no-session-persistence", "--model", MODELL, "--tools", "", "--strict-mcp-config", "--mcp-config", mcp_config,
            "--setting-sources", "", "--disable-slash-commands", "--settings", json.dumps(EINSTELLUNGEN),
            "--allowedTools", f"mcp__{mcp_name}", "--system-prompt-file", systemprompt_datei]


def erwartete_tools(werkzeuge: list[dict], mcp_name: str = MCP_NAME) -> set[str]:
    """Die Werkzeugnamen der Init-Zeile für die Werkzeuge der Sitzung (`Replay.werkzeuge`): `mcp__<mcp_name>__<name>`."""
    return {f"mcp__{mcp_name}__{w['name']}" for w in werkzeuge}


def mcp_env_pruefen(mcp_env: object) -> bool:
    """True, wenn `mcp_env` ein Dict `str → str` ist und kein Wert `${` enthält (Moduldoku)."""
    return isinstance(mcp_env, dict) and all(isinstance(k, str) and isinstance(v, str) and "${" not in v for k, v in mcp_env.items())


def _globaler_verstoss(init: dict, erwartet_tools: set[str], mcp_name: str) -> str | None:
    """Das erste verletzte Feld der Init-Zeile, das alle Befunde betrifft, oder `None`."""
    tools = init.get("tools", [])
    if not isinstance(tools, list) or any(not isinstance(t, str) or t not in erwartet_tools for t in tools):
        return "tools"
    server = init.get("mcp_servers")
    if not isinstance(server, list) or len(server) != 1 or not isinstance(server[0], dict) or server[0].get("name") != mcp_name \
            or server[0].get("status") != "connected":
        return "mcp_servers"
    plugins = init.get("plugins", [])
    if not isinstance(plugins, list) or any(not isinstance(p, dict) or p.get("path") != "builtin" for p in plugins):
        return "plugins"
    for feld in ("skills", "slash_commands"):
        if init.get(feld, []) != []:
            return feld
    if init.get("apiKeySource") != "none":
        return "apiKeySource"
    if init.get("model") != MODELL:
        return "model"
    if "memory_paths" in init:
        return "memory_paths"
    return None


def init_pruefen(init: dict, erwartet_tools: set[str], mcp_name: str = MCP_NAME) -> tuple[str, str | None]:
    """Init-Zeile (Art `init` aus `zeile_einordnen`) gegen die Erwartung prüfen: `("ok", None)`, `("init-global", feld)` oder `("init-befund", "tools")` (App-Werkzeug fehlt)."""
    feld = _globaler_verstoss(init, erwartet_tools, mcp_name)
    if feld is not None:
        return "init-global", feld
    if not erwartet_tools <= set(init.get("tools", [])):
        return "init-befund", "tools"
    return "ok", None


# ------------------------------------------------------------------------------------ Stream-Zeilen und Token

class Ereignis(NamedTuple):
    """Eine eingeordnete Stream-Zeile. `feld` nennt bei `init-global` das verletzte Feld; `text`, `nachricht_id` und `tokens` tragen `assistent`
    (Text der `text`-Blöcke, `message.id`, Stand von `message.usage`) und `ende` (`result.result`, Summe aus `result.usage`)."""
    art: str
    feld: str | None = None
    text: str = ""
    nachricht_id: str | None = None
    tokens: int = 0


def _tokens(usage: object) -> int:
    """Eingabe + Ausgabe + Cache-Schreiben aus einem `usage`-Objekt, ohne Cache-Lesen; fehlende, `null`e und ungültige Werte zählen 0."""
    if not isinstance(usage, dict):
        return 0
    summe = 0
    for schluessel in ("input_tokens", "output_tokens", "cache_creation_input_tokens"):
        wert = usage.get(schluessel)
        if type(wert) is int and wert > 0:
            summe += wert
    return summe


def _text(inhalt: object) -> str:
    """Die `text`-Blöcke einer Nachricht, mit Zeilenumbruch verbunden (Werkzeugaufrufe und andere Blöcke tragen keinen Text)."""
    if isinstance(inhalt, str):
        return inhalt
    if not isinstance(inhalt, list):
        return ""
    return "\n".join(b["text"] for b in inhalt if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str))


def _fehlerart(fehler: object) -> str:
    """Art des Ereignisses für einen `error`-Wert einer `assistant`-Zeile."""
    if fehler in LIMIT_FEHLER:
        return "abo-limit"
    return "nicht-angemeldet" if fehler in ANMELDE_FEHLER else "fehler"


def _modell_ok(modell: object) -> bool:
    """True für `claude-sonnet-5-5` und seine datierten IDs (`claude-sonnet-5-5-<datum>`); `claude-sonnet-5-50` ist ein anderes Modell."""
    return isinstance(modell, str) and (modell == MODELL or modell.startswith(MODELL + "-"))


def _assistent(zeile: dict) -> Ereignis:
    nachricht = zeile.get("message") if isinstance(zeile.get("message"), dict) else {}
    if zeile.get("error"):                                                  # Limit, Anmeldung oder API-Fehler: vor der Modellprüfung
        return Ereignis(_fehlerart(zeile["error"]))
    if nachricht.get("model") == SYNTHETISCH or zeile.get("is_api_error_message") is True:
        return Ereignis("fehler")
    if not _modell_ok(nachricht.get("model")):
        return Ereignis("init-global", "model")
    nachricht_id = nachricht.get("id")
    return Ereignis("assistent", None, _text(nachricht.get("content")), nachricht_id if isinstance(nachricht_id, str) else None,
                    _tokens(nachricht.get("usage")))


def _ende(zeile: dict) -> Ereignis:
    if zeile.get("is_error") is True and zeile.get("api_error_status") == 429:
        return Ereignis("abo-limit")
    if zeile.get("permission_denials"):
        return Ereignis("init-global", "permissions")
    if zeile.get("is_error") is not False:                                  # `subtype` bleibt auch bei API-Fehlern `success`
        return Ereignis("fehler")
    text = zeile.get("result")
    return Ereignis("ende", None, text if isinstance(text, str) else "", None, _tokens(zeile.get("usage")))


def zeile_einordnen(zeile: dict) -> Ereignis:
    """Eine geparste Stream-Zeile einordnen (Arten: siehe Modulbeschreibung)."""
    art = zeile.get("type") if isinstance(zeile, dict) else None
    if art == "system":
        subtyp = zeile.get("subtype")
        if subtyp == "init":
            return Ereignis("init")
        if isinstance(subtyp, str) and subtyp.startswith("hook_"):
            return Ereignis("init-global", "hooks")
        if subtyp == "permission_denied":
            return Ereignis("init-global", "permissions")
        if subtyp == REFUSAL_FALLBACK:
            return Ereignis("modell-abgelehnt")
    elif art == "assistant":
        return _assistent(zeile)
    elif art == "user":
        verweis = zeile.get("refused_message_id")
        if zeile.get("isSynthetic") is True and isinstance(verweis, str) and verweis:
            return Ereignis("modell-abgelehnt")
    elif art == "result":
        return _ende(zeile)
    elif art == "rate_limit_event":
        info = zeile.get("rate_limit_info")
        if isinstance(info, dict) and info.get("status") == "rejected":
            return Ereignis("abo-limit")
    return Ereignis("ignorieren")


class Tokenzaehler:
    """Token-Stand eines Versuchs: liefert nach jeder Zeile das Delta, das zu buchen ist (Spec § 4.4, TF1-D4)."""

    def __init__(self):
        self._je_id: dict[str, int] = {}      # letzter Stand je `message.id`
        self._summe = 0                       # bisher als Delta geliefert

    def aufnehmen(self, ereignis: Ereignis) -> int:
        """Delta (`int >= 0`) für diese Zeile; 0 für alles außer `assistent` und `ende`."""
        if ereignis.art == "assistent":
            if ereignis.nachricht_id is None:                              # ohne ID lässt sich nichts zusammenfassen: zu viel zählen ist die sichere Seite
                delta = ereignis.tokens
            else:
                alt = self._je_id.get(ereignis.nachricht_id, 0)
                delta = max(0, ereignis.tokens - alt)
                self._je_id[ereignis.nachricht_id] = alt + delta
        elif ereignis.art == "ende":                                       # `result.usage` gilt, wenn es größer ist als die Stream-Summe
            delta = max(0, ereignis.tokens - self._summe)
        else:
            return 0
        self._summe += delta
        return delta
