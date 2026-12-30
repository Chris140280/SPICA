"""Tests fuer die Fremdsurvey-Adapter und die Gegenpruefung."""

import numpy as np
import pytest
import astropy.units as u
from astropy.coordinates import SkyCoord
from astropy.table import Table

from spica.config import SpicaConfig
from spica.crawler import Crawler
from spica.db import Datenbank
from spica.catalogs.fremdsurveys import (DecalsKatalog, UnwiseKatalog,
                                         GaiaXpKatalog)


class _FakeTap:
    """TAP-Service-Attrappe: speichert die ADQL, liefert fixe Ergebnisse."""

    def __init__(self, ergebnis=None, fehler=None):
        self.ergebnis = ergebnis
        self.fehler = fehler
        self.adql_zuletzt = None

    def run_sync(self, adql, timeout=None):
        self.adql_zuletzt = adql
        if self.fehler is not None:
            raise self.fehler
        ergebnis = self.ergebnis  # Closure: outer self sichern

        class _Ergebnis:
            def to_table(self):
                return ergebnis
        return _Ergebnis()


def _coord():
    return SkyCoord(ra=150.0 * u.deg, dec=2.0 * u.deg, frame="icrs")


def test_decals_adql_und_treffer():
    cfg = SpicaConfig()
    k = DecalsKatalog(cfg)
    fake = _FakeTap(ergebnis=Table({"ra": [150.0], "dec": [2.0]}))
    k._tap = fake
    tab, ok = k.abfrage(_coord(), 3.0 * u.arcsec)
    assert ok and tab is not None and len(tab) == 1
    assert cfg.decals_tabelle in fake.adql_zuletzt
    assert "CIRCLE" in fake.adql_zuletzt
    assert k.host == "datalab.noirlab.edu"


def test_unwise_konfigurierbare_tabelle():
    cfg = SpicaConfig(unwise_tabelle="meine_tabelle")
    k = UnwiseKatalog(cfg)
    fake = _FakeTap(ergebnis=None)
    k._tap = fake
    tab, ok = k.abfrage(_coord(), 3.0 * u.arcsec)
    assert ok and tab is None  # leeres Ergebnis ist kein Fehler
    assert "meine_tabelle" in fake.adql_zuletzt


def test_gaia_xp_nur_mit_spektrum():
    cfg = SpicaConfig()
    k = GaiaXpKatalog(cfg)
    fake = _FakeTap(ergebnis=Table({"ra": [150.0], "dec": [2.0]}))
    k._tap = fake
    k.abfrage(_coord(), 3.0 * u.arcsec)
    assert "has_xp_spectra = 'TRUE'" in fake.adql_zuletzt
    assert "gaiadr3.gaia_source" in fake.adql_zuletzt
    assert k.tap_url == cfg.gaia_tap_url


def test_abfragefehler_wird_ok_false():
    # Retry-Verhalten ueber die Config entschaerfen (der Decorator liest
    # die Config bei jedem abfrage-Aufruf neu)
    cfg = SpicaConfig(retry_versuche=1, retry_min_sekunden=0.01,
                      retry_max_sekunden=0.01)
    k = DecalsKatalog(cfg)
    k._tap = _FakeTap(fehler=TimeoutError("weg"))
    tab, ok = k.abfrage(_coord(), 3.0 * u.arcsec)
    assert tab is None and not ok


# --- Crawler-Gegenpruefung -------------------------------------------------

@pytest.fixture
def db(tmp_path):
    d = Datenbank(str(tmp_path / "test.db"))
    yield d
    d.close()


def _eintrag(obj_id):
    return (obj_id, 150.0, 2.0, 18.0, 17.5, 17.3, 0, 3519,
            1, 1, 1, 0, 0, 0, 0, 0, 0, "luecke:gaia", 0.5, 0.2)


class _FakeSurvey:
    """Survey-Attrappe: Treffer nur fuer bestimmte obj-Positionen."""

    def __init__(self, treffer_bei_ra=None):
        self.treffer_bei_ra = treffer_bei_ra

    def abfrage(self, coord, radius):
        if self.treffer_bei_ra is not None and \
                abs(coord.ra.deg - self.treffer_bei_ra) < 0.01:
            return Table({"ra": [coord.ra.deg], "dec": [coord.dec.deg]}), True
        return None, True


class _FehlerSurvey:
    def abfrage(self, coord, radius):
        return None, False


def _crawler(db, cfg, **surveys):
    c = Crawler.__new__(Crawler)
    c.db = db
    c.config = cfg
    c._anfrage = lambda fn, *a, **k: fn(*a, **k)
    for name, s in surveys.items():
        setattr(c, name, s)
    return c


def _alle(db):
    return {r["obj_id"]: r for r in db.alle_kandidaten(nur_aktive=False)}


def test_verify_fremdsurveys_alle_deaktiviert(db):
    db.kandidat_einfuegen_batch([_eintrag("100")])
    c = _crawler(db, SpicaConfig())
    stats = c.verify_fremdsurveys()
    assert stats["geprueft"] == 0 and stats["verworfen"] == 0
    row = _alle(db)["100"]
    assert row["fremdsurvey_geprueft"] == 0  # unangetastet


def test_verify_fremdsurveys_treffer_verwirft(db):
    db.kandidat_einfuegen_batch([_eintrag("100"), _eintrag("101")])
    db.conn.execute("UPDATE kandidaten SET ra=151.0 WHERE obj_id='101'")
    db.conn.commit()
    cfg = SpicaConfig(nutze_decals=True)
    c = _crawler(db, cfg, decals=_FakeSurvey(treffer_bei_ra=151.0))
    stats = c.verify_fremdsurveys()
    assert stats["verworfen"] == 1
    assert stats["geprueft"] == 1
    rows = _alle(db)
    assert rows["101"]["verworfen"] == 1
    assert rows["101"]["verworfen_grund"] == "fremdsurvey:decals"
    assert rows["100"]["verworfen"] == 0
    assert rows["100"]["fremdsurvey_geprueft"] == 1
    assert "kein Treffer" in rows["100"]["fremdsurvey_info"]
    # Katalog-Versionen wurden registriert
    assert "decals" in db.katalog_versionen()


def test_verify_fremdsurveys_fehler_bleibt_offen(db):
    db.kandidat_einfuegen_batch([_eintrag("100")])
    cfg = SpicaConfig(nutze_decals=True)
    c = _crawler(db, cfg, decals=_FehlerSurvey())
    stats = c.verify_fremdsurveys()
    assert stats["fehler"] == 1
    row = _alle(db)["100"]
    assert row["fremdsurvey_geprueft"] == 0  # bleibt offen fuer spaeter
    assert row["verworfen"] == 0


def test_verify_fremdsurveys_mehrere_quellen(db):
    db.kandidat_einfuegen_batch([_eintrag("100")])
    cfg = SpicaConfig(nutze_decals=True, nutze_gaia_xp=True)
    c = _crawler(db, cfg, decals=_FakeSurvey(), gaia_xp=_FakeSurvey(treffer_bei_ra=150.0))
    stats = c.verify_fremdsurveys()
    assert stats["verworfen"] == 1
    row = _alle(db)["100"]
    assert row["verworfen_grund"] == "fremdsurvey:gaia_xp"
