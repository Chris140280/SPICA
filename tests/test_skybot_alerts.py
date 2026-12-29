"""Tests fuer SkyBoT (Solar-System-Check) und die Alert-Stream-Broker."""

import numpy as np
import pytest
from astropy.table import Table
from astropy.time import Time

from spica.config import SpicaConfig
from spica.catalogs.skybot import SkybotKatalog, zeit_aus_obstime
from spica.alertstreams import (_alerce_anzahl, _fink_anzahl,
                                aktivitaet_pruefen)


# --- SkyBoT ------------------------------------------------------------------

def test_zeit_aus_obstime_erkennt_mjd_und_jd():
    assert zeit_aus_obstime(55927.5).format == "mjd"
    assert zeit_aus_obstime(2455928.0).format == "jd"
    # MJD + 2400000.5 = JD: beide Schreibweisen muessen dasselbe Datum liefern
    assert abs(zeit_aus_obstime(55927.5).jd - 2455928.0) < 1e-6
    assert abs(zeit_aus_obstime(2455928.0).mjd - 55927.5) < 1e-6


def test_treffer_namen_filtert_nach_centerdist():
    tab = Table({
        "Number": ["1", "2", "3"],
        "Name": ["Ceres", "Pallas", "Vesta"],
        "centerdist": [2.0, 4.9, 7.0],
    })
    namen = SkybotKatalog.treffer_namen(tab, match_radius_arcsec=5.0)
    assert namen == ["1 Ceres", "2 Pallas"]


def test_treffer_namen_leer_bei_keiner_tabelle():
    assert SkybotKatalog.treffer_namen(None, 5.0) == []
    assert SkybotKatalog.treffer_namen(Table(), 5.0) == []


def test_treffer_namen_dedupliziert():
    tab = Table({
        "Number": ["1", "1"],
        "Name": ["Ceres", "Ceres"],
        "centerdist": [1.0, 2.0],
    })
    assert SkybotKatalog.treffer_namen(tab, 5.0) == ["1 Ceres"]


def test_treffer_namen_maskierte_nummer_wird_uebersprungen():
    # unnummerierte Objekte liefern '--' (maskiert) in der Number-Spalte
    tab = Table({
        "Number": np.ma.masked_array(["--", "730841"], mask=[True, False]),
        "Name": ["2022 SJ48", "2012 TJ322"],
        "centerdist": [0.0, 100.0],
    })
    assert SkybotKatalog.treffer_namen(tab, 5.0) == ["2022 SJ48"]
    assert SkybotKatalog.treffer_namen(tab, 150.0) == ["2022 SJ48", "730841 2012 TJ322"]


# --- Alert-Streams -----------------------------------------------------------

def test_alerce_anzahl_aus_total():
    assert _alerce_anzahl({"total": 42, "items": []}) == 42


def test_alerce_anzahl_faellt_auf_items_zurueck():
    assert _alerce_anzahl({"total": None, "items": [{}, {}, {}]}) == 3


def test_alerce_anzahl_robust_gegen_muell():
    assert _alerce_anzahl({}) == 0
    assert _alerce_anzahl(None) == 0
    assert _alerce_anzahl("unsinn") == 0


def test_fink_anzahl_varianten():
    assert _fink_anzahl([{}, {}]) == 2
    assert _fink_anzahl({"res": [{}, {}, {}]}) == 3
    assert _fink_anzahl({"data": [{}]}) == 1
    assert _fink_anzahl({}) == 0
    assert _fink_anzahl(None) == 0


def test_aktivitaet_pruefen_mit_gestubbten_brokern(monkeypatch):
    cfg = SpicaConfig()
    cfg.nutze_alertstreams = True

    import spica.alertstreams as alerts

    monkeypatch.setattr(alerts, "alerce_kegelsuche", lambda *a: (3, True))
    monkeypatch.setattr(alerts, "fink_kegelsuche", lambda *a: (0, True))
    ergebnis = aktivitaet_pruefen(cfg, 10.0, 20.0)
    assert ergebnis["aktiv"] is True
    assert ergebnis["ok"] is True
    assert "ALeRCE" in ergebnis["info"]


def test_aktivitaet_pruefen_kein_treffer(monkeypatch):
    cfg = SpicaConfig()
    import spica.alertstreams as alerts
    monkeypatch.setattr(alerts, "alerce_kegelsuche", lambda *a: (0, True))
    monkeypatch.setattr(alerts, "fink_kegelsuche", lambda *a: (0, True))
    ergebnis = aktivitaet_pruefen(cfg, 10.0, 20.0)
    assert ergebnis["aktiv"] is False
    assert ergebnis["ok"] is True


def test_aktivitaet_pruefen_broker_ausgefallen(monkeypatch):
    cfg = SpicaConfig()
    import spica.alertstreams as alerts
    monkeypatch.setattr(alerts, "alerce_kegelsuche", lambda *a: (0, False))
    monkeypatch.setattr(alerts, "fink_kegelsuche", lambda *a: (0, False))
    ergebnis = aktivitaet_pruefen(cfg, 10.0, 20.0)
    assert ergebnis["ok"] is False
    assert ergebnis["aktiv"] is False
    assert "nicht erreichbar" in ergebnis["info"]