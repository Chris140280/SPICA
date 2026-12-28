"""Tests fuer exporter.py (CSV/HTML/XML) und DB-Restore in backup.py."""

import csv
import sqlite3
import xml.etree.ElementTree as ET

import pytest

from spica.exporter import export_csv, export_html, export_xml, SPALTEN
from spica.backup import datenbank_datei_ersetzen


def _zeile(**kwargs):
    """Vollstaendige Kandidaten-Zeile als dict (alle Export-Schluessel)."""
    row = {key: None for key, _ in SPALTEN}
    row.update({
        "obj_id": "12345", "ra": 45.123, "dec": -4.567,
        "mag_g": 18.1, "mag_r": 17.5, "mag_i": 17.3,
        "erweitert": 1, "variabel": 0, "var_std": None,
        "grund": "luecke:gaia", "farb_gr": 0.5, "farb_ri": 0.2,
        "sichtungen": 3, "mensch_status": "interessant",
        "notiz": "Test & <Notiz>", "pixel_id": 3519,
        "verworfen": 0, "verworfen_grund": "",
        "pm_ra": 1.5, "pm_dec": -2.5, "tns_name": "AT 2026abc",
        "online_info": "SIMBAD: Typ: Star\nGaia: G=17.2",
        "erstellt": "2026-12-28 10:00:00",
    })
    row.update(kwargs)
    return row


# --- CSV -----------------------------------------------------------------

def test_csv_kopf_und_zeilen(tmp_path):
    pfad = tmp_path / "out.csv"
    export_csv([_zeile(), _zeile(obj_id="999")], pfad)
    with open(pfad, newline="", encoding="utf-8") as f:
        daten = list(csv.reader(f))
    assert daten[0] == [label for _, label in SPALTEN]
    assert len(daten) == 3  # Kopf + 2 Zeilen
    assert daten[1][0] == "12345"
    assert daten[2][0] == "999"
    # RA-Spalte (Index 1) als Zahl lesbar
    assert float(daten[1][1]) == pytest.approx(45.123)


def test_csv_none_als_leer(tmp_path):
    pfad = tmp_path / "out.csv"
    export_csv([_zeile(var_std=None)], pfad)
    with open(pfad, newline="", encoding="utf-8") as f:
        daten = list(csv.reader(f))
    idx = [k for k, _ in SPALTEN].index("var_std")
    assert daten[1][idx] == ""


# --- XML -----------------------------------------------------------------

def test_xml_struktur_und_escaping(tmp_path):
    pfad = tmp_path / "out.xml"
    export_xml([_zeile(), _zeile(obj_id="999", notiz=None)], pfad)
    baum = ET.parse(pfad)
    root = baum.getroot()
    assert root.tag == "spica"
    liste = root.find("kandidaten")
    assert liste.get("anzahl") == "2"
    kandidaten = liste.findall("kandidat")
    assert len(kandidaten) == 2
    assert kandidaten[0].findtext("obj_id") == "12345"
    # Sonderzeichen muessen korrekt round-trippen
    assert kandidaten[0].findtext("notiz") == "Test & <Notiz>"
    # None -> leeres Element (findtext liefert '' oder None)
    assert kandidaten[1].findtext("notiz") in (None, "")
    # Mehrzeiliger Text bleibt erhalten
    assert "Gaia: G=17.2" in kandidaten[0].findtext("online_info")


def test_xml_wohlgeformt_bei_sonderzeichen(tmp_path):
    pfad = tmp_path / "out.xml"
    export_xml([_zeile(grund='a & b < c > "d"')], pfad)
    # Parse schlaegt fehl, wenn Escaping kaputt waere
    baum = ET.parse(pfad)
    assert baum.getroot().find(".//grund").text == 'a & b < c > "d"'


# --- HTML ----------------------------------------------------------------

def test_html_escaping_und_zeilen(tmp_path):
    pfad = tmp_path / "out.html"
    export_html([_zeile(), _zeile(obj_id="999")], pfad)
    text = pfad.read_text(encoding="utf-8")
    assert "<table>" in text
    # Sonderzeichen escaped
    assert "Test &amp; &lt;Notiz&gt;" in text
    assert "Test & <Notiz>" not in text
    # Newlines werden zu <br>
    assert "SIMBAD: Typ: Star<br>Gaia: G=17.2" in text
    # Zwei Datenzeilen + Kopf
    assert text.count("<tr>") == 3
    assert "Kandidaten: 2" in text


def test_html_leere_liste(tmp_path):
    pfad = tmp_path / "leer.html"
    export_html([], pfad)
    text = pfad.read_text(encoding="utf-8")
    assert "Kandidaten: 0" in text


# --- DB-Restore ----------------------------------------------------------

def _mini_db(pfad, obj_id):
    conn = sqlite3.connect(str(pfad))
    conn.execute("CREATE TABLE kandidaten (obj_id TEXT)")
    conn.execute("INSERT INTO kandidaten VALUES (?)", (obj_id,))
    conn.commit()
    conn.close()


def test_datenbank_datei_ersetzen(tmp_path):
    quelle = tmp_path / "quelle.db"
    ziel = tmp_path / "ziel.db"
    _mini_db(quelle, "neu")
    _mini_db(ziel, "alt")
    # WAL-Reste der Zieldatei simulieren
    (tmp_path / "ziel.db-wal").write_text("rest")
    (tmp_path / "ziel.db-shm").write_text("rest")

    assert datenbank_datei_ersetzen(str(quelle), str(ziel)) is True
    conn = sqlite3.connect(str(ziel))
    assert conn.execute("SELECT obj_id FROM kandidaten").fetchone()[0] == "neu"
    conn.close()
    # WAL/SHM aufgeraeumt
    assert not (tmp_path / "ziel.db-wal").exists()
    assert not (tmp_path / "ziel.db-shm").exists()


def test_datenbank_datei_ersetzen_quelle_fehlt(tmp_path):
    ziel = tmp_path / "ziel.db"
    _mini_db(ziel, "alt")
    assert datenbank_datei_ersetzen(str(tmp_path / "gibts_nicht.db"),
                                    str(ziel)) is False
    # Ziel unveraendert
    conn = sqlite3.connect(str(ziel))
    assert conn.execute("SELECT obj_id FROM kandidaten").fetchone()[0] == "alt"
    conn.close()


def test_datenbank_datei_ersetzen_identisch(tmp_path):
    db = tmp_path / "gleich.db"
    _mini_db(db, "x")
    assert datenbank_datei_ersetzen(str(db), str(db)) is True
