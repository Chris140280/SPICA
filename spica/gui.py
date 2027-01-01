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

import json
import logging
import logging.handlers
import queue
import sqlite3
import subprocess
import sys
import tempfile
import threading
import webbrowser
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path

import customtkinter as ctk
from PIL import Image

from . import __version__
from . import theme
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
from .exporter import export_csv, export_html, export_xml, export_pro_kachel
from .evidenz import bewerte, EVIDENZ_VERSION
from .followup import followup_paket
from .gui_schutz import install as _gui_schutz_installieren

_gui_schutz_installieren()  # Scrollbar-Re-Entranz-Sperre vor Widget-Erzeugung
from .hilfe import KAPITEL
from .gui_frames import FlowFrame, HilfeFrame, InfoFrame
from .gui_common import (ASSETS, ERSTELLER, log, QueueHandler, _textbox_append,
                         POLL_INTERVALL_MS,
                         START_VERZOEGERUNG_MS, BEENDEN_NACH_UPDATE_MS,
                         FARBE_WARNUNG,
                         FARBE_FEHLER, FARBE_FEHLER_HOVER, FARBE_GRAU,
                         FARBE_NAV_AKTIV, FARBE_NAV_INAKTIV)


TABS = ("dashboard", "scan", "kandidaten", "hilfe", "info")


def _fensterzustand_pfad(config: SpicaConfig) -> Path:
    """Ablageort des Fensterzustands: neben der Datenbank."""
    return Path(config.datenbank_pfad).resolve().parent / "fensterzustand.json"


def lade_fensterzustand(config: SpicaConfig) -> dict:
    """Liest den gespeicherten Fensterzustand (Geometrie, letzter Tab)."""
    try:
        with open(_fensterzustand_pfad(config), encoding="utf-8") as f:
            daten = json.load(f)
        return daten if isinstance(daten, dict) else {}
    except (OSError, ValueError):
        return {}


def speichere_fensterzustand(config: SpicaConfig, daten: dict) -> None:
    """Speichert den Fensterzustand; Fehler (z. B. read-only) sind nicht fatal."""
    try:
        pfad = _fensterzustand_pfad(config)
        pfad.parent.mkdir(parents=True, exist_ok=True)
        with open(pfad, "w", encoding="utf-8") as f:
            json.dump(daten, f)
    except OSError:
        pass


def _fensterzustand_aktualisieren(config: SpicaConfig, **kwargs) -> None:
    """Mergezt Werte in den gespeicherten Fensterzustand (bestehende
    Schluessel wie Geometrie/Tab bleiben erhalten)."""
    daten = lade_fensterzustand(config)
    daten.update(kwargs)
    speichere_fensterzustand(config, daten)


def _listen_mag(row) -> float:
    """Angeigte Magnitude einer Kandidatenzeile (r, sonst g, sonst i)."""
    for schluessel in ("mag_r", "mag_g", "mag_i"):
        if row[schluessel] is not None:
            return row[schluessel]
    return float("inf")


_SORT_SCHLUESSEL = {
    "obj_id": lambda r: str(r["obj_id"]),
    "ra": lambda r: r["ra"] if r["ra"] is not None else 0.0,
    "dec": lambda r: r["dec"] if r["dec"] is not None else 0.0,
    "mag": _listen_mag,
    "typ": lambda r: ("ausgedehnt" if r["erweitert"] else "Punkt")
                     + ("+var" if r["variabel"] else ""),
    "grund": lambda r: r["grund"] or "",
    "status": lambda r: r["mensch_status"] or "offen",
    "geprueft": lambda r: "".join(
        c if ok else "·" for c, ok in [
            ("S", r["simbad_geprueft"]), ("G", r["gaia_geprueft"]),
            ("N", r["ned_geprueft"])]),
    "evidenz": lambda r: bewerte(r)[0],
    "scandatum": lambda r: r["erste_sichtung"] or "",
}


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


class SpicaApp(ctk.CTk):
    """Hauptfenster der SPICA-GUI."""

    SHORTCUT_UEBERSICHT = [
        ("F1", "Diese Shortcut-Uebersicht oeffnen"),
        ("F5", "Ansicht neu laden (Dashboard-Statistik bzw. Kandidatenliste)"),
        ("Strg+F", "Kandidaten-Tab oeffnen und Suchfeld fokussieren"),
        ("Escape", "Offene Dialog-Fenster schliessen"),
        ("Enter", "In der Liste: Details der fokussierten Zeile anzeigen"),
        ("Entf", "In der Liste: ausgewaehlten Kandidaten verwerfen (reversibel)"),
        ("Pfeiltasten", "In der Liste: Auswahl bewegen (Details folgen automatisch)"),
    ]

    def __init__(self):
        super().__init__()
        # RecursionError in Tk-Callbacks (z. B. customtkinter-Scrollbars)
        # protokollieren, statt die App zu beenden - der tkinter-Default-
        # Handler wuerde selbst am erschöpften Stack scheitern.
        self.report_callback_exception = self._callback_exception_behandeln

        self.config = SpicaConfig()
        # Theme vor dem Widget-Bau anwenden: der gespeicherte Fensterzustand
        # hat Vorrang vor der Config (zur Laufzeit umschaltbar, s. Sidebar).
        zustand = lade_fensterzustand(self.config)
        self._helles_theme = bool(zustand.get("helles_theme",
                                             self.config.helles_theme))
        theme.setze_theme(self._helles_theme)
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
        self._update_setup_pfad = None  # Setup-Pfad fuer Backup-Callback
        self._db_restore_context = None  # Kontext fuer DB-Wiederherstellung
        self._update_download_aktiv = False  # laeuft gerade ein Update-Download?
        self._update_abgebrochen = False  # Dialog waehrend Download geschlossen?
        self._shortcut_dlg = None  # offener Shortcut-Dialog (Duplikat-Schutz)

        self.title("SPICA \u2013 Survey Pipeline for Identifying Celestial Anomalies")
        self.geometry("1280x800")
        self.minsize(1000, 640)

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
        self.frame_hilfe = HilfeFrame(self)
        self.frame_info = InfoFrame(self)

        # Fensterzustand (Geometrie + letzter Tab) wiederherstellen
        # (zustand wurde oben fuer das Theme bereits geladen)
        if zustand.get("geometrie"):
            self.geometry(zustand["geometrie"])
        tab = zustand.get("tab")
        self._zeige(tab if tab in TABS else "dashboard")

        self._richte_shortcuts_ein()
        self.after(POLL_INTERVALL_MS, self._queue_polling)
        self.protocol("WM_DELETE_WINDOW", self._beenden)

        # Auto-Backup + Update-Check beim Start (in Background-Thread)
        self.after(START_VERZOEGERUNG_MS, self._auto_backup_und_update_check)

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
                     font=ctk.CTkFont(size=10), text_color=FARBE_GRAU,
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
                     font=ctk.CTkFont(size=10), text_color=FARBE_GRAU,
                     justify="center").grid(row=8, column=0, padx=10, pady=16)

        self.btn_theme = ctk.CTkButton(
            self.sidebar, text=self._theme_button_text(), height=28,
            command=self._theme_umschalten)
        self.btn_theme.grid(row=9, column=0, padx=16, pady=(0, 12), sticky="ew")

    def _theme_button_text(self) -> str:
        return "Theme: Hell" if self._helles_theme else "Theme: Dunkel"

    def _theme_umschalten(self):
        """Schaltet zwischen hellem und dunklem Theme um.

        CTk-Widgets folgen dem Appearance-Mode automatisch; Treeview und
        Handbuch-Text (tk-Widgets mit harten Farben) werden hier neu
        eingefärbt. Die Wahl wird im Fensterzustand gespeichert.
        """
        self._helles_theme = not self._helles_theme
        theme.setze_theme(self._helles_theme)
        theme.treeview_stil_anwenden(self._treeview_style,
                                     hell=self._helles_theme)
        self.frame_hilfe.stil_anwenden(hell=self._helles_theme)
        self.btn_theme.configure(text=self._theme_button_text())
        _fensterzustand_aktualisieren(self.config,
                                      helles_theme=self._helles_theme)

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
            btn.configure(fg_color=FARBE_NAV_AKTIV if name == key
                          else FARBE_NAV_INAKTIV)
        if key == "dashboard":
            self._aktualisiere_dashboard()
        elif key == "kandidaten":
            self._kandidaten_laden()
        elif key == "hilfe":
            self.frame_hilfe.kapitel_zeigen(
                self.frame_hilfe.aktuelles_kapitel or KAPITEL[0]["id"])

    # ---------------------------------------------------------- Shortcuts

    def _richte_shortcuts_ein(self):
        """Tastaturbedienung fuer den Review-Workflow.

        Bindings am Hauptfenster gelten fuer alle Kind-Widgets (der
        Fenstertoplevel steht in deren Bindtags); Escape zusaetzlich global,
        damit es auch in modalen Dialogen greift - schliesst aber nur den
        obersten Dialog (mit Grab), nicht alle.
        """
        self.bind("<F1>", lambda _e: self._shortcut_dialog_oeffnen())
        self.bind("<F5>", lambda _e: self._shortcut_aktualisieren())
        self.bind("<Control-f>", lambda _e: self._shortcut_suche_fokussieren())
        self.bind_all("<Escape>", lambda _e: self._shortcut_dialog_schliessen())
        self.baum.bind("<Return>", lambda _e: self._shortcut_details_zeigen())
        self.baum.bind("<Delete>", lambda _e: self._shortcut_verwerfen())

    def _shortcut_aktualisieren(self):
        """F5: aktuelle Ansicht neu laden."""
        if self._aktive_tab == "kandidaten":
            self._kandidaten_laden()
        elif self._aktive_tab == "dashboard":
            self._aktualisiere_dashboard()

    def _shortcut_suche_fokussieren(self):
        """Strg+F: Kandidaten-Tab oeffnen und Suchfeld fokussieren."""
        self._zeige("kandidaten")
        self.entry_suche.focus_set()

    def _shortcut_dialog_schliessen(self):
        """Escape: obersten Dialog schliessen (den mit Grab), nicht alle.

        Frueher wurden alle CTkToplevels geschlossen - das zerstoerte
        z. B. den Config-Editor mit allen Eingaben oder den Update-Dialog
        mitten im Download. Jetzt wird nur der Dialog geschlossen, der
        aktuell den Grab hält (also der oberste modale Dialog).
        """
        grab = self.grab_current()
        if grab is not None:
            # Den Toplevel-Vorfahren des Grab-Widgets finden
            widget = grab
            while widget is not None:
                if isinstance(widget, ctk.CTkToplevel):
                    if widget.winfo_exists():
                        widget.destroy()
                    return
                widget = widget.master
        # Kein Grab: falls genau ein Dialog offen ist, diesen schliessen
        dialoge = [k for k in self.winfo_children()
                   if isinstance(k, ctk.CTkToplevel) and k.winfo_exists()]
        if len(dialoge) == 1:
            dialoge[0].destroy()

    def _shortcut_details_zeigen(self):
        """Enter in der Liste: Details der fokussierten Zeile anzeigen."""
        iid = self.baum.focus()
        if not iid:
            auswahl = self.baum.selection()
            iid = auswahl[0] if auswahl else None
        if not iid:
            return
        row = self._kandidaten_map.get(iid)
        if row is not None:
            self.ausgewaehlter_kandidat = row
            self._detail_anzeigen(row)

    def _shortcut_verwerfen(self):
        """Entf in der Liste: ausgewaehlten Kandidaten verwerfen (reversibel)."""
        row = self.ausgewaehlter_kandidat
        if row is None:
            return
        self._log_append(f"Per Entf-Taste verworfen: {row['obj_id']}")
        self._review_setzen("verworfen")

    def _shortcut_dialog_oeffnen(self):
        """Oeffnet die Uebersicht der Tastatur-Shortcuts als Dialog.

        Escape schliesst ihn ueber das globale Binding
        (_shortcut_dialog_schliessen) wieder. Duplikat-Schutz:
        Bei bereits offenem Dialog wird dieser in den Vordergrund geholt.
        """
        if (self._shortcut_dlg is not None
                and self._shortcut_dlg.winfo_exists()):
            self._shortcut_dlg.lift()
            self._shortcut_dlg.focus_set()
            return

        dlg = ctk.CTkToplevel(self)
        dlg.title("Tastatur-Shortcuts")
        dlg.transient(self)
        dlg.grab_set()
        self._shortcut_dlg = dlg

        ctk.CTkLabel(dlg, text="Tastatur-Shortcuts",
                     font=ctk.CTkFont(size=18, weight="bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=20, pady=(16, 10))
        for i, (taste, beschreibung) in enumerate(self.SHORTCUT_UEBERSICHT, start=1):
            ctk.CTkLabel(dlg, text=taste, anchor="w",
                         font=ctk.CTkFont(weight="bold")).grid(
                row=i, column=0, sticky="w", padx=(20, 12), pady=3)
            ctk.CTkLabel(dlg, text=beschreibung, anchor="w", justify="left",
                         wraplength=360).grid(
                row=i, column=1, sticky="w", padx=(0, 20), pady=3)
        ctk.CTkButton(dlg, text="Schliessen", command=dlg.destroy).grid(
            row=len(self.SHORTCUT_UEBERSICHT) + 1, column=0, columnspan=2, pady=14)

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

        aktionen = FlowFrame(self.frame_dashboard, fg_color="transparent")
        aktionen.grid(row=2, column=0, sticky="ew", padx=8, pady=16)
        aktionen.add(ctk.CTkButton(aktionen, text="Aktualisieren",
                                   command=self._aktualisiere_dashboard),
                     padx=(0, 8))
        aktionen.add(ctk.CTkButton(aktionen, text="Report erzeugen",
                                   command=self._report_erzeugen), padx=8)
        aktionen.add(ctk.CTkButton(aktionen, text="Konfiguration",
                                   command=self._config_editor_oeffnen), padx=8)
        aktionen.add(ctk.CTkButton(aktionen, text="Update pruefen",
                                   command=self._update_pruefen), padx=8)
        aktionen.add(ctk.CTkButton(aktionen, text="Backup erstellen",
                                   command=self._backup_erstellen), padx=8)
        aktionen.add(ctk.CTkButton(aktionen, text="DB wiederherstellen…",
                                   command=self._db_wiederherstellen), padx=8)

        verify_frame = ctk.CTkFrame(aktionen, fg_color="transparent")
        ctk.CTkLabel(verify_frame, text="Verify-Limit:").grid(row=0, column=0)
        self.entry_verify_limit = ctk.CTkEntry(verify_frame, width=70)
        self.entry_verify_limit.insert(0, "200")
        self.entry_verify_limit.grid(row=0, column=1, padx=6)
        ctk.CTkButton(verify_frame, text="SIMBAD-Nachpruefung starten",
                      command=self._verify_starten).grid(row=0, column=2)
        aktionen.add(verify_frame, padx=8)

        self.dashboard_status = ctk.CTkLabel(self.frame_dashboard, text="",
                                             text_color=FARBE_GRAU)
        self.dashboard_status.grid(row=3, column=0, sticky="w", padx=8, pady=8)

        # Unterer Bereich: Live-Log ueber die volle Breite
        unten = ctk.CTkFrame(self.frame_dashboard, fg_color="transparent")
        unten.grid(row=4, column=0, sticky="nsew", padx=8, pady=(4, 8))
        unten.grid_columnconfigure(0, weight=1)
        unten.grid_rowconfigure(1, weight=1)
        self.frame_dashboard.grid_rowconfigure(4, weight=1)

        ctk.CTkLabel(unten, text="Live-Log",
                     font=ctk.CTkFont(size=14, weight="bold"),
                     anchor="w").grid(row=0, column=0, sticky="w",
                                      pady=(0, 2))
        self.dashboard_log_box = ctk.CTkTextbox(
            unten, wrap="word", height=240,
            font=ctk.CTkFont(family="Consolas", size=12))
        self.dashboard_log_box.grid(row=1, column=0, sticky="nsew")
        self.dashboard_log_box.configure(state="disabled")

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

    def _update_pruefen(self):
        """Prueft manuell nach neuen SPICA-Versionen auf GitHub."""
        self.dashboard_status.configure(text="Pruefe nach Updates...")
        self._starte_hintergrundjob(geprueft_aktuellste_version, "update_fertig")

    def _backup_erstellen(self):
        """Erstellt manuell ein Datenbank-Backup."""
        self.dashboard_status.configure(text="Erstelle Backup...")
        self._starte_hintergrundjob(
            lambda: backup_erstellen(
                self.config.datenbank_pfad,
                self.config.backup_ordner,
                self.config.backup_max_anzahl,
            ),
            "backup_fertig")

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
                text=f"Ungueltige Datenbank-Datei: {e}", text_color=FARBE_FEHLER)
            return

        if not messagebox.askyesno(
                "Datenbank wiederherstellen",
                f"Ausgewaehlte Datei: {Path(pfad).name}\n"
                f"Enthaelt: {n_kand} Kandidaten, {n_kach} Kacheln\n\n"
                "Die AKTUELLE Datenbank wird UeBERSCHRIEBEN.\n"
                "Zuvor wird automatisch ein Sicherheits-Backup erstellt.\n\n"
                "Fortfahren?"):
            return

        # Kontext fuer den Callback speichern
        self._db_restore_context = {
            "pfad": pfad, "n_kand": n_kand, "n_kach": n_kach,
        }

        # Schritt 1: Sicherheits-Backup im Hintergrund (DB bleibt geoeffnet,
        # SQLite Backup-API funktioniert im WAL-Modus auch bei offener DB)
        self.dashboard_status.configure(
            text="Erstelle Sicherheits-Backup...", text_color=FARBE_GRAU)
        self._starte_hintergrundjob(
            lambda: backup_erstellen(
                self.config.datenbank_pfad,
                self.config.backup_ordner,
                self.config.backup_max_anzahl),
            "db_restore_backup_fertig")

    def _msg_db_restore_backup_fertig(self, wert):
        """Schritt 2 der DB-Wiederherstellung: Datei ersetzen und neu oeffnen.

        Läuft im GUI-Thread nach Abschluss des Hintergrund-Backups.
        Das Ersetzen selbst ist schnell (Datei-Kopie), daher hier im
        GUI-Thread unkritisch.
        """
        _context, status, backup_pfad = wert
        ctx = self._db_restore_context
        if ctx is None:
            return
        self._db_restore_context = None

        if status == "ok" and backup_pfad:
            self._log_append(f"Sicherheits-Backup: {backup_pfad.name}")
        else:
            self._log_append("Sicherheits-Backup fehlgeschlagen - fahre trotzdem fort.")

        # Schritt 2: DB schliessen, Datei ersetzen, neu oeffnen (schnell)
        self.db.close()
        ok = datenbank_datei_ersetzen(ctx["pfad"], self.config.datenbank_pfad)
        self.db = Datenbank(self.config.datenbank_pfad)

        if ok:
            self.dashboard_status.configure(
                text=f"Datenbank geladen: {ctx['n_kand']} Kandidaten, "
                     f"{ctx['n_kach']} Kacheln",
                text_color=FARBE_GRAU)
            self._log_append(
                f"Datenbank wiederhergestellt: {ctx['pfad']} "
                f"({ctx['n_kand']} Kandidaten, {ctx['n_kach']} Kacheln)")
            self._aktualisiere_dashboard()
            if self._aktive_tab == "kandidaten":
                self._kandidaten_laden()
        else:
            self.dashboard_status.configure(
                text="Wiederherstellung fehlgeschlagen (Details im Log).",
                text_color=FARBE_FEHLER)

    def _auto_backup_und_update_check(self):
        """Wird beim Start aufgerufen: Auto-Backup + Update-Check."""
        if self.config.backup_bei_start:
            self._starte_hintergrundjob(
                lambda: backup_erstellen(
                    self.config.datenbank_pfad,
                    self.config.backup_ordner,
                    self.config.backup_max_anzahl,
                ),
                "backup_fertig")

        if self.config.update_check_aktiv:
            self._starte_hintergrundjob(geprueft_aktuellste_version, "update_fertig")

    # ---------------------------------------------------------- Auto-Update

    def _update_dialog_oeffnen(self, ergebnis: dict):
        """Dialog Schritt 1: neue Version herunterladen.

        Nur in der installierten (gefrorenen) App sinnvoll - im Dev-Betrieb
        (py spica_gui.py) faellt der Aufrufer auf den Browser-Link zurueck.
        Nach dem Download oeffnet sich ein zweiter Dialog zum Starten des Setups.
        """
        if self._update_dlg is not None and self._update_dlg.winfo_exists():
            return  # Dialog ist bereits offen

        dlg = ctk.CTkToplevel(self)
        dlg.title("SPICA Update")
        dlg.geometry("480x280")
        dlg.transient(self)
        self._update_dlg = dlg

        gross_mb = (ergebnis.get("asset_size") or 0) / 1e6
        info = (
            f"Neue Version {ergebnis['neueste']} verfuegbar "
            f"(installiert: {ergebnis['aktuell']}).\n\n"
            f"Release: {ergebnis['release_name']}\n"
            f"Download: {ergebnis.get('asset_name', '')} ({gross_mb:.0f} MB)\n\n"
            "Update jetzt herunterladen?")
        ctk.CTkLabel(dlg, text=info, justify="left", wraplength=440).pack(
            padx=20, pady=(20, 10))

        self._update_fortschritt = ctk.CTkProgressBar(dlg, width=440)
        self._update_fortschritt.set(0)
        self._update_fortschritt.pack(padx=20, pady=5)
        self._update_status = ctk.CTkLabel(dlg, text="", text_color=FARBE_GRAU)
        self._update_status.pack(padx=20, pady=5)

        button_frame = ctk.CTkFrame(dlg, fg_color="transparent")
        button_frame.pack(pady=15)
        self._update_ja_button = ctk.CTkButton(
            button_frame, text="Herunterladen",
            command=lambda: self._update_download_starten(ergebnis))
        self._update_ja_button.pack(side="left", padx=10)
        self._update_nein_button = ctk.CTkButton(
            button_frame, text="Später", fg_color=FARBE_GRAU,
            command=dlg.destroy)
        self._update_nein_button.pack(side="left", padx=10)

        dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
        dlg.grab_set()

        # Abbruch erkennen: Wenn der Dialog waehrend des Downloads
        # geschlossen wird (X-Button, Escape), soll der zweite Dialog
        # nicht mehr automatisch aufpoppen.
        # Achtung: <Destroy> propagiert von Kind-Widgets zum Parent —
        # daher auf event.widget == dlg pruefen, sonst feuert der Handler
        # fuer jedes Kind-Widget einzeln.
        def _bei_dialog_zerstoert(event):
            if event.widget is not dlg:
                return
            if self._update_download_aktiv:
                self._update_abgebrochen = True
                self._log_append("Update-Download laeuft im Hintergrund weiter.")
        dlg.bind("<Destroy>", _bei_dialog_zerstoert)

    def _update_setup_dialog_oeffnen(self, setup_pfad: Path):
        """Dialog Schritt 2: Download fertig, Setup jetzt starten?

        Wird nach erfolgreichem Download aus _update_download_auswerten
        aufgerufen. Der Benutzer entscheidet, wann das Setup gestartet wird.
        """
        if self._update_dlg is not None and self._update_dlg.winfo_exists():
            try:
                self._update_dlg.grab_release()
            except Exception:
                pass
            self._update_dlg.destroy()

        dlg = ctk.CTkToplevel(self)
        dlg.title("SPICA Update - Download fertig")
        dlg.geometry("480x240")
        dlg.transient(self)
        self._update_dlg = dlg

        info = (
            f"Download abgeschlossen und geprueft:\n"
            f"{setup_pfad.name}\n\n"
            "Setup jetzt starten?\n\n"
            "SPICA wird beendet, das Setup startet mit UAC-Bestaetigung.\n"
            "Vorher wird ein Backup der Datenbank erstellt.\n"
            "Nach der Installation wird SPICA automatisch neu gestartet.")
        ctk.CTkLabel(dlg, text=info, justify="left", wraplength=440).pack(
            padx=20, pady=(20, 10))

        button_frame = ctk.CTkFrame(dlg, fg_color="transparent")
        button_frame.pack(pady=15)
        self._update_setup_button = ctk.CTkButton(
            button_frame, text="Setup jetzt starten",
            command=lambda: self._update_setup_starten(setup_pfad))
        self._update_setup_button.pack(side="left", padx=10)
        self._update_spaeter_button = ctk.CTkButton(
            button_frame, text="Später", fg_color=FARBE_GRAU,
            command=dlg.destroy)
        self._update_spaeter_button.pack(side="left", padx=10)

        dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)
        dlg.grab_set()

    def _update_setup_starten(self, setup_pfad: Path):
        """Startet das Setup nach Bestaetigung im zweiten Dialog.

        Erstellt ein Backup (Hintergrundjob), startet dann den
        PowerShell-Helper und beendet SPICA.
        """
        self._update_setup_button.configure(state="disabled")
        self._update_spaeter_button.configure(state="disabled")

        pfad = setup_pfad
        self._log_append(f"Setup wird gestartet: {pfad.name}")
        self._update_setup_pfad = pfad  # fuer den Callback speichern

        # Backup als Hintergrundjob (blockiert sonst die GUI)
        self._starte_hintergrundjob(
            lambda: backup_erstellen(
                self.config.datenbank_pfad,
                self.config.backup_ordner,
                self.config.backup_max_anzahl),
            "update_backup_fertig")

    def _msg_update_backup_fertig(self, wert):
        """Nach dem Backup vor dem Update: Helper starten und SPICA beenden."""
        _context, status, backup_pfad = wert
        pfad = self._update_setup_pfad

        if status == "ok" and backup_pfad:
            self._log_append(f"Backup vor Update: {backup_pfad.name}")
        else:
            self._log_append("Backup vor Update fehlgeschlagen - fahre trotzdem fort.")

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
                self._update_setup_button.configure(state="normal")
                self._update_spaeter_button.configure(state="normal")
            return

        self._log_append("SPICA wird beendet - Setup startet.")
        self.after(BEENDEN_NACH_UPDATE_MS, self._beenden)

    def _update_download_starten(self, ergebnis: dict):
        """Startet den Download in einem Worker-Thread."""
        self._update_download_aktiv = True
        self._update_abgebrochen = False
        self._update_ja_button.configure(state="disabled")
        self._update_nein_button.configure(state="disabled")
        self._update_status.configure(text="Laedt herunter...",
                                      text_color=FARBE_GRAU)

        def job():
            ziel_ordner = Path(tempfile.gettempdir()) / "SPICA-Update"

            def fortschritt(geladen, gesamt):
                self.log_queue.put(("update_fortschritt", (geladen, gesamt)))

            return update_herunterladen(ergebnis, ziel_ordner, fortschritt)

        self._starte_hintergrundjob(job, "update_download_fertig")

    def _update_download_auswerten(self, res: dict):
        """Wird im GUI-Thread nach dem Download aufgerufen.

        Bei Erfolg wird der zweite Dialog geoeffnet, in dem der Benutzer
        das Starten des Setups bestaetigen kann - es sei denn, der
        Benutzer hat den ersten Dialog waehrend des Downloads geschlossen.
        """
        self._update_download_aktiv = False

        if not res.get("erfolg"):
            fehler = res.get("fehler", "Unbekannter Fehler")
            self._log_append(f"Update-Download fehlgeschlagen: {fehler}")
            if self._update_dlg is not None and self._update_dlg.winfo_exists():
                self._update_status.configure(text=f"Fehler: {fehler}",
                                              text_color=FARBE_FEHLER)
                self._update_ja_button.configure(state="normal")
                self._update_nein_button.configure(state="normal")
            return

        pfad = res["pfad"]
        self._log_append(f"Update heruntergeladen und geprueft: {pfad.name}")

        # Wenn der Benutzer den Dialog waehrend des Downloads geschlossen
        # hat, nicht automatisch den zweiten Dialog oeffnen.
        if self._update_abgebrochen:
            self._log_append(
                "Setup liegt bereit unter: " + str(pfad))
            return

        # Zweiten Dialog oeffnen: Setup jetzt starten?
        self._update_setup_dialog_oeffnen(pfad)

    def _config_editor_oeffnen(self):
        """Oeffnet einen Dialog zum Bearbeiten der wichtigsten Config-Werte."""
        dlg = ctk.CTkToplevel(self)
        dlg.title("SPICA Konfiguration")
        dlg.geometry("500x600")
        dlg.transient(self)
        dlg.grab_set()

        cfg = self.config
        # (attr, label, default, typ) — typ: "float", "int", "bool", "float_opt"
        # float_opt = float oder None (leer = aus)
        felder = [
            ("kandidaten_max_mag_r", "Max. Magnitude (leer = aus)", "22.5", "float_opt"),
            ("match_radius_arcsec", "Match-Radius Gaia/Bonus [arcsec]", "5.0", "float"),
            ("simbad_match_radius_arcsec", "Match-Radius SIMBAD [arcsec]", "15.0", "float"),
            ("ned_match_radius_arcsec", "Match-Radius NED [arcsec]", "15.0", "float"),
            ("min_detections", "Min. Detektionen (PS1)", "2", "int"),
            ("extended_schwelle", "Morphologie-Schwelle (PSF-Kron)", "0.05", "float"),
            ("variabilitaet_schwelle_mag", "Variabilitaets-Schwelle [mag]", "0.3", "float"),
            ("variabilitaet_min_epochen", "Min. Epochen fuer Variabilitaet", "5", "int"),
            ("farbe_gr_min", "Farbfenster g-r min", "-0.5", "float"),
            ("farbe_gr_max", "Farbfenster g-r max", "2.5", "float"),
            ("farbe_ri_min", "Farbfenster r-i min", "-0.5", "float"),
            ("farbe_ri_max", "Farbfenster r-i max", "2.0", "float"),
            ("worker_anzahl", "Parallele Worker", "4", "int"),
            ("anfragen_intervall_sekunden", "Anfragen-Intervall [s]", "1.0", "float"),
            ("pause_sekunden", "Pause zwischen Kacheln [s]", "3.0", "float"),
            ("update_auto_install_aktiv", "Auto-Update-Dialog (1=an, 0=aus)", "1", "bool"),
            ("helles_theme", "Helles Theme (1=an, 0=aus, nach Neustart)", "0", "bool"),
            ("fdr_aktiv", "FDR-Korrektur (1=an, 0=aus)", "1", "bool"),
            ("fdr_alpha", "FDR-Signifikanzniveau alpha", "0.05", "float"),
            ("locus_schaetzung_aktiv", "Lokkus-Schaetzung pro Kachel (1=an, 0=aus)", "1", "bool"),
            ("locus_min_sterne", "Min. Sterne fuer Lokkus-Schaetzung", "50", "int"),
            ("validierung_score_schwelle", "Validierung: Score-Schwelle", "50.0", "float"),
        ]

        entries = {}
        for i, (attr, label, default, _typ) in enumerate(felder):
            ctk.CTkLabel(dlg, text=label, anchor="w").grid(
                row=i, column=0, sticky="w", padx=20, pady=4)
            entry = ctk.CTkEntry(dlg, width=120)
            aktueller = getattr(cfg, attr, default)
            entry.insert(0, str(aktueller if aktueller is not None else ""))
            entry.grid(row=i, column=1, padx=20, pady=4)
            entries[attr] = entry

        def speichern():
            fehler = []
            for attr, entry in entries.items():
                wert_str = entry.get().strip()
                label, typ = next((lbl, t) for a, lbl, _, t in felder if a == attr)
                try:
                    if wert_str == "" and typ == "float_opt":
                        neu = None
                    elif typ == "bool":
                        neu = wert_str.lower() in ("1", "true", "ja")
                    elif typ == "int":
                        neu = int(wert_str)
                    else:  # "float" oder "float_opt" mit Wert
                        neu = float(wert_str)
                    setattr(cfg, attr, neu)
                except ValueError:
                    fehler.append(f"{label}: '{wert_str}' ist ungueltig")
            if fehler:
                self.dashboard_status.configure(
                    text="Konfiguration: " + "; ".join(fehler),
                    text_color=FARBE_FEHLER)
                return  # Dialog offen lassen, Benutzer kann korrigieren
            self.dashboard_status.configure(
                text="Konfiguration aktualisiert.", text_color=FARBE_GRAU)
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
        self.frame_scan.grid_rowconfigure(4, weight=1)

        ctk.CTkLabel(self.frame_scan, text="Himmels-Scan",
                     font=ctk.CTkFont(size=24, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=8, pady=(4, 12))

        eingaben = FlowFrame(self.frame_scan, fg_color="transparent")
        eingaben.grid(row=1, column=0, sticky="ew", padx=8, pady=4)

        def paar(label_text, breite, wert):
            """Label+Entry als Gruppe, damit sie beim Umbruch zusammen bleiben."""
            grp = ctk.CTkFrame(eingaben, fg_color="transparent")
            ctk.CTkLabel(grp, text=label_text).grid(row=0, column=0, padx=(0, 6))
            entry = ctk.CTkEntry(grp, width=breite)
            entry.insert(0, wert)
            entry.grid(row=0, column=1)
            eingaben.add(grp, padx=(0, 16))
            return entry

        self.entry_start = paar("Start-Kachel:", 90, "0")
        self.entry_anzahl = paar("Anzahl (0 = alle offenen):", 90, "10")
        self.entry_nside = paar("nside:", 70, str(self.config.nside))
        self.entry_worker = paar("Worker:", 60, str(self.config.worker_anzahl))

        self.button_scan_start = ctk.CTkButton(
            eingaben, text="Scan starten", command=self._scan_start)
        eingaben.add(self.button_scan_start, padx=(0, 8))
        self.button_scan_stop = ctk.CTkButton(
            eingaben, text="Stop", command=self._scan_stop,
            fg_color=FARBE_FEHLER, hover_color=FARBE_FEHLER_HOVER, state="disabled")
        eingaben.add(self.button_scan_stop)

        self.scan_status = ctk.CTkLabel(self.frame_scan, text="Bereit.",
                                        text_color=FARBE_GRAU)
        self.scan_status.grid(row=2, column=0, sticky="w", padx=8, pady=6)

        # Log-Filter: Steuert welche Meldungen in der Scan-Logbox erscheinen
        filter_frame = ctk.CTkFrame(self.frame_scan, fg_color="transparent")
        filter_frame.grid(row=3, column=0, sticky="w", padx=8, pady=(4, 0))
        ctk.CTkLabel(filter_frame, text="Log-Filter:", text_color=FARBE_GRAU).pack(
            side="left", padx=(0, 6))
        self.log_filter_option = ctk.CTkOptionMenu(
            filter_frame, width=160,
            values=["Alle Meldungen", "Nur Fehler", "Nur Warnungen", "Nur Kandidaten"],
            command=lambda _wahl: self._log_anzeige_aktualisieren())
        self.log_filter_option.set("Alle Meldungen")
        self.log_filter_option.pack(side="left")
        self._log_buffer: list[str] = []  # Alle Log-Zeilen fuer Filterung

        self.log_box = ctk.CTkTextbox(self.frame_scan, wrap="word",
                                      font=ctk.CTkFont(family="Consolas", size=12))
        self.log_box.grid(row=4, column=0, sticky="nsew", padx=8, pady=(4, 8))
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
        # Wertebereich validieren
        if start < 0:
            self.scan_status.configure(text="Start-Kachel muss >= 0 sein.",
                                       text_color=FARBE_FEHLER)
            return
        if anzahl is not None and anzahl < 0:
            self.scan_status.configure(text="Anzahl muss >= 0 sein (0 = alle).",
                                       text_color=FARBE_FEHLER)
            return
        if nside < 1 or nside > 4096:
            self.scan_status.configure(text="nside muss zwischen 1 und 4096 liegen.",
                                       text_color=FARBE_FEHLER)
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
        self._log_buffer.append(zeile)
        # Begrenzen, damit der Buffer nicht unbegrenzt waechst
        if len(self._log_buffer) > 10000:
            self._log_buffer = self._log_buffer[-5000:]
        if self._log_passiert_filter(zeile):
            scan_box = getattr(self, "log_box", None)
            if scan_box is not None:
                _textbox_append(scan_box, zeile)
        dashboard_box = getattr(self, "dashboard_log_box", None)
        if dashboard_box is not None:
            _textbox_append(dashboard_box, zeile, max_lines=5000)

    def _log_passiert_filter(self, zeile: str) -> bool:
        """Prueft ob eine Log-Zeile den aktuellen Filter passiert."""
        filter_wahl = getattr(self, "log_filter_option", None)
        if filter_wahl is None:
            return True
        wahl = filter_wahl.get()
        if wahl == "Alle Meldungen":
            return True
        zeile_lower = zeile.lower()
        if wahl == "Nur Fehler":
            return "fehler" in zeile_lower or "error" in zeile_lower \
                or "fehlgeschlagen" in zeile_lower or "traceback" in zeile_lower
        if wahl == "Nur Warnungen":
            return "warnung" in zeile_lower or "warning" in zeile_lower \
                or "fehler" in zeile_lower
        if wahl == "Nur Kandidaten":
            return "kandidat" in zeile_lower
        return True

    def _log_anzeige_aktualisieren(self):
        """Baut die Scan-Logbox nach Filter-Aenderung neu auf."""
        scan_box = getattr(self, "log_box", None)
        if scan_box is None:
            return
        scan_box.configure(state="normal")
        scan_box.delete("1.0", "end")
        for zeile in self._log_buffer:
            if self._log_passiert_filter(zeile):
                scan_box.insert("end", zeile + "\n")
        scan_box.see("end")
        scan_box.configure(state="disabled")

    # ---------------------------------------------------------- Kandidaten

    def _baue_kandidaten(self):
        self.frame_kandidaten = ctk.CTkFrame(self)
        self.frame_kandidaten.grid_columnconfigure(0, weight=3)
        self.frame_kandidaten.grid_columnconfigure(1, weight=2, minsize=380)
        self.frame_kandidaten.grid_rowconfigure(3, weight=1)

        ctk.CTkLabel(self.frame_kandidaten, text="Kandidaten",
                     font=ctk.CTkFont(size=24, weight="bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=8, pady=(4, 12))

        filter_frame = FlowFrame(self.frame_kandidaten, fg_color="transparent")
        filter_frame.grid(row=1, column=0, columnspan=2, sticky="ew", padx=8, pady=4)

        self.check_ausgedehnt = ctk.CTkCheckBox(
            filter_frame, text="nur ausgedehnte")
        filter_frame.add(self.check_ausgedehnt, padx=(0, 10))

        self.check_variabel = ctk.CTkCheckBox(
            filter_frame, text="nur variable")
        filter_frame.add(self.check_variabel, padx=(0, 10))

        filter_frame.add(ctk.CTkLabel(filter_frame, text="Status:"), padx=(0, 2))
        self.option_status = ctk.CTkOptionMenu(
            filter_frame, values=["alle", "offen", "interessant"],
            command=lambda _wahl: self._kandidaten_laden(), width=110)
        self.option_status.set("alle")
        filter_frame.add(self.option_status, padx=(0, 10))

        filter_frame.add(ctk.CTkLabel(filter_frame, text="max. Mag:"), padx=(0, 2))
        self.entry_max_mag = ctk.CTkEntry(filter_frame, width=70)
        self.entry_max_mag.insert(0, "22.5")
        filter_frame.add(self.entry_max_mag, padx=(0, 10))

        filter_frame.add(ctk.CTkLabel(filter_frame, text="Limit:"), padx=(0, 2))
        self.entry_limit = ctk.CTkEntry(filter_frame, width=70)
        self.entry_limit.insert(0, "200")
        filter_frame.add(self.entry_limit, padx=(0, 10))

        filter_frame.add(ctk.CTkButton(filter_frame, text="Liste aktualisieren",
                                       command=self._kandidaten_laden),
                         padx=(0, 10))

        # Suche als Gruppe (Label + Entry bleiben beim Umbruch zusammen)
        suche_gruppe = ctk.CTkFrame(filter_frame, fg_color="transparent")
        ctk.CTkLabel(suche_gruppe, text="Suche:").grid(row=0, column=0, padx=(0, 4))
        self.entry_suche = ctk.CTkEntry(
            suche_gruppe, width=240,
            placeholder_text="objID oder RA/Dec (filtert die geladene Liste)")
        self.entry_suche.grid(row=0, column=1)
        self.entry_suche.bind("<Return>", lambda _e: self._kandidaten_laden())
        filter_frame.add(suche_gruppe, padx=(0, 10))

        self.filter_status = ctk.CTkLabel(filter_frame, text="",
                                          text_color=FARBE_FEHLER)
        filter_frame.add(self.filter_status)

        # Batch-Aktionen (Mehrfachauswahl in der Liste)
        batch_frame = FlowFrame(self.frame_kandidaten, fg_color="transparent")
        batch_frame.grid(row=2, column=0, columnspan=2, sticky="ew", padx=8, pady=(0, 4))
        batch_frame.add(ctk.CTkLabel(batch_frame, text="Auswahl:",
                                     text_color=FARBE_GRAU), padx=(0, 6))
        self.btn_batch_interessant = ctk.CTkButton(
            batch_frame, text="Als interessant", width=110, height=24,
            command=lambda: self._batch_review("interessant"))
        batch_frame.add(self.btn_batch_interessant, padx=4)
        self.btn_batch_verwerfen = ctk.CTkButton(
            batch_frame, text="Verwerfen", width=90, height=24,
            fg_color=FARBE_FEHLER, hover_color=FARBE_FEHLER_HOVER,
            command=lambda: self._batch_review("verworfen"))
        batch_frame.add(self.btn_batch_verwerfen, padx=4)
        self.btn_batch_offen = ctk.CTkButton(
            batch_frame, text="Wieder offen", width=100, height=24,
            command=lambda: self._batch_review("offen"))
        batch_frame.add(self.btn_batch_offen, padx=4)
        self.btn_export = ctk.CTkButton(
            batch_frame, text="Export…", width=90, height=24,
            command=self._export_dialog)
        batch_frame.add(self.btn_export, padx=(12, 4))
        self.btn_followup = ctk.CTkButton(
            batch_frame, text="Follow-up…", width=95, height=24,
            command=self._followup_export)
        batch_frame.add(self.btn_followup, padx=4)
        self.btn_farb_diagramm = ctk.CTkButton(
            batch_frame, text="Farb-Diagramm", width=110, height=24,
            command=self._farb_diagramm_zeigen)
        batch_frame.add(self.btn_farb_diagramm, padx=4)
        self.btn_shortcuts = ctk.CTkButton(
            batch_frame, text="Shortcuts", width=90, height=24,
            command=self._shortcut_dialog_oeffnen)
        batch_frame.add(self.btn_shortcuts, padx=(12, 4))

        # Liste (Treeview). Die Huelle stoppt die Geometry-Propagation:
        # Ohne sie koppelt die angeforderte Breite des Baums (die durch
        # _baum_spalten_anpassen der tatsaechlichen Breite folgt) in die
        # Spaltenverteilung des Parents zurueck und schaukelt sich zusammen
        # mit der Detailspalte zu einer dauerhaften Layout-Oszillation auf.
        listen_huelle = tk.Frame(self.frame_kandidaten)
        listen_huelle.grid(row=3, column=0, sticky="nsew", padx=(8, 4), pady=8)
        listen_huelle.grid_propagate(False)
        listen_huelle.configure(width=1100, height=200)
        listen_huelle.grid_rowconfigure(0, weight=1)
        listen_huelle.grid_columnconfigure(0, weight=1)

        listen_frame = ctk.CTkFrame(listen_huelle)
        listen_frame.grid(row=0, column=0, sticky="nsew")
        listen_frame.grid_rowconfigure(0, weight=1)
        listen_frame.grid_columnconfigure(0, weight=1)

        self._treeview_style = ttk.Style()
        self._treeview_style.theme_use("clam")
        theme.treeview_stil_anwenden(self._treeview_style)

        spalten = ("obj_id", "ra", "dec", "mag", "typ", "grund", "status",
                   "geprueft", "evidenz", "scandatum")
        self.baum = ttk.Treeview(listen_frame, columns=spalten,
                                 show="headings", selectmode="extended")
        self._spalten_titel = {}
        self._spalten_original_breiten = {}
        self._sort_spalte: str | None = None
        self._sort_aufsteigend = True
        self._baum_letzte_breite = None
        self._baum_resize_timer = None
        self._baum_pending_breite = None
        for name, titel, breite in [
                ("obj_id", "objID", 170), ("ra", "RA", 85), ("dec", "Dec", 85),
                ("mag", "Mag", 55), ("typ", "Typ", 85), ("grund", "Grund", 150),
                ("status", "Status", 80), ("geprueft", "Gepr. (S/G/N)", 90),
                ("evidenz", "Evidenz", 60), ("scandatum", "Scandatum", 105)]:
            self._spalten_titel[name] = titel
            self._spalten_original_breiten[name] = breite
            self.baum.heading(name, text=titel,
                              command=lambda n=name: self._sortiere_nach(n))
            self.baum.column(name, width=breite, anchor="w")
        self.baum.bind("<Configure>", self._baum_spalten_anpassen)
        scrollbar = ttk.Scrollbar(listen_frame, orient="vertical",
                                  command=self.baum.yview)
        h_scrollbar = ttk.Scrollbar(listen_frame, orient="horizontal",
                                    command=self.baum.xview)
        self.baum.configure(yscrollcommand=scrollbar.set,
                            xscrollcommand=h_scrollbar.set)
        self.baum.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")
        h_scrollbar.grid(row=1, column=0, sticky="ew")
        self.baum.bind("<<TreeviewSelect>>", self._bei_auswahl)

        # Detailbereich (ebenfalls mit Propagations-Huelle, s. Liste):
        # Die angeforderte Breite des Detailinhalts haengt vom Umbruch der
        # FlowFrames und der Wraplength der Labels ab und darf nicht in die
        # Spaltenverteilung des Parents zurueckkoppeln.
        detail_huelle = tk.Frame(self.frame_kandidaten)
        detail_huelle.grid(row=3, column=1, sticky="nsew", padx=(4, 8), pady=8)
        detail_huelle.grid_propagate(False)
        detail_huelle.configure(width=380, height=200)
        detail_huelle.grid_rowconfigure(0, weight=1)
        detail_huelle.grid_columnconfigure(0, weight=1)

        self.detail_frame = ctk.CTkFrame(detail_huelle)
        self.detail_frame.grid(row=0, column=0, sticky="nsew")
        self.detail_frame.grid_columnconfigure(0, weight=1)
        self._detail_letzte_wrapbreite = None
        self.detail_frame.bind("<Configure>", self._detail_wrapper_anpassen)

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
        var_frame = FlowFrame(self.detail_frame, fg_color="transparent")
        var_frame.grid(row=4, column=0, sticky="ew", padx=14, pady=(0, 6))
        self.var_button = ctk.CTkButton(
            var_frame, text="Variabilitaet pruefen", width=160,
            command=self._variabilitaet_pruefen, state="disabled")
        var_frame.add(self.var_button, padx=(0, 6))
        self.lightcurve_button = ctk.CTkButton(
            var_frame, text="Lichtkurve plotten", width=140,
            command=self._lichtkurve_plotten, state="disabled")
        var_frame.add(self.lightcurve_button, padx=(0, 6))
        self.spektrum_button = ctk.CTkButton(
            var_frame, text="SDSS Spektrum", width=120,
            command=self._sdss_spektrum_zeigen, state="disabled")
        var_frame.add(self.spektrum_button)
        self.var_ergebnis = ctk.CTkLabel(self.detail_frame, text="",
                                         text_color=FARBE_GRAU, wraplength=340,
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
        link_frame = FlowFrame(self.detail_frame, fg_color="transparent")
        link_frame.grid(row=8, column=0, sticky="ew", padx=14, pady=(0, 4))
        self.tns_button = ctk.CTkButton(
            link_frame, text="TNS pruefen", width=100, height=24,
            command=self._tns_pruefen, state="disabled")
        link_frame.add(self.tns_button, padx=(0, 4))
        self.link_simbad = ctk.CTkButton(
            link_frame, text="SIMBAD", width=70, height=24,
            command=lambda: self._browser_oeffnen("SIMBAD"), state="disabled")
        link_frame.add(self.link_simbad, padx=2)
        self.link_ned = ctk.CTkButton(
            link_frame, text="NED", width=50, height=24,
            command=lambda: self._browser_oeffnen("NED"), state="disabled")
        link_frame.add(self.link_ned, padx=2)
        self.link_legacy = ctk.CTkButton(
            link_frame, text="Legacy", width=65, height=24,
            command=lambda: self._browser_oeffnen("Legacy Surveys"), state="disabled")
        link_frame.add(self.link_legacy, padx=2)
        self.link_aladin = ctk.CTkButton(
            link_frame, text="Aladin", width=60, height=24,
            command=self._aladin_oeffnen, state="disabled")
        link_frame.add(self.link_aladin, padx=2)
        self.tns_ergebnis = ctk.CTkLabel(self.detail_frame, text="",
                                         text_color=FARBE_GRAU, wraplength=340,
                                         justify="left")
        self.tns_ergebnis.grid(row=9, column=0, padx=14, pady=(0, 4))

        # Review-Workflow
        review_frame = FlowFrame(self.detail_frame, fg_color="transparent")
        review_frame.grid(row=10, column=0, sticky="ew", padx=14, pady=(4, 4))
        self.btn_interessant = ctk.CTkButton(
            review_frame, text="Als interessant", width=110,
            command=lambda: self._review_setzen("interessant"), state="disabled")
        review_frame.add(self.btn_interessant, padx=(0, 6))
        self.btn_verwerfen = ctk.CTkButton(
            review_frame, text="Manuell verwerfen", width=130,
            fg_color=FARBE_FEHLER, hover_color=FARBE_FEHLER_HOVER,
            command=lambda: self._review_setzen("verworfen"), state="disabled")
        review_frame.add(self.btn_verwerfen, padx=6)
        self.btn_offen = ctk.CTkButton(
            review_frame, text="Wieder offen", width=110,
            command=lambda: self._review_setzen("offen"), state="disabled")
        review_frame.add(self.btn_offen, padx=6)
        self.btn_protokoll = ctk.CTkButton(
            review_frame, text="Protokoll", width=90,
            command=lambda: self._protokoll_dialog(), state="disabled")
        review_frame.add(self.btn_protokoll, padx=6)

        notiz_frame = ctk.CTkFrame(self.detail_frame, fg_color="transparent")
        notiz_frame.grid(row=11, column=0, sticky="ew", padx=14, pady=(0, 12))
        notiz_frame.grid_columnconfigure(0, weight=1)
        self.entry_notiz = ctk.CTkEntry(notiz_frame, placeholder_text="Notiz zum Kandidaten...")
        self.entry_notiz.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self.btn_notiz = ctk.CTkButton(notiz_frame, text="Notiz speichern", width=120,
                                       command=self._notiz_speichern, state="disabled")
        self.btn_notiz.grid(row=0, column=1)

    def _baum_spalten_anpassen(self, event):
        """Verteilt die verfuegbare Listenbreite proportional auf die Spalten
        (ttk-Spalten strecken von allein nicht mit).

        Entprellt via after(150), damit bei Fenster-Resize nicht bei jeder
        Pixel-Aenderung alle Spalten neu gesetzt werden.
        """
        if event.width <= 1:
            return
        self._baum_pending_breite = event.width
        if self._baum_resize_timer is not None:
            try:
                self.after_cancel(self._baum_resize_timer)
            except Exception:
                pass
        self._baum_resize_timer = self.after(150, self._baum_spalten_anwenden)

    def _baum_spalten_anwenden(self):
        """Wendet die Spaltenbreiten an (entprellt aus _baum_spalten_anpassen)."""
        self._baum_resize_timer = None
        breite = getattr(self, "_baum_pending_breite", None)
        if breite is None or breite == self._baum_letzte_breite:
            return
        self._baum_letzte_breite = breite
        original = self._spalten_original_breiten
        summe = sum(original.values())
        if summe <= 0:
            return
        # kleiner Rand, damit die letzte Spalte nicht anschneidet; Rest notfalls
        # ueber die horizontale Scrollbar erreichbar
        verfuegbar = max(160, breite - 4)
        for name, spaltenbreite in original.items():
            neu = max(40, round(spaltenbreite * verfuegbar / summe))
            self.baum.column(name, width=neu)

    def _sortiere_nach(self, spalte: str):
        """Sortiert die Liste nach Spalte (Klick auf den Spaltenkopf)."""
        if self._sort_spalte == spalte:
            self._sort_aufsteigend = not self._sort_aufsteigend
        else:
            self._sort_spalte = spalte
            self._sort_aufsteigend = True
        for name, titel in self._spalten_titel.items():
            pfeil = ""
            if name == self._sort_spalte:
                pfeil = " \u25b2" if self._sort_aufsteigend else " \u25bc"
            self.baum.heading(name, text=titel + pfeil)
        self._kandidaten_laden()

    def _kandidaten_laden(self):
        auswahl_vorher = self.baum.selection()
        max_mag_str = self.entry_max_mag.get().strip()
        limit_str = self.entry_limit.get().strip()
        fehler = []
        try:
            max_mag = float(max_mag_str) if max_mag_str else None
        except ValueError:
            max_mag = None
            fehler.append("max. Mag ungueltig")
        try:
            limit = int(limit_str) if limit_str else 200
        except ValueError:
            limit = 200
            fehler.append("Limit ungueltig")
        self.filter_status.configure(text="  |  ".join(fehler))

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

        # Freitext-Suche filtert die geladene Liste (das Limit gilt davor)
        such_text = self.entry_suche.get().strip().lower()
        if such_text:
            rows = [r for r in rows
                    if such_text in str(r["obj_id"]).lower()
                    or such_text in f"{r['ra']:.4f}"
                    or such_text in f"{r['dec']:.4f}"]

        # Spaltensortierung (Klick auf den Spaltenkopf)
        if self._sort_spalte in _SORT_SCHLUESSEL:
            rows = sorted(rows, key=_SORT_SCHLUESSEL[self._sort_spalte],
                          reverse=not self._sort_aufsteigend)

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
            score, _komponenten = bewerte(row)
            # Scandatum: erste_sichtung als "YYYY-MM-DD HH:MM:SS" -> Datum
            scandatum = (row["erste_sichtung"] or "")[:10] or "-"
            self.baum.insert("", "end", iid=str(row["id"]), values=(
                row["obj_id"], f"{row['ra']:.4f}", f"{row['dec']:.4f}",
                f"{mag:.2f}" if mag is not None else "-",
                typ, row["grund"] or "", row["mensch_status"] or "offen",
                geprueft, f"{score:.0f}", scandatum))
            self._kandidaten_map[str(row["id"])] = row

        # Auswahl wiederherstellen, soweit die IDs noch in der Liste sind
        for iid in auswahl_vorher:
            if iid in self._kandidaten_map:
                self.baum.selection_add(iid)

    def _bei_auswahl(self, _event=None):
        auswahl = self.baum.selection()
        if not auswahl:
            return
        row = self._kandidaten_map.get(auswahl[0])
        if row is None:
            return
        self.ausgewaehlter_kandidat = row
        self._detail_anzeigen(row)

    def _detail_wrapper_anpassen(self, event):
        """Koppelt den Textumbruch der Detail-Labels an die aktuelle Breite
        des Detailbereichs (feste wraplength waere bei Resize falsch)."""
        var = getattr(self, "var_ergebnis", None)
        tns = getattr(self, "tns_ergebnis", None)
        if var is None or tns is None:
            return  # Configure vor Fertigstellung des Tabs
        breite = max(200, event.width - 28)  # padx 14 beidseitig
        if breite == self._detail_letzte_wrapbreite:
            return
        self._detail_letzte_wrapbreite = breite
        var.configure(wraplength=breite)
        tns.configure(wraplength=breite)

    def _detail_anzeigen(self, row):
        def _fmt(wert, stellen=2):
            """Formatiert optionale Float-Werte, '-' bei None."""
            return f"{wert:.{stellen}f}" if wert is not None else "-"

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
                f"Mag g/r/i: {_fmt(row['mag_g'])} / {_fmt(row['mag_r'])} / {_fmt(row['mag_i'])}\n"
                f"Farben:   g-r={_fmt(row['farb_gr'])}  r-i={_fmt(row['farb_ri'])}\n"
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
        score, komponenten = bewerte(row)
        extras.append(f"Evidenz-Score: {score:.0f}/100 (Definition v{EVIDENZ_VERSION})")
        if komponenten:
            extras.append("  " + "; ".join(
                f"{k['name']} {k['punkte']:+.0f} ({k['begruendung']})"
                for k in komponenten))
        if "n_filter" in row.keys() and row["n_filter"]:
            extras.append(f"PS1-Filter mit Detektionen: {row['n_filter']}")
        if "ps1_infoflag" in row.keys() and row["ps1_infoflag"] is not None:
            extras.append(f"PS1 objInfoFlag: {int(row['ps1_infoflag'])}")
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
            # Reihenfolge wichtig: erst Label auf neues Image umkonfigurieren,
            # dann alte Referenz freigeben. Bei umgekehrter Reihenfolge wird
            # der alte CTkImage garbage-collected, waehrend das Label noch
            # darauf zeigt -> TclError: image "pyimageN" doesn't exist.
            # Context-Manager stellt sicher, dass der File-Handle sofort
            # geschlossen wird (img.copy() loest die Lazy-Load-Abhaengigkeit).
            with Image.open(pfad) as img:
                neu = ctk.CTkImage(
                    light_image=img.copy(), size=(220, 220))
            self.cutout_label.configure(image=neu, text="")
            self._cutout_ref = neu
        else:
            self.cutout_label.configure(image=None, text="Kein Cutout vorhanden")
            self._cutout_ref = None

        for btn in (self.cutout_button, self.var_button, self.lightcurve_button,
                    self.spektrum_button, self.btn_interessant,
                    self.btn_verwerfen, self.btn_offen, self.btn_notiz,
                    self.btn_protokoll,
                    self.online_button, self.tns_button,
                    self.link_simbad, self.link_ned, self.link_legacy,
                    self.link_aladin):
            btn.configure(state="normal")
        self.var_ergebnis.configure(text="")
        self.tns_ergebnis.configure(text="")

        # Gecachte Online-Info anzeigen
        self._online_text_zeigen(
            row["online_info"] or "(noch keine Online-Info abgerufen)")

        # TNS-Ergebnis anzeigen
        if row["tns_geprueft"]:
            if row["tns_name"]:
                self.tns_ergebnis.configure(
                    text=f"TNS: {row['tns_name']} bekannt",
                    text_color=FARBE_WARNUNG)
            else:
                self.tns_ergebnis.configure(text="TNS: kein Treffer", text_color=FARBE_GRAU)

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
        self._kandidaten_laden()  # stellt die Auswahl selbst wieder her

    def _protokoll_dialog(self):
        """Review-Protokoll: Checkliste, Zweitpruefung, Verlauf und Kappa."""
        import math
        from .review import CHECKLISTE, checkliste_parsen, cohens_kappa

        row = self.ausgewaehlter_kandidat
        if row is None:
            return
        frisch = self.db.kandidat_nach_id(row["id"])
        if frisch is not None:
            row = frisch

        dlg = ctk.CTkToplevel(self)
        dlg.title(f"Review-Protokoll: {row['obj_id']}")
        dlg.geometry("540x620")
        dlg.transient(self)
        dlg.grab_set()

        ctk.CTkLabel(dlg, text="Pruef-Checkliste",
                     font=ctk.CTkFont(size=14, weight="bold")).pack(
            anchor="w", padx=16, pady=(12, 4))
        gehakt = checkliste_parsen(
            row["checkliste"] if "checkliste" in row.keys() else "")
        checklist_vars = {}
        for cid, text in CHECKLISTE:
            var = ctk.BooleanVar(value=cid in gehakt)
            checklist_vars[cid] = var
            ctk.CTkCheckBox(dlg, text=text, variable=var).pack(
                anchor="w", padx=20, pady=1)

        def checkliste_speichern():
            self.db.checkliste_setzen(
                row["id"], [cid for cid, v in checklist_vars.items() if v.get()])
            verlauf_laden()

        ctk.CTkButton(dlg, text="Checkliste speichern",
                      command=checkliste_speichern).pack(anchor="w", padx=16, pady=6)

        # Zweitpruefung
        ctk.CTkLabel(dlg, text="Zweitpruefung (unabhaengiger Reviewer)",
                     font=ctk.CTkFont(size=14, weight="bold")).pack(
            anchor="w", padx=16, pady=(10, 4))
        zweit_frame = ctk.CTkFrame(dlg, fg_color="transparent")
        zweit_frame.pack(anchor="w", padx=16, fill="x")
        status_var = ctk.StringVar(
            value=row["zweit_status"] if row["zweit_status"] else "interessant")
        ctk.CTkOptionMenu(zweit_frame, width=120,
                          values=["interessant", "verworfen", "offen"],
                          variable=status_var).pack(side="left", padx=(0, 6))
        entry_pruefer = ctk.CTkEntry(zweit_frame, width=160,
                                     placeholder_text="Name Zweitpruefer")
        entry_pruefer.pack(side="left", padx=6)
        if row["zweit_pruefer"]:
            entry_pruefer.insert(0, row["zweit_pruefer"])

        def zweit_speichern():
            self.db.zweit_review_setzen(
                row["id"], status_var.get(), entry_pruefer.get().strip())
            verlauf_laden()

        ctk.CTkButton(zweit_frame, text="Speichern",
                      command=zweit_speichern).pack(side="left", padx=6)

        # Verlauf (Audit-Trail) und Gesamt-Kappa
        ctk.CTkLabel(dlg, text="Verlauf (Audit-Trail)",
                     font=ctk.CTkFont(size=14, weight="bold")).pack(
            anchor="w", padx=16, pady=(10, 4))
        verlauf_box = ctk.CTkTextbox(dlg, height=150, wrap="word")
        verlauf_box.pack(padx=16, fill="both", expand=False)
        kappa_label = ctk.CTkLabel(dlg, text="", wraplength=500,
                                   justify="left", text_color=FARBE_GRAU)
        kappa_label.pack(anchor="w", padx=16, pady=8)

        def verlauf_laden():
            eintraege = self.db.review_log_eintraege(row["id"])
            verlauf_box.configure(state="normal")
            verlauf_box.delete("1.0", "end")
            for e in eintraege:
                verlauf_box.insert(
                    "end",
                    f"{e['zeitpunkt']}  {e['aktion']:12s} "
                    f"{e['pruefer'] or '-':14s} "
                    f"{e['status_vorher'] or '-'} -> {e['status_nachher'] or '-'}"
                    f"{('  | ' + e['notiz']) if e['notiz'] else ''}\n")
            verlauf_box.configure(state="disabled")
            paare = self.db.zweit_vergleiche()
            kappa = cohens_kappa(paare)
            if math.isfinite(kappa):
                kappa_label.configure(
                    text=f"Cohen's Kappa ueber alle Zweitpruefungen: "
                         f"{kappa:.2f} (n={len(paare)})")
            else:
                kappa_label.configure(
                    text=f"Cohen's Kappa: noch nicht auswertbar (n={len(paare)})")

        verlauf_laden()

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

        def job():
            crawler = Crawler(self.config)
            try:
                return crawler.pruefe_variabilitaet(row["id"])
            finally:
                crawler.db.close()

        self._starte_hintergrundjob(job, "var_fertig", context=row["id"])

    def _lichtkurve_plotten(self):
        row = self.ausgewaehlter_kandidat
        if row is None:
            return
        # Zieldatei im GUI-Thread waehlen (Tk-Dialoge duerfen nicht aus
        # Worker-Threads aufgerufen werden).
        pfad = filedialog.asksaveasfilename(
            defaultextension=".png",
            filetypes=[("PNG", "*.png")],
            initialfile=f"spica_lichtkurve_{row['obj_id']}.png")
        if not pfad:
            return
        self.lightcurve_button.configure(state="disabled", text="Lade...")

        def job():
            try:
                import matplotlib
                matplotlib.use("Agg")
                import matplotlib.pyplot as plt
                import numpy as np
                import astropy.units as u
                from astropy.coordinates import SkyCoord
                from .catalogs.panstarrs import PanstarrsKatalog, FILTER_ID_BAND, flux_zu_mag
                from .catalogs.common import spalte_als_floats
            except ImportError:
                self.log_queue.put(("log", "matplotlib nicht verfuegbar."))
                return False

            crawler = Crawler(self.config)
            try:
                coord = SkyCoord(ra=row["ra"] * u.deg, dec=row["dec"] * u.deg, frame="icrs")
                det = crawler.panstarrs.detektionen_fuer_obj(row["obj_id"], coord)
                if det is None or len(det) == 0:
                    self.log_queue.put(("log", "Keine Detektionen fuer Lichtkurve gefunden."))
                    return False

                filter_id = spalte_als_floats(det["filterID"]).astype(int)
                obs_time = spalte_als_floats(det["obsTime"])
                flux = spalte_als_floats(det["psfFlux"])
                mag = flux_zu_mag(flux)

                fig, ax = plt.subplots(figsize=(8, 5), dpi=100)
                pf = theme.plot_farben()
                fig.patch.set_facecolor(pf["figur"])
                ax.set_facecolor(pf["achsen"])

                for fid, band in FILTER_ID_BAND.items():
                    maske = (filter_id == fid) & np.isfinite(mag) & np.isfinite(obs_time)
                    if maske.sum() == 0:
                        continue
                    t = obs_time[maske]
                    m = mag[maske]
                    t_rel = t - t.min()
                    ax.plot(t_rel, m, "o", color=theme.bandfarbe(band),
                            label=f"{band} (n={maske.sum()})", markersize=4, alpha=0.8)

                ax.invert_yaxis()
                ax.set_xlabel("Zeit seit erster Beobachtung [Tage]", color=pf["schrift"])
                ax.set_ylabel("Magnitude (AB)", color=pf["schrift"])
                ax.set_title(f"Lichtkurve: {row['obj_id']}", color=pf["schrift"])
                ax.tick_params(colors=pf["schrift"])
                ax.legend(facecolor=pf["legende"], labelcolor=pf["schrift"])
                for spine in ax.spines.values():
                    spine.set_color(pf["spines"])

                fig.savefig(pfad, facecolor=fig.get_facecolor())
                self.log_queue.put(("log", f"Lichtkurve gespeichert: {pfad}"))
                plt.close(fig)
                return True
            finally:
                crawler.db.close()

        self._starte_hintergrundjob(job, "lightcurve_fertig", context=row["id"])

    def _sdss_spektrum_zeigen(self):
        row = self.ausgewaehlter_kandidat
        if row is None:
            return
        # Zieldatei im GUI-Thread waehlen (Tk-Dialoge duerfen nicht aus
        # Worker-Threads aufgerufen werden).
        pfad = filedialog.asksaveasfilename(
            defaultextension=".png",
            filetypes=[("PNG", "*.png")],
            initialfile=f"spica_spektrum_{row['obj_id']}.png")
        if not pfad:
            return
        self.spektrum_button.configure(state="disabled", text="Lade...")

        def job():
            try:
                import matplotlib
                matplotlib.use("Agg")
                import matplotlib.pyplot as plt
                import numpy as np
                import astropy.units as u
                from astropy.coordinates import SkyCoord
                from .catalogs.sdss import SdssKatalog
            except ImportError:
                self.log_queue.put(("log", "matplotlib nicht verfuegbar."))
                return False

            crawler = Crawler(self.config)
            try:
                coord = SkyCoord(ra=row["ra"] * u.deg, dec=row["dec"] * u.deg,
                                 frame="icrs")
                ergebnis = crawler.sdss.spektrum_abfragen(coord)
                if ergebnis is None:
                    self.log_queue.put(("log", "Kein SDSS-Spektrum verfuegbar."))
                    return False

                wellenlaenge, flux, modell = ergebnis
                fig, ax = plt.subplots(figsize=(10, 5), dpi=100)
                pf = theme.plot_farben()
                fig.patch.set_facecolor(pf["figur"])
                ax.set_facecolor(pf["achsen"])

                ax.plot(wellenlaenge, flux, color=pf["daten"], linewidth=0.5,
                        label="Flux")
                if modell is not None:
                    ax.plot(wellenlaenge, modell, color=pf["modell"],
                            linewidth=1.0, label="Modell", alpha=0.8)

                ax.set_xlabel("Wellenlaenge [Angstrom]", color=pf["schrift"])
                ax.set_ylabel("Flux [10$^{-17}$ erg/s/cm$^2$/A]", color=pf["schrift"])
                ax.set_title(f"SDSS Spektrum: {row['obj_id']}", color=pf["schrift"])
                ax.tick_params(colors=pf["schrift"])
                ax.legend(facecolor=pf["legende"], labelcolor=pf["schrift"])
                for spine in ax.spines.values():
                    spine.set_color(pf["spines"])

                fig.savefig(pfad, facecolor=fig.get_facecolor())
                self.log_queue.put(("log", f"Spektrum gespeichert: {pfad}"))
                plt.close(fig)
                return True
            finally:
                crawler.db.close()

        self._starte_hintergrundjob(job, "spektrum_fertig", context=row["id"])

    def _cutout_download(self):
        row = self.ausgewaehlter_kandidat
        if row is None:
            return
        self.cutout_button.configure(state="disabled", text="Laedt...")

        def job():
            crawler = Crawler(self.config)
            try:
                ziel = crawler.cutouts.ziel_pfad_fuer(row["pixel_id"], row["obj_id"])
                ok = crawler.cutouts.lade_farb_cutout(row["ra"], row["dec"], ziel)
                if ok:
                    crawler.db.setze_cutout_pfad(row["id"], str(ziel))
                return ok
            finally:
                crawler.db.close()

        self._starte_hintergrundjob(job, "cutout_fertig", context=row["id"])

    # ------------------------------------------------- Online-Info / TNS / Links

    def _online_info_abrufen(self):
        row = self.ausgewaehlter_kandidat
        if row is None:
            return
        self.online_button.configure(state="disabled", text="Lade...")
        self._online_text_zeigen("Frage SIMBAD, NED und Gaia ab...")

        self._starte_hintergrundjob(
            lambda: online_info_abfragen(self.config, row["ra"], row["dec"]),
            "online_fertig", context=row["id"])

    def _tns_pruefen(self):
        row = self.ausgewaehlter_kandidat
        if row is None:
            return
        self.tns_button.configure(state="disabled", text="Pruefe...")
        self.tns_ergebnis.configure(text="Frage TNS ab...")

        self._starte_hintergrundjob(
            lambda: tns_pruefen(self.config, row["ra"], row["dec"]),
            "tns_fertig", context=row["id"])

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
        dlg.geometry("420x320")
        dlg.transient(self)
        dlg.grab_set()

        # Letzte Auswahl aus dem Fensterzustand vorbelegen
        vorgaben = lade_fensterzustand(self.config).get("export", {})

        ctk.CTkLabel(dlg, text="Format:", anchor="w").grid(
            row=0, column=0, sticky="w", padx=20, pady=(18, 6))
        option_format = ctk.CTkOptionMenu(
            dlg, values=["CSV", "HTML", "XML"], width=160)
        option_format.set(vorgaben.get("format", "CSV"))
        option_format.grid(row=0, column=1, sticky="w", padx=20, pady=(18, 6))

        ctk.CTkLabel(dlg, text="Umfang:", anchor="w").grid(
            row=1, column=0, sticky="w", padx=20, pady=6)
        option_umfang = ctk.CTkOptionMenu(
            dlg, values=["Alle Kandidaten (inkl. verworfene)", "Nur aktive"],
            width=240)
        option_umfang.set(vorgaben.get(
            "umfang", "Alle Kandidaten (inkl. verworfene)"))
        option_umfang.grid(row=1, column=1, sticky="w", padx=20, pady=6)

        check_kachel = ctk.CTkCheckBox(
            dlg, text="Pro Kachel aufteilen (eine Datei je Kachel,\n"
                      "plus index.csv als Uebersicht)")
        if vorgaben.get("pro_kachel"):
            check_kachel.select()
        check_kachel.grid(row=2, column=0, columnspan=2, sticky="w",
                          padx=20, pady=6)

        ctk.CTkLabel(
            dlg, text="Alle Formate enthalten dieselbe umfassende\n"
                      "Spaltenmenge (Positionen, Helligkeiten, Flags,\n"
                      "Review-Status, Eigenbewegung, TNS u. a.).\n"
                      "Der Export laeuft im Hintergrund.",
            text_color=FARBE_GRAU, justify="left", anchor="w").grid(
            row=3, column=0, columnspan=2, sticky="w", padx=20, pady=6)

        def ausfuehren():
            _fensterzustand_aktualisieren(self.config, export={
                "format": option_format.get(),
                "umfang": option_umfang.get(),
                "pro_kachel": bool(check_kachel.get()),
            })
            self._export_ausfuehren(
                option_format.get(), option_umfang.get(), dlg,
                pro_kachel=bool(check_kachel.get()))

        btn_frame = ctk.CTkFrame(dlg, fg_color="transparent")
        btn_frame.grid(row=4, column=0, columnspan=2, pady=16)
        ctk.CTkButton(btn_frame, text="Exportieren…",
                      command=ausfuehren).grid(row=0, column=0, padx=8)
        ctk.CTkButton(btn_frame, text="Abbrechen",
                      command=dlg.destroy).grid(row=0, column=1, padx=8)

    def _export_ausfuehren(self, format_name: str, umfang: str, dlg,
                           pro_kachel: bool = False):
        """Startet den Export als Hintergrundjob (GUI bleibt bedienbar).

        Die Dateidialoge laufen hier im GUI-Thread; der Job oeffnet seine
        eigene DB-Verbindung (SQLite-Verbindungen sind thread-gebunden) und
        meldet sich ueber die Queue-Nachricht "export_fertig" zurueck.
        """
        fmt = format_name.lower()
        nur_aktive = umfang.startswith("Nur")

        if pro_kachel:
            ziel = filedialog.askdirectory(
                title="Zielordner fuer Kachel-Dateien waehlen")
        else:
            ext = {"csv": ".csv", "html": ".html", "xml": ".xml"}[fmt]
            ziel = filedialog.asksaveasfilename(
                defaultextension=ext,
                filetypes=[(format_name, f"*{ext}")],
                initialfile=f"spica_kandidaten{ext}")
        if not ziel:
            return
        dlg.destroy()

        self._log_append(f"Export ({format_name}) gestartet ...")

        def job():
            db = Datenbank(self.config.datenbank_pfad)
            try:
                rows = db.alle_kandidaten(nur_aktive=nur_aktive)
                if not rows:
                    return {"leer": True}
                if pro_kachel:
                    dateien = export_pro_kachel(rows, ziel, fmt)
                    return {"n": len(rows), "dateien": len(dateien) - 1,
                            "ziel": str(ziel)}
                funktion = {"csv": export_csv, "html": export_html,
                            "xml": export_xml}[fmt]
                funktion(rows, ziel)
                return {"n": len(rows), "dateien": 1, "ziel": str(ziel)}
            finally:
                db.close()

        self._starte_hintergrundjob(
            job, "export_fertig",
            context={"format": format_name, "pro_kachel": pro_kachel})

    def _msg_export_fertig(self, wert):
        context, status, ergebnis = wert
        if status == "fehler":
            self._log_append(f"Export fehlgeschlagen: {ergebnis}")
            return
        if ergebnis.get("leer"):
            self._log_append("Export: keine Kandidaten vorhanden.")
            return
        if context.get("pro_kachel"):
            self._log_append(
                f"Export ({context['format']}, pro Kachel): {ergebnis['n']} "
                f"Kandidaten in {ergebnis['dateien']} Dateien -> {ergebnis['ziel']}")
        else:
            self._log_append(
                f"Export ({context['format']}): {ergebnis['n']} Kandidaten "
                f"-> {ergebnis['ziel']}")

    def _followup_export(self):
        """Follow-up-Paket als Hintergrundjob erzeugen (Zielordner-Dialog)."""
        ziel = filedialog.askdirectory(
            title="Zielordner fuer das Follow-up-Paket waehlen")
        if not ziel:
            return

        def job():
            db = Datenbank(self.config.datenbank_pfad)
            try:
                return followup_paket(db, self.config, ziel)
            finally:
                db.close()

        self._log_append("Follow-up-Paket wird erzeugt ...")
        self._starte_hintergrundjob(job, "followup_fertig",
                                    context={"ziel": ziel})

    def _msg_followup_fertig(self, wert):
        context, status, ergebnis = wert
        if status == "fehler":
            self._log_append(f"Follow-up-Paket fehlgeschlagen: {ergebnis}")
            return
        self._log_append(
            f"Follow-up-Paket: {ergebnis['n']} Kandidaten "
            f"({ergebnis['observatorium']}) -> {ergebnis['ordner']}")

    def _farb_diagramm_zeigen(self):
        # Zieldatei im GUI-Thread waehlen (Tk-Dialoge duerfen nicht aus
        # Worker-Threads aufgerufen werden).
        pfad = filedialog.asksaveasfilename(
            defaultextension=".png",
            filetypes=[("PNG", "*.png")],
            initialfile="spica_farb_diagramm.png")
        if not pfad:
            return

        self._log_append("Farb-Diagramm wird erstellt ...")

        def job():
            db = Datenbank(self.config.datenbank_pfad)
            try:
                rows = db.alle_kandidaten(nur_aktive=True)
            finally:
                db.close()
            if not rows:
                return {"leer": True}

            try:
                import matplotlib
                matplotlib.use("Agg")
                import matplotlib.pyplot as plt
            except ImportError:
                return {"fehler": "matplotlib nicht verfuegbar."}

            # Nur Paare verwenden, bei denen beide Werte vorhanden sind
            paare = [(r["farb_gr"], r["farb_ri"], r["mensch_status"])
                     for r in rows
                     if r["farb_gr"] is not None and r["farb_ri"] is not None]
            if not paare:
                return {"fehler": "Keine Farbdaten fuer Diagramm verfuegbar."}

            fig, ax = plt.subplots(figsize=(6, 5), dpi=100)
            pf = theme.plot_farben()
            fig.patch.set_facecolor(pf["figur"])
            ax.set_facecolor(pf["achsen"])

            for status, color, label in [
                ("offen", pf["offen"], "offen"),
                ("interessant", theme.farbe_aufloesen(FARBE_WARNUNG), "interessant"),
                ("verworfen", theme.farbe_aufloesen(FARBE_FEHLER), "verworfen"),
            ]:
                xs = [p[0] for p in paare if p[2] == status]
                ys = [p[1] for p in paare if p[2] == status]
                if xs:
                    ax.scatter(xs, ys, c=color, label=label, alpha=0.7, s=20)

            # Stellares Fenster markieren
            cfg = self.config
            ax.axvline(cfg.farbe_gr_min, color=pf["spines"], linestyle="--", alpha=0.5)
            ax.axvline(cfg.farbe_gr_max, color=pf["spines"], linestyle="--", alpha=0.5)
            ax.axhline(cfg.farbe_ri_min, color=pf["spines"], linestyle="--", alpha=0.5)
            ax.axhline(cfg.farbe_ri_max, color=pf["spines"], linestyle="--", alpha=0.5)

            ax.set_xlabel("g - r", color=pf["schrift"])
            ax.set_ylabel("r - i", color=pf["schrift"])
            ax.set_title("Farb-Farb-Diagramm", color=pf["schrift"])
            ax.tick_params(colors=pf["schrift"])
            ax.legend(facecolor=pf["legende"], labelcolor=pf["schrift"])
            for spine in ax.spines.values():
                spine.set_color(pf["spines"])

            fig.savefig(pfad, facecolor=fig.get_facecolor())
            plt.close(fig)
            return {"pfad": pfad, "n": len(paare)}

        self._starte_hintergrundjob(job, "farb_diagramm_fertig")

    def _msg_farb_diagramm_fertig(self, wert):
        _context, status, ergebnis = wert
        if status == "fehler":
            self._log_append(f"Farb-Diagramm fehlgeschlagen: {ergebnis}")
            return
        if ergebnis.get("leer"):
            self._log_append("Farb-Diagramm: keine Kandidaten vorhanden.")
            return
        if ergebnis.get("fehler"):
            self._log_append(f"Farb-Diagramm: {ergebnis['fehler']}")
            return
        self._log_append(
            f"Farb-Diagramm gespeichert: {ergebnis['pfad']} "
            f"({ergebnis['n']} Datenpunkte)")

    # ------------------------------------------------------------ Worker

    def _starte_worker(self, arbeitsfunktion, fertig_callback=None):
        """Startet eine Crawler-Aktion im Hintergrund-Thread."""
        self.stop_event.clear()
        self._worker_fertig_callback = fertig_callback

        def run():
            crawler = None
            handler = QueueHandler(self.log_queue)
            handler.setFormatter(logging.Formatter(
                "%(asctime)s %(levelname)s %(message)s", "%H:%M:%S"))
            logger = logging.getLogger("spica")
            logger.addHandler(handler)
            try:
                # Crawler im Worker-Thread erzeugen (SQLite-Verbindungen
                # sind thread-gebunden). Kann fehlschlagen (z.B. DB nicht
                # erreichbar) - muss innerhalb try stehen, damit "fertig"
                # trotzdem in die Queue kommt.
                crawler = Crawler(self.config)
                arbeitsfunktion(crawler)
            except Exception as e:
                self.log_queue.put(("log", f"FEHLER: {e}"))
            finally:
                logger.removeHandler(handler)
                if crawler is not None:
                    try:
                        crawler.db.close()
                    except Exception:
                        pass
                self.log_queue.put(("fertig", None))

        self.worker = threading.Thread(target=run, daemon=True)
        self.worker.start()

    def _starte_hintergrundjob(self, arbeitsfunktion, fertig_art: str, context=None):
        """Startet `arbeitsfunktion` im Daemon-Thread (einheitliches Protokoll).

        Rueckmeldung in der Queue:
        - Erfolg: (fertig_art, (context, "ok", ergebnis))
        - Fehler: (fertig_art, (context, "fehler", beschreibung)), zusaetzlich
          eine ("log", ...)-Nachricht mit der Fehlerbeschreibung.
        Gibt den Thread zurueck (fuer Tests / optionales Joinen).
        """
        def run():
            try:
                ergebnis = arbeitsfunktion()
            except Exception as e:
                beschreibung = f"{type(e).__name__}: {e}"
                self.log_queue.put(
                    ("log", f"{fertig_art} fehlgeschlagen: {beschreibung}"))
                self.log_queue.put((fertig_art, (context, "fehler", beschreibung)))
            else:
                self.log_queue.put((fertig_art, (context, "ok", ergebnis)))

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        return thread

    def _queue_dispatch(self) -> dict:
        """Bildet Queue-Nachrichtentyp -> Handler-Methode ab."""
        return {
            "log": self._msg_log,
            "fertig": self._msg_fertig,
            "cutout_fertig": self._msg_cutout_fertig,
            "var_fertig": self._msg_var_fertig,
            "online_fertig": self._msg_online_fertig,
            "tns_fertig": self._msg_tns_fertig,
            "lightcurve_fertig": self._msg_lightcurve_fertig,
            "spektrum_fertig": self._msg_spektrum_fertig,
            "update_fertig": self._msg_update_fertig,
            "update_fortschritt": self._msg_update_fortschritt,
            "update_download_fertig": self._msg_update_download_fertig,
            "update_backup_fertig": self._msg_update_backup_fertig,
            "db_restore_backup_fertig": self._msg_db_restore_backup_fertig,
            "backup_fertig": self._msg_backup_fertig,
            "export_fertig": self._msg_export_fertig,
            "followup_fertig": self._msg_followup_fertig,
            "farb_diagramm_fertig": self._msg_farb_diagramm_fertig,
        }

    def _queue_polling(self):
        """Holt Queue-Nachrichten ab und dispatcht sie an die Handler.

        Eine Ausnahme in einem Handler wird geloggt und stoppt das Polling
        nicht (frueher starb die Queue-Verarbeitung dabei still, weil das
        abschliessende after() uebersprungen wurde).
        """
        dispatch = self._queue_dispatch()
        while True:
            try:
                art, wert = self.log_queue.get_nowait()
            except queue.Empty:
                break
            handler = dispatch.get(art)
            if handler is None:
                log.warning("Unbekannte Queue-Nachricht ignoriert: %r", art)
                continue
            try:
                handler(wert)
            except Exception:
                log.exception("Fehler beim Verarbeiten der Queue-Nachricht %r", art)
        # Nicht mehr reschedulen wenn das Fenster zerstoert wurde
        if not self.winfo_exists():
            return
        try:
            self.after(POLL_INTERVALL_MS, self._queue_polling)
        except Exception:
            pass  # Fenster wurde zwischen Check und after() zerstoert

    # --- Queue-Handler (laufen im GUI-Thread) ---------------------------------

    def _msg_log(self, wert):
        self._log_append(wert)

    def _msg_fertig(self, _wert):
        self._setze_scan_aktiv(False)
        self._aktualisiere_dashboard()
        if self._aktive_tab == "kandidaten":
            self._kandidaten_laden()
        callback = self._worker_fertig_callback
        self._worker_fertig_callback = None  # nach Aufruf clearen (Doppeltakt-Schutz)
        if callback:
            callback()

    def _msg_cutout_fertig(self, wert):
        kandidat_id, status, ok = wert
        self.cutout_button.configure(state="normal", text="Cutout herunterladen")
        if status != "ok":
            ok = False
        # Nur aktualisieren wenn der geprüfte Kandidat noch selektiert ist
        if (ok and self.ausgewaehlter_kandidat is not None
                and self.ausgewaehlter_kandidat["id"] == kandidat_id):
            frisch = self.db.kandidat_nach_id(kandidat_id)
            if frisch is not None:
                self.ausgewaehlter_kandidat = frisch
                self._detail_anzeigen(frisch)
        elif not ok:
            self._log_append("Cutout-Download fehlgeschlagen.")

    def _msg_var_fertig(self, wert):
        kandidat_id, status, ergebnis = wert
        self.var_button.configure(state="normal", text="Variabilitaet pruefen")
        # UI nur aktualisieren wenn der geprüfte Kandidat noch selektiert ist
        # (Race-Condition-Schutz)
        wenn_selektiert = (self.ausgewaehlter_kandidat is not None
                           and self.ausgewaehlter_kandidat["id"] == kandidat_id)
        if status == "fehler":
            if wenn_selektiert:
                self.var_ergebnis.configure(text=f"Fehler: {ergebnis}")
            return
        if not wenn_selektiert:
            return  # Ergebnis wird nicht angezeigt, Kandidat nicht mehr selektiert
        baender = ergebnis.get("baender", {})
        details = "  ".join(
            f"{b}: n={d['n']} std={d['std']:.2f}"
            for b, d in baender.items())
        urteil = ("VARIABEL" if ergebnis.get("variabel")
                  else "nicht variabel")
        ergebnis_text = (
            f"{urteil} (max std={ergebnis.get('max_std', 0):.2f} mag)\n"
            f"Epochen: {ergebnis.get('n_epochen', 0)}, "
            f"Zeitraum: {ergebnis.get('zeitraum_tage', 0):.0f} d\n{details}")
        frisch = self.db.kandidat_nach_id(kandidat_id)
        if frisch is not None:
            self.ausgewaehlter_kandidat = frisch
            self._detail_anzeigen(frisch)
        self.var_ergebnis.configure(text=ergebnis_text)

    def _online_text_zeigen(self, text: str):
        """Schreibt Text in die Online-Info-Box (danach wieder read-only)."""
        self.online_text.configure(state="normal")
        self.online_text.delete("1.0", "end")
        self.online_text.insert("1.0", text)
        self.online_text.configure(state="disabled")

    def _msg_online_fertig(self, wert):
        kandidat_id, status, ergebnis = wert
        self.online_button.configure(state="normal", text="Online-Info abrufen")
        # UI nur aktualisieren wenn der geprüfte Kandidat noch selektiert ist
        # (Race-Condition-Schutz)
        wenn_selektiert = (self.ausgewaehlter_kandidat is not None
                           and self.ausgewaehlter_kandidat["id"] == kandidat_id)
        if status == "fehler":
            if wenn_selektiert:
                self._online_text_zeigen(f"Fehler: {ergebnis}")
            return
        # DB-Update immer (Datenpersistenz, unabhaengig von der Auswahl)
        self.db.online_info_setzen(
            kandidat_id, ergebnis["text"],
            pm_ra=ergebnis.get("pm_ra"),
            pm_dec=ergebnis.get("pm_dec"))
        if not wenn_selektiert:
            return  # UI nicht aktualisieren, Kandidat nicht mehr selektiert
        self._online_text_zeigen(ergebnis["text"])
        frisch = self.db.kandidat_nach_id(kandidat_id)
        if frisch is not None:
            self.ausgewaehlter_kandidat = frisch

    def _msg_tns_fertig(self, wert):
        kandidat_id, status, ergebnis = wert
        self.tns_button.configure(state="normal", text="TNS pruefen")
        if status == "fehler":
            # Nicht als "geprueft" verbuchen - ein spaeterer Versuch darf
            # wieder laufen, statt ein Fehlschlag als "kein Treffer" zu gelten.
            # UI nur aktualisieren wenn der Kandidat noch selektiert ist.
            if (self.ausgewaehlter_kandidat is not None
                    and self.ausgewaehlter_kandidat["id"] == kandidat_id):
                self.tns_ergebnis.configure(text="TNS: Abfrage fehlgeschlagen",
                                            text_color=FARBE_FEHLER)
            return
        name, gefunden = ergebnis
        self.db.tns_setzen(kandidat_id, name if gefunden else "")
        # UI nur aktualisieren wenn der geprüfte Kandidat noch selektiert ist
        # (Race-Condition-Schutz, wie in _msg_var_fertig/_msg_online_fertig)
        if (self.ausgewaehlter_kandidat is not None
                and self.ausgewaehlter_kandidat["id"] == kandidat_id):
            if gefunden:
                self.tns_ergebnis.configure(
                    text=f"TNS: {name} bekannt", text_color=FARBE_WARNUNG)
            else:
                self.tns_ergebnis.configure(
                    text="TNS: kein Treffer", text_color=FARBE_GRAU)

    def _msg_lightcurve_fertig(self, _wert):
        self.lightcurve_button.configure(state="normal", text="Lichtkurve plotten")

    def _msg_spektrum_fertig(self, _wert):
        self.spektrum_button.configure(state="normal", text="SDSS Spektrum")

    def _msg_update_fertig(self, wert):
        _context, status, ergebnis = wert
        if status == "fehler":
            self.dashboard_status.configure(
                text=f"Update-Pruefung fehlgeschlagen: {ergebnis}",
                text_color=FARBE_FEHLER)
            return
        text = update_hinweis_text(ergebnis)
        if ergebnis["update_verfuegbar"]:
            self.dashboard_status.configure(
                text=text, text_color=FARBE_WARNUNG)
            self._log_append(f"UPDATE VERFUEGBAR: {ergebnis['neueste']}")
            # Auto-Update-Dialog nur in der installierten App
            # und wenn ein Setup-Asset mit Download-Link vorliegt
            if (self.config.update_auto_install_aktiv
                    and getattr(sys, "frozen", False)
                    and ergebnis.get("asset_url")):
                self._update_dialog_oeffnen(ergebnis)
        else:
            self.dashboard_status.configure(
                text=text, text_color=FARBE_GRAU)

    def _msg_update_fortschritt(self, wert):
        geladen, gesamt = wert
        if (self._update_dlg is not None
                and self._update_dlg.winfo_exists()
                and hasattr(self, "_update_fortschritt")
                and self._update_fortschritt.winfo_exists()):
            anteil = geladen / gesamt if gesamt else 0.0
            self._update_fortschritt.set(min(1.0, anteil))
            self._update_status.configure(
                text=f"{geladen / 1e6:.1f} / {gesamt / 1e6:.0f} MB",
                text_color=FARBE_GRAU)

    def _msg_update_download_fertig(self, wert):
        _context, status, res = wert
        if status == "fehler":
            res = {"erfolg": False, "fehler": res}
        self._update_download_auswerten(res)

    def _msg_backup_fertig(self, wert):
        _context, status, pfad = wert
        if status == "fehler":
            self.dashboard_status.configure(
                text=f"Backup fehlgeschlagen: {pfad}", text_color=FARBE_FEHLER)
        elif pfad:
            self.dashboard_status.configure(
                text=f"Backup erstellt: {pfad.name}", text_color=FARBE_GRAU)
            self._log_append(f"Backup: {pfad}")
        else:
            self.dashboard_status.configure(
                text="Backup fehlgeschlagen.", text_color=FARBE_FEHLER)

    def _callback_exception_behandeln(self, exc, val, tb):
        """Tk-Callback-Exceptions behandeln, ohne die App zu beenden.

        tkinters Default-Handler gibt die Exception aus; bei einem
        RecursionError scheitert bereits die Ausgabe am erschöpften Stack
        und die App haengt. Wir loggen kurz und fahren fort.
        """
        import traceback
        if isinstance(val, RecursionError):
            try:
                log.error("RecursionError im Tk-Callback abgefangen: %s", val)
                self._log_append(
                    "Interner GUI-Fehler (RecursionError) abgefangen - "
                    "Details im Logfile. Die Aktion wurde uebersprungen.")
            except Exception:
                pass
            return
        traceback.print_exception(exc, val, tb)

    # ------------------------------------------------------------- Ende

    def _beenden(self):
        self.stop_event.set()
        worker = self.worker
        if worker is not None and worker.is_alive():
            # Kurz auf eine laufende Kachel warten, damit kein Schreibzugriff
            # mitten im Schliessen abgebrochen wird (WAL federt Rest ab).
            worker.join(timeout=2.0)
        speichere_fensterzustand(self.config, {
            "geometrie": self.geometry(),
            "tab": self._aktive_tab,
        })
        try:
            self.db.close()
        except Exception:
            pass
        self.destroy()


def main():
    ctk.set_default_color_theme("dark-blue")
    # Das Theme (hell/dunkel) wendet SpicaApp vor dem Widget-Bau an,
    # siehe __init__ (Config + gespeicherter Fensterzustand).
    app = SpicaApp()
    app.mainloop()
