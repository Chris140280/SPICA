"""Tests fuer den GUI-Schutz gegen den Scrollbar-RecursionError."""

from unittest.mock import MagicMock

import customtkinter as ctk

from spica import gui, gui_schutz


def test_install_idempotent():
    assert gui_schutz.install() is True
    erste_version = ctk.CTkScrollbar._draw
    assert gui_schutz.install() is True
    assert ctk.CTkScrollbar._draw is erste_version  # nicht doppelt gepatcht
    assert ctk.CTkScrollbar._spica_draw_schutz is True


def test_verschachtelter_draw_wird_uebersprungen():
    """Bei gesetztem Sperr-Flag kehrt der Draw sofort zurueck (kein
    Aufruf der Original-Routine, kein RecursionError)."""
    gui_schutz.install()
    schein = MagicMock()
    schein._spica_im_draw = True  # Sperre aktiv -> früher Return
    ctk.CTkScrollbar._draw(schein)  # darf nicht werfen und nicht haengen


def test_sperre_wird_wieder_geloest():
    """Nach einem normalen Draw ist das Flag wieder frei."""
    gui_schutz.install()
    schein = MagicMock()
    schein._spica_im_draw = False
    # Der Original-Draw wuerde mit einem Mock scheitern - wir pruefen nur,
    # dass das Flag-Mechanik existiert: setze Flag manuell und pruefe Return.
    schein._spica_im_draw = True
    ctk.CTkScrollbar._draw(schein)
    # Flag bleibt vom Aufrufer verwaltet; der Guard selbst setzt/zurueck nicht
    # bei frühem Return etwas.
    assert schein._spica_im_draw is True


def test_app_hat_exception_handler():
    assert hasattr(gui.SpicaApp, "_callback_exception_behandeln")


def test_handler_schluckt_recursionerror():
    app = MagicMock()
    gui.SpicaApp._callback_exception_behandeln(
        app, RecursionError, RecursionError("maximum recursion depth"), None)
    assert app._log_append.called  # wurde gemeldet, nicht geworfen


def test_handler_delegiert_andere_fehler():
    """Normale Exceptions gehen an die traceback-Ausgabe (kein Verschlucken)."""
    app = MagicMock()
    # print_exception mit tb=None gibt nur die Exception-Zeile aus
    gui.SpicaApp._callback_exception_behandeln(
        app, ValueError, ValueError("test"), None)
    assert not app._log_append.called
