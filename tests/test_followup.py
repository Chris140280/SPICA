"""Tests fuer das Follow-up-Paket (followup.py)."""

import csv
from pathlib import Path

import pytest

from spica.config import SpicaConfig
from spica.db import Datenbank
from spica.followup import followup_paket, sichtfenster


@pytest.fixture
def db(tmp_path):
    d = Datenbank(str(tmp_path / "test.db"))
    yield d
    d.close()


def _eintrag(obj_id, grund=""):
    return (obj_id, 150.0, 2.0, 18.0, 17.5, 17.3, 0, 3519,
            1, 1, 1, 0, 0, 0, 0, 0, 0, grund, 0.5, 0.2)


def test_sichtfenster_zirkumpolar_nahe_zenit():
    """Objekt auf der geographicchen Breite des Observatoriums kulminiert
    nahe dem Zenit."""
    cfg = SpicaConfig()
    fenster = sichtfenster(150.0, cfg.observatorium_lat, cfg,
                           datum="2026-12-30")
    assert fenster["max_alt_grad"] > 80.0
    assert fenster["stunden_ueber_mindesthoehe"] > 0
    assert 0.0 <= fenster["mond_abstand_grad"] <= 180.0
    assert fenster["beste_zeit_utc"]


def test_sichtfenster_unsichtbares_objekt():
    """Weit suedliches Objekt geht am Nord-Observatorium nie auf."""
    cfg = SpicaConfig()
    fenster = sichtfenster(150.0, -60.0, cfg, datum="2026-12-30")
    # max. Hoehe = 90 - |47.7 - (-60)| = -17.7 Grad -> nie ueber Horizont
    assert fenster["max_alt_grad"] < 0.0
    assert fenster["stunden_ueber_mindesthoehe"] == 0


def test_sichtfenster_datum_als_time_und_string():
    from astropy.time import Time
    cfg = SpicaConfig()
    a = sichtfenster(150.0, 20.0, cfg, datum="2026-06-15")
    b = sichtfenster(150.0, 20.0, cfg, datum=Time("2026-06-15", scale="utc"))
    assert a["max_alt_grad"] == pytest.approx(b["max_alt_grad"])


def test_followup_paket_sortierung_und_dateien(db, tmp_path):
    db.kandidat_einfuegen_batch([_eintrag("100", grund=""),
                                 _eintrag("101", grund="luecke:gaia")])
    ordner = tmp_path / "paket"
    ergebnis = followup_paket(db, SpicaConfig(), ordner,
                              datum="2026-12-30")
    assert ergebnis["n"] == 2
    assert Path(ergebnis["csv"]).exists()
    assert Path(ergebnis["html"]).exists()
    assert (ordner / "findingcharts").is_dir()
    # Sortierung: hoeherer Evidenz-Score zuerst (101 hat luecke:gaia)
    with open(ergebnis["csv"], newline="", encoding="utf-8") as f:
        zeilen = list(csv.DictReader(f))
    assert zeilen[0]["obj_id"] == "101"
    assert float(zeilen[0]["evidenz_score"]) > float(zeilen[1]["evidenz_score"])
    assert "max_alt_grad" in zeilen[0]
    html_text = Path(ergebnis["html"]).read_text(encoding="utf-8")
    assert "Follow-up-Paket" in html_text
    assert "101" in html_text


def test_followup_paket_limit(db, tmp_path):
    db.kandidat_einfuegen_batch([_eintrag(str(i)) for i in range(5)])
    ergebnis = followup_paket(db, SpicaConfig(), tmp_path / "p", limit=3,
                              datum="2026-12-30")
    assert ergebnis["n"] == 3


def test_followup_paket_kopiert_finding_charts(db, tmp_path):
    db.kandidat_einfuegen_batch([_eintrag("100", grund="luecke:gaia")])
    kid = db.conn.execute("SELECT id FROM kandidaten").fetchone()["id"]
    cutout = tmp_path / "cutout.png"
    cutout.write_bytes(b"\x89PNG(fake)")
    db.setze_cutout_pfad(kid, str(cutout))
    ordner = tmp_path / "paket"
    ergebnis = followup_paket(db, SpicaConfig(), ordner, datum="2026-12-30")
    chart = ordner / "findingcharts" / "100.png"
    assert chart.exists()
    assert chart.read_bytes() == cutout.read_bytes()
    with open(ergebnis["csv"], newline="", encoding="utf-8") as f:
        zeilen = list(csv.DictReader(f))
    assert zeilen[0]["finding_chart"].endswith("100.png")


def test_followup_paket_leere_datenbank(db, tmp_path):
    ergebnis = followup_paket(db, SpicaConfig(), tmp_path / "p",
                              datum="2026-12-30")
    assert ergebnis["n"] == 0
    assert Path(ergebnis["csv"]).exists()
