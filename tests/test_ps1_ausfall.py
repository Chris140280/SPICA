"""Tests fuer die PS1-Totalausfall-Erkennung (Circuit Breaker im Scan)."""

import time
import types

import pytest
import requests
import astropy.units as u
from astropy.coordinates import SkyCoord
from astropy.table import Table

import spica.catalogs.panstarrs as panstarrs_modul
from spica.catalogs.panstarrs import PanstarrsKatalog, QuellAusfallError
from spica.config import SpicaConfig
from spica.crawler import Crawler, STATUS_FEHLER


@pytest.fixture(autouse=True)
def reset_ausfall_status():
    """Klassenweiter Ausfall-Zustand vor/nach jedem Test zuruecksetzen."""
    PanstarrsKatalog.reset_ausfall_status()
    yield
    PanstarrsKatalog.reset_ausfall_status()


def _cfg(tmp_path, **kwargs):
    cfg = SpicaConfig()
    cfg.datenbank_pfad = str(tmp_path / "test.db")
    cfg.retry_versuche = 1        # keine tenacity-Wartezeiten in Tests
    cfg.retry_min_sekunden = 0.0
    cfg.retry_max_sekunden = 0.0
    cfg.anfragen_intervall_sekunden = 0.0
    cfg.pause_sekunden = 0.0
    cfg.ps1_ausfall_schwelle = 2
    # Polkappe auf 88° setzen, damit die Test-Kacheln 12-14 (dec ~87.8)
    # ausserhalb des Filters liegen. Der Produktiv-Default ist seit der
    # Datenqualitaets-Analyse 75.0 (siehe config.py), die Tests wurden
    # damals fuer 88.0 geschrieben.
    cfg.max_dec = 88.0
    for k, v in kwargs.items():
        setattr(cfg, k, v)
    return cfg


def _coord():
    return SkyCoord(ra=10.0 * u.deg, dec=20.0 * u.deg), 0.5 * u.deg


def _pause_aktivieren(sekunden=1000.0):
    with PanstarrsKatalog._status_lock:
        PanstarrsKatalog._pausiert_bis = time.time() + sekunden


# --- Zaehlung und Pause ---------------------------------------------------------

def test_erfolg_setzt_fehlschlagzaehler_zurueck(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    katalog = PanstarrsKatalog(cfg)
    coord, radius = _coord()
    aufrufe = {"n": 0}

    def fake_query(*args, **kwargs):
        aufrufe["n"] += 1
        if aufrufe["n"] == 1:
            raise requests.HTTPError("504 Gateway Time-out")
        return Table({"objID": [1], "raMean": [10.0], "decMean": [20.0]})

    monkeypatch.setattr(panstarrs_modul.Catalogs, "query_region", fake_query)

    with pytest.raises(requests.HTTPError):
        katalog.abfrage(coord, radius)
    assert PanstarrsKatalog._ausfall_zaehler == 1

    tabelle = katalog.abfrage(coord, radius)  # Erfolg
    assert tabelle is not None
    assert PanstarrsKatalog._ausfall_zaehler == 0
    assert PanstarrsKatalog.verfuegbar() is True


def test_nach_schwelle_pause_und_kein_neuer_netzversuch(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)  # Schwelle = 2
    katalog = PanstarrsKatalog(cfg)
    coord, radius = _coord()
    aufrufe = {"n": 0}

    def fake_query(*args, **kwargs):
        aufrufe["n"] += 1
        raise requests.HTTPError("504 Gateway Time-out")

    monkeypatch.setattr(panstarrs_modul.Catalogs, "query_region", fake_query)

    for _ in range(2):
        with pytest.raises(requests.HTTPError):
            katalog.abfrage(coord, radius)
    assert PanstarrsKatalog.verfuegbar() is False, "Pause muss nach Schwelle aktiv sein"

    # Waeghrend der Pause: QuellAusfallError OHNE Netzversuch
    with pytest.raises(QuellAusfallError):
        katalog.abfrage(coord, radius)
    assert aufrufe["n"] == 2, "Waeghrend der Pause darf kein Netzversuch stattfinden"

    # Detection-Abfrage ist ebenfalls gesperrt
    with pytest.raises(QuellAusfallError):
        katalog.detektionen_fuer_obj("123", coord)


def test_pause_laeuft_ab_und_abfrage_geht_wieder(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, ps1_wiederholung_sekunden=60.0)
    katalog = PanstarrsKatalog(cfg)
    coord, radius = _coord()
    zustand = {"jetzt": 1000.0}
    monkeypatch.setattr(panstarrs_modul, "time",
                        types.SimpleNamespace(time=lambda: zustand["jetzt"]))

    def fake_query(*args, **kwargs):
        raise requests.HTTPError("500 Internal Server Error")

    monkeypatch.setattr(panstarrs_modul.Catalogs, "query_region", fake_query)
    for _ in range(2):
        with pytest.raises(requests.HTTPError):
            katalog.abfrage(coord, radius)
    assert PanstarrsKatalog.verfuegbar() is False

    # Innerhalb der Pause
    zustand["jetzt"] = 1030.0
    assert PanstarrsKatalog.verfuegbar() is False

    # Nach Ablauf der Pause: wieder verfuegbar, Erfolg setzt Zaehler zurueck
    zustand["jetzt"] = 1061.0
    assert PanstarrsKatalog.verfuegbar() is True
    monkeypatch.setattr(panstarrs_modul.Catalogs, "query_region",
                        lambda *a, **k: Table({"objID": [1]}))
    tabelle = katalog.abfrage(coord, radius)
    assert tabelle is not None
    assert PanstarrsKatalog._ausfall_zaehler == 0


# --- Scan bricht ab, Kacheln bleiben unveraendert --------------------------------

def _keine_fehler_und_unmarkiert(crawler, pixel_ids):
    n_fehler = crawler.db.conn.execute(
        "SELECT COUNT(*) FROM kacheln WHERE status = ?",
        (STATUS_FEHLER,)).fetchone()[0]
    assert n_fehler == 0, "Kacheln duerfen bei PS1-Pause nicht als FEHLER markiert werden"
    for pid in pixel_ids:
        row = crawler.db.kachel_status(pid, crawler.config.nside)
        assert row is None, f"Kachel {pid} darf bei PS1-Pause unveraendert bleiben"


def test_scan_parallel_bricht_bei_ps1_pause_ab(tmp_path):
    _pause_aktivieren()
    cfg = _cfg(tmp_path)
    crawler = Crawler(cfg)
    try:
        # Kacheln 12-14 liegen ausserhalb der Polkappe (dec 87.81 < 88)
        crawler.scan_parallel(start=12, anzahl=3, worker_anzahl=2)
        _keine_fehler_und_unmarkiert(crawler, [12, 13, 14])
    finally:
        crawler.db.close()


def test_scan_seriell_bricht_bei_ps1_pause_ab(tmp_path):
    _pause_aktivieren()
    cfg = _cfg(tmp_path)
    crawler = Crawler(cfg)
    try:
        crawler.scan(start=12, anzahl=3)
        _keine_fehler_und_unmarkiert(crawler, [12, 13, 14])
    finally:
        crawler.db.close()


def test_scan_laeuft_wieder_nach_abgelaufener_pause(tmp_path, monkeypatch):
    """Nach der Pause werden Kacheln wieder normal bearbeitet (hier: gemockt)."""
    cfg = _cfg(tmp_path)
    crawler = Crawler(cfg)
    bearbeitet = []

    def fake_bearbeite(self, pixel_id):
        bearbeitet.append(pixel_id)
        from spica.crawler import STATUS_FERTIG
        self.db.markiere_kachel(pixel_id, self.config.nside, STATUS_FERTIG, "ok")
        return STATUS_FERTIG

    monkeypatch.setattr(Crawler, "bearbeite_kachel", fake_bearbeite)
    try:
        #Pause aktiv -> kein Aufruf
        _pause_aktivieren()
        crawler.scan_parallel(start=12, anzahl=2, worker_anzahl=2)
        assert bearbeitet == []

        # Pause abgelaufen -> normaler Lauf
        PanstarrsKatalog.reset_ausfall_status()
        crawler.scan_parallel(start=12, anzahl=2, worker_anzahl=2)
        assert sorted(bearbeitet) == [12, 13]
    finally:
        crawler.db.close()
