"""SQLite-Zustandsdatenbank fuer SPICA.

Tabellen:
  kacheln    - Scan-Fortschritt pro HEALPix-Kachel (Resume nach Absturz)
  kandidaten - gefundene, unklassifizierte Objekte samt Pruefstatus,
               Gruenden, Sichtungszaehlung und menschlichem Review-Status

Die Datenbank laeuft im WAL-Modus (parallele Leser, ein Schreiber mit
busy_timeout) und migriert aeltere Schemata automatisch beim Oeffnen.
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

import json
import sqlite3
from pathlib import Path


SCHEMA = """
CREATE TABLE IF NOT EXISTS kacheln (
    pixel_id        INTEGER PRIMARY KEY,
    nside           INTEGER NOT NULL,
    status          TEXT NOT NULL,
    nachricht       TEXT NOT NULL DEFAULT '',
    simbad_geprueft INTEGER NOT NULL DEFAULT 0,
    fehler_zaehler  INTEGER NOT NULL DEFAULT 0,
    zeitstempel     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS kandidaten (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    obj_id          TEXT NOT NULL UNIQUE,
    ra              REAL NOT NULL,
    dec             REAL NOT NULL,
    mag_g           REAL,
    mag_r           REAL,
    mag_i           REAL,
    erweitert       INTEGER NOT NULL DEFAULT 0,
    pixel_id        INTEGER NOT NULL,
    simbad_geprueft INTEGER NOT NULL DEFAULT 0,
    gaia_geprueft   INTEGER NOT NULL DEFAULT 0,
    ned_geprueft    INTEGER NOT NULL DEFAULT 0,
    allwise_geprueft INTEGER NOT NULL DEFAULT 0,
    twomass_geprueft INTEGER NOT NULL DEFAULT 0,
    sdss_geprueft   INTEGER NOT NULL DEFAULT 0,
    catwise_geprueft INTEGER NOT NULL DEFAULT 0,
    vlass_geprueft  INTEGER NOT NULL DEFAULT 0,
    erosita_geprueft INTEGER NOT NULL DEFAULT 0,
    verworfen       INTEGER NOT NULL DEFAULT 0,
    verworfen_grund TEXT NOT NULL DEFAULT '',
    grund           TEXT NOT NULL DEFAULT '',
    farb_gr         REAL,
    farb_ri         REAL,
    variabel        INTEGER NOT NULL DEFAULT 0,
    var_std         REAL,
    var_chi2        REAL,
    var_stetson     REAL,
    var_p           REAL,
    var_q           REAL,
    farb_d          REAL,
    farb_p          REAL,
    farb_q          REAL,
    ps1_infoflag    INTEGER,
    n_filter        INTEGER,
    fremdsurvey_geprueft INTEGER NOT NULL DEFAULT 0,
    fremdsurvey_info TEXT NOT NULL DEFAULT '',
    checkliste      TEXT NOT NULL DEFAULT '',
    zweit_status    TEXT NOT NULL DEFAULT '',
    zweit_pruefer   TEXT NOT NULL DEFAULT '',
    zweit_zeitpunkt TEXT NOT NULL DEFAULT '',
    sichtungen      INTEGER NOT NULL DEFAULT 1,
    erste_sichtung  TEXT NOT NULL DEFAULT (datetime('now')),
    letzte_sichtung TEXT NOT NULL DEFAULT (datetime('now')),
    mensch_status   TEXT NOT NULL DEFAULT 'offen',
    notiz           TEXT NOT NULL DEFAULT '',
    cutout_pfad     TEXT,
    online_info     TEXT,
    online_info_abgerufen TEXT,
    pm_ra           REAL,
    pm_dec          REAL,
    tns_geprueft    INTEGER NOT NULL DEFAULT 0,
    tns_name        TEXT NOT NULL DEFAULT '',
    skybot_geprueft INTEGER NOT NULL DEFAULT 0,
    alerts_geprueft INTEGER NOT NULL DEFAULT 0,
    alerts_aktiv    INTEGER NOT NULL DEFAULT 0,
    alerts_info     TEXT NOT NULL DEFAULT '',
    erstellt        TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS katalog_versionen (
    katalog         TEXT PRIMARY KEY,
    version         TEXT NOT NULL,
    abgerufen       TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS kachel_locus (
    pixel_id        INTEGER NOT NULL,
    nside           INTEGER NOT NULL,
    locus_gr        REAL NOT NULL,
    locus_ri        REAL NOT NULL,
    kov_gr_gr       REAL NOT NULL,
    kov_ri_ri       REAL NOT NULL,
    kov_gr_ri       REAL NOT NULL,
    n_sterne        INTEGER NOT NULL,
    geschaetzt      TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (pixel_id, nside)
);

CREATE TABLE IF NOT EXISTS review_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    kandidat_id     INTEGER NOT NULL,
    zeitpunkt       TEXT NOT NULL DEFAULT (datetime('now')),
    pruefer         TEXT NOT NULL DEFAULT '',
    aktion          TEXT NOT NULL,
    status_vorher   TEXT NOT NULL DEFAULT '',
    status_nachher  TEXT NOT NULL DEFAULT '',
    notiz           TEXT NOT NULL DEFAULT ''
);

"""

# Indizes erst NACH der Migration anlegen (Spalten koennen in Alt-DBs fehlen)
INDIZES = """
CREATE INDEX IF NOT EXISTS idx_kandidaten_offen
    ON kandidaten (verworfen, simbad_geprueft, gaia_geprueft, ned_geprueft);
CREATE INDEX IF NOT EXISTS idx_kandidaten_review
    ON kandidaten (mensch_status, verworfen);
CREATE INDEX IF NOT EXISTS idx_kandidaten_mag
    ON kandidaten (COALESCE(mag_r, mag_g, mag_i));
"""

# Spalten, die bei aelteren Datenbanken per ALTER TABLE nachgezogen werden
MIGRATION_SPALTEN = {
    "kacheln": {
        "fehler_zaehler": "INTEGER NOT NULL DEFAULT 0",
    },
    "kandidaten": {
        "allwise_geprueft": "INTEGER NOT NULL DEFAULT 0",
        "twomass_geprueft": "INTEGER NOT NULL DEFAULT 0",
        "sdss_geprueft": "INTEGER NOT NULL DEFAULT 0",
        "catwise_geprueft": "INTEGER NOT NULL DEFAULT 0",
        "vlass_geprueft": "INTEGER NOT NULL DEFAULT 0",
        "erosita_geprueft": "INTEGER NOT NULL DEFAULT 0",
        "grund": "TEXT NOT NULL DEFAULT ''",
        "farb_gr": "REAL",
        "farb_ri": "REAL",
        "variabel": "INTEGER NOT NULL DEFAULT 0",
        "var_std": "REAL",
        "var_chi2": "REAL",
        "var_stetson": "REAL",
        "var_p": "REAL",
        "var_q": "REAL",
        "farb_d": "REAL",
        "farb_p": "REAL",
        "farb_q": "REAL",
        "ps1_infoflag": "INTEGER",
        "n_filter": "INTEGER",
        "fremdsurvey_geprueft": "INTEGER NOT NULL DEFAULT 0",
        "fremdsurvey_info": "TEXT NOT NULL DEFAULT ''",
        "checkliste": "TEXT NOT NULL DEFAULT ''",
        "zweit_status": "TEXT NOT NULL DEFAULT ''",
        "zweit_pruefer": "TEXT NOT NULL DEFAULT ''",
        "zweit_zeitpunkt": "TEXT NOT NULL DEFAULT ''",
        "sichtungen": "INTEGER NOT NULL DEFAULT 1",
        "erste_sichtung": "TEXT NOT NULL DEFAULT ''",
        "letzte_sichtung": "TEXT NOT NULL DEFAULT ''",
        "mensch_status": "TEXT NOT NULL DEFAULT 'offen'",
        "notiz": "TEXT NOT NULL DEFAULT ''",
        "online_info": "TEXT",
        "online_info_abgerufen": "TEXT",
        "pm_ra": "REAL",
        "pm_dec": "REAL",
        "tns_geprueft": "INTEGER NOT NULL DEFAULT 0",
        "tns_name": "TEXT NOT NULL DEFAULT ''",
        "skybot_geprueft": "INTEGER NOT NULL DEFAULT 0",
        "alerts_geprueft": "INTEGER NOT NULL DEFAULT 0",
        "alerts_aktiv": "INTEGER NOT NULL DEFAULT 0",
        "alerts_info": "TEXT NOT NULL DEFAULT ''",
    },
}


class Datenbank:
    def __init__(self, pfad: str):
        pfad = Path(pfad)
        pfad.parent.mkdir(parents=True, exist_ok=True)
        # timeout = busy_timeout: bei parallelen Schreibern warten statt Fehler
        self.conn = sqlite3.connect(str(pfad), timeout=30.0)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA busy_timeout=30000")
        self.conn.executescript(SCHEMA)
        self._migriere()
        self.conn.executescript(INDIZES)
        # Pixel-Index nur anlegen, wenn die Spalte existiert - sehr alte
        # Datenbanken haben pixel_id noch nicht (gehoert nicht zur Migration).
        spalten = {row["name"] for row in self.conn.execute(
            "PRAGMA table_info(kandidaten)")}
        if "pixel_id" in spalten:
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_kandidaten_pixel "
                "ON kandidaten (verworfen, pixel_id)")
        self.conn.commit()

    def _migriere(self):
        """Fehlende Spalten in bestehenden Datenbanken nachziehen."""
        for tabelle, spalten in MIGRATION_SPALTEN.items():
            vorhanden = {row["name"] for row in self.conn.execute(
                f"PRAGMA table_info({tabelle})")}
            for name, typ in spalten.items():
                if name not in vorhanden:
                    self.conn.execute(
                        f"ALTER TABLE {tabelle} ADD COLUMN {name} {typ}")

    def close(self):
        self.conn.close()

    # --- Katalog-Versionen (Reproduzierbarkeit) ---------------------------

    def katalog_version_registrieren(self, katalog: str, version: str):
        """Protokolliert, welche Katalogversion bei einer Abfrage stand."""
        self.conn.execute(
            """INSERT INTO katalog_versionen (katalog, version, abgerufen)
               VALUES (?, ?, datetime('now'))
               ON CONFLICT(katalog) DO UPDATE SET
                   version=excluded.version, abgerufen=excluded.abgerufen""",
            (katalog, version))
        self.conn.commit()

    def katalog_versionen(self) -> dict[str, tuple[str, str]]:
        """Liefert {katalog: (version, abgerufen)} aller registrierten Kataloge."""
        cur = self.conn.execute(
            "SELECT katalog, version, abgerufen FROM katalog_versionen")
        return {r["katalog"]: (r["version"], r["abgerufen"]) for r in cur}

    # --- Kacheln ---------------------------------------------------------

    def kachel_status(self, pixel_id: int, nside: int):
        """Liefert die Status-Zeile der Kachel oder None, wenn noch nicht bearbeitet."""
        cur = self.conn.execute(
            "SELECT * FROM kacheln WHERE pixel_id = ? AND nside = ?",
            (pixel_id, nside),
        )
        return cur.fetchone()

    def markiere_kachel(self, pixel_id: int, nside: int, status: str,
                        nachricht: str = "", simbad_geprueft: bool = False):
        """Markiert eine Kachel. Bei Status FEHLER wird der fehler_zaehler
        erhoeht (Basis fuer den Backoff im Crawler), bei jedem anderen
        Status auf 0 zurueckgesetzt. ACHTUNG: 'FEHLER' muss zu
        crawler.STATUS_FEHLER passen."""
        fehler = 1 if status == "FEHLER" else 0
        self.conn.execute(
            """INSERT INTO kacheln (pixel_id, nside, status, nachricht, simbad_geprueft, fehler_zaehler, zeitstempel)
               VALUES (?, ?, ?, ?, ?, ?, datetime('now'))
               ON CONFLICT(pixel_id) DO UPDATE SET
                   nside=excluded.nside, status=excluded.status,
                   nachricht=excluded.nachricht,
                   simbad_geprueft=excluded.simbad_geprueft,
                   fehler_zaehler = CASE WHEN excluded.status = 'FEHLER'
                                          THEN kacheln.fehler_zaehler + 1
                                          ELSE 0 END,
                   zeitstempel=excluded.zeitstempel""",
            (pixel_id, nside, status, nachricht, int(simbad_geprueft), fehler),
        )
        self.conn.commit()

    def markiere_kacheln_batch(self, eintraege: list[tuple]):
        """Markiert viele Kacheln in einem Commit (fuer den Scan-Vorfilter).

        eintraege: Tupel (pixel_id, nside, status, nachricht). Der
        fehler_zaehler wird auf 0 gesetzt (gefilterte Kacheln sind keine
        Fehler) - muss zu markiere_kachel passen."""
        if not eintraege:
            return
        self.conn.executemany(
            """INSERT INTO kacheln (pixel_id, nside, status, nachricht, simbad_geprueft, fehler_zaehler, zeitstempel)
               VALUES (?, ?, ?, ?, 0, 0, datetime('now'))
               ON CONFLICT(pixel_id) DO UPDATE SET
                   nside=excluded.nside, status=excluded.status,
                   nachricht=excluded.nachricht,
                   fehler_zaehler=0,
                   zeitstempel=excluded.zeitstempel""",
            eintraege)
        self.conn.commit()

    # --- Kandidaten ------------------------------------------------------

    def bekannte_obj_ids(self, obj_ids: list[str]) -> set[str]:
        """Liefert die Teilmenge der obj_ids, die schon in der DB existieren."""
        bekannt = set()
        for i in range(0, len(obj_ids), 500):
            chunk = obj_ids[i:i + 500]
            platzhalter = ",".join("?" * len(chunk))
            cur = self.conn.execute(
                f"SELECT obj_id FROM kandidaten WHERE obj_id IN ({platzhalter})",
                chunk)
            bekannt.update(row["obj_id"] for row in cur.fetchall())
        return bekannt

    def kandidat_einfuegen_batch(self, eintraege: list[tuple]) -> tuple[int, int]:
        """Fuegt Kandidaten ein und zaehlt Sichtungen bestehender hoch.

        eintraege: Tupel (obj_id, ra, dec, mag_g, mag_r, mag_i, erweitert,
                          pixel_id, simbad_ok, gaia_ok, ned_ok,
                          allwise_ok, twomass_ok, sdss_ok,
                          catwise_ok, vlass_ok, erosita_ok,
                          grund, farb_gr, farb_ri)
        Liefert (neu_eingefuegt, bestehende_aktualisiert).
        """
        if not eintraege:
            return 0, 0

        obj_ids = [e[0] for e in eintraege]
        bekannt = self.bekannte_obj_ids(obj_ids)

        neue = [e for e in eintraege if e[0] not in bekannt]
        bestehende = [e for e in eintraege if e[0] in bekannt]

        if neue:
            self.conn.executemany(
                """INSERT OR IGNORE INTO kandidaten
                   (obj_id, ra, dec, mag_g, mag_r, mag_i, erweitert, pixel_id,
                    simbad_geprueft, gaia_geprueft, ned_geprueft,
                    allwise_geprueft, twomass_geprueft, sdss_geprueft,
                    catwise_geprueft, vlass_geprueft, erosita_geprueft,
                    grund, farb_gr, farb_ri)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                neue)
        if bestehende:
            self.conn.executemany(
                """UPDATE kandidaten SET
                       sichtungen = sichtungen + 1,
                       letzte_sichtung = datetime('now')
                   WHERE obj_id = ?""",
                [(e[0],) for e in bestehende])
        self.conn.commit()
        return len(neue), len(bestehende)

    def kandidaten_ohne_cutout(self, pixel_id: int, limit: int):
        """Kandidaten der Kachel ohne Cutout, die hellsten zuerst."""
        cur = self.conn.execute(
            """SELECT id, obj_id, ra, dec FROM kandidaten
               WHERE pixel_id = ? AND verworfen = 0 AND cutout_pfad IS NULL
               ORDER BY mag_r IS NULL, mag_r ASC
               LIMIT ?""",
            (pixel_id, limit),
        )
        return cur.fetchall()

    def top_kandidaten_ohne_cutout(self, limit: int):
        """Aktivste Kandidaten ohne Cutout, die hellsten zuerst (ueber alle Kacheln)."""
        cur = self.conn.execute(
            """SELECT id, obj_id, ra, dec, pixel_id FROM kandidaten
               WHERE verworfen = 0 AND cutout_pfad IS NULL
               ORDER BY mag_r IS NULL, mag_r ASC
               LIMIT ?""",
            (limit,),
        )
        return cur.fetchall()

    def setze_cutout_pfad(self, kandidat_id: int, pfad: str):
        self.conn.execute(
            "UPDATE kandidaten SET cutout_pfad = ? WHERE id = ?",
            (pfad, kandidat_id),
        )
        self.conn.commit()

    def kandidat_verwerfen(self, kandidat_id: int, grund: str):
        self.conn.execute(
            "UPDATE kandidaten SET verworfen = 1, verworfen_grund = ? WHERE id = ?",
            (grund, kandidat_id),
        )
        self.conn.commit()

    def kandidat_pruefung_aktualisieren(self, kandidat_id: int, **flags):
        """Setzt z. B. simbad_geprueft=1 nach einer spaeteren Nachpruefung."""
        erlaubt = {"simbad_geprueft", "gaia_geprueft", "ned_geprueft",
                   "allwise_geprueft", "twomass_geprueft", "sdss_geprueft",
                   "catwise_geprueft", "vlass_geprueft", "erosita_geprueft",
                   "skybot_geprueft", "alerts_geprueft"}
        sets = ", ".join(f"{k} = ?" for k in flags if k in erlaubt)
        werte = [int(v) for k, v in flags.items() if k in erlaubt]
        if not sets:
            return
        self.conn.execute(
            f"UPDATE kandidaten SET {sets} WHERE id = ?",
            (*werte, kandidat_id),
        )
        self.conn.commit()

    # --- Menschlicher Review ---------------------------------------------

    def review_setzen(self, kandidat_id: int, status: str, notiz: str | None = None,
                      pruefer: str = ""):
        """Status: 'offen', 'interessant' oder 'verworfen'.

        Jede Aenderung wird im review_log (Audit-Trail) protokolliert.
        """
        if status not in ("offen", "interessant", "verworfen"):
            raise ValueError(f"Ungueltiger Review-Status: {status}")
        vorher = self.conn.execute(
            "SELECT mensch_status FROM kandidaten WHERE id = ?",
            (kandidat_id,)).fetchone()
        status_vorher = vorher["mensch_status"] if vorher else ""
        if notiz is None:
            self.conn.execute(
                "UPDATE kandidaten SET mensch_status = ? WHERE id = ?",
                (status, kandidat_id))
        else:
            self.conn.execute(
                "UPDATE kandidaten SET mensch_status = ?, notiz = ? WHERE id = ?",
                (status, notiz, kandidat_id))
        self.conn.commit()
        self._review_log(kandidat_id, pruefer, "status",
                         status_vorher, status, notiz or "")

    def _review_log(self, kandidat_id: int, pruefer: str, aktion: str,
                    status_vorher: str, status_nachher: str, notiz: str = ""):
        """Schreibt einen Audit-Trail-Eintrag ins review_log."""
        self.conn.execute(
            """INSERT INTO review_log
                   (kandidat_id, pruefer, aktion, status_vorher,
                    status_nachher, notiz)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (kandidat_id, pruefer, aktion, status_vorher, status_nachher, notiz))
        self.conn.commit()

    def review_log_eintraege(self, kandidat_id: int | None = None,
                             limit: int = 500):
        """Audit-Trail-Eintraege (neueste zuerst), optional je Kandidat."""
        sql = "SELECT * FROM review_log"
        params: list = []
        if kandidat_id is not None:
            sql += " WHERE kandidat_id = ?"
            params.append(kandidat_id)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        return self.conn.execute(sql, params).fetchall()

    def checkliste_setzen(self, kandidat_id: int, checked: list[str]):
        """Speichert die abgehakten Checklisten-Punkte (JSON) + Log-Eintrag."""
        self.conn.execute(
            "UPDATE kandidaten SET checkliste = ? WHERE id = ?",
            (json.dumps(sorted(checked)), kandidat_id))
        self.conn.commit()
        self._review_log(kandidat_id, "", "checkliste", "", "",
                         f"{len(checked)} Punkte abgehakt")

    def zweit_review_setzen(self, kandidat_id: int, status: str, pruefer: str):
        """Zweitpruefung mit eigenem Status und Pruefer-Namen."""
        if status not in ("offen", "interessant", "verworfen"):
            raise ValueError(f"Ungueltiger Review-Status: {status}")
        self.conn.execute(
            """UPDATE kandidaten SET zweit_status = ?, zweit_pruefer = ?,
                   zweit_zeitpunkt = datetime('now') WHERE id = ?""",
            (status, pruefer, kandidat_id))
        self.conn.commit()
        self._review_log(kandidat_id, pruefer, "zweitreview", "", status)

    def zweit_vergleiche(self) -> list[tuple[str, str]]:
        """(Ersturteil, Zweiturteil)-Paare fuer Cohen's Kappa."""
        cur = self.conn.execute(
            """SELECT mensch_status, zweit_status FROM kandidaten
               WHERE zweit_status != '' AND mensch_status != ''""")
        return [(r["mensch_status"], r["zweit_status"]) for r in cur]

    def notiz_setzen(self, kandidat_id: int, notiz: str):
        self.conn.execute(
            "UPDATE kandidaten SET notiz = ? WHERE id = ?",
            (notiz, kandidat_id))
        self.conn.commit()

    def variabel_setzen(self, kandidat_id: int, std: float,
                        chi2: float | None = None,
                        stetson: float | None = None,
                        p: float | None = None):
        """Speichert Variabilitaet mit optionalen Signifikanzkennzahlen."""
        self.conn.execute(
            """UPDATE kandidaten SET variabel = 1, var_std = ?,
                   var_chi2 = COALESCE(?, var_chi2),
                   var_stetson = COALESCE(?, var_stetson),
                   var_p = COALESCE(?, var_p)
               WHERE id = ?""",
            (std, chi2, stetson, p, kandidat_id))
        self.conn.commit()

    def var_p_setzen(self, kandidat_id: int, p: float):
        """Speichert den Chi²-p-Wert eines Variabilitaets-Tests."""
        self.conn.execute(
            "UPDATE kandidaten SET var_p = ? WHERE id = ?",
            (p, kandidat_id))
        self.conn.commit()

    def online_info_setzen(self, kandidat_id: int, info: str,
                           pm_ra: float | None = None, pm_dec: float | None = None):
        """Speichert die Online-Info (SIMBAD/NED/Gaia) und optional Eigenbewegung."""
        self.conn.execute(
            """UPDATE kandidaten SET online_info = ?,
                   online_info_abgerufen = datetime('now'),
                   pm_ra = COALESCE(?, pm_ra),
                   pm_dec = COALESCE(?, pm_dec)
               WHERE id = ?""",
            (info, pm_ra, pm_dec, kandidat_id))
        self.conn.commit()

    def tns_setzen(self, kandidat_id: int, name: str):
        """Speichert das TNS-Ergebnis (Name leer = kein Treffer)."""
        self.conn.execute(
            "UPDATE kandidaten SET tns_geprueft = 1, tns_name = ? WHERE id = ?",
            (name, kandidat_id))
        self.conn.commit()

    def alerts_setzen(self, kandidat_id: int, aktiv: bool, info: str):
        """Speichert das Alert-Stream-Ergebnis (ALeRCE/Fink)."""
        self.conn.execute(
            """UPDATE kandidaten SET alerts_geprueft = 1, alerts_aktiv = ?,
                   alerts_info = ? WHERE id = ?""",
            (int(aktiv), info, kandidat_id))
        self.conn.commit()

    # --- Stellarer Lokkus pro Kachel (datengeschaetzt, gecacht) -----------

    def locus_speichern(self, pixel_id: int, nside: int, locus: dict):
        """Cacht eine Lokkus-Schaetzung (Dict aus locus.schaetze_locus)."""
        kov = locus["kov"]
        self.conn.execute(
            """INSERT INTO kachel_locus
                   (pixel_id, nside, locus_gr, locus_ri,
                    kov_gr_gr, kov_ri_ri, kov_gr_ri, n_sterne, geschaetzt)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
               ON CONFLICT(pixel_id, nside) DO UPDATE SET
                   locus_gr=excluded.locus_gr, locus_ri=excluded.locus_ri,
                   kov_gr_gr=excluded.kov_gr_gr, kov_ri_ri=excluded.kov_ri_ri,
                   kov_gr_ri=excluded.kov_gr_ri, n_sterne=excluded.n_sterne,
                   geschaetzt=excluded.geschaetzt""",
            (pixel_id, nside, locus["gr"], locus["ri"],
             kov[0][0], kov[1][1], kov[0][1], int(locus["n"])))
        self.conn.commit()

    def locus_laden(self, pixel_id: int, nside: int):
        """Liefert die gecachte Lokkus-Zeile der Kachel oder None."""
        cur = self.conn.execute(
            "SELECT * FROM kachel_locus WHERE pixel_id = ? AND nside = ?",
            (pixel_id, nside))
        return cur.fetchone()

    # --- Signifikanzwerte & FDR-q-Werte ------------------------------------

    def farb_signifikanz_setzen_batch(self, eintraege: list[tuple]):
        """Speichert (obj_id, farb_d, farb_p) fuer viele Kandidaten.

        None-Werte (nicht berechenbar) ueberschreiben bestehende Werte
        nicht (COALESCE), damit spaetere Nachpruefungen nichts verlieren.
        """
        if not eintraege:
            return
        self.conn.executemany(
            """UPDATE kandidaten SET
                   farb_d = COALESCE(?, farb_d),
                   farb_p = COALESCE(?, farb_p)
               WHERE obj_id = ?""",
            [(d, p, oid) for oid, d, p in eintraege])
        self.conn.commit()

    def signifikanz_werte(self):
        """(id, farb_p, var_p) aller aktiven Kandidaten (FDR-Familien)."""
        cur = self.conn.execute(
            """SELECT id, farb_p, var_p FROM kandidaten
               WHERE verworfen = 0""")
        return cur.fetchall()

    def q_werte_setzen_batch(self, eintraege: list[tuple], spalte: str):
        """Schreibt FDR-q-Werte; spalte muss 'farb_q' oder 'var_q' sein."""
        if spalte not in ("farb_q", "var_q"):
            raise ValueError(f"Ungueltige q-Spalte: {spalte}")
        if not eintraege:
            return
        self.conn.executemany(
            f"UPDATE kandidaten SET {spalte} = ? WHERE id = ?",
            [(q, kid) for kid, q in eintraege])
        self.conn.commit()

    # --- Zusatzpruefungen (PS1-Qualitaetsflags, Multi-Filter) -------------

    def kandidat_zusatz_setzen(self, obj_id: str, **felder):
        """Setzt Zusatzfelder (ps1_infoflag, n_filter) ueber die obj_id."""
        erlaubt = {"ps1_infoflag", "n_filter"}
        sets = ", ".join(f"{k} = ?" for k in felder if k in erlaubt)
        werte = [v for k, v in felder.items() if k in erlaubt]
        if not sets:
            return
        self.conn.execute(
            f"UPDATE kandidaten SET {sets} WHERE obj_id = ?",
            (*werte, obj_id))
        self.conn.commit()

    def grund_vermerken(self, obj_id: str, text: str):
        """Haengt einen Grund-Text an den bestehenden grund-String an."""
        self.conn.execute(
            """UPDATE kandidaten SET grund = CASE WHEN grund = '' THEN ?
                   ELSE grund || ',' || ? END WHERE obj_id = ?""",
            (text, text, obj_id))
        self.conn.commit()

    def verwerfen_nach_obj_id(self, obj_id: str, grund: str):
        """Verwirft einen Kandidaten ueber die obj_id (fuer Zusatzpruefungen)."""
        self.conn.execute(
            """UPDATE kandidaten SET verworfen = 1, verworfen_grund = ?
               WHERE obj_id = ?""",
            (grund, obj_id))
        self.conn.commit()

    def fremdsurvey_setzen(self, kandidat_id: int, info: str,
                           getroffen: bool = False, grund: str = ""):
        """Speichert das Fremdsurvey-Ergebnis; Treffer verwirft den Kandidaten."""
        if getroffen:
            self.conn.execute(
                """UPDATE kandidaten SET fremdsurvey_geprueft = 1,
                       fremdsurvey_info = ?, verworfen = 1, verworfen_grund = ?
                   WHERE id = ?""",
                (info, grund, kandidat_id))
        else:
            self.conn.execute(
                """UPDATE kandidaten SET fremdsurvey_geprueft = 1,
                       fremdsurvey_info = ? WHERE id = ?""",
                (info, kandidat_id))
        self.conn.commit()

    # --- Abfragen fuer GUI/Reports ----------------------------------------

    def kandidaten_fuer_liste(self, nur_ausgedehnt: bool = False,
                              max_mag: float | None = None, limit: int = 500,
                              mensch_status: str | None = None,
                              nur_variable: bool = False):
        """Kandidaten fuer die GUI-Liste (hellste zuerst, mit Filtern)."""
        sql = """SELECT id, obj_id, ra, dec, mag_g, mag_r, mag_i, erweitert,
                        pixel_id, simbad_geprueft, gaia_geprueft, ned_geprueft,
                        allwise_geprueft, twomass_geprueft, sdss_geprueft,
                        catwise_geprueft, vlass_geprueft, erosita_geprueft,
                        grund, farb_gr, farb_ri, variabel, var_std, sichtungen,
                        mensch_status, notiz, cutout_pfad,
                        online_info, online_info_abgerufen, pm_ra, pm_dec,
                        tns_geprueft, tns_name, n_filter, ps1_infoflag,
                        erste_sichtung
                 FROM kandidaten WHERE verworfen = 0"""
        params: list = []
        if nur_ausgedehnt:
            sql += " AND erweitert = 1"
        if nur_variable:
            sql += " AND variabel = 1"
        if mensch_status:
            sql += " AND mensch_status = ?"
            params.append(mensch_status)
        if max_mag is not None:
            sql += " AND COALESCE(mag_r, mag_g, mag_i) <= ?"
            params.append(max_mag)
        sql += (" ORDER BY COALESCE(mag_r, mag_g, mag_i) IS NULL,"
                " COALESCE(mag_r, mag_g, mag_i) ASC LIMIT ?")
        params.append(limit)
        return self.conn.execute(sql, params).fetchall()

    def kandidat_nach_id(self, kandidat_id: int):
        cur = self.conn.execute(
            "SELECT * FROM kandidaten WHERE id = ?", (kandidat_id,))
        return cur.fetchone()

    def offene_kandidaten(self, katalog: str, limit: int = 10000):
        """Kandidaten, bei denen der Abgleich mit `katalog` noch offen ist."""
        spalte = {"simbad": "simbad_geprueft", "gaia": "gaia_geprueft",
                  "ned": "ned_geprueft", "allwise": "allwise_geprueft",
                  "twomass": "twomass_geprueft", "sdss": "sdss_geprueft",
                  "catwise": "catwise_geprueft", "vlass": "vlass_geprueft",
                  "erosita": "erosita_geprueft", "skybot": "skybot_geprueft",
                  "alerts": "alerts_geprueft",
                  "fremdsurvey": "fremdsurvey_geprueft"}[katalog]
        cur = self.conn.execute(
            f"""SELECT * FROM kandidaten
                WHERE verworfen = 0 AND {spalte} = 0
                ORDER BY id LIMIT ?""",
            (limit,),
        )
        return cur.fetchall()

    def alle_kandidaten(self, nur_aktive: bool = True):
        sql = "SELECT * FROM kandidaten"
        if nur_aktive:
            sql += " WHERE verworfen = 0"
        sql += " ORDER BY erstellt DESC, id DESC"
        return self.conn.execute(sql).fetchall()

    # --- Statistik -------------------------------------------------------

    def statistik(self) -> dict:
        def count(sql, params=()):
            return self.conn.execute(sql, params).fetchone()[0]

        return {
            "kacheln_gesamt": count("SELECT COUNT(*) FROM kacheln"),
            "kacheln_fertig": count("SELECT COUNT(*) FROM kacheln WHERE status = 'FERTIG'"),
            "kacheln_fehler": count("SELECT COUNT(*) FROM kacheln WHERE status = 'FEHLER'"),
            "kacheln_ausserhalb": count("SELECT COUNT(*) FROM kacheln WHERE status = 'AUSSERHALB'"),
            "kacheln_uebersprungen": count("SELECT COUNT(*) FROM kacheln WHERE status = 'UEBERSPRUNGEN'"),
            "kandidaten_aktiv": count("SELECT COUNT(*) FROM kandidaten WHERE verworfen = 0"),
            "kandidaten_verworfen": count("SELECT COUNT(*) FROM kandidaten WHERE verworfen = 1"),
            "kandidaten_interessant": count(
                "SELECT COUNT(*) FROM kandidaten WHERE mensch_status = 'interessant' AND verworfen = 0"),
            "kandidaten_variabel": count(
                "SELECT COUNT(*) FROM kandidaten WHERE variabel = 1 AND verworfen = 0"),
            "kandidaten_mit_cutout": count(
                "SELECT COUNT(*) FROM kandidaten WHERE verworfen = 0 AND cutout_pfad IS NOT NULL"),
            "simbad_nachpruefung_offen": count(
                "SELECT COUNT(*) FROM kandidaten WHERE verworfen = 0 AND simbad_geprueft = 0"),
            "skybot_nachpruefung_offen": count(
                "SELECT COUNT(*) FROM kandidaten WHERE verworfen = 0 AND skybot_geprueft = 0"),
            "kandidaten_aktiv_alerts": count(
                "SELECT COUNT(*) FROM kandidaten WHERE verworfen = 0 AND alerts_aktiv = 1"),
        }
