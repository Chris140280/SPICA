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


# --- Export pro Kachel -----------------------------------------------------

def test_gruppiere_nach_kachel():
    from spica.exporter import gruppiere_nach_kachel
    rows = [_zeile(obj_id="a", pixel_id=1), _zeile(obj_id="b", pixel_id=1),
            _zeile(obj_id="c", pixel_id=2), _zeile(obj_id="d", pixel_id=None)]
    gruppen = gruppiere_nach_kachel(rows)
    assert set(gruppen) == {1, 2, None}
    assert len(gruppen[1]) == 2
    assert len(gruppen[2]) == 1
    assert len(gruppen[None]) == 1


def test_export_pro_kachel_csv(tmp_path):
    from spica.exporter import export_pro_kachel
    rows = [_zeile(obj_id="a", pixel_id=3519), _zeile(obj_id="b", pixel_id=3519),
            _zeile(obj_id="c", pixel_id=7), _zeile(obj_id="d", pixel_id=None)]
    ordner = tmp_path / "export"
    dateien = export_pro_kachel(rows, ordner, "csv")

    namen = sorted(p.name for p in dateien)
    assert namen == ["index.csv", "kachel_3519.csv", "kachel_7.csv",
                     "ohne_kachel.csv"]
    # Kachel 3519 enthaelt 2 Kandidaten + Kopfzeile
    with open(ordner / "kachel_3519.csv", newline="", encoding="utf-8") as f:
        daten = list(csv.reader(f))
    assert len(daten) == 3
    assert daten[1][0] == "a" and daten[2][0] == "b"
    # Index listet Kacheln mit Anzahlen
    with open(ordner / "index.csv", newline="", encoding="utf-8") as f:
        index = list(csv.reader(f))
    assert index[0] == ["Kachel", "Anzahl", "Datei"]
    assert ["3519", "2", "kachel_3519.csv"] in index
    assert ["7", "1", "kachel_7.csv"] in index
    assert ["", "1", "ohne_kachel.csv"] in index


def test_export_pro_kachel_html_und_xml(tmp_path):
    from spica.exporter import export_pro_kachel
    rows = [_zeile(obj_id="a", pixel_id=3519), _zeile(obj_id="b", pixel_id=7)]

    ordner_html = tmp_path / "html"
    dateien = export_pro_kachel(rows, ordner_html, "html")
    assert (ordner_html / "kachel_3519.html").exists()
    assert (ordner_html / "kachel_7.html").exists()
    assert (ordner_html / "index.csv").exists()
    inhalt = (ordner_html / "kachel_3519.html").read_text(encoding="utf-8")
    assert "Kachel 3519" in inhalt and "a" in inhalt
    assert len(dateien) == 3  # 2 Kachel-Dateien + Index

    ordner_xml = tmp_path / "xml"
    export_pro_kachel(rows, ordner_xml, "xml")
    baum = ET.parse(ordner_xml / "kachel_3519.xml")
    wurzel = baum.getroot()
    assert wurzel.tag == "spica"
    assert wurzel.find("kandidaten").get("anzahl") == "1"


def test_export_pro_kachel_leer(tmp_path):
    """Ohne Kandidaten wird nur der Index geschrieben (mit Kopfzeile)."""
    from spica.exporter import export_pro_kachel
    dateien = export_pro_kachel([], tmp_path / "leer", "csv")
    assert [p.name for p in dateien] == ["index.csv"]
