"""Online-Info fuer einen einzelnen Kandidaten.

Fragt SIMBAD, NED und Gaia an der Position eines Kandidaten ab und
erzeugt eine kompakte Text-Zusammenfassung plus Browser-Links.
Die Eigenbewegung (pmRA/pmDec) wird aus Gaia DR3 extracted.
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
import numpy as np
import astropy.units as u
from astropy.coordinates import SkyCoord

from .config import SpicaConfig
from .catalogs.simbad import SimbadKatalog
from .catalogs.ned import NedKatalog
from .catalogs.gaia import GaiaKatalog
from .catalogs.common import spalte_als_floats

log = logging.getLogger("spica")


def browser_links(ra_deg: float, dec_deg: float) -> dict[str, str]:
    """Liefert direkt klickbare Archiv-Links fuer eine Position."""
    ra_str = f"{ra_deg:.6f}"
    dec_str = f"{dec_deg:.6f}"
    return {
        "SIMBAD": (
            # IDIA-Mirror: CDS (Strasbourg) ist seit 12/2026 offline und die
            # Harvard-Hosts bedienen das sim-coo-CGI nicht zuverlaessig
            # (Timeout) - IDIA liefert die Websuche korrekt aus.
            "https://simbad.idia.ac.za/simbad/sim-coo"
            f"?Coord={ra_str}%20{dec_str}&Radius=2&Radius.unit=arcmin"
        ),
        "NED": (
            "https://ned.ipac.caltech.edu/cgi-bin/objsearch"
            f"?ra={ra_str}&dec={dec_str}&radius=2.0"
        ),
        "Legacy Surveys": (
            "https://www.legacysurvey.org/viewer"
            f"?ra={ra_str}&dec={dec_str}&layer=ls-dr9&zoom=14"
        ),
        "Aladin": (
            "https://aladin.cds.unistra.fr/AladinLite/"
            f"?target={ra_str}%20{dec_str}&fov=0.05"
            "&survey=P/PanSTARRS/DR1/color-z-zg-g"
        ),
        "Gaia Archive": (
            "https://gea.esac.esa.int/archive/"
        ),
    }


def _simbad_zusammenfassung(tabelle, match_radius_arcsec: float,
                            coord: SkyCoord) -> tuple[str, bool]:
    """Extrahiert Objekttyp und Hauptname aus einer SIMBAD-Tabelle."""
    if tabelle is None or len(tabelle) == 0:
        return "", False

    ref = SimbadKatalog.skycoord(tabelle)
    idx, abstand, _ = coord.match_to_catalog_sky(ref)
    nah = abstand.to_value(u.arcsec) <= match_radius_arcsec
    if not nah.any():
        return "", False

    i = int(np.where(nah)[0][0])
    row = tabelle[i]
    teile = []

    # Haupttyp
    for spalte in ("main_type", "main_id", "otype", "OTYPE"):
        if spalte in tabelle.colnames:
            wert = str(row[spalte])
            if wert and wert not in ("", "--", "null"):
                teile.append(f"Typ: {wert}")
                break

    # Name
    for spalte in ("main_id", "main_ID", "NAME"):
        if spalte in tabelle.colnames:
            wert = str(row[spalte])
            if wert and wert not in ("", "--"):
                teile.append(f"Name: {wert}")
                break

    # Spektraltyp
    for spalte in ("sp_type", "sp_type"):
        if spalte in tabelle.colnames:
            wert = str(row[spalte])
            if wert and wert not in ("", "--"):
                teile.append(f"Spektraltyp: {wert}")
                break

    return ("SIMBAD: " + " | ".join(teile)) if teile else "SIMBAD: Treffer", True


def _ned_zusammenfassung(tabelle, match_radius_arcsec: float,
                         coord: SkyCoord) -> tuple[str, bool]:
    """Extrahiert Objekttyp und Name aus einer NED-Tabelle."""
    if tabelle is None or len(tabelle) == 0:
        return "", False

    ref = NedKatalog.skycoord(tabelle)
    idx, abstand, _ = coord.match_to_catalog_sky(ref)
    nah = abstand.to_value(u.arcsec) <= match_radius_arcsec
    if not nah.any():
        return "", False

    i = int(np.where(nah)[0][0])
    row = tabelle[i]
    teile = []

    for spalte in ("prefname", "objname", "name"):
        if spalte in tabelle.colnames:
            wert = str(row[spalte])
            if wert and wert not in ("", "--"):
                teile.append(f"Name: {wert}")
                break

    for spalte in ("type", "objtype"):
        if spalte in tabelle.colnames:
            wert = str(row[spalte])
            if wert and wert not in ("", "--"):
                teile.append(f"Typ: {wert}")
                break

    return ("NED: " + " | ".join(teile)) if teile else "NED: Treffer", True


def _gaia_zusammenfassung(tabelle, match_radius_arcsec: float,
                          coord: SkyCoord) -> tuple[str, bool, float | None, float | None]:
    """Extrahiert Klassifikation und Eigenbewegung aus Gaia DR3."""
    if tabelle is None or len(tabelle) == 0:
        return "", False, None, None

    ref = GaiaKatalog.skycoord(tabelle)
    idx, abstand, _ = coord.match_to_catalog_sky(ref)
    nah = abstand.to_value(u.arcsec) <= match_radius_arcsec
    if not nah.any():
        return "", False, None, None

    i = int(np.where(nah)[0][0])
    row = tabelle[i]
    teile = []
    pm_ra = pm_dec = None

    # Klassifikation
    for spalte, label in [
        ("classprob_dsc_combmod_star", "Stern"),
        ("classprob_dsc_combmod_galaxy", "Galaxie"),
        ("classprob_dsc_combmod_quasar", "Quasar"),
    ]:
        if spalte in tabelle.colnames:
            wert = spalte_als_floats(tabelle[spalte][i:i + 1])[0]
            if np.isfinite(wert) and wert > 0.5:
                teile.append(f"{label} (p={wert:.2f})")

    # Eigenbewegung
    for spalte_ra, spalte_dec in [("pmra", "pmdec"), ("pm_ra", "pm_dec")]:
        if spalte_ra in tabelle.colnames and spalte_dec in tabelle.colnames:
            pm_ra = spalte_als_floats(tabelle[spalte_ra][i:i + 1])[0]
            pm_dec = spalte_als_floats(tabelle[spalte_dec][i:i + 1])[0]
            if np.isfinite(pm_ra) and np.isfinite(pm_dec):
                pm_gesamt = float(np.hypot(pm_ra, pm_dec))
                teile.append(f"PM: {pm_gesamt:.1f} mas/yr")
            break

    # Parallaxe
    for spalte in ("parallax", "plx"):
        if spalte in tabelle.colnames:
            wert = spalte_als_floats(tabelle[spalte][i:i + 1])[0]
            if np.isfinite(wert) and wert > 0:
                distanz_pc = 1000.0 / wert
                teile.append(f"Distanz: {distanz_pc:.0f} pc")
            break

    # G-Mag
    for spalte in ("phot_g_mean_mag", "Gmag"):
        if spalte in tabelle.colnames:
            wert = spalte_als_floats(tabelle[spalte][i:i + 1])[0]
            if np.isfinite(wert):
                teile.append(f"G={wert:.2f}")
            break

    ergebnis = ("Gaia: " + " | ".join(teile)) if teile else "Gaia: Treffer"
    return ergebnis, True, pm_ra, pm_dec


def online_info_abfragen(config: SpicaConfig, ra_deg: float, dec_deg: float,
                         simbad: SimbadKatalog | None = None,
                         ned: NedKatalog | None = None,
                         gaia: GaiaKatalog | None = None,
                         suchradius_arcsec: float = 5.0) -> dict:
    """Fragt SIMBAD, NED und Gaia an einer Position ab.

    Liefert ein Dict mit:
      text        - formatierte Zusammenfassung (mehrzeilig)
      pm_ra       - Eigenbewegung in RA (mas/yr) oder None
      pm_dec      - Eigenbewegung in Dec (mas/yr) oder None
      links       - Dict mit Browser-Links
      treffer     - Dict {katalog: bool}
    """
    coord = SkyCoord(ra=ra_deg * u.deg, dec=dec_deg * u.deg, frame="icrs")
    radius = suchradius_arcsec * u.arcsec
    # Katalogspezifische Match-Radien (SIMBAD/NED ohne PM-Korrektur
    # brauchen grosszuegigere Radien, siehe Config).
    match_radius_simbad = config.simbad_match_radius_arcsec
    match_radius_ned = config.ned_match_radius_arcsec
    match_radius_gaia = config.match_radius_arcsec

    simbad = simbad or SimbadKatalog(config)
    ned = ned or NedKatalog(config)
    gaia = gaia or GaiaKatalog(config)

    zeilen = []
    treffer = {"simbad": False, "ned": False, "gaia": False}
    pm_ra = pm_dec = None

    # SIMBAD
    try:
        tab, ok = simbad.abfrage(coord, radius)
        if ok and tab is not None:
            text, gefunden = _simbad_zusammenfassung(tab, match_radius_simbad, coord)
            if gefunden:
                zeilen.append(text)
                treffer["simbad"] = True
            elif ok:
                zeilen.append("SIMBAD: kein Treffer im Suchradius")
        elif not ok:
            zeilen.append("SIMBAD: nicht erreichbar")
    except Exception as e:
        zeilen.append(f"SIMBAD: Fehler ({str(e)[:60]})")

    # NED
    try:
        tab, ok = ned.abfrage(coord, radius)
        if ok and tab is not None:
            text, gefunden = _ned_zusammenfassung(tab, match_radius_ned, coord)
            if gefunden:
                zeilen.append(text)
                treffer["ned"] = True
            elif ok:
                zeilen.append("NED: kein Treffer im Suchradius")
        elif not ok:
            zeilen.append("NED: nicht erreichbar")
    except Exception as e:
        zeilen.append(f"NED: Fehler ({str(e)[:60]})")

    # Gaia
    try:
        tab, ok, _ = gaia.abfrage(coord, radius)
        if ok and tab is not None:
            text, gefunden, pm_ra, pm_dec = _gaia_zusammenfassung(
                tab, match_radius_gaia, coord)
            if gefunden:
                zeilen.append(text)
                treffer["gaia"] = True
            elif ok:
                zeilen.append("Gaia: kein Treffer im Suchradius")
        elif not ok:
            zeilen.append("Gaia: nicht erreichbar")
    except Exception as e:
        zeilen.append(f"Gaia: Fehler ({str(e)[:60]})")

    if not zeilen:
        zeilen.append("Keine Online-Informationen verfuegbar.")

    return {
        "text": "\n".join(zeilen),
        "pm_ra": pm_ra,
        "pm_dec": pm_dec,
        "links": browser_links(ra_deg, dec_deg),
        "treffer": treffer,
    }
