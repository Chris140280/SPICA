"""Tests fuer Gaia-TAP-Upload, pro-Host-Rate-Limit und Crawler-Erweiterungen."""

import time

import numpy as np
import pytest
import astropy.units as u
from astropy.coordinates import SkyCoord
from astropy.table import Table

from spica.config import SpicaConfig
from spica.ratelimit import RateLimiter, RateLimiterPool
from spica.tapmatch import GaiaTapUpload
from spica.crawler import Crawler, STATUS_UEBERSPRUNGEN
from spica.db import Datenbank


# --- Gaia TAP-Upload ----------------------------------------------------------

def test_suchradius_deckt_alle_matchradien_ab():
    cfg = SpicaConfig()
    cfg.match_radius_arcsec = 3.0
    cfg.konflikt_suchradius_arcsec = 8.0
    cfg.heller_nachbar_radius_arcsec = 45.0
    upload = GaiaTapUpload(cfg)
    # groesster Radius (45") + PM-Reserve (10") = 55"
    assert upload.suchradius_deg() == pytest.approx(55.0 / 3600.0)


def test_suchradius_ohne_artefakt_filter():
    cfg = SpicaConfig()
    cfg.heller_nachbar_aktiv = False
    cfg.konflikt_suchradius_arcsec = 8.0
    upload = GaiaTapUpload(cfg)
    assert upload.suchradius_deg() == pytest.approx(18.0 / 3600.0)


def test_abfrage_nutzt_upload_und_liefert_tabelle(monkeypatch):
    cfg = SpicaConfig()
    upload = GaiaTapUpload(cfg)

    class FakeErgebnis:
        def to_table(self):
            return Table({"recno": [0], "ra": [10.0], "dec": [20.0],
                          "phot_g_mean_mag": [12.0]})

    aufrufe = {}

    def fake_execute(query, uploads):
        aufrufe["query"] = query
        aufrufe["uploads"] = uploads
        return FakeErgebnis()

    monkeypatch.setattr(upload, "_execute", fake_execute)
    tab = upload.abfrage([10.0, 11.0], [20.0, 21.0])
    assert len(tab) == 1
    assert "TAP_UPLOAD.ps1" in aufrufe["query"]
    assert "gaiadr3.gaia_source" in aufrufe["query"]
    assert set(aufrufe["uploads"]) == {"ps1"}
    assert len(aufrufe["uploads"]["ps1"]) == 2


# --- Pro-Host-Rate-Limit ------------------------------------------------------

def test_pool_limitiert_pro_host_unabhaengig():
    pool = RateLimiterPool(0.2)
    start = time.monotonic()
    # zwei verschiedene Hosts duerfen parallel (kein Warten untereinander)
    pool.warte_fuer("host-a.example")
    pool.warte_fuer("host-b.example")
    assert time.monotonic() - start < 0.15
    # gleicher Host wird serialisiert
    start = time.monotonic()
    pool.warte_fuer("host-a.example")
    assert time.monotonic() - start >= 0.15


def test_pool_warte_fallback_ohne_host():
    pool = RateLimiterPool(0.05)
    pool.warte()  # darf nicht werfen
    pool.warte()


def test_crawler_anfrage_nutzt_host_des_clients():
    cfg = SpicaConfig()
    cfg.datenbank_pfad = ":memory:"
    crawler = Crawler(cfg)
    try:
        aufrufe = []

        class FakeClient:
            host = "fake.example"

            def abfrage(self):
                aufrufe.append("x")
                return "ok"

        class FakePool:
            def warte_fuer(self, host):
                aufrufe.append(host)

            def warte(self):
                aufrufe.append("global")

        crawler.rate_limiter = FakePool()
        ergebnis = crawler._anfrage(FakeClient().abfrage)
        assert ergebnis == "ok"
        assert aufrufe == ["fake.example", "x"]
    finally:
        crawler.db.close()


# --- Crawler: Epochen-Auswahl und Kachel-Status --------------------------------

def _detektionen(n, start=55927.0, schritt=1.0):
    return Table({
        "obsTime": start + np.arange(n) * schritt,
        "ra": np.full(n, 10.0),
        "dec": np.full(n, 20.0),
    })


def test_repraesentative_epochen_alle_wenn_wenige():
    det = _detektionen(3)
    epochen = Crawler._repraesentative_epochen(det, max_epochen=8)
    assert len(epochen) == 3
    assert all(isinstance(c, SkyCoord) for c, _ in epochen)


def test_repraesentative_epochen_subsampling_gestreut():
    det = _detektionen(100)
    epochen = Crawler._repraesentative_epochen(det, max_epochen=8)
    assert len(epochen) == 8
    zeiten = [t.jd for _, t in epochen]
    assert zeiten == sorted(zeiten)
    # erste und letzte Epoche werden abgedeckt
    assert zeiten[0] == pytest.approx(det["obsTime"][0] + 2400000.5)
    assert zeiten[-1] == pytest.approx(det["obsTime"][-1] + 2400000.5)


def test_repraesentative_epochen_leer_bei_ungueltig():
    assert Crawler._repraesentative_epochen(None, 8) == []
    assert Crawler._repraesentative_epochen(Table(), 8) == []
    det = Table({"obsTime": [np.nan], "ra": [np.nan], "dec": [np.nan]})
    assert Crawler._repraesentative_epochen(det, 8) == []


def test_kachel_uebersprungen_gilt_als_erledigt(tmp_path):
    cfg = SpicaConfig()
    cfg.datenbank_pfad = str(tmp_path / "test.db")
    crawler = Crawler(cfg)
    try:
        assert not crawler._kachel_erledigt(5)
        crawler.db.markiere_kachel(5, cfg.nside, STATUS_UEBERSPRUNGEN, "|b| < 15")
        assert crawler._kachel_erledigt(5)
    finally:
        crawler.db.close()


def test_galaktischer_filter_ueberspringt_kachel(tmp_path, monkeypatch):
    """bearbeite_kachel muss bei |b| < min_galactic_lat frueh aussteigen,
    ohne irgendeine Netzabfrage zu machen."""
    cfg = SpicaConfig()
    cfg.datenbank_pfad = str(tmp_path / "test.db")
    cfg.min_galactic_lat = 15.0
    crawler = Crawler(cfg)
    netz_aufrufe = []

    def verbotene_abfrage(*args, **kwargs):
        netz_aufrufe.append(args)
        raise AssertionError("Netzabfrage trotz Galaktik-Filter!")

    monkeypatch.setattr(crawler.panstarrs, "abfrage", verbotene_abfrage)
    try:
        # Kachel am galaktischen Zentrum finden
        pixel = crawler.raster.hp.skycoord_to_healpix(
            SkyCoord(ra=266.4 * u.deg, dec=-28.9 * u.deg, frame="icrs"))
        status = crawler.bearbeite_kachel(int(pixel))
        assert status == STATUS_UEBERSPRUNGEN
        assert netz_aufrufe == []
        eintrag = crawler.db.kachel_status(int(pixel), cfg.nside)
        assert eintrag["status"] == STATUS_UEBERSPRUNGEN
    finally:
        crawler.db.close()