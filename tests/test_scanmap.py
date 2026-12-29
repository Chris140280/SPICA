"""Tests fuer die Scan-Karten-Darstellung (Dashboard-Animation)."""

import numpy as np

from spica import scanmap
from spica.scanmap import (FARBE_FERTIG, FARBE_FEHLER, FARBE_KANDIDAT,
                           FARBE_UNBEKANNT, FARBE_UEBERSPRUNGEN,
                           farb_tabelle, karte_einfoerben, pixel_raster,
                           radar_sweep)


# --- pixel_raster -------------------------------------------------------------

def test_pixel_raster_form_und_gueltige_ids():
    nside = 8
    raster = pixel_raster(nside, breite=64, hoehe=32)
    assert raster.shape == (32, 64)
    assert raster.dtype == np.int64
    n = 12 * nside * nside
    assert raster.min() >= 0
    assert raster.max() < n


def test_pixel_raster_himmelsrichtung_stimmt():
    # Obere Bildhaelfte muss noerdliche Kacheln treffen, untere suedliche
    nside = 8
    breite, hoehe = 64, 32
    raster = pixel_raster(nside, breite, hoehe)
    from astropy_healpix import HEALPix
    hp = HEALPix(nside=nside, frame="icrs")
    dec_oben = hp.healpix_to_skycoord(raster[0, :]).dec.deg
    dec_unten = hp.healpix_to_skycoord(raster[-1, :]).dec.deg
    assert (dec_oben > 45).all(), "oberste Bildzeile muss weit noordlich sein"
    assert (dec_unten < -45).all(), "unterste Bildzeile muss weit suedlich sein"


def test_pixel_raster_ra_richtung():
    # Links RA ~0, rechts RA ~360 (equirektangular)
    nside = 8
    raster = pixel_raster(nside, breite=64, hoehe=32)
    from astropy_healpix import HEALPix
    hp = HEALPix(nside=nside, frame="icrs")
    mitte = 16
    ra_links = hp.healpix_to_skycoord(raster[mitte, 0]).ra.deg
    ra_rechts = hp.healpix_to_skycoord(raster[mitte, -1]).ra.deg
    assert ra_links < 90 or ra_links > 270  # nahe 0/360
    assert 270 < ra_rechts or ra_rechts < 90  # nahe 360/0


# --- farb_tabelle --------------------------------------------------------------

def test_farb_tabelle_unbekannt_und_status():
    nside = 4
    n = 12 * nside * nside
    farben = farb_tabelle(nside, {0: "FERTIG", 1: "FEHLER", 2: "UEBERSPRUNGEN"},
                          kandidat_pixel=[])
    assert farben.shape == (n, 3)
    assert tuple(farben[0]) == FARBE_FERTIG
    assert tuple(farben[1]) == FARBE_FEHLER
    assert tuple(farben[2]) == FARBE_UEBERSPRUNGEN
    assert tuple(farben[3]) == FARBE_UNBEKANNT
    assert tuple(farben[n - 1]) == FARBE_UNBEKANNT


def test_farb_tabelle_kandidat_ueberschreibt_status():
    nside = 4
    farben = farb_tabelle(nside, {5: "FERTIG"}, kandidat_pixel={5})
    assert tuple(farben[5]) == FARBE_KANDIDAT


def test_farb_tabelle_unbekannter_status_und_ausserhalb_ids():
    nside = 4
    n = 12 * nside * nside
    # unbekannter Status -> unbekannt; IDs ausserhalb des Rasters werden ignoriert
    farben = farb_tabelle(nside, {7: "KOMM_T_NICHT_VOR", -1: "FERTIG",
                                  n + 100: "FERTIG"}, kandidat_pixel={-5, n + 5})
    assert tuple(farben[7]) == FARBE_UNBEKANNT
    assert tuple(farben[0]) == FARBE_UNBEKANNT


# --- karte_einfoerben -----------------------------------------------------------

def test_karte_einfoerben_form_und_farben():
    nside = 4
    raster = pixel_raster(nside, breite=32, hoehe=16)
    farben = farb_tabelle(nside, {int(raster[0, 0]): "FERTIG"}, kandidat_pixel=[])
    bild = karte_einfoerben(raster, farben)
    assert bild.shape == (16, 32, 3)
    assert bild.dtype == np.uint8
    # Bildpixel entsprechen exakt der Farbtabelle an der Raster-Stelle
    assert (bild == farben[raster]).all()
    assert tuple(bild[0, 0]) == FARBE_FERTIG


# --- radar_sweep ----------------------------------------------------------------

def test_radar_sweep_veraendert_nur_kopie():
    bild = np.zeros((8, 16, 3), dtype=np.uint8)
    out = radar_sweep(bild, position=5)
    assert out.shape == bild.shape
    assert (bild == 0).all(), "Originalbild darf nicht veraendert werden"
    assert (out != 0).any(), "Sweep muss sichtbar sein"


def test_radar_sweep_position_und_nachleuchten():
    bild = np.zeros((4, 32, 3), dtype=np.uint8)
    out = radar_sweep(bild, position=10, trail=4, staerke=1.0)
    # Spalte 10 ist die Sweep-Linie (volle Staerke), davor Nachleuchten
    assert (out[:, 10] > 0).all()
    assert (out[:, 9] > 0).all()
    assert (out[:, 8] > 0).all()
    assert (out[:, 7] > 0).all()
    assert (out[:, 6] == 0).all(), "ausserhalb des Trails bleibt alles dunkel"
    # Nachleuchten nimmt ab (Summe ueber die Kanaele als Helligkeit)
    hell = out.sum(axis=2).mean(axis=0)
    assert hell[10] > hell[9] > hell[8] > hell[7]


def test_radar_sweep_wrap_um_am_rand():
    bild = np.zeros((4, 16, 3), dtype=np.uint8)
    out = radar_sweep(bild, position=1, trail=4, staerke=1.0)
    # Trail laeuft ueber den linken Rand auf die rechte Seite um
    assert (out[:, 0] > 0).all()
    assert (out[:, 15] > 0).all()
    assert (out[:, 14] > 0).all()


def test_radar_sweep_position_modulo_breite():
    bild = np.zeros((4, 16, 3), dtype=np.uint8)
    out1 = radar_sweep(bild, position=3, trail=2)
    out2 = radar_sweep(bild, position=3 + 16, trail=2)  # eine Breite weiter
    assert (out1 == out2).all()


# --- basis_karte: Fussabdruck und Gitter ----------------------------------------

def test_basis_karte_macht_fussabdruck_sichtbar():
    """Unscannte Kacheln unter dec_min erhalten die 'ausserhalb'-Farbe,
    darueber bleiben sie dunkelblau - die PS1-Grenze ist sofort sichtbar."""
    from spica.scanmap import basis_karte, FARBE_AUSSERHALB
    nside = 8
    raster = pixel_raster(nside, breite=64, hoehe=32)
    bild = basis_karte(nside, raster, {}, [], dec_min_panstarrs=-30.0,
                       gitter=False)
    dec = scanmap._tile_dec(nside)[raster]
    # unter -30 Grad: ausserhalb-Farbe; darueber: unbekannt-Farbe
    assert (bild[dec < -30.0] == FARBE_AUSSERHALB).all()
    assert (bild[dec >= -30.0] == FARBE_UNBEKANNT).all()


def test_basis_karte_status_schlaegt_fussabdruck_schattierung():
    """Kacheln MIT Status behalten ihre Statusfarbe, auch unter dec_min."""
    from spica.scanmap import basis_karte
    nside = 8
    raster = pixel_raster(nside, breite=64, hoehe=32)
    dec = scanmap._tile_dec(nside)[raster]
    pid_sued = int(raster[dec < -30.0][0])  # eine südliche Kachel
    bild = basis_karte(nside, raster, {pid_sued: "FERTIG"}, [],
                       dec_min_panstarrs=-30.0, gitter=False)
    assert (bild[raster == pid_sued] == FARBE_FERTIG).all()


def test_basis_karte_zeichnet_gitter():
    from spica.scanmap import basis_karte
    nside = 8
    raster = pixel_raster(nside, breite=64, hoehe=32)
    mit = basis_karte(nside, raster, {}, [], gitter=True)
    ohne = basis_karte(nside, raster, {}, [], gitter=False)
    assert (mit != ohne).any(), "Gitter muss sichtbar sein"
    # RA=0-Linie bei x=0, Dec=+60-Linie bei y=(90-60)/180*32
    assert (mit[:, 0] != ohne[:, 0]).any()
    y = int((90.0 - 60.0) / 180.0 * 32)
    assert (mit[y, :] != ohne[y, :]).any()


# --- Kandidaten-Marker -----------------------------------------------------------

def test_kandidat_zentren_liefert_ra_dec():
    from spica.scanmap import kandidat_zentren
    zentren = kandidat_zentren(8, {0, 5, 999999})  # 999999 ausserhalb Range
    assert len(zentren) == 2
    for ra, dec in zentren:
        assert 0.0 <= ra < 360.0
        assert -90.0 <= dec <= 90.0
    assert kandidat_zentren(8, []) == []


def test_marker_zeichnen_setzt_punkt_und_pulsiert():
    from spica.scanmap import marker_zeichnen, MARKER_FARBE
    bild = np.zeros((32, 64, 3), dtype=np.uint8)
    # Kandidat bei RA=90, Dec=0 -> Bildmitte (x=16, y=16)
    zentren = [(90.0, 0.0)]
    hell = marker_zeichnen(bild, zentren, phase=1.5708, radius=2)   # sin=1 -> max
    dunkel = marker_zeichnen(bild, zentren, phase=-1.5708, radius=2)  # sin=-1 -> min
    assert (hell != 0).any(), "Marker muss sichtbar sein"
    assert (bild == 0).all(), "Original bleibt unveraendert"
    # Puls: helle Phase ist heller als dunkle Phase
    assert hell.sum() > dunkel.sum()
    # Marker sitzt um die erwartete Position
    assert (hell[16, 16] > 0).all()


def test_marker_zeichnen_ohne_zentren_unveraendert():
    from spica.scanmap import marker_zeichnen
    bild = np.zeros((8, 8, 3), dtype=np.uint8)
    out = marker_zeichnen(bild, [], phase=1.0)
    assert (out == bild).all()


def test_marker_zeichnen_wrappt_am_ra_rand():
    from spica.scanmap import marker_zeichnen
    bild = np.zeros((16, 32, 3), dtype=np.uint8)
    # RA nahe 360 -> x am rechten Rand, Marker laeuft ueber den Rand um
    out = marker_zeichnen(bild, [(359.0, 0.0)], phase=1.5708, radius=3)
    assert (out[:, 0] > 0).any() or (out[:, -1] > 0).any()
