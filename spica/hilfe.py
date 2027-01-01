"""Handbuch fuer den Hilfe-Bereich der SPICA-GUI.

Die Kapitel liegen als strukturierte Daten vor (id, titel, text), damit
sie unabhaengig von der GUI testbar sind. Textformat im Kapitel-Text:
  "## Überschrift"  -> Abschnittsueberschrift
  "- Punkt"         -> Aufzaehlungspunkt
  Leerzeile         -> Absatzabstand
Der erste Absatz nach dem Titel ist die Kurzbeschreibung des Kapitels.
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

KAPITEL: list[dict] = [
    {
        "id": "einfuehrung",
        "titel": "1. Einführung",
        "text": """SPICA (Survey Pipeline for Identifying Celestial Anomalies) durchsucht den Himmel systematisch nach Objekten, die in keinem Referenzkatalog verzeichnet sind.

## Wie die Pipeline arbeitet
- Der Himmel wird in HEALPix-Kacheln zerlegt (Standard: nside 64 = 49.152 Kacheln).
- Pro Kachel fragt SPICA den Pan-STARRS-Katalog (PS1) ab und filtert die Objekte nach Qualität und Helligkeit.
- Jedes verbleibende Objekt wird mit Referenzkatalogen abgeglichen (SIMBAD, Gaia DR3, NED u. a.).
- Was in keinem erreichbaren Katalog steht, wird als Kandidat in einer lokalen SQLite-Datenbank gespeichert.

## Wichtiger Hinweis
Kandidaten sind KEINE Entdeckungen. Die meisten Kandidaten sind schwache, bislang nicht katalogisierte Sterne oder Galaxien. Die Vorschaubilder (Cutouts) dienen der visuellen Vorauswahl; echte Neuentdeckungen erfordern Folgebeobachtungen.

## Datenhaltung
Alle Daten liegen lokal: Datenbank, Cutouts, Reports und Logs im Benutzerverzeichnis (%LOCALAPPDATA%\\SPICA bei der installierten Version).""",
    },
    {
        "id": "erste_schritte",
        "titel": "2. Erste Schritte",
        "text": """So machen Sie die ersten Schritte mit SPICA.

## Programm starten
- Installierte Version: SPICA über das Startmenü oder die Desktop-Verknüpfung starten.
- Beim Start wird automatisch ein Datenbank-Backup erstellt und (wenn aktiviert) nach Updates gesucht.

## Erster Scan
- Wechseln Sie in den Reiter „Scan".
- Start-Kachel: 0 (Beginn am Nordhimmel), Anzahl: 10 für einen ersten Probelauf.
- „Scan starten" klicken. Der Scan-Plan erscheint im Log: Wie viele Kacheln bearbeitet, gefiltert oder bereits erledigt werden.
- Beobachten Sie das Live-Log: Pro Kachel erscheinen die gefundenen PS1-Objekte und Kandidaten.

## Kandidaten ansehen
- Wechseln Sie in den Reiter „Kandidaten".
- Wählen Sie einen Eintrag aus: rechts erscheinen Details, links die Aktionsbuttons (Cutout, Online-Info, Variabilität u. a.).

## Dashboard
- Der Reiter „Dashboard" zeigt die Gesamtstatistik und das Live-Log aller Aufgaben.

## Thema wechseln (hell/dunkel)
- Unten in der Sidebar liegt der Button „Theme: Dunkel"/„Theme: Hell".
- Ein Klick schaltet zwischen dunklem und hellem Farbschema um; Schrift- und
  Hintergrundfarben (auch Listen, Handbuch und Diagramme) passen sich automatisch
  für optimale Lesbarkeit an. Die Wahl wird gespeichert und beim nächsten Start
  wiederhergestellt.""",
    },
    {
        "id": "dashboard",
        "titel": "3. Dashboard",
        "text": """Das Dashboard gibt den Überblick über Datenbank und laufende Arbeiten.

## Statistik
- Kacheln gesamt/fertig/Fehler/ausserhalb/übersprungen: Bearbeitungsstand des Himmels.
- Kandidaten aktiv/interessant/variabel/verworfen/mit Cutout: Bestand der Kandidaten.
- Offene Nachprüfungen: SIMBAD, SkyBoT und Alert-Streams.

## Aktionen
- Aktualisieren: Statistik neu laden.
- Report erzeugen: HTML-Report der Kandidaten.
- Konfiguration: Config-Editor öffnen (siehe Kapitel 12).
- Update prüfen: Manuelle Update-Suche (siehe Kapitel 11).
- Backup erstellen / DB wiederherstellen: siehe Kapitel 10.
- Verify-Limit + „SIMBAD-Nachprüfung starten": Prüft offene Kandidaten gegen SIMBAD nach.

## Live-Log
Terminal-Ansicht aller Aufgaben über die volle Breite: Scan-Fortschritt, Warnungen und Fehler erscheinen hier in Echtzeit.""",
    },
    {
        "id": "scan",
        "titel": "4. Himmels-Scan",
        "text": """Der Scan bearbeitet den Himmel Kachel für Kachel.

## Parameter
- Start-Kachel: ID der ersten Kachel (0 = Nordhimmel, Ring-Schema).
- Anzahl: Zahl der zu bearbeitenden ARBEITSKACHELN. Erledigte, pausierte und gefilterte Kacheln werden automatisch übersprungen — der Scan springt von allein zur nächsten offenen Kachel. 0 = alle offenen Kacheln bis zum Himmel-Ende (kontinuierlicher Betrieb bis zum Stopp).
- nside: HEALPix-Auflösung (64 = Standard, 49.152 Kacheln; kleinere Werte = gröbere Kacheln, schneller).
- Worker: Parallele Worker-Threads (Standard 4). Mehr Worker = schneller, aber mehr Last auf den Archiven.

## Regions-Filter (werden vor dem Dispatch angewendet)
- PS1-Fußabdruck: Nur Deklination > −30° (PS1 deckt den Südhimmel nicht ab).
- Galaktische Breite: Kacheln nahe der Milchstraßenebene können übersprungen werden (Sternendichte; Config min_galactic_lat, Standard aus).
- Polkappe: Kacheln über DEC 75° werden übersprungen (Config max_dec) — dort viel Datenmenge bei geringerem Ertrag und schlechterer Astrometrie (hohe Airmass).

## Scan-Plan und Fortschritt
- Der Scan-Plan loggt: zu bearbeiten / gefiltert / bereits erledigt / pausiert (Backoff).
- „Stop" bricht nach der aktuellen Kachel ab; begonnene Kacheln werden zu Ende bearbeitet.
- Über dem Log lässt sich die Anzeige filtern: alle Meldungen / nur Fehler / nur Warnungen / nur Kandidaten.

## Fehlerverhalten
- Fehlgeschlagene Kacheln werden als FEHLER markiert und nach einem Backoff automatisch erneut versucht (1 h, verdoppelnd bis 7 Tage).
- Bei einem Totalausfall des PS1-Katalogs bricht der Scan nach 3 Fehlschlägen in Folge mit klarer Meldung ab (siehe Kapitel 13).""",
    },
    {
        "id": "kandidaten",
        "titel": "5. Kandidatenfenster",
        "text": """Hier sichten und bewerten Sie die gefundenen Kandidaten.

## Liste und Filter
- Filter „nur ausgedehnte": Nur Objekte mit auffälliger Morphologie (PSF-Kron-Differenz).
- Filter „nur variable": Nur Kandidaten mit Variabilitätsnachweis.
- Status-Filter: alle / offen / interessant.
- Max. Mag: Helligkeitsgrenze für die Listenansicht.
- Limit: Maximale Zahl angezeigter Einträge.
- Spalten: objID, RA/Dec, Magnitude, Typ, Grund, Status, Prüf-Flags (S/G/N), Evidenz-Score und **Scandatum** (Datum der ersten Sichtung des Kandidaten). Ein Klick auf einen Spaltenkopf sortiert die Liste.

## Detailansicht (rechts)
- Positionsdaten, Helligkeiten (g/r/i), Farben, Morphologie und Prüfflags der Kataloge.
- Grund der Kandidatur (z. B. Kataloglücke, Klassifikationskonflikt).
- Review-Buttons: „interessant", „verworfen", „offen" setzen den Bearbeitungsstatus; Notizen lassen sich speichern.

## Aktionsbuttons
- Cutout herunterladen: PS1-Vorschaubild des Objekts.
- Online-Info abrufen: SIMBAD/NED/Gaia-Informationen auf Knopfdruck (wird in der DB gecacht).
- Variabilität prüfen: Analyse der PS1-Einzelepochen.
- Lichtkurve plotten / Farb-Farb-Diagramm / SDSS-Spektrum: Plots als PNG.
- TNS prüfen: Sucht den Kandidaten im Transient Name Server.
- Browser-Links: SIMBAD, NED, Legacy Surveys, Aladin Lite, Gaia Archive.

## Batch-Review
Mehrere Kandidaten lassen sich in der Liste markieren und gemeinsam bewerten.""",
    },
    {
        "id": "kataloge",
        "titel": "6. Katalogabgleich",
        "text": """Die Kandidatenerkennung basiert auf dem Abgleich mit Referenzkatalogen.

## Limit-Katalog (Pflicht)
- Gaia DR3 ist der EINZIGE Limit-Katalog: Positionen, Eigenbewegungen, Helligkeiten, DSC-Klassifikatoren (Stern/Galaxie/Quasar).
- Ein Objekt gilt nur als „Kataloglücke", wenn es HELLER als Gaias Vollständigkeitsgrenze ist (Config katalog_limits, Standard 20 mag) — sonst wäre das Fehlen keine Auffälligkeit.
- SIMBAD und NED sind KEINE vollständigen Durchmusterungen und zählen daher nicht als Limit-Kataloge (sie erzeugten sonst massenhaft Fehlalarme).

## Bonus-Kataloge (Treffer verwirft den Kandidaten, Fehlen zählt nicht)
- SIMBAD (Objektnomenklatur und Klassifikationen, Mirror-Failover, siehe Kapitel 13) und NED (extragalaktische Objekte).
- AllWISE und 2MASS (Infrarot), SDSS (optisch), eROSITA DR1 (Röntgen) und NVSS (Radio, 1,4 GHz) — standardmäßig an.
- CatWISE2020 und VLASS (Radio) sind standardmäßig aus und können in der Config aktiviert werden.
- Tycho-2 wird standardmäßig lokal aus einer mitgelieferten Datei abgefragt (Config nutze_tycho_lokal, Pfad tycho_pfad) — ganz ohne Netz.

## Weitere Prüfungen
- SkyBoT: Sucht nach bekannten Kleinplaneten in der Position (verwirft Kandidaten).
- Alert-Streams (ALeRCE/Fink): experimentell, standardmäßig aus.
- Gaia-Eigenbewegungskorrektur: Propagiert Gaia-Positionen auf die PS1-Epoche, um Scheinkandidaten durch schnelle Sterne zu vermeiden (Config eigenbewegung_korrektur).""",
    },
    {
        "id": "online_info",
        "titel": "7. Online-Info & Browser-Links",
        "text": """Zu jedem Kandidaten lassen sich externe Informationen abrufen.

## Online-Info
- Fragt SIMBAD, NED und Gaia parallel ab und zeigt Objekttyp, Namen, Klassifikation, Eigenbewegung und Distanz.
- Das Ergebnis wird in der Datenbank gecacht und bei erneutem Aufruf sofort angezeigt.

## Browser-Links
- SIMBAD: Öffnet die SIMBAD-Websuche für die Position (derzeit über den IDIA-Mirror, da der CDS-Hauptserver offline ist).
- NED: Objektsuche am IPAC.
- Legacy Surveys: Interaktiver Himmelbetrachter mit PS1-/DECaLS-Bildern.
- Aladin Lite: Interaktive Himmelskarte mit PS1-Farbkomposit.
- Gaia Archive: ESA-Archiv.

## TNS-Check
- Prüft, ob das Objekt bereits im Transient Name Server registriert ist (bekannte Transients/Supernovae).

## Cutouts
- Lädt das PS1-Vorschaubild (JPG) zur visuellen Prüfung herunter; gespeicherte Cutouts werden in der Detailansicht angezeigt.""",
    },
    {
        "id": "variabilitaet",
        "titel": "8. Variabilität & Plots",
        "text": """SPICA kann die Zeitdomäne der PS1-Messungen analysieren.

## Variabilitätsprüfung
- Fragt die PS1-Detection-Tabelle (Einzelepochen) für den Kandidaten ab.
- Berechnet pro Band (g/r/i) die Streuung (Standardabweichung) der Helligkeiten.
- Urteil „VARIABEL", wenn die Streuung über der Schwelle liegt (Config variabilitaet_schwelle_mag, Standard 0,3 mag) und genug Epochen vorliegen (variabilitaet_min_epochen, Standard 5).

## Lichtkurve
- Trägt die Epoche-Messungen als Helligkeits-Zeit-Diagramm auf und speichert es als PNG.
- Die Fluss-zu-Magnitude-Umrechnung ist gegen die PS1-Mean-Tabelle verifiziert (psfFlux in Jy).

## Farb-Farb-Diagramm
- g−r gegen r−i für den Kandidaten im Vergleich zur Stichprobe: Position im stellaren Ort oder Ausreißer (QSO-/Exoten-Kandidaten).

## SDSS-Spektrum
- Lädt (falls vorhanden) das SDSS-Spektrum des Objekts als PNG.

## Hinweise
- Alle Plots benötigen eine Internetverbindung zu den Archiven; bei Archivstörungen erscheinen Fehlermeldungen im Log.""",
    },
    {
        "id": "export",
        "titel": "9. Export & Reports",
        "text": """Kandidatenlisten lassen sich für die weitere Bearbeitung exportieren.

## Export-Formate
- CSV: Tabellenkalkulation (Excel, LibreOffice).
- HTML: Formatierte Tabelle im Browser, ideal zum Weitergeben.
- XML: Strukturierter Datenaustausch.
- Alle Formate enthalten die vollständigen Kandidatendaten (über 30 Spalten: Positionen, Helligkeiten, Farben, Prüfflags, Status, Notizen).

## Report
- Die Dashboard-Aktion „Report erzeugen" erstellt einen HTML-Report der Kandidaten mit Statistik.
- Reports landen im Report-Ordner des Benutzerverzeichnisses.""",
    },
    {
        "id": "backup",
        "titel": "10. Backup & Wiederherstellung",
        "text": """Die Datenbank ist das Herzstück von SPICA — Backups sind eingebaut.

## Automatische Backups
- Bei jedem Programmstart wird standardmäßig ein Backup der Datenbank erstellt (Config backup_bei_start).
- Rotation: Es werden die letzten backup_max_anzahl Backups (Standard 10) aufbewahrt, älteste werden gelöscht.

## Manuelles Backup
- Dashboard-Aktion „Backup erstellen" legt sofort eine Sicherungskopie an.

## Vor Updates
- Vor jeder Auto-Update-Installation wird automatisch ein frisches Backup erstellt.

## Datenbank wiederherstellen
- Dashboard-Aktion „DB wiederherstellen…": Wählen Sie eine SQLite-Datei (z. B. ein Backup).
- Der Inhalt wird geprüft (Kandidaten-/Kachelnzahl), dann fragt ein Dialog zur Bestätigung.
- Die aktuelle Datenbank wird ÜBERSCHRIEBEN — vorher wird automatisch ein Sicherheits-Backup erstellt.

## Backup-Orte
- Standard: %LOCALAPPDATA%\\SPICA\\data\\backups (installierte Version).""",
    },
    {
        "id": "updates",
        "titel": "11. Updates",
        "text": """SPICA prüft auf neue Versionen und kann sie automatisch installieren.

## Update-Check
- Automatisch beim Start (Config update_check_aktiv, Mindestabstand update_check_intervall_tage) oder manuell über „Update prüfen".
- Geprüft wird das neueste Release auf GitHub (Chris140280/SPICA).

## Auto-Update-Dialog
- Bei neuer Version fragt ein Dialog, ob das Setup heruntergeladen und installiert werden soll (Config update_auto_install_aktiv, Standard an).
- Der Download läuft mit Fortschrittsanzeige und wird per SHA256 gegen die Prüfsumme des Releases verifiziert — ohne Prüfsumme wird nichts geladen, bei Abweichung wird die Datei verworfen.
- Vor der Installation wird ein Datenbank-Backup erstellt.
- Ein Helper wartet auf das Programmende, startet das Setup mit UAC-Bestätigung (silent) und startet SPICA danach ohne Admin-Rechte neu.
- Bricht man die UAC-Abfrage ab, bleibt die alte Version erhalten und SPICA startet normal neu.

## Manuelles Update
- Setup-Datei von der GitHub-Releases-Seite herunterladen und ausführen; die Installation überschreibt die alte Version, Daten bleiben erhalten.""",
    },
    {
        "id": "konfiguration",
        "titel": "12. Konfiguration",
        "text": """Die wichtigsten Einstellungen erreichen Sie über den Config-Editor (Dashboard) oder die Config-Datei.

## Kandidatenfilter
- kandidaten_max_mag_r: Helligkeitsgrenze für Kandidaten (leer = aus).
- min_detections: Mindestzahl PS1-Detektionen (Standard 2).
- match_radius_arcsec: Abgleichsradius für Gaia (PM-korrigiert) und Bonus-Kataloge (Standard 5,0″).
- simbad_match_radius_arcsec: Grosszuegigerer Radius fuer SIMBAD (Standard 15″), da SIMBAD keine Eigenbewegungen liefert und die J2000-Koordinaten gegenueber PS1 (~2014) um μ × 14 Jahre verschoben sind.
- ned_match_radius_arcsec: Dto. fuer NED (Standard 15″).
- extended_schwelle: Morphologie-Schwelle PSF−Kron (Standard 0,05).
- Farbfenster: farbe_gr_min/max, farbe_ri_min/max begrenzen den stellaren Ort.

## Scan und Netz
- worker_anzahl: Parallele Worker (Standard 4).
- anfragen_intervall_sekunden: Pause zwischen Anfragen pro Host (Standard 1,0 s).
- pause_sekunden: Pause zwischen Kacheln.
- retry_versuche / retry_min/max_sekunden: Wiederholverhalten bei Netzfehlern.
- max_dec: Polkappen-Grenze (Standard 75°), min_galactic_lat: Milchstraßenfilter (Standard aus), dec_min_panstarrs: Fußabdruck (−30°).

## Kataloge ein/aus
- nutze_allwise, nutze_twomass, nutze_sdss, nutze_erosita, nutze_nvss, nutze_tycho_lokal (Standard an); nutze_catwise, nutze_vlass, nutze_alertstreams (Standard aus).

## Wissenschaftliche Prüfung (siehe Kapitel 14)
- fdr_aktiv / fdr_alpha: Multiple-Testing-Korrektur der Signifikanzen (Standard an, alpha 0,05).
- locus_schaetzung_aktiv / locus_min_sterne: datengeschätzter stellarer Lokkus pro Kachel (Standard an, min. 50 Sterne).
- variabilitaet_signifikanz_aktiv: Signifikanztests zur Variabilitätsentscheidung (Standard aus).

## Erscheinung
- helles_theme: helles Farbschema statt Dark Mode (Standard aus); zur Laufzeit über den Theme-Button in der Sidebar umschaltbar.

## Resilienz
- ps1_ausfall_schwelle / ps1_wiederholung_sekunden: Totalausfall-Erkennung des PS1-Katalogs.
- fehler_backoff_*: Pausieren wiederholend fehlschlagender Kacheln.
- simbad_server: Mirror-Reihenfolge für SIMBAD.

## Speicherung
- Der Config-Editor ändert Werte zur Laufzeit; dauerhafte Defaults stehen in spica/config.py.""",
    },
    {
        "id": "fehlerbehebung",
        "titel": "13. Fehlerbehebung",
        "text": """Häufige Meldungen und ihre Bedeutung.

## „Scan-Plan: 0 zu bearbeiten"
- Alle Kacheln im Fenster sind bereits erledigt, gefiltert (Polkappe/Fußabdruck) oder pausiert (Backoff). Der Planer zählt ARBEITSKacheln — setzen Sie die Start-Kachel hinter die bereits bearbeiteten oder Anzahl auf 0 (alle offenen).

## MAST/PS1-Fehler (500, 504, „invalid input")
- Der Pan-STARRS-Katalogdienst von STScI ist überlastet oder in Wartung. SPICA erkennt Totalausfälle: Nach 3 Fehlschlägen in Folge pausiert der Client 30 Minuten und der Scan bricht mit Meldung ab.
- Fehlgeschlagene Kacheln werden automatisch nachgeholt (Backoff). Einfach später neu starten.
- Hinweis: DR3 existiert auf MAST nicht — angeboten werden nur DR1 und DR2.

## SIMBAD nicht erreichbar
- Der CDS-Hauptserver ist seit einem Sicherheitsvorfall offline. SPICA nutzt automatisch Mirrors (CfA/Harvard, IDIA) und wechselt bei Überlast sofort den Server.
- Der SIMBAD-Browser-Link nutzt den IDIA-Mirror (die Harvard-Hosts bedienen nur TAP, nicht die Websuche).

## Gaia ROW_LIMIT / TAP-Kürzung
- Sehr sternreiche Felder (Milchstraße) erreichen das Ergebnislimit; solche Kacheln werden als FEHLER markiert statt ungeprüfte Kandidaten zu speichern. Der Filter min_galactic_lat kann solche Felder von vornherein überspringen.

## „Datenbank ist gesperrt"
- Läuft SPICA noch an einer zweiten Stelle? Nur eine Instanz gleichzeitig auf dieselbe Datenbank zugreifen lassen.

## Log-Datei
- Das vollständige Log liegt im Benutzerverzeichnis (%LOCALAPPDATA%\\SPICA\\data) und hilft bei der Analyse.""",
    },
    {
        "id": "wissenschaft",
        "titel": "14. Wissenschaftliche Prüfung",
        "text": """SPICA bewertet Kandidaten mit nachvollziehbaren, versionierten Methoden — keine Black-Box.

## Evidenz-Score
- Jeder Kandidat erhält einen transparenten Score (0–100) aus Einzelkomponenten mit Punkten und Begründung (Kataloglücken, Farb-Auffälligkeit, Gaia-Konflikt, Variabilität, Abzüge für bekannte Erklärungen).
- Der Score ist eine Priorisierungshilfe, kein Entdeckungsbeweis; das menschliche Review-Urteil fliesst bewusst nicht ein.
- Änderungen an Gewichten oder Logik erhöhen die Score-Version (Export-Spalte Evidenz_Version), damit Scores vergleichbar bleiben.

## Multiple-Testing-Korrektur (FDR)
- Bei hunderten geprüften Objekten würden ungekorrigte p-Werte zu Zufallstreffern führen. SPICA korrigiert die p-Werte der Farb- und Variabilitäts-Tests deshalb nach Benjamini-Hochberg auf q-Werte (False Discovery Rate).
- Die Korrektur läuft automatisch nach jedem Scan über alle aktiven Kandidaten; q >= 0,05 (Config fdr_alpha) gilt als nicht mehr signifikant und wird im Evidenz-Score abgewertet — mit Begründung in den Score-Details.
- Manuell nachziehbar mit dem CLI-Befehl „fdr“; die q-Werte stehen in den Export-Spalten Farb_q_FDR und Var_q_FDR.

## Datengeschätzter stellarer Lokkus
- Statt eines festen Farb-Lokkus schätzt SPICA Zentrum und Streuung der stellaren Hauptsequenz in der (g−r, r−i)-Ebene aus den PS1-Punktquellen der jeweiligen Himmelskachel selbst (Median, robust gegen Ausreisser via Sigma-Clipping).
- Die Schätzung wird pro Kachel in der Datenbank gecacht; bei zu wenigen geeigneten Sternen (Config locus_min_sterne, Standard 50) gilt der konfigurierte Fallback-Lokkus.
- Die Mahalanobis-Distanz zum Lokkus und ihr p-Wert werden pro Kandidat gespeichert (Export-Spalten Farb_Distanz_Sigma, Farb_p).

## Validierung gegen den Referenzdatensatz
- Alle von Ihnen bewerteten Kandidaten („interessant“/„verworfen“) bilden einen annotierten Referenzdatensatz.
- Der CLI-Befehl „validierung“ rechnet den Evidenz-Score gegen diese Labels: Sensitivität, Spezifität, Precision, F1 und ROC-AUC.
- „validierung --csv <pfad>“ exportiert den Referenzdatensatz mit Scores — Grundlage für externe Labels (z. B. Abgleich mit bekannten Variablenkatalogen).
- Hinweis: Die Metriken messen die Trennung „interessant“ vs. „verworfen“ Ihres Reviews, nicht die absolute Entdeckungsrate neuer Objekte.

## Menschliches Review
- Checkliste, Zweitprüfung mit Cohen's Kappa und Audit-Trail (Kapitel 5) schliessen die wissenschaftliche Absicherung ab: Die Maschine priorisiert, der Mensch entscheidet.""",
    },
]


def kapitel_finden(kapitel_id: str) -> dict | None:
    """Findet ein Kapitel anhand seiner ID."""
    for kapitel in KAPITEL:
        if kapitel["id"] == kapitel_id:
            return kapitel
    return None


def kapitel_ids() -> list[str]:
    """Liste aller Kapitel-IDs in Reihenfolge."""
    return [k["id"] for k in KAPITEL]
