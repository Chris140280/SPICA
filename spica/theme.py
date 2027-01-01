"""Theme-Verwaltung: dunkles/helles Erscheinungsbild mit automatischer
Farb-Anpassung fuer optimale Lesbarkeit.

customtkinter-Widgets loesen (hell, dunkel)-Tupel selbst nach dem
Appearance-Mode auf (siehe die FARBE_*-Konstanten in gui_common.py).
Dieses Modul kuemmert sich um alles, was NICHT automatisch mitzieht:
- ttk.Treeview (Kandidatenliste) - Styles muessen bei Moduswechsel neu
  angewendet werden
- tk.Text (Handbuch im Hilfe-Tab) - harte Farbcodes muessen umgeschaltet
  werden
- Schriftfarben auf farbigen Hintergruenden: lesbare_schriftfarbe()
  waehlt nach WCAG-relativer Luminanz automatisch Schwarz oder Weiss,
  whichever den hoeheren Kontrast liefert.

Referenz fuer die Luminanz-Formel: WCAG 2.x, "relative luminance".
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

import customtkinter as ctk

# Treeview-Farben je Modus: (hintergrund, schrift, heading_hintergrund,
# heading_aktiv, auswahl_hintergrund)
_TREEVIEW_FARBEN = {
    True:  ("#f0f0f0", "#1a1a1a", "#e0e0e0", "#d0d0d0", "#1f6aa5"),  # hell
    False: ("#242424", "#e6e6e6", "#2f2f2f", "#3a3a3a", "#1f6aa5"),  # dunkel
}

# tk.Text (Handbuch) je Modus: (hintergrund, schrift, ueberschrift)
_HELP_TEXT_FARBEN = {
    True:  ("#ffffff", "#1a1a1a", "#1f5fa8"),
    False: ("#2b2b2b", "#dce4ee", "#8ab4f8"),
}

# Farben der matplotlib-Plots je Modus. Auf hellem Grund werden dunklere,
# saetttigere Toene verwendet, damit Linien und Schrift kontrastreich
# bleiben (die hellen Pastell-Toene des Dark-Modes waeren auf Weiss
# unlesbar).
_PLOT_FARBEN = {
    True: {
        "figur": "#ffffff", "achsen": "#f5f5f5", "schrift": "#1a1a1a",
        "spines": "#888888", "legende": "#f5f5f5",
        "daten": "#0e7c7b", "modell": "#c0392b", "offen": "#1f6aa5",
    },
    False: {
        "figur": "#1a1a1a", "achsen": "#242424", "schrift": "#ffffff",
        "spines": "#888888", "legende": "#242424",
        "daten": "#4ecdc4", "modell": "#ff6b6b", "offen": "#3b8ed0",
    },
}

# Band-Farben der Lichtkurve je Modus
_LICHTKURVEN_BANDFARBEN = {
    True:  {"g": "#0e7c7b", "r": "#c0392b", "i": "#9a6a00",
            "z": "#2e8b57", "y": "#8e44ad"},
    False: {"g": "#4ecdc4", "r": "#ff6b6b", "i": "#ffe66d",
            "z": "#a8e6cf", "y": "#dda0dd"},
}


def ist_hell() -> bool:
    """True, wenn der helle Appearance-Mode aktiv ist."""
    return ctk.get_appearance_mode().lower() == "light"


def setze_theme(hell: bool):
    """Schaltet den Appearance-Mode um (CTk-Widgets folgen automatisch)."""
    ctk.set_appearance_mode("light" if hell else "dark")


def _kanal_luminanz(wert: int) -> float:
    """Linearisiert einen 8-bit-Farbkanal (WCAG)."""
    c = wert / 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def relative_luminanz(hex_farbe: str) -> float:
    """WCAG-relative Luminanz einer '#rrggbb'-Farbe (0 = schwarz, 1 = weiss)."""
    h = hex_farbe.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return (0.2126 * _kanal_luminanz(r)
            + 0.7152 * _kanal_luminanz(g)
            + 0.0722 * _kanal_luminanz(b))


def kontrast_verhaeltnis(vordergrund: str, hintergrund: str) -> float:
    """WCAG-Kontrastverhaeltnis zweier '#rrggbb'-Farben (1..21)."""
    l1 = relative_luminanz(vordergrund)
    l2 = relative_luminanz(hintergrund)
    heller, dunkler = max(l1, l2), min(l1, l2)
    return (heller + 0.05) / (dunkler + 0.05)


def lesbare_schriftfarbe(hintergrund: str) -> str:
    """Waehlt automatisch Schwarz oder Weiss fuer optimalen Kontrast
    auf dem gegebenen Hintergrund (WCAG: whichever hoeher ist)."""
    weiss = kontrast_verhaeltnis("#ffffff", hintergrund)
    schwarz = kontrast_verhaeltnis("#000000", hintergrund)
    return "#ffffff" if weiss >= schwarz else "#000000"


def treeview_stil_anwenden(style, hell: bool | None = None):
    """Konfiguriert den ttk.Treeview-Stil fuer den aktuellen Modus.

    `style` ist ein ttk.Style (oder ein Test-Double mit configure/map).
    `hell` ueberschreibt die Moduserkennung (fuer Tests ohne Tk).
    Die Schriftfarbe auf der Auswahl wird automatisch aus dem Kontrast
    zum Auswahl-Hintergrund bestimmt.
    """
    if hell is None:
        hell = ist_hell()
    bg, fg, heading_bg, heading_aktiv, sel_bg = _TREEVIEW_FARBEN[bool(hell)]
    sel_fg = lesbare_schriftfarbe(sel_bg)
    style.configure("Treeview", background=bg, fieldbackground=bg,
                    foreground=fg, rowheight=26, borderwidth=0)
    style.map("Treeview", background=[("selected", sel_bg)],
              foreground=[("selected", sel_fg)])
    style.configure("Treeview.Heading", background=heading_bg,
                    foreground=fg, relief="flat")
    style.map("Treeview.Heading", background=[("active", heading_aktiv)])


def hilfe_text_stil_anwenden(text_widget, hell: bool | None = None):
    """Schaltet die harten Farben des tk.Text-Handbuchs um."""
    if hell is None:
        hell = ist_hell()
    bg, fg, ueberschrift = _HELP_TEXT_FARBEN[bool(hell)]
    text_widget.configure(bg=bg, fg=fg, insertbackground=fg,
                          selectbackground="#1f6aa5")
    text_widget.tag_config("ueberschrift", foreground=ueberschrift)


def farbe_aufloesen(wert, hell: bool | None = None) -> str:
    """Loest eine (hell, dunkel)-Tupel-Farbe zu einem einzelnen Hex-Wert auf.

    Fuer Kontexte, die customtkinter NICHT automatisch aufloest
    (z. B. matplotlib). Standard: aktueller Appearance-Mode.
    """
    if isinstance(wert, (tuple, list)):
        if hell is None:
            hell = ist_hell()
        return wert[0] if hell else wert[1]
    return wert


def plot_farben(hell: bool | None = None) -> dict:
    """Farb-Dict fuer die matplotlib-Plots im aktuellen Modus."""
    if hell is None:
        hell = ist_hell()
    return dict(_PLOT_FARBEN[bool(hell)])


def bandfarbe(band: str, hell: bool | None = None) -> str:
    """Farbe eines Photometrie-Bands (g/r/i/z/y) im aktuellen Modus."""
    if hell is None:
        hell = ist_hell()
    return _LICHTKURVEN_BANDFARBEN[bool(hell)].get(band, "#888888")
