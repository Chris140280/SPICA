"""Tests fuer den datengeschaetzten stellaren Lokkus (locus.py)."""

import numpy as np
import pytest
from astropy.table import Table

from spica.config import SpicaConfig
from spica.db import Datenbank
from spica.locus import (schaetze_locus, config_locus, locus_aus_db_zeile)
from spica.signifikanz import farb_signifikanz


def _cfg(**kwargs):
    cfg = SpicaConfig()
    cfg.locus_min_sterne = kwargs.pop("locus_min_sterne", 50)
    for k, v in kwargs.items():
        setattr(cfg, k, v)
    return cfg


def _stern_tabelle(n, gr_mittel=0.45, gr_streu=0.10, ri_mittel=0.15,
                   ri_streu=0.08, erweitert_anteil=0.0, seed=42,
                   mag_min=15.0, mag_max=19.0):
    """Synthetische PS1-MeanObject-Tabelle mit Punktquellen (PSF == Kron).

    `erweitert_anteil`: Anteil ausgedehnter Objekte (Kron heller als PSF)
    mit absichtlich abnormalen Farben (g-r = 2.0).
    """
    rng = np.random.default_rng(seed)
    n_ext = int(n * erweitert_anteil)
    n_pkt = n - n_ext

    r = rng.uniform(mag_min, mag_max, n_pkt)
    gr = rng.normal(gr_mittel, gr_streu, n_pkt)
    ri = rng.normal(ri_mittel, ri_streu, n_pkt)

    tab = Table()
    tab["gMeanPSFMag"] = np.concatenate([r + gr, np.full(n_ext, 20.0)])
    tab["rMeanPSFMag"] = np.concatenate([r, np.full(n_ext, 18.0)])
    tab["iMeanPSFMag"] = np.concatenate([r - ri, np.full(n_ext, 18.0)])
    # Punktquellen: Kron == PSF; Ausgedehnte: Kron um 0.5 mag heller
    for band in ("g", "r", "i"):
        psf = tab[f"{band}MeanPSFMag"]
        kron = psf.copy()
        if n_ext:
            kron[n_pkt:] = psf[n_pkt:] - 0.5
        tab[f"{band}MeanKronMag"] = kron
    if n_ext:
        # abnormale Farben der Ausgedehnten (g-r = 2.0)
        tab["gMeanPSFMag"][n_pkt:] = tab["rMeanPSFMag"][n_pkt:] + 2.0
        tab["gMeanKronMag"][n_pkt:] = tab["gMeanPSFMag"][n_pkt:] - 0.5
    return tab


# --- Schaetzung ------------------------------------------------------------

def test_schaetzung_findet_zentrum():
    """Bei sauberen Punktquellen wird der wahre Lokkus recovered."""
    tab = _stern_tabelle(300)
    locus = schaetze_locus(tab, _cfg())
    assert locus is not None
    assert locus["gr"] == pytest.approx(0.45, abs=0.05)
    assert locus["ri"] == pytest.approx(0.15, abs=0.05)
    assert locus["n"] >= 50
    kov = np.array(locus["kov"])
    assert kov.shape == (2, 2)
    assert np.all(np.isfinite(kov))
    assert np.linalg.det(kov) > 0  # positiv definit
    # Streuung groessenordnungsrichtig (0.1^2 = 0.01)
    assert kov[0, 0] == pytest.approx(0.01, abs=0.01)


def test_zu_wenige_sterne_liefern_none():
    tab = _stern_tabelle(20)
    assert schaetze_locus(tab, _cfg(locus_min_sterne=50)) is None


def test_leere_tabelle_liefert_none():
    assert schaetze_locus(None, _cfg()) is None
    assert schaetze_locus(Table(), _cfg()) is None


def test_ausgedehnte_werden_ausgeschlossen():
    """50% ausgedehnte Objekte mit abnormalen Farben duerfen die
    Schaetzung nicht verzerren."""
    tab = _stern_tabelle(400, erweitert_anteil=0.5)
    locus = schaetze_locus(tab, _cfg())
    assert locus is not None
    assert locus["gr"] == pytest.approx(0.45, abs=0.05)
    assert locus["ri"] == pytest.approx(0.15, abs=0.05)


def test_robust_gegen_ausreisser():
    """Wenige extreme Ausreisser kippen den Median nicht."""
    tab = _stern_tabelle(200)
    n = len(tab)
    tab["gMeanPSFMag"][:5] = 25.0   # g-r ~ 7 mag: extreme Ausreisser
    tab["gMeanKronMag"][:5] = 25.0
    locus = schaetze_locus(tab, _cfg())
    assert locus is not None
    assert locus["gr"] == pytest.approx(0.45, abs=0.05)


def test_helligkeitsfenster_wird_eingehalten():
    """Sterne ausserhalb des Magnitudenfensters zaehlen nicht."""
    # alle Sterne zu schwach (r > locus_mag_max = 20)
    tab = _stern_tabelle(200, mag_min=21.0, mag_max=22.0)
    assert schaetze_locus(tab, _cfg()) is None


def test_config_locus_format():
    cfg = _cfg()
    locus = config_locus(cfg)
    assert locus["gr"] == cfg.farbe_locus_gr
    assert locus["ri"] == cfg.farbe_locus_ri
    assert locus["kov"][0][0] == cfg.farbe_locus_kov_gr_gr
    assert locus["n"] == 0


# --- Zusammenspiel mit farb_signifikanz ------------------------------------

def test_farb_signifikanz_mit_locus_override():
    """Ein Objekt exakt im geschaetzten Zentrum hat d~0, p~1."""
    cfg = _cfg()
    tab = _stern_tabelle(300)
    locus = schaetze_locus(tab, cfg)
    d, p = farb_signifikanz(locus["gr"], locus["ri"], cfg, locus=locus)
    assert d == pytest.approx(0.0, abs=1e-6)
    assert p == pytest.approx(1.0, abs=1e-6)
    # weit ausserhalb: kleiner p-Wert
    d2, p2 = farb_signifikanz(locus["gr"] + 2.0, locus["ri"], cfg, locus=locus)
    assert d2 > 3.0
    assert p2 < 0.01


def test_farb_signifikanz_ohne_locus_nutzt_config():
    """Abwaertskompatibilitaet: ohne locus-Parameter gilt der Config-Lokkus."""
    cfg = _cfg()
    d, p = farb_signifikanz(cfg.farbe_locus_gr, cfg.farbe_locus_ri, cfg)
    assert d == pytest.approx(0.0, abs=1e-6)
    assert p == pytest.approx(1.0, abs=1e-6)


# --- DB-Cache ---------------------------------------------------------------

def test_locus_db_cache_roundtrip(tmp_path):
    db = Datenbank(str(tmp_path / "test.db"))
    try:
        cfg = _cfg()
        locus = schaetze_locus(_stern_tabelle(300), cfg)
        assert locus is not None
        db.locus_speichern(3519, 64, locus)
        row = db.locus_laden(3519, 64)
        assert row is not None
        geladen = locus_aus_db_zeile(row)
        assert geladen["gr"] == pytest.approx(locus["gr"])
        assert geladen["ri"] == pytest.approx(locus["ri"])
        assert geladen["n"] == locus["n"]
        np.testing.assert_allclose(geladen["kov"], locus["kov"], atol=1e-12)
        # andere Kachel: nichts gecacht
        assert db.locus_laden(9999, 64) is None
        # Ueberschreiben funktioniert (ON CONFLICT)
        locus2 = dict(locus, gr=0.9)
        db.locus_speichern(3519, 64, locus2)
        assert locus_aus_db_zeile(db.locus_laden(3519, 64))["gr"] == \
            pytest.approx(0.9)
    finally:
        db.close()
