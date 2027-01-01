"""Tests fuer theme.py: Kontrast-Berechnung und Stil-Anwendung.

Die reinen Farbfunktionen brauchen kein Tk; treeview_stil_anwenden und
hilfe_text_stil_anwenden werden mit Test-Doubles und explizitem
`hell`-Parameter getestet (ohne Tk-Root).
"""

import pytest

from spica import theme


# --- WCAG-Luminanz und Kontrast ---------------------------------------------

def test_relative_luminanz_extremwerte():
    assert theme.relative_luminanz("#000000") == pytest.approx(0.0)
    assert theme.relative_luminanz("#ffffff") == pytest.approx(1.0)


def test_relative_luminanz_grau():
    """#808080: linearisierter Kanalwert ~0.216 (WCAG-Formel)."""
    assert theme.relative_luminanz("#808080") == pytest.approx(0.2158, abs=0.001)


def test_relative_luminanz_kurzform():
    """'#fff' wird wie '#ffffff' behandelt."""
    assert theme.relative_luminanz("#fff") == pytest.approx(1.0)


def test_kontrast_verhaeltnis_schwarz_weiss():
    assert theme.kontrast_verhaeltnis("#000000", "#ffffff") == pytest.approx(21.0)


def test_kontrast_verhaeltnis_symmetrisch():
    a = theme.kontrast_verhaeltnis("#1f6aa5", "#ffffff")
    b = theme.kontrast_verhaeltnis("#ffffff", "#1f6aa5")
    assert a == pytest.approx(b)


# --- Automatische Schriftfarben ------------------------------------------------

def test_lesbare_schriftfarbe_auf_weiss():
    assert theme.lesbare_schriftfarbe("#ffffff") == "#000000"


def test_lesbare_schriftfarbe_auf_schwarz():
    assert theme.lesbare_schriftfarbe("#000000") == "#ffffff"


def test_lesbare_schriftfarbe_auf_blau():
    """Auswahl-Blau #1f6aa5: Weiss hat den hoeheren Kontrast."""
    assert theme.lesbare_schriftfarbe("#1f6aa5") == "#ffffff"


def test_lesbare_schriftfarbe_auf_hellgrau():
    assert theme.lesbare_schriftfarbe("#f0f0f0") == "#000000"


def test_lesbare_schriftfarbe_auf_amber():
    """Warn-Amber #e0a030: Schwarz ist deutlich kontrastreicher."""
    assert theme.lesbare_schriftfarbe("#e0a030") == "#000000"


def test_lesbare_schriftfarbe_maximiert_kontrast():
    """Die gewaehlte Farbe hat immer mindestens den Kontrast der anderen."""
    for bg in ("#242424", "#f0f0f0", "#1f6aa5", "#c05050", "#8a5a00",
               "#3b8ed0", "#2b2b2b", "#e0e0e0"):
        gewaehlt = theme.lesbare_schriftfarbe(bg)
        andere = "#000000" if gewaehlt == "#ffffff" else "#ffffff"
        assert (theme.kontrast_verhaeltnis(gewaehlt, bg)
                >= theme.kontrast_verhaeltnis(andere, bg))


# --- Stil-Anwendung mit Test-Doubles ------------------------------------------

class _FakeStyle:
    """Test-Double fuer ttk.Style (zeichnet configure/map-Aufrufe auf)."""

    def __init__(self):
        self.calls = []

    def configure(self, *args, **kwargs):
        self.calls.append(("configure", args, kwargs))

    def map(self, *args, **kwargs):
        self.calls.append(("map", args, kwargs))

    def konfiguriert(self, stil_name):
        """Liefert die kwargs des configure-Aufrufs fuer einen Stil."""
        for art, args, kwargs in self.calls:
            if art == "configure" and args and args[0] == stil_name:
                return kwargs
        return {}


class _FakeText:
    """Test-Double fuer tk.Text."""

    def __init__(self):
        self.config_calls = []
        self.tags = {}

    def configure(self, **kwargs):
        self.config_calls.append(kwargs)

    def tag_config(self, name, **kwargs):
        self.tags[name] = kwargs


def test_treeview_stil_hell():
    style = _FakeStyle()
    theme.treeview_stil_anwenden(style, hell=True)
    tv = style.konfiguriert("Treeview")
    assert tv["background"] == "#f0f0f0"
    assert tv["foreground"] == "#1a1a1a"
    heading = style.konfiguriert("Treeview.Heading")
    assert heading["background"] == "#e0e0e0"


def test_treeview_stil_dunkel():
    style = _FakeStyle()
    theme.treeview_stil_anwenden(style, hell=False)
    tv = style.konfiguriert("Treeview")
    assert tv["background"] == "#242424"
    assert tv["foreground"] == "#e6e6e6"


def test_treeview_auswahl_schrift_automatisch_kontrastreich():
    """Die Auswahl-Schriftfarbe wird aus dem Kontrast abgeleitet."""
    for hell in (True, False):
        style = _FakeStyle()
        theme.treeview_stil_anwenden(style, hell=hell)
        maps = [kwargs for art, _args, kwargs in style.calls if art == "map"]
        auswahl_fg = None
        for kwargs in maps:
            fg_map = kwargs.get("foreground")
            if fg_map:
                auswahl_fg = dict(fg_map)["selected"]
        assert auswahl_fg == theme.lesbare_schriftfarbe("#1f6aa5")


def test_hilfe_text_stil_hell_und_dunkel():
    text = _FakeText()
    theme.hilfe_text_stil_anwenden(text, hell=True)
    assert text.config_calls[-1]["bg"] == "#ffffff"
    assert text.config_calls[-1]["fg"] == "#1a1a1a"
    assert text.tags["ueberschrift"]["foreground"] == "#1f5fa8"

    theme.hilfe_text_stil_anwenden(text, hell=False)
    assert text.config_calls[-1]["bg"] == "#2b2b2b"
    assert text.config_calls[-1]["fg"] == "#dce4ee"
    assert text.tags["ueberschrift"]["foreground"] == "#8ab4f8"


# --- Farben aufloesen / Plot-Farben -------------------------------------------

def test_farbe_aufloesen_tupel():
    """(hell, dunkel)-Tupel werden je nach Modus zu einem Hex-Wert."""
    tupel = ("#111111", "#eeeeee")
    assert theme.farbe_aufloesen(tupel, hell=True) == "#111111"
    assert theme.farbe_aufloesen(tupel, hell=False) == "#eeeeee"


def test_farbe_aufloesen_einzelwert():
    """Einzelne Hex-Werte bleiben unveraendert (abwaertskompatibel)."""
    assert theme.farbe_aufloesen("#3b8ed0", hell=True) == "#3b8ed0"
    assert theme.farbe_aufloesen("#3b8ed0", hell=False) == "#3b8ed0"


def test_plot_farben_beide_modi():
    hell = theme.plot_farben(hell=True)
    dunkel = theme.plot_farben(hell=False)
    assert hell["figur"] == "#ffffff"
    assert dunkel["figur"] == "#1a1a1a"
    assert hell["schrift"] == "#1a1a1a"
    assert dunkel["schrift"] == "#ffffff"
    # Schrift kontrastiert in beiden Modi mit dem Figuren-Hintergrund
    for pf in (hell, dunkel):
        assert theme.kontrast_verhaeltnis(pf["schrift"], pf["figur"]) >= 4.5


def test_bandfarbe_beide_modi():
    """Band-Farben existieren fuer alle PS1-Baender und kontrastieren."""
    for band in ("g", "r", "i", "z", "y"):
        for hell in (True, False):
            farbe = theme.bandfarbe(band, hell=hell)
            assert farbe.startswith("#")
            pf = theme.plot_farben(hell=hell)
            # mindestens 3:1 Kontrast gegen den Achsen-Hintergrund
            assert theme.kontrast_verhaeltnis(farbe, pf["achsen"]) >= 3.0


def test_bandfarbe_unbekannt():
    assert theme.bandfarbe("x", hell=True) == "#888888"
