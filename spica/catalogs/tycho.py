"""Lokaler Tycho-2-Katalog als Offline-Vorfilter.

Tycho-2 (2,5 Mio. Sterne, V_T bis ~11 mag) wird einmalig als CSV
abgelegt (via Vizier, Katalog I/259/tyc2) und danach komplett lokal
gehalten. Beim Laden werden die Sterne in HEALPix-Buckets einsortiert;
eine Kegelsuche liest nur die relevanten Buckets und filtert exakt nach
Winkelabstand - ohne Netz, in Millisekunden.

Im Crawler dient der Katalog als zusaetzliche Bonus-Referenz (Treffer
verwirft den Kandidaten sofort) und als Offline-Quelle fuer den
Artefakt-Filter (helle Nachbarsterne), auch wenn Gaia nicht erreichbar ist.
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

import gzip
import logging
import sys
from pathlib import Path

import numpy as np
import astropy.units as u
from astropy.coordinates import SkyCoord
from astropy.table import Table
from astropy_healpix import HEALPix

from ..config import SpicaConfig
from .common import spalte_als_floats, skycoord_aus_spalten

log = logging.getLogger("spica")

_LEER = np.array([], dtype=int)


class TychoKatalog:
    """Lokaler Tycho-2-Katalog mit HEALPix-Index (nside=64)."""

    nside_index = 64

    def __init__(self, config: SpicaConfig):
        self.config = config
        self._hp = HEALPix(nside=self.nside_index, frame="icrs")
        self._ra: np.ndarray | None = None
        self._dec: np.ndarray | None = None
        self._mag: np.ndarray | None = None
        self._buckets: dict[int, np.ndarray] = {}
        self._lade_versucht = False

    # --- Laden / Download ------------------------------------------------

    def verfuegbar(self) -> bool:
        """True, wenn der lokale Katalog geladen werden kann."""
        if not self._lade_versucht:
            self._lade()
        return self._ra is not None

    def _suchpfade(self) -> list[Path]:
        """Kandidaten-Pfade fuer tycho2.csv(.gz) in Prioritaetsreihenfolge.

        Deckt ab: Entwicklung (Repo-Root), PyInstaller-Bundle (neben der
        EXE), Debian-Installation (/opt/spica/data) und Benutzerverzeichnis.
        """
        pfade = []
        config_pfad = Path(self.config.tycho_pfad)
        pfade.append(config_pfad)
        # gzip-Variante des Config-Pfads
        pfade.append(config_pfad.with_suffix(".csv.gz"))

        # PyInstaller: data/ neben der EXE
        if getattr(sys, "frozen", False):
            exe_dir = Path(sys.executable).parent
            pfade.append(exe_dir / "data" / "tycho2.csv.gz")
            pfade.append(exe_dir / "data" / "tycho2.csv")
            # PyInstaller onedir: _internal/data/
            pfade.append(exe_dir / "_internal" / "data" / "tycho2.csv.gz")

        # Quellbaum: <repo>/data/tycho2.csv(.gz)
        quell_root = Path(__file__).resolve().parent.parent.parent
        pfade.append(quell_root / "data" / "tycho2.csv.gz")
        pfade.append(quell_root / "data" / "tycho2.csv")

        # Debian/Linear-Installation
        pfade.append(Path("/opt/spica/data/tycho2.csv.gz"))
        pfade.append(Path("/opt/spica/data/tycho2.csv"))
        pfade.append(Path("/usr/share/spica/tycho2.csv.gz"))

        # Benutzerverzeichnis
        pfade.append(Path.home() / ".spica" / "tycho2.csv.gz")
        pfade.append(Path.home() / ".spica" / "tycho2.csv")

        return pfade

    def _finde_katalogdatei(self) -> Path | None:
        """Erste existierende Katalogdatei aus den Suchpfaden."""
        for pfad in self._suchpfade():
            if pfad.exists():
                log.info("Tycho-2 gefunden: %s", pfad)
                return pfad
        return None

    def _lade(self):
        self._lade_versucht = True
        pfad = self._finde_katalogdatei()
        if pfad is None and self.config.tycho_download_aktiv:
            log.info("Tycho-2 nicht gefunden - lade einmalig via Vizier nach %s",
                     self.config.tycho_pfad)
            self.download()
            pfad = self._finde_katalogdatei()
        if pfad is None:
            log.info("Tycho-2 lokal nicht verfuegbar (Suchpfade: %s).",
                     ", ".join(str(p) for p in self._suchpfade()[:3]))
            return
        try:
            # gzip-Dateien transparent lesen
            if pfad.suffix == ".gz":
                with gzip.open(pfad, "rt", encoding="utf-8") as f:
                    daten = np.atleast_1d(np.genfromtxt(
                        f, delimiter=",", names=True, dtype=float))
            else:
                daten = np.atleast_1d(np.genfromtxt(
                    pfad, delimiter=",", names=True, dtype=float,
                    encoding="utf-8"))
            self._ra = np.asarray(daten["ra_deg"], dtype=float)
            self._dec = np.asarray(daten["dec_deg"], dtype=float)
            self._mag = np.asarray(daten["vmag"], dtype=float)
            gueltig = (np.isfinite(self._ra) & np.isfinite(self._dec))
            self._ra, self._dec, self._mag = (
                self._ra[gueltig], self._dec[gueltig], self._mag[gueltig])
            self._indiziere()
            log.info("Tycho-2 geladen: %d Sterne aus %s", len(self._ra), pfad)
        except Exception as e:
            log.warning("Tycho-2 konnte nicht geladen werden: %s", str(e)[:120])
            self._ra = None

    def _indiziere(self):
        """Sortiert die Sterne in HEALPix-Buckets (vektorisiert)."""
        coords = SkyCoord(ra=self._ra * u.deg, dec=self._dec * u.deg, frame="icrs")
        pixel = self._hp.skycoord_to_healpix(coords)
        order = np.argsort(pixel, kind="stable")
        sortiert = pixel[order]
        wechsel = np.flatnonzero(np.diff(sortiert)) + 1
        starts = np.concatenate(([0], wechsel))
        enden = np.concatenate((wechsel, [len(sortiert)]))
        self._buckets = {
            int(sortiert[s]): order[s:e] for s, e in zip(starts, enden)
        }

    def download(self) -> bool:
        """Laedt Tycho-2 einmalig via Vizier (I/259/tyc2) als CSV nach
        config.tycho_pfad. Schlägt fehl, wenn CDS/Vizier nicht erreichbar ist."""
        pfad = Path(self.config.tycho_pfad)
        pfad.parent.mkdir(parents=True, exist_ok=True)
        try:
            from astroquery.vizier import Vizier
            Vizier.ROW_LIMIT = -1  # voller Katalog, nicht nur 50 Zeilen
            vizier = Vizier(columns=["_RAJ2000", "_DEJ2000", "VTmag"])
            listen = vizier.query_constraints(catalog="I/259/tyc2")
            if not listen:
                log.warning("Vizier lieferte keine Tycho-2-Tabelle.")
                return False
            t = listen[0]
            ra = spalte_als_floats(t["_RAJ2000"], u.deg)
            dec = spalte_als_floats(t["_DEJ2000"], u.deg)
            mag = spalte_als_floats(t["VTmag"])
            with open(pfad, "w", encoding="utf-8") as f:
                f.write("ra_deg,dec_deg,vmag\n")
                for r, d, m in zip(ra, dec, mag):
                    f.write(f"{r:.7f},{d:.7f},{m:.3f}\n")
            log.info("Tycho-2 heruntergeladen: %d Sterne -> %s", len(ra), pfad)
            return True
        except Exception as e:
            log.warning("Tycho-2-Download fehlgeschlagen: %s", str(e)[:120])
            return False

    # --- Abfragen ---------------------------------------------------------

    def abfrage(self, coord: SkyCoord, radius) -> tuple[Table | None, bool]:
        """Lokale Kegelsuche. Liefert (tabelle mit ra/dec/vmag, ok).

        ok=False nur, wenn der Katalog nicht verfuegbar ist; ein leerer
        Trefferbereich ist (None, True).
        """
        if not self.verfuegbar():
            return None, False
        pixel_ids = self._hp.cone_search_skycoord(coord, radius)
        if len(pixel_ids) == 0:
            return None, True
        idx = np.concatenate([
            self._buckets.get(int(p), _LEER) for p in pixel_ids])
        if len(idx) == 0:
            return None, True
        treffer = SkyCoord(ra=self._ra[idx] * u.deg,
                           dec=self._dec[idx] * u.deg, frame="icrs")
        maske = coord.separation(treffer) <= radius
        idx = idx[maske]
        if len(idx) == 0:
            return None, True
        return Table({
            "ra": self._ra[idx],
            "dec": self._dec[idx],
            "vmag": self._mag[idx],
        }), True

    @staticmethod
    def skycoord(tabelle: Table) -> SkyCoord:
        return skycoord_aus_spalten(tabelle, "ra", "dec")

    @staticmethod
    def v_mag(tabelle: Table) -> np.ndarray:
        """V_T-Helligkeiten als float-Array (NaN wenn Spalte fehlt)."""
        if "vmag" not in tabelle.colnames:
            return np.full(len(tabelle), np.nan)
        return spalte_als_floats(tabelle["vmag"])