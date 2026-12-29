"""SPICA GUI - grafische Oberflaeche auf Basis von customtkinter.

Start:  py spica_gui.py   (oder: py run_spica.py gui)

Tabs:
  Dashboard  - Datenbank-Statistik, Report, SIMBAD-Nachpruefung
  Scan       - Crawler starten/stoppen (seriell oder parallel) mit Live-Log
  Kandidaten - filterbare Liste mit Detailansicht, Review-Workflow
               (interessant/verwerfen/Notiz), Cutout- und Variabilitaets-Pruefung
  Info       - Ueber SPICA, Ersteller, Icon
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
import logging.handlers
import queue
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path

import customtkinter as ctk
from PIL import Image, ImageTk

from . import __version__
from . import scanmap
from .config import SpicaConfig
from .crawler import Crawler
from .db import Datenbank
from .report import erstelle_report
from .onlineinfo import online_info_abfragen, browser_links
from .tns import tns_pruefen, tns_link
from .aladin import aladin_oeffnen
from .update import (geprueft_aktuellste_version, update_hinweis_text,
                     update_herunterladen, update_helper_skript_erstellen)
from .backup import (backup_erstellen, backup_wiederherstellen,
                     verfuegbare_backups, datenbank_datei_ersetzen)
from .exporter import export_csv, export_html, export_xml
from .hilfe import KAPITEL, kapitel_finden

ASSETS = Path(__file__).resolve().parent.parent / "assets"
ERSTELLER = "CHFDev \u2013 Christian Franke"


def richtung_logging_ein(config: SpicaConfig):
    """Konsolen- und Datei-Logging einrichten (data/spica.log, rotierend)."""
    logger = logging.getLogger("spica")
    logger.setLevel(logging.INFO)
    if logger.handlers:
        return
    konsole = logging.StreamHandler()
    konsole.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)s %(message)s", "%H:%M:%S"))
    logger.addHandler(konsole)
    try:
        pfad = Path(config.log_datei)
        pfad.parent.mkdir(parents=True, exist_ok=True)
        datei = logging.handlers.RotatingFileHandler(
            pfad, maxBytes=5_000_000, backupCount=3, encoding="utf-8")
        datei.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s %(message)s"))
        logger.addHandler(datei)
    except OSError as e:
        logger.warning("Logdatei nicht schreibbar: %s", e)


class QueueHandler(logging.Handler):
    """Leitet Log-Eintraege in eine Queue (fuer die GUI-Logansicht)."""

    def __init__(self, q: queue.Queue):
        super().__init__()
        self.q = q

    def emit(self, record):
        self.q.put(("log", self.format(record)))


def _textbox_append(box, zeile: str, max_lines: int | None = None):
    """Haengt eine Zeile an eine read-only Textbox an (mit Auto-Scroll).

    Bei max_lines werden aelteste Zeilen entfernt, damit die Box bei
    langen Laeufen nicht unbounded waechst.
    """
    box.configure(state="normal")
    box.insert("end", zeile + "\n")
    if max_lines:
        zeilen = int(box.index("end-1c").split(".")[0])
        if zeilen > max_lines:
            box.delete("1.0", f"{zeilen - max_lines + 500}.0")
    box.see("end")
    box.configure(state="disabled")


class SpicaApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.config = SpicaConfig()
        richtung_logging_ein(self.config)
        self.db = Datenbank(self.config.datenbank_pfad)
        self.log_queue: queue.Queue = queue.Queue()
        self.stop_event = threading.Event()
        self.worker: threading.Thread | None = None
        self._worker_fertig_callback = None
        self.ausgewaehlter_kandidat = None
        self._cutout_ref = None   # Bildreferenz gegen Garbage Collection
        self._logo_ref = None
        self._aktive_tab = "dashboard"
        self._kandidaten_map = {}
        self._update_dlg = None  # offenes Update-Dialogfenster (Duplikat-Schutz)
        self._hilfe_aktuelles_kapitel = None  # zuletzt gezeigtes Hilfe-Kapitel

        # Zustand der Scan-Animation (Dashboard rechts)
        self.SCANMAP_BREITE = 512
        self.SCANMAP_HOEHE = 256
        self._scanmap_raster = None      # Kachel-ID je Bildpixel (lazy)
        self._scanmap_nside = None       # nside, fuer das das Raster gilt
        self._scanmap_basis = None       # eingefärbtes Basisbild (numpy)
        self._scanmap_zentren = []       # (ra, dec) der Kandidaten-Kacheln
        self._scanmap_ref = None         # PhotoImage-Referenz gegen GC
        self._scanmap_phase = 0.0        # Sweep-Position
        self._scanmap_phase_marker = 0.0  # Puls-Phase der Kandidaten-Marker
        self._scanmap_letzter_refresh = 0.0

        self.title("SPICA \u2013 Survey Pipeline for Identifying Celestial Anomalies")
        self.geometry("1280x800")
        self.minsize(1100, 680)

        icon_pfad = ASSETS / "spica_icon_256.png"
        if icon_pfad.exists():
            self._icon_ref = tk.PhotoImage(file=str(icon_pfad))
            self.iconphoto(True, self._icon_ref)

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._baue_sidebar()
        self._baue_dashboard()
        self._baue_scan()
        self._baue_kandidaten()
        self._baue_hilfe()
        self._baue_info()
        self._zeige("dashboard")

        self.after(100, self._queue_polling)
        self.protocol("WM_DELETE_WINDOW", self._beenden)

        # Scan-Animation auf dem Dashboard (eigener, leichter Tick)
        self.after(200, self._scanmap_tick)

        # Auto-Backup + Update-Check beim Start (in Background-Thread)
        self.after(500, self._auto_backup_und_update_check)

    # ------------------------------------------------------------------ UI

    def _baue_sidebar(self):
        self.sidebar = ctk.CTkFrame(self, width=210, corner_radius=0)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_rowconfigure(7, weight=1)

        logo_pfad = ASSETS / "spica_icon_128.png"
        if logo_pfad.exists():
            self._logo_ref = ctk.CTkImage(
                light_image=Image.open(logo_pfad), size=(92, 92))
            ctk.CTkLabel(self.sidebar, image=self._logo_ref, text="").grid(
                row=0, column=0, padx=20, pady=(24, 6))

        ctk.CTkLabel(self.sidebar, text="SPICA",
                     font=ctk.CTkFont(size=26, weight="bold")).grid(
            row=1, column=0, padx=20, pady=(0, 2))
        ctk.CTkLabel(self.sidebar,
                     text="Survey Pipeline for Identifying\nCelestial Anomalies",
                     font=ctk.CTkFont(size=10), text_color="gray",
                     justify="center").grid(
            row=2, column=0, padx=12, pady=(0, 18))

        self.nav_buttons = {}
        for i, (key, text) in enumerate([
                ("dashboard", "Dashboard"),
                ("scan", "Scan"),
                ("kandidaten", "Kandidaten"),
                ("hilfe", "Hilfe"),
                ("info", "Info")]):
            btn = ctk.CTkButton(self.sidebar, text=text, anchor="w",
                                command=lambda k=key: self._zeige(k))
            btn.grid(row=3 + i, column=0, padx=16, pady=4, sticky="ew")
            self.nav_buttons[key] = btn

        ctk.CTkLabel(self.sidebar, text=f"v{__version__}\n{ERSTELLER}",
                     font=ctk.CTkFont(size=10), text_color="gray",
                     justify="center").grid(row=8, column=0, padx=10, pady=16)

    def _zeige(self, key: str):
        self._aktive_tab = key
        for name, frame in (("dashboard", self.frame_dashboard),
                            ("scan", self.frame_scan),
                            ("kandidaten", self.frame_kandidaten),
                            ("hilfe", self.frame_hilfe),
                            ("info", self.frame_info)):
            if name == key:
                frame.grid(row=0, column=1, sticky="nsew", padx=18, pady=18)
            else:
                frame.grid_remove()
        for name, btn in self.nav_buttons.items():
            btn.configure(fg_color=("#3b8ed0", "#1f6aa5") if name == key
                          else ("#3a3a3a", "#2b2b2b"))
        if key == "dashboard":
            self._aktualisiere_dashboard()
        elif key == "kandidaten":
            self._kandidaten_laden()
        elif key == "hilfe":
            self._hilfe_kapitel_zeigen(
                self._hilfe_aktuelles_kapitel or KAPITEL[0]["id"])

    # ---------------------------------------------------------- Dashboard

    def _baue_dashboard(self):
        self.frame_dashboard = ctk.CTkFrame(self)
        self.frame_dashboard.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(self.frame_dashboard, text="Dashboard",
                     font=ctk.CTkFont(size=24, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=8, pady=(4, 12))

        self.stats_frame = ctk.CTkFrame(self.frame_dashboard)
        self.stats_frame.grid(row=1, column=0, sticky="ew", padx=8, pady=4)
        self.stats_labels = {}
        for i, schluessel in enumerate([
                "kacheln_gesamt", "kacheln_fertig", "kacheln_fehler",
                "kacheln_ausserhalb", "kacheln_uebersprungen",
                "kandidaten_aktiv", "kandidaten_interessant",
                "kandidaten_variabel", "kandidaten_verworfen",
                "kandidaten_mit_cutout", "simbad_nachpruefung_offen",
                "skybot_nachpruefung_offen", "kandidaten_aktiv_alerts"]):
            ctk.CTkLabel(self.stats_frame, text=schluessel.replace("_", " "),
                         anchor="w").grid(row=i, column=0, sticky="w",
                                            padx=16, pady=4)
            lbl = ctk.CTkLabel(self.stats_frame, text="-", anchor="e",
                               font=ctk.CTkFont(weight="bold"))
            lbl.grid(row=i, column=1, sticky="e", padx=16, pady=4)
            self.stats_labels[schluessel] = lbl
        self.stats_frame.grid_columnconfigure(1, weight=1)

        aktionen = ctk.CTkFrame(self.frame_dashboard, fg_color="transparent")
        aktionen.grid(row=2, column=0, sticky="w", padx=8, pady=16)
        ctk.CTkButton(aktionen, text="Aktualisieren",
                      command=self._aktualisiere_dashboard).grid(
            row=0, column=0, padx=(0, 8))
        ctk.CTkButton(aktionen, text="Report erzeugen",
                      command=self._report_erzeugen).grid(row=0, column=1, padx=8)
        ctk.CTkButton(aktionen, text="Konfiguration",
                      command=self._config_editor_oeffnen).grid(row=0, column=2, padx=8)
        ctk.CTkButton(aktionen, text="Update pruefen",
                      command=self._update_pruefen).grid(row=0, column=3, padx=8)
        ctk.CTkButton(aktionen, text="Backup erstellen",
                      command=self._backup_erstellen).grid(row=0, column=4, padx=8)
        ctk.CTkButton(aktionen, text="DB wiederherstellen…",
                      command=self._db_wiederherstellen).grid(row=0, column=5, padx=8)

        verify_frame = ctk.CTkFrame(aktionen, fg_color="transparent")
        verify_frame.grid(row=0, column=6, padx=8)
        ctk.CTkLabel(verify_frame, text="Verify-Limit:").grid(row=0, column=0)
        self.entry_verify_limit = ctk.CTkEntry(verify_frame, width=70)
        self.entry_verify_limit.insert(0, "200")
        self.entry_verify_limit.grid(row=0, column=1, padx=6)
        ctk.CTkButton(verify_frame, text="SIMBAD-Nachpruefung starten",
                      command=self._verify_starten).grid(row=0, column=2)

        self.dashboard_status = ctk.CTkLabel(self.frame_dashboard, text="",
                                             text_color="gray")
        self.dashboard_status.grid(row=3, column=0, sticky="w", padx=8, pady=8)

        # Unterer Bereich zweigeteilt: Live-Log links, Scan-Animation rechts
        unten = ctk.CTkFrame(self.frame_dashboard, fg_color="transparent")
        unten.grid(row=4, column=0, sticky="nsew", padx=8, pady=(4, 8))
        unten.grid_columnconfigure(0, weight=1, uniform="dashboard_unten")
        unten.grid_columnconfigure(1, weight=1, uniform="dashboard_unten")
        unten.grid_rowconfigure(1, weight=1)
        self.frame_dashboard.grid_rowconfigure(4, weight=1)

        # Links: Live-Log (Terminal-Ansicht fuer alle Aufgaben)
        ctk.CTkLabel(unten, text="Live-Log",
                     font=ctk.CTkFont(size=14, weight="bold"),
                     anchor="w").grid(row=0, column=0, sticky="w",
                                      pady=(0, 2))
        self.dashboard_log_box = ctk.CTkTextbox(
            unten, wrap="word", height=240,
            font=ctk.CTkFont(family="Consolas", size=12))
        self.dashboard_log_box.grid(row=1, column=0, sticky="nsew",
                                    padx=(0, 4))
        self.dashboard_log_box.configure(state="disabled")

        # Rechts: Scan-Animation (HEALPix-Kachelstatus als Himmelskarte)
        ctk.CTkLabel(unten, text="Scan-Animation",
                     font=ctk.CTkFont(size=14, weight="bold"),
                     anchor="w").grid(row=0, column=1, sticky="w",
                                      pady=(0, 2))
        self.scanmap_label = tk.Label(unten, bg="#2b2b2b",
                                      highlightthickness=0)
        self.scanmap_label.grid(row=1, column=1, sticky="nsew", padx=(4, 0))

        # Legende + Statuszeile unter der Karte
        legende = ctk.CTkFrame(unten, fg_color="transparent")
        legende.grid(row=2, column=1, sticky="w", padx=(4, 0), pady=(2, 0))
        for i, (farbe, text) in enumerate([
                ("#1e783c", "fertig"), ("#a53232", "Fehler"),
                ("#eba528", "Kandidaten"), ("#414150", "uebersprungen"),
                ("#101624", "offen")]):
            tk.Label(legende, bg=farbe, width=2, height=1,
                     highlightthickness=0).grid(row=0, column=i * 2,
                                                padx=(0, 2))
            ctk.CTkLabel(legende, text=text, font=ctk.CTkFont(size=11)).grid(
                row=0, column=i * 2 + 1, padx=(0, 8))
        self.scanmap_status = ctk.CTkLabel(
            unten, text="", text_color="gray", font=ctk.CTkFont(size=11))
        self.scanmap_status.grid(row=3, column=1, sticky="w", padx=(4, 0))

    def _aktualisiere_dashboard(self):
        try:
            statistik = self.db.statistik()
        except sqlite3.OperationalError as e:
            self.dashboard_status.configure(text=f"DB-Fehler: {e}")
            return
        for schluessel, lbl in self.stats_labels.items():
            lbl.configure(text=str(statistik.get(schluessel, "-")))
        self.dashboard_status.configure(
            text=f"Datenbank: {self.config.datenbank_pfad}")

    # ------------------------------------------------------ Scan-Animation

    def _scanmap_tick(self):
        """Leichter Tick fuer die Dashboard-Karte (alle ~120 ms)."""
        try:
            if self._aktive_tab == "dashboard" and self.winfo_exists():
                self._scanmap_frame_zeichnen()
        except Exception:
            pass  # Animation darf die GUI nie zum Absturz bringen
        self.after(120, self._scanmap_tick)

    def _scanmap_frame_zeichnen(self):
        """Zeichnet ein Animations-Frame: Basisbild + optional Radar-Sweep."""
        scan_aktiv = bool(self.worker and self.worker.is_alive())
        nside = self.config.nside

        # Raster lazy aufbauen (bei nside-Wechsel neu)
        if self._scanmap_raster is None or self._scanmap_nside != nside:
            self._scanmap_raster = scanmap.pixel_raster(
                nside, self.SCANMAP_BREITE, self.SCANMAP_HOEHE)
            self._scanmap_nside = nside
            self._scanmap_basis = None
            self._scanmap_letzter_refresh = 0.0

        # Kachel-Status alle 2 s aus der DB nachladen
        jetzt = time.monotonic()
        if jetzt - self._scanmap_letzter_refresh > 2.0:
            self._scanmap_status_laden(nside)
            self._scanmap_letzter_refresh = jetzt

        if self._scanmap_basis is None:
            return

        # Pulsierende Kandidaten-Marker (laufen auch im Leerlauf, damit
        # Kandidaten auf der Karte ins Auge fallen)
        self._scanmap_phase_marker = (self._scanmap_phase_marker + 0.12) % 6.2832
        bild = scanmap.marker_zeichnen(
            self._scanmap_basis, self._scanmap_zentren,
            phase=self._scanmap_phase_marker)

        if scan_aktiv:
            # Radar-Sweep laeuft nur, waehrend ein Scan aktiv ist
            self._scanmap_phase = (self._scanmap_phase + 6.0) % self.SCANMAP_BREITE
            bild = scanmap.radar_sweep(bild, self._scanmap_phase)

        photo = ImageTk.PhotoImage(Image.fromarray(bild))
        self.scanmap_label.configure(image=photo)
        self._scanmap_ref = photo
        self.scanmap_status.configure(
            text=(("Scan laeuft - Sweep aktiv" if scan_aktiv
                   else "Kein Scan aktiv")
                  + f"  |  nside={nside}  |  RA 0-360°, DEC +90..-90°"))

    def _scanmap_status_laden(self, nside: int):
        """Liest Kachel-Status und Kandidaten-Kacheln aus der DB (GUI-Thread)."""
        try:
            status = {pid: st for pid, st in self.db.conn.execute(
                "SELECT pixel_id, status FROM kacheln WHERE nside = ?",
                (nside,))}
            kandidat_pixel = {r[0] for r in self.db.conn.execute(
                "SELECT DISTINCT pixel_id FROM kandidaten "
                "WHERE verworfen = 0 AND pixel_id IS NOT NULL")}
        except sqlite3.Error:
            return
        self._scanmap_basis = scanmap.basis_karte(
            nside, self._scanmap_raster, status, kandidat_pixel,
            dec_min_panstarrs=self.config.dec_min_panstarrs)
        self._scanmap_zentren = scanmap.kandidat_zentren(nside, kandidat_pixel)

    def _report_erzeugen(self):
        try:
            pfad = erstelle_report(self.config, self.db)
            self.dashboard_status.configure(text=f"Report: {pfad}")
        except Exception as e:
            self.dashboard_status.configure(text=f"Report-Fehler: {e}")

    def _verify_starten(self):
        if self.worker and self.worker.is_alive():
            self.dashboard_status.configure(text="Ein Lauf ist bereits aktiv.")
            return
        try:
            limit = int(self.entry_verify_limit.get() or 200)
        except ValueError:
            limit = 200
        self.dashboard_status.configure(text="SIMBAD-Nachpruefung laeuft...")
        self._starte_worker(
            lambda c: c.verify(katalog="simbad", limit=limit,
                               stop_event=self.stop_event),
            fertig_callback=lambda: self.dashboard_status.configure(text="Verify beendet."))

    def _update_pruefen(self):
        """Prueft manuell nach neuen SPICA-Versionen auf GitHub."""
        self.dashboard_status.configure(text="Pruefe nach Updates...")

        def run():
            ergebnis = geprueft_aktuellste_version()
            self.log_queue.put(("update_fertig", ergebnis))

        threading.Thread(target=run, daemon=True).start()

    def _backup_erstellen(self):
        """Erstellt manuell ein Datenbank-Backup."""
        self.dashboard_status.configure(text="Erstelle Backup...")

        def run():
            pfad = backup_erstellen(
                self.config.datenbank_pfad,
                self.config.backup_ordner,
                self.config.backup_max_anzahl,
            )
            self.log_queue.put(("backup_fertig", pfad))

        threading.Thread(target=run, daemon=True).start()

    def _db_wiederherstellen(self):
        """Liest eine externe DB-Datei (z. B. Backup) in das Programm ein.

        Ablauf: Datei waehlen -> Inhalt pruefen -> Bestaetigung ->
        Sicherheits-Backup der aktuellen DB -> Datei ersetzen -> neu oeffnen.
        """
        pfad = filedialog.askopenfilename(
            title="Datenbank-Datei auswählen",
            filetypes=[("SQLite-Datenbank", "*.db"), ("Alle Dateien", "*.*")])
        if not pfad:
            return

        # Inhalt der ausgewaehlten Datei pruefen (read-only)
        try:
            conn = sqlite3.connect(f"file:{pfad}?mode=ro", uri=True)
            n_kand = conn.execute("SELECT COUNT(*) FROM kandidaten").fetchone()[0]
            n_kach = conn.execute("SELECT COUNT(*) FROM kacheln").fetchone()[0]
            conn.close()
        except sqlite3.Error as e:
            self.dashboard_status.configure(
                text=f"Ungueltige Datenbank-Datei: {e}", text_color="#a53f3f")
            return

        if not messagebox.askyesno(
                "Datenbank wiederherstellen",
                f"Ausgewaehlte Datei: {Path(pfad).name}\n"
                f"Enthaelt: {n_kand} Kandidaten, {n_kach} Kacheln\n\n"
                "Die AKTUELLE Datenbank wird UeBERSCHRIEBEN.\n"
                "Zuvor wird automatisch ein Sicherheits-Backup erstellt.\n\n"
                "Fortfahren?"):
            return

        # Sicherheits-Backup der aktuellen DB, dann ersetzen und neu oeffnen
        backup_erstellen(self.config.datenbank_pfad,
                         self.config.backup_ordner,
                         self.config.backup_max_anzahl)
        self.db.close()
        ok = datenbank_datei_ersetzen(pfad, self.config.datenbank_pfad)
        self.db = Datenbank(self.config.datenbank_pfad)

        if ok:
            self.dashboard_status.configure(
                text=f"Datenbank geladen: {n_kand} Kandidaten, {n_kach} Kacheln",
                text_color="gray")
            self._log_append(
                f"Datenbank wiederhergestellt: {pfad} "
                f"({n_kand} Kandidaten, {n_kach} Kacheln)")
            self._aktualisiere_dashboard()
            if self._aktive_tab == "kandidaten":
                self._kandidaten_laden()
        else:
            self.dashboard_status.configure(
                text="Wiederherstellung fehlgeschlagen (Details im Log).",
                text_color="#a53f3f")

    def _auto_backup_und_update_check(self):
        """Wird beim Start aufgerufen: Auto-Backup + Update-Check."""
        if self.config.backup_bei_start:
            pfad = backup_erstellen(
                self.config.datenbank_pfad,
                self.config.backup_ordner,
                self.config.backup_max_anzahl,
            )
            if pfad:
                self._log_append(f"Auto-Backup: {pfad.name}")

        if self.config.update_check_aktiv:
            def run():
                ergebnis = geprueft_aktuellste_version()
                self.log_queue.put(("update_fertig", ergebnis))
            threading.Thread(target=run, daemon=True).start()

    # ---------------------------------------------------------- Auto-Update

    def _update_dialog_oeffnen(self, ergebnis: dict):
        """Dialog: neue Version herunterladen und automatisch installieren?

        Nur in der installierten (gefrorenen) App sinnvoll - im Dev-Betrieb
        (py spica_gui.py) faellt der Aufrufer auf den Browser-Link zurueck.
        """
        if self._update_dlg is not None and self._update_dlg.winfo_exists():
            return  # Dialog ist bereits offen

        dlg = ctk.CTkToplevel(self)
        dlg.title("SPICA Update")
        dlg.geometry("480x300")
        dlg.transient(self)
        self._update_dlg = dlg

        gross_mb = (ergebnis.get("asset_size") or 0) / 1e6
        info = (
            f"Neue Version {ergebnis['neueste']} verfuegbar "
            f"(installiert: {ergebnis['aktuell']}).\n\n"
            f"Release: {ergebnis['release_name']}\n"
            f"Download: {ergebnis.get('asset_name', '')} ({gross_mb:.0f} MB)\n\n"
            "Herunterladen und installieren?\n"
            "SPICA wird dazu kurz beendet, das Setup startet mit "
            "UAC-Bestaetigung,\nund SPICA wird anschliessend neu gestartet. "
            "Vorher wird ein Backup erstellt.")
        ctk.CTkLabel(dlg, text=info, justify="left", wraplength=440).pack(
            padx=20, pady=(20, 10))

        self._update_fortschritt = ctk.CTkProgressBar(dlg, width=440)
        self._update_fortschritt.set(0)
        self._update_fortschritt.pack(padx=20, pady=5)
        self._update_status = ctk.CTkLabel(dlg, text="", text_color="gray")
        self._update_status.pack(padx=20, pady=5)

        button_frame = ctk.CTkFrame(dlg, fg_color="transparent")
        button_frame.pack(pady=15)
        self._update_ja_button = ctk.CTkButton(
            button_frame, text="Ja, installieren",
            command=lambda: self._update_download_starten(ergebnis))
        self._update_ja_button.pack(side="left", padx=10)
        self._update_nein_button = ctk.CTkButton(
            button_frame, text="Später", fg_color="gray",
            command=dlg.destroy)
        self._update_nein_button.pack(side="left", padx=10)

        dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
        dlg.grab_set()

    def _update_download_starten(self, ergebnis: dict):
        """Startet den Download in einem Worker-Thread."""
        self._update_ja_button.configure(state="disabled")
        self._update_nein_button.configure(state="disabled")
        self._update_status.configure(text="Laedt herunter...",
                                      text_color="gray")

        def run():
            ziel_ordner = Path(tempfile.gettempdir()) / "SPICA-Update"

            def fortschritt(geladen, gesamt):
                self.log_queue.put(("update_fortschritt", (geladen, gesamt)))

            res = update_herunterladen(ergebnis, ziel_ordner, fortschritt)
            self.log_queue.put(("update_download_fertig", res))

        threading.Thread(target=run, daemon=True).start()

    def _update_download_auswerten(self, res: dict):
        """Wird im GUI-Thread nach dem Download aufgerufen."""
        if not res.get("erfolg"):
            fehler = res.get("fehler", "Unbekannter Fehler")
            self._log_append(f"Update-Download fehlgeschlagen: {fehler}")
            if self._update_dlg is not None and self._update_dlg.winfo_exists():
                self._update_status.configure(text=f"Fehler: {fehler}",
                                              text_color="#a53f3f")
                self._update_ja_button.configure(state="normal")
                self._update_nein_button.configure(state="normal")
            return

        pfad = res["pfad"]
        self._log_append(f"Update heruntergeladen und geprueft: {pfad.name}")

        # Frisch-Backup vor dem Upgrade
        try:
            backup = backup_erstellen(
                self.config.datenbank_pfad,
                self.config.backup_ordner,
                self.config.backup_max_anzahl)
            if backup:
                self._log_append(f"Backup vor Update: {backup.name}")
        except Exception as e:
            self._log_append(f"Backup vor Update fehlgeschlagen: {e}")

        # Helper starten, der nach dem Beenden das Setup ausfuehrt
        try:
            install_ordner = Path(sys.executable).resolve().parent
            helper = (Path(tempfile.gettempdir()) / "SPICA-Update"
                      / "update_helper.ps1")
            update_helper_skript_erstellen(pfad, install_ordner, helper)
            subprocess.Popen(
                ["powershell", "-ExecutionPolicy", "Bypass",
                 "-WindowStyle", "Hidden", "-File", str(helper)],
                creationflags=(getattr(subprocess, "DETACHED_PROCESS", 0x8)
                               | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP",
                                         0x200)))
        except Exception as e:
            self._log_append(f"Update-Helper konnte nicht starten: {e}")
            if self._update_dlg is not None and self._update_dlg.winfo_exists():
                self._update_status.configure(
                    text=f"Fehler: {e}", text_color="#a53f3f")
                self._update_ja_button.configure(state="normal")
                self._update_nein_button.configure(state="normal")
            return

        self._log_append("Setup wird gestartet - SPICA wird beendet.")
        self.after(300, self._beenden)

    def _config_editor_oeffnen(self):
        """Oeffnet einen Dialog zum Bearbeiten der wichtigsten Config-Werte."""
        dlg = ctk.CTkToplevel(self)
        dlg.title("SPICA Konfiguration")
        dlg.geometry("500x600")
        dlg.transient(self)
        dlg.grab_set()

        cfg = self.config
        felder = [
            ("kandidaten_max_mag_r", "Max. Magnitude (leer = aus)", "22.5"),
            ("match_radius_arcsec", "Match-Radius [arcsec]", "3.0"),
            ("min_detections", "Min. Detektionen (PS1)", "2"),
            ("extended_schwelle", "Morphologie-Schwelle (PSF-Kron)", "0.05"),
            ("variabilitaet_schwelle_mag", "Variabilitaets-Schwelle [mag]", "0.3"),
            ("variabilitaet_min_epochen", "Min. Epochen fuer Variabilitaet", "5"),
            ("farbe_gr_min", "Farbfenster g-r min", "-0.5"),
            ("farbe_gr_max", "Farbfenster g-r max", "2.5"),
            ("farbe_ri_min", "Farbfenster r-i min", "-0.5"),
            ("farbe_ri_max", "Farbfenster r-i max", "2.0"),
            ("worker_anzahl", "Parallele Worker", "4"),
            ("anfragen_intervall_sekunden", "Anfragen-Intervall [s]", "1.0"),
            ("pause_sekunden", "Pause zwischen Kacheln [s]", "3.0"),
            ("update_auto_install_aktiv", "Auto-Update-Dialog (1=an, 0=aus)", "1"),
        ]

        entries = {}
        for i, (attr, label, default) in enumerate(felder):
            ctk.CTkLabel(dlg, text=label, anchor="w").grid(
                row=i, column=0, sticky="w", padx=20, pady=4)
            entry = ctk.CTkEntry(dlg, width=120)
            aktueller = getattr(cfg, attr, default)
            entry.insert(0, str(aktueller if aktueller is not None else ""))
            entry.grid(row=i, column=1, padx=20, pady=4)
            entries[attr] = entry

        def speichern():
            for attr, entry in entries.items():
                wert_str = entry.get().strip()
                aktuell = getattr(cfg, attr)
                try:
                    if wert_str == "":
                        neu = None
                    elif isinstance(aktuell, bool):
                        neu = wert_str.lower() in ("1", "true", "ja")
                    elif isinstance(aktuell, int):
                        neu = int(wert_str)
                    else:
                        neu = float(wert_str)
                    setattr(cfg, attr, neu)
                except ValueError:
                    pass  # Ungueltige Werte ignorieren
            self.dashboard_status.configure(text="Konfiguration aktualisiert.")
            dlg.destroy()

        btn_frame = ctk.CTkFrame(dlg, fg_color="transparent")
        btn_frame.grid(row=len(felder), column=0, columnspan=2, pady=16)
        ctk.CTkButton(btn_frame, text="Speichern",
                      command=speichern).grid(row=0, column=0, padx=8)
        ctk.CTkButton(btn_frame, text="Abbrechen",
                      command=dlg.destroy).grid(row=0, column=1, padx=8)

    # --------------------------------------------------------------- Scan

    def _baue_scan(self):
        self.frame_scan = ctk.CTkFrame(self)
        self.frame_scan.grid_columnconfigure(0, weight=1)
        self.frame_scan.grid_rowconfigure(3, weight=1)

        ctk.CTkLabel(self.frame_scan, text="Himmels-Scan",
                     font=ctk.CTkFont(size=24, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=8, pady=(4, 12))

        eingaben = ctk.CTkFrame(self.frame_scan, fg_color="transparent")
        eingaben.grid(row=1, column=0, sticky="w", padx=8, pady=4)

        ctk.CTkLabel(eingaben, text="Start-Kachel:").grid(row=0, column=0)
        self.entry_start = ctk.CTkEntry(eingaben, width=90)
        self.entry_start.insert(0, "0")
        self.entry_start.grid(row=0, column=1, padx=(6, 16))

        ctk.CTkLabel(eingaben, text="Anzahl (0 = alle offenen):").grid(row=0, column=2)
        self.entry_anzahl = ctk.CTkEntry(eingaben, width=90)
        self.entry_anzahl.insert(0, "10")
        self.entry_anzahl.grid(row=0, column=3, padx=(6, 16))

        ctk.CTkLabel(eingaben, text="nside:").grid(row=0, column=4)
        self.entry_nside = ctk.CTkEntry(eingaben, width=70)
        self.entry_nside.insert(0, str(self.config.nside))
        self.entry_nside.grid(row=0, column=5, padx=(6, 16))

        ctk.CTkLabel(eingaben, text="Worker:").grid(row=0, column=6)
        self.entry_worker = ctk.CTkEntry(eingaben, width=60)
        self.entry_worker.insert(0, str(self.config.worker_anzahl))
        self.entry_worker.grid(row=0, column=7, padx=(6, 16))

        self.button_scan_start = ctk.CTkButton(
            eingaben, text="Scan starten", command=self._scan_start)
        self.button_scan_start.grid(row=0, column=8, padx=8)
        self.button_scan_stop = ctk.CTkButton(
            eingaben, text="Stop", command=self._scan_stop,
            fg_color="#a53f3f", hover_color="#8a3232", state="disabled")
        self.button_scan_stop.grid(row=0, column=9, padx=8)

        self.scan_status = ctk.CTkLabel(self.frame_scan, text="Bereit.",
                                        text_color="gray")
        self.scan_status.grid(row=2, column=0, sticky="w", padx=8, pady=6)

        self.log_box = ctk.CTkTextbox(self.frame_scan, wrap="word",
                                      font=ctk.CTkFont(family="Consolas", size=12))
        self.log_box.grid(row=3, column=0, sticky="nsew", padx=8, pady=(4, 8))
        self.log_box.configure(state="disabled")

    def _scan_start(self):
        if self.worker and self.worker.is_alive():
            return
        try:
            start = int(self.entry_start.get() or 0)
            anzahl = int(self.entry_anzahl.get() or 0) or None
            nside = int(self.entry_nside.get() or self.config.nside)
            worker = max(1, int(self.entry_worker.get() or 1))
        except ValueError:
            self.scan_status.configure(text="Ungueltige Eingabe.")
            return
        self.config.nside = nside
        self.config.worker_anzahl = worker
        self._setze_scan_aktiv(True)
        self._starte_worker(
            lambda c: c.scan_parallel(start=start, anzahl=anzahl,
                                      stop_event=self.stop_event,
                                      worker_anzahl=worker))

    def _scan_stop(self):
        self.stop_event.set()
        self.scan_status.configure(text="Stop angefordert \u2013 warte auf Kachelende...")

    def _setze_scan_aktiv(self, aktiv: bool):
        self.button_scan_start.configure(state="disabled" if aktiv else "normal")
        self.button_scan_stop.configure(state="normal" if aktiv else "disabled")
        self.scan_status.configure(text="Scan laeuft..." if aktiv else "Bereit.")

    def _log_append(self, zeile: str):
        # Scan-Tab und Dashboard-Live-Log gleichzeitig beschicken
        scan_box = getattr(self, "log_box", None)
        if scan_box is not None:
            _textbox_append(scan_box, zeile)
        dashboard_box = getattr(self, "dashboard_log_box", None)
        if dashboard_box is not None:
            _textbox_append(dashboard_box, zeile, max_lines=5000)

    # ---------------------------------------------------------- Kandidaten

    def _baue_kandidaten(self):
        self.frame_kandidaten = ctk.CTkFrame(self)
        self.frame_kandidaten.grid_columnconfigure(0, weight=3)
        self.frame_kandidaten.grid_columnconfigure(1, weight=2)
        self.frame_kandidaten.grid_rowconfigure(3, weight=1)

        ctk.CTkLabel(self.frame_kandidaten, text="Kandidaten",
                     font=ctk.CTkFont(size=24, weight="bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=8, pady=(4, 12))

        filter_frame = ctk.CTkFrame(self.frame_kandidaten, fg_color="transparent")
        filter_frame.grid(row=1, column=0, columnspan=2, sticky="w", padx=8, pady=4)

        self.check_ausgedehnt = ctk.CTkCheckBox(
            filter_frame, text="nur ausgedehnte")
        self.check_ausgedehnt.grid(row=0, column=0, padx=(0, 10))

        self.check_variabel = ctk.CTkCheckBox(
            filter_frame, text="nur variable")
        self.check_variabel.grid(row=0, column=1, padx=(0, 10))

        ctk.CTkLabel(filter_frame, text="Status:").grid(row=0, column=2)
        self.option_status = ctk.CTkOptionMenu(
            filter_frame, values=["alle", "offen", "interessant"],
            command=lambda _wahl: self._kandidaten_laden(), width=110)
        self.option_status.set("alle")
        self.option_status.grid(row=0, column=3, padx=(6, 10))

        ctk.CTkLabel(filter_frame, text="max. Mag:").grid(row=0, column=4)
        self.entry_max_mag = ctk.CTkEntry(filter_frame, width=70)
        self.entry_max_mag.insert(0, "22.5")
        self.entry_max_mag.grid(row=0, column=5, padx=(6, 10))

        ctk.CTkLabel(filter_frame, text="Limit:").grid(row=0, column=6)
        self.entry_limit = ctk.CTkEntry(filter_frame, width=70)
        self.entry_limit.insert(0, "200")
        self.entry_limit.grid(row=0, column=7, padx=(6, 10))

        ctk.CTkButton(filter_frame, text="Liste aktualisieren",
                      command=self._kandidaten_laden).grid(row=0, column=8)

        # Batch-Aktionen (Mehrfachauswahl in der Liste)
        batch_frame = ctk.CTkFrame(self.frame_kandidaten, fg_color="transparent")
        batch_frame.grid(row=2, column=0, columnspan=2, sticky="w", padx=8, pady=(0, 4))
        ctk.CTkLabel(batch_frame, text="Auswahl:", text_color="gray").grid(
            row=0, column=0, padx=(0, 6))
        self.btn_batch_interessant = ctk.CTkButton(
            batch_frame, text="Als interessant", width=110, height=24,
            command=lambda: self._batch_review("interessant"))
        self.btn_batch_interessant.grid(row=0, column=1, padx=4)
        self.btn_batch_verwerfen = ctk.CTkButton(
            batch_frame, text="Verwerfen", width=90, height=24,
            fg_color="#a53f3f", hover_color="#8a3232",
            command=lambda: self._batch_review("verworfen"))
        self.btn_batch_verwerfen.grid(row=0, column=2, padx=4)
        self.btn_batch_offen = ctk.CTkButton(
            batch_frame, text="Wieder offen", width=100, height=24,
            command=lambda: self._batch_review("offen"))
        self.btn_batch_offen.grid(row=0, column=3, padx=4)
        self.btn_export = ctk.CTkButton(
            batch_frame, text="Export…", width=90, height=24,
            command=self._export_dialog)
        self.btn_export.grid(row=0, column=4, padx=(12, 4))
        self.btn_farb_diagramm = ctk.CTkButton(
            batch_frame, text="Farb-Diagramm", width=110, height=24,
            command=self._farb_diagramm_zeigen)
        self.btn_farb_diagramm.grid(row=0, column=5, padx=4)

        # Liste (Treeview)
        listen_frame = ctk.CTkFrame(self.frame_kandidaten)
        listen_frame.grid(row=3, column=0, sticky="nsew", padx=(8, 4), pady=8)
        listen_frame.grid_rowconfigure(0, weight=1)
        listen_frame.grid_columnconfigure(0, weight=1)

        style = ttk.Style()
        style.theme_use("clam")
        dunkel = ctk.get_appearance_mode().lower() == "dark"
        bg = "#242424" if dunkel else "#f0f0f0"
        fg = "#e6e6e6" if dunkel else "#1a1a1a"
        heading_bg = "#2f2f2f" if dunkel else "#e0e0e0"
        heading_active = "#3a3a3a" if dunkel else "#d0d0d0"
        sel_bg = "#1f6aa5"
        sel_fg = "#ffffff"
        style.configure("Treeview", background=bg, fieldbackground=bg,
                        foreground=fg, rowheight=26, borderwidth=0)
        style.map("Treeview", background=[("selected", sel_bg)],
                  foreground=[("selected", sel_fg)])
        style.configure("Treeview.Heading", background=heading_bg,
                        foreground=fg, relief="flat")
        style.map("Treeview.Heading", background=[("active", heading_active)])

        spalten = ("obj_id", "ra", "dec", "mag", "typ", "grund", "status", "geprueft")
        self.baum = ttk.Treeview(listen_frame, columns=spalten,
                                 show="headings", selectmode="extended")
        for name, titel, breite in [
                ("obj_id", "objID", 170), ("ra", "RA", 85), ("dec", "Dec", 85),
                ("mag", "Mag", 55), ("typ", "Typ", 85), ("grund", "Grund", 150),
                ("status", "Status", 80), ("geprueft", "Gepr. (S/G/N)", 90)]:
            self.baum.heading(name, text=titel)
            self.baum.column(name, width=breite, anchor="w")
        scrollbar = ttk.Scrollbar(listen_frame, orient="vertical",
                                  command=self.baum.yview)
        self.baum.configure(yscrollcommand=scrollbar.set)
        self.baum.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.baum.bind("<<TreeviewSelect>>", self._bei_auswahl)

        # Detailbereich
        self.detail_frame = ctk.CTkFrame(self.frame_kandidaten)
        self.detail_frame.grid(row=3, column=1, sticky="nsew", padx=(4, 8), pady=8)
        self.detail_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(self.detail_frame, text="Details",
                     font=ctk.CTkFont(size=16, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=14, pady=(12, 8))

        self.detail_text = ctk.CTkTextbox(self.detail_frame, height=170, wrap="word",
                                          font=ctk.CTkFont(family="Consolas", size=12))
        self.detail_text.grid(row=1, column=0, sticky="ew", padx=14, pady=4)
        self.detail_text.configure(state="disabled")

        self.cutout_label = ctk.CTkLabel(self.detail_frame, text="Kein Cutout",
                                         width=220, height=220)
        self.cutout_label.grid(row=2, column=0, padx=14, pady=8)

        self.cutout_button = ctk.CTkButton(
            self.detail_frame, text="Cutout herunterladen",
            command=self._cutout_download, state="disabled")
        self.cutout_button.grid(row=3, column=0, padx=14, pady=(0, 6))

        # Variabilitaet + Lichtkurve
        var_frame = ctk.CTkFrame(self.detail_frame, fg_color="transparent")
        var_frame.grid(row=4, column=0, padx=14, pady=(0, 6))
        self.var_button = ctk.CTkButton(
            var_frame, text="Variabilitaet pruefen", width=160,
            command=self._variabilitaet_pruefen, state="disabled")
        self.var_button.grid(row=0, column=0, padx=(0, 6))
        self.lightcurve_button = ctk.CTkButton(
            var_frame, text="Lichtkurve plotten", width=140,
            command=self._lichtkurve_plotten, state="disabled")
        self.lightcurve_button.grid(row=0, column=1, padx=(0, 6))
        self.spektrum_button = ctk.CTkButton(
            var_frame, text="SDSS Spektrum", width=120,
            command=self._sdss_spektrum_zeigen, state="disabled")
        self.spektrum_button.grid(row=0, column=2)
        self.var_ergebnis = ctk.CTkLabel(self.detail_frame, text="",
                                         text_color="gray", wraplength=340,
                                         justify="left")
        self.var_ergebnis.grid(row=5, column=0, padx=14, pady=(0, 6))

        # Online-Info (SIMBAD/NED/Gaia)
        self.online_button = ctk.CTkButton(
            self.detail_frame, text="Online-Info abrufen",
            command=self._online_info_abrufen, state="disabled")
        self.online_button.grid(row=6, column=0, padx=14, pady=(0, 4))
        self.online_text = ctk.CTkTextbox(self.detail_frame, height=80, wrap="word",
                                          font=ctk.CTkFont(family="Consolas", size=11))
        self.online_text.grid(row=7, column=0, sticky="ew", padx=14, pady=(0, 4))
        self.online_text.configure(state="disabled")

        # TNS + Browser-Links
        link_frame = ctk.CTkFrame(self.detail_frame, fg_color="transparent")
        link_frame.grid(row=8, column=0, sticky="ew", padx=14, pady=(0, 4))
        self.tns_button = ctk.CTkButton(
            link_frame, text="TNS pruefen", width=100, height=24,
            command=self._tns_pruefen, state="disabled")
        self.tns_button.grid(row=0, column=0, padx=(0, 4))
        self.link_simbad = ctk.CTkButton(
            link_frame, text="SIMBAD", width=70, height=24,
            command=lambda: self._browser_oeffnen("SIMBAD"), state="disabled")
        self.link_simbad.grid(row=0, column=1, padx=2)
        self.link_ned = ctk.CTkButton(
            link_frame, text="NED", width=50, height=24,
            command=lambda: self._browser_oeffnen("NED"), state="disabled")
        self.link_ned.grid(row=0, column=2, padx=2)
        self.link_legacy = ctk.CTkButton(
            link_frame, text="Legacy", width=65, height=24,
            command=lambda: self._browser_oeffnen("Legacy Surveys"), state="disabled")
        self.link_legacy.grid(row=0, column=3, padx=2)
        self.link_aladin = ctk.CTkButton(
            link_frame, text="Aladin", width=60, height=24,
            command=self._aladin_oeffnen, state="disabled")
        self.link_aladin.grid(row=0, column=4, padx=2)
        self.tns_ergebnis = ctk.CTkLabel(self.detail_frame, text="",
                                         text_color="gray", wraplength=340,
                                         justify="left")
        self.tns_ergebnis.grid(row=9, column=0, padx=14, pady=(0, 4))

        # Review-Workflow
        review_frame = ctk.CTkFrame(self.detail_frame, fg_color="transparent")
        review_frame.grid(row=10, column=0, sticky="ew", padx=14, pady=(4, 4))
        self.btn_interessant = ctk.CTkButton(
            review_frame, text="Als interessant", width=110,
            command=lambda: self._review_setzen("interessant"), state="disabled")
        self.btn_interessant.grid(row=0, column=0, padx=(0, 6))
        self.btn_verwerfen = ctk.CTkButton(
            review_frame, text="Manuell verwerfen", width=130,
            fg_color="#a53f3f", hover_color="#8a3232",
            command=lambda: self._review_setzen("verworfen"), state="disabled")
        self.btn_verwerfen.grid(row=0, column=1, padx=6)
        self.btn_offen = ctk.CTkButton(
            review_frame, text="Wieder offen", width=110,
            command=lambda: self._review_setzen("offen"), state="disabled")
        self.btn_offen.grid(row=0, column=2, padx=6)

        notiz_frame = ctk.CTkFrame(self.detail_frame, fg_color="transparent")
        notiz_frame.grid(row=11, column=0, sticky="ew", padx=14, pady=(0, 12))
        notiz_frame.grid_columnconfigure(0, weight=1)
        self.entry_notiz = ctk.CTkEntry(notiz_frame, placeholder_text="Notiz zum Kandidaten...")
        self.entry_notiz.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.btn_notiz = ctk.CTkButton(notiz_frame, text="Notiz speichern", width=120,
                                       command=self._notiz_speichern, state="disabled")
        self.btn_notiz.grid(row=0, column=1)

    def _kandidaten_laden(self):
        try:
            max_mag = float(self.entry_max_mag.get()) if self.entry_max_mag.get().strip() else None
            limit = int(self.entry_limit.get() or 200)
        except ValueError:
            max_mag, limit = None, 200
        nur_ausgedehnt = bool(self.check_ausgedehnt.get())
        nur_variable = bool(self.check_variabel.get())
        status_wahl = self.option_status.get()
        mensch_status = None if status_wahl == "alle" else status_wahl

        try:
            rows = self.db.kandidaten_fuer_liste(
                nur_ausgedehnt=nur_ausgedehnt, max_mag=max_mag, limit=limit,
                mensch_status=mensch_status, nur_variable=nur_variable)
        except sqlite3.OperationalError as e:
            self._log_append(f"DB-Fehler: {e}")
            return

        self.baum.delete(*self.baum.get_children())
        self._kandidaten_map = {}
        for row in rows:
            mag = row["mag_r"] if row["mag_r"] is not None else (
                row["mag_g"] if row["mag_g"] is not None else row["mag_i"])
            geprueft = "".join(
                c if ok else "\u00b7" for c, ok in [
                    ("S", row["simbad_geprueft"]), ("G", row["gaia_geprueft"]),
                    ("N", row["ned_geprueft"])])
            typ = "ausgedehnt" if row["erweitert"] else "Punkt"
            if row["variabel"]:
                typ += "+var"
            self.baum.insert("", "end", iid=str(row["id"]), values=(
                row["obj_id"], f"{row['ra']:.4f}", f"{row['dec']:.4f}",
                f"{mag:.2f}" if mag is not None else "-",
                typ, row["grund"] or "", row["mensch_status"] or "offen",
                geprueft))
            self._kandidaten_map[str(row["id"])] = row

    def _bei_auswahl(self, _event=None):
        auswahl = self.baum.selection()
        if not auswahl:
            return
        row = self._kandidaten_map.get(auswahl[0])
        if row is None:
            return
        self.ausgewaehlter_kandidat = row
        self._detail_anzeigen(row)

    def _detail_anzeigen(self, row):
        flags = (f"SIMBAD: {'ok' if row['simbad_geprueft'] else 'OFFEN'}  "
                 f"Gaia: {'ok' if row['gaia_geprueft'] else 'OFFEN'}  "
                 f"NED: {'ok' if row['ned_geprueft'] else 'OFFEN'}\n"
                 f"AllWISE: {'ok' if row['allwise_geprueft'] else 'OFFEN'}  "
                 f"2MASS: {'ok' if row['twomass_geprueft'] else 'OFFEN'}  "
                 f"SDSS: {'ok' if row['sdss_geprueft'] else 'OFFEN'}\n"
                 f"CatWISE: {'ok' if row['catwise_geprueft'] else 'OFFEN'}  "
                 f"VLASS: {'ok' if row['vlass_geprueft'] else 'OFFEN'}  "
                 f"eROSITA: {'ok' if row['erosita_geprueft'] else 'OFFEN'}")
        text = (f"objID:    {row['obj_id']}\n"
                f"RA/Dec:   {row['ra']:.5f} / {row['dec']:.5f}\n"
                f"Mag g/r/i: {row['mag_g']} / {row['mag_r']} / {row['mag_i']}\n"
                f"Farben:   g-r={row['farb_gr']}  r-i={row['farb_ri']}\n"
                f"Typ:      {'ausgedehnt (Galaxie-Verdacht)' if row['erweitert'] else 'Punktquelle'}"
                f"{'  VARIABEL (std=%.2f)' % row['var_std'] if row['variabel'] else ''}\n"
                f"Grund:    {row['grund'] or '-'}\n"
                f"Sichtungen: {row['sichtungen']}\n"
                f"Status:   {row['mensch_status'] or 'offen'}"
                f"{'  Notiz: ' + row['notiz'] if row['notiz'] else ''}\n"
                f"Kachel:   {row['pixel_id']}\n"
                f"{flags}")
        # Eigenbewegung und TNS anfuegen, falls vorhanden
        extras = []
        if row["pm_ra"] is not None and row["pm_dec"] is not None:
            import math
            pm_gesamt = math.hypot(row["pm_ra"], row["pm_dec"])
            extras.append(f"Eigenbewegung: {pm_gesamt:.1f} mas/yr "
                          f"(RA={row['pm_ra']:.1f}, Dec={row['pm_dec']:.1f})")
        if row["tns_geprueft"]:
            extras.append(f"TNS: {row['tns_name'] or 'kein Treffer'}")
        if extras:
            text += "\n" + "\n".join(extras)
        self.detail_text.configure(state="normal")
        self.detail_text.delete("1.0", "end")
        self.detail_text.insert("1.0", text)
        self.detail_text.configure(state="disabled")

        self.entry_notiz.delete(0, "end")
        if row["notiz"]:
            self.entry_notiz.insert(0, row["notiz"])

        pfad = row["cutout_pfad"]
        if pfad and Path(pfad).exists():
            self._cutout_ref = ctk.CTkImage(
                light_image=Image.open(pfad), size=(220, 220))
            self.cutout_label.configure(image=self._cutout_ref, text="")
        else:
            self._cutout_ref = None
            self.cutout_label.configure(image=None, text="Kein Cutout vorhanden")

        for btn in (self.cutout_button, self.var_button, self.lightcurve_button,
                    self.spektrum_button, self.btn_interessant,
                    self.btn_verwerfen, self.btn_offen, self.btn_notiz,
                    self.online_button, self.tns_button,
                    self.link_simbad, self.link_ned, self.link_legacy,
                    self.link_aladin):
            btn.configure(state="normal")
        self.var_ergebnis.configure(text="")
        self.tns_ergebnis.configure(text="")

        # Gecachte Online-Info anzeigen
        self.online_text.configure(state="normal")
        self.online_text.delete("1.0", "end")
        if row["online_info"]:
            self.online_text.insert("1.0", row["online_info"])
        else:
            self.online_text.insert("1.0", "(noch keine Online-Info abgerufen)")
        self.online_text.configure(state="disabled")

        # TNS-Ergebnis anzeigen
        if row["tns_geprueft"]:
            if row["tns_name"]:
                self.tns_ergebnis.configure(
                    text=f"TNS: {row['tns_name']} bekannt",
                    text_color="#e0a030")
            else:
                self.tns_ergebnis.configure(text="TNS: kein Treffer", text_color="gray")

    def _review_setzen(self, status: str):
        row = self.ausgewaehlter_kandidat
        if row is None:
            return
        notiz = self.entry_notiz.get().strip()
        self.db.review_setzen(row["id"], status, notiz if notiz else None)
        frisch = self.db.kandidat_nach_id(row["id"])
        if frisch is not None:
            self.ausgewaehlter_kandidat = frisch
            self._detail_anzeigen(frisch)
        self._kandidaten_laden()
        # Auswahl wiederherstellen
        if str(row["id"]) in self._kandidaten_map:
            self.baum.selection_set(str(row["id"]))

    def _notiz_speichern(self):
        row = self.ausgewaehlter_kandidat
        if row is None:
            return
        self.db.notiz_setzen(row["id"], self.entry_notiz.get().strip())
        frisch = self.db.kandidat_nach_id(row["id"])
        if frisch is not None:
            self.ausgewaehlter_kandidat = frisch
            self._detail_anzeigen(frisch)

    def _variabilitaet_pruefen(self):
        row = self.ausgewaehlter_kandidat
        if row is None:
            return
        self.var_button.configure(state="disabled", text="Pruefe...")
        self.var_ergebnis.configure(text="Lade PS1-Einzelepochen...")

        def run():
            crawler = Crawler(self.config)
            try:
                ergebnis = crawler.pruefe_variabilitaet(row["id"])
                self.log_queue.put(("var_fertig", (row["id"], ergebnis)))
            except Exception as e:
                self.log_queue.put(("var_fertig", (row["id"], {"fehler": str(e)})))
            finally:
                crawler.db.close()

        threading.Thread(target=run, daemon=True).start()

    def _lichtkurve_plotten(self):
        row = self.ausgewaehlter_kandidat
        if row is None:
            return
        self.lightcurve_button.configure(state="disabled", text="Lade...")

        def run():
            try:
                import matplotlib
                matplotlib.use("Agg")
                import matplotlib.pyplot as plt
                import numpy as np
                import astropy.units as u
                from astropy.coordinates import SkyCoord
                from .catalogs.panstarrs import PanstarrsKatalog, FILTER_ID_BAND, flux_zu_mag
                from .catalogs.common import spalte_als_floats

                crawler = Crawler(self.config)
                try:
                    coord = SkyCoord(ra=row["ra"] * u.deg, dec=row["dec"] * u.deg, frame="icrs")
                    det = crawler.panstarrs.detektionen_fuer_obj(row["obj_id"], coord)
                    if det is None or len(det) == 0:
                        self.log_queue.put(("log", "Keine Detektionen fuer Lichtkurve gefunden."))
                        self.log_queue.put(("lightcurve_fertig", (row["id"], False)))
                        return

                    filter_id = spalte_als_floats(det["filterID"]).astype(int)
                    obs_time = spalte_als_floats(det["obsTime"])
                    flux = spalte_als_floats(det["psfFlux"])
                    mag = flux_zu_mag(flux)

                    fig, ax = plt.subplots(figsize=(8, 5), dpi=100)
                    fig.patch.set_facecolor("#1a1a1a")
                    ax.set_facecolor("#242424")

                    farben = {"g": "#4ecdc4", "r": "#ff6b6b", "i": "#ffe66d",
                              "z": "#a8e6cf", "y": "#dda0dd"}
                    for fid, band in FILTER_ID_BAND.items():
                        maske = (filter_id == fid) & np.isfinite(mag) & np.isfinite(obs_time)
                        if maske.sum() == 0:
                            continue
                        t = obs_time[maske]
                        m = mag[maske]
                        t_rel = t - t.min()
                        ax.plot(t_rel, m, "o", color=farben.get(band, "white"),
                                label=f"{band} (n={maske.sum()})", markersize=4, alpha=0.8)

                    ax.invert_yaxis()
                    ax.set_xlabel("Zeit seit erster Beobachtung [Tage]", color="white")
                    ax.set_ylabel("Magnitude (AB)", color="white")
                    ax.set_title(f"Lichtkurve: {row['obj_id']}", color="white")
                    ax.tick_params(colors="white")
                    ax.legend(facecolor="#242424", labelcolor="white")
                    for spine in ax.spines.values():
                        spine.set_color("gray")

                    pfad = filedialog.asksaveasfilename(
                        defaultextension=".png",
                        filetypes=[("PNG", "*.png")],
                        initialfile=f"spica_lichtkurve_{row['obj_id']}.png")
                    if pfad:
                        fig.savefig(pfad, facecolor=fig.get_facecolor())
                        self.log_queue.put(("log", f"Lichtkurve gespeichert: {pfad}"))
                    plt.close(fig)
                    self.log_queue.put(("lightcurve_fertig", (row["id"], True)))
                finally:
                    crawler.db.close()
            except ImportError:
                self.log_queue.put(("log", "matplotlib nicht verfuegbar."))
                self.log_queue.put(("lightcurve_fertig", (row["id"], False)))
            except Exception as e:
                self.log_queue.put(("log", f"Lichtkurven-Fehler: {e}"))
                self.log_queue.put(("lightcurve_fertig", (row["id"], False)))

        threading.Thread(target=run, daemon=True).start()

    def _sdss_spektrum_zeigen(self):
        row = self.ausgewaehlter_kandidat
        if row is None:
            return
        self.spektrum_button.configure(state="disabled", text="Lade...")

        def run():
            try:
                import matplotlib
                matplotlib.use("Agg")
                import matplotlib.pyplot as plt
                import numpy as np
                import astropy.units as u
                from astropy.coordinates import SkyCoord
                from .catalogs.sdss import SdssKatalog

                crawler = Crawler(self.config)
                try:
                    coord = SkyCoord(ra=row["ra"] * u.deg, dec=row["dec"] * u.deg,
                                     frame="icrs")
                    ergebnis = crawler.sdss.spektrum_abfragen(coord)
                    if ergebnis is None:
                        self.log_queue.put(("log", "Kein SDSS-Spektrum verfuegbar."))
                        self.log_queue.put(("spektrum_fertig", (row["id"], False)))
                        return

                    wellenlaenge, flux, modell = ergebnis
                    fig, ax = plt.subplots(figsize=(10, 5), dpi=100)
                    fig.patch.set_facecolor("#1a1a1a")
                    ax.set_facecolor("#242424")

                    ax.plot(wellenlaenge, flux, color="#4ecdc4", linewidth=0.5,
                            label="Flux")
                    if modell is not None:
                        ax.plot(wellenlaenge, modell, color="#ff6b6b",
                                linewidth=1.0, label="Modell", alpha=0.8)

                    ax.set_xlabel("Wellenlaenge [Angstrom]", color="white")
                    ax.set_ylabel("Flux [10$^{-17}$ erg/s/cm$^2$/A]", color="white")
                    ax.set_title(f"SDSS Spektrum: {row['obj_id']}", color="white")
                    ax.tick_params(colors="white")
                    ax.legend(facecolor="#242424", labelcolor="white")
                    for spine in ax.spines.values():
                        spine.set_color("gray")

                    pfad = filedialog.asksaveasfilename(
                        defaultextension=".png",
                        filetypes=[("PNG", "*.png")],
                        initialfile=f"spica_spektrum_{row['obj_id']}.png")
                    if pfad:
                        fig.savefig(pfad, facecolor=fig.get_facecolor())
                        self.log_queue.put(("log", f"Spektrum gespeichert: {pfad}"))
                    plt.close(fig)
                    self.log_queue.put(("spektrum_fertig", (row["id"], True)))
                finally:
                    crawler.db.close()
            except ImportError:
                self.log_queue.put(("log", "matplotlib nicht verfuegbar."))
                self.log_queue.put(("spektrum_fertig", (row["id"], False)))
            except Exception as e:
                self.log_queue.put(("log", f"Spektrum-Fehler: {e}"))
                self.log_queue.put(("spektrum_fertig", (row["id"], False)))

        threading.Thread(target=run, daemon=True).start()

    def _cutout_download(self):
        row = self.ausgewaehlter_kandidat
        if row is None:
            return
        self.cutout_button.configure(state="disabled", text="Laedt...")

        def run():
            crawler = Crawler(self.config)
            try:
                ziel = crawler.cutouts.ziel_pfad_fuer(row["pixel_id"], row["obj_id"])
                ok = crawler.cutouts.lade_farb_cutout(row["ra"], row["dec"], ziel)
                if ok:
                    crawler.db.setze_cutout_pfad(row["id"], str(ziel))
                self.log_queue.put(("cutout_fertig", (row["id"], ok)))
            except Exception as e:
                self.log_queue.put(("cutout_fertig", (row["id"], False)))
                self.log_queue.put(("log", f"Cutout-Fehler: {e}"))
            finally:
                crawler.db.close()

        threading.Thread(target=run, daemon=True).start()

    # ------------------------------------------------- Online-Info / TNS / Links

    def _online_info_abrufen(self):
        row = self.ausgewaehlter_kandidat
        if row is None:
            return
        self.online_button.configure(state="disabled", text="Lade...")
        self.online_text.configure(state="normal")
        self.online_text.delete("1.0", "end")
        self.online_text.insert("1.0", "Frage SIMBAD, NED und Gaia ab...")
        self.online_text.configure(state="disabled")

        def run():
            try:
                ergebnis = online_info_abfragen(
                    self.config, row["ra"], row["dec"])
                self.log_queue.put(("online_fertig", (row["id"], ergebnis)))
            except Exception as e:
                self.log_queue.put(("online_fertig", (row["id"], {"fehler": str(e)})))

        threading.Thread(target=run, daemon=True).start()

    def _tns_pruefen(self):
        row = self.ausgewaehlter_kandidat
        if row is None:
            return
        self.tns_button.configure(state="disabled", text="Pruefe...")
        self.tns_ergebnis.configure(text="Frage TNS ab...")

        def run():
            try:
                name, gefunden = tns_pruefen(self.config, row["ra"], row["dec"])
                self.log_queue.put(("tns_fertig", (row["id"], name, gefunden)))
            except Exception as e:
                self.log_queue.put(("tns_fertig", (row["id"], "", False)))
                self.log_queue.put(("log", f"TNS-Fehler: {e}"))

        threading.Thread(target=run, daemon=True).start()

    def _browser_oeffnen(self, dienst: str):
        row = self.ausgewaehlter_kandidat
        if row is None:
            return
        links = browser_links(row["ra"], row["dec"])
        url = links.get(dienst)
        if url:
            webbrowser.open(url)

    def _aladin_oeffnen(self):
        """Oeffnet die Online-AladinLite-App mit der Objektposition."""
        row = self.ausgewaehlter_kandidat
        if row is None:
            return
        try:
            url = aladin_oeffnen(row["ra"], row["dec"], row["obj_id"])
            self._log_append(f"Aladin Lite geoeffnet: {url}")
        except Exception as e:
            self._log_append(f"Aladin-Fehler: {e}")

    # ------------------------------------------------------- Batch / Export / Plots

    def _batch_review(self, status: str):
        auswahl = self.baum.selection()
        if not auswahl:
            return
        for iid in auswahl:
            row = self._kandidaten_map.get(iid)
            if row is not None:
                self.db.review_setzen(row["id"], status)
        self._kandidaten_laden()

    def _export_dialog(self):
        """Dialog: Export der Kandidatenliste als CSV, HTML oder XML."""
        dlg = ctk.CTkToplevel(self)
        dlg.title("Kandidaten exportieren")
        dlg.geometry("380x240")
        dlg.transient(self)
        dlg.grab_set()

        ctk.CTkLabel(dlg, text="Format:", anchor="w").grid(
            row=0, column=0, sticky="w", padx=20, pady=(18, 6))
        option_format = ctk.CTkOptionMenu(
            dlg, values=["CSV", "HTML", "XML"], width=160)
        option_format.set("CSV")
        option_format.grid(row=0, column=1, sticky="w", padx=20, pady=(18, 6))

        ctk.CTkLabel(dlg, text="Umfang:", anchor="w").grid(
            row=1, column=0, sticky="w", padx=20, pady=6)
        option_umfang = ctk.CTkOptionMenu(
            dlg, values=["Alle Kandidaten (inkl. verworfene)", "Nur aktive"],
            width=240)
        option_umfang.set("Alle Kandidaten (inkl. verworfene)")
        option_umfang.grid(row=1, column=1, sticky="w", padx=20, pady=6)

        ctk.CTkLabel(
            dlg, text="Alle Formate enthalten dieselbe umfassende\n"
                      "Spaltenmenge (Positionen, Helligkeiten, Flags,\n"
                      "Review-Status, Eigenbewegung, TNS u. a.).",
            text_color="gray", justify="left", anchor="w").grid(
            row=2, column=0, columnspan=2, sticky="w", padx=20, pady=6)

        def ausfuehren():
            self._export_ausfuehren(
                option_format.get(), option_umfang.get(), dlg)

        btn_frame = ctk.CTkFrame(dlg, fg_color="transparent")
        btn_frame.grid(row=3, column=0, columnspan=2, pady=16)
        ctk.CTkButton(btn_frame, text="Exportieren…",
                      command=ausfuehren).grid(row=0, column=0, padx=8)
        ctk.CTkButton(btn_frame, text="Abbrechen",
                      command=dlg.destroy).grid(row=0, column=1, padx=8)

    def _export_ausfuehren(self, format_name: str, umfang: str, dlg):
        """Fuehrt den Export mit gewaehltem Format und Umfang aus."""
        fmt = format_name.lower()
        nur_aktive = umfang.startswith("Nur")
        rows = self.db.alle_kandidaten(nur_aktive=nur_aktive)
        if not rows:
            self._log_append("Export: keine Kandidaten vorhanden.")
            dlg.destroy()
            return

        ext = {"csv": ".csv", "html": ".html", "xml": ".xml"}[fmt]
        pfad = filedialog.asksaveasfilename(
            defaultextension=ext,
            filetypes=[(format_name, f"*{ext}")],
            initialfile=f"spica_kandidaten{ext}")
        if not pfad:
            return

        funktion = {"csv": export_csv, "html": export_html, "xml": export_xml}[fmt]
        try:
            funktion(rows, pfad)
            self._log_append(
                f"Export ({format_name}): {len(rows)} Kandidaten -> {pfad}")
        except OSError as e:
            self._log_append(f"Export fehlgeschlagen: {e}")
        dlg.destroy()

    def _farb_diagramm_zeigen(self):
        rows = self.db.alle_kandidaten(nur_aktive=True)
        if not rows:
            return
        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
        except ImportError:
            self._log_append("matplotlib nicht verfuegbar.")
            return

        gr = [r["farb_gr"] for r in rows if r["farb_gr"] is not None]
        ri = [r["farb_ri"] for r in rows if r["farb_ri"] is not None]
        if not gr or not ri:
            self._log_append("Keine Farbdaten fuer Diagramm verfuegbar.")
            return

        # Nur Paare verwenden, bei denen beide Werte vorhanden sind
        paare = [(r["farb_gr"], r["farb_ri"], r["mensch_status"])
                 for r in rows
                 if r["farb_gr"] is not None and r["farb_ri"] is not None]
        if not paare:
            return

        fig, ax = plt.subplots(figsize=(6, 5), dpi=100)
        fig.patch.set_facecolor("#1a1a1a")
        ax.set_facecolor("#242424")

        for status, color, label in [
            ("offen", "#3b8ed0", "offen"),
            ("interessant", "#e0a030", "interessant"),
            ("verworfen", "#a53f3f", "verworfen"),
        ]:
            xs = [p[0] for p in paare if p[2] == status]
            ys = [p[1] for p in paare if p[2] == status]
            if xs:
                ax.scatter(xs, ys, c=color, label=label, alpha=0.7, s=20)

        # Stellares Fenster markieren
        cfg = self.config
        ax.axvline(cfg.farbe_gr_min, color="gray", linestyle="--", alpha=0.5)
        ax.axvline(cfg.farbe_gr_max, color="gray", linestyle="--", alpha=0.5)
        ax.axhline(cfg.farbe_ri_min, color="gray", linestyle="--", alpha=0.5)
        ax.axhline(cfg.farbe_ri_max, color="gray", linestyle="--", alpha=0.5)

        ax.set_xlabel("g - r", color="white")
        ax.set_ylabel("r - i", color="white")
        ax.set_title("Farb-Farb-Diagramm", color="white")
        ax.tick_params(colors="white")
        ax.legend(facecolor="#242424", labelcolor="white")
        for spine in ax.spines.values():
            spine.set_color("gray")

        pfad = filedialog.asksaveasfilename(
            defaultextension=".png",
            filetypes=[("PNG", "*.png")],
            initialfile="spica_farb_diagramm.png")
        if pfad:
            fig.savefig(pfad, facecolor=fig.get_facecolor())
            self._log_append(f"Farb-Diagramm gespeichert: {pfad}")
        plt.close(fig)

    # ---------------------------------------------------------------- Hilfe

    def _baue_hilfe(self):
        """Hilfe-Bereich: Kapitelliste links, Handbuch-Text rechts."""
        self.frame_hilfe = ctk.CTkFrame(self)
        self.frame_hilfe.grid_columnconfigure(1, weight=1)
        self.frame_hilfe.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(self.frame_hilfe, text="Hilfe & Handbuch",
                     font=ctk.CTkFont(size=24, weight="bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=8, pady=(4, 12))

        # Links: Kapitelliste
        listen_frame = ctk.CTkScrollableFrame(self.frame_hilfe, width=230)
        listen_frame.grid(row=1, column=0, sticky="nsew", padx=(8, 4),
                          pady=(0, 8))
        self.hilfe_kapitel_buttons = {}
        for i, kapitel in enumerate(KAPITEL):
            btn = ctk.CTkButton(
                listen_frame, text=kapitel["titel"], anchor="w",
                command=lambda k=kapitel["id"]: self._hilfe_kapitel_zeigen(k))
            btn.grid(row=i, column=0, sticky="ew", padx=4, pady=2)
            self.hilfe_kapitel_buttons[kapitel["id"]] = btn

        # Rechts: Handbuch-Text (nur lesend). Bewusst tk.Text statt
        # CTkTextbox: nur tk.Text erlaubt Font-Tags fuer die Formatierung
        # (CTkTextbox verbietet sie wegen des Scalings).
        text_frame = ctk.CTkFrame(self.frame_hilfe)
        text_frame.grid(row=1, column=1, sticky="nsew", padx=(4, 8), pady=(0, 8))
        text_frame.grid_rowconfigure(0, weight=1)
        text_frame.grid_columnconfigure(0, weight=1)
        self.hilfe_text = tk.Text(
            text_frame, wrap="word", relief="flat", highlightthickness=0,
            bg="#2b2b2b", fg="#dce4ee", insertbackground="#dce4ee",
            selectbackground="#1f6aa5", padx=14, pady=12,
            font=("Segoe UI", 13))
        self.hilfe_text.grid(row=0, column=0, sticky="nsew")
        scrollbar = ctk.CTkScrollbar(text_frame, command=self.hilfe_text.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.hilfe_text.configure(yscrollcommand=scrollbar.set)
        self.hilfe_text.tag_config(
            "titel", font=("Segoe UI", 17, "bold"), spacing1=2, spacing3=12)
        self.hilfe_text.tag_config(
            "ueberschrift", font=("Segoe UI", 14, "bold"),
            foreground="#8ab4f8", spacing1=12, spacing3=4)
        self.hilfe_text.configure(state="disabled")

    def _hilfe_kapitel_zeigen(self, kapitel_id: str):
        """Zeigt ein Handbuch-Kapitel mit einfacher Formatierung an."""
        kapitel = kapitel_finden(kapitel_id) or KAPITEL[0]
        self._hilfe_aktuelles_kapitel = kapitel["id"]

        self.hilfe_text.configure(state="normal")
        self.hilfe_text.delete("1.0", "end")
        self.hilfe_text.insert("end", kapitel["titel"] + "\n\n", "titel")
        for zeile in kapitel["text"].strip().splitlines():
            if zeile.startswith("## "):
                self.hilfe_text.insert("end", zeile[3:] + "\n", "ueberschrift")
            elif zeile.startswith("- "):
                self.hilfe_text.insert("end", "   \u2022 " + zeile[2:] + "\n")
            elif not zeile.strip():
                self.hilfe_text.insert("end", "\n")
            else:
                self.hilfe_text.insert("end", zeile + "\n")
        self.hilfe_text.configure(state="disabled")
        self.hilfe_text.see("1.0")

        # Aktuelles Kapitel in der Liste hervorheben
        for kid, btn in self.hilfe_kapitel_buttons.items():
            btn.configure(fg_color=("#3b8ed0", "#1f6aa5") if kid == kapitel["id"]
                          else ("#3a3a3a", "#2b2b2b"))

    # ---------------------------------------------------------------- Info

    def _baue_info(self):
        self.frame_info = ctk.CTkFrame(self)
        self.frame_info.grid_columnconfigure(0, weight=1)

        icon_pfad = ASSETS / "spica_icon_256.png"
        if icon_pfad.exists():
            self._info_icon_ref = ctk.CTkImage(
                light_image=Image.open(icon_pfad), size=(180, 180))
            ctk.CTkLabel(self.frame_info, image=self._info_icon_ref, text="").grid(
                row=0, column=0, pady=(28, 10))

        ctk.CTkLabel(self.frame_info, text="SPICA",
                     font=ctk.CTkFont(size=34, weight="bold")).grid(row=1, column=0)
        ctk.CTkLabel(self.frame_info,
                     text="Survey Pipeline for Identifying Celestial Anomalies",
                     font=ctk.CTkFont(size=14)).grid(row=2, column=0, pady=(0, 4))
        ctk.CTkLabel(self.frame_info, text=f"Version {__version__}",
                     text_color="gray").grid(row=3, column=0, pady=(0, 18))

        beschreibung = (
            "SPICA durchsucht Pan-STARRS systematisch in HEALPix-Kacheln und gleicht\n"
            "die Funde mit SIMBAD, Gaia DR3, NED, AllWISE, 2MASS und SDSS ab.\n"
            "Katalogluecken zaehlen nur bei helleren Objekten als Kandidatengrund;\n"
            "Farb-Auffaelligkeiten, Gaia-Klassifikationskonflikte und Variabilitaet\n"
            "werden zusaetzlich markiert. Alles landet in einer lokalen SQLite-DB.\n\n"
            "Hinweis: Der SIMBAD-Hauptserver (CDS) ist seit Dezember 2026 wegen eines\n"
            "Sicherheitsvorfalls offline. SPICA arbeitet dann mit den uebrigen Katalogen;\n"
            "die SIMBAD-Pruefung holt der Dashboard-Button nach (per TAP-Upload, sobald\n"
            "ein Mirror wieder erreichbar ist).")
        ctk.CTkLabel(self.frame_info, text=beschreibung, justify="center",
                     font=ctk.CTkFont(size=13)).grid(row=4, column=0, pady=8)

        ctk.CTkLabel(self.frame_info, text=f"Ersteller: {ERSTELLER}",
                     font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=5, column=0, pady=(18, 2))
        ctk.CTkLabel(self.frame_info,
                     text="Lizenz: GNU GPL v3 (siehe LICENSE) \u00b7 Third-Party-Lizenzen: THIRD_PARTY_LICENSES.md\n"
                          "Icon: assets/spica_icon.svg (Vektor-Master) \u00b7 Technologie: Python, customtkinter, astropy, astroquery, SQLite",
                     text_color="gray", justify="center",
                     font=ctk.CTkFont(size=11)).grid(row=6, column=0, pady=4)

    # ------------------------------------------------------------ Worker

    def _starte_worker(self, arbeitsfunktion, fertig_callback=None):
        """Startet eine Crawler-Aktion im Hintergrund-Thread."""
        self.stop_event.clear()
        self._worker_fertig_callback = fertig_callback

        def run():
            crawler = Crawler(self.config)  # im Worker-Thread erzeugen (SQLite!)
            handler = QueueHandler(self.log_queue)
            handler.setFormatter(logging.Formatter(
                "%(asctime)s %(levelname)s %(message)s", "%H:%M:%S"))
            logger = logging.getLogger("spica")
            logger.addHandler(handler)
            try:
                arbeitsfunktion(crawler)
            except Exception as e:
                self.log_queue.put(("log", f"FEHLER: {e}"))
            finally:
                logger.removeHandler(handler)
                crawler.db.close()
                self.log_queue.put(("fertig", None))

        self.worker = threading.Thread(target=run, daemon=True)
        self.worker.start()

    def _queue_polling(self):
        try:
            while True:
                art, wert = self.log_queue.get_nowait()
                if art == "log":
                    self._log_append(wert)
                elif art == "fertig":
                    self._setze_scan_aktiv(False)
                    self._aktualisiere_dashboard()
                    if self._aktive_tab == "kandidaten":
                        self._kandidaten_laden()
                    if self._worker_fertig_callback:
                        self._worker_fertig_callback()
                elif art == "cutout_fertig":
                    kandidat_id, ok = wert
                    self.cutout_button.configure(
                        state="normal", text="Cutout herunterladen")
                    if ok and self.ausgewaehlter_kandidat is not None:
                        frisch = self.db.kandidat_nach_id(kandidat_id)
                        if frisch is not None:
                            self.ausgewaehlter_kandidat = frisch
                            self._detail_anzeigen(frisch)
                    elif not ok:
                        self._log_append("Cutout-Download fehlgeschlagen.")
                elif art == "var_fertig":
                    kandidat_id, ergebnis = wert
                    self.var_button.configure(state="normal", text="Variabilitaet pruefen")
                    if "fehler" in ergebnis:
                        self.var_ergebnis.configure(text=f"Fehler: {ergebnis['fehler']}")
                    else:
                        baender = ergebnis.get("baender", {})
                        details = "  ".join(
                            f"{b}: n={d['n']} std={d['std']:.2f}"
                            for b, d in baender.items())
                        urteil = ("VARIABEL" if ergebnis.get("variabel")
                                  else "nicht variabel")
                        self.var_ergebnis.configure(
                            text=f"{urteil} (max std={ergebnis.get('max_std', 0):.2f} mag)\n"
                                 f"Epochen: {ergebnis.get('n_epochen', 0)}, "
                                 f"Zeitraum: {ergebnis.get('zeitraum_tage', 0):.0f} d\n{details}")
                        if self.ausgewaehlter_kandidat is not None:
                            frisch = self.db.kandidat_nach_id(kandidat_id)
                            if frisch is not None:
                                self.ausgewaehlter_kandidat = frisch
                                anzeige_text = self.var_ergebnis.cget("text")
                                self._detail_anzeigen(frisch)
                                self.var_ergebnis.configure(text=anzeige_text)
                elif art == "online_fertig":
                    kandidat_id, ergebnis = wert
                    self.online_button.configure(state="normal", text="Online-Info abrufen")
                    if "fehler" in ergebnis:
                        self.online_text.configure(state="normal")
                        self.online_text.delete("1.0", "end")
                        self.online_text.insert("1.0", f"Fehler: {ergebnis['fehler']}")
                        self.online_text.configure(state="disabled")
                    else:
                        self.db.online_info_setzen(
                            kandidat_id, ergebnis["text"],
                            pm_ra=ergebnis.get("pm_ra"),
                            pm_dec=ergebnis.get("pm_dec"))
                        self.online_text.configure(state="normal")
                        self.online_text.delete("1.0", "end")
                        self.online_text.insert("1.0", ergebnis["text"])
                        self.online_text.configure(state="disabled")
                        if self.ausgewaehlter_kandidat is not None:
                            frisch = self.db.kandidat_nach_id(kandidat_id)
                            if frisch is not None:
                                self.ausgewaehlter_kandidat = frisch
                elif art == "tns_fertig":
                    kandidat_id, name, gefunden = wert
                    self.tns_button.configure(state="normal", text="TNS pruefen")
                    self.db.tns_setzen(kandidat_id, name if gefunden else "")
                    if gefunden:
                        self.tns_ergebnis.configure(
                            text=f"TNS: {name} bekannt", text_color="#e0a030")
                    else:
                        self.tns_ergebnis.configure(
                            text="TNS: kein Treffer", text_color="gray")
                elif art == "lightcurve_fertig":
                    kandidat_id, ok = wert
                    self.lightcurve_button.configure(
                        state="normal", text="Lichtkurve plotten")
                elif art == "spektrum_fertig":
                    kandidat_id, ok = wert
                    self.spektrum_button.configure(
                        state="normal", text="SDSS Spektrum")
                elif art == "update_fertig":
                    ergebnis = wert
                    text = update_hinweis_text(ergebnis)
                    if ergebnis["update_verfuegbar"]:
                        self.dashboard_status.configure(
                            text=text, text_color="#e0a030")
                        self._log_append(f"UPDATE VERFUEGBAR: {ergebnis['neueste']}")
                        # Auto-Update-Dialog nur in der installierten App
                        # und wenn ein Setup-Asset mit Download-Link vorliegt
                        if (self.config.update_auto_install_aktiv
                                and getattr(sys, "frozen", False)
                                and ergebnis.get("asset_url")):
                            self._update_dialog_oeffnen(ergebnis)
                    else:
                        self.dashboard_status.configure(
                            text=text, text_color="gray")
                elif art == "update_fortschritt":
                    geladen, gesamt = wert
                    if (self._update_dlg is not None
                            and self._update_dlg.winfo_exists()):
                        anteil = geladen / gesamt if gesamt else 0.0
                        self._update_fortschritt.set(min(1.0, anteil))
                        self._update_status.configure(
                            text=f"{geladen / 1e6:.1f} / {gesamt / 1e6:.0f} MB",
                            text_color="gray")
                elif art == "update_download_fertig":
                    self._update_download_auswerten(wert)
                elif art == "backup_fertig":
                    pfad = wert
                    if pfad:
                        self.dashboard_status.configure(
                            text=f"Backup erstellt: {pfad.name}", text_color="gray")
                        self._log_append(f"Backup: {pfad}")
                    else:
                        self.dashboard_status.configure(
                            text="Backup fehlgeschlagen.", text_color="#a53f3f")
        except queue.Empty:
            pass
        self.after(100, self._queue_polling)

    # ------------------------------------------------------------- Ende

    def _beenden(self):
        self.stop_event.set()
        try:
            self.db.close()
        except Exception:
            pass
        self.destroy()


def main():
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("dark-blue")
    app = SpicaApp()
    app.mainloop()
