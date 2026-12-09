"""PR-Prüfung für `auto-feature` (TF3, Spec § 4): Zählung „Tests im Diff“ und Binär-Check.

Gemeinsame Logik des Hook-Modus `pr` und der CLI `scripts/pr-check.py`. Nur Standardbibliothek, läuft unter
`/usr/bin/python3` 3.9.

`pruefe` prüft einen PR-Body gegen Spec § 4.4 (Draft, Basis und Kopf, Branch-Name, Binär-Check, Herkunft, Tests im Diff, DoD).

Die Zählung und der Binär-Check rechnen gegen `origin/<basis>...HEAD` und lesen `git diff --numstat -z`: `-z` liefert die Pfade
ungequotet (wie `core.quotePath=false` im awk-Rezept; `GitLaeufer._vorspann` reicht `-c <wert>` nicht durch). Scheitert git,
gibt es nie eine leere Zählung, sondern `GitFehler`.
"""
from __future__ import annotations

import collections
import re
from typing import Optional

from hookbasis import GitLaeufer


class GitFehler(Exception):
    """git konnte den Diff gegen `origin/<basis>` nicht liefern (z. B. Ref fehlt lokal); der Text nennt den Grund."""


def neuer_laeufer() -> GitLaeufer:
    """Läufer des Modus `pr`: Budget 25 s, Grenze je git-Aufruf = Restbudget (ein großer Diff braucht länger als 5 s)."""
    return GitLaeufer(budget_s=25.0, je_aufruf_s=25.0)


# Wörtliche Portierung der awk-Regexe aus `SKILL.md` („Befehl für Tests im Diff“), Groß-/Kleinschreibung unterschieden.
# `\Z` statt `$`: Python-`$` passt auch vor einem abschließenden Zeilenumbruch, awk-`$` nur am Ende.
_CONFIG = re.compile(r"\.config\.[^/]+\Z")
_CODE = re.compile(r"\.(ts|tsx|mts|cts|js|jsx|mjs|cjs|py|go|rb|java|kt|rs|cs|php|swift)\Z")
_TEST = re.compile(r"(^|/)(tests?|__tests__|testing|__mocks__|__fixtures__|fixtures)/"
                   r"|test-(helpers|fixtures|utils)"
                   r"|(^|/)conftest\.py\Z"
                   r"|[._-](test|spec|testdaten|setup)\.[^/]+\Z"
                   r"|_test\.(go|py)\Z"
                   r"|(^|/)test_[^/]*\.py\Z")


def _grund(stderr: str) -> str:
    """Der Grund eines git-Fehlers: die erste Zeile `fatal:`/`error:`, sonst die letzte nichtleere (eine `warning:`-Zeile davor
    verdeckte ihn; die Hilfezeilen dahinter, z. B. `Use '--' to separate paths`, sind nicht der Grund)."""
    zeilen = [z.strip() for z in stderr.splitlines() if z.strip()]
    grund = next((z for z in zeilen if z.startswith(("fatal:", "error:"))), zeilen[-1] if zeilen else "kein Text")
    return grund[:200]


def _numstat(laeufer: GitLaeufer, repo: str, basis: str, optionen: list) -> list:
    """Einträge `(hinzugefügt, pfad)` von `git diff --numstat -z <optionen> origin/<basis>...HEAD`.

    `hinzugefügt` ist `-` bei Binärdateien. Bei Umbenennung und Kopie steht der neue Pfad im Eintrag (`-z`: ein Kopf
    `<+>\\t<->\\t` mit leerem Pfad, danach alter und neuer Pfad als eigene Felder)."""
    bereich = f"origin/{basis}...HEAD"
    lauf = laeufer.git(["diff", "--numstat", "-z", *optionen, bereich], repo)
    if lauf.returncode != 0:
        raise GitFehler(f"git diff {bereich} fehlgeschlagen: {_grund(lauf.stderr)}")
    felder = lauf.stdout.split("\0")
    eintraege = []
    i = 0
    while i < len(felder):
        if not felder[i]:                       # Rest hinter dem letzten NUL
            i += 1
            continue
        hinzu, _, pfad = felder[i].split("\t", 2)
        if pfad:
            i += 1
        else:
            pfad = felder[i + 2]
            i += 3
        eintraege.append((hinzu, pfad))
    return eintraege


def diff_zaehlung(laeufer: GitLaeufer, repo: str, basis: str) -> str:
    """Die Zeile `Test +<t> · Code +<c> · Verhältnis <v>` (Spec § 4.5), Portierung des awk-Rezepts aus `SKILL.md`.

    Zeile für Zeile in dieser Reihenfolge: Binärdatei, Config, keine Code-Endung zählen nicht; Testmuster → Test, sonst Code.
    Umbenennungen zählen als neue Datei (`--no-renames`). Verhältnis `%.1f`, bei Code +0 `–`."""
    test = code = 0
    for hinzu, pfad in _numstat(laeufer, repo, basis, ["--no-renames"]):
        if hinzu == "-" or _CONFIG.search(pfad) or not _CODE.search(pfad):
            continue
        if _TEST.search(pfad):
            test += int(hinzu)
        else:
            code += int(hinzu)
    verhaeltnis = "%.1f" % (test / code) if code else "–"
    return f"Test +{test} · Code +{code} · Verhältnis {verhaeltnis}"


def binaer_dateien(laeufer: GitLaeufer, repo: str, basis: str) -> list:
    """Pfade der Binärdateien im Diff (bei Umbenennung der neue). Ein Steuerzeichen macht eine Datei für git binär,
    ihr Diff wäre im Review unsichtbar (Spec § 4.4 Nr. 4). Mit Umbenennungserkennung wie das bisherige Rezept."""
    return [pfad for hinzu, pfad in _numstat(laeufer, repo, basis, []) if hinzu == "-"]


# ---- Prüfung des PR-Bodys (Spec § 4.4) ----------------------------------------------------------------------------

# `abweichungen` blockt (Regel `NS-PR`), `hinweise` nicht (Hook: `systemMessage`, CLI: Ausgabe). Beides Listen von Strings
# der Form `<was> (<Ort>). Stattdessen: <Ersatz>.` bzw. ein Hinweissatz.
Pruefung = collections.namedtuple("Pruefung", "abweichungen hinweise")

_ZAEHLZEILE = re.compile(r"Test \+\d+ · Code \+\d+ · Verhältnis (?:[0-9]+(?:\.[0-9])?|–)(?![0-9])")
# Der Anfang, den `agent-stats.py tests-im-diff` im Body sucht (`WERT`): sein erster Treffer zählt, gleich was dahinter steht.
_ZAEHL_ANFANG = re.compile(r"Test \+([0-9]+)\s*·\s*Code \+([0-9]+)\s*·\s*Verhältnis")
_DOD_KOPF = re.compile(r"^##[ \t]+DoD[ \t]*$", re.M)
_UEBERSCHRIFT = re.compile(r"^## ", re.M)
_TF_ID = re.compile(r"\b(TF\d+[a-z]?)-D\d+\b")
_ZEILE_ID = re.compile(r"^[ \t]*[-*] (?:\[[ xX]\] )?(TF\d+[a-z]?)-D\d+\b", re.M)
_ART = re.compile(r"\[(Test|Code|Durchklick|Ops|Abnahme)\]")
_BACKTICKS = re.compile(r"`[^`]*`")
# Direkt hinter der Marke, vor dem Text des Punkts: optional das Typ-Tag der Vorlage (`[Test]`), dann „gestrichen“ oder `~~`.
_GESTRICHEN = re.compile(r"\s*(?:\[[^\]]*\])?(?:[\s:.,;–—(\[*_~-]*gestrichen\b|\s*~~)", re.I)


def _abw(was: str, ort: str, ersatz: str) -> str:
    return f"{was} ({ort}). Stattdessen: {ersatz}."


def default_basis(laeufer: GitLaeufer, repo: str) -> Optional[str]:
    """Die Basis aus `origin/HEAD` (z. B. `main`), ohne Rückfall auf `main`/`master`; None, wenn `origin/HEAD` fehlt."""
    lauf = laeufer.git(["symbolic-ref", "--short", "-q", "refs/remotes/origin/HEAD"], repo)
    name = lauf.stdout.strip()
    if lauf.returncode != 0 or not name.startswith("origin/"):
        return None
    return name[len("origin/"):] or None


def _kopf_branch(laeufer: GitLaeufer, repo: str) -> Optional[str]:
    """Aktueller Branch im Verzeichnis; None bei losgelöstem HEAD; `GitFehler`, wenn git scheitert (z. B. kein Repo)."""
    lauf = laeufer.git(["symbolic-ref", "--short", "-q", "HEAD"], repo)
    if lauf.returncode == 0:
        return lauf.stdout.strip() or None
    if lauf.returncode == 1:
        return None
    raise GitFehler(f"git symbolic-ref HEAD in {repo} fehlgeschlagen: {_grund(lauf.stderr)}")


def _basis_vorhanden(laeufer: GitLaeufer, repo: str, basis: str) -> bool:
    lauf = laeufer.git(["rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{basis}^{{commit}}"], repo)
    return lauf.returncode == 0


def _abschnitt(body: str, name: str) -> Optional[str]:
    """Der Text unter `## <name>` bis zur nächsten `## `-Überschrift (ohne Nächste: bis zum Body-Ende); None ohne den Abschnitt."""
    kopf = re.search(r"^##[ \t]+" + re.escape(name) + r"[ \t]*$", body, re.M)
    if kopf is None:
        return None
    rest = body[kopf.end():]
    naechste = _UEBERSCHRIFT.search(rest)
    return rest[:naechste.start()] if naechste else rest


def _feature_ids(text: str, tf: str) -> list:
    """Die DoD-IDs `<tf>-D<m>` (genau dieses Kürzel) des Feature-Files in Reihenfolge als `(id, art)`, ohne gestrichene. Gestrichen
    ist die Markierung des Punkts (`references/feature-file.md`, Regel 4): `~~` unmittelbar vor der Marke oder das Wort „gestrichen“
    bzw. `~~` unmittelbar dahinter (auch hinter dem Typ-Tag `[Test]`), nicht jedes Vorkommen in der Zeile („Wand gestrichen“ im Text
    des Punkts streicht nichts). `art` ist die erste Marke aus `[Test]`, `[Code]`, `[Durchklick]`, `[Ops]`, `[Abnahme]` hinter
    `**<ID>**` in derselben Zeile außerhalb von Backticks (bis zur nächsten ID-Marke der Zeile), aus der ersten Zeile der ID;
    ohne Marke `None`."""
    marke = re.compile(r"\*\*(" + re.escape(tf) + r"-D\d+)\*\*")
    alle_marken = re.compile(r"\*\*TF\d+[a-z]?-D\d+\*\*")
    ids: list = []
    for zeile in text.splitlines():
        for treffer in marke.finditer(zeile):
            if zeile[:treffer.start()].rstrip().endswith("~~") or _GESTRICHEN.match(zeile, treffer.end()):
                continue
            if any(id_ == treffer.group(1) for id_, _ in ids):
                continue
            naechste = alle_marken.search(zeile, treffer.end())
            rest = zeile[treffer.end():naechste.start() if naechste else len(zeile)]
            art = _ART.search(_BACKTICKS.sub("", rest))
            ids.append((treffer.group(1), art.group(1) if art else None))
    return ids


def _hat_marken(text: str, tf: Optional[str] = None) -> bool:
    """Trägt das Feature-File Marken `**TF<n>-D<m>**` für `tf` (ohne Angabe für irgendein TF), auch gestrichene?"""
    kuerzel = re.escape(tf) if tf else r"TF\d+[a-z]?"
    return re.search(r"\*\*" + kuerzel + r"-D\d+\*\*", text) is not None


def _dod_pruefung(body: str, feature_pfad: Optional[str], abweichungen: list, hinweise: list) -> None:
    abschnitt = _abschnitt(body, "DoD")
    if abschnitt is None:
        abweichungen.append(_abw("Abschnitt `## DoD` fehlt im PR-Body", "Body",
                                 "den Abschnitt `## DoD` mit den Checkboxen aller DoD-Punkte anlegen"))
        return
    abnahme = _abschnitt(body, "Abnahme") or ""
    treffer = _TF_ID.search(abschnitt) or _ZEILE_ID.search(abnahme)    # ein TF nur mit `[Abnahme]`-Punkten hat unter DoD keine ID
    if treffer is None:
        abweichungen.append(_abw("DoD-Abschnitt ohne TF-ID", "Body, Abschnitt `## DoD`",
                                 "die DoD-Punkte als `- [ ] TF<n>-D<m> …` auflisten"))
        return
    tf = treffer.group(1)
    if feature_pfad is None:
        hinweise.append(f"DoD nicht geprüft: kein Feature-File angegeben (erkanntes TF: {tf}).")
        return
    try:
        with open(feature_pfad, encoding="utf-8") as datei:
            text = datei.read()
    except (OSError, UnicodeDecodeError):
        abweichungen.append(_abw(f"Feature-File {feature_pfad} nicht lesbar", "feature_file der Lauf-Marke",
                                 "Startbefehl mit dem richtigen Pfad wiederholen"))
        return
    ids = _feature_ids(text, tf)
    if not ids:
        if _hat_marken(text, tf):                   # das TF steht im File, nur alle Punkte sind gestrichen
            hinweise.append(f"Alle DoD-IDs für {tf} im Feature-File sind gestrichen, nicht geprüft.")
        elif _hat_marken(text):                     # IDs für andere TFs: ein Tippfehler im TF des Bodys, kein altes File
            abweichungen.append(_abw(f"{tf} hat im Feature-File keine DoD-IDs", "Body, Abschnitt `## DoD`",
                                     "die TF-ID prüfen: die erste ID des Abschnitts legt das TF fest"))
        else:                                       # ein File ganz ohne Marken (die Spec vergibt die IDs erst): E3
            hinweise.append(f"DoD-IDs für {tf} nicht im Feature-File, nicht geprüft.")
        return
    for id_, art in ids:
        if re.search(r"^\s*[-*] \[[ xX]\] .*\b" + re.escape(id_) + r"\b", body, re.M):
            continue
        if art == "Abnahme":
            if not re.search(r"^[ \t]*[-*] (?:\[[ xX]\] )?(?:\*\*)?" + re.escape(id_) + r"\b", abnahme, re.M):
                abweichungen.append(_abw(f"DoD-Punkt {id_} [Abnahme] fehlt im Abschnitt `## Abnahme` und als Checkbox (TF {tf})",
                                         "Body",
                                         f"`- {id_} [Abnahme] …` unter `## Abnahme` eintragen"))
        else:
            abweichungen.append(_abw(f"DoD-Punkt {id_} fehlt als Checkbox im PR-Body (TF {tf})", "Abschnitt `## DoD`",
                                     f"`- [ ] {id_} …` ergänzen (offene Punkte bleiben offen)"))


def pruefe(laeufer: GitLaeufer, repo: str, basis: Optional[str], body: str, feature_pfad: Optional[str],
           draft: bool, head: Optional[str] = None, fremdes_repo: bool = False,
           basis_angegeben: bool = False) -> Pruefung:
    """Prüft einen PR-Body und sein Repo gegen Spec § 4.4 Nr. 1 bis 7 und sammelt alle Abweichungen.

    `head` (Wert von `--head`/`-H`, `None` = nicht gesetzt) und `fremdes_repo` (`-R`/`--repo` gesetzt) kommen aus dem Aufruf
    von `gh pr create`: ein anderer Branch als der aktuelle und jedes `-R` sind eine Abweichung (Nr. 2), der Lauf rechnet
    nur gegen den Worktree des Kopf-Branchs.

    `basis=None` (nicht bestimmbar) ist selbst eine Abweichung, mit `basis_angegeben` (ein `--base` mit unbestimmbarem Wert)
    eine andere als bei fehlendem `origin/HEAD`; die Prüfungen gegen die Basis entfallen dann. Ein git-Fehler
    ist eine Abweichung mit seinem Text, nie eine leere Zählung. Das Feature-File wird erst nach dem TF-Fund im
    `## DoD`-Abschnitt gelesen; `feature_pfad=None` ergibt den Hinweis „DoD nicht geprüft“."""
    abweichungen: list = []
    hinweise: list = []
    if draft:
        abweichungen.append(_abw("PR als Draft angelegt", "Option `--draft`/`-d`", "ohne `--draft` anlegen (nie Draft)"))
    try:
        branch = _kopf_branch(laeufer, repo)
        if branch is None:
            abweichungen.append(_abw("Kopf-Branch nicht bestimmbar: losgelöstes HEAD", f"Verzeichnis {repo}",
                                     "den PR-Branch auschecken und von dort aufrufen"))
        elif "-f" in branch:
            abweichungen.append(_abw(f"Branch-Name {branch!r} enthält „-f“", "aktueller Branch",
                                     "einen Branch ohne „-f“ anlegen und pushen (lokale git-Wrapper halten ihn sonst für Force)"))
        fremd = (["`-R`/`--repo`"] if fremdes_repo else []) + ([f"`--head {head}`"] if head not in (None, branch) else [])
        if fremd:
            abweichungen.append(_abw(f"Kopf und Repo des PRs nicht bestimmbar: {', '.join(fremd)}", "Option von gh pr create",
                                     "ohne `-R`/`--head` aus dem Worktree des Kopf-Branchs aufrufen"))
        if basis is None and basis_angegeben:
            abweichungen.append(_abw("Wert von `--base` nicht bestimmbar", "Option von gh pr create",
                                     "den Branch wörtlich angeben, ohne Variable oder `$(…)`"))
        elif basis is None:
            abweichungen.append(_abw("Basis nicht bestimmbar: `origin/HEAD` fehlt", "git remote",
                                     "`--base <branch>` angeben"))
        elif not _basis_vorhanden(laeufer, repo, basis):
            abweichungen.append(_abw(f"origin/{basis} fehlt lokal", f"Verzeichnis {repo}",
                                     "`git fetch` nachholen oder die Basis erst pushen"))
        else:
            for datei in binaer_dateien(laeufer, repo, basis):
                abweichungen.append(_abw(f"BINÄR: {datei} ist eine Binärdatei im Diff", "git diff --numstat",
                                         "die Datei aus dem Diff nehmen oder als Text speichern (der Review sieht sie sonst nicht)"))
            soll = diff_zaehlung(laeufer, repo, basis)
            anfang = _ZAEHL_ANFANG.search(body)         # der erste Treffer, den auch `tests-im-diff` liest
            if anfang is None:
                abweichungen.append(_abw("Tests im Diff fehlt im PR-Body", "Body",
                                         f"die Zeile `{soll}` eintragen"))
            else:
                gleich = _ZAEHLZEILE.match(body, anfang.start())
                gefunden = gleich.group(0) if gleich else body[anfang.start():].split("\n", 1)[0][:80]
                if gefunden != soll:
                    abweichungen.append(_abw(f"Tests im Diff weicht ab: Body `{gefunden}`, berechnet `{soll}`", "Body",
                                             f"die Zeile `{soll}` eintragen"))
    except GitFehler as fehler:
        abweichungen.append(_abw(f"git-Prüfung nicht möglich: {fehler}", f"Verzeichnis {repo}",
                                 "das Repo und `origin` prüfen, `git fetch` nachholen"))
    erste = next((z for z in body.lstrip("\ufeff").splitlines() if z.strip()), "")
    if erste.strip() != "Herkunft: auto-feature":
        abweichungen.append(_abw(f"Erste Zeile des Bodys ist {erste.strip()!r}, nicht `Herkunft: auto-feature`", "Body",
                                 "`Herkunft: auto-feature` als erste Zeile setzen"))
    _dod_pruefung(body, feature_pfad, abweichungen, hinweise)
    return Pruefung(abweichungen, hinweise)
