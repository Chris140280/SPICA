"""Tests fuer das Review-Protokoll (review.py + db-Audit-Trail)."""

import pytest

from spica.db import Datenbank
from spica.review import CHECKLISTE, checkliste_parsen, cohens_kappa


@pytest.fixture
def db(tmp_path):
    d = Datenbank(str(tmp_path / "test.db"))
    yield d
    d.close()


def _eintrag(obj_id="100"):
    return (obj_id, 150.0, 2.0, 18.0, 17.5, 17.3, 0, 3519,
            1, 1, 1, 0, 0, 0, 0, 0, 0, "luecke:gaia", 0.5, 0.2)


def _kid(db, obj_id="100"):
    return db.conn.execute(
        "SELECT id FROM kandidaten WHERE obj_id = ?", (obj_id,)).fetchone()["id"]


# --- Cohen's Kappa ---------------------------------------------------------

def test_kappa_perfekte_uebereinstimmung():
    paare = [("interessant", "interessant"), ("verworfen", "verworfen")]
    assert cohens_kappa(paare) == pytest.approx(1.0)


def test_kappa_zufallsniveau():
    """Kreuztabelle 2x2 gleichverteilt: po = pe = 0.5 -> kappa = 0."""
    paare = [("interessant", "interessant"), ("interessant", "verworfen"),
             ("verworfen", "interessant"), ("verworfen", "verworfen")]
    assert cohens_kappa(paare) == pytest.approx(0.0)


def test_kappa_negativ_bei_systematischer_abweichung():
    paare = [("interessant", "verworfen"), ("verworfen", "interessant")]
    assert cohens_kappa(paare) == pytest.approx(-1.0)


def test_kappa_undefiniert():
    import math
    assert math.isnan(cohens_kappa([]))
    # Alle Urteile in einer Kategorie -> pe = 1 -> nan
    assert math.isnan(cohens_kappa([("offen", "offen"), ("offen", "offen")]))


def test_kappa_ignoriert_leere_status():
    # Leere Status werden verworfen; uebrig bleiben zwei Kategorien mit
    # vollstaendiger Uebereinstimmung -> kappa = 1
    paare = [("", "interessant"), ("interessant", "interessant"),
             ("verworfen", "verworfen")]
    assert cohens_kappa(paare) == pytest.approx(1.0)


# --- Checklisten-Parsing ----------------------------------------------------

def test_checkliste_parsen():
    assert checkliste_parsen('["a", "b"]') == {"a", "b"}
    assert checkliste_parsen("") == set()
    assert checkliste_parsen(None) == set()
    assert checkliste_parsen("kaputt{") == set()
    assert checkliste_parsen('{"kein": "liste"}') == set()


def test_checkliste_definition_konsistent():
    ids = [cid for cid, _ in CHECKLISTE]
    assert len(ids) == len(set(ids))  # keine doppelten IDs
    assert all(text for _, text in CHECKLISTE)


# --- DB: Audit-Trail, Checkliste, Zweitpruefung -----------------------------

def test_review_setzen_schreibt_audit_log(db):
    db.kandidat_einfuegen_batch([_eintrag()])
    kid = _kid(db)
    db.review_setzen(kid, "interessant", notiz="spannend", pruefer="Alice")
    db.review_setzen(kid, "verworfen", pruefer="Bob")
    eintraege = db.review_log_eintraege(kid)
    assert len(eintraege) == 2
    # neueste zuerst
    assert eintraege[0]["status_nachher"] == "verworfen"
    assert eintraege[0]["status_vorher"] == "interessant"
    assert eintraege[0]["pruefer"] == "Bob"
    assert eintraege[1]["notiz"] == "spannend"
    assert eintraege[1]["status_vorher"] == "offen"


def test_review_log_filter_und_limit(db):
    db.kandidat_einfuegen_batch([_eintrag("100"), _eintrag("101")])
    db.review_setzen(_kid(db, "100"), "interessant")
    db.review_setzen(_kid(db, "101"), "verworfen")
    assert len(db.review_log_eintraege()) == 2
    assert len(db.review_log_eintraege(_kid(db, "100"))) == 1
    assert len(db.review_log_eintraege(limit=1)) == 1


def test_checkliste_roundtrip(db):
    db.kandidat_einfuegen_batch([_eintrag()])
    kid = _kid(db)
    db.checkliste_setzen(kid, ["artefakt_bleeding", "astro_farben"])
    row = db.kandidat_nach_id(kid)
    assert checkliste_parsen(row["checkliste"]) == {"artefakt_bleeding",
                                                    "astro_farben"}
    # Log-Eintrag vorhanden
    aktionen = [e["aktion"] for e in db.review_log_eintraege(kid)]
    assert "checkliste" in aktionen


def test_zweit_review_und_vergleiche(db):
    db.kandidat_einfuegen_batch([_eintrag("100"), _eintrag("101")])
    db.review_setzen(_kid(db, "100"), "interessant")
    db.review_setzen(_kid(db, "101"), "verworfen")
    db.zweit_review_setzen(_kid(db, "100"), "interessant", "Carol")
    db.zweit_review_setzen(_kid(db, "101"), "interessant", "Carol")
    row = db.kandidat_nach_id(_kid(db, "100"))
    assert row["zweit_status"] == "interessant"
    assert row["zweit_pruefer"] == "Carol"
    assert row["zweit_zeitpunkt"]
    paare = db.zweit_vergleiche()
    assert len(paare) == 2
    # Erst: interessant/verworfen, Zweit: interessant/interessant
    kappa = cohens_kappa(paare)
    assert -1.0 <= kappa <= 1.0
    aktionen = [e["aktion"] for e in db.review_log_eintraege(_kid(db, "100"))]
    assert "zweitreview" in aktionen


def test_zweit_review_ungueltiger_status(db):
    db.kandidat_einfuegen_batch([_eintrag()])
    with pytest.raises(ValueError):
        db.zweit_review_setzen(_kid(db), "unsinn", "Dave")
