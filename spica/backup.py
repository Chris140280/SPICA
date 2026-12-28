"""Datenbank-Backup fuer SPICA.

Nutzt die SQLite-eigene Backup-API fuer konsistente Sicherungen
auch waehrend die DB in Benutzung ist (WAL-Modus). zusaetzlich
kann ein automatisches Backup beim Start erstellt werden.
"""

#
# SPICA - Survey Pipeline for Identifying Celestial Anomalies
# Copyright (C) 2026 CHFDev - Christian Franke
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#

import logging
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

log = logging.getLogger("spica")


def backup_erstellen(datenbank_pfad: str, backup_ordner: str,
                     max_backups: int = 10) -> Path | None:
    """Erstellt ein konsistentes Backup der SQLite-Datenbank.

    Nutzt die SQLite Backup-API (funktioniert auch bei geoeffneter DB
    im WAL-Modus). Aeltere Backups werden aufgeraeumt.

    Liefert den Pfad zum Backup oder None bei Fehler.
    """
    quelle = Path(datenbank_pfad)
    if not quelle.exists():
        log.warning("Backup: Datenbank nicht gefunden: %s", quelle)
        return None

    ziel_ordner = Path(backup_ordner)
    ziel_ordner.mkdir(parents=True, exist_ok=True)

    zeitstempel = datetime.now().strftime("%Y%m%d_%H%M%S")
    ziel = ziel_ordner / f"spica_backup_{zeitstempel}.db"

    try:
        # SQLite Backup-API: konsistente Kopie auch bei laufendem Betrieb
        quell_conn = sqlite3.connect(str(quelle), timeout=30.0)
        ziel_conn = sqlite3.connect(str(ziel))
        with ziel_conn:
            quell_conn.backup(ziel_conn)
        quell_conn.close()
        ziel_conn.close()

        log.info("Backup erstellt: %s", ziel)
        _raeume_auf(ziel_ordner, max_backups)
        return ziel

    except sqlite3.Error as e:
        log.error("Backup fehlgeschlagen: %s", e)
        return None


def _raeume_auf(backup_ordner: Path, max_backups: int):
    """Loescht aelteste Backups, wenn max_backups ueberschritten."""
    backups = sorted(
        backup_ordner.glob("spica_backup_*.db"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for alt in backups[max_backups:]:
        try:
            alt.unlink()
            log.info("Altes Backup geloescht: %s", alt.name)
        except OSError:
            pass


def backup_wiederherstellen(backup_pfad: str, datenbank_pfad: str) -> bool:
    """Stellt ein Backup wieder her (ueberschreibt die aktuelle DB).

    ACHTUNG: Die aktuelle Datenbank wird dabei ersetzt!
    """
    quelle = Path(backup_pfad)
    if not quelle.exists():
        log.error("Restore: Backup nicht gefunden: %s", quelle)
        return False

    ziel = Path(datenbank_pfad)
    try:
        quell_conn = sqlite3.connect(str(quelle), timeout=30.0)
        ziel_conn = sqlite3.connect(str(ziel))
        with ziel_conn:
            quell_conn.backup(ziel_conn)
        quell_conn.close()
        ziel_conn.close()
        log.info("Backup wiederhergestellt: %s -> %s", quelle, ziel)
        return True
    except sqlite3.Error as e:
        log.error("Restore fehlgeschlagen: %s", e)
        return False


def verfuegbare_backups(backup_ordner: str) -> list[Path]:
    """Listet vorhandene Backups (neueste zuerst)."""
    ordner = Path(backup_ordner)
    if not ordner.exists():
        return []
    return sorted(
        ordner.glob("spica_backup_*.db"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )


def datenbank_datei_ersetzen(quelle_pfad: str, ziel_pfad: str) -> bool:
    """Ersetzt die Zieldatenbank-Datei durch eine andere DB-Datei.

    WICHTIG: Die Ziel-DB muss vor dem Aufruf GESCHLOSSEN sein
    (keine offene SQLite-Verbindung mehr). Fluechtige WAL/SHM-Dateien
    der alten DB werden entfernt, damit kein alter Zustand mitkopiert wird.
    """
    quelle = Path(quelle_pfad)
    ziel = Path(ziel_pfad)
    if not quelle.exists():
        log.error("Restore: Quelldatei nicht gefunden: %s", quelle)
        return False
    try:
        if quelle.resolve() == ziel.resolve():
            return True  # Quelle == Ziel: nichts zu tun
        shutil.copyfile(quelle, ziel)
        for suffix in ("-wal", "-shm"):
            rest = Path(str(ziel) + suffix)
            if rest.exists():
                rest.unlink()
        log.info("Datenbank ersetzt: %s -> %s", quelle, ziel)
        return True
    except OSError as e:
        log.error("Datenbank-Ersetzen fehlgeschlagen: %s", e)
        return False
