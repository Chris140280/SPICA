"""Tests fuer das optionale ML-Ranking (mlranking.py)."""

import numpy as np
import pytest

from spica.config import SpicaConfig
from spica.mlranking import (MERKMALE, ml_verfuegbar, ranke_kandidaten)

sklearn = pytest.importorskip("sklearn")


def _row(obj_id, mag_r=17.5, farb_gr=0.5, farb_ri=0.2, var_std=None,
         sichtungen=1):
    return {"obj_id": obj_id, "mag_g": mag_r + 0.5, "mag_r": mag_r,
            "mag_i": mag_r - 0.2, "farb_gr": farb_gr, "farb_ri": farb_ri,
            "var_std": var_std, "sichtungen": sichtungen}


def test_ml_verfuegbar_mit_sklearn():
    assert ml_verfuegbar()


def test_deaktiviert_liefert_leeres_dict():
    rows = [_row(str(i)) for i in range(30)]
    cfg = SpicaConfig()  # nutze_ml_ranking=False (Default)
    assert ranke_kandidaten(rows, cfg) == {}


def test_zu_kleine_stichprobe():
    rows = [_row(str(i)) for i in range(5)]
    cfg = SpicaConfig(nutze_ml_ranking=True, ml_min_stichprobe=20)
    assert ranke_kandidaten(rows, cfg) == {}


def test_ausreisser_werden_hoch_gerankt():
    """Starke Ausreisser in den Merkmalen bekommen die hoechsten Scores."""
    rng = np.random.default_rng(11)
    normal = [_row(f"n{i}", mag_r=float(rng.normal(17.5, 0.3)),
                   farb_gr=float(rng.normal(0.5, 0.1)),
                   farb_ri=float(rng.normal(0.2, 0.05)))
              for i in range(60)]
    ausreisser = [_row("outlier1", mag_r=22.0, farb_gr=2.5, farb_ri=1.8),
                  _row("outlier2", mag_r=12.0, farb_gr=-0.4, farb_ri=-0.3)]
    rows = normal + ausreisser
    cfg = SpicaConfig(nutze_ml_ranking=True)
    scores = ranke_kandidaten(rows, cfg)
    assert len(scores) == len(rows)
    top2 = sorted(scores, key=lambda k: -scores[k])[:2]
    assert set(top2) == {"outlier1", "outlier2"}


def test_missing_werte_werden_imputiert():
    """None-Werte in Merkmalen duerfen nicht abstuerzen."""
    rows = [_row(str(i)) for i in range(25)]
    rows[0]["farb_gr"] = None
    rows[1]["var_std"] = None
    cfg = SpicaConfig(nutze_ml_ranking=True, ml_min_stichprobe=20)
    scores = ranke_kandidaten(rows, cfg)
    assert len(scores) == 25
    assert all(np.isfinite(s) for s in scores.values())


def test_reproduzierbar_dank_fixes_random_state():
    rows = [_row(str(i), mag_r=17.0 + 0.1 * i) for i in range(30)]
    cfg = SpicaConfig(nutze_ml_ranking=True)
    a = ranke_kandidaten(rows, cfg)
    b = ranke_kandidaten(rows, cfg)
    assert a == b


def test_merkmale_dokumentiert():
    assert "mag_r" in MERKMALE and "farb_gr" in MERKMALE
