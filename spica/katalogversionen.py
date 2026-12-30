"""Katalog-Versions-Tracking fuer wissenschaftliche Reproduzierbarkeit.

Ein Kandidat begruendet sich teilweise aus dem FEHLEN in Referenzkatalogen.
Dieses Fehlen ist zeitabhaengig: Kataloge wachsen (z. B. Gaia DR3 -> DR4),
und ein spaeterer Abgleich kann ein frueheres "Nichtvorhandensein" aufloesen.
Deshalb wird bei jeder erfolgreichen Katalogabfrage protokolliert, WELCHE
Katalogversion stand damals zur Verfuegung (Tabelle `katalog_versionen`).

Die Versionsstrings liegen zentral hier, damit die Katalog-Adapter
unveraendert bleiben koennen.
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

from typing import Iterable

# Zentrale Registry: Katalog-Schluessel -> Versionsstring.
# "live"-Kataloge (SIMBAD, NED, TNS, SkyBoT) aendern sich laufend; hier zaehlt
# das Abrufdatum (wird in der DB mitprotokolliert).
KATALOG_VERSIONEN: dict[str, str] = {
    "panstarrs": "PS1 DR2 (MeanObject/Detection via MAST)",
    "simbad": "SIMBAD live (TAP; Abrufdatum massgeblich)",
    "gaia": "Gaia DR3",
    "ned": "NED live (TAP; Abrufdatum massgeblich)",
    "allwise": "AllWISE (IRSA)",
    "twomass": "2MASS (IRSA)",
    "sdss": "SDSS DR17",
    "catwise": "CatWISE2020",
    "vlass": "VLASS (CIRADA; Epoche abrufabhaengig)",
    "erosita": "eROSITA DR1 (HEASARC)",
    "tycho": "Tycho-2 (Vizier, lokale Kopie)",
    "skybot": "SkyBoT live (IMCCE; Abrufdatum massgeblich)",
    "tns": "TNS live (Abrufdatum massgeblich)",
    "decals": "DECaLS/Legacy Surveys DR10 (NOIRLab Data Lab)",
    "unwise": "unWISE (IRSA; Tabelle konfigurierbar)",
    "gaia_xp": "Gaia DR3 XP-Spektren",
}


def version_fuer(katalog: str) -> str:
    """Versionsstring fuer einen Katalog-Schluessel (oder 'unbekannt')."""
    return KATALOG_VERSIONEN.get(katalog, "unbekannt")


def registriere_versionen(db, kataloge: Iterable[str]) -> None:
    """Protokolliert die Versionen der erfolgreich abgefragten Kataloge.

    `db` muss `katalog_version_registrieren(katalog, version)` anbieten
    (Datenbank aus spica.db). Fehler einzelne Kataloge werden nicht
    verschluckt - die Registry ist bewusst simpel.
    """
    for katalog in kataloge:
        db.katalog_version_registrieren(katalog, version_fuer(katalog))
