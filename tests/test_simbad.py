"""Tests fuer den SIMBAD-Client (Mirror-Registrierung und Failover)."""

import types

import pytest
from astropy.table import Table

import spica.catalogs.simbad as simbad_modul
from spica.catalogs.simbad import SimbadKatalog
from spica.config import SpicaConfig


# --- Fakes -------------------------------------------------------------------

class FakeSimbad:
    """Ersatz fuer astroquery.simbad.Simbad (kein Netz)."""

    fehler_bei: dict = {}   # server -> Exception (None = läuft)
    ergebnis = None
    instanzen: list = []

    def __init__(self, simbad_server=None):
        self.server = simbad_server
        FakeSimbad.instanzen.append(self)

    def query_region(self, coord, radius=None):
        fehler = FakeSimbad.fehler_bei.get(self.server)
        if fehler is not None:
            raise fehler
        return FakeSimbad.ergebnis


@pytest.fixture
def katalog(monkeypatch):
    """SimbadKatalog mit gemockten Probes und FakeSimbad, ohne Netz/Wartezeiten."""
    FakeSimbad.fehler_bei = {}
    FakeSimbad.ergebnis = None
    FakeSimbad.instanzen = []
    monkeypatch.setattr(simbad_modul, "Simbad", FakeSimbad)

    cfg = SpicaConfig()
    cfg.simbad_server = ["mirror-a.example", "mirror-b.example"]
    cfg.retry_versuche = 1          # kein tenacity-Warten in Tests
    cfg.retry_min_sekunden = 0.0
    cfg.retry_max_sekunden = 0.0

    kat = SimbadKatalog(cfg)
    kat.antwortende = {"mirror-a.example", "mirror-b.example"}
    kat.probe_aufrufe = []

    def fake_antwortet(self, server):
        self.probe_aufrufe.append(server)
        return server in self.antwortende

    monkeypatch.setattr(SimbadKatalog, "_server_antwortet", fake_antwortet)
    return kat


def _uhr(monkeypatch, start=1000.0):
    """Ersetzt time.time() im SIMBAD-Modul durch eine steuerbare Uhr."""
    zustand = {"jetzt": start}
    monkeypatch.setattr(simbad_modul, "time",
                        types.SimpleNamespace(time=lambda: zustand["jetzt"]))
    return zustand


# --- Registrierung bei astroquery ---------------------------------------------

def test_registrierung_traegt_neuen_mirror_ein():
    from astroquery.simbad import conf
    original = list(conf.servers_list)
    try:
        SimbadKatalog._registriere_bei_astroquery("simbad.cfa.harvard.edu")
        assert "simbad.cfa.harvard.edu" in conf.servers_list
        # doppelte Registrierung verhindert
        SimbadKatalog._registriere_bei_astroquery("simbad.cfa.harvard.edu")
        assert conf.servers_list.count("simbad.cfa.harvard.edu") == 1
    finally:
        conf.servers_list[:] = original


def test_aktivieren_registriert_und_erzeugt_client(katalog):
    from astroquery.simbad import conf
    original = list(conf.servers_list)
    try:
        katalog._aktivieren("mirror-a.example")
        assert "mirror-a.example" in conf.servers_list
        assert katalog.aktiver_server == "mirror-a.example"
        assert FakeSimbad.instanzen[-1].server == "mirror-a.example"
    finally:
        conf.servers_list[:] = original


# --- Verfuegbarkeit ------------------------------------------------------------

def test_verfuegbar_waehlt_ersten_antwortenden_mirror(katalog):
    katalog.antwortende = {"mirror-b.example"}
    assert katalog.verfuegbar() is True
    assert katalog.aktiver_server == "mirror-b.example"
    assert katalog.probe_aufrufe == ["mirror-a.example", "mirror-b.example"]


def test_verfuegbar_false_wenn_keiner_antwortet(katalog):
    katalog.antwortende = set()
    assert katalog.verfuegbar() is False
    assert katalog.aktiver_server is None
    # Pause aktiv: erneuter Aufruf prueft nicht noch einmal
    katalog.probe_aufrufe.clear()
    assert katalog.verfuegbar() is False
    assert katalog.probe_aufrufe == []


def test_host_spiegelt_aktiven_server(katalog):
    assert katalog.host == "mirror-a.example"  # Fallback: erster konfigurierter
    katalog._aktivieren("mirror-b.example")
    assert katalog.host == "mirror-b.example"


# --- Failover -------------------------------------------------------------------

def test_abfrage_wechselt_bei_fehler_auf_naechsten_mirror(katalog):
    FakeSimbad.fehler_bei = {"mirror-a.example": RuntimeError("TAP service too busy")}
    FakeSimbad.ergebnis = Table({"ra": [1.0], "dec": [2.0]})
    from astropy.coordinates import SkyCoord
    import astropy.units as u
    coord = SkyCoord(ra=10 * u.deg, dec=20 * u.deg)

    tabelle, ok = katalog.abfrage(coord, radius=1 * u.deg)

    assert ok is True
    assert tabelle is not None and len(tabelle) == 1
    assert katalog.aktiver_server == "mirror-b.example"
    assert "mirror-a.example" in katalog._gestoert


def test_abfrage_leeres_ergebnis_ist_ok(katalog):
    FakeSimbad.ergebnis = None
    from astropy.coordinates import SkyCoord
    import astropy.units as u
    coord = SkyCoord(ra=10 * u.deg, dec=20 * u.deg)
    tabelle, ok = katalog.abfrage(coord, radius=1 * u.deg)
    assert (tabelle, ok) == (None, True)


def test_abfrage_alle_mirror_ausgefallen_pausiert(katalog, monkeypatch):
    uhr = _uhr(monkeypatch, start=1000.0)
    FakeSimbad.fehler_bei = {
        "mirror-a.example": RuntimeError("busy"),
        "mirror-b.example": RuntimeError("busy"),
    }
    from astropy.coordinates import SkyCoord
    import astropy.units as u
    coord = SkyCoord(ra=10 * u.deg, dec=20 * u.deg)

    tabelle, ok = katalog.abfrage(coord, radius=1 * u.deg)
    assert (tabelle, ok) == (None, False)
    assert katalog._naechster_versuch == 1000.0 + katalog.config.simbad_wiederholung_sekunden

    # Innerhalb der Pause: keine neuen Probes
    uhr["jetzt"] = 2000.0
    katalog.probe_aufrufe.clear()
    assert katalog.verfuegbar() is False
    assert katalog.probe_aufrufe == []


def test_nach_abgelaufener_pause_werden_mirror_erneut_geprueft(katalog, monkeypatch):
    uhr = _uhr(monkeypatch, start=1000.0)
    FakeSimbad.fehler_bei = {
        "mirror-a.example": RuntimeError("busy"),
        "mirror-b.example": RuntimeError("busy"),
    }
    from astropy.coordinates import SkyCoord
    import astropy.units as u
    coord = SkyCoord(ra=10 * u.deg, dec=20 * u.deg)
    katalog.abfrage(coord, radius=1 * u.deg)
    assert katalog._gestoert == {"mirror-a.example", "mirror-b.example"}

    # Pause abgelaufen, Mirror-A ist wieder erreichbar
    uhr["jetzt"] = 1000.0 + katalog.config.simbad_wiederholung_sekunden + 1
    FakeSimbad.fehler_bei = {}
    katalog.probe_aufrufe.clear()

    assert katalog.verfuegbar() is True
    assert katalog.aktiver_server == "mirror-a.example"
    assert katalog._gestoert == set(), "Markierungen muessen nach Pause resetten"
    assert katalog.probe_aufrufe == ["mirror-a.example"]


def test_gestoerter_mirror_wird_nicht_erneut_geprobt(katalog):
    katalog._als_gestoert_markieren("mirror-a.example")
    katalog.antwortende = {"mirror-a.example", "mirror-b.example"}
    assert katalog.verfuegbar() is True
    assert katalog.aktiver_server == "mirror-b.example"
    assert "mirror-a.example" not in katalog.probe_aufrufe


# --- Browser-Link ---------------------------------------------------------------

def test_simbad_browser_link_zeigt_auf_funktionierenden_mirror():
    """Der SIMBAD-Button im Kandidatenfenster muss einen Mirror nutzen,
    der das sim-coo-Web-CGI wirklich bedient (CDS ist offline, die
    Harvard-Hosts liefern dort Timeouts; IDIA funktioniert)."""
    from spica.onlineinfo import browser_links
    links = browser_links(10.684, 41.268)
    url = links["SIMBAD"]
    assert url.startswith("https://simbad.idia.ac.za/simbad/sim-coo")
    assert "Coord=10.684000%2041.268000" in url
    assert "cds.unistra.fr" not in url
