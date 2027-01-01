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
import os
import shutil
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
    # objInfoFlag-Bitmaske: Objekte mit einem dieser Bits werden als
    # Artefakte/Qualitaetsprobleme verworfen. Empirisch ermittelt gegen
    # Gaia-Match-Rate (DEC 45, 56276 Objekte):
    #   Bit 12+16 (0x10000|0x1000): 3,6% Match — OFF_CHIP/Near Burn (32% aller Objekte!)
    #   Bit 17   (0x20000):         3,2% Match — ON_TRAIL (Satellitenspur)
    #   Bit 23   (0x800000):        9,7% Match — ON_BLEED (Saturierungs-Bleeding)
    #   Bit 30   (0x40000000):     11,0% Match — NEAR_CLUSTER (Crowding)
    # 0 = Filter aus. Vorsicht: Bit 19 (18,3%) und andere nicht enthalten —
    # zu aggressive Filterung wuerde auch echte Objekte verwerfen.
    objinfoflag_filter_mask: int = 0x40831000

    # --- Katalogabgleich ---
    # 5" statt 3": bei PS1-Astrometrie unter mittleren Bedingungen (Airmass
    # ~1.1-1.7) liegen echte Objekte bis zu ~4" neben ihrer Gaia-Position.
    # 3" war zu knapp und erzeugte "luecke:gaia"-Fehlalarme.
    match_radius_arcsec: float = 5.0  # Standard-Match-Radius (Gaia mit PM-Korrektur, Bonus-Kataloge)
    # SIMBAD und NED liefern KEINE Eigenbewegungen in der Standardabfrage.
    # Ihre Koordinaten beziehen sich auf ~J2000, PS1 auf ~2012-2014 (~14 Jahre
    # Baseline). Sterne mit mu > ~214 mas/yrwandern in der Zeit weiter als der
    # Standardradius von 3" und wuerden als Scheinkandidaten ("Katalogluecke")
    # gespeichert. Daher grosszuegigere eigene Radien fuer SIMBAD/NED:
    # 15" deckt mu bis ~1,1 "/yr ab (nahezu alle Sterne ausser Extremfaellen
    # wie Barnards Stern mit ~10 "/yr).
    simbad_match_radius_arcsec: float = 15.0
    ned_match_radius_arcsec: float = 15.0
    # Likelihood-Ratio-Matching (Sutherland & Saunders 1992) als Alternative
    # zum festen Radius: Ein Match wird ueber die LR akzeptiert statt ueber
    # die Distanz, unter Einbezug des Positionsfehlers und der lokalen
    # Referenzdichte. Default "radius" haelt das bisherige Verhalten.
    match_modus: str = "radius"  # "radius" | "likelihood"
    match_lr_schwelle: float = 1.0  # LR >= Schwelle gilt als Match
    match_positionsfehler_arcsec: float = 1.0  # kombinierter Positionsfehler (sigma)
    gaia_row_limit: int = 500000  # Gaia ROW_LIMIT (Standard 50 waere viel zu klein)
    nied_radius_faktor: float = 1.0  # NED-Suchradius relativ zum Kachel-Suchradius

    # Katalog-Vollstaendigkeitsgrenzen (approximativ, in PS1-r-Magnituden).
    # Ein Objekt, das SCHWÄCHER als die Grenze eines Katalogs ist, zaehlt dessen
    # Fehlen nicht als "Katalogluecke" - so wird die Kandidatenflut eigendaemmt.
    # Nur Gaia ist eine vollstaendige Durchmusterung und damit als Limit-
    # Katalog geeignet. SIMBAD (bibliografisch) und NED (extragalaktisch)
    # sind KEINE vollstaendigen Kataloge und laufen als Bonus-Kataloge
    # (Treffer verwirft, Fehlen zaehlt nicht) — siehe crawler.py.
    # Vergleichsmagnitude ist das r-Band (PanstarrsKatalog.referenz_mag),
    # nicht mehr das Minimum ueber g/r/i (beste_psf_mag war zu hell).
    # Limit 20 statt 21: kompensiert die r→G-Band-Unschaerfe (Gaia G ist
    # breiter als PS1 r; bei r=20-21 liegen viele Objekte unter Gaia's
    # effektiver Nachweisgrenze und wuerden als "luecke" fehlalarmieren).
    katalog_limits: dict = field(default_factory=lambda: {
        "gaia": 20.0,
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
    # NVSS via HEASARC TAP (nvss) verifiziert erreichbar (Live-Test).
    # 1,4 GHz, DEC > -40° — deckt gesamtes PS1-Footprint ab.
    # Ersatz fuer VLASS (gleiches Frequenzband).
    nutze_nvss: bool = True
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
    # Min. Pause zwischen je zwei Anfragen an DENSELBEN Host (pro-Host-Limit;
    # verschiedene Archive duerfen parallel angefragt werden)
    anfragen_intervall_sekunden: float = 1.0
    parallele_katalog_abfragen: bool = True  # Referenzkataloge einer Kachel parallel abfragen
    # Adaptives Rate-Limit: bei Serverfehlern (5xx, Timeout, Abbruch) wird das
    # Intervall des betroffenen Hosts verdoppelt (bis max), bei Erfolg naehert
    # es sich wieder der Basis an. Schont Archive in Stoerungsphasen.
    adaptives_rate_limit: bool = True
    rate_limit_max_sekunden: float = 60.0  # Obergrenze des adaptiven Intervalls
    # Fehler-Backoff ueber Scan-Laeufe hinweg: Kacheln mit mindestens so vielen
    # Fehlschlaegen pausieren, die Wartezeit verdoppelt sich pro weiterem Fehler.
    fehler_backoff_schwelle: int = 3
    fehler_backoff_basis_sekunden: float = 3600.0  # 1 h nach dem 3. Fehler
    fehler_backoff_max_sekunden: float = 7 * 24 * 3600.0  # max. 7 Tage

    # --- Multi-Filter-Bestaetigung & PS1-Qualitaetsflags ---
    # Reale Objekte erscheinen in mehreren PS1-Filtern/Epochen; Artefakte
    # (Ghosts, Defekte) haeufig nur in einem. Default aus, damit das
    # bisherige Scan-Verhalten unveraendert bleibt.
    ps1_infoflag_aktiv: bool = False  # objInfoFlag aus MeanObject mitspeichern
    multifilter_min_bander: int = 0  # 0 = aus; sonst min. Anzahl PS1-Filter
    multifilter_hart_verwerfen: bool = False  # True: verwerfen statt nur flaggen
    multifilter_max_pruefung: int = 200  # max. Kandidaten pro Kachel (Netzlast)

    # --- Variabilitaet (PS1-Detection-Tabelle) ---
    variabilitaet_schwelle_mag: float = 0.3  # Std-Abweichung ueber Epochen
    variabilitaet_min_epochen: int = 5
    # Zusaetzliche Signifikanztests (chi²/Stetson-J gegen die Photometrie-
    # fehler). Die Kennzahlen werden immer berechnet und gespeichert; die
    # Entscheidung "variabel" zusaetzlich davon abhaengig zu machen ist
    # optional (Default aus, damit das bisherige Verhalten erhalten bleibt).
    variabilitaet_signifikanz_aktiv: bool = False
    variabilitaet_p_schwelle: float = 0.01  # p-Wert-Schwelle fuer Variabilitaet
    variabilitaet_stetson_schwelle: float = 2.0  # J-Schwelle (konstant ~0.8)

    # --- Stellarer Lokkus fuer Farb-Signifikanz (Mahalanobis) ---
    # Zentrum und Kovarianz des stellaren Lokkus in der (g-r, r-i)-Ebene.
    # Die Defaults sind grobe Main-Sequence-Approximationen und dienen als
    # Fallback, wenn fuer eine Kachel keine datengeschaetzte Schaetzung
    # vorliegt (siehe locus_schaetzung_aktiv).
    farbe_locus_gr: float = 0.45
    farbe_locus_ri: float = 0.15
    farbe_locus_kov_gr_gr: float = 0.09   # (0.3 mag)^2
    farbe_locus_kov_ri_ri: float = 0.04   # (0.2 mag)^2
    farbe_locus_kov_gr_ri: float = 0.02

    # --- Datengeschaetzter stellarer Lokkus pro Kachel ---
    # Der Lokkus wird aus den PS1-Punktquellen der Kachel selbst robust
    # Schaetzt (Median + sigma-geclipptes Kovarianz) und in der DB gecacht
    # (Tabelle kachel_locus). Bei zu wenigen geeigneten Sternen (< min_sterne)
    # oder deaktivierter Schaetzung gilt der Config-Fallback oben.
    locus_schaetzung_aktiv: bool = True
    locus_min_sterne: int = 50      # min. Punktquellen fuer eine Schaetzung
    locus_mag_min: float = 14.0     # Helligkeitsfenster der Lokkus-Sterne (r)
    locus_mag_max: float = 20.0     # (schwache Sterne haben rauschempfindliche Farben)

    # --- Multiple-Testing-Korrektur (FDR nach Benjamini & Hochberg 1995) ---
    # Die p-Werte der Farb- und Variabilitaets-Tests werden ueber die Familie
    # aller aktiven Kandidaten mit berechenbarem p-Wert in der Datenbank
    # korrigiert (q-Werte, Spalten farb_q/var_q). q >= fdr_alpha gilt nach
    # der Korrektur als nicht mehr signifikant und wird im Evidenz-Score
    # entsprechend abgewertet. Aktivierbar/Deaktivierbar ueber fdr_aktiv.
    fdr_aktiv: bool = True
    fdr_alpha: float = 0.05   # Signifikanzniveau fuer die q-Werte

    # --- Validierung gegen den annotierten Referenzdatensatz ---
    # Score-Schwelle, ab der ein Kandidat in der Validierung als "positiv"
    # vorhergesagt gilt (siehe spica/validierung.py).
    validierung_score_schwelle: float = 50.0

    # --- Netzwerk / Resilienz ---
    pause_sekunden: float = 3.0  # Hoefliche Pause zwischen Kacheln (seriell)
    retry_versuche: int = 3
    retry_min_sekunden: float = 4.0
    retry_max_sekunden: float = 60.0
    http_timeout_sekunden: float = 120.0
    irsa_timeout_sekunden: float = 180.0  # IRSA (AllWISE/2MASS) ist langsam
    # PS1-Totalausfall: nach so vielen Fehlschlaegen in Folge pausiert der
    # PS1-Client (und der Scan bricht ab, statt Kachel um Kachel in
    # Timeouts zu laufen); nach der Wiederholzeit wird erneut geprueft.
    ps1_ausfall_schwelle: int = 3
    ps1_wiederholung_sekunden: float = 1800.0

    # --- Himmelsfilter ---
    # Kacheln mit |b| unter dieser galaktischen Breite ueberspringen
    # (Sternendichte/Crowding in der Milchstrasse; None = Filter aus)
    min_galactic_lat: float | None = None
    # Noerdliche Polkappe ueberspringen: Kacheln mit dec ueber diesem Wert
    # (viel PS1-Datenmenge, astronomisch wenig ergiebig; None = Filter aus).
    # Die Südpolkappe ist durch den PS1-Fussabdruck (dec > -30) schon abgedeckt.
    # 75° gewählt weil PS1 (Haleakala, Breite +20.7°) dort eine Airmass von
    # ~1.7 erreicht — darueber verschlechtern sich Astrometrie und Photometrie
    # deutlich (Match-Rate gegen Gaia faellt von 66% auf 42% bei DEC 87.8°),
    # was Kandidatenflut und Artefakt-Kandidaten ("leere Stellen") erzeugt.
    max_dec: float | None = 75.0

    # --- Eigenbewegungs-Korrektur ---
    # Gaia-Positionen (Epoche 2016.0) werden mit pmra/pmdec auf die mittlere
    # PS1-Epoche zurueckgerechnet, bevor gematcht wird. Verhindert
    # Scheinkandidaten durch schnell wandernde Sterne (z. B. nahe Rote Zwerge).
    eigenbewegung_korrektur: bool = True
    ps1_referenz_epoche: float = 2014.0  # mittlere PS1-Epoche in Jahren ( konfigurierbar)

    # --- Artefakt-Filter: helle Nachbarsterne ---
    # Beugungsspikes/Geisterbilder nahe sehr heller Sterne erzeugen in PS1
    # scheinbare Objekte. Kandidaten mit einem sehr hellen Gaia/Tycho-Stern
    # im Umkreis erhalten das Flag "artefakt:heller_nachbar" (kein hartes
    # Verwerfen - echte Begleiter sollen sichtbar bleiben).
    heller_nachbar_aktiv: bool = True
    heller_nachbar_max_mag: float = 10.0  # Gaia G bzw. Tycho V_T heller als dieser Wert
    heller_nachbar_radius_arcsec: float = 45.0

    # --- Gaia TAP-Upload ---
    # Upload der PS1-Positionen mit serverseitigem Join. Live-Test 12/2026:
    # anonyme Nutzer haben bei Gaia-TAP nur 60 s Ausfuehrungszeit, der Join
    # gegen gaia_source ueberschreitet das zuverlaessig -> Default AUS.
    # Der Crawler faellt automatisch auf die TAP-Kegelsuche zurueck.
    nutze_gaia_tap_upload: bool = False
    gaia_tap_url: str = "https://gea.esac.esa.int/tap-server/tap"
    # Spaltenreduzierte Gaia-Kegelsuche ueber TAP (async): uebertrigt nur
    # die benoetigten Spalten statt der vollen Zeile. Standard-Pfad;
    # bei Fehlschlag faellt der Crawler auf astroquery zurueck.
    gaia_tap_kegelsuche_aktiv: bool = True

    # --- SkyBoT (Solar-System-Objekte, IMCCE) ---
    # Nachpruefung gespeicherter Kandidaten gegen bekannte Asteroiden/
    # Kometen zu den PS1-Beobachtungsepochen (Beobachtercode F51 = PS1).
    nutze_skybot: bool = True
    # Match-Radius pro Epoche. Achtung: SkyBoT antwortet bei sehr kleinen
    # Kegeln und bei Bursts unzuverlässig (leere Ergebnisse) - die Abfragen
    # laufen deshalb rate-limited ueber den Crawler, Radius nicht zu klein
    # waehlen.
    skybot_radius_arcsec: float = 10.0
    skybot_max_epochen: int = 8  # max. Epochen pro Kandidat (gleichmaessig gestreut)
    skybot_beobachter_code: str = "F51"  # Pan-STARRS1, Haleakala (MPC-Code)

    # --- Lokaler Tycho-2-Katalog (Offline-Vorfilter) ---
    # Helle bekannte Sterne werden lokal (ohne Netz) als Bonus-Referenz
    # abgeglichen; ein Treffer verwirft den Kandidaten sofort.
    # Lokale CSV aus dem Original-Tycho-2-Katalog (tycho2/catalog.dat)
    # via build/convert_tycho2.py erzeugt. Enthaelt zusaetzlich pmra/pmdec
    # (mas/yr) fuer spaetere Eigenbewegungs-Korrektur.
    nutze_tycho_lokal: bool = True
    tycho_pfad: str = "data/tycho2.csv"  # CSV: ra_deg,dec_deg,vmag,pmra,pmdec
    tycho_download_aktiv: bool = False  # lokaler Katalog vorhanden, kein Vizier noetig
    # Tycho-2-Positionen stammen aus ~1991.25 (Hipparcos-Epoche), PS1 aus
    # ~2014 — 23 Jahre Basislinie. Wie SIMBAD/NED braucht Tycho daher einen
    # grosszuegigeren Match-Radius (deckt mu bis ~0,65 "/yr ab).
    tycho_match_radius_arcsec: float = 15.0

    # --- Fremdsurvey-Bestaetigung (unabhaengige Kataloge) ---
    # Optionale Gegenpruefung gespeicherter Kandidaten gegen unabhaengige
    # Surveys. Ein Treffer bedeutet: das Objekt ist in einem unabhaengigen
    # Datensatz bekannt -> Kandidat wird verworfen (Grund "fremdsurvey:...").
    # Default alles aus; Tabellennamen vor Aktivierung gegen den Dienst
    # verifizieren (besonders unwise_tabelle).
    nutze_decals: bool = False
    nutze_unwise: bool = False
    nutze_gaia_xp: bool = False
    fremdsurvey_radius_arcsec: float = 3.0
    decals_tap_url: str = "https://datalab.noirlab.edu/tap"
    decals_tabelle: str = "ls_dr10.tractor"
    unwise_tap_url: str = "https://irsa.ipac.caltech.edu/TAP"
    unwise_tabelle: str = "unwise_pdr3f"

    # --- Alert-Streams (ZTF-Broker: ALeRCE/Fink) ---
    # Experimentell: prueft Kandidaten gegen aktuelle ZTF-Alert-Streams.
    # Default aus, da Broker-APIs bewegliche Ziele sind.
    nutze_alertstreams: bool = False
    alerce_aktiv: bool = True
    fink_aktiv: bool = True
    alert_radius_arcsec: float = 5.0

    # --- SIMBAD (Momentan haeufig gestoert; Mirror-Failover eingebaut) ---
    # Reihenfolge = Probe-Reihenfolge. Stand 12/2026: CDS (Strasbourg) nach
    # Sicherheitsvorfall offline (404), simbad.harvard.edu beantwortet
    # volle Abfragen mit "TAP service too busy"; simbad.cfa.harvard.edu
    # (Harvard/CfA) und IDIA laufen. Die Reihenfolge ist nur ein Default
    # und kann in der Config angepasst werden.
    simbad_server: list = field(default_factory=lambda: [
        "simbad.cfa.harvard.edu",
        "simbad.idia.ac.za",
        "simbad.harvard.edu",
        "simbad.cds.unistra.fr",
    ])
    simbad_probe_timeout_sekunden: float = 15.0
    simbad_wiederholung_sekunden: float = 1800.0  # nach Totalausfall erst spaeter erneut pruefen

    # --- Update & Backup ---
    update_check_aktiv: bool = True  # beim Start nach Updates suchen
    update_check_intervall_tage: int = 7  # Mindestabstand zwischen Checks
    update_auto_install_aktiv: bool = True  # Dialog: Update herunterladen + installieren
    backup_ordner: str = "data/backups"
    backup_bei_start: bool = True  # automatisches Backup beim GUI-Start
    backup_max_anzahl: int = 10  # maximale Anzahl aufbewahrter Backups

    # --- GUI ---
    # Helles Farbschema statt des standardmaessigen dunklen Themes.
    # Schrift- und Hintergrundfarben passen sich automatisch an (siehe
    # spica/theme.py); zur Laufzeit umschaltbar ueber den Theme-Button
    # in der Sidebar (wahl wird im Fensterzustand gespeichert).
    helles_theme: bool = False

    # --- Follow-up-Beobachtungsplanung ---
    # Sichtbarkeitsfenster fuer Folgebeobachtungen der priorisierten
    # Kandidaten. Default-Observatorium: Wendelstein-Observatorium
    # (LMU/MPE, 47.7153 N, 12.0122 E, 1838 m) - an eigene Standorte
    # anpassbar.
    observatorium_name: str = "Wendelstein-Observatorium"
    observatorium_lat: float = 47.7153
    observatorium_lon: float = 12.0122
    observatorium_hoehe: float = 1838.0  # Meter ueber NN
    followup_limit: int = 50  # max. Kandidaten im Follow-up-Paket
    followup_min_alt_grad: float = 30.0  # Entspricht Airmass ~ 2

    # --- Optionales ML-Ranking (Isolation Forest) ---
    # Nur Priorisierungshilfe, kein Entdeckungsbeweis (Details siehe
    # spica/mlranking.py). Benoetigt optional installiertes scikit-learn;
    # ohne sklearn oder bei Default aus passiert nichts.
    nutze_ml_ranking: bool = False
    ml_min_stichprobe: int = 20  # min. Kandidaten fuer ein Training
    ml_contamination: float = 0.05  # erwarteter Anomalie-Anteil

    def __post_init__(self):
        """Relative Pfade auf das Benutzer-Datenverzeichnis aufloesen.

        Windows (gebundelte EXE): %LOCALAPPDATA%\\SPICA — die Ablage neben
        der EXE ist seit 0.3.1 nicht mehr zulaessig (dort installiert der
        Installer nach C:\\Program Files\\SPICA, wohin normale Benutzer
        nicht schreiben duerfen).
        Linux/macOS: immer $XDG_DATA_HOME/spica bzw. ~/.local/share/spica,
        da eine systemweite Installation nicht ins Arbeitsverzeichnis
        schreiben darf."""
        frozen = getattr(sys, "frozen", False)
        if frozen or not _ist_windows():
            basis = benutzer_daten_ordner()
            for attr in ("datenbank_pfad", "cutout_ordner", "report_ordner",
                         "log_datei", "backup_ordner", "tycho_pfad"):
                p = Path(getattr(self, attr))
                if not p.is_absolute():
                    setattr(self, attr, str(basis / p))
            if frozen:
                _alte_daten_uebernehmen(basis)


def _ist_windows() -> bool:
    """Plattform-Pruefung als Naht fuer Tests.

    os.name direkt zu mocken wuerde pathlib die falsche Path-Klasse
    waehlen lassen (PosixPath unter Windows) - darum diese Funktion.
    """
    return os.name == "nt"


def benutzer_daten_ordner() -> Path:
    """Benutzer-Schreibverzeichnis fuer SPICA-Daten (DB, Logs, Cutouts...).

    Ueberschreiben per Umgebungsvariable SPICA_DATA_DIR (z. B. fuer
    Test-Builds, die nicht das Verzeichnis der installierten App teilen
    sollen). Sonst:
    Windows: %LOCALAPPDATA%\\SPICA (Fallback ~/AppData/Local/SPICA).
    Linux/macOS: $XDG_DATA_HOME/spica bzw. ~/.local/share/spica
    (XDG Base Directory Specification).
    """
    override = os.environ.get("SPICA_DATA_DIR")
    if override:
        return Path(override)
    if _ist_windows():
        local = os.environ.get("LOCALAPPDATA")
        if local:
            return Path(local) / "SPICA"
        return Path.home() / "AppData" / "Local" / "SPICA"
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / "spica"
    return Path.home() / ".local" / "share" / "spica"


def _alte_daten_uebernehmen(basis: Path) -> None:
    """Einmalige Migration: Daten aus dem alten Ablageort (data/ neben
    der EXE) ins Benutzerverzeichnis kopieren, damit bestehende
    Installationen ihre Datenbank behalten. Fehler werden ignoriert -
    im Zweifel startet SPICA mit einer leeren neuen Datenbank."""
    alt = Path(sys.executable).resolve().parent / "data"
    neu = basis / "data"
    if neu.exists() or not (alt / "spica.db").exists():
        return
    try:
        shutil.copytree(alt, neu)
    except OSError:
        pass
