"""Tests fuer die Abgleichslogik (crossmatch.py) - das Herz der
Kandidatenflut-Eindaemmung."""

import numpy as np
import astropy.units as u
import pytest
from astropy.coordinates import SkyCoord

from spica.crossmatch import analysiere_abgleich, naechste_distanz_arcsec


def _coord(ra_werte, dec_werte):
    return SkyCoord(ra=np.array(ra_werte) * u.deg,
                    dec=np.array(dec_werte) * u.deg, frame="icrs")


def test_helle_ungematchte_objekte_zaehlen_als_luecke():
    quellen = _coord([10.0, 10.001], [20.0, 20.0])
    best_mag = np.array([18.0, 18.0])  # beide hell
    # Referenz steht nur bei der ersten Quelle (Identische Position)
    referenz = _coord([10.0], [20.0])
    ergebnis = analysiere_abgleich(
        quellen, best_mag,
        {"gaia": (referenz, 21.0)}, {}, match_radius_arcsec=3.0)
    assert not ergebnis["luecke_maske"][0]      # getroffen -> keine Luecke
    assert ergebnis["eng_match"][0]
    assert ergebnis["luecke_maske"][1]           # hell + ungematcht -> Luecke
    assert "luecke:gaia" in ergebnis["gruende"][1]


def test_schwache_objekte_zaehlen_nicht_als_luecke():
    quellen = _coord([10.0], [20.0])
    best_mag = np.array([22.5])  # schwaecher als Gaia-Limit 21
    referenz = _coord([50.0], [50.0])  # weit weg
    ergebnis = analysiere_abgleich(
        quellen, best_mag, {"gaia": (referenz, 21.0)}, {}, 3.0)
    assert not ergebnis["luecke_maske"][0]
    assert ergebnis["gruende"][0] == ""


def test_bonus_treffer_verwirft_hart():
    quellen = _coord([10.0], [20.0])
    best_mag = np.array([18.0])
    bonus = _coord([10.0], [20.0])  # identische Position
    ergebnis = analysiere_abgleich(
        quellen, best_mag, {}, {"allwise": bonus}, 3.0)
    assert ergebnis["bonus_verworfen"][0]


def test_mehrere_katalogluecken_werden_kombiniert():
    quellen = _coord([10.0], [20.0])
    best_mag = np.array([19.0])
    weit_weg = _coord([50.0], [50.0])
    ergebnis = analysiere_abgleich(
        quellen, best_mag,
        {"gaia": (weit_weg, 21.0), "ned": (weit_weg, 20.0)}, {}, 3.0)
    assert ergebnis["luecke_maske"][0]
    assert "luecke:gaia" in ergebnis["gruende"][0]
    assert "luecke:ned" in ergebnis["gruende"][0]


def test_naechste_distanz_arcsec():
    a = _coord([10.0], [20.0])
    b = _coord([10.0 + 10.0 / 3600.0], [20.0])  # 10 Bogensekunden in RA
    distanz = naechste_distanz_arcsec(a, b)
    # Auf dek=20 verkuerzt sich der RA-Abstand um cos(20 deg)
    erwartet = 10.0 * np.cos(np.radians(20.0))
    assert distanz[0] == pytest.approx(erwartet, abs=0.05)


def test_naechste_distanz_am_aequator():
    a = _coord([10.0], [0.0])
    b = _coord([10.0 + 10.0 / 3600.0], [0.0])
    distanz = naechste_distanz_arcsec(a, b)
    assert distanz[0] == pytest.approx(10.0, abs=0.05)
