"""Tests fuer das Handbuch (Hilfe-Bereich)."""

import re

from spica.hilfe import KAPITEL, kapitel_finden, kapitel_ids


def test_kapitel_struktur_vollstaendig():
    assert len(KAPITEL) >= 10, "Das Handbuch soll mindestens 10 Kapitel haben"
    for kapitel in KAPITEL:
        assert set(kapitel) >= {"id", "titel", "text"}
        assert kapitel["id"] and kapitel["titel"] and kapitel["text"]
        assert len(kapitel["text"].strip()) > 200, \
            f"Kapitel {kapitel['id']} ist zu kurz fuer ein Handbuch"


def test_kapitel_ids_eindeutig():
    ids = kapitel_ids()
    assert len(ids) == len(set(ids)), "Kapitel-IDs muessen eindeutig sein"


def test_pflichtkapitel_vorhanden():
    ids = kapitel_ids()
    for pflicht in ("einfuehrung", "erste_schritte", "dashboard", "scan",
                    "kandidaten", "kataloge", "fehlerbehebung"):
        assert pflicht in ids, f"Pflichtkapitel {pflicht} fehlt"


def test_kapitel_finden():
    kapitel = kapitel_finden("scan")
    assert kapitel is not None
    assert kapitel["id"] == "scan"
    assert kapitel_finden("gibt_es_nicht") is None


def test_kapitel_ids_entspricht_reihenfolge():
    assert kapitel_ids() == [k["id"] for k in KAPITEL]


def test_textformat_konsistent():
    """Jedes Kapitel nutzt Ueberschriften und Aufzaehlungen im vereinbarten Format."""
    for kapitel in KAPITEL:
        text = kapitel["text"]
        assert "## " in text, f"Kapitel {kapitel['id']} hat keine Abschnittsueberschrift"
        assert "- " in text, f"Kapitel {kapitel['id']} hat keine Aufzaehlung"
        for zeile in text.splitlines():
            assert zeile == zeile.rstrip(), \
                f"Kapitel {kapitel['id']}: Zeile mit Leerzeichen am Ende"


def test_kapitelverweise_zeigen_auf_vorhandene_kapitel():
    """Verweise der Form 'siehe Kapitel N' muessen auf existierende Kapitel zeigen."""
    n_kapitel = len(KAPITEL)
    for kapitel in KAPITEL:
        for treffer in re.findall(r"[Kk]apitel (\d+)", kapitel["text"]):
            nummer = int(treffer)
            assert 1 <= nummer <= n_kapitel, \
                f"Kapitel {kapitel['id']}: Verweis auf Kapitel {nummer} ungueltig"


def test_titel_nummerierung_fortlaufend():
    """Die Kapitel-Titel tragen fortlaufende Nummern (1., 2., ...)."""
    for i, kapitel in enumerate(KAPITEL, start=1):
        assert kapitel["titel"].startswith(f"{i}."), \
            f"Kapitel {kapitel['id']}: Titel nicht fortlaufend nummeriert"
