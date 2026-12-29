"""HEALPix-Himmelsraster: zerlegt den Himmel in nummerierte Kacheln."""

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

import numpy as np
import astropy.units as u
from astropy.coordinates import SkyCoord
from astropy_healpix import HEALPix


class HimmelsRaster:
    def __init__(self, nside: int, suchradius_faktor: float = 1.05):
        self.nside = nside
        self.hp = HEALPix(nside=nside, frame="icrs")
        self.anzahl_kacheln = 12 * nside * nside
        # Flaechenunschaerfe: Suchradius so gross wie ein flächengleicher Kreis
        # um die Kachel, plus Sicherheitsfaktor fuer die Kachelraender.
        flaeche_sr = self.hp.pixel_area.to_value(u.sr)
        radius_rad = np.sqrt(flaeche_sr / np.pi)
        self.suchradius = (radius_rad * u.rad).to(u.deg) * suchradius_faktor

    def kachel_zentrum(self, pixel_id: int) -> SkyCoord:
        return self.hp.healpix_to_skycoord(pixel_id)

    def kachel_ids(self, start: int = 0, anzahl: int | None = None):
        """Iterator ueber Kachel-IDs ab `start` (max. `anzahl`)."""
        ende = self.anzahl_kacheln if anzahl is None else min(start + anzahl, self.anzahl_kacheln)
        return range(start, ende)

    def im_panstarrs_fussabdruck(self, coord: SkyCoord, dec_min: float) -> bool:
        """Pan-STARRS (PS1) deckt nur Deklination > -30 Grad ab."""
        return bool(coord.dec.deg >= dec_min)

    def unter_galaktischer_grenze(self, coord: SkyCoord, min_lat: float) -> bool:
        """True, wenn |b| unter `min_lat` liegt (Milchstrassen-Ebene).

        In der galaktischen Ebene explodiert die Sternendichte (Crowding,
        Blending, Gaia ROW_LIMIT); solche Kacheln koennen per Config
        uebersprungen werden."""
        return bool(abs(coord.galactic.b.deg) < min_lat)

    def ueber_polkappe(self, coord: SkyCoord, max_dec: float) -> bool:
        """True, wenn die Kachel in der noerdlichen Polkappe liegt
        (dec ueber `max_dec`). Die Polkappen liefern viel PS1-Datenmenge
        bei geringem astronomischem Ertrag und koennen per Config
        uebersprungen werden."""
        return bool(coord.dec.deg > max_dec)
