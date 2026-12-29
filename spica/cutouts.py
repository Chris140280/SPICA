"""Download von Pan-STARRS-Vorschaubildern (Farb-Cutouts als JPEG).

Ablauf (verifiziert gegen ps1images.stsci.edu):
1. CGI ps1cutouts liefert eine HTML-Seite mit fitscut.cgi-Links.
2. Der Farb-Link (red+green+blue) wird herausgeparst und herunterladen.
   Ergebnis: JPEG-Farbkomposit (z. B. 240x240 Pixel).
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

import re
import time
import html as html_mod
from pathlib import Path

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from .config import SpicaConfig

PS1_CUTOUTS_URL = "https://ps1images.stsci.edu/cgi-bin/ps1cutouts"
PS1_BILD_BASE = "https://ps1images.stsci.edu"


class CutoutDownloader:
    host = "ps1images.stsci.edu"  # fuer pro-Host-Rate-Limiting
    def __init__(self, config: SpicaConfig):
        self.config = config
        self.ordner = Path(config.cutout_ordner)
        self.ordner.mkdir(parents=True, exist_ok=True)
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "SPICA/0.1 (astronomischer Forschungs-Crawler)"})

    def lade_farb_cutout(self, ra: float, dec: float, ziel_pfad: Path) -> bool:
        """Laedt ein Farb-JPEG um (ra, dec) herum. True bei Erfolg."""
        cfg = self.config

        @retry(
            stop=stop_after_attempt(cfg.retry_versuche),
            wait=wait_exponential(multiplier=2, min=cfg.retry_min_sekunden, max=cfg.retry_max_sekunden),
            reraise=True,
        )
        def _laden():
            # Schritt 1: HTML-Seite mit Bild-Links holen
            params = {
                "pos": f"{ra:.6f} {dec:.6f}",
                "filter": "color",
                "filetypes": "stack",
                "size": cfg.cutout_size_pixel,
                "output_size": 0,
                "verbose": 0,
                "autoscale": 99.5,
                "catlist": "",
            }
            r = self.session.get(PS1_CUTOUTS_URL, params=params,
                                 timeout=cfg.http_timeout_sekunden)
            r.raise_for_status()

            # Schritt 2: Farb-fitscut-Link (red+green+blue) extrahieren
            links = re.findall(r'(//ps1images\.stsci\.edu/cgi-bin/fitscut\.cgi\?[^"]+)', r.text)
            links = [html_mod.unescape(l) for l in links]
            farb_links = [l for l in links if "blue=" in l and "green=" in l]
            if not farb_links:
                return False

            # Schritt 3: Bild herunterladen
            img = self.session.get(PS1_BILD_BASE + farb_links[0].replace("//ps1images.stsci.edu", ""),
                                   timeout=cfg.http_timeout_sekunden)
            img.raise_for_status()
            if "image" not in img.headers.get("Content-Type", ""):
                return False

            ziel_pfad.parent.mkdir(parents=True, exist_ok=True)
            ziel_pfad.write_bytes(img.content)
            return True

        try:
            erfolg = _laden()
        except Exception:
            erfolg = False

        time.sleep(cfg.cutout_pause_sekunden)  # Bildserver schonen
        return erfolg

    def ziel_pfad_fuer(self, pixel_id: int, obj_id: str) -> Path:
        sicher = re.sub(r"[^A-Za-z0-9_.-]", "_", str(obj_id))
        return self.ordner / f"kachel_{pixel_id}" / f"ps1_{sicher}.jpg"
