"""Tests fuer die plattformabhaengige Pfadaufloesung (Windows/Linux).

Die Plattform wird ueber die Naht `spica.config._ist_windows` gesteuert,
nicht ueber os.name (das wuerde pathlib die falsche Path-Klasse waehlen
lassen).
"""

import sys
from pathlib import Path

import spica.config as config_modul
from spica.config import SpicaConfig, benutzer_daten_ordner


def _als_linux(monkeypatch):
    monkeypatch.setattr(config_modul, "_ist_windows", lambda: False)


def _als_windows(monkeypatch):
    monkeypatch.setattr(config_modul, "_ist_windows", lambda: True)


def test_windows_pfad_mit_localappdata(monkeypatch, tmp_path):
    _als_windows(monkeypatch)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert benutzer_daten_ordner() == tmp_path / "SPICA"


def test_daten_ordner_env_override(monkeypatch, tmp_path):
    """SPICA_DATA_DIR ueberschreibt alle Plattform-Defaults (fuer Test-Builds)."""
    monkeypatch.setenv("SPICA_DATA_DIR", str(tmp_path / "eigener_ordner"))
    assert benutzer_daten_ordner() == tmp_path / "eigener_ordner"


def test_windows_pfad_fallback(monkeypatch):
    _als_windows(monkeypatch)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    assert benutzer_daten_ordner() == Path.home() / "AppData" / "Local" / "SPICA"


def test_linux_pfad_mit_xdg(monkeypatch, tmp_path):
    _als_linux(monkeypatch)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert benutzer_daten_ordner() == tmp_path / "spica"


def test_linux_pfad_fallback(monkeypatch):
    _als_linux(monkeypatch)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    assert benutzer_daten_ordner() == Path.home() / ".local" / "share" / "spica"


def test_post_init_windows_unveraendert_ohne_frozen(monkeypatch):
    """Ohne frozen bleibt unter Windows alles relativ (Dev-Betrieb)."""
    _als_windows(monkeypatch)
    monkeypatch.delattr(sys, "frozen", raising=False)
    cfg = SpicaConfig()
    assert cfg.datenbank_pfad == "data/spica.db"  # relativ, wie bisher


def test_post_init_linux_loest_relative_pfade_auf(monkeypatch, tmp_path):
    """Unter Linux werden relative Pfade immer ins XDG-Verzeichnis gelegt."""
    _als_linux(monkeypatch)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.delattr(sys, "frozen", raising=False)
    cfg = SpicaConfig()
    basis = tmp_path / "spica"
    assert cfg.datenbank_pfad == str(basis / "data" / "spica.db")
    assert cfg.backup_ordner == str(basis / "data" / "backups")
    assert cfg.log_datei == str(basis / "data" / "spica.log")
    assert Path(cfg.datenbank_pfad).is_absolute()


def test_post_init_linux_absolute_pfade_bleiben(monkeypatch, tmp_path):
    """Absolut konfigurierte Pfade werden unter Linux nicht ueberschrieben.

    Der Testpfad ist auf dem Host-System absolut (unter echtem Linux
    waere es ein Linux-Pfad, hier ein Windows-Pfad) — pathlib wird durch
    die _ist_windows-Naht nicht beeinflusst.
    """
    _als_linux(monkeypatch)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.delattr(sys, "frozen", raising=False)

    absolut = str(tmp_path / "meine.db")
    original_post_init = SpicaConfig.__post_init__

    def mit_absolutem_pfad(self):
        self.datenbank_pfad = absolut
        original_post_init(self)

    monkeypatch.setattr(SpicaConfig, "__post_init__", mit_absolutem_pfad)
    cfg = SpicaConfig()
    assert cfg.datenbank_pfad == absolut
