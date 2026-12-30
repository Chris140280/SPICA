"""Tests fuer das Likelihood-Ratio-Matching (crossmatch.py, Modus 'likelihood')."""

import numpy as np
import pytest
import astropy.units as u
from astropy.coordinates import SkyCoord

from spica.crossmatch import likelihood_ratio, analysiere_abgleich


def _coords(ra_grad, dec_grad=0.0):
    return SkyCoord(ra=np.atleast_1d(ra_grad) * u.deg,
                    dec=np.atleast_1d(dec_grad) * u.deg, frame="icrs")


def test_lr_navtreffer_hoch():
    """Kleiner Abstand, geringe Dichte -> LR >> 1."""
    lr = likelihood_ratio(np.array([0.5]), sigma_arcsec=1.0,
                          dichte_pro_arcsec2=1e-4)
    assert lr[0] > 100


def test_lr_weiter_abstand_niedrig():
    lr = likelihood_ratio(np.array([10.0]), sigma_arcsec=1.0,
                          dichte_pro_arcsec2=1e-4)
    assert lr[0] < 1e-10


def test_lr_haengt_von_dichte_ab():
    """Gleicher Abstand: hoehere Referenzdichte senkt die LR."""
    d = np.array([2.0])
    lr_dicht = likelihood_ratio(d, 1.0, 1e-2)
    lr_duen = likelihood_ratio(d, 1.0, 1e-6)
    assert lr_duen[0] > lr_dicht[0]


def test_lr_ungueltige_parameter():
    assert likelihood_ratio(np.array([1.0]), 0.0, 1e-4)[0] == 0.0
    assert likelihood_ratio(np.array([1.0]), 1.0, 0.0)[0] == 0.0
    assert likelihood_ratio(np.array([np.nan]), 1.0, 1e-4)[0] == 0.0


def test_analysiere_abgleich_default_unveraendert():
    """Ohne LR-Parameter gilt weiterhin der feste Radius."""
    quellen = _coords([10.0, 10.001])  # zweite Quelle ~3.6" entfernt
    ref = _coords([10.0])
    best_mag = np.array([18.0, 18.0])
    erg = analysiere_abgleich(
        quellen, best_mag, {"gaia": (ref, 21.0)}, {}, 3.0)
    assert erg["eng_match"][0]
    assert not erg["eng_match"][1]  # ausserhalb 3"
    assert erg["luecke_maske"][1]
    assert erg["lr"] == {}


def test_lr_modus_akzeptiert_trotz_grossem_abstand():
    """Bei geringer Dichte kann ein Objekt ausserhalb des Radius matchen."""
    quellen = _coords([10.0, 10.002])  # ~7.2" Abstand
    ref = _coords([10.0])
    best_mag = np.array([18.0, 18.0])
    kontakte = {"gaia": {"sigma_arcsec": 2.0,
                         "dichte_pro_arcsec2": 1e-6,
                         "schwelle": 1.0}}
    erg = analysiere_abgleich(
        quellen, best_mag, {"gaia": (ref, 21.0)}, {}, 3.0,
        match_modus="likelihood", lr_kontakte=kontakte)
    # 7.2" bei sigma=2": exp(-7.2²/8) ~ 1.5e-3, Nenner ~ 2.5e-5 -> LR ~ 60
    assert erg["eng_match"][1]
    assert not erg["luecke_maske"][1]
    assert "gaia" in erg["lr"]


def test_lr_modus_verwirft_trotz_kleinem_abstand_bei_hoher_dichte():
    """In dichten Feldern kann ein Objekt innerhalb des Radius kein Match sein."""
    quellen = _coords([10.0, 10.0005])  # ~1.8" Abstand (innerhalb 3")
    ref = _coords([10.0])
    best_mag = np.array([18.0, 18.0])
    kontakte = {"gaia": {"sigma_arcsec": 1.0,
                         "dichte_pro_arcsec2": 1.0,  # extrem dicht
                         "schwelle": 1.0}}
    erg = analysiere_abgleich(
        quellen, best_mag, {"gaia": (ref, 21.0)}, {}, 3.0,
        match_modus="likelihood", lr_kontakte=kontakte)
    # LR = exp(-1.8²/2) / (2 pi * 1 * 1) ~ 0.198 / 6.28 ~ 0.03 < 1
    assert not erg["eng_match"][1]
    assert erg["luecke_maske"][1]


def test_lr_modus_bonus_katalog():
    """Bonus-Kataloge werden im LR-Modus ebenfalls ueber die LR entschieden."""
    quellen = _coords([10.0])
    bonus = _coords([10.0005])  # ~1.8"
    kontakte = {"allwise": {"sigma_arcsec": 1.0,
                            "dichte_pro_arcsec2": 1e-6,
                            "schwelle": 1.0}}
    erg = analysiere_abgleich(
        quellen, np.array([18.0]), {}, {"allwise": bonus}, 3.0,
        match_modus="likelihood", lr_kontakte=kontakte)
    assert erg["bonus_verworfen"][0]
