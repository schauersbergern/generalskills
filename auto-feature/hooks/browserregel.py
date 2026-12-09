"""Regel `NS-BROWSER` (TF6 Spec § 4.10): Im Browser (Playwright-MCP) nur lokale Ursprünge, kein `browser_run_code_unsafe`.

Nur Standardbibliothek, läuft unter `/usr/bin/python3` 3.9. `subagent.py browser` importiert das Modul erst im Modus, damit ein
Importfehler hier nicht über `bash` jeden Bash-Aufruf der Agent-Typen sperrt.

Die Regel richtet sich nach dem Namensende des Werkzeugs (`…__browser_navigate`, `…__browser_tabs`, `…__browser_run_code_unsafe`);
jedes andere Werkzeug geht durch. Ob eine URL lokal ist, entscheidet nicht der Host aus `urlsplit` allein: Python und der
WHATWG-Parser des Browsers lesen manche URLs verschieden (gemessen unter 3.9.6: `http://example.com\\@localhost/` hat für
Python den Host `localhost`, Chromium öffnet `example.com`; `http://evil.com[::1]/` liefert den Host `::1`; `http:evil.com` ist
für Python hostlos). Darum sperrt die Regel vorab jede URL mit `\\`, Leerzeichen, Steuerzeichen oder Nicht-ASCII-Zeichen
und verlangt das Präfix `http://` oder `https://`; den Host liest sie selbst aus dem Authority-Teil, in dem sie nur die Formen
`<Host>[:<Port>]` und `[::1][:<Port>]` zulässt (ein `@` dort sperrt, im Pfad und in der Query nicht).
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit

from hookbasis import Blockiert, EingabeFehler

REGEL = "NS-BROWSER"
ENDE = "Externe Doku: WebFetch."
ERSATZ_URL = ("Stattdessen: nur localhost, 127.0.0.1, ::1 oder einen Compose-Dienst ohne Punkt aufrufen, mit http:// oder "
              "https://; Leerzeichen, Backslash und Nicht-ASCII-Zeichen in der URL prozentkodieren (%20, %C3%BC).")
ERSATZ_CODE = "Stattdessen: browser_snapshot, browser_click, browser_type und die übrigen Werkzeuge benutzen."
MAX_ANZEIGE = 200

NAVIGATE = "browser_navigate"
TABS = "browser_tabs"
RUN_CODE = "browser_run_code_unsafe"

# Zeichen, bei denen Python und der Browser die URL verschieden lesen können: `\`, Leerzeichen und Steuerzeichen (U+0000 bis
# U+0020, U+007F) und alles außerhalb von ASCII, überall in der URL.
UNSICHER = re.compile(r"[\\\x00-\x20\x7f]|[^\x00-\x7f]")
# Authority genau als `<Host>[:<Port>]`; der Host aus ASCII-Buchstaben, Ziffern, `.` und `-`. Ein `@` (Anmeldedaten vor dem Host)
# passt nicht hinein und sperrt damit; im Pfad oder in der Query bleibt es frei (`?mail=a@b.de`).
AUTHORITY = re.compile(r"([A-Za-z0-9.-]+)(?::[0-9]*)?\Z", re.ASCII)
# Hostname ohne Punkt (Compose-Dienst, `localhost`): beginnt mit einem ASCII-Buchstaben, sonst Buchstaben, Ziffern, `-`.
DIENST = re.compile(r"[A-Za-z][A-Za-z0-9-]*\Z", re.ASCII)
IPV6_LOKAL = re.compile(r"\[::1\](?::[0-9]*)?\Z", re.ASCII)
LOKALE_HOSTS = ("localhost", "127.0.0.1")


def _ist_lokal(url: str) -> bool:
    """`True` nur für `about:blank` und `http(s)`-URLs mit lokalem Host (Spec § 4.10)."""
    if url == "about:blank":
        return True
    if not url.startswith(("http://", "https://")) or UNSICHER.search(url):
        return False
    try:
        authority = urlsplit(url).netloc
    except ValueError:
        return False
    if IPV6_LOKAL.fullmatch(authority):
        return True
    treffer = AUTHORITY.fullmatch(authority)
    if treffer is None:
        return False
    host = treffer.group(1).lower()
    return host in LOKALE_HOSTS or DIENST.fullmatch(host) is not None


def _pruefe_url(url, werkzeug: str) -> None:
    if not isinstance(url, str):
        raise EingabeFehler("url ist kein Text")
    if not _ist_lokal(url):
        raise Blockiert(REGEL, f"{url[:MAX_ANZEIGE]!r} ist kein lokaler Ursprung ({werkzeug}). {ERSATZ_URL} {ENDE}")


def pruefe(tool_name: str, tool_input: dict) -> None:
    """Wirft `Blockiert("NS-BROWSER", …)`, wenn der Aufruf gesperrt ist; `EingabeFehler` bei einer `url` ohne Text."""
    werkzeug = tool_name.rpartition("__")[2]
    if werkzeug == RUN_CODE:
        raise Blockiert(REGEL, f"Code im Browser ausführen ist gesperrt ({RUN_CODE}). {ERSATZ_CODE} {ENDE}")
    url = tool_input.get("url")
    if url is None:
        return
    if werkzeug == NAVIGATE or (werkzeug == TABS and tool_input.get("action") == "new"):
        _pruefe_url(url, werkzeug)
