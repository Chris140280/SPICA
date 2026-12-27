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
import threading
import tkinter as tk
from tkinter import ttk
from pathlib import Path

import customtkinter as ctk
from PIL import Image

from . import __version__
from .config import SpicaConfig
from .crawler import Crawler
from .db import Datenbank
from .report import erstelle_report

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
        self._baue_info()
        self._zeige("dashboard")

        self.after(100, self._queue_polling)
        self.protocol("WM_DELETE_WINDOW", self._beenden)

    # ------------------------------------------------------------------ UI

    def _baue_sidebar(self):
        self.sidebar = ctk.CTkFrame(self, width=210, corner_radius=0)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_rowconfigure(6, weight=1)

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
                ("info", "Info")]):
            btn = ctk.CTkButton(self.sidebar, text=text, anchor="w",
                                command=lambda k=key: self._zeige(k))
            btn.grid(row=3 + i, column=0, padx=16, pady=4, sticky="ew")
            self.nav_buttons[key] = btn

        ctk.CTkLabel(self.sidebar, text=f"v{__version__}\n{ERSTELLER}",
                     font=ctk.CTkFont(size=10), text_color="gray",
                     justify="center").grid(row=7, column=0, padx=10, pady=16)

    def _zeige(self, key: str):
        self._aktive_tab = key
        for name, frame in (("dashboard", self.frame_dashboard),
                            ("scan", self.frame_scan),
                            ("kandidaten", self.frame_kandidaten),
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
                "kacheln_ausserhalb", "kandidaten_aktiv", "kandidaten_interessant",
                "kandidaten_variabel", "kandidaten_verworfen",
                "kandidaten_mit_cutout", "simbad_nachpruefung_offen"]):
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

        verify_frame = ctk.CTkFrame(aktionen, fg_color="transparent")
        verify_frame.grid(row=0, column=2, padx=8)
        ctk.CTkLabel(verify_frame, text="Verify-Limit:").grid(row=0, column=0)
        self.entry_verify_limit = ctk.CTkEntry(verify_frame, width=70)
        self.entry_verify_limit.insert(0, "200")
        self.entry_verify_limit.grid(row=0, column=1, padx=6)
        ctk.CTkButton(verify_frame, text="SIMBAD-Nachpruefung starten",
                      command=self._verify_starten).grid(row=0, column=2)

        self.dashboard_status = ctk.CTkLabel(self.frame_dashboard, text="",
                                             text_color="gray")
        self.dashboard_status.grid(row=3, column=0, sticky="w", padx=8, pady=8)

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

        ctk.CTkLabel(eingaben, text="Anzahl:").grid(row=0, column=2)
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
        self.log_box.configure(state="normal")
        self.log_box.insert("end", zeile + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    # ---------------------------------------------------------- Kandidaten

    def _baue_kandidaten(self):
        self.frame_kandidaten = ctk.CTkFrame(self)
        self.frame_kandidaten.grid_columnconfigure(0, weight=3)
        self.frame_kandidaten.grid_columnconfigure(1, weight=2)
        self.frame_kandidaten.grid_rowconfigure(2, weight=1)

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

        # Liste (Treeview)
        listen_frame = ctk.CTkFrame(self.frame_kandidaten)
        listen_frame.grid(row=2, column=0, sticky="nsew", padx=(8, 4), pady=8)
        listen_frame.grid_rowconfigure(0, weight=1)
        listen_frame.grid_columnconfigure(0, weight=1)

        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Treeview", background="#242424", fieldbackground="#242424",
                        foreground="#e6e6e6", rowheight=26, borderwidth=0)
        style.map("Treeview", background=[("selected", "#1f6aa5")],
                  foreground=[("selected", "#ffffff")])
        style.configure("Treeview.Heading", background="#2f2f2f",
                        foreground="#e6e6e6", relief="flat")
        style.map("Treeview.Heading", background=[("active", "#3a3a3a")])

        spalten = ("obj_id", "ra", "dec", "mag", "typ", "grund", "status", "geprueft")
        self.baum = ttk.Treeview(listen_frame, columns=spalten,
                                 show="headings", selectmode="browse")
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
        self.detail_frame.grid(row=2, column=1, sticky="nsew", padx=(4, 8), pady=8)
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

        self.var_button = ctk.CTkButton(
            self.detail_frame, text="Variabilitaet pruefen",
            command=self._variabilitaet_pruefen, state="disabled")
        self.var_button.grid(row=4, column=0, padx=14, pady=(0, 6))
        self.var_ergebnis = ctk.CTkLabel(self.detail_frame, text="",
                                         text_color="gray", wraplength=340,
                                         justify="left")
        self.var_ergebnis.grid(row=5, column=0, padx=14, pady=(0, 6))

        # Review-Workflow
        review_frame = ctk.CTkFrame(self.detail_frame, fg_color="transparent")
        review_frame.grid(row=6, column=0, sticky="ew", padx=14, pady=(4, 4))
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
        notiz_frame.grid(row=7, column=0, sticky="ew", padx=14, pady=(0, 12))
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
                 f"SDSS: {'ok' if row['sdss_geprueft'] else 'OFFEN'}")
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

        for btn in (self.cutout_button, self.var_button, self.btn_interessant,
                    self.btn_verwerfen, self.btn_offen, self.btn_notiz):
            btn.configure(state="normal")
        self.var_ergebnis.configure(text="")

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
