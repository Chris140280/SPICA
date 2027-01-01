"""Smoke-Tests fuer die GUI: konstruiert SpicaApp mit temporärer Config.

Das Fenster bleibt via withdraw() unsichtbar; after()-Timer feuern ohne
mainloop nicht, sodass keine Backup-/Update-Aktionen ausgeloest werden.

Die App ist modulweit (eine Tk-Root pro Testlauf): das wiederholte Erzeugen
und Zerstören von Tk-Root-Fenstern in einem Prozess ist bei tkinter/
customtkinter instabil. Der Funktions-Fixture setzt den Zustand vor jedem
Test zurueck.
"""

import logging
import time
from pathlib import Path

import pytest

gui = pytest.importorskip("spica.gui")
from spica.gui_frames import HilfeFrame, InfoFrame
from spica.hilfe import KAPITEL


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    from spica.config import SpicaConfig
    tmp_path = tmp_path_factory.mktemp("gui_smoke")
    cfg = SpicaConfig()
    cfg.datenbank_pfad = str(tmp_path / "spica.db")
    cfg.cutout_ordner = str(tmp_path / "cutouts")
    cfg.report_ordner = str(tmp_path / "reports")
    cfg.log_datei = str(tmp_path / "spica.log")
    cfg.backup_ordner = str(tmp_path / "backups")
    cfg.tycho_pfad = str(tmp_path / "tycho2.csv")
    cfg.backup_bei_start = False
    cfg.update_check_aktiv = False

    mp = pytest.MonkeyPatch()
    mp.setattr(gui, "SpicaConfig", lambda: cfg)
    mp.setattr(gui, "richtung_logging_ein", lambda config: None)

    # Tk-Root-Erzeugung kann gelegentlich scheitern -> bis zu 3 Versuche
    anwendung = None
    letzter_fehler = None
    for _ in range(3):
        try:
            anwendung = gui.SpicaApp()
            break
        except Exception as e:  # noqa: BLE001 - Retry ist der Zweck
            letzter_fehler = e
            try:
                anwendung.destroy()
            except Exception:
                pass
            anwendung = None
    if anwendung is None:
        mp.undo()
        raise letzter_fehler

    anwendung.withdraw()
    yield anwendung
    try:
        anwendung.db.close()
    except Exception:
        pass
    anwendung.destroy()
    mp.undo()


@pytest.fixture(autouse=True)
def _zustand_reset(app):
    """Setzt Listen-, Eingabe- und Auswahlzustand vor jedem Test zurueck."""
    import queue as queue_mod
    while True:
        try:
            app.log_queue.get_nowait()
        except queue_mod.Empty:
            break
    app.db.conn.execute("DELETE FROM kandidaten")
    app.db.conn.commit()
    app.entry_suche.delete(0, "end")
    app.entry_max_mag.delete(0, "end")
    app.entry_max_mag.insert(0, "22.5")
    app.entry_limit.delete(0, "end")
    app.entry_limit.insert(0, "200")
    app._sort_spalte = None
    app._sort_aufsteigend = True
    app.ausgewaehlter_kandidat = None
    app.baum.delete(*app.baum.get_children())
    app._kandidaten_map = {}
    if app._helles_theme:
        app._theme_umschalten()  # Theme-Zustand zuruecksetzen
    app._zeige("dashboard")
    yield


def _kandidat_einfuegen(app, obj_id="12345", ra=10.0, dec=20.0, mag_r=18.5):
    app.db.conn.execute(
        "INSERT INTO kandidaten (obj_id, ra, dec, mag_r, erweitert, pixel_id, grund)"
        " VALUES (?, ?, ?, ?, 0, 1, 'test')",
        (obj_id, ra, dec, mag_r))
    app.db.conn.commit()


def test_konstruktion_und_tab_wechsel(app):
    assert isinstance(app.frame_hilfe, HilfeFrame)
    assert isinstance(app.frame_info, InfoFrame)
    for key in gui.TABS:
        app._zeige(key)
        app.update_idletasks()
        assert app._aktive_tab == key


def test_hilfe_frame_zeigt_kapitel(app):
    app._zeige("hilfe")
    app.frame_hilfe.kapitel_zeigen(KAPITEL[0]["id"])
    assert app.frame_hilfe.aktuelles_kapitel == KAPITEL[0]["id"]
    text = app.frame_hilfe.hilfe_text.get("1.0", "end")
    assert KAPITEL[0]["titel"] in text


def test_alle_queue_nachrichten_und_fehlerfaelle(app, caplog):
    """Jede Nachrichtenart einmal - plus kaputtes Payload und unbekannter
    Typ: das Polling muss weiterlaufen (Regression)."""
    app._zeige("dashboard")
    app.log_queue.put(("log", "Testzeile"))
    app.log_queue.put(("fertig", None))
    app.log_queue.put(("cutout_fertig", (1, "fehler", "Timeout")))
    app.log_queue.put(("var_fertig", (1, "fehler", "Timeout")))
    app.log_queue.put(("var_fertig", (1, "ok", {
        "baender": {"g": {"n": 3, "std": 0.1}}, "variabel": False,
        "max_std": 0.1, "n_epochen": 3, "zeitraum_tage": 5.0})))
    app.log_queue.put(("online_fertig", (1, "fehler", "Timeout")))
    app.log_queue.put(("tns_fertig", (1, "fehler", "Netz weg")))
    app.log_queue.put(("lightcurve_fertig", (1, "ok", False)))
    app.log_queue.put(("spektrum_fertig", (1, "ok", False)))
    app.log_queue.put(("update_fertig", (None, "fehler", "Netz weg")))
    app.log_queue.put(("update_fortschritt", (5, 10)))
    app.log_queue.put(("update_download_fertig", (None, "fehler", "Abbruch")))
    app.log_queue.put(("backup_fertig", (None, "ok", None)))
    app.log_queue.put(("cutout_fertig", "kaputt"))   # Payload-Fehler im Handler
    app.log_queue.put(("unbekannte_art", 42))

    with caplog.at_level(logging.WARNING, logger="spica"):
        app._queue_polling()  # darf nicht werfen

    assert "Fehler beim Verarbeiten" in caplog.text
    assert "Unbekannte Queue-Nachricht" in caplog.text
    # Handler liefen trotz der Fehler durch: Buttons wieder aktiv
    assert app.cutout_button.cget("state") == "normal"
    assert app.var_button.cget("state") == "normal"


def test_kandidaten_workflow_liste_suche_sortierung(app):
    _kandidat_einfuegen(app)
    app._zeige("kandidaten")
    kinder = app.baum.get_children()
    assert len(kinder) == 1
    iid = kinder[0]

    # Auswahl -> Detailansicht
    app.baum.selection_set(iid)
    app._bei_auswahl()
    assert app.ausgewaehlter_kandidat is not None
    assert "12345" in app.detail_text.get("1.0", "end")

    # Freitext-Suche: Treffer und Nicht-Treffer
    app.entry_suche.delete(0, "end")
    app.entry_suche.insert(0, "12345")
    app._kandidaten_laden()
    assert len(app.baum.get_children()) == 1
    app.entry_suche.delete(0, "end")
    app.entry_suche.insert(0, "gibtsnicht")
    app._kandidaten_laden()
    assert len(app.baum.get_children()) == 0
    app.entry_suche.delete(0, "end")

    # Auswahl bleibt nach Reload erhalten
    app._kandidaten_laden()
    app.baum.selection_set(iid)
    app._kandidaten_laden()
    assert app.baum.selection() == (iid,)

    # Sortierung per Spaltenkopf umschalten
    app._sortiere_nach("ra")
    assert app._sort_spalte == "ra" and app._sort_aufsteigend
    app._sortiere_nach("ra")
    assert not app._sort_aufsteigend

    # Ungueltige Mag-Eingabe wird sichtbar gemeldet (nicht still ignoriert)
    app.entry_max_mag.delete(0, "end")
    app.entry_max_mag.insert(0, "abc")
    app._kandidaten_laden()
    assert "ungueltig" in app.filter_status.cget("text")


def test_shortcut_methoden_laufen(app):
    app._zeige("dashboard")
    app._shortcut_aktualisieren()          # F5 auf Dashboard
    app._zeige("kandidaten")
    app._shortcut_aktualisieren()          # F5 auf Kandidaten
    app._shortcut_dialog_schliessen()      # Escape ohne offene Dialoge
    app._shortcut_details_zeigen()         # Enter mit leerer Liste
    app._shortcut_verwerfen()             # Entf ohne Auswahl


def test_scandatum_spalte(app):
    """Die Kandidatenliste enthaelt eine Scandatum-Spalte (erste_sichtung)."""
    _kandidat_einfuegen(app)
    app.db.conn.execute(
        "UPDATE kandidaten SET erste_sichtung = '2026-12-24 18:30:00'")
    app.db.conn.commit()
    app._zeige("kandidaten")
    assert "scandatum" in app.baum["columns"]
    iid = app.baum.get_children()[0]
    werte = app.baum.item(iid, "values")
    assert "2026-12-24" in werte
    # Sortierung nach Scandatum laeuft ueber erste_sichtung
    app._sortiere_nach("scandatum")
    assert app._sort_spalte == "scandatum"


def test_theme_umschalten(app):
    """Der Theme-Button schaltet hell/dunkel um und faerbt nach."""
    import customtkinter as ctk

    vorher = app._helles_theme
    app._theme_umschalten()
    assert app._helles_theme != vorher
    erwartet = "light" if app._helles_theme else "dark"
    assert ctk.get_appearance_mode().lower() == erwartet
    assert app.btn_theme.cget("text") == app._theme_button_text()
    # Wahl wird im Fensterzustand gespeichert
    daten = gui.lade_fensterzustand(app.config)
    assert daten.get("helles_theme") == app._helles_theme
    # Handbuch-Text wurde mitgefaerbt
    bg = app.frame_hilfe.hilfe_text.cget("bg")
    assert bg == ("#ffffff" if app._helles_theme else "#2b2b2b")
    # zurueckschalten (Ausgangszustand fuer Folge-Tests)
    app._theme_umschalten()
    assert app._helles_theme == vorher


def test_fensterzustand_roundtrip(app):
    gui.speichere_fensterzustand(app.config, {
        "geometrie": "1280x800+1+1", "tab": "scan"})
    daten = gui.lade_fensterzustand(app.config)
    assert daten["tab"] == "scan"
    assert daten["geometrie"] == "1280x800+1+1"
    # Kaputte Datei wird toleriert
    pfad = gui._fensterzustand_pfad(app.config)
    pfad.write_text("{kaputt", encoding="utf-8")
    assert gui.lade_fensterzustand(app.config) == {}


def test_hintergrundjob_integration(app):
    thread = app._starte_hintergrundjob(lambda: Path("backup.db"), "backup_fertig")
    thread.join(timeout=10)
    app._queue_polling()
    assert "backup.db" in app.dashboard_status.cget("text")


def test_shortcut_dialog(app):
    """Der Shortcuts-Button oeffnet einen Dialog mit der Uebersicht;
    Escape schliesst ihn wieder."""
    import customtkinter as ctk

    app._shortcut_dialog_oeffnen()
    dlgs = [k for k in app.winfo_children() if isinstance(k, ctk.CTkToplevel)]
    assert len(dlgs) == 1
    dlg = dlgs[0]

    def texte(widget):
        erg = []
        for kind in widget.winfo_children():
            if isinstance(kind, ctk.CTkLabel):
                erg.append(str(kind.cget("text")))
            erg.extend(texte(kind))
        return erg

    alle_texte = " ".join(texte(dlg))
    assert "F5" in alle_texte
    assert "Strg+F" in alle_texte
    assert "Entf" in alle_texte
    assert "Escape" in alle_texte

    app._shortcut_dialog_schliessen()
    assert not [k for k in app.winfo_children()
                if isinstance(k, ctk.CTkToplevel) and k.winfo_exists()]


def test_flowframe_umbruch(app):
    """FlowFrame bricht Kinder bei Platzmangel auf neue Zeilen um."""
    import customtkinter as ctk
    from spica.gui_frames import FlowFrame

    flow = FlowFrame(app.frame_kandidaten)
    buttons = [ctk.CTkButton(flow, text=f"Button {i}", width=120)
               for i in range(5)]
    for i, b in enumerate(buttons):
        # int-padx (wie tk grid) und Tupel-padx muessen beide gehen
        flow.add(b, padx=8 if i % 2 else (0, 6))
    try:
        flow._neu_anordnen(breite=1000)
        assert all(int(b.grid_info()["row"]) == 0 for b in buttons)
        flow._letzte_breite = None
        flow._neu_anordnen(breite=300)
        rows = [int(b.grid_info()["row"]) for b in buttons]
        assert max(rows) >= 1, "bei 300 px muss umgebrochen werden"
        # Label+Entry-Gruppe bleibt zusammen: Gruppe als ein Kind zaehlen
        assert rows[0] == 0
    finally:
        flow.destroy()


def test_adaptives_layout(app):
    """Die adaptiven Elemente reagieren auf Groessenaenderungen."""
    from types import SimpleNamespace

    # 1. Treeview-Spalten skalieren proportional mit der Widget-Breite
    app._zeige("kandidaten")
    app.update_idletasks()
    original = app._spalten_original_breiten
    app._baum_letzte_breite = None
    # Debouncing: erst _baum_spalten_anpassen (plant), dann _baum_spalten_anwenden (wendet an)
    app._baum_spalten_anpassen(SimpleNamespace(width=1600))
    app._baum_spalten_anwenden()
    summe_neu = sum(app.baum.column(n, "width") for n in original)
    assert summe_neu > sum(original.values())
    # und wieder zurueck auf schmal
    app._baum_spalten_anpassen(SimpleNamespace(width=800))
    app._baum_spalten_anwenden()
    summe_schmal = sum(app.baum.column(n, "width") for n in original)
    assert summe_schmal < summe_neu

    # 2. wraplength folgt der Detailbereich-Breite (600 - 2*14 padx)
    app._detail_wrapper_anpassen(SimpleNamespace(width=600))
    assert app.var_ergebnis.cget("wraplength") == 572
    assert app.tns_ergebnis.cget("wraplength") == 572


def test_kein_configure_sturm_auf_kandidaten_tab(app):
    """Regression: Layout-Oszillation zwischen Listen- und Detailspalte.

    Vor den Propagations-Hüllen (grid_propagate(False)) koppelte die
    angeforderte Breite von Baum und Detailinhalt in die Spaltenverteilung
    des Parents zurueck: die Spalten schaukelten sich zu einer
    Endlos-Schwingung auf (Configure-Sturm, eingefrorene Event-Loop).
    Nach dem Settling darf im Ruhezustand kein Configure-Event mehr
    entstehen.
    """
    app.deiconify()
    app.geometry("1920x1009+6000+108")  # off-screen, stoert nicht
    app._zeige("kandidaten")
    zaehler = {"n": 0}

    def zaehle(_event):
        zaehler["n"] += 1

    app.bind_all("<Configure>", zaehle)
    try:
        for _ in range(30):  # Settling abarbeiten (mit Zeit fuers Mapping)
            app.update()
            time.sleep(0.05)
        zaehler["n"] = 0
        for _ in range(30):  # Ruhezustand: darf nichts mehr feuern
            app.update()
            time.sleep(0.05)
        assert zaehler["n"] == 0, (
            f"Layout oszilliert weiter: {zaehler['n']} Configure-Events "
            "im Ruhezustand")
    finally:
        app.unbind_all("<Configure>")
        app.withdraw()
