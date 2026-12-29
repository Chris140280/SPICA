"""Integrationstests fuer bearbeite_kachel mit gemockten Katalog-Clients.

Deckt das Zusammenspiel der neuen Features ab: Gaia-TAP-Upload mit
Fallback und Circuit Breaker, Eigenbewegungs-Korrektur, Artefakt-Flag
bei hellen Nachbarn und die parallelen Referenzabfragen.
"""

import numpy as np
import pytest
import astropy.units as u
from astropy.coordinates import SkyCoord
from astropy.table import Table

from spica.config import SpicaConfig
from spica.crawler import Crawler, STATUS_FERTIG


def _ps1_tabelle():
    """Drei PS1-Objekte: 101 = in Gaia bekannt, 102 = Katalogluecke mit
    hellem Nachbarn, 103 = schneller Wanderer (PM-Test)."""
    n = 3
    return Table({
        "objID": [101, 102, 103],
        "raMean": [10.0, 10.01, 20.0],
        "decMean": [20.0, 20.0, 30.0],
        "nDetections": [5, 5, 5],
        "gMeanPSFMag": [15.0, 18.0, 19.0],
        "rMeanPSFMag": [15.0, 18.0, 19.0],
        "iMeanPSFMag": [15.0, 18.0, 19.0],
        "gMeanPSFMagErr": [0.01] * n,
        "rMeanPSFMagErr": [0.01] * n,
        "iMeanPSFMagErr": [0.01] * n,
        "gMeanKronMag": [15.0, 18.0, 19.0],
        "rMeanKronMag": [15.0, 18.0, 19.0],
        "iMeanKronMag": [15.0, 18.0, 19.0],
        "gMeanKronMagErr": [0.01] * n,
        "rMeanKronMagErr": [0.01] * n,
        "iMeanKronMagErr": [0.01] * n,
    })


def _gaia_tabelle():
    """Gaia-Quellen: Treffer fuer 101, heller Nachbar (30" von 102),
    schneller Wanderer (5" neben 103 bei Gaia-Epoche, propagiert auf
    die PS1-Position)."""
    return Table({
        "ra": [10.0, 10.01, 20.0],
        "dec": [20.0, 20.0 + 30.0 / 3600.0, 30.0 + 5.0 / 3600.0],
        "pmra": [0.0, 0.0, 0.0],
        "pmdec": [0.0, 0.0, 2500.0],  # 2.5"/yr -> in 2 yr genau 5"
        "ref_epoch": [2016.0, 2016.0, 2016.0],
        "phot_g_mean_mag": [15.0, 9.0, 17.0],
        "classprob_dsc_combmod_star": [0.9, 0.99, 0.1],
        "classprob_dsc_combmod_galaxy": [0.05, 0.0, 0.8],
        "classprob_dsc_combmod_quasar": [0.05, 0.01, 0.1],
    })


def _crawler(tmp_path, monkeypatch, **config_ueberschreibungen):
    cfg = SpicaConfig()
    cfg.datenbank_pfad = str(tmp_path / "test.db")
    cfg.anfragen_intervall_sekunden = 0.0
    cfg.pause_sekunden = 0.0
    cfg.nutze_allwise = False
    cfg.nutze_twomass = False
    cfg.nutze_sdss = False
    cfg.nutze_catwise = False
    cfg.nutze_vlass = False
    cfg.nutze_erosita = False
    cfg.nutze_tycho_lokal = False
    for schluessel, wert in config_ueberschreibungen.items():
        setattr(cfg, schluessel, wert)

    crawler = Crawler(cfg)
    # feste Kachelposition (die echten Pixel-Zentren sind uns egal,
    # alle Kataloge sind gemockt)
    monkeypatch.setattr(
        crawler.raster, "kachel_zentrum",
        lambda pid: SkyCoord(ra=10.005 * u.deg, dec=20.0 * u.deg, frame="icrs"))
    monkeypatch.setattr(crawler.panstarrs, "abfrage",
                        lambda coord, radius: _ps1_tabelle())
    monkeypatch.setattr(crawler.simbad, "abfrage",
                        lambda coord, radius: (None, True))
    monkeypatch.setattr(crawler.ned, "abfrage",
                        lambda coord, radius: (None, True))
    # Standard-Gaia-Pfad (TAP-Kegelsuche) und letzter Fallback (astroquery)
    monkeypatch.setattr(crawler.gaia, "abfrage_tap",
                        lambda coord, radius: (_gaia_tabelle(), True, False))
    monkeypatch.setattr(crawler.gaia, "abfrage",
                        lambda coord, radius: (_gaia_tabelle(), True, False))
    return crawler, cfg


def db_aktiv(crawler):
    return crawler.db.alle_kandidaten(nur_aktive=True)


def test_kachel_mit_upload_und_pm_korrektur(tmp_path, monkeypatch):
    crawler, cfg = _crawler(tmp_path, monkeypatch, nutze_gaia_tap_upload=True)
    # Upload "erfolgreich": liefert dieselbe Gaia-Tabelle
    monkeypatch.setattr(crawler.gaia_tap, "abfrage",
                        lambda ra, dec: _gaia_tabelle())
    try:
        status = crawler.bearbeite_kachel(1)
        assert status == STATUS_FERTIG

        aktiv = {row["obj_id"]: row for row in db_aktiv(crawler)}
        # 101: in Gaia bekannt -> kein Kandidat
        assert "101" not in aktiv
        # 103: Wanderer wird durch PM-Korrektur getroffen -> kein Kandidat
        assert "103" not in aktiv
        # 102: Katalogluecke + heller Nachbar -> Kandidat mit beiden Flags
        assert "102" in aktiv
        grund = aktiv["102"]["grund"]
        assert "luecke:gaia" in grund
        assert "artefakt:heller_nachbar" in grund
    finally:
        crawler.db.close()


def test_ohne_pm_korrektur_wird_wanderer_zum_kandidaten(tmp_path, monkeypatch):
    crawler, cfg = _crawler(tmp_path, monkeypatch,
                            eigenbewegung_korrektur=False,
                            nutze_gaia_tap_upload=True)
    monkeypatch.setattr(crawler.gaia_tap, "abfrage",
                        lambda ra, dec: _gaia_tabelle())
    try:
        crawler.bearbeite_kachel(1)
        aktiv = {row["obj_id"]: row for row in db_aktiv(crawler)}
        # ohne Korrektur steht der Wanderer 5" neben seiner Gaia-Position
        # -> Scheinkandidat "luecke:gaia"
        assert "103" in aktiv
        assert "luecke:gaia" in aktiv["103"]["grund"]
    finally:
        crawler.db.close()


def test_upload_fehlschlag_faellt_auf_tap_kegelsuche_zurueck(tmp_path, monkeypatch):
    crawler, cfg = _crawler(tmp_path, monkeypatch, nutze_gaia_tap_upload=True)

    def upload_faellt_aus(ra, dec):
        raise ConnectionError("Gaia TAP down")

    monkeypatch.setattr(crawler.gaia_tap, "abfrage", upload_faellt_aus)
    try:
        status = crawler.bearbeite_kachel(1)
        assert status == STATUS_FERTIG
        aktiv = {row["obj_id"] for row in db_aktiv(crawler)}
        assert aktiv == {"102"}  # wie im Upload-Fall (PM-Korrektur aktiv)
        assert crawler._gaia_upload_fehlschlaege == 1
    finally:
        crawler.db.close()


def test_tap_kegelsuche_fehlschlag_faellt_auf_astroquery_zurueck(
        tmp_path, monkeypatch):
    crawler, cfg = _crawler(tmp_path, monkeypatch)
    monkeypatch.setattr(crawler.gaia, "abfrage_tap",
                        lambda coord, radius: (None, False, False))
    try:
        status = crawler.bearbeite_kachel(1)
        assert status == STATUS_FERTIG
        aktiv = {row["obj_id"] for row in db_aktiv(crawler)}
        assert aktiv == {"102"}
    finally:
        crawler.db.close()


def test_circuit_breaker_deaktiviert_upload_nach_drei_fehlschlaegen(
        tmp_path, monkeypatch):
    crawler, cfg = _crawler(tmp_path, monkeypatch, nutze_gaia_tap_upload=True)
    versuche = []

    def upload_faellt_aus(ra, dec):
        versuche.append(1)
        raise ConnectionError("down")

    monkeypatch.setattr(crawler.gaia_tap, "abfrage", upload_faellt_aus)
    try:
        for pid in (1, 2, 3, 4):
            crawler.bearbeite_kachel(pid)
        # nach 3 Fehlschlaegen wird nicht mehr versucht
        assert len(versuche) == 3
        assert crawler._gaia_upload_aktiv is False
    finally:
        crawler.db.close()


def test_heller_nachbar_flag_nur_im_radius(tmp_path, monkeypatch):
    crawler, cfg = _crawler(tmp_path, monkeypatch,
                            heller_nachbar_radius_arcsec=10.0)
    try:
        crawler.bearbeite_kachel(1)
        aktiv = {row["obj_id"]: row for row in db_aktiv(crawler)}
        # heller Stern steht 30" weg -> ausserhalb 10" Radius: kein Flag
        assert "102" in aktiv
        assert "artefakt:heller_nachbar" not in aktiv["102"]["grund"]
    finally:
        crawler.db.close()