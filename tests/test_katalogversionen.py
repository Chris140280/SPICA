"""Tests fuer das Katalog-Versions-Tracking (katalogversionen.py + db.py)."""

import pytest

from spica.db import Datenbank
from spica.katalogversionen import (KATALOG_VERSIONEN, version_fuer,
                                    registriere_versionen)


@pytest.fixture
def db(tmp_path):
    d = Datenbank(str(tmp_path / "test.db"))
    yield d
    d.close()


def test_version_fuer_bekannt_und_unbekannt():
    assert "DR3" in version_fuer("gaia")
    assert version_fuer("gibt_es_nicht") == "unbekannt"
    # Zentrale Registry deckt alle im Crawler verwendeten Kataloge ab
    for k in ("panstarrs", "simbad", "gaia", "ned", "allwise", "twomass",
              "sdss", "catwise", "vlass", "erosita", "tycho", "skybot"):
        assert k in KATALOG_VERSIONEN


def test_version_registrieren_und_lesen(db):
    db.katalog_version_registrieren("gaia", "Gaia DR3")
    versionen = db.katalog_versionen()
    assert "gaia" in versionen
    version, abgerufen = versionen["gaia"]
    assert version == "Gaia DR3"
    assert abgerufen  # Zeitstempel gesetzt


def test_version_wird_bei_wiederholung_aktualisiert(db):
    db.katalog_version_registrieren("gaia", "Gaia DR3")
    db.katalog_version_registrieren("gaia", "Gaia DR4")
    versionen = db.katalog_versionen()
    assert versionen["gaia"][0] == "Gaia DR4"
    assert len(versionen) == 1  # kein Duplikat


def test_registriere_versionen_helper(db):
    registriere_versionen(db, ["gaia", "simbad", "panstarrs"])
    versionen = db.katalog_versionen()
    assert set(versionen) == {"gaia", "simbad", "panstarrs"}
    assert "DR3" in versionen["gaia"][0]
    # Leere Liste ist kein Fehler
    registriere_versionen(db, [])
    assert len(db.katalog_versionen()) == 3
