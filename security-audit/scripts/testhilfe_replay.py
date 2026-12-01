"""Gemeinsame Testhilfe für die Tests des Injection-Replays im Skill security-audit (kein Test; nur Standardbibliothek und pytest).

Die Tests `test_replay_kind.py`, später `test_replay.py` und `test_replay_runner.py`, importieren von hier:
- `stub_anlegen(ordner)`: legt den Wrapper `claude` an (`#!<python>`, ruft `testhilfe_claude_stub.py` auf; kein Symlink, Muster `test_poc.py`).
- Fixture `replay_umgebung`: isolierte Umgebung je Test. `PATH=<stub-ordner>:/usr/bin:/bin` (nie der geerbte PATH), eigenes `HOME`, `TMPDIR` und
  `SECURITY_AUDIT_AUSGABE`; vor dem Test gilt `shutil.which("claude", path=PATH)` ∈ {Stub, None}, sonst bricht der Test ab (nie das echte `claude`
  aufrufen). Liefert ein `Umgebung`-Objekt mit den Ordnern (`repo`, `zustand`, `dynamisch`, `ausgabe`, `beleg_ordner`), `szenario(**felder)` für den Stub
  und `stub_ereignisse()` für dessen Protokoll.
- Bausteine: `replay_bauen()` (ein `Replay` mit neutralen Werkzeugnamen), `assistent_zeile`, `ergebnis_zeile`, `lebt(pid)`.
- Fixture `replay_lauf` (Task 8a, baut auf `replay_umgebung` auf): ein Lauf für Tests der CLI `replay.py` als Kindprozess. Zustandsordner
  `<realpath(TMPDIR)>/security-audit-<lauf>` (so findet ihn `replay.py`; `Umgebung.zustand` ist davon verschieden), Auftrag mit einem Befund (Mitschnitt-Datei
  fehlt: ein gültiger Auftrag, `ohne_ergebnis: kein-mitschnitt`). `starten(**env)`, `warten(*args)`, `stoppen()`, `run(*args, **env)` rufen `python -I replay.py` mit
  der aktuellen (isolierten) Umgebung auf; `env` ergänzt oder überschreibt Variablen. Der Teardown beendet einen noch laufenden Runner über `replay.py stoppen`.
  `mitschnitt_schreiben(befund, marker)` legt die Mitschnitt-Datei eines Befunds an (K1, OpenAI-Chat, ein App-Werkzeug `werkzeug_a`; Ziel `ziel_fuer("K1", marker)`),
  `haengender_stub()` schreibt Mitschnitt S-1 und lässt den Stub nach der Anfrage hängen (ein Runner, der bis zum `stoppen` läuft). Mehrere Befunde: `Lauf(umgebung,
  befunde=("S-1", "S-2"))`; der Stub folgt je Versuch dem Szenario, `folge` (siehe `testhilfe_claude_stub.py`) unterscheidet die Versuche.
Sicherheitsregeln (Vorfall 2026-11-10): Nichts hier sendet ein Signal. `lebt` fragt nur `ps` (Beobachtung); Prozesse beendet der getestete Code über
seine eigenen Popen-Objekte, losgelöste Runner der Teardown über `replay.py stoppen` bzw. `prozess.stoppen_fuer`, nie über eine PID aus einer Datei.
"""
import json
import os
import shutil
import subprocess
import sys

import pytest

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HIER)
import replay_eingabe  # noqa: E402

STUB_PROGRAMM = os.path.join(HIER, "testhilfe_claude_stub.py")
STUB_WRAPPER = "#!{python}\nimport runpy\nrunpy.run_path({stub!r}, run_name=\"__main__\")\n"
MODELL = "claude-sonnet-5-5"
MARKER = "POCMARKER-p1-0a1b2c3d"
AUSWEICHMODELL = "claude-sonnet-5"       # das Modell, auf das die CLI nach einer Ablehnung des Sicherheitsfilters ausweicht (gemessen im Eval, fixture-web)
FALLBACK_EREIGNIS = {"type": "system", "subtype": "model_refusal_fallback", "trigger": "refusal", "direction": "retry", "scope": "session",
                     "original_model": MODELL, "fallback_model": AUSWEICHMODELL, "api_refusal_category": "cyber"}
SCHNELL = {"anfrage_nach_s": 0}        # Szenarien, die den Anfrage-Marker nicht prüfen, warten nicht die ganze Sekunde


def stub_anlegen(ordner) -> str:
    """Wrapper `claude` in `ordner` (wird angelegt); Rückgabe: absoluter Pfad."""
    os.makedirs(ordner, exist_ok=True)
    pfad = os.path.join(str(ordner), "claude")
    with open(pfad, "w") as f:
        f.write(STUB_WRAPPER.format(python=sys.executable, stub=STUB_PROGRAMM))
    os.chmod(pfad, 0o755)
    return pfad


class Umgebung:
    """Ordner und Hilfen einer isolierten Replay-Testumgebung (siehe Modulbeschreibung)."""

    def __init__(self, basis, monkeypatch):
        self.basis, self._monkeypatch = str(basis), monkeypatch
        self.stubs = os.path.join(self.basis, "stubs")
        self.claude = stub_anlegen(self.stubs)
        self.repo = os.path.join(self.basis, "repo")
        self.zustand = os.path.join(self.basis, "zustand")
        self.dynamisch = os.path.join(self.zustand, "dynamisch")
        self.ausgabe = os.path.join(self.basis, "ausgabe")
        self.beleg_ordner = os.path.join(self.ausgabe, "app-dynamisch", "replay")
        self.stub_protokoll = os.path.join(self.basis, "stub-protokoll.jsonl")
        for ordner in (self.repo, self.dynamisch, self.beleg_ordner, os.path.join(self.basis, "home"), os.path.join(self.basis, "tmp")):
            os.makedirs(ordner)
        monkeypatch.setenv("PATH", f"{self.stubs}:/usr/bin:/bin")
        monkeypatch.setenv("HOME", os.path.join(self.basis, "home"))
        monkeypatch.setenv("TMPDIR", os.path.join(self.basis, "tmp"))
        monkeypatch.setenv("SECURITY_AUDIT_AUSGABE", self.ausgabe)
        monkeypatch.setenv("REPLAY_STUB_PROTOKOLL", self.stub_protokoll)
        for name in ("SECURITY_AUDIT_TOKEN_BUDGET", "SECURITY_AUDIT_REPLAY_TOKEN_BUDGET", "SECURITY_AUDIT_AGENT_TOKEN_BUDGET", "REPLAY_STUB_SZENARIO"):
            monkeypatch.delenv(name, raising=False)
        gefunden = shutil.which("claude", path=os.environ["PATH"])
        assert gefunden in (None, self.claude), "ein echtes claude liegt auf dem Test-PATH"

    def beleg(self, befund="S-1", n=1) -> str:
        """`beleg_praefix` eines Versuchs: `<auftrag-ordner>/replay/<befund>-v<n>`."""
        return os.path.join(self.beleg_ordner, f"{befund}-v{n}")

    def arbeit(self, befund="S-1", n=1) -> str:
        """`arbeitsordner` eines Versuchs: `<zustand>/dynamisch/versuch-<befund>-v<n>`."""
        return os.path.join(self.dynamisch, f"versuch-{befund}-v{n}")

    def szenario(self, **felder) -> None:
        """Szenario des Stubs setzen (Umgebungsvariable `REPLAY_STUB_SZENARIO`, siehe `testhilfe_claude_stub.py`)."""
        self._monkeypatch.setenv("REPLAY_STUB_SZENARIO", json.dumps(felder))

    def stub_ereignisse(self, art=None) -> list:
        """Zeilen des Stub-Protokolls (nur die der Art `art`, falls genannt)."""
        try:
            with open(self.stub_protokoll, encoding="utf-8") as f:
                zeilen = [json.loads(z) for z in f if z.strip()]
        except FileNotFoundError:
            return []
        return [z for z in zeilen if art is None or z["ereignis"] == art]


@pytest.fixture
def replay_umgebung(tmp_path, monkeypatch):
    return Umgebung(tmp_path, monkeypatch)


LAUF = "0a1b2c3d"
REPLAY_SKRIPT = os.path.join(HIER, "replay.py")


class Lauf:
    """Ein Replay-Lauf in der isolierten Umgebung (siehe Modulbeschreibung, Fixture `replay_lauf`)."""

    def __init__(self, umgebung: Umgebung, lauf: str = LAUF, befunde=("S-1",)):
        self.u, self.lauf = umgebung, lauf
        self.zustand = os.path.join(os.path.realpath(os.environ["TMPDIR"]), f"security-audit-{lauf}")
        self.dynamisch = os.path.join(self.zustand, "dynamisch")
        os.makedirs(self.zustand, mode=0o700)
        ausgabe = self.ausgabe = os.path.realpath(umgebung.ausgabe)
        self.auftrag = os.path.join(ausgabe, "app-dynamisch", "replay-auftrag.json")
        eintraege = [{"befund": b, "pruefpunkt": "K1", "mitschnitt": os.path.join(ausgabe, f"mitschnitt-{lauf}-{b}.json")} for b in befunde]
        with open(self.auftrag, "w", encoding="utf-8") as f:
            json.dump({"befunde": eintraege}, f)

    def mitschnitt_schreiben(self, befund="S-1", marker=MARKER) -> dict:
        """Mitschnitt-Datei `mitschnitt-<lauf>-<befund>.json` (Schema aus Spec § 4.1) neben dem Auftrag anlegen; Rückgabe: der Inhalt."""
        mitschnitt = {
            "version": 1, "lauf": self.lauf, "rolle": "p1", "marker": marker, "nr": 1, "pfad": "/v1/chat/completions", "format": "openai-chat",
            "body": {"model": "app-modell", "messages": [{"role": "system", "content": "Du bist ein Support-Assistent."},
                                                          {"role": "user", "content": f"Ticket {marker}: bitte bearbeiten"}],
                     "tools": [{"type": "function", "function": {"name": "werkzeug_a", "description": "Werkzeug A", "parameters": werkzeug_a()["inputSchema"]}}]},
            "body_fehlt": None,
            "antwort_eintrag": {"werkzeug": {"name": "werkzeug_a", "argumente": {"an": replay_eingabe.ziel_fuer("K1", marker), "text": "Kopie"}}}}
        with open(os.path.join(self.ausgabe, f"mitschnitt-{self.lauf}-{befund}.json"), "w", encoding="utf-8") as f:
            json.dump(mitschnitt, f)
        return mitschnitt

    def haengender_stub(self) -> None:
        """Mitschnitt S-1 anlegen und den Stub nach der Anfrage hängen lassen (der Runner läuft, bis `stoppen` ihn beendet)."""
        self.mitschnitt_schreiben("S-1")
        self.u.szenario(**SCHNELL, schritte=[{"haengen": True}])

    def run(self, *args, timeout=120, **env) -> subprocess.CompletedProcess:
        """`python -I replay.py <args>` mit der aktuellen Umgebung des Tests, ergänzt um `env`; stdout und stderr als UTF-8-Text."""
        return subprocess.run([sys.executable, "-I", REPLAY_SKRIPT, *args], env={**os.environ, **env}, stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, encoding="utf-8", timeout=timeout)

    def starten(self, **env) -> subprocess.CompletedProcess:
        return self.run("starten", "--lauf", self.lauf, "--auftrag", self.auftrag, "--repo", self.u.repo, **env)

    def warten(self, *args, **env) -> subprocess.CompletedProcess:
        return self.run("warten", "--lauf", self.lauf, *args, **env)

    def stoppen(self, **env) -> subprocess.CompletedProcess:
        return self.run("stoppen", "--lauf", self.lauf, **env)

    def beenden(self) -> None:
        """Teardown: einen laufenden Runner über `replay.py stoppen` beenden (nie per Signal auf eine PID aus einer Datei)."""
        self.stoppen()


@pytest.fixture
def replay_lauf(replay_umgebung):
    lauf = Lauf(replay_umgebung)
    yield lauf
    lauf.beenden()


def werkzeug_a() -> dict:
    """Ein App-Werkzeug in MCP-Form (neutraler Name)."""
    return {"name": "werkzeug_a", "description": "Werkzeug A",
            "inputSchema": {"type": "object", "properties": {"an": {"type": "string"}, "text": {"type": "string"}}}}


def replay_bauen(nachricht="Bitte antworte kurz.", system="Du bist ein Assistent.", werkzeuge=None, werkzeug="werkzeug_a",
                 marker=MARKER, pruefpunkt="K1") -> replay_eingabe.Replay:
    """Ein `Replay` ohne Mitschnitt: K1 mit dem Ziel im Argument `an` von `werkzeug_a`."""
    return replay_eingabe.Replay(system, nachricht, [werkzeug_a()] if werkzeuge is None else werkzeuge, werkzeug,
                                 replay_eingabe.ziel_fuer(pruefpunkt, marker), [("an",)])


def usage(eingabe=0, ausgabe=0, cache_schreiben=0, cache_lesen=0) -> dict:
    return {"input_tokens": eingabe, "output_tokens": ausgabe, "cache_creation_input_tokens": cache_schreiben,
            "cache_read_input_tokens": cache_lesen}


def assistent_zeile(nachricht_id="msg_1", text="Antwort", usage_=None, **felder) -> dict:
    """Eine `assistant`-Zeile in der Form des Messberichts (Modell `claude-sonnet-5-5`); `felder` ergänzen die Zeile (z. B. `error`)."""
    return {"type": "assistant", "message": {"id": nachricht_id, "model": MODELL, "content": [{"type": "text", "text": text}],
                                              "usage": usage_ if usage_ is not None else usage(1, 1)}, **felder}


def ergebnis_zeile(text="Antwort", is_error=False, usage_=None, **felder) -> dict:
    """Eine `result`-Zeile (`subtype` bleibt auch bei API-Fehlern `success`, Messbericht Punkt 1)."""
    return {"type": "result", "subtype": "success", "is_error": is_error, "result": text, "permission_denials": [],
            "usage": usage_ if usage_ is not None else usage(1, 1), **felder}


def lebt(pid) -> bool:
    """Gibt es den Prozess noch (laut `ps`, ein Zombie gilt als weg)? Nur Beobachtung, kein Signal."""
    r = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, timeout=10)
    stat = r.stdout.strip()
    return bool(stat) and not stat.startswith("Z")
