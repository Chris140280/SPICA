"""Wiederverwendbare GUI-Bausteine und eigenstaendige Tab-Frames.

Enthält den FlowFrame (bricht Kinder bei Platzmangel auf neue Zeilen um)
sowie die von SpicaApp entkoppelten Tabs Hilfe und Info. Dashboard, Scan
und Kandidaten folgen in einem eigenen Refactoring-Schritt (ihre Kopplung
an Queue-Handler und Worker ist dichter).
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

import tkinter as tk

import customtkinter as ctk
from PIL import Image

from . import __version__
from . import theme
from .gui_common import ASSETS, ERSTELLER, FARBE_GRAU, FARBE_NAV_AKTIV, FARBE_NAV_INAKTIV
from .hilfe import KAPITEL, kapitel_finden


class FlowFrame(ctk.CTkFrame):
    """Frame, der seine Kinder bei Platzmangel auf neue Zeilen umbricht.

    Kinder werden ueber `add()` in Einfuegereihenfolge von links nach
    rechts angeordnet; passt ein Kind nicht mehr in die aktuelle Zeile,
    beginnt eine neue. Bei Groessenaenderung wird neu umbrochen
    (Configure-Binding). Label+Entry-Paare sollten als gemeinsame
    Unter-Frame hinzugefuegt werden, damit sie zusammen bleiben.
    """

    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)
        self._kinder: list[tuple] = []
        self._letzte_breite: int | None = None
        self.bind("<Configure>", self._neu_anordnen)

    def add(self, widget, padx=(0, 6), pady=(0, 4)):
        """Fuegt ein Kind hinzu und ordnet es (sobald eine Breite vorliegt) ein.

        padx/pady dürfen wie bei tk grid int oder (links/rechts)-Tupel sein.
        """
        if isinstance(padx, int):
            padx = (padx, padx)
        if isinstance(pady, int):
            pady = (pady, pady)
        self._kinder.append((widget, padx, pady))
        self._neu_anordnen()

    def _neu_anordnen(self, _event=None, breite: int | None = None):
        if breite is None:
            breite = self.winfo_width()
        if breite <= 1 or breite == self._letzte_breite:
            return  # noch nicht gemappt oder keine Aenderung
        self._letzte_breite = breite
        zeile = 0
        spalte = 0
        x = 0
        for widget, padx, pady in self._kinder:
            benoetigt = widget.winfo_reqwidth() + padx[0] + padx[1]
            if spalte > 0 and x + benoetigt > breite:
                zeile += 1
                spalte = 0
                x = 0
            widget.grid(row=zeile, column=spalte, sticky="w",
                        padx=padx, pady=pady)
            x += benoetigt
            spalte += 1


class HilfeFrame(ctk.CTkFrame):
    """Hilfe-Tab: Kapitelliste links, Handbuch-Text rechts."""

    def __init__(self, master):
        super().__init__(master)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(self, text="Hilfe & Handbuch",
                     font=ctk.CTkFont(size=24, weight="bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=8, pady=(4, 12))

        # Links: Kapitelliste
        listen_frame = ctk.CTkScrollableFrame(self, width=230)
        listen_frame.grid(row=1, column=0, sticky="nsew", padx=(8, 4),
                          pady=(0, 8))
        self.kapitel_buttons = {}
        for i, kapitel in enumerate(KAPITEL):
            btn = ctk.CTkButton(
                listen_frame, text=kapitel["titel"], anchor="w",
                command=lambda k=kapitel["id"]: self.kapitel_zeigen(k))
            btn.grid(row=i, column=0, sticky="ew", padx=4, pady=2)
            self.kapitel_buttons[kapitel["id"]] = btn

        # Rechts: Handbuch-Text (nur lesend). Bewusst tk.Text statt
        # CTkTextbox: nur tk.Text erlaubt Font-Tags fuer die Formatierung
        # (CTkTextbox verbietet sie wegen des Scalings).
        text_frame = ctk.CTkFrame(self)
        text_frame.grid(row=1, column=1, sticky="nsew", padx=(4, 8), pady=(0, 8))
        text_frame.grid_rowconfigure(0, weight=1)
        text_frame.grid_columnconfigure(0, weight=1)
        self.hilfe_text = tk.Text(
            text_frame, wrap="word", relief="flat", highlightthickness=0,
            padx=14, pady=12, font=("Segoe UI", 13))
        self.hilfe_text.grid(row=0, column=0, sticky="nsew")
        scrollbar = ctk.CTkScrollbar(text_frame, command=self.hilfe_text.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.hilfe_text.configure(yscrollcommand=scrollbar.set)
        self.hilfe_text.tag_config(
            "titel", font=("Segoe UI", 17, "bold"), spacing1=2, spacing3=12)
        self.hilfe_text.tag_config(
            "ueberschrift", font=("Segoe UI", 14, "bold"),
            spacing1=12, spacing3=4)
        self.stil_anwenden()
        self.hilfe_text.configure(state="disabled")

        self.aktuelles_kapitel: str | None = None

    def stil_anwenden(self, hell: bool | None = None):
        """Faerbt das Handbuch-Text-Widget passend zum aktuellen Theme
        (tk.Text zieht nicht automatisch mit, anders als CTk-Widgets)."""
        theme.hilfe_text_stil_anwenden(self.hilfe_text, hell=hell)

    def kapitel_zeigen(self, kapitel_id: str):
        """Zeigt ein Handbuch-Kapitel mit einfacher Formatierung an."""
        kapitel = kapitel_finden(kapitel_id) or KAPITEL[0]
        self.aktuelles_kapitel = kapitel["id"]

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
        for kid, btn in self.kapitel_buttons.items():
            btn.configure(fg_color=FARBE_NAV_AKTIV if kid == kapitel["id"]
                          else FARBE_NAV_INAKTIV)


class InfoFrame(ctk.CTkFrame):
    """Info-Tab: Ueber SPICA, Version, Ersteller, Lizenz."""

    def __init__(self, master):
        super().__init__(master)
        self.grid_columnconfigure(0, weight=1)

        icon_pfad = ASSETS / "spica_icon_256.png"
        if icon_pfad.exists():
            self._icon_ref = ctk.CTkImage(
                light_image=Image.open(icon_pfad), size=(180, 180))
            ctk.CTkLabel(self, image=self._icon_ref, text="").grid(
                row=0, column=0, pady=(28, 10))

        ctk.CTkLabel(self, text="SPICA",
                     font=ctk.CTkFont(size=34, weight="bold")).grid(row=1, column=0)
        ctk.CTkLabel(self,
                     text="Survey Pipeline for Identifying Celestial Anomalies",
                     font=ctk.CTkFont(size=14)).grid(row=2, column=0, pady=(0, 4))
        ctk.CTkLabel(self, text=f"Version {__version__}",
                     text_color=FARBE_GRAU).grid(row=3, column=0, pady=(0, 18))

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
        ctk.CTkLabel(self, text=beschreibung, justify="center",
                     font=ctk.CTkFont(size=13)).grid(row=4, column=0, pady=8)

        ctk.CTkLabel(self, text=f"Ersteller: {ERSTELLER}",
                     font=ctk.CTkFont(size=14, weight="bold")).grid(
            row=5, column=0, pady=(18, 2))
        ctk.CTkLabel(self,
                     text="Lizenz: GNU GPL v3 (siehe LICENSE) \u00b7 Third-Party-Lizenzen: THIRD_PARTY_LICENSES.md\n"
                          "Icon: assets/spica_icon.svg (Vektor-Master) \u00b7 Technologie: Python, customtkinter, astropy, astroquery, SQLite",
                     text_color=FARBE_GRAU, justify="center",
                     font=ctk.CTkFont(size=11)).grid(row=6, column=0, pady=4)
