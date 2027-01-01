"""Tests fuer Queue-Dispatch, Polling-Robustheit und Hintergrundjob-Helper.

Die Handler werden mit einem MagicMock als `self` getestet - so laeuft die
echte Methodenlogik ohne Tk-Fenster und ohne echte Widgets.
"""

import logging
import queue
from unittest.mock import MagicMock

import pytest

gui = pytest.importorskip("spica.gui")
from spica.gui_common import POLL_INTERVALL_MS


def _app_mock() -> MagicMock:
    """SpicaApp-Ersatz: echte Methodenaufrufe, Attribute als Mocks."""
    app = MagicMock()
    app.log_queue = queue.Queue()
    return app


def test_dispatch_deckt_alle_nachrichtentypen_ab():
    app = _app_mock()
    dispatch = gui.SpicaApp._queue_dispatch(app)
    erwartet = {"log", "fertig", "cutout_fertig", "var_fertig", "online_fertig",
                "tns_fertig", "lightcurve_fertig", "spektrum_fertig",
                "update_fertig", "update_fortschritt", "update_download_fertig",
                "backup_fertig", "export_fertig", "followup_fertig"}
    assert erwartet <= set(dispatch)


def test_polling_ueberlebt_handler_exception(caplog):
    """Regression: eine werfende Handler-Funktion darf das Polling nicht
    killen (frueher wurde das abschliessende after() uebersprungen)."""
    app = _app_mock()
    aufrufe = []

    def boom(_wert):
        raise ValueError("kaputt")

    app._queue_dispatch = lambda: {"log": aufrufe.append, "boom": boom}
    app.log_queue.put(("log", "erste"))
    app.log_queue.put(("boom", None))
    app.log_queue.put(("log", "zweite"))
    app.log_queue.put(("unbekannt", 1))

    with caplog.at_level(logging.WARNING, logger="spica"):
        gui.SpicaApp._queue_polling(app)

    assert aufrufe == ["erste", "zweite"]  # auch NACH dem Fehler verarbeitet
    assert app.after.called                # Polling neu terminiert
    assert app.after.call_args[0][0] == POLL_INTERVALL_MS
    assert "Fehler beim Verarbeiten" in caplog.text
    assert "Unbekannte Queue-Nachricht" in caplog.text


def test_hintergrundjob_erfolg():
    app = _app_mock()
    thread = gui.SpicaApp._starte_hintergrundjob(
        app, lambda: 42, "job_fertig", context=7)
    thread.join(timeout=10)
    assert not thread.is_alive()
    art, wert = app.log_queue.get_nowait()
    assert art == "job_fertig"
    assert wert == (7, "ok", 42)


def test_hintergrundjob_fehler():
    app = _app_mock()

    def kaputt():
        raise ValueError("boom")

    thread = gui.SpicaApp._starte_hintergrundjob(app, kaputt, "job_fertig", context=3)
    thread.join(timeout=10)
    nachrichten = []
    while True:
        try:
            nachrichten.append(app.log_queue.get_nowait())
        except queue.Empty:
            break
    assert ("log", "job_fertig fehlgeschlagen: ValueError: boom") in nachrichten
    assert ("job_fertig", (3, "fehler", "ValueError: boom")) in nachrichten


def test_msg_var_fertig_fehler():
    app = _app_mock()
    # Kandidat 5 ist selektiert, damit das UI aktualisiert wird
    app.ausgewaehlter_kandidat = {"id": 5}
    gui.SpicaApp._msg_var_fertig(app, (5, "fehler", "Timeout"))
    app.var_button.configure.assert_called_with(
        state="normal", text="Variabilitaet pruefen")
    text = app.var_ergebnis.configure.call_args.kwargs["text"]
    assert "Fehler: Timeout" in text


def test_msg_var_fertig_ok():
    app = _app_mock()
    # Kandidat 5 ist selektiert, damit das UI aktualisiert wird
    app.ausgewaehlter_kandidat = {"id": 5}
    ergebnis = {"baender": {"g": {"n": 3, "std": 0.12}}, "variabel": True,
                "max_std": 0.2, "n_epochen": 4, "zeitraum_tage": 10.0}
    gui.SpicaApp._msg_var_fertig(app, (5, "ok", ergebnis))
    text = app.var_ergebnis.configure.call_args.kwargs["text"]
    assert "VARIABEL" in text
    assert "g: n=3" in text


def test_msg_var_fertig_andere_auswahl_kein_ui_update():
    """Race-Condition-Schutz: Wenn ein anderer Kandidat selektiert ist,
    wird das UI nicht mit dem Ergebnis des alten Kandidaten ueberschrieben."""
    app = _app_mock()
    app.ausgewaehlter_kandidat = {"id": 99}  # Anderer Kandidat selektiert
    ergebnis = {"baender": {"g": {"n": 3, "std": 0.12}}, "variabel": True,
                "max_std": 0.2, "n_epochen": 4, "zeitraum_tage": 10.0}
    gui.SpicaApp._msg_var_fertig(app, (5, "ok", ergebnis))
    # var_ergebnis.configure darf NICHT aufgerufen worden sein
    app.var_ergebnis.configure.assert_not_called()


def test_msg_tns_fertig_fehler_bucht_nicht_ab():
    """Ein TNS-Fehlschlag darf nicht als 'geprueft' in die DB geschrieben
    werden (frueher wurde still 'kein Treffer' verbucht)."""
    app = _app_mock()
    gui.SpicaApp._msg_tns_fertig(app, (5, "fehler", "Netz weg"))
    app.db.tns_setzen.assert_not_called()
    app.tns_button.configure.assert_called_with(state="normal", text="TNS pruefen")


def test_msg_tns_fertig_ok():
    app = _app_mock()
    gui.SpicaApp._msg_tns_fertig(app, (5, "ok", ("2024abc", True)))
    app.db.tns_setzen.assert_called_with(5, "2024abc")


def test_msg_fertig_ablauf():
    app = _app_mock()
    app._aktive_tab = "kandidaten"
    app._worker_fertig_callback = None
    gui.SpicaApp._msg_fertig(app, None)
    app._setze_scan_aktiv.assert_called_with(False)
    app._aktualisiere_dashboard.assert_called_once()
    app._kandidaten_laden.assert_called_once()


def test_msg_backup_fertig_varianten():
    app = _app_mock()
    gui.SpicaApp._msg_backup_fertig(app, (None, "fehler", "Disk voll"))
    text = app.dashboard_status.configure.call_args.kwargs["text"]
    assert "Disk voll" in text

    app2 = _app_mock()
    gui.SpicaApp._msg_backup_fertig(app2, (None, "ok", None))
    text2 = app2.dashboard_status.configure.call_args.kwargs["text"]
    assert "fehlgeschlagen" in text2


def test_msg_export_fertig_pro_kachel():
    app = _app_mock()
    gui.SpicaApp._msg_export_fertig(
        app, ({"format": "CSV", "pro_kachel": True}, "ok",
              {"n": 200000, "dateien": 1523, "ziel": "D:/export"}))
    text = app._log_append.call_args[0][0]
    assert "200000" in text and "1523" in text and "pro Kachel" in text


def test_msg_export_fertig_einzeldatei_und_leer():
    app = _app_mock()
    gui.SpicaApp._msg_export_fertig(
        app, ({"format": "HTML", "pro_kachel": False}, "ok",
              {"n": 5, "dateien": 1, "ziel": "out.html"}))
    text = app._log_append.call_args[0][0]
    assert "HTML" in text and "out.html" in text

    app2 = _app_mock()
    gui.SpicaApp._msg_export_fertig(
        app2, ({"format": "CSV", "pro_kachel": False}, "ok", {"leer": True}))
    assert "keine Kandidaten" in app2._log_append.call_args[0][0]

    app3 = _app_mock()
    gui.SpicaApp._msg_export_fertig(
        app3, ({"format": "CSV", "pro_kachel": False}, "fehler", "Disk voll"))
    assert "fehlgeschlagen" in app3._log_append.call_args[0][0]


def test_msg_followup_fertig():
    app = _app_mock()
    gui.SpicaApp._msg_followup_fertig(
        app, ({"ziel": "D:/paket"}, "ok",
              {"n": 12, "observatorium": "Wendelstein-Observatorium",
               "ordner": "D:/paket"}))
    text = app._log_append.call_args[0][0]
    assert "12" in text and "Wendelstein" in text and "D:/paket" in text

    app2 = _app_mock()
    gui.SpicaApp._msg_followup_fertig(
        app2, ({"ziel": "D:/paket"}, "fehler", "kein Platz"))
    assert "fehlgeschlagen" in app2._log_append.call_args[0][0]
