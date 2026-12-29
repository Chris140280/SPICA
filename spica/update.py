"""Online-Update-Pruefung fuer SPICA.

Fragt die GitHub-API nach dem neuesten Release des Repositories ab
und vergleicht mit der installierten Version. Bei neuerer Version
wird ein Download-Link angeboten.

Repo: https://github.com/Chris140280/SPICA
"""

#
# SPICA - Survey Pipeline for Identifying Celestial Anomalies
# Copyright (C) 2026 CHFDev - Christian Franke
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#

import hashlib
import logging
import re
from pathlib import Path

import requests

from . import __version__

log = logging.getLogger("spica")

GITHUB_REPO = "Chris140280/SPICA"
GITHUB_API_URL = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASES_URL = f"https://github.com/{GITHUB_REPO}/releases"


def _version_zu_tuple(version_str: str) -> tuple:
    """Konvertiert '0.2.0' oder 'v0.2.0' zu (0, 2, 0) fuer Vergleich."""
    bereinigt = re.sub(r"^[vV]", "", version_str.strip())
    teile = re.findall(r"\d+", bereinigt)
    return tuple(int(t) for t in teile[:3]) + (0,) * (3 - len(teile))


def geprueft_aktuellste_version(timeout: float = 10.0) -> dict:
    """Prueft GitHub nach dem neuesten Release.

    Liefert ein Dict mit:
      erfolg       - True wenn die API erreicht wurde
      neueste      - Neueste Version als String (z.B. '0.3.0')
      aktuell      - Installierte Version
      update_verfuegbar - True wenn neueste > aktuell
      download_url - URL zur Release-Seite
      release_name - Name des Releases
      release_body - Release-Beschreibung (gekürzt)
      asset_name   - Dateiname des Setup-Assets (z.B. 'SPICA-Setup-0.5.0.exe')
      asset_url    - Direkter Download-Link des Setup-Assets
      asset_size   - Groesse des Assets in Bytes (0 wenn unbekannt)
      asset_sha256 - SHA256-Pruefsumme des Assets ("" wenn nicht vorhanden)
      fehler       - Fehlermeldung falls erfolg=False
    """
    ergebnis = {
        "erfolg": False,
        "neueste": None,
        "aktuell": __version__,
        "update_verfuegbar": False,
        "download_url": GITHUB_RELEASES_URL,
        "release_name": "",
        "release_body": "",
        "asset_name": "",
        "asset_url": "",
        "asset_size": 0,
        "asset_sha256": "",
        "fehler": "",
    }

    try:
        r = requests.get(
            GITHUB_API_URL,
            timeout=timeout,
            headers={
                "Accept": "application/vnd.github.v3+json",
                "User-Agent": f"SPICA/{__version__}",
            },
        )
        if r.status_code != 200:
            ergebnis["fehler"] = f"GitHub API: HTTP {r.status_code}"
            log.warning("Update-Check fehlgeschlagen: %s", ergebnis["fehler"])
            return ergebnis

        data = r.json()
        tag = data.get("tag_name", "")
        neueste = re.sub(r"^[vV]", "", tag)

        ergebnis["erfolg"] = True
        ergebnis["neueste"] = neueste
        ergebnis["release_name"] = data.get("name", tag)
        ergebnis["download_url"] = data.get("html_url", GITHUB_RELEASES_URL)

        body = data.get("body", "")
        ergebnis["release_body"] = body[:500] if body else ""

        # Setup-Asset fuer das Auto-Update suchen (inkl. SHA256-Digest)
        for asset in data.get("assets") or []:
            name = asset.get("name", "")
            if name.startswith("SPICA-Setup-") and name.endswith(".exe"):
                ergebnis["asset_name"] = name
                ergebnis["asset_url"] = asset.get("browser_download_url", "")
                ergebnis["asset_size"] = asset.get("size") or 0
                digest = asset.get("digest") or ""  # Format: "sha256:<hex>"
                if digest.startswith("sha256:"):
                    ergebnis["asset_sha256"] = digest.split(":", 1)[1]
                break

        aktuell_t = _version_zu_tuple(__version__)
        neueste_t = _version_zu_tuple(neueste)
        ergebnis["update_verfuegbar"] = neueste_t > aktuell_t

        log.info("Update-Check: aktuell=%s, neueste=%s, Update=%s",
                 __version__, neueste, ergebnis["update_verfuegbar"])

    except requests.RequestException as e:
        ergebnis["fehler"] = f"Netzwerkfehler: {e}"
        log.warning("Update-Check Netzwerkfehler: %s", e)
    except (ValueError, KeyError) as e:
        ergebnis["fehler"] = f"API-Antwort ungueltig: {e}"
        log.warning("Update-Check Parse-Fehler: %s", e)

    return ergebnis


def update_hinweis_text(ergebnis: dict) -> str:
    """Formatiert das Update-Ergebnis als Anzeigetext."""
    if not ergebnis["erfolg"]:
        return f"Update-Check fehlgeschlagen: {ergebnis['fehler']}"

    if ergebnis["update_verfuegbar"]:
        return (
            f"Neue Version verfuegbar: {ergebnis['neueste']}\n"
            f"Installiert: {ergebnis['aktuell']}\n"
            f"Release: {ergebnis['release_name']}\n"
            f"Download: {ergebnis['download_url']}"
        )
    return f"SPICA {ergebnis['aktuell']} ist aktuell."


def update_herunterladen(ergebnis: dict, ziel_ordner, fortschritt=None,
                         timeout: float = 300.0) -> dict:
    """Laedt das Setup-Asset aus `ergebnis` herunter und prueft die SHA256.

    sicherheitsrelevant: Ohne gueltige Pruefsumme aus dem Release wird
    nichts ausgefuehrt; bei Mismatch wird die Datei geloescht.

    fortschritt: optionaler Callback(Bytes_geladen, Bytes_gesamt).
    Liefert {"erfolg": bool, "pfad": Path|None, "fehler": str}.
    """
    res = {"erfolg": False, "pfad": None, "fehler": ""}
    url = ergebnis.get("asset_url", "")
    name = ergebnis.get("asset_name", "")
    erwartet = (ergebnis.get("asset_sha256") or "").lower()

    if not url or not name:
        res["fehler"] = "Kein Setup-Asset im Release gefunden."
        return res
    if not erwartet:
        res["fehler"] = ("Release enthaelt keine SHA256-Pruefsumme - "
                         "Download aus Sicherheitsgruenden abgelehnt.")
        log.warning("Update-Download ohne Pruefsumme abgelehnt: %s", name)
        return res

    ziel_ordner = Path(ziel_ordner)
    ziel_ordner.mkdir(parents=True, exist_ok=True)
    ziel = ziel_ordner / name

    try:
        with requests.get(url, stream=True, timeout=timeout,
                          headers={"User-Agent": f"SPICA/{__version__}"}) as r:
            if r.status_code != 200:
                res["fehler"] = f"Download: HTTP {r.status_code}"
                return res
            gesamt = int(r.headers.get("Content-Length")
                         or ergebnis.get("asset_size") or 0)
            hashwert = hashlib.sha256()
            geladen = 0
            with open(ziel, "wb") as f:
                for chunk in r.iter_content(chunk_size=256 * 1024):
                    if not chunk:
                        continue
                    f.write(chunk)
                    hashwert.update(chunk)
                    geladen += len(chunk)
                    if fortschritt is not None:
                        fortschritt(geladen, gesamt)

        tatsaechlich = hashwert.hexdigest()
        if tatsaechlich != erwartet:
            ziel.unlink(missing_ok=True)
            res["fehler"] = ("Pruefsumme stimmt nicht ueberein - "
                             "Download wurde verworfen.")
            log.warning("Update-Download SHA256-Mismatch: %s != %s",
                        tatsaechlich[:12], erwartet[:12])
            return res

        res["erfolg"] = True
        res["pfad"] = ziel
        log.info("Update heruntergeladen und verifiziert: %s", ziel)
    except (requests.RequestException, OSError) as e:
        ziel.unlink(missing_ok=True)
        res["fehler"] = f"Download fehlgeschlagen: {e}"
        log.warning("Update-Download fehlgeschlagen: %s", e)
    return res


def update_helper_skript_erstellen(setup_pfad, install_ordner, ziel_pfad) -> Path:
    """Schreibt das PowerShell-Helper-Skript fuer das Auto-Update.

    Ablauf des Helpers (läuft nach dem Beenden von SPICA weiter):
      1. Warten, bis SPICA.exe beendet ist (sonst ist die EXE gesperrt).
      2. Setup silent mit UAC-Bestaetigung starten und auf Ende warten.
      3. SPICA aus dem Installationsverzeichnis neu starten - bewusst
         OHNE Admin-Rechte (der Helper selbst ist nicht elevated).

    Bricht der Benutzer die UAC-Abfrage ab, bleibt die alte Installation
    bestehen und SPICA wird trotzdem neu gestartet.
    """
    setup_pfad = Path(setup_pfad)
    exen_pfad = Path(install_ordner) / "SPICA.exe"
    inhalt = f"""$ErrorActionPreference = 'SilentlyContinue'
# 1. Warten, bis SPICA beendet ist (EXE-Sperre), max. 120 s
for ($i = 0; $i -lt 120; $i++) {{
    if (-not (Get-Process -Name 'SPICA' -ErrorAction SilentlyContinue)) {{ break }}
    Start-Sleep -Seconds 1
}}
# 2. Setup silent installieren (UAC-Bestaetigung erscheint)
try {{
    Start-Process -FilePath '{setup_pfad}' `
        -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-' `
        -Verb RunAs -Wait -ErrorAction Stop
}} catch {{
    # Abgebrochen/fehlgeschlagen: alte Installation bleibt bestehen
}}
# 3. SPICA neu starten (ohne Admin-Rechte)
Start-Process -FilePath '{exen_pfad}'
"""
    ziel_pfad = Path(ziel_pfad)
    ziel_pfad.parent.mkdir(parents=True, exist_ok=True)
    ziel_pfad.write_text(inhalt, encoding="utf-8")
    log.info("Update-Helper geschrieben: %s", ziel_pfad)
    return ziel_pfad
