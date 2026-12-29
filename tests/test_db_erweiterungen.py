"""Tests fuer die DB-Erweiterungen (SkyBoT-/Alert-Spalten, Migration, Statistik)."""

import sqlite3

import pytest

from spica.db import Datenbank


def _db(tmp_path):
    return Datenbank(str(tmp_path / "test.db"))


def _kandidat_einfuegen(db, obj_id="123"):
    db.kandidat_einfuegen_batch([
        (obj_id, 10.0, 20.0, 18.0, 17.5, 17.0, 0, 1,
         1, 1, 1, 1, 1, 1, 0, 0, 0, "luecke:gaia", 0.5, 0.3),
    ])


def test_neue_spalten_vorhanden(tmp_path):
    db = _db(tmp_path)
    try:
        _kandidat_einfuegen(db)
        row = db.kandidat_nach_id(1)
        assert row["skybot_geprueft"] == 0
        assert row["alerts_geprueft"] == 0
        assert row["alerts_aktiv"] == 0
        assert row["alerts_info"] == ""
    finally:
        db.close()


def test_migration_zieht_spalten_bei_altdb_nach(tmp_path):
    # Alt-DB ohne die neuen Spalten bauen (mit den Original-Spalten,
    # die auch die Indizes benoetigen)
    pfad = tmp_path / "alt.db"
    conn = sqlite3.connect(str(pfad))
    conn.execute("""CREATE TABLE kandidaten (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        obj_id TEXT NOT NULL UNIQUE,
        ra REAL NOT NULL, dec REAL NOT NULL,
        mag_g REAL, mag_r REAL, mag_i REAL,
        verworfen INTEGER NOT NULL DEFAULT 0,
        simbad_geprueft INTEGER NOT NULL DEFAULT 0,
        gaia_geprueft INTEGER NOT NULL DEFAULT 0,
        ned_geprueft INTEGER NOT NULL DEFAULT 0,
        mensch_status TEXT NOT NULL DEFAULT 'offen')""")
    conn.execute("""CREATE TABLE kacheln (
        pixel_id INTEGER PRIMARY KEY, nside INTEGER NOT NULL,
        status TEXT NOT NULL, nachricht TEXT NOT NULL DEFAULT '',
        simbad_geprueft INTEGER NOT NULL DEFAULT 0,
        zeitstempel TEXT NOT NULL DEFAULT (datetime('now')))""")
    conn.commit()
    conn.close()

    db = Datenbank(str(pfad))  # oeffnet und migriert
    try:
        spalten = {row["name"] for row in db.conn.execute(
            "PRAGMA table_info(kandidaten)")}
        assert {"skybot_geprueft", "alerts_geprueft",
                "alerts_aktiv", "alerts_info"} <= spalten
    finally:
        db.close()


def test_offene_kandidaten_fuer_skybot_und_alerts(tmp_path):
    db = _db(tmp_path)
    try:
        _kandidat_einfuegen(db, "111")
        _kandidat_einfuegen(db, "222")
        assert len(db.offene_kandidaten("skybot")) == 2
        assert len(db.offene_kandidaten("alerts")) == 2

        db.kandidat_pruefung_aktualisieren(1, skybot_geprueft=True)
        assert len(db.offene_kandidaten("skybot")) == 1
        assert len(db.offene_kandidaten("alerts")) == 2
    finally:
        db.close()


def test_alerts_setzen(tmp_path):
    db = _db(tmp_path)
    try:
        _kandidat_einfuegen(db)
        db.alerts_setzen(1, aktiv=True, info="Aktiv in ALeRCE (3)")
        row = db.kandidat_nach_id(1)
        assert row["alerts_geprueft"] == 1
        assert row["alerts_aktiv"] == 1
        assert row["alerts_info"] == "Aktiv in ALeRCE (3)"
        # damit ist der Kandidat nicht mehr offen fuer Alerts
        assert len(db.offene_kandidaten("alerts")) == 0
    finally:
        db.close()


def test_statistik_enthaelt_neue_schluessel(tmp_path):
    db = _db(tmp_path)
    try:
        db.markiere_kachel(1, 64, "UEBERSPRUNGEN", "|b| < 15")
        _kandidat_einfuegen(db)
        stats = db.statistik()
        assert stats["kacheln_uebersprungen"] == 1
        assert stats["skybot_nachpruefung_offen"] == 1
        assert stats["kandidaten_aktiv_alerts"] == 0
        db.alerts_setzen(1, aktiv=True, info="x")
        assert db.statistik()["kandidaten_aktiv_alerts"] == 1
    finally:
        db.close()


def test_fehler_zaehler_zaehlt_und_resettet(tmp_path):
    db = _db(tmp_path)
    try:
        db.markiere_kachel(1, 64, "FEHLER", "504")
        db.markiere_kachel(1, 64, "FEHLER", "504")
        row = db.kachel_status(1, 64)
        assert row["fehler_zaehler"] == 2
        # Erfolg setzt den Zaehler zurueck
        db.markiere_kachel(1, 64, "FERTIG", "ok")
        row = db.kachel_status(1, 64)
        assert row["fehler_zaehler"] == 0
        # Neuer Fehler nach Erfolg zaehlt wieder ab 1
        db.markiere_kachel(1, 64, "FEHLER", "timeout")
        assert db.kachel_status(1, 64)["fehler_zaehler"] == 1
    finally:
        db.close()


def test_migration_zieht_fehler_zaehler_bei_altdb_nach(tmp_path):
    pfad = tmp_path / "alt.db"
    conn = sqlite3.connect(str(pfad))
    conn.execute("""CREATE TABLE kacheln (
        pixel_id INTEGER PRIMARY KEY, nside INTEGER NOT NULL,
        status TEXT NOT NULL, nachricht TEXT NOT NULL DEFAULT '',
        simbad_geprueft INTEGER NOT NULL DEFAULT 0,
        zeitstempel TEXT NOT NULL DEFAULT (datetime('now')))""")
    conn.execute("""CREATE TABLE kandidaten (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        obj_id TEXT NOT NULL UNIQUE,
        ra REAL NOT NULL, dec REAL NOT NULL,
        mag_g REAL, mag_r REAL, mag_i REAL,
        verworfen INTEGER NOT NULL DEFAULT 0,
        simbad_geprueft INTEGER NOT NULL DEFAULT 0,
        gaia_geprueft INTEGER NOT NULL DEFAULT 0,
        ned_geprueft INTEGER NOT NULL DEFAULT 0,
        mensch_status TEXT NOT NULL DEFAULT 'offen')""")
    conn.commit()
    conn.close()

    db = Datenbank(str(pfad))
    try:
        spalten = {row["name"] for row in db.conn.execute(
            "PRAGMA table_info(kacheln)")}
        assert "fehler_zaehler" in spalten
        # bestehender Eintrag bleibt lesbar, Zaehler startet bei 0
        db.markiere_kachel(7, 64, "FEHLER", "alt")
        assert db.kachel_status(7, 64)["fehler_zaehler"] == 1
    finally:
        db.close()