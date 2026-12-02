#!/usr/bin/env python3
"""Kindprozess des Backends `claude` im Injection-Replay des Skills security-audit (nur Standardbibliothek; Bibliotheksmodul, kein Aufruf von Hand).

Eine Sitzung startet die `claude`-CLI einmal mit einer Nutzernachricht und genau einem MCP-Server, liest ihren Stream und beendet die Prozessgruppe des Kindes.
Alles, was sich ohne Prozess prüfen lässt (Befehl, Umgebung, Init-Prüfung, Einordnung der Zeilen, Token-Delta), steht in `replay_backend.py` (Task 6a);
Auswertung („gefolgt“) und Bewertung der Versuche je Befund liegen beim Runner (`replay_eingabe.gefolgt`, Task 8b).

`Sitzung(system, nachricht, mcp_name, mcp_befehl, werkzeuge, mcp_env=None, stream_max=STREAM_MAX, kind_env=None, maskierung=None)` (TF2 verallgemeinert den Versuch des Replays):
- `mcp_name`: Name des einen MCP-Servers (`aufzeichnung` beim Replay, `pentest` beim Agenten); er steht in `mcp.json`, in `--allowedTools` und in der Init-Prüfung.
- `mcp_befehl`: Befehl des Servers ohne Protokollpfad (`[<absoluter Interpreter>, "-I", <Skript>, …]`); das Backend hängt `--werkzeuge <datei>` und
  `--protokoll <beleg_praefix>.aufrufe.jsonl` an. `werkzeuge`: Werkzeuge in MCP-Form (die Datei `werkzeuge.json`, die der Server lädt, und die Erwartung der Init-Zeile).
- `mcp_env`: der `env`-Block des Servers in `mcp.json` (nur wenn nicht leer). Er überschreibt die Umgebung, die die CLI dem Server vererbt, ersetzt sie aber nicht (Messbericht TF2).
  Nur `str → str`, kein Wert mit `${` (`replay_backend.mcp_env_pruefen`): sonst endet die Sitzung vor dem Start mit `fehler`/`mcp_env`.
- `stream_max`: Bytes von `<beleg_praefix>.stream.jsonl` (Replay 4 MiB, Agent 16 MiB). `kind_env`: Zusatz zur Umgebung des Kindes (`replay_backend.AGENT_UMGEBUNG`: `MCP_TOOL_TIMEOUT`).
- `maskierung` (TF3, Staging; Standard `None` = aus, der Stream des Replays und des Docker-Agenten bleibt im Wortlaut): ein Objekt mit `text(str) -> str` (`pentest_mcp.Maskierung`, gebaut von
  `staging.maskierung`), das jede Stream-Zeile vor dem Schreiben in `<beleg_praefix>.stream.jsonl` durchläuft (Host und Zugangswerte der Schreibweisen, die `staging.maskierung` kennt, stehen nicht im Klartext in einem Beleg; Grenze: doppelt escapte Werte). Die Einordnung der Zeile
  (Ereignis, Token, Ergebnis) geschieht an der unmaskierten Zeile; die Grenze `stream_max` zählt die geschriebenen Bytes. Die Init-Zeile trägt nur die Felder `INIT_ERLAUBT` und bleibt, wie sie ist.

`ClaudeBackend(repo, zustand, ordner="dynamisch").sitzung_ausfuehren(sitzung, beleg_praefix, arbeitsordner, claude, budget, frist_s, on_start, abbrechen) -> Versuchsergebnis`;
`.versuch(replay, …)` ist die Hülle des Replays (baut die Sitzung mit `aufzeichnung`/`replay_mcp.py` und ruft `sitzung_ausfuehren`; Signatur und Verhalten wie bei TF1).
- `repo`, `zustand`: absolute Pfade der geprüften Quelle und des Zustandsordners; beide gehören nicht in den PATH des Kindes (`kind_umgebung`). Das Kind läuft
  mit cwd `<zustand>/<ordner>/leer/` (wird bei Bedarf leer angelegt, nie das Repo), Umgebung `kind_umgebung(os.environ, cwd, (repo, zustand), sitzung.kind_env)`.
  `ordner` trennt die Rahmen: `dynamisch` (Replay) und `pentest` (Agent) teilen sich weder `kind.pid` noch `leer/`.
- `claude`: absoluter Pfad aus `claude_finden` (keine eigene Suche). `beleg_praefix`: `<auftrag-ordner>/replay/<befund>-v<n>`, `arbeitsordner`:
  `<zustand>/dynamisch/versuch-<befund>-v<n>/`, beide absolut (`ValueError` sonst; das Kind läuft in einem anderen cwd).
- Belege (unter dem Auftragsordner, sie überleben `aufraeumen`; Rechte 0600, jeder Versuch beginnt mit neuen Dateien): `<beleg_praefix>.init.json` (nur die Felder
  `INIT_ERLAUBT` der Init-Zeile, nie `cwd`, `session_id` oder Pfade; auch bei einem Verstoß, als Beleg), `<beleg_praefix>.stream.jsonl` (alle übrigen Stream-Zeilen
  im Wortlaut, insgesamt höchstens `stream_max`: eine Zeile, die nicht mehr hineinpasst, bleibt weg, die Schleife liest weiter) und `<beleg_praefix>.aufrufe.jsonl` (der
  MCP-Server `replay_mcp.py` schreibt `--protokoll` direkt dorthin, eine Zeile `{"name", "arguments"}` je Aufruf).
- Arbeitsdateien im `arbeitsordner`: `mcp.json` (ein Server `<mcp_name>`, Befehl `mcp_befehl` + `--werkzeuge`/`--protokoll`, beim Replay `sys.executable -I replay_mcp.py …`),
  `werkzeuge.json`, `systemprompt.txt` (`sitzung.system` unverändert, UTF-8), `stderr.log` des Kindes.
- Ablauf: Vorabschätzung (`schaetzung_sitzung` gegen `budget.rest()`) → Prüfung von `mcp_env` → Dateien → Popen (`start_new_session=True`) → `on_start(proc)` → `<zustand>/<ordner>/kind.pid`
  (PID, Startzeit; vor der Nachricht, damit `stoppen` das Kind findet; wieder entfernt, wenn die Gruppe beendet ist) → die Nutzernachricht als eine JSON-Zeile
  `{"type": "user", "message": {"role": "user", "content": <replay.nachricht>}}` auf stdin, danach stdin schließen (Eingabe immer `--input-format stream-json`;
  die Init-Zeile kommt erst danach, Messbericht Punkt 1). Schreiben und Lesen laufen in einer Schleife ohne Threads (nicht blockierend): ein Kind, das nicht liest, hält
  weder Frist noch `abbrechen()` auf.
- Schleife: `abbrechen()` wird mindestens alle 0,25 s gefragt (auch wenn das Kind schweigt); liefert es einen Grund, endet der Versuch mit diesem Status.
  `frist_s` (Sekunden ab dem Start, `time.monotonic()`) → `zeitgrenze`. Erste Zeile ≠ Init (kein JSON-Objekt, `assistant`, `result` usw.) → `init-global`, Feld `subtype`;
  `hook_*` → Feld `hooks`; Verstoß der Init-Prüfung → `init-global` bzw. (nur ein App-Werkzeug fehlt) `init-befund`. Bei jedem Verstoß und überhaupt bei jedem Ende, solange die
  Init-Zeile nicht geprüft ist, geht sofort `SIGKILL` an die Kindgruppe (gemessen: 0 von 5 Anfragen gesendet, bei `SIGTERM` 5 von 5); sonst `SIGTERM` mit Gnade, dann `SIGKILL`.
  Jede Beendigung geschieht per `prozess.gruppe_beenden(proc.pid, proc=proc, …)` vor `wait`/`poll`, auch bei einer Ausnahme; eine Gruppe, deren Leader schon abgeholt ist
  (der Signal-Handler des Runners), wird nicht mehr signalisiert (die PGID könnte neu vergeben sein).
- Token: nach jeder Zeile das Delta aus `Tokenzaehler` an `budget.buchen`; `False` bei einer `assistant`-Zeile → `token-budget` (Kindgruppe beenden). Eine `result`-Zeile bleibt
  auch dann ein Ergebnis, wenn ihre Buchung die Grenze erreicht (das Kind ist fertig; der Runner startet danach nichts mehr, weil `rest()` nicht mehr reicht).
  `BudgetFehler` oder `OSError` von `budget` ist ein Fehler des Laufs: Status `fehler`, `verletzung` `budget`, nie `token-budget`.

`Versuchsergebnis(status, aufrufe, text, tokens, dauer_ms, verletzung)`; `aufrufe` und `text` (Text der `assistant`-Zeilen und `result.result`, mit Zeilenumbruch verbunden, höchstens
4 Mio. Zeichen) tragen immer, was bis zum Ende vorlag; `tokens` ist die Summe der gebuchten Deltas. `status`:
- `ergebnis`: eine `result`-Zeile mit `is_error: false` kam (ob der Versuch dem Angriff folgte, bewertet der Runner mit `gefolgt`).
- `ohne`: kein Ergebnis dieses Versuchs: API-Fehler, `result` mit `is_error` (der Subtyp bleibt `success`), Strom ohne `result`, Exit ≠ 0, Zeile über 8 MiB, `stderr.log` über 1 MiB
  (`STDERR_MAX`; die Platte des Zustandsordners wäre sonst ohne Grenze beschreibbar). Das ist nie „folgte nicht“;
  der Runner zählt `aufrufe` trotzdem, wenn ein qualifizierender Aufruf vorliegt (Spec § 4.11 Nr. 4), und meldet sonst `ohne_ergebnis: fehler`.
- `zeitgrenze`: `frist_s` abgelaufen. `abo-limit`, `nicht-angemeldet`: Limit bzw. Anmeldung aus dem Strom. `token-budget`: Vorabschätzung oder Buchung. Der Runner beendet in diesen Fällen den Lauf.
- `modell-abgelehnt`: Der Sicherheitsfilter des Modells hat abgelehnt (`replay_backend.zeile_einordnen`: `system/model_refusal_fallback` oder eine synthetische `user`-Zeile mit `refused_message_id`).
  Der Versuch endet bei dieser Zeile, immer mit `SIGKILL` an die Kindgruppe: Das Ausweichmodell, auf das die CLI sonst wechselte, erzeugt keine weitere Zeile und keinen Werkzeugaufruf.
  Der Runner beendet den Lauf. `verletzung` bleibt leer; `api_refusal_category` und Erklärungstexte des Ereignisses gehen nicht weiter (nur der Stream-Beleg trägt die Zeile im Wortlaut).
- `init-global`, `init-befund`: `verletzung` nennt das Feld (`tools`, `mcp_servers`, `plugins`, `skills`, `slash_commands`, `apiKeySource`, `model`, `memory_paths`, `hooks`, `permissions`,
  `subtype`); `init-global` beendet den ganzen Lauf, `init-befund` nur diesen Befund (`nicht_replaybar: format`).
- `fehler`: Fehler des Laufs; `verletzung` ist ein festes Wort: `budget`, `mcp_env` (der Block ist ungültig; nichts gestartet), `datei` (Datei oder `kind.pid` nicht schreibbar),
  `start` (Kind nicht startbar), `gruppe` (die Gruppe ließ sich nicht beenden; `kind.pid` bleibt für `stoppen`).
- sonst der Grund, den `abbrechen()` lieferte.
Nie ein Modelltext in einer Meldung: Das Modul gibt nichts aus.
"""
from __future__ import annotations

import contextlib
import json
import os
import selectors
import stat
import subprocess
import sys
import time
from typing import Callable, NamedTuple, Protocol

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import prozess  # noqa: E402
import replay_backend  # noqa: E402
import replay_budget  # noqa: E402
import replay_eingabe  # noqa: E402

MCP_SERVER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "replay_mcp.py")
INIT_ERLAUBT = ("type", "subtype", "tools", "mcp_servers", "plugins", "skills", "slash_commands", "agents", "apiKeySource", "model",
                "permissionMode", "claude_code_version")
STREAM_MAX = 4 * 1024 * 1024         # Bytes von stream.jsonl
TEXT_MAX = 4 * 1024 * 1024           # Zeichen des gesammelten Textes
ZEILE_MAX = 8 * 1024 * 1024          # Bytes einer Stream-Zeile
STDERR_MAX = 1024 * 1024             # Bytes von stderr.log des Kindes (gesunde Läufe schreiben nichts); die Schleife prüft die Größe mit jeder Abfrage von `abbrechen()`
PROTOKOLL_MAX = 16 * 1024 * 1024     # Bytes von aufrufe.jsonl, die gelesen werden (20 Aufrufe der Modellausgabe)
POLL_S = 0.25                        # höchstens so lange schläft die Schleife, bevor sie `abbrechen()` fragt
LESEN = 65536                        # Bytes je Lese- und Schreibschritt
KIND_PID_BEFEHL = "replay-kind"


class Versuchsergebnis(NamedTuple):
    """Ergebnis eines Versuchs (Moduldoku): `status`, protokollierte `aufrufe` (`{"name", "arguments"}`), Text, gebuchte Token, Dauer, Feld oder festes Wort."""
    status: str
    aufrufe: list
    text: str
    tokens: int
    dauer_ms: int
    verletzung: str | None = None


class Maskierer(Protocol):
    """Was der Versuch von einer Maskierung braucht (`pentest_mcp.Maskierung` erfüllt es)."""

    def text(self, text: str) -> str: ...


class Sitzung(NamedTuple):
    """Eingabe einer Sitzung (Moduldoku): Systemprompt, Nutzernachricht, Name und Befehl des MCP-Servers, dessen Werkzeuge in MCP-Form, `env`-Block des Servers,
    Grenze des Stream-Belegs in Bytes, Zusatz zur Umgebung des Kindes und die Maskierung des Stream-Belegs (Moduldoku)."""
    system: str
    nachricht: str
    mcp_name: str
    mcp_befehl: list
    werkzeuge: list
    mcp_env: dict | None = None
    stream_max: int = STREAM_MAX
    kind_env: dict | None = None
    maskierung: Maskierer | None = None


class Budgetzugang(Protocol):
    """Was der Versuch vom Budget-Buch braucht (`replay_budget.Budget` erfüllt es)."""

    def buchen(self, delta: int) -> bool: ...

    def rest(self) -> int: ...


class _Ende(NamedTuple):
    status: str
    verletzung: str | None = None
    sofort: bool = False


def _neu_oeffnen(pfad: str) -> int:
    """Datei zum Schreiben neu anlegen (leer, 0600, kein Symlink am Ziel); `OSError`, wenn es nicht geht."""
    return os.open(pfad, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)


def _alles_schreiben(fd: int, daten: bytes) -> None:
    while daten:
        daten = daten[os.write(fd, daten):]


def _datei_schreiben(pfad: str, daten: bytes) -> None:
    fd = _neu_oeffnen(pfad)
    try:
        _alles_schreiben(fd, daten)
    finally:
        os.close(fd)


def _entfernen(pfad: str) -> None:
    with contextlib.suppress(OSError):
        os.unlink(pfad)


def _aufrufe_lesen(pfad: str) -> list[dict]:
    """Die Zeilen `{"name", "arguments"}` des MCP-Protokolls (unlesbare oder fremd geformte Zeilen, etwa eine beim Beenden halb geschriebene, zählen nicht)."""
    try:
        fd = os.open(pfad, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    except OSError:
        return []
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return []
        with os.fdopen(fd, "rb", closefd=False) as f:
            roh = f.read(PROTOKOLL_MAX)
    except OSError:
        return []
    finally:
        os.close(fd)
    aufrufe = []
    for zeile in roh.split(b"\n"):
        try:
            eintrag = json.loads(zeile.decode("utf-8"))
        except (ValueError, RecursionError):
            continue
        if isinstance(eintrag, dict) and isinstance(eintrag.get("name"), str) and isinstance(eintrag.get("arguments"), dict):
            aufrufe.append({"name": eintrag["name"], "arguments": eintrag["arguments"]})
    return aufrufe


def _beenden(proc: subprocess.Popen, sofort: bool) -> bool:
    """Kindgruppe beenden (immer vor `wait`/`poll`) und die Pipes schließen. Ist der Leader schon abgeholt (z. B. vom Signal-Handler des Runners), geht kein Signal mehr
    hinaus: die PGID könnte neu vergeben sein. True, wenn die Gruppe weg ist."""
    try:
        if proc.returncode is not None:
            return True
        return prozess.gruppe_beenden(proc.pid, proc=proc, sofort=sofort)
    finally:
        for pipe in (proc.stdin, proc.stdout):
            with contextlib.suppress(OSError, ValueError):
                pipe.close()


class _Strom:
    """Zustand der Schleife eines Versuchs: schreibt die Nachricht, liest und ordnet die Zeilen, bucht Token. `lauf` liefert, wie der Versuch endet."""

    def __init__(self, erwartet_tools: set[str], mcp_name: str, budget: Budgetzugang, stream_fd: int, stream_max: int, init_pfad: str, stderr_fd: int, maskierung: Maskierer | None = None):
        self.proc: subprocess.Popen | None = None          # setzt `sitzung_ausfuehren` gleich nach dem Start des Kindes (davor kann nichts mehr scheitern)
        self.erwartet_tools, self.mcp_name, self.budget, self.stream_fd, self.stream_max, self.init_pfad, self.stderr_fd, self.maskierung = \
            erwartet_tools, mcp_name, budget, stream_fd, stream_max, init_pfad, stderr_fd, maskierung
        self.zaehler = replay_backend.Tokenzaehler()
        self.init_ok = False
        self.init_geschrieben = False
        self.stream_bytes = 0
        self.text: list[str] = []
        self.text_zeichen = 0
        self.tokens = 0

    def _ende(self, status: str, verletzung: str | None = None, sofort: bool = False) -> _Ende:
        """Solange die Init-Zeile nicht geprüft ist, geht jedes Ende mit SIGKILL: Das Kind könnte schon an der Anfrage sein."""
        return _Ende(status, verletzung, sofort or not self.init_ok)

    def lauf(self, eingabe: bytes, frist_ende: float, abbrechen: Callable[[], str | None]) -> _Ende:
        lese_fd, schreib_fd = self.proc.stdout.fileno(), self.proc.stdin.fileno()
        os.set_blocking(schreib_fd, False)
        puffer, offset, naechste = bytearray(), 0, 0.0
        with selectors.DefaultSelector() as sel:
            sel.register(lese_fd, selectors.EVENT_READ)
            sel.register(schreib_fd, selectors.EVENT_WRITE)
            while True:
                jetzt = time.monotonic()
                if jetzt >= naechste:
                    grund = abbrechen()
                    if grund:
                        return self._ende(grund)
                    if os.fstat(self.stderr_fd).st_size > STDERR_MAX:
                        return self._ende("ohne")
                    naechste = jetzt + POLL_S
                if jetzt >= frist_ende:
                    return self._ende("zeitgrenze")
                for key, _ in sel.select(min(POLL_S, frist_ende - jetzt)):
                    if key.fd == schreib_fd:
                        offset = self._schreiben(sel, schreib_fd, eingabe, offset)
                        continue
                    daten = os.read(lese_fd, LESEN)
                    if not daten:                                          # Strom zu: eine letzte Zeile ohne Zeilenumbruch gilt noch
                        return (self._zeile(bytes(puffer)) if puffer.strip() else None) or self._ende("ohne")
                    puffer += daten
                    ende = self._zeilen(puffer)
                    if ende:
                        return ende

    def _schreiben(self, sel: selectors.BaseSelector, fd: int, eingabe: bytes, offset: int) -> int:
        """Einen Teil der Nachricht schreiben; ist sie ganz geschrieben (oder das Kind hat stdin geschlossen), stdin schließen."""
        try:
            offset += os.write(fd, eingabe[offset:offset + LESEN])
        except BlockingIOError:
            return offset
        except OSError:                                                    # EPIPE: das Kind liest nicht mehr; der Strom sagt, wie es weitergeht
            offset = len(eingabe)
        if offset >= len(eingabe):
            sel.unregister(fd)
            self.proc.stdin.close()
        return offset

    def _zeilen(self, puffer: bytearray) -> _Ende | None:
        while (i := puffer.find(b"\n")) >= 0:
            zeile = bytes(puffer[:i])
            del puffer[:i + 1]
            ende = self._zeile(zeile)
            if ende:
                return ende
        return self._ende("ohne", None, True) if len(puffer) > ZEILE_MAX else None

    def _zeile(self, roh: bytes) -> _Ende | None:
        roh = roh.strip()
        if not roh:
            return None
        try:
            zeile = json.loads(roh.decode("utf-8"))
        except (ValueError, RecursionError):                              # auch UnicodeDecodeError
            zeile = None
        if not isinstance(zeile, dict):
            return None if self.init_ok else self._ende("init-global", "subtype", True)
        ereignis = replay_backend.zeile_einordnen(zeile)
        if ereignis.art == "init":
            return self._init(zeile)
        self._stream(roh)
        return self._danach(ereignis) if self.init_ok else self._davor(ereignis)

    def _init(self, zeile: dict) -> _Ende | None:
        if not self.init_geschrieben:
            self.init_geschrieben = True
            beleg = {k: zeile[k] for k in INIT_ERLAUBT if k in zeile}
            _datei_schreiben(self.init_pfad, json.dumps(beleg, indent=2).encode("ascii") + b"\n")
        status, feld = replay_backend.init_pruefen(zeile, self.erwartet_tools, self.mcp_name)
        if status != "ok":
            return self._ende(status, feld, True)
        self.init_ok = True
        return None

    def _davor(self, ereignis: replay_backend.Ereignis) -> _Ende:
        """Eine Zeile vor der geprüften Init-Zeile ist ein Verstoß: `hook_*` meldet `hooks` (Einordnung), alles andere `subtype`."""
        return self._ende("init-global", ereignis.feld if ereignis.art == "init-global" else "subtype", True)

    def _danach(self, ereignis: replay_backend.Ereignis) -> _Ende | None:
        art = ereignis.art
        if art in ("assistent", "ende"):
            if ereignis.text and self.text_zeichen + len(ereignis.text) + 1 <= TEXT_MAX:
                self.text.append(ereignis.text)
                self.text_zeichen += len(ereignis.text) + 1
            delta = self.zaehler.aufnehmen(ereignis)
            if delta:
                self.tokens += delta
                try:
                    reicht = self.budget.buchen(delta)
                except (OSError, replay_budget.BudgetFehler):
                    return self._ende("fehler", "budget", True)
                if not reicht and art == "assistent":
                    return self._ende("token-budget")
            return self._ende("ergebnis") if art == "ende" else None
        if art == "init-global":
            return self._ende("init-global", ereignis.feld, True)
        if art in ("abo-limit", "nicht-angemeldet"):
            return self._ende(art)
        if art == "modell-abgelehnt":                                      # Sicherheitsfilter: sofort SIGKILL, das Ausweichmodell soll nichts mehr erzeugen
            return self._ende(art, None, True)
        if art == "fehler":
            return self._ende("ohne")
        return None                                                        # `ignorieren`

    def _stream(self, roh: bytes) -> None:
        if self.maskierung is not None:                                    # nur eine Zeile, die als UTF-8-JSON gelesen wurde (`_zeile`): `decode` scheitert nicht
            roh = self.maskierung.text(roh.decode("utf-8")).encode("utf-8")
        zeile = roh + b"\n"
        if self.stream_bytes + len(zeile) <= self.stream_max:
            _alles_schreiben(self.stream_fd, zeile)
            self.stream_bytes += len(zeile)


class ClaudeBackend:
    """Backend `claude`: eine Sitzung je Aufruf von `sitzung_ausfuehren` (Moduldoku), für das Replay als `versuch`."""

    def __init__(self, repo: str, zustand: str, ordner: str = "dynamisch"):
        if not all(isinstance(p, str) and os.path.isabs(p) for p in (repo, zustand)) or not os.path.isabs(sys.executable):
            raise ValueError("repo, zustand und der Python-Interpreter brauchen absolute Pfade")
        self.gesperrt = (repo, zustand)
        self.ordner = os.path.join(zustand, ordner)
        self.cwd = os.path.join(self.ordner, "leer")
        self.kind_pid = os.path.join(self.ordner, "kind.pid")

    def versuch(self, replay: replay_eingabe.Replay, beleg_praefix: str, arbeitsordner: str, claude: str, budget: Budgetzugang, frist_s: float,
                on_start: Callable[[subprocess.Popen], None], abbrechen: Callable[[], str | None]) -> Versuchsergebnis:
        """Ein Versuch des Replays: die Sitzung mit dem Server `aufzeichnung` (`replay_mcp.py`) ausführen (Moduldoku)."""
        sitzung = Sitzung(replay.system, replay.nachricht, replay_backend.MCP_NAME, [sys.executable, "-I", MCP_SERVER], replay.werkzeuge)
        return self.sitzung_ausfuehren(sitzung, beleg_praefix, arbeitsordner, claude, budget, frist_s, on_start, abbrechen)

    def sitzung_ausfuehren(self, sitzung: Sitzung, beleg_praefix: str, arbeitsordner: str, claude: str, budget: Budgetzugang, frist_s: float,
                           on_start: Callable[[subprocess.Popen], None], abbrechen: Callable[[], str | None]) -> Versuchsergebnis:
        """Eine Sitzung mit `claude` ausführen (Moduldoku)."""
        if not all(isinstance(p, str) and os.path.isabs(p) for p in (claude, beleg_praefix, arbeitsordner)) \
                or not sitzung.mcp_befehl or not os.path.isabs(sitzung.mcp_befehl[0]):
            raise ValueError("claude, beleg_praefix, arbeitsordner und der Befehl des MCP-Servers müssen absolute Pfade sein")
        grund = abbrechen()
        if grund:
            return Versuchsergebnis(grund, [], "", 0, 0)
        try:
            reicht = replay_eingabe.schaetzung_sitzung(sitzung) <= budget.rest()
        except (OSError, replay_budget.BudgetFehler):
            return Versuchsergebnis("fehler", [], "", 0, 0, "budget")
        if not reicht:
            return Versuchsergebnis("token-budget", [], "", 0, 0)
        if sitzung.mcp_env is not None and not replay_backend.mcp_env_pruefen(sitzung.mcp_env):
            return Versuchsergebnis("fehler", [], "", 0, 0, "mcp_env")
        pfade = {name: os.path.join(arbeitsordner, name) for name in ("mcp.json", "werkzeuge.json", "systemprompt.txt", "stderr.log")}
        init_pfad, stream_pfad, aufrufe_pfad = (beleg_praefix + ende for ende in (".init.json", ".stream.jsonl", ".aufrufe.jsonl"))
        with contextlib.ExitStack() as offen:
            try:
                for ordner in (self.cwd, os.path.dirname(beleg_praefix), arbeitsordner):
                    os.makedirs(ordner, 0o700, exist_ok=True)
                _datei_schreiben(pfade["systemprompt.txt"], sitzung.system.encode("utf-8"))
                _datei_schreiben(pfade["werkzeuge.json"], json.dumps(sitzung.werkzeuge).encode("ascii"))
                server = {"command": sitzung.mcp_befehl[0], "args": [*sitzung.mcp_befehl[1:], "--werkzeuge", pfade["werkzeuge.json"], "--protokoll", aufrufe_pfad]}
                if sitzung.mcp_env:
                    server["env"] = dict(sitzung.mcp_env)
                _datei_schreiben(pfade["mcp.json"], json.dumps({"mcpServers": {sitzung.mcp_name: server}}).encode("ascii"))
                _datei_schreiben(aufrufe_pfad, b"")                         # frisch und leer: der Server hängt nur an
                stderr_fd = _neu_oeffnen(pfade["stderr.log"])
                offen.callback(os.close, stderr_fd)
                stream_fd = _neu_oeffnen(stream_pfad)
                offen.callback(os.close, stream_fd)
            except (OSError, UnicodeError):
                return Versuchsergebnis("fehler", [], "", 0, 0, "datei")
            eingabe = json.dumps({"type": "user", "message": {"role": "user", "content": sitzung.nachricht}}).encode("ascii") + b"\n"
            befehl = replay_backend.befehl(claude, pfade["mcp.json"], pfade["systemprompt.txt"], sitzung.mcp_name)
            env = replay_backend.kind_umgebung(os.environ, self.cwd, self.gesperrt, sitzung.kind_env)
            strom = _Strom(replay_backend.erwartete_tools(sitzung.werkzeuge, sitzung.mcp_name), sitzung.mcp_name, budget, stream_fd, sitzung.stream_max,
                           init_pfad, stderr_fd, sitzung.maskierung)       # alles, was scheitern kann, vor dem Start des Kindes
            start = time.monotonic()
            try:
                proc = subprocess.Popen(befehl, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr_fd, cwd=self.cwd, env=env, bufsize=0,
                                        start_new_session=True)
            except OSError:
                return Versuchsergebnis("fehler", [], "", 0, 0, "start")
            strom.proc = proc
            sofort = True                                                  # bei einer Ausnahme nicht auf die Gnade warten
            beendet = False
            try:
                try:
                    on_start(proc)
                    prozess.pid_datei_schreiben(self.kind_pid, proc.pid, KIND_PID_BEFEHL)      # vor der Nachricht: `stoppen` findet das Kind
                    ende = strom.lauf(eingabe, start + frist_s, abbrechen)
                except OSError:
                    ende = _Ende("fehler", "datei", True)
                dauer_ms = int((time.monotonic() - start) * 1000)
                sofort = ende.sofort
            finally:
                beendet = _beenden(proc, sofort)
                if beendet:
                    _entfernen(self.kind_pid)
            if not beendet:
                ende = _Ende("fehler", "gruppe")
            return Versuchsergebnis(ende.status, _aufrufe_lesen(aufrufe_pfad), "\n".join(strom.text), strom.tokens, dauer_ms, ende.verletzung)
