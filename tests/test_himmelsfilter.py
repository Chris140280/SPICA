"""Tests fuer den galaktischen Breitenfilter und die Eigenbewegungs-Korrektur."""

import numpy as np
import astropy.units as u
import pytest
from astropy.coordinates import SkyCoord
from astropy.table import Table

from spica.config import SpicaConfig
from spica.grid import HimmelsRaster
from spica.catalogs.gaia import GaiaKatalog


# --- Galaktische Breite -----------------------------------------------------

def test_galaktische_grenze_erkennt_milchstrasse():
    raster = HimmelsRaster(nside=64)
    # Galaktisches Zentrum: b ~ 0
    coord_zentrum = SkyCoord(ra=266.4 * u.deg, dec=-28.9 * u.deg, frame="icrs")
    assert raster.unter_galaktischer_grenze(coord_zentrum, 15.0)
    assert not raster.unter_galaktischer_grenze(coord_zentrum, 0.0)


def test_galaktische_grenze_hoch_bei_pol():
    raster = HimmelsRaster(nside=64)
    # Nordgalaktischer Pol: b = +90
    coord_pol = SkyCoord(ra=192.86 * u.deg, dec=27.13 * u.deg, frame="icrs")
    assert not raster.unter_galaktischer_grenze(coord_pol, 15.0)
    assert not raster.unter_galaktischer_grenze(coord_pol, 89.0)  # b=90 > 89


def test_config_default_ist_filter_aus():
    cfg = SpicaConfig()
    assert cfg.min_galactic_lat is None


# --- Polkappen-Filter --------------------------------------------------------

def test_polkappen_filter_erkennt_polregion():
    raster = HimmelsRaster(nside=64)
    # Himmelsnordpol und die Ringe aus dem Scan-Log (dec 89.27 / 88.54)
    coord_pol = SkyCoord(ra=0.0 * u.deg, dec=89.9 * u.deg, frame="icrs")
    coord_log = SkyCoord(ra=225.0 * u.deg, dec=89.27 * u.deg, frame="icrs")
    coord_log2 = SkyCoord(ra=67.5 * u.deg, dec=88.54 * u.deg, frame="icrs")
    coord_normal = SkyCoord(ra=10.0 * u.deg, dec=20.0 * u.deg, frame="icrs")
    assert raster.ueber_polkappe(coord_pol, 88.0)
    assert raster.ueber_polkappe(coord_log, 88.0)
    assert raster.ueber_polkappe(coord_log2, 88.0)
    assert not raster.ueber_polkappe(coord_normal, 88.0)
    # mit hoeherer Grenze greift der Filter nicht
    assert not raster.ueber_polkappe(coord_log2, 89.0)


def test_config_polkappen_filter_standardmaessig_aktiv():
    cfg = SpicaConfig()
    assert cfg.max_dec is not None
    # Default 75.0 (siehe config.py: PS1-Datenqualitaet verschlechtert sich
    # ueber 75° deutlich, Match-Rate gegen Gaia faellt von 66% auf 42%)
    assert cfg.max_dec == 75.0


# --- Eigenbewegung -----------------------------------------------------------

def _gaia_tabelle(ra, dec, pmra, pmdec, ref_epoch=2016.0):
    return Table({
        "ra": np.array(ra, dtype=float),
        "dec": np.array(dec, dtype=float),
        "pmra": np.array(pmra, dtype=float),
        "pmdec": np.array(pmdec, dtype=float),
        "ref_epoch": np.full(len(ra), ref_epoch),
        "phot_g_mean_mag": np.full(len(ra), 15.0),
    })


def test_propagation_bewegt_schnellen_stern_zurueck():
    # Stern mit 1000 mas/yr in RA: 2 Jahre zurueck = ~2 Bogensekunden
    tab = _gaia_tabelle([10.0], [20.0], [1000.0], [0.0])
    prop = GaiaKatalog.skycoord_propagiert(tab, 2014.0)
    abstand = prop.separation(GaiaKatalog.skycoord(tab)).to_value(u.arcsec)
    assert 1.5 < abstand < 2.5  # ~2" (durch cos(dec) etwas weniger in RA)


def test_propagation_richtung_stimmt():
    # pmra positiv -> Stern wandert zu groesserem RA; zurueckpropagiert
    # muss die Position bei kleinerem RA liegen
    tab = _gaia_tabelle([10.0], [20.0], [1000.0], [0.0])
    prop = GaiaKatalog.skycoord_propagiert(tab, 2014.0)
    assert prop.ra.deg[0] < 10.0


def test_zeilen_ohne_pm_behalten_originalposition():
    tab = _gaia_tabelle([10.0, 80.0], [20.0, -30.0],
                        [1000.0, np.nan], [0.0, np.nan])
    prop = GaiaKatalog.skycoord_propagiert(tab, 2014.0)
    assert np.isfinite(prop.ra.deg).all()
    assert prop.ra.deg[1] == pytest.approx(80.0)
    assert prop.dec.deg[1] == pytest.approx(-30.0)


def test_ohne_pm_spalten_unveraendert():
    tab = Table({"ra": [10.0], "dec": [20.0]})
    prop = GaiaKatalog.skycoord_propagiert(tab, 2014.0)
    assert prop.ra.deg[0] == pytest.approx(10.0)


def test_skycoord_fuer_abgleich_schalter():
    cfg = SpicaConfig()
    tab = _gaia_tabelle([10.0], [20.0], [1000.0], [0.0])
    gaia = GaiaKatalog(cfg)

    cfg.eigenbewegung_korrektur = True
    mit = gaia.skycoord_fuer_abgleich(tab, cfg)
    cfg.eigenbewegung_korrektur = False
    ohne = gaia.skycoord_fuer_abgleich(tab, cfg)

    assert mit.ra.deg[0] != ohne.ra.deg[0]
    assert ohne.ra.deg[0] == pytest.approx(10.0)


def test_g_mag_aus_tabelle():
    tab = Table({"phot_g_mean_mag": [9.5, np.nan]})
    mag = GaiaKatalog.g_mag(tab)
    assert mag[0] == pytest.approx(9.5)
    assert np.isnan(mag[1])


def test_g_mag_fehlende_spalte_ist_nan():
    tab = Table({"ra": [10.0]})
    assert np.isnan(GaiaKatalog.g_mag(tab)).all()