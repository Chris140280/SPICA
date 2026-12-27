"""Tests fuer Morphologie- und Farbfilter (filters.py)."""

import numpy as np
import pytest
from astropy.table import Table

from spica.config import SpicaConfig
from spica.filters import erweiterungs_maske, farb_indizes, farb_auffaellig


def _ps1_tabelle(zeilen):
    """Baut eine PS1-artige Tabelle aus Dicts."""
    return Table(zeilen)


def test_punktquelle_nicht_ausgedehnt():
    t = _ps1_tabelle({
        "gMeanPSFMag": [18.0], "gMeanKronMag": [18.0],
        "rMeanPSFMag": [17.5], "rMeanKronMag": [17.5],
        "iMeanPSFMag": [17.2], "iMeanKronMag": [17.2],
    })
    cfg = SpicaConfig()
    assert not erweiterungs_maske(t, cfg)[0]


def test_galaxie_erkannt():
    t = _ps1_tabelle({
        "gMeanPSFMag": [18.0], "gMeanKronMag": [17.0],  # Kron 1 mag heller
        "rMeanPSFMag": [17.5], "rMeanKronMag": [16.5],
        "iMeanPSFMag": [17.2], "iMeanKronMag": [16.2],
    })
    cfg = SpicaConfig()
    assert erweiterungs_maske(t, cfg)[0]


def test_fehlerbewusste_schwelle_verhindert_fehlalarm():
    # kleiner PSF-Kron-Unterschied, aber grosser Messfehler -> kein Alarm
    t = _ps1_tabelle({
        "gMeanPSFMag": [22.0], "gMeanKronMag": [21.9],
        "gMeanPSFMagErr": [0.3], "gMeanKronMagErr": [0.3],
        "rMeanPSFMag": [21.5], "rMeanKronMag": [21.5],
        "iMeanPSFMag": [21.2], "iMeanKronMag": [21.2],
    })
    cfg = SpicaConfig()
    assert not erweiterungs_maske(t, cfg)[0]


def test_schwache_objekte_bekommen_zusaetzliche_schwelle():
    # Differenz 0.10 mag bei r=23: ueber Basis-Schwelle 0.05, aber der
    # Rauschzuschlag (0.02 * (23-20) = 0.06) hebelt sie auf 0.11 -> kein Alarm
    t = _ps1_tabelle({
        "gMeanPSFMag": [23.5], "gMeanKronMag": [23.5],
        "rMeanPSFMag": [23.0], "rMeanKronMag": [22.9],
        "iMeanPSFMag": [22.8], "iMeanKronMag": [22.8],
    })
    cfg = SpicaConfig(extended_nutze_fehler=False)
    assert not erweiterungs_maske(t, cfg)[0]


def test_farb_indizes_und_auffaelligkeit():
    t = _ps1_tabelle({
        "gMeanPSFMag": [17.0, 17.0],
        "rMeanPSFMag": [16.5, 16.5],
        "iMeanPSFMag": [16.4, 14.0],  # zweites Objekt: r-i = 2.5 (ausserhalb)
    })
    g_r, r_i = farb_indizes(t)
    assert g_r[0] == pytest.approx(0.5)
    assert r_i[0] == pytest.approx(0.1)
    assert r_i[1] == pytest.approx(2.5)

    cfg = SpicaConfig()
    auffaellig = farb_auffaellig(g_r, r_i, cfg)
    assert not auffaellig[0]
    assert auffaellig[1]  # r-i=2.5 > ri_max=2.0 -> auffaellig


def test_farbe_bei_fehlendem_band_nicht_bewertet():
    t = _ps1_tabelle({
        "gMeanPSFMag": [17.0],
        "rMeanPSFMag": [16.5],
        "iMeanPSFMag": [np.nan],  # i fehlt -> r-i nicht berechenbar
    })
    g_r, r_i = farb_indizes(t)
    assert np.isnan(r_i[0])
    cfg = SpicaConfig()
    assert not farb_auffaellig(g_r, r_i, cfg)[0]
