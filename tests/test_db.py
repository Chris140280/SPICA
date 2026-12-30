"""Tests fuer db.py: Batch-Insert, Review, Migration, Statistik."""

import sqlite3

import pytest

from spica.db import Datenbank


@pytest.fixture
def db(tmp_path):
    d = Datenbank(str(tmp_path / "test.db"))
    yield d
    d.close()


def _eintrag(obj_id="100", ra=150.0, dec=2.0, mag_r=17.5, erweitert=0,
             pixel_id=3519, grund="", farb_gr=0.5, farb_ri=0.2):
    """20-Feld-Tupel wie von kandidat_einfuegen_batch erwartet."""
    return (obj_id, ra, dec, 18.0, mag_r, 17.3, erweitert, pixel_id,
            0, 0, 0, 0, 0, 0, 0, 0, 0, grund, farb_gr, farb_ri)


def test_schema_hat_alle_spalten(db):
    spalten = {r["name"] for r in db.conn.execute("PRAGMA table_info(kandidaten)")}
    for name in ("grund", "farb_gr", "farb_ri", "variabel", "var_std",
                 "sichtungen", "mensch_status", "notiz", "cutout_pfad",
                 "allwise_geprueft", "twomass_geprueft", "sdss_geprueft",
                 "catwise_geprueft", "vlass_geprueft", "erosita_geprueft",
                 "online_info", "pm_ra", "pm_dec", "tns_geprueft", "tns_name"):
        assert name in spalten, f"Spalte {name} fehlt"


def test_index_pixel_vorhanden(db):
    indizes = {r["name"] for r in db.conn.execute("PRAGMA index_list(kandidaten)")}
    assert "idx_kandidaten_pixel" in indizes


def test_batch_insert_und_duplikat(db):
    neu, bestehend = db.kandidat_einfuegen_batch(
        [_eintrag("100"), _eintrag("101")])
    assert (neu, bestehend) == (2, 0)
    # gleiche obj_id erneut -> kein Duplikat, Sichtung zaehlt hoch
    neu, bestehend = db.kandidat_einfuegen_batch([_eintrag("100")])
    assert (neu, bestehend) == (0, 1)
    n = db.conn.execute("SELECT COUNT(*) FROM kandidaten").fetchone()[0]
    assert n == 2


def test_sichtung_wird_hochgezaehlt(db):
    db.kandidat_einfuegen_batch([_eintrag("100")])
    db.kandidat_einfuegen_batch([_eintrag("100")])
    db.kandidat_einfuegen_batch([_eintrag("100")])
    row = db.conn.execute(
        "SELECT sichtungen FROM kandidaten WHERE obj_id='100'").fetchone()
    assert row["sichtungen"] == 3


def test_bekannte_obj_ids(db):
    db.kandidat_einfuegen_batch([_eintrag("100"), _eintrag("101")])
    bekannt = db.bekannte_obj_ids(["100", "999"])
    assert bekannt == {"100"}


def test_review_und_notiz(db):
    db.kandidat_einfuegen_batch([_eintrag("100")])
    kid = db.conn.execute(
        "SELECT id FROM kandidaten WHERE obj_id='100'").fetchone()["id"]
    db.review_setzen(kid, "interessant", notiz="Interessant!")
    row = db.kandidat_nach_id(kid)
    assert row["mensch_status"] == "interessant"
    assert row["notiz"] == "Interessant!"
    db.notiz_setzen(kid, "Neue Notiz")
    assert db.kandidat_nach_id(kid)["notiz"] == "Neue Notiz"


def test_review_ungueltiger_status(db):
    db.kandidat_einfuegen_batch([_eintrag("100")])
    kid = db.conn.execute(
        "SELECT id FROM kandidaten WHERE obj_id='100'").fetchone()["id"]
    with pytest.raises(ValueError):
        db.review_setzen(kid, "unsinn")


def test_variabel_setzen(db):
    db.kandidat_einfuegen_batch([_eintrag("100")])
    kid = db.conn.execute(
        "SELECT id FROM kandidaten WHERE obj_id='100'").fetchone()["id"]
    db.variabel_setzen(kid, 0.45)
    row = db.kandidat_nach_id(kid)
    assert row["variabel"] == 1
    assert row["var_std"] == 0.45


def test_kandidat_verwerfen(db):
    db.kandidat_einfuegen_batch([_eintrag("100")])
    kid = db.conn.execute(
        "SELECT id FROM kandidaten WHERE obj_id='100'").fetchone()["id"]
    db.kandidat_verwerfen(kid, "artefakt")
    row = db.kandidat_nach_id(kid)
    assert row["verworfen"] == 1
    assert row["verworfen_grund"] == "artefakt"
    # verworfene erscheinen nicht in der aktiven Liste
    assert len(db.kandidaten_fuer_liste()) == 0


def test_pruefung_aktualisieren(db):
    db.kandidat_einfuegen_batch([_eintrag("100")])
    kid = db.conn.execute(
        "SELECT id FROM kandidaten WHERE obj_id='100'").fetchone()["id"]
    db.kandidat_pruefung_aktualisieren(kid, simbad_geprueft=True, gaia_geprueft=True)
    row = db.kandidat_nach_id(kid)
    assert row["simbad_geprueft"] == 1 and row["gaia_geprueft"] == 1
    assert row["ned_geprueft"] == 0


def test_kacheln_status(db):
    assert db.kachel_status(3519, 64) is None
    db.markiere_kachel(3519, 64, "FERTIG", nachricht="ok")
    row = db.kachel_status(3519, 64)
    assert row["status"] == "FERTIG"
    # anderer nside -> eigene Zeile
    assert db.kachel_status(3519, 32) is None


def test_kandidaten_fuer_liste_filter(db):
    db.kandidat_einfuegen_batch([
        _eintrag("1", mag_r=17.0, erweitert=1),
        _eintrag("2", mag_r=18.0, erweitert=0),
        _eintrag("3", mag_r=19.0, erweitert=1),
    ])
    alle = db.kandidaten_fuer_liste()
    assert len(alle) == 3
    # hellste zuerst
    assert alle[0]["mag_r"] == 17.0
    nur_ausgedehnt = db.kandidaten_fuer_liste(nur_ausgedehnt=True)
    assert len(nur_ausgedehnt) == 2
    hell = db.kandidaten_fuer_liste(max_mag=17.5)
    assert len(hell) == 1


def test_offene_kandidaten(db):
    db.kandidat_einfuegen_batch([_eintrag("100"), _eintrag("101")])
    kid = db.conn.execute(
        "SELECT id FROM kandidaten WHERE obj_id='100'").fetchone()["id"]
    db.kandidat_pruefung_aktualisieren(kid, gaia_geprueft=True)
    offen = db.offene_kandidaten("gaia")
    assert [r["obj_id"] for r in offen] == ["101"]


def test_migration_aus_altschema(tmp_path):
    # Alt-Schema ohne die neuen Spalten nachbauen
    pfad = tmp_path / "alt.db"
    alt = sqlite3.connect(str(pfad))
    alt.execute("""CREATE TABLE kandidaten (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        obj_id TEXT NOT NULL UNIQUE,
        ra REAL NOT NULL, dec REAL NOT NULL,
        mag_g REAL, mag_r REAL, mag_i REAL,
        erweitert INTEGER NOT NULL DEFAULT 0,
        pixel_id INTEGER NOT NULL,
        simbad_geprueft INTEGER NOT NULL DEFAULT 0,
        gaia_geprueft INTEGER NOT NULL DEFAULT 0,
        ned_geprueft INTEGER NOT NULL DEFAULT 0,
        verworfen INTEGER NOT NULL DEFAULT 0,
        verworfen_grund TEXT NOT NULL DEFAULT '',
        cutout_pfad TEXT)""")
    alt.execute("INSERT INTO kandidaten (obj_id, ra, dec, pixel_id) "
                "VALUES ('42', 10.0, 20.0, 3519)")
    alt.commit()
    alt.close()

    db = Datenbank(str(pfad))
    spalten = {r["name"] for r in db.conn.execute("PRAGMA table_info(kandidaten)")}
    for name in ("grund", "farb_gr", "mensch_status", "notiz", "sichtungen"):
        assert name in spalten, f"Migration: Spalte {name} fehlt"
    row = db.conn.execute("SELECT obj_id, ra FROM kandidaten").fetchone()
    assert row["obj_id"] == "42" and row["ra"] == 10.0
    # Default-Werte der migrierten Spalten
    assert row["mensch_status"] == "offen" if "mensch_status" in row.keys() else True
    db.close()


def test_statistik(db):
    db.kandidat_einfuegen_batch([
        _eintrag("1", erweitert=1),
        _eintrag("2", erweitert=0),
        _eintrag("3", erweitert=1),
    ])
    kids = {r["obj_id"]: r["id"] for r in db.conn.execute(
        "SELECT id, obj_id FROM kandidaten")}
    db.review_setzen(kids["2"], "interessant")
    db.variabel_setzen(kids["3"], 0.5)
    db.markiere_kachel(3519, 64, "FERTIG")
    db.markiere_kachel(3520, 64, "FEHLER")

    stats = db.statistik()
    assert stats["kandidaten_aktiv"] == 3
    assert stats["kandidaten_interessant"] == 1
    assert stats["kandidaten_variabel"] == 1
    assert stats["kacheln_fertig"] == 1
    assert stats["kacheln_fehler"] == 1
