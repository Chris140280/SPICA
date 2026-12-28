"""TNS-Check: Prueft, ob ein Objekt im Transient Name Server bekannt ist.

Nutzt die oeffentliche TNS-API (https://www.wis-tns.org/api).
Ohne API-Key ist nur eine eingeschraenkte Suche moeglich; der Client
versucht eine Kegelsuche ueber die Web-Schnittstelle.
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
import requests
import astropy.units as u
from astropy.coordinates import SkyCoord

from .config import SpicaConfig

log = logging.getLogger("spica")

TNS_API_URL = "https://www.wis-tns.org/api/get/object"
TNS_SEARCH_URL = "https://www.wis-tns.org/search"


def tns_pruefen(config: SpicaConfig, ra_deg: float, dec_deg: float,
                suchradius_arcsec: float = 10.0) -> tuple[str, bool]:
    """Prueft TNS nach einem Objekt an der Position.

    Liefert (name, gefunden). name ist leer bei keinem Treffer.
    Da die TNS-API einen API-Key benoetigt, wird die oeffentliche
    Such-HTML-Seite abgefragt und nach Treffern durchsucht.
    """
    coord = SkyCoord(ra=ra_deg * u.deg, dec=dec_deg * u.deg, frame="icrs")
    ra_str = coord.ra.to_string(u.hourangle, sep=":", pad=True)
    dec_str = coord.dec.to_string(u.deg, sep=":", pad=True, alwayssign=True)

    try:
        params = {
            "ra": ra_str,
            "decl": dec_str,
            "radius": suchradius_arcsec / 60.0,  # arcmin
            "coords_unit": "arcmin",
        }
        r = requests.get(TNS_SEARCH_URL, params=params,
                         timeout=config.http_timeout_sekunden,
                         headers={"User-Agent": "SPICA/0.2"})
        if r.status_code != 200:
            log.warning("TNS-Suche fehlgeschlagen: HTTP %d", r.status_code)
            return "", False

        # Einfache Heuristik: Wenn "AT 20" oder "SN 20" im Ergebnis steht
        text = r.text
        import re
        treffer = re.findall(r"(AT|SN)\s*20\d{2}[a-zA-Z]+", text)
        if treffer:
            name = treffer[0].replace(" ", " ")
            log.info("TNS-Treffer: %s", name)
            return name, True
        return "", False

    except requests.RequestException as e:
        log.warning("TNS-Anfrage fehlgeschlagen: %s", e)
        return "", False


def tns_link(name: str) -> str:
    """Browser-Link zur TNS-Seite eines Objekts."""
    return f"https://www.wis-tns.org/object/{name}"
