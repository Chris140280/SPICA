"""Pan-STARRS-Client (ueber MAST Catalogs).

Tabellen:
  mean      - MeanObject-Katalog (pro Objekt gemittelt) fuer den Scan
  detection - Einzelmessungen (Epochen) fuer die Variabilitaetsanalyse

Der Qualitaetsfilter (nDetections) wird serverseitig ueber MAST-Kriterien
angewendet - das reduziert die uebertragene Datenmenge massiv.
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
import threading
import time

import numpy as np
import astropy.units as u
from astropy.coordinates import SkyCoord
from astropy.table import Table
from astroquery.mast import Catalogs
from tenacity import retry, stop_after_attempt, wait_exponential

from ..config import SpicaConfig
from .common import spalte_als_floats, skycoord_aus_spalten

log = logging.getLogger("spica")


class QuellAusfallError(Exception):
    """Der Katalog-Quellserver ist in einer erkannten Totalausfall-Pause.

    Wird geworfen, statt erneut ein Timeout abzuwarten; der Crawler
    bricht darauf den Scan-Lauf ab, ohne die Kachel als FEHLER zu
    markieren (es ist nicht die Kachel schuld, sondern der Server).
    """

# Nur die benoetigten Spalten uebertragen (reduziert Datenmenge massiv)
SPALTEN = [
    "objID", "raMean", "decMean", "nDetections", "objInfoFlag",
    "gMeanPSFMag", "rMeanPSFMag", "iMeanPSFMag",
    "gMeanPSFMagErr", "rMeanPSFMagErr", "iMeanPSFMagErr",
    "gMeanKronMag", "rMeanKronMag", "iMeanKronMag",
    "gMeanKronMagErr", "rMeanKronMagErr", "iMeanKronMagErr",
]

# Spalten der Detection-Tabelle (Einzelmessungen)
DETECTION_SPALTEN = [
    "objID", "detectID", "filterID", "obsTime", "ra", "dec",
    "psfFlux", "psfFluxErr", "infoFlag",
    # "zp" fehlt absichtlich: es ist NICHT der Zeropunkt fuer psfFlux (Jy),
    # siehe flux_zu_mag.
]

# PS1 filterID -> Band (Annahme gemäß PS1-Dokumentation)
FILTER_ID_BAND = {1: "g", 2: "r", 3: "i", 4: "z", 5: "y"}


class PanstarrsKatalog:
    host = "catalogs.mast.stsci.edu"  # fuer pro-Host-Rate-Limiting

    # --- Totalausfall-Erkennung (klassenweit, alle Worker teilen den Zustand) ---
    _ausfall_zaehler: int = 0      # aufeinanderfolgende fehlgeschlagene Abfragen
    _pausiert_bis: float = 0.0     # UNIX-Zeit; bis dahin gilt der Quell als down
    _status_lock = threading.Lock()

    def __init__(self, config: SpicaConfig):
        self.config = config

    # --- Ausfall-Status -----------------------------------------------------

    @classmethod
    def verfuegbar(cls) -> bool:
        """False, waehrend eine erkannte Totalausfall-Pause aktiv ist."""
        with cls._status_lock:
            return time.time() >= cls._pausiert_bis

    @classmethod
    def _registriere_erfolg(cls):
        with cls._status_lock:
            cls._ausfall_zaehler = 0

    @classmethod
    def _registriere_fehlschlag(cls, cfg: SpicaConfig) -> bool:
        """Zaehlt einen Fehlschlag. True, wenn dadurch eine Pause aktiviert
        wurde (Schwelle erreicht)."""
        with cls._status_lock:
            cls._ausfall_zaehler += 1
            if cls._ausfall_zaehler >= cfg.ps1_ausfall_schwelle:
                cls._pausiert_bis = time.time() + cfg.ps1_wiederholung_sekunden
                cls._ausfall_zaehler = 0
                return True
            return False

    @classmethod
    def reset_ausfall_status(cls):
        """Setzt den Ausfall-Zustand zurueck (fuer Tests)."""
        with cls._status_lock:
            cls._ausfall_zaehler = 0
            cls._pausiert_bis = 0.0

    def _retry_deco(self):
        cfg = self.config
        return retry(
            stop=stop_after_attempt(cfg.retry_versuche),
            wait=wait_exponential(multiplier=2, min=cfg.retry_min_sekunden,
                                   max=cfg.retry_max_sekunden),
            reraise=True,
        )

    def abfrage(self, coord: SkyCoord, radius) -> Table | None:
        """Kegelsuche im PS1-MeanObject-Katalog mit serverseitigem
        nDetections-Filter. None bei leerem Ergebnis.

        Wirft QuellAusfallError, wenn eine Totalausfall-Pause aktiv ist;
        Fehlschlaege werden gezaehlt und loesen nach der Schwelle eine
        Pause aus (Scan bricht dann ab, statt weiter Timeouts zu sammeln).
        """
        cfg = self.config
        if not self.verfuegbar():
            raise QuellAusfallError(
                "PS1-Katalog in Totalausfall-Pause (Server nicht erreichbar)")

        @self._retry_deco()
        def _query():
            return Catalogs.query_region(
                coord, radius=radius, catalog="Panstarrs", table="mean",
                columns=SPALTEN,
                nDetections=[("gte", cfg.min_detections)],
            )

        try:
            tabelle = _query()
        except Exception as e:
            if self._registriere_fehlschlag(cfg):
                log.warning(
                    "PS1-Katalog: %d Fehlschlaege in Folge (zuletzt: %s) - "
                    "Pause fuer %.0f min, Scan bricht ab.",
                    cfg.ps1_ausfall_schwelle, str(e)[:80],
                    cfg.ps1_wiederholung_sekunden / 60.0)
            raise
        self._registriere_erfolg()
        return tabelle

    def detektionen_fuer_obj(self, obj_id: str, coord: SkyCoord,
                             suchradius_bogensekunden: float = 3.0) -> Table | None:
        """Einzelmessungen (Epochen) eines Objekts aus der Detection-Tabelle.

        Kegelsuche um die Position, clientseitig auf die objID gefiltert.
        Wirft QuellAusfallError waehrend einer Totalausfall-Pause.
        """
        cfg = self.config
        if not self.verfuegbar():
            raise QuellAusfallError(
                "PS1-Katalog in Totalausfall-Pause (Server nicht erreichbar)")

        @self._retry_deco()
        def _query():
            t = Catalogs.query_region(
                coord, radius=suchradius_bogensekunden * u.arcsec,
                catalog="Panstarrs", table="detection",
                columns=DETECTION_SPALTEN)
            if t is None or len(t) == 0:
                return None
            try:
                ziel_id = int(obj_id)
                maske = t["objID"].astype(np.int64) == ziel_id
            except (ValueError, TypeError):
                maske = np.array([str(o) == str(obj_id) for o in t["objID"]])
            return t[maske] if maske.any() else None

        return _query()

    @staticmethod
    def qualitaetsfilter(tabelle: Table, min_detections: int,
                         objinfoflag_mask: int = 0) -> Table:
        """Restfilter clientseitig (Position/Helligkeit/objInfoFlag);
        nDetections laeuft bereits serverseitig.

        objinfoflag_mask: Bitmaske fuer objInfoFlag — Objekte mit einem
        dieser Bits werden verworfen (Artefakte, Qualitaetsprobleme).
        Siehe Config objinfoflag_filter_mask fuer die empirisch ermittelten
        Bits und deren Match-Raten gegen Gaia.
        """
        if tabelle is None or len(tabelle) == 0:
            return tabelle

        n_det = spalte_als_floats(tabelle["nDetections"])
        maske = n_det >= min_detections

        ra = spalte_als_floats(tabelle["raMean"])
        dec = spalte_als_floats(tabelle["decMean"])
        maske &= np.isfinite(ra) & np.isfinite(dec)

        hat_mag = np.zeros(len(tabelle), dtype=bool)
        for band in ("g", "r", "i"):
            spalte = f"{band}MeanPSFMag"
            if spalte in tabelle.colnames:
                werte = spalte_als_floats(tabelle[spalte])
                hat_mag |= np.isfinite(werte) & (werte > 0) & (werte < 90)
        maske &= hat_mag

        # objInfoFlag-Filter: Artefakte und Qualitaetsprobleme verwerfen
        if objinfoflag_mask and "objInfoFlag" in tabelle.colnames:
            flags = spalte_als_floats(tabelle["objInfoFlag"]).astype(np.int64)
            maske &= (flags & objinfoflag_mask) == 0

        return tabelle[maske]

    @staticmethod
    def beste_psf_mag(tabelle: Table) -> np.ndarray:
        """Elementweises Minimum der gueltigen g/r/i-PSF-Helligkeiten (NaN wenn keine)."""
        beste = np.full(len(tabelle), np.inf)
        for band in ("g", "r", "i"):
            m = PanstarrsKatalog.mag(tabelle, band, "PSF")
            gueltig = np.isfinite(m) & (m > 0) & (m < 90)
            beste = np.where(gueltig & (m < beste), m, beste)
        beste[~np.isfinite(beste)] = np.nan
        return beste

    @staticmethod
    def referenz_mag(tabelle: Table) -> np.ndarray:
        """r-Band-PSF-Magnitude fuer Kataloglimit-Vergleiche (NaN wenn fehlend).

        Hintergrund: beste_psf_mag (Minimum ueber g/r/i) ist systematisch
        zu hell — ein roter Stern mit g=22, r=21, i=19 zaehlt als 19 mag,
        ist aber in Gaia's G-Band (~ r-Band) mit 21 mag an der Nachweis-
        grenze. Das fuehrte dazu, dass viel zu viele Objekte als 'hell
        genug' fuer Kataloglimits einstufst und als 'luecke'-Kandidaten
        endeten (Kandidatenflut).

        r-Band ist die naeheste Entsprechung zu Gaia's G-Band. Fallback
        auf g, dann i, wenn r fehlt.
        """
        r = PanstarrsKatalog.mag(tabelle, "r", "PSF")
        gueltig_r = np.isfinite(r) & (r > 0) & (r < 90)
        if gueltig_r.all():
            return r
        g = PanstarrsKatalog.mag(tabelle, "g", "PSF")
        i = PanstarrsKatalog.mag(tabelle, "i", "PSF")
        gueltig_g = np.isfinite(g) & (g > 0) & (g < 90)
        gueltig_i = np.isfinite(i) & (i > 0) & (i < 90)
        ersatz = np.where(gueltig_g, g, np.nan)
        ersatz = np.where(~np.isfinite(ersatz) & gueltig_i, i, ersatz)
        return np.where(gueltig_r, r, ersatz)

    @staticmethod
    def helligkeitsfilter(tabelle: Table, max_mag: float | None) -> Table:
        """Behält nur Objekte, deren r-Band-Helligkeit <= max_mag ist."""
        if max_mag is None or tabelle is None or len(tabelle) == 0:
            return tabelle
        mag = PanstarrsKatalog.referenz_mag(tabelle)
        return tabelle[np.isfinite(mag) & (mag <= max_mag)]

    @staticmethod
    def skycoord(tabelle: Table) -> SkyCoord:
        return skycoord_aus_spalten(tabelle, "raMean", "decMean")

    @staticmethod
    def mag(tabelle: Table, band: str, typ: str = "PSF") -> np.ndarray:
        """Helligkeitswerte als float-Array; fehlende Werte (masked) werden zu NaN."""
        spalte = f"{band}Mean{typ}Mag"
        if spalte not in tabelle.colnames:
            return np.full(len(tabelle), np.nan)
        return spalte_als_floats(tabelle[spalte])

    @staticmethod
    def mag_fehler(tabelle: Table, band: str, typ: str = "PSF") -> np.ndarray:
        """Magnitudenfehler als float-Array (NaN wenn nicht verfuegbar)."""
        spalte = f"{band}Mean{typ}MagErr"
        if spalte not in tabelle.colnames:
            return np.full(len(tabelle), np.nan)
        return spalte_als_floats(tabelle[spalte])


def flux_zu_mag(flux) -> np.ndarray:
    """PS1-Detection-Fluss -> AB-Magnitude (np.nan fuer ungueltige Flusse).

    WICHTIG (empirisch verifiziert gegen die Mean-Tabelle): psfFlux der
    Detection-Tabelle ist in Jy angegeben. Die AB-Umrechnung lautet
        mag = 8.9 - 2.5 * log10(flux[Jy])
    Die Spalte `zp` der Detection-Tabelle ist NICHT der passende Zeropunkt
    fuer diesen Fluss (sie bezieht sich auf ein anderes Flusssystem) und
    darf hier nicht verwendet werden.
    """
    flux = np.asarray(flux, dtype=float)
    with np.errstate(invalid="ignore", divide="ignore"):
        mag = 8.9 - 2.5 * np.log10(flux)
    mag[~np.isfinite(flux) | (flux <= 0)] = np.nan
    return mag
