"""Tests fuer die Validierung gegen den annotierten Referenzdatensatz."""

import csv

import numpy as np
import pytest

from spica.config import SpicaConfig
from spica.db import Datenbank
from spica.validierung import (referenzdatensatz, bewertungs_paare, roc_auc,
                               metriken, validierung_bericht, referenz_csv)


@pytest.fixture
def db(tmp_path):
    d = Datenbank(str(tmp_path / "test.db"))
    yield d
    d.close()


def _eintrag(obj_id="100", grund=""):
    """20-Feld-Tupel wie von kandidat_einfuegen_batch erwartet."""
    return (obj_id, 150.0, 2.0, 18.0, 17.5, 17.3, 0, 3519,
            0, 0, 0, 0, 0, 0, 0, 0, 0, grund, 0.5, 0.2)


# --- ROC-AUC -----------------------------------------------------------------

def test_auc_perfekte_trennung():
    paare = [(80.0, True), (90.0, True), (10.0, False), (20.0, False)]
    assert roc_auc(paare) == pytest.approx(1.0)


def test_auc_umgekehrt():
    paare = [(10.0, True), (20.0, True), (80.0, False), (90.0, False)]
    assert roc_auc(paare) == pytest.approx(0.0)


def test_auc_bekanntes_beispiel():
    """Scores 0.6(F), 0.7(T), 0.8(F), 0.9(T): U = 3 von 4 -> AUC 0.75."""
    paare = [(0.9, True), (0.8, False), (0.7, True), (0.6, False)]
    assert roc_auc(paare) == pytest.approx(0.75)


def test_auc_bindungen():
    """Gleiche Scores bei positiven und negativen: AUC = 0.5."""
    paare = [(0.5, True), (0.5, False)]
    assert roc_auc(paare) == pytest.approx(0.5)


def test_auc_eine_klasse_fehlt():
    assert np.isnan(roc_auc([(0.9, True), (0.8, True)]))
    assert np.isnan(roc_auc([]))


# --- Metriken ----------------------------------------------------------------

def test_metriken_konfusionsmatrix():
    paare = [(80.0, True), (30.0, True), (70.0, False), (20.0, False)]
    m = metriken(paare, schwelle=50.0)
    assert (m["tp"], m["fn"], m["fp"], m["tn"]) == (1, 1, 1, 1)
    assert m["sensitivitaet"] == pytest.approx(0.5)
    assert m["spezifizitaet"] == pytest.approx(0.5)
    assert m["precision"] == pytest.approx(0.5)
    assert m["f1"] == pytest.approx(0.5)
    assert m["n_positiv"] == 2 and m["n_negativ"] == 2


def test_metriken_leer():
    m = metriken([], schwelle=50.0)
    assert m["n_gesamt"] == 0
    assert np.isnan(m["sensitivitaet"])
    assert np.isnan(m["roc_auc"])


def test_metriken_perfekt():
    paare = [(90.0, True), (80.0, True), (10.0, False), (20.0, False)]
    m = metriken(paare, schwelle=50.0)
    assert m["sensitivitaet"] == pytest.approx(1.0)
    assert m["spezifizitaet"] == pytest.approx(1.0)
    assert m["f1"] == pytest.approx(1.0)
    assert m["roc_auc"] == pytest.approx(1.0)


# --- DB-Integration ------------------------------------------------------------

def test_referenzdatensatz_nur_annotierte(db):
    db.kandidat_einfuegen_batch([_eintrag("100"), _eintrag("101"),
                                 _eintrag("102")])
    ids = {r["obj_id"]: r["id"] for r in db.conn.execute(
        "SELECT id, obj_id FROM kandidaten")}
    db.review_setzen(ids["100"], "interessant", pruefer="test")
    db.review_setzen(ids["101"], "verworfen", pruefer="test")
    # 102 bleibt 'offen' und darf nicht im Referenzdatensatz auftauchen
    rows = referenzdatensatz(db)
    assert {r["obj_id"] for r in rows} == {"100", "101"}


def test_bewertungs_paare_labels(db):
    db.kandidat_einfuegen_batch([
        _eintrag("100", grund="luecke:gaia"),
        _eintrag("101", grund=""),
    ])
    ids = {r["obj_id"]: r["id"] for r in db.conn.execute(
        "SELECT id, obj_id FROM kandidaten")}
    db.review_setzen(ids["100"], "interessant")
    db.review_setzen(ids["101"], "verworfen")
    cfg = SpicaConfig()
    paare = bewertungs_paare(referenzdatensatz(db), cfg)
    assert len(paare) == 2
    labels = {pos for _, pos in paare}
    assert labels == {True, False}
    # Der Kandidat mit Katalogluecke muss hoeher scoren als der ohne Grund
    scores = sorted(paare, key=lambda t: t[0])
    assert scores[0][1] is False and scores[1][1] is True


def test_validierung_bericht_ueber_db(db):
    db.kandidat_einfuegen_batch([
        _eintrag("100", grund="luecke:gaia"),
        _eintrag("101", grund=""),
        _eintrag("102", grund=""),
    ])
    ids = {r["obj_id"]: r["id"] for r in db.conn.execute(
        "SELECT id, obj_id FROM kandidaten")}
    db.review_setzen(ids["100"], "interessant")
    db.review_setzen(ids["101"], "verworfen")
    db.review_setzen(ids["102"], "verworfen")
    cfg = SpicaConfig()
    bericht = validierung_bericht(db, cfg, schwelle=25.0)
    assert bericht["n_gesamt"] == 3
    assert bericht["n_positiv"] == 1
    assert bericht["n_negativ"] == 2
    assert bericht["tp"] == 1  # luecke:gaia scored 25 >= Schwelle 25
    assert 0.0 <= bericht["roc_auc"] <= 1.0


def test_validierung_bericht_ohne_labels(db):
    cfg = SpicaConfig()
    bericht = validierung_bericht(db, cfg)
    assert bericht["n_gesamt"] == 0
    assert np.isnan(bericht["roc_auc"])


def test_referenz_csv_export(db, tmp_path):
    db.kandidat_einfuegen_batch([_eintrag("100", grund="luecke:gaia")])
    kid = db.conn.execute(
        "SELECT id FROM kandidaten WHERE obj_id='100'").fetchone()["id"]
    db.review_setzen(kid, "interessant")
    cfg = SpicaConfig()
    pfad = referenz_csv(referenzdatensatz(db), tmp_path / "ref.csv", cfg)
    with open(pfad, newline="", encoding="utf-8") as f:
        zeilen = list(csv.reader(f))
    assert zeilen[0][0] == "obj_id"
    assert "evidenz_score" in zeilen[0]
    assert len(zeilen) == 2  # Kopf + eine Datenzeile
    assert zeilen[1][0] == "100"
    assert zeilen[1][zeilen[0].index("mensch_status")] == "interessant"
