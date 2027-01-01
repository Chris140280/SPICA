"""Tests fuer den lokalen Tycho-2-Katalog (Offline-Vorfilter)."""

import numpy as np
import pytest
import astropy.units as u
from astropy.coordinates import SkyCoord

from spica.config import SpicaConfig
from spica.catalogs.tycho import TychoKatalog


def _schreibe_csv(pfad, sterne):
    """sterne: Liste von (ra_deg, dec_deg, vmag)."""
    with open(pfad, "w", encoding="utf-8") as f:
        f.write("ra_deg,dec_deg,vmag\n")
        for ra, dec, mag in sterne:
            f.write(f"{ra},{dec},{mag}\n")


def _config_mit_tycho(tmp_path, sterne):
    pfad = tmp_path / "tycho2.csv"
    _schreibe_csv(pfad, sterne)
    cfg = SpicaConfig()
    cfg.tycho_pfad = str(pfad)
    cfg.tycho_download_aktiv = False
    cfg.nutze_tycho_lokal = True
    return cfg


def test_kegelsuche_findet_stern_im_radius(tmp_path):
    cfg = _config_mit_tycho(tmp_path, [(10.0, 20.0, 8.5), (50.0, 50.0, 9.0)])
    tycho = TychoKatalog(cfg)
    coord = SkyCoord(ra=10.0 * u.deg, dec=20.0 * u.deg, frame="icrs")
    tab, ok = tycho.abfrage(coord, 1.0 * u.arcmin)
    assert ok
    assert tab is not None and len(tab) == 1
    assert tab["vmag"][0] == pytest.approx(8.5)


def test_kegelsuche_leer_ausserhalb(tmp_path):
    cfg = _config_mit_tycho(tmp_path, [(10.0, 20.0, 8.5)])
    tycho = TychoKatalog(cfg)
    coord = SkyCoord(ra=100.0 * u.deg, dec=-40.0 * u.deg, frame="icrs")
    tab, ok = tycho.abfrage(coord, 1.0 * u.arcmin)
    assert ok
    assert tab is None


def test_kegelsuche_filtert_exakt_am_rand(tmp_path):
    # Stern 2 Bogenminuten weg: bei 1' Radius nicht dabei, bei 3' schon
    cfg = _config_mit_tycho(tmp_path, [(10.0, 20.0, 8.5),
                                       (10.0, 20.0 + 2.0 / 60.0, 9.0)])
    tycho = TychoKatalog(cfg)
    coord = SkyCoord(ra=10.0 * u.deg, dec=20.0 * u.deg, frame="icrs")
    tab, _ = tycho.abfrage(coord, 1.0 * u.arcmin)
    assert tab is None or len(tab) == 1
    tab, _ = tycho.abfrage(coord, 3.0 * u.arcmin)
    assert tab is not None and len(tab) == 2


def test_nicht_verfuegbar_ohne_datei(tmp_path, monkeypatch):
    cfg = SpicaConfig()
    cfg.tycho_pfad = str(tmp_path / "gibt_es_nicht.csv")
    cfg.tycho_download_aktiv = False
    tycho = TychoKatalog(cfg)
    # Suchpfade auf nur den (nicht existierenden) Config-Pfad beschraenken,
    # damit der Test nicht ueber den Quellbaum-Fallback die echte
    # data/tycho2.csv findet.
    monkeypatch.setattr(tycho, "_suchpfade",
                        lambda: [tmp_path / "gibt_es_nicht.csv"])
    assert not tycho.verfuegbar()
    tab, ok = tycho.abfrage(
        SkyCoord(ra=10.0 * u.deg, dec=20.0 * u.deg, frame="icrs"), 1.0 * u.arcmin)
    assert not ok and tab is None


def test_v_mag_und_skycoord_helfer(tmp_path):
    cfg = _config_mit_tycho(tmp_path, [(10.0, 20.0, 8.5)])
    tycho = TychoKatalog(cfg)
    coord = SkyCoord(ra=10.0 * u.deg, dec=20.0 * u.deg, frame="icrs")
    tab, ok = tycho.abfrage(coord, 1.0 * u.arcmin)
    assert ok and tab is not None
    assert tycho.v_mag(tab)[0] == pytest.approx(8.5)
    c = TychoKatalog.skycoord(tab)
    assert c.ra.deg[0] == pytest.approx(10.0)


def test_grosse_sternmenge_indexiert(tmp_path):
    # 5000 zufaellige Sterne: Index muss alle wiederfinden
    rng = np.random.default_rng(42)
    sterne = [(float(ra), float(dec), 10.0)
              for ra, dec in zip(rng.uniform(0, 360, 5000),
                                 rng.uniform(-90, 90, 5000))]
    cfg = _config_mit_tycho(tmp_path, sterne)
    tycho = TychoKatalog(cfg)
    assert tycho.verfuegbar()
    # jeder Stern muss in genau einem Bucket liegen
    gesamt = sum(len(v) for v in tycho._buckets.values())
    assert gesamt == 5000