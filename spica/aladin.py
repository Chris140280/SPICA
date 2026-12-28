"""Aladin Lite - Online-Viewer fuer eine Himmelposition.

Oeffnet die Online-AladinLite-Web-App direkt mit URL-Parametern
(keine lokale Temp-Datei noetig). Parameter verifiziert gegen den
eigenen Code der Web-App (Stand 2026-12):

  target  - "RA DEC" in Grad, Leerzeichen-getrennt (RA 0..360, DEC -90..90)
  fov     - Bildfeld in Grad (0 < fov <= 180)
  survey  - HiPS-Kennung; PanSTARRS-Default der App:
            "P/PanSTARRS/DR1/color-z-zg-g" (Anzeige-Name "PanSTARRS irg")

Beispiel:
  https://aladin.cds.unistra.fr/AladinLite/?target=45.173800%20-4.993800&fov=0.05&survey=P/PanSTARRS/DR1/color-z-zg-g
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

import webbrowser
from urllib.parse import urlencode, quote

ALADIN_APP_URL = "https://aladin.cds.unistra.fr/AladinLite/"
# HiPS-Kennung aus der Default-Survey-Liste der AladinLite-Web-App
DEFAULT_SURVEY = "P/PanSTARRS/DR1/color-z-zg-g"


def aladin_url(ra_deg: float, dec_deg: float, fov_deg: float = 0.05,
               survey: str = DEFAULT_SURVEY) -> str:
    """Baut die URL der Online-AladinLite-App fuer eine Position."""
    params = {
        "target": f"{ra_deg:.6f} {dec_deg:.6f}",
        "fov": f"{fov_deg:g}",
        "survey": survey,
    }
    return ALADIN_APP_URL + "?" + urlencode(params, quote_via=quote)


def aladin_oeffnen(ra_deg: float, dec_deg: float, obj_id: str = "",
                   fov_deg: float = 0.05) -> str:
    """Oeffnet die Online-AladinLite-App im Standard-Browser.

    Liefert die geoeffnete URL (fuer Logging).
    """
    url = aladin_url(ra_deg, dec_deg, fov_deg)
    webbrowser.open(url)
    return url
