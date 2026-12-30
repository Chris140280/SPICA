"""Schutz vor dem customtkinter-Scrollbar-RecursionError.

Ursache (customtkinter 6.0): Jeder Scrollbar-Draw endet mit
`self._canvas.update_idletasks()`. Das verarbeitet pendende Configure-Events
synchron; deren Handler rufen erneut `scrollbar.set()` -> `_draw()` auf.
Bei Configure-Stuermen (z. B. Fenster-Resize mit umbrechendem Layout oder
dialogen im Aufbau) verschachtelt sich das bis zum RecursionError - und
da tkinter den Fehler auf jeder Verschachtelungsebene erneut meldet,
stirbt die gesamte App.

Gegenmassnahme hier: eine Re-Entranz-Sperre um `CTkScrollbar._draw`.
Verschachtelte Draws aus `update_idletasks()` heraus werden uebersprungen;
der aeussere Draw laeuft zu Ende, der naechste regulere Event-Durchlauf
zeichnet mit den dann aktuellen Werten erneut. Die Sperre ist idempotent.

Ergaenzend ueberschreibt gui.py `report_callback_exception`, damit ein
RecursionError in einem Tk-Callback protokolliert wird, statt die App zu
beenden.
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

log = logging.getLogger("spica")


def install() -> bool:
    """Installiert die Scrollbar-Re-Entranz-Sperre. Liefert True, wenn sie
    aktiv ist (auch beim wiederholten Aufruf)."""
    import customtkinter as ctk

    if getattr(ctk.CTkScrollbar, "_spica_draw_schutz", False):
        return True
    original_draw = ctk.CTkScrollbar._draw

    def _draw_mit_sperre(self, no_color_updates=False):
        if getattr(self, "_spica_im_draw", False):
            # Verschachtelter Aufruf aus update_idletasks() heraus:
            # ueberspringen, damit sich der Event-Zyklus nicht aufstapelt.
            return
        self._spica_im_draw = True
        try:
            original_draw(self, no_color_updates)
        finally:
            self._spica_im_draw = False

    ctk.CTkScrollbar._draw = _draw_mit_sperre
    ctk.CTkScrollbar._spica_draw_schutz = True
    log.debug("Scrollbar-Re-Entranz-Sperre installiert.")
    return True
