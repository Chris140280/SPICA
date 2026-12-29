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
from spica.crawler import (Crawler, STATUS_UEBERSPRUNGEN, STATUS_FEHLER,
                           STATUS_FERTIG, _ist_fehler_ergebnis)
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

# --- Polkappen-Filter im Crawler ----------------------------------------------

def test_polkappen_filter_ueberspringt_kachel(tmp_path, monkeypatch):
    """Kacheln ueber max_dec werden ohne Netzabfrage uebersprungen."""
    cfg = SpicaConfig()
    cfg.datenbank_pfad = str(tmp_path / "test.db")
    cfg.anfragen_intervall_sekunden = 0.0
    cfg.max_dec = 88.0
    crawler = Crawler(cfg)
    netz_aufrufe = []

    def verbotene_abfrage(*args, **kwargs):
        netz_aufrufe.append(args)
        raise AssertionError("Netzabfrage trotz Polkappen-Filter!")

    monkeypatch.setattr(crawler.panstarrs, "abfrage", verbotene_abfrage)
    try:
        pixel = crawler.raster.hp.skycoord_to_healpix(
            SkyCoord(ra=225.0 * u.deg, dec=89.27 * u.deg, frame="icrs"))
        status = crawler.bearbeite_kachel(int(pixel))
        assert status == STATUS_UEBERSPRUNGEN
        assert netz_aufrufe == []
        eintrag = crawler.db.kachel_status(int(pixel), cfg.nside)
        assert "Polkappe" in eintrag["nachricht"]
    finally:
        crawler.db.close()


# --- Fehler-Backoff ------------------------------------------------------------

def _crawler_fuer_backoff(tmp_path, **ueberschreibungen):
    cfg = SpicaConfig()
    cfg.datenbank_pfad = str(tmp_path / "test.db")
    cfg.anfragen_intervall_sekunden = 0.0
    for k, v in ueberschreibungen.items():
        setattr(cfg, k, v)
    return Crawler(cfg), cfg


def test_backoff_erst_ab_schwelle(tmp_path):
    crawler, cfg = _crawler_fuer_backoff(tmp_path, fehler_backoff_schwelle=3)
    try:
        for i in range(2):
            crawler.db.markiere_kachel(1, cfg.nside, STATUS_FEHLER, "x")
            assert not crawler._kachel_backoff_aktiv(1)  # unter Schwelle
        crawler.db.markiere_kachel(1, cfg.nside, STATUS_FEHLER, "x")
        assert crawler._kachel_backoff_aktiv(1)  # Schwelle erreicht, frisch
    finally:
        crawler.db.close()


def test_backoff_laeuft_nach_wartezeit_ab(tmp_path):
    crawler, cfg = _crawler_fuer_backoff(
        tmp_path, fehler_backoff_schwelle=1,
        fehler_backoff_basis_sekunden=3600.0)
    try:
        crawler.db.markiere_kachel(1, cfg.nside, STATUS_FEHLER, "x")
        assert crawler._kachel_backoff_aktiv(1)
        # Zeitstempel 2 Stunden in die Vergangenheit setzen -> Backoff abgelaufen
        crawler.db.conn.execute(
            "UPDATE kacheln SET zeitstempel = datetime('now', '-2 hours') "
            "WHERE pixel_id = 1")
        crawler.db.conn.commit()
        assert not crawler._kachel_backoff_aktiv(1)
    finally:
        crawler.db.close()


def test_backoff_nur_fuer_fehler_status(tmp_path):
    crawler, cfg = _crawler_fuer_backoff(tmp_path, fehler_backoff_schwelle=1)
    try:
        crawler.db.markiere_kachel(1, cfg.nside, STATUS_FERTIG, "ok")
        assert not crawler._kachel_backoff_aktiv(1)
        assert not crawler._kachel_backoff_aktiv(999)  # unbekannte Kachel
    finally:
        crawler.db.close()


def test_backoff_wartezeit_verdoppelt_sich(tmp_path):
    crawler, cfg = _crawler_fuer_backoff(
        tmp_path, fehler_backoff_schwelle=1,
        fehler_backoff_basis_sekunden=100.0,
        fehler_backoff_max_sekunden=250.0)
    try:
        # 1 Fehler: 100 s Wartezeit -> bei 150 s verganger Zeit aktiv
        crawler.db.markiere_kachel(1, cfg.nside, STATUS_FEHLER, "x")
        crawler.db.conn.execute(
            "UPDATE kacheln SET zeitstempel = datetime('now', '-150 seconds') "
            "WHERE pixel_id = 1")
        crawler.db.conn.commit()
        assert not crawler._kachel_backoff_aktiv(1)
        # 2 Fehler: 200 s -> bei 150 s noch aktiv
        crawler.db.markiere_kachel(1, cfg.nside, STATUS_FEHLER, "x")
        crawler.db.conn.execute(
            "UPDATE kacheln SET zeitstempel = datetime('now', '-150 seconds') "
            "WHERE pixel_id = 1")
        crawler.db.conn.commit()
        assert crawler._kachel_backoff_aktiv(1)
        # 4 Fehler: 100*2^3=800 s, gedeckelt auf 250 s -> bei 300 s abgelaufen
        for _ in range(2):
            crawler.db.markiere_kachel(1, cfg.nside, STATUS_FEHLER, "x")
        crawler.db.conn.execute(
            "UPDATE kacheln SET zeitstempel = datetime('now', '-300 seconds') "
            "WHERE pixel_id = 1")
        crawler.db.conn.commit()
        assert not crawler._kachel_backoff_aktiv(1)
    finally:
        crawler.db.close()


# --- Adaptives Rate-Limit ------------------------------------------------------

def test_ratelimiter_verlange_und_erhole():
    limiter = RateLimiter(1.0)
    limiter.verlange(2.0, 60.0)
    assert limiter.intervall == 2.0
    limiter.verlange(2.0, 60.0)
    assert limiter.intervall == 4.0
    limiter.verlange(100.0, 60.0)  # Deckung
    assert limiter.intervall == 60.0
    limiter.erhole(1.0, 0.8)       # 60 -> 1 + 59*0.8 = 48.2
    assert limiter.intervall == pytest.approx(48.2)
    for _ in range(100):           # geometrische Annäherung: 0.8^100 ~ 2e-10
        limiter.erhole(1.0, 0.8)
    assert limiter.intervall == pytest.approx(1.0, abs=1e-6)


def test_pool_melde_fehler_und_erfolg():
    pool = RateLimiterPool(1.0, adaptiv=True, max_intervall=10.0)
    pool.warte_fuer("host-a")
    assert pool._limiter_fuer("host-a").intervall == 1.0
    pool.melde_fehler("host-a")
    assert pool._limiter_fuer("host-a").intervall == 2.0
    pool.melde_fehler("host-a")
    pool.melde_fehler("host-a")
    pool.melde_fehler("host-a")  # 16 -> Deckung auf 10
    assert pool._limiter_fuer("host-a").intervall == 10.0
    pool.melde_erfolg("host-a")   # 10 -> 1 + 9*0.8 = 8.2
    assert pool._limiter_fuer("host-a").intervall == pytest.approx(8.2)
    # andere Hosts bleiben unberuehrt
    assert pool._limiter_fuer("host-b").intervall == 1.0


def test_pool_adaption_abschaltbar():
    pool = RateLimiterPool(1.0, adaptiv=False)
    pool.melde_fehler("host-a")
    assert pool._limiter_fuer("host-a").intervall == 1.0
    pool.melde_erfolg("host-a")
    assert pool._limiter_fuer("host-a").intervall == 1.0


def test_ist_fehler_ergebnis_muster():
    assert _ist_fehler_ergebnis((None, False)) is True          # (tab, ok)
    assert _ist_fehler_ergebnis((None, False, False)) is True   # (tab, ok, abgeschnitten)
    assert _ist_fehler_ergebnis((None, True)) is False
    assert _ist_fehler_ergebnis((None, True, True)) is False    # abgeschnitten ist kein Fehler
    assert _ist_fehler_ergebnis(False) is True                  # Cutout-Download
    assert _ist_fehler_ergebnis(True) is False
    assert _ist_fehler_ergebnis(None) is False                  # leeres Ergebnis
    assert _ist_fehler_ergebnis("tabelle") is False


def test_anfrage_meldet_fehler_und_erfolg_an_pool(tmp_path):
    cfg = SpicaConfig()
    cfg.datenbank_pfad = str(tmp_path / "test.db")
    crawler = Crawler(cfg)
    meldungen = []

    class FakePool:
        def warte_fuer(self, host):
            pass

        def warte(self):
            pass

        def melde_fehler(self, host, exception=None):
            meldungen.append(("fehler", host))

        def melde_erfolg(self, host):
            meldungen.append(("erfolg", host))

    class FakeClient:
        host = "fake.example"

        def ok_abfrage(self):
            return (None, True)

        def fehler_abfrage(self):
            return (None, False)

        def wirft(self):
            raise ConnectionError("abgebrochen")

    crawler.rate_limiter = FakePool()
    client = FakeClient()
    try:
        crawler._anfrage(client.ok_abfrage)
        crawler._anfrage(client.fehler_abfrage)
        try:
            crawler._anfrage(client.wirft)
        except ConnectionError:
            pass
        assert meldungen == [
            ("erfolg", "fake.example"),
            ("fehler", "fake.example"),
            ("fehler", "fake.example"),
        ]
    finally:
        crawler.db.close()


def test_scan_parallel_ueberspringt_backoff_kacheln(tmp_path, monkeypatch):
    """Pausierte Kacheln werden im parallelen Scan nicht dispatched."""
    cfg = SpicaConfig()
    cfg.datenbank_pfad = str(tmp_path / "test.db")
    cfg.anfragen_intervall_sekunden = 0.0
    cfg.pause_sekunden = 0.0
    cfg.max_dec = None  # Polkappen-Filter aus, damit Kacheln 0-5 draggable sind
    cfg.fehler_backoff_schwelle = 1
    versucht = []

    def fake_bearbeite(self, pixel_id):
        versucht.append(pixel_id)
        self.db.markiere_kachel(pixel_id, self.config.nside, STATUS_FERTIG, "ok")
        return STATUS_FERTIG

    monkeypatch.setattr(Crawler, "bearbeite_kachel", fake_bearbeite)
    crawler = Crawler(cfg)
    try:
        # Kachel 3 hat bereits einen Frisch-Fehlschlag -> Backoff aktiv
        crawler.db.markiere_kachel(3, cfg.nside, STATUS_FEHLER, "alt")
        crawler.scan_parallel(start=0, anzahl=6, worker_anzahl=2)
        assert 3 not in versucht
        # anzahl zaehlt ARBEITS-Kacheln: der Planer laeuft ueber die
        # pausierte Kachel 3 hinweg und sammelt 6 offene Kacheln.
        assert sorted(versucht) == [0, 1, 2, 4, 5, 6]
    finally:
        crawler.db.close()


# --- Scan-Vorfilter (Regionen vor dem Dispatch) --------------------------------

def test_plane_kacheln_filtert_polkappen_vor_dem_dispatch(tmp_path):
    """Polkappen-Kacheln werden gebatcht markiert und nie dispatched;
    der Scan beginnt effektiv bei der ersten nicht-gefilterten Kachel."""
    cfg = SpicaConfig()
    cfg.datenbank_pfad = str(tmp_path / "test.db")
    cfg.anfragen_intervall_sekunden = 0.0
    crawler = Crawler(cfg)  # Default: max_dec = 88.0
    try:
        arbeit, stats = crawler._plane_kacheln(0, 30)
        assert stats["gefiltert"] > 0
        assert len(arbeit) > 0
        # Keine Arbeits-Kachel liegt in der Polkappe
        coords = crawler.raster.hp.healpix_to_skycoord(np.array(arbeit))
        assert (coords.dec.deg <= cfg.max_dec).all()
        # Gefilterte sind gebatcht als UEBERSPRUNGEN in der DB
        n = crawler.db.conn.execute(
            "SELECT COUNT(*) FROM kacheln WHERE status='UEBERSPRUNGEN'").fetchone()[0]
        assert n == stats["gefiltert"]
        # RING-Schema beginnt am Nordpol: gefilterte haben die niedrigsten IDs,
        # die Arbeit beginnt dahinter
        gefilterte_ids = [r["pixel_id"] for r in crawler.db.conn.execute(
            "SELECT pixel_id FROM kacheln WHERE status='UEBERSPRUNGEN'")]
        assert min(arbeit) > max(gefilterte_ids)
    finally:
        crawler.db.close()


def test_plane_kacheln_ueberschreibt_erledigte_nicht(tmp_path):
    cfg = SpicaConfig()
    cfg.datenbank_pfad = str(tmp_path / "test.db")
    crawler = Crawler(cfg)
    try:
        crawler.db.markiere_kachel(0, cfg.nside, STATUS_FERTIG, "frueher fertig")
        arbeit, stats = crawler._plane_kacheln(0, 5)
        row = crawler.db.kachel_status(0, cfg.nside)
        assert row["status"] == STATUS_FERTIG  # nicht ueberschrieben
        assert row["nachricht"] == "frueher fertig"
        assert stats["erledigt"] == 1
        assert 0 not in arbeit
    finally:
        crawler.db.close()


def test_scan_plan_erklaert_null_kacheln(tmp_path):
    """Wenn nichts zu tun ist, erklaeren die Statistiken warum."""
    cfg = SpicaConfig()
    cfg.datenbank_pfad = str(tmp_path / "test.db")
    cfg.nside = 2  # kleiner Himmel: 48 Kacheln, alle erledigt
    crawler = Crawler(cfg)
    try:
        for pid in range(12 * cfg.nside * cfg.nside):
            crawler.db.markiere_kachel(pid, cfg.nside, STATUS_FERTIG, "ok")
        arbeit, stats = crawler._plane_kacheln(0, 5)
        assert arbeit == []
        assert stats["erledigt"] == 48
        assert stats["gefiltert"] == 0
    finally:
        crawler.db.close()


def test_plane_kacheln_anzahl_zaehlt_arbeitskacheln(tmp_path):
    """anzahl zaehlt offene Arbeits-Kacheln: der Planer laeuft ueber
    gefilterte Kacheln hinweg, bis genug Arbeit gesammelt ist, und der
    naechste Scan startet automatisch dahinter (Weiterspringen)."""
    cfg = SpicaConfig()
    cfg.datenbank_pfad = str(tmp_path / "test.db")
    cfg.anfragen_intervall_sekunden = 0.0
    crawler = Crawler(cfg)  # Default: max_dec = 88.0 (Polkappen-Filter an)
    try:
        arbeit, stats = crawler._plane_kacheln(0, 5)
        assert len(arbeit) == 5
        assert stats["gefiltert"] > 0  # Polkappen wurden uebersprungen
        coords = crawler.raster.hp.healpix_to_skycoord(np.array(arbeit))
        assert (coords.dec.deg <= cfg.max_dec).all()

        # Fortsetzung ab der letzten Kachel: naechste 5, keine Ueberschneidung
        weiter, _ = crawler._plane_kacheln(arbeit[-1] + 1, 5)
        assert len(weiter) == 5
        assert not set(weiter) & set(arbeit)
    finally:
        crawler.db.close()


def test_plane_kacheln_null_anzahl_liefert_alle_offenen(tmp_path):
    """anzahl=None (GUI: 0) sammelt alle offenen Kacheln bis Himmel-Ende."""
    cfg = SpicaConfig()
    cfg.datenbank_pfad = str(tmp_path / "test.db")
    cfg.nside = 2  # 48 Kacheln
    cfg.max_dec = None  # Polkappen-Filter aus
    crawler = Crawler(cfg)
    try:
        arbeit, stats = crawler._plane_kacheln(0, None)
        coords = crawler.raster.hp.healpix_to_skycoord(
            np.arange(12 * cfg.nside * cfg.nside))
        erwartet_offen = int((coords.dec.deg >= cfg.dec_min_panstarrs).sum())
        assert len(arbeit) == erwartet_offen
        assert stats["gefiltert"] == 48 - erwartet_offen
    finally:
        crawler.db.close()


def test_scan_startet_ausserhalb_der_polkappen(tmp_path, monkeypatch):
    """Im kompletten Scan-Lauf erreicht keine Polkappen-Kachel den Worker."""
    cfg = SpicaConfig()
    cfg.datenbank_pfad = str(tmp_path / "test.db")
    cfg.anfragen_intervall_sekunden = 0.0
    cfg.pause_sekunden = 0.0
    versucht = []

    def fake_bearbeite(self, pixel_id):
        versucht.append(pixel_id)
        self.db.markiere_kachel(pixel_id, self.config.nside, STATUS_FERTIG, "ok")
        return STATUS_FERTIG

    monkeypatch.setattr(Crawler, "bearbeite_kachel", fake_bearbeite)
    crawler = Crawler(cfg)  # Default max_dec = 88.0
    try:
        crawler.scan_parallel(start=0, anzahl=30, worker_anzahl=2)
        assert len(versucht) > 0
        coords = crawler.raster.hp.healpix_to_skycoord(np.array(versucht))
        assert (coords.dec.deg <= 88.0).all()
    finally:
        crawler.db.close()
