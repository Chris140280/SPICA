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

import logging
import re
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
