"""Tests fuer grid.py, config.py und ratelimit.py."""

import time

import pytest

from spica.grid import HimmelsRaster
from spica.config import SpicaConfig
from spica.ratelimit import RateLimiter


def test_raster_anzahl_kacheln():
    raster = HimmelsRaster(nside=64)
    assert raster.anzahl_kacheln == 12 * 64 * 64


def test_kachel_zentrum_gueltig():
    raster = HimmelsRaster(nside=64)
    coord = raster.kachel_zentrum(3519)
    assert 0.0 <= coord.ra.deg < 360.0
    assert -90.0 <= coord.dec.deg <= 90.0


def test_suchradius_positiv():
    raster = HimmelsRaster(nside=64)
    assert raster.suchradius.value > 0


def test_kachel_ids_iterator():
    raster = HimmelsRaster(nside=8)
    ids = list(raster.kachel_ids(start=10, anzahl=5))
    assert ids == [10, 11, 12, 13, 14]
    # nicht ueber das Ende hinaus
    ids = list(raster.kachel_ids(start=raster.anzahl_kacheln - 2, anzahl=10))
    assert ids == [raster.anzahl_kacheln - 2, raster.anzahl_kacheln - 1]


def test_panstarrs_fussabdruck():
    raster = HimmelsRaster(nside=64)
    from astropy.coordinates import SkyCoord
    import astropy.units as u
    nord = SkyCoord(ra=10 * u.deg, dec=45 * u.deg)
    sued = SkyCoord(ra=10 * u.deg, dec=-45 * u.deg)
    assert raster.im_panstarrs_fussabdruck(nord, -30.0)
    assert not raster.im_panstarrs_fussabdruck(sued, -30.0)


def test_config_defaults():
    cfg = SpicaConfig()
    assert cfg.nside == 64
    assert cfg.worker_anzahl >= 1
    assert cfg.katalog_limits["gaia"] > 0
    assert cfg.match_radius_arcsec > 0
    assert cfg.min_detections >= 1


def test_config_katalog_limits_anpassbar():
    cfg = SpicaConfig()
    cfg.katalog_limits["gaia"] = 20.5
    assert cfg.katalog_limits["gaia"] == 20.5


def test_ratelimit_intervall():
    rl = RateLimiter(intervall_sekunden=0.2)
    start = time.monotonic()
    for _ in range(3):
        rl.warte()
    dauer = time.monotonic() - start
    # 3 Aufrufe mit 0.2 s Intervall -> mindestens ~0.4 s
    assert dauer >= 0.35


def test_ratelimit_erster_aufruf_sofort():
    rl = RateLimiter(intervall_sekunden=5.0)
    start = time.monotonic()
    rl.warte()
    assert time.monotonic() - start < 1.0
