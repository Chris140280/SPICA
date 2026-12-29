"""Tests fuer das Online-Update (Update-Check, Download, Helper-Skript)."""

import hashlib
import types

import pytest
import requests

import spica.update as update_modul
from spica.update import (_version_zu_tuple, geprueft_aktuellste_version,
                          update_herunterladen, update_helper_skript_erstellen)


# --- Fakes -------------------------------------------------------------------

class FakeApiResponse:
    """Fake fuer requests.get auf die GitHub-API (nicht streaming)."""

    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload


class FakeDownloadResponse:
    """Fake fuer streaming requests.get (Context-Manager + iter_content)."""

    def __init__(self, inhalt: bytes, status_code=200, chunk_size=4):
        self._inhalt = inhalt
        self.status_code = status_code
        self.headers = {"Content-Length": str(len(inhalt))}
        self._chunk_size = chunk_size

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def iter_content(self, chunk_size=1):
        for i in range(0, len(self._inhalt), self._chunk_size):
            yield self._inhalt[i:i + self._chunk_size]


def _release_payload(tag="v99.0.0", assets=None):
    return {
        "tag_name": tag,
        "name": "SPICA 99.0.0",
        "html_url": "https://github.com/Chris140280/SPICA/releases/tag/v99.0.0",
        "body": "Neues Release",
        "assets": assets if assets is not None else [],
    }


def _setup_asset(name="SPICA-Setup-99.0.0.exe", digest=None):
    asset = {
        "name": name,
        "browser_download_url": f"https://example.org/{name}",
        "size": 12345,
    }
    if digest is not None:
        asset["digest"] = digest
    return asset


# --- Versionsvergleich --------------------------------------------------------

def test_version_zu_tuple_normalisiert():
    assert _version_zu_tuple("0.4.1") == (0, 4, 1)
    assert _version_zu_tuple("v0.4.1") == (0, 4, 1)
    assert _version_zu_tuple("0.10.0") > _version_zu_tuple("0.9.9")
    assert _version_zu_tuple("1.0") == (1, 0, 0)


# --- Update-Check: Asset-Parsing ----------------------------------------------

def test_check_liest_setup_asset_mit_digest(monkeypatch):
    payload = _release_payload(assets=[
        _setup_asset(digest="sha256:" + "ab" * 32),
        {"name": "anderes.zip", "browser_download_url": "https://x/y.zip"},
    ])
    monkeypatch.setattr(requests, "get",
                        lambda *a, **k: FakeApiResponse(payload))

    erg = geprueft_aktuellste_version()

    assert erg["erfolg"] is True
    assert erg["update_verfuegbar"] is True  # 99.0.0 > installierte Version
    assert erg["asset_name"] == "SPICA-Setup-99.0.0.exe"
    assert erg["asset_url"] == "https://example.org/SPICA-Setup-99.0.0.exe"
    assert erg["asset_size"] == 12345
    assert erg["asset_sha256"] == "ab" * 32


def test_check_ohne_passendes_asset(monkeypatch):
    payload = _release_payload(assets=[{"name": "source.zip"}])
    monkeypatch.setattr(requests, "get",
                        lambda *a, **k: FakeApiResponse(payload))
    erg = geprueft_aktuellste_version()
    assert erg["erfolg"] is True
    assert erg["asset_url"] == ""
    assert erg["asset_sha256"] == ""


def test_check_ignoriert_digest_ohne_sha256_prefix(monkeypatch):
    payload = _release_payload(assets=[_setup_asset(digest="md5:abcd")])
    monkeypatch.setattr(requests, "get",
                        lambda *a, **k: FakeApiResponse(payload))
    erg = geprueft_aktuellste_version()
    assert erg["asset_name"] == "SPICA-Setup-99.0.0.exe"
    assert erg["asset_sha256"] == ""


def test_check_http_fehler(monkeypatch):
    monkeypatch.setattr(requests, "get",
                        lambda *a, **k: FakeApiResponse({}, status_code=403))
    erg = geprueft_aktuellste_version()
    assert erg["erfolg"] is False
    assert "403" in erg["fehler"]


def test_check_keine_neuere_version(monkeypatch):
    payload = _release_payload(tag="v0.0.1")
    monkeypatch.setattr(requests, "get",
                        lambda *a, **k: FakeApiResponse(payload))
    erg = geprueft_aktuellste_version()
    assert erg["erfolg"] is True
    assert erg["update_verfuegbar"] is False


# --- Download mit SHA256-Pruefung ----------------------------------------------

def _download_ergebnis(inhalt: bytes, digest=None):
    return {
        "asset_name": "SPICA-Setup-99.0.0.exe",
        "asset_url": "https://example.org/SPICA-Setup-99.0.0.exe",
        "asset_size": len(inhalt),
        "asset_sha256": digest if digest is not None
        else hashlib.sha256(inhalt).hexdigest(),
    }


def test_download_erfolgreich_mit_pruefsumme(monkeypatch, tmp_path):
    inhalt = b"MZ" + b"\x00" * 10000  # dummy EXE-Inhalt
    monkeypatch.setattr(requests, "get",
                        lambda *a, **k: FakeDownloadResponse(inhalt))
    fortschritte = []

    res = update_herunterladen(
        _download_ergebnis(inhalt), tmp_path,
        fortschritt=lambda g, ges: fortschritte.append((g, ges)))

    assert res["erfolg"] is True
    assert res["pfad"].exists()
    assert res["pfad"].read_bytes() == inhalt
    assert fortschritte, "Fortschritts-Callback wurde nicht aufgerufen"
    assert fortschritte[-1][0] == len(inhalt)


def test_download_bei_pruefsummen_mismatch_verworfen(monkeypatch, tmp_path):
    inhalt = b"Manipulierte Datei"
    monkeypatch.setattr(requests, "get",
                        lambda *a, **k: FakeDownloadResponse(inhalt))

    res = update_herunterladen(
        _download_ergebnis(inhalt, digest="00" * 32), tmp_path)

    assert res["erfolg"] is False
    assert "Pruefsumme" in res["fehler"]
    assert not (tmp_path / "SPICA-Setup-99.0.0.exe").exists(), \
        "Datei mit falscher Pruefsumme muss geloescht werden"


def test_download_ohne_pruefsumme_abgelehnt(monkeypatch, tmp_path):
    aufgerufen = []

    def fake_get(*a, **k):
        aufgerufen.append(True)
        return FakeDownloadResponse(b"x")

    monkeypatch.setattr(requests, "get", fake_get)
    ergebnis = _download_ergebnis(b"x")
    ergebnis["asset_sha256"] = ""

    res = update_herunterladen(ergebnis, tmp_path)

    assert res["erfolg"] is False
    assert "Sicherheitsgruenden" in res["fehler"]
    assert not aufgerufen, "Ohne Pruefsumme darf nichts heruntergeladen werden"


def test_download_http_fehler(monkeypatch, tmp_path):
    monkeypatch.setattr(
        requests, "get",
        lambda *a, **k: FakeDownloadResponse(b"", status_code=404))
    res = update_herunterladen(_download_ergebnis(b"x"), tmp_path)
    assert res["erfolg"] is False
    assert "404" in res["fehler"]


def test_download_netzwerkfehler_raeumt_auf(monkeypatch, tmp_path):
    def fake_get(*a, **k):
        raise requests.ConnectionError("Netz weg")

    monkeypatch.setattr(requests, "get", fake_get)
    res = update_herunterladen(_download_ergebnis(b"x"), tmp_path)
    assert res["erfolg"] is False
    assert not list(tmp_path.iterdir()), "Reste muessen aufgeraemt werden"


# --- Helper-Skript --------------------------------------------------------------

def test_helper_skript_inhalt(tmp_path):
    setup = tmp_path / "SPICA-Setup-99.0.0.exe"
    setup.write_bytes(b"MZ")
    install_ordner = tmp_path / "install"
    install_ordner.mkdir()
    ziel = tmp_path / "helper.ps1"

    pfad = update_helper_skript_erstellen(setup, install_ordner, ziel)

    assert pfad == ziel
    inhalt = ziel.read_text(encoding="utf-8")
    # wartet auf das Ende von SPICA (EXE-Sperre)
    assert "Get-Process -Name 'SPICA'" in inhalt
    # silent installation mit UAC
    assert str(setup) in inhalt
    assert "/VERYSILENT" in inhalt
    assert "-Verb RunAs" in inhalt
    assert "-Wait" in inhalt
    # Neustart ohne Admin-Rechte aus dem Installationsverzeichnis
    assert str(install_ordner / "SPICA.exe") in inhalt
    assert inhalt.count("Start-Process") >= 2


def test_helper_skript_bei_uac_abbruch_trotzdem_neustart(tmp_path):
    ziel = tmp_path / "helper.ps1"
    update_helper_skript_erstellen(tmp_path / "setup.exe", tmp_path, ziel)
    inhalt = ziel.read_text(encoding="utf-8")
    # try/catch um die Installation, Neustart danach bedingungslos
    assert "try" in inhalt and "catch" in inhalt
    assert inhalt.index("catch") < inhalt.rindex("Start-Process")
