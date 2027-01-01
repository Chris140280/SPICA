"""Tests fuer spica/catalogs/common.py (Spalten-Helfer und SkyCoord-Bau)."""

import io
import logging

import numpy as np
import pytest
import astropy.units as u
from astropy.io.votable import parse
from astropy.table import Column, MaskedColumn, Table

import spica.catalogs.common as common
from spica.catalogs.common import spalte_als_floats, skycoord_aus_spalten


# Hinweis: Die fruehere Fixture _warnset_leeren() ist entfaellt. Die
# Warn-Deduplizierung laeuft seit der Umstellung auf _spica_gewarnte_einheiten
# pro Spaltenobjekt (siehe common.py:_warne_ohne_einheit). Da jeder Test
# frische Column-Objekte erzeugt, ist kein manuelles Zuruecksetzen noetig.


def _votable_tabelle(ra_unit: str, ra_werte=(1.0, 2.0), dec_werte=(-0.5, 20.0)) -> Table:
    """Baut eine echte VOTable mit RA/DEC-Spalten (so kommen Katalogdaten rein)."""
    zeilen = "".join(
        f"<TR><TD>{ra}</TD><TD>{dec}</TD></TR>"
        for ra, dec in zip(ra_werte, dec_werte))
    xml = f"""<?xml version="1.0"?>
<VOTABLE version="1.3" xmlns="http://www.ivoa.net/xml/VOTable/v1.3">
 <RESOURCE><TABLE>
  <FIELD name="RA" datatype="double" unit="{ra_unit}"/>
  <FIELD name="DEC" datatype="double" unit="deg"/>
  <DATA><TABLEDATA>{zeilen}</TABLEDATA></DATA>
 </TABLE></RESOURCE>
</VOTABLE>"""
    return parse(io.BytesIO(xml.encode("utf-8"))).get_first_table().to_table()


def _warnungen(caplog) -> list:
    return [r for r in caplog.records if "keine Einheit" in r.getMessage()]


# --- Masken-Handling -----------------------------------------------------------

def test_maskierte_werte_werden_nan():
    col = MaskedColumn([1.0, 2.0, 3.0], mask=[False, True, False], unit=u.deg)
    erg = spalte_als_floats(col, u.deg)
    assert np.allclose(erg[[0, 2]], [1.0, 3.0])
    assert np.isnan(erg[1])


def test_maskierte_int_spalte_ohne_einheit():
    col = MaskedColumn([1, 2, 3], mask=[False, True, False])
    erg = spalte_als_floats(col)
    assert np.allclose(erg[[0, 2]], [1.0, 3.0])
    assert np.isnan(erg[1])


def test_maskierte_int_spalte_mit_einheit():
    col = MaskedColumn([1, 2, 3], mask=[False, True, False], unit=u.deg)
    erg = spalte_als_floats(col, u.deg)
    assert np.allclose(erg[[0, 2]], [1.0, 3.0])
    assert np.isnan(erg[1])


def test_rohwert_an_maskierter_position_schlaegt_nicht_durch():
    """Der Rohwert (99 h) an der maskierten Position darf nicht als 1485 deg
    durchschlagen - die Maske muss nach der Konversion wieder greifen."""
    col = MaskedColumn([10.0, 99.0], mask=[False, True], unit=u.hour)
    erg = spalte_als_floats(col, u.deg)
    assert erg[0] == pytest.approx(150.0)
    assert np.isnan(erg[1])


def test_komplett_maskiert():
    col = MaskedColumn([1.0, 2.0], mask=[True, True], unit=u.deg)
    assert np.all(np.isnan(spalte_als_floats(col, u.deg)))


def test_leere_spalte():
    col = MaskedColumn([], dtype=float, unit=u.deg)
    erg = spalte_als_floats(col, u.deg)
    assert erg.shape == (0,)


# --- Einheitenkonversion --------------------------------------------------------

def test_hourangle_zu_deg():
    col = MaskedColumn([1.0, 2.0], mask=[False, True], unit=u.hourangle)
    erg = spalte_als_floats(col, u.deg)
    assert erg[0] == pytest.approx(15.0)
    assert np.isnan(erg[1])


def test_quantity_eingabe_hourangle():
    q = u.Quantity([1.0, 2.0], u.hourangle)
    assert np.allclose(spalte_als_floats(q, u.deg), [15.0, 30.0])


def test_votable_ra_in_stunden_wird_zu_deg_konvertiert():
    """Regression: unit="h" wird von astropy als Zeit-Einheit geparst und
    liess skycoord_aus_spalten bisher mit UnitConversionError abstuerzen."""
    t = _votable_tabelle("h")
    assert t["RA"].unit.physical_type == "time"  # so parst astropy "h"
    sc = skycoord_aus_spalten(t, "RA", "DEC")
    assert np.allclose(sc.ra.deg, [15.0, 30.0])
    assert np.allclose(sc.dec.deg, [-0.5, 20.0])


def test_zeit_minuten_zu_deg():
    """Nur u.hour wird als hourangle behandelt, nicht u.min/u.s/u.day.

    Intentionale Aenderung in common.py:_als_zielwerte: Andere Zeiteinheiten
    wuerden sonst still um Faktor 15 falsch skaliert (1 min = 15 deg waere
    astronomisch Unsinn). Sie muessen als UnitConversionError durchgereicht
    werden, damit der Aufrufer das Problem sieht.
    """
    col = Column([1.0, 2.0], unit=u.min)
    with pytest.raises(u.UnitConversionError):
        spalte_als_floats(col, u.deg)


def test_votable_mit_deg_bleibt_unveraendert():
    t = _votable_tabelle("deg", ra_werte=(10.0, 20.0))
    sc = skycoord_aus_spalten(t, "RA", "DEC")
    assert np.allclose(sc.ra.deg, [10.0, 20.0])


def test_inkompatible_einheit_wirft_weiter():
    """Nur time->angle wird gemappt; echte Fehlkonversionen (m -> deg)
    muessen weiterhin als Fehler durchgereicht werden."""
    col = Column([1.0], unit=u.m)
    with pytest.raises(u.UnitConversionError):
        spalte_als_floats(col, u.deg)


# --- Fehlende Einheiten-Info ----------------------------------------------------

def test_fehlende_einheit_warnt_einmal_pro_spalte(caplog):
    t = Table({"ra_ohne_einheit": Column([1.0, 2.0]),
               "dec_ohne_einheit": Column([3.0, 4.0])})
    with caplog.at_level(logging.WARNING, logger="spica"):
        sc = skycoord_aus_spalten(t, "ra_ohne_einheit", "dec_ohne_einheit")
        # zweiter Aufruf: keine erneute Warnung dank Deduplikation
        skycoord_aus_spalten(t, "ra_ohne_einheit", "dec_ohne_einheit")
    assert len(_warnungen(caplog)) == 2
    # Werte werden unveraendert durchgereicht (als deg interpretiert)
    assert np.allclose(sc.ra.deg, [1.0, 2.0])


def test_spalte_als_floats_ohne_einheit_warnt(caplog):
    """Die Warnung erfolgt jetzt direkt in spalte_als_floats (nicht mehr nur
    in skycoord_aus_spalten), damit auch direkte Aufrufe mit ziel_einheit
    (z. B. crawler.py, tycho.py) abgedeckt sind. Intentionale Aenderung."""
    col = Column([1.0, 2.0])
    col.name = "photometrie_ohne_einheit"
    with caplog.at_level(logging.WARNING, logger="spica"):
        erg = spalte_als_floats(col, u.deg)
    assert np.allclose(erg, [1.0, 2.0])
    warnungen = _warnungen(caplog)
    assert len(warnungen) == 1
    assert "photometrie_ohne_einheit" in warnungen[0].getMessage()


def test_ohne_ziel_einheit_weder_konversion_noch_warnung(caplog):
    col = MaskedColumn([1.0, 2.0], mask=[False, True], unit=u.hourangle)
    with caplog.at_level(logging.WARNING, logger="spica"):
        erg = spalte_als_floats(col)
    assert erg[0] == pytest.approx(1.0)  # Rohwert in hourangle
    assert np.isnan(erg[1])
    assert _warnungen(caplog) == []
