"""Tests fuer die statistischen Signifikanztests (signifikanz.py)."""

import numpy as np
import pytest

from spica.config import SpicaConfig
from spica.signifikanz import (chi2_variabilitaet, stetson_j,
                               mahalanobis_distanz, farb_signifikanz)


def test_chi2_konstante_quelle():
    """Konstante Quelle mit passenden Fehlern: chi2_red ~ 1, p nicht klein."""
    rng = np.random.default_rng(42)
    fehler = np.full(50, 0.02)
    werte = 18.0 + rng.normal(0.0, 0.02, 50)
    chi2_red, p, n = chi2_variabilitaet(werte, fehler)
    assert n == 50
    assert chi2_red == pytest.approx(1.0, abs=0.5)
    assert p > 0.001


def test_chi2_variable_quelle():
    """Deutlich variable Quelle: p-Wert praktisch 0."""
    fehler = np.full(20, 0.02)
    werte = np.tile([17.5, 18.5], 10)
    chi2_red, p, n = chi2_variabilitaet(werte, fehler)
    assert chi2_red > 100
    assert p < 1e-10


def test_chi2_zu_wenige_messungen():
    chi2_red, p, n = chi2_variabilitaet([18.0], [0.02])
    assert n == 1
    assert np.isnan(chi2_red) and np.isnan(p)


def test_chi2_ignoriert_ungueltige_fehler():
    werte = [18.0, 18.1, np.nan, 17.9]
    fehler = [0.02, 0.0, 0.02, -1.0]  # nur erster Wert gueltig
    chi2_red, p, n = chi2_variabilitaet(werte, fehler)
    assert n == 1
    assert np.isnan(chi2_red)


def test_stetson_konstante_quelle():
    """Fuer konstante Sterne mit gaussianen Fehlern gilt E[J] ~ 0.8."""
    rng = np.random.default_rng(7)
    fehler = np.full(100, 0.03)
    werte = 18.0 + rng.normal(0.0, 0.03, 100)
    j = stetson_j(werte, fehler)
    assert 0.4 < j < 1.3


def test_stetson_variable_quelle():
    fehler = np.full(20, 0.02)
    werte = np.tile([17.5, 18.5], 10)
    assert stetson_j(werte, fehler) > 10.0


def test_stetson_zu_wenige_messungen():
    assert np.isnan(stetson_j([18.0], [0.02]))


def test_mahalanobis_zentrum_ist_null():
    kov = np.array([[0.09, 0.02], [0.02, 0.04]])
    assert mahalanobis_distanz(0.45, 0.15, (0.45, 0.15), kov) == pytest.approx(0.0)


def test_mahalanobis_achse():
    """Ein Sigma entlang der g-r-Achse (Varianz 0.09 -> sigma 0.3)."""
    kov = np.diag([0.09, 0.04])
    d = mahalanobis_distanz(0.45 + 0.3, 0.15, (0.45, 0.15), kov)
    assert d == pytest.approx(1.0)
    d3 = mahalanobis_distanz(0.45 + 0.9, 0.15, (0.45, 0.15), kov)
    assert d3 == pytest.approx(3.0)


def test_mahalanobis_ungueltige_eingaben():
    kov = np.eye(2)
    assert np.isnan(mahalanobis_distanz(np.nan, 0.0, (0.0, 0.0), kov))
    assert np.isnan(mahalanobis_distanz(0.0, 0.0, (0.0, 0.0),
                                        np.zeros((2, 2))))  # singulaer


def test_farb_signifikanz_mit_config():
    cfg = SpicaConfig()
    # Zentrum des Lokkus -> Distanz 0, p = 1
    d, p = farb_signifikanz(cfg.farbe_locus_gr, cfg.farbe_locus_ri, cfg)
    assert d == pytest.approx(0.0)
    assert p == pytest.approx(1.0)
    # Weit ausserhalb -> grosse Distanz, kleiner p-Wert
    d2, p2 = farb_signifikanz(2.0, 1.5, cfg)
    assert d2 > 3.0
    assert p2 < 0.01
    # Ungueltige Farben -> nan
    d3, p3 = farb_signifikanz(np.nan, 0.2, cfg)
    assert np.isnan(d3) and np.isnan(p3)
