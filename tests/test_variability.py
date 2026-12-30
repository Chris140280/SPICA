"""Tests fuer die Variabilitaetsanalyse (variability.py)."""

import numpy as np
import pytest
from astropy.table import Table

from spica.config import SpicaConfig
from spica.catalogs.panstarrs import flux_zu_mag
from spica.variability import analysiere_detektionen

# AB-Zeropunkt fuer Flusse in Jy (empirisch gegen PS1-Mean-Tabelle verifiziert)
AB_ZP = 8.9


def test_flux_zu_mag():
    # flux=1 Jy -> mag = 8.9 (AB-Definition: 3631 Jy = 0 mag)
    mag = flux_zu_mag([1.0])
    assert mag[0] == pytest.approx(8.9)
    # flux=3631 Jy -> mag ~ 0
    mag2 = flux_zu_mag([3631.0])
    assert mag2[0] == pytest.approx(0.0, abs=0.01)
    # ungueltige Flusse -> NaN
    mag3 = flux_zu_mag([0.0, -5.0, np.nan])
    assert np.isnan(mag3[0]) and np.isnan(mag3[1]) and np.isnan(mag3[2])


def _detektionen(mags_r, filter_id=2, start_time=56000.0):
    """Baut eine Detection-Tabelle aus gewuenschten r-Magnituden (Flux in Jy)."""
    flux = 10 ** ((AB_ZP - np.array(mags_r)) / 2.5)
    n = len(mags_r)
    return Table({
        "filterID": [filter_id] * n,
        "obsTime": [start_time + i * 30.0 for i in range(n)],
        "psfFlux": list(flux),
    })


def test_konstante_quelle_nicht_variabel():
    t = _detektionen([18.0, 18.01, 17.99, 18.0, 18.02, 17.98])
    cfg = SpicaConfig()
    ergebnis = analysiere_detektionen(t, cfg)
    assert ergebnis["n_epochen"] == 6
    assert not ergebnis["variabel"]
    assert ergebnis["baender"]["r"]["std"] < 0.05


def test_stark_variabile_quelle_erkannt():
    t = _detektionen([18.0, 19.5, 18.2, 19.8, 18.1, 19.3])
    cfg = SpicaConfig()
    ergebnis = analysiere_detektionen(t, cfg)
    assert ergebnis["variabel"]
    assert ergebnis["max_std"] > 0.3
    assert ergebnis["baender"]["r"]["n"] == 6


def test_zu_wenige_epochen_zaehlen_nicht():
    t = _detektionen([18.0, 19.5, 18.2])  # nur 3 Epochen < min 5
    cfg = SpicaConfig()
    ergebnis = analysiere_detektionen(t, cfg)
    assert not ergebnis["variabel"]


def test_leere_tabelle():
    cfg = SpicaConfig()
    ergebnis = analysiere_detektionen(None, cfg)
    assert ergebnis["n_epochen"] == 0
    assert not ergebnis["variabel"]


def test_zeitraum_wird_berechnet():
    t = _detektionen([18.0] * 6)
    cfg = SpicaConfig()
    ergebnis = analysiere_detektionen(t, cfg)
    assert ergebnis["zeitraum_tage"] == pytest.approx(150.0)


def test_magnituden_werden_richtig_umgerechnet():
    """Die umgerechneten Magnituden muessen den Vorgabewerten entsprechen."""
    t = _detektionen([17.5, 18.5])
    cfg = SpicaConfig()
    ergebnis = analysiere_detektionen(t, cfg)
    assert ergebnis["baender"]["r"]["min"] == pytest.approx(17.5, abs=0.01)
    assert ergebnis["baender"]["r"]["max"] == pytest.approx(18.5, abs=0.01)


def _detektionen_mit_fehler(mags_r, mag_fehler, filter_id=2):
    """Detection-Tabelle inklusive psfFluxErr (fuer Signifikanztests)."""
    mags = np.array(mags_r, dtype=float)
    flux = 10 ** ((AB_ZP - mags) / 2.5)
    # Gauss'sche Fehlerfortpflanzung: sigma_mag = (2.5/ln10) * sigma_flux/flux
    flux_err = flux * np.array(mag_fehler, dtype=float) / (2.5 / np.log(10.0))
    n = len(mags)
    return Table({
        "filterID": [filter_id] * n,
        "obsTime": [56000.0 + i * 30.0 for i in range(n)],
        "psfFlux": list(flux),
        "psfFluxErr": list(flux_err),
    })


def test_signifikanzkennzahlen_werden_berechnet():
    """chi²/Stetson-J erscheinen in den Bandergebnissen und obenauf."""
    rng = np.random.default_rng(3)
    mags = 18.0 + rng.normal(0.0, 0.02, 50)
    t = _detektionen_mit_fehler(mags, [0.02] * 50)
    cfg = SpicaConfig()
    ergebnis = analysiere_detektionen(t, cfg)
    band = ergebnis["baender"]["r"]
    assert "chi2_red" in band and "chi2_p" in band and "stetson_j" in band
    assert band["chi2_red"] == pytest.approx(1.0, abs=0.5)
    assert 0.4 < band["stetson_j"] < 1.3
    assert ergebnis["var_chi2"] > 0
    assert ergebnis["var_stetson"] > 0


def test_signifikanz_aktiviert_variabel_entscheidung():
    """Kleine Streuung, aber viel zu kleine Fehler: chi² signifikant.

    Default (Signifikanz aus) bleibt die Std-Entscheidung massgeblich;
    mit aktivierter Signifikanz kippt das Urteil.
    """
    mags = [18.0, 18.05, 17.95, 18.04, 17.96, 18.03, 17.97, 18.02]
    t = _detektionen_mit_fehler(mags, [0.005] * len(mags))
    cfg = SpicaConfig()
    ergebnis = analysiere_detektionen(t, cfg)
    assert ergebnis["baender"]["r"]["std"] < 0.3  # Std allein: nicht variabel
    assert ergebnis["baender"]["r"]["chi2_p"] < 0.01  # aber hochsignifikant
    assert not ergebnis["variabel"]  # Default-Verhalten unveraendert

    cfg2 = SpicaConfig(variabilitaet_signifikanz_aktiv=True)
    ergebnis2 = analysiere_detektionen(t, cfg2)
    assert ergebnis2["variabel"]


def test_ohne_fehlerspalte_keine_signifikanz_aber_kein_absturz():
    """Alte Detection-Tabellen ohne psfFluxErr laufen wie bisher."""
    t = _detektionen([18.0, 18.01, 17.99, 18.0, 18.02, 17.98])
    cfg = SpicaConfig()
    ergebnis = analysiere_detektionen(t, cfg)
    assert not ergebnis["variabel"]
    assert np.isnan(ergebnis["baender"]["r"]["chi2_red"])
    assert ergebnis["var_chi2"] == 0.0
