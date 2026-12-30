"""Fremdsurvey-Adapter: unabhaengige Bestaetigung stored Kandidaten.

Drei zusaetzliche, unabhaengige Datenquellen zur wissenschaftlichen
Kandidatenpruefung (Default alle AUS, per Config aktivierbar):

- **DECaLS/Legacy Surveys DR10** (NOIRLab Data Lab TAP): optische
  Tiefenphotometrie unabhaengig von PS1. Ein Treffer bedeutet: das Objekt
  ist in einem unabhaengigen optischen Katalog bekannt.
- **unWISE** (IRSA TAP): Infraot-Katalog aus WISE-Einzelbildern.
  HINWEIS: Der Tabellenname ist gegen den IRSA-Dienst zu verifizieren
  (Config `unwise_tabelle`); Default aus, bis verifiziert.
- **Gaia DR3 XP-Spektren** (Gaia TAP, gaia_source mit has_xp_spectra):
  Objekte mit XP-Spektrum sind spektroskopisch klassifizierbar und damit
  in der Regel bekannte Sterne/Galaxien.

Semantik wie bei den Bonus-Katalogen: Ein Treffer verwirft den Kandidaten
(bekanntes Gegenstueck in unabhaengigem Datensatz), das Fehlen zaehlt nicht
als Begruendung (Footprint-/Empfindlichkeits-Unsicherheit).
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

from ..config import SpicaConfig
from .tap_catalogs import TapBonusKatalog


class DecalsKatalog(TapBonusKatalog):
    """DECaLS/Legacy Surveys DR10 via NOIRLab Data Lab TAP.

    HINWEIS: Data Lab war in frueheren Tests aus dem Zielnetz zeitweise
    nicht erreichbar (Connection-Pool). Default aus (nutze_decals=False).
    Tabellenname per Config anpassbar (decals_tabelle).
    """

    def __init__(self, config: SpicaConfig):
        super().__init__(config)
        self.tap_url = config.decals_tap_url
        self.tabelle = config.decals_tabelle
        self.ra_spalte = "ra"
        self.dec_spalte = "dec"


class UnwiseKatalog(TapBonusKatalog):
    """unWISE via IRSA TAP.

    HINWEIS: Tabellenname (unwise_tabelle) ist gegen den IRSA-Dienst zu
    verifizieren, bevor der Katalog aktiviert wird. Default aus.
    """

    def __init__(self, config: SpicaConfig):
        super().__init__(config)
        self.tap_url = config.unwise_tap_url
        self.tabelle = config.unwise_tabelle
        self.ra_spalte = "ra"
        self.dec_spalte = "dec"


class GaiaXpKatalog(TapBonusKatalog):
    """Gaia DR3-Quellen MIT XP-Spektrum (has_xp_spectra) via Gaia TAP.

    Nutzt denselben Endpunkt wie der Gaia-Standardabgleich
    (config.gaia_tap_url). Nur Quellen mit XP-Spektrum werden getroffen.
    """

    where_zusatz = "has_xp_spectra = 'TRUE'"

    def __init__(self, config: SpicaConfig):
        super().__init__(config)
        self.tap_url = config.gaia_tap_url
        self.tabelle = "gaiadr3.gaia_source"
        self.ra_spalte = "ra"
        self.dec_spalte = "dec"
