"""Zentrale Konfiguration fuer SPICA.

Alle Werte koennen hier angepasst oder per CLI-Argument ueberschrieben
werden (siehe run_spica.py).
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

from dataclasses import dataclass, field
from pathlib import Path
import sys


@dataclass
class SpicaConfig:
    # --- Himmelsraster ---
    nside: int = 64  # HEALPix-Aufloesung: 12 * nside^2 Kacheln (64 -> 49.152)

    # --- Lokale Ablage ---
    datenbank_pfad: str = "data/spica.db"
    cutout_ordner: str = "data/cutouts"
    report_ordner: str = "data/reports"
    log_datei: str = "data/spica.log"

    # --- Pan-STARRS ---
    dec_min_panstarrs: float = -30.0  # PS1 deckt den Himmel suedlich davon nicht ab
    min_detections: int = 2  # Qualitaetsfilter (wird serverseitig angewendet)
    suchradius_faktor: float = 1.05  # Suchradius = Kachelradius * Faktor

    # --- Katalogabgleich ---
    match_radius_arcsec: float = 3.0  # Standard-Match-Radius gegen Referenzkataloge
    gaia_row_limit: int = 500000  # Gaia ROW_LIMIT (Standard 50 waere viel zu klein)
    nied_radius_faktor: float = 1.0  # NED-Suchradius relativ zum Kachel-Suchradius

    # Katalog-Vollstaendigkeitsgrenzen (approximativ, in PS1-Magnituden als Proxy).
    # Ein Objekt, das SCHWÄCHER als die Grenze eines Katalogs ist, zaehlt dessen
    # Fehlen nicht als "Katalogluecke" - so wird die Kandidatenflut eigendaemmt.
    katalog_limits: dict = field(default_factory=lambda: {
        "gaia": 21.0,
        "simbad": 20.0,
        "ned": 20.0,
    })
    kandidaten_max_mag_r: float | None = 22.5  # harte Helligkeitsgrenze (None = aus)

    # Zusaetzliche "Bonus"-Kataloge: Ein Treffer verwirft den Kandidaten sofort,
    # aber ihr Fehlen zaehlt nicht als Gruend (Footprint-/Band-Unsicherheit).
    nutze_allwise: bool = True
    nutze_twomass: bool = True
    nutze_sdss: bool = True
    # CatWISE: Tabellenname catwise_2020 ist korrigiert und verifiziert,
    # aber Kegelsuchen auf der 1,9-Mrd.-Zeilen-Tabelle dauerten im Test
    # >280 s (IRSA) bzw. scheiterten (Data Lab: Connection-Pool voll).
    # Deshalb per Default aus; aktivieren, wenn IRSA wieder performant ist.
    nutze_catwise: bool = False
    # VLASS via CIRADA (cirada.ca) war aus dem Zielnetz nicht erreichbar
    # (ConnectTimeout, ~70 s pro Versuch). Deshalb per Default aus;
    # aktivieren, sobald cirada.ca erreichbar ist.
    nutze_vlass: bool = False
    # eROSITA via HEASARC TAP (erass1main) verifiziert erreichbar.
    # Achtung: deckt nur die westliche galaktische Hemisphaere ab (DR1).
    nutze_erosita: bool = True

    # --- Farb-Cuts (stellare Lokkus in g-r gegen r-i) ---
    farbe_aktiv: bool = True
    farbe_gr_min: float = -0.5
    farbe_gr_max: float = 2.5
    farbe_ri_min: float = -0.5
    farbe_ri_max: float = 2.0
    # Objekte ausserhalb des Fensters erhalten das Flag "farbe_auffaellig".
    # WICHTIG (Kandidatenflut): Die Promotion zum Kandidaten erfolgt nur
    # fuer Objekte HELLER als diese Grenze. Schwächere Objekte haben zu
    # rauschempfindliche Farben (streuen zufaellig aus dem Fenster) und
    # wuerden sonst massenhaft promoviert. None = kein Limit.
    farbe_promotion_max_mag: float | None = 21.0

    # --- Gaia-Klassifikationskonflikt ---
    # Gaia sagt "Stern" (hohe Wahrscheinlichkeit), PS1-Morphologie sagt
    # "ausgedehnt" -> interessanter Widerspruch, wird als Kandidat gespeichert.
    konflikt_aktiv: bool = True
    konflikt_suchradius_arcsec: float = 8.0
    konflikt_stern_wahrscheinlichkeit: float = 0.8

    # --- Morphologie-Filter (fehlerbewusst) ---
    extended_schwelle: float = 0.05  # Basis-Schwelle PSFMag - KronMag
    extended_nutze_fehler: bool = True  # Schwelle >= fehler_faktor * Magnitudenfehler
    extended_fehler_faktor: float = 3.0
    extended_mag_abschwaechung: float = 0.02  # zusaetzlich pro Mag ab 20 (Rauschen)
    extended_mag_referenz: float = 20.0

    # --- Cutouts ---
    # 0 = waehrend des Scans keine Bilder laden (Kandidaten werden als
    # Text-/DB-Eintrag gefuehrt). Bilder gibt es auf Abruf ueber
    # `py run_spica.py cutouts --limit N` fuer eine Shortlist.
    max_cutouts_pro_lauf: int = 0
    cutout_size_pixel: int = 240
    cutout_pause_sekunden: float = 2.0

    # --- Parallelitaet & Rate-Limiting ---
    worker_anzahl: int = 4  # parallele Kachel-Worker (1 = seriell)
    anfragen_intervall_sekunden: float = 1.0  # min. Pause zwischen je zwei Netz-Anfragen (global)

    # --- Variabilitaet (PS1-Detection-Tabelle) ---
    variabilitaet_schwelle_mag: float = 0.3  # Std-Abweichung ueber Epochen
    variabilitaet_min_epochen: int = 5

    # --- Netzwerk / Resilienz ---
    pause_sekunden: float = 3.0  # Hoefliche Pause zwischen Kacheln (seriell)
    retry_versuche: int = 3
    retry_min_sekunden: float = 4.0
    retry_max_sekunden: float = 60.0
    http_timeout_sekunden: float = 120.0
    irsa_timeout_sekunden: float = 180.0  # IRSA (AllWISE/2MASS) ist langsam

    # --- SIMBAD (Momentan haeufig gestoert; Mirror-Failover eingebaut) ---
    simbad_server: list = field(default_factory=lambda: [
        "simbad.cds.unistra.fr",
        "simbad.harvard.edu",
        "simbad.idia.ac.za",
    ])
    simbad_probe_timeout_sekunden: float = 15.0
    simbad_wiederholung_sekunden: float = 1800.0  # nach Totalausfall erst spaeter erneut pruefen

    # --- Update & Backup ---
    update_check_aktiv: bool = True  # beim Start nach Updates suchen
    update_check_intervall_tage: int = 7  # Mindestabstand zwischen Checks
    backup_ordner: str = "data/backups"
    backup_bei_start: bool = True  # automatisches Backup beim GUI-Start
    backup_max_anzahl: int = 10  # maximale Anzahl aufbewahrter Backups

    def __post_init__(self):
        """Bei gebundelter EXE (PyInstaller) relative Pfade auf das
        EXE-Verzeichnis aufloesen, damit data/ neben der EXE landet."""
        if getattr(sys, "frozen", False):
            basis = Path(sys.executable).resolve().parent
            for attr in ("datenbank_pfad", "cutout_ordner", "report_ordner",
                         "log_datei", "backup_ordner"):
                p = Path(getattr(self, attr))
                if not p.is_absolute():
                    setattr(self, attr, str(basis / p))
