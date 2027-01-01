"""Tests fuer die FDR-Korrektur (fdr.py): Benjamini-Hochberg + DB-Integration."""

import numpy as np
import pytest

from spica.config import SpicaConfig
from spica.db import Datenbank
from spica.fdr import benjamini_hochberg, q_werte_aktualisieren


@pytest.fixture
def db(tmp_path):
    d = Datenbank(str(tmp_path / "test.db"))
    yield d
    d.close()


def _eintrag(obj_id="100", grund=""):
    """20-Feld-Tupel wie von kandidat_einfuegen_batch erwartet."""
    return (obj_id, 150.0, 2.0, 18.0, 17.5, 17.3, 0, 3519,
            0, 0, 0, 0, 0, 0, 0, 0, 0, grund, 0.5, 0.2)


# --- Benjamini-Hochberg (reine Funktion) ---------------------------------

def test_bh_bekanntes_beispiel_konstant():
    """p = [0.01..0.05] (n=5): alle rohen Werte n/i*p = 0.05."""
    p = [0.01, 0.02, 0.03, 0.04, 0.05]
    q = benjamini_hochberg(p)
    np.testing.assert_allclose(q, [0.05] * 5, atol=1e-12)


def test_bh_bekanntes_beispiel_gestreut():
    """p = [0.001, 0.5, 0.9] (n=3): q = [0.003, 0.75, 0.9]."""
    q = benjamini_hochberg([0.001, 0.5, 0.9])
    np.testing.assert_allclose(q, [0.003, 0.75, 0.9], atol=1e-12)


def test_bh_nan_zaehlt_nicht_zur_familie():
    """NaN bleibt NaN; die Familie umfasst nur endliche p-Werte (n=2)."""
    q = benjamini_hochberg([0.01, np.nan, 0.02])
    assert np.isnan(q[1])
    np.testing.assert_allclose([q[0], q[2]], [0.02, 0.02], atol=1e-12)


def test_bh_nur_nan():
    q = benjamini_hochberg([np.nan, np.nan])
    assert np.all(np.isnan(q))


def test_bh_leer():
    assert len(benjamini_hochberg([])) == 0


def test_bh_monoton_und_begrenzt():
    """q-Werte sind monoton in p und liegen in [0, 1]."""
    rng = np.random.default_rng(3)
    p = rng.random(200)
    q = benjamini_hochberg(p)
    ordnung = np.argsort(p)
    assert np.all(np.diff(q[ordnung]) >= -1e-12)
    assert np.all(q >= 0.0) and np.all(q <= 1.0)
    # q >= p gilt fuer BH immer
    assert np.all(q >= p - 1e-12)


def test_bh_unveraendert_reihenfolge():
    """q[i] gehoert zu p[i] (keine Sortierung der Ausgabe)."""
    p = [0.5, 0.001, 0.9]
    q = benjamini_hochberg(p)
    assert q[1] == pytest.approx(0.003)
    assert q[0] == pytest.approx(0.75)
    assert q[2] == pytest.approx(0.9)


# --- DB-Integration --------------------------------------------------------

def test_q_werte_aktualisieren_schreibt_farb_q(db):
    db.kandidat_einfuegen_batch([_eintrag("100"), _eintrag("101"),
                                 _eintrag("102")])
    db.farb_signifikanz_setzen_batch([
        ("100", 2.0, 0.01), ("101", 2.5, 0.04), ("102", 3.0, 0.20)])
    cfg = SpicaConfig()
    stats = q_werte_aktualisieren(db, cfg)
    assert stats["aktiv"] and stats["farb_n"] == 3
    rows = {r["obj_id"]: r for r in db.conn.execute(
        "SELECT obj_id, farb_q FROM kandidaten")}
    # n=3: q = [3*0.01, 1.5*0.04, 1*0.20] = [0.03, 0.06, 0.20]
    assert rows["100"]["farb_q"] == pytest.approx(0.03)
    assert rows["101"]["farb_q"] == pytest.approx(0.06)
    assert rows["102"]["farb_q"] == pytest.approx(0.20)
    # alpha=0.05: nur der erste ist signifikant
    assert stats["farb_signifikant"] == 1


def test_q_werte_aktualisieren_var_familie(db):
    db.kandidat_einfuegen_batch([_eintrag("100"), _eintrag("101")])
    ids = {r["obj_id"]: r["id"] for r in db.conn.execute(
        "SELECT id, obj_id FROM kandidaten")}
    db.var_p_setzen(ids["100"], 0.001)
    db.var_p_setzen(ids["101"], 0.5)
    cfg = SpicaConfig()
    stats = q_werte_aktualisieren(db, cfg)
    assert stats["var_n"] == 2
    rows = {r["obj_id"]: r for r in db.conn.execute(
        "SELECT obj_id, var_q FROM kandidaten")}
    assert rows["100"]["var_q"] == pytest.approx(0.002)
    assert rows["101"]["var_q"] == pytest.approx(0.5)


def test_q_werte_aktualisieren_deaktiviert(db):
    db.kandidat_einfuegen_batch([_eintrag("100")])
    db.farb_signifikanz_setzen_batch([("100", 2.0, 0.01)])
    cfg = SpicaConfig()
    cfg.fdr_aktiv = False
    stats = q_werte_aktualisieren(db, cfg)
    assert not stats["aktiv"]
    row = db.conn.execute(
        "SELECT farb_q FROM kandidaten WHERE obj_id='100'").fetchone()
    assert row["farb_q"] is None


def test_q_werte_ignoriert_verworfenes(db):
    """Verworfene Kandidaten gehoeren nicht zur FDR-Familie."""
    db.kandidat_einfuegen_batch([_eintrag("100"), _eintrag("101")])
    db.farb_signifikanz_setzen_batch([("100", 2.0, 0.01),
                                      ("101", 2.0, 0.01)])
    kid = db.conn.execute(
        "SELECT id FROM kandidaten WHERE obj_id='101'").fetchone()["id"]
    db.kandidat_verwerfen(kid, "Test")
    cfg = SpicaConfig()
    stats = q_werte_aktualisieren(db, cfg)
    assert stats["farb_n"] == 1
    # Einzelner Test: q = p
    row = db.conn.execute(
        "SELECT farb_q FROM kandidaten WHERE obj_id='100'").fetchone()
    assert row["farb_q"] == pytest.approx(0.01)


def test_q_spalte_validiert(db):
    with pytest.raises(ValueError):
        db.q_werte_setzen_batch([(1, 0.5)], "unbekannt")
