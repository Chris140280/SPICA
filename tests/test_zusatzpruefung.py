"""Tests fuer die Zusatzpruefungen (PS1-Qualitaetsflags, Multi-Filter)."""

import numpy as np
import pytest
from astropy.table import Table

from spica.config import SpicaConfig
from spica.crawler import Crawler
from spica.db import Datenbank


@pytest.fixture
def db(tmp_path):
    d = Datenbank(str(tmp_path / "test.db"))
    yield d
    d.close()


def _eintrag(obj_id="100"):
    return (obj_id, 150.0, 2.0, 18.0, 17.5, 17.3, 0, 3519,
            1, 1, 1, 0, 0, 0, 0, 0, 0, "luecke:gaia", 0.5, 0.2)


def test_zusatzfelder_setzen_und_lesen(db):
    db.kandidat_einfuegen_batch([_eintrag()])
    db.kandidat_zusatz_setzen("100", ps1_infoflag=4, n_filter=3)
    row = db.kandidat_nach_id(
        db.conn.execute("SELECT id FROM kandidaten").fetchone()["id"])
    assert row["ps1_infoflag"] == 4
    assert row["n_filter"] == 3


def test_zusatzfelder_unbekannte_felder_ignoriert(db):
    db.kandidat_einfuegen_batch([_eintrag()])
    db.kandidat_zusatz_setzen("100", gibts_nicht=1)  # kein Fehler, kein SQL
    db.kandidat_zusatz_setzen("100", n_filter=2)
    row = db.kandidat_nach_id(
        db.conn.execute("SELECT id FROM kandidaten").fetchone()["id"])
    assert row["n_filter"] == 2


def test_grund_vermerken_haengt_an(db):
    db.kandidat_einfuegen_batch([_eintrag()])
    db.grund_vermerken("100", "multifilter:nur_1_filter")
    row = db.kandidat_nach_id(
        db.conn.execute("SELECT id FROM kandidaten").fetchone()["id"])
    assert row["grund"] == "luecke:gaia,multifilter:nur_1_filter"
    # Bei leerem grund steht der Text allein
    db.kandidat_einfuegen_batch([_eintrag("101")])
    db.conn.execute("UPDATE kandidaten SET grund='' WHERE obj_id='101'")
    db.grund_vermerken("101", "x")
    row2 = db.kandidat_nach_id(
        db.conn.execute("SELECT id FROM kandidaten WHERE obj_id='101'").fetchone()["id"])
    assert row2["grund"] == "x"


def test_verwerfen_nach_obj_id(db):
    db.kandidat_einfuegen_batch([_eintrag()])
    db.verwerfen_nach_obj_id("100", "multifilter:nur_1_filter")
    row = db.kandidat_nach_id(
        db.conn.execute("SELECT id FROM kandidaten").fetchone()["id"])
    assert row["verworfen"] == 1
    assert row["verworfen_grund"] == "multifilter:nur_1_filter"


def test_filter_anzahl():
    assert Crawler._filter_anzahl(None) == 0
    assert Crawler._filter_anzahl(Table({"filterID": []})) == 0
    t = Table({"filterID": [1, 2, 2, 3, np.nan]})
    assert Crawler._filter_anzahl(t) == 3
    assert Crawler._filter_anzahl(Table({"other": [1, 2]})) == 0


class _FakePanstarrs:
    """Liefert pro Objekt eine Detection-Tabelle mit genau einem Filter."""

    def detektionen_fuer_obj(self, obj_id, coord):
        return Table({"filterID": [2, 2, 2]})


def _crawler_mit(db, cfg, panstarrs):
    """Crawler ohne __init__ (keine Netz-Clients) fuer den Methodentest."""
    c = Crawler.__new__(Crawler)
    c.db = db
    c.config = cfg
    c.panstarrs = panstarrs
    c._anfrage = lambda fn, *a, **k: fn(*a, **k)  # Rate-Limit umgehen
    return c


def test_zusatzpruefung_infoflag_und_multifilter(db):
    db.kandidat_einfuegen_batch([_eintrag("100"), _eintrag("101")])
    cfg = SpicaConfig(ps1_infoflag_aktiv=True, multifilter_min_bander=2)
    c = _crawler_mit(db, cfg, _FakePanstarrs())
    kandidaten = Table({"objInfoFlag": [4, 0]})
    c._zusatzpruefung(kandidaten, ["100", "101"],
                      np.array([150.0, 151.0]), np.array([2.0, 2.0]), cfg)
    row = db.kandidat_nach_id(
        db.conn.execute("SELECT id FROM kandidaten WHERE obj_id='100'").fetchone()["id"])
    assert row["ps1_infoflag"] == 4
    assert row["n_filter"] == 1  # Fake liefert nur Filter 2
    assert "multifilter:nur_1_filter" in row["grund"]
    assert row["verworfen"] == 0  # ohne hart_verwerfen nur Flag


def test_zusatzpruefung_hart_verwerfen(db):
    db.kandidat_einfuegen_batch([_eintrag("100")])
    cfg = SpicaConfig(multifilter_min_bander=2, multifilter_hart_verwerfen=True)
    c = _crawler_mit(db, cfg, _FakePanstarrs())
    kandidaten = Table({"objInfoFlag": [0]})
    c._zusatzpruefung(kandidaten, ["100"],
                      np.array([150.0]), np.array([2.0]), cfg)
    row = db.kandidat_nach_id(
        db.conn.execute("SELECT id FROM kandidaten").fetchone()["id"])
    assert row["verworfen"] == 1
    assert row["verworfen_grund"] == "multifilter:nur_1_filter"


def test_zusatzpruefung_default_tut_nichts(db):
    """Default-Config: keine Aenderungen an den Kandidaten."""
    db.kandidat_einfuegen_batch([_eintrag("100")])
    cfg = SpicaConfig()
    c = _crawler_mit(db, cfg, _FakePanstarrs())
    kandidaten = Table({"objInfoFlag": [4]})
    c._zusatzpruefung(kandidaten, ["100"],
                      np.array([150.0]), np.array([2.0]), cfg)
    row = db.kandidat_nach_id(
        db.conn.execute("SELECT id FROM kandidaten").fetchone()["id"])
    assert row["ps1_infoflag"] is None
    assert row["n_filter"] is None
    assert row["grund"] == "luecke:gaia"
