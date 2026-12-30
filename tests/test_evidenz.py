"""Tests fuer den Evidenz-Score (evidenz.py)."""

import pytest

from spica.db import Datenbank
from spica.evidenz import (EVIDENZ_VERSION, GEWICHT_LUECKE, annotiere,
                           bewerte)


def _row(**kwargs):
    """Minimale Kandidaten-Zeile als dict (fehlende Keys = Default)."""
    basis = {"grund": "", "erweitert": 0, "variabel": 0, "var_std": None,
             "var_chi2": None, "farb_gr": None, "farb_ri": None,
             "tns_name": "", "alerts_aktiv": 0}
    basis.update(kwargs)
    return basis


def test_leere_zeile_score_null():
    score, komponenten = bewerte(_row())
    assert score == 0.0
    assert komponenten == []


def test_katalogluecke_einzelnd():
    score, komponenten = bewerte(_row(grund="luecke:gaia"))
    assert score == GEWICHT_LUECKE["gaia"]
    assert komponenten[0]["name"] == "luecke:gaia"
    assert "Vollstaendigkeitsgrenze" in komponenten[0]["begruendung"]


def test_mehrere_komponenten_summieren():
    score, komponenten = bewerte(_row(
        grund="luecke:gaia,luecke:simbad,konflikt:gaia_stern",
        erweitert=1))
    erwartet = (GEWICHT_LUECKE["gaia"] + GEWICHT_LUECKE["simbad"]
                + 20.0 + 10.0)
    assert score == pytest.approx(erwartet)
    assert len(komponenten) == 4


def test_score_wird_auf_100_begrenzt():
    score, _ = bewerte(_row(
        grund="luecke:gaia,luecke:simbad,luecke:ned,konflikt:gaia_stern,"
              "farbe_auffaellig",
        erweitert=1, variabel=1, var_chi2=10.0,
        farb_gr=2.0, farb_ri=1.5))
    assert score == 100.0


def test_abzuege_und_begrenzung_nach_unten():
    score, komponenten = bewerte(_row(
        grund="artefakt:heller_nachbar", tns_name="AT2026abc", alerts_aktiv=1))
    assert score == 0.0  # negative Summe auf 0 begrenzt
    namen = [k["name"] for k in komponenten]
    assert "artefakt:heller_nachbar" in namen
    assert "tns" in namen
    assert "alerts" in namen


def test_farbe_skaliert_mit_mahalanobis():
    # 0.3 mag in g-r neben dem Lokkus-Zentrum; wegen des Kovarianz-Terms
    # (0.02) ist die Mahalanobis-Distanz 1.06 Sigma statt exakt 1 -> 5.3 Punkte
    score_nah, _ = bewerte(_row(grund="farbe_auffaellig",
                                farb_gr=0.75, farb_ri=0.15))
    # Weit ausserhalb -> groesserer Beitrag (max 15)
    score_fern, k_fern = bewerte(_row(grund="farbe_auffaellig",
                                      farb_gr=2.0, farb_ri=1.5))
    assert score_nah == pytest.approx(5.3, abs=0.1)
    assert score_nah < score_fern <= 15.0
    assert "Sigma" in k_fern[0]["begruendung"]


def test_farbe_ohne_berechenbare_distanz_fallback():
    score, komponenten = bewerte(_row(grund="farbe_auffaellig"))
    assert score == pytest.approx(8.0)
    assert "nicht berechenbar" in komponenten[0]["begruendung"]


def test_variabel_mit_signifikanzbonus():
    score_ohne, _ = bewerte(_row(variabel=1, var_std=0.5))
    score_mit, k_mit = bewerte(_row(variabel=1, var_std=0.5, var_chi2=10.0))
    assert score_ohne == pytest.approx(10.0)
    assert score_mit == pytest.approx(15.0)
    assert any(k["name"] == "variabel_signifikant" for k in k_mit)


def test_multifilter_flag_ist_abzug():
    score, komponenten = bewerte(_row(grund="luecke:gaia,multifilter:nur_1_filter"))
    assert score == pytest.approx(GEWICHT_LUECKE["gaia"] - 10.0)
    assert any(k["name"] == "multifilter" for k in komponenten)


def test_annotiere_ergaenzt_schluessel():
    rows = [_row(obj_id="1", grund="luecke:gaia"),
            _row(obj_id="2")]
    out = annotiere(rows)
    assert len(out) == 2
    assert out[0]["evidenz_score"] == GEWICHT_LUECKE["gaia"]
    assert out[0]["evidenz_version"] == EVIDENZ_VERSION
    assert "luecke:gaia" in out[0]["evidenz_details"]
    assert out[1]["evidenz_score"] == 0.0
    # Originalzeilen bleiben unveraendert
    assert "evidenz_score" not in rows[0]


def test_annotiere_mit_db_zeilen(tmp_path):
    """annotiere muss mit sqlite3.Row aus der echten DB funktionieren."""
    db = Datenbank(str(tmp_path / "t.db"))
    db.kandidat_einfuegen_batch([
        ("100", 150.0, 2.0, 18.0, 17.5, 17.3, 0, 3519,
         1, 1, 1, 0, 0, 0, 0, 0, 0, "luecke:gaia", 0.5, 0.2)])
    rows = db.alle_kandidaten()
    db.close()
    out = annotiere(rows)
    assert out[0]["obj_id"] == "100"
    assert out[0]["evidenz_score"] == GEWICHT_LUECKE["gaia"]
    assert out[0]["ra"] == 150.0  # Originalfelder bleiben erhalten
