"""Geteilte Konstanten und Helfer fuer die SPICA-GUI.

Bewusst ohne customtkinter-Import: Dieses Modul haelt alles, was mehrere
GUI-Module (gui.py, gui_frames.py, spaeter weitere Tab-Frames) gemeinsam
nutzen - Intervalle, Farben, Pfade, Queue-Handler und Textbox-Helfer.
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
import queue
from pathlib import Path

log = logging.getLogger("spica")

ASSETS = Path(__file__).resolve().parent.parent / "assets"
ERSTELLER = "CHFDev \u2013 Christian Franke"

# --- Zeitintervalle (ms bzw. s) ----------------------------------------------
POLL_INTERVALL_MS = 100            # Queue-Polling der GUI
START_VERZOEGERUNG_MS = 500        # Auto-Backup + Update-Check nach Start
BEENDEN_NACH_UPDATE_MS = 300       # Verzoegerung vor Beenden nach Update-Download

# --- Farben -------------------------------------------------------------------
# Semantische Farben als (hell, dunkel)-Tupel: customtkinter loest Tupel
# automatisch nach dem aktuellen Appearance-Mode auf. Die Hell-Varianten
# sind bewusst dunkler gewoehlt, damit die Schrift auf hellem Grund
# kontrastreich (WCAG-lesbar) bleibt.
FARBE_WARNUNG = ("#8a5a00", "#e0a030")
FARBE_FEHLER = ("#a53f3f", "#c05050")
FARBE_FEHLER_HOVER = ("#8a3232", "#a84444")
FARBE_GRAU = ("#4a4a4a", "gray")
FARBE_NAV_AKTIV = ("#3b8ed0", "#1f6aa5")
FARBE_NAV_INAKTIV = ("#3a3a3a", "#2b2b2b")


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
