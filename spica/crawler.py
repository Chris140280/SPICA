"""Der autonome Crawler: Hauptschleife ueber die HEALPix-Kacheln.

Pro Kachel:
1. Pan-STARRS abfragen (nDetections-Filter laeuft serverseitig)
2. Qualitaets- und Helligkeitsfilter clientseitig
3. Referenzkataloge abfragen (SIMBAD, Gaia DR3, NED mit Vollstaendigkeits-
   grenzen; AllWISE, 2MASS, SDSS als Bonus-Kataloge) - soweit verfuegbar
4. Abgleich mit Gruenden: Katalogluecken nur bei helleren Objekten,
   Bonus-Treffer verwerfen hart, Farb-Auffaelligkeiten und Gaia-
   Klassifikationskonflikte promovieren zu Kandidaten
5. Kandidaten speichern (mit Sichtungszaehlung fuer Wiederholungs-Scans)
6. Optional Cutouts der hellsten Kandidaten

Parallelitaet: scan_parallel() verteilt Kacheln auf Worker-Threads, jeder
mit eigener DB-Verbindung (WAL-Modus) und gemeinsamem RateLimiter.

Wichtig: Werden Kandidaten gespeichert, waehrend ein Referenzkatalog
nicht erreichbar war, ist das Flag fuer diesen Katalog 0. Der Modus
"verify" prueft solche Kandidaten nach, sobald der Katalog wieder da ist.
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
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import numpy as np
import astropy.units as u
from astropy.coordinates import SkyCoord, concatenate

from .config import SpicaConfig
from .db import Datenbank
from .grid import HimmelsRaster
from .ratelimit import RateLimiter, RateLimiterPool
from .catalogs.panstarrs import PanstarrsKatalog, QuellAusfallError
from .catalogs.simbad import SimbadKatalog
from .catalogs.gaia import GaiaKatalog
from .catalogs.ned import NedKatalog
from .catalogs.irsa import AllWiseKatalog, TwoMassKatalog, CatWiseKatalog
from .catalogs.sdss import SdssKatalog
from .catalogs.tap_catalogs import VlassKatalog, ErositaKatalog, NvssKatalog
from .catalogs.skybot import SkybotKatalog, zeit_aus_obstime
from .catalogs.tycho import TychoKatalog
from .catalogs.fremdsurveys import DecalsKatalog, UnwiseKatalog, GaiaXpKatalog
from .catalogs.common import spalte_als_floats
from .crossmatch import analysiere_abgleich, naechste_distanz_arcsec
from .filters import erweiterungs_maske, farb_indizes, farb_auffaellig
from .katalogversionen import registriere_versionen
from .cutouts import CutoutDownloader
from .variability import analysiere_objekt
from .signifikanz import farb_signifikanz
from .locus import schaetze_locus, locus_aus_db_zeile
from .fdr import q_werte_aktualisieren
from .tapmatch import TapAbgleich, GaiaTapUpload
from .alertstreams import aktivitaet_pruefen

log = logging.getLogger("spica")

# Kachel-Statuswerte
STATUS_FERTIG = "FERTIG"
STATUS_AUSSERHALB = "AUSSERHALB"  # ausserhalb PS1-Fussabdruck
STATUS_UEBERSPRUNGEN = "UEBERSPRUNGEN"  # z. B. galaktische Ebene (Config-Filter)
STATUS_FEHLER = "FEHLER"          # technischer Fehler, wird wiederholt
STATUS_REFERENZ_FEHLT = "REFERENZ_FEHLT"  # kein Limit-Katalog erreichbar
STATUS_PS1_PAUSE = "PS1_PAUSE"    # PS1-Totalausfall: Scan bricht ab, Kachel unveraendert


class Crawler:
    def __init__(self, config: SpicaConfig, rate_limiter: RateLimiter | RateLimiterPool | None = None):
        self.config = config
        self.db = Datenbank(config.datenbank_pfad)
        self.raster = HimmelsRaster(config.nside, config.suchradius_faktor)
        self.rate_limiter = rate_limiter or RateLimiterPool(
            config.anfragen_intervall_sekunden,
            adaptiv=config.adaptives_rate_limit,
            max_intervall=config.rate_limit_max_sekunden)
        self.panstarrs = PanstarrsKatalog(config)
        self.simbad = SimbadKatalog(config)
        self.gaia = GaiaKatalog(config)
        self.ned = NedKatalog(config)
        self.allwise = AllWiseKatalog(config)
        self.twomass = TwoMassKatalog(config)
        self.sdss = SdssKatalog(config)
        self.catwise = CatWiseKatalog(config)
        self.vlass = VlassKatalog(config)
        self.erosita = ErositaKatalog(config)
        self.nvss = NvssKatalog(config)
        self.skybot = SkybotKatalog(config)
        self.tycho = TychoKatalog(config)
        self.decals = DecalsKatalog(config)
        self.unwise = UnwiseKatalog(config)
        self.gaia_xp = GaiaXpKatalog(config)
        self.gaia_tap = GaiaTapUpload(config)
        self.cutouts = CutoutDownloader(config)
        # Circuit Breaker fuer den Gaia-TAP-Upload (Server schwankt stark)
        self._gaia_upload_aktiv = True
        self._gaia_upload_fehlschlaege = 0

    def _anfrage(self, fn, *args, **kwargs):
        """Netz-Anfrage mit Rate-Limit (pro Host, wenn der Aufruf ein
        Katalog-Client mit `host`-Attribut ist).

        Bei adaptivem Rate-Limit wird dem Pool ausserdem gemeldet, ob die
        Anfrage erfolgreich war (Rueckgabe-Muster der Clients) oder an
        einem Serverfehler scheiterte (Exception) - der Pool verlangsamt
        den Host dann bzw. erholt sich wieder."""
        ziel = getattr(fn, "__self__", None)
        host = getattr(ziel, "host", None)
        limiter = self.rate_limiter
        adaptiv = host and hasattr(limiter, "melde_fehler")
        if host and hasattr(limiter, "warte_fuer"):
            limiter.warte_fuer(host)
        else:
            limiter.warte()
        try:
            ergebnis = fn(*args, **kwargs)
        except Exception as e:
            if adaptiv:
                limiter.melde_fehler(host, e)
            raise
        if adaptiv:
            if _ist_fehler_ergebnis(ergebnis):
                limiter.melde_fehler(host)
            else:
                limiter.melde_erfolg(host)
        return ergebnis

    # --- Eine Kachel bearbeiten ------------------------------------------

    def _frage_referenzen(self, ps, coord, radius) -> dict:
        """Fragt alle aktivierten Referenzkataloge einer Kachel ab.

        Optional parallel (Config `parallele_katalog_abfragen`); das
        pro-Host-Rate-Limit serialisiert Anfragen an denselben Host.
        Gaia laeuft wahlweise als TAP-Upload der PS1-Positionen, Tycho-2
        wird lokal ohne Netz abgefragt. Liefert dict name -> Roh-ergebnis.
        """
        cfg = self.config
        jobs: list[tuple[str, object]] = [
            ("simbad", lambda: self._anfrage(self.simbad.abfrage, coord, radius)),
            ("gaia", lambda: self._gaia_abfrage(ps, coord, radius)),
            ("ned", lambda: self._anfrage(
                self.ned.abfrage, coord, radius * cfg.nied_radius_faktor)),
        ]
        if cfg.nutze_allwise:
            jobs.append(("allwise", lambda: self._anfrage(
                self.allwise.abfrage, coord, radius)))
        if cfg.nutze_twomass:
            jobs.append(("twomass", lambda: self._anfrage(
                self.twomass.abfrage, coord, radius)))
        if cfg.nutze_sdss:
            jobs.append(("sdss", lambda: self._anfrage(
                self.sdss.abfrage, coord, radius)))
        if cfg.nutze_catwise:
            jobs.append(("catwise", lambda: self._anfrage(
                self.catwise.abfrage, coord, radius)))
        if cfg.nutze_vlass:
            jobs.append(("vlass", lambda: self._anfrage(
                self.vlass.abfrage, coord, radius)))
        if cfg.nutze_nvss:
            jobs.append(("nvss", lambda: self._anfrage(
                self.nvss.abfrage, coord, radius)))
        if cfg.nutze_erosita:
            jobs.append(("erosita", lambda: self._anfrage(
                self.erosita.abfrage, coord, radius)))
        if cfg.nutze_tycho_lokal:
            # lokale Abfrage, kein Rate-Limit noetig
            jobs.append(("tycho", lambda: self.tycho.abfrage(coord, radius)))

        if cfg.parallele_katalog_abfragen and len(jobs) > 1:
            with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
                futures = {name: pool.submit(fn) for name, fn in jobs}
                return {name: fut.result() for name, fut in futures.items()}
        return {name: fn() for name, fn in jobs}

    def _gaia_abfrage(self, ps, coord, radius):
        """Gaia-Referenz fuer eine Kachel. Liefert (tabelle, ok, abgeschnitten).

        Kette: (1) optional TAP-Upload der PS1-Positionen (Default aus,
        siehe Config), (2) spaltenreduzierte TAP-Kegelsuche (Standard),
        (3) klassische astroquery-Kegelsuche. Nach mehreren Upload-
        Fehlschlaegen wird der Upload fuer die Rest-Sitzung deaktiviert
        (Circuit Breaker)."""
        cfg = self.config
        if cfg.nutze_gaia_tap_upload and self._gaia_upload_aktiv:
            try:
                ra_werte = spalte_als_floats(ps["raMean"])
                dec_werte = spalte_als_floats(ps["decMean"])
                tab = self._anfrage(self.gaia_tap.abfrage, ra_werte, dec_werte)
                self._gaia_upload_fehlschlaege = 0
                return (tab if tab is not None and len(tab) > 0 else None), True, False
            except Exception as e:
                self._gaia_upload_fehlschlaege += 1
                log.info("Gaia-TAP-Upload fehlgeschlagen (%s) - Fallback.",
                         str(e)[:120])
                if self._gaia_upload_fehlschlaege >= 3:
                    self._gaia_upload_aktiv = False
                    log.warning("Gaia-TAP-Upload nach 3 Fehlschlaegen fuer die "
                                "Rest-Sitzung deaktiviert.")
        if cfg.gaia_tap_kegelsuche_aktiv:
            tab, ok, abgeschnitten = self._anfrage(
                self.gaia.abfrage_tap, coord, radius)
            if ok:
                return tab, ok, abgeschnitten
            log.info("Gaia-TAP-Kegelsuche fehlgeschlagen - "
                     "Fallback auf astroquery-Kegelsuche.")
        return self._anfrage(self.gaia.abfrage, coord, radius)

    def _kachel_geometrie_status(self, pixel_id: int, coord) -> str | None:
        """Prueft Fussabdruck, galaktische Breite und Polkappe.

        Liefert den fruehen Exit-Status (bereits in der DB markiert) oder
        None, wenn die Kachel bearbeitet werden soll.
        """
        cfg = self.config
        if not self.raster.im_panstarrs_fussabdruck(coord, cfg.dec_min_panstarrs):
            self.db.markiere_kachel(pixel_id, cfg.nside, STATUS_AUSSERHALB,
                                    f"dec={coord.dec.deg:.2f} < {cfg.dec_min_panstarrs}")
            return STATUS_AUSSERHALB

        if (cfg.min_galactic_lat is not None
                and self.raster.unter_galaktischer_grenze(coord, cfg.min_galactic_lat)):
            self.db.markiere_kachel(
                pixel_id, cfg.nside, STATUS_UEBERSPRUNGEN,
                f"|b|={abs(coord.galactic.b.deg):.2f} < {cfg.min_galactic_lat}")
            return STATUS_UEBERSPRUNGEN

        if (cfg.max_dec is not None
                and self.raster.ueber_polkappe(coord, cfg.max_dec)):
            self.db.markiere_kachel(
                pixel_id, cfg.nside, STATUS_UEBERSPRUNGEN,
                f"dec={coord.dec.deg:.2f} > {cfg.max_dec} (Polkappe)")
            return STATUS_UEBERSPRUNGEN

        return None

    def _lade_ps1_gefiltert(self, pixel_id: int, coord, radius):
        """Laedt PS1-Objekte und wendet Qualitaets-/Helligkeitsfilter an.

        Liefert (ps_roh, ps); ist ps None, wurde die Kachel frueh als
        STATUS_FERTIG markiert und ist erledigt.
        """
        cfg = self.config
        ps_roh = self._anfrage(self.panstarrs.abfrage, coord, radius)
        if ps_roh is None or len(ps_roh) == 0:
            self.db.markiere_kachel(pixel_id, cfg.nside, STATUS_FERTIG, "keine PS1-Objekte")
            return ps_roh, None

        ps = self.panstarrs.qualitaetsfilter(ps_roh, cfg.min_detections,
                                             cfg.objinfoflag_filter_mask)
        if ps is None or len(ps) == 0:
            self.db.markiere_kachel(pixel_id, cfg.nside, STATUS_FERTIG,
                                    f"{len(ps_roh)} Objekte, keine nach Qualitaetsfilter")
            return ps_roh, None

        ps = self.panstarrs.helligkeitsfilter(ps, cfg.kandidaten_max_mag_r)
        if ps is None or len(ps) == 0:
            self.db.markiere_kachel(pixel_id, cfg.nside, STATUS_FERTIG,
                                    "keine Objekte nach Helligkeitsfilter")
            return ps_roh, None

        return ps_roh, ps

    def _referenzen_startklar(self, pixel_id: int, ps, coord, radius):
        """Fragt Referenzkataloge ab und prueft deren Verfuegbarkeit.

        Liefert (exit_status, ref, gaia_coords): exit_status ist None bei
        Erfolg; sonst ist der Status bereits in der DB markiert und ref bzw.
        gaia_coords sind None. gaia_coords enthaelt die Gaia-Positionen
        optional auf die PS1-Epoche propagiert (gegen Scheinkandidaten
        durch schnelle Wanderer); wird fuer Limit-Abgleich, Konflikt- und
        Artefakt-Check gleichermassen verwendet.
        """
        cfg = self.config
        ref = self._frage_referenzen(ps, coord, radius)
        simbad_tab, simbad_ok = ref["simbad"]
        gaia_tab, gaia_ok, gaia_abgeschnitten = ref["gaia"]
        ned_tab, ned_ok = ref["ned"]

        if gaia_abgeschnitten:
            log.warning("Kachel %d: Gaia-Ergebnis am ROW_LIMIT (%d) - Kachel uebersprungen.",
                        pixel_id, cfg.gaia_row_limit)
            self.db.markiere_kachel(pixel_id, cfg.nside, STATUS_FEHLER, "Gaia ROW_LIMIT erreicht")
            return STATUS_FEHLER, None, None

        # Gaia ist jetzt der EINZIGE Limit-Katalog. Ohne Gaia ist kein
        # sinnvoller Abgleich moeglich (SIMBAD/NED sind nur noch Bonus).
        if not gaia_ok:
            log.warning("Kachel %d: Gaia nicht erreichbar - Kachel bleibt offen.", pixel_id)
            self.db.markiere_kachel(pixel_id, cfg.nside, STATUS_REFERENZ_FEHLT,
                                    "Gaia nicht erreichbar")
            return STATUS_REFERENZ_FEHLT, None, None

        gaia_coords = None
        if gaia_tab is not None and len(gaia_tab) > 0:
            gaia_coords = self.gaia.skycoord_fuer_abgleich(gaia_tab, cfg)
        else:
            log.warning("Kachel %d: Gaia lieferte 0 Quellen - "
                        "Abgleich ohne Limit-Katalog.", pixel_id)

        return None, ref, gaia_coords

    def _lr_kontakte(self, referenzen_mit_limit, bonus_referenzen, radius, cfg):
        """LR-Parameter je Katalog (nur im Modus 'likelihood' relevant).

        Die lokale Referenzdichte wird aus der Kegel-Flaeche geschaetzt:
        rho = n_ref / (pi * r^2). Kataloge ohne Treffer liefern keinen
        Eintrag und fallen auf den Radius-Modus zurueck.
        """
        if cfg.match_modus != "likelihood":
            return None
        flaeche_arcsec2 = np.pi * radius.to_value(u.arcsec) ** 2
        kontakte = {}
        for name, (ref, _limit) in referenzen_mit_limit.items():
            if ref is not None and len(ref) > 0:
                kontakte[name] = {
                    "sigma_arcsec": cfg.match_positionsfehler_arcsec,
                    "dichte_pro_arcsec2": len(ref) / flaeche_arcsec2,
                    "schwelle": cfg.match_lr_schwelle}
        for name, ref in bonus_referenzen.items():
            if ref is not None and len(ref) > 0:
                kontakte[name] = {
                    "sigma_arcsec": cfg.match_positionsfehler_arcsec,
                    "dichte_pro_arcsec2": len(ref) / flaeche_arcsec2,
                    "schwelle": cfg.match_lr_schwelle}
        return kontakte

    def bearbeite_kachel(self, pixel_id: int) -> str:
        cfg = self.config
        coord = self.raster.kachel_zentrum(pixel_id)
        radius = self.raster.suchradius

        # Phase 1: Geometrie-Vorpruefung (Fussabdruck, |b|, Polkappe)
        status = self._kachel_geometrie_status(pixel_id, coord)
        if status is not None:
            return status

        log.info("Kachel %d (RA %.2f, DEC %.2f)", pixel_id, coord.ra.deg, coord.dec.deg)

        # Phase 2: Pan-STARRS laden und filtern (serverseitiger nDetections-Filter)
        ps_roh, ps = self._lade_ps1_gefiltert(pixel_id, coord, radius)
        if ps is None:
            return STATUS_FERTIG

        # Phase 2b: stellarer Lokkus der Kachel (datengeschaetzt, DB-Cache).
        # Fallback auf die Config-Parameter (locus=None), wenn keine
        # Schaetzung moeglich ist (zu wenige Sterne, deaktiviert).
        locus = None
        if cfg.locus_schaetzung_aktiv:
            cached = self.db.locus_laden(pixel_id, cfg.nside)
            if cached is not None:
                locus = locus_aus_db_zeile(cached)
            else:
                locus = schaetze_locus(ps, cfg)
                if locus is not None:
                    self.db.locus_speichern(pixel_id, cfg.nside, locus)
                    log.info("Kachel %d: stellarer Lokkus aus %d Sternen "
                             "geschaetzt (g-r=%.3f, r-i=%.3f).",
                             pixel_id, locus["n"], locus["gr"], locus["ri"])

        # Phase 3: Referenzkataloge abfragen und Verfuegbarkeit pruefen.
        #    Optional parallel pro Kachel; das pro-Host-Rate-Limit
        #    serialisiert Anfragen an denselben Archiv-Host.
        status, ref, gaia_coords = self._referenzen_startklar(pixel_id, ps, coord, radius)
        if status is not None:
            return status
        simbad_tab, simbad_ok = ref["simbad"]
        gaia_tab, gaia_ok, gaia_abgeschnitten = ref["gaia"]
        ned_tab, ned_ok = ref["ned"]
        allwise_tab, allwise_ok = ref.get("allwise", (None, False))
        twomass_tab, twomass_ok = ref.get("twomass", (None, False))
        sdss_tab, sdss_ok = ref.get("sdss", (None, False))
        catwise_tab, catwise_ok = ref.get("catwise", (None, False))
        vlass_tab, vlass_ok = ref.get("vlass", (None, False))
        nvss_tab, nvss_ok = ref.get("nvss", (None, False))
        erosita_tab, erosita_ok = ref.get("erosita", (None, False))
        tycho_tab, tycho_ok = ref.get("tycho", (None, False))

        # Katalog-Versionen protokollieren (wissenschaftliche
        # Reproduzierbarkeit: "nicht im Katalog" ist versionsabhaengig)
        registriere_versionen(self.db, [name for name, ok in (
            ("simbad", simbad_ok), ("gaia", gaia_ok), ("ned", ned_ok),
            ("allwise", allwise_ok), ("twomass", twomass_ok),
            ("sdss", sdss_ok), ("catwise", catwise_ok), ("vlass", vlass_ok),
            ("nvss", nvss_ok),
            ("erosita", erosita_ok), ("tycho", tycho_ok)) if ok])

        # Phase 4: Abgleich mit Gruenden
        quellen = self.panstarrs.skycoord(ps)
        # r-Band statt beste_psf_mag (Minimum ueber g/r/i) fuer Limit-
        # Vergleiche: beste_psf_mag ist systematisch zu hell und erzeugt
        # Kandidatenflut (siehe PanstarrsKatalog.referenz_mag).
        best_mag = self.panstarrs.referenz_mag(ps)

        # Nur noch Gaia als Limit-Katalog: Gaia ist die einzige
        # vollstaendige Durchmusterung. SIMBAD (bibliografisch) und NED
        # (extragalaktisch) sind KEINE vollstaendigen Kataloge — als
        # Limit-Kataloge erzeugten sie massenhaft "luecke"-Fehlalarme.
        # Sie laufen jetzt als Bonus-Kataloge: Treffer verwirft, Fehlen
        # zaehlt nicht als Grund.
        referenzen_mit_limit = {}
        if gaia_coords is not None:
            referenzen_mit_limit["gaia"] = (
                gaia_coords, cfg.katalog_limits.get("gaia", 20.0))

        bonus_referenzen = {}
        if simbad_ok and simbad_tab is not None:
            bonus_referenzen["simbad"] = self.simbad.skycoord(simbad_tab)
        if ned_ok and ned_tab is not None:
            bonus_referenzen["ned"] = self.ned.skycoord(ned_tab)
        if allwise_ok and allwise_tab is not None:
            bonus_referenzen["allwise"] = self.allwise.skycoord(allwise_tab)
        if twomass_ok and twomass_tab is not None:
            bonus_referenzen["twomass"] = self.twomass.skycoord(twomass_tab)
        if sdss_ok and sdss_tab is not None:
            bonus_referenzen["sdss"] = self.sdss.skycoord(sdss_tab)
        if catwise_ok and catwise_tab is not None:
            bonus_referenzen["catwise"] = self.catwise.skycoord(catwise_tab)
        if vlass_ok and vlass_tab is not None:
            bonus_referenzen["vlass"] = self.vlass.skycoord(vlass_tab)
        if nvss_ok and nvss_tab is not None:
            bonus_referenzen["nvss"] = self.nvss.skycoord(nvss_tab)
        if erosita_ok and erosita_tab is not None:
            bonus_referenzen["erosita"] = self.erosita.skycoord(erosita_tab)
        if tycho_ok and tycho_tab is not None:
            # lokaler Offline-Katalog: Treffer verwirft sofort, ganz ohne Netz
            bonus_referenzen["tycho"] = self.tycho.skycoord(tycho_tab)

        # Katalogspezifische Match-Radien: SIMBAD/NED/Tycho ohne PM-Korrektur
        # brauchen grosszuegigere Radien (J2000/~1991 vs. PS1 ~2014, siehe Config).
        match_radien = {
            "simbad": cfg.simbad_match_radius_arcsec,
            "ned": cfg.ned_match_radius_arcsec,
            "tycho": cfg.tycho_match_radius_arcsec,
        }
        abgleich = analysiere_abgleich(
            quellen, best_mag, referenzen_mit_limit, bonus_referenzen,
            cfg.match_radius_arcsec,
            match_modus=cfg.match_modus,
            match_radien=match_radien,
            lr_kontakte=self._lr_kontakte(
                referenzen_mit_limit, bonus_referenzen, radius, cfg))

        bekannt = abgleich["eng_match"] | abgleich["bonus_verworfen"]
        maske = abgleich["luecke_maske"] & ~bekannt
        gruende = list(abgleich["gruende"])

        # 4. Farb-Auffaelligkeiten promovieren (nur unbekannte Objekte)
        #    mit Helligkeitslimit: schwache Objekte haben rauschempfindliche
        #    Farben und wuerden sonst massenhaft zu Kandidaten promoviert.
        g_r, r_i = farb_indizes(ps)
        farb_mask = farb_auffaellig(g_r, r_i, cfg) & ~bekannt & ~maske
        if cfg.farbe_promotion_max_mag is not None:
            farb_mask &= np.isfinite(best_mag) & (best_mag <= cfg.farbe_promotion_max_mag)
        if farb_mask.any():
            maske |= farb_mask
            for i in np.where(farb_mask)[0]:
                gruende[i] = (gruende[i] + "," if gruende[i] else "") + "farbe_auffaellig"

        # 5. Morphologie auf ALLEN gefilterten Objekten (fuer Konflikt-Check)
        erweitert_alle = erweiterungs_maske(ps, cfg)

        # 6. Gaia-Klassifikationskonflikt: Gaia sagt Stern, PS1 sagt ausgedehnt
        if (cfg.konflikt_aktiv and gaia_coords is not None
                and len(gaia_coords) > 0):
            idx, abstand, _ = quellen.match_to_catalog_sky(gaia_coords)
            nah = abstand.to_value(u.arcsec) <= cfg.konflikt_suchradius_arcsec
            stern_wahr = self.gaia.klassifikation(gaia_tab, "stern")[idx]
            konflikt = (nah & np.isfinite(stern_wahr)
                        & (stern_wahr >= cfg.konflikt_stern_wahrscheinlichkeit)
                        & erweitert_alle & ~bekannt & ~maske)
            if konflikt.any():
                maske |= konflikt
                for i in np.where(konflikt)[0]:
                    gruende[i] = (gruende[i] + "," if gruende[i] else "") + "konflikt:gaia_stern"

        # 6b. Artefakt-Flag: sehr helle Nachbarsterne (Beugungsspikes/Ghosts
        #     erzeugen in PS1 scheinbare Objekte). Nur ein Flag am Kandidaten,
        #     kein hartes Verwerfen - echte Begleiter bleiben sichtbar.
        if cfg.heller_nachbar_aktiv and maske.any():
            helle_refs = []
            if gaia_coords is not None and len(gaia_coords) > 0:
                gmag = self.gaia.g_mag(gaia_tab)
                hell = np.isfinite(gmag) & (gmag < cfg.heller_nachbar_max_mag)
                if hell.any():
                    helle_refs.append(gaia_coords[hell])
            if tycho_ok and tycho_tab is not None and len(tycho_tab) > 0:
                vmag = self.tycho.v_mag(tycho_tab)
                hell = np.isfinite(vmag) & (vmag < cfg.heller_nachbar_max_mag)
                if hell.any():
                    helle_refs.append(self.tycho.skycoord(tycho_tab)[hell])
            if helle_refs:
                helle = (helle_refs[0] if len(helle_refs) == 1
                         else concatenate(helle_refs))
                kand_idx = np.where(maske)[0]
                dist = naechste_distanz_arcsec(quellen[kand_idx], helle)
                for j in np.where(dist <= cfg.heller_nachbar_radius_arcsec)[0]:
                    i = kand_idx[j]
                    gruende[i] = (gruende[i] + "," if gruende[i] else "") + \
                        "artefakt:heller_nachbar"

        # 7. Kandidaten speichern (mit Sichtungszaehlung)
        kandidaten = ps[maske]
        erweitert = erweitert_alle[maske]
        mag_g = self.panstarrs.mag(kandidaten, "g")
        mag_r = self.panstarrs.mag(kandidaten, "r")
        mag_i = self.panstarrs.mag(kandidaten, "i")
        ra_arr = spalte_als_floats(kandidaten["raMean"])
        dec_arr = spalte_als_floats(kandidaten["decMean"])
        obj_ids = [str(o) for o in kandidaten["objID"]]
        g_r_k = g_r[maske]
        r_i_k = r_i[maske]
        gruende_k = [gruende[i] for i in np.where(maske)[0]]

        eintraege = [
            (obj_ids[i], float(ra_arr[i]), float(dec_arr[i]),
             _or_none(mag_g[i]), _or_none(mag_r[i]), _or_none(mag_i[i]),
             int(bool(erweitert[i])), pixel_id,
             int(simbad_ok), int(gaia_ok), int(ned_ok),
             int(allwise_ok), int(twomass_ok), int(sdss_ok),
             # vlass_geprueft-Spalte wird fuer NVSS mitverwendet:
             # VLASS ist per Default aus, NVSS ist der Ersatz im
             # gleichen Frequenzband (1,4 GHz). Bei aktiviertem VLASS
             # gilt: vlass_ok ODER nvss_ok.
             int(catwise_ok), int(vlass_ok or nvss_ok), int(erosita_ok),
             gruende_k[i], _or_none(g_r_k[i]), _or_none(r_i_k[i]))
            for i in range(len(kandidaten))
        ]
        neu, bestehend = self.db.kandidat_einfuegen_batch(eintraege)

        # 7a. Farb-Signifikanz gegen den Kachel-Lokkus (bzw. Config-Fallback)
        #     speichern - Grundlage fuer die FDR-Korrektur (spica/fdr.py)
        #     und den Evidenz-Score (spica/evidenz.py).
        farb_eintraege = []
        for i in range(len(kandidaten)):
            d, p = farb_signifikanz(g_r_k[i], r_i_k[i], cfg, locus=locus)
            farb_eintraege.append((obj_ids[i], _or_none(d), _or_none(p)))
        self.db.farb_signifikanz_setzen_batch(farb_eintraege)

        # 7b. Zusatzpruefungen: PS1-Qualitaetsflags / Multi-Filter (optional,
        #     Default aus - das Scan-Verhalten bleibt unveraendert)
        self._zusatzpruefung(kandidaten, obj_ids, ra_arr, dec_arr, cfg)

        log.info("Kachel %d: %d PS1-Objekte, %d nach Filtern, %d Kandidaten "
                 "(%d neu, %d bereits bekannt), Referenzen: SIMBAD=%s Gaia=%s NED=%s "
                 "AllWISE=%s 2MASS=%s SDSS=%s CatWISE=%s VLASS=%s NVSS=%s eROSITA=%s",
                 pixel_id, len(ps_roh), len(ps), len(kandidaten), neu, bestehend,
                 simbad_ok, gaia_ok, ned_ok, allwise_ok, twomass_ok, sdss_ok,
                 catwise_ok, vlass_ok, nvss_ok, erosita_ok)

        # 8. Optional Cutouts
        self._lade_cutouts(pixel_id)

        self.db.markiere_kachel(pixel_id, cfg.nside, STATUS_FERTIG,
                                f"{len(kandidaten)} Kandidaten, {neu} neu",
                                simbad_geprueft=simbad_ok)
        return STATUS_FERTIG

    @staticmethod
    def _filter_anzahl(detektionen) -> int:
        """Anzahl verschiedener PS1-Filter mit endlicher Detektion."""
        if (detektionen is None or len(detektionen) == 0
                or "filterID" not in detektionen.colnames):
            return 0
        ids = spalte_als_floats(detektionen["filterID"])
        return len({int(f) for f in ids if np.isfinite(f)})

    def _zusatzpruefung(self, kandidaten, obj_ids, ra_arr, dec_arr, cfg):
        """PS1-Qualitaetsflags speichern und optional Multi-Filter zaehlen.

        Reale Objekte erscheinen in mehreren PS1-Filtern/Epochen, Artefakte
        haeufig nur in einem. Beides ist per Config optional (Default aus).
        """
        if cfg.ps1_infoflag_aktiv and "objInfoFlag" in kandidaten.colnames:
            flags = spalte_als_floats(kandidaten["objInfoFlag"])
            for i, oid in enumerate(obj_ids):
                if np.isfinite(flags[i]):
                    self.db.kandidat_zusatz_setzen(
                        oid, ps1_infoflag=int(flags[i]))
        if cfg.multifilter_min_bander <= 0:
            return
        for i in range(min(len(obj_ids), cfg.multifilter_max_pruefung)):
            oid = obj_ids[i]
            coord = SkyCoord(ra=float(ra_arr[i]) * u.deg,
                             dec=float(dec_arr[i]) * u.deg, frame="icrs")
            det = self._anfrage(self.panstarrs.detektionen_fuer_obj, oid, coord)
            n_filter = self._filter_anzahl(det)
            self.db.kandidat_zusatz_setzen(oid, n_filter=n_filter)
            if n_filter < cfg.multifilter_min_bander:
                grund = f"multifilter:nur_{n_filter}_filter"
                self.db.grund_vermerken(oid, grund)
                if cfg.multifilter_hart_verwerfen:
                    self.db.verwerfen_nach_obj_id(oid, grund)

    def _lade_cutouts(self, pixel_id: int):
        """Cutouts fuer die hellsten Kandidaten der Kachel (nur wenn aktiv)."""
        cfg = self.config
        if cfg.max_cutouts_pro_lauf <= 0:
            return

        offen = self.db.kandidaten_ohne_cutout(pixel_id, limit=cfg.max_cutouts_pro_lauf)
        for row in offen:
            ziel = self.cutouts.ziel_pfad_fuer(pixel_id, row["obj_id"])
            if self._anfrage(self.cutouts.lade_farb_cutout, row["ra"], row["dec"], ziel):
                self.db.setze_cutout_pfad(row["id"], str(ziel))
                log.info("Cutout gespeichert: %s", ziel)

    # --- Hauptschleifen ----------------------------------------------------

    def _kachel_erledigt(self, pixel_id: int) -> bool:
        vorhanden = self.db.kachel_status(pixel_id, self.config.nside)
        return (vorhanden is not None
                and vorhanden["status"] in (STATUS_FERTIG, STATUS_AUSSERHALB,
                                            STATUS_UEBERSPRUNGEN))

    def _kachel_backoff_aktiv(self, pixel_id: int) -> bool:
        """True, wenn die Kachel wegen wiederholter Fehlschlaege pausiert."""
        vorhanden = self.db.kachel_status(pixel_id, self.config.nside)
        if vorhanden is None:
            return False
        return self._backoff_aktiv_fuer(vorhanden, self.config)

    @staticmethod
    def _backoff_aktiv_fuer(vorhanden, cfg) -> bool:
        """Backoff-Pruefung fuer eine bereits geladene Kachel-Zeile.

        Ab `fehler_backoff_schwelle` Fehlschlaegen wartet die Kachel
        `fehler_backoff_basis_sekunden * 2^(fehler - schwelle)` (gedeckelt
        auf `fehler_backoff_max_sekunden`), gemessen ab dem letzten
        Fehlschlag (zeitstempel der Kachel-Zeile)."""
        if vorhanden["status"] != STATUS_FEHLER:
            return False
        zaehler = vorhanden["fehler_zaehler"] if "fehler_zaehler" in vorhanden.keys() else 0
        if zaehler < cfg.fehler_backoff_schwelle:
            return False
        exponent = zaehler - cfg.fehler_backoff_schwelle
        warten = min(cfg.fehler_backoff_basis_sekunden * (2.0 ** exponent),
                     cfg.fehler_backoff_max_sekunden)
        try:
            zuletzt = datetime.strptime(
                vorhanden["zeitstempel"], "%Y-%m-%d %H:%M:%S"
            ).replace(tzinfo=timezone.utc)
        except (ValueError, TypeError):
            return False
        vergangen = (datetime.now(timezone.utc) - zuletzt).total_seconds()
        return vergangen < warten

    def _plane_kacheln(self, start: int, anzahl: int | None) -> tuple[list, dict]:
        """Bereitet die Scan-Liste vor und filtert Regionen VOR dem Dispatch.

        `anzahl` zaehlt ARBEITS-Kacheln, nicht rohe Kachel-IDs: Der Planer
        laeuft ab `start` vorwaerts ueber den Himmel und sammelt offene
        Kacheln, bis `anzahl` erreicht ist (None/0 = alle offenen bis zum
        Himmel-Ende). Erledigte, pausierte (Backoff) und regions-gefilterte
        Kacheln ueberspringt er dabei automatisch - der Scan springt so von
        allein zur naechsten offenen Kachel, statt nach einem kurzen
        ID-Fenster vorzeitig zu enden.

        Gefilterte Kacheln werden gebatcht in der DB markiert und landen
        nicht in der Arbeitsliste.

        Liefert (arbeitsliste, statistik-dict)."""
        cfg = self.config
        stats = {"gefiltert": 0, "erledigt": 0, "pausiert": 0}
        n_gesamt = self.raster.anzahl_kacheln
        if start >= n_gesamt:
            return [], stats

        ziel = anzahl if anzahl else None  # None = alle offenen Kacheln
        arbeit: list[int] = []
        gefiltert: list[tuple] = []

        # In Chunks vorwaerts laufen und frueh stoppen, sobald genug
        # Arbeits-Kacheln gesammelt sind (Rest bleibt fuer den naechsten Scan).
        CHUNK = 1024
        pos = start
        while pos < n_gesamt and (ziel is None or len(arbeit) < ziel):
            ende = min(pos + CHUNK, n_gesamt)
            ids = np.arange(pos, ende)
            vorhanden = {row["pixel_id"]: row for row in self.db.conn.execute(
                "SELECT pixel_id, status, fehler_zaehler, zeitstempel"
                " FROM kacheln WHERE nside = ? AND pixel_id >= ? AND pixel_id < ?",
                (cfg.nside, int(ids[0]), int(ids[-1]) + 1))}

            coords = self.raster.hp.healpix_to_skycoord(ids)
            dec = coords.dec.deg
            gal_b = (np.abs(coords.galactic.b.deg)
                     if cfg.min_galactic_lat is not None else None)

            for i, pid in enumerate(ids):
                pid = int(pid)
                row = vorhanden.get(pid)
                if row is not None:
                    if row["status"] in (STATUS_FERTIG, STATUS_AUSSERHALB,
                                         STATUS_UEBERSPRUNGEN):
                        stats["erledigt"] += 1
                        continue
                    if self._backoff_aktiv_fuer(row, cfg):
                        stats["pausiert"] += 1
                        continue
                # Regions-Filter (Reihenfolge wie in bearbeite_kachel)
                if dec[i] < cfg.dec_min_panstarrs:
                    gefiltert.append((pid, STATUS_AUSSERHALB,
                                      f"dec={dec[i]:.2f} < {cfg.dec_min_panstarrs}"))
                    continue
                if gal_b is not None and gal_b[i] < cfg.min_galactic_lat:
                    gefiltert.append((pid, STATUS_UEBERSPRUNGEN,
                                      f"|b|={gal_b[i]:.2f} < {cfg.min_galactic_lat}"))
                    continue
                if cfg.max_dec is not None and dec[i] > cfg.max_dec:
                    gefiltert.append((pid, STATUS_UEBERSPRUNGEN,
                                      f"dec={dec[i]:.2f} > {cfg.max_dec} (Polkappe)"))
                    continue
                arbeit.append(pid)
                if ziel is not None and len(arbeit) >= ziel:
                    break
            pos = ende

        if gefiltert:
            self.db.markiere_kacheln_batch(
                [(pid, cfg.nside, status, msg) for pid, status, msg in gefiltert])
            stats["gefiltert"] = len(gefiltert)
        return arbeit, stats

    def _log_scan_plan(self, arbeit: list, stats: dict, worker: int):
        """Verstaendliche Scan-Zusammenfassung (ersetzt das irritierende
        '0 Kacheln auf N Worker verteilt' ohne Erklaerung)."""
        log.info("Scan-Plan: %d zu bearbeiten, %d gefiltert uebersprungen, "
                 "%d bereits erledigt, %d pausiert (Backoff).",
                 len(arbeit), stats["gefiltert"], stats["erledigt"],
                 stats["pausiert"])
        if arbeit:
            log.info("Paralleler Scan: %d Kacheln auf %d Worker verteilt.",
                     len(arbeit), worker)

    def scan(self, start: int = 0, anzahl: int | None = None, stop_event=None):
        """Serieller Scan (worker_anzahl=1)."""
        cfg = self.config
        arbeit, stats = self._plane_kacheln(start, anzahl)
        self._log_scan_plan(arbeit, stats, worker=1)
        for pixel_id in arbeit:
            if stop_event is not None and stop_event.is_set():
                log.info("Stop angefordert - Crawler haelt an.")
                break
            try:
                self.bearbeite_kachel(pixel_id)
            except QuellAusfallError as e:
                log.warning("PS1-Totalausfall erkannt (%s) - Scan bricht ab. "
                            "Neuer Versuch nach der Pause moeglich.", str(e)[:80])
                break
            except Exception as e:
                log.exception("Fehler bei Kachel %d: %s", pixel_id, e)
                self.db.markiere_kachel(pixel_id, cfg.nside, STATUS_FEHLER, str(e)[:500])
            time.sleep(cfg.pause_sekunden)
        self._fdr_nach_scan()

    def _fdr_nach_scan(self):
        """Aktualisiert die FDR-q-Werte nach einem Scan-Lauf (wenn aktiv).

        Fehler werden nur protokolliert - der Scan selbst ist davon
        unberuehrt; die q-Werte koennen jederzeit per CLI `fdr` nachgezogen
        werden.
        """
        if not self.config.fdr_aktiv:
            return
        try:
            q_werte_aktualisieren(self.db, self.config)
        except Exception as e:
            log.warning("FDR-Aktualisierung fehlgeschlagen: %s", e)

    def scan_parallel(self, start: int = 0, anzahl: int | None = None,
                      stop_event=None, worker_anzahl: int | None = None):
        """Paralleler Scan ueber Worker-Threads mit gemeinsamem Rate-Limit."""
        cfg = self.config
        worker = max(1, worker_anzahl or cfg.worker_anzahl)
        if worker == 1:
            return self.scan(start, anzahl, stop_event)

        kacheln, stats = self._plane_kacheln(start, anzahl)
        self._log_scan_plan(kacheln, stats, worker)

        limiter = RateLimiterPool(
            cfg.anfragen_intervall_sekunden,
            adaptiv=cfg.adaptives_rate_limit,
            max_intervall=cfg.rate_limit_max_sekunden)
        local = threading.local()
        crawler_liste = []
        crawler_lock = threading.Lock()

        def hole_crawler() -> Crawler:
            if not hasattr(local, "crawler"):
                c = Crawler(cfg, rate_limiter=limiter)
                local.crawler = c
                with crawler_lock:
                    crawler_liste.append(c)
            return local.crawler

        def arbeite(pid: int):
            if stop_event is not None and stop_event.is_set():
                return pid, "STOP"
            if not PanstarrsKatalog.verfuegbar():
                # PS1-Totalausfall-Pause aktiv: Kachel unveraendert lassen
                return pid, STATUS_PS1_PAUSE
            c = hole_crawler()
            try:
                status = c.bearbeite_kachel(pid)
            except QuellAusfallError:
                return pid, STATUS_PS1_PAUSE
            except Exception as e:
                log.exception("Fehler bei Kachel %d: %s", pid, e)
                c.db.markiere_kachel(pid, cfg.nside, STATUS_FEHLER, str(e)[:500])
                status = STATUS_FEHLER
            time.sleep(cfg.pause_sekunden)
            return pid, status

        with ThreadPoolExecutor(max_workers=worker) as pool:
            futures = [pool.submit(arbeite, pid) for pid in kacheln]
            for fut in as_completed(futures):
                if stop_event is not None and stop_event.is_set():
                    for f in futures:
                        f.cancel()
                    break
                try:
                    _pid, status = fut.result()
                    if status == STATUS_PS1_PAUSE:
                        log.warning(
                            "PS1-Totalausfall erkannt - Scan bricht ab, statt "
                            "Kachel um Kachel in Timeouts zu laufen. Neuer "
                            "Versuch nach der Pause (%.0f min) moeglich; "
                            "fehlgeschlagene Kacheln werden automatisch "
                            "nachgeholt.",
                            cfg.ps1_wiederholung_sekunden / 60.0)
                        for f in futures:
                            f.cancel()
                        break
                except Exception as e:
                    log.error("Worker-Fehler: %s", e)

        for c in crawler_liste:
            try:
                c.db.close()
            except Exception:
                pass
        self._fdr_nach_scan()

    # --- Nachpruefung offener Kandidaten ------------------------------------

    def verify(self, katalog: str = "simbad", limit: int = 500, stop_event=None):
        """Prueft Kandidaten nach, deren Abgleich mit `katalog` noch offen ist.

        Fuer SIMBAD wird zuerst der schnelle TAP-Upload-Abgleich versucht
        (sobald ein Server erreichbar ist); bei Misserfolg Einzelabfrage.
        """
        cfg = self.config
        offen = self.db.offene_kandidaten(katalog, limit=limit)
        if not offen:
            log.info("Keine offenen Kandidaten fuer %s.", katalog)
            return

        log.info("%d Kandidaten mit offenem %s-Abgleich werden nachgeprueft.",
                 len(offen), katalog)

        if katalog == "simbad" and self._verify_simbad_tap(offen):
            return

        client = {"simbad": self.simbad, "gaia": self.gaia, "ned": self.ned,
                  "allwise": self.allwise, "twomass": self.twomass,
                  "sdss": self.sdss, "catwise": self.catwise,
                  "vlass": self.vlass, "nvss": self.nvss, "erosita": self.erosita}[katalog]
        # Katalogspezifischer Verwerf-Radius: SIMBAD/NED ohne PM-Korrektur
        # brauchen grosszuegigere Radien als Gaia (PM-korrigiert) und die
        # Bonus-Kataloge. Der Suchradius (1') muss groesser sein als der
        # Verwerf-Radius, damit PM-Sterne ueberhaupt gefunden werden.
        verwerf_radius_arcsec = {
            "simbad": cfg.simbad_match_radius_arcsec,
            "ned": cfg.ned_match_radius_arcsec,
            "tycho": cfg.tycho_match_radius_arcsec,
        }.get(katalog, cfg.match_radius_arcsec)
        suchradius = max(1.0 * u.arcmin,
                         2.0 * verwerf_radius_arcsec * u.arcsec)
        geprueft = 0
        for row in offen:
            if stop_event is not None and stop_event.is_set():
                log.info("Stop angefordert - Nachpruefung abgebrochen.")
                break
            coord = SkyCoord(ra=row["ra"] * u.deg, dec=row["dec"] * u.deg, frame="icrs")
            try:
                if katalog == "gaia":
                    tab, ok, _ = self._anfrage(client.abfrage, coord, suchradius)
                else:
                    tab, ok = self._anfrage(client.abfrage, coord, suchradius)
            except Exception as e:
                log.warning("Nachpruefung Fehler bei Kandidat %s: %s", row["obj_id"], e)
                break

            if not ok:
                log.info("%s nicht erreichbar - Nachpruefung abgebrochen.", katalog)
                break

            if tab is not None and len(tab) > 0:
                ref = client.skycoord(tab)
                _, abstand, _ = coord.match_to_catalog_sky(ref)
                if abstand.to_value(u.arcsec) <= verwerf_radius_arcsec:
                    self.db.kandidat_verwerfen(row["id"], f"Treffer in {katalog.upper()}")
                    log.info("Kandidat %s verworfen (Treffer in %s, %.1f\").",
                             row["obj_id"], katalog.upper(),
                             abstand.to_value(u.arcsec))
                    geprueft += 1
                    continue

            self.db.kandidat_pruefung_aktualisieren(
                row["id"], **{f"{katalog}_geprueft": True})
            if row is not offen[-1]:
                time.sleep(cfg.pause_sekunden)

        log.info("Nachpruefung fertig: %d verworfen.", geprueft)

    def _verify_simbad_tap(self, offen) -> bool:
        """Schneller SIMBAD-Abgleich per TAP-Upload. True wenn erfolgreich
        durchgefuehrt (auch mit 0 Treffern), False bei Fallback."""
        if not self.simbad.verfuegbar():
            return False
        server = self.simbad.aktiver_server
        tap_url = f"https://{server}/simbad/sim-tap"
        try:
            tap = TapAbgleich(self.config, tap_url)
            ra_werte = [row["ra"] for row in offen]
            dec_werte = [row["dec"] for row in offen]
            treffer = self._anfrage(
                tap.matched_recno, ra_werte, dec_werte,
                self.config.simbad_match_radius_arcsec)
        except Exception as e:
            log.info("TAP-Upload-Abgleich nicht verfuegbar (%s) - "
                     "Fallback auf Einzelabfragen.", str(e)[:120])
            return False

        verworfen = 0
        for i, row in enumerate(offen):
            if i in treffer:
                self.db.kandidat_verwerfen(row["id"], "Treffer in SIMBAD (TAP)")
                verworfen += 1
            else:
                self.db.kandidat_pruefung_aktualisieren(row["id"], simbad_geprueft=True)
        log.info("TAP-Abgleich fertig: %d von %d Kandidaten in SIMBAD gefunden, "
                 "%d verworfen.", len(treffer), len(offen), verworfen)
        return True

    # --- Variabilitaet ------------------------------------------------------

    def pruefe_variabilitaet(self, kandidat_id: int) -> dict:
        """Prueft einen Kandidaten auf Variabilitaet (PS1-Einzelepochen)."""
        row = self.db.kandidat_nach_id(kandidat_id)
        if row is None:
            raise ValueError(f"Kandidat {kandidat_id} nicht gefunden")
        ergebnis = self._anfrage(
            analysiere_objekt, self.panstarrs, row["obj_id"],
            row["ra"], row["dec"], self.config)
        registriere_versionen(self.db, ["panstarrs"])
        var_p = _or_none(ergebnis.get("var_p"))
        if ergebnis.get("variabel"):
            self.db.variabel_setzen(kandidat_id, ergebnis["max_std"],
                                    chi2=ergebnis.get("var_chi2"),
                                    stetson=ergebnis.get("var_stetson"),
                                    p=var_p)
        elif var_p is not None:
            # Auch nicht-variable Kandidaten gehoeren zur FDR-Familie
            # der Variabilitaets-Tests - ihr p-Wert wird mitgespeichert.
            self.db.var_p_setzen(kandidat_id, var_p)
        return ergebnis

    # --- Fremdsurvey-Gegenpruefung (unabhaengige Kataloge) -----------------

    def verify_fremdsurveys(self, limit: int = 500, stop_event=None) -> dict:
        """Prueft offene Kandidaten gegen die aktivierten Fremdsurveys.

        Ein Treffer in einem unabhaengigen Survey verwirft den Kandidaten
        (bekanntes Gegenstueck, Grund "fremdsurvey:<name>"); ohne Treffer
        wird die Pruefung als erledigt vermerkt. Bei Abfragefehlern bleibt
        der Kandidat offen (spaeterer erneuter Versuch).

        Liefert Statistik {geprueft, verworfen, fehler, uebersprungen}.
        """
        cfg = self.config
        surveys = []
        if cfg.nutze_decals:
            surveys.append(("decals", self.decals))
        if cfg.nutze_unwise:
            surveys.append(("unwise", self.unwise))
        if cfg.nutze_gaia_xp:
            surveys.append(("gaia_xp", self.gaia_xp))
        stats = {"geprueft": 0, "verworfen": 0, "fehler": 0, "uebersprungen": 0}
        if not surveys:
            log.info("Fremdsurveys: alle deaktiviert (Config).")
            stats["uebersprungen"] = -1
            return stats

        offen = self.db.offene_kandidaten("fremdsurvey", limit=limit)
        radius = cfg.fremdsurvey_radius_arcsec * u.arcsec
        for row in offen:
            if stop_event is not None and stop_event.is_set():
                break
            coord = SkyCoord(ra=row["ra"] * u.deg, dec=row["dec"] * u.deg,
                             frame="icrs")
            treffer = []
            fehler = False
            for name, katalog in surveys:
                tabelle, ok = self._anfrage(katalog.abfrage, coord, radius)
                if not ok:
                    fehler = True
                    continue
                if tabelle is not None and len(tabelle) > 0:
                    treffer.append(name)
            if fehler and not treffer:
                stats["fehler"] += 1
                continue  # bleibt offen fuer einen spaeteren Versuch
            namen = [n for n, _ in surveys]
            if treffer:
                grund = "fremdsurvey:" + "+".join(treffer)
                self.db.fremdsurvey_setzen(
                    row["id"], f"Treffer in: {', '.join(treffer)}",
                    getroffen=True, grund=grund)
                stats["verworfen"] += 1
            else:
                self.db.fremdsurvey_setzen(
                    row["id"], f"kein Treffer in: {', '.join(namen)}")
                stats["geprueft"] += 1
            registriere_versionen(self.db, namen)
        log.info("Fremdsurveys: %d geprueft, %d verworfen, %d Fehler",
                 stats["geprueft"], stats["verworfen"], stats["fehler"])
        return stats

    # --- SkyBoT-Nachpruefung (Solar-System-Objekte) -------------------------

    def verify_skybot(self, limit: int = 500, stop_event=None):
        """Prueft offene Kandidaten gegen SkyBoT (bekannte Asteroiden/Kometen).

        Fuer jeden Kandidaten werden die PS1-Detektionsepochen geladen und
        bis zu `skybot_max_epochen` repraesentative Epochen an den
        jeweiligen Detektionspositionen gegen SkyBoT geprueft (Beobachter-
        code F51 = Pan-STARRS1). Ein Treffer verwirft den Kandidaten.
        """
        cfg = self.config
        if not cfg.nutze_skybot:
            log.info("SkyBoT-Nachpruefung ist deaktiviert (nutze_skybot=False).")
            return
        offen = self.db.offene_kandidaten("skybot", limit=limit)
        if not offen:
            log.info("Keine offenen Kandidaten fuer SkyBoT.")
            return

        log.info("%d Kandidaten werden gegen SkyBoT geprueft.", len(offen))
        geprueft = verworfen = 0
        for row in offen:
            if stop_event is not None and stop_event.is_set():
                log.info("Stop angefordert - SkyBoT-Nachpruefung abgebrochen.")
                break
            coord = SkyCoord(ra=row["ra"] * u.deg, dec=row["dec"] * u.deg,
                             frame="icrs")
            try:
                detektionen = self._anfrage(
                    self.panstarrs.detektionen_fuer_obj, row["obj_id"], coord)
            except Exception as e:
                log.warning("Detektionen fuer Kandidat %s nicht ladbar: %s",
                            row["obj_id"], str(e)[:80])
                break  # technisches Problem - spaeter erneut versuchen

            namen: list[str] = []
            dienst_ok = True
            for ep_coord, ep_zeit in self._repraesentative_epochen(
                    detektionen, cfg.skybot_max_epochen):
                tab, ok = self._anfrage(
                    self.skybot.abfrage, ep_coord, ep_zeit,
                    cfg.skybot_radius_arcsec)
                if not ok:
                    dienst_ok = False
                    break
                namen.extend(SkybotKatalog.treffer_namen(
                    tab, cfg.skybot_radius_arcsec))

            if not dienst_ok:
                log.info("SkyBoT nicht erreichbar - Nachpruefung abgebrochen.")
                break
            if namen:
                self.db.kandidat_verwerfen(
                    row["id"], "SkyBoT: " + ", ".join(namen[:3]))
                verworfen += 1
                log.info("Kandidat %s verworfen (SkyBoT: %s)",
                         row["obj_id"], ", ".join(namen[:3]))
            else:
                self.db.kandidat_pruefung_aktualisieren(
                    row["id"], skybot_geprueft=True)
            geprueft += 1

        log.info("SkyBoT-Nachpruefung fertig: %d geprueft, %d verworfen.",
                 geprueft, verworfen)

    @staticmethod
    def _repraesentative_epochen(detektionen, max_epochen: int) -> list:
        """Bis zu `max_epochen` (coord, Time)-Paare aus den Detektionen,
        gleichmaessig ueber den Beobachtungszeitraum gestreut."""
        if detektionen is None or len(detektionen) == 0:
            return []
        if "obsTime" not in detektionen.colnames:
            return []
        obs = spalte_als_floats(detektionen["obsTime"])
        ra = spalte_als_floats(detektionen["ra"], u.deg)
        dec = spalte_als_floats(detektionen["dec"], u.deg)
        gueltig = np.isfinite(obs) & np.isfinite(ra) & np.isfinite(dec)
        if not gueltig.any():
            return []
        obs, ra, dec = obs[gueltig], ra[gueltig], dec[gueltig]

        reihenfolge = np.argsort(obs)
        obs, ra, dec = obs[reihenfolge], ra[reihenfolge], dec[reihenfolge]
        n = len(obs)
        if n > max_epochen > 0:
            auswahl = np.unique(np.linspace(0, n - 1, max_epochen).round().astype(int))
        else:
            auswahl = np.arange(n)

        ergebnis = []
        for i in auswahl:
            c = SkyCoord(ra=ra[i] * u.deg, dec=dec[i] * u.deg, frame="icrs")
            ergebnis.append((c, zeit_aus_obstime(obs[i])))
        return ergebnis

    # --- Alert-Stream-Nachpruefung (ZTF-Broker) ------------------------------

    def verify_alerts(self, limit: int = 500, stop_event=None):
        """Prueft offene Kandidaten gegen ZTF Alert-Streams (ALeRCE/Fink).

        Markiert Kandidaten, die aktuell im Alert-Stream auftauchen
        (alerts_aktiv=1), statt sie zu verwerfen - aktuelle Aktivitaet ist
        ein Hinweis, kein Ausschlusskriterium.
        """
        cfg = self.config
        if not cfg.nutze_alertstreams:
            log.info("Alert-Stream-Pruefung ist deaktiviert "
                     "(nutze_alertstreams=False).")
            return
        offen = self.db.offene_kandidaten("alerts", limit=limit)
        if not offen:
            log.info("Keine offenen Kandidaten fuer Alert-Streams.")
            return

        log.info("%d Kandidaten werden gegen Alert-Streams geprueft.", len(offen))
        geprueft = aktiv = 0
        for row in offen:
            if stop_event is not None and stop_event.is_set():
                log.info("Stop angefordert - Alert-Pruefung abgebrochen.")
                break
            ergebnis = self._anfrage(aktivitaet_pruefen, cfg, row["ra"], row["dec"])
            if not ergebnis["ok"]:
                log.info("Alert-Broker nicht erreichbar - Pruefung abgebrochen.")
                break
            self.db.alerts_setzen(row["id"], ergebnis["aktiv"], ergebnis["info"])
            geprueft += 1
            if ergebnis["aktiv"]:
                aktiv += 1
                log.info("Kandidat %s aktiv: %s", row["obj_id"], ergebnis["info"])

        log.info("Alert-Pruefung fertig: %d geprueft, %d aktiv.", geprueft, aktiv)

    # --- Cutouts auf Abruf ---------------------------------------------------

    def cutouts_fuer_shortlist(self, limit: int = 20) -> int:
        """Laedt Cutouts auf Abruf fuer die hellsten `limit` Kandidaten overall."""
        rows = self.db.top_kandidaten_ohne_cutout(limit)
        if not rows:
            log.info("Keine Kandidaten ohne Cutout gefunden.")
            return 0

        log.info("Lade Cutouts fuer %d Kandidaten (Shortlist)...", len(rows))
        erfolg = 0
        for row in rows:
            ziel = self.cutouts.ziel_pfad_fuer(row["pixel_id"], row["obj_id"])
            if self._anfrage(self.cutouts.lade_farb_cutout, row["ra"], row["dec"], ziel):
                self.db.setze_cutout_pfad(row["id"], str(ziel))
                erfolg += 1
                log.info("Cutout gespeichert: %s", ziel)
            else:
                log.warning("Cutout fehlgeschlagen fuer %s", row["obj_id"])
        return erfolg


def _ist_fehler_ergebnis(ergebnis) -> bool:
    """Erkennt die Rueckgabe-Muster der Katalog-Clients als Fehler:
    (tabelle, ok[, ...]) mit ok=False oder ein einzelnes False
    (z. B. Cutout-Download). None/Tabellen gelten als Erfolg
    (leeres Ergebnis ist kein Serverfehler)."""
    if isinstance(ergebnis, bool):
        return not ergebnis
    if (isinstance(ergebnis, tuple) and len(ergebnis) >= 2
            and isinstance(ergebnis[1], bool)):
        return not ergebnis[1]
    return False


def _or_none(wert):
    """NaN/masked -> None (fuer SQLite NULL)."""
    if wert is None:
        return None
    try:
        if not np.isfinite(float(wert)):
            return None
    except (TypeError, ValueError):
        return None
    return float(wert)
